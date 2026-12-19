"""A one-unit FIFO probe on a fixed, displayed, single-price history.

Amounts and sizes are integers in 1/10,000 of a dollar and a contract. A
successful reconciliation is necessary but insufficient for identification.
No exchange order or private order identifier is observed.
"""

from collections import Counter
from dataclasses import dataclass

from engine.orders import UNIT


@dataclass(frozen=True)
class Envelope:
    ahead: int
    available: int
    removed: int
    minimum: int
    prints: int
    matched: int
    ambiguous_keys: int
    mechanical: int
    lower: int
    upper: int
    status: str

    @property
    def identifiable(self):
        return self.status == "linked"


def print_cap(ahead, executed, removed):
    """Whole-window upper bound for reallocating recorded trades only."""
    if min(ahead, executed, removed) < 0 or executed > removed:
        raise ValueError("incompatible measured flow")
    return min(UNIT, executed, max(0, removed - ahead))


def priority_path(
    ahead, changes, executions, *, reset=False, below=False, invalid=False
):
    """Enclose credited quantity using each decrement once.

    changes: (exchange millisecond, signed size) in file order at the bid.
    executions: (exchange millisecond, unsigned size) of opposing prints there.
    This conditional model assumes observable priority, no induced flow and
    no additional executable demand. A depleted price, through print, reset,
    time-order conflict or unmatched print leaves the whole unit unresolved.
    """
    if ahead < 0:
        raise ValueError("negative depth")
    changes = list(changes)
    trades = Counter(executions)
    if any(size <= 0 for _, size in trades):
        raise ValueError("invalid execution")
    drops = Counter()
    level = minimum = ahead
    removed = 0
    previous = None
    for stamp, delta in changes:
        if previous is not None and stamp < previous:
            invalid = True
        previous = stamp
        if delta < 0:
            removed -= delta
            drops[stamp, -delta] += 1
        level += delta
        minimum = min(minimum, level)
    matched = sum((trades & drops).values())
    count = sum(trades.values())
    volume = sum(q * n for (_, q), n in trades.items())
    amb = sum(0 < n < drops[key] for key, n in trades.items())
    mechanical = print_cap(ahead, volume, removed) if volume <= removed else 0
    status = next(
        (
            reason
            for flag, reason in (
                (reset, "reset"),
                (invalid or minimum < 0, "invalid_path"),
                (ahead == 0, "no_level"),
                (minimum == 0, "exhausted"),
                (below, "through"),
                (matched < count, "unlinked"),
            )
            if flag
        ),
        "linked",
    )
    lo, hi = 0, UNIT
    if status == "linked":
        # The latest compatible label maximizes credit. With cancellation
        # ahead first, each decrease consumes the initial queue in file order.
        # For minimum credit use the earliest compatible label and cancel
        # behind first, subject to the actual displayed level after each row.
        hi = 0
        seen = Counter()
        depth = ahead
        ahead_max = ahead_min = ahead
        for stamp, delta in changes:
            depth += delta
            if delta >= 0:
                continue
            size = -delta
            k = stamp, size
            seen[k] += 1
            if seen[k] > drops[k] - trades[k]:
                hi = min(UNIT, hi + max(0, size - ahead_min))
            ahead_min = max(0, ahead_min - size)
            if seen[k] <= trades[k]:
                lo = min(UNIT, lo + max(0, size - ahead_max))
                ahead_max = max(0, ahead_max - size)
            else:
                ahead_max = min(ahead_max, depth)
        if not 0 <= lo <= hi <= mechanical <= UNIT:
            raise ArithmeticError("FIFO bounds inconsistent")
    return Envelope(
        ahead, volume, removed, minimum, count, matched, amb, mechanical, lo, hi, status
    )


def pnl_bounds(price, payout, minimum, maximum, bps):
    """Enumerate hundredth-contract quantities. No interpolation of cash rounding."""
    from .microstructure import debit

    if not 0 <= minimum <= maximum <= UNIT or minimum % 100 or maximum % 100:
        raise ValueError("outside the observable lot grid")
    net = [
        payout * q // UNIT - debit(price, q, bps)
        for q in range(minimum, maximum + 1, 100)
    ]
    return min(net), max(net)


def demonstration():
    # Same initial book, same prints, same total reductions. Only the order
    # of the cancellation and the trade changes. Both paths stay positive.
    unit = UNIT
    a = priority_path(
        2 * unit, [(1, 2 * unit), (2, -2 * unit), (3, -unit)], [(3, unit)]
    )
    b = priority_path(
        2 * unit, [(1, 2 * unit), (2, -unit), (3, -2 * unit)], [(2, unit)]
    )
    c = priority_path(unit, [(1, -unit)], [(1, unit)])
    return {"cancel_before_trade": a, "trade_before_cancel": b, "empty_level": c}
