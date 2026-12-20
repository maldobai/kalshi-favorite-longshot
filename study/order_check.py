"""Arithmetic checks of the released equity panels and fixed-price comparisons."""

from statistics import mean
import hashlib


def venue_check(rows, select, same, days, detail):
    rates = rows("venue_rates")
    contrasts = rows("venue_contrasts")
    same(len(rates), 2 * len(days) + 4)
    same(len(contrasts), 3 * (len(days) + 1))
    base = [
        r
        for r in detail
        if r["feed"] != "LOBSTER"
        and r["seconds"] == "60"
        and r["design"] == "tag"
        and r["segment"] == "all"
    ]
    lookup = {(r["feed"].split("_")[0], r["date"], r["symbol"]): r for r in base}
    same(len(lookup), len(base))
    same(len(lookup), len(days) * 2 * 5)
    tickers = set(r["symbol"] for r in base)
    same(len(tickers), 5)
    for r in rates:
        mix = [
            a
            for (v, d, _), a in lookup.items()
            if v == r["venue"]
            and (d == r["date"] or r["date"] == "pooled")
            and ((d < "20191101") == (r["period"] == "pre"))
        ]
        if not mix:
            raise ValueError("unmatched date")
        for k in r.keys() & mix[0].keys() - {"date"}:
            same(r[k], sum(int(t[k]) for t in mix))
        same(r["failures"], int(r["path_error"]) + int(r["path_conflict"]))
        direct = 10000 * int(r["failures"])
        same(r["per10k"], direct / int(r["n"]))
        same(r["traded_per10k"], direct / int(r["touch"]))
        for c in (1, 5):
            same(
                r[f"loss_{c}_per10k"],
                10000
                * (
                    int(r["path_error"])
                    - int(r["terminal_error"])
                    + c
                    / 100
                    * (int(r["path_unresolved"]) - int(r["terminal_unresolved"]))
                )
                / int(r["n"]),
            )
    for z in contrasts:
        periods = {"pre": [], "post": []}
        for day in sorted(days):
            if day == z["omit"]:
                continue
            gap = 0
            for v, sign in (("BX", -1), ("PSX", 1)):
                t = select(rates, venue=v, date=day)
                if z["weight"] == "stock_day":
                    for s in tickers:
                        r = lookup[v, day, s]
                        gap += (
                            sign
                            * 10000
                            * (int(r["path_error"]) + int(r["path_conflict"]))
                            / int(r["n"])
                            / len(tickers)
                        )
                else:
                    gap += sign * float(
                        t["per10k" if z["weight"] == "day" else "traded_per10k"]
                    )
            periods["pre" if day < "20191101" else "post"].append(gap)
        same(z["before"], len(periods["pre"]))
        same(z["after"], len(periods["post"]))
        same(z["gap_pre"], mean(periods["pre"]))
        same(z["gap_post"], mean(periods["post"]))
        same(z["difference"], mean(periods["pre"]) - mean(periods["post"]))


