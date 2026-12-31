"""S2.2A: the APPROVAL_RENDER master and the ``s2.approval_render`` worker on a real COMPLETED S1 run, the real queue,
rows, files and FFmpeg (DECISIONS S2.2-*): the frozen identity and recipe, the shared S1 primitives, the colour path,
the render, its QA, reuse and demotion, the fenced commit, failures, cancellation, recovery and the orphan-sweep race.
Faults inside a commit are injected by wrapping the production function, so the production transaction runs."""

from __future__ import annotations

import json
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
from master_helpers import (
    SECOND,
    Spy,
    artifact_row,
    file_of,
    flip,
    harness,
    item_row,
    masters_of,
    probe,
    render_ctx,
    render_jobs,
    rendered,
    request,
    run,
    run_files,
    short_version,
    source_row,
    status,
    truncate,
    version_row,
)
from master_helpers import media as _media
from master_helpers import s2 as _s2
from review_helpers import run_snapshot, s1_fields
from sqlalchemy import update
from test_pipeline_prepare import env as _prepare_env
from test_pipeline_rank import items_of, take_over

from factory.backend.core import ffmpeg as ff
from factory.backend.core.atomic import sha256_file
from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline import maintenance
from factory.backend.pipeline import preview as pv
from factory.backend.pipeline import quality as s1qa
from factory.backend.review import master, render, service
from factory.backend.workers.context import JobCancelled
from factory.backend.workers.handlers import load_handlers
from factory.backend.workers.runner import Worker

prepare_env, media, s2 = _prepare_env, _media, _s2
_art, _jobs = Artifact.__table__, Job.__table__


def due_now(s2, job_id: str) -> None:
    """A retry whose backoff has passed (the queue's own backoff is random)."""
    with write_transaction(s2.engine) as conn:
        conn.execute(update(_jobs).where(_jobs.c.id == job_id).values(next_attempt_at=utcnow() - timedelta(seconds=1)))


# -- the frozen identity and recipe (S2.2-KEY, S2.2-PROFILE, S2.2-QA-IDENTITY) ------------------------------------------

def test_the_render_and_qa_identities_pin_their_semantics():
    """Pin the base recipe, optional clip clock and technical checks independently."""
    assert master.CLIP_CLOCK_ALGO == "s2.approval.clip-clock/1"
    assert (master.RENDER_ALGO, master.QA_ALGO, master.STAGE, master.ARTIFACT_CLASS) == (
        "s2.approval.render/1", "s2.approval.qa/1", "s2.approval_render", "APPROVAL_RENDER")
    p = master.PROFILE
    assert (p["width"], p["height"], p["fps"], p["pix_fmt"], p["video_codec"], p["preset"], p["crf"], p["profile"],
            p["gop"], p["threads"]) == (1080, 1920, 30, "yuv420p", "libx264", "medium", 20, "high", 60, 8)
    assert (p["audio_codec"], p["audio_rate"], p["audio_channels"], p["audio_bitrate"], p["blur"], p["faststart"]) == (
        "aac", 48000, 2, "192k", "boxblur=30:2", True)
    assert p["color"]["refused_transfers"] == ["arib-std-b67", "smpte2084"] and p["color"]["output"] == "bt709"
    assert master.QA_PROFILE == {
        "video_codec": "h264", "audio_codec": "aac", "width": 1080, "height": 1920, "fps": 30,
        "duration_tolerance_us": 100_000, "black_min_percent": 95, "blackdetect": "d=0:pix_th=0.10",
        "silent_max_volume_db_x10": -600, "err_detect": "bitstream+buffer+explode", "decoder_threads": 1}
    assert master.TAG == "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
    assert (master.PRIORITY, master.MAX_RANGE_US) == (10, 600_000_000)


def test_the_producer_key_commits_every_byte_and_qualification_input_and_nothing_else():
    facts = master.SourceFacts(duration_us=100 * SECOND, video_index=0, audio_index=1)

    def key(**over):
        args = {"edit_payload_sha256": "e" * 64, "facts": facts, "ffmpeg_fingerprint": "f" * 64,
                "ffprobe_fingerprint": "p" * 64, **over}
        source, item = args.pop("source", "s" * 64), args.pop("item", "I" * 26)
        return master.master_key(source, master.render_params(**args), item)

    base = key()
    assert base == key()                                                         # deterministic
    for change in ({"edit_payload_sha256": "d" * 64}, {"ffmpeg_fingerprint": "g" * 64},
                   {"ffprobe_fingerprint": "q" * 64},                            # through the QA identity
                   {"facts": master.SourceFacts(100 * SECOND, 1, 0)}, {"source": "t" * 64}, {"item": "J" * 26}):
        assert key(**change) != base, change
    params = master.render_params(edit_payload_sha256="e" * 64, facts=facts, ffmpeg_fingerprint="f" * 64,
                                  ffprobe_fingerprint="p" * 64)
    assert set(params) == {"algo", "edit_payload_sha256", "profile", "video_stream_index", "audio_stream_index",
                           "ffmpeg_fingerprint_sha256", "qa_identity"}                # no version id, job or time
    assert params["qa_identity"] == master.qa_identity("f" * 64, "p" * 64)
    assert master.qa_identity("f" * 64, "p" * 64) != s1qa.qa_identity("f" * 64, "p" * 64)   # separate identities


