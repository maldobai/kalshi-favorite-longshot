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
            source="synthetic",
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
        event=name,
        schedule_source="synthetic",
        start=ts(0),
        published=ts(-3000),
        first_observed=ts(-2200),
        tickers=[name + "-B", name + "-A"],
        decision=book(-1800),
        entry=book(-1740),
        fee_known=ts(-2100),
        fee_effective=ts(-5000),
        fee_verified=True,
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
                event=r["event"],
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
        result = evaluate(rs, labels, rule, end, attested=True)
        self.assertEqual(result["triggers"], 245)
        self.assertEqual(result["weeks"], 35)
        self.assertEqual(
            result["net_units"], (163 - 2) * 10000 + 5000 + 4800 - 244 * 4975
        )
        self.assertEqual(result["stress_units"], result["net_units"] - 24400)
        self.assertEqual(result["status"], "passes")
        for i in range(15):
            rs[str(i)].update(decision=None, entry=None, exception="halt")
        self.assertEqual(
            evaluate(rs, labels, rule, end, attested=True)["status"], "inconclusive"
        )
        labels["10"]["final"] = False
        with self.assertRaises(ValueError):
            evaluate(rs, labels, rule, end, attested=True)


class Amendment(unittest.TestCase):
    def data(self, n):
        rule = plan()
        end = time(rule["end_exclusive_utc"])
        roster = keyed([fixture(k) for k in range(n)])
        labels = {
            key: dict(
                source="synthetic",
                fixture=key,
                ticker=min(r["tickers"]),
                event=r["event"],
                final=True,
                final_at=rule["end_exclusive_utc"],
                yes_units=10000,
            )
            for key, r in roster.items()
        }
        return rule, end, roster, labels

    def test_full_chronology_control(self):
        rule, end, roster, labels = self.data(245)
        for k, v in labels.items():
            v["yes_units"] = 10000 * (int(k) % 2)
        control = evaluate(roster, labels, rule, end, attested=True)
        self.assertEqual(
            (control["status"], control["entered"], control["entered_weeks"]),
            ("does_not_pass", 245, 35),
        )
        for invalid in ("rewind", "tie", "stale"):
            for r in roster.values():
                received = {
                    "rewind": r["first_observed"],
                    "tie": r["decision"]["received"],
                    "stale": r["decision"]["asof"],
                }[invalid]
                r["entry"].update(bid=2800, ask=3000, received=received)
            with self.assertRaisesRegex(
                ValueError, "predates|conflicting|decision cutoff"
            ):
                evaluate(roster, labels, rule, end, attested=True)

    def test_three_wins_do_not_qualify(self):
        from itertools import product

        rule, end, rs, labels = self.data(210)
        for key, r in rs.items():
            if int(key) not in (0, 7, 14):
                r["entry"]["ask_size"] = 50
        for path in product((0, 1), repeat=3):
            for idx, won in zip(("0", "7", "14"), path):
                labels[idx]["yes_units"] = 10000 * won
            x = evaluate(rs, labels, rule, end, attested=True)
            self.assertEqual(
                (x["triggers"], x["weeks"], x["entered"], x["entered_weeks"]),
                (210, 30, 3, 3),
            )
            self.assertEqual(x["status"], "inconclusive")
            self.assertNotIn("p_one_sided", x)

    def test_cross_event_and_duplicate_pair(self):
        rule, end, rs, labels = self.data(210)
        r = rs["1"]
        r["tickers"][0] = "KXNBAGAME-UNRELATED-B"
        with self.assertRaises(ValueError):
            decide(r, rule)
        r["tickers"] = rs["0"]["tickers"]
        r["event"] = rs["0"]["event"]
        with self.assertRaisesRegex(ValueError, "repeated"):
            evaluate(rs, labels, rule, end, attested=True)

    def test_attestation_stale_and_zero_depth(self):
        rule, end, rs, labels = self.data(210)
        self.assertEqual(evaluate(rs, labels, rule, end)["status"], "inconclusive")
        r = rs["0"]
        r["decision"]["bid_size"] = 0
        with self.assertRaises(ValueError):
            decide(r, rule)
        r["decision"]["bid_size"] = 1
        r["decision"]["received"] = r["published"]
        with self.assertRaises(ValueError):
            decide(r, rule)

    def test_independent_roster(self):
        import hashlib
        import json
        from study.prospective import DIGEST, reconcile

        rule, end, rs, labels = self.data(2)
        raw = json.dumps(list(rs.values())).encode()
        inv = dict(
            sha256=hashlib.sha256(raw).hexdigest(),
            protocol_sha256=DIGEST,
            source="independent",
            sealed_at=rule["end_exclusive_utc"],
            fixtures=list(rs.values()),
            coverage_from_start=True,
            permitted_use=True,
            chronology_verified=True,
            no_interim_analysis=True,
            outcome_free_roster=True,
            weekly_independence_supported=True,
        )
        self.assertTrue(reconcile(raw, inv, rule, end)[1])
        inv["coverage_from_start"] = False
        self.assertFalse(reconcile(raw, inv, rule, end)[1])
        inv["fixtures"][1]["event"] = "KXNBAGAME-OTHER"
        with self.assertRaises(ValueError):
            reconcile(raw, inv, rule, end)

    def test_exposure_concentration(self):
        rule, end, rs, labels = self.data(245)
        # Move 90 entries into week one while retaining at least 30 active weeks.
        first = rs["0"]
        for key in list(rs)[:90]:
            r = rs[key]
            r.update(
                {
                    field: first[field]
                    for field in (
                        "start",
                        "first_observed",
                        "published",
                        "fee_known",
                        "fee_effective",
                    )
                }
            )
            for point in ("decision", "entry"):
                r[point].update(
                    received=first[point]["received"], asof=first[point]["asof"]
                )
        # Fill the tail with weekly observations to reach over 30 occupied weeks.
        for i in range(245, 345):
            r = fixture(i)
            rs[str(i)] = r
            labels[str(i)] = dict(
                labels["0"], ticker=min(r["tickers"]), event=r["event"], fixture=str(i)
            )
        result = evaluate(rs, labels, rule, end, attested=True)
        self.assertGreaterEqual(result["entered_weeks"], 30)
        self.assertGreater(result["max_entry_share"], 0.1)
        self.assertEqual(result["status"], "inconclusive")

    def test_conditional_e_value_unequal_null_means(self):
        from study.prospective import evidence
        from fractions import Fraction
        from itertools import product
        from math import prod

        # Expected total is zero with deliberately heterogeneous block means.
        for probs in [(2, 2, 2, 2), (1, 3, 1, 3), (0, 0, 4, 4)]:
            expected = Fraction(0)
            for path in product((0, 1), repeat=4):
                prob = prod(Fraction(p if x else 4 - p, 4) for p, x in zip(probs, path))
                expected += prob * evidence([2 * x - 1 for x in path], [1] * 4, plan())
            self.assertLessEqual(expected, 1)


