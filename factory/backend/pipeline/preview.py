"""s1.preview: one ContentItem -> its SUGGESTION_PREVIEW (S1 plan §5.2, G2, G4; DECISIONS S1.4-*).

One attempt, in this order; no database transaction is open while the source is hashed or FFmpeg runs:

1. The per-item fence (``transition.begin_preview``, S1.4-FENCE): exactly the payload's item, still this job's in the
   payload's generation, its run in fan-out, the lease held. Otherwise the handler returns and writes nothing.
2. The input (S1.4-INPUT): the run's own SOURCE_LOCAL artifact, intact (G2), and its ``media_info`` from s1.prepare;
   the item's immutable SOURCE range checked against it (S1.4-RANGE).
3. Reuse (S1.4-REUSE): an intact COMPLETE preview of this item under the expected key (S1.4-KEY) is committed again
   without FFmpeg; a broken one is demoted under the fence first.
4. FFmpeg in the attempt directory (S1.4-FORMAT, S1.4-FRAMING), cancellable while it runs (S1.4-CANCEL); ffprobe
   validates the file; it moves without overwrite to its artifact-id path; ONE fenced commit (``commit_preview``,
   S1.4-COMMIT) inserts the row and sets the item READY.

Failures (S1.4-OUTCOMES) are a ``PermanentJobError`` named by its code, or a ``TransientJobError``; reconcile_fanout fails
the item once its job is dead. No caption is rendered (S1.4-CAPTION) and neither the ASR configuration nor the
TRANSCRIPT is read (S1.4-ASR). The stage calls no AI and no provider, uses no GPU and publishes nothing.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from factory.backend.core import ffmpeg as ff
from factory.backend.core.atomic import move_no_overwrite
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.pipeline import artifacts, transition
from factory.backend.pipeline.stages import PREVIEW
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art = Artifact.__table__

ARTIFACT_CLASS = "SUGGESTION_PREVIEW"
SCHEMA = 1
ALGO = "s1.preview/1"                   # bumped whenever the filter graphs or the profile change the bytes
WIDTH, HEIGHT, FPS = 720, 1280, 30
BLUR = "boxblur=20:2"
AUDIO_FILTER = "aresample=48000:async=1:first_pts=0"
PROFILE = {"container": "mp4", "faststart": True, "bitexact": True, "width": WIDTH, "height": HEIGHT, "fps": FPS,
           "pix_fmt": "yuv420p", "video_codec": "libx264", "preset": "veryfast", "crf": 26, "profile": "high", "gop": 60,
           "threads": 4, "audio_codec": "aac", "audio_rate": 48000, "audio_channels": 2, "audio_bitrate": "128k",
           "audio_filter": AUDIO_FILTER, "blur": BLUR}
MEDIA_TYPE = "video/mp4"
EXT = ".mp4"
MAX_RANGE_US = 600_000_000              # S1.4-RANGE: a preview is never longer than 10 minutes
DURATION_TOLERANCE_US = 100_000
PROBE_TIMEOUT_S = 120.0
BYTES_PER_SECOND = 1_000_000            # a generous upper bound for the profile (8 Mbit/s), for the disk check
GIB = 1024**3

# S1.4-OUTCOMES: the codes a failed preview job's last_error starts with.
PREVIEW_INPUT_INVALID = "PREVIEW_INPUT_INVALID"
SOURCE_MISSING = "SOURCE_MISSING"
SOURCE_CORRUPTED = "SOURCE_CORRUPTED"
FFMPEG_MISSING = "FFMPEG_MISSING"
PREVIEW_RENDER_FAILED = "PREVIEW_RENDER_FAILED"
DISK_FULL = "DISK_FULL"

# S1.4-FRAMING: one fixed graph per frozen policy. Pixels are made square first (display width = coded width x SAR).
_SQUARE = "scale='trunc(iw*sar/2)*2':ih,setsar=1"
_COVER = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT}"
_FIT = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:force_divisible_by=2"
_OUT = f"setsar=1,fps={FPS},format=yuv420p"
FRAMING_GRAPHS = {
    "CENTER": f"{_SQUARE},{_COVER},{_OUT}",
    "FIT_BLUR": f"{_SQUARE},split=2[bg][fg];[bg]{_COVER},{BLUR}[b];[fg]{_FIT}[f];[b][f]overlay=(W-w)/2:(H-h)/2,{_OUT}",
}


class PreviewFailed(Exception):
    """A permanent outcome of this item's preview (S1.4-OUTCOMES)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


