"""Hypothesis-testing helpers (H1–H3 + selection-bias check).

Three levels of rigour, from naive to the one we trust most:

1. Pooled group comparisons (chi-square for winrate, Mann-Whitney for metrics).
   Easy to read but treat all games as independent although each player contributes
   ~80 of them -> p-values are too optimistic.
2. Per-player paired comparison: one number per player (e.g. winrate after >=2 losses
   minus winrate after a win), Wilcoxon signed-rank across players. Players are the
   independent units.
3. Within-player permutation test: keep each player's timestamps/sessions fixed and
   shuffle *which* game had which outcome. Recompute the streaks and the statistic.
   The null distribution then contains exactly the bias that conditioning on a streak
   in a finite sequence creates (Miller & Sanjurjo 2018, "hot hand" bias): even for
   i.i.d. games, E[WR | after loss streak] - E[WR | after win] != 0 in short histories.

Plus regressions with cluster-robust SE (clustered by player) for multi-variable control.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

from . import config


# ----------------------------------------------------------------- descriptive
def rate_table(df: pd.DataFrame, by: str, y: str = "win", alpha: float = 0.05) -> pd.DataFrame:
    """n, mean of binary y and Wilson CI per group (pooled over games)."""
    g = df.dropna(subset=[y]).groupby(by, observed=True)[y].agg(n="size", k="sum")
    g["rate"] = g["k"] / g["n"]
    lo, hi = proportion_confint(g["k"], g["n"], alpha=alpha, method="wilson")
    g["ci_low"], g["ci_high"] = lo, hi
    return g


def mean_table(df: pd.DataFrame, by: str, y: str) -> pd.DataFrame:
    """n, mean, 95% CI (t) of a continuous y per group (pooled over games)."""
    g = df.dropna(subset=[y]).groupby(by, observed=True)[y].agg(n="size", mean="mean", sd="std")
    se = g["sd"] / np.sqrt(g["n"])
    t = stats.t.ppf(0.975, (g["n"] - 1).clip(lower=1))
    g["ci_low"], g["ci_high"] = g["mean"] - t * se, g["mean"] + t * se
    return g


def bucket_streak(s: pd.Series, cap: int = 4) -> pd.Series:
    """0, 1, 2, ..., cap+ as an ordered categorical (streak lengths get sparse quickly)."""
    labels = [str(i) for i in range(cap)] + [f"{cap}+"]
    return pd.Categorical(np.minimum(s, cap).map(lambda v: labels[int(v)]),
                          categories=labels, ordered=True)


# ----------------------------------------------------------- level 1: pooled
@dataclass
class TestResult:
    name: str
    n_a: int
    n_b: int
    stat_a: float
    stat_b: float
    diff: float
    statistic: float
    p: float
    effect: float
    effect_name: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def chi2_rate(df: pd.DataFrame, mask_a: pd.Series, mask_b: pd.Series,
              y: str = "win", name: str = "") -> TestResult:
    a, b = df.loc[mask_a, y].dropna(), df.loc[mask_b, y].dropna()
    table = np.array([[a.sum(), len(a) - a.sum()], [b.sum(), len(b) - b.sum()]])
    if (table.sum(axis=0) == 0).any() or (table.sum(axis=1) == 0).any():
        chi2 = p = cramers_v = np.nan  # outcome constant or empty group -> test undefined
    else:
        chi2, p, _, _ = stats.chi2_contingency(table, correction=False)
        cramers_v = np.sqrt(chi2 / table.sum())
    return TestResult(name or f"{y}: A vs B", len(a), len(b), a.mean(), b.mean(),
                      a.mean() - b.mean(), chi2, p, cramers_v, "Cramer's V")


def mannwhitney(df: pd.DataFrame, mask_a: pd.Series, mask_b: pd.Series,
                y: str, name: str = "") -> TestResult:
    a, b = df.loc[mask_a, y].dropna(), df.loc[mask_b, y].dropna()
    u, p = stats.mannwhitneyu(a, b, alternative="two-sided")
    rank_biserial = 2 * u / (len(a) * len(b)) - 1  # P(A>B) - P(A<B)
    return TestResult(name or f"{y}: A vs B", len(a), len(b), a.mean(), b.mean(),
                      a.mean() - b.mean(), u, p, rank_biserial, "rank-biserial r")


def holm(results: list[TestResult], alpha: float = 0.05) -> pd.DataFrame:
    """Results table with Holm-adjusted p-values (family = the list passed in)."""
    out = pd.DataFrame([r.as_dict() for r in results])
    ok = out["p"].notna()
    out["p_holm"], out["reject_holm"] = np.nan, False
    if ok.any():
        reject, p_adj, _, _ = multipletests(out.loc[ok, "p"], alpha=alpha, method="holm")
        out.loc[ok, "p_holm"], out.loc[ok, "reject_holm"] = p_adj, reject
    return out


# ------------------------------------------------------- level 2: per player
def per_player_paired(df: pd.DataFrame, mask_a: pd.Series, mask_b: pd.Series, y: str,
                      min_games: int = 5, name: str = "") -> dict:
    """Mean of y under condition A and B per player, Wilcoxon signed-rank on differences.

    Players with fewer than `min_games` games in either condition are dropped.
    """
    a = df[mask_a].groupby("player_id")[y].agg(["mean", "size"])
    b = df[mask_b].groupby("player_id")[y].agg(["mean", "size"])
    both = a.join(b, lsuffix="_a", rsuffix="_b", how="inner")
    both = both[(both["size_a"] >= min_games) & (both["size_b"] >= min_games)]
    d = both["mean_a"] - both["mean_b"]
    w = stats.wilcoxon(d) if len(d) >= 10 else None
    return {
        "name": name or y, "n_players": len(d),
        "mean_diff": d.mean(), "median_diff": d.median(),
        "share_players_negative": (d < 0).mean(),
        "wilcoxon_W": w.statistic if w else np.nan, "p": w.pvalue if w else np.nan,
        "diffs": d,
    }


# ------------------------------------------------ level 3: permutation test
def _streak_before(win: np.ndarray, reset: np.ndarray, value: int) -> np.ndarray:
    """Vectorised count of consecutive `value` results right before each game.

    `reset[i]` is True where the count restarts (first game of a player / session).
    """
    n = len(win)
    idx = np.arange(n)
    # a "breaker" is a game whose result is not `value`; a reset acts as a breaker
    # positioned just before game i.
    breaker = np.where(win != value, idx, -1)
    last_breaker = np.maximum.accumulate(breaker)               # last breaker at or before i
    last_reset = np.maximum.accumulate(np.where(reset, idx, -1))  # last reset at or before i
    prev_breaker = np.r_[-1, last_breaker[:-1]]                 # last breaker strictly before i
    start = np.maximum(prev_breaker + 1, last_reset)            # first game of the current run
    return idx - start


def perm_test_streak(df: pd.DataFrame, y: str = "win", k: int = 2,
                     scope: str = "player", baseline: str = "after_win",
                     n_perm: int = 2000, seed: int = config.RANDOM_STATE) -> dict:
    """Within-player permutation test of the loss-streak effect.

    statistic = mean(y | loss streak >= k) - mean(y | baseline)
      baseline "after_win": previous game (in scope) was a win  (win_streak >= 1)
      baseline "no_streak": loss streak == 0 (includes first game of player/session)
    scope "player": streak over the whole history, "session": resets at a new session.

    Null: within each player, (win, y) pairs are exchangeable across that player's
    time slots; timestamps and session boundaries stay fixed.
    """
    d = df.sort_values(["player_id", "game_start_dt"]).dropna(subset=[y])
    win = d["win"].to_numpy().astype(int)
    yv = d[y].to_numpy().astype(float)
    first_of_player = (d["player_id"] != d["player_id"].shift()).to_numpy()
    reset = first_of_player | d["new_session"].to_numpy() if scope == "session" else first_of_player
    groups = [np.flatnonzero(d["player_id"].to_numpy() == p) for p in d["player_id"].unique()]

    def statistic(w: np.ndarray, yy: np.ndarray) -> float:
        ls = _streak_before(w, reset, 0)
        a = ls >= k
        b = _streak_before(w, reset, 1) >= 1 if baseline == "after_win" else ls == 0
        return yy[a].mean() - yy[b].mean()

    observed = statistic(win, yv)
    rng = np.random.default_rng(seed)
    null = np.empty(n_perm)
    perm = np.arange(len(win))
    for i in range(n_perm):
        for g in groups:
            perm[g] = rng.permutation(g)
        null[i] = statistic(win[perm], yv[perm])

    return {
        "y": y, "k": k, "scope": scope, "baseline": baseline,
        "observed": observed,
        "null_mean": null.mean(),            # != 0 -> finite-sequence streak bias
        "bias_corrected": observed - null.mean(),
        "p_two_sided": (np.abs(null - null.mean()) >= abs(observed - null.mean())).mean(),
        "null": null,
    }


def bootstrap_ci_streak(df: pd.DataFrame, y: str = "win", k: int = 2,
                        scope: str = "player", baseline: str = "after_win",
                        bias: float = 0.0, n_boot: int = 5000, level: float = 0.95,
                        seed: int = config.RANDOM_STATE) -> dict:
    """Cluster (player) bootstrap confidence interval for the loss-streak effect.

    Same statistic as `perm_test_streak`. Players are resampled with replacement and each
    player's game sequence is kept intact, so dependence between games of one player is
    respected. `bias` (the permutation null mean, i.e. the Miller-Sanjurjo streak bias) is
    subtracted from the point estimate and from both bounds -> bias-corrected CI.

    The permutation test answers "is there any effect?"; this interval answers "which effect
    sizes are compatible with the data?" -- e.g. a lower bound above -0.05 rules out a drop
    in winrate of 5 p.p. or more (equivalence-style argument).
    """
    d = df.sort_values(["player_id", "game_start_dt"]).dropna(subset=[y])
    win = d["win"].to_numpy().astype(int)
    yv = d[y].to_numpy().astype(float)
    first_of_player = (d["player_id"] != d["player_id"].shift()).to_numpy()
    reset = first_of_player | d["new_session"].to_numpy() if scope == "session" else first_of_player
    a = _streak_before(win, reset, 0) >= k
    b = _streak_before(win, reset, 1) >= 1 if baseline == "after_win" else _streak_before(win, reset, 0) == 0

    # per-player sufficient statistics -> bootstrap is a weighted sum over players
    pid = pd.factorize(d["player_id"])[0]
    n_players = pid.max() + 1
    sa = np.bincount(pid, weights=yv * a, minlength=n_players)
    na = np.bincount(pid, weights=a.astype(float), minlength=n_players)
    sb = np.bincount(pid, weights=yv * b, minlength=n_players)
    nb = np.bincount(pid, weights=b.astype(float), minlength=n_players)

    observed = sa.sum() / na.sum() - sb.sum() / nb.sum()
    rng = np.random.default_rng(seed)
    w = rng.multinomial(n_players, np.full(n_players, 1 / n_players), size=n_boot)
    boot = (w @ sa) / (w @ na) - (w @ sb) / (w @ nb)
    lo, hi = np.quantile(boot, [(1 - level) / 2, 1 - (1 - level) / 2])
    return {
        "y": y, "k": k, "scope": scope, "n_streak_games": int(a.sum()),
        "observed": observed, "bias": bias,
        "estimate": observed - bias,
        "ci_low": lo - bias, "ci_high": hi - bias,
        "boot_se": boot.std(ddof=1),
    }


# ---------------------------------------------------------------- regressions
def _formula_columns(df: pd.DataFrame, formula: str) -> list[str]:
    tokens = set(re.findall(r"[A-Za-z_]\w*", formula))
    return [c for c in df.columns if c in tokens]


def logit_cluster(df: pd.DataFrame, formula: str, cluster: str = "player_id"):
    """Logistic regression with cluster-robust SE (games nested in players)."""
    cols = [cluster] + _formula_columns(df, formula)
    d = df[cols].dropna()
    return smf.logit(formula, d).fit(disp=False, cov_type="cluster",
                                     cov_kwds={"groups": pd.factorize(d[cluster])[0]})


def ols_cluster(df: pd.DataFrame, formula: str, cluster: str = "player_id"):
    cols = [cluster] + _formula_columns(df, formula)
    d = df[cols].dropna()
    return smf.ols(formula, d).fit(cov_type="cluster",
                                   cov_kwds={"groups": pd.factorize(d[cluster])[0]})


def odds_ratios(res) -> pd.DataFrame:
    ci = res.conf_int()
    return pd.DataFrame({"OR": np.exp(res.params), "ci_low": np.exp(ci[0]),
                         "ci_high": np.exp(ci[1]), "p": res.pvalues}).round(4)
