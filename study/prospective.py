"""One offline evaluation of the frozen NBA hypothesis. No historical data interface."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, UTC
import hashlib
import json
from fractions import Fraction
from math import prod
import re
from pathlib import Path

from engine.orders import Book, UNIT, fee

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "protocol/nba-v2.json"
DIGEST = "40391991e8ccc277d0ee864c731c67cf716acc5c9edf2e114ff7963bc0a416a9"


def plan():
    contents = PLAN.read_bytes()
    if hashlib.sha256(contents).hexdigest() != DIGEST:
        raise ValueError("protocol has changed")
    return json.loads(contents)


def time(s):
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        raise ValueError("explicit time zone required")
    return d.timestamp()


def integer(x, low=0, high=None):
    if type(x) is not int or x < low or (high is not None and x > high):
        raise ValueError("invalid integer field")
    return x


def asof(record, ticker, clock, first):
    if record is None:
        return None
    if record["ticker"] != ticker or record["sequence_complete"] is not True:
        raise ValueError("unverified book")
    if not first <= time(record["received"]) <= clock or time(record["asof"]) != clock:
        raise ValueError("book outside locked deadline")
    integer(record["bid_size"], 1)
    integer(record["ask_size"], 1)
    if not record.get("source"):
        raise ValueError("missing preserved book source")
    return Book(integer(record["bid"]), integer(record["ask"]))


def chronological(decision, entry):
    """Compare both observations, including any feed/session reset.

    Existing identical snapshots are valid carry-forwards. An affirmative
    sequence flag on two different messages never justifies a backward join.
    """
    a, b = time(decision["received"]), time(entry["received"])
    if b < a:
        raise ValueError("entry predates observed decision update")

    def channel(record):
        return (record["source"], record.get("session"))

    if channel(decision) != channel(entry):
        if (
            entry.get("resync_verified") is not True
            or not entry.get("resync_source")
            or not time(decision["asof"]) < time(entry["resync_at"]) <= b
        ):
            raise ValueError(
                "source/session changed without verified resynchronization"
            )
        return
    changed = any(
        decision[k] != entry[k] for k in ("bid", "ask", "bid_size", "ask_size")
    )
    if "seq" in decision or "seq" in entry:
        x = integer(decision.get("seq"))
        y = integer(entry.get("seq"))
        if y < x or (x == y and changed):
            raise ValueError("inconsistent sequence")
    elif b == a and changed:
        raise ValueError("conflicting states at one receipt time")
    if b <= time(decision["asof"]) and (
        b != a or changed or decision.get("seq") != entry.get("seq")
    ):
        raise ValueError("entry update was already available at decision cutoff")


def contracts(r, rule):
    event = r.get("event", "")
    prefix = rule["series"] + "-"
    if not isinstance(event, str) or not re.fullmatch(
        re.escape(prefix) + r"[A-Z0-9]+", event
    ):
        raise ValueError("missing NBA event identifier")
    names = r.get("tickers")
    if (
        not isinstance(names, list)
        or len(names) != 2
        or not all(
            isinstance(x, str) and re.fullmatch(re.escape(event) + r"-[A-Z0-9]+", x)
            for x in names
        )
        or len(set(names)) != 2
    ):
        raise ValueError("expect two distinct participants of the same event")
    return sorted(names)


def validate_roster(roster, rule):
    events = set()
    tickers = set()
    previous = None
    for fixture, r in roster.items():
        names = contracts(r, rule)
        if (
            r.get("fixture") != fixture
            or r["event"] in events
            or not tickers.isdisjoint(names)
        ):
            raise ValueError("invalid linkage or repeated instrument")
        if previous is not None and time(r["start"]) < previous:
            raise ValueError("unordered roster")
        if {
            "yes_units",
            "final_at",
            "final",
            "refund_units",
            "result",
            "payout",
        } & r.keys():
            raise ValueError("outcome in decision record")
        if not r.get("schedule_source"):
            raise ValueError("missing fixture provenance")
        events.add(r["event"])
        tickers.update(names)
        previous = time(r["start"])


def evidence(values, costs, rule):
    """Exact nonnegative e-mixture, conditional on fixed design and independent weeks."""
    scale = max(costs)
    if (
        scale <= 0
        or len(costs) != len(values)
        or any(x < -c for x, c in zip(values, costs))
    ):
        raise ValueError("weekly downside bound")
    fs = [Fraction(str(v)) for v in rule["betting_fractions"]]
    return sum(prod(1 + f * int(x) / int(scale) for x in values) for f in fs) / len(fs)


def decide(r, rule):
    """Independent of winners. Return audit class, trigger week, purchase side and cost."""
    ticker = contracts(r, rule)[0]
    start = time(r["start"])
    if (
        not time(rule["first_scheduled_start_utc"])
        <= start
        < time(rule["end_exclusive_utc"])
    ):
        raise ValueError("outside observation window")
    sig = start - rule["signal_lead_seconds"]
    t = sig + rule["entry_delay_seconds"]
    idle = (None, None, 0)
    if r.get("exception") in {
        "late_listing",
        "missing_schedule",
        "halt",
        "missing_decision",
    }:
        if r.get("decision") is not None or r.get("entry") is not None:
            raise ValueError("ambiguous exclusion")
        return (r["exception"], *idle)
    if (
        r.get("exception")
        or time(r["first_observed"]) > sig
        or time(r["published"]) > time(r["first_observed"])
    ):
        raise ValueError("unverified start")
    first = time(r["first_observed"])
    book = asof(r["decision"], ticker, sig, first)
    if book is None:
        raise ValueError("missing decision without audit reason")
    q = asof(r.get("entry"), ticker, t, first)
    if q is not None:
        chronological(r["decision"], r["entry"])
    total = book.bid + book.ask
    if (
        not rule["low_exclusive_midpoint_twice"]
        < min(total, 2 * UNIT - total)
        < rule["high_exclusive_midpoint_twice"]
    ):
        return ("outside_band", *idle)
    yes = total < UNIT
    week = (int(sig) // 86400 + 3) // 7
    if q is None:
        return ("missing_entry", week, yes, 0)
    size = integer(r["entry"]["ask_size" if yes else "bid_size"])
    if size < rule["minimum_size_hundredths"]:
        return ("insufficient_size", week, yes, 0)
    if (
        time(r["fee_known"]) > t
        or time(r["fee_effective"]) > t
        or not r["fee_source"]
        or r.get("fee_verified") is not True
    ):
        raise ValueError("unverified fee terms")
    px = q.side(yes).ask
    debit = px + fee(px, integer(r["bps"], 0, 10000), integer(r["quantum"]))
    return ("entered", week, yes, debit)


def evaluate(roster, outcomes, rule, now, *, attested=False):
    if rule != plan():
        raise ValueError("unexpected protocol")

    if now < time(rule["end_exclusive_utc"]):
        raise ValueError("no interim analysis")
    if not roster or set(roster) != set(outcomes):
        raise ValueError("incomplete settlement join")
    validate_roster(roster, rule)
    totals = defaultdict(lambda: [0, 0, 0, 0])
    dispositions = Counter()
    paid = 0
    for fixture, r in roster.items():
        state, week, yes, cost = decide(r, rule)
        label = outcomes[fixture]
        if (
            label["final"] is not True
            or not label["source"]
            or time(label["final_at"]) > now
        ):
            raise ValueError("unresolved settlement")
        if label.get("ticker") != min(r["tickers"]) or label.get("event") != r["event"]:
            raise ValueError("settlement identity")
        dispositions[state] += 1
        if week is None:
            continue
        cash = 0
        if cost:
            if time(label["final_at"]) <= time(r["entry"]["asof"]):
                raise ValueError("label already known at entry")
            if ("refund_units" in label) == ("yes_units" in label):
                raise ValueError("provide one authoritative payout")
            if "refund_units" in label:
                proceeds = integer(label["refund_units"], 0, cost)
            else:
                value = integer(label["yes_units"], 0, UNIT)
                proceeds = value if yes else UNIT - value
            cash = proceeds - cost
        paid += cost
        totals[week][0] += 1
        totals[week][1] += cash
        totals[week][2] += int(cost > 0)
        totals[week][3] += cost
    n = sum(x[0] for x in totals.values())
    g = len(totals)
    coverage = (n + dispositions["outside_band"]) / len(roster)
    entered = dispositions["entered"]
    active = [x[2] for x in totals.values() if x[2]]
    effective = entered**2 / sum(v * v for v in active) if active else 0
    concentration = max(active) / entered if entered else 1
    audit = dict(
        attested=attested,
        entered=entered,
        entered_weeks=len(active),
        effective_weeks=effective,
        max_entry_share=concentration,
        fixtures=len(roster),
        decision_coverage=coverage,
        triggers=n,
        weeks=g,
        dispositions=dict(dispositions),
        spend_units=paid,
        protocol_sha256=DIGEST,
        status="inconclusive",
    )
    if (
        attested is not True
        or entered < rule["minimum_entered"]
        or len(active) < rule["minimum_entered_weeks"]
        or effective < rule["minimum_effective_entered_weeks"]
        or concentration > rule["maximum_week_entry_share"]
        or n < rule["minimum_triggers"]
        or g < rule["minimum_utc_monday_weeks"]
        or coverage < rule["minimum_decision_coverage"]
    ):
        return audit
    net = sum(x[1] for x in totals.values())
    stress = net - rule["stress_units"] * dispositions["entered"]
    e = evidence([x[1] for x in totals.values()], [x[3] for x in totals.values()], rule)
    p = min(Fraction(1), 1 / e) if e else Fraction(1)
    return dict(
        audit,
        status="passes"
        if p < Fraction(str(rule["alpha"])) and stress > 0
        else "does_not_pass",
        mean_c=net / (100 * n),
        e_value=float(e),
        p_one_sided=float(p),
        net_units=net,
        stress_units=stress,
    )


def reconcile(raw, inventory, rule, now):
    """A digest and explicit attestations are necessary, never self-authenticating."""
    if (
        inventory.get("sha256") != hashlib.sha256(raw).hexdigest()
        or not inventory.get("source")
        or inventory.get("protocol_sha256") != DIGEST
        or not time(rule["end_exclusive_utc"]) <= time(inventory["sealed_at"]) <= now
    ):
        raise ValueError("unverified seal")
    roster = keyed(json.loads(raw))
    validate_roster(roster, rule)
    independent = keyed(inventory["fixtures"])
    if set(roster) != set(independent) or not roster:
        raise ValueError("fixture coverage")
    for k, r in roster.items():
        other = independent[k]
        if (
            other["event"] != r["event"]
            or time(other["start"]) != time(r["start"])
            or contracts(other, rule) != contracts(r, rule)
        ):
            raise ValueError("independent roster disagreement")
    attest = all(
        inventory.get(k) is True
        for k in (
            "coverage_from_start",
            "permitted_use",
            "chronology_verified",
            "no_interim_analysis",
            "weekly_independence_supported",
            "outcome_free_roster",
        )
    )
    return roster, attest


def keyed(rows):
    out = {}
    for r in rows:
        if not r["fixture"] or r["fixture"] in out:
            raise ValueError("duplicate or empty fixture ID")
        out[r["fixture"]] = r
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("roster", "reconciliation", "labels", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    rule = plan()
    now = datetime.now(UTC).timestamp()
    if now < time(rule["end_exclusive_utc"]):
        p.error("no interim analysis")
    if args.out.resolve().is_relative_to(ROOT) or args.out.exists():
        p.error("use a fresh private path outside this repository")
    source = args.roster.read_bytes()
    inventory = json.loads(args.reconciliation.read_text())
    roster, attest = reconcile(source, inventory, rule, now)
    if not attest:
        p.error("inconclusive: required provenance or model conditions unsupported")
    label_bytes = args.labels.read_bytes()
    result = evaluate(
        roster, keyed(json.loads(label_bytes)), rule, now, attested=attest
    )
    result.update(
        roster_sha256=inventory["sha256"],
        reconciliation_sha256=hashlib.sha256(
            args.reconciliation.read_bytes()
        ).hexdigest(),
        labels_sha256=hashlib.sha256(label_bytes).hexdigest(),
    )
    with args.out.open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
