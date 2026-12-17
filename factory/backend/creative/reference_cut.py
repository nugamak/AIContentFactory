"""Render a local offline cut from operator-selected, account-owned Creative Library references."""
from __future__ import annotations

import json
import tempfile
import textwrap
import wave
from time import perf_counter
from io import BytesIO
from pathlib import Path

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.creative import returned_take
from factory.backend.creative.still_camera import push_in_filter
from factory.backend.database.base import write_transaction
from factory.backend.review import captions, master
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily


def refuse(code):
    raise ReviewError(code, code)


FORMATS = {"image/png": ("png", "image2"), "image/jpeg": ("jpg", "image2"), "video/mp4": ("mp4", "mov")}
SIZES = {"480p": (854, 480), "720p": (1280, 720), "1080p": (1920, 1080)}
DAILY_FPS = 24
SMOOTH_CADENCE = "wan-5-to-24/1"
BANNER_MOTION = "slide-fade-v1"
BANNER_COLOR_RECIPE = "review-sdr-v1"
PNG_COLOR_RECIPE = "png-bt709/1"


def png_bt709_size(size):
    return master.source_color({"width": size[0], "height": size[1]}).matrix == "bt709"


def _context(conn, slug, packet):
    account = social_daily._account(conn, slug)
    entry = social_daily._entry(conn, account, packet["entry_id"])
    frozen = social_daily._plan(conn, account, entry["plan_id"], entry["plan_version"])
    doc = frozen["document"]
    if (entry["plan_sha256"] != frozen["sha256"] or packet["plan_sha256"] != frozen["sha256"]
            or packet["brief_key"] != entry["brief"]["key"]):
        refuse("CUT_PACKET_STALE")
    if doc["duration_s"] != 15:
        refuse("CUT_ONE_REFERENCE_PER_SHOT_REQUIRED")
    if doc["plan"]["resolution"] not in SIZES or doc["plan"]["ratio"] not in {"16:9", "9:16", "1:1"}:
        refuse("CUT_FIXED_480_720_OR_1080_FORMAT_REQUIRED")
    width, height = SIZES[doc["plan"]["resolution"]]
    if doc["plan"]["ratio"] == "9:16":
        width, height = height, width
    elif doc["plan"]["ratio"] == "1:1":
        width = height
    cast = {actor["id"]: actor for actor in (doc["character"], doc.get("second_character")) if actor}
    current = {}
    for key, actor in cast.items():
        latest = conn.scalar(select(CreativeVersion.payload).where(
            CreativeVersion.account_id == account, CreativeVersion.kind == "character",
            CreativeVersion.document_id == key).order_by(CreativeVersion.version.desc()).limit(1))
        # The product's consent form grants local planning only.
        if latest is None or actor["payload"]["person"] != "fictional" or latest["person"] != "fictional":
            refuse("CUT_FICTIONAL_CAST_REQUIRED")
        current[key] = latest
    shots = [{**shot, "scene_id": authored.get("scene_id") or
              f"legacy:{entry['plan_id']}:{entry['plan_version']}:{shot['number']}"}
             for authored, shot in zip(doc["plan"]["shots"], doc["shots"], strict=True)]
    return account, shots, (width, height), current


def _eligible(ref, current):
    key = ref["character_id"]
    stored = {k: v for k, v in ref.items() if k not in ("character_id", "character_version")}
    return (ref["media"] in ("image", "video") and stored in current[key]["references"]
            and ref["rights"] in ("OWN", "LICENSED") and bool(ref["evidence"].strip())
            and not ref.get("depicts_real_person") and not ref.get("exclusions"))


def selection_options(conn, slug, packet):
    """Return only unambiguous, currently eligible visual choices for each frozen shot."""
    choices, _ = selection_options_with_dimensions(conn, slug, packet)
    return choices


