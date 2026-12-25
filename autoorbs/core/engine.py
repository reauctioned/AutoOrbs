"""
engine.py – High-level AutoOrbsEngine connecting DB, runner, manifest,
thumbnails, preflight, and AppData config.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .. import config, steam, updater
from ..discord_db import DiscordGamesDB, GameRecord
from ..errors import DatabaseLoadError
from ..path_utils import sanitize_path_segment, sanitize_relative_path
from .config_store import ConfigStore
from .manifest import ManifestStore
from .preflight import run_preflight
from .quests_feed import QuestsFeedService
from .runner import SessionRunner
from .thumbnails import ThumbnailService

# Popular Discord Quest / evergreen titles used to seed Featured when no favorites exist yet
FEATURED_GAME_NAMES = [
    "Petite Planet",
    "Fortnite",
    "League of Legends",
    "VALORANT",
    "Counter-Strike 2",
    "PUBG: BATTLEGROUNDS",
    "Apex Legends",
    "Overwatch 2",
    "Minecraft",
    "Genshin Impact",
    "Rocket League",
    "Marvel Rivals",
    "Helldivers 2",
]


class AutoOrbsEngine:
    """Unified application engine for GUI and headless callers."""

    def __init__(
        self,
        config_store: ConfigStore | None = None,
        sessions_root: Path | None = None,
        thumbs_dir: Path | None = None,
        db: DiscordGamesDB | None = None,
        quests_feed: QuestsFeedService | None = None,
    ):
        self.config_store = config_store or ConfigStore()
        self.manifest = ManifestStore(sessions_root=sessions_root)
        self.runner = SessionRunner(sessions_root=self.manifest.sessions_root, manifest=self.manifest)
        self.thumbnails = ThumbnailService(cache_dir=thumbs_dir, config_store=self.config_store)
        self.quests_feed = quests_feed or QuestsFeedService()
        self._db: DiscordGamesDB | None = db
        self._db_error: str | None = None
        self._games_by_id: dict[str, GameRecord] = {}

        # Reap any orphaned artifacts from prior crashes on startup
        self.orphan_report = self.manifest.reap_orphans(
            extra_allowed_roots=self._allowed_steam_roots()
        )
        if self._db is not None:
            self._index_games()

    def _allowed_steam_roots(self) -> list[Path]:
        sp = steam.get_steam_path()
        if sp and (sp / "steamapps" / "common").exists():
            return [sp / "steamapps" / "common"]
        return []

    def ensure_db(self) -> DiscordGamesDB | None:
        if self._db is not None:
            return self._db
        try:
            self._db = DiscordGamesDB(quiet=True)
            self._db_error = None
            self._index_games()
        except DatabaseLoadError as exc:
            self._db_error = str(exc)
        return self._db

    def _index_games(self) -> None:
        if not self._db:
            return
        self._games_by_id = {
            str(g.get("id")): g for g in self._db.games if g.get("id")
        }

    def _serialize_game(self, game: GameRecord) -> dict[str, Any]:
        assert self._db is not None
        game_id = str(game.get("id") or "")
        primary_exe = self._db.get_win32_executable(game)
        all_exes = self._db.get_all_executables(game)
        overrides = self.config_store.get("custom_overrides", {}) or {}
        favorites = set(self.config_store.get("favorites", []) or [])
        override_exe = overrides.get(game_id)
        effective_exe = override_exe or primary_exe or (all_exes[0] if all_exes else None)

        return {
            "id": game_id,
            "name": game.get("name", "Unknown"),
            "aliases": list(game.get("aliases") or []),
            "primary_exe": primary_exe,
            "effective_exe": effective_exe,
            "override_exe": override_exe,
            "all_exes": all_exes,
            "is_favorite": game_id in favorites,
            "has_discord_art": bool(game.get("cover_image") or game.get("splash") or game.get("icon")),
        }

    def get_bootstrap(self) -> dict[str, Any]:
        db = self.ensure_db()
        preflight = run_preflight(
            sessions_root=self.runner.sessions_root,
            appdata_dir=self.config_store.path.parent,
        )
        return {
            "version": config.VERSION,
            "developer": config.DEVELOPER,
            "repo_url": config.REPO_URL,
            "db_loaded": db is not None,
            "db_source": db.source if db else None,
            "db_count": len(db.games) if db else 0,
            "db_error": self._db_error,
            "config": self.config_store.get_all(redact_secrets=True),
            "preflight": preflight,
            "sessions": self.runner.list_sessions(),
            "orphan_report": self.orphan_report,
            "thumb_cache": self.thumbnails.cache_stats(),
        }

    def _resolve_live_quest_game(self, quest: dict[str, Any]) -> GameRecord | None:
        assert self._db is not None
        app_id = str(quest.get("app_id") or "")
        if app_id and app_id in self._games_by_id:
            cand = self._games_by_id[app_id]
            if self._db.get_win32_executable(cand):
                return cand
        app_name = str(quest.get("app_name") or "").strip()
        if not app_name:
            return None
        for m in self._db.search_games(app_name, limit=5):
            if self._db.get_win32_executable(m):
                return m
        return None

    def get_featured_and_favorites(self) -> dict[str, Any]:
        db = self.ensure_db()
        if not db:
            return {"favorites": [], "recent": [], "featured": [], "live_quests_count": 0}

        live_quests = self.quests_feed.get_active_quests()
        live_by_gid: dict[str, dict[str, Any]] = {}
        featured: list[dict[str, Any]] = []
        all_regions: set[str] = set()
        fav_ids = self.config_store.get("favorites", []) or []
        recent_ids = self.config_store.get("recent_games", []) or []
        seen_featured_ids = set(fav_ids)

        for q in live_quests:
            for reg in q.get("regions", []):
                all_regions.add(reg)
            matched = self._resolve_live_quest_game(q)
            if not matched:
                continue
            gid = str(matched.get("id") or "")
            if not gid:
                continue
            quest_meta = {
                "quest_name": q["quest_name"],
                "expires_at": q["expires_at"],
                "expires_label": q["expires_label"],
                "is_global": q.get("is_global", False),
                "regions": q.get("regions", []),
                "excluded_regions": q.get("excluded_regions", []),
                "region_label": q.get("region_label", ""),
                "is_live_quest": True,
            }
            live_by_gid.setdefault(gid, quest_meta)
            if gid not in seen_featured_ids:
                item = self._serialize_game(matched)
                item.update(quest_meta)
                featured.append(item)
                seen_featured_ids.add(gid)

        def _attach_quest_meta(game: GameRecord) -> dict[str, Any]:
            item = self._serialize_game(game)
            meta = live_by_gid.get(item["id"])
            if meta:
                item.update(meta)
            return item

        favorites = [
            _attach_quest_meta(self._games_by_id[gid])
            for gid in fav_ids
            if gid in self._games_by_id
        ]
        recent = [
            _attach_quest_meta(self._games_by_id[gid])
            for gid in recent_ids
            if gid in self._games_by_id and gid not in fav_ids
        ][:8]

        # Fallback to static featured list only when offline / fewer than 6 live quests
        if len(featured) < 6:
            for target_name in FEATURED_GAME_NAMES:
                matches = db.search_games(target_name, limit=3)
                for m in matches:
                    gid = str(m.get("id") or "")
                    if gid and gid not in seen_featured_ids and db.get_win32_executable(m):
                        featured.append(_attach_quest_meta(m))
                        seen_featured_ids.add(gid)
                        break

        return {
            "favorites": favorites,
            "recent": recent,
            "featured": featured,
            "live_quests_count": len(live_quests),
            "regions": sorted(all_regions),
        }

    def search(self, query: str, limit: int = 36) -> list[dict[str, Any]]:
        db = self.ensure_db()
        if not db:
            return []
        matches = db.search_games(query, limit=limit)
        return [self._serialize_game(g) for g in matches]

    def get_game(self, game_id: str) -> GameRecord | None:
        self.ensure_db()
        return self._games_by_id.get(game_id)

    def run_game(
        self,
        game_id: str,
        override_exe: str | None = None,
        duration_minutes: int | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        db = self.ensure_db()
        game = self._games_by_id.get(game_id)
        if not game and not override_exe:
            raise ValueError(f"Game '{game_id}' not found in database.")

        game_name = str(game.get("name", game_id)) if game else game_id
        saved_override = (self.config_store.get("custom_overrides", {}) or {}).get(game_id)
        exe_name = (
            override_exe
            or saved_override
            or (db.get_win32_executable(game) if (db and game) else None)
            or (db.get_all_executables(game)[0] if (db and game and db.get_all_executables(game)) else None)
        )
        if not exe_name:
            raise ValueError(
                f"No Windows executable found for '{game_name}'. "
                "Open Advanced / Override to specify an executable name."
            )

        minutes = int(duration_minutes or self.config_store.get("timer_minutes", 16))
        result = self.runner.prepare_and_launch(
            game_id=game_id,
            game_name=game_name,
            relative_exe=exe_name,
            duration_minutes=minutes,
            dry_run=dry_run,
        )
        if not dry_run:
            self.config_store.record_recent(game_id)
        return result

    def run_manual_exe(
        self,
        exe_name: str,
        label: str | None = None,
        duration_minutes: int | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        clean = sanitize_relative_path(exe_name)
        if not clean or clean == "unnamed":
            raise ValueError("Please provide a valid executable name (e.g. Game.exe).")
        minutes = int(duration_minutes or self.config_store.get("timer_minutes", 16))
        return self.runner.prepare_and_launch(
            game_id=f"manual:{clean.lower()}",
            game_name=label or clean.split("/")[-1],
            relative_exe=clean,
            duration_minutes=minutes,
            dry_run=dry_run,
        )

    def search_steam(self, query: str) -> list[dict[str, Any]]:
        return [dict(item) for item in steam.search_steam_games(query)]

    def run_steam_quest(
        self,
        appid: int,
        override_exe: str | None = None,
        duration_minutes: int | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        steam_path = steam.get_steam_path()
        if not steam_path or not steam_path.exists():
            raise ValueError("Steam installation not found on this machine.")

        info = steam.fetch_steam_app_info(int(appid))
        if not info:
            raise ValueError(f"Could not fetch Steam metadata for AppID {appid}.")

        exe = sanitize_relative_path(override_exe) if override_exe else info["executable"]
        installdir = sanitize_path_segment(info["installdir"])
        steam_common = steam_path / "steamapps" / "common" / installdir
        acf_path = steam_path / "steamapps" / f"appmanifest_{int(appid)}.acf"
        minutes = int(duration_minutes or self.config_store.get("timer_minutes", 16))

        if dry_run:
            return self.runner.prepare_and_launch(
                game_id=f"steam:{appid}",
                game_name=info["name"],
                relative_exe=exe,
                duration_minutes=minutes,
                steam_common_dir=steam_common,
                steam_manifest_path=acf_path,
                dry_run=True,
            )

        if not acf_path.exists():
            created_acf = steam.generate_appmanifest(
                int(appid), info["name"], installdir, steam_path, depot_id=info.get("depot_id")
            )
            if not created_acf:
                raise RuntimeError("Failed to generate Steam appmanifest.")
        else:
            # Never delete a pre-existing real Steam appmanifest on stop!
            acf_path = None

        return self.runner.prepare_and_launch(
            game_id=f"steam:{appid}",
            game_name=info["name"],
            relative_exe=exe,
            duration_minutes=minutes,
            steam_common_dir=steam_common,
            steam_manifest_path=acf_path,
            dry_run=False,
        )

    def stop_session(self, session_id: str) -> dict[str, Any]:
        return self.runner.stop_session(
            session_id, extra_allowed_roots=self._allowed_steam_roots()
        )

    def stop_all_sessions(self) -> list[dict[str, Any]]:
        return self.runner.stop_all(extra_allowed_roots=self._allowed_steam_roots())

    def check_updates(self) -> dict[str, Any]:
        return updater.check_for_updates()
