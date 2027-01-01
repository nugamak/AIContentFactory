"""S2 Edit / Review: reads, the lazy seed, version creation, the approval master, approve, reject and undo
(DECISIONS S2-EDITDOC-*, S2.2-*).

Every query names the account; another account's object is "not found" (404). Reads never write. A mutation reads and
checks its inputs (the transcript, the pool for the seed, a master's bytes) with no transaction open, then commits in
ONE short BEGIN IMMEDIATE transaction that re-checks what it read: the item's ``version`` (optimistic concurrency), its
current pointers and the bound artifact rows.

* The lazy seed (S2-EDITDOC-04): an item without a version gets v1 (``s1.seed/1``: the item's exact range, the original
  candidate's word indexes) inside the transaction of the first mutation that needs a version.
* Version creation (S2-EDITDOC-02, 08): the Idempotency-Key is looked up before anything else; a new current version
  resets the review projection to NEW; ``version`` + 1 once. Then, as an optimisation only, the item's live renders of
  other payloads are cancelled (S2.2-SUPERSEDED).
* The approval master (S2.2-API, S2.2-FAMILY, S2.2-DEMOTION): a request answers READY with an intact master, or names the
  one job of the master's producer identity; a master is demoted only when this request's own G2 proved that exact
  master missing or changed. The status read never writes.
* Review (S2-EDITDOC-06, 07, 19; S2.2-APPROVE, S2.2-REPLAY): APPROVED, REJECTED or CLEARED (Undo). A replay (the
  projection already equals the request) is recognised before the stale check and writes nothing.

Nothing here touches a PipelineRun, an S1 artifact, the S1 QA fields or the item's S1 range.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

from sqlalchemy import Connection, Engine, func, insert, select, update
from sqlalchemy.exc import OperationalError

from factory.backend.asr import transcript as tr
from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import hash_payload, new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import (
    Account,
    Artifact,
    ContentItem,
    EditDocumentVersion,
    Job,
    PipelineRun,
    ReviewDecision,
)
from factory.backend.jobs.queue import cancel_in
from factory.backend.pipeline import artifacts, ingest
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import captions, editdoc, family, master, openedit, pause_cuts
from factory.backend.review.reasons import why
from factory.backend.selection.config import canonical_json
from factory.backend.selection.pool import PoolInvalid, loads_pool
from factory.backend.selection.transcript_view import TranscriptView, TranscriptViewInvalid, view_of

log = get_logger(__name__)
_items = ContentItem.__table__
_runs = PipelineRun.__table__
_art = Artifact.__table__
_versions = EditDocumentVersion.__table__
_decisions = ReviewDecision.__table__
_jobs = Job.__table__

REVIEWABLE_RUN_STATE = "COMPLETED"
REJECT_REASONS = ("NOT_INTERESTING", "WEAK_HOOK", "BAD_START", "BAD_END", "DUPLICATE", "AUDIO_ISSUE", "VIDEO_ISSUE",
                  "CONTENT_MISMATCH", "RIGHTS_CONCERN", "OTHER")
NOTE_MAX = 500
CONTEXT_WORDS = 150            # words shown on each side of the range in the edit view
RENDER_ROUNDS = 3              # S2.2-DEMOTION: an unseen master is validated outside the transaction at most this often
SUBJECT_CLASSES = ("SUGGESTION_PREVIEW", master.ARTIFACT_CLASS)          # what a reject may name as viewed
# S2.2-STATUS: the render status of the family's last job; COMPLETED without a master is a new start.
_JOB_STATUS = {"QUEUED": "QUEUED", "LEASED": "QUEUED", "WAITING_RESOURCE": "QUEUED", "RUNNING": "RUNNING",
               "RETRY_SCHEDULED": "RETRYING", "FAILED": "FAILED", "DEAD_LETTER": "FAILED", "CANCELLED": "CANCELLED",
               "COMPLETED": "NOT_STARTED"}
FAILURE_SHOWN = ("FAILED", "DEAD_LETTER", "RETRY_SCHEDULED")                 # requeue keeps an old last_error
QA_REASONS = frozenset({"CORRUPT_MEDIA", "VIDEO_STREAM_MISSING", "AUDIO_STREAM_MISSING", "MEDIA_FORMAT_MISMATCH",
                        "DURATION_MISMATCH", "BLACK_OUTPUT", "SILENT_AUDIO", "AUDIO_INTENT_MISMATCH"})
_FAILURE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*Error: )?([A-Z][A-Z0-9_]*)(?::\s*(.*))?$", re.DOTALL)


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
                                                _decisions.c.account_id == item["account_id"],
                                                _decisions.c.content_item_id == item["id"])).mappings().first()
    return dict(row) if row is not None else None


def reviewable(item: Mapping[str, Any], run: Mapping[str, Any]) -> bool:
    """A suggestion a person can review: its run COMPLETED, its preview READY and its technical QA PASS."""
    if item.get("selection_source") == editdoc.WHOLE_SOURCE:
        return (run["state"] == REVIEWABLE_RUN_STATE and run["producer"] == "GENERATIVE"
                and item["current_edit_version_id"] is not None)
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
    transcript: dict[str, Any] | None

    def refs(self) -> tuple[dict[str, str], dict[str, str] | None]:
        return ({"artifact_id": self.source["id"], "sha256": self.source["sha256"]},
                {"artifact_id": self.transcript["id"], "sha256": self.transcript["sha256"]} if self.transcript else None)


def _inputs(conn: Connection, account: str, item: Mapping[str, Any], run: Mapping[str, Any]) -> Inputs:
    source = _artifact(conn, account, run["source_artifact_id"])
    if source is None or source["artifact_class"] != "SOURCE_LOCAL" or source["state"] != "COMPLETE":
        raise ReviewError("SOURCE_MISSING", "The source video of this project is no longer available.")
    if item["selection_source"] == editdoc.WHOLE_SOURCE:
        return Inputs(source, None)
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


def _caption_preset(item, run):
    try:
        return captions.resolve(item["caption_preset_ref"], run["config_snapshot"])
    except ValueError as exc:
        raise ReviewError("CAPTION_PRESET_UNKNOWN", str(exc), 422) from None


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
        if row is None:
            continue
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
                   framing_policy: str, captions_enabled: bool | None = None,
                   caption_overrides: dict[str, str] | None = None, actor: str = "ui",
                   finish: openedit.Options | str | None = None, finish_manifest: Path | None = None,
                   shorten_pauses: bool | None = None) -> dict[str, Any]:
    body = {"expected_item_version": expected_item_version, "based_on_version_id": based_on_version_id,
            "first_word": first_word, "last_word": last_word, "framing_policy": framing_policy}
    if captions_enabled is not None:                       # preserve the idempotency digest of legacy requests
        body["captions_enabled"] = captions_enabled
    if caption_overrides is not None:
        if not captions.valid_overrides(caption_overrides):
            raise ReviewError("INVALID_CAPTION_WORD", "Use one printable word per transcript index.", 422)
        body["caption_overrides"] = caption_overrides
    if finish is not None:
        body["openedit"] = finish.model_dump() if isinstance(finish, openedit.Options) else finish
    if shorten_pauses is not None:
        body["shorten_pauses"] = shorten_pauses
    digest = request_sha256(body)
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        if item["selection_source"] == editdoc.WHOLE_SOURCE:
            raise ReviewError("WHOLE_COMPOSITION_IMMUTABLE", "Review the complete composition as assembled.", 422)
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
    frozen = base["captions"]
    if captions_enabled is True and not frozen["enabled"]:
        frozen = _caption_preset(item, run)
    elif captions_enabled is False:
        frozen = {"enabled": False}
    if caption_overrides is not None:
        if caption_overrides and not frozen["enabled"]:
            raise ReviewError("INVALID_CAPTION_WORD", "Enable captions before correcting a word.", 422)
        if any(int(key) >= len(view.words) for key in caption_overrides):
            raise ReviewError("INVALID_CAPTION_WORD", "The word is outside the bound transcript.", 422)
        frozen = dict(frozen)
        frozen.pop("overrides", None)
        edits = {key: text for key, text in caption_overrides.items() if text != view.words[int(key)].text}
        if edits:
            frozen["overrides"] = edits
    finishing = base.get("openedit") if frozen["enabled"] and finish != "OFF" else None
    if isinstance(finish, openedit.Options):
        if not frozen["enabled"]:
            raise ReviewError("OPENEDIT_CAPTIONS_REQUIRED", "Enable captions to use OpenEdit.", 422)
        manifest_sha = openedit.runtime_sha(finish_manifest)
        if manifest_sha is None:
            raise ReviewError("OPENEDIT_RUNTIME_UNAVAILABLE", "The local OpenEdit runtime is not configured.", 503)
        finishing = {"options": finish.model_dump(), "runtime_sha256": manifest_sha,
                     "rights_version": inputs.source["rights_version"]}
    if finishing is not None and (inputs.source["rights_class"] not in {"OWN", "LICENSED"}
                                  or inputs.source["rights_version"] != finishing["rights_version"]):
        raise ReviewError("OPENEDIT_RIGHTS_CHANGED", "Confirm the current source rights before saving OpenEdit.", 422)
    rng = base["range"]
    compacting = "pause_cuts" in base if shorten_pauses is None else shorten_pauses
    settings_changed = (frozen != base["captions"] or finishing != base.get("openedit")
                        or compacting != ("pause_cuts" in base))
    if settings_changed and (first_word, last_word) == (rng["first_word"], rng["last_word"]):
        start, end, algo = rng["start_us"], rng["end_us"], rng["time_derivation_algo"]
    else:
        try:
            start, end = editdoc.derive_range(view, first_word, last_word)
        except editdoc.EditInvalid as exc:
            raise ReviewError("INVALID_EDIT_RANGE", str(exc), 422) from None
        algo = editdoc.EDIT_ALGO
    if finishing is not None and end - start > openedit.MAX_LENGTH_US:
        raise ReviewError("OPENEDIT_DURATION_UNSUPPORTED", "OpenEdit supports clips of up to 30 seconds.", 422)
    payload = editdoc.build(source=source_ref, transcript=transcript_ref, first_word=first_word, last_word=last_word,
                            start_us=start, end_us=end, algo=algo, framing_policy=framing_policy, captions=frozen,
                            finish=finishing, compact=pause_cuts.plan(view, start, end) if compacting else None)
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
        if finishing is not None:
            now_source = _artifact(conn, account, inputs.source["id"])
            if (not now_source or now_source["rights_class"] not in {"OWN", "LICENSED"}
                    or now_source["rights_version"] != finishing["rights_version"]):
                raise ReviewError("OPENEDIT_RIGHTS_CHANGED", "The source rights changed while saving OpenEdit.")
        parent = item["current_edit_version_id"]
        if parent is None:                                                      # the lazy seed, same transaction
            parent = _insert_version(conn, item, base, based_on=None, actor=actor)["id"]
        row = _insert_version(conn, item, payload, based_on=parent, actor=actor, client_request_id=client_request_id,
                              request_sha256=digest)
        _set_item(conn, item, current_edit_version_id=row["id"], review_state="NEW", current_review_decision_id=None)
        created = {"version": version_dto(row, current_id=row["id"]), "replayed": False,
                   "item_version": item["version"] + 1}
    cancel_superseded_renders(engine, account, item_id)
    return created


def cancel_superseded_renders(engine: Engine, account: str, item_id: str) -> list[str]:
    """S2.2-SUPERSEDED, an optimisation only: cancel the item's live render jobs of another payload than the current
    version's, in ONE transaction that re-reads the current version (a job whose payload is current again is kept).
    Correctness never depends on it: the worker checks the current payload before rendering and approval needs the
    current version. A busy database skips it."""
    try:
        with write_transaction(engine) as conn:
            item = _item(conn, account, item_id)
            current = _version(conn, item, item["current_edit_version_id"])
            live = sorted(s.value for s in family.LIVE)
            jobs = conn.execute(select(_jobs.c.id, _jobs.c.payload).where(
                _jobs.c.stage == master.STAGE, _jobs.c.pipeline_id == item["pipeline_run_id"],
                _jobs.c.state.in_(live))).all()
            cancelled = [job_id for job_id, payload in jobs
                         if (payload or {}).get("content_item_id") == item["id"]
                         and (current is None or payload.get("edit_payload_sha256") != current["payload_sha256"])
                         and cancel_in(conn, job_id, reason="SUPERSEDED: a newer edit of this clip exists")]
    except OperationalError as exc:
        log.warning("review.cancel_superseded_skipped", item=item_id, error=type(exc).__name__)
        return []
    if cancelled:
        log.info("review.superseded_renders_cancelled", item=item_id, jobs=cancelled)
    return cancelled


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
    """APPROVED (S2.2-APPROVE), REJECTED or CLEARED (Undo) on the current version."""
    if decision == "APPROVED":
        return _approve(engine, paths, account, item_id, expected_item_version=expected_item_version,
                        edit_version_id=edit_version_id, subject_artifact_id=subject_artifact_id,
                        reason_code=reason_code, note=note, actor=actor)
    if decision not in ("REJECTED", "CLEARED"):
        raise ReviewError("DECISION_UNSUPPORTED", "Approve, reject and undo are the only decisions.", 422)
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
    """S2-EDITDOC-07, S2.2-REPLAY: the projection already equals the request (checked before the stale check). An
    approval replays only for the same subject bytes."""
    if decision == "CLEARED":
        return item["review_state"] == "NEW"
    current = _decision(conn, item, item["current_review_decision_id"])
    if item["review_state"] != decision or current is None or current["decision"] != decision:
        return False
    target = edit_version_id
    if target is None and decision == "REJECTED":   # the virtual seed: that is v1, if the first reject seeded it
        seed = conn.execute(select(_versions.c.id).where(_versions.c.content_item_id == item["id"],
                                                         _versions.c.version_no == 1)).scalar_one_or_none()
        target = seed
    same = (target is not None and target == item["current_edit_version_id"] == current["edit_version_id"]
            and (current["reason_code"], current["note"], current["subject_artifact_id"])
            == (reason_code, note, subject_artifact_id))
    if not same or decision != "APPROVED":
        return same
    subject = _artifact(conn, item["account_id"], subject_artifact_id)
    return subject is not None and subject["sha256"] == current["subject_artifact_sha256"]


def _subject(conn: Connection, account: str, item: Mapping[str, Any], subject_artifact_id: str | None
             ) -> dict[str, Any] | None:
    """What the person viewed: the item's own committed suggestion preview or approval master."""
    if subject_artifact_id is None:
        return None
    row = _artifact(conn, account, subject_artifact_id)
    if (row is None or row["content_item_id"] != item["id"] or row["artifact_class"] not in SUBJECT_CLASSES
            or row["state"] != "COMPLETE"):
        raise ReviewError("INVALID_SUBJECT", "The viewed video is not this clip's preview or master.", 422)
    return row


