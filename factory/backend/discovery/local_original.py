"""An operator-declared reference for a supplied original. No remote metadata or rights inference."""
import re

from sqlalchemy import insert, select

from factory.backend.core.ids import new_ulid
from factory.backend.database.models import Artifact, DiscoveryEvent, DiscoveryProfile, DiscoveryRun, PipelineRun, Source
from factory.backend.discovery.sources import ensure_source
from factory.backend.services import audit


def shortcode(url: str) -> str | None:
    match = re.fullmatch(r"https://(?:www\.)?instagram\.com/(?:p|reel)/([A-Za-z0-9_-]{1,64})/?", url)
    return match[1] if match else None


def youtube_id(url: str) -> str | None:
    from factory.backend.discovery.youtube import normalize_youtube_id
    # Keep the more permissive metadata parser out of the attestation boundary.
    if not re.fullmatch(r"https://(?:(?:www\.)?youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)[A-Za-z0-9_-]{11}", url):
        return None
    return normalize_youtube_id(url)


def linked_artifact_id(conn, account_id, source_id):
    return conn.scalar(select(Artifact.id).where(
        Artifact.account_id == account_id, Artifact.artifact_class == "SOURCE_LOCAL",
        Artifact.producer["source_id"].as_string() == source_id).limit(1))


def youtube_original(conn, account_id: str, code: str) -> tuple[bool, str | None]:
    """Only an account's own declared original counts. Discovery metadata alone isn't a match."""
    source_id = conn.scalar(select(Source.id).where(Source.provider == "YOUTUBE", Source.external_id == code))
    artifact_id = linked_artifact_id(conn, account_id, source_id) if source_id else None
    if not artifact_id:
        return False, None
    run_id = conn.scalar(select(PipelineRun.id).where(
        PipelineRun.account_id == account_id, PipelineRun.source_artifact_id == artifact_id
    ).order_by(PipelineRun.created_at, PipelineRun.id).limit(1))
    return True, run_id


def reject_linked_youtube(conn, account_id, code):
    """Fast rejection before placing a second encode. The write transaction checks again."""
    from factory.backend.pipeline.ingest import IngestError
    linked, run_id = youtube_original(conn, account_id, code)
    if linked:
        raise IngestError("YOUTUBE_ORIGINAL_LINKED", "This video already has an original in this account.",
                          original_run_id=run_id)


def associate(conn, account_id, actor, provider, code, artifact_id, now, topic=None):
    """Call only inside the S1 write transaction. Only the identity is shared across tenants."""
    from factory.backend.pipeline.ingest import request_sha256
    if provider == "YOUTUBE":
        name, url = "YouTube originals", f"https://www.youtube.com/watch?v={code}"
    else:
        name, url = "Instagram originals", f"https://www.instagram.com/p/{code}/"
    source = ensure_source(conn, provider=provider, external_id=code, canonical_url=url, now=now)
    if provider == "YOUTUBE":
        reject_linked_youtube(conn, account_id, code)
    # This profile is a history bucket only. It must never enter YouTube search or allocation.
    profile = conn.scalar(select(DiscoveryProfile.id).where(
        DiscoveryProfile.account_id == account_id, DiscoveryProfile.provider == provider,
        DiscoveryProfile.status == "ARCHIVED", DiscoveryProfile.name == name, DiscoveryProfile.params["queries"].as_string().is_(None)))
    if not profile:
        profile = new_ulid()
        conn.execute(insert(DiscoveryProfile).values(
            id=profile, account_id=account_id, name=name, intent="CLIP_SOURCE",
            provider=provider, status="ARCHIVED", params={}, version=1, created_at=now, updated_at=now))
    run = new_ulid()
    snapshot = {"source_id": source.id, "local_artifact_id": artifact_id}
    if topic:
        snapshot["local_topic"] = topic
    conn.execute(insert(DiscoveryRun).values(
        id=run, profile_id=profile, account_id=account_id, intent="CLIP_SOURCE", provider=provider,
        trigger="MANUAL", requested_by=actor, profile_version=1, params=snapshot,
        params_sha256=request_sha256(snapshot), data_origin="LOCAL_IMPORT", state="COMPLETED",
        counts={"candidates": 1, "kept": 1}, created_at=now, started_at=now, finished_at=now))
    conn.execute(insert(DiscoveryEvent).values(
        run_id=run, account_id=account_id, source_id=source.id, intent="CLIP_SOURCE", status="KEPT",
        matched_queries=[], first_query_index=0, page_index=0, position=1, created_at=now))
    audit.record(conn, actor=actor, action="discovery.original.link", entity_type="artifact", entity_id=artifact_id,
                 detail={"account_id": account_id, "discovery_run_id": run, "source_id": source.id})
    return {"source_id": source.id, "discovery_run_id": run, "provider": provider,
            "external_id": code, "association": "OPERATOR_DECLARED"}
