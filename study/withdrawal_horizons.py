"""A horizon sensitivity on the original Nasdaq dates. No new sample selection."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .withdrawal_check import group, pick, require
from .withdrawal_data import (
    CORE,
    check_folder,
    compile_program,
    jobs,
    read,
    verify_inputs,
)
from .withdrawal_panel import write

KEEP = {"total", "hidden", "status_total", "status", "one_s", "exact", "balance"}
HORIZONS = (1, 5, 15, 60, 300)
FIELDS = "n shares hits filled low high invalid wrong_qty open open_hits fp fn".split()


def run(work, out):
    work = check_folder(work)
    check_folder(out.parent)
    if out.exists():
        raise ValueError("use a new horizons file")
    records = []
    with TemporaryDirectory(dir=work) as temp:
        path = Path(temp)
        exe = compile_program("withdrawal_replay", path)
        for job in jobs():
            if job.family != "initial":
                continue
            files, details = verify_inputs(job)
            for secs in HORIZONS:
                args = [
                    exe,
                    "--horizon-seconds",
                    str(secs),
                    "itch",
                    path,
                    str(job.stop),
                    "1",
                    *files,
                    *CORE,
                ]
                raw = subprocess.check_output(args, text=True)
                require(
                    int(raw.split(",")[0]) == details[0]["selected_frames"],
                    "message count",
                )
                selected = pick(read(path / "estimates.csv"), sample="primary")
                for (m, k), rows in sorted(
                    group(selected, ("service", "info")).items()
                ):
                    if k not in KEEP or m == "whole":
                        continue
                    records.append(
                        dict(
                            date=job.date,
                            seconds=secs,
                            service=m,
                            info=k,
                            **{
                                field: sum(int(r[field]) for r in rows)
                                for field in FIELDS
                            },
                        )
                    )
            print(job.date, "horizons complete", flush=True)
    write(out, records)


def validate(path, data):
    h = read(path)
    for r in h:
        for k in FIELDS + ["seconds"]:
            r[k] = int(r[k])
    days = sorted({row["date"] for row in data["cells"] if row["family"] == "initial"})
    require(
        len(h) == len(days) * len(HORIZONS) * len(KEEP) * 2, "sensitivity inventory"
    )
    for (m, k, d), rows in group(h, ("service", "info", "date")).items():
        by = {v["seconds"]: v for v in rows}
        require(set(by) == set(HORIZONS) and len(rows) == len(HORIZONS), "horizon grid")
        target = pick(
            data["cells"],
            family="initial",
            group="core",
            date=d,
            sample="primary",
            service=m,
            info=k,
        )
        require(
            len(target) == 1 and all(by[60][x] == target[0][x] for x in FIELDS),
            "60-second control",
        )
        for v in ("n", "shares"):
            require(len({r[v] for r in rows}) == 1, "selection changes with horizon")
        for v in ("filled", "hits"):
            require(
                [by[w][v] for w in HORIZONS] == sorted(r[v] for r in rows),
                "invalid cumulative label",
            )
        if k == "status":
            r = pick(h, service=m, info="one_s", seconds=1, date=d)[0]
            require(all(r[f] == by[1][f] for f in FIELDS), "one-second clock status")
    return h


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cfg = cli.parse_args()
    run(cfg.work, cfg.out)
