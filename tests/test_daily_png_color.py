"""The colour of Daily PNG stills must not depend on the presence of a banner."""
import subprocess
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from factory.backend.api.app import create_app
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_assembly
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import COLORS, cut_story, png
from test_daily_assembly import hd_takes, request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import ok

PROFILE = "png-bt709/1"


def test_reject_png_matrix_outside_review_709(studio):
    story = cut_story(studio, ratio="1:1", resolution="480p")
    client = story[0]
    root, body = request_for(story)
    assert "png_color_choices" not in ok(client.get(root + "-options"))
    assert client.post(root, headers=UI, json={**body, "png_color_recipe": PROFILE}).json()[
        "detail"]["code"] == "CUT_PNG_COLOR_UNAVAILABLE"


def test_png_matrix_rejects_video_even_with_hd_dimensions(studio, migrated, tmp_path):
    tools = tools_or_skip(media_settings(migrated))
    takes = hd_takes(encoding_binary(tools.ffmpeg, "ffmpeg"), tmp_path)
    story = cut_story(studio, ratio="9:16", resolution="720p", video_takes=takes)
    client = story[0]
    root, body = request_for(story)
    assert "png_color_choices" not in ok(client.get(root + "-options"))
    result = client.post(root, headers=UI, json={**body, "png_color_recipe": PROFILE})
    assert result.json()["detail"]["code"] == "CUT_PNG_COLOR_UNAVAILABLE"


def test_png_matrix_is_explicit_replayable_and_stable_across_banner_edge(studio, migrated, tmp_path):
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    encoder = encoding_binary(tools.ffmpeg, "ffmpeg")
    # Portrait 480p is 480 x 854, so Review expects 709 even though 480 x 480 uses 601.
    story = cut_story(studio, ratio="9:16", resolution="480p")
    api, engine, packet, _, _, _ = story
    root, body = request_for(story)
    assert ok(api.get(root + "-options"))["png_color_choices"] == sorted(body["choices"])
    assert api.post(root, headers=UI, json={**body, "png_color_recipe": "next"}).status_code == 422
    logo = png((245, 196, 24, 200), width=160, height=28)
    ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=logo))
    grant = {"rights": "OWN", "evidence": "Owned test image", "digest": sha256(logo).hexdigest(),
             "start_s": 6, "end_s": 9, "color_recipe": "review-sdr-v1"}
    old = {**body, "partner_banner": grant, "push_in_shots": [2]}
    current = {**old, "png_color_recipe": PROFILE}

    def render(client, request):
        job = ok(client.post(root, headers=UI, json=request))["job_id"]
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
        result = ok(client.get(root, params={"job_id": job}))
        assert result["state"] == "COMPLETED", result
        data = client.get(root + "/video", params={"job_id": job}).content
        assert sha256(data).hexdigest() == result["receipt"]["sha256"]
        return job, result["receipt"], data

    previous, receipt, old_data = render(api, old)
    assert "png_color_recipe" not in receipt
    with TestClient(create_app(settings)) as restarted:
        job, updated, data = render(restarted, current)
        assert job != previous and updated["png_color_recipe"] == PROFILE
        assert ok(restarted.post(root, headers=UI, json=current))["job_id"] == job
        assert ok(restarted.post(root, headers=UI, json=old))["job_id"] == previous
        assert restarted.get(root + "/video", params={"job_id": previous}).content == old_data
        history = {h["job_id"]: h for h in ok(restarted.get(root + "-options"))["history"]}
        assert history[job]["png_color_recipe"] == PROFILE and "png_color_recipe" not in history[previous]
        with pytest.raises(ReviewError, match="CUT_OUTPUT_CHANGED"):
            daily_assembly._verify_binding(receipt, packet, current)

    # Decode the same central patch that Review interprets as limited BT.709.
    # This includes the unbranded seconds of the zoomed shot on both sides of the banner.
    video = tmp_path / "edition.mp4"
    video.write_bytes(data)
    raw = subprocess.check_output([encoder, "-v", "error", "-i", str(video), "-an", "-vf",
                                   "crop=2:2:iw/2:ih/2,scale=in_color_matrix=bt709:in_range=limited,format=rgb24",
                                   "-threads", "1", "-f", "rawvideo", "-"], timeout=45)
    assert len(raw) == 360 * 12
    for i in range(360):
        expected = COLORS[i // 120]
        actual = raw[12*i:12*i+3]
        assert max(abs(a - b) for a, b in zip(expected, actual, strict=True)) <= 7, (i, expected, actual)
