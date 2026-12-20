"""Distinguish a normalized economic reproduction from byte-for-byte identity."""

import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import hashlib
import json
from pathlib import Path


def ledger_digest(file):
    """Digest the multiset of canonical economic rows, preserving duplicates."""
    digests = []
    with file.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        if len(set(header)) != len(header):
            raise ValueError("duplicate column")
        order = sorted(range(len(header)), key=header.__getitem__)
        h = hashlib.sha256(json.dumps(sorted(header), separators=(",", ":")).encode())
        for row in reader:
            if len(row) != len(header):
                raise ValueError("malformed ledger")
            data = json.dumps([row[j] for j in order], separators=(",", ":")).encode()
            digests.append(hashlib.sha256(data).digest())
    for digest in sorted(digests):
        h.update(digest)
    return h.hexdigest()


def value(x):
    try:
        d = Decimal(x)
    except InvalidOperation:
        return x
    if not d.is_finite():
        raise ValueError("nonfinite statistic")
    # Large integer sums of squares must never pass through binary floats.
    if d == d.to_integral_value():
        return d
    return d.quantize(Decimal(".00000001"), rounding=ROUND_HALF_EVEN)


def numeric_table(path):
    with path.open(newline="", encoding="utf-8") as f:
        data = csv.DictReader(f)
        columns = tuple(
            sorted(
                k
                for k in data.fieldnames
                if not (
                    path.name == "tagged.csv"
                    and k == "sha256"
                    or path.name == "itch_sources.csv"
                    and k in {"sha256", "bytes"}
                )
            )
        )
        rows = Counter(tuple(value(row[k]) for k in columns) for row in data)
        return columns, rows


def compare(reference, candidate):
    def names(p):
        return {x.name for x in p.iterdir() if x.suffix in (".csv", ".json")}

    if names(reference) != names(candidate):
        raise ValueError("aggregate inventory differs")
    failures = []
    for name in sorted(names(reference) - {"inputs.json"}):
        a, b = reference / name, candidate / name
        if a.suffix == ".csv":
            ok = numeric_table(a) == numeric_table(b)
        else:

            def norm(p):
                data = json.loads(p.read_text(), parse_float=value)
                if name == "study.json":
                    for k in ("aggregate_sha256", "ledger_sha256"):
                        data.pop(k)
                    if set(data.get("economic_ledgers", {})) != {"pairs", "priority"}:
                        raise ValueError("missing economic fingerprints")
                return data

            ok = norm(a) == norm(b)
        if not ok:
            failures.append(name)
    if failures:
        raise ValueError("numerical or economic differences in " + ", ".join(failures))
    print("Economic ledgers and normalized results agree.")
    receipts = (reference / "inputs.json").read_bytes() == (
        candidate / "inputs.json"
    ).read_bytes()
    print(
        "Source receipts agree."
        if receipts
        else "Source receipts differ. This is not the archived vintage."
    )
    return receipts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--benchmark",
        action="store_true",
        help="Compare standalone tagged-order summaries",
    )
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    a = p.parse_args()
    if a.benchmark:
        if numeric_table(a.reference) != numeric_table(a.candidate):
            raise ValueError("different tagged-order results")
        print("Order-level benchmark summaries agree.")
    else:
        compare(a.reference, a.candidate)
