"""
config_store.py – User preferences, favorites, overrides, and BYO API keys
stored in %APPDATA%\\OrbsHacker\\config.json (never mutating repo files).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

APP_NAME = "OrbsHacker"


def get_appdata_dir(app_name: str = APP_NAME) -> Path:
    """Return the per-user roaming config directory."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / app_name
        return Path.home() / "AppData" / "Roaming" / app_name
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / app_name
    return Path.home() / ".config" / app_name


def get_localappdata_dir(app_name: str = APP_NAME) -> Path:
    """Return the per-user local cache/session directory."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / app_name
        return Path.home() / "AppData" / "Local" / app_name
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / app_name
    return Path.home() / ".cache" / app_name


DEFAULT_CONFIG: dict[str, Any] = {
    "timer_minutes": 15,
    "auto_cleanup": True,
    "favorites": [],
    "recent_games": [],
    "custom_overrides": {},
    "steamgriddb_api_key": "",
    "igdb_client_id": "",
    "igdb_client_secret": "",
    "tos_acknowledged": False,
    "check_updates_on_launch": False,
}


class ConfigStore:
    """Manages persistent user configuration in %APPDATA%\\OrbsHacker\\config.json."""

    def __init__(self, config_path: Path | None = None):
        self.path = Path(config_path) if config_path else get_appdata_dir() / "config.json"
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        merged = dict(DEFAULT_CONFIG)
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged.update(raw)
            except Exception:
                pass
        # Ensure mutable defaults are copied
        merged["favorites"] = list(merged.get("favorites") or [])
        merged["recent_games"] = list(merged.get("recent_games") or [])
        merged["custom_overrides"] = dict(merged.get("custom_overrides") or {})
        return merged

    def reload(self) -> dict[str, Any]:
        self._data = self._load()
        return self.get_all()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, indent=2, sort_keys=False)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.path.parent), prefix=".config_", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def get_all(self, redact_secrets: bool = False) -> dict[str, Any]:
        data = {
            **self._data,
            "favorites": list(self._data.get("favorites", [])),
            "recent_games": list(self._data.get("recent_games", [])),
            "custom_overrides": dict(self._data.get("custom_overrides", {})),
        }
        if redact_secrets:
            for secret_key in ("steamgriddb_api_key", "igdb_client_id", "igdb_client_secret"):
                val = str(data.get(secret_key, "") or "")
                data[f"{secret_key}_configured"] = bool(val)
                data[secret_key] = "••••" + val[-4:] if len(val) > 4 else ("••••" if val else "")
        return data

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        allowed_keys = set(DEFAULT_CONFIG.keys())
        for key, value in patch.items():
            if key not in allowed_keys:
                continue
            if key == "timer_minutes":
                try:
                    value = max(1, min(240, int(value)))
                except (TypeError, ValueError):
                    continue
            elif key in ("auto_cleanup", "tos_acknowledged", "check_updates_on_launch"):
                value = bool(value)
            elif key in ("favorites", "recent_games") and isinstance(value, list):
                value = [str(x) for x in value]
            elif key == "custom_overrides" and isinstance(value, dict):
                value = {str(k): str(v) for k, v in value.items() if str(v).strip()}
            elif key in ("steamgriddb_api_key", "igdb_client_id", "igdb_client_secret"):
                # Ignore masked placeholder values sent back from UI
                if isinstance(value, str) and value.startswith("••••"):
                    continue
                value = str(value or "").strip()
            self._data[key] = value
        self.save()
        return self.get_all()

    def toggle_favorite(self, game_id: str) -> list[str]:
        favs = list(self._data.get("favorites", []))
        if game_id in favs:
            favs.remove(game_id)
        else:
            favs.insert(0, game_id)
        self._data["favorites"] = favs
        self.save()
        return favs

    def record_recent(self, game_id: str, limit: int = 12) -> list[str]:
        recents = [g for g in self._data.get("recent_games", []) if g != game_id]
        recents.insert(0, game_id)
        self._data["recent_games"] = recents[:limit]
        self.save()
        return self._data["recent_games"]

    def set_override(self, game_id: str, exe_path: str | None) -> dict[str, str]:
        overrides = dict(self._data.get("custom_overrides", {}))
        if exe_path and exe_path.strip():
            overrides[game_id] = exe_path.strip()
        else:
            overrides.pop(game_id, None)
        self._data["custom_overrides"] = overrides
        self.save()
        return overrides

    def get_effective_api_key(self, config_key: str, env_var: str) -> str:
        """Return BYO API key from config or environment variable."""
        val = str(self._data.get(config_key, "") or "").strip()
        if val:
            return val
        return os.environ.get(env_var, "").strip()
