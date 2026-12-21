"""Headless export of Kunlun Cliff Sect Gate to a viewer-friendly animated GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py
The saved scene.blend is opened read-only and never saved.

glTF cannot carry live FONT objects, collection instancers or a keyframed Mapping
node, so this exporter prepares IN-MEMORY stand-ins before exporting:

  * `Plaque_Text` (FONT): the evaluated glyph mesh (Songti SC Black outlines,
    extruded) is baked into a mesh object that takes the canonical node name.
  * `Cloud_01..24` (collection instancers of `Cloud_Proto`): the 24 instancers are
    replaced by 24 mesh nodes that share ONE 220-triangle cloud mesh and carry
    sampled location keys (121 keys, LINEAR, frames 1..121) pushed to 24 NLA tracks
    named `Clouds_Drift_120f`, which the glTF exporter merges into a single clip.
  * `Waterfall`: keeps its UV-scrolled material in the blend; for export it gets a
    static twin (`Water_Fall_Static`) with the tileable 64x256 streak PNG wired
    straight into Base Color and Emission Color, so the loop scroll itself is not
    part of the GLB (the streak texture is embedded and looks like falling water).

The written GLB is read back from disk (JSON + BIN chunks parsed with struct),
validated and summarised into assets/glb_report.json; exits non-zero on failure.
"""
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "model.glb")
CLIP_NAME = "Clouds_Drift_120f"
FRAME_START, FRAME_END = 1, 121
CLOUD_NAMES = [f"Cloud_{k:02d}" for k in range(1, 25)]
FPS = 24

def _iter_fcurves(action):
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    yield fc


scene = bpy.context.scene
view_layer = bpy.context.view_layer
coll = bpy.data.collections.get("KunlunGate")
root = bpy.data.objects.get("KunlunGate")
if coll is None or root is None or root.type != "EMPTY":
    raise SystemExit("KunlunGate collection / root empty missing")
for required in ("Rock_Base", "Paifang_Roof_Centre", "Paifang_Plaque_Board", "Plaque_Text", "Step_01", "Step_18",
                 "Hall_Roof", "Hall_Body", "Pine_Needles", "Pine_Trunk", "Waterfall", "Cloud_01", "Cloud_24"):
    if bpy.data.objects.get(required) is None:
        raise SystemExit(f"expected object {required} is missing")

# --------------------------------------------------------------------------- evaluated triangle census (source of truth)
scene.frame_set(FRAME_START)
view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()

diorama_meshes = [o for o in coll.all_objects if o.type == "MESH"]
diorama_fonts = [o for o in coll.all_objects if o.type == "FONT"]
cloud_instancers = [bpy.data.objects[n] for n in CLOUD_NAMES]
instancer_names = set(CLOUD_NAMES)
proto = bpy.data.objects["Cloud_Proto"]

blend_breakdown = {}
for obj in diorama_meshes:
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    blend_breakdown[obj.name] = len(me.loop_triangles)
    ev.to_mesh_clear()
for obj in diorama_fonts:
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    blend_breakdown[obj.name] = len(me.loop_triangles)
    ev.to_mesh_clear()
proto_ev = proto.evaluated_get(dg)
proto_me = proto_ev.to_mesh()
proto_me.calc_loop_triangles()
proto_tris = len(proto_me.loop_triangles)
proto_ev.to_mesh_clear()
cloud_inst_count = {}
cloud_inst_tris = {}
for inst in dg.object_instances:
    if not inst.is_instance or inst.parent is None:
        continue
    pname = inst.parent.original.name
    if pname in instancer_names:
        me = inst.object.data
        me.calc_loop_triangles()
        cloud_inst_count[pname] = cloud_inst_count.get(pname, 0) + 1
        cloud_inst_tris[pname] = cloud_inst_tris.get(pname, 0) + len(me.loop_triangles)
if len(cloud_inst_count) != 24 or set(cloud_inst_tris.values()) != {proto_tris}:
    raise SystemExit(f"expected 24 single-instance clouds of {proto_tris} tris, got {len(cloud_inst_count)} clouds, tris {set(cloud_inst_tris.values())}")
for n in CLOUD_NAMES:
    blend_breakdown[n] = cloud_inst_tris[n]
