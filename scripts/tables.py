"""Print-ready, data-dependent results for the standalone equity manuscript."""

from datetime import datetime
from statistics import mean
from study.price_check import groups, PANEL, ROOT, select, total, err, check
from study.price_measures import (
    rate,
    bundle,
    by_day,
    matched_gap,
    missing_flags,
    measures,
    exposure,
    compare,
    leaveouts,
    regimes,
    week,
)
from study.price_panels import SCORES

LABELS = {
    "E": "Endpoint",
    "P": "Ordered",
    "guard_E": "Size, endpoint",
    "guard_P": "Size, ordered",
    "minimum_last": "Minimum and last trade",
    "flag_E": "Flag, endpoint",
    "flag_P": "Flag, ordered",
    "mixed_E": "Mixed, endpoint",
    "mixed_P": "Mixed, ordered",
    "abstain_E": "Abstain, endpoint",
    "abstain_P": "Abstain, ordered",
}
COHORTS = (("core", "Five"), ("other", "Other"))


def row(*args):
    return " & ".join(map(str, args)) + r" \\"


def number(x):
    return f"{int(x):,}"


def f(x, n=2):
    return "---" if x is None else f"{x:,.{n}f}"


def signed(x, n=2):
    return "---" if x is None else "$" + f"{x:+,.{n}f}" + "$"


def pct(a, b, n=2):
    return f(rate(a, b, 100), n)


def date_label(d):
    return datetime.strptime(d, "%Y%m%d").strftime("%Y-%m-%d")


def subset(q, name, **terms):
    return total(select(q[name], **terms))


def span(values, n=2):
    return "$[" + f(min(values), n) + ", " + f(max(values), n) + "]$"


class Output:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(exist_ok=True, parents=True)
        self.macros = {}

    def emit(self, name, records):
        (self.directory / (name + ".tex")).write_text("\n".join(records) + "\n")

    def update(self, **values):
        if self.macros.keys() & values.keys():
            raise ValueError("repeated estimate")
        self.macros.update(values)

    def save(self):
        self.emit(
            "estimates",
            [
                r"\newcommand{\res" + k + "}{" + str(v) + "}"
                for k, v in self.macros.items()
            ],
        )


