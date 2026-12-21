"""Render The Verdant Crucible stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated names from Cam_Hero, Cam_Detail, Cam_Top, wire
(default Cam_Hero); resolution scale; Cycles samples; output folder
(default renders/). `wire` renders a flat emissive wireframe pass from the
Cam_Detail framing and never saves the scene.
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
samples = int(argv[2]) if len(argv) > 2 else 96
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Detail": "detail", "Cam_Top": "top", "wire": "wireframe"}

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


def render_still(name, cam, res_x, res_y, exposure, n_samples):
    scene.camera = cam
    scene.view_settings.exposure = float(exposure)
    cy.samples = n_samples
    scene.render.resolution_x = int(round(res_x * scale))
    scene.render.resolution_y = int(round(res_y * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(name, name)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} -> {scene.render.filepath} in {time.time() - started:.1f}s")


def render_wire():
    """Hidden-line wireframe pass: dark matte shells with emissive triangle wires."""
    coll = bpy.data.collections["AlchemistsWorkshop"]
    wire = bpy.data.materials.new("Wire_Emissive")
    wire.use_nodes = True
    nt = wire.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (0.22, 1.0, 0.42, 1.0)
    emit.inputs["Strength"].default_value = 1.5
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    body = bpy.data.materials.new("Wire_Body")
    body.use_nodes = True
    bs = next(n for n in body.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bs.inputs["Base Color"].default_value = (0.010, 0.012, 0.022, 1.0)
    bs.inputs["Roughness"].default_value = 1.0
    bs.inputs["Specular IOR Level"].default_value = 0.0

    originals = [o for o in coll.all_objects if o.type == "MESH"]
    ghosts = []
    for src in originals:
        dup = src.copy()
        dup.data = src.data.copy()
        dup.name = "WIRE_" + src.name
        for parent_coll in src.users_collection:
            parent_coll.objects.link(dup)
        dup.data.materials.clear()
        dup.data.materials.append(body)
        dup.data.materials.append(wire)
        for poly in dup.data.polygons:
            poly.material_index = 0
        mod = dup.modifiers.new("Wire", "WIREFRAME")
        mod.thickness = 0.0021
        mod.use_replace = False
        mod.use_boundary = True
        mod.use_even_offset = False
        mod.offset = 0.0
        mod.material_offset = 1
        ghosts.append((src, dup))
    for src, dup in ghosts:
        src.hide_render = True
    cam = bpy.data.objects["Cam_Detail"]
    studio_lights = [(o, o.data.energy) for o in bpy.data.objects if o.type == "LIGHT"]
    try:
        old_denoise = cy.use_denoising
        cy.use_denoising = False
        for light_obj, _ in studio_lights:
            light_obj.data.energy = 0.0
        render_still("wire", cam, 1600, 1000, 0.0, 24)
        cy.use_denoising = old_denoise
    finally:
        for light_obj, energy in studio_lights:
            light_obj.data.energy = energy
        for src, dup in ghosts:
            dup_mesh = dup.data
            bpy.data.objects.remove(dup, do_unlink=True)
            bpy.data.meshes.remove(dup_mesh)
        for src, _ in ghosts:
            src.hide_render = False
        bpy.data.materials.remove(wire)
        bpy.data.materials.remove(body)
    scene.camera = bpy.data.objects["Cam_Hero"]


for view in views:
    if view == "wire":
        render_wire()
        continue
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    n = samples
    if view == "Cam_Top":
        n = min(samples, 64)
    render_still(view, cam, int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)), n)
