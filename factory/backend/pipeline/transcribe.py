"""s1.transcribe: ASR_AUDIO -> TRANSCRIPT (S1 plan §5.2, §7, G2, G4, G8, G12, AR-1 - AR-3; DECISIONS S1.2c-B-*).

One attempt, in this order; no database transaction is open during any slow step (hashing, VAD, model load,
transcription, file writes):

1. Fenced begin (§5.2 step 1). The run's pinned profile must be one this config defines, with the same device,
   model and compute type, for this job's worker class (else RUN_CONFIG_INVALID).
2. Already done (§5.2 step 2): a COMPLETE TRANSCRIPT of this run with the G8 key of the current inputs is reused
   when it is intact (G2) and still a valid document; otherwise it is demoted (fenced) and regenerated.
3. GPU taint (S1.2c-B-TAINT): a GPU pin whose previous attempt of this job ended ASR_STALLED or WORKER_STOPPED is
   re-pinned to the CPU profile at once; it never touches the GPU.
4. ASR_AUDIO: missing or changed (G2) -> fenced redirect to s1.prepare, the broken row demoted in the same
   transaction; intact but not the expected format -> ASR_AUDIO_UNAVAILABLE.
5. The model is validated (sizes + sha256) before any GPU lock; the progress channel gets the job's deadline.
6. The engine's runtime is imported (on the GPU after the pinned cuBLAS), the VAD runs on the CPU, and without
   speech the run fails NO_SPEECH_DETECTED before any model loads.
7. GPU pin: the GPU lock with a bounded VRAM read, then ``admit_gpu``: LOAD, REPIN down the fallback chain or DEFER
   (S1.2c-B-ADMISSION). Never two models in one process.
8. ONE model load; the main pass (cancellation and progress per segment, the language check before decoding);
   AR-1 and the hallucination guard; G12 recovery. A healthy engine is closed before the GPU lock is released.
9. The canonical document is written atomically in the attempt directory, moved to a new artifact-id path without
   overwrite, and committed by the fenced advance to s1.select, which re-checks the file inside the transaction (G4).

Failures: ``next_action`` maps an ASR error to FAIL (fenced FAILED with its code), RETRY (a transient job error) or
REPIN (a fenced restart on the fallback profile under a fresh generation, G1). After an engine error on the GPU the
backend is poisoned: nothing calls the GPU again and the process ends with ``os._exit`` (runner). Timings, RTF, the
VRAM read and the CPU threads go to ``producer["diagnostics"]``, never into the document (S1.2c-B-DETERMINISM).
The stage makes no AI call, reserves no money and publishes nothing; it reads and writes only its own account.
"""

from __future__ import annotations

import errno
import json
import re
import shutil
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from factory.backend.asr.frozen import FrozenAsrInvalid, for_run
from factory.backend.asr import transcript as tr
from factory.backend.asr.audio import PcmAudio, read_asr_audio
from factory.backend.asr.backend import (
    ASR_FAILED,
    REDIRECT_LIMIT,
    RUN_CONFIG_INVALID,
    Action,
    AsrError,
    LanguageUndetected,
    NoSpeech,
    cpu_profile_of,
    next_action,
)
from factory.backend.asr.config import AsrConfig, ModelPin, Profile
from factory.backend.asr.coverage import CoverageParams, RecoveryResult, recover_uncovered
from factory.backend.asr.device import LOCK_ACQUIRED, LOCK_BUSY, Admit, admit_gpu, gpu_taint
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import LocalModel, check_pin, validate_local_model
from factory.backend.asr.snapshot import pin_of
from factory.backend.asr.types import DetectedLanguage, Interval, SanitiseReport, Segment
from factory.backend.asr.words import flag_hallucinations, sanitize_segments
from factory.backend.core.atomic import TMP_SUFFIX, move_no_overwrite, write_atomic
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import artifacts, transition
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.pipeline.prepare import ASR_PARAMS, DiskFull
from factory.backend.pipeline.stages import PREPARE, TRANSCRIBE
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobContext, ResourceUnavailable
from factory.backend.workers.handlers import register

