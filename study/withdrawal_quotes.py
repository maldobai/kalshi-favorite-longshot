"""Separate, fixed-clock comparison with published July BBO messages.

This diagnostic has no route back to sample selection, labels or valuation.
The inputs are local copies of the same two venue-days per exchange.
"""

import argparse
import csv
import gzip
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from .stage_itch import ROOT, check_folder, compile_program, read, selected_hash, stage
from .withdrawal_check import require
from .withdrawal_data import jobs, root, taq_receipt
from .withdrawal_panel import write
from .withdrawal_reference import NS, OPEN, taq

STEP = 60 * NS
CLOSE = 57300 * NS
NAMES = ("all", "single", "cumulative")
OBS = (CLOSE - OPEN) // STEP


def sources(job):
    if job.family != "july":
        raise ValueError("expected a July venue-day")
    return [
        r
        for r in read(ROOT / "design/quote_channels.csv")
        if (r["venue"], r["date"]) == (job.venue, job.date)
    ]


def paths(job, r):
    parent = root(job) / "bbo"
    key = r["file"].removesuffix(".gz")
    return parent / (key + ".taq.gz"), parent / (key + ".json")


def stage_bbo(job, archives, only=None):
    store = check_folder(root(job) / "bbo")
    with TemporaryDirectory(dir=store) as temp:
        program = compile_program("taq_filter", Path(temp))
        for row in sources(job):
            if only and row["file"] != only:
                continue
            source = archives / row["file"]
            require(source.stat().st_size == int(row["bytes"]), "quote archive length")
            with source.open("rb") as f:
                result = stage(row, f, store, program, roster=job.roster, channel=True)
            print(
                row["file"],
                result["selected_frames"],
                result["source_sha256"],
                flush=True,
            )


def side(levels, qty, lot):
    """Best in any size, first eligible level, first eligible cumulative price."""
    if not levels:
        return (0, 0, 0)
    cum = one = combined = 0
    for p in reversed(levels):
        cum += qty[p]
        if not combined and cum >= lot:
            combined = abs(p)
        if qty[p] >= lot:
            one = abs(p)
            break
    return (abs(levels[-1]), one, combined)


class MinuteBooks:
    def __init__(self):
        self.values = {}
        self.lots = {}

    def add(self, name, lot):
        require(lot > 0 and name not in self.lots, "book mapping")
        self.lots[name] = lot
        self.values[name] = []

    def advance(self, name, t, book):
        track = self.values[name]
        if OPEN + len(track) * STEP > t or len(track) == OBS:
            return
        if book.available and book.operational:
            pair = tuple(side(a, book.volume, self.lots[name]) for a in book.ladders)
        else:
            pair = ((0, 0, 0), (0, 0, 0))
        while OPEN + len(track) * STEP <= t and len(track) < OBS:
            track.append(pair)


def stamp(x):
    h, m, s = x.split(":")
    sec, _, frac = s.partition(".")
    require(len(frac) <= 9 and (not frac or frac.isdigit()), "quote time")
    return (3600 * int(h) + 60 * int(m) + int(sec)) * NS + int(frac.ljust(9, "0"))


def price(x):
    p = Decimal(x) * 10000
    require(p >= 0 and p == int(p), "quote precision")
    return int(p)


class Quotes:
    def __init__(self):
        self.values = {}
        self.last = {}
        self.lots = {}
        self.seq = Counter()
        self.t = Counter()
        self.n = 0

    def add(self, f):
        k = int(f[0])
        if k == 3:
            name = f[2]
            require(name not in self.lots and int(f[7]) > 0, "quote mapping")
            self.lots[name] = int(f[7])
            self.values[name] = []
            self.last[name] = (0, 0)
            return
        name = f[3]
        require(k in (34, 140) and name in self.values, "unexpected quote record")
        require(int(f[4]) == self.seq[name] + 1, "quote sequence")
        self.seq[name] += 1
        t = stamp(f[2])
        require(t >= self.t[name], "quote clock regression")
        self.t[name] = t
        items = self.values[name]
        while len(items) < OBS and OPEN + len(items) * STEP <= t:
            items.append(self.last[name])
        if k == 140:
            require(len(f) >= 10, "quote fields")
            self.n += 1
            # The supplied flat files have one timestamp column. A quote
            # row gives ask price, ask volume, bid price and bid volume.
            self.last[name] = (
                price(f[7]) if int(f[8]) else 0,
                price(f[5]) if int(f[6]) else 0,
            )

    def finish(self):
        for name, x in self.values.items():
            x.extend([self.last[name]] * (OBS - len(x)))