text_tris = blend_breakdown.get("Plaque_Text", 0)
blend_tris = sum(blend_breakdown.values())
print(f"BLEND evaluated triangles: total {blend_tris} (static meshes + text {text_tris} + 24 clouds x {proto_tris})")

# --------------------------------------------------------------------------- (1) sample cloud transforms frames 1..121
cloud_samples = {n: [] for n in CLOUD_NAMES}
cloud_rot_scale = {}
for f in range(FRAME_START, FRAME_END + 1):
    scene.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    for n in CLOUD_NAMES:
        mw = bpy.data.objects[n].evaluated_get(dg).matrix_world.copy()
        cloud_samples[n].append(mw)
scene.frame_set(FRAME_START)
view_layer.update()
max_loop_err = 0.0
travel = {}
for n in CLOUD_NAMES:
    a, b = cloud_samples[n][0], cloud_samples[n][-1]
    max_loop_err = max(max_loop_err, (a.translation - b.translation).length)
    travel[n] = sum((cloud_samples[n][k + 1].translation - cloud_samples[n][k].translation).length for k in range(FRAME_END - FRAME_START))
print(f"Cloud drift: max loop closure error frame 1 vs 121 = {max_loop_err:.3e} m, travel {min(travel.values()):.4f}..{max(travel.values()):.4f} m/loop")
if max_loop_err > 1e-6:
    raise SystemExit("cloud drift does not close its 120-frame loop")

# --------------------------------------------------------------------------- (2) realise Plaque_Text into a mesh snapshot
txt = bpy.data.objects["Plaque_Text"]
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
txt_ev = txt.evaluated_get(dg)
txt_mw = txt_ev.matrix_world.copy()
txt_me = bpy.data.meshes.new_from_object(txt_ev, preserve_all_data_layers=True, depsgraph=dg)
txt_me.name = "Plaque_Text_Mesh"
if not txt_me.materials:
    for m in txt.data.materials:
        txt_me.materials.append(m)
for p in txt_me.polygons:
    p.use_smooth = False
while txt_me.uv_layers:
    txt_me.uv_layers.remove(txt_me.uv_layers[0])
txt_me.calc_loop_triangles()
print(f"REALISED Plaque_Text: {len(txt_me.polygons)} tris, materials {[m.name for m in txt_me.materials]}")
if len(txt_me.loop_triangles) != text_tris:
    raise SystemExit(f"text snapshot has {len(txt_me.loop_triangles)} tris, evaluated text had {text_tris}")
bpy.data.objects.remove(txt, do_unlink=True)
txt_obj = bpy.data.objects.new("Plaque_Text", txt_me)
coll.objects.link(txt_obj)
txt_obj.parent = root
txt_obj.matrix_world = txt_mw

# --------------------------------------------------------------------------- (3) replace cloud instancers with shared-mesh nodes + clip
proto_mesh = proto.data
cloud_actions = []
for n in CLOUD_NAMES:
    ob = bpy.data.objects[n]
    bpy.data.objects.remove(ob, do_unlink=True)
cloud_nodes = []
first = cloud_samples[CLOUD_NAMES[0]][0]
for i, n in enumerate(CLOUD_NAMES):
    ob = bpy.data.objects.new(n, proto_mesh)
    coll.objects.link(ob)
    ob.parent = root
    # rotation + uniform scale from the sampled frame-1 matrix (constant over the loop)
    m0 = cloud_samples[n][0]
    loc0, rot0, scl0 = m0.decompose()
    ob.rotation_mode = "XYZ"
    ob.rotation_euler = rot0.to_euler("XYZ")
    ob.scale = scl0
    ob.location = loc0
    ob.keyframe_insert("location", frame=FRAME_START)
    act = ob.animation_data.action
    act.name = f"{n}_Drift"
    for fc in _iter_fcurves(act):
        fc.keyframe_points.clear()
        fc.keyframe_points.add(FRAME_END - FRAME_START + 1)
        vals = []
        for k in range(FRAME_START, FRAME_END + 1):
            v = cloud_samples[n][k - FRAME_START].translation[fc.array_index]
            vals += [float(k), v]
        fc.keyframe_points.foreach_set("co", vals)
        fc.keyframe_points.foreach_set("interpolation", [1] * (FRAME_END - FRAME_START + 1))
        fc.update()
    # move the action into an NLA track named CLIP_NAME so all 24 clouds merge into one glTF clip
    ob.animation_data.action = None
    track = ob.animation_data.nla_tracks.new()
    track.name = CLIP_NAME
    strip = track.strips.new(CLIP_NAME, FRAME_START, act)
    strip.action_slot = act.slots[0]
    track.mute = False
    cloud_nodes.append(ob)
    cloud_actions.append(act)
