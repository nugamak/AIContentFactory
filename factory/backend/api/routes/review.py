"""S2 review routes for one account (DECISIONS S2-EDITDOC-*, S2.2-*): Inbox, run review, the S1 preview stream, the edit
view, version history and creation, the approval master (request, status, stream), approve, reject and undo.

Thin routes: the rules live in factory.backend.review.service. Every route sits under the account's slug; another
account's object is 404. Mutations carry the CSRF header (app-wide). A review decision carries ``expected_item_version``;
creating a version also needs an Idempotency-Key; a render request is idempotent by the master's producer identity and
needs neither (S2.2-API). FFmpeg is located from the settings, never from PATH.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar

from fastapi import APIRouter, Header, HTTPException, Path, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

from factory.backend.core import ffmpeg as ff
from factory.backend.pipeline.storage import MediaPaths, UnsafePath
from factory.backend.review import openedit, service
from factory.backend.review.openedit import Options as OpenEditOptions
from factory.backend.review.silent_preview import SilentPreview
from factory.backend.services import publication_attempts, publications, x_publication, youtube_markers
from factory.backend.services.youtube_reconciliation import MARKER_PATTERN
from factory.backend.services.youtube_google import VerificationError
from factory import x_operator

router = APIRouter(prefix="/api/accounts/{slug}", tags=["review"])

ID = Annotated[str, Path(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
T = TypeVar("T")


class NewVersionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_item_version: int = Field(ge=1)
    based_on_version_id: str | None = Field(default=None, pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    first_word: int = Field(ge=0)
    last_word: int = Field(ge=0)
    framing_policy: Literal["FIT_BLUR", "CENTER", "GENERAL_SHOT"]
    captions_enabled: StrictBool | None = None
    caption_overrides: dict[str, StrictStr] | None = None
    shorten_pauses: StrictBool | None = None
    openedit: OpenEditOptions | Literal["OFF"] | None = None


class ReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVED", "REJECTED", "CLEARED"]
    expected_item_version: int = Field(ge=1)
    edit_version_id: str | None = Field(default=None, pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    reason_code: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=2000)
    subject_artifact_id: str | None = Field(default=None, pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")


class RenderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edit_version_id: str | None = Field(default=None, pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")   # None: the virtual seed


def _error(code: str, message: str, status: int) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _call(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except service.ReviewError as exc:
        raise _error(exc.code, exc.message, exc.status) from exc
    except UnsafePath as exc:
        raise _error("STORAGE_UNAVAILABLE", "A stored file path is invalid.", 503) from exc


def _ctx(request: Request, slug: str) -> tuple[Any, MediaPaths, str]:
    engine = request.app.state.engine
    return engine, MediaPaths(request.app.state.settings.media_dir), _call(lambda: service.account_id(engine, slug))


def _tools(request: Request) -> ff.FFmpegTools | None:
    return ff.locate(request.app.state.settings.ffmpeg_candidates())


class VisibilityBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_video_id: str = Field(min_length=11, max_length=11, pattern=r"^[A-Za-z0-9_-]{11}$")


@router.post("/publications/{publication_id}/visibility")
def observe_visibility(slug: str, publication_id: ID, body: VisibilityBody, request: Request, response: Response) -> dict:
    """One explicit, quota-accounted read of the selected destination's confirmed video."""
    _, _, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    try:
        return _call(lambda: request.app.state.youtube_verification.observe_upload(account, publication_id, body.expected_video_id))
    except VerificationError as exc:
        status = 429 if exc.code == "CHANNEL_QUOTA_EXHAUSTED" else 409
        if exc.code in {"GOOGLE_UNAVAILABLE", "STORE_UNAVAILABLE", "CLIENT_NOT_CONFIGURED"}:
            status = 503
        raise _error(exc.code, "Could not check this video's visibility.", status) from None


@router.get("/review/inbox")
def inbox(slug: str, request: Request) -> dict[str, Any]:
    engine, _paths, account = _ctx(request, slug)
    return _call(lambda: service.inbox(engine, account, tools=_tools(request)))


