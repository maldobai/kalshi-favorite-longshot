"""Create the equity paper's tables from audited aggregate data.

No claim about the sign, magnitude or ordering of empirical results gates a
build. The verification step checks accounting and the archived data vintage.
"""

from datetime import datetime

from study.withdrawal_check import group, pick, total, load, ROOT_DATA
from study.withdrawal_data import ROOT, read
from study.withdrawal_horizons import validate as limits
from study.withdrawal_summary import blocks, grid, percent, verify, width, fraction

POINTS = [
    ("hidden", "No link"),
    ("status", "Status"),
    ("five_s", "5 s"),
    ("one_s", "1 s"),
    ("ms100", "100 ms"),
    ("ms10", "10 ms"),
    ("ms1", "1 ms"),
    ("exact", "Exact event"),
    ("balance", "Linked size"),
]
NAMES = {
    "initial": "Development",
    "seven": "Seven dates",
    "crossfile": "May 2019",
    "matched": "Eight dates",
    "month_day": "Two May files",
    "march": "March BX",
    "july_nyse": "NYSE",
    "july_national": "National",
    "bx_before": "BX before",
    "bx_after": "BX after",
    "psx_before": "PSX before",
    "psx_after": "PSX after",
}
GROUPS = {"core": "Five", "other": "Other", "draw": "Draw", "common": "Both"}
PANELS = ("initial", "seven", "crossfile", "month_day")
VENUES = ("july_nyse", "july_national")
PREVIOUS = ("march", "bx_before", "bx_after", "psx_before", "psx_after")


def fmt(x, digits=2):
    if x is None:
        return r"\textemdash"
    if abs(x) < 0.5 * 10**-digits:
        x = 0
    s = f"{x:,.{digits}f}"
    return ("$-" + s[1:] + "$") if x < 0 else s


def n(x):
    return fmt(x, 0)


def pair(a, b, p=4):
    return "[" + fmt(a, p) + r",\," + fmt(b, p) + "]"


def row(*items):
    return " & ".join(map(str, items)) + r" \\"


def date_name(day):
    if day.startswith("MAY"):
        return "May " + day[-2:]
    return datetime.strptime(day, "%Y%m%d").strftime("%d %b %Y")


def separate(rows):
    if rows and rows[-1] != r"\midrule":
        rows.append(r"\midrule")


def one(rows, **terms):
    out = pick(rows, **terms)
    if len(out) != 1:
        raise ValueError(("expected a single row", terms, len(out)))
    return out[0]


def decided(x, v="display"):
    return x[v + "_plus"] + x[v + "_minus"]


