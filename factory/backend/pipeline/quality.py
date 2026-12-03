"""s1.quality: the technical QA gate over the committed SUGGESTION_PREVIEWs (S1 plan §5.2, G2; DECISIONS S1.5-*).

One run-level attempt (S1.5-STAGE), in this order; no database transaction is open while a preview is hashed or probed:

1. Fenced begin (``transition.begin``): the run points at this job and its lease is held. The job must name the run's
   account (RUN_CONFIG_INVALID otherwise). FFmpeg and ffprobe, and their implementation fingerprints, must be found
   (FFMPEG_MISSING otherwise): with the frozen profile they make the QA identity (S1.5-IDENTITY).
2. For each READY item in rank order (S1.5-INPUT): exactly the preview its ``suggestion_preview_artifact_id`` names,
   intact (G2), else ERROR. A result already committed under the current identity for the same preview bytes is kept
   (S1.5-REUSE). Otherwise ffprobe and one full decode check the hard technical rules (S1.5-CHECKS); the result is
   committed for that item alone under the run fence (``transition.record_quality``, S1.5-COMMIT).
3. One fenced finish (``transition.finish_quality``): at least one PASS -> COMPLETED, none -> FAILED
   QUALITY_CHECKS_FAILED.

QA reads previews and writes only the items' QA fields and the run's outcome: it never renders, repairs, demotes or moves
a preview, never changes a range or a rank, reads no mutable configuration, calls no AI or provider and publishes
nothing. A FAIL or an ERROR is a result, never an exception (S1.5-RETRY).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from factory.backend.asr.backend import RUN_CONFIG_INVALID
from factory.backend.core import ffmpeg as ff
from factory.backend.core.logging import get_logger
from factory.backend.database.models import Artifact, ContentItem
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import artifacts, transition
from factory.backend.pipeline.preview import ARTIFACT_CLASS as PREVIEW_CLASS
from factory.backend.pipeline.select import StageFailed
from factory.backend.pipeline.stages import QUALITY
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art = Artifact.__table__
_items = ContentItem.__table__

LAYER = "technical"
QA_ALGO = "s1.qa/2"                      # bumped whenever a check or a threshold changes (/2: S1.5-QA2)
# S1.5-IDENTITY: the frozen thresholds; integers (or FFmpeg's own literal option text) only.
PROFILE = {"duration_tolerance_us": 100_000, "black_min_percent": 95, "blackdetect": "d=0:pix_th=0.10",
           "silent_max_volume_db_x10": -600, "err_detect": "bitstream+buffer+explode", "decoder_threads": 1}
PROBE_TIMEOUT_S = 120.0
FFMPEG_MISSING = "FFMPEG_MISSING"

# S1.5-CHECKS / S1.5-RESULT: the reason codes this algorithm can give.
PREVIEW_MISSING = "PREVIEW_MISSING"
PREVIEW_CORRUPTED = "PREVIEW_CORRUPTED"
CORRUPT_MEDIA = "CORRUPT_MEDIA"
VIDEO_STREAM_MISSING = "VIDEO_STREAM_MISSING"
AUDIO_STREAM_MISSING = "AUDIO_STREAM_MISSING"
MEDIA_FORMAT_MISMATCH = "MEDIA_FORMAT_MISMATCH"
DURATION_MISMATCH = "DURATION_MISMATCH"
BLACK_OUTPUT = "BLACK_OUTPUT"
SILENT_AUDIO = "SILENT_AUDIO"

_BLACK = re.compile(r"black_start:\s*([0-9.]+)\s+black_end:\s*([0-9.]+)")
_MAX_VOLUME = re.compile(r"max_volume:\s*(-?[0-9.]+|-inf) dB")
_N_SAMPLES = re.compile(r"n_samples:\s*([0-9]+)")


class QualityLost(Exception):
    """The run fence was lost mid-stage; the handler stops without writing more."""


def qa_identity(ffmpeg_fingerprint: str, ffprobe_fingerprint: str) -> str:
    """S1.5-IDENTITY: the algorithm, the frozen profile and both tool implementations, in the producer-key canonical form."""
    payload = {"algo": QA_ALGO, "profile": PROFILE, "ffmpeg_fingerprint_sha256": ffmpeg_fingerprint,
               "ffprobe_fingerprint_sha256": ffprobe_fingerprint}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _us(value: Any) -> int | None:
    try:
        return int(round(float(value) * 1_000_000))
    except (TypeError, ValueError):
        return None


def stream_reasons(probe: dict[str, Any], expected: dict[str, Any], length_us: int, *,
                   tolerance_us: int | None = None) -> tuple[list[str], dict[str, Any]]:
    """S1.5-CHECKS from ffprobe: the streams exist, have the preview's recorded format and the item's length.
    ``tolerance_us`` defaults to this profile's (S2.2-SHARED: another algorithm passes its own)."""
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    reasons: list[str] = []
    metrics: dict[str, Any] = {"expected_duration_us": length_us, "video_duration_us": None, "audio_duration_us": None,
                               "width": None, "height": None, "fps": None}
    durations: list[int | None] = []
    if video is None:
        reasons.append(VIDEO_STREAM_MISSING)
    else:
        metrics.update(video_duration_us=_us(video.get("duration")), width=video.get("width"),
                       height=video.get("height"), fps=video.get("avg_frame_rate"))
        durations.append(metrics["video_duration_us"])
        if (video.get("codec_name"), video.get("width"), video.get("height"), video.get("avg_frame_rate")) != (
                expected["video_codec"], expected["width"], expected["height"], f"{expected['fps']}/1"):
            reasons.append(MEDIA_FORMAT_MISMATCH)
    if audio is None:
        reasons.append(AUDIO_STREAM_MISSING)
    else:
        metrics["audio_duration_us"] = _us(audio.get("duration"))
        durations.append(metrics["audio_duration_us"])
        if audio.get("codec_name") != expected["audio_codec"]:
            reasons.append(MEDIA_FORMAT_MISMATCH)
    tolerance = PROFILE["duration_tolerance_us"] if tolerance_us is None else tolerance_us
    if any(d is None or abs(d - length_us) > tolerance for d in durations):
        reasons.append(DURATION_MISMATCH)
    return sorted(set(reasons)), metrics


