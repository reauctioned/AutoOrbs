"""
manifest.py – Atomic PID & artifact manifest for crash-safe orphan reaping.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, TypedDict

from ..path_utils import validate_scoped_path
from .config_store import get_localappdata_dir


class SessionRecord(TypedDict):
    session_id: str
    game_id: str
    game_name: str
    exe_name: str
    pid: int
    exe_path: str
    session_dir: str
    created_files: list[str]
    created_dirs: list[str]
    steam_manifest_path: str | None
    started_at: float
    duration_seconds: int


def is_pid_alive(pid: int) -> bool:
    """Return True if a process with *pid* is currently running."""
    if not pid or pid <= 0:
        return False

    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _get_child_pids_windows(root_pid: int) -> list[int]:
    """Return all descendant PIDs of *root_pid* (children-first order) on Windows."""
    if sys.platform != "win32":
        return []

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_ulong),
            ("cntUsage", ctypes.c_ulong),
            ("th32ProcessID", ctypes.c_ulong),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", ctypes.c_ulong),
            ("cntThreads", ctypes.c_ulong),
            ("th32ParentProcessID", ctypes.c_ulong),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.c_ulong),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    children_map: dict[int, list[int]] = {}
    kernel32 = ctypes.windll.kernel32
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        return []

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                children_map.setdefault(int(entry.th32ParentProcessID), []).append(
                    int(entry.th32ProcessID)
                )
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)

    # BFS to collect descendants, then reverse so deepest children are terminated first
    descendants: list[int] = []
    queue = [int(root_pid)]
    visited = {int(root_pid)}
    while queue:
        cur = queue.pop(0)
        for child in children_map.get(cur, []):
            if child not in visited:
                visited.add(child)
                descendants.append(child)
                queue.append(child)
    descendants.reverse()
    return descendants


def _terminate_single_pid_windows(pid: int, wait_seconds: float = 1.0) -> bool:
    if not is_pid_alive(pid):
        return True
    PROCESS_TERMINATE = 0x0001
    SYNCHRONIZE = 0x00100000
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_TERMINATE | SYNCHRONIZE, False, int(pid)
    )
    if not handle:
        return not is_pid_alive(pid)
    try:
        ctypes.windll.kernel32.TerminateProcess(handle, 1)
        ctypes.windll.kernel32.WaitForSingleObject(handle, int(wait_seconds * 1000))
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)
    return not is_pid_alive(pid)


def terminate_pid(pid: int, wait_seconds: float = 1.5) -> bool:
    """Terminate a process and its descendant process tree (e.g. PyInstaller --onefile children)."""
    if not pid or pid <= 0:
        return True

    if sys.platform == "win32":
        descendants = _get_child_pids_windows(pid)
        for child_pid in descendants:
            _terminate_single_pid_windows(child_pid, wait_seconds=0.5)
        ok = _terminate_single_pid_windows(pid, wait_seconds=wait_seconds)
        # Re-check any late-spawned children
        for child_pid in _get_child_pids_windows(pid):
            _terminate_single_pid_windows(child_pid, wait_seconds=0.5)
        return ok and not is_pid_alive(pid)
    else:
        import signal
        try:
            os.kill(pid, signal.SIGTERM)
            deadline = time.time() + wait_seconds
            while time.time() < deadline:
                if not is_pid_alive(pid):
                    return True
                time.sleep(0.1)
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        return not is_pid_alive(pid)


class ManifestStore:
    """Persists active session PIDs & created artifact paths in manifest.json."""

    def __init__(
        self,
        manifest_path: Path | None = None,
        sessions_root: Path | None = None,
    ):
        base = get_localappdata_dir() / "sessions"
        self.sessions_root = Path(sessions_root) if sessions_root else base
        self.path = Path(manifest_path) if manifest_path else self.sessions_root / "manifest.json"

    def load(self) -> list[SessionRecord]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []

    def _save(self, records: list[SessionRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(records, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.path.parent), prefix=".manifest_", suffix=".tmp"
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

    def add_session(self, record: SessionRecord) -> None:
        records = [r for r in self.load() if r.get("session_id") != record["session_id"]]
        records.append(record)
        self._save(records)

    def remove_session(self, session_id: str) -> SessionRecord | None:
        records = self.load()
        removed = None
        kept: list[SessionRecord] = []
        for rec in records:
            if rec.get("session_id") == session_id:
                removed = rec
            else:
                kept.append(rec)
        if removed is not None:
            self._save(kept)
        return removed

    def get_session(self, session_id: str) -> SessionRecord | None:
        for rec in self.load():
            if rec.get("session_id") == session_id:
                return rec
        return None

    def cleanup_artifacts(
        self,
        record: SessionRecord,
        extra_allowed_roots: list[Path] | None = None,
    ) -> list[str]:
        """Safely remove only files/empty dirs created for *record* within allowed roots."""
        errors: list[str] = []
        allowed_roots = [self.sessions_root]
        if extra_allowed_roots:
            allowed_roots.extend(extra_allowed_roots)

        def _is_allowed(p: Path) -> bool:
            for root in allowed_roots:
                try:
                    validate_scoped_path(p, root)
                    return True
                except ValueError:
                    continue
            return False

        # 1. Remove created files
        for f_str in record.get("created_files", []):
            fp = Path(f_str)
            if not fp.exists():
                continue
            if not _is_allowed(fp):
                errors.append(f"Skipped unscoped file: {fp}")
                continue
            for _ in range(5):
                try:
                    fp.unlink()
                    break
                except OSError:
                    time.sleep(0.15)
            if fp.exists():
                errors.append(f"Could not delete locked file: {fp}")

        # 2. Remove Steam appmanifest if tracked (only appmanifest_*.acf files)
        acf_str = record.get("steam_manifest_path")
        if acf_str:
            acf_path = Path(acf_str)
            if (
                acf_path.exists()
                and acf_path.name.startswith("appmanifest_")
                and acf_path.suffix == ".acf"
            ):
                try:
                    acf_path.unlink()
                except OSError as exc:
                    errors.append(f"Could not delete manifest {acf_path}: {exc}")

        # 3. Remove empty created directories (deepest first)
        dirs = sorted(
            (Path(d) for d in record.get("created_dirs", [])),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for dp in dirs:
            if not dp.exists() or not _is_allowed(dp):
                continue
            try:
                if not any(dp.iterdir()):
                    dp.rmdir()
            except OSError:
                pass

        return errors

    def reap_orphans(
        self,
        pid_alive_fn: Callable[[int], bool] = is_pid_alive,
        kill_stale: bool = False,
        extra_allowed_roots: list[Path] | None = None,
    ) -> dict[str, list]:
        """Reap dead or stale sessions persisted from previous runs."""
        records = self.load()
        kept: list[SessionRecord] = []
        reaped: list[str] = []
        errors: list[str] = []

        for rec in records:
            pid = int(rec.get("pid", 0))
            alive = pid_alive_fn(pid)
            if alive and kill_stale:
                terminate_pid(pid)
                alive = pid_alive_fn(pid)

            if not alive:
                errs = self.cleanup_artifacts(rec, extra_allowed_roots=extra_allowed_roots)
                errors.extend(errs)
                reaped.append(rec.get("session_id", ""))
            else:
                kept.append(rec)

        if reaped:
            self._save(kept)

        return {"reaped": reaped, "active": kept, "errors": errors}
