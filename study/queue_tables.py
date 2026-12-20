"""Aggregate one price probe per side and clock. Never combine overlapping attempts."""

from collections import Counter, defaultdict
from datetime import date
import json
import numpy as np
from . import bitcoin, tagged
from .paths import nfl_windows, replay
from .replay import UNIT, write_csv
from .microstructure import load_states


def paired_gap(rows):
    """Claim-equivalent units credited by touch minus a conditional upper endpoint."""
    by = defaultdict(list)
    for r in rows:
        by[r["day"]].append((r["naive"] - r["upper"]) / UNIT)
    dates = sorted(by)
    g = len(dates)
    cash = np.array([sum(by[d]) for d in dates])
    n = np.array([len(by[d]) for d in dates])
    center = 100 * cash.sum() / n.sum()
    if g < 10:
        return dict(gap_per100=center, low=None, high=None, loo_min=None, loo_max=None)
    draws = np.random.default_rng(1771).integers(0, g, size=(10000, g), dtype=np.int32)
    sims = 100 * cash[draws].sum(axis=1) / n[draws].sum(axis=1)
    lo, hi = np.quantile(sims, [0.025, 0.975])
    loo = 100 * (cash.sum() - cash) / (n.sum() - n)
    return dict(gap_per100=center, low=lo, high=hi, loo_min=min(loo), loo_max=max(loo))


def summarize(rows):
    def total(field):
        return sum(r[field] for r in rows)

    def units(field):
        return total(field) / UNIT

    labels = Counter(r["status"] for r in rows)
    n = len(rows)
    valid = [r for r in rows if r["status"] == "linked"]
    rejected = labels["marketable"]
    skips = labels["tie"] + labels["no_signal"]
    assert n == len({r["key"] for r in rows})
    assert n == len(valid) + total("uncertain") + rejected + skips
    return dict(
        n=n,
        dates=len({r["day"] for r in rows}),
        skipped=skips,
        rejected=rejected,
        linked=len(valid),
        unresolved=total("uncertain"),
        exhausted=labels["exhausted"],
        no_level=labels["no_level"],
        reset=labels["reset"],
        unlinked=labels["unlinked"],
        invalid=labels["invalid_path"],
        through_status=labels["through"],
        any_empty=total("empty"),
        strict=total("strict"),
        price_touches=total("touches"),
        trades=total("printed"),
        venue_matches=total("matched"),
        receipt_matches=total("receipt_matched"),
        ambiguous_keys=total("ambiguous"),
        ties=total("clock_ties"),
        tied_windows=total("near_tie"),
        median_ahead=float(np.median([r["ahead"] for r in rows if r["admitted"]]))
        / UNIT
        if any(r["admitted"] for r in rows)
        else None,
        naive_units=units("naive"),
        no_cancel_units=units("no_cancel"),
        coarse_units=sum(r["mechanical"] for r in valid) / UNIT + total("uncertain"),
        lower_units=units("lower"),
        upper_units=units("upper"),
        upper_with_ties_free=sum(UNIT if r["near_tie"] else r["upper"] for r in rows)
        / UNIT,
        eligible_upper=sum(r["upper"] > 0 for r in valid),
        eligible_lower=sum(r["lower"] > 0 for r in valid),
        naive_net=units("touch_net"),
        net_low=units("lo_net"),
        net_high=units("hi_net"),
        **paired_gap(rows),
    )


def weeks(records):
    """Calendar blocks for the main comparison, large enough to share as aggregates."""
    sums = defaultdict(Counter)
    for r in records:
        if not (
            r["sample"] == "football"
            and r["lag_ms"] == 250
            and r["seconds"] == 60
            and r["lead"] == 15
            and r["side"] == "underdog"
        ):
            continue
        d = date.fromisoformat(r["day"])
        group = sums[d.isocalendar()[:2]]
        group.update(
            n=1,
            touched=r["touches"],
            volume_units=r["naive"],
            lo_units=r["lower"],
            hi_units=r["upper"],
            linked=r["matched"],
        )
    return [
        dict(period=i, **counts)
        for i, (_, counts) in enumerate(sorted(sums.items()), 1)
    ]


def week_uncertainty(data):
    n = np.asarray([x["n"] for x in data])
    gap = np.asarray([x["volume_units"] - x["hi_units"] for x in data])
    if len(data) < 4 or min(n) < 5:
        raise ValueError("insufficiently aggregated weeks")
    g = len(n)
    draw = np.random.default_rng(1771).integers(0, g, (10000, g), dtype=np.int32)
    means = 100 * gap[draw].sum(axis=1) / n[draw].sum(axis=1) / UNIT
    lo, hi = np.quantile(means, [0.025, 0.975])
    return dict(
        weeks=g,
        estimate=100 * gap.sum() / n.sum() / UNIT,
        low=lo,
        high=hi,
        min_week=min(100 * gap / n / UNIT),
        max_week=max(100 * gap / n / UNIT),
    )


