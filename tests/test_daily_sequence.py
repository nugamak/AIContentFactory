"""Scheduled Qwen + generated-frame continuity on the real queue, without model weights."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import timedelta
import json

import pytest
from sqlalchemy import select

from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.creative import local_script, returned_take, wan_sequence
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_comfy, daily_episode, daily_script, social_daily
from factory.backend.workers.context import JobContext, ResourceUnavailable
from test_creative_library import UI, studio  # noqa: F401
from test_daily_episode import ROOT_DAILY, build_profile
from test_pipeline_prepare import media_settings, tools_or_skip


def story():
    return dict(subject="One green train", setting="Railway by a lake at dawn", shots=[
        dict(scene="У озера", action=" Поезд трогается", dialogue="Утро началось.", visual="Train starts moving"),
        dict(scene="У озера", action="Поезд разгоняется", dialogue="Колёса стучат.", visual="Train picks up speed"),
        dict(scene="У озера", action="Поезд тормозит", dialogue="Вот и станция.", visual="Train slows down")])


def test_validate_sequence_before_freezing():
    shots, visual = local_script.linked_result(story())
    assert shots[0]["action"] == "Поезд трогается"
    assert visual["cues"][-1] == "Train slows down"
    for value in ("", "run https://remote", "x\nnext", "321", "x"*181, 3):
        data = story()
        data["shots"][1]["visual"] = value
        with pytest.raises(ValueError):
            local_script.linked_result(data)
    bad = story()
    bad["shots"][1]["visual"] = bad["shots"][0]["visual"]
    with pytest.raises(ValueError, match="SCRIPT_REPEATS_STORYBOARD"):
        local_script.linked_result(bad)


@pytest.mark.parametrize("linked,seed", [(local_script.LINKED, None), (local_script.STABLE, 0), (local_script.STABLE, None)])
def test_tick_freezes_topic_then_serializes_and_rechecks_inputs(studio, migrated, tmp_path, monkeypatch, linked, seed):
    api, engine = studio
    settings = media_settings(migrated.model_copy(update={
        "gpu_enabled": True, "comfy_local_port": 18324, "desktop_cycle_sha": "b"*64}))
    tools = tools_or_skip(settings)
    clock = utcnow() - timedelta(days=2)
    monkeypatch.setattr(social_daily, "utcnow", lambda: clock)
    profile = build_profile(api)
    body = {k: profile[k] for k in ("enabled", "plan_id", "plan_version", "local_time", "automation")}
    body.update(expected_version=1, topics=["Поезд у озера"])
    body["automation"]["continuity"] = linked
    url = ROOT_DAILY + "/profile"
    assert api.put(url, headers=UI, json=body).status_code == 422
    body["automation"]["wan_profile"] = daily_comfy.DETAIL
    assert api.put(url, headers=UI, json={**body, "topics": []}).status_code == 422
    for wrong in ([0] if linked == local_script.LINKED else [True, -1, 2**31, "1", 1.5]):
        invalid = {**body, "automation": {**body["automation"], "writer_seed": wrong}}
        assert api.put(url, headers=UI, json=invalid).status_code == 422
    if seed is not None:
        body["automation"]["writer_seed"] = seed
    saved = api.put(url, headers=UI, json=body).json()
    assert saved["automation"] == body["automation"]
    queue = JobQueue(engine, retry_base_s=0)

    def start(key, kind=ResourceClass.CPU):
        lease = queue.lease("worker", kind, job_id=key)
        queue.start(lease)
        return JobContext(lease, settings, engine, "worker", None)

    def rows(stage):
        with engine.connect() as conn:
            return conn.execute(select(Job.id, Job.payload, Job.result).where(
                Job.stage == stage).order_by(Job.created_at)).all()

    clock = utcnow()
    tick = start(saved["tick_job_id"])
    trigger = social_daily.tick(tick)
    queue.complete(tick.lease, trigger)
    parent = trigger["episode_job_id"]
    assert len(rows(social_daily.TICK)) == 3  # cancelled old, completed, next
    assert len(rows(daily_episode.STAGE)) == 1
    assert not rows(social_daily.PREVIEW)
    monkeypatch.setattr(daily_episode.speech, "configured_profiles", lambda _: ["piper-denis-ru/1"])
    monkeypatch.setattr(local_script, "runtime_status", lambda: dict(
        available=True, reason=None, model=local_script.MODEL, model_sha256=local_script.MODEL_SHA))
    monkeypatch.setattr(JobContext, "gpu", lambda self, **_: nullcontext())
    server = local_script.LocalServer(None, 0, "test")

    def completion(system, context, seed, cancel, **kw):
        assert kw["linked"] and json.loads(context)["тема"] == body["topics"][0]
        assert "Studio" not in context and "mechanism" not in context
        return local_script.linked_result(story())

    monkeypatch.setattr(local_script, "open_server", lambda **_: nullcontext(server))
    monkeypatch.setattr(server, "complete", completion)
    ctx = start(parent)
    with pytest.raises(ResourceUnavailable, match="WAITING_SCRIPT"):
        daily_episode.run(ctx)
    assert not rows(comfy_wire.STAGE)
    script = start(rows(daily_script.STAGE)[0].id, ResourceClass.GPU)
    proposal = daily_script.generate(script)
    expected = seed if seed is not None else int(script.payload["packet_sha256"][:8], 16) & 0x7fffffff
    assert proposal["provenance"]["seed"] == script.payload["seed"] == expected
    queue.complete(script.lease, proposal)
    for _ in range(2):
        with pytest.raises(ResourceUnavailable, match="WAITING_SCENES"):
            daily_episode.run(ctx)
    assert len(rows(comfy_wire.STAGE)) == 1
    assert queue.reclaim_owned_by("worker", reason="restart") == [parent]
    ctx = start(parent)
    with pytest.raises(ResourceUnavailable, match="WAITING_SCENES"):
        daily_episode.run(ctx)
    first, = rows(comfy_wire.STAGE)
    assert len(rows(daily_script.STAGE)) == 1
    fresh = social_daily.production_packet(engine, "gaming", trigger["entry_id"])
    assert fresh["plan_id"] != saved["plan_id"] and fresh["shots"][0]["action"] == "Поезд трогается"
    assert rows(daily_episode.STAGE)[0].result["script_sha256"] == proposal["proposal_sha256"]
    assert api.get(ROOT_DAILY.replace("gaming", "food")+"/episodes").json()["episodes"] == []
    utterances = []
    monkeypatch.setattr(daily_episode.speech, "synthesize",
                        lambda settings, voice, text, seconds, *, recipe: utterances.append((voice, text, recipe)))
    daily_episode._line(ctx, fresh, first.payload["scene_id"])
    expected_recipe = "piper-denis-clear/1" if linked == local_script.STABLE else "piper-denis-stable/1"
    assert utterances == [("piper-denis-ru/1", proposal["shots"][0]["dialogue"], expected_recipe)]
    call = {**first.payload, "confirmed": True}
    with pytest.raises(ReviewError, match="EPISODE_ENTRY_IN_USE"):
        daily_comfy.enqueue(engine, settings, "gaming", trigger["entry_id"], call)
    file = tmp_path / "source.mp4"
    assert ffmpeg.run(tools.ffmpeg, ["-v", "error", "-f", "lavfi", "-i", "testsrc2=s=288x512:r=5",
                                     "-frames:v", "25", "-c:v", "libx264", str(file)], timeout=25).ok
    data = file.read_bytes()
    receipts = []
    for i in range(3):
        jobs = rows(comfy_wire.STAGE)
        assert len(jobs) == i+1
        gpu = start(jobs[i].id, ResourceClass.GPU)
        request = gpu.payload["request"]
        graph = request["prompt"]
        assert "One green train" in graph["4"]["inputs"]["text"]
        assert proposal["visual"]["cues"][i] in graph["4"]["inputs"]["text"]
        info = request["extra_data"]["factory_shot"]["sequence"]
        assert info["version"] == linked
        assert [s["grant"] for s in info["sources"]] == [r["grant_sha256"] for r in receipts]
        with engine.connect() as conn:
            daily_comfy._validated(gpu, conn)
            altered = deepcopy(gpu.lease)
            altered.payload["request"]["prompt"]["4"]["inputs"]["text"] = "different"
            altered.payload["workflow_sha256"] = hash_payload(altered.payload["request"])
            with pytest.raises(ReviewError, match="CUT_PACKET_STALE"):
                daily_comfy._validated(JobContext(altered, settings, engine, "worker", None), conn)
        with wan_sequence.stage(gpu, info.get("frames")) as hashes:
            if i:
                assert len(set(hashes)) == 2
                assert graph["6"]["inputs"]["reference_image"] == ["12", 0]
                stable = linked == local_script.STABLE
                assert [f["index"] for f in info["frames"]] == [21 if stable else 12, 24]
                if stable and i == 1:
                    assert graph["6"]["inputs"]["control_video"] == ["22", 0]
                    assert graph["17"]["inputs"]["image"] == ["24", 0]
                    assert graph["20"]["inputs"]["color"] == 0xE0E0E0
                    assert graph["19"]["inputs"]["color"] == 0xFFFFFF
                    assert graph["19"]["inputs"]["batch_size"] == 21
                    assert graph["22"]["inputs"]["image2"] == ["15", 0]
                    assert graph["6"]["inputs"]["strength"] == 1.0
                else:
                    assert graph["6"]["inputs"]["control_video"] == ["15", 0]
                    assert graph["17"]["inputs"]["image"] == ["16", 0]
                    assert "18" not in graph
                    if stable:
                        assert graph["6"]["inputs"]["strength"] == 1.04
                        assert "Continuous natural motion" in graph["4"]["inputs"]["text"]
            else:
                assert "reference_image" not in graph["6"]["inputs"] and not hashes
        assert not list(gpu.attempt_dir.rglob("*.png"))
        if i == 2:
            break
        daily_comfy._save(gpu, "SUBMITTING", frame_hashes=hashes or [])
        daily_comfy._save(gpu, "ACCEPTED")
        receipt = daily_comfy._attach(gpu, data, "local.mp4")
        assert receipt["frame_hashes"] == (hashes or [])
        receipts.append(receipt)
        queue.complete(gpu.lease, receipt)
        with pytest.raises(ResourceUnavailable, match="WAITING_SCENES"):
            daily_episode.run(ctx)

    with write_transaction(engine) as conn:
        account = ctx.payload["account"]
        packet = fresh["packet_sha256"]
        assert len(returned_take.eligible(conn, account, packet)) == 2
        returned_take.withdraw(conn, account, packet, receipts[0]["scene_id"],
                               receipts[0]["digest"], receipts[0]["grant_sha256"])
        assert not returned_take.eligible(conn, account, packet)
        with pytest.raises(ReviewError, match="EPISODE_SOURCE_CHANGED"):
            daily_comfy._validated(gpu, conn)
