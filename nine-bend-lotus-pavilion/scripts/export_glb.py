"""Headless export of Nine-Bend Lotus Pavilion to a viewer-friendly animated GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

glTF cannot carry Geometry Nodes, live Booleans, Follow Path constraints or
F-curve cycles, so this exporter prepares IN-MEMORY stand-ins before exporting:

  * `Lotus_Leaves` / `Lotus_Flowers`: the 40 + 12 depsgraph instances are baked
    into two snapshot meshes that take the canonical node names. The two live
    Geometry Nodes modifiers stay untouched in scene.blend;
  * `MoonGate_Wall`: exported through `export_apply=True`, i.e. as the evaluated
    Exact-Boolean mesh; the live modifier stays in scene.blend;
  * `Koi_1..8`: the Follow Path evaluation is sampled on every frame 1..121 at
    24 fps into location + quaternion keys (world space, parented to the root
    empty) and pushed to eight NLA tracks all named `Koi_Swim_120f`, which the
    glTF exporter merges into ONE 120-interval clip over the 8 koi nodes. All
    eight nodes reference the single shared 114-triangle koi mesh.

The written GLB is read back from disk (JSON + BIN chunks parsed with struct),
validated and summarised into assets/glb_report.json; the script exits non-zero
on any failed check.
"""
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIP_NAME = "Koi_Swim_120f"
FRAME_START, FRAME_END = 1, 121
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_PATH = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
scene.frame_set(FRAME_START)
view_layer.update()

coll = bpy.data.collections.get("LotusPavilion")
guides = bpy.data.collections.get("Guides")
root = bpy.data.objects.get("LotusPavilion")
if coll is None or root is None or root.type != "EMPTY":
    raise SystemExit("LotusPavilion collection / root empty missing")
non_mesh = [o for o in coll.all_objects if o.type not in ("MESH", "EMPTY")]
if non_mesh:
    raise SystemExit(f"unexpected non-mesh objects in LotusPavilion: {[(o.name, o.type) for o in non_mesh]}")
empties = [o for o in coll.all_objects if o.type == "EMPTY"]
if len(empties) != 1 or empties[0] is not root:
    raise SystemExit(f"expected only the LotusPavilion root empty, found {[e.name for e in empties]}")
for required in ("Base_Plinth", "Base_Kerb", "Water", "Garden_Bed", "MoonGate_Wall", "MoonGate_Coping",
                 "Pavilion_Roof_Lower", "Pavilion_Roof_Upper", "Pavilion_Columns", "Pavilion_Finial",
                 "Lotus_Leaves", "Lotus_Flowers", "Koi_1", "Koi_8", "Bridge_Seg_1", "Bridge_Seg_9"):
    if bpy.data.objects.get(required) is None:
        raise SystemExit(f"expected object {required} is missing")

SOURCE_MESHES = [o for o in coll.all_objects if o.type == "MESH"]
STATIC_EXPORT = [o for o in SOURCE_MESHES if o.name not in ("Lotus_Leaves", "Lotus_Flowers")]
expected_child_names = {o.name for o in SOURCE_MESHES}
KOI_NAMES = [f"Koi_{k}" for k in range(1, 9)]
GN_NAMES = ("Lotus_Leaves", "Lotus_Flowers")

# --------------------------------------------------------------------------- evaluated triangle census (source of truth)
dg = bpy.context.evaluated_depsgraph_get()
dg.update()


def eval_tris(obj):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


blend_breakdown = {}
gn_instances = {}
for obj in SOURCE_MESHES:
    if obj.name in GN_NAMES:
        n_inst, tris = 0, 0
        for inst in dg.object_instances:
            if inst.is_instance and inst.parent is not None and inst.parent.original.name == obj.name:
                me = inst.object.data
                me.calc_loop_triangles()
                tris += len(me.loop_triangles)
                n_inst += 1
        blend_breakdown[obj.name] = tris
        gn_instances[obj.name] = (n_inst, tris)
    else:
        blend_breakdown[obj.name] = eval_tris(obj)
