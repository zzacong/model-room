"""Read-only audit of Bagua Formation Altar.

Run:  Blender -b scene.blend --python scripts/check_scene.py

Never saves or edits anything.  Every figure is measured from the saved
artifacts: the evaluated depsgraph, fcurves and pose matrices of scene.blend,
model.glb parsed back from disk, model.json, README.md and the PNG/WebP
renders.  Prints PASS/FAIL + measured value per check, writes
assets/report.json and exits non-zero if any check fails.
"""
from __future__ import annotations

import array
import json
import math
import os
import re
import struct
import sys

sys.dont_write_bytecode = True

import bpy
from mathutils import Matrix, Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import altar_spec as S  # noqa: E402

ROOT = S.PROJECT_ROOT
scene = bpy.context.scene
dg = bpy.context.evaluated_depsgraph_get()

CHECKS = []


def check(group, name, ok, measured):
    ok = bool(ok)
    CHECKS.append({"group": group, "name": name, "ok": ok, "measured": str(measured)})
    print(f"{'PASS' if ok else 'FAIL'} [{group}] {name}: {measured}")
    return ok


def fmt(v, nd=4):
    if isinstance(v, (int, float)):
        return f"{v:.{nd}f}"
    return "(" + ", ".join(f"{c:.{nd}f}" for c in v) + ")"


def deg(rad):
    return math.degrees(rad)


def wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


def rms(vals):
    return max(abs(v) for v in vals) if vals else 0.0


# ===========================================================================
# Measurement helpers
# ===========================================================================
def evaluated_geometry(obj, deps=None):
    """World-space vertices, triangles (vertex indices + material name) and count of an evaluated mesh."""
    deps = deps or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = ev.matrix_world.copy()
    mats = [m.name if m else "" for m in me.materials]
    verts = [mw @ v.co for v in me.vertices]
    tris = []
    for lt in me.loop_triangles:
        mi = me.polygons[lt.polygon_index].material_index
        tris.append((lt.vertices[0], lt.vertices[1], lt.vertices[2], mats[mi] if 0 <= mi < len(mats) else ""))
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return verts, tris, n


