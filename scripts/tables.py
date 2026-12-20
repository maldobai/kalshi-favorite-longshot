"""Render the paper's numerical tables from aggregate CSVs only."""

import csv
import json
from pathlib import Path
from statistics import mean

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


def case(table, sample, side="underdog", seconds=60, lead=None, lag=250):
    if lead is None:
        lead = 5 if sample == "bitcoin" else 15
    return find(
        read(table),
        sample=sample,
        side=side,
        lead=str(lead),
        lag_ms=str(lag),
        seconds=str(seconds),
    )


def bounds(x, a, b):
    return "$[" + qty(x[a]) + ", " + qty(x[b]) + "]$"


def loss(r, key, c):
    return (
        (int(r[key + "_error"]) + c * int(r[key + "_unresolved"])) * 10000 / int(r["n"])
    )


def stats(fields, x):
    return [num(x[k]) for k in fields.split()]


def choose(records, **keys):
    return [r for r in records if all(r[k] == v for k, v in keys.items())]


def date_label(s):
    return s[:4] + "-" + s[4:6] + "-" + s[6:]


def equities(m):
    totals = read("order_results")
    effects = read("order_effects")

    def study(feed="BX", h=60, sub="all", design="tag"):
        return find(totals, feed=feed, design=design, seconds=str(h), segment=sub)

    z = study()
    nominal = find(effects, design="tag", stratum="pool")
    dates = choose(effects, design="tag", stratum="date")
    leave = choose(effects, design="tag", stratum="omit_date")

    def loohi(field, scale=1):
        v = [scale * float(r[field]) for r in leave]
        return span(min(v), max(v))

    g = study(design="grid")
    dev = study("LOBSTER")
    flow = read("order_flow")

    def flowtotal(feed, d, k):
        return sum(int(x[k]) for x in choose(flow, feed=feed, design=d))

    m.update(
        Withdrawn=num(flowtotal("BX", "tag", "cancel_unfilled")),
        Partial=num(flowtotal("BX", "tag", "cancel_after_hit")),
        Rest=num(flowtotal("BX", "tag", "other_unfilled")),
        N=num(z["n"]),
        Hits=num(z["actual"]),
        EmptyHits=num(z["empty_label"]),
        HitPct=dec(100 * int(z["actual"]) / int(z["n"])),
        Terminal=num(z["terminal_unresolved"]),
        Path=num(z["path_unresolved"]),
        TerminalErrors=num(z["terminal_error"]),
        PathErrors=num(z["path_error"]),
        Gains=num(nominal["ambiguities_removed"]),
        Extra=num(nominal["extra_errors"]),
        Rate=dec(100 * float(nominal["improvement_pp"])),
        ExtraRate=dec(100 * float(nominal["errors_pp"])),
        Relative=f"{100 * int(nominal['ambiguities_removed']) / int(z['terminal_unresolved']):.1f}",
        Crossover=dec(100 * float(nominal["cost_crossover"])),
        LossOne=signed3(nominal["loss_delta_1_per10k"]),
        LossFive=signed3(nominal["loss_delta_5_per10k"]),
        Omit=loohi("cost_crossover", 100),
        DailyOne=signed3(mean(float(x["loss_delta_1_per10k"]) for x in dates)),
        DailyFive=f"{mean(float(x['loss_delta_5_per10k']) for x in dates):+.4f}",
        Grid=num(g["n"]),
        Successors=num(g["actual"]),
        Planned=num(flowtotal("BX", "grid", "scheduled")),
        Develop=num(dev["n"]),
        DevelHits=num(dev["actual"]),
        DevCross=dec(
            100
            * (int(dev["path_error"]) - int(dev["terminal_error"]))
            / (int(dev["terminal_unresolved"]) - int(dev["path_unresolved"]))
        ),
    )
    flows = []
    for feed, design, name in [
        ("BX", "tag", "BX tags"),
        ("LOBSTER", "tag", "Nasdaq tags"),
        ("BX", "grid", "BX markers"),
    ]:
        flows.append(
            row(
                name,
                *[
                    num(flowtotal(feed, design, k))
                    for k in (
                        "scheduled",
                        "stop_cancel",
                        "stop_depletion",
                        "stop_exit",
                        "stop_session",
                        "stop_horizon",
                    )
                ],
            )
        )
    save("exposures", flows)
    comparisons = []
    for key, title in [
        ("totals", "Trade and removal totals"),
        ("empty", "Add empty price"),
        ("terminal", "Add terminal depth ($E$)"),
        ("minimum", "Add minimum depth"),
        ("legacy", "Earlier ordered rule"),
        ("intersection", "Earlier rule plus $E$"),
        ("lower_only", "Refine lower only"),
        ("upper_only", "Refine upper only"),
        ("min_last", "Minimum and last trade"),
        ("path", "Both refinements ($P$)"),
    ]:
        comparisons.append(
            row(
                title,
                *[
                    num(z[key + "_" + suffix])
                    for suffix in (
                        "unresolved",
                        "false_positive",
                        "false_negative",
                        "conflict",
                    )
                ],
                dec(loss(z, key, 0.01)),
                dec(loss(z, key, 0.05)),
            )
        )
    save("methods", comparisons)
    cut = []

    def compact(title, r):
        return row(
            title,
            *stats(
                "n actual terminal_unresolved terminal_error path_unresolved path_error path_conflict",
                r,
            ),
        )

    for feed, source in (("BX", "BX"), ("LOBSTER", "Nasdaq")):
        for h in (1, 5, 15, 60):
            cut.append(compact(source + f", {h} s", study(feed, h)))
        cut.append(compact("Positive end", study(feed, sub="positive")))
        cut.append(compact("Full minute", study(feed, sub="uncensored")))
        cut.append(r"\addlinespace[3pt]")
    for seg, name in (("all", "Marker, persistent"), ("empty", "Marker, to zero")):
        cut.append(compact(name, study(sub=seg, design="grid")))
    save("cutoffs", cut)
    paired = []

    def effect(title, r):
        return row(
            title,
            *stats("n correct wrong revision_conflicts ambiguities_removed", r),
            signed3(r["loss_delta_1_per10k"]),
            signed3(r["loss_delta_5_per10k"]),
        )

    for t in dates:
        paired.append(effect(date_label(t["name"]), t))
    paired.append(r"\midrule")
    for t in choose(effects, design="tag", stratum="symbol"):
        paired.append(effect(t["name"], t))
    paired += [r"\midrule", effect("Pooled", nominal)]
    save("paired_days", paired)


