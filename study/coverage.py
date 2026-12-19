"""Identification diagnostics. Distinguish missing prices from missing markets."""

from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from engine.orders import Book

from .depth import sample
from .eligibility import roster
from .replay import CENT, PRECISION_CHANGE, PRIMARY, UNIT, bbo, charge, rate, write_csv
from .storage import RAW, load, stamp
from .schedule import design
from .universe import SPORTS


def response(m, sig, entry, t):
    if sig.favorite() is None:
        raise ValueError("no favorite")
    result = {"gap": None, "instrument": m["ticker"]}
    for tag, yes in [("f", sig.favorite()), ("u", not sig.favorite())]:
        cost = entry.side(yes).ask
        fee = charge(cost, rate(m, t + 60), 1 if t + 60 >= PRECISION_CHANGE else CENT)
        paid = fee + cost
        payout = m["yes_units"] if yes else UNIT - m["yes_units"]
        result[tag + "cost"] = paid
        result[tag + "net"] = payout - paid
        if tag == "u":
            result["gap"] = payout - (sig.side(yes).ask + sig.side(yes).bid) / 2
    return result


def summarize(label, rows):
    n = len(rows)
    row = dict(
        cohort=label, n=n, gap_pp=sum(x["gap"] for x in rows) / n / CENT if n else None
    )
    for tag in "fu":
        cost = sum(r[tag + "cost"] for r in rows)
        net = sum(r[tag + "net"] for r in rows)
        row.update(
            {
                tag + "_net": net / UNIT,
                tag + "_spend": cost / UNIT,
                tag + "_roi_pct": 100 * net / cost if cost else None,
            }
        )
    return row


def selection_effect(rows):
    """Resample shared UTC dates. Keep both complete and retained sums in each draw."""
    cols = ["gap_shift_pp", "u_shift_c", "f_shift_c"]
    empty = {k + suffix: None for k in cols for suffix in ("", "_lo", "_hi")}
    if not rows:
        return empty
    value = np.array([[1, x["gap"], x["unet"], x["fnet"]] for x in rows])
    matched = np.array([x["matched"] for x in rows])
    days, label = np.unique([x["day"] for x in rows], return_inverse=True)
    blocks = np.zeros((len(days), 8))
    np.add.at(blocks, label, np.hstack([value, value * matched[:, None]]))
    if len(days) < 4 or not matched.any():
        return empty

    def effect(x):
        return (x[:, 1:4] / x[:, 0, None] - x[:, 5:8] / x[:, 4, None]) / CENT

    draw = np.random.default_rng(812).integers(0, len(days), size=(10000, len(days)))
    resampled = blocks[draw].sum(axis=1)
    # The change is only defined for draws with at least one retained game.
    ci = np.quantile(effect(resampled[resampled[:, 4] > 0]), [0.025, 0.975], axis=0)
    for j, k in enumerate(cols):
        empty[k], empty[k + "_lo"], empty[k + "_hi"] = (
            effect(blocks.sum(axis=0, keepdims=True))[0, j],
            ci[0, j],
            ci[1, j],
        )
    return empty


def clock_check(pairs, out):
    """A milestone update can concern any field. Only the MLB ticker cross-check has a time."""
    audit = []
    for s in SPORTS:
        rows = [
            r for r in pairs.values() if r["series"] == s and r["timing"] == "pre30"
        ]
        updated = defaultdict(list)
        for page in sorted((RAW / s).glob("events_*.json.gz")):
            for item in load(page).get("milestones") or []:
                if item.get("last_updated_ts"):
                    updated[item["id"]].append(stamp(item["last_updated_ts"]))
        from .schedule import records

        clocks = records(s)[2]
        count = Counter()
        agreed = []
        for r in rows:
            clock, mid = next(iter(clocks[r["event"]]))
            assert clock == r["clock"]
            if updated[mid]:
                count["dated"] += 1
                count["updated_after"] += int(max(updated[mid]) > r["decision"])
            code = r["event"].split("-")[1]
            if s == "KXMLBGAME" and code[7:11].isdigit():
                tag = datetime.strptime(code[:11], "%y%b%d%H%M").replace(
                    tzinfo=ZoneInfo("America/New_York")
                )
                count["has_code"] += 1
                if int(tag.timestamp()) == clock:
                    agreed.append(r)
        same = len(agreed)
        audit.append(
            dict(
                series=s,
                n=len(rows),
                dated=count["dated"],
                updated_after=count["updated_after"],
                ticker_has_clock=count["has_code"],
                match_clock=same,
                matched_f_roi=100
                * sum(r["f_net"] for r in agreed)
                / sum(r["f_ask"] + r["f_fee"] for r in agreed)
                if same
                else None,
                matched_u_roi=100
                * sum(r["u_net"] for r in agreed)
                / sum(r["u_ask"] + r["u_fee"] for r in agreed)
                if same
                else None,
            )
        )
    write_csv(out / "clock_check.csv", audit)


