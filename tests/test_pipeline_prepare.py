"""S1.1c: the s1.prepare stage, the fenced serial transition, N3 reconciliation and deferred activation.

Media fixtures are generated with the Factory's FFmpeg (located like production does); tests that need
it are skipped with a reason when it is absent. Stage contract, fencing, N3 and activation tests need no
FFmpeg.
"""

from __future__ import annotations

import ast
import os
import hashlib
import json
import shutil
import sys
import wave
from fractions import Fraction
from pathlib import Path

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select, text, update

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import current_identity
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.models import Account, Artifact, Job, PipelineRun
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import prepare as prep
from factory.backend.pipeline import stages, transition
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services.config_service import seed_from_files
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import load_handlers

ROOT = Path(__file__).resolve().parent.parent
COMPLETE_SNAPSHOT = {"schema": 2, "ranking_mode": "DETERMINISTIC", "framing_policy": "FIT_BLUR", "language": None,
                     "asr": {"device": "CPU", "model": "small", "compute_type": "int8"}}


# -- fixtures ------------------------------------------------------------------------------------------


def media_settings(migrated):
    """Test settings without the production free-disk reserve (25 GB by default).

    The fixtures are a few seconds of media; whether the host has 10 GB or 300 GB free must not decide the
    test. The size check for the prepared audio itself stays real; DiskFull is tested by patching
    ``_disk_low`` explicitly.
    """
    return migrated.model_copy(update={"disk_warning_gb": 0.0, "disk_critical_gb": 0.0})


@pytest.fixture
def env(migrated):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with engine.connect() as c:
        account_id = c.execute(select(Account.id).where(Account.slug == "gaming")).scalar_one()
    yield media_settings(migrated), engine, account_id
    engine.dispose()


def no_ffmpeg() -> None:
    """Skip a media test where FFmpeg is absent, except where it is required (CI sets FACTORY_REQUIRE_FFMPEG=1)."""
    if os.environ.get("FACTORY_REQUIRE_FFMPEG") == "1":
        pytest.fail("FFmpeg / ffprobe are required here (FACTORY_REQUIRE_FFMPEG=1) but were not found")
    pytest.skip("FFmpeg / ffprobe not available on this machine")


