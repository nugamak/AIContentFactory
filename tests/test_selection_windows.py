"""S1.3-A: candidate windows and the five hard structural exclusions (DECISIONS S1.3-EXCLUSIONS, S1.3-DURATION)."""

from __future__ import annotations

import random

from selection_helpers import HALLUCINATION, config, config_with, doc_from_words, long_doc, make_view

from factory.backend.selection.boundaries import lattice
from factory.backend.selection.cohesion import analyze
from factory.backend.selection.windows import (
    ASR_BELOW_FLOOR,
    BOUNDARY_HALLUCINATED,
    DURATION_OUT_OF_BOUNDS,
    EXCLUSION_CODES,
    INVALID_TIMING,
    TOO_FEW_WORDS,
    UNCOVERED_SPEECH,
    enumerate_windows,
)

BAND = {"min_ms": 7000, "max_ms": 14000, "ideal_min_ms": 8000, "ideal_max_ms": 12000}
BOUNDS = (0, 10, 20, 30, 40, 50)
ALL_VALID = [(0, 20), (0, 30), (10, 30), (10, 40), (20, 40), (20, 50), (30, 50)]


def scenario_words():
    """Five utterances of ten 300 ms words (3 s) separated by 1 s: boundaries 0, 10, 20, 30, 40, 50."""
    words, t = [], 1_000_000
    for i in range(50):
        if i and i % 10 == 0:
            t += 1_000_000
        words.append((t, t + 300_000, f"w{i}", 0.9))
        t += 300_000
    return words, t + 1_000_000


def scenario_view(*, seg_words=20, seg_flags=None, warnings=(), tweak=None):
    words, duration = scenario_words()
    if tweak:
        tweak(words)
    return make_view(doc_from_words(words, duration_us=duration, seg_words=seg_words, seg_flags=seg_flags,
                                    warnings=warnings))


def scenario(cfg=None, **kw):
    """The windows and the exclusion counts between the fixed boundaries of the scenario."""
    return enumerate_windows(scenario_view(**kw), cfg or config_with(duration=BAND), BOUNDS)


def spans(windows):
    return [(w.first, w.end) for w in windows]


def counts(duration=0, hallucinated=0, uncovered=0, invalid=0, few=0, floor=0):
    return {DURATION_OUT_OF_BOUNDS: duration, BOUNDARY_HALLUCINATED: hallucinated, UNCOVERED_SPEECH: uncovered,
            INVALID_TIMING: invalid, TOO_FEW_WORDS: few, ASR_BELOW_FLOOR: floor}


def test_the_windows_between_boundaries_are_padded_and_counted_by_hand():
    view = scenario_view()
    cfg = config_with(duration=BAND)
    assert lattice(view, cfg, analyze(view, cfg), 1) == BOUNDS                      # the scenario is a real lattice
    windows, excluded = enumerate_windows(view, cfg, BOUNDS)
    assert spans(windows) == ALL_VALID
    # 15 pairs: 7 valid, the 5 single utterances are too short, (0,40) (0,50) (10,50) start more than 14 s apart: not visited
    assert excluded == counts(duration=5) and list(excluded) == list(EXCLUSION_CODES)
    first = windows[0]
    assert (first.start_us, first.end_us) == (650_000, 8_450_000)                    # 1.0 s - 350 ms .. 8.0 s + 450 ms
    assert (first.kind_start, first.kind_end) == ("MEDIA_EDGE", "PAUSE")
    last = windows[-1]
    assert (last.start_us, last.end_us) == (12_650_000, 20_450_000)                  # 13.0 s - 350 ms .. 20.0 s + 450 ms
    assert (last.kind_start, last.kind_end) == ("PAUSE", "MEDIA_EDGE")


def test_the_default_band_of_twenty_to_sixty_seconds_is_a_hard_limit():
    windows, excluded = scenario(config())
    assert windows == [] and excluded[DURATION_OUT_OF_BOUNDS] > 0
    assert sum(excluded.values()) == excluded[DURATION_OUT_OF_BOUNDS]
    ok, _ = scenario(config_with(duration={"min_ms": 20000, "max_ms": 60000, "ideal_min_ms": 20000, "ideal_max_ms": 60000},
                                 exclusion={"min_words": 5}))
    assert ok == []                                                                  # the whole 21.4 s media: (0,50) is 19.8 s


def test_too_few_words_is_counted_apart_from_the_duration():
    windows, excluded = scenario(config_with(duration=BAND, exclusion={"min_words": 15}))
    assert spans(windows) == ALL_VALID
    assert excluded == counts(few=5)                                                 # the five single utterances: 10 words
    windows, excluded = scenario(config_with(duration=BAND, exclusion={"min_words": 25}))
    assert spans(windows) == [(0, 30), (10, 40), (20, 50)]
    assert excluded == counts(few=9)                                                 # the 5 single and the 4 doubles (20 words)


