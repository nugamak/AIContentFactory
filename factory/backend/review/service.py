"""S2.1 Edit / Review foundation: reads, the lazy seed, version creation, reject and undo (DECISIONS S2-EDITDOC-*).

Every query names the account; another account's object is "not found" (404). Reads never write. A mutation reads and
checks its inputs (the transcript, the pool for the seed) with no transaction open, then commits in ONE short
BEGIN IMMEDIATE transaction that re-checks what it read: the item's ``version`` (optimistic concurrency), its current
pointers and the bound artifact rows.

* The lazy seed (S2-EDITDOC-04): an item without a version gets v1 (``s1.seed/1``: the item's exact range, the original
  candidate's word indexes) inside the transaction of the first mutation that needs a version.
* Version creation (S2-EDITDOC-02, 08): the Idempotency-Key is looked up before anything else; a new current version
  resets the review projection to NEW; ``version`` + 1 once.
* Review (S2-EDITDOC-06, 07, 19): REJECTED or CLEARED (Undo). A replay (the projection already equals the request) is
  recognised before the stale check and writes nothing. There is no APPROVE in S2.1.

Nothing here touches a PipelineRun, an S1 artifact, the S1 QA fields or the item's S1 range.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, func, insert, select, update

from factory.backend.asr import transcript as tr
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Artifact, ContentItem, EditDocumentVersion, PipelineRun, ReviewDecision
from factory.backend.pipeline import artifacts
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc
from factory.backend.review.reasons import why
from factory.backend.selection.config import canonical_json
from factory.backend.selection.pool import PoolInvalid, loads_pool
from factory.backend.selection.transcript_view import TranscriptView, TranscriptViewInvalid, view_of

_items = ContentItem.__table__
_runs = PipelineRun.__table__
_art = Artifact.__table__
_versions = EditDocumentVersion.__table__
_decisions = ReviewDecision.__table__

REVIEWABLE_RUN_STATE = "COMPLETED"
REJECT_REASONS = ("NOT_INTERESTING", "WEAK_HOOK", "BAD_START", "BAD_END", "DUPLICATE", "AUDIO_ISSUE", "VIDEO_ISSUE",
                  "CONTENT_MISMATCH", "RIGHTS_CONCERN", "OTHER")
NOTE_MAX = 500
CONTEXT_WORDS = 150            # words shown on each side of the range in the edit view


class ReviewError(Exception):
    """A refused review command or read. ``code`` is stable for the UI; ``message`` is safe to show."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# -- lookups -------------------------------------------------------------------------------------------------------

def account_id(engine: Engine, slug: str) -> str:
    with engine.connect() as conn:
        found = conn.execute(select(Account.id).where(Account.slug == slug)).scalar_one_or_none()
    if found is None:
        raise ReviewError("ACCOUNT_NOT_FOUND", "Unknown account.", 404)
    return found


def _item(conn: Connection, account: str, item_id: str) -> dict[str, Any]:
    row = conn.execute(select(_items).where(_items.c.id == item_id, _items.c.account_id == account)).mappings().first()
    if row is None:
        raise ReviewError("ITEM_NOT_FOUND", "Unknown clip.", 404)
    return dict(row)


def _run(conn: Connection, account: str, run_id: str) -> dict[str, Any]:
    row = conn.execute(select(_runs).where(_runs.c.id == run_id, _runs.c.account_id == account)).mappings().first()
    if row is None:
        raise ReviewError("RUN_NOT_FOUND", "Unknown project.", 404)
    return dict(row)


def _artifact(conn: Connection, account: str, artifact_id: str | None) -> dict[str, Any] | None:
    if artifact_id is None:
        return None
    row = conn.execute(select(_art).where(_art.c.id == artifact_id, _art.c.account_id == account)).mappings().first()
    return dict(row) if row is not None else None


def _version(conn: Connection, item: Mapping[str, Any], version_id: str | None) -> dict[str, Any] | None:
    if version_id is None:
        return None
    row = conn.execute(select(_versions).where(_versions.c.id == version_id,
                                               _versions.c.content_item_id == item["id"])).mappings().first()
    return dict(row) if row is not None else None


