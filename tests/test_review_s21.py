"""S2.1 Edit / Review foundation: the lazy seed, immutable versions, optimistic concurrency, idempotency, reject and undo,
the read models, the S1 preview stream and the API, on a real COMPLETED S1 run (DECISIONS S2-EDITDOC-*)."""

from __future__ import annotations

import hashlib
import json

import pytest
from tests.loopback_client import TestClient
from review_helpers import completed_run, other_account, run_snapshot, s1_fields
from sqlalchemy import func, select, update
from test_pipeline_prepare import env as _prepare_env
from test_pipeline_rank import items_of, the_pool

from factory.backend.api.app import create_app
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, PipelineRun, ReviewDecision
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc, reasons, service
from factory.backend.selection.config import canonical_json
from factory.backend.selection.features import REASON_CODES

prepare_env = _prepare_env
UI = {"X-Factory-Request": "1"}
KEY = "edit-key-0001"


@pytest.fixture
def s2(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, items = completed_run(prepare_env)
    return {"settings": settings, "engine": engine, "account": account_id, "run": run_id, "items": items,
            "paths": MediaPaths(settings.media_dir)}


def item(s2, n=0):
    return next(i for i in items_of(s2["engine"], s2["run"]) if i["id"] == s2["items"][n]["id"])


def versions_of(engine, item_id):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(select(EditDocumentVersion.__table__).where(
            EditDocumentVersion.content_item_id == item_id).order_by(EditDocumentVersion.version_no)).mappings()]


def decisions_of(engine, item_id):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(select(ReviewDecision.__table__).where(
            ReviewDecision.content_item_id == item_id).order_by(ReviewDecision.decided_at, ReviewDecision.id)).mappings()]


def counts(engine):
    with engine.connect() as c:
        return (c.execute(select(func.count()).select_from(EditDocumentVersion)).scalar(),
                c.execute(select(func.count()).select_from(ReviewDecision)).scalar())


def candidate(s2, row):
    _pool_row, pool = the_pool((s2["settings"], s2["engine"], s2["account"]), s2["run"])
    return next(c for c in pool["candidates"] if c["id"] == row["pool_candidate_id"])


def new_version(s2, row, *, key=KEY, first=None, last=None, framing="FIT_BLUR", based_on=None, expected=None):
    cand = candidate(s2, row)
    return service.create_version(
        s2["engine"], s2["paths"], s2["account"], row["id"], client_request_id=key,
        expected_item_version=row["version"] if expected is None else expected,
        based_on_version_id=based_on if based_on is not None else row["current_edit_version_id"],
        first_word=cand["first_word"] + 1 if first is None else first,
        last_word=cand["last_word"] if last is None else last, framing_policy=framing)


def reject(s2, row, *, reason="WEAK_HOOK", note=None, subject=None, expected=None, version="current"):
    return service.review(s2["engine"], s2["paths"], s2["account"], row["id"], decision="REJECTED",
                          expected_item_version=row["version"] if expected is None else expected,
                          edit_version_id=row["current_edit_version_id"] if version == "current" else version,
                          reason_code=reason, note=note, subject_artifact_id=subject)


def clear(s2, row, *, expected=None):
    return service.review(s2["engine"], s2["paths"], s2["account"], row["id"], decision="CLEARED",
                          expected_item_version=row["version"] if expected is None else expected,
                          edit_version_id=row["current_edit_version_id"])


def refused(code, fn, *args, **kwargs):
    with pytest.raises(service.ReviewError) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value.message
    return info.value


# -- canonical payload and hashing (S2-EDITDOC-02, 03) ----------------------------------------------------------------

REF = {"artifact_id": "A" * 26, "sha256": "a" * 64}


def sample(**range_over):
    return editdoc.build(source=REF, transcript={**REF, "artifact_id": "B" * 26}, first_word=3, last_word=40,
                         start_us=range_over.get("start_us", 1_000_000), end_us=range_over.get("end_us", 30_000_000),
                         algo=editdoc.EDIT_ALGO, framing_policy="FIT_BLUR")


def test_the_payload_hash_is_the_canonical_json_sha256_and_ignores_key_order():
    payload = sample()
    shuffled = json.loads(json.dumps({k: payload[k] for k in reversed(list(payload))}))
    assert editdoc.payload_sha256(payload) == editdoc.payload_sha256(shuffled)
    assert editdoc.payload_sha256(payload) == hashlib.sha256(canonical_json(payload)).hexdigest()
    assert editdoc.payload_sha256(payload) != editdoc.payload_sha256(sample(end_us=30_000_001))
    assert payload["captions"] == {"enabled": False} and set(payload["transcript"]) == {"artifact_id", "sha256"}


