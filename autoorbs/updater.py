"""
updater.py – Opt-in release check for this fork with SHA-256 verification.

Audited & hardened:
- Removed silent/automatic self-replacing binary downloads on startup.
- Targets only the configured fork repository.
- Verifies SHA-256 checksums against a release checksums file before trusting any asset.
"""

from __future__ import annotations

import hashlib
import requests
from pathlib import Path
from typing import Any, TypedDict
from packaging.version import Version, InvalidVersion

from . import config


class ReleaseAsset(TypedDict):
    name: str
    browser_download_url: str


class GitHubRelease(TypedDict, total=False):
    tag_name: str
    html_url: str
    assets: list[ReleaseAsset]


def _parse_version(tag: str) -> Version:
    """Parse a version tag like 'v2.1.0' or '2.1.0' into a Version object."""
    return Version(tag.lstrip("v"))


def _sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_checksums_text(text: str) -> dict[str, str]:
    """Parse a standard SHA256SUMS / checksums.txt file into {filename: hex_digest}."""
    mapping: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            digest = parts[0].lower()
            filename = parts[-1].lstrip("*")
            if len(digest) == 64:
                mapping[filename] = digest
    return mapping


def verify_asset_checksum(file_path: Path, expected_sha256: str) -> bool:
    """Return True if *file_path* matches *expected_sha256* (case-insensitive)."""
    if not file_path.exists() or not expected_sha256:
        return False
    return _sha256(file_path).lower() == expected_sha256.strip().lower()


def check_for_updates(
    repo_owner: str | None = None,
    repo_name: str | None = None,
) -> dict[str, Any]:
    """Check the fork's GitHub Releases for a newer version without replacing files."""
    owner = repo_owner or config.GITHUB_REPO_OWNER
    name = repo_name or config.GITHUB_REPO_NAME
    url = f"https://api.github.com/repos/{owner}/{name}/releases/latest"
    try:
        resp = requests.get(url, timeout=config.REQUEST_TIMEOUT)
        resp.raise_for_status()
        release: GitHubRelease = resp.json()
    except Exception as exc:
        return {"ok": False, "update_available": False, "error": str(exc)}

    tag = release.get("tag_name", "")
    try:
        remote_version = _parse_version(tag)
        local_version = _parse_version(config.VERSION)
    except InvalidVersion:
        return {"ok": False, "update_available": False, "error": f"Invalid version tag: {tag}"}

    assets = release.get("assets", [])
    checksum_asset = next(
        (a for a in assets if "sha256" in a.get("name", "").lower() or "checksum" in a.get("name", "").lower()),
        None,
    )
    return {
        "ok": True,
        "current_version": config.VERSION,
        "latest_version": str(remote_version),
        "update_available": remote_version > local_version,
        "release_url": release.get("html_url") or f"https://github.com/{owner}/{name}/releases/latest",
        "has_checksums": checksum_asset is not None,
    }


def auto_update() -> None:
    """Deprecated no-op: silent binary self-replacement was removed for security."""
    return None
