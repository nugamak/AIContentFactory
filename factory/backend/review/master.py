"""The APPROVAL_RENDER master: its frozen recipe, its producer identity and the approval checks (DECISIONS S2.2-*).

This module is pure (no job, no file write): the render job (``review/render.py``), the review service and the tests
share it. The master is the canonical content master of one CLIP_EDIT payload (S2-EDITDOC-10): 1080x1920, 30 fps CFR,
H.264 + AAC, faststart, the version's framing. Enabled captions use the separate /2 burn-in recipe.

* Identity (S2.2-KEY): ``producer_key("APPROVAL_RENDER", [source_sha256], {algo, edit_payload_sha256, profile,
  video_stream_index, audio_stream_index, ffmpeg_fingerprint_sha256, qa_identity}, slot="item:<id>")``, an
  approval-qualified master identity: the QA identity is part of it (S2.2-QA-IDENTITY). Never the version id, the item
  version, the job, an attempt, a time, the rank or the account.
* Recipe (S2.2-PROFILE, S2.2-COLOR): ``render_args`` and the frozen PROFILE. Known HDR (PQ / HLG) is refused; SDR and
  untagged sources are converted once to BT.709 limited range and tagged so.
* Approval (S2.2-APPROVE): ``approval_mismatch`` names why a COMPLETE master cannot be approved for a version; today's
  runtime fingerprint is not part of it (S2.2-RUNTIME).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any

from factory.backend.core import ffmpeg as ff
from factory.backend.jobs.queue import JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import artifacts, framing
from factory.backend.review import captions, editdoc, openedit, pause_cuts

ARTIFACT_CLASS = "APPROVAL_RENDER"
STAGE = "s2.approval_render"
RENDER_ALGO = "s2.approval.render/1"
CLIP_CLOCK_ALGO = "s2.approval.clip-clock/1"
QA_ALGO = "s2.approval.qa/1"
WHOLE_CFR_ALGO = "s2.approval.whole.cfr/1"
WHOLE_QA_ALGO = "s2.approval.whole.qa/1"
PRIORITY = 10                             # ahead of the batch S1 CPU stages (S2.2-JOB)
WIDTH, HEIGHT, FPS = 1080, 1920, pause_cuts.FPS
BLUR = "boxblur=30:2"                     # the S1 preview's radius 20 at 720 px, scaled to 1080 px
AUDIO_FILTER = "aresample=48000:async=1:first_pts=0"
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")          # HLG, PQ: refused (S2.2-COLOR)
OUTPUT_COLOR = {"color_space": "bt709", "color_transfer": "bt709", "color_primaries": "bt709", "color_range": "tv"}
# The frames are labelled in the graph: FFmpeg 9 takes an encoder's colour tags from the frames, not from -color_*.
TAG = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
PROFILE = {"container": "mp4", "faststart": True, "bitexact": True, "width": WIDTH, "height": HEIGHT, "fps": FPS,
           "pix_fmt": "yuv420p", "video_codec": "libx264", "preset": "medium", "crf": 20, "profile": "high", "gop": 60,
           "threads": 8, "audio_codec": "aac", "audio_rate": 48000, "audio_channels": 2, "audio_bitrate": "192k",
           "audio_filter": AUDIO_FILTER, "blur": BLUR,
           "color": {"output": "bt709", "range": "limited", "refused_transfers": list(HDR_TRANSFERS),
                     "untagged_matrix": "bt709 if width >= 1280 or height > 576 else smpte170m"}}
# S2.2-QA: the frozen s2.approval.qa/1 profile; integers (or FFmpeg's own literal option text) only.
QA_PROFILE = {"video_codec": "h264", "audio_codec": "aac", "width": WIDTH, "height": HEIGHT, "fps": FPS,
              "duration_tolerance_us": 100_000, "black_min_percent": 95, "blackdetect": "d=0:pix_th=0.10",
              "silent_max_volume_db_x10": -600, "err_detect": "bitstream+buffer+explode", "decoder_threads": 1}
MAX_RANGE_US = 600_000_000                # as the S1 preview: a master is never longer than 10 minutes
MEDIA_TYPE = "video/mp4"
EXT = ".mp4"

# S2.2-JOB: the codes a failed render job's ``last_error`` names.
RENDER_INPUT_INVALID = "RENDER_INPUT_INVALID"
SOURCE_MISSING = "SOURCE_MISSING"
SOURCE_CORRUPTED = "SOURCE_CORRUPTED"
SOURCE_UNSUPPORTED_HDR = "SOURCE_UNSUPPORTED_HDR"
TRANSCRIPT_CHANGED = "TRANSCRIPT_CHANGED"
FFMPEG_MISSING = "FFMPEG_MISSING"
EXECUTION_IDENTITY_CHANGED = "EXECUTION_IDENTITY_CHANGED"
RENDER_FAILED = "RENDER_FAILED"
QA_FAILED = "QA_FAILED"
DISK_FULL = "DISK_FULL"

# The scale filter's names for the YCbCr matrices ffprobe reports; any other value counts as untagged.
_MATRICES = {"bt709": "bt709", "smpte170m": "smpte170m", "bt470bg": "bt470", "smpte240m": "smpte240m", "fcc": "fcc",
             "bt2020nc": "bt2020"}


class MasterFailed(Exception):
    """A permanent outcome of this master's render (S2.2-JOB)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


