"""S1.5: the s1.quality stage, its hand-over from the preview fan-in, the per-item result and the run's outcome, on the
real queue, fence, rows, files and FFmpeg (DECISIONS S1.5-*).

Runs come from the S1.4 harness (real fan-out, real s1.preview renders). A preview that breaks a rule is either rendered
from a source that breaks it (black, silent) or a committed preview whose file is replaced by generated media with its
row's size and sha256 updated: a committed artifact that is intact but violates the contract, which is what QA judges."""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path

import pytest
from sqlalchemy import insert, select, update
from test_pipeline_prepare import env as prepare_env  # noqa: F401  (fixture)
from test_pipeline_prepare import jobs_of, leased_ctx, no_ffmpeg, run_row, tools_or_skip
from test_pipeline_preview import ONE, SECOND, THREE, VERSION_TEXT, _binary, fanned_out, file_of, preview_ctx
from test_pipeline_preview import clip  # noqa: F401  (fixture)
from test_pipeline_preview import run as render
from test_pipeline_rank import items_of, set_job, take_over

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import maintenance, stages, transition
from factory.backend.pipeline import quality as qa
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.runner import Worker

ENC = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]


def _make(tools, path: Path, args: list[str]) -> Path:
    result = ff.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-y", *args, str(path)], timeout=120)
    assert result.ok, result.stderr
    return path


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    """Owned generated test media: sources that break a rule, and stand-in preview files (720x1280 at 30 fps, 2 s)."""
    from factory.backend.settings import Settings

    tools = ff.locate(Settings().ffmpeg_candidates())
    if tools is None or tools.ffprobe is None:
        no_ffmpeg()
    d = tmp_path_factory.mktemp("quality media")
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=8:sample_rate=48000"]
    v2 = ["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=2"]
    a2 = ["-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=48000"]
    out = {
        "black source": _make(tools, d / "black.mp4", ["-f", "lavfi", "-i", "color=black:size=640x360:rate=25:duration=8",
                                                       *tone, *ENC]),
        "silent source": _make(tools, d / "silent.mp4", ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=8",
                                                         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "8",
                                                         *ENC]),
        "no audio": _make(tools, d / "noaudio.mp4", [*v2, "-c:v", "libx264", "-pix_fmt", "yuv420p"]),
        "no video": _make(tools, d / "novideo.mp4", [*a2, "-c:a", "aac"]),
        "too short": _make(tools, d / "short.mp4", ["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=1",
                                                    "-f", "lavfi", "-i", "sine=duration=1:sample_rate=48000", *ENC]),
        "other size": _make(tools, d / "small.mp4", ["-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=2",
                                                     *a2, *ENC]),
        "other rate": _make(tools, d / "rate.mp4", ["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25:duration=2",
                                                    *a2, *ENC]),
    }
    good = _make(tools, d / "good.mp4", [*v2, *a2, *ENC])
    data = bytearray(good.read_bytes())
    for i in range(len(data) // 3, len(data) // 3 + 4000):                          # the coded picture data, not moov
        data[i] ^= 0x55
    corrupt = d / "corrupt.mp4"
    corrupt.write_bytes(bytes(data))
    out["corrupt"] = corrupt
    return out


# -- harness -----------------------------------------------------------------------------------------------------------

def at_quality(env, source, ranges=ONE, *, fail_ranks=()):
    """A run whose previews were rendered by the real s1.preview stage (ranks in ``fail_ranks`` fail it, as the runner
    would record), handed over by the real fan-in: its s1.quality job leased and started. Returns (run id, items, ctx)."""
    _settings, engine, _account = env
    run_id, _source, _items = fanned_out(env, source, ranges)
    queue = JobQueue(engine)
    for _ in ranges:
        ctx = preview_ctx(env)
        rank = next(i["rank"] for i in items_of(engine, run_id) if i["id"] == ctx.lease.payload["content_item_id"])
        if rank in fail_ranks:
            queue.fail(ctx.lease, PermanentJobError("PREVIEW_RENDER_FAILED: test"))
        else:
            queue.complete(ctx.lease, render(ctx))
    assert transition.reconcile_fanout(engine)["fanned_in"] == [run_id]
    ctx = leased_ctx(env[0], engine)
    assert ctx.lease.stage == "s1.quality" and run_row(engine, run_id)["current_job_id"] == ctx.lease.job_id
    return run_id, items_of(engine, run_id), ctx


class Spy:
    """Deps.run: records the tool calls and runs the real ones; ``after`` runs after the call whose tool name matches."""

    def __init__(self, *, before=None, after=None, fake=None):
        self.calls: list[tuple[str, list[str]]] = []
        self.before, self.after, self.fake = before or {}, after or {}, fake or {}

    def __call__(self, exe, args, **kw):
        name = Path(exe).stem
        self.calls.append((name, list(args)))
        if name in self.before:
            self.before[name]()
        result = self.fake[name](exe, args, **kw) if name in self.fake else ff.run(exe, args, **kw)
        if name in self.after:
            self.after[name]()
        return result


def check(ctx, spy=None):
    return qa.run_stage(ctx, qa.Deps(run=spy or Spy()))


def item(engine, item_id):
    with engine.connect() as c:
        return dict(c.execute(select(ContentItem.__table__).where(ContentItem.id == item_id)).mappings().one())


def artifact(engine, artifact_id):
    with engine.connect() as c:
        return dict(c.execute(select(Artifact.__table__).where(Artifact.id == artifact_id)).mappings().one())


def replace_preview(env, row, media_file: Path):
    """The committed preview of ``row`` now holds ``media_file``'s bytes, its row their size and sha256 (intact, G2)."""
    preview = artifact(env[1], row["suggestion_preview_artifact_id"])
    data = media_file.read_bytes()
    file_of(env, preview).write_bytes(data)
    with write_transaction(env[1]) as conn:
        conn.execute(update(Artifact.__table__).where(Artifact.id == preview["id"]).values(
            size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest()))


def technical(engine, item_id):
    (record,) = item(engine, item_id)["suggestion_qa_findings"]
    return record


def no_results(engine, run_id):
    assert {i["suggestion_qa_state"] for i in items_of(engine, run_id)} == {"PENDING"}


# -- registration and the hand-over (S1.5-STAGE, S1.5-START) ---------------------------------------------------------

def test_the_stage_is_registered_as_the_last_serial_stage():
    handlers = load_handlers()
    assert handlers["s1.quality"] is qa.quality_checks
    assert stages.QUALITY.job_stage == "s1.quality" and stages.QUALITY.run_stage == "QUALITY_CHECKS"
    assert stages.QUALITY.next_stage is None and stages.QUALITY.fan_out is None
    assert stages.QUALITY.resource_class is ResourceClass.CPU
    assert stages.QUALITY.key("R" * 26, 2) == "s1:quality:" + "R" * 26 + ":g2"
    assert stages.DETERMINISTIC_CHAIN[-1] is stages.QUALITY


def test_the_fan_in_hands_the_run_to_exactly_one_quality_job(prepare_env, clip):
    _settings, engine, account_id = prepare_env
    run_id, _items, ctx = at_quality(prepare_env, clip)
    (job,) = jobs_of(engine, run_id, "s1.quality")
    assert job["id"] == ctx.lease.job_id and job["idempotency_key"] == stages.QUALITY.key(run_id, 0)
    assert job["payload"] == {"run_id": run_id, "account_id": account_id, "generation": 0}
    assert job["resource_class"] == "CPU"
    for _ in range(3):                                                             # repeated maintenance: no second job
        assert transition.reconcile_fanout(engine) == {"items": [], "runs": [], "fanned_in": []}
    assert len(jobs_of(engine, run_id, "s1.quality")) == 1


def test_a_run_s1_4_parked_without_a_job_is_handed_over(prepare_env, clip):
    _settings, engine, _account = prepare_env
    run_id, _source, _items = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(ctx.lease, render(ctx))
    with write_transaction(engine) as conn:                                        # what S1.4's fan-in left behind
        conn.execute(update(transition._run).where(transition._run.c.id == run_id).values(stage="QUALITY_CHECKS"))
    assert transition.reconcile_fanout(engine)["fanned_in"] == [run_id]
    (job,) = jobs_of(engine, run_id, "s1.quality")
    assert run_row(engine, run_id)["current_job_id"] == job["id"]


def test_an_existing_quality_key_is_never_handed_back(prepare_env, clip):
    _settings, engine, account_id = prepare_env
    run_id, _source, _items = fanned_out(prepare_env, clip)
    ctx = preview_ctx(prepare_env)
    JobQueue(engine).complete(ctx.lease, render(ctx))
    from factory.backend.jobs.queue import JobSpec, enqueue_in
    with write_transaction(engine) as conn:                                        # a key already used (contract breach)
        enqueue_in(conn, JobSpec(stage="s1.quality", resource_class=ResourceClass.CPU, payload={},
                                 idempotency_key=stages.QUALITY.key(run_id, 0), pipeline_id=run_id,
                                 account_id=account_id))
    assert transition.reconcile_fanout(engine)["fanned_in"] == []
    run_ = run_row(engine, run_id)
    assert (run_["stage"], run_["current_job_id"]) == ("PREPARING_PREVIEWS", None)


# -- PASS on real media ------------------------------------------------------------------------------------------------

def test_a_valid_preview_passes_and_the_run_completes(prepare_env, clip):
    settings, engine, _account = prepare_env
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    preview_before = artifact(engine, row["suggestion_preview_artifact_id"])
    bytes_before = file_of(prepare_env, preview_before).read_bytes()
    out = check(ctx)
    assert out["state"] == "COMPLETED" and out["results"] == {row["id"]: "PASS"} and out["reused"] == []
    done = item(engine, row["id"])
    assert done["suggestion_qa_state"] == "PASS"
    record = technical(engine, row["id"])
    tools = tools_or_skip(settings)
    ffmpeg_fp, ffprobe_fp = ff.fingerprint(tools, "ffmpeg"), ff.fingerprint(tools, "ffprobe")
    assert record == {
        "layer": "technical", "algo": "s1.qa/2", "qa_identity": qa.qa_identity(ffmpeg_fp.sha256, ffprobe_fp.sha256),
        "ffmpeg_fingerprint_sha256": ffmpeg_fp.sha256, "ffprobe_fingerprint_sha256": ffprobe_fp.sha256,
        "preview_artifact_id": preview_before["id"], "preview_sha256": preview_before["sha256"], "result": "PASS",
        "reasons": [], "metrics": record["metrics"]}
    m = record["metrics"]
    assert (m["width"], m["height"], m["fps"], m["expected_duration_us"]) == (720, 1280, "30/1", 2 * SECOND)
    assert abs(m["video_duration_us"] - 2 * SECOND) <= 100_000 and abs(m["audio_duration_us"] - 2 * SECOND) <= 100_000
    assert m["black_us"] == 0 and m["max_volume_db_x10"] > -600
    assert all(type(v) is int for k, v in m.items() if k != "fps")
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["stage"], run_["outcome_code"]) == ("COMPLETED", "QUALITY_CHECKS", None)
    assert run_["finished_at"] is not None and "quality_s" in run_["stage_timings"]
    # QA only read the preview: row, bytes, range and rank are untouched.
    assert artifact(engine, preview_before["id"]) == preview_before
    assert file_of(prepare_env, preview_before).read_bytes() == bytes_before
    assert (done["source_start_us"], done["source_end_us"], done["rank"], done["preview_state"]) == (
        row["source_start_us"], row["source_end_us"], row["rank"], "READY")