class DiskFull(Exception):
    """No room for the preview (one transient retry, then DISK_FULL, as in s1.prepare)."""


class PreviewLost(Exception):
    """The item fence was lost mid-stage; the handler stops without writing more."""


@dataclass(frozen=True)
class SourceFacts:
    """What the preview needs from the source's ``media_info`` (written by s1.prepare)."""

    duration_us: int
    video_index: int
    audio_index: int


def _seconds(us: int) -> str:
    """Exact decimal seconds for FFmpeg (no float rounding)."""
    return f"{us // 1_000_000}.{us % 1_000_000:06d}"


def source_facts(media_info: Any) -> SourceFacts:
    info = media_info if isinstance(media_info, dict) else {}
    values = (info.get("duration_us"), info.get("video_stream_index"), info.get("audio_stream_index"))
    if not all(type(v) is int for v in values) or values[0] <= 0 or min(values[1:]) < 0:
        raise PreviewFailed(PREVIEW_INPUT_INVALID, "the source has no usable media_info (not prepared)")
    return SourceFacts(*values)


def checked_range(item: dict[str, Any], facts: SourceFacts) -> tuple[int, int]:
    """S1.4-RANGE: the item's immutable SOURCE range, within the source and at most MAX_RANGE_US long."""
    start, end = item.get("source_start_us"), item.get("source_end_us")
    if not (type(start) is int and type(end) is int and 0 <= start < end <= facts.duration_us):
        raise PreviewFailed(PREVIEW_INPUT_INVALID, "the item's range is not inside the source")
    if end - start > MAX_RANGE_US:
        raise PreviewFailed(PREVIEW_INPUT_INVALID, "the item's range is longer than a preview may be")
    return start, end


def preview_params(*, start_us: int, end_us: int, framing_policy: str, facts: SourceFacts,
                   ffmpeg_fingerprint: str) -> dict[str, Any]:
    """S1.4-KEY: every parameter that changes the preview bytes (the source sha256 is the key's input), the FFmpeg build
    included (``core.ffmpeg.fingerprint``): bytes are reproducible only within one build."""
    if framing_policy not in FRAMING_GRAPHS:
        raise PreviewFailed(PREVIEW_INPUT_INVALID, "the item's framing policy has no preview graph")
    return {"schema": SCHEMA, "algo": ALGO, "time_domain": "SOURCE", "start_us": start_us, "end_us": end_us,
            "framing_policy": framing_policy, "video_stream_index": facts.video_index,
            "audio_stream_index": facts.audio_index, "profile": PROFILE,
            "ffmpeg_fingerprint_sha256": ffmpeg_fingerprint}


def preview_key(source_sha256: str, params: dict[str, Any], rank: int) -> str:
    return artifacts.producer_key(ARTIFACT_CLASS, [source_sha256], params, slot=f"rank:{rank}")


def render_args(src: Path, out: Path, params: dict[str, Any]) -> list[str]:
    """The exact FFmpeg argv (S1.4-FORMAT): an explicit list, never a shell string; only numbers and fixed names."""
    p = PROFILE
    graph = f"[0:{params['video_stream_index']}]{FRAMING_GRAPHS[params['framing_policy']]}[v]"
    return ["-hide_banner", "-nostdin", "-y", "-loglevel", "error",
            "-ss", _seconds(params["start_us"]), "-t", _seconds(params["end_us"] - params["start_us"]), "-i", str(src),
            "-filter_complex", graph, "-map", "[v]", "-map", f"0:{params['audio_stream_index']}", "-af", AUDIO_FILTER,
            "-c:v", p["video_codec"], "-preset", p["preset"], "-crf", str(p["crf"]), "-profile:v", p["profile"],
            "-g", str(p["gop"]), "-threads", str(p["threads"]),
            "-c:a", p["audio_codec"], "-b:a", p["audio_bitrate"], "-ac", str(p["audio_channels"]),
            "-ar", str(p["audio_rate"]),
            "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn",
            "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-movflags", "+faststart", "-f", "mp4", str(out)]


def _us(value: Any) -> int | None:
    try:
        return int(round(float(value) * 1_000_000))
    except (TypeError, ValueError):
        return None