blend_tris = sum(blend_breakdown.values())
koi_tris = blend_breakdown["Koi_1"]
print(f"BLEND evaluated triangles: total {blend_tris}, GN instances {gn_instances}, koi {koi_tris} each")
if gn_instances["Lotus_Leaves"][0] != 40 or gn_instances["Lotus_Flowers"][0] != 12:
    raise SystemExit(f"expected 40 leaves + 12 flowers, got {gn_instances}")

# --------------------------------------------------------------------------- (1) realise GN instances into snapshot meshes
snapshot_objs = []
for src_name in GN_NAMES:
    src = bpy.data.objects[src_name]
    rows = []
    for inst in dg.object_instances:
        if not (inst.is_instance and inst.parent is not None and inst.parent.original.name == src_name):
            continue
        me = inst.object.data
        mw = inst.matrix_world.copy()
        slot_names = [m.name for m in me.materials]
        key = (inst.object.name, tuple(round(v, 5) for v in mw.translation))
        rows.append((key, mw, slot_names, [tuple(v.co) for v in me.vertices],
                     [(tuple(p.vertices), p.material_index) for p in me.polygons]))
    rows.sort(key=lambda r: r[0])
    verts, faces, fmat, mats = [], [], [], []
    for _key, mw, slot_names, local_verts, polys in rows:
        base = len(verts)
        for co in local_verts:
            p = mw @ Vector(co)
            verts.append((p.x, p.y, p.z))
        for vids, mi in polys:
            mname = slot_names[mi]
            if mname not in mats:
                mats.append(mname)
            faces.append(tuple(base + vi for vi in vids))
            fmat.append(mats.index(mname))
    me = bpy.data.meshes.new(src_name + "_Realized")
    me.from_pydata(verts, [], faces)
    for mname in mats:
        me.materials.append(bpy.data.materials[mname])
    for poly, mi in zip(me.polygons, fmat):
        poly.material_index = mi
        poly.use_smooth = False
    me.update()
    # remove the live object from the export session only; the snapshot takes its name
    src_mesh_backup = src.data
    src_mesh_backup.name = src_name + "_LiveDomain"
    bpy.data.objects.remove(src, do_unlink=True)
    snap = bpy.data.objects.new(src_name, me)
    scene.collection.objects.link(snap)
    snap.parent = root
    snapshot_objs.append(snap)
    print(f"REALISED {src_name}: {len(rows)} instances, {len(faces)} tris, materials {mats}")

# --------------------------------------------------------------------------- (2) sample koi Follow Path evaluation 1..121
scene.frame_set(FRAME_START)
view_layer.update()
koi_samples = {n: [] for n in KOI_NAMES}
for f in range(FRAME_START, FRAME_END + 1):
    scene.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    for n in KOI_NAMES:
        koi_samples[n].append(bpy.data.objects[n].evaluated_get(dg).matrix_world.copy())
scene.frame_set(FRAME_START)
view_layer.update()

# frame 121 matrix must equal frame 1 exactly for every koi (loop closure of the constraint)
max_loop_diff = 0.0
for n in KOI_NAMES:
    a, b = koi_samples[n][0], koi_samples[n][-1]
    for r in range(4):
        for c in range(4):
            max_loop_diff = max(max_loop_diff, abs(a[r][c] - b[r][c]))
print(f"Follow Path loop closure frame 1 vs 121: max matrix element diff {max_loop_diff:.3e}")
if max_loop_diff > 1e-6:
    raise SystemExit("koi Follow Path evaluation does not close the 120-frame loop")

