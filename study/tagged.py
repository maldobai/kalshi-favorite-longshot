"""External mechanism check on the five LOBSTER Nasdaq ten-level demo files.

Order IDs are used for censoring and the outcome label only. Each probe
is a first share in an observed submission, not hypothetical extra volume.
"""

from collections import Counter, defaultdict
import hashlib
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from .replay import write_csv

SYMBOLS = ("AAPL", "AMZN", "GOOG", "INTC", "MSFT")
NS = 10**9


def first_share(initial, size, signed, executed):
    """ID-free binary endpoints, with the observed order counted in the book.

    Compare first-share credit against an existing queue. The aggregate
    order flow is observed through the end of the price spell. Cancellations
    at the back are constrained by displayed size. Treat all added size,
    including the tag itself, as possible back capacity for an outer bound.
    """
    if initial <= 0 or size <= 0:
        raise ValueError("expected a join")
    if not len(signed):
        return False, False, False, False, False
    depth = initial + size + np.cumsum(signed)
    if np.any(depth < 0):
        raise ValueError("unreconciled price path")
    a = np.where(executed, -signed, 0).cumsum()
    r = np.maximum(0, -signed).cumsum()
    touch = bool(a[-1])
    naive = bool(a[-1] > initial)
    total = bool(touch and r[-1] > initial)
    hi = bool(np.any(executed & (r > initial)))
    # After any prefix j, at most B_j visible shares can still be ahead.
    lo = bool(naive or np.any(a[-1] - a > depth))
    if not naive <= lo <= hi <= total <= touch:
        raise ArithmeticError("invalid first-share order")
    return touch, naive, total, lo, hi


def read_symbol(archive, symbol):
    with ZipFile(archive) as z:

        def read(kind, usecols=None):
            filename = f"{symbol}_2012-06-21_34200000_57600000_{kind}_10.csv"
            with z.open(filename) as f:
                return np.loadtxt(f, delimiter=",", usecols=usecols)

        messages = read("message")
        # Best prices and sizes plus the outermost visible level on each side.
        quotes = read("orderbook").astype(np.int64)
    if messages.shape != (len(quotes), 6):
        raise ValueError("book/message alignment")
    times = np.rint(messages[:, 0] * NS).astype(np.int64)
    if np.any(np.diff(times) < 0):
        raise ValueError("message times out of order")
    fields = messages[:, 1:].astype(np.int64)
    if not np.array_equal(fields, messages[:, 1:]):
        raise ValueError("noninteger share amounts")
    return times, fields, quotes


