"""Step 4 — feature engineering (lag/lead attributes per player, ordered by time).

Pre-game features (known before the game starts -> usable for prediction):
- prev_win, loss_streak, win_streak                    (over the player's whole history)
- gap_min, new_session, session_id, game_in_session     (session = pause < SESSION_GAP_MIN)
- session_loss_streak, session_wins, session_losses    (streak / record inside current session)
- switched_champion, switched_position, is_main_position, champ_games_before
- games_last_24h, hour, weekday, is_first_game         (local time Europe/Prague)

Post-game targets / outcome measures:
- win
- z-scores of per-minute metrics within (player, position) -> removes role & skill level
- perf_index: mean of z-scores (deaths sign flipped) = "how well did I play vs. my usual"
- perf_pc1: 1st principal component of the same z-scores (sensitivity check of the weights)
- prev_perf_index: perf_index of the previous game (regression-to-the-mean control)

Lead attributes (for selection-bias analysis, NOT for prediction):
- continues_session: player starts another game within SESSION_GAP_MIN after this one

Caveat: history is only the last N downloaded games, so streaks at the start of each
player's history are left-censored (first game has streak 0 by construction).

Output: data/processed/features.parquet
Run:    python -m tilt.features
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from . import config
from .anonymize import OUT_FILE as ANON_FILE

log = logging.getLogger(__name__)

OUT_FILE = config.DATA_PROCESSED / "features.parquet"
LOCAL_TZ = "Europe/Prague"
MIN_GROUP_FOR_Z = 5  # min games of a player on a position to compute within-group z-score

# metric -> sign in perf_index (+1 higher is better, -1 lower is better)
PERF_METRICS = {
    "deaths_pm": -1,
    "kda": +1,
    "cs_pm": +1,
    "gold_pm": +1,
    "damage_pm": +1,
    "vision_score_pm": +1,
    "kill_participation": +1,
}


def _streak_before(results: pd.Series, value: int) -> pd.Series:
    """Number of consecutive `value` results immediately before each game."""
    out, run = [], 0
    for r in results:
        out.append(run)
        run = run + 1 if r == value else 0
    return pd.Series(out, index=results.index)


def _per_player(g: pd.DataFrame, session_gap_min: float) -> pd.DataFrame:
    g = g.sort_values("game_start_dt").copy()
    win = g["win"]

    g["is_first_game"] = np.arange(len(g)) == 0
    g["prev_win"] = win.shift(1)
    g["loss_streak"] = _streak_before(win, 0)
    g["win_streak"] = _streak_before(win, 1)

    # sessions
    gap = (g["game_start_dt"] - g["game_end_dt"].shift(1)).dt.total_seconds() / 60
    g["gap_min"] = gap
    g["new_session"] = gap.isna() | (gap > session_gap_min)
    g["session_id"] = g["new_session"].cumsum()
    sess = g.groupby("session_id", sort=False)
    g["game_in_session"] = sess.cumcount() + 1
    g["session_wins"] = sess["win"].transform(lambda s: s.shift(1).fillna(0).cumsum())
    g["session_losses"] = g["game_in_session"] - 1 - g["session_wins"]
    g["session_loss_streak"] = sess["win"].transform(lambda s: _streak_before(s, 0))

    # lead: does the player keep playing after this game?
    next_gap = gap.shift(-1)
    g["continues_session"] = (next_gap <= session_gap_min).astype(int)
    g.loc[next_gap.isna(), "continues_session"] = np.nan  # last game: unknown

    # champion / role behaviour
    g["switched_champion"] = (g["champion"] != g["champion"].shift(1)).astype(int)
    g["switched_position"] = (g["position"] != g["position"].shift(1)).astype(int)
    g.loc[g["is_first_game"], ["switched_champion", "switched_position"]] = np.nan
    main_pos = g["position"].mode().iat[0] if g["position"].notna().any() else None
    g["is_main_position"] = (g["position"] == main_pos).astype(int)
    g["champ_games_before"] = g.groupby("champion").cumcount()

    # activity in the last 24 h (games started before this one)
    t = (g["game_start_dt"] - pd.Timestamp(0, tz="UTC")).dt.total_seconds()
    g["games_last_24h"] = np.searchsorted(t.values, t.values, side="left") - \
        np.searchsorted(t.values, t.values - 24 * 3600, side="left")
    return g


def _within_z(df: pd.DataFrame) -> pd.DataFrame:
    grp = df.groupby(["player_id", "position"])
    n = grp["win"].transform("size")
    for m in PERF_METRICS:
        mean, std = grp[m].transform("mean"), grp[m].transform("std")
        z = (df[m] - mean) / std.replace(0, np.nan)
        df[f"z_{m}"] = z.where(n >= MIN_GROUP_FOR_Z)
    signed = pd.concat([df[f"z_{m}"] * s for m, s in PERF_METRICS.items()], axis=1)
    df["perf_index"] = signed.mean(axis=1, skipna=False)
    df["below_usual"] = (df["perf_index"] < 0).astype(float).where(df["perf_index"].notna())

    # Alternative index for sensitivity analysis: 1st principal component of the signed
    # z-scores (data-driven weights instead of equal ones), oriented like perf_index.
    ok = signed.notna().all(axis=1)
    X = signed[ok].to_numpy()
    _, _, vt = np.linalg.svd(X - X.mean(0), full_matrices=False)
    w = vt[0] * np.sign(vt[0].sum())
    df["perf_pc1"] = np.nan
    df.loc[ok, "perf_pc1"] = (X - X.mean(0)) @ w / np.sqrt(len(w))
    df.attrs["perf_pc1_weights"] = dict(zip(PERF_METRICS, w.round(3)))

    # lag of performance: controls regression to the mean after a bad game
    df = df.sort_values(["player_id", "game_start_dt"])
    df["prev_perf_index"] = df.groupby("player_id")["perf_index"].shift(1)
    return df


def build_features(df: pd.DataFrame, session_gap_min: float = config.SESSION_GAP_MIN
                   ) -> pd.DataFrame:
    """All features; `session_gap_min` is a parameter so the session threshold can be
    varied in sensitivity analysis without touching config."""
    df = df.groupby("player_id", group_keys=False)[df.columns].apply(
        _per_player, session_gap_min=session_gap_min)
    local = df["game_start_dt"].dt.tz_convert(LOCAL_TZ)
    df["hour"] = local.dt.hour
    df["weekday"] = local.dt.weekday
    df = _within_z(df)
    return df.reset_index(drop=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    df = build_features(pd.read_parquet(ANON_FILE))
    df.to_parquet(OUT_FILE, index=False)
    log.info("Saved %s (%d rows x %d cols)", OUT_FILE, *df.shape)
    log.info("perf_index available for %.1f %% of rows", 100 * df["perf_index"].notna().mean())
    log.info("perf_pc1 weights: %s", df.attrs.get("perf_pc1_weights"))


if __name__ == "__main__":
    main()