def test_a_word_that_starts_before_the_previous_one_ends_makes_the_window_invalid():
    def overlap(words):                                                              # word 25 starts 100 ms into word 24
        s, e, text, p = words[25]
        words[25] = (words[24][1] - 100_000, e, text, p)

    windows, excluded = scenario(tweak=overlap)
    assert spans(windows) == [(0, 20), (30, 50)]
    # every visited window with word 25 as a later word: (0,30) (10,30) (10,40) (20,30) (20,40) (20,50)
    assert excluded == counts(duration=4, invalid=6)


def test_the_first_word_of_a_window_may_overlap_the_word_before_the_window():
    def overlap(words):                                                              # word 20 starts 100 ms into word 19
        s, e, text, p = words[20]
        words[20] = (words[19][1] - 100_000, e, text, p)

    windows, excluded = scenario(tweak=overlap)
    assert spans(windows) == [(0, 20), (20, 40), (20, 50), (30, 50)]                 # word 20 first: fine; inside: invalid
    assert excluded == counts(duration=5, invalid=3)
    assert windows[0].end_us == 8_000_000                                            # no silence after word 19: no tail
    assert windows[1].start_us == 7_900_000                                          # and none before word 20 either


def test_a_hallucinated_first_or_last_word_excludes_but_an_inner_one_does_not():
    windows, excluded = scenario(seg_flags={1: [HALLUCINATION]})                     # segment 1 = words 20..39
    assert spans(windows) == [(0, 20)] and excluded == counts(duration=5, hallucinated=6)
    windows, excluded = scenario(seg_words=10, seg_flags={2: [HALLUCINATION]})       # segment 2 = words 20..29
    assert (10, 40) in spans(windows)                                                # flagged only inside: stays
    for gone in ((0, 30), (10, 30), (20, 40), (20, 50)):
        assert gone not in spans(windows)                                            # the flagged words are the edge
    assert excluded[BOUNDARY_HALLUCINATED] == 4


def test_uncovered_speech_inside_a_window_excludes_it_unless_it_is_short_or_outside():
    warning = [(4_200_000, 4_600_000)]                                               # inside the 1 s silence after word 9
    windows, excluded = scenario(warnings=warning)
    assert (0, 20) not in spans(windows) and (0, 30) not in spans(windows)
    assert (10, 30) in spans(windows)                                                # starts at 4.65 s: after the span
    assert excluded == counts(duration=5, uncovered=2)
    tolerant, none = scenario(config_with(duration=BAND, exclusion={"uncovered_tolerance_ms": 500}), warnings=warning)
    assert spans(tolerant) == ALL_VALID and none == counts(duration=5)               # a 400 ms span is within the tolerance


def test_an_uncovered_span_that_only_touches_a_window_does_not_overlap_it():
    ends_where_it_begins = [(4_000_000, 4_650_000)]                                  # window (10,30) begins at 4.65 s
    windows, excluded = scenario(warnings=ends_where_it_begins)
    assert (10, 30) in spans(windows) and (0, 20) not in spans(windows) and excluded[UNCOVERED_SPEECH] == 2
    starts_where_it_ends = [(8_450_000, 9_000_000)]                                  # window (0,20) ends at 8.45 s
    windows, excluded = scenario(warnings=starts_where_it_ends)
    assert spans(windows) == [(0, 20), (30, 50)]                                     # (20,40) begins at 8.65 s: inside the span
    assert excluded == counts(duration=5, uncovered=5)


def lower_the_third_utterance(words):                                              # words 20..29 at probability 0.5
    for i in range(20, 30):
        start, end, text, _ = words[i]
        words[i] = (start, end, text, 0.5)


def test_the_asr_floor_is_off_by_default_and_excludes_below_a_mean_probability_when_set():
    windows, excluded = scenario(tweak=lower_the_third_utterance)
    assert spans(windows) == ALL_VALID and excluded == counts(duration=5)             # floor 0: low confidence is eligible
    floor_800 = config_with(duration=BAND, exclusion={"asr_floor_permille": 800})
    windows, excluded = scenario(floor_800, tweak=lower_the_third_utterance)
    assert spans(windows) == [(0, 20), (30, 50)]                                      # every window with that utterance: < 800
    assert excluded == counts(duration=5, floor=5)
    floor_700 = config_with(duration=BAND, exclusion={"asr_floor_permille": 700})
    windows, excluded = scenario(floor_700, tweak=lower_the_third_utterance)
    assert spans(windows) == ALL_VALID and excluded == counts(duration=5)             # (10,30) averages exactly 700: not below


