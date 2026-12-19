"""Separate ex-ante instrument features from ex-post settlement restrictions."""

from collections import Counter

from .replay import ticks
from .schedule import binary, records
from .storage import stamp
from .universe import BEGIN, END


def roster(series):
    """Reconstruct listed pairs independently of their payout, on the final recorded clock.

    Final event metadata are not an as-of schedule. This roster is for accounting
    for look-ahead and omissions, not a claim about all tradable fixtures.
    """
    markets, events, clocks, _ = records(series)
    counts = Counter(catalog=len(markets))
    seen = set()
    chosen = []
    for ev, legs in sorted(markets.items()):
        if len(clocks.get(ev, ())) != 1:
            counts["missing_or_ambiguous_clock"] += 1
            continue
        clock, fixture = next(iter(clocks[ev]))
        if not stamp(BEGIN) <= clock < stamp(END):
            counts["outside_dates"] += 1
            continue
        if len(legs) != 2 or not events.get(ev, {}).get("mutually_exclusive"):
            counts["not_a_pair"] += 1
            continue
        legs_ordered = sorted(legs, key=lambda z: z["ticker"])
        leg = legs_ordered[0]
        raw_binary = (
            all(binary(x) for x in legs_ordered)
            and leg["result"] != legs_ordered[1]["result"]
        )
        if not raw_binary:
            counts["nonstandard_before_dedup"] += 1
            t = (clock // 60) * 60 - 1800
            counts["nonstandard_time_before_dedup"] += int(
                stamp(leg["open_time"]) < t
                and t + 60 < min(stamp(leg["close_time"]), stamp(leg["settlement_ts"]))
            )
        if fixture in seen:
            counts["duplicate_fixture"] += 1
            continue
        seen.add(fixture)
        counts["scheduled_pairs"] += 1
        m, other = legs_ordered
        record = events[ev]
        # No restriction on the winner, settlement, or price used to choose the book.
        item = dict(
            series=series,
            clock=clock,
            event=ev,
            ticker=m["ticker"],
            other=other["ticker"],
            opened=stamp(m["open_time"]),
            closed=stamp(m["close_time"]),
            settle=stamp(m["settlement_ts"]),
            event_type=record.get("fee_type_override"),
            event_mult=record.get("fee_multiplier_override"),
            waiver=m.get("fee_waiver_expiration_time"),
        )
        item["binary_pair"] = (
            binary(m) and binary(other) and m["result"] != other["result"]
        )
        item["yes_units"] = ticks(m["settlement_value_dollars"])
        item["kind"] = (
            "binary"
            if item["binary_pair"]
            else ("both_no" if m["result"] == other["result"] == "no" else "scalar")
        )
        if not 0 <= item["yes_units"] <= 10000:
            raise ValueError("invalid payout")
        counts[item["kind"] + "_roster"] += 1
        signal = clock // 60 * 60 - 1800
        if item["opened"] < signal < signal + 60 < min(item["closed"], item["settle"]):
            counts[item["kind"] + "_time"] += 1
        chosen.append(item)
    return chosen, counts
