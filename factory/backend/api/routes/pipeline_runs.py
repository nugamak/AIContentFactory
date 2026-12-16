"""S1 local source ingest for one account (S1 plan §6, §16): reserve, upload, cancel, start processing.

Thin routes: the rules live in factory.backend.pipeline.ingest. Every route sits under the account's
URL key. The upload body is streamed (never buffered whole) and written by a worker thread; every
command on one upload is serialised by that upload's lock, so a cancel and a finalize never interleave.
Errors carry a stable ``code`` and Factory wording; no path or internal error text reaches the client.
"""

from __future__ import annotations

import asyncio
import functools
import re
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar

import anyio
from fastapi import APIRouter, Header, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import ClientDisconnect

from factory.backend.core.logging import get_logger
from factory.backend.pipeline import ingest
from factory.backend.pipeline.storage import MediaPaths, UnsafePath

log = get_logger(__name__)
router = APIRouter(prefix="/api/accounts/{slug}/pipeline-runs", tags=["pipeline-runs"])

ID = Annotated[str, Path(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
WRITE_BATCH = 4 * 1024 * 1024
LOCK_TIMEOUT_S = 30.0

T = TypeVar("T")


class ReserveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size: int = Field(gt=0)
    name: str | None = Field(default=None, max_length=1024)          # display only


class AttestationIn(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    rights_class: Literal["OWN", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER", "UNKNOWN"] = Field(
        alias="class")
    basis: str | None = Field(default=None, max_length=ingest.MAX_RIGHTS_TEXT)
    evidence_note: str | None = Field(default=None, max_length=ingest.MAX_RIGHTS_TEXT)


class ConfirmCurrentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_current: Literal[True]
    expected_rights_version: int | None = Field(default=None, ge=1)   # missing -> 409 with the current rights


class FinalizeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    rights: AttestationIn | ConfirmCurrentIn
    title: str | None = Field(default=None, max_length=200)
    candidates: int | None = Field(default=None, ge=3, le=5)
    instagram_url: str | None = Field(default=None, max_length=120)
    youtube_url: str | None = Field(default=None, max_length=120)
    youtube_topic: str | None = Field(default=None, max_length=160)


def _error(code: str, message: str, status: int, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


async def _run(fn: Callable[..., T], /, **kwargs: Any) -> T:
    """Run blocking service code in a worker thread and map its refusals to HTTP errors."""
    try:
        return await anyio.to_thread.run_sync(functools.partial(fn, **kwargs))
    except ingest.IngestError as exc:
        raise _error(exc.code, exc.message, exc.status, **exc.extra) from exc
    except UnsafePath as exc:
        raise _error("INVALID_PATH", "Invalid upload id.", 400) from exc


def _paths(request: Request) -> MediaPaths:
    return MediaPaths(request.app.state.settings.media_dir)


class _Held:
    """``async with _Held(request, upload_id):`` waits a bounded time for that upload's lock.

    The lock map lives on the app (one API process) and drops an upload's entry when no request
    holds or waits for it, so it does not grow with every upload ever made.
    """

    def __init__(self, request: Request, upload_id: str) -> None:
        state = request.app.state
        if getattr(state, "upload_locks", None) is None:
            state.upload_locks = {}
        self.locks: dict[str, list[Any]] = state.upload_locks
        self.upload_id = upload_id

    async def __aenter__(self) -> None:
        entry = self.locks.setdefault(self.upload_id, [asyncio.Lock(), 0])
        entry[1] += 1
        try:
            await asyncio.wait_for(entry[0].acquire(), LOCK_TIMEOUT_S)
        except TimeoutError:
            self._leave(entry)
            raise _error("UPLOAD_BUSY", "This upload is busy; try again in a moment.", 409) from None
        except BaseException:
            self._leave(entry)
            raise

    async def __aexit__(self, *_exc: object) -> None:
        entry = self.locks[self.upload_id]
        entry[0].release()
        self._leave(entry)

    def _leave(self, entry: list[Any]) -> None:
        entry[1] -= 1
        if entry[1] == 0 and self.locks.get(self.upload_id) is entry:
            del self.locks[self.upload_id]


async def _abort_upload(paths: MediaPaths, writer: ingest.StageWriter, *, account_id: str, upload_id: str,
                        reason: str) -> None:
    """Remove the partial upload even while the request is being cancelled (S1.1b follow-up F3).

    Inside a cancelled AnyIO scope every await raises at once, so an unshielded cleanup would never run
    and would leave the ``.part`` file and a RESERVED manifest behind. The shield covers only this cleanup;
    the caller re-raises the original cancellation afterwards. A failing cleanup is logged, never raised,
    so it cannot replace that cancellation; the staging sweep removes what it left behind.
    """
    with anyio.CancelScope(shield=True):
        try:
            await anyio.to_thread.run_sync(functools.partial(
                ingest.abort_stage, paths, writer, account_id=account_id, upload_id=upload_id, reason=reason))
        except Exception as exc:  # noqa: BLE001
            log.warning("upload.abort_failed", upload_id=upload_id, error=type(exc).__name__)


@router.get("/youtube-originals/{video_id}")
def check_youtube_original(slug: str, video_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{11}$")],
                           request: Request, response: Response) -> dict[str, Any]:
    """Read-only hint before upload. Finalization still rechecks the ID inside its write transaction."""
    from factory.backend.discovery.local_original import youtube_original
    engine = request.app.state.engine
    try:
        account = ingest.account_id_for_slug(engine, slug)
    except ingest.IngestError as exc:
        raise _error(exc.code, exc.message, exc.status) from exc
    with engine.connect() as conn:
        linked, run_id = youtube_original(conn, account, video_id)
    response.headers["Cache-Control"] = "no-store"
    return {"linked": linked, "original_run_id": run_id}


@router.post("/uploads", status_code=201)
async def reserve_upload(slug: str, body: ReserveBody, request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    account_id = await _run(ingest.account_id_for_slug, engine=request.app.state.engine, slug=slug)
    return await _run(ingest.reserve, paths=_paths(request), account_id=account_id, size=body.size, name=body.name,
                      max_bytes=settings.upload_max_bytes, disk_critical_gb=settings.disk_critical_gb,
                      staging_ttl_s=settings.staging_ttl_s)


@router.put("/uploads/{upload_id}")
async def upload_bytes(slug: str, upload_id: ID, request: Request) -> dict[str, Any]:
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/octet-stream":
        raise _error("UNSUPPORTED_MEDIA_TYPE", "Send the file as application/octet-stream.", 415)
    length = request.headers.get("content-length")
    content_length = int(length) if length and length.isdigit() else None
    engine, paths = request.app.state.engine, _paths(request)
    account_id = await _run(ingest.account_id_for_slug, engine=engine, slug=slug)
    async with _Held(request, upload_id):
        writer = await _run(ingest.begin_stage, paths=paths, account_id=account_id, upload_id=upload_id,
                            content_length=content_length)
        buffer = bytearray()
        try:
            async for chunk in request.stream():
                buffer += chunk
                if len(buffer) >= WRITE_BATCH:
                    await _run(writer.write, data=bytes(buffer))
                    buffer.clear()
            if buffer:
                await _run(writer.write, data=bytes(buffer))
        except BaseException as exc:
            reason = "the client disconnected" if isinstance(exc, ClientDisconnect) else "the transfer failed"
            await _abort_upload(paths, writer, account_id=account_id, upload_id=upload_id, reason=reason)
            if isinstance(exc, (HTTPException, asyncio.CancelledError)):
                raise
            raise _error("UPLOAD_INTERRUPTED", "The transfer was interrupted; start again.", 400) from exc
        return await _run(ingest.complete_stage, engine=engine, paths=paths, writer=writer, account_id=account_id,
                          upload_id=upload_id)


@router.delete("/uploads/{upload_id}")
async def cancel_upload(slug: str, upload_id: ID, request: Request) -> dict[str, Any]:
    engine, paths = request.app.state.engine, _paths(request)
    account_id = await _run(ingest.account_id_for_slug, engine=engine, slug=slug)
    async with _Held(request, upload_id):
        return await _run(ingest.cancel, engine=engine, paths=paths, account_id=account_id, upload_id=upload_id)


@router.post("", status_code=201)
async def start_processing(slug: str, body: FinalizeBody, request: Request, response: Response,
                           idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None
                           ) -> dict[str, Any]:
    if idempotency_key is None or not IDEMPOTENCY_KEY_RE.fullmatch(idempotency_key):
        raise _error("IDEMPOTENCY_KEY_REQUIRED", "An Idempotency-Key header (8-64 letters, digits, - or _) is "
                     "required.", 400)
    settings = request.app.state.settings
    engine, paths = request.app.state.engine, _paths(request)
    if isinstance(body.rights, AttestationIn):
        rights: ingest.Attestation | ingest.ConfirmCurrent = await _run(
            ingest.check_attestation, rights_class=body.rights.rights_class, basis=body.rights.basis,
            evidence_note=body.rights.evidence_note)
    else:
        rights = ingest.ConfirmCurrent(body.rights.expected_rights_version)
    account_id = await _run(ingest.account_id_for_slug, engine=engine, slug=slug)
    async with _Held(request, body.upload_id):
        run = await _run(ingest.finalize, engine=engine, paths=paths, settings=settings, account_id=account_id, upload_id=body.upload_id,
                         client_request_id=idempotency_key, rights=rights, title=body.title,
                         candidates=body.candidates, instagram_url=body.instagram_url, youtube_url=body.youtube_url,
                         youtube_topic=body.youtube_topic, actor="ui", staging_ttl_s=settings.staging_ttl_s,
                         finalize_margin_s=settings.staging_finalize_margin_s)
    if run.get("replayed"):
        response.status_code = 200
    return run
