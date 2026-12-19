"""Accounting and calendar logic on artificial examples only."""

import unittest
from unittest.mock import patch

import numpy as np

from study.limits import friction, parse_prints, summarize
from study.replay import bbo, frame, make_pair, rate
from study.robustness import size
from study.storage import iso
from study.summary import adjust, interval


class Analysis(unittest.TestCase):
    def test_close_formats(self):
        for attr in ("close", "close_dollars"):
            self.assertEqual(
                bbo({"yes_bid": {attr: "0.1700"}, "yes_ask": {attr: "0.1900"}}),
                (1700, 1900),
            )
        self.assertIsNone(bbo(None))
        self.assertIsNone(
            bbo({"yes_bid": {"close": "0.21"}, "yes_ask": {"close": "0.21"}})
        )

    def test_fee_override(self):
        m = dict(
            series="KXMLBGAME",
            clock=100,
            waiver=None,
            event_type="quadratic",
            event_mult=1,
        )
        with patch("study.replay.fees", return_value=(100, [(70, 50)])):
            self.assertEqual([rate(m, x) for x in [60, 75, 101]], [100, 50, 100])

    def test_blocking(self):
        a = np.arange(20)
        b = interval(a, a, 100, 300)
        c = interval(a.repeat(4), a.repeat(4), 100, 300)
        self.assertAlmostEqual(b["low"], c["low"])
        self.assertAlmostEqual(b["high"], c["high"])
        self.assertEqual(interval(a[:2], a[:2], 10)["p"], 1.0)

    def test_event_purge(self):
        rows = [
            dict(
                clock=i * 86400,
                times={"a": i * 86400},
                settle=(i + 1) * 86400 - 10,
                event=i,
            )
            for i in range(10)
        ]
        rows[4]["settle"] += 20
        rows.append(dict(rows[4], settle=4 * 86400 + 100))
        with patch("study.replay.design", return_value=(rows, {})):
            out, _, _ = frame("synthetic")
        self.assertEqual(out[4]["fold"], out[-1]["fold"])
        self.assertEqual(out[4]["fold"], "purged")
        self.assertEqual(out[5]["fold"], "validation")
        self.assertEqual(out[7]["fold"], "holdout")

    def test_price_identity(self):
        d = dict(
            series="X",
            family="Sports",
            event="e",
            ticker="test",
            clock=60,
            opened=3,
            closed=300,
            settle=400,
            fold="early",
            yes=1,
        )
        with patch("study.replay.rate", return_value=100):
            row = make_pair(d, "pre30", 60, (3800, 4100), (4300, 4600), None, 0)
        for z in friction([row]):
            self.assertAlmostEqual(
                z["edge_mid_c"] - z["movement_c"] - z["half_spread_c"] - z["fee_c"],
                z["net_c"],
            )
        self.assertEqual(row["u_ask"], 4600)
        self.assertEqual(row["f_ask"], 5700)

    def test_holm_and_monotonicity(self):
        rows = [
            dict(
                early_net=1,
                validation_net=1,
                hold_pnl=1,
                hold_events=60,
                hold_blocks=10,
                hold_ci_low_c=0.1,
                hold_net_adverse=1,
                hold_net_standard=1,
                hold_best_week=0.1,
                hold_p_one_sided=p,
            )
            for p in (0.01, 0.03, 0.03)
        ]
        adjust(rows)
        self.assertEqual([r["holm_p"] for r in rows], [0.03, 0.06, 0.06])
        self.assertEqual([r["passes"] for r in rows], [1, 0, 0])

    def test_time_and_instrument(self):
        tr = dict(
            ticker="x",
            created_time=iso(101.123456),
            trade_id="a",
            count_fp="1.23",
            yes_price_dollars=".22",
            no_price_dollars=".78",
            taker_outcome_side="yes",
            is_block_trade=False,
        )
        sample = dict(ticker="x", start=100, trades=[tr])
        self.assertEqual(parse_prints(sample, "x", 100, 4)[0].offset_us, 1123456)
        with self.assertRaises(ValueError):
            parse_prints(sample, "y", 100, 4)
        with self.assertRaises(ValueError):
            parse_prints(dict(sample, trades=[tr, tr]), "x", 100, 4)

    def test_one_dollar(self):
        self.assertEqual(size(5000, 100, 1), (1, 5175))
        self.assertEqual(size(9900, 100, 100), (1, 10000))

    def test_zero_executions(self):
        data = dict(
            group="a",
            side="favorite",
            day="day",
            state="touch_only",
            net=-3500,
            taker_net=-3800,
        )
        row = summarize([data])[0]
        self.assertIsNone(row["strict_roi_pct"])
        self.assertEqual((row["strict_pnl"], row["touch_pnl"]), (0, -0.35))


if __name__ == "__main__":
    unittest.main()
