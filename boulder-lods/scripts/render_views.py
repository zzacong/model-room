"""Render the Boulder LOD stills from the saved scene.

Usage: Blender -b scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero), resolution
scale, Cycles samples, and an optional output folder (default renders/).

  Cam_Hero    -> hero.png     1200 x 1500  high-poly boulder, portrait studio shot (gallery card)
  Cam_Close   -> closeup.png  1600 x 1000  macro of LOD0 cracks, pits and grain
  Cam_Lineup  -> lineup.png   1600 x 1000  LOD0-LOD3 on the display plinth row

The saved scene keeps all four Boulder_LOD objects on the same origin. For
Cam_Lineup only, this script stages linked copies on the same plinth row that
model.glb exports (in memory, never saved) and swaps in a row lighting rig.
Nothing is saved back to scene.blend.
"""
import math
import os
import sys
import time

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boulder_common as C  # noqa: E402
import boulder_stage as ST  # noqa: E402


def use_cycles_gpu():
    """Render and bake on the Metal GPU when available, falling back to CPU."""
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


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Close": "closeup", "Cam_Lineup": "lineup"}

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.012
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 3
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.film_transparent = False
scene.render.use_persistent_data = True


def simple_material(name, color, roughness, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return mat


def world_point_light(coll, name, location, target, energy, size, color, size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = float(energy)
    data.color = color
    if size_y is None:
        data.size = float(size)
    else:
        data.shape = "RECTANGLE"
        data.size = float(size)
        data.size_y = float(size_y)
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    obj.visible_camera = False
    return obj


def stage_lineup(scene):
    """Build the display plinth row in memory; returns a restore callback."""
    coll = bpy.data.collections.new("Stage_Lineup_Temp")
    scene.collection.children.link(coll)
    layout = ST.display_layout()
    floor_z = float(bpy.data.objects["Studio_Cyclorama"].get("floor_z", -C.TARGET_SIZE[2] / 2.0))
    hidden = {}
    for obj in scene.objects:
        if obj.name.startswith("Light_") or obj.name.startswith("Studio_Pebble_") or obj.name in C.LOD_NAMES:
            hidden[obj.name] = obj.hide_render
            obj.hide_render = True

    mat_plinth = simple_material("Stage_Plinth_Slate", (0.014, 0.017, 0.024), 0.42)
    mat_slab = simple_material("Stage_Slab_Graphite", (0.008, 0.010, 0.014), 0.48)
    mat_brass = simple_material("Stage_Plaque_Brass", (0.62, 0.42, 0.16), 0.32, metallic=1.0)

    slab_w, slab_d, slab_t = layout["slab_size"]
    slab_mesh = ST.make_chamfered_box_mesh("Stage_Slab_Mesh", (slab_w, slab_d, slab_t), 0.012)
    slab_mesh.materials.append(mat_slab)
    slab = bpy.data.objects.new("Stage_Slab", slab_mesh)
    slab.location = (0.0, 0.0, floor_z + slab_t / 2.0)
    coll.objects.link(slab)

    pw, pd, ph = layout["plinth_size"]
    plinth_mesh = ST.make_chamfered_box_mesh("Stage_Plinth_Mesh", (pw, pd, ph), 0.02)
    plinth_mesh.materials.append(mat_plinth)
    pqx, pqy, pqz = C.WEB_PLAQUE_SIZE
    plaque_mesh = ST.make_chamfered_box_mesh("Stage_Plaque_Mesh", (pqx, pqy, pqz), 0.004)
    plaque_mesh.materials.append(mat_brass)
    for i, (x, lod_name) in enumerate(zip(layout["x_centres"], C.LOD_NAMES)):
        plinth = bpy.data.objects.new(f"Stage_Plinth_{i}", plinth_mesh)
        plinth.location = (x, 0.0, floor_z + layout["plinth_base_z"] + ph / 2.0)
        coll.objects.link(plinth)
        plaque = bpy.data.objects.new(f"Stage_Plaque_{i}", plaque_mesh)
        plaque.location = (x, layout["plaque_front_y"], floor_z + layout["plaque_centre_z"])
        coll.objects.link(plaque)
        src = bpy.data.objects[lod_name]
        copy = bpy.data.objects.new(f"Stage_LOD{i}", src.data)
        copy.location = (x, 0.0, floor_z + layout["boulder_centre_z"])
        copy.hide_render = False
        coll.objects.link(copy)

    # Row lighting rig (the hero rig stays saved untouched; restored after rendering).
    world_point_light(coll, "Stage_Light_KeyLeft", (-5.2, -5.8, 4.8), (-2.7, 0.0, 0.15), 980.0, 3.4, (1.0, 0.87, 0.73), size_y=2.4)
    world_point_light(coll, "Stage_Light_Fill", (3.6, -5.6, 2.2), (-0.6, 0.0, 0.1), 300.0, 4.0, (0.64, 0.79, 1.0), size_y=2.4)
    world_point_light(coll, "Stage_Light_RimRight", (4.6, 4.6, 4.0), (2.6, 0.2, 0.25), 760.0, 2.4, (1.0, 0.76, 0.56), size_y=1.8)
    world_point_light(coll, "Stage_Light_RimLeft", (-5.0, 4.2, 3.8), (-2.8, 0.2, 0.25), 560.0, 2.4, (0.60, 0.77, 1.0), size_y=1.8)
    world_point_light(coll, "Stage_Light_Top", (0.0, -0.6, 6.4), (0.0, 0.0, 0.25), 300.0, 8.0, (1.0, 0.94, 0.86), size_y=0.8)
    world_point_light(coll, "Stage_Light_Backdrop", (0.0, 3.2, 1.7), (0.0, 5.5, 2.0), 420.0, 6.5, (0.38, 0.54, 0.95), size_y=2.4)

    def restore():
        for name, flag in hidden.items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                obj.hide_render = flag
        for obj in list(coll.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(coll)
        for mat in (mat_plinth, mat_slab, mat_brass):
            bpy.data.materials.remove(mat)

    return restore


for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    restore = None
    if view == "Cam_Lineup":
        restore = stage_lineup(scene)
    scene.camera = cam
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(view, view)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s", flush=True)
    if restore is not None:
        restore()