def selection_options_with_dimensions(conn, slug, packet):
    account, shots, size, current = _context(conn, slug, packet)
    digests = {r["digest"] for shot in shots for r in shot["references"]}
    available = set(conn.scalars(select(CreativeReference.digest).where(
        CreativeReference.account_id == account, CreativeReference.digest.in_(digests),
        CreativeReference.media_type.in_(FORMATS))))
    choices = []
    imported = returned_take.eligible(conn, account, packet["packet_sha256"])
    for shot in shots:
        refs = shot["references"]
        options = [{k: ref[k] for k in ("digest", "role", "media")} for ref in refs
                   if ref["digest"] in available and _eligible(ref, current)
                   and sum(r["digest"] == ref["digest"] for r in refs) == 1]
        options.extend({"digest": digest, "role": "returned_take", "media": "video", "provider": grant["provider"],
                        "grant_sha256": identity}
                       for (scene, digest), (grant, identity) in imported.items() if scene == shot["scene_id"])
        choices.append({"number": shot["number"], "scene_id": shot["scene_id"], "prompt": shot["prompt"],
                        "direction_sha256": _direction_key(shot), "options": options})
    return choices, size


def _direction_key(shot):
    return hash_payload({k: v for k, v in shot.items() if k not in ("number", "start_s", "end_s", "references", "scene_id")})


def validate_selection(conn, slug, packet, choices, narration_grant=None, *, push_in_shots=(), lines=(),
                       partner_banner=None, png_color_recipe=None):
    """Validate operator choices against current rows without reading the media blobs."""
    frames, _, _ = _selection(conn, slug, packet, choices, with_bytes=False, push_in_shots=push_in_shots,
                              png_color_recipe=png_color_recipe)
    _lines(conn, slug, frames, lines, with_bytes=False)
    _narration(conn, slug, narration_grant, with_bytes=False)
    if partner_banner:
        _banner(conn, slug, partner_banner, with_bytes=False)
    return returned_take.bindings(frames)


def banner_receipt(grant):
    receipt = {"sha256": grant["digest"], "rights": grant["rights"], "start_s": grant["start_s"], "end_s": grant["end_s"],
               "preset": "top-center-v1", "permission_evidence_sha256": sha256_hex(grant["evidence"].strip())}
    if grant.get("width_percent", 60) != 60:
        receipt["width_percent"] = grant["width_percent"]
    if grant.get("color_recipe") == BANNER_COLOR_RECIPE:
        receipt["color_recipe"] = BANNER_COLOR_RECIPE
    if grant.get("motion") == BANNER_MOTION:
        receipt["motion"] = {"preset": BANNER_MOTION, "fps": DAILY_FPS,
                             "first_frame": grant["start_s"] * DAILY_FPS,
                             "end_frame_exclusive": grant["end_s"] * DAILY_FPS}
    return receipt


def _banner(conn, slug, grant, *, with_bytes):
    start, end = grant["start_s"], grant["end_s"]
    width = grant.get("width_percent", 60)
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= 15
            or type(width) is not int or not 25 <= width <= 90
            or grant.get("motion") not in (None, BANNER_MOTION)
            or grant.get("color_recipe") not in (None, BANNER_COLOR_RECIPE)
            or grant["rights"] not in {"OWN", "LICENSED"} or not 1 <= len(grant["evidence"].strip()) <= 300):
        refuse("CUT_BANNER_GRANT_INVALID")
    account = social_daily._account(conn, slug)
    digest = grant["digest"]
    # Character planning references have their own permissions. Do not repurpose them for advertising.
    refs = select(CreativeVersion.payload["references"]).where(CreativeVersion.account_id == account,
                                                               CreativeVersion.kind == "character")
    if any(ref["digest"] == digest for references in conn.scalars(refs) for ref in references):
        refuse("CUT_BANNER_CHARACTER_REFERENCE")
    column = CreativeReference.data if with_bytes else CreativeReference.digest
    data = conn.scalar(select(column).where(CreativeReference.account_id == account,
                       CreativeReference.digest == digest, CreativeReference.media_type == "image/png"))
    if data is None:
        refuse("CUT_BANNER_UNAVAILABLE")
    if with_bytes and (not 24 <= len(data) <= 4 * 1024 * 1024 or sha256_hex(data) != digest
                       or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR"
                       or not 0 < int.from_bytes(data[16:20], "big") * int.from_bytes(data[20:24], "big") <= 4194304):
        refuse("CUT_BANNER_INVALID_PNG")
    return data, banner_receipt(grant)


