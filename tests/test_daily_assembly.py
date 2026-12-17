from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
import subprocess
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.core.ids import new_ulid
from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, ContentItem, Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_assembly as assembly
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import cut_story, owned_wave, png, story
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, ok, prepare


def request_for(story):
    _, _, packet, selected, _, _ = story
    return (api_daily("gaming") + f"/entries/{packet['entry_id']}/assembly",
            {"packet_sha256": packet["packet_sha256"], "choices": selected, "confirmed": True})


def test_daily_caption_staging_requires_verified_inter_and_same_directory(tmp_path, monkeypatch):
    from factory.backend.creative import reference_cut as cuts
    from factory.backend.review import captions
    from factory.backend.review.service import ReviewError

    # Exercise the native length limit even when CI uses a short workspace.
    padding = tmp_path
    for _ in range(3):
        padding /= "staging-directory-" * 4
    padding.mkdir(parents=True)
    long_name = padding.joinpath("..", "..", "..")
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(captions, "os", SimpleNamespace(name="nt"))
    for candidate in (None, other, long_name, tmp_path / "missing"):
        monkeypatch.setattr(captions, "_windows_short_name", lambda _, value=candidate: value)
        with pytest.raises(ReviewError, match="CUT_CAPTION_PATH_TOO_LONG"):
            cuts._stage_caption_font(long_name)
    assert not (other / "caption.ttf").exists()
    assert not (tmp_path / "caption.ttf").exists()
    monkeypatch.setattr(captions, "_windows_short_name", lambda _: tmp_path)
    assert cuts._stage_caption_font(long_name) == tmp_path
    staged = tmp_path / "caption.ttf"
    assert sha256(staged.read_bytes()).hexdigest() == captions.FONT_SHA256
    changed = tmp_path / "changed.ttf"
    monkeypatch.setattr(captions, "FONT_FILE", changed)
    with pytest.raises(ReviewError, match="CUT_CAPTION_FONT_INVALID"):
        cuts._stage_caption_font(tmp_path)
    changed.write_bytes(b"changed")
    with pytest.raises(ReviewError, match="CUT_CAPTION_FONT_INVALID"):
        cuts._stage_caption_font(tmp_path)
    assert sha256(staged.read_bytes()).hexdigest() == captions.FONT_SHA256