def _canonical(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# -- runtime --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Runtime:
    """The tools and both implementation fingerprints (``core.ffmpeg.fingerprint``) of this process."""

    tools: ff.FFmpegTools
    ffmpeg: ff.Fingerprint
    ffprobe: ff.Fingerprint


# At most one extra fingerprint thread in the process. Concurrent readers
# continue on their calling thread without waiting on another request.
_READ_HELPER = BoundedSemaphore(1)


def runtime(tools: ff.FFmpegTools | None, *, parallel: bool = False) -> Runtime | None:
    """None when FFmpeg or ffprobe is missing or cannot be fingerprinted (binary, shim target or ``-version``)."""
    if tools is None or tools.ffprobe is None:
        return None
    encoder = ff.encoding_binary(tools.ffmpeg, "ffmpeg")
    probe = ff.encoding_binary(tools.ffprobe, "ffprobe")
    if encoder is None or probe is None:
        return None
    tools = ff.FFmpegTools(encoder.resolve(), probe.resolve())
    if parallel and _READ_HELPER.acquire(blocking=False):
        try:
            with ThreadPoolExecutor(max_workers=1, thread_name_prefix="review-read") as pool:
                pending = pool.submit(ff.fingerprint, tools, "ffprobe", fresh=True)
                ffmpeg_fp = ff.fingerprint(tools, "ffmpeg", fresh=True)
                ffprobe_fp = pending.result()
        finally:
            _READ_HELPER.release()
    else:
        ffmpeg_fp = ff.fingerprint(tools, "ffmpeg", fresh=True)
        ffprobe_fp = ff.fingerprint(tools, "ffprobe", fresh=True)
    if ffmpeg_fp is None or ffprobe_fp is None:
        return None
    return Runtime(tools, ffmpeg_fp, ffprobe_fp)


# -- identity (S2.2-KEY, S2.2-QA-IDENTITY) ------------------------------------------------------------------------------

def qa_identity(ffmpeg_fingerprint: str, ffprobe_fingerprint: str, *, audio_intent: str | None = None) -> str:
    """``s2.approval.qa/1``: the algorithm, the frozen QA profile and both tool implementations."""
    key = {"algo": QA_ALGO, "profile": QA_PROFILE, "ffmpeg_fingerprint_sha256": ffmpeg_fingerprint,
           "ffprobe_fingerprint_sha256": ffprobe_fingerprint}
    if audio_intent is not None:
        key.update(algo=WHOLE_QA_ALGO, audio_intent=audio_intent)
    return _canonical(key)


def audio_intent(payload: Mapping[str, Any]) -> str | None:
    if payload.get("kind") != editdoc.WHOLE_KIND:
        return None
    intent = payload.get("audio_intent")
    if intent not in editdoc.AUDIO_INTENTS:
        raise MasterFailed(RENDER_INPUT_INVALID, "invalid whole-composition audio intent")
    return intent


@dataclass(frozen=True)
class SourceFacts:
    """What the master needs from the source's ``media_info`` (written by s1.prepare)."""

    duration_us: int
    video_index: int
    audio_index: int
    video_offset_us: int | None = None


def source_facts(media_info: Any) -> SourceFacts:
    info = media_info if isinstance(media_info, dict) else {}
    values = (info.get("duration_us"), info.get("video_stream_index"), info.get("audio_stream_index"))
    if not all(type(v) is int for v in values) or values[0] <= 0 or min(values[1:]) < 0:
        raise MasterFailed(RENDER_INPUT_INVALID, "the source has no usable media_info (not prepared)")
    # S1 supplies a zero fallback for an unknown start. Require the selected
    # stream's actual timestamp before treating a gap as seek rounding.
    origin, offset = info.get("source_origin_us"), info.get("video_offset_us")
    streams = info.get("streams")
    if type(origin) is int and type(offset) is int and isinstance(streams, list):
        starts = [s.get("start_time_us") for s in streams if isinstance(s, dict)
                  and s.get("codec_type") == "video" and s.get("index") == values[1]]
        if len(starts) == 1 and type(starts[0]) is int and starts[0] == origin + offset:
            return SourceFacts(*values, video_offset_us=offset)
    return SourceFacts(*values)


def render_params(*, edit_payload_sha256: str, facts: SourceFacts, ffmpeg_fingerprint: str,
                  ffprobe_fingerprint: str) -> dict[str, Any]:
    return {"algo": RENDER_ALGO, "edit_payload_sha256": edit_payload_sha256, "profile": PROFILE,
            "video_stream_index": facts.video_index, "audio_stream_index": facts.audio_index,
            "ffmpeg_fingerprint_sha256": ffmpeg_fingerprint,
            "qa_identity": qa_identity(ffmpeg_fingerprint, ffprobe_fingerprint)}


def master_key(source_sha256: str, params: Mapping[str, Any], content_item_id: str) -> str:
    return artifacts.producer_key(ARTIFACT_CLASS, [source_sha256], dict(params), slot=f"item:{content_item_id}")


def _cut_timing(payload: Mapping[str, Any]) -> tuple[int, pause_cuts.Timeline]:
    # Status can read a stored edit before the worker validates its full payload.
    rng = payload.get("range")
    if (not isinstance(rng, Mapping) or type(rng.get("start_us")) is not int
            or type(rng.get("end_us")) is not int or not 0 <= rng["start_us"] < rng["end_us"]):
        raise MasterFailed(RENDER_INPUT_INVALID, "invalid saved edit range")
    try:
        return rng["start_us"], editdoc.timeline(payload)
    except ValueError as exc:
        raise MasterFailed(RENDER_INPUT_INVALID, "invalid saved pause cuts") from exc


def _clip_clock(start_us: int, timeline: pause_cuts.Timeline, video_offset_us: int | None) -> bool:
    """Keep clock selection identical in the producer key and FFmpeg graph."""
    return video_offset_us is not None and start_us > max(0, video_offset_us) and not timeline.cuts


def identity(payload: Mapping[str, Any], payload_sha256: str, source_media_info: Any, content_item_id: str,
             rt: Runtime) -> tuple[dict[str, Any], str]:
    """(params, producer key) of the master of ``payload`` on this runtime."""
    facts = source_facts(source_media_info)
    params = render_params(edit_payload_sha256=payload_sha256, facts=facts,
                           ffmpeg_fingerprint=rt.ffmpeg.sha256, ffprobe_fingerprint=rt.ffprobe.sha256)
    params.update(caption_identity(payload))
    start_us, timeline = _cut_timing(payload)
    if _clip_clock(start_us, timeline, facts.video_offset_us):
        params["clip_clock_algo"] = CLIP_CLOCK_ALGO
    if "pause_cuts" in payload:
        params["pause_cut_algo"] = pause_cuts.RENDER_ALGO
    if intent := audio_intent(payload):
        params["qa_identity"] = qa_identity(rt.ffmpeg.sha256, rt.ffprobe.sha256, audio_intent=intent)
    return params, master_key(payload["source"]["sha256"], params, content_item_id)


def caption_identity(payload: Mapping[str, Any]) -> dict:
    frozen = payload["captions"]
    if frozen == {"enabled": False} and frozen["enabled"] is False:
        if payload.get("kind") == editdoc.WHOLE_KIND and (finish := payload.get("openedit")):
            return {"algo": openedit.WHOLE_ALGO, "openedit": openedit.validate(finish)}
        if payload.get("kind") == editdoc.WHOLE_KIND:
            return {"algo": WHOLE_CFR_ALGO}
        return {}
    if not captions.valid(frozen):
        raise MasterFailed(RENDER_INPUT_INVALID, "invalid frozen caption style")
    if finish := payload.get("openedit"):
        return {"algo": openedit.ALGO, "font_sha256": frozen["style"]["font_sha256"], "openedit": openedit.validate(finish)}
    return {"algo": captions.RENDER_ALGO, "font_sha256": frozen["style"]["font_sha256"]}


def job_spec(idempotency_key: str, *, account_id: str, run_id: str, content_item_id: str, edit_version_id: str,
             edit_payload_sha256: str, producer_key: str, rt: Runtime) -> JobSpec:
    """One generation of the family (S2.2-JOB, S2.2-FAMILY)."""
    return JobSpec(stage=STAGE, resource_class=ResourceClass.CPU, priority=PRIORITY, idempotency_key=idempotency_key,
                   pipeline_id=run_id, account_id=account_id,
                   payload={"account_id": account_id, "run_id": run_id, "content_item_id": content_item_id,
                            "edit_version_id": edit_version_id, "edit_payload_sha256": edit_payload_sha256,
                            "producer_key": producer_key, "ffmpeg_fingerprint_sha256": rt.ffmpeg.sha256,
                            "ffprobe_fingerprint_sha256": rt.ffprobe.sha256})


def approval_mismatch(row: Mapping[str, Any], version: Mapping[str, Any]) -> str | None:
    """Why the COMPLETE master ``row`` cannot be approved for ``version`` (S2.2-APPROVE), or None. It must be this
    version's payload under the current render algorithm and profile (its key recomputed from its recorded params) with
    a PASS of the current QA algorithm and profile (its QA identity recomputed from its recorded tool fingerprints).
    The machine's current FFmpeg build is deliberately not compared (S2.2-RUNTIME)."""
    producer = row.get("producer") if isinstance(row.get("producer"), dict) else {}
    params = producer.get("params") if isinstance(producer.get("params"), dict) else {}
    media_info = row.get("media_info") if isinstance(row.get("media_info"), dict) else {}
    qa = media_info.get("qa")
    if params.get("edit_payload_sha256") != version["payload_sha256"]:
        return "the master was rendered for another edit"
    try:
        caption = caption_identity(version["payload"])
        intent = audio_intent(version["payload"])
    except MasterFailed:
        return "the edit contains an invalid caption style"
    expected_algo = caption.get("algo", RENDER_ALGO)
    compatible = (expected_algo, RENDER_ALGO) if expected_algo == WHOLE_CFR_ALGO else (expected_algo,)
    if "clip_clock_algo" in params:
        try:
            start_us, timeline = _cut_timing(version["payload"])
        except MasterFailed:
            return "the edit contains invalid timing"
        if params["clip_clock_algo"] != CLIP_CLOCK_ALGO or start_us <= 0 or timeline.cuts:
            return "the master was rendered by another render algorithm"
    if (params.get("algo") not in compatible or params.get("profile") != PROFILE
            or params.get("font_sha256") != caption.get("font_sha256")
            or params.get("openedit") != caption.get("openedit")
            or params.get("pause_cut_algo") != (pause_cuts.RENDER_ALGO if "pause_cuts" in version["payload"] else None)):
        return "the master was rendered by another render algorithm"
    if row.get("producer_key") != master_key(version["payload"]["source"]["sha256"], params, row["content_item_id"]):
        return "the master's identity does not match its recorded parameters"
    ffmpeg_fp, ffprobe_fp = params.get("ffmpeg_fingerprint_sha256"), producer.get("ffprobe_fingerprint_sha256")
    if not (isinstance(ffmpeg_fp, str) and isinstance(ffprobe_fp, str)) \
            or params.get("qa_identity") != qa_identity(ffmpeg_fp, ffprobe_fp, audio_intent=intent):
        return "the master was checked by another QA algorithm"
    if not (isinstance(qa, dict) and qa.get("algo") == (WHOLE_QA_ALGO if intent else QA_ALGO)
            and qa.get("qa_identity") == params.get("qa_identity")
            and qa.get("result") == "PASS" and qa.get("reasons") == []):
        return "the master has no passed technical check"
    if intent and (qa.get("audio_intent") != intent or not whole_audio_verified(intent, qa.get("metrics"))):
        return "the master's measured audio does not match the confirmed intent"
    return None


def whole_audio_verified(intent: str, metrics: Any) -> bool:
    if (not isinstance(metrics, dict) or metrics.get("audio_peak_reported") is not True
            or type(metrics.get("audio_samples")) is not int or metrics["audio_samples"] <= 0):
        return False
    peak = metrics.get("max_volume_db_x10")
    silent = peak is None or (type(peak) is int and peak <= QA_PROFILE["silent_max_volume_db_x10"])
    if intent == "INTENTIONAL_SILENCE":
        return silent
    return type(peak) is int and not silent


# -- the recipe (S2.2-PROFILE, S2.2-COLOR) ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SourceColor:
    """The source's YCbCr matrix and range as the scale filter names them, and the tags ffprobe reported."""

    matrix: str
    range: str
    tags: dict[str, Any]


def source_color(stream: Mapping[str, Any]) -> SourceColor:
    """S2.2-COLOR: refuse PQ / HLG; otherwise the tagged matrix and range, an untagged matrix BT.709 for HD (width >=
    1280 or height > 576) and BT.601 otherwise, an untagged range limited unless the pixel format is a full-range
    (``yuvj``) one."""
    tags = {k: stream.get(k) for k in ("color_space", "color_range", "color_transfer", "color_primaries", "pix_fmt",
                                        "width", "height")}
    if stream.get("color_transfer") in HDR_TRANSFERS:
        raise MasterFailed(SOURCE_UNSUPPORTED_HDR, f"the source video is HDR ({stream.get('color_transfer')})")
    matrix = _MATRICES.get(stream.get("color_space") or "")
    if matrix is None:
        width, height = stream.get("width"), stream.get("height")
        hd = type(width) is int and type(height) is int and (width >= 1280 or height > 576)
        matrix = "bt709" if hd else "smpte170m"
    tagged_range = stream.get("color_range")
    full = tagged_range == "pc" or (tagged_range != "tv" and str(stream.get("pix_fmt") or "").startswith("yuvj"))
    return SourceColor(matrix, "full" if full else "limited", tags)


def convert_options(color: SourceColor) -> str:
    """The first scale's colour options: from the source's matrix and range to BT.709 limited range, once."""
    return f"in_color_matrix={color.matrix}:out_color_matrix=bt709:in_range={color.range}:out_range=limited"


def seconds(us: int) -> str:
    """Exact decimal seconds for FFmpeg (no float rounding)."""
    return f"{us // 1_000_000}.{us % 1_000_000:06d}"


def render_args(src: Path, out: Path, *, start_us: int, end_us: int, framing_policy: str, video_index: int,
                audio_index: int, color: SourceColor, burn_captions: bool = False, whole_cfr: bool = False,
                timeline: pause_cuts.Timeline = pause_cuts.Timeline(()), video_offset_us: int | None = None) -> list[str]:
    """The exact FFmpeg argv: an explicit list, never a shell string; only numbers and fixed names."""
    if framing_policy not in framing.CLIP_EDIT_POLICIES:
        raise MasterFailed(RENDER_INPUT_INVALID, "the edit's framing policy has no graph")
    p = PROFILE
    cut_clock = _clip_clock(start_us, timeline, video_offset_us)
    graph = framing.graphs(WIDTH, HEIGHT, FPS, BLUR, convert=convert_options(color), tag=TAG,
                           clip_edit=True, start_at_zero=bool(timeline.cuts), bridge_first_tick=cut_clock)[framing_policy]
    if cut_clock:
        # The input -t can include a buffered picture past the cut. In the fps time
        # base keep exactly the ticks inside the half-open range, before drawing ASS.
        end_pts = ((end_us - start_us) * FPS + 999_999) // 1_000_000
        graph += f",trim=end_pts={end_pts}"
    if timeline.cuts:
        graph += "," + timeline.video_filter()
    if burn_captions:
        graph += ",ass=filename=captions.ass:fontsdir=fonts"
    graph = f"[0:{video_index}]{graph}[v]"
    if timeline.cuts:
        graph += ";" + timeline.audio_graph(audio_index, AUDIO_FILTER)
        audio = ["-map", "[a]"]
    else:
        audio = ["-map", f"0:{audio_index}", "-af", AUDIO_FILTER]
    return ["-hide_banner", "-nostdin", "-y", "-loglevel", "info" if burn_captions else "error",
            "-ss", seconds(start_us), "-t", seconds(end_us - start_us), "-i", str(src),
            "-filter_complex", graph, "-map", "[v]", *audio,
            # The fps filter can lose its buffered frame when a scene changes colour tags.
            *(["-fps_mode:v", "cfr"] if whole_cfr else []),
            "-c:v", p["video_codec"], "-preset", p["preset"], "-crf", str(p["crf"]), "-profile:v", p["profile"],
            "-g", str(p["gop"]), "-threads", str(p["threads"]),
            "-colorspace", OUTPUT_COLOR["color_space"], "-color_primaries", OUTPUT_COLOR["color_primaries"],
            "-color_trc", OUTPUT_COLOR["color_transfer"], "-color_range", OUTPUT_COLOR["color_range"],
            "-c:a", p["audio_codec"], "-b:a", p["audio_bitrate"], "-ac", str(p["audio_channels"]),
            "-ar", str(p["audio_rate"]),
            "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn",
            "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-movflags", "+faststart", "-f", "mp4", str(out)]


def color_probe_args(src: Path, video_index: int) -> list[str]:
    return ["-v", "error", "-select_streams", str(video_index), "-show_entries",
            "stream=index,codec_type,width,height,pix_fmt,color_space,color_range,color_transfer,color_primaries",
            "-print_format", "json", str(src)]


def probe_args(path: Path) -> list[str]:
    return ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]


def tagged_bt709(probe: Mapping[str, Any]) -> bool:
    video = next((s for s in probe.get("streams") or [] if s.get("codec_type") == "video"), None)
    return video is not None and all(video.get(k) == v for k, v in OUTPUT_COLOR.items())


def render_timeout_s(length_us: int) -> float:
    """A hang guard, not a speed target (calibrated by S2.2-PROFILE-BENCH)."""
    return 300.0 + 10 * length_us / 1_000_000


def check_timeout_s(length_us: int) -> float:
    return 120.0 + 2 * length_us / 1_000_000
