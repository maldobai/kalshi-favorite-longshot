"""Synthetic checks of the identification region against exhaustive small queues."""

from itertools import product
import unittest
from collections import Counter

from engine.orders import UNIT
from study.priority import priority_path, print_cap, pnl_bounds
from study.demo import scenarios
from study.tagged import first_share
from study.microstructure import capacity
from study.paths import admission, Window
import numpy as np


def brute_force(initial, events, prints):
    """Enumerate all compatible labels and all possible cancellations in whole lots of 0.25."""
    count = Counter(prints)
    # (ahead, remaining historical depth, credit, unmatched trades)
    states = {(initial, initial, 0, tuple(sorted(count.items())))}
    for stamp, d in events:
        after = set()
        for q, depth, credit, remaining in states:
            if d > 0:
                after.add((q, depth + d, credit, remaining))
                continue
            size = -d
            for cancels in range(size + 1):
                if cancels <= q and size - cancels <= depth - q:
                    after.add((q - cancels, depth - size, credit, remaining))
            work = dict(remaining)
            if work.get((stamp, size), 0):
                work[stamp, size] -= 1
                rest = tuple(sorted((k, v) for k, v in work.items() if v))
                after.add(
                    (
                        max(0, q - size),
                        depth - size,
                        min(4, credit + max(0, size - q)),
                        rest,
                    )
                )
        states = after
    available = [credit for _, _, credit, rem in states if not rem]
    return min(available), max(available)


class Paths(unittest.TestCase):
    def test_equal_totals_different_order(self):
        a, b, c = scenarios()
        self.assertEqual(a["recorded_cap"], b["recorded_cap"])
        self.assertEqual((a["ordered_high"], b["ordered_high"]), (1, 0))
        self.assertEqual((c["status"], c["ordered_high"]), ("exhausted", 1))

    def test_extra_ioc_demand(self):
        # One unit in the old book. Two arrive for immediate execution.
        observed = min(1, 2)
        with_probe = min(2, 2)
        self.assertEqual(print_cap(UNIT, observed * UNIT, UNIT), 0)
        self.assertEqual(with_probe - observed, 1)
        self.assertEqual(capacity(UNIT, UNIT, 0, UNIT), (UNIT, False))

    def test_nonreconciled_has_no_zero_shortcut(self):
        for kwargs in [dict(reset=True), dict(invalid=True), dict(below=True)]:
            a = priority_path(UNIT, [], [], **kwargs)
            self.assertEqual((a.lower, a.upper), (0, UNIT))
        for changes, prints in [
            ([(10, -100)], [(10, 100), (10, 100)]),
            ([(10, -200)], [(10, 100)]),
            ([(10, -100)], [(11, 100)]),
            ([(2, 500), (1, -100)], []),
        ]:
            a = priority_path(UNIT, changes, prints)
            self.assertFalse(a.identifiable)
            self.assertEqual((a.lower, a.upper), (0, UNIT))

    def test_duplicate_keys(self):
        a = priority_path(10000, [(0, 10000), (1, -6000), (1, -6000)], [(1, 6000)])
        self.assertEqual(
            (a.matched, a.ambiguous_keys, a.lower, a.upper), (1, 1, 0, 2000)
        )
        b = priority_path(10000, [(0, 10000), (1, -6000), (1, -6000)], [(1, 6000)] * 2)
        self.assertEqual((b.lower, b.upper), (2000, 2000))

    def test_exhaustive_cancellation_and_simultaneous_labels(self):
        # +1,+2,-1,-2 in lots of one quarter, two changes may share a timestamp.
        checked = 0
        for initial in (1, 2, 3):
            for sequence in product((1, 2, -1, -2), repeat=4):
                if min(initial + np.cumsum(sequence)) <= 0:
                    continue
                events = [(i // 2, d) for i, d in enumerate(sequence)]
                cuts = [(stamp, -d) for stamp, d in events if d < 0]
                for choose in product([0, 1], repeat=len(cuts)):
                    prints = [v for v, c in zip(cuts, choose) if c]
                    low, high = brute_force(initial, events, prints)
                    result = priority_path(
                        2500 * initial,
                        [(x, y * 2500) for x, y in events],
                        [(x, y * 2500) for x, y in prints],
                    )
                    self.assertEqual(
                        (result.lower, result.upper), (2500 * low, 2500 * high)
                    )
                    checked += 1
        self.assertGreater(checked, 500)

    def test_zero_cross_and_cash_grid(self):
        self.assertEqual(pnl_bounds(5000, 10000, 0, 10000, 175), (0, 4956))
        self.assertEqual(pnl_bounds(5000, 0, 10000, 10000, 175), (-5044, -5044))
        with self.assertRaises(ValueError):
            pnl_bounds(5000, 0, 1, 5000, 175)

    def test_signal_does_not_look_at_venue_future(self):
        w = Window(
            "x",
            "2026-10-01",
            "demo",
            15,
            (4000, 4200),
            {"yes": {4000: 20000}, "no": {5800: 10000}},
            0,
            175,
            np.array([10, 250, 255]),
            np.array([5000, 258000, 256000]),
            np.array([4000, 4000, 4000]),
            np.array([-1000, 500, 200]),
            [],
        )
        self.assertEqual(admission(w, 250)["yes"][4000], 19500)
        self.assertEqual(admission(w, 250, before=True)["yes"][4000], 19000)
        self.assertEqual(w.seed["yes"][4000], 20000)

    def test_tagged_formula_matches_event_by_event(self):
        # The observer's known size enters the path as an addition behind the queue.
        for initial in (1, 2, 3):
            for seq in product([-2, -1, 1, 2], repeat=4):
                if min(initial + 2 + np.cumsum(seq)) <= 0:
                    continue
                for flags in product([False, True], repeat=sum(d < 0 for d in seq)):
                    flags_iter = iter(flags)
                    executions = [next(flags_iter) if d < 0 else False for d in seq]
                    result = first_share(
                        initial, 2, np.array(seq), np.array(executions)
                    )
                    steps = [(i + 1, d * UNIT) for i, d in enumerate(seq)]
                    prints = [(k, -d) for (k, d), v in zip(steps, executions) if v]
                    bound = priority_path(
                        UNIT * initial, [(0, 2 * UNIT)] + steps, prints
                    )
                    self.assertEqual(
                        result[-2:], (bound.lower == UNIT, bound.upper == UNIT)
                    )


class Nested(unittest.TestCase):
    def test_irreversibility_and_contradiction(self):
        from study.queue_tables import intersect_horizons

        rec = dict(key="fixture", sample="demo", lead=15, lag_ms=250, side="underdog")
        group = [
            dict(rec, seconds=1, lower=500, upper=9000),
            dict(rec, seconds=2, lower=0, upper=10000),
            dict(rec, seconds=3, lower=1000, upper=8500),
        ]
        a, b, c = intersect_horizons(group)
        self.assertEqual((a["hi"], b["lo"], b["hi"], c["lo"]), (8500, 500, 8500, 1000))
        group[2].update(lower=0, upper=300)
        with self.assertRaises(ValueError):
            intersect_horizons(group)
