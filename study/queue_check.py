"""Data-free reconciliation of the queue and tagged-order tables."""

from collections import defaultdict


def check(rows, select, same, audit, btc, rare, numeric):
    grid = rows("queue_bounds")
    same(len(grid), 140)
    keys = set()
    for r in grid:
        key = tuple(r[x] for x in ("sample", "lead", "side", "lag_ms", "seconds"))
        if key in keys:
            raise ValueError("duplicate cell")
        keys.add(key)
        n = int(r["n"])
        same(n, 92 if r["sample"] == "bitcoin" else 168)
        same(n, sum(int(r[k]) for k in ("skipped", "rejected", "linked", "unresolved")))
        same(
            r["unresolved"],
            sum(
                int(r[k])
                for k in (
                    "exhausted",
                    "no_level",
                    "reset",
                    "unlinked",
                    "invalid",
                    "through_status",
                )
            ),
        )
        if not (
            0
            <= float(r["lower_units"])
            <= float(r["upper_units"])
            <= float(r["coarse_units"])
            <= n
            and float(r["upper_units"]) <= float(r["upper_with_ties_free"]) <= n
            and int(r["venue_matches"]) <= int(r["trades"])
            and int(r["receipt_matches"]) <= int(r["trades"])
            and float(r["net_low"]) <= float(r["net_high"])
            and 0 <= float(r["naive_units"]) <= int(r["price_touches"]) <= n
        ):
            raise ValueError("invalid queue accounting")
        same(
            r["gap_per100"],
            100 * (float(r["naive_units"]) - float(r["upper_units"])) / n,
        )
        if int(r["dates"]) < 10 and (r["low"] or r["high"]):
            raise ValueError("insufficient dates for interval")
    joint = rows("horizon_intersection")
    same(len(joint), len(grid))
    for r in joint:
        first = select(
            grid, **{k: r[k] for k in ("sample", "lead", "side", "lag_ms", "seconds")}
        )
        same(r["n"], first["n"])
        same(int(r["original_lo"]), float(first["lower_units"]) * 10000)
        same(int(r["original_hi"]), float(first["upper_units"]) * 10000)
        if (
            not int(r["original_lo"])
            <= int(r["lo"])
            <= int(r["hi"])
            <= int(r["original_hi"])
        ):
            raise ValueError("invalid joint envelope")
    same(btc["intended"] - btc["incident"], btc["seeded"])
    if not (
        0 <= btc["late_after_read_cutoff"] <= btc["late_book_updates"]
        and 0 <= btc["late_contracts"] <= btc["seeded"]
    ):
        raise ValueError("invalid timing audit")
    timing = rows("bitcoin_timing")
    same(len(timing), 28)
    for v in timing:
        cell = dict(
            sample="bitcoin",
            lead="5",
            **{k: v[k] for k in ("side", "lag_ms", "seconds")},
        )
        current = select(rows("path_increment"), **cell)
        same(v["complete_invalid"], select(grid, **cell)["invalid"])
        same(v["n"], current["n"])
        if not 0 <= int(v["status_changes"]) <= int(v["n"]):
            raise ValueError("bad timing comparison")
        for k in v:
            if k.startswith("complete_") and k != "complete_invalid":
                same(v[k], current[k.removeprefix("complete_")])
    same(audit["mirror_day_files"], audit["mirror_closing_verified"])
    annual = select(
        grid, sample="football", lead="15", side="underdog", lag_ms="250", seconds="60"
    )
    weeks = rows("priority_weeks")
    same(audit["weeks"], len(weeks))
    for private, public, scale in [
        ("n", "n", 1),
        ("volume_units", "naive_units", 10000),
        ("lo_units", "lower_units", 10000),
        ("hi_units", "upper_units", 10000),
        ("touched", "price_touches", 1),
        ("linked", "venue_matches", 1),
    ]:
        same(sum(int(x[private]) for x in weeks), float(annual[public]) * scale)
    same(audit["estimate"], annual["gap_per100"])
    if numeric:
        import numpy as np

        n = np.array([int(x["n"]) for x in weeks])
        diff = np.array([int(x["volume_units"]) - int(x["hi_units"]) for x in weeks])
        g = len(n)
        ix = np.random.default_rng(1771).integers(0, g, (10000, g), dtype=np.int32)
        low, high = np.quantile(
            diff[ix].sum(axis=1) / n[ix].sum(axis=1) / 100, [0.025, 0.975]
        )
        same(low, audit["low"])
        same(high, audit["high"])
    for r in rows("feed_alignment"):
        if not all(
            int(r[k]) <= int(r["exact_trades"])
            for k in ("exact_receipt_matched", "exact_matched")
        ):
            raise ValueError("impossible message matching")
    for x in rows("queue_months"):
        if x["month"] not in ("2026-09", "2026-10", "2026-11"):
            raise ValueError("unexpected month")
    for pair in (
        r
        for r in grid
        if r["sample"] != "bitcoin" and r["seconds"] == "60" and r["lag_ms"] == "250"
    ):
        monthly = [
            r
            for r in rows("queue_months")
            if all(r[k] == pair[k] for k in ["sample", "lead", "side"])
        ]
        same(len(monthly), 3)
        for k in (
            "n",
            "price_touches",
            "naive_units",
            "upper_units",
            "lower_units",
            "unresolved",
            "trades",
        ):
            same(sum(float(x[k]) for x in monthly), pair[k])
    tagged = rows("tagged")
    overall = select(tagged, symbol="All")
    for k in set(overall) - {"symbol", "sha256"}:
        same(overall[k], sum(int(s[k]) for s in tagged if s["symbol"] != "All"))
    for r in tagged:

        def total(x):
            return int(r[x])

        same(r["n"], sum(total(k) for k in r if k.startswith("stop_")))
        same(r["selected"], total("n") + total("bad_join") + total("bad_path"))
        same(r["touch"], total("realized") + total("touch_false"))
        same(r["ambiguous"], total("possible") - total("forced"))
        same(
            r["realized"],
            total("forced")
            - total("miss_lower")
            + total("positive_ambiguous")
            + total("miss_upper"),
        )
        same(
            r["trade_only"],
            total("realized") - total("naive_misses") + total("naive_false"),
        )
        if (
            not total("trade_only")
            <= total("forced")
            <= total("possible")
            <= total("aggregate_possible")
            <= total("touch")
        ):
            raise ValueError("non-nested benchmark")
    exposures = rows("tagged_horizons")
    for tag in tagged:
        observed = []
        for h in ("1", "5", "15", "60"):
            cell = select(exposures, symbol=tag["symbol"], seconds=h)
            same(cell["n"], tag["n"])
            observed.append(int(cell["realized"]))
            if h == "60":
                for k in set(cell) - {"symbol", "seconds"}:
                    same(cell[k], tag[k])
        if observed != sorted(observed):
            raise ValueError("non-monotone observed first-share outcomes")
    calibrations = defaultdict(list)
    for x in rows("band_sensitivity"):
        calibrations[x["days"], x["shift"]].append(x)
    same(len(calibrations), 10)
    for period, items in calibrations.items():
        same(len(items), 10)
        maximum = 0.0
        for i, r in enumerate(sorted(items, key=lambda x: float(x["p_two"]))):
            maximum = min(1, max(maximum, (len(items) - i) * float(r["p_two"])))
            same(maximum, r["holm_10"])
        if period == ("7", "0"):
            same(select(items, lo="0")["wins"], rare["successes"])
            same(select(items, lo="0")["expected"], rare["predicted"])
    stats = rows("influence")
    for scheme in ("net", "direct", "cents"):
        all_s, band, rest = [
            select(stats, scheme=scheme, pool=k) for k in ("sports", "nba", "remainder")
        ]
        same(all_s["gross_u"], float(band["gross_u"]) + float(rest["gross_u"]))
        same(all_s["n"], int(band["n"]) + int(rest["n"]))
        same(all_s["difference_pp"], float(all_s["u"]) - float(all_s["f"]))
    for r in rows("protocol_power"):
        same(r["rate"], int(r["passes"]) / int(r["reps"]))
