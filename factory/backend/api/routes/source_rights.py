"""Account-scoped, individually confirmed local source rights (PD-RIGHTSEVIDENCE)."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import Field, StrictInt

from factory.backend.api.routes.pipeline_runs import AttestationIn
from factory.backend.pipeline import ingest
from factory.backend.services import source_rights

router = APIRouter(prefix="/api/accounts/{slug}/source-artifacts", tags=["source rights"])
SourceID = Annotated[str, Path(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]


class ReviseRights(AttestationIn):
    expected_rights_version: StrictInt = Field(ge=1)


@router.get("/{source_id}/rights")
def get_rights(slug: str, source_id: SourceID, request: Request, response: Response,
               version: Annotated[int | None, Query(ge=1)] = None):
    response.headers["Cache-Control"] = "no-store"
    engine = request.app.state.engine
    try:
        return source_rights.read(engine, ingest.account_id_for_slug(engine, slug), source_id, version)
    except ingest.IngestError as exc:
        raise HTTPException(exc.status, detail={"code": exc.code, "message": exc.message}) from exc


@router.put("/{source_id}/rights")
def revise_rights(slug: str, source_id: SourceID, body: ReviseRights, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    engine = request.app.state.engine
    try:
        return source_rights.revise(engine, ingest.account_id_for_slug(engine, slug), source_id,
                                    expected_version=body.expected_rights_version, rights_class=body.rights_class,
                                    basis=body.basis, evidence_note=body.evidence_note, actor="ui")
    except ingest.IngestError as exc:
        raise HTTPException(exc.status, detail={"code": exc.code, "message": exc.message}) from exc
