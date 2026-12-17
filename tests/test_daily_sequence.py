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
from factory.backend.services import daily_assembly, daily_comfy, daily_episode, daily_script, social_daily
from factory.backend.workers.context import JobContext, ResourceUnavailable
from test_creative_library import UI, studio  # noqa: F401
from test_creative_reference_cut import owned_wave
from test_daily_episode import ROOT_DAILY, build_profile
from test_pipeline_prepare import media_settings, tools_or_skip


def story():
    return dict(subject="One green train", setting="Railway by a lake at dawn", shots=[
        dict(scene="У озера", action=" Поезд трогается", dialogue="Утро началось.", visual="Train starts moving"),
        dict(scene="У озера", action="Поезд разгоняется", dialogue="Колёса стучат.", visual="Train picks up speed"),
        dict(scene="У озера", action="Поезд тормозит", dialogue="Вот и станция.", visual="Train slows down")])


@pytest.mark.parametrize("subject,cue,expected", [
    ("Red kite", "A kite slowly descends.", 1), ("Lanterns", "Lanterns drift upwards", -1),
    ("A flock", "A flock ascending above snow", -1), ("Train", "The train slows down.", 0),
    ("Leaf", "A leaf rises then descends.", 0), ("A ship", "Camera descends over a ship.", 0),
    ("Subject", "The subject is not descending.", 0), ("A squirrel", "A squirrel lowers a paw.", 0),
    ("Toy", "Smoke rises behind the toy.", 0), ("Kite", "The kite never ascends.", 0),
])
def test_linked_motion_follows_only_unambiguous_actions(subject, cue, expected):
    assert wan_sequence._vertical_travel(subject, cue) == expected


@pytest.mark.parametrize("verb,direction", [("ascends", -1), ("descends", 1)])
def test_vertical_hint_is_an_input_to_wan_only(verb, direction):
    visual = {"subject": "Small kite", "cues": ["", "", f"The kite slowly {verb}."], "setting": "Sky"}
    graph = {key: {"inputs": {}} for key in ("4", "5", "6", "17")}
    wan_sequence._finish_motion(graph, visual, 2, direction)
    assert graph["6"]["inputs"]["control_video"] == ["22", 0]
    assert graph["17"]["inputs"]["image"] == ["24", 0]
    assert graph["22"]["inputs"]["image2"] == ["29", 0]
    assert graph["25"]["inputs"]["image"] == ["14", 0]
    assert graph["28"]["inputs"]["y"] == 64 + 48 * direction
    assert [graph[str(i)]["inputs"]["channel"] for i in (30, 31, 32)] == ["red", "green", "blue"]
    assert graph["28"]["inputs"]["mask"] == ["27", 0]
    assert graph["27"]["inputs"]["mask"] == ["42", 0]
    assert graph["42"]["inputs"]["operation"] == "add"
    assert graph["42"]["inputs"]["y"] == (80 if direction < 0 else 0)
    assert graph["44"]["inputs"]["top"] == (32 if direction < 0 else 0)
    assert graph["44"]["inputs"]["bottom"] == (0 if direction < 0 else 32)
    assert graph["20"]["inputs"]["color"] == 0x404040
    assert graph["6"]["inputs"]["strength"] == 1.04
    assert graph["4"]["inputs"]["text"].startswith(f"The kite slowly {verb}.")
    assert set(graph).isdisjoint({"8", "9", "10", "11"})


def test_smoothing_only_accepts_the_pinned_cadence():
    cut = daily_episode.reference_cut
    stream = dict(width=288, height=512, r_frame_rate="5/1", nb_frames="25", duration="5.000000")
    assert cut._cadence_filter(None, {}, 5) == "fps=24"
    assert "minterpolate=fps=24" in cut._cadence_filter(cut.SMOOTH_CADENCE, stream, 5)
    for field in stream:
        with pytest.raises(ReviewError, match="CUT_CADENCE_INPUT_CHANGED"):
            cut._cadence_filter(cut.SMOOTH_CADENCE, {**stream, field: None}, 5)
    for recipe, duration in (("future", 5), (cut.SMOOTH_CADENCE, 4)):
        with pytest.raises(ReviewError, match="CUT_CADENCE_INPUT_CHANGED"):
            cut._cadence_filter(recipe, stream, duration)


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


