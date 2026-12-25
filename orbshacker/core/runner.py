"""
runner.py – Disposable stub session runner with strict path scoping and PID tracking.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from ..path_utils import sanitize_relative_path, validate_scoped_path
from .config_store import get_localappdata_dir
from .manifest import ManifestStore, SessionRecord, is_pid_alive, terminate_pid

logger = logging.getLogger("orbshacker.runner")

# Minimal stub script for source mode: creates a 1x1 off-screen Win32 tool window
# and pumps a message loop so Discord's process/window scanner detects it cleanly
# without stealing focus or cluttering the desktop.
_HEADLESS_STUB_CODE = '''\
import ctypes
import sys
import time

duration = int(sys.argv[1]) if len(sys.argv) > 1 else 900
title = sys.argv[2] if len(sys.argv) > 2 else "Game"
end_time = time.monotonic() + max(1, duration)

if sys.platform == "win32":
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.restype = wintypes.HWND
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    def _wp(hwnd, msg, wp, lp):
        if msg == 0x0002:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    cb = WNDPROC(_wp)
    hi = kernel32.GetModuleHandleW(None)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
        ]

    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = cb
    wc.hInstance = hi
    wc.lpszClassName = "OrbsHackerStubWindow"
    user32.RegisterClassExW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0x08000080, wc.lpszClassName, title, 0x90000000, -32000, -32000, 1, 1, None, None, hi, None)
    msg = wintypes.MSG()
    try:
        while time.monotonic() < end_time:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0012:
                    sys.exit(0)
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.2)
    finally:
        if hwnd:
            user32.DestroyWindow(hwnd)
else:
    while time.monotonic() < end_time:
        time.sleep(min(1.0, max(0.05, end_time - time.monotonic())))
'''


def _is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def find_stub_binary() -> tuple[Path, str]:
    """Return (binary_path, mode) where mode is 'stub_exe', 'frozen', or 'pythonw'."""
    repo_root = Path(__file__).resolve().parents[2]
    prebuilt_stub = repo_root / "assets" / "stub.exe"
    if prebuilt_stub.exists():
        return prebuilt_stub, "stub_exe"

    if _is_frozen():
        return Path(sys.executable), "frozen"

    base_dir = Path(sys.base_prefix)
    for candidate in (
        base_dir / "pythonw.exe",
        base_dir / "python.exe",
        Path(sys.executable).parent / "pythonw.exe",
    ):
        if candidate.exists():
            return candidate, "pythonw"
    return Path(sys.executable), "pythonw"


class SessionRunner:
    """Prepares disposable session copies, launches them, and tracks PIDs."""

    def __init__(
        self,
        sessions_root: Path | None = None,
        manifest: ManifestStore | None = None,
    ):
        self.sessions_root = (
            Path(sessions_root)
            if sessions_root
            else get_localappdata_dir() / "sessions"
        )
        self.manifest = manifest or ManifestStore(sessions_root=self.sessions_root)

    def prepare_and_launch(
        self,
        game_id: str,
        game_name: str,
        relative_exe: str,
        duration_minutes: int = 15,
        steam_common_dir: Path | None = None,
        steam_manifest_path: Path | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Prepare a disposable session binary and launch it (or simulate in dry_run)."""
        clean_exe = sanitize_relative_path(relative_exe)
        if not clean_exe.lower().endswith(".exe"):
            clean_exe += ".exe"

        session_id = uuid.uuid4().hex[:12]
        duration_seconds = max(60, int(duration_minutes) * 60)

        if steam_common_dir is not None:
            allowed_root = Path(steam_common_dir).resolve()
            session_dir = allowed_root
            target_exe = validate_scoped_path(
                allowed_root / clean_exe.replace("/", os.sep), allowed_root
            )
            # Safety guard: never overwrite an existing real game executable!
            if target_exe.exists():
                raise FileExistsError(
                    f"Refusing to overwrite existing executable at '{target_exe}'. "
                    "A real game install may already exist there."
                )
        else:
            self.sessions_root.mkdir(parents=True, exist_ok=True)
            session_dir = validate_scoped_path(
                self.sessions_root / session_id, self.sessions_root
            )
            target_exe = validate_scoped_path(
                session_dir / clean_exe.replace("/", os.sep), session_dir
            )

        stub_bin, stub_mode = find_stub_binary()

        if dry_run:
            return {
                "dry_run": True,
                "session_id": session_id,
                "game_id": game_id,
                "game_name": game_name,
                "exe_name": clean_exe,
                "target_exe": str(target_exe),
                "session_dir": str(session_dir),
                "stub_binary": str(stub_bin),
                "stub_mode": stub_mode,
                "steam_manifest_path": str(steam_manifest_path) if steam_manifest_path else None,
                "duration_seconds": duration_seconds,
            }

        created_files: list[str] = []
        created_dirs: list[str] = []

        # Track newly created directories so cleanup only removes what we created
        root_res = (
            Path(steam_common_dir).resolve()
            if steam_common_dir is not None
            else self.sessions_root.resolve()
        )
        dirs_to_create: list[Path] = []
        cur = target_exe.parent
        while cur.resolve() != root_res and cur != cur.parent:
            if not cur.exists():
                dirs_to_create.append(cur)
            cur = cur.parent

        target_exe.parent.mkdir(parents=True, exist_ok=True)
        for d in dirs_to_create:
            created_dirs.append(str(d))

        shutil.copy2(stub_bin, target_exe)
        created_files.append(str(target_exe))

        if stub_mode == "pythonw":
            stub_script = target_exe.parent / f"_stub_{session_id}.py"
            stub_script.write_text(_HEADLESS_STUB_CODE, encoding="utf-8")
            created_files.append(str(stub_script))
            args = [str(target_exe), str(stub_script), str(duration_seconds), game_name]
            env = os.environ.copy()
            base_prefix = Path(sys.base_prefix)
            env["PYTHONHOME"] = str(base_prefix)
            env["PATH"] = os.pathsep.join(
                p for p in (str(base_prefix), env.get("PATH", "")) if p
            )
        elif stub_mode == "frozen":
            args = [str(target_exe), "--stub-mode", str(duration_seconds), game_name]
            env = None
        else:
            args = [str(target_exe), str(duration_seconds), game_name]
            env = None

        if sys.platform == "win32":
            DETACHED_PROCESS = 0x00000008
            proc = subprocess.Popen(
                args,
                env=env,
                cwd=str(target_exe.parent),
                creationflags=DETACHED_PROCESS,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
        else:
            proc = subprocess.Popen(
                args,
                env=env,
                cwd=str(target_exe.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )

        record: SessionRecord = {
            "session_id": session_id,
            "game_id": game_id,
            "game_name": game_name,
            "exe_name": clean_exe,
            "pid": proc.pid,
            "exe_path": str(target_exe),
            "session_dir": str(session_dir),
            "created_files": created_files,
            "created_dirs": created_dirs,
            "steam_manifest_path": str(steam_manifest_path) if steam_manifest_path else None,
            "started_at": time.time(),
            "duration_seconds": duration_seconds,
        }
        self.manifest.add_session(record)
        logger.info("Launched session %s (%s) pid=%s", session_id, clean_exe, proc.pid)
        return dict(record)

    def stop_session(
        self,
        session_id: str,
        extra_allowed_roots: list[Path] | None = None,
    ) -> dict[str, Any]:
        record = self.manifest.get_session(session_id)
        if not record:
            return {"stopped": False, "reason": "Session not found", "session_id": session_id}

        pid = int(record.get("pid", 0))
        terminated = terminate_pid(pid)
        errors = self.manifest.cleanup_artifacts(record, extra_allowed_roots=extra_allowed_roots)
        self.manifest.remove_session(session_id)
        return {
            "stopped": terminated,
            "session_id": session_id,
            "pid": pid,
            "errors": errors,
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        """Return active sessions with live status & elapsed/remaining seconds."""
        now = time.time()
        records = self.manifest.load()
        result: list[dict[str, Any]] = []
        dead_ids: list[str] = []

        for rec in records:
            pid = int(rec.get("pid", 0))
            alive = is_pid_alive(pid)
            if not alive:
                dead_ids.append(rec["session_id"])
                continue
            started = float(rec.get("started_at", now))
            duration = int(rec.get("duration_seconds", 900))
            elapsed = max(0, int(now - started))
            remaining = max(0, duration - elapsed)
            result.append({
                **rec,
                "alive": True,
                "elapsed_seconds": elapsed,
                "remaining_seconds": remaining,
                "progress_pct": min(100, int((elapsed / max(1, duration)) * 100)),
            })

        # Clean up any sessions whose processes naturally exited
        for sid in dead_ids:
            rec = self.manifest.get_session(sid)
            if rec:
                self.manifest.cleanup_artifacts(rec)
                self.manifest.remove_session(sid)

        return result

    def stop_all(self, extra_allowed_roots: list[Path] | None = None) -> list[dict[str, Any]]:
        results = []
        for rec in self.manifest.load():
            results.append(
                self.stop_session(rec["session_id"], extra_allowed_roots=extra_allowed_roots)
            )
        return results
