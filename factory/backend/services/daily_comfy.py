"""Generate one preview per frozen Daily scene using the existing GPU queue."""

import json
import re
import struct
from dataclasses import dataclass
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative import reference_cut, returned_take, river_motion, wan_prop, wan_sequence
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import managed_wan, social_daily as daily
from factory.backend.review.service import ReviewError
from factory.backend.workers.context import ResourceUnavailable
from factory.backend.workers.handlers import register


@dataclass(frozen=True)
class WanPreset:
    label: str
    width: int
    height: int
    steps: int
    cfg: int
    shift: int
    gpu_mb: int
    decode_pixels: int


PROFILE = "wan-gguf-144x256/1"
DETAIL = "wan-gguf-288x512/1"
PRESETS = {
    PROFILE: WanPreset("ComfyUI · Wan local preview", 144, 256, 4, 4, 8, 3072, 65536),
    # H.264 allocates a 320-pixel stride at 288 pixels. Verify visible dimensions separately.
    DETAIL: WanPreset("ComfyUI · Wan 288 × 512", 288, 512, 16, 5, 5, 3328, 320 * 512),
}
GPU_MB = PRESETS[PROFILE].gpu_mb
OBSERVE_SECONDS = 240
_jobs = Job.__table__


def _scene(engine, conn, slug, entry_id, packet_sha, scene, *, managed=False):
    packet = daily.production_packet(engine, slug, entry_id, connection=conn)
    if packet["packet_sha256"] != packet_sha:
        daily.fail("CUT_PACKET_STALE")
    account, shots, _, _ = reference_cut._context(conn, slug, packet)
    doc = daily._plan(conn, account, packet["plan_id"], packet["plan_version"])["document"]
    shot = next((shot for shot in shots if shot["scene_id"] == scene), None)
    if (shot is None or packet["ratio"] != "9:16" or not doc["character"] or doc.get("second_character")
            or shot["end_s"] - shot["start_s"] != 5 or shot["operation"] != "direct"):
        daily.fail("COMFY_SHOT_UNSUPPORTED", 422)
    goal = doc["plan"]["goal"]
    if shot["references"]:
        refs = shot["references"]
        if (not managed or len(refs) != 1 or wan_prop.image(conn, account, refs[0]) is None):
            daily.fail("COMFY_SHOT_UNSUPPORTED", 422)
        # Shared subject from the locked plan, then only the visual direction for this shot.
        authored = doc["plan"]["shots"][shot["number"] - 1]
        goal = "\n".join((goal, authored["scene"], authored["action"]))
    return account, packet, shot, goal


def _graph(packet, shot, goal, prompt_id, preset):
    def node(name, **inputs):
        return {"class_type": name, "inputs": inputs}

    digest, number = packet["plan_sha256"], shot["number"]
    prefix = f"{digest[:12]}-shot-{number}-{prompt_id}"
    return prefix, {
        "prompt_id": prompt_id,
        "extra_data": {"factory_shot": {"plan_id": packet["plan_id"], "plan_version": packet["plan_version"],
                                        "plan_sha256": digest, "scene_id": shot["scene_id"]}},
        "prompt": {
            "1": node("UnetLoaderGGUF", unet_name="transformer-Q4_K-comfy.gguf"),
            "2": node("CLIPLoaderGGUF", clip_name="umt5-xxl-encoder-Q4_K_S.gguf", type="wan"),
            "3": node("VAELoader", vae_name="wan_2.1_vae.safetensors"),
            "4": node("CLIPTextEncode", clip=["2", 0], text=goal + "\n" + shot["prompt"]),
            "5": node("CLIPTextEncode", clip=["2", 0], text="text, watermark, distorted, cuts"),
            "6": node("WanVaceToVideo", positive=["4", 0], negative=["5", 0], vae=["3", 0],
                      width=preset.width, height=preset.height, length=25, batch_size=1, strength=1),
            "7": node("ModelSamplingSD3", model=["1", 0], shift=preset.shift),
            "8": node("KSampler", model=["7", 0], seed=int(digest[:8], 16) + number, steps=preset.steps, cfg=preset.cfg,
                      sampler_name="euler", scheduler="simple", positive=["6", 0], negative=["6", 1],
                      latent_image=["6", 2], denoise=1),
            "9": node("VAEDecode", samples=["8", 0], vae=["3", 0]),
            "10": node("CreateVideo", images=["9", 0], fps=5),
            "11": node("SaveVideo", video=["10", 0], format="mp4",
                       **{"format.codec": "h264", "filename_prefix": "factory/" + prefix}),
        },
    }


