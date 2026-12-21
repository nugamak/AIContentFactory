"""Manual opt-in. Accept only the controlled planner outputs, never a package path."""
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from acceptance_daily_connections import checked_output, fixture_wav, post, review, run_one
from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload
from factory.backend.review import captions
from test_creative_library import ROOT, UI, TestClient, character, plan, studio
from test_creative_reference_cut import png
from test_oss_director_cards import cards
from test_oss_motion_recipe import COPY, motion, sample
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, ok

COLORS = ("F9C553", "66ADFF", "55E2BD")


def card(tools, path, i, text, language, form):
    # Owned slides, local Inter. No text interpolation into a filter or shell.
    encoder = ffmpeg.encoding_binary(tools.ffmpeg)
    assert encoder
    (path / "font.ttf").write_bytes(captions.FONT_FILE.read_bytes())
    (path / "bg.png").write_bytes(png((16, 23, 45), width=480, height=854))
    color = COLORS[i]
    tag = (("Подготовка", "Сборка", "Проверка") if language == "ru" else ("Prepare", "Build", "Review"))[i]
    if form:
        tag = ("Жидкость", "", "Стиль 630")[i]
    words = text.split()
    middle = min(range(1, len(words)), key=lambda j: abs(len(" ".join(words[:j])) - len(" ".join(words[j:]))))
    filters = ["format=rgba", f"drawbox=x=66:y=208:w=348:h=338:color=0x{color}:t=3"]
    for k in range(3):
        fill = color if k <= i else "435170"
        filters.append(f"drawbox=x={80 + k*109}:y=620:w=100:h=7:color=0x{fill}:t=fill")
    for number, (label, y, size, ink) in enumerate((
        ("KADRDECK    /    0" + str(i + 1), 143, 17, color), (tag, 270, 31, color),
        (" ".join(words[:middle]), 384, 23, "FFFFFF"), (" ".join(words[middle:]), 424, 23, "FFFFFF"),
    )):
        (path / f"{number}.txt").write_text(label, encoding="utf-8")
        filters.append(f"drawtext=fontfile=font.ttf:textfile={number}.txt:expansion=none:"
                       f"fontsize={size}:fontcolor=0x{ink}:x=(w-tw)/2:y={y}")
    target = path / f"card{i}.png"
    result = ffmpeg.run(encoder, ["-v", "error", "-protocol_whitelist", "file", "-f", "image2",
        "-pattern_type", "none", "-i", "bg.png", "-vf", ",".join(filters), "-frames:v", "1",
        "-threads", "1", "-update", "1", target.name], timeout=30, cwd=path)
    assert result.ok, result.stderr
    return target.read_bytes()


FORM = dict(subject="Студия формы", headline="Как оживает форма?",
            evidence="Две капли соединяются и расходятся.", action="Выберите свой стиль.")


