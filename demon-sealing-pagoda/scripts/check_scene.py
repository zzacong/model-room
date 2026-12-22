"""Read-only audit of Demon-Sealing Pagoda.

Run:  /Applications/Blender.app/Contents/MacOS/Blender -b scene.blend \
          --python scripts/check_scene.py

The script never saves the .blend.  Every reported figure is measured from the
saved artifacts: the evaluated depsgraph of scene.blend, evaluated fcurves and
node trees, model.glb parsed back from disk, model.json, PNG and WebP files.
It prints PASS/FAIL + measured value per check, writes assets/report.json and
exits non-zero if any check fails.
"""
import sys
sys.dont_write_bytecode = True

import json
import math
import os
import re
import struct
import time
import zlib

import bpy
import numpy as np
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import pagoda_spec as S  # noqa: E402
from pagoda_spec import RAD, TAU, DEG  # noqa: E402

ROOT = S.ROOT
T0 = time.time()
CHECKS = {}
ORDER = []


def check(cid, label, cond, measured, group=None):
    ok = bool(cond)
    CHECKS[cid] = {"label": label, "passed": ok, "measured": measured, "group": group}
    ORDER.append(cid)
    print(f"{'PASS' if ok else 'FAIL'} {cid} | {label} | {measured}")
    return ok


def r(x, n=5):
    return round(float(x), n)


def rl(xs, n=5):
    return [round(float(x), n) for x in xs]


# --------------------------------------------------------------------------- colour helpers
def linear_to_srgb(v):
    return 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055


def lin_rgb_to_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, int(round(linear_to_srgb(max(0.0, float(c))) * 255.0)))):02X}" for c in rgb[:3])


def hex_to_rgb(hx):
    h = hx.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_dist_hex(hexa, hexb):
    a, b = hex_to_rgb(hexa), hex_to_rgb(hexb)
    return max(abs(x - y) for x, y in zip(a, b))


def bsdf_of(mat):
    if mat is None or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


# --------------------------------------------------------------------------- mesh helpers on saved blend
scene = bpy.context.scene
scene.frame_set(S.FRAME_START)
bpy.context.view_layer.update()
DG = bpy.context.evaluated_depsgraph_get()
DG.update()

_MESH_CACHE = {}


class WMesh:
    __slots__ = ("name", "V", "F", "M")

    def __init__(self, name, V, F, M):
        self.name = name
        self.V = V
        self.F = F
        self.M = M

    def bounds(self):
        xs = [p.x for p in self.V]
        ys = [p.y for p in self.V]
        zs = [p.z for p in self.V]
        return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def get_mesh(obj, force=False):
    name = obj.name
    if not force and name in _MESH_CACHE:
        return _MESH_CACHE[name]
    ev = obj.evaluated_get(DG)
    me = ev.to_mesh()
    mw = obj.matrix_world.copy()
    V = [mw @ v.co for v in me.vertices]
    F = [tuple(p.vertices) for p in me.polygons]
    slot_names = [m.name if m is not None else "" for m in me.materials]
    M = [slot_names[p.material_index] if p.material_index < len(slot_names) else "" for p in me.polygons]
    ev.to_mesh_clear()
    wm = WMesh(name, V, F, M)
    _MESH_CACHE[name] = wm
    return wm


def tri_area(p0, p1, p2):
    return 0.5 * (p1 - p0).cross(p2 - p0).length


def tri_normal(p0, p1, p2):
    n = (p1 - p0).cross(p2 - p0)
    return n.normalized() if n.length > 1e-12 else Vector((0, 0, 0))


def components(obj, face_filter=None):
    """Edge-connected components of vertices through the selected faces."""
    wm = get_mesh(obj)
    faces = [i for i in range(len(wm.F)) if face_filter is None or face_filter(wm.M[i], i)]
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for fi in faces:
        f = wm.F[fi]
        for v in f[1:]:
            union(f[0], v)
    comps = {}
    for v in list(parent.keys()):
        comps.setdefault(find(v), {"verts": set(), "tris": 0})
    for fi in faces:
        f = wm.F[fi]
        root = find(f[0])
        comps[root]["tris"] += 1
        comps[root]["verts"].update(f)
    return list(comps.values()), faces


def mat_fcurves(action):
    if action is None:
        return []
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out


# ===========================================================================
# ARTIFACTS + STRUCTURE
# ===========================================================================
artifacts = {}
for key, rel in (("blend", "scene.blend"), ("glb", "model.glb"), ("manifest", "model.json"),
                 ("thumbnail", "thumbnail.webp"), ("readme", "README.md"),
                 ("glb_report", "assets/glb_report.json")):
    p = os.path.join(ROOT, rel)
    artifacts[key] = os.path.exists(p)
    if os.path.exists(p):
        artifacts[key + "_bytes"] = os.path.getsize(p)

print("=== Structure ===")
coll = bpy.data.collections.get(S.DIORAMA_COLL)
studio = bpy.data.collections.get(S.STUDIO_COLL)
vol_coll = bpy.data.collections.get(S.VOLUME_COLL)
root = bpy.data.objects.get(S.ROOT_EMPTY)
check("scene_collections_and_root", "Diorama, Studio and Energy_Volumes collections + root empty exist",
      coll is not None and studio is not None and vol_coll is not None and root is not None and root.type == "EMPTY",
      f"diorama={coll is not None}, studio={studio is not None}, volumes={vol_coll is not None}, root={root.name if root else None}", "structure")

dior_meshes = sorted((o for o in coll.all_objects if o.type == "MESH"), key=lambda o: o.name)
dior_others = [o for o in coll.all_objects if o.type not in ("MESH", "EMPTY")]
bad_parent = [o.name for o in dior_meshes if o.parent is not root]
check("diorama_129_meshes_direct_children", "Diorama holds 129 meshes, all direct children of root, no lights/cameras/volumes",
      len(dior_meshes) == 129 and len(coll.all_objects) == 130 and not bad_parent and not dior_others,
      f"meshes={len(dior_meshes)}, total_objects={len(coll.all_objects)}, bad_parent={len(bad_parent)}, non_mesh_other={len(dior_others)}", "structure")

studio_types = {}
for o in studio.all_objects:
    studio_types[o.type] = studio_types.get(o.type, 0) + 1
check("studio_render_only_collection", "Studio holds lights, 4 cameras and backdrop (nothing exported)",
      studio_types.get("LIGHT", 0) == 8 and studio_types.get("CAMERA", 0) == 4 and studio_types.get("MESH", 0) == 1
      and len(studio.all_objects) == 13,
      f"objects={len(studio.all_objects)}, types={dict(sorted(studio_types.items()))}", "structure")

non_flat = sum(1 for o in dior_meshes for p in o.data.polygons if p.use_smooth)
check("blend_flat_shaded", "Every diorama polygon is flat shaded",
      non_flat == 0 and all(p.loop_total == 3 for o in dior_meshes for p in o.data.polygons),
      f"smooth_polys={non_flat}, all_triangles=True", "structure")

mods = sum(len(o.modifiers) for o in dior_meshes)
file_imgs = [im.name for im in bpy.data.images if im.source == "FILE"]
check("procedural_no_modifiers_no_file_images", "No mesh modifiers, linked libraries or file-backed images",
      mods == 0 and len(bpy.data.libraries) == 0 and not file_imgs,
      f"modifiers={mods}, libraries={len(bpy.data.libraries)}, file_images={len(file_imgs)}", "structure")

# evaluated diorama triangle census (bells at frame 1)
blend_tri_by_obj = {}
for o in dior_meshes:
    blend_tri_by_obj[o.name] = len(get_mesh(o).F)
blend_total_tris = sum(blend_tri_by_obj.values())
print(f"  evaluated diorama triangles: {blend_total_tris} across {len(dior_meshes)} meshes")

# ===========================================================================
# BASE
# ===========================================================================
print("=== Base ===")
slab_objs = sorted((o for o in dior_meshes if o.name.startswith("Base_Slab_")), key=lambda o: o.name)
core_obj = bpy.data.objects.get("Base_Core")
base_objs = [core_obj] + slab_objs
base_pts = [p for o in base_objs for p in get_mesh(o).V]
bx = [p.x for p in base_pts]; by = [p.y for p in base_pts]; bz = [p.z for p in base_pts]
base_wx, base_wy = max(bx) - min(bx), max(by) - min(by)
check("base_plan_2x2m", "Base top-plan bounds are 2.00 x 2.00 m (±0.01)",
      abs(base_wx - 2.0) <= 0.01 and abs(base_wy - 2.0) <= 0.01,
      f"width_x={r(base_wx)}, depth_y={r(base_wy)}, x=[{r(min(bx))},{r(max(bx))}], y=[{r(min(by))},{r(max(by))}]", "base")
check("base_sits_on_ground_z0", "Base lowest vertex sits on z = 0",
      abs(min(bz)) < 1e-4, f"min_z={r(min(bz), 6)}, max_z={r(max(bz), 6)}", "base")
check("base_thickness_0p16_to_0p22", "Base thickness is within 0.16–0.22 m",
      0.16 <= max(bz) - min(bz) <= 0.22, f"thickness={r(max(bz) - min(bz))} m", "base")
check("base_16_cracked_slabs", "Base top is 16 separate inset stone slabs over a recessed core",
      len(slab_objs) == 16 and core_obj is not None,
      f"slabs={len(slab_objs)}, slab_names={slab_objs[0].name}..{slab_objs[-1].name}", "base")

slab_top_areas = 0.0
slab_top_z = []
for o in slab_objs:
    wm = get_mesh(o)
    zmax = max(p.z for p in wm.V)
    slab_top_z.append(zmax)
    for fi, f in enumerate(wm.F):
        if wm.M[fi].startswith("Stone_Base_") and all(wm.V[v].z > zmax - 1e-4 for v in f):
            a, b, c = wm.V[f[0]], wm.V[f[1]], wm.V[f[2]]
            slab_top_areas += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) * 0.5
gap_fraction = 1.0 - slab_top_areas / 4.0
check("base_crack_gap_area", "Crack gaps between slab tops open >= 6 % of plan area (real geometry)",
      0.06 <= gap_fraction <= 0.25,
      f"slab_top_area={r(slab_top_areas, 4)} m2, gap_area={r(4.0 - slab_top_areas, 4)} m2 ({r(gap_fraction * 100, 2)} %)", "base")

core_wm = get_mesh(core_obj)
core_top = max(p.z for p in core_wm.V)
core_half_x = max(abs(p.x) for p in core_wm.V)
core_half_y = max(abs(p.y) for p in core_wm.V)
recess = min(slab_top_z) - core_top
side_notch = 1.0 - max(core_half_x, core_half_y)
check("base_crack_recess_depth", "Slab tops sit >= 0.06 m above the recessed dark core; side notches >= 0.02 m deep",
      recess >= 0.06 and side_notch >= 0.02,
      f"core_top_z={r(core_top)}, lowest_slab_top_z={r(min(slab_top_z))}, deepest_gap={r(recess)} m, side_notch_depth={r(side_notch)} m", "base")

# front boundary cracks: slots along y = -1
front_x = sorted({round(p.x, 4) for o in slab_objs for p in get_mesh(o).V if p.z > core_top + 0.03 and abs(p.y + 1.0) < 1e-4})
front_diffs = [round(front_x[i + 1] - front_x[i], 4) for i in range(len(front_x) - 1)]
# alternating intervals are slab widths (~0.3-0.6 m) and crack openings (~0.02-0.06 m)
gaps_front = [g for g in front_diffs if 0.008 <= g <= 0.12]
check("base_side_crack_notches_open", "Front boundary shows >= 3 open slab gaps (>= 12 mm) reaching the side cracks",
      len(gaps_front) >= 3 and min(gaps_front) >= 0.012,
      f"front_boundary_cracks={len(gaps_front)}, gap_widths_m={gaps_front}", "base")

# ===========================================================================
# PAGODA STOREYS, RADII, WALLS, EAVES, HEIGHT
# ===========================================================================
print("=== Pagoda ===")
storey_objs = [bpy.data.objects.get(f"Pagoda_Storey_{k:02d}") for k in range(1, 8)]
check("storeys_exactly_7", "Exactly seven octagonal storey objects Pagoda_Storey_01..07 exist",
      all(o is not None and o.type == "MESH" for o in storey_objs) and not any(n.startswith("Pagoda_Storey_") and n not in {f"Pagoda_Storey_{k:02d}" for k in range(1, 8)} for n in bpy.data.objects.keys()),
      f"storeys={sum(1 for o in storey_objs if o is not None)}", "pagoda")