def panels(out, fresh, development):
    listings = []
    events = []
    origins = []
    adjusted = []
    transfer = []
    for group, label in COHORTS:
        for name, p in [
            ("Nasdaq", bundle(fresh, group, "Nasdaq")),
            ("BX, March 2020", bundle(fresh, group, "BX")),
            ("BX, original", bundle(development, group, "BX")),
            ("PSX, original", bundle(development, group, "PSX")),
        ]:
            info = p["symbols"]
            e = total(p["events"])
            q = total(p["tags"])
            if not info:
                continue
            listings.append(
                row(
                    name,
                    label,
                    number(len({x["date"] for x in info})),
                    number(sum(x["state"] == "ok" for x in info)),
                    number(e["n"]),
                    number(subset(p, "events", contested=1)["n"]),
                    number(q["n"]),
                    number(q["hit"]),
                )
            )
        p = bundle(fresh, group, "Nasdaq")
        for z, txt in [(0, "At display"), (1, "Different")]:
            raw = subset(p, "events", different=z)
            y = subset(p, "events", different=z, contested=1)
            events.append(
                row(
                    label,
                    txt,
                    number(raw["n"]),
                    number(y["n"]),
                    number(y["bypasses"]),
                    pct(y["bypasses"], y["n"]),
                    pct(y["strict"], y["n"]),
                    pct(y["bypass_qty"], y["quantity"]),
                )
            )
            if group == "core":
                if not z:
                    out.update(
                        PlainN=number(y["n"]),
                        PlainRate=pct(y["bypasses"], y["n"]),
                        PlainAll=pct(raw["bypasses"], raw["n"]),
                        PlainPass=number(raw["bypasses"]),
                        PlainStrict=pct(y["strict"], y["n"]),
                        PlainEarly=number(raw["open_pass"]),
                    )
                else:
                    out.update(
                        SpecialN=number(y["n"]),
                        SpecialRate=pct(y["bypasses"], y["n"]),
                        SpecialAll=pct(raw["bypasses"], raw["n"]),
                        SpecialStrict=pct(y["strict"], y["n"]),
                        More=number(raw["more_aggressive"]),
                        Less=number(raw["less_aggressive"]),
                        PriceCount=number(raw["n"]),
                        Printed=number(y["printed"]),
                        PrintRate=pct(y["printed_bypasses"], y["printed"]),
                    )
        for suffix, days in [
            ("First", {"20191018"}),
            ("Later", {r["date"] for r in p["tags"]} - {"20191018"}),
        ]:
            if not days:
                continue
            y = bundle(fresh, group, "Nasdaq", days)
            for z, txt in [(0, "At"), (1, "Away")]:
                r = subset(y, "events", different=z, contested=1)
                clean = total(
                    [
                        x
                        for x in y["risk"]
                        if x["different"] == z
                        and x["inherited"] == 0
                        and x["depth_group"] > 0
                    ]
                )
                origins.append(
                    row(
                        label,
                        suffix,
                        txt,
                        number(r["n"]),
                        number(r["pre_pass"]),
                        number(r["open_pass"]),
                        number(r["regular_pass"]),
                        number(clean["n"]),
                        number(clean["bypasses"]),
                    )
                )
                if group == "core" and suffix == "Later" and z == 0:
                    out.update(
                        LaterPass=number(r["bypasses"]),
                        LaterOpen=number(r["open_pass"]),
                        LaterNew=number(r["regular_pass"]),
                        LaterClean=number(clean["n"]),
                        LaterCleanPass=number(clean["bypasses"]),
                    )
        for which, ev, fields in [
            ("Stock and date", select(p["events"], contested=1), ("date", "symbol")),
            (
                "Depth and time",
                [x for x in p["risk"] if x["depth_group"] > 0],
                ("date", "depth_group", "phase", "inherited"),
            ),
            (
                "Joint",
                [x for x in p["risk"] if x["depth_group"] > 0],
                ("date", "symbol", "depth_group", "phase", "inherited"),
            ),
        ]:
            d = matched_gap(ev, fields)
            adjusted.append(
                row(
                    label,
                    which,
                    number(d["cells"]),
                    number(d["positive"]),
                    number(d["at_display"]),
                    number(d["exceptions"]),
                    f(d["equal_date_pp"]),
                    f(d["weighted_pp"]),
                )
            )
            if group == "core" and which == "Joint":
                out.update(
                    JointMatch=number(d["cells"]),
                    JointPositive=number(d["positive"]),
                    JointGap=f(d["equal_date_pp"]),
                    JointWeight=f(d["weighted_pp"]),
                    KeepAt=pct(
                        d["at_display"],
                        subset(p, "events", contested=1, different=0)["n"],
                    ),
                    KeepAway=pct(
                        d["exceptions"],
                        subset(p, "events", contested=1, different=1)["n"],
                    ),
                )
            if group == "core" and which == "Stock and date":
                out.update(
                    EqualStockGap=f(d["equal_date_pp"]),
                    Matched=number(d["cells"]),
                    Higher=number(d["positive"]),
                )
        for v, tab in [("Nasdaq", p), ("BX", bundle(fresh, group, "BX"))]:
            if not tab["tags"]:
                continue
            for z, txt in [(0, "No"), (1, "Yes")]:
                x = subset(tab, "tags", different=z)
                transfer.append(
                    row(
                        v,
                        label,
                        txt,
                        number(x["n"]),
                        number(x["traded"]),
                        number(x["hit"]),
                        number(x["E_open"]),
                        number(x["P_open"]),
                        number(err(x, "P")),
                        number(x["P_conflict"]),
                    )
                )
        if group == "core":
            info = p["symbols"]
            tags = total(p["tags"])
            ev = total(p["events"])
            out.update(
                CoreSessions=number(len({x["date"] for x in info})),
                N=number(tags["n"]),
                Hits=number(tags["hit"]),
                Touch=number(tags["traded"]),
                Exec=number(ev["n"]),
                Contested=number(subset(p, "events", contested=1)["n"]),
                Weeks=number(len({week(x["date"]) for x in info})),
                EvenPrice=number(
                    ev["explicit_price"] - ev["more_aggressive"] - ev["less_aggressive"]
                ),
                Backsteps=number(sum(i["backsteps"] for i in info)),
                Missing=number(sum(i["missing_minutes"] for i in info)),
            )
        else:
            out.update(
                ExtraTags=number(total(p["tags"])["n"]),
                ExtraMissing=number(sum(x["state"] != "ok" for x in p["symbols"])),
            )
        listings.append(r"\addlinespace[2pt]")
    out.emit("panels", listings[:-1])
    out.emit("direct", events)
    out.emit("origins", origins)
    out.emit("adjustments", adjusted)
    out.emit("exceptions", transfer)


