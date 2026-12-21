from datetime import datetime, timedelta, timezone
import subprocess
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import select

from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.database.models import ContentItem, Job
from factory.backend.database.migrate import alembic_config
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.services import daily_episode, social_daily
from factory.backend.workers.context import JobContext, ResourceUnavailable
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_creative_reference_cut import owned_wave, png
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok


ROOT_DAILY = "/api/accounts/gaming/social/daily"


def build_profile(api, *, timer="15:01", wan=None):
    actor, _ = character(api, avatar_voice="piper-denis-ru/1")
    key = str(uuid4())
    p = plan(actor)
    p["language"] = "ru"
    assert api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=p).status_code == 200
    result = api.put(ROOT_DAILY + "/profile", headers=UI, json={
        "expected_version": 0, "plan_id": key, "plan_version": 1, "local_time": timer, "enabled": True,
        "automation": {"rights": "OWN", "evidence": "Owned original fictional production", "captions": True,
                       **({"wan_profile": wan} if wan else {})},
    })
    assert result.status_code == 200, result.text
    return result.json()


def test_scheduled_episode_reuses_same_job_after_lost_start_response(studio, migrated, monkeypatch):
    api, engine = studio
    clock = datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(social_daily, "utcnow", lambda: clock)
    saved = build_profile(api)
    queue = JobQueue(engine)
    with engine.connect() as conn:
        scheduled = conn.scalar(select(Job.next_attempt_at).where(Job.id == saved["tick_job_id"]))
    clock = scheduled
    lease = queue.lease("tick", ResourceClass.CPU, now=clock, job_id=saved["tick_job_id"])
    queue.start(lease, now=clock)
    result = social_daily.tick(JobContext(lease, migrated, engine, "tick", None))
    queue.complete(lease, result, now=clock)
    assert "preview_job_id" not in result
    dto = api.get(ROOT_DAILY + "/episodes").json()["episodes"]
    assert len(dto) == 1 and dto[0]["job_id"] == result["episode_job_id"]
    day = api.get(ROOT_DAILY).json()["entries"][0]["day"]
    for _ in range(2):
        response = api.post(ROOT_DAILY + "/episodes", headers=UI, json={"day": day, "expected_version": 1})
        assert response.json() == {"job_id": result["episode_job_id"]}
    assert api.get(ROOT_DAILY.replace("gaming", "food") + "/episodes").json() == {"episodes": []}