def regimes(m):
    rates = read("venue_rates")
    checks = read("venue_contrasts")
    pooled = []
    slices = []
    for p, label in (("pre", "Before"), ("post", "After")):
        for venue in ("BX", "PSX"):
            z = find(rates, period=p, venue=venue, date="pooled")
            pooled.append(
                row(
                    label if venue == "BX" else "",
                    venue,
                    *stats(
                        "n touch path_false_positive path_false_negative path_conflict",
                        z,
                    ),
                    dec(z["per10k"]),
                    dec(z["traded_per10k"]),
                )
            )
            slices.append(
                row(
                    label if venue == "BX" else "",
                    venue,
                    *stats(
                        "actual older_at_first later_before_tag terminal_unresolved terminal_error path_unresolved path_error",
                        z,
                    ),
                )
            )
    save("regime", pooled)
    save("witness", slices)
    support = []
    for key, name in [
        ("day", "Equal dates"),
        ("stock_day", "Equal stock--dates"),
        ("traded_day", "Traded spells"),
    ]:
        z = find(checks, weight=key, omit="none")
        omit = [
            float(r["difference"])
            for r in choose(checks, weight=key)
            if r["omit"] != "none"
        ]
        support.append(
            row(
                name,
                *[pm(z[k]) for k in ["gap_pre", "gap_post", "difference"]],
                span(min(omit), max(omit)),
            )
        )
        if key == "day":
            m.update(
                VenueBefore=pm(z["gap_pre"]),
                VenueAfter=pm(z["gap_post"]),
                VenueChange=pm(z["difference"]),
            )
    save("contrasts", support)
    support = []
    for r in choose(rates, venue="BX"):
        d = r["date"]
        if d == "pooled":
            continue
        if d == "20191230":
            support.append(r"\midrule")
        s = find(rates, venue="PSX", date=d)
        support.append(
            row(
                date_label(d),
                num(r["n"]),
                num(s["n"]),
                num(r["failures"]),
                num(s["failures"]),
                dec(r["per10k"]),
                dec(s["per10k"]),
                pm(float(s["per10k"]) - float(r["per10k"])),
            )
        )
    save("venue_dates", support)


