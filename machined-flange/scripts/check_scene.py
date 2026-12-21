"""Read-only audit of the Machined Mounting Flange project.

Run: Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene, never edits or saves it, and measures the depsgraph
evaluation of `Flange_Machined` (all modifiers live) independently of the
build script's constants:

  * live modifier stack: three EXACT Boolean DIFFERENCE modifiers, a 1 mm
    angle-limited Bevel, and the normals-only Smooth by Angle modifier
  * Cutters collection hidden from viewport and render, holding the three
    live, closed, correctly sized cutter meshes
  * evaluated mesh topology: bounds, edge-face incidence (non-manifold edges,
    boundary, wire, orientation), Euler characteristic, genus, volume
  * revolved features fitted from evaluated vertices: through bore, eight
    bolt holes, eight counterbores (diameter, floor depth, concentricity, PCD
    and angular spacing) and mid-plane radial ray probes as a cross-check
  * bevel presence and width at every machined rim (top/bottom plane boundary
    radii, floor boundary radii, chamfer z-levels and face angles)
  * exported model.glb read back byte-for-byte: structure, bounds in glTF
    Y-up space, material factors, triangle count and welded watertightness

Writes assets/report.json and exits non-zero if any check fails.
"""
import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flange_common as C  # noqa: E402

checks = []
failures = []


def check(label, condition, detail):
    ok = bool(condition)
    print(f"{'PASS' if ok else 'FAIL'} {label}: {detail}")
    checks.append({"label": label, "pass": ok, "detail": detail})
    if not ok:
        failures.append(label)
    return ok


def rnd(x, nd=4):
    value = round(float(x), nd)
    return 0.0 if value == 0.0 else value  # normalise -0.0 for the report


def rnd_list(values, nd=4):
    return [rnd(v, nd) for v in values]


def fit_circle(xy_mm):
    """Algebraic least-squares circle fit; returns centre, radius and residuals (mm)."""
    xy = np.asarray(xy_mm, dtype=np.float64)
    a = np.c_[2.0 * xy[:, 0], 2.0 * xy[:, 1], np.ones(len(xy))]
    b = (xy ** 2).sum(axis=1)
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = float(sol[0]), float(sol[1])
    radius = math.sqrt(max(0.0, float(sol[2]) + cx * cx + cy * cy))
    residual = np.hypot(xy[:, 0] - cx, xy[:, 1] - cy) - radius
    return {
        "centre_mm": [cx, cy],
        "radius_mm": radius,
        "diameter_mm": 2.0 * radius,
        "max_abs_residual_mm": float(np.abs(residual).max()),
        "rms_residual_mm": float(np.sqrt((residual ** 2).mean())),
        "points": int(len(xy)),
    }


# ============================================================================ expected drawing
NOMINAL = {
    "outer_dia_mm": C.OUTER_DIA_MM, "thickness_mm": C.THICKNESS_MM, "bore_dia_mm": C.BORE_DIA_MM,
    "pcd_mm": C.PCD_MM, "bolt_hole_count": C.HOLE_COUNT, "bolt_hole_dia_mm": C.HOLE_DIA_MM,
    "counterbore_dia_mm": C.CB_DIA_MM, "counterbore_depth_mm": C.CB_DEPTH_MM,
    "bevel_width_mm": C.BEVEL_MM, "bevel_angle_deg": C.BEVEL_ANGLE_DEG,
    "hole_angles_deg": C.HOLE_ANGLES_DEG,
}
expected_holes_mm = [(x, y) for x, y, _ in C.hole_centres_mm()]

# Volume of the ideal chamfered part (mm^3), used as an independent cross-check
# of the 1 mm chamfers. Pappus: V = 2*pi*centroid_r*area for each 45 deg ring.
R_OUT, R_BORE, T, R_CB, R_HOLE, D_CB = C.OUTER_R_MM, C.BORE_R_MM, C.THICKNESS_MM, C.CB_R_MM, C.HOLE_R_MM, C.CB_DEPTH_MM
VOLUME_NOMINAL_MM3 = math.pi * (R_OUT ** 2 - R_BORE ** 2) * T - C.HOLE_COUNT * math.pi * (R_CB ** 2 * D_CB + R_HOLE ** 2 * (T - D_CB))
RING = 2.0 * math.pi * 0.5  # unit-leg 45 deg chamfer cross-section (0.5 mm^2) times 2*pi
REMOVED_CONVEX = (
    (R_OUT - 1.0 / 3.0) * 2                                              # outer top + outer bottom
    + (R_BORE + 1.0 / 3.0) * 2                                           # bore top + bore bottom
    + C.HOLE_COUNT * ((R_CB + 1.0 / 3.0) + 2.0 * (R_HOLE + 1.0 / 3.0))   # cb top rims, hole exit rims, floor inner rims
)
ADDED_CONCAVE = C.HOLE_COUNT * (R_CB - 1.0 / 3.0)                        # cb floor outer rims
VOLUME_IDEAL_CHAMFERED_MM3 = VOLUME_NOMINAL_MM3 - RING * (REMOVED_CONVEX - ADDED_CONCAVE)

scene = bpy.context.scene

# ============================================================================ 1. scene structure
flange_coll = bpy.data.collections.get(C.COLL_FLANGE)
cutters_coll = bpy.data.collections.get(C.COLL_CUTTERS)
studio_coll = bpy.data.collections.get(C.COLL_STUDIO)
root_children = [c.name for c in scene.collection.children]
check("collections Flange / Cutters / Studio",
      flange_coll is not None and cutters_coll is not None and studio_coll is not None
      and root_children == [C.COLL_FLANGE, C.COLL_CUTTERS, C.COLL_STUDIO],
      f"scene root children = {root_children}")

flange = bpy.data.objects.get(C.OBJ_FLANGE)
flange_objects = list(flange_coll.all_objects) if flange_coll else []
check("Flange collection holds only the live flange object",
      flange is not None and flange.type == "MESH" and [o.name for o in flange_objects] == [C.OBJ_FLANGE],
      f"Flange objects = {[o.name for o in flange_objects]}")
assert flange is not None

identity_ok = (flange.location.length < 1e-12 and all(abs(a) < 1e-12 for a in flange.rotation_euler)
               and all(abs(s - 1.0) < 1e-12 for s in flange.scale)
               and all(abs(flange.matrix_world[i][j] - (1.0 if i == j else 0.0)) < 1e-12 for i in range(4) for j in range(4)))
check("flange transform is identity (metres, Z-up)", identity_ok,
      f"location={tuple(flange.location)}, scale={tuple(flange.scale)}")
flange_mat = flange.data.materials[0].name if flange.data.materials and flange.data.materials[0] else None
check("flange carries the procedural steel material", len(flange.data.materials) == 1 and flange_mat == C.MAT_STEEL,
      f"material slots = {[m.name if m else None for m in flange.data.materials]}")

# ============================================================================ 2. live modifier stack
mods = list(flange.modifiers)
expected_stack = [
    (C.MOD_BORE, "BOOLEAN"), (C.MOD_HOLES, "BOOLEAN"), (C.MOD_CB, "BOOLEAN"),
    (C.MOD_BEVEL, "BEVEL"), ("SmoothByAngle_30deg", "NODES"),
]
actual_stack = [(m.name, m.type) for m in mods]
check("modifier stack order and types", actual_stack == expected_stack, f"{actual_stack}")

modifier_report = []
cutter_names = (C.CUT_BORE, C.CUT_HOLES, C.CUT_CB)
boolean_mods = mods[:3]
for mod, cutter_name in zip(boolean_mods, cutter_names):
    cutter = bpy.data.objects.get(cutter_name)
    ok = (mod.type == "BOOLEAN" and mod.operation == "DIFFERENCE" and mod.solver == "EXACT"
          and mod.operand_type == "OBJECT" and mod.object is cutter
          and mod.show_viewport and mod.show_render and not mod.use_self and not mod.use_hole_tolerant)
    check(f"Boolean modifier {mod.name} is live EXACT DIFFERENCE",
          ok, f"operation={mod.operation}, solver={mod.solver}, operand={mod.object.name if mod.object else None}, "
              f"viewport={mod.show_viewport}, render={mod.show_render}, self={mod.use_self}, hole_tolerant={mod.use_hole_tolerant}")
    modifier_report.append({
        "name": mod.name, "type": mod.type, "operation": mod.operation, "solver": mod.solver,
        "operand_type": mod.operand_type, "operand": mod.object.name if mod.object else None,
        "operand_collection": cutter.users_collection[0].name if cutter and cutter.users_collection else None,
        "show_viewport": mod.show_viewport, "show_render": mod.show_render,
        "use_self": mod.use_self, "use_hole_tolerant": mod.use_hole_tolerant,
    })

bev = mods[3]
bevel_info = {
    "name": bev.name, "type": bev.type, "affect": bev.affect, "offset_type": bev.offset_type,
    "width_mm": rnd(bev.width * 1000.0, 6), "segments": bev.segments, "profile": bev.profile,
    "limit_method": bev.limit_method, "angle_limit_deg": rnd(math.degrees(bev.angle_limit), 4),
    "use_clamp_overlap": bev.use_clamp_overlap, "loop_slide": bev.loop_slide,
    "miter_outer": bev.miter_outer, "harden_normals": bev.harden_normals,
}
bev_ok = (bev.type == "BEVEL" and bev.affect == "EDGES" and bev.offset_type == "OFFSET"
          and abs(bev.width - C.BEVEL_MM * C.MM) < 1e-9 and bev.segments == C.BEVEL_SEGMENTS
          and abs(bev.profile - 0.5) < 1e-9 and bev.limit_method == "ANGLE"
          and abs(math.degrees(bev.angle_limit) - C.BEVEL_ANGLE_DEG) < 1e-6
          and bev.use_clamp_overlap is False and bev.loop_slide is True and bev.harden_normals is False)
