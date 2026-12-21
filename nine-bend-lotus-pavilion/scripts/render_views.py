"""Render Nine-Bend Lotus Pavilion stills from the saved scene.

Usage: Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

views: comma-separated names from Cam_Hero, Cam_Gate, Cam_Pavilion, Cam_Bridge,
       Cam_Lotus (aliases: hero, gate, pavilion, bridge, lotus_diagnostic).
       Default Cam_Hero. `Cam_Lotus` is the emission-only keep-out diagnostic:
       water navy, bridge slabs + joints cyan, every realised lotus leaf neon
       pink and every realised lotus flower neon yellow, everything else hidden.
scale: output resolution multiplier (default 1.0); samples: Cycles samples
       (default 112, wide/diagnostic capped lower); out_dir defaults to renders/.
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
samples = int(argv[2]) if len(argv) > 2 else 112
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

ALIASES = {"hero": "Cam_Hero", "gate": "Cam_Gate", "pavilion": "Cam_Pavilion", "bridge": "Cam_Bridge",
           "lotus": "Cam_Lotus", "lotus_diagnostic": "Cam_Lotus"}
OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Gate": "gate", "Cam_Pavilion": "pavilion", "Cam_Bridge": "bridge_koi",
                "Cam_Lotus": "lotus_diagnostic"}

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
scene.render.use_motion_blur = False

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
scene.frame_set(1)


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


def render_lotus_diagnostic(cam):
    """Emission-only diagnostic: navy water, cyan bridge, neon-pink leaves, neon-yellow flowers."""
    cy.use_denoising = False
    m_water = flat_emission("Diag_Water", "#0A1A2E", 1.0)
    m_bed = flat_emission("Diag_Bed", "#13283A", 1.0)
    m_bridge = flat_emission("Diag_Bridge", "#28E4FF", 1.35)
    m_leaf = flat_emission("Diag_Leaves", "#FF3FA4", 2.5)
    m_flower = flat_emission("Diag_Flowers", "#FFE23A", 2.5)
    m_far = flat_emission("Diag_Far", "#070C16", 1.0)

    diorama = bpy.data.collections["LotusPavilion"]
    hide_list, swaps, proto_swaps = [], [], []
    keep_visible = {"Water", "Garden_Bed"}
    for obj in list(diorama.all_objects):
        if obj.type != "MESH":
            continue
        nm = obj.name
        if nm in keep_visible:
            continue
        if nm.startswith("Bridge_Seg_") or nm.startswith("Bridge_Joint_"):
            continue
        if nm in ("Lotus_Leaves", "Lotus_Flowers"):
            continue
        if not obj.hide_render:
            hide_list.append(obj)
            obj.hide_render = True
    for nm, mat in (("Water", m_water), ("Garden_Bed", m_bed)):
        obj = bpy.data.objects[nm]
        swaps.append((obj, [m for m in obj.data.materials]))
        for i in range(len(obj.data.materials)):
            obj.data.materials[i] = mat
        for p in obj.data.polygons:
            p.material_index = 0
    for obj in list(diorama.all_objects):
        nm = obj.name
        if nm.startswith("Bridge_Seg_") or nm.startswith("Bridge_Joint_"):
            swaps.append((obj, [m for m in obj.data.materials]))
            for i in range(len(obj.data.materials)):
                obj.data.materials[i] = m_bridge
            for p in obj.data.polygons:
                p.material_index = 0
    for proto in bpy.data.objects:
        if proto.name.startswith("LotusLeaf_Proto_"):
            proto_swaps.append((proto, [m for m in proto.data.materials], m_leaf))
        elif proto.name.startswith("LotusFlower_Proto_"):
            proto_swaps.append((proto, [m for m in proto.data.materials], m_flower))
    for proto, _old, mat in proto_swaps:
        for i in range(len(proto.data.materials)):
            proto.data.materials[i] = mat
        for p in proto.data.polygons:
            p.material_index = 0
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
    world_bg.inputs["Color"].default_value = (0.003, 0.004, 0.010, 1.0)
    world_bg.inputs["Strength"].default_value = 1.0
    old_samples, old_denoise = cy.samples, cy.use_denoising
    old_res = (scene.render.resolution_x, scene.render.resolution_y)
    try:
        render_still("Cam_Lotus", cam, int(cam["res_x"]), int(cam["res_y"]), 0.0, min(samples, 16))
    finally:
        for obj, mats in swaps:
            for k, m in enumerate(mats):
                obj.data.materials[k] = m
        for proto, mats, _mat in proto_swaps:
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
    if view == "Cam_Lotus":
        render_lotus_diagnostic(cam)
        continue
    n = samples
    if view != "Cam_Hero":
        n = min(samples, 80)
    render_still(view, cam, int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)), n)
