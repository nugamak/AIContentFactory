"""S1.2b: ASR runtime safety / worker lifecycle (plan §7.3 G7, §5.5 G11, R6-6, R6-7). No ASR package, no model, no
production transcribe handler: stages are driven by test handlers and real throw-away child processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import insert, select, update

from factory.backend.asr.device import parse_probe, pin_at_finalize, probe_usable
from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import identify, wait_gone
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job, SystemState
from factory.backend.database.models import Worker as WorkerRow
from factory.backend.jobs.control import read_state, write_state
from factory.backend.jobs.queue import JobQueue, JobSpec
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import maintenance, stages, transition
from factory.backend.workers import asr_runtime, gpu_probe, progress, watchdog
from factory.backend.workers.context import JobContext
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.jobobject import create_container
from factory.backend.workers.power import NullGuard, prevent_sleep
from factory.backend.workers.recovery import recover
from factory.backend.workers.runner import Worker
from factory.backend.workers.supervisor import Supervisor, worker_env, worker_python
from asr_helpers import config
from test_pipeline_prepare import env, jobs_of, run_row  # noqa: F401  (env is a fixture)
from test_pipeline_redirect import CPU_PIN, GPU_SNAPSHOT, at_transcribe

CPU_SNAPSHOT = {**GPU_SNAPSHOT, "asr": CPU_PIN}
DIAG = Path(__file__).resolve().parent / "probe_diag.py"
CFG = config()


# -- helpers -----------------------------------------------------------------------------------------


@pytest.fixture
def child():
    """Spawns throw-away long-lived processes (they stand in for worker processes) and always reaps them."""
    procs: list[subprocess.Popen] = []

    def spawn() -> subprocess.Popen:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(proc)
        return proc

    yield spawn
    for proc in procs:
        proc.kill()
        proc.wait()


def job_row(engine, job_id: str) -> dict:
    with engine.connect() as conn:
        return dict(conn.execute(select(Job.__table__).where(Job.id == job_id)).mappings().one())


def bind(engine, ctx: JobContext, proc: subprocess.Popen) -> JobContext:
    """Register ``proc`` as the worker that holds ``ctx``'s lease; returns the context as that worker sees it."""
    identity = identify(proc.pid)
    assert identity is not None
    with write_transaction(engine) as conn:
        conn.execute(insert(WorkerRow.__table__).values(
            worker_uuid=ctx.lease.worker_uuid, kind="CPU", pid=identity.pid, process_create_time=identity.create_time,
            host="test", state="BUSY", started_at=utcnow(), heartbeat_at=utcnow(), current_job_id=ctx.lease.job_id))
    return JobContext(ctx.lease, ctx.settings, engine, ctx.worker_uuid, identity)


def armed(env_, child, snapshot=CPU_SNAPSHOT):
    """A run owned by a RUNNING s1.transcribe job held by a (fake) worker process that is really alive."""
    settings, engine, _account = env_
    run_id, ctx = at_transcribe(env_, snapshot)
    proc = child()
    return settings, engine, run_id, proc, bind(engine, ctx, proc)


def stale_now(settings):
    return utcnow() + timedelta(seconds=settings.asr_stall_s + 5)


def kill_with(proc):
    def terminate(pid: int, create_time: float) -> bool:
        assert pid == proc.pid
        proc.kill()
        proc.wait(timeout=10)
        return True
    return terminate


def alive(proc) -> bool:
    return proc.poll() is None


# -- progress channel (plan §7.3) ------------------------------------------------------------------------


def test_progress_is_written_atomically_with_the_identity_of_the_execution(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress(status="RUNNING", deadline_in_s=3600, counters={"segments": 2, "audio_s": 12.5})
    ctx.report_progress(counters={"segments": 3})
    path = ctx.attempt_dir / progress.FILE_NAME
    assert path == progress.progress_path(settings, ctx.lease.job_id, ctx.lease.token)
    assert path.parent == settings.temp_dir / ctx.lease.job_id / ctx.lease.token[:8]
    assert not list(path.parent.glob("*.tmp"))
    found = progress.read_progress(path)
    assert found is not None and found.seq == 1 and found.counters == {"segments": 3}
    assert found.execution == progress.Execution(ctx.lease.job_id, ctx.lease.token, ctx.worker_uuid,
                                                 ctx.identity.pid, ctx.identity.create_time)
    assert found.last_progress_at.utcoffset() == timedelta(0) and found.started_at <= found.last_progress_at
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema"] == 1 and raw["stage"] == "s1.transcribe" and raw["deadline_at"] is None


def test_an_update_replaces_a_broken_file_in_one_step(tmp_path):
    path = tmp_path / progress.FILE_NAME
    path.write_bytes(b"{ half a json")
    writer = progress.ProgressWriter(path, progress.Execution("J", "T" * 26, "W", 5, 1.0), "s1.transcribe")
    writer.update()
    assert progress.read_progress(path) is not None and not list(tmp_path.glob("*.tmp"))


def _good_document():
    return progress.to_document(progress.Progress(progress.Execution("J", "T", "W", 5, 1.5), "s1.transcribe",
                                                  "RUNNING", 0, utcnow(), utcnow(), None, {"n": 1}))


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(schema=2), lambda d: d.update(surprise=1), lambda d: d.pop("seq"),
    lambda d: d.update(status="DONE"), lambda d: d.update(pid=0), lambda d: d.update(pid=True),
    lambda d: d.update(job_id=""), lambda d: d.update(create_time="soon"), lambda d: d.update(seq=-1),
    lambda d: d.update(last_progress_at="2026-10-19T12:00:00"),            # naive: never read as local time
    lambda d: d.update(last_progress_at="yesterday"), lambda d: d.update(counters={"n": "many"}),
    lambda d: d.update(counters={"n": float("inf")}), lambda d: d.update(deadline_at="2026-10-19T12:00:00"),
])
def test_a_malformed_progress_document_is_not_progress(mutate, tmp_path):
    doc = _good_document()
    assert progress.parse_document(doc) is not None
    mutate(doc)
    assert progress.parse_document(doc) is None


def test_missing_oversized_and_non_json_progress_files_are_not_progress(tmp_path):
    assert progress.read_progress(tmp_path / "nope.json") is None
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (progress.MAX_BYTES + 1))
    junk = tmp_path / "junk.json"
    junk.write_bytes(b"\xff\xfe\x00 not utf-8")
    arr = tmp_path / "arr.json"
    arr.write_text("[1, 2]", encoding="utf-8")
    assert [progress.read_progress(p) for p in (big, junk, arr)] == [None, None, None]


EXEC = progress.Execution("J" * 26, "T" * 26, "W" * 26, 4242, 1000.5)
T0 = utcnow()
KW = dict(stall_s=300.0, startup_grace_s=900.0, deadline_cap_s=6 * 3600.0)


def _progress(execution=EXEC, *, last=T0, deadline=None):
    return progress.Progress(execution, "s1.transcribe", "RUNNING", 1, T0, last, deadline, {})


def test_fresh_progress_is_not_stalled_and_stale_progress_is():
    fresh = progress.judge(_progress(), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=299), **KW)
    stale = progress.judge(_progress(), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=300), **KW)
    assert (fresh.stalled, fresh.basis) == (False, "PROGRESS")
    assert (stale.stalled, stale.reason, stale.basis) == (True, progress.STALL_LIMIT, "PROGRESS")


@pytest.mark.parametrize("other", [
    progress.Execution("X" * 26, EXEC.lease_token, EXEC.worker_uuid, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, "Y" * 26, EXEC.worker_uuid, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, EXEC.lease_token, "Z" * 26, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, EXEC.lease_token, EXEC.worker_uuid, EXEC.pid + 1, EXEC.create_time),
    progress.Execution(EXEC.job_id, EXEC.lease_token, EXEC.worker_uuid, EXEC.pid, EXEC.create_time + 5),
])
def test_progress_of_another_job_token_worker_or_process_is_ignored(other):
    """A FRESH record for another execution must not keep this one alive, and a STALE one must not condemn it."""
    now = T0 + timedelta(seconds=100)
    fresh_but_foreign = progress.judge(_progress(other, last=now), EXEC, job_started_at=T0 - timedelta(seconds=950),
                                       now=now, **KW)
    assert fresh_but_foreign.basis == "JOB_START" and fresh_but_foreign.reason == progress.NO_PROGRESS_INFO
    stale_foreign = progress.judge(_progress(other, last=T0 - timedelta(hours=1)), EXEC, job_started_at=T0, now=now, **KW)
    assert (stale_foreign.stalled, stale_foreign.basis) == (False, "JOB_START")


