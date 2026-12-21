"""Render Machined Mounting Flange studio stills from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
Args after --: comma-separated camera names (default Cam_Hero), resolution
scale, Cycles samples, and an optional output folder (default renders/).
Each camera carries its own resolution in `res_x` / `res_y` custom properties.

Cam_Section renders an in-memory cutaway: the evaluated flange is bisected at
y = 0 (front half removed) and the cut faces are tinted machining orange. The
section object, cutter, light and material exist only for that render;
nothing is saved back to scene.blend.
"""
import math
import os
import sys
import time

import bmesh
import bpy
from mathutils import Matrix, Vector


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
sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import flange_common as C  # noqa: E402

OUTPUT_NAMES = C.CAMERA_OUTPUTS
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.015
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
cy.max_bounces = 10
cy.diffuse_bounces = 4
cy.glossy_bounces = 6
cy.transmission_bounces = 4
cy.transparent_max_bounces = 8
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


# ============================================================================ section rig
def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def build_section_rig():
    """Cut the evaluated flange at y = 0 in memory and tint the cut faces."""
    flange = bpy.data.objects[C.OBJ_FLANGE]
    rig_coll = bpy.data.collections.new("SECTION_Rig")
    scene.collection.children.link(rig_coll)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = flange.evaluated_get(depsgraph)
    baked = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
    baked.name = "SECTION_Flange"
    section = bpy.data.objects.new("SECTION_Flange", baked)
    section.matrix_world = flange.matrix_world.copy()
    rig_coll.objects.link(section)

    section_steel = bpy.data.materials.new("SECTION_Steel")
    section_steel.use_nodes = True
    bsdf = section_steel.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.46, 0.48, 0.52, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.32
    cut_face = bpy.data.materials.get(C.MAT_SECTION)
    baked.materials.clear()
    baked.materials.append(section_steel)
    baked.materials.append(cut_face)
    for poly in baked.polygons:
        poly.material_index = 0

    # Cutter: box covering y < 0 (front half) and all of x, z.
    bm = bmesh.new()
    box = Matrix.Translation((0.0, -0.15, 0.0)) @ Matrix.Diagonal((0.5, 0.3, 0.2, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=box)
    cutter_mesh = bpy.data.meshes.new("SECTION_Cutter")
    bm.to_mesh(cutter_mesh)
    bm.free()
    cutter_mesh.materials.append(cut_face)
    cutter = bpy.data.objects.new("SECTION_Cutter", cutter_mesh)
    cutter.hide_render = True
    cutter.display_type = "WIRE"
    rig_coll.objects.link(cutter)

    mod = section.modifiers.new("SECTION_Cut", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.operand_type = "OBJECT"
    mod.object = cutter
    mod.solver = "EXACT"

    # Bake the cut result so the cut faces can be assigned the section colour.
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    cut_mesh = bpy.data.meshes.new_from_object(section.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph)
    cut_mesh.name = "SECTION_Flange_Cut"
    # The boolean leaves an extra empty material slot behind; rebuild the two
    # slots so index 1 is guaranteed to be the section colour.
    cut_mesh.materials.clear()
    cut_mesh.materials.append(section_steel)
    cut_mesh.materials.append(cut_face)
    cap_faces = 0
    for poly in cut_mesh.polygons:
        on_plane = abs(poly.center.y) < 1e-5 and abs(poly.normal.y) > 0.99
        poly.material_index = 1 if on_plane else 0
        cap_faces += int(on_plane)
    section.modifiers.clear()
    section.data = cut_mesh
    print("SECTION cut faces:", cap_faces, "| triangles:", sum(len(p.vertices) - 2 for p in cut_mesh.polygons))

    # Soft frontal fill so the internal walls and the cut face read clearly.
    data = bpy.data.lights.new("SECTION_Fill", "AREA")
    data.energy = 7.0
    data.color = (0.88, 0.93, 1.0)
    data.shape = "RECTANGLE"
    data.size = 0.55
    data.size_y = 0.36
    fill = bpy.data.objects.new("SECTION_Fill", data)
    fill.location = (0.06, -0.42, 0.24)
    aim(fill, (0.0, 0.02, 0.01))
    rig_coll.objects.link(fill)
    return section, fill


section_objs = None
if "Cam_Section" in views:
    section_objs = build_section_rig()

# The plan view drops the stage so the disc reads as a clean technical drawing
# on a dark field; the world fill is raised a little to keep the field navy.
stage = bpy.data.objects.get("Studio_Stage")
world_bg = scene.world.node_tree.nodes["Background"] if scene.world else None
saved_world_strength = world_bg.inputs["Strength"].default_value if world_bg else None

for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    in_section = view == "Cam_Section"
    flange = bpy.data.objects.get(C.OBJ_FLANGE)
    if section_objs is not None:
        section, fill = section_objs
        section.hide_render = not in_section
        fill.hide_render = not in_section
        flange.hide_render = in_section
    is_plan = view == "Cam_Top"
    if stage is not None:
        stage.hide_render = is_plan
    if world_bg is not None:
        world_bg.inputs["Strength"].default_value = 1.0 if is_plan else saved_world_strength
    scene.camera = cam
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(view, view)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} -> {scene.render.filepath} in {time.time() - started:.1f}s")