def _decision(conn: Connection, item: Mapping[str, Any], decision_id: str | None) -> dict[str, Any] | None:
    if decision_id is None:
        return None
    row = conn.execute(select(_decisions).where(_decisions.c.id == decision_id,
                                                _decisions.c.content_item_id == item["id"])).mappings().first()
    return dict(row) if row is not None else None


def reviewable(item: Mapping[str, Any], run: Mapping[str, Any]) -> bool:
    """A suggestion a person can review: its run COMPLETED, its preview READY and its technical QA PASS."""
    return (run["state"] == REVIEWABLE_RUN_STATE and item["preview_state"] == "READY"
            and item["suggestion_qa_state"] == "PASS")


def _require_reviewable(conn: Connection, account: str, item: Mapping[str, Any]) -> dict[str, Any]:
    run = _run(conn, account, item["pipeline_run_id"])
    if run["state"] != REVIEWABLE_RUN_STATE:
        raise ReviewError("RUN_NOT_REVIEWABLE", "This project has not finished preparing its suggestions.")
    if not reviewable(item, run):
        raise ReviewError("ITEM_NOT_REVIEWABLE", "This suggestion did not pass its technical check.")
    return run


# -- the seed and the bound inputs (S2-EDITDOC-03, 04) --------------------------------------------------------------

@dataclass(frozen=True)
class Inputs:
    """The source and transcript rows a version binds, as read (re-checked inside the commit)."""

    source: dict[str, Any]
    transcript: dict[str, Any]

    def refs(self) -> tuple[dict[str, str], dict[str, str]]:
        return ({"artifact_id": self.source["id"], "sha256": self.source["sha256"]},
                {"artifact_id": self.transcript["id"], "sha256": self.transcript["sha256"]})


def _inputs(conn: Connection, account: str, item: Mapping[str, Any], run: Mapping[str, Any]) -> Inputs:
    source = _artifact(conn, account, run["source_artifact_id"])
    if source is None or source["artifact_class"] != "SOURCE_LOCAL" or source["state"] != "COMPLETE":
        raise ReviewError("SOURCE_MISSING", "The source video of this project is no longer available.")
    transcript = _artifact(conn, account, item["transcript_artifact_id"])
    if (transcript is None or transcript["artifact_class"] != tr.ARTIFACT_CLASS or transcript["state"] != "COMPLETE"
            or transcript["pipeline_run_id"] != run["id"]):
        raise ReviewError("TRANSCRIPT_CHANGED", "The transcript of this clip is no longer the one it was made from.")
    return Inputs(source, transcript)


def _read_file(paths: MediaPaths, account: str, row: Mapping[str, Any]) -> bytes | None:
    """The bytes of a COMPLETE artifact if they are the recorded ones (G2), else None."""
    path = paths.resolve_rel(account, row["rel_path"])
    try:
        data = path.read_bytes() if artifacts.file_ok(path, row["size_bytes"]) else None
    except OSError:
        raise ReviewError("STORAGE_UNAVAILABLE", "A file could not be read; try again.", 503) from None
    if data is None or hashlib.sha256(data).hexdigest() != row["sha256"]:
        return None
    return data


def seed_payload(conn: Connection, paths: MediaPaths, account: str, item: Mapping[str, Any],
                 run: Mapping[str, Any], inputs: Inputs) -> dict[str, Any]:
    """S2-EDITDOC-04: v1 = the item's exact S1 range with the original candidate's word indexes (``s1.seed/1``)."""
    rank = (run["checkpoint"] or {}).get("rank") or {}
    pool_row = _artifact(conn, account, rank.get("pool_artifact_id"))
    unavailable = ReviewError("SEED_UNAVAILABLE", "The original suggestion record of this clip is not available.")
    if (pool_row is None or pool_row["state"] != "COMPLETE" or pool_row["pipeline_run_id"] != run["id"]
            or pool_row["sha256"] != rank.get("pool_sha256")):
        raise unavailable
    data = _read_file(paths, account, pool_row)
    if data is None:
        raise unavailable
    try:
        pool = loads_pool(data)
    except PoolInvalid:
        raise unavailable from None
    if pool["inputs"]["transcript_sha256"] != inputs.transcript["sha256"]:
        raise ReviewError("TRANSCRIPT_CHANGED", "The transcript of this clip is no longer the one it was made from.")
    candidate = next((c for c in pool["candidates"] if c["id"] == item["pool_candidate_id"]), None)
    if candidate is None or (candidate["start_us"], candidate["end_us"]) != (item["source_start_us"],
                                                                             item["source_end_us"]):
        raise unavailable
    source_ref, transcript_ref = inputs.refs()
    return editdoc.build(source=source_ref, transcript=transcript_ref, first_word=candidate["first_word"],
                         last_word=candidate["last_word"], start_us=item["source_start_us"],
                         end_us=item["source_end_us"], algo=editdoc.SEED_ALGO, framing_policy=item["framing_policy"])


