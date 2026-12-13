"""Account-scoped offline authoring. Only explicit writes append creative revisions."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import Field, StringConstraints
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from factory.backend.api import deps
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative.compiler import catalog, compile_plan, groups, profiles
from factory.backend.creative.contracts import Character, Consent, Digest, Document, Name, Plan, Pointer, Shot
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.creative.reference_video import SCHEMA
from factory.backend.database.models import Account, Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import reference_analysis

router = APIRouter(prefix="/api/accounts/{slug}/creative-library", tags=["creative-library"])
Read = Annotated[Session, Depends(deps.read_session)]
Write = Annotated[Session, Depends(deps.write_session)]
Kind = Literal["character","consent","plan"]
AnalysisID = Annotated[str, StringConstraints(pattern=r"^[0-9A-HJKMNP-TV-Z]{26}$")]


class AnalysisRequest(Document):
    digest: Digest
    rights: Literal["OWN", "LICENSED"]
    evidence: Name
    retry_job_id: AnalysisID | None = None


class AnalysisDraft(Document):
    sha256: Digest
    character: Pointer
    language: Literal["ru", "en"]
    cuts: list[Annotated[int, Field(strict=True, gt=0)]] = Field(max_length=19)


VersionWrite = Annotated[Session, Depends(deps.short_write_session)]


def fail(status, code):
    raise HTTPException(status, detail={"code":code,"message":code})


def owner(session, slug):
    key = session.scalar(select(Account.id).where(Account.slug==slug))
    if key is None:
        fail(404,"ACCOUNT_NOT_FOUND")
    return key


def view(row):
    return {"id":row.document_id,"version":row.version,"sha256":row.digest,"payload":row.payload}


def lookup(session, aid, kind, key, version=None):
    query = select(CreativeVersion).where(CreativeVersion.account_id==aid, CreativeVersion.kind==kind,
                                          CreativeVersion.document_id==str(key))
    if version is not None:
        query = query.where(CreativeVersion.version==version)
    return session.scalar(query.order_by(desc(CreativeVersion.version)).limit(1))


def append(session, aid, kind, key, expected, payload):
    digest = hash_payload(payload)
    last = lookup(session,aid,kind,key)
    if last and last.version==expected+1 and last.digest==digest:
        return view(last)
    if (last.version if last else 0) != expected:
        fail(409,"STALE_VERSION")
    row = CreativeVersion(account_id=aid,kind=kind,document_id=str(key),version=expected+1,payload=payload,digest=digest)
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        fail(409,"STALE_VERSION")
    return view(row)


@router.get("")
def library(slug: str, session: Read):
    aid = owner(session,slug)
    cols = (CreativeVersion.kind,CreativeVersion.document_id,CreativeVersion.version,CreativeVersion.payload)
    # Return short summaries of latest documents rather than copying all private history to the UI.
    from sqlalchemy import func
    latest = select(CreativeVersion.document_id, CreativeVersion.kind,
                    func.max(CreativeVersion.version).label("v")).where(CreativeVersion.account_id==aid).group_by(
                        CreativeVersion.document_id, CreativeVersion.kind).subquery()
    rows = session.execute(select(*cols).join(latest,(CreativeVersion.document_id==latest.c.document_id) &
        (CreativeVersion.kind==latest.c.kind) & (CreativeVersion.version==latest.c.v)).where(
            CreativeVersion.account_id==aid).order_by(CreativeVersion.document_id)).all()
    summaries=[]
    for kind,key,ver,payload in rows:
        if kind=="character":
            summaries.append({"kind":kind,"id":key,"version":ver,"name":payload["name"]})
        elif kind=="plan":
            summaries.append({"kind":kind,"id":key,"version":ver,"name":payload["document"]["plan"]["name"]})
    return {"schema":1,"cards":catalog["cards"],"origins":catalog["origins"],"groups":groups,
            "profiles":profiles,"documents":summaries}


@router.get("/documents/{kind}/{key}")
def document(slug: str, kind: Kind, key: UUID, session: Read, version: int | None=Query(None,ge=1)):
    row=lookup(session,owner(session,slug),kind,key,version)
    if not row:
        fail(404,"DOCUMENT_NOT_FOUND")
    return view(row)


@router.put("/consents/{key}")
def consent(slug: str,key: UUID,body: Consent,session: VersionWrite,expected: int=Query(ge=0)):
    return append(session,owner(session,slug),"consent",key,expected,body.model_dump(mode="json"))


def consent_for(session,aid,body,subject):
    if body["person"]=="fictional" and not any(r["role"]=="voice" or r.get("depicts_real_person") for r in body["references"]):
        return None
    row=lookup(session,aid,"consent",body["consent"])
    if not row or row.payload["status"]!="ACTIVE" or row.payload["subject"]!=str(subject):
        fail(422,"LOCAL_CONSENT_REQUIRED")
    expires_at = row.payload.get("expires_at")
    if expires_at and datetime.fromisoformat(expires_at) <= datetime.now(timezone.utc):
        fail(422,"LOCAL_CONSENT_EXPIRED")
    return {"id":row.document_id,"version":row.version,"scope":row.payload["scope"],"sha256":row.digest}


@router.put("/characters/{key}")
def save_character(slug: str,key: UUID,body: Character,session: VersionWrite,expected: int=Query(ge=0)):
    aid=owner(session,slug)
    payload=body.model_dump(mode="json")
    if body.avatar_rig is None:
        payload.pop("avatar_rig")  # Keep the canonical digest of existing character documents.
    if body.avatar_voice is None:
        payload.pop("avatar_voice")
    if body.person != "fictional" and (body.avatar_rig or body.avatar_voice):
        fail(422, "AVATAR_FICTIONAL_CHARACTER_REQUIRED")
    consent_for(session,aid,payload,key)
    for ref in body.references:
        resource=session.get(CreativeReference,(aid,ref.digest))
        if resource is None or resource.media_type.split("/")[0]!=ref.media:
            fail(422,"REFERENCE_NOT_IN_ACCOUNT")
    return append(session,aid,"character",key,expected,payload)


@router.post("/references")
async def save_reference(slug: str,request: Request,session: Write,media: Literal["image","audio","video"],
                         rights: Literal["OWN","LICENSED"]):
    aid=owner(session,slug)
    limit=4*1024*1024
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>limit:
            fail(413,"LOCAL_REFERENCE_TOO_LARGE")
        data.extend(chunk)
    media_type=None
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16]==b"IHDR": media_type="image/png"
    elif data.startswith(b"\xff\xd8\xff"): media_type="image/jpeg"
    elif data[:4]==b"RIFF" and data[8:12]==b"WAVE": media_type="audio/wav"
    elif data[4:8]==b"ftyp": media_type="video/mp4"
    if not media_type or media_type.split("/")[0]!=media:
        fail(422,"LOCAL_MEDIA_TYPE_UNSUPPORTED")
    digest=sha256_hex(bytes(data))
    if not session.get(CreativeReference,(aid,digest)):
        session.add(CreativeReference(account_id=aid,digest=digest,media_type=media_type,data=bytes(data)))
        try:
            session.flush()
        except IntegrityError:
            fail(409,"REFERENCE_SAVE_CONFLICT")
    return {"digest":digest,"media":media,"bytes":len(data),"rights":rights}


@router.post("/reference-analyses")
def start_analysis(slug: str, body: AnalysisRequest, session: VersionWrite):
    account = owner(session, slug)
    if not session.scalar(select(CreativeReference.digest).where(CreativeReference.account_id == account,
            CreativeReference.digest == body.digest, CreativeReference.media_type == "video/mp4")):
        fail(404, "REFERENCE_NOT_IN_ACCOUNT")
    query = reference_analysis.jobs(account)
    payload = {"schema": SCHEMA, "account_id": account, "digest": body.digest,
               "rights": body.rights, "rights_evidence_sha256": sha256_hex(body.evidence.encode("utf-8"))}
    if body.retry_job_id:
        original = session.scalar(query.where(Job.id == body.retry_job_id))
        if not original or original.state not in reference_analysis.UNSUCCESSFUL or any(
                original.payload.get(key) != value for key, value in payload.items()):
            fail(409, "REFERENCE_RETRY_MISMATCH")
        payload["retry_job_id"] = original.id
    spec = JobSpec(reference_analysis.STAGE, ResourceClass.CPU, payload, account_id=account, max_attempts=3)
    existing = session.scalar(query.where(Job.idempotency_key == spec.key()))
    if existing:
        return reference_analysis.status(existing)
    conn = session.connection()
    if kill_switch_engaged(conn):
        fail(409, "REFERENCE_FACTORY_STOPPED")
    job = enqueue_in(conn, spec)
    return reference_analysis.status(session.scalar(query.where(Job.id == job.job_id)))


@router.get("/reference-analyses")
def analysis_status(slug: str, session: Read, job_id: AnalysisID | None = None):
    query = reference_analysis.jobs(owner(session, slug))
    if job_id is not None:
        query = query.where(Job.id == job_id)
    job = session.scalar(query.order_by(desc(Job.created_at), desc(Job.id)).limit(1))
    if job_id and not job:
        fail(404, "REFERENCE_ANALYSIS_NOT_FOUND")
    return reference_analysis.status(job)


def completed_analysis(session, account, job_id):
    job = session.scalar(reference_analysis.jobs(account).where(Job.id == job_id))
    if not job:
        fail(404, "REFERENCE_ANALYSIS_NOT_FOUND")
    measured = reference_analysis.receipt(job)
    if measured is None:
        fail(409, "REFERENCE_ANALYSIS_UNAVAILABLE")
    return measured


@router.get("/reference-analyses/{job_id}/frames/{ordinal}")
def analysis_frame(slug: str, job_id: AnalysisID, ordinal: int, session: Read):
    account = owner(session, slug)
    analysis = completed_analysis(session, account, job_id)
    frame = next((frame for frame in analysis["frames"] if frame["ordinal"] == ordinal), None)
    row = session.get(CreativeReference, (account, frame["sha256"])) if frame else None
    if not row or row.media_type != "image/jpeg" or sha256_hex(row.data) != frame["sha256"]:
        fail(404, "REFERENCE_FRAME_NOT_FOUND")
    return Response(row.data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.post("/reference-analyses/{job_id}/draft")
def analysis_draft(slug: str, job_id: AnalysisID, body: AnalysisDraft, session: Read):
    account = owner(session, slug)
    analysis = completed_analysis(session, account, job_id)
    if body.sha256 != analysis["sha256"]:
        fail(409, "REFERENCE_ANALYSIS_CHANGED")
    if body.cuts != sorted(set(body.cuts)):
        fail(422, "REFERENCE_CUTS_INVALID")
    edges = [0, *body.cuts, analysis["decoded_frame_count"]]
    ru = body.language == "ru"
    shots = []
    for index, (first, end) in enumerate(zip(edges, edges[1:]), 1):
        try:
            measured = reference_analysis.source_range(job_id, analysis, first, end)
        except ValueError:
            fail(422, "REFERENCE_CUTS_INVALID")
        duration = min(60, max(1, round((measured["end_us"] - measured["start_us"]) / 1_000_000)))
        shots.append(Shot(
            scene_id=reference_analysis.scene_id(job_id, first), reference_source=measured,
            scene=f"{'Сцена' if ru else 'Reference scene'} {index}",
            action="Опишите действие по кадрам" if ru else "Describe the action after review",
            recipe="recipe.video_shot", camera="camera.static", light="light.soft_window",
            style="style.natural_documentary", duration=duration,
        ))
    plan = Plan(name="Черновик по референсу" if ru else "Reference video draft",
                goal="Разобрать структуру референса" if ru else "Review the measured scene structure",
                language=body.language, profile="structured_previs", ratio=analysis["ratio"],
                character=body.character, shots=shots)
    compile_checked(session, account, slug, plan)
    return plan


def compile_checked(session,aid,slug,plan):
    analyses = {}
    for shot in plan.shots:
        source = shot.reference_source
        if source is None:
            continue
        if source.analysis_id not in analyses:
            analyses[source.analysis_id] = completed_analysis(session, aid, source.analysis_id)
        try:
            measured = reference_analysis.source_range(source.analysis_id, analyses[source.analysis_id],
                                                      source.start_frame, source.end_frame_exclusive)
        except ValueError:
            fail(422, "REFERENCE_CUTS_INVALID")
        if measured != source.model_dump():
            fail(422, "REFERENCE_MEASUREMENT_CHANGED")
    people=[]
    receipts=[]
    for ptr in [plan.character]+([plan.second_character] if plan.second_character else []):
        row=lookup(session,aid,"character",ptr.id,ptr.version)
        if row is None:
            fail(404,"CHARACTER_VERSION_NOT_FOUND")
        if people and people[0]["id"]==row.document_id:
            fail(422,"DISTINCT_CHARACTERS_REQUIRED")
        people.append(view(row))
        receipts.append(consent_for(session,aid,row.payload,row.document_id))
    try:
        return compile_plan(plan,slug,people[0],receipts,people[1] if len(people)>1 else None)
    except ValueError:
        fail(422,"INVALID_CARD_SELECTION")


@router.post("/preview")
def preview(slug: str,body: Plan,session: Read):
    return compile_checked(session,owner(session,slug),slug,body)


@router.put("/plans/{key}")
def freeze(slug: str,key: UUID,body: Plan,session: VersionWrite,expected: int=Query(ge=0)):
    aid=owner(session,slug)
    return append(session,aid,"plan",key,expected,compile_checked(session,aid,slug,body))