def tags(out, fresh):
    core = bundle(fresh, "core", "Nasdaq")
    x = total(core["tags"])
    c = subset(core, "tags", different=1)
    keep = subset(core, "tags", different=0)
    v = total(core["values"])
    a = compare(x, "E", "P")
    b = compare(x, "flag_E", "flag_P")
    daily = by_day(core)
    out.update(
        Flagged=number(c["n"]),
        FlaggedPct=pct(c["n"], x["n"]),
        FlaggedHits=number(c["price_hits"]),
        NoFlag=number(keep["n"]),
        ErrorP=number(err(x, "P")),
        Conflicts=number(x["P_conflict"]),
        FlagE=number(x["flag_E_open"]),
        FlagP=number(x["flag_P_open"]),
        FlagFail=number(err(c, "P") + c["P_conflict"]),
        UntaggedFail=number(err(keep, "P") + keep["P_conflict"]),
        AllFail=number(err(x, "P") + x["P_conflict"]),
        PlainGains=number(a["removed"]),
        SimpleExtra=number(a["extra_errors"]),
        PlainCross=f(a["crossover_pct"]),
        SafeCorrect=number(x["flag_correct"]),
        SafeWrong=number(x["flag_wrong"]),
        SafeReopen=number(x["flag_reopened"]),
        SafeRate=f(rate(x["flag_correct"], x["n"])),
        SafeBadRate=f(rate(x["flag_wrong"], x["n"]), 3),
        SafeDrop=f(b["drop_rate"]),
        MixedOpen=number(x["mixed_P_open"]),
        MixedErrors=number(err(x, "mixed_P")),
        MixedRight=number(x["refine_correct"]),
        MixedWrong=number(x["refine_wrong"]),
        PureBad=number(x["pure_invalid"]),
        MixedBad=number(x["mixed_invalid"]),
        Mark=number(v["markable"]),
        MarkPct=pct(v["markable"], x["n"]),
        PriceGap=f(rate(v["repricing"], v["markable"])),
        Before=number(x["older"]),
        After=number(x["later"]),
        TagLate=number(x["later_ordinary"]),
        TagFirst=number(x["older"] - x["older_diff"]),
        MaxWrongDay=f(max(t["wrong_rate"] for t in daily), 3),
        MinRightDay=f(min(t["right_rate"] for t in daily)),
        MaxRightDay=f(max(t["right_rate"] for t in daily)),
        DaysGain=number(sum(t["removed"] > 0 for t in daily)),
    )

    def mode(k):
        r = measures(x, k)
        return row(
            LABELS[k],
            *[number(r[j]) for j in ("open", "fp", "fn", "conflicts")],
            f(r["loss1"], 3),
            f(r["loss5"], 3),
        )

    out.emit("classifications", [mode(k) for k in SCORES])
    cash = exposure(v)
    out.emit(
        "value",
        [
            row(
                LABELS[k],
                f(cash[k]["wrong"], 3),
                f(cash[k]["open"], 3),
                f(cash[k]["wrong"] + 0.01 * cash[k]["open"], 3),
                f(cash[k]["wrong"] + 0.05 * cash[k]["open"], 3),
            )
            for k in (
                "E",
                "P",
                "guard_E",
                "guard_P",
                "flag_E",
                "flag_P",
                "mixed_E",
                "mixed_P",
            )
        ],
    )
    out.update(
        ValueBefore=f(cash["flag_E"]["open"], 2),
        ValueAfter=f(cash["flag_P"]["open"], 2),
    )
    days = [
        row(
            date_label(d["date"]),
            number(d["n"]),
            number(d["flagged"]),
            number(d["ordinary_fail"]),
            number(d["flagged_fail"]),
            number(d["plus_right"]),
            number(d["plus_wrong"]),
            f(d["drop_rate"]),
        )
        for d in daily
    ]
    out.emit("daily", days)
    signs = []
    for g, title in COHORTS:
        panel = bundle(fresh, g, "Nasdaq")
        q = total(panel["tags"])
        observations = by_day(panel)
        subset_rows = list(leaveouts(panel))
        positive = sum(d["gap"] > 0 for d in observations if d["gap"] is not None)
        gap = mean(d["gap"] for d in observations if d["gap"] is not None)
        if g == "core":
            out.update(
                DatesHigher=number(positive),
                AvgGap=f(gap),
                AvgNew=f(mean(d["right_rate"] for d in observations)),
                AvgWrong=f(mean(d["wrong_rate"] for d in observations), 3),
            )
            ex_dec = total(
                [r for r in panel["tags"] if not r["date"].startswith("202512")]
            )
            dec = total([r for r in panel["tags"] if r["date"].startswith("202512")])
            out.update(
                OutsideN=number(ex_dec["n"]),
                OutsideDates=number(
                    len(
                        {
                            r["date"]
                            for r in panel["tags"]
                            if not r["date"].startswith("202512")
                        }
                    )
                ),
                OutsideCorrect=f(rate(ex_dec["flag_correct"], ex_dec["n"])),
                OutsideWrong=number(ex_dec["flag_wrong"]),
                InsideCorrect=f(rate(dec["flag_correct"], dec["n"])),
            )
        for name, k in [
            ("Date", "date"),
            ("Week", "week"),
            ("Month", "month"),
            ("Stock", "symbol"),
        ]:
            selected = [r for r in subset_rows if r["by"] == k]
            if selected:
                signs.append(
                    row(
                        title,
                        name,
                        number(len(selected)),
                        span([r["gap"] for r in selected]),
                        span([r["correct"] for r in selected]),
                        span([r["wrong"] for r in selected], 3),
                    )
                )
        if g != "core":
            out.update(
                ExtraRight=number(q["flag_correct"]),
                ExtraWrong=number(q["flag_wrong"]),
            )
    out.emit("omissions", signs)


