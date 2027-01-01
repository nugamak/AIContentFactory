"""S2.2A: the render request, its status, APPROVED and the API on a real COMPLETED S1 run and real masters (DECISIONS
S2.2-API, -FAMILY, -DEMOTION, -ARTIFACT-STATE, -SUPERSEDED, -STATUS, -APPROVE, -REPLAY): the virtual seed, the job
family through the request, rollback reuse, the B1 race (a master committed after the request's pre-check is validated,
never demoted), superseded renders, approval binding, replay, demotion and history, rights, account isolation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from tests.loopback_client import TestClient
from master_helpers import (
    UI,
    Spy,
    artifact_row,
    file_of,
    flip,
    harness,
    item_row,
    masters_of,
    render_ctx,
    render_jobs,
    rendered,
    request,
    run,
    short_version,
    status,
    truncate,
    version_row,
)
from master_helpers import media as _media
from master_helpers import s2 as _s2
from review_helpers import run_snapshot, s1_fields
from sqlalchemy import select, update
from test_pipeline_prepare import env as _prepare_env
from test_pipeline_rank import items_of

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg as ff
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, Job, ReviewDecision
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.pipeline import artifacts, maintenance
from factory.backend.review import family, master, service

prepare_env, media, s2 = _prepare_env, _media, _s2
_art, _items, _versions, _decisions = (Artifact.__table__, ContentItem.__table__, EditDocumentVersion.__table__,
                                       ReviewDecision.__table__)


def refused(code, fn, *args, **kwargs) -> service.ReviewError:
    with pytest.raises(service.ReviewError) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value.message
    return info.value


def decisions_of(s2, item_id: str) -> list[dict]:
    with s2.engine.connect() as c:
        return [dict(r) for r in c.execute(select(_decisions).where(_decisions.c.content_item_id == item_id)
                                           .order_by(_decisions.c.decided_at, _decisions.c.id)).mappings()]


def approve(s2, row: dict, version_id: str | None, subject_id: str | None, *, expected: int | None = None) -> dict:
    current = item_row(s2, row["id"])
    return service.review(s2.engine, s2.paths, s2.account, row["id"], decision="APPROVED",
                          expected_item_version=current["version"] if expected is None else expected,
                          edit_version_id=version_id, subject_artifact_id=subject_id)


def card(s2, row: dict) -> dict:
    review = service.run_review(s2.engine, s2.account, s2.run, tools=s2.tools)
    return next(c for c in review["items"] if c["id"] == row["id"])


# -- the request (S2.2-API, S2.2-FAMILY) ---------------------------------------------------------------------------------

def test_a_request_for_the_virtual_seed_creates_v1_and_one_job_and_is_idempotent(s2):
    row = s2.items[0]
    assert item_row(s2, row["id"])["current_edit_version_id"] is None
    asked = request(s2, row, None)
    item = item_row(s2, row["id"])
    seed = version_row(s2, item["current_edit_version_id"])
    assert (seed["version_no"], seed["based_on_version_id"], seed["payload"]["range"]["time_derivation_algo"]) == (
        1, None, "s1.seed/1")
    assert asked == {"approval_render": {"state": "QUEUED", "edit_version_id": seed["id"]},
                     "item_version": item["version"]}
    assert item["version"] == row["version"] + 1                                   # the seed is the one logical change
    (job,) = render_jobs(s2)
    assert job["payload"]["edit_version_id"] == seed["id"] and job["idempotency_key"].endswith(":g0")
    for again in (request(s2, row, None), request(s2, row, seed["id"])):          # the same identity: the same job
        assert again == asked
    assert len(render_jobs(s2)) == 1 and item_row(s2, row["id"])["version"] == item["version"]


def test_a_request_names_the_current_version_only(s2):
    row = s2.items[0]
    v2 = short_version(s2, row)
    v1 = version_row(s2, v2["based_on_version_id"])
    refused("VERSION_SUPERSEDED", request, s2, row, v1["id"])
    refused("VERSION_SUPERSEDED", request, s2, row, None)                         # the virtual seed is not current
    assert request(s2, row, v2["id"])["approval_render"]["state"] == "QUEUED"
    refused("ITEM_NOT_FOUND", request, s2, {"id": "Z" * 26}, v2["id"])


def test_render_status_mapping_covers_exactly_the_supported_family_states():
    assert set(service._JOB_STATUS) == {state.value for state in family.SUPPORTED}


def test_the_status_read_never_enqueues_or_requeues(s2):
    row = s2.items[0]
    assert status(s2, row) == {"state": "NOT_STARTED", "edit_version_id": None} and render_jobs(s2) == []
    version = short_version(s2, row)
    assert status(s2, row) == {"state": "NOT_STARTED", "edit_version_id": version["id"]} and render_jobs(s2) == []
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    with pytest.raises(PermanentJobError) as failed:
        run(ctx, Spy(result=ff.RunResult(1, "", "boom")))
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    before = render_jobs(s2)
    for _ in range(3):
        assert status(s2, row) == {"state": "FAILED", "failure": {"code": "RENDER_FAILED"},
                                   "edit_version_id": version["id"]}
    assert render_jobs(s2) == before


def test_a_cancelled_render_opens_the_next_contiguous_generation(s2):
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    (g0,) = render_jobs(s2)
    JobQueue(s2.engine).cancel(g0["id"], reason="cancelled in the Control Center")
    assert status(s2, row)["state"] == "CANCELLED"
    assert request(s2, row, version["id"])["approval_render"]["state"] == "QUEUED"
    assert [j["idempotency_key"][-3:] for j in render_jobs(s2)] == [":g0", ":g1"]


def test_a_rollback_version_reuses_the_master_without_a_job(s2):
    row = s2.items[0]
    v2, made = rendered(s2, row)
    v3 = short_version(s2, row, words=6)
    assert status(s2, row) == {"state": "NOT_STARTED", "edit_version_id": v3["id"]}
    v4 = short_version(s2, row)                                                     # v2's payload again
    assert v4["payload_sha256"] == v2["payload_sha256"] and v4["id"] != v2["id"]
    assert status(s2, row) == {"state": "READY", "artifact_id": made["id"], "edit_version_id": v4["id"]}
    assert request(s2, row, v4["id"])["approval_render"] == {"state": "READY", "artifact_id": made["id"],
                                                             "edit_version_id": v4["id"]}
    assert len(render_jobs(s2)) == 1                                                # no job for a reused master


def test_a_new_version_cancels_live_renders_of_other_payloads_only(s2, monkeypatch):
    row = s2.items[0]
    v2 = short_version(s2, row)
    request(s2, row, v2["id"])
    v3 = short_version(s2, row, words=6)                                           # another payload: J is cancelled
    (j,) = render_jobs(s2)
    assert j["state"] == "CANCELLED" and j["last_error"].startswith("SUPERSEDED")
    assert status(s2, row) == {"state": "NOT_STARTED", "edit_version_id": v3["id"]}
    request(s2, row, v3["id"])
    k = next(job for job in render_jobs(s2) if job["payload"]["edit_payload_sha256"] == v3["payload_sha256"])
    with monkeypatch.context() as patch:
        patch.setattr(service, "cancel_superseded_renders", lambda *_a, **_k: [])   # the optimisation missed once
        short_version(s2, row)                                                       # v2's payload is current
    short_version(s2, row, words=6)                                                  # v3's payload is current again
    kept = next(job for job in render_jobs(s2) if job["id"] == k["id"])
    assert kept["state"] == "QUEUED"                                                 # re-read: never cancelled


@pytest.mark.parametrize("state", ["WAITING_APPROVAL", "WAITING_QUOTA", "PUBLISH_STATUS_UNKNOWN"])
def test_a_render_job_in_a_state_the_render_never_uses_is_a_loud_invariant_failure(s2, state):
    """S2.2-STATES through the request: never treated as a live job (which would block the clip forever)."""
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    (job,) = render_jobs(s2)
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == job["id"]).values(state=state))
    assert refused("RENDER_JOB_INVALID", request, s2, row, version["id"]).status == 500
    assert status(s2, row) == {"state": "FAILED", "failure": {"code": "RENDER_JOB_INVALID"},
                               "edit_version_id": version["id"]}
    assert [j["state"] for j in render_jobs(s2)] == [state]                         # nothing adopted or created


def test_the_s1_run_never_changes_through_a_whole_s2_lifecycle(s2):
    """S2.2-ARCH: renders that succeed, fail, are cancelled, retried and approved, and repeated maintenance, leave the
    S1 run, its artifacts and its items' S1 fields as they were."""
    row, other = s2.items[0], s2.items[1]
    run_before = run_snapshot(s2.engine, s2.run)
    s1_before = [s1_fields(i) for i in items_of(s2.engine, s2.run)]
    s1_artifacts, source_before = s1_rows(s2), artifact_row(s2, s2.source_id)
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    v_other = short_version(s2, other)
    request(s2, other, v_other["id"])
    ctx = render_ctx(s2)
    with pytest.raises(PermanentJobError) as failed:
        run(ctx, Spy(result=ff.RunResult(1, "", "boom")))
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    request(s2, other, v_other["id"])                                               # requeued in place
    (job,) = [j for j in render_jobs(s2) if j["payload"]["content_item_id"] == other["id"]]
    JobQueue(s2.engine).cancel(job["id"])
    for _ in range(3):
        maintenance.run_once(s2.settings, s2.engine)
    assert run_snapshot(s2.engine, s2.run) == run_before
    assert [s1_fields(i) for i in items_of(s2.engine, s2.run)] == s1_before
    assert s1_rows(s2) == s1_artifacts and artifact_row(s2, s2.source_id) == source_before