def test_the_s1_preview_graphs_are_byte_for_byte_the_s1_4_ones():
    """S2.2-SHARED: the shared framing module gives S1 exactly the strings ``s1.preview/1`` rendered before S2.2."""
    assert pv.FRAMING_GRAPHS == {
        "CENTER": "scale='trunc(iw*sar/2)*2':ih,setsar=1,scale=720:1280:force_original_aspect_ratio=increase,"
                  "crop=720:1280,setsar=1,fps=30,format=yuv420p",
        "FIT_BLUR": "scale='trunc(iw*sar/2)*2':ih,setsar=1,split=2[bg][fg];[bg]scale=720:1280:force_original_aspect_"
                    "ratio=increase,crop=720:1280,boxblur=20:2[b];[fg]scale=720:1280:force_original_aspect_ratio="
                    "decrease:force_divisible_by=2[f];[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p"}
    assert pv.ALGO == "s1.preview/1" and s1qa.QA_ALGO == "s1.qa/2"


def test_the_master_argv_converts_once_tags_the_frames_and_is_an_explicit_list():
    color = master.SourceColor("smpte170m", "limited", {})
    args = master.render_args(Path("C:/media/a b.mp4"), Path("C:/tmp/o.mp4"), start_us=1_500_000, end_us=3_250_000,
                              framing_policy="CENTER", video_index=0, audio_index=1, color=color, video_offset_us=0)
    graph = args[args.index("-filter_complex") + 1]
    assert graph == ("[0:0]scale='trunc(iw*sar/2)*2':ih:in_color_matrix=smpte170m:out_color_matrix=bt709:in_range="
                     "limited:out_range=limited,setsar=1,scale=1080:1920:force_original_aspect_ratio=increase,"
                     "crop=1080:1920,setsar=1,setpts='if(eq(N,0)*eq(round(PTS*TB*30),1),0,PTS)',fps=30,format=yuv420p,"
                     "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv,trim=end_pts=53[v]")
    assert graph.count("in_color_matrix") == 1                                    # one conversion, at the first scale
    assert args[:12] == ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-ss", "1.500000", "-t", "1.750000",
                         "-i", str(Path("C:/media/a b.mp4")), "-filter_complex"]   # a path with spaces stays whole
    for option, value in (("-preset", "medium"), ("-crf", "20"), ("-threads", "8"), ("-b:a", "192k"),
                          ("-ar", "48000"), ("-colorspace", "bt709"), ("-color_trc", "bt709"),
                          ("-color_primaries", "bt709"), ("-color_range", "tv"), ("-movflags", "+faststart")):
        assert args[args.index(option) + 1] == value
    fit = master.render_args(Path("a.mp4"), Path("o.mp4"), start_us=0, end_us=SECOND, framing_policy="FIT_BLUR",
                             video_index=2, audio_index=0, color=color)
    fit_graph = fit[fit.index("-filter_complex") + 1]
    assert fit_graph.startswith("[0:2]") and "boxblur=30:2" in fit_graph and fit[fit.index("-af") - 1] == "0:0"
    with pytest.raises(master.MasterFailed, match="RENDER_INPUT_INVALID"):
        master.render_args(Path("a.mp4"), Path("o.mp4"), start_us=0, end_us=SECOND, framing_policy="SMART",
                           video_index=0, audio_index=1, color=color)