@pytest.mark.parametrize("change", [
    lambda p: p["range"].update(start_us=1.5), lambda p: p["range"].update(first_word=True),
    lambda p: p["range"].update(time_derivation_algo="s9/1"), lambda p: p["framing"].update(policy="SMART"),
    lambda p: p.update(captions={"enabled": True}), lambda p: p.update(extra=1), lambda p: p["range"].update(x=1),
    lambda p: p["transcript"].update(producer_key="k"), lambda p: p.update(schema=2),
    lambda p: p["range"].update(start_us=40_000_000)])
def test_only_the_exact_schema_1_payload_is_accepted(change):
    payload = json.loads(json.dumps(sample()))
    change(payload)
    with pytest.raises(editdoc.EditInvalid):
        editdoc.payload_sha256(payload)


@pytest.mark.parametrize("change", [
    pytest.param(lambda p: p.update(schema=True), id="boolean-schema"),
    pytest.param(lambda p: p["captions"].update(enabled=0), id="integer-captions"),
    pytest.param(lambda p: p["captions"].update(enabled=0.0), id="float-captions"),
    pytest.param(lambda p: p["source"].update(sha256="z" * 64), id="nonhex-source-sha"),
    pytest.param(lambda p: p["transcript"].update(sha256="z" * 64), id="nonhex-transcript-sha"),
])
def test_payload_rejects_lookalike_json_types_and_nonhex_bound_hashes(change):
    payload = json.loads(json.dumps(sample()))
    change(payload)
    with pytest.raises(editdoc.EditInvalid):
        editdoc.validate_payload(payload)
    with pytest.raises(editdoc.EditInvalid):
        editdoc.payload_sha256(payload)


def test_integral_json_schema_number_keeps_the_existing_canonical_identity():
    payload = sample()
    original_hash = editdoc.payload_sha256(payload)
    payload["schema"] = 1.0
    assert editdoc.validate_payload(payload) == sample()
    assert editdoc.payload_sha256(payload) == original_hash


def test_the_time_derivation_identity_pins_its_semantics():
    """``s2.editdoc/1`` names exactly this boundary rule: changing the formula, a pad cap or the band is s2.editdoc/2."""
    assert (editdoc.EDIT_ALGO, editdoc.LEAD_US, editdoc.TAIL_US, editdoc.MIN_US, editdoc.MAX_US) == (
        "s2.editdoc/1", 350_000, 450_000, 1_000_000, 180_000_000)
    assert editdoc.SEED_ALGO == "s1.seed/1" and editdoc.TIME_ALGOS == ("s1.seed/1", "s2.editdoc/1")


def test_s2_editdoc_1_pads_by_half_the_silence_capped_at_350_and_450_ms():
    from types import SimpleNamespace
    words = [SimpleNamespace(start_us=s, end_us=e) for s, e in ((2_000_000, 2_500_000), (2_700_000, 5_000_000),
                                                                (7_000_000, 8_000_000))]
    # gaps[g]: the silence at word boundary g (0 = media start, n = media end), as TranscriptView computes it.
    view = SimpleNamespace(words=words, gaps=(2_000_000, 200_000, 2_000_000, 1_000_000), duration_us=9_000_000)
    assert editdoc.derive_range(view, 0, 1) == (2_000_000 - 350_000, 5_000_000 + 450_000)     # both caps hit
    assert editdoc.derive_range(view, 1, 2) == (2_700_000 - 100_000, 8_000_000 + 450_000)     # half of 200 ms


def test_every_s1_reason_code_has_a_user_phrase_and_points_never_leave():
    assert set(reasons.PHRASES) == set(REASON_CODES.values())
    out = reasons.why([{"code": "HOOK_QUESTION", "points": 40}, {"code": "DANGLING_START", "points": -25},
                       {"code": "NOT_A_CODE", "points": 5}, {"code": "COHESIVE", "points": 0}])
    assert out == [{"code": "HOOK_QUESTION", "kind": "STRENGTH", "text": "Opens with a question"},
                   {"code": "DANGLING_START", "kind": "CAUTION", "text": "May begin mid-thought"}]


# -- reads have no side effect; the virtual seed (S2-EDITDOC-04) -------------------------------------------------------

