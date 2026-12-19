"""Size and queue diagnostics for the independently recorded football sample."""

import csv
import json
from collections import Counter, defaultdict
from statistics import median

from engine.orders import UNIT, fee

from .crossfeed import load_quotes
from .level2 import LAGS, LEADS, US, plan, top
from .limits import parse_prints
from .replay import rate, write_csv
from .storage import iso, load


def read_state(cache, tk, time):
    key = (tk, iso(time // US)[:10])
    if key not in cache:
        raise ValueError("No matching day file")
    return cache[key][time]


def load_states(folder):
    cache = {}
    with (folder / "inventory.csv").open() as f:
        info = list(csv.DictReader(f))
    for record in info:
        tk = record["ticker"]
        day = record["date"]
        d = json.loads((folder / (day + "_" + tk + ".json")).read_text())
        if d["stats"]["sha256"] != record["sha256"] or (tk, day) in cache:
            raise ValueError("L2 inventory mismatch")
        states = d["states"]
        for state in states.values():
            if state:
                for side in ("yes", "no"):
                    state[side] = {int(k): v for k, v in state[side].items()}
        cache[tk, day] = {int(k): v for k, v in states.items()}
    return cache, info


def debit(price, size, bps):
    """Whole or fractional standalone fill, direct-member precision. All inputs in units of 1e-4."""
    if not 0 <= size <= UNIT or not 0 < price < UNIT or not 0 <= bps <= UNIT:
        raise ValueError("cash inputs")
    # USD debit in 1/10000 dollar units, rounded once on the whole order.
    numerator = size * price * (UNIT**2 + bps * (UNIT - price))
    return (numerator + UNIT**3 - 1) // UNIT**3


def queue_scenarios(prints, yes, limit, ahead, start, stop):
    """Scenario quantities, not exchange fills. Omit exact timestamp ties at admission."""
    at = below = 0
    strict = False
    ties = 0
    for x in prints:
        if x.is_block is not False or x.buyer_yes == yes:
            continue
        if x.offset_us == start:
            ties += 1
        if not start < x.offset_us < stop:
            continue
        if x.price(yes) == limit:
            at += 100 * x.size_hundredths
        if x.price(yes) < limit:
            below += 100 * x.size_hundredths
            strict |= x.size_hundredths >= 100
    # Opposing prints below a resting limit reach it after displayed priority.
    # Assume same-level additions are behind, with no priority credit for cancellations.
    exact = max(0, at - ahead)
    return (
        dict(
            through=UNIT * int(strict),
            back=min(UNIT, below + exact),
            half_ahead=min(UNIT, below + max(0, at - (ahead + 1) // 2)),
            front=min(UNIT, below + at),
        ),
        at,
        below,
        ties,
    )


def capacity(ahead, at, below, removed, *, persistent=False):
    """Whole-window diagnostic. Default to uncertainty if a level might empty.

    Caller must supply proof of a persistent level before interpreting a
    positive scalar cap. The path analysis uses priority_path instead.
    """
    from .priority import print_cap

    if min(ahead, at, below, removed) < 0:
        raise ValueError("negative flow")
    if at > removed or below or not ahead or (removed >= ahead and not persistent):
        return UNIT, False
    return print_cap(ahead, at, removed), True


def cash_range(limit, payout, cap, bps):
    """Include every admissible hundredth quantity up to an outer capacity."""
    if not (0 <= cap <= UNIT):
        raise ValueError("quantity outside one-lot cap")
    net = [payout * q // UNIT - debit(limit, q, bps) for q in range(0, cap + 1, 100)]
    return min(net), max(net)


def selected_price(q, yes):
    return (q[1], q[3]) if yes else (UNIT - q[0], q[2])


def pnl_quote(m, q, yes):
    px, sz = selected_price(q, yes)
    if sz < UNIT:
        return 0, 0, False
    pay = m["yes_units"] if yes else UNIT - m["yes_units"]
    cost = px + fee(px, 700)
    return pay - cost, cost, True


def run(nfl, folder, main, out):
    cache, info = load_states(folder)
    alternate, checks = load_quotes(nfl, cache)
    ms, wanted = plan(nfl)
    if set(cache) != set(wanted):
        raise ValueError("day files unavailable for depth cohort")
    pairs = {(x["ticker"], x["timing"]): x for x in main if x["series"] == "KXNFLGAME"}
    takers = defaultdict(list)
    orders = defaultdict(list)
    quality = Counter()
    sensitivity = Counter()
    for m in ms:
        tk = m["ticker"]
        for lead in LEADS:
            sig = m["clock"] // 60 * 60 - lead * 60
            t = (sig + 60) * US
            if not m["opened"] < sig or m["closed"] <= sig + 181:
                quality["outside_window"] += 1
                continue
            if rate(m, sig + 60) != 100:
                raise ValueError("unexpected fee regime")
            sigq = top(read_state(cache, tk, sig * US))
            if not sigq or sigq[0] + sigq[1] == UNIT:
                quality["signal_skip"] += 1
                continue
            fy = sigq[0] + sigq[1] > UNIT
            entry = read_state(cache, tk, t)
            q = top(entry)
            if q is None:
                quality["entry_skip"] += 1
                continue
            if lead == 30:
                quality["eligible_pre30"] += 1
                quality["nonbinary"] += int(not m["binary_pair"])
                pair = pairs.get((tk, "pre30"))
                if pair:
                    quality["matched"] += 1
                    if (*sigq[:2], *q[:2]) == tuple(
                        pair[k]
                        for k in ("signal_bid", "signal_ask", "entry_bid", "entry_ask")
                    ):
                        quality["exact"] += 1
                else:
                    quality["without_pair"] += 1
            if lead in (60, 15):
                raw = load(
                    nfl / ("tape" if lead == 60 else "tape15") / (tk + ".json.gz")
                )
                trades = parse_prints(raw, tk, sig + 60, 300)
            for side, y in (("favorite", fy), ("underdog", not fy)):
                limit = q[0] if y else UNIT - q[1]
                payout = m["yes_units"] if y else UNIT - m["yes_units"]
                for lag in LAGS:
                    state = read_state(cache, tk, t + lag * 1000)
                    arr = top(state)
                    if not arr:
                        quality["empty_arrival"] += 1
                        continue
                    profit, cost, sized = pnl_quote(m, arr, y)
                    takers[lead, lag, side].append(
                        (
                            profit,
                            cost,
                            sized,
                            state["age"],
                            selected_price(arr, y)[0] - selected_price(q, y)[0],
                        )
                    )
                    if lag not in (250, 1000) or lead == 30:
                        continue
                    end = read_state(cache, tk, t + lag * 1000 + 60 * US)
                    if end is None:
                        raise ValueError("incomplete active clock")
                    reset = (
                        state["epoch"] != end["epoch"]
                        or iso(t // US)[:10] != iso(t // US + 60)[:10]
                    )
                    marketable = limit >= selected_price(arr, y)[0]
                    ahead = state["yes" if y else "no"].get(limit, 0)
                    quantities, at, below, ties = queue_scenarios(
                        trades, y, limit, ahead, lag * 1000, lag * 1000 + 60 * US
                    )
                    order_side = "yes" if y else "no"
                    released = end["removals"][order_side].get(str(limit), 0) - state[
                        "removals"
                    ][order_side].get(str(limit), 0)
                    if lag == 250 and (tk, t + lag * 1000) in alternate:
                        other = alternate[tk, t + lag * 1000]
                        if other[:2] != arr[:2] or limit != (
                            arr[0] if y else UNIT - arr[1]
                        ):
                            raise ValueError("arrival prices disagree")
                        other_ahead = other[2 if y else 3]
                        sensitivity["side_attempts"] += 1
                        sensitivity["different_size"] += int(other_ahead != ahead)
                        sensitivity["different_back"] += int(
                            max(0, min(UNIT, below + max(0, at - other_ahead)))
                            != quantities["back"]
                        )
                        sensitivity["different_cap"] += int(
                            capacity(other_ahead, at, below, released)
                            != capacity(ahead, at, below, released)
                        )
                    # Legacy print-credit scenarios remain diagnostics only.
                    # The separate priority replay checks the entire price path.
                    for mode, v in quantities.items():
                        filled = 0 if marketable or reset else v
                        paid = debit(limit, filled, 175)
                        # Model one order-level debit. Settlement proceeds rounded down at balance precision.
                        earned = (payout * filled) // UNIT
                        orders[lead, lag, side, mode].append(
                            dict(
                                reject=marketable,
                                reset=reset,
                                qty=filled,
                                ahead=ahead,
                                at=at,
                                removed=released,
                                below=below,
                                ties=ties,
                                cost=paid,
                                net=earned - paid,
                                take=profit,
                                stress=earned
                                - paid
                                - (filled * 100 + UNIT - 1) // UNIT,
                                free=earned - debit(limit, filled, 0),
                            )
                        )
    res = []
    for (lead, lag, side), items in sorted(takers.items()):
        pn, cost, sz, age, delta = zip(*items)
        res.append(
            dict(
                lead=lead,
                lag_ms=lag,
                side=side,
                n=len(items),
                sized=sum(sz),
                median_age_ms=median(age) / 1000,
                worse=sum(x > 0 for x in delta),
                better=sum(x < 0 for x in delta),
                pnl=sum(pn) / UNIT,
                spend=sum(cost) / UNIT,
                roi_pct=100 * sum(pn) / sum(cost),
            )
        )
    write_csv(out / "nfl_depth.csv", res)
    flow = []
    for (lead, lag, side, mode), items in sorted(orders.items()):

        def total(k):
            return sum(v[k] for v in items)

        flow.append(
            dict(
                lead=lead,
                lag_ms=lag,
                side=side,
                scenario=mode,
                n=len(items),
                marketable=total("reject"),
                resets=total("reset"),
                ties=total("ties"),
                touches=sum(x["at"] > 0 for x in items),
                through_volume=total("below") / UNIT,
                depleted=sum(x["removed"] >= x["ahead"] > 0 for x in items),
                median_print_share_pct=median(
                    [x["at"] / x["ahead"] * 100 for x in items if x["ahead"] > 0]
                ),
                maximum_print_share_pct=max(
                    [x["at"] / x["ahead"] * 100 for x in items if x["ahead"] > 0]
                ),
                median_ahead=median(
                    [x["ahead"] for x in items if not x["reject"] and not x["reset"]]
                )
                / UNIT,
                full=sum(x["qty"] == UNIT for x in items),
                partial=sum(0 < x["qty"] < UNIT for x in items),
                units=total("qty") / UNIT,
                spend=total("cost") / UNIT,
                net=total("net") / UNIT,
                free=total("free") / UNIT,
                stress=total("stress") / UNIT,
                take_all=total("take") / UNIT,
                matched_take=sum(x["take"] for x in items if x["qty"] == UNIT) / UNIT,
                mean_c=total("net") / (100 * len(items)),
            )
        )
    write_csv(out / "nfl_queue.csv", flow)
    quality.update(
        files=len(info),
        messages=sum(int(r["rows"]) for r in info),
        closing_verified=sum(int(r["closing"]) for r in info),
        clock_backsteps=sum(int(r["backsteps"]) for r in info),
        games=len(ms),
    )
    quality["second_recorder"] = {**checks, **sensitivity}
    (out / "nfl_audit.json").write_text(
        json.dumps(dict(sorted(quality.items())), indent=2) + "\n"
    )
    return info
