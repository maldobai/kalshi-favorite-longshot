"""Independent Python audit of quantities and marks on selected ITCH and TAQ files.

Uses a sorted list for each side, one price-spell log and an explicit timestamp
search for each mark. Never calls the production C++ model. The free lower uses
minimum depth. Mixed service uses a prefix minimum and an allocation in shares.
"""

import argparse
import gzip
import struct
from bisect import bisect_left, insort
from collections import Counter, defaultdict, deque

from .stage_itch import frames, CORE, ROOT, read
from .withdrawal_data import inputs, jobs

NS = 10**9
OPEN = 34500 * NS
INTERVAL = 60 * NS
MODES = ("hidden", "status", "one_s", "exact", "balance")
FIELDS = "n shares hits filled low high open open_hits invalid wrong_qty marked marked_shares notional marked_filled marked_low marked_high actual execution left right credit_left credit_right".split()


WHOLE = ("hidden", "status", "one_s", "ms100", "ms1", "exact")


def individual(trail, start, stop, s, when, retire, strict):
    """First find feasible future balances. Then intersect with a forward
    bitset of execution sums. The reverse pass uses outstanding shares,
    the forward pass uses shares executed. Identities play no part here."""
    all_sizes = (1 << (s + 1)) - 1
    suffix = all_sizes
    # For an ITCH cancel, a zero balance after the reduction is allowed.
    compatible = {}
    for j in range(stop - 1, start - 1, -1):
        _, _, depth, n, kind, _ = trail[j]
        if depth < s:
            suffix &= (1 << (depth + 1)) - 1
        if n > s or kind == "I":
            continue
        if kind == "D":
            suffix |= 1 << n
        else:
            prior = (suffix & ~1 if kind == "X" and strict else suffix) << n
            if kind == "X":
                compatible[j] = prior & all_sizes
            suffix = (suffix | prior) & all_sizes
    possible = 1
    allowed = [0] * 6
    for j in range(start, stop):
        stamp, _, depth, n, kind, _ = trail[j]
        if kind == "I":
            continue
        if n <= s:
            if kind in "OF":
                possible = (possible | possible << n) & all_sizes
            else:
                if kind == "D":
                    ok = possible & (1 << (s - n))
                else:
                    # Suffix is indexed by balance. Reflect those bits about S.
                    v = compatible[j]
                    if not v:
                        ok = 0
                    else:
                        reflected = int(format(v, "0" + str(s + 1) + "b")[::-1], 2)
                        ok = possible & reflected
                if ok:
                    allowed[0] |= ok
                    if retire >= 0:
                        allowed[1] |= ok
                        for rank, h in enumerate((NS, NS // 10, NS // 1000), 2):
                            if (stamp - when) // h == (trail[retire][0] - when) // h:
                                allowed[rank] |= ok
                        if j == retire:
                            allowed[5] |= ok
        if depth < s:
            possible &= ~((1 << (s - depth)) - 1)
        if not possible:
            break
    allowed[0] |= possible
    if retire < 0:
        allowed[1:] = [possible] * 5
    return [
        ((a & -a).bit_length() - 1, a.bit_length() - 1) if a else (1, 0)
        for a in allowed
    ]


def audit_one(trail, slot, until, tag, initial, when, quote, ledger, strict=False):
    # The amount of old inventory does not include the tagged order.
    start = slot
    stop = len(trail)
    retire = -1
    actual = paid = 0
    for j in range(start, stop):
        t, who, depth, size, kind, gap = trail[j]
        if t >= until:
            stop = j
            break
        if tag != who or retire >= 0:
            continue
        if kind in "DX":
            retire = j
        else:
            if kind not in "OF":
                raise ValueError("identifier reappeared")
            actual += size
            paid += gap * size
    # Lower/upper attainable fill amount at an admissible cancellation.
    bracket = (trail[retire][0] - when) // NS if retire >= 0 else -1
    methods = []
    for front, label in [(False, "free"), (True, "mixed")]:
        min_depth = initial
        S = trail[slot - 1][3]
        earlier = initial - S
        balance = S
        total_ordinary = 0
        valid = True
        lo, hi = S + 1, -1
        tl, th = S + 1, -1
        exact = (1, 0)
        amount = (1, 0)
        for j in range(start, stop):
            t, who, depth, size, kind, gap = trail[j]
            if kind == "I":
                continue
            if kind in "DX":
                a = max(0, min(S, S + total_ordinary - min_depth))
                b = min(S - 1, S - balance)
                if a <= b:
                    lo = min(lo, a)
                    hi = max(hi, b)
                    if retire >= 0 and (t - when) // NS == bracket:
                        tl = min(tl, a)
                        th = max(th, b)
                    if j == retire:
                        exact = (a, b)
                        qty = S - size
                        amount = (max(a, qty if kind == "D" else 0), min(b, qty))
                earlier = max(0, earlier - size)
                if depth < balance:
                    valid = False
                    break
            elif kind == "O" and front:
                balance = max(0, balance - max(0, size - earlier))
                earlier = max(0, earlier - size)
                total_ordinary += size
            else:
                earlier = max(0, earlier - max(0, size - balance))
                balance = max(0, balance - size)
            min_depth = min(min_depth, depth + total_ordinary)
        last = (
            (max(0, min(S, S + total_ordinary - min_depth)), S - balance)
            if valid
            else (S + 1, -1)
        )
        unrestricted = (min(lo, last[0]), max(hi, last[1]))
        if retire < 0:
            cases = (unrestricted, last, last, last, last)
        else:
            cases = (unrestricted, (lo, hi), (tl, th), exact, amount)
        methods.append((label, MODES, cases))
    methods.append(
        ("whole", WHOLE, individual(trail, start, stop, S, when, retire, strict))
    )
    for label, scheme, cases in methods:
        for key, (a, b) in zip(scheme, cases, strict=True):
            impossible = a > b
            if impossible:
                a, b = 0, S
            values = ledger[label, key]
            doubt = a == 0 and b > 0
            facts = [
                1,
                S,
                actual > 0,
                actual,
                a,
                b,
                doubt,
                doubt and actual > 0,
                impossible,
                actual < a or actual > b,
            ]
            if quote:
                price, m2 = quote
                facts.extend(
                    (
                        1,
                        S,
                        S * price,
                        actual,
                        a,
                        b,
                        m2 * actual,
                        m2 * actual - 2 * paid,
                        min(m2 * a, m2 * b),
                        max(m2 * a, m2 * b),
                        min((m2 + 60) * a, (m2 + 60) * b),
                        max((m2 + 60) * a, (m2 + 60) * b),
                    )
                )
            for k, x in enumerate(facts):
                values[k] += x


class Tracker:
    def __init__(self, end, strict=False, tag=True):
        self.tag = tag
        self.strict = strict
        self.upper = end
        self.ladders = [[], []]
        self.orders = {}
        self.volume = defaultdict(int)
        self.logs = {}
        self.submissions = deque()
        self.latest = {}
        self.bbo = []
        self.last = [-1, -1]
        self.epoch = 0
        self.available = False
        self.operational = True
        self.t = 0

    def ok(self):
        b, a = self.ladders
        return bool(self.available and self.operational and b and a and b[-1] < -a[-1])

    def mark(self):
        val = self.ladders[0][-1] - self.ladders[1][-1] if self.ok() else 0
        if not self.bbo or self.bbo[-1][1:] != (val, self.epoch):
            self.bbo.append((self.t, val, self.epoch))

    def reset(self):
        self.epoch += 1
        self.logs.clear()

    def change(self, ref, px, n, kind, gap=0, eligible=True):
        act = kind == "I"
        public = OPEN <= self.t < self.upper
        side = int(px < 0)
        ladder = self.ladders[side]
        prior = self.volume[px]
        pick = (
            self.tag
            and public
            and eligible
            and act
            and self.last[side] != self.t // NS
            and self.ok()
            and ladder[-1] == px
        )
        if act and not prior:
            insort(ladder, px)
            if len(ladder) > 10 and px > ladder[-11]:
                self.logs.pop(ladder[-11], None)
        if not act and prior == n:
            ladder.pop(bisect_left(ladder, px))
        self.volume[px] += n if act else -n
        current = self.volume[px]
        if current < 0:
            raise ValueError("invalid stock")
        if pick:
            if prior <= 0:
                raise ValueError("join without resting depth")
            self.last[side] = self.t // NS
            self.logs.setdefault(px, [])
            self.latest[px] = self.t
        if px in self.logs and public:
            pile = self.logs[px]
            pile.append((self.t, ref, current, n, kind, gap))
            if pick:
                self.submissions.append(
                    (
                        pile,
                        len(pile),
                        self.t + INTERVAL,
                        ref,
                        current,
                        self.t,
                        px,
                        self.epoch,
                    )
                )
            if current == 0:
                self.logs.pop(px)

    def perform(self, out, now=None):
        while self.submissions and (now is None or self.submissions[0][2] <= now):
            pile, begin, stop, ref, total, t, key, epoch = self.submissions.popleft()
            if self.latest[key] == t and self.logs.get(key) is pile:
                del self.logs[key]
            j = bisect_left(self.bbo, (stop,)) - 1
            mark = None
            if (
                stop <= self.upper
                and j >= 0
                and self.bbo[j][2] == epoch
                and self.bbo[j][1] > 0
            ):
                mark = (
                    abs(key),
                    (self.bbo[j][1] - 2 * abs(key)) * (1 if key > 0 else -1),
                )
            audit_one(pile, begin, stop, ref, total, t, mark, out, self.strict)


def measure(job):
    # Advance separately by stock and retain only the necessary
    # price spells in memory, never write an order identifier.
    data = defaultdict(lambda: [0] * len(FIELDS))
    streams = {}
    p = next(inputs(job))[1]
    t = job.stop * NS
    involved = set()
    broken = set()
    with gzip.open(p, "rb") as f:
        for m in frames(f):
            code = m[0]
            loc = m[1:3]
            if code == 82:
                name = m[11:19].strip().decode()
                if name in CORE:
                    streams[loc] = (name, Tracker(t))
                continue
            if code == 66:
                broken.add(m[11:19])
                continue
            if loc not in streams or code not in b"AFECXDUHhQ":
                continue
            name, b = streams[loc]
            stamp = int.from_bytes(m[5:11], "big")
            if b.submissions and b.submissions[0][2] <= stamp:
                b.perform(data, stamp)
            b.t = max(stamp, b.t)
            if b.t >= t:
                continue
            if code in b"HhQ":
                b.reset()
                if code == 72:
                    b.available = m[19] == 84
                if code == 104:
                    b.operational = m[20] == 84
            else:
                ref = m[11:19]
                if code in b"AF":
                    side, n, stock, price = struct.unpack_from(">cI8sI", m, 19)
                    price = price if side == b"B" else -price
                    if ref in b.orders:
                        raise ValueError("duplicate ID")
                    b.orders[ref] = (price, n)
                    b.change(ref, price, n, "I")
                else:
                    price, left = b.orders[ref]
                    if code == 85:
                        rid, nx, np = struct.unpack_from(">8sII", m, 19)
                        np = np if price > 0 else -np
                        admit = (
                            b.ok()
                            and b.ladders[int(price < 0)][-1] == np
                            and np != price
                        )
                    delta = left if code in b"DU" else int.from_bytes(m[19:23], "big")
                    if not 0 < delta <= left:
                        raise ValueError("unexpected decrement")
                    kind = "D" if code in b"DU" else "X"
                    gap = 0
                    if code in b"EC":
                        involved.add(m[23:31])
                        if code == 67:
                            gap = (int.from_bytes(m[32:36], "big") - abs(price)) * (
                                1 if price > 0 else -1
                            )
                        kind = "F" if gap else "O"
                    b.change(ref, price, delta, kind, gap)
                    if left == delta:
                        del b.orders[ref]
                    else:
                        b.orders[ref] = (price, left - delta)
                    if code == 85:
                        b.orders[rid] = (np, nx)
                        b.change(rid, np, nx, "I", eligible=admit)
            b.mark()
    if involved & broken:
        raise ValueError("trade break in reference sample")
    for stock, tr in streams.values():
        tr.perform(data)
    return {(k1, k2): dict(zip(FIELDS, x)) for (k1, k2), x in data.items()}


def taq(job, snapshots=None):
    """Separate CSV reconstruction using signed prices and a direct allocation walk."""
    import csv
    from decimal import Decimal

    def price(value):
        v = Decimal(value) * 10000
        if v != int(v):
            raise ValueError("tick precision")
        return int(v)

    data = {}
    last = defaultdict(int)
    excluded = set()
    indicators = {s: defaultdict(lambda: [0] * len(FIELDS)) for s in job.roster}
    for _, file, _ in inputs(job):
        with gzip.open(file, "rt", newline="") as src:
            for line in csv.reader(src):
                kind = int(line[0])
                if kind == 3:
                    if line[2] in job.roster:
                        if line[2] in data:
                            raise ValueError("duplicate security")
                        data[line[2]] = Tracker(
                            job.stop * NS, strict=True, tag=snapshots is None
                        )
                        if snapshots is not None:
                            snapshots.add(line[2], int(line[7]))
                    continue
                col = (
                    4
                    if kind in (105, 106) and line[3] not in data and line[4] in data
                    else 3
                )
                name = line[col]
                if name not in data or name in excluded:
                    continue
                seq = int(line[col + 1])
                if last[name] + 1 != seq or kind in (106, 112):
                    excluded.add(name)
                    continue
                last[name] = seq
                tr = data[name]
                h, m, s = line[2].split(":")
                t = (3600 * int(h) + 60 * int(m)) * NS + int(Decimal(s) * NS)
                if snapshots is not None:
                    snapshots.advance(name, t, tr)
                if tr.submissions and tr.submissions[0][2] <= t:
                    tr.perform(indicators[name], t)
                tr.t = max(t, tr.t)
                if t >= job.stop * NS:
                    continue
                if kind == 34:
                    old = tr.available and tr.operational
                    tr.available = line[13] == "O"
                    if line[5] in ("4", "6"):
                        tr.operational = False
                    if line[5] == "5":
                        tr.operational = True
                    if line[5] == "O":
                        tr.operational = line[6] in ("~", "")
                    if old != (tr.available and tr.operational):
                        tr.reset()
                elif kind == 111:
                    tr.reset()
                elif kind == 100:
                    ref = line[5]
                    px = price(line[6]) * (1 if line[8] == "B" else -1)
                    qty = int(line[7])
                    if not px or ref in tr.orders:
                        excluded.add(name)
                        continue
                    tr.orders[ref] = (px, qty)
                    tr.change(ref, px, qty, "I")
                elif kind in (101, 102, 103, 104):
                    ref = line[5]
                    if ref not in tr.orders:
                        excluded.add(name)
                        continue
                    key, old = tr.orders[ref]
                    if kind == 103:
                        if line[12] in ("O", "5", "6"):
                            tr.reset()
                        q = int(line[8])
                        gap = (price(line[7]) - abs(key)) * (1 if key > 0 else -1)
                        if not 0 < q <= old:
                            excluded.add(name)
                            continue
                        tr.change(ref, key, q, "F" if gap else "O", gap)
                        if q == old:
                            del tr.orders[ref]
                        else:
                            tr.orders[ref] = key, old - q
                    elif kind == 102:
                        tr.change(ref, key, old, "D")
                        del tr.orders[ref]
                    else:
                        new = line[6] if kind == 104 else ref
                        k = 7 if kind == 104 else 6
                        px = price(line[k]) * (1 if key > 0 else -1)
                        qty = int(line[k + 1])
                        if (
                            kind == 101
                            and qty
                            and px == key
                            and qty <= old
                            and line[8] != "1"
                        ):
                            if qty < old:
                                tr.change(ref, key, old - qty, "X")
                            tr.orders[ref] = key, qty
                        else:
                            admit = (
                                tr.ok()
                                and tr.ladders[int(key < 0)][-1] == px
                                and px != key
                            )
                            tr.change(ref, key, old, "D")
                            del tr.orders[ref]
                            if qty:
                                if not px or new in tr.orders:
                                    excluded.add(name)
                                    continue
                                tr.orders[new] = px, qty
                                tr.change(new, px, qty, "I", eligible=admit)
                if snapshots is None:
                    tr.mark()
    if snapshots is not None:
        for name, tr in data.items():
            snapshots.advance(name, job.stop * NS, tr)
        return excluded
    table = defaultdict(Counter)
    for name, tr in data.items():
        if name in excluded:
            continue
        tr.perform(indicators[name])
        for (mode, key), values in indicators[name].items():
            table[job.group(name), mode, key].update(dict(zip(FIELDS, values)))
    return table


def verify(job, rows):
    checks = (
        taq(job)
        if job.format == "taq"
        else {("core", m, k): r for (m, k), r in measure(job).items()}
    )
    n = 0
    cmp = 0
    for (group, mode, key), row in checks.items():
        match = [
            r
            for r in rows
            if r["family"] == job.family
            and r["date"] == job.date
            and r["venue"] == job.venue
            and r["group"] == group
            and r["sample"] == "primary"
            and r["service"] == mode
            and r["info"] == key
        ]
        if len(match) != 1:
            raise ValueError("no unique cell")
        for k, v in row.items():
            if v != int(match[0][k]):
                raise ValueError((job.key, group, mode, key, k, v, match[0][k]))
            cmp += 1
        if mode == "free" and key == "hidden":
            n += row["n"]
    expected = {
        r["group"]
        for r in rows
        if r["family"] == job.family
        and r["date"] == job.date
        and r["venue"] == job.venue
        and r["sample"] == "primary"
        and r["group"] != "common"
        and (job.format == "taq" or r["group"] == "core")
    }
    if not expected or cmp != len(expected) * len(FIELDS) * (
        2 * len(MODES) + len(WHOLE)
    ):
        raise ValueError("incomplete comparisons")
    print(job.key, n, cmp, "matched", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    chosen = [
        j
        for j in jobs()
        if j.family in ("initial", "month_day", "matched", "march", "july")
        and (not args.date or j.date == args.date)
    ]
    if not chosen:
        parser.error("unknown stock session")
    rows = read(ROOT / "evidence/withdrawal/cells.csv")
    if args.jobs < 1:
        parser.error("use at least one worker")
    if args.jobs == 1:
        for job in chosen:
            verify(job, rows)
    else:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=min(len(chosen), args.jobs)) as pool:
            tasks = [
                pool.submit(
                    verify,
                    j,
                    [r for r in rows if r["date"] == j.date and r["venue"] == j.venue],
                )
                for j in chosen
            ]
            for task in tasks:
                task.result()
