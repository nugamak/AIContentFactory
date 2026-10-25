"""Test-only builders for the S1.3-A selection tests: a synthetic TRANSCRIPT document, views and configurations. Not part of
the package: production has no fake transcript (DECISIONS S1-DEFERRED-ACTIVATION)."""

from __future__ import annotations

import copy
import hashlib
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from factory.backend.selection.boundaries import boundary_kind, end_us, start_us
from factory.backend.selection.config import ALGO_VERSION, RANK_VERSION, SelectionConfig, selection_config
from factory.backend.selection.pool import pool_candidate_id, pool_identity
from factory.backend.selection.transcript_view import TranscriptView, view_of
from factory.backend.selection.windows import Window

ROOT = Path(__file__).resolve().parent.parent
CONFIGS = ROOT / "configs"
S = 1_000_000
T_SHA = hashlib.sha256(b"a transcript").hexdigest()
SCENES_SHA = hashlib.sha256(b"a scene list").hexdigest()
HALLUCINATION = "HALLUCINATION_SUSPECT"


def config() -> SelectionConfig:
    return selection_config(CONFIGS)


def config_with(**edits: dict[str, Any]) -> SelectionConfig:
    """The real configuration with some values replaced, e.g. ``config_with(duration={"min_ms": 5000})``; a ``lexicon``
    edit adds or replaces whole languages."""
    payload = copy.deepcopy(config().payload())
    for section, values in edits.items():
        payload[section] = {**payload[section], **values}
    return SelectionConfig.from_data(payload)


def doc_from_words(words: Sequence[tuple[int, int, str, float]], *, duration_us: int, language: str = "en",
                   seg_words: int = 20, seg_flags: dict[int, list[str]] | None = None,
                   warnings: Sequence[tuple[int, int]] = (), speech: Sequence[tuple[int, int]] | None = None
                   ) -> dict[str, Any]:
    """A valid schema-1 TRANSCRIPT document holding exactly these ``(start_us, end_us, text, probability)`` words."""
    segments: list[dict[str, Any]] = []
    for index, first in enumerate(range(0, len(words), seg_words)):
        chunk = words[first:first + seg_words]
        segments.append({
            "id": index, "start_us": chunk[0][0], "end_us": max(w[1] for w in chunk),
            "text": " ".join(w[2] for w in chunk), "avg_logprob": -0.1, "no_speech_prob": 0.01,
            "compression_ratio": 1.2, "flags": list((seg_flags or {}).get(index, [])),
            "words": [{"start_us": s, "end_us": e, "text": t, "probability": p, "flags": []} for s, e, t, p in chunk]})
    if speech is None:
        merged: list[list[int]] = []
        for s, e, _t, _p in words:
            if merged and s - merged[-1][1] < 500_000:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        speech = [(a, b) for a, b in merged]
    return {
        "schema": 1, "time_domain": "SOURCE", "language": language, "language_probability": 0.99,
        "language_source": "DETECTED", "duration_us": duration_us, "segments": segments,
        "speech_intervals_us": [[a, b] for a, b in speech],
        "coverage": {"speech_us": sum(b - a for a, b in speech), "ratio_before": 0.95, "ratio_after": 0.97,
                     "budget_exhausted": False},
        "recovery": [],
        "warnings": [{"code": "UNCOVERED_VAD_SPAN", "start_us": a, "end_us": b} for a, b in warnings],
        "sanitisation": {}}


def build_doc(parts: Sequence[tuple[Any, ...]], *, language: str = "en", word_ms: int = 300, prob: float = 0.95,
              tail_s: float = 1.0, duration_s: float | None = None, **kw: Any) -> dict[str, Any]:
    """A document from ``(pause_seconds_before, "some words")`` utterances (an optional third item overrides the word
    probability). Words are contiguous inside an utterance and ``word_ms`` long."""
    t = 0
    words: list[tuple[int, int, str, float]] = []
    for part in parts:
        t += round(part[0] * S)
        p = part[2] if len(part) > 2 else prob
        for text in part[1].split():
            words.append((t, t + word_ms * 1000, text, p))
            t += word_ms * 1000
    duration = round(duration_s * S) if duration_s is not None else t + round(tail_s * S)
    return doc_from_words(words, duration_us=duration, language=language, **kw)


def make_view(doc: dict[str, Any], *, scenes: Sequence[int] = (), scenes_sha: str | None = None,
              transcript_sha: str = T_SHA) -> TranscriptView:
    return view_of(doc, transcript_sha256=transcript_sha, scenes_us=scenes, scenes_sha256=scenes_sha)


COMMON = ("the", "and", "of", "to", "in", "is", "it", "we", "so", "you", "that", "this", "with", "for", "are", "can")
TOPIC_NAMES = ("orbit", "engine", "garden", "market", "violin", "harbor", "signal", "pastry")


