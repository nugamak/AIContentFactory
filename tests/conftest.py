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


@pytest.fixture
def fast(tmp_path: Path) -> Settings:
    """Migrated settings with short timings for worker and fault tests.

    The GPU lock name is unique per test so tests never touch the lock of a
    factory running on the same machine.
    """
    from factory.backend.core.ids import new_ulid

    settings = Settings(
        data_dir=tmp_path / "data", configs_dir=PROJECT_ROOT / "configs",
        lease_ttl_s=3, heartbeat_s=0.3, worker_poll_s=0.1, supervisor_tick_s=0.2, shutdown_grace_s=5,
        retry_base_s=0.05, retry_cap_s=0.2,
        cpu_workers=1, net_workers=0, pub_workers=0, ai_workers=0, gpu_enabled=True,
        gpu_lock_name=f"test-{new_ulid()}", gpu_heartbeat_s=0.3, gpu_stale_s=2, gpu_cooldown_s=0.1,
        gpu_recovery_timeout_s=2,
    )
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    return settings


@pytest.fixture
def fast_engine(fast: Settings):
    engine = make_engine(fast.db_url)
    yield engine
    engine.dispose()
