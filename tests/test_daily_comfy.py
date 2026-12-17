from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.gpu import GpuInfo
from factory.backend.core.ids import sha256_hex
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_comfy
from factory.backend.workers.context import JobContext, ResourceUnavailable
from factory.backend.workers.gpu_lock import GpuLock
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_gpu_lock import owner
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


def saved_scene(api):
    actor, _ = character(api)
    sheet = str(uuid4())
    description = plan(actor)
    description["goal"] = "A red paper lantern glows on a wooden studio table"
    response = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=description)
    assert response.status_code == 200, response.text
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    root = f"/api/accounts/gaming/social/daily/entries/{entry['id']}"
    options = api.get(root + "/assembly-options").json()
    return root, dict(packet_sha256=options["packet_sha256"], scene_id=options["shots"][0]["scene_id"],
                      provider="COMFYUI_LOCAL", rights="OWN", evidence="Fictional local trial", confirmed=True)


@pytest.fixture
def ready(studio, migrated):
    api, engine = studio
    settings = media_settings(migrated.model_copy(update={"comfy_local_port": 18787}))
    api.app.state.settings = settings
    root, body = saved_scene(api)
    path = root + "/assembly/comfy"
    lookup = {name:body[name] for name in ("packet_sha256", "scene_id")}
    read = api.get(path, params=lookup)
    assert read.status_code == 200 and read.json()["eligible"], read.text
    assert api.post(path, headers=UI, json={**body, "confirmed": False}).status_code == 422
    assert api.post(path, headers=UI, json={**body, "packet_sha256": "a" * 64}).status_code == 409
    first = api.post(path, headers=UI, json=body)
    assert first.status_code == 200, first.text
    assert api.post(path, headers=UI, json=body).json() == first.json()
    assert api.get(path, params=lookup).json() == first.json()
    assert api.post(path, headers=UI, json={**body, "evidence": "changed"}).status_code == 409
    assert api.post(path.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    return api, engine, settings, root, first.json()


def test_dropped_ack_restart_and_verified_scene_attachment(ready, tmp_path, monkeypatch):
    api, engine, settings, root, initial = ready
    tools = tools_or_skip(settings)
    file = tmp_path / "take.mp4"
    output = ffmpeg.run(tools.ffmpeg, ["-v", "error", "-f", "lavfi", "-i", "testsrc2=s=144x256:r=5",
                        "-frames:v", "25", "-c:v", "libx264", str(file)], timeout=25)
    assert output.ok, output.stderr
    data = file.read_bytes()
    queue = JobQueue(engine, retry_base_s=0)
    job = queue.lease("first", ResourceClass.GPU, job_id=initial["job_id"])
    queue.start(job)
    ctx = JobContext(job, settings, engine, "first", None)
    resource = SimpleNamespace(gpu=GpuInfo("GPU", "test", 6144, 420, 5724))
    monkeypatch.setattr(JobContext, "gpu", lambda self, **_: nullcontext(resource))
    monkeypatch.setattr(JobContext, "report_progress", lambda self, **_: None)
    assert initial["profile"] == daily_comfy.PROFILE
    prompt = initial["prompt_id"]
    sent = []

    @contextmanager
    def service(port):
        assert port == settings.comfy_local_port
        yield upstream

    class Service:
        def queue(self):
            return {"queue_running": set(), "queue_pending": set()}

        def queue_records(self):
            return {"queue_running": [], "queue_pending": []}

        def json(self, method, route, *, json):
            with engine.connect() as conn:
                journal = conn.scalar(select(Job.result).where(Job.id == initial["job_id"]))
            assert journal == {"phase": "SUBMITTING"}
            assert (method, route, json["prompt_id"]) == ("POST", "/prompt", prompt)
            sent.append(json)
            raise SystemExit("worker terminated after ComfyUI accepted the request")

        def history(self, prompt_id):
            assert prompt_id == prompt
            return None  # The provider's volatile history was also lost.

        def video(self, filename, prefix):
            assert filename == prefix + "_00001_.mp4" and prompt in prefix
            return data

    upstream = Service()
    monkeypatch.setattr(comfy_wire, "Comfy", service)
    with pytest.raises(SystemExit):
        daily_comfy.run(ctx)
    assert queue.reclaim_owned_by("first", reason="worker process gone") == [job.job_id]
    resumed = queue.lease("replacement", ResourceClass.GPU, job_id=initial["job_id"])
    queue.start(resumed)
    result = daily_comfy.run(JobContext(resumed, settings, engine, "replacement", None))
    assert result["digest"] == sha256_hex(data) and result["phase"] == "ATTACHED"
    queue.complete(resumed, result)
    assert len(sent) == 1
    assert sent[0]["extra_data"]["factory_shot"]["scene_id"] == result["scene_id"]
    assert sent[0]["prompt"]["6"]["inputs"]["width"] == 144
    sampler = sent[0]["prompt"]["8"]["inputs"]
    assert sampler["steps"] == 4
    assert sampler["positive"] == ["6", 0] and sampler["negative"] == ["6", 1]
    options = api.get(root + "/assembly-options").json()["shots"]
    assert [[take["digest"] for take in shot["options"]] for shot in options] == [[result["digest"]], [], []]


def test_ambiguous_submission_and_vram_guard(ready, monkeypatch):
    _, engine, settings, _, first = ready
    queue = JobQueue(engine)
    lease = queue.lease("current", ResourceClass.GPU, job_id=first["job_id"])
    queue.start(lease)
    ctx = JobContext(lease, settings, engine, "current", None)
    monkeypatch.setattr(JobContext, "report_progress", lambda self, **_: None)
    monkeypatch.setattr(JobContext, "wait", lambda self, _: None)
    resource = SimpleNamespace(gpu=GpuInfo("GPU", "test", 6144, 5700, 444))
    monkeypatch.setattr(JobContext, "gpu", lambda self, **_: nullcontext(resource))
    sent = []
    upstream = SimpleNamespace(queue=lambda: {"queue_pending": set(), "queue_running": set()},
        queue_records=lambda: {"queue_pending": [], "queue_running": []},
        history=lambda prompt: None, video=lambda *_: None,
        json=lambda *_, **kw: sent.append(kw) or {})
    monkeypatch.setattr(comfy_wire, "Comfy", lambda _: nullcontext(upstream))
    with pytest.raises(ResourceUnavailable, match="COMFY_WAITING_FOR_VRAM"):
        daily_comfy.run(ctx)
    assert sent == []
    resource.gpu = GpuInfo("GPU", "test", 6144, 420, 5724)
    for _ in range(2):
        with pytest.raises(ResourceUnavailable, match="COMFY_AWAITING_EVIDENCE"):
            daily_comfy.run(ctx)
    assert len(sent) == 1
    with engine.connect() as conn:
        assert conn.scalar(select(Job.result).where(Job.id == first["job_id"])) == {"phase": "OUTCOME_UNKNOWN"}


def test_abandoned_remote_task_blocks_another_gpu_owner(ready, monkeypatch):
    _, engine, settings, _, first = ready
    with write_transaction(engine) as conn:
        conn.execute(Job.__table__.update().where(Job.id == first["job_id"]).values(result={"phase": "SUBMITTING"}))
    upstream = SimpleNamespace(queue=lambda: {"queue_running": {first["prompt_id"]}, "queue_pending": set()})
    monkeypatch.setattr(comfy_wire, "Comfy", lambda _: nullcontext(upstream))
    lock = GpuLock(settings, engine, vram_query=lambda: None)
    try:
        assert not lock.acquire(owner("another"), timeout_s=0.1).acquired
        assert lock.acquire(owner(first["job_id"]), timeout_s=0.1).acquired
    finally:
        lock.close()


@pytest.mark.parametrize("source", ["history", "queue", "queue_to_history"])
def test_observation_rejects_a_provider_record_for_another_frozen_scene(source):
    prompt = str(uuid4())
    shot = {"plan_id": str(uuid4()), "plan_version": 1, "plan_sha256": "a" * 64, "scene_id": str(uuid4())}
    wrong = [0, prompt, {}, {"factory_shot": {**shot, "scene_id": str(uuid4())}}]
    terminal = {"prompt": wrong, "status": {"status_str": "success", "completed": True}}
    history = iter({"history": [terminal], "queue": [None], "queue_to_history": [None, terminal]}[source])
    service = SimpleNamespace(history=lambda _: next(history), queue_records=lambda: {
        "queue_running": [wrong] if source == "queue" else [], "queue_pending": []})
    ctx = SimpleNamespace(payload={"request": {"extra_data": {"factory_shot": shot}}},
                          check_cancelled=lambda: None, report_progress=lambda **_: None)
    with pytest.raises(PermanentJobError, match="COMFY_OUTPUT_IDENTITY_CHANGED"):
        next(daily_comfy._observe(ctx, service, prompt, "fixture", {}))


def test_completed_history_is_usable_without_reading_the_queue():
    prompt = str(uuid4())
    shot = {"plan_id": str(uuid4()), "plan_version": 1, "plan_sha256": "a" * 64, "scene_id": str(uuid4())}
    filename = f"aaaaaaaaaaaa-shot-1-{prompt}_00001_.mp4"
    terminal = {"prompt": [0, prompt, {}, {"factory_shot": shot}],
                "status": {"status_str": "success", "completed": True},
                "outputs": {"11": {"images": [{"filename": filename, "type": "output", "subfolder": "factory"}]}}}
    service = SimpleNamespace(history=lambda _: terminal)  # There is no auxiliary queue route.
    ctx = SimpleNamespace(payload={"request": {"extra_data": {"factory_shot": shot}}},
                          check_cancelled=lambda: None, report_progress=lambda **_: None)
    assert list(daily_comfy._observe(ctx, service, prompt, "fixture", {})) == [filename]


def test_provider_revision_must_be_an_integer():
    shot = {"plan_version": 1}
    for wrong in (True, 1.0, "1"):
        assert not comfy_wire.matching_shot([0, "job", {}, {"factory_shot": {"plan_version": wrong}}], "job", shot)


def test_provider_output_must_match_the_local_job_name():
    with comfy_wire.Comfy(18787) as upstream:
        for filename in ("../outside.mp4", "another-prompt_00001_.mp4", "our-prompt_00001_.webm"):
            with pytest.raises(ValueError, match="COMFY_OUTPUT_IDENTITY_CHANGED"):
                upstream.video(filename, "our-prompt")


def test_detail_profile_pins_workflow_budget_and_visible_frame_size(studio, migrated, tmp_path, monkeypatch):
    api, engine = studio
    settings = media_settings(migrated.model_copy(update={"comfy_local_port": 18787}))
    api.app.state.settings = settings
    root, body = saved_scene(api)
    path = root + "/assembly/comfy"
    lookup = {name: body[name] for name in ("packet_sha256", "scene_id")}
    free = api.get(path, params=lookup).json()["detail_free_mb"]
    assert free == 3328 + settings.gpu_vram_margin_mb
    assert api.post(path, headers=UI, json={**body, "profile": "custom"}).status_code == 422
    detail = {**body, "profile": "wan-gguf-288x512/1"}
    first = api.post(path, headers=UI, json=detail)
    assert first.status_code == 200 and first.json()["profile"] == daily_comfy.DETAIL
    assert api.post(path, headers=UI, json=body).status_code == 409
    assert api.post(path, headers=UI, json=detail).json() == first.json()
    assert api.get(path, params=lookup).json() == first.json()
    queue = JobQueue(engine)
    lease = queue.lease("detail", ResourceClass.GPU, job_id=first.json()["job_id"])
    queue.start(lease)
    ctx = JobContext(lease, settings, engine, "detail", None)
    prompt = ctx.payload["request"]["prompt"]
    assert prompt["6"]["inputs"]["width"] == 288 and prompt["6"]["inputs"]["height"] == 512
    assert prompt["8"]["inputs"]["steps"] == 16 and prompt["7"]["inputs"]["shift"] == 5
    resource = SimpleNamespace(gpu=GpuInfo("GPU", "test", 6144, 6145-free, free-1))
    monkeypatch.setattr(JobContext, "gpu", lambda self, **_: nullcontext(resource))
    monkeypatch.setattr(JobContext, "report_progress", lambda self, **_: None)
    monkeypatch.setattr(daily_comfy.comfy_wire, "Comfy", lambda _: nullcontext(None))
    with pytest.raises(ResourceUnavailable, match="COMFY_WAITING_FOR_VRAM"):
        daily_comfy.run(ctx)
    tools = tools_or_skip(settings)
    for size in ("288x512", "320x512", "144x256"):
        path = tmp_path / (size + ".mp4")
        result = ffmpeg.run(tools.ffmpeg, ["-v", "error", "-f", "lavfi", "-i", f"color=s={size}:r=5",
                            "-frames:v", "25", "-c:v", "libx264", str(path)], timeout=25)
        assert result.ok, result.stderr
        if size == "288x512":
            daily_comfy._verify_video(ctx, path.read_bytes())
        else:
            with pytest.raises(PermanentJobError, match="COMFY_OUTPUT_INVALID"):
                daily_comfy._verify_video(ctx, path.read_bytes())


@pytest.mark.parametrize("managed", [False, True])
def test_unsubmitted_job_cannot_switch_between_owned_and_manual_endpoint(studio, migrated, managed):
    api, engine = studio
    settings = media_settings(migrated.model_copy(update={
        "comfy_local_port": 18324, "desktop_cycle_sha": "a" * 64 if managed else None,
    }))
    api.app.state.settings = settings
    root, body = saved_scene(api)
    response = api.post(root + "/assembly/comfy", headers=UI, json=body)
    assert response.status_code == 200
    queue = JobQueue(engine)
    lease = queue.lease("current", ResourceClass.GPU, job_id=response.json()["job_id"])
    queue.start(lease)
    changed = settings.model_copy(update={"desktop_cycle_sha": None if managed else "a" * 64})
    with pytest.raises(ResourceUnavailable, match="COMFY_CONFIGURATION_CHANGED"):
        daily_comfy.run(JobContext(lease, changed, engine, "current", None))


def test_managed_prop_uses_only_pinned_visual_direction_and_rechecks_rights(studio, migrated):
    from factory.backend.creative import returned_take, wan_prop
    from test_creative_reference_cut import png

    api, engine = studio
    settings = media_settings(migrated.model_copy(update={"comfy_local_port": 18324}))
    api.app.state.settings = settings
    data = png((245, 111, 63))
    assert wan_prop._still(data) and not wan_prop._still(data[:-1]) and not wan_prop._still(data + data)
    digest = api.post(ROOT + "/references?media=image&rights=OWN", headers=UI, content=data).json()["digest"]
    ref = {"role": "prop", "rights": "OWN", "evidence": "Owned drawing", "digest": digest}
    actor, doc = character(api, references=[ref])
    sheet = str(uuid4())
    packet = plan(actor)
    packet["goal"] = "One red and white folded paper boat"
    for shot in packet["shots"]:
        shot.update(scene="Sunny stream", action="Drift", dialogue="A secret line", bindings=[f"{actor}:prop:{digest}"])
    assert api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=packet).status_code == 200
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    root = f"/api/accounts/gaming/social/daily/entries/{entry['id']}"
    options = api.get(root + "/assembly-options").json()
    path = root + "/assembly/comfy"
    lookup = dict(packet_sha256=options["packet_sha256"], scene_id=options["shots"][0]["scene_id"])
    body = dict(**lookup, provider="COMFYUI_LOCAL", rights="OWN", evidence="Local artwork", confirmed=True)
    # A configured generic loopback service never receives an image.
    assert not api.get(path, params=lookup).json()["eligible"]
    assert api.post(path, headers=UI, json={**body, "prop_sha256": digest}).status_code == 422
    settings.desktop_cycle_sha = "b" * 64
    status = api.get(path, params=lookup).json()
    assert status["eligible"] and status["prop_sha256"] == digest
    assert api.post(path, headers=UI, json=body).status_code == 422
    assert api.post(path, headers=UI, json={**body, "prop_sha256": "c" * 64}).status_code == 422
    body["prop_sha256"] = digest
    assert api.post(path.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    first = api.post(path, headers=UI, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["prop_sha256"] == digest
    assert api.get(path, params=lookup).json() == first.json()
    assert api.post(path, headers=UI, json=body).json() == first.json()
    queue = JobQueue(engine)
    job = queue.lease("prop", ResourceClass.GPU, job_id=first.json()["job_id"])
    queue.start(job)
    ctx = JobContext(job, settings, engine, "prop", None)
    graph = ctx.payload["request"]["prompt"]
    assert graph["4"]["inputs"]["text"] == "One red and white folded paper boat\nSunny stream\nDrift"
    assert graph["6"]["inputs"]["reference_image"] == ["12", 0]
    assert graph["12"]["inputs"]["image"] == digest + ".png"
    assert graph["13"]["inputs"]["trim_amount"] == ["6", 3]
    assert graph["9"]["inputs"]["samples"] == ["13", 0]
    path_on_disk = ctx.attempt_dir / "wan" / "input" / (digest + ".png")
    with pytest.raises(InterruptedError), wan_prop.stage(ctx, data):
        assert path_on_disk.read_bytes() == data
        raise InterruptedError()
    assert not path_on_disk.exists()
    with engine.connect() as conn:
        account = job.payload["account_id"]
        _, shot = daily_comfy._validated(ctx, conn)
        source = shot["references"][0]
        for changes in ({"role": "front"}, {"rights": "LICENSED"}, {"depicts_real_person": True},
                        {"exclusions": "not for generation"}):
            assert wan_prop.image(conn, account, {**source, **changes}) is None
    # Unit boundary: the worker's video verifier is covered by the real FFmpeg tests.
    attached = daily_comfy._attach(ctx, b"verified take fixture", "test.mp4")
    with engine.connect() as conn:
        assert (lookup["scene_id"], attached["digest"]) in returned_take.eligible(conn, account, lookup["packet_sha256"])
    _check_prop_pair(api, engine, root, account, lookup, data, attached)
    assert api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**doc, "references": []}).status_code == 200
    with engine.connect() as conn:
        assert not returned_take.eligible(conn, account, lookup["packet_sha256"])
    assert not api.get(path, params=lookup).json()["eligible"]
    pair = dict(**lookup, prop_sha256=digest, take_sha256=attached["digest"], grant_sha256=attached["grant_sha256"])
    assert api.get(root + "/assembly/returned-takes/compare/prop", params=pair).status_code == 404


