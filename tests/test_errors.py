"""Tests for errors.py – exception hierarchy."""

import pytest
from autoorbs.errors import (
    AutoOrbsError,
    NetworkError,
    SteamNotFoundError,
    DatabaseLoadError,
)


def test_network_error_is_autoorbs_error():
    assert issubclass(NetworkError, AutoOrbsError)


def test_steam_not_found_is_autoorbs_error():
    assert issubclass(SteamNotFoundError, AutoOrbsError)


def test_database_load_error_is_autoorbs_error():
    assert issubclass(DatabaseLoadError, AutoOrbsError)


def test_can_catch_all_with_base():
    with pytest.raises(AutoOrbsError):
        raise NetworkError("test")
