"""The ``s1.prepare`` stage (S1 plan §5.1, §5.2, §5.6, §5.7, §9).

Output: ``media_info`` (ffprobe facts on the SOURCE_LOCAL artifact) after validation, an ASR_AUDIO
artifact (16 kHz mono PCM WAV whose sample 0 is SOURCE 0, the container presentation start) and a
SCENES artifact (scene-change times in SOURCE microseconds from FFmpeg ``scdet``; fallback
``select=gt(scene,T)``; if neither works the list is empty, because scenes are optional, plan §9).
Then one fenced commit enqueues ``s1.transcribe`` and moves ``current_job_id`` (pipeline.transition).

Inert until activation (DECISIONS S1-DEFERRED-ACTIVATION): production finalize enqueues no job, so
only an explicitly created ``s1.prepare`` job reaches this handler. A run without a pinned ASR device in
its ``config_snapshot`` (all pre-activation development runs) is refused with RUN_CONFIG_INVALID.

FFmpeg / ffprobe are the system tools located by absolute path (settings); no Python media or ASR
package is imported. Work happens in ``data/temp/<job_id>/<token[:8]>`` with no transaction open;
outputs move to new artifact-id paths without overwrite and become COMPLETE only in the commit.
"""

from __future__ import annotations

import errno
import hashlib
import json
import shutil
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select, update

from factory.backend.core import ffmpeg as ff
from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import transition
from factory.backend.pipeline.stages import PREPARE, TRANSCRIBE, run_resource_class
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import register

_art = Artifact.__table__

ASR_PARAMS = {"sample_rate": 16000, "channels": 1, "codec": "pcm_s16le", "container": "wav",
              "aligned_to": "SOURCE_0"}
SCENES_PARAMS = {"method": "scdet", "scdet_threshold": 10.0, "fallback": "select", "select_threshold": 0.3}
PROBE_TIMEOUT_S = 120.0
GIB = 1024**3
WAV_BYTES_PER_SECOND = 16000 * 2
# aresample with async compensation: output sample n is input time n/16000 from SOURCE 0; leading gaps and
# gaps inside the stream are filled with silence, audio before SOURCE 0 is dropped (plan §5.6).
ASR_ALIGN_FILTER = "aresample=16000:async=1:first_pts=0"


class DiskFull(Exception):
    """No room for the stage's outputs (plan §6.4: one transient retry, then FAILED DISK_FULL)."""


