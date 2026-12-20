"""Link public executions to displayed reductions and follow each submitted price."""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from engine.orders import UNIT
from .level2 import US, top, plan
from .microstructure import load_states, read_state, debit
from .limits import parse_prints
from .priority import priority_path, pnl_bounds
from .storage import iso, load

HORIZONS = (1, 5, 15, 30, 60, 120, 240)
LAGS = (250, 1000)


@dataclass
class Window:
    key: str
    day: str
    label: str
    lead: int
    signal: tuple
    seed: dict
    payout: int
    maker: int
    # Relative venue milliseconds and receipt microseconds. Sign of price codes the side.
    venue: np.ndarray
    receipt: np.ndarray
    level: np.ndarray
    delta: np.ndarray
    trades: (
        list  # (venue ms, signed resting price, traded quantity, exact microseconds)
    )
    resets: tuple = ()
    invalid: bool = False


def price_key(yes, px):
    return px if yes else -px


def restore(seed, keys, changes):
    result = {k: seed[k].copy() for k in ("yes", "no")}
    for key, d in zip(keys, changes):
        k, p = ("yes" if key > 0 else "no"), int(abs(key))
        level = result[k].get(p, 0) + int(d)
        if level < 0:
            return None
        if level:
            result[k][p] = level
        else:
            result[k].pop(p, None)
    return result


def admission(w, lag, *, before=False):
    """Use receipt-time information for the submitted bid, venue time for admission."""
    use = w.venue < lag if before else w.venue <= lag
    adjust = use.astype(np.int8) - (w.receipt <= 0).astype(np.int8)
    include = np.flatnonzero(adjust)
    if not len(include):
        return w.seed
    # Group changes by price. Reversing a prefix one row at a time could
    # temporarily create a negative size unrelated to either endpoint.
    keys, idx = np.unique(w.level[include], return_inverse=True)
    corrections = np.zeros(len(keys), dtype=np.int64)
    np.add.at(corrections, idx, w.delta[include] * adjust[include])
    return restore(w.seed, keys, corrections)


def empty_row(w, side, lag, horizon, status):
    return dict(
        sample=w.label,
        lead=w.lead,
        side=side,
        lag_ms=lag,
        seconds=horizon,
        day=w.day,
        key=w.key,
        status=status,
        admitted=0,
        ahead=0,
        touches=0,
        printed=0,
        matched=0,
        receipt_matched=0,
        ambiguous=0,
        minimum=0,
        strict=0,
        empty=0,
        naive=0,
        mechanical=0,
        lower=0,
        upper=0,
        no_cancel=0,
        touch_net=0,
        lo_net=0,
        hi_net=0,
        uncertain=0,
        clock_ties=0,
        window_start_ties=0,
        receipt_aggregate_failure=0,
        exact_trades=0,
        exact_matched=0,
        exact_receipt_matched=0,
        exact_venue_failure=0,
        order_changes=0,
        available=0,
        removed=0,
        near_tie=0,
        prefix_valid=0,
        pre_lower=0,
        prefix_totals=0,
        matched_inferior=0,
        inferior=0,
        beyond=0,
        strict_beyond=0,
        late_credit=0,
        conservative_credit=0,
        joint_credit=0,
        pre_min=0,
        pre_max=0,
        late_min=0,
        late_max=0,
        conservative_min=0,
        conservative_max=0,
        joint_min=0,
        joint_max=0,
    )


def before_empty(w, lag, stop, key, q, times, dq, active, near_tie):
    """Preserve only credit compelled strictly before first depletion.

    The optional through stress is separate. It additionally assumes that
    worse-price executions can be reallocated by ordinary price priority.
    """
    first = times[np.flatnonzero(q + dq.cumsum() == 0)[0]]
    older = times < first
    adverse = Counter(
        (t, k, size)
        for t, k, size, _ in w.trades
        if lag < t < stop and (k > 0) == (key > 0) and abs(k) < abs(key)
    )
    pre = priority_path(
        q,
        zip(times[older].tolist(), dq[older].tolist()),
        [(t, size) for t, size in active if t < first],
        below=any(t < first for t, _, _ in adverse),
    )
    mask = (
        (w.venue > lag)
        & (w.venue < stop)
        & ((w.level > 0) == (key > 0))
        & (abs(w.level) < abs(key))
        & (w.delta < 0)
    )
    reductions = Counter(
        zip(w.venue[mask].tolist(), w.level[mask].tolist(), (-w.delta[mask]).tolist())
    )
    matched = adverse & reductions

    def qualifies(buffer):
        return matched == adverse and any(
            size >= UNIT and max(first, lag + buffer) < t < stop - buffer
            for t, k, size in matched
        )

    return dict(
        prefix_valid=int(pre.identifiable),
        pre_lower=pre.lower,
        prefix_totals=min(UNIT, max(0, pre.available - q)) if pre.identifiable else 0,
        matched_inferior=sum(matched.values()),
        inferior=sum(adverse.values()),
        beyond=int(qualifies(0)),
        strict_beyond=int(not near_tie and qualifies(1000)),
    )


