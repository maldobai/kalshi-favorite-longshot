"""The normalized reproduction must tolerate metadata changes, never cash changes."""

import json
from pathlib import Path
import tempfile
import unittest
from study.compare import compare, ledger_digest


class Comparison(unittest.TestCase):
    def test_canonical_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.csv"
            p.write_text("key,price\nx,4500\ny,5100\n")
            h = ledger_digest(p)
            p.write_bytes(b"price,key\r\n5100,y\r\n4500,x\r\n")
            self.assertEqual(h, ledger_digest(p))
            p.write_text("key,price\nx,4500\ny,5100\nx,4500\n")
            self.assertNotEqual(h, ledger_digest(p))

    def test_source_only_vs_economic_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders = [Path(tmp) / k for k in ("a", "b")]
            for p in folders:
                p.mkdir()
                (p / "inputs.json").write_text(json.dumps(dict(source=p.name)))
                (p / "foo.csv").write_text(
                    "count,pnl\n1777777777777777777701,0.87510000001\n"
                )
                (p / "study.json").write_text(
                    json.dumps(
                        dict(
                            aggregate_sha256=p.name,
                            ledger_sha256=p.name,
                            economic_ledgers=dict(pairs="abc", priority="def"),
                        )
                    )
                )
            self.assertFalse(compare(*folders))
            p = folders[1]
            (p / "foo.csv").write_text("count,pnl\n1777777777777777777701,0.8751\n")
            self.assertFalse(compare(*folders))
            for data in (
                "1777777777777777777701,0.8752",
                "1777777777777777777702,0.8751",
            ):
                (p / "foo.csv").write_text("count,pnl\n" + data + "\n")
                with self.assertRaisesRegex(ValueError, "foo.csv"):
                    compare(*folders)
            (p / "foo.csv").write_text((folders[0] / "foo.csv").read_text())
            record = json.loads((p / "study.json").read_text())
            record["economic_ledgers"]["priority"] = "changed"
            (p / "study.json").write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "study.json"):
                compare(*folders)
