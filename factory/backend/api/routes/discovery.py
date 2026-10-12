"""Discovery for one account (spec §18, §18A, §29A): profiles, runs, results.

All routes live under the account's URL key, so a request can only ever see
or change that account's profiles, runs and results. Errors carry a stable
``code`` and Factory wording; nothing from YouTube's error bodies is passed on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from factory.backend.api import deps
from factory.backend.discovery import profiles as profile_svc
from factory.backend.discovery import runs as run_svc
from factory.backend.discovery import service as svc
from factory.backend.discovery.config import youtube_config
from factory.backend.jobs.queue import JobQueue
from factory.backend.settings import Settings

router = APIRouter(prefix="/api/accounts/{slug}/discovery", tags=["discovery"])

EngineDep = Annotated[Engine, Depends(deps.engine)]
SettingsDep = Annotated[Settings, Depends(deps.settings)]
ReadSession = Annotated[Session, Depends(deps.read_session)]
QueueDep = Annotated[JobQueue, Depends(deps.queue)]
ID = Annotated[str, Path(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]

T = TypeVar("T")


class ProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    params: dict[str, Any]


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    params: dict[str, Any] | None = None
    status: Literal["ACTIVE", "PAUSED", "ARCHIVED"] | None = None


def _error(code: str, message: str, status: int) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _call(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except svc.AccountNotFound as exc:
        raise _error("ACCOUNT_NOT_FOUND", str(exc), 404) from exc
    except profile_svc.ProfileError as exc:
        raise _error(exc.code, exc.message, exc.status) from exc
    except run_svc.RunError as exc:
        raise _error(exc.code, exc.message, exc.status) from exc


def _ctx(session: Session, slug: str) -> svc.AccountContext:
    return _call(lambda: svc.account_context(session, slug))


@router.get("")
def overview(slug: str, session: ReadSession, settings: SettingsDep, engine: EngineDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    return _call(lambda: svc.overview(engine, settings, session, ctx))


@router.post("/profiles", status_code=201)
def create_profile(slug: str, body: ProfileCreate, session: ReadSession, settings: SettingsDep,
                   engine: EngineDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    cfg = youtube_config(settings.configs_dir)
    return _call(lambda: profile_svc.create_profile(engine, cfg, account_id=ctx.id, name=body.name,
                                                    params=body.params, actor="ui"))


@router.put("/profiles/{profile_id}")
def update_profile(slug: str, profile_id: ID, body: ProfileUpdate, session: ReadSession, settings: SettingsDep,
                   engine: EngineDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    cfg = youtube_config(settings.configs_dir)
    return _call(lambda: profile_svc.update_profile(
        engine, cfg, account_id=ctx.id, profile_id=profile_id, expected_version=body.expected_version,
        actor="ui", name=body.name, params=body.params, status=body.status))


@router.post("/profiles/{profile_id}/runs", status_code=201)
def start_run(slug: str, profile_id: ID, session: ReadSession, settings: SettingsDep,
              engine: EngineDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    run = _call(lambda: svc.start_run(engine, settings, ctx, profile_id, actor="ui"))
    assert run is not None                 # only scheduled starts can be skipped
    return run


@router.get("/runs/{run_id}")
def run_detail(slug: str, run_id: ID, session: ReadSession, settings: SettingsDep, engine: EngineDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    return _call(lambda: svc.run_detail(engine, settings, ctx, run_id))


@router.post("/runs/{run_id}/cancel")
def cancel_run(slug: str, run_id: ID, session: ReadSession, engine: EngineDep, queue: QueueDep) -> dict[str, Any]:
    ctx = _ctx(session, slug)
    return _call(lambda: svc.cancel_run(engine, queue, ctx, run_id, actor="ui"))
