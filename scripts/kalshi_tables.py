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


def stats(fields, x):
    return [num(x[k]) for k in fields.split()]


def choose(records, **keys):
    return [r for r in records if all(r[k] == v for k, v in keys.items())]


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
    sports = find(read("chronology"), group="Sports")
    weather = find(read("chronology"), group="Weather")
    m.update(
        SportsOverlap=num(sports["late_before_last_prior_settlement"]),
        SportsLate=num(sports["late"]),
        WeatherOverlap=num(weather["late_before_last_prior_settlement"]),
        WeatherLate=num(weather["late"]),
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


def robustness():
    def extra(name):
        with (BASE / "evidence" / "supplement" / (name + ".csv")).open() as f:
            return list(csv.DictReader(f))

    table = extra("time_bins")
    bins = []
    for h in (1, 5, 15, 30, 60, 120, 240):
        a = find(table, side="underdog", lag="250", horizon=str(h))
        bins.append(
            row(
                str(h),
                *(
                    qty(a[k])
                    for k in (
                        "total",
                        "ms5000",
                        "ms1000",
                        "ms100",
                        "ms10",
                        "ms1",
                        "path",
                    )
                ),
            )
        )
    save("btc_bins", bins)
    deletion = []
    for k, title in (
        ("pre", "Retain prefix"),
        ("late", "Inferior price"),
        ("conservative", "Buffered inferior price"),
        ("joint", "Joint"),
    ):
        r = find(extra("influence"), side="underdog", lag="250", horizon="60", mode=k)
        deletion.append(
            row(
                title,
                signed3(r["upper"]),
                span(r["drop_min"], r["drop_max"], 3),
                num(r["positive_drops"]),
            )
        )
    save("btc_influence", deletion)
    series = []
    for r in read("series"):
        series.append(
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
    save("asset_returns", series)


def generate():
    DEST.mkdir(exist_ok=True, parents=True)
    m = {}
    robustness()
    for fn in (markets, screen):
        fn(m)
    save(
        "legacy_estimates",
        [r"\newcommand{\res" + k + "}{" + v + "}" for k, v in m.items()],
    )


if __name__ == "__main__":
    generate()
