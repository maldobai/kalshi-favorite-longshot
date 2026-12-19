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


if __name__ == "__main__":
    generate()
