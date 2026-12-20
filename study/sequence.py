"""Terminal depth versus message order, on the same observations and stopping rule.

Only the observation builder sees an order identifier. Classification takes
signed price changes and visible trade flags. No estimator uses a later outcome.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
import numpy as np

NS = 10**9
HORIZONS = (1, 5, 15, 60)
OPEN = 34200 * NS
CLOSE = 57600 * NS
RULES = (
    "totals",
    "empty",
    "terminal",
    "minimum",
    "legacy",
    "intersection",
    "lower_only",
    "upper_only",
    "min_last",
    "path",
)


def indicators(q, s, adds, removals, trades, depth, terminal):
    """Binary first-unit implications. Inputs are cumulative, in event order.

    q is initial depth ahead. s is the known tagged size (0 for a virtual
    position). Stop before any cancellation of the tag. Terminal is a separate
    reading of final depth for the order-free benchmark.
    """
    last = len(removals) - 1
    if q <= 0 or s < 0:
        raise ValueError("invalid queue")
    if last < 0:
        if q + s != terminal:
            raise ValueError("unexplained depth change")
        return {name: (False, False) for name in RULES}
    a = int(trades[-1])
    r = int(removals[-1])
    if terminal != q + s + int(adds[-1]) - r or depth[-1] != terminal:
        raise ValueError("terminal accounting")
    # Only totals and the last displayed amount enter the benchmark.
    base = a > q
    high = a > 0 and r > q
    end = base or terminal < s
    smallest = base or np.min(depth) < s
    # Conditional on no first fill, s units of the tag must still be visible.
    # The peak of cancellations minus additions identifies an extra lower hit.
    pressure = np.max(removals - trades - adds)
    low = base or a + pressure > q
    old = base or a + pressure > q + s
    # Total removals through the final execution, excluding later cancellations.
    last_trade = trades.searchsorted(a) if a else -1
    upper = bool(a and removals[last_trade] > q)
    if not (base <= end <= smallest <= low and base <= old <= low and upper <= high):
        raise ArithmeticError("not nested")
    return dict(
        totals=(base, high),
        empty=(base or (s > 0 and terminal == 0), high),
        terminal=(end, high),
        minimum=(smallest, high),
        legacy=(old, upper),
        intersection=(old or end, upper),
        lower_only=(low, high),
        upper_only=(end, upper),
        min_last=(smallest, upper),
        path=(low, upper),
    )


def compatible(q, s, qty, kind, level):
    """Is there a FIFO allocation if anonymous cancellations can be split?

    'front' is the smallest attainable combined stock of older shares and
    unfilled tag shares. No cancellation can remove the protected tag. With
    fewer units at the front there is more capacity behind for cancellations.
    A failure on any prefix therefore cannot be repaired by another allocation.
    """
    front = int(q) + int(s)
    for v, k, b in zip(qty, kind, level, strict=True):
        if k == 4:
            front = max(0, front - int(v))
        elif k in (2, 3):
            front = max(front - int(v), min(front, s))
        elif k != 1:
            raise ValueError("invalid displayed event")
        if front > b:
            return False
    return True


def witness(q, ref, qty, kind, ids):
    """Label-side diagnostic only. No order references enter the classifiers.

    At the first execution of a tag, how much older displayed size survived?
    Did a later join trade before the first fill of the still-present tag?
    For a marker the first successor execution itself defines the label.
    """
    ahead, behind, skipped = int(q), set(), False
    for v, k, order in zip(qty, kind, ids, strict=True):
        if k == 1:
            behind.add(order)
        elif order == ref:
            if k != 4:
                raise ValueError("own withdrawal inside observation")
            return True, ahead > 0, skipped
        elif order in behind:
            if k == 4:
                if ref is None:
                    return True, ahead > 0, False
                skipped = True
        else:
            ahead -= int(v)
            if ahead < 0:
                raise ValueError("older share inventory exhausted")
    return False, False, skipped


def classified(pair):
    """Keep conflicts in the denominator. The truth label never repairs a rule."""
    low, high = map(bool, pair)
    return (0, 1, 1) if low and not high else (int(low), int(high), 0)


def score(signals, truth):
    counts = Counter(n=1, actual=int(truth))
    for name, pair in signals.items():
        low, high, bad = classified(pair)
        counts[name + "_unresolved"] = high - low
        counts[name + "_error"] = int(truth < low or truth > high)
        counts[name + "_false_positive"] = int(truth < low)
        counts[name + "_false_negative"] = int(truth > high)
        counts[name + "_conflict"] = bad
    le, ue, be = classified(signals["terminal"])
    lp, up, bp = classified(signals["path"])
    counts["new_lower"] = int(not le and lp)
    counts["new_upper"] = int(ue and not up)
    counts["lower_wrong"] = int(not le and lp and not truth)
    counts["upper_wrong"] = int(ue and not up and truth)
    counts["reopened"] = int(bool(bp) and not be and le == ue)
    counts["resolved_correct"] = int(le < ue and lp == up == truth)
    counts["resolved_wrong"] = int(le < ue and lp == up and lp != truth)
    return counts


@dataclass
class Stream:
    times: np.ndarray
    kind: np.ndarray
    oid: np.ndarray
    qty: np.ndarray
    key: np.ndarray
    born: np.ndarray
    bid: np.ndarray
    bsize: np.ndarray
    ask: np.ndarray
    asize: np.ndarray
    bid10: np.ndarray
    ask10: np.ndarray
    valid: np.ndarray
    level: np.ndarray
    quotes: object = None

    @classmethod
    def itch(cls, file):
        a = np.fromfile(file, dtype="<i8").reshape(-1, 15)
        (
            time,
            typ,
            oid,
            qty,
            key,
            born,
            level,
            b,
            bs,
            a_,
            az,
            b10,
            a10,
            live,
            _atomic,
        ) = a.T
        if (
            time[0] != OPEN - 1
            or typ[0] != 0
            or time[-1] >= CLOSE
            or (np.diff(time) < 0).any()
        ):
            raise ValueError("invalid ITCH seed or ordering")
        ok = (b > 0) & (a_ > b) & (bs > 0) & (az > 0) & (live == 1)
        return cls(time, typ, oid, qty, key, born, b, bs, a_, az, b10, a10, ok, level)

    @classmethod
    def lobster(cls, archive, symbol):
        from .tagged import read_symbol

        time, fields, book = read_symbol(archive, symbol)
        typ, oid, qty, px, side = fields.T
        a, az, b, bs, a10, az10, b10, bs10 = book[:, [0, 1, 2, 3, 36, 37, 38, 39]].T
        ok = (b > 0) & (a > b) & (bs > 0) & (az > 0)
        return cls(
            time,
            typ,
            oid,
            qty,
            px * side,
            None,
            b,
            bs,
            a,
            az,
            np.where(bs10 > 0, b10, 0),
            np.where(az10 > 0, a10, 0),
            ok,
            None,
            book,
        )

    def at_price(self, sign, key, seq, stop):
        if self.quotes is None:
            return self.level[seq]
        offset = 2 if sign == 1 else 0
        return np.where(
            self.quotes[seq, offset::4] == abs(key),
            self.quotes[seq, offset + 1 :: 4],
            0,
        ).sum(axis=1)

    def last_visible(self, key, end):
        if self.quotes is None:
            return None
        off = 2 if key > 0 else 0
        final = self.quotes[end - 1, off::4]
        return int(self.quotes[end - 1, off + 1 :: 4][final == abs(key)].sum())


class Study:
    def __init__(self, data):
        self.d = data
        by_price = defaultdict(list)
        self.cancel = {}
        for k in np.flatnonzero((data.kind >= 1) & (data.kind <= 4)):
            by_price[data.key[k]].append(k)
            if data.kind[k] in (2, 3):
                self.cancel.setdefault(data.oid[k], k)
        self.indices = {k: np.asarray(v, dtype=np.int64) for k, v in by_price.items()}
        self.breaks = np.flatnonzero(np.isin(data.kind, (6, 7)))
        self.summary = defaultdict(Counter)
        self.flow = defaultdict(Counter)

    def candidates(self):
        d = self.d
        prior = np.where(d.key > 0, np.roll(d.bid, 1), -np.roll(d.ask, 1))
        join = (d.kind == 1) & np.roll(d.valid, 1) & (d.key == prior) & (d.qty > 0)
        join[0] = False
        indices = np.flatnonzero(join)
        # Selection sees only the pre-insertion best and order, never later trades.
        label = 2 * (d.times[indices] // NS) + (d.key[indices] > 0)
        positions = np.unique(label, return_index=True)[1]
        return indices[np.sort(positions)]

    def follow(self, start, t0, key, q, s, ref, design):
        """Censor before the first tagged cancellation, interruption or visibility loss."""
        d = self.d
        stop = d.times.searchsorted(t0 + 60 * NS)
        reason = "session" if t0 + 60 * NS > CLOSE else "horizon"
        if ref is not None and ref in self.cancel:
            c = self.cancel[ref]
            if c < start:
                raise ValueError("order ID re-used")
            if c < stop:
                stop, reason = c, "cancel"
        k = self.breaks.searchsorted(start)
        if k < len(self.breaks) and self.breaks[k] < stop:
            stop, reason = self.breaks[k], "halt"
        outer = d.bid10[start:stop] if key > 0 else d.ask10[start:stop]
        lost = (outer > key) if key > 0 else ((outer > 0) & (outer < abs(key)))
        if lost.any():
            stop, reason = start + int(lost.argmax()), "exit"
        idx = self.indices.get(key)
        if idx is None:
            seq = np.array([], dtype=np.int64)
        else:
            i, j = idx.searchsorted([start, stop])
            seq = idx[i:j]
        qty = d.qty[seq]
        typ = d.kind[seq]
        adds = np.cumsum(np.where(typ == 1, qty, 0))
        removals = np.cumsum(np.where(typ != 1, qty, 0))
        trades = np.cumsum(np.where(typ == 4, qty, 0))
        depth = q + s + adds - removals
        if len(depth) and (depth <= 0).any():
            k = int((depth <= 0).argmax()) + 1
            seq = seq[:k]
            adds, removals, trades, depth = (
                v[:k] for v in (adds, removals, trades, depth)
            )
            stop, reason = seq[-1] + 1, "depletion"
        if (depth < 0).any() or not np.array_equal(
            depth, d.at_price(1 if key > 0 else -1, key, seq, stop)
        ):
            raise ValueError("price level inconsistent with visible messages")
        self.flow[design]["stop_" + reason] += 1
        if design == "grid" and reason not in ("horizon", "depletion"):
            return
        if ref is None:
            label = (d.kind[seq] == 4) & (d.born[seq] >= t0)
        else:
            label = (d.kind[seq] == 4) & (d.oid[seq] == ref)
        truth_cumulative = np.cumsum(label)
        first = seq[0] if len(seq) else -1
        horizons = HORIZONS if design == "tag" else (60,)
        for lifetime in horizons:
            end = min(stop, d.times.searchsorted(t0 + lifetime * NS))
            n = 0 if first < 0 else seq.searchsorted(end)
            final = d.last_visible(key, end)
            if final is None:
                final = int(d.level[seq[n - 1]]) if n else q + s
            truth = int(truth_cumulative[n - 1] > 0) if n else 0
            rules = indicators(
                q, s, adds[:n], removals[:n], trades[:n], depth[:n], final
            )
            scores = score(rules, truth)
            scores.update(
                touch=int(bool(n and trades[n - 1] > 0)),
                empty_label=int(truth and final == 0),
                end_forces=int(final < s),
                end_violation=int(final < s and not truth),
            )
            # Exploratory diagnostics AFTER classification. Even incompatible
            # paths remain in all pre-specified performance denominators.
            ok = compatible(q, s, qty[:n], typ[:n], depth[:n])
            tagged, earlier, later = witness(q, ref, qty[:n], typ[:n], d.oid[seq[:n]])
            if truth != tagged or (ok and scores["path_conflict"]):
                raise ValueError("label or feasibility discrepancy")
            scores.update(
                incompatible=int(not ok),
                incompatible_error=int(not ok and scores["path_error"]),
                older_at_first=int(earlier),
                later_before_tag=int(later),
                miss_with_older=int(earlier and scores["path_false_negative"]),
                false_alarm_with_later=int(later and scores["path_false_positive"]),
                conflict_with_older=int(earlier and scores["path_conflict"]),
                conflict_with_later=int(later and scores["path_conflict"]),
            )
            # The primary grid is persistent by design. Depleted spells
            # are a separate, truncated, post-design sensitivity.
            segment = "empty" if design == "grid" and reason == "depletion" else "all"
            self.summary[design, lifetime, segment].update(scores)
            if design == "tag" and lifetime == 60:
                self.flow[design].update(
                    tag_hit=truth,
                    cancel_unfilled=int(reason == "cancel" and not truth),
                    cancel_after_hit=int(reason == "cancel" and truth),
                    other_unfilled=int(reason != "cancel" and not truth),
                )
                sub = "positive" if final > 0 else "empty"
                self.summary[design, lifetime, sub].update(scores)
                if reason == "horizon":
                    self.summary[design, lifetime, "uncensored"].update(scores)

    def run(self):
        d = self.d
        for i in self.candidates():
            flow = self.flow["tag"]
            flow["scheduled"] += 1
            key = d.key[i]
            depth = d.bsize if key > 0 else d.asize
            before = depth[i - 1]
            if (
                not d.valid[i]
                or (d.bid[i] if key > 0 else -d.ask[i]) != key
                or depth[i] != before + d.qty[i]
            ):
                flow["bad_join"] += 1
                continue
            self.follow(i + 1, d.times[i], key, before, d.qty[i], d.oid[i], "tag")
        if d.born is not None:
            for clock in range(OPEN, CLOSE, 60 * NS):
                start = d.times.searchsorted(clock)
                for side in ("bid", "ask"):
                    flow = self.flow["grid"]
                    flow["scheduled"] += 1
                    if not start or not d.valid[start - 1]:
                        flow["missing"] += 1
                        continue
                    if side == "bid":
                        key, q = d.bid[start - 1], d.bsize[start - 1]
                    else:
                        key, q = -d.ask[start - 1], d.asize[start - 1]
                    self.follow(start, clock, key, q, 0, None, "grid")
        return self.summary, self.flow