def integrity_args(path: Path, *, video: bool, audio: bool, profile: Mapping[str, Any] | None = None) -> list[str]:
    """S1.5-QA2: the integrity pass, a full decode at ``-loglevel error`` with explicit decoder error detection and a
    single-threaded decoder (``-err_detect`` and ``-threads`` in the input scope, before ``-i``) and ``-xerror``, so
    the same file always gets the same verdict; nothing is written. ``profile`` defaults to this module's."""
    p = PROFILE if profile is None else profile
    maps = [*(["-map", "0:v:0"] if video else []), *(["-map", "0:a:0"] if audio else [])]
    return ["-hide_banner", "-nostdin", "-nostats", "-loglevel", "error", "-xerror", "-err_detect", p["err_detect"],
            "-threads", str(p["decoder_threads"]), "-i", str(path), *maps, "-f", "null", "-"]


def integrity_ok(result: ff.RunResult) -> bool:
    """S1.5-QA2: intact iff the pass exits 0 and FFmpeg wrote nothing at error level. No message text is matched."""
    return result.returncode == 0 and not result.stderr.strip()


def decode_args(path: Path, *, video: bool, audio: bool, profile: Mapping[str, Any] | None = None) -> list[str]:
    """The analysis pass: one full decode with the black and volume detectors at ``-v info``; nothing is written
    (S1.5-CHECKS). Run only after a clean integrity pass, and never the integrity signal itself (S1.5-QA2)."""
    p = PROFILE if profile is None else profile
    graph, maps = [], []
    if video:
        graph.append(f"[0:v:0]blackdetect={p['blackdetect']}[v]")
        maps += ["-map", "[v]"]
    if audio:
        graph.append("[0:a:0]volumedetect[a]")
        maps += ["-map", "[a]"]
    return ["-hide_banner", "-nostdin", "-nostats", "-v", "info", "-i", str(path),
            "-filter_complex", ";".join(graph), *maps, "-f", "null", "-"]


