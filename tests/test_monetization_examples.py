"""Exercise three local concept boards through Daily and exact Review. No commercial release."""

from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from tests.loopback_client import TestClient
import pytest

from factory.backend.api.app import create_app
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, studio
from test_creative_reference_cut import png
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, ok

PROBES = Path(__file__).resolve().parents[1] / "tools/oss-probes/monetization"
EXAMPLES = json.loads((PROBES / "examples.json").read_text(encoding="utf-8"))


def artwork(key, index):
    # Unique synthetic inputs. Index zero is a separate banner, never a character reference.
    return png((40 * index, len(key) * 20, 200 - 15 * index))


@pytest.mark.parametrize("brief", EXAMPLES, ids=lambda item: item["key"])
def test_offline_monetization_board(studio, migrated, brief, tmp_path):
    seed, engine = studio
    settings = media_settings(migrated)
    tools_or_skip(settings)

    def upload(index):
        data = artwork(brief["key"], index)
        ok(seed.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=data))
        return sha256(data).hexdigest()

    refs = [{"digest": upload(i), "role": "prop", "media": "image", "rights": "OWN",
             "evidence": "Original synthetic storyboard fixture"} for i in range(1, 6)]
    actor, _ = character(seed, name=brief["subject"], traits={}, references=refs)
    shots = [dict(scene, recipe="recipe.image_video", camera="camera.static",
                  light="light.soft_window", style="style.tech_graphite",
                  lighting_direction="Ровный свет без бликов.",
                  style_direction="Схема на тёмном фоне. Сохраните пропорции, подписи и цвета референса.",
                  bindings=[f"{actor}:prop:{ref['digest']}"])
             for scene, ref in zip(brief["shots"], refs, strict=True)]
    board = dict(name=brief["name"], goal=brief["goal"], character={"id": actor, "version": 1},
                 ratio="9:16", resolution="480p", language="ru", profile="structured_previs",
                 workflow=brief["workflow"], shots=shots)
    key = str(uuid4())
    path = f"{ROOT}/plans/{key}"
    first = ok(seed.put(path + "?expected=0", headers=UI, json=board))["payload"]
    alternate = [dict(shots[0], dialogue=brief["alternate_opening"]), *shots[1:]]
    second = ok(seed.put(path + "?expected=1", headers=UI, json=dict(board, shots=alternate)))["payload"]
    assert first["sha256"] != second["sha256"]
    doc = first["document"]
    assert not doc["external_calls"] and not doc["publication_authorized"]
    assert doc["shots"][1:] == second["document"]["shots"][1:]
    assert brief["alternate_opening"] in second["document"]["shots"][0]["prompt"]
    for shot, row, ref in zip(shots, doc["shots"], refs, strict=True):
        assert row["operation"] == "image_to_video" and not row["warnings"]
        assert brief["subject"] in row["prompt"] and ref["digest"] in row["prompt"]
        assert shot["action"] in row["prompt"] and shot["dialogue"] in row["prompt"]

    def run_job():
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0

    with TestClient(create_app(settings)) as api:
        root = api_daily("gaming")
        pin = dict(day=str(DAY), plan_id=key, plan_version=1, plan_sha256=first["sha256"])
        quote = ok(api.get(root + "/template-preflight", params=pin))
        assert (quote["plan"]["version"], quote["plan"]["sha256"], quote["plan"]["shot_count"]) == (
            1, first["sha256"], 5)
        assert quote["provider"]["id"] == "ffmpeg-local"
        assert quote["cost"] == {"provider_charge_micros": 0, "external_calls": False}
        assert quote["plan"]["duration_s"] == 15 and quote["plan"]["template"]["id"] == brief["workflow"]
        entry = ok(api.post(root + "/template-prepare", headers=UI,
                            json=dict(pin, preflight_sha256=quote["preflight_sha256"])))
        assembly = root + f"/entries/{entry['id']}/assembly"
        options = ok(api.get(assembly + "-options"))
        # A local edit quote does not make these 3 s image briefs eligible for a Wan request.
        for shot in options["shots"]:
            offer = ok(api.get(assembly + "/comfy", params={
                "packet_sha256": options["packet_sha256"], "scene_id": shot["scene_id"]}))
            assert not offer["eligible"] and offer["job_id"] is None
        args = dict(packet_sha256=options["packet_sha256"], choices=[r["digest"] for r in refs],
                    preflight_sha256=options["template_preflight"]["preflight_sha256"], confirmed=True)
        if brief["key"] == "sponsor":
            grant = dict(digest=refs[0]["digest"], rights="OWN", evidence="Original test mark", start_s=6, end_s=9)
            refused = api.post(assembly, headers=UI, json=dict(args, partner_banner=grant))
            assert refused.json()["detail"]["code"] == "CUT_BANNER_CHARACTER_REFERENCE"
            args["partner_banner"] = dict(grant, digest=upload(0))
        job = ok(api.post(assembly, headers=UI, json=args))["job_id"]
        assert ok(api.post(assembly, headers=UI, json=args))["job_id"] == job
        run_job()
        receipt = ok(api.get(assembly + "/receipt", params={"job_id": job}))
        assert receipt["packet_sha256"] == args["packet_sha256"]
        assert (receipt["plan_sha256"], receipt["account_slug"]) == (first["sha256"], "gaming")
        assert receipt["model"] is None and receipt["approval"] is None
        assert [f["sha256"] for f in receipt["frames"]] == args["choices"]
        assert [(f["start_s"], f["end_s"]) for f in receipt["frames"]] == [
            (0, 3), (3, 6), (6, 9), (9, 12), (12, 15)]
        if "partner_banner" in args:
            assert receipt["partner_banner"]["sha256"] == args["partner_banner"]["digest"]
            assert (receipt["partner_banner"]["start_s"], receipt["partner_banner"]["end_s"]) == (6, 9)
        else:
            assert "partner_banner" not in receipt
        handoff = dict(job_id=job, sha256=receipt["sha256"], audio_intent="INTENTIONAL_SILENCE")
        blocked = api.post(assembly + "/review", headers=UI, json=dict(handoff, rights_confirmed=False))
        assert blocked.json()["detail"]["code"] == "WHOLE_RIGHTS_REQUIRED"
        link = ok(api.post(assembly + "/review", headers=UI, json=dict(handoff, rights_confirmed=True)))
        item = "/api/accounts/gaming/content-items/" + link["item_id"]
        assert ok(api.get(item + "/edit"))["range"]["duration_us"] == 15_000_000
        ok(api.post(item + "/approval-render", headers=UI, json={"edit_version_id": link["edit_version_id"]}))
        run_job()
        status = ok(api.get(item + "/approval-render"))["approval_render"]
        assert status["state"] == "READY"
        response = api.get(item + "/approval-renders/" + status["artifact_id"])
        assert response.is_success and response.content[4:8] == b"ftyp"
        assert sha256(response.content).hexdigest() == response.headers["etag"].strip('"')
        (tmp_path / (brief["key"] + ".mp4")).write_bytes(response.content)
        (tmp_path / "receipt.json").write_text(json.dumps({
            "plan": first["sha256"], "variant": second["sha256"], "job": job, "assembly": receipt,
            "review": link, "artifact": status["artifact_id"], "master": sha256(response.content).hexdigest()
        }, indent=2), encoding="utf-8")
