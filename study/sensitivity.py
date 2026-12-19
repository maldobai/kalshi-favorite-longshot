"""Ranking thresholds, composition sensitivity and missing-data bounds."""

from collections import defaultdict

import numpy as np

from .paired import measures, vectors, METRICS
from .replay import PRIMARY, UNIT, write_csv


def thresholds(n, hits, cpu, cpf):
    """Dollar costs and payout one. Return three different frequency thresholds."""
    if not (n > 0 and 0 <= hits <= n and 0 < cpu <= n and 0 < cpf <= n):
        raise ValueError("outside the binary payout model")
    u, f = cpu / n, cpf / n
    return dict(
        hit_pct=100 * hits / n,
        cash_parity_pct=50 * (1 + u - f),
        roi_parity_pct=100 * u / (u + f),
        u_break_even_pct=100 * u,
        f_break_even_as_u_pct=100 * (1 - f),
    )


def reweight(rs):
    a = vectors(rs)
    subsets = dict(
        all=np.ones(len(rs), dtype=bool),
        positive_volume=np.array([r["volume"] > 0 for r in rs]),
        stable=np.array(
            [
                (r["signal_bid"] + r["signal_ask"] - UNIT)
                * (r["entry_bid"] + r["entry_ask"] - UNIT)
                > 0
                for r in rs
            ]
        ),
    )
    sample = []
    for name, mask in subsets.items():
        if mask.any():
            sample.append(
                dict(
                    weighting=name,
                    n=int(mask.sum()),
                    **dict(zip(METRICS, measures(a[mask].sum(axis=0)))),
                )
            )
    for key, get in [
        ("series", lambda r: r["series"]),
        ("event", lambda r: r["event"]),
        ("date", lambda r: r["clock"] // 86400),
    ]:
        distinct, idx, n = np.unique(
            [get(r) for r in rs], return_inverse=True, return_counts=True
        )
        groups = np.zeros((len(n), a.shape[1]), dtype=np.int64)
        np.add.at(groups, idx, a)
        # One dollar of payout exposure per group. The ROI denominator is still weighted spend.
        sample.append(
            dict(
                weighting="equal_" + key,
                n=len(n),
                **dict(zip(METRICS, measures((groups / n[:, None]).mean(axis=0)))),
            )
        )
        if key == "series":
            for s, group in zip(distinct, groups):
                sample.append(
                    dict(
                        weighting="omit_" + str(s),
                        n=len(rs) - int(group[0]),
                        **dict(zip(METRICS, measures(a.sum(axis=0) - group))),
                    )
                )
    return sample


def run(raw, coverage, out):
    pools = defaultdict(list)
    for r in raw:
        if r["timing"] == PRIMARY[r["family"]]:
            pools[r["family"]].append(r)
    parity = []
    alt = []
    bounds = []
    for family, rs in pools.items():
        alt.extend(dict(family=family, **x) for x in reweight(rs))
        n = len(rs)
        u_won = sum(r["u_won"] for r in rs)
        u, f = [sum(r[k + "_ask"] + r[k + "_fee"] for r in rs) / UNIT for k in "uf"]
        extra = thresholds(n, u_won, u, f)
        parity.append(dict(family=family, n=n, **extra))
        rates = [
            coverage[s]["times"][PRIMARY[family]]
            for s in sorted(set(r["series"] for r in rs))
        ]

        def add(k):
            return sum(x.get(k, 0) for x in rates)

        # Ties are observed abstentions. An unobserved decision can be idle.
        unknown = add("eligible") - add("decisions") - add("tie")
        missing_quote = add("decisions") - n
        for side, wins, cost, signal_wins in [
            ("underdog", u_won, u, add("u_signal_wins")),
            ("favorite", n - u_won, f, add("decisions") - add("u_signal_wins")),
        ]:
            assert 0 <= signal_wins - wins <= missing_quote
            # Across the valid decisions, even the outcome of an unpriced entry is known.
            available_pnl = round(wins - cost, 4)
            unresolved_wins = signal_wins - wins
            lower = available_pnl + unresolved_wins - missing_quote
            upper = available_pnl + unresolved_wins
            bounds.append(
                dict(
                    family=family,
                    side=side,
                    known_net=available_pnl,
                    missing_entry=missing_quote,
                    missing_entry_wins=unresolved_wins,
                    decision_lower=lower,
                    decision_upper=upper,
                    entry_break_even_cost_c=100 * upper / missing_quote
                    if missing_quote
                    else None,
                    missing_decision=unknown,
                    binary_lower=lower - unknown,
                    binary_upper=upper + unknown,
                )
            )
    write_csv(out / "thresholds.csv", parity)
    write_csv(out / "weighting.csv", alt)
    write_csv(out / "coverage_bounds.csv", bounds)
