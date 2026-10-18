"""G12: speech-coverage validation and bounded recovery (S1 plan §26 G12). Pure logic over the backend boundary.

After the main pass the recognised word intervals are compared with the acoustic speech intervals of the
bundled VAD. A speech region is suspicious when its recognised coverage is low, or when it has an
uncovered head, tail or internal gap of at least ``min_uncovered_us``. Each suspicious span gets at most
one independent re-transcription (fixed language, the main pass's thresholds, small boundary padding),
within an overall budget. Recovered words are merged by WORD timestamp (``_assemble``: into the original segment
whose time range holds them, else into ``RECOVERED`` segments), a recovered word that overlaps an
existing one is dropped, and the merge passes AR-1. Whatever stays uncovered is reported as an
``UNCOVERED_VAD_SPAN`` warning; no text is ever fabricated.

The clock and the cancellation check are injected, so tests need no real time.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from factory.backend.asr.backend import AsrBackend, AudioSamples
from factory.backend.asr.config import G12, Hallucination
from factory.backend.asr.types import (
    CoverageWarning,
    DecodeOptions,
    Interval,
    RecoveryAttempt,
    Segment,
    Word,
)
from factory.backend.asr.words import FLAG_RECOVERED, flag_hallucinations, sanitize_segments

LOW_COVERAGE = "LOW_COVERAGE"
UNCOVERED_HEAD = "UNCOVERED_HEAD"
UNCOVERED_TAIL = "UNCOVERED_TAIL"
INTERNAL_GAP = "INTERNAL_GAP"
REASONS = (LOW_COVERAGE, UNCOVERED_HEAD, UNCOVERED_TAIL, INTERNAL_GAP)
RECOVERED = "RECOVERED"
EMPTY = "EMPTY"
REJECTED_BY_THRESHOLDS = "REJECTED_BY_THRESHOLDS"
OUTCOMES = (RECOVERED, EMPTY, REJECTED_BY_THRESHOLDS)
UNCOVERED_VAD_SPAN = "UNCOVERED_VAD_SPAN"


@dataclass(frozen=True)
class CoverageParams:
    min_speech_us: int
    min_uncovered_us: int
    coverage_threshold: float
    padding_us: int
    max_attempts: int
    max_extra_wall_s: float

    @classmethod
    def from_config(cls, g12: G12) -> CoverageParams:
        return cls(g12.min_speech_ms * 1000, g12.min_uncovered_ms * 1000, g12.coverage_threshold,
                   g12.padding_ms * 1000, g12.max_attempts, g12.max_extra_wall_s)


@dataclass(frozen=True)
class Suspect:
    span: Interval
    reason: str
    speech: Interval


@dataclass
class RecoveryResult:
    segments: tuple[Segment, ...]
    attempts: list[RecoveryAttempt]
    warnings: list[CoverageWarning]
    ratio_before: float
    ratio_after: float
    speech_us: int
    budget_exhausted: bool


def all_words(segments: Sequence[Segment]) -> list[Word]:
    return [w for s in segments for w in s.words]


def _pieces(speech: Interval, words: Sequence[Word]) -> list[Interval]:
    """Merged parts of the words inside one speech interval (a zero-length word still marks its place)."""
    clipped: list[Interval] = []
    for w in words:
        start, end = max(w.start_us, speech.start_us), min(w.end_us, speech.end_us)
        if end > start or (w.start_us == w.end_us and speech.start_us <= w.start_us < speech.end_us):
            clipped.append(Interval(start, max(start, end)))
    clipped.sort(key=lambda i: (i.start_us, i.end_us))
    merged: list[Interval] = []
    for piece in clipped:
        if merged and piece.start_us <= merged[-1].end_us:
            merged[-1] = Interval(merged[-1].start_us, max(merged[-1].end_us, piece.end_us))
        else:
            merged.append(piece)
    return merged


def coverage_stats(speech: Sequence[Interval], words: Sequence[Word]) -> tuple[int, int, float]:
    """(speech_us, covered_us, ratio) over every speech interval."""
    total = sum(s.length_us for s in speech)
    covered = sum(p.length_us for s in speech for p in _pieces(s, words))
    return total, covered, (covered / total if total else 1.0)


def plan_recovery(speech: Sequence[Interval], words: Sequence[Word], params: CoverageParams) -> list[Suspect]:
    """Suspicious uncovered spans, in time order. Pure and deterministic."""
    suspects: list[Suspect] = []
    for region in sorted(speech, key=lambda i: (i.start_us, i.end_us)):
        if region.length_us < params.min_speech_us or region.length_us == 0:
            continue
        pieces = _pieces(region, words)
        covered = sum(p.length_us for p in pieces)
        if covered / region.length_us < params.coverage_threshold:
            if region.length_us >= params.min_uncovered_us:
                suspects.append(Suspect(region, LOW_COVERAGE, region))
            continue
        cursor, first = region.start_us, True
        for piece in pieces:
            if piece.start_us - cursor >= params.min_uncovered_us:
                suspects.append(Suspect(Interval(cursor, piece.start_us), UNCOVERED_HEAD if first else INTERNAL_GAP,
                                        region))
            cursor, first = max(cursor, piece.end_us), False
        if pieces and region.end_us - cursor >= params.min_uncovered_us:
            suspects.append(Suspect(Interval(cursor, region.end_us), UNCOVERED_TAIL, region))
    return suspects


def _overlaps_any(word: Word, taken: Sequence[Word]) -> bool:
    mine = Interval(word.start_us, word.end_us)
    for other in taken:
        if mine.overlaps(Interval(other.start_us, other.end_us)):
            return True
        if (word.start_us, word.end_us) == (other.start_us, other.end_us):
            return True                                    # identical zero-length duplicates
        if word.start_us == word.end_us and other.start_us < word.start_us < other.end_us:
            return True
    return False


Accepted = tuple[Segment, Word]       # (the backend segment a recovered word came from, the word itself)


def _merge_span(res_segments: Sequence[Segment], padded: Interval, taken: list[Word]) -> list[Accepted]:
    """The recovered words that lie inside the padded span and overlap nothing already there, each flagged
    ``RECOVERED`` and paired with the backend segment it came from. Placement is ``_assemble``'s job."""
    accepted: list[Accepted] = []
    for seg in res_segments:
        for w in seg.words:
            text = w.text.strip()
            if not text or w.start_us < padded.start_us or w.start_us >= padded.end_us:
                continue
            candidate = replace(w, text=text, flags=tuple(dict.fromkeys([*w.flags, FLAG_RECOVERED])))
            if _overlaps_any(candidate, taken):
                continue
            accepted.append((seg, candidate))
            taken.append(candidate)
    return accepted