def test_without_usable_progress_the_start_grace_counts_from_the_database_start_time():
    assert not progress.judge(None, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=899), **KW).stalled
    late = progress.judge(None, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=900), **KW)
    assert (late.stalled, late.reason, late.basis) == (True, progress.NO_PROGRESS_INFO, "JOB_START")
    assert not progress.judge(None, EXEC, job_started_at=None, now=T0 + timedelta(days=9), **KW).stalled


def test_a_written_deadline_can_shorten_but_never_extend_the_cap():
    soon = _progress(last=T0 + timedelta(seconds=10), deadline=T0 + timedelta(seconds=60))
    got = progress.judge(soon, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=61), **KW)
    assert (got.stalled, got.reason) == (True, progress.DEADLINE)
    far = _progress(last=T0 + timedelta(hours=6), deadline=T0 + timedelta(days=30))
    capped = progress.judge(far, EXEC, job_started_at=T0, now=T0 + timedelta(hours=6), **KW)
    assert (capped.stalled, capped.reason) == (True, progress.DEADLINE)


def test_a_progress_time_from_the_future_is_treated_as_now_not_as_stale():
    future = _progress(last=T0 + timedelta(days=1))
    assert not progress.judge(future, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=10), **KW).stalled


# -- the startup phase: a STARTING record never makes the watchdog stricter than a missing file ----------------


def _starting(execution=EXEC, *, last=T0):
    return progress.Progress(execution, "s1.transcribe", "STARTING", 0, T0, last, None, {})


def _running(last):
    return progress.Progress(EXEC, "s1.transcribe", "RUNNING", 3, T0, last, None, {"segments": 3})


def test_a_missing_progress_file_keeps_the_startup_grace_at_plus_400_seconds():
    got = progress.judge(None, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=400), **KW)
    assert not got.stalled


def test_a_starting_record_is_protected_by_the_startup_grace_just_like_a_missing_file():
    now = T0 + timedelta(seconds=400)                                  # the record is 400 s old: older than stall_s
    got = progress.judge(_starting(last=T0), EXEC, job_started_at=T0, now=now, **KW)
    assert (got.stalled, got.basis) == (False, "PROGRESS")
    assert not progress.judge(_starting(last=T0), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=899), **KW).stalled


def test_a_starting_record_past_the_startup_grace_is_stale():
    got = progress.judge(_starting(last=T0), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=900), **KW)
    assert (got.stalled, got.reason) == (True, progress.STARTUP_TIMEOUT)


def test_after_startup_the_normal_stall_limit_applies_even_inside_the_startup_grace():
    last = T0 + timedelta(seconds=350)
    assert not progress.judge(_running(last), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=400), **KW).stalled
    got = progress.judge(_running(last), EXEC, job_started_at=T0, now=T0 + timedelta(seconds=700), **KW)
    assert (got.stalled, got.reason) == (True, progress.STALL_LIMIT)          # 350 s without progress < 900 s grace


def test_repeated_starting_updates_do_not_extend_the_absolute_startup_grace():
    now = T0 + timedelta(seconds=1000)
    fresh_starting = _starting(last=now)                                       # rewritten this very second
    got = progress.judge(fresh_starting, EXEC, job_started_at=T0, now=now, **KW)
    assert (got.stalled, got.reason) == (True, progress.STARTUP_TIMEOUT)


def test_a_starting_record_cannot_hide_a_written_deadline_or_the_absolute_cap():
    capped = progress.Progress(EXEC, "s1.transcribe", "STARTING", 0, T0, T0, T0 + timedelta(seconds=100), {})
    got = progress.judge(capped, EXEC, job_started_at=T0, now=T0 + timedelta(seconds=101), **KW)
    assert (got.stalled, got.reason) == (True, progress.DEADLINE)


@pytest.mark.parametrize("foreign", [
    progress.Execution("X" * 26, EXEC.lease_token, EXEC.worker_uuid, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, "Y" * 26, EXEC.worker_uuid, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, EXEC.lease_token, "Z" * 26, EXEC.pid, EXEC.create_time),
    progress.Execution(EXEC.job_id, EXEC.lease_token, EXEC.worker_uuid, EXEC.pid + 1, EXEC.create_time),
])
def test_a_foreign_starting_record_grants_no_extra_lifetime(foreign):
    now = T0 + timedelta(seconds=950)
    got = progress.judge(_starting(foreign, last=now), EXEC, job_started_at=T0, now=now, **KW)
    assert (got.stalled, got.reason, got.basis) == (True, progress.NO_PROGRESS_INFO, "JOB_START")


def test_the_watchdog_protects_a_starting_execution_until_the_startup_grace_ends(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress(status="STARTING")
    started = job_row(engine, ctx.lease.job_id)["started_at"]
    assert watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_stall_s + 100)) == []
    assert watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s - 1)) == []
    (cand,) = watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s + 1))
    assert cand.reason == progress.STARTUP_TIMEOUT
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc),
                                         clock=lambda: started + timedelta(seconds=settings.asr_startup_grace_s + 1))
    assert out.action == watchdog.TERMINATED and job_row(engine, ctx.lease.job_id)["last_error"].startswith(
        "ASR_STALLED: STARTUP_TIMEOUT")


def test_a_malformed_progress_file_does_not_extend_the_startup_grace_in_the_watchdog(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    (ctx.attempt_dir / progress.FILE_NAME).write_bytes(b"{ not json")
    started = job_row(engine, ctx.lease.job_id)["started_at"]
    assert watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s - 1)) == []
    (cand,) = watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s + 1))
    assert cand.reason == progress.NO_PROGRESS_INFO


def test_the_first_real_update_ends_the_startup_phase_in_the_watchdog(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress(status="STARTING")
    ctx.report_progress(status="RUNNING", counters={"segments": 1})
    started = job_row(engine, ctx.lease.job_id)["started_at"]
    (cand,) = watchdog.observe(engine, settings, now=utcnow() + timedelta(seconds=settings.asr_stall_s + 5))
    assert cand.reason == progress.STALL_LIMIT                                 # normal stall semantics, well inside the grace


# -- watchdog (G7) -----------------------------------------------------------------------------------------


def test_a_stale_execution_is_terminated_and_failed_transiently_with_asr_stalled(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress(counters={"segments": 1})
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))
    assert (cand.job_id, cand.pid, cand.reason) == (ctx.lease.job_id, proc.pid, progress.STALL_LIMIT)
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc), clock=lambda: stale_now(settings))
    assert (out.action, out.new_state) == (watchdog.TERMINATED, "RETRY_SCHEDULED") and not alive(proc)
    row = job_row(engine, ctx.lease.job_id)
    assert row["state"] == "RETRY_SCHEDULED" and row["error_class"] == "TRANSIENT" and row["lease_token"] is None
    assert row["last_error"].startswith("ASR_STALLED: STALL_LIMIT") and row["attempts"] == 1
    assert run_row(engine, run_id)["state"] == "RUNNING"          # the run is not touched: the retry follows G1


def test_the_last_attempt_ends_dead_letter_and_the_run_fails_with_asr_stalled(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(max_attempts=1))
    ctx.report_progress()
    wd = watchdog.AsrWatchdog(engine, settings, kill_with(proc), clock=lambda: stale_now(settings))
    (out,) = wd.tick()
    assert out.new_state == "DEAD_LETTER"
    assert transition.reconcile_serial(engine) == [(run_id, "ASR_STALLED")]
    assert run_row(engine, run_id)["outcome_code"] == "ASR_STALLED"


def test_fresh_progress_is_never_killed_even_when_forced(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    assert watchdog.observe(engine, settings, now=utcnow()) == []
    forced = watchdog.Candidate(ctx.lease.job_id, ctx.lease.token, ctx.worker_uuid, proc.pid, ctx.identity.create_time,
                                "s1.transcribe", progress.STALL_LIMIT)
    out = watchdog.confirm_and_terminate(engine, settings, forced, kill_with(proc), clock=utcnow)
    assert out.action == watchdog.SKIPPED and alive(proc) and job_row(engine, ctx.lease.job_id)["state"] == "RUNNING"


def test_without_progress_the_watchdog_waits_for_the_start_grace(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    started = job_row(engine, ctx.lease.job_id)["started_at"]
    assert watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s - 1)) == []
    (cand,) = watchdog.observe(engine, settings, now=started + timedelta(seconds=settings.asr_startup_grace_s + 1))
    assert cand.reason == progress.NO_PROGRESS_INFO


