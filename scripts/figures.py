"""Rebuild the equity manuscript's grayscale figures from verified counts."""

from datetime import datetime, timezone
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

from study.withdrawal_data import ROOT
from study.withdrawal_check import pick
from .tables import study, PANELS, NAMES

BLACK = "#101010"
GRAY = "#606060"
GRID = "#dedede"
STAMP = datetime(2026, 12, 20, tzinfo=timezone.utc)
plt.rcParams.update(
    {
        "font.family": "DejaVu Serif",
        "font.size": 9,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.bottom": False,
        "axes.spines.left": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.color": BLACK,
        "ytick.color": BLACK,
        "axes.unicode_minus": True,
    }
)


def save(fig, out, name):
    out.mkdir(exist_ok=True, parents=True)
    fig.savefig(
        out / ("w-" + name + ".pdf"),
        dpi=260,
        metadata={
            "CreationDate": STAMP,
            "ModDate": STAMP,
            "Creator": "Matplotlib",
            "Author": "Mohammed Aldobai",
        },
    )
    plt.close(fig)


def heads(ax, title):
    ax.set_title(title, fontweight="bold", fontsize=9.5, loc="left", pad=10)
    ax.grid(axis="x", color=GRID, lw=0.52)


def item(key, marker="o", open_face=False, shade=BLACK, ls="none"):
    return Line2D(
        [0],
        [0],
        color=shade,
        marker=marker,
        ms=4.5,
        mfc="white" if open_face else shade,
        mew=0.85,
        linestyle=ls,
        label=key,
        lw=1.1,
    )


def dates(r, out):
    # The dates remain in their design strata. Avoid drawing a time series
    # between unrelated calendar days.
    x = []
    for p in PANELS:
        days = pick(r.stats["sessions"], panel=p, group="core")
        if days:
            x.append((p, days))
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.0, 6.45))
    fig.subplots_adjust(top=0.936, left=0.187, right=0.975, wspace=0.23, bottom=0.132)
    heads(a, "A. Quantity width")
    heads(b, "B. Reduction recovered")
    keys = []
    labels = []
    y = 0
    for p, days in x:
        for ax in (a, b):
            ax.text(
                0,
                y,
                NAMES[p],
                ha="left",
                va="center",
                weight="bold",
                fontsize=8.8,
                transform=ax.get_yaxis_transform(),
                bbox=dict(edgecolor="none", facecolor="white", pad=0.6),
            )
        for z in days:
            y += 1
            keys.append(y)
            labels.append(r.day_name(z["date"]))
            a.plot([z["one_s"], z["hidden"]], [y, y], color="#868686", lw=0.85)
            a.plot(z["hidden"], y, "o", mfc="white", mec=BLACK, mew=0.95, ms=4.6)
            a.plot(z["status"], y, "|", color=GRAY, mew=1.5, ms=6.5)
            a.plot(z["one_s"], y, "o", color=BLACK, ms=3.75)
            b.plot(
                [z["status_recovery"], z["one_s_recovery"]],
                [y, y],
                color="#868686",
                lw=0.85,
            )
            b.plot(z["status_recovery"], y, "|", mew=1.5, ms=6.5, color=GRAY)
            b.plot(z["one_s_recovery"], y, "o", color=BLACK, ms=3.75)
        y += 1.72
    for ax in (a, b):
        ax.set_ylim(y - 1.1, -0.58)
        ax.set_yticks(keys, labels if ax is a else [""] * len(keys))
        ax.tick_params(labelsize=8.2)
    a.set_xlim(-1.5, max(60, a.get_xlim()[1]))
    a.set_xticks([0, 15, 30, 45, 60])
    b.set_xlim(min(48, b.get_xlim()[0]), 101)
    b.set_xticks([50, 60, 70, 80, 90, 100])
    a.set_xlabel("Shares per 100 submitted", labelpad=6)
    b.set_xlabel("Percent of no-link to linked gain", labelpad=6)
    fig.legend(
        handles=[
            item("No link", open_face=True),
            item("Withdrawal status", "|", shade=GRAY),
            item("Elapsed second"),
        ],
        loc="lower center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.56, 0.002),
        handlelength=1,
        handletextpad=0.5,
        fontsize=8.7,
    )
    save(fig, out, "dates")