def _assemble(segments: Sequence[Segment], accepted: Sequence[Accepted]) -> list[Segment]:
    """Merge the recovered words into the transcript by WORD time, before AR-1 runs.

    ``sanitize_segments`` walks segments in container order and forces word starts to be non-decreasing in that
    order, so a recovered word must sit in a container whose place in that order matches its own time:

    * a recovered word that starts inside an original segment's time range is inserted into THAT segment, at
      the position its start gives (after every word that starts at or before it), so it can never be pushed
      forward past the segment's later words. When original ranges overlap, the host is chosen by the original
      WORDS (see ``host_of``), not by the container range alone: the first container whose position keeps all
      word starts non-decreasing;
    * the others (between segments, before the first, after the last) become ``RECOVERED`` segments, split
      whenever the backend segment changes or an original segment starts between two of them, so no new
      container interleaves with an original one.

    Deterministic: recovered words are placed in (start, end, acceptance order) order and an original word
    always precedes a recovered one that starts at the same time. Original words are never reordered, so an
    out-of-order original is still seen (and flagged) by AR-1.
    """
    originals = sorted(segments, key=lambda s: (s.start_us, s.end_us, s.id))
    word_lists = [list(s.words) for s in originals]
    lows: list[int | None] = [min((x.start_us for x in ws), default=None) for ws in word_lists]
    highs: list[int | None] = [max((x.start_us for x in ws), default=None) for ws in word_lists]
    hosted: set[int] = set()
    loose: list[Accepted] = []

    def host_of(start: int) -> int | None:
        """The first container (in sanitize order) whose range holds ``start`` AND whose place keeps the word starts
        of the whole transcript non-decreasing: no earlier container has a word starting after ``start`` and no
        later container has one starting at or before it. Container ranges alone are not evidence: they may overlap."""
        earlier: list[int | None] = []
        running: int | None = None
        for high in highs:
            earlier.append(running)
            if high is not None and (running is None or high > running):
                running = high
        later: int | None = None
        chosen: int | None = None
        for k in range(len(originals) - 1, -1, -1):
            seg = originals[k]
            if (seg.start_us <= start < seg.end_us and (earlier[k] is None or earlier[k] <= start)
                    and (later is None or later > start)):
                chosen = k                                  # walking backwards, the last write is the lowest k
            if lows[k] is not None and (later is None or lows[k] < later):
                later = lows[k]
        return chosen

    for _, (origin, w) in sorted(enumerate(accepted), key=lambda item: (item[1][1].start_us, item[1][1].end_us, item[0])):
        host = host_of(w.start_us)
        if host is None:
            loose.append((origin, w))
            continue
        words = word_lists[host]
        position = len(words)
        while position > 0 and words[position - 1].start_us > w.start_us:
            position -= 1
        words.insert(position, w)
        lows[host] = w.start_us if lows[host] is None else min(lows[host], w.start_us)
        highs[host] = w.start_us if highs[host] is None else max(highs[host], w.start_us)
        hosted.add(host)

    result: list[Segment] = []
    for k, seg in enumerate(originals):
        if k in hosted:
            words = tuple(word_lists[k])
            seg = replace(seg, start_us=min(seg.start_us, min(w.start_us for w in words)),
                          end_us=max(seg.end_us, max(w.end_us for w in words)),
                          text=" ".join(w.text for w in words), words=words)
        result.append(seg)

    original_starts = [s.start_us for s in originals]
    runs: list[tuple[Segment, list[Word]]] = []
    for origin, w in loose:
        if runs and runs[-1][0] is origin and not any(runs[-1][1][-1].start_us < st < w.start_us
                                                      for st in original_starts):
            runs[-1][1].append(w)
        else:
            runs.append((origin, [w]))
    for origin, words in runs:
        result.append(replace(origin, start_us=min(w.start_us for w in words), end_us=max(w.end_us for w in words),
                              text=" ".join(w.text for w in words), words=tuple(words),
                              flags=tuple(dict.fromkeys([*origin.flags, FLAG_RECOVERED]))))
    return result


