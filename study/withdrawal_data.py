"""Public inventories, private local staging, and replay receipts for the withdrawal study."""

import argparse
import hashlib
import json
import os
import re
import tempfile
import gzip
from dataclasses import dataclass
from pathlib import Path

from .stage_itch import (
    CORE,
    OTHER,
    ROOT,
    check_folder,
    compile_program,
    inventory,
    read,
    selected_hash,
    frames,
    stage,
    symbols,
    validate_receipt,
)


@dataclass(frozen=True)
class Job:
    family: str
    venue: str
    date: str
    roster: tuple
    sources: tuple
    stop: int = 57300

    @property
    def key(self):
        return f"{self.family}-{self.venue}-{self.date}"

    @property
    def format(self):
        return "taq" if self.family == "july" else "itch"

    def group(self, symbol):
        if symbol in CORE:
            return "core"
        if symbol in OTHER or symbol == "DWDP":
            return "other"
        return "draw"


def jobs():
    for date, r in inventory().items():
        yield Job(
            "initial" if r["venue"] == "Nasdaq" else "march",
            r["venue"],
            date,
            symbols(date),
            (r,),
            46500 if r["close_et"] == "13:00" else 57300,
        )
    for r in read(ROOT / "tables/itch_sources.csv"):
        spec = {**r, "file": r["date"] + "." + r["venue"] + "_ITCH_50.gz"}
        yield Job("pairs", r["venue"], r["date"], symbols(r["date"]), (spec,))
    new = read(ROOT / "design/withdrawal_sessions.csv")
    for r in new:
        yield Job(r["block"], r["venue"], r["date"], tuple(r["symbols"].split()), (r,))
    template = tuple(next(r for r in new if r["date"] == "MAY15")["symbols"].split())
    by_session = {}
    for r in read(ROOT / "design/validation_channels.csv"):
        by_session.setdefault((r["venue"], r["date"]), []).append(r)
    for (v, d), specs in by_session.items():
        yield Job("july", v, d, template, tuple(specs))


def root(job):
    env = {
        "initial": "STUDY_FRESH",
        "march": "STUDY_FRESH",
        "pairs": "STUDY_" + job.venue,
        "july": "STUDY_TAQ",
    }.get(job.family, "STUDY_TRANSFER")
    if not os.environ.get(env):
        raise ValueError(f"set {env} for {job.key}")
    return Path(os.environ[env]).expanduser().resolve()


def inputs(job):
    folder = root(job)
    for s in job.sources:
        if job.format == "taq":
            stem = s["file"].removesuffix(".gz")
            yield s, folder / (stem + ".taq.gz"), folder / (stem + ".json")
        elif job.family == "pairs":
            yield s, folder / s["file"], None
        else:
            yield s, folder / (job.date + ".itch.gz"), folder / (job.date + ".json")


def check_roster(source, job):
    # The frozen roster used the first MiB. Verify against all directory
    # messages up to the first book-changing message in the full archive.
    eligible = {"Q": [], "N": []}
    with gzip.open(source, "rb") as f:
        for m in frames(f):
            if m[0] in b"AFECXUD":
                break
            if m[0] != 82:
                continue
            name = m[11:19].strip().decode("ascii")
            if m[29] != 80 or m[26] != 67 or not re.fullmatch("[A-Z]{1,5}", name):
                continue
            if name in CORE + OTHER + ("DWDP",):
                continue
            group = "Q" if m[19] in b"QGS" else chr(m[19])
            if group in eligible:
                eligible[group].append(name)
        else:
            raise ValueError("no order flow after directory")

    def rank(name):
        return hashlib.sha256(("withdrawal-v6|" + name).encode("ascii")).digest()

    roster = symbols(job.date) + tuple(
        t for v in ("Q", "N") for t in sorted(eligible[v], key=rank)[:32]
    )
    if roster != job.roster:
        raise ValueError("pre-trading roster differs for " + job.key)


def taq_receipt(doc, r):
    fields = ("venue", "date", "channel", "file", "bytes")
    if (
        doc["venue"],
        doc["date"],
        str(doc["channel"]),
        doc["archive"],
        str(doc["source_bytes"]),
    ) != tuple(r[f] for f in fields):
        raise ValueError("wrong channel")
    if not (
        0 <= doc["selected_frames"] <= doc["frames"]
        and doc["frames"] > 0
        and doc["selected_bytes"] >= 0
    ):
        raise ValueError("channel inventory")
    for k in ("source_sha256", "selected_sha256"):
        if re.fullmatch("[0-9a-f]{64}", doc[k]) is None:
            raise ValueError("digest format")


def verify_inputs(job):
    rows = []
    files = []
    for r, p, receipt in inputs(job):
        if receipt is None:
            with p.open("rb") as f:
                signature = hashlib.file_digest(f, "sha256").hexdigest()
            if signature != r["sha256"] or p.stat().st_size != int(r["bytes"]):
                raise ValueError("source changed")
            doc = dict(
                archive=r["file"],
                source_bytes=p.stat().st_size,
                source_sha256=signature,
            )
        else:
            doc = json.loads(receipt.read_text())
            if job.format == "taq":
                taq_receipt(doc, r)
            else:
                validate_receipt(doc, r)
            if selected_hash(p) != (doc["selected_sha256"], doc["selected_bytes"]):
                raise ValueError("retained stream changed")
        files.append(p)
        rows.append(
            dict(
                family=job.family,
                venue=job.venue,
                date=job.date,
                channel=r.get("channel", ""),
                **{
                    s: doc.get(s, "")
                    for s in [
                        "archive",
                        "source_bytes",
                        "source_sha256",
                        "frames",
                        "selected_frames",
                        "selected_bytes",
                        "selected_sha256",
                    ]
                },
            )
        )
    return files, rows


def stage_files(job, archives, only=None):
    if job.family not in ("july", "matched", "month_day"):
        raise ValueError("see equity guide for original inputs")
    dest = check_folder(root(job))
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        work = Path(temp)
        program = compile_program(job.format + "_filter", work)
        for row, p, receipt in inputs(job):
            if only and only != row["file"]:
                continue
            source = archives / row["file"]
            if source.stat().st_size != int(row["bytes"]):
                raise ValueError("source length")
            if job.format == "itch":
                check_roster(source, job)
            with source.open("rb") as src:
                result = stage(
                    row,
                    src,
                    dest,
                    program,
                    roster=job.roster,
                    channel=job.format == "taq",
                )
            if not (p.is_file() and receipt.is_file()):
                raise FileNotFoundError(p.name)
            print(
                row["file"],
                result["selected_frames"],
                result["source_sha256"],
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archives",
        type=Path,
        required=True,
        help="local folder of compressed extension sources",
    )
    parser.add_argument("--file", help="one exact inventory filename")
    parser.add_argument("--format", choices=["itch", "taq"])
    cfg = parser.parse_args()
    chosen = False
    for job in jobs():
        if job.family not in ("july", "matched", "month_day") or (
            cfg.format and job.format != cfg.format
        ):
            continue
        if cfg.file and not any(s["file"] == cfg.file for s in job.sources):
            continue
        chosen = True
        stage_files(job, cfg.archives, cfg.file)
    if not chosen:
        parser.error("no eligible extension source")
