import json
import math
import os
import struct
import wave
import zlib
from zipfile import ZipFile
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest

from factory import cli
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.creative import edit_timeline, reference_cut as cuts
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily
from test_creative_library import ROOT, UI, character, plan, studio
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


def png(color, *, width=32, height=32):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    pixels = (b"\x00" + bytes(color) * width) * height
    color_type = 6 if len(color) == 4 else 2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


COLORS = ((224, 40, 32), (36, 218, 64), (44, 50, 222))


def owned_wave(seconds=2):
    buf = BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        wav.writeframes(b"".join(struct.pack("<h", round(9000 * math.sin(2*math.pi*440*t/16000)))
                                 for t in range(int(16000 * seconds))))
    return buf.getvalue()


@pytest.fixture
def story(studio):
    return cut_story(studio)


def cut_story(studio, *, resolution="480p", ratio="1:1", video_takes=None):
    api, engine = studio
    refs = []
    media = "video" if video_takes else "image"
    for role, blob in zip(("front", "three_quarter", "profile"), video_takes or [png(rgb) for rgb in COLORS], strict=True):
        response = api.post(f"{ROOT}/references?media={media}&rights=OWN", headers=UI, content=blob)
        assert response.status_code == 200
        digest = sha256(blob).hexdigest()
        refs.append({"role": role, "digest": digest, "media": media, "rights": "OWN", "evidence": "Local test artwork"})
    actor, payload = character(api, references=refs)
    sheet = str(uuid4())
    description = plan(actor)
    description.update(profile="structured_previs", resolution=resolution, ratio=ratio)
    for shot, pin in zip(description["shots"], refs, strict=True):
        shot["bindings"] = [f"{actor}:{pin['role']}:{pin['digest']}"]
    frozen = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=description)
    assert frozen.status_code == 200
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    packet = social_daily.production_packet(engine, "gaming", entry["id"])
    return api, engine, packet, [r["digest"] for r in refs], actor, payload


@pytest.mark.skipif(os.name != "nt", reason="Windows CreateProcess working-directory limit")
def test_windows_long_cut_parent(story, migrated, tmp_path):
    _, engine, packet, selected, _, _ = story
    settings = media_settings(migrated)
    tools_or_skip(settings)
    # The former scratch folder reached 259 UTF-16 units even with a valid 237-unit parent.
    base = tmp_path.resolve()
    count = 236 - len(str(base).encode("utf-16-le")) // 2
    assert count > 0
    parent = base / ("д" * count)
    parent.mkdir()
    out = parent / "output"
    receipt = cuts.create_cut(settings, engine, "gaming", packet, selected, out)
    assert receipt["sha256"] == sha256_file(out / "cut" / "reference-cut.mp4")
    assert list(parent.iterdir()) == [out]


def test_cli_exports_exact_frames_with_separate_receipt(story, migrated, tmp_path, monkeypatch):
    api, _, packet, selected, _, _ = story
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    source = tmp_path / "packet.json"
    source.write_text(json.dumps(packet), encoding="utf8")
    out = tmp_path / "Export"
    args = ["creative-cut", "--account", "gaming", "--packet", str(source), "--out", str(out)]
    for digest in selected:
        args.extend(("--shot", digest))
    raw = owned_wave()
    upload = api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=raw)
    assert upload.status_code == 200
    narration = sha256(raw).hexdigest()
    args.extend(("--narration", narration, "--narration-rights", "OWN", "--narration-evidence", "Own test waveform"))
    assert cli.main(args) == 0
    output = out / "cut" / "reference-cut.mp4"
    receipt = json.loads((out / "cut" / "receipt.json").read_text(encoding="utf8"))
    assert receipt["sha256"] == sha256_file(output)
    assert receipt["packet_sha256"] == packet["packet_sha256"] and receipt["model"] is None
    assert receipt["approval"] is None and [r["sha256"] for r in receipt["frames"]] == selected
    assert receipt["narration"]["sha256"] == narration and receipt["narration"]["sample_count"] == 32000
    # Decode real frames on both sides of both five-second cuts and verify their colour.
    probe_file = tmp_path / "samples.rgb"
    filt = "select='eq(n,0)+eq(n,119)+eq(n,120)+eq(n,239)+eq(n,240)+eq(n,359)',crop=2:2:(iw-2)/2:(ih-2)/2"
    decode = ffmpeg.run(tools.ffmpeg, ["-v","error","-i",str(output),"-an","-vf",filt,"-fps_mode","passthrough",
        "-threads","1","-f","rawvideo","-pix_fmt","rgb24",str(probe_file)],timeout=30)
    assert decode.ok, decode.stderr
    samples = probe_file.read_bytes()
    assert len(samples) == 6 * 12
    for i, color in enumerate((COLORS[0], COLORS[0], COLORS[1], COLORS[1], COLORS[2], COLORS[2])):
        assert max(abs(a-b) for a,b in zip(samples[i*12:i*12+3], color, strict=True)) < 8
    # The authorized recording is present at the start and padded after it ends.
    for sec in (1, 4):
        sample = tmp_path / f"audio-{sec}.pcm"
        audio = ffmpeg.run(tools.ffmpeg, ["-v","error","-ss",str(sec),"-i",str(output),"-t","0.1","-vn",
            "-ar","16000","-ac","1","-f","s16le",str(sample)], timeout=20)
        assert audio.ok, audio.stderr
        samples = list(struct.iter_unpack("<h", sample.read_bytes()))
        assert len(samples) == 1600
        peak = max(abs(s[0]) for s in samples)
        assert peak > 7000 if sec == 1 else peak < 25
    assert cli.main(args) == 1 and sha256_file(output) == receipt["sha256"]


