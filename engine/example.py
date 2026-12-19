"""A fictitious two-outcome market. Run with python -m engine.example."""

from .orders import UNIT, Book, Print, capped, classify, fee, net_bounds


def demo():
    signal = Book(4900, 5100)
    entry = Book(4800, 4900)
    prints = [Print(2_000_000, 4900, False, 200), Print(3_000_000, 4800, False, 100)]
    events = classify(
        yes=True,
        limit=signal.bid,
        arrival_ask=signal.ask,
        prints=prints,
        start_us=1_000_000,
        stop_us=5_000_000,
    )
    print("Synthetic illustration. Each order is a separate counterfactual.")
    print("Evidence for a passive bid at 49 cents:", events.value)
    for name, rate in [
        ("maker, fee waived", 0),
        ("maker, illustrative fee", 175),
        ("taker, illustrative fee", 700),
    ]:
        charge = fee(signal.bid, rate)
        print(
            f"{name:25s}  cost ${(signal.bid + charge) / UNIT:.4f}  profit on a win ${(UNIT - signal.bid - charge) / UNIT:.4f}"
        )
    cost, profit = capped(entry.ask, signal.bid, True, 700, 1)
    print(
        f"Delayed cap, marketable  cost ${cost / UNIT:.4f}  profit on a win ${profit / UNIT:.4f}"
    )
    low, high = net_bounds([200], [-2500, 5500])
    print(
        f"Two ambiguous touches can move a hypothetical portfolio from -${abs(low) / UNIT:.2f} to ${high / UNIT:.2f}."
    )


if __name__ == "__main__":
    demo()