def s1_rows(s2) -> list[dict]:
    with s2.engine.connect() as c:
        return [dict(r) for r in c.execute(select(_art).where(_art.c.pipeline_run_id == s2.run,
                                                              _art.c.artifact_class != master.ARTIFACT_CLASS)
                                           .order_by(_art.c.id)).mappings()]


def test_concurrent_render_requests_leave_one_job(s2):
    row = s2.items[0]
    version = short_version(s2, row)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [f.result(timeout=60) for f in [pool.submit(request, s2, row, version["id"]) for _ in range(4)]]
    assert len(render_jobs(s2)) == 1 and all(r["approval_render"]["state"] == "QUEUED" for r in results)


def test_missing_ffmpeg_or_an_unprepared_source_refuses_the_request(s2, prepare_env):
    row = s2.items[0]
    version = short_version(s2, row)
    assert refused("FFMPEG_MISSING", request, s2, row, version["id"], tools=None).status == 503
    assert status(s2, row)["state"] == "NOT_STARTED"
    bare = harness(prepare_env, None)                                               # a source without media_info
    seeded = short_version(bare, bare.items[0])
    refused("RENDER_INPUT_INVALID", request, bare, bare.items[0], seeded["id"])
    assert service.render_status(bare.engine, bare.account, bare.items[0]["id"], tools=None)["approval_render"] == {
        "state": "UNAVAILABLE", "failure": {"code": "FFMPEG_MISSING"}, "edit_version_id": seeded["id"]}


