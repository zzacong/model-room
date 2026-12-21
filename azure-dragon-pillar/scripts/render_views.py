"""Render Azure Dragon Pillar stills from the saved scene.

Usage: Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir] [frame]

views: comma-separated names from Cam_Hero, Cam_Detail, Cam_Low, Cam_Diag
       (aliases: hero, detail, low, diag / diagnostic). Default Cam_Hero.
scale: output resolution multiplier (default 1.0); samples: Cycles samples
       (default 96, diagnostic capped at 24); out_dir defaults to renders/;
       frame defaults to 1 (the pearl pulse loop start).
Cam_Diag is the emission-only scatter diagnostic: the jade deck, pillar and
four censers are flat dark greys, every realised yuanbao instance is hot gold
and every live particle smoke puff is bright cyan, with the rest hidden in
memory only. Nothing is saved.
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
samples = int(argv[2]) if len(argv) > 2 else 96
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
frame = int(argv[4]) if len(argv) > 4 else 1
os.makedirs(out_dir, exist_ok=True)

ALIASES = {"hero": "Cam_Hero", "detail": "Cam_Detail", "low": "Cam_Low",
           "diag": "Cam_Diag", "diagnostic": "Cam_Diag"}
OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Detail": "detail", "Cam_Low": "low", "Cam_Diag": "diagnostic"}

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
cy.glossy_bounces = 3
cy.transmission_bounces = 2
cy.transparent_max_bounces = 16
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
scene.frame_set(frame)


def render_still(name, cam, res_x, res_y, exposure, n_samples, denoise=True):
    scene.camera = cam
    scene.view_settings.exposure = float(exposure)
    cy.samples = n_samples
    cy.use_denoising = denoise
    scene.render.resolution_x = int(round(res_x * scale))
    scene.render.resolution_y = int(round(res_y * scale))
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(name, name)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} frame {frame} -> {scene.render.filepath} in {time.time() - started:.1f}s")


def hex_lin(hx):
    h = hx.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], 1.0)


def flat_emission(name, color_hex, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = hex_lin(color_hex)
    emit.inputs["Strength"].default_value = strength
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def render_diagnostic(cam):
    """Emission-only view: ingots hot gold, live smoke puffs cyan, keep-out props dark grey."""
    m_deck = flat_emission("Diag_Deck", "#16283C", 1.0)
    m_slab = flat_emission("Diag_Slab", "#2A4258", 1.0)
    m_prop = flat_emission("Diag_Prop", "#3E5568", 1.0)
    m_ingot = flat_emission("Diag_Ingots", "#FFC83A", 3.2)
    m_smoke = flat_emission("Diag_Smoke", "#38E8FF", 2.8)

    keep_visible = {"Jade_Base", "Pillar_Shaft", "Burner_01", "Burner_02", "Burner_03", "Burner_04", "Gold_Ingots"}
    hidden, mat_swaps, proto_swaps = [], [], []
    for obj in scene.objects:
        if obj.type == "MESH" and obj.name not in keep_visible:
            if not (obj.name.startswith("Smoke_Emitter_")):
                hidden.append(obj)
                obj.hide_render = True
        if obj.type == "LIGHT":
            hidden.append(obj)
            obj.hide_render = True
    for name, mat in (("Jade_Base", m_deck), ("Pillar_Shaft", m_slab)):
        obj = bpy.data.objects[name]
        mat_swaps.append((obj, list(obj.data.materials)))
        for i in range(len(obj.data.materials)):
            obj.data.materials[i] = mat
    for k in range(1, 5):
        obj = bpy.data.objects[f"Burner_{k:02d}"]
        mat_swaps.append((obj, list(obj.data.materials)))
        for i in range(len(obj.data.materials)):
            obj.data.materials[i] = m_prop
    for pname in ("Gold_Yuanbao", "Smoke_Puff_A", "Smoke_Puff_B", "Smoke_Wisp_C"):
        p = bpy.data.objects[pname]
        proto_swaps.append((p, list(p.data.materials)))
        for i in range(len(p.data.materials)):
            p.data.materials[i] = m_ingot if pname == "Gold_Yuanbao" else m_smoke

    bd = bpy.data.objects.get("Studio_Backdrop")
    bd_hidden = bd.hide_render if bd else None
    if bd:
        bd.hide_render = True
    wbg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    old_w = (tuple(wbg.inputs["Color"].default_value), wbg.inputs["Strength"].default_value)
    wbg.inputs["Color"].default_value = (0.004, 0.007, 0.016, 1.0)
    wbg.inputs["Strength"].default_value = 1.0
    old_samples = cy.samples
    old_denoise = cy.use_denoising
    try:
        render_still("Cam_Diag", cam, int(cam["res_x"]), int(cam["res_y"]), 0.0, min(samples, 20), denoise=False)
    finally:
        for obj, mats in mat_swaps:
            for i, m in enumerate(mats):
                obj.data.materials[i] = m
        for p, mats in proto_swaps:
            for i, m in enumerate(mats):
                p.data.materials[i] = m
        for obj in hidden:
            obj.hide_render = False
        if bd:
            bd.hide_render = bd_hidden
        wbg.inputs["Color"].default_value = old_w[0]
        wbg.inputs["Strength"].default_value = old_w[1]
        cy.samples = old_samples
        cy.use_denoising = old_denoise


for view in views:
    key = ALIASES.get(view, view)
    cam = bpy.data.objects.get(key)
    if cam is None:
        print("missing camera", key)
        continue
    if key == "Cam_Diag":
        render_diagnostic(cam)
        continue
    render_still(key, cam, int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)), samples)