def _selection(conn, slug, packet, choices, *, with_bytes, push_in_shots=(), png_color_recipe=None):
    account, shots, size, current = _context(conn, slug, packet)
    if png_color_recipe is not None and (png_color_recipe != PNG_COLOR_RECIPE or not png_bt709_size(size)):
        refuse("CUT_PNG_COLOR_UNAVAILABLE")
    if len(choices) != len(shots):
        refuse("CUT_ONE_REFERENCE_PER_SHOT_REQUIRED")
    frames = []
    imported = returned_take.eligible(conn, account, packet["packet_sha256"])
    for shot, digest in zip(shots, choices, strict=True):
        bound = imported.get((shot["scene_id"], digest))
        if bound:
            grant, identity = bound
            if grant["direction_sha256"] != _direction_key(shot):
                refuse("CUT_PACKET_STALE")
            frames.append({"shot": shot["number"], "scene_id": shot["scene_id"], "start_s": shot["start_s"],
                           "end_s": shot["end_s"], "direction_sha256": grant["direction_sha256"], "sha256": digest,
                           "role": "returned_take", "provider": grant["provider"], "grant_sha256": identity,
                           "rights": grant["rights"], "rights_evidence_sha256": sha256_hex(grant["evidence"])})
            continue
        matches = [r for r in shot["references"] if r["digest"] == digest]
        if len(matches) != 1 or matches[0]["media"] not in ("image", "video"):
            refuse("CUT_SELECT_ONE_PINNED_VISUAL_REFERENCE")
        ref = matches[0]
        key = ref["character_id"]
        if not _eligible(ref, current):
            refuse("CUT_REFERENCE_PERMISSION_REQUIRED")
        frames.append({"shot": shot["number"], "scene_id": shot["scene_id"], "start_s": shot["start_s"], "end_s": shot["end_s"],
                       "direction_sha256": _direction_key(shot), "sha256": digest, "character_id": key, "character_version": ref["character_version"],
                       "role": ref["role"], "rights": ref["rights"],
                       "rights_evidence_sha256": sha256_hex(ref["evidence"])})
    media = {}
    stills = set()
    for digest in set(choices):
        columns = [CreativeReference.media_type]
        if with_bytes:
            columns.append(CreativeReference.data)
        row = conn.execute(select(*columns).where(
            CreativeReference.account_id == account, CreativeReference.digest == digest)).one_or_none()
        if row is None or row.media_type not in FORMATS:
            refuse("CUT_REFERENCE_UNAVAILABLE")
        if png_color_recipe and row.media_type != "image/png":
            refuse("CUT_PNG_COLOR_UNAVAILABLE")
        if row.media_type.startswith("image/"):
            stills.add(digest)
        if with_bytes:
            if len(row.data) > 4 * 1024 * 1024 or sha256_hex(row.data) != digest:
                refuse("CUT_REFERENCE_CHANGED")
            media[digest] = (row.media_type, row.data)
    if push_in_shots:
        eligible = {f["shot"] for f in frames if f["sha256"] in stills}
        if not all(type(n) is int and n in eligible for n in push_in_shots):
            refuse("CUT_PUSH_IN_REQUIRES_SELECTED_STILL")
        for frame in frames:
            if frame["shot"] in push_in_shots:
                frame["camera_effect"] = "push_in_2d"
    return frames, size, media


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        refuse("CUT_CANCELLED")


def _probe(probe, path, demuxer, work, cancel=None):
    args = ["-v", "error", "-protocol_whitelist", "file", "-f", demuxer]
    if demuxer == "image2":
        args.extend(["-pattern_type", "none"])
    args += ["-show_entries", "stream=codec_type,codec_name,width,height,nb_frames,duration,r_frame_rate,"
             "pix_fmt,color_space,color_range",
             "-of", "json", path.name]
    _check_cancel(cancel)
    result = ffmpeg.run(probe, args, cwd=work, timeout=15, cancel=cancel)
    _check_cancel(cancel)
    if not result.ok:
        refuse("CUT_UNREADABLE_MEDIA")
    return json.loads(result.stdout)["streams"]