def attempt_for(ctx, run_id):
    """The stage's own checker for this run, with the real tools and identity (no job, no commit)."""
    attempt = qa._Attempt(ctx, qa.Deps(), run_row(ctx.engine, run_id))
    attempt.tools = ff.locate(ctx.settings.ffmpeg_candidates())
    attempt.fingerprints = (ff.fingerprint(attempt.tools).sha256, ff.fingerprint(attempt.tools, "ffprobe").sha256)
    attempt.identity = qa.qa_identity(*attempt.fingerprints)
    return attempt


def test_the_result_is_deterministic(prepare_env, clip):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    check(ctx)
    committed = technical(engine, row["id"])
    attempt = attempt_for(ctx, run_id)
    preview = artifact(engine, row["suggestion_preview_artifact_id"])
    first, second = attempt._check(row, preview), attempt._check(row, preview)
    assert first == second == ("PASS", committed)


# -- each hard failure on real media (S1.5-CHECKS) ---------------------------------------------------------------------

@pytest.mark.parametrize("name,reasons", [
    ("no audio", ["AUDIO_STREAM_MISSING"]), ("no video", ["VIDEO_STREAM_MISSING"]),
    ("too short", ["DURATION_MISMATCH"]), ("other size", ["MEDIA_FORMAT_MISMATCH"]),
    ("other rate", ["MEDIA_FORMAT_MISMATCH"]), ("corrupt", ["CORRUPT_MEDIA"])])
