"""Render Eroded Canyon stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero), resolution
scale, Cycles samples, and an optional output folder (default renders/).
Each camera carries its own resolution in `res_x` / `res_y` custom properties.

Cam_Hero (1200 x 1500, portrait), Cam_Top (1400 x 1400, orthographic plan) and
Cam_Detail (1600 x 1000, canyon-wall close-up) render the scene as saved.
Cam_Top hides the studio floor so the block floats on the sky colour.
Cam_Slope reuses the Cam_Top orthographic view with a diagnostic unlit material
(orange > 35 deg, amber 20-35 deg, green < 20 deg), the water hidden, no studio
floor and the Standard view transform; all swaps are in memory only.
"""
import os
import sys
import time

import bpy

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import canyon_common as C  # noqa: E402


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


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.015
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 6
cy.diffuse_bounces = 3
cy.glossy_bounces = 3
cy.transmission_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True

floor = bpy.data.objects.get("Studio_Floor")
terrain = bpy.data.objects.get(C.OBJ_TERRAIN)
skirt = bpy.data.objects.get(C.OBJ_SKIRT)
water = bpy.data.objects.get(C.OBJ_WATER)
slope_mat = bpy.data.materials.get(C.MAT_SLOPE)
saved_slots = {}


def swap_material(obj, mat):
    if obj is None:
        return
    saved_slots[obj.name] = [slot.material for slot in obj.material_slots]
    for slot in obj.material_slots:
        slot.material = mat


def restore_material(obj):
    if obj is None or obj.name not in saved_slots:
        return
    for slot, mat in zip(obj.material_slots, saved_slots[obj.name]):
        slot.material = mat
    saved_slots.pop(obj.name, None)


for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    spec = C.CAMERAS.get(view, {"stem": view})
    is_top = view == "Cam_Top"
    is_slope = view == "Cam_Slope"
    is_plan = is_top or is_slope

    if floor is not None:
        floor.hide_render = is_plan
    if water is not None:
        water.hide_render = is_slope
    if is_slope:
        swap_material(terrain, slope_mat)
        swap_material(skirt, slope_mat)
    if is_slope:
        scene.view_settings.view_transform = "Standard"
        try:
            scene.view_settings.look = "None"
        except TypeError:
            pass
        scene.view_settings.exposure = 0.0
        cy.samples = min(samples, 24)
        cy.use_denoising = False
    else:
        scene.view_settings.view_transform = "AgX"
        try:
            scene.view_settings.look = "AgX - Medium High Contrast"
        except TypeError:
            pass
        scene.view_settings.exposure = float(cam.get("exposure", 0.0))
        cy.samples = samples
        cy.use_denoising = True

    scene.camera = cam
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{spec['stem']}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s")

    restore_material(terrain)
    restore_material(skirt)
    if water is not None:
        water.hide_render = False
