"""Headless export of the NodeForest object to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

The Geometry Nodes modifier is evaluated by the exporter (export_apply=True),
so the single NodeForest object becomes one mesh with one vertex-coloured
material and no textures. Studio, cameras, lights, guides and prototypes stay
out because only NodeForest is selected.
"""
import json
import os
import struct
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
forest = bpy.data.objects.get("NodeForest")
if forest is None:
    raise SystemExit("NodeForest object is missing")
if not any(m.type == "NODES" and m.show_render for m in forest.modifiers):
    raise SystemExit("Forest Generator Geometry Nodes modifier is missing")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
forest.select_set(True)
view_layer.objects.active = forest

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
    export_vertex_color="ACTIVE",
    export_all_vertex_colors=False,
    export_attributes=False,
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))

with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_offset = 20 + json_len + 8

nodes = doc.get("nodes", [])
meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print("nodes", [(n.get("name"), n.get("mesh")) for n in nodes])
print("meshes", len(meshes), "materials", [(m.get("name"), m.get("doubleSided")) for m in materials],
      "images", len(doc.get("images", [])), "textures", len(doc.get("textures", [])),
      "animations", len(doc.get("animations", [])), "cameras", len(doc.get("cameras", [])))
print("extensionsUsed", doc.get("extensionsUsed", []), "extensionsRequired", doc.get("extensionsRequired", []))

total_vertices = total_triangles = 0
mins = [float("inf")] * 3
maxs = [float("-inf")] * 3
attrs_seen = set()
for mesh in meshes:
    for prim in mesh.get("primitives", []):
        attrs = prim.get("attributes", {})
        attrs_seen.update(attrs.keys())
        pos_acc = doc["accessors"][attrs["POSITION"]]
        idx_acc = doc["accessors"][prim["indices"]]
        total_vertices += pos_acc["count"]
        total_triangles += idx_acc["count"] // 3
        for axis in range(3):
            mins[axis] = min(mins[axis], pos_acc["min"][axis])
            maxs[axis] = max(maxs[axis], pos_acc["max"][axis])
        print("  primitive mode", prim.get("mode", 4), "material", prim.get("material"),
              "verts", pos_acc["count"], "tris", idx_acc["count"] // 3,
              "attrs", sorted(attrs.keys()))
print("TOTAL vertices", total_vertices, "triangles", total_triangles)
print("ATTRIBUTES", sorted(attrs_seen))
print("GLTF_BOUNDS_MIN", [round(v, 4) for v in mins], "MAX", [round(v, 4) for v in maxs],
      "SIZE", [round(b - a, 3) for a, b in zip(mins, maxs)])
for mat in materials:
    pbr = mat.get("pbrMetallicRoughness", {})
    print("  material", mat.get("name"), "baseColorFactor", pbr.get("baseColorFactor"),
          "metallic", pbr.get("metallicFactor"), "roughness", pbr.get("roughnessFactor"),
          "textures", [k for k in ("baseColorTexture", "metallicRoughnessTexture") if k in pbr])


def read_accessor(index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    offset = bin_offset + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    comp = acc["componentType"]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[comp]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    stride = view.get("byteStride", struct.calcsize(fmt) * ncomp)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * ncomp, blob, offset + i * stride)
        if acc.get("normalized"):
            scale = {5121: 255.0, 5123: 65535.0}[comp]
            vals = tuple(v / scale for v in vals)
        out.append(vals)
    return out, acc


# Confirm vertex colours really carry the forest palette (not a flat white fallback).
for mesh in meshes:
    for prim in mesh.get("primitives", []):
        if "COLOR_0" in prim.get("attributes", {}):
            cols, acc = read_accessor(prim["attributes"]["COLOR_0"])
            n = len(cols)
            mean = [sum(c[k] for c in cols) / n for k in range(3)]
            rng = [(min(c[k] for c in cols), max(c[k] for c in cols)) for k in range(3)]
            uniq = len({tuple(round(v, 3) for v in c[:3]) for c in cols})
            print("COLOR_0", acc["type"], acc["componentType"], "normalized", acc.get("normalized"),
                  "count", n, "unique", uniq, "mean", [round(v, 3) for v in mean],
                  "range", [(round(a, 3), round(b, 3)) for a, b in rng])
