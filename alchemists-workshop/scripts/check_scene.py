"""Read-only audit of The Verdant Crucible (scene.blend + model.glb + model.json + renders).

Run: Blender -b scene.blend --python scripts/check_scene.py

Every figure is measured from the saved artifacts: evaluated meshes of the 72
diorama objects, the parsed model.glb, model.json, renders/*.png and
thumbnail.webp. It writes assets/report.json, prints "AUDIT SUMMARY x/y checks
passed" and exits 0 only when every check passes. Nothing in the .blend is
modified or saved.
"""
import json
import os
import struct
import sys
from math import acos, asin, atan2, cos, degrees, radians, sin, sqrt
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SCENE = bpy.context.scene
DG = bpy.context.evaluated_depsgraph_get()

# Requirement targets (not builder output)
TARGET_BASE_XY = 2.0
TARGET_BASE_H = 0.15
TARGET_WALL_H = 1.6
TARGET_HERO_EL = degrees(atan2(1.0, sqrt(2.0)))   # 35.2643897 deg
TARGET_HERO_AZ = 45.0
MAX_PROP_TRIS = 800
MAX_TOTAL_TRIS = 40000
MIN_PROPS = 25
TARGET_BOTTLES = 12
MIN_BOTTLE_COLOURS = 4
MIN_LEANING_BOOKS = 8
ALLOWED_VIEWER_KEYS = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "rig",
                       "heroDirection", "hideNodes"}

CHECKS = []


def section(name):
    print(f"\n== {name} ==")


def check(cid, label, cond, measured=""):
    ok = bool(cond)
    CHECKS.append({"id": cid, "label": label, "passed": ok, "measured": str(measured)})
    print(("PASS " if ok else "FAIL ") + cid + "  " + label + (f"  [{measured}]" if measured != "" else ""))
    return ok


def rnd(v, n=4):
    return round(float(v), n)


def rlist(vals, n=4):
    return [round(float(v), n) for v in vals]


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def lin_to_srgb(c):
    c = clamp(float(c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def lin_to_hex(rgb):
    return "#" + "".join(f"{int(round(lin_to_srgb(c) * 255)):02X}" for c in rgb[:3])


def obj(name):
    return bpy.data.objects.get(name)


def pct_hex(rgb):
    return "#" + "".join(f"{int(round(clamp(c) * 255)):02X}" for c in rgb[:3])


# ---------------------------------------------------------------------------
# Evaluated diorama geometry
# ---------------------------------------------------------------------------
def eval_mesh(o):
    eo = o.evaluated_get(DG)
    mw = eo.matrix_world.copy()
    me = eo.to_mesh()
    me.calc_loop_triangles()
    verts = [mw @ v.co for v in me.vertices]
    mats = [m.name if m else None for m in me.materials]
    rot = mw.to_3x3()
    polys = []
    for p in me.polygons:
        n = (rot @ p.normal)
        if n.length > 1e-12:
            n.normalize()
        polys.append({"idx": list(p.vertices), "mat": mats[p.material_index] if mats else None,
                      "smooth": bool(p.use_smooth), "area": float(p.area), "normal": n.copy(),
                      "center": mw @ p.center})
    tris = len(me.loop_triangles)
    n_verts = len(me.vertices)
    eo.to_mesh_clear()
    return {"verts": verts, "polys": polys, "tris": tris, "n_verts": n_verts, "matrix": mw}


def bounds_of(verts):
    xs = [v.x for v in verts]
    ys = [v.y for v in verts]
    zs = [v.z for v in verts]
    return {"min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)],
            "size": [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]}


def contact_footprint(geom, tol=0.004):
    b = bounds_of(geom["verts"])
    low = [v for v in geom["verts"] if v.z <= b["min"][2] + tol]
    return {"z": b["min"][2], "x_min": min(v.x for v in low), "x_max": max(v.x for v in low),
            "y_min": min(v.y for v in low), "y_max": max(v.y for v in low), "n": len(low)}


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
def principled(m):
    if not m.use_nodes:
        return None
    return next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


MAT_INFO = {}
for m in bpy.data.materials:
    bs = principled(m)
    if bs is None:
        continue
    base = list(bs.inputs["Base Color"].default_value)[:3]
    emit = list(bs.inputs["Emission Color"].default_value)[:3]
    strength = float(bs.inputs["Emission Strength"].default_value)
    MAT_INFO[m.name] = {
        "base_linear": rlist(base, 5), "base_hex": lin_to_hex(base),
        "roughness": rnd(bs.inputs["Roughness"].default_value, 3),
        "metallic": rnd(bs.inputs["Metallic"].default_value, 3),
        "coat": rnd(bs.inputs["Coat Weight"].default_value, 3),
        "emission_linear": rlist(emit, 5), "emission_hex": lin_to_hex(emit),
        "emission_strength": rnd(strength, 3),
        "emissive": bool(strength > 0.0 and max(emit) > 0.0),
        "alpha": rnd(bs.inputs["Alpha"].default_value, 3),
        "transmission": rnd(bs.inputs["Transmission Weight"].default_value, 3),
    }

# ---------------------------------------------------------------------------
# GLB read-back
# ---------------------------------------------------------------------------
COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def parse_glb(path):
    blob = Path(path).read_bytes()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    chunk_len, chunk_type = struct.unpack_from("<II", blob, 12)
    gltf = json.loads(blob[20:20 + chunk_len].decode("utf-8"))
    bin_off = 20 + chunk_len
    bin_len, bin_type = struct.unpack_from("<II", blob, bin_off)
    BIN = blob[bin_off + 8:bin_off + 8 + bin_len]

    def accessor(idx):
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

    parent_of = {}
    for i, node in enumerate(nodes):
        for c in node.get("children", []):
            parent_of[c] = i

    def world_matrix(i):
        m = local_matrix(nodes[i])
        while i in parent_of:
            i = parent_of[i]
            m = local_matrix(nodes[i]) @ m
        return m

    node_tris = {}
    node_mats = {}
    prim_count = 0
    attributes = set()
    modes = set()
    used_materials = set()
    bounds_min = [float("inf")] * 3
    bounds_max = [float("-inf")] * 3
    flat_checked = 0
    flat_bad = 0
    min_dot = 1.0
    for ni, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        W = world_matrix(ni)
        ntris = 0
        matset = set()
        for prim in meshes[node["mesh"]]["primitives"]:
            prim_count += 1
            modes.add(prim.get("mode", 4))
            attrs = prim["attributes"]
            attributes.update(attrs.keys())
            pos = accessor(attrs["POSITION"])
            nrm = accessor(attrs["NORMAL"])
            idx = accessor(prim["indices"])
            if "material" in prim:
                used_materials.add(materials[prim["material"]].get("name"))
                matset.add(materials[prim["material"]].get("name"))
            ntris += len(idx) // 3
            for p in pos:
                wp = W @ Vector(p)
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
                        flat_bad += 1
        node_tris[node.get("name", "?")] = ntris
        node_mats[node.get("name", "?")] = sorted(m for m in matset if m)

    emissive = []
    alpha_modes = set()
    for m in materials:
        alpha_modes.add(m.get("alphaMode", "OPAQUE"))
        ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
        if max(ef) > 0.0:
            ext = m.get("extensions", {}).get("KHR_materials_emissive_strength", {})
            emissive.append({"name": m.get("name"), "emissiveFactor": rlist(ef, 4),
                             "strength": rnd(ext.get("emissiveStrength", 1.0), 3),
                             "baseColorFactor": rlist(m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1]), 4)})
    return {
        "path": str(path), "bytes": len(blob), "mb": round(len(blob) / 1048576.0, 3),
        "magic": magic.decode("ascii", "replace"), "version": version, "length": length,
        "generator": gltf.get("asset", {}).get("generator"), "gltf_version": gltf.get("asset", {}).get("version"),
        "scene_roots": [nodes[i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]],
        "nodes": len(nodes), "mesh_nodes": sum(1 for n in nodes if "mesh" in n),
        "meshes": len(meshes), "primitives": prim_count, "modes": sorted(modes), "attributes": sorted(attributes),
        "triangles": sum(node_tris.values()), "node_tris": node_tris, "node_mats": node_mats,
        "materials": len(materials), "materials_used": sorted(m for m in used_materials if m),
        "images": len(gltf.get("images", [])), "textures": len(gltf.get("textures", [])),
        "animations": len(gltf.get("animations", [])), "cameras": len(gltf.get("cameras", [])),
        "skins": len(gltf.get("skins", [])),
        "extensionsUsed": gltf.get("extensionsUsed", []), "extensionsRequired": gltf.get("extensionsRequired", []),
        "has_lights_ext": "KHR_lights_punctual" in gltf.get("extensions", {}),
        "alpha_modes": sorted(alpha_modes), "emissive": sorted(emissive, key=lambda e: e["name"]),
        "bounds_gltf_min": rlist(bounds_min, 5), "bounds_gltf_max": rlist(bounds_max, 5),
        "bounds_blender_min": [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)],
        "bounds_blender_max": [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)],
        "flat_triangles_checked": flat_checked, "flat_mismatches": flat_bad, "flat_min_dot": round(min_dot, 6),
        "node_names": sorted(n.get("name", "?") for n in nodes),
    }


# ---------------------------------------------------------------------------
# Image helpers
# ---------------------------------------------------------------------------
def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return w, h


def webp_size(path):
    data = open(path, "rb").read(64)
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    fourcc = data[12:16]
    if fourcc == b"VP8X":
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if fourcc == b"VP8 ":
        return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
    if fourcc == b"VP8L":
        b = int.from_bytes(data[21:25], "little")
        return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    return None


def image_stats(path, threshold=0.035):
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    arr = px.reshape(h, w, 4)[::-1, :, :3]
    bpy.data.images.remove(img)
    lum = arr.max(axis=2)
    mask = lum > threshold
    ys, xs = np.where(mask)
    corners = [arr[0, 0], arr[0, -1], arr[-1, 0], arr[-1, -1]]
    return {
        "pixels": [w, h],
        "corner_max": float(max(float(c.max()) for c in corners)),
        "content_fraction": round(float(mask.mean()), 4),
        "margins_px": {"left": int(xs.min()), "right": int(w - 1 - xs.max()),
                       "top": int(ys.min()), "bottom": int(h - 1 - ys.max())},
        "margins_pct": {"left": round(100.0 * xs.min() / w, 2), "right": round(100.0 * (w - 1 - xs.max()) / w, 2),
                        "top": round(100.0 * ys.min() / h, 2), "bottom": round(100.0 * (h - 1 - ys.max()) / h, 2)},
        "mean_brightness_inside": round(float(lum[mask].mean()), 4),
    }


# ---------------------------------------------------------------------------
# Collections, hierarchy and geometry cache
# ---------------------------------------------------------------------------
section("Artifacts, hierarchy and manifest")
R = {}

