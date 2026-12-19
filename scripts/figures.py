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


def save(fig, name):
    OUT.mkdir(exist_ok=True, parents=True)
    fig.savefig(
        OUT / (name + ".pdf"),
        dpi=220,
        metadata={"CreationDate": DATE, "ModDate": DATE, "Creator": "Matplotlib"},
    )
    plt.close(fig)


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


def allocation():
    """A fixed illustrative path. The diamond is outside measured depth."""
    from matplotlib.patches import Rectangle

    fig = plt.figure(figsize=(6.45, 2.63))
    ax = fig.add_axes([0.005, 0.016, 0.99, 0.97])
    ax.set(xlim=(0, 9.6), ylim=(-0.12, 4.45))
    ax.axis("off")
    cols = (3.42, 5.88, 8.33)
    for cx, title in zip(cols, ("After addition", "After cancellation", "After trade")):
        ax.text(cx, 4.17, title, ha="center", va="center", fontsize=9.3)
    ax.plot([0.04, 9.55], [3.87, 3.87], lw=0.65, color=GREY)
    for x, v in zip(cols, (4, 2, 1)):
        ax.text(x, 3.51, str(v), ha="center", va="center", fontsize=10)
    ax.text(0.035, 3.51, "Visible quantity", va="center", fontsize=9)
    ax.plot([0.04, 9.55], [3.16, 3.16], lw=0.55, color=GRID)
    for i, (title, items, caption) in enumerate(
        [
            ("Cancel ahead", ["AATT", "TT", "T"], "One unit of credit"),
            ("Cancel behind", ["AATT", "AA", "A"], "No credit"),
        ]
    ):
        y = 2.64 - i * 1.37
        ax.text(0.035, y, title, va="center", fontsize=9.1)
        for j, (cx, units) in enumerate(zip(cols, items)):
            pos = units.count("A")
            nodes = list(units)
            if not (i == 0 and j == 2):
                nodes.insert(pos, "X")
            for k, ch in enumerate(nodes):
                x = cx + (k - (len(nodes) - 1) / 2) * 0.39
                if ch == "X":
                    ax.plot(
                        x,
                        y,
                        marker="D",
                        ms=6.0,
                        color=INK,
                        markerfacecolor="white",
                        markeredgewidth=1.1,
                    )
                else:
                    ax.add_patch(
                        Rectangle(
                            (x - 0.151, y - 0.16),
                            0.302,
                            0.32,
                            lw=0.72,
                            facecolor=INK if ch == "A" else ".80",
                            edgecolor=INK,
                        )
                    )
            if j < 2:
                ax.text(cx + 1.23, y, "→", fontsize=11, ha="center", va="center")
        ax.text(
            cols[-1],
            y - 0.40,
            caption,
            ha="center",
            va="center",
            fontsize=8.4,
            style="italic",
        )
    ax.plot([0.04, 9.55], [0.44, 0.44], lw=0.55, color=GRID)
    for x, m, c, text in [
        (0.18, "s", INK, "Original size"),
        (3.59, "D", "white", "Hypothetical bid"),
        (7.14, "s", ".80", "Later size"),
    ]:
        ax.plot(x, 0.08, marker=m, ms=5.8, mec=INK, mfc=c, mew=0.85)
        ax.text(x + 0.25, 0.08, text, fontsize=8.5, va="center")
    save(fig, "allocation")


