"""S1.4: the s1.preview stage, its per-item fence and commit, and the fan-in, on the real queue, fence, rows, files and
FFmpeg (DECISIONS S1.4-*).

Every run is created as in the S1.3 harnesses (make_run, the real prepare / transcribe / select transitions) and fanned
out by the real ``transition.fan_out`` with seeds whose ranges fit the generated media; the source's ``media_info`` is
the real ffprobe summary s1.prepare writes. Failures inside the commit are injected with SQLite triggers, so the
production transaction itself is what has to roll back."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest
from sqlalchemy import select, update
from test_pipeline_prepare import env as prepare_env  # noqa: F401  (fixture)
from test_pipeline_prepare import jobs_of, leased_ctx, make_run, no_ffmpeg, run_row, tools_or_skip
from test_pipeline_rank import clear, inject, items_of, set_job, take_over
from test_pipeline_select import DOC, handed_over, quiet, transcript_row

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import maintenance, stages, transition
from factory.backend.pipeline import prepare as prep
from factory.backend.pipeline import preview as pv
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.runner import Worker

CAPTION = "captions/default@1"
SECOND = 1_000_000
ONE = [(1 * SECOND, 3 * SECOND)]                       # one item: SOURCE 1.0 s .. 3.0 s


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """An 8 s 640x360 talk with a tone (owned test data only), in a directory whose name has spaces."""
    from factory.backend.settings import Settings

    tools = ff.locate(Settings().ffmpeg_candidates())
    if tools is None or tools.ffprobe is None:
        no_ffmpeg()
    path = tmp_path_factory.mktemp("preview media") / "a talk with spaces.mp4"
    result = ff.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-y",
                                   "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=8",
                                   "-f", "lavfi", "-i", "sine=frequency=440:duration=8:sample_rate=44100",
                                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
                    timeout=120)
    assert result.ok, result.stderr
    return path


# -- harness -------------------------------------------------------------------------------------------------------

def _probe_source(settings, engine, account_id, source_id, tools):
    """The source's media_info exactly as s1.prepare writes it (the real ffprobe and media_info_from_probe)."""
    with engine.connect() as c:
        rel = c.execute(select(Artifact.rel_path).where(Artifact.id == source_id)).scalar_one()
    src = MediaPaths(settings.media_dir).resolve_rel(account_id, rel)
    probe = ff.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(src)])
    info = prep.media_info_from_probe(json.loads(probe.stdout))
    with write_transaction(engine) as c:
        c.execute(update(Artifact.__table__).where(Artifact.id == source_id).values(media_info=info))


def fanned_out(env, media_file, ranges=ONE, *, framing="FIT_BLUR", probe=True):
    """A run in fan-out with one item per range, its preview jobs QUEUED. Returns (run id, source id, items)."""
    settings, engine, account_id = env
    tools = tools_or_skip(settings)
    quiet(engine)
    run_id, source_id, _job = make_run(settings, engine, account_id, media_file)
    if probe:
        _probe_source(settings, engine, account_id, source_id, tools)
    handed_over(engine, leased_ctx(settings, engine), stages.PREPARE, [])
    transcript = transcript_row(settings, account_id, run_id, DOC, key="t" * 64)
    handed_over(engine, leased_ctx(settings, engine), stages.TRANSCRIBE, [transcript])
    handed_over(engine, leased_ctx(settings, engine), stages.SELECT, [])
    ctx = leased_ctx(settings, engine)
    assert ctx.lease.stage == "s1.rank"
    assert transition.begin(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                            definition=stages.RANK)
    seeds = [{"rank": n, "pool_candidate_id": f"c{n}", "source_start_us": start, "source_end_us": end,
              "transcript_artifact_id": transcript["id"], "label": f"moment {n}", "reasons": [],
              "order_value": float(10 - n), "selection_source": "DETERMINISTIC", "framing_policy": framing,
              "caption_preset_ref": CAPTION} for n, (start, end) in enumerate(ranges, start=1)]
    assert transition.fan_out(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                              definition=stages.RANK, items=seeds, ranking="DETERMINISTIC",
                              provenance={"schema": 1, "harness": "s1.4"}) is not None
    JobQueue(engine).complete(ctx.lease, {})
    return run_id, source_id, items_of(engine, run_id)


def preview_ctx(env) -> JobContext:
    ctx = leased_ctx(env[0], env[1])
    assert ctx.lease.stage == "s1.preview"
    return ctx


def with_payload(ctx, **changes) -> JobContext:
    """The same leased attempt, with a payload that names something else."""
    lease = dataclasses.replace(ctx.lease, payload={**ctx.lease.payload, **changes})
    return JobContext(lease, ctx.settings, ctx.engine, ctx.worker_uuid, ctx.identity, ctx.cancel)


class Spy:
    """Deps.run: records every tool call and runs the real one unless told otherwise; hooks run around FFmpeg."""

    def __init__(self, *, ffmpeg=None, before_ffmpeg=None, after_ffmpeg=None, after_probe=None):
        self.calls: list[tuple[str, list[str]]] = []
        self.ffmpeg, self.before_ffmpeg, self.after_ffmpeg, self.after_probe = ffmpeg, before_ffmpeg, after_ffmpeg, \
            after_probe

    def __call__(self, exe, args, **kw):
        name = Path(exe).stem
        self.calls.append((name, list(args)))
        if name == "ffmpeg":
            if self.before_ffmpeg:
                self.before_ffmpeg()
            result = self.ffmpeg(exe, args, **kw) if self.ffmpeg else ff.run(exe, args, **kw)
            if self.after_ffmpeg:
                self.after_ffmpeg()
            return result
        result = ff.run(exe, args, **kw)
        if self.after_probe:
            self.after_probe()
        return result

    def renders(self) -> int:
        return sum(1 for name, _ in self.calls if name == "ffmpeg")


def run(ctx, spy=None):
    return pv.run_stage(ctx, pv.Deps(run=spy or Spy()))


def previews_of(engine, run_id, state="COMPLETE"):
    with engine.connect() as c:
        q = select(Artifact.__table__).where(Artifact.pipeline_run_id == run_id, Artifact.artifact_class ==
                                             "SUGGESTION_PREVIEW")
        if state is not None:
            q = q.where(Artifact.state == state)
        return [dict(r) for r in c.execute(q).mappings()]


def preview_files(env, run_id):
    settings, _engine, account_id = env
    run_dir = MediaPaths(settings.media_dir).resolve_rel(account_id, f"runs/{run_id}/x.mp4").parent
    return sorted(p.name for p in run_dir.glob("*.mp4")) if run_dir.is_dir() else []


def file_of(env, row) -> Path:
    return MediaPaths(env[0].media_dir).resolve_rel(env[2], row["rel_path"])


def attempt_dir(ctx) -> Path:
    return ctx.settings.temp_dir / ctx.lease.job_id / ctx.lease.token[:8]


def item(engine, item_id):
    with engine.connect() as c:
        return dict(c.execute(select(ContentItem.__table__).where(ContentItem.id == item_id)).mappings().one())


def nothing_committed(env, run_id, item_id, state="RENDERING"):
    assert previews_of(env[1], run_id) == [] and preview_files(env, run_id) == []
    row = item(env[1], item_id)
    assert (row["preview_state"], row["suggestion_preview_artifact_id"]) == (state, None)


def probe_file(env, path) -> dict:
    tools = tools_or_skip(env[0])
    result = ff.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    assert result.ok, result.stderr
    return json.loads(result.stdout)


