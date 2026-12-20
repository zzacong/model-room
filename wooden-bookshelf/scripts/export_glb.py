"""Headless export of the BookshelfSetup collection to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

The source .blend is opened read-only and never saved. Board bevels and
weighted normals are evaluated by the exporter (export_apply=True); the walnut
and oak texture sets travel packed inside the binary glTF, while the studio
cyclorama, lights and cameras stay out.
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

coll = bpy.data.collections.get("BookshelfSetup")
if coll is None:
    raise SystemExit("BookshelfSetup collection is missing")

keep_objects = [obj for obj in coll.all_objects if obj.type == "MESH"]
if not keep_objects:
    raise SystemExit("BookshelfSetup has no mesh objects")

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
    export_tangents=True,
    export_materials="EXPORT",
)

# World-space bounds of the modifier-evaluated meshes, to check real-world scale.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    total_triangles += len(mesh.loop_triangles)
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("EXPORTED_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 4) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 4) for v in maxs])
print("SIZE_XYZ_CM", [round(v * 100, 2) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "meshes",
    len(data.get("meshes", [])),
    "nodes",
    len(data.get("nodes", [])),
    "materials",
    [mat.get("name") for mat in data.get("materials", [])],
    "images",
    [(img.get("name"), img.get("mimeType")) for img in data.get("images", [])],
    "animations",
    len(data.get("animations", [])),
    "extensionsUsed",
    data.get("extensionsUsed", []),
)
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]][:8], "...")
for mat in data.get("materials", []):
    if not mat.get("name", "").startswith(("Walnut", "Oak")):
        continue
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material",
        mat.get("name"),
        "baseTex",
        "baseColorTexture" in pbr,
        "MRtex",
        "metallicRoughnessTexture" in pbr,
        "normalTex",
        "normalTexture" in mat,
    )
