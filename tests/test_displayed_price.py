"""Unit-level and end-to-end checks of the pre-specified priority comparisons."""

import gzip
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from study.stage_itch import (
    compile_program,
    stage,
    selected_hash,
    ROOT,
    inventory,
    validate_receipt,
)
from study.price_reference import collect
from study.price_panels import fold
from study.price_check import check_scores

OPEN = 34500
NS = 10**9


def packet(type_code, timestamp, fields, loc=1):
    body = (
        type_code.encode()
        + struct.pack(">HH", loc, 0)
        + timestamp.to_bytes(6, "big")
        + fields
    )
    return len(body).to_bytes(2, "big") + body


class Fixture:
    def __init__(self):
        self.base = OPEN * NS
        self.sym = b"AAPL    "
        self.rows = [
            packet("S", 0, b"O", 0),
            packet("R", 10, self.sym + b"Q " + struct.pack(">I", 100) + bytes(14)),
            packet("H", 20, self.sym + b"T     "),
            packet("S", 34200 * NS, b"Q", 0),
        ]
        self.add(-100, 11, 10, price=10000)
        self.add(-90, 12, 100, price=10200, side=b"S")

    def add(self, offset, ref, volume, price=10000, side=b"B"):
        self.rows.append(
            packet(
                "A",
                self.base + offset,
                struct.pack(">QcI8sI", ref, side, volume, self.sym, price),
            )
        )

    def execution(self, offset, ref, size, match, px=None, printed=b"Y"):
        fields = struct.pack(">QIQ", ref, size, match)
        if px is not None:
            fields += struct.pack(">cI", printed, px)
        self.rows.append(packet("E" if px is None else "C", self.base + offset, fields))

    def delete(self, offset, ref):
        self.rows.append(packet("D", self.base + offset, struct.pack(">Q", ref)))

    def tape(self):
        end = [packet("S", 57600 * NS, b"M", 0), packet("S", 72000 * NS, b"C", 0)]
        return gzip.compress(b"".join(self.rows + end), mtime=0)


class PriceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.root = Path(cls.work.name)
        cls.exe = compile_program("price_replay", cls.root)
        cls.filter = compile_program("itch_filter", cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def run_fixture(self, tape, fail=False):
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            p = Path(folder)
            file = p / "input.gz"
            file.write_bytes(tape)
            result = subprocess.run(
                [self.exe, file, p, str(OPEN), str(OPEN + 120), "AAPL"],
                capture_output=True,
                text=True,
            )
            if fail:
                self.assertNotEqual(result.returncode, 0)
                return result.stderr
            self.assertEqual(result.returncode, 0, result.stderr)
            with patch("study.price_panels.symbols", return_value=("AAPL",)):
                return fold(p, "Nasdaq", "20191018")

    def test_price_exception_and_protected_tag(self):
        f = Fixture()
        f.add(0, 13, 3)
        f.execution(2, 13, 1, 1, 10100)
        f.delete(100, 13)
        v = self.run_fixture(f.tape())
        z = next(t for t in v["tags"] if t["different"] == "1")
        self.assertEqual((z["n"], z["hit"], z["older"], z["older_diff"]), (1, 1, 1, 1))
        self.assertEqual(
            (z["E_fn"], z["P_fn"], z["flag_P_open"], z["mixed_P_open"]), (1, 1, 1, 1)
        )
        e = v["events"][0]
        self.assertEqual(
            (e["contested"], e["bypasses"], e["strict"], e["one_cent"]), (1, 1, 1, 1)
        )
        # An opening reference is still in the queue.
        self.assertEqual(v["risk"][0]["inherited"], "1")
        self.assertEqual(e["post_pass"], 0)
        self.assertEqual(
            sum(t["n"] for t in v["exposures"] if t["design"] == "minute"), 4
        )

    def test_strict_ties_and_nonprinted_explicit_price(self):
        f = Fixture()
        f.add(10, 13, 5)
        f.execution(20, 13, 2, 1, 10100, b"N")
        f.delete(20, 11)
        f.execution(30, 13, 3, 2, 10000)
        v = self.run_fixture(f.tape())
        e = next(t for t in v["events"] if t["different"] == "1")
        self.assertEqual((e["bypasses"], e["strict"], e["printed"]), (1, 0, 0))
        a = next(t for t in v["events"] if t["different"] == "0")
        self.assertEqual((a["explicit_price"], a["one_cent"]), (1, 0))
        x = next(t for t in v["tags"] if t["different"] == "1")
        self.assertEqual((x["flag_P_open"], x["amount_forced"], x["hit"]), (0, 1, 1))

    def test_tag_withdrawal_and_marker_have_different_lives(self):
        f = Fixture()
        f.add(11, 13, 5)
        f.add(12, 14, 1)
        f.delete(20, 13)
        f.execution(21, 11, 10, 1)
        f.execution(22, 14, 1, 2)
        v = self.run_fixture(f.tape())
        tag = next(r for r in v["exposures"] if r["design"] == "tag")
        marker = next(r for r in v["exposures"] if r["design"] == "join")
        self.assertEqual((tag["n"], tag["hit"], tag["ending"]), (1, 0, "withdrawal"))
        self.assertEqual((marker["hit"], marker["ending"]), (1, "depletion"))

    def test_ordinary_bypass_and_priority_over_earlier_post_open_reference(self):
        f = Fixture()
        f.delete(1, 11)
        f.add(2, 14, 20)
        f.add(3, 15, 100)
        f.execution(3, 15, 50, 3)
        v = self.run_fixture(f.tape())
        a = v["events"][0]
        self.assertEqual(
            (a["bypasses"], a["strict"], a["post_pass"], a["explicit_price"]),
            (1, 1, 1, 0),
        )
        self.assertEqual(v["risk"][0]["inherited"], "0")

    def test_reference_rank_is_an_alternative_not_an_assumption(self):
        f = Fixture()
        # The high bit must not change the ordering of unsigned identifiers.
        f.add(5, 2**63 + 1, 5)
        f.execution(10, 2**63 + 1, 1, 18)  # both heads point to 11
        f.add(15, 3, 3)
        f.execution(20, 11, 1, 19)  # display time only
        f.execution(25, 3, 1, 20)  # reference number only
        f.execution(30, 2**63 + 1, 1, 21)  # neither
        f.delete(35, 3)
        f.execution(40, 11, 9, 22)  # both right
        events = self.run_fixture(f.tape())["events"][0]
        self.assertEqual((events["n"], events["bypasses"]), (5, 3))
        with tempfile.TemporaryDirectory(dir=self.root) as root:
            path = Path(root) / "ranks.gz"
            path.write_bytes(f.tape())
            check = collect(path, (OPEN + 60) * NS)["AAPL", 0, 1]
            for field in ["shared_miss", "display_only", "reference_only", "neither"]:
                self.assertEqual((events[field], check[field]), (1, 1))

    def test_rank_and_withdrawal_on_same_price_replacement(self):
        f = Fixture()
        f.add(5, 13, 2)
        f.rows.append(packet("U", f.base + 6, struct.pack(">QQII", 13, 4, 2, 10000)))
        f.execution(7, 4, 1, 30)
        v = self.run_fixture(f.tape())
        self.assertEqual(v["events"][0]["reference_only"], 1)
        self.assertEqual(v["symbols"][0]["one_price_replaces"], "1")
        tag = next(r for r in v["exposures"] if r["design"] == "tag")
        self.assertEqual((tag["ending"], tag["hit"]), ("withdrawal", 0))
        all_joins = next(x for x in v["sampling"] if x["selection"] == "all" and x["n"])
        self.assertEqual((all_joins["n"], all_joins["hit"]), (2, 1))

    def test_shifted_grids_partial_bins_and_all_joins(self):
        f = Fixture()
        for i, ms in enumerate((0, 250, 500, 750, 1000, 1000, 119750)):
            f.add(ms * 10**6, 100 + i, 3)
        f.execution(119750 * 10**6, 106, 2, 11, 10100)
        f.execution(119750 * 10**6, 106, 1, 12)
        v = self.run_fixture(f.tape())
        for k, n in {
            "first": 3,
            "shift250": 3,
            "shift500": 3,
            "shift750": 3,
            "all": 7,
        }.items():
            picked = [x for x in v["sampling"] if x["selection"] == k]
            self.assertEqual(sum(x["n"] for x in picked), n)
            rich = next(x for x in picked if x["different"] == "1")
            self.assertEqual((rich["n"], rich["hit"], rich["P_fn"]), (1, 1, 1))
            self.assertEqual((rich["mixed_P_fn"], rich["mixed_P_open"]), (0, 1))

    def test_a_trade_too_large_for_the_tag(self):
        f = Fixture()
        f.add(1, 13, 1)
        f.add(2, 14, 100)
        f.execution(3, 11, 4, 1, 10100)
        f.delete(4, 13)
        v = self.run_fixture(f.tape())
        t = next(x for x in v["tags"] if x["n"])
        self.assertEqual((t["mixed_P_open"], t["flag_P_open"]), (1, 1))
        for mode in ["unit_NE", "unit_NP", "unit_GE", "unit_GP", "unit_ME", "unit_MP"]:
            self.assertEqual((t[mode + "_open"], t[mode + "_fn"]), (0, 0))

    def test_record_clearance_cannot_straddle_the_last_trade(self):
        f = Fixture()
        f.add(0, 13, 5)
        f.add(1, 14, 100)
        f.execution(2, 11, 7, 1)
        # A younger order executes at display. The four-share reduction
        # straddles the original queue, so it cannot be a FIFO first fill.
        f.execution(3, 14, 4, 2)
        v = self.run_fixture(f.tape())
        t = next(x for x in v["tags"] if x["n"])
        self.assertEqual((t["mixed_P_fp"], t["unit_MP_conflict"]), (1, 1))
        self.assertEqual((t["unit_MP_open"], t["unit_MP_fp"]), (1, 0))

    def test_first_execution_includes_prehistory(self):
        f = Fixture()
        f.execution(-50, 11, 1, 1)
        f.add(1, 13, 4)
        f.execution(100, 11, 9, 2)
        f.execution(200, 13, 1, 3)
        f.execution(300, 13, 3, 4)
        v = self.run_fixture(f.tape())
        self.assertEqual(sum(x["first_exec"] for x in v["events"]), 1)
        self.assertEqual(sum(x["n"] for x in v["events"]), 3)

    def test_opening_stress_excludes_cross_timestamp_and_keeps_the_full_clock(self):
        f = Fixture()
        # Both original quotes are already visible when the cross occurs.
        stamp = f.base - 80
        f.rows.append(
            packet("Q", stamp, struct.pack(">Q8sIQc", 100, f.sym, 10000, 31, b"O"))
        )
        f.add(-80, 22, 2)  # same timestamp as the opening cross
        f.add(-50, 23, 3)
        f.add(0, 24, 7)
        f.execution(2, 23, 3, 32)
        f.delete(3, 24)
        v = self.run_fixture(f.tape())
        x = next(q for q in v["tags"] if q["n"])
        self.assertEqual((x["n"], x["hit"]), (1, 0))
        self.assertEqual((x["pre5_n"], x["pre5_hit"], x["pre5_older"]), (1, 1, 1))
        self.assertEqual((x["post5_n"], x["post5_hit"]), (1, 0))
        item = v["symbols"][0]
        self.assertEqual(
            (item["category"], item["early_eligible"], item["early_tags"]),
            ("Q", "1", "1"),
        )
        self.assertEqual(item["same_price_bypass_times"], "1")
        self.assertEqual(sum(t["n"] for t in v["exposures"] if t["design"] == "tag"), 1)

    def test_no_invented_opening_and_no_repeated_timestamp_inflation(self):
        f = Fixture()
        f.add(-50, 20, 2)
        f.add(-50, 21, 1)
        f.execution(11, 20, 1, 40)
        f.execution(12, 20, 1, 41)
        f.execution(13, 21, 1, 42)
        v = self.run_fixture(f.tape())
        self.assertEqual(v["symbols"][0]["early_eligible"], "0")
        self.assertEqual(v["symbols"][0]["same_price_bypass_times"], "1")
        self.assertEqual(v["events"][0]["bypasses"], 3)
        self.assertEqual(v["events"][0]["first_pass"], 2)

    def test_last_millisecond_and_midpoint(self):
        f = Fixture()
        f.add(20, 13, 1)
        f.execution(60 * NS + 20, 13, 1, 1, 10100)
        v = self.run_fixture(f.tape())
        t = next(x for x in v["tags"] if x["n"])
        self.assertEqual((t["traded"], t["hit"], t["different"]), (0, 0, "0"))
        val = next(x for x in v["values"] if x["n"])
        self.assertEqual((val["markable"], float(val["weight"])), (1, 100.0))

    def test_overdraw_rejected(self):
        f = Fixture()
        f.execution(8, 11, 12, 91)
        self.assertIn("invalid decrement", self.run_fixture(f.tape(), True))

    def test_broken_trade_excludes_stock_and_is_logged(self):
        f = Fixture()
        f.execution(8, 11, 2, 88)
        f.rows.append(packet("B", f.base + 500, struct.pack(">Q", 88)))
        v = self.run_fixture(f.tape())
        self.assertEqual(v["symbols"][0]["state"], "broken_trade")
        self.assertFalse(v["events"])
        self.assertFalse(v["tags"])

    def test_censored_visibility_and_break(self):
        f = Fixture()
        f.add(2, 13, 5)
        for i in range(1, 11):
            f.add(100 * i, 100 + i, 50, 10000 + i)
        x = self.run_fixture(f.tape())
        self.assertEqual(
            next(a for a in x["exposures"] if a["design"] == "tag")["ending"], "exit"
        )
        f = Fixture()
        f.add(2, 13, 5)
        f.rows.append(packet("H", f.base + 5, f.sym + b"H     "))
        z = self.run_fixture(f.tape())
        self.assertEqual(
            next(a for a in z["exposures"] if a["design"] == "tag")["ending"],
            "interrupt",
        )
        self.assertEqual(sum(r["markable"] for r in z["values"]), 0)

    def test_local_stream_stage_and_reference_reader(self):
        f = Fixture()
        f.add(5, 13, 3)
        f.execution(10, 13, 1, 4, 10100)
        f.rows.append(packet("R", f.base + 25, b"TEST    " + bytes(20), loc=22))
        f.rows.append(packet("B", f.base + 50, struct.pack(">Q", 777), loc=22))
        data = f.tape()
        mock = dict(venue="Nasdaq", date="20191018", file="fixture.gz", bytes=len(data))
        with tempfile.TemporaryDirectory(dir=self.root) as name:
            dest = Path(name)
            row = stage(mock, io.BytesIO(data), dest, self.filter)
            self.assertEqual(row["frames"] - 1, row["selected_frames"])
            file = dest / "20191018.itch.gz"
            self.assertEqual(
                selected_hash(file), (row["selected_sha256"], row["selected_bytes"])
            )
            independent = collect(file, (OPEN + 120) * NS)
            self.assertEqual(independent["AAPL", 1, 1]["bypasses"], 1)
            with self.assertRaises(FileExistsError):
                stage(mock, io.BytesIO(data), dest, self.filter)

    def test_overlapping_cohorts_against_a_direct_forward_scan(self):
        """Use an anchored one-price bid with arbitrary service, withdrawals and ties."""
        from collections import Counter
        from random import Random

        rng = Random(7520)
        f = Fixture()
        # The original 10-share bid and the ask are anchors throughout. A
        # blocked execution may go to any younger reference, including the tag.
        depth = 10
        order = {}
        events = []
        joins = []
        t = 0
        r = 99
        for j in range(1500):
            t += rng.choice((0, 1, 1_000_000, 25_000_000, 250_000_000))
            if t >= 120 * NS:
                break
            if not order or rng.random() < 0.42:
                r += 1
                size = rng.randint(1, 20)
                f.add(t, r, size)
                joins.append((j, t, r, depth, size))
                depth += size
                order[r] = size
                events.append((t, r, "add", size, depth))
                continue
            ref = rng.choice(list(order))
            typ = rng.choice(("trade", "trade", "away", "cancel"))
            size = order[ref]
            if typ == "cancel":
                f.delete(t, ref)
            else:
                size = rng.randint(1, size)
                f.execution(t, ref, size, j + 1, 10100 if typ == "away" else None)
            depth -= size
            order[ref] -= size
            if order[ref] == 0:
                del order[ref]
            events.append((t, ref, typ, size, depth))
        self.assertGreater(len(joins), 300)
        got = self.run_fixture(f.tape())
        census = {}
        chosen = set()
        for j, stamp, ref, q, size in joins:
            # Explicitly rescan the next minute, stopping at an own cancellation.
            current = q + size
            path = []
            for t, r, typ, n, after in events[j + 1 :]:
                if t >= stamp + 60 * NS or (typ == "cancel" and r == ref):
                    break
                path.append((r, typ, n, after))
                current = after
            y = any(r == ref and typ in ("trade", "away") for r, typ, _, _ in path)
            a = sum(n for _, typ, n, _ in path if typ in ("trade", "away"))
            o = sum(n for _, typ, n, _ in path if typ == "trade")
            removed = sum(n for _, typ, n, _ in path if typ != "add")

            # The lower implication is violated by a no-fill claim if the
            # remaining trades at some prefix cannot fit outside the tag.
            def scan(ordinary_only):
                to_serve = o if ordinary_only else a
                force = to_serve > q
                last = 0
                gross = 0
                for _, typ, n, after in path:
                    if typ != "add":
                        gross += n
                    if typ == "trade" or (typ == "away" and not ordinary_only):
                        to_serve -= n
                        last = gross
                    force |= to_serve > after - size
                return force, last > q or (ordinary_only and a > o)

            bounds = {
                "E": (a > q or current < size, a > 0 and removed > q),
                "P": scan(False),
                "mixed_E": (o > q or current < size, a > o or (o > 0 and removed > q)),
                "mixed_P": scan(True),
            }
            for label, ms in [
                ("first", 0),
                ("shift250", 250),
                ("shift500", 500),
                ("shift750", 750),
                ("all", None),
            ]:
                if ms is not None:
                    key = (label, (stamp - ms * 10**6) // NS)
                    if key in chosen:
                        continue
                    chosen.add(key)
                z = census.setdefault((label, int(a > o)), Counter())
                z["n"] += 1
                z["hit"] += y
                z["traded"] += a > 0
                for label2, (low, high) in bounds.items():
                    z[label2 + "_open"] += low != high
                    z[label2 + "_conflict"] += low and not high
                    z[label2 + "_fp"] += low and high and not y
                    z[label2 + "_fn"] += not low and not high and y
        self.assertEqual(len(census), 10)
        for z in got["sampling"]:
            k = z["selection"], int(z["different"])
            for key, value in census[k].items():
                self.assertEqual(z[key], value, (k, key))

    def test_exhaustive_split_allocations(self):
        exe = self.root / "exhaust"
        file = Path(__file__).resolve().with_name("model_enumeration.cpp")
        import os

        subprocess.run(
            [os.environ.get("CXX", "c++"), "-O3", "-std=c++17", file, "-o", exe],
            check=True,
        )
        text = subprocess.check_output([exe], text=True)
        self.assertIn("1184409 nonnegative paths", text)
        self.assertIn("1103623 mixed feasible", text)
        self.assertIn("11062 mixed endpoint sets", text)
        self.assertIn("883586 single-block mixed", text)
        self.assertIn("1065348 single-block unrestricted", text)

    def test_failure_counts_require_support(self):
        data = dict(n=3, traded=1, hit=1, E_open=1, E_conflict=1, E_fp=0, E_fn=1)
        with self.assertRaisesRegex(ValueError, "impossible score"):
            check_scores(data, ["E"])


class DesignRecords(unittest.TestCase):
    def test_new_design_and_followup_vintages(self):
        import hashlib

        dated = {
            "design/new_sessions.csv": "2f28219b6d1c9f894957046a74aabe4ec715df2b331985537474e279c9266772",
            "docs/price-priority-design.md": "d9d172fd6cb22c977e2a7c24d33218944159912fb189da4ef83853881d3469fb",
            "docs/mixed-service-addendum.md": "9168e9aa07d45f7980a205026cc1b2cec2bcbcebfa1fd33057ccc4da1df749f3",
            "docs/opening-priority.md": "afb09f397133bd82aca16ec389f2e8cfbb3a1fa3b4d30bc8cd9490b7d4e2ed4f",
            "docs/reference-rank.md": "94a61863aa2065623dba36eecb143dc9a47f557cb23365cf1d52314a12ff31d0",
            "docs/listing-check.md": "c182dcd9b77522c31b05a831110739056036872ed656e6891ed6092632633d1d",
        }
        for name, digest in dated.items():
            self.assertEqual(
                hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest, name
            )
        self.assertEqual(len(inventory()), 14)
        self.assertEqual(
            sum(int(r["bytes"]) for r in inventory().values()), 126564082838
        )

    def test_source_validation_fails_closed(self):
        spec = inventory()["20191018"]
        r = dict(
            venue="Nasdaq",
            date=spec["date"],
            archive=spec["file"],
            source_bytes=int(spec["bytes"]),
            source_sha256="0" * 64,
            selected_sha256="1" * 64,
            open_markers=1,
            close_markers=1,
            end_markers=1,
            selected_frames=5,
            frames=10,
            selected_bytes=150,
        )
        validate_receipt(r, spec)
        for key, value in [
            ("open_markers", 0),
            ("end_markers", 2),
            ("source_sha256", "?"),
            ("selected_frames", 11),
            ("source_bytes", 44),
            ("selected_bytes", 10),
            ("venue", "BX"),
            ("date", "20251210"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_receipt(dict(r, **{key: value}), spec)


class FlagSensitivity(unittest.TestCase):
    def test_uniform_recovery_and_worst_subset(self):
        from collections import Counter
        from itertools import combinations
        from study.price_measures import missing_flags

        # Five unflagged cases newly classified correctly. Two flagged mistakes,
        # one flagged correct decision and one flagged case reopened by the path.
        x = Counter(n=10, E_open=8, P_open=1, P_fp=2, flag_E_open=7, flag_P_open=2)
        marked = Counter(n=4, EP_wrong=2, EP_correct=1, EP_reopened=1, P_fp=2)
        for c in (1, 5, 20):
            z = missing_flags(x, marked, c)
            values = [100 - c, 100 - c, -c, c]
            full = -5 * c
            brute = next(
                k
                for k in range(5)
                if any(full + sum(items) >= 0 for items in combinations(values, k))
            )
            self.assertEqual(z["minimum_misses"], brute)
            self.assertAlmostEqual(
                z["crossing_pct"], 100 * (full + sum(values)) / sum(values)
            )