def _transcript_view(paths: MediaPaths, account: str, transcript: Mapping[str, Any]) -> TranscriptView:
    data = _read_file(paths, account, transcript)
    changed = ReviewError("TRANSCRIPT_CHANGED", "The transcript of this clip is no longer the one it was made from.")
    if data is None:
        raise changed
    try:
        doc = json.loads(data.decode("utf-8"))
        tr.validate_document(doc)
        return view_of(doc, transcript_sha256=transcript["sha256"])
    except (ValueError, TranscriptViewInvalid):
        raise changed from None


def _inputs_unchanged(conn: Connection, account: str, inputs: Inputs) -> None:
    """Inside the commit: the bound rows are still COMPLETE with the sha256 that was read."""
    for row, code in ((inputs.source, "SOURCE_MISSING"), (inputs.transcript, "TRANSCRIPT_CHANGED")):
        now = _artifact(conn, account, row["id"])
        if now is None or (now["state"], now["sha256"]) != ("COMPLETE", row["sha256"]):
            raise ReviewError(code, "An input of this clip changed; reload and try again.")


def _insert_version(conn: Connection, item: Mapping[str, Any], payload: dict[str, Any], *, based_on: str | None,
                    actor: str, client_request_id: str | None = None, request_sha256: str | None = None) -> dict[str, Any]:
    number = (conn.execute(select(func.max(_versions.c.version_no)).where(
        _versions.c.content_item_id == item["id"])).scalar() or 0) + 1
    row = {"id": new_ulid(), "account_id": item["account_id"], "content_item_id": item["id"], "version_no": number,
           "kind": editdoc.KIND, "schema": editdoc.SCHEMA, "payload": payload,
           "payload_sha256": editdoc.payload_sha256(payload), "source_artifact_id": payload["source"]["artifact_id"],
           "transcript_artifact_id": payload["transcript"]["artifact_id"], "based_on_version_id": based_on,
           "client_request_id": client_request_id, "request_sha256": request_sha256, "created_by": actor,
           "created_at": utcnow()}
    conn.execute(insert(_versions).values(**row))
    return row


def _set_item(conn: Connection, item: Mapping[str, Any], **values: Any) -> None:
    """The projection update, conditional on the version that was checked; ``version`` + 1 exactly once."""
    changed = conn.execute(update(_items).where(_items.c.id == item["id"], _items.c.version == item["version"])
                           .values(**values, version=item["version"] + 1, updated_at=utcnow())).rowcount
    if changed != 1:
        raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")


# -- version creation (S2-EDITDOC-02, 08) ---------------------------------------------------------------------------

def request_sha256(body: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(dict(body))).hexdigest()


def _replayed_version(conn: Connection, item: Mapping[str, Any], key: str, digest: str) -> dict[str, Any] | None:
    row = conn.execute(select(_versions).where(_versions.c.content_item_id == item["id"],
                                               _versions.c.client_request_id == key)).mappings().first()
    if row is None:
        return None
    if row["request_sha256"] != digest:
        raise ReviewError("IDEMPOTENCY_KEY_REUSED", "This request key was already used for a different edit.")
    return dict(row)


