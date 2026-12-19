"""Reconstruct the matched one-second sports sample from pinned local snapshots."""

import json
from collections import defaultdict

from engine.orders import Book

from .replay import CENT, charge
from .schedule import design
from .storage import ROOT, load


def book(rows):
    pairs = set()
    for r in rows:
        if r["ask_price_0"] != r["best_ask"] or r["bid_price_0"] != r["best_bid"]:
            continue
        try:
            pairs.add(
                tuple(
                    int(r[k])
                    for k in ("best_bid", "best_ask", "bid_size_0", "ask_size_0")
                )
            )
        except (ValueError, TypeError):
            return None
    if len(pairs) != 1:
        return None
    b, a, bs, az = pairs.pop()
    if not (0 < b < a < 100 and min(bs, az) > 0):
        return None
    return Book(b * CENT, a * CENT)


def sample(require_second=True):
    root = ROOT / "checks"
    from .provenance import observe

    source_file = root / "depth_tree.json"
    payload = source_file.read_bytes()
    observe(source_file, payload)
    tree = json.loads(payload)
    if tree["sha"] != "aa0d311c2372e99db032e638d48e5a3b096aa64b" or tree["truncated"]:
        raise ValueError("unmatched reference snapshot")
    ids = {r["path"]: r["sha"] for r in tree["tree"]}
    rows = []
    for s in ("KXNBAGAME", "KXNHLGAME", "KXNCAAMBGAME", "KXNCAAWBGAME"):
        for m in design(s)[0]:
            ticker = m["ticker"]
            source = f"{s}/depth/DEPTH_{ticker}.csv"
            if source not in ids:
                continue
            snap = load(root / "sports_bbo" / (ticker + ".json.gz"))
            if snap["sha"] != ids[source]:
                raise ValueError("source mismatch")
            by_time = defaultdict(list)
            for r in snap["rows"]:
                by_time[float(r["ts"])].append(r)
            for timing, t in m["times"].items():
                signal = book(by_time[t])
                entry = book(by_time[t + 1])
                if (
                    not signal
                    or (require_second and not entry)
                    or signal.favorite() is None
                ):
                    continue
                item = dict(
                    series=s,
                    ticker=ticker,
                    timing=timing,
                    signal=t,
                    yes_won=m["yes"],
                    signal_bid=signal.bid,
                    signal_ask=signal.ask,
                    bid=entry.bid if entry else None,
                    ask=entry.ask if entry else None,
                    sampled=[book(by_time[t + s]) for s in (2, 3, 4, 5, 57, 58, 59)],
                )
                for tag, y in zip("fu", (signal.favorite(), not signal.favorite())):
                    if not entry:
                        continue
                    ask = entry.side(y).ask
                    item[tag + "_ask"] = ask
                    item[tag + "_fee"] = charge(ask, 100, CENT)
                item["entry60"] = book(by_time[t + 60])
                item["meta"] = dict(m, yes_units=m["yes"] * 10000)
                rows.append(item)
    if require_second and len(rows) != 672:
        raise ValueError("depth cohort changed")
    return rows
