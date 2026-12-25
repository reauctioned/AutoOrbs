# Fork Notes — `strykey/orbshacker` → `orbshacker-ui`

Upstream repository: `https://github.com/strykey/orbshacker` (GPL-3.0)

## 1. Upstream Audit Summary

| Module | Upstream Role | What Stays | What Changes |
| :--- | :--- | :--- | :--- |
| `LICENSE` | GNU GPL v3 + Educational Disclaimer | Preserved verbatim; attribution kept in `README.md`, `FORK_NOTES.md`, and the GUI About view. | Added fork attribution and explicit ToS notice in the desktop UI. |
| `orbshacker/discord_db.py` | Fetches Discord's `/api/v9/applications/detectable` (with GitHub gist fallback), searches by name/alias, filters `win32` executables excluding anti-cheat/launchers. | Core API URLs, fallback URL, `_SKIP_EXE_PATTERNS`, and `search_games` / `_filter_win32_exes` logic. | Decoupled from terminal `print_color` / `loading_animation` / `input()` prompts; preserves `icon` / `splash` / `cover_image` metadata for the thumbnail pipeline; adds exact `.exe` / subfolder disambiguation fields. |
| `orbshacker/steam.py` | Reads Windows registry for Steam path & active user, queries SteamCMD/Store APIs, writes `appmanifest_<appid>.acf`. | Registry lookup, SteamCMD/Store search, `_pick_windows_exe`, and `.acf` template generation. | Decoupled from CLI prompts; strict path scoping so cleanup only removes files/dirs created by this app. |
| `orbshacker/path_utils.py` | Windows filename and relative path sanitization (`sanitize_filename`, `sanitize_relative_path`). | Kept intact and reused across the core engine. | Extended with `validate_scoped_path()` to guarantee file operations never escape allowed session/Steam roots. |
| `orbshacker/faker.py` | Copies `orbshacker.exe` (or `pythonw.exe` + `_orbshacker_timer.pyw`) to `Desktop/Win64/` and launches it; bakes config bytes onto `.exe` tail; optional `AUTO_DELETE` self-destruct script. | Process spawning concept (`DETACHED_PROCESS` on Windows) and multi-game parallel execution. | **Replaced heavy full-app cloning & binary config baking** with a minimal disposable stub runner in `%LOCALAPPDATA%\OrbsHacker\sessions\<session_id>\`. Added persistent **PID & artifact manifest** (`manifest.json`) for crash/orphan reaping on startup. |
| `orbshacker/config.py` | Reads `settings.json` / `settings.py` next to repo or exe. | Default constants and API endpoint definitions. | Moved user preferences, favorites, timer duration, and optional BYO API keys to `%APPDATA%\OrbsHacker\config.json` so repo files are never mutated. |
| `orbshacker/updater.py` | Silently checks GitHub Releases on frozen startup, downloads `.exe`, renames running binary to `.old`, and restarts. | `_sha256()` helper and `packaging.version` comparison. | **Removed automatic binary self-replacement on startup.** Replaced with explicit, user-initiated update check targeting this fork's release channel with mandatory **SHA-256 checksum verification**. |
| `orbshacker/ui.py` & `main.py` | Colored ANSI terminal menu (modes 1–5). | CLI package remains importable for headless/diagnostic use if needed. | Replaced primary UX with a **Discord Quest-inspired desktop GUI** featuring one-click `Run`/`Stop`, instant search, cover art caching, preflight checks, and a collapsible Advanced/Override drawer. |

## 2. New Modules Added in This Fork

- `orbshacker/core/config_store.py` — `%APPDATA%\OrbsHacker\config.json` persistence (favorites, settings, BYO API keys).
- `orbshacker/core/manifest.py` — Atomic PID & artifact manifest (`%LOCALAPPDATA%\OrbsHacker\sessions\manifest.json`) with startup orphan reaping.
- `orbshacker/core/runner.py` — Disposable session stub builder, scoped path validation, process launch/stop, and timer tracking.
- `orbshacker/core/preflight.py` — Discord process detection, Steam path verification, and dry-run diagnostics.
- `orbshacker/core/thumbnails.py` — Multi-source thumbnail pipeline (Discord CDN → optional SteamGridDB → optional IGDB/Twitch → local SVG placeholder) with `%LOCALAPPDATA%\OrbsHacker\thumbs\` disk cache (TTL + ETag).
- `orbshacker/core/engine.py` — Unified facade (`OrbsHackerEngine`) connecting DB, runner, manifest, thumbnails, preflight, and config.
- `orbshacker/gui/` — Local HTTP+JSON bridge + Discord Quest-inspired desktop UI (WebView2 / Edge App / Browser).
