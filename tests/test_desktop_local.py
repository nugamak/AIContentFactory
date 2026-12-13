"""Local desktop startup with a temporary profile, no network providers or model bundles."""
from __future__ import annotations

import shutil

import pytest
from sqlalchemy import select, update

from factory import desktop
from factory.backend.database.base import make_engine
from factory.backend.database.models import Account
from factory.backend.database.migrate import current_revision, head_revision


def test_desktop_separate_profile_first_start_and_reopen(monkeypatch, tmp_path):
    other = tmp_path / "operator"
    monkeypatch.setenv("FACTORY_DATA_DIR", str(other))
    monkeypatch.setenv("FACTORY_PUB_WORKERS", "1")
    monkeypatch.setenv("FACTORY_AI_WORKERS", "1")
    monkeypatch.setenv("FACTORY_GPU_ENABLED", "true")
    settings = desktop.local_settings(tmp_path)
    assert settings.data_dir == tmp_path / "data" / "desktop-local"
    assert settings.host == "127.0.0.1"
    assert settings.cpu_workers == 1
    assert settings.net_workers == settings.pub_workers == settings.ai_workers == 0
    assert not settings.gpu_enabled and not settings.ai_mock_enabled and not settings.socpublic_enabled
    with pytest.raises(FileNotFoundError):
        desktop.prepare(settings)
    assert not settings.db_path.exists()
    ui = tmp_path / "frontend" / "dist"
    ui.mkdir(parents=True)
    (ui / "index.html").write_text("<html></html>", encoding="utf-8")
    shutil.copytree(desktop.PROJECT_ROOT / "configs", settings.configs_dir)
    desktop.prepare(settings)
    assert current_revision(settings.db_url) == head_revision(settings.db_url)
    engine = make_engine(settings.db_url)
    try:
        with engine.begin() as conn:
            account = conn.scalar(select(Account.id).where(Account.slug == "gaming"))
            assert account
            conn.execute(update(Account).where(Account.id == account).values(name="My saved title"))
        desktop.prepare(settings)
        with engine.connect() as conn:
            assert conn.scalar(select(Account.name).where(Account.id == account)) == "My saved title"
            assert conn.execute(select(Account.id).where(Account.slug == "gaming")).scalar_one() == account
        assert not other.exists()
    finally:
        engine.dispose()


def test_duplicate_launch_is_refused_before_recovery(tmp_path):
    settings = desktop.local_settings(tmp_path).model_copy(update={"port": 0})
    with desktop.reserve(settings) as first:
        settings.port = first.getsockname()[1]
        with pytest.raises(OSError):
            with desktop.reserve(settings):
                pytest.fail("A second supervisor could take the same profile")
        assert not settings.db_path.exists()
    with desktop.reserve(settings):
        pass


def test_portable_upgrade_shares_only_the_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTORY_FFMPEG_DIR", str(tmp_path / "external"))
    for build in ("app-first", "app-second"):
        root = tmp_path / build
        root.mkdir()
        (root / "portable-v1").touch()
        shutil.copytree(desktop.PROJECT_ROOT / "configs", root / "configs")
        ui = root / "frontend/dist"
        ui.mkdir(parents=True)
        (ui / "index.html").write_text("<html></html>", encoding="utf-8")
        settings = desktop.local_settings(root)
        assert settings.ffmpeg_candidates() == [root / "tools/ffmpeg/bin"]
        assert settings.data_dir == tmp_path / "data/desktop-local"
        desktop.prepare(settings)
        engine = make_engine(settings.db_url)
        try:
            with engine.begin() as conn:
                if build == "app-first":
                    conn.execute(update(Account).where(Account.slug == "food").values(name="Retained"))
                    (settings.data_dir / "voice-folder.txt").write_text(str(tmp_path), encoding="utf-8")
                else:
                    assert settings.avatar_piper_models == tmp_path
                    assert conn.scalar(select(Account.name).where(Account.slug == "food")) == "Retained"
        finally:
            engine.dispose()
