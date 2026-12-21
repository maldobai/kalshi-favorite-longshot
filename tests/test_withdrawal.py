"""Synthetic sources with known answers. No market histories needed."""

import gzip
import hashlib
import io
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from study.stage_itch import ROOT, compile_program, read, stage
from study.withdrawal_data import jobs
from study.withdrawal_panel import certificates
from study.withdrawal_reference import Tracker
from study.withdrawal_summary import bp, fraction

NS = 10**9
START = 34500 * NS
STOCK = b"AAPL    "


def packet(k, t, payload, loc=1):
    msg = k.encode() + struct.pack(">HH", loc, 0) + int(t).to_bytes(6, "big") + payload
    return len(msg).to_bytes(2, "big") + msg


class Tape:
    def __init__(self, ahead=1):
        self.records = [
            packet("S", 1, b"O", 0),
            packet(
                "R", 3, STOCK + b"QN" + struct.pack(">I", 100) + b"NCZ P" + bytes(9)
            ),
            packet("H", 6, STOCK + b"T     "),
            packet("S", 34200 * NS, b"Q", 0),
        ]
        self.add(-10, 10, ahead)
        self.add(-8, 11, 100, 10200, b"S")

    def add(self, dt, ref, qty, px=10000, side=b"B"):
        self.records.append(
            packet("A", START + dt, struct.pack(">QcI8sI", ref, side, qty, STOCK, px))
        )

    def trade(self, dt, ref, qty, price=None):
        data = struct.pack(">QIQ", ref, qty, len(self.records))
        if price:
            data += struct.pack(">cI", b"Y", price)
        self.records.append(packet("C" if price else "E", START + dt, data))

    def replace(self, dt, ref, next_id, qty, px=10000):
        self.records.append(
            packet("U", START + dt, struct.pack(">QQII", ref, next_id, qty, px))
        )

    def remove(self, dt, ref, qty=None):
        d = struct.pack(">Q", ref)
        if qty:
            d += struct.pack(">I", qty)
        self.records.append(packet("X" if qty else "D", START + dt, d))

    def source(self):
        return gzip.compress(
            b"".join(
                self.records
                + [packet("S", 57600 * NS, b"M", 0), packet("S", 64000 * NS, b"C", 0)]
            ),
            mtime=0,
        )


def single(records, **fields):
    m = [r for r in records if all(r[k] == str(v) for k, v in fields.items())]
    if len(m) != 1:
        raise AssertionError((fields, len(m)))
    return {k: int(x) if x.lstrip("-").isdigit() else x for k, x in m[0].items()}


def cell(run, info="hidden", service="free", sample="primary"):
    return single(run["estimates"], sample=sample, info=info, service=service)


def span(run, *args, **kwargs):
    a = cell(run, *args, **kwargs)
    return a["low"], a["high"]


class QuoteAudit(unittest.TestCase):
    def test_price_side_walk(self):
        from study.withdrawal_quotes import side

        depth = {100: 120, 102: 30, 103: 80}
        self.assertEqual(side([100, 102, 103], depth, 100), (103, 100, 102))
        self.assertEqual(
            side([-103, -102, -100], {-103: 20, -102: 40, -100: 45}, 100), (100, 0, 103)
        )
        self.assertEqual(side([], {}, 100), (0, 0, 0))

    def test_same_timestamp_and_no_quote(self):
        from study.withdrawal_quotes import Quotes, OBS

        q = Quotes()
        for record in (
            "3,1,AAPL,10,1,Q,C,100,19.00,0,0,N,.0001,1",
            "140,2,09:34:59.999999999,AAPL,1,1.11,100,1.09,100,R, ",
            "140,3,09:35:00.000000000,AAPL,2,1.13,100,1.10,100,R, ",
            "140,4,09:36:00.500000000,AAPL,3,0,0,1.11,100,R, ",
        ):
            q.add(record.split(","))
        q.finish()
        self.assertEqual(len(q.values["AAPL"]), OBS)
        self.assertEqual(
            q.values["AAPL"][:3], [(10900, 11100), (11000, 11300), (11100, 0)]
        )

    def test_separate_quote_sequences(self):
        from study.withdrawal_quotes import Quotes

        q = Quotes()
        q.add("3,1,AAPL,10,1,Q,C,100,19.00,0,0,N,.0001,1".split(","))
        with self.assertRaisesRegex(ValueError, "sequence"):
            q.add("140,4,09:36:00.500000000,AAPL,3,0,0,1.11,100,R, ".split(","))

    def test_quote_source_ledger(self):
        from study.withdrawal_quotes import sources

        rows = [s for j in jobs() if j.family == "july" for s in sources(j)]
        self.assertEqual(len({s["file"] for s in rows}), 40)
        self.assertEqual(sum(int(s["bytes"]) for s in rows), 7419051139)