class PrepareFailed(Exception):
    """A domain outcome: the run is closed FAILED with ``code`` (plan §5.2, §15)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


def producer_key(artifact_class: str, input_sha256s: list[str], params: dict[str, Any], slot: str | None = None) -> str:
    """Plan §3.2: sha256(class + input sha256s + params hash + slot). Every input the output depends on."""
    payload = {"class": artifact_class, "inputs": input_sha256s, "params": params, "slot": slot}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# -- ffprobe -> media_info (plan §5.6, §5.7) ------------------------------------------------------------


def _us(value: Any) -> int | None:
    try:
        return int(round(float(value) * 1_000_000))
    except (TypeError, ValueError):
        return None


def _ratio(value: Any) -> Fraction | None:
    if not isinstance(value, str) or ":" not in value and "/" not in value:
        return None
    num, _, den = value.replace(":", "/").partition("/")
    try:
        n, d = int(num), int(den)
    except ValueError:
        return None
    return Fraction(n, d) if n > 0 and d > 0 else None


def _rotation(stream: dict[str, Any]) -> int:
    """Clockwise display rotation in {0, 90, 180, 270} from the display-matrix side data (or the old tag)."""
    degrees: Any = None
    for side in stream.get("side_data_list") or []:
        if side.get("side_data_type") == "Display Matrix" and "rotation" in side:
            degrees = side["rotation"]
    if degrees is None:
        degrees = (stream.get("tags") or {}).get("rotate")
    try:
        return int(round(float(degrees))) % 360 if degrees is not None else 0
    except (TypeError, ValueError):
        return 0


def media_info_from_probe(probe: dict[str, Any]) -> dict[str, Any]:
    """The typed ffprobe summary stored on the SOURCE_LOCAL artifact. Raises PrepareFailed when unusable."""
    fmt = probe.get("format") or {}
    streams = probe.get("streams") or []
    origin_us = _us(fmt.get("start_time")) or 0
    duration_us = _us(fmt.get("duration"))
    if duration_us is None or duration_us <= 0:
        raise PrepareFailed("MEDIA_CORRUPTED", "no usable duration")
    summary: list[dict[str, Any]] = []
    video = audio = None
    for s in streams:
        item: dict[str, Any] = {
            "index": s.get("index"), "codec_type": s.get("codec_type"), "codec_name": s.get("codec_name"),
            "time_base": s.get("time_base"), "start_time_us": _us(s.get("start_time")),
            "duration_us": _us(s.get("duration")),
        }
        if s.get("codec_type") == "video":
            attached = bool((s.get("disposition") or {}).get("attached_pic"))
            width, height = s.get("width"), s.get("height")
            rotation = _rotation(s)
            sar = _ratio(s.get("sample_aspect_ratio")) or Fraction(1)
            effective_w = effective_h = None
            if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                display_w, display_h = round(width * sar), height       # SAR stretches the coded width
                effective_w, effective_h = (display_h, display_w) if rotation in (90, 270) else (display_w, display_h)
            item.update({
                "width": width, "height": height, "attached_pic": attached,
                "sample_aspect_ratio": s.get("sample_aspect_ratio"), "display_aspect_ratio": s.get("display_aspect_ratio"),
                "r_frame_rate": s.get("r_frame_rate"), "avg_frame_rate": s.get("avg_frame_rate"),
                "rotation": rotation, "effective_width": effective_w, "effective_height": effective_h,
                # Informational only (plan §5.7): no S1 behaviour depends on detecting VFR.
                "vfr_suspected": bool(s.get("r_frame_rate") and s.get("avg_frame_rate")
                                      and _ratio(s.get("r_frame_rate")) != _ratio(s.get("avg_frame_rate"))),
            })
            if video is None and not attached and effective_w:
                video = item
        elif s.get("codec_type") == "audio":
            item.update({"sample_rate": s.get("sample_rate"), "channels": s.get("channels"),
                         "channel_layout": s.get("channel_layout")})
            if audio is None:
                audio = item
        summary.append(item)
    if video is None:
        raise PrepareFailed("MEDIA_UNSUPPORTED", "no video stream")
    if audio is None:
        raise PrepareFailed("MEDIA_UNSUPPORTED", "no audio stream")
    audio_start = audio["start_time_us"] if audio["start_time_us"] is not None else origin_us
    video_start = video["start_time_us"] if video["start_time_us"] is not None else origin_us
    return {
        "schema": 1,
        "format_name": fmt.get("format_name"),
        "duration_us": duration_us,
        "source_origin_us": origin_us,                     # SOURCE 0 = the container presentation start
        "audio_offset_us": audio_start - origin_us,
        "video_offset_us": video_start - origin_us,
        "video_stream_index": video["index"],
        "audio_stream_index": audio["index"],
        "effective_width": video["effective_width"],
        "effective_height": video["effective_height"],
        "rotation": video["rotation"],
        "vfr_suspected": video["vfr_suspected"],
        "streams": summary,
    }


# -- the stage ------------------------------------------------------------------------------------


@dataclass
class _Output:
    artifact_id: str
    artifact_class: str
    key: str
    path: Path
    ext: str
    media_type: str
    retention: str
    params: dict[str, Any]
    extra: dict[str, Any]


def _probe(tools: ff.FFmpegTools, src: Path) -> dict[str, Any]:
    if tools.ffprobe is None:
        raise PrepareFailed("FFMPEG_MISSING", "ffprobe not found")
    result = ff.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                                    str(src)], timeout=PROBE_TIMEOUT_S)
    if result.returncode == -1 and result.stderr.startswith("timeout"):
        raise TransientJobError("ffprobe timed out")
    if not result.ok:
        raise PrepareFailed("MEDIA_CORRUPTED", "ffprobe could not read the file")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise PrepareFailed("MEDIA_CORRUPTED", "ffprobe output unreadable") from None


def _disk_low(workdir: Path, need_bytes: int, critical_gb: float) -> bool:
    free = shutil.disk_usage(workdir).free
    return free < critical_gb * GIB or free < need_bytes


def _out_of_space(stderr: str) -> bool:
    return "no space left" in stderr.lower() or "disk full" in stderr.lower()


def _extract_asr_audio(tools: ff.FFmpegTools, src: Path, info: dict[str, Any], out: Path,
                       disk_low: Callable[[], bool]) -> None:
    """16 kHz mono s16 WAV aligned to SOURCE 0 (plan §5.6), gaps kept as silence."""
    timeout = max(600.0, info["duration_us"] / 1_000_000)
    result = ff.run(tools.ffmpeg, ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-i", str(src),
                                   "-map", f"0:{info['audio_stream_index']}", "-vn", "-sn", "-dn",
                                   "-af", ASR_ALIGN_FILTER, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                                   "-f", "wav", str(out)], timeout=timeout)
    if result.returncode == -1:
        raise TransientJobError("audio extraction timed out")
    if not result.ok:
        if _out_of_space(result.stderr) or disk_low():
            raise DiskFull("no room for the extracted audio")
        raise PrepareFailed("MEDIA_CORRUPTED", "the audio could not be decoded")
    try:
        with wave.open(str(out), "rb") as w:
            ok = (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2) and w.getnframes() > 0
    except (wave.Error, EOFError):
        ok = False
    if not ok:
        raise PrepareFailed("MEDIA_CORRUPTED", "the extracted audio is not 16 kHz mono PCM")


def _scene_times(tools: ff.FFmpegTools, src: Path, info: dict[str, Any], workdir: Path,
                 disk_low: Callable[[], bool]) -> tuple[str, list[int]]:
    """Scene-change times in SOURCE microseconds: scdet, then select=gt(scene,T), else none.

    Scenes are optional (plan §9): a timeout gives method ``none`` instead of failing the run (the
    select fallback would be as slow). A ``none`` result is never reused by a later attempt.
    """
    attempts = [("scdet", f"scdet=threshold={SCENES_PARAMS['scdet_threshold']}:sc_pass=1"),
                ("select", f"select=gt(scene\\,{SCENES_PARAMS['select_threshold']})")]
    timeout = max(600.0, info["duration_us"] / 1_000_000 * 2)
    for method, graph in attempts:
        listing = workdir / f"scenes-{method}.txt"
        listing.unlink(missing_ok=True)
        # A relative file name in the filtergraph, with cwd = the attempt directory: no path escaping.
        result = ff.run(tools.ffmpeg, ["-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(src),
                                       "-map", f"0:{info['video_stream_index']}", "-an", "-sn", "-dn",
                                       "-vf", f"{graph},metadata=mode=print:file={listing.name}",
                                       "-f", "null", "-"], timeout=timeout, cwd=workdir)
        if result.returncode == -1:
            return "none", []
        if not result.ok or not listing.exists():
            if _out_of_space(result.stderr) or disk_low():
                raise DiskFull("no room for scene detection")
            continue
        times = []
        for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("frame:") and "pts_time:" in line:
                value = _us(line.rsplit("pts_time:", 1)[1].split()[0])
                if value is not None:
                    times.append(value)
        return method, sorted(set(times))
    return "none", []


def _file_ok(path: Path, size: int) -> bool:
    return path.is_file() and path.stat().st_size == size


def _reusable(paths: MediaPaths, account_id: str, row: dict[str, Any], ctx: JobContext) -> bool:
    """An earlier COMPLETE output may be reused only if it is intact (plan G2) and a real result."""
    path = paths.resolve_rel(account_id, row["rel_path"])
    if not _file_ok(path, row["size_bytes"]):
        return False
    if row["artifact_class"] == "SCENES" and (row.get("media_info") or {}).get("method") in (None, "none"):
        return False                                     # a scene list from a failed or timed-out detection
    return _sha256(path, ctx) == row["sha256"]          # the bytes must be the recorded ones (sha256)


def _sha256(path: Path, ctx: JobContext) -> str:
    """sha256 of a file, checking for cancellation between chunks (plan §5.2 step 3)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(8 * 1024 * 1024):
            digest.update(chunk)
            ctx.check_cancelled()
    return digest.hexdigest()


