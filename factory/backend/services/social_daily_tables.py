"""One pinned profile per account; one immutable brief per account-local day and slot."""
from sqlalchemy import JSON, Boolean, CheckConstraint, Column, ForeignKey, Integer, String, Table, UniqueConstraint
from factory.backend.database.base import Base, UTCDateTime

profiles = Table(
    "social_daily_profiles", Base.metadata,
    Column("account_id", String(26), ForeignKey("accounts.id"), primary_key=True),
    Column("version", Integer, nullable=False),
    Column("plan_id", String(36), nullable=False),
    Column("plan_version", Integer, nullable=False),
    Column("timezone", String(80), nullable=False),
    Column("local_time", String(5), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("topics", JSON, nullable=False),
    Column("automation", JSON),
    Column("second_local_time", String(5)),
    Column("second_tick_job_id", String(26), ForeignKey("jobs.id")),
    Column("tick_job_id", String(26), ForeignKey("jobs.id")),
)

entries = Table(
    "social_daily_entries", Base.metadata,
    Column("id", String(26), primary_key=True),
    Column("account_id", String(26), ForeignKey("accounts.id"), nullable=False),
    Column("day", String(10), nullable=False),
    Column("slot", Integer, nullable=False, server_default="1"),
    Column("profile_version", Integer, nullable=False),
    Column("plan_id", String(36), nullable=False),
    Column("plan_version", Integer, nullable=False),
    Column("plan_sha256", String(64), nullable=False),
    Column("scheduled_at", UTCDateTime, nullable=False),
    Column("brief", JSON, nullable=False),
    Column("job_id", String(26), ForeignKey("jobs.id"), unique=True),
    Column("preview_sha256", String(64)),
    Column("run_id", String(26), ForeignKey("pipeline_runs.id")),
    Column("source_mode", String(16)),
    Column("source_sha256", String(64)),
    Column("master", JSON),
    CheckConstraint("slot IN (1, 2)", name="slot_range"),
    UniqueConstraint("account_id", "day", "slot", name="uq_social_daily_entries_account_day_slot"),
    UniqueConstraint("account_id", "run_id", name="uq_social_daily_entries_account_run"),
)
