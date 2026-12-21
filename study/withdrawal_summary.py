"""Recompute article statistics from the anonymous withdrawal tables."""

import argparse
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from .withdrawal_check import ROOT_DATA, check, group, pick, require, total
from .withdrawal_data import check_folder, read
from .withdrawal_panel import write


def percent(a, b):
    return a * 100 / b if b else None


def bp(a, b):
    # Half price ticks of marked cash, whole ticks of submitted notional.
    return a * 5000 / b if b else None


def width(x):
    return percent(x["high"] - x["low"], x["shares"])


def fraction(a, b, c):
    # Share of the unlinked-to-balance contraction captured at step b.
    return percent(a - b, a - c) if a > c else None


def block_keys(x):
    old = x["family"]
    if old == "july":
        return ["july_" + x["venue"].lower()]
    if old == "pairs":
        return [
            x["venue"].lower() + ("_before" if x["date"] < "20191101" else "_after")
        ]
    if old == "matched":
        return ["matched", "crossfile" if x["date"] == "20190530" else "seven"]
    return [old]


def blocks(data):
    split = defaultdict(lambda: defaultdict(list))
    for k, table in data.items():
        if k in ("files", "stock_totals"):
            continue
        for x in table:
            for label in block_keys(x):
                split[label][k].append(x)
    return dict(split)


def grid(rows):
    return {k: total(v) for k, v in group(rows, ("service", "info")).items()}


def comparison(rows):
    stats = grid(rows)
    b = stats["free", "hidden"]

    def gap(s, m):
        return width(stats[s, m])

    un = gap("free", "hidden")
    linked = gap("free", "balance")
    status = gap("free", "status")
    second = gap("free", "one_s")
    m = gap("mixed", "hidden")
    msecond = gap("mixed", "one_s")
    smaller = gap("mixed", "balance")
    exposure = un - linked
    priority = un - m
    return dict(
        n=b["n"],
        shares=b["shares"],
        filled=b["filled"],
        hidden=un,
        status=status,
        one_s=second,
        exact=gap("free", "exact"),
        balance=linked,
        status_recovery=fraction(un, status, linked),
        one_s_recovery=fraction(un, second, linked),
        mixed_hidden=m,
        mixed_second=msecond,
        mixed_balance=smaller,
        mixed_recovery=fraction(m, msecond, smaller),
        whole_hidden=gap("whole", "hidden"),
        whole_status=gap("whole", "status"),
        whole_second=gap("whole", "one_s"),
        whole_exact=gap("whole", "exact"),
        whole_recovery=fraction(
            gap("whole", "hidden"), gap("whole", "one_s"), gap("whole", "exact")
        ),
        priority_effect=priority,
        link_effect=exposure,
        timing_less_priority=un - second - priority,
        amount_less_priority=exposure - priority,
        interaction=(un - status)
        - (gap("free", "total") - gap("free", "status_total")),
        signed_low=bp(stats["free", "one_s"]["left"], b["notional"]),
        signed_high=bp(stats["free", "one_s"]["right"], b["notional"]),
        truth=bp(b["actual"], b["notional"]),
    )


def series(rows, label, g):
    out = []
    for (d,), subset in group(rows, ("date",)).items():
        out.append(dict(panel=label, group=g, date=d, **comparison(subset)))
    return out


def describe(rows):
    s = grid(rows)
    n = s["free", "hidden"]["n"]

    def measured(d):
        return d is not None

    def count(key, limit):
        return sum(r[key] > limit for r in ds if measured(r[key]))

    ds = [comparison(z) for z in group(rows, ("date",)).values()]
    return dict(
        **comparison(rows),
        dates=len(ds),
        equal_day_recovery=sum(
            r["one_s_recovery"] for r in ds if measured(r["one_s_recovery"])
        )
        / max(1, sum(measured(r["one_s_recovery"]) for r in ds))
        if any(measured(r["one_s_recovery"]) for r in ds)
        else None,
        valid_dates=sum(measured(r["one_s_recovery"]) for r in ds),
        above_half=count("one_s_recovery", 50),
        timing_larger=count("timing_less_priority", 0),
        link_larger=count("amount_less_priority", 0),
        complements=count("interaction", 0),
        equal_order_hidden=s["free", "hidden"]["fraction_width"] / n / 1e7,
        equal_order_one_s=s["free", "one_s"]["fraction_width"] / n / 1e7,
    )


