"""Connections, AI providers, costs and content — what exists today, honestly reported."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from factory.backend.api import deps
from factory.backend.services import integrations_service as integ
from factory.backend.services.account_service import list_accounts
from factory.backend.services.config_service import GLOBAL_ENTITY_ID, latest_version
from factory.backend.config.enums import ConfigLevel

router = APIRouter(prefix="/api", tags=["integrations"])

EngineDep = Annotated[Engine, Depends(deps.engine)]
ReadSession = Annotated[Session, Depends(deps.read_session)]


class RoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["LOCAL_FIRST", "CLOUD_FIRST", "LOCAL_ONLY", "CLOUD_ONLY", "HYBRID"]


@router.get("/connections")
def connections(session: ReadSession) -> list[dict[str, Any]]:
    return integ.connections(list_accounts(session))


@router.get("/providers")
def providers(session: ReadSession, engine: EngineDep) -> dict[str, Any]:
    row = latest_version(session, ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID)
    roles = (row.payload.get("ai") if row else None) or {}
    return integ.providers(engine, {k: str(v) for k, v in roles.items()})


@router.put("/providers/routing")
def set_routing(body: RoutingRequest, engine: EngineDep) -> dict[str, Any]:
    return integ.set_routing(engine, body.mode)


@router.get("/costs")
def costs(session: ReadSession) -> dict[str, Any]:
    accounts = list_accounts(session)
    return {
        "tracking_available": False,
        "reason": "Cost entries are recorded once paid AI providers are connected (Phase 5).",
        "spent_today_usd": None,
        "accounts": [{"slug": a["slug"], "name": a["name"], "budgets": a["budgets"]} for a in accounts],
    }


@router.get("/content")
def content() -> dict[str, Any]:
    return {
        "items": [],
        "tracking_available": False,
        "reason": "Content is created by the rendering pipeline (Phases 8–10). Nothing has been produced yet.",
    }