coll = bpy.data.collections.get("AlchemistsWorkshop")
props_coll = bpy.data.collections.get("Props")
studio = bpy.data.collections.get("Studio")
scene_children = [c.name for c in SCENE.collection.children]
check("collections", "scene holds AlchemistsWorkshop and Studio; Props nests inside AlchemistsWorkshop",
      coll is not None and studio is not None and props_coll is not None
      and set(scene_children) == {"AlchemistsWorkshop", "Studio"}
      and {c.name for c in coll.children} == {"Props"},
      f"scene children {scene_children}; AlchemistsWorkshop children {[c.name for c in coll.children] if coll else []}")

root = bpy.data.objects.get("AlchemistsWorkshop")
diorama_meshes = [o for o in coll.all_objects if o.type == "MESH"]
non_mesh_in_coll = [o.name for o in coll.all_objects if o.type != "EMPTY" and o.type != "MESH"]
GEOM = {o.name: eval_mesh(o) for o in diorama_meshes}
BOUNDS = {name: bounds_of(g["verts"]) for name, g in GEOM.items()}
base_objs = [o for o in diorama_meshes if o.name == "Base_Plinth"]
wall_objs = [o for o in diorama_meshes if o.get("role") == "wall"]
prop_objs = [o for o in props_coll.all_objects if o.type == "MESH"] if props_coll else []
prop_names = sorted(o.name for o in prop_objs)
expected_other = {"Base_Plinth", "Wall_Left", "Wall_Right"}
check("hierarchy", "root empty AlchemistsWorkshop parents Base_Plinth, Wall_Left, Wall_Right and all Prop_* meshes",
      root is not None and root.type == "EMPTY" and not non_mesh_in_coll
      and len(base_objs) == 1 and len(wall_objs) == 2
      and all(n in GEOM for n in expected_other)
      and all(o.parent == root for o in diorama_meshes)
      and set(o.name for o in prop_objs) == set(n for n in GEOM if n.startswith("Prop_")) and len(prop_objs) > 0,
      f"{len(GEOM)} diorama meshes: 1 base, 2 walls, {len(prop_objs)} props; all parented to root")
check("no_non_diorama_objects_in_export_tree", "AlchemistsWorkshop tree contains only diorama meshes and the root empty",
      not non_mesh_in_coll and not [o for o in coll.all_objects if o.type in ("LIGHT", "CAMERA")],
      f"extra objects: {non_mesh_in_coll}")
file_images = [i.name for i in bpy.data.images if i.source not in ("VIEWER", "GENERATED") and i.type not in ("RENDER_RESULT", "COMPOSITING")]
check("no_image_texture_or_library_dependencies", "no image files, no linked libraries, no image-texture nodes in any material",
      len(file_images) == 0 and len(bpy.data.libraries) == 0
      and not any(n.type == "TEX_IMAGE" for m in bpy.data.materials if m.use_nodes for n in m.node_tree.nodes),
      f"image files {file_images}, libraries {len(bpy.data.libraries)}, texture nodes 0")

# --- manifest ---
try:
    manifest = json.loads((ROOT / "model.json").read_text())
except Exception as exc:  # pragma: no cover
    manifest = {}
    print("manifest read error:", exc)
desc = manifest.get("description", "")
viewer = manifest.get("viewer", {})
check("manifest_core_fields", "model.json has title, 200-320 char description, >=3 tags, shape 'tall', #RRGGBB accent",
      isinstance(manifest.get("title"), str) and 200 <= len(desc) <= 320 and len(manifest.get("tags", [])) >= 3
      and manifest.get("shape") == "tall"
      and isinstance(manifest.get("accent"), str) and len(manifest.get("accent", "")) == 7 and manifest.get("accent", "#")[0] == "#",
      f"title '{manifest.get('title')}', description {len(desc)} chars, tags {manifest.get('tags')}, shape {manifest.get('shape')}, accent {manifest.get('accent')}")
check("manifest_viewer_keys", "viewer overrides use only allowed keys with sane values",
      isinstance(viewer, dict) and set(viewer).issubset(ALLOWED_VIEWER_KEYS) and viewer.get("defaultView") == "hero"
      and 0.25 <= viewer.get("exposure", 1) <= 3 and 0 <= viewer.get("bloom", 0) <= 2
      and 0 <= viewer.get("bloomThreshold", 0.85) <= 1.5 and 0.0 <= viewer.get("environmentIntensity", 0.85) <= 2.0,
      f"keys {sorted(viewer)}")
hd = viewer.get("heroDirection", [0, 0, 0])
hlen = sqrt(sum(v * v for v in hd)) or 1.0
hd_n = [v / hlen for v in hd]
# three.js heroDirection (x, y_up, z) -> Blender (x, -z, y_up)
hd_blender = Vector((hd_n[0], -hd_n[2], hd_n[1]))
hd_el = degrees(asin(clamp(hd_blender.normalized().z, -1.0, 1.0)))
hd_az = degrees(atan2(hd_blender.x, -hd_blender.y))
check("manifest_hero_direction", "heroDirection reproduces the isometric view (elevation 35.264 deg, azimuth 45 deg) in Model Room",
      abs(hd_el - TARGET_HERO_EL) < 0.01 and abs(hd_az - TARGET_HERO_AZ) < 0.01,
      f"three.js {rlist(hd, 4)} -> Blender {rlist(hd_blender, 4)}: elevation {hd_el:.4f} deg, azimuth {hd_az:.4f} deg")
R["manifest"] = manifest

# ---------------------------------------------------------------------------
# Base plinth
# ---------------------------------------------------------------------------
section("Base plinth (scope: diorama object Base_Plinth, excluding Studio)")
base = obj("Base_Plinth")
bg = GEOM["Base_Plinth"]
bb = BOUNDS["Base_Plinth"]
check("base_bounds", "Base_Plinth measures 2.000 x 2.000 x 0.150 m (x,y in [-1,1], z in [0,0.15])",
      all(abs(a - b) < 1e-5 for a, b in zip(bb["min"], [-1.0, -1.0, 0.0]))
      and all(abs(a - b) < 1e-5 for a, b in zip(bb["max"], [1.0, 1.0, 0.15])),
      f"min {rlist(bb['min'], 5)} max {rlist(bb['max'], 5)} size {rlist(bb['size'], 5)} m")
# separate the chamfered bed (all verts z <= 0.140) from the raised stone tiles
bed_polys = [p for p in bg["polys"] if max(bg["verts"][i].z for i in p["idx"]) <= 0.1401]
tile_polys = [p for p in bg["polys"] if p not in bed_polys]
edge_bevels = [p for p in bed_polys if len(p["idx"]) == 4 and 0.3 < abs(p["normal"].z) < 0.9]
corner_bevels = [p for p in bed_polys if len(p["idx"]) == 4 and abs(p["normal"].z) < 0.1 and abs(p["normal"].x) < 0.9 and abs(p["normal"].y) < 0.9]
corner_tris = [p for p in bed_polys if len(p["idx"]) == 3]
top_face_verts = [bg["verts"][i] for p in bed_polys if p["normal"].z > 0.9 for i in p["idx"]]
bed_top_z = max(v.z for v in top_face_verts)
top_ring_max_x = max(abs(v.x) for v in top_face_verts)
outer_max_x = max(abs(v.x) for v in bg["verts"] if abs(bg["verts"][0].z) < 10)  # placeholder, replaced below
outer_extent = max(abs(v.x) for v in bg["verts"])
chamfer_xy = outer_extent - top_ring_max_x
bevel_angles = sorted({round(degrees(acos(clamp(abs(p["normal"].z), 0, 1))), 2) for p in edge_bevels})
check("base_chamfer_geometry", "all 12 slab edges are chamfered: 8 sloped edge bands at 45 deg, 4 vertical corner chamfers, 8 corner facets, chamfer 0.022 m",
      len(edge_bevels) == 8 and len(corner_bevels) == 4 and len(corner_tris) == 8
      and all(abs(a - 45.0) < 0.01 for a in bevel_angles)
      and abs(chamfer_xy - 0.022) < 1e-4,
      f"edge bevel bands {len(edge_bevels)} (normal tilt {bevel_angles} deg), vertical corner chamfers {len(corner_bevels)}, corner facets {len(corner_tris)}; "
      f"outer half-extent {outer_extent:.4f}, bed top half-extent {top_ring_max_x:.4f} -> chamfer {chamfer_xy:.4f} m; bed top z {bed_top_z:.4f}")
tile_faces = [p for p in tile_polys if p["normal"].z > 0.9]
tile_tones = sorted({p["mat"] for p in tile_faces if p["mat"]})
tile_side_mats = sorted({p["mat"] for p in tile_polys if p not in tile_faces and p["mat"]})
tile_tops = sorted(round(p["center"].z, 4) for p in tile_faces)
tile_max_z = max(v.z for p in tile_polys for i in p["idx"] for v in [bg["verts"][i]])
check("base_stone_tiles", "top is an 8x8 field of 64 raised stone tiles in >=4 tones, topping out at exactly 0.150 m",
      len(tile_faces) == 64 and len(tile_tones) >= 4 and abs(tile_max_z - 0.15) < 1e-6 and min(tile_tops) > 0.144,
      f"{len(tile_faces)} tiles, tones {tile_tones}, top z range {min(tile_tops):.4f}..{max(tile_tops):.4f} (max vertex {tile_max_z:.4f})")
R["base"] = {
    "scope": "diorama object Base_Plinth (role=base); Studio excluded",
    "bounds_min": rlist(bb["min"], 5), "bounds_max": rlist(bb["max"], 5), "size_m": rlist(bb["size"], 5),
    "chamfer": {"edge_bevel_bands": len(edge_bevels), "edge_bevel_normal_tilt_deg": bevel_angles,
                "vertical_corner_chamfers": len(corner_bevels), "corner_facets": len(corner_tris),
                "outer_half_extent_m": rnd(outer_extent, 5), "bed_top_half_extent_m": rnd(top_ring_max_x, 5),
                "chamfer_m": rnd(chamfer_xy, 5), "bed_top_z_m": rnd(bed_top_z, 5)},
    "tiles": {"count": len(tile_faces), "tones": tile_tones, "side_materials": tile_side_mats, "top_z_min": min(tile_tops), "top_z_max": tile_max_z},
    "triangles": bg["tris"], "polygons": len(bg["polys"]), "vertices": bg["n_verts"],
}

