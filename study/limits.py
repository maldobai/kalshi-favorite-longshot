"""Tape evidence, fees and counterfactual execution. All inputs are local."""

from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal

from engine.orders import (
    CENT,
    UNIT,
    Book,
    Print,
    capped,
    classify,
    fee,
    net_bounds,
)

from .depth import sample
from .replay import PRIMARY, write_csv
from .storage import RAW, ROOT, iso, load, stamp

SECOND = 1_000_000
SIDES = ("favorite", "underdog")


def scaled(value, scale):
    x = Decimal(value) * scale
    if x != int(x):
        raise ValueError("unexpected fractional precision")
    return int(x)


def parse_prints(data, ticker, clock, seconds):
    """Use exchange timestamps. An absent interval is an error, not an idle ticket."""
    if data["ticker"] != ticker or data.get("clock_ts", data.get("start")) != clock:
        raise ValueError("tape key mismatch")
    if "route" in data and data["route"] not in {
        "/markets/trades",
        "/historical/trades",
    }:
        raise ValueError("unknown data tier")
    if data.get("cursor") or data.get("complete") is False or data.get("pages", 1) < 1:
        raise ValueError("known incomplete tape")
    if "endpoint" in data and data["endpoint"] not in {"historical", "markets"}:
        raise ValueError("unknown NFL tier")
    out = []
    ids = set()
    for r in data["trades"]:
        if r["ticker"] != ticker or r["trade_id"] in ids:
            raise ValueError("trade identity mismatch")
        ids.add(r["trade_id"])
        dt = datetime.fromisoformat(r["created_time"])
        if dt.tzinfo is None:
            raise ValueError("UTC offset missing")
        us = (int(dt.timestamp()) - clock) * SECOND + dt.microsecond
        if not 0 <= us < seconds * SECOND:
            continue
        px = scaled(r["yes_price_dollars"], UNIT)
        if px + scaled(r["no_price_dollars"], UNIT) != UNIT:
            raise ValueError("non-complementary prices")
        side = r.get("taker_outcome_side") or r.get("taker_side")
        if side not in ("yes", "no"):
            raise ValueError("invalid side")
        out.append(
            Print(
                us,
                px,
                side == "yes",
                scaled(r["count_fp"], 100),
                r.get("is_block_trade"),
            )
        )
    return sorted(out, key=lambda x: x.offset_us)


def tape(row, base):
    t = row["entry"]
    if row["series"] == "KXBTC15M":
        return parse_prints(
            load(base / (row["ticker"] + "-6m.json.gz")), row["ticker"], t, 13
        )
    obj = load(ROOT / "checks/official_trades" / f"{row['ticker']}_{t}.json.gz")
    cutoff = stamp(load(RAW / "cutoff.json.gz")["trades_created_ts"])
    expected = "/historical/trades" if t < cutoff else "/markets/trades"
    if t < cutoff < t + 60 or obj.get("route", "/historical/trades") != expected:
        raise ValueError("trade tier mismatch")
    return parse_prints(obj, row["ticker"], t, 60)


def primary(rows):
    return [r for r in rows if r["timing"] == PRIMARY[r["family"]]]


