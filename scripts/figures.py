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
GRID = "0.84"
DARK = "0.08"
SECONDARY = "0.36"
DATE = datetime(2026, 12, 19, tzinfo=timezone.utc)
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


def fmt(x):
    return f"{x:+.2f}".replace("-", "−")


def save(fig, name):
    OUT.mkdir(exist_ok=True, parents=True)
    fig.savefig(
        OUT / (name + ".pdf"),
        dpi=220,
        metadata={"CreationDate": DATE, "ModDate": DATE, "Creator": "Matplotlib"},
    )
    plt.close(fig)


def families():
    rows = get("families")
    fig = plt.figure(figsize=(6.38, 2.92))
    fig.text(
        0.01, 0.917, "Average net cents per contract", fontsize=10, weight="normal"
    )
    legend = [
        Line2D(
            [0],
            [0],
            marker=m,
            color=c,
            lw=1.15,
            markersize=4.7,
            markerfacecolor=c if m == "o" else "white",
            markeredgecolor=c,
            label=label,
        )
        for c, m, label in [(DARK, "o", "Favorite"), (SECONDARY, "D", "Underdog")]
    ]
    fig.legend(
        handles=legend,
        ncol=2,
        loc="upper right",
        frameon=False,
        bbox_to_anchor=(1, 1),
        fontsize=8.4,
        columnspacing=1.2,
    )
    for i, sample in enumerate(["all", "holdout"]):
        ax = fig.add_axes([0.171 + i * 0.42, 0.125, 0.312, 0.675])
        ax.set_ylim(-0.48, 3.5)
        ax.set_xlim(-11.1, 5.5)
        ax.set_xticks([-10, -5, 0, 5])
        ax.set_yticks([])
        ax.tick_params(axis="x", pad=4, labelsize=8)
        ax.xaxis.grid(True, c=GRID, lw=0.6)
        ax.axvline(0, color=GREY, lw=0.87)
        ax.set_title(
            ["(a) Full sample", "(b) Late dates by series"][i],
            fontsize=8.9,
            weight="normal",
            pad=6,
            loc="left",
        )
        for j, (fam, t, name) in enumerate(
            [
                ("Sports", "pre30", "Sports"),
                ("Crypto", "minute5", "Crypto"),
                ("Weather", "local10", "Weather"),
                ("Equity", "ny13", "Indices"),
            ]
        ):
            mid = 3 - j
            if i == 0:
                ax.text(
                    -0.075,
                    mid,
                    name,
                    fontsize=9.2,
                    ha="right",
                    va="center",
                    transform=ax.get_yaxis_transform(),
                )
            if j:
                ax.axhline(
                    mid + 0.5,
                    xmin=-0.5 if i == 0 else 0,
                    xmax=1.26,
                    color=GRID,
                    lw=0.63,
                    clip_on=False,
                )
            for k, side in enumerate(["favorite", "underdog"]):
                r = one(rows, family=fam, time=t, side=side, sample=sample)
                val, lo, hi = [
                    float(r[x]) for x in ["avg_net_c", "ci_low_c", "ci_high_c"]
                ]
                y = mid + 0.16 - k * 0.32
                color = (DARK, SECONDARY)[k]
                ax.hlines(y, lo, hi, color=color, lw=1.6)
                ax.plot(
                    val,
                    y,
                    marker=("o", "D")[k],
                    ms=4.7 if not k else 4.2,
                    color=color,
                    markerfacecolor=color if k == 0 else "white",
                    markeredgewidth=1.15,
                )
                ax.text(
                    1.02,
                    y,
                    fmt(val),
                    ha="left",
                    va="center",
                    color=color,
                    transform=ax.get_yaxis_transform(),
                    fontsize=8.5,
                )
    save(fig, "families")


