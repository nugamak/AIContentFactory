"""Local operator confirmation of the exact private package containing its assigned recovery marker."""
import re
from uuid import uuid4

from sqlalchemy import Connection, select

from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.database.models import PublicationAttempt, YouTubePackageMarker
from factory.backend.review.service import ReviewError
from factory.backend.services import audit
from factory.backend.services.youtube_reconciliation import MARKER_PATTERN

markers = YouTubePackageMarker.__table__


def _generation(publication_id: str, generation: int):
    return (markers.c.publication_id == publication_id) & (markers.c.generation == generation)


def _current(conn, scope):
    return conn.scalar(select(markers.c.marker).where(scope, markers.c.confirmed.is_(True)))


def _require_open(conn: Connection, publication_id: str) -> None:
    if conn.scalar(select(PublicationAttempt.job_id).where(PublicationAttempt.publication_id == publication_id)):
        raise ReviewError("SUBMISSION_ALREADY_CLAIMED", "An upload attempt already owns the original package.")


def propose(conn: Connection, receipt: dict, draft: dict) -> dict:
    publication_id, generation = receipt["id"], receipt["generation"]
    _require_open(conn, publication_id)
    scope = _generation(publication_id, generation)
    draft_sha = hash_payload(draft)
    marker = conn.scalar(select(markers.c.marker).where(scope, markers.c.draft_sha256 == draft_sha))
    issued = marker or "aicf:" + uuid4().hex
    text = draft["snippet"]["description"]
    if any(re.fullmatch(MARKER_PATTERN, line) for line in text.splitlines()):
        raise ReviewError("DESCRIPTION_HAS_MARKER", "Remove the existing recovery marker before requesting a new one.", 422)
    final_text = text + ("\n" if text else "") + issued
    if len(final_text.encode("utf-8")) > 5000:
        raise ReviewError("MARKED_DESCRIPTION_TOO_LONG", "The final description including its marker exceeds 5000 UTF-8 bytes.", 422)
    video = {**draft, "snippet": {**draft["snippet"], "description": final_text}}
    if marker is None:
        conn.execute(markers.insert().values(publication_id=publication_id, generation=generation,
                     marker=issued, draft_sha256=draft_sha, package_sha256=hash_payload(video),
                     description_sha256=sha256_hex(final_text), confirmed=False))
    return {"local_preview": True, "receipt": receipt, "video": video,
            "marker": issued, "current_marker": _current(conn, scope)}


def confirm(conn: Connection, receipt: dict, video: dict, marker: str, expected_current: str | None) -> dict:
    scope = _generation(receipt["id"], receipt["generation"])
    offered = conn.execute(select(markers.c.confirmed, markers.c.package_sha256, markers.c.description_sha256)
                           .where(scope, markers.c.marker == marker)).one_or_none()
    text_sha = sha256_hex(video["snippet"]["description"])
    if offered is None or offered.package_sha256 != hash_payload(video) or offered.description_sha256 != text_sha:
        raise ReviewError("MARKED_PACKAGE_CHANGED", "Preview and confirm the exact marked package.")
    if not offered.confirmed:
        _require_open(conn, receipt["id"])
        if _current(conn, scope) != expected_current:
            raise ReviewError("MARKED_PACKAGE_CHANGED", "Another confirmation changed this preparation.")
        conn.execute(markers.update().where(scope, markers.c.confirmed.is_(True)).values(confirmed=False))
        conn.execute(markers.update().where(scope, markers.c.marker == marker).values(confirmed=True))
        audit.record(conn, actor="ui", action="publication.confirm_package", entity_type="PUBLICATION",
                     entity_id=receipt["id"], detail={"generation": receipt["generation"],
                                                     "package_sha256": offered.package_sha256, "description_sha256": text_sha})
    return {"confirmed": True, "receipt": receipt, "video": video, "marker": marker}


def export_confirmation(conn: Connection, receipt: dict, video: dict, marker: str) -> dict:
    """Read the exact private-session input, without issuing or confirming any marker."""
    _require_open(conn, receipt["id"])
    scope = _generation(receipt["id"], receipt["generation"])
    if _current(conn, scope) != marker:
        raise ReviewError("MARKED_PACKAGE_CHANGED", "Check the currently confirmed package.")
    check_claim(conn, receipt["id"], receipt["generation"], hash_payload(video),
                video["snippet"]["description"], require_confirmed=True)
    return {"confirmed": True, "receipt": receipt, "video": video, "marker": marker}


def check_claim(conn: Connection, publication_id: str, generation: int, package_sha: str, description: str, *,
                require_confirmed: bool = False) -> None:
    """Confirm every issued marker used in a job, without locking an ordinary draft on preview."""
    scope = _generation(publication_id, generation)
    confirmed = conn.scalar(select(markers.c.package_sha256).where(scope, markers.c.confirmed.is_(True)))
    if confirmed is None and not require_confirmed:
        lines = [line for line in description.splitlines() if re.fullmatch(MARKER_PATTERN, line)]
        if not lines or not conn.scalar(select(markers.c.marker).where(markers.c.marker.in_(lines)).limit(1)):
            return
    elif confirmed == package_sha:
        return
    raise ReviewError("MARKED_PACKAGE_CONFIRMATION_REQUIRED", "Confirm this exact package before submission.")