def test_daily_caption_path_limit_counts_utf16_units(monkeypatch):
    from factory.backend.review import captions

    monkeypatch.setattr(captions, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(captions, "_windows_short_name", lambda _: None)
    # The separator and caption.ttf add 12 units. A supplementary character consumes two.
    short = Path("x" * 247)
    assert captions.font_workdir(short, "caption.ttf") == short
    assert captions.font_workdir(Path("x" * 246 + "\U0001F3AC"), "caption.ttf") is None


def test_timed_partner_graphic_reaches_review_on_the_exact_licensed_cut(story, migrated, tmp_path):
    api, engine, _, selected, _, _ = story
    root, body = request_for(story)
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    graphic = png((255, 255, 255))
    digest = sha256(graphic).hexdigest()
    grant = {"digest": digest, "rights": "LICENSED", "evidence": "Synthetic partner PNG granted for this test",
             "start_s": 4, "end_s": 6}
    def stage():
        return api.post(root, headers=UI, json={**body, "partner_banner": grant})
    upload = "/creative-library/references?media=image&rights=LICENSED"
    ok(api.post("/api/accounts/food" + upload, headers=UI, content=graphic))
    assert stage().json()["detail"]["code"] == "CUT_BANNER_UNAVAILABLE"
    ok(api.post("/api/accounts/gaming" + upload, headers=UI, content=graphic))
    assert api.post(root, headers=UI, json={**body, "partner_banner":{**grant,"end_s":3}}).json()["detail"]["code"] == "CUT_BANNER_GRANT_INVALID"
    assert api.post(root, headers=UI, json={**body, "partner_banner":{**grant,"digest":selected[0]}}).json()["detail"]["code"] == "CUT_BANNER_CHARACTER_REFERENCE"
    job = ok(stage())["job_id"]
    assert ok(stage())["job_id"] == job
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        receipt = ok(restarted.get(root + "/receipt", params={"job_id":job}))
        assert receipt["partner_banner"] == {"sha256":digest,"rights":"LICENSED","start_s":4,"end_s":6,
            "preset":"top-center-v1","permission_evidence_sha256":sha256(grant["evidence"].encode()).hexdigest()}
        options = ok(restarted.get(root + "-options"))
        assert options["dimensions"] == receipt["dimensions"]
        history = options["history"][0]
        assert history["partner_banner"] == grant and history["entry_id"] == receipt["entry_id"]
        preview_path = root + "/banner.png"
        banner_response = restarted.get(preview_path, params={"job_id": job})
        assert banner_response.status_code == 200 and banner_response.content == graphic
        assert banner_response.headers["content-type"] == "image/png"
        assert banner_response.headers["etag"] == f'"{digest}"'
        assert banner_response.headers["cache-control"] == "private, no-store"
        wrong_owner = restarted.get(preview_path.replace("/accounts/gaming/", "/accounts/food/"), params={"job_id": job})
        assert wrong_owner.status_code == 404
        path = tmp_path / "partner.mp4"
        preview = restarted.get(root + "/video", params={"job_id":job, "inline":"true"})
        assert preview.status_code == 200 and preview.headers["content-disposition"].startswith("inline;")
        path.write_bytes(preview.content)
        assert sha256(path.read_bytes()).hexdigest() == receipt["sha256"]
        width, height = receipt["dimensions"]
        for frame, white in [(95, False), (96, True), (120, True), (143, True), (144, False)]:
            args = [encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-i", str(path),
                    "-vf", f"select='eq(n,{frame})',format=rgb24,crop=1:1:{width//2}:{height//7}",
                    "-frames:v", "1", "-f", "rawvideo", "-"]
            pixel = subprocess.run(args, capture_output=True, check=True, timeout=30).stdout
            assert len(pixel) == 3 and (min(pixel) > 235) == white, (frame, pixel)
        handoff = ok(restarted.post(root + "/review", headers=UI, json={"job_id":job,"sha256":receipt["sha256"],
                     "audio_intent":"INTENTIONAL_SILENCE","rights_confirmed":True}))
        with engine.connect() as conn:
            assert conn.execute(select(ContentItem.rights_class_snapshot, ContentItem.current_review_decision_id)
                                .where(ContentItem.id == handoff["item_id"])).one() == ("LICENSED", None)
            assert conn.execute(select(Artifact.sha256, Artifact.rights_class)
                                .where(Artifact.id == job)).one() == (receipt["sha256"], "LICENSED")
        unavailable = restarted.get(root + "/edit-source.zip", params={"job_id":job, "include_audio_sources":"true"})
        assert unavailable.json()["detail"]["code"] == "CUT_AUDIO_SOURCES_UNAVAILABLE"


def test_saved_layer_edit_builds_a_new_master_with_exact_timing_and_original_audio(story, migrated, tmp_path):
    api, engine, _, selected, _, _ = story
    root, body = request_for(story)
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    encoder = encoding_binary(tools.ffmpeg, "ffmpeg")
    graphic = png((255, 255, 255, 128), width=96, height=24)
    banner = ok(api.post(f"{ROOT}/references?media=image&rights=LICENSED", headers=UI, content=graphic))
    line = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=owned_wave()))
    scene = ok(api.get(root + "-options"))["shots"][0]["scene_id"]
    original = {**body, "lines":[{"scene_id":scene, "visual_sha256":selected[0],
                "rights":"OWN", "evidence":"Synthetic local audio fixture", "caption":"Точная реплика",
                "digest":line["digest"], "push_in":False}],
                "partner_banner":{"digest":banner["digest"], "rights":"LICENSED", "evidence":"Test partner graphic",
                                  "start_s":4, "end_s":6}}
    revised = {**original, "caption_position":"middle",
               "partner_banner":{**original["partner_banner"], "start_s":7, "end_s":9, "width_percent":30}}
    assert api.post(root, headers=UI, json={**revised, "caption_position":"arbitrary"}).status_code == 422
    for bad in [24, 91, True, 30.5]:
        invalid = {**revised, "partner_banner":{**revised["partner_banner"], "width_percent":bad}}
        assert api.post(root, headers=UI, json=invalid).status_code == 422

    def render(client, request):
        queued = ok(client.post(root, headers=UI, json=request))
        assert queued["state"] == "QUEUED"
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
        job = queued["job_id"]
        record = ok(client.get(root, params={"job_id":job}))
        assert record["state"] == "COMPLETED", record
        return job, record["receipt"]

    old_job, old_receipt = render(api, original)
    with TestClient(create_app(settings)) as restarted:
        saved = ok(restarted.get(root + "-options"))["history"][0]
        assert saved["job_id"] == old_job and saved["current_entry"] is True
        assert saved["partner_banner"] == original["partner_banner"]
        new_job, new_receipt = render(restarted, revised)

    assert new_job != old_job and new_receipt["sha256"] != old_receipt["sha256"]
    assert new_receipt["frames"] == old_receipt["frames"]
    assert new_receipt["lines"] == old_receipt["lines"]
    assert new_receipt["partner_banner"]["width_percent"] == 30
    assert new_receipt["caption_position"] == "middle"
    assert [segment["action"] for segment in new_receipt["segments"]] == ["encode", "encode", "reuse"]
    assert new_receipt["segments"][2]["sha256"] == old_receipt["segments"][2]["sha256"]
    assert new_receipt["segments"][2]["read_from_job"] == old_job
    with TestClient(create_app(settings)) as reopened:
        assert ok(reopened.post(root, headers=UI, json=revised))["job_id"] == new_job
        history = {version["job_id"]:version for version in ok(reopened.get(root + "-options"))["history"]}
        assert history[new_job]["partner_banner"] == revised["partner_banner"]
        assert history[new_job]["caption_position"] == "middle"
        assert history[old_job]["partner_banner"] == original["partner_banner"]
        for job, receipt, name in [(old_job, old_receipt, "old"), (new_job, new_receipt, "new")]:
            exact = {"job_id":job}
            download = reopened.get(root + "/video", params=exact)
            preview = reopened.get(root + "/video", params={**exact, "inline":"true"})
            assert download.status_code == preview.status_code == 200
            assert sha256(download.content).hexdigest() == receipt["sha256"]
            handoff = ok(reopened.post(root + "/review", headers=UI, json=exact | {
                "sha256":receipt["sha256"], "audio_intent":"AUDIBLE", "rights_confirmed":True}))
            assert preview.content == download.content
            item_url = f"/api/accounts/gaming/content-items/{handoff['item_id']}"
            ok(reopened.post(item_url + "/approval-render", headers=UI, json={"edit_version_id":handoff["edit_version_id"]}))
            assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
            status = ok(reopened.get(item_url + "/approval-render"))["approval_render"]
            assert status["state"] == "READY", status
            master = reopened.get(item_url + "/approval-renders/" + status["artifact_id"])
            assert master.status_code == 200
            assert master.headers["etag"] == f'"{sha256(master.content).hexdigest()}"'
            with engine.connect() as conn:
                assert conn.execute(select(ContentItem.current_review_decision_id, Artifact.sha256)
                                    .join(Artifact, Artifact.id == job)
                                    .where(ContentItem.id == handoff["item_id"])).one() == (None, receipt["sha256"])
            (tmp_path / f"{name}.mp4").write_bytes(download.content)
            (tmp_path / f"{name}-review.mp4").write_bytes(master.content)
            (tmp_path / f"{name}.json").write_text(json.dumps(receipt), encoding="utf-8")

    def decode(name, *args):
        return subprocess.run([encoder, "-v", "error", "-i", str(tmp_path / f"{name}.mp4"), *args, "-"],
                              capture_output=True, check=True, timeout=30).stdout

    audio = decode("old", "-map", "0:a:0", "-f", "s16le")
    assert len(audio) >= 15 * 48_000 * 2 and any(audio)
    assert audio == decode("new", "-map", "0:a:0", "-f", "s16le")
    width, height = new_receipt["dimensions"]

    def pixel(name, frame, x):
        return tuple(decode(name, "-vf", f"select='eq(n,{frame})',format=rgb24,crop=1:1:{x}:{height//12+5}",
                            "-frames:v", "1", "-f", "rawvideo"))

    # Alpha 0.5 over red or green yields intermediate color. A second draw would raise blue to >190.
    cases = {"old": {95:False, 96:True, 143:True, 144:False, 168:False},
             "new": {96:False, 143:False, 167:False, 168:True, 215:True, 216:False}}
    for name, frames in cases.items():
        for frame, on in frames.items():
            assert (125 <= pixel(name, frame, width//2)[2] <= 170) is on, (name, frame)
    assert pixel("old", 98, width*3//10)[2] >= 125
    assert pixel("new", 168, width*3//10)[2] < 90

    def white_pixels(name, frame, y):
        rgb = decode(name, "-vf", f"select='eq(n,{frame})',format=rgb24,crop={width//2}:32:{width//4}:{y}",
                     "-frames:v", "1", "-f", "rawvideo")
        return sum(min(rgb[i:i+3]) >= 235 for i in range(0, len(rgb), 3))

    middle, bottom = int(height * 0.55) - 25, int(height * 0.88) - 25
    assert white_pixels("old", 24, bottom) > 30 and white_pixels("old", 24, middle) == 0
    assert white_pixels("new", 24, middle) > 30 and white_pixels("new", 24, bottom) == 0
    assert white_pixels("new", 50, middle) == 0


def test_animated_banner_uses_saved_frames_and_recovers_one_exact_export(story, migrated, tmp_path, monkeypatch):
    from factory.backend.creative import reference_cut as cuts
    from factory.backend.review import captions

    api, engine, _, selected, _, _ = story
    root, body = request_for(story)
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    encoder = encoding_binary(tools.ffmpeg, "ffmpeg")
    probe = encoding_binary(tools.ffprobe, "ffprobe")
    assert encoder and probe
    # Freeze two lines and the exact Inter face into the uploaded image.
    (tmp_path / "plate.png").write_bytes(png((255, 255, 255, 128), width=192, height=72))
    (tmp_path / "font.ttf").write_bytes(captions.FONT_FILE.read_bytes())
    (tmp_path / "label.txt").write_text("Partner workshop\nМастерская", encoding="utf-8")
    subprocess.run([encoder, "-v", "error", "-f", "image2", "-i", "plate.png",
                    "-vf", "format=rgba,drawtext=fontfile=font.ttf:textfile=label.txt:"
                    "fontsize=18:fontcolor=black:x=(w-tw)/2:y=(h-th)/2",
                    "-frames:v", "1", "-threads", "1", "-update", "1", "banner.png"],
                   cwd=tmp_path, check=True, timeout=30)
    graphic = ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI,
                          content=(tmp_path / "banner.png").read_bytes()))
    voice = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=owned_wave()))
    scene = ok(api.get(root + "-options"))["shots"][1]["scene_id"]
    control = {**body, "narration": {"digest": voice["digest"], "rights": "OWN", "evidence": "Owned test tone"},
               "lines": [{"scene_id": scene, "visual_sha256": selected[1],
                          "digest": voice["digest"], "rights": "OWN", "evidence": "Owned dialogue stand-in",
                          "caption": "Проверка двух строк субтитров при сохранении движения баннера.", "push_in": False}]}
    animated = {**control, "partner_banner": {"digest": graphic["digest"], "rights": "OWN", "evidence": "Owned test PNG",
                                             "start_s": 4, "end_s": 6, "width_percent": 30, "motion": "slide-fade-v1",
                                             "color_recipe": "review-sdr-v1"}}
    unknown = {**animated, "partner_banner": {**animated["partner_banner"], "motion": "future-preset"}}
    assert api.post(root, headers=UI, json=unknown).status_code == 422

    def run_worker():
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0

    def handoff(client, job, receipt):
        return ok(client.post(root + "/review", headers=UI, json={
            "job_id": job, "sha256": receipt["sha256"], "audio_intent": "AUDIBLE", "rights_confirmed": True,
        }))

    old_job = ok(api.post(root, headers=UI, json=control))["job_id"]
    run_worker()
    old_receipt = ok(api.get(root, params={"job_id": old_job}))["receipt"]
    old_review = handoff(api, old_job, old_receipt)
    interrupted = ok(api.post(root, headers=UI, json=animated))["job_id"]
    run = cuts.ffmpeg.run
    reached_encoder = False

    def interrupt_after_encoding(binary, arguments, **options):
        nonlocal reached_encoder
        outcome = run(binary, arguments, **options)
        if not reached_encoder and any("geq=" in arg for arg in arguments):
            assert outcome.ok, outcome.stderr
            reached_encoder = True
            assert JobQueue(engine).cancel(interrupted)
        return outcome

    with monkeypatch.context() as context:
        context.setattr(cuts.ffmpeg, "run", interrupt_after_encoding)
        run_worker()
    assert reached_encoder
    assert ok(api.get(root, params={"job_id": interrupted}))["state"] == "CANCELLED"
    assert api.get(root + "/video", params={"job_id": interrupted}).status_code == 409

    with TestClient(create_app(settings)) as reopened:
        retry = {**animated, "previous_job_id": interrupted}
        job = ok(reopened.post(root, headers=UI, json=retry))["job_id"]
        assert job not in {old_job, interrupted}
        run_worker()
        assert ok(reopened.post(root, headers=UI, json=retry))["job_id"] == job
        receipt = ok(reopened.get(root, params={"job_id": job}))["receipt"]
        history = {row["job_id"]: row for row in ok(reopened.get(root + "-options"))["history"]}
        assert set(history) == {old_job, job}
        assert history[job]["partner_banner"] == animated["partner_banner"]
        assert receipt["partner_banner"]["motion"] == {
            "preset": "slide-fade-v1", "fps": 24, "first_frame": 96, "end_frame_exclusive": 144,
        }
        assert [row["action"] for row in receipt["segments"]] == ["encode", "encode", "reuse"]
        assert receipt["segments"][2]["sha256"] == old_receipt["segments"][2]["sha256"]
        assert handoff(reopened, old_job, old_receipt)["item_id"] == old_review["item_id"]
        reviewed = handoff(reopened, job, receipt)
        assert reviewed["item_id"] != old_review["item_id"]
        with engine.connect() as conn:
            assert conn.execute(select(ContentItem.current_review_decision_id, Artifact.sha256)
                                .join(Artifact, Artifact.id == job)
                                .where(ContentItem.id == reviewed["item_id"])).one() == (None, receipt["sha256"])
        for key, name, saved in [(old_job, "control", old_receipt), (job, "animated", receipt)]:
            stream = reopened.get(root + "/video", params={"job_id": key, "inline": "true"})
            export = reopened.get(root + "/video", params={"job_id": key})
            assert stream.status_code == export.status_code == 200
            assert stream.content == export.content and sha256(export.content).hexdigest() == saved["sha256"]
            preview = {"job_id": key, "inline": "true"}
            size = len(export.content)
            sample = reopened.get(root + "/video", params=preview, headers={"Range": "bytes=24-39"})
            assert sample.status_code == 206 and sample.headers["Content-Range"] == f"bytes 24-39/{size}"
            assert sample.content == export.content[24:40]
            assert sample.headers["ETag"] == f'"{saved["sha256"]}"'
            tail = reopened.get(root + "/video", params=preview, headers={"Range": "bytes=-16"})
            assert tail.status_code == 206 and tail.content == export.content[-16:]
            outside = reopened.get(root + "/video", params=preview, headers={"Range": f"bytes={size}-"})
            assert outside.status_code == 416 and outside.headers["Content-Range"] == f"bytes */{size}"
            fresh = reopened.get(root + "/video", params=preview,
                                 headers={"Range": "bytes=24-39", "If-Range": '"older-master"'})
            assert fresh.status_code == 200 and fresh.content == export.content
            (tmp_path / f"{name}.mp4").write_bytes(export.content)
            (tmp_path / f"{name}.json").write_text(json.dumps(saved), encoding="utf-8")
        # Review uses its normal approval render without transferring an approval decision.
        item = f"/api/accounts/gaming/content-items/{reviewed['item_id']}"
        ok(reopened.post(item + "/approval-render", headers=UI, json={"edit_version_id": reviewed["edit_version_id"]}))
        run_worker()
        status = ok(reopened.get(item + "/approval-render"))["approval_render"]
        assert status["state"] == "READY", status
        master = reopened.get(item + "/approval-renders/" + status["artifact_id"])
        assert master.status_code == 200 and master.headers["etag"] == f'"{sha256(master.content).hexdigest()}"'
        (tmp_path / "review-master.mp4").write_bytes(master.content)

    def inspect(name, *args):
        return json.loads(subprocess.check_output([probe, "-v", "error", *args, "-of", "json",
                                                   str(tmp_path / f"{name}.mp4")], timeout=30))

    audio_args = ("-select_streams", "a:0", "-show_packets", "-show_data_hash", "sha256", "-show_entries",
                  "packet=pts,dts,duration,size,flags,data_hash:packet_side_data=side_data_type,skip_samples,discard_padding")
    expected_audio = inspect("control", *audio_args)
    assert expected_audio == inspect("animated", *audio_args)
    streams = inspect("animated", "-show_streams")["streams"]
    assert len(streams) == 2 and streams[1]["channels"] == 1
    assert [(s["codec_type"], s["start_time"], s["duration"]) for s in streams] == [
        ("video", "0.000000", "15.000000"), ("audio", "0.000000", "15.000000")]
    assert streams[0]["r_frame_rate"] == "24/1" and streams[0]["nb_frames"] == "360"

    width, height = receipt["dimensions"]
    frames = (95, 96, 102, 119, 120, 132, 143, 144)
    gate = "+".join(f"eq(n,{frame})" for frame in frames)

    def decode(name, *args):
        return subprocess.check_output([encoder, "-v", "error", "-i", str(tmp_path / f"{name}.mp4"),
                                        *args, "-"], timeout=30)

    frame_bytes = width * height * 3
    baseline, effect = [decode(name, "-an", "-vf", f"select='{gate}'", "-fps_mode", "passthrough",
                               "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo")
                        for name in ("control", "animated")]
    assert len(baseline) == len(effect) == frame_bytes * len(frames)
    # Allow two pixels of 4:2:0 placement rounding and up to 12 of 255 RGB
    # levels at the measured plate interior after color conversion and H.264.
    left = (width - width * 30 // 100) // 2
    measurements = []
    for index, frame in enumerate(frames):
        def pixel(image, x, y):
            at = index * frame_bytes + (y * width + x) * 3
            return image[at + 2]

        phase = max(0, min(1, (frame - 96) / 48))
        opacity = 128 / 255 * min(1, 4 * phase, 4 * (1 - phase))
        top = int(height / 12 + height / 24 * (1 - phase))
        x = left + 10
        y = top + 8
        base_blue = pixel(baseline, x, y)
        blue = pixel(effect, x, y)
        assert abs(blue - (base_blue + (255 - base_blue) * opacity)) <= 12, (frame, base_blue, blue)
        if 102 <= frame <= 132:
            first = next(row for row in range(height // 14, height // 6)
                         if pixel(effect, x, row) - pixel(baseline, x, row) > 24)
            assert abs(first - top) <= 2, (frame, first, top)
        # Sample the unchanged surrounding picture and the original caption area.
        for col, row in ((15, y), (width - 16, y), (width // 2, height // 2)):
            assert abs(pixel(effect, col, row) - pixel(baseline, col, row)) <= 5, (frame, col, row)
        measurements.append({"frame": frame, "expected_top": top, "alpha": opacity,
                             "control_blue": base_blue, "export_blue": blue})
    pcm = decode("control", "-map", "0:a:0", "-f", "s16le")
    assert pcm == decode("animated", "-map", "0:a:0", "-f", "s16le")
    assert all(any(pcm[n * 96_000:(n + 1) * 96_000]) for n in (0, 5))
    assert not any(pcm[3 * 96_000:4 * 96_000] + pcm[12 * 96_000:13 * 96_000])
    (tmp_path / "animation-evidence.json").write_text(json.dumps({
        "job": job, "old_job": old_job, "cancelled_job": interrupted, "review_item": reviewed["item_id"],
        "measurements": measurements, "decoded_pcm_sha256": sha256(pcm).hexdigest(),
        "audio_packets": len(expected_audio["packets"]), "export_sha256": receipt["sha256"],
        "font_sha256": captions.FONT_SHA256, "review_master_sha256": sha256(master.content).hexdigest(),
    }, indent=2), encoding="utf-8")


def hd_takes(encoder, tmp_path, *, tags=()):
    takes = []
    for i, color in enumerate(("0x34445c", "0x56667c", "0x788898")):
        path = tmp_path / f"take-{i}.mp4"
        subprocess.run([encoder, "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=720x1280:r=24:d=5",
                        "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", *tags, str(path)], check=True, timeout=30)
        takes.append(path.read_bytes())
    return takes


def test_hd_banner_recipe_matches_review_color_and_preserves_legacy_master(studio, migrated, tmp_path):
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    encoder = encoding_binary(tools.ffmpeg, "ffmpeg")
    probe = encoding_binary(tools.ffprobe, "ffprobe")
    assert encoder and probe
    takes = hd_takes(encoder, tmp_path)
    story = cut_story(studio, resolution="720p", ratio="9:16", video_takes=takes)
    api, engine, _, _, _, _ = story
    root, body = request_for(story)
    wave = owned_wave()
    voice = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=wave))
    rgba = (255, 235, 0, 240)
    graphic = ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI,
                          content=png(rgba, width=160, height=36)))
    control = {**body, "narration": {"digest": voice["digest"], "rights": "OWN", "evidence": "Owned HD test tone"}}
    still = {"digest": graphic["digest"], "rights": "OWN", "evidence": "Owned saturated PNG",
             "start_s": 4, "end_s": 11, "width_percent": 40}
    legacy = {**still, "motion": "slide-fade-v1"}
    corrected = {**legacy, "color_recipe": "review-sdr-v1"}
    assert api.post(root, headers=UI, json={**control, "partner_banner": {**corrected, "color_recipe": "future"}}).status_code == 422

    def work():
        assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0

    def export(client, name, grant, *, review=True):
        request = {**control, "partner_banner": grant}
        job = ok(client.post(root, headers=UI, json=request))["job_id"]
        work()
        saved = ok(client.get(root, params={"job_id": job}))
        assert saved["state"] == "COMPLETED", saved
        receipt = saved["receipt"]
        params = {"job_id": job}
        response = client.get(root + "/video", params=params)
        assert response.status_code == 200 and sha256(response.content).hexdigest() == receipt["sha256"]
        assert client.get(root + "/video", params={**params, "inline": "true"}).content == response.content
        (tmp_path / f"{name}-daily.mp4").write_bytes(response.content)
        if not review:
            return job, receipt, None, None
        handed = ok(client.post(root + "/review", headers=UI, json={**params, "sha256": receipt["sha256"],
                                                                    "audio_intent": "AUDIBLE", "rights_confirmed": True}))
        item = f"/api/accounts/gaming/content-items/{handed['item_id']}"
        ok(client.post(item + "/approval-render", headers=UI, json={"edit_version_id": handed["edit_version_id"]}))
        work()
        ready = ok(client.get(item + "/approval-render"))["approval_render"]
        path = item + "/approval-renders/" + ready["artifact_id"]
        master = client.get(path)
        digest = sha256(master.content).hexdigest()
        assert ready["state"] == "READY" and master.status_code == 200 and master.headers["etag"] == f'"{digest}"'
        (tmp_path / f"{name}-review.mp4").write_bytes(master.content)
        return job, receipt, path, digest

    export(api, "control", None)
    old_job, old_receipt, old_master, old_digest = export(api, "legacy", legacy)
    with TestClient(create_app(settings)) as reopened:
        new_job, receipt, new_master, _ = export(reopened, "motion", corrected)
        export(reopened, "still", {**still, "color_recipe": "review-sdr-v1"}, review=False)
        history = {row["job_id"]: row for row in ok(reopened.get(root + "-options"))["history"]}
        assert history[old_job]["partner_banner"] == legacy
        assert history[new_job]["partner_banner"] == corrected
        assert old_job != new_job and old_master != new_master
        assert "color_recipe" not in old_receipt["partner_banner"]
        assert receipt["partner_banner"]["color_recipe"] == "review-sdr-v1"
        assert receipt["partner_banner"]["motion"] == {"preset": "slide-fade-v1", "fps": 24,
                                                       "first_frame": 96, "end_frame_exclusive": 264}
        assert ok(reopened.post(root, headers=UI, json={**control, "partner_banner": legacy}))["job_id"] == old_job
        assert reopened.get(root + "/video", params={"job_id": old_job}).headers["etag"] == f'"{old_receipt["sha256"]}"'
        assert sha256(reopened.get(old_master).content).hexdigest() == old_digest
    with engine.connect() as conn:
        assert conn.scalar(select(CreativeReference.data).where(CreativeReference.digest == voice["digest"])) == wave

    def inspect(name, *args):
        return json.loads(subprocess.check_output([probe, "-v", "error", *args, "-of", "json",
                                                    str(tmp_path / f"{name}.mp4")], timeout=30))

    def rgb(name, fps, *, outside=False, stationary=False):
        y = ("ih/8" if outside else "ih/9" if stationary
             else f"ih/12+ih/24*(1-clip((n/{fps}-4)/7,0,1))+ih/36")
        x = "iw/8" if outside else "iw/2"
        filters = f"crop=2:2:{x}:'{y}',scale=in_color_matrix=bt709:in_range=limited,format=rgb24"
        raw = subprocess.check_output([encoder, "-v", "error", "-i", str(tmp_path / f"{name}.mp4"), "-an", "-vf", filters,
                                       "-fps_mode", "passthrough", "-threads", "1", "-f", "rawvideo", "-"], timeout=60)
        assert len(raw) == 15 * fps * 12
        return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 12)]

    audio = ("-select_streams", "a", "-show_packets", "-show_data_hash", "sha256", "-show_entries",
             "packet=stream_index,pts,dts,duration,size,flags,data_hash:packet_side_data=side_data_type,skip_samples,discard_padding")
    measurements = {}
    for stage, fps in (("daily", 24), ("review", 30)):
        baseline = rgb(f"control-{stage}", fps)
        original = rgb(f"legacy-{stage}", fps)
        enhanced = rgb(f"motion-{stage}", fps)

        def opacity(frame):
            phase = (frame / fps - 4) / 7
            return rgba[3] / 255 * max(0, min(1, 4 * phase, 4 * (1 - phase)))

        def errors(samples):
            return [max(abs(observed - (base + (target - base) * opacity(i)))
                        for observed, base, target in zip(result, pixel, rgba[:3], strict=True))
                    for i, (result, pixel) in enumerate(zip(samples, baseline, strict=True))]

        old_errors, new_errors = errors(original), errors(enhanced)
        assert max(new_errors) <= 12, (stage, max(new_errors))
        assert max(old_errors) > max(new_errors) + 2, (stage, max(old_errors), max(new_errors))
        outside = [rgb(f"{name}-{stage}", fps, outside=True) for name in ("control", "motion")]
        outside_peak = max(abs(a - b) for old, new in zip(*outside, strict=True) for a, b in zip(old, new, strict=True))
        assert outside_peak <= 5, (stage, outside_peak)
        for i in (0, 4 * fps - 1, 4 * fps, 11 * fps, 11 * fps + 1, len(baseline) - 1):
            assert new_errors[i] <= 5, (stage, i, new_errors[i])
        expected_audio = inspect(f"control-{stage}", *audio)
        assert len(expected_audio["packets"]) == 705
        assert expected_audio == inspect(f"motion-{stage}", *audio)
        streams = inspect(f"motion-{stage}", "-show_streams")["streams"]
        assert [(stream["codec_type"], stream["start_time"], stream["duration"]) for stream in streams] == [
            ("video", "0.000000", "15.000000"), ("audio", "0.000000", "15.000000")]
        if stage == "review":
            assert (streams[0]["color_space"], streams[0]["color_range"]) == ("bt709", "tv")
        measurements[stage] = {"peak_error_legacy": max(old_errors), "peak_error_corrected": max(new_errors),
                               "out_of_area_peak_error": outside_peak, "same_audio_packets": 705}

    base = rgb("control-daily", 24, stationary=True)[180]
    sampled = rgb("still-daily", 24, stationary=True)[180]
    assert max(abs(c - (p + (q - p) * rgba[3] / 255)) for p, q, c in zip(base, rgba[:3], sampled, strict=True)) <= 12
    (tmp_path / "hd-color-evidence.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")