def set_item(engine, item_id, **values):
    with write_transaction(engine) as conn:
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == item_id).values(**values))


def retry_item(env, run_id, row, generation=1):
    """A per-item retry as a later command will make it: a new job under the next generation, the item reopened."""
    _settings, engine, account_id = env
    with write_transaction(engine) as conn:
        job = enqueue_in(conn, JobSpec(
            stage="s1.preview", resource_class=ResourceClass.CPU,
            payload={"run_id": run_id, "account_id": account_id, "content_item_id": row["id"], "generation": generation},
            idempotency_key=stages.PREVIEW.key(row["id"], generation), pipeline_id=run_id, account_id=account_id))
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == row["id"]).values(
            preview_job_id=job.job_id, preview_generation=generation, preview_state="PENDING"))
    return job.job_id


# -- registration and the boundary ---------------------------------------------------------------------------------

def test_the_stage_is_registered_and_hands_the_run_to_the_quality_checks():
    handlers = load_handlers()
    assert handlers["s1.preview"] is pv.preview
    assert stages.PREVIEW.next_stage == "s1.quality" and stages.PREVIEW.fan_out is None   # the fan-in (S1.5-START)
    assert stages.PREVIEW.resource_class is ResourceClass.CPU                     # no GPU, no NVENC (S1.4-FORMAT)
    assert sorted(n for n in handlers if n.startswith("s1.")) == [d.job_stage for d in sorted(
        stages.DETERMINISTIC_CHAIN, key=lambda d: d.job_stage)]                    # nothing past the chain
    assert transition.FAN_IN_RUN_STAGE == "QUALITY_CHECKS" and transition.FAN_IN_SUCCESSOR is stages.QUALITY


def test_the_stage_reads_no_asr_configuration_transcript_or_caption_preset():
    import inspect
    source = inspect.getsource(pv)
    for forbidden in ("asr_config", "asr.toml", "transcript", "caption_preset_ref", "nvenc", "selection"):
        assert forbidden not in source                                            # S1.4-ASR, S1.4-CAPTION


# -- pure contract: the range, the key, the argv, the output check (no FFmpeg needed) ---------------------------------

FACTS = pv.SourceFacts(duration_us=8 * SECOND, video_index=0, audio_index=1)
BUILD = "f" * 64                                         # an FFmpeg build fingerprint (S1.4-KEY)


def params(**kw):
    values = {"start_us": SECOND, "end_us": 3 * SECOND, "framing_policy": "FIT_BLUR", "facts": FACTS,
              "ffmpeg_fingerprint": BUILD, **kw}
    return pv.preview_params(**values)


@pytest.mark.parametrize("start,end", [(-1, SECOND), (SECOND, SECOND), (2 * SECOND, SECOND), (0, 8 * SECOND + 1),
                                       (True, SECOND), (0.0, SECOND), (0, None)])
def test_an_item_range_outside_the_source_is_input_invalid(start, end):
    with pytest.raises(pv.PreviewFailed) as info:
        pv.checked_range({"source_start_us": start, "source_end_us": end}, FACTS)
    assert info.value.code == "PREVIEW_INPUT_INVALID"


def test_the_range_is_exactly_the_item_s_and_never_longer_than_ten_minutes():
    assert pv.checked_range({"source_start_us": 0, "source_end_us": 8 * SECOND}, FACTS) == (0, 8 * SECOND)
    long = pv.SourceFacts(duration_us=3600 * SECOND, video_index=0, audio_index=1)
    assert pv.checked_range({"source_start_us": 0, "source_end_us": 600 * SECOND}, long) == (0, 600 * SECOND)
    with pytest.raises(pv.PreviewFailed):
        pv.checked_range({"source_start_us": 0, "source_end_us": 600 * SECOND + 1}, long)


@pytest.mark.parametrize("info", [None, {}, {"duration_us": 0, "video_stream_index": 0, "audio_stream_index": 1},
                                  {"duration_us": 5, "video_stream_index": "0", "audio_stream_index": 1},
                                  {"duration_us": 5, "video_stream_index": 0}])
def test_a_source_without_usable_media_info_is_input_invalid(info):
    with pytest.raises(pv.PreviewFailed) as exc:
        pv.source_facts(info)
    assert exc.value.code == "PREVIEW_INPUT_INVALID"


def test_the_producer_key_commits_every_byte_affecting_input_and_nothing_else():
    sha = "a" * 64
    key = pv.preview_key(sha, params(), rank=1)
    assert key == pv.preview_key(sha, params(), rank=1)                           # deterministic
    assert key != pv.preview_key("b" * 64, params(), rank=1)                      # the source bytes
    assert key != pv.preview_key(sha, params(start_us=SECOND + 1), rank=1)        # the range
    assert key != pv.preview_key(sha, params(end_us=4 * SECOND), rank=1)
    assert key != pv.preview_key(sha, params(framing_policy="CENTER"), rank=1)    # the framing
    assert key != pv.preview_key(sha, params(facts=pv.SourceFacts(8 * SECOND, 2, 1)), rank=1)   # the streams
    assert key != pv.preview_key(sha, {**params(), "profile": {**pv.PROFILE, "crf": 23}}, rank=1)   # the profile
    assert key != pv.preview_key(sha, {**params(), "algo": "s1.preview/2"}, rank=1)
    assert key != pv.preview_key(sha, params(), rank=2)                           # the item slot (S1.4-KEY)
    assert key == pv.preview_key(sha, params(ffmpeg_fingerprint=BUILD), rank=1)   # the same FFmpeg build
    assert key != pv.preview_key(sha, params(ffmpeg_fingerprint="e" * 64), rank=1)   # another FFmpeg build
    p = params()
    assert set(p) == {"schema", "algo", "time_domain", "start_us", "end_us", "framing_policy", "video_stream_index",
                      "audio_stream_index", "profile", "ffmpeg_fingerprint_sha256"}   # no generation, job, time
    with pytest.raises(pv.PreviewFailed):
        params(framing_policy="SMART")


FIRST_LINE = "ffmpeg version 9.0.2-essentials_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers"
VERSION_TEXT = (FIRST_LINE + "\r\nbuilt with gcc 16.2.0\r\nconfiguration: --enable-gpl --enable-libx264  \r\n\r\n"
                "libavcodec     63.  1.102 / 63.  1.102\r\n")


def _binary(directory: Path, data: bytes) -> ff.FFmpegTools:
    directory.mkdir(parents=True, exist_ok=True)
    exe = directory / f"ffmpeg{ff.EXE}"
    exe.write_bytes(data)
    return ff.FFmpegTools(exe, None)