# -- S2.2-DEMOTION: only a master this operation proved broken --------------------------------------------------------

@pytest.mark.parametrize("damage", [truncate, flip, lambda p: p.unlink()])
def test_a_request_demotes_exactly_the_master_its_own_g2_proves_broken(s2, damage):
    row = s2.items[0]
    version, broken = rendered(s2, row)
    damage(file_of(s2, broken))
    asked = request(s2, row, version["id"])
    assert asked["approval_render"]["state"] == "QUEUED"
    assert artifact_row(s2, broken["id"])["state"] == "FAILED"                     # identity columns unchanged
    after = artifact_row(s2, broken["id"])
    assert {k: after[k] for k in ("sha256", "size_bytes", "producer_key", "rel_path", "producer", "media_info")} == {
        k: broken[k] for k in ("sha256", "size_bytes", "producer_key", "rel_path", "producer", "media_info")}
    assert [j["state"] for j in render_jobs(s2)] == ["COMPLETED", "QUEUED"]


def test_an_unreadable_master_proves_nothing_and_is_never_demoted(s2, monkeypatch):
    row = s2.items[0]
    version, made = rendered(s2, row)

    def locked(*_a, **_k):
        raise PermissionError("the file is being used by another process")
    monkeypatch.setattr(service.artifacts, "verify_complete", locked)
    assert refused("STORAGE_UNAVAILABLE", request, s2, row, version["id"]).status == 503
    assert refused("STORAGE_UNAVAILABLE", approve, s2, row, version["id"], made["id"]).status == 503
    assert artifact_row(s2, made["id"])["state"] == "COMPLETE" and decisions_of(s2, row["id"]) == []