def controls(out, fresh, dev):
    source = bundle(fresh, "core", "Nasdaq")
    rows = []
    unchanged = select(source["exposures"], design="tag", different=0)
    primary = total(unchanged)
    withdr = total(select(unchanged, ending="withdrawal"))["EP_correct"]
    lasting = total(select(unchanged, ending="full"))["EP_correct"]
    if primary["EP_correct"] != total(source["tags"])["flag_correct"]:
        raise ValueError("withdrawal partition differs from paired results")
    fixed = subset(source, "exposures", design="join", ending="full", different=0)
    marked = subset(source, "exposures", design="join", ending="full", different=1)
    out.update(
        SafeWithdrawal=number(withdr),
        SafeHorizon=number(lasting),
        SafeResidual=number(primary["EP_correct"] - withdr - lasting),
        SafeWithdrawalShare=pct(withdr, primary["EP_correct"]),
        MarkerGain=number(fixed["E_open"] - fixed["P_open"]),
        MarkerFailures=number(err(fixed, "P")),
        MarkerFlagErrors=number(err(marked, "P")),
    )
    stages = [
        ("withdrawal", "Withdrawn"),
        ("depletion", "Depleted"),
        ("full", "Full window"),
        ("residual", "Other"),
    ]
    for k, title in [("tag", "Tagged"), ("minute", "Minute"), ("join", "At join")]:
        for cut, label in stages:
            if cut == "withdrawal" and k != "tag":
                continue
            exposures = select(source["exposures"], design=k)
            a = total(
                [
                    r
                    for r in exposures
                    if (
                        r["ending"] in ["close", "exit", "interrupt"]
                        if cut == "residual"
                        else r["ending"] == cut
                    )
                ]
            )
            rows.append(
                row(
                    title,
                    label,
                    *[
                        number(z)
                        for z in (
                            a["n"],
                            a["hit"],
                            a["E_open"],
                            err(a, "E"),
                            a["P_open"],
                            err(a, "P"),
                        )
                    ],
                )
            )
        rows.append(r"\addlinespace[2pt]")
    out.emit("stopping", rows[:-1])
    by = total(select(source["exposures"], design="tag"))
    withdrawals = subset(source, "exposures", design="tag", ending="withdrawal")
    entire = subset(source, "exposures", design="tag", ending="full")
    original = subset(source, "exposures", design="minute", ending="full")
    paired = subset(source, "exposures", design="join", ending="full")
    out.update(
        WithdrawalPct=pct(withdrawals["n"], by["n"]),
        Full=number(entire["n"]),
        EarlyChanges=number(withdrawals["EP_correct"] + withdrawals["EP_wrong"]),
        Changed=number(by["EP_correct"] + by["EP_wrong"]),
        FullRight=number(entire["EP_correct"]),
        FullWrong=number(entire["EP_wrong"]),
        GridPositive=number(original["hit"]),
        GridFull=number(original["n"]),
        JoinFull=number(paired["n"]),
        JoinHit=number(paired["hit"]),
        Scheduled=number(total(source["symbols"])["minutes"]),
    )
    bench = []
    for g, label in COHORTS:
        d = bundle(fresh, g, "Nasdaq")
        q = total(d["tags"])
        for a, b in [
            ("E", "P"),
            ("guard_E", "guard_P"),
            ("guard_E", "P"),
            ("flag_E", "flag_P"),
            ("mixed_E", "mixed_P"),
        ]:
            r = compare(q, a, b)
            pivot = f(r["crossover_pct"]) if r["extra_errors"] >= 0 else "---"
            bench.append(
                row(
                    label,
                    LABELS[a],
                    LABELS[b],
                    number(r["removed"]),
                    number(r["extra_errors"]),
                    pivot,
                    signed(r["net1"], 3),
                    signed(r["net5"], 3),
                )
            )
    out.emit("crossings", bench)
    tick = []
    for key, desc in [
        ("E", "Totals"),
        ("ms5000", "5 seconds"),
        ("ms1000", "1 second"),
        ("ms100", "100 ms"),
        ("ms10", "10 ms"),
        ("ms1", "1 ms"),
        ("P", "Every update"),
    ]:
        q = total(source["tags"])
        same = subset(source, "tags", different=0)
        tick.append(
            row(
                desc,
                number(q[key + "_open"]),
                number(err(q, key)),
                number(q[key + "_conflict"]),
                number(same[key + "_open"]),
                number(err(same, key)),
            )
        )
    out.emit("timing", tick)
    m = subset(source, "tags", different=0)
    out.update(
        SecondGain=number(m["E_open"] - m["ms1000_open"]),
        MilliGain=number(m["E_open"] - m["ms1_open"]),
        OrderGain=number(m["E_open"] - m["P_open"]),
    )
    pilot = []
    for g, title in COHORTS:
        q = total(
            [
                x
                for x in dev["tags"]
                if x["venue"] == "BX"
                and x["date"].startswith("2019")
                and x["group"] == g
            ]
        )
        for k in ("E", "P", "guard_E", "flag_E", "flag_P", "mixed_P"):
            r = measures(q, k)
            pilot.append(
                row(
                    title,
                    LABELS[k],
                    *[number(r[j]) for j in ("open", "errors", "conflicts")],
                    f(r["loss1"], 3),
                    f(r["loss5"], 3),
                )
            )
    out.emit("discovery", pilot)
    regimes_table = []
    titles = {
        "all_failures": "All failures",
        "endpoint_failures": "Endpoint failures",
        "ordinary_failures": "Unflagged failures",
        "ordinary_bypass": "Bypass at display",
        "ordinary_surviving": "Surviving bypass",
    }
    for g, title in COHORTS:
        for r in regimes(dev, g):
            if r["metric"] in titles:
                scale = (
                    100 if "bypass" in r["metric"] or "surviving" in r["metric"] else 1
                )
                regimes_table.append(
                    row(
                        title,
                        titles[r["metric"]],
                        signed(r["pre"] / scale),
                        signed(r["post"] / scale),
                        signed(r["change"] / scale),
                        span([r["min_omit"] / scale, r["max_omit"] / scale]),
                    )
                )
    out.emit("paired", regimes_table)


