"""Reconstruct the analysis from private streams and release aggregate tables."""

import argparse
import csv
import hashlib
import json
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from .stage_itch import check_folder, compile_program, read
from .withdrawal_data import jobs, verify_inputs

FILES = (
    "stocks",
    "estimates",
    "pairs_out",
    "endings",
    "direct",
    "requests",
    "benchmarks",
)
PREFIX = ("family", "venue", "date", "group")
KEYS = {
    "cells": (*PREFIX, "sample", "service", "info"),
    "transitions": (*PREFIX, "sample", "contrast"),
    "endings": (*PREFIX, "ending"),
    "direct": (*PREFIX, "period", "different", "contested"),
    "requests": (*PREFIX, "pct"),
    "benchmarks": (*PREFIX, "quote", "info"),
    "stock_totals": ("family", "venue", "group", "symbol", "service", "info"),
    "certification": (*PREFIX, "sample", "service", "info", "valuation"),
}
CASH = (
    "actual",
    "execution",
    "left",
    "right",
    "credit_left",
    "credit_right",
    "price_left",
    "price_right",
)
INFO = (
    "total",
    "hidden",
    "status_total",
    "status",
    "five_s",
    "one_s",
    "ms100",
    "ms10",
    "ms1",
    "exact",
    "balance",
    "sized_hidden",
    "sized_status",
    "sized_one_s",
    "sized_exact",
    "crop_total",
    "crop",
    "wall_s",
)
KEYINFO = {"hidden", "status", "one_s", "balance", "exact"}


def write(path, rows):
    if not rows:
        raise ValueError("empty " + path.name)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def tag(job, sym):
    return dict(family=job.family, venue=job.venue, date=job.date, group=job.group(sym))


def run_session(job, exe, folder):
    paths, receipts = verify_inputs(job)
    folder.mkdir(parents=True, exist_ok=True)
    args = [
        exe,
        job.format,
        folder,
        str(job.stop),
        str(len(paths)),
        *paths,
        *job.roster,
    ]
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode:
        raise ValueError((job.key, p.stderr.strip()))
    n, broken = map(int, p.stdout.split(","))
    if job.family != "pairs" and sum(r["selected_frames"] for r in receipts) != n:
        raise ValueError("frames")
    for r in receipts:
        r.update(
            read_frames=(r["selected_frames"] or n)
            if job.format == "itch"
            else r["selected_frames"],
            breaks=broken if job.format == "itch" else "",
            start=34500,
            stop=job.stop,
        )
    write(folder / "files.csv", receipts)
    s = read(folder / "stocks.csv")
    if sorted(r["symbol"] for r in s) != sorted(job.roster):
        raise ValueError("roster " + job.key)
    print(
        job.key,
        dict(Counter(r["state"] for r in s)),
        sum(int(r["tags"]) for r in s if r["state"] == "ok"),
        "tags",
        flush=True,
    )


def sign(x):
    return (x > 0) - (x < 0)


def certificates(x):
    # Strict signs on marked stock-day totals. A valid point of zero is undecided.
    if not x["marked"]:
        return
    for label, i, j, real in [
        ("display", "left", "right", x["actual"]),
        (
            "credit",
            "credit_left",
            "credit_right",
            x["actual"] + 60 * x["marked_filled"],
        ),
        ("price", "price_left", "price_right", x["execution"]),
    ]:
        lo, hi = x[i], x[j]
        if hi < lo:
            raise ValueError("mark order")
        observed = sign(real)
        decision = 1 if lo > 0 else -1 if hi < 0 else 0
        yield (
            label,
            dict(
                stocks=1,
                truth_plus=int(observed > 0),
                truth_minus=int(observed < 0),
                truth_zero=int(observed == 0),
                plus=int(decision > 0),
                minus=int(decision < 0),
                undecided=int(decision == 0),
                wrong=int(decision != 0 and decision != observed),
                missed=int(not lo <= real <= hi),
                uncertain_sign=int(observed != 0 and decision == 0),
            ),
        )


