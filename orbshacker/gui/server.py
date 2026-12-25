"""
server.py – Local 127.0.0.1 HTTP+JSON bridge for the Discord Quest-style desktop UI.
"""

from __future__ import annotations

import json
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from ..core.engine import OrbsHackerEngine

STATIC_DIR = Path(__file__).resolve().parent / "static"

_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
}


class GuiServer:
    """Thread-safe local HTTP server backing the desktop UI."""

    def __init__(self, engine: OrbsHackerEngine | None = None):
        self.engine = engine or OrbsHackerEngine()
        self.token = secrets.token_urlsafe(24)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    def start(self) -> str:
        engine = self.engine
        token = self.token

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return  # silence stdout HTTP logs

            def _send_bytes(
                self,
                data: bytes,
                content_type: str,
                status: int = 200,
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _send_json(self, payload: Any, status: int = 200) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self._send_bytes(raw, "application/json; charset=utf-8", status=status)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                return json.loads(raw.decode("utf-8"))

            def _check_token(self) -> bool:
                provided = self.headers.get("X-OrbsHacker-Token", "")
                return secrets.compare_digest(provided, token)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                qs = parse_qs(parsed.query)

                if path == "/" or path == "/index.html":
                    html_bytes = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
                    # Inject per-session API token into the page
                    html_bytes = html_bytes.replace("__ORBSHACKER_TOKEN__", token)
                    self._send_bytes(html_bytes.encode("utf-8"), "text/html; charset=utf-8")
                    return

                if path.startswith("/static/"):
                    rel = path[len("/static/"):].lstrip("/")
                    file_path = (STATIC_DIR / rel).resolve()
                    if not file_path.is_relative_to(STATIC_DIR.resolve()) or not file_path.is_file():
                        self._send_json({"error": "Not found"}, status=404)
                        return
                    ct = _MIME_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
                    self._send_bytes(file_path.read_bytes(), ct)
                    return

                if path == "/api/bootstrap":
                    self._send_json(engine.get_bootstrap())
                    return

                if path == "/api/home":
                    self._send_json(engine.get_featured_and_favorites())
                    return

                if path == "/api/search":
                    q = qs.get("q", [""])[0]
                    limit = int(qs.get("limit", ["36"])[0] or 36)
                    self._send_json({"results": engine.search(q, limit=min(100, max(1, limit)))})
                    return

                if path == "/api/sessions":
                    self._send_json({"sessions": engine.runner.list_sessions()})
                    return

                if path == "/api/preflight":
                    from ..core.preflight import run_preflight
                    self._send_json(
                        run_preflight(
                            sessions_root=engine.runner.sessions_root,
                            appdata_dir=engine.config_store.path.parent,
                        )
                    )
                    return

                if path == "/api/steam/search":
                    q = qs.get("q", [""])[0]
                    self._send_json({"results": engine.search_steam(q) if q.strip() else []})
                    return

                if path == "/api/updates":
                    self._send_json(engine.check_updates())
                    return

                if path.startswith("/api/thumb/"):
                    game_id = unquote(path[len("/api/thumb/"):])
                    name_hint = qs.get("name", ["Game"])[0]
                    game = engine.get_game(game_id) or {"id": game_id, "name": name_hint}
                    img_bytes, content_type, source = engine.thumbnails.get_thumbnail(game)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(img_bytes)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.send_header("X-Thumb-Source", source)
                    self.end_headers()
                    self.wfile.write(img_bytes)
                    return

                self._send_json({"error": "Not found"}, status=404)

            def do_POST(self) -> None:
                if not self._check_token():
                    self._send_json({"error": "Unauthorized"}, status=403)
                    return

                parsed = urlparse(self.path)
                path = parsed.path
                try:
                    body = self._read_json()
                except Exception:
                    self._send_json({"error": "Invalid JSON body"}, status=400)
                    return

                try:
                    if path == "/api/run":
                        res = engine.run_game(
                            game_id=str(body.get("game_id", "")),
                            override_exe=body.get("override_exe"),
                            duration_minutes=body.get("duration_minutes"),
                            dry_run=bool(body.get("dry_run", False)),
                        )
                        self._send_json({"ok": True, "session": res})
                        return

                    if path == "/api/run-manual":
                        res = engine.run_manual_exe(
                            exe_name=str(body.get("exe_name", "")),
                            label=body.get("label"),
                            duration_minutes=body.get("duration_minutes"),
                            dry_run=bool(body.get("dry_run", False)),
                        )
                        self._send_json({"ok": True, "session": res})
                        return

                    if path == "/api/steam/run":
                        res = engine.run_steam_quest(
                            appid=int(body.get("appid")),
                            override_exe=body.get("override_exe"),
                            duration_minutes=body.get("duration_minutes"),
                            dry_run=bool(body.get("dry_run", False)),
                        )
                        self._send_json({"ok": True, "session": res})
                        return

                    if path == "/api/stop":
                        res = engine.stop_session(str(body.get("session_id", "")))
                        self._send_json({"ok": True, "result": res})
                        return

                    if path == "/api/stop-all":
                        res = engine.stop_all_sessions()
                        self._send_json({"ok": True, "results": res})
                        return

                    if path == "/api/favorite":
                        favs = engine.config_store.toggle_favorite(str(body.get("game_id", "")))
                        self._send_json({"ok": True, "favorites": favs})
                        return

                    if path == "/api/override":
                        overrides = engine.config_store.set_override(
                            str(body.get("game_id", "")),
                            body.get("exe_path"),
                        )
                        self._send_json({"ok": True, "custom_overrides": overrides})
                        return

                    if path == "/api/config":
                        engine.config_store.update(body)
                        self._send_json(
                            {"ok": True, "config": engine.config_store.get_all(redact_secrets=True)}
                        )
                        return

                    if path == "/api/thumbs/clear":
                        removed = engine.thumbnails.clear_cache()
                        self._send_json(
                            {
                                "ok": True,
                                "removed": removed,
                                "thumb_cache": engine.thumbnails.cache_stats(),
                            }
                        )
                        return

                    self._send_json({"error": "Not found"}, status=404)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self.port}/"

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
