"""Check file labels against independent published closes. No eligibility or scoring here."""

import argparse
import gzip
from pathlib import Path

from .stage_itch import frames, CORE
from .withdrawal_data import inputs, jobs

# Unadjusted dollars in 1/10,000 units. Citations and source caveats are in the data guide.
REFERENCE = {
    "20190530": ("20190530", {"AAPL": 1783000, "MSFT": 1257300}),
    "MAY15": ("20260515", {"AAPL": 3002300, "MSFT": 4219200}),
    "MAY18": ("20260518", {"AAPL": 2978400, "MSFT": 4235400}),
}


def cross_info(path):
    mapping = {}
    marks = {}
    with gzip.open(path, "rb") as stream:
        for m in frames(stream):
            if m[0] == 82:
                symbol = m[11:19].strip().decode()
                if symbol in CORE:
                    mapping[m[1:3]] = symbol
            elif m[0] == 81 and m[1:3] in mapping and m[39] in b"OC":
                name = mapping[m[1:3]]
                if name != m[19:27].strip().decode():
                    raise ValueError("cross symbol mismatch")
                key = (name, chr(m[39]))
                if key in marks:
                    raise ValueError("multiple daily crosses")
                marks[key] = int.from_bytes(m[27:31], "big")
    return marks


def check(job):
    source = next(inputs(job))[1]
    proposed, prices = REFERENCE[job.date]
    observations = cross_info(source)
    compared = sum(observations.get((k, "C")) == p for k, p in prices.items())
    open_count = sum((s, "O") in observations for s in CORE)
    close_count = sum((s, "C") in observations for s in CORE)
    if job.date == "20190530":
        psx = next(j for j in jobs() if j.date == job.date and j.venue == "PSX")
        other = cross_info(next(inputs(psx))[1])
        distinct = int(observations != other)
    else:
        distinct = ""
    return dict(
        file=job.sources[0]["file"],
        label=job.date,
        proposed_date=proposed,
        opens=open_count,
        closes=close_count,
        controls=len(prices),
        matched=compared,
        distinct_psx=distinct,
    )


def checks(only=None):
    for job in jobs():
        if (
            job.venue == "Nasdaq"
            and job.date in REFERENCE
            and (not only or only == job.date)
        ):
            yield check(job)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--file-label", choices=sorted(REFERENCE))
    config = cli.parse_args()
    result = list(checks(config.file_label))
    for row in result:
        print(row, flush=True)
    if config.out:
        from .stage_itch import check_folder
        from .withdrawal_panel import write

        check_folder(config.out.parent)
        if config.out.exists():
            raise FileExistsError(config.out)
        write(config.out, result)
