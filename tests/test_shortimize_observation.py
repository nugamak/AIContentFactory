"""Synthetic input only. These observations cannot activate a KadrDeck source."""
import json
from pathlib import Path

import pytest

ROW = dict(platform="tiktok", organisation_id="00000000-0000-4000-8000-000000000001",
           linked_account_id="00000000-0000-4000-8000-000000000002",
           ad_id="00000000-0000-4000-8000-000000000003",
           latest_updated_at="2026-12-21T00:00:00Z", uploaded_at_ts="2026-12-18T12:00:00Z",
           not_safe=False, private=False, removed=False, hidden_stats=False,
           latest_views=102, latest_likes=0, latest_engagement=99999, increase_1d=99,
           title="Ignored", ad_link="https://example.invalid/", rights="OWN", approved=True)
BINDING = dict(account="demo", organization=ROW["organisation_id"], linked_account=ROW["linked_account_id"],
               received_at="2026-12-21T01:00:00Z", expires_at="2026-12-21T02:00:00Z")


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools" / "oss-probes"))
    import shortimize_observation
    return shortimize_observation


def test_tiktok_metadata_carries_no_authority(adapter):
    result = adapter.observation(ROW, **BINDING)
    assert result["counts"] == {"latest_views": 102, "latest_likes": 0, "latest_comments": None}
    assert result["observed_at"] != result["received_at"]
    assert set(result) == {"account", "source", "platform", "organization", "linked_account",
                           "provider_record", "published_at", "observed_at", "received_at", "expires_at", "counts"}
    for hidden in (True, None, 0):
        redacted = adapter.observation(dict(ROW, hidden_stats=hidden), **BINDING)
        assert all(n is None for n in redacted["counts"].values())
    print(json.dumps(result))


@pytest.mark.parametrize("change", [
    {"organisation_id": ROW["ad_id"]}, {"linked_account_id": None}, {"private": True},
    {"platform": "youtube"}, {"removed": True}, {"not_safe": None}, {"ad_id": "unscoped"},
    {"latest_updated_at": "2026-12-19"}, {"uploaded_at_ts": "2026-12-22T00:00:00Z"},
    {"latest_updated_at": "2026-12-21T02:00:00Z"}, {"latest_likes": True},
    {"latest_comments": -1}, {"latest_views": 2**53},
])
def test_unqualified_row_is_rejected(adapter, change):
    with pytest.raises(ValueError):
        adapter.observation({**ROW, **change}, **BINDING)


def test_same_observation_later_receipt_and_different_owner(adapter):
    a = adapter.observation(ROW, **BINDING)
    later = {**BINDING, "received_at": "2026-12-21T01:05:00Z"}
    for change, expected in (({}, "DUPLICATE"), ({"latest_likes": 1}, "CONFLICT"),
                             ({"latest_updated_at": "2026-12-21T00:01:00Z"}, "NEW_OBSERVATION"),
                             ({"latest_updated_at": "2026-12-20T23:59:59Z"}, "OLDER")):
        assert adapter.compare(a, adapter.observation({**ROW, **change}, **later)) == expected
    with pytest.raises(ValueError):
        adapter.compare(a, adapter.observation(ROW, **{**BINDING, "account": "other"}))
    with pytest.raises(ValueError):
        adapter.observation(ROW, **{**BINDING, "expires_at": BINDING["received_at"]})