@register(PREPARE.job_stage)
def prepare(ctx: JobContext) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    job_id, token = ctx.lease.job_id, ctx.lease.token
    if not isinstance(run_id, str):
        return {"skipped": "no run in the payload"}
    run = transition.begin(ctx.engine, run_id=run_id, job_id=job_id, token=token, definition=PREPARE)
    if run is None:
        return {"skipped": "this attempt does not own the run"}           # plan §5.2: return normally
    started = time.monotonic()
    paths = MediaPaths(ctx.settings.media_dir)
    try:
        return _prepare(ctx, paths, run, started)
    except PrepareLost:
        return {"skipped": "the fence was lost during the stage"}
    except DiskFull as exc:
        if ctx.lease.attempt <= 1:
            raise TransientJobError(str(exc)) from None                      # plan §6.4: one transient retry
        transition.fail(ctx.engine, run_id=run_id, job_id=job_id, token=token, code="DISK_FULL")
        return {"run_id": run_id, "outcome": "DISK_FULL"}
    except PrepareFailed as exc:
        transition.fail(ctx.engine, run_id=run_id, job_id=job_id, token=token, code=exc.code)
        return {"run_id": run_id, "outcome": exc.code}
    finally:
        shutil.rmtree(ctx.settings.temp_dir / job_id / token[:8], ignore_errors=True)