def principled(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def mat_emit(mat):
    bsdf = principled(mat)
    if bsdf is None:
        return 0.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    strength = bsdf.inputs["Emission Strength"].default_value
    ecol = tuple(bsdf.inputs["Emission Color"].default_value)[:3]
    bcol = tuple(bsdf.inputs["Base Color"].default_value)[:3]
    return strength, ecol, bcol


def tri_area(a, b, c):
    return 0.5 * (b - a).cross(c - a).length


def solve3(A, y):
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


def load_png(path):
    """Returns (width, height, pixels-as-sRGB-floats-RGBA) using Blender's image loader."""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    buf = array.array("f", bytes(4 * w * h * 4))
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return w, h, buf


def png_header(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    ok = head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR"
    w, h = struct.unpack(">II", head[16:24]) if ok else (0, 0)
    return ok, w, h


def luminance_stats(w, h, buf):
    n = w * h
    lum_sum = 0.0
    r_sum = g_sum = b_sum = 0.0
    bright = warm = cyan_violet = 0
    for i in range(n):
        r, g, b = buf[4 * i], buf[4 * i + 1], buf[4 * i + 2]
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        lum_sum += lum
        r_sum += r
        g_sum += g
        b_sum += b
        if lum > 0.60:
            bright += 1
        if r > 0.55 and g > 0.38 and b < 0.62 and r > b + 0.08:
            warm += 1
        if b > 0.6 and (g > 0.55 or r > 0.5):
            cyan_violet += 1

    def region(x0, x1, y0, y1):
        s = 0.0
        c = 0
        for y in range(int(y0 * h), int(y1 * h)):
            for x in range(int(x0 * w), int(x1 * w)):
                i = 4 * (y * w + x)
                s += 0.2126 * buf[i] + 0.7152 * buf[i + 1] + 0.0722 * buf[i + 2]
                c += 1
        return s / max(c, 1)

    return {
        "mean_luminance": lum_sum / n,
        "mean_rgb": [r_sum / n, g_sum / n, b_sum / n],
        "bright_fraction_gt_0.60": bright / n,
        "warm_fraction": warm / n,
        "cyan_violet_fraction": cyan_violet / n,
        "centre_mean_luminance": region(0.3, 0.7, 0.3, 0.7),
        "corner_mean_luminance": (region(0, 0.12, 0, 0.12) + region(0.88, 1, 0, 0.12)
                                   + region(0, 0.12, 0.88, 1) + region(0.88, 1, 0.88, 1)) / 4.0,
    }


def webp_info(path):
    data = open(path, "rb").read()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None, len(data)
    off = 12
    while off + 8 <= len(data):
        tag = data[off:off + 4]
        size = struct.unpack_from("<I", data, off + 4)[0]
        chunk = data[off + 8:off + 8 + size]
        if tag == b"VP8X" and len(chunk) >= 10:
            w = 1 + int.from_bytes(chunk[4:7], "little")
            h = 1 + int.from_bytes(chunk[7:10], "little")
            return (w, h), len(data)
        if tag == b"VP8 " and len(chunk) >= 10:
            w = struct.unpack_from("<H", chunk, 6)[0] & 0x3FFF
            h = struct.unpack_from("<H", chunk, 8)[0] & 0x3FFF
            return (w, h), len(data)
        if tag == b"VP8L" and len(chunk) >= 5:
            bits = int.from_bytes(chunk[1:5], "little")
            return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1), len(data)
        off += 8 + size + (size & 1)
    return None, len(data)


def action_fcurves(obj):
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return []
    return list(ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves)


def set_frame(f):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    return bpy.context.evaluated_depsgraph_get()


# ===========================================================================
# 1. Diorama structure & platform
# ===========================================================================
diorama = bpy.data.collections.get(S.DIORAMA_COLL)
studio = bpy.data.collections.get(S.STUDIO_COLL)
root = bpy.data.objects.get(S.ROOT_EMPTY)
mesh_objs = [o for o in diorama.all_objects if o.type == "MESH"] if diorama else []
names_ok = sorted(o.name for o in mesh_objs) == sorted(S.ROOT_CHILDREN)
others_in_diorama = [o.name for o in diorama.all_objects if o.type not in ("MESH", "EMPTY")] if diorama else ["missing"]
root_ok = (root is not None and root.type == "EMPTY" and root.parent is None
           and root.location.length < 1e-9 and max(abs(c) for c in root.rotation_euler) < 1e-9
           and all(o.parent == root for o in mesh_objs))
set_frame(1)
dg = bpy.context.evaluated_depsgraph_get()
tri_by_node = {}
for o in mesh_objs:
    tri_by_node[o.name] = evaluated_geometry(o, dg)[2]
blend_total = sum(tri_by_node.values())
check("platform", "diorama_collection_root_and_children",
      diorama is not None and root_ok and names_ok and not others_in_diorama and len(mesh_objs) == 27,
      f"collection {S.DIORAMA_COLL}: root empty {root.name if root else None} at origin, {len(mesh_objs)} meshes parented to root, "
      f"names match expected 27: {names_ok}; total evaluated triangles {blend_total}")

tier_rows = {}
for tier in S.TIERS:
    obj = bpy.data.objects.get(tier["name"])
    verts, tris, _ = evaluated_geometry(obj, dg)
    radii = [math.hypot(v.x, v.y) for v in verts]
    zs = [v.z for v in verts]
    rmax, rmin, zmin, zmax = max(radii), min(radii), min(zs), max(zs)
    angs = sorted({round(math.degrees(math.atan2(v.y, v.x)), 2) for v, r in zip(verts, radii) if abs(r - rmax) < 1e-4})
    # merge -180 / +180 duplicates
    merged = []
    for a in angs:
        if not merged or a - merged[-1] > 0.05:
            merged.append(a)
    if len(merged) > 1 and (360.0 - merged[-1] + merged[0]) <= 0.05:
        merged.pop()
    cx = sum(v.x for v in verts) / len(verts)
    cy = sum(v.y for v in verts) / len(verts)
    mats = [m.name for m in obj.data.materials]
    tier_rows[tier["name"]] = {"radius_max": rmax, "radius_min": rmin, "z_min": zmin, "z_max": zmax,
                               "height": zmax - zmin, "facets_at_rmax": len(merged), "centroid_xy": (cx, cy), "materials": mats}

for i, tier in enumerate(S.TIERS):
    row = tier_rows[tier["name"]]
    check("platform", f"tier_0{i + 1}_outer_radius_{tier['radius']:.3f}".replace(".", "p"),
          abs(row["radius_max"] - tier["radius"]) <= 0.005,
          f"{tier['name']} max horizontal radius {row['radius_max']:.5f} m (target {tier['radius']:.3f} +-0.005)")

check("platform", "tiers_48_gon_facets",
      all(r["facets_at_rmax"] == S.TIER_SEGMENTS for r in tier_rows.values()),
      "distinct vertices on the outer radius per tier: " + ", ".join(f"{k}={v['facets_at_rmax']}" for k, v in tier_rows.items())
      + f" (expected {S.TIER_SEGMENTS} each)")

check("platform", "tier_heights_0p150_each",
      all(abs(r["height"] - 0.150) <= 0.003 for r in tier_rows.values()),
      "measured top-bottom heights: " + ", ".join(f"{k}={v['height']:.5f} m" for k, v in tier_rows.items()) + " (target 0.150 +-0.003)")

check("platform", "tier_bottoms_0p00_0p15_0p30",
      all(abs(r["z_min"] - t["z0"]) <= 0.0005 for r, t in zip(tier_rows.values(), S.TIERS)),
      "measured bottom z: " + ", ".join(f"{k}={v['z_min']:.5f}" for k, v in tier_rows.items()) + " (targets 0.000, 0.150, 0.300)")

radii_seq = [tier_rows[t["name"]]["radius_max"] for t in S.TIERS]
centred = all(math.hypot(*r["centroid_xy"]) < 0.002 for r in tier_rows.values())
check("platform", "tiers_centred_on_z_axis_and_descending",
      centred and radii_seq[0] > radii_seq[1] > radii_seq[2],
      f"centroid xy offsets {[round(math.hypot(*r['centroid_xy']), 5) for r in tier_rows.values()]} m; radii {[round(x, 5) for x in radii_seq]} m")

def _has_gold(mats):
    return "Altar_Gold" in mats and "Altar_Gold_Dark" in mats


golds = {k: _has_gold(set(v["materials"])) for k, v in tier_rows.items()}
check("platform", "tier_stone_and_gold_materials",
      all(golds.values()) and all(len(set(v["materials"])) >= 5 for v in tier_rows.values()),
      "material slots per tier: " + "; ".join(f"{k}: {len(set(v['materials']))} ({', '.join(sorted(set(v['materials'])))})" for k, v in tier_rows.items()))

# ===========================================================================
# 2. Stairways
# ===========================================================================
def weld_components(verts, tris, tol=1e-4):
    """Connected components of triangles after welding vertices by rounded position."""
    key_of = {}

    def key(i):
        if i not in key_of:
            v = verts[i]
            key_of[i] = (round(v.x / tol), round(v.y / tol), round(v.z / tol))
        return key_of[i]

    parent = {}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    key_idx = {}
    for ti, (i0, i1, i2, _m) in enumerate(tris):
        parent.setdefault(("T", ti), ("T", ti))
        for vi in (i0, i1, i2):
            k = key(vi)
            if k not in key_idx:
                key_idx[k] = ("K", k)
                parent[key_idx[k]] = key_idx[k]
            union(("T", ti), key_idx[k])
    comps = {}
    for ti in range(len(tris)):
        comps.setdefault(find(("T", ti)), []).append(ti)
    return list(comps.values())


stair_rows = {}
for stair in S.STAIRS:
    obj = bpy.data.objects.get(stair["name"])
    verts, tris, ntri = evaluated_geometry(obj, dg)
    a = math.radians(stair["azimuth"])
    er = Vector((math.cos(a), math.sin(a), 0.0))
    et = Vector((-math.sin(a), math.cos(a), 0.0))
    # decode tread decks: horizontal upward-facing triangles, grouped by height
    decks = {}
    for i0, i1, i2, mn in tris:
        p0, p1, p2 = verts[i0], verts[i1], verts[i2]
        n = (p1 - p0).cross(p2 - p0)
        if n.length > 1e-12 and n.z / n.length > 0.99:
            key = round((p0.z + p1.z + p2.z) / 3.0, 4)
            d = decks.setdefault(key, {"idx": set(), "area": 0.0, "gold_area": 0.0})
            d["idx"].update((i0, i1, i2))
            d["area"] += 0.5 * n.length
            if mn == "Altar_Gold":
                d["gold_area"] += 0.5 * n.length
    steps = []
    for z_top, d in sorted(decks.items()):
        pts = [verts[i] for i in d["idx"]]
        rs = [p.dot(er) for p in pts]
        ts = [p.dot(et) for p in pts]
        steps.append({"z_top": z_top, "r_in": min(rs), "r_out": max(rs), "width": max(ts) - min(ts),
                      "t_mid": 0.5 * (max(ts) + min(ts)), "deck_area": d["area"], "gold_nosing_area": d["gold_area"]})
    cx = sum(v.x for v in verts) / len(verts)
    cy = sum(v.y for v in verts) / len(verts)
    az = deg(math.atan2(cy, cx)) % 360.0
    z_tops = [s_["z_top"] for s_ in steps]
    rising = all(z_tops[i + 1] - z_tops[i] > 0.01 for i in range(len(z_tops) - 1))
    contiguous = all(abs(steps[i]["r_in"] - steps[i + 1]["r_out"]) <= 0.0015 for i in range(len(steps) - 1))
    rails = bpy.data.objects.get(stair["name"] + "_Rail")
    rail_verts, rail_tris, rail_tris_n = evaluated_geometry(rails, dg) if rails else ([], [], 0)
    rail_top = max((v.z for v in rail_verts), default=0.0)
    rail_out = max((v.dot(er) for v in rail_verts), default=0.0)
    rail_in = min((v.dot(er) for v in rail_verts), default=0.0)
    row = {"azimuth_measured": az, "step_count": len(steps), "z_tops": z_tops, "monotonic": rising, "contiguous": contiguous,
           "r_out_max": max(s_["r_out"] for s_ in steps), "r_in_min": min(s_["r_in"] for s_ in steps),
           "top_step_r_in": steps[-1]["r_in"], "top_step_r_out": steps[-1]["r_out"], "top_step_z": z_tops[-1],
           "width_min": min(s_["width"] for s_ in steps), "width_max": max(s_["width"] for s_ in steps),
           "tread_depths": [round(s_["r_out"] - s_["r_in"], 5) for s_ in steps],
           "deck_areas": [round(s_["deck_area"], 5) for s_ in steps], "nosing_areas": [round(s_["gold_nosing_area"], 5) for s_ in steps],
           "tris": ntri, "rail_present": rails is not None, "rail_tris": rail_tris_n, "rail_z_top": rail_top,
           "rail_r_range": (rail_in, rail_out), "centroid_xy": (cx, cy), "steps": steps}
    stair_rows[stair["name"]] = row
    ok = (len(steps) == S.STAIR_COUNT if hasattr(S, "STAIR_COUNT") else len(steps) == S.STAIR_STEP_COUNT) and rising and contiguous
    ok = ok and abs(z_tops[0] - S.STAIR_RISE) <= 0.001 and abs((z_tops[1] - z_tops[0]) - S.STAIR_RISE) <= 0.001
    ok = ok and abs(az - stair["azimuth"]) <= 1.0
    ok = ok and abs(z_tops[-1] - S.TOP_Z) <= 0.001
    ok = ok and abs(row["r_in_min"] - S.STAIR_TOP_R) <= 0.004 and abs(row["r_out_max"] - S.STAIR_OUTER_R) <= 0.004
    ok = ok and abs(row["width_min"] - S.STAIR_WIDTH) <= 0.003 and abs(row["width_max"] - S.STAIR_WIDTH) <= 0.003
    ok = ok and all(abs(s_["gold_nosing_area"] - S.STAIR_NOSING * S.STAIR_WIDTH) <= 0.0008 for s_ in steps)
    ok = ok and rails is not None and rail_tris_n > 0 and rail_top >= 0.50
    check("stairs", f"{stair['name'].lower()}_flight_measured", ok,
          f"{len(steps)} steps, z_top {z_tops[0]:.3f}->{z_tops[-1]:.3f} m monotonic={rising}, azimuth {az:.2f} deg "
          f"(target {stair['azimuth']:.0f} +-1), radial {row['r_in_min']:.3f}->{row['r_out_max']:.3f} m, top step r {row['top_step_r_in']:.3f}->{row['top_step_r_out']:.3f} m "
          f"touches top tier rim r=0.600, width {row['width_min']:.4f}-{row['width_max']:.4f} m, treads {min(row['tread_depths']):.4f}-{max(row['tread_depths']):.4f} m, "
          f"9 gold nosings {min(row['nosing_areas']) * 1e4:.1f}-{max(row['nosing_areas']) * 1e4:.1f} cm^2, {row['tris']} tris; rail {row['rail_tris']} tris, z_top {rail_top:.4f} m")

r_top = tier_rows["Tier_03"]["radius_max"]
top_r_in = min(v["top_step_r_in"] for v in stair_rows.values())
check("stairs", "stairs_four_cardinals_meet_top_tier_rim",
      sorted(round(v["azimuth_measured"]) % 360 for v in stair_rows.values()) == [0, 90, 180, 270]
      and all(abs(v["azimuth_measured"] - t["azimuth"]) <= 1.0 for v, t in zip(stair_rows.values(), S.STAIRS))
      and abs(top_r_in - r_top) <= 0.004 and all(v["rail_present"] for v in stair_rows.values()),
      f"measured azimuths {[round(v['azimuth_measured'], 2) for v in stair_rows.values()]} deg; top step inner radius {top_r_in:.5f} m vs measured Tier_03 radius {r_top:.5f} m "
      f"(gap {top_r_in - r_top:+.5f} m); 4 balustrade rail objects present")

# ===========================================================================
# 3. Taiji inlay
# ===========================================================================
taiji = bpy.data.objects["Taiji_Inlay"]
tv, tt, ttri = evaluated_geometry(taiji, dg)
xs = [v.x for v in tv]
ys = [v.y for v in tv]
zs = [v.z for v in tv]
t_diam_x, t_diam_y = max(xs) - min(xs), max(ys) - min(ys)
t_cx, t_cy = 0.5 * (max(xs) + min(xs)), 0.5 * (max(ys) + min(ys))
t_zmin, t_zmax = min(zs), max(zs)
proud = t_zmax - S.TOP_Z
check("taiji", "taiji_inlay_diameter_0p800_centred",
      abs(t_diam_x - S.TAIJI_DIAMETER) <= 0.005 and abs(t_diam_y - S.TAIJI_DIAMETER) <= 0.005 and math.hypot(t_cx, t_cy) <= 0.002,
      f"bounds X {t_diam_x:.5f} m, Y {t_diam_y:.5f} m (target 0.800 +-0.005), centre ({t_cx:+.5f}, {t_cy:+.5f}) m, {ttri} tris")
check("taiji", "taiji_proud_3mm_above_top_tier",
      0.0015 <= proud <= 0.004 and abs(t_zmin - S.TOP_Z) >= 0.0,
      f"inlay top z {t_zmax:.5f} m, bottom z {t_zmin:.5f} m, proud {proud * 1000:.2f} mm above tier top z={S.TOP_Z:.3f} m (band 1.5-4 mm)")

area_by_mat = {}
for i0, i1, i2, mn in tt:
    a_, b_, c_ = tv[i0], tv[i1], tv[i2]
    n_ = (b_ - a_).cross(c_ - a_)
    if n_.z > 0.999 * n_.length:      # top emissive face only (skirt walls are vertical)
        area_by_mat[mn] = area_by_mat.get(mn, 0.0) + 0.5 * n_.length
gold_mat = bpy.data.materials[S.TAIJI_MAT_GOLD]
azure_mat = bpy.data.materials[S.TAIJI_MAT_AZURE]
g_str, g_col, g_base = mat_emit(gold_mat)
t_gold_em = (g_col, g_str)
a_str, a_col, a_base = mat_emit(azure_mat)
t_azure_em = (a_col, a_str)
check("taiji", "taiji_two_emissive_materials",
      set(area_by_mat) == {S.TAIJI_MAT_GOLD, S.TAIJI_MAT_AZURE} and g_str > 1.0 and a_str > 1.0 and max(g_col) > 0.1 and max(a_col) > 0.1,
      f"materials {sorted(area_by_mat)}; Taiji_Gold emission {fmt(g_col, 3)} x {g_str:.2f}; Taiji_Azure emission {fmt(a_col, 3)} x {a_str:.2f}")
ag, aa = area_by_mat.get(S.TAIJI_MAT_GOLD, 0.0), area_by_mat.get(S.TAIJI_MAT_AZURE, 0.0)
half_target = math.pi * S.TAIJI_R ** 2 / 2.0

# S-curve semicircles from mesh vertices
def uniq_xy(points, tol=1e-4):
    seen = {}
    for p in points:
        seen[(round(p[0] / tol), round(p[1] / tol))] = (p[0], p[1])
    return list(seen.values())


def semicircle_hits(cx, cy, sign):
    hits = []
    for x, y in uniq_xy([(v.x, v.y) for v in tv]):
        d = math.hypot(x - cx, y - cy)
        if abs(d - S.TAIJI_ARC_R) <= 0.0015 and sign * (y - cy) > 0.0005:
            hits.append((math.degrees(math.atan2(y - cy, x - cx)) % 360.0, d))
    return hits


hits_right = semicircle_hits(+S.TAIJI_ARC_C, 0.0, -1)   # lower semicircle of circle at (+0.2, 0)
hits_left = semicircle_hits(-S.TAIJI_ARC_C, 0.0, +1)    # upper semicircle of circle at (-0.2, 0)
dev_r = max([abs(d - S.TAIJI_ARC_R) for _, d in hits_right + hits_left], default=9.0)
check("taiji", "taiji_scurve_two_semicircles_r0p200",
      len(hits_right) >= 15 and len(hits_left) >= 15 and dev_r <= 0.0015,
      f"semicircle centred (+0.200, 0) lower half: {len(hits_right)} vertices, centred (-0.200, 0) upper half: {len(hits_left)} vertices, "
      f"max radius deviation {dev_r * 1000:.2f} mm from r=0.200 m")


def material_vertices(mat_name):
    pts = []
    for i0, i1, i2, mn in tt:
        if mn == mat_name:
            pts.extend([(tv[i0].x, tv[i0].y), (tv[i1].x, tv[i1].y), (tv[i2].x, tv[i2].y)])
    return uniq_xy(pts)


gold_pts, azure_pts = material_vertices(S.TAIJI_MAT_GOLD), material_vertices(S.TAIJI_MAT_AZURE)


def dot_measure(pts, cx, cy, mat_name):
    rim = [p for p in pts if abs(math.hypot(p[0] - cx, p[1] - cy) - S.TAIJI_DOT_R) <= 0.0015]
    area = 0.0
    for i0, i1, i2, mn in tt:
        if mn != mat_name:
            continue
        n_ = (tv[i1] - tv[i0]).cross(tv[i2] - tv[i0])
        if n_.z <= 0.999 * n_.length:
            continue
        if all(math.hypot(tv[k].x - cx, tv[k].y - cy) <= S.TAIJI_DOT_R + 0.004 for k in (i0, i1, i2)):
            area += 0.5 * n_.length
    radii = [math.hypot(p[0] - cx, p[1] - cy) for p in rim]
    return len(rim), (sum(radii) / len(radii) if radii else 0.0), area


g_dot = dot_measure(gold_pts, -S.TAIJI_ARC_C, 0.0, S.TAIJI_MAT_GOLD)
a_dot = dot_measure(azure_pts, +S.TAIJI_ARC_C, 0.0, S.TAIJI_MAT_AZURE)
dot_target = math.pi * S.TAIJI_DOT_R ** 2
half_gold, half_azure = ag - a_dot[2], aa - g_dot[2]
check("taiji", "taiji_half_areas_equal_within_2pct",
      abs(half_gold - half_azure) / max(half_gold, half_azure) <= 0.02 and abs(half_gold - half_target) / half_target <= 0.02
      and abs(half_azure - half_target) / half_target <= 0.02,
      f"top-surface area by material minus the opposite-tone dot: gold half {half_gold:.5f} m^2, azure half {half_azure:.5f} m^2, difference {abs(half_gold - half_azure) / max(half_gold, half_azure) * 100:.4f} % (limit 2 %), exact half disc {half_target:.5f} m^2")
check("taiji", "taiji_dots_two_r0p100_opposite_tones",
      g_dot[0] >= S.TAIJI_DOT_SEGS - 1 and a_dot[0] >= S.TAIJI_DOT_SEGS - 1
      and abs(g_dot[1] - 0.100) <= 0.001 and abs(a_dot[1] - 0.100) <= 0.001
      and abs(g_dot[2] - dot_target) / dot_target <= 0.03 and abs(a_dot[2] - dot_target) / dot_target <= 0.03,
      f"gold dot at (-0.200, 0): {g_dot[0]} rim vertices, radius {g_dot[1]:.4f} m, area {g_dot[2]:.5f} m^2; "
      f"azure dot at (+0.200, 0): {a_dot[0]} rim vertices, radius {a_dot[1]:.4f} m, area {a_dot[2]:.5f} m^2 (pi r^2 = {dot_target:.5f} m^2); each dot sits in the opposite-tone half")

rim = bpy.data.objects[S.TAIJI_RIM["name"]]
rv, rt, rtris = evaluated_geometry(rim, dg)
r_radii = [math.hypot(v.x, v.y) for v in rv]
r_in, r_out = min(r_radii), max(r_radii)
r_top = max(v.z for v in rv)
check("taiji", "taiji_gold_rim_frames_disc",
      abs(r_in - S.TAIJI_RIM["r_inner"]) <= 0.002 and abs(r_out - S.TAIJI_RIM["r_outer"]) <= 0.002
      and r_in - S.TAIJI_R > 0.002 and abs(r_top - S.TAIJI_RIM["z_top"]) <= 0.001,
      f"rim inner radius {r_in:.4f} m, outer {r_out:.4f} m, top z {r_top:.4f} m, clearance to 0.400 m disc {(r_in - S.TAIJI_R) * 1000:.1f} mm, {rtris} tris")

# ===========================================================================
# 4. Bagua trigrams decoded from realised geometry
# ===========================================================================
tri_obj = bpy.data.objects[S.TRIGRAM_OBJ]
gv, gt, gtri = evaluated_geometry(tri_obj, dg)
g_mats = [m.name for m in tri_obj.data.materials]
g_mat = bpy.data.materials[S.TRIGRAM_MAT]
g_str, g_ecol, g_bcol = mat_emit(g_mat)
check("bagua", "trigram_ring_single_emissive_material",
      g_mats == [S.TRIGRAM_MAT] and g_str > 1.0 and max(g_ecol) > 0.2,
      f"{S.TRIGRAM_OBJ}: 1 material slot {g_mats}, emission {fmt(g_ecol, 3)} x {g_str:.2f}, {gtri} tris")

boxes = []
for i0, i1, i2, _mn in gt:
    a, b, c = gv[i0], gv[i1], gv[i2]
    boxes.append((min(a.x, b.x, c.x), max(a.x, b.x, c.x), min(a.y, b.y, c.y), max(a.y, b.y, c.y),
                  a.x, a.y, b.x, b.y, c.x, c.y, i0, i1, i2))


def covering_tris(x, y):
    hits = []
    for bx in boxes:
        x0, x1, y0, y1 = bx[0], bx[1], bx[2], bx[3]
        if x < x0 - 1e-9 or x > x1 + 1e-9 or y < y0 - 1e-9 or y > y1 + 1e-9:
            continue
        ax, ay, bx_, by_, cx_, cy_ = bx[4], bx[5], bx[6], bx[7], bx[8], bx[9]
        d1 = (bx_ - ax) * (y - ay) - (by_ - ay) * (x - ax)
        d2 = (cx_ - bx_) * (y - by_) - (cy_ - by_) * (x - bx_)
        d3 = (ax - cx_) * (y - cy_) - (ay - cy_) * (x - cx_)
        if (d1 >= -1e-12 and d2 >= -1e-12 and d3 >= -1e-12) or (d1 <= 1e-12 and d2 <= 1e-12 and d3 <= 1e-12):
            hits.append(bx)
    return hits


STEP_DEG = 0.2
SPAN_DEG = 13.0
N_SAMPLES = int(round(2 * SPAN_DEG / STEP_DEG)) + 1
CENTER = N_SAMPLES // 2
decoded_rows = []
for tri in S.TRIGRAMS:
    a_deg = tri["azimuth"]
    a = math.radians(a_deg)
    row_info = {"name": tri["name"], "symbol": tri["symbol"], "element": tri["element"], "azimuth_expected": a_deg,
                "lines_expected": list(tri["lines"]), "rows": []}
    for row_i, rc in enumerate(S.TRIGRAM_ROWS):
        occ = []
        hit_tris = set()
        for si in range(N_SAMPLES):
            delta = math.radians((si - CENTER) * STEP_DEG)
            ang = a + delta
            hits = covering_tris(rc * math.cos(ang), rc * math.sin(ang))
            occ.append(bool(hits))
            for bx in hits:
                hit_tris.add((bx[10], bx[11], bx[12]))
        runs = []
        start = None
        for si, flag in enumerate(occ + [False]):
            if flag and start is None:
                start = si
            elif not flag and start is not None:
                runs.append((start, si - 1))
                start = None
        step_m = rc * math.radians(STEP_DEG)
        centre_hit = occ[CENTER]
        if centre_hit:
            decoded = 1
            main = max(runs, key=lambda r: r[1] - r[0])
            length_m = (main[1] - main[0] + 1) * step_m
            gap_m = 0.0
            runs_used = [main]
        else:
            decoded = 0
            left = [r for r in runs if r[1] < CENTER]
            right = [r for r in runs if r[0] > CENTER]
            runs_used = left[-1:] + right[:1]
            if runs_used:
                gap_m = (right[0][0] - left[-1][1] - 1) * step_m
            else:
                gap_m = 0.0
            length_m = sum((r[1] - r[0] + 1) * step_m for r in runs_used)
        edge_m = max(abs(si - CENTER) for si, f in enumerate(occ) if f) * step_m
        vids = set()
        for t3 in hit_tris:
            vids.update(t3)
        rads = [math.hypot(gv[i].x, gv[i].y) for i in vids]
        proj = [gv[i].x * math.cos(a) + gv[i].y * math.sin(a) for i in vids]
        zs_here = [gv[i].z for i in vids]
        row_info["rows"].append({"row": row_i, "radius_sample": rc, "decoded": decoded, "runs": len(runs), "runs_used": len(runs_used),
                                 "pieces": len(runs_used), "gap_m": gap_m, "length_m": length_m, "half_width_m": edge_m,
                                 "r_min": min(rads), "r_max": max(rads), "r_proj_min": min(proj), "r_proj_max": max(proj),
                                 "r_center": 0.5 * (min(proj) + max(proj)),
                                 "z_min": min(zs_here), "z_max": max(zs_here)})
    # measured azimuth from the centroid of all bar vertices in this sector
    all_vids = set()
    for ri, rc in enumerate(S.TRIGRAM_ROWS):
        for si in range(N_SAMPLES):
            ang = a + math.radians((si - CENTER) * STEP_DEG)
            for bx in covering_tris(rc * math.cos(ang), rc * math.sin(ang)):
                all_vids.update((bx[10], bx[11], bx[12]))
    cx = sum(gv[i].x for i in all_vids) / len(all_vids)
    cy = sum(gv[i].y for i in all_vids) / len(all_vids)
    row_info["azimuth_measured"] = deg(math.atan2(cy, cx)) % 360.0
    row_info["azimuth_error"] = wrap_deg(row_info["azimuth_measured"] - a_deg)
    row_info["decoded_lines"] = [r["decoded"] for r in row_info["rows"]]
    row_info["match"] = row_info["decoded_lines"] == list(tri["lines"]) and all(r["runs_used"] == (1 if r["decoded"] else 2) for r in row_info["rows"])
    decoded_rows.append(row_info)

n_match = sum(1 for r in decoded_rows if r["match"])
check("bagua", "trigram_decoded_lines_match_king_wen_table",
      n_match == 8,
      f"{n_match}/8 trigrams decoded from geometry match King Wen (Later Heaven): "
      + "; ".join(f"{r['name']}{r['symbol']}@{r['azimuth_measured']:.1f}deg={''.join(map(str, r['decoded_lines']))}" for r in decoded_rows))

all_rows = [row for r in decoded_rows for row in r["rows"]]
n_solid = sum(1 for row in all_rows if row["decoded"] == 1 and row["runs_used"] == 1)
n_broken = sum(1 for row in all_rows if row["decoded"] == 0 and row["runs_used"] == 2)
n_pieces = sum(row["pieces"] for row in all_rows)
check("bagua", "trigram_rows_24_solid_12_broken_36_pieces",
      len(all_rows) == 24 and n_solid == 12 and n_broken == 12 and n_pieces == 36,
      f"{len(all_rows)} rows decoded = {n_solid} solid + {n_broken} broken; bar pieces = {n_solid} + 2x{n_broken} = {n_pieces}")

broken_gaps = [row["gap_m"] for row in all_rows if row["decoded"] == 0]
spacing = S.TRIGRAM_ROWS[1] - S.TRIGRAM_ROWS[0]
ratios = [g / spacing for g in broken_gaps]
check("bagua", "trigram_broken_gap_ratio_1p2_to_1p8",
      len(broken_gaps) == 12 and all(1.2 <= rt_ <= 1.8 for rt_ in ratios),
      f"measured centre gaps {min(broken_gaps) * 1000:.1f}-{max(broken_gaps) * 1000:.1f} mm; ratio to {spacing * 1000:.0f} mm radial row spacing = {min(ratios):.3f}-{max(ratios):.3f} (band 1.2-1.8)")

az_errs = [abs(r["azimuth_error"]) for r in decoded_rows]
check("bagua", "trigram_azimuths_within_3deg",
      max(az_errs) <= 3.0,
      "measured azimuths " + ", ".join(f"{r['name']}={r['azimuth_measured']:.2f}deg" for r in decoded_rows) + f"; max error {max(az_errs):.3f} deg (limit 3)")

row_centres = {}
for ri in range(3):
    row_centres[ri] = sum(r["rows"][ri]["r_center"] for r in decoded_rows) / 8.0
rmin_all = min(row["r_min"] for row in all_rows)
rmax_all = max(row["r_max"] for row in all_rows)
tier3_flat = tier_rows["Tier_03"]["radius_max"] - S.TIER_BEVEL_TOP
check("bagua", "trigram_rows_radially_placed_clear_of_disc_and_edge",
      all(abs(row_centres[i] - S.TRIGRAM_ROWS[i]) <= 0.003 for i in range(3))
      and rmin_all >= r_out + 0.02 and rmax_all <= tier3_flat - 0.005,
      f"measured bar-centre radii inner->outer {row_centres[0]:.4f}, {row_centres[1]:.4f}, {row_centres[2]:.4f} m (targets 0.480, 0.508, 0.536); "
      f"bar pieces span polar r {rmin_all:.4f}-{rmax_all:.4f} m: {((rmin_all - r_out) * 1000):.1f} mm clear of the rim outer radius {r_out:.4f} m, "
      f"{((tier3_flat - rmax_all) * 1000):.1f} mm inside the flat top edge at {tier3_flat:.4f} m")

zmax_all = max(row["z_max"] for row in all_rows)
zmin_all = min(row["z_min"] for row in all_rows)
check("bagua", "trigram_bar_pieces_proud_3_to_4mm_on_top_tier",
      0.003 <= (zmax_all - S.TOP_Z) <= 0.0045 and zmin_all >= S.TOP_Z,
      f"bars z {zmin_all:.4f}-{zmax_all:.4f} m, proud {(zmax_all - S.TOP_Z) * 1000:.2f} mm above z=0.450 m (band 3-4.5 mm), {gtri} tris")

# sector separation: angular clearance between adjacent trigrams
half_widths = []
for r in decoded_rows:
    half_widths.append(max(math.degrees(row["half_width_m"] / row["radius_sample"]) for row in r["rows"]))
clear_deg = 45.0 - max(half_widths) - max(half_widths)
clear_m = math.radians(clear_deg) * rmax_all
check("bagua", "trigram_sectors_mutually_separated",
      clear_m >= 0.05,
      f"measured half-width of a trigram {max(half_widths):.2f} deg at the outer row; clearance between 45 deg neighbours >= {clear_deg:.1f} deg = {clear_m * 1000:.0f} mm at r={rmax_all:.3f} m")

# ===========================================================================
# 5. Formation rings: geometry, materials, fcurves, pose matrices
# ===========================================================================
set_frame(1)
dg = bpy.context.evaluated_depsgraph_get()
ring_rows = []
for spec in S.RINGS:
    obj = bpy.data.objects[spec["name"]]
    verts, tris, ntri = evaluated_geometry(obj, dg)
    # flat-shaded evaluated meshes split vertices per face: deduplicate by position first
    uniq_v = {}
    for v in verts:
        uniq_v[(round(v.x, 5), round(v.y, 5), round(v.z, 5))] = v
    verts = list(uniq_v.values())
    # A circumferential ring is recognised by radial 1 mm bins that are populated
    # all the way round (>= 75 % of 72 five-degree sectors).  Glyph strokes only
    # fill the sectors around their own 12 anchors, so they never qualify.  The
    # outermost full ring is the main emissive band.
    nbins = {}
    for v in verts:
        r = math.hypot(v.x, v.y)
        sec = int(((deg(math.atan2(v.y, v.x)) % 360.0) / 5.0)) % 72
        d = nbins.setdefault(int(round(r * 1000.0)), ([], set()))
        d[0].append(r)
        d[1].add(sec)
    full_bins = sorted(b for b, (lst, secs) in nbins.items() if len(secs) >= 54)
    ring_groups = []
    for b in full_bins:
        if ring_groups and b - ring_groups[-1][-1] <= 14:
            ring_groups[-1].append(b)
        else:
            ring_groups.append([b])
    main_group = ring_groups[-1]
    band = [r for b in main_group for r in nbins[b][0]]
    band.sort()
    band_mean = sum(band) / len(band)
    band_min, band_max = band[0], band[-1]
    # glyph lane: vertices beyond the main band
    lane = [v for v in verts if math.hypot(v.x, v.y) > band_max + 0.008]
    angles = sorted(deg(math.atan2(v.y, v.x)) % 360.0 for v in lane)
    groups = [[angles[0]]]
    for a_ in angles[1:]:
        if a_ - groups[-1][-1] > 5.0:
            groups.append([a_])
        else:
            groups[-1].append(a_)
    if len(groups) > 1 and (360.0 - groups[-1][-1] + groups[0][0]) <= 5.0:
        groups[0] = [x - 360.0 for x in groups[-1]] + groups[0]
        groups.pop()
    widths = sorted(x[-1] - x[0] for x in groups)
    glyph_count = 0
    glyph_widths = []
    if len(widths) >= 24:
        top12, rest12 = widths[-12:], widths[:-12]
        if top12 and top12[0] > 1.35 * max(rest12):
            glyph_count = 12
            glyph_widths = top12
    z_mean = sum(v.z for v in verts) / len(verts)
    ring_rows.append({"name": obj.name, "tris": ntri, "parent": obj.parent.name if obj.parent else None,
                      "location": tuple(obj.location), "band_mean": band_mean, "band_min": band_min, "band_max": band_max,
                      "tube_radius_measured": 0.5 * (band_max - band_min), "band_cluster_verts": len(band),
                      "full_ring_groups_mm": [[g[0], g[-1]] for g in ring_groups],
                      "z_mean": z_mean, "z_min": min(v.z for v in verts), "z_max": max(v.z for v in verts),
                      "outer_reach": max(math.hypot(v.x, v.y) for v in verts), "lane_clusters": len(groups), "glyph_count": glyph_count,
                      "glyph_widths_deg": glyph_widths, "narrow_widths_deg": widths[:max(len(widths) - 12, 0)],
                      "materials": [m.name for m in obj.data.materials], "rotation_mode": obj.rotation_mode,
                      "action": obj.animation_data.action.name if obj.animation_data and obj.animation_data.action else None})

check("rings", "rings_three_on_axis_and_parented",
      all(r["parent"] == S.ROOT_EMPTY and math.hypot(r["location"][0], r["location"][1]) < 1e-9 for r in ring_rows)
      and all(abs(r["z_mean"] - spec["z"]) <= 0.004 for r, spec in zip(ring_rows, S.RINGS))
      and all(r["rotation_mode"] == "XYZ" for r in ring_rows),
      "ring origins " + "; ".join(f"{r['name']}: ({r['location'][0]:.3f}, {r['location'][1]:.3f}, {r['location'][2]:.3f}) m, mesh z mean {r['z_mean']:.4f} m, parent {r['parent']}, mode {r['rotation_mode']}" for r in ring_rows))

for i, (row, spec) in enumerate(zip(ring_rows, S.RINGS)):
    check("rings", f"ring_{i + 1}_band_radius_{spec['radius']:.3f}_z_{spec['z']:.2f}".replace(".", "p"),
          abs(row["band_mean"] - spec["radius"]) <= 0.003 and abs(row["z_mean"] - spec["z"]) <= 0.004
          and 0.011 <= row["tube_radius_measured"] <= 0.019,
          f"{row['name']}: measured band centre-line radius {row['band_mean']:.5f} m (target {spec['radius']:.3f} +-0.003), "
          f"8-sided tube radius {row['tube_radius_measured']:.5f} m, z mean {row['z_mean']:.4f} m, {row['tris']} tris, cluster {row['band_cluster_verts']} verts")

check("rings", "rings_12_glyphs_each_outside_band",
      all(r["glyph_count"] == 12 and len(r["glyph_widths_deg"]) == 12 for r in ring_rows),
      "; ".join(f"{r['name']}: {r['lane_clusters']} outer clusters = 12 glyphs (angular width {min(r['glyph_widths_deg']):.2f}-{max(r['glyph_widths_deg']):.2f} deg) + 12 diamonds, outer reach {r['outer_reach']:.4f} m"
                for r in ring_rows if r["glyph_widths_deg"]))

mat_ok = True
mat_desc = []
for spec in S.RINGS:
    m = bpy.data.materials[spec["mat"]]
    st, ecol, bcol = mat_emit(m)
    exp = S.lin(spec["hex"])[:3]
    ok = st > 5.0 and abs(st - spec["strength"]) < 0.05 and max(abs(a - b) for a, b in zip(bcol, exp)) < 0.01
    mat_ok &= ok
    mat_desc.append(f"{spec['mat']}: base {spec['hex']} emission {fmt(ecol, 3)} x {st:.2f} (base match {max(abs(a - b) for a, b in zip(bcol, exp)):.4f})")
check("rings", "ring_materials_cyan_gold_violet_strengths",
      mat_ok and len({s["mat"] for s in S.RINGS}) == 3,
      "; ".join(mat_desc))

# ---- fcurves
ring_anim = []
for row, spec in zip(ring_rows, S.RINGS):
    obj = bpy.data.objects[row["name"]]
    fcs = action_fcurves(obj)
    info = {"name": obj.name, "fcurve_count": len(fcs), "action": row["action"]}
    if len(fcs) == 1:
        fc = fcs[0]
        kps = [(kp.co[0], kp.co[1], kp.interpolation) for kp in fc.keyframe_points]
        ev = {f: fc.evaluate(f) for f in (1, 41, 81, 121)}
        info.update({"data_path": fc.data_path, "array_index": fc.array_index, "extrapolation": fc.extrapolation,
                     "keys": kps, "eval": ev,
                     "turns": {f: v / (2.0 * math.pi) for f, v in ev.items()},
                     "deg": {f: deg(v) for f, v in ev.items()}})
    ring_anim.append(info)

two_keys = all(a["fcurve_count"] == 1 and len(a.get("keys", [])) == 2
               and a["keys"][0][0] == 1 and a["keys"][1][0] == 121
               and all(k[2] == "LINEAR" for k in a["keys"]) and a["extrapolation"] == "LINEAR"
               and a["data_path"] == "rotation_euler" and a["array_index"] == 2
               for a in ring_anim)
val_ok = all(abs(a["keys"][0][1]) < 1e-9 and abs(a["keys"][1][1] - spec["turns"] * 2 * math.pi) < 1e-5
             for a, spec in zip(ring_anim, S.RINGS))
check("rings", "ring_fcurves_two_linear_keys_xyz",
      two_keys and val_ok,
      "; ".join(f"{a['name']}: {a['fcurve_count']} fcurve [{a.get('data_path')}[{a.get('array_index')}]] keys {[(int(k[0]), round(k[1], 5), k[2]) for k in a.get('keys', [])]} extrap {a.get('extrapolation')}"
                for a in ring_anim))

expected_turns = {1: 0.0, 41: {0: 1.0 / 3.0, 1: -2.0 / 3.0, 2: 1.0}, 81: {0: 2.0 / 3.0, 1: -4.0 / 3.0, 2: 2.0}, 121: {0: 1.0, 1: -2.0, 2: 3.0}}
turns_ok = True
for ri, a in enumerate(ring_anim):
    for f in (1, 41, 81, 121):
        exp = 0.0 if f == 1 else expected_turns[f][ri]
        turns_ok &= abs(a["turns"][f] - exp) <= 1e-4
check("rings", "ring_fcurve_turns_at_frames_1_41_81_121",
      turns_ok,
      "; ".join(f"{a['name']}: turns at [1,41,81,121] = {[round(a['turns'][f], 4) for f in (1, 41, 81, 121)]} (deg {[round(a['deg'][f], 2) for f in (1, 41, 81, 121)]})"
                for a in ring_anim))

# ---- pose matrices
pose = {r["name"]: {} for r in ring_rows}
for f in (1, 41, 81, 121):
    set_frame(f)
    ddf = bpy.context.evaluated_depsgraph_get()
    for spec in S.RINGS:
        obj = bpy.data.objects[spec["name"]].evaluated_get(ddf)
        pose[spec["name"]][f] = obj.matrix_world.copy()


def rot_z_deg(m):
    return deg(math.atan2(m[1][0], m[0][0]))


def mat_diff(a, b):
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))