def tools_or_skip(settings) -> ff.FFmpegTools:
    tools = ff.locate(settings.ffmpeg_candidates())
    if tools is None or tools.ffprobe is None:
        no_ffmpeg()
    return tools


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    """Generated media (owned test data only): a scene cut, a 1 s audio delay, rotation, SAR, VFR, no audio."""
    from factory.backend.settings import Settings

    tools = ff.locate(Settings().ffmpeg_candidates())
    if tools is None or tools.ffprobe is None:
        no_ffmpeg()
    d = tmp_path_factory.mktemp("media")
    base = ["-hide_banner", "-loglevel", "error", "-y"]
    two_scenes = ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2",
                  "-f", "lavfi", "-i", "smptebars=size=320x240:rate=25:duration=2"]
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=4:sample_rate=44100"]
    enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    concat = ["-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a"]
    jobs = {
        "plain.mp4": [*two_scenes, *tone, *concat, *enc],
        "delay.mp4": [*two_scenes, "-itsoffset", "1", "-f", "lavfi", "-i",
                      "sine=frequency=440:duration=3:sample_rate=44100", *concat, *enc],
        "sar.mp4": [*two_scenes, *tone, "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0,setsar=4/3[v]",
                    "-map", "[v]", "-map", "2:a", *enc],
        "vfr.mp4": [*two_scenes, *tone, "-filter_complex",
                    "[0:v][1:v]concat=n=2:v=1:a=0,select='not(mod(n\\,3))+lt(n\\,10)'[v]", "-map", "[v]",
                    "-map", "2:a", "-fps_mode", "vfr", *enc],
        "silent.mp4": ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2", "-c:v", "libx264",
                       "-pix_fmt", "yuv420p"],
    }
    for name, args in jobs.items():
        result = ff.run(tools.ffmpeg, [*base, *args, str(d / name)], timeout=120)
        assert result.ok, (name, result.stderr)
    result = ff.run(tools.ffmpeg, [*base, "-display_rotation", "90", "-i", str(d / "plain.mp4"), "-c", "copy",
                                   str(d / "rotated.mp4")], timeout=60)
    if not result.ok:                     # FFmpeg before 7.0 (e.g. Ubuntu's 6.1): the rotate tag writes the matrix
        result = ff.run(tools.ffmpeg, [*base, "-i", str(d / "plain.mp4"), "-c", "copy", "-metadata:s:v:0", "rotate=90",
                                       str(d / "rotated.mp4")], timeout=60)
    assert result.ok, result.stderr
    # A 6 s tone with 2-4 s of audio removed but its timestamps kept (dropped audio frames in a recording).
    # FFmpeg 8.0.1's aselect lacks its activate callback (fixed in 8.0.2). Select the same frames by
    # metadata instead: no silence insertion or timestamp rewriting, including on affected builds.
    result = ff.run(tools.ffmpeg, [*base, "-f", "lavfi", "-i", "sine=frequency=440:duration=6:sample_rate=44100",
                                   "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=6",
                                   "-af", "ametadata=mode=add:key=gap_fixture_keep:value=1:enable='not(between(t,2,4))',"
                                          "ametadata=mode=select:key=gap_fixture_keep", "-map", "1:v", "-map", "0:a",
                                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(d / "gap.mkv")],
                    timeout=60)
    assert result.ok, result.stderr
    probe = ff.run(tools.ffprobe, ["-v", "error", "-select_streams", "a:0", "-show_packets", "-show_streams",
                                   "-show_entries", "packet=pts,duration:stream=time_base", "-of", "json",
                                   str(d / "gap.mkv")], timeout=30)
    assert probe.ok, probe.stderr
    audio = json.loads(probe.stdout)
    time_base = Fraction(audio["streams"][0]["time_base"])
    packets = [(int(p["pts"]) * time_base, int(p["duration"]) * time_base) for p in audio["packets"]]
    assert packets and all(duration > 0 for _, duration in packets), "gap fixture needs timed audio packets"
    assert all(b > a for (a, _), (b, _) in zip(packets, packets[1:])), "gap fixture PTS must increase"
    gaps = [(a + duration, b) for (a, duration), (b, _) in zip(packets, packets[1:])
            if b - a - duration > Fraction(1, 10)]
    assert len(gaps) == 1, f"gap fixture must contain one timestamp discontinuity, got {gaps}"
    start, end = gaps[0]
    # Allow source-frame quantization; the measured output window must have no input packets at all.
    assert abs(start - 2) < Fraction(1, 20) and abs(end - 4) < Fraction(1, 20), gaps
    assert all(pts + duration <= Fraction(23, 10) or pts >= Fraction(37, 10) for pts, duration in packets), \
        "gap fixture has audio packets inside the 2.3-3.7 s measurement window"
    assert abs(packets[0][0]) < Fraction(1, 20) and abs(sum(packets[-1]) - 6) < Fraction(1, 20)
    (d / "broken.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40)
    return d


def make_run(settings, engine, account_id, media_file: Path | None, *, snapshot=None, generation=0):
    """Test-only fixture: a SOURCE_LOCAL artifact, a run pointing at an s1.prepare job (not via finalize)."""
    paths = MediaPaths(settings.media_dir)
    source_id, run_id = new_ulid(), new_ulid()
    rel = f"src/{source_id}.mp4"
    dst = paths.resolve_rel(account_id, rel)
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = media_file.read_bytes() if media_file else f"not media {source_id}".encode()   # unique per source
    dst.write_bytes(data)
    now = utcnow()
    with write_transaction(engine) as c:
        c.execute(Artifact.__table__.insert().values(
            id=source_id, account_id=account_id, artifact_class="SOURCE_LOCAL", state="COMPLETE",
            producer_key=f"upload:{source_id}", rel_path=rel, sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data), producer={"tool": "upload"}, retention_class="KEEP_WITH_RUN", rights_class="OWN",
            rights_basis="mine", rights_attested_by="ui", rights_attested_at=now, rights_version=1,
            created_at=now, updated_at=now, version=1))
        c.execute(PipelineRun.__table__.insert().values(
            id=run_id, account_id=account_id, producer="CLIPPING", template="LONG_VIDEO_TO_SHORTS", title="t",
            state="QUEUED", rights_class_snapshot="OWN", rights_version_snapshot=1, source_artifact_id=source_id,
            source_upload_id=source_id, config_snapshot=COMPLETE_SNAPSHOT if snapshot is None else snapshot,
            requested_candidates=5, paid_ai_opt_in=False, retry_generation=generation, stage_timings={},
            client_request_id=new_ulid(), client_request_sha256="0" * 64, created_by="ui", created_at=now,
            updated_at=now, version=1))
        job = enqueue_in(c, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU,
                                    payload={"run_id": run_id, "account_id": account_id, "generation": generation},
                                    idempotency_key=stages.PREPARE.key(run_id, generation), pipeline_id=run_id,
                                    account_id=account_id))
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(current_job_id=job.job_id))
    return run_id, source_id, job.job_id


def leased_ctx(settings, engine) -> JobContext:
    queue = JobQueue(engine)
    lease = queue.lease("W" * 26, ResourceClass.CPU)
    assert lease is not None
    queue.start(lease)
    return JobContext(lease, settings, engine, "W" * 26, current_identity())


def run_row(engine, run_id) -> dict:
    with engine.connect() as c:
        return dict(c.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one())


def jobs_of(engine, run_id, stage=None) -> list[dict]:
    with engine.connect() as c:
        q = select(Job.__table__).where(Job.pipeline_id == run_id)
        if stage:
            q = q.where(Job.stage == stage)
        return [dict(r) for r in c.execute(q).mappings()]


def artifacts_of(engine, run_id) -> list[dict]:
    with engine.connect() as c:
        return [dict(r) for r in c.execute(select(Artifact.__table__).where(Artifact.pipeline_run_id == run_id)).mappings()]


def prepared(settings, engine, account_id, media_file, **kw):
    tools_or_skip(settings)
    run_id, source_id, job_id = make_run(settings, engine, account_id, media_file, **kw)
    ctx = leased_ctx(settings, engine)
    return run_id, source_id, job_id, ctx, prep.prepare(ctx)


# -- 1-4. stage contract and import safety ------------------------------------------------------------


def test_the_deterministic_chain_is_declared_in_order():
    assert stages.ENTRY is stages.PREPARE
    assert stages.PREPARE.job_stage == "s1.prepare" and stages.PREPARE.resource_class is ResourceClass.CPU
    assert stages.PREPARE.run_stage == "PREPARING" and stages.PREPARE.next_stage == "s1.transcribe"
    assert stages.TRANSCRIBE.run_stage == "TRANSCRIBING" and stages.TRANSCRIBE.resource_class is None   # pinned
    assert stages.PREPARE.key("R" * 26, 0) == "s1:prepare:" + "R" * 26 + ":g0"
    assert stages.TRANSCRIBE.key("R" * 26, 3) == "s1:transcribe:" + "R" * 26 + ":g3"
    chain, current = [], stages.ENTRY
    while current is not None:
        chain.append(current.job_stage)
        nxt = current.next_stage or current.fan_out
        current = stages.stage(nxt) if nxt else None
    assert chain == ["s1.prepare", "s1.transcribe", "s1.select", "s1.rank", "s1.preview", "s1.quality"]   # S1.5
    assert "s1.rank_ai" not in stages.BY_JOB_STAGE                         # paid path never on this chain
    for definition in stages.DETERMINISTIC_CHAIN:
        assert len(definition.key("Z" * 26, 999)) <= 64


