from __future__ import annotations

from pathlib import Path

import pytest

from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import upgrade
from factory.backend.settings import PROJECT_ROOT, Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", configs_dir=PROJECT_ROOT / "configs")


@pytest.fixture
def migrated(settings: Settings) -> Settings:
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    return settings


@pytest.fixture
def session_factory(migrated: Settings):
    engine = make_engine(migrated.db_url)
    yield make_session_factory(engine)
    engine.dispose()
