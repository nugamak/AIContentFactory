"""Automatic preparation never issues a Review decision."""
from types import SimpleNamespace

import pytest
from master_helpers import item_row, render_jobs, version_row
from master_helpers import media as _media
from master_helpers import s2 as _s2
from test_pipeline_prepare import env as _prepare_env

from factory.backend.discovery import acquisition, production
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.review import service

prepare_env, media, s2 = _prepare_env, _media, _s2


def rule():
    return acquisition.ReviewClip(version=1, min_seconds=2, max_seconds=5, topic_words=["sail", "wind"])


def utterance():
    return {"range": {"start_us": 1000000, "end_us": 4000000, "first_word": 1, "last_word": 3},
            "word_count": 5,
            "words": [{"index": n, "text": t, "start_us": n * 1000000, "end_us": n * 1000000 + 800000}
                      for n, t in enumerate(("Before.", "Sail", "in", "wind!", "Next"))]}


def test_only_whole_timed_utterances_containing_every_topic_word():
    assert production._eligible(utterance(), rule())
    for i, patch in [(0, {"text": "before"}), (0, {"end_us": 1000010}), (1, {"text": "sailing"}),
                     (2, {"end_us": 2000000}), (3, {"text": "wind"}), (4, {"start_us": 3999999})]:
        edit = utterance()
        edit["words"][i].update(patch)
        assert not production._eligible(edit, rule())
    assert not production._eligible(utterance(), rule().model_copy(update={"min_seconds": 4}))


def context(s2):
    return SimpleNamespace(engine=s2.engine, payload={"account_id": s2.account}, settings=s2.settings)


def items(s2):
    return [SimpleNamespace(**item_row(s2, i["id"]), created_by=None, version_no=None) for i in s2.items]


@pytest.mark.parametrize("with_captions", [False, True])
def test_prepare_can_only_seed_one_exact_v1_and_replay_it(s2, monkeypatch, with_captions):
    # The transfer and lease checks have separate tests. Exercise real S2 persistence here.
    clips = items(s2)
    assert len(clips) > 1
    chosen = clips[1]
    ctx = context(s2)
    selection = rule()
    if with_captions:
        selection = acquisition.CaptionedReviewClip(**{**selection.model_dump(), "version": 2, "captions": "PRESET"})
    monkeypatch.setattr(production, "_bound", lambda conn, ctx: (selection, clips))
    monkeypatch.setattr(production, "_eligible", lambda edit, rule: edit["item_id"] == chosen.id)
    result = production.prepare(ctx)
    assert result["clip_id"] == chosen.id
    version = version_row(s2, result["edit_id"])
    assert version["version_no"] == 1 and version["created_by"] == production.ACTOR
    payload = version["payload"]
    assert payload["captions"]["enabled"] is with_captions
    assert payload["range"]["start_us"] == chosen.source_start_us
    assert payload["range"]["end_us"] == chosen.source_end_us
    if with_captions:
        assert service.captions.valid(payload["captions"])
    else:
        assert payload["captions"] == {"enabled": False}
    assert len(render_jobs(s2)) == 1
    chosen.current_edit_version_id = version["id"]
    chosen.created_by, chosen.version_no = production.ACTOR, 1
    assert production.prepare(ctx) == result
    assert len(render_jobs(s2)) == 1
    for clip in clips:
        current = item_row(s2, clip.id)
        assert current["current_review_decision_id"] is None
        assert bool(current["current_edit_version_id"]) == (clip.id == chosen.id)


def test_no_match_user_changes_and_lost_fence_leave_items_untouched(s2, monkeypatch):
    ctx, clips = context(s2), items(s2)
    monkeypatch.setattr(production, "_bound", lambda conn, ctx: (rule(), clips))
    monkeypatch.setattr(production, "_eligible", lambda edit, rule: False)
    assert production.prepare(ctx) == {"exception": "NO_MATCHING_UTTERANCE"}
    clips[0].current_edit_version_id = "other"
    assert production.prepare(ctx) == {"exception": "REVIEW_ALREADY_STARTED"}
    clips[0].current_edit_version_id = None
    def changed(edit, rule):
        clips[0].version += 1
        return True
    monkeypatch.setattr(production, "_eligible", changed)
    with pytest.raises(PermanentJobError, match="REVIEW_ALREADY_STARTED"):
        production.prepare(ctx)
    assert not render_jobs(s2)
    assert all(not item_row(s2, clip.id)["current_edit_version_id"] for clip in clips)


def test_old_permission_fingerprint_is_preserved():
    permission = acquisition.Permission(external_id="example1234", sha256="d"*64, size=1, max_seconds=10,
                                        expires_at="2031-01-01T00:00:00Z", rights_class="OWN", basis="Owned",
                                        evidence="Test", use="CLIP_ONLY")
    before = permission.model_dump(mode="json")
    del before["review_clip"]
    cfg = SimpleNamespace(origin="http://127.0.0.1:8001", profile_version=1)
    original = acquisition.ingest.request_sha256({"origin": cfg.origin, "version": 1, "item": before})
    assert acquisition._fingerprint(cfg, permission) == original
    assert acquisition._fingerprint(cfg, permission.model_copy(update={"review_clip": rule()})) != original


def test_preset_requires_a_distinct_explicit_permission():
    cfg = SimpleNamespace(origin="http://127.0.0.1:8001", profile_version=1)
    legacy = dict(external_id="example1234", sha256="d"*64, size=1, max_seconds=10,
                  expires_at="2031-01-01T00:00:00Z", rights_class="OWN", basis="Owned",
                  evidence="Test", use="CLIP_ONLY", review_clip=rule().model_dump())
    plain = acquisition.Permission(**legacy)
    assert plain.model_dump(mode="json") == legacy
    expected = acquisition.ingest.request_sha256({"origin": cfg.origin, "version": 1, "item": legacy})
    assert acquisition._fingerprint(cfg, plain) == expected
    for bad in ({"version": 2}, {"captions": "PRESET"}, {"version": 2, "captions": True},
                {"version": 2, "captions": "CUSTOM"}):
        with pytest.raises(ValueError):
            acquisition.Permission(**{**legacy, "review_clip": {**legacy["review_clip"], **bad}})
    captioned = acquisition.Permission(**{**legacy, "review_clip": {
        **legacy["review_clip"], "version": 2, "captions": "PRESET"}})
    assert acquisition._fingerprint(cfg, captioned) != expected
    assert acquisition.Permission.model_validate_json(captioned.model_dump_json()) == captioned


def test_caption_preset_failure_does_not_commit_a_plain_clip(s2, monkeypatch):
    selection = acquisition.CaptionedReviewClip(**{**rule().model_dump(), "version": 2, "captions": "PRESET"})
    clips = items(s2)
    monkeypatch.setattr(production, "_bound", lambda conn, ctx: (selection, clips))
    monkeypatch.setattr(production, "_eligible", lambda edit, rule: True)

    def unknown(*args):
        raise ValueError("Unavailable preset")

    monkeypatch.setattr(service.captions, "resolve", unknown)
    with pytest.raises(PermanentJobError, match="CAPTION_PRESET_UNKNOWN"):
        production.prepare(context(s2))
    assert not render_jobs(s2)
    assert all(not item_row(s2, c.id)["current_edit_version_id"] for c in clips)