def test_the_ffmpeg_fingerprint_commits_the_executable_bytes_and_the_build_text_never_the_path(tmp_path, monkeypatch):
    texts = {}                                                                     # the -version output per binary
    monkeypatch.setattr(ff, "run", lambda exe, args, **kw: ff.RunResult(0, texts.get(Path(exe), VERSION_TEXT), ""))
    here = _binary(tmp_path / "one place", b"MZ build A")
    there = _binary(tmp_path / "another" / "bin", b"MZ build A")                  # the same bytes elsewhere
    patched = _binary(tmp_path / "patched", b"MZ build A, patched")               # other bytes, the same text
    rebuilt = _binary(tmp_path / "rebuilt", b"MZ build A")
    texts[rebuilt.ffmpeg] = VERSION_TEXT.replace("63.  1.102", "63.  2.100")       # the same bytes, other text
    a, b, c, d = (ff.fingerprint(t) for t in (here, there, patched, rebuilt))
    assert a == b                                                                  # same bytes + text, any path
    assert c.sha256 != a.sha256 and d.sha256 != a.sha256 and c.sha256 != d.sha256
    assert a.version_line == c.version_line == FIRST_LINE                           # readable provenance kept
    text = ff.normalized_version_text(VERSION_TEXT)
    assert text == (FIRST_LINE + "\nbuilt with gcc 16.2.0\nconfiguration: --enable-gpl --enable-libx264\n"
                    "libavcodec     63.  1.102 / 63.  1.102")
    canonical = json.dumps({"executable_sha256": hashlib.sha256(b"MZ build A").hexdigest(), "version_text": text},
                           sort_keys=True, separators=(",", ":"))
    assert a.sha256 == hashlib.sha256(canonical.encode("utf-8")).hexdigest()      # the exact formula
    assert ff.fingerprint_of(hashlib.sha256(b"MZ build A").hexdigest(), VERSION_TEXT.replace("\r\n", "\n")) == a.sha256
    assert str(tmp_path) not in canonical                                           # no path in the identity


def test_the_fingerprint_hashes_a_binary_once_per_process_until_the_file_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(ff, "run", lambda *a, **k: ff.RunResult(0, VERSION_TEXT, ""))
    hashed = []
    real = ff.sha256_file
    monkeypatch.setattr(ff, "sha256_file", lambda path: hashed.append(path) or real(path))
    tools = _binary(tmp_path / "cache", b"MZ build A")
    first = ff.fingerprint(tools)
    assert ff.fingerprint(tools) == first and len(hashed) == 1                     # cached: not hashed per item
    tools.ffmpeg.write_bytes(b"MZ build B, replaced in place")
    assert ff.fingerprint(tools).sha256 != first.sha256 and len(hashed) == 2       # a replaced binary is re-hashed


def test_an_unreadable_binary_or_version_has_no_fingerprint(tmp_path, monkeypatch):
    assert ff.fingerprint(ff.FFmpegTools(tmp_path / "missing" / "ffmpeg", None)) is None
    for i, broken in enumerate((ff.RunResult(1, VERSION_TEXT, ""), ff.RunResult(0, "", ""),
                                ff.RunResult(0, "not ffmpeg", ""))):
        monkeypatch.setattr(ff, "run", lambda *a, _r=broken, **k: _r)
        assert ff.fingerprint(_binary(tmp_path / f"broken{i}", b"MZ")) is None


SHIM_BYTES = b"MZ shim image " + "--shimgen-help --shimgen-noop".encode("utf-16-le")   # a .NET shim's strings


def _noop_report(target: str) -> str:
    return ("[shim]: Set up Shim to run with the following parameters:\r\n"
            f"  path to executable: {target}\r\n  working directory: C:\\bin\r\n  is gui? False\r\n"
            "  wait for exit? True\r\n  command (optional):\r\n")


class ShimRun:
    """ff.run for a fake Chocolatey shim: ``--shimgen-noop`` answers with the report, ``-version`` with the build text."""

    def __init__(self, report: str):
        self.report, self.calls = report, []

    def __call__(self, exe, args, **kw):
        self.calls.append((Path(exe), list(args)))
        if args == ["--shimgen-noop"]:
            return ff.RunResult(0, self.report, "")
        return ff.RunResult(0, VERSION_TEXT, "")


def test_a_normal_executable_is_its_own_encoding_binary_and_is_never_asked_shim_questions(tmp_path, monkeypatch):
    fake = ShimRun("")
    monkeypatch.setattr(ff, "run", fake)
    normal = _binary(tmp_path / "plain", b"\x7fELF a real build")                   # Linux / macOS / non-shim
    assert ff.encoding_binary(normal.ffmpeg) == normal.ffmpeg
    found = ff.fingerprint(normal)
    assert found.sha256 == ff.fingerprint_of(hashlib.sha256(b"\x7fELF a real build").hexdigest(), VERSION_TEXT)
    assert [args for _exe, args in fake.calls] == [["-hide_banner", "-version"]]      # no --shimgen-noop


@pytest.mark.parametrize("marker", ["ascii", "utf-16-le"])
def test_a_chocolatey_shim_fingerprints_its_target_never_its_own_bytes(tmp_path, monkeypatch, marker):
    target = _binary(tmp_path / "lib" / "ffmpeg" / "tools", b"MZ the real encoder, build 1")
    shim_bytes = b"MZ shim image " + "--shimgen-help".encode(marker)
    shim = _binary(tmp_path / "bin", shim_bytes)
    fake = ShimRun(_noop_report(str(target.ffmpeg)))
    monkeypatch.setattr(ff, "run", fake)
    assert ff.encoding_binary(shim.ffmpeg) == target.ffmpeg.resolve()
    found = ff.fingerprint(shim)
    assert found.sha256 == ff.fingerprint_of(hashlib.sha256(b"MZ the real encoder, build 1").hexdigest(), VERSION_TEXT)
    assert found.sha256 != ff.fingerprint_of(hashlib.sha256(shim_bytes).hexdigest(), VERSION_TEXT)
    assert found == ff.fingerprint(target)                                         # the shim is transparent
    assert (target.ffmpeg.resolve(), ["-hide_banner", "-version"]) in fake.calls      # the real build's text
    target.ffmpeg.write_bytes(b"MZ the real encoder, build 2 (patched)")            # same shim, same text
    assert ff.fingerprint(shim).sha256 != found.sha256                             # the target's bytes count


def test_a_relative_shim_target_is_resolved_against_the_shim(tmp_path, monkeypatch):
    target = _binary(tmp_path / "lib" / "ffmpeg", b"MZ relative target")
    shim = _binary(tmp_path / "bin", SHIM_BYTES)
    monkeypatch.setattr(ff, "run", ShimRun(_noop_report(f"..\\lib\\ffmpeg\\ffmpeg{ff.EXE}" if ff.EXE else
                                                        "../lib/ffmpeg/ffmpeg")))
    assert ff.encoding_binary(shim.ffmpeg) == target.ffmpeg.resolve()


@pytest.mark.parametrize("case", ["no report", "no [shim] line", "two targets", "missing target", "not ffmpeg",
                                  "a shim of a shim", "the shim itself"])
def test_an_unresolvable_shim_target_fails_safely_never_fingerprinting_the_shim(tmp_path, monkeypatch, case):
    shim = _binary(tmp_path / "bin", SHIM_BYTES)
    real = _binary(tmp_path / "lib", b"MZ the real encoder")
    other = tmp_path / "lib" / f"ffprobe{ff.EXE}"
    other.write_bytes(b"MZ not the encoder")
    nested = _binary(tmp_path / "nested", SHIM_BYTES + b" nested")
    reports = {
        "no report": "",
        "no [shim] line": f"  path to executable: {real.ffmpeg}\n",
        "two targets": _noop_report(str(real.ffmpeg)) + f"  path to executable: {real.ffmpeg}\n",
        "missing target": _noop_report(str(tmp_path / "gone" / f"ffmpeg{ff.EXE}")),
        "not ffmpeg": _noop_report(str(other)),
        "a shim of a shim": _noop_report(str(nested.ffmpeg)),
        "the shim itself": _noop_report(str(shim.ffmpeg)),
    }
    monkeypatch.setattr(ff, "run", ShimRun(reports[case]))
    assert ff.encoding_binary(shim.ffmpeg) is None
    assert ff.fingerprint(shim) is None                                            # -> FFMPEG_MISSING in the stage


