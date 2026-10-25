"""S1.3-A: the selection configuration: integers only, a canonical payload with a sha256 identity, a loader from a frozen
payload, and the normal form of the lexicons (DECISIONS S1.3-CONFIG, S1.3-DURATION, S1.3-LANG)."""

from __future__ import annotations

import copy
import dataclasses
import json
import tomllib

import pytest
from selection_helpers import CONFIGS, config

from factory.backend.selection.config import (
    ALGO_VERSION,
    FEATURE_NAMES,
    PENALTY_FEATURES,
    SelectionConfig,
    SelectionConfigError,
    canonical_json,
    load_selection_config,
    normalize_text,
    selection_config,
)


def payload() -> dict:
    return copy.deepcopy(config().payload())


def test_the_shipped_configuration_is_provisional_and_defaults_to_the_accepted_band():
    cfg = config()
    assert cfg.meta.status == "PROVISIONAL" and cfg.meta.version == 1
    assert (cfg.duration.min_ms, cfg.duration.max_ms) == (20_000, 60_000)
    assert cfg.exclusion.asr_floor_permille == 0                        # a hard ASR floor is off (S1.3-EXCLUSIONS)
    assert sorted(cfg.lexicon) == ["en", "ru"] and ALGO_VERSION == "s1.select/1"
    assert sorted(FEATURE_NAMES) == sorted(cfg.payload()["weights"])     # a weight for every feature, no stray weight
    assert all(getattr(cfg.weights, name) <= 0 for name in PENALTY_FEATURES)


def test_every_number_in_the_file_is_an_integer():
    def walk(value, where=""):
        if isinstance(value, dict):
            for key, inner in value.items():
                walk(inner, f"{where}.{key}")
        elif isinstance(value, list):
            assert all(isinstance(v, str) for v in value), where           # only the lexicons are lists, of strings
        else:
            assert isinstance(value, (int, str)) and not isinstance(value, (bool, float)), (where, value)
    walk(tomllib.loads((CONFIGS / "selection.toml").read_text(encoding="utf-8")))
    walk(config().payload())


def test_the_payload_is_canonical_serialisable_data_with_a_stable_sha256_identity():
    cfg = config()
    first = cfg.canonical_bytes()
    assert first == canonical_json(json.loads(json.dumps(cfg.payload()))) == cfg.canonical_bytes()
    assert len(cfg.identity()) == 64 and cfg.identity() == cfg.identity()
    assert selection_config(CONFIGS) is selection_config(CONFIGS)       # cached, frozen


def test_a_frozen_payload_rebuilds_the_same_configuration_and_is_checked_against_its_recorded_hash():
    cfg = config()
    frozen = json.loads(json.dumps(cfg.payload()))                      # what a run snapshot would store
    again = SelectionConfig.from_payload(frozen, expected_sha256=cfg.identity())
    assert again == cfg and again.identity() == cfg.identity()
    with pytest.raises(SelectionConfigError, match="recorded sha256"):
        SelectionConfig.from_payload(frozen, expected_sha256="0" * 64)


def test_the_identity_ignores_key_order_but_follows_every_value():
    cfg = config()

    def reverse(value):
        if isinstance(value, dict):
            return {k: reverse(value[k]) for k in reversed(list(value))}
        return value
    assert SelectionConfig.from_data(reverse(cfg.payload())).identity() == cfg.identity()
    for section, key, new in (("duration", "max_ms", 61_000), ("weights", "cta", -251), ("cohesion", "block_words", 21),
                              ("meta", "status", "FINAL"), ("rank", "proximity_penalty", 151),
                              ("exclusion", "uncovered_tolerance_ms", 100)):
        changed = payload()
        changed[section][key] = new
        assert SelectionConfig.from_data(changed).identity() != cfg.identity(), (section, key)
    changed = payload()
    changed["lexicon"]["en"]["cta_phrases"] = changed["lexicon"]["en"]["cta_phrases"] + ["buy now"]
    assert SelectionConfig.from_data(changed).identity() != cfg.identity()


@pytest.mark.parametrize("section,key,bad", [
    ("cohesion", "block_words", 20.0), ("cohesion", "block_words", True), ("cohesion", "block_words", "20"),
    ("duration", "min_ms", 20_000.5), ("weights", "cta", -250.0), ("pool", "size", None)])
def test_only_integers_are_accepted_for_numbers(section, key, bad):
    frozen = payload()
    frozen[section][key] = bad
    with pytest.raises(SelectionConfigError):
        SelectionConfig.from_payload(frozen)


def test_unknown_keys_are_refused_everywhere():
    for path in (("surprise",), ("duration", "surprise"), ("lexicon", "en", "surprise")):
        frozen = payload()
        node = frozen
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = 1 if path[0] != "lexicon" else []
        with pytest.raises(SelectionConfigError):
            SelectionConfig.from_payload(frozen)
    missing = payload()
    del missing["weights"]["cta"]
    with pytest.raises(SelectionConfigError):
        SelectionConfig.from_payload(missing)


def test_a_payload_that_is_not_canonical_is_refused():
    unsorted = payload()
    unsorted["lexicon"]["en"]["interrogatives"] = list(reversed(unsorted["lexicon"]["en"]["interrogatives"]))
    with pytest.raises(SelectionConfigError, match="canonical"):
        SelectionConfig.from_payload(unsorted)
    shouting = payload()
    shouting["lexicon"]["en"]["contrast"] = ["NEVER"]
    with pytest.raises(SelectionConfigError, match="canonical"):
        SelectionConfig.from_payload(shouting)