def validated_facts(probe: dict[str, Any], length_us: int) -> dict[str, Any]:
    """S1.4-RANGE after FFmpeg: one h264 WIDTHxHEIGHT and one aac stream, each within the tolerance of the range."""
    streams = probe.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if len(streams) != 2 or len(video) != 1 or len(audio) != 1:
        raise PreviewFailed(PREVIEW_RENDER_FAILED, "the preview does not have exactly one video and one audio stream")
    v, a = video[0], audio[0]
    if (v.get("codec_name"), v.get("width"), v.get("height"), a.get("codec_name")) != ("h264", WIDTH, HEIGHT, "aac"):
        raise PreviewFailed(PREVIEW_RENDER_FAILED, "the preview streams are not the preview profile")
    durations = [_us(v.get("duration")), _us(a.get("duration"))]
    if any(d is None or abs(d - length_us) > DURATION_TOLERANCE_US for d in durations):
        raise PreviewFailed(PREVIEW_RENDER_FAILED, "the preview length is not the item's range")
    return {"schema": SCHEMA, "time_domain": "CLIP", "duration_us": max(durations), "video_duration_us": durations[0],
            "audio_duration_us": durations[1], "width": WIDTH, "height": HEIGHT, "fps": FPS, "video_codec": "h264",
            "audio_codec": "aac", "format_name": (probe.get("format") or {}).get("format_name")}


