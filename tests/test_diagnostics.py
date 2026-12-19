"""Unit and adversarial checks using invented records and public aggregates."""

from decimal import Decimal, ROUND_CEILING
from itertools import combinations
import unittest
from unittest.mock import patch

import numpy as np

from engine.orders import Print, fee
from study.coverage import selection_effect
from study.level2 import Replay, top
from study.limits import frontier, parse_prints
from study.microstructure import (
    debit,
    queue_scenarios,
    selected_price,
    capacity,
    cash_range,
)
from study.paired import common_split, measures, resample, holm
from study.sensitivity import thresholds
from study import check


class Microstructure(unittest.TestCase):
    def test_ordered_replay(self):
        book = Replay()
        with self.assertRaises(ValueError):
            book.change("yes", 500, 100)
        snapshot = dict(
            yes_prices=[".41", ".42"],
            yes_sizes=["1", "8.23"],
            no_prices=[".55"],
            no_sizes=["2"],
        )
        book.receive(100)
        book.replace(snapshot)
        q = top(book.snapshot(100))
        self.assertEqual(q, (4200, 4500, 82300, 20000))
        self.assertEqual(selected_price(q, False), (5800, 82300))
        book.receive(98)
        self.assertEqual(book.backsteps, 1)
        with self.assertRaises(ValueError):
            book.snapshot(99)
        book.change("yes", 4200, -82300)
        self.assertEqual(top(book.snapshot(101))[0], 4100)
        self.assertEqual(book.snapshot(101)["removals"]["yes"][4200], 82300)
        with self.assertRaises(ValueError):
            book.change("yes", 4200, -1)
        with self.assertRaises(ValueError):
            book.replace(snapshot, closing=True)
        book.replace(snapshot)
        book.replace(snapshot, closing=True)
        self.assertEqual(book.resets, 1)

    def test_missing_print_history(self):
        for key, value in (
            ("cursor", "more"),
            ("complete", False),
            ("pages", 0),
            ("route", "unrecognized"),
        ):
            with self.assertRaises(ValueError):
                parse_prints(
                    dict(ticker="a", start=1, trades=[], **{key: value}), "a", 1, 10
                )

    def test_queue_clock_size_and_direction(self):
        events = [
            Print(5, 3800, False, 999),
            Print(6, 3900, True, 1000),
            Print(7, 3900, False, 1000, True),
            Print(8, 4000, False, 125),
            Print(9, 3800, False, 10),
            Print(10, 3700, False, 100),
        ]
        a, at, below, ties = queue_scenarios(events, True, 4000, 10000, 5, 10)
        self.assertEqual((at, below, ties), (12500, 1000, 1))
        self.assertEqual(a, dict(through=0, back=3500, half_ahead=8500, front=10000))
        b, _, _, _ = queue_scenarios(
            [Print(2, 7000, True, 100)], False, 3100, 500000, 1, 3
        )
        self.assertEqual(b["through"], 10000)
        self.assertEqual(b["back"], 10000)

    def test_fractional_accounting(self):
        for p in (100, 3450, 5000, 9900):
            for b in (0, 175, 700):
                self.assertEqual(debit(p, 10000, b), p + fee(p, b))
                for q in (0, 100, 900, 3200, 9900):
                    principal = Decimal(q * p) / 10000
                    raw = principal * (1 + Decimal(b * (10000 - p)) / 100000000)
                    self.assertEqual(
                        debit(p, q, b),
                        int(raw.to_integral_value(rounding=ROUND_CEILING)),
                    )

    def test_no_double_counting(self):
        self.assertEqual(capacity(50000, 10000, 0, 50000, persistent=True), (0, True))
        self.assertEqual(
            capacity(50000, 10000, 0, 54700, persistent=True), (4700, True)
        )
        self.assertEqual(capacity(50000, 10000, 0, 7100), (10000, False))
        self.assertEqual(cash_range(5000, 10000, 10000, 175), (0, 4956))
        self.assertEqual(cash_range(5000, 0, 10000, 175), (-5044, 0))

    def test_extrema_match_enumeration(self):
        net = [-3900, -1000, 5100, 8200]
        records = [dict(group="x", side="u", net=v, state="touch_only") for v in net]
        records.append(dict(group="x", side="u", net=500, state="through"))
        for row in frontier(records):
            attainable = [(500 + sum(g)) / 10000 for g in combinations(net, row["k"])]
            self.assertEqual(row["min_net"], min(attainable))
            self.assertEqual(row["max_net"], max(attainable))
            self.assertEqual(row["min_k_always_positive"], 3)


