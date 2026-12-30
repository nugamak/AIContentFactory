"""s2.approval_render: one attempt at the APPROVAL_RENDER master of one edit version (DECISIONS S2.2-*).

In this order; no database transaction is open while a file is hashed or FFmpeg runs:

1. The payload names an account, run, item, version, payload hash, producer key and both tool fingerprints
   (RENDER_INPUT_INVALID otherwise); the item, its run and the version are read under the account.
2. Superseded (S2.2-SUPERSEDED): the item's current version must still carry this payload; otherwise the job completes
   with ``skipped`` and renders nothing.
3. Runtime identity (S2.2-RUNTIME): FFmpeg and ffprobe are found and fingerprinted again and the producer key is
   recomputed from the version's payload, the frozen profiles and those fingerprints; another key is
   EXECUTION_IDENTITY_CHANGED, before anything is rendered.
4. Reuse (S2.2-DEMOTION): an intact COMPLETE master under the key is the result. Only a master this attempt's own G2
   proves missing or changed is demoted (``demote_complete``, under this job's lease fence); an unreadable one is
   transient; a demotion that changed no row looks again.
5. Inputs: the run's source, exactly the version's (G2); full SHA verification of the bound transcript before NEW
   and every REUSE (including a late winner); the source's media_info and colour (SOURCE_UNSUPPORTED_HDR for PQ / HLG, S2.2-COLOR); the range
   inside the source.
6. FFmpeg into the attempt directory, cancellable; the BT.709 tags (RENDER_FAILED otherwise); ``s2.approval.qa/1``
   (QA_FAILED); sha256; ``move_no_overwrite`` to the artifact-id path; ONE fenced commit (S2.2-FENCE). A COMPLETE
   winner is reused and this attempt's own new file removed; a lost lease removes it too.

The job never writes a PipelineRun, an S1 artifact, a ContentItem or the S1 QA fields (S2.2-ARCH).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, insert, select

from factory.backend.asr.transcript import validate_document
from factory.backend.core import ffmpeg as ff
from factory.backend.core.atomic import move_no_overwrite
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, PipelineRun
from factory.backend.jobs import fence
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.pipeline import artifacts
from factory.backend.pipeline import quality as s1qa
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import captions, editdoc, openedit, pause_cuts
from factory.backend.review import master as m
from factory.backend.selection.transcript_view import TranscriptView, view_of
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art, _items, _versions, _runs = (Artifact.__table__, ContentItem.__table__, EditDocumentVersion.__table__,
                                  PipelineRun.__table__)

BYTES_PER_SECOND = 4_000_000           # a generous upper bound for the profile (32 Mbit/s), for the disk check
GIB = 1024**3
REUSE_ROUNDS = 3
PAYLOAD_KEYS = ("account_id", "run_id", "content_item_id", "edit_version_id", "edit_payload_sha256", "producer_key",
                "ffmpeg_fingerprint_sha256", "ffprobe_fingerprint_sha256")


class DiskFull(Exception):
    """No room for the master (one transient retry, then DISK_FULL, as in s1.prepare / s1.preview)."""


class MasterLost(Exception):
    """This attempt's lease was lost mid-attempt; it stops without writing more."""


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests wrap the tools or pass a clock."""

    run: Callable[..., ff.RunResult] = ff.run
    clock: Callable[[], float] = time.monotonic


@register(m.STAGE)
def approval_render(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    attempt = _Attempt(ctx, deps)
    try:
        return attempt.execute()
    except MasterLost:
        return {"skipped": "the job's lease was lost during the attempt"}
    except DiskFull as exc:
        ctx.check_cancelled()                                                   # a cancelled attempt is no outcome
        if ctx.lease.attempt <= 1:
            raise TransientJobError(str(exc)) from None
        raise PermanentJobError(f"{m.DISK_FULL}: {exc}") from None
    except m.MasterFailed as exc:
        ctx.check_cancelled()
        log.info("master.failed", job=ctx.lease.job_id, code=exc.code)
        raise PermanentJobError(str(exc)) from None
    finally:
        shutil.rmtree(attempt.workdir, ignore_errors=True)


def commit_master(engine: Engine, *, job_id: str, token: str, row: Mapping[str, Any], source: Mapping[str, Any],
                  version: Mapping[str, Any], final: Path) -> tuple[str, dict[str, Any] | None]:
    """S2.2-FENCE: ONE BEGIN IMMEDIATE transaction. ("LOST", None) if this attempt no longer holds its job (nothing
    written); ("WINNER", row) if a COMPLETE master under the key exists (nothing written); else the G4 check and the
    INSERT: ("COMMITTED", row). Anything raised rolls all of it back."""
    with write_transaction(engine) as conn:
        if not fence.holds(conn, job_id, token):
            return "LOST", None
        now_source = conn.execute(select(_art.c.state, _art.c.sha256, _art.c.rights_class, _art.c.rights_version)
                                  .where(_art.c.id == source["id"], _art.c.account_id == row["account_id"])).first()
        if now_source is None or (now_source.state, now_source.sha256) != ("COMPLETE", source["sha256"]):
            raise TransientJobError("the source changed before the commit")
        if finish := version["payload"].get("openedit"):
            if now_source.rights_class not in {"OWN", "LICENSED"} or now_source.rights_version != finish["rights_version"]:
                raise m.MasterFailed(m.RENDER_INPUT_INVALID, "OpenEdit source rights changed before commit")
        if version["kind"] == editdoc.WHOLE_KIND:
            _check_whole(conn, version, row["account_id"], row["pipeline_run_id"], source["id"])
        if conn.execute(select(_versions.c.id).where(
                _versions.c.id == version["id"], _versions.c.content_item_id == row["content_item_id"],
                _versions.c.payload_sha256 == version["payload_sha256"])).first() is None:
            raise PermanentJobError(f"{m.RENDER_INPUT_INVALID}: the edit version is gone")
        winner = conn.execute(select(_art).where(
            _art.c.pipeline_run_id == row["pipeline_run_id"], _art.c.producer_key == row["producer_key"],
            _art.c.state == "COMPLETE", _art.c.account_id == row["account_id"],
            _art.c.content_item_id == row["content_item_id"],
            _art.c.artifact_class == m.ARTIFACT_CLASS)).mappings().first()
        if winner is not None:
            return "WINNER", dict(winner)
        if not artifacts.file_ok(final, row["size_bytes"]):                      # plan G4
            raise TransientJobError("the master file disappeared before the commit")
        conn.execute(insert(_art).values(**row))
        return "COMMITTED", dict(row)


@dataclass(frozen=True)
class _Payload:
    account_id: str
    run_id: str
    item_id: str
    version_id: str
    payload_sha256: str
    producer_key: str
    ffmpeg_fingerprint: str
    ffprobe_fingerprint: str


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps) -> None:
        self.ctx, self.deps = ctx, deps
        self.engine = ctx.engine
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(ctx.settings.media_dir)
        self.workdir = ctx.settings.temp_dir / self.job_id / self.token[:8]
        self.render_s: float | None = None
        self.qa_s: float | None = None

    def execute(self) -> dict[str, Any]:
        p = self._payload()
        item, run, version, current = self._rows(p)
        if current is None or current["payload_sha256"] != p.payload_sha256:
            log.info("master.superseded", job=self.job_id, item=p.item_id)
            return {"skipped": "superseded: the clip's current edit is another one", "content_item_id": p.item_id}
        rt = m.runtime(ff.locate(self.ctx.settings.ffmpeg_candidates()))
        if rt is None:
            raise m.MasterFailed(m.FFMPEG_MISSING, "ffmpeg / ffprobe not found or not fingerprinted")
        self.runtime = rt
        source = self._source_row(p, run, version)
        finish = version["payload"].get("openedit")
        if finish and (source["rights_class"] not in {"OWN", "LICENSED"} or source["rights_version"] != finish["rights_version"]):
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "OpenEdit source rights changed")
        if version["kind"] == editdoc.WHOLE_KIND:
            with self.engine.connect() as conn:
                _check_whole(conn, version, p.account_id, p.run_id, source["id"])
        params, key = m.identity(version["payload"], version["payload_sha256"], source["media_info"], item["id"], rt)
        if (key, rt.ffmpeg.sha256, rt.ffprobe.sha256) != (p.producer_key, p.ffmpeg_fingerprint, p.ffprobe_fingerprint):
            raise m.MasterFailed(m.EXECUTION_IDENTITY_CHANGED, "the tools or the recipe changed since the request")
        payload = version["payload"]
        view = self._transcript(p, version)
        timeline = editdoc.timeline(payload)
        rng = payload["range"]
        if "pause_cuts" in payload and (view is None or timeline != pause_cuts.plan(view, rng["start_us"], rng["end_us"])):
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "pause cuts differ from the bound transcript")
        if version["kind"] == editdoc.WHOLE_KIND:
            src = self._verified_source(p, source)
        reused = self._reusable(p, key)
        if reused is not None:
            self.ctx.check_cancelled()
            return self._result(p, reused, reused=True)
        if version["kind"] != editdoc.WHOLE_KIND:
            src = self._verified_source(p, source)
        facts = m.source_facts(source["media_info"])
        start, end = self._range(version, facts)
        color = self._color(rt, src, facts.video_index, end - start)
        self.workdir.mkdir(parents=True, exist_ok=True)
        need = (end - start) * BYTES_PER_SECOND // 1_000_000 + 64 * 1024**2
        if finish:
            need *= 3
        if self._disk_low(need):
            raise DiskFull("not enough free disk space for the master")
        out = self.workdir / f"master{m.EXT}"
        self.ctx.check_cancelled()                                              # before FFmpeg
        if view is not None and payload["captions"]["enabled"] and not finish:
            try:
                captions.stage_files(self.workdir, payload["captions"]["style"], view, rng,
                                     payload["captions"].get("overrides"), timeline=timeline)
            except (ValueError, FileNotFoundError) as exc:
                raise m.MasterFailed(m.RENDER_INPUT_INVALID, "caption resources or cues are invalid: " + str(exc)) from None
        if finish:
            if view is None and version["kind"] != editdoc.WHOLE_KIND:
                raise m.MasterFailed(m.RENDER_INPUT_INVALID, "OpenEdit requires a verified transcript")
            self._render_openedit(rt, src, out, version, facts, color, start, end, need, view, timeline=timeline)
        else:
            self._render(rt, src, out, version, facts, color, start, end, need)
        intent = m.audio_intent(payload)
        duration = timeline.relative_us(end - start)
        media_info = (self._checked(rt, out, params, duration, audio_intent=intent) if intent
                      else self._checked(rt, out, params, duration))
        self.ctx.check_cancelled()                                              # after FFmpeg and QA, before the commit
        return self._commit(p, version, source, key, params, rt, color, out, media_info)

    # -- the payload and the rows ---------------------------------------------------------------------------------
    def _payload(self) -> _Payload:
        values = [self.ctx.payload.get(k) for k in PAYLOAD_KEYS]
        if not all(isinstance(v, str) and v for v in values):
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "the payload does not name its item, version and identity")
        return _Payload(*values)

    def _rows(self, p: _Payload) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any] | None]:
        with self.engine.connect() as conn:
            item = conn.execute(select(_items).where(_items.c.id == p.item_id, _items.c.account_id == p.account_id,
                                                     _items.c.pipeline_run_id == p.run_id)).mappings().first()
            run = conn.execute(select(_runs).where(_runs.c.id == p.run_id, _runs.c.account_id == p.account_id)
                               ).mappings().first()
            version = conn.execute(select(_versions).where(
                _versions.c.id == p.version_id, _versions.c.content_item_id == p.item_id,
                _versions.c.account_id == p.account_id)).mappings().first()
            current = None if item is None or item["current_edit_version_id"] is None else conn.execute(
                select(_versions).where(_versions.c.id == item["current_edit_version_id"])).mappings().first()
        if item is None or run is None or version is None or version["payload_sha256"] != p.payload_sha256:
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "the payload's item, run or version is not in its account")
        try:
            if version["kind"] != version["payload"].get("kind", editdoc.KIND):
                raise editdoc.EditInvalid("edit kind mismatch")
            if editdoc.payload_sha256(version["payload"]) != p.payload_sha256:
                raise editdoc.EditInvalid("payload hash mismatch")
        except editdoc.EditInvalid as exc:
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, str(exc)) from None
        return dict(item), dict(run), dict(version), None if current is None else dict(current)

    def _source_row(self, p: _Payload, run: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
        ref = version["payload"]["source"]
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.id == run["source_artifact_id"], _art.c.account_id == p.account_id,
                _art.c.artifact_class == "SOURCE_LOCAL")).mappings().first()
        if row is None or row["state"] != "COMPLETE":
            raise m.MasterFailed(m.SOURCE_MISSING, "no complete source artifact")
        if (row["id"], row["sha256"]) != (ref["artifact_id"], ref["sha256"]):
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "the edit names another source than its run's")
        return dict(row)

    def _verified_source(self, p: _Payload, source: dict[str, Any]) -> Path:
        """G2 of the exact source bytes."""
        src = self.paths.resolve_rel(p.account_id, source["rel_path"])
        try:
            if not src.is_file():
                raise m.MasterFailed(m.SOURCE_MISSING, "the source file is missing")
            if src.stat().st_size != source["size_bytes"]:
                raise m.MasterFailed(m.SOURCE_CORRUPTED, "the source file size differs from its record")
            self.ctx.check_cancelled()
            digest = artifacts.sha256_checked(src, self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the source file could not be read") from None
        if digest != source["sha256"]:
            raise m.MasterFailed(m.SOURCE_CORRUPTED, "the source file content differs from its record")
        return src

    def _transcript(self, p: _Payload, version: dict[str, Any]) -> TranscriptView | None:
        """Full bound-transcript G2 for NEW and every worker REUSE; no DB transaction while hashing."""
        if version["kind"] == editdoc.WHOLE_KIND:
            return None
        ref = version["payload"]["transcript"]
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.id == ref["artifact_id"], _art.c.account_id == p.account_id)).mappings().first()
        if row is None or (row["state"], row["sha256"], row["artifact_class"], row["pipeline_run_id"]) != (
                "COMPLETE", ref["sha256"], "TRANSCRIPT", p.run_id):
            raise m.MasterFailed(m.TRANSCRIPT_CHANGED, "the clip's transcript binding changed")
        try:
            if version["payload"]["captions"]["enabled"] or "pause_cuts" in version["payload"]:
                path = self.paths.resolve_rel(p.account_id, row["rel_path"])
                if not artifacts.file_ok(path, row["size_bytes"]):
                    raise m.MasterFailed(m.TRANSCRIPT_CHANGED, "bound caption transcript missing")
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                    raise m.MasterFailed(m.TRANSCRIPT_CHANGED, "bound caption transcript changed")
                try:
                    doc = json.loads(data.decode("utf-8"))
                    validate_document(doc)
                    return view_of(doc, transcript_sha256=ref["sha256"])
                except ValueError:
                    raise m.MasterFailed(m.TRANSCRIPT_CHANGED, "invalid caption transcript") from None
            intact = artifacts.verify_complete(self.paths, p.account_id, dict(row), self.ctx.check_cancelled)
        except OSError:
            raise TransientJobError("the bound transcript could not be read") from None
        if not intact:
            raise m.MasterFailed(m.TRANSCRIPT_CHANGED, "the bound transcript bytes changed or are missing")

    @staticmethod
    def _range(version: dict[str, Any], facts: m.SourceFacts) -> tuple[int, int]:
        rng = version["payload"]["range"]
        start, end = rng["start_us"], rng["end_us"]
        if not (type(start) is int and type(end) is int and 0 <= start < end <= facts.duration_us):
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "the edit's range is not inside the source")
        if end - start > m.MAX_RANGE_US:
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "the edit's range is longer than a master may be")
        return start, end

    def _color(self, rt: m.Runtime, src: Path, video_index: int, length_us: int) -> m.SourceColor:
        assert rt.tools.ffprobe is not None
        result = self._tool(rt.tools.ffprobe, m.color_probe_args(src, video_index), m.check_timeout_s(length_us))
        try:
            streams = (json.loads(result.stdout) if result.ok else {}).get("streams") or []
        except json.JSONDecodeError:
            streams = []
        if len(streams) != 1 or streams[0].get("index") != video_index or streams[0].get("codec_type") != "video":
            raise m.MasterFailed(m.RENDER_INPUT_INVALID, "ffprobe could not read the source's video stream")
        return m.source_color(streams[0])

    # -- reuse (S2.2-DEMOTION) ---------------------------------------------------------------------------------------
    def _reusable(self, p: _Payload, key: str) -> dict[str, Any] | None:
        for _ in range(REUSE_ROUNDS):
            with self.engine.connect() as conn:
                row = conn.execute(select(_art).where(
                    _art.c.pipeline_run_id == p.run_id, _art.c.producer_key == key, _art.c.state == "COMPLETE",
                    _art.c.account_id == p.account_id, _art.c.content_item_id == p.item_id,
                    _art.c.artifact_class == m.ARTIFACT_CLASS)).mappings().first()
            if row is None:
                return None
            try:
                intact = artifacts.verify_complete(self.paths, p.account_id, dict(row), self.ctx.check_cancelled)
            except OSError:
                raise TransientJobError("the committed master could not be read") from None
            if intact:
                return dict(row)
            self.ctx.check_cancelled()                                          # a cancelled attempt writes nothing
            with write_transaction(self.engine) as conn:
                if not fence.holds(conn, self.job_id, self.token):
                    raise MasterLost()
                demoted = artifacts.demote_complete(conn, row["id"])            # exactly the row this G2 proved broken
            log.info("master.demoted", job=self.job_id, artifact=row["id"], changed=demoted)
            if demoted:
                return None
        raise TransientJobError("the committed master changed while it was checked")

    # -- FFmpeg ---------------------------------------------------------------------------------------------------
    def _tool(self, exe: Path, args: list[str], timeout: float, *, cwd: Path | None = None) -> ff.RunResult:
        rt = self.runtime
        if exe == rt.tools.ffmpeg:
            tool = "ffmpeg"
        elif exe == rt.tools.ffprobe:
            tool = "ffprobe"
        else:
            raise m.MasterFailed(m.EXECUTION_IDENTITY_CHANGED, "unregistered execution target")
        expected = rt.ffmpeg if tool == "ffmpeg" else rt.ffprobe
        # Invoke the pinned target itself, never re-enter a configured shim after checking its target.
        if ff.encoding_binary(exe, tool) != exe or ff.fingerprint(rt.tools, tool, fresh=True) != expected:
            raise m.MasterFailed(m.EXECUTION_IDENTITY_CHANGED, f"{tool} changed before execution")
        if cwd is None:
            result = self.deps.run(exe, args, timeout=timeout, cancel=self.ctx.cancel)
        else:
            result = self.deps.run(exe, args, timeout=timeout, cancel=self.ctx.cancel, cwd=cwd)
        if result.returncode == ff.CANCELLED_RC:
            self.ctx.check_cancelled()
            raise TransientJobError(f"{exe.stem} was stopped")
        if result.returncode == ff.TIMEOUT_RC:
            raise TransientJobError(f"{exe.stem} timed out")
        return result

    def _disk_low(self, need: int) -> bool:
        free = shutil.disk_usage(self.workdir).free
        return free < self.ctx.settings.disk_critical_gb * GIB or free < need

    def _render(self, rt: m.Runtime, src: Path, out: Path, version: dict[str, Any], facts: m.SourceFacts,
                color: m.SourceColor, start: int, end: int, need: int) -> None:
        burn = version["payload"]["captions"]["enabled"] and not version["payload"].get("openedit")
        args = m.render_args(src.resolve(), out.resolve(), start_us=start, end_us=end, framing_policy=version["payload"]["framing"]["policy"],
                             video_index=facts.video_index, audio_index=facts.audio_index, color=color, burn_captions=burn,
                             whole_cfr=version["kind"] == editdoc.WHOLE_KIND and not version["payload"].get("openedit"),
                             timeline=editdoc.timeline(version["payload"]), video_offset_us=facts.video_offset_us)
        started = self.deps.clock()
        cwd = captions.libass_workdir(self.workdir) if burn else None
        try:
            result = self._tool(rt.tools.ffmpeg, args, m.render_timeout_s(end - start), cwd=cwd)
        except OSError as exc:
            if burn and getattr(exc, "winerror", None) == 267:
                raise m.MasterFailed(m.RENDER_FAILED, "Windows could not open the caption working directory. "
                                     "Check the Factory data directory or choose a shorter path.") from exc
            raise
        if not result.ok:
            stderr = result.stderr.lower()
            if "no space left" in stderr or "disk full" in stderr or self._disk_low(need):
                raise DiskFull("no room for the master")
            if burn:
                if "ass_read_file(" in stderr and "fopen failed" in stderr:
                    raise m.MasterFailed(m.RENDER_FAILED, "FFmpeg could not open the staged caption files. "
                                         "Check directory access and path length.")
                raise m.MasterFailed(m.RENDER_FAILED, f"caption render failed (FFmpeg exit {result.returncode})")
            raise m.MasterFailed(m.RENDER_FAILED, f"FFmpeg exit {result.returncode}: {result.stderr.strip()[-300:]}")
        if burn and not captions.selected_face(result.stderr):
            raise m.MasterFailed(m.RENDER_FAILED, "libass did not use the pinned Inter font for all caption glyphs")
        if not out.is_file():
            raise m.MasterFailed(m.RENDER_FAILED, "FFmpeg wrote no master")
        self.render_s = round(self.deps.clock() - started, 3)

    def _render_openedit(self, rt: m.Runtime, src: Path, out: Path, version: dict[str, Any], facts: m.SourceFacts,
                         color: m.SourceColor, start: int, end: int, need: int, view: TranscriptView | None,
                         *, timeline: pause_cuts.Timeline) -> None:
        started = self.deps.clock()
        payload = version["payload"]
        finish = payload["openedit"]
        frozen = payload["captions"]
        duration = timeline.relative_us(end - start)
        footage, silent = self.workdir / "footage.mp4", self.workdir / "silent.mp4"
        try:
            local = openedit.runtime(self.ctx.settings.openedit_manifest, finish["runtime_sha256"], self.ctx.check_cancelled)
            words = (openedit.timed_words(view, payload["range"], frozen.get("overrides", {}), timeline=timeline)
                     if view is not None else None)
            style = frozen["style"] if words is not None else {}
            self._render(rt, src, footage, version, facts, color, start, end, need)
            check_tools = self.runtime.tools
            openedit.render(local, check_tools, self.workdir / "openedit", footage, silent,
                            words, captions.FONT_FILE, style.get("font_sha256"),
                            style.get("max_words_per_line", 0), finish["options"], duration,
                            self.ctx.cancel, self.ctx.check_cancelled)
        except (openedit.OpenEditError, OSError) as exc:
            self.ctx.check_cancelled()
            if self._disk_low(need):
                raise DiskFull("no room for the OpenEdit master") from exc
            raise m.MasterFailed(m.RENDER_FAILED, "OpenEdit could not finish this clip: " + type(exc).__name__) from exc
        # The finishing engine produces video only. Use the existing exact audio
        # cut, then run the ordinary full approval QA on the combined master.
        result = self._tool(rt.tools.ffmpeg, ["-hide_banner", "-nostdin", "-v", "error", "-i", str(silent),
                            "-i", str(footage), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
                            "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart",
                            "-t", m.seconds(duration), str(out)], 30.0)
        if not result.ok or not out.is_file():
            raise m.MasterFailed(m.RENDER_FAILED, "OpenEdit audio assembly failed")
        self.render_s = round(self.deps.clock() - started, 3)

    def _checked(self, rt: m.Runtime, out: Path, params: dict[str, Any], length_us: int,
                 *, audio_intent: str | None = None) -> dict[str, Any]:
        """The BT.709 tags, then ``s2.approval.qa/1`` (S2.2-QA): the master's media_info with its QA record."""
        assert rt.tools.ffprobe is not None
        started = self.deps.clock()
        timeout = m.check_timeout_s(length_us)
        result = self._tool(rt.tools.ffprobe, m.probe_args(out), timeout)
        try:
            probe = json.loads(result.stdout) if result.ok else None
        except json.JSONDecodeError:
            probe = None
        if isinstance(probe, dict) and not m.tagged_bt709(probe):
            raise m.MasterFailed(m.RENDER_FAILED, "the master is not tagged BT.709 / limited range")
        if not isinstance(probe, dict):
            reasons, metrics = [s1qa.CORRUPT_MEDIA], {"expected_duration_us": length_us}
        else:
            expected = {k: m.QA_PROFILE[k] for k in ("video_codec", "audio_codec", "width", "height", "fps")}
            reasons, metrics = s1qa.media_checks(probe, expected, length_us, path=out, profile=m.QA_PROFILE,
                                                 **({"report_audio_samples": True} if audio_intent else {}),
                                                 ffmpeg=lambda args: self._tool(rt.tools.ffmpeg, args, timeout))
        if audio_intent and isinstance(probe, dict):
            if m.whole_audio_verified(audio_intent, metrics):
                if audio_intent == "INTENTIONAL_SILENCE":
                    reasons = [reason for reason in reasons if reason != s1qa.SILENT_AUDIO]
            elif not reasons or reasons == [s1qa.SILENT_AUDIO]:
                reasons.append("AUDIO_INTENT_MISMATCH")
        reasons = sorted(set(reasons))
        if reasons:
            raise m.MasterFailed(m.QA_FAILED, ",".join(reasons))
        self.qa_s = round(self.deps.clock() - started, 3)
        assert isinstance(probe, dict)
        video = next(s for s in probe["streams"] if s.get("codec_type") == "video")
        qa = {"layer": "technical", "algo": m.WHOLE_QA_ALGO if audio_intent else m.QA_ALGO,
              "qa_identity": params["qa_identity"],
              "ffmpeg_fingerprint_sha256": rt.ffmpeg.sha256, "ffprobe_fingerprint_sha256": rt.ffprobe.sha256,
              "result": "PASS", "reasons": [], "metrics": metrics}
        if audio_intent:
            qa["audio_intent"] = audio_intent
        return {"schema": 1, "time_domain": "FINAL",
                "duration_us": max(metrics["video_duration_us"], metrics["audio_duration_us"]),
                "video_duration_us": metrics["video_duration_us"], "audio_duration_us": metrics["audio_duration_us"],
                "width": m.WIDTH, "height": m.HEIGHT, "fps": m.FPS, "video_codec": "h264", "audio_codec": "aac",
                "format_name": (probe.get("format") or {}).get("format_name"),
                "color": {k: video.get(k) for k in m.OUTPUT_COLOR}, "qa": qa}

    # -- the commit (S2.2-FENCE) -------------------------------------------------------------------------------------
    def _commit(self, p: _Payload, version: dict[str, Any], source: dict[str, Any], key: str, params: dict[str, Any],
                rt: m.Runtime, color: m.SourceColor, out: Path, media_info: dict[str, Any]) -> dict[str, Any]:
        artifact_id = new_ulid()
        rel = self.paths.run_rel_path(p.run_id, artifact_id, m.EXT)
        final = self.paths.resolve_rel(p.account_id, rel)
        size, digest = out.stat().st_size, artifacts.sha256_checked(out, self.ctx.check_cancelled)
        final.parent.mkdir(parents=True, exist_ok=True)
        try:
            move_no_overwrite(out, final)
        except PermissionError:
            raise TransientJobError("the master file is locked") from None
        now = utcnow()
        row = {"id": artifact_id, "account_id": p.account_id, "pipeline_run_id": p.run_id,
               "content_item_id": p.item_id, "artifact_class": m.ARTIFACT_CLASS, "state": "COMPLETE",
               "producer_key": key, "rel_path": rel, "sha256": digest, "size_bytes": size, "media_type": m.MEDIA_TYPE,
               "time_domain": "FINAL", "derived_from_id": source["id"],
               "producer": {"tool": "openedit+ffmpeg" if params.get("openedit") else "ffmpeg",
                            "version": rt.ffmpeg.version_line, "ffprobe_version": rt.ffprobe.version_line,
                            "ffmpeg_fingerprint_sha256": rt.ffmpeg.sha256,
                            "ffprobe_fingerprint_sha256": rt.ffprobe.sha256, "algo": params["algo"], "params": params,
                            "rendered_for_edit_version_id": p.version_id, "content_item_id": p.item_id,
                            "job_id": self.job_id, "attempt": self.ctx.lease.attempt, "source_color": color.tags,
                            "color_conversion": m.convert_options(color), "render_s": self.render_s,
                            "qa_s": self.qa_s},
               "media_info": media_info, "retention_class": "KEEP_WITH_RUN", "created_at": now, "updated_at": now,
               "version": 1}
        try:
            self.ctx.check_cancelled()                                          # the last check before the commit
            outcome, committed = commit_master(self.engine, job_id=self.job_id, token=self.token, row=row,
                                               source=source, version=version, final=final)
        except (JobCancelled, m.MasterFailed):
            self._discard(final)
            raise
        if outcome == "COMMITTED" and committed is not None:
            log.info("master.committed", job=self.job_id, item=p.item_id, artifact=artifact_id)
            return self._result(p, committed, reused=False)
        self._discard(final)                                                    # no row can name this new file
        if outcome == "WINNER" and committed is not None:
            self._transcript(p, version)
            winner = self._reusable(p, key)               # G2 outside the transaction, never trust the row alone
            if winner is None:
                raise TransientJobError("the late winner is missing or corrupted; render again")
            self.ctx.check_cancelled()
            return self._result(p, winner, reused=True)
        raise MasterLost()

    @staticmethod
    def _discard(final: Path) -> None:
        """This attempt's own new file, which no row can name, after a lost lease, a winner or a cancellation."""
        try:
            final.unlink(missing_ok=True)
        except OSError:
            pass                                                                # the G4 orphan sweep removes it later

    def _result(self, p: _Payload, row: Mapping[str, Any], *, reused: bool) -> dict[str, Any]:
        return {"run_id": p.run_id, "content_item_id": p.item_id, "artifact_id": row["id"], "reused": reused,
                "render_s": self.render_s, "qa_s": self.qa_s}


def _check_whole(conn, version, account, run_id, source_id):
    from factory.backend.review.service import ReviewError, _artifact
    from factory.backend.services.whole_review import check_current

    try:
        check_current(conn, account, version["payload"], _artifact(conn, account, source_id), run_id)
    except ReviewError as exc:
        raise m.MasterFailed(m.RENDER_INPUT_INVALID, exc.code) from exc