def evaluate_symbol(archive, symbol, followups=None):
    times, fields, quotes = read_symbol(archive, symbol)
    event, oid, qty, px, direction = fields.T
    ask, asz, bid, bsz, ask10, asz10, bid10, bsz10 = quotes[
        :, [0, 1, 2, 3, 36, 37, 38, 39]
    ].T
    buy = direction == 1
    best = np.where(buy, bid, ask)
    depth = np.where(buy, bsz, asz)
    prior = np.where(buy, np.roll(bid, 1), np.roll(ask, 1))
    ahead = np.where(buy, np.roll(bsz, 1), np.roll(asz, 1))
    valid = (bid > 0) & (ask > bid) & (bsz > 0) & (asz > 0)
    joined = (event == 1) & np.roll(valid, 1) & (px == prior) & (ahead > 0) & (qty > 0)
    joined[0] = False
    # Select the first candidate before any subsequent message is inspected.
    candidates = np.flatnonzero(joined)
    key = 2 * (times[candidates] // NS) + buy[candidates]
    first = candidates[np.sort(np.unique(key, return_index=True)[1])]
    stops = np.searchsorted(times, times[first] + 60 * NS)
    # A departure from the top ten is censoring, even when the level returns.
    halts = np.flatnonzero(np.isin(event, [6, 7]))
    by_price = defaultdict(list)
    cancels = defaultdict(list)
    for k in np.flatnonzero((event >= 1) & (event <= 4)):
        by_price[int(direction[k] * px[k])].append(k)
        if event[k] in (2, 3):
            cancels[oid[k]].append(k)
    references = Counter(oid[event == 1])
    indices = {k: np.asarray(v, dtype=np.int64) for k, v in by_price.items()}
    out = Counter(messages=len(times), joins=int(joined.sum()), selected=len(first))
    for i, stop in zip(first, stops):
        if not valid[i] or best[i] != px[i] or depth[i] != ahead[i] + qty[i]:
            out["bad_join"] += 1
            continue
        reason = "session" if stop == len(times) else "horizon"
        for n in cancels.get(oid[i], ()):
            if i < n < stop:
                stop = n
                reason = "cancel"
                break
        h = np.searchsorted(halts, i + 1)
        if h < len(halts) and halts[h] < stop:
            stop = halts[h]
            reason = "halt"
        window = slice(i + 1, stop)
        outer = (
            (bid10[window] > px[i]) & (bsz10[window] > 0)
            if buy[i]
            else (ask10[window] < px[i]) & (asz10[window] > 0)
        )
        if outer.any():
            stop = i + 1 + int(np.argmax(outer))
            reason = "visibility"
        keys = indices[int(direction[i] * px[i])]
        j, k = np.searchsorted(keys, [i + 1, stop])
        seq = keys[j:k]
        change = np.where(event[seq] == 1, qty[seq], -qty[seq])
        levels = depth[i] + change.cumsum()
        hit_zero = np.flatnonzero(levels <= 0)
        if len(hit_zero):
            n = hit_zero[0] + 1
            seq = seq[:n]
            change = change[:n]
            levels = levels[:n]
            reason = "depletion"
        if np.any(levels < 0):
            out["bad_path"] += 1
            continue
        executed = event[seq] == 4
        truth = bool(np.any(executed & (oid[seq] == oid[i])))
        touch, naive, coarse, lo, hi = first_share(ahead[i], qty[i], change, executed)
        if followups is not None:
            # Earlier endpoints are strict prefixes of the same exposure,
            # including the original own-cancellation censoring rule.
            for horizon in (1, 5, 15, 60):
                limit = np.searchsorted(times[seq], times[i] + horizon * NS)
                used = seq[:limit]
                filled = bool(np.any(executed[:limit] & (oid[used] == oid[i])))
                touch_h, volume_h, coarse_h, lower_h, upper_h = first_share(
                    ahead[i], qty[i], change[:limit], executed[:limit]
                )
                followups[symbol, horizon].update(
                    n=1,
                    realized=int(filled),
                    touch=int(touch_h),
                    trade_only=int(volume_h),
                    aggregate_possible=int(coarse_h),
                    forced=int(lower_h),
                    possible=int(upper_h),
                    coarse_miss=int(not volume_h <= filled <= coarse_h),
                    miss_lower=int(lower_h and not filled),
                    miss_upper=int(filled and not upper_h),
                )
        # Audit against the independently stored price-level totals. Retain
        # discrepancies instead of conditioning the sample on forecast success.
        offset = 2 if buy[i] else 0
        reference = np.where(
            quotes[seq, offset::4] == px[i], quotes[seq, offset + 1 :: 4], 0
        ).sum(axis=1)
        mismatch = not np.array_equal(levels, reference)
        out["book_mismatch"] += int(mismatch)
        if truth > hi or lo > truth:
            out["violation_book_mismatch"] += int(mismatch)
            out["violation_id_reused"] += int(references[oid[i]] != 1)
        out["coarse_miss"] += int(not naive <= truth <= coarse)
        out["n"] += 1
        out["stop_" + reason] += 1
        out["realized"] += int(truth)
        out["touch"] += int(touch)
        out["trade_only"] += int(naive)
        out["aggregate_possible"] += int(coarse)
        out["forced"] += int(lo)
        out["possible"] += int(hi)
        out["miss_upper"] += int(truth and not hi)
        out["miss_lower"] += int(lo and not truth)
        out["positive_ambiguous"] += int(truth and hi and not lo)
        out["ambiguous"] += int(hi and not lo)
        out["touch_false"] += int(touch and not truth)
        out["naive_misses"] += int(truth and not naive)
        out["naive_false"] += int(naive and not truth)
        out["execution_before_cancel"] += int(truth and reason == "cancel")
        if reason == "horizon":
            out["fixed_realized"] += int(truth)
            out["fixed_possible"] += int(hi)
            out["fixed_forced"] += int(lo)
            out["fixed_touch"] += int(touch)
            out["fixed_miss"] += int(not lo <= truth <= hi)
    return out


FIELDS = """messages joins selected bad_join bad_path n stop_cancel stop_visibility stop_halt
 stop_session stop_horizon stop_depletion realized touch trade_only aggregate_possible
 forced possible ambiguous positive_ambiguous miss_upper miss_lower touch_false
 naive_misses naive_false execution_before_cancel fixed_realized fixed_possible fixed_forced fixed_touch fixed_miss book_mismatch violation_book_mismatch violation_id_reused coarse_miss""".split()


def run(root, out):
    rows = []
    total = Counter()
    followups = defaultdict(Counter)
    for symbol in SYMBOLS:
        archive = root / (symbol + ".zip")
        counts = evaluate_symbol(archive, symbol, followups)
        rows.append(
            dict(
                symbol=symbol,
                **{k: int(counts[k]) for k in FIELDS},
                sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
            )
        )
        total.update(counts)
        print(symbol, counts["n"], "tagged orders", flush=True)
    rows.append(dict(symbol="All", **{k: int(total[k]) for k in FIELDS}, sha256=""))
    for seconds in (1, 5, 15, 60):
        for symbol in SYMBOLS:
            followups["All", seconds].update(followups[symbol, seconds])
    write_csv(
        out / "tagged_horizons.csv",
        [
            dict(symbol=symbol, seconds=h, **v)
            for (symbol, h), v in sorted(followups.items())
        ],
    )
    write_csv(out / "tagged.csv", rows)
    return rows


if __name__ == "__main__":
    import argparse
    import os

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--source", type=Path, default=os.environ.get("STUDY_LOBSTER"))
    cfg = p.parse_args()
    if cfg.source is None:
        p.error("supply the directory of LOBSTER sample ZIPs")
    cfg.out.mkdir(parents=True, exist_ok=True)
    run(cfg.source, cfg.out)
