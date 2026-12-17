"""Daily unique keys keep distinct identities before and after the second slot."""
from alembic import command
from sqlalchemy import UniqueConstraint, inspect

from factory.backend.database.base import make_engine
from factory.backend.database.migrate import alembic_config
from factory.backend.services.social_daily_tables import entries


def _keys(settings):
    engine = make_engine(settings.db_url)
    try:
        with engine.connect() as conn:
            keys = inspect(conn).get_unique_constraints(entries.name)
            return sorted((key["name"], tuple(key["column_names"])) for key in keys)
    finally:
        engine.dispose()


def test_new_daily_table_has_distinct_reflected_and_declared_unique_keys(settings):
    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    shared = [
        ("uq_social_daily_entries_account_run", ("account_id", "run_id")),
        ("uq_social_daily_entries_job_id", ("job_id",)),
    ]
    original = [("uq_social_daily_entries_account_day", ("account_id", "day")), *shared]
    expected = [("uq_social_daily_entries_account_day_slot", ("account_id", "day", "slot")), *shared]

    command.upgrade(cfg, "0020")
    assert _keys(settings) == original
    command.upgrade(cfg, "0026")
    assert _keys(settings) == expected
    command.downgrade(cfg, "0025")
    assert _keys(settings) == original
    command.upgrade(cfg, "head")
    assert _keys(settings) == expected

    declared = [(key.name, tuple(key.columns.keys())) for key in entries.constraints
                if isinstance(key, UniqueConstraint)]
    assert sorted(declared) == expected
