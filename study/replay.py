"""Pair favorite and longshot taker scenarios. Prices/P&L in $0.0001 integer units."""

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from functools import lru_cache

from engine.orders import fee

from .schedule import design
from .storage import RAW, iso, load, path, stamp, want
from .universe import CRYPTO, OTHER, SPORTS, WEATHER

UNIT = 10000
CENT = 100
PRECISION_CHANGE = stamp("2026-07-07T00:00:00Z")
PRIMARY = {
    "Sports": "pre30",
    "Weather": "local10",
    "Crypto": "minute5",
    "Equity": "ny13",
}
CATEGORIES = SPORTS + WEATHER + CRYPTO + OTHER


def ticks(d):
    if d is None:
        return None
    val = Decimal(str(d)) * UNIT
    if val != int(val):
        raise ValueError(d)
    return int(val)


def bbo(c):
    if not c:
        return None
    a, b = (c.get(k) or {} for k in ("yes_ask", "yes_bid"))
    ask, bid = (ticks(z.get("close_dollars", z.get("close"))) for z in (a, b))
    if bid is None or ask is None or not 0 < bid < ask < UNIT:
        return None
    return bid, ask


def charge(px, mult=100, precision=1, lots=1):
    """The multiplier is an integer in hundredths. The base rate is 700 bps."""
    return fee(px, 7 * mult, precision, lots)


@lru_cache(None)
def fees(s):
    info = load(RAW / s / "series.json.gz")["series"]
    raw = load(RAW / s / "fees.json.gz")["series_fee_change_arr"]
    assert info["fee_type"] in ("quadratic", "quadratic_with_maker_fees")
    assert all(
        x["series_ticker"] == s
        and x["fee_type"] in ("quadratic", "quadratic_with_maker_fees")
        for x in raw
    )
    changes = sorted(
        (stamp(x["scheduled_ts"]), int(Decimal(str(x["fee_multiplier"])) * 100))
        for x in raw
    )
    return (
        int(Decimal(str(info["fee_multiplier"])) * 100) if not changes else 100
    ), changes


def rate(m, t):
    mult, history = fees(m["series"])
    for date, r in history:
        if t >= date:
            mult = r
    if m["waiver"] and t < stamp(m["waiver"]):
        return 0
    if m["event_type"] not in (None, "", "quadratic", "quadratic_with_maker_fees"):
        raise ValueError(m["ticker"])
    # MLB settled records have a full-rate event override in the half-rate period.
    # Its historical effective time is unobservable. Bracket the two fee cases.
    if m["event_mult"] is not None and (m["series"] != "KXMLBGAME" or t >= m["clock"]):
        mult = int(Decimal(str(m["event_mult"])) * 100)
    return mult


def scenarios(
    y, signal, entry, outcome, commission, prec, delay=None, immediate_mult=None
):
    def ask(x):
        return x[1] if y else UNIT - x[0]

    px = ask(entry)
    ip = ask(signal)
    payout = UNIT * int(y == outcome)
    fee = charge(px, commission, prec)
    net = payout - px - fee
    immediate_mult = commission if immediate_mult is None else immediate_mult
    # 1c stress is an added execution cost, even if close to the price cap.
    worse = px + CENT
    adverse = (
        payout - worse - (charge(worse, commission, prec) if worse < UNIT else fee)
    )
    d2 = (
        None
        if delay is None
        else payout - ask(delay) - charge(ask(delay), commission, prec)
    )
    return dict(
        yes=int(y),
        won=payout // UNIT,
        ask=px,
        fee=fee,
        net=net,
        immediate=payout - ip - charge(ip, immediate_mult, prec),
        delayed2=d2,
        adverse=adverse,
        standard=payout - px - charge(px, 100, prec),
        cents=payout - px - charge(px, commission, CENT),
        direct=payout - px - charge(px, commission, 1),
        per100=100 * (payout - px) - charge(px, commission, prec, 100),
        uniform=payout - px - charge(px, 100, 1),
    )