def test_reads_write_nothing_and_show_a_virtual_seed(s2):
    engine, row = s2["engine"], item(s2)
    before = (counts(engine), [dict(i) for i in items_of(engine, s2["run"])], run_snapshot(engine, s2["run"]))
    box = service.inbox(engine, s2["account"])
    review = service.run_review(engine, s2["account"], s2["run"])
    view = service.edit_view(engine, s2["paths"], s2["account"], row["id"])
    history = service.versions(engine, s2["account"], row["id"])
    assert (counts(engine), [dict(i) for i in items_of(engine, s2["run"])], run_snapshot(engine, s2["run"])) == before
    assert [r["id"] for r in box["runs"]] == [s2["run"]] and review["counts"]["new"] == len(s2["items"])
    cand = candidate(s2, row)
    assert view["persisted"] is False and view["version"] is None and view["based_on_version_id"] is None
    assert view["range"] == {"first_word": cand["first_word"], "last_word": cand["last_word"],
                             "start_us": row["source_start_us"], "end_us": row["source_end_us"],
                             "duration_us": row["source_end_us"] - row["source_start_us"],
                             "time_derivation_algo": "s1.seed/1"}
    assert view["captions"] == {"enabled": False} and view["framing"] == row["framing_policy"]
    indexes = [w["index"] for w in view["words"]]
    assert indexes[0] <= cand["first_word"] and indexes[-1] >= cand["last_word"] and indexes == sorted(indexes)
    assert history["versions"] == []


def test_the_card_never_exposes_scoring_internals(s2):
    review = service.run_review(s2["engine"], s2["account"], s2["run"])
    text = json.dumps(review)
    for internal in ("order_value", "points", "score", "producer_key", "fingerprint", "sha256", "job"):
        assert internal not in text, internal
    card = review["items"][0]
    assert card["why"] == reasons.why(s2["items"][0]["reasons"]) and card["why"]
    assert card["technical_check"] == {"state": "PASS", "reasons": []} and card["preview"]["available"] is True
    assert card["rights"] == {"class": "OWN", "blocked": False} and card["edit"]["persisted"] is False
    assert card["reviewable"] is True and card["review_state"] == "NEW" and card["decision"] is None


# -- version creation, the seed and immutability (S2-EDITDOC-02, 04) --------------------------------------------------

def test_the_first_edit_materializes_the_exact_seed_then_the_edit(s2):
    engine, row = s2["engine"], item(s2)
    row_before = s1_fields(row)
    cand = candidate(s2, row)
    out = new_version(s2, row, first=cand["first_word"] + 2, last=cand["last_word"] - 1, framing="CENTER")
    seed, edit = versions_of(engine, row["id"])
    assert (seed["version_no"], seed["based_on_version_id"], seed["client_request_id"]) == (1, None, None)
    assert seed["payload"]["range"] == {"first_word": cand["first_word"], "last_word": cand["last_word"],
                                        "start_us": row["source_start_us"], "end_us": row["source_end_us"],
                                        "time_derivation_algo": "s1.seed/1"}
    assert seed["payload"]["framing"] == {"policy": row["framing_policy"]} and seed["payload"]["captions"] == {
        "enabled": False}
    with engine.connect() as c:
        tr_row = c.execute(select(Artifact.__table__).where(Artifact.id == row["transcript_artifact_id"])).mappings().one()
    assert seed["payload"]["transcript"] == {"artifact_id": tr_row["id"], "sha256": tr_row["sha256"]}
    assert seed["payload_sha256"] == editdoc.payload_sha256(seed["payload"])
    assert (edit["version_no"], edit["based_on_version_id"], edit["client_request_id"]) == (2, seed["id"], KEY)
    view = service._transcript_view(s2["paths"], s2["account"], dict(tr_row))
    start, end = editdoc.derive_range(view, cand["first_word"] + 2, cand["last_word"] - 1)
    assert edit["payload"]["range"] == {"first_word": cand["first_word"] + 2, "last_word": cand["last_word"] - 1,
                                        "start_us": start, "end_us": end, "time_derivation_algo": "s2.editdoc/1"}
    assert edit["payload"]["framing"] == {"policy": "CENTER"}
    now = item(s2)
    assert (now["current_edit_version_id"], now["review_state"], now["current_review_decision_id"],
            now["version"]) == (edit["id"], "NEW", None, row["version"] + 1)               # version + 1 exactly once
    assert out["version"]["id"] == edit["id"] and out["replayed"] is False and out["item_version"] == now["version"]
    assert s1_fields(now) == row_before                                                     # the S1 range never moves


def test_an_unknown_caption_preset_never_blocks_the_seed_or_an_edit(s2):
    engine, row = s2["engine"], item(s2)
    with write_transaction(engine) as conn:
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == row["id"]).values(
            caption_preset_ref="nowhere/unknown@9"))
    row = item(s2)
    assert service.edit_view(engine, s2["paths"], s2["account"], row["id"])["captions"] == {"enabled": False}
    new_version(s2, row)
    assert all(v["payload"]["captions"] == {"enabled": False} for v in versions_of(engine, row["id"]))


