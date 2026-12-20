"""Rebuild execution and tag comparisons from local ITCH samples.

There are two independent entry points, one for the original venue pairs and
one for the new dates. A date never contributes to both experiments.
"""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from .stage_itch import (
    ROOT,
    CORE,
    symbols,
    read,
    inventory,
    check_folder,
    compile_program,
)
from .stage_itch import selected_hash, validate_receipt

KEY = ("venue", "date", "group")
TABLES = {
    "symbols": (*KEY, "symbol"),
    "events": (*KEY, "symbol", "different", "contested"),
    "risk": (*KEY, "symbol", "different", "inherited", "depth_group", "phase"),
    "tags": (*KEY, "symbol", "different"),
    "sampling": (*KEY, "selection", "different"),
    "ages": (*KEY, "different", "inherited"),
    "exposures": (*KEY, "design", "ending", "different"),
    "values": (*KEY, "different"),
}
DECIMAL = ("weight", "repricing")
SCORES = (
    "E",
    "P",
    "guard_E",
    "guard_P",
    "minimum_last",
    "flag_E",
    "flag_P",
    "mixed_E",
    "mixed_P",
    "abstain_E",
    "abstain_P",
)
RECORD_TESTS = tuple(
    "unit_" + letter for letter in ("NE", "NP", "GE", "GP", "ME", "MP")
)
BINS = (1, 10, 100, 1000, 5000)
BASE_KEYS = {
    "selection",
    "symbol",
    "different",
    "depth_group",
    "phase",
    "inherited",
    "design",
    "ending",
}


def write(file, data):
    if not data:
        raise ValueError("empty result " + str(file))
    with file.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def numeric(data):
    return {
        k: Decimal(v) if k in DECIMAL or k.endswith("_bp") else int(v)
        for k, v in data.items()
        if k not in BASE_KEYS
    }


def compact(t):
    return {k: format(v, ".8f") if isinstance(v, Decimal) else v for k, v in t.items()}


def metadata(v, day, ticker):
    return dict(venue=v, date=day, group="core" if ticker in CORE else "other")


def fold(folder, venue, day):
    book = read(folder / "symbols.csv")
    if sorted(x["symbol"] for x in book) != sorted(symbols(day)):
        raise ValueError("incomplete stock inventory")
    out = defaultdict(list)
    out["symbols"] = [dict(**metadata(venue, day, x["symbol"]), **x) for x in book]
    blocks = {k: defaultdict(Counter) for k in TABLES if k != "symbols"}

    def add(table, r, fields):
        row = {**metadata(venue, day, r["symbol"]), **r}
        blocks[table][tuple(row[k] for k in TABLES[table])].update(fields)

    for r in read(folder / "events.csv"):
        x = numeric(r)
        add("risk", r, x)
        add("events", dict(r, contested=int(int(r["depth_group"]) > 0)), x)
    for r in read(folder / "tags.csv"):
        x = numeric(r)
        amounts = {
            k: v
            for k, v in x.items()
            if k in DECIMAL or k.endswith("_bp") or k.startswith("mark")
        }
        add("values", r, {"n": x["n"], **amounts})
        add(
            "tags",
            r,
            {k: v for k, v in x.items() if k not in amounts and k != "duration_ns"},
        )
        add(
            "ages",
            r,
            {
                k: v
                for k, v in x.items()
                if k in {"n", "traded", "hit", "duration_ns", "older", "later"}
                or k.startswith(("E_", "P_", "flag_", "mixed_"))
                and k not in amounts
            },
        )
    for r in read(folder / "sampling.csv"):
        add("sampling", r, numeric(r))
    for r in read(folder / "exposures.csv"):
        add("exposures", r, numeric(r))
    for table, groups in blocks.items():
        keys = TABLES[table]
        out[table] = [
            {**dict(zip(keys, k)), **compact(z)} for k, z in sorted(groups.items())
        ]
    return out


def sources(panel):
    if panel == "fresh":
        if not os.environ.get("STUDY_FRESH"):
            raise ValueError("set STUDY_FRESH to the private staged samples")
        src = Path(os.environ["STUDY_FRESH"]).resolve()
        for day, spec in inventory().items():
            path = src / (day + ".itch.gz")
            r = json.loads((src / (day + ".json")).read_text())
            validate_receipt(r, spec)
            checksum, length = selected_hash(path)
            if (checksum, length) != (r["selected_sha256"], r["selected_bytes"]):
                raise ValueError("selected stream changed for " + day)
            fields = (
                "venue",
                "date",
                "archive",
                "source_bytes",
                "source_sha256",
                "frames",
                "selected_frames",
                "selected_bytes",
                "selected_sha256",
            )
            cutoff = 46500 if spec["close_et"] == "13:00" else 57300
            yield path, {k: r[k] for k in fields}, 34500, cutoff
    elif panel == "development":
        for spec in read(ROOT / "tables/itch_sources.csv"):
            venue, day = spec["venue"], spec["date"]
            file = day + "." + venue + "_ITCH_50.gz"
            path = Path(os.environ["STUDY_" + venue]) / file
            with path.open("rb") as f:
                sig = hashlib.file_digest(f, "sha256").hexdigest()
            if sig != spec["sha256"] or path.stat().st_size != int(spec["bytes"]):
                raise ValueError("development source changed: " + file)
            yield (
                path,
                dict(
                    venue=venue,
                    date=day,
                    archive=file,
                    source_bytes=spec["bytes"],
                    source_sha256=sig,
                ),
                34200,
                57600,
            )
    else:
        raise ValueError("unknown experiment")


def process(reader, path, venue, day, start, stop, work):
    with tempfile.TemporaryDirectory(dir=work) as temp:
        folder = Path(temp)
        cmd = [
            str(reader),
            str(path),
            str(folder),
            str(start),
            str(stop),
            *symbols(day),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"{venue} {day} failed: {r.stderr.strip()}")
        frames, breaks = map(int, r.stdout.strip().split(","))
        results = fold(folder, venue, day)
    return results, frames, breaks


def run(panel, out, work):
    if out.exists() and any(out.iterdir()):
        raise ValueError("choose an empty output folder")
    out = check_folder(out)
    work = check_folder(work)
    store = defaultdict(list)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        reader = compile_program("price_replay", Path(temp))
        for path, receipt, start, end in sources(panel):
            name = receipt["venue"]
            day = receipt["date"]
            z, frames, breaks = process(reader, path, name, day, start, end, work)
            if panel == "fresh" and receipt["selected_frames"] != frames:
                raise ValueError("stream framing")
            receipt.update(
                read_frames=frames, breaks=breaks, from_sec=start, to_sec=end
            )
            store["sessions"].append(receipt)
            for key, block in z.items():
                store[key].extend(block)
            print(
                name,
                day,
                "checked",
                sum(t["state"] == "ok" for t in z["symbols"]),
                "stock sessions",
                flush=True,
            )
    for table in ("sessions", *TABLES):
        write(out / (table + ".csv"), store[table])
    index = {
        k: hashlib.sha256((out / (k + ".csv")).read_bytes()).hexdigest()
        for k in sorted(store)
    }
    (out / "manifest.json").write_text(
        json.dumps(index, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=("fresh", "development"), required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    run(args.panel, args.out.resolve(), args.work.resolve())
