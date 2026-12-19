"""Local source receipts. Only counts and one digest per source class are exported."""

from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path

from .storage import ROOT

_files = {}


def observe(path, payload):
    key = str(path)
    value = hashlib.sha256(payload).hexdigest()
    if _files.setdefault(key, value) != value:
        raise ValueError("source changed during replay")


def checkpoint(directory):
    (directory / "source_files.json").write_text(json.dumps(_files, sort_keys=True))


def merge(directory):
    for k, value in json.loads((directory / "source_files.json").read_text()).items():
        if _files.setdefault(k, value) != value:
            raise ValueError("source changed between replay and export")


def family(path):
    if path.is_relative_to(ROOT):
        name = path.relative_to(ROOT).as_posix()
        if name == "DESIGN.md":
            return "design"
        if name.startswith("inputs/nba_books/"):
            return "nba_dual_quotes"
        if name.startswith("inputs/"):
            return "primary_quotes" if "/quotes/" in name else "catalog"
        if name.startswith("checks/"):
            return {
                "depth_tree.json": "sports_bbo_index",
                "sports_bbo": "sports_bbo",
                "official_trades": "sports_trades",
                "nba_audit": "nba_extra_schedule",
            }[name.split("/")[1]]
    if path.name == "quotes_oct25.parquet":
        return "nfl_top_validation"
    for key, label in [
        ("STUDY_BTC_TAPE", "bitcoin_trades"),
        ("STUDY_NFL", "nfl_trades"),
        ("STUDY_QUOTES", "secondary_quotes"),
    ]:
        if path.is_relative_to(Path(os.environ[key]).resolve()):
            return label
    raise ValueError("unclassified private input")


def publish(private, out, inventory, additional):
    merge(private)
    groups = defaultdict(list)
    for filename, digest in _files.items():
        groups[family(Path(filename))].append(digest)
    groups["nfl_depth"] = [x["sha256"] for x in inventory]
    # Fixed-width, sorted ASCII digests preserve duplicates and ignore machine paths.
    groups.update(additional)
    evidence = {
        k: dict(
            files=len(v),
            sha256=hashlib.sha256("".join(sorted(v)).encode("ascii")).hexdigest(),
        )
        for k, v in sorted(groups.items())
    }
    (out / "inputs.json").write_text(json.dumps(evidence, indent=2) + "\n")
    checkpoint(private)
