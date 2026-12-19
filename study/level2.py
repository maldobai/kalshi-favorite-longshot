"""Read-only replay of dated two-sided depth files. No trading or network API."""

import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from .eligibility import roster
from .replay import UNIT, write_csv
from .storage import iso, stamp

US = 1_000_000
LEADS = (60, 30, 15)
LAGS = (0, 250, 1000, 5000, 30000)


def units(q):
    u = Decimal(q) * UNIT
    if u != int(u):
        raise ValueError("unexpected level precision")
    return int(u)


class Replay:
    """Price and quantity units are both 1/10,000. Deltas are signed."""

    def __init__(self):
        self.levels = None
        self.clock = -1
        self.backsteps = 0
        self.resets = 0
        self.snapshots = 0
        self.deletes = {k: defaultdict(int) for k in ("yes", "no")}

    def receive(self, t):
        self.backsteps += int(self.clock > t)
        self.clock = max(self.clock, t)

    def replace(self, row, closing=False):
        nxt = {}
        for side in ("yes", "no"):
            p = row[side + "_prices"] or []
            q = row[side + "_sizes"] or []
            if len(p) != len(q):
                raise ValueError("mismatched price ladder")
            book = {units(i): units(v) for i, v in zip(p, q)}
            if len(book) != len(p) or any(
                k < 0 or k > UNIT or size < 0 for k, size in book.items()
            ):
                raise ValueError("invalid snapshot")
            nxt[side] = {k: v for k, v in book.items() if v}
        if closing and nxt != self.levels:
            raise ValueError("depth mismatch at the day boundary")
        if self.levels is not None and not closing:
            self.resets += 1
        self.levels = nxt
        self.snapshots += 1

    def change(self, side, p, d):
        if self.levels is None or side not in self.levels or not 0 <= p <= UNIT:
            raise ValueError("unseeded or invalid update")
        book = self.levels[side]
        val = book.get(p, 0) + d
        if val < 0:
            raise ValueError("negative resting quantity")
        if d < 0:
            self.deletes[side][p] -= d
        if val:
            book[p] = val
        else:
            book.pop(p, None)

    def snapshot(self, deadline):
        if self.levels is None:
            return None
        if self.clock > deadline:
            raise ValueError("future update")
        return dict(
            age=deadline - self.clock,
            epoch=self.resets,
            removals={k: dict(v) for k, v in self.deletes.items()},
            yes=self.levels["yes"].copy(),
            no=self.levels["no"].copy(),
        )


def top(snapshot):
    if snapshot is None or not snapshot["yes"] or not snapshot["no"]:
        return None
    b = max(snapshot["yes"])
    a = UNIT - max(snapshot["no"])
    if not 0 < b < a < UNIT:
        return None
    return b, a, snapshot["yes"][b], snapshot["no"][UNIT - a]


def replay_file(file, ticker, date, deadlines):
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    start = stamp(date + "T00:00:00Z") * US
    stop = start + 86400 * US
    pts = sorted(set(deadlines))
    if not pts or pts[0] < start or pts[-1] >= stop:
        raise ValueError("date mismatch")
    book = Replay()
    idx = 0
    out = {}
    last = None
    count = 0

    def capture(before):
        nonlocal idx
        while idx < len(pts) and pts[idx] < before:
            out[pts[idx]] = book.snapshot(pts[idx])
            idx += 1

    def column(batch, name):
        a = batch[name]
        u = pc.multiply(a, pa.scalar(UNIT, pa.int32()))
        return (
            pc.cast(u, pa.int64()).fill_null(0).to_numpy(zero_copy_only=False).tolist()
        )

    f = pq.ParquetFile(file)
    for chunk in f.iter_batches(batch_size=65536):
        if (
            chunk["market_ticker"].null_count
            or not pc.all(pc.equal(chunk["market_ticker"], ticker)).as_py()
        ):
            raise ValueError("wrong instrument")
        ts = chunk["local_timestamp"]
        if ts.null_count or ts.type.unit != "us":
            raise ValueError("receipt clock missing")
        times = pc.cast(ts, pa.int64()).to_numpy().tolist()
        names = chunk["event_type"].to_pylist()
        sides = chunk["delta_side"].to_pylist()
        pa_px = column(chunk, "delta_price")
        pa_q = column(chunk, "delta_size")
        for k in ("delta_price", "delta_size", "delta_side"):
            bad = pc.and_(
                pc.equal(chunk["event_type"], "orderbook_delta"), pc.is_null(chunk[k])
            )
            if pc.any(bad).as_py():
                raise ValueError("missing delta")
        for j, t in enumerate(times):
            if not start <= t <= stop:
                raise ValueError("outside daily file")
            capture(max(t, book.clock))
            book.receive(t)
            if names[j] == "orderbook_snapshot":
                row = chunk.slice(j, 1).to_pylist()[0]
                closing = t == stop and row["timestamp"] is not None
                book.replace(row, closing)
                last = closing
            elif names[j] == "orderbook_delta":
                book.change(sides[j], pa_px[j], pa_q[j])
                last = False
            else:
                raise ValueError("unknown event type")
            count += 1
    capture(stop + 1)
    if (
        len(out) != len(pts)
        or count != f.metadata.num_rows
        or not book.snapshots
        or not last
    ):
        raise ValueError("incomplete file")
    return out, dict(
        date=date,
        ticker=ticker,
        rows=count,
        snapshots=book.snapshots,
        backsteps=book.backsteps,
        closing=int(bool(last)),
        sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
    )


