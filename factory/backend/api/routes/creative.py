"""Account-scoped offline authoring. Only explicit writes append creative revisions."""
from datetime import datetime, timezone
from typing import Annotated, Literal, NamedTuple
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from factory.backend.api import deps
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative.compiler import catalog, compile_plan, groups, profiles
from factory.backend.creative.contracts import Character, Consent, Plan
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.models import Account

router = APIRouter(prefix="/api/accounts/{slug}/creative-library", tags=["creative-library"])
Read = Annotated[Session, Depends(deps.read_session)]
Kind = Literal["character","consent","plan"]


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
                    func.max(CreativeVersion.version).label("v")).where(CreativeVersion.account_id==aid,
                        CreativeVersion.kind.not_in(("prompt_source","prompt_set","prompt_edit","prompt_issues"))).group_by(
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
    bound = session.scalar(select(CreativeVersion.document_id).where(
        CreativeVersion.account_id==aid, CreativeVersion.kind=="prompt_source").limit(1))
    return {**({"prompt_sets":True} if bound else {}), "schema":1,"cards":catalog["cards"],"origins":catalog["origins"],"groups":groups,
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


class _Upload(NamedTuple):
    account_id: str
    data: bytes
    media_type: str
    rights: str
    digest: str


def _upload_owner(request: Request, slug: str) -> str:
    with request.app.state.session_factory() as session:
        return owner(session, slug)


async def _read_reference(slug: str, request: Request, media: Literal["image","audio","video"],
                          rights: Literal["OWN","LICENSED"]) -> _Upload:
    # Finish the account read before streaming. Another request may commit during the upload.
    aid = await run_in_threadpool(_upload_owner, request, slug)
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
    content = bytes(data)
    return _Upload(aid, content, media_type, rights, sha256_hex(content))


@router.post("/references")
def save_reference(slug: str, upload: Annotated[_Upload, Depends(_read_reference)], session: VersionWrite):
    # Resolve the body dependency first, then reserve the writer for the check and insert only.
    aid = owner(session, slug)
    if aid != upload.account_id:
        fail(409, "REFERENCE_SAVE_CONFLICT")
    if not session.get(CreativeReference, (aid, upload.digest)):
        session.add(CreativeReference(account_id=aid, digest=upload.digest,
                                      media_type=upload.media_type, data=upload.data))
        try:
            session.flush()
        except IntegrityError:
            fail(409,"REFERENCE_SAVE_CONFLICT")
    return {"digest":upload.digest, "media":upload.media_type.split("/")[0],
            "bytes":len(upload.data), "rights":upload.rights}


def compile_checked(session,aid,slug,plan):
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
