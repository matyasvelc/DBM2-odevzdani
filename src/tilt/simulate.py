"""Synthetic games with a KNOWN tilt effect — used to validate the methodology.

- tilt_effect = 0   -> games are independent; any "effect" found is a method artefact
                       (e.g. the finite-sequence streak bias), tests must not reject.
- tilt_effect = 0.05 -> win probability drops by 5 p.p. after >= 2 losses in a row in
                       the same session; tests should detect it (statistical power).

Time structure mimics real data: players play in sessions of 1-6 games separated by
hours/days, ~5 min between games inside a session.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config
from .features import PERF_METRICS


def simulate_games(n_players: int = 120, n_games: int = 80, tilt_effect: float = 0.0,
                   perf_effect: float = 0.0, k: int = 2, seed: int = config.RANDOM_STATE
                   ) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    t0 = pd.Timestamp("2026-07-01", tz="UTC")
    for p in range(n_players):
        t = t0 + pd.Timedelta(hours=float(rng.uniform(0, 48)))
        base = 0.5 + rng.normal(0, 0.03)          # player's long-run winrate
        skill = rng.normal(0, 1, len(PERF_METRICS))
        streak, in_session = 0, 0
        for _ in range(n_games):
            if in_session == 0 or rng.random() < 0.3:      # start a new session
                t += pd.Timedelta(hours=float(rng.exponential(30)) + 1)
                in_session, streak = 0, 0
            tilted = streak >= k
            pw = base - (tilt_effect if tilted else 0)
            win = int(rng.random() < pw)
            dur = float(rng.normal(30, 5))
            row = {"player_id": f"p{p:03d}", "game_start_dt": t,
                   "game_end_dt": t + pd.Timedelta(minutes=dur), "win": win,
                   "champion": f"c{rng.integers(0, 6)}", "position": "MIDDLE"}
            for j, m in enumerate(PERF_METRICS):
                sign = PERF_METRICS[m]
                row[m] = skill[j] + 0.5 * (win - 0.5) * sign - perf_effect * tilted * sign \
                    + rng.normal(0, 1)
            rows.append(row)
            streak = streak + 1 if win == 0 else 0
            in_session += 1
            t = row["game_end_dt"] + pd.Timedelta(minutes=float(rng.exponential(6)))
    return pd.DataFrame(rows)


def resimulate_wins(real: pd.DataFrame, tilt_effect: float = 0.0, k: int = 2,
                    seed: int = config.RANDOM_STATE) -> pd.DataFrame:
    """Fast variant for power simulations: real feature table (sorted by player/time)
    with `win` re-generated and the win-derived lags (prev_win, loss streaks) recomputed.
    Skips the full feature rebuild, which is ~50x slower."""
    from .stats_tests import _streak_before

    r = real.sort_values(["player_id", "game_start_dt"]).reset_index(drop=True)
    sim = simulate_on_real_structure(r, tilt_effect=tilt_effect, k=k, seed=seed)
    win = sim["win"].to_numpy()
    first = (r["player_id"] != r["player_id"].shift()).to_numpy()
    r["win"] = win
    r["prev_win"] = pd.Series(win).shift(1).where(~first)
    r["loss_streak"] = _streak_before(win, first, 0)
    r["session_loss_streak"] = _streak_before(win, first | r["new_session"].to_numpy(), 0)
    return r


def simulate_on_real_structure(real: pd.DataFrame, tilt_effect: float = 0.0,
                               perf_effect: float = 0.0, k: int = 2,
                               seed: int = config.RANDOM_STATE) -> pd.DataFrame:
    """Keep the REAL players, timestamps, sessions, positions and champions; only
    re-generate outcomes (win + metrics) with a known tilt rule.

    Statistical power estimated this way matches our dataset exactly (same number of
    games per player, same session lengths -> same number of 'after >= k losses' cases).
    """
    rng = np.random.default_rng(seed)
    cols = ["player_id", "game_start_dt", "game_end_dt", "champion", "position", "new_session"]
    d = real.sort_values(["player_id", "game_start_dt"])[cols].reset_index(drop=True)
    new_sess = d["new_session"].to_numpy()
    first = (d["player_id"] != d["player_id"].shift()).to_numpy()

    base = d.groupby("player_id")["player_id"].transform(lambda s: 0.5 + rng.normal(0, 0.03))
    win = np.zeros(len(d), dtype=int)
    tilted = np.zeros(len(d), dtype=bool)
    streak = 0
    for i in range(len(d)):
        if first[i] or new_sess[i]:
            streak = 0
        tilted[i] = streak >= k
        win[i] = int(rng.random() < base.iat[i] - tilt_effect * tilted[i])
        streak = streak + 1 if win[i] == 0 else 0

    out = d.drop(columns="new_session").assign(win=win)
    skill = {p: rng.normal(0, 1, len(PERF_METRICS)) for p in d["player_id"].unique()}
    sk = np.vstack([skill[p] for p in d["player_id"]])
    for j, (m, sign) in enumerate(PERF_METRICS.items()):
        out[m] = sk[:, j] + 0.5 * (win - 0.5) * sign - perf_effect * tilted * sign \
            + rng.normal(0, 1, len(d))
    return out
