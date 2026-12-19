"""Score paired portfolio returns with date-block uncertainty and family-wise checks."""

import csv
import hashlib
from collections import defaultdict

import numpy as np
from scipy.stats import t as student

from .replay import CENT, PRIMARY, UNIT, write_csv
from .storage import iso

REPS = 10000
FOLDS = ["early", "validation", "holdout"]


def read_pairs(p):
    rows = []
    with p.open() as f:
        for r in csv.DictReader(f):
            rows.append(
                {
                    k: (
                        v
                        if k
                        in ("series", "family", "event", "ticker", "timing", "fold")
                        else None
                        if not v
                        else float(v)
                        if k == "volume"
                        else int(v)
                    )
                    for k, v in r.items()
                }
            )
    return rows


def drawdown(a):
    cum = np.r_[0, np.cumsum(a)]
    return float((np.maximum.accumulate(cum) - cum).max())


def bucket(values, by):
    return np.bincount(np.unique(by, return_inverse=True)[1], weights=values)


def interval(pnl, day, seed, nrep=REPS):
    """Bootstrap the per-trade mean as a ratio of sums, keeping complete blocks intact."""
    if not len(pnl):
        return dict(block="none", blocks=0, low=None, high=None, p=1.0)
    use_weeks = day.max() - day.min() >= 56
    labels = (day + 3) // 7 if use_weeks else day
    _, ix, counts = np.unique(labels, return_inverse=True, return_counts=True)
    totals = np.bincount(ix, weights=pnl)
    k = len(totals)
    info = dict(
        block="week" if use_weeks else "day", blocks=k, low=None, high=None, p=1.0
    )
    if k < 4:
        return info
    # Cluster-robust standard error for a mean with unequal block sizes.
    residual = totals - counts * pnl.mean()
    se = np.sqrt((k / (k - 1)) * np.dot(residual, residual)) / len(pnl)
    if se > 1e-9:
        info["p"] = float(student.sf(pnl.mean() / se, k - 1))
    if nrep > 0:
        rng = np.random.default_rng(seed)
        ix = rng.integers(0, k, size=(nrep, k), dtype=np.int32)
        means = totals[ix].sum(axis=1) / counts[ix].sum(axis=1)
        low, high = np.quantile(means, [0.025, 0.975])
        info.update(low=float(low), high=float(high))
    return info


def risk(rows, side):
    # Assume all independent tickets can be financed. Group simultaneous settlements.
    moves = defaultdict(int)
    pnl = defaultdict(int)
    for r in rows:
        cost = r[side + "_ask"] + r[side + "_fee"]
        moves[r["entry"]] += cost
        moves[r["settled"]] -= cost
        pnl[r["settled"]] += r[side + "_net"]
    outstanding = np.cumsum([moves[t] for t in sorted(moves)])
    assert outstanding[-1] == 0 and np.min(outstanding) >= 0
    return round(drawdown([pnl[t] for t in sorted(pnl)]) / UNIT, 4), round(
        float(outstanding.max()) / UNIT, 4
    )


