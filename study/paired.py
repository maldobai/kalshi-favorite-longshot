"""Calendar-paired inference. Keep the two portfolios together in every draw."""

from collections import defaultdict
import hashlib
import numpy as np
from scipy.stats import t as t_dist

from .replay import PRIMARY, write_csv, UNIT, CENT
from .storage import stamp, iso
from .summary import REPS

COMMON = stamp("2026-10-22T00:00:00Z")
METRICS = (
    "gap_pp",
    "net_difference_c",
    "roi_difference_pp",
    "u_net_c",
    "f_net_c",
    "u_return_pct",
    "f_return_pct",
    "gross_u_c",
    "gross_f_c",
)
SCHEMES = (
    ("day", 1, 0),
    ("week", 7, 3),
    ("fortnight", 14, 3),
    ("shifted_fortnight", 14, 10),
)


def vectors(rows):
    """n, twice sum of residuals in units, and both sides' net, cost and fee."""
    return np.asarray(
        [
            [
                1,
                2 * UNIT * r["u_won"] - (2 * UNIT - r["fav_mid_twice"]),
                r["u_net"],
                r["f_net"],
                r["u_ask"] + r["u_fee"],
                r["f_ask"] + r["f_fee"],
                r["u_fee"],
                r["f_fee"],
            ]
            for r in rows
        ],
        dtype=np.int64,
    )


def measures(a):
    n, g, u, f, uc, fc, uf, ff = np.moveaxis(a, -1, 0)
    return np.stack(
        (
            g / (2 * CENT * n),
            (u - f) / (CENT * n),
            100 * (u / uc - f / fc),
            u / (n * CENT),
            f / (n * CENT),
            100 * u / uc,
            100 * f / fc,
            (u + uf) / (CENT * n),
            (f + ff) / (CENT * n),
        ),
        axis=-1,
    )


def resample(totals, seed, reps=REPS):
    """Preserve cluster multiplicities and recompute spend-weighted returns each time."""
    rng = np.random.default_rng(seed)
    n = len(totals)
    if n < 4:
        raise ValueError("less than four occupied blocks")
    out = []
    for j in range(0, reps, 250):
        indices = rng.integers(0, n, size=(min(250, reps - j), n), dtype=np.int32)
        out.append(measures(totals[indices].sum(axis=1)))
    return np.concatenate(out)


def paired(rows, key, scenario, category, schemes=SCHEMES):
    vec = vectors(rows)
    overall = measures(vec.sum(axis=0))
    dates = np.array([r["clock"] // 86400 for r in rows])
    seed = int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big")
    for kind, width, phase in schemes:
        label = (dates + phase) // width
        ids, idx = np.unique(label, return_inverse=True)
        totals = np.zeros((len(ids), vec.shape[1]), dtype=np.int64)
        np.add.at(totals, idx, vec)
        if len(ids) < 4:
            continue  # no inference with fewer than four occupied clusters
        sim = resample(totals, seed)
        lo, hi = np.quantile(sim, [0.025, 0.975], axis=0)
        leave = measures(totals.sum(axis=0) - totals)
        for i, name in enumerate(METRICS):
            yield dict(
                group=category,
                sample=scenario,
                blocking=kind,
                metric=name,
                n=len(rows),
                blocks=len(ids),
                seed=seed,
                estimate=overall[i],
                low=lo[i],
                high=hi[i],
                min_leave_one_out=leave[:, i].min(),
                max_leave_one_out=leave[:, i].max(),
            )


def holm(ps):
    adj = np.empty(len(ps))
    ix = np.argsort(ps)
    adj[ix] = np.minimum(
        1, np.maximum.accumulate(np.asarray(ps)[ix] * np.arange(len(ps), 0, -1))
    )
    return adj


def calibration(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["fav_mid_twice"] // 1000 * 5].append(r)
    tests = []
    for lo, rs in sorted(groups.items(), reverse=True):
        dates = np.asarray([(x["clock"] // 86400 + 3) // 7 for x in rs])
        val = vectors(rs)[:, 1] / (2 * CENT)
        _, idx, count = np.unique(dates, return_inverse=True, return_counts=True)
        totals = np.bincount(idx, weights=val)
        g = len(count)
        se = np.sqrt(g / (g - 1) * np.square(totals - count * val.mean()).sum()) / len(
            rs
        )
        p = 2 * t_dist.sf(abs(val.mean() / se), g - 1) if se else 1.0
        tests.append(
            dict(
                underdog_lo_open=95 - lo,
                underdog_hi=100 - lo,
                n=len(rs),
                weeks=g,
                gap_pp=val.mean(),
                se_pp=se,
                unadjusted_two_sided=p,
            )
        )
    for test, q in zip(tests, holm([r["unadjusted_two_sided"] for r in tests])):
        test["holm_10"] = q
    return tests


def common_split(rows, cutoff=COMMON):
    """Partition by decision time and purge any event crossing the boundary."""
    later = [r for r in rows if r["decision"] >= cutoff]
    before = [r for r in rows if r["decision"] < cutoff]
    crossing = {r["event"] for r in before if r["settled"] >= cutoff} | {
        r["event"] for r in later
    }
    kept = [r for r in before if r["event"] not in crossing]
    assert all(r["settled"] < cutoff for r in kept)
    assert set(x["event"] for x in kept).isdisjoint(r["event"] for r in later)
    return kept, len(before) - len(kept), later


def run(rows, out):
    pools = defaultdict(list)
    for r in rows:
        if r["timing"] == PRIMARY[r["family"]]:
            pools[r["family"]].append(r)
    pools["NBA_band"] = [
        r
        for r in pools["Sports"]
        if r["series"] == "KXNBAGAME" and r["fav_mid_twice"] < 11000
    ]
    results = []
    alignment = []
    for f, rs in pools.items():
        early = [r for r in rs if r["fold"] in {"early", "validation"}]
        late = [r for r in rs if r["fold"] == "holdout"]
        overlap = (
            sum(r["decision"] < max_prior for r in late)
            if (max_prior := max((r["settled"] for r in early), default=0))
            else 0
        )
        kept, purged, fresh = common_split(rs)
        prefix = (
            "KXNBAGAME.pre30.fav50-55"
            if f == "NBA_band"
            else f"All {f}.{PRIMARY[f]}.all"
        )
        for name, subset in [("all", rs), ("holdout", late), ("common_late", fresh)]:
            if name == "common_late" and not kept:
                continue
            results.extend(paired(subset, prefix + "." + name, name, f))
        alignment.append(
            dict(
                group=f,
                earlier=len(early),
                late=len(late),
                late_before_last_prior_settlement=overlap,
                common_cutoff=iso(COMMON),
                before=len(kept),
                purged=purged,
                after=len(fresh),
                full_n=len(rs),
                decision_zero_volume=sum(r["volume"] == 0 for r in rs),
                direction_changes=sum(
                    (r["entry_bid"] + r["entry_ask"] - UNIT)
                    * (r["signal_bid"] + r["signal_ask"] - UNIT)
                    < 0
                    for r in rs
                ),
            )
        )
    write_csv(out / "paired.csv", results)
    write_csv(out / "chronology.csv", alignment)
    write_csv(out / "calibration.csv", calibration(pools["Sports"]))