@pytest.mark.parametrize(("stream", "matrix", "rng"), [
    ({"color_space": "bt709", "color_range": "tv", "width": 1920, "height": 1080}, "bt709", "limited"),
    ({"color_space": "smpte170m", "width": 640, "height": 360}, "smpte170m", "limited"),
    ({"color_space": "bt470bg", "width": 720, "height": 576}, "bt470", "limited"),
    ({"color_space": "bt2020nc", "color_transfer": "bt2020-10", "width": 3840, "height": 2160}, "bt2020", "limited"),
    ({"width": 1280, "height": 720}, "bt709", "limited"),                        # untagged HD
    ({"width": 1080, "height": 1920}, "bt709", "limited"),                       # untagged vertical HD
    ({"width": 640, "height": 480}, "smpte170m", "limited"),                     # untagged SD
    ({"color_space": "unknown", "width": 720, "height": 576}, "smpte170m", "limited"),
    ({"color_range": "pc", "width": 1920, "height": 1080}, "bt709", "full"),
    ({"pix_fmt": "yuvj420p", "width": 1920, "height": 1080}, "bt709", "full"),
    ({"pix_fmt": "yuvj420p", "color_range": "tv", "width": 1920, "height": 1080}, "bt709", "limited"),
])
def test_the_source_colour_rules(stream, matrix, rng):
    color = master.source_color(stream)
    assert (color.matrix, color.range) == (matrix, rng)


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_known_hdr_is_refused_before_any_conversion(transfer):
    with pytest.raises(master.MasterFailed, match="SOURCE_UNSUPPORTED_HDR"):
        master.source_color({"color_space": "bt2020nc", "color_transfer": transfer, "width": 3840, "height": 2160})


def _green(tools, path: Path, size: str, vf: str, cli: list[str]) -> None:
    result = ff.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                   f"color=c=0x00FF00:size={size}:rate=30:duration=2", "-f", "lavfi", "-i",
                                   "sine=frequency=440:sample_rate=48000:duration=2", "-vf", vf, "-c:v", "libx264",
                                   "-preset", "ultrafast", "-crf", "10", *cli, "-c:a", "aac", "-shortest", str(path)],
                    timeout=120)
    assert result.ok, result.stderr


