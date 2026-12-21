"""Headless export of the PickPlaceCell tree to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `PickPlaceCell` collection is exported (robot, rig, gripper, target
empty, cube, pedestal, floor slab and markings); the studio sweep, lights and
cameras stay in Blender.

The scene's keyed objects (Target_Gripper, Gripper_FingerL/R, Work_Cube) and
the IK-baked bone keys of Robot_Rig are merged into a single 120-frame clip
named `PickAndPlace_120f` (24 fps, slid to start at t = 0) using
ACTIVE_ACTIONS export mode. glTF has no IK constraints, so the exporter reads
the baked FK keys on the four joints.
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

CLIP_NAME = "PickAndPlace_120f"
scene = bpy.context.scene
view_layer = bpy.context.view_layer

cell = bpy.data.collections.get("PickPlaceCell")
if cell is None:
    raise SystemExit("PickPlaceCell collection is missing")
keep_objects = list(cell.all_objects)
for required in ("Robot_Rig", "Target_Gripper", "Work_Cube", "Work_Pedestal", "Cell_Floor"):
    if bpy.data.objects.get(required) not in keep_objects:
        raise SystemExit(f"{required} is missing from PickPlaceCell")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Robot_Rig"]
scene.frame_set(scene.frame_start)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_anim_scene_split_object=False,
    export_nla_strips_merged_animation_name=CLIP_NAME,
    export_frame_range=True,
    export_frame_step=1,
    export_force_sampling=True,
    export_optimize_animation_size=False,
    export_anim_single_armature=True,
    export_anim_slide_to_zero=True,
    export_bake_animation=False,
    export_current_frame=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_skins=False,
    export_morph=False,
)

# World-space bounds and triangle counts of the evaluated meshes at frame 1.
scene.frame_set(scene.frame_start)
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
per_object = {}
for obj in keep_objects:
    if obj.type != "MESH":
        continue
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    per_object[obj.name] = tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("EXPORTED_TRIANGLES", total_triangles, per_object)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 5) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_offset = 20 + json_len + 8
nodes = doc["nodes"]
name_of = {i: n.get("name") for i, n in enumerate(nodes)}

print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "meshes", len(doc.get("meshes", [])),
    "nodes", len(nodes),
    "skins", len(doc.get("skins", [])),
    "materials", [mat.get("name") for mat in doc.get("materials", [])],
    "images", len(doc.get("images", [])),
    "animations", [(a.get("name"), len(a["channels"])) for a in doc.get("animations", [])],
    "cameras", len(doc.get("cameras", [])),
)
print("extensionsUsed", doc.get("extensionsUsed", []))
print("scene_roots", [name_of[i] for i in doc["scenes"][0]["nodes"]])

parent = {}
for i, n in enumerate(nodes):
    for c in n.get("children", []):
        parent[c] = i
for n_name in ("Robot_Rig", "Base", "Shoulder", "Elbow", "Wrist", "Robot_BaseTurret", "Robot_LinkUpper",
               "Robot_LinkForearm", "Robot_GripperBody", "Gripper_FingerL", "Gripper_FingerR", "Work_Cube",
               "Work_Pedestal", "Robot_BaseMount", "Cell_Floor", "Target_Gripper"):
    idx = next((i for i, n in enumerate(nodes) if n.get("name") == n_name), None)
    if idx is None:
        print("  MISSING NODE", n_name)
        continue
    n = nodes[idx]
    print("  node", n_name, "mesh", n.get("mesh"), "parent", name_of.get(parent.get(idx)),
          "children", [name_of[c] for c in n.get("children", [])],
          "translation", [round(v, 4) for v in n.get("translation", [0.0, 0.0, 0.0])])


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
        extra = ""
        if target["path"] == "rotation":
            q0 = values[0]
            ang = math.degrees(2.0 * math.acos(max(-1.0, min(1.0, abs(q0[3])))))
            extra = f" first_angle_deg={ang:.2f}"
        print("  target", name_of[target["node"]], target["path"],
              "interp", sampler.get("interpolation", "LINEAR"),
              "keys", len(times), "t", round(times[0], 5), "->", round(times[-1], 5), extra)

for mat in doc.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print("  material", mat.get("name"),
          "base", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
          "metallic", round(pbr.get("metallicFactor", 1.0), 3),
          "roughness", round(pbr.get("roughnessFactor", 1.0), 3),
          "emissive", mat.get("emissiveFactor"),
          "extensions", list(mat.get("extensions", {}).keys()))
