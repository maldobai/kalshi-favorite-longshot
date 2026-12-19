"""Render the paper's numerical tables from aggregate CSVs only."""

import csv
import json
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


def meta(name):
    return json.loads((BASE / "tables" / (name + ".json")).read_text())


def span(lo, hi, prec=2):
    return "$[" + f"{float(lo):.{prec}f}, {float(hi):.{prec}f}" + "]$"


def qty(value):
    f = float(value)
    return str(int(f)) if f == int(f) else f"{f:.2f}"


def generate():
    DEST.mkdir(exist_ok=True, parents=True)
    orders = read("queue_bounds")
    tags = read("tagged")

    def q(sample="football", lead=15, side="underdog", lag=250, h=60):
        return find(
            orders,
            sample=sample,
            lead=str(lead),
            side=side,
            lag_ms=str(lag),
            seconds=str(h),
        )

    probe = q()
    audit = meta("priority_audit")
    football = meta("nfl_audit")
    main = meta("study")
    coin = meta("bitcoin_audit")
    all_tags = find(tags, symbol="All")

    def tag(k):
        return int(all_tags[k])

    reported = tag("miss_upper") + tag("miss_lower")
    intervals = read("paired")

    def sp(metric):
        return find(
            intervals, group="Sports", sample="all", blocking="week", metric=metric
        )

    selection = find(
        read("depth_selection"), timing="pre30", gate="second", cohort="all"
    )
    screen = find(read("selection"), group="KXNBAGAME")
    rare = meta("rare")
    m = {
        "Games": num(probe["n"]),
        "Dates": num(probe["dates"]),
        "Traded": num(probe["price_touches"]),
        "TouchUnits": dec(probe["naive_units"]),
        "MaxUnits": qty(probe["upper_units"]),
        "Excess": dec(probe["gap_per100"]),
        "DateCI": span(probe["low"], probe["high"]),
        "WeekCI": span(audit["low"], audit["high"]),
        "WeekCount": num(audit["weeks"]),
        "Matched": num(probe["venue_matches"]),
        "Tagged": num(tag("n")),
        "Hit": num(tag("realized")),
        "Touch": num(tag("touch")),
        "Ignored": num(tag("naive_misses")),
        "Over": num(tag("touch_false")),
        "Narrow": f"{100 * (1 - tag('ambiguous') / (tag('aggregate_possible') - tag('trade_only'))):.1f}",
        "TagMiss": num(reported),
        "WideMiss": num(tag("coarse_miss")),
        "NasMessages": num(tag("messages")),
        "TagRange": num(tag("ambiguous")),
        "WideRange": num(tag("aggregate_possible") - tag("trade_only")),
        "TagForced": num(tag("forced")),
        "TagPossible": num(tag("possible")),
        "TagPct": f"{100 * tag('realized') / tag('n'):.2f}",
        "CancelPct": f"{100 * tag('stop_cancel') / tag('n'):.1f}",
        "MessageCount": num(football["messages"] + audit["mirror_messages"]),
        "Days": num(football["files"] + audit["mirror_day_files"]),
        "Coin": num(q("bitcoin", 5)["n"]),
        "CoinUnknown": num(q("bitcoin", 5)["unresolved"]),
        "BtcRows": num(coin["files"]["book"]["rows"]),
        "Primary": num(main["primary"]),
        "Ledger": num(main["paired_market_times"]),
        "Tests": num(main["tests"]),
        "Nba": num(screen["all_n"]),
        "Late": num(screen["hold_trades"]),
        "NbaReturn": dec(screen["all_roi_pct"]),
        "LateReturn": dec(screen["hold_roi_pct"]),
        "LateP": f"{float(screen['hold_p_one_sided']):.4f}",
        "MinP": f"{min(float(x['p']) for x in read('search')):.5f}",
        "Gap": dec(sp("gap_pp")["estimate"]),
        "GapCI": span(sp("gap_pp")["low"], sp("gap_pp")["high"]),
        "CashGap": dec(sp("net_difference_c")["estimate"]),
        "RetGap": pm(sp("roi_difference_pp")["estimate"]),
        "RetCI": span(sp("roi_difference_pp")["low"], sp("roi_difference_pp")["high"]),
        "Shift": pm(selection["gap_shift_pp"]),
        "ShiftCI": span(selection["gap_shift_pp_lo"], selection["gap_shift_pp_hi"]),
        "RobustCI": span(selection["cr1_lo"], selection["cr1_hi"]),
        "RareRejection": f"{100 * rare['model_rejection']:.2f}",
        "CommonMLB": num(
            find(read("clock_check"), series="KXMLBGAME")["at_or_after_code"]
        ),
        "Quiet": num(read("index_volume")[0]["both_zero"]),
    }
    # Classification loss counts an ambiguous outcome at a fraction of one error.
    gained = tag("aggregate_possible") - tag("trade_only") - tag("ambiguous")
    dominated = sum(
        int(t["aggregate_possible"]) - int(t["trade_only"]) - int(t["ambiguous"])
        for t in tags
        if t["symbol"] in ("MSFT", "INTC")
    )
    m.update(
        Resolved=num(gained),
        Concentration=f"{100 * dominated / gained:.1f}",
        Threshold=f"{(reported - tag('coarse_miss')) / gained:.5f}",
    )
    save(
        "estimates",
        [r"\newcommand{\res" + name + "}{" + value + "}" for name, value in m.items()],
    )
    reference = []
    for source, title in [("football", "First"), ("mirror", "Other")]:
        for lead in (15, 60):
            for side in ("favorite", "underdog"):
                z = q(source, lead, side)
                reference.append(
                    row(
                        title if lead == 15 and side == "favorite" else "",
                        str(lead) if side == "favorite" else "",
                        side[0].upper(),
                        num(z["price_touches"]),
                        f"{float(z['median_ahead']) / 1000:,.1f}",
                        dec(z["naive_units"]),
                        num(z["unresolved"]),
                        span(z["lower_units"], z["upper_units"], 0),
                        dec(z["gap_per100"]),
                    )
                )
        if source == "football":
            reference.append(r"\midrule")
    save("priority", reference)
    horizons = []
    for h in (1, 5, 15, 30, 60, 120, 240):
        x = q(h=h)
        y = q("bitcoin", 5, h=h)

        def fields(z):
            return [
                dec(z["naive_units"]),
                num(z["unresolved"]),
                span(z["lower_units"], z["upper_units"], 0),
            ]

        horizons.append(row(str(h), *fields(x), *fields(y)))
    save("horizons", horizons)
    cash = []
    for label, source, lead in [
        ("NFL, first", "football", 15),
        ("NFL, other", "mirror", 15),
        ("Bitcoin", "bitcoin", 5),
    ]:
        for side in ("favorite", "underdog"):
            x = q(source, lead, side)
            y = q(source, lead, side, lag=1000)
            cash.append(
                row(
                    label if side == "favorite" else "",
                    side[0].upper(),
                    num(x["rejected"]),
                    pm(x["naive_net"]),
                    span(x["net_low"], x["net_high"]),
                    num(y["rejected"]),
                    span(y["net_low"], y["net_high"]),
                )
            )
    save("cash", cash)
    clocks = []
    for name, src in [("First", "football"), ("Other", "mirror")]:
        for lag in (250, 1000):
            sub = [
                r
                for r in read("feed_alignment")
                if r["sample"] == src and int(r["lag_ms"]) == lag
            ]

            def total(k):
                return num(sum(int(z[k]) for z in sub))

            clocks.append(
                row(
                    name if lag == 250 else "",
                    num(lag),
                    *[
                        total(k)
                        for k in (
                            "exact_trades",
                            "exact_receipt_matched",
                            "exact_matched",
                            "receipt_aggregate_failure",
                            "exact_venue_failure",
                        )
                    ],
                )
            )
    save("alignment", clocks)
    bench = []
    for t in tags:
        if t["symbol"] == "All":
            bench.append(r"\midrule")
        bench.append(
            row(
                t["symbol"],
                *[
                    num(t[k])
                    for k in (
                        "n",
                        "touch",
                        "trade_only",
                        "realized",
                        "forced",
                        "possible",
                        "miss_lower",
                        "miss_upper",
                    )
                ],
            )
        )
    save("tagged", bench)
    by_time = []
    for r in read("tagged_horizons"):
        if r["symbol"] != "All":
            continue
        difference = int(r["aggregate_possible"]) - int(r["trade_only"])
        window = int(r["possible"]) - int(r["forced"])
        by_time.append(
            row(
                r["seconds"],
                num(r["realized"]),
                num(r["touch"]),
                num(difference),
                num(window),
                num(r["coarse_miss"]),
                num(int(r["miss_lower"]) + int(r["miss_upper"])),
            )
        )
    save("validation_time", by_time)

    returns = []
    for f, name, clock in FAMS:
        x = find(read("coverage"), family=f)

        def get(s):
            return find(read("frictions"), group=f, side=s)

        a, b = get("favorite"), get("underdog")
        returns.append(
            row(
                name,
                num(x["eligible"]),
                num(x["paired"]),
                pm(a["net_roi_pct"]),
                pm(b["net_roi_pct"]),
                pm(b["ask_free_roi_pct"]),
                pm(b["net_c"]),
            )
        )
    save("returns", returns)
    depth = []
    for label, cohort in [
        ("Matched", "matched"),
        ("Omitted", "omitted"),
        ("Full depth sample", "all"),
    ]:
        x = find(read("depth_selection"), gate="second", timing="pre30", cohort=cohort)
        depth.append(
            row(
                label,
                num(x["n"]),
                num(x["dates"]),
                pm(x["gap_pp"]),
                pm(x["f_roi_pct"]),
                pm(x["u_roi_pct"]),
            )
        )
    save("selection", depth)
    power = []
    for w in [30, 60, 100]:
        for model, label in [
            ("independent", "Independent"),
            ("within_week_common", "Common within week"),
        ]:
            sub = [
                x
                for x in read("protocol_power")
                if x["case"] == model and int(x["weeks"]) == w
            ]
            assert [float(x["mean_c"]) for x in sub] == [0, 1, 5, 10]
            power.append(
                row(
                    str(w) if model == "independent" else "",
                    sub[0]["entries"] if model == "independent" else "",
                    label,
                    *[dec(100 * float(x["rate"])) for x in sub],
                )
            )
    save("power", power)
    timing = []
    for key, label in [
        ("Sports_pre30", "Sports, 30 min"),
        ("Sports_pre5", "Sports, 5 min"),
        ("Sports_post45", "Sports, +45 min"),
        ("NBA_band", "NBA band"),
        ("BTC", "Bitcoin"),
        ("BTC_matched", "Bitcoin, matched"),
        ("BTC_proxy", "Bitcoin, filtered"),
    ]:
        for side in ("favorite", "underdog"):
            t = find(read("passive"), group=key, side=side)
            timing.append(
                row(
                    label if side == "favorite" else "",
                    side[0].upper(),
                    *[
                        num(t[k])
                        for k in ("signals", "rejected", "touch_only", "through")
                    ],
                    pm(t["strict_pnl"]),
                    pm(t["free_pnl"]),
                )
            )
    save("tape", timing)
    detail = []
    for r in read("series"):
        detail.append(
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
    save("series", detail)


if __name__ == "__main__":
    generate()
