"""Thin Riot API client with client-side rate limiting and retries.

Endpoints used:
- LEAGUE-V4  /lol/league/v4/entries/{queue}/{tier}/{division}?page=N        (platform host)
- MATCH-V5   /lol/match/v5/matches/by-puuid/{puuid}/ids?queue=420&count=100 (regional host)
- MATCH-V5   /lol/match/v5/matches/{matchId}                                (regional host)

Riot rate limits are enforced per routing value (eun1 vs. europe), so each host
gets its own limiter.
"""
from __future__ import annotations

import logging
import time
from collections import deque

import requests

from . import config

log = logging.getLogger(__name__)


class RiotAPIError(RuntimeError):
    pass


class RateLimiter:
    """Sliding-window limiter honouring several (max_calls, window_seconds) limits at once."""

    def __init__(self, limits: list[tuple[int, float]]):
        self.limits = limits
        self.max_window = max(w for _, w in limits)
        self.calls: deque[float] = deque()

    def wait(self) -> None:
        while True:
            now = time.monotonic()
            while self.calls and now - self.calls[0] > self.max_window:
                self.calls.popleft()

            sleep_for = 0.0
            for max_calls, window in self.limits:
                recent = [t for t in self.calls if now - t < window]
                if len(recent) >= max_calls:
                    # the call that has to leave the window before we may send another one
                    oldest_blocking = recent[len(recent) - max_calls]
                    sleep_for = max(sleep_for, oldest_blocking + window - now)

            if sleep_for <= 0:
                self.calls.append(now)
                return
            time.sleep(sleep_for + 0.05)


class RiotClient:
    MAX_RETRIES = 5

    def __init__(self, api_key: str | None = None,
                 platform: str = config.PLATFORM, region: str = config.REGION):
        api_key = api_key or config.RIOT_API_KEY
        if not api_key:
            raise RiotAPIError("Missing RIOT_API_KEY (copy .env.example to .env and fill it in).")
        self.session = requests.Session()
        self.session.headers["X-Riot-Token"] = api_key
        self.platform_host = f"https://{platform}.api.riotgames.com"
        self.region_host = f"https://{region}.api.riotgames.com"
        self._limiters = {
            self.platform_host: RateLimiter(config.RATE_LIMITS),
            self.region_host: RateLimiter(config.RATE_LIMITS),
        }

    # ------------------------------------------------------------------ core
    def _get(self, host: str, path: str, params: dict | None = None):
        """GET with rate limiting. Returns parsed JSON, or None on 404."""
        url = host + path
        for attempt in range(1, self.MAX_RETRIES + 1):
            self._limiters[host].wait()
            try:
                r = self.session.get(url, params=params, timeout=15)
            except requests.RequestException as e:
                log.warning("Network error %s (attempt %d): %s", path, attempt, e)
                time.sleep(2 ** attempt)
                continue

            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            if r.status_code in (401, 403):
                raise RiotAPIError(
                    f"HTTP {r.status_code} — API key invalid or expired "
                    "(development keys last 24 h, regenerate it on developer.riotgames.com)."
                )
            if r.status_code == 429:
                retry_after = float(r.headers.get("Retry-After", 2 ** attempt))
                log.warning("429 rate limited (%s), sleeping %.0fs",
                            r.headers.get("X-Rate-Limit-Type", "?"), retry_after)
                time.sleep(retry_after + 0.5)
                continue
            if 500 <= r.status_code < 600:
                log.warning("HTTP %d on %s (attempt %d)", r.status_code, path, attempt)
                time.sleep(2 ** attempt)
                continue
            raise RiotAPIError(f"HTTP {r.status_code} on {path}: {r.text[:200]}")

        raise RiotAPIError(f"Giving up on {path} after {self.MAX_RETRIES} attempts.")

    # ------------------------------------------------------------- endpoints
    def league_entries(self, tier: str, division: str, page: int = 1,
                       queue: str = config.QUEUE_TYPE) -> list[dict]:
        path = f"/lol/league/v4/entries/{queue}/{tier}/{division}"
        return self._get(self.platform_host, path, {"page": page}) or []

    def match_ids(self, puuid: str, count: int = 100, start: int = 0,
                  queue: int = config.QUEUE_ID) -> list[str]:
        path = f"/lol/match/v5/matches/by-puuid/{puuid}/ids"
        params = {"queue": queue, "start": start, "count": min(count, 100)}
        return self._get(self.region_host, path, params) or []

    def match(self, match_id: str) -> dict | None:
        return self._get(self.region_host, f"/lol/match/v5/matches/{match_id}")