def detail(out, fresh):
    s = bundle(fresh, "core", "Nasdaq")
    a = total(s["tags"])
    z = total(s["events"])
    o = total(s["symbols"])
    marked = subset(s, "events", different=1)
    dates = sorted({x["date"] for x in s["symbols"]})
    post = [r for r in s["events"] if r["date"] != "20191018" and not r["different"]]
    b = total(post)
    q = subset(s, "tags", different=1)
    un = subset(s, "tags", different=0)
    t = total([i for i in s["tags"] if i["date"][:6] == "202512"])
    out.update(
        LaterPost=number(b["post_pass"]),
        TimeAfter=number(len(dates) - 1),
        December=number(sum(x.startswith("202512") for x in dates)),
        DecemberPct=pct(t["n"], a["n"]),
        DropFraction=pct(a["flag_E_open"] - a["flag_P_open"], a["flag_E_open"]),
        PressureOnly=number(un["new_yes"]),
        LateOnly=number(un["new_no"]),
        FilteredN=number(un["traded"]),
        FlagShare=pct(q["n"], a["traded"]),
        FlagBypassShare=pct(marked["bypasses"], z["bypasses"]),
        DifferentShare=pct(marked["n"], z["n"]),
        CentShare=pct(marked["one_cent"], marked["n"]),
        Quoted=number(o["eligible_joins"]),
        RelativeWeighted=pct(
            total(s["values"])["flag_E_open_bp"] - total(s["values"])["flag_P_open_bp"],
            float(total(s["values"])["flag_E_open_bp"]),
        ),
        EGuardOpen=number(a["guard_E_open"]),
        EGuardError=number(err(a, "guard_E")),
        EGuardCross=f(compare(a, "guard_E", "P")["crossover_pct"]),
    )
    strength = []
    for g, title in COHORTS:
        panel = bundle(fresh, g, "Nasdaq")
        for method, kind in [("minute", "Minute"), ("join", "At join")]:
            for flag, label in [(0, "No"), (1, "Yes")]:
                f0 = subset(
                    panel, "exposures", design=method, different=flag, ending="full"
                )
                strength.append(
                    row(
                        title,
                        kind,
                        label,
                        *[
                            number(k)
                            for k in (
                                f0["n"],
                                f0["traded"],
                                f0["hit"],
                                f0["E_open"],
                                err(f0, "E"),
                                f0["P_open"],
                                err(f0, "P"),
                            )
                        ],
                    )
                )
    out.emit("markers", strength)
    detail = []
    for (sym,), r in sorted(groups(s["tags"], ("symbol",)).items()):
        flagged = subset(s, "tags", symbol=sym, different=1)
        detail.append(
            row(
                sym,
                number(r["n"]),
                number(flagged["n"]),
                number(r["hit"]),
                number(err(r, "P")),
                number(r["P_conflict"]),
                number(r["flag_correct"]),
                number(r["flag_wrong"]),
                f(rate(r["flag_correct"], r["n"])),
            )
        )
    out.emit("stocks", detail)
    values = []
    for group, title in COHORTS:
        curr = bundle(fresh, group, "Nasdaq")
        for phase, label in [(0, "First hour"), (1, "Middle"), (2, "Last hour")]:
            field = [
                x for x in curr["risk"] if x["phase"] == phase and x["depth_group"] > 0
            ]
            u, v = [total(select(field, different=t)) for t in (0, 1)]
            values.append(
                row(
                    title,
                    label,
                    number(u["n"]),
                    pct(u["bypasses"], u["n"]),
                    number(v["n"]),
                    pct(v["bypasses"], v["n"]),
                    number(u["post_pass"]),
                )
            )
    out.emit("intraday", values)


