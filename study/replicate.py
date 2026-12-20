"""Rebuild the main private ledger before generating any public summaries."""

import argparse
import os
from pathlib import Path

from .replay import CATEGORIES, build
from .robustness import run
from .settlement_checks import check
from .storage import ROOT
from .summary import evaluate, read_pairs
from .verify import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        required=True,
        type=Path,
        help="New directory outside this repository for private intermediate files",
    )
    out = parser.parse_args().out.resolve()
    if not __debug__:
        parser.error("use Python with assertions enabled")
    roots = [Path(__file__).resolve().parents[1], ROOT]
    for name in (
        "STUDY_NFL",
        "STUDY_BTC_TAPE",
        "STUDY_QUOTES",
        "STUDY_BTC_BOOKS",
        "STUDY_LOBSTER",
        "STUDY_BX",
        "STUDY_PSX",
    ):
        if os.environ.get(name):
            roots.append(Path(os.environ[name]).resolve())
    if any(out.is_relative_to(root) for root in roots):
        parser.error(
            "Use a private output directory outside the code and all source archives"
        )
    if not (ROOT / "inputs/cutoff.json.gz").exists():
        parser.error(
            "STUDY_ARCHIVE must point to a compatible local snapshot. See docs/data.md."
        )
    if out.exists() and any(out.iterdir()):
        parser.error("provide an empty directory")
    os.umask(0o077)
    build(CATEGORIES, out)
    evaluate(read_pairs(out / "pairs.csv"), out)
    run(out)
    check(out)
    verify(out)
    from .provenance import observe, checkpoint

    observe(ROOT / "DESIGN.md", (ROOT / "DESIGN.md").read_bytes())
    checkpoint(out)


if __name__ == "__main__":
    main()