def test_transcription_runs_on_the_device_pinned_in_the_run():
    assert stages.run_resource_class(stages.TRANSCRIBE, {"asr": {"device": "GPU"}}) is ResourceClass.GPU
    assert stages.run_resource_class(stages.TRANSCRIBE, {"asr": {"device": "CPU"}}) is ResourceClass.CPU
    with pytest.raises(ValueError):
        stages.run_resource_class(stages.TRANSCRIBE, {"schema": 1})
    assert stages.run_resource_class(stages.PREPARE, {}) is ResourceClass.CPU


def test_implemented_handlers_only_enqueue_declared_stages(env):
    handlers = load_handlers()
    implemented = [stages.BY_JOB_STAGE[name] for name in handlers if name.startswith("s1.")]
    assert sorted(d.job_stage for d in implemented) == ["s1.prepare", "s1.preview", "s1.quality", "s1.rank",
                                                     "s1.select", "s1.transcribe"]  # S1.5
    for definition in implemented:
        for successor in (definition.next_stage, definition.fan_out):
            if successor is not None:
                assert successor in stages.BY_JOB_STAGE
    settings, engine, account_id = env
    bogus = stages.StageDef("s1.prepare", "s1:prepare:{owner}:g{gen}", "PREPARING", ResourceClass.CPU,
                            next_stage="s1.not_declared")
    with pytest.raises(ValueError, match="not a declared S1 stage"):
        transition.advance(engine, run_id="R" * 26, job_id="J" * 26, token="T" * 26, definition=bogus, artifacts=[])


HEAVY = ("faster_whisper", "ctranslate2", "onnxruntime", "av", "nvidia", "torch")


def test_worker_handlers_import_without_the_asr_runtime():
    load_handlers()
    assert not [m for m in HEAVY if m in sys.modules]
    for path in (ROOT / "factory" / "backend" / "pipeline").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:                                             # module level only
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not [n for n in names if n.split(".")[0] in HEAVY], (path.name, names)


# -- 5, 11, 16, 22. a valid source --------------------------------------------------------------------


def test_prepare_produces_media_info_asr_audio_and_scenes_and_enqueues_transcribe(env, media):
    settings, engine, account_id = env
    run_id, source_id, job_id, ctx, result = prepared(settings, engine, account_id, media / "plain.mp4")
    assert result["next_job_id"] and result["scenes_method"] == "scdet"
    run = run_row(engine, run_id)
    assert run["state"] == "RUNNING" and run["stage"] == "TRANSCRIBING"
    assert run["current_job_id"] == result["next_job_id"] and "prepare_s" in run["stage_timings"]
    [transcribe] = jobs_of(engine, run_id, "s1.transcribe")
    assert transcribe["id"] == run["current_job_id"] and transcribe["state"] == "QUEUED"
    assert transcribe["idempotency_key"] == f"s1:transcribe:{run_id}:g0"
    assert transcribe["resource_class"] == "CPU"                           # pinned in the run's snapshot
    assert transcribe["payload"] == {"run_id": run_id, "account_id": account_id, "generation": 0}
    assert transcribe["account_id"] == account_id and transcribe["pipeline_id"] == run_id

    with engine.connect() as c:
        info = c.execute(select(Artifact.media_info).where(Artifact.id == source_id)).scalar_one()
    assert info["duration_us"] == 4_000_000 and info["source_origin_us"] == 0
    assert info["effective_width"] == 320 and info["effective_height"] == 240 and info["rotation"] == 0
    video = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    for field in ("time_base", "start_time_us", "sample_aspect_ratio", "display_aspect_ratio", "r_frame_rate",
                  "avg_frame_rate", "vfr_suspected"):
        assert field in video

    arts = {a["artifact_class"]: a for a in artifacts_of(engine, run_id)}
    assert set(arts) == {"ASR_AUDIO", "SCENES"}
    paths = MediaPaths(settings.media_dir)
    wav = paths.resolve_rel(account_id, arts["ASR_AUDIO"]["rel_path"])
    assert arts["ASR_AUDIO"]["rel_path"] == f"runs/{run_id}/{arts['ASR_AUDIO']['id']}.wav"
    with wave.open(str(wav), "rb") as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        assert abs(w.getnframes() / 16000 - 4.0) < 0.1
    assert arts["ASR_AUDIO"]["retention_class"] == "CACHE" and arts["ASR_AUDIO"]["state"] == "COMPLETE"
    assert arts["ASR_AUDIO"]["sha256"] == hashlib.sha256(wav.read_bytes()).hexdigest()
    assert arts["ASR_AUDIO"]["derived_from_id"] == source_id and arts["ASR_AUDIO"]["time_domain"] == "SOURCE"
    scenes = json.loads(paths.resolve_rel(account_id, arts["SCENES"]["rel_path"]).read_text(encoding="utf-8"))
    assert scenes["time_domain"] == "SOURCE" and scenes["method"] == "scdet"
    assert any(abs(t - 2_000_000) < 100_000 for t in scenes["boundaries_us"])        # the cut at 2 s
    assert not (settings.temp_dir / job_id / ctx.lease.token[:8]).exists()            # attempt dir removed


