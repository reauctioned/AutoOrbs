"""
Custom exceptions for autoorbs.

Keep it small — one base class + a few specific ones.
"""


class AutoOrbsError(Exception):
    """Base error for all autoorbs errors."""


class NetworkError(AutoOrbsError):
    """An API / HTTP call failed."""


class SteamNotFoundError(AutoOrbsError):
    """Steam installation could not be located."""


class DatabaseLoadError(AutoOrbsError):
    """Failed to load the games database from any source."""
