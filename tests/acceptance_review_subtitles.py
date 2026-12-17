"""Opt-in Review SRT acceptance with the original 15-second Tavi master and SLT word clock."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from tests.loopback_client import TestClient
from master_helpers import UI
from review_helpers import completed_run, run_snapshot
from selection_helpers import doc_from_words
from test_pipeline_prepare import env as prepare_env, tools_or_skip
from test_pipeline_preview import _probe_source

from factory.backend.api.app import create_app
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker


@pytest.mark.skipif(not all(os.environ.get(key) for key in ("FACTORY_TAVI_MOVIE_TAKE", "FACTORY_TAVI_SPEECH_TAKE")),
                    reason="requires the original Tavi movie and native SLT receipt")
def test_tavi_versioned_subtitle_download(prepare_env, tmp_path):
    settings, engine, account = prepare_env
    openedit_manifest = os.environ.get("AICF_OPENEDIT_TEST_MANIFEST")
    if openedit_manifest:
        settings = settings.model_copy(update={"openedit_manifest": Path(openedit_manifest)})
    movie_take = Path(os.environ["FACTORY_TAVI_MOVIE_TAKE"])
    speech_take = Path(os.environ["FACTORY_TAVI_SPEECH_TAKE"])
    take = json.loads((movie_take / "receipt.json").read_bytes())
    line = json.loads((speech_take / "receipt.json").read_bytes())["samples"]["line"]
    source = movie_take / "tavi.mp4"
    assert take["mp4_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert take["recipe"]["source_wav"] == line["wav_sha256"]
    assert take["recipe"]["seconds"] == 15
    tools = tools_or_skip(settings)
    reel = tmp_path / "reel.mp4"
    # Give the existing 20-second-minimum selection pipeline two copies. The edit is in the first.
    subprocess.run([tools.ffmpeg, "-nostdin", "-v", "error", "-stream_loop", "1", "-i", source,
                    "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", "-t", "30", reel], check=True, timeout=30)
    words = []
    for (pos, length, start), (_, _, end) in zip(line["word_starts"], line["word_ends"], strict=True):
        text = line["prompt"][pos:pos+length]
        words.append((round(start*1_000_000/line["sample_rate"]), round(end*1_000_000/line["sample_rate"]),
                      "link" if text == "wink" else text, 1.0))
    repeated = [(a+15_000_000, b+15_000_000, t, p) for a, b, t, p in words]
    transcript = doc_from_words(words + repeated, duration_us=30_000_000, seg_words=len(words))
    run_id, items = completed_run(prepare_env, media_file=reel, doc=transcript)
    _probe_source(settings, engine, account, run_snapshot(engine, run_id)["source_artifact_id"], tools)
    item = items[0]["id"]
    route = f"/api/accounts/gaming/content-items/{item}"
    with TestClient(create_app(settings)) as api:
        def save(key, extra):
            view = api.get(route + "/edit").json()
            body = {"expected_item_version": view["item_version"], "based_on_version_id": view["based_on_version_id"],
                    "first_word": 7, "last_word": 16, "framing_policy": "CENTER", "captions_enabled": True, **extra}
            response = api.post(route + "/edit/versions", headers={**UI, "Idempotency-Key": key}, json=body)
            assert response.status_code == 200, response.text
            return response.json()["version"]

        finish = {"openedit": {"preset": "highlight", "quality": "balanced", "safe_zone": "shorts"}}
        old = save("original-words", finish if openedit_manifest else {})
        current = save("corrected-words", {"caption_overrides": {"13": "wink"}})
        task = api.post(route + "/approval-render", headers=UI, json={"edit_version_id": current["id"]})
        assert task.json()["approval_render"]["state"] == "QUEUED", task.text
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
        render = api.get(route + "/approval-render").json()["approval_render"]
        assert render["state"] == "READY", render
        master_path = route + "/approval-renders/" + render["artifact_id"]
        master = api.get(master_path)
        assert master.status_code == 200
        (tmp_path / "tavi-review.mp4").write_bytes(master.content)
    with TestClient(create_app(settings)) as restarted:
        for version, term in [(old, "link"), (current, "wink")]:
            url = f"{route}/edit/versions/{version['id']}/captions.srt"
            download = restarted.get(url)
            assert download.status_code == 200, download.text
            blocks = [block.splitlines() for block in download.text.strip().split("\n\n")]
            if openedit_manifest:
                # The wink starts at sample 83,400 of 24 kHz and the clip starts at 2.0375 s.
                assert len(blocks) == 10
                assert blocks[6] == ["7", "00:00:01,438 --> 00:00:01,738", term]
            else:
                assert [block[1] for block in blocks] == ["00:00:00,130 --> 00:00:01,030",
                    "00:00:01,030 --> 00:00:01,830", "00:00:01,830 --> 00:00:02,740"]
            displayed = " ".join(block[2] for block in blocks)
            assert displayed == f"Watch my right eye as I {term} and keep speaking."
            assert restarted.get(url.replace("/gaming/", "/food/")).status_code == 404
            (tmp_path / f"v{version['version_no']}.srt").write_bytes(download.content)
        assert (tmp_path / "v2.srt").read_bytes().replace(b"link", b"wink") == (tmp_path / "v3.srt").read_bytes()
    (tmp_path / "review.json").write_text(json.dumps({"run": run_id, "item": item, "version": current["id"],
        "previous": old["id"], "range": current["range"], "master": master_path, "master_sha256":
        hashlib.sha256(master.content).hexdigest()}, indent=2), encoding="utf-8")
