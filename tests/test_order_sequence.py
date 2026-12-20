"""Synthetic validation of same-information rules and the native stream reader."""

import csv
import gzip
from itertools import product
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import numpy as np

from study.sequence import (
    compatible,
    witness,
    indicators,
    score,
    classified,
    Stream,
    Study,
    OPEN,
    NS,
)
from study.order_panel import compile_reader
from study.paths import before_empty


def rule(q, s, changes):
    add = np.cumsum([int(k == "a") * v for k, v in changes])
    rem = np.cumsum([int(k != "a") * v for k, v in changes])
    exe = np.cumsum([int(k == "t") * v for k, v in changes])
    book = q + s + add - rem
    return indicators(q, s, add, rem, exe, book, book[-1] if len(book) else q + s)


class Indicators(unittest.TestCase):
    def test_known_size_and_empty(self):
        z = rule(2, 2, [("c", 2), ("t", 1)])
        self.assertEqual(z["legacy"], (False, True))
        self.assertEqual(z["terminal"], (True, True))
        self.assertEqual(z["empty"], (False, True))
        self.assertEqual(z["path"], (True, True))

    def test_intermediate_information(self):
        # Both traces have Q=3, S=1, A=2, C=2 and I=2, ending at two.
        x = rule(3, 1, [("c", 2), ("a", 2), ("t", 2)])
        y = rule(3, 1, [("t", 2), ("a", 2), ("c", 2)])
        self.assertEqual(x["terminal"], y["terminal"])
        self.assertEqual(x["minimum"], y["minimum"])
        self.assertEqual(x["path"], (True, True))
        self.assertEqual(y["path"], (False, False))
        self.assertEqual(x["terminal"], (False, True))

    def test_contradiction_no_outcome_selection(self):
        z = rule(1, 1, [("t", 1), ("c", 1)])
        self.assertEqual(classified(z["path"]), (0, 1, 1))
        for truth in (0, 1):
            r = score(z, truth)
            self.assertEqual(
                (r["path_error"], r["path_unresolved"], r["path_conflict"]), (0, 1, 1)
            )

    def test_all_histories_of_short_queues(self):
        # Directly simulate individual shares with tagged quantity protected.
        # The tag may execute. Own cancellations terminate and never enter.
        def walk(q, s, queue, filled, changes):
            z = rule(q, s, changes)
            for key, pair in z.items():
                lo, hi, conf = classified(pair)
                self.assertTrue(lo <= int(filled) <= hi, (q, s, changes, key))
                self.assertFalse(conf)
            if len(changes) == 5 or not queue:
                return
            walk(q, s, queue + "B", filled, changes + [("a", 1)])
            for i, x in enumerate(queue):
                if x != "T":
                    walk(q, s, queue[:i] + queue[i + 1 :], filled, changes + [("c", 1)])
            for v in range(1, min(2, len(queue)) + 1):
                walk(q, s, queue[v:], filled or "T" in queue[:v], changes + [("t", v)])

        for q, s in product((1, 2, 3), (1, 2)):
            walk(q, s, "A" * q + "T" * s, False, [])

    def test_exact_sets_under_anonymous_share_allocations(self):
        # Enumerate every allocation of tiny histories, including splits of
        # a cancellation across the two anonymous sides of the tag.
        import itertools

        def walk(q, s, level, paths, changes):
            qty = [v for _, v in changes]
            kind = [{"c": 3, "t": 4, "a": 1}[k] for k, _ in changes]
            book = q + s + np.cumsum([v if k == "a" else -v for k, v in changes])
            self.assertEqual(compatible(q, s, qty, kind, book), bool(paths))
            if paths:
                labels = [y for _, y in paths]
                pair = rule(q, s, changes)["path"]
                self.assertEqual(pair, (min(labels), max(labels)), (q, s, changes))
            if len(changes) == 4 or not level:
                return
            for k, v in itertools.product("act", (1, 2)):
                new = level + (v if k == "a" else -v)
                if new < 0:
                    continue
                next_paths = set()
                for queue, label in paths:
                    if k == "a":
                        next_paths.add((queue + "B" * v, label))
                    elif k == "t":
                        next_paths.add(
                            (queue[v:], label or ("T" if s else "B") in queue[:v])
                        )
                    else:
                        free = [j for j, letter in enumerate(queue) if letter != "T"]
                        for delete in itertools.combinations(free, v):
                            next_paths.add(
                                (
                                    "".join(
                                        letter
                                        for j, letter in enumerate(queue)
                                        if j not in delete
                                    ),
                                    label,
                                )
                            )
                walk(q, s, new, next_paths, changes + [(k, v)])

        for q, s in product((1, 2, 3), (0, 1, 2)):
            walk(q, s, q + s, {("A" * q + "T" * s, False)}, [])

    def test_diagnostics_do_not_relabel_an_inconsistent_path(self):
        # Earlier cancellations cannot legally eliminate the tag, even if
        # later replenishment and prints make the final decisions agree.
        self.assertFalse(compatible(1, 2, [2, 3, 3], [3, 1, 4], [1, 4, 1]))
        z = rule(1, 2, [("c", 2), ("a", 3), ("t", 3)])
        self.assertEqual(z["path"], (True, True))
        self.assertEqual(
            witness(3, 10, [1, 1, 1], [1, 4, 4], [12, 12, 10]), (True, True, True)
        )
        self.assertEqual(
            witness(3, None, [1, 3, 1], [1, 2, 4], [12, 8, 12]), (True, False, False)
        )
        self.assertEqual(rule(1, 0, [("c", 1)])["empty"], (False, False))

    def test_preserve_pre_depletion_credit(self):
        # Bid starts with one ahead. An add and two executions precede the
        # emptying event. A subsequent matched inferior trade is separate.
        class W:
            pass

        w = W()
        w.venue = np.array([500, 1000, 1500, 2000, 2200])
        w.delta = np.array([20000, -10000, -10000, -10000, -10000])
        w.level = np.array([4000] * 4 + [3900])
        w.trades = [(t, 4000, 10000, t * 1000) for t in (1000, 1500, 2000)] + [
            (2200, 3900, 10000, 2200000)
        ]
        obj = before_empty(
            w,
            250,
            4000,
            4000,
            10000,
            w.venue[:4],
            w.delta[:4],
            [(t, qty) for t, k, qty, _ in w.trades if k == 4000],
            False,
        )
        self.assertEqual(obj["pre_lower"], 10000)
        self.assertEqual(obj["beyond"], 1)
        w.delta[-1] = -9900
        self.assertEqual(
            before_empty(
                w, 250, 4000, 4000, 10000, w.venue[:4], w.delta[:4], [], False
            )["beyond"],
            0,
        )


