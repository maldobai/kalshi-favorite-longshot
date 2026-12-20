"""Separate recorder check on one day of 15-minute contracts. No network input."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import numpy as np

from .paths import Window, top, restore
from .schedule import records
from .storage import stamp, iso
from .replay import UNIT, ticks

DAY = stamp("2026-10-25T00:00:00Z")
NS = 10**9
SOURCES = {
    "book": "btc_discovery/terminal_queue/raw/oct25-l2.parquet",
    "trades": "btc_discovery/sweep_bids/raw/oct25-trades.parquet",
    "incidents": "btc_settlement/data/incidents.parquet",
}


def fixed(a):
    v = a * UNIT
    if not np.allclose(np.rint(v), v, rtol=0, atol=1e-4):
        raise ValueError("unexpected quantity or price scale")
    return np.rint(v).astype(np.int64)


def millisecond(ts):
    # This archive serializes millisecond epochs with up to 256 ns of noise.
    z = (ts + 500000) // 1000000
    if len(ts) and np.max(np.abs(z * 1000000 - ts)) > 1000:
        raise ValueError("venue times are not millisecond epochs")
    return z


def book_rows(received, venue, entry, *, original_buffer=False):
    """Use the union of the receipt and exchange periods for retrospective replay.

    The signal and submitted price still use only receipts by their own
    respective deadlines. Never censor a valid exchange-time reduction just
    because the collector stored it after the end of a fixed receipt buffer.
    """
    if original_buffer:
        return received < entry + 245 * NS
    cutoff = entry + 242 * NS
    return (received < cutoff) | ((venue > 0) & (venue < cutoff))


def sorted_batches(path, meta, book, *, original_buffer=False):
    """Split large parquet batches by instrument, keeping physical file order."""
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    for batch in pf.iter_batches(batch_size=131072):
        enc = pc.dictionary_encode(batch["ticker"])
        loc = enc.indices.to_numpy()
        recv = batch["ts_recv"].cast("int64").to_numpy()
        venue = pc.fill_null(batch["ts_venue"].cast("int64"), 0).to_numpy()
        for idx, tk in enumerate(enc.dictionary.to_pylist()):
            if tk not in meta:
                continue
            ts = meta[tk][0] * NS
            mask = loc == idx
            if book:
                mask &= book_rows(recv, venue, ts, original_buffer=original_buffer)
            else:
                mask &= (venue >= ts) & (venue < ts + 242 * NS)
            ix = np.flatnonzero(mask)
            if not len(ix):
                continue
            source = pc.take(batch, ix)
            side = source["side" if book else "taker_side"]
            yes = pc.fill_null(pc.equal(side, "yes"), False).to_numpy(
                zero_copy_only=False
            )
            no = pc.fill_null(pc.equal(side, "no"), False).to_numpy(
                zero_copy_only=False
            )
            px = fixed(
                pc.fill_null(source["price" if book else "yes_price"], 0.0).to_numpy()
            )
            qty = fixed(pc.fill_null(source["size"], 0.0).to_numpy())
            t = millisecond(venue[ix]) - ts // 1000000
            if book:
                snap = source["is_snapshot"].to_numpy(zero_copy_only=False)
                if np.any((~snap) & ((venue[ix] == 0) | ~(yes | no))) or np.any(
                    (px <= 0) & ~snap
                ):
                    raise ValueError("incomplete book event")
                yield (
                    tk,
                    (
                        (recv[ix] - ts),
                        t,
                        np.where(yes, px, -px).astype(np.int32),
                        qty,
                        snap,
                        pc.fill_null(source["seq"], -1).to_numpy(),
                    ),
                )
            else:
                if not (
                    np.all(yes | no) and np.all((qty > 0) & (px > 0) & (px < UNIT))
                ):
                    raise ValueError("invalid archived print")
                yield (
                    tk,
                    (
                        t,
                        np.where(yes, px - UNIT, px),
                        qty,
                        source["trade_id"].to_pylist(),
                    ),
                )


def book_before(rel, change, qty, snap, seq, limit):
    """Latest full replacement plus subsequent signed deltas up to receipt cutoff."""
    last = int(np.searchsorted(rel, limit, side="right"))
    starts = np.flatnonzero(snap[:last])
    if not len(starts):
        return None, None
    j = int(starts[-1])
    while j > 0 and snap[j - 1] and rel[j - 1] == rel[j] and seq[j - 1] == seq[j]:
        j -= 1
    px = change[j:last]
    count = qty[j:last]
    # Prefix sums at a price are integer operations. Never treat a zero quote as depth.
    levels = np.zeros(2 * UNIT + 1, dtype=np.int64)
    np.add.at(levels, px + UNIT, count)
    if levels.min() < 0:
        return None, None
    ix = np.flatnonzero(levels)
    state = restore({"yes": {}, "no": {}}, ix - UNIT, levels[ix])
    return state, j


def windows(root, *, original_buffer=False):
    import pyarrow.parquet as pq

    root = Path(root)
    sources = {k: root / name for k, name in SOURCES.items()}
    stats = Counter()
    audit = {}
    for k, p in sources.items():
        if not p.is_file():
            raise FileNotFoundError(p)
        audit[k] = dict(
            sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            rows=pq.ParquetFile(p).metadata.num_rows,
        )
    incident = {
        int(x["hour_start"].timestamp())
        for x in pq.ParquetFile(sources["incidents"]).read().to_pylist()
    }
    meta = {}
    for listing in records("KXBTC15M")[0].values():
        for r in listing:
            op = stamp(r["open_time"])
            if not DAY <= op < DAY + 86400:
                continue
            stats["intended"] += 1
            if op // 3600 * 3600 in incident:
                stats["incident"] += 1
                continue
            if stamp(r["close_time"]) - op != 900 or r["result"] not in ("yes", "no"):
                raise ValueError("unexpected session")
            meta[r["ticker"]] = (op + 360, ticks(r["settlement_value_dollars"]))
    if (
        len(meta) != 92
        or len(set(x[0] for x in meta.values())) != 92
        or stats["intended"] != 96
    ):
        raise ValueError("Bitcoin calendar")
    bundles = defaultdict(list)
    for tk, item in sorted_batches(
        sources["book"], meta, True, original_buffer=original_buffer
    ):
        bundles[tk].append(item)
    data = {}
    for tk, (entry, payout) in meta.items():
        if tk not in bundles:
            raise ValueError("missing day segment")
        recv, t, px, qty, snap, seq = (np.concatenate(x) for x in zip(*bundles.pop(tk)))
        # Files contain multiple instruments. Only within-instrument ordering matters.
        stats["receipt_backsteps"] += int((np.diff(recv) < 0).sum())
        np.maximum.accumulate(recv, out=recv)
        sign, j = book_before(recv, px, qty, snap, seq, -60 * NS)
        initial, k = book_before(recv, px, qty, snap, seq, 0)
        invalid = initial is None
        if k is not None:
            stats["seeded"] += 1
        span = recv >= -3 * NS
        if original_buffer:
            span &= recv <= 244 * NS
        else:
            late = (recv > 244 * NS) & ~snap & (t >= 0) & (t < 242000)
            stats["late_book_updates"] += int(late.sum())
            stats["late_contracts"] += int(late.any())
            stats["late_after_read_cutoff"] += int((late & (recv >= 245 * NS)).sum())
        delta = span & ~snap
        if np.any((~span) & ~snap & (t >= 0) & (t < 242000)):
            invalid = True
        if k is not None and np.any((recv > recv[k]) & (recv <= 0) & (t > 0) & ~snap):
            stats["future_seed"] += 1
            invalid = True
        resets = tuple((recv[span & snap] // 1000).tolist())
        if np.any((recv[delta] <= 0) & (t[delta] > 250)):
            invalid = True
        # A session reset without a complete replacement is not a reliable path.
        ixs = np.flatnonzero(delta)
        if len(ixs) > 1 and np.any((np.diff(seq[ixs]) < 0) & (recv[ixs[1:]] > 0)):
            resets += tuple((recv[ixs[1:][np.diff(seq[ixs]) < 0]] // 1000).tolist())
        # No block label in this source. This is an all-print diagnostic.
        data[tk] = Window(
            tk,
            iso(entry)[:10],
            "bitcoin",
            5,
            top(sign),
            initial,
            payout,
            0,
            t[delta],
            (recv[delta] + 999) // 1000,
            px[delta],
            qty[delta],
            [],
            resets,
            invalid,
        )
    ids = set()
    for tk, (t, prices, qty, ident) in sorted_batches(sources["trades"], meta, False):
        if len(set(ident)) != len(ident) or not ids.isdisjoint(ident):
            raise ValueError("duplicated trade ID")
        ids.update(ident)
        data[tk].trades.extend(
            (int(m), int(p), int(q), int(m) * 1000) for m, p, q in zip(t, prices, qty)
        )
    stats["archived_trades_in_buffer"] = len(ids)
    if any(not w.trades for w in data.values()):
        raise ValueError("empty trade partition")
    return list(data.values()), dict(files=audit, **stats)
