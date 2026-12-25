"""
quests_feed.py – Fetches live active desktop quests and region availability
from api.discordquest.com.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, TypedDict

import requests

logger = logging.getLogger("autoorbs.quests_feed")

DISCORD_QUEST_API_URL = "https://api.discordquest.com/api/quests"
DISCORD_QUEST_REGIONS_URL = "https://api.discordquest.com/api/regions"
QUEST_CACHE_SECONDS = 300  # 5 minutes


class ActiveQuestItem(TypedDict):
    quest_id: str
    quest_name: str
    app_id: str
    app_name: str
    expires_at: str
    expires_label: str
    target_seconds: int
    is_global: bool
    regions: list[str]
    excluded_regions: list[str]
    region_label: str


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


def _extract_region_entry(entry: dict[str, Any]) -> tuple[bool, set[str], set[str]]:
    is_global = bool(entry.get("is_global", False))
    raw_regions = entry.get("regions")
    inc: set[str] = set()
    exc: set[str] = set()
    if isinstance(raw_regions, dict):
        inc = {str(r).upper() for r in (raw_regions.get("include") or []) if r}
        exc = {str(r).upper() for r in (raw_regions.get("exclude") or []) if r}
    elif isinstance(raw_regions, list):
        inc = {str(r).upper() for r in raw_regions if r}
    return is_global, inc, exc


def _format_region_label(is_global: bool, inc: set[str], exc: set[str]) -> str:
    if is_global and not exc:
        return "GLOBAL"
    if exc and len(exc) <= 5:
        return "GLOBAL EXCEPT " + ", ".join(sorted(exc))
    if is_global:
        return "GLOBAL"
    if not inc:
        return ""
    if len(inc) <= 4:
        return ", ".join(sorted(inc))
    return f"{len(inc)} REGIONS"


def parse_active_desktop_quests(
    raw_items: list[dict[str, Any]],
    regions_payload: dict[str, Any] | list[dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> list[ActiveQuestItem]:
    """Filter raw api.discordquest.com items to active, deduplicated PLAY_ON_DESKTOP quests."""
    ref_now = now or datetime.now(timezone.utc)

    region_by_qid: dict[str, tuple[bool, set[str], set[str]]] = {}
    if isinstance(regions_payload, dict):
        reg_list = regions_payload.get("quests") or []
    elif isinstance(regions_payload, list):
        reg_list = regions_payload
    else:
        reg_list = []

    for r_entry in reg_list:
        if isinstance(r_entry, dict) and r_entry.get("id"):
            region_by_qid[str(r_entry["id"])] = _extract_region_entry(r_entry)

    grouped: dict[str, dict[str, Any]] = {}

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

        qid = str(item.get("id") or "")
        messages = cfg.get("messages") or {}
        quest_name = str(messages.get("quest_name") or app_name).strip()
        target_secs = int((tasks.get("PLAY_ON_DESKTOP") or {}).get("target") or 900)
        dedupe_key = app_id or app_name.lower()

        is_g, inc, exc = region_by_qid.get(qid, (False, set(), set()))

        if dedupe_key not in grouped:
            grouped[dedupe_key] = {
                "quest_id": qid,
                "quest_name": quest_name,
                "app_id": app_id,
                "app_name": app_name,
                "expires_at": str(expires_raw),
                "expires_label": format_expires_short(str(expires_raw)),
                "target_seconds": target_secs,
                "is_global": is_g,
                "inc": set(inc),
                "exc": set(exc),
            }
        else:
            g = grouped[dedupe_key]
            g["is_global"] = g["is_global"] or is_g
            g["inc"].update(inc)
            if not g["is_global"] and exc:
                g["exc"].update(exc)
            elif g["is_global"] and not exc:
                g["exc"].clear()

    result: list[ActiveQuestItem] = []
    for g in grouped.values():
        inc = g["inc"]
        exc = g["exc"]
        is_global = bool(g["is_global"] or exc)
        result.append({
            "quest_id": g["quest_id"],
            "quest_name": g["quest_name"],
            "app_id": g["app_id"],
            "app_name": g["app_name"],
            "expires_at": g["expires_at"],
            "expires_label": g["expires_label"],
            "target_seconds": g["target_seconds"],
            "is_global": is_global,
            "regions": sorted(inc),
            "excluded_regions": sorted(exc),
            "region_label": _format_region_label(is_global, inc, exc),
        })

    return sorted(result, key=lambda q: q["expires_at"])


class QuestsFeedService:
    """Cached client for live active Discord Quests + region availability."""

    def __init__(
        self,
        url: str = DISCORD_QUEST_API_URL,
        regions_url: str = DISCORD_QUEST_REGIONS_URL,
        ttl_seconds: int = QUEST_CACHE_SECONDS,
    ):
        self.url = url
        self.regions_url = regions_url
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
            regions_payload = None
            try:
                r_resp = requests.get(self.regions_url, timeout=6)
                if r_resp.status_code == 200:
                    regions_payload = r_resp.json()
            except Exception as exc:
                logger.debug("Regions feed unavailable: %s", exc)

            if isinstance(raw, list):
                self._cache = parse_active_desktop_quests(raw, regions_payload=regions_payload)
                self._cached_at = now_mono
                return list(self._cache)
        except Exception as exc:
            logger.debug("Failed to fetch live quests feed: %s", exc)

        return list(self._cache)