def test_hd_banner_recipe_preserves_explicit_601_source(studio, migrated, tmp_path):
    from factory.backend.creative import reference_cut as cuts

    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    encoder = encoding_binary(tools.ffmpeg, "ffmpeg")
    probe = encoding_binary(tools.ffprobe, "ffprobe")
    assert encoder and probe
    takes = hd_takes(encoder, tmp_path, tags=("-colorspace", "smpte170m", "-color_range", "tv"))
    api, engine, packet, selected, _, _ = cut_story(studio, resolution="720p", ratio="9:16", video_takes=takes)
    png_sha = ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI,
                          content=png((255, 235, 0, 240), width=160, height=36)))["digest"]
    banner = {"digest": png_sha, "rights": "OWN", "evidence": "Owned test PNG", "start_s": 4, "end_s": 6,
              "width_percent": 40, "motion": "slide-fade-v1"}
    legacy = cuts.create_cut(settings, engine, "gaming", packet, selected, tmp_path / "legacy", partner_banner=banner)
    marked = cuts.create_cut(settings, engine, "gaming", packet, selected, tmp_path / "versioned",
                             partner_banner={**banner, "color_recipe": "review-sdr-v1"})
    assert legacy["sha256"] == marked["sha256"]
    output = tmp_path / "versioned/cut/reference-cut.mp4"
    stream = cuts._probe(probe, output, "mov", output.parent)[0]
    assert (stream["color_space"], stream["color_range"]) == ("smpte170m", "tv")


