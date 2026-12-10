"""Shared matplotlib style + a few chart helpers so all figures look the same.

Palette: validated categorical order (blue, orange, aqua) — at most 3 series per chart.
Thin marks, recessive grid, no top/right spines, text in neutral inks.
"""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
SERIES = [BLUE, ORANGE, AQUA]
TEXT, TEXT_2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"


def setup() -> None:
    plt.rcParams.update({
        "figure.figsize": (7, 4), "figure.dpi": 110, "savefig.dpi": 200,
        "savefig.bbox": "tight", "figure.facecolor": "white",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": NEUTRAL, "axes.labelcolor": TEXT_2, "axes.titlecolor": TEXT,
        "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "axes.prop_cycle": plt.cycler(color=SERIES),
        "xtick.color": TEXT_2, "ytick.color": TEXT_2, "font.size": 10,
        "lines.linewidth": 2, "lines.markersize": 7, "legend.frameon": False,
    })


def save(fig, name: str) -> None:
    config.FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(config.FIGURES / f"{name}.png")


def rate_plot(table: pd.DataFrame, ax=None, ref: float | None = 0.5, color: str = BLUE,
              label: str | None = None, offset: float = 0.0, ylabel: str = "Winrate"):
    """Point + CI per group from stats_tests.rate_table / mean_table output.

    Small grey numbers under each CI = number of games in the group.
    """
    ax = ax or plt.gca()
    x = np.arange(len(table)) + offset
    mid = table["rate"] if "rate" in table else table["mean"]
    ax.errorbar(x, mid, yerr=[mid - table["ci_low"], table["ci_high"] - mid], fmt="o",
                color=color, ecolor=color, elinewidth=1.5, capsize=0, label=label)
    for xi, lo, n in zip(x, table["ci_low"], table["n"]):
        ax.annotate(f"{n}", (xi, lo), xytext=(0, -10), textcoords="offset points",
                    ha="center", fontsize=7, color=TEXT_2)
    if ref is not None:
        ax.axhline(ref, color=NEUTRAL, lw=1, ls="--", zorder=0)
    ax.set_xticks(np.arange(len(table)), [str(i) for i in table.index])
    ax.set_ylabel(ylabel)
    return ax


def null_plot(result: dict, ax=None, xlabel: str = "Rozdíl (podmínka A − B)"):
    """Histogram of a permutation null + observed value + null mean (= streak bias)."""
    ax = ax or plt.gca()
    ax.hist(result["null"], bins=40, color=BLUE, alpha=0.55, edgecolor="white", linewidth=1)
    ax.axvline(result["null_mean"], color=NEUTRAL, lw=1.5, ls="--",
               label=f"průměr bez efektu {result['null_mean']:+.3f}")
    ax.axvline(result["observed"], color=ORANGE, lw=2,
               label=f"pozorováno {result['observed']:+.3f} (p={result['p_two_sided']:.3f})")
    ax.set_ylim(top=ax.get_ylim()[1] * 1.3)  # headroom for the legend
    ax.legend(loc="upper left", fontsize=8)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Počet permutací")
    ax.grid(False)
    return ax
