"""Draw the manuscript's vector figures from the published summary tables only."""

import csv
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "paper/figures"
INK = "0.04"
GREY = "0.23"
SECONDARY = "0.36"
DATE = datetime(2026, 12, 20, tzinfo=timezone.utc)
plt.rcParams.update(
    {
        "font.family": "DejaVu Serif",
        "font.size": 9,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.spines.bottom": False,
        "axes.labelcolor": GREY,
        "text.color": INK,
        "xtick.color": GREY,
        "ytick.color": INK,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "axes.axisbelow": True,
        "axes.unicode_minus": True,
    }
)


def get(file):
    with (BASE / "tables" / f"{file}.csv").open() as f:
        return list(csv.DictReader(f))


def one(rows, **keys):
    matches = [r for r in rows if all(r[k] == v for k, v in keys.items())]
    if len(matches) != 1:
        raise ValueError(keys)
    return matches[0]


def save(fig, name):
    OUT.mkdir(exist_ok=True, parents=True)
    fig.savefig(
        OUT / (name + ".pdf"),
        dpi=220,
        metadata={"CreationDate": DATE, "ModDate": DATE, "Creator": "Matplotlib"},
    )
    plt.close(fig)


def loss_curves():
    table = get("order_results")
    base = one(table, feed="BX", design="tag", seconds="60", segment="all")
    dates = [
        r
        for r in get("order_effects")
        if r["design"] == "tag" and r["stratum"] == "date"
    ]
    fig, (left, right) = plt.subplots(
        1, 2, figsize=(6.43, 2.76), gridspec_kw={"width_ratios": [1.07, 1]}
    )
    fig.subplots_adjust(left=0.085, right=0.986, bottom=0.20, top=0.85, wspace=0.53)
    for ax, tag in [
        (left, "A. Cost of an unresolved case"),
        (right, "B. Loss by trading date"),
    ]:
        ax.set_title(tag, loc="left", fontsize=9.2, fontweight="semibold", pad=11)
        ax.tick_params(labelsize=8)
    for key, label, style, color in [
        ("path", "Ordered", "-", INK),
        ("min_last", "Min. depth + last trade", "--", GREY),
        ("minimum", "Min. depth only", ":", SECONDARY),
    ]:
        e = int(base[key + "_error"]) - int(base["terminal_error"])
        gain = int(base["terminal_unresolved"]) - int(base[key + "_unresolved"])
        left.plot(
            [0, 8],
            [10000 * (e - gain * x) / int(base["n"]) for x in [0, 0.08]],
            style,
            color=color,
            linewidth=1.45,
            label=label,
        )
    left.axhline(0, lw=0.7, color="0.5", zorder=0)
    left.set_xlim(0, 8)
    left.set_ylim(-1.02, 1.18)
    left.set_yticks([-1, -0.5, 0, 0.5, 1])
    left.set_xticks([0, 1, 2, 3, 4, 5, 6, 7, 8])
    left.set_xlabel("Undecided cost (% of an error)", fontsize=8.3)
    left.set_ylabel("Change in loss per 10,000", fontsize=8.2)
    left.legend(
        loc="upper right", fontsize=7.0, frameon=False, handlelength=2.1, borderpad=0.02
    )
    cross = (
        100
        * (int(base["path_error"]) - int(base["terminal_error"]))
        / (int(base["terminal_unresolved"]) - int(base["path_unresolved"]))
    )
    left.plot(cross, 0, "o", ms=3.8, color="k")
    left.annotate(
        f"{cross:.2f}%",
        xy=(cross, 0),
        xytext=(4.4, 0.22),
        ha="center",
        fontsize=7.4,
        arrowprops=dict(arrowstyle="-", lw=0.65, color=GREY),
    )
    right.axvline(0, color="0.55", lw=0.8)
    right.set_yticks(
        range(7),
        [datetime.strptime(t["name"], "%Y%m%d").strftime("%b %d") for t in dates],
    )
    right.set_ylim(6.55, -1.20)
    right.set_xticks([-1, 0, 1, 2])
    right.set_xlim(-1.63, 2.17)
    right.set_xlabel("Change in loss per 10,000", fontsize=8.3)
    for i, t in enumerate(dates):
        a, b = (float(t["loss_delta_" + v + "_per10k"]) for v in ["1", "5"])
        right.plot([a, b], [i, i], color="0.60", lw=1.1)
        right.plot(
            a,
            i,
            "o",
            ms=4.3,
            markeredgewidth=0.85,
            color=INK,
            mfc="white",
            label="1%" if i == 0 else None,
        )
        right.plot(
            b,
            i,
            "s",
            ms=3.6,
            markeredgewidth=0.85,
            color=INK,
            label="5%" if i == 0 else None,
        )
    right.legend(
        ncol=2,
        loc="upper right",
        frameon=False,
        fontsize=7.5,
        borderaxespad=0.1,
        handletextpad=0.1,
        columnspacing=1.2,
    )
    save(fig, "loss")


def comparison():
    table = get("venue_rates")
    dates = sorted(set(x["date"] for x in table) - {"pooled"})
    fig, ax = plt.subplots(figsize=(6.43, 2.72))
    fig.subplots_adjust(left=0.09, right=0.983, bottom=0.20, top=0.81)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="0.89", lw=0.55)
    ax.set_xlim(-0.50, len(dates) - 0.50)
    ax.set_xticks(
        range(len(dates)),
        [datetime.strptime(d, "%Y%m%d").strftime("%b %d\n%Y") for d in dates],
    )
    ax.tick_params(labelsize=8)
    for j, d in enumerate(dates):
        vals = [float(one(table, venue=v, date=d)["per10k"]) for v in ("BX", "PSX")]
        ax.plot([j, j], vals, color="0.63", lw=1.25)
        ax.plot(
            j,
            vals[0],
            "o",
            markerfacecolor="white",
            markeredgewidth=1.05,
            color=INK,
            ms=5,
        )
        ax.plot(j, vals[1], "s", color=INK, ms=4.0)
    cut = sum(t < "20191101" for t in dates) - 0.5
    ax.axvline(cut, color=".42", lw=0.8, ls=(0, (4, 3)))
    ax.set_ylabel("Failures per 10,000 tags", fontsize=8.6)
    ax.set_ylim(bottom=-0.03 * ax.get_ylim()[1], top=ax.get_ylim()[1] * 1.04)
    for x, txt in [
        ((cut - 0.5) / 2, "PSX under price setter pro rata"),
        ((cut + len(dates) - 0.5) / 2, "PSX under time priority"),
    ]:
        ax.text(
            x,
            1.065,
            txt,
            fontsize=8.1,
            ha="center",
            va="bottom",
            transform=ax.get_xaxis_transform(),
        )
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                marker=mk,
                color=INK,
                markerfacecolor=face,
                lw=0,
                ms=4.7,
                label=name,
            )
            for mk, face, name in [("o", "white", "BX"), ("s", INK, "PSX")]
        ],
        loc="upper center",
        frameon=False,
        fontsize=8.0,
        handletextpad=0.12,
        columnspacing=1.45,
        borderaxespad=0.05,
        ncol=2,
    )
    save(fig, "venues")


if __name__ == "__main__":
    loss_curves()
    comparison()
