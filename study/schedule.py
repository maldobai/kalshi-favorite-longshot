"""Construct the sampling frame from exchange clocks, without using price or win data."""

import datetime as dt
import re
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

from .storage import RAW, load, stamp
from .universe import BEGIN, CRYPTO, END, OTHER, SPORTS, WEATHER

FRESH = "2026-10-22T00:00:00Z"
tz_by_station = dict(
    zip(
        WEATHER,
        [
            "New_York",
            "Chicago",
            "Los_Angeles",
            "New_York",
            "Chicago",
            "New_York",
            "New_York",
            "Chicago",
        ],
    )
)


def records(series):
    path = RAW / series
    markets = {}
    times = defaultdict(set)
    evs = {}
    dup = 0
    for tier in ("recent", "archive"):
        for p in sorted(path.glob(tier + "_*.json.gz")):
            for m in load(p)["markets"]:
                if m["event_ticker"].split("-")[0] != series:
                    continue
                key = m["ticker"]
                if key in markets:
                    dup += 1
                    assert markets[key]["result"] == m["result"]
                markets[key] = m
    for p in sorted(path.glob("events_*.json.gz")):
        d = load(p)
        for e in d["events"]:
            evs[e["event_ticker"]] = e
        if series in SPORTS:
            for item in d.get("milestones", []) or []:
                typ = item["type"]
                if typ not in (
                    "baseball_game",
                    "basketball_game",
                    "hockey_match",
                    "football_game",
                    "tennis_match",
                    "hockey_game",
                    "hockey_tournament",
                    "baseball_tournament",
                    "tennis_tournament_singles",
                ):
                    continue
                for ev in set(
                    (item.get("primary_event_tickers") or [])
                    + (item.get("related_event_tickers") or [])
                ):
                    if ev.split("-")[0] == series:
                        times[ev].add((stamp(item["start_date"]), item["id"]))
    grouped = defaultdict(list)
    for m in markets.values():
        grouped[m["event_ticker"]].append(m)
    return grouped, evs, times, dup


def datekey(ev):
    return dt.datetime.strptime(ev.split("-")[1][:7], "%y%b%d")


def design(s):
    groups, evs, milestones, dup = records(s)
    audit = Counter(events=len(groups), duplicate_markets=dup)
    data = []
    cutoff = stamp(load(RAW / "cutoff.json.gz")["market_settled_ts"])
    seen = set()
    for ev, ms in sorted(groups.items()):
        ms = sorted(ms, key=lambda x: x["ticker"])
        e = evs.get(ev, {})
        if s in SPORTS:
            if ev not in milestones or len(milestones[ev]) != 1:
                audit["missing_or_conflicting_schedule"] += 1
                continue
            clock, mid = next(iter(milestones[ev]))
            if mid in seen:
                audit["duplicate_fixture"] += 1
                continue
            if not e.get("mutually_exclusive") or len(ms) != 2:
                audit["not_two_teams"] += 1
                continue
            if sorted(m.get("result", "") for m in ms) != ["no", "yes"] or not all(
                binary(m) for m in ms
            ):
                audit["nonbinary_or_noncomplementary"] += 1
                continue
            seen.add(mid)
            ms = ms[:1]
            times = {"pre30": clock - 1800, "pre5": clock - 300, "post45": clock + 2700}
            family = "Sports"
        elif s in CRYPTO:
            family = "Crypto"
            if (
                len(ms) != 1
                or stamp(ms[0]["close_time"]) - stamp(ms[0]["open_time"]) != 900
            ):
                audit["nonstandard_duration"] += 1
                continue
            clock = stamp(ms[0]["open_time"])
            times = {"minute5": clock + 300, "minute10": clock + 600}
        elif s in WEATHER:
            family = "Weather"
            clock = int(
                datekey(ev)
                .replace(hour=10, tzinfo=ZoneInfo("America/" + tz_by_station[s]))
                .timestamp()
            )
            times = {"local10": clock}
        elif s in OTHER:
            family = "Equity"
            if not re.fullmatch(
                "[0-9]{2}[A-Z]{3}[0-9]{2}(H1600|1600|16)?", ev.split("-")[1]
            ):
                audit["not_daily_equity"] += 1
                continue
            clock = int(
                datekey(ev)
                .replace(hour=13, tzinfo=ZoneInfo("America/New_York"))
                .timestamp()
            )
            times = {"ny13": clock}
            ms = [m for m in ms if stamp(m["close_time"]) == clock + 10800]
            if not ms:
                audit["not_4pm_close"] += 1
                continue
        else:
            continue
        if not stamp(BEGIN if s in SPORTS + WEATHER else FRESH) <= clock < stamp(END):
            audit["out_of_scope"] += 1
            continue
        times = {k: v // 60 * 60 for k, v in times.items()}
        for m in ms:
            if not binary(m):
                audit["nonbinary"] += 1
                continue
            op = stamp(m["open_time"])
            cl = stamp(m["close_time"])
            sett = stamp(m["settlement_ts"])
            active = {
                k: t for k, t in times.items() if op < t and t + 60 < min(cl, sett)
            }
            if not active:
                audit["outside_open_interval"] += 1
                continue
            if not e:
                audit["no_event_metadata"] += 1
            data.append(
                dict(
                    series=s,
                    family=family,
                    event=ev,
                    ticker=m["ticker"],
                    times=active,
                    clock=clock,
                    settle=sett,
                    opened=op,
                    closed=cl,
                    yes=int(m["result"] == "yes"),
                    arch=sett < cutoff,
                    event_mult=e.get("fee_multiplier_override"),
                    event_type=e.get("fee_type_override"),
                    event_update=e.get("last_updated_ts"),
                    waiver=m.get("fee_waiver_expiration_time"),
                    price_model=m.get("price_level_structure"),
                    event_present=bool(e),
                )
            )
    audit["selected_markets"] = len(data)
    audit["selected_events"] = len({m["event"] for m in data})
    audit["historical"] = sum(m["arch"] for m in data)
    return data, audit


def binary(m):
    return (
        m.get("status") in ("settled", "finalized")
        and m.get("result") in ("yes", "no")
        and m.get("settlement_ts")
        and float(m.get("notional_value_dollars", "1")) == 1
        and float(m.get("settlement_value_dollars", "-1")) == int(m["result"] == "yes")
    )
