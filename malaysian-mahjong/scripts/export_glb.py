"""Headless export of the Mahjong collection tree to the canonical model.glb.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `Mahjong` tree (Table, Tiles_FaceUp, Tiles_FaceDown, Chips, Dice) is
exported; the Studio backdrop, lights and cameras stay in Blender. Images are
already compact JPEG/PNG files in assets/tex, so the exporter embeds them as-is.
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

mahjong = bpy.data.collections.get("Mahjong")
if mahjong is None:
    raise SystemExit("Mahjong collection is missing")

keep_objects = [obj for obj in mahjong.all_objects if obj.type == "MESH"]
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
)

# World-space bounds and triangle counts of the evaluated export meshes.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
unique_meshes = {}
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    unique_meshes.setdefault(obj.data.name, (0, tris))
    unique_meshes[obj.data.name] = (unique_meshes[obj.data.name][0] + 1, tris)
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("INSTANCED_MESHES", len(unique_meshes), "UNIQUE_TRIANGLES", sum(t for _, t in unique_meshes.values()))
print("SCENE_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_MM", [round(v * 1000, 2) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, _ = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_base = 20 + json_len + 8

nodes = doc.get("nodes", [])
meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
images = doc.get("images", [])
views = doc.get("bufferViews", [])
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print("nodes", len(nodes), "meshes", len(meshes), "materials", len(materials),
      "images", len(images), "animations", len(doc.get("animations", [])),
      "cameras", len(doc.get("cameras", [])))
print("extensionsUsed", doc.get("extensionsUsed", []))

image_bytes = 0
for img in images:
    view = views[img["bufferView"]]
    image_bytes += view["byteLength"]
    print("  image", img.get("name"), img.get("mimeType"), view["byteLength"])
print("IMAGE_BYTES", image_bytes, "GEOMETRY_JSON_BYTES", length - 28 - json_len - image_bytes)

glb_tris = 0
for mesh in meshes:
    for prim in mesh.get("primitives", []):
        glb_tris += doc["accessors"][prim["indices"]]["count"] // 3
print("GLB_MESH_TRIANGLES (unique meshes)", glb_tris)
print("tile_nodes", len([n for n in nodes if n.get("name", "").startswith("Tile_")]),
      "chip_nodes", len([n for n in nodes if n.get("name", "").startswith("Chip_")]),
      "die_nodes", len([n for n in nodes if n.get("name", "").startswith("Die_")]),
      "table_nodes", len([n for n in nodes if n.get("name", "").startswith("Table_")]))
for mat in materials:
    pbr = mat.get("pbrMetallicRoughness", {})
    print("  material", mat.get("name"),
          "baseColor", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
          "metallic", round(pbr.get("metallicFactor", 1.0), 3),
          "roughness", round(pbr.get("roughnessFactor", 1.0), 3),
          "tex", [k for k in ("baseColorTexture", "metallicRoughnessTexture") if k in pbr],
          "normal", "normalTexture" in mat,
          "ext", [k for k in mat.get("extensions", {})])
