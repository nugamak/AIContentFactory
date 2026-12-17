from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_tools
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_creative_reference_cut import COLORS, png
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, configure, ok


def test_saved_template_checks_before_enqueue_and_downloads_review_master(studio, migrated, monkeypatch):
    seed, engine = studio
    settings = media_settings(migrated)
    tools_or_skip(settings)
    references = []
    for role, rgb in zip(("front", "three_quarter", "profile"), COLORS, strict=True):
        blob = png(rgb)
        ok(seed.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=blob))
        references.append({"role": role, "digest": sha256(blob).hexdigest(), "media": "image",
                           "rights": "OWN", "evidence": "Synthetic test artwork"})
    actor, _ = character(seed, references=references)
    body = {**plan(actor), "workflow": "workflow.wf_tech_explainer_15s", "profile": "structured_previs",
            "resolution": "480p"}
    for shot, ref in zip(body["shots"], references, strict=True):
        shot["bindings"] = [f"{actor}:{ref['role']}:{ref['digest']}"]
    key = str(uuid4())
    frozen = ok(seed.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=body))
    newer = ok(seed.put(f"{ROOT}/plans/{key}?expected=1", headers=UI, json={**body, "name": "Newer edit"}))
    root = api_daily("gaming")
    payload = {"day": str(DAY), "plan_id": key, "plan_version": 1, "plan_sha256": frozen["payload"]["sha256"]}

    def job_count():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(Job))

    with TestClient(create_app(settings)) as api:
        def preflight(**change):
            return api.get(root + "/template-preflight", params={**payload, **change})

        def prepare(digest):
            return api.post(root + "/template-prepare", headers=UI, json={**payload, "preflight_sha256": digest})

        assert preflight(plan_sha256="0" * 64).json()["detail"]["code"] == "DAILY_TEMPLATE_PLAN_CHANGED"
        assert api.get(api_daily("food") + "/template-preflight", params=payload).status_code == 404
        check = ok(preflight())
        assert check["plan"]["name"] == body["name"] and check["plan"]["version"] == 1
        assert check["plan"]["duration_s"] == 15 and check["plan"]["shot_count"] == 3
        assert check["plan"]["template"]["id"] == body["workflow"]
        assert check["provider"] == {"id": "ffmpeg-local", "resource": "CPU", "readiness": "FILES_FOUND"}
        assert check["cost"] == {"provider_charge_micros": 0, "external_calls": False}
        assert prepare("0" * 64).status_code == 409 and job_count() == 0
        with monkeypatch.context() as missing:
            missing.setattr(daily_tools, "inspect_task", lambda *_: {"state": "MISSING_TOOLS"})
            assert prepare(check["preflight_sha256"]).json()["detail"]["code"] == "DAILY_TEMPLATE_EDIT_UNAVAILABLE"
        entry = ok(prepare(check["preflight_sha256"]))
        assert entry["brief"]["launch_origin"] == "LOCAL_TEMPLATE"
        assert ok(prepare(check["preflight_sha256"]))["id"] == entry["id"] and job_count() == 0
        assert ok(preflight())["entry"]["id"] == entry["id"]
        occupied = preflight(plan_version=2, plan_sha256=newer["payload"]["sha256"])
        assert occupied.json()["detail"]["code"] == "DAILY_DAY_ALREADY_PINNED"

        assembly = root + f"/entries/{entry['id']}/assembly"
        options = ok(api.get(assembly + "-options"))
        inputs = {"packet_sha256": options["packet_sha256"], "choices": [r["digest"] for r in references],
                  "confirmed": True}
        unchecked = api.post(assembly, headers=UI, json=inputs)
        assert unchecked.json()["detail"]["code"] == "CUT_TEMPLATE_PREFLIGHT_CHANGED" and job_count() == 0
        inputs["preflight_sha256"] = options["template_preflight"]["preflight_sha256"]
        with monkeypatch.context() as missing:
            missing.setattr(daily_tools, "inspect_task", lambda *_: {"state": "MISSING_TOOLS"})
            assert api.post(assembly, headers=UI, json=inputs).status_code == 409
        assert job_count() == 0
        job = ok(api.post(assembly, headers=UI, json=inputs))["job_id"]
        assert ok(api.post(assembly, headers=UI, json=inputs))["job_id"] == job and job_count() == 1

        def run_one():
            assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0

        run_one()
        receipt = ok(api.get(assembly + "/receipt", params={"job_id": job}))
        assert receipt["packet_sha256"] == inputs["packet_sha256"]
        source = api.get(assembly + "/video", params={"job_id": job})
        assert source.is_success and sha256(source.content).hexdigest() == receipt["sha256"]
        link = ok(api.post(assembly + "/review", headers=UI, json={"job_id": job, "sha256": receipt["sha256"],
                  "audio_intent": "INTENTIONAL_SILENCE", "rights_confirmed": True}))
        item = "/api/accounts/gaming/content-items/" + link["item_id"]
        assert ok(api.get(item + "/edit"))["range"]["duration_us"] == 15_000_000
        exact_edit = {"edit_version_id": link["edit_version_id"]}
        ok(api.post(item + "/approval-render", headers=UI, json=exact_edit))
        run_one()
        status = ok(api.get(item + "/approval-render"))
        master = status["approval_render"]
        assert master["state"] == "READY", status
        video = api.get(item + "/approval-renders/" + master["artifact_id"])
        assert video.is_success and video.headers["content-type"] == "video/mp4"
        assert video.content[4:8] == b"ftyp"
        with engine.connect() as conn:
            recorded = conn.execute(select(Artifact.sha256, Artifact.media_info)
                                    .where(Artifact.id == master["artifact_id"])).one()
        assert sha256(video.content).hexdigest() == video.headers["etag"].strip('"') == recorded.sha256
        assert recorded.media_info["qa"]["audio_intent"] == "INTENTIONAL_SILENCE"

        configure(api, "gaming", key, enabled=False)
        tomorrow = str(DAY + timedelta(days=1))
        scheduled = ok(preflight(day=tomorrow))
        assert scheduled["blocker"] == "DAILY_USE_SAVED_PROFILE"
        blocked = api.post(root + "/template-prepare", headers=UI, json={**payload, "day": tomorrow,
                           "preflight_sha256": scheduled["preflight_sha256"]})
        assert blocked.json()["detail"]["code"] == "DAILY_USE_SAVED_PROFILE"
        assert [row["id"] for row in ok(api.get(root))["entries"]] == [entry["id"]]
        assert ok(preflight())["entry"]["id"] == entry["id"]
