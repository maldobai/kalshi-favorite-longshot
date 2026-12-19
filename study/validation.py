"""Independent reconstruction from the aggregate replication package."""

from collections import defaultdict
import math


def check_portfolios(rows, select, same):
    for r in rows("series"):
        for prefix in ("", "late_"):
            n = int(r[prefix + "n"])
            same(n, sum(int(r[prefix + s + "_wins"]) for s in "fu"))
            for s in "fu":
                key = prefix + s + "_"
                cost = float(r[key + "spend"])
                pnl = int(r[key + "wins"]) - cost
                same(r[key + "roi"], 100 * pnl / cost)
                if not prefix:
                    same(r[key + "pnl"], pnl)
    for r in rows("families"):
        n = int(r["trades"])
        same(r["wins"], float(r["pnl"]) + float(r["spend"]))
        same(r["win_pct"], 100 * int(r["wins"]) / n)
        same(r["gross"], float(r["pnl"]) + float(r["fees"]))
        same(r["roi_pct"], 100 * float(r["pnl"]) / float(r["spend"]))
        same(r["avg_net_c"], 100 * float(r["pnl"]) / n)
        same(r["break_even_pct"], 100 * float(r["spend"]) / n)
    nba = rows("nba")
    for r in nba:
        same(r["wins"], float(r["cost"]) + float(r["net"]))
        same(r["roi_pct"], 100 * float(r["net"]) / float(r["cost"]))
    screen = rows("search")
    for r in rows("selection"):
        chosen = select(
            screen, group=r["group"], timing=r["time"], side=r["side"], band=r["slice"]
        )
        for x, y in [
            ("p", "hold_p_one_sided"),
            ("adjusted", "holm_p"),
            ("hold_n", "hold_trades"),
        ]:
            same(chosen[x], r[y], 1e-9)
        same(int(chosen["pnl_units"]) / 10000, r["hold_pnl"])
        same(r["all_roi_pct"], 100 * float(r["all_net"]) / float(r["all_spend"]))
        if chosen["screen_failures"] != r["failures"]:
            raise ValueError("selection status")
        if r["group"] == "KXNBAGAME":
            for section, number, net in [
                ("main", "all_n", "all_net"),
                ("early", "early_n", "early_net"),
                ("validation", "validation_n", "validation_net"),
                ("holdout", "hold_trades", "hold_pnl"),
            ]:
                z = select(nba, leg="0", lead="30", sample=section)
                same(z["n"], r[number])
                same(z["net"], r[net])
                if section in {"holdout", "main"}:
                    same(
                        z["roi_pct"],
                        r["hold_roi_pct" if section == "holdout" else "all_roi_pct"],
                    )
    price = select(rows("price_check"))
    main = select(nba, leg="0", lead="30", sample="main")
    same(int(price["n"]) + int(price["unmatched_n"]), main["n"])
    same(float(price["matched_pnl"]) + float(price["unmatched_pnl"]), main["net"])
    same(float(price["matched_spend"]) + float(price["unmatched_spend"]), main["cost"])
    same(price["roi_pct"], 100 * float(price["pnl"]) / float(price["spend"]))
    for r in rows("passive"):
        p = float(r["strict_pnl"])
        same(p, float(r["unknown_strict_min"]) + float(r["unknown_strict_max"]))
        same(r["touch_pnl"], float(r["unknown_all_min"]) + float(r["unknown_all_max"]))
        for a in ("min", "max"):
            same(
                r["unknown_touches_" + a],
                p + float(r["unknown_all_" + a]) - float(r["unknown_strict_" + a]),
            )
        if int(r["through"]):
            same(r["strict_roi_pct"], 100 * p / float(r["strict_spend"]))
        elif r["strict_roi_pct"]:
            raise ValueError("ROI on zero spend")
    for r in rows("nfl_depth"):
        same(r["roi_pct"], 100 * float(r["pnl"]) / float(r["spend"]))
    for r in rows("nfl_queue"):
        same(r["mean_c"], 100 * float(r["net"]) / int(r["n"]))
        if (
            not int(r["full"])
            <= float(r["units"])
            <= int(r["full"]) + int(r["partial"])
            <= int(r["n"])
        ):
            raise ValueError("inconsistent modeled quantity")
    for r in rows("frontier"):
        base = select(rows("passive"), group=r["group"], side=r["side"])
        if float(r["min_net"]) > float(r["max_net"]):
            raise ValueError("invalid frontier")
        same(r["touches"], base["touch_only"])
        if int(r["pct"]) in (0, 100):
            for k in ("min_net", "max_net"):
                same(r[k], base["strict_pnl" if int(r["pct"]) == 0 else "touch_pnl"])
    for r in rows("thresholds"):
        u, f = [
            select(rows("frictions"), group=r["family"], side=side)
            for side in ("underdog", "favorite")
        ]
        a, b = [float(x["win_pct"]) - float(x["net_c"]) for x in (u, f)]
        same(r["cash_parity_pct"], (100 + a - b) / 2)
        same(r["roi_parity_pct"], 100 * a / (a + b))
        same(r["u_break_even_pct"], a)
        same(r["f_break_even_as_u_pct"], 100 - b)
        same(r["hit_pct"], u["win_pct"])
    for r in rows("queue_bounds"):
        if not (
            0
            <= int(r["unreconciled"])
            <= int(r["possibly_positive_quantity"])
            <= int(r["n"])
            and 0 <= float(r["max_units"]) <= int(r["possibly_positive_quantity"])
            and float(r["min_net"]) <= 0 <= float(r["max_net"])
        ):
            raise ValueError("invalid passive quantity bounds")
    for r in rows("settlement_bounds"):
        same(r["lower_payout_bound"], float(r["net_known"]) - float(r["payout_cap"]))
        same(r["upper_payout_bound"], float(r["net_known"]) + float(r["payout_cap"]))
        same(r["lower_net"], float(r["net_known"]) - int(r["n_unknown"]))
        same(r["upper_net"], float(r["net_known"]) + int(r["n_unknown"]))
    q = rows("depth_selection")
    for r in q:
        if r["cohort"] != "all":
            continue
        a, b = [
            select(q, timing=r["timing"], gate=r["gate"], cohort=k)
            for k in ("matched", "omitted")
        ]
        for col in ("n", "f_spend", "u_spend", "f_net", "u_net"):
            same(r[col], float(a[col]) + float(b[col]))
        same(r["gap_shift_pp"], float(r["gap_pp"]) - float(a["gap_pp"]))
        same(
            r["gap_pp"],
            sum(float(z["gap_pp"]) * int(z["n"]) for z in (a, b)) / int(r["n"]),
        )
    for r in rows("chronology"):
        same(r["full_n"], sum(int(r[k]) for k in ("before", "purged", "after")))
    for r in rows("coverage"):
        for label in ["favorite", "underdog"]:
            items = [
                x
                for x in rows("same_time")
                if x["family"] == r["family"] and x["side"] == label
            ]
            whole = select(items, cohort="all_signals")
            parts = [x for x in items if x["cohort"] != "all_signals"]
            same(whole["n"], r["signals"])
            same(whole["immediate_pnl"], sum(float(x["immediate_pnl"]) for x in parts))
            same(
                whole["decision_gap_pp"],
                sum(float(x["decision_gap_pp"]) * int(x["n"]) for x in parts)
                / int(whole["n"]),
            )


