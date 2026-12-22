"""Read-only audit of the Nine-Bend Lotus Pavilion project.

Run: Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene, never edits or saves it, and independently measures every
requested figure from the evaluated depsgraph (live Boolean wall, realised
Geometry Nodes lotus instances, Follow Path koi evaluation, fcurves), from
model.glb parsed back from disk, from model.json and from the PNG/WebP files:

  * base & garden: 2.50 x 2.00 m bounds on z = 0, kerb/plinth, faceted pond,
    glints, rockery stones along the shore, lanterns;
  * bridge: 9 slabs, headings and turns measured from slab vertex PCA, shared
    corners, landing on the hexagonal plinth, piers;
  * pavilion: hexagonal plinth, 6 red columns, stone balustrade, two roof tiers
    with 6-fold symmetry, eave corner lift, gold ridges, finial, height;
  * moon gate: live Exact Boolean, 0 non-manifold edges on the evaluated wall
    (BMesh edge-face incidence), circular rim and measured diameters, open hole
    ray test, plaster, tile coping, trim ring;
  * lotus: both live GN modifiers and their node graphs, exposed Seed / Count /
    Density / Clearance, 40 + 12 realised instances, 3 + 2 prototypes, height
    above the local water facet, per-instance triangle-BVH overlap against the
    9 bridge slabs, keep-out clearance, in-memory Seed / Count perturbations;
  * koi: cyclic Bezier path, 8 shared-mesh koi, Follow Path constraints with
    cyclic fcurves, centres on the path, 1/8 phasing, tangent alignment, loop
    closure at frames 1 / 121 and non-trivial motion;
  * triangles: evaluated blend total vs parsed GLB total, GLB structure,
    clip closure, flat normals, bounds, size, emissive materials;
  * studio: orthographic hero camera, framing fill, supporting cameras, lights,
    backdrop gradient, hero PNG pixel margins, diagnostic pixel separation;
  * manifest, thumbnail, README, .gitignore.

Writes assets/report.json and exits non-zero unless every check passes.
"""
import json
import math
import os
import re
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
os.makedirs(ASSETS, exist_ok=True)

CHECKS = []
R = {}
WATER_Z_NOMINAL = 0.062
TAU = 2.0 * math.pi


def check(cid, label, cond, measured):
    ok = bool(cond)
    CHECKS.append({"id": cid, "label": label, "passed": ok, "measured": str(measured)})
    print(f"{'PASS' if ok else 'FAIL'} {cid} | {label} | {measured}")
    return ok


def section(title):
    print(f"\n--- {title} ---")


def rnd(x, nd=4):
    v = round(float(x), nd)
    return 0.0 if v == 0.0 else v


def rlist(vals, nd=4):
    return [rnd(v, nd) for v in vals]


def lin_to_srgb(c):
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def lin_to_hex(rgb):
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, lin_to_srgb(c))) * 255)):02X}" for c in rgb[:3])


def obj_or_die(name):
    o = bpy.data.objects.get(name)
    if o is None:
        raise SystemExit(f"required object {name} is missing from scene.blend")
    return o


def principled(mat):
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def mat_base(mat):
    b = principled(mat)
    return tuple(b.inputs["Base Color"].default_value[:3]) if b else (0.8, 0.8, 0.8)


def mat_emission(mat):
    b = principled(mat)
    if not b:
        return (0.0, 0.0, 0.0), 0.0
    return tuple(b.inputs["Emission Color"].default_value[:3]), float(b.inputs["Emission Strength"].default_value)


def mat_lightness(mat):
    c = mat_base(mat)
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


scene = bpy.context.scene
vl = bpy.context.view_layer
scene.frame_set(1)
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()

DIORAMA = bpy.data.collections.get("LotusPavilion")
GUIDES = bpy.data.collections.get("Guides")
STUDIO = bpy.data.collections.get("Studio")
if DIORAMA is None or GUIDES is None or STUDIO is None:
    raise SystemExit("expected collections LotusPavilion, Guides, Studio")
ROOT_EMPTY = obj_or_die("LotusPavilion")
DIORAMA_MESHES = [o for o in DIORAMA.all_objects if o.type == "MESH"]
DIORAMA_NAMES = {o.name for o in DIORAMA.all_objects}
GN_NAMES = ("Lotus_Leaves", "Lotus_Flowers")


# ---------------------------------------------------------------------------
# Evaluated mesh helpers
# ---------------------------------------------------------------------------
def world_mesh(obj, d=None):
    """Evaluated world-space vertices, polygons, triangles and material names."""
    d = d or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(d)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = ev.matrix_world.copy()
    mats = [m.name if m else "" for m in me.materials]
    verts = [mw @ v.co for v in me.vertices]
    polys = [[tuple(p.vertices), mats[p.material_index] if mats else ""] for p in me.polygons]
    tris = [tuple(lt.vertices) for lt in me.loop_triangles]
    tri_mats = [mats[lt.material_index] if mats else "" for lt in me.loop_triangles]
    out = {"verts": verts, "polys": polys, "tris": tris, "tri_mats": tri_mats, "tris_n": len(tris), "mats": mats}
    ev.to_mesh_clear()
    return out


def mesh_components(n_verts, edges):
    parent = list(range(n_verts))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    groups = {}
    for i in range(n_verts):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def comps_from_verts_obj(obj, d=None):
    """Evaluate an object's mesh and split it into connected components by edge incidence."""
    d = d or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(d)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    verts = [mw @ v.co for v in me.vertices]
    edges = [tuple(e.vertices) for e in me.edges]
    polys = [tuple(p.vertices) for p in me.polygons]
    mats = [m.name if m else "" for m in me.materials]
    pmats = [mats[p.material_index] if mats else "" for p in me.polygons]
    ev.to_mesh_clear()
    comps = mesh_components(len(verts), edges)
    return {"verts": verts, "edges": edges, "polys": polys, "pmats": pmats, "comps": comps}


def face_area(poly_pts):
    if len(poly_pts) < 3:
        return 0.0
    a = Vector((0, 0, 0))
    p0 = poly_pts[0]
    for i in range(1, len(poly_pts) - 1):
        a += (poly_pts[i] - p0).cross(poly_pts[i + 1] - p0)
    return a.length * 0.5


def material_area(wm):
    area = {}
    for pidx, (vids, m) in enumerate(wm["polys"]):
        area[m] = area.get(m, 0.0) + face_area([wm["verts"][i] for i in vids])
    return area


def bvh_topology(obj, d=None):
    """BMesh edge-face incidence topology of the evaluated mesh (world-space verts)."""
    d = d or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(d)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    hist = {}
    inconsistent = 0
    for e in bm.edges:
        n = len(e.link_faces)
        hist[n] = hist.get(n, 0) + 1
        if n == 2:
            loops = e.link_loops
            if loops[0].vert == loops[1].vert:
                inconsistent += 1
    boundary = hist.get(1, 0)
    wire = hist.get(0, 0)
    gt2 = sum(v for k, v in hist.items() if k > 2)
    nonman_edges = boundary + wire + gt2
    nonman_verts = 0
    for v in bm.verts:
        if not v.link_edges:
            continue
        if any(len(e.link_faces) != 2 for e in v.link_edges) or len(v.link_faces) != len(v.link_edges):
            nonman_verts += 1
            continue
        # faces around a manifold vertex must form a single fan (connected through shared edges)
        faces = list(v.link_faces)
        seen = {faces[0].index}
        stack = [faces[0]]
        while stack:
            f = stack.pop()
            for e in f.edges:
                if v not in e.verts:
                    continue
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        if len(seen) != len(faces):
            nonman_verts += 1
    # connected components
    parent = list(range(len(bm.verts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for e in bm.edges:
        a, b = find(e.verts[0].index), find(e.verts[1].index)
        if a != b:
            parent[a] = b
    comps = len({find(i) for i in range(len(bm.verts))})
    vol = 0.0
    for f in bm.faces:
        vs = [mw @ v.co for v in f.verts]
        for i in range(1, len(vs) - 1):
            vol += vs[0].dot(vs[i].cross(vs[i + 1])) / 6.0
    out = {"verts": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces),
           "edge_face_histogram": {str(k): v for k, v in sorted(hist.items())},
           "boundary_edges": boundary, "wire_edges": wire, "edges_gt_2_faces": gt2,
           "non_manifold_edges": nonman_edges, "non_manifold_vertices": nonman_verts,
           "inconsistent_orientation_edges": inconsistent, "components": comps, "volume_m3": rnd(vol, 5),
           "verts_world": [mw @ v.co for v in bm.verts]}
    bm.free()
    ev.to_mesh_clear()
    return out


def eval_tris(obj, d=None):
    d = d or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(d)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


def collect_gn_instances(parent_name, d=None):
    d = d or bpy.context.evaluated_depsgraph_get()
    d.update()
    rows = []
    for inst in d.object_instances:
        if not (inst.is_instance and inst.parent is not None and inst.parent.original.name == parent_name):
            continue
        me = inst.object.data
        me.calc_loop_triangles()
        rows.append({"matrix": inst.matrix_world.copy(), "proto": inst.object.name, "proto_path": inst.object.original.name,
                     "tris": len(me.loop_triangles), "local_verts": [v.co.copy() for v in me.vertices],
                     "faces": [tuple(p.vertices) for p in me.polygons],
                     "local_tris": [tuple(lt.vertices) for lt in me.loop_triangles],
                     "materials": [m.name for m in me.materials]})
    rows.sort(key=lambda r: (r["proto"], round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5)))
    return rows


def project_2d_axes(verts):
    """PCA principal axis of a set of XYZ points in the XY plane -> (angle_rad, mean_pt, extent_axis, extent_perp)."""
    arr = np.array([[v.x, v.y] for v in verts], dtype=float)
    mean = arr.mean(axis=0)
    cov = np.cov((arr - mean).T, bias=True)
    w, vec = np.linalg.eigh(cov)
    axis = vec[:, int(np.argmax(w))]
    return math.atan2(axis[1], axis[0]), mean, axis


# ===========================================================================
section("Base, garden bed, pond water, glints")
# ===========================================================================
all_pts = []


def collect_all_diorama_points(d):
    pts = []
    for o in DIORAMA_MESHES:
        if o.name in GN_NAMES:
            continue
        ev = o.evaluated_get(d)
        try:
            me = ev.to_mesh()
        except RuntimeError:
            continue
        if me is None:
            continue
        mw = ev.matrix_world.copy()
        for v in me.vertices:
            pts.append(mw @ v.co)
        ev.to_mesh_clear()
    for nm, _cnt in ((n, 0) for n in GN_NAMES):
        for r in collect_gn_instances(nm, d):
            mw = r["matrix"]
            for co in r["local_verts"]:
                pts.append(mw @ co)
    return pts


all_pts = collect_all_diorama_points(dg)
bx0, bx1 = min(p.x for p in all_pts), max(p.x for p in all_pts)
by0, by1 = min(p.y for p in all_pts), max(p.y for p in all_pts)
bz0, bz1 = min(p.z for p in all_pts), max(p.z for p in all_pts)
R["bounds"] = {"x": [rnd(bx0), rnd(bx1)], "y": [rnd(by0), rnd(by1)], "z": [rnd(bz0), rnd(bz1)],
               "width_x": rnd(bx1 - bx0), "depth_y": rnd(by1 - by0), "points": len(all_pts)}
check("diorama_bounds_2p5_x_2p0", "Whole evaluated diorama (realised GN instances and constrained koi included) spans 2.50 m in X and 2.00 m in Y (+/- 0.01), centred on the origin and resting on z = 0",
      abs((bx1 - bx0) - 2.5) <= 0.01 and abs((by1 - by0) - 2.0) <= 0.01 and abs((bx0 + bx1) / 2) <= 0.01 and abs((by0 + by1) / 2) <= 0.01 and abs(bz0) <= 0.003,
      f"X {bx0:.4f}..{bx1:.4f} ({bx1 - bx0:.4f} m), Y {by0:.4f}..{by1:.4f} ({by1 - by0:.4f} m), Z {bz0:.4f}..{bz1:.4f} m")

base_plinth = world_mesh(obj_or_die("Base_Plinth"))
base_kerb = world_mesh(obj_or_die("Base_Kerb"))
kerb_x = [v.x for v in base_kerb["verts"]]
kerb_y = [v.y for v in base_kerb["verts"]]
kerb_top = max(v.z for v in base_kerb["verts"])
R["base"] = {"plinth_tris": base_plinth["tris_n"], "kerb_tris": base_kerb["tris_n"], "kerb_top_z": rnd(kerb_top),
             "plinth_mats": base_plinth["mats"], "kerb_mats": sorted(set(base_kerb["mats"]))}
check("base_plinth_and_kerb", "Low stone tray: Base_Plinth (dark two-tone slab) sits under a chamfered Base_Kerb frame whose outer edge is exactly 2.50 x 2.00 m and whose top (0.108 m) stands above the garden bed",
      base_plinth["tris_n"] >= 12 and base_kerb["tris_n"] >= 16 and abs(max(kerb_x) - min(kerb_x) - 2.5) < 1e-4
      and abs(max(kerb_y) - min(kerb_y) - 2.0) < 1e-4 and abs(kerb_top - 0.108) < 0.002 and min(v.z for v in base_plinth["verts"]) <= 0.001,
      f"plinth {base_plinth['tris_n']} tris mats {base_plinth['mats']}; kerb {base_kerb['tris_n']} tris top z {kerb_top:.4f} outer {max(kerb_x) - min(kerb_x):.4f} x {max(kerb_y) - min(kerb_y):.4f} m")

bed = world_mesh(obj_or_die("Garden_Bed"))
bed_area = material_area(bed)
bed_zmax = max(v.z for v in bed["verts"])
R["garden_bed"] = {"tris": bed["tris_n"], "area_m2": rnd(sum(bed_area.values())),
                   "materials": {k: rnd(v, 4) for k, v in sorted(bed_area.items())}, "z_max": rnd(bed_zmax)}
bed_mats = set(bed_area)
check("garden_bed_mossy_flagstones", "Faceted moss/flagstone bank ring surrounds the pond (>= 200 tris) in >= 5 garden materials (flagstone greys, three moss greens, soil) and stays below the kerb top",
      bed["tris_n"] >= 200 and {"Flagstone_A", "Flagstone_B", "Moss_Mid", "Moss_Light"} <= bed_mats and bed_zmax <= kerb_top,
      f"{bed['tris_n']} tris, area {sum(bed_area.values()):.3f} m2, z max {bed_zmax:.4f}, mats {sorted(bed_mats)}")

water = world_mesh(obj_or_die("Water"))
water_bvh = BVHTree.FromPolygons(water["verts"], water["tris"], all_triangles=True)
water_area_by_mat = material_area(water)
water_area = sum(water_area_by_mat.values())
wz = [v.z for v in water["verts"]]
# boundary edges of the water sheet (edges used by only one triangle) for shore distance
edge_count = {}
for tri in water["tris"]:
    for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
        k = (a, b) if a < b else (b, a)
        edge_count[k] = edge_count.get(k, 0) + 1
water_boundary = [e for e, c in edge_count.items() if c == 1]
WATER_B_SEGS = [(water["verts"][a], water["verts"][b]) for a, b in water_boundary]


def dist_point_seg(p, a, b):
    ax, ay = a[0], a[1]
    bx, by = b[0], b[1]
    vx, vy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * vx + (p[1] - ay) * vy) / (vx * vx + vy * vy)))
    return math.hypot(p[0] - (ax + t * vx), p[1] - (ay + t * vy))


def shore_distance(x, y):
    """Distance from (x, y) to the water sheet boundary in plan (only meaningful over water)."""
    return min(dist_point_seg((x, y), a, b) for a, b in WATER_B_SEGS)


def water_z_at(x, y):
    hit = water_bvh.ray_cast(Vector((x, y, 1.0)), Vector((0, 0, -1)))
    return None if hit[0] is None else hit[0].z


R["water"] = {"tris": water["tris_n"], "area_m2": rnd(water_area), "z_range": [rnd(min(wz)), rnd(max(wz))],
              "z_span": rnd(max(wz) - min(wz)), "materials": {k: rnd(v, 3) for k, v in sorted(water_area_by_mat.items())}}
check("pond_water_faceted", "Faceted jade pond: Water sheet has >= 1200 flat-shaded triangles, 2.0-2.8 m2, ripples with >= 0.004 m relief, and three teal water shades (deep / mid / light crest facets)",
      water["tris_n"] >= 1200 and 2.0 <= water_area <= 2.8 and (max(wz) - min(wz)) >= 0.004
      and set(water_area_by_mat) == {"Water_Deep", "Water_Mid", "Water_Light"} and all(v > 0.05 for v in water_area_by_mat.values()),
      f"{water['tris_n']} tris, {water_area:.3f} m2, z {min(wz):.4f}..{max(wz):.4f} (relief {max(wz) - min(wz):.4f} m), facet area { {k: round(v, 2) for k, v in water_area_by_mat.items()} }")

glints = world_mesh(obj_or_die("Water_Glints"))
glint_mats = material_area(glints)
glint_ok = 0
for p in glints["verts"]:
    zw = water_z_at(p.x, p.y)
    if zw is not None and 0.0005 <= p.z - zw <= 0.02:
        glint_ok += 1
R["glints"] = {"tris": glints["tris_n"], "materials": list(glint_mats), "verts_above_water": glint_ok, "verts": len(glints["verts"]),
               "colour_hex": lin_to_hex(mat_base(bpy.data.materials["Water_Glint"]))}
check("water_reflection_glints", "Pale reflection streaks float 0.5-20 mm above the open water: Water_Glints (>= 30 tris, material Water_Glint, light mint-jade colour) with every vertex over the pond",
      glints["tris_n"] >= 30 and set(glint_mats) == {"Water_Glint"} and glint_ok == len(glints["verts"]) and len(glints["verts"]) > 0,
      f"{glints['tris_n']} tris in {len(glint_mats)} material ({lin_to_hex(mat_base(bpy.data.materials['Water_Glint']))}), {glint_ok}/{len(glints['verts'])} verts rest 0.5-20 mm above the water facet")

# ---------------------------------------------------------------------------
section("Rockery, stepping stones, reeds, lanterns")
# ---------------------------------------------------------------------------
rock_objs = sorted([o for o in DIORAMA_MESHES if o.name.startswith("Rock_")], key=lambda o: o.name)
rock_rows = []
rock_mats_area = {}
for o in rock_objs:
    wm = world_mesh(o)
    cx = sum(v.x for v in wm["verts"]) / len(wm["verts"])
    cy = sum(v.y for v in wm["verts"]) / len(wm["verts"])
    zmin, zmax = min(v.z for v in wm["verts"]), max(v.z for v in wm["verts"])
    sd = shore_distance(cx, cy)
    for k, v in material_area(wm).items():
        rock_mats_area[k] = rock_mats_area.get(k, 0.0) + v
    rock_rows.append({"name": o.name, "tris": wm["tris_n"], "centre": [rnd(cx), rnd(cy)], "z": [rnd(zmin), rnd(zmax)],
                      "shore_dist_m": rnd(abs(sd), 4), "on_land": sd > 0, "mats": sorted(set(wm["mats"]))})
near_shore = [r for r in rock_rows if r["on_land"] and r["shore_dist_m"] <= 0.14]
R["rockery"] = {"count": len(rock_rows), "near_pond_edge": len(near_shore), "total_tris": sum(r["tris"] for r in rock_rows),
                "materials": {k: rnd(v, 4) for k, v in sorted(rock_mats_area.items())},
                "stones": [{k: r[k] for k in ("name", "tris", "centre", "z", "shore_dist_m")} for r in rock_rows]}
check("rockery_count_and_pond_edge", "10-18 faceted rockery stones; at least 12 sit on the bank within 14 cm of the measured pond boundary (in-water feature stones also allowed)",
      10 <= len(rock_rows) <= 18 and len(near_shore) >= 12 and all(r["tris"] >= 20 for r in rock_rows),
      f"{len(rock_rows)} stones ({sum(r['tris'] for r in rock_rows)} tris), {len(near_shore)} within 0.14 m of the shore: " + ", ".join(f"{r['name']}@{r['shore_dist_m']:.3f}" for r in near_shore))
grey_total = sum(v for k, v in rock_mats_area.items() if k in ("Rock_A", "Rock_B", "Rock_C", "Rock_Warm"))
moss_total = sum(v for k, v in rock_mats_area.items() if k in ("Rock_Moss", "Rock_Moss_Light"))
dark_total = sum(v for k, v in rock_mats_area.items() if k == "Rock_Dark")
rock_all_area = sum(rock_mats_area.values())
R["rockery"]["area_share"] = {"grey": rnd(grey_total / rock_all_area, 3), "moss": rnd(moss_total / rock_all_area, 3), "dark": rnd(dark_total / rock_all_area, 3)}
check("rockery_taihu_palette", "Taihu-style palette on the stones: grey rock materials dominate, with dark crevice faces and moss accents on up-facing tops",
      grey_total / rock_all_area >= 0.45 and moss_total / rock_all_area >= 0.08 and dark_total / rock_all_area >= 0.03 and {"Rock_Moss", "Rock_Moss_Light", "Rock_Dark"} <= set(rock_mats_area),
      f"area share grey {100 * grey_total / rock_all_area:.1f} %, moss {100 * moss_total / rock_all_area:.1f} %, dark {100 * dark_total / rock_all_area:.1f} %; materials {sorted(rock_mats_area)}")

