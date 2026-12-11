from datetime import timedelta

import pytest
from master_helpers import artifact_row, masters_of, media, render_ctx, request, run, s2, version_row
from selection_helpers import build_doc, make_view
from sqlalchemy import update
from test_pipeline_prepare import env as prepare_env
from test_pipeline_rank import FEW
from test_s2_approval_render import due_now

from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_engine, write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.review import captions, editdoc, openedit, pause_cuts, service
from factory.backend.workers.recovery import recover
from factory.backend.workers.runner import Worker


@pytest.mark.parametrize(("language", "first", "last"), [("en", "one", "two"), ("ru", "один", "два")])
def test_pause_plan_retimes_both_caption_paths_and_respects_uncovered_speech(language, first, last):
    rng = {"first_word": 0, "last_word": 1, "start_us": 0, "end_us": 3_000_000}
    doc = build_doc([(0.1, first), (1.7, last)], language=language, tail_s=0.6, duration_s=3)
    view = make_view(doc)
    timeline = pause_cuts.plan(view, rng["start_us"], rng["end_us"])
    assert timeline.cuts == ((17, 58),)
    assert timeline.relative_us(2_100_000) == 733_333
    assert timeline.relative_us(3_000_000) == 1_633_333
    srt = captions.subrip(captions.enabled(4), view, rng, timeline=timeline)
    assert [first, last] == [line for line in srt.splitlines() if line in {first, last}]
    assert "00:00:00,730" in srt
    alternate = openedit.subrip(captions.enabled(4), view, rng, timeline=timeline)
    assert "00:00:00,733" in alternate
    with_speech = make_view(build_doc([(0.1, first), (1.7, last)], language=language, duration_s=3,
                                      warnings=[(450_000, 2_000_000)]))
    assert not pause_cuts.plan(with_speech, 0, 3_000_000).cuts
    with pytest.raises(ValueError, match="interval"):
        pause_cuts.Timeline.from_payload({"algo": pause_cuts.ALGO, "cuts": [[11, 99]]}, 3_000_000)


def test_compacted_master_and_caption_survive_recovery_with_the_same_artifact(s2):
    item = s2.items[0]
    original = service.edit_view(s2.engine, s2.paths, s2.account, item["id"])
    seed = original["range"]
    source = make_view(FEW)
    gap = next(i for i in range(seed["first_word"] + 2, seed["last_word"] - 2)
               if source.gaps[i] > pause_cuts.LONG_PAUSE_US)
    version = service.create_version(
        s2.engine, s2.paths, s2.account, item["id"], client_request_id="pause-cut-control",
        expected_item_version=original["item_version"], based_on_version_id=None,
        first_word=gap - 2, last_word=gap + 2, framing_policy="CENTER",
        captions_enabled=True, shorten_pauses=True,
    )["version"]
    assert version["pause_cuts"]["count"] == 1
    frozen = version_row(s2, version["id"])["payload"]
    timeline = editdoc.timeline(frozen)
    assert version["pause_cuts"]["output_duration_us"] < version["range"]["duration_us"]
    text = service.version_subtitles(s2.engine, s2.paths, s2.account, item["id"], version_id=version["id"])
    assert text == captions.subrip(frozen["captions"], source, frozen["range"], timeline=timeline)
    request(s2, item, version["id"])
    ctx = render_ctx(s2)
    first = run(ctx)
    artifact = artifact_row(s2, first["artifact_id"])
    assert artifact["media_info"]["qa"]["result"] == "PASS"
    assert artifact["producer"]["params"]["pause_cut_algo"] == pause_cuts.RENDER_ALGO
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Job).where(Job.id == ctx.lease.job_id)
                     .values(lease_expires_at=utcnow() - timedelta(seconds=1)))

    restarted = make_engine(s2.settings.db_url)
    try:
        report = recover(s2.settings, restarted, remove_tmp=True)
        assert ctx.lease.job_id in report.reclaimed_jobs
        due_now(s2, ctx.lease.job_id)
        Worker(s2.settings, restarted, ResourceClass.CPU, max_jobs=1, idle_exit_s=2).run(job_id=ctx.lease.job_id)
        job = JobQueue(restarted).get(ctx.lease.job_id)
        assert job["attempts"] == 2 and job["state"] == "COMPLETED"
        assert job["result"]["artifact_id"] == artifact["id"] and job["result"]["reused"]
        assert [row["sha256"] for row in masters_of(s2, item["id"])] == [artifact["sha256"]]
    finally:
        restarted.dispose()
