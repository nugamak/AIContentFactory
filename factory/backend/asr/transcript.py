"""The TRANSCRIPT artifact: schema, validation, canonical bytes and the producer identity (S1 plan §3.2, G8, G12).

Document (``schema`` 1), every time an integer in microseconds of the SOURCE domain; sample 0 of the prepared
WAV is SOURCE 0, so recognised times need no offset::

    {schema, time_domain: "SOURCE", language, language_probability, language_source: DETECTED|CONFIGURED,
     duration_us,
     segments: [{id, start_us, end_us, text, avg_logprob, no_speech_prob, compression_ratio, flags,
                 words: [{start_us, end_us, text, probability, flags}]}],
     speech_intervals_us: [[start, end]],
     coverage: {speech_us, ratio_before, ratio_after, budget_exhausted},
     recovery: [{start_us, end_us, padding_us, reason, words_recovered, outcome}],
     warnings: [{code: "UNCOVERED_VAD_SPAN", start_us, end_us}],
     sanitisation: {...}}

The document is deterministic semantic output only (DECISIONS S1.2c-B-DETERMINISM): nothing measured on the host
(wall times, RTF, free VRAM, threads, the device) is part of it; that lives in ``artifacts.producer["diagnostics"]``,
outside the file, its sha256 and the G8 key. The one time-dependent fact is G12's own: when the wall-time recovery
budget runs out, ``coverage.budget_exhausted`` is true and which spans were tried depended on time.

G8: the producer key of a TRANSCRIPT derives from the source identity, the *semantic* identity of its
ASR_AUDIO (the ASR_AUDIO producer_key, never the WAV bytes), the requested language and every configured
field that changes the output. A regenerated, semantically identical WAV therefore keeps the transcript.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from typing import Any

from factory.backend.asr.config import AsrConfig
from factory.backend.asr.coverage import OUTCOMES, REASONS, UNCOVERED_VAD_SPAN
from factory.backend.asr.types import (
    CoverageWarning,
    DetectedLanguage,
    Interval,
    RecoveryAttempt,
    SanitiseReport,
    Segment,
)
from factory.backend.asr.words import SEGMENT_FLAGS, WORD_FLAGS
from factory.backend.pipeline.artifacts import producer_key

SCHEMA = 1
KEY_PARAMS_SCHEMA = 1
ARTIFACT_CLASS = "TRANSCRIPT"
LANGUAGE_SOURCES = ("DETECTED", "CONFIGURED")
REQUIRED_PRODUCER_FIELDS = (
    "tool", "versions", "model", "profile", "device", "compute_type", "language_requested", "asr_audio_artifact_id",
    "asr_audio_producer_key", "asr_audio_sha256", "config_identity", "job_id", "attempt")

_DOC_KEYS = {"schema", "time_domain", "language", "language_probability", "language_source", "duration_us",
             "segments", "speech_intervals_us", "coverage", "recovery", "warnings", "sanitisation"}
_SEGMENT_KEYS = {"id", "start_us", "end_us", "text", "avg_logprob", "no_speech_prob", "compression_ratio", "flags",
                 "words"}
_WORD_KEYS = {"start_us", "end_us", "text", "probability", "flags"}
_RECOVERY_KEYS = {"start_us", "end_us", "padding_us", "reason", "words_recovered", "outcome"}


class TranscriptInvalid(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems[:5]) + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else ""))
        self.problems = problems


# -- G8: producer identity -------------------------------------------------------------------------


def key_params(*, asr_audio_key: str, language: str | None, model_repo: str, model_revision: str, compute_type: str,
               config: AsrConfig) -> dict[str, Any]:
    """Every input the stage reads that can change the transcript. Deliberately absent: the WAV bytes, the
    device, library versions, the job and the attempt (they are recorded in ``producer``, not in the key)."""
    return {
        "schema": KEY_PARAMS_SCHEMA, "transcript_schema": SCHEMA,
        "asr_audio_key": asr_audio_key,
        "language": language.strip().lower() if language else None,
        "model": {"repo": model_repo, "revision": model_revision}, "compute_type": compute_type,
        "config": config.identity(),
    }


def transcript_producer_key(*, source_sha256: str, asr_audio_key: str, language: str | None, model_repo: str,
                            model_revision: str, compute_type: str, config: AsrConfig) -> str:
    return producer_key(ARTIFACT_CLASS, [source_sha256], key_params(
        asr_audio_key=asr_audio_key, language=language, model_repo=model_repo, model_revision=model_revision,
        compute_type=compute_type, config=config))


def build_producer(**fields: Any) -> dict[str, Any]:
    """The ``artifacts.producer`` JSON of a TRANSCRIPT; refuses a record that lacks an identity field."""
    missing = [f for f in REQUIRED_PRODUCER_FIELDS if fields.get(f) is None and f != "language_requested"]
    if missing or "language_requested" not in fields:
        raise ValueError(f"producer identity incomplete: {', '.join(missing or ['language_requested'])}")
    for part in ("model", "versions"):
        if not isinstance(fields[part], dict) or not fields[part]:
            raise ValueError(f"producer.{part} must be a non-empty object")
    model = fields["model"]
    if not (model.get("repo") and model.get("revision")):
        raise ValueError("producer.model needs the pinned repo and revision")
    return dict(fields)


# -- document --------------------------------------------------------------------------------------


def _segment_dict(seg: Segment) -> dict[str, Any]:
    return {"id": seg.id, "start_us": seg.start_us, "end_us": seg.end_us, "text": seg.text,
            "avg_logprob": seg.avg_logprob, "no_speech_prob": seg.no_speech_prob,
            "compression_ratio": seg.compression_ratio, "flags": list(seg.flags),
            "words": [{"start_us": w.start_us, "end_us": w.end_us, "text": w.text, "probability": w.probability,
                       "flags": list(w.flags)} for w in seg.words]}


def _attempt_dict(attempt: RecoveryAttempt) -> dict[str, Any]:
    """One G12 attempt as the document records it: what was tried and what came of it, never how long it took."""
    return {"start_us": attempt.start_us, "end_us": attempt.end_us, "padding_us": attempt.padding_us,
            "reason": attempt.reason, "words_recovered": attempt.words_recovered, "outcome": attempt.outcome}


def build_document(*, language: DetectedLanguage, duration_us: int, segments: tuple[Segment, ...],
                   speech: list[Interval], ratio_before: float, ratio_after: float, speech_us: int,
                   budget_exhausted: bool, attempts: list[RecoveryAttempt], warnings: list[CoverageWarning],
                   sanitisation: SanitiseReport) -> dict[str, Any]:
    doc = {
        "schema": SCHEMA, "time_domain": "SOURCE", "language": language.code,
        "language_probability": language.probability, "language_source": language.source, "duration_us": duration_us,
        "segments": [_segment_dict(s) for s in segments],
        "speech_intervals_us": [[i.start_us, i.end_us] for i in speech],
        "coverage": {"speech_us": speech_us, "ratio_before": round(ratio_before, 6),
                     "ratio_after": round(ratio_after, 6), "budget_exhausted": budget_exhausted},
        "recovery": [_attempt_dict(a) for a in attempts],
        "warnings": [asdict(w) for w in warnings],
        "sanitisation": asdict(sanitisation),
    }
    validate_document(doc)
    return doc


def dumps(doc: dict[str, Any]) -> bytes:
    """Canonical bytes: sorted keys, no NaN, UTF-8 text kept readable."""
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def media_summary(doc: dict[str, Any]) -> dict[str, Any]:
    """The small summary stored in ``artifacts.media_info``."""
    words = sum(len(s["words"]) for s in doc["segments"])
    return {"schema": doc["schema"], "language": doc["language"], "segments": len(doc["segments"]), "words": words,
            "warnings": len(doc["warnings"]), "recovery_attempts": len(doc["recovery"])}


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_prob(v: Any) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v))


def validate_document(doc: Any, *, duration_us: int | None = None) -> None:
    """Raise TranscriptInvalid unless ``doc`` is a well-formed schema-1 transcript."""
    problems: list[str] = []
    if not isinstance(doc, dict):
        raise TranscriptInvalid(["the transcript is not an object"])
    extra = set(doc) - _DOC_KEYS
    missing = _DOC_KEYS - set(doc)
    if extra or missing:
        raise TranscriptInvalid([f"unexpected keys {sorted(extra)}" if extra else f"missing keys {sorted(missing)}"])
    if doc["schema"] != SCHEMA:
        problems.append(f"unsupported schema {doc['schema']!r}")
    if doc["time_domain"] != "SOURCE":
        problems.append("time_domain must be SOURCE")
    if not (isinstance(doc["language"], str) and doc["language"].strip()):
        problems.append("language is empty")
    if doc["language_source"] not in LANGUAGE_SOURCES:
        problems.append("language_source is not DETECTED or CONFIGURED")
    lp = doc["language_probability"]
    if not (isinstance(lp, (int, float)) and not isinstance(lp, bool) and 0.0 <= lp <= 1.0):
        problems.append("language_probability is not within 0..1")
    total = doc["duration_us"]
    if not _is_int(total) or total <= 0:
        problems.append("duration_us is not a positive integer")
        total = None
    elif duration_us is not None and total != duration_us:
        problems.append("duration_us differs from the audio")
    last_seg_start, last_word_start = 0, 0
    if not isinstance(doc["segments"], list):
        problems.append("segments is not a list")
        doc = {**doc, "segments": []}
    for index, seg in enumerate(doc["segments"]):
        where = f"segment {index}"
        if not isinstance(seg, dict) or set(seg) != _SEGMENT_KEYS:
            problems.append(f"{where}: wrong keys")
            continue
        if seg["id"] != index:
            problems.append(f"{where}: id is not sequential")
        s, e = seg["start_us"], seg["end_us"]
        if not (_is_int(s) and _is_int(e) and 0 <= s <= e) or (total is not None and e > total):
            problems.append(f"{where}: bad bounds")
            continue
        if s < last_seg_start:
            problems.append(f"{where}: starts before the previous segment")
        last_seg_start = s
        if not isinstance(seg["text"], str) or not _is_prob(seg["avg_logprob"]) or not _is_prob(seg["no_speech_prob"]) \
                or not _is_prob(seg["compression_ratio"]):
            problems.append(f"{where}: bad text or scores")
        if not isinstance(seg["flags"], list) or not set(seg["flags"]) <= SEGMENT_FLAGS:
            problems.append(f"{where}: unknown flag")
        for w_index, w in enumerate(seg["words"]):
            wh = f"{where} word {w_index}"
            if not isinstance(w, dict) or set(w) != _WORD_KEYS:
                problems.append(f"{wh}: wrong keys")
                continue
            ws, we = w["start_us"], w["end_us"]
            if not (_is_int(ws) and _is_int(we) and 0 <= ws <= we):
                problems.append(f"{wh}: bad bounds")
                continue
            if ws < last_word_start:
                problems.append(f"{wh}: start decreases")
            last_word_start = ws
            if not (s <= ws and we <= e):
                problems.append(f"{wh}: outside its segment")
            if not (isinstance(w["text"], str) and w["text"].strip()) or not _is_prob(w["probability"]):
                problems.append(f"{wh}: bad text or probability")
            if not isinstance(w["flags"], list) or not set(w["flags"]) <= WORD_FLAGS:
                problems.append(f"{wh}: unknown flag")
    for pair in doc["speech_intervals_us"] if isinstance(doc["speech_intervals_us"], list) else [None]:
        if not (isinstance(pair, list) and len(pair) == 2 and all(_is_int(x) for x in pair) and 0 <= pair[0] <= pair[1]):
            problems.append("speech_intervals_us holds a bad interval")
            break
    cov = doc["coverage"]
    if not isinstance(cov, dict) or set(cov) != {"speech_us", "ratio_before", "ratio_after", "budget_exhausted"}:
        problems.append("coverage has the wrong keys")
    for rec in doc["recovery"] if isinstance(doc["recovery"], list) else [None]:
        if not (isinstance(rec, dict) and set(rec) == _RECOVERY_KEYS and rec["reason"] in REASONS
                and rec["outcome"] in OUTCOMES and _is_int(rec["start_us"]) and _is_int(rec["end_us"])):
            problems.append("recovery holds a bad attempt")
            break
    for warn in doc["warnings"] if isinstance(doc["warnings"], list) else [None]:
        if not (isinstance(warn, dict) and set(warn) == {"code", "start_us", "end_us"}
                and warn["code"] == UNCOVERED_VAD_SPAN and _is_int(warn["start_us"]) and _is_int(warn["end_us"])
                and 0 <= warn["start_us"] <= warn["end_us"]):
            problems.append("warnings holds a bad warning")
            break
    if not isinstance(doc["sanitisation"], dict):
        problems.append("sanitisation is not an object")
    if problems:
        raise TranscriptInvalid(problems)