def _query(account, entry, packet, scene, *, retake_of=None):
    return select(_jobs.c.id, _jobs.c.state, _jobs.c.result, _jobs.c.payload, _jobs.c.last_error).where(
        _jobs.c.account_id == account, _jobs.c.stage == comfy_wire.STAGE,
        _jobs.c.payload["entry_id"].as_string() == entry,
        _jobs.c.payload["packet_sha256"].as_string() == packet,
        _jobs.c.payload["scene_id"].as_string() == scene,
        _jobs.c.payload["retake_of"].as_string() == retake_of)


def _view(row, configured, eligible=True):
    result = (row.result or {}) if row else {}
    error = re.fullmatch(r"(?:PermanentJobError: )?(COMFY_[A-Z_]+)", row.last_error or "") if row else None
    return {"configured": configured, "eligible": eligible, "job_id": row.id if row else None,
            "state": row.state if row else None, "phase": result.get("phase"),
            "prompt_id": row.payload["request"]["prompt_id"] if row else None,
            "profile": row.payload["profile"] if row else None, "take_sha256": result.get("digest"),
            **({"prop_sha256": row.payload["prop_sha256"]} if row and row.payload.get("prop_sha256") else {}),
            "reason": error[1] if error else None}


def status(engine, settings, slug, entry, packet, scene):
    configured = settings.gpu_enabled and settings.comfy_local_port is not None
    with engine.connect() as conn:
        try:
            account, frozen, shot, goal = _scene(
                engine, conn, slug, entry, packet, scene, managed=bool(settings.desktop_cycle_sha))
        except ReviewError as exc:
            if exc.code != "COMFY_SHOT_UNSUPPORTED":
                raise
            return _view(None, configured, eligible=False)
        row = conn.execute(_query(account, entry, packet, scene)).one_or_none()
        view = _view(row, configured)
        if row and row.payload.get("sequence_id") and shot["number"] == 2 and row.state == "COMPLETED":
            variant = conn.execute(_query(account, entry, packet, scene, retake_of=row.id)).one_or_none()
            try:
                payload, key = _middle_payload(conn, account, frozen, shot, goal, row)
            except ReviewError:
                pass  # The original job remains visible even when its sources are no longer available.
            else:
                view["retake"] = {
                    **_view(variant, configured), "offer": key,
                    "enabled": bool(configured and settings.desktop_cycle_sha
                                    and settings.desktop_cycle_sha == payload["desktop_cycle_sha"]
                                    and settings.comfy_local_port == payload["port"]),
                    "original_seed": row.payload["request"]["prompt"]["8"]["inputs"]["seed"],
                    "seed": payload["request"]["prompt"]["8"]["inputs"]["seed"],
                    "prompt": payload["request"]["prompt"]["4"]["inputs"]["text"],
                }
        if shot["references"]:
            view["prop_sha256"] = shot["references"][0]["digest"]
        if not view["job_id"]:
            view["detail_free_mb"] = PRESETS[DETAIL].gpu_mb + settings.gpu_vram_margin_mb
        return view


