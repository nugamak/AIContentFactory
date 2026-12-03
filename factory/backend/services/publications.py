"""Explicit local preparation for one edit and YouTube destination (PD-CONTENTITEM, PD-YOUTUBE)."""
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Connection, Engine, select

from factory.backend.database.base import write_transaction
from factory.backend.database.models import PlatformConnection, Publication, ReviewDecision
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service as review
from factory.backend.services import audit

publications = Publication.__table__
decisions = ReviewDecision.__table__


def _selected_channel(conn: Connection, account: str, connection_id: str) -> str:
    row = conn.execute(select(PlatformConnection.channel_id, PlatformConnection.selected).where(
        PlatformConnection.account_id == account, PlatformConnection.id == connection_id,
        PlatformConnection.platform == "YOUTUBE")).one_or_none()
    if row is None:
        raise review.ReviewError("CHANNEL_NOT_FOUND", "Unknown channel for this account.", 404)
    if not row.selected:
        raise review.ReviewError("CHANNEL_SELECTION_CHANGED", "Select this destination before preparing the publication.")
    return row.channel_id


def _receipt(conn: Connection, account: str, item_id: str, edit_id: str, connection_id: str) -> dict[str, Any] | None:
    # The reviewed artifact and digest belong to an immutable decision, including after an Undo.
    row = conn.execute(select(
        publications.c.id, publications.c.account_id, publications.c.content_item_id, publications.c.edit_version_id,
        publications.c.connection_id, publications.c.decision_id, publications.c.state, publications.c.generation,
        publications.c.rights_version, publications.c.rights_class,
        decisions.c.subject_artifact_id.label("artifact_id"), decisions.c.subject_artifact_sha256.label("sha256"),
    ).join(decisions, decisions.c.id == publications.c.decision_id).where(
        publications.c.account_id == account, publications.c.content_item_id == item_id,
        publications.c.edit_version_id == edit_id, publications.c.connection_id == connection_id)).mappings().one_or_none()
    return dict(row) if row is not None else None


def lock_preparation(conn: Connection, account: str, publication_id: str) -> None:
    # SQLite holds BEGIN IMMEDIATE. Row-locking databases serialize marker confirmation and submission here.
    if conn.scalar(select(publications.c.id).where(publications.c.account_id == account,
                                                   publications.c.id == publication_id).with_for_update()) is None:
        raise review.ReviewError("PREPARATION_CHANGED", "The local preparation no longer exists.")


def read(engine: Engine, account: str, item_id: str, edit_id: str, connection_id: str) -> dict[str, Any]:
    with engine.connect() as conn:
        receipt = _receipt(conn, account, item_id, edit_id, connection_id)
    if receipt is None:
        raise review.ReviewError("PUBLICATION_NOT_FOUND", "No local preparation exists for this destination and edit.", 404)
    return receipt