for n in KOI_NAMES:
    obj = bpy.data.objects[n]
    obj.constraints.clear()
    obj.animation_data_clear()
    obj.rotation_mode = "QUATERNION"
    prev_q = None
    for i, mw in enumerate(koi_samples[n]):
        loc, rot, _scl = mw.decompose()
        if prev_q is not None and rot.dot(prev_q) < 0.0:
            rot.negate()
        prev_q = rot.copy()
        obj.location = loc
        obj.rotation_quaternion = rot
        obj.keyframe_insert("location", frame=FRAME_START + i)
        obj.keyframe_insert("rotation_quaternion", frame=FRAME_START + i)
    obj.location, obj.rotation_quaternion = (0, 0, 0), (1, 0, 0, 0)
    act = obj.animation_data.action
    act.name = f"{n}_Swim"
    for layer in act.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
    obj.animation_data.action = None
    track = obj.animation_data.nla_tracks.new()
    track.name = CLIP_NAME
    strip = track.strips.new(CLIP_NAME, FRAME_START, act)
    strip.action_slot = act.slots[0]
    track.mute = False
print("BAKED koi transform channels into NLA tracks:", CLIP_NAME)

# --------------------------------------------------------------------------- (3) export selection
export_objs = [root] + STATIC_EXPORT + snapshot_objs
for obj in scene.objects:
    obj.select_set(False)
for obj in scene.objects:
    if obj.type in ("MESH", "EMPTY", "CURVE"):
        obj.hide_viewport = False
for obj in export_objs:
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
view_layer.objects.active = root
scene.frame_set(FRAME_START)

