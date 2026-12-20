"""Paired, exposure-weighted and calendar comparisons of execution rules.

Inputs are the anonymous release tables. These functions use no statistical
package, and treat dates as descriptive blocks. Rates are unrounded until output.
"""

from collections import defaultdict
from datetime import date
from statistics import mean
from .price_check import select, total, groups, err, loss
from .price_panels import SCORES


def rate(num, den, scale=10000):
    return scale * float(num) / den if den else None


def reduction(x, a, b):
    return x[a + "_open"] - x[b + "_open"]


def crossover(x, a, b):
    drop = reduction(x, a, b)
    extra = err(x, b) - err(x, a)
    return rate(extra, drop, 100) if drop > 0 and extra >= 0 else None


def measures(x, m):
    return dict(
        n=x["n"],
        hits=x["hit"],
        traded=x["traded"],
        open=x[m + "_open"],
        fp=x[m + "_fp"],
        fn=x[m + "_fn"],
        errors=err(x, m),
        conflicts=x[m + "_conflict"],
        wrong_rate=rate(err(x, m), x["n"]),
        failure_rate=rate(err(x, m) + x[m + "_conflict"], x["n"]),
        open_rate=rate(x[m + "_open"], x["n"]),
        loss1=loss(x, m, 0.01),
        loss5=loss(x, m, 0.05),
    )


def compare(x, a, b):
    return dict(
        removed=reduction(x, a, b),
        extra_errors=err(x, b) - err(x, a),
        drop_rate=rate(reduction(x, a, b), x["n"]),
        error_rate=rate(err(x, b) - err(x, a), x["n"]),
        crossover_pct=crossover(x, a, b),
        net1=loss(x, b, 0.01) - loss(x, a, 0.01),
        net5=loss(x, b, 0.05) - loss(x, a, 0.05),
    )


def week(day):
    return date.fromisoformat(day).isocalendar()[:2]


def matched_gap(events, fields):
    """Compare only strata with both price classes. No cross-stratum smoothing."""
    q = groups(events, (*fields, "different"))
    matched = sorted({k[:-1] for k in q if k[-1] == 1 and (*k[:-1], 0) in q})
    gaps = []
    weights = []
    base = []
    bydate = defaultdict(list)
    for key in matched:
        ordinary = q[(*key, 0)]
        other = q[(*key, 1)]
        diff = rate(other["bypasses"], other["n"], 100) - rate(
            ordinary["bypasses"], ordinary["n"], 100
        )
        gaps.append(diff)
        weights.append(other["n"])
        base.append(ordinary["n"])
        bydate[key[0]].append(diff)
    return dict(
        cells=len(matched),
        days=len(bydate),
        positive=sum(g > 0 for g in gaps),
        flat=sum(g == 0 for g in gaps),
        exceptions=sum(weights),
        at_display=sum(base),
        equal_cell_pp=mean(gaps) if gaps else None,
        equal_date_pp=mean(mean(v) for v in bydate.values()) if gaps else None,
        weighted_pp=sum(g * w for g, w in zip(gaps, weights)) / sum(weights)
        if gaps
        else None,
    )


def exposure(x):
    """Exposure with a mark available. Scale losses to bp per 10,000 sampled orders."""
    y = {}
    for m in SCORES:
        y[m] = dict(
            covered=x["markable"],
            hit=x["marked_hits"],
            wrong=rate(x[m + "_wrong_bp"], x["markable"]),
            open=rate(x[m + "_open_bp"], x["markable"]),
            price_gap=rate(x["repricing"], x["markable"]),
        )
    return y