def test_foreign_progress_does_not_save_or_condemn_an_execution(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    foreign = progress.Execution(ctx.lease.job_id, "F" * 26, ctx.worker_uuid, ctx.identity.pid, ctx.identity.create_time)
    progress.ProgressWriter(ctx.attempt_dir / progress.FILE_NAME, foreign, "s1.transcribe").update()
    assert watchdog.observe(engine, settings, now=stale_now(settings)) == []     # not stale by its own (missing) progress


def test_the_watchdog_cannot_kill_a_replacement_execution(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))
    # The attempt was reclaimed and the job leased again (new token) before the watchdog acted.
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(lease_token=new_ulid()))
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc), clock=lambda: stale_now(settings))
    assert out.action == watchdog.SKIPPED and "another execution" in out.detail and alive(proc)
    # ... and likewise when the same job is now held by a different worker process.
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(lease_token=ctx.lease.token))
        conn.execute(update(WorkerRow.__table__).where(WorkerRow.worker_uuid == ctx.worker_uuid).values(pid=proc.pid + 7))
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc), clock=lambda: stale_now(settings))
    assert out.action == watchdog.SKIPPED and alive(proc)


def test_the_watchdog_cannot_change_a_stage_that_already_committed(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))
    next_id = transition.advance(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                                 definition=stages.TRANSCRIBE, artifacts=[])
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc), clock=lambda: stale_now(settings))
    assert out.action == watchdog.SKIPPED and "moved on" in out.detail and alive(proc)
    assert run_row(engine, run_id)["current_job_id"] == next_id and job_row(engine, ctx.lease.job_id)["state"] == "RUNNING"


def test_a_job_that_completed_meanwhile_is_left_alone(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))
    JobQueue(engine).complete(ctx.lease, {"ok": True})
    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_with(proc), clock=lambda: stale_now(settings))
    assert out.action == watchdog.SKIPPED and alive(proc) and job_row(engine, ctx.lease.job_id)["state"] == "COMPLETED"


def test_a_stage_that_commits_during_the_kill_is_not_failed(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))

    def kill_after_commit(pid: int, create_time: float) -> bool:
        transition.advance(engine, run_id=run_id, job_id=ctx.lease.job_id, token=ctx.lease.token,
                           definition=stages.TRANSCRIBE, artifacts=[])
        return kill_with(proc)(pid, create_time)

    out = watchdog.confirm_and_terminate(engine, settings, cand, kill_after_commit, clock=lambda: stale_now(settings))
    assert out.action == watchdog.RUN_ADVANCED and not alive(proc)
    row = job_row(engine, ctx.lease.job_id)
    assert row["state"] == "RUNNING" and row["last_error"] is None        # left to the ordinary dead-worker reclaim


def test_a_process_that_survives_the_kill_attempt_leaves_the_job_untouched(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    (cand,) = watchdog.observe(engine, settings, now=stale_now(settings))
    out = watchdog.confirm_and_terminate(engine, settings, cand, lambda pid, ct: False,
                                         clock=lambda: stale_now(settings), confirm_s=0.3)
    assert out.action == watchdog.TERMINATE_FAILED and alive(proc)
    assert job_row(engine, ctx.lease.job_id)["state"] == "RUNNING"


def test_only_watched_running_jobs_with_a_live_worker_row_are_candidates(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    with write_transaction(engine) as conn:                                    # the worker row no longer names the job
        conn.execute(update(WorkerRow.__table__).where(WorkerRow.worker_uuid == ctx.worker_uuid).values(current_job_id=None))
    assert watchdog.observe(engine, settings, now=stale_now(settings)) == []
    with write_transaction(engine) as conn:
        conn.execute(update(WorkerRow.__table__).where(WorkerRow.worker_uuid == ctx.worker_uuid)
                     .values(current_job_id=ctx.lease.job_id))
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(stage="diag.sleep"))
    assert watchdog.observe(engine, settings, now=stale_now(settings)) == []   # not an ASR stage


# -- WORKER_STOPPED (recovery) ----------------------------------------------------------------------------


def test_a_vanished_worker_marks_its_asr_job_worker_stopped_and_the_last_attempt_fails_the_run(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    proc.kill()
    proc.wait(timeout=10)
    assert wait_gone(proc.pid, ctx.identity.create_time, timeout_s=10)  # recovery observes the OS, not our Popen handle
    recover(settings, engine, remove_tmp=False)
    row = job_row(engine, ctx.lease.job_id)
    assert row["state"] == "RETRY_SCHEDULED" and row["last_error"].startswith("WORKER_STOPPED: worker process")
    assert transition.reconcile_serial(engine) == []                              # a retry is pending: nothing closes


def test_an_exhausted_asr_job_of_a_vanished_worker_fails_the_run_with_worker_stopped(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(max_attempts=1))
    proc.kill()
    proc.wait(timeout=10)
    assert wait_gone(proc.pid, ctx.identity.create_time, timeout_s=10)  # recovery observes the OS, not our Popen handle
    recover(settings, engine, remove_tmp=False)
    assert job_row(engine, ctx.lease.job_id)["state"] == "DEAD_LETTER"
    assert transition.reconcile_serial(engine) == [(run_id, "WORKER_STOPPED")]


def test_an_expired_lease_of_an_asr_job_is_marked_worker_stopped_too(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id)
                     .values(lease_expires_at=utcnow() - timedelta(seconds=5)))
    recover(settings, engine, remove_tmp=False)
    assert job_row(engine, ctx.lease.job_id)["last_error"].startswith("WORKER_STOPPED: lease expired")


def test_a_normal_job_of_a_vanished_worker_keeps_the_generic_reason(env, child):
    settings, engine, _account = env
    queue = JobQueue(engine)
    job_id = queue.enqueue(JobSpec(stage="diag.noop", resource_class=ResourceClass.CPU, payload={},
                                   idempotency_key=new_ulid())).job_id
    lease = queue.lease("W" * 26, ResourceClass.CPU)
    queue.start(lease)
    proc = child()
    created = identify(proc.pid).create_time
    bind(engine, JobContext(lease, settings, engine, "W" * 26, identify(os.getpid())), proc)
    proc.kill()
    proc.wait(timeout=10)
    assert wait_gone(proc.pid, created, timeout_s=10)       # recovery observes the OS, not our Popen handle
    recover(settings, engine, remove_tmp=False)
    reason = job_row(engine, job_id)["last_error"]
    assert reason.startswith("worker process") and asr_runtime.WORKER_STOPPED not in reason


def test_wait_gone_confirms_an_exited_process_and_is_bounded_for_a_live_one(child):
    proc = child()
    created = identify(proc.pid).create_time
    assert wait_gone(proc.pid, created, timeout_s=0.2, poll_s=0.01) is False          # still running: bounded False
    proc.kill()
    proc.wait(timeout=10)
    assert wait_gone(proc.pid, created, timeout_s=10) is True


def test_wait_gone_treats_another_process_on_the_pid_as_gone(child):
    proc = child()
    created = identify(proc.pid).create_time
    assert wait_gone(proc.pid, created - 1000, timeout_s=0.2) is True                # different create time: not ours


# -- GPU_DISABLED (maintenance) ---------------------------------------------------------------------------------


def queued_gpu_job(env_, snapshot=GPU_SNAPSHOT):
    """A run whose s1.transcribe job is queued (never leased)."""
    from test_pipeline_prepare import leased_ctx, make_run

    settings, engine, account_id = env_
    run_id, _source, _job = make_run(settings, engine, account_id, None, snapshot=snapshot)
    prep = leased_ctx(settings, engine)
    assert transition.begin(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token,
                            definition=stages.PREPARE)
    transition.advance(engine, run_id=run_id, job_id=prep.lease.job_id, token=prep.lease.token,
                       definition=stages.PREPARE, artifacts=[])
    (job,) = jobs_of(engine, run_id, "s1.transcribe")
    return run_id, job["id"]


def late(settings):
    return utcnow() + timedelta(seconds=settings.gpu_unleasable_timeout_s + 1)


def store_at(engine, at, *, code=None, ok=False):
    """Store a probe result as if the probe had finished at ``at`` (the state machine runs in store_probe)."""
    gpu_probe.store_probe(engine, gpu_probe._record(at, ok=ok, error_code=code))


def stored(engine) -> dict:
    with engine.connect() as conn:
        return read_state(conn, "asr.gpu_probe")


def write_raw(engine, **record):
    with write_transaction(engine) as conn:
        write_state(conn, "asr.gpu_probe", record, actor="test")


def age_job(engine, job_id, seconds):
    """The job has been ready (next_attempt_at) for ``seconds``."""
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == job_id)
                     .values(next_attempt_at=utcnow() - timedelta(seconds=seconds)))