log = get_logger(__name__)
_art = Artifact.__table__
_jobs = Job.__table__

GPU_LOCK_WAIT_S = 5.0                    # the mutex wait (another GPU job: defer, try again later)
VRAM_QUERY_TIMEOUT_S = 5.0               # each free-VRAM read while the mutex is held (S1.2c-B-ADMISSION)
PROGRESS_INTERVAL_S = 2.0                # at most one progress write per this many seconds between segments
TRANSCRIPT_WORK = "transcript.json"
SOURCE_MISSING = "SOURCE_MISSING"
DISK_FULL = "DISK_FULL"
ASR_AUDIO_MISSING = "ASR_AUDIO_MISSING"
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}$")
GIB = 1024**3
TRANSCRIPT_BYTES_PER_HOUR = 8 * 1024**2  # a generous upper bound of the document's size


class StageFailed(Exception):
    """A domain outcome decided by the stage itself: fenced FAILED with ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class StageLost(Exception):
    """The fence was lost mid-stage; nothing more is written."""


def default_gpu_hold(ctx: JobContext) -> AbstractContextManager[Any]:
    """The job's GPU lock with its free-VRAM read bounded (S1.2c-B-ADMISSION)."""
    return ctx.gpu(timeout_s=GPU_LOCK_WAIT_S, vram_timeout_s=VRAM_QUERY_TIMEOUT_S)


@dataclass(frozen=True)
class Deps:
    """What the stage runs on. Production uses the defaults; tests pass a stub engine and a stub GPU lock."""

    open_engine: Callable[[EngineSpec], Any] = open_backend
    hold_gpu: Callable[[JobContext], AbstractContextManager[Any]] = default_gpu_hold
    clock: Callable[[], float] = time.monotonic


@register(TRANSCRIBE.job_stage)
def transcribe(ctx: JobContext) -> dict[str, Any]:
    return run_stage(ctx, Deps())


def run_stage(ctx: JobContext, deps: Deps) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    if not isinstance(run_id, str):
        return {"skipped": "no run in the payload"}
    run = transition.begin(ctx.engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                           definition=TRANSCRIBE)
    if run is None:
        return {"skipped": "this attempt does not own the run"}              # plan §5.2: return normally
    attempt = _Attempt(ctx, deps, run)
    try:
        return attempt.execute()
    except StageLost:
        return {"skipped": "the fence was lost during the stage"}
    except DiskFull as exc:
        if ctx.lease.attempt <= 1:
            raise TransientJobError(str(exc)) from None                       # plan §6.4: one transient retry
        return attempt.fail(DISK_FULL)
    except StageFailed as exc:
        return attempt.fail(exc.code)
    finally:
        attempt.cleanup()


@dataclass
class _Recognised:
    language: DetectedLanguage
    main_segments: int
    sanitisation: SanitiseReport
    recovery: RecoveryResult


class _Progress:
    """The job's progress channel: identity-stamped writes with the job's deadline, throttled between segments.
    A failed write never fails the job (the watchdog then judges the job by its last good record)."""

    def __init__(self, ctx: JobContext, clock: Callable[[], float], deadline_s: float, audio_s: float) -> None:
        self.ctx, self.clock = ctx, clock
        self.deadline_at = clock() + deadline_s
        self.counters: dict[str, float] = {"audio_s": round(audio_s, 3), "decoded_s": 0.0, "segments": 0,
                                           "words": 0, "recovery_checks": 0}
        self._last: float | None = None

    def write(self, status: str = "RUNNING", *, force: bool = False) -> None:
        now = self.clock()
        if not force and self._last is not None and now - self._last < PROGRESS_INTERVAL_S:
            return
        try:
            self.ctx.report_progress(status=status, deadline_in_s=max(0.0, self.deadline_at - now),
                                     counters=self.counters)
        except OSError as exc:
            log.warning("transcribe.progress_unwritable", job=self.ctx.lease.job_id, error=type(exc).__name__)
        self._last = now

    def segment(self, segment: Segment) -> None:
        self.ctx.check_cancelled()
        self.counters["decoded_s"] = round(segment.end_us / 1_000_000, 3)
        self.counters["segments"] += 1
        self.counters["words"] += len(segment.words)
        self.write()

    def span(self) -> None:
        self.ctx.check_cancelled()
        self.counters["recovery_checks"] += 1
        self.write()


