"""Cross-check every selected event against exchange settlement metadata."""

import json
from collections import Counter
from decimal import Decimal

from .schedule import binary, datekey, records
from .universe import OTHER, WEATHER


def check(out):
    ledger = {}
    for s in WEATHER + OTHER:
        info = Counter()
        for ev, ms in records(s)[0].items():
            if s in OTHER and not ev.endswith("H1600"):
                continue
            day = datekey(ev).date().isoformat()
            start = "2025-07-01" if s in WEATHER else "2026-10-22"
            if not start <= day < "2026-12-18":
                continue
            info["events"] += 1
            if s in WEATHER or s in OTHER[:2]:
                assert len(ms) == (6 if s in WEATHER else 30)
                assert sum(Decimal(m["settlement_value_dollars"]) for m in ms) == 1
                if any(not binary(m) for m in ms):
                    info["scalar_events"] += 1
                    info["scalar_contracts"] += sum(not binary(m) for m in ms)
                    assert s == "KXHIGHMIA" and all(
                        binary(m) or m["result"] == "scalar" for m in ms
                    )
                else:
                    assert sum(m["result"] == "yes" for m in ms) == 1
                info["sum_to_one"] += 1
            else:
                statuses = [
                    m["result"]
                    for m in sorted(ms, key=lambda x: Decimal(str(x["floor_strike"])))
                ]
                assert all(binary(m) for m in ms) and statuses == sorted(
                    statuses, reverse=True
                )
                info["monotone"] += 1
        ledger[s] = dict(info)
    assert ledger["KXHIGHMIA"].get("scalar_events") == 1
    assert ledger["KXHIGHMIA"].get("scalar_contracts") == 2
    (out / "settlement_checks.json").write_text(json.dumps(ledger, indent=2) + "\n")
    print(
        "Checked", sum(q["events"] for q in ledger.values()), "weather and index events"
    )
