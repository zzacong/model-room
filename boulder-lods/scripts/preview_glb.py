"""QA helper: re-import model.glb into a fresh scene and render it under a neutral studio rig.

Run: Blender -b --factory-startup --python scripts/preview_glb.py -- [out.png] [scale] [samples]

Writes renders/glb_preview.png (1600 x 800) by default, showing exactly what the
exported glTF contains (stand-in LOD0, LOD1, LOD2, LOD3, plinths, plaques, slab,
baked JPEG maps) with none of scene.blend's procedural materials. Cycles runs
on the Metal GPU with a CPU fallback.
"""
import math
import os
import sys
import time

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, SCRIPTS_DIR)
import boulder_common as C  # noqa: E402


def use_cycles_gpu():
    """Render on the Metal GPU when available, falling back to CPU."""
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(device.type == "METAL" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out = os.path.abspath(argv[0]) if argv else os.path.join(ROOT, "renders", "glb_preview.png")
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
os.makedirs(os.path.dirname(out), exist_ok=True)

T0 = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=C.MODEL_GLB_PATH)
meshes = [o for o in scene.objects if o.type == "MESH"]
print("imported meshes:", sorted(o.name for o in meshes))
mins = Vector((1e9, 1e9, 1e9))
maxs = Vector((-1e9, -1e9, -1e9))
for obj in meshes:
    for corner in obj.bound_box:
        p = obj.matrix_world @ Vector(corner)
        mins = Vector(map(min, mins, p))
        maxs = Vector(map(max, maxs, p))
print("re-imported bounds (Blender Z-up, m):", [round(v, 3) for v in mins], [round(v, 3) for v in maxs])

# studio rig approximating Model Room's neutral environment
world = bpy.data.worlds.new("QA_World")
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.34, 0.38, 0.46, 1.0)
bg.inputs["Strength"].default_value = 0.55
scene.world = world


def add_area(name, location, target, energy, size, color):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.size = size
    data.color = color
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    obj.visible_camera = False


add_area("QA_Key", (-6.0, -7.0, 6.2), (-2.4, 0.0, 0.6), 1700.0, 4.5, (1.0, 0.9, 0.8))
add_area("QA_Fill", (6.0, -7.0, 3.4), (0.8, 0.0, 0.6), 800.0, 5.0, (0.78, 0.86, 1.0))
add_area("QA_Rim", (1.5, 5.5, 5.5), (0.5, 0.0, 0.8), 1100.0, 4.0, (1.0, 0.86, 0.72))
add_area("QA_Top", (0.0, -1.0, 8.0), (0.0, 0.0, 0.6), 600.0, 9.0, (1.0, 0.96, 0.9))

bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, mins.z))
ground = bpy.context.active_object
gmat = bpy.data.materials.new("QA_Ground")
gmat.use_nodes = True
gb = gmat.node_tree.nodes["Principled BSDF"]
gb.inputs["Base Color"].default_value = (0.055, 0.064, 0.082, 1.0)
gb.inputs["Roughness"].default_value = 0.58
ground.data.materials.append(gmat)

cam_data = bpy.data.cameras.new("QA_Cam")
cam = bpy.data.objects.new("QA_Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.lens = 50.0
cam_data.sensor_width = 36.0
target = Vector((0.0, 0.0, 0.62))
az, el, dist = math.radians(16.0), math.radians(15.0), 18.4
cam.location = target + Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))) * dist
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

scene.render.engine = "CYCLES"
use_cycles_gpu()
cy = scene.cycles
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.015
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:  # pragma: no cover
    print("look fallback:", exc)
scene.render.resolution_x = int(round(1600 * scale))
scene.render.resolution_y = int(round(800 * scale))
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.filepath = out
started = time.time()
bpy.ops.render.render(write_still=True)
print(f"RENDERED {out} ({scene.render.resolution_x} x {scene.render.resolution_y}) in {time.time() - started:.1f}s, total {time.time() - T0:.1f}s")