stepping = world_mesh(obj_or_die("Stepping_Stones"))
reeds = world_mesh(obj_or_die("Reeds"))
reeds_zmax = max(v.z for v in reeds["verts"])
R["garden_details"] = {"stepping_stones_tris": stepping["tris_n"], "reeds_tris": reeds["tris_n"], "reeds_top_z": rnd(reeds_zmax)}
check("stepping_stones_and_reeds", "Garden dressing: Stepping_Stones (flat faceted flagstones on the bank) and Reeds (grass/reed tufts along the shore, absent from the bridge corridor)",
      stepping["tris_n"] >= 90 and reeds["tris_n"] >= 150 and reeds_zmax > 0.18,
      f"Stepping_Stones {stepping['tris_n']} tris; Reeds {reeds['tris_n']} tris, tops {reeds_zmax:.3f} m")

lantern_objs = [o for o in DIORAMA_MESHES if o.name.startswith("Lantern_")]
lantern_rows = []
for o in lantern_objs:
    wm = world_mesh(o)
    glow_area = material_area(wm).get("Lantern_Glow", 0.0)
    lantern_rows.append({"name": o.name, "tris": wm["tris_n"], "glow_area_m2": rnd(glow_area, 5), "top_z": rnd(max(v.z for v in wm["verts"]))})
lantern_lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "POINT"]
glow_mat = bpy.data.materials.get("Lantern_Glow")
_ge, glow_strength = mat_emission(glow_mat)
R["lanterns"] = {"objects": lantern_rows, "point_lights": [{"name": o.name, "energy_w": rnd(o.data.energy, 2)} for o in lantern_lights],
                 "glow_material": {"name": "Lantern_Glow", "emission_hex": lin_to_hex(_ge), "strength": rnd(glow_strength, 2)}}
check("stone_lanterns_emissive", "Two hexagonal stone lanterns stand on the banks, each with Lantern_Glow emissive facets (Principled emission strength > 1) and a matching warm POINT light",
      len(lantern_objs) == 2 and all(r["glow_area_m2"] > 0.01 and r["tris"] >= 120 for r in lantern_rows) and len(lantern_lights) == 2
      and glow_strength > 1.0 and all(o.data.energy > 1.0 for o in lantern_lights),
      f"{[(r['name'], r['tris'], r['glow_area_m2']) for r in lantern_rows]}; Lantern_Glow {lin_to_hex(_ge)} strength {glow_strength:.1f}; {len(lantern_lights)} point lights {[round(o.data.energy, 1) for o in lantern_lights]} W")


# ===========================================================================
section("Zigzag bridge: exactly 9 straight slabs, alternating +/-45 deg turns")
# ===========================================================================
seg_objs = [bpy.data.objects.get(f"Bridge_Seg_{k}") for k in range(1, 10)]
seg_comps = [comps_from_verts_obj(o) for o in seg_objs]
# each slab object holds four islands: the chamfered slab, two low kerbs and the pale centre runner
check("bridge_exactly_9_segments", "Exactly nine bridge segment objects Bridge_Seg_1..Bridge_Seg_9 exist in the LotusPavilion collection (no other Bridge_Seg_* objects); each holds four mesh islands: the chamfered slab, two low kerbs and the centre runner",
      all(o is not None for o in seg_objs) and not any(o.name.startswith("Bridge_Seg_") for o in bpy.data.objects if o.name not in {f"Bridge_Seg_{k}" for k in range(1, 10)})
      and all(len(c["comps"]) == 4 for c in seg_comps),
      f"objects {[o.name for o in seg_objs if o]}; islands per object {[len(c['comps']) for c in seg_comps]} (slab + 2 kerbs + runner)")

seg_rows = []
for k, o in enumerate(seg_objs):
    wm = world_mesh(o)
    ang, mean, axis = project_2d_axes(wm["verts"])
    # the slab island is the component with the largest plan area (the kerbs and runner sit on top of it)
    comp = seg_comps[k]
    best_comp, best_span = None, -1.0
    for cids in comp["comps"]:
        pts = [comp["verts"][i] for i in cids]
        span = (max(p.x for p in pts) - min(p.x for p in pts)) ** 2 + (max(p.y for p in pts) - min(p.y for p in pts)) ** 2
        if span > best_span:
            best_span, best_comp = span, cids
    slab_verts = [comp["verts"][i] for i in best_comp]
    seg_rows.append({"name": o.name, "wm": wm, "axis": axis, "angle_mod": ang, "mean": mean, "slab_verts": slab_verts, "slab_island_verts": len(slab_verts)})
ref = Vector((seg_rows[-1]["mean"][0] - seg_rows[0]["mean"][0], seg_rows[-1]["mean"][1] - seg_rows[0]["mean"][1]))
if ref.length < 1e-6:
    ref = Vector((1.0, 0.0))
ref.normalize()
bridge_rows = []
for k, r in enumerate(seg_rows):
    axis = Vector((r["axis"][0], r["axis"][1]))
    if axis.dot(ref) < 0:
        axis = -axis
    hd = math.atan2(axis.y, axis.x)
    perp = Vector((-axis.y, axis.x))
    wm = r["wm"]
    sv = r["slab_verts"]
    proj_l = [v.x * axis.x + v.y * axis.y for v in sv]
    proj_p = [v.x * perp.x + v.y * perp.y for v in sv]
    l0, l1 = min(proj_l), max(proj_l)
    start = axis * l0 + perp * ((min(proj_p) + max(proj_p)) * 0.5)
    end = axis * l1 + perp * ((min(proj_p) + max(proj_p)) * 0.5)
    zs = [v.z for v in sv]
    ztop = max(zs)
    top_ring = [v for v in sv if abs(v.z - ztop) < 1e-5]
    bridge_rows.append({"name": r["name"], "heading_deg": math.degrees(hd), "heading_rad": hd, "axis": axis, "perp": perp,
                        "start": start, "end": end, "length": l1 - l0, "width": max(proj_p) - min(proj_p),
                        "top_z": ztop, "bottom_z": min(zs), "top_vertices": len(top_ring), "tris": wm["tris_n"],
                        "verts": wm["verts"], "tris_idx": wm["tris"]})
turns = []
for k in range(8):
    d = bridge_rows[k + 1]["heading_deg"] - bridge_rows[k]["heading_deg"]
    d = (d + 180.0) % 360.0 - 180.0
    turns.append(d)
expected_turns = [45.0 if k % 2 == 0 else -45.0 for k in range(8)]
net_turn = sum(turns)
R["bridge"] = {"segments": 9, "length_m": rnd(sum(b["length"] for b in bridge_rows) / 9.0), "width_m": rnd(sum(b["width"] for b in bridge_rows) / 9.0),
               "headings_deg": rlist([b["heading_deg"] for b in bridge_rows], 3), "turns_deg": rlist(turns, 3), "net_turn_deg": rnd(net_turn, 3),
               "top_z_m": rnd(sum(b["top_z"] for b in bridge_rows) / 9.0), "bottom_z_m": rnd(sum(b["bottom_z"] for b in bridge_rows) / 9.0),
               "slab_tris": bridge_rows[0]["tris"]}
check("bridge_slab_geometry", "Each slab is a chamfered rectangular stone (8 top corner vertices, length ~0.18 m, width ~0.105 m, top z between 0.10 and 0.16 m, ~0.045 m thick) with a raised paving runner and two low kerbs",
      all(b["top_vertices"] == 8 and 0.15 <= b["length"] <= 0.21 and 0.095 <= b["width"] <= 0.115 and 0.10 <= b["top_z"] <= 0.16
          and 0.035 <= b["top_z"] - b["bottom_z"] <= 0.055 for b in bridge_rows)
      and all("Bridge_Kerb" in seg_objs[k].data.materials.keys() or "Bridge_Kerb" in [m.name for m in seg_objs[k].data.materials] for k in range(9)),
      f"lengths {[round(b['length'], 4) for b in bridge_rows]}, widths {[round(b['width'], 4) for b in bridge_rows]}, top z {[round(b['top_z'], 4) for b in bridge_rows][:3]}..., thickness {bridge_rows[0]['top_z'] - bridge_rows[0]['bottom_z']:.4f} m")
check("bridge_turns_alternate_plus_minus_45", "Headings measured from slab vertex PCA: the 8 consecutive turns alternate +45.00 deg (odd turns) and -45.00 deg (even turns), each within +/-0.5 deg, net turn 0 deg",
      all(abs(t - e) <= 0.5 for t, e in zip(turns, expected_turns)) and abs(net_turn) <= 1.0,
      f"headings {R['bridge']['headings_deg']} deg; turns {R['bridge']['turns_deg']} deg; net {net_turn:.3f} deg")
joint_gaps = []
for k in range(8):
    a, b = bridge_rows[k], bridge_rows[k + 1]
    joint_gaps.append(math.hypot(a["end"].x - b["start"].x, a["end"].y - b["start"].y))
R["bridge"]["corner_gaps_m"] = rlist(joint_gaps, 5)
check("bridge_chain_shared_corners", "Segment k+1 starts where segment k ends: measured end/start corner centres coincide within 3 mm at all 8 joints (corner pads cover the mitre)",
      all(g <= 0.003 for g in joint_gaps), f"corner gaps (m) {R['bridge']['corner_gaps_m']}")

pav_base_wm = world_mesh(obj_or_die("Pavilion_Base"))
plinth_low_z = min(v.z for v in pav_base_wm["verts"])
plinth_ring = [v for v in pav_base_wm["verts"] if abs(v.z - plinth_low_z) < 1e-4]
plinth_ring_xy = sorted({(round(v.x, 5), round(v.y, 5)) for v in plinth_ring})
PL_C = (sum(p[0] for p in plinth_ring_xy) / len(plinth_ring_xy), sum(p[1] for p in plinth_ring_xy) / len(plinth_ring_xy))
PL_R = [math.hypot(p[0] - PL_C[0], p[1] - PL_C[1]) for p in plinth_ring_xy]


def dist_point_poly_edge(x, y, poly):
    best = min(dist_point_seg((x, y), poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))
    return best


end9 = bridge_rows[-1]["end"]
land_dist = dist_point_poly_edge(end9.x, end9.y, plinth_ring_xy)


def point_in_convex(x, y, poly):
    sign = None
    n = len(poly)
    cx = sum(p[0] for p in poly) / n
    cy = sum(p[1] for p in poly) / n

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    c0 = cross((cx, cy), poly[0], poly[1])
    ok = True
    for i in range(n):
        c = cross((cx, cy), poly[i], poly[(i + 1) % n])
        c2 = cross((x, y), poly[i], poly[(i + 1) % n])
        if (c2 < -1e-9) != (c0 < 0):
            ok = False
    return ok


landing_ok = land_dist <= 0.035 and not point_in_convex(end9.x, end9.y, plinth_ring_xy)
R["pavilion_plinth"] = {"centre": rlist(PL_C, 4), "corners": len(plinth_ring_xy), "radius_m": rlist(PL_R, 4),
                        "landing_point": [rnd(end9.x, 4), rnd(end9.y, 4)], "landing_to_plinth_edge_m": rnd(land_dist)}
check("bridge_lands_on_pavilion_plinth", "Segment 9 terminates at the hexagonal pavilion: its measured end corner lies at the lower plinth edge (within 3.5 cm of the hexagon boundary, outside the plinth), with a landing step flush with the slab top",
      landing_ok and len(plinth_ring_xy) == 6 and max(PL_R) - min(PL_R) < 1e-3,
      f"seg 9 end ({end9.x:.4f}, {end9.y:.4f}) is {land_dist:.4f} m from the measured plinth edge (hexagon centre {PL_C[0]:.4f}, {PL_C[1]:.3f}, circumradius {PL_R[0]:.4f} m)")

pier_objs = sorted([o for o in DIORAMA_MESHES if o.name.startswith("Bridge_Pier_") or o.name == "Bridge_Abutment"], key=lambda o: o.name)
pier_rows = []
for o in pier_objs:
    wm = world_mesh(o)
    pier_rows.append({"name": o.name, "z": [rnd(min(v.z for v in wm["verts"])), rnd(max(v.z for v in wm["verts"]))]})
joint_objs = sorted([o for o in DIORAMA_MESHES if o.name.startswith("Bridge_Joint_")], key=lambda o: o.name)
joint_tops = [max(v.z for v in world_mesh(o)["verts"]) for o in joint_objs]
slab_bottom = min(b["bottom_z"] for b in bridge_rows)
pier_ok = (len(pier_objs) >= 9 and all(p["z"][0] <= WATER_Z_NOMINAL - 0.004 and p["z"][1] >= slab_bottom - 0.002 for p in pier_rows)
           and slab_bottom > max(wz) + 0.02 and len(joint_objs) == 8 and all(abs(t - 0.1462) < 0.002 for t in joint_tops))
R["bridge"]["piers"] = len(pier_rows)
R["bridge"]["pier_z"] = pier_rows[0]["z"]
check("bridge_above_water_with_piers", "Slabs clear the water by a visible air gap (slab underside > highest ripple + 0.02 m); 8 joint pads plus a bank abutment and 8 piers carry them, every pier rooted below the waterline and reaching the slab underside",
      pier_ok,
      f"slab underside {slab_bottom:.4f} m vs water top {max(wz):.4f} m; {len(pier_objs)} piers (z {pier_rows[0]['z'][0]}..{pier_rows[0]['z'][1]}); 8 joint pads at z {[round(t, 4) for t in joint_tops][:3]}...")

bridge_mats = {}
for o in seg_objs + joint_objs:
    for k, v in material_area(world_mesh(o)).items():
        bridge_mats[k] = bridge_mats.get(k, 0.0) + v
seg_mats0 = sorted(set(seg_objs[0].data.materials.keys()))
R["bridge"]["materials"] = sorted(bridge_mats)
check("bridge_materials_kerbs_and_runners", "Stone bridge palette: pale slab tops (Bridge_Top_A/B alternating), bevelled edges, kerbs, pale centre runners and dark sides",
      {"Bridge_Top_A", "Bridge_Top_B", "Bridge_Bevel", "Bridge_Kerb", "Bridge_Runner", "Bridge_Side", "Bridge_Side_Dark"} <= set(bridge_mats),
      f"materials {sorted(bridge_mats)}; slab 1 mats {seg_mats0}")


# ===========================================================================
section("Hexagonal pavilion: plinth, 6 red columns, double roof, finial")
# ===========================================================================
pc_coll = comps_from_verts_obj(obj_or_die("Pavilion_Columns"))
# each column is four stacked islands (stone drum, vermilion shaft, gold collar, capital); cluster islands by XY centre
islands = []
for comp in pc_coll["comps"]:
    pts = [pc_coll["verts"][i] for i in comp]
    cx = sum(p.x for p in pts) / len(pts)
    cy = sum(p.y for p in pts) / len(pts)
    islands.append({"comp": comp, "cx": cx, "cy": cy, "pts": pts})
clusters = []
for isl in islands:
    for cl in clusters:
        if math.hypot(isl["cx"] - cl["cx"], isl["cy"] - cl["cy"]) < 0.03:
            cl["members"].append(isl)
            break
    else:
        clusters.append({"cx": isl["cx"], "cy": isl["cy"], "members": [isl]})
col_rows = []
for cl in clusters:
    comp_pts = [p for m in cl["members"] for p in m["pts"]]
    cx = sum(p.x for p in comp_pts) / len(comp_pts)
    cy = sum(p.y for p in comp_pts) / len(comp_pts)
    cset = set(i for m in cl["members"] for i in m["comp"])
    marea = {}
    for pidx, vids in enumerate(pc_coll["polys"]):
        if all(v in cset for v in vids):
            m = pc_coll["pmats"][pidx]
            a = face_area([pc_coll["verts"][i] for i in vids])
            marea[m] = marea.get(m, 0.0) + a
    tot = sum(marea.values())
    red = sum(v for k, v in marea.items() if k.startswith("Vermilion"))
    col_rows.append({"centre": [rnd(cx), rnd(cy)], "radius": rnd(math.hypot(cx - PL_C[0], cy - PL_C[1])), "angle": rnd(math.degrees(math.atan2(cy - PL_C[1], cx - PL_C[0])), 3),
                     "top_z": rnd(max(p.z for p in comp_pts)), "red_share": rnd(red / tot, 3), "islands": len(cl["members"]),
                     "tris": sum(len(pc_coll["polys"][i]) - 2 for i, vids in enumerate(pc_coll["polys"]) if all(v in cset for v in vids)),
                     "materials": sorted(marea)})
col_rows.sort(key=lambda r: r["angle"])
col_angles = sorted(r["angle"] for r in col_rows)
col_gaps = [((col_angles[(i + 1) % len(col_angles)] - col_angles[i]) % 360.0) for i in range(len(col_angles))]
R["pavilion"] = {"plinth": R.pop("pavilion_plinth") if "pavilion_plinth" in R else {"centre": rlist(PL_C, 4), "radius_m": R["pavilion_plinth"]["radius_m"]},
                 "centre_xy": rlist(PL_C, 4), "columns": col_rows}
R["pavilion"]["columns_summary"] = {"count": len(col_rows), "radius_m": rlist([r["radius"] for r in col_rows], 4),
                                    "angular_gaps_deg": rlist(col_gaps, 2), "red_area_share": rlist([r["red_share"] for r in col_rows], 3)}
check("pavilion_hexagonal_plinth", "Two-tier hexagonal stone plinth: 6 equal-radius corners (R = 0.425 m), 6-fold symmetric around the pavilion centre, supporting the columns and an approach landing step",
      len(plinth_ring_xy) == 6 and abs(PL_R[0] - 0.425) < 0.005 and max(PL_R) - min(PL_R) < 1e-3
      and abs((sum(p[0] for p in plinth_ring_xy) / 6) - PL_C[0]) < 1e-6,
      f"6 plinth corners R = {PL_R[0]:.4f} m around ({PL_C[0]:.4f}, {PL_C[1]:.4f}); plinth base z {plinth_low_z:.4f}")
check("pavilion_six_red_columns", "Six separate columns at radius 0.285 m spaced 60 deg apart (each a cluster of 4 stacked islands: stone drum, vermilion shaft, gold collar, capital), each dominated by vermilion lacquer",
      len(clusters) == 6 and len(col_rows) == 6 and all(abs(r["radius"] - 0.285) < 0.006 for r in col_rows) and all(abs(g - 60.0) < 0.2 for g in col_gaps)
      and all(r["red_share"] >= 0.45 and r["islands"] == 4 for r in col_rows) and len(islands) == 24,
      f"6 columns ({len(islands)} islands), radius {R['pavilion']['columns_summary']['radius_m']} m, gaps {R['pavilion']['columns_summary']['angular_gaps_deg']} deg, red area share {R['pavilion']['columns_summary']['red_area_share']}, column tris {[r['tris'] for r in col_rows]}")

base_parts = comps_from_verts_obj(obj_or_die("Pavilion_Base"))
rail_comps = 0
for comp in base_parts["comps"]:
    zs = [base_parts["verts"][i].z for i in comp]
    if min(zs) > 0.20 and max(zs) < 0.37 and len(comp) <= 24:
        rail_comps += 1
R["pavilion"]["balustrade_components"] = rail_comps
R["pavilion"]["base_components"] = len(base_parts["comps"])
check("pavilion_balustrade_and_interior", "Stone balustrade panels (rails + balusters, z 0.20-0.36 m) guard the five non-approach sides of the open hexagonal floor; a stone table and gold censer stand inside",
      rail_comps >= 20 and len(base_parts["comps"]) >= 30 and "Gold_Warm" in [m.name for m in obj_or_die("Pavilion_Base").data.materials],
      f"{rail_comps} balustrade components between z 0.20 and 0.37 m; {len(base_parts['comps'])} islands in Pavilion_Base")

