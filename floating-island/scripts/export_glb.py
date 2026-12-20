"""Headless export of the FloatingIsland collection tree to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `FloatingIsland` tree is exported; studio lights, cameras, backdrop
and world stay in Blender. No textures, no animations, one root empty with 16
mesh children and a shared pastel Principled palette.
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

island = bpy.data.collections.get("FloatingIsland")
if island is None:
    raise SystemExit("FloatingIsland collection is missing")

keep_objects = list(island.all_objects)
mesh_objects = [obj for obj in keep_objects if obj.type == "MESH"]
for required in ("Island_Body", "Cottage", "Pine_1", "Pine_2", "Pine_3", "Stone_Path",
                 "Fence", "Pond_Water", "Waterfall", "Mist_Clouds", "Decor"):
    if bpy.data.objects.get(required) is None:
        raise SystemExit(f"expected mesh {required} is missing")
if len(mesh_objects) != 16:
    raise SystemExit(f"expected 16 island meshes, found {len(mesh_objects)}")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Island_Body"]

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

# World-space bounds and triangle counts of the exported meshes.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
for obj in mesh_objects:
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
print("OBJECT_COUNT", len(keep_objects), "MESHES", len(mesh_objects))
print("EXPORTED_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 3) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print("nodes", len(data.get("nodes", [])), "meshes", len(data.get("meshes", [])),
      "materials", len(data.get("materials", [])), "images", len(data.get("images", [])),
      "textures", len(data.get("textures", [])), "animations", len(data.get("animations", [])),
      "cameras", len(data.get("cameras", [])), "skins", len(data.get("skins", [])))
print("extensionsUsed", data.get("extensionsUsed", []), "extensionsRequired", data.get("extensionsRequired", []))
roots = [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]]
children = [data["nodes"][i].get("name") for i in data["nodes"][data["nodes"].index(next(n for n in data["nodes"] if n.get("name") == "FloatingIsland"))].get("children", [])]
print("scene_roots", roots)
print("root_children", children)
print("node_names", sorted(n.get("name", "?") for n in data["nodes"]))
print("material_names", sorted(m.get("name", "?") for m in data.get("materials", [])))
for mat in data.get("materials", []):
    if mat.get("name") in ("Window_Glow", "Water_Aqua", "Mist_Pale", "Grass_Mint", "Roof_Coral"):
        pbr = mat.get("pbrMetallicRoughness", {})
        print("  material", mat.get("name"), "base", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
              "metallic", round(pbr.get("metallicFactor", 1.0), 3), "roughness", round(pbr.get("roughnessFactor", 1.0), 3),
              "emissive", [round(c, 4) for c in mat.get("emissiveFactor", [0, 0, 0])],
              "ext", mat.get("extensions", {}))