class _Attempt:
    def __init__(self, ctx: JobContext, deps: Deps, run: dict[str, Any]) -> None:
        self.ctx, self.deps, self.run = ctx, deps, run
        self.settings, self.engine = ctx.settings, ctx.engine
        self.run_id, self.account_id = run["id"], run["account_id"]
        self.job_id, self.token = ctx.lease.job_id, ctx.lease.token
        self.paths = MediaPaths(self.settings.media_dir)
        self.started = deps.clock()
        self.timings: dict[str, float] = {}
        self.vram: dict[str, Any] | None = None
        self.config: AsrConfig
        self.profile_name: str
        self.profile: Profile

    # -- outcomes ------------------------------------------------------------------------------------------------
    def fail(self, code: str) -> dict[str, Any]:
        done = transition.fail(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token, code=code)
        return {"run_id": self.run_id, "outcome": code, "committed": done}

    def _redirect(self, target, reason: str, *, repin: dict[str, Any] | None = None,
                  also: Callable[[Connection], None] | None = None) -> dict[str, Any]:
        try:
            new_job = transition.redirect(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                          current=TRANSCRIBE, target=target, reason=reason, repin=repin,
                                          max_redirects=self.config.limits.max_redirects_per_run, also=also)
        except transition.RedirectLimitExceeded:
            raise StageFailed(REDIRECT_LIMIT) from None
        if new_job is None:
            return {"skipped": "the fence was lost before the redirect"}
        log.info("transcribe.redirected", run=self.run_id, job=self.job_id, reason=reason, to=target.job_stage,
                 profile=(repin or {}).get("profile"))
        return {"run_id": self.run_id, "redirected": new_job, "reason": reason, "stage": target.job_stage,
                **({"profile": repin["profile"]} if repin else {})}

    def _repin(self, target: str, reason: str) -> dict[str, Any]:
        return self._redirect(TRANSCRIBE, reason, repin=pin_of(target, self.config.profile(target)))

    def _demote(self, artifact_id: str) -> None:
        with write_transaction(self.engine) as conn:
            if not transition.owns(conn, run_id=self.run_id, job_id=self.job_id, token=self.token):
                raise StageLost()
            artifacts.demote_complete(conn, artifact_id)

    def _phase(self, name: str, since: float) -> None:
        self.timings[name] = round(self.deps.clock() - since, 3)

    # -- the attempt ---------------------------------------------------------------------------------------------
    def execute(self) -> dict[str, Any]:
        try:
            self.config = for_run(self.run.get("config_snapshot"), self.settings.configs_dir)
        except FrozenAsrInvalid as exc:
            raise StageFailed(RUN_CONFIG_INVALID, str(exc)) from None
        self.profile_name, self.profile = self._pin()
        language = self._language()
        source = self._source()
        try:
            pin = self.config.models[self.profile.model]
            check_pin(self.profile.model, pin)
            asr_key = producer_key("ASR_AUDIO", [source["sha256"]], ASR_PARAMS)
            key = tr.transcript_producer_key(
                source_sha256=source["sha256"], asr_audio_key=asr_key, language=language, model_repo=pin.repo,
                model_revision=pin.revision, compute_type=self.profile.compute_type, config=self.config)
            reused = self._reuse(key)
            if reused is not None:
                return reused
            if self.profile.device == "GPU":
                reason = gpu_taint(transition.job_outcome_marker(self._previous_error()))
                if reason is not None:
                    return self._repin(self._cpu_profile(), reason)
            audio_row, broken = self._asr_audio(asr_key)
            if audio_row is None:
                return self._redirect(PREPARE, ASR_AUDIO_MISSING, also=self._demoting(broken))
            return self._transcribe(language, pin, asr_key, key, audio_row)
        except AsrError as error:
            return self._asr_failure(error)

    def _asr_failure(self, error: AsrError) -> dict[str, Any]:
        decision = next_action(error, config=self.config, profile=self.profile_name, attempt=self.ctx.lease.attempt)
        log.warning("transcribe.asr_error", run=self.run_id, job=self.job_id, error=type(error).__name__,
                    action=decision.action.value, code=decision.outcome_code, target=decision.target_profile)
        if decision.action is Action.FAIL:
            raise StageFailed(decision.outcome_code or ASR_FAILED, str(error))
        if decision.action is Action.RETRY:
            raise TransientJobError(f"{decision.outcome_code}: {error}")
        assert decision.target_profile is not None
        return self._repin(decision.target_profile, decision.reason)

    def _pin(self) -> tuple[str, Profile]:
        snapshot = self.run.get("config_snapshot") or {}
        asr = snapshot.get("asr")
        if not isinstance(asr, dict):
            raise StageFailed(RUN_CONFIG_INVALID, "the run has no pinned ASR configuration")
        name = asr.get("profile")
        if not isinstance(name, str) or name not in self.config.profiles:
            raise StageFailed(RUN_CONFIG_INVALID, "the run's ASR profile is not defined")
        profile = self.config.profile(name)
        if (asr.get("device"), asr.get("model"), asr.get("compute_type")) != \
                (profile.device, profile.model, profile.compute_type):
            raise StageFailed(RUN_CONFIG_INVALID, "the run's pin differs from its profile")
        if self.ctx.lease.resource_class != profile.device:
            raise StageFailed(RUN_CONFIG_INVALID, "the job runs in another worker class than the pin")
        if self.ctx.payload.get("account_id") != self.account_id:
            raise StageFailed(RUN_CONFIG_INVALID, "the job names another account")
        return name, profile

    def _language(self) -> str | None:
        value = (self.run.get("config_snapshot") or {}).get("language")
        if value is None:
            return None
        if isinstance(value, str) and LANGUAGE_RE.fullmatch(value.strip().lower()):
            return value.strip().lower()
        raise StageFailed(RUN_CONFIG_INVALID, "the run's language is not a language code")

    def _source(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            source = conn.execute(select(_art).where(
                _art.c.id == self.run["source_artifact_id"], _art.c.account_id == self.account_id,
                _art.c.artifact_class == "SOURCE_LOCAL", _art.c.state == "COMPLETE")).mappings().first()
        if source is None:
            raise StageFailed(SOURCE_MISSING, "no complete source artifact")
        return dict(source)

    def _cpu_profile(self) -> str:
        cpu = cpu_profile_of(self.config, self.profile_name)
        if cpu is None:
            raise StageFailed(ASR_FAILED, "the GPU attempt was lost and the profile has no CPU fallback")
        return cpu

    def _previous_error(self) -> str | None:
        with self.engine.connect() as conn:
            return conn.execute(select(_jobs.c.last_error).where(_jobs.c.id == self.job_id)).scalar_one_or_none()

    def _own(self, artifact_class: str, key: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(_art).where(
                _art.c.pipeline_run_id == self.run_id, _art.c.account_id == self.account_id,
                _art.c.artifact_class == artifact_class, _art.c.state == "COMPLETE",
                _art.c.producer_key == key)).mappings().first()
        return dict(row) if row is not None else None

    def _reuse(self, key: str) -> dict[str, Any] | None:
        row = self._own(tr.ARTIFACT_CLASS, key)
        if row is None:
            return None
        if not self._intact_transcript(row):
            self._demote(row["id"])                                     # G2: regenerate under the partial unique index
            return None
        next_job = transition.advance(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                      definition=TRANSCRIBE, artifacts=[],
                                      timings={"transcribe_s": round(self.deps.clock() - self.started, 3)})
        if next_job is None:
            return {"skipped": "the fence was lost before the commit"}
        return {"run_id": self.run_id, "next_job_id": next_job, "transcript": row["id"], "reused": True}

    def _intact_transcript(self, row: dict[str, Any]) -> bool:
        if not artifacts.verify_complete(self.paths, self.account_id, row, self.ctx.check_cancelled):
            return False
        try:
            doc = json.loads(self.paths.resolve_rel(self.account_id, row["rel_path"]).read_bytes().decode("utf-8"))
            tr.validate_document(doc)
        except (OSError, ValueError):
            return False
        return True

    def _asr_audio(self, asr_key: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """(the intact ASR_AUDIO row, None), or (None, the broken COMPLETE row to demote, if any)."""
        row = self._own("ASR_AUDIO", asr_key)
        if row is None:
            return None, None
        if not artifacts.verify_complete(self.paths, self.account_id, row, self.ctx.check_cancelled):
            return None, row
        return row, None

    @staticmethod
    def _demoting(row: dict[str, Any] | None) -> Callable[[Connection], None] | None:
        if row is None:
            return None
        return lambda conn: artifacts.demote_complete(conn, row["id"])

    # -- the transcription -----------------------------------------------------------------------------------------
    def _transcribe(self, language: str | None, pin: ModelPin, asr_key: str, key: str,
                    audio_row: dict[str, Any]) -> dict[str, Any]:
        self.ctx.check_cancelled()
        t0 = self.deps.clock()
        try:
            pcm = read_asr_audio(self.paths.resolve_rel(self.account_id, audio_row["rel_path"]),
                                 expected_frames=(audio_row.get("media_info") or {}).get("frames"))
        except OSError:
            raise TransientJobError("ASR_AUDIO could not be read") from None
        self._phase("read_audio_s", t0)
        workdir = self.ctx.attempt_dir
        if _disk_low(workdir, int(pcm.duration_us / 3.6e9 * TRANSCRIPT_BYTES_PER_HOUR) + 1,
                     self.settings.disk_critical_gb):
            raise DiskFull("not enough free disk space for the transcript")
        t0 = self.deps.clock()
        model = validate_local_model(self.profile.model, pin, self.settings.asr_models_dir, verify_hashes=True,
                                     check=self.ctx.check_cancelled)
        self._phase("validate_model_s", t0)
        progress = _Progress(self.ctx, self.deps.clock, self._deadline_s(pcm), pcm.duration_us / 1_000_000)
        progress.write(force=True)
        t0 = self.deps.clock()
        engine = self.deps.open_engine(EngineSpec(model, self.profile.device, self.profile.compute_type,
                                                  self.settings.asr_cpu_threads, self.config.decode.seed))
        samples = engine.samples(pcm)
        self._phase("runtime_s", t0)
        t0 = self.deps.clock()
        speech = engine.detect_speech(samples, self.config.decode_options())
        self._phase("vad_s", t0)
        if not speech:
            raise NoSpeech("the VAD found no speech")
        self.ctx.check_cancelled()
        if self.profile.device == "GPU":
            outcome = self._on_gpu(engine, samples, speech, language, pcm, progress)
            if isinstance(outcome, dict):
                return outcome                                          # re-pinned: no model was loaded here
        else:
            outcome = self._recognise(engine, samples, speech, language, pcm, progress)
        return self._publish(outcome, engine, model, pcm, speech, language, asr_key, key, audio_row, progress)

    def _deadline_s(self, pcm: PcmAudio) -> float:
        rtf = self.settings.asr_deadline_rtf_gpu if self.profile.device == "GPU" else self.settings.asr_deadline_rtf_cpu
        return (self.settings.asr_deadline_floor_s + rtf * pcm.duration_us / 1_000_000
                + self.config.g12.max_extra_wall_s)

    def _on_gpu(self, engine: Any, samples: Any, speech: list[Interval], language: str | None, pcm: PcmAudio,
                progress: _Progress) -> _Recognised | dict[str, Any]:
        margin = self.settings.gpu_vram_margin_mb
        t0 = self.deps.clock()
        try:
            with self.deps.hold_gpu(self.ctx) as held:
                free = held.gpu.free_mb if held.gpu is not None else None
                decision = admit_gpu(self.config, self.profile_name, lock=LOCK_ACQUIRED, free_vram_mb=free,
                                     margin_mb=margin)
                self._phase("gpu_admission_s", t0)
                self.vram = {"free_before_mb": free, "est_mb": self.profile.est_vram_mb, "margin_mb": margin}
                if decision.action is Admit.LOAD:
                    return self._recognise(engine, samples, speech, language, pcm, progress)
        except ResourceUnavailable as refused:
            free = refused.gpu.free_mb if refused.gpu is not None else None
            decision = admit_gpu(self.config, self.profile_name, lock=refused.code or LOCK_BUSY, free_vram_mb=free,
                                 margin_mb=margin)
            if decision.action is Admit.DEFER:
                raise ResourceUnavailable(refused.reason, refused.retry_after_s, code=decision.reason,
                                          gpu=refused.gpu) from None
        if decision.action is Admit.REPIN:
            assert decision.profile is not None
            return self._repin(decision.profile, decision.reason)
        raise ResourceUnavailable(f"{decision.reason}: no admissible free-VRAM figure", code=decision.reason)

    def _recognise(self, engine: Any, samples: Any, speech: list[Interval], language: str | None, pcm: PcmAudio,
                   progress: _Progress) -> _Recognised:
        options = self.config.decode_options()
        duration, min_word_us = pcm.duration_us, self.config.ar1.min_word_ms * 1000

        def check_language(detected: DetectedLanguage) -> None:
            if language is None and detected.probability < self.config.language.min_probability:
                raise LanguageUndetected(f"detected {detected.code!r} with probability {detected.probability:.2f}")

        try:
            t0 = self.deps.clock()
            engine.load()
            self._phase("load_s", t0)
            self.ctx.check_cancelled()
            t0 = self.deps.clock()
            main = engine.transcribe(samples, options, language=language, on_segment=progress.segment,
                                     on_language=check_language)
            self._phase("main_s", t0)
            segments, report = sanitize_segments(main.segments, duration_us=duration, min_word_us=min_word_us)
            segments = flag_hallucinations(segments, self.config.hallucination, audio_end_us=duration)
            t0 = self.deps.clock()
            recovery = recover_uncovered(engine, samples, segments, speech=speech,
                                         params=CoverageParams.from_config(self.config.g12), options=options,
                                         language=main.language.code, duration_us=duration, min_word_us=min_word_us,
                                         guard=self.config.hallucination, clock=self.deps.clock,
                                         check_cancelled=progress.span)
            self._phase("recovery_s", t0)
        finally:
            engine.close()                                              # a poisoned engine keeps everything
        return _Recognised(main.language, len(main.segments), report, recovery)

    def _publish(self, got: _Recognised, engine: Any, model: LocalModel, pcm: PcmAudio, speech: list[Interval],
                 language: str | None, asr_key: str, key: str, audio_row: dict[str, Any],
                 progress: _Progress) -> dict[str, Any]:
        recovery = got.recovery
        words = sum(len(s.words) for s in recovery.segments)
        if words == 0:
            raise NoSpeech("nothing was recognised")
        try:
            doc = tr.build_document(language=got.language, duration_us=pcm.duration_us, segments=recovery.segments,
                                    speech=list(speech), ratio_before=recovery.ratio_before,
                                    ratio_after=recovery.ratio_after, speech_us=recovery.speech_us,
                                    budget_exhausted=recovery.budget_exhausted, attempts=recovery.attempts,
                                    warnings=recovery.warnings, sanitisation=got.sanitisation)
            data = tr.dumps(doc)
        except ValueError as exc:                                       # TranscriptInvalid, or NaN in a score
            raise StageFailed(ASR_FAILED, f"the transcript is not valid ({exc})") from None
        work = self.ctx.attempt_dir / TRANSCRIPT_WORK
        try:
            digest = write_atomic(work, data, validate=lambda p: tr.validate_document(
                json.loads(p.read_bytes().decode("utf-8")), duration_us=pcm.duration_us))
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise DiskFull("no room for the transcript") from None
            raise
        artifact_id = new_ulid()
        rel = self.paths.run_rel_path(self.run_id, artifact_id, ".json")
        final = self.paths.resolve_rel(self.account_id, rel)
        final.parent.mkdir(parents=True, exist_ok=True)
        try:
            move_no_overwrite(work, final)
        except PermissionError:
            raise TransientJobError("the transcript file is locked") from None
        size, now = final.stat().st_size, utcnow()
        total = round(self.deps.clock() - self.started, 3)
        audio_s = pcm.duration_us / 1_000_000
        exhausted_by = None
        if recovery.budget_exhausted:
            exhausted_by = "ATTEMPTS" if len(recovery.attempts) >= self.config.g12.max_attempts else "WALL_TIME"
        diagnostics = {"timings_s": {**self.timings, "total_s": total}, "audio_s": round(audio_s, 3),
                       "rtf": round(total / audio_s, 4) if audio_s else None, "segments_main": got.main_segments,
                       "recovery_ms": [a.duration_ms for a in recovery.attempts],
                       "budget_exhausted_by": exhausted_by, "cpu_threads": self.settings.asr_cpu_threads,
                       "vram": self.vram}
        producer = tr.build_producer(
            tool="faster-whisper", versions=engine.versions, model=model.identity(), profile=self.profile_name,
            device=self.profile.device, compute_type=self.profile.compute_type, language_requested=language,
            asr_audio_artifact_id=audio_row["id"], asr_audio_producer_key=asr_key,
            asr_audio_sha256=audio_row["sha256"], config_identity=self.config.identity(), job_id=self.job_id,
            attempt=self.ctx.lease.attempt, generation=self.run["retry_generation"], diagnostics=diagnostics)
        row = {
            "id": artifact_id, "account_id": self.account_id, "pipeline_run_id": self.run_id,
            "artifact_class": tr.ARTIFACT_CLASS, "state": "COMPLETE", "producer_key": key, "rel_path": rel,
            "sha256": digest, "size_bytes": size, "media_type": "application/json", "time_domain": "SOURCE",
            "derived_from_id": audio_row["id"], "producer": producer,
            "media_info": {**tr.media_summary(doc), "duration_us": pcm.duration_us},
            "retention_class": "KEEP_WITH_RUN", "created_at": now, "updated_at": now, "version": 1,
        }
        progress.write("FINISHING", force=True)

        def still_there(conn: Connection) -> None:
            # Plan G4: the commit checks the file is still in place before it is marked COMPLETE.
            if not artifacts.file_ok(final, size):
                raise TransientJobError("the transcript disappeared before the commit")

        next_job = transition.advance(self.engine, run_id=self.run_id, job_id=self.job_id, token=self.token,
                                      definition=TRANSCRIBE, artifacts=[row], timings={"transcribe_s": total},
                                      also=still_there, now=now)
        if next_job is None:
            return {"skipped": "the fence was lost before the commit"}         # the file is an orphan (G4 sweep)
        return {"run_id": self.run_id, "next_job_id": next_job, "transcript": artifact_id, "profile": self.profile_name,
                "language": got.language.code, "words": words, "warnings": len(doc["warnings"])}

    def cleanup(self) -> None:
        """Only the attempt's own work files: progress.json stays for the watchdog until the attempt directory is
        swept (pipeline.maintenance.sweep_attempt_dirs), so a RUNNING job never loses its progress record."""
        work = self.settings.temp_dir / self.job_id / self.token[:8] / TRANSCRIPT_WORK
        for path in (work, work.with_name(work.name + TMP_SUFFIX)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                log.warning("transcribe.cleanup_failed", job=self.job_id, file=path.name)


def _disk_low(workdir: Path, need_bytes: int, critical_gb: float) -> bool:
    free = shutil.disk_usage(workdir).free
    return free - need_bytes < critical_gb * GIB