def by_day(p):
    events = p["events"]
    trials = p["tags"]
    tab = []
    for (day,), x in sorted(groups(trials, ("date",)).items()):
        matched = select(events, contested=1, date=day)
        same = total(select(matched, different=0))
        diff = total(select(matched, different=1))
        z = select(trials, date=day)
        ordinary = total(select(z, different=0))
        band = total(select(z, different=1))

        def ppm(r):
            return rate(r["bypasses"], r["n"], 100)

        delta = ppm(diff) - ppm(same) if same["n"] and diff["n"] else None
        tab.append(
            dict(
                date=day,
                n=x["n"],
                same=same["n"],
                different=diff["n"],
                same_bypass=same["bypasses"],
                different_bypass=diff["bypasses"],
                same_reference_miss=same["shared_miss"]
                + same["display_only"]
                + same["neither"],
                different_reference_miss=diff["shared_miss"]
                + diff["display_only"]
                + diff["neither"],
                same_first=same["first_exec"],
                same_first_bypass=same["first_pass"],
                different_first=diff["first_exec"],
                different_first_bypass=diff["first_pass"],
                ordinary_rate=ppm(same),
                different_rate=ppm(diff),
                gap=delta,
                first_trades=x["traded"],
                hits=x["hit"],
                ordinary_fail=err(ordinary, "P") + ordinary["P_conflict"],
                flagged_fail=err(band, "P") + band["P_conflict"],
                flagged=band["n"],
                fixed_E=x["flag_E_open"],
                fixed_P=x["flag_P_open"],
                plus_right=x["flag_correct"],
                plus_wrong=x["flag_wrong"],
                reopen=x["flag_reopened"],
                right_rate=rate(x["flag_correct"], x["n"]),
                wrong_rate=rate(x["flag_wrong"], x["n"]),
                improved=rate(x["refine_correct"], x["n"]),
                worsened=rate(x["refine_wrong"], x["n"]),
                **compare(x, "flag_E", "flag_P"),
            )
        )
    return tab


def bundle(data, group, venue, dates=None):
    # Cohort and venue are always explicit to prevent accidental transport across samples.
    return {
        k: [
            r
            for r in rows
            if r["venue"] == venue
            and r["group"] == group
            and (dates is None or r["date"] in dates)
        ]
        for k, rows in data.items()
        if k != "sessions"
    }


def leaveouts(p):
    """Omit a date, ISO week, calendar month, or stock. Values are pooled within each complement."""
    t = p["tags"]
    e = select(p["events"], contested=1)

    def summarize(t, e):
        q = total(t)
        x = total(select(e, different=0))
        y = total(select(e, different=1))
        g = (
            (rate(y["bypasses"], y["n"], 100) - rate(x["bypasses"], x["n"], 100))
            if x["n"] and y["n"]
            else None
        )
        return dict(
            gap=g,
            correct=rate(q["flag_correct"], q["n"]),
            wrong=rate(q["flag_wrong"], q["n"]),
            pure_fail=rate(err(q, "P") + q["P_conflict"], q["n"]),
            mixed_fail=rate(err(q, "mixed_P") + q["mixed_P_conflict"], q["n"]),
            **compare(q, "flag_E", "flag_P"),
        )

    yield dict(by="pooled", omit="none", **summarize(t, e))
    for k, fn in [
        ("date", lambda x: x["date"]),
        ("week", lambda x: week(x["date"])),
        ("month", lambda x: x["date"][:6]),
        ("symbol", lambda x: x["symbol"]),
    ]:
        names = sorted({fn(x) for x in t})
        if len(names) < 2:
            continue
        for val in names:
            label = f"{val[0]}W{val[1]:02}" if k == "week" else val
            yield dict(
                by=k,
                omit=label,
                **summarize(
                    [x for x in t if fn(x) != val], [x for x in e if fn(x) != val]
                ),
            )


def daily_rate(rows, numerator, denominator, scale=10000):
    z = groups(rows, ("date",))
    return {
        k[0]: rate(sum(x[j] for j in numerator), x[denominator], scale)
        for k, x in z.items()
        if x[denominator]
    }


