"""Central configuration: paths, API routing and analysis parameters."""
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

# --- Paths ---------------------------------------------------------------
DATA_RAW = ROOT / "data" / "raw"              # raw JSON from API (contains PUUIDs, gitignored)
DATA_INTERIM = ROOT / "data" / "interim"      # flattened player x game table, not yet anonymized
DATA_PROCESSED = ROOT / "data" / "processed"  # anonymized + features, versioned
FIGURES = ROOT / "reports" / "figures"

# --- Riot API ------------------------------------------------------------
RIOT_API_KEY = os.getenv("RIOT_API_KEY", "")
PLATFORM = "eun1"     # LEAGUE-V4 (platform routing): eun1 / euw1
REGION = "europe"     # MATCH-V5 (regional routing)
QUEUE_TYPE = "RANKED_SOLO_5x5"
QUEUE_ID = 420        # Ranked Solo/Duo
TIER = "EMERALD"
DIVISIONS = ["I", "II", "III", "IV"]

# Development key limits (20/1 s, 100/2 min), applied separately per routing host.
# Small safety margin: Riot counts in fixed windows on its side + network latency,
# so an exact client-side sliding window still occasionally hits 429.
RATE_LIMITS = [(19, 1.0), (95, 120.0)]

N_PLAYERS = 120
MATCHES_PER_PLAYER = 80
LEAGUE_PAGES_PER_DIVISION = 2   # ~205 entries per page -> candidate pool to sample from
MIN_SEASON_GAMES = 100          # wins+losses this split; ensures enough match history

# --- Cleaning / feature parameters ---------------------------------------
MIN_GAME_DURATION_S = 300        # shorter games = remakes
SESSION_GAP_MIN = 30             # pause shorter than this => same session
RANDOM_STATE = 42
