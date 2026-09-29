"""Database models for Phase 2: configuration, versions, snapshots, flags, audit.

Later phases add their own tables in new migrations (sources, jobs,
artifacts, publications, ...). IDs are ULID strings; times are UTC.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from factory.backend.config.enums import EntityStatus, OverrideScope
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import Base, UTCDateTime


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Account(TimestampMixin, Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=EntityStatus.ACTIVE.value, nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    categories: Mapped[list[Category]] = relationship(back_populates="account")
    campaigns: Mapped[list[Campaign]] = relationship(back_populates="account")


class Category(TimestampMixin, Base):
    """Optional grouping inside an account (spec §20). Never required."""

    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("account_id", "slug"),)

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    slug: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=EntityStatus.ACTIVE.value, nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    account: Mapped[Account] = relationship(back_populates="categories")


class Campaign(TimestampMixin, Base):
    """Optional persistent topic campaign (spec §21). Never required."""

    __tablename__ = "campaigns"
    __table_args__ = (UniqueConstraint("account_id", "slug"),)

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    slug: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=EntityStatus.ACTIVE.value, nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    account: Mapped[Account] = relationship(back_populates="campaigns")


class ConfigVersion(Base):
    """Immutable history of every config layer (global, account, category, campaign).

    A new edit is a new row with version + 1; rows are never updated.
    """

    __tablename__ = "config_versions"
    __table_args__ = (UniqueConstraint("level", "entity_id", "version"),)

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="ui", nullable=False)  # seed | ui | api | learning
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class TopicOverride(Base):
    """Temporary topic filter or one-time settings (spec §16)."""

    __tablename__ = "topic_overrides"
    __table_args__ = (Index("ix_topic_overrides_account_active", "account_id", "expires_at"),)

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(120))
    scope: Mapped[str] = mapped_column(String(20), default=OverrideScope.THIS_RUN_ONLY.value, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    original_instruction: Mapped[str | None] = mapped_column(Text)   # spec §17
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # THIS_RUN_ONLY after its run
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class ConfigSnapshot(Base):
    """Effective config frozen for a job (spec §22–23). Never edited."""

    __tablename__ = "config_snapshots"

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class FeatureFlag(Base):
    """Experimental switches (spec §139)."""

    __tablename__ = "feature_flags"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity", "entity_type", "entity_id"),)

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    actor: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(40), nullable=False)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