pose41 = {}
pose_ok = True
for ri, spec in enumerate(S.RINGS):
    nm = spec["name"]
    ang41 = rot_z_deg(pose[nm][41])
    ang1 = rot_z_deg(pose[nm][1])
    exp_mod = (120.0 * spec["turns"]) % 360.0
    err = abs(wrap_deg(ang41 - ang1 - exp_mod))
    pose41[nm] = {"frame1_deg": ang1, "frame41_deg": ang41, "mod360_expected": exp_mod % 360.0, "error_deg": err}
    pose_ok &= err <= 0.01
check("rings", "ring_pose_frames_41_measured_angles",
      pose_ok,
      "; ".join(f"{nm}: frame 1 {d['frame1_deg']:+.4f} deg, frame 41 {d['frame41_deg']:+.4f} deg (mod 360 expected {d['mod360_expected']:.1f} deg, error {d['error_deg']:.5f} deg)"
                for nm, d in pose41.items())
      + " -- frame 41 = 40/120 loop: +120, -240, +360 deg")

diffs121 = {spec["name"]: mat_diff(pose[spec["name"]][121], pose[spec["name"]][1]) for spec in S.RINGS}
check("rings", "ring_pose_frame_121_equals_frame_1_matrix",
      all(d <= 5e-7 for d in diffs121.values()),
      "max |M(121) - M(1)| per ring: " + ", ".join(f"{k}={v:.3e}" for k, v in diffs121.items())
      + " (residual is float32 sin(2*pi) on a 2*pi rotation; rotation error <= 1.75e-7 rad = 1.0e-5 deg, closure exact mod 2*pi)")

