"""Three offline fixtures from a snapshot and prints to conditional queue results."""

import json
import numpy as np
from engine.orders import UNIT
from .paths import Window, estimate
from .level2 import Replay, top
from .limits import parse_prints
from .storage import iso


def scenarios():
    records = []
    for case, ahead, deltas, trade_ms in [
        ("cancellation_first", 2, [(1000, 2), (2000, -2), (3000, -1)], 3000),
        ("trade_first", 2, [(1000, 2), (2000, -1), (3000, -2)], 2000),
        ("exhaustion", 1, [(1000, -1)], 1000),
    ]:
        ladder = Replay()
        ladder.receive(0)
        ladder.replace(
            {
                "yes_prices": ["0.40"],
                "yes_sizes": [str(ahead)],
                "no_prices": ["0.58"],
                "no_sizes": ["2.00"],
            }
        )
        seed = ladder.snapshot(0)
        time = 1700000000
        raw = dict(
            start=time,
            ticker="DEMO",
            trades=[
                dict(
                    ticker="DEMO",
                    trade_id="test",
                    yes_price_dollars="0.4000",
                    no_price_dollars="0.6000",
                    count_fp="1.00",
                    created_time=iso(time + trade_ms / 1000),
                    taker_side="no",
                    is_block_trade=False,
                )
            ],
        )
        (t,) = parse_prints(raw, "DEMO", time, 60)
        assert not t.buyer_yes
        for ms, q in deltas:
            ladder.receive(ms * 1000)
            ladder.change("yes", 4000, q * UNIT)
        stamps = np.array([ms for ms, _ in deltas])
        w = Window(
            case,
            "2023-11-14",
            "synthetic",
            15,
            top(seed),
            seed,
            UNIT,
            175,
            stamps,
            stamps * 1000 + 7000,
            np.full(len(stamps), 4000),
            np.array([q * UNIT for _, q in deltas]),
            [(t.offset_us // 1000, t.yes_price, t.size_hundredths * 100, t.offset_us)],
        )
        r = next(x for x in estimate(w, 250, [60]) if x["side"] == "underdog")
        records.append(
            dict(
                case=case,
                status=r["status"],
                touch=r["naive"] / UNIT,
                recorded_cap=r["mechanical"] / UNIT,
                ordered_low=r["lower"] / UNIT,
                ordered_high=r["upper"] / UNIT,
                cash_low=r["lo_net"] / UNIT,
                cash_high=r["hi_net"] / UNIT,
            )
        )
    return records


if __name__ == "__main__":
    print(json.dumps(scenarios(), indent=2))