def test_versions_are_immutable_monotonic_and_a_rollback_has_the_same_hash(s2):
    engine, row = s2["engine"], item(s2)
    cand = candidate(s2, row)
    new_version(s2, row, key="k-first-0001", first=cand["first_word"] + 1)
    first = versions_of(engine, row["id"])
    row = item(s2)
    new_version(s2, row, key="k-second-001", first=cand["first_word"] + 3)
    row = item(s2)
    new_version(s2, row, key="k-rollback-1", first=cand["first_word"] + 1)                 # back to the v2 words
    all_versions = versions_of(engine, row["id"])
    assert [v["version_no"] for v in all_versions] == [1, 2, 3, 4]
    assert all_versions[:2] == first                                                        # earlier rows untouched
    assert all_versions[3]["payload_sha256"] == all_versions[1]["payload_sha256"]           # identical payload
    assert all_versions[3]["id"] != all_versions[1]["id"] and all_versions[3]["based_on_version_id"] == all_versions[2]["id"]
    assert not hasattr(service, "update_version") and "update(_versions" not in open(service.__file__).read()


@pytest.mark.parametrize("first,last,code", [(5, 2, "INVALID_EDIT_RANGE"), (0, 10_000_000, "INVALID_EDIT_RANGE"),
                                             (0, 0, "INVALID_EDIT_RANGE")])
def test_an_invalid_range_writes_nothing(s2, first, last, code):
    row = item(s2)
    before = counts(s2["engine"])
    refused(code, new_version, s2, row, first=first, last=last)
    assert counts(s2["engine"]) == before and item(s2)["version"] == row["version"]


def test_a_too_long_clip_is_refused(s2):
    row = item(s2)
    with s2["engine"].connect() as conn:
        transcript = service._artifact(conn, s2["account"], row["transcript_artifact_id"])
    view = service._transcript_view(s2["paths"], s2["account"], transcript)
    last = next((i for i, w in enumerate(view.words) if w.end_us - view.words[0].start_us > editdoc.MAX_US), None)
    if last is None:
        pytest.skip("the harness transcript is shorter than the maximum clip length")
    refused("INVALID_EDIT_RANGE", new_version, s2, row, first=0, last=last)


# -- optimistic concurrency (S2-EDITDOC-02, 17) -----------------------------------------------------------------------

def test_a_stale_expected_version_and_a_superseded_base_are_refused_without_rebase(s2):
    engine, row = s2["engine"], item(s2)
    new_version(s2, row, key="tab-b-00001")                                                 # tab B edits first
    tab_a = row                                                                              # tab A still sees v0
    refused("STALE_VERSION", new_version, s2, tab_a, key="tab-a-00001")
    row = item(s2)
    refused("VERSION_SUPERSEDED", new_version, s2, row, key="tab-a-00002",
            based_on=versions_of(engine, row["id"])[0]["id"])                               # based on the seed, not v2
    assert [v["version_no"] for v in versions_of(engine, row["id"])] == [1, 2] and item(s2)["version"] == row["version"]


def test_a_reject_on_a_stale_tab_is_refused(s2):
    row = item(s2)
    new_version(s2, row)
    refused("STALE_VERSION", reject, s2, row, version=None)
    now = item(s2)
    refused("VERSION_SUPERSEDED", reject, s2, now, version=versions_of(s2["engine"], now["id"])[0]["id"])
    assert decisions_of(s2["engine"], now["id"]) == []


# -- idempotency (S2-EDITDOC-08) ----------------------------------------------------------------------------------------

def test_a_repeated_request_is_replayed_before_the_stale_check(s2):
    engine, row = s2["engine"], item(s2)
    first = new_version(s2, row)
    after = item(s2)
    again = new_version(s2, row)                                                            # same key and body, stale v
    assert again["replayed"] is True and again["version"]["id"] == first["version"]["id"]
    assert len(versions_of(engine, row["id"])) == 2 and item(s2)["version"] == after["version"]
    refused("IDEMPOTENCY_KEY_REUSED", new_version, s2, row, framing="CENTER")               # same key, other body
    assert len(versions_of(engine, row["id"])) == 2


# -- reject / undo (S2-EDITDOC-06, 07, 19) ----------------------------------------------------------------------------