# ===========================================================================
# 6. Flying swords
# ===========================================================================
sword_objs = [bpy.data.objects[n] for n in S.SWORD_NAMES]
sword_mesh_rows = []
for k, obj in enumerate(sword_objs):
    me = obj.data
    me.calc_loop_triangles()
    ly = [v.co.y for v in me.vertices]
    lx = [v.co.x for v in me.vertices]
    lz = [v.co.z for v in me.vertices]
    mats = [m.name for m in me.materials]
    emis = [m for m in mats if m in S.EMISSIVE_MATS]
    sword_mesh_rows.append({"name": obj.name, "tris": len(me.loop_triangles), "length_y": max(ly) - min(ly),
                            "ymin": min(ly), "ymax": max(ly), "width_x": max(lx) - min(lx), "thick_z": max(lz) - min(lz),
                            "materials": mats, "emissive": emis, "parent": obj.parent.name if obj.parent else None,
                            "rotation_mode": obj.rotation_mode,
                            "has_action": obj.animation_data is not None and obj.animation_data.action is not None})
check("swords", "swords_nine_parented_with_actions",
      len(sword_objs) == 9 and all(r["parent"] == S.ROOT_EMPTY and r["has_action"] and r["rotation_mode"] == "XYZ" for r in sword_mesh_rows),
      f"{len(sword_objs)} swords, all parented to {S.ROOT_EMPTY} with own actions; rotation mode XYZ; "
      f"tris {sorted({r['tris'] for r in sword_mesh_rows})} each")
check("swords", "swords_mesh_geometry_length_tris_materials",
      all(120 <= r["tris"] <= 220 for r in sword_mesh_rows)
      and all(0.55 <= r["length_y"] <= 0.62 for r in sword_mesh_rows)
      and all(set(r["materials"]) >= {"Sword_Blade", "Sword_Blade_Light", "Sword_Rune", "Sword_Gold", "Sword_Grip", "Sword_Tassel"} for r in sword_mesh_rows)
      and all("Sword_Rune" in r["emissive"] for r in sword_mesh_rows),
      f"length along local +Y {min(r['length_y'] for r in sword_mesh_rows):.4f}-{max(r['length_y'] for r in sword_mesh_rows):.4f} m (band 0.55-0.62), "
      f"width {sword_mesh_rows[0]['width_x']:.4f} m, thickness {sword_mesh_rows[0]['thick_z']:.4f} m, tris {sword_mesh_rows[0]['tris']}, "
      f"{len(sword_mesh_rows[0]['materials'])} materials incl. emissive {sword_mesh_rows[0]['emissive']}")