def create_version(engine: Engine, paths: MediaPaths, account: str, item_id: str, *, client_request_id: str,
                   expected_item_version: int, based_on_version_id: str | None, first_word: int, last_word: int,
                   framing_policy: str, actor: str = "ui") -> dict[str, Any]:
    body = {"expected_item_version": expected_item_version, "based_on_version_id": based_on_version_id,
            "first_word": first_word, "last_word": last_word, "framing_policy": framing_policy}
    digest = request_sha256(body)
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        replay = _replayed_version(conn, item, client_request_id, digest)
        if replay is not None:
            return {"version": version_dto(replay, current_id=item["current_edit_version_id"]), "replayed": True,
                    "item_version": item["version"]}
        run = _require_reviewable(conn, account, item)
        inputs = _inputs(conn, account, item, run)
        current = _version(conn, item, item["current_edit_version_id"])
        base = current["payload"] if current is not None else seed_payload(conn, paths, account, item, run, inputs)
    source_ref, transcript_ref = inputs.refs()
    if (base["source"], base["transcript"]) != (source_ref, transcript_ref):
        raise ReviewError("TRANSCRIPT_CHANGED", "The transcript of this clip is no longer the one it was made from.")
    if framing_policy not in editdoc.FRAMING_POLICIES:
        raise ReviewError("INVALID_EDIT_RANGE", "Unknown framing.", 422)
    view = _transcript_view(paths, account, inputs.transcript)
    try:
        start, end = editdoc.derive_range(view, first_word, last_word)
    except editdoc.EditInvalid as exc:
        raise ReviewError("INVALID_EDIT_RANGE", str(exc), 422) from None
    payload = editdoc.build(source=source_ref, transcript=transcript_ref, first_word=first_word, last_word=last_word,
                            start_us=start, end_us=end, algo=editdoc.EDIT_ALGO, framing_policy=framing_policy)
    with write_transaction(engine) as conn:
        item = _item(conn, account, item_id)
        replay = _replayed_version(conn, item, client_request_id, digest)      # authoritative, before the stale check
        if replay is not None:
            return {"version": version_dto(replay, current_id=item["current_edit_version_id"]), "replayed": True,
                    "item_version": item["version"]}
        if item["version"] != expected_item_version:
            raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
        if based_on_version_id != item["current_edit_version_id"]:
            raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
        _require_reviewable(conn, account, item)
        _inputs_unchanged(conn, account, inputs)
        parent = item["current_edit_version_id"]
        if parent is None:                                                      # the lazy seed, same transaction
            parent = _insert_version(conn, item, base, based_on=None, actor=actor)["id"]
        row = _insert_version(conn, item, payload, based_on=parent, actor=actor, client_request_id=client_request_id,
                              request_sha256=digest)
        _set_item(conn, item, current_edit_version_id=row["id"], review_state="NEW", current_review_decision_id=None)
        return {"version": version_dto(row, current_id=row["id"]), "replayed": False,
                "item_version": item["version"] + 1}


# -- review decisions (S2-EDITDOC-06, 07, 19) -----------------------------------------------------------------------

def _clean_note(note: str | None) -> str | None:
    if note is None:
        return None
    text = note.strip()
    if len(text) > NOTE_MAX:
        raise ReviewError("NOTE_TOO_LONG", f"A note is at most {NOTE_MAX} characters.", 422)
    return text or None


