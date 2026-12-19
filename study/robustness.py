"""Sensitivity checks using the fixed paired ledger. No new market selection."""

import json
from collections import defaultdict
from functools import lru_cache

import numpy as np

from .replay import UNIT, charge, write_csv
from .storage import iso
from .summary import read_pairs


@lru_cache(None)
def size(px, mult, prec, budget=10000):
    # Highest whole-unit quantity for a fixed all-in cash ticket, quoted-price depth assumed.
    lo, hi = 0, budget // px + 1
    while lo + 1 < hi:
        n = (lo + hi) // 2
        if n * px + charge(px, mult, prec, n) <= budget:
            lo = n
        else:
            hi = n
    return lo, lo * px + (charge(px, mult, prec, lo) if lo else 0)


def run(out):
    rows = read_pairs(out / "pairs.csv")
    audit = json.loads((out / "coverage.json").read_text())
    by = defaultdict(list)
    for r in rows:
        for group in (r["series"], "All " + r["family"]):
            by[group, r["timing"]].append(r)
    output = []
    for (group, key), rs in sorted(by.items()):
        counts = [audit[s]["times"][key] for s in sorted(set(r["series"] for r in rs))]

        def add(k):
            return sum(t.get(k, 0) for t in counts)

        assert len(rs) == add("paired")
        for tag, side in [("f", "favorite"), ("u", "underdog")]:

            def profit(sub):
                return sum(r[tag + "_net"] for r in sub)

            def spend(sub):
                return sum(r[tag + "_ask"] + r[tag + "_fee"] for r in sub)

            live = [
                r
                for r in rs
                if r["volume"] > 0 and r["signal_ask"] - r["signal_bid"] <= 100
            ]
            nearest = [r for r in rs if r["closest"]]
            # This post-hoc calendar diagnostic is not a trade filter. Finalization time is unknown in advance.
            clean = [
                r
                for r in rs
                if r["family"] != "Sports"
                or 3600 <= r["settled"] - r["clock"] < 8 * 3600
            ]
            cost = tickets = pl = qty = 0
            for r in rs:
                n, c = size(r[tag + "_ask"], r["mult"], r["precision"])
                if n > 0:
                    tickets += 1
                    cost += c
                    qty += n
                    pl += n * r[tag + "_won"] * UNIT - c
            pnl_by_event = defaultdict(int)
            cost_by_event = defaultdict(int)
            for r in rs:
                pnl_by_event[r["event"]] += r[tag + "_net"]
                cost_by_event[r["event"]] += r[tag + "_ask"] + r[tag + "_fee"]

            def roi(net, cost):
                return round(100 * net / cost, 7) if cost else None

            # decision-level proxy, including decisions for which no later bar is available
            imm = add(tag + "_net_now")
            paired_imm = sum(r[tag + "_immediate"] for r in rs)
            h = [r for r in rs if r["fold"] == "holdout"]
            days = np.array([r["clock"] // 86400 for r in rs])
            # Use one global calendar boundary for family checks, next-day risk left in the newer period only.
            splits = sorted(set(int(v) for v in days))
            pivot = splits[len(splits) * 7 // 10]
            after = [r for r in rs if r["clock"] // 86400 >= pivot]
            output.append(
                dict(
                    group=group,
                    timing=key,
                    side=side,
                    eligible=add("eligible"),
                    decisions=add("decisions"),
                    paired=len(rs),
                    paired_pct=roi(len(rs), add("eligible")),
                    n_events=len(pnl_by_event),
                    decision_now_net=imm / UNIT,
                    decision_now_roi=roi(imm, add(tag + "_cost_now")),
                    dropped_signals=add("decisions") - len(rs),
                    dropped_now_net=(imm - paired_imm) / UNIT,
                    paired_now_net=paired_imm / UNIT,
                    net=profit(rs) / UNIT,
                    roi=roi(profit(rs), spend(rs)),
                    one_dollar_tickets=tickets,
                    total_units=qty,
                    one_dollar_pnl=pl / UNIT,
                    one_dollar_roi=roi(pl, cost),
                    near_even_n=len(nearest),
                    near_even_net=profit(nearest) / UNIT,
                    near_even_roi=roi(profit(nearest), spend(nearest)),
                    tight_active_n=len(live),
                    tight_active_net=profit(live) / UNIT,
                    tight_active_roi=roi(profit(live), spend(live)),
                    time_clean_n=len(clean),
                    time_clean_net=profit(clean) / UNIT,
                    time_clean_roi=roi(profit(clean), spend(clean)),
                    equal_event_roi=round(
                        100
                        * np.mean(
                            [v / cost_by_event[k] for k, v in pnl_by_event.items()]
                        ),
                        6,
                    ),
                    without_best_event_net=(profit(rs) - max(pnl_by_event.values()))
                    / UNIT,
                    without_worst_event_net=(profit(rs) - min(pnl_by_event.values()))
                    / UNIT,
                    calendar_late_start=iso(pivot * 86400)[:10],
                    calendar_late_n=len(after),
                    calendar_late_net=profit(after) / UNIT,
                    calendar_late_roi=roi(profit(after), spend(after)),
                    holdout_n=len(h),
                    holdout_roi=roi(profit(h), spend(h)),
                )
            )
    write_csv(out / "robustness.csv", output)
