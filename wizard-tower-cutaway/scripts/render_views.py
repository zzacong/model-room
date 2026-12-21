"""Render The Cutaway Spire stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero); resolution
scale; Cycles samples (default 128); optional output folder (default renders/).
Each camera carries its own resolution, exposure and output stem as custom
properties. Render frames at the scene's frame 1 (orb rest pose with bob phase 0).

Example quick test:  ... -- Cam_Hero 0.5 24
"""
import os
import sys
import time

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
    except Exception as exc:  # pragma: no cover - host dependent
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
cy.max_bounces = 9
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
cy.sample_clamp_indirect = 8.0
try:
    cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"
except Exception as exc:  # pragma: no cover
    print("denoise passes:", exc)

scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.render.resolution_percentage = 100

ALIASES = {
    "hero": "Cam_Hero", "wide": "Cam_Wide",
    "floor1": "Cam_Floor1_Library", "floor2": "Cam_Floor2_Observatory", "floor3": "Cam_Floor3_Study",
}
scene.frame_set(scene.frame_start)

for view in views:
    view = ALIASES.get(view, view)
    cam = bpy.data.objects.get(view)
    if cam is None or cam.type != "CAMERA":
        print("missing camera", view)
        continue
    scene.camera = cam
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam.get("res_x", 1200)), int(cam.get("res_y", 1500))
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    stem = cam.get("output", cam.name.lower())
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{stem}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} ({scene.render.resolution_x}x{scene.render.resolution_y}, {samples} spp) in {time.time() - started:.1f}s")