def long_doc(seed: int = 7, minutes: int = 12, topics: int = 6, *, language: str = "en") -> dict[str, Any]:
    """A reproducible synthetic talk of ``minutes`` minutes: topics of 40-120 s, utterances of 6-25 words, pauses of
    0.15-1.8 s and now and then a long one. Uses integer ``random`` calls only, so every platform builds the same document."""
    rng = random.Random(seed)
    vocab = [[f"{TOPIC_NAMES[k % len(TOPIC_NAMES)]}{j}" for j in range(30)] for k in range(topics)]
    parts: list[tuple[Any, ...]] = []
    elapsed_ms, topic, topic_until_ms = 0, 0, rng.randrange(40_000, 120_000)
    while elapsed_ms < minutes * 60_000:
        if elapsed_ms >= topic_until_ms:
            topic = (topic + 1 + rng.randrange(topics - 1)) % topics if topics > 1 else 0
            topic_until_ms = elapsed_ms + rng.randrange(40_000, 120_000)
        n = rng.randrange(6, 26)
        words = [rng.choice(vocab[topic]) if rng.randrange(10) < 6 else rng.choice(COMMON) for _ in range(n)]
        pause_ms = rng.randrange(150, 1800) if rng.randrange(8) else rng.randrange(2000, 3500)
        parts.append((pause_ms / 1000, " ".join(words), 0.9 + rng.randrange(0, 90) / 1000))
        elapsed_ms += pause_ms + n * 300
    return build_doc(parts, word_ms=300, language=language)


def timed_doc(texts: Sequence[str], gaps_ms: Sequence[int] = (), *, first_ms: int = 1000, word_ms: int = 300,
              tail_ms: int = 1000, prob: float | Sequence[float] = 0.95, language: str = "en", **kw: Any) -> dict[str, Any]:
    """One word per entry of ``texts``; ``gaps_ms[i]`` is the silence between word i and word i + 1 (none by default) and
    ``prob`` is one probability for every word or one per word."""
    t = first_ms * 1000
    words: list[tuple[int, int, str, float]] = []
    for i, text in enumerate(texts):
        words.append((t, t + word_ms * 1000, text, prob if isinstance(prob, float) else prob[i]))
        t += word_ms * 1000 + (gaps_ms[i] * 1000 if i < len(gaps_ms) else 0)
    return doc_from_words(words, duration_us=t + tail_ms * 1000, language=language, **kw)


def window_of(view: TranscriptView, cfg: SelectionConfig, first: int = 0, end: int | None = None) -> Window:
    """The window over words ``[first, end)`` padded like the lattice pads it (no validity checks)."""
    end = len(view.words) if end is None else end
    return Window(first, end, start_us(view, cfg, first), end_us(view, cfg, end), boundary_kind(view, cfg, first),
                  boundary_kind(view, cfg, end))


CONFIG_SHA = hashlib.sha256(b"a selection configuration").hexdigest()


def synthetic_pool(spans: Sequence[tuple[int, int, int]], *, proximity_ms: int = 90_000, penalty: int = 150,
                   overlap: int = 250, duration_us: int = 3_600_000_000) -> dict[str, Any]:
    """A VALID pool of hand-made ``(start_us, end_us, score)`` candidates in canonical order (scores must be non-zero)."""
    identity = pool_identity(algo=ALGO_VERSION, rank_algo=RANK_VERSION, config_sha256=CONFIG_SHA, transcript_sha256=T_SHA,
                             scenes_sha256=None)
    ordered = sorted(spans, key=lambda s: (-s[2], s[0], s[1]))
    candidates = [{
        "id": pool_candidate_id(identity, start, end), "start_us": start, "end_us": end, "score": score,
        "features": {"pause_start": 1000}, "reasons": [{"code": "PAUSE_START", "points": score}],
        "first_word": 0, "last_word": 9, "boundary": {"start": "PAUSE", "end": "PAUSE"}, "label": "a clip",
    } for start, end, score in ordered]
    return {
        "schema": 1, "time_domain": "SOURCE", "algo": ALGO_VERSION, "config_sha256": CONFIG_SHA, "pool_identity": identity,
        "language": "en", "duration_us": duration_us,
        "inputs": {"transcript_sha256": T_SHA, "scenes_sha256": None},
        "rank_params": {"algo": RANK_VERSION, "overlap_permille": overlap, "proximity_ms": proximity_ms,
                        "proximity_penalty": penalty},
        "stats": {"words": 10, "boundaries": 2, "boundary_level": 1, "windows": len(candidates),
                  "excluded": {"DURATION_OUT_OF_BOUNDS": 0, "BOUNDARY_HALLUCINATED": 0, "UNCOVERED_SPEECH": 0,
                               "INVALID_TIMING": 0, "TOO_FEW_WORDS": 0, "ASR_BELOW_FLOOR": 0},
                  "pool_size": len(candidates), "lexicon": "en", "scenes": "none", "topic_boundaries": 0,
                  "sentence_end_permille": 0, "speech_permille": 500},
        "candidates": candidates,
    }