def estimate(w, lag, horizons=HORIZONS):
    """Credit a tagged unit only after matching price, side, size, time and multiplicity."""
    start = w.seed and top(w.seed)
    signal = w.signal
    arr = admission(w, lag) if start else None
    # An absent/crossed signal or submission book is a documented skip.
    if not signal or signal[0] + signal[1] == UNIT or not start:
        status = "tie" if signal and signal[0] + signal[1] == UNIT else "no_signal"
        for side in ("favorite", "underdog"):
            for h in horizons:
                yield empty_row(w, side, lag, h, status)
        return
    fav = signal[0] + signal[1] > UNIT
    for side, y in [("favorite", fav), ("underdog", not fav)]:
        px = start[0] if y else UNIT - start[1]
        price = price_key(y, px)
        payout = w.payout if y else UNIT - w.payout
        same = w.level == price
        times = w.venue[same]
        recv = w.receipt[same]
        dq = w.delta[same]
        trades = [(t, qty, us) for t, k, qty, us in w.trades if k == price]
        lowerprice = [t for t, k, qty, us in w.trades if (k > 0) == y and abs(k) < px]
        order = top(arr)
        q = arr["yes" if y else "no"].get(px, 0) if arr else 0
        ask = (order[1] if y else UNIT - order[0]) if order else 0
        for horizon in horizons:
            stop = lag + 1000 * horizon
            row = empty_row(w, side, lag, horizon, "marketable")
            reset = any(0 < t <= stop * 1000 for t in w.resets)
            if order and px >= ask and not w.invalid and not reset:
                yield row
                continue
            # Exclude the admission and expiry millisecond on both feeds.
            ix = (times > lag) & (times < stop)
            rx = (recv > lag * 1000) & (recv <= stop * 1000)
            active = [(t, size) for t, size, us in trades if lag < t < stop]
            ties = sum(t in (lag, stop) for t, _, _ in trades)
            below = any(lag < t < stop for t in lowerprice)
            outcome = priority_path(
                q,
                zip(times[ix].tolist(), dq[ix].tolist()),
                active,
                below=below,
                reset=reset,
                invalid=w.invalid or not order,
            )
            receipt = Counter(
                (int(m), int(-d)) for m, d in zip(times[rx], dq[rx]) if d < 0
            )
            venue = Counter(
                (int(m), int(-d)) for m, d in zip(times[ix], dq[ix]) if d < 0
            )
            # Reproduce the prior continuous-time tape window to isolate
            # differences between clocks from the complete-ms tie convention.
            exact = Counter(
                (t, size) for t, size, us in trades if lag * 1000 < us < stop * 1000
            )
            inclusive = Counter(
                (int(m), int(-d))
                for m, d in zip(times, dq)
                if d < 0 and lag <= m < stop
            )
            exact_volume = sum(size * n for (_, size), n in exact.items())
            exrem = sum(size * n for (_, size), n in receipt.items())
            room = outcome.upper
            lower = outcome.lower
            naive = min(UNIT, outcome.available)
            lo, hi = pnl_bounds(px, payout, lower, room, w.maker)
            row.update(
                status=outcome.status,
                admitted=int(bool(order) and px < ask),
                ahead=q,
                touches=int(outcome.prints > 0),
                printed=outcome.prints,
                matched=outcome.matched,
                receipt_matched=sum((Counter(active) & receipt).values()),
                ambiguous=outcome.ambiguous_keys,
                minimum=outcome.minimum,
                empty=int(outcome.minimum == 0),
                strict=int(below),
                naive=naive,
                mechanical=outcome.mechanical,
                lower=lower,
                upper=room,
                no_cancel=min(UNIT, max(0, outcome.available - q)),
                touch_net=payout * naive // UNIT - debit(px, naive, w.maker),
                lo_net=lo,
                hi_net=hi,
                uncertain=int(not outcome.identifiable),
                clock_ties=ties,
                window_start_ties=int(any(t == lag for t, _, _ in trades)),
                receipt_aggregate_failure=int(exact_volume > exrem),
                exact_trades=sum(exact.values()),
                exact_matched=sum((exact & inclusive).values()),
                exact_receipt_matched=sum((exact & receipt).values()),
                exact_venue_failure=int(
                    exact_volume > sum(s * n for (_, s), n in inclusive.items())
                ),
                order_changes=int(
                    bool(order) and q != w.seed["yes" if y else "no"].get(px, 0)
                ),
                available=outcome.available,
                removed=outcome.removed,
                near_tie=int(np.any((times == lag) | (times == stop)) or ties > 0),
            )
            row["pre_lower"] = outcome.lower
            row["prefix_totals"] = row["no_cancel"] if outcome.identifiable else 0
            if outcome.status == "exhausted" and row["admitted"]:
                row.update(
                    before_empty(
                        w,
                        lag,
                        stop,
                        price,
                        q,
                        times[ix],
                        dq[ix],
                        active,
                        row["near_tie"],
                    )
                )
            if not 0 <= row["prefix_totals"] <= row["pre_lower"] <= outcome.upper:
                raise ArithmeticError("prefix bounds not nested")
            row["late_credit"] = max(lower, UNIT * row["beyond"])
            row["conservative_credit"] = max(lower, UNIT * row["strict_beyond"])
            row["joint_credit"] = max(row["pre_lower"], row["late_credit"])
            for mode, field in [
                ("pre", "pre_lower"),
                ("late", "late_credit"),
                ("conservative", "conservative_credit"),
                ("joint", "joint_credit"),
            ]:
                a, b = (
                    (lo, hi)
                    if row[field] == lower
                    else pnl_bounds(px, payout, row[field], room, w.maker)
                )
                row[mode + "_min"], row[mode + "_max"] = a, b
            if sum((Counter(active) & venue).values()) != outcome.matched:
                raise ArithmeticError("inconsistent linkage")
            yield row


