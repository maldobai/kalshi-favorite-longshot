"""Descriptive agreement with anonymous FIFO before and after the PSX change."""

from collections import Counter
from statistics import mean

CHANGE = "20191101"
VENUES = ("BX", "PSX")
PERIODS = ("pre", "post")
FIELDS = (
    "n",
    "touch",
    "actual",
    "terminal_unresolved",
    "terminal_error",
    "terminal_conflict",
    "path_unresolved",
    "path_error",
    "path_conflict",
    "path_false_positive",
    "path_false_negative",
    "older_at_first",
    "later_before_tag",
    "incompatible",
    "miss_with_older",
    "false_alarm_with_later",
    "new_lower",
    "new_upper",
    "lower_wrong",
    "upper_wrong",
    "resolved_correct",
    "resolved_wrong",
    "reopened",
)


def group(day):
    return "pre" if day < CHANGE else "post"


def rate(z, conditional=False):
    return (
        10000
        * (z["path_error"] + z["path_conflict"])
        / z["touch" if conditional else "n"]
    )


def row(venue, period, date, z):
    failure = z["path_error"] + z["path_conflict"]
    if not 0 <= failure <= z["touch"] <= z["n"]:
        raise ValueError("invalid failure count")
    return dict(
        venue=venue,
        period=period,
        date=date,
        **z,
        failures=failure,
        per10k=rate(z),
        traded_per10k=rate(z, True) if z["touch"] else None,
        loss_1_per10k=10000
        * (
            z["path_error"]
            - z["terminal_error"]
            + 0.01 * (z["path_unresolved"] - z["terminal_unresolved"])
        )
        / z["n"],
        loss_5_per10k=10000
        * (
            z["path_error"]
            - z["terminal_error"]
            + 0.05 * (z["path_unresolved"] - z["terminal_unresolved"])
        )
        / z["n"],
    )


def total(block):
    vals = list(block)
    return Counter({k: sum(x[k] for x in vals) for k in FIELDS})


def compare_venues(cells):
    panel = {}
    for r in cells:
        if (
            r["feed"] == "LOBSTER"
            or r["design"] != "tag"
            or int(r["seconds"]) != 60
            or r["segment"] != "all"
        ):
            continue
        key = (r["feed"].split("_")[0], r["date"], r["symbol"])
        if key in panel or int(r["n"]) <= 0:
            raise ValueError("duplicate or empty stock-day")
        if int(r["path_error"]) + int(r["path_conflict"]) > int(r["touch"]):
            raise ValueError("invalid count for the traded subsample")
        panel[key] = {k: int(r[k]) for k in FIELDS}
    days = sorted({d for _, d, _ in panel})
    symbols = sorted({s for _, _, s in panel})
    if not all((v, d, s) in panel for v in VENUES for d in days for s in symbols):
        raise ValueError("unbalanced matched-venue sample")
    combos = {
        (v, d): total(panel[v, d, s] for s in symbols) for v in VENUES for d in days
    }
    rates = [row(v, group(d), d, combos[v, d]) for d in days for v in VENUES]
    for p in PERIODS:
        for v in VENUES:
            rates.append(
                row(v, p, "pooled", total(combos[v, d] for d in days if group(d) == p))
            )
    contrasts = []

    def gap(d, style):
        if style == "stock_day":
            return mean(
                rate(panel["PSX", d, s]) - rate(panel["BX", d, s]) for s in symbols
            )
        return rate(combos["PSX", d], style == "traded_day") - rate(
            combos["BX", d], style == "traded_day"
        )

    for style in ("day", "stock_day", "traded_day"):
        for omitted in ["none"] + days:
            obs = {
                p: [gap(d, style) for d in days if group(d) == p and d != omitted]
                for p in PERIODS
            }
            pre, post = (mean(obs[p]) for p in PERIODS)
            contrasts.append(
                dict(
                    weight=style,
                    omit=omitted,
                    before=len(obs["pre"]),
                    after=len(obs["post"]),
                    gap_pre=pre,
                    gap_post=post,
                    difference=pre - post,
                )
            )
    return rates, contrasts