def review(engine: Engine, paths: MediaPaths, account: str, item_id: str, *, decision: str, expected_item_version: int,
           edit_version_id: str | None, reason_code: str | None = None, note: str | None = None,
           subject_artifact_id: str | None = None, actor: str = "ui") -> dict[str, Any]:
    """REJECTED or CLEARED (Undo) on the current version. APPROVED does not exist in S2.1."""
    if decision not in ("REJECTED", "CLEARED"):
        raise ReviewError("DECISION_UNSUPPORTED", "Only reject and undo are available.", 422)
    note = _clean_note(note)
    if decision == "REJECTED":
        if reason_code is None:
            raise ReviewError("REASON_REQUIRED", "Choose why this clip is rejected.", 422)
        if reason_code not in REJECT_REASONS:
            raise ReviewError("REASON_UNKNOWN", "Unknown reject reason.", 422)
        if reason_code == "OTHER" and note is None:
            raise ReviewError("REASON_REQUIRED", "Describe the reason when choosing 'Other'.", 422)
    elif reason_code is not None or note is not None or subject_artifact_id is not None:
        raise ReviewError("INVALID_REQUEST", "Undo takes no reason, note or subject.", 422)

    seed: dict[str, Any] | None = None
    inputs: Inputs | None = None
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        if _is_replay(conn, item, decision, edit_version_id, reason_code, note, subject_artifact_id):
            return {"item": item_state(conn, item), "replayed": True}
        if decision == "REJECTED" and item["current_edit_version_id"] is None:
            run = _require_reviewable(conn, account, item)
            inputs = _inputs(conn, account, item, run)
            seed = seed_payload(conn, paths, account, item, run, inputs)

    with write_transaction(engine) as conn:
        item = _item(conn, account, item_id)
        if _is_replay(conn, item, decision, edit_version_id, reason_code, note, subject_artifact_id):
            return {"item": item_state(conn, item), "replayed": True}
        if item["version"] != expected_item_version:
            raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
        if edit_version_id != item["current_edit_version_id"]:
            raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
        _require_reviewable(conn, account, item)
        version = _version(conn, item, item["current_edit_version_id"])
        if decision == "REJECTED":
            if version is None:
                if seed is None or inputs is None:          # the item had a version at read time and lost it: never
                    raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
                _inputs_unchanged(conn, account, inputs)
                version = _insert_version(conn, item, seed, based_on=None, actor=actor)
            subject = _subject(conn, account, item, subject_artifact_id)
            row = _insert_decision(conn, item, version, "REJECTED", reason_code, note, subject, actor)
            extra = {"current_edit_version_id": version["id"]} if item["current_edit_version_id"] is None else {}
            _set_item(conn, item, review_state="REJECTED", current_review_decision_id=row["id"], **extra)
        else:                                               # CLEARED: only from a real decision (NEW was a replay)
            if version is None:                             # a decision exists only about a persisted version
                raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
            _insert_decision(conn, item, version, "CLEARED", None, None, None, actor)
            _set_item(conn, item, review_state="NEW", current_review_decision_id=None)
        return {"item": item_state(conn, _item(conn, account, item_id)), "replayed": False}


def _is_replay(conn: Connection, item: Mapping[str, Any], decision: str, edit_version_id: str | None,
               reason_code: str | None, note: str | None, subject_artifact_id: str | None) -> bool:
    """S2-EDITDOC-07: the projection already equals the request (checked before the stale check)."""
    if decision == "CLEARED":
        return item["review_state"] == "NEW"
    current = _decision(conn, item, item["current_review_decision_id"])
    if item["review_state"] != "REJECTED" or current is None:
        return False
    target = edit_version_id
    if target is None:          # the request named the virtual seed: that is v1, if the item's first reject seeded it
        seed = conn.execute(select(_versions.c.id).where(_versions.c.content_item_id == item["id"],
                                                         _versions.c.version_no == 1)).scalar_one_or_none()
        target = seed
    return (target is not None and target == item["current_edit_version_id"] == current["edit_version_id"]
            and (current["reason_code"], current["note"], current["subject_artifact_id"])
            == (reason_code, note, subject_artifact_id))


def _subject(conn: Connection, account: str, item: Mapping[str, Any], subject_artifact_id: str | None
             ) -> dict[str, Any] | None:
    """What the person viewed: in S2.1 only the item's own committed suggestion preview."""
    if subject_artifact_id is None:
        return None
    row = _artifact(conn, account, subject_artifact_id)
    if (row is None or row["content_item_id"] != item["id"] or row["artifact_class"] != "SUGGESTION_PREVIEW"
            or row["state"] != "COMPLETE"):
        raise ReviewError("INVALID_SUBJECT", "The viewed preview is not this clip's preview.", 422)
    return row


def _insert_decision(conn: Connection, item: Mapping[str, Any], version: Mapping[str, Any], decision: str,
                     reason_code: str | None, note: str | None, subject: Mapping[str, Any] | None,
                     actor: str) -> dict[str, Any]:
    row = {"id": new_ulid(), "account_id": item["account_id"], "content_item_id": item["id"],
           "edit_version_id": version["id"], "edit_payload_sha256": version["payload_sha256"], "decision": decision,
           "reason_code": reason_code, "note": note,
           "subject_artifact_id": subject["id"] if subject is not None else None,
           "subject_artifact_sha256": subject["sha256"] if subject is not None else None,
           "decided_by": actor, "decided_at": utcnow()}
    conn.execute(insert(_decisions).values(**row))
    return row


# -- read models -----------------------------------------------------------------------------------------------------