def test_portable_edit_project_reopens_with_exact_ranges(story, migrated, tmp_path, monkeypatch):
    otio = pytest.importorskip("opentimelineio")
    _, engine, packet, selected, _, _ = story
    settings = media_settings(migrated)
    tools_or_skip(settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    cuts.create_cut(settings, engine, "gaming", packet, selected, tmp_path / "edition")
    cut = tmp_path / "edition" / "cut"
    output = tmp_path / "daily.otioz"
    args = ["export-timeline", "--cut", str(cut), "--out", str(output)]
    assert cli.main(args) == 0
    digest = sha256_file(output)
    assert cli.main(args) == 1 and sha256_file(output) == digest
    received = tmp_path / "received"
    received.mkdir()
    project = otio.adapters.read_from_file(str(output), extract_to_directory=str(received))
    video, audio = project.tracks
    assert [clip.source_range.start_time.to_frames() for clip in video] == [0, 120, 240]
    assert [clip.duration().to_frames() for clip in video] == [120] * 3
    assert audio[0].duration().to_frames() == 360
    for clip in project.find_clips():
        assert clip.media_reference.target_url in {"media/picture.mp4", "media/mix.m4a"}
        assert (received / clip.media_reference.target_url).is_file()
    desktop = tmp_path / "Desktop project"
    unpack = ["unpack-timeline", "--bundle", str(output), "--out", str(desktop)]
    assert cli.main(unpack) == 0
    editor = otio.adapters.read_from_file(str(desktop/"project/edit.otio"))
    assert editor.global_start_time == otio.opentime.RationalTime(0,24)
    assert [clip.source_range for clip in editor.find_clips()] == [clip.source_range for clip in project.find_clips()]
    for clip in editor.find_clips():
        media = Path(clip.media_reference.target_url)
        assert media.is_absolute() and media.parent == desktop/"project/media"
        assert sha256_file(media) == sha256_file(received/"media"/media.name)
    assert cli.main(unpack) == 1 and sha256_file(output) == digest
    with ZipFile(output) as archive:
        media_bytes = sum(archive.getinfo(name).file_size for name in ("media/picture.mp4", "media/mix.m4a"))
    bounded = tmp_path / "bounded"
    with monkeypatch.context() as limits:
        limits.setattr(edit_timeline, "MAX_PROJECT_MEDIA_BYTES", media_bytes - 1)
        with pytest.raises(ValueError, match="project size limit"):
            edit_timeline.unpack_timeline(output, bounded)
        assert not bounded.exists()
        limits.setattr(edit_timeline, "MAX_PROJECT_MEDIA_BYTES", media_bytes)
        assert edit_timeline.unpack_timeline(output, bounded).is_file()
    broken = tmp_path / "missing-mix.otioz"
    with ZipFile(output) as original, ZipFile(broken, "w") as archive:
        for name in original.namelist():
            if name != "media/mix.m4a":
                archive.writestr(name, original.read(name))
    assert cli.main(["unpack-timeline","--bundle",str(broken),"--out",str(tmp_path/"broken")]) == 1
    assert not (tmp_path/"broken").exists()
    receipt = json.loads((cut / "receipt.json").read_bytes())
    new = tmp_path / "invalid.otioz"
    bad_args = [*args[:-1], str(new)]
    for invalid in ({**receipt, "sha256": "0"*64},
                    {**receipt, "frames": receipt["frames"][1:]},
                    {**receipt, "fps": 30}):
        (cut / "receipt.json").write_text(json.dumps(invalid), encoding="utf-8")
        assert cli.main(bad_args) == 1 and not new.exists()


def test_portable_edit_project_from_daily_download(story, migrated, tmp_path, monkeypatch):
    otio = pytest.importorskip("opentimelineio")
    from factory.backend.jobs.states import ResourceClass
    from factory.backend.workers.runner import Worker

    api, engine, packet, selected, _, _ = story
    settings = media_settings(migrated)
    tools_or_skip(settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    root = f"/api/accounts/gaming/social/daily/entries/{packet['entry_id']}/assembly"
    queued = api.post(root, headers=UI, json={
        "packet_sha256": packet["packet_sha256"], "choices": selected, "confirmed": True,
    })
    queued.raise_for_status()
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    bundle = api.get(root + "/edit-source.zip", params={"job_id": queued.json()["job_id"]})
    bundle.raise_for_status()
    cut = tmp_path / "edit-source"
    cut.mkdir()
    with ZipFile(BytesIO(bundle.content)) as archive:
        for name in ("receipt.json", "reference-cut.mp4"):
            (cut / name).write_bytes(archive.read(name))
    editor_file = tmp_path / "daily.otioz"
    assert cli.main(["export-timeline", "--cut", str(cut), "--out", str(editor_file)]) == 0
    timeline = otio.adapters.read_from_file(str(editor_file))
    assert timeline.metadata["factory"]["master_sha256"] == sha256_file(cut / "reference-cut.mp4")
    assert [clip.duration().to_frames() for clip in timeline.tracks[0]] == [120, 120, 120]
    assert timeline.tracks[1][0].duration().to_frames() == 360


def test_portable_edit_project_shares_stream_budget_between_tracks():
    picture, mix = BytesIO(), BytesIO()
    remaining = edit_timeline._copy_project_media(BytesIO(b"video"), picture, 7)
    assert remaining == 2 and picture.getvalue() == b"video"
    with pytest.raises(ValueError, match="project size limit"):
        edit_timeline._copy_project_media(BytesIO(b"mix"), mix, remaining)
    assert mix.getvalue() == b""
    assert edit_timeline._copy_project_media(BytesIO(b"ok"), mix, remaining) == 0


def test_portable_edit_project_downloads_original_tracks_and_relinks_moved_media(story, migrated, tmp_path, monkeypatch):
    otio = pytest.importorskip("opentimelineio")
    from factory.backend.jobs.states import ResourceClass
    from factory.backend.workers.runner import Worker

    api, engine, packet, selected, _, _ = story
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    root = f"/api/accounts/gaming/social/daily/entries/{packet['entry_id']}/assembly"
    options = api.get(root + "-options").json()
    assert options["source_timeline_available"] is True
    scene = options["shots"][1]["scene_id"]
    narration, dialogue = owned_wave(3), owned_wave(1.37)
    grants = []
    for data in (narration, dialogue):
        uploaded = api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=data)
        uploaded.raise_for_status()
        grants.append({"digest":uploaded.json()["digest"], "rights":"OWN", "evidence":"Synthetic local recording"})
    queued = api.post(root, headers=UI, json={
        "packet_sha256":packet["packet_sha256"], "choices":selected, "confirmed":True, "narration":grants[0],
        "lines":[{**grants[1], "scene_id":scene, "visual_sha256":selected[1], "push_in":False, "caption":"Saved line"}],
    })
    queued.raise_for_status()
    job = queued.json()["job_id"]
    params, route = {"job_id":job}, root + "/edit-source.otioz"
    assert api.get(route, params=params).status_code == 409
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    with monkeypatch.context() as optional:
        optional.setattr(edit_timeline, "available", lambda: False)
        assert api.get(route, params=params).json()["detail"]["code"] == "CUT_TIMELINE_EDITING_EXTRA_REQUIRED"
    assert api.get(route.replace("/gaming/", "/food/"), params=params).status_code == 404
    response = api.get(route, params=params)
    response.raise_for_status()
    assert response.headers["content-disposition"] == f'attachment; filename="edit-source-{job}.otioz"'
    assert response.headers["cache-control"] == "private, no-store"
    assert not list(migrated.temp_dir.glob("daily-otio-*"))
    bundle = tmp_path / "downloaded.otioz"
    bundle.write_bytes(response.content)
    with ZipFile(bundle) as archive:
        assert set(archive.namelist()) == {"version.txt", "content.otio", "media/picture.mp4",
                                         "media/narration.wav", "media/dialogue-02.wav"}
        assert archive.read("media/narration.wav") == narration
        assert archive.read("media/dialogue-02.wav") == dialogue

    transport = tmp_path / "transported.otioz"
    bundle.rename(transport)
    editor = edit_timeline.unpack_timeline(transport, tmp_path / "departure")
    timeline = otio.adapters.read_from_file(str(editor))
    assert timeline.metadata["factory"]["master_sha256"] == api.get(root+"/receipt", params=params).json()["sha256"]
    assert [track.name for track in timeline.tracks] == ["Picture", "narration", "dialogue-02"]
    assert timeline.audio_tracks()[1][-1].source_range.duration == otio.opentime.RationalTime(21920, 16000)
    assert timeline.audio_tracks()[1].range_of_child(timeline.audio_tracks()[1][-1]).start_time.to_seconds() == 5
    picture = editor.parent / "media/picture.mp4"
    probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(picture)])
    assert probe.ok and probe.stdout.strip() == "video"

    moved = editor.parent.rename(tmp_path / "received project")
    assert not editor.exists()
    assert edit_timeline.check_timeline_profile(moved, tools).startswith("480x480 at 24 fps")
    editorial = moved / "editor-export.otio"
    direct = timeline.audio_tracks()[1]
    direct[0].source_range = otio.opentime.TimeRange(otio.opentime.RationalTime(0, 24), otio.opentime.RationalTime(144, 24))
    direct[-1].media_reference.target_url = r"C:\former location\media\dialogue-02.wav"
    otio.adapters.write_to_file(timeline, str(editorial))
    relinked = moved / "relinked.otio"
    assert cli.main(["relink-timeline", "--timeline", str(editorial), "--out", str(relinked)]) == 0
    hydrated = otio.adapters.read_from_file(str(relinked))
    relinked_dialogue = hydrated.audio_tracks()[1]
    value = relinked_dialogue.range_of_child(relinked_dialogue[-1])
    assert value.start_time.to_seconds() == 6 and value.duration.to_seconds() == pytest.approx(1.37)
    assert {Path(clip.media_reference.target_url).parent for clip in hydrated.find_clips()} == {moved / "media"}
    assert (moved / "media/dialogue-02.wav").read_bytes() == dialogue
    from factory.desktop_timeline import transfer

    # Copy the user-selected editorial timeline, not the original cut or unrelated files.
    (moved / "ignored.txt").write_text("private", encoding="utf-8")
    initial = editorial.read_bytes()
    target = tmp_path / "Работа с монтажом"
    target.mkdir()
    copy = transfer(editorial, target, tools)
    assert copy.profile.startswith("480x480 at 24 fps") and editorial.read_bytes() == initial
    assert {file.name for file in copy.timeline.parent.iterdir()} == {"edit.otio", "factory-media.json", "media"}
    copied = otio.adapters.read_from_file(str(copy.timeline))
    assert {Path(c.media_reference.target_url).parent for c in copied.find_clips()} == {copy.timeline.parent / "media"}
    assert copied.audio_tracks()[1][-1].range_in_parent().start_time.to_seconds() == 6
    assert (copy.timeline.parent / "media/dialogue-02.wav").read_bytes() == dialogue
    with pytest.raises(ValueError):
        edit_timeline.copy_timeline(editorial, copy.timeline.parent.parent)
    broken = moved / "broken.otio"
    (moved / "media/dialogue-02.wav").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="differs from its manifest"):
        edit_timeline.relink_timeline(editorial, broken)
    assert not broken.exists()
    before = set(target.iterdir())
    with pytest.raises(ValueError, match="differs from its manifest"):
        transfer(editorial, target, tools)
    assert set(target.iterdir()) == before

    # The per-shot layout delivers the same verified WAVs and three silent,
    # zero-based video sources. The existing shared-picture delivery stays v1.
    per_shot = api.get(route, params={**params, "picture": "shots"})
    per_shot.raise_for_status()
    assert per_shot.headers["content-disposition"] == f'attachment; filename="edit-shots-{job}.otioz"'
    archive_path = tmp_path / "shots.otioz"
    archive_path.write_bytes(per_shot.content)
    shots = {"media/shot-01.mp4", "media/shot-02.mp4", "media/shot-03.mp4"}
    with ZipFile(archive_path) as archive:
        assert set(archive.namelist()) == {"version.txt", "content.otio", "media/narration.wav",
                                         "media/dialogue-02.wav", *shots}
        assert archive.read("media/narration.wav") == narration
        assert archive.read("media/dialogue-02.wav") == dialogue

    split = edit_timeline.unpack_timeline(archive_path, tmp_path / "shot departure")
    shot_timeline = otio.adapters.read_from_file(str(split))
    assert shot_timeline.metadata["factory"]["source_media"]["schema"] == "factory.otio-media.v2"
    assert shot_timeline.metadata["factory"]["master_sha256"] == timeline.metadata["factory"]["master_sha256"]
    assert [track.name for track in shot_timeline.tracks] == ["Picture", "narration", "dialogue-02"]
    picture_track = shot_timeline.video_tracks()[0]
    assert [picture_track.range_of_child(clip).start_time.to_seconds() for clip in picture_track] == [0, 5, 10]
    for clip in picture_track:
        assert clip.source_range.start_time.to_seconds() == 0
        assert clip.source_range.duration.to_seconds() == 5
        assert clip.media_reference.available_range == clip.source_range
        path = clip.media_reference.target_url
        video_probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-show_entries",
                                 "stream=codec_type,nb_frames,duration", "-of", "csv=p=0", path])
        assert video_probe.ok and video_probe.stdout.strip() == "video,5.000000,120"

    moved_shots = split.parent.rename(tmp_path / "Перенос сцен")
    relinked_shots = moved_shots / "relinked.otio"
    edit_timeline.relink_timeline(moved_shots / split.name, relinked_shots)
    profile = edit_timeline.check_timeline_profile(moved_shots, tools, moved / "media/picture.mp4")
    assert profile.startswith("480x480 at 24 fps")
    moved_timeline = otio.adapters.read_from_file(str(relinked_shots))
    assert {Path(clip.media_reference.target_url).parent for clip in moved_timeline.find_clips()} == {moved_shots / "media"}
    assert [clip.source_range for clip in moved_timeline.video_tracks()[0]] == [clip.source_range for clip in picture_track]

    opened = transfer(archive_path, target, tools)
    assert opened.profile == profile
    moved_dir = opened.timeline.parent.rename(tmp_path / "Перемещённая копия")
    stale = moved_dir / "edit.otio"
    old = stale.read_bytes()
    existing = moved_dir / "edit-relinked.otio"
    existing.write_bytes(b"keep")
    repaired = transfer(stale, None, tools)
    assert repaired.profile == profile and repaired.timeline.name == "edit-relinked (2).otio"
    assert existing.read_bytes() == b"keep" and stale.read_bytes() == old
    rebound = otio.adapters.read_from_file(str(repaired.timeline))
    assert {Path(c.media_reference.target_url).parent for c in rebound.find_clips()} == {moved_dir / "media"}
    assert [c.source_range for c in rebound.video_tracks()[0]] == [c.source_range for c in picture_track]

    inspect_packets = edit_timeline._picture_packets

    def missing_scene_keyframe(path, binary, fps):
        packets = inspect_packets(path, binary, fps)
        return [(frame, digest, keyframe and frame != 5 * fps) for frame, digest, keyframe in packets]

    with monkeypatch.context() as broken_clock:
        broken_clock.setattr(edit_timeline, "_picture_packets", missing_scene_keyframe)
        refusal = api.get(route, params={**params, "picture": "shots"})
        assert refusal.status_code == 409
        assert refusal.json()["detail"]["code"] == "CUT_TIMELINE_SHOT_BOUNDARY"
        assert api.get(route, params=params).status_code == 200
    assert not list(migrated.temp_dir.glob("daily-otio-*"))