def intersect_horizons(records):
    """Follow-up: cumulative credit cannot fall as cancellation is delayed.

    The main envelope is still computed separately for each lifetime. This
    joint restriction assumes an unchanged initial priority and history.
    """
    groups = defaultdict(list)
    for r in records:
        groups[r["key"], r["sample"], r["lead"], r["side"], r["lag_ms"]].append(r)
    totals = defaultdict(Counter)
    for (_, source, lead, side, lag), items in groups.items():
        ordered = sorted(items, key=lambda x: x["seconds"])
        if len({x["seconds"] for x in ordered}) != len(ordered):
            raise ValueError("duplicate horizon")
        lo = np.maximum.accumulate([r["lower"] for r in ordered])
        hi = np.minimum.accumulate([r["upper"] for r in ordered][::-1])[::-1]
        for r, a, b in zip(ordered, lo, hi):
            if a > b:
                raise ValueError("inconsistent cumulative bounds")
            totals[source, lead, side, lag, r["seconds"]].update(
                n=1,
                original_lo=r["lower"],
                original_hi=r["upper"],
                lo=int(a),
                hi=int(b),
                tightened=int(a > r["lower"] or b < r["upper"]),
            )
    return [
        dict(sample=source, lead=lead, side=side, lag_ms=lag, seconds=h, **z)
        for (source, lead, side, lag, h), z in sorted(totals.items())
    ]


def incremental(rs):
    # Hold all nonlinked cases at their common fallback on both sides.
    valid = [r for r in rs if r["status"] == "linked"]

    def number(field):
        return sum(r[field] for r in rs)

    return dict(
        n=len(rs),
        linked=len(valid),
        unresolved=number("uncertain"),
        baseline_low=sum(r["no_cancel"] for r in valid) / UNIT,
        baseline_high=sum(r["mechanical"] for r in valid) / UNIT + number("uncertain"),
        ordered_low=number("lower") / UNIT,
        ordered_high=number("upper") / UNIT,
        tightened_lo=sum(r["lower"] > r["no_cancel"] for r in valid),
        tightened_hi=sum(r["upper"] < r["mechanical"] for r in valid),
        changed=sum(
            r["lower"] > r["no_cancel"] or r["upper"] < r["mechanical"] for r in valid
        ),
        valid_prefix=number("prefix_valid"),
        prefix=number("pre_lower") / UNIT,
        prefix_totals=number("prefix_totals") / UNIT,
        prefix_extra=sum(r["pre_lower"] > r["prefix_totals"] for r in rs),
        retained_changed=sum(
            r["pre_lower"] > r["prefix_totals"]
            or (r["status"] == "linked" and r["upper"] < r["mechanical"])
            for r in rs
        ),
        inferior_prints=number("inferior"),
        matched_inferior=number("matched_inferior"),
        through=number("beyond"),
        through_buffered=number("strict_beyond"),
        through_low=number("late_credit") / UNIT,
        buffered_low=number("conservative_credit") / UNIT,
        joint_low=number("joint_credit") / UNIT,
        **{
            k: number(k) / UNIT
            for mode in ("pre", "late", "conservative", "joint")
            for k in (mode + "_min", mode + "_max")
        },
    )


def group_rows(records, out):
    groups = defaultdict(list)
    subperiods = defaultdict(list)
    fields = ["sample", "lead", "side", "lag_ms", "seconds"]
    for r in records:
        key = tuple(r[k] for k in fields)
        groups[key].append(r)
        if r["lag_ms"] == 250 and r["seconds"] == 60 and r["sample"] != "bitcoin":
            subperiods[(*key, r["day"][:7])].append(r)
    result = []
    clocks = []
    for key, rs in sorted(groups.items()):
        section = dict(zip(fields, key))
        result.append(dict(**section, **summarize(rs)))
        if key[-1] != 60 or key[0] == "bitcoin":
            continue
        clocks.append(
            dict(
                **section,
                **{
                    k: sum(r[k] for r in rs)
                    for k in (
                        "exact_trades",
                        "exact_receipt_matched",
                        "exact_matched",
                        "receipt_aggregate_failure",
                        "exact_venue_failure",
                        "order_changes",
                        "clock_ties",
                    )
                },
            )
        )
    write_csv(
        out / "path_increment.csv",
        [
            dict(**dict(zip(fields, k)), **incremental(rs))
            for k, rs in sorted(groups.items())
        ],
    )
    write_csv(out / "queue_bounds.csv", result)
    write_csv(out / "feed_alignment.csv", clocks)
    sub = []
    for key, rs in sorted(subperiods.items()):
        sub.append(dict(**dict(zip(fields + ["month"], key)), **summarize(rs)))
    write_csv(out / "queue_months.csv", sub)


