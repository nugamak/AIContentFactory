"""S1.2a: AR-1 word timestamp sanitisation and the hallucination review guard (S1 plan §7.4, AR-1)."""

from __future__ import annotations

from dataclasses import replace

from asr_helpers import S, config, segment, word
from factory.backend.asr.types import Segment, Word
from factory.backend.asr.words import (
    FLAG_EXTENDED,
    FLAG_HALLUCINATION,
    FLAG_OVERLAP_TRIMMED,
    FLAG_PHRASE,
    FLAG_SHORT_WORD,
    FLAG_TAIL,
    FLAG_TIMESTAMP_FIXED,
    cue_eligible,
    flag_hallucinations,
    sanitize_segments,
)

MIN = 60_000          # 60 ms (configurable, not an invariant)


def _flat(segments):
    return [w for s in segments for w in s.words]


def test_start_after_end_is_fixed_and_flagged():
    out, report = sanitize_segments([segment(0, [word(1.0, 0.5, "a")], start_s=0.5, end_s=1.0)],
                                    duration_us=10 * S, min_word_us=0)
    w = out[0].words[0]
    assert w.start_us <= w.end_us and FLAG_TIMESTAMP_FIXED in w.flags and report.order_fixed == 1


def test_word_starts_never_decrease_across_segments():
    segs = [segment(0, [word(1.0, 1.4, "a"), word(0.8, 1.6, "b")], start_s=0.8, end_s=1.6),
            segment(1, [word(1.2, 1.9, "c")], start_s=1.2, end_s=2.0)]
    out, _ = sanitize_segments(segs, duration_us=10 * S, min_word_us=0)
    starts = [w.start_us for w in _flat(out)]
    assert starts == sorted(starts)
    assert FLAG_TIMESTAMP_FIXED in out[0].words[1].flags


def test_an_overlap_is_trimmed_to_the_next_word_start():
    out, report = sanitize_segments([segment(0, [word(0.0, 1.0, "a"), word(0.6, 1.2, "b")])],
                                    duration_us=10 * S, min_word_us=0)
    a, b = out[0].words
    assert a.end_us == b.start_us == int(0.6 * S) and FLAG_OVERLAP_TRIMMED in a.flags and report.overlap_trimmed == 1


def test_a_short_word_is_extended_only_into_free_room():
    out, report = sanitize_segments([segment(0, [word(1.0, 1.01, "a"), word(2.0, 2.5, "b")])],
                                    duration_us=10 * S, min_word_us=MIN)
    a = out[0].words[0]
    assert a.end_us - a.start_us == MIN and FLAG_EXTENDED in a.flags and report.extended == 1
    assert a.end_us <= out[0].words[1].start_us


def test_a_word_with_no_room_keeps_its_duration_and_is_flagged_never_moved_across_a_neighbour():
    tight = [word(1.0, 1.0, "в"), word(1.0, 1.5, "дом")]            # zero-length preposition glued to its noun
    out, report = sanitize_segments([segment(0, tight)], duration_us=10 * S, min_word_us=MIN)
    first, second = out[0].words
    assert (first.start_us, first.end_us) == (S, S) and FLAG_SHORT_WORD in first.flags
    assert second.start_us == S and report.short_unfixable == 1


def test_extension_never_crosses_the_segment_boundary():
    segs = [segment(0, [word(1.0, 1.02, "a")], start_s=1.0, end_s=1.03),
            segment(1, [word(5.0, 5.5, "b")])]
    out, _ = sanitize_segments(segs, duration_us=10 * S, min_word_us=MIN)
    a = out[0].words[0]
    assert a.end_us == int(1.03 * S) and FLAG_SHORT_WORD in a.flags


def test_empty_words_are_dropped_and_text_is_stripped():
    out, report = sanitize_segments([segment(0, [word(0, 0.5, " hi "), word(0.5, 1.0, "  ")])],
                                    duration_us=10 * S, min_word_us=0)
    assert [w.text for w in out[0].words] == ["hi"] and report.dropped_empty == 1


