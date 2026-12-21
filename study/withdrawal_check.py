"""Aggregate integrity checks for the withdrawal experiment, without source tapes."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .withdrawal_data import ROOT, jobs, read
from .withdrawal_panel import CASH, INFO, KEYINFO, KEYS, PREFIX

ROOT_DATA = ROOT / "evidence/withdrawal"
TEXT = set(
    "family venue date group sample service info valuation quote symbol archive source_sha256 selected_sha256 channel ending contrast listing state".split()
)
LABELS = set("primary legacy adds spaced".split())
SERVICES = ("free", "mixed")
POLICIES = (
    "half",
    "median",
    "split",
    "first_trade",
    "stamp_cut",
    "second_cut",
    "adjacent",
)
INDIVIDUAL = ("hidden", "status", "one_s", "ms100", "ms1", "exact")
FLOWS = ["full", "depletion", "exit", "interrupt", "close", "retired", "reduced"]
CONTRASTS = (
    "unlinked_flag",
    "cropped_flag",
    "receipt_flag",
    "status_order",
    "unlinked_mixed",
    "add_second",
    "impose_priority",
    "sequence_unrestricted",
)
REGULAR = (
    "n",
    "hits",
    "shares",
    "filled",
    "marked",
    "marked_shares",
    "notional",
    "marked_filled",
    "actual",
    "execution",
)
FINE = (
    "hidden",
    "status",
    "five_s",
    "one_s",
    "ms100",
    "ms10",
    "ms1",
    "exact",
    "balance",
)


def require(flag, msg):
    if not flag:
        raise ValueError(msg)


def pick(rows, **fields):
    return [r for r in rows if all(r[k] == v for k, v in fields.items())]


def total(rows):
    v = Counter()
    for r in rows:
        for k, x in r.items():
            if type(x) is int:
                v[k] += x
    return v


def key(r, keys):
    return tuple(r[k] for k in keys)


def group(rows, keys):
    out = defaultdict(list)
    for x in rows:
        out[key(x, keys)].append(x)
    return dict(out)


def load(root):
    root = Path(root)
    hashes = json.loads((root / "manifest.json").read_text())
    require(
        set(hashes) == {k + ".csv" for k in ("stocks", "files", *KEYS)},
        "missing aggregate table",
    )
    require({p.name for p in root.glob("*.csv")} == hashes.keys(), "extra table")
    out = {}
    for f, h in hashes.items():
        file = root / f
        require(hashlib.sha256(file.read_bytes()).hexdigest() == h, "changed " + f)
        rows = read(file)
        require(rows, "empty " + f)
        for r in rows:
            require(
                None not in r and all(x is not None for x in r.values()),
                "bad row in " + f,
            )
            for k in r.keys() - TEXT:
                if r[k] == "" and file.stem == "files":
                    continue
                r[k] = int(r[k])
        out[file.stem] = rows
    return out


def coverage(data, study):
    wanted = {(j.family, j.venue, j.date): j for j in study}
    require(len(wanted) == len(study), "session key collision")
    files = group(data["files"], PREFIX[:3])
    stocks = group(data["stocks"], PREFIX[:3])
    require(stocks.keys() == files.keys() == wanted.keys(), "source coverage")
    control = {}
    matched = {}
    for label, j in wanted.items():
        day = files[label]
        require(len(day) == len(j.sources), "channel count")
        for x, y in zip(day, j.sources, strict=True):
            require(
                x["archive"] == y["file"]
                and x["source_bytes"] == int(y["bytes"])
                and x["channel"] == y.get("channel", "")
                and x["start"] == 34500
                and x["stop"] == j.stop,
                "file metadata",
            )
            require(re.fullmatch("[0-9a-f]{64}", x["source_sha256"]), "raw hash syntax")
            if j.family == "pairs":
                require(
                    x["source_sha256"] == y["sha256"] and x["read_frames"] > 0,
                    "legacy archive",
                )
            else:
                require(
                    re.fullmatch("[0-9a-f]{64}", x["selected_sha256"])
                    and 0 <= x["selected_frames"] == x["read_frames"] <= x["frames"]
                    and x["selected_bytes"] >= 0,
                    "staging inventory",
                )
        r = stocks[label]
        require(sorted(u["symbol"] for u in r) == sorted(j.roster), "instrument roster")
        require(len(set(j.roster)) == len(r), "duplicate symbol")
        for x in r:
            require(x["group"] == j.group(x["symbol"]), "group assignment")
            require(
                all(a >= 0 for a in x.values() if type(a) is int), "negative inventory"
            )
            if x["state"] != "ok":
                require(
                    x["state"]
                    in (
                        "absent",
                        "inactive",
                        "trade_break",
                        "refresh",
                        "sequence_gap",
                        "absent_id",
                        "unresolved_reference",
                        "duplicate_id",
                        "zero_price",
                        "bad_size",
                        "unknown_record",
                    ),
                    "unknown exclusion",
                )
                continue
            require(x["adds"] > 0 and x["sequence_gaps"] == 0, "invalid stock-day")
            require(
                x["tags"] <= x["eligible"]
                and x["spaced_tags"] <= x["tags"] <= x["legacy_tags"],
                "join counts",
            )
            require(
                x["add_tags"] <= x["tags"] and x["old_nonrise"] <= x["old_same"],
                "replacement counts",
            )
            require(
                x["marked"] <= x["tags"] and x["spaced_tags"] <= (j.stop - 34500) // 60,
                "clock support",
            )
        active = group(pick(r, state="ok"), ["group"])
        for (cohort,), items in active.items():
            control[(*label, cohort)] = items
        if j.family == "july":
            matched[j.date, j.venue] = [
                x for x in r if x["state"] == "ok" and x["tags"]
            ]
    for (d, v), rows in matched.items():
        opposite = "NYSE" if v == "National" else "National"
        if (d, opposite) not in matched:
            continue
        names = {x["symbol"] for x in matched[d, opposite]}
        joint = [x for x in rows if x["symbol"] in names]
        if joint:
            control["july", v, d, "common"] = joint
    return control


def bounds(rows, control):
    sub = group(rows, (*PREFIX, "sample"))
    for label, records in control.items():
        v = total(records)
        for which, k in [("primary", "tags"), ("spaced", "spaced_tags")]:
            part = sub.get((*label, which), [])
            if not v[k]:
                require(not part, "unscored sample")
                continue
            items = INFO if which == "primary" else KEYINFO
            cells = {(r["service"], r["info"]): r for r in part}
            methods = {(s, m) for s in SERVICES for m in items}
            if which == "primary":
                methods.update(("whole", h) for h in INDIVIDUAL)
                methods.update(("free", h) for h in POLICIES)
            require(
                cells.keys() == methods,
                "method coverage",
            )
            require(
                len({key(r, REGULAR) for r in part}) == 1,
                "different disclosure support",
            )
            for (service, info), x in cells.items():
                n = x["n"]
                s = x["shares"]
                require(n == v[k] and 0 < n <= s, "tag count")
                require(
                    x["marked"] <= n
                    and (which != "primary" or x["marked"] == v["marked"]),
                    "mark coverage",
                )
                require(
                    all(x[k] >= 0 for k in x.keys() - TEXT - set(CASH)),
                    "negative counts",
                )
                require(x["hits"] <= n and x["hits"] <= x["filled"] <= s, "labels")
                require(
                    x["low"] <= x["high"] <= s
                    and x["invalid"] <= x["open"]
                    and x["fraction_width"] <= 10**9 * n,
                    "quantity order",
                )
                require(
                    x["open_hits"] <= min(x["open"], x["hits"])
                    and x["open"] + x["fp"] + x["fn"] <= n,
                    "binary decisions",
                )
                require(
                    x["invalid"] + x["wrong_qty"] <= n
                    and x["fp"] + x["fn"] <= x["wrong_qty"],
                    "invalid outcomes",
                )
                require(
                    x["point_qty"] + x["open"] <= n
                    and x["point_qty"] <= n - x["invalid"],
                    "point quantities",
                )
                require(
                    x["marked_low"] <= x["marked_high"] <= x["marked_shares"] <= s
                    and x["marked_filled"] <= x["filled"],
                    "marked shares",
                )
                require(
                    x["notional"] >= x["marked_shares"]
                    and x["marked"] <= x["marked_shares"],
                    "marked notional",
                )
                require(
                    x["price_left"] <= x["left"] <= x["right"] <= x["price_right"]
                    and x["credit_left"] <= x["credit_right"],
                    "cash bounds",
                )
                if service in ("free", "whole"):
                    require(
                        not (
                            x["invalid"]
                            or x["wrong_qty"]
                            or x["mark_miss"]
                            or x["price_miss"]
                        ),
                        "unrestricted allocation lost truth",
                    )
                    require(
                        x["low"] <= x["filled"] <= x["high"]
                        and x["marked_low"] <= x["marked_filled"] <= x["marked_high"],
                        "true volume",
                    )
                    require(
                        x["left"] <= x["actual"] <= x["right"]
                        and x["price_left"] <= x["execution"] <= x["price_right"],
                        "true signed mark",
                    )
                    require(
                        x["credit_left"]
                        <= x["actual"] + 60 * x["marked_filled"]
                        <= x["credit_right"],
                        "credit sensitivity",
                    )
            # Test nesting of feasible information sets. A model restriction
            # can fail, in which case the published [0,S] fallback is wider.
            edges = list(zip(FINE, FINE[1:])) + [
                ("total", "hidden"),
                ("total", "status_total"),
                ("status_total", "status"),
                ("status", "wall_s"),
                ("wall_s", "exact"),
                ("hidden", "sized_hidden"),
                ("sized_hidden", "sized_status"),
                ("sized_status", "sized_one_s"),
                ("sized_one_s", "sized_exact"),
                ("exact", "sized_exact"),
                ("balance", "sized_exact"),
                ("crop_total", "crop"),
            ]

            def nested(y, x):
                if y["invalid"] or x["invalid"]:
                    return
                require(
                    y["low"] <= x["low"] <= x["high"] <= y["high"]
                    and y["left"] <= x["left"] <= x["right"] <= y["right"]
                    and x["open"] <= y["open"],
                    "failure of information nesting",
                )

            for service in SERVICES:
                for a, b in edges:
                    if a in items and b in items:
                        nested(cells[service, a], cells[service, b])
            for info in items:
                nested(cells["free", info], cells["mixed", info])
            if which == "primary":
                for name in POLICIES:
                    nested(cells["free", "status"], cells["free", name])
                    nested(cells["free", name], cells["free", "exact"])
                # For unrestricted service with a confirmed removal, the
                # upper endpoint is positive iff S>1 and some trade preceded it.
                # This single question preserves every negative conclusion.
                first = cells["free", "first_trade"]
                exact = cells["free", "exact"]
                require(
                    first["open"] - first["open_hits"]
                    == exact["open"] - exact["open_hits"],
                    "first-trade negative decisions",
                )
                for name in ("second_cut", "adjacent"):
                    nested(cells["free", name], cells["free", "one_s"])
                for lo, hi in zip(INDIVIDUAL, INDIVIDUAL[1:]):
                    nested(cells["whole", lo], cells["whole", hi])
                for info in INDIVIDUAL:
                    check_info = "sized_" + info if "sized_" + info in items else info
                    nested(cells["free", check_info], cells["whole", info])


def validate(data, study):
    control = coverage(data, study)
    for table, cols in KEYS.items():
        r = data[table]
        require(len({key(v, cols) for v in r}) == len(r), "duplicate " + table)
        if table != "stock_totals":
            require(
                {key(x, PREFIX) for x in r} <= control.keys(), "unknown group " + table
            )
    bounds(data["cells"], control)
    for x in data["direct"]:
        require(
            x["period"] in (0, 1, 2)
            and x["different"] in (0, 1)
            and x["contested"] in (0, 1),
            "event key",
        )
        require(
            0 <= x["strict"] <= x["age"] <= x["n"] <= x["quantity"], "bypass counts"
        )
        require(
            x["age"] == x["post"] + x["pre_pass"] + x["open_pass"]
            and x["open_pass"] <= x["opening"],
            "arrival groups",
        )
        require(
            x["first_pass"] <= min(x["age"], x["first"]) and x["first"] <= x["n"],
            "time counts",
        )
        require(
            x["first_service_pass"] <= min(x["first_service"], x["age"])
            and x["first_service"] <= x["n"],
            "service count",
        )
        require(
            x["frozen"] <= x["first"]
            and max(
                x[k]
                for k in (
                    "prior",
                    "prior_price",
                    "prior_skip",
                    "prior_last",
                    "frozen_age",
                    "frozen_rank",
                    "price_skip_diff",
                )
            )
            <= x["frozen"],
            "candidate count",
        )
        require(
            x["rank"] <= x["n"] and x["neither"] <= min(x["rank"], x["age"]),
            "numeric candidate",
        )
        require(x["contested"] or x["age"] == 0, "single reference")
    starts = {
        s: field
        for s, field in zip(
            ["primary", "legacy", "adds", "spaced"],
            ["tags", "legacy_tags", "add_tags", "spaced_tags"],
        )
    }
    for x in data["transitions"]:
        require(
            x["sample"] in LABELS and x["contrast"] in CONTRASTS, "contrast settings"
        )
        v = total(control[key(x, PREFIX)])
        require(x["n"] == v[starts[x["sample"]]], "comparison support")
        require(
            x["new_yes"] + x["new_no"] + x["new_wrong"] - x["reopen"]
            == x["start_open"] - x["end_open"],
            "comparison identity",
        )
        require(
            x["start_open"] + x["start_wrong"] <= x["n"]
            and x["end_open"] + x["end_wrong"] <= x["n"],
            "decision count",
        )
    end = group(data["endings"], PREFIX)
    cells = group(data["cells"], (*PREFIX, "sample", "service", "info"))
    for ids, records in control.items():
        stock = total(records)
        if not stock["tags"] or ids[-1] == "common":
            continue
        v = total(end[ids])
        require(
            v["n"] == stock["tags"]
            and v["flag"] + v["late_flag"] == v["full_flag"] <= v["n"],
            "exposure coverage",
        )
        withdrawals = sum(
            r["n"] for r in end[ids] if r["ending"] in ("retired", "reduced")
        )
        require(
            v["bits_zero"] + v["bits_one"] + v["bits_two"] + v["bits_more"]
            == withdrawals
            and v["bits_zero"] + v["bits_one"] <= v["split_exact"] <= withdrawals
            and withdrawals <= v["profiles"] <= v["candidate_records"],
            "report alphabet",
        )
        require(
            0 <= v["split_error"] <= min(v["median_error"], v["half_error"])
            and max(v["median_error"], v["half_error"]) <= v["status_error"],
            "one bit loss",
        )
        require(
            v["early_gap"] + v["late_gap"] == v["status_width"] - v["exact_width"]
            and v["second_early"] + v["second_late"]
            == v["one_s_width"] - v["exact_width"]
            and 0 <= v["second_late"] <= v["late_gap"]
            and 0 <= v["second_early"] <= v["early_gap"],
            "timing width decomposition",
        )
        for method, k in [
            ("hidden", "blind_width"),
            ("status", "status_width"),
            ("one_s", "one_s_width"),
            ("exact", "exact_width"),
            ("balance", "balance_width"),
        ]:
            x = cells[*ids, "primary", "free", method][0]
            require(
                v[k] == x["high"] - x["low"]
                and key(x, ("n", "shares", "hits", "filled"))
                == key(v, ("n", "shares", "hits", "filled")),
                "ending partition",
            )
    mark = group(data["certification"], (*PREFIX, "sample", "service", "info"))
    for k, v in cells.items():
        c = mark.get(k, [])
        require(
            {x["valuation"] for x in c}
            == ({"display", "credit", "price"} if v[0]["marked"] else set()),
            "sign coverage",
        )
        for x in c:
            require(
                x["stocks"]
                == x["truth_plus"] + x["truth_minus"] + x["truth_zero"]
                == x["plus"] + x["minus"] + x["undecided"],
                "sign totals",
            )
            require(0 <= x["wrong"] <= x["missed"] <= x["stocks"], "sign errors")
            if x["service"] == "free":
                require(x["missed"] == 0, "wrong unrestricted sign")
    variants = {
        "hidden",
        "status",
        "one_s",
        "split",
        "first_trade",
        "exact",
        "whole_second",
    }
    valuations = group(data["benchmarks"], PREFIX)
    expected = {ids for ids, records in control.items() if total(records)["tags"]}
    require(set(valuations) == expected, "paired valuation coverage")
    for ids, rows in valuations.items():
        require(
            {(x["quote"], x["info"]) for x in rows}
            == {(q, k) for q in ("all", "cumulative") for k in variants},
            "paired valuation grid",
        )
        require(
            len(
                {
                    key(
                        x,
                        (
                            "n",
                            "shares",
                            "filled",
                            "marked",
                            "marked_shares",
                            "marked_filled",
                            "same_mid",
                            "notional",
                            "stocks",
                        ),
                    )
                    for x in rows
                }
            )
            == 1,
            "quote sample changed",
        )
        for x in rows:
            z = cells[*ids, "primary", "free", "one_s"][0]
            require(
                all(x[k] == z[k] for k in ("n", "shares", "filled")), "paired quantity"
            )
            require(
                0 <= x["same_mid"] <= x["marked"] <= z["marked"]
                and x["notional"] <= z["notional"],
                "paired support",
            )
            require(
                x["left"] <= x["actual"] <= x["right"]
                and not any(
                    x[k] for k in ("invalid", "wrong_qty", "wrong", "mark_miss")
                ),
                "paired valuation coverage",
            )
            require(x["plus"] + x["minus"] <= x["stocks"], "paired sign totals")
            if x["quote"] == "all" and x["marked"] == z["marked"]:
                mode, method = (
                    ("whole", "one_s")
                    if x["info"] == "whole_second"
                    else ("free", x["info"])
                )
                y = cells[*ids, "primary", mode, method][0]
                require(
                    all(x[k] == y[k] for k in ("notional", "actual", "left", "right")),
                    "all-size control",
                )
    requests = group(data["requests"], PREFIX)
    for g, rows in requests.items():
        require(
            {x["pct"] for x in rows} == {0, 1, 5, 10, 25, 50, 100}, "lookup budgets"
        )
        a = cells[*g, "primary", "free", "hidden"][0]
        b = cells[*g, "primary", "free", "one_s"][0]
        for x in rows:
            require(
                x["marked"] == a["marked"]
                and x["notional"] == a["notional"]
                and x["requested"] <= x["uncertain"] <= x["marked"],
                "request support",
            )
            require(
                x["unlinked_width"] == a["right"] - a["left"]
                and x["one_s_width"] == b["right"] - b["left"],
                "request endpoints",
            )
            require(
                not (x["largest_wrong"] or x["notional_wrong"]),
                "wrong sign from lookup",
            )
            for method in ("largest", "notional", "uniform"):
                w = x[method + "_width"]
                require(
                    max(x["ideal_width"], x["one_s_width"]) <= w <= x["unlinked_width"],
                    "request width",
                )
                if x["pct"] in (0, 100):
                    require(
                        w == (x["one_s_width"] if x["pct"] else x["unlinked_width"]),
                        "request extreme",
                    )
        for m in ("largest", "uniform", "notional", "ideal"):
            seq = [r[m + "_width"] for r in sorted(rows, key=lambda r: r["pct"])]
            require(seq == sorted(seq, reverse=True), "nonmonotone coverage curve")
    for ids, rows in group(
        data["stock_totals"], ("family", "venue", "group", "service", "info")
    ).items():
        f, v, g, s, h = ids
        a = total(rows)
        b = total(
            pick(
                data["cells"],
                family=f,
                venue=v,
                group=g,
                sample="primary",
                service=s,
                info=h,
            )
        )
        require(all(b[k] == value for k, value in a.items()), "issuer partition")
    total_tags = sum(r["tags"] for r in data["stocks"] if r["state"] == "ok")
    print(
        len(study),
        "sessions;",
        len(data["files"]),
        "archives;",
        total_tags,
        "primary tags verified",
    )
    return data


def check(root=ROOT_DATA):
    return validate(load(root), list(jobs()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", default=ROOT_DATA, type=Path)
    check(cli.parse_args().root)
