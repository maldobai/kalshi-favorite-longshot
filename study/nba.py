"""Exchange-only mirrored book and earlier sample check for the NBA."""

from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean

from .replay import CENT, PRECISION_CHANGE, UNIT, bbo, frame, rate, scenarios, write_csv
from .robustness import size
from .schedule import binary, records
from .storage import ROOT, iso, load, path, stamp
from .universe import BEGIN

S = "KXNBAGAME"
DIR = ROOT / "checks" / "nba_audit"
MINUTES = [60, 45, 35, 31, 30, 29, 25, 20, 15, 10, 5]


def book_input(m, ticker):
    return dict(
        series="nba_books",
        ticker=ticker,
        arch=m["arch"],
        times={lead: m["clock"] // 60 * 60 - lead * 60 for lead in MINUTES},
    )


def study():
    groups, evs, times, dup = records(S)
    ms, _, _ = frame(S)
    accepted = {m["event"]: m for m in ms}
    pairs = []
    missing = [e for e in groups if e not in evs]
    for start in range(0, len(missing), 30):
        selected = missing[start : start + 30]
        p = DIR / f"archived_starts_{start}.json.gz"
        d = load(p)
        for event in d["events"]:
            assert event["event_ticker"] in selected
            evs[event["event_ticker"]] = event
        for item in d.get("milestones") or []:
            if item["type"] != "basketball_game":
                continue
            for event in set(
                (item.get("primary_event_tickers") or [])
                + (item.get("related_event_tickers") or [])
            ):
                if event in selected:
                    times[event].add((stamp(item["start_date"]), item["id"]))
    for ev, markets in groups.items():
        a = accepted.get(ev)
        ms = sorted(markets, key=lambda x: x["ticker"])
        if not a:
            if not evs.get(ev, {}).get("mutually_exclusive") or len(times[ev]) != 1:
                continue
            clock = next(iter(times[ev]))[0]
            if clock >= stamp(BEGIN) or len(ms) != 2:
                continue
            if sorted(m["result"] for m in ms) != ["no", "yes"] or not all(
                binary(m) for m in ms
            ):
                continue
            a = dict(
                series=S,
                clock=clock,
                arch=True,
                fold="earlier",
                event=ev,
                ticker=ms[0]["ticker"],
                event_type=evs[ev].get("fee_type_override"),
                event_mult=evs[ev].get("fee_multiplier_override"),
                waiver=None,
            )
        assert ms[0]["ticker"] == a["ticker"]
        for i, m in enumerate(ms):
            meta = {
                **a,
                "leg": i,
                "ticker": m["ticker"],
                "yes": int(m["result"] == "yes"),
                "opened": stamp(m["open_time"]),
                "closed": stamp(m["close_time"]),
                "team": m["ticker"].split("-")[-1],
                "other": ms[1 - i]["ticker"].split("-")[-1],
                "settle": stamp(m["settlement_ts"]),
                "waiver": m.get("fee_waiver_expiration_time"),
            }
            pairs.append((meta, book_input(a, m["ticker"])))
    return pairs


def play(only_early=False):
    ledger = []
    complete = Counter()
    for m, task in study():
        if only_early and m["fold"] != "earlier":
            continue
        obj = load(path(task))
        assert obj["ticker"] == m["ticker"]
        bars = {x["end_period_ts"]: bbo(x) for x in obj["bars"]}
        for lead, t in task["times"].items():
            if not m["opened"] < t < t + 60 < min(m["settle"], m["closed"]):
                continue
            sig = bars.get(t)
            entry = bars.get(t + 60)
            if not sig or not entry or sum(sig) == UNIT:
                continue
            yes = sum(sig) < UNIT
            mid2 = sum(sig) if yes else 2 * UNIT - sum(sig)
            complete[m["leg"], m["fold"] == "earlier", lead] += 1
            if not 9000 < mid2 < 10000:
                continue
            mult = rate(m, t + 60)
            prec = CENT if t + 60 < PRECISION_CHANGE else 1
            s = scenarios(yes, sig, entry, m["yes"], mult, prec, bars.get(t + 120))
            mirror = bars.get(task["times"][5])
            delta = None
            if mirror and lead > 5:
                late = sum(mirror) / 2 if yes else UNIT - sum(mirror) / 2
                delta = late - s["ask"] - s["fee"]
            n, c = size(s["ask"], mult, prec)
            ledger.append(
                dict(
                    ticker=m["ticker"],
                    event=m["event"],
                    team=m["team"] if yes else m["other"],
                    opponent=m["other"] if yes else m["team"],
                    day=iso(m["clock"])[:10],
                    fold=m["fold"],
                    leg=m["leg"],
                    lead=lead,
                    mid2=mid2,
                    spread=sig[1] - sig[0],
                    delta_to_five=delta,
                    flat_n=n,
                    flat_cost=c,
                    flat_net=s["won"] * n * UNIT - c,
                    **s,
                )
            )
    return ledger, complete


def summary(rs):
    n = len(rs)
    if not n:
        return None

    def total(field):
        return sum(x[field] for x in rs)

    net = total("net")
    cost = total("ask") + total("fee")
    move = [r["delta_to_five"] for r in rs if r["delta_to_five"] is not None]
    delayed = [r["delayed2"] for r in rs if r["delayed2"] is not None]
    weeks = defaultdict(int)
    teams = defaultdict(int)
    months = defaultdict(int)
    for r in rs:
        weeks[datetime.fromisoformat(r["day"]).isocalendar()[:2]] += r["net"]
        months[r["day"][:7]] += r["net"]
        teams[r["team"]] += r["net"]
        teams[r["opponent"]] += r["net"]
    return dict(
        n=n,
        wins=total("won"),
        cost=cost / UNIT,
        net=net / UNIT,
        roi_pct=round(100 * net / cost, 6),
        adverse=total("adverse") / UNIT,
        immediate=total("immediate") / UNIT,
        two_min_n=len(delayed),
        two_min_net=sum(delayed) / UNIT,
        cents=total("cents") / UNIT,
        dollar_net=total("flat_net") / UNIT,
        dollar_roi=round(100 * total("flat_net") / total("flat_cost"), 6),
        late_n=len(move),
        late_mark_c=round(mean(move) / CENT, 5) if move else None,
        best_week_excluded=(net - max(weeks.values())) / UNIT,
        best_team_excluded=(net - max(teams.values())) / UNIT,
        best_month_excluded=(net - max(months.values())) / UNIT,
        weeks=len(weeks),
        positive_weeks=sum(x > 0 for x in weeks.values()),
    )


def run(out):
    ledger, counts = play()
    tests = []
    for leg in (0, 1):
        for split in ("main", "early", "validation", "holdout", "earlier"):
            for minute in MINUTES:
                sample = [
                    r
                    for r in ledger
                    if r["leg"] == leg
                    and r["lead"] == minute
                    and (
                        r["fold"] == split
                        or (split == "main" and r["fold"] != "earlier")
                    )
                ]
                if sample and (split == "main" or (leg == 0 and minute == 30)):
                    tests.append(
                        dict(leg=leg, sample=split, lead=minute, **summary(sample))
                    )
    write_csv(out / "nba.csv", tests)