def markets(m):
    def q(code, side="underdog", h=60):
        return case("queue_bounds", code, side, h)

    def inc(code, side="underdog", h=60):
        return case("path_increment", code, side, h)

    z = q("football")
    audit = meta("priority_audit")
    f = [r for r in read("path_increment") if r["sample"] != "bitcoin"]
    m.update(
        Games=num(z["n"]),
        Traded=num(z["price_touches"]),
        TouchUnits=dec(z["naive_units"]),
        MaxUnits=qty(z["upper_units"]),
        Matched=num(z["venue_matches"]),
        WeekCI=span(audit["low"], audit["high"]),
        Excess=dec(audit["estimate"]),
        Coin=num(q("bitcoin")["n"]),
        BtcRows=num(meta("bitcoin_audit")["files"]["book"]["rows"]),
        CoinForced=qty(inc("bitcoin")["prefix"]),
        CoinBefore=qty(inc("bitcoin")["prefix_totals"]),
        CoinPossible=qty(inc("bitcoin")["ordered_high"]),
        Decisions=num(sum(int(r["n"]) for r in f if r["seconds"] == "60")),
        Linked=num(sum(int(r["linked"]) for r in f)),
        Changes=num(sum(int(r["changed"]) for r in f)),
        MessageCount=num(audit["mirror_messages"] + meta("nfl_audit")["messages"]),
    )
    out = []
    for code, name in (
        ("football", "NFL, first"),
        ("mirror", "NFL, other"),
        ("bitcoin", "Bitcoin"),
    ):
        for s in ("favorite", "underdog"):
            y = q(code, s)
            r = inc(code, s)
            out.append(
                row(
                    name if s == "favorite" else "",
                    s[0].upper(),
                    num(r["n"]),
                    dec(y["naive_units"]),
                    *stats("linked unresolved", r),
                    bounds(r, "baseline_low", "baseline_high"),
                    bounds(r, "ordered_low", "ordered_high"),
                    bounds(r, "prefix_totals", "baseline_high"),
                    bounds(r, "prefix", "ordered_high"),
                )
            )
    save("markets", out)
    horizon = []
    for h in (1, 5, 15, 30, 60, 120, 240):
        a = choose(f, seconds=str(h))
        z = inc("bitcoin", h=h)
        horizon.append(
            row(
                str(h),
                *[
                    num(sum(int(y[k]) for y in a))
                    for k in ("linked", "changed", "retained_changed")
                ],
                *stats("linked changed", z),
                qty(z["prefix_totals"]),
                qty(z["prefix"]),
                qty(z["ordered_high"]),
            )
        )
    save("lifetimes", horizon)
    coin = []
    for name, mode in (
        ("Full fallback", None),
        ("Keep earlier trades", "pre"),
        ("Inferior price only", "late"),
        ("Buffered inferior price", "conservative"),
        ("Earlier and inferior", "joint"),
    ):
        counts = []
        cash = []
        for s in ("favorite", "underdog"):
            a = inc("bitcoin", s)
            b = q("bitcoin", s)
            low = {
                None: "ordered_low",
                "pre": "prefix",
                "late": "through_low",
                "conservative": "buffered_low",
                "joint": "joint_low",
            }[mode]
            counts.append(bounds(a, low, "ordered_high"))
            cash.append(
                span(a[mode + "_min"], a[mode + "_max"], 3)
                if mode
                else span(b["net_low"], b["net_high"], 3)
            )
        coin.append(row(name, *counts, *cash))
    save("bitcoin", coin)


def screen(m):
    main = meta("study")
    data = read("frictions")
    z = find(
        read("paired"), group="Sports", sample="all", blocking="week", metric="gap_pp"
    )
    nba = find(read("selection"), group="KXNBAGAME")
    m.update(
        Primary=num(main["primary"]),
        Ledger=num(main["paired_market_times"]),
        Tests=num(main["tests"]),
        Gap=dec(z["estimate"]),
        GapCI=span(z["low"], z["high"]),
        Late=num(nba["hold_trades"]),
        LateP=f"{float(nba['hold_p_one_sided']):.4f}",
        LateReturn=dec(nba["hold_roi_pct"]),
    )
    ret = []
    for name, label, _ in FAMS:
        t = find(read("coverage"), family=name)
        f, u = [find(data, group=name, side=side) for side in ("favorite", "underdog")]
        ret.append(
            row(
                label,
                num(t["eligible"]),
                num(t["paired"]),
                *[
                    pm(v[k])
                    for k in ("ask_free_roi_pct", "net_roi_pct", "all_bid_free_roi_pct")
                    for v in (f, u)
                ],
            )
        )
    save("returns", ret)
    timing = []
    for key, label in [
        ("Sports_pre30", "Sports, 30 min"),
        ("NBA_band", "NBA band"),
        ("BTC", "Bitcoin"),
        ("BTC_proxy", "Bitcoin, filtered"),
    ]:
        for side in ("favorite", "underdog"):
            t = find(read("passive"), group=key, side=side)
            timing.append(
                row(
                    label if side == "favorite" else "",
                    side[0].upper(),
                    *stats("signals rejected touch_only through", t),
                    pm(t["strict_pnl"]),
                    pm(t["free_pnl"]),
                )
            )
    save("tape", timing)


def generate():
    DEST.mkdir(exist_ok=True, parents=True)
    m = {}
    for fn in (equities, regimes, markets, screen):
        fn(m)
    save("estimates", [r"\newcommand{\res" + k + "}{" + v + "}" for k, v in m.items()])


if __name__ == "__main__":
    generate()
