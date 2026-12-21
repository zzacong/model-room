"""Headless export of The Sunken Hoard's `SunkenHoard` collection to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Exports every object in `SunkenHoard` (seabed, wreck, chest, 72 coin instances,
10 coral clusters, 9 kelp strands, 15 fish instances, FX caustic veil / light
shafts / bubbles), bakes all object actions into ONE merged LINEAR clip
`OceanLoop_96f` sampled over frames 1..97 (96 intervals = 4.0 s at 24 fps; frame
97 duplicates frame 1), then reads the GLB binary back and verifies nodes,
shared mesh instancing, triangles, materials, clip timing, animation channels
and first==last key equality. Studio (lights, cameras, world, haze volume) is
never exported. Writes assets/glb_report.json and exits non-zero on failure.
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
import scene_spec as spec  # noqa: E402

CLIP_NAME = spec.CLIP_NAME
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")
report_path = os.path.join(ROOT, "assets", "glb_report.json")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
diorama = bpy.data.collections.get("SunkenHoard")
if diorama is None:
    raise SystemExit("SunkenHoard collection is missing")
export_objects = list(diorama.all_objects)
required = ["Seabed_Slab", "Wreck_Root", "Chest_Root", "Chest_Lid", "Coin_01", "Coin_72", "Fish_01", "Fish_15", "Kelp_01", "FX_CausticVeil"]
for name in required:
    if bpy.data.objects.get(name) not in export_objects:
        raise SystemExit(f"{name} is missing from SunkenHoard")

# ----------------------------------------------------------------------------- evaluated triangles before export
scene.frame_set(spec.FRAME_START)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
blender_tris = 0
for obj in export_objects:
    if obj.type != "MESH":
        continue
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    blender_tris += len(me.loop_triangles)
    ev.to_mesh_clear()

# ----------------------------------------------------------------------------- export
for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in export_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Seabed_Slab"]
scene.frame_set(spec.FRAME_START)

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
    export_optimize_animation_keep_anim_object=True,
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
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path), "blender_tris", blender_tris)

# ----------------------------------------------------------------------------- GLB reader
COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

with open(out_path, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
if magic != b"glTF" or version != 2:
    raise SystemExit("not a glTF 2.0 binary")
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
if bin_type != 0x004E4942:
    raise SystemExit("missing BIN chunk")
bin_start = 20 + json_len + 8


def read_accessor(index):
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
        out.append(vals[0] if ncomp == 1 else tuple(float(v) for v in vals))
    return out


nodes = doc.get("nodes", [])
name_of = {i: n.get("name", f"node_{i}") for i, n in enumerate(nodes)}
index_of = {name_of[i]: i for i in name_of}
parent = {}
for i, n in enumerate(nodes):
    for c in n.get("children", []):
        parent[c] = i

# triangles: unique mesh triangles and rendered (instanced) triangles
mesh_tris = []
mesh_verts = []
for mesh in doc.get("meshes", []):
    t = 0
    v = 0
    for prim in mesh["primitives"]:
        if "indices" in prim:
            t += doc["accessors"][prim["indices"]]["count"] // 3
        else:
            t += doc["accessors"][prim["attributes"]["POSITION"]]["count"] // 3
        v += doc["accessors"][prim["attributes"]["POSITION"]]["count"]
    mesh_tris.append(t)
    mesh_verts.append(v)

rendered_tris = 0
mesh_users = {}
for i, n in enumerate(nodes):
    if "mesh" in n:
        rendered_tris += mesh_tris[n["mesh"]]
        mesh_users.setdefault(n["mesh"], []).append(name_of[i])


def tris_for(prefix):
    idxs = [i for i, n in enumerate(nodes) if name_of[i].startswith(prefix) and "mesh" in n]
    return sum(mesh_tris[nodes[i]["mesh"]] for i in idxs), len({nodes[i]["mesh"] for i in idxs}), len(idxs)


fish_objs = sorted(n for n in index_of if n.startswith("Fish_"))
coin_objs = sorted(n for n in index_of if n.startswith("Coin_"))
fish_mesh_ids = sorted({nodes[index_of[n]]["mesh"] for n in fish_objs if "mesh" in nodes[index_of[n]]})
coin_mesh_ids = sorted({nodes[index_of[n]]["mesh"] for n in coin_objs if "mesh" in nodes[index_of[n]]})
fish_tris, fish_unique_meshes, fish_nodes = tris_for("Fish_")
coin_tris, coin_unique_meshes, coin_nodes = tris_for("Coin_")

# world-space bounds from POSITION accessors transformed by node matrices (glTF Y-up)
def node_matrix(i):
    n = nodes[i]
    if "matrix" in n:
        m = n["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = n.get("translation", [0.0, 0.0, 0.0])
    q = n.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = n.get("scale", [1.0, 1.0, 1.0])
    x, y, z, w = q
    r = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return [[r[0][0] * s[0], r[0][1] * s[1], r[0][2] * s[2], t[0]],
            [r[1][0] * s[0], r[1][1] * s[1], r[1][2] * s[2], t[1]],
            [r[2][0] * s[0], r[2][1] * s[1], r[2][2] * s[2], t[2]],
            [0.0, 0.0, 0.0, 1.0]]


def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def world_matrix(i):
    m = node_matrix(i)
    p = parent.get(i)
    while p is not None:
        m = mat_mul(node_matrix(p), m)
        p = parent.get(p)
    return m


bounds_min = [float("inf")] * 3
bounds_max = [float("-inf")] * 3
for i, n in enumerate(nodes):
    if "mesh" not in n:
        continue
    wm = world_matrix(i)
    for prim in doc["meshes"][n["mesh"]]["primitives"]:
        acc = doc["accessors"][prim["attributes"]["POSITION"]]
        lo, hi = acc.get("min"), acc.get("max")
        if not lo or not hi:
            continue
        for cx in (lo[0], hi[0]):
            for cy in (lo[1], hi[1]):
                for cz in (lo[2], hi[2]):
                    p = [wm[r][0] * cx + wm[r][1] * cy + wm[r][2] * cz + wm[r][3] for r in range(3)]
                    for r in range(3):
                        bounds_min[r] = min(bounds_min[r], p[r])
                        bounds_max[r] = max(bounds_max[r], p[r])

# ----------------------------------------------------------------------------- animations
animations = doc.get("animations", [])
problems = []
anim_rows = []
anim_targets = set()
for anim in animations:
    ch_rows = []
    tmin, tmax = float("inf"), float("-inf")
    key_counts, interps = set(), set()
    max_first_last = 0.0
    first_last_by_path = {}
    for ch in anim["channels"]:
        tgt = ch["target"]
        sampler = anim["samplers"][ch["sampler"]]
        times = read_accessor(sampler["input"])
        values = read_accessor(sampler["output"])
        node_name = name_of[tgt["node"]]
        path = tgt["path"]
        anim_targets.add(node_name)
        tmin, tmax = min(tmin, times[0]), max(tmax, times[-1])
        key_counts.add(len(times))
        interps.add(sampler.get("interpolation", "LINEAR"))
        v0, v1 = values[0], values[-1]
        if not isinstance(v0, tuple):
            v0, v1 = (v0,), (v1,)
        d = max(abs(a - b) for a, b in zip(v0, v1))
        max_first_last = max(max_first_last, d)
        first_last_by_path[path] = max(first_last_by_path.get(path, 0.0), d)
        # motion magnitude for this channel
        span = 0.0
        for v in values:
            span = max(span, max(abs(a - b) for a, b in zip(v, values[0])))
        ch_rows.append({"node": node_name, "path": path, "keys": len(times), "interpolation": sampler.get("interpolation", "LINEAR"),
                        "t0": round(times[0], 6), "t1": round(times[-1], 6), "first_last_delta": d, "max_delta_from_first": span})
    paths = {}
    for r in ch_rows:
        paths[r["path"]] = paths.get(r["path"], 0) + 1
    anim_rows.append({
        "name": anim.get("name"),
        "channels": len(anim["channels"]),
        "samplers": len(anim["samplers"]),
        "channel_paths": paths,
        "keys_per_channel": sorted(key_counts),
        "interpolation": sorted(interps),
        "time_start_s": round(tmin, 6),
        "time_end_s": round(tmax, 6),
        "duration_s": round(tmax - tmin, 6),
        "max_first_last_delta": max_first_last,
        "first_last_by_path": {k: round(v, 9) for k, v in first_last_by_path.items()},
        "channels_detail": ch_rows,
        "moving_channels": {"rotation": sum(1 for r in ch_rows if r["path"] == "rotation" and r["max_delta_from_first"] > 1e-4),
                            "translation": sum(1 for r in ch_rows if r["path"] == "translation" and r["max_delta_from_first"] > 1e-4),
                            "scale": sum(1 for r in ch_rows if r["path"] == "scale" and r["max_delta_from_first"] > 1e-4)},
    })

kelp_targets = sorted(t for t in anim_targets if t.startswith("Kelp_"))
fish_targets = sorted(t for t in anim_targets if t.startswith("Fish_"))

# ----------------------------------------------------------------------------- expectations
if len(animations) != 1:
    problems.append(f"expected exactly 1 animation, got {len(animations)}")
if anim_rows:
    a = anim_rows[0]
    if a["name"] != CLIP_NAME:
        problems.append(f"clip name {a['name']} != {CLIP_NAME}")
    if a["keys_per_channel"] != [spec.LOOP_FRAMES + 1]:
        problems.append(f"keys per channel {a['keys_per_channel']} != [{spec.LOOP_FRAMES + 1}]")
    if a["interpolation"] != ["LINEAR"]:
        problems.append(f"interpolation {a['interpolation']} != LINEAR")
    if abs(a["duration_s"] - spec.LOOP_FRAMES / spec.FPS) > 1e-4:
        problems.append(f"duration {a['duration_s']} != {spec.LOOP_FRAMES / spec.FPS}")
    if abs(a["time_start_s"]) > 1e-6:
        problems.append(f"clip does not start at 0 ({a['time_start_s']})")
    if a["max_first_last_delta"] > 1e-5:
        problems.append(f"first/last key delta {a['max_first_last_delta']} > 1e-5")
    n_obj = spec.KELP_COUNT + spec.FISH_COUNT
    if a["channel_paths"] != {"translation": n_obj, "rotation": n_obj, "scale": n_obj}:
        problems.append(f"unexpected channel paths {a['channel_paths']} (forced sampling writes full TRS for every animated object)")
    # every kelp strand must actually rotate and every fish must actually travel & turn
    by_node = {}
    for row in a["channels_detail"]:
        by_node.setdefault(row["node"], {})[row["path"]] = row["max_delta_from_first"]
    for kname in kelp_targets:
        rot_span = by_node.get(kname, {}).get("rotation", 0.0)
        tr_span = by_node.get(kname, {}).get("translation", 0.0)
        if rot_span < 0.02 or tr_span > 1e-5:
            problems.append(f"{kname} rotation span {rot_span} / translation span {tr_span}")
    for fname in fish_targets:
        tr_span = by_node.get(fname, {}).get("translation", 0.0)
        rot_span = by_node.get(fname, {}).get("rotation", 0.0)
        if tr_span < 0.2 or rot_span < 0.01:
            problems.append(f"{fname} translation span {tr_span} / rotation span {rot_span}")
    moving = {"rotation": sum(1 for r in a["channels_detail"] if r["path"] == "rotation" and r["max_delta_from_first"] > 1e-4),
              "translation": sum(1 for r in a["channels_detail"] if r["path"] == "translation" and r["max_delta_from_first"] > 1e-4),
              "scale": sum(1 for r in a["channels_detail"] if r["path"] == "scale" and r["max_delta_from_first"] > 1e-4)}
if len(kelp_targets) != spec.KELP_COUNT:
    problems.append(f"animated kelp {len(kelp_targets)} != {spec.KELP_COUNT}")
if len(fish_targets) != spec.FISH_COUNT:
    problems.append(f"animated fish {len(fish_targets)} != {spec.FISH_COUNT}")
if fish_nodes != spec.FISH_COUNT or fish_unique_meshes != 1 or fish_objs != spec.FISH_NAMES:
    problems.append(f"fish instancing wrong: nodes={len(fish_nodes)} unique_meshes={len(fish_mesh_ids)}")
if coin_nodes != spec.COIN_COUNT or coin_unique_meshes != 1:
    problems.append(f"coin instancing wrong: nodes={len(coin_nodes)} unique_meshes={len(coin_mesh_ids)}")
if rendered_tris >= 35000:
    problems.append(f"GLB triangles {rendered_tris} >= 35000")
if abs(rendered_tris - blender_tris) > 0:
    problems.append(f"GLB rendered triangles {rendered_tris} != evaluated Blender triangles {blender_tris}")
if len(blob) >= 8 * 1024 * 1024:
    problems.append(f"GLB too large: {len(blob)} bytes")
for key in ("images", "textures", "skins", "cameras"):
    if len(doc.get(key, [])) != 0:
        problems.append(f"unexpected {key}: {len(doc.get(key, []))}")

# material inspection
materials_out = []
for mat in doc.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    materials_out.append({
        "name": mat.get("name"),
        "base": [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallic": round(pbr.get("metallicFactor", 1.0), 3),
        "roughness": round(pbr.get("roughnessFactor", 1.0), 3),
        "emissive": [round(c, 4) for c in mat.get("emissiveFactor", [0, 0, 0])],
        "alphaMode": mat.get("alphaMode", "OPAQUE"),
        "doubleSided": mat.get("doubleSided", False),
        "extensions": sorted(mat.get("extensions", {}).keys()),
    })
mat_by_name = {m["name"]: m for m in materials_out}
for fx_name, min_alpha_blend, min_emissive in (("FX_CausticGlow", True, 0.1), ("FX_Shaft", True, 0.05)):
    mm = mat_by_name.get(fx_name)
    if not mm:
        problems.append(f"missing FX material {fx_name}")
        continue
    if mm["alphaMode"] != "BLEND":
        problems.append(f"{fx_name} alphaMode {mm['alphaMode']} != BLEND")
    if sum(mm["emissive"]) < min_emissive:
        problems.append(f"{fx_name} emissive too weak {mm['emissive']}")
if not any(name_of[i].startswith("FX_CausticVeil") for i in range(len(nodes))):
    problems.append("FX_CausticVeil missing from GLB")
if not any(name_of[i].startswith("FX_LightShaft_") for i in range(len(nodes))):
    problems.append("FX_LightShaft missing from GLB")

# GLB round-trip: node matrix for Wreck_Root (tilt must survive as local Y-up rotation)
wreck_idx = index_of.get("Wreck_Root")
wreck_world_z_gltf = None
if wreck_idx is not None:
    wm = world_matrix(wreck_idx)
    # local +Z in Blender = local +Y in glTF (Y-up); the node matrix maps local Y -> world
    col = [wm[0][1], wm[1][1], wm[2][1]]
    n = math.sqrt(sum(c * c for c in col)) or 1.0
    wreck_world_z_gltf = math.degrees(math.acos(max(-1.0, min(1.0, col[1] / n))))
    if abs(wreck_world_z_gltf - spec.HULL_TILT_DEG) > 0.05:
        problems.append(f"GLB wreck tilt {wreck_world_z_gltf} != {spec.HULL_TILT_DEG}")

report = {
    "file": "model.glb",
    "bytes": len(blob),
    "megabytes": round(len(blob) / (1024 * 1024), 3),
    "magic": magic.decode("ascii"),
    "version": version,
    "declared_bytes": declared,
    "generator": doc.get("asset", {}).get("generator"),
    "extensions_used": doc.get("extensionsUsed", []),
    "extensions_required": doc.get("extensionsRequired", []),
    "scene_roots": [name_of[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]],
    "counts": {
        "nodes": len(nodes),
        "meshes": len(doc.get("meshes", [])),
        "materials": len(doc.get("materials", [])),
        "textures": len(doc.get("textures", [])),
        "images": len(doc.get("images", [])),
        "animations": len(animations),
        "skins": len(doc.get("skins", [])),
        "cameras": len(doc.get("cameras", [])),
    },
    "triangles": {
        "unique_mesh_triangles": sum(mesh_tris),
        "rendered_triangles": rendered_tris,
        "blender_evaluated_triangles": blender_tris,
        "budget": 35000,
        "by_group": {},
    },
    "instancing": {
        "coins": {"nodes": coin_nodes, "unique_meshes": coin_unique_meshes, "mesh_index": coin_mesh_ids, "rendered_triangles": coin_tris,
                  "triangles_per_coin": mesh_tris[coin_mesh_ids[0]] if coin_mesh_ids else 0, "mesh_name": doc["meshes"][coin_mesh_ids[0]].get("name") if coin_mesh_ids else None},
        "fish": {"nodes": fish_nodes, "unique_meshes": fish_unique_meshes, "mesh_index": fish_mesh_ids, "rendered_triangles": fish_tris,
                 "triangles_per_fish": mesh_tris[fish_mesh_ids[0]] if fish_mesh_ids else 0, "mesh_name": doc["meshes"][fish_mesh_ids[0]].get("name") if fish_mesh_ids else None},
    },
    "wreck_root_tilt_from_glb_deg": round(wreck_world_z_gltf, 4) if wreck_world_z_gltf is not None else None,
    "bounds_gltf_yup_m": {"min": [round(v, 4) for v in bounds_min], "max": [round(v, 4) for v in bounds_max],
                          "size": [round(bounds_max[i] - bounds_min[i], 4) for i in range(3)]},
    "materials": materials_out,
    "animations": [{k: v for k, v in a.items() if k != "channels_detail"} for a in anim_rows],
    "animation_targets": {"count": len(anim_targets), "kelp": kelp_targets, "fish": fish_targets},
    "verification": {"status": "pass" if not problems else "fail", "problems": problems, "clip_name": CLIP_NAME},
}

# triangles by group (node name prefix, rendered / instanced)
rules = [("seabed", ("Seabed_",)), ("wreck", ("Wreck_",)), ("chest", ("Chest_",)), ("coins", ("Coin_",)), ("treasure_extra", ("Treasure_",)),
         ("corals", ("Coral_",)), ("kelp", ("Kelp_",)), ("fish", ("Fish_",)), ("fx", ("FX_",))]
for grp, prefixes in rules:
    report["triangles"]["by_group"][grp] = sum(mesh_tris[nodes[i]["mesh"]] for i in range(len(nodes)) if "mesh" in nodes[i] and name_of[i].startswith(prefixes))

os.makedirs(os.path.dirname(report_path), exist_ok=True)
with open(report_path, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")

print("GLB", magic.decode("ascii"), "v", version, "bytes", len(blob), f"({report['megabytes']} MB)")
print("COUNTS", report["counts"])
print("TRIANGLES", report["triangles"]["rendered_triangles"], "unique_mesh", report["triangles"]["unique_mesh_triangles"], "blender", blender_tris, report["triangles"]["by_group"])
print("INSTANCING", "coins", report["instancing"]["coins"]["nodes"], "unique meshes", report["instancing"]["coins"]["unique_meshes"],
      "| fish", report["instancing"]["fish"]["nodes"], "unique meshes", report["instancing"]["fish"]["unique_meshes"])
for a in report["animations"]:
    print("ANIMATION", {k: a[k] for k in ("name", "channels", "channel_paths", "moving_channels", "keys_per_channel", "interpolation", "time_start_s", "time_end_s", "duration_s", "max_first_last_delta")})
print("ANIMATED_TARGETS", report["animation_targets"]["count"], "kelp", len(kelp_targets), "fish", len(fish_targets))
print("WRECK_TILT_FROM_GLB_DEG", report["wreck_root_tilt_from_glb_deg"])
print("BOUNDS_GLTF_YUP", report["bounds_gltf_yup_m"])
print("FX_MATERIALS", {k: (mat_by_name[k]["alphaMode"], mat_by_name[k]["emissive"]) for k in ("FX_CausticGlow", "FX_Shaft") if k in mat_by_name})
print("EXTENSIONS", report["extensions_used"], "REQUIRED", report["extensions_required"])
print("GLB_VERIFY", report["verification"])
print("GLB_REPORT", report_path)
if problems:
    raise SystemExit("GLB verification failed: " + "; ".join(problems))