def measurements(rows, signs):
    counts = grid(rows)
    cert = {
        k: total(v) for k, v in group(signs, ("service", "info", "valuation")).items()
    }
    for (mode, step), x in sorted(counts.items()):
        t = x["notional"]
        result = dict(
            service=mode,
            info=step,
            n=x["n"],
            shares=x["shares"],
            fill_pct=percent(x["filled"], x["shares"]),
            lo_pct=percent(x["low"], x["shares"]),
            hi_pct=percent(x["high"], x["shares"]),
            width=width(x),
            mean_width=x["fraction_width"] / x["n"] / 1e7,
            invalid=x["invalid"],
            outside=x["wrong_qty"],
            open=x["open"],
            error=x["fp"] + x["fn"],
            unresolved=percent(x["open"], x["n"]),
            unresolved_hits=percent(x["open_hits"], x["hits"]),
            point_pct=percent(x["point_qty"], x["n"]),
            marked=x["marked"],
            marked_pct=percent(x["marked"], x["n"]),
            actual_bp=bp(x["actual"], t),
            execution_bp=bp(x["execution"], t),
            lower_bp=bp(x["left"], t),
            upper_bp=bp(x["right"], t),
            interval_bp=bp(x["right"] - x["left"], t),
            credit_lo=bp(x["credit_left"], t),
            credit_hi=bp(x["credit_right"], t),
            price_lo=bp(x["price_left"], t),
            price_hi=bp(x["price_right"], t),
        )
        for v in ["display", "price", "credit"]:
            z = cert.get((mode, step, v), {})
            eligible = z.get("stocks", 0)
            result[v + "_days"] = eligible
            for k in [
                "truth_plus",
                "truth_minus",
                "truth_zero",
                "plus",
                "minus",
                "wrong",
                "missed",
                "undecided",
            ]:
                result[v + "_" + k] = z.get(k, 0)
            result[v + "_rate"] = percent(
                eligible - z.get("undecided", 0) - z.get("wrong", 0), eligible
            )
        yield result


def robustness(rows, issuers):
    days = sorted({x["date"] for x in rows})
    cuts = [("date", lambda x: x["date"])]
    if all(d.isdigit() for d in days):
        cuts += [
            ("week", lambda x: date.fromisoformat(x["date"]).strftime("%G-W%V")),
            ("month", lambda x: x["date"][:6]),
        ]
    for unit, rule in cuts:
        vals = sorted({rule(x) for x in rows})
        if len(vals) < 2:
            continue
        for v in vals:
            sample = [x for x in rows if rule(x) != v]
            yield dict(unit=unit, omitted=v, **comparison(sample))
    # Per-issuer totals omit dollar data and the aggregate-only methods.
    if issuers:
        for name in sorted({x["symbol"] for x in issuers}):
            z = grid([x for x in issuers if x["symbol"] != name])

            def gap(s, k):
                return width(z[s, k])

            u = gap("free", "hidden")
            q = gap("free", "one_s")
            a = gap("free", "balance")
            m = gap("mixed", "hidden")
            t = gap("mixed", "one_s")
            b = gap("mixed", "balance")
            yield dict(
                unit="symbol",
                omitted=name,
                n=z["free", "hidden"]["n"],
                shares=z["free", "hidden"]["shares"],
                filled=z["free", "hidden"]["filled"],
                hidden=u,
                status=gap("free", "status"),
                one_s=q,
                exact=gap("free", "exact"),
                balance=a,
                status_recovery=fraction(u, gap("free", "status"), a),
                one_s_recovery=fraction(u, q, a),
                mixed_hidden=m,
                mixed_second=t,
                mixed_balance=b,
                mixed_recovery=fraction(m, t, b),
                whole_hidden=gap("whole", "hidden"),
                whole_status=gap("whole", "status"),
                whole_second=gap("whole", "one_s"),
                whole_exact=gap("whole", "exact"),
                whole_recovery=fraction(
                    gap("whole", "hidden"), gap("whole", "one_s"), gap("whole", "exact")
                ),
                priority_effect=u - m,
                link_effect=u - a,
                timing_less_priority=m - q,
                amount_less_priority=m - a,
                interaction=None,
                signed_low=None,
                signed_high=None,
                truth=None,
            )