def robustness(out, fresh):
    lines = []
    for group, label in COHORTS:
        p = bundle(fresh, group, "Nasdaq")
        s = total(p["tags"])
        flagged = subset(p, "tags", different=1)
        for c in (1, 5):
            t = missing_flags(s, flagged, c)
            lines.append(
                row(
                    label,
                    str(c) + r"\%",
                    number(t["flagged"]),
                    signed(t["blind"], 3),
                    signed(t["complete"], 3),
                    f(t["crossing_pct"]),
                    number(t["minimum_misses"])
                    if t["minimum_misses"] is not None
                    else "---",
                )
            )
            if group == "core" and c == 1:
                out.update(
                    UniformRate=f(t["crossing_pct"]),
                    Targeted=number(t["minimum_misses"])
                    if t["minimum_misses"] is not None
                    else "---",
                )
    out.emit("recall", lines)


def sampling(out, fresh):
    rec = []
    for cohort, title in COHORTS:
        d = bundle(fresh, cohort, "Nasdaq")
        for label, k in [
            ("First", "first"),
            ("+250 ms", "shift250"),
            ("+500 ms", "shift500"),
            ("+750 ms", "shift750"),
            ("All joins", "all"),
        ]:
            z = subset(d, "sampling", selection=k)
            own = subset(d, "sampling", selection=k, different=0)
            fewer = own["E_open"] - own["P_open"]
            wrong = err(own, "P") - err(own, "E")
            bad = err(z, "P") + z["P_conflict"]
            failures = err(own, "P") + own["P_conflict"]
            if cohort == "core" and k == "all":
                out.update(
                    EveryN=number(z["n"]),
                    EveryGain=f(rate(fewer, z["n"])),
                    EveryBad=number(bad),
                    EveryOrdinaryBad=number(failures),
                )
            rec.append(
                row(
                    title,
                    label,
                    number(z["n"]),
                    number(z["n"] - own["n"]),
                    number(bad),
                    number(failures),
                    f(rate(fewer, z["n"])),
                    f(rate(wrong, z["n"]), 3),
                )
            )
    out.emit("selection_clock", rec)


def numeric_misses(r):
    return r["shared_miss"] + r["neither"] + r["display_only"]


def rank_diagnostics(out, fresh, development):
    # Reference rank is a diagnostic on executions. Identities never enter the
    # anonymous tag rules. Both stock groups contribute to the paired counts.
    main = select(fresh["events"], venue="Nasdaq", contested=1)
    pilot = [r for r in main if r["date"] <= "20251209"]
    later = [r for r in main if r["date"] > "20251209"]
    old = select(development["events"], contested=1)
    psx = select(old, venue="PSX")
    records = []
    for label, part in [
        ("Nasdaq, first six", pilot),
        ("Nasdaq, later", later),
        ("BX, new", select(fresh["events"], venue="BX", contested=1)),
        ("BX, original", select(old, venue="BX")),
        ("PSX, before", [r for r in psx if r["date"] < "20191101"]),
        ("PSX, after", [r for r in psx if r["date"] >= "20191101"]),
    ]:
        if not part:
            continue
        if records:
            records.append(r"\addlinespace[2pt]")
        for z, price in ((0, "At"), (1, "Away")):
            r = total(select(part, different=z))
            records.append(
                row(
                    label,
                    price,
                    *(
                        number(x)
                        for x in (
                            r["n"],
                            r["shared_miss"],
                            r["display_only"],
                            r["reference_only"],
                            r["neither"],
                            r["bypasses"],
                            numeric_misses(r),
                        )
                    ),
                )
            )
    out.emit("rank_heads", records)
    out.update(
        PsxShared=number(
            total([x for x in psx if x["date"] < "20191101" and x["different"] == 0])[
                "shared_miss"
            ]
        )
    )
    r = total(select(main, different=0))
    q = total(select(later, different=0))
    w = total(select(later, different=1))
    b = total(select(main, different=1))
    arrivals = select(fresh["symbols"], venue="Nasdaq", state="ok")
    out.update(
        AllCandidateN=number(r["n"] + b["n"]),
        BlindAge=pct(r["bypasses"] + b["bypasses"], r["n"] + b["n"]),
        BlindRef=pct(numeric_misses(r) + numeric_misses(b), r["n"] + b["n"]),
        RankPass=number(r["bypasses"]),
        RankLaterDays=len({k["date"] for k in later}),
        RankLaterN=number(q["n"]),
        RankLaterDis=number(q["reference_only"] + q["display_only"] + q["neither"]),
        RankLaterWins=number(q["reference_only"]),
        RankLaterErrors=number(numeric_misses(q)),
        RankLaterAway=number(w["n"]),
        RankLaterAwayErrors=number(numeric_misses(w)),
        RefFirstN=number(r["first_exec"]),
        RefFirstPass=number(r["first_pass"]),
        RefFirstRate=pct(r["first_pass"], r["first_exec"]),
        RefFirstAway=pct(b["first_pass"], b["first_exec"]),
        RefInstants=number(sum(x["same_price_bypass_times"] for x in arrivals)),
        RefFirstSecond=number(r["pass_second"]),
        RefHalf=number(r["pass_half"]),
        RefFirstTotal=number(r["opening_second"]),
        RefHalfTotal=number(r["half_minute"]),
        RefLateTotal=number(r["opening"] - r["half_minute"]),
        RefLate=number(r["open_pass"] - r["pass_half"]),
    )