def _prepare(ctx: JobContext, paths: MediaPaths, run: dict[str, Any], started: float) -> dict[str, Any]:
    run_id, account_id = run["id"], run["account_id"]
    job_id, token = ctx.lease.job_id, ctx.lease.token
    try:
        run_resource_class(TRANSCRIBE, run.get("config_snapshot") or {})
    except ValueError:
        raise PrepareFailed("RUN_CONFIG_INVALID", "the run has no pinned ASR device (pre-activation run)") from None

    # 1. The source: the run's SOURCE_LOCAL artifact, its file, its size and its sha256 (the identity).
    with ctx.engine.connect() as conn:
        source = conn.execute(select(_art).where(
            _art.c.id == run["source_artifact_id"], _art.c.account_id == account_id,
            _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE")).mappings().first()
    if source is None:
        raise PrepareFailed("SOURCE_MISSING", "no complete source artifact")
    src = paths.resolve_rel(account_id, source["rel_path"])
    if not src.is_file():
        raise PrepareFailed("SOURCE_MISSING", "the source file is missing")
    if src.stat().st_size != source["size_bytes"]:
        raise PrepareFailed("SOURCE_CORRUPTED", "the source file size differs from its record")
    ctx.check_cancelled()
    if _sha256(src, ctx) != source["sha256"]:
        raise PrepareFailed("SOURCE_CORRUPTED", "the source file content differs from its record")
    ctx.check_cancelled()

    tools = ff.locate(ctx.settings.ffmpeg_candidates())
    if tools is None:
        raise PrepareFailed("FFMPEG_MISSING", "ffmpeg not found")

    # 2. media_info and validation (always: cheap, and it decides whether the outputs can exist at all).
    info = media_info_from_probe(_probe(tools, src))
    ctx.check_cancelled()

    # 3. Already done? (plan §5.2 step 2) A COMPLETE output whose file is gone or changed is demoted first
    #    (plan G2) so it can be regenerated under the partial unique index.
    keys = {"ASR_AUDIO": producer_key("ASR_AUDIO", [source["sha256"]], ASR_PARAMS),
            "SCENES": producer_key("SCENES", [source["sha256"]], SCENES_PARAMS)}
    reused: dict[str, str] = {}
    with ctx.engine.connect() as conn:
        done = conn.execute(select(_art).where(_art.c.pipeline_run_id == run_id, _art.c.state == "COMPLETE",
                                               _art.c.producer_key.in_(list(keys.values())))).mappings().all()
    for row in done:
        if _reusable(paths, account_id, dict(row), ctx):
            reused[row["artifact_class"]] = row["id"]
        else:
            _demote(ctx, run_id, row["id"])

    # 4. Work in the attempt directory, no transaction open. Refuse early when the disk cannot hold it.
    workdir = ctx.settings.temp_dir / job_id / token[:8]
    workdir.mkdir(parents=True, exist_ok=True)
    need = 0 if "ASR_AUDIO" in reused else int(info["duration_us"] / 1_000_000 * WAV_BYTES_PER_SECOND * 1.1)

    def disk_low() -> bool:
        return _disk_low(workdir, need, ctx.settings.disk_critical_gb)

    if disk_low():
        raise DiskFull("not enough free disk space for the prepared audio")
    outputs: list[_Output] = []
    scenes_method = None
    if "ASR_AUDIO" not in reused:
        wav = workdir / "asr_audio.wav"
        _extract_asr_audio(tools, src, info, wav, disk_low)
        with wave.open(str(wav), "rb") as w:
            frames = w.getnframes()
        outputs.append(_Output(new_ulid(), "ASR_AUDIO", keys["ASR_AUDIO"], wav, ".wav", "audio/wav", "CACHE",
                               ASR_PARAMS, {"frames": frames, "sample_rate": 16000, "channels": 1,
                                            "duration_us": frames * 1_000_000 // 16000,
                                            "source_origin_us": info["source_origin_us"],
                                            "audio_offset_us": info["audio_offset_us"],
                                            "alignment": ASR_ALIGN_FILTER}))
        ctx.check_cancelled()
    if "SCENES" not in reused:
        scenes_method, times = _scene_times(tools, src, info, workdir, disk_low)
        doc = workdir / "scenes.json"
        try:
            doc.write_text(json.dumps({"schema": 1, "time_domain": "SOURCE", "method": scenes_method,
                                       "params": SCENES_PARAMS, "boundaries_us": times}, sort_keys=True),
                           encoding="utf-8")
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise DiskFull("no room for the scene list") from None
            raise
        outputs.append(_Output(new_ulid(), "SCENES", keys["SCENES"], doc, ".json", "application/json",
                               "KEEP_WITH_RUN", SCENES_PARAMS, {"method": scenes_method, "count": len(times)}))
        ctx.check_cancelled()

    # 5. New artifact-id paths, no overwrite. Not COMPLETE until the commit; an attempt that dies here only
    #    leaves an unreferenced file of its own (orphan sweep, plan G4).
    version_line, _major = ff.version(tools)
    rows: list[dict[str, Any]] = []
    finals: list[tuple[Path, int]] = []
    now = utcnow()
    for out in outputs:
        rel = paths.run_rel_path(run_id, out.artifact_id, out.ext)
        final = paths.resolve_rel(account_id, rel)
        final.parent.mkdir(parents=True, exist_ok=True)
        size, digest = out.path.stat().st_size, sha256_file(out.path)
        try:
            move_no_overwrite(out.path, final)
        except PermissionError:
            raise TransientJobError("an output file is locked") from None
        finals.append((final, size))
        rows.append({
            "id": out.artifact_id, "account_id": account_id, "pipeline_run_id": run_id, "artifact_class": out.artifact_class,
            "state": "COMPLETE", "producer_key": out.key, "rel_path": rel, "sha256": digest, "size_bytes": size,
            "media_type": out.media_type, "time_domain": "SOURCE", "derived_from_id": source["id"],
            "producer": {"tool": "ffmpeg", "version": version_line, "params": out.params, "job_id": job_id,
                         "attempt": ctx.lease.attempt},
            "media_info": out.extra, "retention_class": out.retention, "created_at": now, "updated_at": now,
            "version": 1,
        })

    def store_media_info(conn: Connection) -> None:
        # Plan G4: the commit checks its outputs are still in place before marking them COMPLETE.
        for final, size in finals:
            if not _file_ok(final, size):
                raise TransientJobError("an output file disappeared before the commit")
        # The ffprobe facts belong to the source (plan §3.5); identical bytes give identical facts.
        conn.execute(update(_art).where(_art.c.id == source["id"], _art.c.media_info.is_(None))
                     .values(media_info=info, updated_at=now))

    next_job = transition.advance(ctx.engine, run_id=run_id, job_id=job_id, token=token, definition=PREPARE,
                                  artifacts=rows, timings={"prepare_s": round(time.monotonic() - started, 3)},
                                  also=store_media_info, now=now)
    if next_job is None:
        return {"skipped": "the fence was lost before the commit"}
    produced = {r["artifact_class"]: r["id"] for r in rows}
    return {"run_id": run_id, "next_job_id": next_job, "asr_audio": produced.get("ASR_AUDIO") or reused["ASR_AUDIO"],
            "scenes": produced.get("SCENES") or reused["SCENES"], "reused": sorted(reused),
            "scenes_method": scenes_method}


def _demote(ctx: JobContext, run_id: str, artifact_id: str) -> None:
    """Plan G2: a COMPLETE row whose file is gone leaves COMPLETE (fenced) before it is regenerated."""
    with write_transaction(ctx.engine) as conn:
        if not transition.owns(conn, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token):
            raise PrepareLost()
        conn.execute(update(_art).where(_art.c.id == artifact_id, _art.c.state == "COMPLETE")
                     .values(state="FAILED", updated_at=utcnow()))


class PrepareLost(Exception):
    """The fence was lost mid-stage; the handler stops without writing more."""
