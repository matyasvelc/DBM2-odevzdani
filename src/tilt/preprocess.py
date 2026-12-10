"""Step 2 — flatten raw match JSONs into a player x game table and clean it.

One row = one sampled player in one of their matches (the other 9 participants
are used only for context: team kills, lane opponent).

Cleaning (counts are logged and saved to data/interim/cleaning_report.json):
- match file missing (404 / not downloaded yet)
- queueId != 420
- remakes: gameDuration < MIN_GAME_DURATION_S or endOfGameResult != GameComplete

Output: data/interim/games.parquet
Run:    python -m tilt.preprocess
"""
from __future__ import annotations

import gzip
import json
import logging

import numpy as np
import pandas as pd
from tqdm import tqdm

from . import config
from .collect import MATCH_IDS_DIR, MATCHES_DIR, PLAYERS_FILE

log = logging.getLogger(__name__)

OUT_FILE = config.DATA_INTERIM / "games.parquet"
REPORT_FILE = config.DATA_INTERIM / "cleaning_report.json"

# participant field -> output column (raw counts; per-minute versions are derived below)
RAW_FIELDS = {
    "championName": "champion",
    "teamPosition": "position",
    "teamId": "team_id",
    "win": "win",
    "kills": "kills",
    "deaths": "deaths",
    "assists": "assists",
    "goldEarned": "gold",
    "totalDamageDealtToChampions": "damage",
    "totalDamageTaken": "damage_taken",
    "visionScore": "vision_score",
    "wardsPlaced": "wards_placed",
    "totalTimeSpentDead": "time_dead_s",
    "champLevel": "champ_level",
    # behaviour / possible tilt proxies
    "allInPings": "pings_all_in",
    "enemyMissingPings": "pings_enemy_missing",
    "basicPings": "pings_basic",
    "gameEndedInSurrender": "ended_in_surrender",
    "gameEndedInEarlySurrender": "ended_in_early_surrender",
    "teamEarlySurrendered": "team_early_surrendered",
    # only present in newer patches -> NaN otherwise
    "wasAfk": "was_afk",
    "positionAssignedByMatchmaking": "position_assigned",
    "selectedRolePreferences": "role_preferences",
}
CHALLENGE_FIELDS = {
    "killParticipation": "kill_participation",
    "teamDamagePercentage": "team_damage_pct",
    "laningPhaseGoldExpAdvantage": "laning_gold_xp_adv",
    "maxCsAdvantageOnLaneOpponent": "max_cs_adv_lane",
    "soloKills": "solo_kills",
}
PING_FIELDS = [
    "allInPings", "assistMePings", "basicPings", "commandPings", "dangerPings",
    "enemyMissingPings", "enemyVisionPings", "getBackPings", "holdPings",
    "needVisionPings", "onMyWayPings", "pushPings", "retreatPings", "visionClearedPings",
]


def _load_match(match_id: str) -> dict | None:
    path = MATCHES_DIR / f"{match_id}.json.gz"
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _player_row(match: dict, puuid: str) -> dict | None:
    info = match["info"]
    parts = info["participants"]
    me = next((p for p in parts if p["puuid"] == puuid), None)
    if me is None:
        return None

    row = {
        "puuid": puuid,
        "match_id": match["metadata"]["matchId"],
        "queue_id": info.get("queueId"),
        "end_result": info.get("endOfGameResult"),
        "game_creation": info["gameCreation"],
        "game_start": info.get("gameStartTimestamp", info["gameCreation"]),
        "game_end": info.get("gameEndTimestamp"),
        "duration_s": info["gameDuration"],
        "patch": ".".join(info.get("gameVersion", "").split(".")[:2]),
    }
    for src, dst in RAW_FIELDS.items():
        row[dst] = me.get(src, np.nan)
    ch = me.get("challenges", {})
    for src, dst in CHALLENGE_FIELDS.items():
        row[dst] = ch.get(src, np.nan)

    row["cs"] = me.get("totalMinionsKilled", 0) + me.get("neutralMinionsKilled", 0)
    row["pings_total"] = sum(me.get(k, 0) for k in PING_FIELDS)

    team = [p for p in parts if p["teamId"] == me["teamId"]]
    row["team_kills"] = sum(p["kills"] for p in team)
    row["team_deaths"] = sum(p["deaths"] for p in team)
    row["team_has_afk"] = any(p.get("wasAfk", False) for p in team if p is not me)

    opp = next((p for p in parts if p["teamId"] != me["teamId"]
                and p.get("teamPosition") and p["teamPosition"] == me.get("teamPosition")), None)
    row["opp_champion"] = opp["championName"] if opp else None
    row["gold_diff_vs_opp"] = me["goldEarned"] - opp["goldEarned"] if opp else np.nan
    return row