class Statistics(unittest.TestCase):
    def test_timing_purge_and_equality(self):
        rows = [
            dict(event=e, decision=t, settled=end)
            for e, t, end in [("a", 1, 5), ("a", 2, 10), ("b", 4, 8), ("c", 10, 20)]
        ]
        early, purge, late = common_split(rows, 10)
        self.assertEqual(
            ([r["event"] for r in early], purge, late), (["b"], 2, rows[3:])
        )

    def test_joint_returns(self):
        a = np.array(
            [
                [1, 1000, 100, -140, 300, 760, 30, 40],
                [3, -400, 10, -200, 500, 1500, 80, 90],
                [8, 200, 400, -420, 600, 5200, 10, 10],
                [7, -300, -70, 20, 700, 7000, 10, 40],
            ]
        )
        point = measures(a.sum(axis=0))
        self.assertAlmostEqual(point[1], 1180 / (100 * 19))
        self.assertAlmostEqual(point[2], 100 * (440 / 2100 + 740 / 14460))
        sims = resample(a, 32, reps=301)
        np.testing.assert_allclose(sims[:, 1], sims[:, 3] - sims[:, 4])
        np.testing.assert_allclose(sims[:, 2], sims[:, 5] - sims[:, 6])
        with self.assertRaises(ValueError):
            resample(a[:3], 1)

    def test_ranking_reversal(self):
        out = thresholds(1000, 330, 346, 702)
        self.assertLess(out["cash_parity_pct"], out["roi_parity_pct"])
        self.assertGreater(out["u_break_even_pct"], out["roi_parity_pct"])
        self.assertTrue((330 - 346) > (670 - 702))
        self.assertLess((330 - 346) / 346, (670 - 702) / 702)
        self.assertTrue(out["cash_parity_pct"] < out["hit_pct"] < out["roi_parity_pct"])

    def test_holm_reorders(self):
        np.testing.assert_allclose(
            holm([0.05, 0.01, 0.4, 0.01]), [0.10, 0.04, 0.4, 0.04]
        )

    def test_overlap_selection_shift(self):
        obs = [dict(matched=1, day=j, gap=100, unet=-100, fnet=0) for j in range(6)]
        obs.extend([dict(r, matched=0, gap=-300, unet=-400) for r in obs])
        result = selection_effect(obs)
        self.assertEqual(result["gap_shift_pp"], -2)
        self.assertEqual(result["u_shift_c_hi"], -1.5)


class PublicChecks(unittest.TestCase):
    def test_changes_to_paper_quantities_fail(self):
        for name, field, condition, value in [
            ("series", "f_roi", dict(display="Austin"), "-55"),
            ("nba", "roi_pct", dict(sample="main", leg="0", lead="30"), "55"),
            ("selection", "hold_p_one_sided", dict(group="KXNBAGAME"), "0.0000009"),
        ]:
            original = check.rows
            data = original(name)
            check.select(data, **condition)[field] = value

            def changes(label):
                return data if label == name else original(label)

            with (
                self.subTest(name=name),
                patch("study.check.rows", side_effect=changes),
                self.assertRaises(ValueError),
            ):
                check.verify()

    def test_no_paths_in_manifest(self):
        text = (check.TABLES / "inputs.json").read_text()
        self.assertNotIn("/", text)
        self.assertNotIn("ticker", text)
