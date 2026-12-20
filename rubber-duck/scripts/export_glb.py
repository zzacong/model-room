"""Headless export of the DuckSetup collection to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Live Subdivision Surface modifiers are evaluated by the exporter
(export_apply=True). The water material exports its transmission, IOR and
volume absorption as KHR_materials_transmission / _ior / _volume.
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

coll = bpy.data.collections.get("DuckSetup")
if coll is None:
    raise SystemExit("DuckSetup collection is missing")

keep_objects = [obj for obj in coll.all_objects if obj.type == "MESH"]
if not keep_objects:
    raise SystemExit("DuckSetup has no mesh objects")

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

# World-space bounds of the modifier-evaluated meshes, to check real-world scale.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
duck_mins = Vector((float("inf"),) * 3)
duck_maxs = Vector((float("-inf"),) * 3)
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    total_triangles += len(mesh.loop_triangles)
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
        if obj.name.startswith("Duck_"):
            duck_mins = Vector(map(min, duck_mins, point))
            duck_maxs = Vector(map(max, duck_maxs, point))
    evaluated.to_mesh_clear()
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("EXPORTED_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 4) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 4) for v in maxs])
print("SIZE_XYZ_CM", [round(v * 100, 2) for v in (maxs - mins)])
duck_height = duck_maxs.z - duck_mins.z
print(
    "DUCK_LENGTH_CM",
    round((duck_maxs.y - duck_mins.y) * 100, 2),
    "HEIGHT_CM",
    round(duck_height * 100, 2),
    "SUBMERGED_FRACTION",
    round(-duck_mins.z / duck_height, 4),
)

# glTF has no volume-absorption export for this Principled setup, so attach the
# KHR_materials_volume parameters the browser needs for real refraction and
# depth tint (3.5 cm water thickness, gentle aqua attenuation).
def patch_water_volume(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, total = struct.unpack_from("<4sII", blob, 0)
    offset = 12
    chunks = []
    while offset < total:
        chunk_len, chunk_type = struct.unpack_from("<II", blob, offset)
        offset += 8
        chunks.append([chunk_type, blob[offset:offset + chunk_len]])
        offset += chunk_len
    doc = None
    for chunk in chunks:
        if chunk[0] == 0x4E4F534A:  # JSON
            doc = json.loads(chunk[1].decode("utf-8"))
            break
    if doc is None:
        raise SystemExit("GLB has no JSON chunk")
    extensions_used = doc.setdefault("extensionsUsed", [])
    for name in ("KHR_materials_transmission", "KHR_materials_volume", "KHR_materials_ior"):
        if name not in extensions_used:
            extensions_used.append(name)
    for material in doc.get("materials", []):
        if material.get("name") != "Water_Clear":
            continue
        extensions = material.setdefault("extensions", {})
        extensions["KHR_materials_volume"] = {
            "thicknessFactor": 0.035,
            "attenuationDistance": 0.10,
            "attenuationColor": [0.45, 0.84, 0.92],
        }
    encoded = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    encoded += b" " * ((4 - len(encoded) % 4) % 4)
    for chunk in chunks:
        if chunk[0] == 0x4E4F534A:
            chunk[1] = encoded
            break
    total = 12 + sum(8 + len(payload) for _, payload in chunks)
    out = bytearray(struct.pack("<4sII", magic, version, total))
    for chunk_type, payload in chunks:
        out += struct.pack("<II", len(payload), chunk_type) + payload
    with open(path, "wb") as handle:
        handle.write(out)


patch_water_volume(out_path)

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print("extensionsUsed", data.get("extensionsUsed"))
print(
    "meshes",
    len(data.get("meshes", [])),
    "nodes",
    [node.get("name") for node in data.get("nodes", [])],
    "materials",
    [mat.get("name") for mat in data.get("materials", [])],
    "images",
    len(data.get("images", [])),
    "animations",
    len(data.get("animations", [])),
)
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material",
        mat.get("name"),
        "baseColor",
        [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "roughness",
        round(pbr.get("roughnessFactor", 1.0), 3),
        "metallic",
        pbr.get("metallicFactor", 1.0),
        "extensions",
        mat.get("extensions"),
    )