# -- approval (S2.2-APPROVE, S2.2-REPLAY, S2.2-DEMOTION) -------------------------------------------------------------

@dataclass(frozen=True)
class _Checked:
    """A master this request G2-tested with no transaction open."""

    artifact_id: str
    sha256: str
    intact: bool


def _g2(paths: MediaPaths, account: str, row: Mapping[str, Any]) -> _Checked:
    """A full, uncached G2 of exactly ``row``: intact, or proven missing / of another size / of another sha256. A file
    that cannot be read proves nothing (STORAGE_UNAVAILABLE, never a demotion)."""
    try:
        intact = artifacts.verify_complete(paths, account, dict(row))
    except OSError:
        raise ReviewError("STORAGE_UNAVAILABLE", "A file could not be read; try again.", 503) from None
    return _Checked(row["id"], row["sha256"], intact)


def _check_source_attestation(source: Mapping[str, Any]) -> None:
    # Permission to fetch and clip a source is not an attestation of distribution rights.
    if source["rights_attested_by"] == "policy:permitted-original":
        raise ReviewError("RIGHTS_UNKNOWN", "The original was granted for clipping only. Confirm distribution rights.")
    if source["rights_class"] == "UNKNOWN":
        raise ReviewError("RIGHTS_UNKNOWN", "Publishing is blocked until rights to the source are confirmed.")
    if not (source["rights_attested_by"] or "").strip() or source["rights_attested_at"] is None:
        raise ReviewError("RIGHTS_ATTESTATION_INCOMPLETE", "The source rights attestation needs an actor and date.")
    try:
        ingest.check_attestation(source["rights_class"], source["rights_basis"], source["rights_evidence_note"])
    except ingest.IngestError as exc:
        raise ReviewError(exc.code, exc.message) from exc