def _narration(conn, slug, grant, *, with_bytes):
    if grant is None:
        return None
    digest, rights, evidence = grant
    if (not isinstance(digest, str) or len(digest) != 64 or rights not in ("OWN", "LICENSED")
            or not isinstance(evidence, str) or not 1 <= len(evidence.strip()) <= 300):
        refuse("CUT_NARRATION_RIGHTS_REQUIRED")
    account = social_daily._account(conn, slug)
    # A voice reference supplied for character planning has a different purpose.
    # Require a separately uploaded recording with permission to edit its performance.
    references = select(CreativeVersion.payload["references"]).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == "character")
    for refs in conn.scalars(references):
        for ref in refs:
            if ref["digest"] != digest:
                continue
            if ref["role"] == "voice":
                refuse("CUT_PLANNING_VOICE_RESTRICTED")
            if ref.get("exclusions") or ref.get("depicts_real_person"):
                refuse("CUT_NARRATION_RESTRICTED")
    query = select(CreativeReference.media_type, CreativeReference.data if with_bytes else CreativeReference.digest)
    row = conn.execute(query.where(CreativeReference.account_id == account, CreativeReference.digest == digest)).one_or_none()
    if row is None or row[0] != "audio/wav":
        refuse("CUT_NARRATION_UNAVAILABLE")
    if not with_bytes:
        return None
    blob = row[1]
    if len(blob) > 4 * 1024 * 1024 or sha256_hex(blob) != digest:
        refuse("CUT_NARRATION_CHANGED")
    try:
        with wave.open(BytesIO(blob)) as wav:
            channels, width, rate, count = wav.getparams()[:4]
            if (channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8000 <= rate <= 96000
                    or not 1 <= count <= rate * 15 or len(wav.readframes(count)) != channels * width * count):
                refuse("CUT_NARRATION_REQUIRES_PCM_UP_TO_15_SECONDS")
    except (EOFError, wave.Error):
        refuse("CUT_NARRATION_REQUIRES_PCM_UP_TO_15_SECONDS")
    return blob, {"sha256": digest, "rights": rights, "permission_evidence_sha256": sha256_hex(evidence.strip()),
                  "sample_rate": rate, "sample_count": count, "channels": channels}


def _lines(conn, slug, frames, lines, *, with_bytes):
    selected = {frame["scene_id"]: frame for frame in frames}
    result = {}
    for line in lines:
        key = line["scene_id"]
        frame = selected.get(key)
        if (key in result or not frame or frame["sha256"] != line["visual_sha256"]
                or bool(frame.get("camera_effect")) != line["push_in"]):
            refuse("CUT_DIALOGUE_TAKE_CHANGED")
        audio = _narration(conn, slug, (line["digest"], line["rights"], line["evidence"]), with_bytes=with_bytes)
        if audio and audio[1]["sample_count"] > audio[1]["sample_rate"] * (frame["end_s"] - frame["start_s"]):
            refuse("CUT_DIALOGUE_TOO_LONG")
        if any(ord(c) < 32 for c in line["caption"]):
            refuse("CUT_CAPTION_INVALID")
        result[key] = (audio, line["caption"])
    return result


CAPTION_Y = {"top": "0.20", "middle": "0.55", "bottom": "0.88"}


def _stage_caption_font(directory: Path) -> Path:
    # drawtext can return success after silently substituting a system font at MAX_PATH.
    work = captions.font_workdir(directory, "caption.ttf")
    if work is None:
        refuse("CUT_CAPTION_PATH_TOO_LONG")
    try:
        font = captions.FONT_FILE.read_bytes()
    except OSError:
        refuse("CUT_CAPTION_FONT_INVALID")
    if sha256_hex(font) != captions.FONT_SHA256:
        refuse("CUT_CAPTION_FONT_INVALID")
    (work / "caption.ttf").write_bytes(font)
    return work