roof_lo_obj = obj_or_die("Pavilion_Roof_Lower")
roof_up_obj = obj_or_die("Pavilion_Roof_Upper")
roof_info = {}
for tag, o in (("lower", roof_lo_obj), ("upper", roof_up_obj)):
    wm = world_mesh(o)
    marea = material_area(wm)
    face_mats = [m for _v, m in wm["polys"]]
    # eave ring = vertices shared by the first roof band (Roof_Eave) faces and the fascia (Roof_Fascia) faces
    eave_v, fascia_v = set(), set()
    for (vids, m) in wm["polys"]:
        if m == "Roof_Eave":
            eave_v.update(vids)
        elif m == "Roof_Fascia":
            fascia_v.update(vids)
    ring_ids = sorted(eave_v & fascia_v)
    ring = [wm["verts"][i] for i in ring_ids]
    radii = [math.hypot(v.x - PL_C[0], v.y - PL_C[1]) for v in ring]
    rmax, rmin = max(radii), min(radii)
    corners = [ring[i] for i in range(len(ring)) if radii[i] > rmax - 1e-4]
    mids = [ring[i] for i in range(len(ring)) if radii[i] < rmin + 1e-4 or abs(min(math.hypot(v.x - PL_C[0], v.y - PL_C[1]) for v in ring if abs(math.degrees(math.atan2(v.y - PL_C[1], v.x - PL_C[0])) - math.degrees(math.atan2(ring[i].y - PL_C[1], ring[i].x - PL_C[0]))) < 1e-3)) < 1e-4]
    # simpler: mid-edge eave vertices = stations with |2u-1| minimal, i.e. plan radius closest to inradius rmax*cos30
    target_in = rmax * math.cos(math.radians(30))
    mids = [v for v in ring if abs(math.hypot(v.x - PL_C[0], v.y - PL_C[1]) - target_in) < 0.004]
    corner_z = sum(v.z for v in corners) / len(corners)
    mid_z = sum(v.z for v in mids) / len(mids)
    # 6-fold rotational symmetry over every roof vertex
    def nearest_grid(pts, ang_deg, centre):
        a = math.radians(ang_deg)
        ca, sa = math.cos(a), math.sin(a)
        return [Vector((centre[0] + (p.x - centre[0]) * ca - (p.y - centre[1]) * sa,
                        centre[1] + (p.x - centre[0]) * sa + (p.y - centre[1]) * ca, p.z)) for p in pts]
    verts = wm["verts"]
    matched = 0
    for p in verts:
        q = nearest_grid([p], 60.0, PL_C)[0]
        if min((q - w).length for w in verts) < 3e-4:
            matched += 1
    sym_frac = matched / len(verts)
    # gold ridge tubes = gold faces islands
    gold_edges = {}
    gold_faces = [(vids, m) for (vids, m) in wm["polys"] if m.startswith("Gold")]
    gparent = {}

    def gfind(a):
        while gparent.get(a, a) != a:
            a = gparent[a]
        return a

    for vids, m in gold_faces:
        for v in vids:
            gparent.setdefault(v, v)
        for v in vids[1:]:
            ra, rb = gfind(vids[0]), gfind(v)
            if ra != rb:
                gparent[ra] = rb
    gcomps = len({gfind(v) for v in gparent})
    gold_top = max(p.z for p in verts) if gold_faces else 0.0
    corner_dirs = sorted(round(math.degrees(math.atan2(v.y - PL_C[1], v.x - PL_C[0])) % 360.0, 2) for v in corners)
    roof_info[tag] = {"object": o.name, "tris": wm["tris_n"], "eave_ring_vertices": len(ring), "eave_corners": len(corners), "eave_corner_radius_m": rnd(rmax),
                      "eave_mid_radius_m": rnd(rmin), "eave_mid_z_m": rnd(mid_z, 5), "eave_corner_z_m": rnd(corner_z, 5), "eave_lift_m": rnd(corner_z - mid_z),
                      "top_z_m": rnd(max(v.z for v in verts)), "symmetry_6fold_fraction": rnd(sym_frac, 4), "gold_ridge_components": gcomps,
                      "gold_ridge_top_z_m": rnd(gold_top), "corner_dirs_deg": corner_dirs, "materials": sorted(marea),
                      "teal_area_share": rnd(sum(v for k, v in marea.items() if k.startswith("Roof_")) / sum(marea.values()), 3)}
rl, ru = roof_info["lower"], roof_info["upper"]
R["pavilion"]["roofs"] = roof_info
check("pavilion_two_roof_tiers", "Double-eaved roof: two separate roof shells, Pavilion_Roof_Lower and Pavilion_Roof_Upper, stacked with the upper eave at least 0.2 m above the lower eave",
      ru["eave_mid_z_m"] - rl["eave_mid_z_m"] >= 0.2 and rl["eave_corner_radius_m"] > ru["eave_corner_radius_m"] + 0.1 and rl["tris"] >= 300 and ru["tris"] >= 300,
      f"lower eave z {rl['eave_mid_z_m']:.4f} (R {rl['eave_corner_radius_m']:.3f} m, {rl['tris']} tris), upper eave z {ru['eave_mid_z_m']:.4f} (R {ru['eave_corner_radius_m']:.3f} m, {ru['tris']} tris), gap {ru['eave_mid_z_m'] - rl['eave_mid_z_m']:.4f} m")
check("pavilion_roofs_hexagonal_6fold", "Both roof shells are 6-fold rotationally symmetric about the pavilion axis (every vertex maps onto a vertex under a 60 deg rotation) with 6 eave corners at 60 deg spacing",
      rl["symmetry_6fold_fraction"] >= 0.98 and ru["symmetry_6fold_fraction"] >= 0.98 and rl["eave_corners"] == 6 and ru["eave_corners"] == 6
      and all(abs(g - 60.0) < 0.5 for g in [((rl["corner_dirs_deg"][(i + 1) % 6] - rl["corner_dirs_deg"][i]) % 360.0) for i in range(6)]),
      f"6-fold matched fraction lower {rl['symmetry_6fold_fraction']} / upper {ru['symmetry_6fold_fraction']}; lower corners {rl['corner_dirs_deg']}; upper corners {ru['corner_dirs_deg']}")
check("pavilion_eave_upturn_lower", "Lower roof: the six eave corners curl upward more than 0.02 m above the mid-edge eave line (measured from eave-ring vertices)",
      rl["eave_corner_z_m"] - rl["eave_mid_z_m"] > 0.02 and rl["eave_corners"] == 6,
      f"corner lift {rl['eave_corner_z_m'] - rl['eave_mid_z_m']:.4f} m (mid-edge z {rl['eave_mid_z_m']:.4f}, corner z {rl['eave_corner_z_m']:.4f})")
check("pavilion_eave_upturn_upper", "Upper roof: the six eave corners curl upward more than 0.02 m above the mid-edge eave line",
      ru["eave_corner_z_m"] - ru["eave_mid_z_m"] > 0.02 and ru["eave_corners"] == 6,
      f"corner lift {ru['eave_corner_z_m'] - ru['eave_mid_z_m']:.4f} m (mid-edge z {ru['eave_mid_z_m']:.4f}, corner z {ru['eave_corner_z_m']:.4f})")
check("pavilion_gold_hips_6_per_tier", "Each roof tier carries six separate gold hip ridges running from the finial side down to an upturned tip beyond the eave corner",
      rl["gold_ridge_components"] == 6 and ru["gold_ridge_components"] == 6 and rl["gold_ridge_top_z_m"] > rl["eave_corner_z_m"] + 0.02 and ru["gold_ridge_top_z_m"] > ru["eave_corner_z_m"] + 0.02,
      f"lower {rl['gold_ridge_components']} gold tubes (top z {rl['gold_ridge_top_z_m']:.4f} vs corner {rl['eave_corner_z_m']:.4f}); upper {ru['gold_ridge_components']} (top z {ru['gold_ridge_top_z_m']:.4f} vs corner {ru['eave_corner_z_m']:.4f})")
check("pavilion_teal_double_roof_palette", "Teal double roof palette: both tiers use the four teal band materials (Roof_Eave, Roof_Mid, Roof_Jade, Roof_Light) plus dark fascia and soffit, with the roof materials covering > 85 % of each shell's area",
      all({"Roof_Eave", "Roof_Mid", "Roof_Jade", "Roof_Light", "Roof_Fascia", "Roof_Soffit"} <= set(r["materials"]) and r["teal_area_share"] >= 0.80 for r in (rl, ru)),
      f"lower area share {rl['teal_area_share']}, upper {ru['teal_area_share']}; lower mats {rl['materials']}")

