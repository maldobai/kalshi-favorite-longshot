"""Rebuild the black-and-white manuscript figures from released counts."""

from datetime import datetime, timezone
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from study.price_check import PANEL, ROOT, select, total, groups, err, check
from study.price_measures import bundle, rate, by_day

INK = "#141414"
GREY = "#666666"
GRID = "#dedede"
STAMP = datetime(2026, 12, 20, tzinfo=timezone.utc)
plt.rcParams.update(
    {
        "font.family": "DejaVu Serif",
        "font.size": 9,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.spines.bottom": False,
        "axes.axisbelow": True,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.labelcolor": INK,
        "axes.unicode_minus": True,
    }
)


def write(fig, name, dest):
    dest.mkdir(exist_ok=True, parents=True)
    fig.savefig(
        dest / (name + ".pdf"),
        dpi=220,
        metadata={"CreationDate": STAMP, "ModDate": STAMP, "Creator": "Matplotlib"},
    )
    plt.close(fig)


def line_handles(a, b):
    return [
        Line2D(
            [], [], marker=mk, color=INK, markerfacecolor=face, lw=0, ms=4.8, label=lab
        )
        for mk, face, lab in [("o", "white", a), ("s", INK, b)]
    ]


def daily(fresh, dest):
    cohorts = [by_day(bundle(fresh, k, "Nasdaq")) for k in ("core", "other")]
    target = [r["date"] for r in cohorts[0]]
    if target != [r["date"] for r in cohorts[1]]:
        raise ValueError("date support differs")
    height = 0.21 * len(target) + 1.10
    fig, axes = plt.subplots(1, 3, figsize=(6.46, height), sharey=True)
    fig.subplots_adjust(
        left=0.155,
        right=0.985,
        top=1 - 0.64 / height,
        bottom=0.32 / height,
        wspace=0.21,
    )
    ypos = list(range(len(target)))
    labels = [datetime.strptime(k, "%Y%m%d").strftime("%d %b %Y") for k in target]
    for j, (ax, k, title) in enumerate(
        zip(
            axes,
            ("ordinary_rate", "different_rate", "right_rate"),
            ("A. At display (%)", "B. Off display (%)", "C. New correct"),
        )
    ):
        ax.set_title(title, fontsize=8.6, fontweight="bold", pad=9)
        ax.set_ylim(len(target) - 0.5, -0.5)
        ax.set_yticks(ypos, labels, fontsize=7.9)
        ax.tick_params(axis="x", labelsize=7.7)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=3))
        a, b = ([r[k] for r in c] for c in cohorts)
        for i, (small, large) in enumerate(zip(a, b)):
            ax.axhline(i, color=GRID, lw=0.45, zorder=-1)
            ax.plot([small, large], [i, i], lw=0.85, c="0.48")
        ax.plot(a, ypos, "o", ms=4.1, mec=INK, mfc="white", mew=0.95)
        ax.plot(b, ypos, "s", ms=3.1, c=INK)
        ax.set_xlim(left=0)
        mx = max(a + b)
        if j == 1:
            lower = 5 * int((min(a + b) - 1) // 5)
            ax.set_xlim(lower, 100.8)
        elif mx > 0:
            ax.set_xlim(-0.05 * mx, mx * 1.06)
    fig.legend(
        handles=line_handles("Five stocks", "Additional stocks"),
        loc="upper center",
        ncol=2,
        frameon=False,
        fontsize=8.5,
        borderaxespad=0.15,
        handletextpad=0.15,
        columnspacing=1.5,
    )
    write(fig, "daily", dest)


def bins(fresh, dest):
    p = bundle(fresh, "core", "Nasdaq")
    q = total(p["tags"])
    plain = total(select(p["tags"], different=0))
    figs, axes = plt.subplots(1, 2, figsize=(6.46, 2.73))
    figs.subplots_adjust(left=0.077, right=0.981, bottom=0.16, top=0.735, wspace=0.27)
    keys = ["E", "ms5000", "ms1000", "ms100", "ms10", "ms1", "P"]
    periods = ["All", "5 s", "1 s", "100", "10", "1", "Path"]
    for ax, label, field in zip(
        axes, ("A. Undecided per 10,000", "B. Errors per 10,000"), ("open", "mistakes")
    ):
        ax.set_title(label, pad=10, fontsize=9.2, fontweight="bold")

        def raw(v, m):
            return v[m + "_open"] if field == "open" else err(v, m)

        for values, style in (
            ([rate(raw(q, m), q["n"]) for m in keys], "solid"),
            (
                [
                    rate(raw(plain, m) + raw(q, "flag_E") - raw(plain, "E"), q["n"])
                    for m in keys
                ],
                "dashed",
            ),
        ):
            if style == "solid":
                ax.plot(
                    periods, values, color=INK, marker="o", ms=4, mfc="white", lw=1.2
                )
            else:
                ax.plot(
                    periods, values, color=GREY, ls="--", marker="s", ms=3.2, lw=1.1
                )
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.tick_params(labelsize=7.7)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.margins(x=0.065, y=0.12)
    figs.legend(
        handles=line_handles("Unconditional FIFO", "Common fallback"),
        loc="upper center",
        frameon=False,
        fontsize=8.3,
        ncol=2,
        borderaxespad=0.18,
        handletextpad=0.15,
        columnspacing=1.7,
    )
    write(figs, "granularity", dest)


def comparison(development, dest):
    fig, (left, right) = plt.subplots(1, 2, figsize=(6.46, 2.88), sharey=True)
    fig.subplots_adjust(left=0.133, right=0.985, bottom=0.15, top=0.77, wspace=0.12)
    for ax, group, title in [
        (left, "core", "A. Five stocks"),
        (right, "other", "B. Additional stocks"),
    ]:
        sample = select(development["tags"], group=group)
        days = sorted({r["date"] for r in sample})

        def gap(d, flag):
            parts = groups(
                [r for r in sample if r["date"] == d and (flag or not r["different"])],
                ("venue",),
            )
            xs = [parts[v,] for v in ("PSX", "BX")]
            a, b = [rate(err(j, "P") + j["P_conflict"], j["n"]) for j in xs]
            return a - b

        a = [gap(d, True) for d in days]
        b = [gap(d, False) for d in days]
        ax.set_title(title, fontsize=9.4, fontweight="bold", pad=9)
        ax.axvline(0, color="0.60", lw=0.7)
        ax.axhline(6.5, color="0.25", ls=(0, (3, 3)), lw=0.75)
        ax.set_ylim(8.5, -0.5)
        ax.set_xlim(-4, 21)
        ax.set_yticks(
            list(range(9)),
            [datetime.strptime(d, "%Y%m%d").strftime("%d %b %y") for d in days],
        )
        ax.set_xticks([0, 5, 10, 15, 20])
        ax.tick_params(labelsize=7.7)
        for i, d in enumerate(days):
            ax.plot([a[i], b[i]], [i, i], color="0.50", lw=1)
        ax.plot(a, range(9), "o", mfc="white", mec=INK, ms=4.5)
        ax.plot(b, range(9), "s", color=INK, ms=3.1)
    fig.legend(
        handles=line_handles("All exposures", "At-display histories"),
        loc="upper center",
        frameon=False,
        ncol=2,
        borderaxespad=0.1,
        fontsize=8.4,
        handletextpad=0.20,
        columnspacing=1.65,
    )
    write(fig, "psx", dest)


def generate(fresh, development, directory):
    daily(fresh, directory)
    bins(fresh, directory)
    comparison(development, directory)


if __name__ == "__main__":
    generate(
        check(PANEL / "fresh", "fresh"),
        check(PANEL / "development", "development"),
        ROOT / "paper/figures",
    )