DEFINITIVE = "CUDA_UNAVAILABLE"                   # a child-reported, explicit "no"


def old_gpu_job(env_):
    run_id, job_id = queued_gpu_job(env_)
    age_job(env_[1], job_id, 5000)
    return run_id, job_id


def test_an_old_job_and_a_stale_record_from_a_previous_process_is_not_gpu_disabled(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    write_raw(engine, ok=False, error_code=DEFINITIVE, checked_at=(base - timedelta(days=2)).isoformat(),
              ctranslate2_version=None, driver_version=None, health="DEFINITIVE_UNAVAILABLE",
              unusable_since=(base - timedelta(days=3)).isoformat())
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base) == []
    assert job_row(engine, job_id)["state"] in ("QUEUED", "RETRY_SCHEDULED")


def test_a_record_without_a_health_field_is_never_definitive(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    write_raw(engine, ok=False, error_code=DEFINITIVE, checked_at=utcnow().isoformat(), ctranslate2_version=None,
              driver_version=None)
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=utcnow() + timedelta(days=1)) == []


def test_supervisor_start_forgets_the_previous_process_and_cannot_terminalize_before_the_new_probe(env, monkeypatch):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    # The previous process left a FRESH definitive record with a long-running outage.
    write_raw(engine, ok=False, error_code=DEFINITIVE, checked_at=(base - timedelta(seconds=10)).isoformat(),
              ctranslate2_version=None, driver_version=None, health="DEFINITIVE_UNAVAILABLE",
              unusable_since=(base - timedelta(hours=5)).isoformat())
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base) == [job_id]            # the hazard itself
    run_id2, job2 = old_gpu_job(env)
    sup = Supervisor(settings, engine)
    monkeypatch.setattr(sup.probe, "maybe_start", lambda: False)             # the current-process probe has NOT finished
    sup.start()
    record = stored(engine)
    assert record["health"] == "UNKNOWN" and record["error_code"] == gpu_probe.PENDING and record["unusable_since"] is None
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=utcnow()) == []
    assert job_row(engine, job2)["state"] in ("QUEUED", "RETRY_SCHEDULED")
    # When the current process' probe says "unavailable", the outage starts THEN, not at the previous process' time.
    done = utcnow()
    store_at(engine, done, code=DEFINITIVE)
    assert stored(engine)["unusable_since"] == done.isoformat()
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=done + timedelta(seconds=5)) == []
    assert maintenance.close_unleasable_gpu_jobs(
        settings, engine, now=done + timedelta(seconds=settings.gpu_unleasable_timeout_s + 1)) == [job2]


@pytest.mark.parametrize("code", [gpu_probe.TIMEOUT, gpu_probe.CRASHED, gpu_probe.BAD_OUTPUT])
def test_an_old_job_and_one_timeout_crash_or_bad_output_is_not_gpu_disabled(env, code):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base - timedelta(seconds=1000), code=DEFINITIVE)        # a long definitive outage ...
    store_at(engine, base - timedelta(seconds=1), code=code)                  # ... then ONE ambiguous result
    record = stored(engine)
    assert record["health"] == "UNKNOWN" and record["unusable_since"] is None
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base) == []
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []
    assert job_row(engine, job_id)["state"] in ("QUEUED", "RETRY_SCHEDULED")


@pytest.mark.parametrize("state", ["QUEUED", "WAITING_RESOURCE", "RETRY_SCHEDULED"])
def test_a_healthy_busy_gpu_keeps_the_job_waiting_however_long(env, state):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == job_id).values(state=state))
    base = utcnow()
    store_at(engine, base, ok=True)
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []
    assert job_row(engine, job_id)["state"] == state


def test_the_first_definitive_result_starts_the_window_and_later_ones_keep_it(env):
    settings, engine, _account = env
    base = utcnow()
    store_at(engine, base, code=gpu_probe.NOT_CONFIGURED)
    first = stored(engine)
    assert first["health"] == "DEFINITIVE_UNAVAILABLE" and first["unusable_since"] == base.isoformat()
    store_at(engine, base + timedelta(seconds=300), code=DEFINITIVE)
    second = stored(engine)
    assert second["unusable_since"] == base.isoformat() and second["checked_at"] == (base + timedelta(seconds=300)).isoformat()


def test_a_definitive_outage_shorter_than_the_timeout_leaves_the_job_waiting(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    assert maintenance.close_unleasable_gpu_jobs(
        settings, engine, now=base + timedelta(seconds=settings.gpu_unleasable_timeout_s - 1)) == []
    assert job_row(engine, job_id)["state"] in ("QUEUED", "RETRY_SCHEDULED")


def test_a_continuous_definitive_outage_past_the_timeout_terminalizes_an_old_job_without_consuming_an_attempt(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    attempts_before = job_row(engine, job_id)["attempts"]
    base = utcnow()
    for offset in (0, 300, 600):                                              # the probe repeats every 300 s
        store_at(engine, base + timedelta(seconds=offset), code=DEFINITIVE)
    assert stored(engine)["unusable_since"] == base.isoformat()
    now = base + timedelta(seconds=601)
    result = maintenance.run_once(settings, engine, now=now)
    assert result["gpu_disabled"] == [job_id]
    row = job_row(engine, job_id)
    assert row["state"] == "CANCELLED" and row["last_error"].startswith("GPU_DISABLED:")
    assert row["attempts"] == attempts_before == 0 and row["lease_token"] is None
    maintenance.run_once(settings, engine, now=now)                           # the next pass reconciles the run
    assert run_row(engine, run_id)["state"] == "FAILED" and run_row(engine, run_id)["outcome_code"] == "GPU_DISABLED"
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=now) == []        # idempotent, no retry loop


def test_a_job_that_has_not_waited_long_enough_is_not_closed_even_in_a_long_outage(env):
    settings, engine, _account = env
    run_id, job_id = queued_gpu_job(env)                                      # ready just now
    base = utcnow()
    store_at(engine, base - timedelta(seconds=800), code=DEFINITIVE)
    store_at(engine, base, code=DEFINITIVE)
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=1)) == []


def test_a_usable_result_clears_the_window(env):
    settings, engine, _account = env
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    store_at(engine, base + timedelta(seconds=100), ok=True)
    record = stored(engine)
    assert record["health"] == "USABLE" and record["unusable_since"] is None


def test_usable_then_unavailable_starts_a_new_outage_timer(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    store_at(engine, base + timedelta(seconds=100), ok=True)
    store_at(engine, base + timedelta(seconds=200), code=DEFINITIVE)
    assert stored(engine)["unusable_since"] == (base + timedelta(seconds=200)).isoformat()
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []    # 500 s
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=801)) == [job_id]


def test_an_unknown_result_breaks_the_continuous_window(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    store_at(engine, base + timedelta(seconds=300), code=gpu_probe.TIMEOUT)
    store_at(engine, base + timedelta(seconds=600), code=DEFINITIVE)
    assert stored(engine)["unusable_since"] == (base + timedelta(seconds=600)).isoformat()
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []


def test_a_gap_longer_than_the_probe_ttl_breaks_the_continuous_window(env):
    settings, engine, _account = env
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    store_at(engine, base + timedelta(seconds=1000), code=DEFINITIVE)            # no probe for 1000 s > 900 s ttl
    assert stored(engine)["unusable_since"] == (base + timedelta(seconds=1000)).isoformat()


def test_the_decision_is_revalidated_under_the_write_lock_and_a_usable_result_wins(env, monkeypatch):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    real, calls = maintenance.definitive_outage, []

    def outage(record, now, ttl_s):
        calls.append(1)
        if len(calls) == 1:
            return timedelta(seconds=settings.gpu_unleasable_timeout_s + 5)       # the pre-check sees a long outage ...
        return real(None, now, ttl_s)                                             # ... but by the write lock it is gone

    monkeypatch.setattr(maintenance, "definitive_outage", outage)
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []
    assert len(calls) == 2 and job_row(engine, job_id)["state"] in ("QUEUED", "RETRY_SCHEDULED")


def test_a_leased_job_and_a_cpu_job_are_not_touched_by_the_gpu_rule(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base - timedelta(seconds=900), code=DEFINITIVE)
    store_at(engine, base, code=DEFINITIVE)
    lease = JobQueue(engine).lease("W" * 26, ResourceClass.GPU)
    assert lease is not None and lease.job_id == job_id                           # a worker holds it now
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=1)) == []
    assert job_row(engine, job_id)["state"] == "LEASED"
    cpu_run, cpu_job = queued_gpu_job(env, CPU_SNAPSHOT)
    age_job(engine, cpu_job, 5000)
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=1)) == []
    assert job_row(engine, cpu_job)["state"] in ("QUEUED", "RETRY_SCHEDULED")


