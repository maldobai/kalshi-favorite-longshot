"""Build the displayed-order analysis from public sample files, without downloading."""

import argparse
import csv
from collections import Counter, defaultdict
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from .sequence import Study, Stream
from .tagged import SYMBOLS
from .venue import compare_venues
from .replay import write_csv

# Official paired-date sample archives. Only calendar 2019 enters the primary test.
BX_BYTES = {
    "20181228": 1657609465,
    "20190130": 1097205622,
    "20190327": 1209123918,
    "20190530": 497884404,
    "20190730": 391242214,
    "20190830": 449303567,
    "20191030": 403851104,
    "20191230": 390561039,
    "20200130": 721906618,
}
PSX_BYTES = {
    "20181228": 848675534,
    "20190130": 537949108,
    "20190327": 816988479,
    "20190530": 576045196,
    "20190730": 411831929,
    "20190830": 534501464,
    "20191030": 443863576,
    "20191230": 531176933,
    "20200130": 964492140,
}
INVENTORY = {"BX": BX_BYTES, "PSX": PSX_BYTES}
KEYS = ("feed", "date", "symbol", "design", "seconds", "segment")
FLOW = (
    "scheduled",
    "bad_join",
    "missing",
    "stop_horizon",
    "stop_cancel",
    "stop_halt",
    "stop_session",
    "stop_exit",
    "stop_depletion",
    "tag_hit",
    "cancel_unfilled",
    "cancel_after_hit",
    "other_unfilled",
)


def compile_reader(directory):
    reader = directory / "decode"
    subprocess.run(
        [
            os.environ.get("CXX", "c++"),
            "-std=c++17",
            "-O3",
            "-Wall",
            "-Wextra",
            str(Path(__file__).with_name("itch_extract.cpp")),
            "-lz",
            "-o",
            str(reader),
        ],
        check=True,
    )
    return reader


def parse(reader, archive, day, parent, venue):
    archive = archive / (day + "." + venue + "_ITCH_50.gz")
    if archive.stat().st_size != INVENTORY[venue][day]:
        raise ValueError("wrong compressed size for " + day)
    with archive.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    folder = parent / (venue + day)
    folder.mkdir(mode=0o700)
    result = subprocess.run(
        [str(reader), str(archive), str(folder)], capture_output=True, text=True
    )
    if result.returncode:
        raise ValueError(venue + " " + day + " failed: " + result.stderr.strip())
    metadata = list(csv.DictReader(result.stdout.splitlines()))
    if sorted(d["symbol"] for d in metadata) != list(SYMBOLS):
        raise ValueError("missing symbol")
    return folder, digest, [dict(venue=venue, date=day, **d) for d in metadata]


def measure(day, symbol, stream, feed):
    values, flow = Study(stream).run()
    sample = dict(feed=feed, date=day, symbol=symbol)
    rows = [
        dict(**sample, design=k, seconds=h, segment=s, **stats)
        for (k, h, s), stats in sorted(values.items())
    ]
    counts = [
        dict(**sample, design=k, **{key: data[key] for key in FLOW})
        for k, data in sorted(flow.items())
    ]
    return rows, counts


def combine(rows, keys):
    sums = defaultdict(Counter)
    for r in rows:
        sums[tuple(r[k] for k in keys)].update(
            {k: int(v) for k, v in r.items() if k not in KEYS}
        )
    return [dict(zip(keys, idx), **v) for idx, v in sorted(sums.items())]


def loss(r, target="path"):
    """Changes versus the terminal benchmark. A reversed pair abstains."""
    n = r["n"]
    gain = r["terminal_unresolved"] - r[target + "_unresolved"]
    extra = r[target + "_error"] - r["terminal_error"]
    conflicts = r[target + "_conflict"] - r["terminal_conflict"]
    return dict(
        n=n,
        correct=r["resolved_correct"],
        wrong=r["resolved_wrong"],
        ambiguities_removed=gain,
        extra_errors=extra,
        revision_conflicts=conflicts,
        improvement_pp=100 * gain / n,
        errors_pp=100 * extra / n,
        cost_crossover=extra / gain if gain > 0 else None,
        loss_delta_1_per10k=(extra - 0.01 * gain) * 10000 / n,
        loss_delta_5_per10k=(extra - 0.05 * gain) * 10000 / n,
        penalized_1_per10k=(extra + conflicts - 0.01 * (gain + conflicts)) * 10000 / n,
    )


def effects(rows):
    out = []
    for design in ("grid", "tag"):
        sub = [
            r
            for r in rows
            if r["feed"] == "BX"
            and r["design"] == design
            and r["seconds"] == 60
            and r["segment"] == "all"
        ]
        for key in ("date", "symbol"):
            for r in combine(sub, [key]):
                out.append(dict(design=design, stratum=key, name=r[key], **loss(r)))
        dates = sorted({r["date"] for r in sub})
        for date in dates:
            r = combine([v for v in sub if v["date"] != date], [])[0]
            out.append(dict(design=design, stratum="omit_date", name=date, **loss(r)))
        r = combine(sub, [])[0]
        out.append(dict(design=design, stratum="pool", name="all", **loss(r)))
    return out


def build(bx, psx, lobster, out, work):
    """Decode in scratch space. Persist only anonymous cohort totals."""
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = []
    audit = []
    files = []
    receipts = []
    for symbol in SYMBOLS:
        stream = Stream.lobster(lobster / (symbol + ".zip"), symbol)
        result, flow = measure("20120621", symbol, stream, "LOBSTER")
        records.extend(result)
        audit.extend(flow)
        del stream
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        parent = Path(scratch)
        reader = compile_reader(parent)
        for venue, source in (("BX", bx), ("PSX", psx)):
            for day, size in INVENTORY[venue].items():
                cohort = (
                    ("BX" if day.startswith("2019") else "BX_extra")
                    if venue == "BX"
                    else ("PSX_pre" if day < "20191101" else "PSX_post")
                )
                with tempfile.TemporaryDirectory(dir=parent) as stage:
                    folder, digest, metadata = parse(
                        reader, source, day, Path(stage), venue
                    )
                    files.extend(metadata)
                    receipts.append(
                        dict(venue=venue, date=day, bytes=size, sha256=digest)
                    )
                    for symbol in SYMBOLS:
                        stream = Stream.itch(folder / (symbol + ".bin"))
                        result, flow = measure(day, symbol, stream, cohort)
                        records.extend(result)
                        audit.extend(flow)
                        del stream
                    print(
                        venue,
                        day,
                        "regular-session joins and minute grids reconciled",
                        flush=True,
                    )
    write_csv(out / "order_cells.csv", records)
    write_csv(out / "order_flow.csv", audit)
    write_csv(
        out / "order_results.csv",
        combine(records, ["feed", "design", "seconds", "segment"]),
    )
    write_csv(out / "order_effects.csv", effects(records))
    write_csv(out / "itch_replay.csv", files)
    write_csv(out / "itch_sources.csv", receipts)
    rates, contrasts = compare_venues(records)
    write_csv(out / "venue_rates.csv", rates)
    write_csv(out / "venue_contrasts.csv", contrasts)
    return {
        "nasdaq_" + v.lower() + "_itch": [
            x["sha256"] for x in receipts if x["venue"] == v
        ]
        for v in INVENTORY
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--work", type=Path, required=True)
    args = cli.parse_args()
    os.umask(0o077)
    if args.work.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        cli.error("private scratch space must be outside the repository")
    build(
        Path(os.environ["STUDY_BX"]),
        Path(os.environ["STUDY_PSX"]),
        Path(os.environ["STUDY_LOBSTER"]),
        args.out,
        args.work,
    )