def prepare(engine: Engine, paths: MediaPaths, account: str, item_id: str, edit_id: str, connection_id: str, *,
            artifact_id: str, decision_id: str, rights_version: int, expected_generation: int) -> dict[str, Any]:
    with engine.connect() as conn:
        channel_id = _selected_channel(conn, account, connection_id)
    checked = review.check_publication_master(engine, paths, account, item_id, edit_id, artifact_id)
    with write_transaction(engine) as conn:
        if _selected_channel(conn, account, connection_id) != channel_id:
            raise review.ReviewError("CHANNEL_SELECTION_CHANGED", "The selected destination changed during preparation.")
        binding = review.confirm_publication_master(conn, account, checked)
        if (binding["decision_id"], binding["rights_version"]) != (decision_id, rights_version):
            raise review.ReviewError("READINESS_CHANGED", "Check the current approval and source rights again.")
        previous = _receipt(conn, account, item_id, edit_id, connection_id)
        if previous and (previous["decision_id"], previous["rights_version"]) == (decision_id, rights_version):
            return previous
        generation = previous["generation"] if previous else 0
        if generation != expected_generation:
            raise review.ReviewError("PREPARATION_CHANGED", "Read the current local preparation before replacing it.")
        values = dict(decision_id=decision_id, rights_version=rights_version, rights_class=binding["rights_class"],
                      generation=generation + 1)
        if previous is None:
            stmt = publications.insert().values(account_id=account, content_item_id=item_id, edit_version_id=edit_id,
                                                connection_id=connection_id, state="PREPARED", **values)
        else:
            stmt = publications.update().where(publications.c.id == previous["id"]).values(**values)
        publication_id = conn.scalar(stmt.returning(publications.c.id))
        audit.record(conn, actor="ui", action="publication.prepare", entity_type="PUBLICATION",
                     entity_id=publication_id, detail={"account_id": account, "connection_id": connection_id,
                                                      "artifact_id": artifact_id, **values})
        return {**values, "id": publication_id, "account_id": account, "connection_id": connection_id,
                "content_item_id": item_id, "edit_version_id": edit_id, "artifact_id": artifact_id,
                "sha256": binding["sha256"], "state": "PREPARED"}


def private_video(title: str, description: str, made_for_kids: bool | None,
                  contains_synthetic_media: bool | None) -> dict[str, Any]:
    if not title.strip() or len(title) > 100 or "<" in title or ">" in title:
        raise review.ReviewError("INVALID_VIDEO_TITLE", "Use a nonblank title of at most 100 characters without < or >.", 422)
    if len(description.encode("utf-8")) > 5000 or "<" in description or ">" in description:
        raise review.ReviewError("INVALID_VIDEO_DESCRIPTION", "Use at most 5000 UTF-8 bytes without < or >.", 422)

    status: dict[str, Any] = {"privacyStatus": "private"}
    if made_for_kids is not None:
        status["selfDeclaredMadeForKids"] = made_for_kids
    if contains_synthetic_media is not None:
        status["containsSyntheticMedia"] = contains_synthetic_media
    return {"snippet": {"title": title, "description": description}, "status": status}


@contextmanager
def checked_preparation(engine: Engine, paths: MediaPaths, account: str, item_id: str, edit_id: str,
                        connection_id: str, expected_generation: int, *, write: bool = False):
    receipt = read(engine, account, item_id, edit_id, connection_id)
    if receipt["state"] != "PREPARED" or receipt["generation"] != expected_generation:
        raise review.ReviewError("PREPARATION_CHANGED", "Read the current local preparation.")
    checked = review.check_publication_master(engine, paths, account, item_id, edit_id, receipt["artifact_id"])
    with (write_transaction(engine) if write else engine.connect()) as conn:
        if write:
            lock_preparation(conn, account, receipt["id"])
        _selected_channel(conn, account, connection_id)
        if _receipt(conn, account, item_id, edit_id, connection_id) != receipt:
            raise review.ReviewError("PREPARATION_CHANGED", "The local preparation changed during the check.")
        binding = review.confirm_publication_master(conn, account, checked)
        if any(binding[key] != receipt[key] for key in ("decision_id", "artifact_id", "sha256", "rights_version", "rights_class")):
            raise review.ReviewError("READINESS_CHANGED", "Refresh the local preparation for the current approval and rights.")

        yield conn, receipt


def youtube_package_preview(engine: Engine, paths: MediaPaths, account: str, item_id: str, edit_id: str,
                           connection_id: str, *, expected_generation: int, title: str, description: str,
                           made_for_kids: bool | None, contains_synthetic_media: bool | None) -> dict[str, Any]:
    """Preview exactly the operator's metadata without recording a marker or a confirmation."""
    video = private_video(title, description, made_for_kids, contains_synthetic_media)
    with checked_preparation(engine, paths, account, item_id, edit_id, connection_id, expected_generation) as (_, receipt):
        return {"local_preview": True, "receipt": receipt, "video": video}