def _banner_position_and_alpha(motion, scene_start_s):
    """Evaluate the same zero-based edition clock on both FFmpeg filter inputs."""
    first, end, fps = motion["first_frame"], motion["end_frame_exclusive"], motion["fps"]
    offset = scene_start_s * fps - first
    phase = f"clip(({{frame}}+({offset}))/{end - first},0,1)"
    alpha = phase.format(frame="N")
    y = phase.format(frame=f"round(t*{fps})")
    return (f"H/12+H/24*(1-{y})",
            f",geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*min(1,min(4*{alpha},4*(1-{alpha})))'")


def _cadence_filter(cadence, stream, duration):
    if cadence is None:
        return f"fps={DAILY_FPS}"
    if (cadence != SMOOTH_CADENCE or duration != 5
            or (stream.get("width"), stream.get("height"), stream.get("r_frame_rate"),
                stream.get("nb_frames"), stream.get("duration")) != (288, 512, "5/1", "25", "5.000000")):
        refuse("CUT_CADENCE_INPUT_CHANGED")
    # Two local lookahead frames let minterpolate flush the final pose.
    # The encoder caps each take at exactly 120 frames before concatenation.
    return ("tpad=stop_mode=clone:stop=2,"
            "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:mb_size=8:vsbmc=1")


