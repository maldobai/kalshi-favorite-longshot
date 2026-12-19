"""Binary execution accounting. No exchange or networking dependencies.

All cash values are integers, where 10_000 represents one dollar. Fee rates
are in basis points of p(1-p). One instance represents one whole-unit order.
"""

from dataclasses import dataclass
from enum import Enum
from functools import lru_cache

UNIT = 10_000
CENT = 100


@lru_cache(None)
def fee(price: int, bps: int, quantum: int = 1, lots: int = 1) -> int:
    """Round the total debit upward, then subtract the purchase principal."""
    if any(type(x) is not int for x in (price, bps, quantum, lots)):
        raise TypeError("cash, rate, precision and lot count must be integers")
    if not 0 < price < UNIT or bps < 0 or quantum not in (1, CENT) or lots < 1:
        raise ValueError("invalid fee input")
    principal = price * lots
    denominator = UNIT * 10_000
    raw = principal * denominator + bps * price * (UNIT - price) * lots
    return (
        (raw + quantum * denominator - 1) // (quantum * denominator)
    ) * quantum - principal


@dataclass(frozen=True, slots=True)
class Book:
    bid: int
    ask: int

    def __post_init__(self):
        if not 0 < self.bid < self.ask < UNIT:
            raise ValueError("requires two valid, uncrossed quotes")

    def side(self, yes: bool):
        return self if yes else Book(UNIT - self.ask, UNIT - self.bid)

    def favorite(self):
        total = self.bid + self.ask
        return None if total == UNIT else total > UNIT


@dataclass(frozen=True, slots=True)
class Print:
    offset_us: int
    yes_price: int
    buyer_yes: bool
    size_hundredths: int
    is_block: bool | None = False

    def __post_init__(self):
        if not 0 < self.yes_price < UNIT or self.size_hundredths <= 0:
            raise ValueError("invalid print")

    def price(self, yes):
        return self.yes_price if yes else UNIT - self.yes_price


class Evidence(str, Enum):
    REJECT = "marketable"
    THROUGH = "through"
    TOUCH = "touch_only"
    NONE = "no_evidence"


def classify(
    *, yes: bool, limit: int, arrival_ask: int, prints, start_us: int, stop_us: int
):
    """Strictly through, single-print one-lot evidence. Never implies a fill.

    Input prints must represent the correct instrument and cover the entire
    half-open observation interval. Missing coverage is not an empty list.
    """
    if (
        not 0 < limit < UNIT
        or not 0 < arrival_ask < UNIT
        or not 0 <= start_us < stop_us
    ):
        raise ValueError("invalid time or order price")
    if prints is None:
        raise ValueError("missing tape")
    if limit >= arrival_ask:
        return Evidence.REJECT
    result = Evidence.NONE
    for p in prints:
        if p.is_block is not False or p.buyer_yes == yes or p.size_hundredths < 100:
            continue
        if not start_us <= p.offset_us < stop_us:
            continue
        if p.price(yes) < limit:
            return Evidence.THROUGH
        if p.price(yes) == limit:
            result = Evidence.TOUCH
    return result


def capped(ask, limit, won, bps, quantum):
    """A new marketable limit at the observation time, otherwise no trade."""
    if not 0 < limit < UNIT or not 0 < ask < UNIT:
        raise ValueError("invalid cap or ask")
    if ask > limit:
        return 0, 0
    cost = ask + fee(ask, bps, quantum)
    return cost, int(won) * UNIT - cost


def net_bounds(through, touches):
    """Assume every strict crossing fills. Unknown touches can fill selectively."""
    baseline = sum(through)
    return (
        baseline + sum(min(0, p) for p in touches),
        baseline + sum(max(0, p) for p in touches),
    )