bpy.ops.export_scene.gltf(
    filepath=OUT_PATH,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="NLA_TRACKS",
    export_merge_animation="NLA_TRACK",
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
print("EXPORTED", OUT_PATH, "bytes", os.path.getsize(OUT_PATH))

# --------------------------------------------------------------------------- (4) read the GLB back from disk
with open(OUT_PATH, "rb") as fh:
    blob = fh.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
if magic != b"glTF" or version != 2 or length != len(blob):
    raise SystemExit("not a valid glTF 2.0 binary")
json_len, json_type = struct.unpack_from("<II", blob, 12)
gltf = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
BIN = blob[28 + json_len:28 + json_len + bin_len]

COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(idx):
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride", size * n)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * n, BIN, start + i * stride)
        out.append(vals[0] if n == 1 else vals)
    return out


nodes = gltf.get("nodes", [])
meshes = gltf.get("meshes", [])
materials = gltf.get("materials", [])
node_index = {n.get("name"): i for i, n in enumerate(nodes)}
scene_roots = [nodes[i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]]
root_node = next((n for n in nodes if n.get("name") == "LotusPavilion"), None)
root_children = sorted(nodes[i].get("name", "?") for i in (root_node.get("children", []) if root_node else []))


def node_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]),
                       (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sc = node.get("scale", [1.0, 1.0, 1.0])
    return (Matrix.Translation(Vector(t))
            @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
            @ Matrix.Diagonal((sc[0], sc[1], sc[2], 1.0)))


parent_of = {}
for i, node in enumerate(nodes):
    for c in node.get("children", []):
        parent_of[c] = i


def node_world(i, override=None):
    m = (override or {}).get(i, node_local_matrix(nodes[i]))
    while i in parent_of:
        i = parent_of[i]
        m = node_local_matrix(nodes[i]) @ m
    return m


# ---- animation census
animations = gltf.get("animations", [])
anim_rows = []
channel_first_last = {}
for anim in animations:
    paths = {}
    keys = set()
    interps = set()
    t0, t1 = float("inf"), float("-inf")
    rows = []
    chans = []
    for ch in anim["channels"]:
        samp = anim["samplers"][ch["sampler"]]
        times = read_accessor(samp["input"])
        vals = read_accessor(samp["output"])
        tgt = ch["target"]
        node_name = nodes[tgt["node"]].get("name")
        path = tgt["path"]
        paths[path] = paths.get(path, 0) + 1
        keys.add(len(times))
        interps.add(samp.get("interpolation", "LINEAR"))
        t0, t1 = min(t0, min(times)), max(t1, max(times))
        rows.append({"node": node_name, "path": path, "keys": len(times), "interpolation": samp.get("interpolation", "LINEAR")})
        if path == "translation":
            delta = max(abs(a - b) for a, b in zip(vals[0], vals[-1]))
        elif path == "rotation":
            a, b = vals[0], vals[-1]
            dot = abs(sum(x * y for x, y in zip(a, b)))
            delta = 1.0 - min(1.0, dot)
        else:
            delta = max(max(abs(x - 1.0) for x in v) for v in vals) if path == "scale" else 0.0
        chans.append({"node": node_name, "path": path, "first_last_delta": delta})
        channel_first_last[(node_name, path)] = (vals, times)
    anim_rows.append({"name": anim.get("name"), "channels": len(anim["channels"]), "channel_paths": paths,
                      "samplers": len(anim["samplers"]), "keys_per_channel": sorted(keys),
                      "interpolation": sorted(interps), "time_start_s": round(t0, 6), "time_end_s": round(t1, 6),
                      "duration_s": round(t1 - t0, 6), "channels_detail": chans})

clip = anim_rows[0] if len(anim_rows) == 1 else None
koi_clip = {"translation": {}, "rotation": {}}
max_koi_step = 0.0
max_koi_travel = 0.0
max_quat_step = 0.0
max_rot_loop_err = 0.0
max_loc_loop_err = 0.0
quat_continuous = True
if clip is not None:
    for path_name in ("translation", "rotation"):
        for n in KOI_NAMES:
            vals, times = channel_first_last[(n, path_name)]
            koi_clip[path_name][n] = vals
    for n in KOI_NAMES:
        tv = koi_clip["translation"][n]
        rv = koi_clip["rotation"][n]
        max_loc_loop_err = max(max_loc_loop_err, max(abs(a - b) for a, b in zip(tv[0], tv[-1])))
        dot = abs(sum(a * b for a, b in zip(rv[0], rv[-1])))
        max_rot_loop_err = max(max_rot_loop_err, 1.0 - min(1.0, dot))
        steps = [math.dist(tv[i], tv[i + 1]) for i in range(len(tv) - 1)]
        max_koi_step = max(max_koi_step, max(steps))
        travel = sum(steps)
        max_koi_travel = max(max_koi_travel, travel)
        # The exporter canonicalises quaternion signs (w >= 0), so continuity is
        # measured as the per-frame angular step between orientations (|dot|).
        for i in range(1, len(rv)):
            dot = min(1.0, abs(sum(a * b for a, b in zip(rv[i - 1], rv[i]))))
            ang = 2.0 * math.acos(dot)
            max_quat_step = max(max_quat_step, ang)
            if ang > math.radians(25.0):
                quat_continuous = False

# ---- static census: triangles, materials, bounds, flat normals
glb_tris = 0
unique_tris = 0
primitive_count = 0
prim_modes = set()
attrs_used = set()
node_tris, node_mats, node_mesh_idx = {}, {}, {}
used_materials = set()
bounds_min = [float("inf")] * 3
bounds_max = [float("-inf")] * 3
flat_mismatches, flat_checked = 0, 0
min_dot = 1.0
for mi, mesh in enumerate(meshes):
    for prim in mesh["primitives"]:
        idx = read_accessor(prim["indices"]) if "indices" in prim else None
        unique_tris += (len(idx) // 3) if idx is not None else (gltf["accessors"][prim["attributes"]["POSITION"]]["count"] // 3)

for ni, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    override = None
    if node.get("name") in KOI_NAMES and clip is not None:
        t = koi_clip["translation"][node["name"]][0]
        q = koi_clip["rotation"][node["name"]][0]
        override = {ni: Matrix.Translation(Vector(t)) @ Quaternion((q[3], q[0], q[1], q[2])).to_matrix().to_4x4()}
    world = node_world(ni, override)
    ntris = 0
    mats_here = set()
    node_mesh_idx[node["name"]] = node["mesh"]
    for prim in mesh["primitives"]:
        primitive_count += 1
        prim_modes.add(prim.get("mode", 4))
        attrs = prim["attributes"]
        attrs_used.update(attrs.keys())
        pos = read_accessor(attrs["POSITION"])
        nrm = read_accessor(attrs["NORMAL"])
        idx = read_accessor(prim["indices"])
        ntris += len(idx) // 3
        if "material" in prim:
            used_materials.add(prim["material"])
            mats_here.add(materials[prim["material"]].get("name"))
        for p in pos:
            wp = world @ Vector(p)
            for k in range(3):
                bounds_min[k] = min(bounds_min[k], wp[k])
                bounds_max[k] = max(bounds_max[k], wp[k])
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
                    flat_mismatches += 1
    glb_tris += ntris
    node_tris[node.get("name", "?")] = ntris
    node_mats[node.get("name", "?")] = sorted(mats_here)

emissive = []
for m in materials:
    ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
    if max(ef) > 0.0:
        ext = m.get("extensions", {}).get("KHR_materials_emissive_strength", {})
        emissive.append({"name": m.get("name"), "emissiveFactor": [round(v, 4) for v in ef],
                         "strength": round(ext.get("emissiveStrength", 1.0), 4)})
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
ext_used = gltf.get("extensionsUsed", [])
ext_req = gltf.get("extensionsRequired", [])
blend_bounds_min = [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)]
blend_bounds_max = [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)]

