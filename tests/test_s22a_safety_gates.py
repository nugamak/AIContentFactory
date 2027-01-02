
"""S2.2A safety gates: real hashing, exact approval races, transcript and late-winner integrity."""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from master_helpers import (
    Spy, artifact_row, file_of, item_row, masters_of, render_ctx, rendered, request, run, short_version, version_row,
)
from master_helpers import media as _media
from master_helpers import s2 as _s2
from test_pipeline_prepare import env as _prepare_env
from test_s2_approval import approve, decisions_of, refused
from test_s2_approval_render import _crashed_after_commit

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.pipeline import artifacts
from factory.backend.review import master, render, service

prepare_env, media, s2 = _prepare_env, _media, _s2
_art = Artifact.__table__


def change_preserving_stat(path: Path) -> None:
    before = path.stat()
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    path.write_bytes(data)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    now = path.stat()
    assert (now.st_size, now.st_mtime_ns, now.st_ino) == (before.st_size, before.st_mtime_ns, before.st_ino)


def fake_tools(tmp_path, monkeypatch):
    paths = [tmp_path / ("ffmpeg" + ff.EXE), tmp_path / ("ffprobe" + ff.EXE)]
    for path in paths:
        path.write_bytes(b"synthetic executable bytes A")
    tools = ff.FFmpegTools(*paths)
    monkeypatch.setattr(ff, "run", lambda exe, args, **kw: ff.RunResult(0, f"{exe.stem} version test\n", ""))
    return tools


def test_review_read_fingerprints_overlap_with_one_helper(tmp_path, monkeypatch, fast_engine):
    tools = fake_tools(tmp_path, monkeypatch)
    expected = master.runtime(tools)
    assert expected is not None
    original = ff.fingerprint
    caller = threading.current_thread()
    together = threading.Barrier(2)
    finished = threading.Event()
    calls = {}

    def check(pair, tool, *, fresh):
        assert fresh and pair == expected.tools
        calls[tool] = threading.current_thread()
        together.wait(timeout=10)
        if tool == "ffmpeg":
            assert finished.wait(timeout=10)
        result = original(pair, tool, fresh=fresh)
        if tool == "ffprobe":
            finished.set()
        return result

    monkeypatch.setattr(ff, "fingerprint", check)
    assert service.inbox(fast_engine, new_ulid(), tools=tools) == {"runs": []}
    assert len({caller, calls["ffmpeg"], calls["ffprobe"]}) == 2