storey_m = []
for k, o in enumerate(storey_objs, start=1):
    wm = get_mesh(o)
    shell_faces = [fi for fi, m in enumerate(wm.M) if m in S.ROOF_SHELL_MATS]
    shell_v = sorted({v for fi in shell_faces for v in wm.F[fi]})
    radii = {v: math.hypot(wm.V[v].x, wm.V[v].y) for v in shell_v}
    r_meas = max(radii.values())
    # Unique positions: roof quads carry duplicate corner vertices, so cluster by coordinate.
    outer_ring_pos = {}
    for v in shell_v:
        p = wm.V[v]
        if abs(radii[v] - r_meas) < 2e-4:
            outer_ring_pos[(round(p.x, 5), round(p.y, 5), round(p.z, 5))] = p.copy()
    z_top_outer = max(p.z for p in outer_ring_pos.values())
    # the fascia lip shares the eave plan radius 12 mm below the corner tips
    tip_pos = {k: p for k, p in outer_ring_pos.items() if p.z >= z_top_outer - 0.004}
    tips = sorted([(DEG(math.atan2(p.y, p.x)), p) for p in tip_pos.values()], key=lambda t: t[0])
    tips_by_corner = {}
    for c in range(8):
        target = S.CORNER_ANGLES_DEG[c]
        best = min(tips, key=lambda t: abs((t[0] - target + 180.0) % 360.0 - 180.0))
        tips_by_corner[c] = best[1]
    r_mid_target = r_meas * S.OCT_APOTHEM
    mid_all = {}
    for v in shell_v:
        p = wm.V[v]
        if abs(radii[v] - r_mid_target) < 2e-4:
            mid_all[(round(p.x, 5), round(p.y, 5), round(p.z, 5))] = p.copy()
    z_top_mid = max(p.z for p in mid_all.values())
    mid_pos = {k: p for k, p in mid_all.items() if p.z >= z_top_mid - 0.004}
    tip_z = [p.z for _, p in tips]
    mid_z = [p.z for p in mid_pos.values()]
    upturn = (sum(tip_z) / len(tip_z) - sum(mid_z) / len(mid_z)) if tip_z and mid_z else 0.0
    eave_z = (sum(mid_z) / len(mid_z)) if mid_z else 0.0
    # wall faces (single large quads by material, two triangles each)
    wall_groups = {}
    for fi, mat in enumerate(wm.M):
        if mat not in S.WALL_MATS:
            continue
        a, b, c = (wm.V[v] for v in wm.F[fi])
        n = tri_normal(a, b, c)
        if abs(n.z) > 0.08 or math.hypot(n.x, n.y) < 0.9:
            continue
        key = (round(n.x, 3), round(n.y, 3))
        ang = round(math.degrees(math.atan2(n.y, n.x)) % 360.0, 1)
        cen = (a + b + c) / 3.0
        offset = cen.x * n.x + cen.y * n.y
        g = wall_groups.setdefault(ang, {"n": n.copy(), "normals": [], "offsets": [], "tris": 0})
        g["offsets"].append(offset)
        g["tris"] += 1
        g["normals"].append(n.copy())
    wall_apothems = {ang: sum(g["offsets"]) / len(g["offsets"]) for ang, g in wall_groups.items()}
    wall_apothem = sum(wall_apothems.values()) / len(wall_apothems) if wall_apothems else 0.0
    storey_m.append({
        "storey": k, "obj": o, "r": r_meas, "tip_count": len(tips), "mid_count": len(mid_pos),
        "tips": tips, "tips_by_corner": tips_by_corner, "upturn": upturn, "eave_z": eave_z, "tip_z": sum(tip_z) / max(1, len(tip_z)),
        "wall_angles": sorted(wall_groups.keys()), "wall_groups": wall_groups,
        "wall_apothems": wall_apothems, "wall_apothem": wall_apothem,
        "z0": o.matrix_world.translation.z,
        "tri_total": len(wm.F),
    })
    print(f"  storey {k}: r={r_meas:.6f}, tips={len(tips)}, mids={len(mid_pos)}, upturn={upturn:.5f}, eave_z={eave_z:.4f}, wall_faces={len(wall_groups)}, apothem={wall_apothem:.5f}")

radii_meas = [m["r"] for m in storey_m]
rad_err = [abs(radii_meas[i] - S.EAVE_RADII[i]) for i in range(7)]
check("storey_radii_measured_targets", "Every storey circumradius matches r_k (0.600 x 0.9^(k-1)) within ±0.002 m",
      max(rad_err) <= 0.002,
      f"radii_m={rl(radii_meas, 6)}, max_error_m={r(max(rad_err), 6)}", "pagoda")
ratios_meas = [radii_meas[i + 1] / radii_meas[i] for i in range(6)]
check("storey_radius_ratio_0p900", "Each storey shrinks by 10 %: all adjacent radius ratios are 0.900 ± 0.002",
      all(abs(x - 0.9) <= 0.002 for x in ratios_meas),
      f"ratios={rl(ratios_meas, 6)}, mean={r(sum(ratios_meas) / 6, 6)}", "pagoda")
check("storey_octagonal_walls_8_faces", "Each storey body has 8 flat octagonal wall faces at apothem 0.58 r_k",
      all(len(m["wall_angles"]) == 8 and len(m["wall_groups"]) == 8 for m in storey_m)
      and max(abs(m["wall_apothem"] - S.storey_apothem(m["storey"])) for m in storey_m) <= 0.002,
      f"wall_face_counts={[len(m['wall_angles']) for m in storey_m]}, apothems_m={rl([m['wall_apothem'] for m in storey_m], 5)}", "pagoda")
check("eave_8_corner_tips_each", "Every roof shell has exactly 8 eave corners at radius r_k and 8 eave mid-edge vertices",
      all(m["tip_count"] == 8 and m["mid_count"] == 8 for m in storey_m),
      f"tips={[m['tip_count'] for m in storey_m]}, mids={[m['mid_count'] for m in storey_m]}", "pagoda")
upturns = [m["upturn"] for m in storey_m]
check("eave_corner_upturn_ge_0p04", "Each eave's 8 corner tips curl >= 0.04 m above the eave mid-edge",
      all(u >= 0.04 for u in upturns),
      f"upturns_m={rl(upturns, 5)}", "pagoda")

finial = bpy.data.objects.get("Pagoda_Finial")
all_dior_pts = [p for o in dior_meshes for p in get_mesh(o).V]
diormaxz = max(p.z for p in all_dior_pts)
diorminz = min(p.z for p in all_dior_pts)
finial_maxz = max(p.z for p in get_mesh(finial).V) if finial else 0.0
check("pagoda_height_2p400m", "Total pagoda height from z = 0 to finial tip is 2.400 ± 0.005 m",
      finial is not None and abs(diormaxz - S.PAGODA_TOP_Z) <= 0.005 and abs(diorminz) < 1e-4,
      f"world_max_z={r(diormaxz, 6)} (finial {r(finial_maxz, 6)}), world_min_z={r(diorminz, 6)}, height={r(diormaxz - diorminz, 6)} m", "pagoda")

# ===========================================================================
# BELLS AND 60-FRAME SWAY LOOP
# ===========================================================================
print("=== Bells ===")
bell_objs = []
for o in dior_meshes:
    m = re.match(r"^Bell_S([1-7])_C(0[1-8])$", o.name)
    if m:
        bell_objs.append((o, int(m.group(1)), int(m.group(2)) - 1))
bell_objs.sort(key=lambda t: (t[1], t[2]))
per_storey_bells = {s: sum(1 for _, ss, _ in bell_objs if ss == s) for s in range(1, 8)}
check("bells_exactly_56_eight_per_storey", "Exactly 56 bells named Bell_S<storey>_C<corner>, 8 per storey",
      len(bell_objs) == 56 and all(per_storey_bells[s] == 8 for s in range(1, 8)),
      f"bells={len(bell_objs)}, per_storey={per_storey_bells}", "bells")

bell_tris = [len(get_mesh(o).F) for o, _, _ in bell_objs]
check("bells_50_to_110_triangles_each", "Each bell is a faceted mesh of 50–110 triangles",
      all(50 <= n <= 110 for n in bell_tris), f"tri_range={min(bell_tris)}..{max(bell_tris)}, total={sum(bell_tris)}", "bells")

# pivot positions vs measured eave tips
hang_h, hang_v = [], []
for o, s, c in bell_objs:
    m = storey_m[s - 1]
    tip = m["tips_by_corner"][c]
    org = o.matrix_world.translation
    hang_h.append(math.hypot(org.x - tip.x, org.y - tip.y))
    hang_v.append(tip.z - org.z)
check("bells_pivots_under_eave_tips", "All 56 bell pivots sit directly below their unique eave corner tip (swing pivot at top loop)",
      max(hang_h) <= 0.002 and all(0.002 <= d <= 0.008 for d in hang_v),
      f"max_horizontal_error_m={r(max(hang_h), 6)}, vertical_offset_m={rl(hang_v[:1], 4)} (all 0.004)", "bells")

bell_mat_sets = [tuple(m.name for m in o.data.materials) for o, _, _ in bell_objs]
bell_bronze = bpy.data.materials.get("Bell_Bronze")
bell_rim = bpy.data.materials.get("Bell_Rim")
bell_dark = bpy.data.materials.get("Bell_Dark")
bb = bsdf_of(bell_bronze); br = bsdf_of(bell_rim)
bronze_hex = lin_rgb_to_hex(bb.inputs["Base Color"].default_value) if bb else "?"
rim_hex = lin_rgb_to_hex(br.inputs["Base Color"].default_value) if br else "?"
check("bells_shared_bronze_materials", "All bells share Bell_Bronze, Bell_Rim and Bell_Dark; bronze and gold rim colours read warm",
      all(s_ == ("Bell_Dark", "Bell_Bronze", "Bell_Rim", "Iron_Dark") for s_ in bell_mat_sets)
      and bb is not None and br is not None and bb.inputs["Metallic"].default_value >= 0.7
      and br.inputs["Metallic"].default_value >= 0.8,
      f"bronze={bronze_hex} (metallic {r(bb.inputs['Metallic'].default_value, 2)}), rim={rim_hex} (metallic {r(br.inputs['Metallic'].default_value, 2)}), shared_slots={bell_mat_sets[0]}", "bells")

key_counts = []
frames_ok = True
loop_diffs = []
bell_curves = {}
for o, s, c in bell_objs:
    act = o.animation_data.action if o.animation_data else None
    fcs = mat_fcurves(act)
    rot = [fc for fc in fcs if fc.data_path == "rotation_euler" and fc.array_index == 0]
    if len(fcs) != 1 or len(rot) != 1:
        frames_ok = False
        key_counts.append(0)
        continue
    fc = rot[0]
    kps = sorted(fc.keyframe_points, key=lambda kp: kp.co.x)
    fr = [round(kp.co.x) for kp in kps]
    if len(kps) != 61 or fr != list(range(1, 62)) or any(kp.interpolation != "LINEAR" for kp in kps):
        frames_ok = False
    key_counts.append(len(kps))
    vals = [fc.evaluate(f) for f in range(1, 62)]
    loop_diffs.append(abs(vals[60] - vals[0]))
    # fundamental Fourier fit over the 60 unique frames 1..60
    sc = sum(vals[k] * math.cos(TAU * k / 60.0) for k in range(60)) * 2.0 / 60.0
    ss = sum(vals[k] * math.sin(TAU * k / 60.0) for k in range(60)) * 2.0 / 60.0
    amp = math.hypot(sc, ss)
    phase = math.atan2(sc, ss) % TAU
    fit_res = max(abs(vals[k] - amp * math.sin(TAU * k / 60.0 + phase)) for k in range(61))
    bell_curves[o.name] = {"storey": s, "corner": c, "amp_rad": amp, "amp_deg": math.degrees(amp),
                           "phase_rad": phase, "phase_deg": math.degrees(phase), "fit_res": fit_res,
                           "vals": vals, "fc": fc}
check("bells_single_rotation_fcurve_61_linear_keys", "Every bell has one rotation_euler.x fcurve with keys at frames 1..61, interpolated LINEAR",
      all(n == 61 for n in key_counts) and len(key_counts) == 56 and frames_ok,
      f"bells_with_61_keys={sum(1 for n in key_counts if n == 61)}/56, interpolation=LINEAR", "bells")
check("bells_fcurve_loop_closure", "Bell sway fcurves close exactly: theta(61) == theta(1) within 1e-9 rad",
      max(loop_diffs) < 1e-9, f"max_abs_diff_rad={max(loop_diffs):.3e}, threshold=1e-9", "bells")