def regimes(data, group):
    """Equal-date PSX less BX on the nine development sessions. Never include fresh dates."""
    change = "20191101"
    for name, table, keys, nums, den in [
        ("all_failures", "tags", {}, ("P_fp", "P_fn", "P_conflict"), "n"),
        ("endpoint_failures", "tags", {}, ("E_fp", "E_fn", "E_conflict"), "n"),
        (
            "ordinary_failures",
            "tags",
            dict(different=0),
            ("P_fp", "P_fn", "P_conflict"),
            "n",
        ),
        (
            "fixed_failures",
            "tags",
            {},
            ("flag_P_fp", "flag_P_fn", "flag_P_conflict"),
            "n",
        ),
        ("traded_failures", "tags", {}, ("P_fp", "P_fn", "P_conflict"), "traded"),
        (
            "ordinary_bypass",
            "events",
            dict(different=0, contested=1),
            ("bypasses",),
            "n",
        ),
        (
            "ordinary_surviving",
            "events",
            dict(different=0, contested=1),
            ("strict",),
            "n",
        ),
        (
            "ordinary_regular",
            "events",
            dict(different=0, contested=1),
            ("post_pass",),
            "n",
        ),
        ("other_bypass", "events", dict(different=1, contested=1), ("bypasses",), "n"),
    ]:
        level = {}
        for venue in ("BX", "PSX"):
            level[venue] = daily_rate(
                select(data[table], group=group, venue=venue, **keys), nums, den
            )
        if set(level["BX"]) != set(level["PSX"]) or len(level["BX"]) != 9:
            raise ValueError("empty venue-date denominator")
        pairs = {
            day: level["PSX"][day] - level["BX"][day] for day in sorted(level["BX"])
        }
        pre = [x for d, x in pairs.items() if d < change]
        post = [x for d, x in pairs.items() if d >= change]

        def diff(skip):
            return mean(x for d, x in pairs.items() if d != skip and d < change) - mean(
                x for d, x in pairs.items() if d != skip and d >= change
            )

        omissions = [diff(d) for d in pairs]
        yield dict(
            metric=name,
            pre=mean(pre),
            post=mean(post),
            change=diff(None),
            min_omit=min(omissions),
            max_omit=max(omissions),
            pre_positive=sum(x > 0 for x in pre),
            post_positive=sum(x > 0 for x in post),
        )


def missing_flags(x, flagged, cents):
    """Exploratory robustness of the ordered-minus-endpoint loss to a missed flag.

    Only the flag is suppressed, at the exposure level. All quantities stay in
    the book. Loss units here are hundredths of one definitive mistake.
    """
    if not 0 < cents < 100 or flagged["EP_flips"] or x["n"] <= 0:
        raise ValueError("invalid sensitivity inputs")

    def delta(k, h):
        return 100 * (err(x, h) - err(x, k)) + cents * (x[h + "_open"] - x[k + "_open"])

    full = delta("flag_E", "flag_P")
    blind = delta("E", "P")
    # An undetected price exception gives the raw-rule scoring difference.
    # Reopening a wrong endpoint decision helps. Reopening a right one costs c.
    reopened_wrong = flagged["EP_wrong"] - err(flagged, "P") + err(flagged, "E")
    reopened_right = flagged["EP_reopened"] - reopened_wrong
    if min(reopened_wrong, reopened_right) < 0:
        raise ValueError("wrong transition decomposition")
    effects = (
        (100 - cents, flagged["EP_wrong"]),
        (cents, reopened_right),
        (-cents, flagged["EP_correct"]),
        (cents - 100, reopened_wrong),
    )
    if sum(change * n for change, n in effects) != blind - full:
        raise ValueError("flag loss accounting")
    risk = full
    threshold = 0 if risk >= 0 else None
    used = 0
    for penalty, count in sorted(effects, reverse=True):
        if threshold is not None or penalty <= 0:
            break
        if risk + count * penalty >= 0:
            threshold = used + (-risk + penalty - 1) // penalty
            break
        risk += count * penalty
        used += count
    crossing = 100 * blind / (blind - full) if blind > 0 and full < 0 else None
    return dict(
        cost_pct=cents,
        blind=100 * blind / x["n"],
        complete=100 * full / x["n"],
        crossing_pct=crossing,
        minimum_misses=threshold,
        flagged=flagged["n"],
    )