def test_wrong_packet_account_and_reference_fail_before_export(story, migrated, tmp_path):
    _, engine, packet, selected, _, _ = story
    for slug, changed, choices, reason in [
        ("food", packet, selected, "CUT_PACKET_INVALID"),
        ("gaming", {**packet,"scenario":"Unconfirmed scenario"}, selected, "CUT_PACKET_STALE"),
        ("gaming", packet, list(reversed(selected)), "CUT_SELECT_ONE_PINNED_VISUAL_REFERENCE"),
    ]:
        with pytest.raises(ReviewError) as err:
            cuts.create_cut(migrated, engine, slug, changed, choices, tmp_path / "result")
        assert err.value.code == reason
    assert not (tmp_path / "result").exists()


def test_reference_withdrawn_during_render_blocks_export(story, migrated, tmp_path, monkeypatch):
    api, engine, packet, selected, actor, payload = story
    def after_decode(settings, frames, dimensions, media, work, result, narration, cancel):
        response = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload, "references":[]})
        assert response.status_code == 200
        file = result / "reference-cut.mp4"
        file.write_bytes(b"boundary fixture")
        return file
    monkeypatch.setattr(cuts, "_render", after_decode)
    with pytest.raises(ReviewError) as refused:
        cuts.create_cut(migrated, engine, "gaming", packet, selected, tmp_path / "withdrawn", push_in_shots=[1])
    assert refused.value.code == "CUT_REFERENCE_PERMISSION_REQUIRED"
    assert not (tmp_path / "withdrawn").exists()