# expected GN snapshot triangles
leaf_expected = gn_instances["Lotus_Leaves"][1]
flower_expected = gn_instances["Lotus_Flowers"][1]
koi_meshes = {node_mesh_idx.get(n) for n in KOI_NAMES}
expected_children = expected_child_names
clip_channels = clip["channels_detail"] if clip else []

checks = {
    "glb_magic_v2": magic == b"glTF" and version == 2 and length == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "triangles_match_blend": glb_tris == blend_tris,
    "under_35k": glb_tris < 35000,
    "single_root_lotus_pavilion": scene_roots == ["LotusPavilion"],
    "root_children_complete": len(root_children) == len(expected_children) and set(root_children) == expected_children,
    "no_studio_or_curve_objects": all(n.get("name") not in ("Koi_Path", "Guides", "Lotus_Keepout", "MoonGate_Cutter")
                                      and not n.get("name", "").startswith("Studio") and not n.get("name", "").startswith("Light_")
                                      for n in nodes),
    "no_textures_images": not gltf.get("textures") and not gltf.get("images"),
    "no_cameras_skins_lights": (not gltf.get("cameras") and not gltf.get("skins")
                                and "KHR_lights_punctual" not in ext_used),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"},
    "emissive_lantern_present": any(e["name"] == "Lantern_Glow" and e["strength"] > 1.0 for e in emissive),
    "all_materials_used": len(used_materials) == len(materials),
    "triangles_only": prim_modes == {4},
    "flat_shading_normals": flat_mismatches == 0 and min_dot > 0.999,
    "lotus_leaves_realised": node_tris.get("Lotus_Leaves") == leaf_expected and gn_instances["Lotus_Leaves"][0] == 40,
    "lotus_flowers_realised": node_tris.get("Lotus_Flowers") == flower_expected and gn_instances["Lotus_Flowers"][0] == 12,
    "moongate_boolean_mesh_exported": node_tris.get("MoonGate_Wall") == blend_breakdown["MoonGate_Wall"]
                                       and node_tris.get("MoonGate_Wall", 0) > 12,
    "koi_share_one_mesh": len(koi_meshes) == 1 and None not in koi_meshes and node_tris.get("Koi_1") == koi_tris,
    "koi_8_nodes": all(n in node_tris for n in KOI_NAMES) and len([n for n in nodes if n.get("mesh") == next(iter(koi_meshes))]) == 8,
    "one_clip_named_koi_swim_120f": clip is not None and clip["name"] == CLIP_NAME,
    "clip_channels_location_rotation_8_koi": (clip is not None and clip["channel_paths"].get("translation") == 8
                                             and clip["channel_paths"].get("rotation") == 8
                                             and set(clip["channel_paths"]) <= {"translation", "rotation", "scale"}
                                             and sorted({c["node"] for c in clip_channels}) == sorted(KOI_NAMES)
                                             and all(c["first_last_delta"] < 1e-5 for c in clip_channels if c["path"] == "scale")),
    "clip_121_linear_keys_5s": (clip is not None and clip["keys_per_channel"] == [121] and clip["interpolation"] == ["LINEAR"]
                                 and abs(clip["time_start_s"]) < 1e-6 and abs(clip["time_end_s"] - 5.0) < 1e-5),
    "clip_loop_closure_translation": clip is not None and max_loc_loop_err < 1e-6,
    "clip_loop_closure_rotation": clip is not None and max_rot_loop_err < 1e-6,
    "clip_non_trivial_motion": clip is not None and max_koi_step > 1e-4 and max_koi_travel > 1.0 and quat_continuous,
}

