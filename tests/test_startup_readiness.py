"""Operator entry points surface actionable, non-destructive database recovery steps."""
import hashlib
import sqlite3
from contextlib import closing

from alembic import command
import pytest
import uvicorn

from factory import cli
from factory.backend.database.migrate import alembic_config, head_revision
from factory.backend.doctor import Doctor, FAIL, WARN
from factory.backend.workers.supervisor import Supervisor


@pytest.fixture
def startup(settings, monkeypatch):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    def unexpected_start(*args, **kwargs):
        pytest.fail("An unready database allowed startup")
    monkeypatch.setattr(uvicorn, "run", unexpected_start)
    monkeypatch.setattr(Supervisor, "run", unexpected_start)
    return settings


@pytest.mark.parametrize("args", [["db", "status"], ["serve"], ["supervise"]])
def test_first_run_refuses_uninitialized_database_without_creating_it(startup, args, capsys):
    assert not startup.db_path.exists()
    assert cli.main(args) == 1
    message = capsys.readouterr()
    assert "factory init" in message.out and "Control Center:" not in message.out
    assert not startup.db_path.exists()


@pytest.mark.parametrize("revision", ["known-older", "unrecognized", "unversioned", "corrupt"])
def test_startup_reports_specific_recovery_and_retains_existing_database(startup, revision, capsys):
    startup.db_path.parent.mkdir(parents=True, exist_ok=True)
    if revision == "known-older":
        command.upgrade(alembic_config(startup.db_url), "0008")
    elif revision == "corrupt":
        startup.db_path.write_bytes(b"not a SQLite database" * 8)
    else:
        with closing(sqlite3.connect(startup.db_path)) as conn:
            conn.execute("CREATE TABLE existing_content (title TEXT)")
            conn.execute("INSERT INTO existing_content VALUES ('keep me')")
            if revision == "unrecognized":
                conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32))")
                conn.execute("INSERT INTO alembic_version VALUES ('unknown-future')")
            conn.commit()
    before = hashlib.sha256(startup.db_path.read_bytes()).hexdigest()
    for args in (["serve"], ["supervise"], ["db", "status"]):
        assert cli.main(args) == 1
        out = capsys.readouterr().out
        if revision == "known-older":
            assert "0008" in out and "factory db upgrade" in out
        else:
            assert "FACTORY_DATA_DIR" in out
            assert "factory init" not in out and "factory db upgrade" not in out
    assert hashlib.sha256(startup.db_path.read_bytes()).hexdigest() == before


def test_initialized_database_preserves_server_startup(migrated, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: migrated)
    launches = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: launches.append(options))
    assert cli.main(["db", "status"]) == 0
    assert head_revision(migrated.db_url) in capsys.readouterr().out
    assert cli.main(["serve"]) == 0
    assert len(launches) == 1 and launches[0]["host"] == "127.0.0.1"


def test_literal_percent_in_configured_directory_survives_init_and_status(settings, monkeypatch):
    custom = settings.model_copy(update={"data_dir": settings.data_dir / "Готово на 100%"})
    monkeypatch.setattr(cli, "get_settings", lambda: custom)
    assert cli.main(["db", "status"]) == 1
    assert not custom.db_path.exists()
    assert cli.main(["init"]) == 0
    assert cli.main(["db", "status"]) == 0
    assert custom.db_path.is_file()


def test_database_and_queue_diagnostics_agree_on_first_run_without_creating_a_database(settings):
    doctor = Doctor(settings, quick=True)
    doctor.check_database()
    doctor.check_queue()
    assert [(item.group, item.status) for item in doctor.checks] == [("database", FAIL), ("queue", WARN)]
    assert all("factory init" in item.detail for item in doctor.checks)
    assert not settings.db_path.exists()
