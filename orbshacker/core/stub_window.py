"""
stub_window.py – Minimal Win32 GUI window + message loop for fake game stubs.

Discord's game detector on Windows inspects running processes and top-level
windows. A completely windowless console/background process can be ignored,
so the stub creates a 1x1 off-screen WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE window
that satisfies IsWindowVisible/EnumWindows without stealing focus or appearing
in the taskbar or Alt-Tab.
"""

from __future__ import annotations

import ctypes
import sys
import time


def run_stub_loop(duration_seconds: int, title: str = "Game") -> None:
    """Keep the stub process alive for *duration_seconds* with a Win32 message loop."""
    duration = max(1, int(duration_seconds))
    end_time = time.monotonic() + duration

    if sys.platform != "win32":
        while time.monotonic() < end_time:
            time.sleep(min(1.0, max(0.05, end_time - time.monotonic())))
        return

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.CreateWindowExW.restype = wintypes.HWND

    WS_POPUP = 0x80000000
    WS_VISIBLE = 0x10000000
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000
    PM_REMOVE = 0x0001
    WM_QUIT = 0x0012

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    def _wnd_proc(hwnd, msg, wparam, lparam):
        if msg == 0x0002:  # WM_DESTROY
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    wndproc_cb = WNDPROC(_wnd_proc)
    hinstance = kernel32.GetModuleHandleW(None)
    class_name = "OrbsHackerStubWindow"

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = wndproc_cb
    wc.hInstance = hinstance
    wc.lpszClassName = class_name
    user32.RegisterClassExW(ctypes.byref(wc))

    hwnd = user32.CreateWindowExW(
        WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        class_name,
        title,
        WS_POPUP | WS_VISIBLE,
        -32000,
        -32000,
        1,
        1,
        None,
        None,
        hinstance,
        None,
    )

    msg = wintypes.MSG()
    try:
        while time.monotonic() < end_time:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                if msg.message == WM_QUIT:
                    return
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.2)
    finally:
        if hwnd:
            user32.DestroyWindow(hwnd)
