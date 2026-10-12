"""DiscoveryProfile: what one Content Account asks Discovery to look for (spec §18, §18A).

Phase 5: intent CLIP_SOURCE, provider YOUTUBE. A profile is a list of plain
search queries plus filters and its share of the daily search-call budget
(§29A: the budget is allocated per profile). The Query Generator (§24) is a
later phase, so queries are what the person typed, pre-filled from the
account's broad niche and keywords: an account never has to name a topic (§10).

Every change is an audited command (spec §123A) with an optimistic version
check (§122A): a stale form cannot overwrite a newer profile.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import Connection, Engine, func, insert, select, update
from sqlalchemy.orm import Session

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, DiscoveryProfile
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.quota import SEARCH_BUCKET
from factory.backend.services import audit

_profiles = DiscoveryProfile.__table__

INTENT = "CLIP_SOURCE"
PROVIDER = "YOUTUBE"
STATUSES = ("ACTIVE", "PAUSED", "ARCHIVED")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
HHMM_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
MAX_PROFILES_PER_ACCOUNT = 10


class ProfileError(Exception):
    """A profile command was refused. ``code`` is stable; the message is safe to show."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _plain(value: str, *, limit: int, what: str) -> str:
    text = " ".join(value.split())
    if not text:
        raise ValueError(f"{what} cannot be empty")
    if len(text) > limit:
        raise ValueError(f"{what} is longer than {limit} characters")
    if any(ord(ch) < 32 for ch in text):
        raise ValueError(f"{what} contains control characters")
    return text