report = {
    "file": "model.glb",
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": gltf.get("asset", {}).get("generator"),
    "gltf_version": gltf.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "root_children": root_children,
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitive_count,
    "primitive_modes": sorted(prim_modes),
    "attributes": sorted(attrs_used),
    "triangles": glb_tris,
    "unique_mesh_triangles": unique_tris,
    "triangles_blend_evaluated": blend_tris,
    "gn_instances": {k: {"instances": v[0], "triangles": v[1]} for k, v in gn_instances.items()},
    "koi_triangles_each": koi_tris,
    "materials": len(materials),
    "materials_used_by_primitives": len(used_materials),
    "material_names": sorted(m.get("name", "?") for m in materials),
    "emissive_materials": emissive,
    "textures": len(gltf.get("textures", [])),
    "images": len(gltf.get("images", [])),
    "animations": len(animations),
    "cameras": len(gltf.get("cameras", [])),
    "skins": len(gltf.get("skins", [])),
    "extensionsUsed": ext_used,
    "extensionsRequired": ext_req,
    "alpha_modes": alpha_modes,
    "bounds_gltf_y_up_min": [round(v, 5) for v in bounds_min],
    "bounds_gltf_y_up_max": [round(v, 5) for v in bounds_max],
    "bounds_blender_z_up_min": blend_bounds_min,
    "bounds_blender_z_up_max": blend_bounds_max,
    "flat_shading": {"triangles_checked": flat_checked, "mismatches": flat_mismatches, "min_normal_dot": round(min_dot, 6)},
    "animation_rows": anim_rows,
    "koi_clip": {
        "name": CLIP_NAME if clip else None,
        "channels": clip["channels"] if clip else 0,
        "keys_per_channel": clip["keys_per_channel"] if clip else [],
        "duration_s": clip["duration_s"] if clip else None,
        "max_location_loop_error": round(max_loc_loop_err, 9),
        "max_rotation_loop_error_1_minus_abs_dot": round(max_rot_loop_err, 9),
        "max_step_m": round(max_koi_step, 6),
        "quaternion_path_continuous": quat_continuous,
        "max_quaternion_step_deg": round(math.degrees(max_quat_step), 4),
        "lap_travel_m": round(max_koi_travel, 4),
        "rotation_loop_note": "each koi completes one 360-degree lap per 120-frame loop, so its continuous quaternion path ends on the same orientation (|dot(q_first, q_last)| = 1)",
        "feet_per_koi_frame1": {n: [round(v, 5) for v in koi_clip["translation"][n][0]] for n in KOI_NAMES} if clip else {},
    },
    "node_triangles": dict(sorted(node_tris.items())),
    "blend_triangle_breakdown": dict(sorted(blend_breakdown.items())),
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", OUT_PATH, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "materials", report["materials"],
      "triangles", glb_tris, "blend tris", blend_tris, "animations", report["animations"])
print("GLB bounds (Blender Z-up, m)", blend_bounds_min, blend_bounds_max)
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
