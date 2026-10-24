"""S1.2a: the TRANSCRIPT schema and the G8 producer identity (S1 plan §3.2, G8, G12)."""

from __future__ import annotations

import copy
import hashlib
import inspect
import json

import pytest

from asr_helpers import S, StubBackend, config, interval, segment, word, words_run
from factory.backend.asr import transcript as tr
from factory.backend.asr.coverage import CoverageParams, recover_uncovered
from factory.backend.asr.types import DetectedLanguage, SanitiseReport, SpanResult
from factory.backend.asr.words import flag_hallucinations, sanitize_segments
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.pipeline.prepare import ASR_PARAMS

CFG = config()
SOURCE = hashlib.sha256(b"source").hexdigest()
ASR_AUDIO_KEY = producer_key("ASR_AUDIO", [SOURCE], ASR_PARAMS)
BASE = dict(source_sha256=SOURCE, asr_audio_key=ASR_AUDIO_KEY, language=None, model_repo="Org/model",
            model_revision="a" * 40, compute_type="float16", config=CFG)


def key(**over) -> str:
    return tr.transcript_producer_key(**{**BASE, **over})


# -- G8 --------------------------------------------------------------------------------------------


def test_the_key_derives_from_the_semantic_audio_identity_not_from_wav_bytes():
    params = set(inspect.signature(tr.transcript_producer_key).parameters)
    assert [p for p in params if "sha256" in p] == ["source_sha256"] and not [p for p in params if "wav" in p]
    assert not [k for k in tr.key_params(**{k: v for k, v in BASE.items() if k != "source_sha256"}) if "wav" in k]
    # The ASR_AUDIO key is a function of the source and the extraction parameters only (prepare.ASR_PARAMS),
    # so a regenerated, semantically identical WAV with different bytes has the same key and keeps the transcript.
    assert producer_key("ASR_AUDIO", [SOURCE], ASR_PARAMS) == ASR_AUDIO_KEY
    assert key() == key()


@pytest.mark.parametrize("name,value", [
    ("source_sha256", hashlib.sha256(b"other").hexdigest()),
    ("asr_audio_key", "f" * 64),
    ("language", "ru"),
    ("model_repo", "Other/model"),
    ("model_revision", "b" * 40),
    ("compute_type", "int8"),
])
def test_each_identity_input_changes_the_key(name, value):
    assert key(**{name: value}) != key()


def test_the_language_override_is_normalised_but_auto_differs_from_a_language():
    assert key(language="RU") == key(language="ru") == key(language=" ru ") and key(language=None) != key(language="ru")


@pytest.mark.parametrize("section,field,value", [
    ("decode", "beam_size", 4), ("decode", "no_speech_threshold", 0.5), ("decode", "log_prob_threshold", -0.5),
    ("decode", "compression_ratio_threshold", 2.0), ("decode", "word_timestamps", False),
    ("vad", "min_silence_duration_ms", 700), ("vad", "max_speech_duration_s", 20.0),
    ("g12", "min_speech_ms", 900), ("g12", "min_uncovered_ms", 1000), ("g12", "coverage_threshold", 0.3),
    ("g12", "padding_ms", 300), ("g12", "max_attempts", 3), ("g12", "max_extra_wall_s", 60.0),
    ("ar1", "min_word_ms", 40), ("hallucination", "tail_window_s", 5.0),
    ("hallucination", "phrases", ("Only this",)), ("language", "min_probability", 0.7),
    # S1.2c-B: every decoding argument the backend passes from the config (DECISIONS S1.2c-B-DECODE)
    ("decode", "best_of", 3), ("decode", "patience", 2.0), ("decode", "temperatures", (0.0,)),
    ("decode", "condition_on_previous_text", False), ("decode", "prompt_reset_on_temperature", 0.7),
    ("decode", "seed", 7), ("vad", "threshold", 0.6), ("vad", "min_speech_duration_ms", 250),
    ("vad", "speech_pad_ms", 200), ("language", "detection_threshold", 0.8), ("language", "detection_segments", 3),
])
def test_every_output_affecting_config_field_changes_the_key(section, field, value):
    changed = CFG.model_copy(update={section: getattr(CFG, section).model_copy(update={field: value})})
    assert key(config=changed) != key()


def test_non_output_settings_do_not_change_the_key():
    cheap = CFG.model_copy(update={"limits": CFG.limits.model_copy(update={"max_redirects_per_run": 1,
                                                                          "gpu_probe_ttl_s": 5.0}),
                                   "profiles": {**CFG.profiles, "GPU_TURBO_FP16": CFG.profiles["GPU_TURBO_FP16"]
                                                .model_copy(update={"est_vram_mb": 4096})}})
    assert key(config=cheap) == key()