def test_the_real_ffmpeg_fingerprint_is_stable_and_path_free(prepare_env):
    tools = tools_or_skip(prepare_env[0])
    first, second = ff.fingerprint(tools), ff.fingerprint(tools)
    assert first is not None and first == second and len(first.sha256) == 64
    text = ff.normalized_version_text(ff.run(tools.ffmpeg, ["-hide_banner", "-version"]).stdout)
    assert str(tools.bin_dir) not in text and tools.bin_dir.as_posix() not in text
    binary = ff.encoding_binary(tools.ffmpeg)                                     # a shim on the Windows CI
    assert binary is not None and binary.stem.lower() == "ffmpeg" and not ff._looks_like_shim(binary)


def test_the_ffmpeg_argv_is_the_exact_contract_and_keeps_paths_with_spaces_whole():
    src, out = Path("C:/my media/the source.mp4"), Path("C:/tmp dir/a b/preview.mp4")
    args = pv.render_args(src, out, params())
    assert args == [
        "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-ss", "1.000000", "-t", "2.000000", "-i", str(src),
        "-filter_complex", f"[0:0]{pv.FRAMING_GRAPHS['FIT_BLUR']}[v]", "-map", "[v]", "-map", "0:1",
        "-af", "aresample=48000:async=1:first_pts=0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-profile:v", "high", "-g", "60", "-threads", "4",
        "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000",
        "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-movflags", "+faststart", "-f", "mp4", str(out)]
    assert pv.render_args(src, out, params(start_us=1_234_567, end_us=2_000_001))[5:9] == [
        "-ss", "1.234567", "-t", "0.765434"]                                       # exact microseconds, no float
    assert "[0:0]scale='trunc(iw*sar/2)*2':ih,setsar=1," in pv.render_args(src, out, params(
        framing_policy="CENTER"))[12]


def _probe(video=None, audio=None, extra=()):
    v = {"codec_type": "video", "codec_name": "h264", "width": 720, "height": 1280, "duration": "2.000000",
         **(video or {})}
    a = {"codec_type": "audio", "codec_name": "aac", "duration": "2.000000", **(audio or {})}
    return {"format": {"format_name": "mov,mp4"}, "streams": [v, a, *extra]}


@pytest.mark.parametrize("probe", [
    _probe(video={"width": 1280}), _probe(video={"codec_name": "hevc"}), _probe(audio={"codec_name": "mp3"}),
    _probe(video={"duration": "1.850000"}), _probe(audio={"duration": "2.200000"}), _probe(video={"duration": None}),
    _probe(extra=[{"codec_type": "subtitle"}]), {"streams": []}])
def test_an_output_that_is_not_the_profile_or_the_range_is_render_failed(probe):
    with pytest.raises(pv.PreviewFailed) as info:
        pv.validated_facts(probe, 2 * SECOND)
    assert info.value.code == "PREVIEW_RENDER_FAILED"


def test_an_output_within_the_tolerance_is_accepted():
    facts = pv.validated_facts(_probe(video={"duration": "2.033333"}, audio={"duration": "1.95"}), 2 * SECOND)
    assert facts["time_domain"] == "CLIP" and (facts["width"], facts["height"]) == (720, 1280)


# -- core.ffmpeg.run: timeout and cancellation kill the whole tree (S1.4-CANCEL) ---------------------------------------

TREE = ("import subprocess, sys, time; child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "open(sys.argv[1], 'w').write(str(child.pid)); time.sleep(60)")


def _gone(pid: int, within_s: float = 10.0) -> bool:
    deadline = time.monotonic() + within_s
    while time.monotonic() < deadline:
        if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            return True
        time.sleep(0.05)
    return False


def _grandchild(pid_file: Path) -> int:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if pid_file.exists() and pid_file.read_text():
            return int(pid_file.read_text())
        time.sleep(0.05)
    raise AssertionError("the child never started its own child")


def test_a_timeout_kills_the_tool_and_its_children(tmp_path):
    pid_file = tmp_path / "pid"
    result = ff.run(Path(sys.executable), ["-c", TREE, str(pid_file)], timeout=6)
    assert (result.returncode, result.stderr) == (ff.TIMEOUT_RC, "timeout after 6s")
    assert _gone(_grandchild(pid_file))


def test_a_set_cancel_event_kills_the_tool_and_its_children_promptly(tmp_path):
    pid_file, cancel = tmp_path / "pid", threading.Event()

    def cancel_once_started():
        _grandchild(pid_file)
        cancel.set()
    threading.Thread(target=cancel_once_started, daemon=True).start()
    started = time.monotonic()
    result = ff.run(Path(sys.executable), ["-c", TREE, str(pid_file)], timeout=60, cancel=cancel)
    assert (result.returncode, result.stderr) == (ff.CANCELLED_RC, "cancelled")
    assert time.monotonic() - started < 30
    assert _gone(_grandchild(pid_file))


ORPHANING = ("import subprocess, sys, time; child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
             "open(sys.argv[1], 'w').write(str(child.pid)); time.sleep(1.0)")      # exits; the child keeps the pipes


@pytest.mark.parametrize("how", ["cancel", "timeout"])
def test_a_descendant_whose_parent_already_exited_is_still_killed_and_nothing_hangs(tmp_path, how):
    """Astra review (S1.4): the tool exits while a child it started still holds its output pipes. Cancellation or the
    timeout must still kill that child (seen while polling) and return within a bound, never block on the pipes."""
    pid_file, cancel = tmp_path / "pid", threading.Event()
    parent = {}

    def cancel_once_the_parent_is_gone():
        child = _grandchild(pid_file)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not _gone(parent.get("pid", child), within_s=0.1):
            time.sleep(0.05)
        cancel.set()
    real_popen = ff.subprocess.Popen

    def recording_popen(*args, **kwargs):
        proc = real_popen(*args, **kwargs)
        parent["pid"] = proc.pid
        return proc
    if how == "cancel":
        threading.Thread(target=cancel_once_the_parent_is_gone, daemon=True).start()
    started = time.monotonic()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ff.subprocess, "Popen", recording_popen)
        result = ff.run(Path(sys.executable), ["-c", ORPHANING, str(pid_file)], timeout=60 if how == "cancel" else 4,
                        cancel=cancel)
    assert result.returncode == (ff.CANCELLED_RC if how == "cancel" else ff.TIMEOUT_RC)
    assert time.monotonic() - started < 45
    assert _gone(_grandchild(pid_file))


def test_a_normal_run_still_returns_its_decoded_output():
    result = ff.run(Path(sys.executable), ["-c", "import sys; print('ok'); print('err', file=sys.stderr); sys.exit(3)"],
                    cancel=threading.Event())
    assert (result.returncode, result.stdout.strip(), result.stderr.strip()) == (3, "ok", "err")


# -- the stage on real media ---------------------------------------------------------------------------------------

