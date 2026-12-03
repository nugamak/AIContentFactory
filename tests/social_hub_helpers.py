"""Shared offline fixture. The approved H.264 master is rendered by Factory itself."""

from decimal import Decimal
from math import ceil
from types import SimpleNamespace

from master_helpers import artifact_row, file_of, item_row, probe, render_ctx, request, run, version_row
from review_helpers import completed_run, run_snapshot
from selection_helpers import doc_from_words
from test_pipeline_prepare import media_settings, tools_or_skip
from test_pipeline_preview import _probe_source
from test_pipeline_rank import FEW
from test_s2_approval import approve, decisions_of

from factory.backend.core import ffmpeg
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service


def make_social_master(settings, engine, account_id, tmp_path):
    """Build a synthetic owned source and an exact, approved 15s edit, without ASR or network."""
    settings = media_settings(settings)
    tmp_path.mkdir(parents=True, exist_ok=True)
    tools = tools_or_skip(settings)
    words = []
    for seg in FEW["segments"]:
        for word in seg["words"]:
            index = len(words)
            start, end = word["start_us"], word["end_us"]
            if index < 65:
                start, end = index * 300_000, (index + 1) * 300_000
            words.append((start, end, word["text"], word["probability"]))
    transcript = doc_from_words(words, duration_us=FEW["duration_us"])
    seconds = ceil(transcript["duration_us"] / 1_000_000) + 1
    source = tmp_path / "owned-social-fixture.mp4"
    result = ffmpeg.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-n", "-f", "lavfi", "-i",
        f"testsrc2=size=160x90:rate=30:duration={seconds}", "-f", "lavfi", "-i",
        f"sine=frequency=440:sample_rate=48000:duration={seconds}", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source)], timeout=180)
    assert result.ok, result.stderr
    run_id, items = completed_run((settings, engine, account_id), doc=transcript, media_file=source)
    source_id = run_snapshot(engine, run_id)["source_artifact_id"]
    _probe_source(settings, engine, account_id, source_id, tools)
    s2 = SimpleNamespace(settings=settings, engine=engine, account=account_id, run=run_id, items=items,
                         paths=MediaPaths(settings.media_dir), tools=tools, source_id=source_id)
    item = items[0]
    current = item_row(s2, item["id"])
    version = service.create_version(engine, s2.paths, account_id, item["id"], client_request_id="social-fixture-15s",
        expected_item_version=current["version"], based_on_version_id=current["current_edit_version_id"],
        first_word=1, last_word=50, framing_policy="CENTER")["version"]
    version = version_row(s2, version["id"])
    rng = version["payload"]["range"]
    assert rng["end_us"] - rng["start_us"] == 15_000_000
    request(s2, item, version["id"])
    ctx = render_ctx(s2)
    outcome = run(ctx)
    JobQueue(engine).complete(ctx.lease, outcome)
    artifact = artifact_row(s2, outcome["artifact_id"])
    observed = probe(s2, file_of(s2, artifact))
    video = next(stream for stream in observed["streams"] if stream["codec_type"] == "video")
    assert video["codec_name"] == "h264" and Decimal(video["duration"]) == Decimal(15)
    approve(s2, item, version["id"], artifact["id"])
    decision, = decisions_of(s2, item["id"])
    return s2, item, version, artifact, decision