def version_dto(row: Mapping[str, Any], *, current_id: str | None) -> dict[str, Any]:
    rng = row["payload"]["range"]
    return {"id": row["id"], "version_no": row["version_no"], "created_at": row["created_at"].isoformat(),
            "created_by": row["created_by"], "payload_sha256": row["payload_sha256"],
            "based_on_version_id": row["based_on_version_id"], "is_current": row["id"] == current_id,
            "range": _range_dto(rng), "framing": row["payload"]["framing"]["policy"]}


def _range_dto(rng: Mapping[str, Any]) -> dict[str, Any]:
    return {"first_word": rng["first_word"], "last_word": rng["last_word"], "start_us": rng["start_us"],
            "end_us": rng["end_us"], "duration_us": rng["end_us"] - rng["start_us"],
            "time_derivation_algo": rng["time_derivation_algo"]}


def item_state(conn: Connection, item: Mapping[str, Any]) -> dict[str, Any]:
    decision = _decision(conn, item, item["current_review_decision_id"])
    return {"id": item["id"], "item_version": item["version"], "review_state": item["review_state"],
            "current_edit_version_id": item["current_edit_version_id"],
            "decision": None if decision is None else {
                "decision": decision["decision"], "reason_code": decision["reason_code"], "note": decision["note"],
                "edit_version_id": decision["edit_version_id"], "decided_at": decision["decided_at"].isoformat()}}


def _card(conn: Connection, account: str, item: Mapping[str, Any], run: Mapping[str, Any]) -> dict[str, Any]:
    """One suggestion for the review screen. Never ``order_value``, scores, points, keys or fingerprints."""
    version = _version(conn, item, item["current_edit_version_id"])
    if version is not None:
        edit = {"persisted": True, "version_no": version["version_no"], "range": _range_dto(version["payload"]["range"]),
                "framing": version["payload"]["framing"]["policy"]}
    else:
        edit = {"persisted": False, "version_no": None, "framing": item["framing_policy"],
                "range": {"start_us": item["source_start_us"], "end_us": item["source_end_us"],
                          "duration_us": item["source_end_us"] - item["source_start_us"],
                          "time_derivation_algo": editdoc.SEED_ALGO}}
    preview = _artifact(conn, account, item["suggestion_preview_artifact_id"])
    technical = [r for r in item["suggestion_qa_findings"] or [] if isinstance(r, dict) and r.get("layer") == "technical"]
    return {
        **item_state(conn, item),
        "run_id": item["pipeline_run_id"], "rank": item["rank"], "label": item["label"],
        "reviewable": reviewable(item, run),
        "technical_check": {"state": item["suggestion_qa_state"],
                            "reasons": list(technical[0].get("reasons", [])) if technical else []},
        "preview": {"available": preview is not None and preview["state"] == "COMPLETE"
                    and preview["artifact_class"] == "SUGGESTION_PREVIEW" and preview["content_item_id"] == item["id"],
                    "artifact_id": item["suggestion_preview_artifact_id"]},
        "rights": {"class": item["rights_class_snapshot"], "blocked": item["rights_class_snapshot"] == "UNKNOWN"},
        "why": why(item["reasons"] or []),
        "edit": edit,
    }


def _run_dto(conn: Connection, account: str, run: Mapping[str, Any]) -> dict[str, Any]:
    items = [dict(r) for r in conn.execute(select(_items).where(
        _items.c.pipeline_run_id == run["id"], _items.c.account_id == account).order_by(_items.c.rank)).mappings()]
    cards = [_card(conn, account, i, run) for i in items]
    states = [c["review_state"] for c in cards if c["reviewable"]]
    return {"id": run["id"], "title": run["title"], "state": run["state"],
            "finished_at": run["finished_at"].isoformat() if run["finished_at"] else None,
            "counts": {"items": len(cards), "reviewable": len(states), "new": states.count("NEW"),
                       "approved": states.count("APPROVED"), "rejected": states.count("REJECTED")},
            "items": cards}


def inbox(engine: Engine, account: str) -> dict[str, Any]:
    """COMPLETED runs of the account with their suggestions, newest first."""
    with engine.connect() as conn:
        runs = [dict(r) for r in conn.execute(select(_runs).where(
            _runs.c.account_id == account, _runs.c.state == REVIEWABLE_RUN_STATE)
            .order_by(_runs.c.finished_at.desc(), _runs.c.id.desc())).mappings()]
        return {"runs": [_run_dto(conn, account, r) for r in runs]}