def test_the_first_reject_rejects_the_exact_seed(s2):
    engine, row = s2["engine"], item(s2)
    out = reject(s2, row, version=None, subject=row["suggestion_preview_artifact_id"], note="  too slow  ")
    (seed,) = versions_of(engine, row["id"])
    (decision,) = decisions_of(engine, row["id"])
    assert seed["payload"]["range"]["time_derivation_algo"] == "s1.seed/1"
    with engine.connect() as c:
        preview_sha = c.execute(select(Artifact.sha256).where(Artifact.id == row["suggestion_preview_artifact_id"])).scalar()
    assert (decision["decision"], decision["reason_code"], decision["note"], decision["edit_version_id"],
            decision["edit_payload_sha256"], decision["subject_artifact_id"], decision["subject_artifact_sha256"],
            decision["decided_by"]) == ("REJECTED", "WEAK_HOOK", "too slow", seed["id"], seed["payload_sha256"],
                                        row["suggestion_preview_artifact_id"], preview_sha, "ui")
    now = item(s2)
    assert (now["review_state"], now["current_review_decision_id"], now["current_edit_version_id"],
            now["version"]) == ("REJECTED", decision["id"], seed["id"], row["version"] + 1)
    assert out["replayed"] is False and out["item"]["review_state"] == "REJECTED"


def test_a_retried_first_reject_of_the_virtual_seed_is_a_replay(s2):
    """Astra review (S2.1): the first reject names the virtual seed (no version id) and seeds v1; the same request
    retried (the original expected version) is a replay, not STALE_VERSION, and writes nothing."""
    engine, row = s2["engine"], item(s2)
    reject(s2, row, version=None, note="slow start")
    after = item(s2)
    again = reject(s2, row, version=None, note="slow start")                                # unchanged request
    assert again["replayed"] is True and len(decisions_of(engine, row["id"])) == 1
    assert len(versions_of(engine, row["id"])) == 1 and item(s2)["version"] == after["version"]
    refused("STALE_VERSION", reject, s2, row, version=None, note="another note")            # not the same request
    new_version(s2, after)                                                                  # the seed is no longer current
    refused("STALE_VERSION", reject, s2, row, version=None, note="slow start")


def test_reject_reasons_are_validated_before_anything_is_written(s2):
    row = item(s2)
    refused("REASON_REQUIRED", reject, s2, row, reason=None, version=None)
    refused("REASON_REQUIRED", reject, s2, row, reason="OTHER", note="   ", version=None)
    refused("REASON_UNKNOWN", reject, s2, row, reason="BORING", version=None)
    refused("NOTE_TOO_LONG", reject, s2, row, note="x" * 501, version=None)
    assert counts(s2["engine"]) == (0, 0) and item(s2)["version"] == row["version"]
    reject(s2, row, reason="OTHER", note="the speaker coughs", version=None)
    assert decisions_of(s2["engine"], row["id"])[0]["note"] == "the speaker coughs"


def test_a_repeated_reject_is_a_replay_and_a_different_one_is_a_new_decision(s2):
    engine, row = s2["engine"], item(s2)
    reject(s2, row, version=None)
    now = item(s2)
    again = reject(s2, row, version=now["current_edit_version_id"])                         # stale expected version
    assert again["replayed"] is True and len(decisions_of(engine, row["id"])) == 1 and item(s2)["version"] == now["version"]
    refused("STALE_VERSION", reject, s2, row, reason="BAD_END", version=now["current_edit_version_id"])
    reject(s2, now, reason="BAD_END")
    assert [d["reason_code"] for d in decisions_of(engine, row["id"])] == ["WEAK_HOOK", "BAD_END"]
    assert item(s2)["current_review_decision_id"] == decisions_of(engine, row["id"])[1]["id"]


def test_undo_appends_cleared_history_and_never_points_at_it(s2):
    engine, row = s2["engine"], item(s2)
    reject(s2, row, version=None)
    rejected = item(s2)
    out = clear(s2, rejected)
    decided, cleared = decisions_of(engine, row["id"])
    now = item(s2)
    assert (cleared["decision"], cleared["edit_version_id"], cleared["reason_code"], cleared["subject_artifact_id"]) == (
        "CLEARED", decided["edit_version_id"], None, None)
    assert (now["review_state"], now["current_review_decision_id"], now["version"]) == ("NEW", None,
                                                                                      rejected["version"] + 1)
    assert out["replayed"] is False and out["item"]["decision"] is None
    again = clear(s2, rejected)                                                              # already NEW: a no-op
    assert again["replayed"] is True and len(decisions_of(engine, row["id"])) == 2 and item(s2)["version"] == now["version"]


def test_undo_on_a_fresh_item_creates_no_version_and_no_row(s2):
    row = item(s2)
    out = clear(s2, row)
    assert out["replayed"] is True and counts(s2["engine"]) == (0, 0) and item(s2)["version"] == row["version"]