def marks(r, out):
    z = [
        ("status", "Status"),
        ("five_s", "5 seconds"),
        ("one_s", "1 second"),
        ("ms100", "100 ms"),
        ("ms10", "10 ms"),
        ("ms1", "1 ms"),
        ("exact", "Exact event"),
        ("balance", "Linked size"),
        ("split", "Endpoint split"),
    ]
    panels = [p for p in ("initial", "seven", "month_day") if p in r.blocks]
    fig, axes = plt.subplots(1, len(panels), figsize=(7.08, 3.32), squeeze=False)
    fig.subplots_adjust(top=0.857, left=0.185, right=0.98, wspace=0.20, bottom=0.23)
    vals = [r.measure(i, p) for p in panels for i, _ in z]
    lo = min(0, min(v["lower_bp"] for v in vals))
    hi = max(0, max(v["upper_bp"] for v in vals))
    pad = (hi - lo) * 0.08
    for j, p in enumerate(panels):
        ax = axes[0, j]
        heads(ax, "ABC"[j] + ". " + NAMES[p])
        ax.set_xlim(lo - pad, hi + pad)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=3, steps=[1, 2, 2.5, 5, 10]))
        ax.set_ylim(8.6, -0.43)
        ax.axvline(0, color=GRAY, lw=0.94, ls="--")
        ax.axhline(7.5, color=GRID, lw=0.9)
        for y, (k, _) in enumerate(z):
            v = r.measure(k, p)
            low, high = v["lower_bp"], v["upper_bp"]
            ax.plot([low, high], [y, y], color=BLACK, lw=1.1)
            ax.plot([low, high], [y, y], "|", color=BLACK, ms=6, mew=1)
            ax.plot(v["actual_bp"], y, "o", mfc=BLACK, mec="white", mew=0.48, ms=4)
        ax.set_yticks(
            list(range(len(z))), [key for _, key in z] if not j else [""] * len(z)
        )
        ax.tick_params(axis="x", labelsize=8)
    fig.text(0.58, 0.066, "Basis points of submitted notional", ha="center", size=9)
    save(fig, out, "marks")


def budget(r, out):
    fig, axes = plt.subplots(1, 2, figsize=(7.02, 3.35))
    fig.subplots_adjust(left=0.092, right=0.97, bottom=0.285, top=0.855, wspace=0.20)
    keys = [
        ("ideal", "Exact quantity", "none", True, GRAY, ":"),
        ("by_width", "Mark width", "o", False, BLACK, "-"),
        ("by_notional", "Notional", "s", True, BLACK, "--"),
        ("uniform", "Uniform", "none", False, GRAY, "-."),
    ]
    for i, p in enumerate(("initial", "seven")):
        ax = axes[i]
        points = sorted(
            pick(r.stats["lookup"], panel=p, group="core"), key=lambda w: w["pct"]
        )
        heads(ax, "AB"[i] + ". " + NAMES[p])
        ax.grid(axis="y", color=GRID, lw=0.52)
        for col, label, marker, unfilled, shade, line in keys:
            ax.plot(
                [v["pct"] for v in points],
                [v[col] for v in points],
                label=label,
                marker=marker,
                mfc="white" if unfilled else shade,
                mec=shade,
                mew=0.8,
                ms=3.85,
                ls=line,
                color=shade,
                lw=1.2,
            )
        ax.set_xticks([0, 10, 25, 50, 75, 100])
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_xlim(-2, 102)
        ax.set_ylim(-2, 103)
        ax.tick_params(labelsize=8.4)
    axes[0].set_ylabel("Width removed (%)", labelpad=5)
    fig.text(
        0.53, 0.145, "Records requested (% of uncertain orders)", ha="center", size=9
    )
    fig.legend(
        handles=[item(*x[1:]) for x in keys],
        loc="lower center",
        frameon=False,
        bbox_to_anchor=(0.51, -0.012),
        ncol=4,
        handlelength=2.2,
        columnspacing=1.6,
        fontsize=8.5,
    )
    save(fig, out, "budget")


def charts(r, out):
    dates(r, out)
    marks(r, out)
    budget(r, out)


if __name__ == "__main__":
    charts(study(), ROOT / "paper/figures")
