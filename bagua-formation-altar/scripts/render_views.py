"""Render Bagua Formation Altar stills from the saved scene.

Usage:
  Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir] [views...]

views: comma-separated hero, taiji, rings, diagnostic (or `all`).
scale: output resolution multiplier (default 1.0; 0.6 for drafts).
samples: Cycles samples (default per view: hero 128, details 96, diagnostic 64).
out_dir: defaults to renders/ beside the project root.

`diagnostic` re-renders the hero camera at frame 41 with the sun and soft
lights off and the rims dimmed, so the emissive inlays, rune rings, sword
fullers and the compositor glare carry the frame and the +120 / -240 / +360
degree ring rotation is plain to see against the frame-1 hero.  In-memory
changes only; nothing is saved back.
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
samples_arg = int(argv[2]) if len(argv) > 2 else 0
out_dir = os.path.abspath(argv[3]) if len(argv) > 3 else os.path.join(ROOT, "renders")
if "all" in views:
    views = ["hero", "taiji", "rings", "diagnostic"]
os.makedirs(out_dir, exist_ok=True)

OUTPUT_NAMES = {"hero": "hero", "taiji": "detail_taiji", "rings": "detail_rings", "diagnostic": "formation_diagnostic"}
DEFAULT_SAMPLES = {"hero": 128, "taiji": 96, "rings": 96, "diagnostic": 64}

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
cy.max_bounces = 5
cy.diffuse_bounces = 2
cy.glossy_bounces = 3
cy.transmission_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False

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


def render_still(view, cam_name, frame, n_samples, exposure):
    cam = bpy.data.objects[cam_name]
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.camera = cam
    scene.frame_set(frame)
    scene.view_settings.exposure = exposure
    cy.samples = n_samples
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES[view]}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} frame {frame} -> {scene.render.filepath} in {time.time() - started:.1f}s")


def render_diagnostic(n_samples):
    """Hero camera at frame 41, emission-led lighting: proves rotation and glare."""
    cam = bpy.data.objects["Cam_Hero"]
    dim = {"Light_Moon_Sun": 0.0, "Light_Key_Soft": 0.0, "Light_Fill_Warm": 0.0,
           "Light_Rim_Cyan": 0.28, "Light_Rim_Violet": 0.28, "Light_Taiji_Spill": 0.0}
    saved = []
    for name, factor in dim.items():
        data = bpy.data.objects[name].data
        saved.append((data, data.energy))
        data.energy = data.energy * factor
    world = scene.world
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    old_color, old_strength = tuple(bg.inputs["Color"].default_value), bg.inputs["Strength"].default_value
    bg.inputs["Color"].default_value = (0.002, 0.003, 0.010, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    try:
        render_still("diagnostic", "Cam_Hero", 41, min(n_samples, 64), float(cam["exposure"]) - 0.15)
    finally:
        for data, energy in saved:
            data.energy = energy
        bg.inputs["Color"].default_value = old_color
        bg.inputs["Strength"].default_value = old_strength


for view in views:
    if view == "hero":
        render_still("hero", "Cam_Hero", 1, samples_arg or DEFAULT_SAMPLES["hero"], float(bpy.data.objects["Cam_Hero"]["exposure"]))
    elif view == "taiji":
        # the hovering halos would cross the lens: hide them in memory for this still only
        hidden = [o for o in scene.objects if o.name.startswith("Formation_Ring") and not o.hide_render]
        for o in hidden:
            o.hide_render = True
        try:
            render_still("taiji", "Cam_Taiji", 1, samples_arg or DEFAULT_SAMPLES["taiji"], float(bpy.data.objects["Cam_Taiji"]["exposure"]))
        finally:
            for o in hidden:
                o.hide_render = False
    elif view == "rings":
        render_still("rings", "Cam_Rings", 1, samples_arg or DEFAULT_SAMPLES["rings"], float(bpy.data.objects["Cam_Rings"]["exposure"]))
    elif view == "diagnostic":
        render_diagnostic(samples_arg or DEFAULT_SAMPLES["diagnostic"])
    else:
        print("unknown view", view)
