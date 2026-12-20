"""Verify the equity release with the Python standard library and no market inputs."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
import re
from pathlib import Path
from .price_panels import (
    BINS,
    SCORES,
    TABLES,
    ROOT,
    read,
    inventory,
    symbols,
    CORE,
    RECORD_TESTS,
)

TEXT = {
    "date",
    "venue",
    "selection",
    "group",
    "symbol",
    "state",
    "category",
    "design",
    "ending",
    "archive",
    "source_sha256",
    "selected_sha256",
}
PANEL = ROOT / "evidence"


def rows(folder, name):
    result = read(folder / (name + ".csv"))
    for r in result:
        for k in r.keys() - TEXT:
            r[k] = (
                Decimal(r[k])
                if k in ("weight", "repricing") or k.endswith("_bp")
                else int(r[k])
            )
    return result


def select(data, **keys):
    return [x for x in data if all(x[k] == v for k, v in keys.items())]


def groups(data, keys):
    out = defaultdict(Counter)
    for r in data:
        out[tuple(r[k] for k in keys)].update(
            {k: x for k, x in r.items() if k not in TEXT and k not in keys}
        )
    return out


def total(data):
    return groups(data, ())[()]


def require(value, msg):
    if not value:
        raise ValueError(msg)


def err(x, m):
    return x[m + "_fp"] + x[m + "_fn"]


def loss(x, m, c):
    return 10000 * (err(x, m) + c * x[m + "_open"]) / x["n"] if x["n"] else None


def verify_hashes(folder):
    index = json.loads((folder / "manifest.json").read_text())
    required = {"sessions", *TABLES}
    require(set(index) == required, "incomplete result set")
    require({p.stem for p in folder.glob("*.csv")} == required, "unknown result file")
    for key, sha in index.items():
        require(
            hashlib.sha256((folder / (key + ".csv")).read_bytes()).hexdigest() == sha,
            "file digest mismatch for " + key,
        )


def check_scores(x, methods):
    n = x["n"]
    require(0 <= x["hit"] <= x["traded"] <= n, "inconsistent outcome count")
    for key in methods:
        u = x[key + "_open"]
        fp = x[key + "_fp"]
        fn = x[key + "_fn"]
        require(
            0 <= x[key + "_conflict"] <= u <= n
            and 0 <= fp <= n - x["hit"]
            and 0 <= fn <= x["hit"]
            and u + fp + fn <= x["traded"],
            "impossible score " + key,
        )


def compare_labels(x, k1, k2):
    require(
        all(
            x[k1 + "_" + f] == x[k2 + "_" + f] for f in ("open", "fp", "fn", "conflict")
        ),
        "different labels on common support",
    )


def contrast(x, a, b, key):
    right, wrong, reopen, flip = (
        x[key + "_" + k] for k in ("correct", "wrong", "reopened", "flips")
    )
    require(
        right + wrong - reopen == x[a + "_open"] - x[b + "_open"],
        "decision identity " + key,
    )
    require(
        right + wrong <= x[a + "_open"] and reopen <= x[b + "_open"] and flip == 0,
        "non-nested or invalid reclassifications " + key,
    )
    require(
        wrong - reopen <= err(x, b) - err(x, a) <= wrong, "incremental errors " + key
    )


def verify_development(tags, stops):
    # Pin the original five-stock results to the earlier private aggregate counts.
    target = {}
    for v in read(ROOT / "tables/order_cells.csv"):
        if (
            v["feed"] == "LOBSTER"
            or v["design"] != "tag"
            or v["segment"] != "all"
            or v["seconds"] != "60"
        ):
            continue
        key = v["feed"].split("_")[0], v["date"], v["symbol"]
        require(key not in target, "duplicate development reference")
        target[key] = v
    found = groups(select(tags, group="core"), ("venue", "date", "symbol"))
    require(found.keys() == target.keys(), "development coverage changed")
    for k, c in found.items():
        old = target[k]
        pairs = {
            "n": "n",
            "hit": "actual",
            "traded": "touch",
            "older": "older_at_first",
            "later": "later_before_tag",
            "pure_invalid": "incompatible",
        }
        for new, prior in [
            ("E", "terminal"),
            ("P", "path"),
            ("minimum_last", "min_last"),
        ]:
            for a, b in [
                ("open", "unresolved"),
                ("fp", "false_positive"),
                ("fn", "false_negative"),
                ("conflict", "conflict"),
            ]:
                pairs[new + "_" + a] = prior + "_" + b
        require(
            all(c[a] == int(old[b]) for a, b in pairs.items()),
            f"legacy discrepancy {k}",
        )
    grid = groups(
        select(stops, design="minute", group="core"), ("venue", "date", "ending")
    )
    marker_segments = set()
    for line in read(ROOT / "tables/order_results.csv"):
        if line["feed"] != "BX" or line["design"] != "grid":
            continue
        require(
            line["segment"] in ("all", "empty")
            and line["segment"] not in marker_segments
            and line["seconds"] == "60",
            "marker reference",
        )
        marker_segments.add(line["segment"])
        what = "full" if line["segment"] == "all" else "depletion"
        totals = sum(
            (
                x
                for (v, d, s), x in grid.items()
                if v == "BX" and d.startswith("2019") and s == what
            ),
            Counter(),
        )
        for a, b in [
            ("n", "n"),
            ("hit", "actual"),
            ("E_open", "terminal_unresolved"),
            ("P_open", "path_unresolved"),
        ]:
            require(totals[a] == int(line[b]), "marker support changed")
    require(len(marker_segments) == 2, "missing marker reference")


def check(folder, panel):
    require(panel in ("fresh", "development"), "unknown panel")
    verify_hashes(folder)
    data = {k: rows(folder, k) for k in ("sessions", *TABLES)}
    sid = ("venue", "date")
    files = {tuple(r[k] for k in sid): r for r in data["sessions"]}
    require(len(files) == len(data["sessions"]), "duplicate session")
    for r in files.values():
        require(
            r["read_frames"] > 0 and r["source_bytes"] > 0 and r["breaks"] >= 0,
            "bad frame count",
        )
        for h in (
            ("source_sha256", "selected_sha256")
            if panel == "fresh"
            else ("source_sha256",)
        ):
            require(
                re.fullmatch("[0-9a-f]{64}", r[h]) is not None, "source identity format"
            )
    if panel == "fresh":
        plan = inventory()
        require(
            set(files) == {(r["venue"], d) for d, r in plan.items()},
            "fresh sessions changed",
        )
        for (_, d), r in files.items():
            spec = plan[d]
            require(
                spec["file"] == r["archive"]
                and int(spec["bytes"]) == r["source_bytes"],
                "archive mismatch",
            )
            require(
                r["read_frames"] == r["selected_frames"] <= r["frames"]
                and r["selected_bytes"] >= 13 * r["read_frames"],
                "bad source accounting",
            )
            require(
                r["from_sec"] == 34500
                and r["to_sec"] == (46500 if spec["close_et"] == "13:00" else 57300),
                "clock mismatch",
            )
    else:
        old = {
            (r["venue"], r["date"]): r for r in read(ROOT / "tables/itch_sources.csv")
        }
        require(files.keys() == old.keys(), "prior dates missing")
        for k, r in files.items():
            require(
                r["source_sha256"] == old[k]["sha256"]
                and r["source_bytes"] == int(old[k]["bytes"])
                and r["archive"] == k[1] + "." + k[0] + "_ITCH_50.gz"
                and r["from_sec"] == 34200
                and r["to_sec"] == 57600,
                "different prior input",
            )
    for table, key in TABLES.items():
        records = data[table]
        require(
            len(records) == len({tuple(r[k] for k in key) for r in records}),
            "duplicate " + table,
        )
        for r in records:
            require((r["venue"], r["date"]) in files, "unlisted session")
            require(r["group"] in {"core", "other"}, "unknown cohort")
            if "symbol" in r:
                require(
                    (r["symbol"] in CORE) == (r["group"] == "core"), "cohort mismatch"
                )
            if "different" in r:
                require(r["different"] in (0, 1), "price status")
            require(
                all(x >= 0 for k, x in r.items() if k not in TEXT), "negative statistic"
            )
    symbol_map = {(r["venue"], r["date"], r["symbol"]): r for r in data["symbols"]}
    require(
        set(symbol_map) == {(v, d, s) for v, d in files for s in symbols(d)},
        "stock inventory",
    )
    for item in data["symbols"]:
        require(
            item["state"] in ("ok", "no_activity", "absent", "broken_trade"),
            "unexpected state",
        )
        if item["state"] == "ok":
            f = files[item["venue"], item["date"]]
            if item["venue"] == "Nasdaq":
                require(
                    item["category"] in {"Q", "G", "S", "N"}, "unclassified listing"
                )
            require(
                item["minutes"] == (f["to_sec"] - f["from_sec"]) // 30,
                "incomplete minute inventory",
            )
            require(
                item["tags"] <= item["eligible_joins"] and not item["broken_matches"],
                "unusable stock",
            )
    complete = {k: v for k, v in symbol_map.items() if v["state"] == "ok"}
    stock_tags = groups(data["tags"], (*sid, "symbol"))
    require(stock_tags.keys() == complete.keys(), "stock coverage")
    require(
        {
            tuple(t[k] for k in ("venue", "date", "symbol", "different"))
            for t in data["tags"]
        }
        == {(*k, d) for k in complete for d in (0, 1)},
        "incomplete price partitions",
    )
    for key, t in stock_tags.items():
        require(t["n"] == complete[key]["tags"], "signed tag total")
        require(
            t["pre5_n"]
            == complete[key]["early_tags"]
            <= complete[key]["early_eligible"]
            and t["post5_n"] <= t["n"],
            "opening sensitivity totals",
        )
        if not complete[key]["opening_cross"]:
            require(t["pre5_n"] == t["post5_n"] == 0, "missing opening cross")
    passed = groups(select(data["events"], different=0), (*sid, "symbol"))
    for k, item in complete.items():
        require(
            item["same_price_bypass_times"] <= passed[k]["bypasses"],
            "invalid count of arrival timestamps",
        )
    for r in data["events"]:
        require(r["contested"] in (0, 1), "contested flag")
        require(
            (r["venue"], r["date"], r["symbol"]) in complete,
            "execution without coverage",
        )
    for r in data["risk"]:
        require(
            r["depth_group"] in range(4)
            and r["phase"] in range(3)
            and r["inherited"] in (0, 1),
            "risk stratum",
        )
    for t in data["events"] + data["risk"]:
        require(
            0
            <= t["strict"]
            <= t["strictly_older"]
            <= t["bypasses"]
            <= t["n"]
            <= t["quantity"],
            "bypass bounds",
        )
        require(
            t["strict_qty"] <= t["bypass_qty"] <= t["quantity"]
            and t["post_pass_qty"] <= t["bypass_qty"],
            "bypass volume",
        )
        require(
            t["more_aggressive"] + t["less_aggressive"] == t["n"] * t["different"],
            "flag direction",
        )
        require(
            t["one_cent"] <= t["n"] * t["different"] <= t["explicit_price"] <= t["n"],
            "price difference",
        )
        require(
            t["pre_pass"] + t["open_pass"] + t["regular_pass"] == t["bypasses"]
            and t["post_pass"] <= t["regular_pass"],
            "entry bins",
        )
        require(
            t["premarket"] + t["opening"] <= t["n"]
            and t["pass_second"]
            <= t["opening_second"]
            <= t["half_minute"]
            <= t["opening"]
            and t["pass_second"] <= t["pass_half"] <= t["half_minute"]
            and t["pass_half"] <= t["open_pass"]
            and t["pass_second"] <= t["open_pass"] <= t["opening"]
            and t["pre_pass"] <= t["premarket"]
            and t["printed_bypasses"] <= t["printed"] <= t["n"],
            "time or print bins",
        )
        require(
            t["reference_only"] + t["neither"] + t["shared_miss"] == t["bypasses"]
            and t["bypasses"] + t["display_only"] <= t["n"],
            "order ranking identities",
        )
        require(
            t["first_pass"] <= t["first_exec"] <= t["n"]
            and t["first_pass"] <= t["bypasses"]
            and t["first_ref_miss"] <= t["first_exec"]
            and t["first_ref_miss"]
            <= t["display_only"] + t["neither"] + t["shared_miss"],
            "first execution counts",
        )
        if t.get("contested") == 0 or t.get("depth_group") == 0:
            require(not t["bypasses"] and not t["display_only"], "singleton bypass")
        if t.get("inherited") == 0:
            require(
                t["bypasses"] == t["post_pass"] and t["premarket"] + t["opening"] == 0,
                "clean cohort",
            )
    keys = (*sid, "group", "symbol", "different", "contested")
    a = groups(data["events"], keys)
    b = groups(
        [{**r, "contested": int(r["depth_group"] > 0)} for r in data["risk"]], keys
    )
    require(a.keys() == b.keys(), "risk support mismatch")
    for key, row in a.items():
        require(all(v == b[key][k] for k, v in row.items()), "risk aggregation")
    for x in data["tags"]:
        check_scores(x, (*SCORES, *RECORD_TESTS, *["ms" + str(b) for b in BINS]))
        for pre in ["pre5_", "post5_"]:
            subset = {k.removeprefix(pre): v for k, v in x.items() if k.startswith(pre)}
            check_scores(subset, ("E", "P", "mixed_E", "mixed_P"))
            if pre == "post5_":
                require(
                    all(x[k] >= v for k, v in subset.items()),
                    "following segment support",
                )
            if x["different"]:
                require(subset["n"] == subset["traded"], "opening flag")
            else:
                for m in ["E", "P"]:
                    compare_labels(subset, m, "mixed_" + m)
        for key in ("unit_NE", "unit_NP"):
            require(err(x, key) == x[key + "_conflict"] == 0, "record inventory")
        require(x["unit_NP_open"] <= x["unit_NE_open"], "record refinement")
        if not x["different"]:
            compare_labels(x, "unit_GE", "unit_ME")
            compare_labels(x, "unit_GP", "unit_MP")
        else:
            compare_labels(x, "unit_GE", "unit_GP")
            compare_labels(x, "unit_GE", "unit_NE")
        require(
            x["amount_forced"] <= x["hit"]
            and x["mixed_invalid"] <= x["pure_invalid"] <= x["n"],
            "compatibility",
        )
        require(
            x["price_hits"] <= x["hit"]
            and x["older_diff"] <= x["older"] <= x["hit"]
            and x["later_diff"] <= x["later"] <= x["traded"]
            and x["later_ordinary"] <= x["later"]
            and x["P_fp"] <= x["later"]
            and x["P_fn"] <= x["older"]
            and x["mixed_P_fp"] <= x["later_ordinary"]
            and x["mixed_P_fn"] <= x["older"] - x["older_diff"],
            "age audit",
        )
        require(
            x["P_conflict"] <= x["pure_invalid"]
            and x["mixed_P_conflict"] <= x["mixed_invalid"],
            "incompatible record",
        )
        require(
            x["new_yes"] + x["new_no"] == x["EP_correct"] + x["EP_wrong"],
            "decision types",
        )
        require(x["errors_yes"] + x["errors_no"] == x["EP_wrong"], "new mistakes")
        for lhs, rhs, k in [
            ("E", "P", "EP"),
            ("flag_E", "flag_P", "flag"),
            ("mixed_E", "mixed_P", "mixed"),
            ("flag_P", "mixed_P", "refine"),
        ]:
            contrast(x, lhs, rhs, k)
        if not x["different"]:
            for m in ("E", "P"):
                for prefix in ("flag_", "mixed_", "abstain_"):
                    compare_labels(x, m, prefix + m)
        else:
            require(x["n"] == x["traded"], "flag without a trade")
            compare_labels(x, "flag_E", "flag_P")
            require(
                x["flag_E_open"] == x["n"] - x["amount_forced"]
                and err(x, "flag_E") == 0,
                "accounting fallback",
            )
            require(
                x["abstain_E_open"] == x["n"] == x["abstain_P_open"], "full abstention"
            )
            require(x["mixed_P_fn"] == x["mixed_P_conflict"] == 0, "mixed upper")
    base = (*sid, "group")
    k0 = (*base, "different")
    c = groups(data["tags"], k0)
    choices = {"first", "shift250", "shift500", "shift750", "all"}
    observed = groups(data["sampling"], (*k0, "selection"))
    require(
        observed.keys() == {(*k, s) for k in c for s in choices},
        "incomplete sampling coverage",
    )
    for x in data["sampling"]:
        check_scores(x, ("E", "P", "mixed_E", "mixed_P"))
        counts = observed[(*tuple(x[key] for key in k0), "all")]
        for name, value in x.items():
            if name in counts:
                require(value <= counts[name], "not a subset of all eligible joins")
        if not x["different"]:
            for method in ["E", "P"]:
                compare_labels(x, method, "mixed_" + method)
        else:
            require(x["traded"] == x["n"], "flagged isolated join")
            require(
                x["mixed_P_fn"] == x["mixed_P_conflict"] == 0, "mixed upper at any join"
            )
    for k, row in groups(select(data["sampling"], selection="first"), k0).items():
        require(
            k in c and all(c[k][name] == v for name, v in row.items()),
            "first-join range check",
        )
    census = groups(select(data["sampling"], selection="all"), base)
    for k, v in groups(list(complete.values()), base).items():
        require(census[k]["n"] == v["eligible_joins"], "census support")
    for table in ("ages", "values", "exposures"):
        compare = groups(
            [r for r in data[table] if r.get("design", "tag") == "tag"], k0
        )
        for k, t in c.items():
            require(t["n"] == compare[k]["n"], table + " denominators")
            for name in compare[k].keys() & t.keys():
                require(t[name] == compare[k][name], table + " mismatch " + name)
    require(
        {tuple(y[k] for k in k0) for y in data["values"]} == c.keys(),
        "marked-price support",
    )
    require(
        {tuple(y[k] for k in k0) + (y["inherited"],) for y in data["ages"]}
        == {k + (i,) for k in c for i in (0, 1)},
        "age support",
    )
    for x in data["values"]:
        require(
            x["marked_hits"] <= x["mark_traded"] <= x["markable"] <= x["n"],
            "coverage bounds",
        )
        for m in SCORES:
            require(
                x[m + "_open_bp"] + x[m + "_wrong_bp"]
                <= x["weight"] + Decimal("0.00001"),
                "mark exceeds total",
            )
    for x in data["exposures"]:
        require(
            x["design"] in {"tag", "minute", "join"}
            and x["ending"]
            in {"full", "withdrawal", "depletion", "exit", "interrupt", "close"},
            "invalid design or ending",
        )
        require(x["design"] == "tag" or x["ending"] != "withdrawal", "marker withdrew")
        require(
            x["different"] == 0 or x["traded"] == x["n"], "price event without trading"
        )
        check_scores(x, ("E", "P"))
        contrast(x, "E", "P", "EP")
    pure_unflagged = groups(select(data["exposures"], design="tag", different=0), base)
    for key, z in groups(data["tags"], base).items():
        for change in ("correct", "wrong", "reopened", "flips"):
            require(
                z["flag_" + change] == pure_unflagged[key]["EP_" + change],
                "primary ending totals",
            )
    m = groups(data["exposures"], (*base, "design"))
    for key, t in groups(list(complete.values()), base).items():
        require(
            m[(*key, "minute")]["n"] + t["missing_minutes"] == t["minutes"],
            "clock coverage",
        )
        require(
            m[(*key, "join")]["n"] == t["tags"] == m[(*key, "tag")]["n"],
            "paired marker support",
        )
    if panel == "development":
        verify_development(data["tags"], data["exposures"])
    print(
        panel,
        len(files),
        "sessions",
        len(complete),
        "reconciled stock-days",
        sum(r["n"] for r in data["events"]),
        "visible executions",
        sum(r["n"] for r in data["tags"]),
        "sampled tags",
    )
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=PANEL)
    cli.add_argument("--panel", choices=("fresh", "development"))
    cfg = cli.parse_args()
    for name in [cfg.panel] if cfg.panel else ["development", "fresh"]:
        check(cfg.root / name, name)
