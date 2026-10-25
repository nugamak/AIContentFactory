"""The integer-only view of a TRANSCRIPT that the selection core works on (S1.3; DECISIONS S1.3-DETERMINISM,
S1.3-SCENES, S1.3-TEXT, S1.3-A-REVIEW-STDLIB).

``view_of`` accepts a schema-1 TRANSCRIPT document, the sha256 of its file, and an OPTIONAL scene list. The full schema
validation of a TRANSCRIPT belongs to the S1.3-B adapter (``asr.transcript.validate_document``, before this call): the
core is stdlib-only and checks exactly the fields it consumes (``TranscriptViewInvalid``): the schema and time domain,
the media duration, the segment flags, every word's times, text and probability (times inside the media, starts never
decreasing), the VAD speech intervals and the UNCOVERED_VAD_SPAN warnings. Everything is converted once, here, into
integers: times stay integer microseconds, the ASR's floating word probabilities become integer parts per million, text
gets one normal form (NFC + casefold) and the gaps between words are precomputed. Transcript text is data:
``sanitize_label`` is the only way text leaves the core.

This module also re-implements, without importing ``asr`` or ``pipeline``, how the expected TRANSCRIPT producer key of a
run is formed (S1.3-KEYHELPER): the key by which select finds and validates its TRANSCRIPT artifact. It is NOT the pool's
content identity, which commits to the verified bytes of that artifact (S1.3-B-POOL-PRODUCER). Tests pin every mirrored
constant and the key to the real modules and to the real stage.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from factory.backend.selection.config import normalize_text

__all__ = ["ASR_AUDIO_PARAMS", "FLAG_HALLUCINATION", "LABEL_MAX_CHARS", "TIME_DOMAIN", "TRANSCRIPT_KEY_SCHEMA",
           "TRANSCRIPT_SCHEMA", "TranscriptView", "TranscriptViewInvalid", "UNCOVERED_VAD_SPAN", "Word",
           "expected_transcript_key", "normalize_language", "sanitize_label", "token_of", "view_of"]

# Mirrors of the ASR / pipeline values this module depends on; tests fail if any of them ever diverges.
TRANSCRIPT_SCHEMA = 1                            # asr.transcript.SCHEMA
TRANSCRIPT_KEY_SCHEMA = 1                        # asr.transcript.KEY_PARAMS_SCHEMA
TRANSCRIPT_CLASS = "TRANSCRIPT"                  # asr.transcript.ARTIFACT_CLASS
ASR_AUDIO_CLASS = "ASR_AUDIO"
ASR_AUDIO_PARAMS: dict[str, Any] = {"sample_rate": 16000, "channels": 1, "codec": "pcm_s16le", "container": "wav",
                                    "aligned_to": "SOURCE_0"}    # pipeline.prepare.ASR_PARAMS
FLAG_HALLUCINATION = "HALLUCINATION_SUSPECT"     # asr.words.FLAG_HALLUCINATION
UNCOVERED_VAD_SPAN = "UNCOVERED_VAD_SPAN"        # asr.coverage.UNCOVERED_VAD_SPAN
TIME_DOMAIN = "SOURCE"

LABEL_MAX_CHARS = 200
PPM = 1_000_000
_SENTENCE_END = ".?!…"
_CLOSERS = "\"'’”»)]}"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_LANGUAGE = re.compile(r"^[a-z]{2,8}$")


class TranscriptViewInvalid(ValueError):
    """A field the selection core consumes is missing or malformed (the document is never repaired)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        shown = "; ".join(problems[:6]) + (f" (+{len(problems) - 6} more)" if len(problems) > 6 else "")
        super().__init__(f"the TRANSCRIPT cannot be selected from: {shown}")


@dataclass(frozen=True)
class Word:
    start_us: int
    end_us: int
    text: str               # NFC, whitespace collapsed; the transcript's own spelling
    token: str              # NFC + casefold, edge punctuation removed: what lexicons and cohesion compare
    prob_ppm: int           # word probability in parts per million (unknown = 1_000_000)
    seg: int                # index of its segment


@dataclass(frozen=True)
class TranscriptView:
    transcript_sha256: str
    scenes_sha256: str | None
    language: str                              # lower-case primary language subtag, "und" when unusable
    duration_us: int
    words: tuple[Word, ...]
    halluc: tuple[bool, ...]                   # per segment: carries the hallucination flag (not cue_eligible)
    gaps: tuple[int, ...]                      # n + 1 entries: the silence at word boundary g (0 = media start, n = media end)
    bad_prefix: tuple[int, ...]                # n + 1 prefix counts of words that start before the previous word ends
    prob_prefix: tuple[int, ...]               # n + 1 prefix sums of the word probabilities (ppm)
    speech_us: tuple[tuple[int, int], ...]     # VAD speech intervals as recorded (diagnostics)
    uncovered_us: tuple[tuple[int, int], ...]  # UNCOVERED_VAD_SPAN warnings, sorted
    scenes_us: tuple[int, ...]                 # sorted scene cuts inside the media; empty when there is no scene input
    sentence_end_permille: int                 # informational only: share of words ending a sentence (S1.3-PUNCT)
    speech_permille: int                       # informational only: VAD speech share of the media