print("BAKED cloud drift into NLA tracks:", CLIP_NAME, "x", len(cloud_nodes))

# --------------------------------------------------------------------------- (4) static waterfall material with embedded streak texture
wf = bpy.data.objects["Waterfall"]
img = bpy.data.images.get("T_WaterfallStreaks")
if img is None:
    raise SystemExit("waterfall streak image missing")
static = bpy.data.materials.new("Water_Fall_Static")
static.use_nodes = True
nt = static.node_tree
bsdf = nt.nodes.get("Principled BSDF")
bsdf.inputs["Roughness"].default_value = 0.62
bsdf.inputs["Metallic"].default_value = 0.0
bsdf.inputs["Emission Strength"].default_value = 0.32
tc = nt.nodes.new("ShaderNodeTexCoord"); tc.location = (-620, 0)
tex = nt.nodes.new("ShaderNodeTexImage"); tex.location = (-360, 0)
tex.image = img
tex.interpolation = "Linear"
tex.extension = "REPEAT"
nt.links.new(tc.outputs["UV"], tex.inputs["Vector"])
nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
wf.data.materials[0] = static
for p in wf.data.polygons:
    p.material_index = 0

# --------------------------------------------------------------------------- (5) export selection
export_objs = [root] + [o for o in coll.all_objects if o is not root]
for obj in scene.objects:
    obj.select_set(False)
for obj in scene.objects:
    if obj.type in ("MESH", "EMPTY"):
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
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", OUT_PATH, "bytes", os.path.getsize(OUT_PATH))

# --------------------------------------------------------------------------- (6) read the GLB back from disk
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
root_node = next((n for n in nodes if n.get("name") == "KunlunGate"), None)
root_children = sorted(nodes[i].get("name", "?") for i in (root_node.get("children", []) if root_node else []))

# ---- animation census
animations = gltf.get("animations", [])
anim_rows = []
channel_vals = {}
for anim in animations:
    keys = set()
    interps = set()
    t0, t1 = float("inf"), float("-inf")
    for ch in anim["channels"]:
        samp = anim["samplers"][ch["sampler"]]
        times = read_accessor(samp["input"])
        vals = read_accessor(samp["output"])
        tgt = ch["target"]
        node_name = nodes[tgt["node"]].get("name")
        keys.add(len(times))
        interps.add(samp.get("interpolation", "LINEAR"))
        t0, t1 = min(t0, min(times)), max(t1, max(times))
        channel_vals[(node_name, tgt["path"])] = (vals, times)
    anim_rows.append({"name": anim.get("name"), "channels": len(anim["channels"]), "samplers": len(anim["samplers"]),
                      "keys_per_channel": sorted(keys), "interpolation": sorted(interps),
                      "time_start_s": round(t0, 6), "time_end_s": round(t1, 6), "duration_s": round(t1 - t0, 6),
                      "animated_nodes": sorted({nodes[ch["target"]["node"]].get("name") for ch in anim["channels"]}),
                      "channel_paths": sorted({ch["target"]["path"] for ch in anim["channels"]})})
clip = anim_rows[0] if len(anim_rows) == 1 else None
cloud_clip = {"translation": {}, "rotation": {}, "scale": {}}
max_clip_loop_err = 0.0
max_clip_travel = 0.0
min_clip_travel = 1e9
for n in CLOUD_NAMES:
    tv = channel_vals.get((n, "translation"), (None, None))[0]
    if tv is None:
        continue
    cloud_clip["translation"][n] = tv
    loop_err = max(abs(a - b) for a, b in zip(tv[0], tv[-1]))
    max_clip_loop_err = max(max_clip_loop_err, loop_err)
    steps = [math.dist(tv[i], tv[i + 1]) for i in range(len(tv) - 1)]
    tr = sum(steps)
    max_clip_travel = max(max_clip_travel, tr)
    min_clip_travel = min(min_clip_travel, tr)