def test_a_preview_is_rendered_from_the_exact_range_and_the_item_becomes_ready(prepare_env, clip):
    _settings, engine, account_id = prepare_env
    run_id, source_id, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    assert ctx.lease.payload == {"run_id": run_id, "account_id": account_id, "content_item_id": row["id"],
                                 "generation": 0}
    out = run(ctx)
    (art,) = previews_of(engine, run_id)
    assert out == {"run_id": run_id, "content_item_id": row["id"], "preview": art["id"], "reused": False,
                   "preview_s": out["preview_s"]}
    assert (art["content_item_id"], art["derived_from_id"], art["time_domain"], art["media_type"]) == (
        row["id"], source_id, "CLIP", "video/mp4")
    assert art["rel_path"] == f"runs/{run_id}/{art['id']}.mp4" and art["retention_class"] == "KEEP_WITH_RUN"
    assert art["producer"]["algo"] == "s1.preview/1" and art["producer"]["tool"] == "ffmpeg"
    with engine.connect() as c:
        source_sha = c.execute(select(Artifact.sha256).where(Artifact.id == source_id)).scalar_one()
    build = ff.fingerprint(tools_or_skip(prepare_env[0]))
    expected = pv.preview_key(source_sha, pv.preview_params(start_us=SECOND, end_us=3 * SECOND,
                                                            framing_policy="FIT_BLUR", facts=FACTS,
                                                            ffmpeg_fingerprint=build.sha256), rank=1)
    assert art["producer_key"] == expected
    assert (art["producer"]["ffmpeg_fingerprint_sha256"], art["producer"]["version"]) == (build.sha256,
                                                                                         build.version_line)
    assert art["producer"]["params"]["ffmpeg_fingerprint_sha256"] == build.sha256
    path = file_of(prepare_env, art)
    assert path.stat().st_size == art["size_bytes"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == art["sha256"]
    done = item(engine, row["id"])
    assert (done["preview_state"], done["suggestion_preview_artifact_id"]) == ("READY", art["id"])
    assert (done["source_start_us"], done["source_end_us"]) == (SECOND, 3 * SECOND)       # never moved
    probe = probe_file(prepare_env, path)
    streams = {s["codec_type"]: s for s in probe["streams"]}
    assert set(streams) == {"video", "audio"} and len(probe["streams"]) == 2
    assert (streams["video"]["codec_name"], streams["video"]["width"], streams["video"]["height"]) == ("h264", 720, 1280)
    assert streams["audio"]["codec_name"] == "aac" and streams["audio"]["sample_rate"] == "48000"
    for s in probe["streams"]:
        assert abs(float(s["duration"]) - 2.0) <= 0.1
    assert not attempt_dir(ctx).exists()                                           # the attempt directory is gone
    assert run_row(engine, run_id)["stage"] == "PREPARING_PREVIEWS"                # fan-in is maintenance's


@pytest.mark.parametrize("framing", ["FIT_BLUR", "CENTER"])
def test_the_same_inputs_render_the_same_bytes_on_this_build(prepare_env, clip, framing):
    """S1.4-FORMAT: byte-reproducible for the same inputs on the same FFmpeg build: the item rendered again (its first
    preview gone, a per-item retry) gives the same key and the same sha256."""
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip, framing=framing)
    run(preview_ctx(prepare_env))
    (first,) = previews_of(engine, run_id)
    file_of(prepare_env, first).unlink()
    retry_item(prepare_env, run_id, row)
    out = run(preview_ctx(prepare_env))
    (second,) = previews_of(engine, run_id)
    assert out["preview"] == second["id"] != first["id"]
    assert (second["producer_key"], second["sha256"], second["size_bytes"]) == (
        first["producer_key"], first["sha256"], first["size_bytes"])


def test_the_run_s_own_source_is_used_never_another_or_a_newer_one(prepare_env, clip, tmp_path):
    settings, engine, account_id = prepare_env
    run_id, source_id, _items = fanned_out(prepare_env, clip)
    other = tmp_path / "other.mp4"                                                   # a newer source in the account
    tools = tools_or_skip(settings)
    assert ff.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                 "smptebars=size=320x240:rate=25:duration=8", "-f", "lavfi", "-i",
                                 "sine=duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                                 "-shortest", str(other)], timeout=60).ok
    _newer_run, newer_source, _job = make_run(settings, engine, account_id, other)
    JobQueue(engine).cancel(_job)
    spy = Spy()
    run(preview_ctx(prepare_env), spy)
    (art,) = previews_of(engine, run_id)
    assert art["derived_from_id"] == source_id != newer_source
    with engine.connect() as c:
        rel = c.execute(select(Artifact.rel_path).where(Artifact.id == source_id)).scalar_one()
    (render,) = [args for name, args in spy.calls if name == "ffmpeg"]
    assert render[render.index("-i") + 1] == str(MediaPaths(settings.media_dir).resolve_rel(account_id, rel))


@pytest.mark.parametrize("damage,code", [("flip", "SOURCE_CORRUPTED"), ("truncate", "SOURCE_CORRUPTED"),
                                         ("remove", "SOURCE_MISSING")])
def test_damaged_or_missing_source_bytes_fail_the_preview_and_ffmpeg_never_runs(prepare_env, clip, damage, code):
    engine = prepare_env[1]
    run_id, source_id, (row,) = fanned_out(prepare_env, clip)
    with engine.connect() as c:
        src = dict(c.execute(select(Artifact.__table__).where(Artifact.id == source_id)).mappings().one())
    path = file_of(prepare_env, src)
    if damage == "flip":
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0xFF
        path.write_bytes(bytes(data))
    elif damage == "truncate":
        path.write_bytes(path.read_bytes()[:-10])
    else:
        path.unlink()
    spy = Spy()
    ctx = preview_ctx(prepare_env)
    with pytest.raises(PermanentJobError, match=f"^{code}: "):
        run(ctx, spy)
    assert spy.calls == []
    nothing_committed(prepare_env, run_id, row["id"])
    assert not attempt_dir(ctx).exists()


def test_a_source_row_that_is_no_longer_complete_is_source_missing(prepare_env, clip):
    _settings, engine, _account = prepare_env
    run_id, source_id, (row,) = fanned_out(prepare_env, clip)
    with write_transaction(engine) as conn:
        conn.execute(update(Artifact.__table__).where(Artifact.id == source_id).values(state="FAILED"))
    with pytest.raises(PermanentJobError, match="^SOURCE_MISSING: "):
        run(preview_ctx(prepare_env))
    nothing_committed(prepare_env, run_id, row["id"])


def test_an_unprepared_source_is_input_invalid(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip, probe=False)
    with pytest.raises(PermanentJobError, match="^PREVIEW_INPUT_INVALID: the source has no usable media_info"):
        run(preview_ctx(prepare_env))
    nothing_committed(prepare_env, run_id, row["id"])


def test_an_item_past_the_end_of_the_source_is_input_invalid_and_never_rendered(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip, [(5 * SECOND, 9 * SECOND)])   # past the 8 s source
    spy = Spy()
    with pytest.raises(PermanentJobError, match="^PREVIEW_INPUT_INVALID: the item's range"):
        run(preview_ctx(prepare_env), spy)
    assert spy.calls == []
    nothing_committed(prepare_env, run_id, row["id"])


# -- the exact item (S1.4-FENCE) -------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", ["run", "account", "item", "generation", "other item"])
def test_a_payload_that_does_not_name_this_job_s_item_writes_nothing(prepare_env, clip, change):
    _settings, engine, account_id = prepare_env
    run_id, _source, items = fanned_out(prepare_env, clip, [(SECOND, 3 * SECOND), (4 * SECOND, 6 * SECOND)])
    ctx = preview_ctx(prepare_env)
    mine = ctx.lease.payload["content_item_id"]
    other = next(i["id"] for i in items if i["id"] != mine)
    changes = {"run": {"run_id": new_ulid()}, "account": {"account_id": new_ulid()}, "item": {"content_item_id": new_ulid()},
               "generation": {"generation": 1}, "other item": {"content_item_id": other}}[change]
    spy = Spy()
    assert run(with_payload(ctx, **changes), spy) == {"skipped": "this attempt does not own the item"}
    assert spy.calls == [] and previews_of(engine, run_id) == []
    assert {i["preview_state"] for i in items_of(engine, run_id)} == {"PENDING"}