def test_a_master_committed_after_the_precheck_is_validated_and_never_demoted(s2, monkeypatch):
    """Astra B1: the request reads (no master yet), the running worker commits one, then the request's transaction
    sees an unseen winner. It is validated outside the transaction and answered READY; nothing is demoted."""
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    real = service._master_under
    raced: list[str] = []

    def worker_commits_after_this_read(conn, account, item, key):
        found = real(conn, account, item, key)
        if not raced:
            raced.append(run(ctx)["artifact_id"])                                  # between the read and the write
        return found
    monkeypatch.setattr(service, "_master_under", worker_commits_after_this_read)
    asked = request(s2, row, version["id"])
    assert asked["approval_render"] == {"state": "READY", "artifact_id": raced[0], "edit_version_id": version["id"]}
    assert artifact_row(s2, raced[0])["state"] == "COMPLETE"
    assert [j["state"] for j in render_jobs(s2)] == ["RUNNING"]                     # no new generation


def test_a_different_winner_than_the_one_proved_broken_is_never_demoted(s2, monkeypatch):
    """The request proved master X broken; before its transaction another actor demoted X and committed Y under the
    same key. The transaction must not demote Y: Y is validated in the next round."""
    row = s2.items[0]
    version, x = rendered(s2, row)
    good = file_of(s2, x).read_bytes()
    truncate(file_of(s2, x))
    real_g2 = service._g2
    y: dict = {}

    def g2_then_replaced(paths, account, checked_row):
        verdict = real_g2(paths, account, checked_row)
        if not y:
            y_id = "Y" + x["id"][1:]
            rel = x["rel_path"].replace(x["id"], y_id)
            s2.paths.resolve_rel(s2.account, rel).write_bytes(good)
            with write_transaction(s2.engine) as conn:
                artifacts.demote_complete(conn, x["id"])
                conn.execute(_art.insert().values(**{**x, "id": y_id, "rel_path": rel}))
            y.update(id=y_id)
        return verdict
    monkeypatch.setattr(service, "_g2", g2_then_replaced)
    asked = request(s2, row, version["id"])
    assert asked["approval_render"] == {"state": "READY", "artifact_id": y["id"], "edit_version_id": version["id"]}
    assert artifact_row(s2, y["id"])["state"] == "COMPLETE" and artifact_row(s2, x["id"])["state"] == "FAILED"


# -- APPROVED (S2.2-APPROVE, S2.2-REPLAY) --------------------------------------------------------------------------------

def test_approving_the_current_versions_master_binds_version_payload_master_and_sha(s2):
    row = s2.items[0]
    version, made = rendered(s2, row)
    before = item_row(s2, row["id"])
    out = approve(s2, row, version["id"], made["id"])
    assert out["replayed"] is False and out["item"]["review_state"] == "APPROVED"
    (decision,) = decisions_of(s2, row["id"])
    assert (decision["decision"], decision["edit_version_id"], decision["edit_payload_sha256"],
            decision["subject_artifact_id"], decision["subject_artifact_sha256"], decision["reason_code"]) == (
        "APPROVED", version["id"], version["payload_sha256"], made["id"], made["sha256"], None)
    after = item_row(s2, row["id"])
    assert (after["version"], after["review_state"], after["current_review_decision_id"]) == (
        before["version"] + 1, "APPROVED", decision["id"])
    replay = approve(s2, row, version["id"], made["id"], expected=before["version"])   # stale version: still a replay
    assert replay["replayed"] is True and len(decisions_of(s2, row["id"])) == 1
    assert item_row(s2, row["id"])["version"] == after["version"]
    shown = card(s2, row)
    assert shown["review_state"] == "APPROVED" and shown["approval_render"]["artifact_id"] == made["id"]


def test_approve_undo_approve_is_a_new_decision(s2):
    row = s2.items[0]
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    current = item_row(s2, row["id"])
    service.review(s2.engine, s2.paths, s2.account, row["id"], decision="CLEARED",
                   expected_item_version=current["version"], edit_version_id=version["id"])
    again = approve(s2, row, version["id"], made["id"])
    assert again["replayed"] is False
    assert [d["decision"] for d in decisions_of(s2, row["id"])] == ["APPROVED", "CLEARED", "APPROVED"]


