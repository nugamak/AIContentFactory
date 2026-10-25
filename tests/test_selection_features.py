"""S1.3-A: the integer features, their reason codes and the score (DECISIONS S1.3-LANG, S1.3-EXCLUSIONS, S1.3-DETERMINISM,
S1.3-A-REVIEW-TRUNCATION).

Every expected number below is worked out by hand from ``configs/selection.toml`` (the comment on each case shows how)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from selection_helpers import (
    HALLUCINATION,
    SCENES_SHA,
    config,
    config_with,
    long_doc,
    make_view,
    timed_doc,
    window_of,
)
from test_selection_cohesion import two_topics

from factory.backend.selection.boundaries import lattice
from factory.backend.selection.cohesion import analyze
from factory.backend.selection.config import FEATURE_NAMES, PENALTY_FEATURES
from factory.backend.selection.features import (
    LEXICAL_FEATURES,
    REASON_CODES,
    SCENES_GATED,
    SCENES_NONE,
    SCENES_USED,
    Scorer,
    _points,
)
from factory.backend.selection.windows import enumerate_windows


def prepared(doc, cfg=None, **view_kw):
    cfg = cfg or config()
    view = make_view(doc, **view_kw)
    return view, cfg, Scorer(view, cfg, analyze(view, cfg))


def run(texts, first=0, end=None, *, cfg=None, gaps=(), **doc_kw):
    """Score the window over words ``[first, end)`` of a transcript that says ``texts``."""
    view, cfg, scorer = prepared(timed_doc(texts, gaps, **doc_kw), cfg)
    return scorer.score(window_of(view, cfg, first, end))


def val(scored, name):
    return dict(scored.features).get(name)


def numbered(n, prefix="w"):
    return [f"{prefix}{i}" for i in range(n)]


def test_every_feature_has_one_reason_code_and_the_order_follows_the_configuration():
    assert tuple(REASON_CODES) == FEATURE_NAMES and len(set(REASON_CODES.values())) == len(FEATURE_NAMES)
    assert set(LEXICAL_FEATURES) <= set(FEATURE_NAMES)
    view = two_topics()
    cfg = config()
    scorer = Scorer(replace(view, scenes_us=(100_000_000, 200_000_000), scenes_sha256=SCENES_SHA), cfg, analyze(view, cfg))
    assert scorer.scenes == SCENES_USED and scorer.lexicon == "en"
    scored = scorer.score(window_of(view, cfg, 1000, 1400))
    assert [name for name, _ in scored.features] == list(FEATURE_NAMES)
    assert all(0 <= value <= 1000 for _name, value in scored.features)


def test_the_pause_features_follow_the_silence_next_to_the_clip():
    scored = run(numbered(20), first_ms=500, tail_ms=2000)          # 500 ms before the first word, 2 s after the last
    assert val(scored, "pause_start") == 500 and val(scored, "pause_end") == 1000      # strong_pause_ms is 1000: 500 / 1000
    assert val(run(numbered(20), first_ms=0, tail_ms=0), "pause_start") == 0


def test_cutting_continuous_speech_is_penalised_but_the_media_edges_cut_nothing():
    inside = run(numbered(40), 10, 30)
    assert val(inside, "no_pause") == 1000                          # both edges in speech without any silence
    assert val(run(numbered(40), 0, 30), "no_pause") == 500         # the media start is free: (0 + 1000) // 2
    assert val(run(numbered(40), 0, 40), "no_pause") == 0
    soft = [0] * 39
    soft[9] = 50                                                    # 50 ms before word 10: half of soft_pause_ms (100)
    assert val(run(numbered(40), 10, 30, gaps=soft), "no_pause") == 750      # (1000 - 500 + 1000) // 2
    soft[9] = 100
    assert val(run(numbered(40), 10, 30, gaps=soft), "no_pause") == 500      # a soft pause cuts nothing: (0 + 1000) // 2


@pytest.mark.parametrize("seconds, expected", [(20, 0), (25, 500), (30, 1000), (37.5, 1000), (45, 1000), (52.5, 500), (60, 0)])
def test_the_duration_fit_is_one_inside_the_ideal_band_and_falls_to_the_hard_limits(seconds, expected):
    view, cfg, scorer = prepared(timed_doc(numbered(40)))
    window = replace(window_of(view, cfg), start_us=0, end_us=round(seconds * 1_000_000))
    assert val(scorer.score(window), "duration_fit") == expected     # ideal 30..45 s, hard 20..60 s


@pytest.mark.parametrize("word_ms, expected", [
    (300, 1000),            # 20 words in 6 s = 3333 mwps: inside 1800..4200
    (600, 925),             # 1666 mwps: 1000 * 1666 // 1800
    (150, 413),             # 6666 mwps: 1000 - 1000 * (6666 - 4200) // 4200
    (2, 0),                 # absurdly fast: 20 words in 40 ms = 500000 mwps: the penalty stops at 0
])
def test_the_pace_value_follows_the_words_per_second_of_the_spoken_span(word_ms, expected):
    assert val(run(numbered(20), word_ms=word_ms), "pace") == expected


def test_dead_air_counts_only_long_gaps_inside_the_clip():
    gaps = [0] * 21
    gaps[5] = gaps[15] = 600                                         # two 600 ms gaps: dead air
    scored = run(numbered(22), gaps=gaps)
    # span 22 * 0.3 + 1.2 = 7.8 s, dead 1.2 s: share 153; (153 - 80) / (400 - 80)
    assert val(scored, "dead_air") == 1000 * 73 // 320 == 228
    gaps[5] = gaps[15] = 450                                         # under dead_air_gap_ms (500): speech, not dead air
    assert val(run(numbered(22), gaps=gaps), "dead_air") == 0
    gaps = [0] * 21
    gaps[5] = 4000                                                   # span 6.6 + 4.0 = 10.6 s: share 377, close to the full 400
    assert val(run(numbered(22), gaps=gaps), "dead_air") == 1000 * (377 - 80) // 320 == 928


@pytest.mark.parametrize("word_ms, expected", [
    (300, 1000),            # 14 words start inside the first 4 s: 3500 mwps, above the 1200 floor
    (1000, 833),            # 4 words: 1000 mwps, 1000 * 1000 // 1200
])
def test_the_opening_density_compares_the_first_seconds_with_the_floor(word_ms, expected):
    assert val(run(numbered(20), word_ms=word_ms), "opening_density") == expected


@pytest.mark.parametrize("text, feature, expected", [
    ("why is this video so long", "hook_question", 1000),            # offset 0
    ("so why is it long", "hook_question", 833),                     # offset 1 of 6: 1000 * 5 // 6
    ("a b c d e why", "hook_question", 166),                         # offset 5: the last one counted
    ("a b c d e f why", "hook_question", 0),                         # offset 6: beyond cue_tokens
    ("do you know this", "hook_question", 1000),                     # a two-word entry
    ("they did you know", "hook_question", 833),                     # the two-word entry "did you" at offset 1
    ("you can do it", "hook_direct", 1000),
    ("so what do you think", "hook_direct", 500),                    # offset 3
    ("here\N{RIGHT SINGLE QUOTATION MARK}s the thing", "hook_direct", 1000),     # a typographic apostrophe is the entry's
    ("never give up", "hook_contrast", 1000),
    ("it is never fine", "hook_contrast", 666),                      # offset 2: 1000 * 4 // 6
    ("nothing to see", "hook_contrast", 0),
])
def test_english_cues_are_graded_by_how_early_they_open_the_clip(text, feature, expected):
    assert val(run(text.split()), feature) == expected


@pytest.mark.parametrize("text, expected", [
    ("5 reasons to quit", 1000),
    ("quit in 5 days", 666),                                         # offset 2
    ("a b c d e 5", 166),                                            # offset 5
    ("a b c d e f 5", 0),                                            # offset 6
    ("orbit12 is fine", 0),                                          # a digit inside a word is not a number
    ("3d printing is fun", 1000),
    ("\N{ARABIC-INDIC DIGIT THREE} reasons", 1000),                  # any Unicode decimal digit
])
def test_a_number_in_the_opening_needs_no_lexicon(text, expected):
    assert val(run(text.split()), "hook_number") == expected
    assert val(run(text.split(), cfg=config()), "hook_number") == val(run(text.split(), language="uz"), "hook_number")


@pytest.mark.parametrize("text, filler, dangling, anaphora", [
    ("um so we start", 1000, 0, 0),                                  # "um" at offset 0
    ("right so we start", 500, 0, 0),                                # "so" at offset 1 of 2
    ("we start so", 0, 0, 0),                                        # "so" at offset 2: beyond filler_tokens
    ("so then we left", 1000, 0, 0),                                 # a filler opening is not also a dangling start
    ("and then we left", 0, 1000, 0),
    ("because we left", 0, 1000, 0),
    ("this is why", 0, 0, 1000),
    ("why is this", 0, 0, 0),                                        # an anaphor only counts as the very first word
    ("yeah we left", 0, 0, 0),
])
def test_filler_dangling_and_anaphora_openings(text, filler, dangling, anaphora):
    scored = run(text.split())
    assert (val(scored, "filler_opening"), val(scored, "dangling_start"), val(scored, "anaphora_opening")) \
        == (filler, dangling, anaphora)


@pytest.mark.parametrize("text, first, end, dangling, closure", [
    ("we went to the", 0, 4, 1000, 0),                               # the last word is an article
    ("we went home", 0, 3, 0, 0),
    ("a b c the d", 0, 4, 1000, 0),                                  # the window ends before "d"
    ("a b c the d", 0, 5, 0, 0),
    ("we tried it and that's why it matters", 0, 8, 0, 833),         # "that's why" then two tokens: 1000 * 10 // 12
    ("so that's why", 0, 3, 0, 1000),
    ("we tried it that's why a b c d e f g h i j k", 0, 16, 0, 83),   # eleven tokens after it: the last one counted
    ("we tried it that's why a b c d e f g h i j k l", 0, 17, 0, 0),  # twelve: beyond end_tokens
    ("in conclusion we won", 0, 4, 0, 833),                          # a two-word entry, two tokens before the end
])
def test_dangling_end_and_closure_cues_look_at_the_end_of_the_clip(text, first, end, dangling, closure):
    scored = run(text.split(), first, end)
    assert (val(scored, "dangling_end"), val(scored, "closure")) == (dangling, closure)


def test_a_call_to_action_counts_only_inside_the_opening_or_the_closing_zone():
    def cta(*at):
        texts = numbered(150)
        for index in at:
            texts[index:index + 2] = ["use", "code"]
        return val(run(texts), "cta")

    # 150 words of 300 ms: the first 10 s hold words 0..33, the last 10 s words 117..149
    assert cta() == 0 and cta(70) == 0                               # the middle of the clip is not inspected
    assert cta(5) == 1000 and cta(140) == 1000
    assert cta(32) == 1000                                           # words 32 and 33: wholly inside the opening zone
    assert cta(33) == 0 and cta(116) == 0                            # straddling a zone edge
    assert val(run(["like", "and", "subscribe", "now"]), "cta") == 1000      # a three-word entry, and a short clip


def test_russian_lexicon_and_case_folding():
    assert val(run("Почему это важно".split(), language="ru"), "hook_question") == 1000
    assert val(run("это важно знать".split(), language="ru"), "anaphora_opening") == 1000
    assert val(run("ну вот смотрите".split(), language="ru"), "filler_opening") == 1000
    assert val(run("и тогда мы пошли".split(), language="ru"), "dangling_start") == 1000
    assert val(run("мы пошли в".split(), language="ru"), "dangling_end") == 1000
    assert val(run("вот почему это важно".split(), language="ru"), "closure") == 1000 * 10 // 12
    assert val(run("подписывайтесь на канал".split(), language="ru"), "cta") == 1000
    assert val(run("вы знали это".split(), language="ru"), "hook_direct") == 1000
    assert val(run("почему это важно".split(), language="en"), "hook_question") == 0      # the English lexicon is not Russian


def test_a_language_without_a_lexicon_keeps_the_structural_features_and_never_fails():
    for language in ("uz", "und", "de"):
        view, cfg, scorer = prepared(timed_doc(["why", "5", "never", "so", "subscribe"] * 10, language=language))
        scored = scorer.score(window_of(view, cfg))
        names = [name for name, _ in scored.features]
        assert scorer.lexicon == "none"
        assert not set(names) & set(LEXICAL_FEATURES)
        assert {"hook_number", "pause_start", "pace", "distinctive", "low_asr", "repetition"} <= set(names)
        assert all(code in REASON_CODES.values() for code, _ in scored.reasons)
    added = config_with(lexicon={"uz": {"interrogatives": ["nima", "qanday"], "cta_phrases": ["obuna bo'ling"]}})
    view, cfg, scorer = prepared(timed_doc("nima uchun bu muhim".split(), language="uz"), added)
    assert scorer.lexicon == "uz" and val(scorer.score(window_of(view, cfg)), "hook_question") == 1000
    assert val(scorer.score(window_of(view, cfg)), "closure") == 0        # a listed language: absent entries just never match


def test_the_topic_features_are_absent_without_topic_structure():
    short = run(numbered(30))
    assert val(short, "topic_boundary") is None and val(short, "cohesion") is None       # under two blocks: nothing to say
    medium = run(numbered(50))
    assert val(medium, "topic_boundary") is None and val(medium, "cohesion") == 0        # two blocks, no peak, nothing inside


def test_the_topic_boundary_and_the_cohesion_follow_the_topic_structure():
    view = two_topics()
    cfg = config()
    topic = analyze(view, cfg)
    scorer = Scorer(view, cfg, topic)
    snap = 5_000_000
    index = {w.start_us: i for i, w in enumerate(view.words)}
    peak_words = [index[time_us] for time_us, _depth in topic.peaks]
    assert len(peak_words) >= 2

    def edge(boundary):
        time_us = view.words[boundary].start_us if boundary < len(view.words) else view.duration_us
        return 1000 - min(1000, 1000 * topic.peak_distance_us(time_us) // snap)

    for first, end in ((900, 1200), (1200, 1500), (600, 900), (1000, 1400)):
        scored = scorer.score(window_of(view, cfg, first, end))
        assert val(scored, "topic_boundary") == (edge(first) + edge(end)) // 2
    on_peaks = scorer.score(window_of(view, cfg, peak_words[0], peak_words[-1]))
    assert val(on_peaks, "topic_boundary") == 1000                      # both edges exactly at a topic peak
    far = [b for b in range(0, len(view.words), 7) if topic.peak_distance_us(view.words[b].start_us) >= snap]
    assert len(far) >= 2
    assert val(scorer.score(window_of(view, cfg, far[0], far[-1])), "topic_boundary") == 0
    one_edge = scorer.score(window_of(view, cfg, far[0], 1200))        # 1200 is the switch: the deepest peak
    assert val(one_edge, "topic_boundary") == 500

    within = scorer.score(window_of(view, cfg, 0, 600))
    across = scorer.score(window_of(view, cfg, 1000, 1400))
    assert val(within, "cohesion") == min(1000, 1000 * topic.inner_cohesion(0, 600) // 400)       # full at 400 per mille
    assert val(across, "cohesion") == min(1000, 1000 * topic.inner_cohesion(1000, 1400) // 400)
    strict = config_with(cohesion={"cohesion_full_permille": 1000})             # no saturation: the raw similarity
    scorer = Scorer(view, strict, analyze(view, strict))
    within = scorer.score(window_of(view, strict, 0, 600))
    across = scorer.score(window_of(view, strict, 1000, 1400))
    assert val(within, "cohesion") == topic.inner_cohesion(0, 600) and val(within, "cohesion") > val(across, "cohesion")


def test_distinctive_terms_come_from_the_rarity_of_the_words_in_this_transcript():
    words = []
    for block in range(40):                                          # 40 blocks: three common words, 17 that occur once
        words += ["alpha", "beta", "gamma"] + [f"uniq{block}x{i}" for i in range(17)]
    view, cfg, scorer = prepared(timed_doc(words))
    # a once-only term: (40 // 1).bit_length() = 6 bits; (6 - ok 3) = 3 of the possible 4; the five rarest terms count
    assert val(scorer.score(window_of(view, cfg, 0, 20)), "distinctive") == 1000 * (5 * 3) // (5 * 4) == 750
    assert val(scorer.score(window_of(view, cfg, 0, 5)), "distinctive") == 1000 * (2 * 3) // (5 * 4) == 300
    assert val(scorer.score(window_of(view, cfg, 0, 3)), "distinctive") == 0         # only pseudo-stopwords
    wide = config_with(rarity={"ok_bits": 3, "full_bits": 5})
    view2, cfg2, scorer2 = prepared(timed_doc(words), wide)
    assert val(scorer2.score(window_of(view2, cfg2, 0, 20)), "distinctive") == 1000             # each term capped at full_bits


@pytest.mark.parametrize("prob, expected", [
    (0.95, 0),                                                        # above ok_permille (900)
    (0.8, 333),                                                       # mean 800: (900 - 800) / 300
    (0.5, 1000),                                                      # mean 500: 400 / 300, capped
])
def test_low_asr_confidence_scales_with_the_mean_word_probability(prob, expected):
    assert val(run(numbered(20), prob=prob), "low_asr") == expected


def test_a_share_of_low_probability_words_is_penalised_even_when_the_mean_is_fine():
    probs = [0.45, 0.45] + [0.99] * 18                                # 2 of 20 words below 500: share 100; mean 936
    assert val(run(numbered(20), prob=probs), "low_asr") == 1000 * (100 - 50) // (250 - 50) == 250
    probs = [0.45] * 6 + [0.99] * 14                                  # share 300 (full above 250); mean 0.8 -> 333
    assert val(run(numbered(20), prob=probs), "low_asr") == 1000


def test_hallucinated_words_inside_a_clip_are_a_graded_penalty():
    clean = timed_doc(numbered(40), seg_words=10)
    view, cfg, scorer = prepared(clean)
    assert val(scorer.score(window_of(view, cfg)), "hallucination") == 0
    flagged = timed_doc(numbered(40), seg_words=10, seg_flags={1: [HALLUCINATION]})       # 10 of 40 words: 250 > 100
    view, cfg, scorer = prepared(flagged)
    assert val(scorer.score(window_of(view, cfg)), "hallucination") == 1000
    small = timed_doc(numbered(100), seg_words=5, seg_flags={7: [HALLUCINATION]})         # 5 of 100 words: 50 of 100
    view, cfg, scorer = prepared(small)
    assert val(scorer.score(window_of(view, cfg)), "hallucination") == 500


def test_scene_alignment_is_optional_gated_by_density_and_graded_by_distance():
    texts = numbered(190)                                             # a media of exactly 60 s
    view, cfg, _ = prepared(timed_doc(texts, first_ms=1000, tail_ms=2000))
    assert view.duration_us == 60_000_000

    def scored(cuts):
        scorer = Scorer(replace(view, scenes_us=tuple(cuts), scenes_sha256=SCENES_SHA if cuts else None), cfg,
                        analyze(view, cfg))
        window = replace(window_of(view, cfg), start_us=10_000_000, end_us=40_000_000)
        return scorer, scorer.score(window)

    scorer, result = scored([])
    assert scorer.scenes == SCENES_NONE and val(result, "scene_alignment") is None
    scorer, result = scored([10_000_000, 40_200_000])                 # 0 ms off, 200 ms off of 400
    assert scorer.scenes == SCENES_USED and val(result, "scene_alignment") == (1000 + 500) // 2
    scorer, result = scored([5_000_000, 30_000_000])                  # far from both edges
    assert val(result, "scene_alignment") == 0
    scorer, result = scored([10_000_000, 20_000_000, 30_000_000, 40_000_000])      # four cuts a minute: allowed
    assert scorer.scenes == SCENES_USED and val(result, "scene_alignment") == 1000
    scorer, result = scored([10_000_000, 20_000_000, 30_000_000, 40_000_000, 50_000_000])     # five: no information
    assert scorer.scenes == SCENES_GATED and val(result, "scene_alignment") is None
    assert "SCENE_ALIGNED" not in [code for code, _ in result.reasons]


def test_the_intro_and_outro_zones_penalise_the_share_of_the_clip_inside_them():
    view, cfg, scorer = prepared(timed_doc(numbered(320), first_ms=1000, tail_ms=3000))
    assert view.duration_us == 100_000_000                            # intro: 0..30 s, outro: 55..100 s

    def zones(start_s, end_s):
        window = replace(window_of(view, cfg, 0, 100), start_us=start_s * 1_000_000, end_us=end_s * 1_000_000)
        result = scorer.score(window)
        return val(result, "intro_zone"), val(result, "outro_zone")

    assert zones(10, 40) == (666, 0)                                  # 20 of 30 s inside the intro
    assert zones(30, 60) == (0, 166)                                  # 5 of 30 s inside the outro
    assert zones(40, 70) == (0, 500)
    assert zones(60, 90) == (0, 1000)
    off = config_with(zones={"intro_ms": 0, "outro_ms": 0})
    view, cfg, scorer = prepared(timed_doc(numbered(320), first_ms=1000, tail_ms=3000), off)
    window = replace(window_of(view, cfg), start_us=0, end_us=30_000_000)
    assert (val(scorer.score(window), "intro_zone"), val(scorer.score(window), "outro_zone")) == (0, 0)


def test_a_looping_ngram_is_penalised_by_its_share_of_the_clip():
    loop = ["aa", "bb", "cc"] * 7
    texts = numbered(40) + loop[:20]                                  # 40 distinct words, then a 3-word loop
    view, cfg, scorer = prepared(timed_doc(texts))
    # the loop's trigrams repeat from its sixth word on: 15 flagged words of 60 = 250; (250 - 100) / (350 - 100)
    assert val(scorer.score(window_of(view, cfg, 0, 60)), "repetition") == 600
    assert val(scorer.score(window_of(view, cfg, 40, 60)), "repetition") == 1000       # 15 of 20
    assert val(scorer.score(window_of(view, cfg, 0, 40)), "repetition") == 0
    assert scorer.rep_prefix[-1] == 15


def test_an_ngram_repeats_only_within_the_configured_distance():
    def flags(distance):
        texts = numbered(120)
        texts[0:3] = ["aa", "bb", "cc"]
        texts[distance:distance + 3] = ["aa", "bb", "cc"]
        return prepared(timed_doc(texts))[2].rep_prefix[-1]

    assert flags(61) == 0                                             # the second trigram ends 61 words after the first
    assert flags(60) == 1                                             # window_words = 60: exactly 60 still counts
    assert flags(40) == 1


def test_points_round_toward_zero_for_both_signs():
    assert _points(100, 333) == 33 and _points(-100, 333) == -33
    assert _points(-120, 999) == -119 and _points(90, 1000) == 90 and _points(-1000, 1) == -1
    assert _points(999, 1) == 0 and _points(-999, 1) == 0
    assert _points(0, 500) == 0 and _points(-80, 0) == 0


@pytest.mark.parametrize("weight, value, points, floored", [
    (-120, 999, -119, -120),         # p = -119880
    (-1, 1, 0, -1),                  # p = -1
    (-150, 333, -49, -50),           # p = -49950
    (-7, 999, -6, -7),               # p = -6993
    (-999, 999, -998, -999),         # p = -998001
    (-1000, 1, -1, -1),              # p = -1000: divisible, the two agree
])
def test_a_negative_non_divisible_product_is_truncated_toward_zero_not_floored(weight, value, points, floored):
    assert _points(weight, value) == points
    assert (weight * value) // 1000 == floored                        # what plain Python floor division would give
    assert _points(weight, value) == -_points(-weight, value)          # a penalty mirrors the bonus of the same size


def test_points_are_the_sign_times_the_truncated_magnitude_for_every_weight_and_value():
    for weight in range(-1000, 1001, 37):
        for value in range(0, 1001, 41):
            product = weight * value
            assert _points(weight, value) == (1 if product >= 0 else -1) * (abs(product) // 1000), (weight, value)


def test_a_truncated_penalty_reaches_the_reasons_and_the_score():
    scored = run(numbered(20), prob=0.8)                                # low_asr 333 at weight -120: p = -39960
    assert val(scored, "low_asr") == 333
    assert dict(scored.reasons)["LOW_ASR_CONFIDENCE"] == -39            # floor division would have made it -40
    assert scored.score == sum(points for _code, points in scored.reasons)


def test_the_score_is_the_sum_of_its_reasons_which_are_ordered_and_never_zero():
    view = make_view(long_doc(seed=4, minutes=6))
    cfg = config()
    scorer = Scorer(view, cfg, analyze(view, cfg))
    windows, _ = enumerate_windows(view, cfg, lattice(view, cfg, analyze(view, cfg), 1))
    assert windows
    for window in windows:
        scored = scorer.score(window)
        assert scored.score == sum(points for _code, points in scored.reasons)
        assert all(points != 0 for _code, points in scored.reasons)
        assert list(scored.reasons) == sorted(scored.reasons, key=lambda r: (-abs(r[1]), r[0]))
        assert len({code for code, _ in scored.reasons}) == len(scored.reasons)
        values = dict(scored.features)
        for name in FEATURE_NAMES:
            if name in values:
                weight = getattr(cfg.weights, name)
                assert (weight < 0) == (name in PENALTY_FEATURES) or weight == 0


def test_equal_effects_are_ordered_by_reason_code():
    scored = run(numbered(20), first_ms=1000, tail_ms=1000)           # both pauses are exactly full
    pauses = [r for r in scored.reasons if r[0] in ("PAUSE_START", "PAUSE_END")]
    assert pauses == [("PAUSE_END", 90), ("PAUSE_START", 90)]


def test_scoring_is_repeatable_and_independent_of_the_order_of_the_windows():
    view = make_view(long_doc(seed=2, minutes=5))
    cfg = config()
    topic = analyze(view, cfg)
    windows, _ = enumerate_windows(view, cfg, lattice(view, cfg, topic, 2))
    forward = [Scorer(view, cfg, topic).score(w) for w in windows]
    scorer = Scorer(view, cfg, topic)
    backward = [scorer.score(w) for w in reversed(windows)][::-1]
    assert forward == backward and forward == [scorer.score(w) for w in windows]


def test_apostrophes_in_the_transcript_and_in_the_lexicon_meet_in_one_form():
    plain = val(run(["you're", "right"]), "hook_direct")
    typographic = val(run(["you\N{RIGHT SINGLE QUOTATION MARK}re", "right"]), "hook_direct")
    assert plain == typographic == 1000