class Pool:
    def __init__(self):
        self.blocks = {name: defaultdict(Counter) for name in KEYS}
        self.coverage = []
        self.files = []

    def add(self, name, r, x):
        self.blocks[name][tuple(r[k] for k in KEYS[name])].update(x)

    def include(self, job, folder, matched):
        self.files.extend(read(folder / "files.csv"))
        statuses = read(folder / "stocks.csv")
        self.coverage.extend({**tag(job, r["symbol"]), **r} for r in statuses)
        active = {r["symbol"] for r in statuses if r["state"] == "ok"}
        for f in FILES[1:]:
            name = {"estimates": "cells", "pairs_out": "transitions"}.get(f, f)
            for line in read(folder / (f + ".csv")):
                sym = line["symbol"]
                if sym not in active:
                    raise ValueError("unreconciled instrument")
                r = {**tag(job, sym), **line}
                if name == "cells" and (
                    r["sample"] not in ("primary", "spaced")
                    or (r["sample"] == "spaced" and r["info"] not in KEYINFO)
                ):
                    continue
                if (
                    name == "transitions"
                    and r["sample"] != "primary"
                    and r["contrast"]
                    not in ("cropped_flag", "receipt_flag", "unlinked_flag")
                ):
                    continue
                values = {
                    k: int(v)
                    for k, v in line.items()
                    if k not in KEYS[name] and k != "symbol"
                }
                if name == "benchmarks":
                    sign_data = next(
                        (t for v, t in certificates(values) if v == "display"),
                        {"stocks": 0, "plus": 0, "minus": 0, "wrong": 0},
                    )
                    values = {
                        k: values[k]
                        for k in (
                            "n",
                            "shares",
                            "filled",
                            "same_mid",
                            "marked",
                            "marked_shares",
                            "marked_filled",
                            "notional",
                            "actual",
                            "left",
                            "right",
                            "invalid",
                            "wrong_qty",
                            "mark_miss",
                        )
                    } | {k: sign_data[k] for k in ("stocks", "plus", "minus", "wrong")}
                self.add(name, r, values)
                if name == "cells":
                    if (
                        job.venue == "Nasdaq"
                        and r["group"] == "core"
                        and r["sample"] == "primary"
                        and r["info"] in KEYINFO
                    ):
                        self.add(
                            "stock_totals",
                            r,
                            {
                                k: v
                                for k, v in values.items()
                                if k not in CASH
                                and k
                                not in (
                                    "notional",
                                    "marked_low",
                                    "marked_high",
                                    "marked_filled",
                                    "marked_shares",
                                )
                            },
                        )
                    for label, items in certificates(values):
                        self.add("certification", dict(r, valuation=label), items)
                if (
                    job.family == "july"
                    and sym in matched
                    and name in ("cells", "transitions", "benchmarks")
                ):
                    both = dict(r, group="common")
                    self.add(name, both, values)
                    if name == "cells":
                        for label, items in certificates(values):
                            self.add(
                                "certification", dict(both, valuation=label), items
                            )

    def finish(self, target):
        target = check_folder(target)
        if any(target.iterdir()):
            raise ValueError("use new aggregate directory")
        write(target / "files.csv", self.files)
        write(target / "stocks.csv", self.coverage)
        for name, tab in self.blocks.items():
            output = [dict(zip(KEYS[name], k)) | dict(tab[k]) for k in sorted(tab)]
            write(target / (name + ".csv"), output)
        hashes = {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(target.glob("*.csv"))
        }
        (target / "manifest.json").write_text(
            json.dumps(hashes, sort_keys=True, indent=2) + "\n"
        )


def assemble(study, base, out):
    ref = defaultdict(list)
    for job in study:
        if job.family == "july":
            entries = read(base / job.key / "stocks.csv")
            ref[job.date].append(
                {
                    r["symbol"]
                    for r in entries
                    if r["state"] == "ok" and int(r["tags"]) > 0
                }
            )
    panel = Pool()
    for job in study:
        chosen = (
            set.intersection(*ref[job.date])
            if job.family == "july" and len(ref[job.date]) == 2
            else set()
        )
        panel.include(job, base / job.key, chosen)
    panel.finish(out)


def replay(work, out):
    work = check_folder(work)
    out = check_folder(out)
    if any(out.iterdir()):
        raise ValueError("choose empty output directory")
    study = list(jobs())
    with tempfile.TemporaryDirectory(dir=work) as f:
        folder = Path(f)
        exe = compile_program("withdrawal_replay", folder)
        for job in study:
            run_session(job, exe, folder / job.key)
        assemble(study, folder, out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    c = p.parse_args()
    replay(c.work, c.out)