@pytest.mark.parametrize("linked,seed", [
    (local_script.LINKED, None), (local_script.STABLE, 0), (local_script.STABLE, None),
    (local_script.NATURAL, 0), (local_script.NATURAL, None),
    (local_script.SMOOTH, 0), (local_script.SMOOTH, None),
])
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

    vertical = linked in local_script.MOVING_POLICIES and seed == 0

    def completion(system, context, seed, cancel, **kw):
        assert kw["linked"] and json.loads(context)["тема"] == body["topics"][0]
        assert "Studio" not in context and "mechanism" not in context
        answer = story()
        if vertical:
            answer["shots"][2]["visual"] = "Train slowly descends"
        return local_script.linked_result(answer)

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
    smooth = linked == local_script.SMOOTH
    calls = []
    if smooth:
        tts = daily_episode.speech.piper_speech

        def render(settings, voice, text, file, *, recipe):
            calls.append((text, recipe))
            if len(calls) == 2:
                raise ResourceUnavailable("INTERRUPTED_BETWEEN_LINES", retry_after_s=1)
            long = text == proposal["shots"][1]["dialogue"] and (seed is None or recipe == tts.ARTICULATE_LINE)
            file.write_bytes(owned_wave(5.1 if long else 2))

        monkeypatch.setattr(tts, "render", render)
        with pytest.raises(ResourceUnavailable, match="INTERRUPTED_BETWEEN_LINES"):
            daily_episode.run(ctx)
        assert not rows(comfy_wire.STAGE)
        assert len(rows(daily_episode.STAGE)[0].result["lines"]) == 1
        assert queue.reclaim_owned_by("worker", reason="restart") == [parent]
        ctx = start(parent)
        if seed is None:
            with pytest.raises(ReviewError, match="EPISODE_DIALOGUE_TOO_LONG"):
                daily_episode.run(ctx)
            assert not rows(comfy_wire.STAGE)
            assert len(calls) == 4 and calls[-1][1] == tts.NORMAL_PACE
            return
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
    if smooth:
        receipts = rows(daily_episode.STAGE)[0].result["speech"]
        assert len(receipts) == 3 and len(calls) == 5
        assert [x[1] for x in calls] == [tts.ARTICULATE_LINE]*3 + [tts.NORMAL_PACE, tts.ARTICULATE_LINE]
        assert [r["recipe"] for r in receipts.values()].count(tts.NORMAL_PACE) == 1
        assert sum(text == proposal["shots"][0]["dialogue"] for text, _ in calls) == 1
    fresh = social_daily.production_packet(engine, "gaming", trigger["entry_id"])
    assert fresh["plan_id"] != saved["plan_id"] and fresh["shots"][0]["action"] == "Поезд трогается"
    state = rows(daily_episode.STAGE)[0].result
    assert state["script_sha256"] == proposal["proposal_sha256"]
    if smooth:
        with engine.connect() as conn:
            _, ordered, _, _ = daily_episode.reference_cut._context(conn, "gaming", fresh)
        for key in ("wav_sha256", "input_sha256", "voice", "recipe"):
            wrong = deepcopy(state)
            wrong["speech"][ordered[0]["scene_id"]][key] = "changed"
            with pytest.raises(ReviewError, match="EPISODE_DIALOGUE_CHANGED"):
                daily_episode._check_recordings(ctx, wrong, fresh, ordered)
    assert api.get(ROOT_DAILY.replace("gaming", "food")+"/episodes").json()["episodes"] == []
    utterances = []
    monkeypatch.setattr(daily_episode.speech, "synthesize",
                        lambda settings, voice, text, seconds, *, recipe: utterances.append((voice, text, recipe)))
    daily_episode._line(ctx, fresh, first.payload["scene_id"])
    expected_recipe = {
        local_script.LINKED: "piper-denis-stable/1",
        local_script.STABLE: "piper-denis-clear/1",
        local_script.NATURAL: "piper-denis-articulate/1",
        local_script.SMOOTH: "piper-denis-articulate/1",
    }[linked]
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
                stable = linked in (local_script.STABLE, local_script.NATURAL, local_script.SMOOTH)
                appearance = 21 if stable else 12
                if linked in (local_script.NATURAL, local_script.SMOOTH) and i == 2 and not vertical:
                    appearance = 18
                assert [f["index"] for f in info["frames"]] == [appearance, 24]
                if stable and i == 1:
                    assert graph["6"]["inputs"]["control_video"] == ["22", 0]
                    assert graph["17"]["inputs"]["image"] == ["24", 0]
                    assert graph["20"]["inputs"]["color"] == 0xE0E0E0
                    assert graph["19"]["inputs"]["color"] == 0xFFFFFF
                    assert graph["19"]["inputs"]["batch_size"] == 21
                    assert graph["22"]["inputs"]["image2"] == ["15", 0]
                    assert graph["6"]["inputs"]["strength"] == 1.0
                elif vertical:
                    assert i == 2 and graph["6"]["inputs"]["control_video"] == ["22", 0]
                    assert graph["22"]["inputs"]["image2"] == ["29", 0]
                    assert graph["28"]["inputs"]["y"] == 112
                    altered = deepcopy(gpu.lease)
                    altered.payload["request"]["prompt"]["28"]["inputs"]["y"] = 0
                    altered.payload["workflow_sha256"] = hash_payload(altered.payload["request"])
                    with engine.connect() as conn, pytest.raises(ReviewError, match="CUT_PACKET_STALE"):
                        daily_comfy._validated(JobContext(altered, settings, engine, "worker", None), conn)
                else:
                    assert graph["6"]["inputs"]["control_video"] == ["15", 0]
                    assert graph["17"]["inputs"]["image"] == ["16", 0]
                    assert "18" not in graph
                    if linked == local_script.NATURAL:
                        assert graph["6"]["inputs"]["strength"] == 1.08
                        assert "One fluid action" in graph["4"]["inputs"]["text"]
                    elif stable:
                        assert graph["6"]["inputs"]["strength"] == 1.04
                        assert "Continuous natural motion" in graph["4"]["inputs"]["text"]
            else:
                assert "reference_image" not in graph["6"]["inputs"] and not hashes
        assert not list(gpu.attempt_dir.rglob("*.png"))
        if i == 2 and not smooth:
            break
        daily_comfy._save(gpu, "SUBMITTING", frame_hashes=hashes or [])
        daily_comfy._save(gpu, "ACCEPTED")
        # A distinct middle shot exercises both endpoint inputs on replacement.
        if smooth and i == 1:
            middle = tmp_path / "middle.mp4"
            assert ffmpeg.run(tools.ffmpeg, ["-v", "error", "-i", str(file), "-vf", "hflip",
                                             "-c:v", "libx264", str(middle)], timeout=25).ok
            footage = middle.read_bytes()
        else:
            footage = data
        receipt = daily_comfy._attach(gpu, footage, "local.mp4")
        assert receipt["frame_hashes"] == (hashes or [])
        receipts.append(receipt)
        queue.complete(gpu.lease, receipt)
        if i == 2:
            with pytest.raises(ResourceUnavailable, match="WAITING_ASSEMBLY"):
                daily_episode.run(ctx)
            job, = rows(daily_assembly.STAGE)
            assert job.payload["cadence"] == "wan-5-to-24/1"
            assert len(job.payload["lines"]) == 3
            assert len(calls) == 5 and len(utterances) == 1
            assert all(line["visual_sha256"] == next(r["digest"] for r in receipts
                       if r["scene_id"] == line["scene_id"]) for line in job.payload["lines"])
            edit = start(job.id)
            result = daily_assembly.render(edit)
            assert result["cadence"] == job.payload["cadence"] and result["fps"] == 24
            assert len(result["frames"]) == len(result["lines"]) == 3
            daily_assembly._verify_binding(result, fresh, job.payload)
            changed = dict(result, cadence=None)
            with pytest.raises(ReviewError, match="CUT_OUTPUT_CHANGED"):
                daily_assembly._verify_binding(changed, fresh, job.payload)
            queue.complete(edit.lease, result)
            restored = daily_assembly.options(engine, settings, "gaming", trigger["entry_id"])
            assert restored["history"][0]["cadence"] == job.payload["cadence"]
            args = engine, settings, "gaming", trigger["entry_id"]
            packet = fresh["packet_sha256"]
            scene = receipts[1]["scene_id"]
            assert "retake" not in daily_comfy.status(*args, packet, scene)
            queue.complete(ctx.lease, rows(daily_episode.STAGE)[0].result)
            verify_middle_retake(args, packet, scene, receipts, jobs, rows, start, queue, calls, tools, file)
            return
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


