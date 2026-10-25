"""Deterministic integer features and reason codes for one candidate window (S1.3; DECISIONS S1.3-DETERMINISM, S1.3-LANG,
S1.3-EXCLUSIONS, S1.3-SCENES, S1.3-A-REVIEW-TRUNCATION).

Every feature is an integer VALUE in ``0..1000`` (permille of its full effect). A window's score is the sum of its points
over the applicable features, ``points = sign(p) * (abs(p) // 1000)`` with ``p = weight * value``: truncation toward
zero for both signs, so a penalty (a negative weight) mirrors the bonus of the same size. That is NOT Python's
``p // 1000``, which floors a negative product. Nothing here uses floating point, randomness, ``hash()`` or the
iteration order of a set. The score orders candidates; it is NOT a probability that a clip performs well.

Structural features work for every language: pauses, duration, pace, dead air, opening density, a number in the opening,
topic structure, cohesion, distinctive terms (document-derived rarity), ASR reliability, hallucinated words, scene
alignment, intro/outro zones and ASR loops. The lexical features (hook question / direct address / contrast, filler and
anaphora openings, dangling start and end, closure, call to action) need a lexicon for the transcript's language and are
simply absent without one (``Scorer.lexicon == "none"``). A topic feature is absent when the transcript has no topic
structure, the scene feature when there is no scene input or too many cuts (``Scorer.scenes``).

``reasons`` lists EVERY feature that moved the score (non-zero points) as ``(CODE, points)``, largest effect first, so
``score == sum(points of the reasons)``. ``features`` keeps the raw values, zero ones included.
"""

from __future__ import annotations

import bisect
import unicodedata
from dataclasses import dataclass

from factory.backend.selection.cohesion import TopicMap
from factory.backend.selection.config import SelectionConfig
from factory.backend.selection.transcript_view import TranscriptView, token_of
from factory.backend.selection.windows import Window

__all__ = ["DISTINCT_TERMS", "LEXICAL_FEATURES", "REASON_CODES", "SCENES_GATED", "SCENES_NONE", "SCENES_USED", "Scored",
           "Scorer"]

REASON_CODES: dict[str, str] = {
    "pause_start": "PAUSE_START", "pause_end": "PAUSE_END", "no_pause": "BOUNDARY_NO_PAUSE",
    "duration_fit": "DURATION_FIT", "pace": "PACE_FIT", "dead_air": "DEAD_AIR", "opening_density": "OPENING_DENSITY",
    "hook_question": "HOOK_QUESTION", "hook_number": "HOOK_NUMBER", "hook_direct": "HOOK_DIRECT_ADDRESS",
    "hook_contrast": "HOOK_CONTRAST", "filler_opening": "FILLER_OPENING", "anaphora_opening": "ANAPHORA_OPENING",
    "dangling_start": "DANGLING_START", "dangling_end": "DANGLING_END", "closure": "CLOSURE_CUE",
    "topic_boundary": "TOPIC_BOUNDARY", "cohesion": "COHESIVE", "distinctive": "DISTINCTIVE_TERMS",
    "low_asr": "LOW_ASR_CONFIDENCE", "hallucination": "HALLUCINATION_IN_WINDOW", "scene_alignment": "SCENE_ALIGNED",
    "intro_zone": "INTRO_ZONE", "outro_zone": "OUTRO_ZONE", "cta": "CTA_OR_SPONSOR", "repetition": "REPETITION",
}
LEXICAL_FEATURES = ("hook_question", "hook_direct", "hook_contrast", "filler_opening", "anaphora_opening",
                    "dangling_start", "dangling_end", "closure", "cta")
SCENES_NONE, SCENES_USED, SCENES_GATED = "none", "used", "gated"
DISTINCT_TERMS = 5          # the rarest distinct terms of a window that make up its distinctiveness
FULL = 1000

Phrases = tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Scored:
    window: Window
    score: int
    features: tuple[tuple[str, int], ...]      # (feature name, value 0..1000) in FEATURE_NAMES order
    reasons: tuple[tuple[str, int], ...]       # (reason code, non-zero points), largest |points| first, then by code