def _centre_rgb(tools, path: Path) -> tuple[int, ...]:
    import subprocess

    frame = subprocess.run([str(tools.ffmpeg), "-hide_banner", "-loglevel", "error", "-ss", "0.5", "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709:in_range=tv:out_color_matrix=bt709,"
                            "format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    i = (960 * 1080 + 540) * 3
    return tuple(frame[i:i + 3])


@pytest.mark.parametrize(("case", "size", "vf", "cli"), [
    ("tagged BT.601 SD", "640x360", "scale=out_color_matrix=bt601:out_range=tv,format=yuv420p",
     ["-colorspace", "smpte170m"]),
    ("untagged SD", "640x360", "scale=out_color_matrix=bt601:out_range=tv,format=yuv420p,"
                               "setparams=colorspace=unknown:range=unknown", []),
    ("untagged HD", "1280x720", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                                "setparams=colorspace=unknown:range=unknown", []),
    ("tagged BT.709 HD", "1920x1080", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
     ["-colorspace", "bt709"]),
])
def test_the_master_shows_the_sources_colours_tagged_bt709(s2, tmp_path, case, size, vf, cli):
    """S2.2-COLOR on the real FFmpeg: pure green stays pure green when the master is decoded as its BT.709 tags say;
    reading BT.601 values as BT.709 (no conversion) would show about (0, 216, 0) instead."""
    src, out = tmp_path / "green.mp4", tmp_path / "master.mp4"
    _green(s2.tools, src, size, vf, cli)
    probed = json.loads(ff.run(s2.tools.ffprobe, master.color_probe_args(src, 0), timeout=60).stdout)["streams"][0]
    if case.startswith("untagged"):
        assert probed.get("color_space") in (None, "unknown")                     # really untagged
    color = master.source_color(probed)
    args = master.render_args(src, out, start_us=0, end_us=SECOND, framing_policy="CENTER", video_index=0,
                              audio_index=1, color=color)
    assert ff.run(s2.tools.ffmpeg, args, timeout=300).ok
    assert master.tagged_bt709(probe(s2, out))
    r, g, b = _centre_rgb(s2.tools, out)
    assert r <= 8 and g >= 245 and b <= 8, (case, (r, g, b))
    if "601" in case or "SD" in case:                                             # the check can tell the difference
        wrong = master.render_args(src, tmp_path / "wrong.mp4", start_us=0, end_us=SECOND, framing_policy="CENTER",
                                   video_index=0, audio_index=1,
                                   color=master.SourceColor("bt709", "limited", {}))
        assert ff.run(s2.tools.ffmpeg, wrong, timeout=300).ok
        assert _centre_rgb(s2.tools, tmp_path / "wrong.mp4")[1] < 235


# -- the render (S2.2-JOB, S2.2-FENCE, S2.2-QA) -------------------------------------------------------------------------

def test_the_stage_is_registered_as_a_cpu_job_outside_the_s1_chain():
    from factory.backend.pipeline import stages

    handlers = load_handlers()
    assert handlers[master.STAGE] is render.approval_render
    assert master.STAGE not in stages.BY_JOB_STAGE                                # never part of the S1 chain


def test_a_master_is_rendered_checked_and_committed_and_the_s1_run_is_untouched(s2):
    row = s2.items[0]
    run_before = run_snapshot(s2.engine, s2.run)
    s1_before = [s1_fields(i) for i in items_of(s2.engine, s2.run)]
    version = short_version(s2, row)
    asked = request(s2, row, version["id"])
    assert asked["approval_render"] == {"state": "QUEUED", "edit_version_id": version["id"]}
    (job,) = render_jobs(s2)
    rt = master.runtime(s2.tools)
    params, key = master.identity(version["payload"], version["payload_sha256"], source_row(s2)["media_info"],
                                  row["id"], rt)
    assert (job["state"], job["resource_class"], job["priority"], job["pipeline_id"], job["account_id"]) == (
        "QUEUED", "CPU", 10, s2.run, s2.account)
    assert job["payload"] == {"account_id": s2.account, "run_id": s2.run, "content_item_id": row["id"],
                              "edit_version_id": version["id"], "edit_payload_sha256": version["payload_sha256"],
                              "producer_key": key, "ffmpeg_fingerprint_sha256": rt.ffmpeg.sha256,
                              "ffprobe_fingerprint_sha256": rt.ffprobe.sha256}
    ctx = render_ctx(s2)
    out = run(ctx)
    JobQueue(s2.engine).complete(ctx.lease, out)
    (made,) = masters_of(s2, row["id"])
    assert out == {"run_id": s2.run, "content_item_id": row["id"], "artifact_id": made["id"], "reused": False,
                   "render_s": made["producer"]["render_s"], "qa_s": made["producer"]["qa_s"]}
    assert (made["state"], made["time_domain"], made["pipeline_run_id"], made["derived_from_id"], made["media_type"],
            made["retention_class"], made["rel_path"], made["producer_key"]) == (
        "COMPLETE", "FINAL", s2.run, s2.source_id, "video/mp4", "KEEP_WITH_RUN", f"runs/{s2.run}/{made['id']}.mp4", key)
    path = file_of(s2, made)
    assert path.stat().st_size == made["size_bytes"] and sha256_file(path) == made["sha256"]
    producer = made["producer"]
    assert producer["params"] == params and producer["algo"] == master.RENDER_ALGO
    assert (producer["rendered_for_edit_version_id"], producer["content_item_id"], producer["job_id"]) == (
        version["id"], row["id"], ctx.lease.job_id)
    assert producer["ffmpeg_fingerprint_sha256"] == rt.ffmpeg.sha256 and producer["render_s"] > 0
    assert producer["color_conversion"].startswith("in_color_matrix=")
    probed = probe(s2, path)
    video = next(s for s in probed["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probed["streams"] if s["codec_type"] == "audio")
    assert (video["codec_name"], video["width"], video["height"], video["avg_frame_rate"]) == ("h264", 1080, 1920,
                                                                                                "30/1")
    assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
    assert master.tagged_bt709(probed) and len(probed["streams"]) == 2
    rng = version["payload"]["range"]
    length = rng["end_us"] - rng["start_us"]
    info = made["media_info"]
    assert info["time_domain"] == "FINAL" and abs(info["duration_us"] - length) <= 100_000
    assert info["qa"] == {**info["qa"], "algo": master.QA_ALGO, "result": "PASS", "reasons": [],
                          "qa_identity": params["qa_identity"]}
    assert master.approval_mismatch(made, version_row(s2, version["id"])) is None
    assert status(s2, row) == {"state": "READY", "artifact_id": made["id"], "edit_version_id": version["id"]}
    assert run_snapshot(s2.engine, s2.run) == run_before                           # S2.2-ARCH
    assert [s1_fields(i) for i in items_of(s2.engine, s2.run)] == s1_before
    assert not (s2.settings.temp_dir / ctx.lease.job_id / ctx.lease.token[:8]).exists()


@pytest.mark.parametrize("framing_policy", ["FIT_BLUR", "CENTER", "GENERAL_SHOT"])
def test_the_same_inputs_render_the_same_bytes_on_this_build(s2, framing_policy):
    """Proved by a re-render: the first master is damaged, the next request's own G2 demotes it, the next generation
    renders under the same key, and the new file has the recorded sha256 of the first."""
    row = s2.items[1]
    version, first = rendered(s2, row, framing=framing_policy)
    truncate(file_of(s2, first))
    again = request(s2, row, version["id"])
    assert again["approval_render"]["state"] == "QUEUED"
    assert artifact_row(s2, first["id"])["state"] == "FAILED"                     # this request's G2 proved it broken
    ctx = render_ctx(s2)
    out = run(ctx)
    second = artifact_row(s2, out["artifact_id"])
    assert second["id"] != first["id"] and second["producer_key"] == first["producer_key"]
    assert second["sha256"] == first["sha256"] and second["size_bytes"] == first["size_bytes"]
    assert [j["idempotency_key"][-3:] for j in render_jobs(s2)] == [":g0", ":g1"]  # contiguous generations


def test_pending_cut_rejects_an_inconsistent_previous_job(s2, monkeypatch):
    row = s2.items[0]
    version = short_version(s2, row, offset=2)
    with monkeypatch.context() as previous:
        previous.setattr(master, "_clip_clock", lambda start, timeline, offset: False)
        request(s2, row, version["id"])
    (job,) = render_jobs(s2)
    with write_transaction(s2.engine) as conn:
        conn.execute(update(_jobs).where(_jobs.c.id == job["id"]).values(
            payload={**job["payload"], "account_id": "unrelated"}))
    assert status(s2, row)["failure"] == {"code": "RENDER_JOB_INVALID"}
    with pytest.raises(service.ReviewError) as err:
        request(s2, row, version["id"])
    assert err.value.code == "RENDER_JOB_INVALID"
    assert len(render_jobs(s2)) == 1


def test_pending_cut_crosses_upgrade_without_a_second_live_render(s2, monkeypatch):
    row = s2.items[0]
    version = short_version(s2, row, offset=2)
    with monkeypatch.context() as previous:
        previous.setattr(master, "_clip_clock", lambda start, timeline, offset: False)
        request(s2, row, version["id"])
    (old,) = render_jobs(s2)
    assert status(s2, row)["state"] == "QUEUED"
    assert request(s2, row, version["id"])["approval_render"]["state"] == "QUEUED"
    assert render_jobs(s2) == [old]
    ctx, spy = render_ctx(s2), Spy()
    with pytest.raises(PermanentJobError, match="EXECUTION_IDENTITY_CHANGED") as failed:
        run(ctx, spy)
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    assert spy.calls == [] and masters_of(s2, row["id"], None) == []
    assert status(s2, row) == {"state": "FAILED", "failure": {"code": "EXECUTION_IDENTITY_CHANGED"},
                               "edit_version_id": version["id"]}
    (stopped,) = render_jobs(s2)
    for _ in range(2):
        assert request(s2, row, version["id"])["approval_render"]["state"] == "QUEUED"
    jobs = render_jobs(s2)
    assert len(jobs) == 2 and stopped in jobs
    (current,) = [job for job in jobs if job["id"] != old["id"]]
    assert current["payload"]["producer_key"] != old["payload"]["producer_key"]
    assert current["state"] == "QUEUED"
    assert status(s2, row) == {"state": "QUEUED", "edit_version_id": version["id"]}


def test_legacy_cut_remains_ready_and_approvable_under_its_own_key(s2, monkeypatch):
    row = s2.items[0]
    version = short_version(s2, row, offset=2)
    assert version["payload"]["range"]["start_us"] > 0
    with monkeypatch.context() as previous:
        previous.setattr(master, "_clip_clock", lambda start, timeline, offset: False)
        request(s2, row, version["id"])
        ctx = render_ctx(s2)
        result = run(ctx)
        JobQueue(s2.engine).complete(ctx.lease, result)
    old = artifact_row(s2, result["artifact_id"])
    params, key = master.identity(version["payload"], version["payload_sha256"], source_row(s2)["media_info"],
                                  row["id"], master.runtime(s2.tools))
    assert params == {**old["producer"]["params"], "clip_clock_algo": master.CLIP_CLOCK_ALGO}
    assert key != old["producer_key"]
    assert status(s2, row)["artifact_id"] == old["id"]
    assert request(s2, row, version["id"])["approval_render"]["artifact_id"] == old["id"]
    assert len(render_jobs(s2)) == 1 and sha256_file(file_of(s2, old)) == old["sha256"]
    assert master.approval_mismatch(old, version) is None
    other = {**params, "clip_clock_algo": "unknown"}
    wrong = {**old, "producer": {**old["producer"], "params": other},
             "producer_key": master.master_key(version["payload"]["source"]["sha256"], other, row["id"])}
    assert master.approval_mismatch(wrong, version) == "the master was rendered by another render algorithm"


def test_an_intact_master_is_reused_by_a_retried_attempt_without_ffmpeg(s2):
    """A worker that died after the commit and before ``complete``: the retry finds the master and commits nothing."""
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    first = run(ctx)                                                               # committed, never completed
    assert JobQueue(s2.engine).reclaim_owned_by(ctx.worker_uuid, reason="test: the worker died") == [ctx.lease.job_id]
    due_now(s2, ctx.lease.job_id)
    retry, spy = render_ctx(s2), Spy()
    out = run(retry, spy)
    assert out["artifact_id"] == first["artifact_id"] and out["reused"] is True and spy.renders() == 0
    assert len(masters_of(s2, row["id"], state=None)) == 1


def _crashed_after_commit(s2, row):
    """A committed master whose job was reclaimed before ``complete``; returns (the master, the retry's context)."""
    version = short_version(s2, row)
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    out = run(ctx)
    JobQueue(s2.engine).reclaim_owned_by(ctx.worker_uuid, reason="test: the worker died")
    due_now(s2, ctx.lease.job_id)
    return artifact_row(s2, out["artifact_id"]), render_ctx(s2)


@pytest.mark.parametrize("damage", [truncate, flip, Path.unlink])
def test_the_worker_demotes_only_a_master_its_own_g2_proves_broken_then_renders_again(s2, damage):
    row = s2.items[0]
    broken, retry = _crashed_after_commit(s2, row)
    damage(file_of(s2, broken))
    out = run(retry)
    assert artifact_row(s2, broken["id"])["state"] == "FAILED"
    fresh = artifact_row(s2, out["artifact_id"])
    assert out["reused"] is False and fresh["state"] == "COMPLETE" and fresh["sha256"] == broken["sha256"]


def test_an_unreadable_master_is_transient_and_never_demoted(s2, monkeypatch):
    row = s2.items[0]
    master_row, retry = _crashed_after_commit(s2, row)

    def locked(*_a, **_k):
        raise PermissionError("the file is being used by another process")
    monkeypatch.setattr(render.artifacts, "verify_complete", locked)
    with pytest.raises(TransientJobError, match="could not be read"):
        run(retry)
    assert artifact_row(s2, master_row["id"])["state"] == "COMPLETE"


def test_a_superseded_job_renders_nothing(s2, monkeypatch):
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    monkeypatch.setattr(service, "cancel_superseded_renders", lambda *_a, **_k: [])   # the optimisation is off
    short_version(s2, row, words=6)                                                  # another current payload
    spy = Spy()
    out = run(render_ctx(s2), spy)
    assert out["skipped"].startswith("superseded") and spy.calls == [] and masters_of(s2, row["id"], None) == []


def test_a_changed_runtime_identity_renders_and_commits_nothing(s2, monkeypatch):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    real = master.runtime(s2.tools)
    other = master.Runtime(real.tools, ff.Fingerprint("9" * 64, "ffmpeg version other"), real.ffprobe)
    monkeypatch.setattr(render.m, "runtime", lambda _tools: other)
    spy = Spy()
    with pytest.raises(PermanentJobError, match="EXECUTION_IDENTITY_CHANGED"):
        run(render_ctx(s2), spy)
    assert spy.calls == [] and masters_of(s2, row["id"], None) == []


def test_missing_tools_are_ffmpeg_missing(s2, monkeypatch):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    monkeypatch.setattr(render.m, "runtime", lambda _tools: None)
    with pytest.raises(PermanentJobError, match="FFMPEG_MISSING"):
        run(render_ctx(s2))


@pytest.mark.parametrize(("damage", "code"), [(Path.unlink, "SOURCE_MISSING"), (truncate, "SOURCE_CORRUPTED"),
                                              (flip, "SOURCE_CORRUPTED")])
def test_a_damaged_source_fails_before_ffmpeg(s2, damage, code):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    damage(file_of(s2, source_row(s2)))
    spy = Spy()
    with pytest.raises(PermanentJobError, match=code):
        run(render_ctx(s2), spy)
    assert spy.calls == []


def test_a_changed_transcript_row_is_transcript_changed(s2):
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    with write_transaction(s2.engine) as conn:
        conn.execute(update(_art).where(_art.c.id == version["payload"]["transcript"]["artifact_id"])
                     .values(state="FAILED"))
    spy = Spy()
    with pytest.raises(PermanentJobError, match="TRANSCRIPT_CHANGED"):
        run(render_ctx(s2), spy)
    assert spy.calls == []


def test_a_known_hdr_source_is_refused_without_rendering(prepare_env, media):
    s2 = harness(prepare_env, media["hdr"])
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    spy = Spy()
    with pytest.raises(PermanentJobError, match="SOURCE_UNSUPPORTED_HDR"):
        run(render_ctx(s2), spy)
    assert spy.renders() == 0 and [name for name, _ in spy.calls] == ["ffprobe"]


def test_a_black_silent_master_fails_qa_with_both_reasons_and_commits_nothing(prepare_env, media):
    s2 = harness(prepare_env, media["dark"])
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    ctx = render_ctx(s2)
    before = run_files(s2)
    with pytest.raises(PermanentJobError, match="QA_FAILED: BLACK_OUTPUT,SILENT_AUDIO") as failed:
        run(ctx)
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    assert masters_of(s2, row["id"], None) == [] and run_files(s2) == before
    assert status(s2, row)["failure"] == {"code": "QA_FAILED", "reasons": ["BLACK_OUTPUT", "SILENT_AUDIO"]}


def _shorter(args: list[str]) -> list[str]:
    i = args.index("-t")
    return [*args[:i + 1], master.seconds(int(float(args[i + 1]) * SECOND) - 500_000), *args[i + 2:]]


def _graph(args: list[str], old: str, new: str) -> list[str]:
    i = args.index("-filter_complex")
    return [*args[:i + 1], args[i + 1].replace(old, new), *args[i + 2:]]


def _untagged(args: list[str]) -> list[str]:
    edited = _graph(args, "," + master.TAG, "")
    for option in ("-colorspace", "-color_primaries", "-color_trc", "-color_range"):
        i = edited.index(option)
        edited = edited[:i] + edited[i + 2:]
    return edited


@pytest.mark.parametrize(("spy", "code"), [
    (Spy(edit=_shorter), "QA_FAILED: DURATION_MISMATCH"),
    (Spy(edit=lambda a: _graph(a, "fps=30", "fps=25")), "QA_FAILED: MEDIA_FORMAT_MISMATCH"),
    (Spy(after=flip), "QA_FAILED: CORRUPT_MEDIA"),
    (Spy(edit=_untagged), "RENDER_FAILED: the master is not tagged"),
    (Spy(result=ff.RunResult(1, "", "Invalid argument")), "RENDER_FAILED: FFmpeg exit 1"),
])
def test_a_bad_output_is_a_permanent_outcome_and_commits_nothing(s2, spy, code):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    before = run_files(s2)
    with pytest.raises(PermanentJobError, match=code):
        run(render_ctx(s2), spy)
    assert masters_of(s2, row["id"], None) == [] and run_files(s2) == before


def test_a_timeout_is_transient(s2):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    with pytest.raises(TransientJobError, match="timed out"):
        run(render_ctx(s2), Spy(result=ff.RunResult(ff.TIMEOUT_RC, "", "timeout")))


def test_a_full_disk_is_retried_once_then_disk_full(s2, monkeypatch):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    monkeypatch.setattr(render._Attempt, "_disk_low", lambda self, need: True)
    ctx = render_ctx(s2)
    with pytest.raises(TransientJobError) as first:
        run(ctx)
    JobQueue(s2.engine).fail(ctx.lease, first.value)
    due_now(s2, ctx.lease.job_id)
    again = render_ctx(s2)
    assert again.lease.attempt == 2
    with pytest.raises(PermanentJobError, match="DISK_FULL"):
        run(again)


# -- cancellation, stale workers, winners (S2.2-FENCE) -------------------------------------------------------------------

def test_a_cancel_while_ffmpeg_runs_kills_it_and_commits_nothing(s2):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    ctx = render_ctx(s2)
    before = run_files(s2)
    with pytest.raises(JobCancelled):
        run(ctx, Spy(before=ctx.cancel.set))
    assert masters_of(s2, row["id"], None) == [] and run_files(s2) == before
    assert not (s2.settings.temp_dir / ctx.lease.job_id / ctx.lease.token[:8]).exists()


def test_a_cancel_after_the_move_removes_the_new_file(s2, monkeypatch):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    ctx = render_ctx(s2)
    before = run_files(s2)
    real_move = render.move_no_overwrite

    def move_then_cancel(src, dst):
        real_move(src, dst)
        ctx.cancel.set()
    monkeypatch.setattr(render, "move_no_overwrite", move_then_cancel)
    with pytest.raises(JobCancelled):
        run(ctx)
    assert masters_of(s2, row["id"], None) == [] and run_files(s2) == before


def test_a_stale_worker_cannot_commit_and_removes_its_own_file(s2):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    stale = render_ctx(s2)
    newer = take_over((s2.settings, s2.engine, s2.account), stale)
    before = run_files(s2)
    assert run(stale) == {"skipped": "the job's lease was lost during the attempt"}
    assert masters_of(s2, row["id"], None) == [] and run_files(s2) == before
    out = run(newer)
    assert [m["id"] for m in masters_of(s2, row["id"])] == [out["artifact_id"]]


def test_a_winner_is_reused_and_the_losers_file_removed(s2, monkeypatch):
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])
    real_commit = render.commit_master
    winner: dict = {}

    def winner_first(engine, **kw):
        loser = kw["row"]
        winner_id = "W" + loser["id"][1:]
        rel = loser["rel_path"].replace(loser["id"], winner_id)
        target = s2.paths.resolve_rel(s2.account, rel)
        target.write_bytes(kw["final"].read_bytes())
        with write_transaction(engine) as conn:
            conn.execute(_art.insert().values(**{**loser, "id": winner_id, "rel_path": rel}))
        winner.update(id=winner_id, loser_file=kw["final"])
        return real_commit(engine, **kw)
    monkeypatch.setattr(render, "commit_master", winner_first)
    out = run(render_ctx(s2))
    assert out["artifact_id"] == winner["id"] and out["reused"] is True
    assert not winner["loser_file"].exists()
    assert [m["id"] for m in masters_of(s2, row["id"], None)] == [winner["id"]]


def test_a_held_render_keeps_its_moved_master_through_a_delayed_commit_and_the_sweep(s2, monkeypatch):
    """The S2-EDITDOC-15 regression on the real worker: terminal run, running S2 job, final file moved, commit delayed
    past the lease timeout, maintenance sweep, file kept; the fenced commit; the file stays referenced."""
    row = s2.items[0]
    assert run_snapshot(s2.engine, s2.run)["state"] == "COMPLETED"
    request(s2, row, short_version(s2, row)["id"])
    real_commit = render.commit_master
    seen: dict = {}

    def delayed(engine, **kw):
        old = time.time() - 10 * s2.settings.lease_ttl_s
        os.utime(kw["final"], (old, old))
        maintenance.run_once(s2.settings, engine)
        seen["kept"] = kw["final"].exists()
        return real_commit(engine, **kw)
    monkeypatch.setattr(render, "commit_master", delayed)
    ctx = render_ctx(s2)
    out = run(ctx)
    JobQueue(s2.engine).complete(ctx.lease, out)
    maintenance.run_once(s2.settings, s2.engine)
    assert seen["kept"] is True and file_of(s2, artifact_row(s2, out["artifact_id"])).exists()


def test_a_failure_inside_the_commit_rolls_back_and_leaves_the_file_to_the_sweep(s2, monkeypatch):
    """Nothing is deleted on an error whose outcome the attempt cannot know: the G4 sweep decides once the job is no
    longer held."""
    row = s2.items[0]
    request(s2, row, short_version(s2, row)["id"])

    def broken(engine, **kw):
        with write_transaction(engine) as conn:
            conn.execute(_art.insert().values(**kw["row"]))
            raise RuntimeError("injected fault after the INSERT")
    monkeypatch.setattr(render, "commit_master", broken)
    ctx = render_ctx(s2)
    before = run_files(s2)
    with pytest.raises(RuntimeError, match="injected fault"):
        run(ctx)
    assert masters_of(s2, row["id"], None) == []                                   # rolled back
    (leftover,) = run_files(s2) - before                                          # the moved file, not removed here
    path = s2.paths.resolve_rel(s2.account, f"runs/{s2.run}/{leftover}")
    old = time.time() - 10 * s2.settings.lease_ttl_s
    os.utime(path, (old, old))
    maintenance.run_once(s2.settings, s2.engine)
    assert path.exists()                                                          # the job still holds its lease
    JobQueue(s2.engine).fail(ctx.lease, RuntimeError("injected fault after the INSERT"))
    maintenance.run_once(s2.settings, s2.engine)
    assert not path.exists()                                                      # nothing can commit it any more


def test_the_real_worker_renders_end_to_end(s2):
    row = s2.items[0]
    version = short_version(s2, row, framing="CENTER")
    request(s2, row, version["id"])
    Worker(s2.settings, s2.engine, ResourceClass.CPU, idle_exit_s=0.5).run()
    (job,) = render_jobs(s2)
    assert job["state"] == "COMPLETED" and job["result"]["reused"] is False
    assert status(s2, row)["state"] == "READY" and item_row(s2, row["id"])["review_state"] == "NEW"


def test_a_requeued_failure_shows_no_stale_error(s2):
    """S2.2-STATUS: requeue keeps last_error; the status shows a failure only for FAILED / DEAD_LETTER / RETRYING."""
    row = s2.items[0]
    version = short_version(s2, row)
    request(s2, row, version["id"])
    ctx = render_ctx(s2)
    with pytest.raises(PermanentJobError) as failed:
        run(ctx, Spy(result=ff.RunResult(1, "", "boom")))
    JobQueue(s2.engine).fail(ctx.lease, failed.value)
    assert status(s2, row)["failure"] == {"code": "RENDER_FAILED"} and status(s2, row)["state"] == "FAILED"
    again = request(s2, row, version["id"])
    assert again["approval_render"] == {"state": "QUEUED", "edit_version_id": version["id"]}
    (job,) = render_jobs(s2)
    assert job["last_error"].startswith("PermanentJobError: RENDER_FAILED") and job["attempts"] == 0
    assert "failure" not in status(s2, row)
