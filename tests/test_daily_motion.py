from copy import deepcopy
from uuid import uuid4
import struct
import zlib

import pytest
from sqlalchemy import select

from factory.backend.core import comfy_wire
from factory.backend.creative import river_motion as motion, wan_prop
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_comfy, daily_episode
from factory.backend.workers.context import JobContext, ResourceUnavailable
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


def boat():
    pixels = bytearray(b"\x23\x9b\x92" * (288 * 512))
    for y in range(220, 296):
        width = 64 if y >= 266 else y - 219
        start = (288*y + 144 - width)*3
        colour = b"\xef\x24\x18" if y >= 266 else b"\xff\xee\xee"
        pixels[start:start+6*width] = colour * (2*width)
    raw = b"".join(b"\0" + pixels[i:i+864] for i in range(0, len(pixels), 864))
    chunk = motion._chunk
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 288, 512, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


actions = ["От левого берега", "Крупнее, вправо", "Удаляется вдаль"]


def test_route_inherits_position_and_rejects_ambiguous_staging():
    shots = [dict(scene="Ручей", action=a) for a in actions]
    a, b, c = motion.route("Кораблик", shots)
    assert a["to"][:2] == b["from"][:2] and b["to"][:2] == c["from"][:2]
    assert b["from"][2] > a["to"][2] and c["to"][2] < c["from"][2]
    assert motion.route("Другое", shots) is None
    for cue in ("влево и вправо", "стоит", "приближается и удаляется"):
        shots[1]["action"] = cue
        assert motion.route("Кораблик", shots) is None
    with pytest.raises(PermanentJobError, match="COMFY_MOTION_SUBJECT"):
        motion.render(bytes(288*512*3), a, lambda: None)


def test_reconstructs_hull_shadow_as_water_and_reflects_the_moving_fold():
    raw = bytearray(b"\x23\x9b\x92" * (288 * 512))
    def block(x,y,width,rgb):
        start = (288*y+x)*3
        raw[start:start+3*width] = bytes(rgb)*width
    for y in range(220,296):
        block(80 if y >= 266 else 122,y,128 if y >= 266 else 44,
              (239,36,24) if y >= 266 else (255,238,238))
    for y in range(296,325):
        block(102,y,315-y if y<315 else 1,(18,52,54))
    background, colour, aspect = motion._sample(bytes(raw))
    assert background[300][105*3+1] > 100
    assert background[255][140*3] < 100
    shot = motion.route("Кораблик", [dict(scene="Ручей",action=a) for a in actions])[0]
    frame = motion._frame(background, colour, aspect, shot, 0)
    # The reflected red hull moves with the paper above the waterline.
    start = (shot["from"][1]+9)*(1+3*288) + 1
    assert max(frame[start+65*3:start+90*3:3]) > 120


def test_locked_motion_is_one_daily_episode(studio, migrated, monkeypatch):
    api, engine = studio
    settings = media_settings(migrated.model_copy(update={"comfy_local_port": 18324, "gpu_enabled": True}))
    api.app.state.settings = settings
    monkeypatch.setattr(daily_episode.speech, "configured_profiles", lambda _: ["piper-denis-ru/1"])
    data = boat()
    digest = api.post(ROOT+"/references?media=image&rights=OWN", headers=UI, content=data).json()["digest"]
    ref = {"role": "prop", "rights": "OWN", "evidence": "Owned drawing", "digest": digest}
    actor, doc = character(api, references=[ref], avatar_voice="piper-denis-ru/1")
    key = str(uuid4())
    packet = plan(actor)
    packet.update(goal="Бумажный кораблик", language="ru")
    for shot, action in zip(packet["shots"], actions, strict=True):
        shot.update(scene="Ручей", action=action, dialogue="Волна", bindings=[f"{actor}:prop:{digest}"])
    assert api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=packet).status_code == 200
    configure(api, "gaming", key)
    entry = prepare(api, "gaming")
    root = f"/api/accounts/gaming/social/daily/entries/{entry['id']}"
    options = api.get(root+"/assembly-options").json()
    assert not options["motion"]["available"]
    body = dict(recipe=motion.RECIPE, packet_sha256=options["packet_sha256"], prop_sha256=digest,
                evidence="Own drawing and text", rights_confirmed=True, confirmed=True)

    def start(**changes):
        return api.post(root+"/motion-episode", headers=UI, json={**body, **changes})

    assert start().status_code == 422
    settings.desktop_cycle_sha = "b"*64
    assert start(rights_confirmed=False).status_code == 422
    assert start(prop_sha256="e"*64).status_code == 409
    assert start(packet_sha256="d"*64).status_code == 409
    assert api.post(root.replace("gaming", "food")+"/motion-episode", headers=UI, json=body).status_code == 404
    first = start()
    assert first.status_code == 200, first.text
    assert start().json() == first.json()
    assert start(evidence="Different").status_code == 409
    queue = JobQueue(engine)
    parent = queue.lease("local", ResourceClass.CPU, job_id=first.json()["job_id"])
    assert parent.payload["policy"]["speech_recipe"] == "piper-denis-stable/1"
    queue.start(parent)
    ctx = JobContext(parent, settings, engine, "local", None)
    for _ in range(2):
        with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_SCENES"):
            daily_episode.run(ctx)
    with engine.connect() as conn:
        rows = conn.execute(select(Job.id, Job.payload).where(Job.stage == comfy_wire.STAGE)).all()
        assert len(rows) == 3
        assert not conn.scalar(select(Job.id).where(Job.stage == daily_episode.daily_script.STAGE))
    assert start().json() == first.json()
    first_gpu = queue.lease("gpu", ResourceClass.GPU, job_id=rows[0].id)
    queue.start(first_gpu)
    gpu = JobContext(first_gpu, settings, engine, "gpu", None)
    graph = gpu.payload["request"]["prompt"]
    assert graph["6"]["inputs"]["control_video"] == ["14", 0]
    assert graph["6"]["inputs"]["reference_image"] == ["12", 0]
    assert "Волна" not in graph["4"]["inputs"]["text"]
    with engine.connect() as conn:
        daily_comfy._validated(gpu, conn)
        move = deepcopy(gpu.payload["motion"])
        gpu.payload["motion"]["moves"][0]["to"][0] += 1
        with pytest.raises(ReviewError):
            daily_comfy._validated(gpu, conn)
        gpu.payload["motion"] = move
    tools_or_skip(settings)
    workspace = gpu.attempt_dir/"wan"/"input"
    with pytest.raises(InterruptedError), wan_prop.stage(gpu, data) as sha:
        guide = workspace / graph["14"]["inputs"]["image"]
        assert len(sha) == 64 and guide.read_bytes().count(b"fcTL") == 25
        raise InterruptedError()
    assert not list(workspace.iterdir())
    assert api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**doc,"references":[]}).is_success
    assert start().status_code == 409
    with engine.connect() as conn, pytest.raises(ReviewError):
        daily_comfy._validated(gpu, conn)