def stats(rows, side, scenario, full=False, nrep=REPS):
    tag = side + "_"

    def arr(field):
        return np.array([r[tag + field] for r in rows], dtype=np.int64)

    won = arr("won")
    px = arr("ask")
    fee = arr("fee")
    net = arr("net")
    cost = px + fee
    assert np.all(net + cost == won * UNIT)
    n = len(rows)
    dates = np.array([r["clock"] // 86400 for r in rows])
    week = (dates + 3) // 7
    wk = bucket(net, week)
    nwin = int(won.sum())
    mid = np.array([r["fav_mid_twice"] for r in rows]) / (2 * UNIT)
    if side == "u":
        mid = 1 - mid
    info = dict(
        trades=n,
        events=len({r["event"] for r in rows}),
        wins=nwin,
        first=iso(int(dates.min()) * 86400)[:10],
        last=iso(int(dates.max()) * 86400)[:10],
        win_pct=nwin / n * 100,
        mid_pct=float(mid.mean() * 100),
        avg_ask_c=px.mean() / CENT,
        avg_fee_c=fee.mean() / CENT,
        break_even_pct=cost.mean() / CENT,
        avg_net_c=net.mean() / CENT,
        spend=cost.sum() / UNIT,
        gross=(net + fee).sum() / UNIT,
        fees=fee.sum() / UNIT,
        pnl=net.sum() / UNIT,
        roi_pct=100 * net.sum() / cost.sum(),
        worst_week=wk.min() / UNIT,
        best_week=wk.max() / UNIT,
        net_without_best_week=(net.sum() - wk.max()) / UNIT,
        positive_weeks=int((wk > 0).sum()),
        weeks=len(wk),
    )
    seed = int.from_bytes(hashlib.sha256(scenario.encode()).digest()[:4], "big")
    cf = interval(net / CENT, dates, seed, nrep)
    info.update(
        block=cf["block"],
        blocks=cf["blocks"],
        ci_low_c=cf["low"],
        ci_high_c=cf["high"],
        p_one_sided=cf["p"] if min(nwin, n - nwin) >= 5 else 1.0,
    )
    for mode in (
        "immediate",
        "adverse",
        "standard",
        "cents",
        "direct",
        "uniform",
        "per100",
    ):
        info["net_" + mode] = arr(mode).sum() / UNIT / (100 if mode == "per100" else 1)
    if full:
        valid = [r for r in rows if r[tag + "delayed2"] is not None]
        missing = len(rows) - len(valid)
        dd, locked = risk(rows, side)
        info.update(
            max_drawdown=dd,
            max_open_cost=locked,
            median_hold_h=float(
                np.median([(r["settled"] - r["entry"]) / 3600 for r in rows])
            ),
            delayed2_trades=n - missing,
            net_delayed2=sum(r[tag + "delayed2"] for r in valid) / UNIT,
            net_matched1=sum(r[tag + "net"] for r in valid) / UNIT,
            brier=float(((mid - won) ** 2).mean()),
            log_loss=float(-np.where(won, np.log(mid), np.log1p(-mid)).mean()),
            avg_spread_c=float(
                np.mean([r["entry_ask"] - r["entry_bid"] for r in rows]) / CENT
            ),
            active_signals=sum(r["volume"] > 0 for r in rows),
            flips=sum(
                1
                for r in rows
                if (r["entry_bid"] + r["entry_ask"] - UNIT)
                * (r["signal_bid"] + r["signal_ask"] - UNIT)
                < 0
            ),
        )
    return info


def variants(rows):
    """Generate the fixed grid for the historical screen."""
    v = defaultdict(list)
    for r in rows:
        halfpoint = r["fav_mid_twice"]
        # Avoid double-counting exact bin boundaries. Last bucket ends just below 100.
        for width in (5, 10):
            low = (halfpoint // (width * 200)) * width
            v[f"fav{low:02d}-{low + width:02d}"].append(r)
        if r["signal_ask"] - r["signal_bid"] <= 100 and r["volume"] > 0:
            v["tight_active"].append(r)
        if r["closest"] and r["family"] in ("Weather", "Equity"):
            v["near_even"].append(r)
    return v


def slim(r):
    return {
        k: round(float(v), 8) if isinstance(v, (float, np.floating)) else v
        for k, v in r.items()
    }


def adjust(trials):
    m = len(trials)
    prev = 0
    for i, r in enumerate(sorted(trials, key=lambda r: r["hold_p_one_sided"])):
        prev = min(1, max(prev, (m - i) * r["hold_p_one_sided"]))
        r["holm_p"] = prev
        checks = dict(
            positive_folds=min(r["early_net"], r["validation_net"], r["hold_pnl"]) > 0,
            enough=r["hold_events"] >= 50 and r["hold_blocks"] >= 4,
            bootstrap=(r["hold_ci_low_c"] or 0) > 0,
            costs=min(r["hold_net_adverse"], r["hold_net_standard"]) > 0,
            diversified=r["hold_best_week"] < 0.5 * r["hold_pnl"],
            multiple_tests=prev < 0.05,
        )
        r["passes"] = int(all(checks.values()))
        r["failures"] = "|".join(k for k, v in checks.items() if not v)


def evaluate(rows, out):
    out.mkdir(exist_ok=True, parents=True)
    base = []
    trials = []
    by = defaultdict(list)
    for r in rows:
        for group in [r["series"], "All " + r["family"]]:
            by[group, r["timing"]].append(r)
    for (group, timing), data in sorted(by.items()):
        fam = data[0]["family"]
        signals = [("all", data)] + sorted(variants(data).items())
        for test, subset in signals:
            key = f"{group}.{timing}.{test}"
            for side, side_name in [("f", "favorite"), ("u", "underdog")]:
                label = dict(
                    group=group,
                    family=fam,
                    time=timing,
                    side=side_name,
                    slice=test,
                    primary=int(timing == PRIMARY[fam] and test == "all"),
                )
                folded = {
                    fold: [r for r in subset if r["fold"] == fold] for fold in FOLDS
                }
                if test == "all":
                    for fold, d in [("all", subset)] + list(folded.items()):
                        if not d:
                            continue
                        base.append(
                            slim(
                                dict(
                                    **label,
                                    sample=fold,
                                    **stats(d, side, key + "." + fold, True),
                                )
                            )
                        )
                h = folded["holdout"]
                if not h:
                    continue
                v = dict(label)
                for period, ss in [
                    ("all", subset),
                    ("early", folded["early"]),
                    ("validation", folded["validation"]),
                ]:
                    v[period + "_n"] = len(ss)
                    v[period + "_net"] = sum(r[side + "_net"] for r in ss) / UNIT
                    v[period + "_spend"] = (
                        sum(r[side + "_ask"] + r[side + "_fee"] for r in ss) / UNIT
                    )
                    v[period + "_roi_pct"] = (
                        100 * v[period + "_net"] / v[period + "_spend"] if ss else None
                    )
                    v[period + "_adverse"] = (
                        sum(r[side + "_adverse"] for r in ss) / UNIT
                    )
                hz = stats(
                    h,
                    side,
                    key + ".holdout",
                    False,
                    REPS if len(h) >= 50 or test == "all" else 0,
                )
                # Integer sufficient statistics for an independent score-test replay.
                dates = [r["clock"] // 86400 for r in h]
                block = defaultdict(lambda: [0, 0])
                for row, day in zip(h, dates):
                    period = (day + 3) // 7 if hz["block"] == "week" else day
                    block[period][0] += 1
                    block[period][1] += row[side + "_net"]
                assert len(block) == hz["blocks"]
                # n times the cluster score is integer in the original cash units.
                pnl = sum(x[1] for x in block.values())
                hz["score_ss"] = sum(
                    (len(h) * cash - count * pnl) ** 2 for count, cash in block.values()
                )
                v.update({"hold_" + k: val for k, val in hz.items()})
                trials.append(v)
    adjust(trials)
    write_csv(out / "summary.csv", base)
    write_csv(out / "screens.csv", list(map(slim, trials)))
    print("Tests", len(trials), "passes", sum(r["passes"] for r in trials))
    for r in base:
        if r["primary"] and r["sample"] == "all":
            print(
                r["group"],
                r["side"],
                r["trades"],
                round(r["pnl"], 2),
                round(r["roi_pct"], 3),
            )