# -- 6-10. source and media failures are fenced FAILED outcomes ---------------------------------------


@pytest.mark.parametrize("damage,code", [("missing", "SOURCE_MISSING"), ("size", "SOURCE_CORRUPTED"),
                                         ("content", "SOURCE_CORRUPTED")])
def test_a_damaged_source_fails_the_run(env, media, damage, code):
    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, source_id, _job = make_run(settings, engine, account_id, media / "plain.mp4")
    with engine.connect() as c:
        rel = c.execute(select(Artifact.rel_path).where(Artifact.id == source_id)).scalar_one()
    src = MediaPaths(settings.media_dir).resolve_rel(account_id, rel)
    if damage == "missing":
        src.unlink()
    elif damage == "size":
        src.write_bytes(src.read_bytes() + b"x")
    else:
        data = bytearray(src.read_bytes())
        data[-1] ^= 0xFF
        src.write_bytes(bytes(data))
    result = prep.prepare(leased_ctx(settings, engine))
    assert result == {"run_id": run_id, "outcome": code}
    run = run_row(engine, run_id)
    assert run["state"] == "FAILED" and run["outcome_code"] == code
    assert jobs_of(engine, run_id, "s1.transcribe") == [] and artifacts_of(engine, run_id) == []


@pytest.mark.parametrize("name,code", [("broken.mp4", "MEDIA_CORRUPTED"), ("silent.mp4", "MEDIA_UNSUPPORTED")])
def test_unusable_media_fails_the_run(env, media, name, code):
    settings, engine, account_id = env
    run_id, _s, _j, _ctx, result = prepared(settings, engine, account_id, media / name)
    assert result["outcome"] == code
    assert run_row(engine, run_id)["outcome_code"] == code and artifacts_of(engine, run_id) == []


def test_a_pre_activation_run_without_a_pinned_device_is_refused(env, media):
    settings, engine, account_id = env
    snapshot = {"schema": 1, "ranking_mode": "DETERMINISTIC", "framing_policy": "FIT_BLUR", "language": None}
    run_id, _s, _j, _ctx, result = prepared(settings, engine, account_id, media / "plain.mp4", snapshot=snapshot)
    assert result["outcome"] == "RUN_CONFIG_INVALID" and run_row(engine, run_id)["state"] == "FAILED"


# -- 12-15. rotation, SAR, audio offset, VFR -----------------------------------------------------------


def _info(engine, source_id):
    with engine.connect() as c:
        return c.execute(select(Artifact.media_info).where(Artifact.id == source_id)).scalar_one()


def test_rotation_swaps_the_effective_dimensions(env, media):
    settings, engine, account_id = env
    _r, source_id, _j, _ctx, result = prepared(settings, engine, account_id, media / "rotated.mp4")
    info = _info(engine, source_id)
    assert result.get("next_job_id") and info["rotation"] in (90, 270)
    assert (info["effective_width"], info["effective_height"]) == (240, 320)


def test_a_non_square_sar_stretches_the_effective_width(env, media):
    settings, engine, account_id = env
    _r, source_id, _j, _ctx, _res = prepared(settings, engine, account_id, media / "sar.mp4")
    info = _info(engine, source_id)
    video = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    assert video["sample_aspect_ratio"] == "4:3"
    assert (info["effective_width"], info["effective_height"]) == (427, 240)


def test_delayed_audio_is_aligned_to_source_zero(env, media):
    settings, engine, account_id = env
    run_id, source_id, _j, _ctx, _res = prepared(settings, engine, account_id, media / "delay.mp4")
    info = _info(engine, source_id)
    assert 900_000 < info["audio_offset_us"] < 1_050_000
    [wav_row] = [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "ASR_AUDIO"]
    import array

    with wave.open(str(MediaPaths(settings.media_dir).resolve_rel(account_id, wav_row["rel_path"])), "rb") as w:
        samples = array.array("h", w.readframes(w.getnframes()))
    first_sound = next(i for i, s in enumerate(samples) if abs(s) > 200) / 16000
    assert 0.9 < first_sound < 1.1                                      # silence until SOURCE 1 s
    assert abs(len(samples) / 16000 - 4.0) < 0.1


def test_variable_frame_rate_is_recorded_as_informational(env, media):
    settings, engine, account_id = env
    _r, source_id, _j, _ctx, result = prepared(settings, engine, account_id, media / "vfr.mp4")
    info = _info(engine, source_id)
    assert result.get("next_job_id") and info["vfr_suspected"] is True


# -- 17/18. outputs only become COMPLETE in the commit; a valid earlier output is reused ----------------


def test_outputs_are_not_complete_before_the_commit(env, media, monkeypatch):
    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")

    def boom(*_a, **_k):
        raise RuntimeError("crash just before the commit")

    monkeypatch.setattr(transition, "advance", boom)
    with pytest.raises(RuntimeError):
        prep.prepare(leased_ctx(settings, engine))
    assert artifacts_of(engine, run_id) == [] and jobs_of(engine, run_id, "s1.transcribe") == []
    assert run_row(engine, run_id)["stage"] == "PREPARING"


