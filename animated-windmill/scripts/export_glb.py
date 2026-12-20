"""Headless export of the WindmillSetup collection to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Live Bevel and Weighted Normal modifiers are evaluated by the exporter.
Textures travel packed inside the binary glTF; the studio cyclorama, lights
and cameras stay out. The Hub_Spin_Loop action is sampled from frame 1 to
frame 241 and slid to start at t = 0, so the clip is exactly 10.0 s long:
240 frames at 24 fps, one 360-degree turn every 4 s, closing on the opening
pose because the four sails are identical.
"""
import json
import math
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

coll = bpy.data.collections.get("WindmillSetup")
if coll is None:
    raise SystemExit("WindmillSetup collection is missing")

keep_objects = list(coll.all_objects)
if not any(obj.name == "Hub" for obj in keep_objects):
    raise SystemExit("Hub is missing from WindmillSetup")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Hub"]
scene.frame_set(scene.frame_start)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIONS",
    export_merge_animation="ACTION",
    export_frame_range=False,
    export_force_sampling=True,
    export_sampling_interpolation_fallback="LINEAR",
    export_optimize_animation_size=True,
    export_anim_slide_to_zero=True,
    export_bake_animation=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=True,
    export_materials="EXPORT",
    export_vertex_color="ACTIVE",
)

# World-space bounds of the modifier-evaluated meshes, to check real-world scale.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
for obj in keep_objects:
    if obj.type != "MESH":
        continue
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
print("SIZE_XYZ_M", [round(v, 3) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_offset = 20 + json_len + 8

print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "meshes", len(doc.get("meshes", [])),
    "nodes", len(doc.get("nodes", [])),
    "materials", [mat.get("name") for mat in doc.get("materials", [])],
    "images", len(doc.get("images", [])),
    "animations", len(doc.get("animations", [])),
    "extensionsUsed", doc.get("extensionsUsed", []),
)
nodes = doc["nodes"]
name_to_index = {node.get("name"): i for i, node in enumerate(nodes)}
print("scene_roots", [nodes[i].get("name") for i in doc["scenes"][0]["nodes"]])
for name in ("Hub", "Blade_1", "Blade_2", "Blade_3", "Blade_4"):
    idx = name_to_index.get(name)
    node = nodes[idx] if idx is not None else {}
    print("node", name, "parent", next((n.get("name") for n in nodes if idx in n.get("children", [])), None),
          "children", [nodes[c].get("name") for c in node.get("children", [])],
          "translation", [round(v, 4) for v in node.get("translation", [0, 0, 0])],
          "rotation", [round(v, 4) for v in node.get("rotation", [0, 0, 0, 1])])

color_primitives = 0
total_primitives = 0
for mesh in doc.get("meshes", []):
    for prim in mesh.get("primitives", []):
        total_primitives += 1
        if "COLOR_0" in prim.get("attributes", {}):
            color_primitives += 1
print("primitives", total_primitives, "with_COLOR_0", color_primitives)


def read_accessor(index):
    accessor = doc["accessors"][index]
    view = doc["bufferViews"][accessor["bufferView"]]
    offset = bin_offset + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    comps = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[accessor["type"]]
    count = accessor["count"]
    values = struct.unpack_from("<" + "f" * (count * comps), blob, offset)
    return [values[i * comps:(i + 1) * comps] for i in range(count)]


for anim in doc.get("animations", []):
    print("animation", anim.get("name"), "channels", len(anim["channels"]), "samplers", len(anim["samplers"]))
    for channel in anim["channels"]:
        target = channel["target"]
        sampler = anim["samplers"][channel["sampler"]]
        times = [t[0] for t in read_accessor(sampler["input"])]
        values = read_accessor(sampler["output"])
        print("  target", nodes[target["node"]].get("name"), target["path"],
              "interp", sampler.get("interpolation", "LINEAR"),
              "keys", len(times), "t", round(times[0], 5), "->", round(times[-1], 5),
              "step", round(times[1] - times[0], 5) if len(times) > 1 else None)
        # Relative rotation between the first and last key, in degrees.
        q0, q1 = values[0], values[-1]
        dot = abs(sum(a * b for a, b in zip(q0, q1)))
        print("  first_quat", [round(v, 5) for v in q0], "last_quat", [round(v, 5) for v in q1],
              "angle_between_deg", round(math.degrees(2.0 * math.acos(min(1.0, dot))), 3))
        # Total swept rotation between consecutive keys (shortest arc).
        swept = 0.0
        for a, b in zip(values, values[1:]):
            d = abs(sum(x * y for x, y in zip(a, b)))
            swept += math.degrees(2.0 * math.acos(min(1.0, d)))
        print("  swept_deg", round(swept, 2), "deg_per_second", round(swept / (times[-1] - times[0]), 2))
for mat in doc.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material", mat.get("name"),
        "baseTex", "baseColorTexture" in pbr,
        "MRtex", "metallicRoughnessTexture" in pbr,
        "normalTex", "normalTexture" in mat,
        "emissive", mat.get("emissiveFactor"),
        "extensions", list(mat.get("extensions", {}).keys()),
    )
