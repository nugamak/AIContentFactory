"""Verify the read-only local offer check against a real banner, Daily assembly and Review master."""
from hashlib import sha256

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, Job, ReviewDecision
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service
from factory.backend.workers.runner import Worker
from test_creative_library import UI, studio
from test_creative_reference_cut import png, story
from test_daily_assembly import request_for
from master_helpers import item_row, media, rendered, s2, short_version
from test_pipeline_prepare import env as prepare_env, media_settings, tools_or_skip
from test_social_daily import ok


@pytest.mark.parametrize("finalized", [False, True])
def test_local_offer_check_bound_to_daily_master(story, migrated, monkeypatch, finalized):
    _, engine, packet, _, _, _ = story
    assembly, body = request_for(story)
    settings = media_settings(migrated)
    tools_or_skip(settings)

    def run_one():
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0

    def snapshot():
        with engine.connect() as conn:
            return (conn.execute(select(ContentItem.__table__)).all(),
                    conn.scalar(select(func.count()).select_from(Job)),
                    conn.scalar(select(func.count()).select_from(ReviewDecision)))

    with TestClient(create_app(settings)) as api:
        graphic = png((245, 120, 25))
        ok(api.post("/api/accounts/gaming/creative-library/references?media=image&rights=LICENSED",
                    headers=UI, content=graphic))
        banner = {"digest": sha256(graphic).hexdigest(), "rights": "LICENSED", "start_s": 4, "end_s": 6,
                  "evidence": "Private test-only banner terms"}
        job = ok(api.post(assembly, headers=UI, json={**body, "partner_banner": banner}))["job_id"]
        run_one()
        receipt = ok(api.get(assembly + "/receipt", params={"job_id": job}))
        if finalized:
            catalog = ok(api.get("/api/accounts/gaming/connections/tools"))
            tool = next(t for t in catalog["tools"] if t["connection_id"] == "ffmpeg-aac96")
            consent = {"confirmed": True, "max_external_cost_usd_micros": 0}
            pin = ok(api.post(assembly + "/workflow", headers=UI, json={
                **consent, "expected_version": 0, "source_job_id": job, "source_sha256": receipt["sha256"],
                "connection_id": tool["connection_id"], "capability_sha256": tool["capability_sha256"]}))
            job = ok(api.post(assembly + "/workflow/run", headers=UI, json={
                **consent, "version": pin["version"], "sha256": pin["sha256"]}))["job_id"]
            run_one()
            receipt = ok(api.get(assembly + "/receipt", params={"job_id": job}))
            assert receipt["workflow"] == pin and job != pin["source_job_id"]
            assert all(part["action"] == "reuse" for part in receipt["segments"])
        link = ok(api.post(assembly + "/review", headers=UI, json={
            "job_id": job, "sha256": receipt["sha256"], "audio_intent": "INTENTIONAL_SILENCE",
            "rights_confirmed": True}))
        path = "/api/accounts/gaming/content-items/" + link["item_id"]
        edit = {"edit_version_id": link["edit_version_id"]}
        ok(api.post(path + "/approval-render", headers=UI, json=edit))
        run_one()
        status = ok(api.get(path + "/approval-render"))
        master = status["approval_render"]["artifact_id"]
        request = {**edit, "expected_item_version": status["item_version"], "artifact_id": master}
        check = path + "/offer-check"

        def post(**extra):
            return api.post(check, headers=UI, json={**request, **extra})

        before = snapshot()
        if finalized:
            lookup = {"version": pin["version"], "sha256": pin["sha256"]}
            trace = assembly + "/workflow/run"
            assert ok(api.get(trace, params=lookup))["review"] == link
        result = post()
        report = ok(result)
        assert result.headers["cache-control"] == "no-store"
        assert report["scope"] == "LOCAL_REVIEW" and report["checked_at"]
        binding = report["binding"]
        assert binding["artifact_id"] == master and binding["rights_class"] == "LICENSED"
        assert binding["source_sha256"] == receipt["sha256"]
        assert binding["origin"]["job_id"] == job
        assert binding["origin"]["packet_sha256"] == packet["packet_sha256"]
        assert binding["origin"]["receipt_sha256"] == hash_payload(receipt)
        assert binding["origin"]["banner"] == {"sha256": banner["digest"], "start_s": 4, "end_s": 6,
                                               "rights": "LICENSED"}
        assert banner["evidence"] not in result.text and "rights_basis" not in result.text
        assert api.post(check.replace("/gaming/", "/food/"), headers=UI, json=request).status_code == 404
        assert post(url="https://example.invalid/").status_code == 422
        assert post(expected_item_version=status["item_version"] + 1).status_code == 409
        assert post(edit_version_id=master).status_code == 409
        assert post(artifact_id=binding["source_artifact_id"]).status_code == 409
        blocked = api.post(path + "/publication-readiness", headers=UI, json={**edit, "artifact_id": master})
        assert blocked.json()["detail"]["code"] == "WHOLE_PUBLICATION_UNAVAILABLE"

        with engine.connect() as conn:
            rel = conn.scalar(select(Artifact.rel_path).where(Artifact.id == master))
        file = MediaPaths(settings.media_dir).resolve_rel(binding["account_id"], rel)
        original = file.read_bytes()
        assert sha256(original).hexdigest() == binding["sha256"]
        file.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        assert post().json()["detail"]["code"] == "RENDER_UNAVAILABLE"
        file.write_bytes(original)

        def change(**values):
            with write_transaction(engine) as conn:
                conn.execute(Artifact.__table__.update().where(
                    Artifact.id == binding["source_artifact_id"]).values(**values))

        verify = service._g2

        def revoke_during_hash(*args):
            checked = verify(*args)
            change(rights_version=binding["rights_version"] + 1)
            return checked

        with monkeypatch.context() as patch:
            patch.setattr(service, "_g2", revoke_during_hash)
            assert post().json()["detail"]["code"] == "WHOLE_SOURCE_RIGHTS_CHANGED"
        if finalized:
            refused = api.get(trace, params=lookup)
            assert refused.status_code == 409 and refused.json()["detail"]["code"] == "WHOLE_SOURCE_RIGHTS_CHANGED"
            assert master not in refused.text and link["item_id"] not in refused.text
        change(rights_attested_by="policy:permitted-original")
        assert post().json()["detail"]["code"] == "RIGHTS_UNKNOWN"
        assert snapshot() == before