def motion_plan(conn, slug, packet):
    """Only one continuously bound, owned prop on a locked vertical cut is supported."""
    if packet["language"] != "ru" or packet["ratio"] != "9:16":
        return None
    account, shots, _, _ = reference_cut._context(conn, slug, packet)
    if len(shots) != 3 or len(shots[0]["references"]) != 1:
        return None
    ref = shots[0]["references"][0]
    if any(s["end_s"] - s["start_s"] != 5 or s["operation"] != "direct" or
           s["references"] != [ref] for s in shots):
        return None
    doc = daily._plan(conn, account, packet["plan_id"], packet["plan_version"])["document"]
    if not doc["character"] or doc.get("second_character"):
        return None
    plan = doc["plan"]
    moves = river_motion.route(plan["goal"], plan["shots"])
    if not moves:
        return None
    data = wan_prop.image(conn, account, ref)
    if not data:
        return None
    w, h = struct.unpack_from(">II", data, 16)
    if w*16 != h*9:
        return None
    return {"recipe": river_motion.RECIPE, "prop_sha256": ref["digest"], "moves": moves}


def _bind_motion(conn, slug, packet, shot, request, motion, profile):
    if profile != DETAIL or motion != motion_plan(conn, slug, packet):
        daily.fail("CUT_PACKET_STALE")
    river_motion.bind(request, motion["moves"][shot["number"] - 1])