def friction(rows):
    pools = defaultdict(list)
    for r in rows:
        pools[r["family"]].append(r)
        if r["series"] == "KXNBAGAME" and r["fav_mid_twice"] < 11000:
            pools["NBA_band"].append(r)
    out = []
    for group, rs in pools.items():
        for side, tag in zip(SIDES, "fu"):
            gross = charges = cost = bidp = bidcost = capcost = capnet = ncaps = win = (
                spread2
            ) = shift2 = mid2 = 0
            for r in rs:
                y = r[tag + "_yes"]
                p = r[tag + "_ask"]
                s = Book(r["signal_bid"], r["signal_ask"]).side(y)
                e = Book(r["entry_bid"], r["entry_ask"]).side(y)
                assert p == e.ask
                w = r[tag + "_won"]
                f = r[tag + "_fee"]
                assert p + f + r[tag + "_net"] == w * UNIT
                win += w
                gross += w * UNIT - p
                cost += p
                charges += f
                bidcost += e.bid
                bidp += w * UNIT - e.bid
                mid2 += s.bid + s.ask
                spread2 += e.ask - e.bid
                shift2 += e.bid + e.ask - s.bid - s.ask
                c, n = capped(e.ask, s.bid, w, 7 * r["mult"], r["precision"])
                capcost += c
                ncaps += c > 0
                capnet += n
            n = len(rs)
            assert 2 * win * UNIT - mid2 - shift2 - spread2 == 2 * gross

            def ret(num, den):
                return round(100 * num / den, 6) if den else None

            out.append(
                dict(
                    group=group,
                    side=side,
                    n=n,
                    wins=win,
                    mid_pct=mid2 / (2 * CENT * n),
                    win_pct=100 * win / n,
                    edge_mid_c=(2 * win * UNIT - mid2) / (2 * CENT * n),
                    movement_c=shift2 / (2 * CENT * n),
                    half_spread_c=spread2 / (2 * CENT * n),
                    fee_c=charges / (CENT * n),
                    net_c=(gross - charges) / (CENT * n),
                    gross_pnl=gross / UNIT,
                    fees=charges / UNIT,
                    net_pnl=(gross - charges) / UNIT,
                    net_roi_pct=ret(gross - charges, cost + charges),
                    ask_free_roi_pct=ret(gross, cost),
                    all_bid_free_roi_pct=ret(bidp, bidcost),
                    all_bid_free_c=bidp / (CENT * n),
                    cap_n=ncaps,
                    cap_spend=capcost / UNIT,
                    cap_pnl=capnet / UNIT,
                    cap_roi_pct=ret(capnet, capcost),
                    cap_per_signal_c=capnet / (CENT * n),
                )
            )
    return out


def asof_proxy(prints):
    """One-second print proxy used only as a robustness filter on the BTC sample."""
    last = {}
    for p in prints:
        if p.offset_us >= SECOND:
            break
        if p.is_block is False:
            last[p.buyer_yes] = p.yes_price
    if len(last) < 2 or last[False] >= last[True]:
        return None
    return Book(last[False], last[True])


def ticket(
    name,
    r,
    yes,
    side,
    bid,
    arrival_ask,
    events,
    start,
    stop,
    maker,
    quantum,
    taker_cost,
):
    assert 0 < bid < UNIT and 0 < arrival_ask < UNIT
    label = classify(
        yes=yes,
        limit=bid,
        arrival_ask=arrival_ask,
        prints=events,
        start_us=start * SECOND,
        stop_us=stop * SECOND,
    )
    w = int(yes == int(r["yes_won"]))
    mf = fee(bid, maker, quantum) if maker else 0
    cost = bid + mf
    return dict(
        group=name,
        side=side,
        day=iso(r["entry"])[:10],
        event=r["ticker"],
        state=label.value,
        win=w,
        cost=cost,
        net=w * UNIT - cost,
        bid=bid,
        maker_charge=mf,
        taker_cost=taker_cost,
        taker_net=w * UNIT - taker_cost,
    )