def decode_metrics(stderr: str) -> dict[str, Any]:
    """black_us: the summed black spans (microseconds); max_volume_db_x10: the last reported peak in tenths of a dB, None
    when no sample was decoded or the peak is -inf."""
    black_us = 0
    for start, end in _BLACK.findall(stderr):
        black_us += max(0, (_us(end) or 0) - (_us(start) or 0))
    samples = _N_SAMPLES.findall(stderr)
    peaks = _MAX_VOLUME.findall(stderr)
    peak = peaks[-1] if peaks else "-inf"
    max_x10 = None if (not samples or int(samples[-1]) == 0 or peak == "-inf") else int(round(float(peak) * 10))
    return {"black_us": black_us, "max_volume_db_x10": max_x10}


def media_checks(probe: dict[str, Any], expected: dict[str, Any], length_us: int, *, path: Path,
                 ffmpeg: Callable[[list[str]], ff.RunResult], profile: Mapping[str, Any] | None = None,
                 report_audio_samples: bool = False,
                 ) -> tuple[list[str], dict[str, Any]]:
    """S1.5-CHECKS / S1.5-QA2 on a probed file: the stream rules, then the integrity pass, then (only after a clean
    one) the black / silence analysis, with ``profile``'s thresholds (this module's by default; S2.2-SHARED).
    ``ffmpeg(args)`` runs FFmpeg on the caller's terms (cancellation, timeout). Returns (reasons, metrics); a failed
    analysis decode after a clean integrity pass is a TransientJobError (an anomaly, not a verdict)."""
    p = PROFILE if profile is None else profile
    reasons, metrics = stream_reasons(probe, expected, length_us, tolerance_us=p["duration_tolerance_us"])
    has_video, has_audio = VIDEO_STREAM_MISSING not in reasons, AUDIO_STREAM_MISSING not in reasons
    metrics.update(black_us=None, max_volume_db_x10=None)
    if has_video or has_audio:
        if not integrity_ok(ffmpeg(integrity_args(path, video=has_video, audio=has_audio, profile=p))):
            reasons.append(CORRUPT_MEDIA)
        else:
            decoded = ffmpeg(decode_args(path, video=has_video, audio=has_audio, profile=p))
            if not decoded.ok:                          # after a clean integrity pass: an anomaly, not a verdict
                raise TransientJobError("the analysis decode failed after a clean integrity pass")
            found = decode_metrics(decoded.stderr)
            if has_video:
                metrics["black_us"] = found["black_us"]
                base = metrics["video_duration_us"] or length_us
                if found["black_us"] * 100 >= base * p["black_min_percent"]:
                    reasons.append(BLACK_OUTPUT)
            if has_audio:
                if report_audio_samples:
                    reports = _N_SAMPLES.findall(decoded.stderr)
                    metrics["audio_samples"] = int(reports[-1]) if reports else 0
                    metrics["audio_peak_reported"] = bool(_MAX_VOLUME.findall(decoded.stderr))
                metrics["max_volume_db_x10"] = found["max_volume_db_x10"]
                peak = found["max_volume_db_x10"]
                if peak is None or peak <= p["silent_max_volume_db_x10"]:
                    reasons.append(SILENT_AUDIO)
    return reasons, metrics


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests wrap the tools or pass a clock."""

    run: Callable[..., ff.RunResult] = ff.run
    clock: Callable[[], float] = time.monotonic


@register(QUALITY.job_stage)
def quality_checks(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    if not isinstance(run_id, str):
        return {"skipped": "no run in the payload"}
    run = transition.begin(ctx.engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                           definition=QUALITY)
    if run is None:
        return {"skipped": "this attempt does not own the run"}              # plan §5.2: return normally
    attempt = _Attempt(ctx, deps, run)
    try:
        return attempt.execute()
    except QualityLost:
        return {"skipped": "the fence was lost during the stage"}
    except StageFailed as exc:
        ctx.check_cancelled()                                               # a cancelled attempt writes nothing
        done = transition.fail(ctx.engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                               code=exc.code)
        log.info("quality.failed", run=run_id, job=ctx.lease.job_id, code=exc.code, committed=done)
        return {"run_id": run_id, "outcome": exc.code, "committed": done}


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps, run: dict[str, Any]) -> None:
        self.ctx, self.deps, self.run = ctx, deps, run
        self.engine = ctx.engine
        self.run_id, self.account_id = run["id"], run["account_id"]
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(ctx.settings.media_dir)
        self.started = deps.clock()

    def execute(self) -> dict[str, Any]:
        if self.ctx.payload.get("account_id") != self.account_id:
            raise StageFailed(RUN_CONFIG_INVALID, "the job names another account")
        tools = ff.locate(self.ctx.settings.ffmpeg_candidates())
        if tools is None or tools.ffprobe is None:
            raise StageFailed(FFMPEG_MISSING, "ffmpeg / ffprobe not found")
        ffmpeg_fp, ffprobe_fp = ff.fingerprint(tools, "ffmpeg"), ff.fingerprint(tools, "ffprobe")
        if ffmpeg_fp is None or ffprobe_fp is None:
            raise StageFailed(FFMPEG_MISSING, "the FFmpeg / ffprobe build could not be fingerprinted")
        self.tools, self.fingerprints = tools, (ffmpeg_fp.sha256, ffprobe_fp.sha256)
        self.identity = qa_identity(*self.fingerprints)
        with self.engine.connect() as conn:
            ready = [dict(r) for r in conn.execute(select(_items).where(
                _items.c.pipeline_run_id == self.run_id, _items.c.account_id == self.account_id,
                _items.c.preview_state == "READY").order_by(_items.c.rank)).mappings()]
        results: dict[str, str] = {}
        reused: list[str] = []
        for item in ready:
            self.ctx.check_cancelled()                                      # S1.5-CANCEL: before each item
            row = self._preview_row(item)
            if self._current(item, row):
                results[item["id"]] = item["suggestion_qa_state"]
                reused.append(item["id"])
                continue
            state, record = self._check(item, row)
            self.ctx.check_cancelled()                                      # before the result commit
            if not transition.record_quality(
                    self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token, item_id=item["id"],
                    preview_artifact_id=item["suggestion_preview_artifact_id"], state=state, findings=[record]):
                raise QualityLost()
            results[item["id"]] = state
            log.info("quality.item", run=self.run_id, item=item["id"], state=state, reasons=record["reasons"])
        self.ctx.check_cancelled()                                          # before the run's finish
        new_state = transition.finish_quality(
            self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token, requires=self._all_current,
            timings={"quality_s": round(self.deps.clock() - self.started, 3)})
        if new_state is None:
            return {"skipped": "the fence was lost before the finish"}
        log.info("quality.finished", run=self.run_id, job=self.job_id, state=new_state)
        return {"run_id": self.run_id, "state": new_state, "qa_identity": self.identity, "results": results,
                "reused": reused}

    # -- the exact preview (S1.5-INPUT) ---------------------------------------------------------------------------
    def _preview_row(self, item: dict[str, Any]) -> dict[str, Any] | None:
        artifact_id = item["suggestion_preview_artifact_id"]
        if artifact_id is None:
            return None
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.id == artifact_id, _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.content_item_id == item["id"], _art.c.artifact_class == PREVIEW_CLASS,
                _art.c.state == "COMPLETE")).mappings().first()
        return dict(row) if row is not None else None

    def _record(self, item: dict[str, Any], row: dict[str, Any] | None, result: str, reasons: list[str],
                metrics: dict[str, Any]) -> dict[str, Any]:
        return {"layer": LAYER, "algo": QA_ALGO, "qa_identity": self.identity,
                "ffmpeg_fingerprint_sha256": self.fingerprints[0], "ffprobe_fingerprint_sha256": self.fingerprints[1],
                "preview_artifact_id": item["suggestion_preview_artifact_id"],
                "preview_sha256": row["sha256"] if row is not None else None, "result": result,
                "reasons": sorted(set(reasons)), "metrics": metrics}

    def _current(self, item: dict[str, Any], row: dict[str, Any] | None) -> bool:
        """S1.5-REUSE: a result already committed under this identity for the item's current preview is final. A PASS /
        FAIL also names the same preview bytes; an ERROR (the preview was gone or damaged) names the same preview id."""
        technical = [r for r in item["suggestion_qa_findings"] or [] if isinstance(r, dict) and r.get("layer") == LAYER]
        if len(technical) != 1 or technical[0].get("qa_identity") != self.identity \
                or technical[0].get("preview_artifact_id") != item["suggestion_preview_artifact_id"]:
            return False
        if item["suggestion_qa_state"] == "ERROR":
            return True
        return item["suggestion_qa_state"] in ("PASS", "FAIL") and row is not None \
            and (row["id"], row["sha256"]) == (technical[0].get("preview_artifact_id"), technical[0].get("preview_sha256"))

    def _all_current(self, conn: Connection, ready: list[dict[str, Any]]) -> None:
        # S1.5-COMMIT: every READY item carries a result of THIS identity for its current preview.
        for item in ready:
            technical = [r for r in item["suggestion_qa_findings"] or [] if isinstance(r, dict)
                         and r.get("layer") == LAYER]
            if len(technical) != 1 or technical[0].get("qa_identity") != self.identity \
                    or technical[0].get("preview_artifact_id") != item["suggestion_preview_artifact_id"]:
                raise TransientJobError(f"item {item['id']} has no current QA result")

    # -- the checks (S1.5-CHECKS) ----------------------------------------------------------------------------------
    def _check(self, item: dict[str, Any], row: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
        length_us = item["source_end_us"] - item["source_start_us"]
        if row is None:
            return "ERROR", self._record(item, row, "ERROR", [PREVIEW_MISSING], {})
        path = self.paths.resolve_rel(self.account_id, row["rel_path"])
        try:
            if not path.is_file():
                return "ERROR", self._record(item, row, "ERROR", [PREVIEW_MISSING], {})
            intact = path.stat().st_size == row["size_bytes"] and \
                artifacts.sha256_checked(path, self.ctx.check_cancelled) == row["sha256"]
        except OSError:
            raise TransientJobError("the preview could not be read") from None
        if not intact:
            return "ERROR", self._record(item, row, "ERROR", [PREVIEW_CORRUPTED], {})
        expected = row["media_info"] if isinstance(row["media_info"], dict) else {}
        if not all(k in expected for k in ("video_codec", "audio_codec", "width", "height", "fps")):
            return "ERROR", self._record(item, row, "ERROR", [PREVIEW_CORRUPTED], {})
        probe = self._tool(self.tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_format",
                                                "-show_streams", str(path)])
        try:
            parsed = json.loads(probe.stdout) if probe.ok else None
        except json.JSONDecodeError:
            parsed = None
        if not isinstance(parsed, dict):
            return "FAIL", self._record(item, row, "FAIL", [CORRUPT_MEDIA], {"expected_duration_us": length_us})
        reasons, metrics = media_checks(parsed, expected, length_us, path=path,
                                        ffmpeg=lambda args: self._tool(self.tools.ffmpeg, args))
        result = "FAIL" if reasons else "PASS"
        return result, self._record(item, row, result, reasons, metrics)

    def _tool(self, exe: Path, args: list[str]) -> ff.RunResult:
        result = self.deps.run(exe, args, timeout=PROBE_TIMEOUT_S, cancel=self.ctx.cancel)
        if result.returncode == ff.CANCELLED_RC:
            self.ctx.check_cancelled()
            raise TransientJobError(f"{exe.stem} was stopped")
        if result.returncode == ff.TIMEOUT_RC:
            raise TransientJobError(f"{exe.stem} timed out on a preview")
        return result