check("Bevel modifier is 1 mm, 1 segment, 45 deg, angle limited",
      bev_ok, f"width={bevel_info['width_mm']} mm, segments={bev.segments}, profile={bev.profile}, "
              f"limit={bev.limit_method} {bevel_info['angle_limit_deg']} deg, clamp_overlap={bev.use_clamp_overlap}, affect={bev.affect}")
modifier_report.append(bevel_info)

smooth = mods[4]
smooth_angle = None
if smooth.type == "NODES" and smooth.node_group is not None:
    for item in smooth.node_group.interface.items_tree:
        if item.item_type == "SOCKET" and item.name == "Angle":
            smooth_angle = float(item.default_value)
smooth_ok = (smooth.type == "NODES" and smooth.node_group is not None and smooth.node_group.name == "Smooth by Angle"
             and smooth_angle is not None and abs(smooth_angle - math.radians(30.0)) < 1e-6 and smooth.show_viewport and smooth.show_render)
check("Smooth by Angle (normals only) follows the bevel", smooth_ok,
      f"node_group={smooth.node_group.name if smooth.node_group else None}, angle_deg={rnd(math.degrees(smooth_angle), 3) if smooth_angle is not None else None}")
modifier_report.append({
    "name": smooth.name, "type": smooth.type, "node_group": smooth.node_group.name if smooth.node_group else None,
    "angle_deg": rnd(math.degrees(smooth_angle), 3) if smooth_angle is not None else None,
    "show_viewport": smooth.show_viewport, "show_render": smooth.show_render,
})

# The base mesh must still be the untouched blank: cuts live only in the stack.
base = flange.data
base_r = [math.hypot(v.co.x, v.co.y) * 1000.0 for v in base.vertices]
base_ok = (base.name == C.BASE_SOLID_MESH and len(base.vertices) == 2 * C.SEG_OUTER and len(base.polygons) == C.SEG_OUTER + 2
           and min(base_r) > C.OUTER_R_MM - 0.01 and max(base_r) < C.OUTER_R_MM + 0.01)
check("base mesh is still the uncut D200 x 16 blank", base_ok,
      f"mesh={base.name}, vertices={len(base.vertices)}, faces={len(base.polygons)}, vertex radius range={rnd(min(base_r), 4)}..{rnd(max(base_r), 4)} mm (no bore, no holes)")
base_z = [v.co.z * 1000.0 for v in base.vertices]
base_info = {
    "mesh": base.name, "vertices": len(base.vertices), "faces": len(base.polygons),
    "radius_mm": rnd(max(base_r), 4), "z_range_mm": [rnd(min(base_z), 4), rnd(max(base_z), 4)],
    "features_baked_into_base": 0,
}

# ============================================================================ 3. hidden cutter collection
def find_layer_collection(layer_coll, name):
    if layer_coll.collection.name == name:
        return layer_coll
    for child in layer_coll.children:
        found = find_layer_collection(child, name)
        if found is not None:
            return found
    return None


layer_cutters = find_layer_collection(bpy.context.view_layer.layer_collection, C.COLL_CUTTERS)
cutters = [bpy.data.objects.get(n) for n in cutter_names]
cutters_hidden = (cutters_coll is not None and cutters_coll.hide_viewport and cutters_coll.hide_render
                  and layer_cutters is not None and not layer_cutters.is_visible
                  and all(c is not None and c.hide_render and c.display_type == "WIRE" for c in cutters))
check("Cutters collection hidden from viewport and render; cutters excluded from export",
      cutters_hidden,
      f"collection.hide_viewport={cutters_coll.hide_viewport}, collection.hide_render={cutters_coll.hide_render}, "
      f"layer is_visible={layer_cutters.is_visible if layer_cutters else None}, "
      f"object hide_render={[c.hide_render for c in cutters]}, display={[c.display_type for c in cutters]}")

# The cutters must not be rendered or exported, yet must still be evaluated operands.
check("cutters are still referenced by the live Boolean modifiers",
      all(m.object is c for m, c in zip(boolean_mods, cutters)),
      f"operands = {[m.object.name for m in boolean_mods]}")

# ============================================================================ 4. evaluated mesh
depsgraph = bpy.context.evaluated_depsgraph_get()
evaluated = flange.evaluated_get(depsgraph)
mesh = evaluated.to_mesh()
mesh.calc_loop_triangles()
bm = bmesh.new()
bm.from_mesh(mesh)
bm.verts.ensure_lookup_table()
bm.edges.ensure_lookup_table()
bm.faces.ensure_lookup_table()
bm.normal_update()

co_m = np.array([tuple(v.co) for v in bm.verts], dtype=np.float64)
co_mm = co_m * 1000.0
co_world_mm = co_mm  # identity transform verified above; assert matrix is identity
mw = np.array(evaluated.matrix_world)
assert np.allclose(mw, np.eye(4), atol=1e-12), "evaluated matrix_world is not identity"

mins_mm = co_mm.min(axis=0)
maxs_mm = co_mm.max(axis=0)
size_mm = maxs_mm - mins_mm
overall = {"x": rnd(size_mm[0]), "y": rnd(size_mm[1]), "z": rnd(size_mm[2])}
check("overall dimensions 200 x 200 x 16 mm",
      all(abs(a - b) <= 0.002 for a, b in zip(size_mm, (C.OUTER_DIA_MM, C.OUTER_DIA_MM, C.THICKNESS_MM))),
      f"bounds min={rnd_list(mins_mm)} max={rnd_list(maxs_mm)} size={rnd_list(size_mm)} mm")

# --- topology: edge-face incidence with bmesh ----------------------------------
V, E, F = len(bm.verts), len(bm.edges), len(bm.faces)
loop_triangles = len(mesh.loop_triangles)
non_manifold_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
boundary_edges = sum(1 for e in bm.edges if len(e.link_faces) == 1)
wire_edges = sum(1 for e in bm.edges if len(e.link_faces) == 0)
multi_face_edges = sum(1 for e in bm.edges if len(e.link_faces) > 2)
non_manifold_verts = sum(1 for v in bm.verts if not v.is_manifold)
loose_verts = sum(1 for v in bm.verts if not v.link_edges)
inconsistent_edges = sum(1 for e in bm.edges if len(e.link_faces) == 2 and not e.is_contiguous)
zero_len_edges = sum(1 for e in bm.edges if e.calc_length() < 1e-7)
face_areas_mm2 = np.array([f.calc_area() * 1e6 for f in bm.faces])
zero_area_faces = int((face_areas_mm2 < 1e-9).sum())
# Euler-Poincare on the closed 2-manifold: chi = V - E + F = 2 - 2g.
euler = V - E + F
genus = (2 - euler) // 2 if (2 - euler) % 2 == 0 else None
# Connected components over vertices.
seen = [False] * V
components = 0
for v in bm.verts:
    if seen[v.index]:
        continue
    components += 1
    stack = [v]
    seen[v.index] = True
    while stack:
        cur = stack.pop()
        for e in cur.link_edges:
            other = e.other_vert(cur)
            if not seen[other.index]:
                seen[other.index] = True
                stack.append(other)
volume_mm3 = bm.calc_volume(signed=True) * 1e9
volume_delta_pct = 100.0 * (volume_mm3 - VOLUME_IDEAL_CHAMFERED_MM3) / VOLUME_IDEAL_CHAMFERED_MM3

check("non-manifold edges == 0 on the evaluated mesh", non_manifold_edges == 0,
      f"non-manifold={non_manifold_edges} (boundary={boundary_edges}, wire={wire_edges}, >2 faces={multi_face_edges}), "
      f"non-manifold vertices={non_manifold_verts}, loose verts={loose_verts}")
check("watertight, consistently oriented, single closed solid",
      boundary_edges == 0 and inconsistent_edges == 0 and components == 1 and euler == -16 and genus == 9,
      f"edges={E} all with 2 faces; inconsistent={inconsistent_edges}; components={components}; Euler V-E+F={V}-{E}+{F}={euler}; genus={genus} (1 bore + 8 bolt holes = 9 handles)")
check("no degenerate geometry (zero-length edges, zero-area faces)",
      zero_len_edges == 0 and zero_area_faces == 0 and min(face_areas_mm2) > 0.05,
      f"zero-length edges={zero_len_edges}, zero-area faces={zero_area_faces}, smallest face={rnd(face_areas_mm2.min(), 4)} mm^2")
check("enclosed volume agrees with the ideal 1 mm chamfered solid",
      abs(volume_delta_pct) < 0.1 and volume_mm3 > 0,
      f"measured {rnd(volume_mm3, 2)} mm^3 vs ideal {rnd(VOLUME_IDEAL_CHAMFERED_MM3, 2)} mm^3 "
      f"(delta {rnd(volume_delta_pct, 4)} %; unchamfered blank {rnd(VOLUME_NOMINAL_MM3, 2)} mm^3)")

