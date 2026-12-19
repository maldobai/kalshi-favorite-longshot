"""Retrospective diagnostics and synthetic checks. These are not new trading rules."""

from collections import defaultdict
from itertools import product
import json
import numpy as np
from scipy.stats import t
from .paired import holm
from .replay import write_csv
from .prospective import plan


def band_diagnostics(rows, out):
    bins = defaultdict(list)
    for r in rows:
        if r["family"] == "Sports" and r["timing"] == "pre30":
            bins[95 - r["fav_mid_twice"] // 1000 * 5].append(r)
    if sorted(bins) != list(range(0, 50, 5)):
        raise ValueError("incomplete bands")
    sensitivity = []
    for width, offset in [(7, j) for j in range(7)] + [(14, 0), (14, 7), (1, 0)]:
        summary = []
        for band, items in sorted(bins.items()):
            scores = defaultdict(int)
            counts = defaultdict(int)
            for r in items:
                block = (r["clock"] // 86400 + 3 + offset) // width
                scores[block] += 20000 * r["u_won"] - (20000 - r["fav_mid_twice"])
                counts[block] += 1
            g = len(scores)
            mean = sum(scores.values()) / len(items)
            se = np.sqrt(
                g
                / (g - 1)
                * sum((scores[b] - n * mean) ** 2 for b, n in counts.items())
            ) / len(items)
            raw = 2 * t.sf(abs(mean / se), g - 1) if se > 0 else 1.0
            summary.append(
                dict(
                    days=width,
                    shift=offset,
                    lo=band,
                    n=len(items),
                    wins=sum(q["u_won"] for q in items),
                    groups=g,
                    expected=sum(20000 - q["fav_mid_twice"] for q in items) / 20000,
                    p_two=raw,
                )
            )
        for r, q in zip(summary, holm([x["p_two"] for x in summary])):
            sensitivity.append(dict(**r, holm_10=q))
    write_csv(out / "band_sensitivity.csv", sensitivity)
    # Fixed prices, conditional independence: a calibration diagnostic only.
    items = bins[0]
    dates = np.array([r["clock"] // 86400 for r in items])
    ix = np.argsort(dates, kind="stable")
    p = np.array([20000 - r["fav_mid_twice"] for r in items])[ix] / 20000
    y = np.array([r["u_won"] for r in items])[ix]
    _, start, sizes = np.unique(
        (dates[ix] + 3) // 7, return_index=True, return_counts=True
    )
    g = len(start)
    pr = np.add.reduceat(p, start)

    def score(values):
        diff = np.add.reduceat(values, start, axis=1) - pr
        ave = diff.sum(axis=1) / len(p)
        se = np.sqrt(
            g / (g - 1) * np.square(diff - sizes * ave[:, None]).sum(axis=1)
        ) / len(p)
        return np.divide(ave, se, where=se > 0, out=np.zeros_like(ave))

    rng = np.random.default_rng(86420)
    simulated = np.concatenate(
        [score(rng.random((1000, len(p))) < p) for j in range(500)]
    )
    pmf = np.array([1.0])
    for value in p:
        pmf = np.convolve(pmf, [1 - value, value])
    cutoff = t.ppf(1 - 0.005 / 2, g - 1)
    output = dict(
        simulations=len(simulated),
        seed=86420,
        alpha=0.005,
        successes=int(y.sum()),
        predicted=round(float(p.sum()), 6),
        lowest_price_n=len(p),
        exact_lower=float(pmf[: int(y.sum()) + 1].sum()),
        model_rejection=float(np.mean(abs(simulated) >= cutoff)),
        mc_abs_p=(1 + int(np.sum(abs(simulated) >= abs(score(y[None, :])[0]))))
        / (1 + len(simulated)),
    )
    (out / "rare.json").write_text(json.dumps(output, indent=2) + "\n")


def synthetic_trials(out):
    """Evaluate a fixed grid of break-even and positive alternatives, never market outcomes."""
    rule = plan()
    rng = np.random.default_rng(19419)
    f = np.array(rule["betting_fractions"])
    px = 0.4975
    result = []
    # Binomial independent weeks, also a common outcome per week (maximum dependence).
    for weeks, n in [(30, 7), (60, 7), (100, 5)]:
        for case in ("independent", "within_week_common"):
            for mu in (0.0, 0.01, 0.05, 0.10):
                nr = 40000
                passes = 0
                for _ in range(nr // 1000):
                    wins = rng.binomial(
                        n if case == "independent" else 1, px + mu, (1000, weeks)
                    )
                    if case != "independent":
                        wins *= n
                    cash = wins - px * n
                    products = np.prod(1 + cash[:, :, None] * f / (n * px), axis=1)
                    passes += np.sum(
                        (products.mean(axis=1) > 20.0)
                        & (cash.sum(axis=1) > 0.01 * weeks * n)
                    )
                result.append(
                    dict(
                        case=case,
                        weeks=weeks,
                        entries=weeks * n,
                        mean_c=100 * mu,
                        reps=nr,
                        passes=int(passes),
                        rate=passes / nr,
                    )
                )
    write_csv(out / "protocol_power.csv", result)
    # The old t rule can reject under only three active outcomes. Exact enumeration.
    size = 0.0
    for path in product((0, 1), repeat=3):
        weekly = np.zeros(30)
        weekly[:3] = np.array(path) - px
        se = weekly.std(ddof=1) / np.sqrt(30)
        p = t.sf(weekly.mean() / se, 29)
        if p < 0.05 and weekly.sum() > 0.03:
            size += px ** sum(path) * (1 - px) ** (3 - sum(path))
    if not np.isclose(size, px**3):
        raise ArithmeticError("sparse benchmark changed")


def run(rows, out):
    band_diagnostics(rows, out)
    synthetic_trials(out)
    sports = [x for x in rows if x["timing"] == "pre30"]
    nba = [
        x for x in sports if x["series"] == "KXNBAGAME" and x["fav_mid_twice"] < 11000
    ]
    excluded = {x["ticker"] for x in nba}
    records = []
    for key, subset in (
        ("sports", sports),
        ("nba", nba),
        ("remainder", [x for x in sports if x["ticker"] not in excluded]),
    ):
        for scenario in ("net", "cents", "direct"):

            def ret(s):
                pnl = sum(r[s + "_" + scenario] for r in subset)
                return 100 * pnl / (10000 * sum(r[s + "_won"] for r in subset) - pnl)

            records.append(
                dict(
                    pool=key,
                    scheme=scenario,
                    n=len(subset),
                    gross_u=sum(r["u_net"] + r["u_fee"] for r in subset) / 10000,
                    f=ret("f"),
                    u=ret("u"),
                    difference_pp=ret("u") - ret("f"),
                )
            )
    write_csv(out / "influence.csv", records)