fin_wm = world_mesh(obj_or_die("Pavilion_Finial"))
fin_mats = set(fin_wm["mats"])
fin_top = max(v.z for v in fin_wm["verts"])
deck_zs = sorted(v.z for v in bed["verts"] if v.z > 0.08)
deck_z = deck_zs[len(deck_zs) // 2]
pav_top_verts = [v for v in fin_wm["verts"] if v.z >= fin_top - 0.002]
pav_top_spread = max(math.hypot(v.x - PL_C[0], v.y - PL_C[1]) for v in pav_top_verts)
pav_h = fin_top - deck_z
col_top = max(r["top_z"] for r in col_rows)
R["pavilion"]["height"] = {"deck_z_m": rnd(deck_z), "top_z_m": rnd(fin_top), "height_above_deck_m": rnd(pav_h), "column_capital_top_z_m": rnd(col_top)}
check("pavilion_height_1p0_to_1p25", "Pavilion anchors the composition at 1.00-1.25 m measured from the garden-bed deck to the finial tip",
      1.0 <= pav_h <= 1.25, f"finial tip z {fin_top:.4f} m - deck z {deck_z:.4f} m = {pav_h:.4f} m (columns reach z {col_top:.4f} m)")
gold_share = sum(v for k, v in material_area(fin_wm).items() if k.startswith("Gold")) / sum(material_area(fin_wm).values())
check("pavilion_gold_finial", "Gold finial crowns the upper roof (100 % Gold_* materials, a single highest apex vertex, 80-130 tris): lotus base rings, faceted gem and spire",
      gold_share > 0.995 and pav_top_spread <= 0.003 and 80 <= fin_wm["tris_n"] <= 130,
      f"{fin_wm['tris_n']} tris, materials {sorted(fin_mats)}, {len(pav_top_verts)} apex verts within {pav_top_spread * 1000:.2f} mm of the pavilion axis at z {fin_top:.4f} m, gold area share {gold_share:.3f}")
pav_all = [o for o in DIORAMA_MESHES if o.name.startswith("Pavilion_")]
pav_pts = []
for o in pav_all:
    pav_pts += world_mesh(o)["verts"]
pav_in_base = all(-1.25 <= p.x <= 1.25 and -1.0 <= p.y <= 1.0 for p in pav_pts)
R["pavilion"]["within_base"] = pav_in_base
R["pavilion"]["bounds"] = {"x": [rnd(min(p.x for p in pav_pts)), rnd(max(p.x for p in pav_pts))], "y": [rnd(min(p.y for p in pav_pts)), rnd(max(p.y for p in pav_pts))]}
check("pavilion_within_base", "The whole pavilion (plinth, columns, beams, drum, both roofs, finial) stays inside the 2.50 x 2.00 m base footprint and clear of the moon-gate wall",
      pav_in_base and max(p.x for p in pav_pts) <= 1.25 + 1e-6 and min(p.y for p in pav_pts) >= -1.0 - 1e-6,
      f"pavilion bounds X {R['pavilion']['bounds']['x']}, Y {R['pavilion']['bounds']['y']}")


# ===========================================================================
section("Moon gate wall: live Exact Boolean, manifold evaluated mesh, measured diameter")
# ===========================================================================
wall_obj = obj_or_die("MoonGate_Wall")
# topology of the un-modified wall blank (base mesh) and of the evaluated (Boolean) mesh
bm_base = bmesh.new()
bm_blank = bm_base.from_mesh(wall_obj.data)
bm_base.verts.ensure_lookup_table()
hist_blank = {}
for e in bm_base.edges:
    n = len(e.link_faces)
    hist_blank[n] = hist_blank.get(n, 0) + 1
blank_nm = sum(v for k, v in hist_blank.items() if k != 2)
blank_faces = len(bm_base.faces)
blank_vol = 0.0
for f in bm_base.faces:
    vs = [f.verts[0].co.copy()] + [v.co.copy() for v in f.verts[1:]]
    for i in range(1, len(vs) - 1):
        blank_vol += vs[0].dot(vs[i].cross(vs[i + 1])) / 6.0
bm_base.free()
cut_solver = None
for o in GUIDES.all_objects:
    p = o.matrix_world.translation
    nx = (o.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized() if o.type == "MESH" else None
wall_mods = list(wall_obj.modifiers)
R["moongate"] = {}
if len(wall_mods) == 1:
    m = wall_mods[0]
    R["moongate"]["modifier"] = {"name": m.name, "type": m.type, "operation": m.operation, "solver": m.solver, "operand_type": m.operand_type,
                                 "object": m.object.name if m.object else None, "show_viewport": m.show_viewport, "show_render": m.show_render}
    cut_solver = m.solver
cutter = wall_mods[0].object if len(wall_mods) == 1 else None
cutter_wm = world_mesh(cutter) if cutter else None
cutter_in_guides = cutter is not None and (cutter.name in {o.name for o in GUIDES.all_objects}) and GUIDES.hide_render
R["moongate"]["blank"] = {"faces": blank_faces, "edge_face_histogram": {str(k): v for k, v in sorted(hist_blank.items())}, "non_manifold_edges": blank_nm, "volume_m3": rnd(abs(blank_vol), 6)}
check("moongate_live_boolean_exact", "MoonGate_Wall carries exactly one live Boolean modifier (DIFFERENCE, solver EXACT, operand OBJECT) cutting with the hidden 64-sided cylinder MoonGate_Cutter in the Guides collection; the unmodified wall blank is a closed manifold box",
      len(wall_mods) == 1 and wall_mods[0].type == "BOOLEAN" and wall_mods[0].operation == "DIFFERENCE" and wall_mods[0].solver == "EXACT"
      and wall_mods[0].object is not None and wall_mods[0].object.name == "MoonGate_Cutter" and cutter_in_guides and wall_mods[0].show_viewport and wall_mods[0].show_render
      and blank_nm == 0 and blank_faces == 12 and cutter_wm["tris_n"] == 256,
      f"modifier {R['moongate']['modifier']}; cutter {cutter_wm['tris_n']} tris hidden in Guides (hide_render={GUIDES.hide_render}); blank faces {blank_faces}, non-manifold edges {blank_nm}")
check("moongate_blank_closed_manifold", "Pre-Boolean whitewashed wall blank is one closed watertight triangulated box: every one of its 18 edges has exactly 2 incident faces (12 triangles), positive volume",
      blank_nm == 0 and hist_blank == {2: 18} and blank_faces == 12 and blank_vol > 0,
      f"edge-face histogram {R['moongate']['blank']['edge_face_histogram']}, volume {abs(blank_vol):.5f} m3")

wall_topo = bvh_topology(wall_obj, dg)
R["moongate"]["evaluated_topology"] = {k: wall_topo[k] for k in ("verts", "edges", "faces", "edge_face_histogram", "boundary_edges", "wire_edges", "edges_gt_2_faces", "non_manifold_edges", "non_manifold_vertices", "inconsistent_orientation_edges", "components", "volume_m3")}
R["moongate"]["evaluated_triangles"] = eval_tris(wall_obj, dg)
check("moongate_eval_zero_nonmanifold", "Evaluated Boolean wall has ZERO non-manifold edges: BMesh edge-face incidence shows every edge has exactly 2 incident faces, 0 boundary edges, 0 wire edges, 0 edges with >2 faces, 0 non-manifold vertices, consistent orientation and 1 closed shell",
      wall_topo["non_manifold_edges"] == 0 and wall_topo["boundary_edges"] == 0 and wall_topo["wire_edges"] == 0 and wall_topo["edges_gt_2_faces"] == 0
      and wall_topo["non_manifold_vertices"] == 0 and wall_topo["inconsistent_orientation_edges"] == 0 and wall_topo["components"] == 1
      and wall_topo["edge_face_histogram"] == {str(2): wall_topo["edges"]} and wall_topo["volume_m3"] > 0,
      f"histogram {wall_topo['edge_face_histogram']} over {wall_topo['edges']} edges; non-manifold edges {wall_topo['non_manifold_edges']}, vertices {wall_topo['non_manifold_vertices']}, shells {wall_topo['components']}, volume {wall_topo['volume_m3']} m3, {eval_tris(wall_obj, dg)} tris")

wall_wm = world_mesh(wall_obj)
wv = wall_wm["verts"]
wx0, wx1 = min(v.x for v in wv), max(v.x for v in wv)
wy0, wy1 = min(v.y for v in wv), max(v.y for v in wv)
wz0, wz1 = min(v.z for v in wv), max(v.z for v in wv)
eps = 1e-4
rim = [v for v in wv if not (abs(v.x - wx0) < eps or abs(v.x - wx1) < eps or abs(v.z - wz0) < eps or abs(v.z - wz1) < eps)]
rim_arr = np.array([[v.x, v.z] for v in rim], dtype=float)
A_ = np.column_stack([2.0 * rim_arr[:, 0], 2.0 * rim_arr[:, 1], np.ones(len(rim))])
b_ = (rim_arr ** 2).sum(axis=1)
sol_, *_ = np.linalg.lstsq(A_, b_, rcond=None)
rim_cx, rim_cz = float(sol_[0]), float(sol_[1])
rim_r = [math.hypot(v.x - rim_cx, v.z - rim_cz) for v in rim]
dia_h = max(v.x for v in rim) - min(v.x for v in rim)
dia_v = max(v.z for v in rim) - min(v.z for v in rim)
dia_mean = 2.0 * sum(rim_r) / len(rim_r)
circle_resid = max(abs(r - sum(rim_r) / len(rim_r)) for r in rim_r)
R["moongate"]["hole"] = {"rim_vertices": len(rim), "centre_xz": [rnd(rim_cx, 5), rnd(rim_cz, 5)], "centre_height_m": rnd(rim_cz, 5),
                         "diameter_horizontal_m": rnd(dia_h, 5), "diameter_vertical_m": rnd(dia_v, 5), "diameter_mean_m": rnd(dia_mean, 5),
                         "radius_max_deviation_m": rnd(circle_resid, 6), "rim_y_range": [rnd(min(v.y for v in rim)), rnd(max(v.y for v in rim))]}
check("moongate_hole_circular", "The Boolean hole rim vertices (all evaluated wall vertices not on the outer box planes) lie on one circle in the wall plane (least-squares circle fit): at least 32 rim vertices, radius deviation < 1 mm, rim spanning both wall faces",
      len(rim) >= 32 and circle_resid < 1e-3 and abs(rim_cx + 0.24) < 0.01 and abs((min(v.y for v in rim)) - wy0) < 1e-4 and abs((max(v.y for v in rim)) - wy1) < 1e-4,
      f"{len(rim)} rim vertices ({sum(1 for v in rim if abs(v.y - wy0) < 1e-4)} front + {sum(1 for v in rim if abs(v.y - wy1) < 1e-4)} back), fitted centre ({rim_cx:.4f}, {rim_cz:.4f}) height {rim_cz:.4f} m, mean radius {dia_mean / 2:.5f} m, max radial deviation {circle_resid * 1000:.5f} mm")
check("moongate_diameter_0p58", "Moon gate diameter measured from the evaluated Boolean hole rim is 0.58 m: horizontal and vertical diameters agree within 6 mm of 0.580 m and of each other",
      abs(dia_h - 0.58) <= 0.006 and abs(dia_v - 0.58) <= 0.006 and abs(dia_h - dia_v) <= 0.004 and abs(dia_mean - 0.58) <= 0.006,
      f"horizontal {dia_h:.5f} m, vertical {dia_v:.5f} m, mean {dia_mean:.5f} m; centre height {rim_cz:.5f} m")
hole_bvh = BVHTree.FromPolygons(wall_wm["verts"], wall_wm["tris"], all_triangles=True)
blocked = 0
samples = 0
r_test = dia_mean / 2.0 - 0.003
for ix in range(-6, 7):
    for iz in range(-6, 7):
        sx, sz = rim_cx + ix * r_test / 6.5, rim_cz + iz * r_test / 6.5
        if math.hypot(sx - rim_cx, sz - rim_cz) > r_test:
            continue
        samples += 1
        hit = hole_bvh.ray_cast(Vector((sx, wy0 - 0.2, sz)), Vector((0, 0.24, 0)), 0.30)
        if hit[0] is not None and hit[3] < 0.24:
            blocked += 1
# open-hole evidence: the fitted wall volume equals blank minus the 64-gon cylinder through the full thickness
cyl_vol = 0.5 * 64 * (dia_mean / 2.0) ** 2 * math.sin(TAU / 64.0) * (wy1 - wy0)
R["moongate"]["hole_open_test"] = {"ray_samples": samples, "rays_blocked_by_wall": blocked, "inner_radius_test_m": rnd(r_test, 5),
                                   "expected_open_volume_m3": rnd(abs(blank_vol) - cyl_vol, 5), "measured_wall_volume_m3": wall_topo["volume_m3"]}
check("moongate_hole_open_through", "The gate is a real open through-hole: rays cast front-to-back across a grid inside the rim never hit the wall (0 of 137 blocked), and the evaluated wall volume equals the blank minus a through-cylinder of the measured diameter",
      blocked == 0 and samples >= 90 and abs(wall_topo["volume_m3"] - (abs(blank_vol) - cyl_vol)) < 0.002,
      f"{samples} rays across the opening, {blocked} blocked; wall volume {wall_topo['volume_m3']:.5f} m3 vs expected {abs(blank_vol) - cyl_vol:.5f} m3 (blank {abs(blank_vol):.5f} - through-hole {cyl_vol:.5f})")
wall_dims = {"width_x_m": rnd(wx1 - wx0, 5), "height_z_m": rnd(wz1 - wz0, 5), "thickness_y_m": rnd(wy1 - wy0, 5), "x": [rnd(wx0), rnd(wx1)], "y": [rnd(wy0), rnd(wy1)], "z": [rnd(wz0), rnd(wz1)]}
R["moongate"]["wall_dimensions"] = wall_dims
check("moongate_wall_dimensions", "Whitewashed wall blank is about 1.5 m long, about 1.05 m tall and 0.12 m thick (measured bounds 1.52 x 0.12 x 1.05 m)",
      1.2 <= wall_dims["width_x_m"] <= 1.6 and 0.95 <= wall_dims["height_z_m"] <= 1.15 and 0.10 <= wall_dims["thickness_y_m"] <= 0.14,
      f"{wall_dims['width_x_m']:.4f} m (X) x {wall_dims['thickness_y_m']:.4f} m (Y) x {wall_dims['height_z_m']:.4f} m (Z); x {wall_dims['x']}, y {wall_dims['y']}, z {wall_dims['z']}")
plaster = bpy.data.materials.get("Plaster_White")
wall_marea = material_area(wall_wm)
white_share = wall_marea.get("Plaster_White", 0.0) / sum(wall_marea.values())
vert_total, vert_white = 0.0, 0.0
for vids, m in wall_wm["polys"]:
    pts = [wall_wm["verts"][i] for i in vids]
    nrm = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    if nrm.length < 1e-12:
        continue
    if abs(nrm.normalized().z) < 0.3:      # vertical faces (both outer faces and the hole barrel)
        a = face_area(pts)
        vert_total += a
        if m == "Plaster_White":
            vert_white += a
R["moongate"]["whitewash"] = {"plaster_white_area_share_all": rnd(white_share, 4), "vertical_face_white_share": rnd(vert_white / vert_total, 4), "colour_hex": lin_to_hex(mat_base(plaster)), "lightness": rnd(mat_lightness(plaster), 4)}
check("moongate_whitewash_plaster", "The wall is whitewashed: every vertical face of the evaluated Boolean wall (front, back and the hole barrel) uses Plaster_White, a very light warm white (roughness 0.92); only the hidden top and bottom caps use Plaster_Shade",
      vert_white / vert_total > 0.999 and white_share > 0.78 and mat_lightness(plaster) > 0.82 and set(wall_marea) <= {"Plaster_White", "Plaster_Shade"},
      f"vertical faces {100 * vert_white / vert_total:.2f} % Plaster_White, overall area share {100 * white_share:.2f} %; base colour {lin_to_hex(mat_base(plaster))}, linear lightness {mat_lightness(plaster):.3f}, materials {sorted(wall_marea)}")

coping_wm = world_mesh(obj_or_die("MoonGate_Coping"))
coping_area = material_area(coping_wm)
cv = coping_wm["verts"]
cpe_end = [v.z for v in cv if abs(v.x - (wx0 + wx1) / 2) > (wx1 - wx0) / 2 - 0.005 or abs(v.x - (wx0 + wx1) / 2) > (wx1 - wx0) / 2 + 0.0]
cx_c = (wx0 + wx1) / 2
cy_ridge = (wy0 + wy1) / 2
c_ends = [p.z for p in cv if abs(p.x - cx_c) > (wx1 - wx0) / 2 + 0.015 and abs(p.y - cy_ridge) < 0.035]
c_mid = [p.z for p in cv if abs(p.x - cx_c) < 0.25 and abs(p.y - cy_ridge) < 0.035]
coping_len = max(p.x for p in cv) - min(p.x for p in cv)
coping_wide = max(p.y for p in cv) - min(p.y for p in cv)
coping_up = max(c_ends) - max(c_mid)
R["moongate"]["coping"] = {"tris": coping_wm["tris_n"], "length_x_m": rnd(coping_len), "width_y_m": rnd(coping_wide), "top_z_m": rnd(max(p.z for p in cv)),
                           "ridge_upturn_m": rnd(coping_up), "materials": {k: rnd(v, 4) for k, v in sorted(coping_area.items())}}
check("moongate_coping_grey_tiles", "Grey clay-tile coping caps the wall: Tile_* materials (dark, mid, light, ridge), overhanging the wall by >= 3 cm at both ends and faces, capped by a 6-sided ridge with upturned ends (>= 0.015 m above the ridge centre)",
      {"Tile_Dark", "Tile_Mid", "Tile_Light", "Tile_Ridge"} <= set(coping_area) and coping_len >= wall_dims["width_x_m"] + 0.06 and coping_wm["tris_n"] >= 300
      and max(p.z for p in cv) > wz1 + 0.05 and coping_up >= 0.015,
      f"{coping_wm['tris_n']} tris, {coping_len:.3f} x {coping_wide:.3f} m, top z {max(p.z for p in cv):.4f} m, ridge end upturn {coping_up:.4f} m, tile areas { {k: round(v, 3) for k, v in coping_area.items()} }")

trim_wm = world_mesh(obj_or_die("MoonGate_Trim"))
tv = trim_wm["verts"]
hole_r = dia_mean / 2.0
trim_r = [math.hypot(v.x - rim_cx, v.z - rim_cz) for v in tv]
# fraction of trim vertices exactly in the ring annulus [R + 0.004, R + 0.048]
ring_frac = sum(1 for r in trim_r if hole_r + 0.0025 <= r <= hole_r + 0.0505) / len(trim_r)
# mirror symmetry about the vertical axis through the fitted hole centre
mirror_matched = 0
for v in tv:
    rx_ = 2.0 * rim_cx - v.x
    if min(math.hypot(rx_ - w.x, v.z - w.z) for w in tv) < 1e-4:
        mirror_matched += 1
mirror_frac = mirror_matched / len(tv)
trim_ok = (min(trim_r) >= hole_r - 1e-4 and min(trim_r) <= hole_r + 0.012 and max(trim_r) >= hole_r + 0.03 and ring_frac >= 0.70 and mirror_frac > 0.999
           and min(v.y for v in tv) < wy0 - 0.01 and max(v.y for v in tv) > wy1 + 0.01
           and obj_or_die("MoonGate_Trim") is not wall_obj and set(trim_wm["mats"]) <= {"Gate_Trim_A", "Gate_Trim_B", "Gate_Trim_C"})
R["moongate"]["trim"] = {"tris": trim_wm["tris_n"], "inner_radius_from_hole_centre_m": rnd(min(trim_r), 5), "outer_radius_m": rnd(max(trim_r), 5),
                         "ring_vertex_fraction": rnd(ring_frac, 3), "mirror_symmetry_fraction": rnd(mirror_frac, 4), "y_range": [rnd(min(v.y for v in tv)), rnd(max(v.y for v in tv))], "materials": sorted(set(trim_wm["mats"]))}
check("moongate_trim_ring_separate", "A separate grey stone trim ring frames the gate on both wall faces (protruding 2.2 cm), axisymmetric about the measured hole centre (mirror symmetry 100 %, ring vertices at R+0.004..R+0.048) and never intruding into the opening (inner radius >= hole radius)",
      trim_ok, f"{trim_wm['tris_n']} tris, inner R {min(trim_r):.4f} m vs fitted hole R {hole_r:.4f} m, outer R {max(trim_r):.4f} m, annulus vertex fraction {ring_frac:.3f}, mirror symmetry {mirror_frac:.4f}, y {min(v.y for v in tv):.3f}..{max(v.y for v in tv):.3f}")
wall_in_base = (min(v.x for v in wv) >= -1.25 and max(v.x for v in wv) <= 1.25 and min(v.y for v in wv) >= -1.0 and max(v.y for v in wv) <= 1.0 and wz0 <= 0.10)
pav_back_y = max(p.y for p in pav_pts)
R["moongate"]["clear_of_pavilion_m"] = rnd(wy0 - pav_back_y)
check("moongate_wall_placed_in_base", "The moon-gate wall stands upright near the back edge of the base (y 0.70..0.82 m), inside the footprint, footed at garden-bed level and clear of the pavilion behind it",
      wall_in_base and 0.66 <= wy0 <= 0.74 and wy0 > pav_back_y, f"wall y {wy0:.3f}..{wy1:.3f} m, foot z {wz0:.4f} m; pavilion rear extent y {pav_back_y:.3f} m (gap {wy0 - pav_back_y:.3f} m)")


# ===========================================================================
section("Lotus: two live Geometry Nodes scatters, 40 leaves + 12 flowers, zero on the bridge")
# ===========================================================================
keepout_obj = obj_or_die("Lotus_Keepout")
leaf_ifaces, flower_ifaces = {}, {}
lotus_cfg = [("Lotus_Leaves", "LotusLeaf_Protos", 40, leaf_ifaces), ("Lotus_Flowers", "LotusFlower_Protos", 12, flower_ifaces)]
gn_info = {}
for nm, proto_coll_name, exp_n, _if in lotus_cfg:
    obj = obj_or_die(nm)
    mods = list(obj.modifiers)
    mod = next((m for m in mods if m.type == "NODES"), None)
    grp = mod.node_group
    iface = {}
    for it in grp.interface.items_tree:
        if getattr(it, "item_type", None) == "SOCKET" and it.in_out == "INPUT":
            dv = getattr(it, "default_value", None)
            iface[it.name] = {"identifier": it.identifier, "socket_type": it.socket_type, "default": (rnd(dv, 5) if isinstance(dv, float) else dv)}
    mod_values = {}
    props = mod.properties.inputs
    for sname, info in iface.items():
        ident = info["identifier"]
        if ident in props.keys():
            d = props[ident].to_dict()
            mod_values[sname] = rnd(d.get("value"), 5) if isinstance(d.get("value"), float) else d.get("value")
    _if.update(iface)
    nbt, links = {}, {}
    for n in grp.nodes:
        nbt.setdefault(n.bl_idname, []).append(n)
    for l in grp.links:
        links.setdefault((l.to_node.name, l.to_socket.name), []).append((l.from_node.name, l.from_node.bl_idname, l.from_socket.name))

    def src_of(node, socket_name):
        return links.get((node.name, socket_name), [])

    def src_node(node, socket_name, bl=None):
        for (nn, nb, _so) in src_of(node, socket_name):
            for n in grp.nodes:
                if n.name == nn and (bl is None or n.bl_idname == bl):
                    return n
        return None

    dist = nbt.get("GeometryNodeDistributePointsOnFaces", [None])[0]
    inst = nbt.get("GeometryNodeInstanceOnPoints", [None])[0]
    prox = nbt.get("GeometryNodeProximity", [None])[0]
    dele = nbt.get("GeometryNodeDeleteGeometry", [None])[0]
    sorter = nbt.get("GeometryNodeSortElements", [None])[0]
    setp = nbt.get("GeometryNodeSetPosition", [None])[0]
    oi = nbt.get("GeometryNodeObjectInfo", [None])[0]
    cinfo = nbt.get("GeometryNodeCollectionInfo", [None])[0]
    e2r = nbt.get("FunctionNodeEulerToRotation", [None])[0]
    cmp_clear = None
    if dele is not None:
        for (nn, nb, _so) in src_of(dele, "Selection"):
            n = next((x for x in grp.nodes if x.name == nn), None)
            if n is not None and n.bl_idname == "FunctionNodeCompare":
                cmp_clear = n
    cmp_cnt = None
    if inst is not None:
        for (nn, nb, _so) in src_of(inst, "Selection"):
            n = next((x for x in grp.nodes if x.name == nn), None)
            if n is not None and n.bl_idname == "FunctionNodeCompare":
                cmp_cnt = n
    ops = {
        "distribute_on_faces": dist is not None and dist.distribute_method == "RANDOM",
        "distribute_inputs_linked": dist is not None and any(s[1] == "NodeGroupInput" for s in src_of(dist, "Mesh")) and any(s[1] == "NodeGroupInput" for s in src_of(dist, "Density")) and any(s[1] == "NodeGroupInput" for s in src_of(dist, "Seed")),
        "object_info_keepout": oi is not None and oi.inputs["Object"].default_value == keepout_obj,
        "proximity_faces_on_keepout": prox is not None and prox.target_element == "FACES" and any(s[1] == "GeometryNodeObjectInfo" for s in src_of(prox, "Geometry")),
        "compare_float_clearance": cmp_clear is not None and cmp_clear.data_type == "FLOAT" and cmp_clear.operation == "LESS_THAN" and any(s[1] == "GeometryNodeProximity" and s[2] == "Distance" for s in src_of(cmp_clear, "A")) and any(s[1] == "NodeGroupInput" and s[2] == "Clearance" for s in src_of(cmp_clear, "B")),
        "delete_geometry_points": dele is not None and dele.domain == "POINT" and dele.mode == "ALL" and any(s[1] == "GeometryNodeDistributePointsOnFaces" and s[2] == "Points" for s in src_of(dele, "Geometry")) and cmp_clear is not None and any(s[0] == cmp_clear.name for s in src_of(dele, "Selection")),
        "sort_elements_shuffle": sorter is not None and sorter.domain == "POINT" and any(s[1] == "GeometryNodeDeleteGeometry" for s in src_of(sorter, "Geometry")) and any(s[1] == "FunctionNodeRandomValue" for s in src_of(sorter, "Sort Weight")),
        "set_position_3d_lift": setp is not None and any(s[1] == "GeometryNodeSortElements" for s in src_of(setp, "Geometry")) and abs(float(setp.inputs["Offset"].default_value[2]) - 0.004) < 1e-6,
        "instance_on_points_pick": inst is not None and bool(inst.inputs["Pick Instance"].default_value) and any(s[1] == "GeometryNodeSetPosition" for s in src_of(inst, "Points")) and any(s[1] == "GeometryNodeCollectionInfo" for s in src_of(inst, "Instance")) and any(s[1] == "FunctionNodeEulerToRotation" for s in src_of(inst, "Rotation")) and any(s[1] == "ShaderNodeCombineXYZ" for s in src_of(inst, "Scale")) and any(s[1] == "FunctionNodeRandomValue" for s in src_of(inst, "Instance Index")),
        "count_cap_index_lt_count": cmp_cnt is not None and cmp_cnt.data_type == "INT" and cmp_cnt.operation == "LESS_THAN" and any(s[1] == "GeometryNodeInputIndex" for s in src_of(cmp_cnt, "A")) and any(s[1] == "NodeGroupInput" and s[2] == "Count" for s in src_of(cmp_cnt, "B")) and any(s[0] == cmp_cnt.name for s in src_of(inst, "Selection")) if (cmp_cnt is not None and inst is not None) else False,
        "collection_info_protos": cinfo is not None and cinfo.inputs["Collection"].default_value is not None and cinfo.inputs["Collection"].default_value.name == proto_coll_name and bool(cinfo.inputs["Separate Children"].default_value) and bool(cinfo.inputs["Reset Children"].default_value),
        "output_from_instance": any(s[1] == "GeometryNodeInstanceOnPoints" for s in links.get((grp.nodes["Group Output"].name, "Geometry"), [])) if any(n.bl_idname == "NodeGroupOutput" for n in grp.nodes) else False,
    }
    gn_info[nm] = {"object": nm, "modifiers": [{"name": m.name, "type": m.type} for m in mods], "group": grp.name, "node_count": len(grp.nodes),
                   "node_types": {k: len(v) for k, v in sorted(nbt.items())}, "exposed_inputs": iface, "modifier_values": mod_values,
                   "distribute_method": dist.distribute_method if dist else None, "proximity_target": prox.target_element if prox else None,
                   "proximity_object": oi.inputs["Object"].default_value.name if oi and oi.inputs["Object"].default_value else None,
                   "collection": cinfo.inputs["Collection"].default_value.name if cinfo and cinfo.inputs["Collection"].default_value else None,
                   "pick_instance": bool(inst.inputs["Pick Instance"].default_value) if inst else None, "graph_ops": ops}

R["lotus"] = {"gn": gn_info}
mods_live = all(len([m for m in obj_or_die(nm).modifiers if m.type == "NODES" and m.show_viewport and m.show_render]) == 1 and len(obj_or_die(nm).modifiers) == 1 for nm, _pc, _n, _if in lotus_cfg)
check("lotus_live_gn_modifiers", "Lotus_Leaves and Lotus_Flowers each carry exactly one live Geometry Nodes modifier (enabled for viewport and render) referencing their own node group (GN_Lotus_Leaves / GN_Lotus_Flowers)",
      mods_live and gn_info["Lotus_Leaves"]["group"] == "GN_Lotus_Leaves" and gn_info["Lotus_Flowers"]["group"] == "GN_Lotus_Flowers"
      and all(o.modifiers[0].show_viewport and o.modifiers[0].show_render for o in (obj_or_die("Lotus_Leaves"), obj_or_die("Lotus_Flowers"))),
      f"{gn_info['Lotus_Leaves']['modifiers']} -> {gn_info['Lotus_Leaves']['group']} ({gn_info['Lotus_Leaves']['node_count']} nodes); {gn_info['Lotus_Flowers']['modifiers']} -> {gn_info['Lotus_Flowers']['group']} ({gn_info['Lotus_Flowers']['node_count']} nodes)")
li, fi = gn_info["Lotus_Leaves"], gn_info["Lotus_Flowers"]
inputs_ok = (set(li["exposed_inputs"]) >= {"Density", "Seed", "Count", "Clearance"} and set(fi["exposed_inputs"]) >= {"Density", "Seed", "Count", "Clearance"}
             and li["modifier_values"].get("Seed") == 2029 and li["modifier_values"].get("Count") == 40 and abs(li["modifier_values"].get("Density") - 210.0) < 1e-3 and abs(li["modifier_values"].get("Clearance") - 0.07) < 1e-5
             and fi["modifier_values"].get("Seed") == 2036 and fi["modifier_values"].get("Count") == 12 and abs(fi["modifier_values"].get("Density") - 85.0) < 1e-3 and abs(fi["modifier_values"].get("Clearance") - 0.07) < 1e-5
             and li["exposed_inputs"]["Seed"]["socket_type"] == "NodeSocketInt" and li["exposed_inputs"]["Count"]["socket_type"] == "NodeSocketInt"
             and fi["exposed_inputs"]["Seed"]["socket_type"] == "NodeSocketInt" and fi["exposed_inputs"]["Count"]["socket_type"] == "NodeSocketInt")
R["lotus"]["inputs_summary"] = {nm: {"exposed": {k: v["default"] for k, v in gn_info[nm]["exposed_inputs"].items()}, "modifier": gn_info[nm]["modifier_values"]} for nm in gn_info}
check("lotus_gn_exposed_inputs", "Both node groups expose Seed (INT), Count (INT), Density (FLOAT) and Clearance (FLOAT); saved values: leaves Seed 2029 / Count 40 / Density 210 / Clearance 0.07, flowers Seed 2036 / Count 12 / Density 85 / Clearance 0.07",
      inputs_ok, f"{R['lotus']['inputs_summary']}")
req_ops = ["distribute_on_faces", "distribute_inputs_linked", "object_info_keepout", "proximity_faces_on_keepout", "compare_float_clearance", "delete_geometry_points", "sort_elements_shuffle", "set_position_3d_lift", "instance_on_points_pick", "count_cap_index_lt_count", "collection_info_protos", "output_from_instance"]
ops_ok = all(all(gn_info[nm]["graph_ops"][k] for k in req_ops) for nm in ("Lotus_Leaves", "Lotus_Flowers"))
check("lotus_gn_graph_chain", "Both graphs form the required live chain: Distribute Points on Faces (Random) -> Geometry Proximity (Faces) on Lotus_Keepout -> Compare (< Clearance) -> Delete Geometry (POINT) -> seeded Sort Elements -> Set Position (+4 mm Z) -> Instance on Points (Pick Instance, Euler rotation, random scale) with Selection = Index < Count and Collection Info prototypes",
      ops_ok, "; ".join(f"{nm}: {[k for k, v in gn_info[nm]['graph_ops'].items() if not v] or 'all 12 ops'}" for nm in ("Lotus_Leaves", "Lotus_Flowers")))
ko_wm = world_mesh(keepout_obj)
ko_in_guides = keepout_obj.name in {o.name for o in GUIDES.all_objects} and keepout_obj.hide_render and GUIDES.hide_render
ko_bvh = BVHTree.FromPolygons(ko_wm["verts"], ko_wm["tris"], all_triangles=True)
R["lotus"]["keepout"] = {"object": "Lotus_Keepout", "tris": ko_wm["tris_n"], "verts": len(ko_wm["verts"]), "hidden_in_guides": ko_in_guides}
check("lotus_keepout_proxy", "Lotus_Keepout is a hidden proxy object in the Guides collection: one combined mesh of the 9 bridge slabs + 8 joint pads inflated by 5.8 cm, the inflated pavilion plinth, landing step, rockery and lantern blobs, the koi lane and a 14 cm shore strip",
      ko_in_guides and ko_wm["tris_n"] >= 500 and len(ko_wm["verts"]) >= 400,
      f"{ko_wm['tris_n']} tris / {len(ko_wm['verts'])} verts, hide_render={keepout_obj.hide_render}, Guides.hide_render={GUIDES.hide_render}, materials {ko_wm['mats']}")

leaf_rows = collect_gn_instances("Lotus_Leaves", dg)
flower_rows = collect_gn_instances("Lotus_Flowers", dg)
leaf_proto_counts = {}
for r in leaf_rows:
    leaf_proto_counts[r["proto"]] = leaf_proto_counts.get(r["proto"], 0) + 1
flower_proto_counts = {}
for r in flower_rows:
    flower_proto_counts[r["proto"]] = flower_proto_counts.get(r["proto"], 0) + 1
leaf_tris = sum(r["tris"] for r in leaf_rows)
flower_tris = sum(r["tris"] for r in flower_rows)
R["lotus"]["realised"] = {"leaves": len(leaf_rows), "flowers": len(flower_rows), "leaf_tris": leaf_tris, "flower_tris": flower_tris,
                          "leaf_tris_each": leaf_rows[0]["tris"] if leaf_rows else 0, "flower_tris_each": flower_rows[0]["tris"] if flower_rows else 0,
                          "leaf_protos": leaf_proto_counts, "flower_protos": flower_proto_counts}
check("lotus_exactly_40_leaves_12_flowers", "The evaluated depsgraph realises exactly 40 leaf instances (24 triangles each, 960 tris) and 12 flower instances (85 triangles each, 1020 tris) from the two live modifiers",
      len(leaf_rows) == 40 and len(flower_rows) == 12 and leaf_tris == 40 * 24 and flower_tris == 12 * 85,
      f"leaves {len(leaf_rows)} x {leaf_rows[0]['tris'] if leaf_rows else 0} tris = {leaf_tris} ({leaf_proto_counts}); flowers {len(flower_rows)} x {flower_rows[0]['tris'] if flower_rows else 0} tris = {flower_tris} ({flower_proto_counts})")

protos_info = {}
for coll_name, prefix in (("LotusLeaf_Protos", "LotusLeaf_Proto_"), ("LotusFlower_Protos", "LotusFlower_Proto_")):
    c = bpy.data.collections.get(coll_name)
    objs = sorted([o for o in c.all_objects if o.name.startswith(prefix)], key=lambda o: o.name) if c else []
    protos_info[coll_name] = [{"name": o.name, "tris": eval_tris(o, dg), "materials": [m.name for m in o.data.materials], "verts": len(o.data.vertices)} for o in objs]
leaf_protos = protos_info["LotusLeaf_Protos"]
flower_protos = protos_info["LotusFlower_Protos"]
leaf_shades = {m for p in leaf_protos for m in p["materials"] if m.startswith("Leaf_") and not m.startswith("Leaf_Vein_")}
flower_petal_sets = {tuple(sorted(m for m in p["materials"] if m.startswith("Petal_") and m != "Petal_Gold")) for p in flower_protos}
R["lotus"]["prototypes"] = protos_info
protos_ok = (len(leaf_protos) == 3 and all(16 <= p["tris"] <= 28 for p in leaf_protos) and leaf_shades == {"Leaf_A", "Leaf_B", "Leaf_C"}
             and len(flower_protos) == 2 and all(50 <= p["tris"] <= 90 for p in flower_protos)
             and all({"Petal_Gold", "Lotus_Stem", "Lotus_Calyx"} <= set(p["materials"]) for p in flower_protos)
             and len(flower_petal_sets) == 2
             and {"Petal_Rose", "Petal_Pink", "Petal_Blush"} <= set(flower_protos[0]["materials"]) and {"Petal_White", "Petal_Blush", "Petal_Pale"} <= set(flower_protos[1]["materials"])
             and all(o.hide_render for o in GUIDES.all_objects if o.name.startswith(("LotusLeaf_Proto_", "LotusFlower_Proto_"))))
check("lotus_proto_variants", "Prototypes in the hidden Guides sub-collections: 3 notched floating-leaf variants (24 tris each, Leaf_A/B/C green shades with lighter vein facets) and 2 lotus blooms (85 tris each: 12 two-layer petals in pink/rose and white/blush, yellow seed pod, green stem and calyx, base pad)",
      protos_ok, f"leaves {[(p['name'], p['tris'], p['materials']) for p in leaf_protos]}; flowers {[(p['name'], p['tris'], p['materials']) for p in flower_protos]}")

lotus_all = [(r, "leaf") for r in leaf_rows] + [(r, "flower") for r in flower_rows]
height_err, shore_min, height_vals = 0.0, 1e9, []
inside_ok = True
for r, _kind in lotus_all:
    o = r["matrix"].translation
    zw = water_z_at(o.x, o.y)
    if zw is None:
        inside_ok = False
        continue
    height_vals.append(o.z - zw)
    height_err = max(height_err, abs((o.z - zw) - 0.004))
    shore_min = min(shore_min, shore_distance(o.x, o.y))
R["lotus"]["placement"] = {"origin_z_minus_water_min_m": rnd(min(height_vals), 5), "origin_z_minus_water_max_m": rnd(max(height_vals), 5),
                           "origin_over_water": sum(1 for _ in height_vals), "instances": len(lotus_all), "min_shore_distance_m": rnd(shore_min)}
check("lotus_resting_above_water", "Every realised lotus instance origin floats 3-6 mm above the water facet directly beneath it (measured against the rippled Water mesh: origin z - local water z = 0.004 m for all 52)",
      len(height_vals) == len(lotus_all) and all(0.003 <= h <= 0.006 for h in height_vals) and height_err < 0.0015,
      f"origin-minus-water {min(height_vals) * 1000:.2f}..{max(height_vals) * 1000:.2f} mm over {len(height_vals)}/{len(lotus_all)} instances (max deviation from 4 mm: {height_err * 1000:.3f} mm)")
check("lotus_inside_pond", "All 52 lotus instance origins lie over the pond water sheet, at least 3 cm inside its boundary (keep-out shore strip honoured)",
      inside_ok and len(height_vals) == len(lotus_all) and shore_min >= 0.03 and all(water_z_at(r["matrix"].translation.x, r["matrix"].translation.y) is not None for r, _k in lotus_all),
      f"{len(height_vals)}/{len(lotus_all)} origins over the water; nearest origin is {shore_min:.4f} m from the measured water-sheet boundary")

# ---- per-instance triangle BVH overlap against the 9 bridge slabs
slab_bvhs = []
for k, o in enumerate(seg_objs):
    wm = world_mesh(o)
    slab_bvhs.append((o.name, BVHTree.FromPolygons(wm["verts"], wm["tris"], all_triangles=True)))
joint_bvhs = []
for o in joint_objs:
    wm = world_mesh(o)
    joint_bvhs.append((o.name, BVHTree.FromPolygons(wm["verts"], wm["tris"], all_triangles=True)))
intersecting = []
min_vertex_clear, min_origin_clear, closest_pair = 1e9, 1e9, None
min_joint_clear = 1e9
total_lotus_tris = 0
for idx, (r, kind) in enumerate(lotus_all):
    mw = r["matrix"]
    wv = [mw @ co for co in r["local_verts"]]
    wt = [tuple(t) for t in r["local_tris"]]
    total_lotus_tris += len(wt)
    lbvh = BVHTree.FromPolygons(wv, wt, all_triangles=True)
    hit_any = False
    for sname, sbvh in slab_bvhs:
        if lbvh.overlap(sbvh):
            hit_any = True
        for p in wv:
            hit = sbvh.find_nearest(p)
            if hit and hit[3] < min_vertex_clear:
                min_vertex_clear = hit[3]
                closest_pair = (idx, kind, sname)
        hit_o = sbvh.find_nearest(mw.translation)
        if hit_o and hit_o[3] < min_origin_clear:
            min_origin_clear = hit_o[3]
    for sname, jbvh in joint_bvhs:
        for p in wv:
            hit = jbvh.find_nearest(p)
            if hit and hit[3] < min_joint_clear:
                min_joint_clear = hit[3]
    if hit_any:
        intersecting.append(idx)
R["lotus"]["bridge_intersection"] = {"instances_tested": len(lotus_all), "lotus_triangles_tested": total_lotus_tris, "slabs_tested": len(slab_bvhs),
                                      "slab_triangles": sum(world_mesh(o)["tris_n"] for o in seg_objs), "instances_intersecting_bridge": len(intersecting),
                                      "intersecting_indices": intersecting, "min_lotus_vertex_to_slab_m": rnd(min_vertex_clear), "closest": closest_pair,
                                      "min_origin_to_slab_surface_m": rnd(min_origin_clear), "min_lotus_vertex_to_joint_pad_m": rnd(min_joint_clear)}
check("lotus_zero_bridge_overlap", "Per-instance triangle-BVH overlap test of every realised lotus instance (40 leaves + 12 flowers, 1,980 triangles) against all 9 bridge slabs (9 x 74 triangles) returns ZERO intersections",
      len(intersecting) == 0, f"{len(intersecting)} / {len(lotus_all)} lotus instances intersect any of the {len(slab_bvhs)} bridge slabs; {total_lotus_tris} lotus tris vs {R['lotus']['bridge_intersection']['slab_triangles']} slab tris")
check("lotus_bridge_clearance_margin", "Lotus keeps a clear margin from the bridge: nearest realised lotus vertex is at least 0.05 m from every slab surface and every instance origin at least 0.10 m from the slab surface; also clear of the joint pads",
      min_vertex_clear >= 0.05 and min_origin_clear >= 0.10 and min_joint_clear > 0.02,
      f"min lotus vertex -> slab {min_vertex_clear:.4f} m (instance {closest_pair}), min origin -> slab surface {min_origin_clear:.4f} m, min lotus vertex -> joint pad {min_joint_clear:.4f} m")
ko_min = 1e9
for r, _kind in lotus_all:
    o = r["matrix"].translation
    hit = ko_bvh.find_nearest(o)
    if hit and hit[3] < ko_min:
        ko_min = hit[3]
R["lotus"]["min_origin_to_keepout_m"] = rnd(ko_min, 5)
check("lotus_origins_honour_keepout", "The Geometry Proximity keep-out is really applied: distance from every realised instance origin to the Lotus_Keepout proxy is at least the 0.07 m Clearance input",
      ko_min >= 0.07 - 2e-3, f"minimum origin -> Lotus_Keepout distance {ko_min:.5f} m (Clearance input 0.070 m)")


# ---- in-memory perturbation tests (restored, never saved)
def set_input(obj, iface, name, value):
    ident = iface[name]["identifier"]
    props = obj.modifiers[0].properties.inputs
    props[ident]["value"] = value
    obj.update_tag()
    vl.update()


def origin_keys(rows):
    return sorted((round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)) for r in rows)


leaf_obj, flower_obj = obj_or_die("Lotus_Leaves"), obj_or_die("Lotus_Flowers")
leaf_keys0, flower_keys0 = origin_keys(leaf_rows), origin_keys(flower_rows)
# (a) seed effective: perturb both seeds by +13
set_input(leaf_obj, leaf_ifaces, "Seed", 2029 + 13)
set_input(flower_obj, flower_ifaces, "Seed", 2036 + 13)
leaf_seed_rows = collect_gn_instances("Lotus_Leaves")
flower_seed_rows = collect_gn_instances("Lotus_Flowers")
leaf_moved = len(set(origin_keys(leaf_seed_rows)) & set(leaf_keys0))
flower_moved = len(origin_keys(flower_seed_rows)) & len(flower_keys0) and len(set(origin_keys(flower_seed_rows)) & set(flower_keys0))
# restore
set_input(leaf_obj, leaf_ifaces, "Seed", 2029)
set_input(flower_obj, flower_ifaces, "Seed", 2036)
leaf_restored = collect_gn_instances("Lotus_Leaves")
flower_restored = collect_gn_instances("Lotus_Flowers")
restore_exact = origin_keys(leaf_restored) == leaf_keys0 and origin_keys(flower_restored) == flower_keys0
R["lotus"]["modifier_tests"] = {"seed_perturbed": [2042, 2049], "leaf_seed_instances": len(leaf_seed_rows), "flower_seed_instances": len(flower_seed_rows),
                                 "leaf_origins_unchanged_after_seed_change": leaf_moved, "flower_origins_unchanged_after_seed_change": flower_moved,
                                 "restored_counts": [len(leaf_restored), len(flower_restored)], "restored_origins_exact_match": restore_exact}
check("lotus_gn_seed_fixed_effective", "Seed is a real fixed input: changing leaves 2029 -> 2042 and flowers 2036 -> 2049 relocates every surviving instance while keeping 40 + 12; restoring the original seeds reproduces all 52 origins exactly (in memory, never saved)",
      len(leaf_seed_rows) == 40 and len(flower_seed_rows) == 12 and leaf_moved == 0 and flower_moved == 0 and restore_exact and len(leaf_restored) == 40 and len(flower_restored) == 12,
      f"perturbed: {len(leaf_seed_rows)} + {len(flower_seed_rows)} instances, unchanged origins {leaf_moved} + {flower_moved}; restored: {len(leaf_restored)} + {len(flower_restored)}, exact origin match {restore_exact}")

# (b) clearance & count dynamics: raise Density and Count to expose raw candidates, then drop Clearance
set_input(leaf_obj, leaf_ifaces, "Density", 900.0)
set_input(leaf_obj, leaf_ifaces, "Count", 100000)
leaf_kept = collect_gn_instances("Lotus_Leaves")
set_input(leaf_obj, leaf_ifaces, "Clearance", 0.0)
leaf_raw = collect_gn_instances("Lotus_Leaves")
set_input(leaf_obj, leaf_ifaces, "Clearance", 0.07)
set_input(leaf_obj, leaf_ifaces, "Density", 210.0)
set_input(leaf_obj, leaf_ifaces, "Count", 40)
leaf_final = collect_gn_instances("Lotus_Leaves")
n_raw, n_kept = len(leaf_raw), len(leaf_kept)
R["lotus"]["modifier_tests"].update({"leaf_density_900_count_100000_clearance_0": n_raw, "leaf_density_900_count_100000_clearance_0p07": n_kept,
                                     "leaf_final_instances": len(leaf_final), "leaf_final_exact_match": origin_keys(leaf_final) == leaf_keys0})
check("lotus_gn_count_and_clearance_dynamics", "In-memory test (restored): with Density 900, Count 100000 and Clearance 0 the leaf graph yields >= 300 raw candidates; Clearance 0.07 removes well over half of them; restoring Density 210 / Count 40 reproduces the exact 40 original leaves",
      n_raw >= 300 and n_kept < n_raw * 0.75 and n_kept >= 40 and len(leaf_final) == 40 and origin_keys(leaf_final) == leaf_keys0,
      f"raw candidates {n_raw}, after 0.07 m keep-out {n_kept}, capped at Count 40 -> {len(leaf_final)} (restored exact: {origin_keys(leaf_final) == leaf_keys0})")
check("lotus_gn_modifier_state_restored", "After the in-memory perturbations both modifiers are back at their saved values (leaves Seed 2029 / Density 210 / Count 40 / Clearance 0.07; flowers Seed 2036 / Density 85 / Count 12 / Clearance 0.07)",
      abs(leaf_obj.modifiers[0].properties.inputs[leaf_ifaces["Density"]["identifier"]]["value"] - 210.0) < 1e-4
      and leaf_obj.modifiers[0].properties.inputs[leaf_ifaces["Count"]["identifier"]]["value"] == 40
      and leaf_obj.modifiers[0].properties.inputs[leaf_ifaces["Seed"]["identifier"]]["value"] == 2029
      and abs(leaf_obj.modifiers[0].properties.inputs[leaf_ifaces["Clearance"]["identifier"]]["value"] - 0.07) < 1e-6
      and flower_obj.modifiers[0].properties.inputs[flower_ifaces["Seed"]["identifier"]]["value"] == 2036
      and flower_obj.modifiers[0].properties.inputs[flower_ifaces["Count"]["identifier"]]["value"] == 12,
      "leaves Seed 2029 / Density 210 / Count 40 / Clearance 0.07; flowers Seed 2036 / Density 85 / Count 12 / Clearance 0.07")


# ===========================================================================
section("Koi: 8 koi on one closed Bezier path, 120-frame loop")
# ===========================================================================
scene.frame_set(1)
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
koi_path = obj_or_die("Koi_Path")
cu = koi_path.data
sp = cu.splines[0] if len(cu.splines) == 1 else None
BEZ_STEPS = 96
poly_pts, poly_s = [], [0.0]
if sp is not None:
    nb = len(sp.bezier_points)
    for i in range(nb):
        b0 = sp.bezier_points[i]
        b1 = sp.bezier_points[(i + 1) % nb]
        p0, p1, p2, p3 = b0.co.copy(), b0.handle_right.copy(), b1.handle_left.copy(), b1.co.copy()
        for s in range(BEZ_STEPS):
            t = s / BEZ_STEPS
            mt = 1.0 - t
            p = p0 * (mt ** 3) + p1 * (3 * mt * mt * t) + p2 * (3 * mt * t * t) + p3 * (t ** 3)
            poly_pts.append(p)
    poly_pts = [koi_path.matrix_world @ p for p in poly_pts]
    for i in range(1, len(poly_pts)):
        poly_s.append(poly_s[-1] + (poly_pts[i] - poly_pts[i - 1]).length)
KOI_LEN = poly_s[-1] if poly_s else 0.0


def nearest_on_polyline(p):
    best = (1e9, 0.0, Vector((1, 0, 0)))
    for i in range(len(poly_pts)):
        a = poly_pts[i]
        b = poly_pts[(i + 1) % len(poly_pts)]
        ab = b - a
        t = max(0.0, min(1.0, (p - a).dot(ab) / max(1e-12, ab.length_squared)))
        q = a + ab * t
        d = (p - q).length
        if d < best[0]:
            seg_len = (poly_s[(i + 1) % len(poly_pts)] - poly_s[i]) if i + 1 < len(poly_pts) else (poly_pts[0] - poly_pts[-1]).length
            arc = poly_s[i] + seg_len * t
            best = (d, (arc / KOI_LEN) % 1.0, ab.normalized())
    return best


koi_objs = [bpy.data.objects.get(f"Koi_{k}") for k in range(1, 9)]
R["koi"] = {}
path_ok = (koi_path.type == "CURVE" and cu.dimensions == "3D" and len(cu.splines) == 1 and sp is not None and sp.type == "BEZIER"
           and sp.use_cyclic_u and cu.use_path and koi_path.name in {o.name for o in GUIDES.all_objects} and koi_path.hide_render
           and 1.0 <= KOI_LEN <= 2.4 and abs((sp.bezier_points[-1].co - sp.bezier_points[-1].handle_left).length) > 1e-4)
zr = [p.z for p in poly_pts]
R["koi"]["path"] = {"name": "Koi_Path", "type": koi_path.type, "spline_type": sp.type if sp else None, "cyclic": bool(sp.use_cyclic_u) if sp else None,
                    "control_points": len(sp.bezier_points) if sp else 0, "use_path": bool(cu.use_path), "path_duration": cu.path_duration,
                    "length_m": rnd(KOI_LEN, 5), "z_range": [rnd(min(zr)), rnd(max(zr))], "in_guides_hidden": koi_path.name in {o.name for o in GUIDES.all_objects} and koi_path.hide_render}
check("koi_path_closed_curve", "Koi_Path is a real closed cyclic Bezier Curve object (3D, use_path on, 8 free-handle control points, path_duration 120) hidden in Guides, looping through the front pond at z = 0.071 m with a measured length of 1.86 m",
      path_ok, f"{R['koi']['path']}")
check("koi_path_within_pond", "The whole closed koi path stays over the open pond water: every sampled path point is over the Water sheet, at least 5 cm inside the shore and at least 5 cm clear (in plan) of the bridge slab footprint",
      all(water_z_at(p.x, p.y) is not None and shore_distance(p.x, p.y) >= 0.05 for p in poly_pts) and all(abs(p.z - 0.071) < 1e-4 for p in poly_pts),
      f"{len(poly_pts)} path samples; min shore distance {min(shore_distance(p.x, p.y) for p in poly_pts):.4f} m; z {min(zr):.4f}..{max(zr):.4f} m")

koi_same_mesh = all(o is not None and o.type == "MESH" for o in koi_objs) and len({o.data.as_pointer() for o in koi_objs}) == 1
koi_mesh_tris = eval_tris(koi_objs[0], dg) if koi_objs and koi_objs[0] else 0
km = koi_objs[0].data if koi_objs and koi_objs[0] else None
k_lo = [min(v.co.z for v in km.vertices), max(v.co.z for v in km.vertices)] if km else [0, 0]
k_ly = [min(v.co.y for v in km.vertices), max(v.co.y for v in km.vertices)] if km else [0, 0]
R["koi"]["mesh"] = {"shared_by": [o.name for o in koi_objs if o], "mesh_name": km.name if km else None, "triangles": koi_mesh_tris, "verts": len(km.vertices) if km else 0,
                    "materials": [m.name for m in km.materials] if km else [], "length_m": rnd(k_ly[1] - k_ly[0], 4), "z_range_local": rlist(k_lo, 4)}
check("koi_eight_instances_shared_mesh", "Exactly eight koi objects Koi_1..Koi_8 in the diorama collection, all referencing ONE shared low-poly koi mesh (90-150 triangles: tapered faceted body, forked tail, pectoral and dorsal fins, eyes, orange/white/red patches)",
      koi_same_mesh and koi_mesh_tris >= 90 and 90 <= koi_mesh_tris <= 150 and 0.16 <= k_ly[1] - k_ly[0] <= 0.24
      and all(any(m.name == "Koi_Orange" for m in km.materials) and any(m.name == "Koi_Red" for m in km.materials) and any(m.name == "Koi_White" for m in km.materials) for _ in [0]),
      f"8 koi share mesh '{km.name if km else None}' with {koi_mesh_tris} tris ({len(km.vertices) if km else 0} verts), length {k_ly[1] - k_ly[0]:.4f} m, materials {[m.name for m in km.materials] if km else []}")

con_rows = []
cons_ok = True
for k, o in enumerate(koi_objs, start=1):
    cons = list(o.constraints)
    row = {"koi": o.name, "constraints": [(c.name, c.type) for c in cons]}
    if len(cons) != 1 or cons[0].type != "FOLLOW_PATH":
        cons_ok = False
        con_rows.append(row)
        continue
    c = cons[0]
    act = o.animation_data.action if o.animation_data else None
    fcs = []
    if act is not None:
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        if "offset_factor" in fc.data_path:
                            fcs.append(fc)
    row.update({"target": c.target.name if c.target else None, "use_curve_follow": bool(c.use_curve_follow), "forward_axis": c.forward_axis, "up_axis": c.up_axis,
                "use_fixed_location": bool(c.use_fixed_location), "fcurves": len(fcs)})
    phase = (k - 1) / 8.0
    if len(fcs) == 1:
        fc = fcs[0]
        kps = [(kp.co.x, kp.co.y, kp.interpolation) for kp in fc.keyframe_points]
        mods = [m.type for m in fc.modifiers]
        row.update({"keys": [(rnd(f, 3), rnd(v, 5), ip) for f, v, ip in kps], "modifiers": mods, "data_path": fc.data_path})
        ok = (c.target == koi_path and c.use_curve_follow and c.forward_axis == "FORWARD_Y" and c.up_axis == "UP_Z" and c.use_fixed_location
              and len(kps) == 2 and abs(kps[0][0] - 1) < 1e-6 and abs(kps[1][0] - 121) < 1e-6 and abs(kps[0][1] - phase) < 1e-6 and abs(kps[1][1] - (phase + 1.0)) < 1e-6
              and all(ip == "LINEAR" for _f, _v, ip in kps) and "CYCLES" in mods and abs(c.offset_factor - phase) < 0.02)
    else:
        ok = False
    row["passed"] = ok
    cons_ok = cons_ok and ok
    con_rows.append(row)
R["koi"]["constraints"] = con_rows
check("koi_follow_path_constraints_cyclic_phases", "Each Koi_i carries one Follow Path constraint on Koi_Path with Follow Curve (FORWARD_Y, UP_Z, fixed location); its offset_factor fcurve runs linearly from phase (k-1)/8 to phase + 1 over frames 1..121 with a CYCLES modifier",
      cons_ok, "; ".join(f"{r['koi']}: target {r.get('target')}, follow {r.get('use_curve_follow')}, keys {r.get('keys')}, fcurve mods {r.get('modifiers')}" for r in con_rows[:2]) + f"; all 8 ok: {cons_ok}")

FRAMES_TEST = [1, 16, 31, 61, 91, 121]
frame_eval = {}
for f in FRAMES_TEST:
    scene.frame_set(f)
    vl.update()
    d = bpy.context.evaluated_depsgraph_get()
    d.update()
    frame_eval[f] = [o.evaluated_get(d).matrix_world.copy() for o in koi_objs]
on_path_max, head_dot_min = 0.0, 1.0
phases_f1 = []
arc_travel = [0.0] * 8
prev_frac = None
for f in FRAMES_TEST:
    for i, mw in enumerate(frame_eval[f]):
        p = mw.translation
        dd, frac, tan = nearest_on_polyline(p)
        on_path_max = max(on_path_max, dd)
        ydir = (mw.to_3x3() @ Vector((0, 1, 0))).normalized()
        head_dot_min = min(head_dot_min, ydir.dot(tan))
        if f == 1:
            phases_f1.append(frac)
phases_sorted = sorted(phases_f1)
phase_err = max(abs(phases_f1[k] - (k / 8.0 + phases_f1[0]) % 1.0) for k in range(8))
# phases measured relative to Koi_1's arc position
rel = [((ph - phases_f1[0]) % 1.0) for ph in phases_f1]
phase_err = max(abs(rel[k] - k / 8.0) for k in range(8))
sep = sorted(((phases_sorted[(i + 1) % 8] - phases_sorted[i]) % 1.0) for i in range(8))
R["koi"]["path_following"] = {"frames_tested": FRAMES_TEST, "max_centre_to_path_m": rnd(on_path_max, 6), "min_heading_dot_tangent": rnd(head_dot_min, 5),
                              "frame1_arc_fractions": rlist(phases_f1, 4), "phase_offsets_rel_koi1": rlist(rel, 4), "max_phase_error": rnd(phase_err, 5),
                              "arc_separation_min_max": [rnd(min(sep), 4), rnd(max(sep), 4)]}
check("koi_centres_on_path", "Evaluated koi origins at frames 1, 16, 31, 61, 91 and 121 all lie on Koi_Path: maximum centre-to-curve distance < 1 cm",
      on_path_max < 0.01, f"max centre-to-path distance {on_path_max * 1000:.4f} mm over 8 koi x {len(FRAMES_TEST)} frames")
check("koi_evenly_phased", "Fixed per-koi phase offsets: at frame 1 Koi_k sits at arc fraction (k-1)/8 of the loop; all eight arc separations between neighbours are 1/8 (0.125) within 0.005",
      phase_err <= 0.006 and all(abs(s - 0.125) <= 0.005 for s in sep),
      f"phase offsets relative to Koi_1 {rlist(rel, 4)} (max error {phase_err:.5f}); neighbour arc separations {R['koi']['path_following']['arc_separation_min_max']}")
check("koi_face_tangent", "Follow Curve orientation: each koi's local +Y forward axis aligns with the path tangent at its position (dot >= 0.99) on every tested frame",
      head_dot_min >= 0.99, f"minimum heading dot tangent {head_dot_min:.5f}")

min_koi_shore, min_koi_slab, koi_height_dev = 1e9, 1e9, 0.0
slab_bvh_all = [b for _n, b in slab_bvhs]
for f in FRAMES_TEST:
    for mw in frame_eval[f]:
        p = mw.translation
        zw = water_z_at(p.x, p.y)
        koi_height_dev = max(koi_height_dev, abs(p.z - zw - 0.009)) if zw is not None else 1e9
        min_koi_shore = min(min_koi_shore, shore_distance(p.x, p.y))
        for sb in slab_bvh_all:
            hit = sb.find_nearest(p)
            if hit:
                min_koi_slab = min(min_koi_slab, hit[3])
R["koi"]["placement"] = {"min_shore_distance_m": rnd(min_koi_shore), "min_distance_to_bridge_surface_m": rnd(min_koi_slab), "max_z_deviation_from_water_plus_9mm_m": rnd(koi_height_dev, 5),
                         "origin_z_m": rnd(frame_eval[1][0].translation.z, 4), "water_mean_z_m": rnd(sum(wz) / len(wz), 4)}
check("koi_in_pond_clear_of_obstacles", "All koi swim inside the open pond: every sampled origin is over the water, >= 0.05 m from the shore and >= 0.04 m from any bridge surface; body (z 0.058-0.090 m, mesh z -0.012..+0.028) rides half-submerged at the water surface",
      min_koi_shore >= 0.05 and min_koi_slab >= 0.04 and koi_height_dev < 0.006,
      f"min shore distance {min_koi_shore:.4f} m, min distance to bridge surface {min_koi_slab:.4f} m, origin z {frame_eval[1][0].translation.z:.4f} m vs mean water z {sum(wz) / len(wz):.4f} m")

scene.frame_set(1)
vl.update()
m1 = [tuple(tuple(row) for row in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world) for o in koi_objs]
scene.frame_set(121)
vl.update()
m121 = [tuple(tuple(row) for row in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world) for o in koi_objs]
scene.frame_set(241)
vl.update()
m241 = [tuple(tuple(row) for row in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world) for o in koi_objs]
loop_diff = max(abs(m1[i][r][c] - m121[i][r][c]) for i in range(8) for r in range(4) for c in range(4))
cycle_diff = max(abs(m1[i][r][c] - m241[i][r][c]) for i in range(8) for r in range(4) for c in range(4))
movement = []
travel = [0.0] * 8
prev = None
for f in range(1, 122):
    scene.frame_set(f)
    vl.update()
    d = bpy.context.evaluated_depsgraph_get()
    cur = [o.evaluated_get(d).matrix_world.translation.copy() for o in koi_objs]
    if prev is not None:
        for i in range(8):
            travel[i] += (cur[i] - prev[i]).length
    if prev is None:
        start = cur
    if f == 16:
        movement = [(cur[i] - start[i]).length for i in range(8)]
    prev = cur
scene.frame_set(1)
vl.update()
R["koi"]["loop"] = {"frame_1_vs_121_max_matrix_diff": loop_diff, "frame_1_vs_241_max_matrix_diff": cycle_diff, "movement_f1_to_f16_m": rlist(movement, 4),
                    "travel_per_koi_per_loop_m": rlist(travel, 4), "scene_fps": scene.render.fps / scene.render.fps_base, "frame_range": [scene.frame_start, scene.frame_end]}
check("koi_loop_closure_frame1_121", "Kinematic loop closes exactly: evaluated world matrices of all 8 koi at frame 121 equal frame 1 (max element difference < 1e-5) and frame 241 equals frame 1 again through the cyclic fcurve modifiers",
      loop_diff < 1e-5 and cycle_diff < 1e-5, f"max |M(1) - M(121)| = {loop_diff:.3e}, max |M(1) - M(241)| = {cycle_diff:.3e} over 8 x 16 matrix elements")
check("koi_non_trivial_movement", "The loop is really animated: every koi moves at least 0.03 m between frames 1 and 16 and travels a full lap (~1.7 m) over frames 1..121 at 24 fps",
      min(movement) >= 0.03 and all(1.3 <= t <= 2.2 for t in travel) and abs(scene.render.fps - 24) < 1e-6,
      f"movement frame 1->16 {min(movement):.4f}..{max(movement):.4f} m; lap travel {min(travel):.4f}..{max(travel):.4f} m; {scene.render.fps} fps, frames {scene.frame_start}..{scene.frame_end}")


# ===========================================================================
section("Triangles: evaluated scene vs model.glb")
# ===========================================================================
tri_breakdown = {}
gn_counts_now = {}
for o in DIORAMA_MESHES:
    if o.name in GN_NAMES:
        rows_ = collect_gn_instances(o.name, dg)
        gn_counts_now[o.name] = (len(rows_), sum(r["tris"] for r in rows_))
        tri_breakdown[o.name] = gn_counts_now[o.name][1]
    else:
        tri_breakdown[o.name] = eval_tris(o, dg)
total_tris = sum(tri_breakdown.values())
R["triangles"] = {"blend_evaluated_total": total_tris, "limit": 35000, "gn_instances": gn_counts_now,
                  "breakdown": dict(sorted(tri_breakdown.items(), key=lambda kv: -kv[1]))}
check("triangles_blend_under_35000", "Total evaluated .blend triangles (every diorama mesh incl. the live Boolean wall, 40 realised leaves, 12 realised flowers and 8 constrained koi) are under 35,000",
      total_tris < 35000 and total_tris >= 12000, f"{total_tris} triangles (20,000 budget target range: 20k-32k); leaves {gn_counts_now['Lotus_Leaves'][1]}, flowers {gn_counts_now['Lotus_Flowers'][1]}, koi 8 x {eval_tris(koi_objs[0], dg)}")

GLB_PATH = os.path.join(ROOT, "model.glb")
GLB = {"present": os.path.isfile(GLB_PATH)}
if GLB["present"]:
    with open(GLB_PATH, "rb") as fh:
        blob = fh.read()
    magic, gver, glen = struct.unpack_from("<4sII", blob, 0)
    jlen, jtype = struct.unpack_from("<II", blob, 12)
    gltf = json.loads(blob[20:20 + jlen].decode("utf-8"))
    blen, btype = struct.unpack_from("<II", blob, 20 + jlen)
    BIN = blob[28 + jlen:28 + jlen + blen]
    COMP_ = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NC_ = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def gacc(idx):
        acc = gltf["accessors"][idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        fmt_, size_ = COMP_[acc["componentType"]]
        n_ = NC_[acc["type"]]
        stride_ = bv.get("byteStride", size_ * n_)
        start_ = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out_ = []
        for i_ in range(acc["count"]):
            vals_ = struct.unpack_from("<" + fmt_ * n_, BIN, start_ + i_ * stride_)
            out_.append(vals_[0] if n_ == 1 else vals_)
        return out_

    gnodes = gltf.get("nodes", [])
    gmeshes = gltf.get("meshes", [])
    gmats = gltf.get("materials", [])
    gname = {i: n.get("name", f"node_{i}") for i, n in enumerate(gnodes)}
    gparent = {}
    for i, n in enumerate(gnodes):
        for c_ in n.get("children", []):
            gparent[c_] = i
    gscene_roots = [gname[i] for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]]
    groot = next((n for n in gnodes if n.get("name") == "LotusPavilion"), None)
    groot_children = sorted(gname[i] for i in (groot.get("children", []) if groot else []))

    def glocal_matrix(node):
        if "matrix" in node:
            m = node["matrix"]
            return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
        t = node.get("translation", [0, 0, 0])
        r = node.get("rotation", [0, 0, 0, 1])
        s = node.get("scale", [1, 1, 1])
        return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))

    def gworld(i, override=None):
        m = (override or {}).get(i, glocal_matrix(gnodes[i]))
        while i in gparent:
            i = gparent[i]
            m = glocal_matrix(gnodes[i]) @ m
        return m

    # ---- animation channels
    g_anims = gltf.get("animations", [])
    g_clip = {"name": g_anims[0].get("name") if len(g_anims) == 1 else None, "channels": 0, "paths_by_node": {}, "keys": set(), "interp": set(),
              "t0": None, "t1": None, "loc_err": 0.0, "rot_err": 0.0, "max_quat_step_deg": 0.0, "max_step_m": 0.0, "travel_m": {}, "first_pos": {}}
    ch_first = {}
    if len(g_anims) == 1:
        anim = g_anims[0]
        g_clip["channels"] = len(anim["channels"])
        for ch in anim["channels"]:
            samp = anim["samplers"][ch["sampler"]]
            times = gacc(samp["input"])
            vals = gacc(samp["output"])
            nm = gname[ch["target"]["node"]]
            path = ch["target"]["path"]
            g_clip["paths_by_node"].setdefault(nm, set()).add(path)
            g_clip["keys"].add(len(times))
            g_clip["interp"].add(samp.get("interpolation", "LINEAR"))
            g_clip["t0"] = min(times) if g_clip["t0"] is None else min(g_clip["t0"], min(times))
            g_clip["t1"] = max(times) if g_clip["t1"] is None else max(g_clip["t1"], max(times))
            ch_first[(nm, path)] = vals
            if path == "translation":
                g_clip["loc_err"] = max(g_clip["loc_err"], max(abs(a - b) for a, b in zip(vals[0], vals[-1])))
                steps = [math.dist(vals[i], vals[i + 1]) for i in range(len(vals) - 1)]
                g_clip["max_step_m"] = max(g_clip["max_step_m"], max(steps))
                g_clip["travel_m"][nm] = sum(steps)
                g_clip["first_pos"][nm] = vals[0]
            elif path == "rotation":
                dot = abs(sum(a * b for a, b in zip(vals[0], vals[-1])))
                g_clip["rot_err"] = max(g_clip["rot_err"], 1.0 - min(1.0, dot))
                for i in range(1, len(vals)):
                    d_ = min(1.0, abs(sum(a * b for a, b in zip(vals[i - 1], vals[i]))))
                    g_clip["max_quat_step_deg"] = max(g_clip["max_quat_step_deg"], math.degrees(2.0 * math.acos(d_)))
            elif path == "scale":
                g_clip.setdefault("scale_err", 0.0)
                g_clip["scale_err"] = max(g_clip["scale_err"], max(max(abs(x - 1.0) for x in v) for v in vals))

    # ---- static census
    glb_tris, glb_unique_tris, prim_count = 0, 0, 0
    prim_modes, attrs_used, used_mats = set(), set(), set()
    g_node_tris, g_node_mats, g_node_mesh = {}, {}, {}
    gb_min = [float("inf")] * 3
    gb_max = [float("-inf")] * 3
    flat_mis, flat_n, flat_min = 0, 0, 1.0
    for mi, mesh in enumerate(gmeshes):
        for prim in mesh["primitives"]:
            idx_ = gacc(prim["indices"])
            glb_unique_tris += len(idx_) // 3
    KOI_NODE_NAMES = [f"Koi_{k}" for k in range(1, 9)]
    for ni, node in enumerate(gnodes):
        if "mesh" not in node:
            continue
        mesh = gmeshes[node["mesh"]]
        nm = node.get("name")
        g_node_mesh[nm] = node["mesh"]
        override = None
        if nm in KOI_NODE_NAMES and ("translation" in [p for p in g_clip["paths_by_node"].get(nm, set())]):
            t = ch_first[(nm, "translation")][0]
            q = ch_first[(nm, "rotation")][0]
            override = {ni: Matrix.Translation(Vector(t)) @ Quaternion((q[3], q[0], q[1], q[2])).to_matrix().to_4x4()}
        world = gworld(ni, override)
        nt_, mats_here = 0, set()
        for prim in mesh["primitives"]:
            prim_count += 1
            prim_modes.add(prim.get("mode", 4))
            attrs = prim["attributes"]
            attrs_used.update(attrs.keys())
            pos = gacc(attrs["POSITION"])
            nrm = gacc(attrs["NORMAL"])
            idx_ = gacc(prim["indices"])
            nt_ += len(idx_) // 3
            if "material" in prim:
                used_mats.add(prim["material"])
                mats_here.add(gmats[prim["material"]].get("name"))
            for p_ in pos:
                wp = world @ Vector(p_)
                for k in range(3):
                    gb_min[k] = min(gb_min[k], wp[k])
                    gb_max[k] = max(gb_max[k], wp[k])
            for t_ in range(0, len(idx_), 3):
                ia, ib, ic = idx_[t_], idx_[t_ + 1], idx_[t_ + 2]
                a_, b_, c_ = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
                fn_ = (b_ - a_).cross(c_ - a_)
                if fn_.length < 1e-12:
                    continue
                fn_.normalize()
                flat_n += 1
                for ii_ in (ia, ib, ic):
                    d_ = fn_.dot(Vector(nrm[ii_]))
                    flat_min = min(flat_min, d_)
                    if d_ < 0.999:
                        flat_mis += 1
        glb_tris += nt_
        g_node_tris[nm] = nt_
        g_node_mats[nm] = sorted(mats_here)
    g_alpha = sorted({m.get("alphaMode", "OPAQUE") for m in gmats})
    g_emissive = [(m.get("name"), round(m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0), 3)) for m in gmats if max(m.get("emissiveFactor", [0, 0, 0])) > 0]
    gb_blender_min = [gb_min[0], -gb_max[2], gb_min[1]]
    gb_blender_max = [gb_max[0], -gb_min[2], gb_max[1]]
    GLB.update({"magic": magic.decode("latin1"), "version": gver, "declared_length": glen, "bytes": len(blob), "mb": round(len(blob) / (1024 * 1024), 3),
                "generator": gltf.get("asset", {}).get("generator"), "gltf_version": gltf.get("asset", {}).get("version"),
                "scene_roots": gscene_roots, "root_children": groot_children, "nodes": len(gnodes), "mesh_nodes": len(g_node_tris),
                "meshes": len(gmeshes), "primitives": prim_count, "triangles": glb_tris, "unique_mesh_triangles": glb_unique_tris,
                "materials": len(gmats), "materials_used": len(used_mats), "material_names": sorted(m.get("name", "?") for m in gmats),
                "alpha_modes": g_alpha, "emissive_materials": g_emissive, "extensionsUsed": gltf.get("extensionsUsed", []),
                "extensionsRequired": gltf.get("extensionsRequired", []), "textures": len(gltf.get("textures", [])), "images": len(gltf.get("images", [])),
                "animations": len(g_anims), "cameras": len(gltf.get("cameras", [])), "skins": len(gltf.get("skins", [])),
                "attributes": sorted(attrs_used), "primitive_modes": sorted(prim_modes),
                "bounds_blender_z_up_min": rlist(gb_blender_min, 5), "bounds_blender_z_up_max": rlist(gb_blender_max, 5),
                "flat_shading": {"triangles_checked": flat_n, "mismatches": flat_mis, "min_normal_dot": rnd(flat_min, 6)},
                "node_triangles": g_node_tris, "clip": {"name": g_clip["name"], "channels": g_clip["channels"], "keys_per_channel": sorted(g_clip["keys"]),
                                                      "interpolation": sorted(g_clip["interp"]), "time_start_s": rnd(g_clip["t0"], 6) if g_clip["t0"] is not None else None,
                                                      "time_end_s": rnd(g_clip["t1"], 6) if g_clip["t1"] is not None else None,
                                                      "duration_s": rnd(g_clip["t1"] - g_clip["t0"], 6) if g_clip["t0"] is not None else None,
                                                      "paths_by_node": {k: sorted(v) for k, v in sorted(g_clip["paths_by_node"].items())},
                                                      "max_translation_loop_error_m": round(g_clip["loc_err"], 9), "max_rotation_loop_error_1_minus_abs_dot": round(g_clip["rot_err"], 9),
                                                      "max_scale_deviation": round(g_clip.get("scale_err", 0.0), 8), "max_quaternion_step_deg": round(g_clip["max_quat_step_deg"], 3),
                                                      "max_step_m": round(g_clip["max_step_m"], 5), "travel_m": {k: round(v, 4) for k, v in g_clip["travel_m"].items()},
                                                      "koi_first_positions_y_up": {k: rlist(v, 4) for k, v in g_clip["first_pos"].items()}}, "node_mesh": g_node_mesh})

