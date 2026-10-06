"""AI providers and role routing, platform connections, costs, content, UI preferences."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from factory.backend.ai.roles import RoutingError, set_role_model
from factory.backend.api import deps
from factory.backend.config.enums import ConfigLevel
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state
from factory.backend.services import integrations_service as integ
from factory.backend.services.account_service import list_accounts
from factory.backend.services.config_service import GLOBAL_ENTITY_ID, latest_version
from factory.backend.services.costs_service import costs_today
from factory.backend.settings import Settings

router = APIRouter(prefix="/api", tags=["integrations"])

EngineDep = Annotated[Engine, Depends(deps.engine)]
ReadSession = Annotated[Session, Depends(deps.read_session)]
SettingsDep = Annotated[Settings, Depends(deps.settings)]

UI_PREFS_KEY = "ui.preferences"
DEFAULT_UI_LANGUAGE = "ru"   # a fresh installation opens in Russian (Phase 4.1)


class RoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["CLOUD_ONLY", "CLOUD_FIRST", "HYBRID", "LOCAL_FIRST", "LOCAL_ONLY"]


class RoleModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str | None = Field(default=None, max_length=141)   # null = back to the default


class UiPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["ru", "en"]


@router.get("/connections")
def connections(session: ReadSession) -> list[dict[str, Any]]:
    return integ.connections(list_accounts(session))


@router.get("/providers")
def providers(settings: SettingsDep, engine: EngineDep) -> dict[str, Any]:
    return integ.providers(settings, engine)


@router.put("/providers/routing")
def set_routing(body: RoutingRequest, engine: EngineDep) -> dict[str, Any]:
    return integ.set_routing_mode(engine, body.mode, actor="ui")


@router.put("/providers/roles/{role}")
def set_role(role: str, body: RoleModelRequest, settings: SettingsDep, engine: EngineDep) -> dict[str, Any]:
    try:
        return set_role_model(engine, settings.configs_dir, role, body.model, actor="ui")
    except RoutingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/costs")
def costs(session: ReadSession) -> dict[str, Any]:
    row = latest_version(session, ConfigLevel.GLOBAL, GLOBAL_ENTITY_ID)
    tz_name = ((row.payload.get("account") if row else None) or {}).get("timezone", "Asia/Tashkent")
    accounts = list_accounts(session)
    return {
        "today": costs_today(session, tz_name),
        "paid_calls_enabled": False,
        "accounts": [{"slug": a["slug"], "name": a["name"], "budgets": a["budgets"]} for a in accounts],
    }


@router.get("/content")
def content() -> dict[str, Any]:
    return {"items": [], "tracking_available": False}


@router.get("/ui/preferences")
def get_ui_preferences(engine: EngineDep) -> dict[str, Any]:
    with engine.connect() as conn:
        prefs = read_state(conn, UI_PREFS_KEY) or {}
    return {"language": prefs.get("language", DEFAULT_UI_LANGUAGE)}


@router.put("/ui/preferences")
def set_ui_preferences(body: UiPreferences, engine: EngineDep) -> dict[str, Any]:
    with write_transaction(engine) as conn:
        write_state(conn, UI_PREFS_KEY, {"language": body.language}, actor="ui")
    return {"language": body.language}