def nfl_windows(root, folder, mirror=False):
    """Keep original file order. Use only seeded, fully bracketed message windows."""
    import pyarrow.parquet as pq
    import pyarrow.compute as pc

    cache, info = load_states(folder)
    ms, wanted = plan(root, mirror)
    if set(cache) != set(wanted):
        raise ValueError("incomplete day inventory")
    for m in ms:
        tk = m["ticker"]
        per_day = {}
        for lead in (15, 60):
            sig = m["clock"] // 60 * 60 - lead * 60
            t = (sig + 60) * US
            day = iso(t // US)[:10]
            if iso(t // US + 242)[:10] != day or not (
                m["opened"] < sig and sig + 302 < min(m["closed"], m["settle"])
            ):
                raise ValueError("window outside stored trading session")
            if day not in per_day:
                file = root / "kac_l2" / day / (tk + ".parquet")
                tab = pq.ParquetFile(file).read(
                    columns=[
                        "local_timestamp",
                        "timestamp",
                        "event_type",
                        "delta_price",
                        "delta_size",
                        "delta_side",
                    ]
                )
                local = np.maximum.accumulate(
                    tab["local_timestamp"].cast("int64").to_numpy()
                )
                venue = tab["timestamp"].cast("int64").to_numpy()
                per_day[day] = tab, local, venue
            tab, local, venue = per_day[day]
            a, b = local.searchsorted([t - 20 * US, t + 262 * US])
            sub = tab.slice(a, b - a)
            if np.any((venue[:a] >= t) & (venue[:a] < t + 242 * US)) or np.any(
                (venue[b:] >= t) & (venue[b:] < t + 242 * US)
            ):
                raise ValueError("venue record outside buffered receipt interval")
            is_delta = pc.equal(sub["event_type"], "orderbook_delta").to_numpy()
            receipt = local[a:b] - t
            vt = venue[a:b][is_delta] - t
            if np.any(~np.isfinite(vt)) or np.any(vt % 1000):
                raise ValueError("venue timestamp grid")
            signed = np.where(
                pc.equal(sub["delta_side"], "yes").to_numpy()[is_delta], 1, -1
            )

            def ints(col):
                values = sub[col].cast("float64").to_numpy()[is_delta] * UNIT
                if not np.allclose(values, np.rint(values), rtol=0, atol=1e-5):
                    raise ValueError("level precision")
                return np.rint(values).astype(np.int64)

            state = read_state(cache, tk, t)
            sigq = top(read_state(cache, tk, sig * US))
            stem = "tape" if lead == 60 else "tape15"
            tape = parse_prints(
                load(root / stem / (tk + ".json.gz")), tk, sig + 60, 300
            )
            if any(x.is_block is None for x in tape):
                raise ValueError("missing block flag")
            trades = [
                (
                    x.offset_us // 1000,
                    price_key(not x.buyer_yes, x.price(not x.buyer_yes)),
                    x.size_hundredths * 100,
                    x.offset_us,
                )
                for x in tape
                if x.is_block is False
            ]
            yield Window(
                m["event"],
                day,
                "mirror" if mirror else "football",
                lead,
                sigq,
                state,
                m["yes_units"],
                175,
                (vt // 1000).astype(np.int64),
                receipt[is_delta],
                signed * ints("delta_price"),
                ints("delta_size"),
                trades,
                tuple(receipt[~is_delta]),
            )


def replay(windows, horizons=HORIZONS, lags=LAGS):
    return [r for w in windows for lag in lags for r in estimate(w, lag, horizons)]
