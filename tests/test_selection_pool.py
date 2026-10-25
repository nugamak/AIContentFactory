"""S1.3-A: the candidate pool document, its identity, its immutability and its strict validator (DECISIONS S1.3-POOL-ID,
S1.3-POOL-ID-RANK, S1.3-POOL-IMMUTABLE, S1.3-POOL-K, S1.3-CANDIDATE-COUNT, S1.3-SCENES, S1.3-LANG, S1.3-EXCLUSIONS,
S1.3-A-REVIEW-FLOOR, S1.3-TEXT)."""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import random
import unicodedata

import pytest
from selection_helpers import (
    HALLUCINATION,
    SCENES_SHA,
    T_SHA,
    build_doc,
    config,
    config_with,
    doc_from_words,
    long_doc,
    make_view,
    synthetic_pool,
)
from test_selection_windows import overlap_words

from factory.backend.selection.boundaries import lattice
from factory.backend.selection.cohesion import analyze
from factory.backend.selection.config import ALGO_VERSION, RANK_VERSION, SelectionConfig, SelectionConfigError
from factory.backend.selection.features import LEXICAL_FEATURES
from factory.backend.selection.pool import (
    LABEL_WORDS,
    NoEligibleCandidates,
    PoolInvalid,
    build_pool,
    dumps_pool,
    loads_pool,
    pool_candidate_id,
    pool_identity,
    pool_sha256,
    shared_permille,
    validate_pool,
)
from factory.backend.selection.windows import EXCLUSION_CODES, enumerate_windows

SMALL_BAND = {"min_ms": 7000, "max_ms": 14000, "ideal_min_ms": 8000, "ideal_max_ms": 12000}
TOP_KEYS = {"schema", "time_domain", "algo", "config_sha256", "pool_identity", "language", "duration_us", "inputs",
            "rank_params", "stats", "candidates"}


def pool_of(seed=6, minutes=6, cfg=None, **doc_kw):
    return build_pool(make_view(long_doc(seed=seed, minutes=minutes, **doc_kw)), cfg or config())


def all_keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from all_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from all_keys(inner)