@router.get("/pipeline-runs/{run_id}/review")
def run_review(slug: str, run_id: ID, request: Request) -> dict[str, Any]:
    engine, _paths, account = _ctx(request, slug)
    return _call(lambda: service.run_review(engine, account, run_id, tools=_tools(request)))


@router.get("/content-items/{item_id}/preview")
def preview(slug: str, item_id: ID, request: Request) -> FileResponse:
    engine, paths, account = _ctx(request, slug)
    path, sha = _call(lambda: service.preview_file(engine, paths, account, item_id))
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-cache", "ETag": f'"{sha}"'})


@router.get("/content-items/{item_id}/edit")
def edit_view(slug: str, item_id: ID, request: Request) -> dict[str, Any]:
    engine, paths, account = _ctx(request, slug)
    view = _call(lambda: service.edit_view(engine, paths, account, item_id))
    if openedit.runtime_sha(request.app.state.settings.openedit_manifest) is not None:
        view["openedit_available"] = True
    return view


@router.get("/content-items/{item_id}/edit/versions")
def versions(slug: str, item_id: ID, request: Request) -> dict[str, Any]:
    engine, _paths, account = _ctx(request, slug)
    return _call(lambda: service.versions(engine, account, item_id))


@router.get("/content-items/{item_id}/edit/versions/{version_id}/captions.srt", response_class=Response)
def version_subtitles(slug: str, item_id: ID, version_id: ID, request: Request) -> Response:
    engine, paths, account = _ctx(request, slug)
    text = _call(lambda: service.version_subtitles(engine, paths, account, item_id, version_id))
    return Response(text, media_type="application/x-subrip; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="captions-{version_id}.srt"',
        "Cache-Control": "private, no-store",
    })


@router.post("/content-items/{item_id}/edit/versions")
def create_version(slug: str, item_id: ID, body: NewVersionBody, request: Request,
                   idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> dict[str, Any]:
    if idempotency_key is None or not IDEMPOTENCY_KEY_RE.fullmatch(idempotency_key):
        raise _error("IDEMPOTENCY_KEY_REQUIRED", "An Idempotency-Key header (8-64 letters, digits, - or _) is "
                     "required.", 400)
    engine, paths, account = _ctx(request, slug)
    return _call(lambda: service.create_version(
        engine, paths, account, item_id, client_request_id=idempotency_key,
        expected_item_version=body.expected_item_version, based_on_version_id=body.based_on_version_id,
        first_word=body.first_word, last_word=body.last_word, framing_policy=body.framing_policy,
        captions_enabled=body.captions_enabled, caption_overrides=body.caption_overrides,
        finish=body.openedit, finish_manifest=request.app.state.settings.openedit_manifest,
        shorten_pauses=body.shorten_pauses))


@router.post("/content-items/{item_id}/approval-render")
def request_render(slug: str, item_id: ID, body: RenderBody, request: Request) -> dict[str, Any]:
    engine, paths, account = _ctx(request, slug)
    return _call(lambda: service.request_render(engine, paths, account, item_id, edit_version_id=body.edit_version_id,
                                                tools=_tools(request)))


@router.get("/content-items/{item_id}/approval-render")
def render_status(slug: str, item_id: ID, request: Request) -> dict[str, Any]:
    engine, _paths, account = _ctx(request, slug)
    return _call(lambda: service.render_status(engine, account, item_id, tools=_tools(request)))


@router.get("/content-items/{item_id}/approval-renders/{artifact_id}")
def master_stream(slug: str, item_id: ID, artifact_id: ID, request: Request) -> FileResponse:
    engine, paths, account = _ctx(request, slug)
    path, sha = _call(lambda: service.master_file(engine, paths, account, item_id, artifact_id))
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-cache", "ETag": f'"{sha}"'})


@router.get("/content-items/{item_id}/approval-renders/{artifact_id}/silent-preview")
def silent_preview(slug: str, item_id: ID, artifact_id: ID, request: Request) -> FileResponse:
    engine, paths, account = _ctx(request, slug)
    path, sha = _call(lambda: service.master_file(engine, paths, account, item_id, artifact_id))
    try:
        return SilentPreview(path, sha)
    except (OSError, ValueError):
        raise HTTPException(422, "Silent preview unavailable for this master.") from None


class PublicationReadinessBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edit_version_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    artifact_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")


class OfferCheckBody(PublicationReadinessBody):
    expected_item_version: int = Field(strict=True, ge=1)


@router.post("/content-items/{item_id}/offer-check")
def offer_check(slug: str, item_id: ID, body: OfferCheckBody, request: Request, response: Response) -> dict:
    """The operator's terms and URLs stay on the device. Only immutable IDs and item version cross the wire."""
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: service.offer_check(engine, paths, account, item_id, tools=_tools(request), **body.model_dump()))


