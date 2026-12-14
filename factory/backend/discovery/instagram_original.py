"""An operator-declared reference for a supplied original. No remote metadata or rights inference."""
import re

from sqlalchemy import insert, select

from factory.backend.core.ids import new_ulid
from factory.backend.database.models import DiscoveryEvent, DiscoveryProfile, DiscoveryRun
from factory.backend.discovery.sources import ensure_source
from factory.backend.services import audit


def shortcode(url: str) -> str | None:
    match = re.fullmatch(r"https://(?:www\.)?instagram\.com/(?:p|reel)/([A-Za-z0-9_-]{1,64})/?", url)
    return match[1] if match else None


def associate(conn, account_id, actor, code, artifact_id, now):
    """Call only inside the S1 write transaction. Only the identity is shared across tenants."""
    source = ensure_source(conn, provider="INSTAGRAM", external_id=code,
                           canonical_url=f"https://www.instagram.com/p/{code}/", now=now)
    # This profile is a history bucket only. It must never enter YouTube search or allocation.
    profile = conn.scalar(select(DiscoveryProfile.id).where(
        DiscoveryProfile.account_id == account_id, DiscoveryProfile.provider == "INSTAGRAM",
        DiscoveryProfile.status == "ARCHIVED", DiscoveryProfile.name == "Instagram originals"))
    if not profile:
        profile = new_ulid()
        conn.execute(insert(DiscoveryProfile).values(
            id=profile, account_id=account_id, name="Instagram originals", intent="CLIP_SOURCE",
            provider="INSTAGRAM", status="ARCHIVED", params={}, version=1, created_at=now, updated_at=now))
    run = new_ulid()
    from factory.backend.pipeline.ingest import request_sha256
    snapshot = {"source_id": source.id, "local_artifact_id": artifact_id}
    conn.execute(insert(DiscoveryRun).values(
        id=run, profile_id=profile, account_id=account_id, intent="CLIP_SOURCE", provider="INSTAGRAM",
        trigger="MANUAL", requested_by=actor, profile_version=1, params=snapshot,
        params_sha256=request_sha256(snapshot), data_origin="LOCAL_IMPORT", state="COMPLETED",
        counts={"candidates": 1, "kept": 1}, created_at=now, started_at=now, finished_at=now))
    conn.execute(insert(DiscoveryEvent).values(
        run_id=run, account_id=account_id, source_id=source.id, intent="CLIP_SOURCE", status="KEPT",
        matched_queries=[], first_query_index=0, page_index=0, position=1, created_at=now))
    audit.record(conn, actor=actor, action="discovery.original.link", entity_type="artifact", entity_id=artifact_id,
                 detail={"account_id": account_id, "discovery_run_id": run, "source_id": source.id})
    return {"source_id": source.id, "discovery_run_id": run, "provider": "INSTAGRAM",
            "external_id": code, "association": "OPERATOR_DECLARED"}
