"""S1.3-A: the integer view of a TRANSCRIPT: normal form of text, optional scenes, label sanitiser, the expected TRANSCRIPT
producer key (DECISIONS S1.3-DETERMINISM, S1.3-SCENES, S1.3-TEXT, S1.3-KEYHELPER)."""

from __future__ import annotations

import pytest
from selection_helpers import CONFIGS, HALLUCINATION, SCENES_SHA, T_SHA, build_doc, doc_from_words, make_view

from factory.backend.asr.config import asr_config
from factory.backend.asr.transcript import transcript_producer_key
from factory.backend.asr.types import Segment
from factory.backend.asr.words import cue_eligible
from factory.backend.pipeline import prepare
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.selection.transcript_view import (
    ASR_AUDIO_PARAMS,
    LABEL_MAX_CHARS,
    TranscriptInvalid,
    expected_transcript_key,
    normalize_language,
    sanitize_label,
    token_of,
    view_of,
)


def test_a_token_is_normalised_and_loses_edge_punctuation_only():
    assert token_of("  Hello, ") == "hello" and token_of("(Don't)") == "don't" and token_of("…") == ""
    assert token_of("Straße") == "strasse" and token_of("Café") == "café"
    assert token_of("well-known.") == "well-known" and token_of("3.5%") == "3.5"
    assert token_of("Don\N{RIGHT SINGLE QUOTATION MARK}t") == token_of("don\N{MODIFIER LETTER APOSTROPHE}t") == "don't"
    assert token_of("DON'T") == "don't"                                          # one apostrophe whichever way it is typed


def test_a_label_loses_controls_collapses_whitespace_and_is_truncated():
    assert sanitize_label("a\x00b\tc\n d​e") == "ab c de"
    long = "word " * 200
    clipped = sanitize_label(long)
    assert len(clipped) <= LABEL_MAX_CHARS and clipped == sanitize_label(clipped) and not clipped.endswith(" ")
    assert sanitize_label("Café \ud800 ok") == "Café ok"                 # NFC, case kept, a lone surrogate is dropped


def test_the_view_holds_integers_only_and_precomputed_gaps():
    doc = build_doc([(1.0, "Hello world"), (2.0, "again")], prob=0.95)
    doc["segments"][0]["words"][1]["probability"] = None
    view = make_view(doc)
    assert [w.prob_ppm for w in view.words] == [950_000, 1_000_000, 950_000]
    assert [w.token for w in view.words] == ["hello", "world", "again"] and view.words[0].text == "Hello"
    assert view.gaps == (1_000_000, 0, 2_000_000, 1_000_000)                      # first start, 0, silence, trailing silence
    assert view.duration_us == 4_900_000 and view.bad_prefix == (0, 0, 0, 0) and view.language == "en"
    assert view.prob_prefix == (0, 950_000, 1_950_000, 2_900_000)
    assert view.transcript_sha256 == T_SHA and view.scenes_us == () and view.scenes_sha256 is None


def test_an_invalid_transcript_or_a_malformed_hash_is_refused():
    doc = build_doc([(0, "some words here")])
    broken = {**doc, "schema": 2}
    with pytest.raises(TranscriptInvalid):
        view_of(broken, transcript_sha256=T_SHA)
    for bad in ("", "abc", T_SHA.upper(), 5):
        with pytest.raises(ValueError, match="sha256"):
            view_of(doc, transcript_sha256=bad)
    with pytest.raises(ValueError, match="sha256"):
        view_of(doc, transcript_sha256=T_SHA, scenes_sha256="nope")


def test_scenes_are_optional_and_cuts_need_their_identity():
    doc = build_doc([(0, "some words here")], duration_s=10)
    assert make_view(doc).scenes_us == ()
    with pytest.raises(ValueError, match="scenes_sha256"):
        make_view(doc, scenes=(1_000_000,))
    view = make_view(doc, scenes=(5_000_000, 1_000_000, 5_000_000, -1, 99_000_000), scenes_sha=SCENES_SHA)
    assert view.scenes_us == (1_000_000, 5_000_000) and view.scenes_sha256 == SCENES_SHA
    assert make_view(doc, scenes=(), scenes_sha=SCENES_SHA).scenes_us == ()       # an empty but real scene input
    for bad in (1.5, True, "5"):
        with pytest.raises(ValueError, match="integer"):
            make_view(doc, scenes=(bad,), scenes_sha=SCENES_SHA)


def test_the_language_code_is_reduced_to_its_primary_subtag():
    assert normalize_language("EN-us") == "en" and normalize_language("pt_BR") == "pt" and normalize_language("x1") == "und"
    assert make_view(build_doc([(0, "one two three")], language="RU")).language == "ru"


def test_the_hallucination_flag_is_exactly_what_cue_eligible_refuses():
    flags = {0: [], 1: [HALLUCINATION], 2: ["RECOVERED"]}
    doc = build_doc([(0, " ".join(f"w{i}" for i in range(60)))], seg_flags=flags)
    view = make_view(doc)
    expected = [not cue_eligible(Segment(i, 0, 0, "", flags=tuple(flags[i]))) for i in range(3)]
    assert list(view.halluc) == expected == [False, True, False]


def test_words_that_start_before_the_previous_one_ends_are_counted_as_bad_timing():
    words = [(0, 500_000, "a", 0.9), (400_000, 700_000, "b", 0.9), (800_000, 900_000, "c", 0.9)]
    view = make_view(doc_from_words(words, duration_us=2_000_000))
    assert view.bad_prefix == (0, 0, 1, 1)


def test_the_informational_shares_are_integers():
    view = make_view(build_doc([(0, "Hi there. How are you? Fine")]))
    assert view.sentence_end_permille == 333 and view.speech_permille == 642


def test_the_asr_audio_identity_mirrors_the_prepare_stage():
    assert ASR_AUDIO_PARAMS == prepare.ASR_PARAMS


def test_the_expected_transcript_key_follows_the_run_pin_and_the_language():
    asr = asr_config(CONFIGS)
    pin = asr.models["small"]
    args = dict(source_sha256=T_SHA, model_repo=pin.repo, model_revision=pin.revision, compute_type="int8", asr=asr)
    by_hand = transcript_producer_key(
        source_sha256=T_SHA, asr_audio_key=producer_key("ASR_AUDIO", [T_SHA], prepare.ASR_PARAMS), language=None,
        model_repo=pin.repo, model_revision=pin.revision, compute_type="int8", config=asr)
    assert expected_transcript_key(language=None, **args) == by_hand
    assert expected_transcript_key(language="ru", **args) != by_hand
    assert expected_transcript_key(language=" RU ", **args) == expected_transcript_key(language="ru", **args)
    assert expected_transcript_key(language=None, **{**args, "compute_type": "float16"}) != by_hand
