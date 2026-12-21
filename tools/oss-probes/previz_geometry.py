"""Fixed CPU-only Blender 5.3 fixture. No scripts or paths from workflows."""
import json
from pathlib import Path
import math

import bpy
from mathutils import Vector

if not bpy.app.background or bpy.app.online_access or bpy.app.version[:2] != (5, 3):
    raise RuntimeError("Blender 5.3 in offline background mode required")
root = Path.cwd()
path = root / "direction.json"
if path.is_symlink() or path.stat().st_size > 8192:
    raise ValueError("fixture")
direction = json.loads(path.read_text(encoding="utf-8"))
if direction != {"seconds": 5, "scene": "Studio", "camera": "camera.cam_side_track",
                 "objects": [["traveller", "#e7523d"], ["parcel", "#2772e2"]],
                 "action": "A coral ball travels right toward a blue box. Camera tracks the ball."}:
    raise ValueError("unsupported direction")

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 2
scene.cycles.max_bounces = 1
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.cycles.denoising_use_gpu = False
scene.render.resolution_percentage = 100
scene.render.resolution_x = scene.render.resolution_y = 640
scene.render.fps = 16
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 12
scene.render.use_persistent_data = True
scene.world.use_nodes = True
scene.world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0.6
scene.view_settings.view_transform = "Standard"


def material(name, color):
    m = bpy.data.materials.new(name=name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = 0.76
    return m


def marker(index):
    label, value = direction["objects"][index]
    return material(label, [(int(value[p:p+2], 16) / 255) ** 2.2 for p in (1, 3, 5)])


bpy.ops.mesh.primitive_plane_add(size=90)
bpy.context.object.data.materials.append(material("floor", (0.44, 0.52, 0.56)))
bpy.ops.mesh.primitive_cube_add(size=1.36, location=(1.68, 0, 0.68))
box = bpy.context.object
box.data.materials.append(marker(1))
box.rotation_euler.z = math.radians(12)
bevel = box.modifiers.new(name="Edge", type="BEVEL")
bevel.width, bevel.segments = 0.06, 3
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=28, radius=0.56)
ball = bpy.context.object
ball.data.materials.append(marker(0))
bpy.ops.object.shade_smooth()
bpy.ops.object.light_add(type="AREA", location=(-3, -4.5, 6.5))
light = bpy.context.object
light.data.energy, light.data.shape, light.data.size = 620, "DISK", 4
light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
bpy.ops.object.camera_add()
camera = bpy.context.object
scene.camera = camera
camera.data.lens = 46
camera.data.clip_start = 0.05

frames = direction["seconds"] * scene.render.fps
written = 0
for i in range(frames):
    scene.frame_set(i + 1)
    t = i / (frames - 1)
    u = t * t * (3 - 2 * t)
    distance = 2.45 * u
    ball.location = (-2.40 + distance, 0, 0.56)
    ball.rotation_euler.y = distance / 0.56
    target = Vector((-0.38 + 1.02 * u, 0, 0.68))
    camera.location = target + Vector((1.05, -7.7, 3.2))
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    out = root / f"frame{i:03}.png"
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    written += out.stat().st_size
    if written > 128 * 1024**2:
        raise ValueError("scratch budget")
print("PREVIZ", bpy.app.version_string, frames, written)