# -- the definitive-code ALLOWLIST: passing the code-shape check never grants definitive semantics -----------


APPROVED_DEFINITIVE = ["PROBE_NOT_CONFIGURED", "GPU_DISABLED_BY_CONFIG", "CUDA_UNAVAILABLE", "CUBLAS_MISSING"]


def test_the_definitive_codes_are_exactly_the_four_approved_ones():
    # S1.2c added exactly one code: CUBLAS_MISSING (the pinned cuBLAS package or one of its DLLs is not installed).
    assert gpu_probe.DEFINITIVE_CODES == frozenset(APPROVED_DEFINITIVE)


@pytest.mark.parametrize("code", APPROVED_DEFINITIVE)
def test_only_the_allowlisted_codes_are_definitive_unavailable(code):
    assert gpu_probe.classify(False, code) == "DEFINITIVE_UNAVAILABLE"


@pytest.mark.parametrize("code", [
    "PROBE_TIMEOUT", "PROBE_CRASHED", "PROBE_BAD_OUTPUT", "PROBE_PENDING",                        # the probe's own states
    "OUT_OF_MEMORY", "INTERNAL_ERROR", "TEMPORARY_FAILURE", "IMPORT_ERROR", "DRIVER_BUSY",       # plausible child codes
    "FUTURE_VENDOR_ERROR", "NO_CUDA_DEVICE", "CUDA_INIT_FAILED", "DRIVER_ERROR",                  # valid shape, not allowlisted
    "cuda_unavailable", "CUDA_UNAVAILABLE ", "", None,                                            # near-misses and no code
    # S1.2c: every code the real probe emits besides the allowlisted ones, and near-misses of the new one
    "CUBLAS_LOAD_FAILED", "CUBLAS_SYMBOL_MISMATCH", "CUBLAS_UNTRUSTED", "GPU_RUNTIME_UNSUPPORTED",
    "PROBE_SKIPPED_GPU_BUSY", "MODEL_NOT_PINNED", "MODEL_NOT_PREPARED", "MODEL_INVALID", "DEVICE_QUERY_FAILED",
    "CT2_NOT_INSTALLED", "CT2_VERSION_MISMATCH", "CT2_IMPORT_FAILED", "CUDA_DEVICE_NOT_VISIBLE",
    "GPU_MODEL_LOAD_FAILED", "GPU_EXECUTION_FAILED", "GPU_OUTPUT_INVALID", "PROBE_INTERNAL_ERROR",
    "CUBLAS_MISSING_", "cublas_missing", "CUBLAS_MISSING ", "CUBLAS",
])
def test_every_other_failure_is_unknown_never_definitive(code):
    assert gpu_probe.classify(False, code) == "UNKNOWN"


def test_a_successful_result_is_usable_whatever_code_it_carries():
    assert gpu_probe.classify(True, None) == "USABLE" and gpu_probe.classify(True, "CUDA_UNAVAILABLE") == "USABLE"


@pytest.mark.parametrize("code,health", [
    ("CUDA_UNAVAILABLE", "DEFINITIVE_UNAVAILABLE"), ("OUT_OF_MEMORY", "UNKNOWN"), ("INTERNAL_ERROR", "UNKNOWN"),
    ("TEMPORARY_FAILURE", "UNKNOWN"), ("IMPORT_ERROR", "UNKNOWN"), ("DRIVER_BUSY", "UNKNOWN"),
    ("FUTURE_VENDOR_ERROR", "UNKNOWN"),
    ("CUBLAS_MISSING", "DEFINITIVE_UNAVAILABLE"), ("CUBLAS_LOAD_FAILED", "UNKNOWN"),
    ("CUBLAS_SYMBOL_MISMATCH", "UNKNOWN"), ("CUBLAS_UNTRUSTED", "UNKNOWN"), ("GPU_EXECUTION_FAILED", "UNKNOWN"),
])
def test_a_child_that_reports_a_code_is_classified_by_the_allowlist_end_to_end(code, health):
    out = ('{"ok": false, "error_code": "%s", "ctranslate2_version": null, "driver_version": null}' % code).encode()
    got = gpu_probe.normalize(out, 0, utcnow())
    assert (got.error_code, got.health, got.record["health"]) == (code, health, health)


def test_an_unknown_child_error_cannot_start_the_unusable_window(env):
    settings, engine, _account = env
    base = utcnow()
    store_at(engine, base, code="OUT_OF_MEMORY")
    store_at(engine, base + timedelta(seconds=300), code="FUTURE_VENDOR_ERROR")
    record = stored(engine)
    assert record["health"] == "UNKNOWN" and record["unusable_since"] is None
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=2000)) == []


def test_a_definitive_outage_broken_by_an_unknown_error_needs_a_new_full_window(env):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    store_at(engine, base, code=DEFINITIVE)
    store_at(engine, base + timedelta(seconds=300), code="OUT_OF_MEMORY")             # transient: breaks the window
    store_at(engine, base + timedelta(seconds=600), code=DEFINITIVE)
    assert stored(engine)["unusable_since"] == (base + timedelta(seconds=600)).isoformat()
    # 700 s after the ORIGINAL outage began, but only 100 s into the new window:
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=700)) == []
    assert job_row(engine, job_id)["state"] in ("QUEUED", "RETRY_SCHEDULED")
    assert maintenance.close_unleasable_gpu_jobs(
        settings, engine, now=base + timedelta(seconds=600 + settings.gpu_unleasable_timeout_s + 1)) == [job_id]


@pytest.mark.parametrize("code", ["OUT_OF_MEMORY", "INTERNAL_ERROR", "TEMPORARY_FAILURE", "IMPORT_ERROR", "DRIVER_BUSY",
                                  gpu_probe.TIMEOUT, gpu_probe.CRASHED, gpu_probe.BAD_OUTPUT,
                                  "CUBLAS_LOAD_FAILED", "CUBLAS_SYMBOL_MISMATCH", "CUBLAS_UNTRUSTED"])
def test_unknown_or_transient_probe_errors_never_terminalize_an_old_waiting_resource_job(env, code):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == job_id).values(state="WAITING_RESOURCE"))
    base = utcnow()
    for offset in (0, 300, 600, 900):                                              # repeated, spanning far more than the timeout
        store_at(engine, base + timedelta(seconds=offset), code=code)
    assert stored(engine)["unusable_since"] is None
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=950)) == []
    assert job_row(engine, job_id)["state"] == "WAITING_RESOURCE" and job_row(engine, job_id)["attempts"] == 0


@pytest.mark.parametrize("code", APPROVED_DEFINITIVE)
def test_each_approved_definitive_code_takes_part_in_the_continuous_outage_logic(env, code):
    settings, engine, _account = env
    run_id, job_id = old_gpu_job(env)
    base = utcnow()
    for offset in (0, 300, 600):
        store_at(engine, base + timedelta(seconds=offset), code=code)
    assert stored(engine)["unusable_since"] == base.isoformat()
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=599)) == []
    assert maintenance.close_unleasable_gpu_jobs(settings, engine, now=base + timedelta(seconds=601)) == [job_id]
    row = job_row(engine, job_id)
    assert row["state"] == "CANCELLED" and row["last_error"].startswith("GPU_DISABLED:") and row["attempts"] == 0


# -- GPU probe (G11) ---------------------------------------------------------------------------------------


def run_diag(mode: str, *, timeout_s: float = 30.0, extra_env: dict | None = None):
    return gpu_probe.run_probe([sys.executable, str(DIAG), mode], timeout_s=timeout_s,
                               env={**os.environ, **(extra_env or {})})


def test_a_healthy_probe_child_is_recorded_ok_with_a_parent_stamped_utc_time():
    before = utcnow()
    res = run_diag("ok")
    assert res.ok and res.error_code is None
    assert res.record["ctranslate2_version"] == "4.0.0" and res.record["driver_version"] == "616.92"
    probe = parse_probe(res.record)
    assert probe is not None and probe.ok and before <= probe.checked_at <= utcnow()
    assert probe.checked_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize("mode,code", [
    ("gpu_fail", "CUDA_UNAVAILABLE"), ("crash", gpu_probe.CRASHED), ("garbage", gpu_probe.BAD_OUTPUT),
    ("ok_but_nonzero_exit", gpu_probe.CRASHED), ("bad_code", gpu_probe.BAD_OUTPUT), ("flood", gpu_probe.BAD_OUTPUT),
])
def test_a_failing_crashing_or_lying_probe_child_is_never_ok(mode, code):
    res = run_diag(mode)
    assert (res.ok, res.error_code) == (False, code)
    assert parse_probe(res.record) is not None and not parse_probe(res.record).ok


