"""Tests for the decoupled core engine, manifest reaper, thumbnail cache, and GUI server."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from autoorbs.core.config_store import ConfigStore
from autoorbs.core.engine import AutoOrbsEngine
from autoorbs.core.manifest import ManifestStore, is_pid_alive, terminate_pid
from autoorbs.core.runner import SessionRunner
from autoorbs.core.thumbnails import (
    ThumbnailService,
    build_discord_image_urls,
    generate_placeholder_svg,
)
from autoorbs.discord_db import DiscordGamesDB
from autoorbs.gui.server import GuiServer
from autoorbs.path_utils import validate_scoped_path
from autoorbs.updater import parse_checksums_text, verify_asset_checksum


class TestValidateScopedPath:
    def test_allows_child_path(self, tmp_path: Path):
        target = validate_scoped_path(tmp_path / "abc" / "game.exe", tmp_path)
        assert target == (tmp_path / "abc" / "game.exe").resolve()

    def test_rejects_traversal(self, tmp_path: Path):
        with pytest.raises(ValueError):
            validate_scoped_path(tmp_path / ".." / "outside.exe", tmp_path)

    def test_rejects_root_itself(self, tmp_path: Path):
        with pytest.raises(ValueError):
            validate_scoped_path(tmp_path, tmp_path)


class TestConfigStore:
    def test_persists_favorites_and_redacts_secrets(self, tmp_path: Path):
        cfg_path = tmp_path / "config.json"
        store = ConfigStore(config_path=cfg_path)
        store.toggle_favorite("12345")
        store.update({"steamgriddb_api_key": "super_secret_key_9876", "timer_minutes": 25})

        redacted = store.get_all(redact_secrets=True)
        assert redacted["steamgriddb_api_key"].startswith("••••")
        assert "super_secret" not in redacted["steamgriddb_api_key"]
        assert redacted["steamgriddb_api_key_configured"] is True

        # Sending back masked value must not clobber real key
        store.update({"steamgriddb_api_key": redacted["steamgriddb_api_key"]})
        reloaded = ConfigStore(config_path=cfg_path)
        assert reloaded.get("steamgriddb_api_key") == "super_secret_key_9876"
        assert reloaded.get("favorites") == ["12345"]
        assert reloaded.get("timer_minutes") == 25


class TestManifestReaper:
    def test_reaps_dead_pid_and_ignores_unscoped_files(self, tmp_path: Path):
        sessions_root = tmp_path / "sessions"
        sess_dir = sessions_root / "s1"
        sess_dir.mkdir(parents=True)
        created_file = sess_dir / "Game.exe"
        created_file.write_bytes(b"stub")

        outside_file = tmp_path / "real_game.exe"
        outside_file.write_bytes(b"keep")

        manifest = ManifestStore(sessions_root=sessions_root)
        manifest.add_session({
            "session_id": "s1",
            "game_id": "g1",
            "game_name": "Game",
            "exe_name": "Game.exe",
            "pid": 999999,
            "exe_path": str(created_file),
            "session_dir": str(sess_dir),
            "created_files": [str(created_file), str(outside_file)],
            "created_dirs": [str(sess_dir)],
            "steam_manifest_path": None,
            "started_at": 1000.0,
            "duration_seconds": 900,
        })

        report = manifest.reap_orphans(pid_alive_fn=lambda _pid: False)
        assert report["reaped"] == ["s1"]
        assert not created_file.exists()
        assert not sess_dir.exists()
        assert outside_file.exists()
        assert any("Skipped unscoped file" in err for err in report["errors"])


class TestSessionRunner:
    def test_dry_run_does_not_create_files(self, tmp_path: Path):
        runner = SessionRunner(sessions_root=tmp_path / "sessions")
        res = runner.prepare_and_launch(
            game_id="100",
            game_name="Test Game",
            relative_exe="Win64/TestGame.exe",
            duration_minutes=15,
            dry_run=True,
        )
        assert res["dry_run"] is True
        assert res["target_exe"].endswith("TestGame.exe")
        assert not Path(res["target_exe"]).exists()

    def test_launch_and_stop_lifecycle(self, tmp_path: Path):
        runner = SessionRunner(sessions_root=tmp_path / "sessions")
        res = runner.prepare_and_launch(
            game_id="101",
            game_name="Lifecycle Game",
            relative_exe="Sub/FakeGame.exe",
            duration_minutes=1,
            dry_run=False,
        )
        sid = res["session_id"]
        assert res["pid"] > 0
        assert Path(res["exe_path"]).exists()

        active = runner.list_sessions()
        assert len(active) == 1
        assert active[0]["session_id"] == sid

        stopped = runner.stop_session(sid)
        assert stopped["stopped"] is True
        assert not Path(res["exe_path"]).exists()
        assert runner.list_sessions() == []

    def test_terminate_pid_kills_process_tree(self, tmp_path: Path):
        import subprocess
        import sys
        import time

        pid_file = tmp_path / "child.pid"
        code = (
            "import subprocess, sys, time; "
            f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], "
            "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); "
            f"open(r'{pid_file}', 'w').write(str(c.pid)); "
            "time.sleep(30)"
        )
        parent = subprocess.Popen(
            [sys.executable, "-c", code],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.time() + 5
            while not pid_file.exists() and time.time() < deadline:
                time.sleep(0.05)
            child_pid = int(pid_file.read_text().strip())
            time.sleep(0.2)
            assert is_pid_alive(parent.pid)
            assert is_pid_alive(child_pid)

            assert terminate_pid(parent.pid) is True
            assert not is_pid_alive(parent.pid)
            assert not is_pid_alive(child_pid)
        finally:
            if is_pid_alive(parent.pid):
                parent.kill()


class TestThumbnails:
    def test_discord_urls_and_placeholder(self):
        urls = build_discord_image_urls({
            "id": "42",
            "cover_image": "cov1",
            "icon": "ico1",
        })
        assert len(urls) == 2
        assert "app-assets/42/cov1.png" in urls[0]
        assert "app-icons/42/ico1.png" in urls[1]

        svg = generate_placeholder_svg("Valorant", "42")
        assert b"<svg" in svg
        assert b"Valorant" in svg
        assert b"orbBg" in svg

    def test_disk_cache_ttl_and_etag(self, tmp_path: Path):
        svc = ThumbnailService(cache_dir=tmp_path / "thumbs", ttl_seconds=3600)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"\x89PNG\r\n\x1a\nFAKEPNG"
        mock_resp.headers = {"Content-Type": "image/png", "ETag": '"abc123"'}

        game = {"id": "777", "name": "Cached Game", "icon": "myicon"}
        with patch("autoorbs.core.thumbnails.requests.get", return_value=mock_resp) as m_get:
            data1, ct1, src1 = svc.get_thumbnail(game)
            assert data1 == b"\x89PNG\r\n\x1a\nFAKEPNG"
            assert ct1 == "image/png"
            assert src1 == "discord"
            assert m_get.call_count == 1

            # Second call within TTL must hit disk cache without network
            data2, _, _ = svc.get_thumbnail(game)
            assert data2 == data1
            assert m_get.call_count == 1


class TestUpdaterChecksums:
    def test_parse_and_verify_sha256(self, tmp_path: Path):
        f = tmp_path / "release.exe"
        f.write_bytes(b"autoorbs-binary")
        from autoorbs.updater import _sha256
        digest = _sha256(f)

        checksums = parse_checksums_text(f"{digest}  release.exe\n")
        assert checksums["release.exe"] == digest
        assert verify_asset_checksum(f, digest) is True
        assert verify_asset_checksum(f, "0" * 64) is False


class TestQuestsFeed:
    def test_filters_active_desktop_quests_and_dedupes_regions(self):
        from datetime import datetime, timezone
        from autoorbs.core.quests_feed import parse_active_desktop_quests
        now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        raw = [
            {
                "id": "q_expired",
                "config": {
                    "expires_at": "2026-12-20T00:00:00+00:00",
                    "application": {"id": "1", "name": "Old Game"},
                    "task_config_v2": {"tasks": {"PLAY_ON_DESKTOP": {"target": 900}}},
                },
            },
            {
                "id": "q_video",
                "config": {
                    "expires_at": "2026-12-31T00:00:00+00:00",
                    "application": {"id": "2", "name": "Video Only"},
                    "task_config_v2": {"tasks": {"WATCH_VIDEO": {"target": 30}}},
                },
            },
            {
                "id": "q_live_us",
                "config": {
                    "expires_at": "2026-12-30T00:00:00+00:00",
                    "application": {"id": "3", "name": "Petite Planet"},
                    "messages": {"quest_name": "Petite Planet Winter Quest"},
                    "task_config_v2": {"tasks": {"PLAY_ON_DESKTOP": {"target": 900}}},
                },
            },
            {
                "id": "q_live_eu",
                "config": {
                    "expires_at": "2026-12-30T00:00:00+00:00",
                    "application": {"id": "3", "name": "Petite Planet"},
                    "messages": {"quest_name": "Petite Planet Winter Quest"},
                    "task_config_v2": {"tasks": {"PLAY_ON_DESKTOP": {"target": 900}}},
                },
            },
        ]
        regions_payload = {
            "quests": [
                {"id": "q_live_us", "is_global": False, "regions": {"include": ["US"], "exclude": []}},
                {"id": "q_live_eu", "is_global": False, "regions": {"include": ["DE"], "exclude": []}},
            ]
        }
        parsed = parse_active_desktop_quests(raw, regions_payload=regions_payload, now=now)
        assert len(parsed) == 1
        assert parsed[0]["app_name"] == "Petite Planet"
        assert parsed[0]["quest_name"] == "Petite Planet Winter Quest"
        assert parsed[0]["expires_label"].startswith("Ends ")
        assert parsed[0]["regions"] == ["DE", "US"]
        assert parsed[0]["region_label"] == "DE, US"

    def test_global_except_region_label(self):
        from datetime import datetime, timezone
        from autoorbs.core.quests_feed import parse_active_desktop_quests
        now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        raw = [{
            "id": "q_ex",
            "config": {
                "expires_at": "2026-12-30T00:00:00+00:00",
                "application": {"id": "9", "name": "Global Game"},
                "task_config_v2": {"tasks": {"PLAY_ON_DESKTOP": {"target": 900}}},
            },
        }]
        regions_payload = {
            "quests": [
                {"id": "q_ex", "is_global": True, "regions": {"include": [], "exclude": ["RU", "BY"]}},
            ]
        }
        parsed = parse_active_desktop_quests(raw, regions_payload=regions_payload, now=now)
        assert parsed[0]["region_label"] == "GLOBAL EXCEPT BY, RU"
        assert parsed[0]["excluded_regions"] == ["BY", "RU"]


class TestGuiServer:
    def test_bootstrap_search_and_token_guard(self, tmp_path: Path):
        fake_db = DiscordGamesDB.__new__(DiscordGamesDB)
        fake_db._quiet = True
        fake_db.source = "MockDB"
        fake_db.games = [
            {
                "id": "10",
                "name": "Fortnite",
                "aliases": ["FN"],
                "executables": [{"os": "win32", "name": "FortniteClient-Win64-Shipping.exe"}],
            }
        ]
        engine = AutoOrbsEngine(
            config_store=ConfigStore(config_path=tmp_path / "cfg.json"),
            sessions_root=tmp_path / "sessions",
            thumbs_dir=tmp_path / "thumbs",
            db=fake_db,
        )
        server = GuiServer(engine=engine)
        base_url = server.start()
        try:
            with urllib.request.urlopen(f"{base_url}api/bootstrap") as r:
                boot = json.loads(r.read().decode("utf-8"))
                assert boot["db_loaded"] is True
                assert boot["db_count"] == 1

            with urllib.request.urlopen(f"{base_url}api/search?q=fn") as r:
                sr = json.loads(r.read().decode("utf-8"))
                assert len(sr["results"]) == 1
                assert sr["results"][0]["effective_exe"] == "FortniteClient-Win64-Shipping.exe"

            # Verify curated extra game (Petite Planet) merges cleanly
            fake_db._merge_curated_games()
            engine._index_games()
            with urllib.request.urlopen(f"{base_url}api/search?q=petit") as r:
                sr2 = json.loads(r.read().decode("utf-8"))
                assert any(g["effective_exe"] == "Win64/petitplanet.exe" for g in sr2["results"])

            # POST without token must return 403
            req = urllib.request.Request(
                f"{base_url}api/favorite",
                data=json.dumps({"game_id": "10"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(req)
            assert exc.value.code == 403

            # POST with token succeeds
            req_ok = urllib.request.Request(
                f"{base_url}api/favorite",
                data=json.dumps({"game_id": "10"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-AutoOrbs-Token": server.token,
                },
                method="POST",
            )
            with urllib.request.urlopen(req_ok) as r:
                fav_res = json.loads(r.read().decode("utf-8"))
                assert fav_res["favorites"] == ["10"]
        finally:
            server.stop()
