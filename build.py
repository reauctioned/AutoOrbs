#!/usr/bin/env python3
"""
build.py – Automates compiling autoorbs.

This script:
1. Resolves the latest version from git tags.
2. Writes the version to autoorbs/_version.py.
3. Invokes PyInstaller with the proper parameters to build a single executable.
"""

import os
import sys
import subprocess
from pathlib import Path


def get_git_version() -> str:
    """Retrieve the latest tag from Git, falling back to '0.0.0'."""
    try:
        res = subprocess.run(
            ["git", "describe", "--tags", "--abbrev=0", "--match", "v*"],
            capture_output=True,
            text=True,
            check=True,
        )
        tag = res.stdout.strip()
        if tag:
            return tag.lstrip("v")
    except Exception:
        pass
    return "0.0.0"


def main():
    # 1. Resolve version
    version = get_git_version()
    print(f"[*] Resolving version from Git: {version}")

    # 2. Write to autoorbs/_version.py
    version_file = Path("autoorbs") / "_version.py"
    print(f"[*] Baking version into: {version_file}")
    version_file.write_text(f'VERSION = "{version}"\n', encoding="utf-8")

    # 3. Build command line using current Python interpreter's PyInstaller module
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--name",
        "AutoOrbs",
        "--noconsole",
        "--icon",
        "autoorbs/gui/static/orb-icon.ico",
        "--add-data",
        "settings.py;.",
        "--add-data",
        "autoorbs/gui/static;autoorbs/gui/static",
        "--collect-all",
        "autoorbs",
        "autoorbs.py",
    ]

    print(f"[*] Executing PyInstaller command:\n    {' '.join(cmd)}")
    try:
        subprocess.run(cmd, check=True)
        print("\n[OK] Build completed successfully! Check the 'dist' directory.")
    except subprocess.CalledProcessError as e:
        print(f"\n[ERROR] PyInstaller execution failed with exit code: {e.returncode}")
        sys.exit(e.returncode)


if __name__ == "__main__":
    main()