def enqueue(engine, settings, slug, entry, body, *, fence=None, motion=None, sequence_id=None):
    if not settings.gpu_enabled or settings.comfy_local_port is None:
        daily.fail("COMFY_NOT_CONFIGURED", 422)
    if body["confirmed"] is not True:
        daily.fail("CUT_TAKE_PERMISSION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        if fence is not None:
            fence(conn)
        account, packet, shot, goal = _scene(engine, conn, slug, entry, body["packet_sha256"], body["scene_id"],
                                             managed=bool(settings.desktop_cycle_sha))
        ref = shot["references"][0] if shot["references"] else None
        if body.get("prop_sha256") != (ref["digest"] if ref else None):
            daily.fail("CUT_TAKE_PERMISSION_REQUIRED", 422)
        query = _query(account, entry, packet["packet_sha256"], shot["scene_id"])
        # A profile conflict cannot authorize a second submit for the same frozen scene.
        key = hash_payload([comfy_wire.STAGE, account, entry, packet["packet_sha256"], shot["scene_id"]])
        profile = body.get("profile", PROFILE)
        prefix, request = _graph(packet, shot, goal, str(uuid5(NAMESPACE_URL, key)), PRESETS[profile])
        if sequence_id:
            if not fence or ref or motion or profile != DETAIL or not settings.desktop_cycle_sha:
                daily.fail("COMFY_SHOT_UNSUPPORTED", 422)
            wan_sequence.bind(conn, slug, packet, shot, request, sequence_id, body)
        elif ref:
            wan_prop.condition(request, ref, goal)
        if motion:
            if not fence or not ref:
                daily.fail("CUT_TAKE_PERMISSION_REQUIRED", 422)
            _bind_motion(conn, slug, packet, shot, request, motion, profile)
        elif not sequence_id and conn.scalar(select(Job.id).where(
                Job.account_id == account, Job.stage == "creative.daily.episode",
                Job.payload["entry_id"].as_string() == entry,
                Job.payload["motion"]["recipe"].as_string().is_not(None)
                | Job.payload["policy"]["continuity"].as_string().is_not(None))):
            daily.fail("EPISODE_ENTRY_IN_USE")
        payload = {"account_slug": slug, "entry_id": entry, "packet_sha256": packet["packet_sha256"],
                   "scene_id": shot["scene_id"], "direction_sha256": reference_cut._direction_key(shot),
                   "account_id": account, "profile": profile, "workflow_sha256": hash_payload(request),
                   "port": settings.comfy_local_port, "prefix": prefix, "request": request,
                   "rights": body["rights"], "evidence": body["evidence"]}
        if ref:
            payload["prop_sha256"] = ref["digest"]
        if motion:
            payload["motion"] = motion
        if sequence_id:
            payload["sequence_id"] = sequence_id
        if settings.desktop_cycle_sha:
            payload["desktop_cycle_sha"] = settings.desktop_cycle_sha
        previous = conn.execute(query).one_or_none()
        if previous:
            if any(previous.payload[k] != payload[k] for k in ("rights", "evidence", "profile", "workflow_sha256")):
                daily.fail("COMFY_EXISTING_JOB")
            return _view(previous, True)
        enqueue_in(conn, JobSpec(comfy_wire.STAGE, ResourceClass.GPU, payload, idempotency_key=key, account_id=account))
        return _view(conn.execute(query).one(), True)


def _middle_payload(conn, account, packet, shot, goal, original):
    """One deterministic alternate per completed linked middle shot. Never advance the episode."""
    if (not original or original.state != "COMPLETED" or not original.payload.get("sequence_id")
            or original.payload["profile"] != DETAIL or not original.payload.get("desktop_cycle_sha")):
        daily.fail("COMFY_RETAKE_UNAVAILABLE")
    p = original.payload
    sources = wan_sequence.middle_sources(conn, account, packet, shot, p["sequence_id"], original.id)
    base = [comfy_wire.STAGE, account, packet["entry_id"], packet["packet_sha256"], shot["scene_id"]]
    original_prefix, graph = _graph(packet, shot, goal, str(uuid5(NAMESPACE_URL, hash_payload(base))), PRESETS[DETAIL])
    wan_sequence.bind(conn, packet["account_slug"], packet, shot, graph, p["sequence_id"], p)
    if (p["prefix"] != original_prefix or graph != p["request"] or hash_payload(graph) != p["workflow_sha256"]
            or p["direction_sha256"] != reference_cut._direction_key(shot)
            or p["account_id"] != account or p["account_slug"] != packet["account_slug"]):
        daily.fail("CUT_PACKET_STALE")
    key = hash_payload([*base, wan_sequence.MIDDLE_RETAKE, sources, p["workflow_sha256"], p["desktop_cycle_sha"]])
    prompt_id = str(uuid5(NAMESPACE_URL, key))
    prefix = original_prefix.removesuffix(graph["prompt_id"]) + prompt_id
    graph["prompt_id"] = prompt_id
    graph["prompt"]["11"]["inputs"]["filename_prefix"] = "factory/" + prefix
    wan_sequence.bridge(graph, sources)
    return {**p, "retake_of": original.id, "prefix": prefix, "request": graph,
            "workflow_sha256": hash_payload(graph)}, key


def retake(engine, settings, slug, entry, body):
    if not settings.gpu_enabled or not settings.desktop_cycle_sha or not settings.comfy_local_port:
        daily.fail("COMFY_NOT_CONFIGURED", 422)
    if body["confirmed"] is not True:
        daily.fail("CUT_TAKE_PERMISSION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        digest, scene = body["packet_sha256"], body["scene_id"]
        account, packet, shot, goal = _scene(engine, conn, slug, entry, digest, scene, managed=True)
        original = conn.execute(_query(account, entry, digest, scene)).one_or_none()
        payload, key = _middle_payload(conn, account, packet, shot, goal, original)
        if (key != body["offer"] or payload["desktop_cycle_sha"] != settings.desktop_cycle_sha
                or payload["port"] != settings.comfy_local_port):
            daily.fail("CUT_PACKET_STALE")
        query = _query(account, entry, digest, scene, retake_of=original.id)
        previous = conn.execute(query).one_or_none()
        if previous:
            if previous.payload != payload:
                daily.fail("COMFY_EXISTING_JOB")
            return _view(previous, True)
        enqueue_in(conn, JobSpec(comfy_wire.STAGE, ResourceClass.GPU, payload, idempotency_key=key, account_id=account))
        return _view(conn.execute(query).one(), True)


def _validated(ctx, conn):
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    account, packet, shot, goal = _scene(ctx.engine, conn, p["account_slug"], p["entry_id"], p["packet_sha256"],
                                         p["scene_id"], managed=bool(ctx.settings.desktop_cycle_sha))
    preset = PRESETS.get(p["profile"])
    dimensions = p["request"]["prompt"]["6"]["inputs"]
    if (not preset or (dimensions["width"], dimensions["height"]) != (preset.width, preset.height)
            or account != p["account_id"] or reference_cut._direction_key(shot) != p["direction_sha256"]
            or hash_payload(p["request"]) != p["workflow_sha256"]):
        daily.fail("CUT_PACKET_STALE")
    ref = shot["references"][0] if shot["references"] else None
    if p.get("prop_sha256") != (ref["digest"] if ref else None):
        daily.fail("CUT_PACKET_STALE")
    if "retake_of" in p:
        original = conn.execute(_query(account, p["entry_id"], p["packet_sha256"], p["scene_id"])).one_or_none()
        expected, _ = _middle_payload(conn, account, packet, shot, goal, original)
        if expected != p:
            daily.fail("CUT_PACKET_STALE")
    elif ref or p.get("sequence_id"):
        key = hash_payload([comfy_wire.STAGE, account, p["entry_id"], packet["packet_sha256"], shot["scene_id"]])
        prefix, expected = _graph(packet, shot, goal, str(uuid5(NAMESPACE_URL, key)), preset)
        if p.get("sequence_id"):
            if not p.get("desktop_cycle_sha") or p["profile"] != DETAIL:
                daily.fail("CUT_PACKET_STALE")
            wan_sequence.bind(conn, p["account_slug"], packet, shot, expected, p["sequence_id"], p)
        else:
            wan_prop.condition(expected, ref, goal)
        if p.get("motion"):
            _bind_motion(conn, p["account_slug"], packet, shot, expected, p["motion"], p["profile"])
        if p["prefix"] != prefix or hash_payload(expected) != p["workflow_sha256"]:
            daily.fail("CUT_PACKET_STALE")
    return packet, shot


def _save(ctx, phase, **extra):
    with write_transaction(ctx.engine) as conn:
        daily._fenced(conn, ctx.lease)
        if ctx.payload.get("sequence_id") and "frame_hashes" not in extra:
            previous = conn.scalar(select(Job.result).where(Job.id == ctx.lease.job_id))
            extra["frame_hashes"] = previous["frame_hashes"]
        if ctx.payload.get("motion") and "guide_sha256" not in extra:
            previous = conn.scalar(select(Job.result).where(Job.id == ctx.lease.job_id))
            extra["guide_sha256"] = previous["guide_sha256"]
        conn.execute(_jobs.update().where(_jobs.c.id == ctx.lease.job_id).values(result={"phase": phase, **extra}))


def _observe(ctx, service, prompt, prefix, saved):
    if saved.get("filename"):
        yield saved["filename"]
        return
    end = monotonic() + (600 if ctx.payload.get("motion") or ctx.payload.get("sequence_id") else OBSERVE_SECONDS)
    absent = 0
    phase = saved.get("phase")
    shot = ctx.payload["request"]["extra_data"]["factory_shot"]
    while monotonic() < end:
        ctx.check_cancelled()
        ctx.report_progress(deadline_in_s=55)
        history = service.history(prompt)
        current = "OUTCOME_UNKNOWN"
        if history is None:
            queue = service.queue_records()
            for key, state in (("queue_pending", "QUEUED_REMOTE"), ("queue_running", "RUNNING_REMOTE")):
                records = [record for record in queue[key] if record[1] == prompt]
                if any(not comfy_wire.matching_shot(record, prompt, shot) for record in records):
                    raise PermanentJobError("COMFY_OUTPUT_IDENTITY_CHANGED")
                if records:
                    current = state
            if current == "OUTCOME_UNKNOWN":
                # The prompt can finish after the initial history check and leave the queue.
                history = service.history(prompt)
        if history is not None:
            if (not isinstance(history, dict) or not isinstance(history.get("status"), dict)
                    or not comfy_wire.matching_shot(history.get("prompt"), prompt, shot)):
                raise PermanentJobError("COMFY_OUTPUT_IDENTITY_CHANGED")
            status = history["status"]
            if status.get("status_str") != "success" or status.get("completed") is not True:
                _save(ctx, "GENERATION_FAILED")
                raise PermanentJobError("COMFY_GENERATION_FAILED")
            outputs = history.get("outputs")
            node = outputs.get("11") if isinstance(outputs, dict) else None
            output = node.get("images") if isinstance(node, dict) else None
            if (not isinstance(output, list) or len(output) != 1 or not isinstance(output[0], dict)
                    or output[0].get("type") != "output" or output[0].get("subfolder") != "factory"
                    or not isinstance(output[0].get("filename"), str)):
                raise PermanentJobError("COMFY_OUTPUT_IDENTITY_CHANGED")
            yield output[0]["filename"]
            return
        if current != phase:
            _save(ctx, current)
            phase = current
        if current == "OUTCOME_UNKNOWN":
            # ComfyUI's history is volatile. SaveVideo under a new UUID starts at counter one.
            yield prefix + "_00001_.mp4"
            absent += 1
            if absent == 5:
                break
        else:
            absent = 0
        ctx.wait(3)
    raise ResourceUnavailable("COMFY_AWAITING_EVIDENCE", retry_after_s=30)


def _verify_video(ctx, data):
    if len(data) < 16 or data[4:8] != b"ftyp":
        raise PermanentJobError("COMFY_OUTPUT_INVALID")
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        raise ResourceUnavailable("COMFY_MEDIA_TOOLS_REQUIRED")
    preset = PRESETS[ctx.payload["profile"]]
    path = ctx.attempt_dir / "take.mp4"
    path.write_bytes(data)
    ctx.report_progress(deadline_in_s=55)
    try:
        probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-f", "mov", "-protocol_whitelist", "file",
                          "-enable_drefs", "0", "-max_pixels", str(preset.decode_pixels), "-count_frames",
                          "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate,duration,nb_read_frames",
                          "-of", "json", str(path)], timeout=25, cancel=ctx.cancel)
    finally:
        path.unlink(missing_ok=True)
    ctx.check_cancelled()
    expected = {"codec_type": "video", "codec_name": "h264", "width": preset.width, "height": preset.height,
                "avg_frame_rate": "5/1", "duration": "5.000000", "nb_read_frames": "25"}
    if not probe.ok or probe.stderr or json.loads(probe.stdout).get("streams") != [expected]:
        raise PermanentJobError("COMFY_OUTPUT_INVALID")