def build_table() -> tuple[pd.DataFrame, dict]:
    players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))
    rows, n_ids, n_missing = [], 0, 0

    for p in tqdm(players, desc="players", unit="player"):
        ids_file = MATCH_IDS_DIR / f"{p['puuid']}.json"
        if not ids_file.exists():
            continue
        for match_id in json.loads(ids_file.read_text(encoding="utf-8")):
            n_ids += 1
            match = _load_match(match_id)
            row = _player_row(match, p["puuid"]) if match else None
            if row is None:
                n_missing += 1
                continue
            row["player_tier"], row["player_rank"] = p["tier"], p["rank"]
            rows.append(row)

    df = pd.DataFrame(rows)
    report = {"players_with_ids": int(df["puuid"].nunique()) if len(df) else 0,
              "match_ids": n_ids, "missing_match_file": n_missing, "rows_loaded": len(df)}
    return df, report


def clean(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    def drop(mask: pd.Series, reason: str) -> None:
        nonlocal df
        report[f"dropped_{reason}"] = int(mask.sum())
        df = df[~mask]

    drop(df["queue_id"] != config.QUEUE_ID, "not_ranked_solo")
    drop(df["duration_s"] < config.MIN_GAME_DURATION_S, "remake_short")
    drop(df["end_result"].notna() & (df["end_result"] != "GameComplete"), "not_complete")
    drop(df.duplicated(["puuid", "match_id"]), "duplicate")

    df = df.copy()
    minutes = df["duration_s"] / 60
    for col in ["kills", "deaths", "assists", "cs", "gold", "damage", "damage_taken",
                "vision_score", "wards_placed", "pings_total"]:
        df[f"{col}_pm"] = df[col] / minutes
    df["kda"] = (df["kills"] + df["assists"]) / df["deaths"].clip(lower=1)
    df["death_share"] = df["deaths"] / df["team_deaths"].clip(lower=1)
    df["time_dead_share"] = df["time_dead_s"] / df["duration_s"]

    df["game_start_dt"] = pd.to_datetime(df["game_start"], unit="ms", utc=True)
    # gameEndTimestamp exists only in newer API versions; fall back to start + duration
    end = df["game_end"].fillna(df["game_start"] + df["duration_s"] * 1000)
    df["game_end_dt"] = pd.to_datetime(end, unit="ms", utc=True)
    df["win"] = df["win"].astype(int)
    df["was_afk"] = df["was_afk"].astype("boolean")  # True/False/<NA> (older patches)

    df = df.drop(columns=["queue_id", "end_result", "game_end"])
    df = df.sort_values(["puuid", "game_start"]).reset_index(drop=True)
    report["rows_final"] = len(df)
    report["players_final"] = int(df["puuid"].nunique())
    return df


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config.DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    df, report = build_table()
    df = clean(df, report)
    df.to_parquet(OUT_FILE, index=False)
    REPORT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for k, v in report.items():
        log.info("%-28s %s", k, v)
    log.info("Saved %s (%d rows x %d cols)", OUT_FILE, *df.shape)


if __name__ == "__main__":
    main()