topology = {
    "vertices": V, "edges": E, "faces": F, "triangles": loop_triangles,
    "non_manifold_edges": non_manifold_edges, "boundary_edges": boundary_edges, "wire_edges": wire_edges,
    "edges_with_more_than_two_faces": multi_face_edges, "non_manifold_vertices": non_manifold_verts,
    "loose_vertices": loose_verts, "inconsistent_orientation_edges": inconsistent_edges,
    "zero_length_edges": zero_len_edges, "zero_area_faces": zero_area_faces,
    "min_face_area_mm2": rnd(face_areas_mm2.min(), 4), "max_face_area_mm2": rnd(face_areas_mm2.max(), 2),
    "connected_components": components, "euler_characteristic": euler, "genus": genus,
    "volume_mm3": rnd(volume_mm3, 2),
    "volume_unchamfered_nominal_mm3": rnd(VOLUME_NOMINAL_MM3, 2),
    "volume_ideal_chamfered_mm3": rnd(VOLUME_IDEAL_CHAMFERED_MM3, 2),
    "volume_delta_pct": rnd(volume_delta_pct, 4),
    "closed_manifold": non_manifold_edges == 0 and boundary_edges == 0 and wire_edges == 0 and inconsistent_edges == 0,
}

# --- rounded corners remain smooth: corner normals from Smooth by Angle --------
corner_normals = mesh.corner_normals
top_corner_z = []
chamfer_corner_z = []
for poly in mesh.polygons:
    for loop_index in poly.loop_indices:
        vec = corner_normals[loop_index].vector
        if poly.normal.z > 0.99999 and abs(poly.center.z * 1000.0 - C.THICKNESS_MM) < 1e-4:
            top_corner_z.append(float(vec.z))
        elif 0.6 < abs(poly.normal.z) < 0.8:
            chamfer_corner_z.append(abs(float(vec.z)))
top_normal_ok = bool(top_corner_z) and min(top_corner_z) > 0.9999
chamfer_normal_ok = bool(chamfer_corner_z) and all(0.68 < v < 0.735 for v in chamfer_corner_z)
check("hard edges: flat top normals stay flat, 45 deg chamfers shade separately",
      top_normal_ok and chamfer_normal_ok,
      f"top face corner-normal z min={rnd(min(top_corner_z), 6)} over {len(top_corner_z)} corners; "
      f"chamfer corner-normal |z| range={rnd(min(chamfer_corner_z), 4)}..{rnd(max(chamfer_corner_z), 4)} over {len(chamfer_corner_z)} corners")

# ============================================================================ 5. revolved feature fits
r_origin = np.hypot(co_mm[:, 0], co_mm[:, 1])
z_mm = co_mm[:, 2]

# --- through bore, fitted on its cylindrical wall rings (z = 1 and 15 mm) ------
bore_sel = (r_origin > C.BORE_R_MM - 2.0) & (r_origin < C.BORE_R_MM + 2.0) & (z_mm > 0.98) & (z_mm < C.THICKNESS_MM - 0.98)
bore_fit = fit_circle(co_mm[bore_sel, :2])
bore_fit["centre_offset_from_origin_mm"] = math.hypot(*bore_fit["centre_mm"])
bore_fit["wall_z_mm"] = rnd_list([z_mm[bore_sel].min(), z_mm[bore_sel].max()], 3)
bore_ok = (abs(bore_fit["diameter_mm"] - C.BORE_DIA_MM) <= 0.005 and bore_fit["max_abs_residual_mm"] <= 0.005
           and bore_fit["centre_offset_from_origin_mm"] <= 0.005)
check("through bore: concentric, D80.000 mm", bore_ok,
      f"fitted centre=({rnd(bore_fit['centre_mm'][0], 5)}, {rnd(bore_fit['centre_mm'][1], 5)}) mm, "
      f"diameter={rnd(bore_fit['diameter_mm'], 4)} mm, max residual={rnd(bore_fit['max_abs_residual_mm'], 5)} mm "
      f"over {bore_fit['points']} wall vertices at z={bore_fit['wall_z_mm']} mm")

# --- bolt holes + counterbores -------------------------------------------------
holes = []
for index, (angle, (nom_x, nom_y)) in enumerate(zip(C.HOLE_ANGLES_DEG, expected_holes_mm)):
    dx = co_mm[:, 0] - nom_x
    dy = co_mm[:, 1] - nom_y
    rh = np.hypot(dx, dy)
    # D12 cylindrical land: rings at z = 1 (bottom chamfer) and z = 10 (floor chamfer).
    sel_bolt = (rh > C.HOLE_R_MM - 1.5) & (rh < C.HOLE_R_MM + 1.5) & (z_mm > 0.98) & (z_mm < C.CB_FLOOR_Z_MM - 0.98)
    # D20 counterbore wall: rings at z = 12 (floor fillet) and z = 15 (top chamfer).
    sel_cb = (rh > C.CB_R_MM - 1.5) & (rh < C.CB_R_MM + 1.5) & (z_mm > C.CB_FLOOR_Z_MM + 0.98) & (z_mm < C.THICKNESS_MM - 0.98)
    bolt_fit = fit_circle(co_mm[sel_bolt, :2])
    cb_fit = fit_circle(co_mm[sel_cb, :2])
    bx, by = bolt_fit["centre_mm"]
    cx, cy = cb_fit["centre_mm"]
    # Counterbore floor: vertices of the planar floor ring (r_h 7..9 mm) at z = 11 mm.
    sel_floor = (np.hypot(co_mm[:, 0] - bx, co_mm[:, 1] - by) > C.CB_R_MM - 3.2) & (np.hypot(co_mm[:, 0] - bx, co_mm[:, 1] - by) < C.CB_R_MM - 0.8) \
                & (np.abs(z_mm - C.CB_FLOOR_Z_MM) < 0.3)
    floor_z_vals = z_mm[sel_floor]
    floor_z = float(np.median(floor_z_vals)) if len(floor_z_vals) else float("nan")
    floor_rh = np.hypot(co_mm[sel_floor, 0] - bx, co_mm[sel_floor, 1] - by) if len(floor_z_vals) else np.array([])
    depth = C.THICKNESS_MM - floor_z
    measured_angle = math.degrees(math.atan2(by, bx)) % 360.0
    pcd_dia = 2.0 * math.hypot(bx, by)
    concentricity = math.hypot(cx - bx, cy - by)
    centre_error = math.hypot(bx - nom_x, by - nom_y)
    holes.append({
        "index": index + 1,
        "nominal_angle_deg": rnd(angle, 3),
        "measured_angle_deg": rnd(measured_angle, 5),
        "centre_mm": [rnd(bx, 5), rnd(by, 5)],
        "centre_on_top_face_mm": [rnd(bx, 5), rnd(by, 5), rnd(C.THICKNESS_MM, 3)],
        "centre_at_mid_plane_mm": [rnd(bx, 5), rnd(by, 5), rnd(C.THICKNESS_MM / 2.0, 3)],
        "nominal_centre_mm": [rnd(nom_x, 5), rnd(nom_y, 5)],
        "centre_error_vs_nominal_mm": rnd(centre_error, 5),
        "pcd_diameter_mm": rnd(pcd_dia, 5),
        "bolt_hole": {
            "diameter_mm": rnd(bolt_fit["diameter_mm"], 4),
            "radius_mm": rnd(bolt_fit["radius_mm"], 4),
            "radial_max_residual_mm": rnd(bolt_fit["max_abs_residual_mm"], 5),
            "fitted_vertices": bolt_fit["points"],
            "cylindrical_land_z_mm": rnd_list([z_mm[sel_bolt].min(), z_mm[sel_bolt].max()], 3),
            "through": True,
        },
        "counterbore": {
            "diameter_mm": rnd(cb_fit["diameter_mm"], 4),
            "radius_mm": rnd(cb_fit["radius_mm"], 4),
            "radial_max_residual_mm": rnd(cb_fit["max_abs_residual_mm"], 5),
            "fitted_vertices": cb_fit["points"],
            "centre_mm": [rnd(cx, 5), rnd(cy, 5)],
            "wall_z_mm": rnd_list([z_mm[sel_cb].min(), z_mm[sel_cb].max()], 3),
            "floor_z_mm": rnd(floor_z, 4),
            "depth_mm": rnd(depth, 4),
            "floor_vertices": int(len(floor_z_vals)),
            "floor_flat_inner_radius_mm": rnd(floor_rh.min(), 4) if len(floor_rh) else None,
            "floor_flat_outer_radius_mm": rnd(floor_rh.max(), 4) if len(floor_rh) else None,
            "concentricity_with_bolt_hole_mm": rnd(concentricity, 5),
        },
    })

# sort by measured angle for spacing statistics
holes_sorted = sorted(holes, key=lambda h: h["measured_angle_deg"])
angles_sorted = [h["measured_angle_deg"] for h in holes_sorted]
spacings = [((angles_sorted[(i + 1) % len(angles_sorted)] - angles_sorted[i]) % 360.0) for i in range(len(angles_sorted))]
spacing_dev = max(abs(s - 360.0 / C.HOLE_COUNT) for s in spacings)
pcd_values = [h["pcd_diameter_mm"] for h in holes]
angle_error = max(min(abs(a - n), 360.0 - abs(a - n)) for a, n in zip([h["measured_angle_deg"] for h in holes], C.HOLE_ANGLES_DEG))

# Residuals up to 0.02 mm are accepted: the bevel rounds a few bridge vertices
# on the rim circles by a fraction of its width, which nudges those vertices only.
bolt_ok = all(abs(h["bolt_hole"]["diameter_mm"] - C.HOLE_DIA_MM) <= 0.005 and h["bolt_hole"]["radial_max_residual_mm"] <= 0.02
              and h["centre_error_vs_nominal_mm"] <= 0.005 for h in holes)
