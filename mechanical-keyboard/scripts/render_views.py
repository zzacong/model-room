"""Render Keycap Sixty stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero), resolution
scale, Cycles samples, and an optional output folder (default renders/).

The underside view flips the `Keyboard` collection in memory for that shot and
restores it afterwards; nothing is saved back to scene.blend.
"""
import math
import os
import sys
import time

import bpy
from mathutils import Matrix, Vector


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

OUTPUT_NAMES = {
    "Cam_Hero": "hero",
    "Cam_Detail": "detail",
    "Cam_Top": "top",
    "Cam_Rear": "rear",
    "Cam_Underside": "underside",
}

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
cy.max_bounces = 10
cy.diffuse_bounces = 4
cy.glossy_bounces = 6
cy.transmission_bounces = 4
cy.transparent_max_bounces = 8
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True

keyboard = bpy.data.collections.get("Keyboard")
keyboard_objects = list(keyboard.all_objects) if keyboard is not None else []
flip_pivot = Vector((0.0, 0.0, 0.035))
flip_matrix = Matrix.Translation(flip_pivot) @ Matrix.Rotation(math.pi, 4, "X") @ Matrix.Translation(-flip_pivot)

for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    scene.camera = cam
    flipped = view == "Cam_Underside"
    saved = [(obj, obj.matrix_world.copy()) for obj in keyboard_objects]
    if flipped:
        for obj, matrix in saved:
            obj.matrix_world = flip_matrix @ matrix
    bpy.context.view_layer.update()
    scene.view_settings.exposure = float(cam.get("exposure", 0.0)) + (0.10 if flipped else 0.0)
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(view, view)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s")
    for obj, matrix in saved:
        obj.matrix_world = matrix
    bpy.context.view_layer.update()