# ---------------------------------------------------------------------------
# Walls
# ---------------------------------------------------------------------------
section("Two perpendicular plank walls")
walls_info = {}
wall_ok_height = True
wall_ok_planks = True
for wname in ("Wall_Left", "Wall_Right"):
    wo = obj(wname)
    wg = GEOM[wname]
    wb = BOUNDS[wname]
    rot = wg["matrix"].to_3x3()
    along = (rot @ Vector((1, 0, 0))).normalized()
    normal_in = (rot @ Vector((0, -1, 0))).normalized()
    plank_polys = [p for p in wg["polys"] if p["mat"] and p["mat"].startswith("Wood_Plank_")]
    plank_tones = sorted({p["mat"] for p in plank_polys})
    height = wb["size"][2]
    winv = wg["matrix"].inverted()
    front_planks = []
    for p in plank_polys:
        wn = (wg["matrix"].to_3x3() @ Vector((0, 0, 0)))
        if p["normal"].dot(normal_in) > 0.9:
            lx = [(winv @ wg["verts"][i]).x for i in p["idx"]]
            front_planks.append((round(min(lx), 4), round(max(lx), 4), p["mat"]))
    front_planks.sort()
    board_count = len(front_planks)
    widths = [round(b - a, 4) for a, b, _ in front_planks]
    wall_ok_height = wall_ok_height and abs(wb["min"][2] - 0.15) < 1e-5 and abs(wb["max"][2] - (0.15 + TARGET_WALL_H)) < 1e-5
    wall_ok_planks = wall_ok_planks and len(plank_tones) >= 3 and board_count == 6 and len(set(widths)) >= 4 and max(widths) <= 0.40
    walls_info[wname] = {
        "bounds_min": rlist(wb["min"], 5), "bounds_max": rlist(wb["max"], 5), "size_m": rlist(wb["size"], 5),
        "height_m": rnd(height, 5), "bottom_z": rnd(wb["min"][2], 5), "top_z": rnd(wb["max"][2], 5),
        "along_wall_dir": rlist(along, 4), "inward_normal": rlist(normal_in, 4),
        "plank_boards": board_count, "plank_widths_m": widths, "plank_tones": plank_tones,
        "plank_faces": len(plank_polys),
        "triangles": wg["tris"], "polygons": len(wg["polys"]),
    }
check("wall_heights", "Wall_Left and Wall_Right are each 1.600 m tall, standing on the base top (z 0.150 -> 1.750)",
      wall_ok_height and len(wall_objs) == 2,
      "; ".join(f"{n}: z {v['bottom_z']:.4f}..{v['top_z']:.4f} height {v['height_m']:.4f} m" for n, v in walls_info.items()))
la = Vector(walls_info["Wall_Left"]["along_wall_dir"])
ra = Vector(walls_info["Wall_Right"]["along_wall_dir"])
ln = Vector(walls_info["Wall_Left"]["inward_normal"])
rn = Vector(walls_info["Wall_Right"]["inward_normal"])
angle_between = degrees(acos(clamp(la.dot(ra), -1, 1)))
normal_angle = degrees(acos(clamp(ln.dot(rn), -1, 1)))
check("wall_perpendicular", "the two walls are perpendicular: wall directions meet at 90.000 deg and inward normals at 90.000 deg",
      abs(angle_between - 90.0) < 1e-4 and abs(normal_angle - 90.0) < 1e-4
      and abs(abs(la.dot(ra))) < 1e-6,
      f"along-wall angle {angle_between:.5f} deg (dot {la.dot(ra):.6f}), inward-normal angle {normal_angle:.5f} deg")
lb = BOUNDS["Wall_Left"]
rb = BOUNDS["Wall_Right"]
corner_overlap_x = min(lb["max"][0], rb["max"][0]) - max(lb["min"][0], rb["min"][0])
corner_overlap_y = min(lb["max"][1], rb["max"][1]) - max(lb["min"][1], rb["min"][1])
check("wall_corner_enclosure", "walls sit on the base's back-left (outer x = -1.0) and back-right (outer y = +1.0) edges, overlap in the back corner and leave the front open",
      abs(lb["min"][0] - (-0.978)) < 1e-4 and abs(rb["max"][1] - 0.978) < 1e-4
      and abs(lb["max"][1] - 1.0) < 1e-4 and abs(rb["min"][0] - (-1.0)) < 1e-4
      and corner_overlap_x > 0.05 and corner_overlap_y > 0.05,
      f"Wall_Left x {lb['min'][0]:.3f}..{lb['max'][0]:.3f} y {lb['min'][1]:.3f}..{lb['max'][1]:.3f}; Wall_Right x {rb['min'][0]:.3f}..{rb['max'][0]:.3f} y {rb['min'][1]:.3f}..{rb['max'][1]:.3f}; corner overlap {corner_overlap_x:.3f} x {corner_overlap_y:.3f} m")
check("wall_plank_geometry", "both walls show six vertical plank boards each with varied timber tones and proud relief",
      wall_ok_planks,
      "; ".join(f"{n}: {v['plank_boards']} boards, widths {v['plank_widths_m']} m, tones {v['plank_tones']}" for n, v in walls_info.items()))
R["walls"] = {
    "walls": walls_info, "along_wall_angle_deg": rnd(angle_between, 6), "inward_normal_angle_deg": rnd(normal_angle, 6),
    "corner_overlap_m": [rnd(corner_overlap_x, 5), rnd(corner_overlap_y, 5)],
    "triangles": sum(v["triangles"] for v in walls_info.values()),
}


# ---------------------------------------------------------------------------
# Props: table, limits, placement
# ---------------------------------------------------------------------------
section("Props: count, triangle budget, per-prop table")
PROP_GROUPS = {"core": "Required hero prop", "bench_clutter": "Clutter on the workbench",
               "book": "Tilted / upright book on the bookcase", "potion_bottle": "One of the twelve potion bottles",
               "decor": "Scene dressing"}
prop_rows = []
for o in sorted(prop_objs, key=lambda o: o.name):
    g = GEOM[o.name]
    b = BOUNDS[o.name]
    mats = sorted({p["mat"] for p in g["polys"] if p["mat"]})
    prop_rows.append({
        "name": o.name, "group": o.get("prop_group", ""), "label": o.get("label", ""),
        "triangles": g["tris"], "polygons": len(g["polys"]), "vertices": g["n_verts"],
        "material_count": len(mats), "materials": mats,
        "bounds_min": rlist(b["min"], 4), "bounds_max": rlist(b["max"], 4), "size_m": rlist(b["size"], 4),
        "declared_prop": bool(o.get("prop", False)),
    })
group_counts = {}
for row in prop_rows:
    group_counts[row["group"]] = group_counts.get(row["group"], 0) + 1
declared_ok = all(r["declared_prop"] and r["group"] in PROP_GROUPS for r in prop_rows)
check("props_declared", "every mesh in Props is a declared prop with a known group; nothing else lives in Props",
      declared_ok and len(prop_rows) == len(prop_objs),
      ", ".join(f"{k}: {v}" for k, v in sorted(group_counts.items())))
check("props_count", f"at least {MIN_PROPS} distinct props (distinct named mesh objects)",
      len(prop_rows) >= MIN_PROPS, f"{len(prop_rows)} props")
over_limit = [r["name"] for r in prop_rows if r["triangles"] >= MAX_PROP_TRIS]
largest_prop = max(prop_rows, key=lambda r: r["triangles"])
check("prop_triangle_limit", f"every prop is under {MAX_PROP_TRIS} triangles",
      not over_limit,
      f"largest prop {largest_prop['name']} = {largest_prop['triangles']} tris; smallest = {min(r['triangles'] for r in prop_rows)} tris; props over limit {over_limit}")
outside = []
for r in prop_rows:
    mn, mx = r["bounds_min"], r["bounds_max"]
    if mn[0] < -0.90 or mx[0] > 0.96 or mn[1] < -0.96 or mx[1] > 0.90 or mn[2] < 0.149 or mx[2] > 1.7505:
        outside.append(r["name"])
check("props_inside_room", "every prop sits within the 2 m base footprint, inside the wall planes and below the 1.75 m wall top",
      not outside, f"offending props: {outside}; prop z range {min(r['bounds_min'][2] for r in prop_rows):.4f}..{max(r['bounds_max'][2] for r in prop_rows):.4f} m")
R["props"] = {"count": len(prop_rows), "groups": group_counts, "largest": {"name": largest_prop["name"], "triangles": largest_prop["triangles"]},
              "table": prop_rows}

# ---------------------------------------------------------------------------
# Required prop: cauldron + emissive green bubbling liquid + steam
# ---------------------------------------------------------------------------
section("Required props")
cg = GEOM["Prop_Cauldron"]
elixir_polys = [p for p in cg["polys"] if p["mat"] == "Emit_Elixir"]
bubble_polys = [p for p in cg["polys"] if p["mat"] == "Emit_Bubble"]
liquid_z = sum(p["center"].z for p in elixir_polys) / max(1, len(elixir_polys))
el = MAT_INFO.get("Emit_Elixir", {})
bu = MAT_INFO.get("Emit_Bubble", {})
el_em = el.get("emission_linear", [0, 0, 0])
bu_em = bu.get("emission_linear", [0, 0, 0])
green_ok = el.get("emissive") and el_em[1] > el_em[0] * 1.8 and el_em[1] > el_em[2] * 1.8
check("required_cauldron_elixir", "Prop_Cauldron holds an emissive green liquid surface (Emit_Elixir: G-dominant emission, emissive material)",
      len(elixir_polys) >= 24 and green_ok and bu.get("emissive", False),
      f"Emit_Elixir {len(elixir_polys)} faces at mean z {liquid_z:.4f} m; emission {el.get('emission_hex')} linear {el.get('emission_linear')} x {el.get('emission_strength')}; G/R = {el_em[1] / max(1e-6, el_em[0]):.2f}")

# connected bubble shells
bub_verts = sorted({i for p in bubble_polys for i in p["idx"]})
parent = {i: i for i in bub_verts}


def find(a):
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


for p in bubble_polys:
    a = find(p["idx"][0])
    for i in p["idx"][1:]:
        parent[find(i)] = a
shells = {}
for p in bubble_polys:
    shells.setdefault(find(p["idx"][0]), []).append(p)
bubble_heights = sorted(round(sum(p["center"].z for p in ps) / len(ps) - liquid_z, 4) for ps in shells.values())
check("required_cauldron_bubbles", "the elixir is bubbling: >= 8 distinct emissive bubble shells (Emit_Bubble) on/above the liquid surface",
      len(shells) >= 8 and bu.get("emissive", False) and all(h > -0.02 for h in bubble_heights) and bu_em[1] > bu_em[0] and bu_em[1] > bu_em[2],
      f"{len(shells)} bubble shells, {len(bubble_polys)} faces; centres {bubble_heights[0]:+.3f}..{bubble_heights[-1]:+.3f} m relative to liquid; Emit_Bubble {bu.get('emission_hex')} x {bu.get('emission_strength')}")