@dataclass(frozen=True)
class _Index:
    """One lexicon list as token phrases, looked up by their first and by their last token (lookups only, never iterated)."""

    by_first: dict[str, Phrases]
    by_last: dict[str, Phrases]


@dataclass(frozen=True)
class _Lex:
    interrogatives: _Index
    direct_address: _Index
    contrast: _Index
    filler_openers: _Index
    anaphora: _Index
    connectives: _Index
    dangling_end: _Index
    closure_phrases: _Index
    cta_phrases: _Index


def _index(entries: list[str]) -> _Index:
    """Lexicon entries as token tuples (the form ``token_of`` gives words), without empty tokens, in sorted order."""
    phrases = [p for p in sorted({tuple(token_of(part) for part in entry.split()) for entry in entries}) if p and all(p)]
    first: dict[str, list[tuple[str, ...]]] = {}
    last: dict[str, list[tuple[str, ...]]] = {}
    for phrase in phrases:
        first.setdefault(phrase[0], []).append(phrase)
        last.setdefault(phrase[-1], []).append(phrase)
    return _Index({k: tuple(v) for k, v in first.items()}, {k: tuple(v) for k, v in last.items()})


def _ramp(x: int, low: int, high: int) -> int:
    """0 at or below ``low``, 1000 at or above ``high``, linear in between."""
    if x <= low:
        return 0
    if x >= high:
        return FULL
    return FULL * (x - low) // (high - low)


def _clamp(x: int) -> int:
    return 0 if x < 0 else FULL if x > FULL else x


def _graded(offset: int, horizon: int) -> int:
    """1000 for a cue at offset 0, falling linearly to 0 at ``horizon`` tokens."""
    return FULL * (horizon - offset) // horizon


def _points(weight: int, value: int) -> int:
    """``sign(p) * (abs(p) // 1000)`` for ``p = weight * value``: truncation toward zero, never Python's floor."""
    product = weight * value
    return product // FULL if product >= 0 else -(-product // FULL)


def _first_at(tokens: tuple[str, ...], first: int, end: int, index: _Index, horizon: int) -> int | None:
    """The smallest offset below ``horizon`` at which a phrase starts, the phrase lying wholly inside ``[first, end)``."""
    for offset in range(min(horizon, end - first)):
        at = first + offset
        for phrase in index.by_first.get(tokens[at], ()):
            if at + len(phrase) <= end and tokens[at:at + len(phrase)] == phrase:
                return offset
    return None


def _last_before_end(tokens: tuple[str, ...], first: int, end: int, index: _Index, horizon: int) -> int | None:
    """The smallest number of tokens below ``horizon`` that follow a phrase lying wholly inside ``[first, end)``."""
    for after in range(min(horizon, end - first)):
        stop = end - after
        for phrase in index.by_last.get(tokens[stop - 1], ()):
            if stop - len(phrase) >= first and tokens[stop - len(phrase):stop] == phrase:
                return after
    return None