check("eight bolt holes: D12.000 mm, equally spaced on the 160 mm pitch circle", bolt_ok,
      "diameters=" + str([h["bolt_hole"]["diameter_mm"] for h in holes]) +
      f" mm; PCD={rnd(np.mean(pcd_values), 4)} mm (spread {rnd(max(pcd_values) - min(pcd_values), 5)} mm); "
      f"spacings={[rnd(s, 4) for s in spacings]} deg; max angle error={rnd(angle_error, 5)} deg; max centre error={rnd(max(h['centre_error_vs_nominal_mm'] for h in holes), 5)} mm")

cb_ok = all(abs(h["counterbore"]["diameter_mm"] - C.CB_DIA_MM) <= 0.01 and abs(h["counterbore"]["depth_mm"] - C.CB_DEPTH_MM) <= 0.005
            and h["counterbore"]["radial_max_residual_mm"] <= 0.02 and h["counterbore"]["concentricity_with_bolt_hole_mm"] <= 0.005
            and h["counterbore"]["floor_vertices"] >= 60 for h in holes)
check("eight counterbores: D20.000 mm x 5.000 mm deep, concentric with the bolt holes", cb_ok,
      "diameters=" + str([h["counterbore"]["diameter_mm"] for h in holes]) +
      f" mm; floor z={[h['counterbore']['floor_z_mm'] for h in holes]} mm; depths={[h['counterbore']['depth_mm'] for h in holes]} mm; "
      f"max concentricity offset={rnd(max(h['counterbore']['concentricity_with_bolt_hole_mm'] for h in holes), 5)} mm")

pcd = float(np.mean(pcd_values))
pcd_ok = abs(pcd - C.PCD_MM) <= 0.01 and spacing_dev <= 0.005
check("pitch circle and angular spacing", pcd_ok,
      f"PCD={rnd(pcd, 4)} mm, angular spacings={[rnd(s, 4) for s in spacings]} deg (max deviation {rnd(spacing_dev, 5)} deg)")

# ============================================================================ 6. independent mid-plane ray probes
bvh = BVHTree.FromBMesh(bm)
Z_MID = C.THICKNESS_MM / 2.0 * C.MM


def ray_hit(origin_m, direction, max_dist=0.3):
    loc, normal, index, dist = bvh.ray_cast(Vector(origin_m), Vector(direction), max_dist)
    return None if loc is None else float(dist)


def probe_outer(azimuths=24):
    radii = []
    for i in range(azimuths):
        phi = 2.0 * math.pi * i / azimuths
        dx, dy = math.cos(phi), math.sin(phi)
        dist = ray_hit((0.16 * dx, 0.16 * dy, Z_MID), (-dx, -dy, 0.0), 0.1)
        if dist is not None:
            radii.append((0.16 - dist) * 1000.0)
    return radii