def verify_middle_retake(args, packet, scene, receipts, jobs, rows, start, queue, calls, tools, source):
    engine, settings, _, entry = args
    before = daily_comfy.status(*args, packet, scene)
    offer = before["retake"]
    assert before["job_id"] == jobs[1].id and offer["enabled"] and not offer["job_id"]
    assert offer["seed"] != offer["original_seed"]
    assert "retake" not in daily_comfy.status(*args, packet, receipts[2]["scene_id"])
    body = dict(confirmed=True, packet_sha256=packet, scene_id=scene, offer=offer["offer"])
    for patch in ({"confirmed": False}, {"offer": "a"*64}, {"scene_id": receipts[0]["scene_id"]}):
        with pytest.raises(ReviewError):
            daily_comfy.retake(*args, {**body, **patch})
    with pytest.raises(ReviewError):
        daily_comfy.retake(engine, settings, "food", entry, body)
    with pytest.raises(ReviewError):
        daily_comfy.retake(engine, settings.model_copy(update={"desktop_cycle_sha": "1"*64}), "gaming", entry, body)
    assert len(rows(comfy_wire.STAGE)) == 3
    reply = daily_comfy.retake(*args, body)
    assert reply["prompt_id"] != before["prompt_id"]
    assert daily_comfy.retake(*args, body) == reply
    assert len(rows(comfy_wire.STAGE)) == 4
    gpu = start(reply["job_id"], ResourceClass.GPU)
    req = gpu.payload["request"]
    graph = req["prompt"]
    assert graph["4"] == jobs[1].payload["request"]["prompt"]["4"]
    assert graph["8"]["inputs"]["seed"] == offer["seed"]
    assert graph["22"]["inputs"]["image2"] == ["46", 0]
    info = req["extra_data"]["factory_shot"]["sequence"]
    assert [s["grant"] for s in info["sources"]] == [r["grant_sha256"] for r in receipts[:2]]
    assert info["frames"] == [{"digest": receipts[i]["digest"], "index": idx} for i, idx in [(0, 21), (0, 24), (1, 24)]]
    with engine.connect() as conn:
        daily_comfy._validated(gpu, conn)
        with pytest.raises(ReviewError):
            gpu.payload["workflow_sha256"] = "0"*64
            daily_comfy._validated(gpu, conn)
        gpu.payload["workflow_sha256"] = hash_payload(req)
    with wan_sequence.stage(gpu, info["frames"]) as hashes:
        assert len(hashes) == 3 and hashes[:2] == receipts[1]["frame_hashes"]
        daily_comfy._save(gpu, "SUBMITTING", frame_hashes=hashes)
    assert daily_comfy.retake(*args, body)["phase"] == "SUBMITTING"
    assert queue.reclaim_owned_by("worker", reason="restart") == [reply["job_id"]]
    gpu = start(reply["job_id"], ResourceClass.GPU)
    assert daily_comfy.retake(*args, body)["job_id"] == reply["job_id"]
    alternate = source.with_name("variant.mp4")
    assert ffmpeg.run(tools.ffmpeg, ["-v", "error", "-i", str(source), "-vf", "vflip",
                                     "-c:v", "libx264", str(alternate)], timeout=25).ok
    result = daily_comfy._attach(gpu, alternate.read_bytes(), "variant.mp4")
    queue.complete(gpu.lease, result)
    after = daily_comfy.status(*args, packet, scene)
    assert after["take_sha256"] == receipts[1]["digest"] and after["job_id"] == before["job_id"]
    assert after["retake"]["take_sha256"] == result["digest"] != after["take_sha256"]
    assert daily_comfy.retake(*args, body)["state"] == "COMPLETED"
    assert len(rows(comfy_wire.STAGE)) == 4 and len(calls) == 5
    with write_transaction(engine) as conn:
        account = gpu.payload["account_id"]
        assert len(returned_take.eligible(conn, account, packet)) == 4
        returned_take.withdraw(conn, account, packet, scene, receipts[1]["digest"], receipts[1]["grant_sha256"])
        assert len(returned_take.eligible(conn, account, packet)) == 1
    assert "retake" not in daily_comfy.status(*args, packet, scene)
    with pytest.raises(ReviewError):
        daily_comfy.retake(*args, body)
