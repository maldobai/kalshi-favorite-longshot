"""Short, human-readable outputs for the main Nasdaq evaluation and the older pairs."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from .price_panels import write, check_folder, SCORES
from .price_measures import (
    bundle,
    by_day,
    leaveouts,
    regimes,
    measures,
    exposure,
    compare,
)
from .price_check import check, PANEL, total


def format_values(row):
    return {k: (f"{v:.8f}" if isinstance(v, float) else v) for k, v in row.items()}


def summarise(fresh, development):
    summary = {t: [] for t in ("daily", "omissions", "rules", "regimes")}
    for group in ("core", "other"):
        q = bundle(fresh, group, "Nasdaq")
        for r in by_day(q):
            summary["daily"].append(dict(group=group, **r))
        for r in leaveouts(q):
            summary["omissions"].append(dict(group=group, **r))
        for r in regimes(development, group):
            summary["regimes"].append(dict(group=group, **r))
        p = total(q["tags"])
        mark = exposure(total(q["values"]))
        for name in SCORES:
            summary["rules"].append(
                dict(
                    group=group,
                    method=name,
                    **measures(p, name),
                    **compare(p, "E", name),
                    mark_count=mark[name]["covered"],
                    mark_cost=mark[name]["wrong"],
                    mark_open=mark[name]["open"],
                )
            )
    return {key: [format_values(r) for r in block] for key, block in summary.items()}


def export(summary, path):
    for name, lines in summary.items():
        write(path / (name + ".csv"), lines)


def verify(root=PANEL):
    raw = summarise(
        check(root / "fresh", "fresh"), check(root / "development", "development")
    )
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        export(raw, path)
        if any(
            (path / (k + ".csv")).read_bytes()
            != (root / "summary" / (k + ".csv")).read_bytes()
            for k in raw
        ):
            raise ValueError("disagreement in materialized results")
    for row in raw["rules"]:
        if row["group"] == "core" and row["method"] in (
            "E",
            "P",
            "flag_E",
            "flag_P",
            "mixed_P",
        ):
            print(
                f"{row['method']:8}  {row['n']:,} tags  {row['open']:,} open  {row['errors']:,} errors  {row['conflicts']:,} conflicts"
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=PANEL)
    cli.add_argument(
        "--out", type=Path, help="new external directory, default is verification only"
    )
    cfg = cli.parse_args()
    if cfg.out:
        report = summarise(
            check(cfg.root / "fresh", "fresh"),
            check(cfg.root / "development", "development"),
        )
        export(report, check_folder(cfg.out))
    else:
        verify(cfg.root)