def receipt_sensitivity(previous, revised):
    """Keep the former fixed-buffer comparison separate from economic results."""
    keys = ("side", "lag_ms", "seconds")

    def collect(data):
        g = defaultdict(list)
        for x in data:
            g[tuple(x[k] for k in keys)].append(x)
        return g

    a, b = map(collect, (previous, revised))
    if set(a) != set(b):
        raise ValueError("grid changed with receipt buffer")
    rows = []
    for key in sorted(a):
        before = {x["key"]: x for x in a[key]}
        after = {x["key"]: x for x in b[key]}
        if (
            len(before) != len(a[key])
            or len(after) != len(b[key])
            or set(before) != set(after)
        ):
            raise ValueError("sample changed with receipt buffer")
        if any(
            before[i]["ahead"] != after[i]["ahead"]
            or before[i]["admitted"] != after[i]["admitted"]
            for i in before
        ):
            raise ValueError("a later receipt changed admission")
        r = dict(zip(keys, key))
        r.update(
            n=len(before),
            status_changes=sum(
                before[i]["status"] != after[i]["status"] for i in before
            ),
        )
        for label, group in (("buffer", a[key]), ("complete", b[key])):
            calc = incremental(group)
            r[label + "_invalid"] = sum(x["status"] == "invalid_path" for x in group)
            for metric in (
                "ordered_low",
                "ordered_high",
                "prefix_totals",
                "prefix",
                "through_low",
                "buffered_low",
                "pre_min",
                "pre_max",
                "late_min",
                "late_max",
                "conservative_min",
                "conservative_max",
            ):
                r[label + "_" + metric] = calc[metric]
        rows.append(r)
    return rows


def run(nfl, depth, mirror, btc, validation, out, private, main):
    first = replay(nfl_windows(nfl, depth))
    second = replay(nfl_windows(nfl, mirror, True))

    def keys(sample):
        return {
            (r["key"], r["lead"], r["side"], r["lag_ms"], r["seconds"]) for r in sample
        }

    if keys(first) != keys(second):
        raise ValueError("fixture roster mismatch across listings")
    _, inventory = load_states(mirror)
    windows, source = bitcoin.windows(btc)
    coin = replay(windows)
    original, previous_source = bitcoin.windows(btc, original_buffer=True)
    if previous_source["files"] != source["files"] or any(
        (x.key, x.signal, x.seed) != (y.key, y.signal, y.seed)
        for x, y in zip(windows, original, strict=True)
    ):
        raise ValueError("input or decision changed in the timing comparison")
    write_csv(out / "bitcoin_timing.csv", receipt_sensitivity(replay(original), coin))
    del original
    comparisons = {
        r["ticker"]: r
        for r in main
        if r["series"] == "KXBTC15M" and r["timing"] == "minute5"
    }
    matches = Counter()
    from .level2 import top

    for w in windows:
        if w.key in comparisons and top(w.seed) and w.signal:
            matches["paired"] += 1
            r = comparisons[w.key]
            matches["both_prices_exact"] += int(
                (*w.signal[:2], *top(w.seed)[:2])
                == (r["signal_bid"], r["signal_ask"], r["entry_bid"], r["entry_ask"])
            )
            matches["same_direction"] += int(
                (sum(w.signal[:2]) > UNIT) == bool(r["f_yes"])
            )
    source["minute_comparison"] = dict(matches)
    (out / "bitcoin_audit.json").write_text(
        json.dumps(
            {
                **source,
                "files": {k: {"rows": v["rows"]} for k, v in source["files"].items()},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    records = first + second + coin
    write_csv(private / "priority_ledger.csv", records)
    group_rows(records, out)
    write_csv(out / "horizon_intersection.csv", intersect_horizons(records))
    weekly = weeks(records)
    write_csv(out / "priority_weeks.csv", weekly)
    intervals = week_uncertainty(weekly)
    intervals["mirror_day_files"] = len(inventory)
    intervals["mirror_messages"] = sum(int(x["rows"]) for x in inventory)
    intervals["mirror_closing_verified"] = sum(int(x["closing"]) for x in inventory)
    intervals["mirror_clock_backsteps"] = sum(int(x["backsteps"]) for x in inventory)
    (out / "priority_audit.json").write_text(json.dumps(intervals, indent=2) + "\n")
    tag = tagged.run(validation, out)
    return {
        "nfl_mirror_depth": [r["sha256"] for r in inventory],
        "bitcoin_level2_and_tape": [f["sha256"] for f in source["files"].values()],
        "nasdaq_validation": [row["sha256"] for row in tag[:-1]],
    }
