from uuid import uuid4

from factory.backend.core.ids import hash_payload
from test_creative_library import ROOT, UI, studio
from test_social_daily import api_daily, configure, creative, ok, prepare


def test_packet_pins_the_actual_assignment_and_original_character_version(studio):
    api, _ = studio
    actor, sheet = creative(api, "gaming")
    configure(api, "gaming", sheet, topics=["Design a paper lantern"])
    entry = prepare(api, "gaming")
    path = api_daily("gaming") + f"/entries/{entry['id']}/production.json"
    response = api.get(path)
    packet = ok(response)
    assert "no-store" in response.headers["cache-control"]
    assert "attachment" in response.headers["content-disposition"]
    assert (packet["schema"], packet["entry_id"], packet["account_slug"]) == (
        "factory.daily-production.v1", entry["id"], "gaming")
    assert packet["packet_sha256"] == hash_payload({k: v for k, v in packet.items() if k != "packet_sha256"})
    assert packet["plan_sha256"] == entry["plan_sha256"]
    assert "paper lantern" in packet["scenario"]
    assert packet["duration_s"] == sum(s["end_s"] - s["start_s"] for s in packet["shots"]) == 15
    assert all("Cast gaming" in shot["prompt"] for shot in packet["shots"])
    assert not packet["external_transfer_authorized"] and not packet["publication_authorized"]
    assert packet["cast"][0]["traits"]["iris_hues"] == "gaming"
    ok(api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={
        "name": "Later character", "person": "fictional", "traits": {"iris_hues": "green"}}))
    assert ok(api.get(path)) == packet
    assert api.get(path.replace("/gaming/", "/food/")).status_code == 404


def test_revoked_consent_blocks_download_of_earlier_production_directions(studio):
    api, _ = studio
    consent = str(uuid4())
    key, sheet = creative(api, "gaming", person="real", consent=consent)
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    resource = api_daily("gaming") + f"/entries/{entry['id']}/production.json"
    assert api.get(resource).status_code == 200
    ok(api.put(f"{ROOT}/consents/{consent}?expected=1", headers=UI,
               json={"subject": key, "status": "REVOKED", "evidence": "Withdrawn"}))
    refused = api.get(resource)
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "LOCAL_CONSENT_REQUIRED"
