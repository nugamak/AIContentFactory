"""Read-only local assets with a separately versioned user adaptation."""
from pathlib import Path
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from factory.backend.api.routes.creative import Read, VersionWrite, append, lookup, owner
from factory.backend.core.atomic import sha256_file
from factory.backend.creative import prompt_sets as sets
from factory.backend.database.models import Job

router = APIRouter(prefix="/api/accounts/{slug}/creative-library/prompt-sets", tags=["creative-library"])


def adaptation_id(key, version):
    return str(uuid5(NAMESPACE_URL, f"{key}/source/{version}"))


def get_version(session, aid, key, version):
    row = lookup(session, aid, sets.SET, key, version)
    if row is None:
        raise HTTPException(404, "SET_NOT_FOUND")
    return row


class Adaptation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected: int = Field(ge=0)
    text: str = Field(max_length=32000)
    label: str = Field(max_length=100)
    category: str = Field(max_length=70)
    tags: str = Field(default="", max_length=300)
    # Private notes only. They never enter a public eligibility check or trigger a fetch.
    attribution: str = Field(default="", max_length=500)
    role: Literal["unknown", "storyboard", "referenceImage", "startFrame", "endFrame",
                  "character", "product", "environment", "style"]
    plans: list[UUID] = Field(default_factory=list, max_length=50)
    link: Literal["unknown", "consistent", "conflict"] = "unknown"
    note: str = Field(default="", max_length=500)
    language: Literal["ru", "en", "original"] = "original"


@router.post("/{key}/{version}/adapt")
def adapt(slug: str, key: UUID, version: int, data: Adaptation, session: VersionWrite):
    aid = owner(session, slug)
    get_version(session, aid, key, version)
    for plan in data.plans:
        if lookup(session, aid, "plan", plan) is None:
            raise HTTPException(404, "PLAN_NOT_FOUND")
    return append(session, aid, sets.EDIT, adaptation_id(key, version), data.expected,
                  data.model_dump(mode="json", exclude={"expected"}))


@router.post("/refresh")
def refresh(slug: str, session: VersionWrite):
    aid = owner(session, slug)
    try:
        job_id = sets.enqueue(session.connection(), aid)
    except ValueError as exc:
        raise HTTPException(409, "NO_SOURCE") from exc
    return {"job_id":job_id}


@router.get("")
def collection(slug: str, session: Read):
    aid = owner(session, slug)
    sources = sets.latest(session, aid, sets.SOURCE)
    job = session.scalar(select(Job).where(Job.account_id==aid, Job.stage==sets.STAGE)
                         .order_by(Job.created_at.desc()).limit(1))
    state = None if not job else {"state":job.state, "pending":job.state not in sets.FINISHED,
        "at":job.updated_at.isoformat(), "counts":job.result}
    issues = [i for _,r in sets.latest(session, aid, "prompt_issues").values() for i in r["issues"]]
    edits = sets.latest(session, aid, sets.EDIT)
    cards = []
    for key, (version, row) in sets.latest(session, aid).items():
        clip = next((f for f in row["files"] if f["role"]=="video"), {})
        picture = next((f for f in row["files"] if f["role"]=="image"), {})
        roles = [f["role"] for f in row["files"]]
        user = edits.get(adaptation_id(key, version), (0, {}))[1]
        cards.append(dict(id=key, version=version, name=Path(row["path"]).name,
            label=user.get("label"), tags=user.get("tags", ""), category=user.get("category"), roles=roles, link=user.get("link","unknown"),
            available=row["available"], cover=(clip or picture).get("digest"),
            video=clip.get("digest"), width=clip.get("width"), height=clip.get("height"),
            seconds=clip.get("seconds", 0)))
    return {"folders":[Path(r["directory"]).name for _,r in sources.values()],
            "job":state, "issues":issues, "items":sorted(cards,key=lambda r:r["name"])}


@router.get("/{key}/{version}")
def detail(slug: str, key: UUID, version: int, request: Request, session: Read, edit: int | None=Query(None, ge=1)):
    aid = owner(session, slug)
    row = get_version(session, aid, key, version)
    eid = adaptation_id(key, version)
    saved = lookup(session, aid, sets.EDIT, eid)
    record = lookup(session, aid, sets.EDIT, eid, edit) if edit else saved
    files = [dict(x) for x in row.payload["files"]]
    result = dict(path=row.payload["path"], files=files, version=version, origin="REFERENCE_ONLY",
                  edits=saved.version if saved else 0, edit=record.payload if record else None)
    session.close()
    for f in files:
        if f["role"] in ("settings","source","prompt","design"):
            file = sets.location(request.app.state.settings, aid, f["digest"])
            if not file.is_file() or sha256_file(file) != f["digest"]:
                raise HTTPException(409,"ASSET_CHANGED")
            f["text"] = sets.read_text(file)
    return result


@router.get("/{key}/{version}/asset/{digest}/{variant}")
def asset(slug: str, key: UUID, version: int, digest: str, variant: Literal["poster","preview"],
          request: Request, session: Read):
    aid = owner(session, slug)
    row = get_version(session, aid, key, version)
    expected = next((f[variant] for f in row.payload["files"] if f["digest"]==digest and variant in f),None)
    session.close()
    if not expected:
        raise HTTPException(404, "NO_MEDIA")
    path = sets.location(request.app.state.settings, aid, digest, ".webp" if variant=="poster" else ".mp4")
    if not path.is_file() or sha256_file(path)!=expected:
        raise HTTPException(409, "ASSET_CHANGED")
    return FileResponse(path, media_type="image/webp" if variant=="poster" else "video/mp4",
                        headers={"Cache-Control":"private, no-store"})