def matched_depth(pairs, require_second=True):
    """First require valid t and t+1 s depth, then test t+60 s availability."""
    groups = defaultdict(list)
    counts = defaultdict(Counter)
    for r in sample(require_second):
        t, tk, k = r["signal"], r["ticker"], r["timing"]
        c = counts[k]
        c["signals"] += 1
        if not r["entry60"]:
            continue
        c["paired_depth"] += 1
        signal = Book(r["signal_bid"], r["signal_ask"])
        m = r["meta"]
        z = response(m, signal, r["entry60"], t)
        z["day"] = m["clock"] // 86400
        z["series"] = m["series"]
        match = pairs.get((tk, k))
        if match is not None:
            c["matched"] += 1
            eq = (signal.bid, signal.ask, r["entry60"].bid, r["entry60"].ask) == tuple(
                match[u] for u in ("signal_bid", "signal_ask", "entry_bid", "entry_ask")
            )
            c["exact_both_books"] += int(eq)
            if eq:
                assert z["unet"] == match["u_net"] and z["fnet"] == match["f_net"]
            group = "matched"
        else:
            c["omitted"] += 1
            bars = {
                x["end_period_ts"]: bbo(x)
                for x in load(RAW / r["series"] / "quotes" / (tk + ".json.gz"))["bars"]
            }
            if t not in bars and t + 60 not in bars:
                c["missing_both"] += 1
            elif t not in bars:
                c["missing_signal_only"] += 1
            elif t + 60 not in bars:
                c["missing_entry_only"] += 1
            else:
                c["invalid_or_tie"] += 1
            group = "omitted"
        z["matched"] = int(group == "matched")
        groups[k, "all"].append(z)
        groups[k, group].append(z)
    return [
        dict(
            gate="second" if require_second else "none",
            timing=k,
            dates=len({x["day"] for x in rows}),
            **summarize(kind, rows),
            **selection_effect(rows if kind == "all" else []),
            **{
                u: counts[k][u]
                for u in [
                    "signals",
                    "paired_depth",
                    "matched",
                    "exact_both_books",
                    "omitted",
                    "missing_both",
                    "missing_signal_only",
                    "missing_entry_only",
                    "invalid_or_tie",
                ]
            },
        )
        for (k, kind), rows in sorted(groups.items())
    ]


def at_signal(arc, rows):
    out = []
    for family, key in PRIMARY.items():
        rs = [r for r in rows if r["timing"] == key]
        series = sorted(set(r["series"] for r in rs))
        c = Counter()
        for s in series:
            c.update(arc[s]["times"][key])
        # Negative profits must be retained. Counter.update keeps negative entries.
        n = c["decisions"]
        nm = len(rs)
        total_err = c["u_signal_wins"] * UNIT - c["u_signal_mid_twice"] / 2
        retained_err = sum(
            r["u_won"] * UNIT - (2 * UNIT - r["fav_mid_twice"]) / 2 for r in rs
        )
        for tag, name in [("u", "underdog"), ("f", "favorite")]:
            net = c[tag + "_net_now"]
            matched = sum(r[tag + "_immediate"] for r in rs)
            for label, total, profit, err in [
                ("all_signals", n, net, total_err),
                ("matched", nm, matched, retained_err),
                ("missing_entry", n - nm, net - matched, total_err - retained_err),
            ]:
                if not total:
                    continue
                out.append(
                    dict(
                        family=family,
                        cohort=label,
                        side=name,
                        n=total,
                        decision_gap_pp=err * (1 if tag == "u" else -1) / CENT / total,
                        immediate_pnl=profit / UNIT,
                        immediate_mean_c=profit / CENT / total,
                    )
                )
    return out


