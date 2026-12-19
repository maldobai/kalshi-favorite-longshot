"""Public regression suite. Synthetic observations only."""

import unittest
from decimal import ROUND_CEILING
from decimal import Decimal as D

from engine.orders import UNIT, Book, Evidence, Print, capped, classify, fee, net_bounds


class Mechanics(unittest.TestCase):
    def test_ask_bid_complement(self):
        b = Book(7200, 7400)
        self.assertEqual(b.side(False), Book(2600, 2800))
        self.assertEqual(b.side(False).side(False), b)
        self.assertEqual(b.ask + b.side(False).ask, UNIT + (b.ask - b.bid))
        self.assertTrue(b.favorite())
        self.assertFalse(b.side(False).favorite())
        self.assertIsNone(Book(4900, 5100).favorite())

    def test_invalid_book(self):
        for b, a in ((5500, 5000), (2100, 2100), (0, 50), (12, 10000)):
            with self.assertRaises(ValueError):
                Book(b, a)

    def test_fee_benchmarks(self):
        self.assertEqual(fee(5000, 700), 175)
        self.assertEqual(fee(5000, 175), 44)
        self.assertEqual(fee(5000, 0), 0)
        self.assertEqual(fee(2500, 700, 100, 100), 13200)
        self.assertEqual(fee(5000, 175, 100), 100)

    def test_independent_rounding(self):
        for q in (1, 100):
            for p in range(10, 10000, 10):
                for b in (0, 175, 350, 700):
                    for n in (1, 100):
                        x = D(p) / UNIT
                        exact = n * (x + D(b) / 10000 * x * (1 - x))
                        debit = exact.quantize(D(q) / UNIT, rounding=ROUND_CEILING)
                        self.assertEqual(n * p + fee(p, b, q, n), debit * UNIT)

    def test_invalid_prices_and_size(self):
        for args in [
            (0, 175),
            (10000, 700),
            (-1, 350),
            (5000, 700, 1, 0),
            (5000, 700, 123),
        ]:
            with self.assertRaises(ValueError):
                fee(*args)
        with self.assertRaises(TypeError):
            fee(0.5, 700)

    def test_marketable_limit_pays_taker(self):
        self.assertEqual(capped(5000, 5100, True, 700, 1), (5175, 4825))
        self.assertEqual(capped(5000, 4999, True, 700, 1), (0, 0))
        self.assertEqual(capped(5000, 5000, False, 700, 1), (5175, -5175))

    def test_pair_identity_after_a_flip(self):
        sig = Book(4500, 4700)
        b = Book(6300, 6700)
        self.assertNotEqual(sig.favorite(), b.favorite())
        prices = [b.side(s).ask for s in (sig.favorite(), not sig.favorite())]
        self.assertEqual(prices, [3700, 6700])
        for w in (True, False):
            pnl = sum(
                UNIT * int(i == int(w)) - p - fee(p, 700) for i, p in enumerate(prices)
            )
            self.assertEqual(pnl, b.bid - b.ask - sum(fee(p, 700) for p in prices))


class Orders(unittest.TestCase):
    def run_order(self, prints, **changes):
        kwargs = dict(
            yes=True,
            limit=4200,
            arrival_ask=4500,
            prints=prints,
            start_us=20,
            stop_us=80,
        )
        return classify(**(kwargs | changes))

    def test_same_price_is_not_through(self):
        self.assertEqual(
            self.run_order([Print(20, 4200, False, 99900)]), Evidence.TOUCH
        )

    def test_half_open_window(self):
        self.assertEqual(
            self.run_order([Print(20, 4100, False, 100)]), Evidence.THROUGH
        )
        self.assertEqual(
            self.run_order([Print(19, 4100, False, 100), Print(80, 4100, False, 100)]),
            Evidence.NONE,
        )

    def test_post_only_marketability(self):
        self.assertEqual(
            self.run_order([Print(20, 3000, False, 200)], arrival_ask=4200),
            Evidence.REJECT,
        )

    def test_block_direction_size(self):
        bad = [
            Print(50, 4100, True, 100),
            Print(50, 4100, False, 100, True),
            Print(51, 4100, False, 100, None),
            Print(52, 4100, False, 80),
            Print(53, 3900, False, 90),
        ]
        self.assertEqual(self.run_order(bad), Evidence.NONE)

    def test_opposing_no(self):
        self.assertEqual(
            self.run_order([Print(21, 5900, True, 100)], yes=False), Evidence.THROUGH
        )
        self.assertEqual(
            self.run_order([Print(21, 5800, True, 300)], yes=False), Evidence.TOUCH
        )

    def test_through_dominates_prior_touch(self):
        self.assertEqual(
            self.run_order([Print(22, 4200, False, 100), Print(23, 4100, False, 100)]),
            Evidence.THROUGH,
        )

    def test_absent_tape(self):
        with self.assertRaises(ValueError):
            self.run_order(None)
        self.assertEqual(self.run_order([]), Evidence.NONE)

    def test_unknown_queue_bounds(self):
        self.assertEqual(net_bounds([1500, -500], [500, -750, 200]), (250, 1700))
        self.assertEqual(net_bounds([], []), (0, 0))


if __name__ == "__main__":
    unittest.main()