def message(k, loc, ts, extra):
    payload = k.encode() + struct.pack(">HH", loc, 0) + ts.to_bytes(6, "big") + extra
    return struct.pack(">H", len(payload)) + payload


def example(path, broken=False):
    symbols = ["AAPL", "AMZN", "GOOG", "INTC", "MSFT"]
    with gzip.open(path, "wb") as f:
        f.write(message("S", 0, 0, b"O"))
        for i, s in enumerate(symbols, 1):
            ticker = s.encode().ljust(8)
            f.write(message("R", i, 1, ticker + bytes(20)))
            f.write(message("H", i, 2, ticker + b"T     "))
            for j, sign, px in [(0, b"B", 4000), (1, b"S", 4300)]:
                f.write(
                    message(
                        "A",
                        i,
                        3,
                        struct.pack(">QcI8sI", 10 * i + j, sign, 10, ticker, px),
                    )
                )
        f.write(message("S", 0, OPEN, b"Q"))
        for i, s in enumerate(symbols, 1):
            ticker = s.encode().ljust(8)
            f.write(
                message(
                    "F",
                    i,
                    OPEN + NS,
                    struct.pack(">QcI8sI", 10 * i + 2, b"B", 5, ticker, 4000) + b"MPID",
                )
            )
            f.write(message("X", i, OPEN + NS + 1, struct.pack(">QI", 10 * i, 4)))
            f.write(
                message("E", i, OPEN + NS + 2, struct.pack(">QIQ", 10 * i, 6, 10 * i))
            )
            f.write(
                message(
                    "C",
                    i,
                    OPEN + NS + 3,
                    struct.pack(">QIQcI", 10 * i + 2, 1, 10 * i + 1, b"Y", 3990),
                )
            )
            f.write(
                message(
                    "U",
                    i,
                    OPEN + NS + 4,
                    struct.pack(">QQII", 10 * i + 2, 10 * i + 3, 4, 3900),
                )
            )
            f.write(message("D", i, OPEN + NS + 5, struct.pack(">Q", 10 * i + 1)))
        if broken:
            f.write(message("B", 0, OPEN + 2 * NS, struct.pack(">Q", 10)))
        f.write(message("S", 0, 57600 * NS, b"M"))
        f.write(message("S", 0, 57601 * NS, b"C"))