def loss(x):
    # End minus start. An open decision costs a fixed fraction of an error.
    e = x["end_wrong"] - x["start_wrong"]
    cut = x["start_open"] - x["end_open"]
    return dict(
        n=x["n"],
        before_open=x["start_open"],
        after_open=x["end_open"],
        new_yes=x["new_yes"],
        new_no=x["new_no"],
        new_wrong=x["new_wrong"],
        reopen=x["reopen"],
        flips=x["flips"],
        errors_before=x["start_wrong"],
        errors_after=x["end_wrong"],
        correct_rate=10000 * (x["new_yes"] + x["new_no"]) / x["n"],
        error_change=10000 * e / x["n"],
        same_free=x["also_free"],
        delta1=(100 * e - cut) * 100 / x["n"],
        delta5=(100 * e - 5 * cut) * 100 / x["n"],
        cost_pct=percent(e, cut) if e >= 0 and cut > 0 else None,
    )


def priorities(x):
    w = x["unlinked_width"]
    return dict(
        pct=x["pct"],
        marked=x["marked"],
        positive_width=x["uncertain"],
        requests=x["requested"],
        actual_pct=percent(x["requested"], x["marked"]),
        ideal=percent(w - x["ideal_width"], w),
        uniform=percent(w - x["uniform_width"], w),
        by_notional=percent(w - x["notional_width"], w),
        by_width=percent(w - x["largest_width"], w),
        days=x["days"],
        notional_sign=x["notional_cert"],
        width_sign=x["largest_cert"],
        lo=bp(x["largest_left"], x["notional"]),
        hi=bp(x["largest_right"], x["notional"]),
    )


def disclosure(rows, endings):
    """Separate the timing component and evaluate conditional replies."""
    d = grid(rows)
    w = total(endings)
    count = sum(x["n"] for x in endings if x["ending"] in ("retired", "reduced"))

    def per(k):
        return percent(w[k], w["shares"])

    def span(h):
        return width(d["free", h])

    def remaining(h):
        return fraction(span("status"), span(h), span("exact"))

    return dict(
        n=w["n"],
        withdrawals=count,
        shares=w["shares"],
        candidates=w["candidate_records"],
        profiles=w["profiles"],
        zero_bits=w["bits_zero"],
        one_bit=w["bits_one"],
        two_bits=w["bits_two"],
        more_bits=w["bits_more"],
        split_exact=w["split_exact"],
        zero_pct=percent(w["bits_zero"], count),
        at_most_one_pct=percent(w["bits_zero"] + w["bits_one"], count),
        split_exact_pct=percent(w["split_exact"], count),
        split_exact_if_changed=percent(
            w["split_exact"] - w["bits_zero"], count - w["bits_zero"]
        ),
        before=per("early_gap"),
        after=per("late_gap"),
        before_sec=per("second_early"),
        after_sec=per("second_late"),
        status=span("status"),
        half=span("half"),
        median=span("median"),
        split=span("split"),
        second=span("one_s"),
        exact=span("exact"),
        split_recovery=remaining("split"),
        second_recovery=remaining("one_s"),
        status_error=per("status_error"),
        half_error=per("half_error"),
        median_error=per("median_error"),
        split_error=per("split_error"),
    )