def test_an_approval_is_refused_for_a_stale_or_superseded_version_and_a_foreign_or_mismatched_master(s2):
    row, other = s2.items[0], s2.items[1]
    v2, m2 = rendered(s2, row)
    _ov, foreign = rendered(s2, other)
    refused("STALE_VERSION", approve, s2, row, v2["id"], m2["id"], expected=1)
    refused("INVALID_SUBJECT", approve, s2, row, v2["id"], foreign["id"])           # another item's master
    refused("INVALID_SUBJECT", approve, s2, row, v2["id"], row["suggestion_preview_artifact_id"])   # not a master
    v3 = short_version(s2, row, words=6)
    refused("VERSION_SUPERSEDED", approve, s2, row, v2["id"], m2["id"])
    assert "another edit" in refused("RENDER_MISMATCH", approve, s2, row, v3["id"], m2["id"]).message
    refused("VERSION_REQUIRED", approve, s2, row, None, m2["id"])
    refused("SUBJECT_REQUIRED", approve, s2, row, v3["id"], None)
    refused("INVALID_REQUEST", service.review, s2.engine, s2.paths, s2.account, row["id"], decision="APPROVED",
            expected_item_version=item_row(s2, row["id"])["version"], edit_version_id=v3["id"],
            subject_artifact_id=m2["id"], note="looks good")
    assert decisions_of(s2, row["id"]) == []


@pytest.mark.parametrize(("field", "change", "why"), [
    ("producer", lambda p: {**p, "params": {**p["params"], "algo": "s2.approval.render/0"}}, "render algorithm"),
    ("producer", lambda p: {**p, "params": {**p["params"], "profile": {**p["params"]["profile"], "crf": 18}}},
     "render algorithm"),
    ("producer", lambda p: {**p, "ffprobe_fingerprint_sha256": "0" * 64}, "QA algorithm"),
    ("media_info", lambda i: {**i, "qa": {**i["qa"], "result": "FAIL", "reasons": ["BLACK_OUTPUT"]}}, "technical check"),
    ("media_info", lambda i: {k: v for k, v in i.items() if k != "qa"}, "technical check"),
])
def test_a_master_of_another_algorithm_or_without_a_pass_is_not_approvable(s2, field, change, why):
    row = s2.items[0]
    version, made = rendered(s2, row)
    with write_transaction(s2.engine) as conn:                                     # a forged row (test only)
        conn.execute(update(_art).where(_art.c.id == made["id"]).values(**{field: change(made[field])}))
    assert why in refused("RENDER_MISMATCH", approve, s2, row, version["id"], made["id"]).message
    assert decisions_of(s2, row["id"]) == []


def test_a_damaged_master_is_never_approved_and_demoted(s2):
    row = s2.items[0]
    version, made = rendered(s2, row)
    truncate(file_of(s2, made))
    assert refused("RENDER_UNAVAILABLE", approve, s2, row, version["id"], made["id"]).status == 409
    assert artifact_row(s2, made["id"])["state"] == "FAILED" and decisions_of(s2, row["id"]) == []
    refused("RENDER_UNAVAILABLE", approve, s2, row, version["id"], made["id"])         # a FAILED row stays refused
    assert request(s2, row, version["id"])["approval_render"]["state"] == "QUEUED"    # a new master, a new id
    out = run(render_ctx(s2))
    assert out["artifact_id"] != made["id"]
    assert approve(s2, row, version["id"], out["artifact_id"])["item"]["review_state"] == "APPROVED"


