"""Render Demon-Sealing Pagoda stills from the saved scene.

Usage:
  Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

views: comma-separated hero, detail, base, energy (aliases of the four cameras
       Cam_Hero, Cam_Detail, Cam_Base, Cam_Energy) or `all`.
scale: output resolution multiplier (default 1.0; use 0.5 for drafts).
samples: Cycles samples (default 128; energy diagnostic capped at 32).
out_dir: defaults to renders/ beside the project root.

`energy` is an emission diagnostic of the live system: only the base, crack
seam strips, violet wisps, posts, chains, anchors and the eight Principled
Volume crack domains render, against a black world with the moon sun, cool and
warm studio lights off.  In-memory changes are restored and never saved.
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
views = argv[0].split(",") if argv else ["hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

ALIASES = {
    "hero": "Cam_Hero", "detail": "Cam_Detail", "base": "Cam_Base", "energy": "Cam_Energy",
    "Cam_Hero": "Cam_Hero", "Cam_Detail": "Cam_Detail", "Cam_Base": "Cam_Base", "Cam_Energy": "Cam_Energy",
}
OUTPUT_NAMES = {
    "Cam_Hero": "hero", "Cam_Detail": "detail_storeys", "Cam_Base": "detail_base", "Cam_Energy": "energy_diagnostic",
}
if "all" in views:
    views = ["hero", "detail", "base", "energy"]

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 6
cy.diffuse_bounces = 3
cy.glossy_bounces = 4
cy.transmission_bounces = 2
cy.volume_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
cy.volume_step_rate = 0.5
cy.volume_max_steps = 256

scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = "None"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.render.resolution_percentage = 100


def render_still(view, cam, n_samples):
    scene.camera = cam
    scene.frame_set(1)
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    cy.samples = n_samples
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES[view]}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s")


def render_energy_diagnostic(cam):
    keep_prefixes = ("Base_", "CrackSeams_", "Violet_Wisps", "Stone_Post_", "Chain_", "Volume_")
    hidden = []
    for obj in scene.objects:
        if obj.type == "MESH" and obj.name.startswith(keep_prefixes):
            continue
        if obj.type == "MESH":
            if not obj.hide_render:
                hidden.append(obj)
                obj.hide_render = True
    light_state = []
    for obj in scene.objects:
        if obj.type == "LIGHT":
            light_state.append((obj, obj.hide_render, obj.data.energy))
            obj.hide_render = False
            if obj.name.startswith("Light_Violet_Crack"):
                obj.data.energy = 4.5
            elif obj.name.startswith("Light_Fill_Cool"):
                obj.data.energy = 18.0
                obj.data.color = (0.32, 0.20, 0.65)
            else:
                obj.data.energy = 0.0
    world = scene.world
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    old_world = (tuple(bg.inputs["Color"].default_value), bg.inputs["Strength"].default_value)
    bg.inputs["Color"].default_value = (0.003, 0.002, 0.008, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    try:
        render_still("Cam_Energy", cam, min(samples, 32))
    finally:
        for obj in hidden:
            obj.hide_render = False
        for obj, was_hidden, energy in light_state:
            obj.hide_render = was_hidden
            obj.data.energy = energy
            if obj.name.startswith("Light_Fill_Cool"):
                obj.data.color = (0.498, 0.565, 1.0)
        bg.inputs["Color"].default_value = old_world[0]
        bg.inputs["Strength"].default_value = old_world[1]


for view in views:
    cam_name = ALIASES.get(view)
    cam = bpy.data.objects.get(cam_name) if cam_name else None
    if cam is None:
        print("missing camera for view", view)
        continue
    if cam_name == "Cam_Energy":
        render_energy_diagnostic(cam)
        continue
    n = samples
    if cam_name == "Cam_Hero":
        n = min(samples, 128) if scale >= 1.0 else samples
    render_still(cam_name, cam, n)