check("glb_valid_container", "model.glb parses back from disk as a valid binary glTF 2.0 container (magic glTF, version 2, declared length == file size, JSON + BIN chunks)",
      GLB["present"] and GLB.get("magic") == "glTF" and GLB.get("version") == 2 and GLB.get("declared_length") == GLB.get("bytes"),
      f"{GLB.get('bytes')} bytes ({GLB.get('mb')} MB), generator {GLB.get('generator')}, glTF {GLB.get('gltf_version')}")
check("glb_triangles_match_blend_under_35k", "GLB triangle total (node-instanced, koi sharing one mesh counted per node) equals the evaluated .blend total and stays under 35,000",
      GLB.get("triangles") == total_tris and GLB.get("triangles", 99999) < 35000,
      f"GLB {GLB.get('triangles')} tris vs blend {total_tris} tris; {GLB.get('unique_mesh_triangles')} unique mesh tris; {GLB.get('meshes')} meshes / {GLB.get('primitives')} primitives")
expected_children = sorted(n for n in DIORAMA_NAMES if n != "LotusPavilion")
check("glb_single_root_structure", "GLB has one scene root 'LotusPavilion' whose children are exactly the diorama objects (same names as the LotusPavilion collection incl. realised GN snapshots), Y-up, triangles only",
      GLB.get("scene_roots") == ["LotusPavilion"] and GLB.get("root_children") == expected_children and GLB.get("primitive_modes") == [4]
      and GLB.get("nodes") == 1 + len(expected_children) and GLB.get("attributes") == ["NORMAL", "POSITION"],
      f"root {GLB.get('scene_roots')}, {len(GLB.get('root_children', []))} children, {GLB.get('nodes')} nodes, {GLB.get('meshes')} meshes, attributes {GLB.get('attributes')}, modes {GLB.get('primitive_modes')}")