def run_review(engine: Engine, account: str, run_id: str) -> dict[str, Any]:
    with engine.connect() as conn:
        run = _run(conn, account, run_id)
        if run["state"] != REVIEWABLE_RUN_STATE:
            raise ReviewError("RUN_NOT_REVIEWABLE", "This project has not finished preparing its suggestions.")
        return _run_dto(conn, account, run)


def edit_view(engine: Engine, paths: MediaPaths, account: str, item_id: str) -> dict[str, Any]:
    """The current version, or the virtual (non-persisted) seed, with the words around its range. Writes nothing."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        run = _require_reviewable(conn, account, item)
        inputs = _inputs(conn, account, item, run)
        current = _version(conn, item, item["current_edit_version_id"])
        payload = current["payload"] if current is not None else seed_payload(conn, paths, account, item, run, inputs)
    view = _transcript_view(paths, account, inputs.transcript)
    rng = payload["range"]
    low, high = max(0, rng["first_word"] - CONTEXT_WORDS), min(len(view.words), rng["last_word"] + 1 + CONTEXT_WORDS)
    return {"item_id": item["id"], "item_version": item["version"], "persisted": current is not None,
            "version": version_dto(current, current_id=current["id"]) if current is not None else None,
            "based_on_version_id": current["id"] if current is not None else None,
            "range": _range_dto(rng), "framing": payload["framing"]["policy"],
            "captions": {"enabled": False},
            "words": [{"index": i, "text": view.words[i].text, "start_us": view.words[i].start_us,
                       "end_us": view.words[i].end_us} for i in range(low, high)],
            "word_count": len(view.words), "media_duration_us": view.duration_us}


def versions(engine: Engine, account: str, item_id: str) -> dict[str, Any]:
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        rows = [dict(r) for r in conn.execute(select(_versions).where(_versions.c.content_item_id == item["id"])
                                              .order_by(_versions.c.version_no)).mappings()]
        decisions = [dict(r) for r in conn.execute(select(_decisions).where(_decisions.c.content_item_id == item["id"])
                                                   .order_by(_decisions.c.decided_at, _decisions.c.id)).mappings()]
    out = []
    for row in rows:
        dto = version_dto(row, current_id=item["current_edit_version_id"])
        dto["reviews"] = [{"decision": d["decision"], "reason_code": d["reason_code"],
                           "decided_at": d["decided_at"].isoformat()} for d in decisions if d["edit_version_id"] == row["id"]]
        out.append(dto)
    return {"item_id": item["id"], "item_version": item["version"], "versions": out}


# -- the S1 preview stream -------------------------------------------------------------------------------------------

_VERIFIED: dict[tuple[str, int, int], str] = {}
_VERIFIED_LOCK = threading.Lock()


def preview_file(engine: Engine, paths: MediaPaths, account: str, item_id: str) -> tuple[Path, str]:
    """The item's own committed SUGGESTION_PREVIEW file, intact (G2). Its sha256 is verified once per file state (path,
    size, mtime) per process, not on every Range request. Returns (path, sha256)."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        row = _artifact(conn, account, item["suggestion_preview_artifact_id"])
    unavailable = ReviewError("PREVIEW_UNAVAILABLE", "The preview of this clip is not available.", 404)
    if (row is None or row["artifact_class"] != "SUGGESTION_PREVIEW" or row["state"] != "COMPLETE"
            or row["content_item_id"] != item["id"]):
        raise unavailable
    path = paths.resolve_rel(account, row["rel_path"])
    try:
        stat = path.stat()
        if stat.st_size != row["size_bytes"]:
            raise unavailable
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        with _VERIFIED_LOCK:
            known = _VERIFIED.get(key)
        if known is None:
            known = artifacts.sha256_checked(path)
            with _VERIFIED_LOCK:
                _VERIFIED[key] = known
    except FileNotFoundError:
        raise unavailable from None
    except OSError:
        raise ReviewError("STORAGE_UNAVAILABLE", "The preview could not be read; try again.", 503) from None
    if known != row["sha256"]:
        raise unavailable
    return path, row["sha256"]
