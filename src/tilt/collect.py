"""Step 1 — data collection from the Riot API.

1. players:  LEAGUE-V4 entries for every division of the tier -> filter active players
             with enough games -> random sample (fixed seed)  -> data/raw/players.json
2. per player (so an interrupted run leaves complete histories, not fragments):
   - MATCH-V5 match ids (Ranked Solo/Duo only)              -> data/raw/match_ids/{puuid}.json
   - MATCH-V5 match detail for each id                       -> data/raw/matches/{matchId}.json.gz

Every step skips what already exists on disk, so the script can be stopped and re-run
(e.g. after the 24h development key expires).

Run:   python -m tilt.collect                      (defaults from config.py)
       python -m tilt.collect --n-players 50 --matches 60
"""
from __future__ import annotations

import argparse
import gzip
import json
import logging
import random
from pathlib import Path

from tqdm import tqdm

from . import config
from .riot_api import RiotClient

log = logging.getLogger(__name__)

PLAYERS_FILE = config.DATA_RAW / "players.json"
MATCH_IDS_DIR = config.DATA_RAW / "match_ids"
MATCHES_DIR = config.DATA_RAW / "matches"


def _write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    if path.suffix == ".gz":
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(obj, f)
    else:
        tmp.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    tmp.replace(path)  # atomic: no half-written files after Ctrl+C


def collect_players(client: RiotClient, n_players: int) -> list[dict]:
    if PLAYERS_FILE.exists():
        players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))
        log.info("Loaded %d players from %s", len(players), PLAYERS_FILE)
        return players

    candidates = []
    for division in config.DIVISIONS:
        for page in range(1, config.LEAGUE_PAGES_PER_DIVISION + 1):
            entries = client.league_entries(config.TIER, division, page)
            log.info("%s %s page %d: %d entries", config.TIER, division, page, len(entries))
            candidates.extend(entries)

    eligible = [
        e for e in candidates
        if e.get("puuid")
        and not e.get("inactive", False)
        and e["wins"] + e["losses"] >= config.MIN_SEASON_GAMES
    ]
    log.info("%d candidates, %d eligible (>= %d games, active)",
             len(candidates), len(eligible), config.MIN_SEASON_GAMES)

    rng = random.Random(config.RANDOM_STATE)
    players = rng.sample(eligible, min(n_players, len(eligible)))
    players = [
        {k: e.get(k) for k in ("puuid", "tier", "rank", "leaguePoints", "wins", "losses",
                               "hotStreak", "veteran", "freshBlood")}
        for e in players
    ]
    _write_json(PLAYERS_FILE, players)
    return players


def collect_player_matches(client: RiotClient, puuid: str, n_matches: int) -> tuple[int, int]:
    """Download match ids + details for one player. Returns (n_ids, n_downloaded_now)."""
    ids_file = MATCH_IDS_DIR / f"{puuid}.json"
    if ids_file.exists():
        ids = json.loads(ids_file.read_text(encoding="utf-8"))
    else:
        ids = client.match_ids(puuid, count=n_matches)
        _write_json(ids_file, ids)

    downloaded = 0
    for match_id in ids:
        out = MATCHES_DIR / f"{match_id}.json.gz"
        if out.exists():  # also covers matches shared with an already processed player
            continue
        match = client.match(match_id)
        if match is not None:
            _write_json(out, match)
            downloaded += 1
    return len(ids), downloaded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n-players", type=int, default=config.N_PLAYERS)
    parser.add_argument("--matches", type=int, default=config.MATCHES_PER_PLAYER,
                        help="matches per player (max 100)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for d in (config.DATA_RAW, MATCH_IDS_DIR, MATCHES_DIR):
        d.mkdir(parents=True, exist_ok=True)

    client = RiotClient()
    players = collect_players(client, args.n_players)

    est_requests = len(players) * (1 + args.matches)
    est_hours = est_requests / config.RATE_LIMITS[-1][0] * config.RATE_LIMITS[-1][1] / 3600
    log.info("Worst case ~%d requests, ~%.1f h with a development key", est_requests, est_hours)

    total_ids = total_new = 0
    for p in tqdm(players[: args.n_players], desc="players", unit="player"):
        n_ids, n_new = collect_player_matches(client, p["puuid"], args.matches)
        total_ids += n_ids
        total_new += n_new

    n_files = len(list(MATCHES_DIR.glob("*.json.gz")))
    log.info("Done. %d match ids, %d downloaded in this run, %d match files on disk.",
             total_ids, total_new, n_files)


if __name__ == "__main__":
    main()