def test_an_approved_master_that_breaks_keeps_its_history_and_needs_a_new_approval(s2):
    """S2.2-ARTIFACT-STATE: the decision, its approved sha256 and the projection are history; only the master's
    availability changes. A re-render is a new artifact id and a new human approval (approval never migrates)."""
    row = s2.items[0]
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    (decision,) = decisions_of(s2, row["id"])
    truncate(file_of(s2, made))
    request(s2, row, version["id"])                                                # the request's G2 demotes it
    assert artifact_row(s2, made["id"])["state"] == "FAILED"
    assert decisions_of(s2, row["id"]) == [decision]                               # nothing rewritten
    item = item_row(s2, row["id"])
    assert (item["review_state"], item["current_review_decision_id"]) == ("APPROVED", decision["id"])
    assert card(s2, row)["approval_render"]["state"] == "QUEUED"                   # the master is unavailable now
    fresh = run(render_ctx(s2))["artifact_id"]
    assert fresh != made["id"] and artifact_row(s2, fresh)["sha256"] == made["sha256"]
    # A replacement with identical bytes still needs its own explicit decision.
    replacement = card(s2, row)
    assert replacement["approval_render"]["artifact_id"] == fresh
    assert replacement["decision"]["subject_artifact_id"] == made["id"]
    assert decisions_of(s2, row["id"]) == [decision]
    approved = approve(s2, row, version["id"], fresh)
    assert approved["item"]["decision"]["subject_artifact_id"] == fresh
    assert card(s2, row)["decision"] == approved["item"]["decision"]
    assert [d["subject_artifact_id"] for d in decisions_of(s2, row["id"])] == [made["id"], fresh]


def test_approval_read_withholds_a_broken_binding(s2, monkeypatch):
    row = s2.items[0]
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    decision, = decisions_of(s2, row["id"])
    with s2.engine.connect() as conn:
        current = item_row(s2, row["id"])
        for field in ("edit_payload_sha256", "subject_artifact_sha256", "subject_artifact_id"):
            monkeypatch.setattr(service, "_decision", lambda *_, key=field: {**decision, key: "invalid"})
            assert service.item_state(conn, current)["decision"]["subject_artifact_id"] is None
        monkeypatch.setattr(service, "_decision", lambda *_: {**decision, "edit_version_id": "other"})
        assert service.item_state(conn, current)["decision"] is None
    assert decisions_of(s2, row["id"]) == [decision]


def test_approval_does_not_require_todays_ffmpeg_build(s2, monkeypatch):
    row = s2.items[0]
    version, made = rendered(s2, row)
    other = ff.Fingerprint("9" * 64, "ffmpeg version other")
    monkeypatch.setattr(master.ff, "fingerprint", lambda _tools, tool="ffmpeg", **kw: other)
    assert status(s2, row) == {"state": "NOT_STARTED", "edit_version_id": version["id"]}   # another runtime key
    assert approve(s2, row, version["id"], made["id"])["item"]["review_state"] == "APPROVED"


def test_unknown_rights_may_be_approved_creatively_and_stay_blocked(s2):
    row = s2.items[0]
    with write_transaction(s2.engine) as conn:
        conn.execute(update(_items).where(_items.c.id == row["id"]).values(rights_class_snapshot="UNKNOWN"))
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    shown = card(s2, row)
    assert shown["review_state"] == "APPROVED" and shown["rights"] == {"class": "UNKNOWN", "blocked": True}
    assert item_row(s2, row["id"])["rights_class_snapshot"] == "UNKNOWN"           # approval resolves no rights


def test_a_reject_may_name_the_master_the_person_viewed(s2):
    row = s2.items[0]
    version, made = rendered(s2, row)
    service.review(s2.engine, s2.paths, s2.account, row["id"], decision="REJECTED",
                   expected_item_version=item_row(s2, row["id"])["version"], edit_version_id=version["id"],
                   reason_code="WEAK_HOOK", subject_artifact_id=made["id"])
    (decision,) = decisions_of(s2, row["id"])
    assert (decision["decision"], decision["subject_artifact_id"]) == ("REJECTED", made["id"])
    assert card(s2, row)["decision"]["subject_artifact_id"] == made["id"]


# -- the API ---------------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(s2, tmp_path):
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "no-ui")) as client:
        yield client


