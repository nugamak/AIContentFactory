"""S1.3-A: the boundary lattice and the padding (DECISIONS S1.3-PUNCT, S1.3-LANG)."""

from __future__ import annotations

import pytest
from selection_helpers import config, config_with, doc_from_words, long_doc, make_view
from test_selection_cohesion import two_topics

from factory.backend.selection.boundaries import (
    KIND_EDGE,
    KIND_GRID,
    KIND_PAUSE,
    KIND_SOFT,
    boundary_kind,
    end_us,
    lattice,
    start_us,
)
from factory.backend.selection.cohesion import analyze


def spaced(gaps_ms, *, first_ms=1000, word_ms=300, tail_ms=1000):
    """``len(gaps_ms) + 1`` words; ``gaps_ms[i]`` is the silence between word i and word i + 1."""
    t, words = first_ms * 1000, []
    for i in range(len(gaps_ms) + 1):
        words.append((t, t + word_ms * 1000, f"w{i}", 0.9))
        t += word_ms * 1000 + (gaps_ms[i] * 1000 if i < len(gaps_ms) else 0)
    return doc_from_words(words, duration_us=t + tail_ms * 1000)


def test_a_boundary_kind_follows_the_silence_next_to_it():
    view = make_view(spaced([300, 150, 50, 250, 100]))
    cfg = config()
    kinds = [boundary_kind(view, cfg, b) for b in range(7)]
    assert kinds == [KIND_EDGE, KIND_PAUSE, KIND_SOFT, KIND_GRID, KIND_PAUSE, KIND_SOFT, KIND_EDGE]


def test_a_clip_is_padded_by_half_the_silence_next_to_it_and_never_clips_a_neighbour():
    view = make_view(spaced([1000, 200, 0], first_ms=1000, tail_ms=1000))
    cfg = config()
    first = view.words
    assert start_us(view, cfg, 0) == 1_000_000 - 350_000                       # half of 1 s is 500 ms, capped at 350 ms
    assert start_us(view, cfg, 1) == first[1].start_us - 350_000
    assert start_us(view, cfg, 2) == first[2].start_us - 100_000               # half of 200 ms
    assert start_us(view, cfg, 3) == first[3].start_us                         # no silence, no padding
    assert end_us(view, cfg, 4) == first[3].end_us + 450_000                   # trailing silence 1 s, capped at 450 ms
    assert end_us(view, cfg, 2) == first[1].end_us + 100_000
    short_tail = make_view(spaced([500], tail_ms=100))
    assert end_us(short_tail, cfg, 2) == short_tail.words[1].end_us + 50_000   # never beyond the media end
    assert end_us(short_tail, cfg, 2) <= short_tail.duration_us


def test_padding_never_reaches_into_a_neighbouring_word():
    view = make_view(long_doc(seed=11, minutes=6))
    cfg = config()
    n = len(view.words)
    for b in range(0, n):
        assert start_us(view, cfg, b) >= (view.words[b - 1].end_us if b else 0)
        assert start_us(view, cfg, b) <= view.words[b].start_us
    for b in range(1, n + 1):
        assert end_us(view, cfg, b) >= view.words[b - 1].end_us
        assert end_us(view, cfg, b) <= (view.words[b].start_us if b < n else view.duration_us)


def test_level_one_holds_real_pauses_level_two_adds_soft_gaps_and_level_three_a_grid():
    view = make_view(spaced([300, 150, 50, 250, 100]))
    cfg, topic = config(), analyze(view, config())
    assert lattice(view, cfg, topic, 1) == (0, 1, 4, 6)
    assert lattice(view, cfg, topic, 2) == (0, 1, 2, 4, 5, 6)
    assert lattice(view, cfg, topic, 3) == (0, 1, 2, 4, 5, 6)                  # 6 words: the grid (every 20th) adds nothing
    flat = make_view(doc_from_words([(i * 300_000, (i + 1) * 300_000, f"w{i}", 0.9) for i in range(65)],
                                    duration_us=20_000_000))
    assert lattice(flat, cfg, analyze(flat, cfg), 1) == (0, 65)                # continuous speech: only the media edges
    assert lattice(flat, cfg, analyze(flat, cfg), 3) == (0, 20, 40, 60, 65)


def test_the_levels_are_nested_sorted_and_always_hold_the_media_edges():
    view = make_view(long_doc(seed=5, minutes=8))
    cfg, topic = config(), analyze(view, config())
    levels = [lattice(view, cfg, topic, level) for level in (1, 2, 3)]
    n = len(view.words)
    for bounds in levels:
        assert bounds[0] == 0 and bounds[-1] == n and list(bounds) == sorted(set(bounds))
    assert set(levels[0]) <= set(levels[1]) <= set(levels[2])
    assert all(view.gaps[b] >= 250_000 for b in levels[0][1:-1])


def test_a_topic_peak_adds_the_largest_silence_next_to_it_at_level_two_only():
    view = two_topics()
    cfg = config()
    topic = analyze(view, cfg)
    switch = 1200

    def near(bounds):
        return [b for b in bounds if abs(b - switch) <= 20]
    assert near(lattice(view, cfg, topic, 1)) == []
    assert near(lattice(view, cfg, topic, 2)) != []


def test_only_the_strongest_pauses_survive_the_density_limit():
    gaps = [300 + 10 * i for i in range(30)]                                   # a ~25 s clip: one started minute
    view = make_view(spaced(gaps))
    cfg = config_with(lattice={"max_boundaries_per_min": 2})
    bounds = lattice(view, cfg, analyze(view, cfg), 1)
    assert bounds == (0, 29, 30, 31)                                           # the two largest gaps, plus the edges


def test_a_transcript_without_words_has_no_lattice_and_an_unknown_level_is_refused():
    cfg = config()
    nothing = make_view(doc_from_words([], duration_us=5_000_000))
    assert lattice(nothing, cfg, analyze(nothing, cfg), 1) == ()
    one = make_view(spaced([]))
    assert lattice(one, cfg, analyze(one, cfg), 1) == (0, 1)
    with pytest.raises(ValueError, match="level"):
        lattice(one, cfg, analyze(one, cfg), 4)
