"""Render the paper's numerical tables from aggregate CSVs only."""

import csv
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DEST = BASE / "paper/generated"
FAMS = [
    ("Sports", "Sports", "pre30"),
    ("Crypto", "Crypto", "minute5"),
    ("Weather", "Temperature", "local10"),
    ("Equity", "Equity indices", "ny13"),
]


def read(file):
    with (BASE / "tables" / (file + ".csv")).open() as f:
        return list(csv.DictReader(f))


def find(rows, **keys):
    matches = [r for r in rows if all(r[k] == v for k, v in keys.items())]
    if len(matches) != 1:
        raise ValueError(keys)
    return matches[0]


def signed3(s):
    return "$" + f"{float(s):+.3f}" + "$"


def pm(s):
    return "$" + f"{float(s):+.2f}" + "$"


def num(s):
    return f"{int(s):,}"


def dec(s):
    return f"{float(s):.2f}"


def row(*items):
    return " & ".join(items) + r" \\"


def save(name, rows):
    (DEST / (name + ".tex")).write_text("\n".join(rows) + "\n")


def generate():
    DEST.mkdir(exist_ok=True, parents=True)
    cov = read("coverage")
    pl = read("families")
    fr = read("frictions")
    rates = read("robustness")
    sample = []
    main = []
    cost = []
    caps = []
    stress = []
    for group, name, clock in FAMS:
        c = find(cov, family=group)
        sample.append(
            row(
                name,
                *[
                    num(c[k])
                    for k in [
                        "eligible",
                        "missing",
                        "invalid",
                        "tie",
                        "no_entry",
                        "paired",
                    ]
                ],
                dec(100 * int(c["paired"]) / int(c["eligible"])),
            )
        )
        a, b, x, y = [
            find(pl, family=group, time=clock, side=side, sample=part)
            for part in ["all", "holdout"]
            for side in ["favorite", "underdog"]
        ]
        main.append(
            row(
                name,
                num(a["trades"]),
                pm(a["roi_pct"]),
                pm(b["roi_pct"]),
                num(x["trades"]),
                pm(x["roi_pct"]),
                pm(y["roi_pct"]),
            )
        )
        for label in ("favorite", "underdog"):
            v = find(fr, group=group, side=label)
            n = name if label == "favorite" else ""
            side = "F" if label == "favorite" else "U"
            cost.append(
                row(
                    n,
                    side,
                    signed3(v["edge_mid_c"]),
                    signed3(v["movement_c"]),
                    dec(v["half_spread_c"]),
                    dec(v["fee_c"]),
                    pm(v["net_c"]),
                )
            )
            caps.append(
                row(
                    n,
                    side,
                    pm(v["net_roi_pct"]),
                    pm(v["ask_free_roi_pct"]),
                    pm(v["all_bid_free_roi_pct"]),
                    num(v["cap_n"]),
                    pm(v["cap_roi_pct"]),
                )
            )
            z = find(rates, group="All " + group, side=label)
            stress.append(
                row(
                    n,
                    side,
                    pm(z["decision_now_roi"]),
                    pm(z["one_dollar_roi"]),
                    pm(z["calendar_late_roi"]),
                    pm(z["near_even_roi"]) if group in ["Weather", "Equity"] else "--",
                )
            )
    save("coverage", sample)
    save("returns", main)
    save("decomposition", cost)
    save("caps", caps)
    save("robustness", stress)
    app = []
    first = None
    for r in read("series"):
        if first != r["family"]:
            if first:
                app.append(r"\addlinespace[5pt]")
            first = r["family"]
            app.append(
                r"\multicolumn{7}{@{}l}{\itshape "
                + dict((f, n) for f, n, _ in FAMS)[first]
                + r"} \\"
            )
        app.append(
            row(
                r["display"].replace("&", r"\&"),
                num(r["n"]),
                pm(r["f_roi"]),
                pm(r["u_roi"]),
                num(r["late_n"]),
                pm(r["late_f_roi"]),
                pm(r["late_u_roi"]),
            )
        )
    save("series", app)
    tape = read("passive")
    evidence = []
    for k, name in [
        ("Sports_pre30", "Sports $-30$"),
        ("Sports_pre5", "Sports $-5$"),
        ("Sports_post45", "Sports $+45$"),
        ("NBA_band", "NBA band"),
        ("BTC", "Bitcoin"),
    ]:
        for j, side in enumerate(("favorite", "underdog")):
            r = find(tape, group=k, side=side)
            evidence.append(
                row(
                    "" if j else name,
                    "U" if j else "F",
                    num(r["signals"]),
                    num(r["rejected"]),
                    num(r["touch_only"]),
                    num(r["through"]),
                    pm(r["strict_pnl"]) if int(r["through"]) else "0.00",
                    pm(r["free_pnl"]) if int(r["through"]) else "0.00",
                    pm(r["per_signal_c"]) if int(r["through"]) else "0.00",
                )
            )
    save("execution", evidence)
    nba = read("nba")
    save(
        "nba",
        [
            row(
                label,
                num(r["n"]),
                num(r["wins"]),
                dec(r["cost"]),
                pm(r["net"]),
                pm(r["roi_pct"]),
                pm(r["adverse"]),
            )
            for x, label in [
                ("early", "Early"),
                ("validation", "Middle"),
                ("holdout", "Late"),
                ("main", "Full sample"),
            ]
            for r in [find(nba, leg="0", lead="30", sample=x)]
        ],
    )