def test_review_read_uses_serial_path_when_helper_busy(tmp_path, monkeypatch):
    tools = fake_tools(tmp_path, monkeypatch)
    expected = master.runtime(tools)
    original = ff.fingerprint
    caller = threading.current_thread()
    calls = []

    def check(pair, tool, *, fresh):
        assert fresh and threading.current_thread() is caller
        calls.append(tool)
        return original(pair, tool, fresh=fresh)

    monkeypatch.setattr(ff, "fingerprint", check)
    with master._READ_HELPER:
        assert master.runtime(tools, parallel=True) == expected
    assert master.runtime(tools) == expected
    assert calls == ["ffmpeg", "ffprobe"] * 2


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_review_read_rechecks_both_tools_around_version(tmp_path, monkeypatch, tool):
    tools = fake_tools(tmp_path, monkeypatch)
    before = master.runtime(tools)
    path = getattr(tools, tool)
    change_preserving_stat(path)
    changed = master.runtime(tools, parallel=True)
    assert getattr(before, tool) != getattr(changed, tool)
    assert changed == master.runtime(tools)
    run = ff.run

    def change_during_version(exe, args, **kw):
        if exe == path:
            change_preserving_stat(path)
        return run(exe, args, **kw)

    monkeypatch.setattr(ff, "run", change_during_version)
    assert master.runtime(tools, parallel=True) is None


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_real_fingerprint_helper_bypasses_warmed_stat_key(tmp_path, monkeypatch, tool):
    tools = fake_tools(tmp_path, monkeypatch)
    first = ff.fingerprint(tools, tool)
    runtime = master.runtime(tools)
    path = getattr(tools, tool)
    change_preserving_stat(path)
    assert ff.fingerprint(tools, tool) == first                # the legacy hint cache really is warm
    fresh = ff.fingerprint(tools, tool, fresh=True)
    assert fresh.sha256 == ff.fingerprint_of(hashlib.sha256(path.read_bytes()).hexdigest(),
                                            f"{tool} version test\n")
    assert fresh != first
    changed = master.runtime(tools)
    assert getattr(changed, tool) == fresh
    assert getattr(runtime, tool) != getattr(changed, tool)


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
@pytest.mark.parametrize("fail_at", [None, 1, 2])
def test_fresh_binary_streams_twice_and_never_uses_a_warm_hint_on_read_error(
    tmp_path, monkeypatch, tool, fail_at
):
    tools = fake_tools(tmp_path, monkeypatch)
    path = getattr(tools, tool)
    path.write_bytes(b"MZ" + b"x" * (1024 * 1024) + b"tail")
    expected = ff.fingerprint(tools, tool)
    assert expected.sha256 == ff.fingerprint_of(hashlib.sha256(path.read_bytes()).hexdigest(),
                                                f"{tool} version test\n")
    real_digest, real_run = hashlib.file_digest, ff.run
    reads, events = [], []

    def digest(stream, algorithm):
        assert Path(stream.name) == path and stream.tell() == 0
        reads.append(stream)
        events.append("hash")
        if len(reads) == fail_at:
            stream.read(17)
            raise OSError("interrupted binary read")
        return real_digest(stream, algorithm)

    def version(*args, **kwargs):
        events.append("version")
        return real_run(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(hashlib, "file_digest", digest)
        patch.setattr(ff, "run", version)
        result = ff.fingerprint(tools, tool, fresh=True)
    assert events == (["hash"] if fail_at == 1 else ["hash", "version", "hash"])
    assert all(stream.closed for stream in reads)
    assert result == (None if fail_at else expected)


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_fresh_fingerprint_refuses_mutation_during_version(tmp_path, monkeypatch, tool):
    tools = fake_tools(tmp_path, monkeypatch)
    ff.fingerprint(tools, tool)
    def changing(exe, args, **kw):
        change_preserving_stat(exe)
        return ff.RunResult(0, f"{exe.stem} version test\n", "")
    monkeypatch.setattr(ff, "run", changing)
    assert ff.fingerprint(tools, tool, fresh=True) is None


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_pre_execution_guard_uses_real_helper_and_never_invokes_changed_tool(tmp_path, monkeypatch, tool):
    tools = fake_tools(tmp_path, monkeypatch)
    rt = master.runtime(tools)
    path = getattr(tools, tool)
    change_preserving_stat(path)
    calls = []
    attempt = object.__new__(render._Attempt)
    attempt.runtime = rt
    attempt.ctx = SimpleNamespace(cancel=threading.Event())
    attempt.deps = render.Deps(run=lambda *a, **kw: calls.append(a))
    with pytest.raises(master.MasterFailed, match="EXECUTION_IDENTITY_CHANGED"):
        attempt._tool(path, ["-i", "unused"], 1)
    assert calls == []



def test_pre_execution_guard_rejects_an_unregistered_executable_before_any_call(tmp_path, monkeypatch):
    tools = fake_tools(tmp_path, monkeypatch)
    rt = master.runtime(tools)
    unexpected = tmp_path / ("unexpected" + ff.EXE)
    unexpected.write_bytes(tools.ffprobe.read_bytes())  # equal bytes do not authorize a third path
    version_calls, media_calls = [], []
    version_run = ff.run
    def version(exe, args, **kw):
        version_calls.append(exe)
        return version_run(exe, args, **kw)
    monkeypatch.setattr(ff, "run", version)
    def execute(exe, args, **kw):
        media_calls.append(exe)
        return ff.RunResult(0, "", "")
    attempt = object.__new__(render._Attempt)
    attempt.runtime = rt
    attempt.ctx = SimpleNamespace(cancel=threading.Event())
    attempt.deps = render.Deps(run=execute)
    with pytest.raises(master.MasterFailed, match="EXECUTION_IDENTITY_CHANGED"):
        attempt._tool(unexpected, ["-i", "unused"], 1)
    assert version_calls == []
    assert media_calls == []


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_pre_execution_guard_freshly_checks_and_invokes_the_same_pinned_tool(tmp_path, monkeypatch, tool):
    tools = fake_tools(tmp_path, monkeypatch)
    rt = master.runtime(tools)                         # fingerprints are already cached
    path = getattr(rt.tools, tool)
    version_calls, media_calls = [], []
    version_run = ff.run
    def version(exe, args, **kw):
        version_calls.append((exe, args))
        return version_run(exe, args, **kw)
    monkeypatch.setattr(ff, "run", version)
    result = ff.RunResult(0, "checked media result", "")
    def execute(exe, args, **kw):
        media_calls.append((exe, args, kw))
        return result
    attempt = object.__new__(render._Attempt)
    attempt.runtime = rt
    attempt.ctx = SimpleNamespace(cancel=threading.Event())
    attempt.deps = render.Deps(run=execute)
    args = ["-i", "unused"]
    assert attempt._tool(path, args, 7) is result
    assert version_calls == [(path, ["-hide_banner", "-version"])]
    assert media_calls == [(path, args, {"timeout": 7, "cancel": attempt.ctx.cancel})]


def test_runtime_invokes_resolved_targets_not_the_configured_shim(tmp_path, monkeypatch):
    tools = fake_tools(tmp_path, monkeypatch)
    shim = tmp_path / "shim.exe"
    shim.write_bytes(b"shim")
    original = ff.encoding_binary
    monkeypatch.setattr(ff, "encoding_binary",
                        lambda exe, tool="ffmpeg": tools.ffmpeg if exe == shim else original(exe, tool))
    rt = master.runtime(ff.FFmpegTools(shim, tools.ffprobe))
    assert rt.tools == tools
    calls = []
    attempt = object.__new__(render._Attempt)
    attempt.runtime = rt
    attempt.ctx = SimpleNamespace(cancel=threading.Event())
    def execute(exe, args, **kw):
        calls.append(exe)
        return ff.RunResult(0, "", "")
    attempt.deps = render.Deps(run=execute)
    assert attempt._tool(rt.tools.ffmpeg, [], 1).ok
    assert calls == [tools.ffmpeg]


def test_t1_approval_hashes_again_after_stream_cache_warm_and_stat_preserving_damage(s2, monkeypatch):
    row = s2.items[0]
    version, made = rendered(s2, row)
    service.master_file(s2.engine, s2.paths, s2.account, row["id"], made["id"])
    change_preserving_stat(file_of(s2, made))
    calls = []
    real = artifacts.sha256_checked
    def hashing(path, *args):
        calls.append(path)
        return real(path, *args)
    monkeypatch.setattr(artifacts, "sha256_checked", hashing)
    refused("RENDER_UNAVAILABLE", approve, s2, row, version["id"], made["id"])
    assert file_of(s2, made) in calls
    assert decisions_of(s2, row["id"]) == []
    assert artifact_row(s2, made["id"])["state"] == "FAILED"


@pytest.mark.parametrize("mutation", ["new_version", "demote", "replace"])
def test_t3_mutation_after_successful_real_g2_never_approves_another_subject(s2, monkeypatch, mutation):
    row = s2.items[0]
    version, made = rendered(s2, row)
    approve(s2, row, version["id"], made["id"])
    current = item_row(s2, row["id"])
    service.review(s2.engine, s2.paths, s2.account, row["id"], decision="CLEARED",
                   expected_item_version=current["version"], edit_version_id=version["id"])
    history = decisions_of(s2, row["id"])
    before = item_row(s2, row["id"])
    real = service._g2
    replacement = {}
    def g2_then_mutate(*args):
        checked = real(*args)
        assert checked.intact and checked.artifact_id == made["id"]   # actual SHA, not a fabricated G2 result
        if mutation == "new_version":
            short_version(s2, row, words=6)
        else:
            with write_transaction(s2.engine) as conn:
                assert artifacts.demote_complete(conn, made["id"])
                if mutation == "replace":
                    new_id = new_ulid()
                    rel = made["rel_path"].replace(made["id"], new_id)
                    s2.paths.resolve_rel(s2.account, rel).write_bytes(file_of(s2, made).read_bytes())
                    conn.execute(_art.insert().values(**{**made, "id": new_id, "rel_path": rel}))
                    replacement["id"] = new_id
        return checked
    monkeypatch.setattr(service, "_g2", g2_then_mutate)
    code = "STALE_VERSION" if mutation == "new_version" else "RENDER_UNAVAILABLE"
    refused(code, approve, s2, row, version["id"], made["id"], expected=before["version"])
    assert decisions_of(s2, row["id"]) == history
    assert item_row(s2, row["id"])["review_state"] != "APPROVED"
    if replacement:
        assert artifact_row(s2, replacement["id"])["state"] == "COMPLETE"


@pytest.mark.parametrize("path", ["new_worker", "worker_reuse", "request_reuse", "approval"])
def test_a1_full_transcript_sha_for_new_and_reuse_but_not_captionless_approval(s2, path):
    row = s2.items[0]
    if path == "worker_reuse":
        made, ctx = _crashed_after_commit(s2, row)
        version = artifact_row(s2, made["id"])["producer"]["rendered_for_edit_version_id"]
        version = version_row(s2, version)
    elif path in ("request_reuse", "approval"):
        version, made = rendered(s2, row)
    else:
        version = short_version(s2, row)
        request(s2, row, version["id"])
        ctx = render_ctx(s2)
    transcript = artifact_row(s2, version["payload"]["transcript"]["artifact_id"])
    change_preserving_stat(file_of(s2, transcript))
    if path == "request_reuse":
        refused("TRANSCRIPT_CHANGED", request, s2, row, version["id"])
    elif path == "approval":
        assert approve(s2, row, version["id"], made["id"])["item"]["review_state"] == "APPROVED"
    else:
        spy = Spy()
        with pytest.raises(PermanentJobError, match="TRANSCRIPT_CHANGED"):
            run(ctx, spy)
        assert spy.calls == []


@pytest.mark.parametrize("damage", ["missing", "corrupt", "transcript"])
def test_late_winner_requires_real_master_and_transcript_g2(s2, monkeypatch, damage):
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    real_commit = render.commit_master
    seen = {}
    def winner_first(engine, **kw):
        loser = kw["row"]
        new_id = new_ulid()
        rel = loser["rel_path"].replace(loser["id"], new_id)
        target = s2.paths.resolve_rel(s2.account, rel)
        if damage != "missing":
            target.write_bytes(kw["final"].read_bytes())
            if damage == "corrupt":
                change_preserving_stat(target)
        with write_transaction(engine) as conn:
            conn.execute(_art.insert().values(**{**loser, "id": new_id, "rel_path": rel}))
        if damage == "transcript":
            tr = artifact_row(s2, version["payload"]["transcript"]["artifact_id"])
            change_preserving_stat(file_of(s2, tr))
        seen.update(id=new_id, loser=kw["final"])
        return real_commit(engine, **kw)
    monkeypatch.setattr(render, "commit_master", winner_first)
    error = PermanentJobError if damage == "transcript" else TransientJobError
    with pytest.raises(error, match="TRANSCRIPT_CHANGED" if damage == "transcript" else "late winner"):
        run(render_ctx(s2))
    assert not seen["loser"].exists()
    assert artifact_row(s2, seen["id"])["state"] == ("COMPLETE" if damage == "transcript" else "FAILED")
    assert decisions_of(s2, row["id"]) == []


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_worker_rejects_stat_preserving_real_executable_change(s2, tmp_path, monkeypatch, tool):
    """Only an isolated copy is modified; real version subprocess and real fingerprint helper run."""
    import shutil

    original = getattr(s2.tools, tool)
    source = ff.encoding_binary(original, tool)
    copy = tmp_path / (tool + ff.EXE)
    shutil.copy2(source, copy)
    with copy.open("ab") as stream:
        stream.write(b"A")                          # harmless overlay; also executable on ELF/PE builds
    tools = ff.FFmpegTools(copy if tool == "ffmpeg" else s2.tools.ffmpeg,
                           copy if tool == "ffprobe" else s2.tools.ffprobe)
    first = ff.fingerprint(tools, tool)
    assert first is not None
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"], tools=tools)
    change_preserving_stat(copy)
    assert ff.fingerprint(tools, tool) == first      # prove the real process cache would accept stale identity
    monkeypatch.setattr(ff, "locate", lambda candidates: tools)
    spy = Spy()
    with pytest.raises(PermanentJobError, match="EXECUTION_IDENTITY_CHANGED"):
        run(render_ctx(s2), spy)
    assert spy.calls == []
    assert masters_of(s2, row["id"], None) == []