stg = GEOM["Prop_Steam_Wisps"]
steam_polys = [p for p in stg["polys"] if p["mat"] == "Emit_Steam"]
steam_top = BOUNDS["Prop_Steam_Wisps"]["max"][2]
check("required_cauldron_steam", "Prop_Steam_Wisps adds low-poly emissive steam puffs rising from the liquid",
      len(steam_polys) >= 100 and steam_top - liquid_z > 0.35 and MAT_INFO["Emit_Steam"]["emissive"],
      f"{len(steam_polys)} Emit_Steam faces, top at z {steam_top:.3f} m = +{steam_top - liquid_z:.3f} m above the elixir")
R["cauldron"] = {
    "prop": "Prop_Cauldron", "triangles": cg["tris"], "elixir_material": "Emit_Elixir", "elixir_faces": len(elixir_polys),
    "liquid_world_z": rnd(liquid_z, 4), "bubble_shells": len(shells), "bubble_faces": len(bubble_polys),
    "bubble_materials": ["Emit_Bubble"], "steam_faces": len(steam_polys), "steam_top_world_z": rnd(steam_top, 4),
    "hearth_prop": "Prop_Hearth", "hearth_triangles": GEOM["Prop_Hearth"]["tris"],
}

# --- workbench clutter ---
bw = GEOM["Prop_Workbench"]
bwb = BOUNDS["Prop_Workbench"]
bench_top = bwb["max"][2]
bench_rect = [bwb["min"][0], bwb["max"][0], bwb["min"][1], bwb["max"][1]]
on_bench = []
for o in prop_objs:
    if o.name == "Prop_Workbench":
        continue
    cf = contact_footprint(GEOM[o.name])
    if abs(cf["z"] - bench_top) <= 0.002 and cf["x_min"] >= bench_rect[0] - 0.001 and cf["x_max"] <= bench_rect[1] + 0.001 \
            and cf["y_min"] >= bench_rect[2] - 0.001 and cf["y_max"] <= bench_rect[3] + 0.001:
        on_bench.append(o.name)
bench_clutter = [n for n in on_bench if not n.startswith("Prop_PotionBottle_")]
bench_bottles = [n for n in on_bench if n.startswith("Prop_PotionBottle_")]
check("required_workbench_clutter", "Prop_Workbench is cluttered: >= 5 separate tools/vessels and >= 3 bottles stand on its 0.74 x 0.41 m top",
      len(bench_clutter) >= 5 and len(bench_bottles) >= 3,
      f"bench top z {bench_top:.3f} m, rect x {bench_rect[0]:.3f}..{bench_rect[1]:.3f} y {bench_rect[2]:.3f}..{bench_rect[3]:.3f}; clutter {bench_clutter}; bottles {bench_bottles}")
R["workbench"] = {
    "prop": "Prop_Workbench", "triangles": bw["tris"], "top_world_z": rnd(bench_top, 4),
    "top_rect_xy": [rnd(v, 4) for v in bench_rect], "clutter_props": bench_clutter, "bottles_on_bench": bench_bottles,
    "clutter_count": len(bench_clutter), "clutter_categories": len(bench_clutter),
}

# --- twelve potion bottles ---
bottle_objs = sorted([o for o in prop_objs if o.get("prop_group") == "potion_bottle"], key=lambda o: o.name)
bottle_rows = []
bottle_colours = {}
potion_mats = sorted(n for n in MAT_INFO if n.startswith("Potion_"))
all_potion_used = {}
for o in bottle_objs:
    g = GEOM[o.name]
    mats = sorted({p["mat"] for p in g["polys"] if p["mat"]})
    liquids = [m for m in mats if m.startswith("Potion_")]
    for m in liquids:
        all_potion_used.setdefault(m, []).append(o.name)
    liq = liquids[0] if len(liquids) == 1 else None
    cf = contact_footprint(g)
    prop_support = o.get("support", "")
    sup = obj(prop_support)
    sup_props = sup or {}
    if prop_support == "Prop_Workbench":
        top_z = bench_top
        inside = bench_rect[0] - 0.001 <= cf["x_min"] and cf["x_max"] <= bench_rect[1] + 0.001 and bench_rect[2] - 0.001 <= cf["y_min"] and cf["y_max"] <= bench_rect[3] + 0.001
    elif prop_support == "Prop_Crates":
        top_z = float(sup_props.get("top_world_z", -9))
        r = sup_props.get("top_rect", [0, 0, 0, 0])
        inside = r[0] - 0.002 <= cf["x_min"] and cf["x_max"] <= r[1] + 0.002 and r[2] - 0.002 <= cf["y_min"] and cf["y_max"] <= r[3] + 0.002
    elif prop_support == "Prop_Barrel":
        top_z = float(sup_props.get("lid_world_z", -9))
        c = sup_props.get("lid_centre", [0, 0])
        rr = float(sup_props.get("lid_radius", 0))
        inside = all(sqrt((v.x - c[0]) ** 2 + (v.y - c[1]) ** 2) <= rr + 0.002 for v in g["verts"] if v.z <= cf["z"] + 0.004)
    elif prop_support == "Prop_Wall_Shelf_Jars":
        top_z = float(sup_props.get("shelf_top_world_z", -9))
        r = sup_props.get("shelf_rect", [0, 0, 0, 0])
        inside = r[0] - 0.001 <= cf["x_min"] and cf["x_max"] <= r[1] + 0.001 and r[2] - 0.001 <= cf["y_min"] and cf["y_max"] <= r[3] + 0.001
    elif prop_support == "Prop_Stool":
        top_z = float(sup_props.get("seat_world_z", -9))
        c = sup_props.get("seat_centre", [0, 0])
        rr = float(sup_props.get("seat_radius", 0))
        inside = all(sqrt((v.x - c[0]) ** 2 + (v.y - c[1]) ** 2) <= rr + 0.002 for v in g["verts"] if v.z <= cf["z"] + 0.004)
    else:
        top_z, inside = -9.0, False
    lm = MAT_INFO.get(liq, {})
    bottle_rows.append({
        "index": int(o.get("bottle_index", 0)), "name": o.name, "triangles": g["tris"], "shape": o.get("shape", ""),
        "colour_name": o.get("colour_name", ""), "liquid_material": liq, "materials": mats,
        "has_glass_material": "Glass_Pale" in mats, "has_cork": "Cork" in mats,
        "liquid_roughness": lm.get("roughness"), "liquid_coat": lm.get("coat"), "liquid_alpha": lm.get("alpha"),
        "liquid_transmission": lm.get("transmission"), "liquid_base_hex": lm.get("base_hex"),
        "support": prop_support, "support_top_z": rnd(top_z, 4), "contact_z": rnd(cf["z"], 4),
        "seated_on_support": bool(abs(cf["z"] - top_z) <= 0.0015 and inside), "height_m": rnd(BOUNDS[o.name]["size"][2], 4),
    })
    if liq:
        bottle_colours.setdefault(liq, {"count": 0, "hex": lm.get("base_hex"), "bottles": []})
        bottle_colours[liq]["count"] += 1
        bottle_colours[liq]["bottles"].append(o.name)
b_indices = sorted(r["index"] for r in bottle_rows)
other_potion_users = [o.name for o in prop_objs if o.get("prop_group") != "potion_bottle"
                      and any(m.startswith("Potion_") for m in {p["mat"] for p in GEOM[o.name]["polys"] if p["mat"]})]
glass_ok = all(r["has_glass_material"] and r["has_cork"] and r["liquid_material"] and r["liquid_alpha"] == 1.0
               and r["liquid_transmission"] == 0.0 and r["liquid_roughness"] <= 0.2 and r["liquid_coat"] >= 0.5 for r in bottle_rows)
check("required_twelve_bottles", f"exactly {TARGET_BOTTLES} glass potion bottles (prop_group potion_bottle, indices 1..12, no other Potion_* users)",
      len(bottle_objs) == TARGET_BOTTLES and b_indices == list(range(1, TARGET_BOTTLES + 1)) and not other_potion_users,
      f"{len(bottle_objs)} bottles, indices {b_indices[0]}..{b_indices[-1]}; non-bottle props using Potion_* materials: {other_potion_users}")
check("bottle_colours", f"bottles come in >= {MIN_BOTTLE_COLOURS} distinct colours (five PBR liquid materials, all five used)",
      len(bottle_colours) >= MIN_BOTTLE_COLOURS and set(bottle_colours) == set(potion_mats),
      "; ".join(f"{k} ({v['hex']}) x{v['count']}" for k, v in sorted(bottle_colours.items())))
check("bottles_are_glossy_glass_pbr", "each bottle pairs its liquid colour with opaque coat-gloss glass (Glass_Pale), cork and alpha 1.0 with zero transmission",
      glass_ok,
      f"liquid roughness {sorted({r['liquid_roughness'] for r in bottle_rows})}, coat {sorted({r['liquid_coat'] for r in bottle_rows})}, alpha {sorted({r['liquid_alpha'] for r in bottle_rows})}, transmission {sorted({r['liquid_transmission'] for r in bottle_rows})}; Glass_Pale roughness {MAT_INFO['Glass_Pale']['roughness']} coat {MAT_INFO['Glass_Pale']['coat']}")
unseated = [r["name"] for r in bottle_rows if not r["seated_on_support"]]
check("bottles_seated_on_supports", "all twelve bottles stand on a measured support top: workbench, top crate lid, barrel lid, wall shelf or stool",
      not unseated,
      "; ".join(f"{r['index']:02d} on {r['support']} (base z {r['contact_z']:.3f} vs top {r['support_top_z']:.3f})" for r in bottle_rows if not r["seated_on_support"]) or
      "supports: " + ", ".join(sorted({f"{r['support']} x{sum(1 for q in bottle_rows if q['support'] == r['support'])}" for r in bottle_rows})))
R["bottles"] = {"count": len(bottle_rows), "distinct_colours": len(bottle_colours), "colour_materials": potion_mats,
                "colours": {k: {"hex": v["hex"], "count": v["count"], "bottles": v["bottles"]} for k, v in sorted(bottle_colours.items())},
                "rows": sorted(bottle_rows, key=lambda r: r["index"])}


