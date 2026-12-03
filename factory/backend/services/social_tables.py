"""Local identities and mock evidence in the existing Factory database."""
from sqlalchemy import (
    JSON, CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, Index,
    Integer, String, Table, UniqueConstraint, text,
)
from factory.backend.database.base import Base, UTCDateTime

links = Table(
    "social_links", Base.metadata,
    Column("id", String(26), primary_key=True),
    Column("account_id", String(26), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False),
    Column("platform", String(12), nullable=False), Column("external_id", String(160), nullable=False),
    Column("label", String(100), nullable=False), Column("scopes", JSON, nullable=False),
    Column("auth_state", String(16), nullable=False), Column("version", Integer, nullable=False),
    UniqueConstraint("account_id", "platform", "external_id"), UniqueConstraint("id", "account_id"),
    CheckConstraint("version > 0 AND auth_state IN ('MOCK_GRANTED','MOCK_REVOKED')", name="mock_grant"),
)
requests = Table(
    "social_requests", Base.metadata,
    Column("account_id", String(26), ForeignKey("accounts.id", ondelete="RESTRICT"), primary_key=True),
    Column("request_id", String(36), primary_key=True), Column("digest", String(64), nullable=False),
    Column("job_ids", JSON, nullable=False),
)
reservations = Table(
    "social_reservations", Base.metadata,
    Column("account_id", String(26), primary_key=True), Column("connection_id", String(26), primary_key=True),
    Column("item_id", String(26), primary_key=True),
    Column("job_id", String(26), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
    ForeignKeyConstraint(["connection_id", "account_id"], ["social_links.id", "social_links.account_id"]),
    ForeignKeyConstraint(["item_id", "account_id"], ["content_items.id", "content_items.account_id"]),
)
events = Table(
    "social_events", Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("job_id", String(26), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False),
    Column("kind", String(20), nullable=False), Column("at", UTCDateTime, nullable=False),
    Column("data", JSON, nullable=False), UniqueConstraint("job_id", "kind"), Index("ix_social_events_quota", "kind", "at"),
)

templates = Table(
    "social_templates", Base.metadata,
    Column("id", String(26), primary_key=True),
    Column("account_id", String(26), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False),
    Column("name", String(80), nullable=False),
    Column("platform", String(12), nullable=False),
    Column("text", String(120), nullable=False),
    Column("settings", JSON, nullable=False),
    Column("version", Integer, nullable=False),
    Column("archived", Integer, nullable=False),
    Index("uq_social_template_active_name", "account_id", "platform", "name", unique=True,
          sqlite_where=text("archived = 0"), postgresql_where=text("archived = 0")),
    CheckConstraint("version > 0 AND archived IN (0,1)", name="template_version_and_state"),
)

batch_previews = Table(
    "social_batch_previews", Base.metadata,
    Column("digest", String(64), primary_key=True),
    Column("expires_at", UTCDateTime, nullable=False),
    Column("submitted_at", UTCDateTime),
)