def published(job):
    quotes = Quotes()
    receipts = []
    for spec in sources(job):
        file, meta = paths(job, spec)
        doc = json.loads(meta.read_text())
        taq_receipt(doc, spec)
        require(
            selected_hash(file) == (doc["selected_sha256"], doc["selected_bytes"]),
            "quote digest",
        )
        receipts.append(
            {
                k: doc[k]
                for k in (
                    "venue",
                    "date",
                    "channel",
                    "archive",
                    "source_bytes",
                    "source_sha256",
                    "frames",
                    "selected_frames",
                    "selected_bytes",
                    "selected_sha256",
                )
            }
        )
        count = last = 0
        with gzip.open(file, "rt", newline="") as src:
            for line in csv.reader(src):
                count += 1
                require(int(line[1]) > last, "quote channel order")
                last = int(line[1])
                quotes.add(line)
        require(count == doc["selected_frames"], "quote selection length")
    quotes.finish()
    return quotes, receipts


def compare(job, books, quotes):
    require(
        books.lots == quotes.lots and set(books.lots) <= set(job.roster),
        "instrument coverage",
    )
    out = []
    for i, k in enumerate(NAMES):
        active = both = same = absent = bookonly = qonly = other = inside = outside = 0
        for name in sorted(books.lots):
            a = books.values[name]
            b = quotes.values[name]
            require(len(a) == len(b) == OBS, "minute grid")
            for pairs, official in zip(a, b, strict=True):
                for j in (0, 1):
                    x, y = pairs[j][i], official[j]
                    if not x and not y:
                        absent += 1
                        continue
                    active += 1
                    if not x:
                        qonly += 1
                    elif not y:
                        bookonly += 1
                    else:
                        both += 1
                        if x == y:
                            same += 1
                        else:
                            other += 1
                            if (x > y) == (j == 0):
                                inside += 1
                            else:
                                outside += 1
        out.append(
            dict(
                venue=job.venue,
                date=job.date,
                rule=k,
                symbols=len(books.lots),
                messages=quotes.n,
                sides=active + absent,
                absent=absent,
                positive=active,
                both=both,
                matched=same,
                book_only=bookonly,
                quote_only=qonly,
                different=other,
                more_competitive=inside,
                less_competitive=outside,
            )
        )
    return out


def check(job):
    quotes, receipts = published(job)
    books = MinuteBooks()
    excluded = taq(job, snapshots=books)
    require(not excluded, "check excluded stocks before comparing quotes")
    return compare(job, books, quotes), receipts


def verify(folder, data):
    items = read(folder / "quote_check.csv")
    files = read(folder / "quote_files.csv")
    universe = [j for j in jobs() if j.family == "july"]
    plans = [s for j in universe for s in sources(j)]
    require(
        len(files) == len(plans) == 40 and len(items) == len(universe) * len(NAMES),
        "quote ledger",
    )
    for spec, doc in zip(plans, files, strict=True):
        taq_receipt(
            {
                k: int(v)
                if k in ("source_bytes", "selected_bytes", "frames", "selected_frames")
                else v
                for k, v in doc.items()
            },
            spec,
        )
    for job in universe:
        cells = [r for r in items if (r["venue"], r["date"]) == (job.venue, job.date)]
        require({x["rule"] for x in cells} == set(NAMES), "quote estimands")
        mapped = sum(
            r["state"] != "absent"
            for r in data["stocks"]
            if (r["venue"], r["date"]) == (job.venue, job.date)
        )
        for r in cells:
            x = {k: int(v) for k, v in r.items() if k not in ("venue", "date", "rule")}
            require(
                min(x.values()) >= 0 and x["symbols"] == mapped, "quote denominators"
            )
            require(
                x["sides"] == mapped * 2 * OBS == x["absent"] + x["positive"],
                "clock check",
            )
            require(
                x["positive"] == x["both"] + x["book_only"] + x["quote_only"],
                "side check",
            )
            require(
                x["both"] == x["matched"] + x["different"]
                and x["different"] == x["more_competitive"] + x["less_competitive"],
                "quote comparison",
            )
    return items


def run(out):
    check_folder(out)
    if any((out / f).exists() for f in ("quote_check.csv", "quote_files.csv")):
        raise FileExistsError("use a new quote-check directory")
    checks = []
    receipts = []
    for job in jobs():
        if job.family != "july":
            continue
        cells, files = check(job)
        checks.extend(cells)
        receipts.extend(files)
        print(
            job.key,
            [(c["rule"], c["matched"], c["positive"]) for c in cells],
            flush=True,
        )
    write(out / "quote_check.csv", checks)
    write(out / "quote_files.csv", receipts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    operation = p.add_mutually_exclusive_group(required=True)
    operation.add_argument("--archives", type=Path)
    operation.add_argument("--out", type=Path)
    p.add_argument("--file", help="one exact channel filename for staging")
    cfg = p.parse_args()
    if cfg.out:
        if cfg.file:
            p.error("--file is only for staging")
        run(cfg.out)
    else:
        found = False
        for job in jobs():
            if job.family == "july" and any(
                not cfg.file or s["file"] == cfg.file for s in sources(job)
            ):
                found = True
                stage_bbo(job, cfg.archives, cfg.file)
        if not found:
            p.error("quote file not listed")