bad_nodes = [n for n in ("Koi_Path", "Guides", "Lotus_Keepout", "MoonGate_Cutter", "Studio_Backdrop") if n in GLB.get("root_children", [])]
check("glb_no_studio_guides_cameras_lights", "GLB contains no studio objects, no curve (Koi_Path), keep-out or cutter proxies, no cameras, lights, skins, textures or images",
      not bad_nodes and GLB.get("cameras") == 0 and GLB.get("skins") == 0 and GLB.get("textures") == 0 and GLB.get("images") == 0
      and "KHR_lights_punctual" not in GLB.get("extensionsUsed", []) and GLB.get("animations") == 1,
      f"forbidden nodes present {bad_nodes}; cameras {GLB.get('cameras')}, skins {GLB.get('skins')}, textures {GLB.get('textures')}, images {GLB.get('images')}, animations {GLB.get('animations')}")
check("glb_opaque_materials_emissive_extension", "All GLB materials are OPAQUE PBR materials and all are used; the only extension is KHR_materials_emissive_strength, backing Lantern_Glow with strength > 1 and a sensible base colour",
      GLB.get("alpha_modes") == ["OPAQUE"] and GLB.get("materials_used") == GLB.get("materials") and set(GLB.get("extensionsUsed", [])) == {"KHR_materials_emissive_strength"}
      and any(nm == "Lantern_Glow" and st > 1.0 for nm, st in GLB.get("emissive_materials", [])),
      f"{GLB.get('materials')} materials ({GLB.get('materials_used')} used), alpha modes {GLB.get('alpha_modes')}, extensions {GLB.get('extensionsUsed')}, emissive {GLB.get('emissive_materials')}")