class Scorer:
    """Precomputes the per-transcript prefix sums once, then scores any number of windows in time proportional to their
    length."""

    def __init__(self, view: TranscriptView, cfg: SelectionConfig, topic: TopicMap) -> None:
        self.view, self.cfg, self.topic = view, cfg, topic
        words = view.words
        self.tokens = tuple(w.token for w in words)
        self.starts = [w.start_us for w in words]
        self.is_number = [bool(t) and unicodedata.category(t[0]) == "Nd" for t in self.tokens]
        self.bits = [topic.rarity_bits(t) for t in self.tokens]

        low_ppm = cfg.asr.low_word_permille * 1000
        dead_us = cfg.pace.dead_air_gap_ms * 1000
        repeated = self._repeated()
        self.low_prefix, self.halluc_prefix, self.dead_prefix, self.rep_prefix = [0], [0], [0], [0]
        for i, w in enumerate(words):
            self.low_prefix.append(self.low_prefix[-1] + (1 if w.prob_ppm < low_ppm else 0))
            self.halluc_prefix.append(self.halluc_prefix[-1] + (1 if view.halluc[w.seg] else 0))
            self.dead_prefix.append(self.dead_prefix[-1] + (view.gaps[i] if i >= 1 and view.gaps[i] >= dead_us else 0))
            self.rep_prefix.append(self.rep_prefix[-1] + repeated[i])

        lex = cfg.lexicon.get(view.language)
        self.lexicon = view.language if lex is not None else "none"
        self.lex = None if lex is None else _Lex(
            interrogatives=_index(lex.interrogatives), direct_address=_index(lex.direct_address),
            contrast=_index(lex.contrast), filler_openers=_index(lex.filler_openers),
            anaphora=_index(lex.anaphora), connectives=_index(lex.connectives),
            dangling_end=_index(lex.dangling_end), closure_phrases=_index(lex.closure_phrases),
            cta_phrases=_index(lex.cta_phrases))

        if not view.scenes_us:
            self.scenes = SCENES_NONE
        elif len(view.scenes_us) * 60_000_000 > cfg.scenes.max_cuts_per_min * view.duration_us:
            self.scenes = SCENES_GATED
        else:
            self.scenes = SCENES_USED

    def _repeated(self) -> list[int]:
        """1 for every word that ends an n-gram which already ended within the last ``window_words`` words (an ASR loop)."""
        rep = self.cfg.repetition
        flags = [0] * len(self.tokens)
        last: dict[tuple[str, ...], int] = {}
        for i in range(rep.ngram - 1, len(self.tokens)):
            gram = self.tokens[i - rep.ngram + 1:i + 1]
            if not all(gram):
                continue
            seen = last.get(gram)
            if seen is not None and i - seen <= rep.window_words:
                flags[i] = 1
            last[gram] = i
        return flags

    def score(self, w: Window) -> Scored:
        """The features of window ``w`` and the score they add up to."""
        c = self.cfg
        values: tuple[tuple[str, int | None], ...] = (
            ("pause_start", self._pause(w.first)),
            ("pause_end", self._pause(w.end)),
            ("no_pause", self._no_pause(w)),
            ("duration_fit", self._duration_fit(w)),
            ("pace", self._pace(w)),
            ("dead_air", self._dead_air(w)),
            ("opening_density", self._opening_density(w)),
            ("hook_question", self._cue(w, "interrogatives")),
            ("hook_number", self._hook_number(w)),
            ("hook_direct", self._cue(w, "direct_address")),
            ("hook_contrast", self._cue(w, "contrast")),
            ("filler_opening", self._filler_opening(w)),
            ("anaphora_opening", self._anaphora_opening(w)),
            ("dangling_start", self._dangling_start(w)),
            ("dangling_end", self._dangling_end(w)),
            ("closure", self._closure(w)),
            ("topic_boundary", self._topic_boundary(w)),
            ("cohesion", self._cohesion(w)),
            ("distinctive", self._distinctive(w)),
            ("low_asr", self._low_asr(w)),
            ("hallucination", self._hallucination(w)),
            ("scene_alignment", self._scene_alignment(w)),
            ("intro_zone", self._zone(w, 0, c.zones.intro_ms * 1000)),
            ("outro_zone", self._zone(w, self.view.duration_us - c.zones.outro_ms * 1000, self.view.duration_us)),
            ("cta", self._cta(w)),
            ("repetition", self._repetition(w)),
        )
        features = tuple((name, value) for name, value in values if value is not None)
        reasons = [(REASON_CODES[name], _points(getattr(c.weights, name), value)) for name, value in features]
        kept = sorted(((code, points) for code, points in reasons if points), key=lambda r: (-abs(r[1]), r[0]))
        return Scored(w, sum(points for _code, points in kept), features, tuple(kept))

    # ---- structural features -------------------------------------------------------------------------------------

    def _pause(self, boundary: int) -> int:
        return _ramp(self.view.gaps[boundary], 0, self.cfg.lattice.strong_pause_ms * 1000)

    def _cut(self, boundary: int) -> int:
        """1000 when the boundary cuts continuous speech; the media edges cut nothing."""
        if boundary <= 0 or boundary >= len(self.view.words):
            return 0
        return FULL - _ramp(self.view.gaps[boundary], 0, self.cfg.lattice.soft_pause_ms * 1000)

    def _no_pause(self, w: Window) -> int:
        return (self._cut(w.first) + self._cut(w.end)) // 2

    def _duration_fit(self, w: Window) -> int:
        d, c = w.end_us - w.start_us, self.cfg.duration
        if d < c.ideal_min_ms * 1000:
            return _ramp(d, c.min_ms * 1000, c.ideal_min_ms * 1000)
        if d > c.ideal_max_ms * 1000:
            return FULL - _ramp(d, c.ideal_max_ms * 1000, c.max_ms * 1000)
        return FULL

    def _span(self, w: Window) -> int:
        """The spoken span of the window: first word start to last word end (at least 1 microsecond)."""
        return max(1, self.view.words[w.end - 1].end_us - self.view.words[w.first].start_us)

    def _pace(self, w: Window) -> int:
        mwps = (w.end - w.first) * 1_000_000_000 // self._span(w)
        low, high = self.cfg.pace.min_mwps, self.cfg.pace.max_mwps
        if mwps < low:
            return FULL * mwps // low
        if mwps <= high:
            return FULL
        return max(0, FULL - FULL * (mwps - high) // high)

    def _dead_air(self, w: Window) -> int:
        dead = self.dead_prefix[w.end] - self.dead_prefix[w.first + 1]
        share = FULL * dead // self._span(w)
        return _ramp(share, self.cfg.pace.dead_air_free_permille, self.cfg.pace.dead_air_full_permille)

    def _opening_density(self, w: Window) -> int:
        opening = max(1, min(self.cfg.hook.opening_ms * 1000, self._span(w)))
        stop = bisect.bisect_left(self.starts, self.view.words[w.first].start_us + opening, w.first, w.end)
        mwps = max(1, stop - w.first) * 1_000_000_000 // opening
        return _clamp(FULL * mwps // self.cfg.hook.min_density_mwps)

    def _hook_number(self, w: Window) -> int:
        horizon = self.cfg.hook.cue_tokens
        for offset in range(min(horizon, w.end - w.first)):
            if self.is_number[w.first + offset]:
                return _graded(offset, horizon)
        return 0

    def _topic_boundary(self, w: Window) -> int | None:
        if not self.topic.peaks:
            return None
        return (self._topic_edge(w.first) + self._topic_edge(w.end)) // 2

    def _topic_edge(self, boundary: int) -> int:
        """1000 for a boundary at a topic peak, falling to 0 ``topic_snap_ms`` away."""
        words = self.view.words
        time_us = words[boundary].start_us if boundary < len(words) else self.view.duration_us
        distance = self.topic.peak_distance_us(time_us)
        return 0 if distance is None else FULL - _ramp(distance, 0, self.cfg.cohesion.topic_snap_ms * 1000)

    def _cohesion(self, w: Window) -> int | None:
        if not self.topic.sim:
            return None
        inner = self.topic.inner_cohesion(w.first, w.end)
        return 0 if inner is None else _clamp(FULL * inner // self.cfg.cohesion.cohesion_full_permille)

    def _distinctive(self, w: Window) -> int:
        seen: dict[str, int] = {}
        for i in range(w.first, w.end):
            seen[self.tokens[i]] = self.bits[i]
        rarity = self.cfg.rarity
        need = rarity.full_bits - rarity.ok_bits
        top = sorted(seen.values(), reverse=True)[:DISTINCT_TERMS]
        return FULL * sum(min(max(bits - rarity.ok_bits, 0), need) for bits in top) // (DISTINCT_TERMS * need)

    def _low_asr(self, w: Window) -> int:
        count = w.end - w.first
        mean = (self.view.prob_prefix[w.end] - self.view.prob_prefix[w.first]) // count // 1000
        low_share = FULL * (self.low_prefix[w.end] - self.low_prefix[w.first]) // count
        c = self.cfg.asr
        return max(_ramp(c.ok_permille - mean, 0, c.span_permille),
                   _ramp(low_share, c.low_share_free_permille, c.low_share_full_permille))

    def _hallucination(self, w: Window) -> int:
        share = FULL * (self.halluc_prefix[w.end] - self.halluc_prefix[w.first]) // (w.end - w.first)
        return _clamp(FULL * share // self.cfg.asr.hallucination_full_permille)

    def _scene_alignment(self, w: Window) -> int | None:
        if self.scenes != SCENES_USED:
            return None
        return (self._scene_edge(w.start_us) + self._scene_edge(w.end_us)) // 2

    def _scene_edge(self, time_us: int) -> int:
        cuts = self.view.scenes_us
        k = bisect.bisect_left(cuts, time_us)
        distance = min(abs(cuts[j] - time_us) for j in (k - 1, k) if 0 <= j < len(cuts))
        tolerance = self.cfg.scenes.tolerance_ms * 1000
        if tolerance == 0:
            return FULL if distance == 0 else 0
        return FULL - _ramp(distance, 0, tolerance)

    def _zone(self, w: Window, zone_start: int, zone_end: int) -> int:
        """The share of the window (padding included) that lies inside the zone ``[zone_start, zone_end)``."""
        overlap = max(0, min(w.end_us, zone_end) - max(w.start_us, zone_start))
        return FULL * overlap // (w.end_us - w.start_us)

    def _repetition(self, w: Window) -> int:
        share = FULL * (self.rep_prefix[w.end] - self.rep_prefix[w.first]) // (w.end - w.first)
        return _ramp(share, self.cfg.repetition.free_permille, self.cfg.repetition.full_permille)

    # ---- lexical features (absent without a lexicon) ---------------------------------------------------------------

    def _cue(self, w: Window, kind: str) -> int | None:
        if self.lex is None:
            return None
        horizon = self.cfg.hook.cue_tokens
        offset = _first_at(self.tokens, w.first, w.end, getattr(self.lex, kind), horizon)
        return 0 if offset is None else _graded(offset, horizon)

    def _filler_opening(self, w: Window) -> int | None:
        if self.lex is None:
            return None
        horizon = self.cfg.hook.filler_tokens
        offset = _first_at(self.tokens, w.first, w.end, self.lex.filler_openers, horizon)
        return 0 if offset is None else _graded(offset, horizon)

    def _anaphora_opening(self, w: Window) -> int | None:
        if self.lex is None:
            return None
        return FULL if _first_at(self.tokens, w.first, w.end, self.lex.anaphora, 1) is not None else 0

    def _dangling_start(self, w: Window) -> int | None:
        """A connective opens the clip mid-thought; a filler opening is already penalised and is not counted twice."""
        if self.lex is None:
            return None
        if _first_at(self.tokens, w.first, w.end, self.lex.filler_openers, 1) is not None:
            return 0
        return FULL if _first_at(self.tokens, w.first, w.end, self.lex.connectives, 1) is not None else 0

    def _dangling_end(self, w: Window) -> int | None:
        if self.lex is None:
            return None
        return FULL if _last_before_end(self.tokens, w.first, w.end, self.lex.dangling_end, 1) is not None else 0

    def _closure(self, w: Window) -> int | None:
        if self.lex is None:
            return None
        horizon = self.cfg.hook.end_tokens
        after = _last_before_end(self.tokens, w.first, w.end, self.lex.closure_phrases, horizon)
        return 0 if after is None else _graded(after, horizon)

    def _cta(self, w: Window) -> int | None:
        """A call-to-action phrase wholly inside the opening or the closing ``cta_zone_ms`` of the clip."""
        if self.lex is None:
            return None
        words, zone = self.view.words, self.cfg.hook.cta_zone_ms * 1000
        head = bisect.bisect_left(self.starts, words[w.first].start_us + zone, w.first, w.end)
        tail = bisect.bisect_left(self.starts, words[w.end - 1].end_us - zone, w.first, w.end)
        for lo, hi in ((w.first, max(head, w.first + 1)), (min(tail, w.end - 1), w.end)):
            if _first_at(self.tokens, lo, hi, self.lex.cta_phrases, hi - lo) is not None:
                return FULL
        return 0
