"""Map the private replay to a small, explicitly enumerated set of aggregate results."""

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import coverage as missing, limits, nba, microstructure, paired, provenance
from . import sensitivity, queue_tables, stress, order_panel
from .names import LABELS
from .compare import ledger_digest
from .replay import CENT, PRIMARY, write_csv
from .storage import ROOT
from .summary import interval, read_pairs
from .universe import CRYPTO, OTHER, SPORTS, WEATHER


def read(path):
    with path.open() as handle:
        return list(csv.DictReader(handle))


def trim(rows, fields):
    return [{k: r[k] for k in fields.split()} for r in rows]


def ci(values, dates, seed=316):
    c = interval(np.asarray(values) / CENT, np.array(dates, dtype=int), seed)
    return dict(unit=c["block"], blocks=c["blocks"], low=c["low"], high=c["high"])


def uncertainty(rows, orders):
    groups = defaultdict(list)
    for r in limits.primary(rows):
        groups[r["family"]].append(r)
    out = []
    for group, rs in groups.items():
        for label, tag in zip(limits.SIDES, "fu"):
            for mode in ("no_fee", "observed"):
                val = [
                    r[tag + "_net"] + (r[tag + "_fee"] if mode == "no_fee" else 0)
                    for r in rs
                ]
                out.append(
                    dict(
                        group=group,
                        side=label,
                        scenario=mode,
                        n=len(rs),
                        mean_c=sum(val) / len(rs) / CENT,
                        **ci(val, [r["clock"] // 86400 for r in rs]),
                    )
                )
    baskets = defaultdict(list)
    for r in orders:
        baskets[r["group"], r["side"]].append(r)
    from datetime import date

    for (name, side), rs in sorted(baskets.items()):
        dates = [(date.fromisoformat(r["day"]) - date(1970, 1, 1)).days for r in rs]
        for mode in ("strict", "strict_minus_take"):
            values = [
                (r["net"] if r["state"] == "through" else 0)
                - (r["taker_net"] if mode == "strict_minus_take" else 0)
                for r in rs
            ]
            out.append(
                dict(
                    group=name,
                    side=side,
                    scenario=mode,
                    n=len(rs),
                    mean_c=sum(values) / CENT / len(rs),
                    **ci(values, dates),
                )
            )
    return out


def sports_bands(rows):
    """Probability intervals are complementary to [L,H) favorite bins."""
    bins = defaultdict(list)
    for r in rows:
        if r["family"] == "Sports" and r["timing"] == "pre30":
            lo = r["fav_mid_twice"] // 1000 * 5
            bins[lo].append(r)
    out = []
    for lo, rs in sorted(bins.items(), reverse=True):
        n = len(rs)
        mean_mid = sum(20000 - r["fav_mid_twice"] for r in rs) / (2 * 100 * n)
        won = sum(r["u_won"] for r in rs)
        ask = sum(r["u_ask"] for r in rs) / (100 * n)
        fee = sum(r["u_fee"] for r in rs) / (100 * n)
        vals = [r["u_net"] for r in rs]
        out.append(
            dict(
                favorite_lo=lo,
                favorite_hi=lo + 5,
                observations=n,
                dog_mid_pct=mean_mid,
                hit_pct=100 * won / n,
                ask_c=ask,
                fee_c=fee,
                net_c=sum(vals) / 100 / n,
                **ci(vals, [r["clock"] // 86400 for r in rs], 317 + lo),
            )
        )
    return out


def valid_score(r):
    wins = int(r["hold_wins"])
    return min(wins, int(r["hold_trades"]) - wins) >= 5 and int(r["hold_blocks"]) >= 4


def statistics_for_readers(rows, screens, out):
    """Sufficient statistics for primary returns, intervals and Holm adjustment."""
    blocks = defaultdict(lambda: defaultdict(int))
    for r in limits.primary(rows):
        block = blocks[(r["family"], (r["clock"] // 86400 + 3) // 7)]
        block["n"] += 1
        block["favorite_wins"] += r["f_won"]
        block["u_mid_twice_units"] += 20000 - r["fav_mid_twice"]
        for tag in "fu":
            block[tag + "_ask_units"] += r[tag + "_ask"]
            block[tag + "_fee_units"] += r[tag + "_fee"]
    public = []
    seq = defaultdict(int)
    for (family, week), block in sorted(blocks.items()):
        if block["n"] < 40:
            raise ValueError("unexpected small calendar block")
        seq[family] += 1
        public.append(dict(family=family, period=seq[family], week_index=week, **block))
    write_csv(out / "weekly.csv", public)
    # No market-level timestamps, participant names, contract IDs or individual prices.
    write_csv(
        out / "search.csv",
        [
            dict(
                family=r["family"],
                group=r["group"],
                timing=r["time"],
                side=r["side"],
                band=r["slice"],
                p=r["hold_p_one_sided"],
                hold_n=r["hold_trades"],
                hold_events=r["hold_events"],
                blocks=r["hold_blocks"],
                block=r["hold_block"],
                wins=r["hold_wins"] if valid_score(r) else "",
                pnl_units=round(float(r["hold_pnl"]) * 10000) if valid_score(r) else "",
                score_ss=r["hold_score_ss"] if valid_score(r) else "",
                full_positive=int(float(r["all_net"]) > 0),
                split_positive=int(
                    min(
                        float(r[k]) for k in ("early_net", "validation_net", "hold_pnl")
                    )
                    > 0
                ),
                lower_positive=int(float(r["hold_ci_low_c"] or 0) > 0),
                stress_positive=int(
                    min(float(r["hold_net_adverse"]), float(r["hold_net_standard"])) > 0
                ),
                diversified=int(
                    float(r["hold_best_week"]) < 0.5 * float(r["hold_pnl"])
                ),
                adjusted=r["holm_p"],
                screen_failures=r["failures"],
            )
            for r in screens
        ],
    )


def export(private, out, btc_path, depth, nfl, quotes):
    if not __debug__:
        raise ValueError("Enable assertions to verify the reference snapshot")
    if any(
        out.is_relative_to(root)
        for root in (
            ROOT,
            btc_path,
            nfl,
            quotes,
            depth,
            private,
            Path(os.environ["STUDY_BX"]).resolve(),
            Path(os.environ["STUDY_PSX"]).resolve(),
            Path(os.environ["STUDY_BTC_BOOKS"]).resolve(),
            Path(os.environ["STUDY_LOBSTER"]).resolve(),
        )
    ):
        raise ValueError("write aggregate tables outside the archive")
    manifest = json.loads((private / "verified.json").read_text())
    for key, h in manifest["source_hashes"].items():
        input_file = (ROOT if key == "DESIGN.md" else private) / key
        if hashlib.sha256(input_file.read_bytes()).hexdigest() != h:
            raise ValueError("source changed")
    out.mkdir(parents=True, exist_ok=True)
    raw = read_pairs(private / "pairs.csv")
    results = read(private / "summary.csv")
    screens = read(private / "screens.csv")
    coverage = json.loads((private / "coverage.json").read_text())
    groups = [
        r
        for r in results
        if r["group"].startswith("All ") and r["sample"] in ("all", "holdout")
    ]
    write_csv(
        out / "families.csv",
        trim(
            groups,
            "family time side sample trades events wins win_pct mid_pct avg_ask_c avg_fee_c break_even_pct avg_net_c spend gross fees pnl roi_pct block blocks ci_low_c ci_high_c net_immediate net_adverse net_standard net_direct net_cents net_per100 max_drawdown max_open_cost median_hold_h delayed2_trades net_delayed2 net_matched1",
        ),
    )

    def pair(s):
        x = [
            v
            for v in results
            if v["primary"] == "1"
            and v["group"] == s
            and v["sample"] in ("all", "holdout")
        ]
        ref = {(v["sample"], v["side"]): v for v in x}
        f = ref["all", "favorite"]
        u = ref["all", "underdog"]
        assert f["trades"] == u["trades"]
        return dict(
            series=s,
            display=LABELS[s],
            family=f["family"],
            first=f["first"],
            last=f["last"],
            n=f["trades"],
            f_roi=f["roi_pct"],
            u_roi=u["roi_pct"],
            f_spend=f["spend"],
            u_spend=u["spend"],
            f_wins=f["wins"],
            u_wins=u["wins"],
            f_cent_net=f["net_cents"],
            u_cent_net=u["net_cents"],
            f_standard_net=f["net_standard"],
            u_standard_net=u["net_standard"],
            f_pnl=f["pnl"],
            u_pnl=u["pnl"],
            late_n=ref["holdout", "favorite"]["trades"],
            late_f_spend=ref["holdout", "favorite"]["spend"],
            late_u_spend=ref["holdout", "underdog"]["spend"],
            late_f_wins=ref["holdout", "favorite"]["wins"],
            late_u_wins=ref["holdout", "underdog"]["wins"],
            late_f_roi=ref["holdout", "favorite"]["roi_pct"],
            late_u_roi=ref["holdout", "underdog"]["roi_pct"],
        )

    write_csv(out / "series.csv", [pair(s) for s in SPORTS + CRYPTO + WEATHER + OTHER])
    counts = defaultdict(lambda: defaultdict(int))
    by_series = {r["group"]: r["family"] for r in results}
    for s, info in coverage.items():
        fam = by_series[s]
        c = counts[fam]
        for k, n in info["times"][PRIMARY[fam]].items():
            c[k] += n
    audit = []
    for family, c in counts.items():
        audit.append(
            dict(
                family=family,
                eligible=c["eligible"],
                missing=c["missing_market"] + c["no_decision_bar"],
                invalid=c["invalid_decision_book"],
                tie=c["tie"],
                signals=c["decisions"],
                no_entry=c["no_entry_bar"] + c["invalid_entry_book"],
                paired=c["paired"],
            )
        )
    write_csv(out / "coverage.csv", audit)
    assert sum(x["paired"] for x in audit) == 64993
    rob = [
        r
        for r in read(private / "robustness.csv")
        if r["group"].startswith("All ") and r["timing"] == PRIMARY[r["group"][4:]]
    ]
    write_csv(
        out / "robustness.csv",
        trim(
            rob,
            "group side paired n_events eligible decision_now_roi one_dollar_roi near_even_n near_even_roi tight_active_n tight_active_roi time_clean_roi calendar_late_roi equal_event_roi",
        ),
    )
    witness = []
    for r in screens:
        if (
            r["slice"] == "fav50-55"
            and r["group"] in ("KXNBAGAME", "All Sports")
            and r["time"] == "pre30"
            and r["side"] == "underdog"
        ):
            witness.append(r)
    write_csv(
        out / "selection.csv",
        trim(
            witness,
            "group time side slice all_n all_net all_spend all_roi_pct early_n early_net validation_n validation_net hold_trades hold_pnl hold_roi_pct hold_ci_low_c hold_ci_high_c hold_p_one_sided holm_p failures",
        ),
    )
    metrics = dict(
        tests=len(screens),
        positive_full=sum(float(r["all_net"]) > 0 for r in screens),
        all_but_holm=sum(r["failures"] == "multiple_tests" for r in screens),
        passed=sum(int(r["passes"]) for r in screens),
        paired_market_times=len(raw),
        source_checks=manifest["checked_pair_rows"],
        source_strata=manifest["source_strata"],
        primary=sum(x["paired"] for x in audit),
        eligible=sum(x["eligible"] for x in audit),
        series=len(coverage),
        ledger_sha256=manifest["source_hashes"]["pairs.csv"],
    )
    write_csv(out / "sports_bands.csv", sports_bands(raw))
    statistics_for_readers(raw, screens, out)
    orders = limits.run(raw, out, btc_path)
    write_csv(out / "intervals.csv", uncertainty(raw, orders))
    nba.run(out)
    paired.run(raw, out)
    sensitivity.run(raw, coverage, out)
    missing.run(raw, coverage, out, quotes)
    inventory = microstructure.run(nfl, depth, raw, out)
    stress.run(raw, out)
    additional = queue_tables.run(
        nfl,
        depth,
        depth.parent / "mirror",
        Path(os.environ["STUDY_BTC_BOOKS"]),
        Path(os.environ["STUDY_LOBSTER"]),
        out,
        private,
        raw,
    )
    additional.update(
        order_panel.build(
            Path(os.environ["STUDY_BX"]),
            Path(os.environ["STUDY_PSX"]),
            Path(os.environ["STUDY_LOBSTER"]),
            out,
            private,
        )
    )
    provenance.publish(private, out, inventory, additional)
    metrics["economic_ledgers"] = dict(
        pairs=ledger_digest(private / "pairs.csv"),
        priority=ledger_digest(private / "priority_ledger.csv"),
    )
    metrics["aggregate_sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.iterdir())
        if p.suffix in (".csv", ".json") and p.name != "study.json"
    }
    (out / "study.json").write_text(
        json.dumps(metrics, sort_keys=True, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--depth", type=Path, required=True)
    cfg = parser.parse_args()
    for key in (
        "STUDY_BTC_TAPE",
        "STUDY_NFL",
        "STUDY_QUOTES",
        "STUDY_ARCHIVE",
        "STUDY_BTC_BOOKS",
        "STUDY_LOBSTER",
        "STUDY_BX",
        "STUDY_PSX",
    ):
        if not os.environ.get(key) or not Path(os.environ[key]).is_dir():
            parser.error("missing input " + key)
    os.umask(0o077)
    export(
        cfg.private.resolve(),
        cfg.out.resolve(),
        Path(os.environ["STUDY_BTC_TAPE"]).resolve(),
        cfg.depth.resolve(),
        Path(os.environ["STUDY_NFL"]).resolve(),
        Path(os.environ["STUDY_QUOTES"]).resolve(),
    )