def test_a_preview_that_breaks_a_rule_fails_with_exactly_its_reason(prepare_env, clip, media, name, reasons):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    replace_preview(prepare_env, row, media[name])
    out = check(ctx)
    assert out["results"] == {row["id"]: "FAIL"} and out["state"] == "FAILED"
    record = technical(engine, row["id"])
    assert (record["result"], record["reasons"]) == ("FAIL", reasons)
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"]) == ("FAILED", "QUALITY_CHECKS_FAILED")


@pytest.mark.parametrize("source,reason", [("black source", "BLACK_OUTPUT"), ("silent source", "SILENT_AUDIO")])
def test_a_preview_rendered_from_a_broken_source_fails(prepare_env, media, source, reason):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, media[source])
    assert check(ctx)["results"] == {row["id"]: "FAIL"}
    record = technical(engine, row["id"])
    assert record["reasons"] == [reason]
    if reason == "BLACK_OUTPUT":
        assert record["metrics"]["black_us"] * 100 >= record["metrics"]["video_duration_us"] * 95
    else:
        peak = record["metrics"]["max_volume_db_x10"]
        assert peak is None or peak <= -600


def _integrity_answers(answer):
    """Deps.run: the integrity pass answers ``answer``; every other call is the real tool."""
    def run(exe, args, **kw):
        return answer if "-loglevel" in args else ff.run(exe, args, **kw)
    return run


@pytest.mark.parametrize("answer,result,reasons", [
    (ff.RunResult(1, "", ""), "FAIL", ["CORRUPT_MEDIA"]),                         # a non-zero exit
    (ff.RunResult(0, "", "[h264] something\n"), "FAIL", ["CORRUPT_MEDIA"]),       # rc 0 + error-level output
    (ff.RunResult(0, "", ""), "PASS", [])])                                        # clean: the analysis runs
def test_the_integrity_pass_alone_decides_corrupt_media(prepare_env, clip, answer, result, reasons):
    engine = prepare_env[1]
    _run_id, (row,), ctx = at_quality(prepare_env, clip)
    spy = Spy(fake={"ffmpeg": _integrity_answers(answer)})
    assert check(ctx, spy)["results"] == {row["id"]: result}
    assert technical(engine, row["id"])["reasons"] == reasons
    analysed = any("-loglevel" not in args for name, args in spy.calls if name == "ffmpeg")
    assert analysed is (result == "PASS")                                          # no analysis of corrupt media


