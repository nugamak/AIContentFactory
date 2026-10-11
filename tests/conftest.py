from __future__ import annotations

from pathlib import Path

import keyring
import keyring.backend
import keyring.core
import keyring.errors
import pytest

from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import upgrade
from factory.backend.settings import PROJECT_ROOT, Settings


class MemoryKeyring(keyring.backend.KeyringBackend):
    """A keyring that lives in the test process only. Tests never touch the real OS credential store."""

    priority = 1                                    # type: ignore[assignment]

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        try:
            del self._store[(service, username)]
        except KeyError:
            raise keyring.errors.PasswordDeleteError("not stored") from None


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch: pytest.MonkeyPatch):
    """Every test runs with an empty in-memory keyring (the real Credential Manager may hold real keys).

    Worker subprocesses inherit PYTHON_KEYRING_BACKEND and get the null backend: they never see a stored key.
    A test that needs a stored key sets it on this fixture.
    """
    previous = keyring.core._keyring_backend        # noqa: SLF001 - restore without initialising the real backend
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    yield backend
    keyring.core._keyring_backend = previous        # noqa: SLF001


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