def test_a_valid_earlier_output_is_reused_and_a_lost_one_regenerated(env, media):
    settings, engine, account_id = env
    run_id, _s, job_id, ctx, first = prepared(settings, engine, account_id, media / "plain.mp4")
    # Simulate a retry of the same stage: the run back on a fresh prepare job of a new generation.
    paths = MediaPaths(settings.media_dir)
    arts = {a["artifact_class"]: a for a in artifacts_of(engine, run_id)}
    paths.resolve_rel(account_id, arts["SCENES"]["rel_path"]).unlink()          # lost file (plan G2)
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(retry_generation=1))
        job = enqueue_in(c, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU,
                                    payload={"run_id": run_id}, idempotency_key=stages.PREPARE.key(run_id, 1),
                                    pipeline_id=run_id, account_id=account_id))
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(current_job_id=job.job_id))
    c2 = JobQueue(engine)
    lease = None
    while lease is None or lease.job_id != job.job_id:                          # skip the queued transcribe
        lease = c2.lease("V" * 26, ResourceClass.CPU)
        if lease and lease.job_id != job.job_id:
            c2.defer(lease, 3600, reason="test")
    c2.start(lease)
    second = prep.prepare(JobContext(lease, settings, engine, "V" * 26, current_identity()))
    assert second["reused"] == ["ASR_AUDIO"] and second["asr_audio"] == first["asr_audio"]
    states = sorted((a["artifact_class"], a["state"]) for a in artifacts_of(engine, run_id))
    assert states == [("ASR_AUDIO", "COMPLETE"), ("SCENES", "COMPLETE"), ("SCENES", "FAILED")]
    assert len(jobs_of(engine, run_id, "s1.transcribe")) == 2                 # g0 and g1


# -- 19-24. the fenced serial transition (no FFmpeg needed) -------------------------------------------


@pytest.fixture
def owned(env):
    """A run owned by a leased, started s1.prepare job (no media work)."""
    settings, engine, account_id = env
    run_id, _source, job_id = make_run(settings, engine, account_id, None)
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.job_id == job_id
    assert transition.begin(engine, run_id=run_id, job_id=job_id, token=ctx.lease.token,
                            definition=stages.PREPARE) is not None
    return settings, engine, account_id, run_id, job_id, ctx.lease.token


def test_begin_and_advance_refuse_a_wrong_job_a_stale_token_and_a_closed_run(owned):
    settings, engine, account_id, run_id, job_id, token = owned
    kw = dict(engine=engine, run_id=run_id, definition=stages.PREPARE, artifacts=[])
    assert transition.advance(job_id="X" * 26, token=token, **kw) is None              # not the current job
    assert transition.advance(job_id=job_id, token="Y" * 26, **kw) is None             # stale lease token
    assert transition.begin(engine, run_id=run_id, job_id=job_id, token="Y" * 26,
                            definition=stages.PREPARE) is None
    with engine.begin() as c:                                                          # reclaimed: not held
        c.execute(text("UPDATE jobs SET state = 'RETRY_SCHEDULED', lease_token = NULL WHERE id = :j"), {"j": job_id})
    assert transition.advance(job_id=job_id, token=token, **kw) is None
    assert jobs_of(engine, run_id, "s1.transcribe") == [] and run_row(engine, run_id)["current_job_id"] == job_id


def test_a_closed_run_cannot_be_begun_or_advanced(owned):
    settings, engine, account_id, run_id, job_id, token = owned
    with engine.begin() as c:
        c.execute(text("UPDATE pipeline_runs SET state = 'CANCELLED' WHERE id = :r"), {"r": run_id})
    assert transition.begin(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE) is None
    assert transition.advance(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE,
                              artifacts=[]) is None
    assert transition.fail(engine, run_id=run_id, job_id=job_id, token=token, code="X") is False
    assert run_row(engine, run_id)["state"] == "CANCELLED"


def test_advance_creates_exactly_one_next_job_and_moves_current_job_id(owned):
    settings, engine, account_id, run_id, job_id, token = owned
    next_id = transition.advance(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE,
                                 artifacts=[], timings={"prepare_s": 1.0})
    run = run_row(engine, run_id)
    assert run["current_job_id"] == next_id and run["stage"] == "TRANSCRIBING" and run["state"] == "RUNNING"
    assert [j["id"] for j in jobs_of(engine, run_id, "s1.transcribe")] == [next_id]
    # A retry of the same attempt after the commit (died before queue.complete) writes nothing more.
    assert transition.begin(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE) is None
    assert transition.advance(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE,
                              artifacts=[]) is None
    assert len(jobs_of(engine, run_id, "s1.transcribe")) == 1 and run_row(engine, run_id)["current_job_id"] == next_id


def test_a_failure_inside_the_commit_rolls_back_outputs_job_and_pointer(owned):
    settings, engine, account_id, run_id, job_id, token = owned
    art_id = new_ulid()
    now = utcnow()
    row = {"id": art_id, "account_id": account_id, "pipeline_run_id": run_id, "artifact_class": "SCENES",
           "state": "COMPLETE", "producer_key": "k", "rel_path": f"runs/{run_id}/{art_id}.json", "sha256": "0" * 64,
           "size_bytes": 1, "producer": {}, "retention_class": "KEEP_WITH_RUN", "created_at": now, "updated_at": now,
           "version": 1}

    def boom(_conn):
        raise RuntimeError("injected")

    with pytest.raises(RuntimeError):
        transition.advance(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE,
                           artifacts=[row], also=boom)
    assert artifacts_of(engine, run_id) == [] and jobs_of(engine, run_id, "s1.transcribe") == []
    assert run_row(engine, run_id)["current_job_id"] == job_id and run_row(engine, run_id)["stage"] == "PREPARING"