def bands():
    rows = get("sports_bands")
    fig = plt.figure(figsize=(6.38, 2.60))
    ax = fig.add_axes([0.087, 0.25, 0.89, 0.575])
    ax.set_ylim(-6.2, 3.5)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.axhline(0, c=GREY, lw=0.85)
    ax.set_xticks(range(10))
    ax.set_xlim(-0.6, 9.6)
    ax.set_xticklabels(
        [str(x) + "–" + str(x + 5) for x in range(0, 50, 5)], fontsize=8.1
    )
    ax.set_yticks([-6, -4, -2, 0, 2])
    ax.tick_params(axis="y", labelsize=8)
    for i, r in enumerate(rows):
        before = float(r["hit_pct"]) - float(r["dog_mid_pct"])
        after = float(r["net_c"])
        ax.plot([i - 0.09, i + 0.09], [before, after], lw=1.2, c=GRID)
        ax.scatter(
            i - 0.09, before, s=31, facecolor="white", edgecolor=DARK, lw=1.5, zorder=4
        )
        ax.vlines(
            i + 0.09,
            float(r["low"]),
            float(r["high"]),
            lw=1.15,
            color=SECONDARY,
            zorder=2,
        )
        ax.scatter(i + 0.09, after, color=DARK, marker="D", s=19, zorder=4)
    ax.set_xlabel("Underdog midpoint at the decision (cents)", labelpad=7, fontsize=8.6)
    fig.text(0.012, 0.902, "Cents per contract", fontsize=9.2, weight="normal")
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                marker="o",
                markerfacecolor="white",
                markeredgecolor=DARK,
                mew=1.3,
                ls="none",
                label="Payout less midpoint",
                markersize=5,
            ),
            Line2D(
                [],
                [],
                marker="D",
                color=DARK,
                ls="none",
                label="Net profit and 95% interval",
                markersize=4.5,
            ),
        ],
        ncol=2,
        loc="upper right",
        frameon=False,
        bbox_to_anchor=(1, 1),
        fontsize=8.2,
        columnspacing=0.8,
        handletextpad=0.25,
    )
    save(fig, "bands")


def frontier():
    rows = get("frontier")
    fig = plt.figure(figsize=(6.38, 2.7))
    for j, (group, side, title, limits, ticks) in enumerate(
        [
            (
                "NBA_band",
                "underdog",
                "(a) NBA underdogs",
                (-38, 49),
                [-30, -15, 0, 15, 30, 45],
            ),
            (
                "BTC",
                "favorite",
                "(b) Bitcoin favorites",
                (-2.3, 11.1),
                [-2, 0, 2, 4, 6, 8, 10],
            ),
        ]
    ):
        sub = [x for x in rows if x["group"] == group and x["side"] == side]
        x = [int(z["pct"]) for z in sub]
        low = [float(z["min_net"]) for z in sub]
        high = [float(z["max_net"]) for z in sub]
        ax = fig.add_axes([0.084 + 0.491 * j, 0.254, 0.403, 0.603])
        ax.set_ylim(*limits)
        ax.set_xlim(-2, 102)
        ax.set_yticks(ticks)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_title(title, loc="left", fontsize=9.6, pad=6)
        ax.tick_params(labelsize=8, pad=3)
        ax.grid(axis="y", lw=0.5, color=GRID)
        ax.fill_between(x, low, high, color=".88", zorder=1)
        ax.axhline(0, c="0.23", lw=0.8, ls=(0, (3, 2)), zorder=2)
        ax.plot(x, low, marker="o", color=INK, ms=3, lw=1.0, zorder=3)
        ax.plot(x, high, marker="o", mfc="white", color=INK, ms=3, lw=1.0, zorder=3)
    fig.text(
        0.5, 0.044, "Share of touch-only orders credited (%)", ha="center", fontsize=9
    )
    save(fig, "frontier")


def timing():
    data = get("nba")
    fig = plt.figure(figsize=(6.38, 2.45))
    ax = fig.add_axes([0.096, 0.246, 0.862, 0.601])
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    for leg, c, m, label in [
        ("0", DARK, "o", "Original listing"),
        ("1", SECONDARY, "s", "Other listing"),
    ]:
        rows = [r for r in data if r["sample"] == "main" and r["leg"] == leg]
        ax.plot(
            [int(r["lead"]) for r in rows],
            [float(r["roi_pct"]) for r in rows],
            c=c,
            marker=m,
            lw=1.2,
            ms=4.1,
            markerfacecolor=c if leg == "0" else "white",
            markeredgewidth=1,
            ls="-" if leg == "0" else "--",
            label=label,
        )
    ax.set_xlim(61, 4)
    ax.set_ylim(0, 22)
    ax.set_xticks([60, 45, 35, 30, 25, 20, 15, 10, 5])
    ax.set_yticks([0, 5, 10, 15, 20], ["0%", "5%", "10%", "15%", "20%"])
    ax.set_xlabel("Minutes before listed start", fontsize=8.5, labelpad=6)
    ax.axvline(30, c=GREY, alpha=0.7, lw=0.7, ls=":", zorder=-1)
    fig.text(0.014, 0.904, "Return on spend", fontsize=9.5, weight="normal")
    fig.legend(
        loc="upper right",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(1, 1.008),
        fontsize=8.2,
    )
    save(fig, "timing")


if __name__ == "__main__":
    for fn in [families, bands, frontier, timing]:
        fn()