def test_camera_move_rejects_an_unknown_shot_before_export(story, migrated, tmp_path):
    _, engine, packet, choices, _, _ = story
    with pytest.raises(ReviewError, match="CUT_PUSH_IN_REQUIRES_SELECTED_STILL"):
        cuts.create_cut(migrated, engine, "gaming", packet, choices, tmp_path / "invalid", push_in_shots=[4])
    assert not (tmp_path / "invalid").exists()


def test_narration_requires_separate_rights_and_fits_the_cut(story, migrated, tmp_path):
    api, engine, packet, choices, _, _ = story
    blob = owned_wave(16)
    digest = sha256(blob).hexdigest()
    uploaded = api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=blob)
    assert uploaded.status_code == 200
    for grant, reason in [
        ((digest, "OWN", ""), "CUT_NARRATION_RIGHTS_REQUIRED"),
        (("0"*64, "OWN", "Test recording"), "CUT_NARRATION_UNAVAILABLE"),
        ((digest, "OWN", "Test recording"), "CUT_NARRATION_REQUIRES_PCM_UP_TO_15_SECONDS"),
    ]:
        with pytest.raises(ReviewError) as err:
            cuts.create_cut(migrated, engine, "gaming", packet, choices, tmp_path / "invalid", narration_grant=grant)
        assert err.value.code == reason
        assert not (tmp_path / "invalid").exists()