@router.post("/content-items/{item_id}/publication-readiness")
def publication_readiness(slug: str, item_id: ID, body: PublicationReadinessBody,
                          request: Request, response: Response) -> dict[str, Any]:
    """Check the selected master and current source rights locally. A success applies only to this check."""
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: service.publication_readiness(engine, paths, account, item_id,
                                                       edit_version_id=body.edit_version_id,
                                                       artifact_id=body.artifact_id))


class XPreparationBody(PublicationReadinessBody):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    rights_version: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    user_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    text: str = Field(min_length=1, max_length=120)


@router.post("/content-items/{item_id}/x-preparation")
def prepare_x(slug: str, item_id: ID, body: XPreparationBody, request: Request, response: Response) -> dict:
    """Reserve the native operator job locally. Execution has a separate operator gate."""
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    row = _call(lambda: x_publication.prepare(engine, paths, account=account, item_id=item_id,
                edit_id=body.edit_version_id, **body.model_dump(exclude={"edit_version_id"})))
    return _x_receipt(row)


def _x_receipt(row: dict) -> dict:
    receipt = {key: row[key] for key in ("job_id", "manifest_sha256", "run_id", "content_item_id", "edit_version_id",
               "artifact_id", "decision_id", "rights_version", "sha256", "user_id", "text")}
    return {**receipt, "operator_window_available": x_operator.available() and row["state"] == "QUEUED"
            and row["phase"] == "PREPARED" and not row["inflight"]}


@router.get("/content-items/{item_id}/x-preparation/{job_id}")
def read_x_preparation(slug: str, item_id: ID, job_id: ID, request: Request, response: Response) -> dict:
    engine, paths, account = _ctx(request, slug)
    row = _call(lambda: x_publication.status(engine, account=account, job_id=job_id))
    if row["content_item_id"] != item_id:
        raise _error("X_JOB_NOT_FOUND", "This clip has no such X job.", 404)
    row = _call(lambda: x_publication.preflight(engine, paths, account=account, job_id=job_id,
                                                manifest_sha256=row["manifest_sha256"]))
    if row["state"] != "QUEUED" or row["phase"] != "PREPARED" or row["inflight"]:
        raise _error("X_OPERATOR_CHECK_QUEUE", "Check the current state in Queue.", 409)
    response.headers["Cache-Control"] = "no-store"
    return _x_receipt(row)


class OperatorWindowBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.post("/content-items/{item_id}/x-preparation/{job_id}/operator-window")
def open_x_window(slug: str, item_id: ID, job_id: ID, body: OperatorWindowBody, request: Request,
                  response: Response) -> dict:
    engine, paths, account = _ctx(request, slug)
    row = _call(lambda: x_publication.preflight(engine, paths, account=account, job_id=job_id,
                                                manifest_sha256=body.manifest_sha256))
    if row["content_item_id"] != item_id:
        raise _error("X_JOB_NOT_FOUND", "This clip has no such X job.", 404)
    _call(lambda: x_operator.launch(request.app.state.settings, slug, row))
    response.headers["Cache-Control"] = "no-store"
    return {"job_id": job_id, "manifest_sha256": body.manifest_sha256, "window_requested": True}


class PublicationPreparationBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    artifact_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    decision_id: str = Field(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")
    rights_version: int = Field(ge=1)
    expected_generation: int = Field(ge=0)


_PREPARATION = "/content-items/{item_id}/versions/{edit_id}/publication-preparations/{connection_id}"


@router.get(_PREPARATION)
def get_preparation(slug: str, item_id: ID, edit_id: ID, connection_id: ID, request: Request,
                    response: Response) -> dict[str, Any]:
    """Read the last local preparation. Its receipt records a past check."""
    engine, _, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: publications.read(engine, account, item_id, edit_id, connection_id))


