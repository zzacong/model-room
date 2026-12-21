"""Export Twilight Bazaar (goblin-market-stall) to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

What is exported
----------------
* the single root empty `Diorama` with every static diorama mesh (base slab,
  115 cobbles, 3 stalls, goblin, lantern poles / cord / 10 lanterns, campfire
  ring / logs / 3 flames, 7 clutter props);
* every goods collection instance, REALISED IN MEMORY ONLY: glTF cannot carry
  Blender collection instances, so each of the 18 `Goods_*` empties is replaced
  for export by one merged snapshot mesh (`Goods_*`) that shares the source
  objects' vertex data, UVs and the same two palette materials. scene.blend
  itself keeps the 18 real collection instances and the excluded `Assets_Goods`
  source collections;
* ONE animation clip `Campfire_Flicker_48f` (24 fps, frames 1..49 sampled
  LINEAR, 48 intervals = 2.0 s, frame 49 == frame 1) driving the three flame
  objects. Light flicker stays in Blender (glTF has no punctual lights here);
* the two shared materials `M_Palette` and `M_Palette_Emissive`, both reading
  the one embedded 256 x 256 PNG atlas.

Studio lights, cameras and the world are not exported. The written GLB is
parsed back from disk, validated and summarised into assets/glb_report.json.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import market_spec as S  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_PATH = os.path.abspath(args[0]) if args else str(S.GLB_PATH)

scene = bpy.context.scene
view_layer = bpy.context.view_layer
scene.frame_set(S.FRAME_START)
view_layer.update()

diorama_coll = bpy.data.collections.get("Diorama")
if diorama_coll is None:
    raise SystemExit("Diorama collection missing")
root = bpy.data.objects.get("Diorama")
if root is None or root.type != "EMPTY":
    raise SystemExit("Diorama root empty missing")

static_meshes = [o for o in diorama_coll.all_objects if o.type == "MESH"]
lights = [o for o in diorama_coll.all_objects if o.type == "LIGHT"]
instances = [o for o in diorama_coll.all_objects if o.type == "EMPTY" and o.instance_type == "COLLECTION"]
others = [o for o in diorama_coll.all_objects if o.type not in ("MESH", "LIGHT", "EMPTY")]
if others:
    raise SystemExit(f"unexpected object types in Diorama: {[(o.name, o.type) for o in others]}")
expected_instances = [n for n, _, _, _ in S.GOODS_INSTANCES]
if sorted(o.name for o in instances) != sorted(expected_instances):
    raise SystemExit("goods instance set does not match market_spec.GOODS_INSTANCES")
mats = {m.name: m for m in bpy.data.materials if m.name in (S.MAT_PALETTE, S.MAT_EMISSIVE)}
if set(mats) != {S.MAT_PALETTE, S.MAT_EMISSIVE}:
    raise SystemExit(f"expected exactly the two palette materials, found {list(mats)}")

dg = bpy.context.evaluated_depsgraph_get()


def evaluated_tris(obj):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


# --------------------------------------------------------------------------- evaluated triangle census (sources of truth for the GLB check)
static_tris = {o.name: evaluated_tris(o) for o in static_meshes}
inst_realized_tris = {}
for e in instances:
    total = 0
    for sobj in e.instance_collection.all_objects:
        if sobj.type == "MESH":
            total += sum(len(p.vertices) - 2 for p in sobj.data.polygons)
    inst_realized_tris[e.name] = total
blend_scope_tris = sum(static_tris.values()) + sum(inst_realized_tris.values())

# --------------------------------------------------------------------------- realise goods instances in memory
C_GOODS = bpy.data.collections["Goods_Instances"]
realized = []
for e in instances:
    src = e.instance_collection
    verts, polys, mat_ids, uvs = [], [], [], []
    for sobj in src.all_objects:
        if sobj.type != "MESH":
            continue
        sme = sobj.data
        mw = e.matrix_world @ sobj.matrix_local
        base = len(verts)
        for v in sme.vertices:
            verts.append(tuple(mw @ v.co))
        uvsrc = sme.uv_layers.active.data
        for poly in sme.polygons:
            polys.append(tuple(base + i for i in poly.vertices))
            mat_ids.append(poly.material_index)
            for li in poly.loop_indices:
                uvs.append(tuple(uvsrc[li].uv))
    me = bpy.data.meshes.new(e.name + "_realized")
    me.from_pydata(verts, [], polys)
    me.update()
    me.materials.append(mats[S.MAT_PALETTE])
    me.materials.append(mats[S.MAT_EMISSIVE])
    for poly, mi in zip(me.polygons, mat_ids):
        poly.material_index = mi
        poly.use_smooth = False
    uv = me.uv_layers.new(name="UVMap")
    for k, (u, v) in enumerate(uvs):
        uv.data[k].uv = (u, v)
    # vertices are already in world space, so the snapshot node keeps an identity transform
    obj = bpy.data.objects.new(e.name, me)
    C_GOODS.objects.link(obj)
    obj.parent = root
    realized.append((obj, e.name))
# drop the instance empties in memory so the exporter names the snapshots exactly Goods_*
for e in instances:
    bpy.data.objects.remove(e, do_unlink=True)
for obj, intended in realized:
    obj.name = intended  # the name was blocked by the empty until just now
realized = [obj for obj, _ in realized]
view_layer.update()

# --------------------------------------------------------------------------- export
export_objects = [root] + static_meshes + realized
for obj in scene.objects:
    obj.select_set(False)
for obj in scene.objects:
    if obj.type in ("MESH", "EMPTY"):
        obj.hide_viewport = False
for obj in export_objects:
    obj.hide_set(False)
    obj.select_set(True)
view_layer.objects.active = static_meshes[0]
scene.frame_set(S.FRAME_START)

bpy.ops.export_scene.gltf(
    filepath=OUT_PATH,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_anim_scene_split_object=False,
    export_nla_strips_merged_animation_name=S.CLIP_NAME,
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
    export_extras=False,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", OUT_PATH, "bytes", os.path.getsize(OUT_PATH))

# --------------------------------------------------------------------------- GLB read-back
COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

with open(OUT_PATH, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
if bin_type != 0x004E4942:
    raise SystemExit("missing BIN chunk")
bin_start = 20 + json_len + 8
BIN = blob[bin_start:bin_start + bin_len]


def read_accessor(index):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMPONENTS[acc["componentType"]]
    ncomp = NCOMP[acc["type"]]
    count = acc["count"]
    stride = bv.get("byteStride", size * ncomp)
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(count):
        vals = struct.unpack_from("<" + fmt * ncomp, BIN, base + i * stride)
        out.append(vals[0] if ncomp == 1 else tuple(float(v) for v in vals))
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
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))


def world_matrix(i):
    m = local_matrix(nodes[i])
    while i in parent_of:
        i = parent_of[i]
        m = local_matrix(nodes[i]) @ m
    return m


meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
textures = doc.get("textures", [])
images = doc.get("images", [])
glb_tris = 0
node_tris = {}
prim_count = 0
attr_sets = set()
material_use = {}
min_b = [float("inf")] * 3
max_b = [float("-inf")] * 3
uv_min, uv_max = 1.0, 0.0
uv_outside = 0
flat_mismatch = 0
flat_checked = 0
min_dot = 1.0
non_tri_prims = 0
missing_uv_prims = 0
for ni, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    wm = world_matrix(ni)
    nt = 0
    for prim in mesh["primitives"]:
        prim_count += 1
        if prim.get("mode", 4) != 4:
            non_tri_prims += 1
        at = prim["attributes"]
        attr_sets.add(tuple(sorted(at.keys())))
        if "TEXCOORD_0" not in at:
            missing_uv_prims += 1
        pos = read_accessor(at["POSITION"])
        nrm = read_accessor(at["NORMAL"])
        tex = read_accessor(at["TEXCOORD_0"])
        idx = read_accessor(prim["indices"])
        nt += len(idx) // 3
        mi = prim.get("material")
        material_use[mi] = material_use.get(mi, 0) + 1
        for u, v in tex:
            uv_min = min(uv_min, u, v)
            uv_max = max(uv_max, u, v)
            if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
                uv_outside += 1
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

# ---------- images / textures
image_rows = []
for im in images:
    row = {"name": im.get("name"), "mimeType": im.get("mimeType")}
    if "bufferView" in im:
        bv = doc["bufferViews"][im["bufferView"]]
        raw = BIN[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        row["embedded_bytes"] = len(raw)
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            w_, h_, depth_, ctype_ = struct.unpack_from(">IIBB", raw, 16)
            row.update({"width": w_, "height": h_, "bit_depth": depth_, "png_colour_type": ctype_,
                        "sha_matches_atlas_file": raw == open(S.ATLAS_PNG, "rb").read()})
    elif "uri" in im:
        row["uri"] = im["uri"]
    image_rows.append(row)
material_rows = []
for m in materials:
    pbr = m.get("pbrMetallicRoughness", {})
    material_rows.append({
        "name": m.get("name"),
        "baseColorTexture": pbr.get("baseColorTexture"),
        "baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
        "metallicFactor": pbr.get("metallicFactor", 1.0),
        "roughnessFactor": pbr.get("roughnessFactor", 1.0),
        "emissiveTexture": m.get("emissiveTexture"),
        "emissiveFactor": m.get("emissiveFactor", [0, 0, 0]),
        "emissiveStrength": m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0),
        "doubleSided": m.get("doubleSided", False),
        "alphaMode": m.get("alphaMode", "OPAQUE"),
    })
texture_rows = [{"source": t.get("source"), "sampler": t.get("sampler")} for t in textures]

# ---------- animations
animations = doc.get("animations", [])
anim_rows = []
for anim in animations:
    ch_rows = []
    dur = 0.0
    for ch in anim.get("channels", []):
        smp = anim["samplers"][ch["sampler"]]
        times = read_accessor(smp["input"])
        vals = read_accessor(smp["output"])
        node_name = name_of.get(ch["target"].get("node"))
        path = ch["target"]["path"]
        dur = max(dur, max(times))
        first, last = vals[0], vals[-1]
        if isinstance(first, tuple):
            max_diff = max(abs(a - b) for a, b in zip(first, last))
        else:
            max_diff = abs(first - last)
        ch_rows.append({"node": node_name, "path": path, "interpolation": smp.get("interpolation", "LINEAR"),
                        "keys": len(times), "t_min": round(min(times), 6), "t_max": round(max(times), 6),
                        "first_last_abs_diff": max_diff,
                        "value_min": [round(min(v[k] for v in vals), 5) for k in range(len(first))] if isinstance(first, tuple) else round(min(vals), 5),
                        "value_max": [round(max(v[k] for v in vals), 5) for k in range(len(first))] if isinstance(first, tuple) else round(max(vals), 5)})
    anim_rows.append({"name": anim.get("name"), "duration_s": round(dur, 6), "channel_count": len(ch_rows),
                      "key_counts": sorted({c["keys"] for c in ch_rows}),
                      "interpolations": sorted({c["interpolation"] for c in ch_rows}),
                      "max_first_last_diff": max(c["first_last_abs_diff"] for c in ch_rows),
                      "channels": ch_rows})

scene_roots = [name_of[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
mesh_nodes = [name_of[i] for i in range(len(nodes)) if "mesh" in nodes[i]]
glb_inst_names = sorted(n for n in mesh_nodes if n.startswith("Goods_"))
extensions_used = doc.get("extensionsUsed", [])
extensions_required = doc.get("extensionsRequired", [])
emissive_mats = [m for m in material_rows if max(m["emissiveFactor"]) > 0 or m["emissiveTexture"] is not None]

checks = {
    "glb_container_v2": magic == b"glTF" and version == 2 and declared == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "single_root_Diorama": scene_roots == ["Diorama"],
    "triangles_match_blend_scope": glb_tris == blend_scope_tris,
    "all_triangle_primitives": non_tri_prims == 0,
    "every_primitive_has_uv": missing_uv_prims == 0,
    "uvs_inside_unit_square": uv_outside == 0,
    "flat_shaded_normals_match_faces": flat_mismatch == 0,
    "two_palette_materials_only": sorted(m["name"] for m in material_rows) == sorted([S.MAT_PALETTE, S.MAT_EMISSIVE])
                                    and sorted(material_use) == [0, 1],
    "both_materials_use_basecolour_texture": all(m["baseColorTexture"] is not None for m in material_rows),
    "emissive_material_uses_atlas": len(emissive_mats) == 1 and emissive_mats[0]["name"] == S.MAT_EMISSIVE
                                     and emissive_mats[0]["emissiveTexture"] is not None
                                     and emissive_mats[0]["emissiveStrength"] > 1.0,
    "one_embedded_256px_png": len(images) == 1 and len(image_rows) == 1 and image_rows[0].get("width") == 256
                              and image_rows[0].get("height") == 256 and image_rows[0].get("mimeType") == "image/png"
                              and image_rows[0].get("sha_matches_atlas_file") is True,
    "all_18_goods_instances_realized": glb_inst_names == sorted(expected_instances),
    "lanterns_present_10": len([n for n in mesh_nodes if n.startswith("Lantern_") and n[8:].isdigit()]) == 10,
    "cobbles_present_115": len([n for n in mesh_nodes if n.startswith("Cobble_")]) == 115,
    "one_flicker_clip": len(animations) == 1 and anim_rows[0]["name"] == S.CLIP_NAME,
    "clip_duration_2s": len(anim_rows) == 1 and abs(anim_rows[0]["duration_s"] - S.LOOP_FRAMES / S.FPS) < 1e-6,
    "clip_linear_49_samples": len(anim_rows) == 1 and anim_rows[0]["interpolations"] == ["LINEAR"] and anim_rows[0]["key_counts"] == [S.LOOP_FRAMES + 1],
    "clip_channel_coverage": len(anim_rows) == 1 and anim_rows[0]["channel_count"] == 9
                              and sorted({c["node"] for c in anim_rows[0]["channels"]}) == sorted(S.FIRE_FLAMES)
                              and sorted({c["path"] for c in anim_rows[0]["channels"]}) == ["rotation", "scale", "translation"],
    "clip_loops_seamlessly": len(anim_rows) == 1 and anim_rows[0]["max_first_last_diff"] < 1e-5,
    "no_cameras_skins_lights": not doc.get("cameras") and not doc.get("skins") and "KHR_lights_punctual" not in doc.get("extensions", {}),
}

report = {
    "file": os.path.relpath(OUT_PATH, S.ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": doc.get("asset", {}).get("generator"),
    "gltf_version": doc.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "nodes": len(nodes),
    "mesh_nodes": len(mesh_nodes),
    "meshes": len(meshes),
    "primitives": prim_count,
    "attributes": sorted({a for s_ in attr_sets for a in s_}),
    "triangles": glb_tris,
    "triangles_blend_scope": blend_scope_tris,
    "triangles_static": sum(static_tris.values()),
    "triangles_goods_realized": sum(inst_realized_tris.values()),
    "goods_realized_triangles": inst_realized_tris,
    "materials": material_rows,
    "textures": texture_rows,
    "images": image_rows,
    "animations": anim_rows,
    "extensionsUsed": extensions_used,
    "extensionsRequired": extensions_required,
    "bounds_gltf_y_up_min": [round(v, 5) for v in min_b],
    "bounds_gltf_y_up_max": [round(v, 5) for v in max_b],
    "bounds_blender_z_up_min": [round(min_b[0], 5), round(-max_b[2], 5), round(min_b[1], 5)],
    "bounds_blender_z_up_max": [round(max_b[0], 5), round(-min_b[2], 5), round(max_b[1], 5)],
    "flat_shading": {"triangles_checked": flat_checked, "normal_vertex_mismatches": flat_mismatch, "min_normal_dot": round(min_dot, 6)},
    "uv_range": {"u_min": round(uv_min, 5), "u_max": round(uv_max, 5), "outside_unit_square": uv_outside},
    "node_triangles": dict(sorted(node_tris.items())),
    "notes": [
        "Blender collection instances cannot be stored in glTF; the 18 Goods_* instances are realised in memory only into snapshot meshes of the same name.",
        "Light_Campfire and its keyframed energy/colour flicker stay in scene.blend (glTF lights are not exported); the flames' flicker is exported as clip Campfire_Flicker_48f.",
        "Both materials reference the single embedded PNG palette atlas (256 x 256).",
    ],
    "checks": checks,
    "all_passed": all(checks.values()),
}
S.ASSETS.mkdir(exist_ok=True)
S.GLB_REPORT_JSON.write_text(json.dumps(report, indent=2))
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "prims", prim_count, "tris", glb_tris,
      "materials", [m["name"] for m in material_rows], "images", len(images), "animations", len(anim_rows))
print("GLB bounds blender Z-up", report["bounds_blender_z_up_min"], report["bounds_blender_z_up_max"])
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
if anim_rows:
    print("GLB clip", anim_rows[0]["name"], "duration", anim_rows[0]["duration_s"], "channels", anim_rows[0]["channel_count"],
          "max first/last diff", anim_rows[0]["max_first_last_diff"])
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