def test_a_pool_is_canonical_json_with_exactly_the_documented_keys():
    view = make_view(long_doc(seed=6, minutes=6))
    cfg = config()
    pool = build_pool(view, cfg)
    assert set(pool) == TOP_KEYS
    assert (pool["schema"], pool["time_domain"], pool["algo"]) == (1, "SOURCE", ALGO_VERSION)
    assert pool["config_sha256"] == cfg.identity() and pool["language"] == "en" and pool["duration_us"] == view.duration_us
    assert pool["inputs"] == {"transcript_sha256": T_SHA, "scenes_sha256": None}
    assert pool["rank_params"] == {"algo": "s1.rank/1", "overlap_permille": 250, "proximity_ms": 90_000,
                                   "proximity_penalty": 150}
    data = dumps_pool(pool)
    assert data == json.dumps(pool, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    assert loads_pool(data) == pool and pool_sha256(pool) == hashlib.sha256(data).hexdigest()
    assert b"\n" not in data and b": " not in data and b", " not in data
    unwanted = {"k", "K", "requested", "requested_candidates", "job_id", "run_id", "elapsed_ms", "created_at", "seconds"}
    assert not unwanted & set(all_keys(pool))                           # no K, no database id, no timing


def test_the_pool_does_not_take_the_requested_number_of_clips():
    assert list(inspect.signature(build_pool).parameters) == ["view", "cfg"]
    first = dumps_pool(pool_of())
    assert dumps_pool(pool_of()) == first                               # nothing outside (view, cfg) can reach the bytes


def test_the_identities_follow_the_documented_formulas():
    pool = pool_of()
    cfg = config()
    expected = hashlib.sha256(json.dumps(
        {"kind": "s1.select.pool", "v": 1, "algo": "s1.select/1", "rank_algo": "s1.rank/1",
         "config_sha256": cfg.identity(), "transcript_sha256": T_SHA, "scenes_sha256": None},
        sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    assert pool["pool_identity"] == expected == pool_identity(algo=ALGO_VERSION, rank_algo=RANK_VERSION,
                                                              config_sha256=cfg.identity(), transcript_sha256=T_SHA,
                                                              scenes_sha256=None)
    assert pool["rank_params"]["algo"] == RANK_VERSION == "s1.rank/1" and pool["algo"] == ALGO_VERSION
    for cand in pool["candidates"]:
        text = json.dumps(["s1.select.candidate", 1, expected, cand["start_us"], cand["end_us"]], separators=(",", ":"))
        assert cand["id"] == hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
        assert cand["id"] == pool_candidate_id(expected, cand["start_us"], cand["end_us"])


def test_a_frozen_payload_reproduces_an_old_pool_after_the_configuration_file_has_changed():
    view = make_view(long_doc(seed=6, minutes=6))
    cfg = config()
    frozen, recorded = cfg.payload(), cfg.identity()
    original = dumps_pool(build_pool(view, cfg))
    edited = config_with(weights={"pause_start": 11})                       # someone edits configs/selection.toml
    assert dumps_pool(build_pool(view, edited)) != original                 # a new file means a new pool identity ...
    restored = SelectionConfig.from_payload(frozen, expected_sha256=recorded)
    assert dumps_pool(build_pool(view, restored)) == original               # ... the frozen VALUE still gives the old bytes
    with pytest.raises(SelectionConfigError):                               # a payload other than the recorded one is refused
        SelectionConfig.from_payload(edited.payload(), expected_sha256=recorded)


def test_the_identity_commits_to_both_algorithms():
    base = dict(config_sha256="c" * 64, transcript_sha256=T_SHA, scenes_sha256=None)
    identities = {pool_identity(algo=algo, rank_algo=rank, **base)
                  for algo in ("s1.select/1", "s1.select/2") for rank in ("s1.rank/1", "s1.rank/2")}
    assert len(identities) == 4                                         # a new select OR rank algorithm is a new pool
    pool = pool_of()
    pool["rank_params"]["algo"] = "s1.rank/2"
    with pytest.raises(PoolInvalid) as raised:
        validate_pool(pool)
    assert any("pool_identity does not match" in problem for problem in raised.value.problems)


def test_the_identity_follows_every_input_and_the_configuration():
    doc = long_doc(seed=6, minutes=6)
    base = build_pool(make_view(doc), config())
    other_transcript = build_pool(make_view(doc, transcript_sha="c" * 64), config())
    other_config = build_pool(make_view(doc), config_with(weights={"pause_start": 91}))
    assert len({base["pool_identity"], other_transcript["pool_identity"], other_config["pool_identity"]}) == 3
    ids = [{c["id"] for c in pool["candidates"]} for pool in (base, other_transcript, other_config)]
    assert ids[0].isdisjoint(ids[1]) and ids[0].isdisjoint(ids[2])    # a candidate id belongs to ONE pool


def test_scenes_are_optional_and_enter_the_identity_only_when_a_scene_input_is_supplied():
    doc = long_doc(seed=6, minutes=6)
    cfg = config()
    none = build_pool(make_view(doc), cfg)
    explicit_none = build_pool(make_view(doc, scenes=(), scenes_sha=None), cfg)
    assert dumps_pool(none) == dumps_pool(explicit_none)
    assert none["inputs"]["scenes_sha256"] is None and none["stats"]["scenes"] == "none"
    assert all("scene_alignment" not in c["features"] for c in none["candidates"])

    used = build_pool(make_view(doc, scenes=(60_000_000, 150_000_000), scenes_sha=SCENES_SHA), cfg)
    assert used["inputs"]["scenes_sha256"] == SCENES_SHA and used["stats"]["scenes"] == "used"
    assert used["pool_identity"] != none["pool_identity"]
    assert all("scene_alignment" in c["features"] for c in used["candidates"])
    again = build_pool(make_view(doc, scenes=(60_000_000, 150_000_000), scenes_sha="b" * 64), cfg)
    assert again["pool_identity"] not in (used["pool_identity"], none["pool_identity"])

    dense = tuple(range(1_000_000, 300_000_000, 2_000_000))              # 30 cuts a minute: no information
    gated = build_pool(make_view(doc, scenes=dense, scenes_sha=SCENES_SHA), cfg)
    assert gated["stats"]["scenes"] == "gated" and gated["inputs"]["scenes_sha256"] == SCENES_SHA
    assert all("scene_alignment" not in c["features"] for c in gated["candidates"])
    assert gated["pool_identity"] != none["pool_identity"]               # the input still identifies the pool
    for pool in (none, used, gated):
        validate_pool(pool)


def test_a_language_without_a_lexicon_builds_a_pool_from_the_structural_features():
    pool = pool_of(language="uz")
    assert pool["language"] == "uz" and pool["stats"]["lexicon"] == "none"
    for cand in pool["candidates"]:
        assert not set(cand["features"]) & set(LEXICAL_FEATURES) and cand["reasons"]
    validate_pool(pool)
    unknown = pool_of(language="und")
    assert unknown["stats"]["lexicon"] == "none"


def lexical_doc(language, opener):
    """Twelve utterances of ten words that each open with the same hook phrase, one second apart."""
    parts = [(1.0, f"{opener} signal{i} {' '.join(f'topic{i}x{j}' for j in range(8))}") for i in range(12)]
    return build_doc(parts, language=language)


@pytest.mark.parametrize("language, opener, code", [("en", "why", "HOOK_QUESTION"), ("ru", "почему", "HOOK_QUESTION")])
def test_english_and_russian_lexical_features_reach_the_pool(language, opener, code):
    cfg = config_with(duration=SMALL_BAND)
    pool = build_pool(make_view(lexical_doc(language, opener)), cfg)
    assert pool["stats"]["lexicon"] == language
    assert any(code in [r["code"] for r in c["reasons"]] for c in pool["candidates"])
    assert all("hook_question" in c["features"] for c in pool["candidates"])
    plain = build_pool(make_view(lexical_doc(language, "zzzz")), cfg)
    assert not any(code in [r["code"] for r in c["reasons"]] for c in plain["candidates"])


def noisy_doc(seed=3, minutes=5):
    """A document that triggers every hard exclusion somewhere: flagged segments, uncovered spans, overlapping words."""
    rng = random.Random(seed)
    doc = long_doc(seed=seed, minutes=minutes)
    for index in rng.sample(range(len(doc["segments"])), 4):
        doc["segments"][index]["flags"] = [HALLUCINATION]
    total = doc["duration_us"]
    doc["warnings"] = [{"code": "UNCOVERED_VAD_SPAN", "start_us": s, "end_us": s + rng.randrange(50_000, 900_000)}
                       for s in (rng.randrange(0, total - 1_000_000) for _ in range(6))]
    overlap_words(doc, rng.sample(range(1, sum(len(seg["words"]) for seg in doc["segments"])), 5))
    return doc


def test_the_hard_exclusions_are_counted_in_the_pool_stats_for_the_lattice_level_that_was_used():
    cfg = config_with(duration={"min_ms": 8000, "max_ms": 25000, "ideal_min_ms": 10000, "ideal_max_ms": 20000},
                      exclusion={"min_words": 12, "uncovered_tolerance_ms": 100})
    view = make_view(noisy_doc())
    pool = build_pool(view, cfg)
    stats = pool["stats"]
    assert set(stats["excluded"]) == set(EXCLUSION_CODES)
    bounds = lattice(view, cfg, analyze(view, cfg), stats["boundary_level"])
    windows, counts = enumerate_windows(view, cfg, bounds)
    assert stats["excluded"] == counts and stats["windows"] == len(windows) and stats["boundaries"] == len(bounds)
    assert all(count > 0 for code, count in counts.items() if code != "ASR_BELOW_FLOOR")   # every structural rule fires
    assert counts["ASR_BELOW_FLOOR"] == 0                               # the reserved counter (S1.3-A-REVIEW-FLOOR)
    validate_pool(pool)


def test_nothing_eligible_raises_before_any_pool_exists():
    with pytest.raises(NoEligibleCandidates) as short:
        build_pool(make_view(build_doc([(0, "just a few words here")])), config())
    assert short.value.code == "NO_ELIGIBLE_CANDIDATES" and "NO_ELIGIBLE_CANDIDATES" in str(short.value)
    assert set(short.value.excluded) == set(EXCLUSION_CODES)
    assert short.value.excluded["TOO_FEW_WORDS"] + short.value.excluded["DURATION_OUT_OF_BOUNDS"] > 0
    doc = long_doc(seed=6, minutes=6)
    for seg in doc["segments"]:
        seg["flags"] = [HALLUCINATION]                                  # every first and last word is a suspect
    with pytest.raises(NoEligibleCandidates) as flagged:
        build_pool(make_view(doc), config())
    assert flagged.value.excluded["BOUNDARY_HALLUCINATED"] > 0
    empty = make_view(doc_from_words([], duration_us=60_000_000))
    with pytest.raises(NoEligibleCandidates):
        build_pool(empty, config())


def test_low_asr_confidence_is_only_a_penalty_and_a_hard_floor_cannot_be_configured():
    doc = build_doc([(1.0, " ".join(f"word{i}x{j}" for j in range(12)), 0.4) for i in range(10)])    # every word at 0.4
    cfg = config_with(duration=SMALL_BAND)
    pool = build_pool(make_view(doc), cfg)                              # floor 0: eligible, penalised
    assert pool["candidates"] and pool["stats"]["excluded"]["ASR_BELOW_FLOOR"] == 0
    for cand in pool["candidates"]:
        assert dict((r["code"], r["points"]) for r in cand["reasons"])["LOW_ASR_CONFIDENCE"] < 0
    with pytest.raises(SelectionConfigError, match="asr_floor_permille"):
        config_with(duration=SMALL_BAND, exclusion={"asr_floor_permille": 500})


def test_a_transcript_without_pauses_widens_the_lattice_to_the_block_grid():
    continuous = build_doc([(0.0, " ".join(f"w{i}" for i in range(400)))])          # 120 s of speech without a pause
    pool = build_pool(make_view(continuous), config())
    assert pool["stats"]["boundary_level"] == 3
    assert {c["boundary"]["start"] for c in pool["candidates"]} <= {"MEDIA_EDGE", "GRID"}
    paused = pool_of()
    assert paused["stats"]["boundary_level"] == 1
    forced = pool_of(cfg=config_with(lattice={"fallback_min_windows": 100_000}))
    assert forced["stats"]["boundary_level"] == 3 and forced["stats"]["windows"] >= paused["stats"]["windows"]


def test_the_pool_keeps_distinct_candidates_in_the_canonical_order():
    for threshold, size in ((250, 30), (100, 30), (1000, 12), (250, 3)):
        cfg = config_with(pool={"size": size, "max_shared_permille": threshold})
        pool = pool_of(cfg=cfg)
        cands = pool["candidates"]
        assert 1 <= len(cands) <= size and pool["stats"]["pool_size"] == len(cands)
        assert pool["rank_params"]["overlap_permille"] == threshold
        keys = [(-c["score"], c["start_us"], c["end_us"], c["id"]) for c in cands]
        assert keys == sorted(keys) and len(set(keys)) == len(keys)
        for i, a in enumerate(cands):
            for b in cands[i + 1:]:
                assert shared_permille(a["start_us"], a["end_us"], b["start_us"], b["end_us"]) <= threshold
        validate_pool(pool)


def test_the_overlap_of_two_spans_is_measured_against_the_shorter_one():
    assert shared_permille(0, 100, 100, 200) == 0 and shared_permille(0, 100, 200, 300) == 0
    assert shared_permille(0, 100, 50, 150) == 500 and shared_permille(0, 100, 0, 100) == 1000
    assert shared_permille(0, 1000, 100, 200) == 1000                   # the short span lies wholly inside the long one
    assert shared_permille(0, 1000, 900, 1100) == 1000 * 100 // 200


def test_equal_scores_are_ordered_by_start_then_end_and_the_earliest_wins_a_duplicate():
    doc = build_doc([(1.0, "alpha beta gamma delta epsilon zeta eta theta iota kappa")] * 14)
    cfg = config_with(duration=SMALL_BAND, zones={"intro_ms": 0, "outro_ms": 0})
    pool = build_pool(make_view(doc), cfg)
    scores = [c["score"] for c in pool["candidates"]]
    tied = [c for c in pool["candidates"] if c["score"] == scores[0]]
    assert len(tied) >= 3                                               # identical utterances: identical scores
    assert [c["start_us"] for c in tied] == sorted(c["start_us"] for c in tied)
    assert (tied[0]["first_word"], tied[0]["last_word"] + 1) == (0, 30)  # of the overlapping equals, the earliest is kept
    assert not any(c["first_word"] == 10 for c in pool["candidates"] if c["last_word"] + 1 == 40)


def test_labels_are_sanitised_and_shortened_transcript_text():
    words = [(i * 300_000, i * 300_000 + 250_000, text, 0.95) for i, text in enumerate(
        ["Hi\x00‮there\n", "\ttab\x07bell", "x" * 300] + [f"word{i}" for i in range(80)])]
    doc = doc_from_words(words, duration_us=84 * 300_000)
    cfg = config_with(duration={"min_ms": 5000, "max_ms": 30000, "ideal_min_ms": 6000, "ideal_max_ms": 20000})
    pool = build_pool(make_view(doc), cfg)
    for cand in pool["candidates"]:
        label = cand["label"]
        assert len(label) <= 200 and "  " not in label and label == label.strip()
        assert not any(unicodedata.category(ch).startswith("C") for ch in label)
    first = next(c for c in pool["candidates"] if c["first_word"] == 0)
    assert first["label"].startswith("Hithere tabbell xxxx")
    assert LABEL_WORDS == 40


def corrupt(edit):
    pool = copy.deepcopy(synthetic_pool([(0, 30_000_000, 300), (200_000_000, 230_000_000, 200),
                                         (400_000_000, 430_000_000, 100)]))
    edit(pool)
    return pool


def drop(path):
    def edit(pool):
        node = pool
        for step in path[:-1]:
            node = node[step]
        del node[path[-1]]
    return edit


def put(path, value):
    def edit(pool):
        node = pool
        for step in path[:-1]:
            node = node[step]
        node[path[-1]] = value
    return edit


def swap_first_two(pool):
    pool["candidates"][0], pool["candidates"][1] = pool["candidates"][1], pool["candidates"][0]


MALFORMED = {
    "unknown top-level key": put(["k"], 3),
    "missing key": drop(["stats"]),
    "schema is a bool": put(["schema"], True),
    "schema 2": put(["schema"], 2),
    "schema as text": put(["schema"], "1"),
    "wrong time domain": put(["time_domain"], "CLIP"),
    "wrong algo": put(["algo"], "s1.select/2"),
    "short config hash": put(["config_sha256"], "ab" * 31),
    "upper-case pool identity": put(["pool_identity"], "A" * 64),
    "tampered pool identity": put(["pool_identity"], "0" * 64),
    "tampered input hash": put(["inputs", "transcript_sha256"], "1" * 64),
    "tampered config hash": put(["config_sha256"], "2" * 64),
    "scenes hash of the wrong type": put(["inputs", "scenes_sha256"], 5),
    "unknown input key": put(["inputs", "scenes"], []),
    "float duration": put(["duration_us"], 3_600_000_000.0),
    "zero duration": put(["duration_us"], 0),
    "language not a code": put(["language"], "English"),
    "rank params with K": put(["rank_params", "k"], 3),
    "rank algo": put(["rank_params", "algo"], "x"),
    "negative proximity": put(["rank_params", "proximity_ms"], -1),
    "zero overlap limit": put(["rank_params", "overlap_permille"], 0),
    "stats with an unknown key": put(["stats", "elapsed_ms"], 5),
    "stats pool size differs": put(["stats", "pool_size"], 9),
    "stats missing an exclusion": drop(["stats", "excluded", "TOO_FEW_WORDS"]),
    "stats unknown exclusion": put(["stats", "excluded", "BAD_TIMING"], 0),
    "stats negative count": put(["stats", "windows"], -1),
    "stats lexicon": put(["stats", "lexicon"], "English"),
    "stats scenes": put(["stats", "scenes"], "maybe"),
    "no candidates": put(["candidates"], []),
    "candidates not a list": put(["candidates"], {}),
    "unknown candidate key": put(["candidates", 0, "rank"], 1),
    "missing candidate key": drop(["candidates", 0, "label"]),
    "candidate id tampered": put(["candidates", 0, "id"], "0" * 32),
    "candidate id upper case": put(["candidates", 1, "id"], "A" * 32),
    "duplicate id": lambda p: p["candidates"][1].update(id=p["candidates"][0]["id"]),
    "start not before end": put(["candidates", 0, "end_us"], 0),
    "end beyond the media": put(["candidates", 2, "end_us"], 3_600_000_001),
    "float start": put(["candidates", 0, "start_us"], 0.0),
    "bool start": put(["candidates", 0, "start_us"], False),
    "score a float": put(["candidates", 0, "score"], 300.0),
    "score differs from the points": put(["candidates", 0, "score"], 301),
    "feature unknown": put(["candidates", 0, "features", "virality"], 900),
    "feature above 1000": put(["candidates", 0, "features", "pause_start"], 1001),
    "feature a bool": put(["candidates", 0, "features", "pause_start"], True),
    "features not an object": put(["candidates", 0, "features"], []),
    "reason code unknown": put(["candidates", 0, "reasons", 0, "code"], "VIRAL"),
    "reason without points": put(["candidates", 0, "reasons"], [{"code": "PAUSE_START", "points": 0}]),
    "reason without its feature": put(["candidates", 0, "reasons", 0, "code"], "PAUSE_END"),
    "reason with an extra key": put(["candidates", 0, "reasons", 0, "why"], "x"),
    "reason points a float": put(["candidates", 0, "reasons", 0, "points"], 300.0),
    "reasons repeat a code": put(["candidates", 0, "reasons"], [{"code": "PAUSE_START", "points": 150},
                                                              {"code": "PAUSE_START", "points": 150}]),
    "label with a control character": put(["candidates", 0, "label"], "bad\x00label"),
    "label with a double space": put(["candidates", 0, "label"], "two  spaces"),
    "label too long": put(["candidates", 0, "label"], "x" * 201),
    "label not text": put(["candidates", 0, "label"], 5),
    "unknown boundary kind": put(["candidates", 0, "boundary", "start"], "CUT"),
    "first word after last": put(["candidates", 0, "first_word"], 11),
    "last word beyond the transcript": put(["candidates", 0, "last_word"], 10),
    "candidates out of order": swap_first_two,
    "lexical feature without a lexicon": lambda p: (p["stats"].update(lexicon="none"),
                                                    p["candidates"][0]["features"].update(hook_question=0)),
    "scene feature without scenes": put(["candidates", 0, "features", "scene_alignment"], 0),
    "topic feature without peaks": put(["candidates", 0, "features", "topic_boundary"], 0),
}


def test_the_synthetic_pool_used_below_is_valid():
    validate_pool(corrupt(lambda pool: None))


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_the_validator_rejects_a_malformed_pool(name):
    pool = corrupt(MALFORMED[name])
    with pytest.raises(PoolInvalid):
        validate_pool(pool)
    with pytest.raises(PoolInvalid):
        dumps_pool(pool)


def test_the_validator_handles_wrong_shapes_without_raising_anything_else():
    for junk in (None, 5, "pool", [], [1], {}, {"schema": 1}, set(), 1.5):
        with pytest.raises(PoolInvalid):
            validate_pool(junk)
    for junk in ({1: 2}, {"candidates": 1}):
        with pytest.raises(PoolInvalid):
            validate_pool(junk)
    pool = corrupt(lambda p: p["candidates"][0]["features"].update({5: 1}))
    with pytest.raises(PoolInvalid):
        validate_pool(pool)


def test_stored_bytes_must_be_the_canonical_serialisation_of_a_valid_pool():
    pool = pool_of()
    data = dumps_pool(pool)
    assert loads_pool(data) == pool
    text = data.decode("utf-8")
    pretty = json.dumps(pool, indent=2, ensure_ascii=False).encode("utf-8")
    unsorted = json.dumps(pool, separators=(",", ":"), ensure_ascii=False)
    key_order_only = json.dumps(dict(reversed(list(pool.items()))), separators=(",", ":"), ensure_ascii=False)
    for bad in (pretty, unsorted.encode("utf-8"), key_order_only.encode("utf-8"), b"\xef\xbb\xbf" + data, data + b"\n",
                text.replace('"schema":1', '"schema":1,"schema":1').encode("utf-8"),
                text.replace('"schema":1', '"schema":NaN').encode("utf-8"), data[:-1], b"", b"\xff\xfe", b"[]", b"null"):
        with pytest.raises(PoolInvalid):
            loads_pool(bad)
    assert loads_pool(data) == pool


def test_the_candidate_ids_of_a_pool_are_unique():
    ids = [c["id"] for c in pool_of()["candidates"]]
    assert len(set(ids)) == len(ids) and all(len(i) == 32 for i in ids)
