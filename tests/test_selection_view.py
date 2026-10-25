"""S1.3-A: the integer view of a TRANSCRIPT: normal form of text, optional scenes, label sanitiser, the consumed-field
checks and the expected TRANSCRIPT producer key (DECISIONS S1.3-DETERMINISM, S1.3-SCENES, S1.3-TEXT, S1.3-KEYHELPER,
S1.3-A-REVIEW-STDLIB). The tests may import the ASR and pipeline modules; the selection package may not."""

from __future__ import annotations

import copy

import pytest
from selection_helpers import CONFIGS, HALLUCINATION, SCENES_SHA, T_SHA, build_doc, doc_from_words, make_view

from factory.backend.asr import coverage, words
from factory.backend.asr import transcript as asr_transcript
from factory.backend.asr.config import asr_config
from factory.backend.asr.transcript import transcript_producer_key, validate_document
from factory.backend.asr.types import Segment
from factory.backend.asr.words import cue_eligible
from factory.backend.pipeline import prepare
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.selection import transcript_view as tv
from factory.backend.selection.transcript_view import (
    ASR_AUDIO_PARAMS,
    LABEL_MAX_CHARS,
    TranscriptViewInvalid,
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
    with pytest.raises(TranscriptViewInvalid):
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


def test_every_mirrored_asr_and_pipeline_value_equals_the_real_one():
    assert tv.TRANSCRIPT_SCHEMA == asr_transcript.SCHEMA and tv.TRANSCRIPT_KEY_SCHEMA == asr_transcript.KEY_PARAMS_SCHEMA
    assert tv.TRANSCRIPT_CLASS == asr_transcript.ARTIFACT_CLASS
    assert tv.FLAG_HALLUCINATION == words.FLAG_HALLUCINATION and tv.UNCOVERED_VAD_SPAN == coverage.UNCOVERED_VAD_SPAN
    for artifact_class, inputs, params in (("ASR_AUDIO", [T_SHA], prepare.ASR_PARAMS), ("X", [], {}),
                                           ("TRANSCRIPT", [T_SHA, SCENES_SHA], {"é": [1, None, "ü"], "a": {"b": 2}})):
        assert tv._producer_key(artifact_class, inputs, params) == producer_key(artifact_class, inputs, params)


def test_the_helper_documents_also_pass_the_full_transcript_schema():
    # the view checks only what it consumes; the documents the tests build are complete schema-1 TRANSCRIPTs
    validate_document(build_doc([(1.0, "Hello world"), (2.0, "again")], seg_flags={0: [HALLUCINATION]}))
    validate_document(doc_from_words([(0, 300_000, "a", 0.9)], duration_us=1_000_000, warnings=[(0, 500_000)]))


def test_fields_the_view_does_not_read_are_left_to_the_full_schema_check_of_s13b():
    doc = build_doc([(0, "some words here")])
    for key in ("coverage", "recovery", "sanitisation", "language_probability", "language_source"):
        del doc[key]
    doc["extra"] = {"anything": True}
    doc["segments"][0]["avg_logprob"] = "not read"
    doc["warnings"] = [{"code": "SOME_LATER_WARNING", "detail": 1}]
    assert len(view_of(doc, transcript_sha256=T_SHA).words) == 3


def broken(edit):
    doc = copy.deepcopy(doc_from_words([(1_000_000, 1_300_000, "a", 0.9), (1_300_000, 1_600_000, "b", 0.9)],
                                       duration_us=3_000_000, warnings=[(2_000_000, 2_500_000)]))
    edit(doc)
    return doc


def word(doc, index=0):
    return doc["segments"][0]["words"][index]


CONSUMED = {
    "only junk left": lambda d: d.clear() or d.update(segments=5),
    "schema 2": lambda d: d.update(schema=2),
    "schema a bool": lambda d: d.update(schema=True),
    "another time domain": lambda d: d.update(time_domain="CLIP"),
    "language missing": lambda d: d.pop("language"),
    "zero duration": lambda d: d.update(duration_us=0),
    "float duration": lambda d: d.update(duration_us=3_000_000.0),
    "segments not a list": lambda d: d.update(segments={}),
    "flags not a list": lambda d: d["segments"][0].update(flags="HALLUCINATION_SUSPECT"),
    "a flag that is not text": lambda d: d["segments"][0].update(flags=[1]),
    "words not a list": lambda d: d["segments"][0].update(words=None),
    "a word that is not an object": lambda d: d["segments"][0]["words"].append(5),
    "a negative start": lambda d: word(d).update(start_us=-1),
    "start after end": lambda d: word(d).update(start_us=1_400_000),
    "end beyond the media": lambda d: word(d, 1).update(end_us=3_000_001),
    "a float time": lambda d: word(d).update(end_us=1_300_000.0),
    "a bool time": lambda d: word(d).update(start_us=False),
    "starts going backwards": lambda d: word(d, 1).update(start_us=900_000, end_us=1_000_000),
    "text not a string": lambda d: word(d).update(text=None),
    "probability above one": lambda d: word(d).update(probability=1.5),
    "negative probability": lambda d: word(d).update(probability=-0.1),
    "probability a bool": lambda d: word(d).update(probability=True),
    "probability as text": lambda d: word(d).update(probability="0.9"),
    "probability NaN": lambda d: word(d).update(probability=float("nan")),
    "probability missing": lambda d: word(d).pop("probability"),
    "speech not a list": lambda d: d.update(speech_intervals_us=None),
    "a speech interval of one number": lambda d: d.update(speech_intervals_us=[[1]]),
    "a reversed speech interval": lambda d: d.update(speech_intervals_us=[[2, 1]]),
    "a float speech bound": lambda d: d.update(speech_intervals_us=[[1.0, 2]]),
    "warnings not a list": lambda d: d.update(warnings={}),
    "a warning without a code": lambda d: d["warnings"].append({"start_us": 1}),
    "an uncovered span without bounds": lambda d: d["warnings"][0].pop("end_us"),
    "a reversed uncovered span": lambda d: d["warnings"][0].update(start_us=2_600_000),
}


def test_the_well_formed_document_used_below_is_accepted():
    assert len(view_of(broken(lambda d: None), transcript_sha256=T_SHA).words) == 2


@pytest.mark.parametrize("name", sorted(CONSUMED))
def test_a_malformed_field_the_view_consumes_is_refused(name):
    with pytest.raises(TranscriptViewInvalid):
        view_of(broken(CONSUMED[name]), transcript_sha256=T_SHA)


def test_a_document_that_is_not_an_object_is_refused():
    for junk in (None, [], "doc", 5):
        with pytest.raises(TranscriptViewInvalid, match="not an object"):
            view_of(junk, transcript_sha256=T_SHA)


def test_the_expected_transcript_key_follows_the_run_pin_and_the_language():
    asr = asr_config(CONFIGS)
    pin = asr.models["small"]
    args = dict(source_sha256=T_SHA, model_repo=pin.repo, model_revision=pin.revision, compute_type="int8",
                asr_identity=asr.identity())
    by_hand = transcript_producer_key(
        source_sha256=T_SHA, asr_audio_key=producer_key("ASR_AUDIO", [T_SHA], prepare.ASR_PARAMS), language=None,
        model_repo=pin.repo, model_revision=pin.revision, compute_type="int8", config=asr)
    assert expected_transcript_key(language=None, **args) == by_hand
    assert expected_transcript_key(language="ru", **args) != by_hand
    assert expected_transcript_key(language=" RU ", **args) == expected_transcript_key(language="ru", **args)
    assert expected_transcript_key(language=None, **{**args, "compute_type": "float16"}) != by_hand