def test_a_hung_probe_times_out_and_its_whole_process_tree_dies(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    res = run_diag("hang", timeout_s=2.0, extra_env={"PROBE_GRANDCHILD_PID_FILE": str(pid_file)})
    assert (res.ok, res.error_code) == (False, gpu_probe.TIMEOUT)
    grandchild = int(pid_file.read_text(encoding="utf-8"))
    from tests.helpers import pid_gone, wait_for

    wait_for(lambda: pid_gone(grandchild), timeout=10, what="the probe's grandchild to die")


def test_a_probe_that_cannot_start_is_a_crash_not_an_exception(tmp_path):
    res = gpu_probe.run_probe([str(tmp_path / "no-such-program.exe")], timeout_s=5.0)
    assert (res.ok, res.error_code) == (False, gpu_probe.CRASHED)


def test_deeply_nested_malformed_output_is_bad_output_and_never_escapes():
    now = utcnow()
    for payload in (b"[" * 4000, b"[" * 4096, b'{"a":' * 800 + b"1" + b"}" * 800):
        got = gpu_probe.normalize(payload, 0, now)                              # bounded (<= 4096 bytes) but too deep for json
        assert (got.ok, got.error_code, got.health) == (False, gpu_probe.BAD_OUTPUT, "UNKNOWN")
    res = run_diag("deep")
    assert (res.ok, res.error_code) == (False, gpu_probe.BAD_OUTPUT)


def test_the_probe_loop_survives_malformed_output_and_persists_the_normalized_result(env):
    settings, engine, _account = env
    scheduler = gpu_probe.GpuProbeScheduler(settings, engine, command=lambda: [sys.executable, str(DIAG), "deep"])
    assert scheduler.maybe_start() is True
    scheduler.join(60)
    record = stored(engine)
    assert record["error_code"] == gpu_probe.BAD_OUTPUT and record["health"] == "UNKNOWN" and record["ok"] is False
    assert not scheduler.running


class _FailingContainer:
    """A container whose attachment fails after the child exists (stands in for a Job Object error)."""

    def __init__(self, wait_for_file=None):
        self.wait_for_file, self.child_pid = wait_for_file, None
        self.terminated = self.closed = False

    def popen_kwargs(self):
        return {}

    def add(self, proc):
        self.child_pid = proc.pid
        if self.wait_for_file is not None:
            from tests.helpers import wait_for

            wait_for(lambda: self.wait_for_file.exists() and self.wait_for_file.read_text(encoding="utf-8").strip(),
                     timeout=20, what="the probe child to start its own child")
        raise OSError("cannot assign the process to the job object")

    def terminate_all(self, exit_code=1):
        self.terminated = True

    def close(self):
        self.closed = True


def test_a_failed_container_attachment_kills_and_reaps_the_child_and_its_descendants(tmp_path, monkeypatch):
    from tests.helpers import pid_gone, wait_for

    pid_file = tmp_path / "grandchild.pid"
    fake = _FailingContainer(wait_for_file=pid_file)
    monkeypatch.setattr(gpu_probe, "create_container", lambda: fake)
    res = run_diag("hang", timeout_s=30.0, extra_env={"PROBE_GRANDCHILD_PID_FILE": str(pid_file)})
    assert (res.ok, res.error_code, res.health) == (False, gpu_probe.CRASHED, "UNKNOWN")
    assert fake.closed and fake.terminated
    grandchild = int(pid_file.read_text(encoding="utf-8"))
    wait_for(lambda: pid_gone(fake.child_pid), timeout=10, what="the unattached probe child to die")
    wait_for(lambda: pid_gone(grandchild), timeout=10, what="the unattached probe child's own child to die")


def test_a_failed_container_attachment_is_reaped_even_when_the_container_itself_misbehaves(tmp_path, monkeypatch):
    from tests.helpers import pid_gone, wait_for

    class Broken(_FailingContainer):
        def terminate_all(self, exit_code=1):
            raise RuntimeError("terminate failed too")

        def close(self):
            self.closed = True
            raise RuntimeError("close failed too")

    fake = Broken()
    monkeypatch.setattr(gpu_probe, "create_container", lambda: fake)
    res = run_diag("hang", timeout_s=30.0, extra_env={"PROBE_GRANDCHILD_PID_FILE": str(tmp_path / "gc.pid")})
    assert (res.ok, res.error_code) == (False, gpu_probe.CRASHED)               # nothing escapes, even from a broken container
    wait_for(lambda: pid_gone(fake.child_pid), timeout=10, what="the unattached probe child to die")


def test_the_stored_probe_record_drives_the_device_pinning(env):
    settings, engine, _account = env
    gpu_probe.store_probe(engine, run_diag("ok"))
    with engine.connect() as conn:
        record = read_state(conn, "asr.gpu_probe")
        row = conn.execute(select(SystemState.__table__.c.updated_by)).scalar_one()
    assert row == "gpu_probe"
    now = utcnow()
    assert pin_at_finalize(CFG, gpu_enabled=True, probe=parse_probe(record), now=now)[0] == CFG.defaults.gpu
    gpu_probe.store_probe(engine, run_diag("gpu_fail"))
    with engine.connect() as conn:
        failed = parse_probe(read_state(conn, "asr.gpu_probe"))
    assert pin_at_finalize(CFG, gpu_enabled=True, probe=failed, now=utcnow())[0] == CFG.defaults.cpu


def test_the_production_child_without_a_prepared_model_never_pretends_the_gpu_is_healthy(env):
    """S1.2c replaced the PROBE_NOT_CONFIGURED placeholder with the real probe; without the pinned local probe model
    it can test nothing, so it says so (UNKNOWN), never "healthy" and never the old placeholder."""
    settings, engine, _account = env
    settings = settings.model_copy(update={"gpu_lock_name": f"test-{new_ulid()}"})     # never the factory's real lock
    res = gpu_probe.run_probe(gpu_probe.child_command(), timeout_s=120.0, env=worker_env(settings),
                              cwd=settings.project_root)
    assert (res.ok, res.error_code, res.health) == (False, "MODEL_NOT_PREPARED", "UNKNOWN")
    assert res.error_code != gpu_probe.NOT_CONFIGURED and not res.skipped
    assert not probe_usable(parse_probe(res.record), utcnow(), 900.0)


def test_the_probe_scheduler_runs_in_the_background_at_start_and_then_at_the_interval(env):
    settings, engine, _account = env
    settings = settings.model_copy(update={"gpu_probe_interval_s": 300.0, "gpu_probe_timeout_s": 30.0})
    clock = {"now": utcnow()}
    scheduler = gpu_probe.GpuProbeScheduler(settings, engine, command=lambda: [sys.executable, str(DIAG), "ok"],
                                            clock=lambda: clock["now"])
    assert scheduler.maybe_start() is True
    scheduler.join(60)
    with engine.connect() as conn:
        assert parse_probe(read_state(conn, "asr.gpu_probe")).ok
    assert scheduler.maybe_start() is False                                   # inside the interval
    clock["now"] += timedelta(seconds=301)
    assert scheduler.maybe_start() is True
    scheduler.join(60)


def test_with_the_gpu_disabled_the_scheduler_runs_no_child_and_keeps_a_definitive_disabled_record(env):
    settings, engine, _account = env
    settings = settings.model_copy(update={"gpu_enabled": False, "gpu_probe_interval_s": 300.0})
    clock = {"now": utcnow()}

    def must_not_run():
        raise AssertionError("no probe child may run while the GPU is disabled by configuration")

    scheduler = gpu_probe.GpuProbeScheduler(settings, engine, command=must_not_run, clock=lambda: clock["now"])
    assert scheduler.maybe_start() is True
    scheduler.join(30)
    first = stored(engine)
    assert first["error_code"] == gpu_probe.DISABLED_BY_CONFIG and first["health"] == "DEFINITIVE_UNAVAILABLE"
    assert first["unusable_since"] == first["checked_at"] and first["ok"] is False
    clock["now"] += timedelta(seconds=301)
    assert scheduler.maybe_start() is True
    scheduler.join(30)
    second = stored(engine)
    assert second["unusable_since"] == first["unusable_since"] and second["checked_at"] != first["checked_at"]


def test_the_supervisor_and_workers_import_no_asr_runtime():
    code = ("import sys\n"
            "import factory.backend.workers.supervisor, factory.backend.workers.runner, factory.backend.workers.watchdog\n"
            "import factory.backend.workers.gpu_probe, factory.backend.workers.probe_child, factory.backend.pipeline.maintenance\n"
            "import factory.backend.asr.gpu_runtime, factory.backend.asr.prepare_model, factory.cli\n"
            "heavy = {'ctranslate2', 'faster_whisper', 'numpy', 'torch', 'av', 'onnxruntime', 'tokenizers',\n"
            "         'huggingface_hub', 'nvidia'}\n"
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in heavy)\n"
            "if sys.platform == 'win32':\n"
            "    import ctypes\n"
            "    get = ctypes.WinDLL('kernel32').GetModuleHandleW\n"
            "    get.argtypes, get.restype = [ctypes.c_wchar_p], ctypes.c_void_p\n"
            "    bad += [d for d in ('cublas64_12.dll', 'cublasLt64_12.dll', 'ctranslate2.dll') if get(d)]\n"
            "print(bad)\nsys.exit(1 if bad else 0)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parent.parent, env={**os.environ, "PYTHONPATH": str(
                              Path(__file__).resolve().parent.parent)})
    assert done.returncode == 0, done.stdout + done.stderr


