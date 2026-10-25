"""The validated, integer-only view of a TRANSCRIPT that the selection core works on (S1.3; DECISIONS S1.3-DETERMINISM,
S1.3-SCENES, S1.3-TEXT).

``view_of`` accepts a schema-1 TRANSCRIPT document (validated with ``asr.transcript.validate_document``), the sha256 of its
file, and an OPTIONAL scene list. Everything is converted once, here, into integers: times stay integer microseconds, the
ASR's floating word probabilities become integer parts per million, text gets one normal form (NFC + casefold) and the
gaps between words are precomputed. Transcript text is data: ``sanitize_label`` is the only way text leaves the core.

This module also re-implements, independently of ``pipeline.transcribe``, how the expected TRANSCRIPT producer key of a run
is formed (S1.3-KEYHELPER); a parity test pins it to what the real stage computes.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from factory.backend.asr.config import AsrConfig
from factory.backend.asr.coverage import UNCOVERED_VAD_SPAN
from factory.backend.asr.transcript import TranscriptInvalid, transcript_producer_key, validate_document
from factory.backend.asr.words import FLAG_HALLUCINATION
from factory.backend.pipeline.artifacts import producer_key
from factory.backend.selection.config import normalize_text

__all__ = ["ASR_AUDIO_PARAMS", "LABEL_MAX_CHARS", "TranscriptInvalid", "TranscriptView", "Word", "expected_transcript_key",
           "normalize_language", "sanitize_label", "token_of", "view_of"]

# Mirrors pipeline.prepare.ASR_PARAMS (the ASR_AUDIO identity); a parity test fails if the two ever diverge.
ASR_AUDIO_PARAMS: dict[str, Any] = {"sample_rate": 16000, "channels": 1, "codec": "pcm_s16le", "container": "wav",
                                    "aligned_to": "SOURCE_0"}
LABEL_MAX_CHARS = 200
PPM = 1_000_000
_SENTENCE_END = ".?!…"
_CLOSERS = "\"'’”»)]}"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_LANGUAGE = re.compile(r"^[a-z]{2,8}$")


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
    s = normalize_text(text).strip().replace("\u2019", "'").replace("\u02bc", "'")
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


def view_of(doc: Any, *, transcript_sha256: str, scenes_us: Sequence[int] = (),
            scenes_sha256: str | None = None) -> TranscriptView:
    """Validate ``doc`` (TranscriptInvalid) and convert it. ``scenes_us`` / ``scenes_sha256`` are optional: no scene input is
    ``()`` and ``None``; scene cuts without the sha256 that identifies them are refused, and cuts outside the media are
    dropped (the sha256 still identifies the input)."""
    validate_document(doc)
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


def expected_transcript_key(*, source_sha256: str, language: str | None, model_repo: str, model_revision: str,
                            compute_type: str, asr: AsrConfig) -> str:
    """The producer key the TRANSCRIPT of a run carries, recomputed from the run's pin (S1.3-KEYHELPER): select must find
    its input by this key, never by taking "the latest TRANSCRIPT"."""
    asr_audio_key = producer_key("ASR_AUDIO", [source_sha256], ASR_AUDIO_PARAMS)
    return transcript_producer_key(source_sha256=source_sha256, asr_audio_key=asr_audio_key, language=language,
                                   model_repo=model_repo, model_revision=model_revision, compute_type=compute_type,
                                   config=asr)
