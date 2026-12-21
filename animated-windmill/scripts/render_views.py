"""Render Windrose Mill stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero), resolution
scale, Cycles samples, and an optional output folder (default renders/).
"""
import math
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
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

OUTPUT_NAMES = {
    "Cam_Hero": "hero",
    "Cam_Detail": "detail",
    "Cam_Roof": "roof",
    "Cam_Back": "back",
    "Cam_Front": "front",
}

# The rotor's opening "+" pose is swapped for a diagonal frame so stills read
# as a classic mill silhouette; every frame is the same constant-speed loop.
CAMERA_FRAMES = {
    "Cam_Hero": 13,
    "Cam_Detail": 19,
    "Cam_Roof": 5,
    "Cam_Back": 13,
    "Cam_Front": 13,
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
cy.glossy_bounces = 4
cy.transmission_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True

backdrop = bpy.data.objects.get("Studio_Backdrop")
FRONT_LIGHTS = ("Light_Key", "Light_Fill", "Light_Top", "Light_Door")
REAR_LIGHTS = ("Light_Rim", "Light_BackFill")
front_lights = [bpy.data.objects.get(name) for name in FRONT_LIGHTS]
rear_lights = [bpy.data.objects.get(name) for name in REAR_LIGHTS]
base_energy = {
    light.name: light.data.energy
    for light in front_lights + rear_lights
    if light is not None
}

for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    is_back = view == "Cam_Back"
    # For the rear camera the cyclorama is turned around; the front area
    # lights sit behind its wall (and poke through it), so they are switched
    # off and the rear pair becomes the key and fill.
    if backdrop is not None:
        backdrop.rotation_euler[2] = 3.141592653589793 if is_back else 0.0
    for light in front_lights:
        if light is not None:
            light.data.energy = 0.0 if is_back else base_energy[light.name]
    for light in rear_lights:
        if light is not None:
            light.data.energy = base_energy[light.name] * (3.0 if is_back else 0.55)
            light.data.spot_size = math.radians(88.0 if is_back else 68.0)
            light.data.spot_blend = 0.95 if is_back else 0.85
    scene.camera = cam
    exposure = float(cam.get("exposure", 0.0)) + (0.45 if is_back else 0.0)
    scene.view_settings.exposure = exposure
    scene.frame_set(int(CAMERA_FRAMES.get(view, 1)))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(view, view)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s")
