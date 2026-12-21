"""Headless export of the DrapedTablecloth collection tree to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `DrapedTablecloth` tree (Table, Cloth, Decor) is exported. The Studio
sweep, lights and cameras plus the Simulation provenance sheet stay in Blender.
The four JPEG maps in assets/textures/ are embedded as-is.
"""
import json
import os
import struct
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer

root = bpy.data.collections.get("DrapedTablecloth")
if root is None:
    raise SystemExit("DrapedTablecloth collection is missing")

EXPECTED = {
    "Table_Top", "Table_Apron", "Table_Leg_A", "Table_Leg_B", "Table_Leg_C", "Table_Leg_D",
    "Cloth_Draped", "Bowl_Ceramic",
    "Apple_1", "Apple_2", "Apple_3",
    "Apple_1_Stem", "Apple_2_Stem", "Apple_3_Stem", "Apple_1_Leaf", "Apple_3_Leaf",
}
keep_objects = [obj for obj in root.all_objects if obj.type == "MESH"]
names = {obj.name for obj in keep_objects}
if names != EXPECTED:
    raise SystemExit(f"unexpected DrapedTablecloth meshes: missing {sorted(EXPECTED - names)}, extra {sorted(names - EXPECTED)}")
if bpy.data.objects["Cloth_Draped"].modifiers:
    raise SystemExit("Cloth_Draped still carries modifiers; the simulation result must be applied")
for obj in keep_objects:
    for mod in obj.modifiers:
        if mod.type != "COLLISION":
            raise SystemExit(f"{obj.name} has a non-collision modifier {mod.name} ({mod.type}); apply it before export")

# Make sure every material that must be visible from both sides is flagged so.
for mat_name in ("Cloth_Gingham", "Apple_Leaf"):
    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        mat.use_backface_culling = False

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = keep_objects[0]

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_jpeg_quality=92,
)

# World-space bounds and triangle counts of the exported meshes.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
total_vertices = 0
by_collection = {}
by_object = {}
for obj in sorted(keep_objects, key=lambda o: o.name):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    total_vertices += len(mesh.vertices)
    by_object[obj.name] = tris
    coll_name = obj.users_collection[0].name
    by_collection[coll_name] = by_collection.get(coll_name, 0) + tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("COLLECTION_COUNTS", by_collection)
print("EXPORTED_VERTICES", total_vertices)
print("EXPORTED_TRIANGLES", total_triangles)
print("TRIANGLES_BY_OBJECT", by_object)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 4) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))

images = data.get("images", [])
bin_offset = 12 + 8 + chunk_len
print("GLB", magic.decode("ascii"), "v", version, "bytes", length, "file_bytes", os.path.getsize(out_path))
print(
    "nodes", len(data.get("nodes", [])),
    "meshes", len(data.get("meshes", [])),
    "primitives", sum(len(m.get("primitives", [])) for m in data.get("meshes", [])),
    "materials", [mat.get("name") for mat in data.get("materials", [])],
    "images", [(img.get("name"), img.get("mimeType")) for img in images],
    "animations", len(data.get("animations", [])),
    "cameras", len(data.get("cameras", [])),
    "skins", len(data.get("skins", [])),
)
print("extensionsUsed", data.get("extensionsUsed", []), "extensionsRequired", data.get("extensionsRequired", []))
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
print("node_names", sorted(n.get("name", "?") for n in data.get("nodes", [])))
for img in images:
    view = data["bufferViews"][img["bufferView"]]
    print("  image", img.get("name"), img.get("mimeType"), view["byteLength"], "bytes")
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material", mat.get("name"),
        "baseColor", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallic", round(pbr.get("metallicFactor", 1.0), 3),
        "roughness", round(pbr.get("roughnessFactor", 1.0), 3),
        "baseTex", "baseColorTexture" in pbr,
        "doubleSided", mat.get("doubleSided", False),
        "ext", sorted(mat.get("extensions", {}).keys()),
    )
