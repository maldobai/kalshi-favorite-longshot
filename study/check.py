"""Recompute published arithmetic and family-wise corrections without raw market data."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

from . import queue_check, order_check
from .validation import check_paired, check_portfolios, check_screen

TABLES = Path(__file__).resolve().parents[1] / "tables"
CLOCKS = {
    "Sports": "pre30",
    "Crypto": "minute5",
    "Weather": "local10",
    "Equity": "ny13",
}


def rows(name):
    with (TABLES / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def same(a, b, tol=1e-6):
    if not math.isclose(float(a), float(b), rel_tol=0, abs_tol=tol):
        raise ValueError(f"Failed comparison {a} != {b}")


def select(rows, **kwargs):
    subset = [r for r in rows if all(r[k] == v for k, v in kwargs.items())]
    if len(subset) != 1:
        raise ValueError(f"Non-unique selection {kwargs}")
    return subset[0]


def resample(profits, counts, tag):
    import numpy as np

    seed = int.from_bytes(hashlib.sha256(tag.encode()).digest()[:4], "big")
    k = len(counts)
    indices = np.random.default_rng(seed).integers(
        0, k, size=(10_000, k), dtype=np.int32
    )
    values = (
        np.array(profits)[indices].sum(axis=1)
        / np.array(counts)[indices].sum(axis=1)
        / 100
    )
    return np.quantile(values, [0.025, 0.975])


def fingerprints(study):
    index = study["aggregate_sha256"]
    names = {
        p.name
        for p in TABLES.iterdir()
        if p.suffix in (".csv", ".json") and p.name != "study.json"
    }
    if not index or names != set(index):
        raise ValueError("unexpected table inventory")
    for name, h in index.items():
        if hashlib.sha256((TABLES / name).read_bytes()).hexdigest() != h:
            raise ValueError("aggregate changed: " + name)
    raw = json.loads((TABLES / "inputs.json").read_text())
    design = hashlib.sha256(
        (TABLES.parent / "docs/original-design.md").read_bytes()
    ).hexdigest()
    if hashlib.sha256(design.encode("ascii")).hexdigest() != raw["design"]["sha256"]:
        raise ValueError("historical design changed")
    audit = json.loads((TABLES / "nfl_audit.json").read_text())
    same(audit["files"], raw["nfl_depth"]["files"])
    same(audit["files"], audit["closing_verified"])
    same(audit["games"], audit["matched"] + audit["without_pair"])
    same(audit["games"] * 4, raw["nfl_trades"]["files"])
    same(study["source_checks"], study["paired_market_times"])


def verify(bootstrap=False):
    study = json.loads((TABLES / "study.json").read_text())
    check_portfolios(rows, select, same)
    check_screen(rows, same, study, bootstrap)
    families = rows("families")
    weekly = rows("weekly")
    series = rows("series")
    cov = rows("coverage")
    friction = rows("frictions")
    tests = rows("search")
    same(len(series), study["series"])
    same(sum(int(x["n"]) for x in series), study["primary"])
    same(sum(int(x["eligible"]) for x in cov), study["eligible"])
    same(sum(int(x["observations"]) for x in rows("sports_bands")), 22111)
    for f, t in CLOCKS.items():
        cut = select(cov, family=f)
        same(
            int(cut["eligible"]),
            sum(int(cut[k]) for k in ("missing", "invalid", "tie", "signals")),
        )
        same(int(cut["paired"]) + int(cut["no_entry"]), cut["signals"])
        subset = sorted(
            (r for r in weekly if r["family"] == f), key=lambda x: int(x["period"])
        )
        check_paired(subset, rows("paired"), f, select, same, bootstrap)
        counts = [int(r["n"]) for r in subset]
        same(sum(counts), cut["paired"])
        for label, tag in [("favorite", "f"), ("underdog", "u")]:
            line = select(families, family=f, time=t, side=label, sample="all")
            same(line["trades"], sum(counts))
            same(line["blocks"], len(counts))
            px = [int(r[tag + "_ask_units"]) for r in subset]
            fees = [int(r[tag + "_fee_units"]) for r in subset]
            wins = [
                int(r["favorite_wins"])
                if tag == "f"
                else int(r["n"]) - int(r["favorite_wins"])
                for r in subset
            ]
            profits = [w * 10_000 - p - c for w, p, c in zip(wins, px, fees)]
            same(sum(wins), line["wins"])
            same(sum(profits) / 10_000, line["pnl"])
            same((sum(px) + sum(fees)) / 10_000, line["spend"])
            same(sum(fees) / 10_000, line["fees"])
            roi = 100 * sum(profits) / (sum(px) + sum(fees))
            same(roi, line["roi_pct"])
            z = select(friction, group=f, side=label)
            same(z["ask_free_roi_pct"], 100 * (sum(profits) + sum(fees)) / sum(px))
            same(
                z["net_c"],
                float(z["edge_mid_c"])
                - sum(float(z[k]) for k in ("movement_c", "half_spread_c", "fee_c")),
            )
            same(z["net_c"], sum(profits) / 100 / sum(counts))
            same(
                sum(float(r[tag + "_pnl"]) for r in series if r["family"] == f),
                line["pnl"],
            )
            if bootstrap:
                lo, hi = resample(profits, counts, f"All {f}.{t}.all.all")
                same(lo, line["ci_low_c"])
                same(hi, line["ci_high_c"])
            print(
                f"{f:9} {label:8} {sum(counts):6,} trades   {roi:+6.2f}%   net {sum(profits) / 10000:+9.4f}"
            )
    m = len(tests)
    same(m, study["tests"])
    corrected = 0
    for i, z in enumerate(sorted(tests, key=lambda x: float(x["p"]))):
        corrected = min(1, max(corrected, (m - i) * float(z["p"])))
        same(corrected, z["adjusted"], 2e-5)
    same(sum(not r["screen_failures"] for r in tests), study["passed"])
    same(
        sum(r["screen_failures"] == "multiple_tests" for r in tests),
        study["all_but_holm"],
    )
    for r in rows("passive"):
        same(
            r["signals"],
            sum(
                int(r[k]) for k in ("rejected", "through", "touch_only", "no_evidence")
            ),
        )
        same(float(r["strict_spend"]) + float(r["strict_pnl"]), r["strict_wins"])
        same(float(r["strict_pnl"]) + float(r["maker_fees"]), r["free_pnl"])
        same(float(r["strict_pnl"]) * 100 / int(r["signals"]), r["per_signal_c"])
    nb = select(rows("nba"), sample="main", lead="30", leg="0")
    same(nb["net"], select(rows("selection"), group="KXNBAGAME")["all_net"])
    same(nb["n"], select(friction, group="NBA_band", side="underdog")["n"])
    base = TABLES.parent
    for line in (
        (base / "protocol/SHA256SUMS").read_text()
        + (base / "protocol/amendment.sha256").read_text()
    ).splitlines():
        h, path = line.split()
        if hashlib.sha256((base / path).read_bytes()).hexdigest() != h:
            raise ValueError("future plan changed")
    order_check.check(
        rows, select, same, json.loads((TABLES / "inputs.json").read_text())
    )
    fingerprints(study)
    queue_check.check(
        rows,
        select,
        same,
        *(
            json.loads((TABLES / (x + ".json")).read_text())
            for x in ["priority_audit", "bitcoin_audit", "rare"]
        ),
        bootstrap,
    )
    print(
        "Matched queue horizons, clock counts, tagged-order checks and weekly exposure."
    )
    print(
        "Reconciled equity endpoints, release counts, error costs and pre-depletion gains."
    )
    print("Verified", len(weekly), "weekly aggregates and", m, "adjusted tests.")
    if bootstrap:
        print(
            "All eight primary intervals and paired weekly and fortnightly bootstraps match."
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--bootstrap",
        action="store_true",
        help="Recompute paired intervals and screening tests with NumPy and SciPy",
    )
    verify(p.parse_args().bootstrap)