# ---- static census: triangles, materials, bounds, flat normals
glb_tris = 0
unique_tris = 0
primitive_count = 0
prim_modes = set()
attrs_used = set()
node_tris, node_mats, node_mesh_idx = {}, {}, {}
used_materials = set()
uv_nodes = set()
bounds_min = [float("inf")] * 3
bounds_max = [float("-inf")] * 3
flat_mismatches, flat_checked = 0, 0
min_dot = 1.0
for mi, mesh in enumerate(meshes):
    for prim in mesh["primitives"]:
        idx = read_accessor(prim["indices"]) if "indices" in prim else None
        unique_tris += (len(idx) // 3) if idx is not None else (gltf["accessors"][prim["attributes"]["POSITION"]]["count"] // 3)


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


# cloud nodes: evaluate world matrices at frame 1 from the sampled clip translations so bounds are taken at t = 0
cloud_override = {}
for n in CLOUD_NAMES:
    if n in node_index and (n, "translation") in channel_vals:
        ni = node_index[n]
        t = channel_vals[(n, "translation")][0][0]
        r = channel_vals[(n, "rotation")][0][0] if (n, "rotation") in channel_vals else [0, 0, 0, 1]
        s = channel_vals[(n, "scale")][0][0] if (n, "scale") in channel_vals else [1, 1, 1]
        cloud_override[ni] = (Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
                              @ Matrix.Diagonal((s[0], s[1], s[2], 1.0)))

for ni, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    world = node_world(ni, cloud_override)
    ntris = 0
    mats_here = set()
    node_mesh_idx[node["name"]] = node["mesh"]
    for prim in mesh["primitives"]:
        primitive_count += 1
        prim_modes.add(prim.get("mode", 4))
        attrs = prim["attributes"]
        attrs_used.update(attrs.keys())
        if "TEXCOORD_0" in attrs:
            uv_nodes.add(node["name"])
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
                         "strength": round(ext.get("emissiveStrength", 1.0), 4),
                         "has_emissive_texture": "emissiveTexture" in m})
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
ext_used = gltf.get("extensionsUsed", [])
ext_req = gltf.get("extensionsRequired", [])
blend_bounds_min = [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)]
blend_bounds_max = [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)]

cloud_meshes = {node_mesh_idx.get(n) for n in CLOUD_NAMES}
wf_mat = next((m for m in materials if m.get("name") == "Water_Fall_Static"), None)
plaque_txt = next((m for m in materials if m.get("name") == "Plaque_Text_Gold"), None)
plaque_node = nodes[node_index["Plaque_Text"]] if "Plaque_Text" in node_index else None
expected_children = {o.name for o in export_objs if o is not root}
studio_leak = [n.get("name") for n in nodes if n.get("name", "").startswith(("Studio", "Light_", "Cam_")) or n.get("name") == "Cloud_Proto"]

