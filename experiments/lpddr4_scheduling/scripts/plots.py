#!/usr/bin/env python3
"""Shared plotting style and helpers for the study (static PNG for reports).

Style (dataviz method, light mode, printed reports): categorical slots in a
fixed order (blue, orange, aqua, yellow, magenta; the five pass the palette
validator in light mode, with a contrast warning for the last three, so every
figure is backed by a table in its report), thin bars with a gap between
neighbours, a recessive y grid, no top/right frame and a legend whenever
there are two series or more. Run with the
plotting venv: third_party/venv-plot/bin/python.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]   # fixed categorical order
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK2 = "#52514e"
GRID = "#e6e5e0"
REF = "#8a8984"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.titlesize": 11,
    "axes.labelsize": 10, "xtick.labelsize": 9, "ytick.labelsize": 9,
    "legend.fontsize": 9, "legend.frameon": False, "font.family": "DejaVu Sans",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True,
})


def grouped_bars(ax, groups, series, values, errors=None, colors=None, ylabel="",
                 refs=(), ymax=None, fmt=None):
    """Bars: x = groups, one bar per series in each group.

    values[s][g] and errors[s][g] (half widths) indexed by series and group;
    refs: (value, label) horizontal reference lines; fmt: label format for
    the value printed above each bar (None: no labels).
    """
    colors = colors or SERIES
    handles = []
    n = len(series)
    width = 0.8 / n
    x = np.arange(len(groups))
    for i, s in enumerate(series):
        pos = x - 0.4 + width * (i + 0.5)
        vals = [values[s][g] for g in groups]
        err = [errors[s][g] for g in groups] if errors else None
        handles.append(ax.bar(pos, vals, width * 0.92, color=colors[i], label=s, zorder=2,
                              yerr=err, error_kw={"elinewidth": 0.8, "capsize": 2, "ecolor": INK2}))
        if fmt:
            for p, v in zip(pos, vals):
                ax.text(p, v, fmt % v, ha="center", va="bottom", fontsize=7, color=INK2)
    for v, label in refs:
        ax.axhline(v, color=REF, lw=1, ls="--", zorder=1)
        ax.text(len(groups) - 0.45, v, " " + label, va="bottom", ha="right", fontsize=8, color=INK2)
    ax.set_xticks(x)
    ax.set_xticklabels(groups)
    ax.set_ylabel(ylabel)
    if ymax:
        ax.set_ylim(0, ymax)
    return handles


def save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
