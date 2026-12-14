"""Local Review confirmation, durable attempt and exact description matching. No external transport."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import re

from alembic import command
import pytest
from sqlalchemy import select

from factory.backend.core.ids import canonical_json, sha256_hex
from factory.backend.database.migrate import alembic_config, current_revision
from factory.backend.database.models import AuditLog, YouTubePackageMarker
from factory.backend.jobs.queue import JobQueue
from factory.backend.review.service import ReviewError
from factory.backend.services import publication_attempts, youtube_channels
from factory.backend.services import youtube_upload_sessions as sessions
from factory.backend.services.youtube_reconciliation import MARKER_PATTERN, PlaylistPage, reconcile_unknown
from master_helpers import UI
from test_s3_bound_upload_sessions import TestVault, book_fixture, check, leased, location
from test_s3_local_publications import B
from test_s3_publication_attempts import approved, counts, media, prepare_env, prepared, s2, scenario
from test_s3_publication_readiness import set_rights
from test_s3_youtube_reconciliation import Recorded, listed

TITLE = "Первый клип"
DESCRIPTION = "RU 🎬 / EN\r\n  Точное описание e\u0301  "


def draft(scenario, receipt, text=DESCRIPTION, **changes):
    api, path, _ = scenario
    body = {"title": TITLE, "description": text, "made_for_kids": False, "expected_generation": receipt["generation"]}
    return api.post(path + "/youtube-marker-preview", headers=UI, json={**body, **changes})


def consent(offer):
    return {**offer["video"]["snippet"], "made_for_kids": False, "expected_generation": offer["receipt"]["generation"],
            "marker": offer["marker"], "expected_current": offer["current_marker"]}


def confirm(scenario, offer, **changes):
    api, path, _ = scenario
    return api.put(path + "/youtube-marker-confirmation", headers=UI, json={**consent(offer), **changes})


def confirmations(s2):
    with s2.engine.connect() as conn:
        return conn.scalars(select(AuditLog.detail).where(AuditLog.action == "publication.confirm_package")).all()


def test_export_rechecks_the_current_marker_and_master_without_confirming(s2, prepared, scenario):
    receipt, _ = prepared
    api, path, _ = scenario
    url = path + "/youtube-confirmation-export"
    offer = draft(scenario, receipt).json()
    body = consent(offer)
    del body["expected_current"]
    assert api.post(url, json=body).status_code == 403
    assert api.post(url, headers=UI, json=body).status_code == 409
    assert not confirmations(s2)
    approved_package = confirm(scenario, offer).json()
    assert api.post(url.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    for changes in ({"description": body["description"].replace("\r\n", "\n")}, {"made_for_kids": True},
                    {"title": TITLE + "!"}, {"expected_generation": receipt["generation"] + 1}):
        assert api.post(url, headers=UI, json={**body, **changes}).status_code == 409
    for _ in range(2):
        result = api.post(url, headers=UI, json=body)
        assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
        assert result.json() == approved_package
    assert len(confirmations(s2)) == 1 and counts(s2.engine) == (0, 0)
    other = draft(scenario, receipt, text="Different").json()
    assert confirm(scenario, other).status_code == 200
    assert api.post(url, headers=UI, json=body).status_code == 409
    set_rights(s2, "UNKNOWN", None, None)
    replaced = consent(other)
    del replaced["expected_current"]
    assert api.post(url, headers=UI, json=replaced).status_code == 409


def test_exact_bytes_and_metadata_from_preview_to_attempt_and_recovery(s2, prepared, scenario, monkeypatch):
    receipt, grant = prepared
    api, path, _ = scenario
    response = draft(scenario, receipt)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    offer = response.json()
    marker = offer["marker"]
    assert re.fullmatch(MARKER_PATTERN, marker) and offer["current_marker"] is None
    final = DESCRIPTION + "\n" + marker
    assert offer["video"] == {"snippet": {"title": TITLE, "description": final},
                              "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}
    assert draft(scenario, receipt).json() == offer
    assert not confirmations(s2) and counts(s2.engine) == (0, 0)
    assert api.put(path + "/youtube-marker-confirmation", json=consent(offer)).status_code == 403
    assert api.put(path.replace("/gaming/", "/food/") + "/youtube-marker-confirmation",
                   headers=UI, json=consent(offer)).status_code == 404
    for changes in ({"description": DESCRIPTION}, {"description": final.replace("\r\n", "\n")},
                    {"description": final.replace("e\u0301", "é")}, {"title": "Другой клип"},
                    {"made_for_kids": None}, {"contains_synthetic_media": True}):
        rejected = confirm(scenario, offer, **changes)
        assert rejected.status_code == 409 and rejected.json()["detail"]["code"] == "MARKED_PACKAGE_CHANGED"

    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant, video=offer["video"])
    def claim():
        return publication_attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                                    reserve_in=book_fixture(s2.account))
    with pytest.raises(ReviewError) as blocked:
        claim()
    assert blocked.value.code == "MARKED_PACKAGE_CONFIRMATION_REQUIRED" and counts(s2.engine) == (0, 0)
    saved = confirm(scenario, offer)
    assert saved.status_code == 200 and saved.json()["video"] == offer["video"] and saved.json()["confirmed"] is True
    assert confirm(scenario, offer).json() == saved.json() and len(confirmations(s2)) == 1
    assert confirmations(s2)[0]["description_sha256"] == sha256_hex(final) and DESCRIPTION not in str(confirmations(s2))
    job = claim()
    assert job.metadata == canonical_json(offer["video"]).encode("utf8")
    assert draft(scenario, receipt, "too late").json()["detail"]["code"] == "SUBMISSION_ALREADY_CLAIMED"
    store = sessions.UploadSessions(s2.engine, vault=TestVault())
    store.capture(grant, job, lease.token, location())
    queue.release_owned_by(lease.worker_uuid, reason="fixture")
    captured = []
    def inspect_attempt(attempt, reader, *, page_budget):
        captured.append(attempt)
        return reconcile_unknown(attempt, Recorded(None), page_budget=0)
    monkeypatch.setattr(sessions, "reconcile_unknown", inspect_attempt)
    assert check(s2, store, grant, job, lambda _: pytest.fail("Unexpected transport")).state == "UNKNOWN"
    [original] = captured
    assert (original.marker, original.description_sha256) == (marker, sha256_hex(final))
    assert original.uploads_playlist is None
    fixture = replace(original, uploads_playlist="UUfixture")
    entry = listed(marker=marker, owner=grant.channel_id)
    entry["snippet"]["description"] = final
    def observe():
        return reconcile_unknown(fixture, Recorded(None, PlaylistPage([entry])), page_budget=1)
    assert observe().reason == "UPLOADS_MARKER"
    entry["snippet"]["description"] = final.replace("  ", " ")
    assert observe().state == "UNKNOWN" and observe().video_id is None


def test_concurrent_confirmations_and_stale_jobs(s2, prepared, scenario):
    receipt, grant = prepared
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = list(pool.map(lambda _: draft(scenario, receipt).json(), range(2)))
    assert first == replay
    second = draft(scenario, receipt, "Second draft").json()
    assert first["marker"] != second["marker"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda offer: confirm(scenario, offer), (first, second)))
    assert sorted(r.status_code for r in results) == [200, 409] and len(confirmations(s2)) == 1
    winner, other = (first, second) if results[0].status_code == 200 else (second, first)
    assert confirm(scenario, other).json()["detail"]["code"] == "MARKED_PACKAGE_CHANGED"
    assert confirm(scenario, other, expected_current=winner["marker"]).status_code == 200
    assert len(confirmations(s2)) == 2
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant, video=winner["video"])
    with pytest.raises(ReviewError) as refused:
        publication_attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                              reserve_in=lambda *_: pytest.fail("Stale package booked upload quota"))
    assert refused.value.code == "MARKED_PACKAGE_CONFIRMATION_REQUIRED"
    assert counts(s2.engine) == (0, 0)


def test_utf8_budget_and_user_text_cannot_issue_or_recover_a_marker(s2, prepared, scenario):
    receipt, _ = prepared
    boundary = "я" * 2481
    offer = draft(scenario, receipt, boundary).json()
    assert len(offer["video"]["snippet"]["description"].encode()) == 5000
    for text, code in ((boundary + "x", "MARKED_DESCRIPTION_TOO_LONG"),
                       ("from a different video\n" + offer["marker"], "DESCRIPTION_HAS_MARKER")):
        response = draft(scenario, receipt, text)
        assert response.status_code == 422 and response.json()["detail"]["code"] == code
    empty = draft(scenario, receipt, "").json()
    assert empty["video"]["snippet"]["description"] == empty["marker"]
    api, path, _ = scenario
    plain = api.post(path + "/youtube-package-preview", headers=UI, json={
        "expected_generation": 1, "title": TITLE, "description": offer["marker"]}).json()
    assert plain["video"]["snippet"]["description"] == offer["marker"] and "marker" not in plain
    assert not confirmations(s2) and counts(s2.engine) == (0, 0)


def test_abandoning_a_preview_keeps_the_ordinary_unmarked_workflow(s2, prepared, scenario):
    receipt, grant = prepared
    offer = draft(scenario, receipt).json()
    video = {**offer["video"], "snippet": {"title": TITLE, "description": DESCRIPTION}}
    lease = leased(JobQueue(s2.engine), receipt, grant, video=video)
    claim = publication_attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                                 reserve_in=book_fixture(s2.account))
    assert claim.metadata == canonical_json(video).encode() and not confirmations(s2)
    assert confirm(scenario, offer).json()["detail"]["code"] == "SUBMISSION_ALREADY_CLAIMED"


def test_current_rights_channel_generation_and_migration(s2, prepared, scenario):
    receipt, _ = prepared
    api, path, args = scenario
    offer = draft(scenario, receipt).json()
    foreign = youtube_channels.save_channel(s2.engine, "gaming", B)
    youtube_channels.select_channel(s2.engine, "gaming", foreign["id"])
    assert confirm(scenario, offer).json()["detail"]["code"] == "CHANNEL_SELECTION_CHANGED"
    youtube_channels.select_channel(s2.engine, "gaming", receipt["connection_id"])
    set_rights(s2, "UNKNOWN", None, None)
    assert confirm(scenario, offer).json()["detail"]["code"] == "RIGHTS_UNKNOWN"
    set_rights(s2, "LICENSED", "fixture", "fixture")
    renewed = api.put(path, headers=UI, json={**args, "rights_version": 3, "expected_generation": 1}).json()
    assert renewed["generation"] == 2
    assert confirm(scenario, offer).json()["detail"]["code"] == "PREPARATION_CHANGED"
    new = draft(scenario, renewed).json()
    assert new["marker"] != offer["marker"] and confirm(scenario, new).status_code == 200
    with pytest.raises(RuntimeError, match="operator-confirmed"):
        command.downgrade(alembic_config(s2.settings.db_url), "0013")
    assert current_revision(s2.settings.db_url) == "0014"
    with s2.engine.connect() as conn:
        assert conn.scalar(select(YouTubePackageMarker.marker).where(YouTubePackageMarker.confirmed.is_(True))) == new["marker"]