# -- sleep prevention (R6-6) ------------------------------------------------------------------------------


class RecordingGuard:
    def __init__(self, *, fail_prevent=False, fail_restore=False):
        self.events: list[str] = []
        self.fail_prevent, self.fail_restore = fail_prevent, fail_restore
        self.thread = None

    def prevent(self):
        self.thread = threading.get_ident()
        self.events.append("prevent")
        if self.fail_prevent:
            raise OSError("no power API")
        return True

    def restore(self):
        assert self.thread == threading.get_ident()          # the request is per thread: cleared on the same one
        self.events.append("restore")
        if self.fail_restore:
            raise OSError("boom")
        return True


def test_sleep_prevention_is_held_for_the_block_and_restored_after_success_and_failure():
    guard = RecordingGuard()
    with prevent_sleep(guard) as held:
        assert held is True and guard.events == ["prevent"]
    assert guard.events == ["prevent", "restore"]
    with pytest.raises(RuntimeError):
        with prevent_sleep(guard):
            raise RuntimeError("job failed")
    assert guard.events == ["prevent", "restore", "prevent", "restore"]


def test_a_sleep_prevention_failure_never_breaks_the_job():
    for guard in (RecordingGuard(fail_prevent=True), RecordingGuard(fail_restore=True)):
        with prevent_sleep(guard):
            ran = True
        assert ran and guard.events[-1] == "restore"
    with prevent_sleep(NullGuard()) as held:
        assert held is False


# -- runner: one-shot, sleep guard, progress channel -------------------------------------------------------


def enqueue(engine, stage: str, rc=ResourceClass.CPU) -> str:
    return JobQueue(engine).enqueue(JobSpec(stage=stage, resource_class=rc, payload={},
                                            idempotency_key=new_ulid())).job_id


def worker(settings, engine, handlers, guard, **kw):
    return Worker(settings, engine, ResourceClass.CPU, idle_exit_s=0.0, handlers=handlers, sleep_guard=guard, **kw)


def test_a_cpu_worker_exits_after_one_asr_job_and_leaves_the_next_job_alone(env):
    settings, engine, _account = env
    first, second = enqueue(engine, "s1.transcribe"), enqueue(engine, "s1.transcribe")
    seen = []

    def handler(ctx: JobContext):
        seen.append(ctx.lease.job_id)
        ctx.report_progress(counters={"segments": 1})
        return {"ok": True}

    guard = RecordingGuard()
    w = worker(settings, engine, {"s1.transcribe": handler}, guard)
    assert w.run() == 0
    assert seen == [first] and job_row(engine, first)["state"] == "COMPLETED"
    assert job_row(engine, second)["state"] == "QUEUED"                           # the recycled process took no more
    assert guard.events == ["prevent", "restore"]
    (attempt,) = (settings.temp_dir / first).iterdir()
    doc = progress.read_progress(attempt / progress.FILE_NAME)
    assert doc is not None and doc.execution.job_id == first and doc.counters == {"segments": 1}
    assert doc.execution.worker_uuid == w.uuid and doc.execution.pid == w.identity.pid


def test_the_asr_job_opens_its_progress_channel_before_the_handler_runs_and_restores_sleep_on_failure(env):
    settings, engine, _account = env
    job_id = enqueue(engine, "s1.transcribe")
    guard = RecordingGuard()
    observed = {}

    def handler(ctx: JobContext):
        found = progress.read_progress(ctx.attempt_dir / progress.FILE_NAME)
        observed["status"] = found.status if found else None
        observed["events"] = list(guard.events)
        raise RuntimeError("the model failed to load")

    worker(settings, engine, {"s1.transcribe": handler}, guard).run()
    assert observed == {"status": "STARTING", "events": ["prevent"]}
    assert guard.events == ["prevent", "restore"] and job_row(engine, job_id)["state"] == "FAILED"


def test_a_cancelled_asr_job_restores_sleep_too(env):
    settings, engine, _account = env
    enqueue(engine, "s1.transcribe")
    guard = RecordingGuard()

    def handler(ctx: JobContext):
        ctx.cancel.set()
        ctx.check_cancelled()

    worker(settings, engine, {"s1.transcribe": handler}, guard).run()
    assert guard.events == ["prevent", "restore"]


def test_normal_cpu_jobs_keep_their_behaviour_many_jobs_per_process_no_sleep_guard_no_progress(env):
    settings, engine, _account = env
    ids = [enqueue(engine, "x.cpu") for _ in range(3)]
    guard = RecordingGuard()
    w = worker(settings, engine, {"x.cpu": lambda ctx: {"pid": ctx.identity.pid}}, guard)
    assert w.run() == 0
    assert [job_row(engine, i)["state"] for i in ids] == ["COMPLETED"] * 3
    assert guard.events == []
    assert not any(settings.temp_dir.rglob(progress.FILE_NAME)) if settings.temp_dir.exists() else True


def test_a_failing_sleep_guard_does_not_fail_the_asr_job(env):
    settings, engine, _account = env
    job_id = enqueue(engine, "s1.transcribe")
    worker(settings, engine, {"s1.transcribe": lambda ctx: {"ok": True}}, RecordingGuard(fail_prevent=True)).run()
    assert job_row(engine, job_id)["state"] == "COMPLETED"


# -- supervisor integration --------------------------------------------------------------------------------


def test_the_watchdog_kill_goes_through_the_slot_container_and_is_reaped_without_backoff(env):
    settings, engine, _account = env
    sup = Supervisor(settings, engine)
    slot = sup.slots[0]
    slot.container = create_container()
    slot.proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **slot.container.popen_kwargs())
    slot.container.add(slot.proc)
    identity = identify(slot.proc.pid)
    try:
        assert sup._terminate_for_watchdog(slot.proc.pid, identity.create_time + 100) is False    # wrong identity
        assert slot.proc.poll() is None and slot.stopped_on_purpose is False
        assert sup._terminate_for_watchdog(slot.proc.pid, identity.create_time) is True
        slot.proc.wait(timeout=10)
        assert slot.stopped_on_purpose is True
        sup._reap(slot)
        assert slot.failures == 0 and slot.next_spawn_at == 0.0 and slot.proc is None
        assert slot.stopped_on_purpose is False
    finally:
        if slot.proc is not None:
            slot.proc.kill()


def test_the_supervisor_tick_runs_the_watchdog_and_starts_the_probe(env, child, monkeypatch):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress()
    settings = settings.model_copy(update={"asr_stall_s": 0.001, "cpu_workers": 0, "net_workers": 0, "pub_workers": 0,
                                           "ai_workers": 0, "gpu_enabled": False})
    sup = Supervisor(settings, engine)
    sup.started = True
    monkeypatch.setattr(sup, "_terminate_for_watchdog", lambda pid, ct: kill_with(proc)(pid, ct))
    sup.watchdog.terminate = sup._terminate_for_watchdog
    started = []
    monkeypatch.setattr(sup.probe, "maybe_start", lambda: started.append(1) or False)
    import time

    time.sleep(0.05)                                                           # progress older than the 1 ms limit
    sup.tick()
    assert not alive(proc) and job_row(engine, ctx.lease.job_id)["last_error"].startswith("ASR_STALLED")
    assert started


# -- contracts ---------------------------------------------------------------------------------------------