def _out_of_space(stderr: str) -> bool:
    return "no space left" in stderr.lower() or "disk full" in stderr.lower()


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests wrap FFmpeg or pass a clock."""

    run: Callable[..., ff.RunResult] = ff.run
    clock: Callable[[], float] = time.monotonic


@register(PREVIEW.job_stage)
def preview(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    payload = ctx.payload
    run_id, account_id, item_id = payload.get("run_id"), payload.get("account_id"), payload.get("content_item_id")
    generation = payload.get("generation")
    if not (all(isinstance(v, str) and v for v in (run_id, account_id, item_id))
            and type(generation) is int and generation >= 0):
        raise PermanentJobError(f"{PREVIEW_INPUT_INVALID}: the payload does not name a run, account, item and generation")
    owned = transition.begin_preview(ctx.engine, run_id=run_id, account_id=account_id, item_id=item_id,
                                     generation=generation, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                     definition=PREVIEW)
    if owned is None:
        return {"skipped": "this attempt does not own the item"}              # plan §5.2: return normally
    attempt = _Attempt(ctx, deps, owned["run"], owned["item"], generation)
    try:
        return attempt.execute()
    except PreviewLost:
        return {"skipped": "the fence was lost during the stage"}
    except DiskFull as exc:
        ctx.check_cancelled()                                                   # a cancelled attempt is no outcome
        if ctx.lease.attempt <= 1:
            raise TransientJobError(str(exc)) from None
        raise PermanentJobError(f"{DISK_FULL}: {exc}") from None
    except PreviewFailed as exc:
        ctx.check_cancelled()
        log.info("preview.failed", run=run_id, item=item_id, job=ctx.lease.job_id, code=exc.code)
        raise PermanentJobError(str(exc)) from None
    finally:
        shutil.rmtree(attempt.workdir, ignore_errors=True)


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps, run: dict[str, Any], item: dict[str, Any], generation: int) -> None:
        self.ctx, self.deps, self.run, self.item, self.generation = ctx, deps, run, item, generation
        self.engine = ctx.engine
        self.run_id, self.account_id, self.item_id = run["id"], run["account_id"], item["id"]
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(ctx.settings.media_dir)
        self.workdir = ctx.settings.temp_dir / self.job_id / self.token[:8]
        self.started = deps.clock()

    def _fence(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "account_id": self.account_id, "item_id": self.item_id,
                "generation": self.generation, "job_id": self.job_id, "token": self.token, "definition": PREVIEW}

    def execute(self) -> dict[str, Any]:
        source, src = self._source()
        facts = source_facts(source["media_info"])
        start, end = checked_range(self.item, facts)
        tools = ff.locate(self.ctx.settings.ffmpeg_candidates())
        if tools is None or tools.ffprobe is None:
            raise PreviewFailed(FFMPEG_MISSING, "ffmpeg / ffprobe not found")
        build = ff.fingerprint(tools)                                           # S1.4-KEY: before the reuse lookup
        if build is None:
            raise PreviewFailed(FFMPEG_MISSING, "the FFmpeg build could not be fingerprinted (binary, shim target or -version)")
        params = preview_params(start_us=start, end_us=end, framing_policy=self.item["framing_policy"], facts=facts,
                                ffmpeg_fingerprint=build.sha256)
        key = preview_key(source["sha256"], params, self.item["rank"])
        reused = self._reusable(key)
        if reused is not None:
            self.ctx.check_cancelled()
            return self._commit(source, key, reused=reused)
        self.workdir.mkdir(parents=True, exist_ok=True)
        need = (end - start) * BYTES_PER_SECOND // 1_000_000 + 64 * 1024**2
        if self._disk_low(need):
            raise DiskFull("not enough free disk space for the preview")
        out = self.workdir / f"preview{EXT}"
        self.ctx.check_cancelled()                                              # S1.4-CANCEL: before FFmpeg
        self._render(tools, src, out, params, end - start, need)
        media_info = self._validate(tools, out, end - start)
        self.ctx.check_cancelled()                                              # after FFmpeg, before the commit
        return self._commit(source, key, out=out, params=params, media_info=media_info, build=build)

    # -- the input ------------------------------------------------------------------------------------------------
    def _source(self) -> tuple[dict[str, Any], Path]:
        """S1.4-INPUT: the run's own source, of its account, COMPLETE and intact (G2). Never another source."""
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.id == self.run["source_artifact_id"], _art.c.account_id == self.account_id,
                _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE")).mappings().first()
        if row is None:
            raise PreviewFailed(SOURCE_MISSING, "no complete source artifact")
        src = self.paths.resolve_rel(self.account_id, row["rel_path"])
        try:
            if not src.is_file():
                raise PreviewFailed(SOURCE_MISSING, "the source file is missing")
            if src.stat().st_size != row["size_bytes"]:
                raise PreviewFailed(SOURCE_CORRUPTED, "the source file size differs from its record")
            self.ctx.check_cancelled()
            digest = artifacts.sha256_checked(src, self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the source file could not be read") from None
        if digest != row["sha256"]:
            raise PreviewFailed(SOURCE_CORRUPTED, "the source file content differs from its record")
        return dict(row), src

    # -- reuse (S1.4-REUSE) ---------------------------------------------------------------------------------------
    def _reusable(self, key: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.content_item_id == self.item_id, _art.c.artifact_class == ARTIFACT_CLASS,
                _art.c.state == "COMPLETE", _art.c.producer_key == key)).mappings().first()
        if row is None:
            return None
        try:
            intact = artifacts.verify_complete(self.paths, self.account_id, dict(row), self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the committed preview could not be read") from None
        if intact:
            return dict(row)
        self.ctx.check_cancelled()                                              # a cancelled attempt writes nothing
        with write_transaction(self.engine) as conn:
            if not transition.owns_preview(conn, **self._fence()):
                raise PreviewLost()
            artifacts.demote_complete(conn, row["id"])
        log.info("preview.demoted", run=self.run_id, item=self.item_id, artifact=row["id"])
        return None

    # -- FFmpeg ---------------------------------------------------------------------------------------------------
    def _disk_low(self, need: int) -> bool:
        free = shutil.disk_usage(self.workdir).free
        return free < self.ctx.settings.disk_critical_gb * GIB or free < need

    def _render(self, tools: ff.FFmpegTools, src: Path, out: Path, params: dict[str, Any], length_us: int,
                need: int) -> None:
        timeout = 120.0 + 4 * length_us / 1_000_000
        result = self.deps.run(tools.ffmpeg, render_args(src, out, params), timeout=timeout, cancel=self.ctx.cancel)
        if result.returncode == ff.CANCELLED_RC:
            self.ctx.check_cancelled()
            raise TransientJobError("FFmpeg was stopped")
        if result.returncode == ff.TIMEOUT_RC:
            raise TransientJobError("the preview render timed out")
        if not result.ok:
            if _out_of_space(result.stderr) or self._disk_low(need):
                raise DiskFull("no room for the preview")
            raise PreviewFailed(PREVIEW_RENDER_FAILED, f"FFmpeg exit {result.returncode}: {result.stderr.strip()[-300:]}")

    def _validate(self, tools: ff.FFmpegTools, out: Path, length_us: int) -> dict[str, Any]:
        if not out.is_file():
            raise PreviewFailed(PREVIEW_RENDER_FAILED, "FFmpeg wrote no preview")
        assert tools.ffprobe is not None
        result = self.deps.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                                               str(out)], timeout=PROBE_TIMEOUT_S, cancel=self.ctx.cancel)
        if result.returncode == ff.CANCELLED_RC:
            self.ctx.check_cancelled()
            raise TransientJobError("ffprobe was stopped")
        if result.returncode == ff.TIMEOUT_RC:
            raise TransientJobError("ffprobe timed out on the preview")
        if not result.ok:
            raise PreviewFailed(PREVIEW_RENDER_FAILED, "ffprobe could not read the preview")
        try:
            probe = json.loads(result.stdout)
        except json.JSONDecodeError:
            raise PreviewFailed(PREVIEW_RENDER_FAILED, "ffprobe output unreadable") from None
        return validated_facts(probe, length_us)

    # -- the commit (S1.4-COMMIT) ---------------------------------------------------------------------------------
    def _commit(self, source: dict[str, Any], key: str, *, reused: dict[str, Any] | None = None,
                out: Path | None = None, params: dict[str, Any] | None = None, media_info: dict[str, Any] | None = None,
                build: ff.Fingerprint | None = None) -> dict[str, Any]:
        row: dict[str, Any] | None = None
        final: Path | None = None
        if reused is None:
            assert out is not None and params is not None and build is not None
            artifact_id = new_ulid()
            rel = self.paths.run_rel_path(self.run_id, artifact_id, EXT)
            final = self.paths.resolve_rel(self.account_id, rel)
            size, digest = out.stat().st_size, artifacts.sha256_checked(out, self.ctx.check_cancelled)
            final.parent.mkdir(parents=True, exist_ok=True)
            try:
                move_no_overwrite(out, final)
            except PermissionError:
                raise TransientJobError("the preview file is locked") from None
            now = utcnow()
            row = {"id": artifact_id, "account_id": self.account_id, "pipeline_run_id": self.run_id,
                   "content_item_id": self.item_id, "artifact_class": ARTIFACT_CLASS, "state": "COMPLETE",
                   "producer_key": key, "rel_path": rel, "sha256": digest, "size_bytes": size,
                   "media_type": MEDIA_TYPE, "time_domain": "CLIP", "derived_from_id": source["id"],
                   "producer": {"tool": "ffmpeg", "version": build.version_line,
                                "ffmpeg_fingerprint_sha256": build.sha256, "algo": ALGO, "params": params,
                                "job_id": self.job_id, "attempt": self.ctx.lease.attempt,
                                "generation": self.generation, "content_item_id": self.item_id},
                   "media_info": media_info, "retention_class": "KEEP_WITH_RUN", "created_at": now,
                   "updated_at": now, "version": 1}
        expected = reused or row
        assert expected is not None

        def unchanged(conn: Connection) -> None:
            # Plan G4: the source is still the committed one and the preview file is in place with its size.
            current = {r.id: (r.state, r.sha256) for r in conn.execute(
                select(_art.c.id, _art.c.state, _art.c.sha256).where(_art.c.id.in_(
                    [source["id"], *([reused["id"]] if reused is not None else [])])))}
            if current.get(source["id"]) != ("COMPLETE", source["sha256"]):
                raise TransientJobError("the source changed before the commit")
            if reused is not None and current.get(reused["id"]) != ("COMPLETE", reused["sha256"]):
                raise TransientJobError("the reused preview changed before the commit")
            path = self.paths.resolve_rel(self.account_id, expected["rel_path"])
            if not artifacts.file_ok(path, expected["size_bytes"]):
                raise TransientJobError("the preview file disappeared before the commit")

        try:
            if final is not None:
                self.ctx.check_cancelled()                                      # the last check before the commit
            committed = transition.commit_preview(
                self.engine, **self._fence(), artifact=row, reused_artifact_id=reused["id"] if reused else None,
                requires=unchanged)
        except JobCancelled:
            self._discard(final)
            raise
        if not committed:
            self._discard(final)
            return {"skipped": "the fence was lost before the commit"}
        log.info("preview.committed", run=self.run_id, item=self.item_id, job=self.job_id,
                 artifact=expected["id"], reused=reused is not None)
        return {"run_id": self.run_id, "content_item_id": self.item_id, "preview": expected["id"],
                "reused": reused is not None, "preview_s": round(self.deps.clock() - self.started, 3)}

    def _discard(self, final: Path | None) -> None:
        """S1.4-COMMIT: this attempt's own new file, which no row can name, after a lost fence or a cancellation."""
        if final is not None:
            try:
                final.unlink(missing_ok=True)
            except OSError:
                pass                                                            # the G4 orphan sweep removes it later