def offer_check(engine: Engine, paths: MediaPaths, account: str, item_id: str, *, expected_item_version: int,
                edit_version_id: str, artifact_id: str, tools: ff.FFmpegTools | None) -> dict[str, Any]:
    """Point-in-time evidence for the selected master. No decision or authorization is created."""
    rt = master.runtime(tools)

    def snapshot():
        with engine.connect() as conn:
            item = _item(conn, account, item_id)
            if item["version"] != expected_item_version or item["current_edit_version_id"] != edit_version_id:
                raise ReviewError("VERSION_SUPERSEDED", "Reload the current edit.")
            run = _require_reviewable(conn, account, item)
            version = _version(conn, item, edit_version_id)
            subject = _artifact(conn, account, artifact_id)
            if not version or not subject:
                raise ReviewError("RENDER_UNAVAILABLE", "The selected master is unavailable.")
            payload = version["payload"]
            try:
                digest = editdoc.payload_sha256(payload)
            except editdoc.EditInvalid as exc:
                raise ReviewError("RENDER_MISMATCH", "This edit is invalid.") from exc
            status = _render_status(conn, account, item, run, rt)
            if (status["state"] != "READY" or status["artifact_id"] != artifact_id
                    or digest != version["payload_sha256"] or master.approval_mismatch(subject, version) is not None):
                raise ReviewError("RENDER_MISMATCH", "Select the current master of the saved edit.")
            source = _artifact(conn, account, run["source_artifact_id"])
            if (not source or source["artifact_class"] != "SOURCE_LOCAL" or source["state"] != "COMPLETE"
                    or version["source_artifact_id"] != source["id"]
                    or payload["source"] != {"artifact_id": source["id"], "sha256": source["sha256"]}):
                raise ReviewError("SOURCE_MISMATCH", "The current source does not match the edit.")
            _check_source_attestation(source)
            whole = item["selection_source"] == editdoc.WHOLE_SOURCE
            if whole != (version["kind"] == editdoc.WHOLE_KIND) or whole != (payload.get("kind") == editdoc.WHOLE_KIND):
                raise ReviewError("RENDER_MISMATCH", "The edit has an unexpected origin.")
            origin = {"method": "CLIP"}
            if whole:
                from factory.backend.services.whole_review import check_current

                receipt = check_current(conn, account, payload, source, run["id"])
                origin = {"method": payload["origin"]["method"]}
                if receipt is not None:
                    banner = receipt.get("partner_banner")
                    origin.update(entry_id=receipt["entry_id"], job_id=payload["origin"]["assembly_job_id"],
                                  packet_sha256=receipt["packet_sha256"], receipt_sha256=hash_payload(receipt),
                                  shots=len(receipt["frames"]), lines=len(receipt.get("lines", {})),
                                  narration=bool(receipt["narration"]),
                                  banner={k: banner[k] for k in ("sha256", "rights", "start_s", "end_s")}
                                  if banner else None)
            binding = {"account_id": account, "content_item_id": item_id, "item_version": item["version"],
                       "edit_version_id": edit_version_id, "edit_payload_sha256": digest, "artifact_id": artifact_id,
                       "sha256": subject["sha256"], "source_artifact_id": source["id"], "source_sha256": source["sha256"],
                       "rights_class": source["rights_class"], "rights_version": source["rights_version"],
                       "origin": origin}
            return subject, binding

    # As in publication readiness, hash outside the transaction and resolve current grants again afterwards.
    subject, binding = snapshot()
    if not _g2(paths, account, subject).intact:
        raise ReviewError("RENDER_UNAVAILABLE", "The selected master is missing or its bytes changed.")
    current, latest = snapshot()
    if latest != binding or any(subject[k] != current[k] for k in ("rel_path", "size_bytes")):
        raise ReviewError("READINESS_CHANGED", "The master or rights changed during the check.")
    return {"scope": "LOCAL_REVIEW", "checked_at": utcnow(), "binding": binding}


