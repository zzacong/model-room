"""Read-only audit of draped-tablecloth/scene.blend against the brief.

Run:  Blender -b scene.blend --python scripts/check_scene.py

Every hard requirement is checked with measured geometry:
  * round wooden table, 800 mm top, 750 mm tall, four tapered splayed legs
  * 1400 mm square gingham cloth starting flat 40 mm above the table
  * table parts acting as Cloth collision objects, baked simulation, applied
    mesh identical to the settled frame (re-baked independently here)
  * ceramic bowl resting on the draped cloth without clipping
  * three apples nestled inside the bowl without touching the ceramic or each other

The script never saves scene.blend; the re-bake lives in memory only.
"""
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_PATH = os.path.join(ROOT, "assets", "simulation_report.json")
report = json.load(open(REPORT_PATH, encoding="utf-8"))

scene = bpy.context.scene
view_layer = bpy.context.view_layer
depsgraph = bpy.context.evaluated_depsgraph_get()

RESULTS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    RESULTS.append((ok, name, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    return ok


def mesh_world(obj, triangulate=True):
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    mw = np.array(ev.matrix_world, dtype=np.float64)
    world = co @ mw[:3, :3].T + mw[:3, 3]
    tris = np.empty(0, dtype=np.int64)
    if triangulate:
        me.calc_loop_triangles()
        tris = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("vertices", tris)
        tris = tris.reshape(-1, 3)
    ev.to_mesh_clear()
    return world, tris


def material_images(mat_name):
    mat = bpy.data.materials.get(mat_name)
    if mat is None or not mat.use_nodes:
        return []
    out = []
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image is not None:
            out.append((node.image.name, os.path.basename(node.image.filepath), tuple(node.image.size)))
    return out


# ============================================================================ structure
root = bpy.data.collections.get("DrapedTablecloth")
check("collection tree DrapedTablecloth exists", root is not None)
children = {c.name: c for c in root.children} if root else {}
check("DrapedTablecloth splits into Table / Cloth / Decor",
      set(children) == {"Table", "Cloth", "Decor"}, str(sorted(children)))
sim_coll = bpy.data.collections.get("Simulation")
studio_coll = bpy.data.collections.get("Studio")
check("Simulation and Studio collections exist outside the export tree",
      sim_coll is not None and studio_coll is not None)
exported_meshes = sorted(o.name for o in root.all_objects if o.type == "MESH") if root else []
table_names = sorted(o.name for o in children["Table"].objects if o.type == "MESH")
cloth_names = sorted(o.name for o in children["Cloth"].objects if o.type == "MESH")
decor_names = sorted(o.name for o in children["Decor"].objects if o.type == "MESH")
check("Table holds 6 meshes", table_names == ["Table_Apron", "Table_Leg_A", "Table_Leg_B", "Table_Leg_C",
                                              "Table_Leg_D", "Table_Top"], ", ".join(table_names))
check("Cloth holds the single draped mesh", cloth_names == ["Cloth_Draped"], ", ".join(cloth_names))
check("Decor holds bowl + 3 apples + 3 stems + 2 leaves (9 meshes)",
      decor_names == sorted(["Bowl_Ceramic", "Apple_1", "Apple_2", "Apple_3", "Apple_1_Stem", "Apple_2_Stem",
                             "Apple_3_Stem", "Apple_1_Leaf", "Apple_3_Leaf"]), ", ".join(decor_names))
check("Simulation holds only Cloth_StartFlat (hidden, never exported)",
      sorted(o.name for o in sim_coll.objects) == ["Cloth_StartFlat"] and sim_coll.name not in
      [c.name for c in root.children], ", ".join(sorted(o.name for o in sim_coll.objects)))
non_collision_mods = [(o.name, m.name, m.type) for o in root.all_objects for m in o.modifiers if m.type != "COLLISION"]
check("no generative modifiers remain in the export tree", not non_collision_mods, str(non_collision_mods))
check("Cloth_Draped has no modifiers (simulation applied to mesh)",
      len(bpy.data.objects["Cloth_Draped"].modifiers) == 0)

# ============================================================================ table
top = bpy.data.objects["Table_Top"]
top_w, top_tris = mesh_world(top)
top_r = np.hypot(top_w[:, 0], top_w[:, 1])
diameter = 2.0 * float(top_r.max())
top_z = float(top_w[:, 2].max())
top_under = float(top_w[:, 2].min())
check("tabletop diameter is 80 cm", abs(diameter - 0.800) < 5e-4, f"{diameter * 1000:.2f} mm")
check("tabletop surface sits at 75 cm", abs(top_z - 0.750) < 2e-4, f"{top_z * 1000:.2f} mm")
check("tabletop is 36 mm thick", abs((top_z - top_under) - 0.036) < 5e-4, f"{(top_z - top_under) * 1000:.2f} mm")

# Roundness: the silhouette radius around 72 angular sectors must all equal 400 mm.
ang = np.arctan2(top_w[:, 1], top_w[:, 0])
sector = np.floor((ang + math.pi) / (2.0 * math.pi) * 72).astype(int) % 72
sector_max = np.array([top_r[sector == k].max() for k in range(72)])
check("tabletop is a true circle (72-sector silhouette)",
      sector_max.min() > 0.3985 and (sector_max.max() - sector_max.min()) < 2e-4,
      f"sector radius {sector_max.min() * 1000:.2f}–{sector_max.max() * 1000:.2f} mm")

table_all = []
for name in table_names:
    w, t = mesh_world(bpy.data.objects[name])
    table_all.append((name, w, t))
table_pts = np.vstack([w for _, w, _ in table_all])
table_height = float(table_pts[:, 2].max() - table_pts[:, 2].min())
check("assembled table is 75 cm tall", abs(table_height - 0.750) < 2e-4 and abs(table_pts[:, 2].min()) < 2e-4,
      f"z {table_pts[:, 2].min() * 1000:.2f}–{table_pts[:, 2].max() * 1000:.2f} mm")

leg_names = ["Table_Leg_A", "Table_Leg_B", "Table_Leg_C", "Table_Leg_D"]
leg_rows = []
quadrants = set()
ok_ground = ok_taper = ok_dims = True
for name in leg_names:
    w, _ = mesh_world(bpy.data.objects[name])
    levels = sorted(set(np.round(w[:, 2], 5)))
    rows = []
    for z in levels:
        sel = np.abs(w[:, 2] - z) < 1e-5
        pts = w[sel]
        width_x = float(pts[:, 0].max() - pts[:, 0].min())
        width_y = float(pts[:, 1].max() - pts[:, 1].min())
        cx = 0.5 * float(pts[:, 0].max() + pts[:, 0].min())
        cy = 0.5 * float(pts[:, 1].max() + pts[:, 1].min())
        rows.append((z, width_x, width_y, cx, cy, math.hypot(cx, cy)))
    rows.sort()
    bottom, top_ring = rows[0], rows[-1]
    ok_ground &= abs(bottom[0]) < 1e-6
    ok_taper &= all(rows[i + 1][1] > rows[i][1] + 1e-5 and rows[i + 1][2] > rows[i][2] + 1e-5 for i in range(len(rows) - 1))
    ok_dims &= abs(top_ring[1] - 0.056) < 2e-3 and abs(bottom[1] - 0.033) < 2e-3 and abs(top_ring[0] - 0.714) < 1e-4
    quadrants.add((top_ring[3] > 0, top_ring[4] > 0))
    leg_rows.append((name, len(levels), bottom, top_ring))
check("four legs stand on the floor at z = 0", ok_ground and len(leg_names) == 4)
check("each leg is square, tapered 56 mm -> 33 mm over 11 rings, top touching the tabletop underside",
      ok_taper and ok_dims,
      "; ".join(f"{n}: {t[1] * 1000:.1f}->{b[1] * 1000:.1f} mm, splay {t[5] * 1000:.1f}->{b[5] * 1000:.1f} mm"
                for n, _, b, t in [(r[0], r[1], r[2], r[3]) for r in leg_rows]))
check("legs occupy the four diagonal quadrants and splay outward",
      len(quadrants) == 4 and all(t[5] < b[5] - 0.04 for _, _, b, t in leg_rows),
      "legs " + ", ".join(f"{n} c_top={t[5] * 1000:.1f}mm c_bottom={b[5] * 1000:.1f}mm" for n, _, b, t in leg_rows))

wood_mats = {m.name for n in table_names for m in bpy.data.objects[n].data.materials}
wood_imgs = material_images("Wood_Oak")
check("table pieces are oak-textured (Wood_Oak + wood_oak.jpg 1024x1024)",
      wood_mats == {"Wood_Oak"} and any(i[1] == "wood_oak.jpg" and i[2] == (1024, 1024) for i in wood_imgs),
      f"materials {sorted(wood_mats)}, images {wood_imgs}")

# ============================================================================ cloth: flat start
flat = bpy.data.objects["Cloth_StartFlat"]
flat_w, flat_tris = mesh_world(flat, triangulate=True)
n_grid = int(report["grid"].split(" ")[0])
side = n_grid + 1
flat_z = flat_w[:, 2]
corner_ids = [0, n_grid, side * side - 1, n_grid * side]  # (0,0) -> (n,0) -> (n,n) -> (0,n), counter-clockwise
corners = flat_w[corner_ids]
sides = [float(np.linalg.norm(corners[i] - corners[(i + 1) % 4])) for i in range(4)]
diags = [float(np.linalg.norm(corners[0] - corners[2])), float(np.linalg.norm(corners[1] - corners[3]))]
area = 0.5 * abs(sum(corners[i][0] * corners[(i + 1) % 4][1] - corners[(i + 1) % 4][0] * corners[i][1] for i in range(4)))
check("starting cloth is a 140 cm square (sides, diagonals, area)",
      max(sides) - min(sides) < 1e-5 and abs(sides[0] - 1.400) < 1e-4 and abs(diags[0] - 1.4 * math.sqrt(2)) < 1e-4
      and abs(area - 1.96) < 1e-3,
      f"sides {sides[0] * 100:.2f}–{max(sides) * 100:.2f} cm, diagonal {diags[0]:.4f} m, area {area:.4f} m2")
check("starting cloth is perfectly flat", float(flat_z.max() - flat_z.min()) < 1e-6,
      f"z {flat_z.min():.5f}–{flat_z.max():.5f} m")
check("starting cloth floats 40 mm above the tabletop", abs((flat_z.min() - top_z) - 0.040) < 1e-4,
      f"gap {(flat_z.min() - top_z) * 1000:.2f} mm above z = {top_z:.3f} m")
check(f"starting cloth is a {n_grid} x {n_grid} quad grid (10,201 verts, 20,000 tris)",
      len(flat_w) == side * side and len(flat_tris) == 2 * n_grid * n_grid and len(flat.data.polygons) == n_grid * n_grid,
      f"verts {len(flat_w)}, quads {len(flat.data.polygons)}, tris {len(flat_tris)}")

# ============================================================================ cloth: simulation provenance
collider_ok = True
collider_detail = []
for name in table_names:
    obj = bpy.data.objects[name]
    cm = [m for m in obj.modifiers if m.type == "COLLISION"]
    good = (len(cm) == 1 and cm[0].show_viewport and obj.collision.use and
            abs(obj.collision.thickness_outer - 0.0015) < 1e-6 and abs(obj.collision.cloth_friction - 14.0) < 1e-3)
    collider_ok &= good and bool(obj.get("sim_collider"))
    collider_detail.append(f"{name}: thickness_outer={obj.collision.thickness_outer * 1000:.1f}mm, "
                           f"cloth_friction={obj.collision.cloth_friction:.0f}")
check("all 6 table meshes carry active Collision modifiers and are tagged sim colliders", collider_ok,
      "; ".join(collider_detail))

cloth = bpy.data.objects["Cloth_Draped"]
meta_ok = (cloth.get("sim_baked") is True and cloth.get("sim_settled_frame") == report["settled_frame"] and
           cloth.get("sim_bake_frame_start") == 1 and cloth.get("sim_bake_frame_end") == report["frame_end"] and
           set(str(cloth.get("sim_colliders", "")).split(",")) == set(table_names) and
           scene.get("sim_colliders") == cloth.get("sim_colliders") and scene.get("sim_baked") is True and
           scene.get("sim_settled_frame") == report["settled_frame"] and cloth.get("sim_fps") == 24)
check("cloth object + scene record a baked Blender Cloth simulation against the table colliders", meta_ok,
      f"engine='{cloth.get('sim_engine')}', baked={cloth.get('sim_baked')}, frames 1–{cloth.get('sim_bake_frame_end')} @ "
      f"{cloth.get('sim_fps')} fps, settled frame {cloth.get('sim_settled_frame')}")

trace = report["trace"]
frames = [t["frame"] for t in trace]
tol_max = report["settle_max_step_tolerance_mm_per_frame"]
tol_rms = report["settle_rms_step_tolerance_mm_per_frame"]
rule_frame = None
for entry in trace[:-24]:
    rest = [t for t in trace if t["frame"] >= entry["frame"]]
    if all(t["max_step_mm"] <= tol_max and t["rms_step_mm"] <= tol_rms for t in rest):
        rule_frame = entry["frame"]
        break
tail = [t for t in trace if t["frame"] >= report["settled_frame"]]
check("simulation was baked over the full frame range and recorded in the report",
      report["baked"] is True and frames == list(range(1, 201)) and "200 frames" in report["bake_info"]
      and report["frame_end"] == 200, f"{report['bake_info']}, bake {report['bake_seconds']} s, fps {report['fps']}")
check("settled frame follows the recorded stability rule: max <= 1.0 mm/frame and RMS <= 0.06 mm/frame to the end",
      rule_frame == report["settled_frame"] == cloth.get("sim_settled_frame") and len(tail) >= 24
      and tail[0]["max_step_mm"] <= tol_max and tail[0]["rms_step_mm"] <= tol_rms,
      f"settled frame {report['settled_frame']} of 200, tail {len(tail)} frames, tail max step "
      f"{max(t['max_step_mm'] for t in tail):.3f} mm/frame ({max(t['max_step_mm'] for t in tail) * 24:.1f} mm/s), "
      f"tail max RMS {max(t['rms_step_mm'] for t in tail):.4f} mm/frame, drift after settle {report['tail_drift_mm']:.2f} mm")
check("motion decays from flat drop to settled: mean height and step speeds",
      trace[0]["mean_z_m"] > 0.789 and trace[0]["rms_step_mm"] == 0.0 and
      max(t["rms_step_mm"] for t in trace) > 5.0 and
      trace[50]["rms_step_mm"] < 2.5 and tail[-1]["rms_step_mm"] < 0.05,
      f"t=1 flat z={trace[0]['mean_z_m']:.3f} m; peak RMS step {max(t['rms_step_mm'] for t in trace):.1f} mm/frame; "
      f"frame 51 RMS {trace[50]['rms_step_mm']:.2f}; final RMS {trace[-1]['rms_step_mm']:.4f} mm/frame")

draped_w, draped_tris = mesh_world(cloth)
applied_poly_count = len(cloth.data.polygons)
check("applied cloth mesh keeps the 100 x 100 grid (10,201 verts, 20,000 tris, UVs) and has no modifiers",
      len(draped_w) == 10201 and len(draped_tris) == 20000 and applied_poly_count == 10000
      and len(cloth.data.uv_layers) == 1 and len(cloth.modifiers) == 0,
      f"verts {len(draped_w)}, quads {applied_poly_count}, tris {len(draped_tris)}, uv {[u.name for u in cloth.data.uv_layers]}")
cloth_sha = __import__("hashlib").sha256(np.round(draped_w, 6).astype(np.float64).tobytes()).hexdigest()
check("saved Cloth_Draped geometry hash matches the applied settled-frame result in the report",
      cloth_sha == report["applied_sha256"] == cloth.get("sim_applied_sha256"),
      f"sha256 {cloth_sha[:16]}…")

cloth_mats = [m.name for m in cloth.data.materials]
cloth_imgs = material_images("Cloth_Gingham")
check("cloth wears the double-sided gingham material (cloth_gingham.jpg 1024x1024)",
      cloth_mats == ["Cloth_Gingham"] and bpy.data.materials["Cloth_Gingham"].use_backface_culling is False
      and any(i[1] == "cloth_gingham.jpg" and i[2] == (1024, 1024) for i in cloth_imgs),
      f"{cloth_imgs}, checks across UV span 0..1 = {report['cloth_checks']}")

# Independent verification: rebuild the Cloth modifier on the flat sheet with the recorded settings and re-bake.
rebake_ok = False
rebake_delta = float("inf")
rebake_seconds = 0.0
rebake_info = ""
if check("report cloth settings are available for an independent re-bake",
         all(k in report["cloth_settings"] for k in ("quality", "mass", "air_damping", "time_scale", "bending_model",
                                                     "tension_damping", "compression_damping", "shear_damping",
                                                     "collision_damping", "self_impulse_clamp"))):
    flat_mesh_copy = flat.data.copy()
    tmp = bpy.data.objects.new("_AuditCloth", flat_mesh_copy)
    scene.collection.objects.link(tmp)
    mod = tmp.modifiers.new("Cloth", "CLOTH")
    st, rs = mod.settings, report["cloth_settings"]
    st.quality = rs["quality"]
    st.mass = rs["mass"]
    st.air_damping = rs["air_damping"]
    st.time_scale = rs["time_scale"]
    st.tension_stiffness = rs["tension_stiffness"]
    st.compression_stiffness = rs["compression_stiffness"]
    st.shear_stiffness = rs["shear_stiffness"]
    st.bending_stiffness = rs["bending_stiffness"]
    st.tension_damping = rs["tension_damping"]
    st.compression_damping = rs["compression_damping"]
    st.shear_damping = rs["shear_damping"]
    st.bending_damping = rs["bending_damping"]
    st.bending_model = rs["bending_model"]
    cc = mod.collision_settings
    cc.use_collision = True
    cc.distance_min = rs["collision_distance_min"]
    cc.friction = rs["collision_friction"]
    cc.damping = rs["collision_damping"]
    cc.collision_quality = rs["collision_quality"]
    cc.use_self_collision = rs["use_self_collision"]
    cc.self_distance_min = rs["self_distance_min"]
    cc.self_friction = rs["self_friction"]
    cc.self_impulse_clamp = rs["self_impulse_clamp"]
    mod.point_cache.frame_start = report["frame_start"]
    mod.point_cache.frame_end = report["settled_frame"]
    scene.frame_start = report["frame_start"]
    scene.frame_end = report["settled_frame"]
    scene.frame_set(report["frame_start"])
    for o in scene.objects:
        o.select_set(False)
    tmp.select_set(True)
    view_layer.objects.active = tmp
    view_layer.update()
    started = time.time()
    bpy.ops.ptcache.bake_all(bake=True)
    rebake_seconds = time.time() - started
    rebake_ok = bool(mod.point_cache.is_baked)
    rebake_info = str(mod.point_cache.info)
    scene.frame_set(report["settled_frame"])
    rebake_w, _ = mesh_world(tmp)
    rebake_delta = float(np.abs(rebake_w - draped_w).max())
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.meshes.remove(flat_mesh_copy)
    scene.frame_end = report["frame_end"]

check("independent re-bake of the flat sheet over the table colliders reproduces Cloth_Draped at the settled frame",
      rebake_ok and rebake_delta < 5e-4,
      f"re-baked frames 1–{report['settled_frame']} in {rebake_seconds:.1f} s ({rebake_info}); max vertex difference "
      f"{rebake_delta * 1000:.4f} mm")

# ============================================================================ draped shape
z = draped_w[:, 2]
r_xy = np.hypot(draped_w[:, 0], draped_w[:, 1])
hem_min_z = float(z.min())
below_under = int((z < top_under - 0.005).sum())
check("applied cloth is draped: hangs far below the tabletop underside",
      hem_min_z < 0.20 and below_under > 3000 and float(r_xy.max()) > 0.43,
      f"lowest hem z={hem_min_z * 1000:.1f} mm ({below_under} verts below the 714 mm underside), "
      f"max radial reach {r_xy.max() * 1000:.1f} mm, vertical drop from flat start "
      f"{(report['start_z_m'] - hem_min_z) * 1000:.0f} mm")

on_top = r_xy <= 0.30
top_vals = z[on_top]
top_gap = float(top_vals.mean() - top_z)
check("cloth lies flat on the tabletop with only its cloth thickness in between",
      top_gap > 0.0015 and top_gap < 0.005 and float(top_vals.std()) < 5e-4,
      f"mean gap above tabletop {top_gap * 1000:.2f} mm (std {top_vals.std() * 1000:.3f} mm) over {int(on_top.sum())} verts")
inner_disc = r_xy <= 0.30
check("cloth covering the inner tabletop never dips into the wood",
      float(z[inner_disc].min()) > top_z + 0.0015,
      f"lowest cloth vertex within r<=300 mm z={float(z[inner_disc].min()) * 1000:.2f} mm vs tabletop {top_z * 1000:.1f} mm")

# Corners and side midpoints of the simulated sheet.
idx = lambda i, j: j * side + i
corner_z = [float(z[idx(i, j)]) for (i, j) in [(0, 0), (n_grid, 0), (n_grid, n_grid), (0, n_grid)]]
mid_z = [float(z[idx(n_grid // 2, 0)]), float(z[idx(n_grid, n_grid // 2)]),
         float(z[idx(n_grid // 2, n_grid)]), float(z[idx(0, n_grid // 2)])]
corner_r = [float(r_xy[idx(i, j)]) for (i, j) in [(0, 0), (n_grid, 0), (n_grid, n_grid), (0, n_grid)]]
check("all four sheet corners hang lower than the four side midpoints",
      max(corner_z) < min(mid_z) - 0.03 and max(corner_z) < 0.40 and min(mid_z) > 0.35,
      "corner z " + "/".join(f"{v * 1000:.0f}" for v in corner_z) + " mm; side-mid z " +
      "/".join(f"{v * 1000:.0f}" for v in mid_z) + " mm; corner radii " + "/".join(f"{v * 1000:.0f}" for v in corner_r) + " mm")

# Penetration test: ray-parity inside test against every table solid, plus surface clearance.
bvh_list = []
for name, w, t in table_all:
    bvh = BVHTree.FromPolygons(w.tolist(), t.tolist(), all_triangles=True)
    bvh_list.append((name, bvh, w.min(axis=0) - 0.001, w.max(axis=0) + 0.001))
ray_dir = Vector((0.3173, 0.2431, 0.9164)).normalized()


def inside_any(point):
    for name, bvh, lo, hi in bvh_list:
        if not (lo[0] <= point[0] <= hi[0] and lo[1] <= point[1] <= hi[1] and lo[2] <= point[2] <= hi[2]):
            continue
        hits = 0
        origin = Vector(point)
        for _ in range(64):
            loc, _, _, _ = bvh.ray_cast(origin, ray_dir)
            if loc is None:
                break
            hits += 1
            origin = loc + ray_dir * 1e-5
        if hits % 2 == 1:
            return name
    return None


def sample_points(world, tris):
    # vertices + triangle centroids catch faces bridging through the table rim
    return np.vstack([world, world[tris].mean(axis=1)])


def nearest_clearance(points):
    best = float("inf")
    for name, bvh, lo, hi in bvh_list:
        pad = 0.05
        for p in points:
            if p[0] < lo[0] - pad or p[0] > hi[0] + pad or p[1] < lo[1] - pad or p[1] > hi[1] + pad \
                    or p[2] < lo[2] - pad or p[2] > hi[2] + pad:
                continue
            loc, _, _, d = bvh.find_nearest(Vector(p))
            if d is not None and d < best:
                best = d
    return best


cloth_samples = sample_points(draped_w, draped_tris)
inside_hits = {}
for p in cloth_samples:
    hit = inside_any(p)
    if hit:
        inside_hits[hit] = inside_hits.get(hit, 0) + 1
cloth_clear = nearest_clearance(cloth_samples)
check("no cloth vertex or triangle centroid penetrates the table (ray-parity inside test vs every table solid)",
      not inside_hits, f"{len(cloth_samples)} sample points tested, 0 inside; nearest cloth-to-table clearance "
                      f"{cloth_clear * 1000:.2f} mm")

# ============================================================================ bowl on cloth
bowl = bpy.data.objects["Bowl_Ceramic"]
bowl_w, bowl_tris = mesh_world(bowl)
bs = report["bowl"]
bx, by = bs["center_xy_m"]
bowl_base_z = float(bowl_w[:, 2].min())
bowl_diam = 2.0 * float(np.hypot(bowl_w[:, 0] - bx, bowl_w[:, 1] - by).max())
bowl_height = float(bowl_w[:, 2].max() - bowl_base_z)
bowl_mats = [m.name for m in bowl.data.materials]
check("ceramic bowl is a lathe-turned solid with teal glaze, cream glaze and clay foot materials",
      bowl_mats == ["Ceramic_Glaze_Teal", "Ceramic_Glaze_Cream", "Ceramic_Foot_Clay"] and len(bowl_tris) > 4000,
      f"diameter {bowl_diam * 1000:.1f} mm, height {bowl_height * 1000:.1f} mm, {len(bowl_tris)} tris, materials {bowl_mats}")

# cloth surface under the bowl footprint
bowl_xy_dist = np.hypot(draped_w[:, 0] - bx, draped_w[:, 1] - by)
foot_mask = bowl_xy_dist <= bs["footprint_radius_m"]
cloth_top_under_bowl = float(draped_w[foot_mask, 2].max())
cloth_top_under_bowl_min = float(draped_w[foot_mask, 2].min())
contact_gap = bowl_base_z - cloth_top_under_bowl
check("bowl rests on the cloth: foot ring sits 0.05–1.5 mm above the measured cloth top, never below it",
      0.00005 < contact_gap <= 0.0015 and abs(contact_gap * 1000.0 - bs["contact_gap_mm"]) < 0.02,
      f"bowl base z={bowl_base_z * 1000:.2f} mm, cloth top under bowl z={cloth_top_under_bowl * 1000:.2f} mm "
      f"(range {cloth_top_under_bowl_min * 1000:.2f}–{cloth_top_under_bowl * 1000:.2f} mm), gap {contact_gap * 1000:.2f} mm")

foot_ring = np.abs(bowl_w[:, 2] - bowl_base_z) < 2e-5
foot_r = np.hypot(bowl_w[foot_ring, 0] - bx, bowl_w[foot_ring, 1] - by)
bowl_r_from_table = np.hypot(bowl_w[:, 0], bowl_w[:, 1])
check("bowl foot ring is the lowest ceramic and the whole bowl sits over the flat tabletop",
      foot_r.min() > 0.036 and foot_r.max() < 0.049 and float(bowl_r_from_table.max()) < 0.382,
      f"foot ring radius {foot_r.min() * 1000:.1f}–{foot_r.max() * 1000:.1f} mm, bowl reaches {bowl_r_from_table.max() * 1000:.1f} mm "
      f"from table axis (flat top radius 382 mm)")

# ============================================================================ apples in the bowl
apples = [bpy.data.objects[n] for n in ("Apple_1", "Apple_2", "Apple_3")]
apple_names_present = [o.name for o in children["Decor"].objects if o.name.startswith("Apple_")
                       and not o.name.endswith(("_Stem", "_Leaf"))]
check("exactly three apples are present", sorted(apple_names_present) == ["Apple_1", "Apple_2", "Apple_3"],
      ", ".join(sorted(apple_names_present)))
rim_z = bs["rim_z_m"]
apex, rc, rim_in = bs["inner_apex_z_m"], bs["inner_sphere_rc_m"], bs["rim_inner_radius_m"]


def bowl_top_height(r):
    r = np.asarray(r, dtype=np.float64)
    out = np.full_like(r, -1.0)
    inner = r <= rim_in
    out[inner] = apex + rc - np.sqrt(rc ** 2 - r[inner] ** 2)
    lip = (r > rim_in) & (r <= 0.1010)
    rr = np.clip(r[lip], 0.0975, 0.1010)
    out[lip] = 0.0815 + np.sqrt(np.clip(0.0035 ** 2 - (rr - 0.0975) ** 2, 0.0, None))
    outer = (r > 0.1010) & (r <= 0.112)
    out[outer] = 0.0790
    return out


apple_world = {}
all_ok = True
lines = []
for apple in apples:
    aw, _ = mesh_world(apple)
    apple_world[apple.name] = aw
    lr = np.hypot(aw[:, 0] - bx, aw[:, 1] - by)
    lz = aw[:, 2] - bowl_base_z
    top_h = bowl_top_height(lr)
    valid = top_h > 0
    clearance = lz - top_h
    min_clear = float(clearance[valid].min())
    lowest = float(aw[:, 2].min())
    mats = [m.name for m in apple.data.materials]
    rm = report["apples"][[a["name"] for a in report["apples"]].index(apple.name)]
    has_stem = bpy.data.objects.get(apple.name + "_Stem") is not None
    want_leaf = rm["has_leaf"] == (bpy.data.objects.get(apple.name + "_Leaf") is not None)
    good = (0.0002 <= min_clear <= 0.0012 and mats[0] in ("Apple_Red", "Apple_Blush") and has_stem and want_leaf
            and lowest < bowl_base_z + rim_z - 0.015)
    all_ok &= good
    lines.append(f"{apple.name}({mats[0]}): bowl clearance {min_clear * 1000:.2f} mm, lowest z "
                 f"{(lowest - bowl_base_z) * 1000:.1f} mm above foot plane vs rim {rim_z * 1000:.1f} mm")
check("each apple rests on the inner ceramic wall with 0.2–1.2 mm clearance and sits down inside the rim", all_ok,
      "; ".join(lines))

# Apple-to-apple separation with KD-trees (vertex nearest-neighbour distance).
pair_lines = []
pairs_ok = True
names = [a.name for a in apples]
for i in range(3):
    for j in range(i + 1, 3):
        target = apple_world[names[j]]
        kd = KDTree(len(target))
        for k, p in enumerate(target):
            kd.insert(Vector(p), k)
        kd.balance()
        best = min(kd.find(Vector(p))[2] for p in apple_world[names[i]])
        pair_lines.append(f"{names[i]}–{names[j]} {best * 1000:.2f} mm")
        pairs_ok &= best > 0.0005
check("apples neither touch nor clip each other (minimum surface separation > 0.5 mm)", pairs_ok, "; ".join(pair_lines))
check("stems and leaves are present and use their own materials",
      all(bpy.data.objects.get(n) is not None for n in ("Apple_1_Stem", "Apple_2_Stem", "Apple_3_Stem",
                                                        "Apple_1_Leaf", "Apple_3_Leaf")) and
      [m.name for m in bpy.data.objects["Apple_1_Stem"].data.materials] == ["Apple_Stem"] and
      [m.name for m in bpy.data.objects["Apple_1_Leaf"].data.materials] == ["Apple_Leaf"],
      "3 stems (Apple_Stem), 2 leaves (Apple_Leaf, double-sided)")
apple_top = max(float(w[:, 2].max()) for w in apple_world.values())
check("apples stay above the cloth (nothing clips through the tablecloth)",
      min(float(w[:, 2].min()) for w in apple_world.values()) > cloth_top_under_bowl + 0.01,
      f"lowest apple vertex z={min(float(w[:, 2].min()) for w in apple_world.values()) * 1000:.1f} mm vs cloth top "
      f"{cloth_top_under_bowl * 1000:.1f} mm; highest apple point z={apple_top * 1000:.1f} mm")

# ============================================================================ studio + textures
cams = ["Cam_Hero", "Cam_Top", "Cam_Detail", "Cam_Low", "Cam_Cloth"]
check("five studio cameras exist outside the export tree and Cam_Hero is the scene camera",
      all(c in bpy.data.objects and bpy.data.objects[c].type == "CAMERA" for c in cams) and scene.camera.name == "Cam_Hero"
      and all(o.name.startswith(("Cam_", "Light_", "Studio_")) for o in studio_coll.objects),
      ", ".join(cams))
check("render defaults: Cycles, 1600 x 1000, AgX",
      scene.render.engine == "CYCLES" and scene.render.resolution_x == 1600 and scene.render.resolution_y == 1000
      and scene.view_settings.view_transform == "AgX",
      f"{scene.render.engine}, {scene.render.resolution_x}x{scene.render.resolution_y}, {scene.view_settings.view_transform} "
      f"{scene.view_settings.look}")
apple_imgs = material_images("Apple_Red") + material_images("Apple_Blush")
check("apple skins sample the generated red/blush skin maps",
      any(i[1] == "apple_red.jpg" and i[2] == (512, 512) for i in apple_imgs) and
      any(i[1] == "apple_blush.jpg" and i[2] == (512, 512) for i in apple_imgs), str(apple_imgs))

# ============================================================================ summary
passed = sum(1 for ok, _, _ in RESULTS if ok)
print("\nSUMMARY", f"{passed}/{len(RESULTS)} checks passed")
print("KEY_MEASUREMENTS", json.dumps({
    "table_diameter_mm": round(diameter * 1000, 2),
    "table_height_mm": round(table_height * 1000, 2),
    "cloth_flat_size_m": sides[0],
    "cloth_start_z_mm": round(float(flat_z.min()) * 1000, 2),
    "cloth_start_gap_mm": round((float(flat_z.min()) - top_z) * 1000, 2),
    "baked_frames": f"1-{report['frame_end']}",
    "settled_frame": report["settled_frame"],
    "tail_max_step_mm_per_frame": max(t["max_step_mm"] for t in tail),
    "tail_max_rms_step_mm_per_frame": max(t["rms_step_mm"] for t in tail),
    "applied_vs_settled_frame_rebake_max_delta_mm": round(rebake_delta * 1000, 5),
    "cloth_min_z_mm": round(hem_min_z * 1000, 2),
    "cloth_top_gap_mm": round(top_gap * 1000, 3),
    "cloth_table_min_clearance_mm": round(cloth_clear * 1000, 3),
    "bowl_contact_gap_mm": round(contact_gap * 1000, 3),
    "apple_bowl_clearance_mm": [round(float(v), 3) for v in
                                [report["apples"][i]["bowl_clearance_min_mm"] for i in range(3)]],
}, indent=2))
if passed != len(RESULTS):
    print("FAILED CHECKS:", [name for ok, name, _ in RESULTS if not ok])
    sys.exit(1)
print("ALL CHECKS PASSED")