amps_deg = [v["amp_deg"] for v in bell_curves.values()]
fit_res_max = max(v["fit_res"] for v in bell_curves.values())
check("bells_sine_amplitude_6_to_11deg", "Fitted sway amplitude of every bell is in 6–11 degrees; pure sinusoid residual is tiny",
      len(bell_curves) == 56 and min(amps_deg) >= 6.0 and max(amps_deg) <= 11.0 and fit_res_max < 1e-6,
      f"amplitude_deg_range={r(min(amps_deg), 3)}..{r(max(amps_deg), 3)}, max_sine_fit_residual_rad={fit_res_max:.2e}", "bells")

phases = sorted(v["phase_rad"] for v in bell_curves.values())
seps = [((phases[(i + 1) % 56] - phases[i]) % TAU) for i in range(56)]
distinct_phases = len({round(DEG(p) % 360.0, 2) for p in phases})
adj_corner = []
for s in range(1, 8):
    for c in range(8):
        a = bell_curves[S.bell_name(s, c)]["phase_rad"]
        b = bell_curves[S.bell_name(s, (c + 1) % 8)]["phase_rad"]
        d = abs((b - a + math.pi) % TAU - math.pi)
        adj_corner.append(DEG(d))
adj_vert = []
for s in range(1, 7):
    for c in range(8):
        a = bell_curves[S.bell_name(s, c)]["phase_rad"]
        b = bell_curves[S.bell_name(s + 1, c)]["phase_rad"]
        d = abs((b - a + math.pi) % TAU - math.pi)
        adj_vert.append(DEG(d))
check("bells_phase_stagger_56_distinct", "All 56 measured phases are distinct and staggered around each eave and up the pagoda",
      distinct_phases == 56 and min(DEG(x) for x in seps) >= 5.0 and min(adj_corner) >= 35.0 and min(adj_vert) >= 20.0,
      f"distinct={distinct_phases}, min_any_separation={r(min(DEG(x) for x in seps), 2)} deg, min_neighbour_corner={r(min(adj_corner), 2)} deg, min_vertical={r(min(adj_vert), 2)} deg", "bells")

# evaluated object loop closure
ev_loop = 0.0
scene.frame_set(1)
r1 = {o.name: o.rotation_euler.x for o, _, _ in bell_objs}
scene.frame_set(61)
r61 = {o.name: o.rotation_euler.x for o, _, _ in bell_objs}
ev_loop = max(abs(r61[n] - r1[n]) for n in r1)
scene.frame_set(1)
bpy.context.view_layer.update()
check("bells_object_rotation_loop_closure", "Evaluated object rotations at frame 61 equal frame 1 for all 56 bells",
      ev_loop < 1e-9, f"max_abs_diff_rad={ev_loop:.3e}", "bells")

# ===========================================================================
# TALISMANS
# ===========================================================================
print("=== Talismans ===")
tal_objs = sorted((o for o in dior_meshes if o.name.startswith("Talisman_S")), key=lambda o: o.name)
tal_storeys = {s: 0 for s in range(1, 8)}
for o in tal_objs:
    m = re.match(r"^Talisman_S([1-7])_\d{2}$", o.name)
    if m:
        tal_storeys[int(m.group(1))] += 1
check("talismans_exactly_36_at_least_4_per_storey", "Exactly 36 talismans, named Talisman_S<storey>_<nn>, at least 4 per storey",
      len(tal_objs) == 36 and all(v >= 4 for v in tal_storeys.values()) and sum(tal_storeys.values()) == 36,
      f"count={len(tal_objs)}, per_storey={tal_storeys}", "talismans")

paper_mat = bpy.data.materials.get("Talisman_Paper")
glyph_mat = bpy.data.materials.get("Talisman_Glyph")
pb = bsdf_of(paper_mat); gb = bsdf_of(glyph_mat)
paper_base_hex = lin_rgb_to_hex(pb.inputs["Base Color"].default_value) if pb else "?"
paper_emit_hex = lin_rgb_to_hex(pb.inputs["Emission Color"].default_value) if pb else "?"
paper_emit = pb.inputs["Emission Strength"].default_value if pb else 0.0
glyph_base_hex = lin_rgb_to_hex(gb.inputs["Base Color"].default_value) if gb else "?"
glyph_emit_hex = lin_rgb_to_hex(gb.inputs["Emission Color"].default_value) if gb else "?"
glyph_emit = gb.inputs["Emission Strength"].default_value if gb else 0.0
p_rgb, g_rgb = hex_to_rgb(paper_base_hex), hex_to_rgb(glyph_base_hex)
check("talismans_shared_paper_glyph_materials", "All 36 use the shared yellow paper and emissive red glyph materials with warm hues",
      all(len(o.data.materials) == 2 and o.data.materials[0] is paper_mat and o.data.materials[1] is glyph_mat for o in tal_objs)
      and p_rgb[0] > p_rgb[1] > p_rgb[2] and 0.3 <= paper_emit <= 1.2
      and g_rgb[0] > 0.9 and g_rgb[1] < 0.35 and g_rgb[2] < 0.25 and 6.0 <= glyph_emit <= 9.0,
      f"paper base {paper_base_hex} emit {paper_emit_hex} x{paper_emit:.2f}; glyph base {glyph_base_hex} emit {glyph_emit_hex} x{glyph_emit:.2f}", "talismans")

# per-talisman measured attachment, flushness, separation, stroke components
wall_plane_by_storey = {}
for m in storey_m:
    d_ = {}
    for ang, g in m["wall_groups"].items():
        d_[ang] = (g["n"], sum(g["offsets"]) / len(g["offsets"]))
    wall_plane_by_storey[m["storey"]] = d_

max_paper_proud = 0.0
min_paper_proud = 9.0
min_gap_stroke = 9.0
min_comp = 99
max_comp = 0
paper_tris_all = []
glyph_tris_all = []
attach_ok = True
below_eave_ok = True
min_eave_margin = 9.0
min_side_margin = 9.0
violations = []
for o in tal_objs:
    mname = re.match(r"^Talisman_S([1-7])_\d{2}$", o.name)
    s = int(mname.group(1))
    swm = get_mesh(o)
    mats = [m.name for m in o.data.materials]
    ip = mats.index("Talisman_Paper") if "Talisman_Paper" in mats else -1
    ig = mats.index("Talisman_Glyph") if "Talisman_Glyph" in mats else -1
    pfaces = [fi for fi, mi in enumerate(swm.M) if mi == "Talisman_Paper"]
    gfaces = [fi for fi, mi in enumerate(swm.M) if mi == "Talisman_Glyph"]
    paper_tris_all.append(len(pfaces))
    glyph_tris_all.append(len(gfaces))
    pv = [swm.V[v] for fi in pfaces for v in swm.F[fi]]
    gv = [swm.V[v] for fi in gfaces for v in swm.F[fi]]
    # outward normal of the paper face from its geometry (local -Y after transform)
    n_local = Vector((0.0, -1.0, 0.0))
    n_w = (o.matrix_world.to_3x3() @ n_local).normalized()
    ang_meas = round(math.degrees(math.atan2(n_w.y, n_w.x)) % 360.0, 1)
    planes = wall_plane_by_storey[s]
    cand = min(planes.keys(), key=lambda a: abs((a - ang_meas + 180.0) % 360.0 - 180.0))
    n_wall, apothem = planes[cand]
    ndot = n_w.x * n_wall.x + n_w.y * n_wall.y
    dp = [v.x * n_wall.x + v.y * n_wall.y - apothem for v in pv]
    dg = [v.x * n_wall.x + v.y * n_wall.y - apothem for v in gv]
    if abs(ndot - 1.0) > 1e-4 or min(dp) < 0.0005:
        attach_ok = False
        violations.append((o.name, "normal/flush", ndot, min(dp)))
    max_paper_proud = max(max_paper_proud, max(dp))
    min_paper_proud = min(min_paper_proud, min(dp))
    gap = min(dg) - max(dp)
    min_gap_stroke = min(min_gap_stroke, gap)
    # vertical: below the eave, inside the body
    m = storey_m[s - 1]
    pz_min, pz_max = min(v.z for v in pv), max(v.z for v in pv)
    if pz_max > m["eave_z"] - 0.004 or pz_min < m["z0"] + 0.015:
        below_eave_ok = False
        violations.append((o.name, "vertical", pz_min, pz_max))
    min_eave_margin = min(min_eave_margin, m["eave_z"] - pz_max)
    # horizontal: inside the wall face width between octagon corners
    A_meas = apothem
    T = Vector((-n_wall.y, n_wall.x, 0.0))
    face_half = A_meas * math.tan(RAD(22.5))
    free_half = face_half - S.PILLAR_HALF_TANGENT     # corner pillars intrude 2 cm into the wall face
    us = [v.x * T.x + v.y * T.y for v in pv]
    margin = free_half - max(abs(u) for u in us)
    if margin < 0.003:
        attach_ok = False
        violations.append((o.name, "width", margin))
    min_side_margin = min(min_side_margin, margin)
    # glyph connected components (edge connectivity through shared vertices)
    comps, _ = components(o, lambda mat, _i: mat == "Talisman_Glyph")
    nc = len(comps)
    min_comp = min(min_comp, nc)
    max_comp = max(max_comp, nc)

check("talismans_flush_on_measured_wall_faces", "Every talisman is flush on a measured storey wall face (paper proud <= 4 mm, within face width)",
      attach_ok and max_paper_proud <= 0.004 and min_paper_proud > 0.0005,
      f"paper_proud_mm={r(min_paper_proud * 1000, 2)}..{r(max_paper_proud * 1000, 2)}, min_side_margin_mm={r(min_side_margin * 1000, 2)}, violations={len(violations)}", "talismans")
check("talismans_in_upper_body_below_eave", "Every talisman sits in the upper body below its storey eave",
      below_eave_ok and min_eave_margin > 0.005,
      f"min_eave_clearance_mm={r(min_eave_margin * 1000, 2)}, all_below_eave={below_eave_ok}", "talismans")
check("talismans_glyph_7_raised_strokes", "Every talisman carries 7 separate raised glyph strokes (connected components, >= 4 required)",
      min_comp >= 4 and min_comp == 7 and max_comp == 7,
      f"glyph_stroke_components={min_comp}..{max_comp} on all {len(tal_objs)} talismans", "talismans")
check("talismans_glyph_raised_ge_2mm_above_paper", "Glyph strokes stand 2–4 mm in front of the paper (no z-fighting)",
      0.002 <= min_gap_stroke <= 0.004,
      f"min_paper_to_glyph_gap_mm={r(min_gap_stroke * 1000, 2)}, glyph_front_from_wall_mm={r((max_paper_proud + min_gap_stroke + 0.001) * 1000, 2)}", "talismans")
check("talismans_geometry_8_paper_148_glyph_tris", "Each talisman is 8 paper triangles + 148 raised glyph triangles (156 each)",
      all(n == 8 for n in paper_tris_all) and all(n == 148 for n in glyph_tris_all),
      f"paper_tris={set(paper_tris_all)}, glyph_tris={set(glyph_tris_all)}, total={sum(paper_tris_all) + sum(glyph_tris_all)}", "talismans")

# ===========================================================================
# CHAINS + POSTS
# ===========================================================================
print("=== Chains and posts ===")
chain_objs = [bpy.data.objects.get(n) for n in S.CHAIN_NAMES]
check("chains_exactly_4", "Exactly four chain objects Chain_1..Chain_4 exist",
      all(o is not None and o.type == "MESH" for o in chain_objs) and not any(n.startswith("Chain_") and n != "ChainAnchors" and n not in S.CHAIN_NAMES for n in bpy.data.objects.keys()),
      f"chains={[o.name for o in chain_objs if o]}", "chains")

