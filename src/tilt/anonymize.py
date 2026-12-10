"""Step 3 — anonymization.

- puuid    -> player_id  (salted SHA-256, first 16 hex chars)
- match_id -> game_id    (salted SHA-256), so games can't be looked up in the API
The salt is secret (ANON_SALT in .env, or generated once into data/raw/.anon_salt, both
gitignored); without it the hashes can't be recomputed from known PUUIDs.

Output: data/processed/games_anon.parquet   (this is the versioned dataset)
Run:    python -m tilt.anonymize
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets

import pandas as pd

from . import config
from .preprocess import OUT_FILE as INTERIM_FILE

log = logging.getLogger(__name__)

OUT_FILE = config.DATA_PROCESSED / "games_anon.parquet"
SALT_FILE = config.DATA_RAW / ".anon_salt"


def _get_salt() -> str:
    salt = os.getenv("ANON_SALT")
    if salt:
        return salt
    if SALT_FILE.exists():
        return SALT_FILE.read_text(encoding="utf-8").strip()
    salt = secrets.token_hex(16)
    SALT_FILE.write_text(salt, encoding="utf-8")
    log.info("Generated new salt in %s", SALT_FILE)
    return salt


def _hash(value: str, salt: str, n: int = 16) -> str:
    return hashlib.sha256((salt + value).encode("utf-8")).hexdigest()[:n]


def anonymize(df: pd.DataFrame, salt: str) -> pd.DataFrame:
    df = df.copy()
    df.insert(0, "player_id", df.pop("puuid").map(lambda v: _hash(v, salt)))
    df.insert(1, "game_id", df.pop("match_id").map(lambda v: _hash(v, salt)))
    assert not df.columns.str.contains("puuid|riotId|summoner|match_id", case=False).any()
    return df


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    df = anonymize(pd.read_parquet(INTERIM_FILE), _get_salt())
    df.to_parquet(OUT_FILE, index=False)
    log.info("Saved %s (%d rows, %d players)", OUT_FILE, len(df), df["player_id"].nunique())


if __name__ == "__main__":
    main()
