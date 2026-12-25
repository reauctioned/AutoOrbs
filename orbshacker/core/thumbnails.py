"""
thumbnails.py – Multi-source game thumbnail pipeline with local TTL/ETag disk cache.

Deterministic fallback chain:
1. Local disk cache (%LOCALAPPDATA%\\AutoOrbs\\thumbs\\) if within TTL (or 304 ETag)
2. Optional SteamGridDB adapter (BYO API key via settings or STEAMGRIDDB_API_KEY)
3. Optional IGDB via Twitch adapter (BYO Client ID + Secret via settings or env)
4. Steam Store public search -> official 460x215 header.jpg / capsule image (zero-key)
5. Discord Detectable CDN / Application RPC icon endpoint (/api/v9/applications/{id}/rpc)
6. Crisp AutoOrbs Orb Tile SVG fallback (alternating violet/teal gradients + faceted Orb emblem)
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from .config_store import ConfigStore, get_localappdata_dir

logger = logging.getLogger("autoorbs.thumbnails")

DEFAULT_TTL_SECONDS = 7 * 24 * 3600  # 7 days
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def build_discord_image_urls(game: dict[str, Any]) -> list[str]:
    """Return candidate Discord CDN URLs directly present on a game record."""
    game_id = str(game.get("id") or "").strip()
    if not game_id:
        return []
    urls: list[str] = []
    cover = game.get("cover_image")
    splash = game.get("splash")
    icon = game.get("icon")
    if cover:
        urls.append(f"https://cdn.discordapp.com/app-assets/{game_id}/{cover}.png?size=512")
    if splash:
        urls.append(f"https://cdn.discordapp.com/app-assets/{game_id}/{splash}.png?size=512")
    if icon:
        urls.append(f"https://cdn.discordapp.com/app-icons/{game_id}/{icon}.png?size=256")
    return urls


def generate_placeholder_svg(game_name: str, game_id: str = "") -> bytes:
    """Generate a crisp AutoOrbs Orb Tile SVG (alternating violet/teal + faceted Orb)."""
    digest = hashlib.sha256(f"{game_id}:{game_name}".encode("utf-8")).digest()
    use_violet = (digest[0] % 2) == 0
    c1, c2, glow = (
        ("#4F46E5", "#7C3AED", "#818CF8")
        if use_violet
        else ("#0284C7", "#0D9488", "#2DD4BF")
    )
    safe_name = html.escape((game_name or "Unknown Game")[:26])

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" width="320" height="180">
  <defs>
    <radialGradient id="orbBg" cx="50%" cy="38%" r="72%">
      <stop offset="0%" stop-color="{c2}" stop-opacity="0.92"/>
      <stop offset="55%" stop-color="{c1}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="#111214"/>
    </radialGradient>
    <linearGradient id="vignette" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.05"/>
      <stop offset="100%" stop-color="#111214" stop-opacity="0.72"/>
    </linearGradient>
    <linearGradient id="facetTop" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{glow}" stop-opacity="0.85"/>
    </linearGradient>
  </defs>
  <rect width="320" height="180" fill="url(#orbBg)"/>
  <rect width="320" height="180" fill="url(#vignette)"/>
  <g transform="translate(160, 74)">
    <polygon points="0,-28 24,-10 15,22 -15,22 -24,-10" fill="#111214" fill-opacity="0.28" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="1.2"/>
    <polygon points="0,-24 20,-8 0,2 -20,-8" fill="url(#facetTop)"/>
    <polygon points="-20,-8 0,2 -12,18" fill="#FFFFFF" fill-opacity="0.58"/>
    <polygon points="20,-8 12,18 0,2" fill="#FFFFFF" fill-opacity="0.38"/>
    <polygon points="-12,18 0,2 12,18" fill="#FFFFFF" fill-opacity="0.22"/>
  </g>
  <text x="160" y="142" text-anchor="middle" font-family="Inter, Segoe UI, sans-serif" font-size="13" font-weight="700" letter-spacing="0.02em" fill="#F2F3F5">{safe_name}</text>
</svg>"""
    return svg.encode("utf-8")


