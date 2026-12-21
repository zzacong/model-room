"""Headless Cycles renderer for the Home End studio cameras.

Run:
    Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

  views    comma-separated camera names (Cam_Hero, Cam_Top, Cam_Seat, Cam_Low,
           Cam_Rise) or output view names (hero, top, seat, low, rise).
           Default: all five.
  scale    resolution multiplier (default 1.0 -> 1600x1000 for every camera)
  samples  Cycles samples (default 128); adaptive sampling and OIDN denoise are on
  out_dir  output folder (default renders/)

Cycles runs on the Metal GPU when available (GPU denoise + GPU compositor),
falling back to CPU. Nothing is saved back to scene.blend.
"""
import os
import sys

import bpy

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
import stadium_common as C  # noqa: E402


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
requested = argv[0].split(",") if argv else list(C.RENDER_VIEWS)
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = os.path.abspath(argv[3]) if len(argv) > 3 else C.RENDERS
os.makedirs(out_dir, exist_ok=True)

NAME_TO_CAM = {v.lower(): k for k, v in C.RENDER_OUTPUT.items()}
views = []
for name in requested:
    cam_name = name if name in C.CAMERAS else NAME_TO_CAM.get(name.lower())
    if cam_name is None:
        raise SystemExit(f"unknown view: {name}")
    views.append(cam_name)

scene = bpy.context.scene
use_cycles_gpu()
cy = scene.cycles
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 2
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
scene.render.film_transparent = False
scene.render.use_persistent_data = True

for cam_name in views:
    cam = bpy.data.objects.get(cam_name)
    if cam is None or cam.type != "CAMERA":
        raise SystemExit(f"missing camera object: {cam_name}")
    scene.camera = cam
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    out_path = os.path.join(out_dir, f"{C.RENDER_OUTPUT[cam_name]}.png")
    scene.render.filepath = out_path
    print(f"RENDERING {cam_name} -> {out_path} ({scene.render.resolution_x}x{scene.render.resolution_y}, {samples} spp)")
    bpy.ops.render.render(write_still=True)
    print(f"WROTE {out_path}")