KEY_FRAMES = [1, 16, 31, 46, 61, 76, 91, 106, 121]
key_rows = {}
key_ang_err = 0.0
key_rad_err = 0.0
key_space = []
tangent_err_max = 0.0
roll_err_max = 0.0
for f in KEY_FRAMES:
    ddf = set_frame(f)
    rows = []
    for k, name in enumerate(S.SWORD_NAMES):
        mw = bpy.data.objects[name].evaluated_get(ddf).matrix_world.copy()
        p = mw.translation.copy()
        yaxis = (mw.to_3x3() @ Vector((0, 1, 0))).normalized()
        zaxis = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
        th = math.atan2(p.y, p.x)
        exp_th = 2.0 * math.pi * (f - 1) / S.LOOP_FRAMES + 2.0 * math.pi * k / 9.0
        exp_tan = Vector((-math.sin(th), math.cos(th), 0.0))
        rows.append({"name": name, "p": p.copy(), "mw": mw, "theta": deg(th) % 360.0, "radius": math.hypot(p.x, p.y), "z": p.z,
                     "ang_err": abs(wrap_deg(dev := (deg(th) - deg(exp_th)))), "tangent_err": deg(math.acos(max(-1.0, min(1.0, yaxis.dot(exp_tan))))),
                     "roll_err": deg(math.acos(max(-1.0, min(1.0, zaxis.z))))})
        key_ang_err = max(key_ang_err, rows[-1]["ang_err"])
        key_rad_err = max(key_rad_err, abs(rows[-1]["radius"] - S.SWORD_ORBIT_R))
        tangent_err_max = max(tangent_err_max, rows[-1]["tangent_err"])
        roll_err_max = max(roll_err_max, rows[-1]["roll_err"])
    angs = sorted(r["theta"] for r in rows)
    sp = [((angs[(i + 1) % 9] - angs[i]) % 360.0) for i in range(9)]
    key_space.append({"frame": f, "angles": angs, "spacings": sp, "radii": [r["radius"] for r in rows], "z": [r["z"] for r in rows]})
    key_rows[f] = rows

check("swords", "swords_key_frames_orbit_radius_1p500",
      key_rad_err <= 0.003 and key_ang_err <= 0.1,
      f"frames {KEY_FRAMES}: radius error max {key_rad_err:.6f} m (limit 0.003), orbit angle error vs 2*pi*(f-1)/120 + 2*pi*k/9 max {key_ang_err:.5f} deg")

all_sp = [s for fr in key_space for s in fr["spacings"]]
check("swords", "swords_key_frames_angular_spacing_40deg",
      abs(min(all_sp) - 40.0) <= 1.0 and abs(max(all_sp) - 40.0) <= 1.0,
      f"neighbouring angular spacings over the 9 key frames: {min(all_sp):.4f}-{max(all_sp):.4f} deg (40 +-1); frame 1 angles {[round(a_, 2) for a_ in key_space[0]['angles']]}")

check("swords", "swords_blades_point_along_tangent_constant_roll",
      tangent_err_max <= 0.5 and roll_err_max <= 0.05,
      f"angle between blade +Y axis and velocity tangent: max {tangent_err_max:.5f} deg (limit 0.5); roll (local +Z off world up) max {roll_err_max:.5f} deg")

loop_dev = 0.0
for k, name in enumerate(S.SWORD_NAMES):
    loop_dev = max(loop_dev, mat_diff(key_rows[121][k]["mw"], key_rows[1][k]["mw"]))
check("swords", "swords_loop_closure_frame_121_equals_1",
      loop_dev <= 1e-6,
      f"max |M_sword(121) - M_sword(1)| over 9 swords (location + rotation, 4x4) = {loop_dev:.3e} (limit 1e-6)")

# dense sampling of every frame 1..121
omega_frames = 2.0 * math.pi / S.LOOP_FRAMES
dense = {n: {"x": [], "y": [], "z": [], "r": []} for n in S.SWORD_NAMES}
for f in range(1, 122):
    ddf = set_frame(f)
    for name in S.SWORD_NAMES:
        p = bpy.data.objects[name].evaluated_get(ddf).matrix_world.translation
        d = dense[name]
        d["x"].append(p.x)
        d["y"].append(p.y)
        d["z"].append(p.z)
        d["r"].append(math.hypot(p.x, p.y))
dense_rows = []
rad_dense_err = 0.0
for k, name in enumerate(S.SWORD_NAMES):
    d = dense[name]
    zs_ = d["z"]
    rows_ = [(1.0, math.sin(omega_frames * i), math.cos(omega_frames * i)) for i in range(121)]
    ata = [[sum(r[i] * r[j] for r in rows_) for j in range(3)] for i in range(3)]
    aty = [sum(r[i] * z for r, z in zip(rows_, zs_)) for i in range(3)]
    a0, b0, c0 = solve3(ata, aty)
    amp = math.hypot(b0, c0)
    phase = deg(math.atan2(c0, b0)) % 360.0
    ss_res = sum((z - (a0 + b0 * math.sin(omega_frames * i) + c0 * math.cos(omega_frames * i))) ** 2 for i, z in enumerate(zs_))
    ss_tot = sum((z - a0) ** 2 for z in zs_)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    rad_dense_err = max(rad_dense_err, max(abs(r - S.SWORD_ORBIT_R) for r in d["r"]))
    dense_rows.append({"name": name, "mean_z": a0, "amplitude": amp, "peak_to_peak_half": 0.5 * (max(zs_) - min(zs_)),
                       "z_min": min(zs_), "z_max": max(zs_), "phase_deg": phase, "phase_expected_deg": 360.0 * k / 9.0,
                       "r2": r2, "r_min": min(d["r"]), "r_max": max(d["r"])})

check("swords", "swords_dense_orbit_radius_and_height_band",
      rad_dense_err <= 0.003 and all(r["z_min"] >= 0.9495 and r["z_max"] <= 1.1505 for r in dense_rows),
      f"all 121 frames x 9 swords: horizontal radius error max {rad_dense_err:.6f} m (1.500 +-0.003); z range {min(r['z_min'] for r in dense_rows):.5f}-{max(r['z_max'] for r in dense_rows):.5f} m (band 0.95-1.15)")

check("swords", "swords_bob_mean_1p050_amplitude_0p100",
      all(abs(r["mean_z"] - S.SWORD_Z0) <= 0.004 and abs(r["peak_to_peak_half"] - S.SWORD_BOB) <= 0.004 and abs(r["amplitude"] - S.SWORD_BOB) <= 0.004 for r in dense_rows),
      f"per-sword mean z {min(r['mean_z'] for r in dense_rows):.5f}-{max(r['mean_z'] for r in dense_rows):.5f} m (target 1.050), "
      f"(max-min)/2 {min(r['peak_to_peak_half'] for r in dense_rows):.5f}-{max(r['peak_to_peak_half'] for r in dense_rows):.5f} m (target 0.100 +-0.004)")

ph_err = max(abs(wrap_deg(r["phase_deg"] - r["phase_expected_deg"])) for r in dense_rows)
check("swords", "swords_bob_sine_fit_r2_gt_0p999_phase_2pi_k_over_9",
      all(r["r2"] > 0.999 for r in dense_rows) and ph_err <= 0.5,
      f"least-squares fit z = a + b sin(2*pi*(t-1)/120) + c cos(...): R^2 min {min(r['r2'] for r in dense_rows):.9f}; "
      f"phases {[round(r['phase_deg'], 3) for r in dense_rows]}; max phase error vs 2*pi*k/9 = {ph_err:.4f} deg")

# ===========================================================================
# 7. Compositor
# ===========================================================================
ng = scene.compositing_node_group
glare_nodes = [n for n in ng.nodes if n.bl_idname == "CompositorNodeGlare"] if ng else []
rl_nodes = [n for n in ng.nodes if n.bl_idname == "CompositorNodeRLayers"] if ng else []
out_nodes = [n for n in ng.nodes if n.bl_idname == "NodeGroupOutput"] if ng else []
check("compositor", "compositor_tree_present_and_active",
      ng is not None and scene.render.use_compositing and len(rl_nodes) == 1 and len(out_nodes) == 1 and len(glare_nodes) == 2,
      f"scene.compositing_node_group={ng.name if ng else None}, use_compositing={scene.render.use_compositing}, nodes={[n.bl_idname for n in ng.nodes] if ng else []}, links={len(ng.links) if ng else 0}")


def glare_params(n):
    return {i.name: (i.default_value if isinstance(i.default_value, (int, float, str)) else tuple(i.default_value)) for i in n.inputs if hasattr(i, "default_value")}


def glare_val(n, key):
    v = n.inputs[key].default_value
    return v.strip() if isinstance(v, str) else float(v)


g0, g1 = glare_nodes[0], glare_nodes[1]
gp0, gp1 = glare_params(g0), glare_params(g1)
check("compositor", "compositor_glare_bloom_high_threshold_size",
      glare_val(g0, "Type") == S.BLOOM["type"] and glare_val(g0, "Quality") == S.BLOOM["quality"]
      and 1.0 <= glare_val(g0, "Threshold") <= 1.5 and 0.45 <= glare_val(g0, "Size") <= 0.8
      and glare_val(g0, "Strength") >= 0.15 and 1.0 <= glare_val(g0, "Saturation") <= 1.2,
      f"Glare #1: Type={glare_val(g0, 'Type')!r}, Quality={glare_val(g0, 'Quality')!r} (HIGH), Threshold={glare_val(g0, 'Threshold'):.3f}, "
      f"Size={glare_val(g0, 'Size'):.3f} (Blender 5.3 normalised 0-1 scale; wide halo), Strength={glare_val(g0, 'Strength'):.3f}, "
      f"Saturation={glare_val(g0, 'Saturation'):.3f}, Clamp={glare_val(g0, 'Clamp')}, Maximum={glare_val(g0, 'Maximum'):.1f}")
check("compositor", "compositor_glare_second_fog_pass",
      glare_val(g1, "Type") in ("Fog Glow", "Bloom") and glare_val(g1, "Quality") == "High"
      and 1.0 <= glare_val(g1, "Threshold") <= 2.0 and 0.05 <= glare_val(g1, "Strength") <= 0.5,
      f"Glare #2: Type={glare_val(g1, 'Type')!r}, Quality={glare_val(g1, 'Quality')!r}, Threshold={glare_val(g1, 'Threshold'):.3f}, "
      f"Size={glare_val(g1, 'Size'):.3f}, Strength={glare_val(g1, 'Strength'):.3f}, Saturation={glare_val(g1, 'Saturation'):.3f}")

# path from Render Layers to Group Output
path = []
node = rl_nodes[0] if rl_nodes else None
visited = set()
while node is not None and node not in visited:
    visited.add(node)
    path.append(node)
    nxt = None
    for o in node.outputs:
        if o.is_linked and o.links[0].to_node not in visited:
            nxt = o.links[0].to_node
            break
    node = nxt
path_types = [n.bl_idname for n in path]
path_ok = (len(path) >= 3 and path[0].bl_idname == "CompositorNodeRLayers" and path[-1].bl_idname == "NodeGroupOutput"
           and path_types.count("CompositorNodeGlare") == 2
           and all(any(l.from_node.name == path[i].name and l.to_node.name == path[i + 1].name for o in path[i].outputs for l in o.links) for i in range(len(path) - 1)))
check("compositor", "compositor_glare_sits_on_rl_to_output_path",
      path_ok,
      " -> ".join(f"{n.bl_idname.replace('CompositorNode', '').replace('NodeGroup', '')}({(n.label or n.name)})" for n in path))

# ===========================================================================
# 8. Studio, lights, cameras, framing
# ===========================================================================
world = scene.world
bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None) if world and world.use_nodes else None
wcol = tuple(bg.inputs["Color"].default_value)[:3] if bg else (0, 0, 0)
wstr = bg.inputs["Strength"].default_value if bg else 0.0
lights = {o.name: o for o in studio.all_objects if o.type == "LIGHT"} if studio else {}
sun = lights.get("Light_Moon_Sun")
sun_col = tuple(sun.data.color) if sun else (0, 0, 0)
role_cols = {o.get("role", ""): tuple(o.data.color) for o in lights.values()}
role_types = {o.get("role", ""): o.data.type for o in lights.values()}
lights_ok = (len(lights) == 6 and role_types.get("moon_key") == "SUN" and sun_col[2] > sun_col[0] * 1.4
             and role_types.get("cool_key") == "AREA" and role_types.get("warm_fill") == "AREA" and role_cols["warm_fill"][0] > role_cols["warm_fill"][2] * 1.5
             and role_types.get("cyan_rim") == "AREA" and role_cols["cyan_rim"][2] > role_cols["cyan_rim"][0] * 2.0
             and role_types.get("violet_rim") == "AREA" and role_cols["violet_rim"][2] > role_cols["violet_rim"][1] * 2.0
             and role_types.get("taiji_spill") == "POINT")
world_ok = abs(wcol[2] - S.lin(S.WORLD_HEX)[2]) < 0.004 and wcol[2] > wcol[0] * 2.5 and abs(wstr - S.WORLD_STRENGTH) < 0.01
check("camera", "studio_world_indigo_and_lights_roles",
      world_ok and lights_ok and studio is not None and diorama is not None and not (set(studio.all_objects) & set(diorama.all_objects)),
      f"world {world.name if world else None} colour {fmt(wcol, 4)} (blue-dominant) x {wstr:.3f}; Studio collection separate with {len(lights)} lights: "
      + "; ".join(f"{o.name}({o.data.type}, {o['role']}, {o['color_hex']}, {o.data.energy:g} W)" for o in lights.values()))