class Native(unittest.TestCase):
    def test_decoder_and_stopping(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            decoder = compile_reader(path)
            source = path / "input.gz"
            example(source)
            audit = subprocess.check_output(
                [str(decoder), str(source), str(path)], text=True
            )
            for row in csv.DictReader(audit.splitlines()):
                self.assertEqual(int(row["exec_shares"]), 7)
                self.assertEqual(int(row["changed_execution_price"]), 1)
            d = Stream.itch(path / "AAPL.bin")
            self.assertEqual(list(d.kind), [0, 1, 2, 4, 4, 3, 1, 3])
            self.assertEqual(d.level[4], 4)
            measures, flow = Study(d).run()
            self.assertEqual(measures["tag", 60, "all"]["actual"], 1)
            self.assertEqual(flow["tag"]["stop_cancel"], 1)
            self.assertEqual(flow["grid"]["scheduled"], 780)
            example(source, True)
            z = subprocess.run(
                [str(decoder), str(source), str(path)], capture_output=True
            )
            self.assertNotEqual(z.returncode, 0)
            self.assertIn(b"broken execution", z.stderr)


class MatchedVenues(unittest.TestCase):
    def test_equal_date_and_equal_stock_weight_are_distinct(self):
        from study.venue import compare_venues, FIELDS

        cells = []
        for d in ("20190327", "20191030", "20191230", "20200130"):
            for venue in ("BX", "PSX_pre" if d < "20191101" else "PSX_post"):
                for ticker, n in (("A", 10), ("B", 90)):
                    base = dict.fromkeys(FIELDS, 0)
                    if ticker == "A" and venue == "PSX_pre":
                        base.update(path_conflict=1, path_unresolved=1)
                    base.update(
                        feed=venue,
                        date=d,
                        symbol=ticker,
                        n=n,
                        touch=n // 2,
                        design="tag",
                        segment="all",
                        seconds=60,
                    )
                    cells.append(base)
        rates, contrast = compare_venues(cells)
        self.assertEqual(len(rates), 12)
        z = {r["weight"]: r["difference"] for r in contrast if r["omit"] == "none"}
        self.assertEqual(z, {"day": 100, "stock_day": 500, "traded_day": 200})
        with self.assertRaisesRegex(ValueError, "unbalanced"):
            compare_venues(cells[:-1])


class LateBookEvents(unittest.TestCase):
    def test_full_exchange_interval_and_unmodified_signal(self):
        from study.bitcoin import book_rows

        entry = 2000 * NS
        received = entry + np.array([-2, 1, 244, 245, 249, 250]) * NS
        venue = entry + np.array([-3, 1, 239, 240, 241, 242]) * NS
        full = book_rows(received, venue, entry)
        old = book_rows(received, venue, entry, original_buffer=True)
        self.assertEqual(full.tolist(), [True, True, True, True, True, False])
        self.assertEqual(old.tolist(), [True, True, True, False, False, False])
        np.testing.assert_array_equal(
            received[(received <= entry) & full], received[(received <= entry) & old]
        )