def _publication_inputs(conn: Connection, account: str, item_id: str, edit_version_id: str,
                        artifact_id: str, *, social_mock: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve the exact human decision and current source attestation in one database snapshot."""
    item = _item(conn, account, item_id)
    whole = item["selection_source"] == editdoc.WHOLE_SOURCE
    if whole and not social_mock:
        raise ReviewError("WHOLE_PUBLICATION_UNAVAILABLE", "Whole compositions currently support local Review.")
    if item["current_edit_version_id"] != edit_version_id:
        raise ReviewError("VERSION_SUPERSEDED", "The requested edit is not current.")
    decision = _decision(conn, item, item["current_review_decision_id"])
    if item["review_state"] != "APPROVED" or decision is None or decision["decision"] != "APPROVED":
        raise ReviewError("APPROVAL_REQUIRED", "The current edit needs approval.")
    if decision["edit_version_id"] != edit_version_id or decision["subject_artifact_id"] != artifact_id:
        raise ReviewError("APPROVAL_MISMATCH", "The approval does not cover this edit and master.")

    run = _require_reviewable(conn, account, item)
    version = _version(conn, item, edit_version_id)
    subject = _artifact(conn, account, artifact_id)
    if (subject is None or subject["artifact_class"] != master.ARTIFACT_CLASS or subject["state"] != "COMPLETE"
            or subject["content_item_id"] != item_id or subject["pipeline_run_id"] != run["id"]):
        raise ReviewError("RENDER_UNAVAILABLE", "The approved master is unavailable.")
    if (version is None or version["payload_sha256"] != decision["edit_payload_sha256"]
            or subject["sha256"] != decision["subject_artifact_sha256"]):
        raise ReviewError("APPROVAL_MISMATCH", "The edit or master no longer matches its approval.")
    try:
        payload_sha = editdoc.payload_sha256(version["payload"])
    except editdoc.EditInvalid as exc:
        raise ReviewError("RENDER_MISMATCH", "The approved edit is invalid.") from exc
    if payload_sha != version["payload_sha256"] or master.approval_mismatch(subject, version) is not None:
        raise ReviewError("RENDER_MISMATCH", "The master does not match this edit or its technical check.")
    if whole and (version["kind"] != editdoc.WHOLE_KIND or version["payload"]["kind"] != editdoc.WHOLE_KIND):
        raise ReviewError("RENDER_MISMATCH", "The master does not match a whole-composition edit.")

    source = _artifact(conn, account, run["source_artifact_id"])
    if (source is None or source["artifact_class"] != "SOURCE_LOCAL" or source["state"] != "COMPLETE"
            or version["source_artifact_id"] != source["id"]
            or version["payload"]["source"] != {"artifact_id": source["id"], "sha256": source["sha256"]}):
        raise ReviewError("SOURCE_MISMATCH", "The current source does not match the approved edit.")
    _check_source_attestation(source)
    if whole:
        _check_whole(conn, account, run, version["payload"])

    return subject, {"content_item_id": item_id, "edit_version_id": edit_version_id, "decision_id": decision["id"],
                     "artifact_id": artifact_id, "sha256": subject["sha256"], "source_artifact_id": source["id"],
                     "rights_class": source["rights_class"], "rights_version": source["rights_version"]}


@dataclass(frozen=True)
class CheckedPublicationMaster:
    binding: dict[str, Any]
    rel_path: str
    size_bytes: int


def check_publication_master(engine: Engine, paths: MediaPaths, account: str, item_id: str,
                             edit_version_id: str, artifact_id: str, *,
                             social_mock: bool = False) -> CheckedPublicationMaster:
    """Hash the approved file without holding a database transaction."""
    with engine.connect() as conn:
        subject, binding = _publication_inputs(conn, account, item_id, edit_version_id, artifact_id,
                                               social_mock=social_mock)
    if not _g2(paths, account, subject).intact:
        raise ReviewError("RENDER_UNAVAILABLE", "The approved master is missing or its bytes changed.")
    return CheckedPublicationMaster(binding, subject["rel_path"], subject["size_bytes"])


def confirm_publication_master(conn: Connection, account: str, checked: CheckedPublicationMaster, *,
                               social_mock: bool = False) -> dict[str, Any]:
    """Repeat the DB checks in the snapshot that consumes the proof."""
    binding = checked.binding
    current, latest = _publication_inputs(conn, account, binding["content_item_id"], binding["edit_version_id"],
                                          binding["artifact_id"], social_mock=social_mock)
    if latest != binding or (current["rel_path"], current["size_bytes"]) != (checked.rel_path, checked.size_bytes):
        raise ReviewError("READINESS_CHANGED", "The approval, master or source rights changed during the check.")
    return latest


def publication_readiness(engine: Engine, paths: MediaPaths, account: str, item_id: str, *,
                          edit_version_id: str, artifact_id: str) -> dict[str, Any]:
    """Point-in-time local check. No decision, publication, job or reusable grant is produced."""
    checked = check_publication_master(engine, paths, account, item_id, edit_version_id, artifact_id)
    with engine.connect() as conn:
        return {"ready": True, **confirm_publication_master(conn, account, checked)}


def _approve(engine: Engine, paths: MediaPaths, account: str, item_id: str, *, expected_item_version: int,
             edit_version_id: str | None, subject_artifact_id: str | None, reason_code: str | None, note: str | None,
             actor: str) -> dict[str, Any]:
    """APPROVED = the current version + its payload sha256 + the exact master + its sha256 (S2-EDITDOC-09)."""
    if edit_version_id is None:
        raise ReviewError("VERSION_REQUIRED", "An approval names the clip's current edit.", 422)
    if subject_artifact_id is None:
        raise ReviewError("SUBJECT_REQUIRED", "An approval names the master it approves.", 422)
    if reason_code is not None or note is not None:
        raise ReviewError("INVALID_REQUEST", "An approval takes no reason or note.", 422)
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        whole = item["selection_source"] == editdoc.WHOLE_SOURCE
        if not whole and _is_replay(conn, item, "APPROVED", edit_version_id, None, None, subject_artifact_id):
            return {"item": item_state(conn, item), "replayed": True}
        row = _artifact(conn, account, subject_artifact_id)
        version = _version(conn, item, edit_version_id)
        bound = None
        if version and version["payload"]["captions"]["enabled"]:
            bound = _inputs(conn, account, item, _run(conn, account, item["pipeline_run_id"]))
            if bound.refs() != (version["payload"]["source"], version["payload"]["transcript"]):
                raise ReviewError("TRANSCRIPT_CHANGED", "The caption transcript binding changed.")
    if row is None or row["artifact_class"] != master.ARTIFACT_CLASS or row["content_item_id"] != item["id"]:
        raise ReviewError("INVALID_SUBJECT", "The approved master is not this clip's master.", 422)
    if row["state"] != "COMPLETE":
        raise ReviewError("RENDER_UNAVAILABLE", "This master is no longer available; prepare it again.", 409)
    if bound is not None:
        _transcript_view(paths, account, bound.transcript)
    checked = _g2(paths, account, row)                     # immediately before the short transaction
    if not checked.intact:
        with write_transaction(engine) as conn:
            artifacts.demote_complete(conn, checked.artifact_id)   # exactly the master this G2 proved broken
        log.info("review.master_demoted", item=item_id, artifact=checked.artifact_id)
        raise ReviewError("RENDER_UNAVAILABLE", "The master of this clip is damaged or missing; prepare it again.", 409)
    with write_transaction(engine) as conn:
        item = _item(conn, account, item_id)
        replay = _is_replay(conn, item, "APPROVED", edit_version_id, None, None, subject_artifact_id)
        if replay and not whole:
            return {"item": item_state(conn, item), "replayed": True}
        if not replay and item["version"] != expected_item_version:
            raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
        if edit_version_id != item["current_edit_version_id"]:
            raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
        run = _require_reviewable(conn, account, item)
        version = _version(conn, item, edit_version_id)
        subject = _artifact(conn, account, checked.artifact_id)
        if version is None or subject is None or subject["state"] != "COMPLETE" \
                or subject["sha256"] != checked.sha256 or subject["content_item_id"] != item["id"]:
            raise ReviewError("RENDER_UNAVAILABLE", "This master changed while it was checked; prepare it again.", 409)
        if bound is not None:
            _inputs_unchanged(conn, account, bound)
        if whole:
            try:
                valid = version["kind"] == editdoc.WHOLE_KIND and (
                    editdoc.payload_sha256(version["payload"]) == version["payload_sha256"])
            except editdoc.EditInvalid:
                valid = False
            if not valid:
                raise ReviewError("RENDER_MISMATCH", "The whole composition's saved edit changed.")
            _check_whole(conn, account, run, version["payload"])
        mismatch = master.approval_mismatch(subject, version)
        if mismatch is not None:
            raise ReviewError("RENDER_MISMATCH", f"This master cannot be approved: {mismatch}.", 409)
        if replay:
            return {"item": item_state(conn, item), "replayed": True}
        decision = _insert_decision(conn, item, version, "APPROVED", None, None, subject, actor)
        _set_item(conn, item, review_state="APPROVED", current_review_decision_id=decision["id"])
        return {"item": item_state(conn, _item(conn, account, item_id)), "replayed": False}


# -- the approval master: request and status (S2.2-API, S2.2-FAMILY, S2.2-DEMOTION, S2.2-STATUS) ---------------------

def _identity(payload: Mapping[str, Any], payload_sha256: str, source: Mapping[str, Any] | None, item_id: str,
              rt: master.Runtime) -> tuple[dict[str, Any], str]:
    try:
        return master.identity(payload, payload_sha256, source["media_info"] if source else None, item_id, rt)
    except master.MasterFailed:
        raise ReviewError("RENDER_INPUT_INVALID", "The source of this clip has not been prepared for rendering.") from None


def _master_under(conn: Connection, account: str, item: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    """The item's COMPLETE master under ``key`` (one at most: the partial unique producer index)."""
    row = conn.execute(select(_art).where(
        _art.c.pipeline_run_id == item["pipeline_run_id"], _art.c.producer_key == key, _art.c.state == "COMPLETE",
        _art.c.account_id == account, _art.c.content_item_id == item["id"],
        _art.c.artifact_class == master.ARTIFACT_CLASS)).mappings().first()
    return dict(row) if row is not None else None


def _render_target(conn: Connection, paths: MediaPaths, account: str, item: Mapping[str, Any],
                   run: Mapping[str, Any], inputs: Inputs, edit_version_id: str | None) -> dict[str, Any]:
    """The payload to render: the named version, which must be current; or, for ``None``, the virtual seed (v1 if it
    exists, else the seed payload that the write transaction persists)."""
    current = _version(conn, item, item["current_edit_version_id"])
    if item["selection_source"] == editdoc.WHOLE_SOURCE and (
            current is None or current["kind"] != editdoc.WHOLE_KIND):
        raise ReviewError("RENDER_INPUT_INVALID", "The composition has no valid saved version.")
    if edit_version_id is not None:
        if current is None or edit_version_id != current["id"]:
            raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
        return current["payload"]
    if current is None:
        return seed_payload(conn, paths, account, item, run, inputs)
    if current["version_no"] != 1:
        raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
    return current["payload"]


def _prior_clip_key(item_id: str, source_sha: str, params: Mapping[str, Any]) -> str | None:
    if params.get("clip_clock_algo") != master.CLIP_CLOCK_ALGO:
        return None
    previous = {k: v for k, v in params.items() if k != "clip_clock_algo"}
    return master.master_key(source_sha, previous, item_id)


def _last_render_job(conn: Connection, account: str, item: Mapping[str, Any], version: Mapping[str, Any],
                     params: Mapping[str, Any], key: str, rt: master.Runtime) -> dict[str, Any] | None:
    """Observe a pre-upgrade cut until it settles. Only the current family can be enqueued or requeued."""
    rows = family.generations(conn, stage=master.STAGE, producer_key=key)
    current = rows[-1] if rows else None
    if current and current["state"] in family.LIVE:
        return current
    previous = _prior_clip_key(item["id"], version["payload"]["source"]["sha256"], params)
    if previous is None:
        return current
    older = family.generations(conn, stage=master.STAGE, producer_key=previous)
    if not older or (current and older[-1]["state"] not in family.LIVE):
        return current
    prior = older[-1]
    # Identical payloads may have several saved version IDs. Verify the pinned
    # version belongs to this item before displaying any earlier job state.
    pin = prior["payload"].get("edit_version_id")
    bound = _version(conn, item, pin) if isinstance(pin, str) else None
    if not bound or bound["account_id"] != account or bound["payload_sha256"] != version["payload_sha256"]:
        raise family.FamilyInvariant("pre-upgrade cut has an incompatible edit")
    expected = master.job_spec(
        prior["idempotency_key"], account_id=account, run_id=item["pipeline_run_id"], content_item_id=item["id"],
        edit_version_id=bound["id"], edit_payload_sha256=version["payload_sha256"], producer_key=previous, rt=rt)
    if (prior["account_id"] != account or prior["pipeline_id"] != item["pipeline_run_id"]
            or prior["payload"] != expected.payload):
        raise family.FamilyInvariant("pre-upgrade cut has incompatible job bindings")
    return prior


def _qualified_master(conn: Connection, account: str, item: Mapping[str, Any], source_sha: str,
                      params: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    winner = _master_under(conn, account, item, key)
    if winner is None and (previous := _prior_clip_key(item["id"], source_sha, params)) is not None:
        winner = _master_under(conn, account, item, previous)
    if winner is None and params["algo"] == master.WHOLE_CFR_ALGO:
        # An intact earlier master already passed the same 30 fps and audio checks.
        legacy = master.master_key(source_sha, {**params, "algo": master.RENDER_ALGO}, item["id"])
        winner = _master_under(conn, account, item, legacy)
    return winner


def request_render(engine: Engine, paths: MediaPaths, account: str, item_id: str, *, edit_version_id: str | None,
                   tools: ff.FFmpegTools | None, actor: str = "ui",
                   fence: Callable[[Connection], None] | None = None, seed_captions: bool = False) -> dict[str, Any]:
    """POST approval-render: READY with an intact master of the version, or the one job that renders it. Idempotent by
    producer identity; seeds v1 for the virtual seed in its transaction."""
    rt = master.runtime(tools)
    if rt is None:
        raise ReviewError("FFMPEG_MISSING", "FFmpeg is not available on this machine.", 503)
    checked: _Checked | None = None
    for _ in range(RENDER_ROUNDS):
        with engine.connect() as conn:
            item = _item(conn, account, item_id)
            run = _require_reviewable(conn, account, item)
            inputs = _inputs(conn, account, item, run)
            payload = _render_target(conn, paths, account, item, run, inputs, edit_version_id)
            if seed_captions:
                # The grant fence is rechecked in the same transaction that persists v1 and its job.
                if fence is None or item["current_edit_version_id"] is not None or edit_version_id is not None:
                    raise ReviewError("STALE_VERSION", "Captioned seeding requires an untouched suggestion.")
                payload = editdoc.validate_payload({**payload, "captions": _caption_preset(item, run)})
            if (payload["source"], payload.get("transcript")) != inputs.refs():
                raise ReviewError("TRANSCRIPT_CHANGED", "The transcript of this clip is no longer the one it was made "
                                  "from.")
            payload_sha = editdoc.payload_sha256(payload)
            params, key = _identity(payload, payload_sha, inputs.source, item["id"], rt)
            winner = _qualified_master(conn, account, item, payload["source"]["sha256"], params, key)
        if inputs.transcript is not None:
            _transcript_view(paths, account, inputs.transcript)   # full SHA for every CLIP_EDIT request round
        if winner is not None and (checked is None or checked.artifact_id != winner["id"]):
            checked = _g2(paths, account, winner)            # this exact master, before the transaction
        try:
            with write_transaction(engine) as conn:
                if fence is not None:
                    fence(conn)
                done = _request_in(conn, account, item_id, edit_version_id=edit_version_id, payload=payload,
                                   payload_sha=payload_sha, inputs=inputs, params=params, key=key, checked=checked, rt=rt, actor=actor)
        except family.FamilyInvariant as exc:                # S2.2-STATES: loud, never adopted as a live job
            log.error("review.render_family_invalid", item=item_id, error=str(exc))
            raise ReviewError("RENDER_JOB_INVALID", "The render job of this clip is in an unexpected state; see the "
                              "Control Center.", 500) from None
        if done is not None:
            return done
    raise ReviewError("RENDER_CHANGED", "The master of this clip changed while it was checked; try again.")


def _request_in(conn: Connection, account: str, item_id: str, *, edit_version_id: str | None, payload: dict[str, Any],
                payload_sha: str, inputs: Inputs, params: Mapping[str, Any], key: str, checked: _Checked | None, rt: master.Runtime,
                actor: str) -> dict[str, Any] | None:
    """The request's ONE transaction; None: validate the master it found outside the transaction, then again."""
    _inputs_unchanged(conn, account, inputs)
    item = _item(conn, account, item_id)
    run = _require_reviewable(conn, account, item)
    if item["selection_source"] == editdoc.WHOLE_SOURCE:
        _check_whole(conn, account, run, payload)
    version = _version(conn, item, item["current_edit_version_id"])
    if edit_version_id is not None:
        if version is None or edit_version_id != version["id"]:
            raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
    elif version is None:                                     # the lazy seed, in this transaction (S2-EDITDOC-04)
        _inputs_unchanged(conn, account, inputs)
        version = _insert_version(conn, item, payload, based_on=None, actor=actor)
        _set_item(conn, item, current_edit_version_id=version["id"])
        item = _item(conn, account, item_id)
    elif version["version_no"] != 1:
        raise ReviewError("VERSION_SUPERSEDED", "A newer edit of this clip exists; reload it.")
    if version["payload_sha256"] != payload_sha:
        raise ReviewError("STALE_VERSION", "This clip changed in another window; reload it.")
    winner = _qualified_master(conn, account, item, payload["source"]["sha256"], params, key)
    if winner is not None:
        if checked is None or checked.artifact_id != winner["id"]:
            return None                                       # a master this request has not validated: never demoted
        if checked.intact:
            return _requested(item, version, {"state": "READY", "artifact_id": winner["id"]})
        if not artifacts.demote_complete(conn, winner["id"]):  # exactly the master this request proved broken
            return None                                       # it changed under us: look again, never assume
    if params.get("clip_clock_algo") == master.CLIP_CLOCK_ALGO:
        # A previous worker may still commit. Do not fork another local render
        # or requeue an obsolete recipe. Keep the worker's own identity fence.
        active = _last_render_job(conn, account, item, version, params, key, rt)
        if active and active["state"] in family.LIVE:
            return _requested(item, version, _job_status(active))
    ensured = family.ensure(conn, stage=master.STAGE, producer_key=key, spec_for=lambda family_key: master.job_spec(
        family_key, account_id=account, run_id=item["pipeline_run_id"], content_item_id=item["id"],
        edit_version_id=version["id"], edit_payload_sha256=payload_sha, producer_key=key, rt=rt))
    job = conn.execute(select(_jobs).where(_jobs.c.id == ensured.job_id)).mappings().one()
    return _requested(item, version, _job_status(job))


def _requested(item: Mapping[str, Any], version: Mapping[str, Any], status: dict[str, Any]) -> dict[str, Any]:
    return {"approval_render": {**status, "edit_version_id": version["id"]}, "item_version": item["version"]}


def _failure(job: Mapping[str, Any]) -> dict[str, Any]:
    """The machine code of a failed job (S2.2-STATUS); a QA failure also names its reason codes. Never raw error text."""
    match = _FAILURE.match(job["last_error"] or "")
    if match is None:
        return {"code": "TRANSIENT" if job["error_class"] == "TRANSIENT" else "UNKNOWN"}
    code, detail = match.group(1), match.group(2) or ""
    failure: dict[str, Any] = {"code": code}
    if code == master.QA_FAILED:
        failure["reasons"] = sorted(r.strip() for r in detail.split(",") if r.strip() in QA_REASONS)
    return failure


def _job_status(job: Mapping[str, Any]) -> dict[str, Any]:
    status: dict[str, Any] = {"state": _JOB_STATUS[job["state"]]}
    if job["state"] in FAILURE_SHOWN:
        status["failure"] = _failure(job)
    return status


def _render_status(conn: Connection, account: str, item: Mapping[str, Any], run: Mapping[str, Any],
                   rt: master.Runtime | None) -> dict[str, Any]:
    """Read-only: READY with the master of the current version on this runtime, the family's last job, or
    NOT_STARTED. Never enqueues or requeues (S2.2-API)."""
    version = _version(conn, item, item["current_edit_version_id"])
    if version is None:
        return {"state": "NOT_STARTED", "edit_version_id": None}
    base = {"edit_version_id": version["id"]}
    if rt is None:
        return {**base, "state": "UNAVAILABLE", "failure": {"code": "FFMPEG_MISSING"}}
    source = _artifact(conn, account, run["source_artifact_id"])
    try:
        params, key = master.identity(version["payload"], version["payload_sha256"],
                                       source["media_info"] if source else None, item["id"], rt)
    except master.MasterFailed as exc:
        return {**base, "state": "UNAVAILABLE", "failure": {"code": exc.code}}
    winner = _qualified_master(conn, account, item, version["payload"]["source"]["sha256"], params, key)
    if winner is not None:
        return {**base, "state": "READY", "artifact_id": winner["id"]}
    try:
        job = _last_render_job(conn, account, item, version, params, key, rt)
    except family.FamilyInvariant:
        return {**base, "state": "FAILED", "failure": {"code": "RENDER_JOB_INVALID"}}
    return {**base, **(_job_status(job) if job else {"state": "NOT_STARTED"})}


def render_status(engine: Engine, account: str, item_id: str, *, tools: ff.FFmpegTools | None) -> dict[str, Any]:
    """GET approval-render: the current version's master status."""
    rt = master.runtime(tools, parallel=True)
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        run = _run(conn, account, item["pipeline_run_id"])
        return {"approval_render": _render_status(conn, account, item, run, rt), "item_version": item["version"]}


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
            "range": _range_dto(rng), "framing": row["payload"]["framing"]["policy"],
            "captions": row["payload"]["captions"], **_pause_dto(row["payload"]),
            **({"openedit": row["payload"]["openedit"]["options"]} if "openedit" in row["payload"] else {})}


def _pause_dto(payload: Mapping[str, Any]) -> dict[str, Any]:
    if "pause_cuts" not in payload:
        return {}
    source_duration = payload["range"]["end_us"] - payload["range"]["start_us"]
    timeline = editdoc.timeline(payload)
    return {"pause_cuts": {"count": len(timeline.cuts), "output_duration_us": timeline.relative_us(source_duration)}}


def _range_dto(rng: Mapping[str, Any]) -> dict[str, Any]:
    words = {key: rng[key] for key in ("first_word", "last_word") if key in rng}
    return {**words, "start_us": rng["start_us"],
            "end_us": rng["end_us"], "duration_us": rng["end_us"] - rng["start_us"],
            "time_derivation_algo": rng["time_derivation_algo"]}


def _current_decision(conn: Connection, item: Mapping[str, Any]) -> dict[str, Any] | None:
    row = _decision(conn, item, item["current_review_decision_id"])
    if (row is None or row["decision"] != item["review_state"]
            or row["edit_version_id"] != item["current_edit_version_id"]):
        return None
    result = {"decision": row["decision"], "reason_code": row["reason_code"], "note": row["note"],
              "edit_version_id": row["edit_version_id"], "decided_at": row["decided_at"].isoformat(),
              "subject_artifact_id": None}
    if row["subject_artifact_id"] is not None:
        classes = (master.ARTIFACT_CLASS,) if row["decision"] == "APPROVED" else SUBJECT_CLASSES
        # The viewed ID remains historical even after demotion. Never substitute today's READY winner,
        # even if it has identical bytes. A broken binding gives no subject, and hashes stay server-side.
        result["subject_artifact_id"] = conn.scalar(
            select(_art.c.id).join(_versions, _versions.c.content_item_id == _art.c.content_item_id).where(
                _versions.c.id == row["edit_version_id"], _versions.c.account_id == item["account_id"],
                _versions.c.payload_sha256 == row["edit_payload_sha256"],
                _art.c.id == row["subject_artifact_id"], _art.c.sha256 == row["subject_artifact_sha256"],
                _art.c.account_id == item["account_id"], _art.c.content_item_id == item["id"],
                _art.c.pipeline_run_id == item["pipeline_run_id"], _art.c.artifact_class.in_(classes)))
    return result


def item_state(conn: Connection, item: Mapping[str, Any]) -> dict[str, Any]:
    return {"id": item["id"], "item_version": item["version"], "review_state": item["review_state"],
            "current_edit_version_id": item["current_edit_version_id"], "decision": _current_decision(conn, item)}


def _card(conn: Connection, account: str, item: Mapping[str, Any], run: Mapping[str, Any],
          rt: master.Runtime | None) -> dict[str, Any]:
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
    whole = item["selection_source"] == editdoc.WHOLE_SOURCE
    status = _render_status(conn, account, item, run, rt)
    technical = [r for r in item["suggestion_qa_findings"] or [] if isinstance(r, dict) and r.get("layer") == "technical"]
    return {
        **item_state(conn, item),
        "run_id": item["pipeline_run_id"], "rank": item["rank"], "label": item["label"],
        "reviewable": reviewable(item, run),
        **({"kind": editdoc.WHOLE_KIND} if whole else {}),
        "technical_check": {"state": item["suggestion_qa_state"] if not whole else status["state"],
                            "reasons": list(technical[0].get("reasons", [])) if technical else []},
        "preview": {"available": preview is not None and preview["state"] == "COMPLETE"
                    and preview["artifact_class"] == "SUGGESTION_PREVIEW" and preview["content_item_id"] == item["id"],
                    "artifact_id": item["suggestion_preview_artifact_id"]},
        "rights": {"class": item["rights_class_snapshot"], "blocked": item["rights_class_snapshot"] == "UNKNOWN"},
        "why": why(item["reasons"] or []),
        "edit": edit,
        "approval_render": status,
    }


def _run_dto(conn: Connection, account: str, run: Mapping[str, Any], rt: master.Runtime | None) -> dict[str, Any]:
    items = [dict(r) for r in conn.execute(select(_items).where(
        _items.c.pipeline_run_id == run["id"], _items.c.account_id == account).order_by(_items.c.rank)).mappings()]
    cards = [_card(conn, account, i, run, rt) for i in items]
    states = [c["review_state"] for c in cards if c["reviewable"]]
    return {"id": run["id"], "title": run["title"], "state": run["state"],
            "finished_at": run["finished_at"].isoformat() if run["finished_at"] else None,
            "counts": {"items": len(cards), "reviewable": len(states), "new": states.count("NEW"),
                       "approved": states.count("APPROVED"), "rejected": states.count("REJECTED")},
            "items": cards}


def inbox(engine: Engine, account: str, *, tools: ff.FFmpegTools | None = None) -> dict[str, Any]:
    """COMPLETED runs of the account with their suggestions, newest first. Without ``tools`` a master status is
    UNAVAILABLE."""
    rt = master.runtime(tools, parallel=True)
    with engine.connect() as conn:
        runs = [dict(r) for r in conn.execute(select(_runs).where(
            _runs.c.account_id == account, _runs.c.state == REVIEWABLE_RUN_STATE)
            .order_by(_runs.c.finished_at.desc(), _runs.c.id.desc())).mappings()]
        return {"runs": [_run_dto(conn, account, r, rt) for r in runs]}


def run_review(engine: Engine, account: str, run_id: str, *, tools: ff.FFmpegTools | None = None) -> dict[str, Any]:
    rt = master.runtime(tools, parallel=True)
    with engine.connect() as conn:
        run = _run(conn, account, run_id)
        if run["state"] != REVIEWABLE_RUN_STATE:
            raise ReviewError("RUN_NOT_REVIEWABLE", "This project has not finished preparing its suggestions.")
        return _run_dto(conn, account, run, rt)


def edit_view(engine: Engine, paths: MediaPaths, account: str, item_id: str) -> dict[str, Any]:
    """The current version, or the virtual (non-persisted) seed, with the words around its range. Writes nothing."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        run = _require_reviewable(conn, account, item)
        inputs = _inputs(conn, account, item, run)
        current = _version(conn, item, item["current_edit_version_id"])
        payload = current["payload"] if current is not None else seed_payload(conn, paths, account, item, run, inputs)
    if current and current["kind"] == editdoc.WHOLE_KIND:
        return {"item_id": item["id"], "item_version": item["version"], "persisted": True,
                "source": {"id": inputs.source["id"], "name": inputs.source["original_name"]},
                "version": version_dto(current, current_id=current["id"]), "based_on_version_id": current["id"],
                "range": _range_dto(payload["range"]), "framing": payload["framing"]["policy"],
                "captions": payload["captions"], "words": [], "word_count": 0,
                **({"offline_test": True} if payload["origin"]["method"] in ("MUSE_MOCK", "SERVER_VIDEO_MOCK") else {}),
                "audio_intent": payload["audio_intent"], "media_duration_us": editdoc.WHOLE_DURATION_US}
    view = _transcript_view(paths, account, inputs.transcript)
    rng = payload["range"]
    low, high = max(0, rng["first_word"] - CONTEXT_WORDS), min(len(view.words), rng["last_word"] + 1 + CONTEXT_WORDS)
    timeline = editdoc.timeline(payload)
    words = []
    for i in range(low, high):
        word = view.words[i]
        display = {"index": i, "text": word.text, "start_us": word.start_us, "end_us": word.end_us}
        if timeline.cuts and rng["start_us"] <= word.start_us < rng["end_us"]:
            display["output_start_us"] = timeline.relative_us(word.start_us - rng["start_us"])
        words.append(display)
    return {"item_id": item["id"], "item_version": item["version"], "persisted": current is not None,
            "source": {"id": inputs.source["id"], "name": PureWindowsPath(inputs.source["original_name"] or "").name or None},
            "version": version_dto(current, current_id=current["id"]) if current is not None else None,
            "based_on_version_id": current["id"] if current is not None else None,
            "range": _range_dto(rng), "framing": payload["framing"]["policy"],
            "captions": payload["captions"], **_pause_dto(payload),
            "words": words,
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


def version_subtitles(engine: Engine, paths: MediaPaths, account: str, item_id: str,
                      version_id: str) -> str:
    """Export the frozen range and corrections of a particular version, including a historical one."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        version = _version(conn, item, version_id)
        if version is None:
            raise ReviewError("VERSION_NOT_FOUND", "Unknown edit version.", 404)
        run = _require_reviewable(conn, account, item)
        payload = version["payload"]
        try:
            digest = editdoc.payload_sha256(payload)
        except editdoc.EditInvalid:
            raise ReviewError("EDIT_INVALID", "The saved edit is invalid.") from None
        if digest != version["payload_sha256"]:
            raise ReviewError("EDIT_INVALID", "The saved edit no longer matches its recorded digest.")
        if not payload["captions"]["enabled"]:
            raise ReviewError("CAPTIONS_DISABLED", "Captions are off in this version.")
        inputs = _inputs(conn, account, item, run)
        if inputs.refs() != (payload["source"], payload["transcript"]):
            raise ReviewError("TRANSCRIPT_CHANGED", "The saved caption transcript binding changed.")
    view = _transcript_view(paths, account, inputs.transcript)
    try:
        timeline = editdoc.timeline(payload)
        if "openedit" in payload:
            return openedit.subrip(payload["captions"], view, payload["range"], timeline=timeline)
        return captions.subrip(payload["captions"], view, payload["range"], timeline=timeline)
    except ValueError:
        raise ReviewError("CAPTIONS_UNAVAILABLE", "This edit has no exportable timed captions.") from None


# -- the S1 preview and S2 master streams ------------------------------------------------------------------------------

_VERIFIED: dict[tuple[str, int, int], str] = {}
_VERIFIED_LOCK = threading.Lock()


def _streamable(paths: MediaPaths, account: str, row: Mapping[str, Any], unavailable: ReviewError,
                what: str) -> tuple[Path, str]:
    """The row's file, intact (G2). Its sha256 is verified once per file state (path, size, mtime) per process, not on
    every Range request. Returns (path, sha256)."""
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
        raise ReviewError("STORAGE_UNAVAILABLE", f"The {what} could not be read; try again.", 503) from None
    if known != row["sha256"]:
        raise unavailable
    return path, row["sha256"]


def preview_file(engine: Engine, paths: MediaPaths, account: str, item_id: str) -> tuple[Path, str]:
    """The item's own committed SUGGESTION_PREVIEW file, intact (G2). Returns (path, sha256)."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        row = _artifact(conn, account, item["suggestion_preview_artifact_id"])
    unavailable = ReviewError("PREVIEW_UNAVAILABLE", "The preview of this clip is not available.", 404)
    if (row is None or row["artifact_class"] != "SUGGESTION_PREVIEW" or row["state"] != "COMPLETE"
            or row["content_item_id"] != item["id"]):
        raise unavailable
    return _streamable(paths, account, row, unavailable, "preview")


def master_file(engine: Engine, paths: MediaPaths, account: str, item_id: str, artifact_id: str) -> tuple[Path, str]:
    """One of the item's own COMPLETE APPROVAL_RENDER masters (any version's: history), intact (G2). A stream never
    demotes (S2.2-DEMOTION is for G2 before an approval or a render request). Returns (path, sha256)."""
    with engine.connect() as conn:
        item = _item(conn, account, item_id)
        row = _artifact(conn, account, artifact_id)
    unavailable = ReviewError("RENDER_UNAVAILABLE", "This master is not available.", 404)
    if (row is None or row["artifact_class"] != master.ARTIFACT_CLASS or row["state"] != "COMPLETE"
            or row["content_item_id"] != item["id"]):
        raise unavailable
    if item["selection_source"] == editdoc.WHOLE_SOURCE:
        checked = _g2(paths, account, row)
        if not checked.intact:
            raise unavailable
        return paths.resolve_rel(account, row["rel_path"]), checked.sha256
    return _streamable(paths, account, row, unavailable, "master")


def _check_whole(conn, account, run, payload):
    from factory.backend.services.whole_review import check_current

    check_current(conn, account, payload, _artifact(conn, account, run["source_artifact_id"]), run["id"])
