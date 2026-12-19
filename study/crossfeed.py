"""Check replayed prices and sizes against a second recorder on the single overlap day."""

import hashlib
from pathlib import Path

from .level2 import top
from .provenance import observe

SHA256 = "9a06dec94e0138d02f24734357b39987dc39b3cc0c144ba1796ad6a5e79b4deb"
DAY = "2026-10-25"


def load_quotes(nfl, cache):
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    file = Path(nfl) / "quotes_oct25.parquet"
    payload = file.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError("unmatched top-of-book source")
    observe(file, payload)
    data = pq.ParquetFile(pa.BufferReader(payload)).read()
    result = {}
    counts = dict(tickers=0, matched=0, prices=0, prices_and_sizes=0)
    for (ticker, day), checkpoints in cache.items():
        if day != DAY:
            continue
        counts["tickers"] += 1
        sub = data.filter(pc.equal(data["ticker"], ticker))
        ts = sub["ts_recv"]
        if ts.null_count or ts.type.unit != "ns" or ts.type.tz != "UTC":
            raise ValueError("expected receipt times in UTC nanoseconds")
        clock = ts.cast(pa.int64()).to_numpy()
        order = np.argsort(clock, kind="stable")
        ordered = clock[order]
        for time, state in checkpoints.items():
            # Keep nanosecond precision. A quote one nanosecond later is ineligible.
            j = np.searchsorted(ordered, time * 1000, side="right") - 1
            if j < 0:
                raise ValueError("missing validation quote")
            q = tuple(
                round(sub[col][int(order[j])].as_py() * 10000)
                for col in ("yes_bid", "yes_ask", "yes_bid_size", "yes_ask_size")
            )
            result[ticker, time] = q
            counts["matched"] += 1
            counts["prices"] += int(q[:2] == top(state)[:2])
            counts["prices_and_sizes"] += int(q == top(state))
    return result, counts