def _render(settings, frames, size, media, work, result_dir, narration=None, cancel=None, *,
            cache=None, lines=None, banner=None, caption_position="bottom", cadence=None, png_color_recipe=None):
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        refuse("CUT_FFMPEG_REQUIRED")
    # Use the same verified executable resolution as the master-rendering path.
    encoder, probe = ffmpeg.encoding_binary(tools.ffmpeg, "ffmpeg"), ffmpeg.encoding_binary(tools.ffprobe, "ffprobe")
    if encoder is None or probe is None:
        refuse("CUT_FFMPEG_REQUIRED")
    width, height = size
    if banner:
        graphic, label = banner
        graphic_name = label["sha256"] + "-banner.png"
        (work / graphic_name).write_bytes(graphic)
    build = ffmpeg.fingerprint(tools) if cache else None
    if cache and not build:
        refuse("CUT_FFMPEG_REQUIRED")
    lines = lines or {}
    sources = {}
    edition_tags = {"width": width, "height": height}
    for digest, (kind, data) in media.items():
        suffix, demuxer = FORMATS[kind]
        path = work / f"{digest}.{suffix}"
        path.write_bytes(data)
        rows = [r for r in _probe(probe, path, demuxer, work, cancel) if r["codec_type"] == "video"]
        if (len(rows) != 1 or not 0 < rows[0]["width"] * rows[0]["height"] <= 16_777_216
                or rows[0]["codec_name"] != {"image/png":"png","image/jpeg":"mjpeg","video/mp4":"h264"}[kind]):
            refuse("CUT_UNSUPPORTED_MEDIA")
        if demuxer == "mov" and digest == frames[0]["sha256"]:
            # The concatenated edition gets its stream parameters from the first shot.
            edition_tags.update({key: rows[0].get(key) for key in ("color_space", "color_range", "pix_fmt")})
        sources[digest] = (path, demuxer, rows[0])
    hd_banner = False
    if banner and label.get("color_recipe") == BANNER_COLOR_RECIPE:
        default = master.source_color({"width": width, "height": height})
        effective = master.source_color(edition_tags)
        hd_banner = default.matrix == "bt709" and (effective.matrix, effective.range) == ("bt709", "limited")
    # Pin the first RGB conversion before pad, zoompan or overlay negotiates
    # a different matrix for just one shot. Old recipes retain the exact arguments.
    scale_output = (":out_color_matrix=bt709:out_range=limited,format=yuv420p"
                    if png_color_recipe == PNG_COLOR_RECIPE else "")
    # Re-encode each short scene separately. Each segment must contain the full
    # requested number of frames, including clips with sparse or irregular PTS.
    segments = []
    for frame in frames:
        path, demuxer, stream = sources[frame["sha256"]]
        if cadence is not None and (frame.get("role") != "returned_take" or demuxer != "mov"
                                    or frame.get("camera_effect")):
            refuse("CUT_CADENCE_INPUT_CHANGED")
        duration = frame["end_s"] - frame["start_s"]
        name = f"scene-{frame['shot']}.mp4"
        args = ["-hide_banner", "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file", "-f", demuxer]
        if frame.get("camera_effect") == "push_in_2d":
            args += ["-pattern_type", "none"]
            filters = push_in_filter(width, height, DAILY_FPS * duration, DAILY_FPS, scale_output=scale_output)
        else:
            rate_filter = _cadence_filter(cadence, stream, duration)
            filters = (f"setpts=PTS-STARTPTS,{rate_filter},scale={width}:{height}:force_original_aspect_ratio=decrease:"
                       f"force_divisible_by=2{scale_output},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
            if demuxer == "image2":
                args += ["-loop", "1", "-pattern_type", "none", "-framerate", str(DAILY_FPS)]
        caption_input = None
        line = lines.get(frame.get("scene_id"))
        if line and line[1]:
            audio, caption = line
            until = audio[1]["sample_count"] / audio[1]["sample_rate"]
            wrapped = "\n".join(textwrap.wrap(caption, width=34))
            (work / "caption.txt").write_text(wrapped, encoding="utf-8")
            # Do not reuse a segment rendered before the Windows fallback guard.
            caption_input = ["drawtext/inter@2", wrapped, captions.FONT_SHA256]
            filters += (f",drawtext=fontfile=caption.ttf:textfile=caption.txt:expansion=none:fontsize={max(14,width//25)}:"
                        f"fontcolor=white:box=1:boxcolor=black@0.75:x=(w-tw)/2:"
                        f"y=h*{CAPTION_Y[caption_position]}-th:enable='lt(t,{until:.9f})'")
        args += ["-threads", "1", "-max_pixels", "16777216", "-i", path.name]
        if banner and label["start_s"] < frame["end_s"] and label["end_s"] > frame["start_s"]:
            first = max(0, label["start_s"] - frame["start_s"]) * DAILY_FPS
            stop = min(duration, label["end_s"] - frame["start_s"]) * DAILY_FPS
            banner_width = width * label.get("width_percent", 60) // 100
            y, alpha, image_clock = "H/12", "", []
            clock = "n"
            if motion := label.get("motion"):
                y, alpha = _banner_position_and_alpha(motion, frame["start_s"])
                y, clock = f"'{y}'", f"round(t*{DAILY_FPS})"
                image_clock = ["-loop", "1", "-framerate", str(DAILY_FPS)]
            # Keep alpha in RGB until the final conversion. Review interprets
            # an untagged HD master as limited BT.709. Legacy recipes and the
            # SD path retain the original graph and its segment cache keys.
            rgba = color = ""
            if hd_banner:
                rgba = ",format=rgba"
                color = ",scale=iw:ih:out_color_matrix=bt709:out_range=limited,format=yuva420p"
            graph = (f"[0:v]{filters}[scene];[1:v]format=rgba,scale={banner_width}:{height // 6}:"
                     f"force_original_aspect_ratio=decrease{rgba}{alpha}{color}[logo];[scene][logo]overlay=x=(W-w)/2:y={y}:"
                     f"enable='gte({clock},{first})*lt({clock},{stop})'[branded]")
            args += ["-f", "image2", *image_clock, "-pattern_type", "none", "-max_pixels", "4194304", "-i", graphic_name,
                     "-map", "[branded]", "-an", "-map_metadata", "-1", "-filter_complex_threads", "1", "-filter_complex", graph]
        else:
            args += ["-map", "0:v:0", "-an", "-map_metadata", "-1", "-filter_threads", "1", "-vf", filters]
        args += ["-frames:v", str(DAILY_FPS * duration), "-c:v", "libx264", "-threads", "2", "-preset", "veryfast"]
        if demuxer == "mov" and settings.reference_cut_video_crf is not None:
            args += ["-crf", str(settings.reference_cut_video_crf)]
        args += ["-pix_fmt", "yuv420p", name]
        _check_cancel(cancel)
        started = perf_counter()
        key = hash_payload([build.sha256, args[:-1], caption_input]) if cache else None
        producer = cache.restore(key, work / name) if cache else None
        if producer is None:
            encoded = ffmpeg.run(encoder, args, cwd=work, timeout=120, cancel=cancel)
            _check_cancel(cancel)
            if not encoded.ok:
                refuse("CUT_SCENE_RENDER_FAILED")
        streams = _probe(probe, work / name, "mov", work, cancel)
        if len(streams) != 1 or int(streams[0].get("nb_frames", 0)) != DAILY_FPS * duration:
            refuse("CUT_REFERENCE_TOO_SHORT")
        segments.append(name)
        if cache:
            cache.record(frame, key, work / name, producer, started)
    (work / "scenes.txt").write_text("".join(f"file '{name}'\n" for name in segments), encoding="ascii")
    output = result_dir / "reference-cut.mp4"
    audio_input = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]
    if narration is not None:
        (work / "narration.wav").write_bytes(narration[0])
        audio_input = ["-protocol_whitelist", "file", "-f", "wav", "-i", "narration.wav"]
    mix_args = ["-map", "1:a:0", "-af", "apad"]
    if lines:
        graph = ["[1:a]aresample=48000,aformat=channel_layouts=mono,apad[bed]"]
        pads = ["[bed]"]
        for frame in frames:
            line = lines.get(frame["scene_id"])
            if not line:
                continue
            i = len(pads) + 1
            fname = f"line-{i}.wav"
            (work / fname).write_bytes(line[0][0])
            audio_input += ["-protocol_whitelist", "file", "-f", "wav", "-i", fname]
            graph.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,adelay={frame['start_s']*1000}[a{i}]")
            pads.append(f"[a{i}]")
        graph.append("".join(pads)+f"amix=inputs={len(pads)}:normalize=0,alimiter=latency=1[mix]")
        mix_args = ["-filter_complex", ";".join(graph), "-map", "[mix]"]
    final = ffmpeg.run(encoder, ["-hide_banner", "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
        "-f", "concat", "-safe", "1", "-i", "scenes.txt", *audio_input,
        "-map", "0:v:0", *mix_args, "-map_metadata", "-1", "-c:v", "copy", "-c:a", "aac",
        "-ar", "48000", "-ac", "1", "-t", "15", "-movflags", "+faststart", str(output)],
        cwd=work, timeout=60, cancel=cancel)
    _check_cancel(cancel)
    if not final.ok:
        refuse("CUT_RENDER_FAILED")
    rows = _probe(probe, output, "mov", result_dir, cancel)
    video = next((r for r in rows if r["codec_type"] == "video"), {})
    if (len(rows) != 2 or not any(r["codec_name"] == "aac" for r in rows)
            or (video.get("codec_name"), video.get("width"), video.get("height"),
                video.get("nb_frames"), video.get("r_frame_rate"), video.get("duration"))
               != ("h264", width, height, str(15 * DAILY_FPS), f"{DAILY_FPS}/1", "15.000000")):
        refuse("CUT_OUTPUT_MISMATCH")
    return output


