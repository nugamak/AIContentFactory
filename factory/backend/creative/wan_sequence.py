"""Condition sequential local Wan shots using this episode's own, verified output."""

from contextlib import contextmanager, ExitStack

from sqlalchemy import select

from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative import local_script, reference_cut, returned_take
from factory.backend.creative.models import CreativeReference
from factory.backend.database.models import Job
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import JobState
from factory.backend.services import social_daily as daily
from factory.backend.workers.context import ResourceUnavailable


def _job(conn, account, entry, job, stage, *, completed=True):
    row = conn.execute(select(Job.payload, Job.state, Job.result).where(
        Job.account_id == account, Job.id == job, Job.stage == stage,
        Job.payload["entry_id"].as_string() == entry)).one_or_none()
    if not row or not row.result or (completed and row.state != JobState.COMPLETED):
        daily.fail("EPISODE_CHILD_CHANGED")
    return row


def _sources(conn, account, packet, parent, shots):
    if not shots:
        return []
    active = returned_take.eligible(conn, account, packet["packet_sha256"])
    sources = []
    for prior in shots:
        scene = prior["scene_id"]
        job = parent.result["scenes"].get(scene)
        row = _job(conn, account, packet["entry_id"], job, comfy_wire.STAGE)
        result = row.result
        digest = result["digest"]
        grant, identity = active.get((scene, digest), ({}, None))
        if (not identity or result.get("phase") != "ATTACHED" or result.get("scene_id") != scene
                or result.get("grant_sha256") != identity
                or grant["direction_sha256"] != reference_cut._direction_key(prior)
                or grant.get("workflow_sha256") != row.payload["workflow_sha256"]
                or grant.get("source_grants", []) != [s["grant"] for s in sources]):
            daily.fail("EPISODE_SOURCE_CHANGED")
        sources.append({"job": job, "scene": scene, "digest": digest, "grant": identity})
    return sources


def bind(conn, slug, packet, shot, request, episode, policy):
    """Derive the graph from the committed, account-scoped script and predecessor grants."""
    account, shots, _, _ = reference_cut._context(conn, slug, packet)
    entry = packet["entry_id"]
    parent = _job(conn, account, entry, episode, "creative.daily.episode", completed=False)
    saved = parent.payload["policy"]
    if (shot["references"] or len(shots) != 3 or saved.get("continuity") != local_script.LINKED
            or saved["wan_profile"] != policy["profile"] or saved["rights"] != policy["rights"]
            or saved["evidence"] != policy["evidence"]
            or parent.result["plan_sha256"] != packet["plan_sha256"]
            or parent.result["plan_id"] != packet["plan_id"]):
        daily.fail("CUT_PACKET_STALE")
    script = _job(conn, account, entry, parent.result["script_job"], "creative.daily.script")
    proposal = script.result
    if (proposal.get("continuity") != local_script.LINKED or proposal.get("topic") != parent.payload["brief"]["topic"]
            or proposal["proposal_sha256"] != parent.result["script_sha256"]
            or proposal["proposal_sha256"] != hash_payload({k: v for k, v in proposal.items() if k != "proposal_sha256"})
            or proposal["shots"] != [{k: s[k] for k in ("scene", "action", "dialogue")} for s in packet["shots"]]):
        daily.fail("SCRIPT_RESULT_CHANGED")
    visual = local_script.validate_visual(proposal["visual"])
    index = shot["number"] - 1
    sources = _sources(conn, account, packet, parent, shots[:index])
    info = {"version": local_script.LINKED, "episode": episode, "script": proposal["proposal_sha256"],
            "sources": sources}
    request["extra_data"]["factory_shot"]["sequence"] = info
    graph = request["prompt"]
    graph["4"]["inputs"]["text"] = (
        f"{visual['subject']}. {visual['cues'][index]}. {visual['setting']}. "
        "Cinematic animation, natural continuous movement, one clear subject in frame, detailed lighting.")
    graph["5"]["inputs"]["text"] = (
        "text, captions, logos, people, cuts, flicker, duplicate subjects, still frame, distortion, morphing")
    if not sources:
        return
    # Hold the subject from the first shot and continue from the last visible frame.
    # VACE downsamples the time mask. Two leading samples cover its first latent.
    # The node pads the remaining 23 frames with a full generation mask.
    info["frames"] = [{"digest": sources[0]["digest"], "index": 12},
                      {"digest": sources[-1]["digest"], "index": 24}]
    for node, frame in zip(("12", "14"), info["frames"], strict=True):
        graph[node] = {"class_type": "LoadImage", "inputs": {"image": hash_payload(frame) + ".png"}}
    graph["13"] = {"class_type": "TrimVideoLatent", "inputs": {"samples": ["8", 0], "trim_amount": ["6", 3]}}
    graph["9"]["inputs"]["samples"] = ["13", 0]
    graph["15"] = {"class_type": "RepeatImageBatch", "inputs": {"image": ["14", 0], "amount": 2}}
    graph["16"] = {"class_type": "EmptyImage", "inputs": {"width": 288, "height": 512, "batch_size": 2, "color": 0}}
    graph["17"] = {"class_type": "ImageToMask", "inputs": {"image": ["16", 0], "channel": "red"}}
    graph["6"]["inputs"].update(reference_image=["12", 0], control_video=["15", 0], control_masks=["17", 0])


@contextmanager
def stage(ctx, frames):
    """Only materialize frame inputs in the managed server's current attempt."""
    if not frames:
        yield None
        return
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not tools:
        raise ResourceUnavailable("COMFY_MEDIA_TOOLS_REQUIRED")
    workspace = ctx.attempt_dir / "wan" / "input"
    workspace.mkdir(parents=True, exist_ok=True)
    hashes = []
    with ExitStack() as stack:
        for frame in frames:
            ctx.check_cancelled()
            digest = frame["digest"]
            with ctx.engine.connect() as conn:
                data = conn.scalar(select(CreativeReference.data).where(
                    CreativeReference.account_id == ctx.payload["account_id"],
                    CreativeReference.digest == digest, CreativeReference.media_type == "video/mp4"))
            if not data or len(data) > 4 * 1024 * 1024 or sha256_hex(data) != digest:
                daily.fail("EPISODE_SOURCE_CHANGED")
            path = workspace / (hash_payload(frame) + ".png")
            src = ctx.attempt_dir / (hash_payload(frame) + ".mp4")
            with src.open("xb") as file:
                stack.callback(src.unlink, missing_ok=True)
                file.write(data)
            with path.open("xb"):
                stack.callback(path.unlink, missing_ok=True)
            result = ffmpeg.run(tools.ffmpeg, [
                "-nostdin", "-v", "error", "-f", "mov", "-protocol_whitelist", "file",
                "-enable_drefs", "0", "-max_pixels", str(320 * 512), "-threads", "1", "-i", str(src),
                "-vf", f"select=eq(n\\,{frame['index']})", "-frames:v", "1", "-pix_fmt", "rgb24",
                "-f", "image2", "-update", "1", "-y", str(path)], timeout=15, cancel=ctx.cancel)
            ctx.check_cancelled()
            if not result.ok or result.stderr or not 0 < path.stat().st_size <= 1024 * 1024:
                raise PermanentJobError("COMFY_SEQUENCE_FRAME_INVALID")
            hashes.append(sha256_hex(path.read_bytes()))
        yield hashes
