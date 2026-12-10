"""Player-level "tilt profiles" for the optional clustering extension.

Per player we compute how their winrate / performance after a loss differs from
after a win, and how they behave after a loss (keep playing? switch champion?).

Before clustering we check *reliability*: compute each profile on two disjoint halves
of the player's games (odd vs. even sessions) and correlate. With ~80 games per
player the estimates may be mostly noise — if split-half correlation ~ 0, clusters of
"tilters" vs "tilt-proof" players would only be clusters of noise.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from . import config

PROFILE_COLS = ["d_win", "d_perf", "continue_after_loss", "continue_after_win",
                "switch_after_loss", "mean_session_len"]


def _profile(g: pd.DataFrame) -> pd.Series:
    after_loss, after_win = g["prev_win"] == 0, g["prev_win"] == 1
    lost, won = g["win"] == 0, g["win"] == 1
    return pd.Series({
        "n_games": len(g),
        "winrate": g["win"].mean(),
        "d_win": g.loc[after_loss, "win"].mean() - g.loc[after_win, "win"].mean(),
        "d_perf": g.loc[after_loss, "perf_index"].mean() - g.loc[after_win, "perf_index"].mean(),
        "continue_after_loss": g.loc[lost, "continues_session"].mean(),
        "continue_after_win": g.loc[won, "continues_session"].mean(),
        "switch_after_loss": g.loc[after_loss, "switched_champion"].mean(),
        "mean_session_len": g.groupby("session_id").size().mean(),
    })


def player_profiles(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby("player_id")[df.columns].apply(_profile)


def split_half_reliability(df: pd.DataFrame) -> pd.DataFrame:
    """Split-half reliability of each profile metric (odd vs. even sessions).

    r_split_half: Spearman correlation between the two halves.
    reliability_sb: Spearman-Brown estimate for the full data, 2r / (1 + r). The formula
    only makes sense for r > 0; for r <= 0 the metric is simply unreliable -> NaN.
    """
    odd = player_profiles(df[df["session_id"] % 2 == 1])
    even = player_profiles(df[df["session_id"] % 2 == 0])
    r = odd[PROFILE_COLS].corrwith(even[PROFILE_COLS], method="spearman")
    sb = (2 * r / (1 + r)).where(r > 0)
    return pd.DataFrame({"r_split_half": r, "reliability_sb": sb})


def cluster_profiles(profiles: pd.DataFrame, cols: list[str], k_range=range(2, 7)):
    """KMeans for several k; returns silhouette per k and labels for the best k."""
    X = StandardScaler().fit_transform(profiles[cols].fillna(profiles[cols].median()))
    scores, labels = {}, {}
    for k in k_range:
        km = KMeans(n_clusters=k, n_init=20, random_state=config.RANDOM_STATE).fit(X)
        scores[k], labels[k] = silhouette_score(X, km.labels_), km.labels_
    best = max(scores, key=scores.get)
    return pd.Series(scores, name="silhouette"), best, labels[best]
