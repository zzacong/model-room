"""Headless export of the evaluated flange to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only `Flange_Machined` (collection `Flange`) is exported. Its live Boolean and
Bevel stack is evaluated at export time (export_apply=True); the cutters stay
in the hidden `Cutters` collection and the Studio never leaves Blender. glTF
cannot carry the procedural lathe-turned steel graph, so the material is
swapped in memory for `Steel_Machined_Satin`, an image-free Principled twin.

glTF is Y-up: Blender (x, y, z) maps to glTF (x, z, -y), so the flange axis
(Blender +Z) becomes glTF +Y and the 16 mm thickness lies along glTF Y.
"""
import json
import os
import struct
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import flange_common as C  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else C.GLB_PATH

scene = bpy.context.scene
view_layer = bpy.context.view_layer

flange_coll = bpy.data.collections.get(C.COLL_FLANGE)
if flange_coll is None:
    raise SystemExit("Flange collection is missing")
keep_objects = [obj for obj in flange_coll.all_objects if obj.type == "MESH"]
if [obj.name for obj in keep_objects] != [C.OBJ_FLANGE]:
    raise SystemExit(f"expected only {C.OBJ_FLANGE}, found {[o.name for o in keep_objects]}")
flange = keep_objects[0]
if len(flange.data.materials) != 1:
    raise SystemExit(f"{C.OBJ_FLANGE} must carry one material, has {len(flange.data.materials)}")
web_material = bpy.data.materials.get(C.MAT_STEEL_WEB)
if web_material is None:
    raise SystemExit(f"missing web material {C.MAT_STEEL_WEB}; rebuild scene.blend")

# In-memory material swap; nothing is saved back to the .blend.
flange.data.materials[0] = web_material

for obj in scene.objects:
    obj.select_set(False)
flange.hide_set(False)
flange.hide_viewport = False
flange.hide_render = False
flange.select_set(True)
view_layer.objects.active = flange

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=False,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_vertex_color="NONE",
    export_attributes=False,
    export_skins=False,
    export_morph=False,
)

# World-space bounds and triangle count of the evaluated export mesh.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
evaluated = flange.evaluated_get(depsgraph)
eval_mesh = evaluated.to_mesh()
eval_mesh.calc_loop_triangles()
blender_triangles = len(eval_mesh.loop_triangles)
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
for vertex in eval_mesh.vertices:
    point = evaluated.matrix_world @ vertex.co
    mins = Vector(map(min, mins, point))
    maxs = Vector(map(max, maxs, point))
evaluated.to_mesh_clear()

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("BLENDER_EVALUATED_TRIS", blender_triangles)
print("BLENDER_BOUNDS_MIN_XYZ_M", [round(v, 6) for v in mins])
print("BLENDER_BOUNDS_MAX_XYZ_M", [round(v, 6) for v in maxs])
print("BLENDER_SIZE_XYZ_M", [round(v, 6) for v in (maxs - mins)])

# ----------------------------------------------------------------------------- read back the GLB
with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
    bin_len, bin_type = struct.unpack("<II", handle.read(8))
    binary = handle.read(bin_len)

meshes = data.get("meshes", [])
prims = [prim for mesh_def in meshes for prim in mesh_def.get("primitives", [])]
prim_tris = sum(data["accessors"][p["indices"]]["count"] // 3 for p in prims)
prim_verts = sum(data["accessors"][p["attributes"]["POSITION"]]["count"] for p in prims)
attrs = sorted({key for p in prims for key in p.get("attributes", {})})
gmin = [float("inf")] * 3
gmax = [float("-inf")] * 3
for prim in prims:
    acc = data["accessors"][prim["attributes"]["POSITION"]]
    for i in range(3):
        gmin[i] = min(gmin[i], acc["min"][i])
        gmax[i] = max(gmax[i], acc["max"][i])

print("GLB", magic.decode("ascii"), "v", version, "bytes", length, "| json_chunk", chunk_len, "| bin_chunk", bin_len)
print("GLB_TRIANGLES", prim_tris, "| primitives", len(prims), "| vertices", prim_verts, "| attributes", attrs)
print("GLB_BOUNDS_MIN_XYZ_M", [round(v, 6) for v in gmin])
print("GLB_BOUNDS_MAX_XYZ_M", [round(v, 6) for v in gmax])
print("GLB_SIZE_XYZ_M_GltfYUp", [round(b - a, 6) for a, b in zip(gmin, gmax)])
print("meshes", len(meshes), "nodes", len(data.get("nodes", [])),
      "materials", [m.get("name") for m in data.get("materials", [])],
      "textures", len(data.get("textures", [])), "images", len(data.get("images", [])),
      "animations", len(data.get("animations", [])), "cameras", len(data.get("cameras", [])),
      "skins", len(data.get("skins", [])))
print("node_names", [n.get("name") for n in data.get("nodes", [])])
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
print("extensionsUsed", data.get("extensionsUsed", []), "extensionsRequired", data.get("extensionsRequired", []))
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print("  material", mat.get("name"),
          "| baseColorFactor", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
          "| metallicFactor", round(pbr.get("metallicFactor", 1.0), 3),
          "| roughnessFactor", round(pbr.get("roughnessFactor", 1.0), 3),
          "| doubleSided", mat.get("doubleSided", False), "| extensions", mat.get("extensions"))
for node in data.get("nodes", []):
    print("  node", node.get("name"), "| mesh", node.get("mesh"), "| translation", node.get("translation"),
          "| rotation", node.get("rotation"), "| scale", node.get("scale"))