class QuoteTransitions(unittest.TestCase):
    """A fresh assertion on one snapshot cannot legitimize regression between snapshots."""

    def test_no_retrograde_entry(self):
        r = fixture()
        r["entry"].update(bid=2800, ask=3000, received=r["first_observed"])
        with self.assertRaisesRegex(ValueError, "predates"):
            decide(r, plan())
        r["entry"]["received"] = r["decision"]["received"]
        with self.assertRaisesRegex(ValueError, "conflicting"):
            decide(r, plan())
        r["decision"]["seq"] = 5
        r["entry"]["seq"] = 6
        with self.assertRaisesRegex(ValueError, "decision cutoff"):
            decide(r, plan())
        r["entry"]["received"] = r["decision"]["asof"]
        with self.assertRaisesRegex(ValueError, "decision cutoff"):
            decide(r, plan())
        r["entry"]["received"] = r["entry"]["asof"]
        self.assertEqual(decide(r, plan())[-1], 3147)

    def test_carry_forward_and_sequence(self):
        r = fixture()
        r["entry"]["received"] = r["decision"]["received"]
        self.assertEqual(decide(r, plan())[0], "entered")
        r["decision"].update(seq=5)
        r["entry"].update(seq=4)
        with self.assertRaisesRegex(ValueError, "sequence"):
            decide(r, plan())
        r["entry"].update(seq=5, bid_size=1)
        with self.assertRaisesRegex(ValueError, "sequence"):
            decide(r, plan())

    def test_source_change_needs_resync(self):
        r = fixture()
        r["entry"].update(session="new", source="replacement")
        with self.assertRaisesRegex(ValueError, "source/session"):
            decide(r, plan())
        r["entry"].update(
            resync_verified=True,
            resync_at=r["entry"]["received"],
            resync_source="verified",
        )
        self.assertEqual(decide(r, plan())[0], "entered")
        r["entry"]["resync_at"] = r["decision"]["received"]
        with self.assertRaisesRegex(ValueError, "source/session"):
            decide(r, plan())