def test_clip_uses_current_attestation_and_does_not_follow_a_new_version(s2, monkeypatch):
    item = s2.items[0]
    version, master = rendered(s2, item)
    expected = item_row(s2, item["id"])["version"]

    def check():
        return service.offer_check(s2.engine, s2.paths, s2.account, item["id"], tools=s2.tools,
                                   expected_item_version=expected, edit_version_id=version["id"], artifact_id=master["id"])

    def grant(**values):
        with write_transaction(s2.engine) as conn:
            conn.execute(Artifact.__table__.update().where(Artifact.id == s2.source_id).values(**values))

    grant(rights_class="OWN", rights_basis="Self-recorded test", rights_attested_at=utcnow(),
          rights_attested_by="test")
    binding = check()["binding"]
    assert binding["origin"] == {"method": "CLIP"} and binding["sha256"] == master["sha256"]
    assert binding["source_artifact_id"] == s2.source_id and binding["edit_version_id"] == version["id"]
    verify = service._g2

    def replace_grant(*args):
        checked = verify(*args)
        grant(rights_version=binding["rights_version"] + 1)
        return checked

    with monkeypatch.context() as patch:
        patch.setattr(service, "_g2", replace_grant)
        with pytest.raises(service.ReviewError) as changed:
            check()
        assert changed.value.code == "READINESS_CHANGED"
    grant(rights_class="UNKNOWN", rights_evidence_note=None, rights_version=binding["rights_version"] + 2)
    with pytest.raises(service.ReviewError) as absent:
        check()
    assert absent.value.code == "RIGHTS_UNKNOWN"
    grant(rights_class="LICENSED", rights_evidence_note="Licensed for synthetic local review tests",
          rights_version=binding["rights_version"] + 3)
    assert check()["binding"]["rights_class"] == "LICENSED"
    short_version(s2, item, words=6)
    with pytest.raises(service.ReviewError) as stale:
        check()
    assert stale.value.code == "VERSION_SUPERSEDED"
