"""Second reader for direct queue measurements. No calls to the C++ implementation.

For an optional independent check, rebuild stock-level counts from staged files.
The dictionary insertion order supplies age. At the end of a time block the
Python reader tests for surviving older orders directly on the remaining queue.
"""

from collections import Counter, defaultdict, OrderedDict
import argparse
import gzip
import os
from pathlib import Path
import struct

from .stage_itch import inventory, read, ROOT

NS = 10**9
START = 34500 * NS
FIELDS = "n quantity bypasses bypass_qty strict strict_qty printed more_aggressive less_aggressive one_cent explicit_price strictly_older printed_bypasses absolute_price_units premarket opening pre_pass open_pass regular_pass post_pass post_pass_qty shared_miss display_only reference_only neither first_exec first_pass first_ref_miss opening_second pass_second half_minute pass_half".split()


def frames(stream):
    left = b""
    while chunk := stream.read(4 << 20):
        data = left + chunk
        p = 0
        while p + 2 <= len(data):
            size = data[p] * 256 + data[p + 1]
            pos = p + 2
            if pos + size > len(data):
                break
            if not 11 <= size <= 512:
                raise ValueError("invalid ITCH frame")
            yield data[pos : pos + size]
            p = pos + size
        left = data[p:]
    if left:
        raise ValueError("trailing bytes")


def collect(src, stop, directory=None):
    symbols = {}
    states = defaultdict(lambda: [False, True])
    prices = defaultdict(dict)
    queues = defaultdict(OrderedDict)
    previously_served = defaultdict(set)
    confirmed = defaultdict(list)
    last = Counter()
    counts = defaultdict(Counter)
    involved = {}
    breaks = set()

    def settle(stock):
        for key, stamp, c, size in confirmed[stock]:
            if any(t < stamp for _, t in queues[stock, key].values()):
                c["strict"] += 1
                c["strict_qty"] += size
        confirmed[stock].clear()

    with gzip.open(src, "rb") as stream:
        for frame in frames(stream):
            k = frame[0]
            sid = frame[1] * 256 + frame[2]
            if k == 82:
                symbols[sid] = frame[11:19].decode("ascii").strip()
                if directory is not None:
                    directory[symbols[sid]] = chr(frame[19])
                continue
            if k == 66:
                breaks.add(frame[11:19])
                continue
            if sid not in symbols or k == 83:
                continue
            stock = symbols[sid]
            t = int.from_bytes(frame[5:11], "big")
            if t > last[stock] and confirmed[stock]:
                settle(stock)
            t = max(t, last[stock])
            last[stock] = t
            if k == 72:
                states[stock][0] = frame[19] == 84
                continue
            if k == 104:
                states[stock][1] = frame[20] == 84
                continue
            if k not in b"AFECXDU":
                continue
            ref = frame[11:19]
            book = prices[stock]
            if k in b"AF":
                side, size, sym, px = struct.unpack_from(">cI8sI", frame, 19)
                if sym.decode().strip() != stock or ref in book:
                    raise ValueError("invalid add")
                price = px if side == b"B" else -px
                queues[stock, price][ref] = (size, t)
                book[ref] = price
                continue
            price = book[ref]
            line = queues[stock, price]
            remaining, birth = line[ref]
            amount = remaining if k in b"DU" else int.from_bytes(frame[19:23], "big")
            if not 0 < amount <= remaining:
                raise ValueError("invalid reduction")
            if k in b"EC":
                involved[frame[23:31]] = stock
                if START <= t < stop and all(states[stock]):
                    change = 0
                    printable = True
                    if k == 67:
                        flag, executed = struct.unpack_from(">cI", frame, 31)
                        change = (executed - abs(price)) * (1 if price > 0 else -1)
                        printable = flag == b"Y"
                    c = counts[stock, int(change != 0), int(len(line) > 1)]
                    c["n"] += 1
                    c["quantity"] += amount
                    c["printed"] += int(printable)
                    c["explicit_price"] += int(k == 67)
                    c["more_aggressive"] += int(change > 0)
                    c["less_aggressive"] += int(change < 0)
                    c["one_cent"] += int(abs(change) == 100)
                    c["absolute_price_units"] += abs(change) * amount
                    c["premarket"] += int(birth < 34200 * NS)
                    c["opening"] += int(34200 * NS <= birth < START)
                    in_first = 34200 * NS <= birth < 34201 * NS
                    c["opening_second"] += in_first
                    head = next(iter(line))
                    c["pass_second"] += in_first and head != ref
                    early = 34200 * NS <= birth < 34230 * NS
                    c["half_minute"] += early
                    c["pass_half"] += early and head != ref
                    # Fixed-length big-endian bytes compare in unsigned numeric order.
                    smallest = min(line)
                    if ref not in previously_served[stock]:
                        c["first_exec"] += 1
                        c["first_pass"] += ref != head
                        c["first_ref_miss"] += ref != smallest
                    if head == smallest:
                        c["shared_miss"] += ref != head
                    elif ref == head:
                        c["display_only"] += 1
                    elif ref == smallest:
                        c["reference_only"] += 1
                    else:
                        c["neither"] += 1
                    if head != ref:
                        c["bypasses"] += 1
                        c["bypass_qty"] += amount
                        c["printed_bypasses"] += int(printable)
                        age = (
                            "pre_pass"
                            if birth < 34200 * NS
                            else "open_pass"
                            if birth < START
                            else "regular_pass"
                        )
                        c[age] += 1
                        if line[head][1] < birth:
                            c["strictly_older"] += 1
                            confirmed[stock].append((price, birth, c, amount))
                        if birth >= START:
                            for prior, (_, stamp) in line.items():
                                if prior == ref:
                                    break
                                if stamp >= START:
                                    c["post_pass"] += 1
                                    c["post_pass_qty"] += amount
                                    break
                previously_served[stock].add(ref)
            if remaining == amount:
                previously_served[stock].discard(ref)
                del book[ref]
                del line[ref]
                if not line:
                    del queues[stock, price]
            else:
                line[ref] = remaining - amount, birth
            if k == 85:
                nxt, size, px = struct.unpack_from(">8sII", frame, 19)
                p = px if price > 0 else -px
                if nxt in book:
                    raise ValueError("duplicate replacement")
                book[nxt] = p
                queues[stock, p][nxt] = size, t

    for stock in symbols.values():
        settle(stock)
    excluded = {involved[m] for m in breaks if m in involved}
    return {k: v for k, v in counts.items() if k[0] not in excluded}


