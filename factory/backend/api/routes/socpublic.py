"""Local Social Hub settings and explicit read-only provider requests."""

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from factory.backend.api.routes.social import Body, Identifier, _call, _scope
from factory.backend.review.service import ReviewError
from factory.backend.services import socpublic
from factory.backend.services.youtube_verification import WindowsVault

router = APIRouter(prefix="/api/accounts/{slug}/social/socpublic", tags=["socpublic"])


class Observation(Body):
    order_id: Annotated[str, Field(pattern=f"^{socpublic.ORDER_ID.pattern}$")] | None = None


class Draft(Body):
    job_id: Identifier
    cap_rub: Annotated[str, Field(pattern=r"^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?$")] | None = None


def _vault(request: Request) -> WindowsVault:
    return getattr(request.app.state, "socpublic_vault", WindowsVault())


@router.get("")
def local_state(slug: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return socpublic.local_state(*_scope(request, slug), _vault(request))


@router.put("/credential")
async def save_key(slug: str, request: Request, response: Response):
    _, account = await run_in_threadpool(_scope, request, slug)
    # FastAPI body validation reports invalid input verbatim. Keep credentials
    # out of that path and reject oversized bodies before attempting to decode.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1024:
            raise HTTPException(413, detail={"code": "SOCPUBLIC_INVALID_KEY"})
        body.extend(chunk)
    try:
        data = json.loads(body)
        if not isinstance(data, dict) or set(data) != {"key"} or not isinstance(data["key"], str):
            raise ValueError
    except (ValueError, RecursionError):
        raise HTTPException(422, detail={"code": "SOCPUBLIC_INVALID_KEY"}) from None
    await run_in_threadpool(_call, socpublic.store_key, _vault(request), account, data["key"])
    response.headers["Cache-Control"] = "no-store"
    return {"connection": "KEY_STORED"}


@router.delete("/credential")
def remove_key(slug: str, request: Request, response: Response):
    _, account = _scope(request, slug)
    _call(socpublic.store_key, _vault(request), account, None)
    response.headers["Cache-Control"] = "no-store"
    return {"connection": "NO_KEY"}


@router.post("/inspect")
async def inspect(slug: str, body: Observation, request: Request, response: Response):
    _, account = await run_in_threadpool(_scope, request, slug)
    key = await run_in_threadpool(_call, socpublic.stored_key, _vault(request), account)
    if key is None:
        raise HTTPException(409, detail={"code": "SOCPUBLIC_NO_KEY", "message": "Save an API key first."})
    try:
        result = await socpublic.inspect(key, order=body.order_id,
                                         transport=getattr(request.app.state, "socpublic_transport", None))
    except ReviewError as exc:
        raise HTTPException(exc.status, detail={"code": exc.code, "message": exc.message}) from None
    response.headers["Cache-Control"] = "no-store"
    return result


@router.put("/draft")
def save_draft(slug: str, body: Draft, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _call(socpublic.save_draft, *_scope(request, slug), body.job_id, body.cap_rub)
