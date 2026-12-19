"""Independent ledger checks using exact Decimal, a second read of source fields, and CSV arithmetic."""

import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import ROUND_CEILING
from decimal import Decimal as D
from functools import lru_cache

from .storage import ROOT

DATA = ROOT / "inputs"
U = 10000


def load(p):
    with gzip.open(p, "rb") as f:
        return json.load(f)


def read(p):
    with p.open() as f:
        yield from csv.DictReader(f)


def epoch(x):
    return int(datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp())


@lru_cache(None)
def compute(px, mult, step):
    p = D(px) / U
    fee = D(".07") * D(mult) / 100 * p * (1 - p)
    return int((p + fee).quantize(D(step) / U, rounding=ROUND_CEILING) * U) - px


def verify(out):
    coverage = json.loads((out / "coverage.json").read_text())
    uid = set()
    counted = Counter()
    samples = {}
    totals = defaultdict(Counter)
    cut = {}
    for r in read(out / "pairs.csv"):
        identifier = (r["ticker"], r["timing"])
        assert identifier not in uid
        uid.add(identifier)
        series, key = r["series"], r["timing"]
        counted[series, key] += 1
        entry, settle = int(r["entry"]), int(r["settled"])
        assert entry == int(r["decision"]) + 60 and settle > entry
        sample = r["fold"]
        assert sample in ("purged", "early", "validation", "holdout")
        if sample != "purged":
            bounds = cut.setdefault((series, sample), [entry - 60, settle])
            bounds[0] = min(bounds[0], entry - 60)
            bounds[1] = max(bounds[1], settle)
        a, b = int(r["entry_ask"]), int(r["entry_bid"])
        aq, bq = int(r["signal_ask"]), int(r["signal_bid"])
        assert 0 < b < a < U and 0 < bq < aq < U and aq + bq != U
        assert int(r["f_yes"]) == (aq + bq > U)
        sums = 0
        for side, label in [("f", "favorite"), ("u", "underdog")]:
            yes = bool(int(r[side + "_yes"]))
            assert yes == ((aq + bq > U) if side == "f" else (aq + bq < U))
            cross = a if yes else (U - b)
            assert cross == int(r[side + "_ask"])
            fee = compute(cross, int(r["mult"]), int(r["precision"]))
            assert fee == int(r[side + "_fee"])
            win = int(yes == int(r["yes_won"]))
            assert win == int(r[side + "_won"])
            net = U * win - cross - fee
            assert net == int(r[side + "_net"])
            sums += net + fee
            for group in (series, "All " + r["family"]):
                for sam in ["all"] if sample == "purged" else ["all", sample]:
                    k = (group, key, sam, label)
                    totals[k].update(n=1, wins=win, pnl=net, cost=cross + fee, fees=fee)
        assert sums == b - a
        h = hashlib.sha256((r["ticker"] + key + sample).encode()).hexdigest()
        sid = (series, key, sample)
        if sid not in samples or h < samples[sid][0]:
            samples[sid] = (h, r)
    assert len(uid) == sum(
        t["paired"] for c in coverage.values() for t in c["times"].values()
    )
    for s, vals in coverage.items():
        for key, t in vals["times"].items():
            assert counted[s, key] == t["paired"]
            assert t.get("not_fetched", 0) == 0
        for e, later in [("early", "validation"), ("validation", "holdout")]:
            if (s, e) in cut and (s, later) in cut:
                assert cut[s, e][1] < cut[s, later][0], s
    # Deterministic stratified sample spanning folds, times and series.
    for s in coverage:
        pool = [r for (ser, k, t), (_, r) in samples.items() if ser == s]
        wanted = {r["ticker"] for r in pool}
        src = {}
        for glob in ("recent_*.json.gz", "archive_*.json.gz"):
            for p in (DATA / s).glob(glob):
                for m in load(p)["markets"]:
                    if m["ticker"] in wanted:
                        src[m["ticker"]] = m
        for r in pool:
            m = src[r["ticker"]]
            assert (
                int(r["yes_won"])
                == int(m["result"] == "yes")
                == int(D(m["settlement_value_dollars"]))
            )
            assert (
                epoch(m["open_time"])
                < int(r["decision"])
                < int(r["entry"])
                < epoch(m["close_time"])
            )
            assert int(r["settled"]) == epoch(m["settlement_ts"])
            source = load(DATA / s / "quotes" / (r["ticker"] + ".json.gz"))
            for name, field in [("signal", "decision"), ("entry", "entry")]:
                bar = next(
                    b for b in source["bars"] if b["end_period_ts"] == int(r[field])
                )
                for x in ("bid", "ask"):
                    q = bar["yes_" + x]
                    assert D(q.get("close_dollars") or q["close"]) * U == int(
                        r[name + "_" + x]
                    )
    seen = set()
    for r in read(out / "summary.csv"):
        k = (r["group"], r["time"], r["sample"], r["side"])
        actual = totals[k]
        assert (
            k not in seen
            and actual["n"] == int(r["trades"])
            and actual["wins"] == int(r["wins"])
        )
        seen.add(k)
        for name, attr in [("cost", "spend"), ("fees", "fees"), ("pnl", "pnl")]:
            assert actual[name] == D(r[attr]) * U
        assert abs(100 * actual["pnl"] / actual["cost"] - float(r["roi_pct"])) < 1e-7
    assert set(totals) == seen
    screens = list(read(out / "screens.csv"))
    report = dict(
        series=len(coverage),
        paired_market_times=len(uid),
        settlement_and_quote_samples=len(samples),
        summary_rows=len(seen),
        tests=len(screens),
        passed=sum(int(r["passes"]) for r in screens),
        source_hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                ROOT / "DESIGN.md",
                out / "pairs.csv",
                out / "coverage.json",
                out / "summary.csv",
                out / "screens.csv",
            ]
        },
    )
    (out / "verified.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)