class ThumbnailService:
    """Fetches and caches game thumbnails with TTL + ETag support."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        config_store: ConfigStore | None = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ):
        self.cache_dir = Path(cache_dir) if cache_dir else get_localappdata_dir() / "thumbs"
        self.index_path = self.cache_dir / "index.json"
        self.config_store = config_store
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._twitch_token: str | None = None
        self._twitch_token_expiry: float = 0.0
        self._index: dict[str, dict[str, Any]] = self._load_index()

    def _load_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_path.exists():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as exc:
            logger.warning("Failed to load thumbnail index: %s", exc)
        return {}

    def _save_index(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_dir / ".index.tmp"
        tmp.write_text(json.dumps(self._index, indent=2), encoding="utf-8")
        os.replace(tmp, self.index_path)

    def _ext_from_content_type(self, content_type: str) -> str:
        ct = (content_type or "").lower()
        if "jpeg" in ct or "jpg" in ct:
            return ".jpg"
        if "webp" in ct:
            return ".webp"
        if "svg" in ct:
            return ".svg"
        return ".png"

    def _fetch_url_with_cache(
        self,
        cache_key: str,
        url: str,
        source: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[bytes, str, str] | None:
        """Fetch *url* using ETag/TTL cache. Returns (bytes, content_type, source) or None."""
        with self._lock:
            entry = self._index.get(cache_key)
            now = time.time()
            if entry:
                local_path = self.cache_dir / entry.get("local_file", "")
                if local_path.exists() and (now - float(entry.get("fetched_at", 0))) < self.ttl_seconds:
                    return (
                        local_path.read_bytes(),
                        entry.get("content_type", "image/png"),
                        entry.get("source", source),
                    )

        req_headers = {"User-Agent": _USER_AGENT, **(headers or {})}
        if entry and entry.get("etag") and entry.get("url") == url:
            req_headers["If-None-Match"] = entry["etag"]

        try:
            resp = requests.get(url, headers=req_headers, timeout=8)
            if resp.status_code == 304 and entry:
                cached_file = self.cache_dir / entry.get("local_file", "")
                if cached_file.exists():
                    with self._lock:
                        entry["fetched_at"] = time.time()
                        self._save_index()
                    return (
                        cached_file.read_bytes(),
                        entry.get("content_type", "image/png"),
                        entry.get("source", source),
                    )
            if resp.status_code != 200 or not resp.content:
                logger.debug("Thumbnail fetch %s (%s) -> HTTP %s", source, url, resp.status_code)
                return None

            content_type = resp.headers.get("Content-Type", "image/png").split(";")[0].strip()
            if not content_type.startswith("image/"):
                logger.debug("Thumbnail fetch %s (%s) returned non-image %s", source, url, content_type)
                return None

            ext = self._ext_from_content_type(content_type)
            safe_key = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:24]
            filename = f"{safe_key}{ext}"
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            (self.cache_dir / filename).write_bytes(resp.content)

            with self._lock:
                self._index[cache_key] = {
                    "url": url,
                    "etag": resp.headers.get("ETag", ""),
                    "last_modified": resp.headers.get("Last-Modified", ""),
                    "fetched_at": time.time(),
                    "ttl_seconds": self.ttl_seconds,
                    "local_file": filename,
                    "content_type": content_type,
                    "source": source,
                }
                self._save_index()

            return resp.content, content_type, source
        except requests.RequestException as exc:
            logger.debug("Thumbnail fetch %s (%s) failed: %s", source, url, exc)
            if entry:
                cached_file = self.cache_dir / entry.get("local_file", "")
                if cached_file.exists():
                    return (
                        cached_file.read_bytes(),
                        entry.get("content_type", "image/png"),
                        entry.get("source", source),
                    )
            return None

    def _get_steamgriddb_url(self, game_name: str) -> str | None:
        if not self.config_store:
            return None
        api_key = self.config_store.get_effective_api_key("steamgriddb_api_key", "STEAMGRIDDB_API_KEY")
        if not api_key:
            return None
        headers = {"Authorization": f"Bearer {api_key}"}
        try:
            search_resp = requests.get(
                f"https://www.steamgriddb.com/api/v2/search/autocomplete/{quote(game_name)}",
                headers=headers,
                timeout=6,
            )
            if search_resp.status_code != 200:
                return None
            items = search_resp.json().get("data", [])
            if not items:
                return None
            sgdb_id = items[0]["id"]
            grids_resp = requests.get(
                f"https://www.steamgriddb.com/api/v2/grids/game/{sgdb_id}",
                params={"dimensions": "460x215,920x430,600x900"},
                headers=headers,
                timeout=6,
            )
            if grids_resp.status_code != 200:
                return None
            grids = grids_resp.json().get("data", [])
            if grids:
                return grids[0].get("url")
        except Exception as exc:
            logger.debug("SteamGridDB lookup failed for %s: %s", game_name, exc)
        return None

    def _get_igdb_token(self, client_id: str, client_secret: str) -> str | None:
        now = time.time()
        if self._twitch_token and now < self._twitch_token_expiry - 60:
            return self._twitch_token
        try:
            resp = requests.post(
                "https://id.twitch.tv/oauth2/token",
                params={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "client_credentials",
                },
                timeout=6,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            self._twitch_token = data.get("access_token")
            self._twitch_token_expiry = now + int(data.get("expires_in", 3600))
            return self._twitch_token
        except Exception:
            return None

    def _get_igdb_url(self, game_name: str) -> str | None:
        if not self.config_store:
            return None
        client_id = self.config_store.get_effective_api_key("igdb_client_id", "IGDB_CLIENT_ID")
        client_secret = self.config_store.get_effective_api_key("igdb_client_secret", "IGDB_CLIENT_SECRET")
        if not client_id or not client_secret:
            return None
        token = self._get_igdb_token(client_id, client_secret)
        if not token:
            return None
        try:
            escaped = game_name.replace('"', '\\"')
            resp = requests.post(
                "https://api.igdb.com/v4/games",
                headers={
                    "Client-ID": client_id,
                    "Authorization": f"Bearer {token}",
                },
                data=f'fields name,cover.image_id; search "{escaped}"; limit 1;',
                timeout=6,
            )
            if resp.status_code != 200:
                return None
            rows = resp.json()
            if rows and isinstance(rows[0].get("cover"), dict):
                image_id = rows[0]["cover"].get("image_id")
                if image_id:
                    return f"https://images.igdb.com/igdb/image/upload/t_cover_big/{image_id}.jpg"
        except Exception as exc:
            logger.debug("IGDB lookup failed for %s: %s", game_name, exc)
        return None

    def _get_steam_store_urls(self, game_name: str) -> list[str]:
        """Query Steam's public Store search (no key needed) for official banner URLs."""
        try:
            resp = requests.get(
                "https://store.steampowered.com/api/storesearch",
                params={"term": game_name, "l": "english", "cc": "US"},
                headers={"User-Agent": _USER_AGENT},
                timeout=5,
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get("items", [])
            if not items:
                return []
            # Prefer exact/closest name match
            q_lower = game_name.lower().strip()
            best = next(
                (it for it in items if str(it.get("name", "")).lower().strip() == q_lower),
                items[0],
            )
            appid = best.get("id")
            urls: list[str] = []
            if appid:
                urls.append(
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
                )
            if best.get("tiny_image"):
                urls.append(str(best["tiny_image"]))
            return urls
        except Exception as exc:
            logger.debug("Steam Store banner lookup failed for %s: %s", game_name, exc)
            return []

    def _get_discord_rpc_icon_url(self, game_id: str) -> str | None:
        """Fetch real Discord application icon hash from /api/v9/applications/{id}/rpc."""
        if not game_id or not game_id.isdigit():
            return None
        try:
            resp = requests.get(
                f"https://discord.com/api/v9/applications/{game_id}/rpc",
                headers={"User-Agent": _USER_AGENT},
                timeout=5,
            )
            if resp.status_code != 200:
                return None
            icon = resp.json().get("icon")
            if icon:
                return f"https://cdn.discordapp.com/app-icons/{game_id}/{icon}.png?size=256"
        except Exception as exc:
            logger.debug("Discord RPC icon lookup failed for %s: %s", game_id, exc)
        return None

    def get_thumbnail(self, game: dict[str, Any]) -> tuple[bytes, str, str]:
        """Return (image_bytes, content_type, source_label) for a game record."""
        game_id = str(game.get("id") or "")
        game_name = str(game.get("name") or "Unknown")
        cache_key = f"game:{game_id or game_name}"

        # 1. Fast-path: fresh disk cache
        with self._lock:
            entry = self._index.get(cache_key)
            if entry:
                local_path = self.cache_dir / entry.get("local_file", "")
                if (
                    local_path.exists()
                    and (time.time() - float(entry.get("fetched_at", 0))) < self.ttl_seconds
                ):
                    return (
                        local_path.read_bytes(),
                        entry.get("content_type", "image/png"),
                        entry.get("source", "cache"),
                    )

        # 2. Discord record CDN fields (if present)
        for url in build_discord_image_urls(game):
            res = self._fetch_url_with_cache(cache_key, url, "discord")
            if res is not None:
                return res

        # 3. Optional SteamGridDB (BYO key)
        sgdb_url = self._get_steamgriddb_url(game_name)
        if sgdb_url:
            res = self._fetch_url_with_cache(cache_key, sgdb_url, "steamgriddb")
            if res is not None:
                return res

        # 4. Optional IGDB (BYO key)
        igdb_url = self._get_igdb_url(game_name)
        if igdb_url:
            res = self._fetch_url_with_cache(cache_key, igdb_url, "igdb")
            if res is not None:
                return res

        # 5. Steam Store public hero banner (zero-key)
        for steam_url in self._get_steam_store_urls(game_name):
            res = self._fetch_url_with_cache(cache_key, steam_url, "steam")
            if res is not None:
                return res

        # 6. Discord Application RPC icon endpoint
        rpc_url = self._get_discord_rpc_icon_url(game_id)
        if rpc_url:
            res = self._fetch_url_with_cache(cache_key, rpc_url, "discord")
            if res is not None:
                return res

        # 7. Crisp AutoOrbs Orb Tile SVG fallback
        return generate_placeholder_svg(game_name, game_id), "image/svg+xml", "orb"

    def cache_stats(self) -> dict[str, Any]:
        with self._lock:
            count = len(self._index)
        total_bytes = 0
        if self.cache_dir.exists():
            for p in self.cache_dir.iterdir():
                if p.is_file() and p.name != "index.json":
                    total_bytes += p.stat().st_size
        return {
            "cache_dir": str(self.cache_dir),
            "cached_entries": count,
            "total_bytes": total_bytes,
        }

    def clear_cache(self) -> int:
        removed = 0
        with self._lock:
            self._index = {}
            if self.cache_dir.exists():
                for p in self.cache_dir.iterdir():
                    if p.is_file():
                        try:
                            p.unlink()
                            removed += 1
                        except OSError:
                            pass
        return removed
