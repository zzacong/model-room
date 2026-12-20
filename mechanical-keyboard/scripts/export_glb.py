"""Headless export of the Keyboard collection tree to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `Keyboard` tree (Keycaps, Chassis, Accessories) is exported; the
Studio sweep, lights and cameras stay in Blender.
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

keyboard = bpy.data.collections.get("Keyboard")
if keyboard is None:
    raise SystemExit("Keyboard collection is missing")

keep_objects = [obj for obj in keyboard.all_objects if obj.type == "MESH"]
if len(keep_objects) != 71:
    raise SystemExit(f"expected 71 keyboard meshes, found {len(keep_objects)}")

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
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
)

# World-space bounds and triangle counts of the evaluated export meshes.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
by_collection = {}
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    by_collection[obj.users_collection[0].name] = by_collection.get(obj.users_collection[0].name, 0) + tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("COLLECTION_COUNTS", {c.name: len([o for o in keep_objects if o.users_collection[0] == c]) for c in keyboard.children})
print("EXPORTED_TRIANGLES", total_triangles, by_collection)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_MM", [round(v * 1000, 2) for v in (maxs - mins)])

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
    len(data.get("images", [])),
    "animations",
    len(data.get("animations", [])),
)
print("extensionsUsed", data.get("extensionsUsed", []))
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]][:8], "...")
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material",
        mat.get("name"),
        "baseColor",
        [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallic",
        round(pbr.get("metallicFactor", 1.0), 3),
        "roughness",
        round(pbr.get("roughnessFactor", 1.0), 3),
        "doubleSided",
        mat.get("doubleSided", False),
    )
