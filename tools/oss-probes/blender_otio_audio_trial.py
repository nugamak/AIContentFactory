"""Use Blender's native OTIO importer and VSE mixer for the moved Daily fixture."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import bpy


def describe(scene):
    rows = []
    for strip in scene.sequence_editor.strips:
        media = strip.sound if strip.type == "SOUND" else strip
        path = Path(bpy.path.abspath(media.filepath))
        rows.append({
            "type": strip.type, "channel": strip.channel, "file": path.name,
            "start": strip.left_handle, "end": strip.right_handle,
            "muted": strip.mute, "sha256": sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
        })
    return rows


def check_fixture(rows, mode, *, dialogue_start=120):
    picture = [r for r in rows if r["type"] == "MOVIE"]
    assert sorted((r["start"], r["end"]) for r in picture) == [(0, 120), (120, 240), (240, 360)]
    assert {r["file"] for r in picture} == {"picture.mp4"}
    assert all(r["sha256"] for r in rows)
    audio = {r["file"]: (r["start"], r["end"]) for r in rows if r["type"] == "SOUND"}
    expected = {"narration.wav": (0, 72), "dialogue-02.wav": (dialogue_start, dialogue_start + 48)}
    if mode == "reference":
        expected = {"mix.m4a": (0, 360)}
    elif mode == "disabled-mix":
        expected["mix.m4a"] = (0, 360)
    assert audio == expected, audio


def audio_export(path):
    status = bpy.ops.sound.mixdown(filepath=str(path), container="WAV", codec="PCM",
                                  format="S16", channels="STEREO", mixrate=48000)
    assert status == {"FINISHED"}


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def import_otio(project, *, raw=False):
    name = "as-bundled.otio" if raw else "edit.otio"
    result = bpy.ops.wm.otio_import(filepath=str(project / name), directory=str(project),
                                    files=[{"name": name}], relative_path=raw)
    assert result == {"FINISHED"}
    scene, = [s for s in bpy.data.scenes if s.sequence_editor and len(s.sequence_editor.strips)]
    bpy.context.window.scene = scene
    return scene


def probe(project, mode):
    if mode == "raw":
        try:
            row = describe(import_otio(project, raw=True))
            result = {"resolved": all(r["sha256"] for r in row), "strips": row}
        except (RuntimeError, ValueError, AssertionError) as error:
            result = {"resolved": False, "error": str(error)}
        save_json(project / "raw-relative.json", result)
        return

    scene = import_otio(project)
    assert scene.render.fps == 24 and scene.render.fps_base == 1
    scene.frame_start, scene.frame_end = 0, 359
    strips = scene.sequence_editor.strips
    before = describe(scene)
    if mode == "roundtrip":
        check_fixture(before, "sources", dialogue_start=144)
        audio_export(project / "roundtrip.wav")
        save_json(project / "editor.json", {"initial": before})
        return
    check_fixture(before, mode)
    audio_export(project / f"{mode}.wav")
    if mode == "disabled-mix":
        channels = [{"name": c.name, "muted": c.mute} for c in scene.sequence_editor.channels[:5]]
        save_json(project / "editor.json", {"initial": before, "channels": channels})
        for strip in strips:
            strip.mute = False
        for channel in scene.sequence_editor.channels:
            channel.mute = False
        audio_export(project / "forced-double.wav")
        return
    if mode == "reference":
        save_json(project / "editor.json", {"initial": before})
        return

    narration, = [s for s in strips if s.type == "SOUND" and s.name == "narration"]
    dialogue, = [s for s in strips if s.type == "SOUND" and s.name == "dialogue-02"]
    assert narration.channel != dialogue.channel
    dialogue.frame_start += 24
    edited = describe(scene)
    check_fixture(edited, mode, dialogue_start=144)
    audio_export(project / "edited-before-move.wav")
    for strip in strips:
        media = strip.sound if strip.type == "SOUND" else strip
        relative = Path(media.filepath).resolve().relative_to(project)
        media.filepath = "//" + relative.as_posix()
        if strip.type == "MOVIE":
            strip.transform.scale_x = strip.transform.scale_y = 1.0
    scene.render.resolution_x = scene.render.resolution_y = 480
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    encoding = scene.render.ffmpeg
    encoding.format, encoding.codec, encoding.constant_rate_factor = "MPEG4", "H264", "HIGH"
    encoding.audio_codec, encoding.audio_bitrate, encoding.audio_mixrate = "AAC", 192, 48000
    encoding.audio_channels = "STEREO"
    scene.render.filepath = "//edited-after-move.mp4"
    status = bpy.ops.wm.save_as_mainfile(filepath=str(project / "edited.blend"), relative_remap=False)
    assert status == {"FINISHED"}
    save_json(project / "editor.json", {"initial": before, "edited": edited})


def reopen(project):
    bpy.ops.wm.open_mainfile(filepath=str(project / "edited.blend"))
    scene = bpy.context.scene
    assert scene.render.fps == 24 and (scene.frame_start, scene.frame_end) == (0, 359)
    expected = json.loads((project / "editor.json").read_text(encoding="utf-8"))["edited"]
    assert describe(scene) == expected
    for strip in scene.sequence_editor.strips:
        file = strip.sound.filepath if strip.type == "SOUND" else strip.filepath
        assert file.replace("\\", "/").startswith("//media/"), file
        assert Path(bpy.path.abspath(file)).parent == project / "media"
    audio_export(project / "edited-after-move.wav")
    with bpy.context.temp_override(sequencer_scene=scene):
        status = bpy.ops.wm.otio_export(filepath=str(project / "editor-roundtrip.otio"), use_resolve_metadata=False)
        assert status == {"FINISHED"}
    bpy.ops.render.render(animation=True, scene=scene.name)
    save_json(project / "reopened.json", {"editor": bpy.app.version_string, "build": bpy.app.build_hash.decode(),
                                          "fps": scene.render.fps, "strips": describe(scene)})


mode, directory = sys.argv[sys.argv.index("--") + 1:]
project = Path(directory).resolve(strict=True)
if mode == "reopen":
    reopen(project)
else:
    probe(project, mode)
