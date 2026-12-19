"""Local archive layout. The dataset is mounted by the reader, never retrieved."""

import datetime as dt
import gzip
import json
import os
from pathlib import Path

ROOT = Path(os.environ.get("STUDY_ARCHIVE", "private")).resolve()
RAW = ROOT / "inputs"


def load(path):
    from .provenance import observe

    with gzip.open(path, "rb") as f:
        payload = f.read()
    observe(path, payload)
    return json.loads(payload)


def stamp(s):
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.UTC).isoformat().replace("+00:00", "Z")


def path(m):
    if any(
        Path(m[k]).name != m[k] or m[k] in ("", ".", "..") for k in ("series", "ticker")
    ):
        raise ValueError("malformed market or series")
    return RAW / m["series"] / "quotes" / (m["ticker"] + ".json.gz")


def want(m):
    return {t + x for t in m["times"].values() for x in (0, 60, 120)}