def reference(view, cfg, bounds):
    """A plain double loop: the same rules, written independently of the production loop."""
    words, n = view.words, len(view.words)
    lo, hi = cfg.duration.min_ms * 1000, cfg.duration.max_ms * 1000
    floor_ppm = cfg.exclusion.asr_floor_permille * 1000
    tally = {code: 0 for code in EXCLUSION_CODES}
    valid = []
    for a in bounds:
        if a >= n:
            continue
        before = words[a].start_us - (words[a - 1].end_us if a else 0)
        begin = max(0, words[a].start_us - min(cfg.lattice.max_lead_ms * 1000, max(0, before) // 2))
        for b in bounds:
            if b <= a or words[b - 1].start_us - words[a].start_us > hi:
                continue
            after = (words[b].start_us if b < n else view.duration_us) - words[b - 1].end_us
            finish = min(view.duration_us, words[b - 1].end_us + min(cfg.lattice.max_tail_ms * 1000, max(0, after) // 2))
            overlapping = any(words[i].start_us < words[i - 1].end_us for i in range(a + 1, b))
            covered = any(s < finish and begin < e and e - s > cfg.exclusion.uncovered_tolerance_ms * 1000
                          for s, e in view.uncovered_us)
            flagged = view.halluc[words[a].seg] or view.halluc[words[b - 1].seg]
            if b - a < cfg.exclusion.min_words:
                tally[TOO_FEW_WORDS] += 1
            elif overlapping or finish <= begin:
                tally[INVALID_TIMING] += 1
            elif not lo <= finish - begin <= hi:
                tally[DURATION_OUT_OF_BOUNDS] += 1
            elif flagged:
                tally[BOUNDARY_HALLUCINATED] += 1
            elif covered:
                tally[UNCOVERED_SPEECH] += 1
            elif floor_ppm and sum(w.prob_ppm for w in words[a:b]) < floor_ppm * (b - a):
                tally[ASR_BELOW_FLOOR] += 1
            else:
                valid.append((a, b, begin, finish))
    return valid, tally


def overlap_words(doc, indexes):
    """Start each listed word 80 ms before the previous one ends (its segment grows to hold it)."""
    owners = [seg for seg in doc["segments"] for _ in seg["words"]]
    flat = [w for seg in doc["segments"] for w in seg["words"]]
    for index in indexes:
        word, previous = flat[index], flat[index - 1]
        word["start_us"] = max(previous["start_us"], previous["end_us"] - 80_000)
        owners[index]["start_us"] = min(owners[index]["start_us"], word["start_us"])


def test_the_enumeration_equals_a_plain_double_loop_on_random_documents():
    cfg = config_with(duration={"min_ms": 8000, "max_ms": 25000, "ideal_min_ms": 10000, "ideal_max_ms": 20000},
                      exclusion={"min_words": 12, "uncovered_tolerance_ms": 100, "asr_floor_permille": 940})
    rng = random.Random(2026)
    seen = {code: 0 for code in EXCLUSION_CODES}
    for seed in range(1, 7):
        doc = long_doc(seed=seed, minutes=3)
        for index in rng.sample(range(len(doc["segments"])), 4):
            doc["segments"][index]["flags"] = [HALLUCINATION]
        total = doc["duration_us"]
        doc["warnings"] = [{"code": "UNCOVERED_VAD_SPAN", "start_us": s, "end_us": s + rng.randrange(50_000, 900_000)}
                           for s in (rng.randrange(0, total - 1_000_000) for _ in range(5))]
        overlap_words(doc, rng.sample(range(1, sum(len(seg["words"]) for seg in doc["segments"])), 6))
        view = make_view(doc)
        topic = analyze(view, cfg)
        for level in (1, 2, 3):
            bounds = lattice(view, cfg, topic, level)
            windows, excluded = enumerate_windows(view, cfg, bounds)
            valid, tally = reference(view, cfg, bounds)
            assert [(w.first, w.end, w.start_us, w.end_us) for w in windows] == valid, (seed, level)
            assert excluded == tally, (seed, level)
            assert all(0 <= w.start_us < w.end_us <= view.duration_us for w in windows)
            for code in EXCLUSION_CODES:
                seen[code] += excluded[code]
    assert all(seen[code] > 0 for code in EXCLUSION_CODES)                           # the documents exercise every rule


def test_every_window_meets_the_hard_rules_on_a_real_shaped_document():
    view = make_view(long_doc(seed=9, minutes=10))
    cfg = config()
    windows, _excluded = enumerate_windows(view, cfg, lattice(view, cfg, analyze(view, cfg), 1))
    assert windows
    for w in windows:
        assert 20_000_000 <= w.end_us - w.start_us <= 60_000_000 and w.end - w.first >= 5