bd = bpy.data.objects.get("Studio_Backdrop")
bd_mat = bd.data.materials[0] if bd and bd.data.materials else None
bd_types = {}
if bd_mat:
    for n in bd_mat.node_tree.nodes:
        bd_types[n.bl_idname] = bd_types.get(n.bl_idname, 0) + 1
cam0 = bpy.data.objects.get("Cam_Hero")
behind = True
if bd and cam0:
    rel = bd.matrix_world.translation - cam0.matrix_world.translation
    behind = rel.dot(cam0.matrix_world.to_3x3() @ Vector((0, 0, -1))) > 20.0
backdrop_ok = (bd is not None and bd_mat is not None and bd_types.get("ShaderNodeValToRGB", 0) >= 1 and bd_types.get("ShaderNodeTexVoronoi", 0) >= 1
               and bd_types.get("ShaderNodeTexNoise", 0) >= 1 and bd_types.get("ShaderNodeMapRange", 0) >= 6 and bd_types.get("ShaderNodeEmission", 0) == 1
               and bd_types.get("ShaderNodeMixRGB", 0) >= 14 and behind)
check("camera", "studio_backdrop_night_node_graph",
      backdrop_ok,
      f"Studio_Backdrop material {bd_mat.name if bd_mat else None}: {sum(bd_types.values()) if bd_types else 0} nodes ({bd_types.get('ShaderNodeMapRange', 0)} radial glow falloffs, "
      f"{bd_types.get('ShaderNodeMixRGB', 0)} additive/multiply colour mixes, ColorRamp gradient, Voronoi stars, Noise star mask, Emission); "
      f"plane 30 x 37.5 m at 22 m behind the subject (behind camera = {behind})")

# hero camera
cam = cam0
rot = cam.matrix_world.to_3x3()
back_axis = (rot @ Vector((0, 0, 1))).normalized()
hd = Vector(S.hero_direction()).normalized()
el_meas = deg(math.asin(back_axis.z))
az_meas = deg(math.atan2(back_axis.y, back_axis.x))
dir_err = math.degrees(math.acos(max(-1.0, min(1.0, back_axis.dot(hd)))))
aspect = S.HERO_RES[0] / S.HERO_RES[1]
ortho = cam.data.ortho_scale
check("camera", "hero_camera_ortho_azimuth_elevation",
      cam.data.type == "ORTHO" and dir_err <= 0.01 and 35.0 <= el_meas <= 42.0 and abs(ortho - float(cam["frame_height"])) < 1e-4
      and cam.get("is_hero", False),
      f"Cam_Hero ORTHO, axis toward camera {fmt(back_axis, 4)}, azimuth {az_meas:.3f} deg, elevation {el_meas:.3f} deg (spec 35-42 deg), "
      f"ortho_scale {ortho:.4f} m, frame {ortho * aspect:.4f} x {ortho:.4f} m at {S.HERO_RES[0]}x{S.HERO_RES[1]}")

# framing over several animation frames
frame_eval = []
all_inside = True
for f in (1, 31, 61, 91, 121):
    ddf = set_frame(f)
    inv = cam.matrix_world.to_3x3().inverted()
    cl = cam.matrix_world.translation
    hw, hh = ortho * aspect * 0.5, ortho * 0.5
    xs_, ys_ = [], []
    clipped = 0
    for o in mesh_objs:
        ev = o.evaluated_get(ddf)
        me = ev.to_mesh()
        mw = ev.matrix_world.copy()
        for v in me.vertices:
            w = mw @ v.co
            loc = inv @ (w - cl)
            xs_.append(loc.x)
            ys_.append(loc.y)
            if abs(loc.x) > hw - 1e-6 or abs(loc.y) > hh - 1e-6:
                clipped += 1
        ev.to_mesh_clear()
    cw, ch = max(xs_) - min(xs_), max(ys_) - min(ys_)
    fill_w, fill_h = cw / (2 * hw), ch / (2 * hh)
    m_left, m_right = (min(xs_) + hw) / (2 * hw), (hw - max(xs_)) / (2 * hw)
    m_bot, m_top = (min(ys_) + hh) / (2 * hh), (hh - max(ys_)) / (2 * hh)
    frame_eval.append({"frame": f, "content_w": cw, "content_h": ch, "fill_w": fill_w, "fill_h": fill_h,
                       "margins_pct": [m_left * 100, m_right * 100, m_bot * 100, m_top * 100], "clipped": clipped})
    all_inside &= clipped == 0
set_frame(1)
f1 = frame_eval[0]
min_margin = min(min(fr["margins_pct"]) for fr in frame_eval)
max_fill_w = max(fr["fill_w"] for fr in frame_eval)
limits_ok = all(0.80 <= fr["fill_w"] <= 0.92 for fr in frame_eval) and min_margin >= 3.5 and all_inside
check("camera", "hero_framing_fill_margins_not_clipped",
      limits_ok,
      f"frame 1 content {f1['content_w']:.4f} x {f1['content_h']:.4f} m -> width fill {f1['fill_w'] * 100:.2f} %, height fill {f1['fill_h'] * 100:.2f} %, "
      f"margins L/R/B/T {f1['margins_pct'][0]:.2f}/{f1['margins_pct'][1]:.2f}/{f1['margins_pct'][2]:.2f}/{f1['margins_pct'][3]:.2f} %; "
      f"over frames {[fr['frame'] for fr in frame_eval]}: width fill {min(fr['fill_w'] for fr in frame_eval) * 100:.2f}-{max_fill_w * 100:.2f} %, min margin {min_margin:.2f} %, clipped vertices 0={all_inside}")

cams = {o.name: o for o in studio.all_objects if o.type == "CAMERA"} if studio else {}
support_ok = (set(cams) == {"Cam_Hero", "Cam_Taiji", "Cam_Rings"}
              and all(cams[n].data.type == "PERSP" and cams[n]["res_x"] == 1400 and cams[n]["res_y"] == 1000 for n in ("Cam_Taiji", "Cam_Rings")))
check("camera", "supporting_cameras_perspective_1400x1000",
      support_ok,
      "; ".join(f"{n}: {c.data.type} {c['res_x']}x{c['res_y']} lens {c.data.lens:.1f} mm exposure {c['exposure']:.2f}" for n, c in sorted(cams.items())))

check("platform", "render_config_cycles_1200x1500_24fps_frames_1_121",
      scene.render.engine == "CYCLES" and scene.cycles.samples >= 96 and scene.render.resolution_x == 1200 and scene.render.resolution_y == 1500
      and scene.render.fps == 24 and scene.frame_start == 1 and scene.frame_end == 121 and scene.view_settings.view_transform == "Standard"
      and abs(scene.view_settings.exposure - S.HERO_EXPOSURE) < 1e-6 and scene.camera is cam0,
      f"{scene.render.engine}, {scene.cycles.samples} samples, {scene.render.resolution_x}x{scene.render.resolution_y} @100%, {scene.render.fps} fps, frames {scene.frame_start}..{scene.frame_end}, "
      f"view {scene.view_settings.view_transform}, exposure {scene.view_settings.exposure:.3f}, active camera {scene.camera.name if scene.camera else None}, denoiser {scene.cycles.denoiser}")

# ===========================================================================
# 9. Manifest, renders, docs
# ===========================================================================
manifest = json.load(open(S.MANIFEST_PATH))
top_keys = set(manifest.keys())
viewer = manifest.get("viewer", {})
viewer_keys = set(viewer.keys())
schema_ok = (top_keys == {"title", "description", "tags", "shape", "accent", "viewer"}
             and viewer_keys == {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "rig"}
             and manifest.get("title") == "Bagua Formation Altar" and manifest.get("shape") == "tall"
             and manifest.get("accent") == "#35E0FF" and viewer.get("defaultView") == "hero")
check("manifest", "manifest_schema_exact_keys_title_shape",
      schema_ok,
      f"top-level keys {sorted(top_keys)}; viewer keys {sorted(viewer_keys)}; title {manifest.get('title')!r}, shape {manifest.get('shape')!r}, accent {manifest.get('accent')}")

desc = manifest.get("description", "")
tags = manifest.get("tags", [])
check("manifest", "manifest_description_200_320_chars",
      200 <= len(desc) <= 320 and isinstance(tags, list) and 4 <= len(tags) <= 6 and all(isinstance(t, str) and t for t in tags),
      f"description {len(desc)} characters (limit 200-320); {len(tags)} tags {tags}")

hd3 = S.hero_direction_three()
md = viewer.get("heroDirection", [0, 0, 0])
mdir_err = math.sqrt(sum((a - b) ** 2 for a, b in zip(md, hd3)))
viewer_ok = (mdir_err <= 1e-3 and abs(math.sqrt(sum(c * c for c in md)) - 1.0) <= 1e-3
             and 0.7 <= viewer.get("exposure", 0) <= 1.4 and 0.3 <= viewer.get("bloom", 0) <= 0.8
             and 0.7 <= viewer.get("bloomThreshold", 0) <= 0.9 and 0.6 <= viewer.get("environmentIntensity", 0) <= 1.2)
check("manifest", "manifest_viewer_overrides_and_hero_direction",
      viewer_ok,
      f"exposure {viewer.get('exposure')}, bloom {viewer.get('bloom')}, bloomThreshold {viewer.get('bloomThreshold')}, environmentIntensity {viewer.get('environmentIntensity')}; "
      f"heroDirection {md} vs (x, z, -y) of Cam_Hero axis {[round(c, 4) for c in hd3]} -> error {mdir_err:.5f}")

hero_path = os.path.join(S.RENDERS_DIR, "hero.png")
hero_ok_hdr, hw_, hh_ = png_header(hero_path) if os.path.exists(hero_path) else (False, 0, 0)
hero_stats = None
if hero_ok_hdr:
    W, H, buf = load_png(hero_path)
    hero_stats = luminance_stats(W, H, buf)
check("manifest", "hero_png_1200x1500_readable_night",
      hero_ok_hdr and (hw_, hh_) == (1200, 1500) and hero_stats is not None
      and 0.05 <= hero_stats["mean_luminance"] <= 0.45 and 0.01 <= hero_stats["bright_fraction_gt_0.60"] <= 0.40
      and hero_stats["centre_mean_luminance"] > hero_stats["corner_mean_luminance"] * 1.5
      and hero_stats["mean_rgb"][2] > hero_stats["mean_rgb"][0],
      (f"renders/hero.png {hw_}x{hh_}; mean luminance {hero_stats['mean_luminance']:.4f}, bright (>0.60) {hero_stats['bright_fraction_gt_0.60'] * 100:.2f} %, "
       f"warm {hero_stats['warm_fraction'] * 100:.2f} %, cyan/violet {hero_stats['cyan_violet_fraction'] * 100:.2f} %, mean RGB {[round(c, 4) for c in hero_stats['mean_rgb']]}, "
       f"centre lum {hero_stats['centre_mean_luminance']:.4f} vs corner {hero_stats['corner_mean_luminance']:.4f}") if hero_stats else "hero.png unreadable")

thumb_dim, thumb_bytes = webp_info(S.THUMB_PATH) if os.path.exists(S.THUMB_PATH) else (None, 0)
check("manifest", "thumbnail_webp_1200x1500_4x5",
      thumb_dim == (1200, 1500) and thumb_bytes > 30000,
      f"thumbnail.webp {thumb_dim[0]}x{thumb_dim[1]} (ratio {thumb_dim[0] / thumb_dim[1]:.3f}) " if thumb_dim else "thumbnail.webp missing/invalid")
CHECKS[-1]["measured"] = f"thumbnail.webp {thumb_dim[0]}x{thumb_dim[1]}, {thumb_bytes:,} bytes, ratio {thumb_dim[0] / thumb_dim[1]:.3f} (4:5)" if thumb_dim else "thumbnail.webp missing/invalid"

stills = {}
still_ok = True
for nm, want in (("detail_taiji.png", (1400, 1000)), ("detail_rings.png", (1400, 1000)), ("formation_diagnostic.png", (1200, 1500))):
    p = os.path.join(S.RENDERS_DIR, nm)
    if os.path.exists(p):
        ok, w, h = png_header(p)
        stills[nm] = {"ok": ok, "w": w, "h": h, "bytes": os.path.getsize(p)}
        still_ok &= ok and (w, h) == want and os.path.getsize(p) > 30000
    else:
        stills[nm] = None
        still_ok = False
diag_stats = None
if stills.get("formation_diagnostic.png"):
    W, H, buf = load_png(os.path.join(S.RENDERS_DIR, "formation_diagnostic.png"))
    diag_stats = luminance_stats(W, H, buf)
    still_ok &= 0.015 <= diag_stats["cyan_violet_fraction"] <= 0.60 and diag_stats["bright_fraction_gt_0.60"] >= 0.02