def observations(rows, btc_tape):
    records = []
    prices = []
    for r in rows:
        group = r["series"]
        if group == "KXNBAGAME" and r["fav_mid_twice"] < 11000:
            name = "NBA_band"
            events = tape(r, None)
        elif group == "KXBTC15M" and btc_tape is not None:
            op = r["clock"]
            date = iso(op)[:10]
            if not (
                "2026-10-22" <= date <= "2026-10-24"
                or "2026-11-20" <= date <= "2026-12-03"
            ):
                continue
            if op // 900 % 8 != op // 86400 % 8:
                continue
            name = "BTC"
            events = tape(r, btc_tape)
        else:
            continue
        for side, tag in zip(SIDES, "fu"):
            yes = bool(r[tag + "_yes"])
            b = Book(r["entry_bid"], r["entry_ask"]).side(yes)
            take = r[tag + "_ask"] + r[tag + "_fee"]
            start, end = (1, 60) if name == "NBA_band" else (2, 12)
            maker = 175 if name == "NBA_band" else 0
            records.append(
                ticket(
                    name,
                    r,
                    yes,
                    side,
                    b.bid,
                    b.ask,
                    events,
                    start,
                    end,
                    maker,
                    r["precision"],
                    take,
                )
            )
            if name == "BTC":
                prox = asof_proxy(events)
                if prox:
                    records.append(dict(records[-1], group="BTC_matched"))
                    records.append(
                        ticket(
                            "BTC_proxy",
                            r,
                            yes,
                            side,
                            b.bid,
                            prox.side(yes).ask,
                            events,
                            start,
                            end,
                            maker,
                            r["precision"],
                            take,
                        )
                    )
            if name == "NBA_band" and side == "underdog":
                buy = [
                    p
                    for p in events
                    if p.buyer_yes == yes
                    and p.is_block is False
                    and p.size_hundredths >= 100
                    and SECOND <= p.offset_us < 60 * SECOND
                ]
                if buy:
                    first = [
                        x.price(yes) for x in buy if x.offset_us == buy[0].offset_us
                    ]
                    # When a sweep shares one timestamp choose the least favorable ask.
                    p = max(first)
                    spent = p + fee(p, 700, r["precision"])
                    best = min(first) + fee(min(first), 700, r["precision"])
                    prices.append(
                        (
                            spent,
                            r["u_won"] * UNIT - spent,
                            int(any(x.price(yes) <= b.ask for x in buy)),
                            take,
                            r["u_net"],
                            int(p == b.ask),
                            int(len(set(first)) > 1),
                            spent - best,
                        )
                    )
    # Keep the matched depth source separate from the full-sample minute clock.
    source = sample()
    cache = {}
    for x in source:
        s = x["series"]
        if s not in cache:
            typ = load(RAW / s / "series.json.gz")["series"]["fee_type"]
            cache[s] = {"quadratic": 0, "quadratic_with_maker_fees": 175}[typ]
        r = dict(
            entry=int(x["signal"]),
            ticker=x["ticker"],
            yes_won=int(x["yes_won"]),
            series=s,
        )
        events = tape(r, None)
        sig = Book(int(x["signal_bid"]), int(x["signal_ask"]))
        arr = Book(int(x["bid"]), int(x["ask"]))
        for side, tag in zip(SIDES, "fu"):
            yes = sig.favorite() if tag == "f" else not sig.favorite()
            limit = sig.side(yes).bid
            hit = arr.side(yes).ask
            take = hit + fee(hit, 700, CENT)
            assert take == int(x[tag + "_ask"]) + int(x[tag + "_fee"])
            record = ticket(
                "Sports_" + x["timing"],
                r,
                yes,
                side,
                limit,
                hit,
                events,
                2,
                60,
                cache[s],
                CENT,
                take,
            )
            record["ask_reached"] = any(
                q is not None and q.side(yes).ask <= limit for q in x["sampled"]
            )
            records.append(record)
            if x["timing"] == "post45":
                records.append(
                    dict(
                        record,
                        group="Post45_zero_schedule"
                        if cache[s] == 0
                        else "Post45_paid_schedule",
                    )
                )
    return records, prices