def add_recording(api, body):
    response = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=owned_wave()))
    return {**body, "narration": {"digest": response["digest"], "rights": "OWN", "evidence": "Test recording"}}


def test_daily_edit_source_exports_verified_narration_and_bound_dialogue(story, migrated, tmp_path):
    api, engine, _, selected, actor, actor_payload = story
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    root, body = request_for(story)
    second = ok(api.get(root + "-options"))["shots"][1]
    stereo = tmp_path / "stereo.wav"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "wav", "-i", "pipe:0",
                    "-af", "pan=stereo|c0=c0|c1=0.25*c0", str(stereo)],
                   input=owned_wave(seconds=3), check=True, timeout=30)
    narration, dialogue = stereo.read_bytes(), owned_wave()

    def grant(audio, rights):
        uploaded = ok(api.post(f"{ROOT}/references?media=audio&rights={rights}", headers=UI, content=audio))
        return {"digest":uploaded["digest"], "rights":rights, "evidence":"Synthetic recording for the edit"}

    narration_grant = grant(narration, "OWN")
    dialogue_grant = grant(dialogue, "LICENSED")
    body.update(narration=narration_grant, lines=[{**dialogue_grant, "scene_id":second["scene_id"],
                "visual_sha256":selected[1], "push_in":False, "caption":"Точная реплика"}])
    job = ok(api.post(root, json=body, headers=UI))["job_id"]
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    url = root + "/edit-source.zip"
    params = {"job_id":job, "include_audio_sources":"true"}
    with TestClient(create_app(settings)) as restarted:
        receipt = ok(restarted.get(root + "/receipt", params={"job_id":job}))
        bundle = restarted.get(url, params=params)
        assert bundle.status_code == 200 and bundle.headers["cache-control"] == "private, no-store"
        assert bundle.headers["content-disposition"] == f'attachment; filename="edit-source-audio-{job}.zip"'
        assert restarted.get(url, params=params).content == bundle.content
        assert restarted.get(url.replace("/gaming/", "/food/"), params=params).status_code == 404
        with ZipFile(BytesIO(bundle.content)) as archive:
            assert archive.namelist() == ["reference-cut.mp4", "receipt.json", "narration.wav", "dialogue-02.wav",
                                         "audio-sources.json", "audio-sources.lof"]
            assert sha256(archive.read("reference-cut.mp4")).hexdigest() == receipt["sha256"]
            assert json.loads(archive.read("receipt.json")) == receipt
            assert archive.read("narration.wav") == narration
            assert archive.read("dialogue-02.wav") == dialogue
            imported = json.loads(archive.read("audio-sources.json"))
            assert imported["time_domain"] == "FINAL" and imported["master_sha256"] == receipt["sha256"]
            assert imported["job_id"] == job
            first, second_track = imported["tracks"]
            assert first == {**receipt["narration"], "file":"narration.wav", "kind":"narration", "start_us":0}
            line = dict(receipt["lines"][second["scene_id"]])
            line.pop("caption")
            assert second_track == {**line, "file":"dialogue-02.wav", "kind":"dialogue",
                                    "start_us":5_000_000, "scene_id":second["scene_id"]}
            assert (first["channels"], second_track["channels"]) == (2, 1)
            assert archive.read("audio-sources.lof") == b'file "narration.wav" offset 0\nfile "dialogue-02.wav" offset 5\n'
        (tmp_path / "edit-source-audio.zip").write_bytes(bundle.content)
        uncorrupted = CreativeReference.__table__
        write_blob = uncorrupted.update().where(uncorrupted.c.digest == dialogue_grant["digest"])
        with write_transaction(engine) as conn:
            conn.execute(write_blob.values(data=b"?" * len(dialogue)))
        assert restarted.get(url, params=params).json()["detail"]["code"] == "CUT_NARRATION_CHANGED"
        with write_transaction(engine) as conn:
            conn.execute(write_blob.values(data=dialogue))
        consent = str(uuid4())
        ok(restarted.put(f"{ROOT}/consents/{consent}?expected=0", headers=UI, json={
            "evidence":"Local planning only", "subject":actor, "status":"ACTIVE"}))
        voice = {"role":"voice", "media":"audio", **dialogue_grant}
        ok(restarted.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={
            **actor_payload, "consent":consent, "references":[*actor_payload["references"], voice]}))
        assert restarted.get(url, params=params).json()["detail"]["code"] == "CUT_PLANNING_VOICE_RESTRICTED"


