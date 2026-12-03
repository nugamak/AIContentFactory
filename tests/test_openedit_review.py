"""OpenEdit extends the existing render lease and approval invariant."""
import hashlib
import os
from pathlib import Path

import pytest
from master_helpers import artifact_row, file_of, item_row, media, render_ctx, rendered, request, run, s2, status
from review_helpers import other_account
from selection_helpers import build_doc, make_view
from sqlalchemy import update
from test_pipeline_prepare import env as prepare_env
from test_s2_approval import approve, decisions_of, refused

from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.review import captions, openedit, service


def new_finish(s2, before, manifest, client_key="openedit-test"):
    row = s2.items[0]
    view = service.edit_view(s2.engine, s2.paths, s2.account, row["id"])
    body = dict(client_request_id=client_key, expected_item_version=view["item_version"],
                based_on_version_id=before["id"], first_word=view["range"]["first_word"],
                last_word=view["range"]["last_word"], framing_policy=view["framing"], captions_enabled=True,
                finish=openedit.Options(preset="compact", safe_zone="reels"), finish_manifest=manifest)
    return row, body


def test_clip_relative_timed_words_preserve_unicode_and_bound_range():
    view = make_view(build_doc([(0.6, "before"), (0.6, "слово"), (0.6, "after")]))
    word = view.words[1]
    result = openedit.timed_words(view, {"first_word": 1, "last_word": 1, "start_us": word.start_us + 100_000,
                                      "end_us": word.end_us - 100_000}, {"1": "Ёж"})
    entry = result["segments"][0]["words"][0]
    assert entry == {"word": " Ёж", "start": 0.0, "end": (word.end_us - word.start_us - 200_000) / 1_000_000}
    assert "before" not in repr(result) and "after" not in repr(result)


def test_srt_uses_openedit_word_clock_and_clip_endpoint():
    view = make_view(build_doc([(0, "One два after")]))
    bounds = {"first_word": 0, "last_word": 1, "start_us": 97_200, "end_us": 487_750}
    assert openedit.subrip({"overrides": {"1": "<Ёж&>"}}, view, bounds) == (
        "1\n00:00:00,000 --> 00:00:00,203\nOne\n\n"
        "2\n00:00:00,203 --> 00:00:00,390\n&lt;Ёж&amp;&gt;\n")


def test_openedit_fails_closed_before_execution_on_pinned_manifest_mismatch(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    sha = openedit.runtime_sha(manifest)
    manifest.write_text('{"schema":1}', encoding="utf-8")
    with pytest.raises(openedit.OpenEditError, match="manifest check"):
        openedit.runtime(manifest, sha, lambda: pytest.fail("No runtime file may be used"))


def test_new_adapter_version_replay_and_account_isolation(s2, tmp_path):
    before, plain = rendered(s2, s2.items[0], framing="CENTER")
    approve(s2, s2.items[0], before["id"], plain["id"])
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    row, body = new_finish(s2, before, manifest)
    def save(account=s2.account, **overrides):
        return service.create_version(s2.engine, s2.paths, account, row["id"], **{**body, **overrides})
    refused("OPENEDIT_RUNTIME_UNAVAILABLE", save, finish_manifest=None)
    refused("ITEM_NOT_FOUND", save, account=other_account(s2.engine, s2.account))
    made = save()["version"]
    assert save()["replayed"]
    refused("IDEMPOTENCY_KEY_REUSED", save, finish=openedit.Options(quality="high"))
    assert made["openedit"] == {"preset": "compact", "quality": "balanced", "safe_zone": "reels"}
    srt = service.version_subtitles(s2.engine, s2.paths, s2.account, row["id"], made["id"])
    assert len(srt.strip().split("\n\n")) == made["range"]["last_word"] - made["range"]["first_word"] + 1
    assert made["range"] == service.version_dto(before, current_id=None)["range"]
    assert item_row(s2, row["id"])["review_state"] == "NEW"
    refused("RENDER_MISMATCH", approve, s2, row, made["id"], plain["id"])
    assert request(s2, row, made["id"])["approval_render"]["state"] == "QUEUED"
    ctx = render_ctx(s2)
    ctx.settings = ctx.settings.model_copy(update={"openedit_manifest": manifest})
    manifest.write_text('{"schema":1}', encoding="utf-8")
    with pytest.raises(PermanentJobError, match="OpenEdit"):
        run(ctx)
    assert hashlib.sha256(file_of(s2, plain).read_bytes()).hexdigest() == plain["sha256"]
    assert item_row(s2, row["id"])["current_review_decision_id"] is None


def test_revoked_rights_prevents_openedit_worker_reuse(s2, tmp_path):
    before, plain = rendered(s2, s2.items[0], framing="CENTER")
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    row, options = new_finish(s2, before, manifest, "openedit-rights")
    made = service.create_version(s2.engine, s2.paths, s2.account, row["id"], **options)["version"]
    request(s2, row, made["id"])
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == plain["derived_from_id"])
                     .values(rights_version=Artifact.rights_version+1))
    with pytest.raises(PermanentJobError, match="rights changed"):
        run(render_ctx(s2))


@pytest.mark.skipif(not os.environ.get("AICF_OPENEDIT_TEST_MANIFEST"), reason="requires locally verified OpenEdit runtime")
def test_real_local_openedit_master_requires_exact_new_approval(s2):
    manifest = Path(os.environ["AICF_OPENEDIT_TEST_MANIFEST"])
    before, plain = rendered(s2, s2.items[0], framing="CENTER")
    approve(s2, s2.items[0], before["id"], plain["id"])
    row, body = new_finish(s2, before, manifest, "openedit-reality")
    made = service.create_version(s2.engine, s2.paths, s2.account, row["id"], **body)["version"]
    request(s2, row, made["id"])
    ctx = render_ctx(s2)
    ctx.settings = ctx.settings.model_copy(update={"openedit_manifest": manifest})
    result = run(ctx)
    assert JobQueue(s2.engine).complete(ctx.lease, result)
    output = artifact_row(s2, result["artifact_id"])
    assert output["producer"]["tool"] == "openedit+ffmpeg" and output["producer"]["algo"] == openedit.ALGO
    assert output["sha256"] != plain["sha256"] and output["size_bytes"] > 0
    assert hashlib.sha256(file_of(s2, output).read_bytes()).hexdigest() == output["sha256"]
    assert output["media_info"]["qa"]["result"] == "PASS"
    assert request(s2, row, made["id"])["approval_render"]["artifact_id"] == output["id"]
    refused("RENDER_MISMATCH", approve, s2, row, made["id"], plain["id"])
    approve(s2, row, made["id"], output["id"])
    approval = decisions_of(s2, row["id"])[-1]
    assert (approval["edit_version_id"], approval["subject_artifact_id"], approval["subject_artifact_sha256"]) == (
        made["id"], output["id"], output["sha256"])
    if evidence := os.environ.get("AICF_OPENEDIT_TEST_OUTPUT"):
        import shutil
        shutil.copyfile(file_of(s2, output), Path(evidence))