class ProfileParams(BaseModel):
    """The search plan. Validated the same way for the UI, the API and stored rows."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    queries: tuple[str, ...] = Field(min_length=1, max_length=10)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2}$")       # relevance language
    region: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")         # ISO 3166-1 alpha-2
    freshness_days: int = Field(default=7, ge=1, le=365)
    duration: Literal["any", "short", "medium", "long"] = "any"
    order: Literal["relevance", "date", "viewCount"] = "relevance"
    results_per_query: int = Field(default=25, ge=1, le=50)
    pages_per_query: int = Field(default=1, ge=1, le=5)
    daily_search_allocation: int = Field(default=20, ge=1, le=100)
    min_views: int = Field(default=0, ge=0, le=10**12)
    negative_keywords: tuple[str, ...] = Field(default=(), max_length=30)
    excluded_channel_ids: tuple[str, ...] = Field(default=(), max_length=50)
    schedule: Literal["MANUAL", "DAILY"] = "MANUAL"
    schedule_time: str = "09:00"            # HH:MM in the account's time zone, for DAILY

    @field_validator("queries")
    @classmethod
    def _queries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        out: list[str] = []
        for q in value:
            text = _plain(q, limit=100, what="a query")
            if text.lower() not in (x.lower() for x in out):
                out.append(text)
        return tuple(out)

    @field_validator("negative_keywords")
    @classmethod
    def _negatives(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(_plain(k, limit=60, what="a negative keyword").lower() for k in value))

    @field_validator("excluded_channel_ids")
    @classmethod
    def _channels(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for c in value:
            if not CHANNEL_ID_RE.fullmatch(c):
                raise ValueError("excluded channels must be YouTube channel IDs (UC + 22 characters)")
        return tuple(dict.fromkeys(value))

    @field_validator("schedule_time")
    @classmethod
    def _time(cls, value: str) -> str:
        if not HHMM_RE.fullmatch(value):
            raise ValueError("schedule_time must be HH:MM")
        return value

    @model_validator(mode="after")
    def _calls_fit(self) -> ProfileParams:
        if len(self.queries) * self.pages_per_query > self.daily_search_allocation:
            raise ValueError("one run needs more search calls (queries x pages) than the profile's daily allocation")
        return self

    def search_calls_per_run(self) -> int:
        return len(self.queries) * self.pages_per_query


def _clean(value: str) -> str:
    return " ".join("".join(ch for ch in value if ord(ch) >= 32).split())


def check_limits(params: ProfileParams, cfg: YouTubeConfig) -> None:
    """The versioned config bounds every run (configs/youtube.toml [limits])."""
    limits = cfg.limits
    if len(params.queries) > limits.max_queries:
        raise ProfileError("TOO_MANY_QUERIES", f"At most {limits.max_queries} queries per profile.")
    if params.pages_per_query > limits.max_pages_per_query:
        raise ProfileError("TOO_MANY_PAGES", f"At most {limits.max_pages_per_query} result pages per query.")
    if params.results_per_query > limits.max_results_per_page:
        raise ProfileError("TOO_MANY_RESULTS", f"At most {limits.max_results_per_page} results per page.")
    allowance = cfg.buckets[SEARCH_BUCKET].factory_allowance_per_day
    if params.daily_search_allocation > allowance:
        raise ProfileError("ALLOCATION_TOO_LARGE",
                           f"The daily search allocation cannot exceed the Factory's allowance ({allowance}).")


def parse_params(raw: Any, cfg: YouTubeConfig) -> ProfileParams:
    try:
        params = ProfileParams.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise ProfileError("INVALID_PARAMS", f"{where}: {first.get('msg', 'invalid')}" if where
                           else str(first.get("msg", "invalid"))) from None
    check_limits(params, cfg)
    return params


def default_params(session: Session, account: Account, cfg: YouTubeConfig) -> ProfileParams:
    """A starting plan from the account's own discovery settings (no topic needed, spec §10).

    Lenient: the account settings allow longer texts than a profile does, so a
    too-long query is shortened and a too-long phrase to avoid is left out,
    rather than leaving the account with no starting plan at all.
    """
    from factory.backend.services.config_service import resolve_for_account

    _a, resolved = resolve_for_account(session, account.slug, include_active_overrides=False)
    disc = resolved.config.discovery
    queries = [q[:100].strip() for q in (_clean(x) for x in [resolved.config.account.broad_niche, *disc.keywords])
               if q]
    language = next((lang for lang in disc.languages if re.fullmatch(r"[a-z]{2}", lang)), None)
    allocation = min(20, cfg.buckets[SEARCH_BUCKET].factory_allowance_per_day)
    queries = queries[: max(1, min(cfg.limits.max_queries, allocation))] or [account.name[:100]]
    negatives = [k for k in (_clean(x) for x in disc.negative_keywords) if k and len(k) <= 60]
    return parse_params({
        "queries": queries, "language": language, "freshness_days": min(disc.freshness_days, 365),
        "negative_keywords": negatives[:30], "min_views": disc.min_views,
        "excluded_channel_ids": [c for c in disc.excluded_channels if CHANNEL_ID_RE.fullmatch(c)][:50],
        "results_per_query": min(25, cfg.limits.max_results_per_page), "daily_search_allocation": allocation,
    }, cfg)


# -- reads --------------------------------------------------------------------------------


def profile_view(row: Any) -> dict[str, Any]:
    return {
        "id": row.id, "account_id": row.account_id, "name": row.name, "intent": row.intent,
        "provider": row.provider, "status": row.status, "params": row.params, "version": row.version,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


def list_profiles(conn: Connection, account_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
    query = select(_profiles).where(_profiles.c.account_id == account_id)
    if not include_archived:
        query = query.where(_profiles.c.status != "ARCHIVED")
    return [profile_view(r) for r in conn.execute(query.order_by(_profiles.c.created_at)).all()]


def get_profile(conn: Connection, account_id: str, profile_id: str) -> Any:
    row = conn.execute(select(_profiles).where(_profiles.c.id == profile_id,
                                               _profiles.c.account_id == account_id)).first()
    if row is None:
        raise ProfileError("PROFILE_NOT_FOUND", "No such discovery profile for this account.", status=404)
    return row


def allocated(conn: Connection, *, excluding: str | None = None) -> int:
    """Search calls per day promised to ACTIVE profiles, factory-wide."""
    rows = conn.execute(select(_profiles.c.id, _profiles.c.params).where(_profiles.c.status == "ACTIVE")).all()
    return sum(int((r.params or {}).get("daily_search_allocation", 0)) for r in rows if r.id != excluding)


def _check_allocation(conn: Connection, cfg: YouTubeConfig, params: ProfileParams, *, excluding: str | None) -> None:
    allowance = cfg.buckets[SEARCH_BUCKET].factory_allowance_per_day
    others = allocated(conn, excluding=excluding)
    if others + params.daily_search_allocation > allowance:
        raise ProfileError(
            "ALLOCATION_EXCEEDS_ALLOWANCE",
            f"Active profiles already have {others} of the Factory's {allowance} daily search calls; "
            f"this profile asks for {params.daily_search_allocation}. Lower an allocation or pause a profile.",
            status=409)


def _name(value: str) -> str:
    try:
        return _plain(value, limit=80, what="the name")
    except ValueError as exc:
        raise ProfileError("INVALID_NAME", str(exc)) from None


# -- commands -----------------------------------------------------------------------------


def create_profile(engine: Engine, cfg: YouTubeConfig, *, account_id: str, name: str, params: Any,
                   actor: str, now: datetime | None = None) -> dict[str, Any]:
    parsed = parse_params(params, cfg)
    name = _name(name)
    now = now or utcnow()
    with write_transaction(engine) as conn:
        count = conn.execute(select(func.count()).select_from(_profiles).where(
            _profiles.c.account_id == account_id, _profiles.c.status != "ARCHIVED")).scalar_one()
        if count >= MAX_PROFILES_PER_ACCOUNT:
            raise ProfileError("TOO_MANY_PROFILES", f"An account has at most {MAX_PROFILES_PER_ACCOUNT} profiles.",
                               status=409)
        _check_allocation(conn, cfg, parsed, excluding=None)
        profile_id = new_ulid()
        stored = parsed.model_dump(mode="json")
        conn.execute(insert(_profiles).values(
            id=profile_id, account_id=account_id, name=name, intent=INTENT, provider=PROVIDER, status="ACTIVE",
            params=stored, version=1, created_at=now, updated_at=now))
        audit.record(conn, actor=actor, action="discovery.profile.create", entity_type="DISCOVERY_PROFILE",
                     entity_id=profile_id, detail={"account_id": account_id, "name": name, "params": stored})
        return profile_view(get_profile(conn, account_id, profile_id))


def update_profile(engine: Engine, cfg: YouTubeConfig, *, account_id: str, profile_id: str, expected_version: int,
                   actor: str, name: str | None = None, params: Any = None, status: str | None = None,
                   now: datetime | None = None) -> dict[str, Any]:
    if status is not None and status not in STATUSES:
        raise ProfileError("INVALID_STATUS", "Status must be ACTIVE, PAUSED or ARCHIVED.")
    parsed = parse_params(params, cfg) if params is not None else None
    new_name = _name(name) if name is not None else None
    now = now or utcnow()
    with write_transaction(engine) as conn:
        row = get_profile(conn, account_id, profile_id)
        if row.version != expected_version:
            raise ProfileError("VERSION_CONFLICT", "The profile changed since it was loaded; reload and try again.",
                               status=409)
        if row.status == "ARCHIVED":
            raise ProfileError("PROFILE_ARCHIVED", "An archived profile cannot be changed.", status=409)
        changes: dict[str, Any] = {}
        if new_name is not None and new_name != row.name:
            changes["name"] = new_name
        if parsed is not None:
            stored = parsed.model_dump(mode="json")
            if stored != row.params:
                changes["params"] = stored
        if status is not None and status != row.status:
            changes["status"] = status
        if not changes:
            return profile_view(row)
        final_status = changes.get("status", row.status)
        final_params = parsed if parsed is not None else ProfileParams.model_validate(row.params)
        if final_status == "ACTIVE":
            _check_allocation(conn, cfg, final_params, excluding=profile_id)
        conn.execute(update(_profiles).where(_profiles.c.id == profile_id, _profiles.c.version == expected_version)
                     .values(**changes, version=row.version + 1, updated_at=now))
        audit.record(conn, actor=actor, action="discovery.profile.update", entity_type="DISCOVERY_PROFILE",
                     entity_id=profile_id, detail={
                         "account_id": account_id, "from_version": row.version, "to_version": row.version + 1,
                         "changes": {k: {"from": getattr(row, k), "to": v} for k, v in changes.items()}})
        return profile_view(get_profile(conn, account_id, profile_id))