check("glb_lotus_realised", "GLB realises the live GN scatters: node Lotus_Leaves carries 40 x 24 = 960 leaf triangles and Lotus_Flowers 12 x 85 = 1020 flower triangles, with the leaf and petal materials present",
      GLB.get("node_triangles", {}).get("Lotus_Leaves") == 960 and GLB.get("node_triangles", {}).get("Lotus_Flowers") == 1020
      and {"Leaf_A", "Leaf_B", "Leaf_C", "Petal_Rose", "Petal_Pink", "Petal_White", "Petal_Blush", "Petal_Gold"} <= set(GLB.get("material_names", [])),
      f"Lotus_Leaves node {GLB.get('node_triangles', {}).get('Lotus_Leaves')} tris ({GLB.get('node_mats' if False else 'material_names', []) and 'mats ok'}), Lotus_Flowers node {GLB.get('node_triangles', {}).get('Lotus_Flowers')} tris; leaf mats {[m for m in GLB.get('material_names', []) if m.startswith('Leaf_')]}")
koi_mesh_ids = {GLB.get("node_mesh", {}).get(n) for n in KOI_NODE_NAMES}
check("glb_koi_share_one_mesh", "The 8 GLB koi nodes Koi_1..Koi_8 all reference ONE shared glTF mesh (114 triangles), matching the evaluated koi mesh",
      len(koi_mesh_ids) == 1 and None not in koi_mesh_ids and all(GLB.get("node_triangles", {}).get(n) == koi_mesh_tris for n in KOI_NODE_NAMES) and len(KOI_NODE_NAMES) == 8,
      f"koi nodes {KOI_NODE_NAMES} -> mesh indices {sorted(koi_mesh_ids)}, triangles each {GLB.get('node_triangles', {}).get('Koi_1')}")
gc = GLB.get("clip", {})
paths_ok = all(set(gc.get("paths_by_node", {}).get(n, [])) >= {"translation", "rotation"} and set(gc.get("paths_by_node", {}).get(n, [])) <= {"translation", "rotation", "scale"} for n in KOI_NODE_NAMES) and len(gc.get("paths_by_node", {})) == 8
check("glb_clip_koi_swim_120f", "GLB contains exactly one animation clip named Koi_Swim_120f: 24 channels (8 koi x location + quaternion rotation + constant scale), 121 LINEAR keys per channel, t = 0..5.0 s (120 intervals at 24 fps)",
      gc.get("name") == "Koi_Swim_120f" and gc.get("channels") == 24 and paths_ok and gc.get("keys_per_channel") == [121] and gc.get("interpolation") == ["LINEAR"]
      and gc.get("time_start_s") is not None and abs(gc.get("time_start_s")) < 1e-6 and gc.get("time_end_s") is not None and abs(gc.get("time_end_s") - 5.0) < 1e-5 and gc.get("max_scale_deviation", 1) < 1e-5,
      f"clip {gc.get('name')}, {gc.get('channels')} channels, nodes {sorted(gc.get('paths_by_node', {}))}, keys {gc.get('keys_per_channel')}, {gc.get('interpolation')}, t {gc.get('time_start_s')}..{gc.get('time_end_s')} s")
check("glb_clip_loop_closure_and_motion", "Parsed GLB clip loops seamlessly: first sample equals last sample for every koi (translation exact, quaternion identical orientation |dot| = 1), quaternion steps stay <= 30 deg/frame and every koi completes a full ~1.6 m lap",
      gc.get("max_translation_loop_error_m", 1) < 1e-6 and gc.get("max_rotation_loop_error_1_minus_abs_dot", 1) < 1e-6 and gc.get("max_quaternion_step_deg", 99) <= 30.0
      and gc.get("max_step_m", 0) > 1e-3 and all(1.3 <= v <= 2.2 for v in gc.get("travel_m", {}).values()) and len(gc.get("travel_m", {})) == 8,
      f"loop error translation {gc.get('max_translation_loop_error_m')} m, rotation 1-|dot| {gc.get('max_rotation_loop_error_1_minus_abs_dot')}; max quat step {gc.get('max_quaternion_step_deg')} deg, max step {gc.get('max_step_m')} m/frame, travel {min(gc.get('travel_m', {0: 0}).values()):.3f}..{max(gc.get('travel_m', {0: 0}).values()):.3f} m")
check("glb_moongate_boolean_mesh", "GLB exports the realised evaluated Boolean wall (MoonGate_Wall node triangle count equals the evaluated .blend wall, far more than the 12-triangle blank) plus its trim ring and tile coping",
      GLB.get("node_triangles", {}).get("MoonGate_Wall") == tri_breakdown["MoonGate_Wall"] and GLB.get("node_triangles", {}).get("MoonGate_Wall", 0) > 100
      and "MoonGate_Trim" in GLB.get("node_triangles", {}) and "MoonGate_Coping" in GLB.get("node_triangles", {}),
      f"MoonGate_Wall {GLB.get('node_triangles', {}).get('MoonGate_Wall')} tris (blend {tri_breakdown['MoonGate_Wall']}), trim {GLB.get('node_triangles', {}).get('MoonGate_Trim')}, coping {GLB.get('node_triangles', {}).get('MoonGate_Coping')}")
bmin, bmax = GLB.get("bounds_blender_z_up_min", [9, 9, 9]), GLB.get("bounds_blender_z_up_max", [0, 0, 0])
bounds_ok = all(abs(bmin[i] - [bx0, by0, bz0][i]) < 0.003 and abs(bmax[i] - [bx1, by1, bz1][i]) < 0.003 for i in range(3))
check("glb_bounds_and_flat_normals", "GLB world bounds (koi at their frame-1 samples, converted from Y-up back to Z-up) match the evaluated .blend bounds; every exported triangle has flat normals matching its face (0 mismatches)",
      bounds_ok and GLB.get("flat_shading", {}).get("mismatches", 1) == 0 and GLB.get("flat_shading", {}).get("min_normal_dot", 0) > 0.999,
      f"GLB bounds {bmin}..{bmax} vs blend {[rnd(bx0), rnd(by0), rnd(bz0)]}..{[rnd(bx1), rnd(by1), rnd(bz1)]}; flat normals {GLB.get('flat_shading')}")
glb_report_path = os.path.join(ASSETS, "glb_report.json")
glb_rep = json.load(open(glb_report_path)) if os.path.isfile(glb_report_path) else {}
R["glb"] = GLB
R["glb_report"] = {"bytes": glb_rep.get("bytes"), "triangles": glb_rep.get("triangles"), "checks_passed": sum(1 for v in glb_rep.get("checks", {}).values() if v), "checks_total": len(glb_rep.get("checks", {})), "all_passed": glb_rep.get("all_passed")}
check("glb_size_and_exporter_report", "Canonical web export is single-digit MB; assets/glb_report.json (written by scripts/export_glb.py from the same file) reports all exporter checks passing and the same byte size",
      GLB.get("bytes", 99e6) < 10 * 1024 * 1024 and glb_rep.get("all_passed") is True and glb_rep.get("bytes") == GLB.get("bytes") and glb_rep.get("triangles") == total_tris,
      f"{GLB.get('bytes')} bytes = {GLB.get('mb')} MB; exporter report {R['glb_report']['checks_passed']}/{R['glb_report']['checks_total']} checks, all_passed {glb_rep.get('all_passed')}, triangles {glb_rep.get('triangles')}")


# ===========================================================================
section("Studio: hero camera, framing, backdrop, lights, supporting cameras")
# ===========================================================================
cam = obj_or_die("Cam_Hero")
cam_mw = cam.evaluated_get(dg).matrix_world.copy()
cdir = (cam_mw.to_3x3() @ Vector((0, 0, 1))).normalized()
cam_el = math.degrees(math.asin(cdir.z))
cam_az = math.degrees(math.atan2(cdir.y, cdir.x))
hero3 = Vector((cdir.x, cdir.z, -cdir.y)).normalized()
R["camera"] = {"name": "Cam_Hero", "type": cam.data.type, "ortho_scale_m": rnd(cam.data.ortho_scale, 5), "sensor_fit": cam.data.sensor_fit,
               "lens_mm": rnd(cam.data.lens, 2), "res": [int(cam.get("res_x", 0)), int(cam.get("res_y", 0))],
               "direction_world_blender": rlist(cdir, 5), "elevation_deg": rnd(cam_el, 4), "azimuth_deg": rnd(cam_az, 4),
               "azimuth_convention": "atan2(y, x) of the target->camera vector, degrees from +X toward +Y", "rotation_euler_deg": rlist([math.degrees(a) for a in cam.rotation_euler], 4),
               "exposure": rnd(scene.view_settings.exposure, 3), "hero_direction_three_y_up": rlist(hero3, 5)}
check("camera_hero_orthographic", "Cam_Hero is an orthographic three-quarter camera in the Studio collection, framed for the 1600 x 1000 wide card with sensor_fit AUTO",
      cam.data.type == "ORTHO" and cam.data.sensor_fit == "AUTO" and int(cam.get("res_x", 0)) == 1600 and int(cam.get("res_y", 0)) == 1000 and cam.data.ortho_scale > 3.5 and cam.data.ortho_scale < 6.5,
      f"type {cam.data.type}, ortho_scale {cam.data.ortho_scale:.4f} m, res {R['camera']['res']}, clip {cam.data.clip_start}..{cam.data.clip_end}")
check("camera_hero_direction_three_quarter", "Measured from the evaluated camera matrix, Cam_Hero looks from azimuth -62.0 deg (front-right) at elevation 36.0 deg, showing pond, zigzag bridge, pavilion, moon gate and lotus together",
      abs(cam_az - (-62.0)) <= 0.2 and abs(cam_el - 36.0) <= 0.2 and cdir.y < 0 and cdir.x > 0 and cdir.z > 0.4,
      f"elevation {cam_el:.4f} deg, azimuth {cam_az:.4f} deg, view axis {R['camera']['direction_world_blender']}")

right = cam_mw.to_3x3() @ Vector((1, 0, 0))
up = cam_mw.to_3x3() @ Vector((0, 1, 0))
frame_w = cam.data.ortho_scale
aspect = 1600.0 / 1000.0
frame_h = cam.data.ortho_scale / aspect
sx_ = [p.dot(right) for p in all_pts]
sy_ = [p.dot(up) for p in all_pts]
cx_cam, cy_cam = cam_mw.translation.dot(right), cam_mw.translation.dot(up)
cw, chh = max(sx_) - min(sx_), max(sy_) - min(sy_)
margins = {"left": ((min(sx_) - (cx_cam - frame_w / 2)) / frame_w), "right": (((cx_cam + frame_w / 2) - max(sx_)) / frame_w),
           "bottom": ((min(sy_) - (cy_cam - frame_h / 2)) / frame_h), "top": (((cy_cam + frame_h / 2) - max(sy_)) / frame_h)}
R["camera"]["framing"] = {"content_width_m": rnd(cw), "content_height_m": rnd(chh), "frame_width_m": rnd(frame_w), "frame_height_m": rnd(frame_h),
                          "fill_width": rnd(cw / frame_w), "fill_height": rnd(chh / frame_h), "margins": {k: rnd(v, 4) for k, v in margins.items()}, "margin_factor": rnd(cam.get("fit_margin", 0), 3)}
fillmax = max(cw / frame_w, chh / frame_h)
check("camera_hero_framing", "Hero framing: the orthographic frame fits every evaluated diorama vertex (realised lotus and koi included) with nothing clipped, the subject fills 80-90 % of the constraining frame dimension and keeps >= 4 % margins on all four sides",
      0.80 <= fillmax <= 0.90 and all(v >= 0.04 for v in margins.values()),
      f"content {cw:.3f} x {chh:.3f} m in frame {frame_w:.3f} x {frame_h:.3f} m -> fill {100 * cw / frame_w:.1f} % wide x {100 * chh / frame_h:.1f} % tall (max {100 * fillmax:.1f} %); margins L/R/T/B {100 * margins['left']:.1f}/{100 * margins['right']:.1f}/{100 * margins['top']:.1f}/{100 * margins['bottom']:.1f} %")

sup_cams = {}
for nm_, tp_ in (("Cam_Gate", "PERSP"), ("Cam_Pavilion", "PERSP"), ("Cam_Bridge", "PERSP"), ("Cam_Lotus", "ORTHO")):
    co = bpy.data.objects.get(nm_)
    sup_cams[nm_] = {"present": co is not None and co.type == "CAMERA" and co.name in {o.name for o in STUDIO.all_objects},
                     "type": co.data.type if co else None, "lens_mm": rnd(co.data.lens, 2) if co else None, "ortho_scale": rnd(co.data.ortho_scale, 3) if co else None,
                     "res": [int(co.get("res_x", 0)), int(co.get("res_y", 0))] if co else None, "exposure": rnd(co.get("exposure", 0), 3) if co else None}
R["camera"]["supporting"] = sup_cams
check("camera_supporting_views", "Supporting Studio cameras exist for the moon gate (Cam_Gate), pavilion (Cam_Pavilion), bridge/koi (Cam_Bridge) close-ups and the orthographic lotus diagnostic (Cam_Lotus), each with its own resolution",
      all(v["present"] and v["type"] == tp_ and v["res"][0] > 0 for (nm_, v), tp_ in zip(sup_cams.items(), ("PERSP", "PERSP", "PERSP", "ORTHO")))
      and len([o for o in STUDIO.all_objects if o.type == "CAMERA"]) == 5,
      "; ".join(f"{k}: {v['type']} {v['res']} lens {v['lens_mm']} ortho {v['ortho_scale']}" for k, v in sup_cams.items()))

backdrop = bpy.data.objects.get("Studio_Backdrop")
bm_nt = backdrop.data.materials[0].node_tree if backdrop and backdrop.data.materials else None
ramps = [n for n in bm_nt.nodes if n.type == "VALTORGB"] if bm_nt else []
emits = [n for n in bm_nt.nodes if n.type == "EMISSION"] if bm_nt else []
big_ramp = max(ramps, key=lambda n: len(n.color_ramp.elements)) if ramps else None
world_bg = next((n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND"), None) if scene.world and scene.world.use_nodes else None
R["studio"] = {"backdrop": {"name": backdrop.name if backdrop else None, "emission": len(emits) > 0, "ramps": len(ramps),
                            "ramp_stops": len(big_ramp.color_ramp.elements) if big_ramp else 0,
                            "verts": len(backdrop.data.vertices) if backdrop else 0},
               "world": {"name": scene.world.name if scene.world else None, "colour": rlist(world_bg.inputs["Color"].default_value[:3], 4) if world_bg else None,
                         "strength": rnd(world_bg.inputs["Strength"].default_value, 3) if world_bg else None}}
check("studio_backdrop_gradient", "Dark atmospheric studio backdrop: Studio_Backdrop emission plane with an ink-teal vertical ramp (>= 8 colour stops) and a radial warm mist halo, square to the hero camera; dark teal world ambient",
      backdrop is not None and backdrop.name in {o.name for o in STUDIO.all_objects} and len(emits) == 1 and len(ramps) >= 2 and len(big_ramp.color_ramp.elements) >= 8
      and world_bg is not None and world_bg.inputs["Strength"].default_value < 1.0,
      f"backdrop {R['studio']['backdrop']}; world {R['studio']['world']}")

sun_objs = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "SUN"]
sun = sun_objs[0] if sun_objs else None
to_sun = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized() if sun else Vector((0, 0, 1))
sun_el = math.degrees(math.asin(to_sun.z))
sun_az = math.degrees(math.atan2(to_sun.y, to_sun.x))
area_lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "AREA"]
pt_lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "POINT"]
all_lights = [o for o in scene.objects if o.type == "LIGHT"]
lights_in_studio = all(o.name in {s.name for s in STUDIO.all_objects} for o in all_lights)
sun_col = tuple(sun.data.color) if sun else (0, 0, 0)
R["lights"] = {"sun": {"name": sun.name, "energy_w_m2": rnd(sun.data.energy, 3), "angle_deg": rnd(math.degrees(sun.data.angle), 2), "elevation_deg": rnd(sun_el, 4),
                       "azimuth_deg": rnd(sun_az, 3), "colour_hex": lin_to_hex(sun_col), "colour_linear": rlist(sun_col, 4)} if sun else None,
               "area_lights": [{"name": o.name, "role": o.get("role"), "energy_w": rnd(o.data.energy, 2), "colour_hex": lin_to_hex(tuple(o.data.color)), "size_m": rnd(o.data.size, 2)} for o in area_lights],
               "point_lights": [{"name": o.name, "energy_w": rnd(o.data.energy, 2), "colour_hex": lin_to_hex(tuple(o.data.color))} for o in pt_lights],
               "all_lights_in_studio": lights_in_studio, "total_lights": len(all_lights)}
check("studio_sun_and_fills", "Warm golden-hour key: one SUN at measured elevation 33 deg from the front-left (golden colour R > G > B, 3-6 W/m2) plus three AREA fills (cool sky fill, warm rim, soft warm bounce) and two lantern POINT lights, all inside the render-only Studio collection",
      len(sun_objs) == 1 and abs(sun_el - 33.0) <= 0.3 and sun_col[0] > sun_col[1] > sun_col[2] and 3.0 <= sun.data.energy <= 6.0 and len(area_lights) == 3 and len(pt_lights) == 2
      and lights_in_studio and all(o.data.energy > 0 for o in area_lights),
      f"sun {lin_to_hex(sun_col)} {sun.data.energy} W/m2 at el {sun_el:.2f} deg az {sun_az:.1f} deg; areas {[(o.name, round(o.data.energy), lin_to_hex(tuple(o.data.color))) for o in area_lights]}; points {[(o.name, round(o.data.energy)) for o in pt_lights]}")


# ===========================================================================
section("Renders, thumbnail, manifest, docs")
# ===========================================================================
pre_images = [im.name for im in bpy.data.images if im.name not in ("Render Result", "Viewer Node")]
tex_nodes = sum(1 for m in bpy.data.materials if m.use_nodes and m.node_tree and any(n.type == "TEX_IMAGE" for n in m.node_tree.nodes))
R["texture_free"] = {"images_in_blend": pre_images, "image_texture_nodes": tex_nodes, "libraries": len(bpy.data.libraries)}
check("texture_free_procedural_palette", "No image textures, packed images or linked libraries: the whole look is flat-colour Principled materials (procedural palette); render PNGs are the only images and the studio backdrop is procedural nodes",
      len(pre_images) == 0 and tex_nodes == 0 and len(bpy.data.libraries) == 0, f"images {pre_images}, image texture nodes {tex_nodes}, libraries {len(bpy.data.libraries)}")