def test_the_integrity_verdict_is_the_same_every_time_for_the_same_committed_preview(prepare_env, clip, media):
    """PR #24 Windows CI: the same corrupt file was once judged intact. The integrity pass on the same committed
    previews, repeated in one process with no fixture regeneration: the corrupt one always, the valid one never."""
    engine = prepare_env[1]
    tools = tools_or_skip(prepare_env[0])
    _run_id, items, _ctx = at_quality(prepare_env, clip, THREE[:2])
    replace_preview(prepare_env, items[0], media["corrupt"])
    corrupt = file_of(prepare_env, artifact(engine, items[0]["suggestion_preview_artifact_id"]))
    valid = file_of(prepare_env, artifact(engine, items[1]["suggestion_preview_artifact_id"]))
    verdicts = [qa.integrity_ok(ff.run(tools.ffmpeg, qa.integrity_args(corrupt, video=True, audio=True), timeout=120))
                for _ in range(10)]
    assert verdicts == [False] * 10, verdicts
    verdicts = [qa.integrity_ok(ff.run(tools.ffmpeg, qa.integrity_args(valid, video=True, audio=True), timeout=120))
                for _ in range(5)]
    assert verdicts == [True] * 5, verdicts


def test_an_analysis_failure_after_a_clean_integrity_pass_is_transient(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    fake = {"ffmpeg": lambda exe, args, **kw: ff.run(exe, args, **kw) if "-loglevel" in args
            else ff.RunResult(1, "", "")}
    with pytest.raises(TransientJobError, match="clean integrity pass"):
        check(ctx, Spy(fake=fake))
    no_results(engine, run_id)


# -- the exact preview and its integrity (S1.5-INPUT) ------------------------------------------------------------------

@pytest.mark.parametrize("damage,reason", [("remove", "PREVIEW_MISSING"), ("flip", "PREVIEW_CORRUPTED"),
                                           ("truncate", "PREVIEW_CORRUPTED"), ("demote", "PREVIEW_MISSING"),
                                           ("unlinked", "PREVIEW_MISSING")])
def test_a_missing_or_damaged_preview_is_an_error_and_is_never_repaired(prepare_env, clip, damage, reason):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    preview = artifact(engine, row["suggestion_preview_artifact_id"])
    path = file_of(prepare_env, preview)
    if damage == "remove":
        path.unlink()
    elif damage == "flip":
        data = bytearray(path.read_bytes())
        data[200] ^= 0xFF
        path.write_bytes(bytes(data))
    elif damage == "truncate":
        path.write_bytes(path.read_bytes()[:-1])
    elif damage == "demote":
        with write_transaction(engine) as conn:
            conn.execute(update(Artifact.__table__).where(Artifact.id == preview["id"]).values(state="FAILED"))
    else:                                                                          # the row no longer names the item
        with write_transaction(engine) as conn:
            conn.execute(update(Artifact.__table__).where(Artifact.id == preview["id"]).values(
                content_item_id=None))
    before = (artifact(engine, preview["id"]), path.read_bytes() if path.exists() else None)
    spy = Spy()
    out = check(ctx, spy)
    assert out["results"] == {row["id"]: "ERROR"} and out["state"] == "FAILED"
    assert technical(engine, row["id"])["reasons"] == [reason]
    assert spy.calls == []                                                         # nothing probed or decoded
    assert (artifact(engine, preview["id"]), path.read_bytes() if path.exists() else None) == before
    assert len([r for r in jobs_of(engine, run_id) if r["stage"] == "s1.preview"]) == 1   # no re-render


def test_only_the_item_s_own_preview_is_read_never_another_complete_one(prepare_env, clip, media):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    own = artifact(engine, row["suggestion_preview_artifact_id"])
    other_id = new_ulid()                                                          # a newer COMPLETE preview, same item
    data = media["no audio"].read_bytes()
    rel = f"runs/{run_id}/{other_id}.mp4"
    other_path = file_of(prepare_env, {"rel_path": rel})
    other_path.write_bytes(data)
    with write_transaction(engine) as conn:
        conn.execute(insert(Artifact.__table__).values(
            {**own, "id": other_id, "rel_path": rel, "producer_key": "x" * 64, "sha256": hashlib.sha256(data).hexdigest(),
             "size_bytes": len(data)}))
    spy = Spy()
    assert check(ctx, spy)["results"] == {row["id"]: "PASS"}
    assert technical(engine, row["id"])["preview_artifact_id"] == own["id"]
    assert all(str(other_path) not in args for _name, args in spy.calls)


def test_a_job_naming_another_account_fails_the_run_without_results(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    other = JobContext(dataclasses.replace(ctx.lease, payload={**ctx.lease.payload, "account_id": new_ulid()}),
                       ctx.settings, engine, ctx.worker_uuid, ctx.identity)
    assert check(other)["outcome"] == "RUN_CONFIG_INVALID"
    no_results(engine, run_id)
    assert (run_row(engine, run_id)["state"], run_row(engine, run_id)["outcome_code"]) == ("FAILED", "RUN_CONFIG_INVALID")


def test_another_run_s_job_writes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    stranger = JobContext(dataclasses.replace(ctx.lease, payload={**ctx.lease.payload, "run_id": new_ulid()}),
                          ctx.settings, engine, ctx.worker_uuid, ctx.identity)
    assert check(stranger) == {"skipped": "this attempt does not own the run"}
    no_results(engine, run_id)


def test_missing_tools_or_an_unreadable_build_fail_the_run_ffmpeg_missing(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    monkeypatch.setattr(qa.ff, "fingerprint", lambda tools, tool="ffmpeg": None if tool == "ffprobe" else
                        ff.Fingerprint("f" * 64, "ffmpeg version x"))
    assert check(ctx)["outcome"] == "FFMPEG_MISSING"
    no_results(engine, run_id)


# -- mixed, all failed, preview-failed items (S1.5-COMMIT) ------------------------------------------------------------

def test_a_mix_of_pass_and_fail_completes_with_its_passed_items(prepare_env, clip, media):
    engine = prepare_env[1]
    run_id, items, ctx = at_quality(prepare_env, clip, THREE)
    replace_preview(prepare_env, items[1], media["no audio"])
    out = check(ctx)
    assert [out["results"][i["id"]] for i in items] == ["PASS", "FAIL", "PASS"]
    assert [i["suggestion_qa_state"] for i in items_of(engine, run_id)] == ["PASS", "FAIL", "PASS"]
    assert (run_row(engine, run_id)["state"], run_row(engine, run_id)["outcome_code"]) == ("COMPLETED", None)


def test_no_passed_item_fails_the_run_quality_checks_failed(prepare_env, clip, media):
    engine = prepare_env[1]
    run_id, items, ctx = at_quality(prepare_env, clip, THREE[:2])
    replace_preview(prepare_env, items[0], media["no video"])
    file_of(prepare_env, artifact(engine, items[1]["suggestion_preview_artifact_id"])).unlink()
    out = check(ctx)
    assert [out["results"][i["id"]] for i in items] == ["FAIL", "ERROR"]
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["outcome_code"], run_["finished_at"] is not None) == (
        "FAILED", "QUALITY_CHECKS_FAILED", True)


def test_items_whose_preview_failed_are_not_checked(prepare_env, clip):
    engine = prepare_env[1]
    run_id, items, ctx = at_quality(prepare_env, clip, THREE, fail_ranks=(2,))
    out = check(ctx)
    assert set(out["results"]) == {items[0]["id"], items[2]["id"]}
    assert [(i["preview_state"], i["suggestion_qa_state"]) for i in items_of(engine, run_id)] == [
        ("READY", "PASS"), ("FAILED", "PENDING"), ("READY", "PASS")]
    assert run_row(engine, run_id)["state"] == "COMPLETED"


# -- reuse and idempotency (S1.5-REUSE) --------------------------------------------------------------------------------

def test_a_retry_keeps_committed_results_and_creates_no_second_job_or_result(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, items, ctx = at_quality(prepare_env, clip, THREE[:2])
    real = transition.finish_quality
    calls = {"n": 0}

    def busy_once(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransientJobError("database is locked")
        return real(*args, **kwargs)
    monkeypatch.setattr(qa.transition, "finish_quality", busy_once)
    with pytest.raises(TransientJobError):
        check(ctx)
    committed = [dict(i) for i in items_of(engine, run_id)]
    assert {i["suggestion_qa_state"] for i in committed} == {"PASS"}
    spy = Spy()
    out = check(ctx, spy)                                                          # the retry of the same job
    assert spy.calls == [] and sorted(out["reused"]) == sorted(i["id"] for i in items)
    assert [i["suggestion_qa_findings"] for i in items_of(engine, run_id)] == [i["suggestion_qa_findings"]
                                                                               for i in committed]
    assert out["state"] == "COMPLETED" and len(jobs_of(engine, run_id, "s1.quality")) == 1


def test_a_committed_error_stays_final_on_a_retry_even_if_the_preview_comes_back(prepare_env, clip, monkeypatch):
    """Astra review (S1.5): an ERROR is a committed result like a FAIL; a retry of the same job never replaces it."""
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    path = file_of(prepare_env, artifact(engine, row["suggestion_preview_artifact_id"]))
    kept = path.read_bytes()
    path.unlink()
    with monkeypatch.context() as mp:
        mp.setattr(qa.transition, "finish_quality", lambda *a, **k: (_ for _ in ()).throw(TransientJobError("busy")))
        with pytest.raises(TransientJobError):
            check(ctx)
    assert item(engine, row["id"])["suggestion_qa_state"] == "ERROR"
    path.write_bytes(kept)                                                         # the file is back before the retry
    spy = Spy()
    out = check(ctx, spy)
    assert spy.calls == [] and out["reused"] == [row["id"]] and out["results"] == {row["id"]: "ERROR"}
    assert technical(engine, row["id"])["reasons"] == ["PREVIEW_MISSING"]
    assert (run_row(engine, run_id)["state"], run_row(engine, run_id)["outcome_code"]) == (
        "FAILED", "QUALITY_CHECKS_FAILED")


def test_another_tool_build_checks_again_under_its_own_identity(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    real = ff.fingerprint
    with monkeypatch.context() as mp:
        mp.setattr(qa.transition, "finish_quality", lambda *a, **k: (_ for _ in ()).throw(TransientJobError("busy")))
        with pytest.raises(TransientJobError):
            check(ctx)
    first = technical(engine, row["id"])
    monkeypatch.setattr(qa.ff, "fingerprint", lambda tools, tool="ffmpeg": ff.Fingerprint(
        "e" * 64, "ffmpeg version patched") if tool == "ffmpeg" else real(tools, tool))
    spy = Spy()
    out = check(ctx, spy)
    second = technical(engine, row["id"])
    assert spy.calls and out["reused"] == [] and second["qa_identity"] != first["qa_identity"]
    assert second["ffmpeg_fingerprint_sha256"] == "e" * 64 and out["state"] == "COMPLETED"


def test_s1_qa_2_makes_the_decoder_error_detection_explicit_and_changes_the_identity(monkeypatch):
    """S1.5-QA2: the decode flags are in the input scope (before -i) and the identity is not the s1.qa/1 one."""
    args = qa.integrity_args(Path("p.mp4"), video=True, audio=True)
    flags = args.index("-err_detect")
    assert args[flags + 1] == "bitstream+buffer+explode" and flags < args.index("-i") and "-xerror" in args
    assert args[args.index("-loglevel") + 1] == "error"
    assert qa.QA_ALGO == "s1.qa/2" and qa.PROFILE["err_detect"] == "bitstream+buffer+explode"
    current = qa.qa_identity("a" * 64, "b" * 64)
    monkeypatch.setattr(qa, "QA_ALGO", "s1.qa/1")
    monkeypatch.setattr(qa, "PROFILE", {k: v for k, v in qa.PROFILE.items() if k != "err_detect"})
    assert qa.qa_identity("a" * 64, "b" * 64) != current                            # the s1.qa/1 identity


def test_a_result_of_another_qa_identity_is_never_reused_and_never_rewritten_in_place(prepare_env, clip, media):
    """S1.5-REUSE under S1.5-QA2: a committed s1.qa/1 result (even an ERROR) is checked again under s1.qa/2."""
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    replace_preview(prepare_env, row, media["corrupt"])
    old = {"layer": "technical", "algo": "s1.qa/1", "qa_identity": "1" * 64, "ffmpeg_fingerprint_sha256": "f" * 64,
           "ffprobe_fingerprint_sha256": "f" * 64, "preview_artifact_id": row["suggestion_preview_artifact_id"],
           "preview_sha256": artifact(engine, row["suggestion_preview_artifact_id"])["sha256"], "result": "PASS",
           "reasons": [], "metrics": {}}
    with write_transaction(engine) as conn:                                        # the wrong PASS s1.qa/1 gave on 6.1
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == row["id"]).values(
            suggestion_qa_state="PASS", suggestion_qa_findings=[old]))
    spy = Spy()
    out = check(ctx, spy)
    assert spy.calls and out["reused"] == [] and out["results"] == {row["id"]: "FAIL"}
    record = technical(engine, row["id"])
    assert (record["algo"], record["reasons"]) == ("s1.qa/2", ["CORRUPT_MEDIA"]) and record["qa_identity"] != "1" * 64


def test_the_identity_commits_the_algorithm_the_profile_and_both_tools(monkeypatch):
    base = qa.qa_identity("a" * 64, "b" * 64)
    assert base == qa.qa_identity("a" * 64, "b" * 64)
    assert base != qa.qa_identity("c" * 64, "b" * 64) and base != qa.qa_identity("a" * 64, "c" * 64)
    monkeypatch.setattr(qa, "PROFILE", {**qa.PROFILE, "black_min_percent": 90})
    assert qa.qa_identity("a" * 64, "b" * 64) != base
    monkeypatch.setattr(qa, "QA_ALGO", "s1.qa/2")
    assert qa.qa_identity("a" * 64, "b" * 64) != base


def test_the_real_ffprobe_has_its_own_fingerprint(prepare_env):
    tools = tools_or_skip(prepare_env[0])
    probe = ff.fingerprint(tools, "ffprobe")
    assert probe is not None and probe.version_line.startswith("ffprobe version ")
    assert probe.sha256 != ff.fingerprint(tools, "ffmpeg").sha256
    assert ff.encoding_binary(tools.ffprobe, "ffprobe") is not None
    with pytest.raises(ValueError):
        ff.fingerprint(tools, "ffplay")


def test_a_shim_for_ffprobe_must_name_an_ffprobe(tmp_path, monkeypatch):
    shim = _binary(tmp_path / "bin", b"MZ shim " + "--shimgen-help".encode("utf-16-le"))
    target = tmp_path / "lib" / f"ffprobe{ff.EXE}"
    target.parent.mkdir()
    target.write_bytes(b"MZ the real ffprobe")
    report = f"[shim]: Set up Shim to run with the following parameters:\n  path to executable: {target}\n"
    texts = {"--shimgen-noop": report}
    monkeypatch.setattr(ff, "run", lambda exe, args, **kw: ff.RunResult(
        0, texts.get(args[0], VERSION_TEXT.replace("ffmpeg version", "ffprobe version")), ""))
    assert ff.encoding_binary(shim.ffmpeg, "ffprobe") == target.resolve()
    assert ff.encoding_binary(shim.ffmpeg, "ffmpeg") is None                        # an ffprobe is not an ffmpeg


# -- fencing (S1.5-COMMIT) -------------------------------------------------------------------------------------------

def test_a_stale_worker_cannot_record_a_result_and_the_newer_attempt_does(prepare_env, clip):
    engine = prepare_env[1]
    run_id, (row,), stale = at_quality(prepare_env, clip)
    holder = {}
    spy = Spy(after={"ffmpeg": lambda: "newer" in holder or holder.update(newer=take_over(prepare_env, stale))})
    assert check(stale, spy) == {"skipped": "the fence was lost during the stage"}
    assert "-loglevel" in spy.calls[1][1]                                        # taken over after the integrity pass
    no_results(engine, run_id)
    out = check(holder["newer"])
    assert out["state"] == "COMPLETED" and item(engine, row["id"])["suggestion_qa_state"] == "PASS"


def test_a_stale_worker_cannot_finish_the_run(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, (row,), stale = at_quality(prepare_env, clip)
    real = transition.record_quality
    holder = {}

    def record_then_lose(*args, **kwargs):
        done = real(*args, **kwargs)
        holder["newer"] = take_over(prepare_env, stale)
        return done
    monkeypatch.setattr(qa.transition, "record_quality", record_then_lose)
    assert check(stale) == {"skipped": "the fence was lost before the finish"}
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["finished_at"]) == ("RUNNING", None)
    assert item(engine, row["id"])["suggestion_qa_state"] == "PASS"                 # its legitimate result stays


def test_record_quality_refuses_an_item_that_changed_and_an_unknown_state(prepare_env, clip):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    with pytest.raises(ValueError):
        transition.record_quality(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                  item_id=row["id"], preview_artifact_id=row["suggestion_preview_artifact_id"],
                                  state="MAYBE", findings=[])
    with pytest.raises(RuntimeError, match="no longer READY"):
        transition.record_quality(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                  item_id=row["id"], preview_artifact_id=new_ulid(), state="PASS", findings=[])
    no_results(engine, run_id)


# -- cancellation (S1.5-CANCEL) ----------------------------------------------------------------------------------------

def test_a_cancel_before_the_analysis_writes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    ctx.cancel.set()
    spy = Spy()
    with pytest.raises(JobCancelled):
        check(ctx, spy)
    assert spy.calls == [] and run_row(engine, run_id)["state"] == "RUNNING"
    no_results(engine, run_id)


def test_a_cancel_while_the_decode_runs_stops_it_and_writes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    seen = {}

    def cancelled_decode(exe, args, **kw):
        assert kw["cancel"] is ctx.cancel
        assert args[args.index("-loglevel") + 1] == "error"                        # the integrity pass, first
        looped = list(args)
        looped[looped.index("-i"):looped.index("-i")] = ["-stream_loop", "-1"]    # a decode that never ends by itself
        ctx.cancel.set()
        result = ff.run(exe, looped, **kw)
        seen["rc"] = result.returncode
        return result
    with pytest.raises(JobCancelled):
        check(ctx, Spy(fake={"ffmpeg": cancelled_decode}))
    assert seen["rc"] == ff.CANCELLED_RC
    no_results(engine, run_id)


def test_a_cancel_after_the_analysis_before_the_commit_writes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    with pytest.raises(JobCancelled):
        check(ctx, Spy(after={"ffmpeg": ctx.cancel.set}))
    no_results(engine, run_id)


def test_a_cancel_before_the_finish_keeps_the_results_and_the_run_is_closed_cancelled(prepare_env, clip, monkeypatch):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    real = transition.record_quality

    def record_then_cancel(*args, **kwargs):
        done = real(*args, **kwargs)
        JobQueue(engine).cancel(ctx.lease.job_id)
        ctx.cancel.set()                                                           # what the heartbeat does
        return done
    monkeypatch.setattr(qa.transition, "record_quality", record_then_cancel)
    with pytest.raises(JobCancelled):
        check(ctx)
    assert item(engine, row["id"])["suggestion_qa_state"] == "PASS"                 # committed before the cancel
    assert run_row(engine, run_id)["state"] == "RUNNING"
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_CANCELLED")]


def test_a_cancel_in_the_database_is_caught_by_the_fence(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    spy = Spy(after={"ffmpeg": lambda: JobQueue(engine).cancel(ctx.lease.job_id)})
    assert check(ctx, spy) == {"skipped": "the fence was lost during the stage"}
    no_results(engine, run_id)


# -- retry semantics and recovery (S1.5-RETRY, S1.5-START) -------------------------------------------------------------

def test_a_tool_timeout_is_transient_and_writes_nothing(prepare_env, clip):
    engine = prepare_env[1]
    run_id, _items, ctx = at_quality(prepare_env, clip)
    with pytest.raises(TransientJobError, match="timed out"):
        check(ctx, Spy(fake={"ffprobe": lambda *a, **k: ff.RunResult(ff.TIMEOUT_RC, "", "timeout after 1s")}))
    no_results(engine, run_id)


def test_a_deterministic_fail_is_a_result_not_a_retry(prepare_env, clip, media):
    engine = prepare_env[1]
    run_id, (row,), ctx = at_quality(prepare_env, clip)
    replace_preview(prepare_env, row, media["too short"])
    out = check(ctx)                                                               # returns: no exception, no retry
    JobQueue(engine).complete(ctx.lease, out)
    (job,) = jobs_of(engine, run_id, "s1.quality")
    assert (job["state"], job["attempts"]) == ("COMPLETED", 1)
    assert run_row(engine, run_id)["outcome_code"] == "QUALITY_CHECKS_FAILED"


@pytest.mark.parametrize("job_state,code", [("FAILED", "STAGE_FAILED"), ("DEAD_LETTER", "STAGE_DEAD_LETTER"),
                                            ("CANCELLED", "STAGE_CANCELLED"), ("COMPLETED", "STAGE_LOST")])
def test_a_dead_quality_job_closes_the_run_never_a_stuck_quality_checks(prepare_env, clip, job_state, code):
    settings, engine, _account = prepare_env
    run_id, _items, ctx = at_quality(prepare_env, clip)
    set_job(engine, ctx.lease.job_id, job_state)                                    # the worker died with it
    result = maintenance.run_once(settings, engine)
    assert result["closed_runs"] == [(run_id, code)]
    assert (run_row(engine, run_id)["state"], run_row(engine, run_id)["outcome_code"]) == ("FAILED", code)
    assert maintenance.run_once(settings, engine)["closed_runs"] == []               # idempotent


def test_the_real_worker_runs_previews_then_quality_and_the_run_completes(prepare_env, clip):
    settings, engine, _account = prepare_env
    run_id, _source, items = fanned_out(prepare_env, clip, THREE)
    Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.5).run()               # the previews
    assert maintenance.run_once(settings, engine)["fan_out_runs"]["fanned_in"] == [run_id]
    Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.5).run()               # the QA job
    (job,) = jobs_of(engine, run_id, "s1.quality")
    assert job["state"] == "COMPLETED" and job["result"]["state"] == "COMPLETED"
    assert [i["suggestion_qa_state"] for i in items_of(engine, run_id)] == ["PASS", "PASS", "PASS"]
    run_ = run_row(engine, run_id)
    assert (run_["state"], run_["stage"], run_["outcome_code"]) == ("COMPLETED", "QUALITY_CHECKS", None)
    for _ in range(2):
        result = maintenance.run_once(settings, engine)
        assert result["closed_runs"] == [] and result["fan_out_runs"] == {"items": [], "runs": [], "fanned_in": []}
    assert run_row(engine, run_id) == run_ and len(items) == 3


# -- the parsers (no FFmpeg needed) --------------------------------------------------------------------------------------

def test_the_decode_report_is_parsed_into_integer_metrics():
    stderr = ("[Parsed_volumedetect_1 @ 0] n_samples: 0\n"
              "[Parsed_blackdetect_0 @ 1] black_start:0 black_end:1.5 black_duration:1.5\n"
              "[Parsed_blackdetect_0 @ 1] black_start:2 black_end:2.25 black_duration:0.25\n"
              "[Parsed_volumedetect_1 @ 2] n_samples: 96000\n[Parsed_volumedetect_1 @ 2] max_volume: -20.8 dB\n")
    assert qa.decode_metrics(stderr) == {"black_us": 1_750_000, "max_volume_db_x10": -208}
    assert qa.decode_metrics("n_samples: 96000\nmax_volume: -inf dB\n")["max_volume_db_x10"] is None
    assert qa.decode_metrics("n_samples: 0\n")["max_volume_db_x10"] is None
    assert qa.decode_metrics("")["black_us"] == 0


def test_the_integrity_argv_is_the_exact_s1_qa_2_contract():
    path = Path("C:/a b/p.mp4")
    assert qa.integrity_args(path, video=True, audio=True) == [
        "-hide_banner", "-nostdin", "-nostats", "-loglevel", "error", "-xerror", "-err_detect",
        "bitstream+buffer+explode", "-threads", "1", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-f", "null",
        "-"]
    threads = qa.integrity_args(path, video=True, audio=True).index("-threads")
    assert threads < qa.integrity_args(path, video=True, audio=True).index("-i")    # the decoder side, before -i
    assert qa.PROFILE["decoder_threads"] == 1 and "-threads" not in qa.decode_args(path, video=True, audio=True)
    assert qa.integrity_args(path, video=True, audio=False)[-5:] == ["-map", "0:v:0", "-f", "null", "-"]
    assert qa.integrity_args(path, video=False, audio=True)[-5:] == ["-map", "0:a:0", "-f", "null", "-"]


@pytest.mark.parametrize("result,intact", [
    (ff.RunResult(0, "", ""), True), (ff.RunResult(0, "", "  \n\t\n"), True),          # rc 0, nothing at error level
    (ff.RunResult(0, "", "anything at all\n"), False),                                 # rc 0 + error-level output
    (ff.RunResult(1, "", ""), False), (ff.RunResult(3199971767, "", "x"), False)])       # a non-zero exit
def test_integrity_is_the_exit_code_and_the_error_level_output_never_its_wording(result, intact):
    assert qa.integrity_ok(result) is intact


def test_the_decode_argv_is_explicit_and_only_maps_existing_streams():
    path = Path("C:/a b/p.mp4")
    assert qa.decode_args(path, video=True, audio=True) == [
        "-hide_banner", "-nostdin", "-nostats", "-v", "info", "-i", str(path), "-filter_complex",
        "[0:v:0]blackdetect=d=0:pix_th=0.10[v];[0:a:0]volumedetect[a]", "-map", "[v]", "-map", "[a]", "-f", "null",
        "-"]                                                                        # no integrity flags: separate pass
    assert "volumedetect" not in " ".join(qa.decode_args(path, video=True, audio=False))
    assert "blackdetect" not in " ".join(qa.decode_args(path, video=False, audio=True))