def probe_from_axis(origin_xy_mm, z_m=Z_MID, sides=192, rays=24, max_mm=20.0):
    """Cast horizontal rays from an axis point at the tessellated wall's vertex
    azimuths, so each probe measures the circumscribed (drawing) diameter rather
    than a chord of the faceted cylinder."""
    hits = []
    for k in range(rays):
        phi = 2.0 * math.pi * ((k * sides) // rays) / sides
        dx, dy = math.cos(phi), math.sin(phi)
        dist = ray_hit((origin_xy_mm[0] * C.MM, origin_xy_mm[1] * C.MM, z_m), (dx, dy, 0.0), max_mm * C.MM)
        if dist is not None:
            hits.append(dist * 1000.0)
    return hits


outer_r = probe_outer()
bore_ray = probe_from_axis((0.0, 0.0), max_mm=60.0)
ray_outer_dia = 2.0 * float(np.mean(outer_r)) if outer_r else float("nan")
ray_bore_dia = 2.0 * float(np.mean(bore_ray)) if bore_ray else float("nan")
hole_ray_dia = []
cb_ray_dia = []
floor_ray_depth = []
for h in holes:
    c = h["centre_mm"]
    for target, z_target, store in ((C.HOLE_R_MM, Z_MID, hole_ray_dia), (C.CB_R_MM, 0.0135, cb_ray_dia)):
        hits = probe_from_axis(c, z_m=z_target, sides=C.SEG_HOLE if store is hole_ray_dia else C.SEG_CB, rays=16, max_mm=15.0)
        store.append(2.0 * float(np.mean(hits)) if hits else float("nan"))
    # Vertical ray down the floor annulus at r_h = 8 mm: hit height gives the floor.
    dist = ray_hit(((c[0] + 8.0) * C.MM, c[1] * C.MM, 0.018), (0.0, 0.0, -1.0), 0.02)
    floor_z_ray = (0.018 - dist) * 1000.0 if dist is not None else float("nan")
    floor_ray_depth.append(C.THICKNESS_MM - floor_z_ray)

ray_info = {
    "description": "BVH ray probes on the evaluated mesh, independent of the vertex circle fits",
    "mid_plane_z_mm": rnd(Z_MID * 1000.0, 3),
    "outer_diameter_mm": {"mean": rnd(ray_outer_dia, 4), "min_radius": rnd(min(outer_r), 4) if outer_r else None, "max_radius": rnd(max(outer_r), 4) if outer_r else None, "rays": len(outer_r)},
    "bore_diameter_mm": {"mean": rnd(ray_bore_dia, 4), "min_radius": rnd(min(bore_ray), 4), "max_radius": rnd(max(bore_ray), 4), "rays": len(bore_ray)},
    "bolt_hole_diameters_mm": rnd_list(hole_ray_dia, 4),
    "counterbore_diameters_mm_at_z13_5": rnd_list(cb_ray_dia, 4),
    "counterbore_depths_mm_from_vertical_rays": rnd_list(floor_ray_depth, 4),
    "probe_note": "rays are aimed at the tessellated wall vertices; floor depth = 16 mm top face - hit z of a vertical ray at r_h = 8 mm",
}
ray_ok = (abs(ray_outer_dia - C.OUTER_DIA_MM) <= 0.01 and abs(ray_bore_dia - C.BORE_DIA_MM) <= 0.01
          and all(abs(d - C.HOLE_DIA_MM) <= 0.02 for d in hole_ray_dia)
          and all(abs(d - C.CB_DIA_MM) <= 0.02 for d in cb_ray_dia)
          and all(abs(d - C.CB_DEPTH_MM) <= 0.005 for d in floor_ray_depth))
check("radial / vertical ray probes confirm diameters and 5 mm counterbore depth", ray_ok,
      f"OD={rnd(ray_outer_dia, 4)} mm, bore={rnd(ray_bore_dia, 4)} mm, bolt holes={rnd_list(hole_ray_dia, 3)} mm, "
      f"counterbores={rnd_list(cb_ray_dia, 3)} mm, depths={rnd_list(floor_ray_depth, 3)} mm")

# ============================================================================ 7. bevel measurement
def planar_region(z_target_mm, sign, tol_mm=1e-4):
    faces = []
    for f in bm.faces:
        if f.normal.z * sign > 0.99999 and abs(f.calc_center_median().z * 1000.0 - z_target_mm) < tol_mm:
            faces.append(f)
    return faces


def region_boundary_points(faces):
    """Vertices on the boundary of a coplanar face group (ignores shared edges
    between fragments of the same plane)."""
    fs = set(faces)
    pts = {}
    for f in faces:
        for e in f.edges:
            if all((g in fs) for g in e.link_faces):
                continue
            for v in e.verts:
                pts[v.index] = (v.co.x * 1000.0, v.co.y * 1000.0, v.co.z * 1000.0)
    return np.array(list(pts.values()), dtype=np.float64) if pts else np.zeros((0, 3))


top_faces = planar_region(C.THICKNESS_MM, +1.0)
bot_faces = planar_region(0.0, -1.0)
floor_faces = planar_region(C.CB_FLOOR_Z_MM, +1.0)
top_pts = region_boundary_points(top_faces)
bot_pts = region_boundary_points(bot_faces)
floor_pts = region_boundary_points(floor_faces)

TOP_AREA = float(sum(f.calc_area() for f in top_faces)) * 1e6
BOT_AREA = float(sum(f.calc_area() for f in bot_faces)) * 1e6
FLOOR_AREA = float(sum(f.calc_area() for f in floor_faces)) * 1e6
# Ideal planar areas (regular-polygon approximation of the circle areas).
TOP_AREA_IDEAL = math.pi * ((C.OUTER_R_MM - C.BEVEL_MM) ** 2 - (C.BORE_R_MM + C.BEVEL_MM) ** 2 - C.HOLE_COUNT * (C.CB_R_MM + C.BEVEL_MM) ** 2)
BOT_AREA_IDEAL = math.pi * ((C.OUTER_R_MM - C.BEVEL_MM) ** 2 - (C.BORE_R_MM + C.BEVEL_MM) ** 2 - C.HOLE_COUNT * (C.HOLE_R_MM + C.BEVEL_MM) ** 2)
FLOOR_AREA_IDEAL = C.HOLE_COUNT * math.pi * ((C.CB_R_MM - C.BEVEL_MM) ** 2 - (C.HOLE_R_MM + C.BEVEL_MM) ** 2)


def radii_about(pts, centre):
    return np.hypot(pts[:, 0] - centre[0], pts[:, 1] - centre[1])


# Top plane boundary: outer silhouette, bore opening, counterbore openings.
top_r = np.hypot(top_pts[:, 0], top_pts[:, 1])
top_outer = top_r[top_r > C.OUTER_R_MM - 5.0]
top_bore = top_r[(top_r > C.BORE_R_MM) & (top_r < C.BORE_R_MM + 5.0)]
bevel_legs = {
    "outer_top_radial_mm": C.OUTER_R_MM - float(np.median(top_outer)) if len(top_outer) else float("nan"),
    "outer_bottom_radial_mm": C.OUTER_R_MM - float(np.median(np.hypot(bot_pts[:, 0], bot_pts[:, 1])[np.hypot(bot_pts[:, 0], bot_pts[:, 1]) > C.OUTER_R_MM - 5.0])) if len(bot_pts) else float("nan"),
    "bore_top_radial_mm": float(np.median(top_bore)) - C.BORE_R_MM if len(top_bore) else float("nan"),
    "bore_bottom_radial_mm": float(np.median(np.hypot(bot_pts[:, 0], bot_pts[:, 1])[(np.hypot(bot_pts[:, 0], bot_pts[:, 1]) > C.BORE_R_MM) & (np.hypot(bot_pts[:, 0], bot_pts[:, 1]) < C.BORE_R_MM + 5.0)])) - C.BORE_R_MM if len(bot_pts) else float("nan"),
}
per_hole_bevel = []
for h in holes:
    c = h["centre_mm"]
    r_top = radii_about(top_pts, c)
    r_top = r_top[(r_top < C.CB_R_MM + 3.0)]
    r_bot = radii_about(bot_pts, c)
    r_bot = r_bot[(r_bot < C.HOLE_R_MM + 3.0)]
    r_floor = radii_about(floor_pts, c)
    r_floor = r_floor[r_floor < C.CB_R_MM + 2.0]
    inner = r_floor[r_floor < (C.CB_R_MM + C.HOLE_R_MM) / 2.0]
    outer = r_floor[r_floor >= (C.CB_R_MM + C.HOLE_R_MM) / 2.0]
    per_hole_bevel.append({
        "index": h["index"],
        "counterbore_top_radial_mm": float(np.median(r_top)) - C.CB_R_MM if len(r_top) else float("nan"),
        "counterbore_floor_outer_radial_mm": C.CB_R_MM - float(np.median(outer)) if len(outer) else float("nan"),
        "counterbore_floor_inner_radial_mm": float(np.median(inner)) - C.HOLE_R_MM if len(inner) else float("nan"),
        "bolt_hole_exit_radial_mm": float(np.median(r_bot)) - C.HOLE_R_MM if len(r_bot) else float("nan"),
        "top_opening_diameter_mm": rnd(h["counterbore"]["diameter_mm"] + 2.0 * (float(np.median(r_top)) - C.CB_R_MM), 4) if len(r_top) else None,
        "top_opening_radius_range_mm": rnd_list([r_top.min(), r_top.max()], 4) if len(r_top) else None,
    })

all_legs = list(bevel_legs.values()) + [v for row in per_hole_bevel for k, v in row.items() if k.endswith("_radial_mm")]
all_legs = [float(v) for v in all_legs if v == v]

# Chamfer faces (45 deg) and the axial legs they span.
chamfer_angles = []
for f in bm.faces:
    nz = abs(f.normal.z)
    if 0.2 < nz < 0.8:
        chamfer_angles.append(math.degrees(math.acos(min(1.0, nz))))
chamfer_median = float(np.median(chamfer_angles)) if chamfer_angles else float("nan")
z_levels = sorted({rnd(z, 3) for z in z_mm})
expected_z_levels = [0.0, 1.0, 10.0, 11.0, 12.0, 15.0, 16.0]
z_level_ok = len(z_levels) == len(expected_z_levels) and all(abs(a - b) < 0.002 for a, b in zip(z_levels, expected_z_levels))
# Axial leg of each chamfer ring from the z-levels above: 0->1, 10->11, 11->12, 15->16.
#   0->1 bottom exit, 10->11 floor inner chamfer, 11->12 floor outer fillet, 15->16 top chamfers
axial_legs = [z_levels[1] - z_levels[0], z_levels[3] - z_levels[2], z_levels[4] - z_levels[3], z_levels[6] - z_levels[5]] if z_level_ok else []

bevel_width_mean = float(np.mean(all_legs)) if all_legs else float("nan")
bevel_width_min = float(np.min(all_legs)) if all_legs else float("nan")
bevel_width_max = float(np.max(all_legs)) if all_legs else float("nan")
bevel_ok = (len(all_legs) == 4 + 4 * C.HOLE_COUNT and abs(bevel_width_mean - C.BEVEL_MM) <= 0.03
            and all(abs(v - C.BEVEL_MM) <= 0.06 for v in all_legs)
            and abs(chamfer_median - 45.0) <= 0.25 and z_level_ok and all(abs(a - 1.0) <= 0.002 for a in axial_legs)
            and abs(bev.width * 1000.0 - C.BEVEL_MM) <= 1e-6)
check("1 mm bevel present at every exposed machined rim", bevel_ok,
      f"{len(all_legs)} rim measurements: radial leg mean={rnd(bevel_width_mean, 4)} mm (min {rnd(bevel_width_min, 4)}, max {rnd(bevel_width_max, 4)}); "
      f"axial legs={rnd_list(axial_legs, 4)} mm from z levels {z_levels}; "
      f"{len(chamfer_angles)} chamfer faces, median angle={rnd(chamfer_median, 4)} deg (min {rnd(min(chamfer_angles), 3)}, max {rnd(max(chamfer_angles), 3)})")

planar_ok = (abs(TOP_AREA - TOP_AREA_IDEAL) / TOP_AREA_IDEAL < 0.002 and abs(BOT_AREA - BOT_AREA_IDEAL) / BOT_AREA_IDEAL < 0.002
             and abs(FLOOR_AREA - FLOOR_AREA_IDEAL) / FLOOR_AREA_IDEAL < 0.005)
check("machined land areas match the 1 mm chamfered drawing",
      planar_ok,
      f"top {rnd(TOP_AREA, 2)} mm^2 (ideal {rnd(TOP_AREA_IDEAL, 2)}), bottom {rnd(BOT_AREA, 2)} mm^2 (ideal {rnd(BOT_AREA_IDEAL, 2)}), "
      f"counterbore floors {rnd(FLOOR_AREA, 2)} mm^2 (ideal {rnd(FLOOR_AREA_IDEAL, 2)})")

bevel_report = {
    "measured_width_mm": {
        "mean": rnd(bevel_width_mean, 4), "min": rnd(bevel_width_min, 4), "max": rnd(bevel_width_max, 4),
        "rim_measurements": len(all_legs),
    },
    "axial_legs_mm": rnd_list(axial_legs, 4),
    "z_levels_mm": z_levels,
    "chamfer_angle_deg": {
        "median": rnd(chamfer_median, 4), "min": rnd(min(chamfer_angles), 3), "max": rnd(max(chamfer_angles), 3),
        "face_count": len(chamfer_angles),
    },
    "rims": {
        **{k: rnd(v, 4) for k, v in bevel_legs.items()},
        "top_outer_plane_radius_mm": {"median": rnd(np.median(top_outer), 4), "min": rnd(top_outer.min(), 4), "max": rnd(top_outer.max(), 4)},
        "top_bore_plane_radius_mm": {"median": rnd(np.median(top_bore), 4), "min": rnd(top_bore.min(), 4), "max": rnd(top_bore.max(), 4)},
        "per_hole": [{k: (rnd(v, 4) if isinstance(v, float) else v) for k, v in row.items()} for row in per_hole_bevel],
    },
    "planar_land_areas_mm2": {
        "top": {"measured": rnd(TOP_AREA, 2), "ideal": rnd(TOP_AREA_IDEAL, 2), "faces": len(top_faces)},
        "bottom": {"measured": rnd(BOT_AREA, 2), "ideal": rnd(BOT_AREA_IDEAL, 2), "faces": len(bot_faces)},
        "counterbore_floors": {"measured": rnd(FLOOR_AREA, 2), "ideal": rnd(FLOOR_AREA_IDEAL, 2), "faces": len(floor_faces)},
    },
    "modifier_width_mm": bevel_info["width_mm"],
}

# ============================================================================ 8. cutter geometry
def cutter_shells(cutter):
    cbm = bmesh.new()
    cbm.from_mesh(cutter.data)
    cbm.verts.ensure_lookup_table()
    nonman = sum(1 for e in cbm.edges if len(e.link_faces) != 2)
    seen = [False] * len(cbm.verts)
    shells = []
    for v0 in cbm.verts:
        if seen[v0.index]:
            continue
        stack = [v0]
        seen[v0.index] = True
        pts = []
        while stack:
            cur = stack.pop()
            pts.append((cur.co.x, cur.co.y, cur.co.z))
            for e in cur.link_edges:
                other = e.other_vert(cur)
                if not seen[other.index]:
                    seen[other.index] = True
                    stack.append(other)
        p = np.array(pts) * 1000.0
        cx, cy = float(p[:, 0].mean()), float(p[:, 1].mean())
        rad = np.hypot(p[:, 0] - cx, p[:, 1] - cy)
        shells.append({
            "centre_mm": [rnd(cx, 5), rnd(cy, 5)], "radius_mm": rnd(rad.mean(), 5), "radius_min_mm": rnd(rad.min(), 5),
            "radius_max_mm": rnd(rad.max(), 5), "z_range_mm": [rnd(p[:, 2].min(), 4), rnd(p[:, 2].max(), 4)],
            "vertices": int(len(p)),
        })
    cbm.free()
    shells.sort(key=lambda s: math.atan2(s["centre_mm"][1], s["centre_mm"][0]) % (2 * math.pi))
    return nonman, shells


cutters_report = {}
cutters_ok = True
for cutter, expected_shells, expected_r, expected_z in zip(
        cutters, (1, C.HOLE_COUNT, C.HOLE_COUNT), (C.BORE_R_MM, C.HOLE_R_MM, C.CB_R_MM), (None, None, [C.CB_FLOOR_Z_MM, C.THICKNESS_MM + C.CUTTER_OVER_MM])):
    nonman, shells = cutter_shells(cutter)
    ok = (len(shells) == expected_shells and nonman == 0
          and all(abs(s["radius_mm"] - expected_r) <= 0.002 for s in shells))
    if expected_z is not None:
        ok = ok and all(abs(s["z_range_mm"][0] - expected_z[0]) <= 0.002 and abs(s["z_range_mm"][1] - expected_z[1]) <= 0.002 for s in shells)
    if expected_shells == C.HOLE_COUNT:
        ok = ok and all(abs(s["centre_mm"][0] - ex) <= 0.002 and abs(s["centre_mm"][1] - ey) <= 0.002 for s, (ex, ey) in zip(shells, expected_holes_mm))
    z_desc = f"z={shells[0]['z_range_mm']} mm" if shells else "no shells"
    check(f"cutter {cutter.name}: {expected_shells} closed shell(s), R{expected_r:g} mm", ok,
          f"shells={len(shells)}, non-manifold edges={nonman}, {z_desc}, vertices={[s['vertices'] for s in shells][:3]}{'...' if len(shells) > 3 else ''}")
    cutters_ok = cutters_ok and ok
    cutters_report[cutter.name] = {
        "collection": cutter.users_collection[0].name if cutter.users_collection else None,
        "hide_render": cutter.hide_render, "display_type": cutter.display_type,
        "non_manifold_edges": nonman, "shell_count": len(shells), "shells": shells,
        "identity_transform": cutter.location.length < 1e-12 and all(abs(a) < 1e-12 for a in cutter.rotation_euler) and all(abs(s - 1.0) < 1e-12 for s in cutter.scale),
    }

# ============================================================================ 9. materials and studio
steel = bpy.data.materials.get(C.MAT_STEEL)
steel_nodes = list(steel.node_tree.nodes) if steel and steel.node_tree else []
steel_bsdf = next((n for n in steel_nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
image_nodes = [n.name for n in steel_nodes if n.bl_idname == "ShaderNodeTexImage"]
labels = [n.label for n in steel_nodes if n.label]
steel_ok = (steel_bsdf is not None and len(image_nodes) == 0
            and abs(steel_bsdf.inputs["Metallic"].default_value - 1.0) < 1e-6
            and abs(steel_bsdf.inputs["Anisotropic"].default_value - 0.55) < 1e-6
            and "Ring pitch A (rad/m)" in labels and "Ring pitch B (rad/m)" in labels
            and any(n.bl_idname == "ShaderNodeTangent" for n in steel_nodes)
            and any(n.bl_idname == "ShaderNodeBump" for n in steel_nodes))
check("procedural lathe-turned steel material (no image textures)", steel_ok,
      f"nodes={len(steel_nodes)}, Principled metallic={rnd(steel_bsdf.inputs['Metallic'].default_value, 3) if steel_bsdf else None}, "
      f"anisotropic={rnd(steel_bsdf.inputs['Anisotropic'].default_value, 3) if steel_bsdf else None}, image nodes={len(image_nodes)}, labels={labels}")

web = bpy.data.materials.get(C.MAT_STEEL_WEB)
section_mat = bpy.data.materials.get(C.MAT_SECTION)
web_bsdf = web.node_tree.nodes["Principled BSDF"] if web and web.node_tree else None
web_ok = (web is not None and web_bsdf is not None and web.use_backface_culling
          and abs(web_bsdf.inputs["Metallic"].default_value - 1.0) < 1e-6
          and abs(web_bsdf.inputs["Roughness"].default_value - 0.29) < 1e-6
          and [rnd(c, 3) for c in web_bsdf.inputs["Base Color"].default_value[:3]] == [0.62, 0.64, 0.68]
          and section_mat is not None and section_mat.node_tree is not None)
check("web material twin and section material kept in the .blend", web_ok,
      f"{C.MAT_STEEL_WEB}: metallic={rnd(web_bsdf.inputs['Metallic'].default_value, 3)}, roughness={rnd(web_bsdf.inputs['Roughness'].default_value, 3)}, "
      f"base={rnd_list(web_bsdf.inputs['Base Color'].default_value[:3], 3)}, backface_culling={web.use_backface_culling}; "
      f"{C.MAT_SECTION}: {[rnd(c, 3) for c in section_mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value[:3]]}")

expected_studio = {
    "Studio_Stage": "MESH", "Light_Key_Softbox": "LIGHT", "Light_Fill_Cool": "LIGHT", "Light_Rim_Warm": "LIGHT",
    "Light_Rim_Cool": "LIGHT", "Light_Edge_Strip": "LIGHT", "Light_Backdrop_Wash": "LIGHT",
    "Cam_Hero": "CAMERA", "Cam_Top": "CAMERA", "Cam_Detail": "CAMERA", "Cam_Section": "CAMERA",
}
studio_objects = [o for o in studio_coll.all_objects] if studio_coll else []
studio_ok = sorted(o.name for o in studio_objects) == sorted(expected_studio) and all(o.type == expected_studio[o.name] for o in studio_objects)
check("Studio collection: stage, six area lights and four cameras", studio_ok,
      f"Studio objects = {sorted(o.name for o in studio_objects)}")
cam_props = {}
for cam_name, (rx, ry) in {"Cam_Hero": (1600, 1000), "Cam_Top": (1400, 1400), "Cam_Detail": (1600, 1000), "Cam_Section": (1600, 1000)}.items():
    cam = bpy.data.objects.get(cam_name)
    cam_props[cam_name] = {
        "type": cam.data.type, "lens_mm": rnd(cam.data.lens, 2) if cam.data.type == "PERSP" else None,
        "ortho_scale_m": rnd(cam.data.ortho_scale, 4) if cam.data.type == "ORTHO" else None,
        "location_m": rnd_list(cam.location, 4),
        "res": [int(cam.get("res_x", 0)), int(cam.get("res_y", 0))], "exposure": rnd(cam.get("exposure", 0.0), 3),
    }
render_ok = (bpy.data.objects["Cam_Hero"].get("res_x") == 1600 and bpy.data.objects["Cam_Hero"].get("res_y") == 1000
             and scene.camera is not None and scene.camera.name == "Cam_Hero" and scene.render.engine == "CYCLES")
check("render setup: Cycles, hero 1600 x 1000, four named cameras", render_ok,
      f"engine={scene.render.engine}, samples={scene.cycles.samples}, denoise={scene.cycles.use_denoising}, "
      f"view={scene.view_settings.view_transform} / {scene.view_settings.look}, active camera={scene.camera.name if scene.camera else None}")

lights_report = {}
for o in studio_objects:
    if o.type == "LIGHT":
        lights_report[o.name] = {"type": o.data.type, "energy_w": rnd(o.data.energy, 2), "color": rnd_list(o.data.color, 3),
                                 "size_m": [rnd(o.data.size, 3), rnd(getattr(o.data, "size_y", 0.0), 3)] if o.data.shape in ("RECTANGLE", "ELLIPSE") else [rnd(o.data.size, 3)],
                                 "location_m": rnd_list(o.location, 3)}

# ============================================================================ 10. output files
def png_size(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return list(struct.unpack(">II", head[16:24]))


files_report = {}
for cam_name, stem in C.CAMERA_OUTPUTS.items():
    path = os.path.join(C.RENDERS_DIR, f"{stem}.png")
    files_report[f"renders/{stem}.png"] = {"exists": os.path.exists(path), "size_px": png_size(path), "bytes": os.path.getsize(path) if os.path.exists(path) else None}
thumb = os.path.join(C.ROOT, "thumbnail.webp")
files_report["thumbnail.webp"] = {"exists": os.path.exists(thumb), "bytes": os.path.getsize(thumb) if os.path.exists(thumb) else None}
renders_ok = (files_report["renders/hero.png"]["size_px"] == [1600, 1000] and files_report["renders/top.png"]["size_px"] == [1400, 1400]
              and files_report["renders/detail.png"]["size_px"] == [1600, 1000] and files_report["renders/section.png"]["size_px"] == [1600, 1000]
              and files_report["thumbnail.webp"]["exists"] and files_report["thumbnail.webp"]["bytes"] > 10000)
check("renders and gallery card present with expected sizes", renders_ok,
      f"hero={files_report['renders/hero.png']['size_px']}, top={files_report['renders/top.png']['size_px']}, detail={files_report['renders/detail.png']['size_px']}, "
      f"section={files_report['renders/section.png']['size_px']}, thumbnail.webp={files_report['thumbnail.webp']['bytes']} bytes")

# ============================================================================ 11. exported GLB
COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(gdata, binary, index):
    acc = gdata["accessors"][index]
    bv = gdata["bufferViews"][acc["bufferView"]]
    fmt, size = COMPONENT[acc["componentType"]]
    ncomp = NCOMP[acc["type"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    dtype = np.dtype("<" + fmt)
    stride = bv.get("byteStride", size * ncomp)
    count = acc["count"]
    if stride == size * ncomp:
        arr = np.frombuffer(binary, dtype=dtype, count=count * ncomp, offset=offset).reshape(count, ncomp)
    else:
        arr = np.array([np.frombuffer(binary, dtype=dtype, count=ncomp, offset=offset + i * stride) for i in range(count)])
    return arr


glb_path = C.GLB_PATH
glb_report = {"path": "model.glb", "exists": os.path.exists(glb_path)}
glb_ok = False
if glb_report["exists"]:
    with open(glb_path, "rb") as fh:
        magic, version, glb_length = struct.unpack("<4sII", fh.read(12))
        json_len, json_type = struct.unpack("<II", fh.read(8))
        gdata = json.loads(fh.read(json_len).decode("utf-8"))
        bin_len, bin_type = struct.unpack("<II", fh.read(8))
        binary = fh.read(bin_len)
    g_meshes = gdata.get("meshes", [])
    g_nodes = gdata.get("nodes", [])
    g_prims = [p for m in g_meshes for p in m.get("primitives", [])]
    g_mats = gdata.get("materials", [])
    g_attrs = sorted({k for p in g_prims for k in p.get("attributes", {})})
    g_tris = sum(gdata["accessors"][p["indices"]]["count"] // 3 for p in g_prims) if all("indices" in p for p in g_prims) else None
    g_verts = sum(gdata["accessors"][p["attributes"]["POSITION"]]["count"] for p in g_prims)
    gmin = np.array([gdata["accessors"][p["attributes"]["POSITION"]]["min"] for p in g_prims]).min(axis=0)
    gmax = np.array([gdata["accessors"][p["attributes"]["POSITION"]]["max"] for p in g_prims]).max(axis=0)
    gsize = gmax - gmin
    gm = g_mats[0] if len(g_mats) == 1 else {}
    pbr = gm.get("pbrMetallicRoughness", {})
    # Read positions + indices and check the exported triangle mesh is watertight
    # after welding coincident vertices (glTF splits vertices at hard edges).
    prim = g_prims[0]
    pos = read_accessor(gdata, binary, prim["attributes"]["POSITION"]).astype(np.float64)
    nrm = read_accessor(gdata, binary, prim["attributes"]["NORMAL"]).astype(np.float64)
    idx = read_accessor(gdata, binary, prim["indices"]).astype(np.int64).reshape(-1, 3)
    keys = np.round(pos / 1e-6).astype(np.int64)  # weld at 0.001 mm
    _, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    tri = inverse[idx]
    n_welded = int(inverse.max() + 1)
    directed = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]], axis=0)
    und = np.sort(directed, axis=1)
    _, und_counts = np.unique(und, axis=0, return_counts=True)
    glb_nonmanifold = int((und_counts != 2).sum())
    n_base = n_welded
    dkey = directed[:, 0].astype(np.int64) * n_base + directed[:, 1]
    rkey = directed[:, 1].astype(np.int64) * n_base + directed[:, 0]
    du, dc = np.unique(dkey, return_counts=True)
    ru, rc = np.unique(rkey, return_counts=True)
    rmap = dict(zip(ru.tolist(), rc.tolist()))
    glb_orient_bad = int(sum(1 for k, c in zip(du.tolist(), dc.tolist()) if c != 1 or rmap.get(k, 0) != 1))
    normal_len = np.linalg.norm(nrm, axis=1)
    node = g_nodes[0] if len(g_nodes) == 1 else {}
    glb_ok = (magic == b"glTF" and version == 2 and glb_length == os.path.getsize(glb_path) and json_type == 0x4E4F534A and bin_type == 0x004E4942
              and len(gdata.get("scenes", [])) == 1 and len(g_nodes) == 1 and node.get("name") == C.OBJ_FLANGE and node.get("mesh") == 0
              and len(g_meshes) == 1 and len(g_prims) == 1 and g_tris == loop_triangles
              and g_attrs == ["NORMAL", "POSITION"]
              and len(g_mats) == 1 and gm.get("name") == C.MAT_STEEL_WEB and gm.get("doubleSided", False) is False
              and not gm.get("textures") and len(gdata.get("images", [])) == 0 and len(gdata.get("textures", [])) == 0
              and len(gdata.get("animations", [])) == 0 and len(gdata.get("cameras", [])) == 0 and len(gdata.get("skins", [])) == 0
              and not gdata.get("extensionsUsed")
              and all("matrix" not in n and "translation" not in n and "rotation" not in n and "scale" not in n for n in g_nodes)
              and np.allclose(gmin, [-0.1, 0.0, -0.1], atol=1e-5) and np.allclose(gmax, [0.1, 0.016, 0.1], atol=1e-5)
              and abs(gsize[0] - 0.2) < 1e-5 and abs(gsize[1] - 0.016) < 1e-5 and abs(gsize[2] - 0.2) < 1e-5
              and abs(pbr.get("metallicFactor", 1.0) - 1.0) < 1e-6 and abs(pbr.get("roughnessFactor", 1.0) - 0.29) < 1e-6
              and np.allclose(pbr.get("baseColorFactor", [1, 1, 1, 1]), [0.62, 0.64, 0.68, 1.0], atol=1e-3)
              and glb_nonmanifold == 0 and glb_orient_bad == 0 and len(idx) == loop_triangles
              and float(np.abs(normal_len - 1.0).max()) < 1e-3)
    glb_report.update({
        "magic": magic.decode("ascii"), "version": version, "bytes": glb_length, "megabytes": rnd(glb_length / 1e6, 3),
        "json_chunk_bytes": json_len, "bin_chunk_bytes": bin_len,
        "scenes": len(gdata.get("scenes", [])), "nodes": len(g_nodes), "node_names": [n.get("name") for n in g_nodes],
        "meshes": len(g_meshes), "primitives": len(g_prims), "triangles": int(g_tris), "vertices": int(g_verts),
        "attributes": g_attrs, "index_component_type": gdata["accessors"][prim["indices"]]["componentType"],
        "materials": [{"name": m.get("name"), "baseColorFactor": rnd_list(m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1]), 4),
                       "metallicFactor": rnd(m.get("pbrMetallicRoughness", {}).get("metallicFactor", 1.0), 3),
                       "roughnessFactor": rnd(m.get("pbrMetallicRoughness", {}).get("roughnessFactor", 1.0), 3),
                       "doubleSided": m.get("doubleSided", False)} for m in g_mats],
        "textures": len(gdata.get("textures", [])), "images": len(gdata.get("images", [])),
        "animations": len(gdata.get("animations", [])), "cameras": len(gdata.get("cameras", [])), "skins": len(gdata.get("skins", [])),
        "extensionsUsed": gdata.get("extensionsUsed", []),
        "bounds_min_m_gltf_y_up": rnd_list(gmin, 5), "bounds_max_m_gltf_y_up": rnd_list(gmax, 5),
        "size_m_gltf_y_up": rnd_list(gsize, 5),
        "axis_mapping": "glTF (x, y, z) = Blender (x, z, -y): flange axis Blender +Z -> glTF +Y; thickness 16 mm lies along glTF Y",
        "bounds_min_m_blender_z_up": [rnd(gmin[0], 5), rnd(-gmax[2], 5), rnd(gmin[1], 5)],
        "bounds_max_m_blender_z_up": [rnd(gmax[0], 5), rnd(-gmin[2], 5), rnd(gmax[1], 5)],
        "welded_vertices": n_welded, "welded_non_manifold_edges": glb_nonmanifold, "orientation_mismatched_directed_edges": glb_orient_bad,
        "watertight": glb_nonmanifold == 0 and glb_orient_bad == 0,
        "normal_length_min": rnd(normal_len.min(), 6), "normal_length_max": rnd(normal_len.max(), 6),
        "cutter_or_studio_nodes_present": any(n.get("name") in cutter_names or n.get("name", "").startswith(("Cam_", "Light_", "Studio_", "SECTION")) for n in g_nodes),
    })

check("exported model.glb: evaluated flange only, glTF 2.0 binary, Y-up metres, watertight", glb_ok,
      f"{glb_report.get('bytes')} bytes, {glb_report.get('nodes')} node ({glb_report.get('node_names')}), {glb_report.get('meshes')} mesh / {glb_report.get('primitives')} primitive, "
      f"{glb_report.get('triangles')} triangles, {glb_report.get('vertices')} vertices, attributes {glb_report.get('attributes')}, materials {[m['name'] for m in glb_report.get('materials', [])]}, "
      f"glTF bounds min={glb_report.get('bounds_min_m_gltf_y_up')} max={glb_report.get('bounds_max_m_gltf_y_up')} m (size {glb_report.get('size_m_gltf_y_up')} X/Y/Z), "
      f"welded non-manifold edges={glb_report.get('welded_non_manifold_edges')}")

# ============================================================================ 12. report
bolt_holes_report = []
for h in holes:
    bolt_holes_report.append({
        "index": h["index"],
        "angle_deg": h["measured_angle_deg"],
        "nominal_angle_deg": h["nominal_angle_deg"],
        "centre_mm": h["centre_mm"],
        "centre_on_top_face_mm": h["centre_on_top_face_mm"],
        "centre_at_mid_plane_mm": h["centre_at_mid_plane_mm"],
        "pcd_diameter_mm": h["pcd_diameter_mm"],
        "bolt_hole_diameter_mm": h["bolt_hole"]["diameter_mm"],
        "bolt_hole_radius_mm": h["bolt_hole"]["radius_mm"],
        "bolt_hole_fit_residual_mm": h["bolt_hole"]["radial_max_residual_mm"],
        "through": h["bolt_hole"]["through"],
        "counterbore_diameter_mm": h["counterbore"]["diameter_mm"],
        "counterbore_radius_mm": h["counterbore"]["radius_mm"],
        "counterbore_depth_mm": h["counterbore"]["depth_mm"],
        "counterbore_floor_z_mm": h["counterbore"]["floor_z_mm"],
        "counterbore_fit_residual_mm": h["counterbore"]["radial_max_residual_mm"],
        "counterbore_concentricity_mm": h["counterbore"]["concentricity_with_bolt_hole_mm"],
        "counterbore_top_opening_diameter_mm": next(row["top_opening_diameter_mm"] for row in per_hole_bevel if row["index"] == h["index"]),
        "centre_error_vs_nominal_mm": h["centre_error_vs_nominal_mm"],
    })

report_requested = {
    "overall_dimensions_mm": {"x": overall["x"], "y": overall["y"], "z_thickness": overall["z"]},
    "overall_dimensions_m": {"x": rnd(size_mm[0] / 1000.0, 5), "y": rnd(size_mm[1] / 1000.0, 5), "z_thickness": rnd(size_mm[2] / 1000.0, 5)},
    "thickness_mm": overall["z"],
    "outer_diameter_mm": rnd(size_mm[0], 4),
    "through_bore_diameter_mm": rnd(bore_fit["diameter_mm"], 4),
    "through_bore_radius_mm": rnd(bore_fit["radius_mm"], 4),
    "pitch_circle_diameter_mm": rnd(pcd, 4),
    "pitch_circle_radius_mm": rnd(pcd / 2.0, 4),
    "bolt_hole_count": len(holes),
    "bolt_hole_diameter_mm": rnd(float(np.mean([h["bolt_hole"]["diameter_mm"] for h in holes])), 4),
    "bolt_hole_radii_mm": [h["bolt_hole"]["radius_mm"] for h in holes],
    "counterbore_diameter_mm": rnd(float(np.mean([h["counterbore"]["diameter_mm"] for h in holes])), 4),
    "counterbore_radii_mm": [h["counterbore"]["radius_mm"] for h in holes],
    "counterbore_depth_mm": rnd(float(np.mean([h["counterbore"]["depth_mm"] for h in holes])), 4),
    "counterbore_floor_z_mm": rnd(float(np.mean([h["counterbore"]["floor_z_mm"] for h in holes])), 4),
    "counterbore_top_opening_diameter_mm": rnd(float(np.mean([next(row["top_opening_diameter_mm"] for row in per_hole_bevel if row["index"] == h["index"]) for h in holes])), 4),
    "angular_spacing_deg": rnd(float(np.mean(spacings)), 4),
    "angular_spacings_deg": rnd_list(spacings, 4),
    "bevel_width_mm": rnd(bevel_width_mean, 4),
    "bevel_angle_deg": rnd(chamfer_median, 4),
    "non_manifold_edges": non_manifold_edges,
    "bolt_hole_centres_mm": [{"index": h["index"], "angle_deg": h["measured_angle_deg"], "x": h["centre_mm"][0], "y": h["centre_mm"][1]} for h in holes],
    "z_reference_mm": {"bottom_face": 0.0, "counterbore_floor": rnd(float(np.mean([h["counterbore"]["floor_z_mm"] for h in holes])), 4),
                       "mid_plane": rnd(C.THICKNESS_MM / 2.0, 3), "top_face": rnd(C.THICKNESS_MM, 3)},
}
for row, hole in zip(bolt_holes_report, holes):
    row["counterbore_top_opening_diameter_mm"] = next(r["top_opening_diameter_mm"] for r in per_hole_bevel if r["index"] == hole["index"])

report = {
    "project": "machined-flange",
    "title": "The Indexing Flange",
    "audit": "scripts/check_scene.py - read-only measurement of the depsgraph-evaluated mesh and model.glb",
    "length_unit": "mm unless a key ends in _m",
    "status": "PASSED" if not failures else "FAILED",
    "failures": failures,
    "nominal": NOMINAL,
    "report": report_requested,
    "bolt_holes": bolt_holes_report,
    "evaluated_mesh": {
        "object": C.OBJ_FLANGE, "mesh_source": "depsgraph-evaluated (all five modifiers live)",
        "bounds_min_mm": rnd_list(mins_mm, 5), "bounds_max_mm": rnd_list(maxs_mm, 5), "size_mm": overall,
        "vertices": V, "edges": E, "faces": F, "triangles": loop_triangles,
        "base_blank": base_info,
    },
    "topology": topology,
    "shading": {
        "top_face_corner_normal_z_min": rnd(min(top_corner_z), 6), "top_face_corners": len(top_corner_z),
        "chamfer_corner_normal_abs_z_range": rnd_list([min(chamfer_corner_z), max(chamfer_corner_z)], 4),
        "chamfer_corners": len(chamfer_corner_z),
    },
    "feature_measurements": {
        "through_bore": {k: (rnd(v, 5) if isinstance(v, float) else (rnd_list(v, 5) if isinstance(v, list) else v)) for k, v in bore_fit.items()},
        "pitch_circle": {
            "pcd_mm_mean": rnd(pcd, 5), "pcd_mm_min": rnd(min(pcd_values), 5), "pcd_mm_max": rnd(max(pcd_values), 5),
            "angular_spacings_deg": rnd_list(spacings, 5), "max_spacing_deviation_deg": rnd(spacing_dev, 6),
            "max_angle_error_vs_nominal_deg": rnd(angle_error, 6),
            "concentricity_with_bore_mm": rnd(max(math.hypot(h["centre_mm"][0], h["centre_mm"][1]) - pcd / 2.0 for h in holes), 6),
        },
        "ray_probes": ray_info,
        "bevel": bevel_report,
    },
    "modifier_stack": modifier_report,
    "cutters": {
        "collection": C.COLL_CUTTERS, "collection_hide_viewport": bool(cutters_coll.hide_viewport), "collection_hide_render": bool(cutters_coll.hide_render),
        "view_layer_visible": bool(layer_cutters.is_visible) if layer_cutters else None, "objects": cutters_report, "all_checks_pass": cutters_ok,
    },
    "materials": {
        "flange_procedural": {"name": C.MAT_STEEL, "node_count": len(steel_nodes), "image_textures": len(image_nodes), "labels": labels},
        "web_twin": {"name": C.MAT_STEEL_WEB, "base_color_linear": rnd_list(web_bsdf.inputs["Base Color"].default_value[:3], 4),
                     "metallic": rnd(web_bsdf.inputs["Metallic"].default_value, 3), "roughness": rnd(web_bsdf.inputs["Roughness"].default_value, 3),
                     "backface_culling": bool(web.use_backface_culling)},
        "section": {"name": C.MAT_SECTION, "base_color_linear": rnd_list(section_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value[:3], 4)},
    },
    "studio": {
        "collection": C.COLL_STUDIO, "objects": sorted(o.name for o in studio_objects), "lights": lights_report, "cameras": cam_props,
        "world_color": rnd_list(scene.world.node_tree.nodes["Background"].inputs["Color"].default_value[:3], 4),
        "world_strength": rnd(scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value, 3),
        "render": {"engine": scene.render.engine, "samples": scene.cycles.samples, "adaptive_threshold": rnd(scene.cycles.adaptive_threshold, 4),
                   "denoiser": scene.cycles.denoiser, "view_transform": scene.view_settings.view_transform, "look": scene.view_settings.look,
                   "compositor_device": scene.render.compositor_device, "active_camera": scene.camera.name if scene.camera else None},
    },
    "files": files_report,
    "glb": glb_report,
    "checks": checks,
}
os.makedirs(C.ASSETS_DIR, exist_ok=True)
with open(C.REPORT_PATH, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")
print("WROTE", C.REPORT_PATH)

# ============================================================================ summary
print("--- summary ---")
print("overall mm:", overall, "| non-manifold edges:", non_manifold_edges, "| V/E/F/tris:", V, E, F, loop_triangles)
print("bore D mm:", rnd(bore_fit["diameter_mm"], 4), "| PCD mm:", rnd(pcd, 4), "| spacings deg:", rnd_list(spacings, 4))
for h in bolt_holes_report:
    print(f"  hole {h['index']}: centre=({h['centre_mm'][0]:.4f}, {h['centre_mm'][1]:.4f}) mm angle={h['angle_deg']:.3f} deg "
          f"D_bolt={h['bolt_hole_diameter_mm']:.4f} mm D_cb={h['counterbore_diameter_mm']:.4f} mm depth={h['counterbore_depth_mm']:.4f} mm")
print("bevel mm mean/min/max:", rnd(bevel_width_mean, 4), rnd(bevel_width_min, 4), rnd(bevel_width_max, 4), "| chamfer angle:",
      rnd(chamfer_median, 4), "| z levels:", z_levels)
print("checks:", sum(1 for c in checks if c["pass"]), "passed,", len(failures), "failed")
print("CHECK", "FAILED: " + ", ".join(failures) if failures else "PASSED")
bm.free()
evaluated.to_mesh_clear()
sys.exit(1 if failures else 0)