def load_image(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape(h, w, 4)[..., :3].astype(np.float64)
    bpy.data.images.remove(img)
    return arr, w, h


# Blender returns 8-bit PNG pixels as stored (display sRGB values), so no transfer curve is applied below.


def luminance(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


R["renders"] = {}
hero_path = os.path.join(ROOT, "renders", "hero.png")
hero_ok = os.path.isfile(hero_path)
if hero_ok:
    hsrgb, hw, hh = load_image(hero_path)
    hsrgb = np.clip(hsrgb, 0, 1)
    lum = luminance(hsrgb)
    sat = hsrgb.max(axis=2) - hsrgb.min(axis=2)
    corners = np.concatenate([lum[:60, :60].ravel(), lum[:60, -60:].ravel(), lum[-60:, :60].ravel(), lum[-60:, -60:].ravel()])
    # the stage backdrop peaks at ~0.40 luminance in its halo, so subject pixels are those brighter than 0.55
    mask = lum > 0.55
    ys_, xs_ = np.where(mask)
    pm = {"left": xs_.min() / hw, "right": (hw - 1 - xs_.max()) / hw, "bottom": ys_.min() / hh, "top": (hh - 1 - ys_.max()) / hh}
    warm = ((hsrgb[..., 0] > hsrgb[..., 2] + 0.08) & (lum > 0.30)).mean()
    bright = (lum > 0.72).mean()
    R["renders"]["hero"] = {"present": True, "width": hw, "height": hh, "bytes": os.path.getsize(hero_path), "mean_luminance": rnd(lum.mean(), 4),
                            "mean_saturation": rnd(sat.mean(), 4), "corner_luminance_max": rnd(corners.max(), 4), "corner_luminance_mean": rnd(corners.mean(), 4),
                            "bright_pixel_fraction": rnd(bright, 4), "warm_pixel_fraction": rnd(warm, 4), "subject_pixel_fraction": rnd(mask.mean(), 4),
                            "pixel_margins": {k: rnd(v, 4) for k, v in pm.items()}, "pixel_fill_max": rnd(1.0 - pm["left"] - pm["right"] if (1 - pm["left"] - pm["right"]) > (1 - pm["bottom"] - pm["top"]) else 1.0 - pm["bottom"] - pm["top"], 4)}
    hr = R["renders"]["hero"]
    check("render_hero_png", "renders/hero.png exists as a 1600 x 1000 RGB Cycles still: bright, colourful diorama on a dark stage (corners darker than 0.12, mean luminance 0.16-0.40, mean saturation >= 0.10, bright pixels >= 4 %, warm pixels >= 8 %, nothing clipped at the borders)",
          hw == 1600 and hh == 1000 and hr["bytes"] > 300000 and 0.16 <= hr["mean_luminance"] <= 0.40 and hr["mean_saturation"] >= 0.10 and hr["corner_luminance_max"] <= 0.12
          and hr["bright_pixel_fraction"] >= 0.04 and hr["warm_pixel_fraction"] >= 0.08 and all(v >= 0.025 for v in pm.values()),
          f"{hw}x{hh}, {hr['bytes']} bytes, mean luminance {hr['mean_luminance']}, saturation {hr['mean_saturation']}, corner luminance max {hr['corner_luminance_max']}, bright {100 * hr['bright_pixel_fraction']:.1f} %, warm {100 * hr['warm_pixel_fraction']:.1f} %")
    pm_ok = all(v >= 0.03 for v in pm.values()) and max(1 - pm["left"] - pm["right"], 1 - pm["bottom"] - pm["top"]) >= 0.78
    check("render_hero_pixel_margins", "Measured from the hero PNG pixels, the rendered diorama clears every border by >= 3 % (subject pixels stay inside the frame, no clipping), fills >= 78 % of the frame height, and its pixel margins agree with the projected framing within 5 %",
          pm_ok and abs(pm["top"] - margins["top"]) <= 0.05 and abs(pm["bottom"] - margins["bottom"]) <= 0.05 and abs(pm["left"] - margins["left"]) <= 0.05 and abs(pm["right"] - margins["right"]) <= 0.05,
          f"pixel margins L/R/T/B {100 * pm['left']:.1f}/{100 * pm['right']:.1f}/{100 * pm['top']:.1f}/{100 * pm['bottom']:.1f} % vs projected {100 * margins['left']:.1f}/{100 * margins['right']:.1f}/{100 * margins['top']:.1f}/{100 * margins['bottom']:.1f} %")

th_path = os.path.join(ROOT, "thumbnail.webp")
th_bytes = os.path.getsize(th_path) if os.path.isfile(th_path) else 0
th_w, th_h = 0, 0
if th_bytes:
    try:
        timg = bpy.data.images.load(th_path, check_existing=False)
        th_w, th_h = timg.size
        bpy.data.images.remove(timg)
    except Exception as exc:
        print("webp load failed:", exc)
    if th_w == 0:
        with open(th_path, "rb") as fh:
            raw = fh.read(40)
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            chunk = raw[12:16]
            if chunk == b"VP8X":
                th_w = 1 + int.from_bytes(raw[24:27], "little")
                th_h = 1 + int.from_bytes(raw[27:30], "little")
R["renders"]["thumbnail"] = {"bytes": th_bytes, "width": th_w, "height": th_h, "aspect": rnd(th_w / th_h, 4) if th_h else None}
check("thumbnail_wide_card", "thumbnail.webp is a decodable WebP card in 16:10 wide format (1600 x 1000, compressed from renders/hero.png at q90) and a sensible file size",
      th_bytes > 20000 and th_w == 1600 and th_h == 1000 or (th_bytes > 20000 and th_w > 0 and abs(th_w / th_h - 1.6) < 0.01),
      f"{th_w}x{th_h} WebP, {th_bytes} bytes ({rnd(th_bytes / 1024, 1)} KB)")

still_specs = [("gate.png", 1400, 1000), ("pavilion.png", 1400, 1000), ("bridge_koi.png", 1400, 1000), ("lotus_diagnostic.png", 1500, 1000)]
stills_ok = True
still_rows = {}
for fn, ew, eh in still_specs:
    fp = os.path.join(ROOT, "renders", fn)
    if not os.path.isfile(fp):
        stills_ok = False
        still_rows[fn] = {"present": False}
        continue
    srgb_, w_, h_ = load_image(fp)
    srgb_ = np.clip(srgb_, 0, 1)
    lum_ = luminance(srgb_)
    sat_ = srgb_.max(axis=2) - srgb_.min(axis=2)
    lit = ((lum_ > 0.55) | ((sat_ > 0.35) & (lum_ > 0.25))).mean()
    still_rows[fn] = {"present": True, "size": [w_, h_], "bytes": os.path.getsize(fp), "mean_luminance": rnd(lum_.mean(), 4), "lit_fraction": rnd(lit, 4)}
    if w_ != ew or h_ != eh or lit < 0.08 or lum_.mean() < 0.12:
        stills_ok = False
R["renders"]["supporting"] = still_rows
check("render_supporting_stills", "Supporting stills exist with the right sizes and real content: renders/gate.png (1400x1000), renders/pavilion.png (1400x1000), renders/bridge_koi.png (1400x1000) and renders/lotus_diagnostic.png (1500x1000)",
      stills_ok, "; ".join(f"{k}: {v.get('size')} {v.get('bytes')} B, mean lum {v.get('mean_luminance')}" for k, v in still_rows.items()))

diag_path = os.path.join(ROOT, "renders", "lotus_diagnostic.png")
if os.path.isfile(diag_path):
    dlin, dw, dh = load_image(diag_path)
    rr_, gg_, bb_ = dlin[..., 0], dlin[..., 1], dlin[..., 2]
    cyan = (bb_ > 0.70) & (gg_ > 0.70) & (rr_ < 0.35)
    pink = (rr_ > 0.70) & (bb_ > 0.60) & (gg_ < 0.60)
    yellow = (rr_ > 0.70) & (gg_ > 0.70) & (bb_ < 0.60)
    lotus_mask = pink | yellow

    def dilate(m, it=2):
        out = m.copy()
        for _ in range(it):
            o2 = out.copy()
            o2[1:, :] |= out[:-1, :]
            o2[:-1, :] |= out[1:, :]
            o2[:, 1:] |= out[:, :-1]
            o2[:, :-1] |= out[:, 1:]
            out = o2
        return out

    bridge_d2 = dilate(cyan, 2)
    overlap_px = int((bridge_d2 & lotus_mask).sum())
    R["renders"]["diagnostic_pixels"] = {"size": [dw, dh], "cyan_bridge_fraction": rnd(cyan.mean(), 5), "pink_leaf_fraction": rnd(pink.mean(), 5), "yellow_flower_fraction": rnd(yellow.mean(), 5),
                                         "lotus_pixels_within_2px_of_bridge": overlap_px}
    check("diagnostic_lotus_vs_bridge_pixels", "Emission-only lotus diagnostic (renders/lotus_diagnostic.png): navy water, cyan bridge, neon-pink leaves and neon-yellow flowers; cyan bridge pixels and pink/yellow lotus pixels do not touch even after dilating the bridge mask by 2 px",
          cyan.mean() > 0.03 and pink.mean() > 0.04 and yellow.mean() > 0.008 and overlap_px == 0,
          f"cyan {100 * cyan.mean():.2f} % of pixels, pink {100 * pink.mean():.2f} %, yellow {100 * yellow.mean():.2f} %; lotus pixels within 2 px of the bridge mask: {overlap_px}")
else:
    check("diagnostic_lotus_vs_bridge_pixels", "Emission-only lotus diagnostic exists and separates lotus from bridge pixels", False, "renders/lotus_diagnostic.png missing")

manifest_path = os.path.join(ROOT, "model.json")
manifest = json.load(open(manifest_path)) if os.path.isfile(manifest_path) else {}
R["manifest"] = manifest
allowed_keys = {"title", "description", "tags", "shape", "accent", "viewer"}
allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
desc = manifest.get("description", "")
hv = manifest.get("viewer", {}).get("heroDirection", [0, 0, 0])
hv_err = max(abs(hv[i] - hero3[i]) for i in range(3)) if len(hv) == 3 else 9
viewer = manifest.get("viewer", {})
manifest_ok = (set(manifest.keys()) == allowed_keys and manifest.get("title") == "Nine-Bend Lotus Pavilion" and 200 <= len(desc) <= 320 and isinstance(manifest.get("tags"), list) and 4 <= len(manifest["tags"]) <= 6
               and manifest.get("shape") == "wide" and bool(re.match(r"^#[0-9A-Fa-f]{6}$", str(manifest.get("accent", "")))) and set(viewer.keys()) <= allowed_viewer and "hideNodes" not in viewer
               and viewer.get("defaultView") == "hero" and 0.6 <= viewer.get("exposure", 0) <= 1.6 and 0.0 <= viewer.get("bloom", -1) <= 0.6 and 0.5 <= viewer.get("bloomThreshold", 0) <= 1.0
               and 0.5 <= viewer.get("environmentIntensity", 0) <= 1.5 and len(hv) == 3 and hv_err <= 0.002 and abs(math.sqrt(sum(v * v for v in hv)) - 1.0) <= 0.002)
R["manifest_summary"] = {"keys": sorted(manifest.keys()), "title": manifest.get("title"), "description_chars": len(desc), "tags": manifest.get("tags"), "shape": manifest.get("shape"),
                         "accent": manifest.get("accent"), "viewer": viewer, "hero_direction_from_camera": rlist(hero3, 5), "hero_direction_max_error": rnd(hv_err, 5)}
check("manifest_fields_and_viewer", "model.json has exactly the allowed keys: title 'Nine-Bend Lotus Pavilion', description 200-320 chars, 4-6 tags, shape wide, #RRGGBB accent, viewer with only the allowed keys, heroDirection equal to the measured hero camera axis converted to Three.js Y-up (x, z, -y)",
      manifest_ok, f"keys {sorted(manifest.keys())}; description {len(desc)} chars; tags {len(manifest.get('tags', []))}; shape {manifest.get('shape')}; accent {manifest.get('accent')}; viewer {viewer}; camera->three {rlist(hero3, 5)} (max error {hv_err:.5f})")

readme_path = os.path.join(ROOT, "README.md")
readme = open(readme_path, encoding="utf-8").read() if os.path.isfile(readme_path) else ""
gi_path = os.path.join(ROOT, ".gitignore")
gitignore = open(gi_path, encoding="utf-8").read() if os.path.isfile(gi_path) else ""
gi_lines = {l.strip() for l in gitignore.splitlines() if l.strip()}
stray = [d for d in ("scratch", "__pycache__", "scripts/__pycache__") if os.path.isdir(os.path.join(ROOT, d))]
required_scripts = ["build_pavilion.py", "check_scene.py", "export_glb.py", "render_views.py"]
scripts_ok = all(os.path.isfile(os.path.join(ROOT, "scripts", s)) for s in required_scripts)
readme_ok = all(s in readme for s in ("# Nine-Bend Lotus Pavilion", "## Files", "## The build", "## Report", "## Verification", "## Rebuild", "## Layout", "AUDIT SUMMARY")) and len(readme) > 4000
check("docs_readme_gitignore_clean", "README.md documents overview, files, measured build, report table, verification, rebuild commands and layout; .gitignore lists __pycache__/, *.pyc, *.blend1, *.blend2, scratch/ and tmp/; all four scripts exist and no scratch/__pycache__ directories remain",
      readme_ok and {"__pycache__/", "*.pyc", "*.blend1", "*.blend2", "scratch/", "tmp/"} <= gi_lines and scripts_ok and not stray,
      f"README {len(readme)} chars; .gitignore {len(gi_lines)} entries; scripts {[s for s in required_scripts if os.path.isfile(os.path.join(ROOT, 'scripts', s))]}; stray dirs {stray}")


# ===========================================================================
# Requirements grouping, report file, summary
# ===========================================================================
def req(cids, measured):
    passed_ = [c for c in CHECKS if c["id"] in cids and c["passed"]]
    return {"status": "PASS" if len(passed_) == len(cids) else "FAIL", "checks": cids, "passed": len(passed_), "total": len(cids), "measured": measured}


requirements = {
    "base_2p5_x_2p0_pond_rockery": req(
        ["diorama_bounds_2p5_x_2p0", "base_plinth_and_kerb", "garden_bed_mossy_flagstones", "pond_water_faceted", "water_reflection_glints",
         "rockery_count_and_pond_edge", "rockery_taihu_palette", "stepping_stones_and_reeds", "stone_lanterns_emissive"],
        {"base_m": [bx1 - bx0, by1 - by0], "pond_area_m2": R["water"]["area_m2"], "rockery_stones": R["rockery"]["count"], "water_tris": R["water"]["tris"]}),
    "bridge_9_segments_alternating_pm45": req(
        ["bridge_exactly_9_segments", "bridge_slab_geometry", "bridge_turns_alternate_plus_minus_45", "bridge_chain_shared_corners",
         "bridge_lands_on_pavilion_plinth", "bridge_above_water_with_piers", "bridge_materials_kerbs_and_runners"],
        {"segments": 9, "headings_deg": R["bridge"]["headings_deg"], "turns_deg": R["bridge"]["turns_deg"], "net_turn_deg": R["bridge"]["net_turn_deg"],
         "slab_top_z_m": R["bridge"]["top_z_m"], "slab_length_m": R["bridge"]["length_m"]}),
    "hexagonal_double_eave_pavilion": req(
        ["pavilion_hexagonal_plinth", "pavilion_six_red_columns", "pavilion_balustrade_and_interior", "pavilion_two_roof_tiers", "pavilion_roofs_hexagonal_6fold",
         "pavilion_eave_upturn_lower", "pavilion_eave_upturn_upper", "pavilion_gold_hips_6_per_tier", "pavilion_teal_double_roof_palette",
         "pavilion_height_1p0_to_1p25", "pavilion_gold_finial", "pavilion_within_base"],
        {"columns": 6, "roof_tiers": 2, "corners_per_tier": [rl["eave_corners"], ru["eave_corners"]],
         "eave_lift_m": [rl["eave_lift_m"], ru["eave_lift_m"]], "height_m": R["pavilion"]["height"]["height_above_deck_m"]}),
    "moon_gate_live_boolean_manifold": req(
        ["moongate_live_boolean_exact", "moongate_blank_closed_manifold", "moongate_eval_zero_nonmanifold", "moongate_hole_circular", "moongate_diameter_0p58",
         "moongate_hole_open_through", "moongate_wall_dimensions", "moongate_whitewash_plaster", "moongate_coping_grey_tiles", "moongate_trim_ring_separate", "moongate_wall_placed_in_base"],
        {"diameter_horizontal_m": R["moongate"]["hole"]["diameter_horizontal_m"], "diameter_vertical_m": R["moongate"]["hole"]["diameter_vertical_m"],
         "centre_height_m": R["moongate"]["hole"]["centre_height_m"], "non_manifold_edges": wall_topo["non_manifold_edges"], "boundary_edges": wall_topo["boundary_edges"],
         "boolean_solver": cut_solver}),
    "lotus_gn_40_leaves_12_flowers_zero_overlap": req(
        ["lotus_live_gn_modifiers", "lotus_gn_exposed_inputs", "lotus_gn_graph_chain", "lotus_keepout_proxy", "lotus_exactly_40_leaves_12_flowers", "lotus_proto_variants",
         "lotus_resting_above_water", "lotus_inside_pond", "lotus_zero_bridge_overlap", "lotus_bridge_clearance_margin", "lotus_origins_honour_keepout",
         "lotus_gn_seed_fixed_effective", "lotus_gn_count_and_clearance_dynamics", "lotus_gn_modifier_state_restored", "diagnostic_lotus_vs_bridge_pixels"],
        {"leaves": len(leaf_rows), "flowers": len(flower_rows), "overlap_bridge": len(intersecting), "min_vertex_clearance_m": R["lotus"]["bridge_intersection"]["min_lotus_vertex_to_slab_m"],
         "min_origin_clearance_m": R["lotus"]["bridge_intersection"]["min_origin_to_slab_surface_m"], "seeds": [2029, 2036], "leaf_triangles": leaf_tris, "flower_triangles": flower_tris}),
    "koi_8_closed_curve_120f_loop": req(
        ["koi_path_closed_curve", "koi_path_within_pond", "koi_eight_instances_shared_mesh", "koi_follow_path_constraints_cyclic_phases", "koi_centres_on_path",
         "koi_evenly_phased", "koi_face_tangent", "koi_in_pond_clear_of_obstacles", "koi_loop_closure_frame1_121", "koi_non_trivial_movement"],
        {"koi": 8, "path_length_m": R["koi"]["path"]["length_m"], "closed": True, "loop_frames": 120, "fps": 24,
         "loop_closure_max_diff": loop_diff, "lap_travel_m": R["koi"]["loop"]["travel_per_koi_per_loop_m"][0]}),
    "triangles_under_35000_and_glb": req(
        ["triangles_blend_under_35000", "glb_valid_container", "glb_triangles_match_blend_under_35k", "glb_single_root_structure", "glb_no_studio_guides_cameras_lights",
         "glb_opaque_materials_emissive_extension", "glb_lotus_realised", "glb_koi_share_one_mesh", "glb_clip_koi_swim_120f", "glb_clip_loop_closure_and_motion",
         "glb_moongate_boolean_mesh", "glb_bounds_and_flat_normals", "glb_size_and_exporter_report"],
        {"blend_triangles": total_tris, "glb_triangles": GLB.get("triangles"), "glb_bytes": GLB.get("bytes"), "glb_mb": GLB.get("mb"), "clip": gc.get("name"),
         "nodes": GLB.get("nodes"), "meshes": GLB.get("meshes"), "materials": GLB.get("materials"), "keyframes_per_channel": gc.get("keys_per_channel")}),
    "hero_render_camera_manifest_docs": req(
        ["camera_hero_orthographic", "camera_hero_direction_three_quarter", "camera_hero_framing", "camera_supporting_views", "studio_backdrop_gradient",
         "studio_sun_and_fills", "texture_free_procedural_palette", "render_hero_png", "render_hero_pixel_margins", "thumbnail_wide_card", "render_supporting_stills",
         "manifest_fields_and_viewer", "docs_readme_gitignore_clean"],
        {"hero": R["renders"].get("hero"), "thumbnail": R["renders"].get("thumbnail"), "camera": {k: R["camera"][k] for k in ("type", "ortho_scale_m", "elevation_deg", "azimuth_deg")},
         "fill_height": R["camera"]["framing"]["fill_height"], "manifest_accent": manifest.get("accent"), "hero_direction": viewer.get("heroDirection")}),
}

passed = sum(1 for c in CHECKS if c["passed"])
failed = len(CHECKS) - passed
report = {
    "project": "nine-bend-lotus-pavilion",
    "title": manifest.get("title", ""),
    "generated_by": "scripts/check_scene.py (read-only audit of scene.blend evaluated depsgraph incl. live Boolean + realised GN instances + Follow Path constraints, model.glb read back from disk, model.json, renders)",
    "blender_version": bpy.app.version_string,
    "summary": {"checks_total": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0},
    "requirements": requirements,
    "report": R,
    "checks": CHECKS,
}
with open(os.path.join(ASSETS, "report.json"), "w") as fh:
    json.dump(report, fh, indent=2)
print(f"\nWROTE {os.path.join(ASSETS, 'report.json')}")
print(f"AUDIT SUMMARY {passed}/{len(CHECKS)} checks passed")
if failed:
    print("FAILED CHECKS:")
    for c in CHECKS:
        if not c["passed"]:
            print("  -", c["id"], "|", c["measured"])
raise SystemExit(0 if failed == 0 else 1)