@pytest.mark.parametrize("edit,problem", [
    (("duration", {"min_ms": 60_000}), "duration"),
    (("duration", {"ideal_min_ms": 10_000}), "duration"),
    (("duration", {"ideal_max_ms": 70_000}), "duration"),
    (("lattice", {"soft_pause_ms": 300}), "lattice"),
    (("lattice", {"strong_pause_ms": 100}), "lattice"),
    (("cohesion", {"smooth_width": 2}), "odd"),
    (("pace", {"min_mwps": 5000}), "pace"),
    (("pace", {"dead_air_free_permille": 400}), "pace"),
    (("asr", {"low_share_free_permille": 250}), "asr"),
    (("repetition", {"free_permille": 350}), "repetition"),
    (("repetition", {"window_words": 2}), "repetition"),
    (("rarity", {"ok_bits": 7}), "rarity"),
    (("weights", {"cta": 10}), "penalty"),
    (("weights", {"pause_start": -1}), "bonus"),
    (("pool", {"size": 0}), "size")])
def test_inconsistent_values_are_refused(edit, problem):
    section, values = edit
    frozen = payload()
    frozen[section] = {**frozen[section], **values}
    with pytest.raises(SelectionConfigError, match=problem):
        SelectionConfig.from_payload(frozen)


def test_lexicon_entries_are_normalised_deduplicated_sorted_and_checked():
    frozen = payload()
    frozen["lexicon"]["en"]["contrast"] = ["Never", "never", "NO   ONE", "no one", "Café"]
    cfg = SelectionConfig.from_data(frozen)
    assert cfg.lexicon["en"].contrast == tuple(sorted({"never", "no one", normalize_text("Café")}))
    assert "café" in cfg.lexicon["en"].contrast                     # NFC + casefold
    for bad in ([""], ["   "], ["ok\x00bad"], ["tab\tfine​"]):
        broken = payload()
        broken["lexicon"]["en"]["contrast"] = bad
        with pytest.raises(SelectionConfigError):
            SelectionConfig.from_payload(broken)
    for code in ("EN", "e", "english-us", "e1", "toolonglanguage"):
        broken = payload()
        broken["lexicon"][code] = copy.deepcopy(broken["lexicon"]["en"])
        with pytest.raises(SelectionConfigError, match="language"):
            SelectionConfig.from_payload(broken)
    for code in ("none", "und"):                                    # what a pool / a view say for "no lexicon / language"
        broken = payload()
        broken["lexicon"][code] = copy.deepcopy(broken["lexicon"]["en"])
        with pytest.raises(SelectionConfigError, match="reserved"):
            SelectionConfig.from_payload(broken)


def test_a_nonzero_hard_asr_floor_is_refused_until_the_golden_set_justifies_one(tmp_path):
    assert config().exclusion.asr_floor_permille == 0                    # 0 is accepted
    for floor in (1, 500, 1000):
        frozen = payload()
        frozen["exclusion"]["asr_floor_permille"] = floor
        with pytest.raises(SelectionConfigError, match="asr_floor_permille must be 0"):
            SelectionConfig.from_payload(frozen)
        with pytest.raises(SelectionConfigError, match="asr_floor_permille"):
            SelectionConfig.from_data(frozen)
    text = (CONFIGS / "selection.toml").read_text(encoding="utf-8")
    assert text.count("asr_floor_permille = 0") == 1
    (tmp_path / "floor.toml").write_text(text.replace("asr_floor_permille = 0", "asr_floor_permille = 100"), encoding="utf-8")
    with pytest.raises(SelectionConfigError, match="asr_floor_permille"):
        load_selection_config(tmp_path / "floor.toml")
    with pytest.raises(SelectionConfigError, match="asr_floor_permille"):
        dataclasses.replace(config().exclusion, asr_floor_permille=1)


def test_the_configuration_is_immutable_and_validated_whenever_it_is_built():
    cfg = config()
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.duration.min_ms = 1                                          # a frozen dataclass refuses assignment
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.lexicon = {}
    with pytest.raises(TypeError):
        cfg.lexicon["de"] = cfg.lexicon["en"]                            # the lexicon table is read-only
    assert isinstance(cfg.lexicon["en"].contrast, tuple)
    for bad in ({"min_ms": True}, {"min_ms": 20_000.0}, {"min_ms": 70_000}, {"ideal_max_ms": 10_000}):
        with pytest.raises(SelectionConfigError):
            dataclasses.replace(cfg.duration, **bad)                     # a copy is validated like the original
    with pytest.raises(SelectionConfigError, match="weights"):
        dataclasses.replace(cfg, weights=cfg.duration)
    with pytest.raises(SelectionConfigError, match="reserved"):
        dataclasses.replace(cfg, lexicon={"none": cfg.lexicon["en"]})
    again = dataclasses.replace(cfg, lexicon=dict(reversed(list(cfg.lexicon.items()))))
    assert again == cfg and list(again.lexicon) == ["en", "ru"] and again.identity() == cfg.identity()


def test_a_configuration_without_any_lexicon_is_valid():
    bare = payload()
    bare["lexicon"] = {}
    assert SelectionConfig.from_payload(bare).lexicon == {}


def test_the_loader_reports_bad_files_as_selection_config_errors(tmp_path):
    (tmp_path / "selection.toml").write_text("[meta\nstatus =", encoding="utf-8")
    with pytest.raises(SelectionConfigError, match="not valid TOML"):
        load_selection_config(tmp_path / "selection.toml")
    text = (CONFIGS / "selection.toml").read_text(encoding="utf-8").replace("min_ms = 20000", "min_ms = 20000.0")
    (tmp_path / "float.toml").write_text(text, encoding="utf-8")
    with pytest.raises(SelectionConfigError, match="duration.min_ms"):
        load_selection_config(tmp_path / "float.toml")
    assert load_selection_config(CONFIGS / "selection.toml") == config()