def recover_uncovered(backend: AsrBackend, samples: AudioSamples, segments: Sequence[Segment], *,
                      speech: Sequence[Interval], params: CoverageParams, options: DecodeOptions, language: str,
                      duration_us: int, min_word_us: int, guard: Hallucination,
                      clock: Callable[[], float], check_cancelled: Callable[[], None] = lambda: None
                      ) -> RecoveryResult:
    words_before = all_words(segments)
    speech_us, _covered, ratio_before = coverage_stats(speech, words_before)
    suspects = plan_recovery(speech, words_before, params)
    # Longest uncovered span first (most text at stake), earliest first on a tie; fully deterministic.
    queue = sorted(suspects, key=lambda s: (-s.span.length_us, s.span.start_us, s.span.end_us, s.reason))
    taken = list(words_before)
    recovered: list[Accepted] = []
    attempts: list[RecoveryAttempt] = []
    started = clock()
    exhausted = False
    for suspect in queue:
        check_cancelled()
        if len(attempts) >= params.max_attempts or clock() - started >= params.max_extra_wall_s:
            exhausted = True
            break
        padded = Interval(max(0, suspect.span.start_us - params.padding_us),
                          min(duration_us, suspect.span.end_us + params.padding_us))
        t0 = clock()
        result = backend.transcribe_span(samples, padded, options, language=language)
        new = _merge_span(result.segments, padded, taken)
        count = len(new)
        recovered += new
        outcome = RECOVERED if count else (REJECTED_BY_THRESHOLDS if result.rejected_by_thresholds else EMPTY)
        attempts.append(RecoveryAttempt(suspect.span.start_us, suspect.span.end_us, params.padding_us,
                                        suspect.reason, count, int(max(0.0, clock() - t0) * 1000), outcome))
    merged, _report = sanitize_segments(_assemble(segments, recovered), duration_us=duration_us,
                                        min_word_us=min_word_us)
    merged = flag_hallucinations(merged, guard, audio_end_us=duration_us)
    words_after = all_words(merged)
    _s, _c, ratio_after = coverage_stats(speech, words_after)
    warnings = [CoverageWarning(UNCOVERED_VAD_SPAN, s.span.start_us, s.span.end_us)
                for s in plan_recovery(speech, words_after, params)]
    return RecoveryResult(merged, attempts, warnings, ratio_before, ratio_after, speech_us, exhausted)