def check_upscale_control(tools, root):
    """Fixed Lanczos baseline for a future external take, with AAC kept outside the effect."""
    dest = "масштаб 2x.mp4"
    binary = ffmpeg.encoding_binary(tools.ffmpeg)
    assert binary
    result = ffmpeg.run(binary, ["-v", "error", "-n", "-protocol_whitelist", "file", "-f", "mov", "-i", "source.mp4",
        "-map", "0:v:0", "-map", "0:a:0", "-vf", "scale=iw*2:ih*2:flags=lanczos", "-c:v", "libx264",
        "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "copy", dest], timeout=140, cwd=root)
    assert result.ok

    def inspect(name):
        probe = ffmpeg.run(tools.ffprobe, ["-v", "error", "-protocol_whitelist", "file", "-f", "mov",
            "-show_packets", "-show_data_hash", "sha256", "-show_entries",
            "stream=index,codec_type,width,height,time_base,r_frame_rate,start_time,duration,nb_frames,channels:"
            "packet=stream_index,pts,dts,duration,data_hash", "-of", "json", name], timeout=30, cwd=root)
        assert probe.ok
        data = json.loads(probe.stdout)
        video, audio = data["streams"]
        assert (video["codec_type"], audio["codec_type"]) == ("video", "audio")
        packets = [p for p in data["packets"] if p["stream_index"] == audio["index"]]
        assert packets and all("data_hash" in p for p in packets)
        return video, audio, packets

    original, audio, packets = inspect("source.mp4")
    scaled, track, returned = inspect(dest)
    assert audio == track and packets == returned
    for field in ("width", "height"):
        assert scaled.pop(field) == 2 * original.pop(field)
    assert scaled == original
    print(json.dumps(dict(audio_packets=len(packets), lanczos_sha256=sha256((root / dest).read_bytes()).hexdigest())))


def check_insert(tools, root, movie):
    """Count decoded presentation frames across cuts, even if stream tags change."""
    (root / "style.mp4").write_bytes(movie)
    size = 128 * 72

    def decode(name, prefix=""):
        dest = name + ".gray"
        decoded = ffmpeg.run(tools.ffmpeg, ["-v", "error", "-f", "mov", "-protocol_whitelist", "file",
            "-i", name, "-map", "0:v:0", "-vf", prefix + "scale=128:72,format=gray", "-fps_mode", "passthrough",
            "-threads", "1", "-pix_fmt", "gray", "-f", "rawvideo", dest], timeout=45, cwd=root)
        assert decoded.ok
        data = (root / dest).read_bytes()
        assert len(data) % size == 0
        return [data[i:i+size] for i in range(0, len(data), size)]

    original = decode("style.mp4")
    assert len(original) == 144
    for name, fps in (("source.mp4", 24), ("master.mp4", 30)):
        frames = decode(name, "crop=iw:trunc(iw*9/32)*2:0:(ih-oh)/2,")
        assert len(frames) == fps * 15
        # The approved fixture has pale backgrounds. This threshold is specific to its dark neighbours.
        bright = [i for i, frame in enumerate(frames) if sum(frame) / size > 145]
        assert bright == list(range(4 * fps, 10 * fps))
        error = [sum(abs(x-y) for x, y in zip(frames[n], original[k], strict=True)) / size
                 for n, k in ((4*fps, 0), (7*fps, 72), (10*fps-1, 143))]
        assert max(error) < 6
        print(json.dumps(dict(output=name, mean_luma_errors=error, start=bright[0], end_exclusive=bright[-1] + 1)))


@pytest.mark.parametrize("case", [*COPY, "form"])
def test_product_story(studio, migrated, tmp_path, case):
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    source = os.environ.get("KD_STORY_FIXTURES")
    form = case == "form"
    insert = None
    if form:
        if not source or not (Path(source) / "cpp/630.mp4").is_file():
            pytest.skip("optional licensed style 630 and original notice required")
        insert = tuple((Path(source) / "cpp" / name).read_bytes() for name in ("630.mp4", "LICENSE"))
    copy = FORM if form else COPY[case]
    language = "ru" if form else case
    data = ((Path(source) / (case + "-plan.json")).read_bytes() if source
            else json.dumps(sample(language)).encode())
    proposal = motion.preview(data, copy, language, insert=insert)
    # Explicit fixture consent to new timing. Audio markers belong only to this acceptance.
    pin = hash_payload(proposal)
    story = motion.draft(data, copy, language, confirmed_preview_sha256=pin, insert=insert)
    if form:
        _, instruction = cards.preview("reference", "ru", dict(product=copy["subject"], motion=story[1]["action"]),
                                       reference=proposal["second_shot"]["video_sha256"])
        assert instruction["permissions"] == [] and instruction["external_budget_micros"] == 0
        assert instruction["output"] == "draft_text"
        print(json.dumps(dict(reference_prompt=instruction["digest"], scope="no execution")))
        for invalid in [(insert[0][:-1], insert[1]), (insert[0], b"MIT")]:
            with pytest.raises(ValueError):
                motion.preview(data, copy, language, insert=invalid)
        with pytest.raises(ValueError):
            motion.draft(data, copy, language, confirmed_preview_sha256=pin)
    refs = []
    for i, role in enumerate(("front", "three_quarter", "profile")):
        if form and i == 1:
            ref = ok(api.post(f"{ROOT}/references?media=video&rights=LICENSED", headers=UI, content=insert[0]))
            assert ref["digest"] == motion.STYLE
            refs.append(dict(role="motion", digest=motion.STYLE, media="video", rights="LICENSED",
                             evidence="MIT 2026 petergpt and contributors, cpp-3d-styles 21d98c16 #630, LICENSE attached"))
            continue
        image = card(tools, tmp_path, i, story[i]["action"], language, form)
        ref = ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=image))
        refs.append(dict(role=role, digest=ref["digest"], media="image", rights="OWN", evidence="Authored status card"))
    actor, _ = character(api, references=refs)
    blueprint = dict(plan(actor), name=proposal["subject"], workflow=proposal["workflow"],
                     profile="structured_previs", language=language, resolution="480p")
    for shot, ref, fields in zip(blueprint["shots"], refs, story, strict=True):
        shot.update(fields, bindings=[f"{actor}:{ref['role']}:{ref['digest']}"])
    key = str(uuid4())
    path = ROOT + "/plans/" + key
    original = [row["original_s"] for row in proposal["shots"]]
    for shot, (start, end) in zip(blueprint["shots"], original, strict=True):
        shot.update(duration=end-start)
    first = ok(api.put(path + "?expected=0", headers=UI, json=blueprint))
    daily = api_daily("gaming")
    query = dict(day=str(DAY), plan_id=key, plan_version=1, plan_sha256=first["payload"]["sha256"])
    denied = api.get(daily + "/template-preflight", params=query)
    assert denied.status_code == 422 and "DAILY_REQUIRES_FROZEN_15S_PLAN" in denied.text
    for shot, fields in zip(blueprint["shots"], story, strict=True):
        shot.update(duration=fields["duration"])
    frozen = ok(api.put(path + "?expected=1", headers=UI, json=blueprint))
    query.update(plan_version=2, plan_sha256=frozen["payload"]["sha256"])
    quote = ok(api.get(daily + "/template-preflight", params=query))
    assert quote["cost"] == {"provider_charge_micros": 0, "external_calls": False}
    entry = post(api, daily + "/template-prepare", {**query, "preflight_sha256": quote["preflight_sha256"]})
    base = daily + f"/entries/{entry['id']}/assembly"
    options = ok(api.get(base + "-options"))
    if form:
        assert [any(o["digest"] == motion.STYLE for o in s["options"]) for s in options["shots"]] == [False, True, False]
    tone = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=fixture_wav()))
    request = dict(packet_sha256=options["packet_sha256"], choices=[r["digest"] for r in refs],
                   push_in_shots=[1, 3], confirmed=True, preflight_sha256=options["template_preflight"]["preflight_sha256"],
                   narration=dict(digest=tone["digest"], rights="OWN", evidence="Owned sync marks only"))
    job = post(api, base, request)["job_id"]
    assert post(api, base, request)["job_id"] == job
    run_one(settings, engine)
    with TestClient(create_app(settings)) as restored:
        old = ok(restored.get(ROOT + f"/documents/plan/{key}?version=1"))
        assert old["payload"]["sha256"] == first["payload"]["sha256"]
        assert old["payload"]["document"]["duration_s"] == 12
        assert frozen["payload"]["document"]["duration_s"] == 15
        assert old["payload"]["sha256"] != frozen["payload"]["sha256"]
        receipt, stats = checked_output(restored, base, job, tools, tmp_path / "source.mp4")
        assert [x["sha256"] for x in receipt["frames"]] == request["choices"]
        intervals = [(0, 4), (4, 10), (10, 15)] if form else [(0, 5), (5, 10), (10, 15)]
        assert [(x["start_s"], x["end_s"]) for x in receipt["frames"]] == intervals
        if form:
            (tmp_path / "LICENSE").write_bytes(insert[1])
        assert [x["shot"] for x in receipt["frames"] if x.get("camera_effect")] == [1, 3]
        ref, content = review(restored, base, job, receipt, engine, settings, tools, tmp_path / "master.mp4")
        if case == "ru":
            check_upscale_control(tools, tmp_path)
        if form:
            check_insert(tools, tmp_path, insert[0])
        print(json.dumps(dict(preview=pin, language=language, case=case, saved=query, ref=ref,
                              input_sha256=proposal["source_sha256"], master=sha256(content).hexdigest(),
                              planner_stdout=bool(source), source_frames=stats["frames"])))