@pytest.mark.parametrize(("interrupt", "wan"), [
    (None, None), ("cancel", None), ("pause", None), (None, daily_episode.daily_comfy.DETAIL),
])
def test_generated_plan_is_pinned_before_scenes_and_survives_reclaim(studio, migrated, monkeypatch, interrupt, wan):
    api, engine = studio
    build_profile(api, wan=wan)
    body = {"day": "2026-12-11", "expected_version": 1}
    job = api.post(ROOT_DAILY + "/episodes", headers=UI, json=body).json()["job_id"]
    entry = api.get(ROOT_DAILY).json()["entries"][0]
    original = social_daily.production_packet(engine, "gaming", entry["id"])
    queue = JobQueue(engine, retry_base_s=0)
    lease = queue.lease("first", ResourceClass.CPU, job_id=job)
    queue.start(lease)
    original_shots = [{"scene":"Мастерская", "action":"Действие " + word, "dialogue":"Готово " + word}
                      for word in ("раз", "два", "три")]
    proposal = {"shots": original_shots, "proposal_sha256": hash_payload(original_shots)}
    settings = migrated.model_copy(update={"comfy_local_port": 19293})
    state = {"phase":"SCRIPT", "scenes":{}, "lines":{}, "script_job": "pinned-script"}
    daily_episode._freeze(JobContext(lease, settings, engine, "first", None), state, original, proposal)
    generated = social_daily.production_packet(engine, "gaming", entry["id"])
    assert generated["plan_id"] != original["plan_id"]
    assert [s["dialogue"] for s in generated["shots"]] == [s["dialogue"] for s in original_shots]
    assert queue.reclaim_owned_by("first", reason="verified process went away") == [job]
    resumed = queue.lease("second", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    if interrupt:
        original_enqueue = daily_episode.daily_comfy.enqueue

        def enqueue_after_interrupt(*args, **kwargs):
            if interrupt == "cancel":
                assert queue.cancel(job)
            else:
                profile = api.get(ROOT_DAILY).json()["profile"]
                settings = {key: profile[key] for key in ("plan_id", "plan_version", "local_time", "automation")}
                assert api.put(ROOT_DAILY + "/profile", headers=UI, json={
                    **settings, "enabled": False, "expected_version": 1,
                }).status_code == 200
            return original_enqueue(*args, **kwargs)

        monkeypatch.setattr(daily_episode.daily_comfy, "enqueue", enqueue_after_interrupt)
        with pytest.raises(LeaseLost if interrupt == "cancel" else ResourceUnavailable):
            daily_episode.run(JobContext(resumed, settings, engine, "second", None))
        with engine.connect() as conn:
            assert conn.scalar(select(Job.id).where(Job.stage == "creative.daily.comfy")) is None
        return
    # No provider response has been generated. The real queue persists three distinct jobs and waits.
    with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_SCENES"):
        daily_episode.run(JobContext(resumed, settings, engine, "second", None))
    queue.defer(resumed, 0, reason="EPISODE_WAITING_SCENES")
    resumed = queue.lease("third", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_SCENES"):
        daily_episode.run(JobContext(resumed, settings, engine, "third", None))
    with engine.connect() as conn:
        generated_jobs = list(conn.scalars(select(Job.payload).where(Job.stage == "creative.daily.comfy")))
    assert len(generated_jobs) == 3
    preset = wan or daily_episode.daily_comfy.PROFILE
    assert {s["profile"] for s in generated_jobs} == {preset}
    for child in generated_jobs:
        graph = child["request"]["prompt"]
        assert graph["6"]["inputs"]["width"] == (288 if wan else 144)
        assert graph["8"]["inputs"]["steps"] == (16 if wan else 4)
    assert {s["packet_sha256"] for s in generated_jobs} == {generated["packet_sha256"]}
    assert len({s["request"]["prompt_id"] for s in generated_jobs}) == 3


def test_only_known_wan_profiles_roundtrip_and_preview_keeps_legacy_policy(studio):
    api, _ = studio
    build_profile(api)
    profile = api.get(ROOT_DAILY).json()["profile"]
    assert "wan_profile" not in profile["automation"]
    body = {key: profile[key] for key in ("plan_id", "plan_version", "local_time", "enabled", "automation")}
    body["automation"] = dict(profile["automation"])  # Keep the original API response for comparison.
    body["expected_version"] = profile["version"]
    url = ROOT_DAILY + "/profile"
    body["automation"]["wan_profile"] = "unqualified"
    assert api.put(url, headers=UI, json=body).status_code == 422
    for name in (daily_episode.daily_comfy.DETAIL, daily_episode.daily_comfy.PROFILE):
        body["automation"]["wan_profile"] = name
        saved = api.put(url, headers=UI, json=body)
        assert saved.status_code == 200, saved.text
        actual = api.get(ROOT_DAILY).json()["profile"]
        assert actual["automation"].get("wan_profile", daily_episode.daily_comfy.PROFILE) == name
        if name == daily_episode.daily_comfy.PROFILE:
            assert actual["automation"] == profile["automation"]
        summary = api.get("/api/accounts/gaming/social/autopilot").json()
        assert summary["daily"]["wan_profile"] == name
        body["expected_version"] = actual["version"]


def test_pausing_saved_profile_blocks_new_steps_and_resumes_same_episode(studio, migrated):
    api, engine = studio
    build_profile(api)
    day = {"day": "2026-12-11", "expected_version": 1}
    job = api.post(ROOT_DAILY + "/episodes", headers=UI, json=day).json()["job_id"]
    profile = api.get(ROOT_DAILY).json()["profile"]
    body = {key: profile[key] for key in ("plan_id", "plan_version", "local_time", "automation")}
    queue = JobQueue(engine)
    assert api.put(ROOT_DAILY + "/profile", headers=UI,
                   json={**body, "enabled": False, "expected_version": 1}).status_code == 200
    paused = queue.lease("paused", ResourceClass.CPU, job_id=job)
    queue.start(paused)
    with pytest.raises(ResourceUnavailable, match="EPISODE_PROFILE_PAUSED"):
        daily_episode.run(JobContext(paused, migrated, engine, "paused", None))
    queue.defer(paused, 0, reason="EPISODE_PROFILE_PAUSED")
    assert api.put(ROOT_DAILY + "/profile", headers=UI,
                   json={**body, "enabled": True, "expected_version": 2}).status_code == 200
    resumed = queue.lease("resumed", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    settings = migrated.model_copy(update={"comfy_local_port": None})
    with pytest.raises(ResourceUnavailable, match="EPISODE_LOCAL_GPU_REQUIRED"):
        daily_episode.run(JobContext(resumed, settings, engine, "resumed", None))
    episodes = api.get(ROOT_DAILY + "/episodes").json()["episodes"]
    assert [episode["job_id"] for episode in episodes] == [job]


def test_downgrade_preserves_saved_episode_policy(studio, migrated):
    api, engine = studio
    build_profile(api)
    profile = api.get(ROOT_DAILY).json()["profile"]
    cfg = alembic_config(migrated.db_url)
    with pytest.raises(RuntimeError, match="Cannot discard"):
        command.downgrade(cfg, "0023")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0024"
        from json import loads
        assert loads(conn.exec_driver_sql("SELECT automation FROM social_daily_profiles").scalar_one()) == profile["automation"]
    # The current API requires the current schema. Check the original policy both ways.
    command.upgrade(cfg, "head")
    assert api.get(ROOT_DAILY).json()["profile"] == profile


@pytest.mark.parametrize("terminal_failure", [False, True])
def test_approved_episode_pins_inputs_and_distinguishes_replay_from_recovery(studio, migrated, tmp_path, terminal_failure):
    api, engine = studio
    settings = media_settings(migrated).model_copy(update={"gpu_enabled": False, "comfy_local_port": None})
    ffmpeg = encoding_binary(tools_or_skip(settings).ffmpeg, "ffmpeg")

    def upload(media, data):
        return ok(api.post(f"{ROOT}/references?media={media}&rights=OWN", content=data, headers=UI))["digest"]

    ref = upload("image", png((85, 110, 142)))
    actor, _ = character(api, references=[{"role": "front", "digest": ref, "rights": "OWN", "evidence": "Test artwork"}])
    plan_id = str(uuid4())
    sheet = {**plan(actor), "language": "ru", "profile": "structured_previs", "resolution": "480p"}
    dialogue = ["Где свет?", "Вижу доски.", "Теперь всё в порядке."]
    for shot, text in zip(sheet["shots"], dialogue, strict=True):
        shot["dialogue"] = text
    sheet["shots"][1]["bindings"] = [f"{actor}:front:{ref}"]
    ok(api.put(f"{ROOT}/plans/{plan_id}?expected=0", json=sheet, headers=UI))
    ok(api.put(ROOT_DAILY + "/profile", headers=UI, json={"expected_version": 0, "plan_id": plan_id, "plan_version": 1,
        "local_time": "08:00", "enabled": True}))
    entry = ok(api.post(ROOT_DAILY + "/prepare", headers=UI, json={"day": "2026-12-11", "expected_version": 1}))["id"]
    root = f"{ROOT_DAILY}/entries/{entry}"
    options = ok(api.get(root + "/assembly-options"))
    assert [shot["saved_dialogue"] for shot in options["shots"]] == dialogue
    wav = upload("audio", owned_wave(seconds=1))
    choices, lines, grants = [], [], []
    for shot, color, caption in zip(options["shots"], ("red", "green", "blue"), dialogue, strict=True):
        path = tmp_path / f"{color}.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:size=144x256:rate=24:duration=5",
                        "-c:v", "libx264", "-threads", "1", str(path)], check=True, timeout=30)
        digest = upload("video", path.read_bytes())
        choices.append(digest)
        identity = {"packet_sha256": options["packet_sha256"], "scene_id": shot["scene_id"],
                    "digest": digest, "rights": "OWN", "evidence": "Original fictional footage"}
        grants.append(ok(api.post(root + "/assembly/returned-takes", headers=UI, json={**identity,
            "direction_sha256": shot["direction_sha256"], "provider": "Test renderer", "fictional_visual_only": True})))
        lines.append({"scene_id": shot["scene_id"], "digest": wav, "visual_sha256": digest, "caption": caption,
                      "rights": "OWN", "evidence": "Original test audio"})

    start = root + "/approved-episode"
    body = {"packet_sha256": options["packet_sha256"], "choices": choices, "lines": lines,
            "confirmed": True, "rights_confirmed": True}
    assert api.post(start, json={**body, "rights_confirmed": False}, headers=UI).status_code == 422
    assert api.post(start.replace("/gaming/", "/food/"), json=body, headers=UI).status_code == 404
    bad_lines = [{**line, "caption": "Другая реплика."} for line in lines]
    assert api.post(start, json={**body, "lines": bad_lines}, headers=UI).json()["detail"]["code"] == "EPISODE_APPROVED_DIALOGUE_REQUIRED"
    started = ok(api.post(start, json=body, headers=UI))
    assert ok(api.post(start, json=body, headers=UI)) == started
    parent, child = started["job_id"], started["assembly_job_id"]
    queue = JobQueue(engine, retry_base_s=0)
    if terminal_failure:
        failed = queue.lease("failed-assembly", ResourceClass.CPU, job_id=child)
        queue.start(failed)
        assert queue.fail(failed, "CUT_REFERENCE_TOO_SHORT") == JobState.FAILED
        assert ok(api.post(start, json=body, headers=UI)) == started
        retry = {**body, "previous_job_id": child}
        refused = api.post(start, json=retry, headers=UI)
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == "EPISODE_APPROVED_RETRY_MANUAL"
        manual = ok(api.post(root + "/assembly", json={k: v for k, v in retry.items() if k != "rights_confirmed"}, headers=UI))
        assert manual["job_id"] != child
        assert queue.get(parent)["payload"]["approved_assembly_job"] == child
        return

    sheet["shots"][2]["dialogue"] = "Новая версия реплики."
    ok(api.put(f"{ROOT}/plans/{plan_id}?expected=1", json=sheet, headers=UI))
    lease = queue.lease("before-restart", ResourceClass.CPU, job_id=parent)
    queue.start(lease)
    with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_ASSEMBLY"):
        daily_episode.run(JobContext(lease, settings, engine, "before-restart", None))
    assert queue.reclaim_owned_by("before-restart", reason="simulated restart") == [parent]

    def worker(job_id):
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run(job_id=job_id) == 0

    worker(child)
    worker(parent)
    with engine.connect() as conn:
        review_job = conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
    assert review_job
    worker(review_job)
    resumed = queue.lease("after-restart", ResourceClass.CPU, job_id=parent, now=utcnow() + timedelta(seconds=5))
    queue.start(resumed)
    result = daily_episode.run(JobContext(resumed, settings, engine, "after-restart", None))
    queue.complete(resumed, result)
    assert result["phase"] == "READY"
    review = result["review"]
    with engine.connect() as conn:
        item = conn.execute(select(ContentItem.pipeline_run_id,
            ContentItem.current_edit_version_id, ContentItem.current_review_decision_id)
            .where(ContentItem.id == review["item_id"])).one()
        assert item == (review["run_id"], review["edit_version_id"], None)
        assert set(conn.scalars(select(Job.stage))) == {social_daily.TICK, daily_episode.STAGE,
                                                          "creative.daily.assembly", "s2.approval_render"}
    receipt = ok(api.get(root + "/assembly/receipt", params={"job_id": child}))
    assert [frame["sha256"] for frame in receipt["frames"]] == choices
    assert [receipt["lines"][frame["scene_id"]]["caption"] for frame in receipt["frames"]] == dialogue
    assert all(line["sha256"] == wav for line in receipt["lines"].values())
    assert ok(api.post(start, json=body, headers=UI)) == started
    ok(api.post(root + "/assembly/returned-takes/withdraw", headers=UI,
                json={**grants[1], "packet_sha256": body["packet_sha256"]}))
    assert api.post(start, json=body, headers=UI).json()["detail"]["code"] == "CUT_SELECT_ONE_PINNED_VISUAL_REFERENCE"
