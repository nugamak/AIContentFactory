"""S1.2a: G12 speech-coverage validation and recovery, against a stub backend (S1 plan §26 G12)."""

from __future__ import annotations

import pytest

from asr_helpers import S, FakeClock, StubBackend, config, interval, segment, word, words_run
from factory.backend.asr.coverage import (
    EMPTY,
    INTERNAL_GAP,
    LOW_COVERAGE,
    RECOVERED,
    REJECTED_BY_THRESHOLDS,
    UNCOVERED_HEAD,
    UNCOVERED_TAIL,
    UNCOVERED_VAD_SPAN,
    CoverageParams,
    all_words,
    coverage_stats,
    plan_recovery,
    recover_uncovered,
)
from factory.backend.asr.types import Segment, SpanResult

CFG = config()
PARAMS = CoverageParams.from_config(CFG.g12)
OPTIONS = CFG.decode_options()
DURATION = 120 * S


def run(backend, segments, speech, *, params=PARAMS, clock=None, language="ru", check=lambda: None):
    return recover_uncovered(backend, object(), segments, speech=speech, params=params, options=OPTIONS,
                             language=language, duration_us=DURATION, min_word_us=CFG.ar1.min_word_ms * 1000,
                             guard=CFG.hallucination, clock=clock or FakeClock(), check_cancelled=check)