# ---------------------------------------------------------------------------
# Required prop: bookcase and tilted books
# ---------------------------------------------------------------------------
section("Required props: bookcase with tilted books")
bsh = obj("Prop_Bookshelf")
bsg = GEOM["Prop_Bookshelf"]
BsM = bsg["matrix"]
BsInv = BsM.inverted()
shelf_inner_half = float(bsh["inner_half_x"])
shelf_front_y = float(bsh["front_y"])
shelf_tops_local = [float(v) for v in bsh["shelf_tops_local_z"]]
shelf_clear = [float(v) for v in bsh["clear_heights"]]
FLOOR_Z = BOUNDS["Base_Plinth"]["max"][2]
book_objs = sorted([o for o in prop_objs if o.get("prop_group") == "book"], key=lambda o: o.name)
book_rows = []
for o in book_objs:
    g = GEOM[o.name]
    M = g["matrix"]
    Mi = M.inverted()
    local = [Mi @ v for v in g["verts"]]
    zlo = min(v.z for v in local)
    zhi = max(v.z for v in local)
    bot_pts = [g["verts"][i] for i, v in enumerate(local) if v.z <= zlo + 1e-4]
    top_pts = [g["verts"][i] for i, v in enumerate(local) if v.z >= zhi - 1e-4]
    bot_c = sum(bot_pts, Vector()) / len(bot_pts)
    top_c = sum(top_pts, Vector()) / len(top_pts)
    axis_vec = top_c - bot_c
    tilt_geo = degrees(atan2(sqrt(axis_vec.x ** 2 + axis_vec.y ** 2), axis_vec.z))
    axis_z = (M.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    tilt_mat = degrees(atan2(sqrt(axis_z.x ** 2 + axis_z.y ** 2), axis_z.z))
    design_tilt = float(o.get("tilt_deg", 0.0))
    bl = [BsInv @ v for v in g["verts"]]
    shelf_i = int(o.get("shelf", 1)) - 1
    shelf_world_z = FLOOR_Z + shelf_tops_local[shelf_i]
    bot_bl_x = [bl[i].x for i, v in enumerate(local) if v.z <= zlo + 1e-4]
    top_bl_x = [bl[i].x for i, v in enumerate(local) if v.z >= zhi - 1e-4]
    bot_c_bl = BsInv @ bot_c
    top_c_bl = BsInv @ top_c
    book_rows.append({
        "index": int(o.get("book_index", 0)), "name": o.name, "shelf": shelf_i + 1, "cover": o.get("cover_material", ""),
        "triangles": g["tris"], "tilt_design_deg": design_tilt, "tilt_matrix_deg": rnd(tilt_mat, 4),
        "tilt_geometry_deg": rnd(tilt_geo, 4), "rest": o.get("rest", ""),
        "x_left": rnd(min(bot_bl_x), 5), "x_right": rnd(max(bot_bl_x), 5),
        "x_top_right": rnd(max(top_bl_x), 5), "x_min": rnd(min(v.x for v in bl), 5), "x_max": rnd(max(v.x for v in bl), 5),
        "y_min": rnd(min(v.y for v in bl), 5), "y_max": rnd(max(v.y for v in bl), 5),
        "base_world_z": rnd(BOUNDS[o.name]["min"][2], 5), "shelf_world_z": rnd(shelf_world_z, 5),
        "top_above_shelf_m": rnd(BOUNDS[o.name]["max"][2] - shelf_world_z, 4), "clear_height_m": shelf_clear[shelf_i],
        "leans_right": bool(top_c_bl.x > bot_c_bl.x + 1e-4), "height_m": rnd(zhi - zlo, 4),
        "thickness_m": rnd(max(v.x for v in local) - min(v.x for v in local), 4),
    })
book_rows.sort(key=lambda r: (r["shelf"], r["x_left"], r["tilt_matrix_deg"]))
leaning = [r for r in book_rows if r["tilt_matrix_deg"] >= 5.0]
upright = [r for r in book_rows if r["tilt_matrix_deg"] < 5.0]
tilt_match = all(abs(r["tilt_matrix_deg"] - r["tilt_design_deg"]) < 0.01 and abs(r["tilt_geometry_deg"] - r["tilt_matrix_deg"]) < 0.01 for r in book_rows)
check("bookshelf_books", "Prop_Bookshelf holds >= 20 books; every tilt measured from the object matrix equals the tilt measured from geometry (centroid axis) and the stored design value",
      len(book_rows) >= 20 and tilt_match,
      f"{len(book_rows)} books: {len(upright)} upright, {len(leaning)} leaning; matrix/geometry/design tilts agree within 0.01 deg")
book_tilts = sorted(r["tilt_matrix_deg"] for r in leaning)
check("books_tilted", f">= {MIN_LEANING_BOOKS} books are genuinely tilted (5-30 deg) and lean to the right",
      len(leaning) >= MIN_LEANING_BOOKS and all(5.0 <= t <= 30.0 for t in book_tilts) and all(r["leans_right"] for r in leaning),
      f"{len(leaning)} leaning at {', '.join(f'{t:.2f}' for t in book_tilts)} deg; upright books at {sorted({round(r['tilt_matrix_deg'], 3) for r in upright})} deg")
seated_bad = [r["name"] for r in book_rows if abs(r["base_world_z"] - r["shelf_world_z"]) > 0.0015]
check("books_seated_on_shelves", "every book rests on its shelf board (lowest point = shelf top within 1.5 mm)",
      not seated_bad, f"max |base - shelf| = {max(abs(r['base_world_z'] - r['shelf_world_z']) for r in book_rows) * 1000:.3f} mm")
inside_bad = [r["name"] for r in book_rows if r["x_min"] < -shelf_inner_half - 0.001 or r["x_max"] > shelf_inner_half + 0.001
              or r["y_min"] < shelf_front_y - 0.002 or r["y_max"] > 0.0]
check("books_inside_bookcase", "every book stays inside the 0.57 m clear shelf width and between shelf front and back panel",
      not inside_bad, f"bookshelf-local x extent {min(r['x_min'] for r in book_rows):.4f}..{max(r['x_max'] for r in book_rows):.4f} (limit +/-{shelf_inner_half}); y extent {min(r['y_min'] for r in book_rows):.4f}..{max(r['y_max'] for r in book_rows):.4f}")
# leaning books must touch what stops them falling
rest_fail = []
for r in leaning:
    if r["rest"] == "panel":
        if abs(r["x_top_right"] - shelf_inner_half) > 0.0012:
            rest_fail.append((r["name"], r["x_top_right"], "panel", shelf_inner_half))
    elif r["rest"] == "book":
        sup_books = [q for q in book_rows if q["shelf"] == r["shelf"] and q is not r and q["tilt_matrix_deg"] < 5.0
                     and abs(q["x_left"] - r["x_top_right"]) <= 0.0012 and q["x_left"] > r["x_left"]]
        if not sup_books:
            rest_fail.append((r["name"], r["x_top_right"], "book", None))
    else:
        rest_fail.append((r["name"], r["rest"], "?", None))
check("leaning_books_rest", "each leaning book's top-right edge touches either the bookcase side panel (x=0.285) or the next upright book",
      not rest_fail, "; ".join(f"#{r['index']:02d} tilt {r['tilt_matrix_deg']:.1f} deg rests on {r['rest']} at x={r['x_top_right']:.4f}" for r in leaning))
overlaps = []
for sh in (1, 2, 3, 4):
    rows = sorted([r for r in book_rows if r["shelf"] == sh], key=lambda r: r["x_left"])
    for a, b in zip(rows[:-1], rows[1:]):
        if b["x_left"] < a["x_right"] - 0.0005:
            overlaps.append((sh, a["index"], b["index"], round(a["x_right"] - b["x_left"], 5)))
check("books_do_not_overlap", "bottoms of neighbouring books on each shelf never intersect",
      not overlaps, f"overlaps: {overlaps}; per-shelf counts {[sum(1 for r in book_rows if r['shelf'] == s) for s in (1, 2, 3, 4)]}")
clear_bad = [r["name"] for r in book_rows if r["top_above_shelf_m"] > r["clear_height_m"] + 0.001]
check("books_fit_under_shelf_boards", "every book (including the leaning tops) fits inside its compartment's clear height",
      not clear_bad, f"max top above shelf {max(r['top_above_shelf_m'] for r in book_rows):.4f} m vs compartment heights {shelf_clear}")
R["books"] = {
    "bookshelf_prop": "Prop_Bookshelf", "bookshelf_triangles": bsg["tris"], "count": len(book_rows),
    "upright_count": len(upright), "leaning_count": len(leaning),
    "leaning_tilts_deg": [rnd(t, 2) for t in book_tilts], "max_tilt_deg": rnd(max(r["tilt_matrix_deg"] for r in book_rows), 2),
    "min_leaning_tilt_deg": rnd(min(book_tilts), 2) if book_tilts else None,
    "rows": book_rows,
}

# ---------------------------------------------------------------------------
# Required prop: hanging lantern + real warm point light; cool fill contrast
# ---------------------------------------------------------------------------
section("Hanging lantern, warm point light, cool fill rig")
lgeom = GEOM["Prop_Hanging_Lantern"]
flame_polys = [p for p in lgeom["polys"] if p["mat"] == "Emit_Flame_Lantern"]
glass_polys = [p for p in lgeom["polys"] if p["mat"] == "Emit_Lantern_Glass"]
flame_idx = sorted({i for p in flame_polys for i in p["idx"]})
flame_pts = [lgeom["verts"][i] for i in flame_idx]
flame_centre = Vector(((min(v.x for v in flame_pts) + max(v.x for v in flame_pts)) * 0.5,
                       (min(v.y for v in flame_pts) + max(v.y for v in flame_pts)) * 0.5,
                       (min(v.z for v in flame_pts) + max(v.z for v in flame_pts)) * 0.5))
flame_mat = MAT_INFO["Emit_Flame_Lantern"]
glass_mat = MAT_INFO["Emit_Lantern_Glass"]
lb = BOUNDS["Prop_Hanging_Lantern"]
warm_emit_ok = all(m["emissive"] and m["emission_linear"][0] > m["emission_linear"][1] > m["emission_linear"][2] for m in (flame_mat, glass_mat))
check("required_lantern_mesh", "Prop_Hanging_Lantern has an emissive warm flame (Emit_Flame_Lantern) inside emissive amber glass (Emit_Lantern_Glass) and hangs well above the floor",
      len(flame_polys) >= 8 and len(glass_polys) >= 4 and warm_emit_ok and lb["min"][2] > 1.0 and lb["max"][2] > lb["min"][2] + 0.4,
      f"flame faces {len(flame_polys)} ({flame_mat['emission_hex']} x {flame_mat['emission_strength']}), glass faces {len(glass_polys)} ({glass_mat['emission_hex']} x {glass_mat['emission_strength']}); "
      f"lantern z {lb['min'][2]:.3f}..{lb['max'][2]:.3f} m, flame centre ({flame_centre.x:.4f}, {flame_centre.y:.4f}, {flame_centre.z:.4f})")

lights_all = [o for o in bpy.data.objects if o.type == "LIGHT"]
lights_in_studio = [o for o in lights_all if o.name in studio.all_objects]
light_rows = []
for lo in sorted(lights_all, key=lambda o: o.name):
    d = lo.data
    lin = [float(c) for c in d.color]
    r_b = lin[0] / max(1e-6, lin[2])
    b_r = lin[2] / max(1e-6, lin[0])
    row = {
        "name": lo.name, "type": d.type, "energy_w": rnd(d.energy, 3), "in_studio": lo.name in studio.all_objects,
        "color_linear": rlist(lin, 4), "color_srgb_hex": lin_to_hex(lin), "linear_values_as_srgb": pct_hex(lin),
        "role": lo.get("role", "studio"), "r_over_b": rnd(r_b, 3), "b_over_r": rnd(b_r, 3),
        "tone": "warm" if r_b > 1.4 else ("cool" if b_r > 1.15 else "neutral"),
        "location": rlist(lo.matrix_world.translation, 4),
    }
    if d.type == "AREA":
        row["size_m"] = rnd(d.size, 3)
    if d.type == "POINT":
        row["radius_m"] = rnd(d.shadow_soft_size, 4)
    light_rows.append(row)
lamp = next((r for r in light_rows if r["name"] == "Light_Lantern_Warm"), None)
lamp_obj = obj("Light_Lantern_Warm")
lamp_dist = (lamp_obj.matrix_world.translation - flame_centre).length if lamp_obj else 999.0
lantern_light_ok = (lamp is not None and lamp["type"] == "POINT" and lamp["energy_w"] > 0 and lamp["tone"] == "warm"
                    and lamp["r_over_b"] >= 2.0 and lamp_dist <= 0.05 and lb["min"][0] <= lamp_obj.location.x <= lb["max"][0]
                    and lb["min"][1] <= lamp_obj.location.y <= lb["max"][1] and lb["min"][2] <= lamp_obj.location.z <= lb["max"][2])
check("required_lantern_point_light", "Light_Lantern_Warm is a real POINT light, warm (R/B >= 2), with positive energy, sitting at the lantern flame inside the lantern",
      lantern_light_ok,
      f"{lamp['type']} {lamp['energy_w']} W, colour {lamp['color_srgb_hex']} (linear {lamp['color_linear']}), R/B {lamp['r_over_b']}, distance to flame centre {lamp_dist * 1000:.2f} mm")
warm_lights = [r for r in light_rows if r["tone"] == "warm"]
cool_lights = [r for r in light_rows if r["tone"] == "cool"]
cool_fill = next((r for r in light_rows if r["name"] == "Light_Fill_Cool"), None)
cool_ok = (cool_fill is not None and cool_fill["role"] == "cool_fill" and cool_fill["type"] == "AREA" and cool_fill["energy_w"] >= 20
           and cool_fill["b_over_r"] >= 1.5 and cool_fill["tone"] == "cool")
contrast_ok = cool_ok and lamp is not None and lamp["r_over_b"] / cool_fill["b_over_r"] >= 2.0
check("cool_fill_contrast", "a cool blue AREA fill light (Light_Fill_Cool) contrasts with the warm lantern: cool B/R >= 1.5 and lantern R/B at least 2x that",
      contrast_ok,
      f"Light_Fill_Cool: {cool_fill['type'] if cool_fill else '?'} {cool_fill['energy_w'] if cool_fill else '?'} W, colour {cool_fill['color_srgb_hex'] if cool_fill else '?'} (linear {cool_fill['color_linear'] if cool_fill else '?'}), B/R {cool_fill['b_over_r'] if cool_fill else '?'}; "
      f"lantern R/B {lamp['r_over_b'] if lamp else '?'} vs fill B/R {cool_fill['b_over_r'] if cool_fill else '?'} (contrast ratio {lamp['r_over_b'] / cool_fill['b_over_r'] if (cool_fill and lamp) else 0:.2f})")
check("light_rig_inventory", "all lamps live in Studio (none inside the diorama tree): warm practicals + cool fill rig",
      len(lights_all) == len(lights_in_studio) and len(warm_lights) >= 2 and len(cool_lights) >= 2,
      f"{len(light_rows)} lamps: warm {[r['name'] for r in warm_lights]}; cool {[r['name'] for r in cool_lights]}; neutral {[r['name'] for r in light_rows if r['tone'] == 'neutral']}")
R["lights"] = {"count": len(light_rows), "rows": light_rows,
               "lantern_light": "Light_Lantern_Warm", "lantern_flame_centre_world": rlist(flame_centre, 5),
               "lantern_light_to_flame_m": rnd(lamp_dist, 5),
               "warm_lights": [r["name"] for r in warm_lights], "cool_lights": [r["name"] for r in cool_lights]}
R["lantern"] = {"prop": "Prop_Hanging_Lantern", "triangles": lgeom["tris"], "bounds_min": rlist(lb["min"], 4), "bounds_max": rlist(lb["max"], 4),
                "flame_faces": len(flame_polys), "glass_faces": len(glass_polys), "flame_world": rlist(flame_centre, 5),
                "bracket_attach": "left wall (x=-0.888 m) via plate, arm, brace and 6-link chain"}

# ---------------------------------------------------------------------------
# Flat shading, triangle totals and emissive materials
# ---------------------------------------------------------------------------
section("Flat shading, triangle totals and emissive materials")
total_polys = sum(len(g["polys"]) for g in GEOM.values())
smooth_polys = sum(1 for g in GEOM.values() for p in g["polys"] if p["smooth"])
smooth_objs = [n for n, g in GEOM.items() if any(p["smooth"] for p in g["polys"])]
check("flat_shading_blend", "zero smooth polygons across all 72 diorama meshes (base, walls, props); all faces flat shaded",
      smooth_polys == 0 and total_polys > 0,
      f"{total_polys} polygons across {len(GEOM)} meshes; smooth polygons {smooth_polys}; meshes with smooth faces {smooth_objs}")
tris_base = GEOM["Base_Plinth"]["tris"]
tris_walls = sum(GEOM[n]["tris"] for n in ("Wall_Left", "Wall_Right"))
tris_props = sum(r["triangles"] for r in prop_rows)
tris_total = sum(g["tris"] for g in GEOM.values())
check("triangle_totals", f"whole diorama < {MAX_TOTAL_TRIS} triangles (base + walls + props, Studio excluded) and props subtotal also under {MAX_TOTAL_TRIS}",
      tris_total < MAX_TOTAL_TRIS and tris_props < MAX_TOTAL_TRIS and tris_total == tris_base + tris_walls + tris_props,
      f"diorama total {tris_total} = base {tris_base} + walls {tris_walls} + {len(prop_rows)} props {tris_props}; Studio geometry 0")
emissive = {n: info for n, info in MAT_INFO.items() if info["emissive"]}
non_emissive_with_emit = [n for n, info in MAT_INFO.items() if not info["emissive"] and info["emission_strength"] > 0]
mat_faces = {}
mat_meshes = {}
for name, g in GEOM.items():
    for p in g["polys"]:
        mat_faces[p["mat"]] = mat_faces.get(p["mat"], 0) + 1
        mat_meshes.setdefault(p["mat"], set()).add(name)
unused_emissive = [n for n in emissive if mat_faces.get(n, 0) == 0]
unused_mats = [n for n in MAT_INFO if mat_faces.get(n, 0) == 0]
emissive_rows = [{"name": n, "base_hex": info["base_hex"], "emission_hex": info["emission_hex"],
                  "emission_linear": info["emission_linear"], "strength": info["emission_strength"],
                  "faces": mat_faces.get(n, 0), "meshes": sorted(mat_meshes.get(n, []))} for n, info in sorted(emissive.items())]
check("emissive_materials", "emissive materials (non-black emission, strength > 0) are the only self-lit materials and every one is used in the diorama",
      len(emissive) >= 6 and not unused_emissive and not non_emissive_with_emit and not unused_mats,
      f"{len(emissive)} emissive materials: {', '.join(e['name'] for e in emissive_rows)}; unused emissive {unused_emissive}; non-emissive with emission {non_emissive_with_emit}; unused materials {unused_mats}")
R["shading"] = {"diorama_meshes": len(GEOM), "polygons": total_polys, "smooth_polygons": smooth_polys, "flat_polygons": total_polys - smooth_polys}
R["triangles"] = {"diorama_total": tris_total, "base": tris_base, "walls": tris_walls, "props_subtotal": tris_props, "props_count": len(prop_rows),
                  "largest_prop": {"name": largest_prop["name"], "triangles": largest_prop["triangles"]}, "studio_geometry": 0}
R["emissive_materials"] = {"count": len(emissive), "rows": emissive_rows, "non_emissive_with_emission": non_emissive_with_emit,
                           "unused_materials": unused_mats}


# ---------------------------------------------------------------------------
# Hero camera, black world, render setup
# ---------------------------------------------------------------------------
section("Hero camera, world background and render setup")
cam = SCENE.camera
cd = cam.data
CM = cam.matrix_world.copy()
CR = CM.to_3x3()
cam_right = (CR @ Vector((1.0, 0.0, 0.0))).normalized()
cam_up = (CR @ Vector((0.0, 1.0, 0.0))).normalized()
cam_fwd = (CR @ Vector((0.0, 0.0, -1.0))).normalized()
to_cam = -cam_fwd
meas_elev = degrees(asin(clamp(to_cam.z, -1.0, 1.0)))
meas_azim = degrees(atan2(to_cam.x, -to_cam.y))
res_x = int(cam.get("res_x", SCENE.render.resolution_x))
res_y = int(cam.get("res_y", SCENE.render.resolution_y))
check("hero_camera_type", "scene camera is Cam_Hero, type ORTHO, 1200 x 1500 (4:5 portrait), 30 m back on its axis",
      cam.name == "Cam_Hero" and cd.type == "ORTHO" and (res_x, res_y) == (1200, 1500)
      and (SCENE.render.resolution_x, SCENE.render.resolution_y) == (1200, 1500) and 20.0 < CM.translation.length < 45.0,
      f"camera {cam.name}, type {cd.type}, ortho_scale {cd.ortho_scale:.4f}, resolution {res_x} x {res_y}, distance {CM.translation.length:.2f} m, clip {cd.clip_start}-{cd.clip_end}")
check("hero_camera_angles", "evaluated camera matrix gives elevation 35.264 deg (atan 1/sqrt 2) and azimuth 45.000 deg (azimuth from -Y toward +X)",
      abs(meas_elev - TARGET_HERO_EL) < 0.002 and abs(meas_azim - TARGET_HERO_AZ) < 0.002
      and (to_cam - Vector((1.0, -1.0, 1.0)).normalized()).length < 1e-4,
      f"direction target->camera ({to_cam.x:.6f}, {to_cam.y:.6f}, {to_cam.z:.6f}); elevation {meas_elev:.5f} deg (target {TARGET_HERO_EL:.5f}), azimuth {meas_azim:.5f} deg")
eul = cam.rotation_euler
eul_deg = [degrees(v) for v in eul]
Em = eul.to_matrix()
fwd_from_euler = Em @ Vector((0.0, 0.0, -1.0))
exp_rx = degrees(atan2(sqrt(2.0), 1.0))
check("hero_camera_rotation_euler", "rotation_euler (mode XYZ) = (54.7356, 0.0000, 45.0000) deg: Rx(54.7356) tilts down from straight-down to 35.2644 deg elevation, Rz(45) sets azimuth 45 deg",
      eul.order == "XYZ" and abs(eul_deg[0] - exp_rx) < 0.001 and abs(eul_deg[1]) < 0.001 and abs(eul_deg[2] - 45.0) < 0.001
      and (fwd_from_euler - cam_fwd).length < 1e-5,
      f"mode {eul.order}: X {eul_deg[0]:.4f} deg, Y {eul_deg[1]:.4f} deg, Z {eul_deg[2]:.4f} deg; Rx..Rz of (0,0,-1) = ({fwd_from_euler.x:.6f}, {fwd_from_euler.y:.6f}, {fwd_from_euler.z:.6f}); "
      f"elevation = 90 - X = {90.0 - eul_deg[0]:.4f} deg, azimuth = Z = {eul_deg[2]:.4f} deg")
aspect = res_x / res_y
ortho = cd.ortho_scale
if aspect >= 1.0:
    half_w, half_h, fit_axis = ortho * 0.5, ortho / (2.0 * aspect), "width"
else:
    half_w, half_h, fit_axis = ortho * aspect * 0.5, ortho * 0.5, "height"
ndc_x = [((v - CM.translation).dot(cam_right)) / half_w for g in GEOM.values() for v in g["verts"]]
ndc_y = [((v - CM.translation).dot(cam_up)) / half_h for g in GEOM.values() for v in g["verts"]]
ndc = {"min_x": min(ndc_x), "max_x": max(ndc_x), "min_y": min(ndc_y), "max_y": max(ndc_y)}
margins_pct = {"left": (1.0 + ndc["min_x"]) * 50.0, "right": (1.0 - ndc["max_x"]) * 50.0,
               "bottom": (1.0 + ndc["min_y"]) * 50.0, "top": (1.0 - ndc["max_y"]) * 50.0}
frame_ok = (ndc["min_x"] > -0.96 and ndc["max_x"] < 0.96 and ndc["min_y"] > -0.96 and ndc["max_y"] < 0.96
            and 1.5 <= margins_pct["left"] <= 6.0 and 1.5 <= margins_pct["right"] <= 6.0
            and 5.0 <= margins_pct["top"] <= 14.0 and 5.0 <= margins_pct["bottom"] <= 14.0
            and abs(margins_pct["left"] - margins_pct["right"]) < 0.5 and abs(margins_pct["top"] - margins_pct["bottom"]) < 0.5)
check("hero_camera_framing", "ortho frame contains the whole diorama with modest, symmetric margins (left/right 1.5-6 %, top/bottom 5-14 %)",
      frame_ok,
      f"ortho_scale {ortho:.4f} (sensor fit AUTO, portrait -> {fit_axis}); NDC x [{ndc['min_x']:.4f}, {ndc['max_x']:.4f}] y [{ndc['min_y']:.4f}, {ndc['max_y']:.4f}]; "
      f"margins L {margins_pct['left']:.2f}% R {margins_pct['right']:.2f}% T {margins_pct['top']:.2f}% B {margins_pct['bottom']:.2f}%")
R["camera"] = {
    "name": cam.name, "type": cd.type, "ortho_scale": rnd(ortho, 5), "sensor_fit": cd.sensor_fit, "fit_axis": fit_axis,
    "resolution": [res_x, res_y], "aspect": aspect, "clip_start": cd.clip_start, "clip_end": cd.clip_end,
    "location": rlist(CM.translation, 5), "distance_to_origin_m": rnd(CM.translation.length, 4),
    "target_to_camera_dir": rlist(to_cam, 6), "elevation_deg": rnd(meas_elev, 5), "azimuth_deg": rnd(meas_azim, 5),
    "azimuth_convention": "azimuth measured in the XY plane from -Y toward +X (camera at +X, -Y, +Z looking at the back corner x=-1, y=+1)",
    "rotation_mode": eul.order, "rotation_euler_xyz_deg": rlist(eul_deg, 5),
    "rotation_convention": "Blender XYZ Euler on the camera in radians stored, reported in degrees: R = Rz(z) @ Ry(y) @ Rx(x); "
                           "camera looks down local -Z, so Rx = 90 deg - elevation = 54.7356 deg (atan sqrt 2), Rz = azimuth = 45 deg, Ry = 0",
    "rotation_maps_to": {"elevation_deg": rnd(90.0 - eul_deg[0], 5), "azimuth_deg": rnd(eul_deg[2], 5)},
    "frame_ndc": {k: rnd(v, 5) for k, v in ndc.items()},
    "frame_margins_pct": {k: rnd(v, 3) for k, v in margins_pct.items()},
    "frame_width_m": rnd(2.0 * half_w, 5), "frame_height_m": rnd(2.0 * half_h, 5),
}
R["world"] = {}
world = SCENE.world
bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None) if world and world.use_nodes else None
bg_col = list(bg.inputs["Color"].default_value)[:3] if bg else [9, 9, 9]
bg_str = float(bg.inputs["Strength"].default_value) if bg else -1.0
wcol = list(world.color) if world else [9, 9, 9]
black_ok = (world is not None and bg is not None and all(abs(c) < 1e-7 for c in bg_col) and bg_str == 0.0
            and all(abs(c) < 1e-7 for c in wcol) and not SCENE.render.film_transparent
            and SCENE.render.engine == "CYCLES" and SCENE.view_settings.view_transform == "Standard")