def test_an_existing_next_key_in_the_same_generation_is_a_conflict_not_a_reuse(owned):
    settings, engine, account_id, run_id, job_id, token = owned
    with write_transaction(engine) as c:
        enqueue_in(c, JobSpec(stage="s1.transcribe", resource_class=ResourceClass.CPU, payload={},
                              idempotency_key=stages.TRANSCRIBE.key(run_id, 0)))
    with pytest.raises(transition.StageConflict):
        transition.advance(engine, run_id=run_id, job_id=job_id, token=token, definition=stages.PREPARE,
                           artifacts=[])
    assert run_row(engine, run_id)["current_job_id"] == job_id


def test_a_replayed_prepare_attempt_after_the_commit_creates_no_second_job(env, media):
    settings, engine, account_id = env
    run_id, _s, _j, ctx, first = prepared(settings, engine, account_id, media / "plain.mp4")
    again = prep.prepare(ctx)                                                     # same lease, after the commit
    assert again == {"skipped": "this attempt does not own the run"}
    assert len(jobs_of(engine, run_id, "s1.transcribe")) == 1
    assert run_row(engine, run_id)["current_job_id"] == first["next_job_id"]


# -- 25-31. N3 reconciliation (plan §15 + N3) ----------------------------------------------------------


@pytest.mark.parametrize("job_state,code", [("FAILED", "STAGE_FAILED"), ("DEAD_LETTER", "STAGE_DEAD_LETTER"),
                                            ("CANCELLED", "STAGE_CANCELLED"), ("COMPLETED", "STAGE_LOST")])
@pytest.mark.parametrize("run_state", ["QUEUED", "RUNNING"])
def test_a_run_behind_a_dead_current_job_is_closed(env, job_state, code, run_state):
    settings, engine, account_id = env
    run_id, _s, job_id = make_run(settings, engine, account_id, None)
    with engine.begin() as c:
        c.execute(text("UPDATE pipeline_runs SET state = :s WHERE id = :r"), {"s": run_state, "r": run_id})
        c.execute(text("UPDATE jobs SET state = :s WHERE id = :j"), {"s": job_state, "j": job_id})
    assert transition.reconcile_serial(engine) == [(run_id, code)]
    run = run_row(engine, run_id)
    assert run["state"] == "FAILED" and run["outcome_code"] == code and run["finished_at"] is not None
    assert transition.reconcile_serial(engine) == []                              # idempotent
    assert run_row(engine, run_id)["outcome_code"] == code


def test_reconciliation_never_touches_a_run_that_moved_on_or_a_live_job(env):
    settings, engine, account_id = env
    moved, _s1, old_job = make_run(settings, engine, account_id, None)
    live, _s2, live_job = make_run(settings, engine, account_id, None)
    done, _s3, done_job = make_run(settings, engine, account_id, None)
    with write_transaction(engine) as c:
        newer = enqueue_in(c, JobSpec(stage="s1.transcribe", resource_class=ResourceClass.CPU, payload={},
                                      idempotency_key=stages.TRANSCRIBE.key(moved, 0))).job_id
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == moved).values(current_job_id=newer,
                                                                                      state="RUNNING"))
    with engine.begin() as c:
        c.execute(text("UPDATE jobs SET state = 'FAILED' WHERE id = :j"), {"j": old_job})      # stale job died
        c.execute(text("UPDATE jobs SET state = 'RUNNING' WHERE id = :j"), {"j": live_job})    # still working
        c.execute(text("UPDATE pipeline_runs SET state = 'COMPLETED' WHERE id = :r"), {"r": done})
        c.execute(text("UPDATE jobs SET state = 'FAILED' WHERE id = :j"), {"j": done_job})
    assert transition.reconcile_serial(engine) == []
    assert run_row(engine, moved)["state"] == "RUNNING" and run_row(engine, moved)["current_job_id"] == newer
    assert run_row(engine, live)["state"] == "QUEUED" and run_row(engine, done)["state"] == "COMPLETED"


def test_a_failed_handler_job_then_reconciliation_closes_the_run(env, media, monkeypatch):
    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")
    queue = JobQueue(engine)
    ctx = leased_ctx(settings, engine)
    monkeypatch.setattr(prep, "_prepare", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("bug")))
    with pytest.raises(RuntimeError):
        prep.prepare(ctx)
    from factory.backend.jobs.states import ErrorClass

    queue.fail(ctx.lease, "bug", error_class=ErrorClass.PERMANENT)               # what the runner does
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_FAILED")]


# -- 32-35. deferred activation ---------------------------------------------------------------------


def test_finalize_enqueues_prepare_with_complete_snapshot(migrated, tmp_path):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    from tests.activation_helpers import activation_settings
    settings = activation_settings(migrated, tmp_path / "activation").model_copy(
        update={"disk_warning_gb": 0.0, "disk_critical_gb": 0.0})
    ui = {"X-Factory-Request": "1"}
    data = b"bytes" * 1000
    with TestClient(create_app(settings, ui_dir=tmp_path / "no-ui")) as client:
        upload = client.post("/api/accounts/gaming/pipeline-runs/uploads", headers=ui,
                             json={"size": len(data), "name": "a.mp4"}).json()["upload_id"]
        client.put(f"/api/accounts/gaming/pipeline-runs/uploads/{upload}",
                   headers={**ui, "Content-Type": "application/octet-stream"}, content=data)
        run = client.post("/api/accounts/gaming/pipeline-runs", headers={**ui, "Idempotency-Key": "activation-0"},
                          json={"upload_id": upload, "rights": {"class": "OWN", "basis": "mine"}}).json()
    try:
        with engine.connect() as c:
            assert c.execute(text("SELECT COUNT(*) FROM jobs WHERE stage = 's1.prepare'")).scalar() == 1
            row = c.execute(select(PipelineRun.__table__).where(PipelineRun.id == run["id"])).mappings().one()
        assert row["state"] == "QUEUED" and row["current_job_id"] is not None
        assert row["config_snapshot"]["asr"]["device"] == "CPU"
        assert row["config_snapshot"]["schema"] == 3
        assert row["config_snapshot"]["asr_config"]["payload"]["models"]["small"]["revision"]
    finally:
        engine.dispose()