def horizons():
    observations = get("queue_bounds")
    fig = plt.figure(figsize=(6.45, 2.99))
    for j, (sample, lead, title) in enumerate(
        [("football", "15", "(a) NFL"), ("bitcoin", "5", "(b) Bitcoin")]
    ):
        points = sorted(
            (
                r
                for r in observations
                if r["sample"] == sample
                and r["lead"] == lead
                and r["side"] == "underdog"
                and r["lag_ms"] == "250"
            ),
            key=lambda z: int(z["seconds"]),
        )
        x = list(range(len(points)))

        def y(k):
            return [100 * float(r[k]) / int(r["n"]) for r in points]

        ax = fig.add_axes([0.083 + 0.49 * j, 0.225, 0.406, 0.526])
        ax.set_xlim(-0.22, 6.24)
        ax.set_ylim(-5, 105)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_xticks(x, [str(v["seconds"]) for v in points])
        ax.tick_params(pad=4, labelsize=8)
        ax.set_title(title, pad=7, fontsize=10, loc="left")
        ax.fill_between(x, y("lower_units"), y("upper_units"), color=".87", zorder=1)
        ax.plot(x, y("lower_units"), color=GREY, lw=0.9, marker="_", ms=5)
        ax.plot(
            x, y("upper_units"), color=GREY, lw=1.25, marker="o", mfc="white", ms=4.4
        )
        ax.plot(
            x, y("naive_units"), color=INK, lw=1.20, ls=(0, (4, 2)), marker="s", ms=3.6
        )
    fig.text(
        0.5,
        0.048,
        "Order lifetime (seconds, discrete horizons)",
        ha="center",
        fontsize=9,
    )
    fig.text(0.01, 0.933, "Units per 100 signals", fontsize=9.2)
    from matplotlib.patches import Patch

    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                marker="s",
                ms=4,
                lw=1,
                color=INK,
                ls="--",
                label="At-price volume",
            ),
            Line2D(
                [], [], marker="o", ms=4, lw=1, color=GREY, mfc="w", label="Upper limit"
            ),
            Patch(facecolor=".87", label="Full range"),
        ],
        ncol=3,
        loc="upper right",
        bbox_to_anchor=(1.005, 1.025),
        frameon=False,
        handlelength=1.6,
        columnspacing=1.0,
        fontsize=8.1,
    )
    save(fig, "horizons")


def validation():
    fig = plt.figure(figsize=(6.45, 3.08))
    ax = fig.add_axes([0.128, 0.191, 0.83, 0.679])
    ax.set_xlim(-0.5, 37)
    ax.set_ylim(-0.6, 5.6)
    ax.grid(axis="x", lw=0.55, color=GRID)
    bench = get("tagged")
    ax.set_yticks(range(6), [v["symbol"] for v in bench[::-1]])
    ax.set_xticks(range(0, 36, 5))
    ax.tick_params(pad=5, labelsize=8.7)
    ax.axhline(0.47, lw=0.65, color=GREY)
    for j, z in enumerate(bench[::-1]):

        def rate(k):
            return 100 * int(z[k]) / int(z["n"])

        ax.plot(
            [rate("forced"), rate("possible")],
            [j, j],
            color=".54",
            lw=3.6,
            solid_capstyle="butt",
        )
        for k, m, c in [
            ("touch", "s", "white"),
            ("trade_only", "^", "white"),
            ("realized", "o", INK),
        ]:
            ax.plot(rate(k), j, ms=5.2, mec=INK, mfc=c, marker=m, mew=1)
    ax.set_xlabel("Share of sampled orders (%)", labelpad=6, fontsize=8.9)
    leg = [Line2D([], [], color=".54", lw=3.6, label="Ordered range")]
    for text, m, c in [
        ("Any print", "s", "white"),
        ("Trade volume only", "^", "white"),
        ("Observed", "o", INK),
    ]:
        leg.append(
            Line2D([], [], marker=m, ms=4.8, mec=INK, mfc=c, ls="none", label=text)
        )
    fig.legend(
        handles=leg,
        ncol=4,
        loc="upper center",
        bbox_to_anchor=(0.52, 1.015),
        columnspacing=1.1,
        handletextpad=0.45,
        handlelength=1.5,
        frameon=False,
        fontsize=8.4,
    )
    save(fig, "tagged")


if __name__ == "__main__":
    allocation()
    horizons()
    validation()
    frontier()
