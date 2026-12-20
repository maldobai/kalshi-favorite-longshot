"""Incremental Bitcoin timing and leave-one-window diagnostics for the private supplement."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import os
import numpy as np
from .stage_itch import read, check_folder
from .price_panels import write
from .bitcoin import windows
from .paths import admission, HORIZONS, LAGS
from .priority import UNIT

WIDTHS = (1, 10, 100, 1000, 5000)
MODES = ("pre", "late", "conservative", "joint")


def coarsen(q, times, depth, prints, lag, stop):
    """Only evaluate Q minus displayed volume minus past trades at bin ends."""
    qty = sum(size for t, size in prints if lag < t < stop)
    prefix = Counter()
    for t, amount in prints:
        if lag < t < stop:
            prefix[int(t)] += int(amount)
    measures = Counter(total=min(UNIT, max(0, qty - q)))
    prior = 0
    for i, t in enumerate(times):
        if i + 1 < len(times) and t == times[i + 1]:
            continue
        prior += prefix.pop(int(t), 0)
        low = min(UNIT, max(0, qty - prior - int(depth[i]), measures["total"]))
        for width in WIDTHS:
            if (
                i + 1 == len(times)
                or (t - lag - 1) // width != (times[i + 1] - lag - 1) // width
            ):
                k = "ms" + str(width)
                measures[k] = max(measures[k], low)
    if prefix:
        raise ValueError("execution did not match a price change")
    for width in WIDTHS:
        measures["ms" + str(width)] = max(
            measures["ms" + str(width)], measures["total"]
        )
    return measures


def run(btc, private, out):
    panel, audit = windows(btc)
    raw = [r for r in read(private / "priority_ledger.csv") if r["sample"] == "bitcoin"]
    if len(raw) != audit["seeded"] * 2 * len(LAGS) * len(HORIZONS):
        raise ValueError("incomplete sensitivity roster")
    ledger = {
        (x["key"], x["side"], int(x["lag_ms"]), int(x["seconds"])): x for x in raw
    }
    totals = defaultdict(Counter)
    deletion = defaultdict(list)
    for item in panel:
        fav = sum(item.signal[:2]) > UNIT
        for side, yes in [("favorite", fav), ("underdog", not fav)]:
            price = max(item.seed["yes" if yes else "no"])
            key = price if yes else -price
            mask = item.level == key
            times = item.venue[mask]
            changes = item.delta[mask]
            prints = [(t, q) for t, k, q, _ in item.trades if k == key]
            for lag in LAGS:
                book = admission(item, lag)
                q = book["yes" if yes else "no"].get(price, 0)
                for h in HORIZONS:
                    k = (side, lag, h)
                    r = ledger[(item.key, *k)]
                    own = totals[k]
                    own.update(n=1, path=int(r["pre_lower"]))
                    for mode in MODES:
                        deletion[(*k, mode)].append(int(r[mode + "_max"]))
                    if r["status"] in ("marketable", "no_level"):
                        if int(r["pre_lower"]) or int(r["prefix_totals"]):
                            raise ValueError("unavailable credit")
                        continue
                    if not (
                        r["status"] in ("linked", "exhausted") and int(r["ahead"]) == q
                    ):
                        raise ValueError("unexpected path")
                    stop = lag + h * 1000
                    valid = (times > lag) & (times < stop)
                    t = times[valid]
                    depth = q + changes[valid].cumsum()
                    if r["status"] == "exhausted":
                        stop = t[np.flatnonzero(depth == 0)[0]]
                        t, depth = t[t < stop], depth[t < stop]
                    z = coarsen(q, t, depth, prints, lag, stop)
                    order = (
                        [int(r["pre_lower"])]
                        + [z["ms" + str(ms)] for ms in WIDTHS]
                        + [z["total"]]
                    )
                    if any(a < b for a, b in zip(order, order[1:])) or z[
                        "total"
                    ] != int(r["prefix_totals"]):
                        raise ValueError("non-nested lower bound")
                    own.update(z)
    lines = []
    limits = []
    for k, x in sorted(totals.items()):
        fields = dict(side=k[0], lag=k[1], horizon=k[2])
        keys = ["total"] + ["ms" + str(z) for z in reversed(WIDTHS)] + ["path"]
        lines.append(dict(**fields, n=x["n"], **{m: x[m] / UNIT for m in keys}))
        for mode in MODES:
            values = deletion[(*k, mode)]
            high = sum(values)
            minus = [high - z for z in values]
            limits.append(
                dict(
                    **fields,
                    mode=mode,
                    n=len(values),
                    upper=high / UNIT,
                    drop_min=min(minus) / UNIT,
                    drop_max=max(minus) / UNIT,
                    positive_drops=sum(x > 0 for x in minus),
                )
            )
    write(out / "time_bins.csv", lines)
    write(out / "influence.csv", limits)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, required=True)
    args = cli.parse_args()
    os.umask(0o077)
    root = check_folder(args.work)
    run(
        Path(os.environ["STUDY_BTC_BOOKS"]),
        root / "main",
        check_folder(root / "supplement"),
    )