def listings(out, fresh):
    lookup = {
        (x["date"], x["symbol"]): x["category"]
        for x in select(fresh["symbols"], venue="Nasdaq", state="ok")
    }
    traded = [
        dict(r, listing=("NYSE" if lookup[r["date"], r["symbol"]] == "N" else "Nasdaq"))
        for r in select(fresh["events"], venue="Nasdaq", contested=1)
    ]
    report = []

    def present(part, name, group):
        a, b = (total(select(part, different=d)) for d in (0, 1))
        report.append(
            row(
                name,
                group,
                *(
                    number(x)
                    for x in (
                        a["n"],
                        a["bypasses"],
                        a["opening"],
                        a["open_pass"],
                        b["n"],
                        b["bypasses"],
                    )
                ),
            )
        )

    for title, part in [
        ("First six", [r for r in traded if r["date"] <= "20251209"]),
        ("Later", [r for r in traded if r["date"] > "20251209"]),
    ]:
        if not part:
            continue
        for group, category, label in [
            ("core", "Nasdaq", "Five"),
            ("other", "Nasdaq", "Other, Nasdaq"),
            ("other", "NYSE", "Other, NYSE"),
        ]:
            present(select(part, group=group, listing=category), title, label)
    wmt = select(traded, symbol="WMT")
    report.append(r"\midrule")
    present([r for r in wmt if r["date"] < "20251208"], "Earlier", "WMT, NYSE")
    for k in sorted({r["date"] for r in wmt if r["date"] >= "20251208"}):
        part = select(wmt, date=k)
        present(part, date_label(k), "WMT, " + part[0]["listing"])
    out.emit("listings", report)
    half = [x for x in wmt if x["date"] > "20251209" and not x["different"]]
    pre = total(select(wmt, date="20251208", different=0))
    switch = total(select(wmt, date="20251209", different=0))
    next_sessions = total(half)
    other = total(select(traded, listing="NYSE", different=0))
    outside = total(select(traded, group="other", listing="Nasdaq", different=0))
    out.update(
        WmtBefore=number(pre["n"]),
        WmtPrePass=number(pre["bypasses"]),
        WmtAfter=number(switch["n"]),
        WmtPostPass=number(switch["bypasses"]),
        WmtFuture=number(next_sessions["n"]),
        WmtPass=number(next_sessions["bypasses"]),
        WmtDays=len(half),
        WmtPositive=sum(r["bypasses"] > 0 for r in half),
        NyseRisk=number(other["opening"]),
        NyseAtRisk=number(other["open_pass"]),
        NasdaqOtherRisk=number(outside["opening"]),
        NasdaqOtherPass=number(outside["open_pass"]),
    )