def test_a_new_version_resets_the_projection_and_keeps_the_history(s2):
    engine, row = s2["engine"], item(s2)
    reject(s2, row, version=None)
    rejected = item(s2)
    new_version(s2, rejected)
    now = item(s2)
    assert (now["review_state"], now["current_review_decision_id"]) == ("NEW", None)
    assert [d["decision"] for d in decisions_of(engine, row["id"])] == ["REJECTED"]           # no CLEARED written
    history = service.versions(engine, s2["account"], row["id"])["versions"]
    assert [v["reviews"] for v in history] == [[{"decision": "REJECTED", "reason_code": "WEAK_HOOK",
                                                 "decided_at": decisions_of(engine, row["id"])[0]["decided_at"].isoformat()}],
                                               []]
    assert [v["is_current"] for v in history] == [False, True]


def test_a_reject_subject_must_be_this_items_own_preview(s2):
    row, other = item(s2, 0), item(s2, 1)
    refused("INVALID_SUBJECT", reject, s2, row, version=None, subject=other["suggestion_preview_artifact_id"])
    refused("INVALID_SUBJECT", reject, s2, row, version=None, subject=row["transcript_artifact_id"])
    assert counts(s2["engine"]) == (0, 0)


def test_an_approval_needs_a_persisted_version_and_its_master(s2):
    """The S2.2 boundary (S2.2-APPROVE): APPROVED exists, never for the virtual seed and never without the master it
    approves; any other decision is still unsupported. Approval is a review decision, not a separate command."""
    row = item(s2)
    refused("VERSION_REQUIRED", service.review, s2["engine"], s2["paths"], s2["account"], row["id"],
            decision="APPROVED", expected_item_version=row["version"], edit_version_id=None)
    refused("SUBJECT_REQUIRED", service.review, s2["engine"], s2["paths"], s2["account"], row["id"],
            decision="APPROVED", expected_item_version=row["version"], edit_version_id="A" * 26)
    refused("DECISION_UNSUPPORTED", service.review, s2["engine"], s2["paths"], s2["account"], row["id"],
            decision="MAYBE", expected_item_version=row["version"], edit_version_id=None)
    assert not hasattr(service, "approve") and counts(s2["engine"]) == (0, 0)


# -- inputs and reviewability -------------------------------------------------------------------------------------------

def test_a_changed_transcript_or_a_missing_pool_refuses_the_seed(s2):
    engine, row = s2["engine"], item(s2)
    pool_row, _pool = the_pool((s2["settings"], engine, s2["account"]), s2["run"])
    path = s2["paths"].resolve_rel(s2["account"], pool_row["rel_path"])
    data = path.read_bytes()
    path.write_bytes(data[:-1])
    refused("SEED_UNAVAILABLE", reject, s2, row, version=None)
    refused("SEED_UNAVAILABLE", service.edit_view, engine, s2["paths"], s2["account"], row["id"])
    path.write_bytes(data)
    with write_transaction(engine) as conn:
        conn.execute(update(Artifact.__table__).where(Artifact.id == row["transcript_artifact_id"]).values(state="FAILED"))
    refused("TRANSCRIPT_CHANGED", reject, s2, row, version=None)
    refused("TRANSCRIPT_CHANGED", new_version, s2, row)
    assert counts(engine) == (0, 0)


def test_damaged_transcript_bytes_refuse_an_edit(s2):
    engine, row = s2["engine"], item(s2)
    with engine.connect() as c:
        rel = c.execute(select(Artifact.rel_path).where(Artifact.id == row["transcript_artifact_id"])).scalar()
    path = s2["paths"].resolve_rel(s2["account"], rel)
    data = bytearray(path.read_bytes())
    data[10] ^= 0x20
    path.write_bytes(bytes(data))
    refused("TRANSCRIPT_CHANGED", new_version, s2, row)
    assert counts(engine) == (0, 0)


def test_unfinished_runs_and_failed_suggestions_are_not_reviewable(s2):
    engine, row = s2["engine"], item(s2)
    with write_transaction(engine) as conn:
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == row["id"]).values(suggestion_qa_state="FAIL"))
    refused("ITEM_NOT_REVIEWABLE", reject, s2, item(s2), version=None)
    assert service.run_review(engine, s2["account"], s2["run"])["items"][0]["reviewable"] is False
    with write_transaction(engine) as conn:
        conn.execute(update(PipelineRun.__table__).where(PipelineRun.id == s2["run"]).values(state="FAILED"))
    refused("RUN_NOT_REVIEWABLE", new_version, s2, item(s2, 1))
    refused("RUN_NOT_REVIEWABLE", service.run_review, engine, s2["account"], s2["run"])
    assert service.inbox(engine, s2["account"])["runs"] == []