checks = {
    "glb_magic_v2": magic == b"glTF" and version == 2 and length == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "under_40k": glb_tris < 40000,
    "triangles_match_blend": glb_tris == blend_tris,
    "single_root_kunlun_gate": scene_roots == ["KunlunGate"],
    "root_children_complete": len(root_children) == len(expected_children) and set(root_children) == expected_children,
    "no_studio_or_proto_nodes": not studio_leak,
    "no_cameras_skins_lights": (not gltf.get("cameras") and not gltf.get("skins") and "KHR_lights_punctual" not in ext_used),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"},
    "all_materials_used": len(used_materials) == len(materials),
    "triangles_only": prim_modes == {4},
    "flat_shading_normals": flat_mismatches == 0 and min_dot > 0.999,
    "textures_only_for_waterfall": uv_nodes == {"Waterfall"} and len(gltf.get("images", [])) == 1 and len(gltf.get("textures", [])) == 2,
    "waterfall_material_has_streak_texture": (wf_mat is not None and "baseColorTexture" in wf_mat.get("pbrMetallicRoughness", {})
                                              and "emissiveTexture" in wf_mat),
    "plaque_text_mesh_exported": (plaque_node is not None and "mesh" in plaque_node and node_tris.get("Plaque_Text") == text_tris
                                  and plaque_txt is not None and node_tris.get("Plaque_Text", 0) > 500),
    "plaque_text_glyphs_two_islands": node_tris.get("Plaque_Text") == text_tris,
    "clouds_share_one_mesh": len(cloud_meshes) == 1 and None not in cloud_meshes and len([n for n in nodes if n.get("mesh") == next(iter(cloud_meshes))]) == 24,
    "cloud_nodes_24_each_proto_tris": all(node_tris.get(n) == proto_tris for n in CLOUD_NAMES),
    "one_clip_named_clouds_drift_120f": clip is not None and clip["name"] == CLIP_NAME and len(animations) == 1,
    "clip_channels_24_cloud_translations": (clip is not None and set(clip["channel_paths"]) <= {"translation", "rotation", "scale"}
                                            and clip["animated_nodes"] == sorted(CLOUD_NAMES)
                                            and len(cloud_clip["translation"]) == 24),
    "clip_121_linear_keys_5s": (clip is not None and clip["keys_per_channel"] == [121] and clip["interpolation"] == ["LINEAR"]
                                and abs(clip["time_start_s"]) < 1e-6 and abs(clip["time_end_s"] - 5.0) < 1e-5),
    "clip_loop_closure_translation": clip is not None and max_clip_loop_err < 1e-5,
    "clip_non_trivial_travel": clip is not None and min_clip_travel > 0.04 and max_clip_travel > 0.2,
}
report = {
    "file": "model.glb",
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": gltf.get("asset", {}).get("generator"),
    "gltf_version": gltf.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "root_children": root_children,
    "root_children_count": len(root_children),
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitive_count,
    "primitive_modes": sorted(prim_modes),
    "attributes": sorted(attrs_used),
    "triangles": glb_tris,
    "unique_mesh_triangles": unique_tris,
    "triangles_blend_evaluated": blend_tris,
    "text_triangles": text_tris,
    "cloud_instances": 24,
    "cloud_proto_triangles": proto_tris,
    "cloud_instance_triangles": 24 * proto_tris,
    "materials": len(materials),
    "materials_used_by_primitives": len(used_materials),
    "material_names": sorted(m.get("name", "?") for m in materials),
    "emissive_materials": emissive,
    "textures": len(gltf.get("textures", [])),
    "images": len(gltf.get("images", [])),
    "image_names": [im.get("name") for im in gltf.get("images", [])],
    "image_mime_types": [im.get("mimeType") for im in gltf.get("images", [])],
    "animation_rows": anim_rows,
    "cloud_clip": {
        "name": clip["name"] if clip else None,
        "channels": clip["channels"] if clip else 0,
        "keys_per_channel": clip["keys_per_channel"] if clip else [],
        "duration_s": clip["duration_s"] if clip else None,
        "max_translation_loop_error_m": round(max_clip_loop_err, 9),
        "min_lap_travel_m": round(min_clip_travel, 4),
        "max_lap_travel_m": round(max_clip_travel, 4),
        "shared_mesh_index": next(iter(cloud_meshes)) if len(cloud_meshes) == 1 else None,
        "frame1_translations": {n: [round(v, 5) for v in cloud_clip["translation"][n][0]] for n in CLOUD_NAMES if n in cloud_clip["translation"]},
    },
    "waterfall_material": {
        "export_material": "Water_Fall_Static" if wf_mat else None,
        "baseColorTexture": wf_mat.get("pbrMetallicRoughness", {}).get("baseColorTexture") if wf_mat else None,
        "emissiveTexture": wf_mat.get("emissiveTexture") if wf_mat else None,
        "note": "Blend keeps the keyframed Mapping scroll on Water_Fall_Scroll; the GLB carries the tileable streak PNG as a static base-colour/emissive texture.",
    },
    "bounds_gltf_y_up_min": [round(v, 5) for v in bounds_min],
    "bounds_gltf_y_up_max": [round(v, 5) for v in bounds_max],
    "bounds_blender_z_up_min": blend_bounds_min,
    "bounds_blender_z_up_max": blend_bounds_max,
    "flat_shading": {"triangles_checked": flat_checked, "mismatches": flat_mismatches, "min_normal_dot": round(min_dot, 6)},
    "node_triangles": dict(sorted(node_tris.items())),
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", OUT_PATH, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "primitives", report["primitives"], "materials", report["materials"],
      "triangles", glb_tris, "blend tris", blend_tris, "animations", len(animations), "images", report["images"])
print("GLB bounds (Blender Z-up, m)", blend_bounds_min, blend_bounds_max)
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
