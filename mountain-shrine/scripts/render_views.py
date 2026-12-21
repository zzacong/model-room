"""Render Sakura Summit Shrine stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

views: comma-separated names from Cam_Hero, Cam_Detail, Cam_Stairs, Cam_Petals,
       Cam_Wide (aliases: hero, detail, stairs, petals_diagnostic, wide).
       Default Cam_Hero. `Cam_Petals` runs the emission-only scatter diagnostic:
       only the ground, the 14 steps and the realised petal instances render, in
       flat diagnostic colours, so every petal and its clearance from the stairs
       can be inspected.
scale: output resolution multiplier (default 1.0); samples: Cycles samples
       (default 128, diagnostic capped at 24); out_dir defaults to renders/.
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

ALIASES = {"hero": "Cam_Hero", "detail": "Cam_Detail", "stairs": "Cam_Stairs",
           "petals": "Cam_Petals", "petals_diagnostic": "Cam_Petals", "wide": "Cam_Wide"}
OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Detail": "detail", "Cam_Stairs": "stairs",
                "Cam_Petals": "petals_diagnostic", "Cam_Wide": "wide"}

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


def render_still(name, cam, res_x, res_y, exposure, n_samples):
    scene.camera = cam
    scene.view_settings.exposure = float(exposure)
    cy.samples = n_samples
    scene.render.resolution_x = int(round(res_x * scale))
    scene.render.resolution_y = int(round(res_y * scale))
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(name, name)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} -> {scene.render.filepath} in {time.time() - started:.1f}s")


def flat_emission(name, color_hex, strength, base_hex=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = hex_lin(color_hex)
    emit.inputs["Strength"].default_value = strength
    emit.inputs["Color"].default_value = hex_lin(base_hex or color_hex)
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    return mat, emit


def hex_lin(hx):
    h = hx.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], 1.0)


def render_petals_diagnostic(cam):
    """Emission-only diagnostic: ground dark, steps cyan, realised petals neon pink."""
    cy.use_denoising = False
    # diagnostic materials
    m_ground, e_ground = flat_emission("Diag_Ground", "#1B2540", 1.0)
    e_ground.inputs["Strength"].default_value = 1.0
    m_stair, e_stair = flat_emission("Diag_Stairs", "#38E8FF", 1.35)
    m_petal, e_petal = flat_emission("Diag_Petals", "#FF4FA3", 2.6)
    m_far, e_far = flat_emission("Diag_Far", "#0C1020", 1.0)

    diorama = bpy.data.collections["MountainShrine"]
    diorama_names = {o.name for o in diorama.all_objects}
    hide_list = []
    swaps = []
    proto_swaps = []

    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        name = obj.name
        if name in diorama_names and not (name == "Rock_Base" or name.startswith("Step_") or name == "Petal_Scatter"):
            if not obj.hide_render:
                hide_list.append(obj)
                obj.hide_render = True
        elif name == "Petal_Scatter":
            # the scatter domain mesh itself is not shown; only its instances are
            continue
    # studio: switch lights off, hide the backdrop, black world
    light_state = []
    for obj in scene.objects:
        if obj.type == "LIGHT":
            light_state.append((obj, obj.data.energy))
            obj.data.energy = 0.0
        if obj.type == "MESH" and obj.name == "Studio_Backdrop":
            hide_list.append(obj)
            obj.hide_render = True
    world_bg = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    old_world = (tuple(world_bg.inputs["Color"].default_value), world_bg.inputs["Strength"].default_value)
    world_bg.inputs["Color"].default_value = (0.004, 0.005, 0.012, 1.0)
    world_bg.inputs["Strength"].default_value = 1.0

    # recolour ground + steps
    for name, mat in (("Rock_Base", m_ground),):
        obj = bpy.data.objects[name]
        swaps.append((obj, [m for m in obj.data.materials]))
        for i in range(len(obj.data.materials)):
            obj.data.materials[i] = mat
        for p in obj.data.polygons:
            p.material_index = 0
    for i in range(1, 15):
        obj = bpy.data.objects[f"Step_{i:02d}"]
        swaps.append((obj, [m for m in obj.data.materials]))
        for k in range(len(obj.data.materials)):
            obj.data.materials[k] = m_stair
        for p in obj.data.polygons:
            p.material_index = 0
    # recolour the three petal prototypes so every instance glows hot pink
    for proto in bpy.data.objects:
        if proto.name.startswith("Petal_Proto_"):
            proto_swaps.append((proto, [m for m in proto.data.materials]))
            for k in range(len(proto.data.materials)):
                proto.data.materials[k] = m_petal

    old_samples = cy.samples
    old_denoise = cy.use_denoising
    old_res = (scene.render.resolution_x, scene.render.resolution_y)
    try:
        render_still("Cam_Petals", cam, int(cam["res_x"]), int(cam["res_y"]), 0.0, min(samples, 24))
    finally:
        for obj, mats in swaps:
            for k, m in enumerate(mats):
                obj.data.materials[k] = m
        for proto, mats in proto_swaps:
            for k, m in enumerate(mats):
                proto.data.materials[k] = m
        for obj in hide_list:
            obj.hide_render = False
        for obj, energy in light_state:
            obj.data.energy = energy
        world_bg.inputs["Color"].default_value = old_world[0]
        world_bg.inputs["Strength"].default_value = old_world[1]
        cy.samples = old_samples
        cy.use_denoising = old_denoise
        scene.render.resolution_x, scene.render.resolution_y = old_res


for view in views:
    view = ALIASES.get(view, view)
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    if view == "Cam_Petals":
        render_petals_diagnostic(cam)
        continue
    n = samples
    if view == "Cam_Wide":
        n = min(samples, 96)
    render_still(view, cam, int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)), n)