def test_returned_mp4_stays_on_its_frozen_shot_and_requires_current_permission(story, migrated, tmp_path):
    api, engine, _, selected, _, _ = story
    root, body = request_for(story)
    options = ok(api.get(root + "-options"))
    shot, other = options["shots"][:2]
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    path = tmp_path / "synthetic-provider-output.mp4"
    subprocess.run([encoding_binary(tools.ffmpeg, "ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
        "testsrc2=size=128x96:rate=24:duration=6", "-c:v", "libx264", "-threads", "1", str(path)],
        check=True, timeout=30)
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    upload = "/creative-library/references?media=video&rights=LICENSED"
    grant = {"packet_sha256": body["packet_sha256"], "scene_id": shot["scene_id"], "direction_sha256": shot["direction_sha256"],
             "digest": digest, "rights": "LICENSED", "evidence": "Original synthetic footage for a local edit",
             "provider": "Offline test renderer", "fictional_visual_only": True}
    def attach(**changes):
        return api.post(root + "/returned-takes", headers=UI, json={**grant, **changes})
    ok(api.post("/api/accounts/food" + upload, headers=UI, content=data))
    assert attach().json()["detail"]["code"] == "CUT_TAKE_UNAVAILABLE"
    ok(api.post("/api/accounts/gaming" + upload, headers=UI, content=data))
    assert attach(packet_sha256="0"*64).status_code == 409
    assert attach(direction_sha256="0"*64).status_code == 409
    assert attach(fictional_visual_only=False).status_code == 422
    assert attach(digest=selected[0]).json()["detail"]["code"] == "CUT_TAKE_CHARACTER_REFERENCE"
    identity = ok(attach())["grant_sha256"]
    assert ok(attach())["grant_sha256"] == identity
    assert attach(rights="OWN").status_code == 409
    shots = ok(api.get(root + "-options"))["shots"]
    assert shot["prompt"] and [o["grant_sha256"] for o in shots[0]["options"] if o["digest"] == digest] == [identity]
    assert not any(o["digest"] == digest for s in shots[1:] for o in s["options"])
    choices = [digest, *selected[1:]]
    def queue(items):
        return api.post(root, headers=UI, json={**body, "choices": items})
    assert queue([selected[0],digest,*selected[2:]]).status_code == 409
    job = ok(queue(choices))["job_id"]
    assert ok(queue(choices))["job_id"] == job
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        params = {"job_id": job}
        receipt = ok(restarted.get(root + "/receipt", params=params))
        frame = receipt["frames"][0]
        assert (frame["scene_id"], frame["sha256"], frame["grant_sha256"], frame["rights"], frame["provider"]) == (
            shot["scene_id"], digest, identity, "LICENSED", grant["provider"])
        assert receipt["audio"] == "silent_aac" and receipt["duration_s"] == 15
        withdraw = {"packet_sha256":body["packet_sha256"], "scene_id":shot["scene_id"], "digest":digest, "grant_sha256":identity}
        url = root + "/returned-takes/withdraw"
        assert restarted.post(url, headers=UI, json={**withdraw,"scene_id":other["scene_id"]}).status_code == 404
        assert ok(restarted.post(url, headers=UI, json=withdraw)) == {"withdrawn": True}
        assert ok(restarted.post(url, headers=UI, json=withdraw)) == {"withdrawn": True}
        assert restarted.get(root + "/receipt", params=params).status_code == 409
        assert not any(o["digest"] == digest for s in ok(restarted.get(root + "-options"))["shots"] for o in s["options"])
    assert attach().status_code == 409


@pytest.mark.parametrize("moving", [False, True])
def test_exact_job_real_cut_wav_restart_scoped_download_and_revocation(story, migrated, moving):
    api, engine, packet, selected, actor, character = story
    root, body = request_for(story)
    settings = media_settings(migrated)
    tools_or_skip(settings)
    assert ok(api.get(root)) == {"job_id": None, "state": "NOT_STARTED", "receipt": None, "error_code": None}
    options = ok(api.get(root + "-options"))
    assert options["packet_sha256"] == body["packet_sha256"]
    assert [(s["number"], [r["digest"] for r in s["options"]]) for s in options["shots"]] == list(enumerate(
        ([digest] for digest in selected), start=1))
    body = add_recording(api, body)
    if moving:
        body["push_in_shots"] = [3, 1]
    queued = ok(api.post(root, json=body, headers=UI))
    assert queued["state"] == "QUEUED"
    exact = {"job_id": queued["job_id"]}
    assert api.get(root + "/video", params=exact).status_code == 409
    assert api.get(root + "/edit-source.zip", params=exact).status_code == 409
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with TestClient(create_app(settings)) as restarted:
        finished = ok(restarted.get(root, params=exact))
        assert finished["state"] == "COMPLETED", finished
        receipt = ok(restarted.get(root + "/receipt", params=exact))
        assert finished["receipt"] == receipt == ok(restarted.post(root, json=body, headers=UI))["receipt"]
        if moving:
            assert ok(restarted.post(root, json={**body, "push_in_shots":[1, 3, 1]}, headers=UI))["job_id"] == queued["job_id"]
        assert [f["shot"] for f in receipt["frames"] if f.get("camera_effect") == "push_in_2d"] == ([1, 3] if moving else [])
        video = restarted.get(root + "/video", params=exact)
        assert sha256(video.content).hexdigest() == receipt["sha256"] and len(video.content) == receipt["size_bytes"]
        bundle = restarted.get(root + "/edit-source.zip", params=exact)
        assert bundle.status_code == 200 and bundle.headers["content-type"] == "application/zip"
        assert bundle.headers["cache-control"] == "private, no-store"
        assert bundle.headers["content-disposition"] == f'attachment; filename="edit-source-{queued["job_id"]}.zip"'
        with ZipFile(BytesIO(bundle.content)) as archive:
            assert archive.namelist() == ["reference-cut.mp4", "receipt.json"]
            assert archive.read("reference-cut.mp4") == video.content
            assert json.loads(archive.read("receipt.json")) == receipt
        assert restarted.get(root + "/edit-source.zip", params=exact).content == bundle.content
        blob = CreativeReference.__table__
        with write_transaction(engine) as conn:
            conn.execute(blob.update().where(blob.c.digest == receipt["sha256"]).values(data=b"?" * len(video.content)))
        for suffix in ("/video", "/receipt", "/edit-source.zip"):
            assert restarted.get(root + suffix, params=exact).json()["detail"]["code"] == "CUT_OUTPUT_CHANGED"
        with write_transaction(engine) as conn:
            conn.execute(blob.update().where(blob.c.digest == receipt["sha256"]).values(data=video.content))
        assert [r["sha256"] for r in receipt["frames"]] == selected
        assert receipt["approval"] is None and receipt["model"] is None and receipt["narration"]["sha256"] == body["narration"]["digest"]
        second = prepare(restarted, "gaming", DAY + timedelta(days=1))
        for other in (root.replace("/gaming/", "/food/"), root.replace(packet["entry_id"], second["id"])):
            assert restarted.get(other + "/video", params=exact).status_code == 404
            assert restarted.get(other + "/edit-source.zip", params=exact).status_code == 404
        assert restarted.get(root + "/receipt", params={"job_id": new_ulid()}).status_code == 404
        ok(restarted.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**character, "references": []}))
        assert ok(restarted.get(root))["receipt"] is None
        queued_receipts = ok(restarted.get("/api/queue/jobs", params={"account": "gaming"}))["jobs"]
        assert next(j for j in queued_receipts if j["id"] == queued["job_id"])["result"] is None
        for suffix in ("/video", "/receipt", "/edit-source.zip"):
            denied = restarted.get(root + suffix, params=exact)
            assert denied.status_code == 409 and denied.json()["detail"]["code"] == "CUT_REFERENCE_PERMISSION_REQUIRED"