def frame(series):
    ms, audit = design(series)
    if not ms:
        raise ValueError("no eligible markets " + series)
    days = sorted(set(m["clock"] // 86400 for m in ms))
    d1, d2 = days[len(days) // 2], days[7 * len(days) // 10]
    starts = [
        min(t for m in ms if m["clock"] // 86400 >= d for t in m["times"].values())
        for d in (d1, d2)
    ]
    cutoffs = {m: max(x["settle"] for x in g) for m, g in by_event(ms).items()}
    for m in ms:
        d = m["clock"] // 86400
        f = 0 if d < d1 else 1 if d < d2 else 2
        m["fold"] = ("early", "validation", "holdout")[f]
        if f < 2 and cutoffs[m["event"]] >= starts[f]:
            m["fold"] = "purged"
    return (
        ms,
        dict(audit),
        dict(
            start=iso(days[0] * 86400)[:10],
            validation=iso(d1 * 86400)[:10],
            holdout=iso(d2 * 86400)[:10],
            end=iso(days[-1] * 86400)[:10],
            dates=len(days),
        ),
    )


def by_event(ms):
    out = defaultdict(list)
    for m in ms:
        out[m["event"]].append(m)
    return out


def make_pair(m, key, t, signal, entry, delayed, vol):
    assert m["opened"] < t < t + 60 < min(m["closed"], m["settle"])
    assert sum(signal) != UNIT
    fy = sum(signal) > UNIT
    mult = rate(m, t + 60)
    prec = 1 if t + 60 >= PRECISION_CHANGE else CENT
    data = dict(
        series=m["series"],
        family=m["family"],
        event=m["event"],
        ticker=m["ticker"],
        clock=m["clock"],
        timing=key,
        fold=m["fold"],
        decision=t,
        entry=t + 60,
        settled=m["settle"],
        yes_won=m["yes"],
        signal_bid=signal[0],
        signal_ask=signal[1],
        entry_bid=entry[0],
        entry_ask=entry[1],
        fav_mid_twice=max(sum(signal), 2 * UNIT - sum(signal)),
        volume=vol,
        mult=mult,
        precision=prec,
        closest=0,
    )
    for label, ys in [("f", fy), ("u", not fy)]:
        vals = scenarios(ys, signal, entry, m["yes"], mult, prec, delayed, rate(m, t))
        data.update({label + "_" + k: v for k, v in vals.items()})
    assert (
        data["f_net"] + data["u_net"]
        == entry[0] - entry[1] - data["f_fee"] - data["u_fee"]
    )
    return data


def run_series(series, require_complete=True):
    ms, catalogue, dates = frame(series)
    counters = defaultdict(Counter)
    rows = []
    for ev, group in by_event(ms).items():
        signals = defaultdict(list)
        for m in group:
            p = path(m)
            snapshot = load(p) if p.exists() else None
            if snapshot is None and require_complete:
                raise FileNotFoundError(p)
            candles = {}
            if snapshot:
                assert snapshot["ticker"] == m["ticker"] and set(
                    snapshot["requested"]
                ) == want(m)
                candles = {b["end_period_ts"]: b for b in snapshot["bars"]}
                if len(candles) != len(snapshot["bars"]):
                    raise ValueError("duplicate timestamp")
            for key, t in m["times"].items():
                cnt = counters[key]
                cnt["eligible"] += 1
                if snapshot is None:
                    cnt["not_fetched"] += 1
                    continue
                if not snapshot["found"]:
                    cnt["missing_market"] += 1
                    continue
                if t not in candles:
                    cnt["no_decision_bar"] += 1
                    continue
                signal = bbo(candles[t])
                if not signal:
                    cnt["invalid_decision_book"] += 1
                    continue
                if sum(signal) == UNIT:
                    cnt["tie"] += 1
                    continue
                vol = float(candles[t].get("volume_fp", candles[t].get("volume")) or 0)
                signals[key].append(
                    (abs(sum(signal) - UNIT), m["ticker"], m, t, signal, candles, vol)
                )
        for key, group_signals in signals.items():
            cnt = counters[key]
            # Select the near-even bracket using only decision-time quotes.
            for rank, (_, _, m, t, signal, candles, vol) in enumerate(
                sorted(group_signals)
            ):
                cnt["decisions"] += 1
                fy = sum(signal) > UNIT
                cnt["u_signal_mid_twice"] += UNIT - abs(sum(signal) - UNIT)
                cnt["u_signal_wins"] += int(fy != bool(m["yes"]))
                for side, y in [("f", fy), ("u", not fy)]:
                    ip = signal[1] if y else UNIT - signal[0]
                    icost = ip + charge(
                        ip, rate(m, t), 1 if t >= PRECISION_CHANGE else CENT
                    )
                    cnt[side + "_cost_now"] += icost
                    cnt[side + "_net_now"] += UNIT * int(y == m["yes"]) - icost
                if t + 60 not in candles:
                    cnt["no_entry_bar"] += 1
                    continue
                entry = bbo(candles[t + 60])
                if not entry:
                    cnt["invalid_entry_book"] += 1
                    continue
                delay = (
                    bbo(candles.get(t + 120))
                    if t + 120 < min(m["closed"], m["settle"])
                    else None
                )
                row = make_pair(m, key, t, signal, entry, delay, vol)
                row["closest"] = int(rank == 0)
                rows.append(row)
                cnt["paired"] += 1
                if m["fold"] == "purged":
                    cnt["purged_from_folds"] += 1
    for cnt in counters.values():
        assert cnt["eligible"] == sum(
            cnt[k]
            for k in (
                "not_fetched",
                "missing_market",
                "no_decision_bar",
                "invalid_decision_book",
                "tie",
                "decisions",
            )
        )
        assert cnt["decisions"] == sum(
            cnt[k] for k in ("no_entry_bar", "invalid_entry_book", "paired")
        )
    return rows, dict(catalogue=catalogue, dates=dates, times=dict(counters))


def write_csv(file, rows):
    if not rows:
        raise ValueError(str(file))
    with file.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def build(series, out, strict=True):
    out.mkdir(exist_ok=True, parents=True)
    audits = {}
    ledgers = []
    for s in series:
        rows, a = run_series(s, strict)
        print(s, len(rows), "paired observations", flush=True)
        audits[s] = a
        ledgers.extend(rows)
    (out / "coverage.json").write_text(json.dumps(audits, indent=2) + "\n")
    write_csv(
        out / "pairs.csv", sorted(ledgers, key=lambda x: (x["entry"], x["ticker"]))
    )