def test_times_are_clamped_to_the_audio_and_segment_bounds_contain_their_words():
    out, _ = sanitize_segments([segment(0, [word(9.5, 12.0, "x")], start_s=9.6, end_s=9.8)],
                               duration_us=10 * S, min_word_us=0)
    seg, w = out[0], out[0].words[0]
    assert w.end_us == 10 * S and seg.start_us <= w.start_us and seg.end_us >= w.end_us


def test_segments_are_ordered_and_renumbered():
    segs = [segment(7, [word(5, 6, "b")]), segment(3, [word(1, 2, "a")])]
    out, _ = sanitize_segments(segs, duration_us=10 * S, min_word_us=0)
    assert [(s.id, s.text) for s in out] == [(0, "a"), (1, "b")]


def test_sanitising_is_deterministic_and_idempotent_and_does_not_mutate_its_input():
    segs = [segment(0, [word(1.0, 0.9, "a"), word(0.9, 1.5, "b"), word(1.4, 1.41, "c")])]
    before = [replace(s) for s in segs]
    once, _ = sanitize_segments(segs, duration_us=10 * S, min_word_us=MIN)
    again, _ = sanitize_segments(segs, duration_us=10 * S, min_word_us=MIN)
    assert once == again and segs == before
    twice, _ = sanitize_segments(once, duration_us=10 * S, min_word_us=MIN)
    assert [(w.start_us, w.end_us, w.text) for w in _flat(twice)] == [(w.start_us, w.end_us, w.text) for w in _flat(once)]


# -- hallucination guard ---------------------------------------------------------------------------


def _guard():
    return config().hallucination


def test_known_credit_phrases_are_flagged_not_removed():
    segs = (Segment(0, 0, S, "Всё, спасибо.", (word(0, 1, "x"),)),
            Segment(1, 5 * S, 6 * S, "Субтитры сделал DimaTorzok", ()),
            Segment(2, 6 * S, 7 * S, "ПРОДОЛЖЕНИЕ  СЛЕДУЕТ...", ()),
            Segment(3, 7 * S, 8 * S, "and thanks for watching!", ()))
    out = flag_hallucinations(segs, _guard(), audio_end_us=60 * S)
    assert [FLAG_HALLUCINATION in s.flags for s in out] == [False, True, True, True]
    assert FLAG_PHRASE in out[1].flags and [s.text for s in out] == [s.text for s in segs]
    assert [cue_eligible(s) for s in out] == [True, False, False, False]


def test_a_very_short_low_probability_tail_segment_is_flagged():
    tail = Segment(0, 59_700_000, 60 * S, "ой", (word(59.7, 60.0, "ой", 0.2),))
    out = flag_hallucinations([tail], _guard(), audio_end_us=60 * S)
    assert FLAG_TAIL in out[0].flags and not cue_eligible(out[0])


def test_a_confident_or_early_or_long_segment_is_not_a_tail_hallucination():
    confident = Segment(0, 59_700_000, 60 * S, "да", (word(59.7, 60.0, "да", 0.95),))
    early = Segment(1, 20 * S, 20_300_000, "ой", (word(20.0, 20.3, "ой", 0.1),))
    long = Segment(2, 55 * S, 60 * S, "длинная фраза", (word(55, 60, "длинная", 0.1),))
    out = flag_hallucinations([confident, early, long], _guard(), audio_end_us=60 * S)
    assert all(FLAG_HALLUCINATION not in s.flags for s in out)


def test_a_segment_without_word_probabilities_is_not_flagged_as_a_tail():
    bare = Segment(0, 59_700_000, 60 * S, "ой", (Word(59_700_000, 60 * S, "ой", None),))
    assert FLAG_HALLUCINATION not in flag_hallucinations([bare], _guard(), audio_end_us=60 * S)[0].flags