def normalize_language(code: str) -> str:
    primary = re.split(r"[-_]", code.strip().lower(), maxsplit=1)[0]
    return primary if _LANGUAGE.fullmatch(primary) else "und"


def _edge_punctuation(ch: str) -> bool:
    return unicodedata.category(ch)[0] in ("P", "S")


def token_of(text: str) -> str:
    """The comparable form of one word: normalised, typographic apostrophes folded to ``'``, with punctuation and symbols
    removed from both ends only."""
    s = normalize_text(text).strip().replace("’", "'").replace("ʼ", "'")
    start, end = 0, len(s)
    while start < end and _edge_punctuation(s[start]):
        start += 1
    while end > start and _edge_punctuation(s[end - 1]):
        end -= 1
    return s[start:end]


def sanitize_label(text: str, limit: int = LABEL_MAX_CHARS) -> str:
    """Transcript text leaves the core only through here (S1.3-TEXT): whitespace collapsed, every other control, format,
    surrogate, private-use or unassigned character removed, NFC, at most ``limit`` characters."""
    kept: list[str] = []
    for ch in unicodedata.normalize("NFC", text):
        if ch.isspace():
            kept.append(" ")
        elif not unicodedata.category(ch).startswith("C"):
            kept.append(ch)
    collapsed = " ".join("".join(kept).split())
    return unicodedata.normalize("NFC", collapsed[:limit].rstrip())


def _sentence_end(text: str) -> bool:
    stripped = text.rstrip(_CLOSERS)
    return bool(stripped) and stripped[-1] in _SENTENCE_END


def _union_length(intervals: Sequence[tuple[int, int]]) -> int:
    total, reach = 0, -1
    for start, end in sorted(intervals):
        start = max(start, reach)
        if end > start:
            total += end - start
            reach = end
    return total


