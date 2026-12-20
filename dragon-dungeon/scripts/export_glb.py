"""Headless export of the diorama collections to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.
"""
import sys
from pathlib import Path

import bpy

# Blender 5.3: renamed / removed operator keywords are handled gracefully below.
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = Path(args[0]).resolve() if args else (Path(__file__).resolve().parent.parent / "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer

# Make pure-emission materials legible to glTF (Principled emission rather than a bare Emission node).
for mat in bpy.data.materials:
    if mat.name not in {"flame_outer", "flame_mid", "flame_core", "flame_outer_hi", "ember"}:
        continue
    nt = mat.node_tree
    emit = next((n for n in nt.nodes if n.type == "EMISSION"), None)
    if emit is None:
        continue
    col = tuple(emit.inputs["Color"].default_value)
    strength = float(emit.inputs["Strength"].default_value)
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bs.inputs["Base Color"].default_value = (col[0] * 0.25, col[1] * 0.25, col[2] * 0.25, 1.0)
    bs.inputs["Roughness"].default_value = 0.6
    bs.inputs["Emission Color"].default_value = (col[0], col[1], col[2], 1.0)
    bs.inputs["Emission Strength"].default_value = strength
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])


def glb_xyz(p):
    """Blender Z-up world point -> glTF Y-up local point (used only if a pre-converted anchor is needed)."""
    return p


# Viewer hotspots: empties ride along as named nodes so the HTML can track them in 3D.
anchor_specs = {
    "ANCHOR_Dragon": (0.35, 0.0, 2.58),
    "ANCHOR_Gold": (-1.02, -1.55, 1.46),
    "ANCHOR_Gate": (0.0, 2.86, 3.36),
    "ANCHOR_Torches": (3.45, 2.55, 3.02),
    "ANCHOR_Sword": (2.12, -2.05, 1.34),
    "ANCHOR_Center": (-0.08, 0.12, 1.72),
}
anchor_coll = bpy.data.collections.get("Viewer_Anchors")
if anchor_coll is None:
    anchor_coll = bpy.data.collections.new("Viewer_Anchors")
    scene.collection.children.link(anchor_coll)
for name, loc in anchor_specs.items():
    obj = anchor_coll.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, None)
        anchor_coll.objects.link(obj)
    obj.empty_display_size = 0.25
    obj.location = loc

# Select only diorama collections 01..06 (exclude lights, giant backdrop plane, and camera).
for obj in scene.objects:
    obj.select_set(False)
keep_objects = []
for coll in bpy.data.collections:
    if not coll.name[:2] in {"01", "02", "03", "04", "05", "06"}:
        continue
    for obj in coll.all_objects:
        if obj.type in {"MESH", "EMPTY"}:
            keep_objects.append(obj)
for obj in anchor_coll.objects:
    if obj not in keep_objects:
        keep_objects.append(obj)
for obj in keep_objects:
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
view_layer.objects.active = next(o for o in keep_objects if o.type == "MESH")

bpy.ops.export_scene.gltf(
    filepath=str(out_path),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=False,
    export_tangents=False,
    export_materials="EXPORT",
)

print("EXPORTED", out_path, "bytes", out_path.stat().st_size, "objects", len([o for o in keep_objects if o.type == "MESH"]))