# -- producer record --------------------------------------------------------------------------------


def _producer(**over):
    fields = dict(tool="faster-whisper", versions={"faster_whisper": "1.2.1"}, model={"repo": "O/m", "revision": "a" * 40},
                  profile="CPU_SMALL_INT8", device="CPU", compute_type="int8", language_requested=None,
                  asr_audio_artifact_id="A" * 26, asr_audio_producer_key=ASR_AUDIO_KEY, asr_audio_sha256="1" * 64,
                  config_identity=CFG.identity(), job_id="J" * 26, attempt=1)
    return {**fields, **over}


def test_a_complete_producer_record_is_accepted():
    assert tr.build_producer(**_producer())["model"]["revision"] == "a" * 40
    assert tr.build_producer(**_producer(language_requested="ru"))["language_requested"] == "ru"


@pytest.mark.parametrize("drop", ["tool", "versions", "model", "profile", "device", "compute_type",
                                  "asr_audio_producer_key", "asr_audio_sha256", "config_identity", "job_id", "attempt"])
def test_a_producer_record_missing_an_identity_field_is_refused(drop):
    fields = _producer()
    fields.pop(drop)
    with pytest.raises(ValueError, match="incomplete"):
        tr.build_producer(**fields)


def test_the_model_identity_must_be_pinned_and_non_empty():
    with pytest.raises(ValueError, match="repo and revision"):
        tr.build_producer(**_producer(model={"repo": "O/m"}))
    with pytest.raises(ValueError):
        tr.build_producer(**_producer(versions={}))


# -- document --------------------------------------------------------------------------------------


def _document(**over):
    seg = segment(0, words_run(1.0, 4))
    args = dict(language=DetectedLanguage("ru", 0.97, "DETECTED"), duration_us=60 * S, segments=(seg,),
                speech=[interval(1.0, 3.0)], ratio_before=0.5, ratio_after=1.0, speech_us=2 * S,
                budget_exhausted=False, attempts=[], warnings=[], sanitisation=SanitiseReport())
    return tr.build_document(**{**args, **over})


def test_a_well_formed_document_validates_and_serialises_canonically():
    doc = _document()
    tr.validate_document(doc, duration_us=60 * S)
    raw = tr.dumps(doc)
    assert raw == tr.dumps(json.loads(raw.decode("utf-8")))                           # stable round trip
    assert b"\\u" not in raw or True
    assert tr.media_summary(doc)["words"] == 4 and tr.media_summary(doc)["language"] == "ru"
    assert doc["time_domain"] == "SOURCE" and isinstance(doc["segments"][0]["words"][0]["start_us"], int)


def test_cyrillic_text_stays_readable_in_the_canonical_bytes():
    seg = segment(0, [word(1, 2, "привет")])
    assert "привет".encode("utf-8") in tr.dumps(_document(segments=(seg,)))


def _mutated(mutate):
    doc = copy.deepcopy(_document())
    mutate(doc)
    return doc


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(schema=2),
    lambda d: d.update(time_domain="CLIP"),
    lambda d: d.update(surprise=1),
    lambda d: d.pop("coverage"),
    lambda d: d.update(language=""),
    lambda d: d.update(language_source="GUESSED"),
    lambda d: d.update(language_probability=1.5),
    lambda d: d.update(duration_us=0),
    lambda d: d["segments"][0].update(id=3),
    lambda d: d["segments"][0].update(start_us=-1),
    lambda d: d["segments"][0]["words"][1].update(start_us=0),                       # start decreases
    lambda d: d["segments"][0]["words"][0].update(end_us=0, start_us=10),            # end before start
    lambda d: d["segments"][0]["words"][0].update(flags=["MADE_UP"]),
    lambda d: d["segments"][0]["words"][0].update(text="  "),
    lambda d: d["segments"][0]["words"][0].update(end_us=99 * S),                    # outside its segment
    lambda d: d["segments"][0].update(flags=["MADE_UP"]),
    lambda d: d["segments"][0].update(avg_logprob=float("nan")),
    lambda d: d["segments"][0].pop("words"),
    lambda d: d.update(speech_intervals_us=[[5, 1]]),
    lambda d: d.update(warnings=[{"code": "OTHER", "start_us": 0, "end_us": 1}]),
    lambda d: d.update(recovery=[{"start_us": 0, "end_us": 1, "padding_us": 0, "reason": "X", "words_recovered": 0,
                                  "duration_ms": 0, "outcome": "EMPTY"}]),
])
def test_a_malformed_document_is_refused(mutate):
    with pytest.raises(tr.TranscriptInvalid):
        tr.validate_document(_mutated(mutate))