def check_screen(rows, same, study, numeric):
    trials = rows("search")
    if numeric:
        from scipy.stats import t
    seen = set()
    tested = 0
    for r in trials:
        key = tuple(r[k] for k in ("group", "timing", "side", "band"))
        if key in seen:
            raise ValueError("duplicate trial")
        seen.add(key)
        n, g = int(r["hold_n"]), int(r["blocks"])
        p = 1.0
        if r["score_ss"]:
            if not 5 <= int(r["wins"]) <= n - 5 or g < 4:
                raise ValueError("sparse test")
            tested += 1
            # score_ss = sum_b (n*P_b - n_b*P)^2 in cash units squared
            se = math.sqrt(g / (g - 1) * int(r["score_ss"])) / n**2
            if not numeric:
                p = float(r["p"])
            elif se / 100 > 1e-9:
                p = t.sf(int(r["pnl_units"]) / n / se, g - 1)
        same(p, r["p"], 5.1e-9)
        checks = dict(
            positive_folds=int(r["split_positive"]),
            enough=int(r["hold_events"]) >= 50 and g >= 4,
            bootstrap=int(r["lower_positive"]),
            costs=int(r["stress_positive"]),
            diversified=int(r["diversified"]),
            multiple_tests=float(r["adjusted"]) < 0.05,
        )
        if "|".join(k for k, v in checks.items() if not v) != r["screen_failures"]:
            raise ValueError("inconsistent trial decision")
    same(sum(int(r["full_positive"]) for r in trials), study["positive_full"])
    if numeric:
        print(
            f"Recomputed {tested} score tests and {len(trials) - tested} conservative defaults."
        )
    tests = sorted(rows("calibration"), key=lambda r: float(r["unadjusted_two_sided"]))
    same(len(tests), 10)
    adj = 0
    for i, r in enumerate(tests):
        p = float(r["unadjusted_two_sided"])
        if numeric:
            same(
                p,
                2
                * t.sf(
                    abs(float(r["gap_pp"]) / float(r["se_pp"])), int(r["weeks"]) - 1
                ),
            )
        adj = min(1, max(adj, p * (len(tests) - i)))
        same(adj, r["holm_10"])


