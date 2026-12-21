"""Render The Sunken Hoard stills from the saved scene.

Usage: Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]
  views    comma-separated tokens: a camera name (Cam_Hero, Cam_Detail, Cam_Top,
           Cam_Caustics) optionally with @frame and :output-name, e.g.
           "Cam_Hero,Cam_Hero@48:frame48,Cam_Detail,Cam_Top,Caustics"
  scale    resolution scale (default 1.0 -> the camera's stored 1600x1000)
  samples  Cycles samples (default 128)
  out_dir  output folder (default renders/)

Each camera carries res_x / res_y / frame / exposure custom properties.
Nothing is saved back to scene.blend.
"""
import os
import sys
import time

import bpy

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)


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


OUTPUT_NAMES = {
    "Cam_Hero": "hero",
    "Cam_Detail": "detail",
    "Cam_Top": "top",
    "Cam_Caustics": "caustics",
}

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
tokens = [t for t in (argv[0].split(",") if argv else ["Cam_Hero"]) if t]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
out_dir = out_dir if os.path.isabs(out_dir) else os.path.join(ROOT, out_dir)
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
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 8
cy.diffuse_bounces = 3
cy.glossy_bounces = 3
cy.transmission_bounces = 4
cy.volume_bounces = 2
cy.transparent_max_bounces = 16
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.gamma = 1.0

for token in tokens:
    name, _, out_name = token.partition(":")
    cam_name, _, frame_txt = name.partition("@")
    cam = bpy.data.objects.get(cam_name)
    if cam is None or cam.type != "CAMERA":
        print("missing camera", cam_name)
        continue
    scene.camera = cam
    frame = int(frame_txt) if frame_txt else int(cam.get("frame", scene.frame_start))
    scene.frame_set(frame)
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam.get("res_x", 1600)), int(cam.get("res_y", 1000))
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    base = OUTPUT_NAMES.get(cam_name, cam_name.replace("Cam_", "").lower())
    if out_name:
        fname = out_name
    elif frame_txt:
        fname = f"{base}{frame:02d}"
    else:
        fname = base
    if scale != 1.0:
        fname = f"{fname}_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{fname}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {token} frame {frame} {scene.render.resolution_x}x{scene.render.resolution_y} -> {scene.render.filepath} in {time.time() - started:.1f}s")