@pytest.mark.parametrize("payload", [{}, {"run_id": "x", "account_id": "y", "content_item_id": "z"},
                                     {"run_id": "x", "account_id": "y", "content_item_id": "z", "generation": -1},
                                     {"run_id": "x", "account_id": "y", "content_item_id": "z", "generation": True},
                                     {"run_id": 1, "account_id": "y", "content_item_id": "z", "generation": 0}])
def test_a_malformed_payload_is_a_permanent_input_failure(prepare_env, clip, payload):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    lease = dataclasses.replace(ctx.lease, payload=payload)
    with pytest.raises(PermanentJobError, match="^PREVIEW_INPUT_INVALID: the payload"):
        run(JobContext(lease, ctx.settings, ctx.engine, ctx.worker_uuid, ctx.identity))
    nothing_committed(prepare_env, run_id, row["id"], state="PENDING")


def test_a_stale_generation_or_an_old_job_cannot_render(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    set_item(engine, row["id"], preview_generation=1)                             # a later retry took the item
    assert run(ctx) == {"skipped": "this attempt does not own the item"}
    set_item(engine, row["id"], preview_generation=0, preview_job_id=new_ulid())  # another job owns it
    assert run(ctx) == {"skipped": "this attempt does not own the item"}
    nothing_committed(prepare_env, run_id, row["id"], state="PENDING")


def test_a_run_that_left_fan_out_is_never_rendered_for(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    with write_transaction(engine) as conn:
        conn.execute(update(transition._run).where(transition._run.c.id == run_id).values(state="FAILED"))
    assert run(ctx) == {"skipped": "this attempt does not own the item"}
    nothing_committed(prepare_env, run_id, row["id"], state="PENDING")


def test_a_retry_after_the_item_is_ready_changes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    run(ctx)
    before = (previews_of(engine, run_id, state=None), item(engine, row["id"]))
    spy = Spy()
    assert run(ctx, spy) == {"skipped": "this attempt does not own the item"}
    assert spy.calls == [] and (previews_of(engine, run_id, state=None), item(engine, row["id"])) == before


# -- reuse (S1.4-REUSE) ------------------------------------------------------------------------------------------------

def test_an_intact_committed_preview_is_reused_without_ffmpeg(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    run(preview_ctx(prepare_env))
    (first,) = previews_of(engine, run_id)
    retry_item(prepare_env, run_id, row)
    spy = Spy()
    out = run(preview_ctx(prepare_env), spy)
    assert spy.calls == [] and out["reused"] is True and out["preview"] == first["id"]
    assert previews_of(engine, run_id, state=None) == [first]                      # exactly one row, unchanged
    done = item(engine, row["id"])
    assert (done["preview_state"], done["suggestion_preview_artifact_id"], done["preview_generation"]) == (
        "READY", first["id"], 1)


def test_a_preview_of_another_ffmpeg_build_is_never_reused(prepare_env, clip, monkeypatch):
    """S1.4-KEY: the fingerprint is computed before the reuse lookup; another build renders again under its own key."""
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    run(preview_ctx(prepare_env))
    (first,) = previews_of(engine, run_id)
    retry_item(prepare_env, run_id, row)
    real = ff.fingerprint
    monkeypatch.setattr(pv.ff, "fingerprint", lambda tools: ff.Fingerprint("e" * 64, real(tools).version_line))
    spy = Spy()
    out = run(preview_ctx(prepare_env), spy)
    assert spy.renders() == 1 and out["reused"] is False and out["preview"] != first["id"]
    rows = {r["id"]: r for r in previews_of(engine, run_id)}
    assert set(rows) == {first["id"], out["preview"]}                               # both COMPLETE, each its own key
    assert rows[out["preview"]]["producer_key"] != first["producer_key"]
    assert rows[out["preview"]]["producer"]["ffmpeg_fingerprint_sha256"] == "e" * 64
    assert item(engine, row["id"])["suggestion_preview_artifact_id"] == out["preview"]


def test_an_unreadable_ffmpeg_version_is_ffmpeg_missing(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    monkeypatch.setattr(pv.ff, "fingerprint", lambda tools: None)
    spy = Spy()
    with pytest.raises(PermanentJobError, match="^FFMPEG_MISSING: the FFmpeg build could not be fingerprinted"):
        run(preview_ctx(prepare_env), spy)
    assert spy.calls == []
    nothing_committed(prepare_env, run_id, row["id"])


@pytest.mark.parametrize("damage", ["flip", "truncate", "remove"])
def test_a_broken_committed_preview_is_demoted_and_replaced(prepare_env, clip, damage):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    run(preview_ctx(prepare_env))
    (first,) = previews_of(engine, run_id)
    path = file_of(prepare_env, first)
    if damage == "flip":
        data = bytearray(path.read_bytes())
        data[100] ^= 0xFF
        path.write_bytes(bytes(data))
    elif damage == "truncate":
        path.write_bytes(path.read_bytes()[:-1])
    else:
        path.unlink()
    retry_item(prepare_env, run_id, row)
    spy = Spy()
    out = run(preview_ctx(prepare_env), spy)
    assert spy.renders() == 1 and out["reused"] is False and out["preview"] != first["id"]
    rows = {r["id"]: r for r in previews_of(engine, run_id, state=None)}
    assert rows[first["id"]]["state"] == "FAILED" and rows[out["preview"]]["state"] == "COMPLETE"
    assert rows[out["preview"]]["producer_key"] == first["producer_key"]           # the same logical result
    assert len(previews_of(engine, run_id)) == 1
    assert item(engine, row["id"])["suggestion_preview_artifact_id"] == out["preview"]


def test_a_lost_fence_before_the_demotion_demotes_nothing(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    first_ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(first_ctx.lease, run(first_ctx))                    # as the runner does on a return
    (first,) = previews_of(engine, run_id)
    file_of(prepare_env, first).unlink()
    retry_item(prepare_env, run_id, row)
    ctx = preview_ctx(prepare_env)
    real = pv.artifacts.verify_complete

    def verify_then_lose(*args, **kwargs):
        result = real(*args, **kwargs)
        take_over(prepare_env, ctx)
        return result
    monkeypatch.setattr(pv.artifacts, "verify_complete", verify_then_lose)
    assert run(ctx) == {"skipped": "the fence was lost during the stage"}
    assert previews_of(engine, run_id, state=None) == [first]


# -- FFmpeg failures --------------------------------------------------------------------------------------------------

def test_a_deterministic_ffmpeg_failure_is_render_failed_and_leaves_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    seen = {}

    def failing(exe, args, **kw):
        seen["dir"] = Path(args[-1]).parent
        assert seen["dir"].is_dir()
        return ff.RunResult(1, "", "Invalid data found when processing input\n" + "x" * 5000)
    with pytest.raises(PermanentJobError, match="^PREVIEW_RENDER_FAILED: FFmpeg exit 1") as info:
        run(ctx, Spy(ffmpeg=failing))
    assert len(str(info.value)) < 400                                               # FFmpeg output is not dumped
    assert not seen["dir"].exists()                                                 # the temp output is cleaned
    nothing_committed(prepare_env, run_id, row["id"])
    queue = JobQueue(engine)
    queue.fail(ctx.lease, info.value)                                              # what the runner does
    assert transition.reconcile_fanout(engine) == {"items": [row["id"]], "runs": [(run_id, "PREVIEWS_FAILED")],
                                                   "fanned_in": []}


def test_an_output_that_fails_validation_is_render_failed(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)

    def short(exe, args, **kw):                                                     # a valid file, but one second
        args = list(args)
        args[args.index("-t") + 1] = "1.000000"
        return ff.run(exe, args, **kw)
    with pytest.raises(PermanentJobError, match="^PREVIEW_RENDER_FAILED: the preview length"):
        run(preview_ctx(prepare_env), Spy(ffmpeg=short))
    nothing_committed(prepare_env, run_id, row["id"])


def test_a_timeout_is_transient_and_a_missing_ffmpeg_is_permanent(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    with pytest.raises(TransientJobError, match="timed out"):
        run(ctx, Spy(ffmpeg=lambda *a, **k: ff.RunResult(ff.TIMEOUT_RC, "", "timeout after 1s")))
    nothing_committed(prepare_env, run_id, row["id"])
    monkeypatch.setattr(pv.ff, "locate", lambda _candidates: None)
    with pytest.raises(PermanentJobError, match="^FFMPEG_MISSING: "):
        run(ctx)


def test_a_full_disk_is_retried_once_then_disk_full(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    monkeypatch.setattr(pv._Attempt, "_disk_low", lambda self, need: True)
    with pytest.raises(TransientJobError, match="disk"):
        run(ctx)
    later = JobContext(dataclasses.replace(ctx.lease, attempt=2), ctx.settings, ctx.engine, ctx.worker_uuid,
                       ctx.identity)
    with pytest.raises(PermanentJobError, match="^DISK_FULL: "):
        run(later)
    nothing_committed(prepare_env, run_id, row["id"])


# -- atomicity and fencing (S1.4-COMMIT, S1.4-FENCE) -----------------------------------------------------------------

def test_a_stale_worker_cannot_commit_and_the_newer_attempt_commits_once(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    stale = preview_ctx(prepare_env)
    holder = {}
    spy = Spy(after_probe=lambda: holder.setdefault("newer", take_over(prepare_env, stale)))
    assert run(stale, spy) == {"skipped": "the fence was lost before the commit"}
    assert spy.renders() == 1
    nothing_committed(prepare_env, run_id, row["id"])                              # its moved file was removed
    out = run(holder["newer"])
    assert out["reused"] is False and [r["id"] for r in previews_of(engine, run_id, state=None)] == [out["preview"]]
    assert preview_files(prepare_env, run_id) == [f"{out['preview']}.mp4"]
    assert item(engine, row["id"])["preview_state"] == "READY"


def test_a_job_cancelled_in_the_database_after_ffmpeg_commits_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    spy = Spy(after_probe=lambda: JobQueue(engine).cancel(ctx.lease.job_id))     # the heartbeat has not seen it yet
    assert run(ctx, spy) == {"skipped": "the fence was lost before the commit"}
    nothing_committed(prepare_env, run_id, row["id"])
    assert transition.reconcile_fanout(engine) == {"items": [row["id"]], "runs": [(run_id, "STAGE_CANCELLED")],
                                                   "fanned_in": []}


INSERT_FAULT = "BEFORE INSERT ON artifacts WHEN NEW.artifact_class = 'SUGGESTION_PREVIEW' " \
               "BEGIN SELECT RAISE(ABORT, 'injected fault'); END"
READY_FAULT = "BEFORE UPDATE OF preview_state ON content_items WHEN NEW.preview_state = 'READY' " \
              "BEGIN SELECT RAISE(ABORT, 'injected fault'); END"


@pytest.mark.parametrize("fault", [INSERT_FAULT, READY_FAULT], ids=["the artifact insert", "the item update"])
def test_a_failure_inside_the_commit_leaves_no_impossible_state_and_a_retry_commits_once(prepare_env, clip, fault):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    inject(engine, fault)
    try:
        with pytest.raises(Exception, match="injected fault"):
            run(ctx)
    finally:
        clear(engine)
    assert previews_of(engine, run_id, state=None) == []                           # no row: nothing COMPLETE
    assert item(engine, row["id"])["preview_state"] == "RENDERING"                 # never READY without a row
    (orphan,) = preview_files(prepare_env, run_id)                                 # the moved file: the sweep's
    out = run(ctx)
    assert [r["id"] for r in previews_of(engine, run_id, state=None)] == [out["preview"]]
    assert item(engine, row["id"])["suggestion_preview_artifact_id"] == out["preview"]
    assert orphan != f"{out['preview']}.mp4"


def test_a_move_that_fails_is_transient_and_leaves_nothing(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)

    def locked(_src, _dst, **_kw):
        raise PermissionError("WinError 32")
    monkeypatch.setattr(pv, "move_no_overwrite", locked)
    with pytest.raises(TransientJobError, match="locked"):
        run(ctx)
    nothing_committed(prepare_env, run_id, row["id"])
    assert not attempt_dir(ctx).exists()


def test_a_file_that_disappears_before_the_commit_is_transient(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    real = transition.commit_preview

    def vanish_first(engine, **kw):
        file_of(prepare_env, kw["artifact"]).unlink()
        return real(engine, **kw)
    monkeypatch.setattr(pv.transition, "commit_preview", vanish_first)
    with pytest.raises(TransientJobError, match="disappeared"):
        run(preview_ctx(prepare_env))
    nothing_committed(prepare_env, run_id, row["id"])


def test_a_source_that_changes_before_the_commit_is_transient(prepare_env, clip):
    engine = prepare_env[1]
    run_id, source_id, (row,) = fanned_out(prepare_env, clip)

    def demote_source():
        with write_transaction(engine) as conn:
            conn.execute(update(Artifact.__table__).where(Artifact.id == source_id).values(state="FAILED"))
    with pytest.raises(TransientJobError, match="source changed"):
        run(preview_ctx(prepare_env), Spy(after_probe=demote_source))
    assert previews_of(engine, run_id, state=None) == []


def test_the_commit_names_exactly_one_artifact(prepare_env):
    with pytest.raises(ValueError, match="exactly one"):
        transition.commit_preview(prepare_env[1], run_id="R", account_id="A", item_id="I", generation=0, job_id="J",
                                  token="T", definition=stages.PREVIEW)


# -- cancellation (S1.4-CANCEL) --------------------------------------------------------------------------------------

def test_a_cancel_before_ffmpeg_renders_nothing(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    ctx.cancel.set()
    spy = Spy()
    with pytest.raises(JobCancelled):
        run(ctx, spy)
    assert spy.calls == []
    nothing_committed(prepare_env, run_id, row["id"])


def test_a_cancel_while_ffmpeg_runs_stops_it_and_commits_nothing(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip, [(0, 8 * SECOND)])
    ctx = preview_ctx(prepare_env)
    seen = {}

    def cancelled_mid_render(exe, args, **kw):
        assert kw["cancel"] is ctx.cancel                                            # the job's own event
        ctx.cancel.set()                                                             # lands while FFmpeg runs
        started = time.monotonic()
        result = ff.run(exe, args, **kw)
        seen["elapsed"], seen["rc"] = time.monotonic() - started, result.returncode
        return result
    with pytest.raises(JobCancelled):
        run(ctx, Spy(ffmpeg=cancelled_mid_render))
    assert seen["rc"] == ff.CANCELLED_RC and seen["elapsed"] < 15
    nothing_committed(prepare_env, run_id, row["id"])
    assert not attempt_dir(ctx).exists()


def test_a_cancel_after_ffmpeg_before_the_commit_commits_nothing(prepare_env, clip):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    with pytest.raises(JobCancelled):
        run(ctx, Spy(after_probe=ctx.cancel.set))
    nothing_committed(prepare_env, run_id, row["id"])


def test_a_cancel_after_the_move_removes_the_new_file(prepare_env, clip, monkeypatch):
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    real = pv.move_no_overwrite

    def move_then_cancel(src, dst, **kw):
        real(src, dst, **kw)
        ctx.cancel.set()
    monkeypatch.setattr(pv, "move_no_overwrite", move_then_cancel)
    with pytest.raises(JobCancelled):
        run(ctx)
    nothing_committed(prepare_env, run_id, row["id"])


def test_a_cancel_after_the_commit_keeps_the_committed_preview(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, (row,) = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    out = run(ctx)
    JobQueue(engine).cancel(ctx.lease.job_id)                                       # before queue.complete
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": [run_id]}
    assert [r["id"] for r in previews_of(engine, run_id)] == [out["preview"]]
    assert item(engine, row["id"])["preview_state"] == "READY"


# -- fan-in (S1.4-FANIN) ----------------------------------------------------------------------------------------------

THREE = [(0, 2 * SECOND), (3 * SECOND, 5 * SECOND), (5 * SECOND, 7 * SECOND)]


def test_the_real_worker_renders_every_item_and_maintenance_hands_the_run_to_quality_checks(prepare_env, clip):
    settings, engine, _account = prepare_env
    run_id, _source, items = fanned_out(prepare_env, clip, THREE)
    checkpoint = run_row(engine, run_id)["checkpoint"]
    Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.5).run()
    assert {j["state"] for j in jobs_of(engine, run_id, "s1.preview")} == {"COMPLETED"}
    assert {i["preview_state"] for i in items_of(engine, run_id)} == {"READY"}
    assert len(previews_of(engine, run_id)) == 3
    assert {i["suggestion_preview_artifact_id"] for i in items_of(engine, run_id)} == \
        {r["id"] for r in previews_of(engine, run_id)}
    result = maintenance.run_once(settings, engine)
    assert result["fan_out_runs"] == {"items": [], "runs": [], "fanned_in": [run_id]}
    run_ = run_row(engine, run_id)
    (qa_job,) = jobs_of(engine, run_id, "s1.quality")                              # S1.5-START: exactly one QA job
    assert (run_["state"], run_["stage"], run_["current_job_id"], run_["outcome_code"], run_["finished_at"]) == (
        "RUNNING", "QUALITY_CHECKS", qa_job["id"], None, None)                         # never COMPLETED here
    assert qa_job["idempotency_key"] == stages.QUALITY.key(run_id, 0) and qa_job["state"] == "QUEUED"
    assert run_["checkpoint"] == checkpoint
    jobs = jobs_of(engine, run_id)
    assert {j["stage"] for j in jobs} == {"s1.prepare", "s1.transcribe", "s1.select", "s1.rank", "s1.preview",
                                          "s1.quality"}
    assert maintenance.run_once(settings, engine)["fan_out_runs"] == {"items": [], "runs": [], "fanned_in": []}
    assert run_row(engine, run_id) == run_                                            # idempotent
    assert len(items) == 3 == len(previews_of(engine, run_id))


def test_a_mix_of_ready_and_failed_items_hands_over_its_ready_items(prepare_env, clip):
    _settings, engine, _account = prepare_env
    run_id, _source, items = fanned_out(prepare_env, clip, [(0, 2 * SECOND), (6 * SECOND, 9 * SECOND),
                                                            (3 * SECOND, 5 * SECOND)])
    queue = JobQueue(engine)
    for _ in items:
        ctx = preview_ctx(prepare_env)
        try:
            queue.complete(ctx.lease, run(ctx))
        except PermanentJobError as exc:                                             # the item past the source
            queue.fail(ctx.lease, exc)
    bad = next(i for i in items if i["source_end_us"] == 9 * SECOND)
    assert transition.reconcile_fanout(engine) == {"items": [bad["id"]], "runs": [], "fanned_in": [run_id]}
    assert [i["preview_state"] for i in items_of(engine, run_id)] == ["READY", "FAILED", "READY"]
    assert run_row(engine, run_id)["stage"] == "QUALITY_CHECKS"


def test_a_cancelled_item_beside_ready_ones_is_failed_and_the_run_handed_over(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, items = fanned_out(prepare_env, clip, THREE[:2])
    JobQueue(engine).cancel(items[1]["preview_job_id"])
    ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(ctx.lease, run(ctx))
    assert transition.reconcile_fanout(engine) == {"items": [items[1]["id"]], "runs": [], "fanned_in": [run_id]}


def test_a_run_with_an_open_item_waits(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, items = fanned_out(prepare_env, clip, THREE[:2])
    ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(ctx.lease, run(ctx))
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}
    set_job(engine, next(i for i in items_of(engine, run_id) if i["preview_state"] == "PENDING")["preview_job_id"],
            "RUNNING")
    assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}
    assert run_row(engine, run_id)["stage"] == "PREPARING_PREVIEWS"


def test_every_item_failing_still_ends_previews_failed(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, items = fanned_out(prepare_env, clip, [(6 * SECOND, 9 * SECOND), (7 * SECOND, 10 * SECOND)])
    queue = JobQueue(engine)
    for _ in items:
        ctx = preview_ctx(prepare_env)
        with pytest.raises(PermanentJobError) as info:
            run(ctx)
        queue.fail(ctx.lease, info.value)
    assert transition.reconcile_fanout(engine) == {"items": sorted(i["id"] for i in items),
                                                   "runs": [(run_id, "PREVIEWS_FAILED")], "fanned_in": []}
    assert run_row(engine, run_id)["stage"] == "PREPARING_PREVIEWS"


def test_the_fan_in_never_touches_a_run_outside_fan_out(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _source, _items = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(ctx.lease, run(ctx))
    with write_transaction(engine) as conn:
        conn.execute(update(transition._run).where(transition._run.c.id == run_id).values(current_job_id=new_ulid()))
    assert transition.reconcile_fanout(engine)["fanned_in"] == []
    assert run_row(engine, run_id)["stage"] == "PREPARING_PREVIEWS"


def test_repeated_maintenance_hands_a_run_to_quality_checks_once_and_never_loses_it(prepare_env, clip):
    """ChatGPT S1.4 adjudication, at the S1.5 boundary: the run at QUALITY_CHECKS behind its one QA job is neither a
    serial run behind a dead job (never STAGE_LOST) nor in fan-out again, however often maintenance runs."""
    settings, engine, _account = prepare_env
    run_id, _source, _items = fanned_out(prepare_env, clip, THREE[:2])
    Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.5).run()
    assert maintenance.run_once(settings, engine)["fan_out_runs"]["fanned_in"] == [run_id]
    parked = run_row(engine, run_id)
    (qa_job,) = jobs_of(engine, run_id, "s1.quality")
    assert (parked["state"], parked["stage"], parked["current_job_id"], parked["outcome_code"]) == (
        "RUNNING", "QUALITY_CHECKS", qa_job["id"], None)
    for _ in range(3):
        result = maintenance.run_once(settings, engine)
        assert result["closed_runs"] == [] and result["fan_out_runs"] == {"items": [], "runs": [], "fanned_in": []}
    assert transition.reconcile_serial(engine) == []
    assert run_row(engine, run_id) == parked and len(jobs_of(engine, run_id, "s1.quality")) == 1