class Reconstruction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.exe = compile_program("withdrawal_replay", cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_tape(self, data, form="itch", fail=False, clock=60):
        if form == "itch":
            data = data.source()
        with tempfile.TemporaryDirectory(dir=self.root) as td:
            p = Path(td)
            stream = p / "test.gz"
            stream.write_bytes(data)
            cmd = [
                self.exe,
                "--horizon-seconds",
                str(clock),
                form,
                p,
                "57300",
                "1",
                stream,
                "AAPL",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if fail:
                self.assertNotEqual(r.returncode, 0)
                return r.stderr
            self.assertEqual(r.returncode, 0, r.stderr)
            return {f.stem: read(f) for f in p.glob("*.csv")}

    def test_same_anonymous_history_opposite_outcomes(self):
        for cancel_tag in (False, True):
            f = Tape()
            f.add(0, 12, 1)
            f.remove(10, 12 if cancel_tag else 10)
            f.trade(11, 10 if cancel_tag else 12, 1)
            z = self.run_tape(f)
            truth = int(not cancel_tag)
            self.assertEqual(cell(z)["hits"], truth)
            for mode in ("free", "mixed"):
                self.assertEqual(span(z, "hidden", mode), (0, 1))
                for why in ("status", "one_s", "exact", "balance"):
                    self.assertEqual(span(z, why, mode), (truth, truth))

    def test_clock_bins_distinguish_two_possible_withdrawals(self):
        f = Tape()
        f.add(900_000_000, 12, 2)
        f.remove(1_880_000_000, 10)
        f.trade(1_920_000_000, 12, 1)
        f.remove(1_950_000_000, 12)
        z = self.run_tape(f)
        self.assertEqual(span(z, "status"), (0, 1))
        self.assertEqual(span(z, "wall_s"), (0, 1))
        self.assertEqual(span(z, "one_s"), (1, 1))
        self.assertEqual(span(z, "balance"), (1, 1))
        self.assertEqual(cell(z)["filled"], 1)

    def test_equal_timestamp_native_order(self):
        f = Tape()
        f.add(0, 12, 2)
        f.remove(5, 10)
        f.trade(5, 12, 1)
        f.remove(5, 12)
        z = self.run_tape(f)
        self.assertEqual(span(z, "ms1"), (0, 1))
        self.assertEqual(span(z, "exact"), (1, 1))

    def test_a_single_bit_can_replace_an_exact_clock(self):
        t = Tape(1)
        t.add(0, 21, 3)
        t.remove(1, 10)
        t.trade(2, 21, 2)
        t.remove(3, 21)
        out = self.run_tape(t)
        # The two feasible first withdrawals imply zero or two shares,
        # even though they fall in the same time bin.
        self.assertEqual(span(out, "one_s"), (0, 2))
        self.assertEqual(span(out, "split"), (2, 2))
        self.assertEqual(span(out, "exact"), (2, 2))
        self.assertEqual(single(out["endings"], ending="retired")["bits_one"], 1)

    def test_tied_timestamp_cut_is_less_informative(self):
        t = Tape(1)
        t.add(0, 21, 3)
        t.remove(1, 10)
        t.trade(1, 21, 2)
        t.remove(1, 21)
        out = self.run_tape(t)
        for rule in ("stamp_cut", "second_cut", "adjacent", "one_s"):
            self.assertEqual(span(out, rule), (0, 2))
        for rule in ("first_trade", "split"):
            self.assertEqual(span(out, rule), (2, 2))

    def test_tolerance_can_reopen_the_first_fill(self):
        t = Tape(1)
        t.add(0, 21, 3)
        t.remove(NS - 1, 10)
        t.trade(NS, 21, 2)
        t.remove(NS + 2, 21)
        out = self.run_tape(t)
        for rule in ("first_trade", "split", "second_cut", "one_s"):
            self.assertEqual(span(out, rule), (2, 2))
        self.assertEqual(span(out, "adjacent"), (0, 2))

    def test_both_single_reply_events(self):
        for traded in (True, False):
            t = Tape(1)
            t.add(0, 21, 3)
            if traded:
                t.trade(20, 21, 1)
            t.remove(35, 21)
            out = self.run_tape(t)
            for rule in ("first_trade", "second_cut", "stamp_cut", "adjacent", "split"):
                self.assertEqual(span(out, rule), span(out, "exact"))

    def test_trade_too_large_to_belong_to_tag(self):
        t = Tape(100)
        t.add(1, 21, 25)
        t.trade(2, 10, 100)
        out = self.run_tape(t)
        self.assertEqual(span(out), (0, 25))
        self.assertEqual(span(out, "hidden", "whole"), (0, 0))

    def test_tagged_execution_needs_matching_subset_of_reports(self):
        t = Tape(64)
        t.add(1, 21, 100)
        t.trade(2, 10, 64)
        t.trade(3, 21, 63)
        t.remove(4, 21)
        out = self.run_tape(t)
        self.assertEqual(span(out, "hidden", "whole"), (63, 63))
        # Before any cancellation the remaining depth is only 37.
        self.assertEqual(span(out, "hidden"), (63, 100))

    def test_ambiguous_partial_reduction_must_have_viable_suffix(self):
        # If the first cancellation were the tag's, its residual of two
        # would not fit into the later empty book without splitting
        # the three-share trade. Only the actual allocation remains.
        t = Tape(1)
        t.add(1, 21, 3)
        t.remove(2, 10, 1)
        t.trade(3, 21, 3)
        out = self.run_tape(t)
        self.assertEqual(span(out, "hidden", "whole"), (3, 3))
        self.assertEqual(span(out, "hidden"), (0, 3))

    def test_whole_retirement_and_partial_cancel_differ(self):
        for partial in (True, False):
            f = Tape(5)
            f.add(1, 12, 3)
            f.trade(2, 12, 1, 10100)
            f.remove(3, 12, 1 if partial else None)
            if partial:
                f.trade(4, 12, 1)
            z = self.run_tape(f)
            self.assertEqual(cell(z)["filled"], 1)
            self.assertEqual(span(z, "balance"), (0, 1) if partial else (1, 1))
            self.assertEqual(span(z, "exact", "mixed"), (0, 1))

    def test_sized_execution_cannot_be_the_tag(self):
        f = Tape(50)
        f.add(0, 12, 1)
        f.trade(1, 10, 10, 10100)
        f.remove(2, 12)
        z = self.run_tape(f)
        self.assertEqual(span(z, "hidden"), (0, 1))
        self.assertEqual(span(z, "sized_hidden"), (0, 0))

    def test_round_lot_mark_reuses_same_order(self):
        t = Tape(100)
        t.add(0, 21, 100)
        t.trade(1, 21, 100)
        # An odd lot improves the best bid, while the original price
        # still carries enough shares to supply the full lot.
        t.add(2, 22, 9, 10100)
        out = self.run_tape(t)
        y = single(out["benchmarks"], quote="all", info="one_s")
        z = single(out["benchmarks"], quote="cumulative", info="one_s")
        self.assertEqual((y["n"], y["marked"], z["marked"]), (1, 1, 1))
        self.assertEqual(y["same_mid"], 0)
        self.assertEqual(y["actual"], 30000)
        self.assertEqual(z["actual"], 20000)
        self.assertEqual(z["filled"], 100)

    def test_no_cumulative_side_keeps_main_result(self):
        t = Tape(1)
        t.add(0, 21, 3)
        out = self.run_tape(t)
        self.assertEqual(cell(out)["marked"], 1)
        for k in ("all", "cumulative"):
            x = single(out["benchmarks"], quote=k, info="one_s")
            self.assertEqual((x["n"], x["marked"], x["notional"]), (1, 0, 0))

    def test_wrong_priority_is_counted(self):
        f = Tape(5)
        f.add(1, 12, 2)
        f.trade(2, 12, 1)
        f.remove(3, 12)
        z = self.run_tape(f)
        self.assertEqual(cell(z, "hidden")["wrong_qty"], 0)
        self.assertEqual(cell(z, "hidden", "mixed")["fn"], 1)
        self.assertEqual(cell(z, "balance", "mixed")["invalid"], 1)
        self.assertEqual(span(z, "balance", "mixed"), (0, 2))

    def test_same_price_replacement_and_reselection(self):
        f = Tape(100)
        f.add(-1, 14, 50)
        f.replace(0, 14, 15, 40)
        f.add(100, 16, 20)
        z = self.run_tape(f)
        self.assertEqual(cell(z)["shares"], 20)
        self.assertEqual(cell(z, sample="legacy")["shares"], 40)
        self.assertEqual(single(z["stocks"], symbol="AAPL")["old_nonrise"], 1)

    def test_temporary_best_price_is_not_a_join(self):
        f = Tape()
        f.add(-1, 14, 5, 10100)
        f.replace(1, 14, 15, 5)
        f.add(2, 16, 7)
        z = self.run_tape(f)
        self.assertEqual(cell(z, sample="legacy")["shares"], 5)
        self.assertEqual(cell(z)["shares"], 7)
        self.assertEqual(single(z["stocks"], symbol="AAPL")["old_temporary"], 1)

    def test_legitimate_replacement_to_existing_best(self):
        f = Tape()
        f.add(-1, 14, 2, 9900)
        f.replace(0, 14, 15, 3)
        f.add(1, 17, 2)
        z = self.run_tape(f)
        self.assertEqual(cell(z)["shares"], 3)
        self.assertEqual(cell(z, sample="adds")["shares"], 2)

    def test_uniform_clock_and_no_lookahead_mark(self):
        f = Tape(10)
        f.add(0, 12, 4)
        f.trade(5, 12, 1, 10100)
        f.add(60 * NS, 13, 5, 10150, b"S")
        f.trade(60 * NS, 12, 1, 10100)
        z = self.run_tape(f)
        a = cell(z)
        self.assertEqual(
            (a["marked"], a["filled"], a["actual"], a["execution"]), (1, 1, 200, 0)
        )
        self.assertEqual(
            (a["low"], a["high"], a["price_left"], a["price_right"]), (0, 1, 0, 200)
        )
        self.assertEqual((a["left"], a["right"], a["credit_right"]), (0, 200, 260))
        self.assertEqual(bp(a["actual"], a["notional"]), 25.0)

    def test_negative_sign_reversed_bounds(self):
        f = Tape(10)
        f.add(0, 12, 4)
        f.trade(1, 12, 1, 10100)
        f.remove(3, 12)
        f.remove(5, 10)
        f.remove(6, 11)
        f.add(7, 13, 10, 9700)
        f.add(8, 14, 20, 9900, b"S")
        z = self.run_tape(f)
        x = cell(z)
        self.assertEqual(
            (x["left"], x["right"], x["actual"], x["execution"]), (-400, 0, -400, -600)
        )
        self.assertEqual((x["price_left"], x["price_right"]), (-600, 0))

    def test_sell_sign_and_cost(self):
        f = Tape()
        f.add(0, 15, 3, 10200, b"S")
        f.trade(15, 15, 2, 10100)
        f.remove(25, 15)
        x = cell(self.run_tape(f), "balance")
        self.assertEqual(
            (x["low"], x["high"], x["actual"], x["execution"]), (2, 2, 400, 0)
        )

    def test_one_second_report_falls_to_status(self):
        f = Tape(7)
        f.add(0, 12, 10)
        f.trade(NS - 1, 12, 3)
        f.remove(NS, 12)
        x = self.run_tape(f, clock=1)
        self.assertEqual(cell(x)["filled"], 3)
        self.assertEqual(span(x, "one_s"), span(x, "status"))
        self.assertEqual(single(x["endings"], symbol="AAPL")["ending"], "full")

    def test_refractory_cohort_uses_both_sides(self):
        f = Tape()
        f.add(0, 12, 3)
        f.add(NS, 13, 4, 10200, b"S")
        f.add(60 * NS, 14, 2)
        z = self.run_tape(f)
        self.assertEqual(cell(z)["n"], 3)
        self.assertEqual(
            (cell(z, sample="spaced")["n"], cell(z, sample="spaced")["shares"]), (2, 5)
        )

    def test_spot_check_receipt_information_and_queue_priority(self):
        f = Tape(1)
        f.add(2, 3, 2)
        f.trade(4, 3, 1)
        f.trade(4, 3, 1)
        z = self.run_tape(f)
        d = single(z["direct"], period=1, different=0, contested=1)
        self.assertEqual(
            (d["n"], d["first"], d["age"], d["rank"], d["strict"]), (2, 1, 2, 0, 2)
        )

    def test_exit_and_interrupt(self):
        f = Tape()
        f.add(0, 12, 3)
        for i in range(1, 11):
            f.add(i, 30 + i, 2, 10000 + i)
        f.records.append(packet("H", START + 110, STOCK + b"H     "))
        z = self.run_tape(f)
        self.assertEqual(single(z["endings"], symbol="AAPL")["ending"], "exit")
        self.assertEqual(cell(z)["marked"], 0)

    def test_size_overrun_rejected(self):
        f = Tape()
        f.trade(0, 10, 5)
        self.assertIn("bad_size", self.run_tape(f, fail=True))

    def test_broken_execution_quarantined(self):
        f = Tape()
        f.add(1, 12, 2)
        match_id = len(f.records)
        f.trade(2, 10, 1)
        f.records.append(packet("B", START + 10, struct.pack(">Q", match_id)))
        z = self.run_tape(f)
        self.assertEqual(z["stocks"][0]["state"], "trade_break")
        self.assertEqual(z["estimates"], [])

    def test_budget_ceiling_and_full_recovery(self):
        f = Tape()
        f.add(0, 12, 2)
        f.remove(5, 10)
        f.trade(10, 12, 1)
        x = self.run_tape(f)
        start = single(x["requests"], pct=0)
        end = single(x["requests"], pct=100)
        self.assertEqual(start["uncertain"], 1)
        self.assertEqual(end["requested"], 1)
        self.assertEqual(start["largest_width"], start["unlinked_width"])
        self.assertEqual(end["largest_width"], end["one_s_width"])

    def test_taq_reader_and_gap(self):
        for broken in (False, True):
            seq = 6 if broken else 5
            raw = [
                "3,1,AAPL,10,1,Q,C,100,19.00,0,0,N,.0001,1",
                "34,3,09:30:00.000000000,AAPL,1,O,~,,,,,,~,O",
                "100,4,09:31:00.000000001,AAPL,2,11,1.00,10,B,~,0",
                "100,5,09:31:00.000000001,AAPL,3,12,1.02,10,S,~,0",
                "100,6,09:35:00.000000000,AAPL,4,13,1.00,2,B,~,0",
                f"103,7,09:35:00.500000000,AAPL,{seq},13,1,1.01,1,1,0,@,~,~,I",
                "102,8,09:35:01.000000000,AAPL,6,13,0",
            ]
            z = self.run_tape(
                gzip.compress(("\n".join(raw) + "\n").encode(), mtime=0), "taq"
            )
            if broken:
                self.assertEqual(z["stocks"][0]["state"], "sequence_gap")
                self.assertEqual(z["estimates"], [])
            else:
                self.assertEqual(cell(z)["filled"], 1)
                self.assertEqual(span(z, "balance"), (1, 1))
                self.assertEqual(cell(z)["execution"], 0)

    def test_missing_trade_condition_is_not_a_continuous_execution(self):
        data = [
            "3,1,AAPL,10,1,Q,C,100,19.00,0,0,N,.0001,1",
            "34,2,09:30:00.000000000,AAPL,1,O,~,,,,,,~,O",
            "100,3,09:31:00.000000001,AAPL,2,11,1.00,10,B,~,0",
            "103,4,09:35:00.500000000,AAPL,3,11,1,1.01,1,1",
        ]
        raw = gzip.compress(("\n".join(data) + "\n").encode(), mtime=0)
        self.assertIn("trade_layout", self.run_tape(raw, "taq", fail=True))

    def test_staging_accepts_only_selected_symbols(self):
        with tempfile.TemporaryDirectory(dir=self.root) as td:
            p = Path(td)
            filter_program = compile_program("taq_filter", p)
            lines = [
                b"3,2,AAPL,10,1,N,C,100,74.34,0,0,N,.0001,1\n",
                b"100,55,09:35:00.000000001,MSFT,8,123,1.00,1,B,~,0\n",
            ]
            data = gzip.compress(b"".join(lines), mtime=0)
            spec = dict(
                file="test.gz",
                date="20260701",
                venue="NYSE",
                channel="1",
                bytes=len(data),
            )
            x = stage(
                spec,
                io.BytesIO(data),
                p,
                filter_program,
                roster=("AAPL",),
                channel=True,
            )
            self.assertEqual(
                (x["channel"], x["frames"], x["selected_frames"]), (1, 2, 1)
            )
            self.assertEqual(
                gzip.decompress((p / "test.taq.gz").read_bytes()), lines[0]
            )


class OtherTests(unittest.TestCase):
    def test_no_join_to_empty_ladder(self):
        t = Tracker(57300 * NS)
        t.t = START
        t.available = True
        t.change(10, 10000, 10, "I")
        t.change(11, -10200, 10, "I")
        self.assertEqual(len(t.submissions), 0)
        t.change(12, 10000, 10, "I")
        self.assertEqual(len(t.submissions), 1)

    def test_allocation_enumeration(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "enumerate"
            subprocess.run(
                [
                    os.environ.get("CXX", "c++"),
                    "-std=c++17",
                    "-O3",
                    ROOT / "tests/withdrawal_oracle.cpp",
                    "-o",
                    exe,
                ],
                check=True,
            )
            raw = subprocess.check_output([exe], text=True)
            self.assertIn("binary disclosure 7666 lists, 201938 partitions", raw)
            self.assertIn("one recipient 327340 reports", raw)
            self.assertIn("1005016 reports, 8592 totals", raw)
            self.assertIn("420519 reports, 3489 totals", raw)

    def test_contract_and_frame_roster(self):
        a = list(jobs())
        self.assertEqual(len({j.key for j in a}), 46)
        self.assertEqual(sum(len(j.sources) for j in a), 82)
        self.assertEqual(
            sum(
                int(s["bytes"])
                for j in a
                if j.family in ("matched", "month_day")
                for s in j.sources
            ),
            64450544631,
        )
        self.assertEqual(
            sum(int(s["bytes"]) for j in a if j.family == "july" for s in j.sources),
            15424212745,
        )
        for j in a:
            if j.family in ("july", "matched", "month_day"):
                self.assertEqual(len(set(j.roster)), 96)

    def test_dated_records(self):
        frozen = {
            "docs/withdrawal-design.md": "cec6fed20679683a0509347f3afa428d011d310790e90f65b4794c8374251643",
            "docs/withdrawal-interpretation.md": "c554aa6f63819251f405374ce3f7fd81fbe88a29d511be7432af6a6a2eceb5a5",
            "docs/withdrawal-venue.md": "56eb47a59cea4135fdcb43db1aa0a2dbe77e12406246f7f125182f0f1379945a",
            "design/withdrawal_sessions.csv": "16a0e5bafcd3d7001273ecef24ddde46b5aef12c495fb9bcbd0a540035354110",
            "design/validation_channels.csv": "6dee1eeaa566b9462cbdbd3de74bc8b83f65d2b8ccae4697956ac8ad7619cb9c",
        }
        for name, h in frozen.items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), h)

    def test_recorded_algorithm_snapshot(self):
        note = (ROOT / "docs/withdrawal-sensitivity.md").read_text()
        for name in ("withdrawal", "withdrawal_disclosure", "withdrawal_individual"):
            digest = hashlib.sha256(
                (ROOT / "study" / (name + ".hpp")).read_bytes()
            ).hexdigest()
            self.assertIn(digest, note, name)

    def test_sign_endpoints_and_empty_denominator(self):
        x = dict(
            marked=1,
            left=0,
            right=10,
            actual=1,
            credit_left=1,
            credit_right=11,
            marked_filled=0,
            execution=1,
            price_left=-1,
            price_right=0,
        )
        scores = dict(certificates(x))
        self.assertEqual(scores["display"]["undecided"], 1)
        self.assertEqual(scores["price"]["missed"], 1)
        self.assertEqual(scores["credit"]["plus"], 1)
        self.assertIsNone(fraction(10, 10, 10))
        self.assertEqual(fraction(5, 3, 1), 50)