def _check_prop_pair(api, engine, root, account, lookup, data, attached):
    from factory.backend.creative.models import CreativeReference

    digest = sha256_hex(data)
    returned = root + "/assembly/returned-takes"
    url = returned + "/compare/"
    pair = dict(**lookup, prop_sha256=digest, take_sha256=attached["digest"], grant_sha256=attached["grant_sha256"])
    shot = api.get(root + "/assembly-options").json()["shots"][0]
    choice, = [o for o in shot["options"] if o["role"] == "returned_take"]
    assert choice["source_prop_sha256"] == digest
    image = api.get(url + "prop", params=pair)
    assert image.content == data and image.headers["content-type"] == "image/png"
    assert image.headers["etag"] == f'"{digest}"' and "no-store" in image.headers["cache-control"]
    sample = api.get(url + "take", params=pair, headers={"Range": "bytes=1-3"})
    assert sample.status_code == 206 and sample.content == b"eri"
    assert sample.headers["content-range"] == "bytes 1-3/21"
    assert "no-store" in sample.headers["cache-control"]
    for field in pair:
        bad = {**pair, field: "e" * 64}
        for kind in ("prop", "take"):
            assert api.get(url + kind, params=bad).status_code == (409 if field == "packet_sha256" else 404)
    assert api.get(url.replace("/gaming/", "/food/") + "take", params=pair).status_code == 404

    # A user-supplied matching label cannot provide provenance.
    other = b"\0\0\0\x18ftypisom" + b"0" * 32
    uploaded = api.post(ROOT + "/references?media=video&rights=OWN", headers=UI, content=other).json()
    manual = api.post(returned, headers=UI, json={**lookup, "digest": uploaded["digest"],
                      "direction_sha256": shot["direction_sha256"], "provider": choice["provider"],
                      "fictional_visual_only": True, "rights": "OWN", "evidence": "Owned clip"}).json()
    forged = dict(pair, take_sha256=manual["digest"], grant_sha256=manual["grant_sha256"])
    assert api.get(url + "take", params=forged).status_code == 404
    assert api.post(returned + "/withdraw", headers=UI, json={**lookup, **manual}).status_code == 200

    for key, original in (("take_sha256", b"verified take fixture"), ("prop_sha256", data)):
        update = CreativeReference.__table__.update().where(
            CreativeReference.account_id == account, CreativeReference.digest == pair[key])
        with write_transaction(engine) as conn:
            conn.execute(update.values(data=b"corrupt"))
        for kind in ("prop", "take"):
            assert api.get(url + kind, params=pair).status_code in {404, 409}
        with write_transaction(engine) as conn:
            conn.execute(update.values(data=original))
    assert api.get(url + "take", params=pair).content == b"verified take fixture"
