"""S1.2c-B B3: the s1.transcribe stage (S1 plan §5.2, §7, G1, G2, G4, G8, G12; DECISIONS S1.2c-B-*).

The engine is a stub (``asr_helpers.StubBackend`` plus the engine methods) and the GPU lock a stub context
manager, so these tests need no ASR package and no GPU. The model store is real: tiny models are prepared with the
real prepare-model code into each test's data directory, against a copy of configs/ whose asr.toml pins them; the
runs, jobs, fences, artifacts and files are the real ones."""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import time
import wave
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import insert, select, text, update

from asr_helpers import StubBackend, interval, segment, word, words_run
from factory.backend.asr import backend as be
from factory.backend.asr import transcript as tr
from factory.backend.asr.config import load_asr_config
from factory.backend.asr.prepare_model import prepare_from_dir
from factory.backend.asr.snapshot import verify_append_only
from factory.backend.asr.types import DetectedLanguage, SpanResult
from factory.backend.core.gpu import GpuInfo
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import current_identity
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.models import Account, Artifact, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import TransientJobError
from factory.backend.jobs.states import ErrorClass, ResourceClass
from factory.backend.pipeline import stages, transition
from factory.backend.pipeline import transcribe as ts
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.pipeline.prepare import ASR_PARAMS
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services.config_service import seed_from_files
from factory.backend.workers.asr_runtime import ASR_STALLED, marker, worker_stopped_prefixes
from factory.backend.workers.context import JobCancelled, JobContext, ResourceUnavailable
from factory.backend.workers.handlers import load_handlers
from test_pipeline_prepare import artifacts_of, jobs_of, media_settings, run_row
from test_pipeline_redirect import CPU_PIN, GPU_SNAPSHOT, at_transcribe

ROOT = Path(__file__).resolve().parent.parent
CPU_SNAPSHOT = {**GPU_SNAPSHOT, "asr": CPU_PIN}
SMALL_GPU_PIN = {"device": "GPU", "profile": "GPU_SMALL_FP16", "model": "small", "compute_type": "float16",
                 "est_vram_mb": 1024}
AUDIO_FRAMES = 30 * 16000                                 # 30 s of prepared audio
TINY = {                                                  # tiny stand-ins, pinned by size and sha256 like the real ones
    "small": {"config.json": b'{"tiny": "small"}', "model.bin": b"small-weights", "tokenizer.json": b"{}",
              "vocabulary.txt": b"a\nb\n"},
    "turbo": {"config.json": b'{"tiny": "turbo"}', "model.bin": b"turbo-weights", "preprocessor_config.json": b"{}",
              "tokenizer.json": b"{}", "vocabulary.json": b"[]"},
}


# -- fixtures --------------------------------------------------------------------------------------------------------


def tiny_configs(dst: Path) -> Path:
    shutil.copytree(ROOT / "configs", dst)
    toml = (dst / "asr.toml").read_text(encoding="utf-8")
    for role, files in TINY.items():
        for name, data in files.items():
            block = re.compile(rf'(\[models\.{role}\.files\."{re.escape(name)}"\]\r?\nsize_bytes = )\d+'
                               rf'(\r?\nsha256 = ")[0-9a-f]{{64}}(")')
            toml, n = block.subn(rf"\g<1>{len(data)}\g<2>{hashlib.sha256(data).hexdigest()}\g<3>", toml)
            assert n == 1, (role, name)
    (dst / "asr.toml").write_text(toml, encoding="utf-8")
    return dst


@pytest.fixture
def env(migrated, tmp_path):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with engine.connect() as c:
        account_id = c.execute(select(Account.id).where(Account.slug == "gaming")).scalar_one()
    settings = media_settings(migrated).model_copy(update={"configs_dir": tiny_configs(tmp_path / "configs")})
    config = load_asr_config(settings.configs_dir / "asr.toml")
    for role, files in TINY.items():                    # the real preparation path, from a local directory
        source = tmp_path / "model-src" / role
        source.mkdir(parents=True)
        for name, data in files.items():
            (source / name).write_bytes(data)
        prepare_from_dir(role, config.models[role], settings.asr_models_dir, source)
    yield settings, engine, account_id
    engine.dispose()