def verify(path, spec, expected, roster=None):
    when = spec["date"]
    directory = {}
    result = collect(
        path, (46500 if spec["close_et"] == "13:00" else 57300) * NS, directory
    )
    if roster is not None:
        expected_listing = {
            r["symbol"]: r["category"]
            for r in roster
            if r["date"] == when and r["state"] != "absent"
        }
        if directory != expected_listing:
            raise ValueError((when, "stock listing differs"))
    target = {
        (x["symbol"], int(x["different"]), int(x["contested"])): x
        for x in expected
        if x["date"] == when
    }
    if set(target) != set(result):
        raise ValueError((when, "support differs"))
    for key, r in target.items():
        for col in FIELDS:
            if int(r[col]) != result[key][col]:
                raise ValueError((when, key, col, r[col], result[key][col]))
    print(
        when,
        sum(r["n"] for r in result.values()),
        len(result) * len(FIELDS),
        "matched",
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--date", choices=sorted(inventory()))
    args = cli.parse_args()
    target = read(ROOT / "evidence/fresh/events.csv")
    roster = read(ROOT / "evidence/fresh/symbols.csv")
    for date, spec in inventory().items():
        if args.date and date != args.date:
            continue
        verify(
            Path(os.environ["STUDY_FRESH"]) / (date + ".itch.gz"), spec, target, roster
        )
