"""Accounts and discovery configuration (spec §9–18)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from factory.backend.api import deps
from factory.backend.config.enums import DiscoveryMode, EntityStatus, OverrideScope, SourceType
from factory.backend.services import account_service as svc
from factory.backend.services import youtube_channels as channels
from factory.backend.services.config_service import ConfigServiceError
from factory.backend.services.youtube_google import VerificationError
from factory.backend.services.youtube_verification import ChannelVerification

router = APIRouter(prefix="/api/accounts", tags=["accounts"])

ReadSession = Annotated[Session, Depends(deps.read_session)]
WriteSession = Annotated[Session, Depends(deps.short_write_session)]

Words = list[Annotated[str, Field(min_length=1, max_length=80)]]


class DiscoveryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["AUTO_DISCOVERY", "TREND_WATCH"] | None = None
    source_types: list[SourceType] | None = Field(default=None, min_length=1)
    freshness_days: int | None = Field(default=None, ge=1, le=365)
    candidate_limit: int | None = Field(default=None, ge=1, le=500)
    languages: list[Annotated[str, Field(min_length=2, max_length=8)]] | None = Field(default=None, min_length=1)
    keywords: Words | None = Field(default=None, max_length=50)
    negative_keywords: Words | None = Field(default=None, max_length=50)
    daily_target: int | None = Field(default=None, ge=0, le=100)


class TopicRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1, max_length=120)
    scope: OverrideScope = OverrideScope.THIS_RUN_ONLY
    keywords: Words | None = Field(default=None, max_length=50)
    negative_keywords: Words | None = Field(default=None, max_length=50)
    source_types: list[SourceType] | None = None


class ManualSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=1, max_length=svc.MAX_INSTRUCTION_CHARS)


class StatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ACTIVE", "PAUSED"]


def _call(fn, *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except (svc.AccountNotFound, channels.ChannelNotFound) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConfigServiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("")
def list_accounts(session: ReadSession) -> list[dict[str, Any]]:
    return svc.list_accounts(session)


@router.get("/{slug}")
def get_account(slug: str, session: ReadSession) -> dict[str, Any]:
    return _call(svc.get_account, session, slug)


@router.get("/{slug}/effective-config")
def effective_config(slug: str, session: ReadSession) -> dict[str, Any]:
    """Preview only: nothing is frozen until a job is created."""
    from factory.backend.services.config_service import resolve_for_account

    try:
        _account, resolved = resolve_for_account(session, slug)
    except ConfigServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"config": resolved.config_json, "config_hash": resolved.config_hash, "sources": resolved.sources}


@router.put("/{slug}/discovery")
def update_discovery(slug: str, body: DiscoveryUpdate, session: WriteSession) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True, mode="json")
    if not changes:
        raise HTTPException(status_code=422, detail="nothing to change")
    return _call(svc.update_discovery, session, slug, changes)


@router.post("/{slug}/topic")
def set_topic(slug: str, body: TopicRequest, session: WriteSession) -> dict[str, Any]:
    return _call(svc.set_topic, session, slug, topic=body.topic, scope=body.scope, keywords=body.keywords,
                 negative_keywords=body.negative_keywords,
                 source_types=[s.value for s in body.source_types] if body.source_types else None)


@router.post("/{slug}/manual-search")
def manual_search(slug: str, body: ManualSearchRequest, session: WriteSession) -> dict[str, Any]:
    return _call(svc.create_manual_search, session, slug, instruction=body.instruction)


@router.delete("/{slug}/overrides/{override_id}")
def disable_override(slug: str, override_id: str, session: WriteSession) -> dict[str, Any]:
    return _call(svc.disable_override, session, slug, override_id)


@router.post("/{slug}/status")
def set_status(slug: str, body: StatusRequest, session: WriteSession) -> dict[str, Any]:
    return _call(svc.set_status, session, slug, EntityStatus(body.status))


class YouTubeChannelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=24, max_length=24, pattern=r"^UC[A-Za-z0-9_-]{22}$")


def _verification(request: Request) -> ChannelVerification:
    return request.app.state.youtube_verification


Verification = Annotated[ChannelVerification, Depends(_verification)]
DbEngine = Annotated[Engine, Depends(deps.engine)]


@router.get("/{slug}/youtube-channels")
def youtube_channels(slug: str, engine: DbEngine, verification: Verification) -> dict[str, Any]:
    rows = _call(channels.list_channels, engine, slug)["channels"]
    return {"channels": [verification.status(row) for row in rows]}


@router.post("/{slug}/youtube-channels")
def save_youtube_channel(slug: str, body: YouTubeChannelRequest, engine: DbEngine, verification: Verification) -> dict[str, Any]:
    return verification.status(_call(channels.save_channel, engine, slug, body.channel_id))


@router.get("/{slug}/youtube-channels/{connection_id}")
def read_youtube_channel(slug: str, connection_id: str, engine: DbEngine, verification: Verification) -> dict[str, Any]:
    return verification.status(_call(channels.read_channel, engine, slug, connection_id))


@router.put("/{slug}/youtube-channels/{connection_id}/selection")
def select_youtube_channel(slug: str, connection_id: str, engine: DbEngine, verification: Verification) -> dict[str, Any]:
    return verification.status(_call(channels.select_channel, engine, slug, connection_id))


@router.post("/{slug}/youtube-channels/{connection_id}/verification")
def verify_youtube_channel(slug: str, connection_id: str, verification: Verification) -> dict[str, Any]:
    try:
        return _call(verification.verify, slug, connection_id)
    except VerificationError as exc:
        if exc.code == "CHANNEL_QUOTA_EXHAUSTED":
            raise HTTPException(status_code=429, detail={"code": exc.code}) from None
        status = 503 if exc.code in {"GOOGLE_UNAVAILABLE", "STORE_UNAVAILABLE", "CLIENT_NOT_CONFIGURED"} else 409
        raise HTTPException(status_code=status, detail={"code": exc.code}) from None