def wav_bytes(frames: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x01\x00" * frames)
    return buffer.getvalue()


def source_of(engine, run_id) -> dict:
    with engine.connect() as c:
        run = c.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one()
        return dict(c.execute(select(Artifact.__table__).where(Artifact.id == run["source_artifact_id"])).mappings().one())


def add_asr_audio(env, run_id, *, frames=AUDIO_FRAMES, recorded_frames=None, account_id=None) -> dict:
    """What s1.prepare leaves behind: a COMPLETE ASR_AUDIO row with its WAV under the run's directory."""
    settings, engine, owner = env
    account = account_id or owner
    source = source_of(engine, run_id)
    data = wav_bytes(frames)
    paths, artifact_id = MediaPaths(settings.media_dir), new_ulid()
    rel = paths.run_rel_path(run_id, artifact_id, ".wav")
    path = paths.resolve_rel(account, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    recorded = frames if recorded_frames is None else recorded_frames
    row = dict(id=artifact_id, account_id=account, pipeline_run_id=run_id, artifact_class="ASR_AUDIO",
               state="COMPLETE", producer_key=producer_key("ASR_AUDIO", [source["sha256"]], ASR_PARAMS), rel_path=rel,
               sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), media_type="audio/wav",
               time_domain="SOURCE", derived_from_id=source["id"], producer={"tool": "ffmpeg"},
               media_info={"frames": recorded, "sample_rate": 16000, "channels": 1,
                           "duration_us": recorded * 1_000_000 // 16000},
               retention_class="CACHE", created_at=utcnow(), updated_at=utcnow(), version=1)
    with write_transaction(engine) as c:
        c.execute(insert(Artifact.__table__).values(**row))
    return row


def staged(env, snapshot=CPU_SNAPSHOT, *, audio=True, **audio_kw):
    """A run owned by a leased, begun s1.transcribe job, with the ASR_AUDIO prepare made. The s1.select job an
    earlier run of the same test committed is cancelled first (no handler in this slice), so the fixture's lease
    takes the new run's s1.prepare job."""
    _settings, engine, _account = env
    with engine.connect() as c:
        waiting = c.execute(select(Job.id).where(Job.stage == "s1.select", Job.state == "QUEUED")).scalars().all()
    for job_id in waiting:
        JobQueue(engine).cancel(job_id, reason="no s1.select handler in S1.2c-B")
    run_id, ctx = at_transcribe(env, snapshot)
    return run_id, ctx, (add_asr_audio(env, run_id, **audio_kw) if audio else None)


class StubEngine(StubBackend):
    """The stub backend plus what the stage needs from an engine; records every call in ``events``."""

    def __init__(self, *, load_error=None, main_error=None, poison=False, before_main=None, **kw):
        super().__init__(**kw)
        self.events: list[tuple] = []
        self.load_error, self.main_error, self.poison, self.before_main = load_error, main_error, poison, before_main
        self.versions = {"backend": "1", "faster_whisper": "1.2.1", "ctranslate2": "4.8.3"}
        self.poisoned = False
        self.loads = 0

    def samples(self, pcm):
        self.events.append(("samples", pcm.frames))
        return pcm

    def detect_speech(self, samples, options):
        self.events.append(("vad",))
        return super().detect_speech(samples, options)

    def load(self):
        self.loads += 1
        self.events.append(("load",))
        if self.load_error is not None:
            self.poisoned = self.poison
            raise self.load_error

    def transcribe(self, samples, options, *, language, on_segment, on_language=None):
        self.events.append(("transcribe", language))
        if self.before_main is not None:
            self.before_main()
        if self.main_error is not None:
            self.poisoned = self.poison
            raise self.main_error
        return super().transcribe(samples, options, language=language, on_segment=on_segment,
                                  on_language=on_language)

    def transcribe_span(self, samples, span, options, *, language):
        self.events.append(("span", language))
        return super().transcribe_span(samples, span, options, language=language)

    def close(self):
        self.events.append(("close", self.poisoned))
        super().close()


def speaking(**kw) -> StubEngine:
    """Ten seconds of speech, fully recognised: no G12 recovery needed."""
    words = words_run(10.0, 24, step_s=0.4, length_s=0.35)
    return StubEngine(speech=[interval(10, 20)], segments=[segment(0, words[:12]), segment(1, words[12:])], **kw)


def unexpected_gpu(_ctx):
    raise AssertionError("this path must not take the GPU lock")


def gpu(events, *, code="ACQUIRED", free=5600):
    info = GpuInfo("RTX 3060 Laptop", "616.92", 6144, 6144 - free, free) if free is not None else None

    @contextmanager
    def hold(_ctx):
        events.append(("acquire",))
        if code != "ACQUIRED":
            raise ResourceUnavailable(f"refused: {code}", code=code, gpu=info)
        try:
            yield SimpleNamespace(acquired=True, gpu=info, code="ACQUIRED")
        finally:
            events.append(("release",))
    return hold


def deps(engine_obj=None, *, hold=None, specs=None, clock=None, open_error=None) -> ts.Deps:
    def open_engine(spec):
        if specs is not None:
            specs.append(spec)
        if open_error is not None:
            raise open_error
        if engine_obj is None:
            raise AssertionError("this path must not open an engine")
        return engine_obj
    return ts.Deps(open_engine=open_engine, hold_gpu=hold or unexpected_gpu, clock=clock or time.monotonic)


def transcripts(engine, run_id) -> list[dict]:
    return [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "TRANSCRIPT"]


def expected_key(env, run_id, profile, language=None) -> str:
    settings, engine, _ = env
    cfg = load_asr_config(settings.configs_dir / "asr.toml")
    sha = source_of(engine, run_id)["sha256"]
    pin = cfg.models[cfg.profile(profile).model]
    return tr.transcript_producer_key(source_sha256=sha, asr_audio_key=producer_key("ASR_AUDIO", [sha], ASR_PARAMS),
                                      language=language, model_repo=pin.repo, model_revision=pin.revision,
                                      compute_type=cfg.profile(profile).compute_type, config=cfg)


def file_of(env, row) -> Path:
    settings, _engine, account_id = env
    return MediaPaths(settings.media_dir).resolve_rel(account_id, row["rel_path"])


def next_attempt(env, ctx, outcome: str) -> JobContext:
    """The same job again, after its previous attempt ended as ``outcome`` (the real queue operations)."""
    settings, engine, _ = env
    queue = JobQueue(engine, retry_base_s=0.0, retry_cap_s=0.0)
    if outcome == "stalled":                              # what the watchdog writes after killing a stall
        queue.fail(ctx.lease, marker(ASR_STALLED, "STALL_LIMIT; basis PROGRESS"), error_class=ErrorClass.TRANSIENT)
    elif outcome == "lost":                               # what recovery writes for a vanished worker
        queue.reclaim_owned_by(ctx.lease.worker_uuid, reason="worker process 1 is gone",
                               stage_prefixes=worker_stopped_prefixes())
    elif outcome == "stopped":                            # a factory stop: not a crash
        queue.release_owned_by(ctx.lease.worker_uuid, reason="worker stopped by the factory: shutdown")
    elif outcome == "disk":                               # DISK_FULL's one transient retry
        queue.fail(ctx.lease, TransientJobError("not enough free disk space for the transcript"))
    elif outcome == "deferred":
        queue.defer(ctx.lease, 0.0, reason="GPU is busy with another job")
    got = queue.lease("W" * 26, ResourceClass(ctx.lease.resource_class), now=utcnow() + timedelta(hours=2))
    assert got is not None and got.job_id == ctx.lease.job_id
    queue.start(got)
    return JobContext(got, settings, engine, "W" * 26, ctx.identity)


# -- registration --------------------------------------------------------------------------------------------------


def test_the_stage_is_registered_and_still_unreachable_from_production():
    handlers = load_handlers()
    assert handlers["s1.transcribe"] is ts.transcribe and stages.TRANSCRIBE.next_stage == "s1.select"
    assert "s1.select" in handlers and "s1.rank" in handlers              # S1.3-B adds select, S1.3-C rank
    assert "s1.preview" in handlers                                       # S1.4 (S1.4-TESTS); still no job


# -- the CPU path end to end ------------------------------------------------------------------------------------------


def test_a_cpu_run_is_transcribed_published_and_advanced_to_select(env):
    settings, engine, account_id = env
    run_id, ctx, audio = staged(env)
    stub, specs = speaking(), []
    out = ts.run_stage(ctx, deps(stub, specs=specs))
    (select_job,) = jobs_of(engine, run_id, "s1.select")
    assert out["next_job_id"] == select_job["id"] and out["words"] == 24 and out["language"] == "ru"
    run = run_row(engine, run_id)
    assert (run["state"], run["stage"], run["current_job_id"]) == ("RUNNING", "FINDING_MOMENTS", select_job["id"])
    assert select_job["idempotency_key"] == stages.SELECT.key(run_id, 0) and select_job["resource_class"] == "CPU"
    assert "transcribe_s" in run["stage_timings"]
    (row,) = transcripts(engine, run_id)
    assert row["state"] == "COMPLETE" and row["producer_key"] == expected_key(env, run_id, "CPU_SMALL_INT8")
    assert row["rel_path"] == f"runs/{run_id}/{row['id']}.json" and row["media_type"] == "application/json"
    assert (row["time_domain"], row["derived_from_id"], row["retention_class"]) == ("SOURCE", audio["id"],
                                                                                     "KEEP_WITH_RUN")
    data = file_of(env, row).read_bytes()
    assert hashlib.sha256(data).hexdigest() == row["sha256"] and len(data) == row["size_bytes"]
    doc = json.loads(data)
    tr.validate_document(doc, duration_us=AUDIO_FRAMES * 1_000_000 // 16000)
    assert data == tr.dumps(doc)                                          # canonical bytes
    assert row["media_info"] == {**tr.media_summary(doc), "duration_us": 30_000_000}
    producer = row["producer"]
    assert all(producer.get(f) is not None for f in tr.REQUIRED_PRODUCER_FIELDS if f != "language_requested")
    assert (producer["profile"], producer["device"], producer["compute_type"]) == ("CPU_SMALL_INT8", "CPU", "int8")
    assert producer["asr_audio_artifact_id"] == audio["id"] and producer["generation"] == 0
    assert producer["model"]["hashes_verified"] is True and producer["model"]["repo"] == "Systran/faster-whisper-small"
    assert set(producer["diagnostics"]) >= {"timings_s", "rtf", "cpu_threads", "recovery_ms", "vram"}
    (spec,) = specs
    assert (spec.device, spec.compute_type, spec.cpu_threads, spec.seed) == ("CPU", "int8", settings.asr_cpu_threads, 0)
    assert stub.loads == 1 and stub.events[-1] == ("close", False)
    assert stub.main_calls[0][1] is None                                  # auto-detected, the run asked for none


def test_the_document_depends_on_the_inputs_only_never_on_time_or_host(env):
    settings, engine, _ = env
    docs = []
    for step, threads in ((0.001, 4), (3.0, 8)):                          # a fast and a very slow host
        ticks = iter(range(10**6))
        local = (settings.model_copy(update={"asr_cpu_threads": threads}), engine, env[2])
        run_id, ctx, _ = staged(local)
        ts.run_stage(ctx, deps(speaking(), clock=lambda s=step: next(ticks) * s))
        (row,) = transcripts(engine, run_id)
        docs.append((file_of(env, row).read_bytes(), row["producer"]["diagnostics"]))
    (bytes_a, diag_a), (bytes_b, diag_b) = docs
    assert bytes_a == bytes_b                                              # same inputs, same bytes
    assert diag_a["cpu_threads"] == 4 and diag_b["cpu_threads"] == 8 and diag_a["timings_s"] != diag_b["timings_s"]
    assert b"duration_ms" not in bytes_a and b"cpu_threads" not in bytes_a and b"rtf" not in bytes_a


def test_progress_carries_the_execution_and_a_deadline_and_stays_for_the_watchdog(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(speaking()))
    from factory.backend.workers import progress
    record = progress.read_progress(progress.progress_path(settings, ctx.lease.job_id, ctx.lease.token))
    assert record is not None and record.status == "FINISHING" and record.deadline_at is not None
    assert record.execution.lease_token == ctx.lease.token and record.counters["segments"] == 2
    assert record.counters["words"] == 24 and record.counters["audio_s"] == 30.0
    expected = settings.asr_deadline_floor_s + settings.asr_deadline_rtf_cpu * 30 + 300.0
    assert abs((record.deadline_at - record.started_at).total_seconds() - expected) < 30
    assert not (ctx.attempt_dir / ts.TRANSCRIPT_WORK).exists()             # the work file is gone, progress stays


# -- already done, G2, ASR_AUDIO -----------------------------------------------------------------------------------------


def _back_to_transcribe(env, run_id) -> JobContext:
    """Restart s1.transcribe under the next generation from the select stage (as a later retry would)."""
    settings, engine, _ = env
    queue = JobQueue(engine)
    lease_ = queue.lease("S" * 26, ResourceClass.CPU)
    assert lease_ is not None and lease_.stage == "s1.select"
    queue.start(lease_)
    transition.begin(engine, run_id=run_id, job_id=lease_.job_id, token=lease_.token, definition=stages.SELECT)
    new_id = transition.redirect(engine, run_id=run_id, job_id=lease_.job_id, token=lease_.token,
                                 current=stages.SELECT, target=stages.TRANSCRIBE, reason="TEST_RETRY")
    got = queue.lease("W" * 26, ResourceClass.CPU)
    assert got is not None and got.job_id == new_id
    queue.start(got)
    return JobContext(got, settings, engine, "W" * 26, current_identity())


def test_an_intact_transcript_of_the_same_inputs_is_reused_without_an_engine(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(speaking()))
    (first,) = transcripts(engine, run_id)
    again = _back_to_transcribe(env, run_id)
    out = ts.run_stage(again, deps(None))                                 # opening an engine would fail the test
    assert out["reused"] is True and out["transcript"] == first["id"]
    assert [t["id"] for t in transcripts(engine, run_id)] == [first["id"]]
    assert run_row(engine, run_id)["current_job_id"] == out["next_job_id"]


def test_a_damaged_transcript_is_demoted_and_regenerated(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(speaking()))
    (first,) = transcripts(engine, run_id)
    path = file_of(env, first)
    path.write_bytes(path.read_bytes().replace(b'"ru"', b'"xx"'))        # same size, other bytes
    again = _back_to_transcribe(env, run_id)
    out = ts.run_stage(again, deps(speaking()))
    rows = {t["id"]: t for t in transcripts(engine, run_id)}
    assert rows[first["id"]]["state"] == "FAILED" and rows[out["transcript"]]["state"] == "COMPLETE"
    assert rows[out["transcript"]]["producer_key"] == first["producer_key"]


@pytest.mark.parametrize("damage", ["missing_row", "changed_file", "missing_file"])
def test_lost_or_changed_asr_audio_goes_back_to_prepare(env, damage):
    settings, engine, _ = env
    run_id, ctx, audio = staged(env, audio=damage != "missing_row")
    if damage == "changed_file":
        path = file_of(env, audio)
        path.write_bytes(path.read_bytes()[:-2] + b"\x07\x07")
    elif damage == "missing_file":
        file_of(env, audio).unlink()
    out = ts.run_stage(ctx, deps(None))
    run = run_row(engine, run_id)
    assert out["reason"] == "ASR_AUDIO_MISSING" and out["stage"] == "s1.prepare"
    assert run["retry_generation"] == 1 and run["stage"] == "PREPARING" and run["current_job_id"] == out["redirected"]
    assert run["config_snapshot"]["asr"]["history"][-1]["reason"] == "ASR_AUDIO_MISSING"
    if audio is not None:                                                  # demoted in the same transaction
        (row,) = [a for a in artifacts_of(engine, run_id) if a["id"] == audio["id"]]
        assert row["state"] == "FAILED"


def test_an_intact_asr_audio_in_an_unexpected_format_fails_the_run(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, recorded_frames=AUDIO_FRAMES + 1)        # prepare recorded another frame count
    out = ts.run_stage(ctx, deps(None))
    assert out["outcome"] == "ASR_AUDIO_UNAVAILABLE"
    assert (run_row(engine, run_id)["state"], run_row(engine, run_id)["outcome_code"]) == ("FAILED",
                                                                                            "ASR_AUDIO_UNAVAILABLE")


def test_another_accounts_audio_is_invisible(env):
    settings, engine, account_id = env
    with engine.connect() as c:
        other = c.execute(select(Account.id).where(Account.slug == "food")).scalar_one()
    run_id, ctx, _ = staged(env, account_id=other)                         # right run, right key, wrong account
    out = ts.run_stage(ctx, deps(None))
    assert out["reason"] == "ASR_AUDIO_MISSING"


# -- domain outcomes ------------------------------------------------------------------------------------------------------


def test_no_speech_fails_before_any_model_loads_or_the_gpu_is_taken(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    stub = StubEngine(speech=[])
    out = ts.run_stage(ctx, deps(stub, hold=unexpected_gpu))
    assert out["outcome"] == "NO_SPEECH_DETECTED" and stub.loads == 0
    assert run_row(engine, run_id)["outcome_code"] == "NO_SPEECH_DETECTED" and not transcripts(engine, run_id)


def test_speech_that_yields_no_words_fails_no_speech(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    out = ts.run_stage(ctx, deps(StubEngine(speech=[interval(10, 20)], segments=[])))
    assert out["outcome"] == "NO_SPEECH_DETECTED"


def test_an_unsure_language_fails_before_decoding_and_a_configured_one_is_used_throughout(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    unsure = speaking(language=DetectedLanguage("ru", 0.3, "DETECTED"))
    assert ts.run_stage(ctx, deps(unsure))["outcome"] == "LANGUAGE_DETECTION_FAILED"
    run_id, ctx, _ = staged(env, {**CPU_SNAPSHOT, "language": "RU"})
    gap = StubEngine(speech=[interval(10, 20)], segments=[segment(0, words_run(10.0, 5, step_s=0.4, length_s=0.35))],
                     language=DetectedLanguage("ru", 1.0, "CONFIGURED"))
    out = ts.run_stage(ctx, deps(gap))
    assert out["language"] == "ru" and gap.main_calls[0][1] == "ru"
    assert gap.span_calls and {language for _span, _opt, language in gap.span_calls} == {"ru"}
    (row,) = transcripts(engine, run_id)
    assert row["producer"]["language_requested"] == "ru"
    assert row["producer_key"] == expected_key(env, run_id, "CPU_SMALL_INT8", language="ru")


def test_g12_recovers_a_dropped_span_and_reports_what_stays_uncovered(env):
    settings, engine, _ = env
    before = words_run(10.0, 6, step_s=0.5, length_s=0.45)
    after = words_run(20.0, 6, step_s=0.5, length_s=0.45)
    lost = words_run(13.0, 14, step_s=0.5, length_s=0.45, prefix="lost")
    run_id, ctx, _ = staged(env)
    found = StubEngine(speech=[interval(10, 23)], segments=[segment(0, before), segment(1, after)],
                       span=lambda _p: SpanResult((segment(0, lost),)))
    ts.run_stage(ctx, deps(found))
    doc = json.loads(file_of(env, transcripts(engine, run_id)[0]).read_bytes())
    assert [a["outcome"] for a in doc["recovery"]] == ["RECOVERED"] and doc["warnings"] == []
    assert doc["coverage"]["ratio_after"] > doc["coverage"]["ratio_before"]
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(StubEngine(speech=[interval(10, 23)], segments=[segment(0, before), segment(1, after)])))
    doc = json.loads(file_of(env, transcripts(engine, run_id)[0]).read_bytes())
    assert [a["outcome"] for a in doc["recovery"]] == ["EMPTY"]
    assert [w["code"] for w in doc["warnings"]] == ["UNCOVERED_VAD_SPAN"]   # kept, flagged, nothing fabricated


def test_hallucination_flags_survive_into_the_document(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    words = words_run(10.0, 24, step_s=0.4, length_s=0.35)
    credit = segment(2, [word(28.0, 28.6, "Продолжение"), word(28.6, 29.2, "следует")])
    ts.run_stage(ctx, deps(StubEngine(speech=[interval(10, 20)], segments=[segment(0, words), credit])))
    doc = json.loads(file_of(env, transcripts(engine, run_id)[0]).read_bytes())
    assert "HALLUCINATION_PHRASE" in doc["segments"][-1]["flags"]           # flagged, never deleted


@pytest.mark.parametrize("snapshot", [
    {**CPU_SNAPSHOT, "asr": None},
    {**CPU_SNAPSHOT, "asr": {**CPU_PIN, "profile": "NOPE"}},
    {**CPU_SNAPSHOT, "asr": {**CPU_PIN, "compute_type": "float32"}},
    {**CPU_SNAPSHOT, "language": "Russian!"},
])
def test_a_run_whose_pin_or_language_is_not_valid_fails_run_config_invalid(env, snapshot):
    settings, engine, _ = env
    run_id, ctx = at_transcribe(env, CPU_SNAPSHOT)
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(config_snapshot=snapshot))
    out = ts.run_stage(ctx, deps(None))
    assert out["outcome"] == "RUN_CONFIG_INVALID"


def test_a_model_that_is_not_prepared_fails_and_nothing_is_downloaded(env):
    settings, engine, _ = env
    shutil.rmtree(settings.asr_models_dir / "small")
    run_id, ctx, _ = staged(env)
    out = ts.run_stage(ctx, deps(None))
    assert out["outcome"] == "MODEL_NOT_PREPARED"


def test_a_missing_runtime_fails_asr_runtime_missing(env):
    run_id, ctx, _ = staged(env)
    out = ts.run_stage(ctx, deps(open_error=be.RuntimeMissing("ctranslate2 is not installed")))
    assert out["outcome"] == "ASR_RUNTIME_MISSING"


def test_engine_failures_on_the_cpu_follow_the_failure_policy(env):
    run_id, ctx, _ = staged(env)
    assert ts.run_stage(ctx, deps(speaking(main_error=be.BackendFailure("IndexError"))))["outcome"] == "ASR_FAILED"
    run_id, ctx, _ = staged(env)
    with pytest.raises(TransientJobError, match="ASR_OOM"):              # one transient retry on the CPU ...
        ts.run_stage(ctx, deps(speaking(main_error=be.OutOfMemory("host RAM"))))
    again = next_attempt(env, ctx, "disk")
    assert ts.run_stage(again, deps(speaking(main_error=be.OutOfMemory("host RAM"))))["outcome"] == "ASR_OOM"


def test_disk_full_retries_once_then_fails_the_run(env, monkeypatch):
    settings, engine, _ = env
    monkeypatch.setattr(ts, "_disk_low", lambda *_a: True)
    run_id, ctx, _ = staged(env)
    with pytest.raises(TransientJobError, match="disk"):
        ts.run_stage(ctx, deps(speaking()))
    again = next_attempt(env, ctx, "disk")
    assert ts.run_stage(again, deps(speaking()))["outcome"] == "DISK_FULL"


def test_cancellation_mid_transcription_commits_nothing(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    stub = speaking(before_main=ctx.cancel.set)
    with pytest.raises(JobCancelled):
        ts.run_stage(ctx, deps(stub))
    assert not transcripts(engine, run_id) and run_row(engine, run_id)["stage"] == "TRANSCRIBING"
    assert stub.events[-1] == ("close", False)                            # a healthy engine is closed


def test_a_fence_lost_during_the_work_writes_no_row(env):
    settings, engine, _ = env
    run_id, ctx, audio = staged(env)
    stub = speaking(before_main=lambda: JobQueue(engine).cancel(ctx.lease.job_id, reason="cancelled in a test"))
    out = ts.run_stage(ctx, deps(stub))
    assert "skipped" in out and not transcripts(engine, run_id)
    assert list(file_of(env, audio).parent.glob("*.json"))               # an orphan file only, for the G4 sweep


def test_a_replay_after_the_commit_changes_nothing(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(speaking()))
    assert "skipped" in ts.run_stage(ctx, deps(None))                     # the run moved on: begin refuses
    assert len(jobs_of(engine, run_id, "s1.select")) == 1 and len(transcripts(engine, run_id)) == 1


def test_no_ai_call_and_no_money_or_quota_row_is_written(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env)
    ts.run_stage(ctx, deps(speaking()))
    with engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM ai_calls")).scalar() == 0
        assert c.execute(text("SELECT COUNT(*) FROM quota_ledger")).scalar() == 0


# -- the GPU path: admission, fallback, taint -------------------------------------------------------------------------------


def test_a_gpu_run_is_admitted_loaded_once_and_closed_before_the_lock_is_released(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    stub, specs = speaking(), []
    out = ts.run_stage(ctx, deps(stub, hold=gpu(stub.events, free=5600), specs=specs))
    assert out["profile"] == "GPU_TURBO_FP16"
    names = [e[0] for e in stub.events]
    assert names.index("vad") < names.index("acquire") < names.index("load") < names.index("close") \
        < names.index("release")                                          # VAD before the lock; VRAM freed inside it
    assert stub.loads == 1 and (specs[0].device, specs[0].compute_type) == ("GPU", "float16")
    (row,) = transcripts(engine, run_id)
    assert row["producer"]["diagnostics"]["vram"] == {"free_before_mb": 5600, "est_mb": 2560, "margin_mb": 512}
    assert row["producer_key"] == expected_key(env, run_id, "GPU_TURBO_FP16")


@pytest.mark.parametrize("code,free", [("BUSY", 5600), ("ACQUIRED", None)])
def test_a_busy_gpu_or_an_unknown_vram_figure_defers_without_a_model(env, code, free):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    stub = speaking()
    with pytest.raises(ResourceUnavailable) as deferred:
        ts.run_stage(ctx, deps(stub, hold=gpu(stub.events, code=code, free=free)))
    assert deferred.value.code == ("GPU_BUSY" if code == "BUSY" else "VRAM_UNKNOWN")   # the admission's reason
    assert stub.loads == 0 and run_row(engine, run_id)["retry_generation"] == 0


@pytest.mark.parametrize("free,target,device,est", [(2000, "GPU_SMALL_FP16", "GPU", 1024),
                                                    (1000, "CPU_SMALL_INT8", "CPU", None)])
def test_low_vram_repins_down_the_chain_without_loading_a_model(env, free, target, device, est):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    stub = speaking()
    out = ts.run_stage(ctx, deps(stub, hold=gpu(stub.events, code="VRAM_LOW", free=free)))
    assert (out["reason"], out["profile"]) == ("GPU_VRAM_LOW", target) and stub.loads == 0
    run = run_row(engine, run_id)
    new = [j for j in jobs_of(engine, run_id, "s1.transcribe") if j["id"] == out["redirected"]][0]
    assert (new["resource_class"], new["est_vram_mb"], new["idempotency_key"]) == (device, est,
                                                                                   stages.TRANSCRIBE.key(run_id, 1))
    assert run["config_snapshot"]["asr"]["profile"] == target
    assert run["config_snapshot"]["asr"]["requested"]["profile"] == "GPU_TURBO_FP16"
    verify_append_only(GPU_SNAPSHOT, run["config_snapshot"])


@pytest.mark.parametrize("error,target,reason", [
    (be.GpuUnusable("the engine failed on the GPU (RuntimeError)"), "CPU_SMALL_INT8", "GPU_UNUSABLE"),
    (be.OutOfMemory("out of memory (MemoryError)"), "GPU_SMALL_FP16", "GPU_OOM"),
])
@pytest.mark.parametrize("where", ["load", "main"])
def test_a_gpu_engine_failure_repins_at_once_and_never_calls_the_gpu_again(env, error, target, reason, where):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    stub = speaking(poison=True, **({"load_error": error} if where == "load" else {"main_error": error}))
    out = ts.run_stage(ctx, deps(stub, hold=gpu(stub.events)))
    assert (out["reason"], out["profile"]) == (reason, target)
    names = [e[0] for e in stub.events]
    assert names.count("load") == 1 and "span" not in names                # one GPU execution, nothing after it
    assert stub.events[names.index("close")] == ("close", True)            # a poisoned engine is never torn down
    assert not transcripts(engine, run_id)


def test_a_gpu_runtime_that_cannot_be_prepared_repins_to_the_cpu_before_the_lock(env):
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    out = ts.run_stage(ctx, deps(open_error=be.GpuUnusable("CUBLAS_MISSING: absent"), hold=unexpected_gpu))
    assert (out["reason"], out["profile"]) == ("GPU_UNUSABLE", "CPU_SMALL_INT8")


@pytest.mark.parametrize("outcome,reason", [("stalled", "GPU_ATTEMPT_STALLED"), ("lost", "GPU_ATTEMPT_LOST")])
def test_a_stalled_or_lost_gpu_attempt_is_retried_on_the_cpu_without_touching_the_gpu(env, outcome, reason):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    again = next_attempt(env, ctx, outcome)
    out = ts.run_stage(again, deps(None, hold=unexpected_gpu))              # no engine, no GPU lock
    assert (out["reason"], out["profile"]) == (reason, "CPU_SMALL_INT8")
    assert run_row(engine, run_id)["config_snapshot"]["asr"]["device"] == "CPU"


@pytest.mark.parametrize("outcome", ["stopped", "disk", "deferred"])
def test_a_stop_a_deferral_or_a_known_non_gpu_retry_keeps_the_gpu(env, outcome):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    again = next_attempt(env, ctx, outcome)
    stub = speaking()
    out = ts.run_stage(again, deps(stub, hold=gpu(stub.events)))
    assert out["profile"] == "GPU_TURBO_FP16" and stub.loads == 1
    assert ("acquire",) in stub.events


def test_a_stalled_cpu_attempt_simply_runs_again_on_the_cpu(env):
    run_id, ctx, _ = staged(env)
    again = next_attempt(env, ctx, "stalled")
    out = ts.run_stage(again, deps(speaking()))
    assert out["profile"] == "CPU_SMALL_INT8" and "next_job_id" in out


def test_the_redirect_limit_ends_a_re_pin_loop(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, GPU_SNAPSHOT)
    entries = [{"seq": n, "kind": "STAGE_REDIRECT", "reason": "TEST"} for n in (1, 2, 3)]
    snapshot = {**GPU_SNAPSHOT, "asr": {**GPU_SNAPSHOT["asr"], "history": entries}}
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(config_snapshot=snapshot))
    stub = speaking()
    out = ts.run_stage(ctx, deps(stub, hold=gpu(stub.events, code="VRAM_LOW", free=2000)))
    assert out["outcome"] == "REDIRECT_LIMIT" and run_row(engine, run_id)["outcome_code"] == "REDIRECT_LIMIT"


def test_the_small_gpu_profile_runs_after_a_vram_re_pin(env):
    settings, engine, _ = env
    run_id, ctx, _ = staged(env, {**GPU_SNAPSHOT, "asr": SMALL_GPU_PIN})
    stub = speaking()
    out = ts.run_stage(ctx, deps(stub, hold=gpu(stub.events, free=1600)))   # 1024 + 512 fits
    assert out["profile"] == "GPU_SMALL_FP16"
    with engine.connect() as c:
        job = c.execute(select(Job.__table__).where(Job.id == ctx.lease.job_id)).mappings().one()
    assert job["est_vram_mb"] == 1024
