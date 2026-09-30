"""Configuration service: versions, seeding, resolving and freezing snapshots.

All functions take a Session and keep transactions short: callers commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from factory.backend.config.enums import ConfigLevel, OverrideScope
from factory.backend.config.files import load_account_files, load_global_layer
from factory.backend.config.models import validate_layer_keys
from factory.backend.config.resolver import ConfigLayer, ResolvedConfig, resolve
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.database.models import (
    Account,
    AuditLog,
    Campaign,
    Category,
    ConfigSnapshot,
    ConfigVersion,
    FeatureFlag,
    TopicOverride,
)

GLOBAL_ENTITY_ID = "global"

DEFAULT_FEATURE_FLAGS: dict[str, str] = {
    "micro_hook_v2": "Second-generation micro-hook extraction (spec §139)",
    "tracker_v2": "Second-generation subject tracker (spec §139)",
    "thumbnail_engine_v2": "Second-generation thumbnail engine (spec §139)",
}

OVERRIDE_DURATIONS: dict[OverrideScope, timedelta | None] = {
    OverrideScope.THIS_RUN_ONLY: None,
    OverrideScope.HOURS_24: timedelta(hours=24),
    OverrideScope.DAYS_7: timedelta(days=7),
    OverrideScope.UNTIL_DISABLED: None,
}


class ConfigServiceError(ValueError):
    pass


def latest_version(session: Session, level: ConfigLevel, entity_id: str) -> ConfigVersion | None:
    return session.scalars(
        select(ConfigVersion)
        .where(ConfigVersion.level == level.value, ConfigVersion.entity_id == entity_id)
        .order_by(ConfigVersion.version.desc())
        .limit(1)
    ).first()


def add_version(
    session: Session,
    level: ConfigLevel,
    entity_id: str,
    payload: dict[str, Any],
    *,
    source: str = "ui",
    note: str | None = None,
    actor: str = "user",
) -> ConfigVersion:
    """Append a new immutable version. Returns the existing latest one if nothing changed.

    Seeding compares against the latest *seed* version only: an unchanged file
    must never overwrite edits made later in the UI.
    """
    validate_layer_keys(payload)
    payload_hash = hash_payload(payload)
    latest = latest_version(session, level, entity_id)
    if latest is not None and latest.payload_hash == payload_hash:
        return latest
    if source == "seed" and latest is not None:
        last_seed = session.scalars(
            select(ConfigVersion)
            .where(ConfigVersion.level == level.value, ConfigVersion.entity_id == entity_id,
                   ConfigVersion.source == "seed")
            .order_by(ConfigVersion.version.desc())
            .limit(1)
        ).first()
        if last_seed is not None and last_seed.payload_hash == payload_hash:
            return latest
    number = 1 if latest is None else latest.version + 1
    row = ConfigVersion(
        level=level.value,
        entity_id=entity_id,
        version=number,
        payload=payload,
        payload_hash=payload_hash,
        source=source,
        note=note,
    )
    session.add(row)
    session.add(
        AuditLog(
            actor=actor,
            action="config.version.add",
            entity_type=level.value,
            entity_id=entity_id,
            detail={"version": number, "payload_hash": payload_hash, "source": source},
        )
    )
    return row


@dataclass(frozen=True)
class SeedReport:
    accounts_created: list[str]
    versions_added: int
    flags_added: int


def seed_from_files(session: Session, configs_dir) -> SeedReport:
    """Idempotent seed: creates missing accounts and records changed file layers as new versions."""
    before = session.scalar(select(func.count()).select_from(ConfigVersion)) or 0

    add_version(session, ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID, load_global_layer(configs_dir), source="seed", actor="seed")

    created: list[str] = []
    for account_file in load_account_files(configs_dir):
        account = session.scalars(select(Account).where(Account.slug == account_file.slug)).first()
        name = account_file.payload.get("account", {}).get("name", account_file.slug)
        if account is None:
            account = Account(slug=account_file.slug, name=name)
            session.add(account)
            session.flush()
            created.append(account_file.slug)
            session.add(
                AuditLog(actor="seed", action="account.create", entity_type="ACCOUNT", entity_id=account.id,
                         detail={"slug": account.slug})
            )
        row = add_version(session, ConfigLevel.ACCOUNT, account.id, account_file.payload, source="seed", actor="seed")
        session.flush()
        account.current_version = row.version
        account.name = name

    flags_added = 0
    for flag_name, description in DEFAULT_FEATURE_FLAGS.items():
        if session.get(FeatureFlag, flag_name) is None:
            session.add(FeatureFlag(name=flag_name, enabled=False, description=description))
            flags_added += 1

    session.flush()
    after = session.scalar(select(func.count()).select_from(ConfigVersion)) or 0
    return SeedReport(accounts_created=created, versions_added=after - before, flags_added=flags_added)


def create_override(
    session: Session,
    account: Account,
    *,
    scope: OverrideScope,
    topic: str | None = None,
    payload: dict[str, Any] | None = None,
    original_instruction: str | None = None,
    now: datetime | None = None,
) -> TopicOverride:
    """Temporary topic or one-time settings. A topic switches discovery to SPECIFIC_TOPIC."""
    now = now or utcnow()
    layer: dict[str, Any] = dict(payload or {})
    if topic:
        discovery = dict(layer.get("discovery", {}))
        discovery.setdefault("mode", "SPECIFIC_TOPIC")
        discovery["optional_topic"] = topic
        layer["discovery"] = discovery
    validate_layer_keys(layer)
    duration = OVERRIDE_DURATIONS[scope]
    override = TopicOverride(
        account_id=account.id,
        topic=topic,
        scope=scope.value,
        payload=layer,
        original_instruction=original_instruction,
        expires_at=(now + duration) if duration else None,
    )
    session.add(override)
    session.flush()
    return override


def active_overrides(session: Session, account_id: str, now: datetime) -> list[TopicOverride]:
    return list(
        session.scalars(
            select(TopicOverride)
            .where(
                TopicOverride.account_id == account_id,
                TopicOverride.disabled_at.is_(None),
                TopicOverride.consumed_at.is_(None),
                or_(TopicOverride.expires_at.is_(None), TopicOverride.expires_at > now),
            )
            .order_by(TopicOverride.created_at)
        )
    )


def _layer_from_version(level: ConfigLevel, row: ConfigVersion) -> ConfigLayer:
    return ConfigLayer(level=level, entity_id=row.entity_id, version=row.version, payload=row.payload)


def resolve_for_account(
    session: Session,
    account_slug: str,
    *,
    category_slug: str | None = None,
    campaign_slug: str | None = None,
    override_ids: list[str] | None = None,
    include_active_overrides: bool = True,
    now: datetime | None = None,
) -> tuple[Account, ResolvedConfig]:
    now = now or utcnow()
    account = session.scalars(select(Account).where(Account.slug == account_slug)).first()
    if account is None:
        raise ConfigServiceError(f"unknown account: {account_slug}")

    layers: list[ConfigLayer] = []
    global_row = latest_version(session, ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID)
    if global_row is not None:
        layers.append(_layer_from_version(ConfigLevel.GLOBAL, global_row))

    account_row = latest_version(session, ConfigLevel.ACCOUNT, account.id)
    if account_row is None:
        raise ConfigServiceError(f"account {account_slug} has no configuration")
    layers.append(_layer_from_version(ConfigLevel.ACCOUNT, account_row))

    if category_slug:
        category = session.scalars(
            select(Category).where(Category.account_id == account.id, Category.slug == category_slug)
        ).first()
        if category is None:
            raise ConfigServiceError(f"unknown category {category_slug} in {account_slug}")
        row = latest_version(session, ConfigLevel.CATEGORY, category.id)
        if row is not None:
            layers.append(_layer_from_version(ConfigLevel.CATEGORY, row))

    if campaign_slug:
        campaign = session.scalars(
            select(Campaign).where(Campaign.account_id == account.id, Campaign.slug == campaign_slug)
        ).first()
        if campaign is None:
            raise ConfigServiceError(f"unknown campaign {campaign_slug} in {account_slug}")
        row = latest_version(session, ConfigLevel.CAMPAIGN, campaign.id)
        if row is not None:
            layers.append(_layer_from_version(ConfigLevel.CAMPAIGN, row))

    overrides: list[TopicOverride] = []
    if include_active_overrides:
        overrides.extend(active_overrides(session, account.id, now))
    for override_id in override_ids or []:
        override = session.get(TopicOverride, override_id)
        if override is None or override.account_id != account.id:
            raise ConfigServiceError(f"unknown override {override_id} for {account_slug}")
        if override not in overrides:
            overrides.append(override)
    for override in overrides:
        layers.append(
            ConfigLayer(
                level=ConfigLevel.OVERRIDE,
                entity_id=override.id,
                version=1,
                payload=override.payload,
                expires_at=override.expires_at,
            )
        )

    return account, resolve(layers, now)


def freeze_snapshot(session: Session, account: Account, resolved: ResolvedConfig) -> ConfigSnapshot:
    """Persist the effective config for a job. Identical snapshots are stored once."""
    existing = session.scalars(
        select(ConfigSnapshot).where(ConfigSnapshot.snapshot_hash == resolved.snapshot_hash)
    ).first()
    if existing is not None:
        return existing
    snapshot = ConfigSnapshot(
        account_id=account.id,
        snapshot_hash=resolved.snapshot_hash,
        config_hash=resolved.config_hash,
        config=resolved.config_json,
        sources=resolved.sources,
    )
    session.add(snapshot)
    session.flush()
    return snapshot