def check(rows, select, same, inputs):
    detail = rows("order_cells")
    summary = rows("order_results")
    flow = rows("order_flow")
    files = rows("itch_replay")
    receipts = rows("itch_sources")
    days = {r["date"] for r in receipts}
    if len(days) != 9 or len(receipts) != 18 or len(files) != 90:
        raise ValueError("matched-session inventory changed")
    for v in ("BX", "PSX"):
        sub = [r for r in receipts if r["venue"] == v]
        if set(r["date"] for r in sub) != days:
            raise ValueError("unequal dates")
        receipt = inputs["nasdaq_" + v.lower() + "_itch"]
        same(receipt["files"], len(sub))
        if (
            hashlib.sha256(
                "".join(sorted(x["sha256"] for x in sub)).encode("ascii")
            ).hexdigest()
            != receipt["sha256"]
        ):
            raise ValueError("source mismatch")
    venue_check(rows, select, same, days, detail)
    for item in receipts:
        group = [
            x
            for x in files
            if x["date"] == item["date"] and x["venue"] == item["venue"]
        ]
        same(len({x["symbol"] for x in group}), 5)
        same(len({x["day_messages"] for x in group}), 1)
        for x in group:
            if int(x["rows"]) < 2 or int(x["rows"]) >= int(x["day_messages"]):
                raise ValueError("invalid selected-message count")
            if int(x["closing_orders"]) or int(x["clock_backsteps"]):
                raise ValueError("review nonzero inventory or clock adjustments")
            if int(x["adds"]) < int(x["deleted"]):
                raise ValueError("impossible inventory")
    for x in flow:
        same(
            x["scheduled"],
            sum(
                int(x[k])
                for k in x
                if k.startswith("stop_") or k in ("bad_join", "missing")
            ),
        )
        if x["design"] == "grid":
            same(x["scheduled"], 780)
        else:
            same(
                x["stop_cancel"], int(x["cancel_unfilled"]) + int(x["cancel_after_hit"])
            )
            same(
                x["scheduled"],
                sum(
                    int(x[k])
                    for k in (
                        "tag_hit",
                        "cancel_unfilled",
                        "other_unfilled",
                        "bad_join",
                    )
                ),
            )
    keys = ("feed", "date", "symbol", "design", "seconds", "segment")
    if len({tuple(r[k] for k in keys) for r in detail}) != len(detail):
        raise ValueError("duplicate equity cell")
    for g in summary:
        block = [
            x
            for x in detail
            if all(x[k] == g[k] for k in ("feed", "design", "seconds", "segment"))
        ]
        if not block:
            raise ValueError("missing equity sample")
        for k in g:
            if k not in keys:
                same(g[k], sum(int(x[k]) for x in block))
    for r in detail + summary:
        n = int(r["n"])
        if not 0 <= int(r["empty_label"]) <= int(r["actual"]) <= int(r["touch"]) <= n:
            raise ValueError("invalid tag label counts")
        for method in (
            "totals",
            "empty",
            "terminal",
            "minimum",
            "legacy",
            "intersection",
            "lower_only",
            "upper_only",
            "min_last",
            "path",
        ):
            a = int(r[method + "_unresolved"])
            b = int(r[method + "_error"])
            if not 0 <= int(r[method + "_conflict"]) <= a or a + b > n:
                raise ValueError("bad classification counts")
            same(
                b,
                int(r[method + "_false_positive"]) + int(r[method + "_false_negative"]),
            )
        same(
            int(r["terminal_unresolved"]) - int(r["path_unresolved"]),
            int(r["resolved_correct"]) + int(r["resolved_wrong"]) - int(r["reopened"]),
        )
        same(int(r["lower_wrong"]) + int(r["upper_wrong"]), r["resolved_wrong"])
        same(
            int(r["new_lower"]) + int(r["new_upper"]),
            int(r["resolved_correct"]) + int(r["resolved_wrong"]),
        )
        if int(r["path_conflict"]) > int(r["incompatible"]):
            raise ValueError("conflict on feasible path")
        if int(r["miss_with_older"]) > int(r["path_false_negative"]) or int(
            r["false_alarm_with_later"]
        ) > int(r["path_false_positive"]):
            raise ValueError("diagnostic counts")
        if r["feed"] == "LOBSTER" and r["segment"] == "all":
            z = select(
                rows("tagged_horizons"),
                symbol=r.get("symbol", "All"),
                seconds=r["seconds"],
            )
            same(r["actual"], z["realized"])
            same(r["legacy_unresolved"], int(z["possible"]) - int(z["forced"]))
            same(r["legacy_error"], int(z["miss_lower"]) + int(z["miss_upper"]))
            same(
                r["totals_unresolved"],
                int(z["aggregate_possible"]) - int(z["trade_only"]),
            )
            same(r["totals_error"], z["coarse_miss"])
    for panel in rows("order_effects"):
        sub = [
            x
            for x in detail
            if x["feed"] == "BX"
            and x["design"] == panel["design"]
            and x["seconds"] == "60"
            and x["segment"] == "all"
        ]
        bar = panel["stratum"]
        key = panel["name"]
        if bar == "omit_date":
            sub = [x for x in sub if x["date"] != key]
        elif bar != "pool":
            sub = [x for x in sub if x[bar] == key]

        def num(k):
            return sum(int(x[k]) for x in sub)

        n = num("n")
        gap = num("terminal_unresolved") - num("path_unresolved")
        mistakes = num("path_error") - num("terminal_error")
        same(panel["n"], n)
        same(panel["correct"], num("resolved_correct"))
        same(panel["wrong"], num("resolved_wrong"))
        conflicts = num("path_conflict") - num("terminal_conflict")
        same(panel["revision_conflicts"], conflicts)
        same(
            panel["penalized_1_per10k"],
            (mistakes + conflicts - 0.01 * (gap + conflicts)) * 10000 / n,
        )
        same(panel["improvement_pp"], 100 * gap / n)
        same(panel["errors_pp"], 100 * mistakes / n)
        same(panel["ambiguities_removed"], gap)
        same(panel["extra_errors"], mistakes)
        same(panel["loss_delta_1_per10k"], (mistakes - 0.01 * gap) * 10000 / n)
        same(panel["loss_delta_5_per10k"], (mistakes - 0.05 * gap) * 10000 / n)
        if gap > 0:
            same(panel["cost_crossover"], mistakes / gap)
        else:
            if panel["cost_crossover"]:
                raise ValueError("spurious crossover")
    for z in flow:
        hit = [
            x
            for x in detail
            if all(x[k] == z[k] for k in ("feed", "date", "symbol", "design"))
            and x["seconds"] == "60"
            and x["segment"] == "all"
        ]
        expected = (
            int(z["stop_horizon"])
            if z["design"] == "grid"
            else int(z["scheduled"]) - int(z["bad_join"])
        )
        same(sum(int(x["n"]) for x in hit), expected)
        if z["design"] == "tag":
            same(sum(int(x["actual"]) for x in hit), z["tag_hit"])
        for segment, stop in [
            ("empty", "stop_depletion"),
            ("uncensored", "stop_horizon"),
        ]:
            if z["design"] == "grid" and segment == "uncensored":
                continue
            same(
                sum(
                    int(x["n"])
                    for x in detail
                    if all(x[k] == z[k] for k in ("feed", "date", "symbol", "design"))
                    and x["seconds"] == "60"
                    and x["segment"] == segment
                ),
                z[stop],
            )

    markets = rows("queue_bounds")
    inc = rows("path_increment")
    same(len(inc), len(markets))
    for r in inc:
        old = select(
            markets,
            **{k: r[k] for k in ("sample", "lead", "side", "lag_ms", "seconds")},
        )
        for k, v in [
            ("ordered_low", "lower_units"),
            ("ordered_high", "upper_units"),
            ("baseline_high", "coarse_units"),
            ("n", "n"),
            ("unresolved", "unresolved"),
            ("linked", "linked"),
        ]:
            same(r[k], old[v])
        if (
            not float(r["baseline_low"])
            <= float(r["prefix_totals"])
            <= float(r["prefix"])
        ):
            raise ValueError("prefix comparison not nested")
        if not (
            0
            <= float(r["baseline_low"])
            <= float(r["ordered_low"])
            <= float(r["prefix"])
            <= float(r["joint_low"])
            <= float(r["ordered_high"])
            <= float(r["baseline_high"])
            <= float(r["n"])
        ):
            raise ValueError("endpoints not nested")
        if not (
            0
            <= int(r["through_buffered"])
            <= int(r["through"])
            <= int(r["valid_prefix"])
            <= int(r["unresolved"])
        ):
            raise ValueError("invalid optional stress counts")
        if (
            not max(int(r["prefix_extra"]), int(r["tightened_hi"]))
            <= int(r["retained_changed"])
            <= int(r["prefix_extra"]) + int(r["tightened_hi"])
        ):
            raise ValueError("inconsistent retained comparison")
        if int(r["matched_inferior"]) > int(r["inferior_prints"]):
            raise ValueError("excess trade matches")
        same(r["through_low"], float(r["ordered_low"]) + int(r["through"]))
        same(r["buffered_low"], float(r["ordered_low"]) + int(r["through_buffered"]))
        for k in ("pre", "late", "conservative", "joint"):
            if (
                not float(old["net_low"]) - 1e-7
                <= float(r[k + "_min"])
                <= float(r[k + "_max"])
                <= float(old["net_high"]) + 1e-7
            ):
                raise ValueError("cash interval exceeded original range")