def kinds(suspects):
    return [(s.reason, s.span.start_us // S, s.span.end_us // S) for s in suspects]


# -- detection -------------------------------------------------------------------------------------


def test_a_fully_covered_region_is_not_suspicious():
    words = words_run(10.0, 20, step_s=0.5, length_s=0.45)             # 10 .. ~19.95
    assert plan_recovery([interval(10, 20)], words, PARAMS) == []


def test_an_uncovered_head_tail_and_internal_gap_are_found():
    head_tail = words_run(14.0, 10, step_s=0.5, length_s=0.45)          # speech 10..24, words 14..18.95
    assert kinds(plan_recovery([interval(10, 24)], head_tail, PARAMS)) == \
        [(UNCOVERED_HEAD, 10, 14), (UNCOVERED_TAIL, 18, 24)]
    gap = words_run(30.0, 6, step_s=0.5, length_s=0.45) + words_run(36.0, 6, step_s=0.5, length_s=0.45)
    assert kinds(plan_recovery([interval(30, 40)], gap, PARAMS)) == [(INTERNAL_GAP, 32, 36)]


def test_low_total_coverage_flags_the_whole_region():
    sparse = [word(50.0, 50.4, "a"), word(58.0, 58.4, "b")]            # 0.8 s of a 10 s region
    assert kinds(plan_recovery([interval(50, 60)], sparse, PARAMS)) == [(LOW_COVERAGE, 50, 60)]
    assert kinds(plan_recovery([interval(50, 60)], [], PARAMS)) == [(LOW_COVERAGE, 50, 60)]


def test_short_regions_and_short_gaps_are_ignored():
    assert plan_recovery([interval(10, 10.8)], [], PARAMS) == []                 # below min_speech
    words = words_run(10.0, 4, step_s=0.4) + words_run(12.5, 4, step_s=0.4)     # 0.9 s gap < 1.5 s
    assert plan_recovery([interval(10, 14.1)], words, PARAMS) == []
    assert plan_recovery([interval(10, 11.2)], [], PARAMS) == []                 # long enough to examine, too short to act on


def test_coverage_stats():
    total, covered, ratio = coverage_stats([interval(0, 10)], [word(0, 2.5), word(5, 7.5)])
    assert (total, covered, round(ratio, 3)) == (10 * S, 5 * S, 0.5)
    assert coverage_stats([], [])[2] == 1.0


# -- recovery --------------------------------------------------------------------------------------


def _backend_returning(text_words, *, outside=()):
    def span(padded):
        return SpanResult((segment(0, [*text_words, *outside]),))
    return span


def test_a_span_dropped_by_the_main_pass_is_recovered_and_merged_once():
    before = words_run(10.0, 6, step_s=0.5, length_s=0.45)                  # 10..12.95
    after = words_run(20.0, 6, step_s=0.5, length_s=0.45)                   # 20..22.95
    dropped = words_run(13.0, 14, step_s=0.5, length_s=0.45, prefix="lost")  # 13..19.95, the omitted sentence
    backend = StubBackend(span=_backend_returning(dropped))
    segs = [segment(0, before), segment(1, after)]
    result = run(backend, segs, [interval(10, 23)])
    texts = [w.text for w in all_words(result.segments)]
    assert texts.count("lost0") == 1 and len([t for t in texts if t.startswith("lost")]) == 14
    assert len(backend.span_calls) == 1 and [a.outcome for a in result.attempts] == [RECOVERED]
    assert result.attempts[0].words_recovered == 14 and result.warnings == []
    assert result.ratio_after > result.ratio_before
    starts = [w.start_us for w in all_words(result.segments)]
    assert starts == sorted(starts)                                          # merged by timestamp, AR-1 passed
    assert any("RECOVERED" in s.flags for s in result.segments)


def test_a_still_uncovered_span_keeps_the_transcript_and_warns_without_fabricating_text():
    before = words_run(10.0, 6, step_s=0.5, length_s=0.45)
    after = words_run(20.0, 6, step_s=0.5, length_s=0.45)
    backend = StubBackend(span=lambda p: SpanResult())                       # nothing there
    result = run(backend, [segment(0, before), segment(1, after)], [interval(10, 23)])
    assert [w.text for w in all_words(result.segments)] == [w.text for w in before + after]
    assert [(w.code, w.start_us // S, w.end_us // S) for w in result.warnings] == [(UNCOVERED_VAD_SPAN, 12, 20)]      # 12.95 s .. 20 s
    assert [a.outcome for a in result.attempts] == [EMPTY]


def test_noise_only_spans_produce_no_text_under_the_normal_thresholds():
    backend = StubBackend(span=lambda p: SpanResult((), rejected_by_thresholds=True))
    result = run(backend, [segment(0, words_run(10.0, 4))], [interval(10, 30)])
    assert [a.outcome for a in result.attempts] == [REJECTED_BY_THRESHOLDS]
    assert len(all_words(result.segments)) == 4 and result.warnings


def test_recovery_uses_the_main_pass_thresholds_the_fixed_language_and_padding():
    backend = StubBackend(span=lambda p: SpanResult())
    run(backend, [segment(0, words_run(14.0, 14, step_s=0.5, length_s=0.45))], [interval(10, 24)], language="uz")
    for span, options, language in backend.span_calls:
        assert options == OPTIONS and language == "uz"                      # same thresholds; never lowered
        assert options.no_speech_threshold == CFG.decode.no_speech_threshold
    spans = sorted((c[0].start_us, c[0].end_us) for c in backend.span_calls)
    pad = PARAMS.padding_us
    assert spans[0][0] == 10 * S - pad and spans[0][1] == 14 * S + pad       # head 10..14, padded both sides


def test_padding_is_clamped_to_the_audio():
    backend = StubBackend(span=lambda p: SpanResult())
    run(backend, [], [interval(0, 5)])
    span = backend.span_calls[0][0]
    assert span.start_us == 0 and span.end_us == 5 * S + PARAMS.padding_us


def test_the_boundary_overlap_is_deduplicated():
    existing = words_run(10.0, 6, step_s=0.5, length_s=0.45)                # 10 .. 12.95
    repeated = [word(12.5, 12.95, "w5-again"), word(13.0, 13.4, "new1"), word(13.5, 13.9, "new2")]
    backend = StubBackend(span=_backend_returning(repeated + [word(10.0, 10.4, "w0-dup")]))
    result = run(backend, [segment(0, existing)], [interval(10, 17)])
    texts = [w.text for w in all_words(result.segments)]
    assert "w5-again" not in texts and "w0-dup" not in texts and "new1" in texts and "new2" in texts
    for a, b in zip(all_words(result.segments), all_words(result.segments)[1:]):
        assert a.end_us <= b.start_us                                       # no overlapping duplicate words remain


def test_words_outside_the_padded_span_are_not_merged():
    backend = StubBackend(span=_backend_returning([word(14.0, 14.4, "inside")], outside=[word(60.0, 60.4, "far")]))
    result = run(backend, [segment(0, words_run(10.0, 4))], [interval(10, 17)])
    texts = [w.text for w in all_words(result.segments)]
    assert "inside" in texts and "far" not in texts


def test_the_attempt_budget_is_respected_and_the_rest_become_warnings():
    speech = [interval(10 + 20 * i, 18 + 20 * i) for i in range(5)]          # five silent-but-speechy regions
    params = CoverageParams(**{**PARAMS.__dict__, "max_attempts": 2})
    backend = StubBackend(span=lambda p: SpanResult())
    result = run(backend, [], speech, params=params)
    assert len(backend.span_calls) == 2 and result.budget_exhausted
    assert len(result.warnings) == 5                                          # nothing recovered anywhere


def test_the_wall_time_budget_is_respected_with_an_injected_clock():
    speech = [interval(10 + 20 * i, 18 + 20 * i) for i in range(4)]
    params = CoverageParams(**{**PARAMS.__dict__, "max_extra_wall_s": 2.5})
    backend = StubBackend(span=lambda p: SpanResult())
    result = run(backend, [], speech, params=params, clock=FakeClock(step_s=1.0))   # every clock() read costs 1 s
    assert 0 < len(backend.span_calls) < 4 and result.budget_exhausted


def test_zero_attempt_budget_makes_no_calls_and_only_warns():
    params = CoverageParams(**{**PARAMS.__dict__, "max_attempts": 0})
    backend = StubBackend()
    result = run(backend, [], [interval(10, 20)], params=params)
    assert backend.span_calls == [] and len(result.warnings) == 1


def test_longest_uncovered_span_is_tried_first():
    speech = [interval(10, 13), interval(30, 50)]
    backend = StubBackend(span=lambda p: SpanResult())
    run(backend, [], speech)
    assert backend.span_calls[0][0].start_us < 30 * S - 1 and backend.span_calls[0][0].start_us >= 29 * S


def test_cancellation_between_attempts_propagates():
    class Cancelled(Exception):
        pass

    calls = []

    def check():
        calls.append(1)
        if len(calls) > 1:
            raise Cancelled

    backend = StubBackend(span=lambda p: SpanResult())
    with pytest.raises(Cancelled):
        run(backend, [], [interval(10, 20), interval(40, 50)], check=check)
    assert len(backend.span_calls) == 1


def test_a_recovered_hallucination_phrase_is_flagged_not_dropped():
    credit = Segment(0, 14 * S, 15 * S, "Продолжение следует",
                     (word(14.0, 14.6, "Продолжение", 0.9), word(14.6, 15.0, "следует", 0.9)))
    backend = StubBackend(span=lambda p: SpanResult((credit,)))
    result = run(backend, [segment(0, words_run(10.0, 4))], [interval(10, 16)])
    flagged = [s for s in result.segments if "HALLUCINATION_SUSPECT" in s.flags]
    assert flagged and any(w.text == "Продолжение" for w in all_words(flagged))


def test_a_clean_transcript_makes_no_backend_call():
    words = words_run(10.0, 20, step_s=0.5, length_s=0.45)
    backend = StubBackend()
    result = run(backend, [segment(0, words)], [interval(10, 20)])
    assert backend.span_calls == [] and result.attempts == [] and result.warnings == []
    assert result.ratio_before == result.ratio_after


# -- chronological merge by WORD time (the G12 "merged by timestamp" contract) ---------------------------------

FIXED = {"TIMESTAMP_FIXED", "OVERLAP_TRIMMED", "SHORT_WORD", "EXTENDED"}


def _times(words):
    return [(w.text, w.start_us, w.end_us) for w in words]


def _ar1_repairs(result):
    """Words AR-1 had to repair; a correct chronological merge needs none for well-formed input."""
    return [w for w in all_words(result.segments) if FIXED & set(w.flags)]


def _starts_sorted(result):
    starts = [w.start_us for w in all_words(result.segments)]
    return starts == sorted(starts)


def test_a_gap_inside_one_original_segment_is_filled_at_the_real_times():
    head = words_run(10.0, 6, step_s=0.5, length_s=0.45)                    # 10 .. 12.95
    tail = words_run(19.0, 2, step_s=0.5, length_s=0.45, prefix="t")        # 19 .. 19.95
    host = segment(0, head + tail, start_s=10.0, end_s=19.95)               # ONE segment holding the gap
    lost = words_run(13.0, 12, step_s=0.5, length_s=0.45, prefix="lost")    # 13 .. 18.95
    result = run(StubBackend(span=_backend_returning(lost)), [host], [interval(10, 20)])
    assert len(result.segments) == 1                                        # hosted: no stray container
    recovered = [w for w in all_words(result.segments) if w.text.startswith("lost")]
    assert _times(recovered) == _times(lost)                                # real times, not one collapsed point
    assert len({w.start_us for w in recovered}) == 12
    assert [(w.start_us, w.end_us) for w in all_words(result.segments) if not w.text.startswith("lost")] == \
        [(w.start_us, w.end_us) for w in head + tail]                       # neighbours untouched, not truncated
    assert not _ar1_repairs(result) and _starts_sorted(result)
    assert result.warnings == []                                            # the span is no longer uncovered
    assert result.ratio_after > result.ratio_before and result.ratio_after >= 0.9
    assert all("RECOVERED" in w.flags for w in recovered)
    assert result.segments[0].text.split() == [w.text for w in all_words(result.segments)]


def test_recovered_head_words_precede_the_first_original_word_of_a_segment_that_starts_earlier():
    words = words_run(14.0, 10, step_s=0.5, length_s=0.45)                  # 14 .. 18.95
    host = segment(0, words, start_s=10.0, end_s=18.95)                     # the segment starts before its first word
    head = words_run(10.5, 7, step_s=0.5, length_s=0.45, prefix="head")     # 10.5 .. 13.95
    result = run(StubBackend(span=_backend_returning(head)), [host], [interval(10, 19)])
    found = [w for w in all_words(result.segments) if w.text.startswith("head")]
    assert _times(found) == _times(head) and len({w.start_us for w in found}) == 7
    assert [w.text for w in all_words(result.segments)][:7] == [w.text for w in head]   # before the original words
    assert not _ar1_repairs(result) and _starts_sorted(result) and result.warnings == []
    assert (result.segments[0].start_us, result.segments[0].end_us) == (int(10.0 * S), int(18.95 * S))


def test_recovered_words_between_two_segments_become_a_container_between_them():
    first = segment(0, words_run(10.0, 6, step_s=0.5, length_s=0.45))       # 10 .. 12.95
    second = segment(1, words_run(20.0, 6, step_s=0.5, length_s=0.45, prefix="z"))
    lost = words_run(13.0, 14, step_s=0.5, length_s=0.45, prefix="lost")
    result = run(StubBackend(span=_backend_returning(lost)), [second, first], [interval(10, 23)])   # input shuffled
    assert [s.words[0].text for s in result.segments] == ["w0", "lost0", "z0"]
    assert "RECOVERED" in result.segments[1].flags
    assert _times(result.segments[1].words) == _times(lost)
    assert not _ar1_repairs(result) and _starts_sorted(result) and result.warnings == []


def test_recovered_words_after_the_tail_follow_the_last_segment():
    body = segment(0, words_run(10.0, 10, step_s=0.5, length_s=0.45))       # 10 .. 14.95
    lost = words_run(18.0, 10, step_s=0.5, length_s=0.45, prefix="after")   # 18 .. 22.95
    result = run(StubBackend(span=_backend_returning(lost)), [body], [interval(10, 23)])
    assert len(result.segments) == 2 and result.segments[1].words[0].text == "after0"
    assert _times(result.segments[1].words) == _times(lost)
    assert not _ar1_repairs(result) and _starts_sorted(result)


def test_one_backend_segment_spread_over_a_host_and_the_space_between_segments():
    s1 = segment(0, words_run(10.0, 2, step_s=0.5, length_s=0.45) + words_run(13.0, 2, step_s=0.5, length_s=0.45,
                                                                               prefix="b"), start_s=10.0, end_s=13.95)
    s2 = segment(1, words_run(20.0, 4, step_s=0.5, length_s=0.45, prefix="z"))
    inside = words_run(11.0, 4, step_s=0.5, length_s=0.45, prefix="in")       # 11 .. 12.95, in s1's gap
    between = words_run(15.0, 8, step_s=0.5, length_s=0.45, prefix="mid")     # 15 .. 18.95, between s1 and s2
    one_backend_segment = SpanResult((segment(0, [*between, *inside]),))
    result = run(StubBackend(span=lambda p: one_backend_segment), [s1, s2], [interval(10, 22)])
    flat = {w.text: (w.start_us, w.end_us) for w in all_words(result.segments)}
    for w in [*inside, *between]:
        assert flat[w.text] == (w.start_us, w.end_us)
    assert [s.words[0].text for s in result.segments] == ["w0", "mid0", "z0"]
    assert [w.text for w in result.segments[0].words] == ["w0", "w1", "in0", "in1", "in2", "in3", "b0", "b1"]
    assert not _ar1_repairs(result) and _starts_sorted(result)


def test_the_merge_is_deterministic_whatever_order_the_backend_returns_the_words_in():
    host = segment(0, words_run(10.0, 2, step_s=0.5, length_s=0.45) + words_run(19.0, 2, step_s=0.5, length_s=0.45,
                                                                                 prefix="t"), start_s=10.0, end_s=19.95)
    inside = words_run(13.0, 6, step_s=0.5, length_s=0.45, prefix="lost")
    outcomes = []
    for order in (inside, list(reversed(inside))):
        r = run(StubBackend(span=_backend_returning(order)), [host], [interval(10, 20)])
        outcomes.append([(s.id, s.start_us, s.end_us, s.text, s.words) for s in r.segments])
    assert outcomes[0] == outcomes[1]
    again = run(StubBackend(span=_backend_returning(inside)), [host], [interval(10, 20)])
    assert outcomes[0] == [(s.id, s.start_us, s.end_us, s.text, s.words) for s in again.segments]


def test_equal_timestamps_keep_the_original_first_and_a_duplicate_is_dropped():
    host = segment(0, [word(13.0, 13.4, "orig"), word(14.0, 14.4, "next")], start_s=10.0, end_s=14.4)
    same = word(13.0, 13.4, "dup")                                            # identical interval: a duplicate
    point = word(13.0, 13.0, "point")                                         # zero length at the same start
    one = run(StubBackend(span=_backend_returning([same, point])), [host], [interval(10, 15)])
    two = run(StubBackend(span=_backend_returning([point, same])), [host], [interval(10, 15)])
    texts = [w.text for w in all_words(one.segments)]
    assert "dup" not in texts and texts.index("orig") < texts.index("point")  # the original precedes the recovered tie
    assert [(s.text, s.words) for s in one.segments] == [(s.text, s.words) for s in two.segments]


def test_deduplication_still_drops_recovered_words_that_overlap_original_words_inside_a_host():
    host = segment(0, [word(10.0, 10.5, "a"), word(10.5, 11.0, "b"), word(16.0, 16.5, "c")], start_s=10.0, end_s=16.5)
    gap = [word(10.2, 10.4, "overlap"), word(12.0, 12.5, "fresh1"), word(13.0, 13.5, "fresh2")]
    result = run(StubBackend(span=_backend_returning(gap)), [host], [interval(10, 16.5)])
    texts = [w.text for w in all_words(result.segments)]
    assert "overlap" not in texts and texts == ["a", "b", "fresh1", "fresh2", "c"]
    assert not _ar1_repairs(result)


# -- overlapping ORIGINAL segment containers: the host is chosen by the original words ------------------------


def _overlapping_pair():
    a = segment(0, [word(10.0, 10.5, "a1"), word(12.0, 12.5, "a2")], start_s=10.0, end_s=20.0)
    b = segment(1, [word(15.0, 15.5, "b1"), word(17.0, 17.5, "b2"), word(21.0, 21.5, "b3")], start_s=15.0, end_s=25.0)
    return a, b


def _shape(result):
    return [(s.id, s.start_us, s.end_us, s.text, s.flags, s.words) for s in result.segments]


def _originals_untouched(result):
    originals = {"a1": (10.0, 10.5), "a2": (12.0, 12.5), "b1": (15.0, 15.5), "b2": (17.0, 17.5), "b3": (21.0, 21.5)}
    got = {w.text: (w.start_us, w.end_us) for w in all_words(result.segments)}
    return all(got[t] == (int(s * S), int(e * S)) for t, (s, e) in originals.items())


def test_a_recovered_word_in_the_overlap_of_two_original_segments_keeps_its_time_and_moves_nothing():
    a, b = _overlapping_pair()
    mid = word(16.0, 16.4, "mid")
    result = run(StubBackend(span=_backend_returning([mid])), [a, b], [interval(10, 26)])
    got = {w.text: w for w in all_words(result.segments)}
    assert (got["mid"].start_us, got["mid"].end_us) == (mid.start_us, mid.end_us)    # not collapsed to zero length
    assert _originals_untouched(result) and not _ar1_repairs(result) and _starts_sorted(result)
    assert [w.text for w in result.segments[1].words] == ["b1", "mid", "b2", "b3"]  # hosted where the words put it
    assert result.ratio_after > result.ratio_before                                  # coverage never drops
    assert _shape(result) == _shape(run(StubBackend(span=_backend_returning([mid])), [a, b], [interval(10, 26)]))


def test_the_declaration_order_of_overlapping_original_segments_does_not_change_the_result():
    a, b = _overlapping_pair()
    mid = word(16.0, 16.4, "mid")
    forward = run(StubBackend(span=_backend_returning([mid])), [a, b], [interval(10, 26)])
    reverse = run(StubBackend(span=_backend_returning([mid])), [b, a], [interval(10, 26)])
    assert _shape(forward) == _shape(reverse)
    assert (forward.ratio_before, forward.ratio_after, forward.warnings) == (reverse.ratio_before, reverse.ratio_after,
                                                                            reverse.warnings)


def test_words_on_either_side_of_an_overlap_go_to_their_chronological_place():
    a, b = _overlapping_pair()
    left, mid, right = word(13.0, 13.4, "left"), word(16.0, 16.4, "mid"), word(18.0, 18.4, "right")
    result = run(StubBackend(span=_backend_returning([right, left, mid])), [a, b], [interval(10, 26)])
    assert [w.text for w in result.segments[0].words] == ["a1", "a2", "left"]
    assert [w.text for w in result.segments[1].words] == ["b1", "mid", "b2", "right", "b3"]
    got = {w.text: (w.start_us, w.end_us) for w in all_words(result.segments)}
    for w in (left, mid, right):
        assert got[w.text] == (w.start_us, w.end_us)
    assert _originals_untouched(result) and not _ar1_repairs(result) and _starts_sorted(result)


def test_ar1_still_flags_genuinely_unordered_original_words_next_to_a_recovered_word():
    a = segment(0, [word(10.0, 10.5, "a1"), word(18.0, 18.5, "a2")], start_s=10.0, end_s=20.0)
    b = segment(1, [word(15.0, 15.5, "b1")], start_s=15.0, end_s=25.0)             # b1 starts before a2: unordered
    rec = word(12.0, 12.4, "rec")
    result = run(StubBackend(span=_backend_returning([rec])), [a, b], [interval(10, 26)])
    got = {w.text: w for w in all_words(result.segments)}
    assert "TIMESTAMP_FIXED" in got["b1"].flags and got["b1"].start_us == got["a2"].start_us   # reported, not hidden
    assert (got["rec"].start_us, got["rec"].end_us) == (rec.start_us, rec.end_us)