def new_records(quote_root, pairs):
    breakdown = []
    outcomes = []
    available = Counter()
    for s in SPORTS:
        ms, c = roster(s)
        chosen = set()
        for m in ms:
            t = m["clock"] // 60 * 60 - 1800
            if not m["opened"] < t < t + 60 < min(m["closed"], m["settle"]):
                continue
            tk = m["ticker"]
            if m["binary_pair"]:
                chosen.add(tk)
            else:
                c["missing_payout_cap_units"] += max(
                    m["yes_units"], UNIT - m["yes_units"]
                )
            cached = quote_root / s / (tk + ".json.gz")
            if not cached.exists():
                continue
            response_data = load(cached)["data"]
            if response_data["ticker"] != tk:
                raise ValueError("supplement ticker mismatch")
            bars = {x["end_period_ts"]: bbo(x) for x in response_data["candlesticks"]}
            c["second_pull"] += 1
            if not bars.get(t) or not bars.get(t + 60) or sum(bars[t]) == UNIT:
                continue
            sig, entry = Book(*bars[t]), Book(*bars[t + 60])
            c["second_paired"] += 1
            prior = pairs.get((tk, "pre30"))
            if prior:
                c["overlap"] += 1
                c["exact"] += int(
                    (sig.bid, sig.ask, entry.bid, entry.ask)
                    == tuple(
                        prior[q]
                        for q in ("signal_bid", "signal_ask", "entry_bid", "entry_ask")
                    )
                )
            else:
                c["added_" + m["kind"]] += 1
                if not m["binary_pair"]:
                    c["missing_payout_cap_units"] -= max(
                        m["yes_units"], UNIT - m["yes_units"]
                    )
                outcomes.append((m["kind"], response(m, sig, entry, t)))
        original = {x["ticker"] for x in design(s)[0] if "pre30" in x["times"]}
        if original != chosen:
            raise ValueError("pair selection changed when moving settlement filter")
        breakdown.append(dict(series=s, **{name: c[name] for name in FLOW}))
        available.update(c)
    return breakdown, available, outcomes


FLOW = [
    "catalog",
    "missing_or_ambiguous_clock",
    "outside_dates",
    "not_a_pair",
    "duplicate_fixture",
    "scheduled_pairs",
    "nonstandard_before_dedup",
    "nonstandard_time_before_dedup",
    "binary_roster",
    "scalar_roster",
    "both_no_roster",
    "binary_time",
    "scalar_time",
    "both_no_time",
    "second_pull",
    "second_paired",
    "overlap",
    "exact",
    "added_scalar",
    "added_binary",
    "added_both_no",
    "missing_payout_cap_units",
]


def run(rows, arc, out, quote_root):
    pairs = {(r["ticker"], r["timing"]): r for r in rows if r["family"] == "Sports"}
    results = matched_depth(pairs) + matched_depth(pairs, False)
    clock_check(pairs, out)
    write_csv(out / "depth_selection.csv", results)
    write_csv(out / "same_time.csv", at_signal(arc, rows))
    funnel, c, extra = new_records(quote_root, pairs)
    # Keep all event IDs private. Aggregation never imputes actual orders.
    write_csv(out / "sports_funnel.csv", funnel)
    main = [r for r in pairs.values() if r["timing"] == "pre30"]
    base = [
        dict(
            instrument=r["ticker"],
            gap=r["u_won"] * UNIT - (2 * UNIT - r["fav_mid_twice"]) / 2,
            fnet=r["f_net"],
            fcost=r["f_ask"] + r["f_fee"],
            unet=r["u_net"],
            ucost=r["u_ask"] + r["u_fee"],
        )
        for r in main
    ]
    total = c["scalar_time"] + c["both_no_time"]
    broad = base + [x for _, x in extra]
    assert len({x["instrument"] for x in broad}) == len(broad)
    nonstd = [x for kind, x in extra if kind != "binary"]
    accounting = [summarize("binary", base), summarize("recovered", broad)]
    write_csv(out / "expanded.csv", accounting)
    # Isolate the settlement screen, holding all other exclusions fixed.
    # Missing-entry and missing-decision bounds are separate in coverage_bounds.
    sensitivity = []
    unknown = total - len(nonstd)
    cap = c["missing_payout_cap_units"] / UNIT
    for tag, side in [("f", "favorite"), ("u", "underdog")]:
        p = sum(r[tag + "net"] for r in base + nonstd) / UNIT
        sensitivity.append(
            dict(
                side=side,
                known=len(base) + len(nonstd),
                n_unknown=unknown,
                net_known=p,
                lower_net=p - unknown,
                upper_net=p + unknown,
                payout_cap=cap,
                lower_payout_bound=p - cap,
                upper_payout_bound=p + cap,
                break_even_missing_c=-p * CENT / unknown if unknown else None,
            )
        )
    write_csv(out / "settlement_bounds.csv", sensitivity)