def _attach(ctx, data, filename):
    ctx.check_cancelled()
    p = ctx.payload
    digest = sha256_hex(data)
    with write_transaction(ctx.engine) as conn:
        packet, shot = _validated(ctx, conn)
        blob = CreativeReference.__table__
        if not conn.scalar(select(blob.c.digest).where(blob.c.account_id == p["account_id"], blob.c.digest == digest)):
            conn.execute(blob.insert().values(account_id=p["account_id"], digest=digest, data=data, media_type="video/mp4"))
        grant = {k: p[k] for k in ("packet_sha256", "scene_id", "direction_sha256", "rights", "evidence")}
        if shot["references"]:
            grant["local_prop"] = shot["references"][0]
        if p.get("sequence_id"):
            sequence = p["request"]["extra_data"]["factory_shot"]["sequence"]
            grant["source_grants"] = [s["grant"] for s in sequence["sources"]]
            if p.get("retake_of"):
                grant["retake_of_sha256"] = sequence["sources"][-1]["digest"]
        attached = returned_take.attach(conn, p["account_id"], packet["packet_sha256"],
            {**shot, "direction_sha256": p["direction_sha256"]},
            {**grant, "digest": digest, "provider": PRESETS[p["profile"]].label, "fictional_visual_only": True,
             "workflow_sha256": p["workflow_sha256"], "provider_job_id": p["request"]["prompt_id"], "profile": p["profile"]})
        receipt = {"phase": "ATTACHED", **attached, "filename": filename, "workflow_sha256": p["workflow_sha256"]}
        if p.get("motion"):
            previous = conn.scalar(select(Job.result).where(Job.id == ctx.lease.job_id))
            receipt["guide_sha256"] = previous["guide_sha256"]
        if p.get("sequence_id"):
            receipt["frame_hashes"] = conn.scalar(select(Job.result).where(Job.id == ctx.lease.job_id))["frame_hashes"]
        conn.execute(_jobs.update().where(_jobs.c.id == ctx.lease.job_id).values(result=receipt))
    return receipt