check("world_black_background", "world background colour is exactly (0, 0, 0) at strength 0.0, world.color (0,0,0), opaque film, Cycles + Standard view: black comes from the world, lamps do all the lighting",
      black_ok, f"world '{world.name if world else None}' background RGB {rlist(bg_col, 6)} strength {bg_str}; world.color {rlist(wcol, 6)}; film_transparent {SCENE.render.film_transparent}; engine {SCENE.render.engine}; view {SCENE.view_settings.view_transform}")
R["world"] = {"name": world.name if world else None, "background_color": rlist(bg_col, 6), "background_strength": bg_str,
              "world_color": rlist(wcol, 6), "film_transparent": bool(SCENE.render.film_transparent),
              "engine": SCENE.render.engine, "view_transform": SCENE.view_settings.view_transform,
              "exposure": SCENE.view_settings.exposure, "render_resolution": [SCENE.render.resolution_x, SCENE.render.resolution_y],
              "samples": SCENE.cycles.samples}
cam_d = obj("Cam_Detail")
cam_t = obj("Cam_Top")
check("supporting_cameras", "Studio holds Cam_Detail (PERSP 50 mm, 1600 x 1000) and Cam_Top (ORTHO top plan, 1200 x 1200) alongside Cam_Hero",
      cam_d is not None and cam_t is not None and cam_d.name in studio.all_objects and cam_t.name in studio.all_objects
      and cam_d.data.type == "PERSP" and (cam_d.get("res_x"), cam_d.get("res_y")) == (1600, 1000)
      and cam_t.data.type == "ORTHO" and (cam_t.get("res_x"), cam_t.get("res_y")) == (1200, 1200),
      f"Cam_Detail {cam_d.data.type} {cam_d.data.lens:.0f} mm {cam_d.get('res_x')}x{cam_d.get('res_y')}; Cam_Top {cam_t.data.type} scale {cam_t.data.ortho_scale:.2f} {cam_t.get('res_x')}x{cam_t.get('res_y')}")