def test_click_replay_concurrency_explicit_recovery_and_dispatch_validation(story, migrated):
    api, engine, packet, _, actor, character = story
    root, body = request_for(story)
    assert api.post(root, headers=UI, json={**body, "confirmed": False}).status_code == 422
    stale = api.post(root, headers=UI, json={**body, "packet_sha256": "0" * 64})
    assert stale.json()["detail"]["code"] == "CUT_PACKET_STALE"
    assert api.post(root, headers=UI, json={**body, "choices": body["choices"][::-1]}).status_code == 409
    with ThreadPoolExecutor(max_workers=4) as pool:
        attempts = list(pool.map(lambda _: assembly.enqueue(engine, "gaming", packet["entry_id"],
                                {**body, "narration": None})["job_id"], range(8)))
    first, = set(attempts)
    changed = add_recording(api, body)
    assert api.post(root, headers=UI, json=changed).json()["detail"]["code"] == "CUT_JOB_IN_PROGRESS"
    assert JobQueue(engine).cancel(first)
    assert ok(api.post(root, headers=UI, json=body))["state"] == "CANCELLED"
    recovered = ok(api.post(root, headers=UI, json={**body, "previous_job_id": first}))
    assert recovered["job_id"] != first and recovered["state"] == "QUEUED"
    assert ok(api.post(root, headers=UI, json={**body, "previous_job_id": first})) == recovered
    ok(api.put(f"{ROOT}/characters/{actor}?expected=1", json={**character, "references": []}, headers=UI))
    assert Worker(media_settings(migrated), engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    assert ok(api.get(root)) == {**recovered, "state": "FAILED", "error_code": "CUT_REFERENCE_PERMISSION_REQUIRED"}
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == assembly.STAGE)) == 2


