"""Database models: configuration (Phase 2); queue, workers, GPU lock (Phase 3).

Later phases add their own tables in new migrations (sources, jobs,
artifacts, publications, ...). IDs are ULID strings; times are UTC.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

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

    @validates("slug")
    def _slug_is_immutable(self, _key: str, value: str) -> str:
        """The slug is the account's URL key (spec §7), so it never changes; renaming changes ``name``."""
        if self.slug is not None and self.slug != value:
            raise ValueError(f"account slug is immutable: {self.slug!r} cannot become {value!r}; change name instead")
        return value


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


# -- Phase 3: queue, workers, GPU lock, system state --------------------------


class Job(Base):
    """One unit of work in the queue (spec §89–93, report section Q).

    State changes go through factory.backend.jobs.queue only, which checks the
    transition table and the lease token (fencing).
    """

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_lease_pick", "resource_class", "state", "next_attempt_at", "priority"),
        Index("ix_jobs_state_lease_expires", "state", "lease_expires_at"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    pipeline_id: Mapped[str | None] = mapped_column(String(26))       # FK once pipelines exist (Phase 5)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_class: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    est_vram_mb: Mapped[int | None] = mapped_column(Integer)

    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    lease_owner: Mapped[str | None] = mapped_column(String(26))       # workers.worker_uuid
    lease_token: Mapped[str | None] = mapped_column(String(26))
    lease_acquired_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error_class: Mapped[str | None] = mapped_column(String(16))
    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Worker(Base):
    """A worker process as registered by itself (report section U).

    A process is the same process only if both pid and process_create_time match.
    """

    __tablename__ = "workers"

    worker_uuid: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    pid: Mapped[int] = mapped_column(Integer, nullable=False)
    process_create_time: Mapped[float] = mapped_column(Float, nullable=False)   # epoch seconds (psutil)
    host: Mapped[str] = mapped_column(String(80), nullable=False)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    current_job_id: Mapped[str | None] = mapped_column(String(26))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    stop_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    exit_code: Mapped[int | None] = mapped_column(Integer)


class GpuLockRecord(Base):
    """Registry of the GPU lock for the dashboard and recovery (report section T).

    The OS mutex is the source of truth; this row only describes its owner.
    """

    __tablename__ = "gpu_locks"

    lock_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    owner_worker_uuid: Mapped[str | None] = mapped_column(String(26))
    pid: Mapped[int | None] = mapped_column(Integer)
    process_create_time: Mapped[float | None] = mapped_column(Float)
    job_id: Mapped[str | None] = mapped_column(String(26))
    stage: Mapped[str | None] = mapped_column(String(60))
    est_vram_mb: Mapped[int | None] = mapped_column(Integer)
    acquired_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class SystemState(Base):
    """Small durable switches, e.g. the kill switch (spec §148)."""

    __tablename__ = "system_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


# -- Phase 4.1: AI call records (written from Phase 5 on) ----------------------


class AICall(Base):
    """One call to an AI model. The only source for the Costs page.

    Costs are Money (spec §125A): int64 micros plus an ISO 4217 currency, set
    or NULL together. NULL means "not known", 0 means "free". No row means no
    call was made. Nothing is estimated after the fact.
    """

    __tablename__ = "ai_calls"
    __table_args__ = (
        Index("ix_ai_calls_created_at", "created_at"),
        CheckConstraint("(estimated_cost_micros IS NULL) = (estimated_cost_currency IS NULL)",
                        name="estimated_cost_has_currency"),
        CheckConstraint("(actual_cost_micros IS NULL) = (actual_cost_currency IS NULL)",
                        name="actual_cost_has_currency"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(140), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(26))
    account_id: Mapped[str | None] = mapped_column(String(26))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_micros: Mapped[int | None] = mapped_column(BigInteger)
    estimated_cost_currency: Mapped[str | None] = mapped_column(String(3))
    actual_cost_micros: Mapped[int | None] = mapped_column(BigInteger)
    actual_cost_currency: Mapped[str | None] = mapped_column(String(3))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_class: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