def summarize(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["group"], r["side"]].append(r)
    out = []
    for (g, side), rs in sorted(groups.items()):
        strict = [r for r in rs if r["state"] == "through"]
        touch = [r for r in rs if r["state"] == "touch_only"]
        counter = Counter(r["state"] for r in rs)
        net = sum(r["net"] for r in strict)
        charged = sum(r["maker_charge"] for r in strict)
        cost = sum(r["cost"] for r in strict)
        touch_sum = sum(r["net"] for r in touch)
        lo, hi = net_bounds([r["net"] for r in strict], [r["net"] for r in touch])
        assert net == sum(
            r["win"] * UNIT - r["bid"] - r["maker_charge"] for r in strict
        )
        n = len(rs)
        out.append(
            dict(
                group=g,
                side=side,
                signals=n,
                dates=len(set(r["day"] for r in rs)),
                rejected=counter["marketable"],
                through=len(strict),
                touch_only=len(touch),
                no_evidence=counter["no_evidence"],
                through_pct=100 * len(strict) / n,
                strict_wins=sum(r["win"] for r in strict),
                strict_spend=cost / UNIT,
                strict_pnl=net / UNIT,
                strict_roi_pct=100 * net / cost if cost else None,
                per_signal_c=net / (CENT * n),
                maker_fees=charged / UNIT,
                free_pnl=(net + charged) / UNIT,
                stress_pnl=(net - CENT * len(strict)) / UNIT,
                touch_pnl=(net + touch_sum) / UNIT,
                unknown_touches_min=lo / UNIT,
                unknown_touches_max=hi / UNIT,
                unknown_strict_min=sum(min(0, x["net"]) for x in strict) / UNIT,
                unknown_strict_max=sum(max(0, x["net"]) for x in strict) / UNIT,
                unknown_all_min=sum(min(0, x["net"]) for x in strict + touch) / UNIT,
                unknown_all_max=sum(max(0, x["net"]) for x in strict + touch) / UNIT,
                ask_reached_without_qualifying_print=sum(
                    x["state"] == "no_evidence" and x.get("ask_reached", False)
                    for x in rs
                )
                if "ask_reached" in rs[0]
                else None,
                random_half_pnl=net / (2 * UNIT),
                adverse_half_pnl=sum(
                    sorted(r["net"] for r in strict)[: (len(strict) + 1) // 2]
                )
                / UNIT,
                matched_take_pnl=sum(r["taker_net"] for r in strict) / UNIT,
                all_take_pnl=sum(r["taker_net"] for r in rs) / UNIT,
                all_take_per_signal_c=sum(r["taker_net"] for r in rs) / (CENT * n),
            )
        )
    return out


def frontier(records):
    """Sharp cash range at a fixed number of credited touches, given all strict fills."""
    by = defaultdict(list)
    for r in records:
        by[r["group"], r["side"]].append(r)
    out = []
    for (group, side), rs in sorted(by.items()):
        baseline = sum(r["net"] for r in rs if r["state"] == "through")
        touch = sorted(r["net"] for r in rs if r["state"] == "touch_only")
        m = len(touch)
        lows = [baseline + sum(touch[:i]) for i in range(m + 1)]
        highs = [baseline + sum(touch[m - i :]) for i in range(m + 1)]
        # Minimum k with gain even for the least favorable allocation at all h>=k.
        threshold = 1 + max((i for i, x in enumerate(lows) if x <= 0), default=-1)
        for pct in range(0, 101, 10):
            k = (m * pct + 50) // 100
            out.append(
                dict(
                    group=group,
                    side=side,
                    pct=pct,
                    touches=m,
                    k=k,
                    min_net=lows[k] / UNIT,
                    max_net=highs[k] / UNIT,
                    min_k_always_positive=threshold if threshold <= m else None,
                )
            )
    return out


def run(rows, out, btc_tape):
    chosen = primary(rows)
    write_csv(out / "frictions.csv", friction(chosen))
    records, prices = observations(chosen, btc_tape)
    write_csv(out / "passive.csv", summarize(records))
    write_csv(out / "frontier.csv", frontier(records))
    nba = [r for r in records if r["group"] == "NBA_band" and r["side"] == "underdog"]
    matched_cost = sum(r[3] for r in prices)
    matched_pnl = sum(r[4] for r in prices)
    cost = sum(r[0] for r in prices)
    net = sum(r[1] for r in prices)
    write_csv(
        out / "price_check.csv",
        [
            dict(
                n=len(prices),
                at_or_better=sum(r[2] for r in prices),
                same_first=sum(r[5] for r in prices),
                conflicting_first=sum(r[6] for r in prices),
                tie_favorable_pnl=(net + sum(r[7] for r in prices)) / UNIT,
                matched_spend=matched_cost / UNIT,
                matched_pnl=matched_pnl / UNIT,
                unmatched_n=len(nba) - len(prices),
                unmatched_spend=(sum(r["taker_cost"] for r in nba) - matched_cost)
                / UNIT,
                unmatched_pnl=(sum(r["taker_net"] for r in nba) - matched_pnl) / UNIT,
                spend=cost / UNIT,
                pnl=net / UNIT,
                roi_pct=100 * net / cost,
            )
        ],
    )
    return records
