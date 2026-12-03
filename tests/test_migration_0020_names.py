"""Revision 0020 must give each daily-entry uniqueness rule a stable identity."""
from alembic import command
from sqlalchemy import UniqueConstraint, inspect

from factory.backend.database.base import make_engine
from factory.backend.database.migrate import alembic_config
from factory.backend.services.social_daily_tables import entries


def test_new_daily_table_has_distinct_reflected_and_declared_unique_keys(settings):
    settings.ensure_dirs()
    command.upgrade(alembic_config(settings.db_url), "0020")
    expected = [
        ("uq_social_daily_entries_account_day", ("account_id", "day")),
        ("uq_social_daily_entries_account_run", ("account_id", "run_id")),
        ("uq_social_daily_entries_job_id", ("job_id",)),
    ]
    engine = make_engine(settings.db_url)
    try:
        with engine.connect() as conn:
            keys = inspect(conn).get_unique_constraints(entries.name)
            assert sorted((key["name"], tuple(key["column_names"])) for key in keys) == expected
    finally:
        engine.dispose()

    declared = [(key.name, tuple(key.columns.keys())) for key in entries.constraints
                if isinstance(key, UniqueConstraint)]
    assert sorted(declared) == expected