@router.get(_PREPARATION + "/submission")
def get_submission(slug: str, item_id: ID, edit_id: ID, connection_id: ID, request: Request,
                   response: Response) -> dict[str, Any]:
    """Read the original attempt, including when the local preparation has since changed."""
    engine, _, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: publication_attempts.read_status(engine, account, item_id, edit_id, connection_id))


@router.put(_PREPARATION)
def prepare_publication(slug: str, item_id: ID, edit_id: ID, connection_id: ID, body: PublicationPreparationBody,
                        request: Request, response: Response) -> dict[str, Any]:
    """Prepare exactly this destination and approved edit locally. No dispatch or credentials."""
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: publications.prepare(engine, paths, account, item_id, edit_id, connection_id,
                                              **body.model_dump()))


class YouTubePackagePreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expected_generation: int = Field(ge=1)
    title: str
    description: str = ""
    made_for_kids: bool | None = None
    contains_synthetic_media: bool | None = None

    def private_video(self):
        return publications.private_video(self.title, self.description, self.made_for_kids, self.contains_synthetic_media)


@router.post(_PREPARATION + "/youtube-package-preview")
def youtube_package_preview(slug: str, item_id: ID, edit_id: ID, connection_id: ID, body: YouTubePackagePreviewBody,
                           request: Request, response: Response) -> dict[str, Any]:
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"
    return _call(lambda: publications.youtube_package_preview(engine, paths, account, item_id, edit_id,
                                                              connection_id, **body.model_dump()))


class MarkedPackage(YouTubePackagePreviewBody):
    marker: str = Field(pattern="^" + MARKER_PATTERN + "$")


class MarkedPackageConfirmation(MarkedPackage):
    expected_current: Annotated[str, Field(pattern="^" + MARKER_PATTERN + "$")] | None


@router.post(_PREPARATION + "/youtube-marker-preview")
def youtube_marker_preview(slug: str, item_id: ID, edit_id: ID, connection_id: ID, body: YouTubePackagePreviewBody,
                           request: Request, response: Response) -> dict:
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"

    def propose():
        video = body.private_video()
        with publications.checked_preparation(engine, paths, account, item_id, edit_id, connection_id,
                                              body.expected_generation, write=True) as (conn, receipt):
            return youtube_markers.propose(conn, receipt, video)
    return _call(propose)


@router.put(_PREPARATION + "/youtube-marker-confirmation")
def youtube_marker_confirmation(slug: str, item_id: ID, edit_id: ID, connection_id: ID, body: MarkedPackageConfirmation,
                                request: Request, response: Response) -> dict:
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"

    def confirm():
        video = body.private_video()
        with publications.checked_preparation(engine, paths, account, item_id, edit_id, connection_id,
                                              body.expected_generation, write=True) as (conn, receipt):
            return youtube_markers.confirm(conn, receipt, video, body.marker, body.expected_current)
    return _call(confirm)


@router.post(_PREPARATION + "/youtube-confirmation-export")
def youtube_confirmation_export(slug: str, item_id: ID, edit_id: ID, connection_id: ID, body: MarkedPackage,
                                request: Request, response: Response) -> dict:
    engine, paths, account = _ctx(request, slug)
    response.headers["Cache-Control"] = "no-store"

    def export():
        video = body.private_video()
        # Serialize the approval, marker and attempt checks with confirmation and claim.
        with publications.checked_preparation(engine, paths, account, item_id, edit_id, connection_id,
                                              body.expected_generation, write=True) as (conn, receipt):
            return youtube_markers.export_confirmation(conn, receipt, video, body.marker)
    return _call(export)


@router.post("/content-items/{item_id}/review")
def review(slug: str, item_id: ID, body: ReviewBody, request: Request) -> dict[str, Any]:
    engine, paths, account = _ctx(request, slug)
    return _call(lambda: service.review(
        engine, paths, account, item_id, decision=body.decision, expected_item_version=body.expected_item_version,
        edit_version_id=body.edit_version_id, reason_code=body.reason_code, note=body.note,
        subject_artifact_id=body.subject_artifact_id))
