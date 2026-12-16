"""Advisory SOURCE cuts. All audio and transcripts in these tests are synthetic."""

import hashlib
import wave
from dataclasses import replace

import pytest
from selection_helpers import S, T_SHA, doc_from_words
from sqlalchemy import update
from test_pipeline_transcribe import add_asr_audio
from test_review_s21 import api, counts, item, new_version, prepare_env, s2  # noqa: F401

from factory.backend.asr.audio import SAMPLE_RATE
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.review import edge_check, editdoc
from factory.backend.selection.transcript_view import view_of


def pcm(tmp_path, *edges):
    samples = bytearray(SAMPLE_RATE * 2 * 8)
    for us in edges:
        i = us * SAMPLE_RATE // S
        n = SAMPLE_RATE // 10
        samples[2 * (i - n):2 * (i + n)] = b"\x00\x08\x00\xf8" * n
    path = tmp_path / "input.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        w.writeframes(samples)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def example():
    words = [(i * S, i * S + 400_000, "word", .9) for i in range(1, 8)]
    doc = doc_from_words(words, duration_us=8 * S, speech=[(S, 7 * S)])
    view = view_of(doc, transcript_sha256=T_SHA)
    start, end = editdoc.derive_range(view, 2, 4)
    return view, dict(first_word=2, last_word=4, start_us=start, end_us=end)


@pytest.mark.parametrize("opening", [True, False])
def test_sustained_audio_in_a_speech_gap_and_outward_options(tmp_path, opening):
    view, cut = example()
    side, fixed = ("start", "end") if opening else ("end", "start")
    edge = cut[side + "_us"]
    audio = pcm(tmp_path, edge)
    finding, = edge_check.inspect(view, cut, *audio, context=2)
    assert (finding["edge"], finding["original_us"], finding["reason"]) == (side, edge, "ACTIVE_GAP")
    assert finding["word_index"] is None
    assert len(finding["alternatives"]) == 2
    for alt in finding["alternatives"]:
        assert (alt["start_us"], alt["end_us"]) == editdoc.derive_range(view, alt["first_word"], alt["last_word"])
        assert alt[fixed + "_us"] == cut[fixed + "_us"]
        assert alt["start_us"] < edge if opening else alt["end_us"] > edge
    assert not edge_check.inspect(view, cut, *audio, context=1, max_us=3 * S)[0]["alternatives"]
    assert not edge_check.inspect(replace(view, halluc=(True,)), cut, *audio, context=2)[0]["alternatives"]
    assert edge_check.inspect(replace(view, speech_us=()), cut, *audio, context=2) == []
    assert edge_check.inspect(view, cut, *pcm(tmp_path), context=2) == []


def test_nearby_loud_gaps_and_remote_quiet_regions_are_not_proposed(tmp_path):
    view, cut = example()
    _, next_edge = editdoc.derive_range(view, 2, 5)
    audio = pcm(tmp_path, cut["end_us"], next_edge)
    finding, = edge_check.inspect(view, cut, *audio, context=1)
    assert finding["alternatives"] == []
    assert edge_check.inspect(view, cut, *audio, context=2)[0]["alternatives"][0]["last_word"] == 6
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(edge_check, "SEARCH_US", S)
        assert not edge_check.inspect(view, cut, *audio, context=2)[0]["alternatives"]


def test_overlapping_word_is_a_distinct_signal_even_in_silence(tmp_path):
    view, cut = example()
    # The next timed word starts before the selected word ends. A normal edit can land inside it.
    words = list(view.words)
    words[5] = replace(words[5], start_us=5_200_000)
    view = replace(view, words=tuple(words), gaps=(*view.gaps[:5], 0, *view.gaps[6:]))
    cut["start_us"], cut["end_us"] = editdoc.derive_range(view, 2, 4)
    audio = pcm(tmp_path)
    finding, = edge_check.inspect(view, cut, *audio, context=1)
    assert finding["reason"] == "WORD_INTERVAL" and finding["word_index"] == 5
    assert finding["original_us"] == 5_400_000 and finding["alternatives"][0]["last_word"] == 5
    with pytest.raises(ValueError, match="clock"):
        edge_check.inspect(replace(view, duration_us=7 * S), cut, *audio, context=1)


def test_api_is_scoped_read_only_and_refuses_unbound_or_tampered_audio(api, s2, prepare_env):
    row = item(s2)
    url = f"/api/accounts/gaming/content-items/{row['id']}/edit"
    check = url + "/boundary-check"
    params = {"expected_item_version": row["version"]}
    assert api.get(check.replace("/gaming/", "/food/"), params=params).status_code == 404
    assert api.get(check, params=params).status_code == 409
    seed = api.get(url).json()
    audio = add_asr_audio(prepare_env, s2["run"], frames=seed["media_duration_us"] * SAMPLE_RATE // S)
    producer = dict(asr_audio_artifact_id=audio["id"], asr_audio_producer_key=audio["producer_key"])
    for digest, expected in [("0" * 64, 409), (audio["sha256"], 200)]:
        with write_transaction(s2["engine"]) as conn:
            conn.execute(update(Artifact).where(Artifact.id == row["transcript_artifact_id"]).values(
                derived_from_id=audio["id"], producer=dict(producer, asr_audio_sha256=digest)))
        response = api.get(check, params=params)
        assert response.status_code == expected
    assert response.json()["range"] == seed["range"] and response.json()["edit_version_id"] is None
    assert counts(s2["engine"]) == (0, 0)
    new_version(s2, row)
    current = item(s2)
    before = counts(s2["engine"])
    assert before == (2, 0)  # first save materializes both the seed and the user's edit
    assert api.get(check, params=params).status_code == 409
    params["expected_item_version"] = current["version"]
    report = api.get(check, params=params)
    assert "no-store" in report.headers["cache-control"]
    assert report.json()["edit_version_id"] == current["current_edit_version_id"]
    assert report.json()["range"] == api.get(url).json()["range"]
    path = s2["paths"].resolve_rel(s2["account"], audio["rel_path"])
    with path.open("r+b") as output:
        output.seek(-1, 2)
        output.write(b"\xff")
    assert api.get(check, params=params).status_code == 409
    assert item(s2) == current and counts(s2["engine"]) == before
