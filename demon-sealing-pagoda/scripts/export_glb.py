"""Export Demon-Sealing Pagoda from scene.blend to the canonical web GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

Only the `DemonSealingPagoda` collection is selected: the root empty plus 128
flat-shaded opaque meshes (129 nodes total).  The eight live Principled Volume
domains live outside that collection in `Energy_Volumes`; their GLB stand-ins
(`CrackSeams_Top`, `CrackSeams_Side`, `Violet_Wisps`) are already opaque
emissive meshes inside the diorama collection.  Studio lights, cameras,
backdrop and world never export.

All 56 bell sway actions are merged by the exporter into ONE sampled clip
`Bells_Sway_60f`: frames 1..61 at 24 fps (60 intervals = 2.5 s), linear
interpolation, every bell rotation channel with sample 61 == sample 1.

The written GLB is read back from disk, parsed independently and validated;
a report goes to assets/glb_report.json and any failed check exits non-zero.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys
sys.dont_write_bytecode = True

import bpy
from mathutils import Matrix, Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import pagoda_spec as S  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_PATH = os.path.abspath(args[0]) if args else S.GLB_PATH

scene = bpy.context.scene
view_layer = bpy.context.view_layer
scene.frame_set(S.FRAME_START)
view_layer.update()

coll = bpy.data.collections.get(S.DIORAMA_COLL)
if coll is None:
    raise SystemExit("DemonSealingPagoda collection missing")
root = bpy.data.objects.get(S.ROOT_EMPTY)
if root is None or root.type != "EMPTY":
    raise SystemExit("DemonSealingPagoda root empty missing")

export_meshes = [o for o in coll.all_objects if o.type == "MESH"]
export_empties = [o for o in coll.all_objects if o.type == "EMPTY" and o is not root]
others = [o for o in coll.all_objects if o.type not in ("MESH", "EMPTY")]
if others:
    raise SystemExit(f"unexpected object types in diorama: {[(o.name, o.type) for o in others]}")
if export_empties:
    raise SystemExit(f"unexpected extra empties: {[o.name for o in export_empties]}")
bell_objs = sorted((o for o in export_meshes if o.name.startswith("Bell_S")), key=lambda o: o.name)
if len(bell_objs) != S.BELL_COUNT:
    raise SystemExit(f"expected {S.BELL_COUNT} bell objects in diorama, found {len(bell_objs)}")
if any(not o.animation_data or not o.animation_data.action for o in bell_objs):
    raise SystemExit("a bell is missing its sway action")
if bpy.data.collections.get(S.VOLUME_COLL) is None:
    raise SystemExit("Energy_Volumes collection missing from scene.blend")

# --------------------------------------------------------------------------- evaluated triangle census
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
blend_tris = {}
for obj in export_meshes:
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    blend_tris[obj.name] = len(me.loop_triangles)
    ev.to_mesh_clear()
blend_total = sum(blend_tris.values())

# --------------------------------------------------------------------------- export selection
for obj in scene.objects:
    obj.select_set(False)
for obj in export_meshes + [root]:
    obj.hide_set(False)
    obj.select_set(True)
view_layer.objects.active = root

bpy.ops.export_scene.gltf(
    filepath=OUT_PATH,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_nla_strips_merged_animation_name=S.CLIP_NAME,
    export_frame_range=True,
    export_frame_step=1,
    export_force_sampling=False,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_object=True,
    export_anim_single_armature=True,
    export_anim_scene_split_object=False,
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

# --------------------------------------------------------------------------- normalise clip time origin
# With force-sampling disabled the exporter keeps exactly the 56 rotation
# channels (no constant location/scale channels), but writes action frame 1..61
# at t = 1/24 .. 61/24 s.  Shift the sampled times by one frame so the 60
# intervals span 0 .. 2.5 s and the loop starts at t = 0.
def shift_clip_times_to_zero(path, shift_s):
    with open(path, "rb") as fh:
        raw = fh.read()
    jl, jt = struct.unpack_from("<II", raw, 12)
    d = json.loads(raw[20:20 + jl].decode("utf-8"))
    bl, bt = struct.unpack_from("<II", raw, 20 + jl)
    b = bytearray(raw[28 + jl:28 + jl + bl])
    done = set()
    shifted = 0
    for anim in d.get("animations", []):
        for smp in anim.get("samplers", []):
            ai = smp["input"]
            if ai in done:
                continue
            done.add(ai)
            acc = d["accessors"][ai]
            if acc.get("componentType") != 5126 or acc.get("type") != "SCALAR":
                continue
            bv = d["bufferViews"][acc["bufferView"]]
            stride = bv.get("byteStride", 4)
            base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            times = [struct.unpack_from("<f", b, base + k * stride)[0] for k in range(acc["count"])]
            if times and times[0] >= shift_s - 1e-6:
                new_times = [max(0.0, t - shift_s) for t in times]
                new_times[-1] = round((times[-1] - shift_s) * 1000.0) / 1000.0
                for k, t in enumerate(new_times):
                    struct.pack_into("<f", b, base + k * stride, t)
                acc["min"] = [min(new_times)]
                acc["max"] = [max(new_times)]
                shifted += 1
    if not shifted:
        return 0
    jbytes = json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    jbytes += b" " * ((4 - len(jbytes) % 4) % 4)
    if len(b) % 4:
        b.extend(b"\x00" * (4 - len(b) % 4))
    total = 12 + 8 + len(jbytes) + 8 + len(b)
    out = bytearray()
    out += struct.pack("<4sII", b"glTF", 2, total)
    out += struct.pack("<II", len(jbytes), 0x4E4F534A) + jbytes
    out += struct.pack("<II", len(b), 0x004E4942) + bytes(b)
    with open(path, "wb") as fh:
        fh.write(out)
    return shifted


shifted = shift_clip_times_to_zero(OUT_PATH, S.FRAME_START / S.FPS)
print("CLIP_TIMES shifted accessors to 0-origin:", shifted)

# --------------------------------------------------------------------------- GLB read-back
with open(OUT_PATH, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
bin_start = 28 + json_len
BIN = blob[bin_start:bin_start + bin_len]

COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(index):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride", size * n)
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * n, BIN, base + i * stride)
        out.append(vals[0] if n == 1 else tuple(float(v) for v in vals))
    return out


nodes = doc.get("nodes", [])
name_of = {i: n.get("name", f"node_{i}") for i, n in enumerate(nodes)}
parent_of = {}
for i, n in enumerate(nodes):
    for c in n.get("children", []):
        parent_of[c] = i


def local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]),
                       (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    return (Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
            @ Matrix.Diagonal((s[0], s[1], s[2], 1.0)))


def world_matrix(i):
    m = local_matrix(nodes[i])
    while i in parent_of:
        i = parent_of[i]
        m = local_matrix(nodes[i]) @ m
    return m


meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
animations = doc.get("animations", [])
scene_roots = [name_of[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
root_index = next((i for i, n in enumerate(nodes) if n.get("name") == S.ROOT_EMPTY), None)
root_children = sorted(name_of[i] for i in nodes[root_index].get("children", [])) if root_index is not None else []
parent_mismatch = [name_of[i] for i in range(len(nodes)) if i != root_index and parent_of.get(i) != root_index]

glb_tris = 0
node_tris = {}
node_mats = {}
primitives = 0
attr_sets = set()
prim_modes = set()
used_mats = set()
min_b = [float("inf")] * 3
max_b = [float("-inf")] * 3
flat_mismatch = 0
flat_checked = 0
min_dot = 1.0
for ni, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    wm = world_matrix(ni)
    nt = 0
    mats_here = set()
    for prim in mesh["primitives"]:
        primitives += 1
        prim_modes.add(prim.get("mode", 4))
        at = prim["attributes"]
        attr_sets.add(tuple(sorted(at.keys())))
        pos = read_accessor(at["POSITION"])
        nrm = read_accessor(at["NORMAL"])
        idx = read_accessor(prim["indices"])
        nt += len(idx) // 3
        if "material" in prim:
            used_mats.add(prim["material"])
            mats_here.add(materials[prim["material"]].get("name"))
        for p in pos:
            wp = wm @ Vector(p)
            for k in range(3):
                min_b[k] = min(min_b[k], wp[k])
                max_b[k] = max(max_b[k], wp[k])
        for t in range(0, len(idx), 3):
            ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
            a, b, c = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
            fn = (b - a).cross(c - a)
            if fn.length < 1e-12:
                continue
            fn.normalize()
            flat_checked += 1
            for ii in (ia, ib, ic):
                d = fn.dot(Vector(nrm[ii]))
                min_dot = min(min_dot, d)
                if d < 0.999:
                    flat_mismatch += 1
    glb_tris += nt
    node_tris[name_of[ni]] = nt
    node_mats[name_of[ni]] = sorted(mats_here)

material_rows = []
for m in materials:
    pbr = m.get("pbrMetallicRoughness", {})
    material_rows.append({
        "name": m.get("name"),
        "baseColorFactor": [round(v, 5) for v in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallicFactor": pbr.get("metallicFactor", 1.0),
        "roughnessFactor": pbr.get("roughnessFactor", 1.0),
        "emissiveFactor": [round(v, 5) for v in m.get("emissiveFactor", [0, 0, 0])],
        "emissiveStrength": round(m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0), 4),
        "alphaMode": m.get("alphaMode", "OPAQUE"),
        "doubleSided": m.get("doubleSided", False),
    })
emissive_names = sorted(r["name"] for r in material_rows if max(r["emissiveFactor"]) > 0.0)

# --------------------------------------------------------------------------- animation read-back
anim_rows = []
for anim in animations:
    ch_rows = []
    dur = 0.0
    for ch in anim.get("channels", []):
        smp = anim["samplers"][ch["sampler"]]
        times = read_accessor(smp["input"])
        vals = read_accessor(smp["output"])
        dur = max(dur, max(times))
        first, last = vals[0], vals[-1]
        if isinstance(first, tuple):
            max_diff = max(abs(a - b) for a, b in zip(first, last))
            alt_diff = max(abs(a + b) for a, b in zip(first, last))
            diff = min(max_diff, alt_diff)      # quaternion q and -q are the same rotation
            devs = [max(abs(a - b) for a, b in zip(v, first)) for v in vals]
            span = max(devs)
        else:
            diff = abs(first - last)
            span = max(abs(v - first) for v in vals)
        ch_rows.append({
            "node": name_of.get(ch["target"].get("node")), "path": ch["target"]["path"],
            "interpolation": smp.get("interpolation", "LINEAR"), "keys": len(times),
            "t_min": round(min(times), 6), "t_max": round(max(times), 6),
            "first_last_abs_diff": diff, "max_quat_component_span": round(span, 6),
        })
    anim_rows.append({
        "name": anim.get("name"), "duration_s": round(dur, 6), "channel_count": len(ch_rows),
        "sample_counts": sorted({c["keys"] for c in ch_rows}),
        "interpolations": sorted({c["interpolation"] for c in ch_rows}),
        "paths": sorted({c["path"] for c in ch_rows}),
        "targets": sorted(c["node"] for c in ch_rows),
        "max_first_last_diff": max((c["first_last_abs_diff"] for c in ch_rows), default=0.0),
        "min_quat_component_span": min((c["max_quat_component_span"] for c in ch_rows), default=0.0),
        "max_quat_component_span": max((c["max_quat_component_span"] for c in ch_rows), default=0.0),
        "channels": ch_rows,
    })

ext_used = doc.get("extensionsUsed", [])
ext_req = doc.get("extensionsRequired", [])
bell_names = [r["name"] for r in S.bell_rows()]
material_names = sorted(r["name"] for r in material_rows)
alpha_modes = sorted({r["alphaMode"] for r in material_rows})
expected_emissive = {"Talisman_Paper", "Talisman_Glyph", "Shoji_Glow", "Crack_Seam_Violet", "Demon_Wisp_Violet"}
clip = anim_rows[0] if len(anim_rows) == 1 else None

checks = {
    "glb_container_v2": magic == b"glTF" and version == 2 and declared == len(blob) and bin_type == 0x004E4942,
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "single_root_demon_sealing_pagoda": scene_roots == [S.ROOT_EMPTY],
    "root_children_complete_129": sorted(node_tris) == root_children and len(root_children) == 129,
    "all_nodes_direct_children_of_root": not parent_mismatch,
    "triangles_match_blend_evaluated": glb_tris == blend_total,
    "triangles_under_40000": glb_tris < 40000,
    "all_primitives_triangles": prim_modes == {4},
    "flat_shaded_normals_match_faces": flat_mismatch == 0 and min_dot > 0.999,
    "no_textures_images": not doc.get("textures") and not doc.get("images"),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "all_materials_used": sorted(used_mats) == list(range(len(materials))),
    "exactly_56_bells_108_tris_each": len(bell_names) == 56
        and all(node_tris.get(n) == 108 for n in bell_names),
    "exactly_36_talismans_156_tris_each": sum(1 for n in node_tris if n.startswith("Talisman_S")) == 36
        and all(node_tris[n] == 156 for n in node_tris if n.startswith("Talisman_S")),
    "chains_4_by_30_links": sorted(n for n in node_tris if n.startswith("Chain_") and n != "ChainAnchors") == ["Chain_1", "Chain_2", "Chain_3", "Chain_4"]
        and all(node_tris[n] == 1440 for n in ("Chain_1", "Chain_2", "Chain_3", "Chain_4")),
    "storeys_7": sorted(n for n in node_tris if n.startswith("Pagoda_Storey_")) == [f"Pagoda_Storey_{k:02d}" for k in range(1, 8)],
    "no_volume_objects_exported": not any(n.startswith("Volume_") for n in node_tris),
    "opaque_energy_standins_present": {"CrackSeams_Top", "CrackSeams_Side", "Violet_Wisps"} <= set(node_tris),
    "no_cameras_skins_or_lights": not doc.get("cameras") and not doc.get("skins")
        and "KHR_lights_punctual" not in ext_used and "KHR_lights_punctual" not in ext_req,
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"}
        and set(ext_req) <= {"KHR_materials_emissive_strength"},
    "emissive_materials_complete": expected_emissive <= set(emissive_names),
    "bounds_plan_2x2m": abs((max_b[0] - min_b[0]) - 2.0) < 0.01 and abs((max_b[2] - min_b[2]) - 2.0) < 0.01,
    "bounds_height_2p400m": abs(min_b[1]) < 1e-4 and abs(max_b[1] - S.PAGODA_TOP_Z) < 1e-4,
    "one_animation_clip": clip is not None,
    "clip_name_bells_sway_60f": clip is not None and clip["name"] == S.CLIP_NAME,
    "clip_duration_2p5s": clip is not None and abs(clip["duration_s"] - S.LOOP_FRAMES / S.FPS) < 1e-5
        and clip["channels"][0]["t_min"] == 0.0,
    "clip_61_linear_samples": clip is not None and clip["sample_counts"] == [S.LOOP_FRAMES + 1]
        and clip["interpolations"] == ["LINEAR"],
    "clip_56_rotation_channels": clip is not None and clip["channel_count"] == 56
        and clip["paths"] == ["rotation"] and clip["targets"] == sorted(bell_names),
    "clip_loops_seamlessly": clip is not None and clip["max_first_last_diff"] < 1e-5,
    "clip_all_bells_sway_nonzero": clip is not None and clip["paths"] == ["rotation"] and clip["min_quat_component_span"] > 0.01,
}

report = {
    "file": os.path.relpath(OUT_PATH, S.ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": doc.get("asset", {}).get("generator"),
    "gltf_version": doc.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "root_children": len(root_children),
    "meshes": len(meshes),
    "primitives": primitives,
    "attributes": sorted({a for s_ in attr_sets for a in s_}),
    "triangles": glb_tris,
    "triangles_blend_evaluated": blend_total,
    "triangle_budget": 40000,
    "materials": material_rows,
    "material_count": len(material_rows),
    "emissive_materials": emissive_names,
    "textures": len(doc.get("textures", [])),
    "images": len(doc.get("images", [])),
    "animations": [{k: v for k, v in a.items() if k != "channels"} for a in anim_rows],
    "clip_channels": anim_rows[0]["channels"] if anim_rows else [],
    "extensionsUsed": ext_used,
    "extensionsRequired": ext_req,
    "alpha_modes": alpha_modes,
    "bounds_gltf_y_up_min": [round(v, 5) for v in min_b],
    "bounds_gltf_y_up_max": [round(v, 5) for v in max_b],
    "flat_shading": {"triangles_checked": flat_checked, "normal_vertex_mismatches": flat_mismatch,
                     "min_normal_dot": round(min_dot, 6)},
    "node_triangles": dict(sorted(node_tris.items())),
    "node_materials": node_mats,
    "notes": [
        "Energy_Volumes (8 live Principled Volume crack domains) stay in scene.blend; the GLB carries only the opaque emissive seam strips and 32 faceted wisp shards.",
        "56 separate bell sway actions are merged by the ACTIVE_ACTIONS exporter into one clip Bells_Sway_60f with 56 rotation-only channels. Force sampling is off so constant location/scale channels are omitted; the exporter's frame-1..61 times (1/24..61/24 s) are shifted by one frame to 0..2.5 s in the exporter before read-back.",
        "Studio lights, world and backdrop are render-only and never exported; Model Room lights the model with its neutral environment.",
    ],
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(S.ROOT, "assets"), exist_ok=True)
with open(S.GLB_REPORT_PATH, "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", OUT_PATH, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "prims", primitives, "tris", glb_tris,
      "blend tris", blend_total, "materials", report["material_count"])
print("GLB animations", [(a["name"], a["duration_s"], a["channel_count"], a["max_first_last_diff"],
                          a["min_quat_component_span"]) for a in anim_rows])
print("GLB bounds y-up", report["bounds_gltf_y_up_min"], report["bounds_gltf_y_up_max"])
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
