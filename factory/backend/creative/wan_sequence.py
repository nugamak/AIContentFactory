"""Condition sequential local Wan shots using this episode's own, verified output."""

import re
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


def appearance_spec(description, policy, *, version="wan-appearance/3"):
    """An author-supplied visual noun phrase for one smooth episode only."""
    if (version not in ("wan-appearance/2", "wan-appearance/3")
            or policy.get("continuity") != local_script.SMOOTH or not isinstance(description, str)
            or not 1 <= len(description) <= 120 or len(description.split()) > 12
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '-]*(?:, [A-Za-z0-9][A-Za-z0-9 '-]*)*", description)
            or not re.search("[A-Za-z]", description) or description != " ".join(description.split())):
        daily.fail("EPISODE_APPEARANCE_INVALID", 422)
    return {"version": version, "description": description}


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
    if (shot["references"] or len(shots) != 3 or saved.get("continuity") not in local_script.LINKED_POLICIES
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
    if "writer_seed" in saved and saved["writer_seed"] != proposal["provenance"]["seed"]:
        daily.fail("SCRIPT_RESULT_CHANGED")
    info = {"version": saved["continuity"], "episode": episode, "script": proposal["proposal_sha256"],
            "sources": sources}
    fixed = parent.payload.get("appearance")
    if fixed is not None:
        if not isinstance(fixed, dict) or fixed != appearance_spec(
                fixed.get("description"), saved, version=fixed.get("version")):
            daily.fail("EPISODE_APPEARANCE_INVALID", 422)
        info["appearance"] = fixed
        # The writer's subject may include a different action. Keep its three
        # cues and setting, never edit the sealed writer result or the ShotPlan.
        visual = {**visual, "subject": fixed["description"]}
    request["extra_data"]["factory_shot"]["sequence"] = info
    graph = request["prompt"]
    graph["4"]["inputs"]["text"] = (
        f"{visual['subject']}. {visual['cues'][index]}. {visual['setting']}. "
        "Cinematic animation, natural continuous movement, one clear subject in frame, detailed lighting.")
    graph["5"]["inputs"]["text"] = (
        "text, captions, logos, people, cuts, flicker, duplicate subjects, still frame, distortion, morphing")
    if not sources:
        if fixed:
            walk = _walking_opening(visual) if fixed["version"] == "wan-appearance/3" else None
            graph["4"]["inputs"]["text"] = walk or _action_prompt(visual, index, action_first=True)
        return
    # Hold the subject from the first shot and continue from the last visible frame.
    # VACE downsamples the time mask. Two leading samples cover its first latent.
    # The node pads the remaining 23 frames with a full generation mask.
    stable = info["version"] in local_script.SEEDED_POLICIES
    moving = info["version"] in local_script.MOVING_POLICIES and index == 2
    # Use a later identity sample to include subjects still entering the first
    # shot. The legacy graph and both of its frame addresses are immutable.
    appearance = 21 if stable else 12
    direction = _vertical_travel(proposal["visual"]["subject"], visual["cues"][index]) if moving else 0
    if moving and not direction:
        appearance = 18
    info["frames"] = [{"digest": sources[0]["digest"], "index": appearance},
                      {"digest": sources[-1]["digest"], "index": 24}]
    for node, frame in zip(("12", "14"), info["frames"], strict=True):
        graph[node] = {"class_type": "LoadImage", "inputs": {"image": hash_payload(frame) + ".png"}}
    graph["13"] = {"class_type": "TrimVideoLatent", "inputs": {"samples": ["8", 0], "trim_amount": ["6", 3]}}
    graph["9"]["inputs"]["samples"] = ["13", 0]
    graph["15"] = {"class_type": "RepeatImageBatch", "inputs": {"image": ["14", 0], "amount": 2}}
    graph["16"] = {"class_type": "EmptyImage", "inputs": {"width": 288, "height": 512, "batch_size": 2, "color": 0}}
    graph["17"] = {"class_type": "ImageToMask", "inputs": {"image": ["16", 0], "channel": "red"}}
    graph["6"]["inputs"].update(reference_image=["12", 0], control_video=["15", 0], control_masks=["17", 0])

    if moving:
        _finish_motion(graph, visual, index, direction, fixed=fixed is not None)
    elif stable:
        _steady(graph, visual, index)
    if fixed and re.search(r"\b(?:spots|spotted)\b", fixed["description"], re.I):
        negative = graph["5"]["inputs"]
        negative["text"] = ", ".join(word for word in negative["text"].split(", ") if word != "spots")


def _vertical_travel(subject: str, cue: str) -> int:
    """Recognize a narrow subset of English motion cues. Ambiguity leaves Wan free."""
    cue = cue.casefold()
    if re.search(r"\b(?:camera|shot|view|pan|tilt|zoom|not|never|no|without|stops?|avoids?)\b|n't\b", cue):
        return 0
    travel = list(re.finditer(
        r"\b(?:ascend(?:s|ing)?|ris(?:e|es|ing)|descend(?:s|ing)?|"
        r"(?:moves?|drifts?|floats?) (?:up|down)wards?)\b", cue))
    if len(travel) != 1:
        return 0
    action = travel[0]
    # Require the actor of the first action to be named in the shared
    # description. A camera tilt or lowering a paw is not whole-object travel.
    actor = re.fullmatch(r"(?:[a-z-]+ )*?([a-z-]+) (?:[a-z-]+ly )?", cue[:action.start()])
    if not actor or actor[1] not in re.findall("[a-z-]+", subject.casefold()):
        return 0
    return 1 if action[0].startswith("descend") or "downward" in action[0] else -1


def _walking_opening(visual):
    """Make an explicit walking cue observable without inventing steps for holds or turns."""
    cue = visual["cues"][0].rstrip(". ")
    match = re.fullmatch(
        r"(?:[a-z-]+ ){0,3}([a-z-]+) walks(?: (?:steadily|slowly|briskly|calmly))? "
        r"(?:along|across|through) (?:[a-z-]+ ){0,3}(?:path|trail|road|bridge|street|field|meadow)",
        cue.casefold())
    if not match or match[1] not in re.findall("[a-z-]+", visual["subject"].casefold()):
        return None
    if re.search(r"\b(?:no|never|not|stop|stops|without|camera|view|toward|left|right|backwards|pan|zoom)\b", cue, re.I):
        return None
    return (
        f"{cue}. Wide side view. The {match[1]} walks across the frame from one side to the other, "
        f"taking several clear alternating steps. {visual['subject']}. {visual['setting']}. "
        "One continuous shot, locked camera, natural walking gait, steady forward progress.")


def _action_prompt(visual, index, *, action_first, fixed=True):
    # A portrait-first opening held the actor in place even with an explicit walk cue.
    subject = visual["subject"]
    if not fixed:
        subject = subject.partition(",")[0].strip() or subject
    cue = visual["cues"][index].rstrip(". ")
    action = f"{cue}. {subject}" if action_first else f"{subject}. {cue}"
    return (
        f"{action}. {visual['setting']}. "
        "One fluid action. Full body in frame, moving naturally, fixed camera, consistent lighting and colors.")


def _finish_motion(graph, visual, index, direction, *, fixed=False):
    """Free the final movement after the middle shot has stabilized the subject."""
    graph["4"]["inputs"]["text"] = _action_prompt(visual, index, action_first=bool(direction) or fixed, fixed=fixed)
    graph["5"]["inputs"]["text"] = (
        "morphing, stretching, growing, shrinking, discoloration, spots, smears, "
        "new objects, duplication, distortion, jump cut, zoom, flicker, still image, text, logo, people")
    graph["6"]["inputs"]["strength"] = 1.08
    if direction:
        # A feathered centre patch supplies a single possible destination
        # to VACE. No transformation is applied to any decoded output frame.
        graph["25"] = {"class_type": "ImageCrop", "inputs": {
            "image": ["14", 0], "width": 192, "height": 288, "x": 48, "y": 64}}
        _motion_mask(graph, direction)
        graph["28"] = {"class_type": "ImageCompositeMasked", "inputs": {
            "destination": ["14", 0], "source": ["25", 0], "x": 48, "y": 64 + 48 * direction,
            "resize_source": False, "mask": ["27", 0]}}
        graph["29"] = {"class_type": "RepeatImageBatch", "inputs": {"image": ["28", 0], "amount": 2}}
        _closing_hint(graph, end="29", level=64, strength=1.04)


def _motion_mask(graph, direction):
    """Keep the neutral background from following a colourful subject."""
    def node(key, kind, **inputs):
        graph[str(key)] = {"class_type": kind, "inputs": inputs}

    def combine(key, a, b, operation="add"):
        node(key, "MaskComposite", destination=[str(a), 0], source=[str(b), 0],
             x=0, y=0, operation=operation)

    # Comfy clamps subtraction at zero. The sum of the three positive
    # cyclic differences is max(R, G, B) - min(R, G, B), regardless of hue.
    for key, channel in enumerate(("red", "green", "blue"), 30):
        node(key, "ImageToMask", image=["14", 0], channel=channel)
    combine(33, 30, 31, "subtract")
    combine(34, 31, 32, "subtract")
    combine(35, 32, 30, "subtract")
    combine(36, 33, 34)
    combine(37, 36, 35)
    node(38, "ThresholdMask", mask=["37", 0], value=0.34)
    node(39, "GrowMask", mask=["38", 0], expand=3, tapered_corners=True)
    node(40, "CropMask", mask=["39", 0], x=48, y=64, width=192, height=288)

    # Give the old position a soft fill, but limit the leading edge of
    # the hint to colour detail. The camera and output frames are untouched.
    node(43, "SolidMask", value=1.0, width=192, height=208)
    node(44, "FeatherMask", mask=["43", 0], left=0, right=0,
         top=32 if direction < 0 else 0, bottom=32 if direction > 0 else 0)
    node(42, "MaskComposite", destination=["40", 0], source=["44", 0],
         x=0, y=80 if direction < 0 else 0, operation="add")
    node(27, "FeatherMask", mask=["42", 0], left=16, right=16, top=32, bottom=24)


def _steady(graph, visual, index):
    """Condition the two continuation shots using only previously verified media."""
    if index == 2:
        # The final take need not rejoin the opening pose. Keep its start
        # and reference, let the last cue finish the action. The subject
        # often includes earlier motion after a comma.
        subject = visual["subject"].partition(",")[0].strip() or visual["subject"]
        graph["4"]["inputs"]["text"] = (
            f"{subject}. {visual['cues'][index]} {visual['setting']}. "
            "Continuous natural motion. The same subject retains its shape, proportions and colors. "
            "Fixed camera, steady light, detailed animation.")
        graph["5"]["inputs"]["text"] = (
            "text, captions, logos, people, cuts, flicker, duplicate subjects, still frame, distortion, "
            "morphing, stretching, zoom, stains")
        graph["6"]["inputs"]["strength"] = 1.04
        return

    graph["4"]["inputs"]["text"] = (
        f"{visual['subject']}. {visual['cues'][index]} {visual['setting']}. "
        "One continuous shot. The exact same subject keeps its original shape, colors, size and proportions. "
        "Visible natural motion, fixed camera, consistent lighting.")
    graph["5"]["inputs"]["text"] = (
        "morphing, stretching, growing, shrinking, discoloration, spots, smears, "
        "new objects, duplication, distortion, jump cut, zoom, flicker, still image, text, logo, people")

    # A full-strength repeat of the opening pose at the end can freeze motion.
    # Give VACE a weak appearance cue there, with an open middle. All 25 output
    # frames are generated, including both boundaries.
    _closing_hint(graph, end="15", level=224, strength=1.0)


def _closing_hint(graph, *, end, level, strength):
    """Two endpoint samples separated by 21 fully generated frames."""
    def solid(count, level):
        return {"class_type": "EmptyImage",
                "inputs": {"width": 288, "height": 512, "batch_size": count, "color": level * 0x010101}}

    def batch(first, second):
        return {"class_type": "ImageBatch", "inputs": {"image1": [first, 0], "image2": [second, 0]}}

    graph["18"] = solid(21, 128)
    graph["19"] = solid(21, 255)
    graph["20"] = solid(2, level)
    graph["21"] = batch("15", "18")
    graph["22"] = batch("21", end)
    graph["23"] = batch("16", "19")
    graph["24"] = batch("23", "20")
    graph["17"]["inputs"]["image"] = ["24", 0]
    graph["6"]["inputs"].update(control_video=["22", 0], strength=strength)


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