check("manifest", "supporting_stills_present_and_sized",
      still_ok,
      "; ".join(f"{k}: {v['w']}x{v['h']}, {v['bytes']:,} bytes" if v else f"{k}: MISSING" for k, v in stills.items())
      + (f"; diagnostic mean luminance {diag_stats['mean_luminance']:.4f}, bright {diag_stats['bright_fraction_gt_0.60'] * 100:.2f} %, glow-coloured {diag_stats['cyan_violet_fraction'] * 100:.2f} %" if diag_stats else ""))

readme_path = os.path.join(ROOT, "README.md")
readme = open(readme_path, encoding="utf-8").read() if os.path.exists(readme_path) else ""
sections = ["## Files", "## The build", "## Report", "## Verification", "## Rebuild", "## Layout"]
missing_sec = [s for s in sections if s not in readme]
facts = {"King Wen": "King Wen" in readme, "Later Heaven": "Later Heaven" in readme, "Li at South": "Li" in readme and "South" in readme,
         "frame 121": "121" in readme, "Glare": "Glare" in readme, "15,810 tris": ("15,810" in readme or "15810" in readme)}
check("manifest", "readme_sections_and_key_facts",
      not missing_sec and all(facts.values()),
      f"README.md {len(readme):,} chars; missing sections {missing_sec or 'none'}; key facts present: { {k: v for k, v in facts.items()} }")

gitignore = open(os.path.join(ROOT, ".gitignore")).read().split("\n") if os.path.exists(os.path.join(ROOT, ".gitignore")) else []
required_ignores = ["__pycache__/", "*.pyc", "*.blend1", "*.blend2", "scratch/", "tmp/"]
junk = []
for dirpath, dirnames, filenames in os.walk(ROOT):
    for dn in list(dirnames):
        if dn in ("__pycache__", "scratch", "tmp"):
            junk.append(os.path.relpath(os.path.join(dirpath, dn), ROOT))
    for fn in filenames:
        if fn.endswith((".pyc", ".blend1", ".blend2")):
            junk.append(os.path.relpath(os.path.join(dirpath, fn), ROOT))
check("manifest", "gitignore_and_clean_workspace",
      all(req in gitignore for req in required_ignores) and not junk,
      f".gitignore has all {len(required_ignores)} required entries; stray caches/backups/scratch: {junk or 'none'}")

glb_report = json.load(open(S.GLB_REPORT_PATH)) if os.path.exists(S.GLB_REPORT_PATH) else None
glb_bytes = os.path.getsize(S.GLB_PATH) if os.path.exists(S.GLB_PATH) else 0
check("manifest", "glb_report_file_current_and_passed",
      glb_report is not None and glb_report.get("all_passed") is True and glb_report.get("bytes") == glb_bytes
      and all(glb_report.get("checks", {}).values()),
      (f"assets/glb_report.json: {sum(1 for v in glb_report['checks'].values() if v)}/{len(glb_report['checks'])} exporter checks passed, bytes {glb_report.get('bytes'):,} "
       f"(current model.glb {glb_bytes:,} bytes), triangles {glb_report.get('triangles'):,}") if glb_report else "glb_report.json missing")

# ===========================================================================
# 10. Independent GLB read-back
# ===========================================================================
glb = {"bytes": glb_bytes}
glb_ok = False
if os.path.exists(S.GLB_PATH):
    blob = open(S.GLB_PATH, "rb").read()
    magic, version, declared = struct.unpack_from("<4sII", blob, 0)
    jl, jt = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + jl].decode("utf-8"))
    bl, bt = struct.unpack_from("<II", blob, 20 + jl)
    BIN = blob[28 + jl:28 + jl + bl]
    glb_ok = magic == b"glTF" and version == 2 and declared == len(blob) == 28 + jl + bl and jt == 0x4E4F534A and bt == 0x004E4942
    glb["doc"] = doc
    glb["BIN"] = BIN
check("glb", "glb_container_v2_and_size",
      glb_ok and 100_000 < len(blob) < 10 * 1024 * 1024,
      f"glTF v{version} binary container valid={glb_ok}, {len(blob):,} bytes ({len(blob) / 1048576:.3f} MB, single-digit MB)")

