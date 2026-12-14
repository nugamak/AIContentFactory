"""Database models: configuration (Phase 2); queue, workers, GPU lock (Phase 3); AI calls (4.1); discovery (5);
S1 pipeline runs, artifacts and content items (wedge slice S1).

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
    Computed,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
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


class PlatformConnection(Base):
    """Locally declared channel identity. Registration alone conveys no OAuth authority."""

    __tablename__ = "platform_connections"
    __table_args__ = (
        UniqueConstraint("account_id", "platform", "channel_id"),
        CheckConstraint("platform = 'YOUTUBE'", name="youtube_only"),
        Index("uq_platform_connections_id_account", "id", "account_id", unique=True),
        Index("uq_platform_connections_selected", "account_id", "platform", unique=True,
              sqlite_where=text("selected = 1"), postgresql_where=text("selected")),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(24), nullable=False)
    selected: Mapped[bool] = mapped_column(Boolean, nullable=False)


class Publication(TimestampMixin, Base):
    """One local intent per destination and edit. The immutable decision pins its exact master and SHA."""

    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("connection_id", "edit_version_id", name="uq_publications_destination_edit"),
        ForeignKeyConstraint(["connection_id", "account_id"], ["platform_connections.id", "platform_connections.account_id"],
                             name="fk_publications_destination", ondelete="RESTRICT"),
        ForeignKeyConstraint(["content_item_id", "account_id"], ["content_items.id", "content_items.account_id"],
                             name="fk_publications_item", ondelete="RESTRICT"),
        ForeignKeyConstraint(["decision_id", "content_item_id", "edit_version_id"],
                             ["review_decisions.id", "review_decisions.content_item_id", "review_decisions.edit_version_id"],
                             name="fk_publications_decision", ondelete="RESTRICT"),
        CheckConstraint("state = 'PREPARED'", name="state_known"),
        CheckConstraint("generation >= 1 AND rights_version >= 1", name="positive_versions"),
        CheckConstraint("rights_class IN ('OWN','LICENSED','CREATIVE_COMMONS','PARTNER','PUBLIC_DOMAIN')",
                        name="resolved_rights"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(String(26))
    connection_id: Mapped[str] = mapped_column(String(26))
    content_item_id: Mapped[str] = mapped_column(String(26))
    edit_version_id: Mapped[str] = mapped_column(String(26))
    decision_id: Mapped[str] = mapped_column(String(26))
    rights_class: Mapped[str] = mapped_column(String(24))
    rights_version: Mapped[int] = mapped_column(Integer)
    generation: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24))


class YouTubePackageMarker(Base):
    """An operator-visible marker issued for one exact package within a preparation generation."""

    __tablename__ = "youtube_package_markers"
    __table_args__ = (
        UniqueConstraint("publication_id", "generation", "draft_sha256"),
        Index("uq_youtube_confirmed_package", "publication_id", "generation", unique=True,
              sqlite_where=text("confirmed = 1"), postgresql_where=text("confirmed")),
    )

    marker: Mapped[str] = mapped_column(String(37), primary_key=True)
    publication_id: Mapped[str] = mapped_column(ForeignKey("publications.id", ondelete="CASCADE"))
    generation: Mapped[int] = mapped_column(Integer)
    draft_sha256: Mapped[str] = mapped_column(String(64))
    package_sha256: Mapped[str] = mapped_column(String(64))
    description_sha256: Mapped[str] = mapped_column(String(64))
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False)


class PublicationAttempt(Base):
    """The durable boundary after which an upload may have reached YouTube."""

    __tablename__ = "publication_attempts"
    __table_args__ = (
        CheckConstraint("state IN ('SUBMITTING','PUBLISH_STATUS_UNKNOWN','UPLOAD_ACCEPTED')", name="known_state"),
        CheckConstraint("(state = 'UPLOAD_ACCEPTED' AND video_id IS NOT NULL AND length(video_id) = 11) OR "
                        "(state <> 'UPLOAD_ACCEPTED' AND video_id IS NULL)", name="accepted_video"),
        CheckConstraint("generation > 0 AND rights_version > 0 AND size_bytes > 0", name="positive_binding"),
    )

    publication_id: Mapped[str] = mapped_column(ForeignKey("publications.id", ondelete="RESTRICT"), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"), unique=True)
    quota_id: Mapped[str] = mapped_column(ForeignKey("quota_ledger.id", ondelete="RESTRICT"), unique=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("review_decisions.id", ondelete="RESTRICT"))
    generation: Mapped[int] = mapped_column(Integer)
    rights_version: Mapped[int] = mapped_column(Integer)
    source_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    rights_class: Mapped[str] = mapped_column(String(24))
    channel_id: Mapped[str] = mapped_column(String(24))
    package_sha256: Mapped[str] = mapped_column(String(64))
    lease_digest: Mapped[str] = mapped_column(String(64))
    session_uri_sha256: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(24))
    video_id: Mapped[str | None] = mapped_column(String(11))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class YouTubeTransfer(Base):
    """The acknowledged prefix and the only range that might have been sent for this job."""

    __tablename__ = "youtube_transfers"
    __table_args__ = (
        CheckConstraint("acknowledged >= 0 AND dispatched_end >= acknowledged", name="ordered_prefix"),
    )
    job_id: Mapped[str] = mapped_column(ForeignKey("publication_attempts.job_id", ondelete="RESTRICT"), primary_key=True)
    acknowledged: Mapped[int] = mapped_column(BigInteger)
    dispatched_end: Mapped[int] = mapped_column(BigInteger)
    stopped: Mapped[bool] = mapped_column(Boolean)


class YouTubeUploadObservation(Base):
    """One explicit read of an original attempt. The database assigns check order before I/O."""

    __tablename__ = "youtube_upload_observations"
    __table_args__ = (
        CheckConstraint("outcome IS NULL OR outcome IN ('VIDEO_CONFIRMED','NO_EVIDENCE','INDETERMINATE')",
                        name="known_outcome"),
        CheckConstraint("(coalesce(outcome, '') = 'VIDEO_CONFIRMED' AND video_id IS NOT NULL AND length(video_id) = 11) OR "
                        "(video_id IS NULL AND (outcome IS NULL OR outcome <> 'VIDEO_CONFIRMED'))",
                        name="observed_video"),
        CheckConstraint("video_id IS NULL OR (typeof(video_id) = 'text' AND length(CAST(video_id AS BLOB)) = 11 "
                        "AND video_id NOT GLOB '*[^A-Za-z0-9_-]*')",
                        name="video_id_chars_sqlite").ddl_if(dialect="sqlite"),
        CheckConstraint("video_id !~ '[^A-Za-z0-9_-]'", name="video_id_chars_postgresql").ddl_if(dialect="postgresql"),
        Index("ix_youtube_upload_observation_job", "job_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("publication_attempts.job_id", ondelete="RESTRICT"))
    outcome: Mapped[str | None] = mapped_column(String(20))
    video_id: Mapped[str | None] = mapped_column(String(11))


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
        Index("ix_jobs_pipeline_id", "pipeline_id"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    pipeline_id: Mapped[str | None] = mapped_column(String(26))       # the owning PipelineRun (no FK, S1 plan §21)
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

# Exactly one owner, NULL-safe (S1 plan §3.4): every branch states each owner column explicitly.
AI_CALL_ONE_OWNER = (
    "(owner_scope = 'DISCOVERY_RUN' AND discovery_run_id IS NOT NULL AND pipeline_run_id IS NULL"
    " AND global_reason IS NULL AND account_id IS NOT NULL)"
    " OR (owner_scope = 'PIPELINE_RUN' AND pipeline_run_id IS NOT NULL AND discovery_run_id IS NULL"
    " AND global_reason IS NULL AND account_id IS NOT NULL)"
    " OR (owner_scope = 'GLOBAL' AND discovery_run_id IS NULL AND pipeline_run_id IS NULL"
    " AND global_reason IS NOT NULL)"
)
# The owner identity, computed by the database (a GLOBAL call's id is only known there).
AI_CALL_OWNER_KEY = (
    "CASE owner_scope WHEN 'DISCOVERY_RUN' THEN 'D:' || discovery_run_id"
    " WHEN 'PIPELINE_RUN' THEN 'P:' || pipeline_run_id ELSE 'G:' || id END"
)


class AICall(Base):
    """One call to an AI model: its budget reservation, its provenance and its outcome.

    Costs are Money (spec §125A): int64 micros plus an ISO 4217 currency, set
    or NULL together. NULL means "not known", 0 means "free". No row means no
    call was reserved or made. Nothing is estimated after the fact. The
    estimated cost is the reservation (spec §126).

    Phase 5 (FA-RUNOWNER, FA-PROMPT, §91A): every row belongs to exactly one
    owning run (a DiscoveryRun) or is an explicit GLOBAL case with a reason;
    state follows RESERVED -> SUBMITTING -> SUCCESS / DEFINITE_FAILURE /
    OUTCOME_UNKNOWN. The prompt, its version and hashes are kept; the text
    sent and the answer are not stored (third-party data, spec §29A).

    S1 (migration 0006, PD-PERSIST): a PipelineRun is a third owner. ``owner_key`` is a STORED column
    the database generates ('D:<discovery run>' / 'P:<pipeline run>' / 'G:<call id>'); the ORM never
    writes it. Nothing reads it yet: the claim-once / settle / fence code moves to it with the paid
    CLIP_SELECTION path (PD-CLIPSELECTION).
    """

    __tablename__ = "ai_calls"
    __table_args__ = (
        Index("ix_ai_calls_created_at", "created_at"),
        Index("ix_ai_calls_discovery_run_id", "discovery_run_id"),
        Index("ix_ai_calls_pipeline_run_id", "pipeline_run_id"),
        Index("ix_ai_calls_owner_key_subject_key", "owner_key", "subject_key"),
        CheckConstraint("(estimated_cost_micros IS NULL) = (estimated_cost_currency IS NULL)",
                        name="estimated_cost_has_currency"),
        CheckConstraint("(actual_cost_micros IS NULL) = (actual_cost_currency IS NULL)",
                        name="actual_cost_has_currency"),
        CheckConstraint("state IN ('RESERVED', 'SUBMITTING', 'SUCCESS', 'DEFINITE_FAILURE', 'OUTCOME_UNKNOWN')",
                        name="state_known"),
        CheckConstraint(AI_CALL_ONE_OWNER, name="one_owner"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)        # provider instance ID
    model: Mapped[str] = mapped_column(String(140), nullable=False)          # its model ID (opaque)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(26))
    account_id: Mapped[str | None] = mapped_column(String(26))               # the Content Account
    owner_scope: Mapped[str] = mapped_column(String(16), nullable=False, default="GLOBAL")
    discovery_run_id: Mapped[str | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="RESTRICT"))
    pipeline_run_id: Mapped[str | None] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="RESTRICT"))
    # Generated by the database, never written by the ORM. Not declared NOT NULL: for a valid row the
    # one_owner CHECK guarantees a value, and a NOT NULL here would fire first and hide that CHECK's error.
    # Alembic batch mode copies a generated column like a plain one ("cannot INSERT into generated
    # column"), so any later batch rebuild of ai_calls must drop owner_key and add it back with the same
    # Computed(..., persisted=True) in that batch (tests/test_migration_0006.py shows the pattern).
    owner_key: Mapped[str | None] = mapped_column(String(28), Computed(AI_CALL_OWNER_KEY, persisted=True))
    global_reason: Mapped[str | None] = mapped_column(String(120))
    request_id: Mapped[str | None] = mapped_column(String(26))               # primary and fallbacks share it
    subject_key: Mapped[str | None] = mapped_column(String(64))              # what the call judged, within its run
    route_position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="SUCCESS")
    served_model: Mapped[str | None] = mapped_column(String(140))
    prompt_id: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64))
    schema_id: Mapped[str | None] = mapped_column(String(64))
    request_sha256: Mapped[str | None] = mapped_column(String(64))
    output_sha256: Mapped[str | None] = mapped_column(String(64))
    provider_meta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost_micros: Mapped[int | None] = mapped_column(BigInteger)
    estimated_cost_currency: Mapped[str | None] = mapped_column(String(3))
    actual_cost_micros: Mapped[int | None] = mapped_column(BigInteger)
    actual_cost_currency: Mapped[str | None] = mapped_column(String(3))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_class: Mapped[str | None] = mapped_column(String(16))
    error_message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


# -- Phase 5: Discovery Foundation (spec §14A, §18A, §29A; DECISIONS FA-SOURCE) ----------


class DiscoveryProfile(Base):
    """What one Content Account wants Discovery to look for (spec §18). Intent CLIP_SOURCE only."""

    __tablename__ = "discovery_profiles"
    __table_args__ = (
        Index("ix_discovery_profiles_account", "account_id", "status"),
        CheckConstraint("intent IN ('CLIP_SOURCE')", name="intent_phase5"),
        CheckConstraint("provider IN ('YOUTUBE', 'INSTAGRAM')", name="provider_supported"),
        CheckConstraint("status IN ('ACTIVE', 'PAUSED', 'ARCHIVED')", name="status_known"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    intent: Mapped[str] = mapped_column(String(24), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)    # validated ProfileParams
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class DiscoveryRun(Base):
    """One execution of a DiscoveryProfile. Factory-owned provenance: never purged."""

    __tablename__ = "discovery_runs"
    __table_args__ = (
        Index("ix_discovery_runs_account_created", "account_id", "created_at"),
        Index("ix_discovery_runs_profile_created", "profile_id", "created_at"),
        CheckConstraint("intent IN ('CLIP_SOURCE')", name="intent_phase5"),
        CheckConstraint("state IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')", name="state_known"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    profile_id: Mapped[str] = mapped_column(ForeignKey("discovery_profiles.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    intent: Mapped[str] = mapped_column(String(24), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    trigger: Mapped[str] = mapped_column(String(12), nullable=False)          # MANUAL | SCHEDULED
    requested_by: Mapped[str] = mapped_column(String(40), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)     # the profile params as run
    params_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(12), nullable=False)     # YOUTUBE_API | FIXTURE
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(26))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(300))           # Factory wording, never a raw body
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    counts: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    ranking: Mapped[dict[str, Any] | None] = mapped_column(JSON)            # which scorers ran, AI state
    # The search step's output (video IDs and positions only) while metadata is fetched, so a retry
    # never spends search calls twice; cleared when the results are written or the run ends.
    search_checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Source(Base):
    """The canonical, FACTORY-WIDE record of one external item (FA-SOURCE): no account column.

    Identity (provider, external_id, canonical_url, first_seen_at) is the
    Factory's own key and is kept. Everything else is third-party provider
    metadata: it has fetched_at / refresh_due_at and is purged at
    refresh_due_at unless a later fetch refreshed it (spec §29A).
    """

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("provider", "external_id"),
        Index("ix_sources_refresh_due_at", "refresh_due_at"),
        CheckConstraint("provider IN ('YOUTUBE', 'INSTAGRAM')", name="provider_supported"),
        CheckConstraint("metadata_state IN ('AVAILABLE', 'UNAVAILABLE', 'PURGED')", name="metadata_state_known"),
        CheckConstraint("rights_status IN ('OWN', 'LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER', 'UNKNOWN')",
                        name="rights_status_known"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(200), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    metadata_state: Mapped[str] = mapped_column(String(12), nullable=False)
    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    refresh_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # provider metadata (third-party, purgeable)
    title: Mapped[str | None] = mapped_column(String(300))
    channel_id: Mapped[str | None] = mapped_column(String(64))
    channel_title: Mapped[str | None] = mapped_column(String(200))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    duration_us: Mapped[int | None] = mapped_column(BigInteger)              # SOURCE time domain, microseconds
    provider_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # rights: a status plus evidence, never a score (spec §32, §14A). Phase 5 never sets anything but UNKNOWN.
    rights_status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNKNOWN")
    rights_evidence: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class DiscoveryEvent(Base):
    """"This run of this account found this Source": the only account link to a Source (FA-SOURCE)."""

    __tablename__ = "discovery_events"
    __table_args__ = (
        UniqueConstraint("run_id", "source_id"),
        Index("ix_discovery_events_account_source", "account_id", "source_id"),
        CheckConstraint("intent IN ('CLIP_SOURCE')", name="intent_phase5"),
        CheckConstraint("status IN ('KEPT', 'FILTERED_OUT', 'UNAVAILABLE')", name="status_known"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    run_id: Mapped[str] = mapped_column(ForeignKey("discovery_runs.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False)
    intent: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    filter_reason: Mapped[str | None] = mapped_column(String(40))           # a Factory code, never provider text
    matched_queries: Mapped[list[str]] = mapped_column(JSON, nullable=False)  # the profile's own queries
    first_query_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_index: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)          # rank in the provider's result page
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class SourceMetricSnapshot(Base):
    """Raw public metrics as observed (spec §14A). NULL = not reported. Third-party: purged at retain_until."""

    __tablename__ = "source_metric_snapshots"
    __table_args__ = (
        Index("ix_source_metric_snapshots_source_observed", "source_id", "observed_at"),
        Index("ix_source_metric_snapshots_retain_until", "retain_until"),
        CheckConstraint("retain_until > observed_at", name="retain_after_observed"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="SET NULL"))
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    retain_until: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)
    channel_subscribers: Mapped[int | None] = mapped_column(BigInteger)
    channel_views: Mapped[int | None] = mapped_column(BigInteger)
    channel_videos: Mapped[int | None] = mapped_column(BigInteger)
    provider_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class SourceScore(Base):
    """A derived judgement about a Source, with reasons and provenance (spec §14A, FA-METRICS).

    Never a "virality probability". Expires no later than the retained data it
    was computed from and is purged with it.
    """

    __tablename__ = "source_scores"
    __table_args__ = (
        # One score of a kind per source and run (P5-SCORE-UNIQ). Plain INSERTs: a duplicate is a bug and fails.
        UniqueConstraint("run_id", "source_id", "score_kind", name="uq_source_scores_run_source_kind"),
        Index("ix_source_scores_expires_at", "expires_at"),
        CheckConstraint("score_kind IN ('CHANNEL_OUTLIER', 'VELOCITY', 'NICHE_RELEVANCE', 'SHORT_POTENTIAL')",
                        name="kind_phase5"),
        CheckConstraint("status IN ('OK', 'INSUFFICIENT_DATA', 'NOT_COMPUTED')", name="status_known"),
        CheckConstraint("(status = 'OK') = (value IS NOT NULL)", name="value_only_when_ok"),
        CheckConstraint("level IS NULL OR level IN ('HIGH', 'MEDIUM', 'LOW')", name="level_known"),
        CheckConstraint("inputs_ref IN ('METRICS', 'METADATA_ONLY')", name="inputs_ref_known"),
        CheckConstraint("expires_at > computed_at", name="expires_after_computed"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))   # NULL = any account
    run_id: Mapped[str | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="SET NULL"))
    score_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    scorer_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    level: Mapped[str | None] = mapped_column(String(8))
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)   # [{code, params}]
    inputs_ref: Mapped[str] = mapped_column(String(16), nullable=False)
    inputs: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ai_call_id: Mapped[str | None] = mapped_column(ForeignKey("ai_calls.id", ondelete="SET NULL"))
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class QuotaLedgerEntry(Base):
    """One YouTube API request and the quota it used (spec §29A). Quota units are not Money.

    Written BEFORE the request is sent (RESERVED), settled after it. The
    Factory's ledger is its own record; Google's quota counter stays the
    authority, which is why a provider "quota exceeded" answer is recorded too.
    """

    __tablename__ = "quota_ledger"
    __table_args__ = (
        Index("ix_quota_ledger_day_bucket", "provider", "quota_day", "bucket"),
        Index("ix_quota_ledger_run", "run_id"),
        CheckConstraint("units >= 0", name="units_not_negative"),
        CheckConstraint("outcome IN ('RESERVED', 'OK', 'ERROR', 'QUOTA_EXCEEDED', 'NOT_SENT')", name="outcome_known"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    bucket: Mapped[str] = mapped_column(String(16), nullable=False)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)
    units: Mapped[int] = mapped_column(Integer, nullable=False)
    quota_day: Mapped[str] = mapped_column(String(10), nullable=False)        # YYYY-MM-DD in the provider's quota time zone
    run_id: Mapped[str | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="SET NULL"))
    profile_id: Mapped[str | None] = mapped_column(String(26))
    account_id: Mapped[str | None] = mapped_column(String(26))
    credential: Mapped[str] = mapped_column(String(16), nullable=False)       # KEYRING | ENVIRONMENT | FIXTURE | OAUTH
    cost_source: Mapped[str] = mapped_column(String(60), nullable=False)      # which facts version priced it
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(40))                    # provider error reason code
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    settled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


# -- S1 (wedge slice S1 File -> Suggestions; DECISIONS PD-PERSIST, PD-RIGHTSEVIDENCE) -----------------

RIGHTS_CLASSES_SQL = "'OWN', 'LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER', 'UNKNOWN'"
PIPELINE_RUN_STATES_SQL = "'QUEUED', 'RUNNING', 'AWAITING_PAID_AI_APPROVAL', 'COMPLETED', 'FAILED', 'CANCELLED'"
ARTIFACT_CLASSES_SQL = ("'SOURCE_LOCAL', 'ASR_AUDIO', 'TRANSCRIPT', 'SCENES', 'CANDIDATE_POOL', 'SUGGESTION_PREVIEW',"
                        " 'THUMBNAIL', 'APPROVAL_RENDER'")     # APPROVAL_RENDER: S2.2, migration 0008
# Every rights CHECK is NULL-safe: a CHECK that evaluates to NULL passes, so each one tests NULLs explicitly.
# One-argument trim() in SQLite strips spaces only; text made of tabs or line breaks must not count as a basis.
_BLANK = "' ' || char(9) || char(10) || char(13)"
_RIGHTS_COLUMNS = ("rights_class", "rights_basis", "rights_evidence_note", "rights_attested_by", "rights_attested_at",
                   "rights_version")


class PipelineRun(Base):
    """One run of a producer template over one source (S1: a local file -> 3-5 suggested clips).

    The UI calls it a project (PD-PROJECT); there is no Project table. ``source_upload_id`` is the
    upload a run was finalized from (an upload is finalized at most once); NULL is reserved for later
    runs started on an existing source without a new upload. Rights are a snapshot of the source's
    attestation when the run was created and are never rewritten.
    """

    __tablename__ = "pipeline_runs"
    __table_args__ = (
        UniqueConstraint("account_id", "source_upload_id", name="uq_pipeline_runs_account_source_upload"),
        UniqueConstraint("account_id", "client_request_id", name="uq_pipeline_runs_account_client_request"),
        CheckConstraint(f"state IN ({PIPELINE_RUN_STATES_SQL})", name="state_known"),
        CheckConstraint("stage IS NULL OR stage IN ('PREPARING', 'TRANSCRIBING', 'FINDING_MOMENTS',"
                        " 'PREPARING_PREVIEWS', 'QUALITY_CHECKS')", name="stage_known"),
        CheckConstraint("ranking_used IS NULL OR ranking_used IN ('DETERMINISTIC', 'AI')", name="ranking_used_known"),
        CheckConstraint(f"rights_class_snapshot IN ({RIGHTS_CLASSES_SQL})", name="rights_class_snapshot_known"),
        CheckConstraint("rights_version_snapshot >= 1", name="rights_version_snapshot_positive"),
        CheckConstraint("requested_candidates BETWEEN 3 AND 5", name="requested_candidates_range"),
        CheckConstraint("retry_generation >= 0", name="retry_generation_not_negative"),
        CheckConstraint("(paid_ai_estimate_micros IS NULL) = (paid_ai_estimate_currency IS NULL)",
                        name="paid_ai_estimate_has_currency"),
        CheckConstraint("(paid_ai_limit_micros IS NULL) = (paid_ai_limit_currency IS NULL)",
                        name="paid_ai_limit_has_currency"),
        CheckConstraint("(paid_ai_confirmed_by IS NULL) = (paid_ai_confirmed_at IS NULL)",
                        name="paid_ai_confirmed_together"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    producer: Mapped[str] = mapped_column(String(16), nullable=False)          # CLIPPING
    template: Mapped[str] = mapped_column(String(40), nullable=False)          # LONG_VIDEO_TO_SHORTS
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)             # N11: fits AWAITING_PAID_AI_APPROVAL
    paid_ai_estimate_micros: Mapped[int | None] = mapped_column(BigInteger)
    paid_ai_estimate_currency: Mapped[str | None] = mapped_column(String(3))
    paid_ai_model_ref: Mapped[str | None] = mapped_column(String(180))
    paid_ai_confirmed_by: Mapped[str | None] = mapped_column(String(40))
    paid_ai_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rights_class_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    rights_version_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome_code: Mapped[str | None] = mapped_column(String(32))
    ranking_used: Mapped[str | None] = mapped_column(String(16))
    stage: Mapped[str | None] = mapped_column(String(24))
    current_job_id: Mapped[str | None] = mapped_column(String(26))             # serial-stage owner; NULL in fan-out
    source_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("artifacts.id", ondelete="RESTRICT", use_alter=True), nullable=False)
    source_upload_id: Mapped[str | None] = mapped_column(String(26))
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    requested_candidates: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_ai_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    paid_ai_limit_micros: Mapped[int | None] = mapped_column(BigInteger)
    paid_ai_limit_currency: Mapped[str | None] = mapped_column(String(3))
    checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    retry_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage_timings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    client_request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Artifact(Base):
    """A file the Factory owns: a source (SOURCE_LOCAL, no run, carries the rights attestation) or a
    run-owned derived file. Files are named by artifact id and never overwritten.

    A derived artifact's ``producer_key`` is unique within its run among COMPLETE rows only, so a
    FAILED or DELETED row never blocks regenerating the same output.

    ``state`` is the file's current availability, not history: a COMPLETE row whose file G2 proves missing or
    changed is demoted to FAILED. The identity and content columns (id, sha256, size, producer_key, producer,
    rel_path, and media_info once written) never change (DECISIONS S2.2-ARTIFACT-STATE).
    """

    __tablename__ = "artifacts"
    __table_args__ = (
        Index("uq_artifacts_run_producer", "pipeline_run_id", "producer_key", unique=True,
              sqlite_where=text("pipeline_run_id IS NOT NULL AND state = 'COMPLETE'"),
              postgresql_where=text("pipeline_run_id IS NOT NULL AND state = 'COMPLETE'")),
        Index("uq_artifacts_source_sha256", "account_id", "sha256", unique=True,
              sqlite_where=text("artifact_class = 'SOURCE_LOCAL' AND state = 'COMPLETE'"),
              postgresql_where=text("artifact_class = 'SOURCE_LOCAL' AND state = 'COMPLETE'")),
        Index("uq_artifacts_source_producer_key", "producer_key", unique=True,
              sqlite_where=text("artifact_class = 'SOURCE_LOCAL'"),
              postgresql_where=text("artifact_class = 'SOURCE_LOCAL'")),
        CheckConstraint(f"artifact_class IN ({ARTIFACT_CLASSES_SQL})", name="class_known"),
        CheckConstraint("state IN ('COMPLETE', 'FAILED', 'DELETED')", name="state_known"),
        CheckConstraint("retention_class IN ('KEEP_WITH_RUN', 'CACHE')", name="retention_class_known"),
        CheckConstraint("time_domain IS NULL OR time_domain IN ('SOURCE', 'CLIP', 'EDITED', 'FINAL')",
                        name="time_domain_known"),
        CheckConstraint("(artifact_class = 'SOURCE_LOCAL') = (pipeline_run_id IS NULL)", name="source_has_no_run"),
        CheckConstraint(
            f"artifact_class <> 'SOURCE_LOCAL' OR (rights_class IS NOT NULL AND rights_class IN ({RIGHTS_CLASSES_SQL})"
            " AND rights_version IS NOT NULL AND rights_version >= 1"
            f" AND length(trim(coalesce(rights_attested_by, ''), {_BLANK})) > 0"
            " AND rights_attested_at IS NOT NULL)", name="source_rights_attested"),
        CheckConstraint(
            "artifact_class <> 'SOURCE_LOCAL' OR coalesce(rights_class, '') = 'UNKNOWN'"
            f" OR length(trim(coalesce(rights_basis, ''), {_BLANK})) > 0", name="source_rights_basis"),
        CheckConstraint(
            "artifact_class <> 'SOURCE_LOCAL'"
            " OR coalesce(rights_class, '') NOT IN ('LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER')"
            f" OR length(trim(coalesce(rights_evidence_note, ''), {_BLANK})) > 0", name="source_rights_evidence"),
        CheckConstraint(
            "artifact_class = 'SOURCE_LOCAL' OR (" + " AND ".join(f"{c} IS NULL" for c in _RIGHTS_COLUMNS) + ")",
            name="rights_only_on_source"),
        # S2-EDITDOC-05: the parent key of a review decision's same-item subject reference (0007, no rebuild).
        Index("uq_artifacts_id_content_item", "id", "content_item_id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    pipeline_run_id: Mapped[str | None] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="RESTRICT"))
    content_item_id: Mapped[str | None] = mapped_column(
        ForeignKey("content_items.id", ondelete="RESTRICT", use_alter=True))
    artifact_class: Mapped[str] = mapped_column(String(24), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    producer_key: Mapped[str] = mapped_column(String(64), nullable=False)
    rel_path: Mapped[str] = mapped_column(String(260), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(80))
    time_domain: Mapped[str | None] = mapped_column(String(8))
    derived_from_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    producer: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)      # tool / model / params / attempt
    media_info: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    original_name: Mapped[str | None] = mapped_column(String(255))              # display only, never a path
    retention_class: Mapped[str] = mapped_column(String(16), nullable=False)
    rights_class: Mapped[str | None] = mapped_column(String(20))
    rights_basis: Mapped[str | None] = mapped_column(Text)
    rights_evidence_note: Mapped[str | None] = mapped_column(Text)
    rights_attested_by: Mapped[str | None] = mapped_column(String(40))
    rights_attested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rights_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class SourceRightsHistory(Base):
    """Superseded human attestations for a local artifact. Free-text evidence stays in domain storage."""

    __tablename__ = "source_rights_history"
    __table_args__ = (
        CheckConstraint("rights_version >= 1", name="positive_version"),
        CheckConstraint(f"rights_class IN ({RIGHTS_CLASSES_SQL})", name="known_class"),
    )

    source_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"), primary_key=True)
    rights_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    rights_class: Mapped[str] = mapped_column(String(20))
    rights_basis: Mapped[str | None] = mapped_column(Text)
    rights_evidence_note: Mapped[str | None] = mapped_column(Text)
    rights_attested_by: Mapped[str] = mapped_column(String(40))
    rights_attested_at: Mapped[datetime] = mapped_column(UTCDateTime)


REVIEW_STATES_SQL = "'NEW', 'APPROVED', 'REJECTED'"
EDIT_KINDS_SQL = "'CLIP_EDIT', 'WHOLE_COMPOSITION'"
REVIEW_DECISIONS_SQL = "'APPROVED', 'REJECTED', 'CLEARED'"
REJECT_REASONS_SQL = ("'NOT_INTERESTING', 'WEAK_HOOK', 'BAD_START', 'BAD_END', 'DUPLICATE', 'AUDIO_ISSUE', 'VIDEO_ISSUE',"
                      " 'CONTENT_MISMATCH', 'RIGHTS_CONCERN', 'OTHER'")


class ContentItem(Base):
    """A suggested clip: immutable seed data plus its suggestion preview and suggestion QA.

    S2 (DECISIONS S2-EDITDOC-*): ``current_edit_version_id`` names its current immutable EditDocument version (NULL until
    the first S2 mutation needs one: the lazy seed) and ``review_state`` + ``current_review_decision_id`` project its
    current review decision. Both pointers are same-item composite keys. S1 never edits, approves or publishes.
    """

    __tablename__ = "content_items"
    __table_args__ = (
        UniqueConstraint("pipeline_run_id", "rank", name="uq_content_items_run_rank"),
        UniqueConstraint("id", "account_id", name="uq_content_items_id_account"),
        CheckConstraint("selection_source IN ('DETERMINISTIC', 'AI', 'WHOLE')", name="selection_source_known"),
        CheckConstraint(
            "(selection_source = 'WHOLE' AND pool_candidate_id IS NULL AND transcript_artifact_id IS NULL "
            "AND source_start_us = 0 AND source_end_us = 15000000 AND suggestion_preview_artifact_id IS NULL "
            "AND suggestion_qa_state = 'NOT_RUN') OR (selection_source <> 'WHOLE' "
            "AND pool_candidate_id IS NOT NULL AND transcript_artifact_id IS NOT NULL)",
            name="producer_inputs"),
        CheckConstraint("framing_policy IN ('FIT_BLUR', 'CENTER')", name="framing_policy_known"),
        CheckConstraint("preview_state IN ('PENDING', 'RENDERING', 'READY', 'FAILED')", name="preview_state_known"),
        CheckConstraint(f"rights_class_snapshot IN ({RIGHTS_CLASSES_SQL})", name="rights_class_snapshot_known"),
        CheckConstraint("rights_version_snapshot >= 1", name="rights_version_snapshot_positive"),
        CheckConstraint(f"review_state IN ({REVIEW_STATES_SQL})", name="review_state_known"),
        CheckConstraint("(review_state = 'NEW') = (current_review_decision_id IS NULL)", name="review_projection"),
        ForeignKeyConstraint(["current_edit_version_id", "id"],
                             ["edit_document_versions.id", "edit_document_versions.content_item_id"],
                             name="fk_content_items_current_edit_version", ondelete="RESTRICT", use_alter=True),
        ForeignKeyConstraint(["current_review_decision_id", "id"],
                             ["review_decisions.id", "review_decisions.content_item_id"],
                             name="fk_content_items_current_review_decision", ondelete="RESTRICT", use_alter=True),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    pipeline_run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="RESTRICT"), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    pool_candidate_id: Mapped[str | None] = mapped_column(String(32))
    source_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)     # SOURCE time domain, immutable
    source_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transcript_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    order_value: Mapped[float] = mapped_column(Float, nullable=False)           # hidden; never in a DTO
    selection_source: Mapped[str] = mapped_column(String(16), nullable=False)
    framing_policy: Mapped[str] = mapped_column(String(16), nullable=False)
    caption_preset_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    review_state: Mapped[str] = mapped_column(String(16), nullable=False)       # S1 writes NEW; S2 projects decisions
    current_edit_version_id: Mapped[str | None] = mapped_column(String(26))
    current_review_decision_id: Mapped[str | None] = mapped_column(String(26))
    preview_state: Mapped[str] = mapped_column(String(16), nullable=False)
    preview_job_id: Mapped[str | None] = mapped_column(String(26))
    preview_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suggestion_preview_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    suggestion_qa_state: Mapped[str] = mapped_column(String(16), nullable=False)
    suggestion_qa_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    rights_class_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    rights_version_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


# -- S2: EditDocument versions and review decisions (DECISIONS S2-EDITDOC-*) -------------------------------------------


class EditDocumentVersion(Base):
    """One immutable version of a ContentItem's EditDocument (S2-EDITDOC-01 .. 04).

    Never updated or deleted. ``payload`` is the typed snapshot, ``payload_sha256`` its canonical hash. Same-item and
    same-account integrity is structural: ``(content_item_id, account_id)`` references the item, ``based_on_version_id``
    references a version of the same item. ``(content_item_id, client_request_id)`` makes version creation idempotent.
    """

    __tablename__ = "edit_document_versions"
    __table_args__ = (
        UniqueConstraint("content_item_id", "version_no", name="uq_edit_document_versions_item_version"),
        UniqueConstraint("content_item_id", "client_request_id", name="uq_edit_document_versions_item_request"),
        UniqueConstraint("id", "content_item_id", name="uq_edit_document_versions_id_item"),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        CheckConstraint(f"kind IN ({EDIT_KINDS_SQL})", name="kind_known"),
        CheckConstraint("kind <> 'CLIP_EDIT' OR transcript_artifact_id IS NOT NULL", name="clip_edit_has_transcript"),
        CheckConstraint("kind <> 'WHOLE_COMPOSITION' OR transcript_artifact_id IS NULL", name="whole_has_no_transcript"),
        CheckConstraint("(client_request_id IS NULL) = (request_sha256 IS NULL)", name="request_identity_together"),
        ForeignKeyConstraint(["content_item_id", "account_id"], ["content_items.id", "content_items.account_id"],
                             name="fk_edit_document_versions_item_account", ondelete="RESTRICT"),
        ForeignKeyConstraint(["based_on_version_id", "content_item_id"],
                             ["edit_document_versions.id", "edit_document_versions.content_item_id"],
                             name="fk_edit_document_versions_based_on", ondelete="RESTRICT"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    content_item_id: Mapped[str] = mapped_column(String(26), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    schema: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False)
    transcript_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="RESTRICT"))
    based_on_version_id: Mapped[str | None] = mapped_column(String(26))
    client_request_id: Mapped[str | None] = mapped_column(String(64))
    request_sha256: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class ReviewDecision(Base):
    """One append-only human review decision about one EditDocument version (S2-EDITDOC-06, 09, 19).

    APPROVED / REJECTED rows may be the item's current decision; CLEARED is history only. The version and the subject
    artifact are same-item composite references; a REJECTED row needs a reason (OTHER needs a note).
    """

    __tablename__ = "review_decisions"
    __table_args__ = (
        UniqueConstraint("id", "content_item_id", name="uq_review_decisions_id_item"),
        Index("uq_review_decisions_id_item_edit", "id", "content_item_id", "edit_version_id", unique=True),
        Index("ix_review_decisions_item_decided", "content_item_id", "decided_at"),
        CheckConstraint(f"decision IN ({REVIEW_DECISIONS_SQL})", name="decision_known"),
        CheckConstraint("(decision = 'REJECTED') = (reason_code IS NOT NULL)", name="reason_iff_rejected"),
        CheckConstraint(f"reason_code IS NULL OR reason_code IN ({REJECT_REASONS_SQL})", name="reason_known"),
        CheckConstraint(f"coalesce(reason_code, '') <> 'OTHER' OR length(trim(coalesce(note, ''), {_BLANK})) > 0",
                        name="other_needs_note"),
        CheckConstraint("(subject_artifact_id IS NULL) = (subject_artifact_sha256 IS NULL)", name="subject_together"),
        CheckConstraint("decision <> 'APPROVED' OR subject_artifact_id IS NOT NULL", name="approved_has_subject"),
        ForeignKeyConstraint(["content_item_id", "account_id"], ["content_items.id", "content_items.account_id"],
                             name="fk_review_decisions_item_account", ondelete="RESTRICT"),
        ForeignKeyConstraint(["edit_version_id", "content_item_id"],
                             ["edit_document_versions.id", "edit_document_versions.content_item_id"],
                             name="fk_review_decisions_edit_version", ondelete="RESTRICT"),
        ForeignKeyConstraint(["subject_artifact_id", "content_item_id"], ["artifacts.id", "artifacts.content_item_id"],
                             name="fk_review_decisions_subject_artifact", ondelete="RESTRICT"),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True, default=new_ulid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    content_item_id: Mapped[str] = mapped_column(String(26), nullable=False)
    edit_version_id: Mapped[str] = mapped_column(String(26), nullable=False)
    edit_payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(500))
    subject_artifact_id: Mapped[str | None] = mapped_column(String(26))
    subject_artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    decided_by: Mapped[str] = mapped_column(String(40), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