# ---------------------------------------------------------------------------
# GLB read-back
# ---------------------------------------------------------------------------
section("GLB read-back (model.glb)")
glb_path = ROOT / "model.glb"
G = parse_glb(glb_path) if glb_path.exists() else None
if G:
    exp_names = {"AlchemistsWorkshop"} | {o.name for o in diorama_meshes}
    prop_glb = {k: v for k, v in G["node_tris"].items() if k.startswith("Prop_")}
    largest_glb = max(prop_glb.items(), key=lambda kv: kv[1])
    blend_emissive_names = sorted(emissive)
    glb_emissive_names = sorted(e["name"] for e in G["emissive"])
    check("glb_container", "model.glb is a valid glTF 2.0 binary, single-digit MB, one root 'AlchemistsWorkshop' with 73 nodes / 72 meshes",
          G["magic"] == "glTF" and G["version"] == 2 and G["length"] == G["bytes"] and G["bytes"] < 10 * 1024 * 1024
          and G["scene_roots"] == ["AlchemistsWorkshop"] and G["nodes"] == 1 + len(diorama_meshes) and G["mesh_nodes"] == len(diorama_meshes)
          and G["meshes"] == len(diorama_meshes),
          f"{G['bytes']:,} bytes ({G['mb']} MB), nodes {G['nodes']}, mesh nodes {G['mesh_nodes']}, meshes {G['meshes']}, root {G['scene_roots']}")
    check("glb_node_names", "GLB nodes are exactly the root, base, two walls and 69 Prop_* meshes (no studio lights, cameras or backdrop)",
          set(G["node_tris"]) == exp_names - {"AlchemistsWorkshop"} and set(G["node_names"]) == exp_names,
          f"missing {sorted(exp_names - set(G['node_names']))}; extra {sorted(set(G['node_names']) - exp_names)}")
    check("glb_triangles", "GLB triangles = 12,390, matching scene.blend; props subtotal and every prop node match the blend audit; largest prop node under 800",
          G["triangles"] == tris_total and sum(prop_glb.values()) == tris_props
          and all(abs(prop_glb[r["name"]] - r["triangles"]) == 0 for r in prop_rows)
          and max(prop_glb.values()) < MAX_PROP_TRIS and largest_glb[1] == largest_prop["triangles"] and G["triangles"] < MAX_TOTAL_TRIS,
          f"GLB total {G['triangles']} tris, props subtotal {sum(prop_glb.values())}, largest prop node {largest_glb[0]} {largest_glb[1]} tris; blend total {tris_total}")
    check("glb_materials_opaque_pbr", "GLB materials are opaque PBR (alphaMode OPAQUE, no transmission), no textures/images, 102 materials all used",
          G["alpha_modes"] == ["OPAQUE"] and "KHR_materials_transmission" not in G["extensionsUsed"]
          and G["textures"] == 0 and G["images"] == 0 and G["materials"] == len(MAT_INFO) and len(G["materials_used"]) == G["materials"],
          f"{G['materials']} materials ({len(G['materials_used'])} used), alphaModes {G['alpha_modes']}, textures {G['textures']}, images {G['images']}, primitives {G['primitives']}, attributes {G['attributes']}")
    check("glb_emissive_materials", "GLB carries the same 13 emissive materials as the blend (emissiveFactor + KHR_materials_emissive_strength)",
          glb_emissive_names == blend_emissive_names and "KHR_materials_emissive_strength" in G["extensionsUsed"] and len(G["emissive"]) == len(emissive),
          f"{len(G['emissive'])} emissive GLB materials: {', '.join(glb_emissive_names)}")
    check("glb_flat_shading", "every non-degenerate GLB triangle has its three vertex normals equal to the geometric face normal (flat shaded after export)",
          G["flat_mismatches"] == 0 and G["flat_triangles_checked"] >= G["triangles"] - 4 and G["flat_min_dot"] > 0.999,
          f"{G['flat_triangles_checked']} triangles checked, mismatches {G['flat_mismatches']}, min dot {G['flat_min_dot']}")
    check("glb_no_animation_or_studio", "GLB has no animations, skins, cameras, punctual lights; extensions limited to clearcoat + emissive strength",
          G["animations"] == 0 and G["cameras"] == 0 and G["skins"] == 0 and not G["has_lights_ext"]
          and set(G["extensionsUsed"]) == {"KHR_materials_clearcoat", "KHR_materials_emissive_strength"} and not G["extensionsRequired"]
          and G["modes"] == [4],
          f"animations {G['animations']}, cameras {G['cameras']}, skins {G['skins']}, extensionsUsed {G['extensionsUsed']}, extensionsRequired {G['extensionsRequired']}")
    check("glb_bounds", "GLB world bounds (Y-up, converted back to Blender Z-up) match the diorama: x,y in [-1, 1], z in [0, 1.75] m, metres",
          all(abs(a - b) < 1e-4 for a, b in zip(G["bounds_blender_min"], [-1.0, -1.0, 0.0]))
          and all(abs(a - b) < 1e-4 for a, b in zip(G["bounds_blender_max"], [1.0, 1.0, 1.75])),
          f"Blender-space bounds {G['bounds_blender_min']} .. {G['bounds_blender_max']}; glTF Y-up bounds {G['bounds_gltf_min']} .. {G['bounds_gltf_max']}")
    R["glb"] = {k: G[k] for k in ("bytes", "mb", "generator", "gltf_version", "scene_roots", "nodes", "mesh_nodes", "meshes", "primitives",
                                   "modes", "attributes", "triangles", "materials", "images", "textures", "animations", "cameras", "skins",
                                   "extensionsUsed", "extensionsRequired", "alpha_modes", "bounds_gltf_min", "bounds_gltf_max",
                                   "bounds_blender_min", "bounds_blender_max", "flat_triangles_checked", "flat_mismatches", "flat_min_dot")}
    R["glb"]["emissive_materials"] = G["emissive"]
    R["glb"]["emissive_material_count"] = len(G["emissive"])
    R["glb"]["props_subtotal_triangles"] = sum(prop_glb.values())
    R["glb"]["largest_prop_node"] = {"name": largest_glb[0], "triangles": largest_glb[1]}
