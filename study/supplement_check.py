"""Secondary arithmetic for the separately distributed historical supplement."""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rows(name):
    with (ROOT / name).open(newline="") as f:
        return list(csv.DictReader(f))


def check():
    def key(x):
        return x["side"], x["lag"], x["horizon"]

    bins = rows("evidence/supplement/time_bins.csv")
    risk = rows("evidence/supplement/influence.csv")
    source = {
        (r["side"], r["lag_ms"], r["seconds"]): r
        for r in rows("tables/path_increment.csv")
        if r["sample"] == "bitcoin"
    }
    if (
        len(source) != len(bins)
        or set(source) != {key(r) for r in bins}
        or len(source) != 28
    ):
        raise ValueError("calendar mismatch")
    for x in bins:
        y = source[key(x)]
        v = [
            float(x[f])
            for f in ("total", "ms5000", "ms1000", "ms100", "ms10", "ms1", "path")
        ]
        if v != sorted(v) or not (
            0 <= v[0] == float(y["prefix_totals"])
            and v[-1] == float(y["prefix"]) <= float(y["ordered_high"])
        ):
            raise ValueError("invalid binned quantities")
    modes = ("pre", "late", "conservative", "joint")
    if len(risk) != 112 or {(key(x), x["mode"]) for x in risk} != {
        (k, m) for k in source for m in modes
    }:
        raise ValueError("incomplete cash analysis")
    for r in risk:
        a = source[key(r)]
        n = int(r["n"])
        u = float(r["upper"])
        lo, hi = float(r["drop_min"]), float(r["drop_max"])
        # Each omission drops one summand, so the average of the omitted
        # totals equals (n-1)/n times the original sum.
        positives = int(r["positive_drops"])
        if not (
            u == float(a[r["mode"] + "_max"])
            and n == int(a["n"])
            and 0 <= positives <= n
            and lo - 1e-9 <= (n - 1) * u / n <= hi + 1e-9
            and (lo > 0) == (positives == n)
            and (hi > 0) == (positives > 0)
        ):
            raise ValueError("inconsistent cash deletion check")
    print("Verified 28 timing comparisons and 112 cash sensitivity rows.")


if __name__ == "__main__":
    check()