def interval(r):
    return (
        f"${float(r['estimate']):+.2f}$"
        + r" \scriptsize "
        + f"$[{float(r['low']):.2f},{float(r['high']):.2f}]$"
    )


def additional():
    import json

    pr = read("paired")
    thresholds = read("thresholds")
    select = read("selection")
    nba = find(select, group="KXNBAGAME")
    base = json.loads((BASE / "tables/study.json").read_text())
    tape = read("passive")
    sports = find(read("frictions"), group="Sports", side="underdog")

    def pick(k, g="Sports", sample="all", blocking="week"):
        return find(pr, group=g, sample=sample, blocking=blocking, metric=k)

    def span(r):
        return f"$[{float(r['low']):.2f}, {float(r['high']):.2f}]$"

    def signed(v):
        return f"${float(v):+.2f}$"

    p = pick("net_difference_c")
    d = pick("roi_difference_pp")
    q = pick("gap_pp")
    main = find(thresholds, family="Sports")
    sel = read("depth_selection")
    om = find(sel, gate="second", timing="pre30", cohort="omitted")
    keep = find(sel, gate="second", timing="pre30", cohort="matched")
    allq = find(sel, gate="second", timing="pre30", cohort="all")
    football = json.loads((BASE / "tables/nfl_audit.json").read_text())
    sp = read("sports_funnel")

    def total(k):
        return num(sum(int(x[k]) for x in sp))

    def signedfield(row, k):
        return signed(row[k])

    macros = {
        "PrimaryCount": num(base["primary"]),
        "PairCount": num(base["paired_market_times"]),
        "EligibleCount": num(base["eligible"]),
        "NumberOfTests": num(base["tests"]),
        "PositiveCount": num(base["positive_full"]),
        "Games": num(sports["n"]),
        "UnderdogRate": dec(sports["win_pct"]),
        "UnderdogMid": dec(sports["mid_pct"]),
        "UnderdogCost": dec(main["u_break_even_pct"]),
        "CashParity": dec(main["cash_parity_pct"]),
        "ReturnParity": dec(main["roi_parity_pct"]),
        "Gap": dec(q["estimate"]),
        "GapInterval": span(q),
        "CashAdvantage": dec(p["estimate"]),
        "CashInterval": span(p),
        "ROIDiff": signed(d["estimate"]),
        "ROIInterval": span(d),
        "USportROI": signed(sports["net_roi_pct"]),
        "FSportROI": signed(
            find(read("frictions"), group="Sports", side="favorite")["net_roi_pct"]
        ),
        "USportNet": signed(sports["net_c"]),
        "GrossInterval": span(pick("gross_u_c")),
        "NBAFull": num(nba["all_n"]),
        "NBALate": num(nba["hold_trades"]),
        "NBAFullROI": dec(nba["all_roi_pct"]),
        "NBALateROI": dec(nba["hold_roi_pct"]),
        "NBAP": f"{float(nba['hold_p_one_sided']):.4f}",
        "NBAPAdj": f"{float(nba['holm_p']):.2f}",
        "NBAWeek": span(pick("u_net_c", "NBA_band", "holdout")),
        "NBAFort": span(pick("u_net_c", "NBA_band", "holdout", "fortnight")),
        "NBAShift": span(pick("u_net_c", "NBA_band", "holdout", "shifted_fortnight")),
        "MissingDepth": num(om["n"]),
        "KeptDepth": num(keep["n"]),
        "AllDepth": num(allq["n"]),
        "KeptGap": signedfield(keep, "gap_pp"),
        "TotalGap": signedfield(allq, "gap_pp"),
        "DepthShift": signedfield(allq, "gap_shift_pp"),
        "FootGames": num(football["games"]),
        "Messages": num(football["messages"]),
        "FootFiles": num(football["files"]),
        "FootExact": num(football["exact"]),
        "SportCandidates": total("catalog"),
        "ListedPairs": total("scheduled_pairs"),
        "NonbinaryOpen": total("nonstandard_time_before_dedup"),
        "ValidOverlap": total("exact"),
        "NBATouches": num(find(tape, group="NBA_band", side="underdog")["touch_only"]),
        "ScoreTests": num(sum(bool(x["score_ss"]) for x in read("search"))),
        "MinP": f"{min(float(x['p']) for x in read('search')):.5f}",
    }
    save(
        "estimates",
        [
            r"\newcommand{\res" + name + "}{" + str(v) + "}"
            for name, v in macros.items()
        ],
    )
    save(
        "parity",
        [
            row(
                name,
                *[
                    dec(t[k])
                    for k in [
                        "hit_pct",
                        "cash_parity_pct",
                        "roi_parity_pct",
                        "u_break_even_pct",
                    ]
                ],
            )
            for group, name, _ in FAMS
            for t in [find(thresholds, family=group)]
        ],
    )
    joint = []
    for label, group, period in [(name, g, "all") for g, name, _ in FAMS] + [
        ("Sports, late", "Sports", "holdout"),
        ("Sports, common", "Sports", "common_late"),
    ]:
        points = [
            pick(k, group, period)
            for k in ["gap_pp", "net_difference_c", "roi_difference_pp"]
        ]
        if period == "holdout":
            joint.append(r"\midrule")
        joint.append(
            row(label, num(points[0]["blocks"]), *[interval(v) for v in points])
        )
    save("paired", joint)
    coverage = []
    for name, clock in [("Pre 30", "pre30"), ("Pre 5", "pre5"), ("Post 45", "post45")]:
        for label, part in [
            ("Matched", "matched"),
            ("Omitted", "omitted"),
            ("All", "all"),
        ]:
            r = find(sel, gate="second", timing=clock, cohort=part)
            if clock != "pre30" and part == "omitted":
                continue
            if part == "matched" and clock != "pre30":
                coverage.append(r"\addlinespace[4pt]")
            coverage.append(
                row(
                    name if part == "matched" else "",
                    label,
                    num(r["n"]),
                    num(r["dates"]),
                    pm(r["gap_pp"]),
                    pm(r["f_roi_pct"]),
                    pm(r["u_roi_pct"]),
                )
            )
    save("depth", coverage)
    nfl = read("nfl_queue")
    bounds = read("queue_bounds")
    queue = []
    for lead in ("60", "15"):
        for position, side in enumerate(("favorite", "underdog")):
            key = dict(lead=lead, side=side, lag_ms="250")
            z = find(nfl, scenario="back", **key)
            y = find(nfl, scenario="front", **key)
            b = find(bounds, window_shift_ms="0", **key)
            queue.append(
                row(
                    lead if not position else "",
                    "U" if position else "F",
                    num(z["touches"]),
                    f"{float(z['median_ahead']) / 1000:,.1f}",
                    dec(z["units"]),
                    dec(y["units"]),
                    pm(y["net"]),
                    num(b["possibly_positive_quantity"]),
                    f"$[{float(b['min_net']):.3f},{float(b['max_net']):.3f}]$",
                )
            )
    save("queue", queue)
    bounds = []
    for g, name, _ in FAMS:
        for s in ("favorite", "underdog"):
            x = find(read("coverage_bounds"), family=g, side=s)
            bounds.append(
                row(
                    name if s == "favorite" else "",
                    "F" if s == "favorite" else "U",
                    num(x["missing_entry"]),
                    num(x["missing_entry_wins"]),
                    pm(x["known_net"]),
                    pm(x["decision_lower"]),
                    pm(x["decision_upper"]),
                )
            )
    save("bounds", bounds)
    risk = []
    for group, name, clock in FAMS:
        for side in ("favorite", "underdog"):
            r = find(
                read("families"), family=group, time=clock, side=side, sample="all"
            )
            risk.append(
                row(
                    name if side == "favorite" else "",
                    "F" if side == "favorite" else "U",
                    f"{float(r['spend']):,.2f}",
                    pm(r["pnl"]),
                    dec(r["max_drawdown"]),
                    dec(r["max_open_cost"]),
                    dec(r["median_hold_h"]),
                )
            )
    save("risk", risk)


if __name__ == "__main__":
    generate()
    additional()
