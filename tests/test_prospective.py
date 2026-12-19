"""Protocol tests use synthetic fixtures and never read future outcomes."""

import unittest
from datetime import datetime, UTC
from study.prospective import decide, evaluate, keyed, plan, time


def fixture(index=0):
    rule = plan()
    start = time(rule["first_scheduled_start_utc"]) + 86400 + index * 86400

    def ts(delta):
        return datetime.fromtimestamp(start + delta, UTC).isoformat()

    name = f"KXNBAGAME-X{index}"

    def book(delta):
        return dict(
            ticker=name + "-A",
            bid=4600,
            ask=4800,
            ask_size=100,
            bid_size=150,
            received=ts(delta - 0.2),
            asof=ts(delta),
            sequence_complete=True,
        )

    return dict(
        fixture=str(index),
        start=ts(0),
        published=ts(-3000),
        first_observed=ts(-2200),
        tickers=[name + "-B", name + "-A"],
        decision=book(-1800),
        entry=book(-1740),
        fee_known=ts(-2100),
        fee_source="test",
        bps=700,
        quantum=1,
    )


class Locked(unittest.TestCase):
    def test_locked_side_and_idle(self):
        r = fixture()
        rule = plan()
        r["entry"].update(bid=5300, ask=5400)
        tag, week, yes, debit = decide(r, rule)
        self.assertTrue(yes)
        self.assertEqual((tag, debit), ("entered", 5574))
        r["entry"]["ask_size"] = 99
        self.assertEqual(decide(r, rule), ("insufficient_size", week, True, 0))
        r["decision"].update(bid=5200, ask=5400)
        self.assertEqual(decide(r, rule), ("entered", week, False, 4875))
        r["entry"] = None
        self.assertEqual(decide(r, rule), ("missing_entry", week, False, 0))

    def test_exclusive_prices(self):
        r = fixture()
        for b, a in ((4400, 4600), (4900, 5100), (5400, 5600)):
            r["decision"].update(bid=b, ask=a)
            self.assertEqual(decide(r, plan())[0], "outside_band")

    def test_reject_future_or_unverified_book(self):
        r = fixture()
        r["decision"]["received"] = r["entry"]["asof"]
        with self.assertRaises(ValueError):
            decide(r, plan())
        r = fixture()
        r["entry"]["sequence_complete"] = False
        with self.assertRaises(ValueError):
            decide(r, plan())
        with self.assertRaises(ValueError):
            keyed([r, r])

    def test_no_interim_or_incomplete(self):
        rule = plan()
        end = time(rule["end_exclusive_utc"])
        with self.assertRaisesRegex(ValueError, "interim"):
            evaluate({}, {}, rule, end - 1)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            evaluate({"0": fixture()}, {}, rule, end)

    def test_scalar_refund_idle_and_coverage(self):
        rule = plan()
        end = time(rule["end_exclusive_utc"])
        rs = keyed([fixture(i) for i in range(245)])
        labels = {
            k: dict(
                ticker=min(r["tickers"]),
                final=True,
                source="synthetic",
                final_at=rule["end_exclusive_utc"],
                yes_units=10000 if int(k) % 3 else 0,
            )
            for k, r in rs.items()
        }
        rs["1"]["entry"] = None
        labels["0"]["yes_units"] = 5000
        labels["2"].pop("yes_units")
        labels["2"]["refund_units"] = 4800
        result = evaluate(rs, labels, rule, end)
        self.assertEqual(result["triggers"], 245)
        self.assertEqual(result["weeks"], 35)
        self.assertEqual(
            result["net_units"], (163 - 2) * 10000 + 5000 + 4800 - 244 * 4975
        )
        self.assertEqual(result["stress_units"], result["net_units"] - 24400)
        self.assertEqual(result["status"], "passes")
        for i in range(15):
            rs[str(i)].update(decision=None, entry=None, exception="halt")
        self.assertEqual(evaluate(rs, labels, rule, end)["status"], "inconclusive")
        labels["10"]["final"] = False
        with self.assertRaises(ValueError):
            evaluate(rs, labels, rule, end)
