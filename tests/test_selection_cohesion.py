"""S1.3-A: the integer TextTiling topic signal and the word rarity (DECISIONS S1.3-LANG, S1.3-DETERMINISM)."""

from __future__ import annotations

from selection_helpers import build_doc, config, config_with, long_doc, make_view

from factory.backend.selection.cohesion import analyze

BLOCK_S = 6.0                        # 20 words of 300 ms


def two_topics(words_each: int = 1200, language: str = "en"):
    """Two vocabularies of 200 words each (a term in a topic block is in about 10% of all blocks, below the 15% that
    would make it a pseudo-stopword, as content words are in real speech)."""
    a = [f"orbit{(i * 37) % 200}" for i in range(words_each)]
    b = [f"engine{(i * 37) % 200}" for i in range(words_each)]
    return make_view(build_doc([(0, " ".join(a + b))], language=language))


def test_a_topic_peak_sits_at_the_switch_between_two_vocabularies():
    view = two_topics()
    topic = analyze(view, config())
    assert topic.blocks == 120 and topic.peaks
    switch_us = view.words[1200].start_us
    nearest = min(abs(t - switch_us) for t, _depth in topic.peaks)
    assert nearest <= 2 * 6_000_000 and topic.peak_distance_us(switch_us) == nearest


def test_a_topic_peak_is_a_real_valley_never_a_flat_stretch():
    for view in (two_topics(), make_view(long_doc(seed=3, minutes=10))):
        topic = analyze(view, config())
        assert topic.peaks and all(depth > 0 for _time, depth in topic.peaks)
        assert [t for t, _depth in topic.peaks] == sorted({t for t, _depth in topic.peaks})
    flat = make_view(build_doc([(0, " ".join(f"word{i % 7}x" for i in range(2000)))]))
    assert analyze(flat, config()).peaks == ()                         # one repeating vocabulary: nowhere to cut


def test_pseudo_stopwords_come_from_the_document_not_from_a_language_list():
    words = []
    for block in range(40):                                  # 40 blocks: three words in every block, the rest unique
        words += ["alpha", "beta", "gamma"] + [f"uniq{block}x{i}" for i in range(17)]
    view = make_view(build_doc([(0, " ".join(words))]))
    topic = analyze(view, config())
    assert {"alpha", "beta", "gamma"} <= topic.stop and not any(t.startswith("uniq") for t in topic.stop)
    assert all(topic.rarity_bits(t) == 0 for t in ("alpha", "beta", "gamma", "zz", "unknown"))
    assert topic.rarity_bits("uniq3x4") == (40 // 1).bit_length() == 6
    russian = make_view(build_doc([(0, " ".join(w.replace("alpha", "привет") for w in words))], language="ru"))
    assert "привет" in analyze(russian, config()).stop


def test_inner_cohesion_averages_the_gaps_between_the_blocks_wholly_inside_a_window():
    topic = analyze(two_topics(), config())
    assert topic.inner_cohesion(0, 30) is None                       # one block and a bit: no gap inside
    assert topic.inner_cohesion(0, 39) is None                       # one block wholly inside
    inside = topic.inner_cohesion(0, 600)                            # blocks 0..29, within the first topic
    across = topic.inner_cohesion(1000, 1400)                        # blocks 50..69, straddling the switch
    assert inside is not None and across is not None and inside > across
    assert topic.inner_cohesion(21, 80) == (topic.pref_sim[3] - topic.pref_sim[2]) // 1   # blocks 2 and 3 only


def test_a_short_transcript_has_no_topic_structure_and_never_fails():
    for words in (0, 5, 20, 45, 60):
        view = make_view(build_doc([(0, " ".join(f"w{i}" for i in range(words)))] if words else [(0, "x")]))
        topic = analyze(view, config())
        assert topic.peaks == () or words >= 60
        assert topic.peak_distance_us(1) in (None,) or topic.peaks
    empty = analyze(make_view(build_doc([(0, "one")])), config())
    assert empty.blocks == 0 and empty.sim == () and empty.peaks == () and empty.peak_distance_us(5) is None


def test_the_analysis_is_repeatable_and_follows_its_configuration():
    view = make_view(long_doc(seed=3, minutes=10))
    first, second = analyze(view, config()), analyze(view, config())
    assert first == second and first.peaks
    coarser = analyze(view, config_with(cohesion={"block_words": 40}))
    assert coarser.blocks == len(view.words) // 40 and coarser.block_words == 40
    loose = analyze(view, config_with(cohesion={"df_stop_permille": 1000}))     # only a term in EVERY block is a stopword
    assert len(loose.stop) <= len(first.stop)
    assert all(0 <= s <= 1000 for s in first.sim)
