"""S1.3-A: s1.rank, a pure function of (pool document, K) (DECISIONS S1.3-POOL-K, S1.3-CANDIDATE-COUNT)."""

from __future__ import annotations

import copy
import random

import pytest
from selection_helpers import config, long_doc, make_view, synthetic_pool

from factory.backend.selection.pool import PoolInvalid, build_pool, dumps_pool, shared_permille
from factory.backend.selection.rank import InvalidK, Pick, rank_pool

S = 1_000_000


def span(start_s, length_s=30):
    return start_s * S, (start_s + length_s) * S


def spans(*items):
    """``(start_s, score)`` pairs as 30 s candidates."""
    return [(*span(start), score) for start, score in items]


def order(picks):
    return [(p.start_us // S, p.score, p.adjusted_score) for p in picks]


@pytest.mark.parametrize("bad", [0, 6, -1, 100, 5.0, 2.5, True, False, "3", None, [], (3,), 1e9])
def test_k_outside_one_to_five_or_not_an_integer_is_an_invalid_configuration(bad):
    pool = synthetic_pool(spans((0, 300), (200, 200)))
    with pytest.raises(InvalidK) as raised:
        rank_pool(pool, bad)
    assert raised.value.k == bad and isinstance(raised.value, ValueError)


@pytest.mark.parametrize("k", [1, 2, 3, 4, 5])
def test_every_k_from_one_to_five_is_valid(k):
    picks = rank_pool(synthetic_pool(spans((0, 300), (200, 200), (400, 100), (600, 50), (800, 40), (1000, 30))), k)
    assert len(picks) == k and [p.rank for p in picks] == list(range(1, k + 1))


def test_clips_far_apart_are_taken_in_score_order():
    pool = synthetic_pool(spans((0, 300), (200, 200), (400, 100), (600, 50), (800, 40), (1000, 30)))
    picks = rank_pool(pool, 5)
    assert order(picks) == [(0, 300, 300), (200, 200, 200), (400, 100, 100), (600, 50, 50), (800, 40, 40)]
    assert all(isinstance(p, Pick) for p in picks)
    assert [p.candidate_id for p in picks] == [c["id"] for c in pool["candidates"][:5]]
    assert (picks[0].start_us, picks[0].end_us) == span(0)


def test_a_clip_close_to_a_chosen_one_loses_the_proximity_penalty():
    pool = synthetic_pool(spans((0, 300), (35, 290), (200, 200)))           # 5 s after the first one: closer than 90 s
    assert order(rank_pool(pool, 3)) == [(0, 300, 300), (200, 200, 200), (35, 290, 140)]
    far = synthetic_pool(spans((0, 300), (125, 290), (300, 200)))           # 95 s after it: no penalty
    assert order(rank_pool(far, 3)) == [(0, 300, 300), (125, 290, 290), (300, 200, 200)]
    edge = synthetic_pool(spans((0, 300), (120, 290)))                      # a gap of exactly 90 s is not "closer"
    assert order(rank_pool(edge, 2)) == [(0, 300, 300), (120, 290, 290)]
    no_penalty = synthetic_pool(spans((0, 300), (35, 290)), penalty=0)
    assert order(rank_pool(no_penalty, 2)) == [(0, 300, 300), (35, 290, 290)]


def test_the_penalty_applies_once_however_many_clips_are_near():
    pool = synthetic_pool(spans((0, 300), (100, 290), (50, 280)), proximity_ms=200_000, penalty=100)
    picks = rank_pool(pool, 3)
    assert order(picks) == [(0, 300, 300), (100, 290, 190), (50, 280, 180)]       # near two picks: still one penalty


def test_a_clip_overlapping_a_chosen_one_is_skipped():
    pool = synthetic_pool(spans((0, 300), (5, 290), (200, 100)))            # the second shares 25 s of 30 with the first
    assert shared_permille(*span(0), *span(5)) == 833
    assert order(rank_pool(pool, 5)) == [(0, 300, 300), (200, 100, 100)]
    loose = synthetic_pool(spans((0, 300), (5, 290), (200, 100)), overlap=900)
    assert order(rank_pool(loose, 5)) == [(0, 300, 300), (5, 290, 140), (200, 100, 100)]


def test_equal_adjusted_scores_are_ordered_by_start_then_end_then_id():
    pool = synthetic_pool(spans((150, 200), (0, 200), (400, 200)))
    assert [p.start_us // S for p in rank_pool(pool, 3)] == [0, 150, 400]
    shorter = synthetic_pool([(0, 20 * S, 200), (0, 30 * S, 200)], overlap=1000)
    assert [(p.end_us // S) for p in rank_pool(shorter, 2)] == [20, 30]
    # a tie created by the penalty is broken the same way, whatever the raw scores were
    tie = synthetic_pool(spans((1000, 500), (1040, 350), (0, 200)))         # 1040 is near 1000: 350 - 150 = 200 = the third
    assert order(rank_pool(tie, 3)) == [(1000, 500, 500), (0, 200, 200), (1040, 350, 200)]


def test_fewer_candidates_than_k_returns_all_of_them():
    for count in (1, 2, 3, 4):
        pool = synthetic_pool(spans(*[(i * 200, 100 - i) for i in range(count)]))
        assert len(rank_pool(pool, 5)) == count and len(rank_pool(pool, 1)) == 1


def test_the_first_pick_is_the_best_candidate_of_the_pool():
    pool = synthetic_pool(spans((300, 120), (0, 500), (900, 80)))
    assert rank_pool(pool, 1)[0].candidate_id == pool["candidates"][0]["id"]


def test_the_prefix_property_holds_for_every_k_on_random_pools():
    rng = random.Random(2026)
    for _ in range(60):
        count = rng.randrange(1, 13)
        items = []
        for _i in range(count):
            start = rng.randrange(0, 3000)
            length = rng.randrange(20, 61)
            score = rng.choice([s for s in range(-300, 501) if s])
            items.append((start * S, (start + length) * S, score))
        pool = synthetic_pool(sorted(set(items)), proximity_ms=rng.choice([0, 30_000, 90_000, 400_000]),
                              penalty=rng.choice([0, 50, 150, 600]), overlap=rng.choice([1, 250, 600, 1000]))
        full = rank_pool(pool, 5)
        assert rank_pool(pool, 1) == full[:1]
        for k in range(1, 6):
            assert rank_pool(pool, k) == full[:k]
        assert len({p.candidate_id for p in full}) == len(full)


def test_the_prefix_property_holds_on_pools_built_from_transcripts():
    for seed in (1, 2, 3, 4):
        pool = build_pool(make_view(long_doc(seed=seed, minutes=8)), config())
        full = rank_pool(pool, 5)
        assert len(full) == 5 and rank_pool(pool, 1) == full[:1]
        for k in range(1, 6):
            assert rank_pool(pool, k) == full[:k]
        ids = {c["id"]: c for c in pool["candidates"]}
        for pick in full:
            assert ids[pick.candidate_id]["score"] == pick.score
            assert (ids[pick.candidate_id]["start_us"], ids[pick.candidate_id]["end_us"]) == (pick.start_us, pick.end_us)
        for i, a in enumerate(full):
            for b in full[i + 1:]:
                assert shared_permille(a.start_us, a.end_us, b.start_us, b.end_us) <= pool["rank_params"]["overlap_permille"]


def test_ranking_never_changes_the_pool_and_the_pool_never_sees_k():
    pool = build_pool(make_view(long_doc(seed=2, minutes=8)), config())
    before, snapshot = dumps_pool(pool), copy.deepcopy(pool)
    for k in (5, 1, 3, 2, 4):
        rank_pool(pool, k)
        assert dumps_pool(pool) == before and pool == snapshot


def test_a_malformed_pool_is_refused_not_ranked():
    pool = synthetic_pool(spans((0, 300), (200, 200)))
    pool["candidates"][0]["score"] = 1
    with pytest.raises(PoolInvalid):
        rank_pool(pool, 2)
    with pytest.raises(InvalidK):                                          # K is checked before the pool
        rank_pool({"not": "a pool"}, 0)
