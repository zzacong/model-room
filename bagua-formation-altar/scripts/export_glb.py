"""Export Bagua Formation Altar from scene.blend to the canonical web GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

Only the `BaguaAltar` collection is selected: the root empty plus 27
flat-shaded opaque meshes.  `Studio` (world, backdrop, lights, cameras) stays
in Blender and never exports.

Animation: the three ring actions (two LINEAR keys each) and the nine sword
actions (121 LINEAR keys each) are merged by the ACTIVE_ACTIONS exporter into
ONE sampled clip `Bagua_Formation_120f`: frames 1..121 at 24 fps, sampled
every frame with LINEAR interpolation, shifted to start at t = 0 (5.0 s, 120
intervals).  Force sampling is on and size optimisation is off, so every one
of the 12 animated objects carries 121-sample translation, rotation and scale
channels.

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
import altar_spec as S  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_PATH = os.path.abspath(args[0]) if args else S.GLB_PATH

scene = bpy.context.scene
view_layer = bpy.context.view_layer
scene.frame_set(S.FRAME_START)
view_layer.update()

coll = bpy.data.collections.get(S.DIORAMA_COLL)
if coll is None:
    raise SystemExit("BaguaAltar collection missing")
root = bpy.data.objects.get(S.ROOT_EMPTY)
if root is None or root.type != "EMPTY":
    raise SystemExit("BaguaAltar root empty missing")
export_meshes = [o for o in coll.all_objects if o.type == "MESH"]
others = [o for o in coll.all_objects if o.type not in ("MESH", "EMPTY") or (o.type == "EMPTY" and o is not root)]
if others:
    raise SystemExit(f"unexpected objects in diorama collection: {[(o.name, o.type) for o in others]}")
if sorted(o.name for o in export_meshes) != sorted(S.ROOT_CHILDREN):
    raise SystemExit("diorama mesh objects do not match the expected root children")

anim_names = list(S.SWORD_NAMES) + [r["name"] for r in S.RINGS]
for name in anim_names:
    obj = bpy.data.objects.get(name)
    if obj is None or obj.animation_data is None or obj.animation_data.action is None:
        raise SystemExit(f"animated object {name} is missing its action")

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

# --------------------------------------------------------------------------- export selection only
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
    export_force_sampling=True,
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

# --------------------------------------------------------------------------- GLB read-back
with open(OUT_PATH, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
BIN = blob[28 + json_len:28 + json_len + bin_len]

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


def quat_step_y(q0, q1):
    """Signed rotation about +Y (degrees) taking glTF quaternion q0 to q1, shortest arc."""
    x0, y0, z0, w0 = q0
    x1, y1, z1, w1 = q1
    if x0 * x1 + y0 * y1 + z0 * z1 + w0 * w1 < 0.0:
        x1, y1, z1, w1 = -x1, -y1, -z1, -w1
    # d = conj(q0) * q1
    dw = w0 * w1 + x0 * x1 + y0 * y1 + z0 * z1
    dx = w0 * x1 - x0 * w1 - y0 * z1 + z0 * y1
    dy = w0 * y1 + x0 * z1 - y0 * w1 - z0 * x1
    dz = w0 * z1 - x0 * y1 + y0 * x1 - z0 * w1
    return 2.0 * math.degrees(math.atan2(dy, dw)), 2.0 * math.degrees(math.atan2(math.sqrt(dx * dx + dz * dz), abs(dw)))


def quat_diff(q0, q1):
    a = max(abs(x - y) for x, y in zip(q0, q1))
    b = max(abs(x + y) for x, y in zip(q0, q1))
    return min(a, b)


meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
animations = doc.get("animations", [])
scene_roots = [name_of[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
root_index = next((i for i, n in enumerate(nodes) if n.get("name") == S.ROOT_EMPTY), None)
root_children = sorted(name_of[i] for i in nodes[root_index].get("children", [])) if root_index is not None else []
parent_mismatch = [name_of[i] for i in range(len(nodes)) if i != root_index and parent_of.get(i) != root_index]

# --------------------------------------------------------------------------- geometry read-back
glb_tris = 0
node_tris = {}
node_mats = {}
primitives = 0
prim_modes = set()
attr_sets = set()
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
        "metallicFactor": round(pbr.get("metallicFactor", 1.0), 4),
        "roughnessFactor": round(pbr.get("roughnessFactor", 1.0), 4),
        "emissiveFactor": [round(v, 5) for v in m.get("emissiveFactor", [0, 0, 0])],
        "emissiveStrength": round(m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0), 4),
        "alphaMode": m.get("alphaMode", "OPAQUE"),
        "doubleSided": m.get("doubleSided", False),
    })
mat_by_name = {r["name"]: r for r in material_rows}
emissive_names = sorted(r["name"] for r in material_rows if max(r["emissiveFactor"]) > 0.0)

# --------------------------------------------------------------------------- animation read-back
anim_rows = []
for anim in animations:
    ch_rows = []
    dur = 0.0
    for ch in anim.get("channels"):
        smp = anim["samplers"][ch["sampler"]]
        times = read_accessor(smp["input"])
        vals = read_accessor(smp["output"])
        dur = max(dur, max(times))
        first, last = vals[0], vals[-1]
        if isinstance(first, tuple):
            max_diff = max(abs(a - b) for a, b in zip(first, last))
            alt_diff = max(abs(a + b) for a, b in zip(first, last))
            diff = min(max_diff, alt_diff)
            span = max(max(abs(a - b) for a, b in zip(v, first)) for v in vals)
        else:
            diff = abs(first - last)
            span = max(abs(v - first) for v in vals)
        ch_rows.append({
            "node": name_of[ch["target"].get("node")], "path": ch["target"]["path"],
            "interpolation": smp.get("interpolation", "LINEAR"), "keys": len(times),
            "t_min": round(min(times), 6), "t_max": round(max(times), 6),
            "first_last_abs_diff": diff, "max_component_span": round(span, 6),
            "times": times, "values": vals,
        })
    anim_rows.append({
        "name": anim.get("name"), "duration_s": round(dur, 6), "channel_count": len(ch_rows),
        "sample_counts": sorted({c["keys"] for c in ch_rows}),
        "interpolations": sorted({c["interpolation"] for c in ch_rows}),
        "paths": sorted({c["path"] for c in ch_rows}),
        "targets": sorted({c["node"] for c in ch_rows}),
        "max_first_last_diff": max((c["first_last_abs_diff"] for c in ch_rows), default=0.0),
        "channels": ch_rows,
    })

def solve3(A, y):
    """Solve a 3x3 linear system by Gaussian elimination with partial pivoting."""
    M = [list(A[i]) + [y[i]] for i in range(3)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, 3):
            f = M[r][col] / M[col][col]
            for k in range(col, 4):
                M[r][k] -= f * M[col][k]
    x = [0.0, 0.0, 0.0]
    for r in (2, 1, 0):
        x[r] = (M[r][3] - sum(M[r][k] * x[k] for k in range(r + 1, 3))) / M[r][r]
    return x


clip = anim_rows[0] if len(anim_rows) == 1 else None
chan = {(c["node"], c["path"]): c for c in (clip["channels"] if clip else [])}


def channel_stat(node, path):
    c = chan.get((node, path))
    if c is None:
        return None
    return {"keys": c["keys"], "interp": c["interpolation"], "first_last_abs_diff": c["first_last_abs_diff"],
            "span": c["max_component_span"]}


ring_rows = []
for spec in S.RINGS:
    rot = chan.get((spec["name"], "rotation"))
    tr = chan.get((spec["name"], "translation"))
    row = {"name": spec["name"], "expected_turns": spec["turns"]}
    if rot is not None and tr is not None:
        q, t = rot["values"], tr["values"]
        steps = [quat_step_y(q[i], q[i + 1])[0] for i in range(len(q) - 1)]
        row.update({
            "total_deg_about_gltf_y": round(sum(steps), 5),
            "min_step_deg": round(min(steps), 5), "max_step_deg": round(max(steps), 5),
            "first_last_quat_diff": quat_diff(q[0], q[-1]),
            "sample_count": len(q),
            "translation_constant": max(abs(v[1] - t[0][1]) + abs(v[0]) + abs(v[2]) for v in t),
            "translation_y": round(t[0][1], 5),
            "rotation_channel": channel_stat(spec["name"], "rotation"),
        })
    ring_rows.append(row)

sword_rows = []
omega = 2.0 * math.pi / (S.LOOP_FRAMES / S.FPS)
for k, name in enumerate(S.SWORD_NAMES):
    rot = chan.get((name, "rotation"))
    tr = chan.get((name, "translation"))
    row = {"name": name, "index": k + 1, "phase_deg": round(360.0 * k / 9.0, 3)}
    if rot is not None and tr is not None:
        q, t = rot["values"], tr["values"]
        times = tr["times"]
        steps = [quat_step_y(q[i], q[i + 1])[0] for i in range(len(q) - 1)]
        radii = [math.hypot(v[0], v[2]) for v in t]
        ys = [v[1] for v in t]
        angles = [math.degrees(math.atan2(-v[2], v[0])) % 360.0 for v in t]
        n = len(ys)
        rows = [(1.0, math.sin(omega * ti), math.cos(omega * ti)) for ti in times]
        # ordinary least squares for y = a + b sin(w t) + c cos(w t) (normal equations)
        ata = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
        aty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(3)]
        mean_y, b, c = solve3(ata, aty)
        amp = math.hypot(b, c)
        phase = math.degrees(math.atan2(c, b)) % 360.0
        ss_res = sum((y - (mean_y + b * math.sin(omega * ti) + c * math.cos(omega * ti))) ** 2 for y, ti in zip(ys, times))
        ss_tot = sum((y - mean_y) ** 2 for y in ys)
        row.update({
            "samples": n,
            "radius_min": round(min(radii), 5), "radius_max": round(max(radii), 5),
            "y_min": round(min(ys), 5), "y_max": round(max(ys), 5), "y_mean": round(mean_y, 5),
            "bob_amplitude": round(amp, 5), "bob_phase_deg": round(phase, 3),
            "bob_r2": round(1.0 - ss_res / ss_tot, 9),
            "angle_t0_deg": round(angles[0], 4), "angle_step_deg": round(((angles[40] - angles[0]) % 360.0) / 40.0, 4),
            "total_rotation_deg_about_gltf_y": round(sum(steps), 5),
            "min_step_deg": round(min(steps), 5), "max_step_deg": round(max(steps), 5),
            "first_last_translation_diff": max(abs(a - b_) for a, b_ in zip(t[0], t[-1])),
            "first_last_quat_diff": quat_diff(q[0], q[-1]),
        })
    sword_rows.append(row)

ext_used = doc.get("extensionsUsed", [])
ext_req = doc.get("extensionsRequired", [])
alpha_modes = sorted({r["alphaMode"] for r in material_rows})
expected_emissive = {name: S.EMISSIVE_STRENGTH[name] for name in S.EMISSIVE_MATS}

# --------------------------------------------------------------------------- checks
t0_angles = sorted(r.get("angle_t0_deg", 0.0) for r in sword_rows)
spacings = [((t0_angles[(i + 1) % 9] - t0_angles[i]) % 360.0) for i in range(9)]


def isclose(a, b, tol):
    return a is not None and abs(a - b) <= tol


checks = {
    "glb_container_v2": magic == b"glTF" and version == 2 and declared == len(blob) and bin_type == 0x004E4942,
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "single_root_bagua_altar": scene_roots == [S.ROOT_EMPTY],
    "root_children_complete_27": len(root_children) == len(S.ROOT_CHILDREN) and root_children == sorted(S.ROOT_CHILDREN),
    "all_mesh_nodes_direct_children_of_root": not parent_mismatch and len(node_tris) == len(S.ROOT_CHILDREN),
    "triangles_match_blend_evaluated": glb_tris == blend_total,
    "triangles_under_30000": glb_tris < 30000,
    "triangles_in_aim_band": 15000 <= glb_tris <= 26000,
    "all_primitives_triangles": prim_modes == {4},
    "flat_shaded_normals_match_faces": flat_mismatch == 0 and min_dot > 0.999,
    "no_textures_images": not doc.get("textures") and not doc.get("images"),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "all_materials_used": len(used_mats) == len(materials) and len(materials) == len(S.MATERIALS),
    "material_names_match": sorted(mat_by_name) == sorted(S.MATERIALS),
    "emissive_materials_and_strengths": set(emissive_names) == set(expected_emissive)
        and all(isclose(mat_by_name[n]["emissiveStrength"], s, 0.05) for n, s in expected_emissive.items()),
    "non_emissive_materials_have_no_emission": all(max(mat_by_name[n]["emissiveFactor"]) == 0.0
                                                   for n in S.MATERIALS if n not in S.EMISSIVE_MATS),
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"}
        and set(ext_req) <= {"KHR_materials_emissive_strength"},
    "no_cameras_skins_lights": not doc.get("cameras") and not doc.get("skins")
        and "KHR_lights_punctual" not in ext_used,
    "one_animation_clip": clip is not None,
    "clip_named_bagua_formation_120f": clip is not None and clip["name"] == S.CLIP_NAME,
    "clip_duration_5p0s_from_t0": clip is not None and isclose(clip["duration_s"], 5.0, 1e-4)
        and all(isclose(c["t_min"], 0.0, 1e-6) and isclose(c["t_max"], 5.0, 1e-4) for c in clip["channels"]),
    "clip_36_channels_121_linear_samples": clip is not None and clip["channel_count"] == 36
        and clip["sample_counts"] == [121] and clip["interpolations"] == ["LINEAR"],
    "clip_targets_3_rings_9_swords_all_paths": clip is not None
        and clip["targets"] == sorted(list(S.SWORD_NAMES) + [r["name"] for r in S.RINGS])
        and clip["paths"] == ["rotation", "scale", "translation"],
    "ring_1_plus_360_deg_about_y": isclose(ring_rows[0].get("total_deg_about_gltf_y"), 360.0, 0.2)
        and isclose(ring_rows[0].get("min_step_deg"), 3.0, 0.02) and isclose(ring_rows[0].get("max_step_deg"), 3.0, 0.02),
    "ring_2_minus_720_deg_about_y": isclose(ring_rows[1].get("total_deg_about_gltf_y"), -720.0, 0.2)
        and isclose(ring_rows[1].get("min_step_deg"), -6.0, 0.02) and isclose(ring_rows[1].get("max_step_deg"), -6.0, 0.02),
    "ring_3_plus_1080_deg_about_y": isclose(ring_rows[2].get("total_deg_about_gltf_y"), 1080.0, 0.2)
        and isclose(ring_rows[2].get("min_step_deg"), 9.0, 0.02) and isclose(ring_rows[2].get("max_step_deg"), 9.0, 0.02),
    "ring_first_equals_last_sample": all(r.get("first_last_quat_diff", 1.0) < 1e-5 for r in ring_rows),
    "rings_stay_centred_on_axis": all(r.get("translation_constant", 1.0) < 1e-5
                                      and isclose(r.get("translation_y"), spec["z"], 1e-4)
                                      for r, spec in zip(ring_rows, S.RINGS)),
    "nine_swords_121_samples": len(sword_rows) == 9 and all(r.get("samples") == 121 for r in sword_rows),
    "swords_orbit_radius_1p500": all(isclose(r.get("radius_min"), 1.5, 0.003) and isclose(r.get("radius_max"), 1.5, 0.003)
                                     for r in sword_rows),
    "swords_height_between_0p95_and_1p15": all(r.get("y_min", 0.0) >= 0.948 and r.get("y_max", 9.0) <= 1.152
                                               for r in sword_rows),
    "swords_mean_height_1p050": all(isclose(r.get("y_mean"), 1.05, 0.002) for r in sword_rows),
    "swords_bob_amplitude_0p100": all(isclose(r.get("bob_amplitude"), 0.10, 0.002) for r in sword_rows),
    "swords_bob_sine_r2_gt_0p999": all(r.get("bob_r2", 0.0) > 0.999 for r in sword_rows),
    "swords_staggered_phases_40deg": all(isclose(((r.get("bob_phase_deg", 0.0) - r["phase_deg"] + 180.0) % 360.0) - 180.0, 0.0, 0.6)
                                        for r in sword_rows),
    "swords_tangent_rotation_360_deg": all(isclose(r.get("total_rotation_deg_about_gltf_y"), 360.0, 0.3)
                                           and isclose(r.get("min_step_deg"), 3.0, 0.05) for r in sword_rows),
    "swords_evenly_spaced_40deg_at_t0": all(isclose(s, 40.0, 0.5) for s in spacings),
    "swords_first_equals_last_sample": all(r.get("first_last_translation_diff", 1.0) < 1e-5
                                           and r.get("first_last_quat_diff", 1.0) < 1e-5 for r in sword_rows),
}

report = {
    "file": os.path.relpath(OUT_PATH, S.PROJECT_ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": doc.get("asset", {}).get("generator"),
    "gltf_version": doc.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "root_children": root_children,
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitives,
    "attributes": sorted({a for s_ in attr_sets for a in s_}),
    "triangles": glb_tris,
    "triangles_blend_evaluated": blend_total,
    "triangle_budget": 30000,
    "materials": material_rows,
    "material_count": len(material_rows),
    "emissive_materials": {n: mat_by_name[n]["emissiveStrength"] for n in emissive_names},
    "textures": len(doc.get("textures", [])),
    "images": len(doc.get("images", [])),
    "animations": [{k: v for k, v in a.items() if k != "channels"} for a in anim_rows],
    "clip_channel_summary": [{"node": c["node"], "path": c["path"], "keys": c["keys"], "interp": c["interpolation"],
                              "t_min": c["t_min"], "t_max": c["t_max"], "first_last_abs_diff": c["first_last_abs_diff"]}
                             for c in (clip["channels"] if clip else [])],
    "ring_rotation_readback": ring_rows,
    "sword_orbit_readback": sword_rows,
    "sword_angle_spacings_t0_deg": [round(s, 4) for s in spacings],
    "extensionsUsed": ext_used,
    "extensionsRequired": ext_req,
    "alpha_modes": alpha_modes,
    "bounds_gltf_y_up_min": [round(v, 5) for v in min_b],
    "bounds_gltf_y_up_max": [round(v, 5) for v in max_b],
    "bounds_gltf_blender_z_up_min": [round(min_b[0], 5), round(-max_b[2], 5), round(min_b[1], 5)],
    "bounds_gltf_blender_z_up_max": [round(max_b[0], 5), round(-min_b[2], 5), round(max_b[1], 5)],
    "flat_shading": {"triangles_checked": flat_checked, "normal_vertex_mismatches": flat_mismatch,
                     "min_normal_dot": round(min_dot, 6)},
    "node_triangles": dict(sorted(node_tris.items())),
    "node_materials": node_mats,
    "notes": [
        "Only the BaguaAltar collection (root empty + 27 meshes) is exported; Studio lights, cameras, world and backdrop never leave scene.blend.",
        "Blender's +Z rotation maps to rotation about glTF +Y with the same sign after the Y-up conversion, so the signed per-step quaternion sums are +360, -720 and +1080 degrees for rings 1..3.",
        "All 12 animated objects carry 121-sample translation, rotation and scale channels in ONE clip because force sampling is on, optimisation is off and the exporter slides time to zero (t = 0..5.0 s).",
        "The compositor glare (Bloom + Fog Glow) is Cycles-only; Model Room substitutes its own bloom (viewer.bloom / bloomThreshold in model.json).",
    ],
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(S.ASSETS_DIR, exist_ok=True)
with open(S.GLB_REPORT_PATH, "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", OUT_PATH, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "prims", primitives, "tris", glb_tris,
      "blend tris", blend_total, "materials", report["material_count"], "animations", len(anim_rows))
print("GLB bounds y-up", report["bounds_gltf_y_up_min"], report["bounds_gltf_y_up_max"])
print("GLB rings", [(r["name"], r.get("total_deg_about_gltf_y")) for r in ring_rows])
print("GLB swords radius", round(min(r.get("radius_min", 0) for r in sword_rows), 5), round(max(r.get("radius_max", 0) for r in sword_rows), 5),
      "y", round(min(r.get("y_min", 0) for r in sword_rows), 5), round(max(r.get("y_max", 0) for r in sword_rows), 5),
      "amp", round(min(r.get("bob_amplitude", 0) for r in sword_rows), 5), round(max(r.get("bob_amplitude", 0) for r in sword_rows), 5))
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