def test_unknown_rights_may_be_edited_and_rejected_and_stay_blocked(s2):
    engine, row = s2["engine"], item(s2)
    with write_transaction(engine) as conn:
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == row["id"]).values(
            rights_class_snapshot="UNKNOWN"))
    card = service.run_review(engine, s2["account"], s2["run"])["items"][0]
    assert card["rights"] == {"class": "UNKNOWN", "blocked": True}
    new_version(s2, item(s2))
    reject(s2, item(s2), reason="RIGHTS_CONCERN")
    assert item(s2)["rights_class_snapshot"] == "UNKNOWN"                                    # never changed by review


# -- account isolation (S2-EDITDOC-05) ----------------------------------------------------------------------------------

def test_another_accounts_objects_are_not_found_everywhere(s2):
    engine, row = s2["engine"], item(s2)
    stranger = other_account(engine, s2["account"])
    refused("ITEM_NOT_FOUND", service.edit_view, engine, s2["paths"], stranger, row["id"])
    refused("ITEM_NOT_FOUND", service.versions, engine, stranger, row["id"])
    refused("ITEM_NOT_FOUND", service.preview_file, engine, s2["paths"], stranger, row["id"])
    refused("ITEM_NOT_FOUND", service.create_version, engine, s2["paths"], stranger, row["id"], client_request_id=KEY,
            expected_item_version=row["version"], based_on_version_id=None, first_word=0, last_word=5,
            framing_policy="FIT_BLUR")
    refused("ITEM_NOT_FOUND", service.review, engine, s2["paths"], stranger, row["id"], decision="CLEARED",
            expected_item_version=row["version"], edit_version_id=None)
    refused("RUN_NOT_FOUND", service.run_review, engine, stranger, s2["run"])
    assert service.inbox(engine, stranger)["runs"] == [] and counts(engine) == (0, 0)


# -- the S1 boundary (S2-EDITDOC-13 hard invariant for S2.1) --------------------------------------------------------------

def test_s2_never_changes_the_s1_run_its_artifacts_or_its_items_s1_fields(s2):
    engine = s2["engine"]
    run_before = run_snapshot(engine, s2["run"])
    with engine.connect() as c:
        artifacts_before = [dict(r) for r in c.execute(select(Artifact.__table__).where(
            Artifact.pipeline_run_id == s2["run"]).order_by(Artifact.id)).mappings()]
    s1_before = [s1_fields(i) for i in items_of(engine, s2["run"])]
    first, second = item(s2, 0), item(s2, 1)
    new_version(s2, first)
    reject(s2, item(s2, 0), reason="BAD_START")
    clear(s2, item(s2, 0))
    reject(s2, second, version=None, reason="DUPLICATE")
    assert run_snapshot(engine, s2["run"]) == run_before
    with engine.connect() as c:
        assert [dict(r) for r in c.execute(select(Artifact.__table__).where(
            Artifact.pipeline_run_id == s2["run"]).order_by(Artifact.id)).mappings()] == artifacts_before
    assert [s1_fields(i) for i in items_of(engine, s2["run"])] == s1_before


# -- the S1 preview stream ---------------------------------------------------------------------------------------------

