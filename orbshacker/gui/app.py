"""
app.py – Desktop window launcher (pywebview if installed, else Edge/Chrome app mode).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from ..core.engine import OrbsHackerEngine
from .server import GuiServer


def _find_app_browser() -> Path | None:
    """Locate Microsoft Edge or Google Chrome on Windows for --app window mode."""
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for p in candidates:
        if p.exists():
            return p
    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def launch_gui(headless_url_only: bool = False) -> int:
    """Start the local GUI server and open the Discord Quest-inspired desktop window."""
    engine = OrbsHackerEngine()
    server = GuiServer(engine=engine)
    url = server.start()

    if headless_url_only:
        print(url, flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            server.stop()
            return 0

    try:
        # 1. Prefer pywebview if installed (true native WebView2 window)
        try:
            import webview  # type: ignore

            webview.create_window(
                "OrbsHacker — Quests",
                url,
                width=1160,
                height=780,
                min_size=(880, 600),
                background_color="#111214",
            )
            webview.start(gui="edgechromium" if sys.platform == "win32" else None)
            return 0
        except ImportError:
            pass

        # 2. Fallback: Edge / Chrome --app mode (clean frameless desktop window)
        browser = _find_app_browser()
        if browser is not None and sys.platform == "win32":
            proc = subprocess.Popen(
                [str(browser), f"--app={url}", "--window-size=1180,800"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc.wait()
            return 0

        # 3. Final fallback: system default browser
        webbrowser.open(url)
        print(f"OrbsHacker UI running at {url} (Press Ctrl+C to quit)")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        server.stop()