def test_the_only_asr_handler_runs_under_every_runtime_protection_and_the_markers_match_the_reconcile_reader():
    # S1.2b shipped the protections without a handler; S1.2c-B registers s1.transcribe under exactly those stages.
    from factory.backend.pipeline import transcribe

    handlers = load_handlers()
    assert {name: handlers[name] for name in set(handlers) & asr_runtime.ASR_STAGES} == \
        {"s1.transcribe": transcribe.transcribe}
    assert stages.TRANSCRIBE.job_stage in asr_runtime.ONE_SHOT_STAGES & asr_runtime.WATCHED_STAGES
    assert asr_runtime.OUTCOME_MARKERS == transition.SPECIFIC_JOB_OUTCOMES
    assert asr_runtime.ONE_SHOT_STAGES <= asr_runtime.ASR_STAGES and asr_runtime.WATCHED_STAGES <= asr_runtime.ASR_STAGES
    with pytest.raises(ValueError):
        asr_runtime.marker("SOMETHING_ELSE", "x")
    assert transition.job_outcome_marker(asr_runtime.marker("ASR_STALLED", "x")) == "ASR_STALLED"


# -- S1.2c-B: a cancelled ASR job whose native call never returns (DECISIONS S1.2c-B-CANCEL) ------------------------


def cancel_job(engine, ctx, *, ago_s: float) -> dict:
    """Cancel the job as the Control Center does, ``ago_s`` seconds ago; the job row as cancelled."""
    assert JobQueue(engine).cancel(ctx.lease.job_id, reason="cancelled in the Control Center")
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id)
                     .values(finished_at=utcnow() - timedelta(seconds=ago_s)))
    return job_row(engine, ctx.lease.job_id)


def test_a_cancelled_asr_job_that_stops_cooperatively_is_never_killed(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    with write_transaction(engine) as conn:                       # the runner saw it and left the job (IDLE, no job)
        conn.execute(update(WorkerRow.__table__).where(WorkerRow.worker_uuid == ctx.worker_uuid)
                     .values(state="IDLE", current_job_id=None))
    assert watchdog.observe_cancelled(engine, settings) == []
    assert watchdog.AsrWatchdog(engine, settings, kill_with(proc)).tick() == [] and alive(proc)


def test_a_cancelled_asr_job_hung_in_a_native_call_is_terminated_and_stays_cancelled(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    before = cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (cand,) = watchdog.observe_cancelled(engine, settings)
    assert (cand.job_id, cand.pid, cand.worker_uuid) == (ctx.lease.job_id, proc.pid, ctx.worker_uuid)
    out = watchdog.confirm_and_terminate_cancelled(engine, settings, cand, kill_with(proc))
    assert (out.action, out.new_state) == (watchdog.CANCEL_KILLED, "CANCELLED") and not alive(proc)
    assert job_row(engine, ctx.lease.job_id) == before                       # the kill wrote nothing
    recover(settings, engine, remove_tmp=False)                              # the dead worker is reaped later ...
    after = job_row(engine, ctx.lease.job_id)
    assert (after["state"], after["attempts"], after["last_error"]) == ("CANCELLED", before["attempts"],
                                                                        before["last_error"])   # ... never retried
    assert transition.reconcile_serial(engine) == [(run_id, "STAGE_CANCELLED")]
    assert run_row(engine, run_id)["outcome_code"] == "STAGE_CANCELLED"


def test_the_watchdog_tick_runs_the_cancellation_kill(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (out,) = watchdog.AsrWatchdog(engine, settings, kill_with(proc)).tick()
    assert out.action == watchdog.CANCEL_KILLED and not alive(proc)


def test_within_the_grace_a_cancelled_job_is_left_to_stop_by_itself(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    cancel_job(engine, ctx, ago_s=1)
    assert watchdog.observe_cancelled(engine, settings) == []
    forced = watchdog.CancelledCandidate(ctx.lease.job_id, ctx.worker_uuid, proc.pid, ctx.identity.create_time,
                                         "s1.transcribe")
    out = watchdog.confirm_and_terminate_cancelled(engine, settings, forced, kill_with(proc))
    assert out.action == watchdog.SKIPPED and "grace" in out.detail and alive(proc)


@pytest.mark.parametrize("change", ["pid", "create_time", "other_job", "stopped", "reused_pid"])
def test_a_stale_cancellation_candidate_can_never_kill_another_process(env, child, change):
    settings, engine, run_id, proc, ctx = armed(env, child)
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (cand,) = watchdog.observe_cancelled(engine, settings)
    values = {"pid": {"pid": proc.pid + 7}, "create_time": {"process_create_time": ctx.identity.create_time + 100},
              "other_job": {"current_job_id": new_ulid()}, "stopped": {"state": "STOPPED"}}.get(change)
    if values is not None:
        with write_transaction(engine) as conn:
            conn.execute(update(WorkerRow.__table__).where(WorkerRow.worker_uuid == ctx.worker_uuid).values(**values))
    else:                                       # the PID now belongs to another process: another create time
        cand = watchdog.CancelledCandidate(cand.job_id, cand.worker_uuid, cand.pid, cand.create_time + 100, cand.stage)
    out = watchdog.confirm_and_terminate_cancelled(engine, settings, cand, kill_with(proc))
    assert out.action == watchdog.SKIPPED and alive(proc)


def test_a_progress_record_naming_another_process_blocks_the_cancellation_kill(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    other = progress.Execution(ctx.lease.job_id, ctx.lease.token, ctx.worker_uuid, proc.pid + 1,
                               ctx.identity.create_time)
    progress.ProgressWriter(ctx.attempt_dir / progress.FILE_NAME, other, "s1.transcribe").update()
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (cand,) = watchdog.observe_cancelled(engine, settings)
    out = watchdog.confirm_and_terminate_cancelled(engine, settings, cand, kill_with(proc))
    assert out.action == watchdog.SKIPPED and "progress" in out.detail and alive(proc)


def test_a_matching_progress_record_does_not_block_the_cancellation_kill(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    ctx.report_progress(counters={"segments": 3})                    # this very execution
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (cand,) = watchdog.observe_cancelled(engine, settings)
    assert watchdog.confirm_and_terminate_cancelled(engine, settings, cand, kill_with(proc)).action == \
        watchdog.CANCEL_KILLED


def test_only_cancelled_jobs_of_one_shot_asr_stages_are_cancellation_candidates(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    late = utcnow() + timedelta(seconds=settings.asr_cancel_grace_s + 5)
    assert watchdog.observe_cancelled(engine, settings, now=late) == []       # RUNNING, not cancelled
    cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    with write_transaction(engine) as conn:
        conn.execute(update(Job.__table__).where(Job.id == ctx.lease.job_id).values(stage="diag.sleep"))
    assert watchdog.observe_cancelled(engine, settings) == []               # not an ASR stage: never killed for a cancel


def test_a_process_that_survives_the_cancellation_kill_is_reported(env, child):
    settings, engine, run_id, proc, ctx = armed(env, child)
    before = cancel_job(engine, ctx, ago_s=settings.asr_cancel_grace_s + 5)
    (cand,) = watchdog.observe_cancelled(engine, settings)
    out = watchdog.confirm_and_terminate_cancelled(engine, settings, cand, lambda pid, ct: False, confirm_s=0.3)
    assert out.action == watchdog.TERMINATE_FAILED and alive(proc) and job_row(engine, ctx.lease.job_id) == before


# -- S1.2c-B: a process that ran a native ASR job ends without interpreter teardown (DECISIONS S1.2c-B-EXIT) --------


DRIVER = Path(__file__).resolve().parent / "native_exit_driver.py"


@pytest.mark.parametrize("stage,teardown", [("s1.transcribe", False), ("diag.noop", True)])
def test_only_a_process_that_ran_a_one_shot_asr_job_skips_interpreter_teardown(fast, fast_engine, tmp_path, stage,
                                                                               teardown):
    job_id = JobQueue(fast_engine).enqueue(JobSpec(stage=stage, resource_class=ResourceClass.CPU, payload={},
                                                   idempotency_key=new_ulid())).job_id
    marker_file = tmp_path / "teardown.txt"
    done = subprocess.run([worker_python(), str(DRIVER), stage, str(marker_file)], env=worker_env(fast),
                          capture_output=True, timeout=120)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    assert marker_file.exists() is teardown                                   # atexit ran only without os._exit
    with fast_engine.connect() as conn:
        job = conn.execute(select(Job.__table__).where(Job.id == job_id)).mappings().one()
        workers = conn.execute(select(WorkerRow.__table__)).mappings().all()
    assert job["state"] == "COMPLETED" and job["result"] == {"ran": stage}
    assert [w["state"] for w in workers] == ["STOPPED"] and workers[0]["current_job_id"] is None
    log_text = (fast.logs_dir / "native-exit.jsonl").read_text(encoding="utf-8")
    assert "worker.stopped" in log_text                                       # flushed before the exit