def test_the_preview_is_the_items_own_intact_file(s2):
    engine, row = s2["engine"], item(s2)
    path, sha = service.preview_file(engine, s2["paths"], s2["account"], row["id"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    path.write_bytes(path.read_bytes()[:-1])
    refused("PREVIEW_UNAVAILABLE", service.preview_file, engine, s2["paths"], s2["account"], row["id"])
    data = bytearray(path.read_bytes() + b"x")
    data[0] ^= 0x01
    path.write_bytes(bytes(data))                                                            # same size, other bytes
    refused("PREVIEW_UNAVAILABLE", service.preview_file, engine, s2["paths"], s2["account"], row["id"])
    path.unlink()
    refused("PREVIEW_UNAVAILABLE", service.preview_file, engine, s2["paths"], s2["account"], row["id"])


# -- the API -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(s2, tmp_path):
    with TestClient(create_app(s2["settings"], ui_dir=tmp_path / "no-ui")) as client:
        yield client


def test_the_read_api(api, s2):
    row = item(s2)
    box = api.get("/api/accounts/gaming/review/inbox")
    assert box.status_code == 200 and box.json()["runs"][0]["id"] == s2["run"] and "order_value" not in box.text
    assert api.get(f"/api/accounts/gaming/pipeline-runs/{s2['run']}/review").json()["counts"]["items"] == len(s2["items"])
    edit = api.get(f"/api/accounts/gaming/content-items/{row['id']}/edit").json()
    assert edit["persisted"] is False and edit["range"]["time_derivation_algo"] == "s1.seed/1"
    assert api.get(f"/api/accounts/gaming/content-items/{row['id']}/edit/versions").json()["versions"] == []
    assert api.get("/api/accounts/nobody/review/inbox").json()["detail"]["code"] == "ACCOUNT_NOT_FOUND"


def test_the_preview_stream_supports_ranges(api, s2):
    row = item(s2)
    url = f"/api/accounts/gaming/content-items/{row['id']}/preview"
    whole = api.get(url)
    with s2["engine"].connect() as conn:
        rel = service._artifact(conn, s2["account"], row["suggestion_preview_artifact_id"])["rel_path"]
    data = s2["paths"].resolve_rel(s2["account"], rel)
    assert whole.status_code == 200 and whole.content == data.read_bytes() and whole.headers["content-type"] == "video/mp4"
    part = api.get(url, headers={"Range": "bytes=2-5"})
    assert part.status_code == 206 and part.content == data.read_bytes()[2:6]
    data.unlink()
    gone = api.get(url)
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "PREVIEW_UNAVAILABLE"


def test_the_mutation_api(api, s2):
    row = item(s2)
    cand = candidate(s2, row)
    url = f"/api/accounts/gaming/content-items/{row['id']}"
    body = {"expected_item_version": row["version"], "based_on_version_id": None, "first_word": cand["first_word"] + 1,
            "last_word": cand["last_word"], "framing_policy": "FIT_BLUR"}
    assert api.post(f"{url}/edit/versions", json=body, headers={"Idempotency-Key": KEY}).status_code == 403   # no CSRF
    missing = api.post(f"{url}/edit/versions", json=body, headers=UI)
    assert missing.status_code == 400 and missing.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    made = api.post(f"{url}/edit/versions", json=body, headers={**UI, "Idempotency-Key": KEY})
    assert made.status_code == 200 and made.json()["version"]["version_no"] == 2 and made.json()["replayed"] is False
    replay = api.post(f"{url}/edit/versions", json=body, headers={**UI, "Idempotency-Key": KEY})
    assert replay.json()["replayed"] is True and replay.json()["version"]["id"] == made.json()["version"]["id"]
    stale = api.post(f"{url}/edit/versions", json=body, headers={**UI, "Idempotency-Key": "other-key-01"})
    assert stale.status_code == 409 and stale.json()["detail"] == {
        "code": "STALE_VERSION", "message": "This clip changed in another window; reload it."}
    current = made.json()
    rejected = api.post(f"{url}/review", headers=UI, json={
        "decision": "REJECTED", "expected_item_version": current["item_version"],
        "edit_version_id": current["version"]["id"], "reason_code": "BAD_END"})
    assert rejected.status_code == 200 and rejected.json()["item"]["review_state"] == "REJECTED"
    undone = api.post(f"{url}/review", headers=UI, json={
        "decision": "CLEARED", "expected_item_version": rejected.json()["item"]["item_version"],
        "edit_version_id": current["version"]["id"]})
    assert undone.json()["item"]["review_state"] == "NEW"
    approve = api.post(f"{url}/review", headers=UI, json={
        "decision": "APPROVED", "expected_item_version": 1, "edit_version_id": None})
    assert approve.status_code == 422                       # an approval names its version and master (S2.2)
    assert approve.json()["detail"]["code"] == "VERSION_REQUIRED"
    assert [v["version_no"] for v in api.get(f"{url}/edit/versions").json()["versions"]] == [1, 2]


def test_the_api_hides_another_accounts_objects(api, s2):
    row = item(s2)
    base = f"/api/accounts/food/content-items/{row['id']}"
    for response in (api.get(f"{base}/edit"), api.get(f"{base}/edit/versions"), api.get(f"{base}/preview"),
                     api.get(f"/api/accounts/food/pipeline-runs/{s2['run']}/review"),
                     api.post(f"{base}/review", headers=UI, json={"decision": "CLEARED", "expected_item_version": 1}),
                     api.post(f"{base}/edit/versions", headers={**UI, "Idempotency-Key": KEY}, json={
                         "expected_item_version": 1, "first_word": 0, "last_word": 3, "framing_policy": "CENTER"})):
        assert response.status_code == 404, response.text
    assert api.get("/api/accounts/food/review/inbox").json() == {"runs": []}
