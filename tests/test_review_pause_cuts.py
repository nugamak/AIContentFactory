from datetime import timedelta

import pytest
from master_helpers import artifact_row, file_of, masters_of, media, render_ctx, render_jobs, request, run, s2, version_row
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
from factory.backend.review import captions, dialogue_vad, editdoc, openedit, pause_cuts, service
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


def test_dialogue_snapshot_narrows_a_legacy_pause_and_rederives_on_read():
    view = make_view(build_doc([(0.1, "one"), (1.7, "two")], duration_s=3))
    legacy = pause_cuts.plan(view, 0, 3_000_000)
    evidence = pause_cuts.DialogueProtection((((900_000, 1_100_000),), ()), "a" * 64)
    guarded = pause_cuts.plan_dialogue(view, 0, 3_000_000, evidence)
    assert legacy.payload() == {"algo": pause_cuts.ALGO, "cuts": [[17, 58]]}
    assert guarded.cuts == ((38, 58),)
    frozen = guarded.payload()
    assert frozen["algo"] == pause_cuts.DIALOGUE_ALGO
    assert pause_cuts.Timeline.from_payload(frozen, 3_000_000).rederive(view, 0, 3_000_000) == guarded
    frozen["dialogue"]["channel_speech_us"][0].append([3_000_000, 3_500_000])
    with pytest.raises(ValueError, match="speech span"):
        pause_cuts.Timeline.from_payload(frozen, 3_000_000)


def test_dialogue_is_explicit_and_a_fresh_worker_can_rebuild_its_missing_master(s2, monkeypatch):
    item = s2.items[0]
    original = service.edit_view(s2.engine, s2.paths, s2.account, item["id"])
    seed = original["range"]
    view = make_view(FEW)
    gap = next(i for i in range(seed["first_word"] + 2, seed["last_word"] - 2)
               if view.gaps[i] > pause_cuts.LONG_PAUSE_US)
    first, last = gap - 2, gap + 2
    start, end = editdoc.derive_range(view, first, last)
    cut_start, cut_end = pause_cuts.plan(view, start, end).cuts[0]
    center = (cut_start + cut_end) * pause_cuts.US // (2 * pause_cuts.FPS)
    protection = pause_cuts.DialogueProtection((((center, center + 50_000),), ()), "b" * 64)
    analysis_calls = []

    def analyze(tools, path, info, begin, finish):
        analysis_calls.append((begin, finish))
        return protection

    monkeypatch.setattr(dialogue_vad, "has_stereo_audio", lambda _: True)
    monkeypatch.setattr(dialogue_vad, "analyze_stereo", analyze)
    args = {"first_word": first, "last_word": last, "framing_policy": "CENTER",
            "captions_enabled": True, "tools": s2.tools}
    with pytest.raises(service.ReviewError) as error:
        service.create_version(s2.engine, s2.paths, s2.account, item["id"], client_request_id="guard-requires-cuts",
                               expected_item_version=original["item_version"], based_on_version_id=None,
                               protect_dialogue=True, **args)
    assert error.value.code == "DIALOGUE_REQUIRES_PAUSE_SHORTENING"
    baseline = service.create_version(s2.engine, s2.paths, s2.account, item["id"], client_request_id="plain-pauses",
                                      expected_item_version=original["item_version"], based_on_version_id=None,
                                      shorten_pauses=True, **args)
    assert "protect_dialogue" not in baseline["version"]["pause_cuts"] and not analysis_calls
    guarded = service.create_version(s2.engine, s2.paths, s2.account, item["id"], client_request_id="guard-on",
                                     expected_item_version=baseline["item_version"],
                                     based_on_version_id=baseline["version"]["id"], protect_dialogue=True, **args)
    version_id = guarded["version"]["id"]
    assert guarded["version"]["pause_cuts"]["protect_dialogue"]
    assert guarded["version"]["range"] == baseline["version"]["range"]
    assert analysis_calls == [(start, end)]
    frozen = version_row(s2, version_id)["payload"]
    assert editdoc.timeline(frozen).dialogue == protection
    text = service.version_subtitles(s2.engine, s2.paths, s2.account, item["id"], version_id=version_id)

    request(s2, item, version_id)
    first_job = render_jobs(s2)[-1]["id"]
    Worker(s2.settings, s2.engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=2).run(job_id=first_job)
    original_master = artifact_row(s2, JobQueue(s2.engine).get(first_job)["result"]["artifact_id"])
    assert original_master["producer"]["params"]["pause_cut_algo"] == pause_cuts.DIALOGUE_RENDER_ALGO
    file_of(s2, original_master).unlink()

    restarted = make_engine(s2.settings.db_url)
    try:
        state = service.request_render(restarted, s2.paths, s2.account, item["id"], edit_version_id=version_id, tools=s2.tools)
        assert state["approval_render"]["state"] == "QUEUED"
        second_job = render_jobs(s2)[-1]["id"]
        assert first_job != second_job
        Worker(s2.settings, restarted, ResourceClass.CPU, max_jobs=1, idle_exit_s=2).run(job_id=second_job)
        result = JobQueue(restarted).get(second_job)
        assert result["state"] == "COMPLETED" and not result["result"]["reused"]
        rebuilt = artifact_row(s2, result["result"]["artifact_id"])
        assert rebuilt["sha256"] == original_master["sha256"]
        assert service.version_subtitles(restarted, s2.paths, s2.account, item["id"], version_id=version_id) == text
        copied = service.create_version(
            restarted, s2.paths, s2.account, item["id"], client_request_id="guard-retained",
            expected_item_version=guarded["item_version"], based_on_version_id=version_id,
            **{**args, "captions_enabled": False})
        assert copied["version"]["pause_cuts"] == guarded["version"]["pause_cuts"]
        assert editdoc.timeline(version_row(s2, copied["version"]["id"])["payload"]) == editdoc.timeline(frozen)
        assert analysis_calls == [(start, end)]
    finally:
        restarted.dispose()