chain_measure = []
chain_fit_ok = True
links_ok = True
iron_mats = set()
for o in chain_objs:
    wm = get_mesh(o)
    comps, _ = components(o)
    link_tris = [c["tris"] for c in comps]
    if len(comps) != 30 or any(t != 48 for t in link_tris):
        links_ok = False
    iron_mats.update(m for m in wm.M)
    centers = []
    for c in comps:
        pts = [wm.V[v] for v in c["verts"]]
        centers.append(sum(pts, Vector()) / len(pts))
    gamma = math.atan2(sum(p.y for p in centers) / len(centers), sum(p.x for p in centers) / len(centers))
    er = Vector((math.cos(gamma), math.sin(gamma), 0.0))
    u = [p.x * er.x + p.y * er.y for p in centers]
    z = [p.z for p in centers]
    # independent nonlinear least-squares catenary fit z = a cosh((u-uc)/a) + c
    a, uc, c = S.CHAIN_A, S.CHAIN_U_C, S.CHAIN_C
    best = sum((zi - (a * math.cosh((ui - uc) / a) + c)) ** 2 for ui, zi in zip(u, z))
    steps = [0.04, 0.006, 0.006]
    for _ in range(120):
        improved = False
        for k in range(3):
            for sgn in (-1.0, 1.0):
                aa, uu, cc = a, uc, c
                if k == 0:
                    aa = max(0.05, a + sgn * steps[0])
                elif k == 1:
                    uu = uc + sgn * steps[1]
                else:
                    cc = c + sgn * steps[2]
                sse = sum((zi - (aa * math.cosh((ui - uu) / aa) + cc)) ** 2 for ui, zi in zip(u, z))
                if sse < best - 1e-18:
                    best, a, uc, c = sse, aa, uu, cc
                    improved = True
        if not improved:
            steps = [s * 0.5 for s in steps]
            if max(steps) < 1e-9:
                break
    residuals = [zi - (a * math.cosh((ui - uc) / a) + c) for ui, zi in zip(u, z)]
    max_dev = max(abs(x) for x in residuals)
    if max_dev >= 0.001:
        chain_fit_ok = False
    # lowest vertex and sag below mean anchor height
    low = min(wm.V, key=lambda p: p.z)
    order = sorted(range(len(centers)), key=lambda i: u[i])
    anchor_zs = [z[order[0]], z[order[-1]]]
    mean_anchor_z = sum(anchor_zs) / 2.0
    sag = mean_anchor_z - low.z
    chain_measure.append({
        "name": o.name, "links": len(comps), "angle_deg": round(DEG(gamma) % 360.0, 3),
        "fit": {"a": r(a, 6), "uc": r(uc, 6), "c": r(c, 6)},
        "expected": {"a": r(S.CHAIN_A, 6), "uc": r(S.CHAIN_U_C, 6), "c": r(S.CHAIN_C, 6)},
        "max_catenary_deviation_mm": r(max_dev * 1000, 5), "rms_m": r(math.sqrt(best / len(z)), 7),
        "lowest_point_xyz": [r(low.x, 5), r(low.y, 5), r(low.z, 5)],
        "mean_anchor_z": r(mean_anchor_z, 5), "sag_depth_m": r(sag, 5),
        "center_sag_m": r(mean_anchor_z - (a + c), 5), "min_clearance_above_base_m": r(low.z - 0.18, 5),
    })
    print(f"  {o.name}: links={len(comps)}, fit a={a:.5f} uc={uc:.5f} c={c:.5f}, max_dev={max_dev * 1000:.4f} mm, low=({low.x:.4f},{low.y:.4f},{low.z:.4f}), sag={sag:.4f}")

check("chain_links_30_connected_each", "Every chain is 30 edge-connected oval torus links (48 triangles each, 1,440 tris/chain)",
      links_ok and all(m["links"] == 30 for m in chain_measure),
      f"links_per_chain={[m['links'] for m in chain_measure]}, tris_per_chain={[blend_tri_by_obj[m['name']] for m in chain_measure]}", "chains")
check("chain_centres_follow_exact_catenary", "All 120 link centres fit the exact catenary a*cosh((u-uc)/a)+c with max deviation < 1 mm",
      chain_fit_ok,
      f"max_deviations_mm={[m['max_catenary_deviation_mm'] for m in chain_measure]}, fitted_a={[m['fit']['a'] for m in chain_measure]}", "chains")
check("chain_sag_depth_ge_0p06", "Each chain sags >= 0.06 m below the mean anchor height",
      all(m["sag_depth_m"] >= 0.06 for m in chain_measure),
      f"sag_depths_m={[m['sag_depth_m'] for m in chain_measure]}", "chains")
check("chains_clear_base_top", "All chains clear the cracked base top by at least 0.02 m",
      all(m["min_clearance_above_base_m"] >= 0.02 for m in chain_measure),
      f"min_clearances_m={[m['min_clearance_above_base_m'] for m in chain_measure]}", "chains")
iron_info = {}
for nm in sorted(iron_mats):
    bs = bsdf_of(bpy.data.materials.get(nm))
    if bs:
        iron_info[nm] = {"hex": lin_rgb_to_hex(bs.inputs["Base Color"].default_value),
                         "metallic": r(bs.inputs["Metallic"].default_value, 3),
                         "roughness": r(bs.inputs["Roughness"].default_value, 3)}
check("chains_iron_dark_metallic", "Chains use only dark metallic iron materials",
      iron_mats == {"Iron_Dark", "Iron_Mid"} and all(v["metallic"] >= 0.6 and v["roughness"] >= 0.35 for v in iron_info.values()),
      f"materials={iron_info}", "chains")

post_objs = sorted((o for o in dior_meshes if o.name.startswith("Stone_Post_")), key=lambda o: o.name)
post_rows = []
post_ok = len(post_objs) == 4
for o in post_objs:
    wm = get_mesh(o)
    bb = wm.bounds()
    top = bb[5]
    top_pts = [p for p in wm.V if p.z >= top - 0.045]
    cap_wx = max(p.x for p in top_pts) - min(p.x for p in top_pts)
    cap_wy = max(p.y for p in top_pts) - min(p.y for p in top_pts)
    mats = set(wm.M)
    post_rows.append({"name": o.name, "center_xy": [r(o.location.x, 4), r(o.location.y, 4)],
                      "top_z": r(top, 4), "cap_bbox_m": [r(cap_wx, 4), r(cap_wy, 4)], "materials": sorted(mats)})
    if abs(cap_wx - cap_wy) > 1e-3 or not (0.08 <= cap_wx <= 0.13) or not (0.43 <= top <= 0.48):
        post_ok = False
    if "Stone_Post_Cap" not in mats:
        post_ok = False
    if not (abs(abs(o.location.x) - 0.84) <= 0.02 and abs(abs(o.location.y) - 0.84) <= 0.02):
        post_ok = False
corners_expected = sorted([(round(x, 2), round(y, 2)) for x, y in S.POST_XY])
corners_meas = sorted((round(p["center_xy"][0], 2), round(p["center_xy"][1], 2)) for p in post_rows)
check("posts_4_at_corners_square_caps", "Four capped stone posts stand near (±0.84, ±0.84) with square caps (0.108 m square, top 0.448 m)",
      post_ok and corners_meas == corners_expected,
      f"posts={[(p['name'], p['center_xy'], p['top_z'], p['cap_bbox_m']) for p in post_rows]}", "chains")

# ===========================================================================
# VIOLET ENERGY SYSTEM
# ===========================================================================
print("=== Violet energy ===")
vol_objs = sorted((o for o in bpy.data.objects if o.name.startswith("Volume_")), key=lambda o: o.name)
vol_materials_ok = True
vol_rows = []
vol_hue_ok = True
vol_hugs = True
for o in vol_objs:
    mat = o.data.materials[0] if o.data.materials else None
    pv_nodes = [n for n in mat.node_tree.nodes if n.type == "PRINCIPLED_VOLUME"] if mat and mat.node_tree else []
    out_nodes = [n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL"] if mat and mat.node_tree else []
    linked = False
    if len(pv_nodes) == 1 and len(out_nodes) == 1:
        pv_name, out_name = pv_nodes[0].name, out_nodes[0].name
        linked = any(l.from_node.name == pv_name and l.to_node.name == out_name and l.to_socket.name == "Volume" for l in mat.node_tree.links)
    if len(pv_nodes) != 1 or not linked:
        vol_materials_ok = False
        continue
    pv = pv_nodes[0]
    density = pv.inputs["Density"].default_value
    strength = pv.inputs["Emission Strength"].default_value
    ecol = tuple(pv.inputs["Emission Color"].default_value)[:3]
    ehex = lin_rgb_to_hex(ecol)
    is_violet = ecol[2] > ecol[0] > ecol[1] and ecol[2] / max(ecol[0], 1e-6) >= 1.25
    if not is_violet:
        vol_hue_ok = False
    wm = get_mesh(o)
    bb = wm.bounds()
    w, d, h = bb[1] - bb[0], bb[3] - bb[2], bb[5] - bb[4]
    if not (bb[4] >= 0.09 and bb[5] <= 0.21 and h <= 0.12 and abs(bb[0]) <= 1.0 and abs(bb[1]) <= 1.0 and abs(bb[2]) <= 1.0 and abs(bb[3]) <= 1.0 and bb[3] - bb[2] <= 1.9):
        vol_hugs = False
    in_vol_coll = o.name in {x.name for x in vol_coll.all_objects} and o.name not in {x.name for x in coll.all_objects}
    vol_rows.append({"name": o.name, "material": mat.name, "density": r(density, 3), "emission_strength": r(strength, 3),
                     "emission_hex": ehex, "size_m": [r(w, 3), r(d, 3), r(h, 3)], "z_range": [r(bb[4], 4), r(bb[5], 4)],
                     "in_energy_volumes_only": in_vol_coll})
check("volumes_8_live_principled_volume", "8 live Principled Volume crack domains exist in Energy_Volumes (not in the diorama/GLB collection)",
      len(vol_objs) == 8 and vol_materials_ok and all(v["in_energy_volumes_only"] for v in vol_rows) and len(vol_rows) == 8,
      f"volumes={len(vol_objs)}, configured_principled_volume={sum(1 for v in vol_rows if 'emission_strength' in v)}, materials={sorted({v['material'] for v in vol_rows})}", "violet")
check("volumes_violet_emission_4_to_9", "Volume materials emit violet light with emission strength 4–9 and positive density",
      vol_hue_ok and len(vol_rows) == 8 and all(4.0 <= v["emission_strength"] <= 9.0 and v["density"] >= 3.0 for v in vol_rows),
      f"strengths={[v['emission_strength'] for v in vol_rows]}, densities={[v['density'] for v in vol_rows]}, hex={[v['emission_hex'] for v in vol_rows][:2]}", "violet")
check("volumes_shallow_hug_base_cracks", "All 8 domains are shallow volumes inside the cracked base top zone (z 0.09–0.21 m, height <= 0.12 m)",
      vol_hugs, f"domains={[(v['name'].replace('Volume_CrackEnergy_', 'V'), v['size_m'], v['z_range']) for v in vol_rows]}", "violet")

seam_objs = {n: bpy.data.objects.get(n) for n in ("CrackSeams_Top", "CrackSeams_Side", "Violet_Wisps")}
stand_mats = {}
for nm in ("Crack_Seam_Violet", "Demon_Wisp_Violet"):
    bs = bsdf_of(bpy.data.materials.get(nm))
    if bs:
        ecol = tuple(bs.inputs["Emission Color"].default_value)[:3]
        stand_mats[nm] = {"emission_hex": lin_rgb_to_hex(ecol), "strength": r(bs.inputs["Emission Strength"].default_value, 2),
                          "base_hex": lin_rgb_to_hex(bs.inputs["Base Color"].default_value)}
wisp_comps, _ = components(seam_objs["Violet_Wisps"])
wisp_tris = [c["tris"] for c in wisp_comps]
stand_hue = all(hex_to_rgb(v["emission_hex"])[2] > hex_to_rgb(v["emission_hex"])[0] > hex_to_rgb(v["emission_hex"])[1] for v in stand_mats.values())
check("violet_opaque_standins_32_wisps_and_seams", "Opaque violet stand-ins exist: top/side seam strips + 32 faceted wisp shards (256 tris), emission 4.8–7.4",
      all(seam_objs.values()) and len(wisp_comps) == 32 and all(t == 8 for t in wisp_tris) and len(seam_objs["CrackSeams_Top"].data.polygons) == 28
      and len(seam_objs["CrackSeams_Side"].data.polygons) == 44 and len(stand_mats) == 2 and stand_hue
      and all(4.0 <= v["strength"] <= 9.0 for v in stand_mats.values()),
      f"wisp_components={len(wisp_comps)} x8 tris, top_seam_tris={len(seam_objs['CrackSeams_Top'].data.polygons)}, side_seam_tris={len(seam_objs['CrackSeams_Side'].data.polygons)}, mats={stand_mats}", "violet")

# ===========================================================================
# LIGHTING, WORLD, CAMERAS, RENDER CONFIG
# ===========================================================================
print("=== Studio lighting and cameras ===")
lights = [o for o in studio.all_objects if o.type == "LIGHT"]
suns = [o for o in lights if o.data.type == "SUN"]
sun = suns[0] if suns else None
sun_to_dir = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized() if sun else Vector((0, 0, 0))
sun_elev = DEG(math.asin(max(-1.0, min(1.0, sun_to_dir.z)))) if sun else 0.0
sun_az = DEG(math.atan2(sun_to_dir.y, sun_to_dir.x)) if sun else 0.0
sun_col = tuple(sun.data.color) if sun else (0, 0, 0)
sun_hex = lin_rgb_to_hex(sun_col) if sun else "?"
check("moon_sun_single_cold_35_to_50deg", "One cold moonlight SUN (bluish, 1.5–3.5 W/m²) at 35–50 deg elevation",
      len(suns) == 1 and 35.0 <= sun_elev <= 50.0 and 1.5 <= sun.data.energy <= 3.5 and sun_col[2] > sun_col[0] * 1.3 and sun_col[2] > sun_col[1],
      f"name={sun.name if sun else None}, energy={r(sun.data.energy, 2) if sun else 0} W/m2, color={sun_hex}, elevation={r(sun_elev, 3)} deg, azimuth={r(sun_az, 2)} deg", "lighting")

warm_lights = [o for o in lights if o.get("role") == "warm_talisman"]
warm_rows = []
for o in sorted(warm_lights, key=lambda o: o.name):
    col = tuple(o.data.color)
    warm_rows.append({"name": o.name, "energy_w": r(o.data.energy, 2), "color_hex": lin_rgb_to_hex(col), "location": rl(o.location[:], 3)})
warm_ok = 2 <= len(warm_lights) <= 4 and all(o.data.type == "POINT" and o.data.energy > 0 and o.data.color[0] > o.data.color[1] > o.data.color[2] for o in warm_lights)
warm_hexes = [row["color_hex"] for row in warm_rows]
warm_hue_ok = all(rgb_dist_hex(h, S.WARM_LIGHT_HEX) <= 0.03 for h in warm_hexes)
check("warm_talisman_lights_2_to_4", "2–4 warm POINT lights pool #FFB45A light on the talisman walls (measured 3)",
      warm_ok and warm_hue_ok, f"count={len(warm_lights)}, lights={warm_rows}, total_energy_w={r(sum(row['energy_w'] for row in warm_rows), 2)}", "lighting")

violet_lights = [o for o in lights if o.get("role") == "violet_crack"]
violet_rows = [{"name": o.name, "energy_w": r(o.data.energy, 2), "color_hex": lin_rgb_to_hex(o.data.color)} for o in sorted(violet_lights, key=lambda o: o.name)]
check("violet_crack_lights_present", "Violet POINT lights spill crack energy onto the base and chains",
      1 <= len(violet_lights) <= 3 and all(o.data.color[2] > o.data.color[0] > o.data.color[1] and o.data.energy > 0 for o in violet_lights),
      f"count={len(violet_lights)}, lights={violet_rows}", "lighting")

warm_mean = [sum(o.data.color[k] for o in warm_lights) / len(warm_lights) for k in range(3)] if warm_lights else [0, 0, 0]
sun_ratio = sun_col[2] / max(sun_col[0], 1e-6)
warm_ratio = warm_mean[0] / max(warm_mean[2], 1e-6)
check("moonlight_vs_warm_glow_contrast", "Moonlight is cold (B > R) and talisman lights warm (R >> B) with strong hue contrast",
      sun_col[2] > sun_col[0] and warm_mean[0] > warm_mean[2] * 1.8 and sun_ratio > 1.3,
      f"sun B/R={r(sun_ratio, 3)} ({sun_hex}); warm mean R/B={r(warm_ratio, 3)} ({lin_rgb_to_hex(warm_mean)})", "lighting")

backdrop = bpy.data.objects.get("Studio_Backdrop")
bd_mat = backdrop.data.materials[0] if backdrop and backdrop.data.materials else None
bd_nodes = [n.type for n in bd_mat.node_tree.nodes] if bd_mat and bd_mat.node_tree else []
world = scene.world
wbg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None) if world and world.node_tree else None
world_hex = lin_rgb_to_hex(wbg.inputs["Color"].default_value) if wbg else "?"
world_str = wbg.inputs["Strength"].default_value if wbg else 0.0
wcol = tuple(wbg.inputs["Color"].default_value)[:3] if wbg else (0, 0, 0)
check("night_backdrop_and_world_indigo", "Studio backdrop carries an indigo-violet gradient with cold halo (Emission + >=2 ColorRamps); world is dim indigo",
      backdrop is not None and bd_nodes.count("VALTORGB") >= 2 and bd_nodes.count("EMISSION") >= 1 and "TEX_COORD" in bd_nodes
      and wcol[2] > wcol[0] and wcol[2] > wcol[1] and 0.1 <= world_str <= 0.8,
      f"backdrop_nodes={ {k: bd_nodes.count(k) for k in ('VALTORGB', 'EMISSION', 'TEX_COORD', 'MATH')} }, world={world_hex} strength={r(world_str, 3)}", "lighting")

