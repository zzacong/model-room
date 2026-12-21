"""Headless export of the Barrel collection to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only `GameBarrel` (collection `Barrel`) is exported; the Studio sweep, lights
and cameras stay in Blender. The single baked material exports with its
1024 x 1024 base colour, ORM (occlusion / roughness / metallic) and tangent
normal maps embedded as PNG, plus tangents for the baked normal map.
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

barrel_coll = bpy.data.collections.get("Barrel")
if barrel_coll is None:
    raise SystemExit("Barrel collection is missing")
keep_objects = [obj for obj in barrel_coll.all_objects if obj.type == "MESH"]
if [obj.name for obj in keep_objects] != ["GameBarrel"]:
    raise SystemExit(f"expected the single GameBarrel mesh, found {[o.name for o in keep_objects]}")
barrel = keep_objects[0]
mesh = barrel.data
if len(mesh.materials) != 1:
    raise SystemExit(f"GameBarrel must carry the single baked material, has {len(mesh.materials)}")
for required in ("barrel_basecolor.png", "barrel_normal.png", "barrel_orm.png"):
    if not any(img.name == required for img in bpy.data.images):
        raise SystemExit(f"missing baked texture {required}; run scripts/bake_textures.py first")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
barrel.select_set(True)
view_layer.objects.active = barrel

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
    export_texcoords=True,
    export_normals=True,
    export_tangents=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_attributes=False,
    export_vertex_color="NONE",
)

# World-space bounds and triangle counts of the evaluated export mesh.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
evaluated = barrel.evaluated_get(depsgraph)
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
print("BLENDER_TRIANGLES", blender_triangles)
print("BLENDER_BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BLENDER_BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("BLENDER_SIZE_XYZ_M", [round(v, 4) for v in (maxs - mins)])

# ----------------------------------------------------------------------------- read back the GLB
with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
    bin_len, bin_type = struct.unpack("<II", handle.read(8))
    binary = handle.read(bin_len)

meshes = data.get("meshes", [])
prim_tris = 0
prim_verts = 0
attrs = set()
gmin = [float("inf")] * 3
gmax = [float("-inf")] * 3
for mesh_def in meshes:
    for prim in mesh_def.get("primitives", []):
        attrs.update(prim.get("attributes", {}).keys())
        if "indices" in prim:
            prim_tris += data["accessors"][prim["indices"]]["count"] // 3
        else:
            prim_tris += data["accessors"][prim["attributes"]["POSITION"]]["count"] // 3
        pos_acc = data["accessors"][prim["attributes"]["POSITION"]]
        prim_verts += pos_acc["count"]
        for i in range(3):
            gmin[i] = min(gmin[i], pos_acc["min"][i])
            gmax[i] = max(gmax[i], pos_acc["max"][i])

print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print("GLB_TRIANGLES", prim_tris, "| primitives", sum(len(m.get("primitives", [])) for m in meshes),
      "| vertices", prim_verts, "| attributes", sorted(attrs))
print("GLB_BOUNDS_MIN_XYZ_M", [round(v, 5) for v in gmin])
print("GLB_BOUNDS_MAX_XYZ_M", [round(v, 5) for v in gmax])
print("GLB_SIZE_XYZ_M_GltfYUp", [round(b - a, 4) for a, b in zip(gmin, gmax)])
print("meshes", len(meshes), "nodes", len(data.get("nodes", [])),
      "materials", [m.get("name") for m in data.get("materials", [])],
      "textures", len(data.get("textures", [])), "images", len(data.get("images", [])),
      "animations", len(data.get("animations", [])), "cameras", len(data.get("cameras", [])))
print("node_names", [n.get("name") for n in data.get("nodes", [])])
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
print("extensionsUsed", data.get("extensionsUsed", []), "extensionsRequired", data.get("extensionsRequired", []))

images = data.get("images", [])
for index, image in enumerate(images):
    bv = data["bufferViews"][image["bufferView"]]
    blob = binary[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
    width = height = None
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        width, height = struct.unpack(">II", blob[16:24])
    print("  image", index, image.get("name"), image.get("mimeType"), f"{width}x{height}",
          f"{len(blob) / 1024:.1f} KiB")

textures = data.get("textures", [])
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    def tex_info(slot):
        if not slot:
            return None
        tex_index = slot["index"]
        src = textures[tex_index].get("source")
        return {"texture": tex_index, "image": images[src].get("name") if src is not None else None}
    print("  material", mat.get("name"),
          "| baseColorFactor", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
          "| metallicFactor", round(pbr.get("metallicFactor", 1.0), 3),
          "| roughnessFactor", round(pbr.get("roughnessFactor", 1.0), 3),
          "| doubleSided", mat.get("doubleSided", False))
    print("    baseColorTexture", tex_info(pbr.get("baseColorTexture")),
          "| metallicRoughnessTexture", tex_info(pbr.get("metallicRoughnessTexture")))
    print("    normalTexture", tex_info(mat.get("normalTexture")),
          "| occlusionTexture", tex_info(mat.get("occlusionTexture")),
          "| extensions", mat.get("extensions"))
