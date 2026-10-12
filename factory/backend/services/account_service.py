"""Account views and edits for the Control Center (Phase 4).

Edits never modify a stored version: each one appends a new immutable
ACCOUNT config version (spec §22) or a temporary topic override (spec §16).
Every edit is validated by resolving the full effective config before it is
stored, so the UI cannot save a config the engine would reject.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.config.enums import ConfigLevel, DiscoveryMode, EntityStatus, OverrideScope
from factory.backend.config.models import DiscoverySection
from factory.backend.config.resolver import ConfigLayer, ResolveError, resolve
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Account, AuditLog, TopicOverride
from factory.backend.services.config_service import (
    GLOBAL_ENTITY_ID,
    ConfigServiceError,
    active_overrides,
    add_version,
    create_override,
    latest_version,
    resolve_for_account,
)

# Modes an account keeps permanently. SPECIFIC_TOPIC and MANUAL_SEARCH are
# temporary requests stored as overrides, so a one-off search never needs a
# permanent category or campaign (spec §16, §18).
PERSISTENT_MODES = frozenset({DiscoveryMode.AUTO_DISCOVERY, DiscoveryMode.TREND_WATCH})

EDITABLE_DISCOVERY_FIELDS = frozenset({
    "mode", "source_types", "freshness_days", "candidate_limit", "languages", "keywords", "negative_keywords",
    "daily_target",
})

MAX_INSTRUCTION_CHARS = 1000


class AccountNotFound(ConfigServiceError):
    pass


def _account(session: Session, slug: str) -> Account:
    account = session.scalars(select(Account).where(Account.slug == slug)).first()
    if account is None:
        raise AccountNotFound(f"unknown account: {slug}")
    return account


def override_view(o: TopicOverride) -> dict[str, Any]:
    mode = (o.payload.get("discovery") or {}).get("mode")
    return {
        "id": o.id,
        "topic": o.topic,
        "scope": o.scope,
        "mode": mode,
        "instruction": o.original_instruction,
        "created_at": o.created_at.isoformat(),
        "expires_at": o.expires_at.isoformat() if o.expires_at else None,
        "payload": o.payload,
    }


def account_view(session: Session, account: Account, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    _a, resolved = resolve_for_account(session, account.slug, now=now)
    cfg = resolved.config
    base_mode = _base_discovery(session, account, now).mode
    return {
        "id": account.id,
        "slug": account.slug,
        "name": account.name,
        "status": account.status,
        "config_version": account.current_version,
        "niche": cfg.account.broad_niche,
        "language": cfg.account.language,
        "timezone": cfg.account.timezone,
        "platforms": [p.value for p in cfg.account.platforms],
        "daily_target": cfg.account.daily_target,
        # No content tables exist before rendering (Phase 9-10), so nothing was produced today.
        "produced_today": 0,
        "approval_mode": cfg.account.approval_mode.value,
        "discovery": {**resolved.config_json["discovery"], "base_mode": base_mode.value},
        "branding": resolved.config_json["branding"],
        "subtitles": resolved.config_json["subtitles"],
        "publishing": resolved.config_json["publishing"],
        "budgets": resolved.config_json["budgets"],
        "ai": resolved.config_json["ai"],
        "overrides": [override_view(o) for o in active_overrides(session, account.id, now)],
        "config_hash": resolved.config_hash,
        "sources": resolved.sources,
    }


def list_accounts(session: Session) -> list[dict[str, Any]]:
    now = utcnow()
    rows = session.scalars(select(Account).where(Account.status != EntityStatus.ARCHIVED.value)
                           .order_by(Account.slug)).all()
    return [account_view(session, a, now=now) for a in rows]


def get_account(session: Session, slug: str) -> dict[str, Any]:
    return account_view(session, _account(session, slug))


def _base_discovery(session: Session, account: Account, now: datetime) -> DiscoverySection:
    """Discovery config without temporary overrides: what the account falls back to."""
    _a, resolved = resolve_for_account(session, account.slug, include_active_overrides=False, now=now)
    return resolved.config.discovery


def update_discovery(session: Session, slug: str, changes: dict[str, Any], *, actor: str = "ui") -> dict[str, Any]:
    """Store permanent discovery settings as a new ACCOUNT config version."""
    account = _account(session, slug)
    unknown = set(changes) - EDITABLE_DISCOVERY_FIELDS
    if unknown:
        raise ConfigServiceError(f"not editable here: {', '.join(sorted(unknown))}")
    if "mode" in changes and DiscoveryMode(changes["mode"]) not in PERSISTENT_MODES:
        raise ConfigServiceError(
            f"{changes['mode']} is a temporary request: set a topic or a manual search instead"
        )
    latest = latest_version(session, ConfigLevel.ACCOUNT, account.id)
    if latest is None:
        raise ConfigServiceError(f"account {slug} has no configuration")
    payload = copy.deepcopy(latest.payload)
    changes = dict(changes)
    if "daily_target" in changes:   # "Create N Shorts" lives in the account section
        payload.setdefault("account", {})["daily_target"] = changes.pop("daily_target")
    if changes:
        payload.setdefault("discovery", {}).update(changes)
    _validate(session, payload)
    row = add_version(session, ConfigLevel.ACCOUNT, account.id, payload, source="ui", actor=actor,
                      note="discovery settings")
    session.flush()
    account.current_version = row.version
    return account_view(session, account)


def set_topic(
    session: Session,
    slug: str,
    *,
    topic: str,
    scope: OverrideScope,
    keywords: list[str] | None = None,
    negative_keywords: list[str] | None = None,
    source_types: list[str] | None = None,
    actor: str = "ui",
) -> dict[str, Any]:
    """Temporary SPECIFIC_TOPIC. When it ends, the account falls back to its own mode."""
    account = _account(session, slug)
    topic = topic.strip()
    if not topic:
        raise ConfigServiceError("topic must not be empty")
    discovery: dict[str, Any] = {}
    if keywords:
        discovery["keywords"] = keywords
    if negative_keywords:
        discovery["negative_keywords"] = negative_keywords
    if source_types:
        discovery["source_types"] = source_types
    payload = {"discovery": discovery} if discovery else None
    override = create_override(session, account, scope=scope, topic=topic, payload=payload)
    _validate_account(session, account)
    session.add(AuditLog(actor=actor, action="discovery.topic.set", entity_type="ACCOUNT", entity_id=account.id,
                         detail={"override_id": override.id, "topic": topic, "scope": scope.value}))
    return account_view(session, account)


def create_manual_search(session: Session, slug: str, *, instruction: str, actor: str = "ui") -> dict[str, Any]:
    """One-time natural-language request (spec §17).

    The text is stored as data for a later query generator (not built in Phase 5); it is
    never executed and never interpreted as a command.
    """
    account = _account(session, slug)
    instruction = instruction.strip()
    if not instruction:
        raise ConfigServiceError("describe what the factory should find")
    if len(instruction) > MAX_INSTRUCTION_CHARS:
        raise ConfigServiceError(f"keep the request under {MAX_INSTRUCTION_CHARS} characters")
    override = create_override(session, account, scope=OverrideScope.THIS_RUN_ONLY,
                               payload={"discovery": {"mode": DiscoveryMode.MANUAL_SEARCH.value}},
                               original_instruction=instruction)
    _validate_account(session, account)
    session.add(AuditLog(actor=actor, action="discovery.manual_search.create", entity_type="ACCOUNT",
                         entity_id=account.id, detail={"override_id": override.id}))
    return account_view(session, account)


def disable_override(session: Session, slug: str, override_id: str, *, actor: str = "ui") -> dict[str, Any]:
    account = _account(session, slug)
    override = session.get(TopicOverride, override_id)
    if override is None or override.account_id != account.id:
        raise ConfigServiceError(f"unknown override {override_id} for {slug}")
    if override.disabled_at is None:
        override.disabled_at = utcnow()
        session.add(AuditLog(actor=actor, action="discovery.override.disable", entity_type="ACCOUNT",
                             entity_id=account.id, detail={"override_id": override_id}))
        session.flush()
    return account_view(session, account)


def set_status(session: Session, slug: str, status: EntityStatus, *, actor: str = "ui") -> dict[str, Any]:
    if status not in (EntityStatus.ACTIVE, EntityStatus.PAUSED):
        raise ConfigServiceError("status must be ACTIVE or PAUSED")
    account = _account(session, slug)
    if account.status != status.value:
        session.add(AuditLog(actor=actor, action="account.status", entity_type="ACCOUNT", entity_id=account.id,
                             detail={"from": account.status, "to": status.value}))
        account.status = status.value
        session.flush()
    return account_view(session, account)


def _validate(session: Session, account_payload: dict[str, Any]) -> None:
    layers = []
    global_row = latest_version(session, ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID)
    if global_row is not None:
        layers.append(ConfigLayer(ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID, global_row.version, global_row.payload))
    layers.append(ConfigLayer(ConfigLevel.ACCOUNT, "candidate", 0, account_payload))
    try:
        resolve(layers, utcnow())
    except (ResolveError, ValueError) as exc:
        raise ConfigServiceError(_first_error(exc)) from exc


def _validate_account(session: Session, account: Account) -> None:
    try:
        resolve_for_account(session, account.slug)
    except (ResolveError, ValueError) as exc:
        raise ConfigServiceError(_first_error(exc)) from exc


def _first_error(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            first = errors()[0]
            where = ".".join(str(p) for p in first.get("loc", ()))
            return f"{where}: {first.get('msg')}" if where else str(first.get("msg"))
        except Exception:  # noqa: BLE001
            pass
    return str(exc)