@register(comfy_wire.STAGE)
def run(ctx):
    p = ctx.payload
    with ctx.engine.connect() as conn:
        _, shot = _validated(ctx, conn)
        saved = conn.scalar(select(_jobs.c.result).where(_jobs.c.id == ctx.lease.job_id)) or {}
    if saved.get("phase") == "ATTACHED":
        return saved
    if (not ctx.settings.gpu_enabled or p["port"] != ctx.settings.comfy_local_port
            or p.get("desktop_cycle_sha") != ctx.settings.desktop_cycle_sha):
        raise ResourceUnavailable("COMFY_CONFIGURATION_CHANGED")
    if saved.get("phase") in {"GENERATION_FAILED", "REJECTED"}:
        raise PermanentJobError("COMFY_PROMPT_REJECTED" if saved["phase"] == "REJECTED" else "COMFY_GENERATION_FAILED")
    prompt, prefix = p["request"]["prompt_id"], p["prefix"]
    try:
        required = 0 if saved else PRESETS[p["profile"]].gpu_mb + ctx.settings.gpu_vram_margin_mb
        with ctx.gpu(vram_timeout_s=5) as lock, managed_wan.session(ctx, lock, required) as service:
            prop_data = None
            if shot["references"] and not saved:
                with ctx.engine.connect() as conn:
                    _, current = _validated(ctx, conn)
                    prop_data = wan_prop.image(conn, p["account_id"], current["references"][0])
                    if prop_data is None:
                        daily.fail("CUT_PACKET_STALE")
            if p.get("sequence_id"):
                frames = p["request"]["extra_data"]["factory_shot"]["sequence"].get("frames", [])
                inputs = wan_sequence.stage(ctx, [] if saved else frames)
            else:
                inputs = wan_prop.stage(ctx, prop_data)
            with inputs as guide:
                data, name = _generate(ctx, service, prompt, prefix, saved, guide)
        _verify_video(ctx, data)
        return _attach(ctx, data, name)
    except comfy_wire.Unavailable:
        raise ResourceUnavailable("COMFY_SERVICE_UNAVAILABLE") from None