def plan(root, mirror=False):
    ms = roster("KXNFLGAME")[0]
    if mirror:
        from .schedule import records
        from .replay import ticks

        markets = records("KXNFLGAME")[0]
        for m in ms:
            (x,) = [x for x in markets[m["event"]] if x["ticker"] == m["other"]]
            m.update(
                ticker=x["ticker"],
                other=m["ticker"],
                opened=stamp(x["open_time"]),
                closed=stamp(x["close_time"]),
                settle=stamp(x["settlement_ts"]),
                waiver=x.get("fee_waiver_expiration_time"),
                yes_units=ticks(x["settlement_value_dollars"]),
            )
    available = {p.stem for p in (root / "kac_l2").glob("*/*.parquet")}
    targets = defaultdict(set)
    retained = []
    for m in ms:
        tk = m["ticker"]
        if tk not in available:
            continue
        retained.append(m)
        for lead in LEADS:
            sig = m["clock"] // 60 * 60 - lead * 60
            for ms_elapsed in [0] + [60000 + lag for lag in LAGS] + [120250, 121000]:
                t = sig * US + ms_elapsed * 1000
                targets[tk, iso(t // US)[:10]].add(t)
    return retained, targets


def build(root, dest, mirror=False):
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    meta, tasks = plan(root, mirror)
    rows = []
    print("NFL depth books", len(meta), len(tasks), flush=True)
    for (ticker, date), times in sorted(tasks.items()):
        src = root / "kac_l2" / date / (ticker + ".parquet")
        if not src.is_file():
            raise FileNotFoundError(src)
        target = dest / (date + "_" + ticker + ".json")
        if target.exists():
            d = json.loads(target.read_text())
            if d.get("format") != 2:
                raise ValueError("old depth checkpoint")
            if (
                d["stats"]["sha256"] != hashlib.sha256(src.read_bytes()).hexdigest()
                or set(map(int, d["states"])) != times
            ):
                raise ValueError("stale private L2 cache")
            stats = d["stats"]
        else:
            states, stats = replay_file(src, ticker, date, times)
            tmp = target.with_suffix(".part")
            tmp.write_text(
                json.dumps(
                    dict(format=2, stats=stats, states=states), separators=(",", ":")
                )
            )
            tmp.replace(target)
        rows.append(stats)
        if len(rows) % 20 == 0:
            print(len(rows), "files", flush=True)
    write_csv(dest / "inventory.csv", rows)
    print(
        len(rows), "processed files", sum(x["rows"] for x in rows), "events", flush=True
    )


if __name__ == "__main__":
    import argparse
    import os

    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--mirror", action="store_true")
    args = a.parse_args()
    dest = args.out.resolve()
    if dest.is_relative_to(Path(__file__).resolve().parents[1]) or dest.is_relative_to(
        Path(os.environ["STUDY_NFL"]).resolve()
    ):
        a.error("choose a private work directory outside the repository")
    os.umask(0o077)
    build(Path(os.environ["STUDY_NFL"]), dest, args.mirror)
