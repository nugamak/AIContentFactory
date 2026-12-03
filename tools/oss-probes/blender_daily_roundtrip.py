"""Use Blender 5.3's native import, VSE edit and encoder on the 13 s + 2 s spoken Daily."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import bpy


project = Path(sys.argv[sys.argv.index("--")+1]).resolve()
out = project.parent
movie = out/"blender-reordered.mp4"
blend = out/"blender-reordered.blend"
receipt = out/"native-result.json"
if any(path.exists() for path in (movie, blend, receipt)):
    raise ValueError("Qualify a freshly unpacked project")
status = bpy.ops.wm.otio_import(filepath=str(project), directory=str(out),
                                files=[{"name":project.name}], relative_path=False)
assert status == {"FINISHED"}
scene, = [s for s in bpy.data.scenes if s.sequence_editor and len(s.sequence_editor.strips)]
bpy.context.window.scene = scene
strips = scene.sequence_editor.strips


def describe(strip):
    p = Path(bpy.path.abspath(strip.sound.filepath if strip.type=="SOUND" else strip.filepath))
    return {"name":strip.name, "type":strip.type, "channel":strip.channel, "filename":p.name,
            "sha256":sha256(p.read_bytes()).hexdigest(), "start":strip.frame_final_start,
            "end":strip.frame_final_end, "offset":strip.frame_offset_start,"source_end_offset":strip.frame_offset_end}


before = [describe(s) for s in strips]
first, second = sorted((s for s in strips if s.type=="MOVIE"),key=lambda s:s.frame_final_start)
sound, = [s for s in strips if s.type=="SOUND"]
assert [s.frame_final_duration for s in (first,second,sound)] == [312,48,360]
assert [s.frame_offset_start for s in (first,second)] == [0,312]
start, channel = first.frame_final_start, first.channel
assert second.frame_final_start == start+312 and sound.frame_final_start == start and scene.render.fps==24
scene.frame_start, scene.frame_end = start, start+359
first.frame_start += 48
second.frame_start -= 312
first.channel = channel
assert second.frame_final_start==start and first.frame_final_start==start+48 and first.frame_final_end==start+360
assert sound.frame_final_start==start and first.channel==second.channel
after = [describe(s) for s in strips]

scene.render.resolution_x = scene.render.resolution_y = 480
scene.render.resolution_percentage = 100
# The importer fits each strip to Blender's initial canvas. Restore source pixel scale on the 480px canvas.
import_scale = [first.transform.scale_x, first.transform.scale_y]
for strip in (first,second):
    strip.transform.scale_x = strip.transform.scale_y = 1.0
scene.view_settings.view_transform = "Standard"
scene.render.image_settings.media_type = "VIDEO"
scene.render.image_settings.file_format = "FFMPEG"
encoding = scene.render.ffmpeg
encoding.format, encoding.codec, encoding.constant_rate_factor = "MPEG4","H264","HIGH"
encoding.audio_codec, encoding.audio_bitrate, encoding.audio_mixrate = "AAC",192,48000
scene.render.filepath = "//"+movie.name
for s in strips:
    owner = s.sound if s.type=="SOUND" else s
    owner.filepath = "//"+Path(owner.filepath).resolve().relative_to(out).as_posix()
bpy.ops.wm.save_as_mainfile(filepath=str(blend), relative_remap=False)
bpy.ops.wm.open_mainfile(filepath=str(blend))
scene = bpy.context.scene
assert [describe(s) for s in scene.sequence_editor.strips] == after
bpy.ops.render.render(animation=True,scene=scene.name)
receipt.write_text(json.dumps({"editor":bpy.app.version_string,"build":bpy.app.build_hash.decode(),
    "input":project.name,"fps":scene.render.fps,"before":before,"after":after,"start":start,
    "canvas_px":[480,480],"initial_fit_scale":import_scale,"source_scale":[1,1],
    "end_inclusive":scene.frame_end,"render_sha256":sha256(movie.read_bytes()).hexdigest()},indent=2),encoding="utf-8")