def create_cut(settings, engine, slug, packet, choices, out, *, narration_grant=None, cancel=None,
               push_in_shots=(), lines=(), cache=None, partner_banner=None, caption_position="bottom", cadence=None, png_color_recipe=None):
    """Publish a new local directory only after verifying the bytes and rechecking current permission."""
    _check_cancel(cancel)
    if caption_position not in CAPTION_Y:
        refuse("CUT_CAPTION_POSITION_INVALID")
    if (not isinstance(packet, dict) or packet.get("schema") != "factory.daily-production.v1"
            or packet.get("account_slug") != slug or not isinstance(packet.get("entry_id"), str)):
        refuse("CUT_PACKET_INVALID")
    # Verify the entire packet, including its prompts, against Factory's frozen source.
    authoritative = social_daily.production_packet(engine, slug, packet["entry_id"])
    if hash_payload(authoritative) != hash_payload(packet):
        refuse("CUT_PACKET_STALE")
    with engine.connect() as conn:
        frames, size, media = _selection(conn, slug, packet, choices, with_bytes=True, push_in_shots=push_in_shots,
                                          png_color_recipe=png_color_recipe)
        narration = _narration(conn, slug, narration_grant, with_bytes=True)
        local_lines = _lines(conn, slug, frames, lines, with_bytes=True)
        banner = _banner(conn, slug, partner_banner, with_bytes=True) if partner_banner else None
    out = Path(out).absolute()
    if out.exists() or not out.parent.is_dir():
        refuse("CUT_NEW_OUTPUT_DIRECTORY_REQUIRED")
    # On Windows CreateProcess can reject a valid 259-unit cwd (error 267).
    # Retain the job-owned parent and tempfile's random suffix, shorten only its private child.
    with tempfile.TemporaryDirectory(prefix=".fc-", dir=out.parent) as tmp:
        work = Path(tmp)
        if any(caption for _, caption in local_lines.values()):
            work = _stage_caption_font(work)
        result = work / "result"
        result.mkdir()
        extra = {"cache": cache, "lines": local_lines} if cache or local_lines else {}
        if png_color_recipe:
            extra["png_color_recipe"] = png_color_recipe
        if banner:
            extra["banner"] = banner
        if caption_position != "bottom":
            extra["caption_position"] = caption_position
        if cadence is not None:
            extra["cadence"] = cadence
        output = _render(settings, frames, size, media, work, result, narration, cancel, **extra)
        receipt = {"schema": "factory.reference-cut.v1", "method": "LOCAL_REFERENCE_EDIT",
                   "packet_sha256": packet["packet_sha256"], "entry_id": packet["entry_id"],
                   "plan_sha256": packet["plan_sha256"], "account_slug": slug, "frames": frames,
                   "output": output.name, "sha256": sha256_file(output), "size_bytes": output.stat().st_size,
                   "dimensions": list(size), "duration_s": 15, "fps": DAILY_FPS,
                   "audio": "recorded_narration" if narration else "silent_aac",
                   "narration": narration[1] if narration else None,
                   "model": None, "approval": None}
        if cadence is not None:
            receipt["cadence"] = cadence
        if png_color_recipe:
            receipt["png_color_recipe"] = png_color_recipe
        if cache:
            receipt["segments"] = cache.events
        if banner:
            receipt["partner_banner"] = banner[1]
        if caption_position != "bottom":
            receipt["caption_position"] = caption_position
        if local_lines:
            receipt["audio"] = "take_dialogue_mix"
            receipt["lines"] = {key: {**audio[1], "caption": caption} for key, (audio, caption) in local_lines.items()}
        if settings.reference_cut_video_crf is not None and any(kind == "video/mp4" for kind, _ in media.values()):
            receipt["reference_video_crf"] = settings.reference_cut_video_crf
        (result / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        with write_transaction(engine) as conn:
            final, final_size, _ = _selection(conn, slug, packet, choices, with_bytes=False,
                                               push_in_shots=push_in_shots, png_color_recipe=png_color_recipe)
            _narration(conn, slug, narration_grant, with_bytes=False)
            _lines(conn, slug, final, lines, with_bytes=False)
            if partner_banner:
                _banner(conn, slug, partner_banner, with_bytes=False)
            _check_cancel(cancel)
            if frames != final or size != final_size:
                refuse("CUT_PACKET_STALE")
            # mkdir claims this output exclusively. The completed subdirectory
            # is moved in one operation, even with concurrent CLI invocations.
            try:
                out.mkdir()
            except FileExistsError:
                refuse("CUT_NEW_OUTPUT_DIRECTORY_REQUIRED")
            result.rename(out / "cut")
    return receipt