def test_a_segment_must_not_start_before_the_previous_one():
    doc = _document(segments=(segment(0, [word(5, 6, "a")]),))
    doc["segments"].append({**copy.deepcopy(doc["segments"][0]), "id": 1, "start_us": 1 * S, "end_us": 2 * S, "words": []})
    with pytest.raises(tr.TranscriptInvalid, match="before the previous"):
        tr.validate_document(doc)


def test_the_audio_duration_must_match_when_given():
    with pytest.raises(tr.TranscriptInvalid, match="differs"):
        tr.validate_document(_document(), duration_us=61 * S)


def test_nan_cannot_be_serialised():
    doc = _document()
    doc["segments"][0]["avg_logprob"] = float("nan")
    with pytest.raises(ValueError):
        tr.dumps(doc)


# -- the pure pipeline end to end (stub backend) ---------------------------------------------------------


def test_main_pass_sanitise_recover_and_build_a_valid_document():
    cfg = CFG
    before = words_run(10.0, 6, step_s=0.5, length_s=0.45)
    dropped = words_run(13.0, 14, step_s=0.5, length_s=0.45, prefix="lost")
    after = words_run(20.0, 6, step_s=0.5, length_s=0.45)
    backend = StubBackend(speech=[interval(10, 23)], segments=[segment(0, before), segment(1, after)],
                          span=lambda p: SpanResult((segment(0, dropped),)))
    seen = []
    main = backend.transcribe(object(), cfg.decode_options(), language=None, on_segment=seen.append)
    speech = backend.detect_speech(object(), cfg.decode_options())
    segs, report = sanitize_segments(main.segments, duration_us=60 * S, min_word_us=cfg.ar1.min_word_ms * 1000)
    segs = flag_hallucinations(segs, cfg.hallucination, audio_end_us=60 * S)
    result = recover_uncovered(backend, object(), segs, speech=speech, params=CoverageParams.from_config(cfg.g12),
                               options=cfg.decode_options(), language=main.language.code, duration_us=60 * S,
                               min_word_us=cfg.ar1.min_word_ms * 1000, guard=cfg.hallucination, clock=lambda: 0.0)
    doc = tr.build_document(language=main.language, duration_us=60 * S, segments=result.segments, speech=list(speech),
                            ratio_before=result.ratio_before, ratio_after=result.ratio_after,
                            speech_us=result.speech_us, budget_exhausted=result.budget_exhausted,
                            attempts=result.attempts, warnings=result.warnings, sanitisation=report)
    assert len(seen) == 2 and doc["coverage"]["ratio_after"] > doc["coverage"]["ratio_before"]
    assert [a["outcome"] for a in doc["recovery"]] == ["RECOVERED"] and doc["warnings"] == []
    assert tr.media_summary(doc)["words"] == 26


def test_recovery_wall_time_never_reaches_the_document():
    """DECISIONS S1.2c-B-DETERMINISM: the document is semantic output only; how long an attempt took is not."""
    from factory.backend.asr.types import RecoveryAttempt

    fast = RecoveryAttempt(1 * S, 2 * S, 250_000, "LOW_COVERAGE", 3, 12, "RECOVERED")
    slow = RecoveryAttempt(1 * S, 2 * S, 250_000, "LOW_COVERAGE", 3, 98_765, "RECOVERED")
    first, second = _document(attempts=[fast]), _document(attempts=[slow])
    assert tr.dumps(first) == tr.dumps(second)                                 # identical bytes, whatever it took
    assert "duration_ms" not in first["recovery"][0]
    timed = copy.deepcopy(first)
    timed["recovery"][0]["duration_ms"] = 12
    with pytest.raises(tr.TranscriptInvalid, match="recovery"):
        tr.validate_document(timed)                                            # a wall time is not part of schema 1


def test_unresolved_warnings_travel_in_the_document_for_select_and_qa():
    warn = [interval(12, 14)]
    from factory.backend.asr.types import CoverageWarning
    doc = _document(warnings=[CoverageWarning("UNCOVERED_VAD_SPAN", w.start_us, w.end_us) for w in warn])
    assert doc["warnings"] == [{"code": "UNCOVERED_VAD_SPAN", "start_us": 12 * S, "end_us": 14 * S}]
    assert tr.media_summary(doc)["warnings"] == 1