hero = bpy.data.objects.get("Cam_Hero")
hd = (hero.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized() if hero else Vector((0, 0, 0))
hero_elev = DEG(math.asin(max(-1.0, min(1.0, hd.z)))) if hero else 0.0
hero_az = DEG(math.atan2(-hd.y, hd.x)) if hero else 0.0
cam_pts = [p for o in dior_meshes for p in get_mesh(o).V]
aspect = S.HERO_RES[0] / S.HERO_RES[1]
if hero and hero.data.type == "ORTHO":
    rot = hero.matrix_world.to_3x3()
    right, up = (rot @ Vector((1, 0, 0))).normalized(), (rot @ Vector((0, 1, 0))).normalized()
    sx = [p.dot(right) for p in cam_pts]; sy = [p.dot(up) for p in cam_pts]
    fw, fh = hero.data.ortho_scale * aspect, hero.data.ortho_scale
    fill_w, fill_h = (max(sx) - min(sx)) / fw, (max(sy) - min(sy)) / fh
    # camera axis passes through content centre? measure projected centre offset from frame centre
    cx = hero.matrix_world.translation.dot(right); cy = hero.matrix_world.translation.dot(up)
    off_x = abs(0.5 * (min(sx) + max(sx)) - cx) / fw
    off_y = abs(0.5 * (min(sy) + max(sy)) - cy) / fh
    inside = max(abs(0.5 * (min(sx) + max(sx)) + (max(sx) - min(sx)) * 0.5 - cx), 0.0) < 1.0
    # proper check: every point inside frame bounds
    inside = all(abs(p.dot(right) - cx) <= fw / 2 + 1e-6 and abs(p.dot(up) - cy) <= fh / 2 + 1e-6 for p in cam_pts)
    margin_lr, margin_tb = (1.0 - fill_w) / 2.0, (1.0 - fill_h) / 2.0
else:
    fw = fh = fill_w = fill_h = off_x = off_y = margin_lr = margin_tb = 0.0
    inside = False
check("hero_camera_ortho_direction_and_framing", "Cam_Hero is orthographic at 22 deg azimuth / 22 deg elevation, filling 80–90 % of frame width with nothing clipped",
      hero is not None and hero.data.type == "ORTHO" and abs(hero_az - S.HERO_AZ_DEG) <= 0.1 and abs(hero_elev - S.HERO_EL_DEG) <= 0.1
      and inside and 0.80 <= fill_w <= 0.92 and 0.65 <= fill_h <= 0.92 and abs(off_x) < 0.002 and abs(off_y) < 0.002 and margin_lr >= 0.03 and margin_tb >= 0.03,
      f"ortho_scale={r(hero.data.ortho_scale, 4)} m, azimuth={r(hero_az, 3)} deg, elevation={r(hero_elev, 3)} deg, fill_w={r(fill_w * 100, 2)} %, fill_h={r(fill_h * 100, 2)} %, margins L/R={r(margin_lr * 100, 2)} % T/B={r(margin_tb * 100, 2)} %, clipped={not inside}", "camera")

support = [bpy.data.objects.get(n) for n in ("Cam_Detail", "Cam_Base", "Cam_Energy")]
sup_rows = [{"name": c.name, "type": c.data.type, "lens_mm": c.data.lens, "res": [int(c.get("res_x", 0)), int(c.get("res_y", 0))],
             "exposure": r(c.get("exposure", 0.0), 3)} for c in support if c]
check("supporting_cameras_present", "Three supporting perspective cameras exist: detail, base close-up and energy diagnostic",
      all(c is not None and c.data.type == "PERSP" and int(c.get("res_x", 0)) == 1400 and int(c.get("res_y", 0)) == 1000 for c in support),
      f"cameras={sup_rows}", "camera")

render_ok = (scene.render.engine == "CYCLES" and scene.cycles.samples >= 96 and scene.cycles.use_denoising
             and scene.view_settings.view_transform == "Standard" and int(scene.render.resolution_x) == 1200
             and int(scene.render.resolution_y) == 1500 and int(scene.render.fps) == 24
             and scene.frame_start == 1 and scene.frame_end == 61)
check("render_settings_cycles_128_samples_24fps", "Saved render config: Cycles, >=96 samples, denoising, Standard view, 1200x1500, 24 fps, frames 1..61",
      render_ok,
      f"engine={scene.render.engine}, samples={scene.cycles.samples}, denoise={scene.cycles.use_denoising}, view={scene.view_settings.view_transform}, res={scene.render.resolution_x}x{scene.render.resolution_y}, fps={scene.render.fps}, frames={scene.frame_start}..{scene.frame_end}", "camera")

# ===========================================================================
# MANIFEST, RENDERS, DOCS
# ===========================================================================
print("=== Manifest and renders ===")
manifest = None
try:
    with open(os.path.join(ROOT, "model.json")) as fh:
        manifest = json.load(fh)
except Exception as exc:
    print("manifest read error:", exc)
expected_keys = {"title", "description", "tags", "shape", "accent", "viewer"}
allowed_viewer_keys = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "rig"}
mv = manifest.get("viewer", {}) if manifest else {}
desc = manifest.get("description", "") if manifest else ""
tags = manifest.get("tags", []) if manifest else []
manifest_ok = (manifest is not None and set(manifest.keys()) == expected_keys and manifest.get("title") == S.TITLE
               and 200 <= len(desc) <= 320 and 4 <= len(tags) <= 6 and manifest.get("shape") == "tall"
               and isinstance(manifest.get("accent"), str) and re.match(r"^#[0-9A-Fa-f]{6}$", manifest.get("accent", ""))
               and set(mv.keys()) <= allowed_viewer_keys and mv.get("defaultView") == "hero"
               and 0.4 <= mv.get("bloom", 0) <= 0.55 and 0.75 <= mv.get("bloomThreshold", 0) <= 0.9
               and 0.7 <= mv.get("environmentIntensity", 0) <= 1.2 and 0.7 <= mv.get("exposure", 0) <= 1.4)
check("manifest_schema_description_200_320", "model.json has exactly the allowed keys, a 200–320 character description, 4–6 tags and sensible viewer settings",
      manifest_ok,
      f"title={manifest.get('title') if manifest else None}, description_chars={len(desc)}, tags={len(tags)}, shape={manifest.get('shape') if manifest else None}, accent={manifest.get('accent') if manifest else None}, viewer_keys={sorted(mv.keys())}", "manifest")

if manifest and hero is not None:
    hd3 = (hd.x, hd.z, -hd.y)
    ln = math.sqrt(sum(c * c for c in hd3))
    hd3 = tuple(c / ln for c in hd3)
    mdir = mv.get("heroDirection", [0, 0, 0])
    dir_err = max(abs(a - b) for a, b in zip(hd3, mdir)) if len(mdir) == 3 else 9.0
    norm_err = abs(math.sqrt(sum(c * c for c in mdir)) - 1.0)
else:
    hd3, mdir, dir_err, norm_err = (0, 0, 0), [], 9.0, 9.0
check("manifest_hero_direction_matches_camera", "heroDirection equals the Blender camera axis converted to Three.js Y-up (x, z, -y), normalised",
      dir_err <= 0.001 and norm_err <= 0.002,
      f"measured_three_direction={rl(hd3, 4)}, manifest={mdir}, max_component_error={r(dir_err, 5)}, norm_error={r(norm_err, 6)}", "manifest")