def test_short_video_is_refused_without_freezing_last_frame(migrated, tmp_path):
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    short = tmp_path / "short.mp4"
    create = ffmpeg.run(tools.ffmpeg, ["-v","error","-f","lavfi","-i","color=s=32x32:r=24:d=1",
        "-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(short)],timeout=20)
    assert create.ok, create.stderr
    blob = short.read_bytes()
    digest = sha256(blob).hexdigest()
    with pytest.raises(ReviewError) as err:
        cuts._render(settings, [{"sha256":digest,"start_s":0,"end_s":5,"shot":1}], (480,480),
                     {digest:("video/mp4",blob)},tmp_path,tmp_path)
    assert err.value.code == "CUT_REFERENCE_TOO_SHORT"


def test_current_options_cancel_and_local_planning_consent(story, migrated, tmp_path):
    api, engine, packet, choices, actor, payload = story
    with engine.connect() as conn:
        rows = cuts.selection_options(conn, "gaming", packet)
        assert [[o["digest"] for o in row["options"]] for row in rows] == [[d] for d in choices]
        cuts.validate_selection(conn, "gaming", packet, choices)
    stop = Event()
    stop.set()
    with pytest.raises(ReviewError, match="CUT_CANCELLED"):
        cuts.create_cut(migrated, engine, "gaming", packet, choices, tmp_path / "cancelled", cancel=stop)
    assert not (tmp_path / "cancelled").exists()
    key = str(uuid4())
    assert api.put(f"{ROOT}/consents/{key}?expected=0", headers=UI, json={
        "evidence":"Local planning only", "subject":actor, "status":"ACTIVE"}).status_code == 200
    raw = owned_wave(1)
    reply = api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=raw)
    assert reply.status_code == 200
    digest = sha256(raw).hexdigest()
    voice = {"role":"voice", "media":"audio", "digest":digest, "rights":"OWN", "evidence":"Planning voice"}
    put = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={
        **payload, "consent":key, "references":[*payload["references"], voice]})
    assert put.status_code == 200, put.text
    with engine.connect() as conn, pytest.raises(ReviewError, match="CUT_PLANNING_VOICE_RESTRICTED"):
        cuts.validate_selection(conn, "gaming", packet, choices, (digest, "OWN", "QA"))
    assert api.put(f"{ROOT}/characters/{actor}?expected=2", headers=UI,
                   json={**payload, "person":"real", "consent":key}).status_code == 200
    with engine.connect() as conn, pytest.raises(ReviewError, match="CUT_FICTIONAL_CAST_REQUIRED"):
        cuts.selection_options(conn, "gaming", packet)


