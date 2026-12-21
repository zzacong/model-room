"""QA preview of the exported model.glb, rendered in Blender (not part of the web pipeline).

Run: Blender -b --factory-startup --python scripts/preview_glb.py -- [out.png]
Imports model.glb read-only into a fresh scene, lights it simply and renders a
quick Cycles still of the web geometry (ribbon fuzz + seam + core). This shows
what the .glb carries, not the three.js shading.
"""
import math
import os
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(argv[0]) if argv else os.path.join(ROOT, "renders", "glb_preview.png")


def use_cycles_gpu():
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(d.type == "METAL" for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover
        print("GPU setup warning:", exc)
    for d in prefs.devices:
        d.use = d.type == "CPU"
    scene.cycles.device = "CPU"
    print("Cycles device: CPU")


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.join(ROOT, "model.glb"))
scene = bpy.context.scene
print("IMPORTED", [o.name for o in scene.objects])

# replicate the vertex colour into base colour for Blender's importer (it wires COLOR_0 already in 5.x)
for ob in scene.objects:
    if ob.type == "MESH":
        print("  object", ob.name, "verts", len(ob.data.vertices), "polys", len(ob.data.polygons),
              "mats", [m.name for m in ob.data.materials])

# backdrop
bpy.ops.mesh.primitive_plane_add(size=4.0, location=(0, 0, -0.0335))
plane = bpy.context.active_object
pm = bpy.data.materials.new("Preview_Backdrop")
pm.use_nodes = True
pb = pm.node_tree.nodes["Principled BSDF"]
pb.inputs["Base Color"].default_value = (0.012, 0.045, 0.12, 1.0)
pb.inputs["Roughness"].default_value = 0.75
plane.data.materials.append(pm)

world = bpy.data.worlds.new("Preview_World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.035, 0.07, 1.0)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
scene.world = world


def add_light(name, loc, energy, size, color):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(ob)
    ob.location = loc
    d = Vector((0, 0, 0.0)) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


add_light("Key", (-0.4, -0.5, 0.45), 22.0, 0.5, (1.0, 0.97, 0.92))
add_light("Rim", (0.35, 0.4, 0.25), 14.0, 0.25, (1.0, 0.95, 0.85))
add_light("Fill", (0.5, -0.35, 0.1), 4.0, 0.6, (0.75, 0.85, 1.0))

cam_d = bpy.data.cameras.new("Preview_Cam")
cam_d.lens = 85.0
cam = bpy.data.objects.new("Preview_Cam", cam_d)
scene.collection.objects.link(cam)
cam.location = (0.075, -0.40, 0.105)
cam.rotation_euler = (Vector((0.004, 0, 0.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = True
scene.cycles.use_denoising = True
scene.view_settings.view_transform = "Khronos PBR Neutral"
scene.render.resolution_x = 1280
scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = out_path
bpy.ops.render.render(write_still=True)
print("PREVIEW", out_path)