def _generate(ctx, service, prompt, prefix, saved, guide=None):
    p = ctx.payload
    if not saved:
        if any(service.queue().values()):
            raise ResourceUnavailable("COMFY_SERVICE_BUSY")
        ctx.check_cancelled()
        # Commit intent before the only POST. A crash here is ambiguous even if zero bytes were sent.
        if p.get("sequence_id"):
            with ctx.engine.connect() as conn:
                _validated(ctx, conn)
            _save(ctx, "SUBMITTING", frame_hashes=guide or [])
        elif p.get("motion"):
            if not guide:
                raise PermanentJobError("COMFY_MOTION_SUBJECT")
            with ctx.engine.connect() as conn:
                _validated(ctx, conn)
            _save(ctx, "SUBMITTING", guide_sha256=guide)
        else:
            _save(ctx, "SUBMITTING")
        try:
            if service.json("POST", "/prompt", json=p["request"]).get("prompt_id") == prompt:
                _save(ctx, "ACCEPTED")
        except comfy_wire.Rejected:
            _save(ctx, "REJECTED")
            raise PermanentJobError("COMFY_PROMPT_REJECTED") from None
        except comfy_wire.Unavailable:
            pass
    for filename in _observe(ctx, service, prompt, prefix, saved):
        # Never recover another prompt or an arbitrary path reported by the provider.
        try:
            data = service.video(filename, prefix)
        except ValueError as exc:
            raise PermanentJobError(str(exc)) from None
        if data is not None:
            _save(ctx, "VERIFYING", filename=filename)
            break
    else:
        raise ResourceUnavailable("COMFY_AWAITING_OUTPUT")
    return data, filename