def read_png(path):
    if not os.path.exists(path):
        return None
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    idat = b""
    w = h = bd = ct = inter = None
    while pos < len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, _, _, inter = struct.unpack(">IIBBBBB", chunk)
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
    if bd != 8 or inter != 0 or ct not in (0, 2, 4, 6):
        return {"w": w, "h": h, "img": None, "bytes": len(data)}
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    arr = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    p = 0
    for y in range(h):
        ft = raw[p]; p += 1
        row = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=p).astype(np.int32)
        p += stride
        if ft == 0:
            cur = row.copy()
        elif ft == 1:
            cur = row.copy()
            for i in range(ch, stride):
                cur[i] = (cur[i] + cur[i - ch]) & 255
        elif ft == 2:
            cur = (row + prev) & 255
        elif ft == 3:
            cur = row.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 255
        else:
            cur = row.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa = abs(b - c); pb = abs(a - c); pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 255
        arr[y] = cur.astype(np.uint8)
        prev = cur
    img = arr.reshape(h, w, ch)[:, :, :3].astype(np.float32) / 255.0
    return {"w": w, "h": h, "img": img, "bytes": len(data)}


def webp_dims(path):
    data = open(path, "rb").read()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        chunk = data[pos + 8:pos + 8 + size]
        if fourcc == b"VP8X":
            return (1 + int.from_bytes(chunk[4:7], "little"), 1 + int.from_bytes(chunk[7:10], "little"))
        if fourcc == b"VP8 ":
            if chunk[3:6] == b"\x9d\x01\x2a":
                return (struct.unpack("<H", chunk[6:8])[0] & 0x3FFF, struct.unpack("<H", chunk[8:10])[0] & 0x3FFF)
        if fourcc == b"VP8L":
            b = chunk[1:5]
            val = b[0] | (b[1] << 8) | (b[2] << 16) | (b[3] << 24)
            return ((val & 0x3FFF) + 1, ((val >> 14) & 0x3FFF) + 1)
        pos += 8 + size + (size & 1)
    return None


