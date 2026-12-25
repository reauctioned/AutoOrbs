"""
preflight.py – Preflight environment checks (Discord running, Steam path, writable dirs).
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import TypedDict

from ..steam import get_steam_path
from .config_store import get_appdata_dir, get_localappdata_dir

DISCORD_PROCESS_NAMES = {
    "discord.exe",
    "discordptb.exe",
    "discordcanary.exe",
    "discorddevelopment.exe",
}


class PreflightCheck(TypedDict):
    id: str
    label: str
    status: str  # "ok" | "warn" | "error"
    detail: str


class PreflightReport(TypedDict):
    ready: bool
    discord_running: bool
    discord_processes: list[str]
    steam_path: str | None
    checks: list[PreflightCheck]


def _list_windows_process_names() -> set[str]:
    """Enumerate running process executable names on Windows via Win32 Toolhelp32."""
    if sys.platform != "win32":
        return set()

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

    names: set[str] = set()
    kernel32 = ctypes.windll.kernel32
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        return names

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                if entry.szExeFile:
                    names.add(entry.szExeFile.lower())
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)

    return names


def detect_discord_processes() -> list[str]:
    """Return list of running Discord client process names."""
    running = _list_windows_process_names()
    return sorted(p for p in running if p in DISCORD_PROCESS_NAMES)


def run_preflight(
    sessions_root: Path | None = None,
    appdata_dir: Path | None = None,
) -> PreflightReport:
    """Run non-destructive preflight diagnostics."""
    checks: list[PreflightCheck] = []

    discord_procs = detect_discord_processes()
    discord_running = len(discord_procs) > 0
    checks.append({
        "id": "discord",
        "label": "Discord Client",
        "status": "ok" if discord_running else "warn",
        "detail": (
            f"Running ({', '.join(discord_procs)})"
            if discord_running
            else "Discord is not detected in running processes. Launch Discord and accept the Quest first."
        ),
    })

    steam_path = get_steam_path()
    checks.append({
        "id": "steam",
        "label": "Steam Installation",
        "status": "ok" if (steam_path and steam_path.exists()) else "warn",
        "detail": (
            f"Detected at {steam_path}"
            if (steam_path and steam_path.exists())
            else "Steam not detected (only needed for Steam-verified Quests)."
        ),
    })

    s_root = sessions_root or (get_localappdata_dir() / "sessions")
    c_root = appdata_dir or get_appdata_dir()
    writable = True
    try:
        s_root.mkdir(parents=True, exist_ok=True)
        c_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        writable = False
        checks.append({
            "id": "storage",
            "label": "AppData Storage",
            "status": "error",
            "detail": f"Cannot write to AppData directories: {exc}",
        })

    if writable:
        checks.append({
            "id": "storage",
            "label": "AppData Storage",
            "status": "ok",
            "detail": f"Sessions: {s_root}",
        })

    return {
        "ready": writable,
        "discord_running": discord_running,
        "discord_processes": discord_procs,
        "steam_path": str(steam_path) if steam_path else None,
        "checks": checks,
    }
