"""A manually returned MP4 belongs to one account and one frozen Daily shot."""
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select

from factory.backend.core.ids import hash_payload
from factory.backend.creative import wan_prop
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.review.service import ReviewError


KIND = "returned_take"
_versions = CreativeVersion.__table__


def _key(packet, scene_id, digest):
    return str(uuid5(NAMESPACE_URL, hash_payload([packet, scene_id, digest])))


def bindings(frames):
    fields = ("sha256", "grant_sha256", "rights", "rights_evidence_sha256", "provider", "direction_sha256")
    return {f["scene_id"]: {key: f.get(key) for key in fields} for f in frames if f.get("role") == "returned_take"}


def _rows(account, packet):
    query = select(_versions.c.payload, _versions.c.digest).where(
        _versions.c.account_id == account, _versions.c.kind == KIND,
        _versions.c.payload["packet_sha256"].as_string() == packet,
        _versions.c.version == 1)
    withdrawn = _versions.alias()
    return query.where(~select(withdrawn.c.version).where(withdrawn.c.account_id == account,
        withdrawn.c.kind == KIND, withdrawn.c.document_id == _versions.c.document_id, withdrawn.c.version == 2).exists())


def eligible(conn, account, packet):
    """Recheck protected character assets and the local media type on every use."""
    grants = {}
    rows = conn.execute(_rows(account, packet)).all()
    if not rows:
        return grants
    available = set(conn.scalars(select(CreativeReference.digest).where(
        CreativeReference.account_id == account, CreativeReference.media_type == "video/mp4",
        CreativeReference.digest.in_([r.payload["digest"] for r in rows]))))
    available.difference_update(_character_assets(conn, account))
    for grant, identity in rows:
        if hash_payload(grant) != identity:
            raise ReviewError("CUT_TAKE_CHANGED", "Stored take provenance changed")
        if "local_prop" in grant and wan_prop.image(conn, account, grant["local_prop"]) is None:
            continue
        if grant["digest"] in available:
            grants[(grant["scene_id"], grant["digest"])] = (grant, identity)
    # A linked take pins every predecessor, including transitive frame dependencies.
    # Retiring an earlier grant also invalidates its derivatives at edit and Review time.
    live = {identity for _, identity in grants.values()}
    return {key: pair for key, pair in grants.items() if live.issuperset(pair[0].get("source_grants", []))}


def _character_assets(conn, account):
    refs = select(_versions.c.payload["references"]).where(
        _versions.c.account_id == account, _versions.c.kind == "character")
    return {ref["digest"] for group in conn.scalars(refs) for ref in group}


def attach(conn, account, packet, shot, grant):
    if grant["fictional_visual_only"] is not True:
        raise ReviewError("CUT_TAKE_PERMISSION_REQUIRED", "Confirm local editing rights and fictional footage", 422)
    if (grant["packet_sha256"] != packet or grant["scene_id"] != shot["scene_id"]
            or grant["direction_sha256"] != shot["direction_sha256"]):
        raise ReviewError("CUT_PACKET_STALE", "Open the current shot before importing a take")
    digest = grant["digest"]
    if digest in _character_assets(conn, account):
        raise ReviewError("CUT_TAKE_CHARACTER_REFERENCE", "A planning reference cannot be reclassified as a returned take")
    size = conn.scalar(select(func.length(CreativeReference.data)).where(
        CreativeReference.account_id == account, CreativeReference.digest == digest, CreativeReference.media_type == "video/mp4"))
    if not size or size > 4 * 1024 * 1024:
        raise ReviewError("CUT_TAKE_UNAVAILABLE", "Import a local MP4 into the selected account")
    key = _key(packet, shot["scene_id"], digest)
    identity = hash_payload(grant)
    stored = conn.execute(select(_versions.c.version, _versions.c.digest).where(_versions.c.account_id == account,
        _versions.c.kind == KIND, _versions.c.document_id == key).order_by(_versions.c.version.desc()).limit(1)).one_or_none()
    if stored is None:
        conn.execute(_versions.insert().values(account_id=account, kind=KIND, document_id=key, version=1,
                                              payload=grant, digest=identity))
    elif stored.version != 1 or stored.digest != identity:
        raise ReviewError("CUT_TAKE_GRANT_CHANGED", "This take already has different provenance")
    return {"digest": digest, "scene_id": shot["scene_id"], "grant_sha256": identity}


def withdraw(conn, account, packet, scene, digest, expected_grant):
    key = _key(packet, scene, digest)
    records = dict(conn.execute(select(_versions.c.version, _versions.c.digest).where(_versions.c.account_id == account,
        _versions.c.kind == KIND, _versions.c.document_id == key)).all())
    if records.get(1) != expected_grant:
        raise ReviewError("CUT_TAKE_UNAVAILABLE", "The selected permission does not belong to this shot", 404)
    if 2 not in records:
        revoked = {"withdrawn_grant_sha256": expected_grant}
        conn.execute(_versions.insert().values(account_id=account, kind=KIND, document_id=key, version=2,
                                              payload=revoked, digest=hash_payload(revoked)))
    return {"withdrawn": True}