def check_paired(weekly, paired, family, select, same, numeric):
    """Compute ratio differences using the same resampled weeks for both sides."""
    by = defaultdict(list)
    for r in weekly:
        by[int(r["week_index"])].append(r)
    for block, shift in [("week", None), ("fortnight", 0), ("shifted_fortnight", 1)]:
        buckets = defaultdict(lambda: [0] * 8)
        for week, items in sorted(by.items()):
            k = week if shift is None else (week + shift) // 2
            for r in items:
                n = int(r["n"])
                fw = int(r["favorite_wins"])
                cash = [
                    int(r[x + "_ask_units"]) + int(r[x + "_fee_units"]) for x in "uf"
                ]
                vals = [
                    n,
                    n - fw,
                    int(r["u_mid_twice_units"]),
                    cash[0],
                    cash[1],
                    int(r["u_fee_units"]),
                    int(r["f_fee_units"]),
                    fw,
                ]
                buckets[k] = [a + b for a, b in zip(buckets[k], vals)]
        if len(buckets) < 4:
            continue

        def metrics(n, uw, mid, uc, fc, uf, ff, fw):
            u, f = 10000 * uw - uc, 10000 * fw - fc
            return dict(
                gap_pp=100 * uw / n - mid / (200 * n),
                net_difference_c=(u - f) / (100 * n),
                roi_difference_pp=100 * u / uc - 100 * f / fc,
                u_net_c=u / (100 * n),
                f_net_c=f / (100 * n),
                u_return_pct=100 * u / uc,
                f_return_pct=100 * f / fc,
                gross_u_c=(u + uf) / (100 * n),
                gross_f_c=(f + ff) / (100 * n),
            )

        totals = [sum(c) for c in zip(*buckets.values())]
        sample = [
            r
            for r in paired
            if r["group"] == family and r["sample"] == "all" and r["blocking"] == block
        ]
        same(len(sample), 9)
        for k, v in metrics(*totals).items():
            r = select(sample, metric=k)
            same(r["estimate"], v)
            same(r["blocks"], len(buckets))
            same(r["n"], totals[0])
        if numeric:
            import numpy as np

            data = np.array(list(buckets.values()), dtype=np.int64)
            g = len(buckets)
            idx = np.random.default_rng(int(sample[0]["seed"])).integers(
                0, g, (10000, g), dtype=np.int32
            )
            values = metrics(*data[idx].sum(axis=1).T)
            omit = metrics(*(data.sum(axis=0) - data).T)
            for k, v in values.items():
                r = select(sample, metric=k)
                low, high = np.quantile(v, [0.025, 0.975])
                same(r["low"], low)
                same(r["high"], high)
                same(r["min_leave_one_out"], min(omit[k]))
                same(r["max_leave_one_out"], max(omit[k]))