def test_api_and_cli_never_execute_pipeline_handlers_or_paid_ranking():
    sources = [*(ROOT / "factory" / "backend" / "api").rglob("*.py"), ROOT / "factory" / "cli.py",
               ROOT / "factory" / "backend" / "pipeline" / "ingest.py"]
    for path in sources:
        code = path.read_text(encoding="utf-8")
        assert "pipeline.transition" not in code and "pipeline.prepare" not in code and "pipeline import stages" \
            not in code, path.name
        assert "s1.rank_ai" not in code and "AWAITING_PAID_AI_APPROVAL" not in code, path.name


def create_app(*args, **kwargs):  # local import keeps the module import light for the non-API tests
    from factory.backend.api.app import create_app as real

    return real(*args, **kwargs)


def test_test_media_cleanup(tmp_path):
    """Generated media live under pytest's tmp dirs only; nothing is written into the repository."""
    assert not (ROOT / "data" / "media").exists() or all(
        not str(p).startswith(str(ROOT / "tests")) for p in (ROOT / "data" / "media").rglob("*"))
    shutil.rmtree(tmp_path, ignore_errors=True)


# -- review fixes ---------------------------------------------------------------------------------


def _wav_samples(settings, account_id, row):
    import array

    with wave.open(str(MediaPaths(settings.media_dir).resolve_rel(account_id, row["rel_path"])), "rb") as w:
        return array.array("h", w.readframes(w.getnframes()))


def test_audio_gaps_inside_the_stream_keep_source_time(env, media):
    settings, engine, account_id = env
    run_id, _s, _j, _ctx, result = prepared(settings, engine, account_id, media / "gap.mkv")
    assert result.get("next_job_id")
    [row] = [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "ASR_AUDIO"]
    samples = _wav_samples(settings, account_id, row)
    assert abs(len(samples) / 16000 - 6.0) < 0.05                       # not 4 s: the gap is kept
    gap = samples[int(2.3 * 16000):int(3.7 * 16000)]
    assert max(abs(x) for x in gap) < 200                               # silence where SOURCE has none
    loud = [i for i, x in enumerate(samples) if abs(x) > 200]
    assert abs(loud[-1] / 16000 - 6.0) < 0.05                           # the last sound stays at SOURCE 6 s
    assert row["media_info"]["alignment"] == prep.ASR_ALIGN_FILTER
    assert row["media_info"]["audio_offset_us"] == 0 and row["media_info"]["source_origin_us"] == 0


def _probe_json(video_extra=None, audio=True, duration="4.0", start="0.0", audio_start="0.0"):
    streams = [{"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
                "time_base": "1/12800", "start_time": start, "sample_aspect_ratio": "1:1",
                "display_aspect_ratio": "16:9", "r_frame_rate": "30/1", "avg_frame_rate": "30/1",
                **(video_extra or {})}]
    if audio:
        streams.append({"index": 1, "codec_type": "audio", "codec_name": "aac", "time_base": "1/48000",
                        "start_time": audio_start, "sample_rate": "48000", "channels": 2})
    return {"format": {"format_name": "mov,mp4", "duration": duration, "start_time": start}, "streams": streams}


@pytest.mark.parametrize("extra,dims,rotation", [
    ({}, (1920, 1080), 0),
    ({"side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}]}, (1080, 1920), 270),
    ({"side_data_list": [{"side_data_type": "Display Matrix", "rotation": 90}]}, (1080, 1920), 90),
    ({"side_data_list": [{"side_data_type": "Display Matrix", "rotation": 180}]}, (1920, 1080), 180),
    ({"tags": {"rotate": "90"}}, (1080, 1920), 90),
    ({"sample_aspect_ratio": "4:3"}, (2560, 1080), 0),
    ({"sample_aspect_ratio": "4:3", "side_data_list": [{"side_data_type": "Display Matrix", "rotation": 90}]},
     (1080, 2560), 90),
    ({"sample_aspect_ratio": "0:1"}, (1920, 1080), 0),
    ({"r_frame_rate": "30/1", "avg_frame_rate": "2997/100"}, (1920, 1080), 0),
])
def test_media_info_geometry_from_canned_probes(extra, dims, rotation):
    info = prep.media_info_from_probe(_probe_json(extra))
    assert (info["effective_width"], info["effective_height"]) == dims and info["rotation"] == rotation
    assert info["vfr_suspected"] is (extra.get("avg_frame_rate") == "2997/100")


def test_media_info_offsets_from_canned_probes():
    info = prep.media_info_from_probe(_probe_json(start="1.5", audio_start="2.5"))
    assert info["source_origin_us"] == 1_500_000 and info["audio_offset_us"] == 1_000_000
    assert info["video_offset_us"] == 0
    early = prep.media_info_from_probe(_probe_json(start="1.0", audio_start="0.75"))
    assert early["audio_offset_us"] == -250_000


@pytest.mark.parametrize("probe,code", [
    (_probe_json(audio=False), "MEDIA_UNSUPPORTED"),
    (_probe_json(duration="0"), "MEDIA_CORRUPTED"),
    ({"format": {"start_time": "0"}, "streams": []}, "MEDIA_CORRUPTED"),
    (_probe_json({"disposition": {"attached_pic": 1}}), "MEDIA_UNSUPPORTED"),       # cover art only
    ({"format": {"duration": "3"}, "streams": [{"index": 0, "codec_type": "audio"}]}, "MEDIA_UNSUPPORTED"),
])
def test_unusable_canned_probes_are_domain_failures(probe, code):
    with pytest.raises(prep.PrepareFailed) as err:
        prep.media_info_from_probe(probe)
    assert err.value.code == code


def _timeout_scenes(monkeypatch):
    real = prep.ff.run

    def run(exe, args, **kw):
        if "-f" in args and "null" in args:
            return ff.RunResult(returncode=-1, stdout="", stderr="timeout after 1s")
        return real(exe, args, **kw)

    monkeypatch.setattr(prep.ff, "run", run)


def _retry_prepare(settings, engine, account_id, run_id, generation):
    """Put the run back on a fresh s1.prepare job of a new generation, as a retry would."""
    with write_transaction(engine) as c:
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id)
                  .values(retry_generation=generation, state="QUEUED"))
        job = enqueue_in(c, JobSpec(stage="s1.prepare", resource_class=ResourceClass.CPU, payload={"run_id": run_id},
                                    idempotency_key=stages.PREPARE.key(run_id, generation), pipeline_id=run_id,
                                    account_id=account_id))
        c.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(current_job_id=job.job_id))
        c.execute(text("UPDATE jobs SET state = 'COMPLETED' WHERE stage = 's1.transcribe' AND pipeline_id = :r"),
                  {"r": run_id})
    return prep.prepare(leased_ctx(settings, engine))


