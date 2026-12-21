"""Export bouncing-ball to a viewer-friendly animated GLB and read it back.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The .blend is opened read-only and never saved.

glTF has no Bezier F-curves, so the exporter samples the hand-keyed ball on
every frame 1..120 at 24 fps into LINEAR glTF animation channels.  The saved
scene.blend keeps the real Bezier handles.  Only the `BouncingBall_Export`
collection (ball, track, brass inlays, gauge) is exported; the studio sweep,
lights and cameras stay in Blender.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys

import bpy

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import animation_spec as spec  # noqa: E402

CLIP_NAME = "BouncingBall_120f"
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")
report_path = os.path.join(ROOT, "assets", "glb_report.json")

scene = bpy.context.scene
collection = bpy.data.collections.get("BouncingBall_Export")
if collection is None:
    raise SystemExit("BouncingBall_Export collection is missing")
export_objects = list(collection.all_objects)
ball = bpy.data.objects.get("Ball")
if ball is None or ball not in export_objects:
    raise SystemExit("Ball is missing from BouncingBall_Export")

# Procedural bump nodes cannot travel in glTF.  Unlink only the Normal inputs in
# this in-memory session so the exported PBR materials carry clean factors;
# nothing is written back to scene.blend.
for mat in bpy.data.materials:
    if mat.use_nodes and mat.node_tree:
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            for link in list(mat.node_tree.links):
                if link.to_node == bsdf and link.to_socket.name == "Normal":
                    mat.node_tree.links.remove(link)

scene.frame_set(spec.FRAME_START)
for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
for obj in export_objects:
    obj.hide_render = False
    obj.select_set(True)
    obj.hide_set(False)
bpy.context.view_layer.objects.active = ball

f0, f1 = scene.frame_start, scene.frame_end
fps = scene.render.fps / scene.render.fps_base
nframes = f1 - f0 + 1
print("EXPORT_SET", [o.name for o in export_objects], "frames", f0, f1, "fps", fps)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_nla_strips_merged_animation_name=CLIP_NAME,
    export_frame_range=True,
    export_frame_step=1,
    export_force_sampling=True,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_object=True,
    export_anim_single_armature=True,
    export_anim_scene_split_object=False,
    export_anim_slide_to_zero=True,
    export_bake_animation=False,
    export_current_frame=False,
    export_extras=True,
    export_cameras=False,
    export_lights=False,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))

# ----------------------------------------------------------------------------- binary glTF reader
COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    if magic != b"glTF" or version != 2 or json_type != 0x4E4F534A:
        raise ValueError("not a glTF 2.0 binary")
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
    if bin_type != 0x004E4942:
        raise ValueError("missing BIN chunk")
    return blob, doc, magic, version, length, 20 + json_len + 8, bin_len


def accessor_values(doc, blob, bin_start, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMPONENTS[acc["componentType"]]
    ncomp = NCOMP[acc["type"]]
    count = acc["count"]
    stride = view.get("byteStride", size * ncomp)
    base = bin_start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(count):
        vals = struct.unpack_from("<" + fmt * ncomp, blob, base + i * stride)
        out.append(vals[0] if ncomp == 1 else vals)
    return out


blob, doc, magic, version, length, bin_start, bin_len = read_glb(out_path)
nodes = doc.get("nodes", [])
node_names = [n.get("name") for n in nodes]
node_index = {n.get("name"): i for i, n in enumerate(nodes)}

# ----------------------------------------------------------------------------- static census
triangles = 0
vertices = 0
primitives = 0
mesh_rows = []
for mesh in doc.get("meshes", []):
    mtris = 0
    mverts = 0
    prim_mats = []
    for prim in mesh["primitives"]:
        primitives += 1
        idx_count = doc["accessors"][prim["indices"]]["count"] if "indices" in prim else doc["accessors"][prim["attributes"]["POSITION"]]["count"]
        mtris += idx_count // 3
        mverts += doc["accessors"][prim["attributes"]["POSITION"]]["count"]
        mat_index = prim.get("material")
        prim_mats.append(doc["materials"][mat_index].get("name") if mat_index is not None else None)
    triangles += mtris
    vertices += mverts
    mesh_rows.append({"name": mesh.get("name"), "primitives": len(mesh["primitives"]), "triangles": mtris, "vertices": mverts, "materials": prim_mats})

# Mesh-local bounds in glTF coordinates (Y-up).
positions = []
for mesh in doc.get("meshes", []):
    for prim in mesh["primitives"]:
        positions.extend(accessor_values(doc, blob, bin_start, prim["attributes"]["POSITION"]))
mesh_min = [round(min(p[i] for p in positions), 6) for i in range(3)]
mesh_max = [round(max(p[i] for p in positions), 6) for i in range(3)]

# ----------------------------------------------------------------------------- animation census
animations = doc.get("animations", [])
anim_rows = []
ball_translation = None
ball_scale = None
ball_rotation = None
ball_times = None
for anim in animations:
    channels = anim["channels"]
    paths = {}
    key_counts = set()
    interps = set()
    time_min, time_max = float("inf"), float("-inf")
    target_rows = []
    for channel in channels:
        target = channel["target"]
        sampler = anim["samplers"][channel["sampler"]]
        times = accessor_values(doc, blob, bin_start, sampler["input"])
        key_counts.add(len(times))
        interps.add(sampler.get("interpolation", "LINEAR"))
        time_min = min(time_min, min(times))
        time_max = max(time_max, max(times))
        node_name = node_names[target["node"]]
        path = target["path"]
        paths[path] = paths.get(path, 0) + 1
        target_rows.append({"node": node_name, "path": path, "keys": len(times), "interpolation": sampler.get("interpolation", "LINEAR")})
        if node_name == "Ball":
            values = accessor_values(doc, blob, bin_start, sampler["output"])
            if path == "translation":
                ball_translation = values
                ball_times = times
            elif path == "scale":
                ball_scale = values
            elif path == "rotation":
                ball_rotation = values
    anim_rows.append(
        {
            "name": anim.get("name"),
            "channels": len(channels),
            "channel_paths": paths,
            "samplers": len(anim["samplers"]),
            "keys_per_channel": sorted(key_counts),
            "interpolation": sorted(interps),
            "time_start_s": round(time_min, 6),
            "time_end_s": round(time_max, 6),
            "duration_s": round(time_max - time_min, 6),
            "targets": target_rows,
        }
    )

if ball_translation is None or ball_scale is None or ball_times is None:
    raise SystemExit("Ball translation/scale animation channel missing from GLB")
rotation_identity = True
if ball_rotation is not None:
    for q in ball_rotation:
        if max(abs(q[0]), abs(q[1]), abs(q[2]), abs(q[3] - 1.0)) > 1e-5:
            rotation_identity = False
            break

# glTF is Y-up: Blender (x, y, z) -> glTF (x, z, y_depth=-y).  With no rotation,
# up = glTF Y, so bottom elevation = translation_y - 0.15 * scale_y.
frame_rows = []
for i, t in enumerate(ball_times):
    tx, ty, tz = ball_translation[i]
    sx, sy, sz = ball_scale[i]
    bottom = ty - spec.RADIUS * sy
    frame_rows.append(
        {
            "index": i,
            "frame": spec.FRAME_START + i,
            "time_s": round(t, 6),
            "translation": [float(tx), float(ty), float(tz)],
            "scale": [float(sx), float(sy), float(sz)],
            "bottom_height_m": float(bottom),
            "volume_product": float(sx * sy * sz),
        }
    )

# Events detected from the exported arrays.
glb_contacts = []
for i in range(1, len(frame_rows)):
    cur = frame_rows[i]
    prev = frame_rows[i - 1]
    if cur["bottom_height_m"] <= 1e-4 and prev["bottom_height_m"] > 1e-3:
        glb_contacts.append(cur)
glb_apexes = [{"label": "A0", "frame": frame_rows[0]["frame"], "height_m": frame_rows[0]["bottom_height_m"], "x_m": frame_rows[0]["translation"][0]}]
# Five rebound apexes live between rebounding contacts C1..C5; the sixth ground
# touch C6 is the final landing and has no following apex.
for ci in range(1, len(glb_contacts)):
    start_idx = glb_contacts[ci - 1]["index"]
    end_idx = glb_contacts[ci]["index"]
    best = max(frame_rows[start_idx:end_idx + 1], key=lambda r: r["bottom_height_m"])
    glb_apexes.append(
        {
            "label": f"A{ci}",
            "frame": best["frame"],
            "height_m": best["bottom_height_m"],
            "x_m": best["translation"][0],
            "ratio_to_previous": best["bottom_height_m"] / glb_apexes[-1]["height_m"],
        }
    )

# Compare against our authored values in export-time validation.
problems = []
if len(animations) != 1 or anim_rows[0]["name"] != CLIP_NAME:
    problems.append(f"expected one clip {CLIP_NAME}, got {[a.get('name') for a in animations]}")
if anim_rows[0]["channels"] != 3 or anim_rows[0]["channel_paths"] != {"translation": 1, "rotation": 1, "scale": 1}:
    problems.append(f"expected translation/rotation/scale channels, got {anim_rows[0]['channel_paths']}")
if not rotation_identity:
    problems.append("rotation channel is not constant identity")
if anim_rows[0]["keys_per_channel"] != [nframes]:
    problems.append(f"expected {nframes} keys per channel, got {anim_rows[0]['keys_per_channel']}")
if anim_rows[0]["interpolation"] != ["LINEAR"]:
    problems.append(f"unexpected interpolation {anim_rows[0]['interpolation']}")
if abs(anim_rows[0]["duration_s"] - (nframes - 1) / fps) > 1e-4:
    problems.append(f"duration {anim_rows[0]['duration_s']} != {(nframes - 1) / fps:.6f}")
if abs(frame_rows[0]["translation"][0] - spec.X_START) > 1e-4 or abs(frame_rows[-1]["translation"][0] - spec.X_END) > 1e-4:
    problems.append("X travel endpoints do not match -2.000 -> +2.000")
if len(glb_contacts) != len(spec.CONTACTS) or len(glb_apexes) != len(spec.APEXES):
    problems.append(f"contact/apex count {len(glb_contacts)}/{len(glb_apexes)}")
for expected, row in zip(spec.CONTACTS, glb_contacts):
    if row["frame"] != expected["frame"]:
        problems.append(f"contact frame {row['frame']} != {expected['frame']}")
    if abs(row["bottom_height_m"]) > 1e-4:
        problems.append(f"contact {row['frame']} bottom {row['bottom_height_m']:.6f}")
    if abs(row["volume_product"] - 1.0) > 0.02:
        problems.append(f"contact {row['frame']} product {row['volume_product']:.6f}")
for expected, row in zip(spec.APEXES, glb_apexes):
    if row["frame"] != expected["frame"]:
        problems.append(f"apex frame {row['frame']} != {expected['frame']}")
    if abs(row["height_m"] - expected["height_m"]) > 2e-4:
        problems.append(f"apex {row['label']} height {row['height_m']:.6f} != {expected['height_m']:.6f}")
if abs(frame_rows[-1]["bottom_height_m"]) > 1e-4:
    problems.append(f"final bottom {frame_rows[-1]['bottom_height_m']:.6f} not on the ground")

if problems:
    for p in problems:
        print("GLB_PROBLEM:", p)
    raise SystemExit("GLB verification failed")

glb_report = {
    "file": "model.glb",
    "bytes": len(blob),
    "megabytes": round(len(blob) / (1024 * 1024), 3),
    "magic": magic.decode("ascii"),
    "version": version,
    "declared_bytes": length,
    "generator": doc.get("asset", {}).get("generator"),
    "extensions_used": doc.get("extensionsUsed", []),
    "extensions_required": doc.get("extensionsRequired", []),
    "scenes": len(doc.get("scenes", [])),
    "scene_roots": [node_names[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]],
    "nodes": len(nodes),
    "node_names": node_names,
    "meshes": len(doc.get("meshes", [])),
    "mesh_rows": mesh_rows,
    "primitives": primitives,
    "triangles": triangles,
    "vertices_exported": vertices,
    "materials": len(doc.get("materials", [])),
    "material_names": [m.get("name") for m in doc.get("materials", [])],
    "images": len(doc.get("images", [])),
    "textures": len(doc.get("textures", [])),
    "cameras": len(doc.get("cameras", [])),
    "skins": len(doc.get("skins", [])),
    "lights": len(doc.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])),
    "animations": anim_rows,
    "mesh_local_bounds_gltf_m": {"min": mesh_min, "max": mesh_max},
    "ball_animation": {
        "channel_count": 3,
        "channel_paths": ["translation", "rotation", "scale"],
        "rotation_channel": "constant identity quaternion (0,0,0,1) on all keys; added by sampled TRS export",
        "rotation_identity": rotation_identity,
        "keys": len(frame_rows),
        "frames": [frame_rows[0]["frame"], frame_rows[-1]["frame"]],
        "time_s": [frame_rows[0]["time_s"], frame_rows[-1]["time_s"]],
        "duration_s": round(frame_rows[-1]["time_s"] - frame_rows[0]["time_s"], 6),
        "frame_step_s": round((frame_rows[-1]["time_s"] - frame_rows[0]["time_s"]) / (len(frame_rows) - 1), 8),
        "interpolation": "LINEAR",
        "x_start_m": round(frame_rows[0]["translation"][0], 6),
        "x_end_m": round(frame_rows[-1]["translation"][0], 6),
        "x_travel_m": round(frame_rows[-1]["translation"][0] - frame_rows[0]["translation"][0], 6),
        "start_height_m": round(frame_rows[0]["bottom_height_m"], 8),
        "final_height_m": round(frame_rows[-1]["bottom_height_m"], 8),
        "gltf_axis_note": "translation=[x, up(Y), -y]; bottom height = translation[1] - 0.15 * scale[1]",
    },
    "sampled_apexes": [
        {"label": a["label"], "frame": a["frame"], "height_m": round(a["height_m"], 8), "x_m": round(a["x_m"], 6), "ratio_to_previous": None if a["label"] == "A0" else round(a["ratio_to_previous"], 8)}
        for a in glb_apexes
    ],
    "sampled_contacts": [
        {
            "label": spec.CONTACTS[i]["label"],
            "frame": c["frame"],
            "height_m": round(c["bottom_height_m"], 8),
            "origin_up_m": round(c["translation"][1], 8),
            "x_m": round(c["translation"][0], 6),
            "scale": [round(v, 7) for v in c["scale"]],
            "volume_product": round(c["volume_product"], 7),
        }
        for i, c in enumerate(glb_contacts)
    ],
    "verification": {
        "status": "pass",
        "clip_name": anim_rows[0]["name"],
        "channels": anim_rows[0]["channels"],
        "keys_per_channel": anim_rows[0]["keys_per_channel"],
        "problems": [],
    },
}

os.makedirs(os.path.dirname(report_path), exist_ok=True)
with open(report_path, "w", encoding="utf-8") as handle:
    json.dump(glb_report, handle, indent=2)
    handle.write("\n")

print("GLB", glb_report["magic"], "v", glb_report["version"], "bytes", glb_report["bytes"], "(", glb_report["megabytes"], "MB )")
print("nodes", glb_report["nodes"], "meshes", glb_report["meshes"], "primitives", glb_report["primitives"], "triangles", glb_report["triangles"], "materials", glb_report["material_names"])
print("scene_roots", glb_report["scene_roots"])
for anim in anim_rows:
    print("animation", {k: anim[k] for k in ("name", "channels", "channel_paths", "keys_per_channel", "interpolation", "time_start_s", "time_end_s", "duration_s")})
    print("  targets", anim["targets"])
print("sampled apexes", glb_report["sampled_apexes"])
print("sampled contacts", glb_report["sampled_contacts"])
print("GLB_REPORT", report_path)
