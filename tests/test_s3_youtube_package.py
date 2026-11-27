"""Offline YouTube packaging for a locally prepared master, with no authentication or upload."""
from factory.backend.pipeline import artifacts
from factory.backend.services import youtube_channels
from master_helpers import UI, file_of, flip
from test_s3_local_publications import B, history, scenario, work
from test_s3_publication_readiness import approved, media, prepare_env, s2, set_rights

META = {"title": "Студия 🎬", "description": "English and русский"}


def test_preview_returns_only_explicit_metadata_and_exact_local_binding(s2, approved, scenario):
    api, path, args = scenario
    receipt = api.put(path, headers=UI, json=args).json()
    url = path + "/youtube-package-preview"
    body = {**META, "expected_generation": receipt["generation"]}
    before = work(s2), history(s2)
    assert api.post(url, json=body).status_code == 403
    response = api.post(url, headers=UI, json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert result["receipt"] == receipt
    assert result["local_preview"] is True
    assert result["video"] == {"snippet": META, "status": {"privacyStatus": "private"}}
    declared = api.post(url, headers=UI, json={**body, "made_for_kids": False, "contains_synthetic_media": True})
    assert declared.json()["video"]["status"] == {
        "privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    for extra in ({"privacy_status": "public"}, {"publishAt": "2040-01-01"}, {"upload": True}, {"made_for_kids": "false"}):
        assert api.post(url, headers=UI, json={**body, **extra}).status_code == 422
    assert api.post(url.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    assert (work(s2), history(s2)) == before


def test_metadata_limits_use_utf8_bytes_and_do_not_truncate(scenario):
    api, path, args = scenario
    receipt = api.put(path, headers=UI, json=args).json()
    url = path + "/youtube-package-preview"
    good = {"title": "🎬" * 100, "description": "я" * 2500, "expected_generation": receipt["generation"]}
    assert api.post(url, headers=UI, json=good).json()["video"]["snippet"]["description"] == good["description"]
    for field, value in (("title", " "), ("title", "а" * 101), ("title", "<clip"), ("description", "clip>"),
                         ("description", "я" * 2500 + "x")):
        response = api.post(url, headers=UI, json={**good, field: value})
        assert response.status_code == 422, (field, response.status_code)


def test_package_requires_current_preparation_selection_rights_and_intact_master(s2, approved, scenario):
    api, path, args = scenario
    url = path + "/youtube-package-preview"
    body = {**META, "expected_generation": 1}
    assert api.post(url, headers=UI, json=body).json()["detail"]["code"] == "PUBLICATION_NOT_FOUND"
    old = api.put(path, headers=UI, json=args).json()
    set_rights(s2, "LICENSED", "Fixture basis", "Fixture reference")
    assert api.post(url, headers=UI, json=body).json()["detail"]["code"] == "READINESS_CHANGED"
    new = api.put(path, headers=UI, json={**args, "rights_version": 2, "expected_generation": 1}).json()
    assert new["generation"] == 2
    assert api.post(url, headers=UI, json=body).json()["detail"]["code"] == "PREPARATION_CHANGED"
    body["expected_generation"] = 2
    other = youtube_channels.save_channel(s2.engine, "gaming", B)
    youtube_channels.select_channel(s2.engine, "gaming", other["id"])
    assert api.post(url, headers=UI, json=body).json()["detail"]["code"] == "CHANNEL_SELECTION_CHANGED"
    youtube_channels.select_channel(s2.engine, "gaming", old["connection_id"])
    flip(file_of(s2, approved[2]))
    assert api.post(url, headers=UI, json=body).json()["detail"]["code"] == "RENDER_UNAVAILABLE"
    assert api.get(path).json() == new


def test_rights_revoked_during_real_hash_block_preview(s2, scenario, monkeypatch):
    api, path, args = scenario
    receipt = api.put(path, headers=UI, json=args).json()
    verify = artifacts.verify_complete

    def revoke_after_hash(*values):
        assert verify(*values)
        monkeypatch.setattr(artifacts, "verify_complete", verify)
        set_rights(s2, "UNKNOWN", None, None)
        return True

    monkeypatch.setattr(artifacts, "verify_complete", revoke_after_hash)
    response = api.post(path + "/youtube-package-preview", headers=UI,
                        json={**META, "expected_generation": receipt["generation"]})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "RIGHTS_UNKNOWN"
    assert api.get(path).json() == receipt


def test_preparation_replaced_during_hash_requires_its_new_generation(s2, scenario, monkeypatch):
    api, path, args = scenario
    original = api.put(path, headers=UI, json=args).json()
    verify = artifacts.verify_complete
    observed = {}

    def replace_after_hash(*values):
        assert verify(*values)
        monkeypatch.setattr(artifacts, "verify_complete", verify)
        set_rights(s2, "LICENSED", "Revised fixture basis", "Revised fixture reference")
        response = api.put(path, headers=UI, json={**args, "rights_version": 2,
                                                  "expected_generation": original["generation"]})
        assert response.status_code == 200
        observed.update(response.json())
        return True

    monkeypatch.setattr(artifacts, "verify_complete", replace_after_hash)
    response = api.post(path + "/youtube-package-preview", headers=UI,
                        json={**META, "expected_generation": original["generation"]})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "PREPARATION_CHANGED"
    assert observed["generation"] == original["generation"] + 1
    assert api.get(path).json() == observed
