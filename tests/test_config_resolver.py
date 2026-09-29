from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from factory.backend.config.enums import ConfigLevel, DiscoveryMode, RightsStatus
from factory.backend.config.files import load_account_files, load_global_layer
from factory.backend.config.resolver import ConfigLayer, ResolveError, resolve
from factory.backend.settings import PROJECT_ROOT

NOW = datetime(2026, 9, 29, 12, 0, tzinfo=UTC)


def layer(level: ConfigLevel, payload: dict, entity: str | None = None, version: int = 1, expires=None) -> ConfigLayer:
    return ConfigLayer(level=level, entity_id=entity or level.value.lower(), version=version,
                       payload=payload, expires_at=expires)


BASE = [
    layer(ConfigLevel.GLOBAL, {"account": {"daily_target": 3}, "discovery": {"negative_keywords": ["spoiler"]}}),
    layer(ConfigLevel.ACCOUNT, {"account": {"name": "Gaming", "broad_niche": "Gaming"}}),
]


def test_gaming_works_without_any_topic():
    resolved = resolve(BASE, NOW)
    assert resolved.config.discovery.mode is DiscoveryMode.AUTO_DISCOVERY
    assert resolved.config.discovery.optional_topic is None


def test_lower_levels_override_higher_ones():
    layers = [*BASE, layer(ConfigLevel.CAMPAIGN, {"account": {"daily_target": 5}})]
    assert resolve(layers, NOW).config.account.daily_target == 5


def test_union_lists_combine_instead_of_replacing():
    layers = [*BASE, layer(ConfigLevel.CATEGORY, {"discovery": {"negative_keywords": ["leak", "spoiler"]}})]
    assert resolve(layers, NOW).config.discovery.negative_keywords == ("spoiler", "leak")


def test_level_order_does_not_depend_on_input_order():
    campaign = layer(ConfigLevel.CAMPAIGN, {"account": {"daily_target": 7}})
    category = layer(ConfigLevel.CATEGORY, {"account": {"daily_target": 2}})
    a = resolve([*BASE, campaign, category], NOW)
    b = resolve([category, campaign, *reversed(BASE)], NOW)
    assert a.config.account.daily_target == 7
    assert a.snapshot_hash == b.snapshot_hash


def test_temporary_topic_expires_back_to_auto():
    override = layer(
        ConfigLevel.OVERRIDE,
        {"discovery": {"mode": "SPECIFIC_TOPIC", "optional_topic": "GTA 6"}},
        entity="ovr1",
        expires=NOW + timedelta(hours=24),
    )
    active = resolve([*BASE, override], NOW)
    assert active.config.discovery.optional_topic == "GTA 6"
    later = resolve([*BASE, override], NOW + timedelta(hours=25))
    assert later.config.discovery.mode is DiscoveryMode.AUTO_DISCOVERY
    assert later.config.discovery.optional_topic is None


def test_specific_topic_requires_topic():
    with pytest.raises(ValidationError):
        resolve([*BASE, layer(ConfigLevel.OVERRIDE, {"discovery": {"mode": "SPECIFIC_TOPIC"}})], NOW)


def test_unknown_rights_can_never_auto_publish():
    bad = layer(ConfigLevel.ACCOUNT, {
        "account": {"name": "Gaming", "broad_niche": "Gaming"},
        "rights": {"auto_publish_statuses": ["OWN", "UNKNOWN"]},
    })
    with pytest.raises(ValidationError, match="UNKNOWN"):
        resolve([BASE[0], bad], NOW)


def test_default_rights_exclude_unknown():
    assert RightsStatus.UNKNOWN not in resolve(BASE, NOW).config.rights.auto_publish_statuses


def test_typo_in_config_key_is_rejected():
    with pytest.raises(ResolveError, match="unknown config key: discovery.freshnes_days"):
        resolve([*BASE, layer(ConfigLevel.CAMPAIGN, {"discovery": {"freshnes_days": 3}})], NOW)


def test_invalid_timezone_is_rejected():
    bad = layer(ConfigLevel.CAMPAIGN, {"account": {"timezone": "Mars/Olympus"}})
    with pytest.raises(ValidationError, match="IANA"):
        resolve([*BASE, bad], NOW)


def test_exactly_one_account_layer_required():
    with pytest.raises(ResolveError):
        resolve([BASE[0]], NOW)


def test_naive_now_rejected():
    with pytest.raises(ResolveError):
        resolve(BASE, datetime(2026, 9, 29))


def test_config_is_immutable():
    config = resolve(BASE, NOW).config
    with pytest.raises(ValidationError):
        config.account.daily_target = 10


def test_hash_is_stable_across_runs():
    assert resolve(BASE, NOW).snapshot_hash == resolve(BASE, NOW).snapshot_hash


def test_repository_config_files_are_valid():
    configs = PROJECT_ROOT / "configs"
    global_layer = load_global_layer(configs)
    accounts = load_account_files(configs)
    assert {a.slug for a in accounts} >= {"gaming", "food"}
    for account in accounts:
        resolved = resolve(
            [layer(ConfigLevel.GLOBAL, global_layer), layer(ConfigLevel.ACCOUNT, account.payload, entity=account.slug)],
            NOW,
        )
        assert resolved.config.discovery.mode is DiscoveryMode.AUTO_DISCOVERY
        assert resolved.config.account.timezone == "Asia/Tashkent"
        assert resolved.config.account.approval_mode.value == "REVIEW"
