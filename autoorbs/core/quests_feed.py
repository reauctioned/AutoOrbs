"""
quests_feed.py – Fetches live active desktop quests from api.discordquest.com.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, TypedDict

import requests

logger = logging.getLogger("autoorbs.quests_feed")

DISCORD_QUEST_API_URL = "https://api.discordquest.com/api/quests"
QUEST_CACHE_SECONDS = 300  # 5 minutes


class ActiveQuestItem(TypedDict):
    quest_id: str
    quest_name: str
    app_id: str
    app_name: str
    expires_at: str
    expires_label: str
    target_seconds: int


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def format_expires_short(expires_at: str | None) -> str:
    dt = _parse_iso(expires_at)
    if dt is None:
        return ""
    local_dt = dt.astimezone()
    return f"Ends {local_dt.strftime('%b')} {local_dt.day}"


def parse_active_desktop_quests(
    raw_items: list[dict[str, Any]],
    now: datetime | None = None,
) -> list[ActiveQuestItem]:
    """Filter raw api.discordquest.com items to active, deduplicated PLAY_ON_DESKTOP quests."""
    ref_now = now or datetime.now(timezone.utc)
    by_app: dict[str, ActiveQuestItem] = {}

    for item in raw_items:
        cfg = item.get("config") or {}
        if not isinstance(cfg, dict):
            continue

        expires_raw = cfg.get("expires_at")
        expires_dt = _parse_iso(expires_raw)
        if expires_dt is None or expires_dt <= ref_now:
            continue

        starts_dt = _parse_iso(cfg.get("starts_at"))
        if starts_dt is not None and starts_dt > ref_now:
            continue

        tasks = (cfg.get("task_config_v2") or cfg.get("task_config") or {}).get("tasks") or {}
        if "PLAY_ON_DESKTOP" not in tasks:
            continue

        app = cfg.get("application") or {}
        app_id = str(app.get("id") or "").strip()
        app_name = str(app.get("name") or "").strip()
        if not app_name and not app_id:
            continue

        messages = cfg.get("messages") or {}
        quest_name = str(messages.get("quest_name") or app_name).strip()
        target_secs = int((tasks.get("PLAY_ON_DESKTOP") or {}).get("target") or 900)
        dedupe_key = app_id or app_name.lower()

        if dedupe_key not in by_app:
            by_app[dedupe_key] = {
                "quest_id": str(item.get("id") or ""),
                "quest_name": quest_name,
                "app_id": app_id,
                "app_name": app_name,
                "expires_at": str(expires_raw),
                "expires_label": format_expires_short(str(expires_raw)),
                "target_seconds": target_secs,
            }

    # Sort soonest-expiring quests first so urgent quests appear at the top
    return sorted(by_app.values(), key=lambda q: q["expires_at"])


class QuestsFeedService:
    """Cached client for live active Discord Quests."""

    def __init__(self, url: str = DISCORD_QUEST_API_URL, ttl_seconds: int = QUEST_CACHE_SECONDS):
        self.url = url
        self.ttl_seconds = ttl_seconds
        self._cached_at: float = 0.0
        self._cache: list[ActiveQuestItem] = []

    def get_active_quests(self, force_refresh: bool = False) -> list[ActiveQuestItem]:
        now_mono = time.monotonic()
        if not force_refresh and self._cache and (now_mono - self._cached_at) < self.ttl_seconds:
            return list(self._cache)

        try:
            resp = requests.get(self.url, timeout=8)
            resp.raise_for_status()
            raw = resp.json()
            if isinstance(raw, list):
                self._cache = parse_active_desktop_quests(raw)
                self._cached_at = now_mono
                return list(self._cache)
        except Exception as exc:
            logger.debug("Failed to fetch live quests feed: %s", exc)

        return list(self._cache)