def test_a_scene_detection_timeout_keeps_the_run_and_is_not_reused(env, media, monkeypatch):
    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")
    _timeout_scenes(monkeypatch)
    first = prep.prepare(leased_ctx(settings, engine))
    assert first["next_job_id"] and first["scenes_method"] == "none"         # scenes are optional (plan §9)
    monkeypatch.undo()
    second = _retry_prepare(settings, engine, account_id, run_id, 1)
    assert second["scenes_method"] == "scdet" and second["reused"] == ["ASR_AUDIO"]
    scenes = sorted((a["state"], (a["media_info"] or {}).get("method")) for a in artifacts_of(engine, run_id)
                    if a["artifact_class"] == "SCENES")
    assert scenes == [("COMPLETE", "scdet"), ("FAILED", "none")]


def test_a_same_size_corrupted_asr_audio_is_regenerated(env, media):
    settings, engine, account_id = env
    run_id, _s, _j, _ctx, first = prepared(settings, engine, account_id, media / "plain.mp4")
    [row] = [a for a in artifacts_of(engine, run_id) if a["artifact_class"] == "ASR_AUDIO"]
    path = MediaPaths(settings.media_dir).resolve_rel(account_id, row["rel_path"])
    data = bytearray(path.read_bytes())
    data[-1] ^= 0x55
    path.write_bytes(bytes(data))
    second = _retry_prepare(settings, engine, account_id, run_id, 1)
    assert second["reused"] == ["SCENES"] and second["asr_audio"] != first["asr_audio"]


def test_disk_full_retries_once_then_fails_the_run(env, media, monkeypatch):
    import dataclasses

    from factory.backend.jobs.retry import TransientJobError

    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")
    monkeypatch.setattr(prep, "_disk_low", lambda *_a: True)
    ctx = leased_ctx(settings, engine)
    with pytest.raises(TransientJobError):
        prep.prepare(ctx)                                                    # attempt 1: transient
    assert run_row(engine, run_id)["state"] == "RUNNING"
    second = dataclasses.replace(ctx, lease=dataclasses.replace(ctx.lease, attempt=2))
    assert prep.prepare(second) == {"run_id": run_id, "outcome": "DISK_FULL"}
    assert run_row(engine, run_id)["outcome_code"] == "DISK_FULL" and artifacts_of(engine, run_id) == []


def test_normal_prepare_does_not_depend_on_the_host_free_disk_reserve(env, media, monkeypatch):
    from collections import namedtuple

    from factory.backend.settings import Settings

    settings, engine, account_id = env
    tools_or_skip(settings)
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(prep.shutil, "disk_usage", lambda _p: usage(2**40, 2**40 - 2**30, 2**30))  # 1 GiB free
    assert prep._disk_low(settings.temp_dir, 0, Settings.model_fields["disk_critical_gb"].default)  # production
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")
    assert prep.prepare(leased_ctx(settings, engine))["next_job_id"]                 # the tiny fixture fits
    assert run_row(engine, run_id)["outcome_code"] is None


def test_an_output_that_vanishes_before_the_commit_is_not_committed(env, media, monkeypatch):
    settings, engine, account_id = env
    tools_or_skip(settings)
    run_id, _s, _j = make_run(settings, engine, account_id, media / "plain.mp4")
    real = prep.move_no_overwrite

    def move_then_lose(src, dst, **kw):
        real(src, dst, **kw)
        if dst.suffix == ".json":
            dst.unlink()                                                     # e.g. a sweep removed it

    monkeypatch.setattr(prep, "move_no_overwrite", move_then_lose)
    from factory.backend.jobs.retry import TransientJobError

    with pytest.raises(TransientJobError):
        prep.prepare(leased_ctx(settings, engine))
    assert artifacts_of(engine, run_id) == [] and jobs_of(engine, run_id, "s1.transcribe") == []
