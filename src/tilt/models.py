"""Predictive models on pre-game features only.

Question: does the recent history (streaks, pauses, session length, champion switch)
carry *any* predictive signal for the next game's outcome / performance?
We expect accuracy ~50-55 %; the interesting part is the comparison to a baseline
and which features matter, not the absolute score.

- GroupKFold by player: a player is never in train and test at the same time
  (otherwise the model memorises player skill -> leakage, optimistic score).
- Metrics: ROC AUC, log-loss, Brier, accuracy vs. a prior-only baseline.
- Feature importance: LR standardised coefficients + permutation importance (AUC drop)
  on held-out folds.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from . import config

# Known before the game starts. NOTE: everything here must be computable from the
# player's previous games only — no in-game statistics of the current game.
PRE_GAME_FEATURES = [
    "prev_win", "loss_streak", "win_streak",
    "session_loss_streak", "session_wins", "session_losses", "game_in_session",
    "log_gap_min", "new_session", "games_last_24h",
    "switched_champion", "switched_position", "is_main_position", "log_champ_games_before",
    "hour_sin", "hour_cos", "is_weekend",
]


def add_model_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["log_gap_min"] = np.log1p(df["gap_min"])
    df["log_champ_games_before"] = np.log1p(df["champ_games_before"])
    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24)
    df["is_weekend"] = (df["weekday"] >= 5).astype(int)
    df["new_session"] = df["new_session"].astype(int)
    return df


def make_xy(df: pd.DataFrame, target: str = "win", features: list[str] | None = None):
    features = features or PRE_GAME_FEATURES
    d = add_model_features(df)
    d = d[~d["is_first_game"]].dropna(subset=[target])  # first game has no history
    return d[features].astype(float), d[target].astype(int), d["player_id"]


def default_models() -> dict:
    rs = config.RANDOM_STATE
    return {
        "baseline (prior)": DummyClassifier(strategy="prior"),
        "logistic regression": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                             LogisticRegression(C=1.0, max_iter=1000)),
        "random forest": make_pipeline(SimpleImputer(strategy="median"),
                                       RandomForestClassifier(n_estimators=400, min_samples_leaf=50,
                                                              n_jobs=-1, random_state=rs)),
        "xgboost": XGBClassifier(n_estimators=300, max_depth=3, learning_rate=0.03,
                                 subsample=0.8, colsample_bytree=0.8, min_child_weight=20,
                                 eval_metric="logloss", random_state=rs, n_jobs=-1),
    }


def cv_evaluate(models: dict, X: pd.DataFrame, y: pd.Series, groups: pd.Series,
                n_splits: int = 5) -> tuple[pd.DataFrame, dict]:
    """Grouped CV. Returns per-fold metrics and out-of-fold probabilities per model."""
    cv = GroupKFold(n_splits=n_splits)
    rows, oof = [], {name: np.zeros(len(y)) for name in models}
    for fold, (tr, te) in enumerate(cv.split(X, y, groups)):
        for name, model in models.items():
            m = clone(model).fit(X.iloc[tr], y.iloc[tr])
            p = m.predict_proba(X.iloc[te])[:, 1]
            oof[name][te] = p
            rows.append({
                "model": name, "fold": fold,
                "auc": roc_auc_score(y.iloc[te], p) if name != "baseline (prior)" else 0.5,
                "log_loss": log_loss(y.iloc[te], p, labels=[0, 1]),
                "brier": brier_score_loss(y.iloc[te], p),
                "accuracy": accuracy_score(y.iloc[te], p >= 0.5),
            })
    return pd.DataFrame(rows), oof


def summarize_cv(folds: pd.DataFrame) -> pd.DataFrame:
    agg = folds.groupby("model")[["auc", "log_loss", "brier", "accuracy"]].agg(["mean", "std"])
    return agg.round(4)


def lr_coefficients(X: pd.DataFrame, y: pd.Series) -> pd.Series:
    """Standardised LR coefficients fitted on all data (for interpretation only)."""
    m = default_models()["logistic regression"].fit(X, y)
    return pd.Series(m[-1].coef_[0], index=X.columns).sort_values(key=np.abs, ascending=False)


def grouped_permutation_importance(model, X: pd.DataFrame, y: pd.Series, groups: pd.Series,
                                   n_splits: int = 5, n_repeats: int = 10) -> pd.DataFrame:
    """Permutation importance (drop in ROC AUC) computed on held-out folds, averaged."""
    cv = GroupKFold(n_splits=n_splits)
    imps = []
    for tr, te in cv.split(X, y, groups):
        m = clone(model).fit(X.iloc[tr], y.iloc[tr])
        r = permutation_importance(m, X.iloc[te], y.iloc[te], scoring="roc_auc",
                                   n_repeats=n_repeats, random_state=config.RANDOM_STATE)
        imps.append(r.importances_mean)
    imps = np.array(imps)
    return (pd.DataFrame({"mean": imps.mean(0), "sd": imps.std(0)}, index=X.columns)
            .sort_values("mean", ascending=False))