@pytest.mark.parametrize("crf", [None, 18])
def test_valid_motion_reference_preserves_video_motion_and_silent_audio(migrated, tmp_path, monkeypatch, crf):
    settings = media_settings(migrated).model_copy(update={"reference_cut_video_crf": crf})
    tools = tools_or_skip(settings)
    path = tmp_path / "original.mp4"
    fixture = ffmpeg.run(tools.ffmpeg, ["-v","error","-f","lavfi","-i","testsrc2=size=96x96:rate=24:duration=5",
        "-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(path)], timeout=30)
    assert fixture.ok, fixture.stderr
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    frames = [{"sha256":digest,"start_s":n*5,"end_s":(n+1)*5,"shot":n+1} for n in range(3)]
    scene_qualities = []
    run = ffmpeg.run
    def observe(executable, args, **kwargs):
        if "-preset" in args and "-c:v" in args:
            scene_qualities.append(int(args[args.index("-crf")+1]) if "-crf" in args else None)
        return run(executable, args, **kwargs)
    monkeypatch.setattr(ffmpeg, "run", observe)
    result = cuts._render(settings, frames, (96,96), {digest:("video/mp4",raw)}, tmp_path, tmp_path)
    assert scene_qualities == [crf]*3
    decoded = ffmpeg.run(tools.ffmpeg, ["-v","error","-i",str(result),"-map","0:v:0","-an",
        "-vf","select='eq(n,12)+eq(n,24)'","-fps_mode","passthrough","-threads","1","-f","framemd5","-"],
        timeout=30)
    assert decoded.ok, decoded.stderr
    hashes = [row.rsplit(",",1)[-1].strip() for row in decoded.stdout.splitlines() if not row.startswith("#")]
    assert len(hashes) == 2 and hashes[0] != hashes[1]


def test_restricted_ambience_cannot_be_relabelled_as_narration(story):
    api, engine, packet, choices, actor, payload = story
    raw = owned_wave(1)
    uploaded = api.post(f"{ROOT}/references?media=audio&rights=LICENSED", headers=UI, content=raw)
    assert uploaded.status_code == 200
    digest = sha256(raw).hexdigest()
    ambience = {"role":"ambience","media":"audio","digest":digest,"rights":"LICENSED",
                "evidence":"Limited recording permission","exclusions":"Storyboard planning only"}
    added = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI,
                    json={**payload, "references":[*payload["references"], ambience]})
    assert added.status_code == 200, added.text
    # Removing the reference from the character does not grant permission to reuse its bytes.
    assert api.put(f"{ROOT}/characters/{actor}?expected=2", headers=UI, json=payload).status_code == 200
    with engine.connect() as conn, pytest.raises(ReviewError, match="CUT_NARRATION_RESTRICTED"):
        cuts.validate_selection(conn, "gaming", packet, choices, (digest, "OWN", "separate grant"))