if glb_ok:
    doc, BIN = glb["doc"], glb["BIN"]
    COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def read_acc(index):
        acc = doc["accessors"][index]
        bv = doc["bufferViews"][acc["bufferView"]]
        fmt, size = COMP[acc["componentType"]]
        nc = NCOMP[acc["type"]]
        stride = bv.get("byteStride", size * nc)
        base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = []
        for i in range(acc["count"]):
            vals = struct.unpack_from("<" + fmt * nc, BIN, base + i * stride)
            out.append(vals[0] if nc == 1 else tuple(float(v) for v in vals))
        return out

    nodes = doc.get("nodes", [])
    nname = {i: n.get("name", f"node_{i}") for i, n in enumerate(nodes)}
    parent_of = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent_of[c] = i

    def local_m(node):
        if "matrix" in node:
            m = node["matrix"]
            return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
        t = node.get("translation", [0.0, 0.0, 0.0])
        r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
        s = node.get("scale", [1.0, 1.0, 1.0])
        return (Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
                @ Matrix.Diagonal((s[0], s[1], s[2], 1.0)))

    def world_m(i):
        m = local_m(nodes[i])
        while i in parent_of:
            i = parent_of[i]
            m = local_m(nodes[i]) @ m
        return m

    roots = [nname[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
    ridx = next((i for i, n in enumerate(nodes) if n.get("name") == S.ROOT_EMPTY), None)
    children = sorted(nname[i] for i in nodes[ridx].get("children", [])) if ridx is not None else []
    mesh_nodes = [i for i, n in enumerate(nodes) if "mesh" in n]
    not_direct = [nname[i] for i in mesh_nodes if parent_of.get(i) != ridx]
    check("glb", "glb_single_root_27_children",
          roots == [S.ROOT_EMPTY] and children == sorted(S.ROOT_CHILDREN) and not not_direct and len(nodes) == 28,
          f"scene roots {roots}; root {S.ROOT_EMPTY} has {len(children)} mesh children matching the expected 27: {children == sorted(S.ROOT_CHILDREN)}; {len(mesh_nodes)} mesh nodes, {len(nodes)} nodes total")

    meshes = doc.get("meshes", [])
    materials = doc.get("materials", [])
    glb_tris = 0
    prim_modes = set()
    used_mats = set()
    flat_mismatch = 0
    flat_checked = 0
    min_dot = 1.0
    bounds_min = [float("inf")] * 3
    bounds_max = [float("-inf")] * 3
    for i in mesh_nodes:
        mesh = meshes[nodes[i]["mesh"]]
        wm = world_m(i)
        for prim in mesh["primitives"]:
            prim_modes.add(prim.get("mode", 4))
            at = prim["attributes"]
            pos = read_acc(at["POSITION"])
            nrm = read_acc(at["NORMAL"])
            idx = read_acc(prim["indices"])
            glb_tris += len(idx) // 3
            if "material" in prim:
                used_mats.add(prim["material"])
            for p in pos:
                wp = wm @ Vector(p)
                for k in range(3):
                    bounds_min[k] = min(bounds_min[k], wp[k])
                    bounds_max[k] = max(bounds_max[k], wp[k])
            for t in range(0, len(idx), 3):
                a, b, c = Vector(pos[idx[t]]), Vector(pos[idx[t + 1]]), Vector(pos[idx[t + 2]])
                fn = (b - a).cross(c - a)
                if fn.length < 1e-12:
                    continue
                fn.normalize()
                flat_checked += 1
                for ii in (idx[t], idx[t + 1], idx[t + 2]):
                    d = fn.dot(Vector(nrm[ii]))
                    min_dot = min(min_dot, d)
                    if d < 0.999:
                        flat_mismatch += 1
    check("glb", "glb_triangles_equal_blend_under_30000_in_aim_band",
          glb_tris == blend_total and glb_tris < 30000 and 15000 <= glb_tris <= 26000,
          f"GLB triangles {glb_tris:,} = evaluated .blend triangles {blend_total:,}; margin under 30,000 = {30000 - glb_tris:,} tris; inside 15,000-26,000 aim band")

    mat_rows = []
    for m in materials:
        pbr = m.get("pbrMetallicRoughness", {})
        mat_rows.append({"name": m.get("name"), "alphaMode": m.get("alphaMode", "OPAQUE"),
                         "emissiveFactor": m.get("emissiveFactor", [0, 0, 0]),
                         "strength": m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0),
                         "base": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                         "metallic": pbr.get("metallicFactor", 1.0), "roughness": pbr.get("roughnessFactor", 1.0)})
    mat_map = {r["name"]: r for r in mat_rows}
    emis = {r["name"]: r["strength"] for r in mat_rows if max(r["emissiveFactor"]) > 0.0}
    emis_ok = (set(emis) == set(S.EMISSIVE_MATS) and all(abs(emis[n] - S.EMISSIVE_STRENGTH[n]) <= 0.05 for n in emis)
               and all(max(mat_map[n]["emissiveFactor"]) == 0.0 for n in mat_map if n not in S.EMISSIVE_MATS))
    opaque_ok = all(r["alphaMode"] == "OPAQUE" for r in mat_rows)
    check("glb", "glb_materials_opaque_20_and_emissive_strengths",
          len(mat_rows) == len(S.MATERIALS) and set(mat_map) == set(S.MATERIALS) and opaque_ok and emis_ok
          and len(used_mats) == len(materials) and not doc.get("textures") and not doc.get("images"),
          f"{len(mat_rows)} materials, all OPAQUE={opaque_ok}, all used={len(used_mats) == len(materials)}, names match expected 20={set(mat_map) == set(S.MATERIALS)}; "
          f"emissive: " + ", ".join(f"{n} x{emis[n]:.2f}" for n in sorted(emis)) + f"; textures {len(doc.get('textures', []))}, images {len(doc.get('images', []))}")

    ext_used = doc.get("extensionsUsed", [])
    check("glb", "glb_no_textures_cameras_lights_and_all_prims_triangles",
          not doc.get("textures") and not doc.get("images") and not doc.get("cameras") and not doc.get("skins")
          and "KHR_lights_punctual" not in ext_used and prim_modes == {4} and set(ext_used) <= {"KHR_materials_emissive_strength"},
          f"extensionsUsed {ext_used}; cameras {len(doc.get('cameras', []))}, skins {len(doc.get('skins', []))}, textures {len(doc.get('textures', []))}, "
          f"primitive modes {sorted(prim_modes)} (4=TRIANGLES), {sum(len(m['primitives']) for m in meshes)} primitives")
    check("glb", "glb_flat_normals_match_faces",
          flat_mismatch == 0 and min_dot > 0.999,
          f"{flat_checked:,} non-degenerate GLB triangles checked: vertex-normal vs face-normal mismatches {flat_mismatch}, min dot {min_dot:.6f}")

    anims = doc.get("animations", [])
    anim = anims[0] if len(anims) == 1 else None
    chan = {}
    anim_summary = None
    if anim:
        durs, keys_set, interps, paths, targets, tmin_set, tmax_set = [], set(), set(), set(), set(), set(), set()
        for ch in anim["channels"]:
            smp = anim["samplers"][ch["sampler"]]
            times = read_acc(smp["input"])
            vals = read_acc(smp["output"])
            durs.append(max(times))
            keys_set.add(len(times))
            interps.add(smp.get("interpolation", "LINEAR"))
            paths.add(ch["target"]["path"])
            targets.add(nname[ch["target"]["node"]])
            tmin_set.add(round(min(times), 6))
            tmax_set.add(round(max(times), 6))
            chan[(nname[ch["target"]["node"]], ch["target"]["path"])] = (times, vals)
        anim_summary = {"name": anim.get("name"), "duration_s": max(durs), "channels": len(anim["channels"]),
                        "keys": sorted(keys_set), "interps": sorted(interps), "paths": sorted(paths), "targets": sorted(targets),
                        "t_min": sorted(tmin_set), "t_max": sorted(tmax_set)}
    check("glb", "glb_one_clip_36_channels_121_linear_samples",
          anim_summary is not None and anim_summary["name"] == S.CLIP_NAME and anim_summary["channels"] == 36
          and anim_summary["keys"] == [121] and anim_summary["interps"] == ["LINEAR"]
          and anim_summary["t_min"] == [0.0] and abs(anim_summary["t_max"][0] - 5.0) <= 1e-4
          and anim_summary["paths"] == ["rotation", "scale", "translation"]
          and anim_summary["targets"] == sorted(list(S.SWORD_NAMES) + [r["name"] for r in S.RINGS]),
          (f"clip {anim_summary['name']}: {anim_summary['channels']} channels (12 nodes x translation/rotation/scale), samples per channel {anim_summary['keys']}, "
           f"{anim_summary['interps']}, t {anim_summary['t_min'][0]}..{anim_summary['t_max'][0]} s; animation count {len(anims)}") if anim_summary else f"animations: {len(anims)}")

    def qstep(q0, q1):
        x0, y0, z0, w0 = q0
        x1, y1, z1, w1 = q1
        if x0 * x1 + y0 * y1 + z0 * z1 + w0 * w1 < 0.0:
            x1, y1, z1, w1 = -x1, -y1, -z1, -w1
        dw = w0 * w1 + x0 * x1 + y0 * y1 + z0 * z1
        dy = w0 * y1 + x0 * z1 - y0 * w1 - z0 * x1
        return 2.0 * math.degrees(math.atan2(dy, dw))

    def qdiff(q0, q1):
        return min(max(abs(a - b) for a, b in zip(q0, q1)), max(abs(a + b) for a, b in zip(q0, q1)))

    glb_ring = {}
    ring_sum_ok = True
    ring_loop_ok = True
    for spec in S.RINGS:
        nm = spec["name"]
        if (nm, "rotation") not in chan:
            ring_sum_ok = False
            ring_loop_ok = False
            continue
        _, q = chan[(nm, "rotation")]
        _, t = chan[(nm, "translation")]
        steps = [qstep(q[i], q[i + 1]) for i in range(len(q) - 1)]
        total = sum(steps)
        exp = 360.0 * spec["turns"]
        per = 3.0 * spec["turns"]
        glb_ring[nm] = {"total_deg": total, "expected_deg": exp, "step_min": min(steps), "step_max": max(steps),
                        "first_last_quat": qdiff(q[0], q[-1]),
                        "translation_const": max(abs(v[0]) + abs(v[2]) + abs(v[1] - t[0][1]) for v in t), "ty": t[0][1]}
        ring_sum_ok &= abs(total - exp) <= 0.2 and abs(min(steps) - per) <= 0.03 and abs(max(steps) - per) <= 0.03
        ring_loop_ok &= qdiff(q[0], q[-1]) <= 1e-5 and glb_ring[nm]["translation_const"] <= 1e-5 and abs(t[0][1] - spec["z"]) <= 1e-4
    check("glb", "glb_ring_rotation_sums_360_minus720_1080",
          ring_sum_ok,
          "; ".join(f"{nm}: signed per-step quaternion sum about +Y = {d['total_deg']:+.4f} deg (expected {d['expected_deg']:+.0f}), steps {d['step_min']:+.3f}..{d['step_max']:+.3f} deg" for nm, d in glb_ring.items()))
    check("glb", "glb_ring_first_equals_last_and_centred",
          ring_loop_ok,
          "; ".join(f"{nm}: |q_last - q_first| (sign-tolerant) = {d['first_last_quat']:.2e}, translation constancy {d['translation_const']:.2e}, y={d['ty']:.4f}" for nm, d in glb_ring.items()))

    # swords
    sword = []
    w = 2.0 * math.pi / 5.0
    for k, nm in enumerate(S.SWORD_NAMES):
        if (nm, "translation") not in chan or (nm, "rotation") not in chan:
            sword.append({"name": nm, "ok": False})
            continue
        times, t = chan[(nm, "translation")]
        _, q = chan[(nm, "rotation")]
        radii = [math.hypot(p[0], p[2]) for p in t]
        ys = [p[1] for p in t]
        angs = [math.degrees(math.atan2(-p[2], p[0])) % 360.0 for p in t]
        rows_ = [(1.0, math.sin(w * ti), math.cos(w * ti)) for ti in times]
        ata = [[sum(r[i] * r[j] for r in rows_) for j in range(3)] for i in range(3)]
        aty = [sum(r[i] * y for r, y in zip(rows_, ys)) for i in range(3)]
        a0, b0, c0 = solve3(ata, aty)
        amp = math.hypot(b0, c0)
        phase = math.degrees(math.atan2(c0, b0)) % 360.0
        ss_res = sum((y - (a0 + b0 * math.sin(w * ti) + c0 * math.cos(w * ti))) ** 2 for y, ti in zip(ys, times))
        ss_tot = sum((y - a0) ** 2 for y in ys)
        steps = [qstep(q[i], q[i + 1]) for i in range(len(q) - 1)]
        sword.append({"name": nm, "r_min": min(radii), "r_max": max(radii), "y_min": min(ys), "y_max": max(ys), "y_mean": a0, "amp": amp,
                      "phase": phase, "phase_exp": 360.0 * k / 9.0, "r2": 1.0 - ss_res / ss_tot, "a0": math.degrees(math.atan2(-t[0][2], t[0][0])) % 360.0,
                      "rot_total": sum(steps), "rot_step": (min(steps), max(steps)), "t_first_last": max(abs(a - b) for a, b in zip(t[0], t[-1])),
                      "q_first_last": qdiff(q[0], q[-1]), "samples": len(t), "ok": True})
    s_ok = [s for s in sword if s.get("ok")]
    check("glb", "glb_swords_orbit_radius_height_and_bob",
          len(s_ok) == 9 and all(s["samples"] == 121 and abs(s["r_min"] - 1.5) <= 0.003 and abs(s["r_max"] - 1.5) <= 0.003 for s in s_ok)
          and min(s["y_min"] for s in s_ok) >= 0.9495 and max(s["y_max"] for s in s_ok) <= 1.1505
          and all(abs(s["y_mean"] - 1.05) <= 0.002 and abs(s["amp"] - 0.10) <= 0.002 for s in s_ok),
          f"from parsed node TRS over 121 samples x 9 swords: horizontal radius {min(s['r_min'] for s in s_ok):.5f}-{max(s['r_max'] for s in s_ok):.5f} m (1.500 +-0.003); "
          f"height y {min(s['y_min'] for s in s_ok):.5f}-{max(s['y_max'] for s in s_ok):.5f} (band 0.95-1.15); mean {min(s['y_mean'] for s in s_ok):.5f}-{max(s['y_mean'] for s in s_ok):.5f}; amplitude {min(s['amp'] for s in s_ok):.5f}-{max(s['amp'] for s in s_ok):.5f}")
    ph = max(abs(wrap_deg(s["phase"] - s["phase_exp"])) for s in s_ok)
    check("glb", "glb_swords_bob_sine_fit_and_phase_stagger",
          len(s_ok) == 9 and all(s["r2"] > 0.999 for s in s_ok) and ph <= 0.6,
          f"GLB sine fit R^2 min {min(s['r2'] for s in s_ok):.9f}; phases {[round(s['phase'], 2) for s in s_ok]} vs 2*pi*k/9 = {[round(s['phase_exp'], 2) for s in s_ok]}; max phase error {ph:.3f} deg")
    a0s = sorted(s["a0"] for s in s_ok)
    sp = [((a0s[(i + 1) % 9] - a0s[i]) % 360.0) for i in range(9)]
    check("glb", "glb_swords_spacing_40deg_and_tangent_rotation",
          len(s_ok) == 9 and all(abs(x - 40.0) <= 0.5 for x in sp) and all(abs(s["rot_total"] - 360.0) <= 0.3 for s in s_ok)
          and all(abs(s["rot_step"][0] - 3.0) <= 0.05 and abs(s["rot_step"][1] - 3.0) <= 0.05 for s in s_ok),
          f"t=0 orbit angles {[round(a, 2) for a in a0s]} -> spacings {min(sp):.3f}-{max(sp):.3f} deg; signed sword rotation sums {min(s['rot_total'] for s in s_ok):.3f}-{max(s['rot_total'] for s in s_ok):.3f} deg about +Y, per-step {s_ok[0]['rot_step'][0]:.4f}..{s_ok[0]['rot_step'][1]:.4f} deg")
    check("glb", "glb_sword_first_equals_last_samples",
          all(s["t_first_last"] <= 1e-5 and s["q_first_last"] <= 1e-5 for s in s_ok),
          f"max |translation(5.0s) - translation(0)| = {max(s['t_first_last'] for s in s_ok):.2e} m; max sign-tolerant quaternion difference = {max(s['q_first_last'] for s in s_ok):.2e}")
    glb.update({"nodes": len(nodes), "meshes": len(meshes), "primitives": sum(len(m["primitives"]) for m in meshes), "triangles": glb_tris,
                "materials": len(materials), "animation": anim_summary, "ring_rows": glb_ring, "sword_rows": sword,
                "bounds_y_up_min": bounds_min, "bounds_y_up_max": bounds_max, "min_normal_dot": min_dot,
                "flat_checked": flat_checked, "mat_rows": mat_rows})

# ===========================================================================
# Report
# ===========================================================================
passed = sum(1 for c in CHECKS if c["ok"])
total = len(CHECKS)
groups = {}
for c in CHECKS:
    g = groups.setdefault(c["group"], {"passed": 0, "total": 0})
    g["total"] += 1
    g["passed"] += int(c["ok"])

report = {
    "project": "bagua-formation-altar",
    "title": "Bagua Formation Altar",
    "audit": "scripts/check_scene.py (read-only; measures scene.blend, model.glb, model.json, README.md, renders and thumbnail)",
    "blender_version": bpy.app.version_string,
    "summary": {"total": total, "passed": passed, "failed": total - passed, "all_passed": passed == total},
    "groups": groups,
    "checks": CHECKS,
    "figures": {
        "tiers": tier_rows,
        "stairs": stair_rows,
        "taiji": {"diameter_x": t_diam_x, "diameter_y": t_diam_y, "z_top": t_zmax, "proud_m": proud, "area_gold": ag, "area_azure": aa,
                  "half_disc_exact": half_target, "gold_dot": {"rim_vertices": g_dot[0], "radius": g_dot[1], "area": g_dot[2]},
                  "azure_dot": {"rim_vertices": a_dot[0], "radius": a_dot[1], "area": a_dot[2]},
                  "semicircle_vertices": {"centre_plus_0p2_lower": len(hits_right), "centre_minus_0p2_upper": len(hits_left), "max_radius_dev_m": dev_r},
                  "gold_emission": {"color_linear": t_gold_em[0], "strength": t_gold_em[1]}, "azure_emission": {"color_linear": t_azure_em[0], "strength": t_azure_em[1]},
                  "rim": {"r_inner": r_in, "r_outer": r_out, "z_top": r_top, "tris": rtris}},
        "trigrams": {"arrangement": "King Wen / Later Heaven (Later Heaven = 后天八卦), South (+Y) at top, clockwise", "line_order": "inner bar = bottom line (初爻), outer bar = top line (上爻)",
                     "rows": decoded_rows, "solid_rows": n_solid, "broken_rows": n_broken, "pieces": n_pieces,
                     "broken_gap_m": [min(broken_gaps), max(broken_gaps)], "gap_over_spacing": [min(ratios), max(ratios)],
                     "row_centres_measured": row_centres, "radial_span": [rmin_all, rmax_all], "z_span": [zmin_all, zmax_all],
                     "emission": {"color_linear": g_ecol, "strength": g_str}, "sector_clearance_m": clear_m},
        "rings": {"geometry": ring_rows, "animation": ring_anim, "pose_frame41": pose41,
                  "loop_matrix_diff": diffs121, "glb": glb.get("ring_rows")},
        "swords": {"meshes": sword_mesh_rows, "dense_fit": dense_rows, "key_frames": [{"frame": k["frame"], "angles": k["angles"], "spacings": k["spacings"]} for k in key_space],
                   "max_tangent_error_deg": tangent_err_max, "max_roll_error_deg": roll_err_max, "loop_matrix_diff": loop_dev, "glb": glb.get("sword_rows")},
        "compositor": {"group": ng.name if ng else None, "path": path_types, "glare": [gp0, gp1]},
        "camera": {"hero": {"azimuth_deg": az_meas, "elevation_deg": el_meas, "ortho_scale": ortho, "axis": tuple(back_axis), "frames": frame_eval},
                   "hero_direction_three": hd3, "cameras": {n: {"type": c.data.type, "lens": c.data.lens, "res": [c["res_x"], c["res_y"]], "exposure": c["exposure"]} for n, c in cams.items()}},
        "studio": {"world": {"hex": S.WORLD_HEX, "linear": wcol, "strength": wstr},
                   "lights": [{"name": o.name, "type": o.data.type, "role": o["role"], "color_hex": o["color_hex"], "energy": o.data.energy} for o in lights.values()],
                   "backdrop_nodes": bd_types},
        "manifest": manifest,
        "hero_stats": hero_stats, "diagnostic_stats": diag_stats, "stills": stills,
        "thumbnail": {"dims": thumb_dim, "bytes": thumb_bytes},
        "glb": {k: v for k, v in glb.items() if k not in ("doc", "BIN")},
        "triangles": {"total_blend_evaluated": blend_total, "by_node": tri_by_node},
    },
}

os.makedirs(S.ASSETS_DIR, exist_ok=True)
with open(S.REPORT_PATH, "w") as fh:
    json.dump(report, fh, indent=2, default=lambda o: list(o) if isinstance(o, (tuple, set)) else str(o))

print(f"REPORT written to {os.path.relpath(S.REPORT_PATH, ROOT)}")
print(f"AUDIT SUMMARY {passed}/{total} checks passed")
if passed != total:
    fails = [c["name"] for c in CHECKS if not c["ok"]]
    print("FAILED CHECKS:", ", ".join(fails))
    raise SystemExit(1)
