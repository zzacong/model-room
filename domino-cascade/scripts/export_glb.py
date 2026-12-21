"""Export Serpentine to a viewer-friendly animated GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `DominoCascade` collection is exported (40 dominoes, the collision
board, graphite plinth and brass inlay); the studio sweep, lights and cameras
stay in Blender.

The rigid-body bake lives in Blender's point cache, which glTF cannot carry.
This script samples every domino's world transform from the baked cache on
frames 1-240, removes the rigid-body world in memory, keys the sampled
location + quaternion on every frame and exports all 40 actions as a single
clip `DominoCascade_240f` (24 fps, slid to start at t = 0). The .blend keeps
its un-keyed rigid bodies and baked cache intact.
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

CLIP_NAME = "DominoCascade_240f"
scene = bpy.context.scene
view_layer = bpy.context.view_layer
rbw = scene.rigidbody_world
if rbw is None or rbw.point_cache is None or not rbw.point_cache.is_baked:
    raise SystemExit("Rigid Body World bake is missing; run the build first")

cascade = bpy.data.collections.get("DominoCascade")
if cascade is None:
    raise SystemExit("DominoCascade collection is missing")
dominoes = [bpy.data.objects.get(f"Domino_{i:02d}") for i in range(1, 41)]
static_names = ["Board_Collision", "Board_Plinth", "Board_Inlay"]
for required in dominoes + [bpy.data.objects.get(n) for n in static_names]:
    if required is None or required not in list(cascade.all_objects):
        raise SystemExit(f"{required} is missing from DominoCascade")
export_objects = [bpy.data.objects[n] for n in static_names] + dominoes

f0, f1 = scene.frame_start, scene.frame_end
fps = scene.render.fps / scene.render.fps_base
nframes = f1 - f0 + 1

# 1. Sample the baked rigid-body transforms frame by frame.
samples = {obj.name: [] for obj in dominoes}
for f in range(f0, f1 + 1):
    scene.frame_set(f)
    for obj in dominoes:
        loc, quat, _scale = obj.matrix_world.decompose()
        quat.normalize()
        prev = samples[obj.name][-1][1] if samples[obj.name] else None
        if prev is not None and quat.dot(prev) < 0.0:
            quat.negate()
        samples[obj.name].append((loc.copy(), quat.copy()))

# 2. Remove the rigid-body world in memory so the keys drive the objects.
rbw.enabled = False
bpy.ops.rigidbody.world_remove()

# 3. Key sampled location + quaternion on every frame.
for obj in dominoes:
    obj.animation_data_clear()
    obj.rotation_mode = "QUATERNION"
    for i, (loc, quat) in enumerate(samples[obj.name]):
        f = f0 + i
        obj.location = loc
        obj.rotation_quaternion = quat
        obj.keyframe_insert(data_path="location", frame=f)
        obj.keyframe_insert(data_path="rotation_quaternion", frame=f)
    obj.animation_data.action.name = f"{obj.name}_Action"

# 4. Select only the Cascade set and export.
for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in export_objects:
    obj.select_set(True)
view_layer.objects.active = dominoes[0]
scene.frame_set(f0)

# Triangle / bounds census of the exported meshes at frame 1.
view_layer.update()
total_triangles = 0
total_vertices = 0
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
for obj in export_objects:
    if obj.type != "MESH":
        continue
    mesh = obj.data
    mesh.calc_loop_triangles()
    total_triangles += len(mesh.loop_triangles)
    total_vertices += len(mesh.vertices)
    for v in mesh.vertices:
        p = obj.matrix_world @ v.co
        mins = Vector(map(min, mins, p))
        maxs = Vector(map(max, maxs, p))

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

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(export_objects), "TRIANGLES", total_triangles, "VERTICES", total_vertices)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])

# ----------------------------------------------------------------------------- GLB readback
with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_offset = 20 + json_len + 8
nodes = doc["nodes"]
name_of = {i: n.get("name") for i, n in enumerate(nodes)}


def read_accessor(index):
    accessor = doc["accessors"][index]
    view = doc["bufferViews"][accessor["bufferView"]]
    offset = bin_offset + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    comps = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[accessor["type"]]
    count = accessor["count"]
    values = struct.unpack_from("<" + "f" * (count * comps), blob, offset)
    return [values[i * comps:(i + 1) * comps] for i in range(count)]


glb_triangles = 0
for mesh in doc.get("meshes", []):
    for prim in mesh["primitives"]:
        glb_triangles += doc["accessors"][prim["indices"]]["count"] // 3

animations = doc.get("animations", [])
glb_report = {
    "file": "model.glb",
    "bytes": len(blob),
    "magic": magic.decode("ascii"),
    "version": version,
    "declared_bytes": length,
    "generator": doc.get("asset", {}).get("generator"),
    "nodes": len(nodes),
    "meshes": len(doc.get("meshes", [])),
    "materials": len(doc.get("materials", [])),
    "material_names": [m.get("name") for m in doc.get("materials", [])],
    "images": len(doc.get("images", [])),
    "textures": len(doc.get("textures", [])),
    "triangles": glb_triangles,
    "vertices": total_vertices,
    "cameras": len(doc.get("cameras", [])),
    "skins": len(doc.get("skins", [])),
    "extensions_used": doc.get("extensionsUsed", []),
    "extensions_required": doc.get("extensionsRequired", []),
    "scene_roots": [name_of[i] for i in doc["scenes"][0]["nodes"]],
    "animations": [],
    "blender_bounds_min_m": [round(v, 5) for v in mins],
    "blender_bounds_max_m": [round(v, 5) for v in maxs],
}
print("GLB", magic.decode("ascii"), "v", version, "bytes", len(blob), "declared", length)
print("meshes", glb_report["meshes"], "nodes", glb_report["nodes"], "materials", glb_report["material_names"])
print("triangles", glb_triangles, "vertices", total_vertices, "images", glb_report["images"],
      "cameras", glb_report["cameras"], "skins", glb_report["skins"])
print("extensionsUsed", glb_report["extensions_used"])
print("scene_roots", len(glb_report["scene_roots"]), "including",
      [n for n in glb_report["scene_roots"] if n.startswith("Board_") or n == "Domino_01"])

for anim in animations:
    channels = anim["channels"]
    time_min, time_max, key_counts = float("inf"), float("-inf"), set()
    paths = {}
    for channel in channels:
        target = channel["target"]
        sampler = anim["samplers"][channel["sampler"]]
        times = [t[0] for t in read_accessor(sampler["input"])]
        time_min = min(time_min, times[0])
        time_max = max(time_max, times[-1])
        key_counts.add(len(times))
        paths[target["path"]] = paths.get(target["path"], 0) + 1
    entry = {
        "name": anim.get("name"),
        "channels": len(channels),
        "channel_paths": paths,
        "samplers": len(anim["samplers"]),
        "keys_per_channel": sorted(key_counts),
        "time_start_s": round(time_min, 6),
        "time_end_s": round(time_max, 6),
        "duration_s": round(time_max - time_min, 6),
        "interpolation": sorted({s.get("interpolation", "LINEAR") for s in anim["samplers"]}),
    }
    glb_report["animations"].append(entry)
    print("animation", entry)
    animated_nodes = sorted({name_of[c["target"]["node"]] for c in channels})
    domino_targets = [n for n in animated_nodes if n.startswith("Domino_")]
    print("  animated nodes", len(animated_nodes), "dominoes", len(domino_targets))

with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as handle:
    json.dump(glb_report, handle, indent=2)
    handle.write("\n")
print("GLB_REPORT", os.path.join(ROOT, "assets", "glb_report.json"))