def opening_sample(out, fresh):
    lines = []
    for cohort, title in COHORTS:
        p = bundle(fresh, cohort, "Nasdaq")
        for pre, name in [("pre5_", "After cross"), ("post5_", "9:35--9:40")]:
            for flag in (0, 1):
                z = subset(p, "tags", different=flag)
                q = {k.removeprefix(pre): v for k, v in z.items() if k.startswith(pre)}
                lines.append(
                    row(
                        title,
                        name,
                        "Yes" if flag else "No",
                        *(
                            number(q[k])
                            for k in ("n", "traded", "hit", "older", "later_ordinary")
                        ),
                        number(err(q, "P") + q["P_conflict"]),
                        number(err(q, "mixed_P") + q["mixed_P_conflict"]),
                    )
                )
        if cohort == "core":
            a = total(p["tags"])
            b = total(p["symbols"])
            out.update(
                EarlyEligible=number(b["early_eligible"]),
                EarlyTags=number(a["pre5_n"]),
                EarlyFirst=number(a["pre5_hit"]),
                EarlyMixed=number(err(a, "pre5_mixed_P") + a["pre5_mixed_P_conflict"]),
                FollowingMixed=number(
                    err(a, "post5_mixed_P") + a["post5_mixed_P_conflict"]
                ),
                FollowingTags=number(a["post5_n"]),
            )
    out.emit("opening_stress", lines)


def native_sizes(out, fresh):
    lines = []
    for cohort, title in COHORTS:
        x = total(bundle(fresh, cohort, "Nasdaq")["tags"])
        for label, a, b in [
            ("Unrestricted", "unit_NE", "unit_NP"),
            ("Flag", "unit_GE", "unit_GP"),
            ("Mixed", "unit_ME", "unit_MP"),
        ]:
            lines.append(
                row(
                    title,
                    label,
                    *(number(x[m + "_open"]) for m in (a, b)),
                    f(rate(x[a + "_open"] - x[b + "_open"], x["n"])),
                    *(
                        number(v)
                        for m in (a, b)
                        for v in (err(x, m), x[m + "_conflict"])
                    ),
                )
            )
        if cohort == "core":
            out.update(
                NativeE=number(x["unit_GE_open"]),
                NativeP=number(x["unit_GP_open"]),
                NativeIncrement=f(rate(x["unit_GE_open"] - x["unit_GP_open"], x["n"])),
                NativeMixed=number(x["unit_MP_open"]),
                NativeNeutral=number(x["unit_NP_open"]),
                NativeWrong=number(err(x, "unit_MP")),
                NativeConflict=number(x["unit_MP_conflict"]),
            )
    out.emit("volume_checks", lines)


def check_text(fresh, values):
    """Guard statements such as 'all' and 'none' in this edition of the paper.

    This check only governs typesetting. No reference to this function enters
    sample selection, scoring, the replay or the export of empirical results.
    """

    def numeric(name):
        return float(str(values[name]).replace(",", ""))

    zero = """Less LaterNew LaterCleanPass EvenPrice Backsteps UntaggedFail
    SafeWrong SafeReopen SafeBadRate MixedErrors MixedWrong MixedBad TagLate
    TagFirst MaxWrongDay AvgWrong OutsideWrong ExtraWrong MarkerFailures
    LaterPost EveryOrdinaryBad RankLaterErrors EarlyMixed FollowingMixed
    NativeWrong NativeConflict""".split()
    equal = [
        ("PlainEarly", "PlainPass"),
        ("More", "PriceCount"),
        ("LaterOpen", "LaterPass"),
        ("FlagFail", "AllFail"),
        ("RankLaterWins", "RankLaterDis"),
        ("WmtPositive", "WmtDays"),
    ]
    for key in zero:
        if numeric(key) != 0:
            raise ValueError("Revisit the manuscript statement about " + key)
    for a, b in equal:
        if numeric(a) != numeric(b):
            raise ValueError("Revisit the manuscript comparison of " + a + " and " + b)
    if numeric("CoreSessions") != 13 or numeric("RankLaterDays") != 7:
        raise ValueError("Review the sample chronology before typesetting")
    symbols = select(fresh["symbols"], venue="Nasdaq")
    if {x["symbol"] for x in symbols if x["state"] != "ok"} != {"UTX", "WBA"}:
        raise ValueError("Review the stock omissions")
    listed = {(x["date"], x["symbol"]) for x in symbols if x["category"] == "N"}
    exception = [
        (x["date"], x["symbol"], x["bypasses"], x["strictly_older"], x["strict"])
        for x in select(fresh["events"], venue="Nasdaq", contested=1, different=0)
        if (x["date"], x["symbol"]) in listed and x["bypasses"]
    ]
    if exception != [("20251216", "BA", 1, 1, 0)]:
        raise ValueError("Review the NYSE-listed exception in the appendix")


def generate(fresh, development, directory):
    o = Output(directory)
    panels(o, fresh, development)
    tags(o, fresh)
    controls(o, fresh, development)
    detail(o, fresh)
    robustness(o, fresh)
    sampling(o, fresh)
    rank_diagnostics(o, fresh, development)
    listings(o, fresh)
    opening_sample(o, fresh)
    native_sizes(o, fresh)
    check_text(fresh, o.macros)
    o.save()
    return o.macros


if __name__ == "__main__":
    generate(
        check(PANEL / "fresh", "fresh"),
        check(PANEL / "development", "development"),
        ROOT / "paper/generated",
    )