def test_the_render_stream_and_approval_api(api, s2):
    row = s2.items[0]
    version = short_version(s2, row)
    url = f"/api/accounts/gaming/content-items/{row['id']}"
    assert api.post(f"{url}/approval-render", json={"edit_version_id": version["id"]}).status_code == 403   # CSRF
    assert api.post(f"{url}/approval-render", headers=UI, json={"edit_version_id": version["id"], "x": 1}
                    ).status_code == 422
    asked = api.post(f"{url}/approval-render", headers=UI, json={"edit_version_id": version["id"]})
    assert asked.status_code == 200 and asked.json()["approval_render"]["state"] == "QUEUED"
    assert api.get(f"{url}/approval-render").json()["approval_render"]["state"] == "QUEUED"
    ctx = render_ctx(s2)
    JobQueue(s2.engine).complete(ctx.lease, run(ctx))
    ready = api.get(f"{url}/approval-render").json()["approval_render"]
    assert ready["state"] == "READY"
    made = artifact_row(s2, ready["artifact_id"])
    whole = api.get(f"{url}/approval-renders/{made['id']}")
    assert whole.status_code == 200 and whole.content == file_of(s2, made).read_bytes()
    assert whole.headers["content-type"] == "video/mp4" and whole.headers["etag"] == f'"{made["sha256"]}"'
    part = api.get(f"{url}/approval-renders/{made['id']}", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    box = api.get("/api/accounts/gaming/review/inbox").json()
    shown = next(c for r in box["runs"] for c in r["items"] if c["id"] == row["id"])
    assert shown["approval_render"] == ready
    body = {"decision": "APPROVED", "expected_item_version": item_row(s2, row["id"])["version"],
            "edit_version_id": version["id"], "subject_artifact_id": made["id"]}
    approved = api.post(f"{url}/review", headers=UI, json=body)
    assert approved.status_code == 200 and approved.json()["item"]["review_state"] == "APPROVED"
    # Recover the committed subject from reads alone, even if the POST response was lost.
    before = decisions_of(s2, row["id"])
    box = api.get("/api/accounts/gaming/review/inbox").json()
    project = api.get(f"/api/accounts/gaming/pipeline-runs/{s2.run}/review").json()
    for data in (box["runs"][0], project):
        read = next(c for c in data["items"] if c["id"] == row["id"])
        assert read["decision"] == approved.json()["item"]["decision"]
        assert read["decision"]["subject_artifact_id"] == made["id"]
        assert read["decision"]["edit_version_id"] == version["id"]
        assert read["item_version"] == body["expected_item_version"] + 1
        assert not any("sha256" in key for key in read["decision"])
    assert api.get(f"/api/accounts/food/pipeline-runs/{s2.run}/review").status_code == 404
    assert made["id"] not in api.get("/api/accounts/food/review/inbox").text
    assert decisions_of(s2, row["id"]) == before
    assert api.post(f"{url}/review", headers=UI, json=body).json()["replayed"] is True
    gone = api.get(f"{url}/approval-renders/{row['suggestion_preview_artifact_id']}")
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "RENDER_UNAVAILABLE"


def test_the_master_routes_hide_another_accounts_and_another_items_objects(api, s2):
    row, other = s2.items[0], s2.items[1]
    version, made = rendered(s2, row)
    foreign = f"/api/accounts/food/content-items/{row['id']}"
    for response in (api.get(f"{foreign}/approval-render"),
                     api.post(f"{foreign}/approval-render", headers=UI, json={"edit_version_id": version["id"]}),
                     api.get(f"{foreign}/approval-renders/{made['id']}"),
                     api.post(f"{foreign}/review", headers=UI, json={
                         "decision": "APPROVED", "expected_item_version": 1, "edit_version_id": version["id"],
                         "subject_artifact_id": made["id"]})):
        assert response.status_code == 404, response.text
    assert api.get(f"/api/accounts/gaming/content-items/{other['id']}/approval-renders/{made['id']}").status_code == 404
    assert len(render_jobs(s2)) == 1 and masters_of(s2, row["id"])[0]["id"] == made["id"]


def test_the_family_rules_hold_through_the_request(s2):
    """The S2.2-FAMILY table end to end: FAILED is requeued in place, a later CANCELLED opens the next generation."""
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    (g0,) = render_jobs(s2)
    JobQueue(s2.engine).cancel(g0["id"])
    request(s2, row, version["id"])
    g1 = render_jobs(s2)[1]
    ctx = render_ctx(s2)
    with pytest.raises(PermanentJobError) as failed:
        run(ctx, Spy(result=ff.RunResult(1, "", "boom")))
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    assert request(s2, row, version["id"])["approval_render"]["state"] == "QUEUED"
    jobs = render_jobs(s2)
    assert [(j["id"], j["state"], j["attempts"]) for j in jobs] == [(g0["id"], "CANCELLED", 0), (g1["id"], "QUEUED", 0)]
    assert g1["idempotency_key"] == family.key(g1["payload"]["producer_key"], 1)