def calculate(data):
    outputs = {
        k: []
        for k in [
            "frontier",
            "benchmarks",
            "disclosure",
            "disclosure_sessions",
            "effects",
            "sessions",
            "influence",
            "transitions",
            "lookup",
        ]
    }
    for label, part in sorted(blocks(data).items()):
        for (g, q, m), obs in sorted(
            group(part["benchmarks"], ("group", "quote", "info")).items()
        ):
            x = total(obs)
            k = x["notional"]
            outputs["benchmarks"].append(
                dict(
                    panel=label,
                    group=g,
                    quote=q,
                    info=m,
                    n=x["n"],
                    marked=x["marked"],
                    paired_pct=percent(x["marked"], x["n"]),
                    same_mid=x["same_mid"],
                    same_pct=percent(x["same_mid"], x["marked"]),
                    actual=bp(x["actual"], k),
                    lower=bp(x["left"], k),
                    upper=bp(x["right"], k),
                    eligible=x["stocks"],
                    positive=x["plus"],
                    negative=x["minus"],
                    signed=x["plus"] + x["minus"],
                    wrong=x["wrong"],
                )
            )
        for (g, sample), rows in sorted(
            group(part["cells"], ("group", "sample")).items()
        ):
            signs = pick(part["certification"], group=g, sample=sample)
            for r in measurements(rows, signs):
                outputs["frontier"].append(
                    dict(panel=label, group=g, sample=sample, **r)
                )
            if sample != "primary":
                continue
            outputs["effects"].append(dict(panel=label, group=g, **describe(rows)))
            if g != "common":
                t = pick(part["endings"], group=g)
                outputs["disclosure"].append(
                    dict(panel=label, group=g, **disclosure(rows, t))
                )
                for (day,), sub in group(rows, ("date",)).items():
                    scores = disclosure(sub, pick(t, date=day))
                    changed = scores["withdrawals"] - scores["zero_bits"]
                    exact = scores["split_exact"] - scores["zero_bits"]
                    outputs["disclosure_sessions"].append(
                        dict(
                            panel=label,
                            group=g,
                            date=day,
                            **scores,
                            nontrivial=changed,
                            recovered=exact,
                            narrower_than_second=int(
                                scores["split"] < scores["second"]
                            ),
                            recovered_majority=int(2 * exact > changed)
                            if changed
                            else None,
                        )
                    )
            outputs["sessions"].extend(series(rows, label, g))
            if g == "core" and label in ("initial", "matched", "month_day", "seven"):
                names = (
                    pick(data["stock_totals"], family=label, group=g)
                    if label != "seven"
                    else []
                )
                for r in robustness(rows, names):
                    outputs["influence"].append(dict(panel=label, **r))
        for (g, sample, kind), rows in sorted(
            group(part["transitions"], ("group", "sample", "contrast")).items()
        ):
            outputs["transitions"].append(
                dict(
                    panel=label,
                    group=g,
                    sample=sample,
                    contrast=kind,
                    **loss(total(rows)),
                )
            )
        for (g, pct), rows in sorted(group(part["requests"], ("group", "pct")).items()):
            outputs["lookup"].append(
                dict(panel=label, group=g, **priorities(dict(total(rows), pct=pct)))
            )
    return outputs


def render(outputs, path):
    for name, rows in outputs.items():
        plain = [
            {k: format(x, ".8f") if isinstance(x, float) else x for k, x in row.items()}
            for row in rows
        ]
        write(path / (name + ".csv"), plain)


def diagnostics(root, data):
    from .withdrawal_horizons import validate
    from .withdrawal_identity import REFERENCE
    from .withdrawal_quotes import verify as verify_quotes

    validation = root.parent / "validation"
    validate(validation / "limits.csv", data)
    verify_quotes(validation, data)
    ids = read(validation / "calendar.csv")
    require(
        len(ids) == len(REFERENCE) and {r["label"] for r in ids} == set(REFERENCE),
        "date checks",
    )
    for r in ids:
        proposed, prices = REFERENCE[r["label"]]
        require(
            r["proposed_date"] == proposed and len(prices) == int(r["controls"]),
            "calendar specification",
        )
        require(
            0 <= int(r["matched"]) <= int(r["controls"])
            and 0 <= int(r["opens"]) <= 5
            and 0 <= int(r["closes"]) <= 5,
            "calendar support",
        )
    print("Reconciled five horizons, quote comparisons and calendar controls.")


def verify(raw=ROOT_DATA, results=None):
    if results is None:
        results = raw.parent / "withdrawal_summary"
    data = check(raw)
    diagnostics(raw, data)
    estimates = calculate(data)
    with TemporaryDirectory() as dest:
        folder = Path(dest)
        render(estimates, folder)
        require(
            {p.name for p in results.glob("*.csv")}
            == {p.name for p in folder.glob("*.csv")},
            "summary inventory",
        )
        for p in folder.iterdir():
            require(
                p.read_bytes() == (results / p.name).read_bytes(),
                "changed estimates " + p.name,
            )
    for v in estimates["effects"]:
        if v["group"] == "core" and v["panel"] in (
            "initial",
            "seven",
            "matched",
            "month_day",
        ):
            print(
                v["panel"],
                v["n"],
                "orders",
                *[f"{v[k]:.4f}" for k in ("hidden", "status", "one_s", "balance")],
            )
    return estimates


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT_DATA)
    parser.add_argument("--out", type=Path)
    c = parser.parse_args()
    if c.out:
        dest = check_folder(c.out)
        require(not any(dest.iterdir()), "use an empty output directory")
        data = check(c.root)
        diagnostics(c.root, data)
        render(calculate(data), dest)
    else:
        verify(c.root)
