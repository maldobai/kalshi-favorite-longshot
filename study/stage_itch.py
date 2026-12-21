"""Subset an existing Nasdaq sample without storing another copy of the full archive.

Input is compressed bytes from a file or stdin. This module has no network client.
The selected feed and receipt remain in a private folder outside the repository.
"""

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CORE = ("AAPL", "AMZN", "GOOG", "INTC", "MSFT")
OTHER = tuple(
    "MMM AXP BA CAT CVX CSCO KO DOW XOM GS HD IBM JNJ JPM MCD MRK NKE PFE PG TRV UTX UNH VZ V WBA WMT DIS".split()
)


def frames(stream):
    left = b""
    while chunk := stream.read(4 << 20):
        data = left + chunk
        p = 0
        while p + 2 <= len(data):
            size = data[p] * 256 + data[p + 1]
            pos = p + 2
            if pos + size > len(data):
                break
            if not 11 <= size <= 512:
                raise ValueError("invalid ITCH frame")
            yield data[pos : pos + size]
            p = pos + size
        left = data[p:]
    if left:
        raise ValueError("trailing bytes")


def symbols(day):
    return CORE + tuple("DWDP" if x == "DOW" and day < "20190402" else x for x in OTHER)


def read(path):
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def inventory():
    rows = read(ROOT / "design/new_sessions.csv")
    if len({r["date"] for r in rows}) != len(rows):
        raise ValueError("duplicate fresh date")
    return {r["date"]: r for r in rows}


def check_folder(folder):
    folder = Path(folder).resolve()
    if folder.is_relative_to(ROOT):
        raise ValueError("choose a private working directory outside the repository")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def compile_program(name, work):
    output = work / name
    subprocess.run(
        [
            os.environ.get("CXX", "c++"),
            "-std=c++17",
            "-O3",
            "-Wall",
            "-Wextra",
            str(Path(__file__).with_name(name + ".cpp")),
            "-lz",
            "-o",
            str(output),
        ],
        check=True,
    )
    return output


def selected_hash(path):
    with gzip.open(path, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        return digest, f.tell()


def validate_receipt(r, spec):
    if (r["venue"], r["date"], r["archive"], r["source_bytes"]) != (
        spec["venue"],
        spec["date"],
        spec["file"],
        int(spec["bytes"]),
    ):
        raise ValueError("archive identity differs")
    if (r["open_markers"], r["close_markers"], r["end_markers"]) != (1, 1, 1):
        raise ValueError("unexpected system markers")
    if any(
        re.fullmatch("[0-9a-f]{64}", r[k]) is None
        for k in ("source_sha256", "selected_sha256")
    ):
        raise ValueError("invalid stream digest")
    if (
        not 0 < r["selected_frames"] <= r["frames"]
        or r["selected_bytes"] < r["selected_frames"] * 13
    ):
        raise ValueError("invalid message inventory")


def stage(spec, src, dest, program, *, roster=None, channel=False):
    """Receive one archive and require a complete stream before finalizing it."""
    day = spec["date"]
    stem = spec["file"].removesuffix(".gz") if channel else day
    target = dest / (stem + (".taq.gz" if channel else ".itch.gz"))
    receipt = dest / (stem + ".json")
    if target.exists() or receipt.exists():
        raise FileExistsError("use an empty destination for this date")
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        output = Path(temp) / target.name
        h = hashlib.sha256()
        n = 0
        with subprocess.Popen(
            [str(program), "-", str(output), *(roster or symbols(day))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc:
            while chunk := src.read(4 << 20):
                n += len(chunk)
                if n > int(spec["bytes"]):
                    raise ValueError("archive exceeds expected length")
                h.update(chunk)
                proc.stdin.write(chunk)
            proc.stdin.close()
            code = proc.wait()
            if code or n != int(spec["bytes"]):
                raise ValueError("incomplete archive or framing error")
            frames, kept, total, *markers = map(int, proc.stdout.read().split(b","))
        digest, size = selected_hash(output)
        if size != total:
            raise ValueError("selected length differs")
        doc = dict(
            venue=spec["venue"],
            date=day,
            archive=spec["file"],
            source_bytes=n,
            source_sha256=h.hexdigest(),
            selected_sha256=digest,
            frames=frames,
            selected_frames=kept,
            selected_bytes=size,
        )
        if channel:
            if markers or not 0 <= kept <= frames or not frames:
                raise ValueError("invalid channel format")
            doc.update(channel=int(spec["channel"]))
        else:
            opening, close, end = markers
            doc.update(open_markers=opening, close_markers=close, end_markers=end)
            validate_receipt(doc, spec)
        tmp = Path(temp) / receipt.name
        tmp.write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n")
        output.rename(target)
        tmp.rename(receipt)
        return doc


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", choices=sorted(inventory()), required=True)
    parser.add_argument(
        "--source", help="local .gz file, or - for compressed stdin", required=True
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    spec = inventory()[args.date]
    dest = check_folder(args.out)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        program = compile_program("itch_filter", Path(temp))
        if args.source == "-":
            print(stage(spec, sys.stdin.buffer, dest, program))
        else:
            with open(args.source, "rb") as file:
                print(stage(spec, file, dest, program))