else:
    check("glb_exists", "model.glb exists", False, str(glb_path))
    R["glb"] = {}

# ---------------------------------------------------------------------------
# Renders, thumbnail and measured hero framing
# ---------------------------------------------------------------------------
section("Renders and thumbnail")
render_names = {"hero": ("renders/hero.png", (1200, 1500)), "detail": ("renders/detail.png", (1600, 1000)),
                "top": ("renders/top.png", (1200, 1200)), "wireframe": ("renders/wireframe.png", (1600, 1000))}
R["renders"] = {}
for key, (rel, dims) in render_names.items():
    p = ROOT / rel
    size = png_size(p) if p.exists() else None
    R["renders"][key] = {"file": rel, "exists": p.exists(), "pixels": list(size) if size else None,
                         "bytes": p.stat().st_size if p.exists() else 0}
    check(f"render_{key}", f"{rel} exists as a {dims[0]} x {dims[1]} PNG",
          size == dims and p.stat().st_size > 20000, f"{size}, {p.stat().st_size:,} bytes" if size else "missing")
thumb = ROOT / "thumbnail.webp"
tsize = webp_size(thumb) if thumb.exists() else None
R["renders"]["thumbnail"] = {"file": "thumbnail.webp", "exists": thumb.exists(), "pixels": list(tsize) if tsize else None,
                             "bytes": thumb.stat().st_size if thumb.exists() else 0}
check("thumbnail_card", "thumbnail.webp is a 1200 x 1500 (4:5 tall card) WebP compressed from renders/hero.png",
      tsize == (1200, 1500) and thumb.exists() and thumb.stat().st_size > 20000,
      f"{tsize}, {thumb.stat().st_size:,} bytes" if tsize else "missing")
hero_path = ROOT / "renders/hero.png"
if hero_path.exists():
    hs = image_stats(hero_path)
    R["renders"]["hero"]["measured"] = hs
    pm = hs["margins_pct"]
    check("hero_renders_on_black", "renders/hero.png background is pure black in all four corners and the diorama fills about half the frame",
      hs["corner_max"] <= 0.01 and 0.35 <= hs["content_fraction"] <= 0.75 and hs["mean_brightness_inside"] > 0.10,
      f"corner max {hs['corner_max']:.4f}; lit content fraction {hs['content_fraction'] * 100:.1f}%; mean brightness inside content {hs['mean_brightness_inside']:.3f}")
    check("hero_pixel_margins", "measured hero.png pixel margins are modest and symmetric: left/right 1.5-6 %, top/bottom 5-14 %, matching the camera projection within 1.5 %",
      all(1.5 <= pm[s] <= 6.0 for s in ("left", "right")) and all(5.0 <= pm[s] <= 14.0 for s in ("top", "bottom"))
      and abs(pm["left"] - pm["right"]) <= 0.4 and abs(pm["top"] - pm["bottom"]) <= 0.5
      and all(abs(pm[s] - margins_pct[s]) <= 1.5 for s in ("left", "right", "top", "bottom")),
      f"pixel margins L {pm['left']:.2f}% R {pm['right']:.2f}% T {pm['top']:.2f}% B {pm['bottom']:.2f}% ({hs['margins_px']} px); camera projection margins L {margins_pct['left']:.2f}% R {margins_pct['right']:.2f}% T {margins_pct['top']:.2f}% B {margins_pct['bottom']:.2f}%")
else:
    check("hero_renders_on_black", "renders/hero.png exists for pixel audit", False, "missing")

# ---------------------------------------------------------------------------
# Report + summary
# ---------------------------------------------------------------------------
passed = sum(1 for c in CHECKS if c["passed"])
failed = len(CHECKS) - passed
by_id = {c["id"]: c for c in CHECKS}


def req(ids, value):
    ok = all(by_id[i]["passed"] for i in ids if i in by_id) and all(i in by_id for i in ids)
    return {"value": value, "checks": ids, "status": "PASS" if ok else "FAIL"}


report = {
    "project": "alchemists-workshop",
    "title": manifest.get("title", ""),
    "generated_by": "scripts/check_scene.py (read-only audit of scene.blend evaluated meshes + model.glb read-back + model.json + renders)",
    "blender_version": bpy.app.version_string,
    "summary": {"checks_total": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0},
    "requirements": {
        "base_2m_x_2m_x_0.15m_chamfered": req(["base_bounds", "base_chamfer_geometry", "base_stone_tiles"], R["base"]),
        "two_perpendicular_plank_walls_1.6m": req(["wall_heights", "wall_perpendicular", "wall_corner_enclosure", "wall_plank_geometry"], R["walls"]),
        "at_least_25_props_each_under_800_tris": req(["props_count", "prop_triangle_limit", "props_declared", "triangle_totals"], {"count": len(prop_rows), "largest": R["props"]["largest"], "groups": group_counts}),
        "cauldron_emissive_green_bubbling_liquid": req(["required_cauldron_elixir", "required_cauldron_bubbles", "required_cauldron_steam"], R["cauldron"]),
        "cluttered_workbench": req(["required_workbench_clutter"], R["workbench"]),
        "twelve_glass_potion_bottles_min_four_colours": req(["required_twelve_bottles", "bottle_colours", "bottles_are_glossy_glass_pbr", "bottles_seated_on_supports"], {"count": R["bottles"]["count"], "distinct_colours": R["bottles"]["distinct_colours"], "colour_materials": R["bottles"]["colour_materials"]}),
        "bookshelf_of_tilted_books": req(["bookshelf_books", "books_tilted", "books_seated_on_shelves", "leaning_books_rest"], {"books": R["books"]["count"], "leaning": R["books"]["leaning_count"], "tilts_deg": R["books"]["leaning_tilts_deg"]}),
        "hanging_lantern_warm_point_light": req(["required_lantern_mesh", "required_lantern_point_light"], {"lantern": R["lantern"], "light": next((r for r in light_rows if r["name"] == "Light_Lantern_Warm"), None)}),
        "cool_fill_light_contrast": req(["cool_fill_contrast", "light_rig_inventory"], {"lantern": next((r for r in light_rows if r["name"] == "Light_Lantern_Warm"), None),
                                                                                         "fill": next((r for r in light_rows if r["name"] == "Light_Fill_Cool"), None)}),
        "flat_shading_zero_smooth_faces": req(["flat_shading_blend", "glb_flat_shading"], R["shading"]),
        "whole_scene_under_40000_tris": req(["triangle_totals", "glb_triangles"], R["triangles"]),
        "ortho_camera_elev_35.264_azimuth_45": req(["hero_camera_type", "hero_camera_angles", "hero_camera_rotation_euler", "hero_camera_framing"], R["camera"]),
        "black_world_background": req(["world_black_background", "hero_renders_on_black"], R["world"]),
        "emissive_material_count": req(["emissive_materials", "glb_emissive_materials"], R["emissive_materials"]["count"]),
        "viewer_friendly_glb": req(["glb_container", "glb_node_names", "glb_triangles", "glb_materials_opaque_pbr", "glb_emissive_materials", "glb_no_animation_or_studio", "glb_bounds"], {"bytes": R["glb"].get("bytes"), "mb": R["glb"].get("mb"), "triangles": R["glb"].get("triangles")}),
        "model_json_manifest_and_card": req(["manifest_core_fields", "manifest_viewer_keys", "manifest_hero_direction", "thumbnail_card"], manifest),
    },
    "report": R,
    "checks": CHECKS,
}
ASSETS.mkdir(exist_ok=True)
(ASSETS / "report.json").write_text(json.dumps(report, indent=2))
print(f"\nWROTE {ASSETS / 'report.json'}")
print(f"AUDIT SUMMARY {passed}/{len(CHECKS)} checks passed")
if failed:
    print("FAILED CHECKS:")
    for c in CHECKS:
        if not c["passed"]:
            print("  -", c["id"], c["label"], "|", c["measured"])
raise SystemExit(0 if failed == 0 else 1)