def test_fence_loss_during_encoding_cannot_make_bytes_visible(story, migrated, tmp_path, monkeypatch):
    api, engine, packet, selected, _, _ = story
    root, body = request_for(story)
    key = ok(api.post(root, headers=UI, json=body))["job_id"]
    q = JobQueue(engine)
    lease = q.lease("test-worker", ResourceClass.CPU, job_id=key)
    q.start(lease)
    blob = b"isolated simulated encoded output"
    digest = sha256(blob).hexdigest()

    def interrupt(*args, **kwargs):
        out = Path(args[5]) / "cut"
        assert out.parent.parent.name.startswith(f"cut-{key[-8:]}-")
        out.mkdir(parents=True)
        (out / "reference-cut.mp4").write_bytes(blob)
        assert q.cancel(key)
        return {**{k: packet[k] for k in ("account_slug", "entry_id", "plan_sha256", "packet_sha256")},
                "schema": "factory.reference-cut.v1", "method": "LOCAL_REFERENCE_EDIT",
                "frames": [{"sha256": d} for d in selected], "sha256": digest, "size_bytes": len(blob)}

    monkeypatch.setattr(assembly.cuts, "create_cut", interrupt)
    scratch = tmp_path / "job-scratch"
    scratch.mkdir()
    ctx = SimpleNamespace(lease=lease, settings=media_settings(migrated), engine=engine, cancel=Event(),
                          check_cancelled=lambda: None, temp_dir=scratch)
    with pytest.raises(LeaseLost):
        assembly.render(ctx)
    assert ok(api.get(root))["state"] == "CANCELLED"
    assert api.get(root + "/video", params={"job_id": key}).status_code == 409
    with engine.connect() as conn:
        assert conn.scalar(select(CreativeReference.digest).where(CreativeReference.digest == digest)) is None
    assert not list(scratch.iterdir())


def test_low_disk_prevents_encoder_start(story, migrated, monkeypatch):
    api, engine, _, _, _, _ = story
    root, body = request_for(story)
    ok(api.post(root, headers=UI, json=body))
    monkeypatch.setattr(assembly, "shutil", SimpleNamespace(disk_usage=lambda _: SimpleNamespace(free=5)))
    monkeypatch.setattr(assembly.cuts, "create_cut", lambda *_a, **_kw: pytest.fail("Unexpected encode"))
    assert Worker(media_settings(migrated), engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    status = ok(api.get(root))
    assert status["state"] == "FAILED" and status["error_code"] == "CUT_INSUFFICIENT_SPACE"