class Results:
    def __init__(self, data, estimates, windows, dates, quotes=()):
        self.quotes = quotes
        self.raw = data
        self.blocks = blocks(data)
        self.stats = estimates
        self.windows = windows
        self.dates = {r["label"]: r for r in dates}
        self.macros = {}
        self.rows = {}
        self.front = {
            (x["panel"], x["group"], x["sample"], x["service"], x["info"]): x
            for x in estimates["frontier"]
        }
        self.fx = {(x["panel"], x["group"]): x for x in estimates["effects"]}
        self.code = {(x["panel"], x["group"]): x for x in estimates["disclosure"]}

    def day_name(self, label):
        observed = self.dates.get(label)
        if observed and int(observed["matched"]) == int(observed["controls"]) >= 2:
            return date_name(observed["proposed_date"])
        return date_name(label)

    def measure(self, i, p="initial", g="core", s="free", k="primary"):
        return self.front[p, g, k, s, i]

    def counts(self, p="initial", g="core", k="primary"):
        return grid(pick(self.blocks[p]["cells"], group=g, sample=k))

    def track(self, **values):
        for key, v in values.items():
            if not key.isalpha() or key in self.macros:
                raise ValueError(key)
            self.macros[key] = v

    def coverage(self):
        rows = []
        for p in (*PANELS, *VENUES, *PREVIOUS):
            if p not in self.blocks:
                continue
            st = self.blocks[p]["stocks"]
            ok = pick(st, state="ok")
            a = total(ok)
            if p in ("july_nyse", "march"):
                separate(rows)
            rows.append(
                row(
                    NAMES[p],
                    n(len({v["date"] for v in st})),
                    n(len(st)),
                    n(len(pick(st, state="absent"))),
                    n(len(pick(st, state="inactive"))),
                    n(
                        len(st)
                        - len(pick(st, state="absent"))
                        - len(pick(st, state="inactive"))
                        - len(ok)
                    ),
                    n(sum(v["tags"] > 0 for v in ok)),
                    n(a["tags"]),
                    fmt(percent(a["marked"], a["tags"]), 1),
                )
            )
        self.rows["coverage"] = rows
        coverage = self.raw["stocks"]
        good = pick(coverage, state="ok")
        counted = total(good)
        self.track(
            Files=n(len(self.raw["files"])),
            SessionCount=n(len({(z["venue"], z["date"]) for z in coverage})),
            AllN=n(counted["tags"]),
            Eligible=n(counted["eligible"]),
            AllSlots=n(len(coverage)),
            NoJoins=n(sum(not t["tags"] for t in good)),
            Inactive=n(len(pick(coverage, state="inactive"))),
            Absent=n(len(pick(coverage, state="absent"))),
            Bad=n(
                len(coverage)
                - len(good)
                - len(pick(coverage, state="absent"))
                - len(pick(coverage, state="inactive"))
            ),
            TradingSlots=n(sum(t["tags"] > 0 for t in good)),
            Backsteps=n(counted["backsteps"]),
            Interrupts=n(counted["interruptions"]),
            LiveEnds=n(total(pick(good, family="july"))["live_end"]),
            SymCount=n(len({a["symbol"] for a in coverage})),
        )
        rows = []
        for key, r in self.dates.items():
            rows.append(
                row(
                    r["file"].replace("_", r"\_"),
                    date_name(r["proposed_date"]),
                    r["opens"],
                    r["closes"],
                    r["matched"] + "/" + r["controls"],
                )
            )
        self.rows["calendar"] = rows

    def first(self):
        base = self.fx["initial", "core"]
        get = self.measure
        q = self.counts()
        a = q["free", "hidden"]
        d = self.code["initial", "core"]
        end = pick(self.blocks["initial"]["endings"], group="core")
        t = total(end)
        day = pick(self.stats["sessions"], panel="initial", group="core")
        u = get("one_s")
        linked = get("balance")
        dec = [x for x in day if x["date"].startswith("202512")]
        shares = a["shares"]
        self.track(
            N=n(a["n"]),
            S=n(shares),
            Fills=n(a["filled"]),
            Hits=n(a["hits"]),
            HitRate=fmt(percent(a["hits"], a["n"])),
            FillRate=fmt(percent(a["filled"], shares)),
            Withdrawals=n(d["withdrawals"]),
            WithdrawRate=fmt(percent(d["withdrawals"], a["n"])),
            No=fmt(base["hidden"]),
            Status=fmt(base["status"]),
            Second=fmt(base["one_s"]),
            Simple=fmt(get("first_trade")["width"]),
            SimpleOpen=n(get("first_trade")["open"]),
            MinimaxOpen=n(get("split")["open"]),
            TradesOpen=n(get("first_trade")["open"] - get("exact")["open"]),
            SimpleRange=pair(
                get("first_trade")["lower_bp"], get("first_trade")["upper_bp"]
            ),
            EarlyClock=fmt(get("second_cut")["width"]),
            TieBit=fmt(get("stamp_cut")["width"]),
            Exact=fmt(base["exact"]),
            Linked=fmt(base["balance"]),
            Recovery=fmt(base["one_s_recovery"], 1),
            StatusShare=fmt(base["status_recovery"], 1),
            TimeShare=fmt(d["second_recovery"], 1),
            MeanDate=fmt(base["equal_day_recovery"], 1),
            MinDay=fmt(min(v["one_s_recovery"] for v in day), 1),
            MaxDay=fmt(max(v["one_s_recovery"] for v in day), 1),
            TotalDrop=fmt(base["link_effect"]),
            SecondDrop=fmt(base["hidden"] - base["one_s"]),
            Priority=fmt(base["priority_effect"]),
            StatusDrop=fmt(base["hidden"] - base["status"]),
            TotalStatusDrop=fmt(
                width(q["free", "total"]) - width(q["free", "status_total"])
            ),
            Interaction=fmt(base["interaction"]),
            Conditional=fmt(base["status"] - base["one_s"]),
            Marked=n(u["marked"]),
            MarkRate=fmt(u["marked_pct"]),
            Days=n(u["display_days"]),
            HiddenRange=pair(get("hidden")["lower_bp"], get("hidden")["upper_bp"]),
            SecondRange=pair(u["lower_bp"], u["upper_bp"]),
            Actual=fmt(u["actual_bp"], 4),
            Paid=fmt(u["execution_bp"], 4),
            CreditActual=fmt(
                5000 * (a["actual"] + 60 * a["marked_filled"]) / a["notional"], 4
            ),
            ActualPlus=n(u["display_truth_plus"]),
            ActualMinus=n(u["display_truth_minus"]),
            ZeroDays=n(u["display_truth_zero"]),
            SecondSigns=n(decided(u)),
            BalanceSigns=n(decided(linked)),
            DecOrders=fmt(percent(sum(x["n"] for x in dec), a["n"]), 1),
            DecDates=n(len(dec)),
            EqualHidden=fmt(base["equal_order_hidden"]),
            EqualSec=fmt(base["equal_order_one_s"]),
            SeqCropHits=n(t["free_crop_yes"]),
            OldFlag=n(t["flag"]),
            NewFlag=n(t["full_flag"]),
            OnlySelf=n(t["only_self"]),
            KnownGains=n(t["gain_known_quantity"]),
            HiddenOpen=n(a["open"]),
            HitAmbiguous=fmt(get("hidden")["unresolved_hits"], 1),
            SecondOpen=n(u["open"]),
            SecondOpenPct=fmt(u["unresolved"], 2),
            CashNo=n(decided(get("hidden"))),
            NoBookPrice=fmt(get("hidden")["marked_pct"]),
            OneBitRate=fmt(d["split_exact_if_changed"], 1),
            SingleBitWidth=fmt(d["split"]),
            OneBitCopy=fmt(d["split_exact_pct"], 1),
            NoBitRate=fmt(d["zero_pct"], 1),
            ExactIfChanged=n(d["split_exact"] - d["zero_bits"]),
            Changed=n(d["withdrawals"] - d["zero_bits"]),
            AtMostOne=fmt(d["at_most_one_pct"], 1),
            TimingUpper=fmt(percent(t["late_gap"], t["late_gap"] + t["early_gap"]), 1),
            SecondUpper=fmt(
                percent(t["second_late"], t["second_late"] + t["second_early"]), 1
            ),
            TimingLate=fmt(d["after"], 3),
            TimingEarly=fmt(d["before"], 3),
            SplitShare=fmt(d["split_recovery"], 1),
            ReportCount=n(t["candidate_records"]),
            PairsCount=n(t["profiles"]),
            EarlyBins=n(t["bits_two"]),
            LargeBins=n(t["bits_more"]),
        )
        for name, p in [("Seven", "seven"), ("Eight", "matched"), ("May", "month_day")]:
            if (p, "core") not in self.fx:
                continue
            v = self.fx[p, "core"]
            self.track(
                **{
                    name + "N": n(v["n"]),
                    name + "R": fmt(v["one_s_recovery"], 1),
                    name + "Split": fmt(self.measure("split", p)["width"], 3),
                    name + "Trade": fmt(self.measure("first_trade", p)["width"], 3),
                    name + "Mark": pair(
                        self.measure("one_s", p)["lower_bp"],
                        self.measure("one_s", p)["upper_bp"],
                    ),
                    name + "Hidden": fmt(v["hidden"]),
                    name + "Second": fmt(v["one_s"]),
                    name + "Above": n(v["above_half"]),
                    name + "Larger": n(v["link_larger"]),
                }
            )
        if ("month_day", "core") in self.fx:
            dates = [
                x
                for x in self.stats["sessions"]
                if x["group"] == "core" and x["panel"] in ("seven", "month_day")
            ]
            self.track(
                ExtensionMin=fmt(min(x["one_s_recovery"] for x in dates), 1),
                ExtensionMax=fmt(max(x["one_s_recovery"] for x in dates), 1),
            )
        rows = []
        for i, name in [
            ("total", "Totals"),
            ("status_total", "Totals with status"),
            *POINTS,
        ]:
            if i in ("hidden", "five_s", "exact"):
                separate(rows)
            r = get(i)
            rows.append(
                row(
                    name,
                    fmt(r["lo_pct"]),
                    fmt(r["hi_pct"]),
                    fmt(r["width"]),
                    fmt(r["point_pct"], 1),
                    n(r["open"]),
                    fmt(r["unresolved_hits"], 2),
                )
            )
        self.rows["first"] = rows
        rows = []
        for k, label in [
            ("retired", "Full retirement"),
            ("reduced", "Reduction"),
            ("depletion", "Depletion"),
            ("exit", "Ten-level exit"),
            ("interrupt", "Interruption"),
            ("close", "Window end"),
            ("full", "Full minute"),
        ]:
            v = total(pick(end, ending=k))
            rows.append(
                row(
                    label,
                    n(v["n"]),
                    n(v["hits"]),
                    *[
                        fmt(percent(v[field], shares), 3)
                        for field in (
                            "blind_width",
                            "status_width",
                            "one_s_width",
                            "exact_width",
                            "balance_width",
                        )
                    ],
                )
            )
        self.rows["sources"] = rows

    def extension(self):
        rows = []
        for p in PANELS:
            if p not in self.blocks:
                continue
            separate(rows)
            for g in ("core", "other", "draw"):
                if (p, g) not in self.fx:
                    continue
                v = self.fx[p, g]
                rows.append(
                    row(
                        NAMES[p] if g == "core" else "",
                        GROUPS[g],
                        n(v["n"]),
                        *[fmt(v[k]) for k in ("hidden", "status", "one_s", "balance")],
                        fmt(v["one_s_recovery"], 1),
                        fmt(v["priority_effect"], 2),
                    )
                )
        self.rows["extensions"] = rows
        rows = []
        for p in (
            "initial",
            "seven",
            "crossfile",
            "month_day",
            "july_nyse",
            "july_national",
        ):
            for g in ("core", "draw"):
                if (p, g) not in self.fx:
                    continue
                d = self.code[p, g]
                x = self.fx[p, g]
                rows.append(
                    row(
                        NAMES[p],
                        GROUPS[g],
                        fmt(d["zero_pct"], 1),
                        fmt(d["at_most_one_pct"], 1),
                        fmt(d["split_exact_if_changed"], 1),
                        fmt(d["status"]),
                        fmt(d["split"]),
                        fmt(x["one_s"]),
                        fmt(d["exact"]),
                    )
                )
            separate(rows)
        self.rows["disclosures"] = rows[:-1] if rows[-1] == r"\midrule" else rows
        rows = []
        for p in ("initial", "seven", "crossfile", "month_day"):
            if p not in self.blocks:
                continue
            d = self.code[p, "core"]
            rows.append(
                row(
                    NAMES[p],
                    *[
                        fmt(d[k], 3)
                        for k in ("before", "after", "before_sec", "after_sec")
                    ],
                    fmt(d["second_recovery"], 1),
                    fmt(d["split_recovery"], 1),
                )
            )
        self.rows["timing"] = rows
        rows = []
        for p in PANELS:
            if p not in self.blocks:
                continue
            for g in ("core", "draw"):
                if (p, g) not in self.fx:
                    continue
                measures = [
                    self.measure(i, p, g)
                    for i in (
                        "split",
                        "stamp_cut",
                        "second_cut",
                        "first_trade",
                        "one_s",
                        "adjacent",
                    )
                ]
                rows.append(
                    row(NAMES[p], GROUPS[g], *[fmt(m["width"], 3) for m in measures])
                )
        self.rows["clocks"] = rows
        rows = []
        for p in ("initial", "seven", "crossfile", "month_day"):
            if p not in self.blocks:
                continue
            w = self.code[p, "core"]
            for name, k, loss in [
                ("Status", "status", "status_error"),
                ("30 seconds", "half", "half_error"),
                ("Middle record", "median", "median_error"),
                ("Endpoint split", "split", "split_error"),
                ("Elapsed second", "second", None),
                ("Exact event", "exact", None),
            ]:
                i = "one_s" if k == "second" else k
                u = self.measure(i, p)
                rows.append(
                    row(
                        NAMES[p] if k == "status" else "",
                        name,
                        fmt(w[loss], 3)
                        if loss
                        else (fmt(0, 3) if k == "exact" else r"\textemdash"),
                        fmt(w[k], 3),
                        n(u["open"]),
                        pair(u["lower_bp"], u["upper_bp"]),
                        n(decided(u)),
                    )
                )
            if p != "month_day":
                separate(rows)
        self.rows["binary"] = rows
        rows = []
        for p in ("initial", "seven", "crossfile", "month_day"):
            sub = pick(self.stats["disclosure_sessions"], panel=p, group="core")
            if not sub:
                continue
            separate(rows)
            for x in sub:
                rows.append(
                    row(
                        self.day_name(x["date"]),
                        n(x["withdrawals"]),
                        n(x["nontrivial"]),
                        n(x["recovered"]),
                        fmt(x["split_exact_if_changed"], 1),
                        fmt(x["split"], 3),
                        fmt(x["second"], 3),
                    )
                )
        self.rows["bydate"] = rows

    def value(self):
        rows = []
        for mode, labels in [
            (
                "free",
                [
                    ("hidden", "No link"),
                    ("status", "Status"),
                    ("one_s", "1 s"),
                    ("wall_s", "Clock second"),
                    ("ms100", "100 ms"),
                    ("exact", "Exact event"),
                    ("balance", "Linked size"),
                    ("split", "Endpoint split"),
                    ("first_trade", "Trade first"),
                ],
            ),
            (
                "whole",
                [
                    ("hidden", "No link"),
                    ("status", "Status"),
                    ("one_s", "1 s"),
                    ("exact", "Exact event"),
                ],
            ),
        ]:
            separate(rows)
            for j, (i, name) in enumerate(labels):
                r = self.measure(i, s=mode)
                rows.append(
                    row(
                        ("Divisible" if mode == "free" else "Whole") if not j else "",
                        name,
                        pair(r["lower_bp"], r["upper_bp"]),
                        n(r["display_plus"]),
                        n(r["display_minus"]),
                        n(r["display_undecided"]),
                        n(r["display_wrong"]),
                        n(decided(r, "credit")),
                    )
                )
        self.rows["value"] = rows
        rows = []
        for p in (*PANELS, *VENUES):
            if (p, "core") not in self.fx:
                continue
            separate(rows)
            for j, label in enumerate(("core", "draw")):
                if (p, label) not in self.fx:
                    continue
                g = "common" if p in VENUES else label
                if (p, g) not in self.fx or (p in VENUES and j):
                    continue
                a = self.measure("one_s", p, g)
                b = self.measure("one_s", p, g, "whole")
                c = self.measure("split", p, g)
                rows.append(
                    row(
                        NAMES[p],
                        GROUPS[g],
                        n(a["display_days"]),
                        fmt(a["actual_bp"], 4),
                        pair(a["lower_bp"], a["upper_bp"]),
                        n(decided(a)),
                        n(decided(c)),
                        n(decided(b)),
                    )
                )
        self.rows["decisions"] = rows
        rows = []
        for k, m, i, title in [
            ("primary", "free", "one_s", "One second"),
            ("primary", "free", "ms100", "100 ms"),
            ("primary", "free", "split", "Endpoint split"),
            ("primary", "free", "exact", "Exact event"),
            ("primary", "free", "balance", "Linked size"),
            ("primary", "mixed", "one_s", "Front service, 1 s"),
            ("primary", "whole", "one_s", "Whole records, 1 s"),
            ("spaced", "free", "one_s", "Disjoint, 1 s"),
        ]:
            r = self.measure(i, s=m, k=k)
            rows.append(
                row(
                    title,
                    pair(r["price_lo"], r["price_hi"]),
                    n(decided(r, "price")),
                    pair(r["credit_lo"], r["credit_hi"]),
                    n(r["credit_plus"]),
                    n(r["credit_minus"]),
                )
            )
        self.rows["sensitive"] = rows
        r = self.measure("one_s", s="whole")
        z = self.measure("split")
        g = self.measure("one_s", k="spaced")
        b = one(self.stats["lookup"], panel="initial", group="core", pct=10)
        self.track(
            WholeRange=pair(r["lower_bp"], r["upper_bp"]),
            WholeStatus=pair(
                self.measure("status", s="whole")["lower_bp"],
                self.measure("status", s="whole")["upper_bp"],
            ),
            SplitRange=pair(z["lower_bp"], z["upper_bp"]),
            SplitSigns=n(decided(z)),
            WholeSigns=n(decided(r)),
            Distinct=n(g["n"]),
            DistWidth=fmt(g["width"]),
            DistTruth=fmt(g["actual_bp"], 4),
            DistRange=pair(g["lower_bp"], g["upper_bp"]),
            DistSigns=n(decided(g)),
            RequestPool=n(b["positive_width"]),
            Budget=n(b["requests"]),
            BudgetPct=fmt(b["actual_pct"], 1),
            BudgetSaved=fmt(b["by_width"], 1),
            BySize=fmt(b["by_notional"], 1),
            ByChance=fmt(b["uniform"], 1),
            Ideal=fmt(b["ideal"], 1),
            WidthSign=n(b["width_sign"]),
            SizeSign=n(b["notional_sign"]),
        )
        rows = []
        for p in (*PANELS, *VENUES):
            for g in ("core", "draw"):
                if (p, g) not in self.fx:
                    continue
                b = one(self.stats["lookup"], panel=p, group=g, pct=10)
                rows.append(
                    row(
                        NAMES[p],
                        GROUPS[g],
                        n(b["requests"]),
                        fmt(b["actual_pct"], 1),
                        *[
                            fmt(b[k], 1)
                            for k in ("uniform", "by_notional", "by_width", "ideal")
                        ],
                        n(b["notional_sign"]),
                        n(b["width_sign"]),
                    )
                )
        self.rows["requests"] = rows

    def bridges(self):
        initial = self.blocks["initial"]
        old = total(pick(initial["stocks"], group="core", state="ok"))
        self.track(
            OldSame=n(old["old_same"]),
            OldNonrise=n(old["old_nonrise"]),
            OldTempor=n(old["old_temporary"]),
            FormerN=n(old["legacy_tags"]),
        )
        rows = []
        for sample, name in [
            ("legacy", "Two legs"),
            ("primary", "Prior best"),
            ("adds", "Adds only"),
            ("spaced", "Disjoint"),
        ]:
            separate(rows)
            for index, (contrast, title) in enumerate(
                [
                    ("unlinked_flag", "Hidden"),
                    ("cropped_flag", "Cropped"),
                    ("receipt_flag", "Full size"),
                ]
            ):
                x = total(
                    pick(
                        initial["transitions"],
                        group="core",
                        sample=sample,
                        contrast=contrast,
                    )
                )
                rows.append(
                    row(
                        name if index == 0 else "",
                        n(x["n"]) if index == 0 else "",
                        title,
                        n(x["start_open"]),
                        n(x["end_open"]),
                        n(x["new_yes"]),
                        n(x["new_no"]),
                        n(x["also_free"]),
                        n(x["new_wrong"]),
                    )
                )
        self.rows["bridge"] = rows
        rows = []
        for p in ("initial", "seven", "crossfile", "month_day"):
            if p not in self.blocks:
                continue
            for i, t in enumerate(("hidden", "status", "one_s", "exact")):
                x = self.measure(t, p)
                w = self.measure(t, p, s="whole")
                relaxed = self.measure("sized_" + t, p)
                m = self.measure(t, p, s="mixed")
                rows.append(
                    row(
                        NAMES[p] if i == 0 else "",
                        dict(POINTS)[t],
                        fmt(x["width"], 3),
                        fmt(m["width"], 3),
                        fmt(relaxed["width"], 3),
                        fmt(w["width"], 3),
                        n(w["open"]),
                        n(w["outside"] + w["invalid"]),
                    )
                )
            if p != "month_day":
                separate(rows)
        self.rows["atomic"] = rows
        rows = []
        for p in ("initial", "seven", "month_day", *PREVIOUS, *VENUES):
            if p not in self.blocks:
                continue
            g = "common" if p in VENUES else "core"
            if (p, g) not in self.fx:
                continue
            m = self.measure("one_s", p, g, "mixed")
            w = self.measure("one_s", p, g)
            x = one(
                self.stats["transitions"],
                panel=p,
                group=g,
                sample="primary",
                contrast="impose_priority",
            )
            rows.append(
                row(
                    NAMES[p],
                    n(m["n"]),
                    fmt(w["width"], 2),
                    fmt(m["width"], 2),
                    n(m["invalid"]),
                    n(m["outside"]),
                    n(m["error"]),
                    n(m["display_missed"]),
                    n(m["display_wrong"]),
                    fmt(x["delta1"]),
                    fmt(x["delta5"]),
                )
            )
        self.rows["venues"] = rows
        rows = []
        for p in VENUES:
            if p not in self.blocks:
                continue
            for (day,), raw in group(self.blocks[p]["cells"], ("date",)).items():
                for j, g in enumerate(["core", "other", "draw", "common"]):
                    d = pick(raw, group=g, sample="primary")
                    if not d:
                        continue
                    a = grid(d)
                    m = a["mixed", "one_s"]
                    rows.append(
                        row(
                            NAMES[p] + " " + day[-1] if not j else "",
                            GROUPS[g],
                            n(m["n"]),
                            *[
                                fmt(width(a["free", k]), 3)
                                for k in (
                                    "hidden",
                                    "status",
                                    "one_s",
                                    "exact",
                                    "balance",
                                )
                            ],
                            n(m["invalid"]),
                            n(m["wrong_qty"]),
                        )
                    )
                separate(rows)
        self.rows["july"] = rows[:-1]
        rows = []
        for family, label in [
            ("initial", "Development"),
            ("seven", "Seven dates"),
            ("crossfile", "May 2019"),
            ("month_day", "Two May files"),
            ("july_nyse", "NYSE"),
            ("july_national", "National"),
        ]:
            if family not in self.blocks:
                continue
            g = "common" if family in VENUES else "core"
            if (family, g) not in self.fx:
                continue
            x = one(
                self.stats["transitions"],
                panel=family,
                group=g,
                sample="primary",
                contrast="add_second",
            )
            y = one(
                self.stats["transitions"],
                panel=family,
                group=g,
                sample="primary",
                contrast="impose_priority",
            )
            rows.append(
                row(
                    label,
                    n(y["before_open"]),
                    n(x["new_yes"]),
                    n(x["new_no"]),
                    n(y["new_yes"]),
                    n(y["new_no"]),
                    n(y["new_wrong"]),
                    n(y["reopen"]),
                )
            )
        self.rows["binaryfills"] = rows

    def priority(self):
        rows = []
        r = self.blocks["initial"]["direct"]
        for i, title in [(0, "Opening"), (1, "Interior"), (2, "Closing")]:
            for j, key in [(0, "At display"), (1, "Other price")]:
                a = total(pick(r, period=i, contested=1, different=j, group="core"))
                rows.append(
                    row(
                        title if not j else "",
                        key,
                        n(a["n"]),
                        n(a["age"]),
                        fmt(percent(a["age"], a["n"])),
                        n(a["first"]),
                        n(a["first_pass"]),
                        fmt(percent(a["first_pass"], a["first"])),
                        n(a["strict"]),
                    )
                )
        self.rows["direct"] = rows
        rows = []
        for label, raw in [
            ("First six", [x for x in r if x["date"] < "20251210"]),
            ("Last seven", [x for x in r if x["date"] >= "20251210"]),
            *[
                (NAMES[p], self.blocks[p]["direct"])
                for p in ("seven", "crossfile", "month_day", "march")
                if p in self.blocks
            ],
        ]:
            x = total(pick(raw, period=1))
            rows.append(
                row(
                    label,
                    *[
                        n(x[k])
                        for k in (
                            "frozen",
                            "frozen_age",
                            "frozen_rank",
                            "prior",
                            "prior_last",
                            "prior_price",
                            "prior_skip",
                            "price_skip_diff",
                        )
                    ],
                )
            )
        self.rows["recipients"] = rows
        rows = []
        for f in (
            "psx_before",
            "psx_after",
            "bx_before",
            "bx_after",
            "july_nyse",
            "july_national",
        ):
            if f not in self.blocks:
                continue
            for (d,), z in sorted(group(self.blocks[f]["direct"], ("date",)).items()):
                if f not in VENUES and f.endswith("_before"):
                    continue
                v = total(pick(z, period=1, contested=1, different=0))
                rows.append(
                    row(
                        NAMES[f].replace(" after", ""),
                        date_name(d),
                        n(v["n"]),
                        n(v["age"]),
                        fmt(percent(v["age"], v["n"])),
                        n(v["first"]),
                        n(v["first_pass"]),
                        n(v["strict"]),
                    )
                )
        self.rows["venue-days"] = rows

    def robustness(self):
        rows = []
        for (time,), r in sorted(group(self.windows, ("seconds",)).items()):
            d = grid(r)
            z = d["free", "hidden"]
            a, b, c, e, f = [
                width(d["free", k])
                for k in ("hidden", "status", "one_s", "exact", "balance")
            ]
            rows.append(
                row(
                    time,
                    n(z["hits"]),
                    *[fmt(x, 3) for x in (a, b, c, e, f)],
                    fmt(fraction(a, c, f), 1),
                )
            )
        self.rows["windows"] = rows
        rows = []
        for p in ("initial", "matched", "month_day"):
            if p not in self.blocks:
                continue
            for u, label in [
                ("date", "Day"),
                ("week", "Week"),
                ("month", "Month"),
                ("symbol", "Stock"),
            ]:
                z = pick(self.stats["influence"], panel=p, unit=u)
                if not z:
                    continue
                rows.append(
                    row(
                        NAMES[p],
                        label,
                        n(len(z)),
                        *[
                            pair(min(x[k] for x in z), max(x[k] for x in z), 2)
                            for k in (
                                "hidden",
                                "one_s",
                                "one_s_recovery",
                                "priority_effect",
                            )
                        ],
                    )
                )
        self.rows["influence"] = rows
        rows = []
        for (symbol,), r in sorted(
            group(
                pick(self.raw["stock_totals"], family="initial", group="core"),
                ("symbol",),
            ).items()
        ):
            d = grid(r)
            u = d["free", "hidden"]
            a, b, c, e, f = [
                width(d["free", k])
                for k in ("hidden", "status", "one_s", "exact", "balance")
            ]
            rows.append(
                row(
                    symbol,
                    n(u["n"]),
                    fmt(percent(u["shares"], self.fx["initial", "core"]["shares"]), 1),
                    *[fmt(x, 2) for x in (a, b, c, e, f)],
                    fmt(fraction(a, c, f), 1),
                )
            )
        self.rows["stocks"] = rows

    def midpoints(self):
        rows = []
        for p in ("initial", "seven", "crossfile", "month_day", *VENUES):
            g = "core" if p not in VENUES else "common"
            if (p, g) not in self.fx:
                continue
            for j, q in enumerate(("all", "cumulative")):
                info = {
                    r["info"]: r
                    for r in pick(self.stats["benchmarks"], panel=p, group=g, quote=q)
                }
                m = info["one_s"]
                t = info["first_trade"]
                rows.append(
                    row(
                        NAMES[p] if not j else "",
                        "Any" if not j else "Lot",
                        n(m["marked"]) if not j else "",
                        fmt(m["same_pct"], 1) if not j else "",
                        fmt(m["actual"], 4),
                        pair(m["lower"], m["upper"]),
                        n(m["signed"]),
                        n(t["signed"]),
                    )
                )
                if p == "initial" and j:
                    self.track(
                        RoundN=n(m["marked"]),
                        RoundSame=fmt(m["same_pct"], 1),
                        RoundMark=fmt(m["actual"], 4),
                        RoundRange=pair(m["lower"], m["upper"]),
                        RoundBit=pair(t["lower"], t["upper"]),
                        RoundSplit=pair(info["split"]["lower"], info["split"]["upper"]),
                    )
        self.rows["benchmarks"] = rows
        rows = []
        for (v, d), sub in sorted(group(self.quotes, ("venue", "date")).items()):
            for j, k in enumerate(("all", "single", "cumulative")):
                x = one(sub, rule=k)
                rows.append(
                    row(
                        (v + " " + d[-1]) if j == 0 else "",
                        ["Any size", "Single level", "Cumulative"][j],
                        n(int(x["positive"])),
                        n(int(x["matched"])),
                        n(int(x["book_only"])),
                        n(int(x["quote_only"])),
                        n(int(x["different"])),
                        fmt(percent(int(x["matched"]), int(x["positive"])), 3),
                    )
                )
        self.rows["quotecheck"] = rows

    def write(self, destination):
        self.coverage()
        self.first()
        self.extension()
        self.value()
        self.bridges()
        self.priority()
        self.robustness()
        self.midpoints()
        destination.mkdir(parents=True, exist_ok=True)

        def save(name, items):
            (destination / ("w-" + name + ".tex")).write_text(
                "\n".join(items) + "\n", encoding="utf-8"
            )

        save(
            "values",
            [
                r"\newcommand{\res" + k + "}{" + str(x) + "}"
                for k, x in sorted(self.macros.items())
            ],
        )
        for k, x in self.rows.items():
            save(k, x)


def study(raw=ROOT_DATA):
    estimates = verify(raw)
    d = load(raw)
    folder = raw.parent / "validation"
    return Results(
        d,
        estimates,
        limits(folder / "limits.csv", d),
        read(folder / "calendar.csv"),
        read(folder / "quote_check.csv"),
    )


if __name__ == "__main__":
    study().write(ROOT / "paper/generated")