def _hex64(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise ValueError(f"{name} must be a lower-case sha256 hex digest")
    return value


def _is_int(value: Any) -> bool:
    return type(value) is int


def _is_probability(value: Any) -> bool:
    """None (unknown) or a number in 0..1; a bool, a string or NaN is not a probability."""
    return value is None or (type(value) in (int, float) and 0 <= value <= 1)


def _is_interval(pair: Any) -> bool:
    return isinstance(pair, list) and len(pair) == 2 and _is_int(pair[0]) and _is_int(pair[1]) and 0 <= pair[0] <= pair[1]


def _check_consumed_fields(doc: Any) -> None:
    """Exactly the fields ``view_of`` reads, checked with the stdlib (the full schema is the S1.3-B adapter's job)."""
    if not isinstance(doc, dict):
        raise TranscriptViewInvalid(["the document is not an object"])
    problems: list[str] = []
    if not _is_int(doc.get("schema")) or doc.get("schema") != TRANSCRIPT_SCHEMA:
        problems.append(f"schema is not {TRANSCRIPT_SCHEMA}")
    if doc.get("time_domain") != TIME_DOMAIN:
        problems.append(f"time_domain is not {TIME_DOMAIN}")
    if not isinstance(doc.get("language"), str):
        problems.append("language is not a string")
    duration = doc.get("duration_us")
    if not (_is_int(duration) and duration > 0):
        problems.append("duration_us is not a positive integer")
        duration = None
    segments = doc.get("segments")
    if not isinstance(segments, list):
        problems.append("segments is not a list")
        segments = []
    last_start = 0
    for s_index, seg in enumerate(segments):
        where = f"segment {s_index}"
        if not (isinstance(seg, dict) and isinstance(seg.get("flags"), list) and isinstance(seg.get("words"), list)
                and all(isinstance(flag, str) for flag in seg["flags"])):
            problems.append(f"{where}: needs a list of string flags and a list of words")
            continue
        for w_index, w in enumerate(seg["words"]):
            wh = f"{where} word {w_index}"
            if not isinstance(w, dict):
                problems.append(f"{wh}: not an object")
                continue
            ws, we = w.get("start_us"), w.get("end_us")
            if not (_is_int(ws) and _is_int(we) and 0 <= ws <= we and (duration is None or we <= duration)):
                problems.append(f"{wh}: start_us / end_us are not integers with 0 <= start <= end <= duration_us")
                continue
            if ws < last_start:
                problems.append(f"{wh}: starts before the previous word starts")
            last_start = ws
            if not isinstance(w.get("text"), str):
                problems.append(f"{wh}: text is not a string")
            if "probability" not in w or not _is_probability(w["probability"]):
                problems.append(f"{wh}: probability is neither null nor a number in 0..1")
    speech = doc.get("speech_intervals_us")
    if not (isinstance(speech, list) and all(_is_interval(pair) for pair in speech)):
        problems.append("speech_intervals_us is not a list of [start, end] integer intervals")
    warnings = doc.get("warnings")
    if not isinstance(warnings, list):
        problems.append("warnings is not a list")
        warnings = []
    for index, warn in enumerate(warnings):
        if not (isinstance(warn, dict) and isinstance(warn.get("code"), str)):
            problems.append(f"warning {index}: needs a string code")
        elif warn["code"] == UNCOVERED_VAD_SPAN and not _is_interval([warn.get("start_us"), warn.get("end_us")]):
            problems.append(f"warning {index}: an {UNCOVERED_VAD_SPAN} needs integer bounds with 0 <= start <= end")
    if problems:
        raise TranscriptViewInvalid(problems)


def view_of(doc: Any, *, transcript_sha256: str, scenes_us: Sequence[int] = (),
            scenes_sha256: str | None = None) -> TranscriptView:
    """Check the consumed fields of ``doc`` (TranscriptViewInvalid) and convert it. ``scenes_us`` / ``scenes_sha256`` are
    optional: no scene input is ``()`` and ``None``; scene cuts without the sha256 that identifies them are refused, and
    cuts outside the media are dropped (the sha256 still identifies the input)."""
    _check_consumed_fields(doc)
    _hex64(transcript_sha256, "transcript_sha256")
    if scenes_sha256 is not None:
        _hex64(scenes_sha256, "scenes_sha256")
    cuts = list(scenes_us)
    if cuts and scenes_sha256 is None:
        raise ValueError("scene cuts need the sha256 that identifies them (scenes_sha256)")
    if any(isinstance(t, bool) or not isinstance(t, int) for t in cuts):
        raise ValueError("scene cuts must be integer microseconds")
    duration = doc["duration_us"]
    words: list[Word] = []
    halluc: list[bool] = []
    for index, seg in enumerate(doc["segments"]):
        halluc.append(FLAG_HALLUCINATION in seg["flags"])
        for w in seg["words"]:
            text = " ".join(unicodedata.normalize("NFC", w["text"]).split())
            probability = w["probability"]
            ppm = PPM if probability is None else min(PPM, max(0, round(probability * PPM)))
            words.append(Word(w["start_us"], w["end_us"], text, token_of(text), ppm, index))
    n = len(words)
    gaps = [0] * (n + 1)
    if n:
        gaps[0] = words[0].start_us
        for g in range(1, n):
            gaps[g] = max(0, words[g].start_us - words[g - 1].end_us)
        gaps[n] = max(0, duration - words[n - 1].end_us)
    else:
        gaps[0] = duration
    bad = [0] * (n + 1)
    prob = [0] * (n + 1)
    for i in range(n):
        bad[i + 1] = bad[i] + (1 if i > 0 and words[i].start_us < words[i - 1].end_us else 0)
        prob[i + 1] = prob[i] + words[i].prob_ppm
    speech = tuple((a, b) for a, b in doc["speech_intervals_us"])
    return TranscriptView(
        transcript_sha256=transcript_sha256, scenes_sha256=scenes_sha256,
        language=normalize_language(doc["language"]), duration_us=duration, words=tuple(words), halluc=tuple(halluc),
        gaps=tuple(gaps), bad_prefix=tuple(bad), prob_prefix=tuple(prob), speech_us=speech,
        uncovered_us=tuple(sorted((w["start_us"], w["end_us"]) for w in doc["warnings"]
                                  if w["code"] == UNCOVERED_VAD_SPAN)),
        scenes_us=tuple(sorted({t for t in cuts if 0 <= t <= duration})),
        sentence_end_permille=(1000 * sum(1 for w in words if _sentence_end(w.text)) // n) if n else 0,
        speech_permille=min(1000, 1000 * _union_length(speech) // duration))


def _producer_key(artifact_class: str, input_sha256s: list[str], params: dict[str, Any]) -> str:
    """The bytes ``pipeline.artifacts.producer_key`` hashes (no slot), re-implemented with the stdlib."""
    payload = {"class": artifact_class, "inputs": list(input_sha256s), "params": params, "slot": None}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def expected_transcript_key(*, source_sha256: str, language: str | None, model_repo: str, model_revision: str,
                            compute_type: str, asr_identity: dict[str, Any]) -> str:
    """The producer key the TRANSCRIPT of a run carries, recomputed from the run's pin (S1.3-KEYHELPER): select must find
    its input by this key, never by taking "the latest TRANSCRIPT". ``asr_identity`` is the run's ASR configuration
    identity as plain JSON data (``AsrConfig.identity()``, computed by the caller: the selection core never imports the
    ASR package)."""
    asr_audio_key = _producer_key(ASR_AUDIO_CLASS, [source_sha256], ASR_AUDIO_PARAMS)
    params = {
        "schema": TRANSCRIPT_KEY_SCHEMA, "transcript_schema": TRANSCRIPT_SCHEMA, "asr_audio_key": asr_audio_key,
        "language": language.strip().lower() if language else None,
        "model": {"repo": model_repo, "revision": model_revision}, "compute_type": compute_type,
        "config": asr_identity,
    }
    return _producer_key(TRANSCRIPT_CLASS, [source_sha256], params)
