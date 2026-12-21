"""Render TC-12 monitor stills with Cycles (Metal GPU, CPU fallback).

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default: all), resolution
scale, Cycles samples, optional output folder (default renders/).
The sequencer is bypassed so the 3D studio scene is rendered; each camera
carries its own `frame`, resolution, output name and exposure custom properties.
"""
import os
import sys
import time

import bpy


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
ALL_VIEWS = ["Cam_Hero", "Cam_Launch", "Cam_Pop", "Cam_Detail", "Cam_Rear"]
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv and argv[0] != "all" else ALL_VIEWS
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 160
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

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
cy.max_bounces = 8
cy.diffuse_bounces = 3
cy.glossy_bounces = 4
cy.transmission_bounces = 2
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.render.use_sequencer = False
scene.render.use_compositing = False
# Standard + no look keeps the flat broadcast graphics faithful to the VSE (cream
# #F5F0E6, amber #FF6B1A) instead of tone-mapping the emissive screen toward pastel.
scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = os.environ.get("CD_LOOK", "None")
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.image_settings.compression = 60
scene.render.film_transparent = False
scene.render.use_persistent_data = True

for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    scene.camera = cam
    scene.frame_set(int(cam.get("frame", 1)))
    bpy.context.view_layer.update()
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    name = cam.get("output_name", view.replace("Cam_", "").lower()) + suffix
    scene.render.filepath = os.path.join(out_dir, f"{name}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} frame {cam.get('frame', 1)} -> {scene.render.filepath} in {time.time() - started:.1f}s")