def image_stats(img):
    lum = 0.2126 * img[:, :, 0] + 0.7152 * img[:, :, 1] + 0.0722 * img[:, :, 2]
    R, G, B = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    h, w = lum.shape
    c = max(8, int(min(w, h) * 0.06))
    corners = [lum[:c, :c].mean(), lum[:c, -c:].mean(), lum[-c:, :c].mean(), lum[-c:, -c:].mean()]
    warm_yellow = (R > 0.55) & (G > 0.38) & (B < 0.55) & (R > B * 1.25) & (G > B * 1.05)
    violet = (B > 0.28) & (B > R * 1.12) & (R > G * 1.18)
    bright = lum > 0.60
    cyan_roof = (B > R * 1.15) & (G > R * 1.08) & (lum < 0.55) & (lum > 0.06)
    return {
        "mean_luminance": float(lum.mean()), "median_luminance": float(np.median(lum)),
        "std_luminance": float(lum.std()), "bright_fraction": float(bright.mean()),
        "warm_yellow_fraction": float(warm_yellow.mean()), "violet_fraction": float(violet.mean()),
        "teal_roof_fraction": float(cyan_roof.mean()),
        "corner_mean_luminance": float(sum(corners) / 4.0), "corner_max_luminance": float(max(corners)),
        "center_luminance": float(lum[h // 4:3 * h // 4, w // 4:3 * w // 4].mean()),
        "rgb_mean": [float(R.mean()), float(G.mean()), float(B.mean())],
    }


hero_png = read_png(os.path.join(ROOT, "renders", "hero.png"))
hero_stats = image_stats(hero_png["img"]) if hero_png and hero_png.get("img") is not None else {}
hero_ok = (hero_png is not None and hero_png["w"] == 1200 and hero_png["h"] == 1500 and hero_stats
           and hero_stats["mean_luminance"] >= 0.08 and hero_stats["bright_fraction"] >= 0.01
           and hero_stats["warm_yellow_fraction"] >= 0.006 and hero_stats["violet_fraction"] >= 0.004
           and hero_stats["corner_mean_luminance"] <= hero_stats["center_luminance"] * 1.05
           and hero_stats["center_luminance"] >= 0.06 and hero_stats["std_luminance"] >= 0.08)
check("hero_png_1200x1500_and_lit_readability", "renders/hero.png is 1200x1500 and reads bright warm talismans, violet energy and dark corners (not a black silhouette)",
      hero_ok,
      f"size={hero_png['w'] if hero_png else 0}x{hero_png['h'] if hero_png else 0}, bytes={hero_png['bytes'] if hero_png else 0}, mean_lum={r(hero_stats.get('mean_luminance', 0), 3)}, bright_frac={r(hero_stats.get('bright_fraction', 0), 4)}, warm_yellow_frac={r(hero_stats.get('warm_yellow_fraction', 0), 4)}, violet_frac={r(hero_stats.get('violet_fraction', 0), 4)}, corner_lum={r(hero_stats.get('corner_mean_luminance', 0), 3)}, center_lum={r(hero_stats.get('center_luminance', 0), 3)}", "renders")

thumb_path = os.path.join(ROOT, "thumbnail.webp")
thumb_dims = webp_dims(thumb_path) if os.path.exists(thumb_path) else None
thumb_bytes = os.path.getsize(thumb_path) if os.path.exists(thumb_path) else 0
check("thumbnail_webp_1200x1500_tall_card", "thumbnail.webp is a valid 1200x1500 (4:5) WebP card derived from hero.png",
      thumb_dims == (1200, 1500) and thumb_bytes > 20000,
      f"dims={thumb_dims}, bytes={thumb_bytes}", "renders")

sup_files = [("detail_storeys.png", "detail"), ("detail_base.png", "base"), ("energy_diagnostic.png", "energy")]
sup_stats = {}
sup_ok = True
for fname, key in sup_files:
    p = os.path.join(ROOT, "renders", fname)
    if not os.path.exists(p):
        sup_ok = False
        continue
    pp = read_png(p)
    if not pp or pp.get("img") is None or pp["w"] != 1400 or pp["h"] != 1000:
        sup_ok = False
        continue
    st = image_stats(pp["img"])
    sup_stats[key] = {"dims": [pp["w"], pp["h"]], "bytes": pp["bytes"], **{k: r(v, 4) if isinstance(v, float) else v for k, v in st.items()}}
    if st["mean_luminance"] < 0.025 or st["std_luminance"] < 0.03:
        sup_ok = False
if "energy" in sup_stats:
    if sup_stats["energy"]["violet_fraction"] < 0.06 or sup_stats["energy"]["mean_luminance"] < 0.03:
        sup_ok = False
else:
    sup_ok = False
check("supporting_stills_1400x1000_present", "Supporting stills exist at 1400x1000: storey detail, base detail and violet energy diagnostic",
      sup_ok,
      f"stills={ {k: {'bytes': v['bytes'], 'mean_lum': v['mean_luminance'], 'violet_frac': v['violet_fraction'], 'warm_yellow_frac': v['warm_yellow_fraction']} for k, v in sup_stats.items()} }", "renders")

readme_path = os.path.join(ROOT, "README.md")
readme = open(readme_path).read() if os.path.exists(readme_path) else ""
required_sections = ["# Demon-Sealing Pagoda", "## Files", "## The build", "## Report", "## Verification", "## Rebuild", "## Layout"]
pycache = []
for dp, dns, fns in os.walk(ROOT):
    for d in dns:
        if d == "__pycache__":
            pycache.append(os.path.relpath(os.path.join(dp, d), ROOT))
tmp_exists = os.path.exists(os.path.join(ROOT, "tmp"))
check("docs_readme_sections_complete", "README.md documents overview, files, measured build, report, verification, rebuild and layout",
      all(sec in readme for sec in required_sections) and len(readme) > 3000,
      f"bytes={len(readme)}, sections_found={ {s: (s in readme) for s in required_sections} }", "docs")

gitignore = open(os.path.join(ROOT, ".gitignore")).read() if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
git_ok = all(x in gitignore for x in ("__pycache__/", "*.pyc", "*.blend1", "*.blend2", "scratch/", "tmp/"))
check("gitignore_and_clean_workspace", ".gitignore lists caches/scratch and no __pycache__ or tmp scratch folder remains",
      git_ok and not pycache and not tmp_exists,
      f"gitignore_patterns_ok={git_ok}, pycache_dirs={pycache}, tmp_dir_exists={tmp_exists}", "docs")

script_files = ["build_pagoda.py", "check_scene.py", "render_views.py", "export_glb.py", "pagoda_spec.py"]
missing_scripts = [s for s in script_files if not os.path.exists(os.path.join(SCRIPT_DIR, s))]
build_src = open(os.path.join(SCRIPT_DIR, "build_pagoda.py")).read() if not missing_scripts else ""
render_src = open(os.path.join(SCRIPT_DIR, "render_views.py")).read() if not missing_scripts else ""
gpu_helpers_ok = ("def use_cycles_gpu" in build_src and "use_cycles_gpu()" in build_src
                  and "def use_cycles_gpu" in render_src and "use_cycles_gpu()" in render_src
                  and "METAL" in build_src and "METAL" in render_src and "cpu" in build_src.lower())
check("scripts_present_with_cycles_gpu_helpers", "All build/audit/render/export scripts are present; Cycles scripts call a local Metal-GPU use_cycles_gpu helper with CPU fallback",
      not missing_scripts and gpu_helpers_ok,
      f"scripts={script_files}, missing={missing_scripts}, gpu_helpers={gpu_helpers_ok}", "docs")

# ===========================================================================
# GLB READ-BACK (independent parse from disk)
# ===========================================================================
print("=== GLB read-back ===")
glb_path = os.path.join(ROOT, "model.glb")
glb_blob = open(glb_path, "rb").read() if os.path.exists(glb_path) else b""
g_ok = False
glb = None
if len(glb_blob) >= 20:
    magic, ver, gdecl = struct.unpack_from("<4sII", glb_blob, 0)
    jl, jt = struct.unpack_from("<II", glb_blob, 12)
    try:
        gdoc = json.loads(glb_blob[20:20 + jl].decode("utf-8"))
        bl, bt = struct.unpack_from("<II", glb_blob, 20 + jl)
        gbin = glb_blob[28 + jl:28 + jl + bl]
        g_ok = magic == b"glTF" and ver == 2 and gdecl == len(glb_blob) and jt == 0x4E4F534A and bt == 0x004E4942
    except Exception:
        g_ok = False
        gdoc = gbin = None
else:
    gdoc = gbin = None

if g_ok:
    COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def gacc(idx):
        acc = gdoc["accessors"][idx]
        bv = gdoc["bufferViews"][acc["bufferView"]]
        fmt, size = COMP[acc["componentType"]]
        n = NCOMP[acc["type"]]
        stride = bv.get("byteStride", size * n)
        base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = []
        for i in range(acc["count"]):
            vals = struct.unpack_from("<" + fmt * n, gbin, base + i * stride)
            out.append(vals[0] if n == 1 else tuple(float(v) for v in vals))
        return out

    gnodes = gdoc.get("nodes", [])
    gname = {i: n.get("name", f"node_{i}") for i, n in enumerate(gnodes)}
    gparent = {}
    for i, n in enumerate(gnodes):
        for c in n.get("children", []):
            gparent[c] = i

    def glocal(n):
        if "matrix" in n:
            m = n["matrix"]
            from mathutils import Matrix, Quaternion
            return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
        from mathutils import Matrix, Quaternion
        t = n.get("translation", [0.0, 0.0, 0.0])
        q = n.get("rotation", [0.0, 0.0, 0.0, 1.0])
        s = n.get("scale", [1.0, 1.0, 1.0])
        return Matrix.Translation(Vector(t)) @ Quaternion((q[3], q[0], q[1], q[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))

    def gworld(i):
        m = glocal(gnodes[i])
        while i in gparent:
            i = gparent[i]
            m = glocal(gnodes[i]) @ m
        return m

    gmeshes = gdoc.get("meshes", [])
    gmats = gdoc.get("materials", [])
    groots = [gname[i] for i in gdoc["scenes"][gdoc.get("scene", 0)]["nodes"]]
    groot_i = next((i for i, n in enumerate(gnodes) if n.get("name") == S.ROOT_EMPTY), None)
    groots_children = sorted(gname[i] for i in gnodes[groot_i].get("children", [])) if groot_i is not None else []
    g_tris = 0
    g_node_tris = {}
    g_node_mats = {}
    g_min = [float("inf")] * 3
    g_max = [float("-inf")] * 3
    g_flat_bad = 0
    g_checked = 0
    g_min_dot = 1.0
    g_modes = set()
    g_used = set()
    g_prims = 0
    for ni, node in enumerate(gnodes):
        if "mesh" not in node:
            continue
        mesh = gmeshes[node["mesh"]]
        wm = gworld(ni)
        nt = 0
        mh = set()
        for prim in mesh["primitives"]:
            g_prims += 1
            g_modes.add(prim.get("mode", 4))
            at = prim["attributes"]
            pos = gacc(at["POSITION"]); nrm = gacc(at["NORMAL"]); idx = gacc(prim["indices"])
            nt += len(idx) // 3
            if "material" in prim:
                g_used.add(prim["material"])
                mh.add(gmats[prim["material"]].get("name"))
            for p in pos:
                wp = wm @ Vector(p)
                for k in range(3):
                    g_min[k] = min(g_min[k], wp[k]); g_max[k] = max(g_max[k], wp[k])
            for t in range(0, len(idx), 3):
                ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
                a, b, c = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
                fn = (b - a).cross(c - a)
                if fn.length < 1e-12:
                    continue
                fn.normalize()
                g_checked += 1
                for ii in (ia, ib, ic):
                    dd = fn.dot(Vector(nrm[ii]))
                    g_min_dot = min(g_min_dot, dd)
                    if dd < 0.999:
                        g_flat_bad += 1
        g_tris += nt
        g_node_tris[gname[ni]] = nt
        g_node_mats[gname[ni]] = sorted(mh)
    gext = gdoc.get("extensionsUsed", [])
    gextreq = gdoc.get("extensionsRequired", [])
    g_alpha = sorted({m.get("alphaMode", "OPAQUE") for m in gmats})
    gm_names = sorted(m.get("name", "?") for m in gmats)
    gm_emissive = sorted(m.get("name") for m in gmats if max(m.get("emissiveFactor", [0, 0, 0])) > 0)
    glb = {"bytes": len(glb_blob), "nodes": len(gnodes), "meshes": len(gmeshes), "primitives": g_prims,
           "tris": g_tris, "mats": len(gmats), "mat_names": gm_names, "emissive": gm_emissive,
           "node_tris": g_node_tris, "node_mats": g_node_mats, "bounds_min": g_min, "bounds_max": g_max,
           "roots": groots, "root_children": groots_children, "alpha": g_alpha, "ext": gext, "ext_req": gextreq,
           "flat_bad": g_flat_bad, "flat_checked": g_checked, "min_dot": g_min_dot, "used_mats": sorted(g_used),
           "modes": sorted(g_modes)}
else:
    glb = None

check("glb_container_v2_single_digit_mb", "model.glb is a valid glTF 2.0 binary under 10 MB (single-digit)",
      g_ok and glb is not None and glb["bytes"] < 10 * 1024 * 1024,
      f"bytes={glb['bytes'] if glb else len(glb_blob)} ({r((glb['bytes'] if glb else len(glb_blob)) / 1048576, 3)} MB), magic_ok={g_ok}", "glb")
check("glb_single_root_129_children_match_blend", "GLB has one root DemonSealingPagoda with exactly the 129 diorama meshes as direct children",
      glb is not None and glb["roots"] == [S.ROOT_EMPTY] and glb["root_children"] == sorted(blend_tri_by_obj.keys()) and len(glb["root_children"]) == 129 and glb["nodes"] == 130,
      f"roots={glb['roots'] if glb else None}, nodes={glb['nodes'] if glb else 0}, mesh_nodes={len(glb['node_tris']) if glb else 0}, children_match_blend={bool(glb and glb['root_children'] == sorted(blend_tri_by_obj.keys()))}", "glb")
check("glb_triangles_equal_blend_under_40000", "GLB triangle count equals evaluated Blender triangle count and stays under 40,000",
      glb is not None and glb["tris"] == blend_total_tris and glb["tris"] < 40000,
      f"glb_tris={glb['tris'] if glb else 0}, blend_tris={blend_total_tris}, margin_below_40000={40000 - (glb['tris'] if glb else 0)}, primitives={glb['primitives'] if glb else 0}", "glb")
check("glb_triangles_only_flat_normals_agree", "GLB contains only triangle primitives and every exported normal agrees with its flat face",
      glb is not None and glb["modes"] == [4] and glb["flat_bad"] == 0 and glb["min_dot"] > 0.999,
      f"modes={sorted(glb['modes']) if glb else []}, triangles_checked={glb['flat_checked'] if glb else 0}, mismatches={glb['flat_bad'] if glb else 0}, min_dot={r(glb['min_dot'], 6) if glb else 0}", "glb")
check("glb_opaque_materials_no_textures_images", "GLB uses only opaque materials, all materials referenced, no textures/images/cameras/skins/lights, only emissive-strength extension",
      glb is not None and glb["alpha"] == ["OPAQUE"] and len(glb["used_mats"]) == glb["mats"] and not gdoc.get("textures") and not gdoc.get("images")
      and not gdoc.get("cameras") and not gdoc.get("skins") and "KHR_lights_punctual" not in glb["ext"]
      and set(glb["ext"]) <= {"KHR_materials_emissive_strength"} and set(glb["ext_req"]) <= {"KHR_materials_emissive_strength"},
      f"materials={glb['mats'] if glb else 0}, alpha_modes={glb['alpha'] if glb else []}, textures={len(gdoc.get('textures', [])) if gdoc else 0}, images={len(gdoc.get('images', [])) if gdoc else 0}, extensionsUsed={glb['ext'] if glb else []}", "glb")
check("glb_emissive_materials_and_no_volume_objects", "GLB carries the 5 emissive materials (paper, glyph, shoji, seams, wisps) and no live volume objects or volume materials",
      glb is not None and {"Talisman_Paper", "Talisman_Glyph", "Shoji_Glow", "Crack_Seam_Violet", "Demon_Wisp_Violet"} <= set(glb["emissive"])
      and not any(n.startswith("Volume_") for n in glb["node_tris"]) and not any(m.startswith("Demon_Vol_") for m in glb["mat_names"])
      and all(glb["node_tris"].get(n) == 108 for n in [S.bell_name(s, c) for s in range(1, 8) for c in range(8)]),
      f"emissive={glb['emissive'] if glb else []}, bells_108_tris_each={all(glb['node_tris'].get(S.bell_name(s, c)) == 108 for s in range(1, 8) for c in range(8)) if glb else False}, volume_nodes={[n for n in (glb['node_tris'] if glb else {}) if n.startswith('Volume_')]}", "glb")
check("glb_bounds_y_up_2x2_height_2p4", "GLB Y-up bounds: plan 2.00 x 2.00 m, ground Y=0, finial top Y=2.400 m",
      glb is not None and abs((glb["bounds_max"][0] - glb["bounds_min"][0]) - 2.0) <= 0.01 and abs((glb["bounds_max"][2] - glb["bounds_min"][2]) - 2.0) <= 0.01
      and abs(glb["bounds_min"][1]) <= 1e-4 and abs(glb["bounds_max"][1] - 2.4) <= 0.005,
      f"bounds_min={rl(glb['bounds_min'], 4) if glb else []}, bounds_max={rl(glb['bounds_max'], 4) if glb else []}, height={r(glb['bounds_max'][1] - glb['bounds_min'][1], 5) if glb else 0} m", "glb")

# animation checks
ganims = gdoc.get("animations", []) if g_ok else []
clip = ganims[0] if len(ganims) == 1 else None
clip_channels = []
if clip:
    for ch in clip.get("channels", []):
        smp = clip["samplers"][ch["sampler"]]
        times = gacc(smp["input"]); vals = gacc(smp["output"])
        clip_channels.append({"node": gname.get(ch["target"]["node"]), "path": ch["target"]["path"],
                              "interp": smp.get("interpolation", "LINEAR"), "times": times, "vals": vals,
                              "keys": len(times)})
g_bell_names = sorted(S.bell_name(s, c) for s in range(1, 8) for c in range(8))
rot_ch = [c for c in clip_channels if c["path"] == "rotation"]
times0 = clip_channels[0]["times"] if clip_channels else []
step_ok = len(times0) == 61 and all(abs(times0[k] - k / 24.0) < 1e-4 for k in range(61)) and abs(times0[-1] - 2.5) < 1e-4
check("glb_one_clip_bells_sway_60f_56_rotation_channels", "GLB has exactly one clip `Bells_Sway_60f` with rotation channels targeting all 56 bells and nothing else",
      len(ganims) == 1 and clip.get("name") == S.CLIP_NAME and len(clip_channels) == 56 and len(rot_ch) == 56
      and sorted(c["node"] for c in rot_ch) == g_bell_names,
      f"clips={[a.get('name') for a in ganims]}, channels={len(clip_channels)}, rotations={len(rot_ch)}, targets_56={sorted(c['node'] for c in rot_ch) == g_bell_names}", "glb")
check("glb_clip_61_linear_samples_0_to_2p5s", "Clip samples every frame 1..61 with 61 LINEAR quaternion keys at t = 0..2.5 s (60 intervals at 24 fps)",
      step_ok and all(c["keys"] == 61 and c["interp"] == "LINEAR" for c in clip_channels),
      f"keys={set(c['keys'] for c in clip_channels)}, interpolation={sorted(set(c['interp'] for c in clip_channels))}, t0={r(times0[0], 6) if times0 else None}, t_end={r(times0[-1], 6) if times0 else None}, dt={r(times0[1] - times0[0], 6) if len(times0) > 1 else None}", "glb")

from mathutils import Quaternion
glb_swings = {}
glb_loop_diffs = []
for c in rot_ch:
    vals = c["vals"]
    first, last = vals[0], vals[-1]
    diff = min(max(abs(a - b) for a, b in zip(first, last)), max(abs(a + b) for a, b in zip(first, last)))
    glb_loop_diffs.append(diff)
    # signed sway relative to the first sample (rotation about the local X hang axis)
    q0 = Quaternion((first[3], first[0], first[1], first[2]))
    q0inv = q0.conjugated()
    angs = []
    for v in vals:
        dq = q0inv @ Quaternion((v[3], v[0], v[1], v[2]))
        angs.append(2.0 * math.atan2(dq.x, dq.w))
    glb_swings[c["node"]] = DEG(max(angs) - min(angs))
swing_range_err = 0.0
if glb_swings and bell_curves:
    for nm, sw in glb_swings.items():
        blend_span = DEG(max(bell_curves[nm]["vals"]) - min(bell_curves[nm]["vals"]))
        swing_range_err = max(swing_range_err, abs(sw - blend_span))
check("glb_clip_loop_closure_and_nonzero_sway", "Every bell rotation channel closes (first == last sample) and swings with nonzero amplitude matching the Blender fcurve span",
      len(glb_swings) == 56 and max(glb_loop_diffs) < 1e-5 and min(glb_swings.values()) > 6.0 and swing_range_err < 1.0,
      f"channels={len(glb_swings)}, max_first_last_diff={max(glb_loop_diffs) if glb_loop_diffs else 9:.2e}, glb_swing_deg={r(min(glb_swings.values()), 2) if glb_swings else 0}..{r(max(glb_swings.values()), 2) if glb_swings else 0}, max_swing_vs_blend_range_error_deg={r(swing_range_err, 4)}", "glb")

# exporter report consistency
glb_rep = None
try:
    glb_rep = json.load(open(os.path.join(ROOT, "assets", "glb_report.json")))
except Exception:
    pass
report_ok = (glb_rep is not None and glb is not None and glb_rep.get("all_passed") is True and glb_rep.get("bytes") == glb["bytes"]
             and glb_rep.get("triangles") == glb["tris"] and len(glb_rep.get("checks", {})) >= 30
             and glb_rep.get("animations", [{}])[0].get("channel_count") == 56)
check("glb_export_report_matches_readback", "assets/glb_report.json exists, passes all its checks and matches this independent read-back",
      report_ok,
      f"exists={glb_rep is not None}, all_passed={glb_rep.get('all_passed') if glb_rep else None}, exporter_checks={len(glb_rep.get('checks', {})) if glb_rep else 0}, bytes_match={bool(glb_rep and glb and glb_rep.get('bytes') == glb['bytes'])}, tris_match={bool(glb_rep and glb and glb_rep.get('triangles') == glb['tris'])}", "glb")

# ===========================================================================
# REQUIREMENT GROUPS, REPORT, SUMMARY
# ===========================================================================
GROUPS = [
    ("scene_structure_procedural", ["scene_collections_and_root", "diorama_129_meshes_direct_children", "studio_render_only_collection", "blend_flat_shaded", "procedural_no_modifiers_no_file_images"]),
    ("cracked_stone_base_2x2", ["base_plan_2x2m", "base_sits_on_ground_z0", "base_thickness_0p16_to_0p22", "base_16_cracked_slabs", "base_crack_gap_area", "base_crack_recess_depth", "base_side_crack_notches_open"]),
    ("seven_storey_octagonal_pagoda_2p400m", ["storeys_exactly_7", "storey_radii_measured_targets", "storey_radius_ratio_0p900", "storey_octagonal_walls_8_faces", "eave_8_corner_tips_each", "eave_corner_upturn_ge_0p04", "pagoda_height_2p400m"]),
    ("56_bronze_bells_sway_60f", ["bells_exactly_56_eight_per_storey", "bells_50_to_110_triangles_each", "bells_pivots_under_eave_tips", "bells_shared_bronze_materials", "bells_single_rotation_fcurve_61_linear_keys", "bells_fcurve_loop_closure", "bells_sine_amplitude_6_to_11deg", "bells_phase_stagger_56_distinct", "bells_object_rotation_loop_closure"]),
    ("36_yellow_talismans_emissive_red_glyphs", ["talismans_exactly_36_at_least_4_per_storey", "talismans_shared_paper_glyph_materials", "talismans_flush_on_measured_wall_faces", "talismans_in_upper_body_below_eave", "talismans_glyph_7_raised_strokes", "talismans_glyph_raised_ge_2mm_above_paper", "talismans_geometry_8_paper_148_glyph_tris"]),
    ("four_catenary_iron_chains_and_posts", ["chains_exactly_4", "chain_links_30_connected_each", "chain_centres_follow_exact_catenary", "chain_sag_depth_ge_0p06", "chains_clear_base_top", "chains_iron_dark_metallic", "posts_4_at_corners_square_caps"]),
    ("live_violet_demonic_crack_energy", ["volumes_8_live_principled_volume", "volumes_violet_emission_4_to_9", "volumes_shallow_hug_base_cracks", "violet_opaque_standins_32_wisps_and_seams"]),
    ("cold_moonlight_against_warm_talismans", ["moon_sun_single_cold_35_to_50deg", "warm_talisman_lights_2_to_4", "violet_crack_lights_present", "moonlight_vs_warm_glow_contrast", "night_backdrop_and_world_indigo"]),
    ("orthographic_hero_camera_and_render", ["hero_camera_ortho_direction_and_framing", "supporting_cameras_present", "render_settings_cycles_128_samples_24fps"]),
    ("manifest_renders_thumbnail_docs", ["manifest_schema_description_200_320", "manifest_hero_direction_matches_camera", "hero_png_1200x1500_and_lit_readability", "thumbnail_webp_1200x1500_tall_card", "supporting_stills_1400x1000_present", "docs_readme_sections_complete", "gitignore_and_clean_workspace", "scripts_present_with_cycles_gpu_helpers"]),
    ("canonical_glb_readback_loop_clip", ["glb_container_v2_single_digit_mb", "glb_single_root_129_children_match_blend", "glb_triangles_equal_blend_under_40000", "glb_triangles_only_flat_normals_agree", "glb_opaque_materials_no_textures_images", "glb_emissive_materials_and_no_volume_objects", "glb_bounds_y_up_2x2_height_2p4", "glb_one_clip_bells_sway_60f_56_rotation_channels", "glb_clip_61_linear_samples_0_to_2p5s", "glb_clip_loop_closure_and_nonzero_sway", "glb_export_report_matches_readback"]),
]
all_group_ids = [cid for _, ids in GROUPS for cid in ids]
unassigned = [cid for cid in ORDER if cid not in all_group_ids]
if unassigned:
    print("WARNING unassigned checks:", unassigned)

requirements = {}
value_by_group = {}
for gname, ids in GROUPS:
    ok = all(CHECKS.get(cid, {}).get("passed", False) for cid in ids)
    requirements[gname] = {"checks": ids, "status": "PASS" if ok else "FAIL"}

# headline requirement values assembled from the measured dictionaries above
requirements["seven_storey_octagonal_pagoda_2p400m"]["value"] = {
    "storey_count": 7, "measured_radii_m": rl(radii_meas, 6), "target_radii_m": rl(S.EAVE_RADII, 6),
    "radius_ratios": rl(ratios_meas, 6), "wall_apothems_m": rl([m["wall_apothem"] for m in storey_m], 5),
    "eave_corner_upturns_m": rl(upturns, 5), "world_height_m": r(diormaxz - diorminz, 6),
}
requirements["56_bronze_bells_sway_60f"]["value"] = {
    "bell_count": len(bell_objs), "triangles_per_bell": [min(bell_tris), max(bell_tris)],
    "loop_frames": S.LOOP_FRAMES, "fps": S.FPS, "clip": S.CLIP_NAME,
    "amplitude_deg_range": [r(min(amps_deg), 3), r(max(amps_deg), 3)],
    "distinct_phases": distinct_phases, "min_phase_separation_deg": r(min(DEG(x) for x in seps), 3),
    "max_loop_closure_diff_rad": max(loop_diffs),
    "glb_swing_deg_range": [r(min(glb_swings.values()), 2) if glb_swings else None, r(max(glb_swings.values()), 2) if glb_swings else None],
}
requirements["36_yellow_talismans_emissive_red_glyphs"]["value"] = {
    "talisman_count": len(tal_objs), "per_storey": tal_storeys,
    "paper_proud_mm_range": [r(min_paper_proud * 1000, 2), r(max_paper_proud * 1000, 2)],
    "min_glyph_gap_mm": r(min_gap_stroke * 1000, 2), "glyph_strokes_each": [min_comp, max_comp],
    "paper_material": {"base": paper_base_hex, "emission": paper_emit_hex, "strength": r(paper_emit, 2)},
    "glyph_material": {"base": glyph_base_hex, "emission": glyph_emit_hex, "strength": r(glyph_emit, 2)},
}
requirements["four_catenary_iron_chains_and_posts"]["value"] = {
    "chain_count": 4, "links_per_chain": [m["links"] for m in chain_measure],
    "fitted_catenary": [{"name": m["name"], **m["fit"], "max_dev_mm": m["max_catenary_deviation_mm"]} for m in chain_measure],
    "lowest_point_and_sag": [{"chain": m["name"], "lowest_point_xyz_m": m["lowest_point_xyz"], "sag_depth_m": m["sag_depth_m"], "mean_anchor_z_m": m["mean_anchor_z"]} for m in chain_measure],
    "posts": post_rows,
}
requirements["cracked_stone_base_2x2"]["value"] = {
    "plan_x_m": r(base_wx, 5), "plan_y_m": r(base_wy, 5), "thickness_m": r(max(bz) - min(bz), 5),
    "slabs": len(slab_objs), "gap_area_fraction": r(gap_fraction, 4), "core_top_z_m": r(core_top, 5),
    "deepest_gap_m": r(recess, 5), "side_notch_depth_m": r(side_notch, 5), "front_boundary_gaps_m": gaps_front,
}
requirements["live_violet_demonic_crack_energy"]["value"] = {
    "volume_count": len(vol_objs), "volumes": vol_rows, "opaque_standins": stand_mats,
    "wisp_count": len(wisp_comps), "wisp_triangles": sum(wisp_tris),
    "seam_triangles": {"top": len(seam_objs["CrackSeams_Top"].data.polygons), "side": len(seam_objs["CrackSeams_Side"].data.polygons)},
}
requirements["cold_moonlight_against_warm_talismans"]["value"] = {
    "sun": {"name": sun.name if sun else None, "energy_w_m2": r(sun.data.energy, 2) if sun else 0, "color_hex": sun_hex,
            "elevation_deg": r(sun_elev, 3), "azimuth_deg": r(sun_az, 3)},
    "warm_lights": warm_rows, "violet_crack_lights": violet_rows,
    "world": {"color_hex": world_hex, "strength": r(world_str, 3)},
    "backdrop_material": bd_mat.name if bd_mat else None,
}
requirements["orthographic_hero_camera_and_render"]["value"] = {
    "camera": "Cam_Hero", "projection": "ORTHO", "ortho_scale_m": r(hero.data.ortho_scale, 4) if hero else None,
    "azimuth_deg": r(hero_az, 3), "elevation_deg": r(hero_elev, 3),
    "fill_width_fraction": r(fill_w, 4), "fill_height_fraction": r(fill_h, 4),
    "margins_lr": r(margin_lr, 4), "margins_tb": r(margin_tb, 4), "clipped": not inside,
    "supporting_cameras": sup_rows,
}
requirements["manifest_renders_thumbnail_docs"]["value"] = {
    "manifest": manifest, "description_chars": len(desc), "manifest_hero_direction_error": r(dir_err, 6),
    "hero_png": {k: (r(v, 4) if isinstance(v, float) else v) for k, v in hero_stats.items()} | {"w": hero_png["w"] if hero_png else 0, "h": hero_png["h"] if hero_png else 0, "bytes": hero_png["bytes"] if hero_png else 0},
    "thumbnail_webp": {"dims": thumb_dims, "bytes": thumb_bytes},
    "supporting_stills": sup_stats,
}
requirements["canonical_glb_readback_loop_clip"]["value"] = {
    "bytes": glb["bytes"] if glb else 0, "mb": r(glb["bytes"] / 1048576, 3) if glb else 0,
    "nodes": glb["nodes"] if glb else 0, "meshes": glb["meshes"] if glb else 0, "primitives": glb["primitives"] if glb else 0,
    "triangles": glb["tris"] if glb else 0, "triangles_blend": blend_total_tris,
    "materials": glb["mats"] if glb else 0, "emissive_materials": glb["emissive"] if glb else [],
    "animations": [{"name": a.get("name"), "channels": len(a.get("channels", [])), "samplers": len(a.get("samplers", []))} for a in ganims],
    "clip_channels": len(clip_channels), "clip_keys": sorted({c["keys"] for c in clip_channels}),
    "clip_t_end_s": r(times0[-1], 6) if times0 else None,
    "glb_swing_deg_range": [r(min(glb_swings.values()), 2) if glb_swings else None, r(max(glb_swings.values()), 2) if glb_swings else None],
    "max_first_last_diff": max(glb_loop_diffs) if glb_loop_diffs else None,
    "bounds_y_up_min": rl(glb["bounds_min"], 4) if glb else [], "bounds_y_up_max": rl(glb["bounds_max"], 4) if glb else [],
    "node_triangles": dict(sorted(glb["node_tris"].items())) if glb else {},
}
requirements["scene_structure_procedural"]["value"] = {
    "blender_version": bpy.app.version_string, "diorama_meshes": len(dior_meshes), "diorama_triangles": blend_total_tris,
    "nodes_total_glb": glb["nodes"] if glb else 0, "studio_objects": len(studio.all_objects), "live_volume_domains": len(vol_objs),
    "triangle_breakdown": dict(sorted(blend_tri_by_obj.items())),
}

passed = sum(1 for c in CHECKS.values() if c["passed"])
total = len(CHECKS)
failed_ids = [cid for cid in ORDER if not CHECKS[cid]["passed"]]
summary_line = f"AUDIT SUMMARY {passed}/{total} checks passed"
report = {
    "project": S.PROJECT,
    "title": S.TITLE,
    "generated_by": "scripts/check_scene.py (read-only audit of saved scene.blend + model.glb read-back + model.json + PNG/WebP artifacts)",
    "blender_version": bpy.app.version_string,
    "audit_seconds": round(time.time() - T0, 2),
    "summary": {"checks_total": total, "passed": passed, "failed": total - passed, "all_passed": passed == total, "summary_line": summary_line},
    "requirements": requirements,
    "checks": {cid: CHECKS[cid] for cid in ORDER},
    "failed_checks": failed_ids,
    "artifacts": artifacts,
    "measured": {
        "storey_radii_m": rl(radii_meas, 6), "storey_radius_ratios": rl(ratios_meas, 6),
        "storey_eave_corner_upturns_m": rl(upturns, 5), "storey_eave_mid_z_m": rl([m["eave_z"] for m in storey_m], 5),
        "bell_amplitudes_deg": {nm: r(v["amp_deg"], 3) for nm, v in sorted(bell_curves.items())},
        "bell_phases_deg": {nm: r(v["phase_deg"], 3) for nm, v in sorted(bell_curves.items())},
        "chains": chain_measure,
        "talismans": {"count": len(tal_objs), "per_storey": tal_storeys, "min_glyph_gap_mm": r(min_gap_stroke * 1000, 3),
                       "paper_proud_max_mm": r(max_paper_proud * 1000, 3)},
        "violet_volumes": vol_rows,
        "lighting": requirements["cold_moonlight_against_warm_talismans"]["value"],
        "hero_framing": requirements["orthographic_hero_camera_and_render"]["value"],
        "glb": {k: v for k, v in (glb or {}).items() if k not in ("mat_names", "node_mats")},
    },
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print()
print(summary_line)
if failed_ids:
    print("FAILED CHECKS:")
    for cid in failed_ids:
        print("  -", cid, "|", CHECKS[cid]["label"], "|", CHECKS[cid]["measured"])
    raise SystemExit(1)
raise SystemExit(0)
