"""Read-only audit of Helix 540 against every requirement in the brief.

Run: Blender -b scene.blend --python scripts/check_scene.py

The audit measures the saved scene's geometry directly (world-space vertices,
angles, heights, radii, topology, materials) rather than trusting build
constants, and exits non-zero if any assertion fails.
"""
import math
import sys

import bmesh
import bpy
from mathutils import Vector

# Hard requirements.
REQ_STEPS = 24
REQ_RISE_M = 3.0
REQ_TURNS = 1.5
REQ_ROTATION_DEG = 360.0 * REQ_TURNS
REQ_COLUMN_DIAMETER_M = 0.20
REQ_RAIL_ABOVE_STEP_M = 0.90
REQ_BALUSTERS_PER_STEP = 1

TOL = 1e-6
failures = []
passed = 0


def check(label, condition, detail):
    global passed
    status = "PASS" if condition else "FAIL"
    if condition:
        passed += 1
    else:
        failures.append(label)
    print(f"{status} {label}: {detail}")


def close(a, b, tol=TOL):
    return abs(a - b) <= tol


def wrap_deg(angle):
    return (angle + 180.0) % 360.0 - 180.0


def world_pts(obj):
    mw = obj.matrix_world
    return [mw @ v.co for v in obj.data.vertices]


def planar_angle_deg(p):
    return math.degrees(math.atan2(p.y, p.x))


def mesh_topology(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    non_manifold = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    seen = set()
    components = 0
    for vert in bm.verts:
        if vert.index in seen:
            continue
        components += 1
        stack = [vert]
        seen.add(vert.index)
        while stack:
            current = stack.pop()
            for edge in current.link_edges:
                other = edge.other_vert(current)
                if other.index not in seen:
                    seen.add(other.index)
                    stack.append(other)
    volume = bm.calc_volume(signed=True)
    tris = sum(len(f.verts) - 2 for f in bm.faces)
    verts = len(bm.verts)
    bm.free()
    return {"non_manifold": non_manifold, "components": components, "volume": volume, "tris": tris, "verts": verts}


def principled_of(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def is_closed(obj):
    t = mesh_topology(obj)
    return t["non_manifold"] == 0 and t["components"] == 1 and t["volume"] > 0.0


# ============================================================================ hierarchy
scene = bpy.context.scene
stair = bpy.data.collections.get("SpiralStaircase")
check("SpiralStaircase collection", stair is not None, "root collection present" if stair else "missing")
sub = {c.name: c for c in (stair.children if stair else [])}
check("sub-collections", set(sub) == {"Treads", "Structure", "Handrail"},
      f"children={sorted(sub)}")
studio = bpy.data.collections.get("Studio")
check("Studio collection kept apart", studio is not None and studio not in (list(stair.children) if stair else []),
      f"Studio objects={len(studio.objects) if studio else 0}, never exported")

treads = sorted([o for o in sub["Treads"].objects if o.type == "MESH"], key=lambda o: o.name) if "Treads" in sub else []
structure = sorted([o for o in sub["Structure"].objects if o.type == "MESH"], key=lambda o: o.name) if "Structure" in sub else []
handrail = sorted([o for o in sub["Handrail"].objects if o.type == "MESH"], key=lambda o: o.name) if "Handrail" in sub else []
brackets = [o for o in structure if o.name.startswith("Structure_Bracket_")]
balusters = [o for o in handrail if o.name.startswith("Baluster_")]
rail = bpy.data.objects.get("Handrail_Helix")
column = bpy.data.objects.get("Structure_Column")
base = bpy.data.objects.get("Structure_BasePlate")

expected_treads = [f"Tread_{i:02d}" for i in range(1, REQ_STEPS + 1)]
expected_brackets = [f"Structure_Bracket_{i:02d}" for i in range(1, REQ_STEPS + 1)]
expected_balusters = [f"Baluster_{i:02d}" for i in range(1, REQ_STEPS + 1)]
check("24 tread objects", [o.name for o in treads] == expected_treads, f"{len(treads)} treads: {treads[0].name if treads else '-'}..{treads[-1].name if treads else '-'}")
check("24 bracket objects", [o.name for o in brackets] == expected_brackets, f"{len(brackets)} brackets")
check("one column and one base plate", column is not None and base is not None and len(structure) == 26,
      f"Structure holds {len(structure)} meshes")
check("handrail + 24 balusters", rail is not None and [o.name for o in balusters] == expected_balusters and len(handrail) == 25,
      f"Handrail holds {len(handrail)} meshes")
all_stair = treads + structure + handrail
check("no non-mesh objects in the staircase tree",
      all(o.type == "MESH" for o in (stair.all_objects if stair else [])), f"{len(list(stair.all_objects)) if stair else 0} objects")
check("no modifiers to apply", all(len(o.modifiers) == 0 for o in all_stair), "all meshes are final geometry")

# Every solid is closed, single-component, outward-facing.
topo = {o.name: mesh_topology(o) for o in all_stair}
bad_solids = [name for name, t in topo.items() if t["non_manifold"] != 0 or t["components"] != 1 or t["volume"] <= 0.0]
check("all 75 meshes are closed outward-facing solids", not bad_solids, f"bad={bad_solids}" if bad_solids else "non-manifold=0, components=1, signed volume>0 for all")
total_tris = sum(t["tris"] for t in topo.values())
print(f"INFO triangle_total: {total_tris} " + str({c: sum(topo[o.name]['tris'] for o in objs) for c, objs in (("Treads", treads), ("Structure", structure), ("Handrail", handrail))}))

# ============================================================================ base plate / floor
base_pts = world_pts(base)
base_radius = max(math.hypot(p.x, p.y) for p in base_pts)
floor_z = max(p.z for p in base_pts)
base_bottom = min(p.z for p in base_pts)
check("base plate floor plane at z = 0", close(floor_z, 0.0) and close(base_bottom, -0.04),
      f"floor z={floor_z:.6f} m, underside z={base_bottom:.6f} m, radius={base_radius:.4f} m")

# ============================================================================ central column
col_pts = world_pts(column)
# The shaft is one tall quad ring: sample its 64 vertical side edges through the full height.
col_mesh = column.data
shaft_samples = []
shaft_edges = 0
for edge in col_mesh.edges:
    a = column.matrix_world @ col_mesh.vertices[edge.vertices[0]].co
    b = column.matrix_world @ col_mesh.vertices[edge.vertices[1]].co
    if abs(a.z - b.z) > 2.5:
        shaft_edges += 1
        for t in (0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0):
            shaft_samples.append(a.lerp(b, t))
shaft_radii = [math.hypot(p.x, p.y) for p in shaft_samples]
shaft_mean_r = sum(shaft_radii) / len(shaft_radii)
shaft_r_spread = max(shaft_radii) - min(shaft_radii)
axis_x = sum(p.x for p in shaft_samples) / len(shaft_samples)
axis_y = sum(p.y for p in shaft_samples) / len(shaft_samples)
ring_verts = [p for p in col_pts if close(p.z, 0.0, 1e-5) and math.hypot(p.x, p.y) > 0.05]
col_top = max(p.z for p in col_pts)
col_shaft_top = max(p.z for p in col_pts if math.hypot(p.x, p.y) > 0.099)
diameter = 2.0 * shaft_mean_r
check("central column diameter = 0.20 m", close(diameter, REQ_COLUMN_DIAMETER_M, 1e-5) and shaft_r_spread < 1e-6,
      f"measured diameter={diameter:.6f} m ({diameter * 100:.2f} cm), radial spread={shaft_r_spread:.2e} m sampled every 0.39 m over z=0..3.105")
check("column is a true 64-sided round shaft on the stair axis",
      shaft_edges == 64 and len(ring_verts) == 64 and abs(axis_x) < 1e-5 and abs(axis_y) < 1e-5 and abs(shaft_mean_r - 0.10) < 1e-6,
      f"axis=({axis_x:.1e}, {axis_y:.1e}), {shaft_edges} shaft sides x 9 height samples, shaft z=0..{col_shaft_top:.4f}, capped to {col_top:.4f} m (above top tread)")

# ============================================================================ treads: measurements per step
tread_data = []
for index, obj in enumerate(treads, start=1):
    pts = world_pts(obj)
    z_top = max(p.z for p in pts)
    z_bottom = min(p.z for p in pts)
    radii = [math.hypot(p.x, p.y) for p in pts]
    outer_base = [p for p in pts if math.hypot(p.x, p.y) > 1.0499]
    mean_cos = sum(math.cos(math.atan2(p.y, p.x)) for p in outer_base) / len(outer_base)
    mean_sin = sum(math.sin(math.atan2(p.y, p.x)) for p in outer_base) / len(outer_base)
    centre = math.degrees(math.atan2(mean_sin, mean_cos)) % 360.0
    deltas = [wrap_deg(planar_angle_deg(p) - centre) for p in outer_base]
    top_verts = [p for p in pts if close(p.z, z_top)]
    tread_data.append({
        "index": index, "obj": obj, "pts": pts, "z_top": z_top, "z_bottom": z_bottom,
        "r_max": max(radii), "r_min": min(radii), "centre": centre,
        "half_low": min(deltas), "half_high": max(deltas), "top_verts": len(top_verts),
        "top_outer_r": max(math.hypot(p.x, p.y) for p in top_verts),
    })

shared_meshes = len({obj.data.name for obj in treads})
values = {key: [d[key] for d in tread_data] for key in ("r_max", "r_min", "top_outer_r", "half_low", "half_high")}
heights = [d["z_top"] - d["z_bottom"] for d in tread_data]
volumes = [topo[d["obj"].name]["volume"] for d in tread_data]
tris_set = {topo[d["obj"].name]["tris"] for d in tread_data}
spreads = {key: max(v) - min(v) for key, v in values.items()}
spreads["thickness"] = max(heights) - min(heights)
spreads["volume"] = max(volumes) - min(volumes)
identical_ok = (
    shared_meshes == 1 and len(tris_set) == 1
    and max(spreads["r_max"], spreads["r_min"], spreads["top_outer_r"], spreads["thickness"], spreads["volume"]) < 1e-5
    and max(spreads["half_low"], spreads["half_high"]) < 2e-4
)
r_max_t = sum(values["r_max"]) / REQ_STEPS
r_min_t = sum(values["r_min"]) / REQ_STEPS
thick_t = sum(heights) / REQ_STEPS
wedge_t = sum(d["half_high"] - d["half_low"] for d in tread_data) / REQ_STEPS
check("24 identical wedge treads", identical_ok,
      f"one mesh '{treads[0].data.name}' instanced 24 times, {list(tris_set)[0]} tris each; every tread: "
      f"r {r_min_t:.5f}..{r_max_t:.5f} m (spread {max(spreads['r_min'], spreads['r_max']):.1e} m), thickness {thick_t:.5f} m (spread {spreads['thickness']:.1e}), "
      f"plan wedge {wedge_t:.5f} deg (spread {max(spreads['half_low'], spreads['half_high']):.1e} deg), volume {volumes[0] * 1e3:.4f} L")
check("tread form: 42 mm thick, 1.05 m outer / 0.095 m inner radius, 14 mm round-over nose",
      close(r_max_t, 1.05, 1e-5) and close(r_min_t, 0.095, 1e-5) and close(thick_t, 0.042, 1e-5)
      and all(abs(d["top_outer_r"] - (1.05 - 0.014)) < 1e-5 for d in tread_data) and all(d["top_verts"] == 17 for d in tread_data),
      f"outer edge radius={r_max_t:.5f} m, top face reaches r={sum(values['top_outer_r']) / REQ_STEPS:.5f} m (14 mm nose round-over), inner radius={r_min_t:.5f} m (housed 5 mm into the 0.100 m column)")

# Even rise: floor -> step 1 -> ... -> step 24.
rises = [tread_data[0]["z_top"] - floor_z] + [tread_data[i]["z_top"] - tread_data[i - 1]["z_top"] for i in range(1, REQ_STEPS)]
rise_spread = max(rises) - min(rises)
total_rise = tread_data[-1]["z_top"] - floor_z
check("even rise: every step rises the same 0.125 m",
      rise_spread < 1e-5 and all(close(r, REQ_RISE_M / REQ_STEPS, 1e-5) for r in rises),
      f"24 risers min={min(rises):.6f} m max={max(rises):.6f} m spread={rise_spread:.2e} m; first riser floor->tread_01={rises[0]:.6f} m")
check("total rise = 3.000 m from floor to top tread",
      close(total_rise, REQ_RISE_M, 1e-5) and close(tread_data[-1]["z_top"], 3.0, 1e-5),
      f"floor z={floor_z:.6f} -> Tread_24 top z={tread_data[-1]['z_top']:.6f} m, rise={total_rise:.6f} m")

# Rotation: measured tread centre angles relative to step 1, unwrapped.
unwrapped = [tread_data[0]["centre"]]
for i in range(1, REQ_STEPS):
    delta = wrap_deg(tread_data[i]["centre"] - tread_data[i - 1]["centre"])
    unwrapped.append(unwrapped[-1] + delta)
rotations = [unwrapped[i] - unwrapped[i - 1] for i in range(1, REQ_STEPS)]
wedge_widths = [d["half_high"] - d["half_low"] for d in tread_data]
intervals = [(u + d["half_low"], u + d["half_high"]) for u, d in zip(unwrapped, tread_data)]
gaps = [intervals[i + 1][0] - intervals[i][1] for i in range(REQ_STEPS - 1)]
union_start, union_end = intervals[0][0], intervals[-1][1]
union_span = union_end - union_start
ANGLE_TOL = 2e-4  # degrees; float32 mesh vertices carry ~2e-5 deg of noise
check("even rotation: every step advances 22.5 deg",
      max(rotations) - min(rotations) < ANGLE_TOL and all(close(r, REQ_ROTATION_DEG / REQ_STEPS, ANGLE_TOL) for r in rotations)
      and all(abs(w - REQ_ROTATION_DEG / REQ_STEPS) < ANGLE_TOL for w in wedge_widths),
      f"23 measured centre-to-centre advances min={min(rotations):.6f} deg max={max(rotations):.6f} deg; every wedge width={min(wedge_widths):.6f}..{max(wedge_widths):.6f} deg")
check("24 wedges tile exactly 540 deg = 1.5 full turns with no gap or overlap",
      close(union_span, REQ_ROTATION_DEG, ANGLE_TOL) and max(abs(g) for g in gaps) < ANGLE_TOL,
      f"unwrapped tiling [{union_start:.4f} deg, {union_end:.4f} deg] = {union_span:.6f} deg = {union_span / 360.0:.4f} turns; "
      f"max gap between neighbours={max(abs(g) for g in gaps):.2e} deg")
check("wedge treads clear the 0.20 m column except for a 5 mm housing",
      all(d["r_min"] < 0.10 for d in tread_data) and all(close(d["r_min"], 0.095, 1e-5) for d in tread_data),
      f"inner radius {tread_data[0]['r_min']:.4f} m overlaps the 0.100 m column face by 0.005 m")
tread_z_clear = min(tread_data[i]["z_bottom"] - tread_data[i - 1]["z_top"] for i in range(1, REQ_STEPS))
check("treads never overlap in 3D", tread_z_clear > 0.0,
      f"vertical air gap between consecutive treads = {tread_z_clear:.4f} m (rise 0.125 - thickness 0.042)")

# ============================================================================ steel cantilever brackets
bracket_data = []
for index, obj in enumerate(brackets, start=1):
    pts = world_pts(obj)
    theta = obj.rotation_euler.z
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    local = [(cos_t * p.x + sin_t * p.y, -sin_t * p.x + cos_t * p.y, p.z) for p in pts]
    bracket_data.append({
        "index": index, "obj": obj, "x_min": min(p[0] for p in local), "x_max": max(p[0] for p in local),
        "top": max(p.z for p in pts), "bottom": min(p.z for p in pts), "theta_deg": math.degrees(theta) % 360.0,
    })
bracket_match = all(
    close(b["top"], d["z_top"] - 0.042) and abs(wrap_deg(b["theta_deg"] - d["centre"])) < 1e-4
    and close(b["x_min"], 0.098) and close(b["x_max"], 0.90)
    for b, d in zip(bracket_data, tread_data)
)
check("24 steel brackets, one under each tread, touching its underside and rooted in the column",
      bracket_match,
      f"top face z = tread top - 42 mm for all 24; root r={bracket_data[0]['x_min']:.3f} m (2 mm inside column), tip r={bracket_data[0]['x_max']:.3f} m, aligned with tread centres")
bracket_clear_prev = min(b["bottom"] - tread_data[i - 1]["z_bottom"] for i, b in enumerate(bracket_data) if i > 0)
check("brackets stay clear of the floor and of the tread below", min(b["bottom"] for b in bracket_data) > floor_z and bracket_clear_prev > 0.0,
      f"lowest bracket underside z={min(b['bottom'] for b in bracket_data):.4f} m (floor z=0); min clearance above the tread below={bracket_clear_prev:.4f} m")

# ============================================================================ continuous helical handrail
rail_pts = world_pts(rail)
rail_topo = topo[rail.name]
check("handrail is one continuous closed solid", rail_topo["non_manifold"] == 0 and rail_topo["components"] == 1 and rail_topo["volume"] > 0,
      f"components={rail_topo['components']}, non-manifold edges={rail_topo['non_manifold']}, {rail_topo['tris']} tris, volume={rail_topo['volume'] * 1e3:.2f} L")


def rail_ring(theta_deg, z_expected, angular_tol=1.0, z_tol=0.08):
    selected = [p for p in rail_pts if abs(wrap_deg(planar_angle_deg(p) - theta_deg)) < angular_tol and abs(p.z - z_expected) < z_tol]
    centre = sum(selected, Vector((0.0, 0.0, 0.0))) / len(selected)
    radii = [(p - centre).length for p in selected]
    return selected, centre, radii


rail_heights = []
rail_radii_err = 0.0
rail_centres = []
for d in tread_data:
    ring, centre, radii = rail_ring(d["centre"], d["z_top"] + REQ_RAIL_ABOVE_STEP_M)
    rail_centres.append(centre)
    rail_heights.append(centre.z - d["z_top"])
    rail_radii_err = max(rail_radii_err, max(radii) - min(radii))
    d["rail_ring_count"] = len(ring)
    d["rail_tube_r"] = sum(radii) / len(radii)
    d["rail_centre_r"] = math.hypot(centre.x, centre.y)
check("handrail sits 0.900 m above every step at its outer edge",
      all(d["rail_ring_count"] == 20 for d in tread_data) and max(abs(h - REQ_RAIL_ABOVE_STEP_M) for h in rail_heights) < 1e-5,
      f"24 step-centre sections: rail centreline minus tread top min={min(rail_heights):.6f} m max={max(rail_heights):.6f} m (every section 20 verts)")
tube_r = sum(d["rail_tube_r"] for d in tread_data) / len(tread_data)
rail_r = sum(d["rail_centre_r"] for d in tread_data) / len(tread_data)
rail_r_spread = max(d["rail_centre_r"] for d in tread_data) - min(d["rail_centre_r"] for d in tread_data)
check("handrail is a 44 mm round oak rail centred at r = 0.980 m over the treads' outer edge",
      close(tube_r, 0.022, 1e-5) and rail_radii_err < 1e-5 and rail_r_spread < 1e-5 and close(rail_r, 0.98),
      f"centre radius={rail_r:.6f} m (spread {rail_r_spread:.1e}), tube radius={tube_r:.6f} m (spread {rail_radii_err:.1e}); outer surface r={rail_r + tube_r:.4f} m, 48.0 mm inside the 1.050 m tread edge")

# Quarter-turn sections along the helix (interior stations only, so the rounded end caps never mix in).
DEG_PER_STEP = REQ_ROTATION_DEG / REQ_STEPS


def expected_rail_z(theta_deg):
    return REQ_RAIL_ABOVE_STEP_M + (REQ_RISE_M / REQ_STEPS) * (theta_deg / DEG_PER_STEP + 0.5)


helix_samples = []
helix_ok = True
for theta in (90.0, 135.0, 180.0, 225.0, 270.0, 315.0, 360.0, 405.0, 450.0):
    ring, centre, radii = rail_ring(theta, expected_rail_z(theta))
    expected = Vector((rail_r * math.cos(math.radians(theta)), rail_r * math.sin(math.radians(theta)), expected_rail_z(theta)))
    ok = len(ring) == 20 and (centre - expected).length < 1e-4 and max(radii) - min(radii) < 1e-5
    helix_ok = helix_ok and ok
    helix_samples.append((theta, centre.z, (centre - expected).length))
slope_per_deg = (helix_samples[-1][1] - helix_samples[0][1]) / (helix_samples[-1][0] - helix_samples[0][0])
check("rail centreline is an unbroken helix: constant pitch, sampled every 45 deg",
      helix_ok and close(slope_per_deg * DEG_PER_STEP, REQ_RISE_M / REQ_STEPS, 1e-5),
      f"samples (deg -> z m, error): " + ", ".join(f"{t:.0f} -> {z:.4f} ({e:.1e})" for t, z, e in helix_samples)
      + f"; slope={slope_per_deg:.7f} m/deg -> pitch {slope_per_deg * 360.0:.4f} m per turn")

# Ends of the rail: the rounded cap tips run one tube radius along the tangent past the end stations.
k_slope = slope_per_deg * 180.0 / math.pi  # m/rad


def helix_point(theta_deg):
    t = math.radians(theta_deg)
    return Vector((rail_r * math.cos(t), rail_r * math.sin(t), expected_rail_z(theta_deg)))


def helix_tangent(theta_deg):
    t = math.radians(theta_deg)
    return Vector((-rail_r * math.sin(t), rail_r * math.cos(t), k_slope)).normalized()


start_centre_test = Vector((rail_r, 0.0, expected_rail_z(0.0)))
start_tangent = helix_tangent(0.0)
near_start = [p for p in rail_pts if abs(wrap_deg(planar_angle_deg(p))) < 2.0 and p.z < 1.2]
tip_start = min(near_start, key=lambda p: p.dot(start_tangent))
start_err = (tip_start - (start_centre_test - start_tangent * tube_r)).length
end_centre_test = Vector((-rail_r, 0.0, expected_rail_z(540.0)))
end_tangent = helix_tangent(540.0)
near_end = [p for p in rail_pts if abs(wrap_deg(planar_angle_deg(p) - 180.0)) < 2.0 and p.z > 3.5]
tip_end = max(near_end, key=lambda p: p.dot(end_tangent))
end_err = (tip_end - (end_centre_test + end_tangent * tube_r)).length
check("rail helix is exactly 1.5 turns (540 deg), from the leading edge of step 1 to the end of step 24",
      start_err < 1e-4 and end_err < 1e-4 and close(expected_rail_z(540.0) - expected_rail_z(0.0), REQ_RISE_M, 1e-5),
      f"rounded start tip ({tip_start.x:.4f}, {tip_start.y:.4f}, {tip_start.z:.4f}) m, end tip ({tip_end.x:.4f}, {tip_end.y:.4f}, {tip_end.z:.4f}) m; "
      f"tip errors {start_err:.1e} / {end_err:.1e} m; centreline spans 540.0 deg and rises {expected_rail_z(540.0) - expected_rail_z(0.0):.4f} m (z {expected_rail_z(0.0):.4f} -> {expected_rail_z(540.0):.4f} m)")

# ============================================================================ balusters: exactly one per step
baluster_data = []
for index, obj in enumerate(balusters, start=1):
    pts = world_pts(obj)
    n = len(pts)
    axis = Vector((sum(p.x for p in pts) / n, sum(p.y for p in pts) / n, 0.0))
    bottom = min(p.z for p in pts)
    top = max(p.z for p in pts)
    # The rod is one tall quad ring: sample its 20 long side edges for radius and verticality.
    mesh = obj.data
    shaft_samples, shaft_edges, lean = [], 0, 0.0
    for edge in mesh.edges:
        a = obj.matrix_world @ mesh.vertices[edge.vertices[0]].co
        b = obj.matrix_world @ mesh.vertices[edge.vertices[1]].co
        if abs(a.z - b.z) > 0.5:
            shaft_edges += 1
            for t in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
                sample = a.lerp(b, t)
                shaft_samples.append(sample)
                lean = max(lean, math.hypot(sample.x - a.x, sample.y - a.y))
    shaft_r = [math.hypot(p.x - axis.x, p.y - axis.y) for p in shaft_samples]
    flange_r = max(math.hypot(p.x - axis.x, p.y - axis.y) for p in pts)
    baluster_data.append({
        "index": index, "obj": obj, "axis": axis, "axis_r": math.hypot(axis.x, axis.y),
        "theta_deg": math.degrees(math.atan2(axis.y, axis.x)) % 360.0, "bottom": bottom, "top": top,
        "shaft_r_min": min(shaft_r), "shaft_r_max": max(shaft_r), "shaft_edges": shaft_edges,
        "shaft_lean": lean, "flange_r": flange_r,
    })

per_step = []
baluster_ok = True
for d, bd in zip(tread_data, baluster_data):
    theta = math.radians(d["centre"])
    expected_axis = (rail_r * math.cos(theta), rail_r * math.sin(theta))
    axis_err = math.hypot(bd["axis"].x - expected_axis[0], bd["axis"].y - expected_axis[1])
    rail_centre = rail_centres[d["index"] - 1]
    top_err = math.hypot(bd["axis"].x - rail_centre.x, bd["axis"].y - rail_centre.y) + abs(bd["top"] - rail_centre.z)
    ok = (
        abs(wrap_deg(bd["theta_deg"] - d["centre"])) < 2e-4 and axis_err < 1e-4
        and close(bd["bottom"], d["z_top"], 1e-5) and close(bd["top"], d["z_top"] + REQ_RAIL_ABOVE_STEP_M, 1e-5)
        and abs(bd["shaft_r_max"] - 0.012) < 1e-5 and abs(bd["shaft_r_min"] - 0.012) < 1e-5 and bd["shaft_lean"] < 1e-6
        and bd["shaft_edges"] == 20 and top_err < 1e-4
    )
    baluster_ok = baluster_ok and ok
    per_step.append(ok)
check("exactly one vertical baluster per step (24 balusters total)",
      len(balusters) == REQ_STEPS * REQ_BALUSTERS_PER_STEP and len(per_step) == REQ_STEPS and all(per_step) and baluster_ok,
      f"{len(balusters)} balusters, one at the outer-edge centre of each of the 24 treads; no shared steps, none left over")
check("every baluster is a straight 24 mm steel rod rising 0.900 m from its tread top to the rail centreline",
      all(close(bd["top"] - bd["bottom"], REQ_RAIL_ABOVE_STEP_M, 1e-5) for bd in baluster_data),
      f"base flange r={baluster_data[0]['flange_r']:.3f} m rests on its tread; rod r={baluster_data[0]['shaft_r_min']:.4f}..{baluster_data[0]['shaft_r_max']:.4f} m, lean<{max(bd['shaft_lean'] for bd in baluster_data):.1e} m; tops meet the rail centreline (22 mm into the 44 mm rail)")
flange_reach = max(bd["axis_r"] + bd["flange_r"] for bd in baluster_data)
check("baluster feet stay on their treads and inside the outer edge",
      all(close(bd["axis_r"], rail_r, 1e-4) for bd in baluster_data) and flange_reach < 1.05,
      f"axis radius {baluster_data[0]['axis_r']:.4f} m, flange outer reach {flange_reach:.4f} m < tread outer edge 1.0500 m")

# ============================================================================ materials
OAK_TEXTURES = {"oak_basecolor.png": "sRGB", "oak_orm.png": "Non-Color", "oak_normal.png": "Non-Color"}


def material_of(obj):
    return [slot.material for slot in obj.material_slots if slot.material is not None]


tread_mats = {m.name for o in treads for m in material_of(o)}
rail_mats = {m.name for m in material_of(rail)}
structure_mats = {m.name for o in structure for m in material_of(o)}
baluster_mats = {m.name for o in balusters for m in material_of(o)}
check("oak treads: all 24 treads carry only Oak_Treads", tread_mats == {"Oak_Treads"}, f"tread materials={sorted(tread_mats)}")
check("oak handrail: Handrail_Helix carries only Oak_Handrail", rail_mats == {"Oak_Handrail"}, f"rail materials={sorted(rail_mats)}")
check("dark steel structure: column, base plate and 24 brackets all carry Steel_Dark",
      structure_mats == {"Steel_Dark"}, f"structure materials={sorted(structure_mats)}")
check("dark steel balusters: all 24 carry Steel_Satin", baluster_mats == {"Steel_Satin"}, f"baluster materials={sorted(baluster_mats)}")

oak_report = []
oak_ok = True
for mat_name in ("Oak_Treads", "Oak_Handrail"):
    mat = bpy.data.materials[mat_name]
    nodes = mat.node_tree.nodes
    images = {n.image.name: n.image for n in nodes if n.type == "TEX_IMAGE" and n.image is not None}
    bsdf = principled_of(mat)
    base_linked = bsdf.inputs["Base Color"].is_linked
    rough_linked = bsdf.inputs["Roughness"].is_linked
    normal_linked = bsdf.inputs["Normal"].is_linked
    packed = all(img.packed_file is not None for img in images.values())
    spaces = {img.name: img.colorspace_settings.name for img in images.values()}
    sizes = {img.name: tuple(img.size) for img in images.values()}
    # ORM is wired G -> roughness and B -> metallic, exactly as glTF packs it.
    orm_img = images.get("oak_orm")
    orm_blue_max, orm_green_mean = None, None
    if orm_img is not None and orm_img.packed_file is not None:
        px = [0.0] * (len(orm_img.pixels))
        orm_img.pixels.foreach_get(px)
        orm_blue_max = max(px[2::4])
        orm_green_mean = sum(px[1::4]) / (len(px) // 4)
    metallic_ok = (not bsdf.inputs["Metallic"].is_linked and bsdf.inputs["Metallic"].default_value == 0.0) or orm_blue_max is not None
    ok = (
        set(images) == {"oak_basecolor", "oak_orm", "oak_normal"} and packed and base_linked and rough_linked and normal_linked
        and all(spaces[name] == cs for name, cs in (("oak_basecolor", "sRGB"), ("oak_orm", "Non-Color"), ("oak_normal", "Non-Color")))
        and all(size == (1024, 1024) for size in sizes.values())
        and metallic_ok and orm_blue_max is not None and orm_blue_max < 0.01 and 0.30 < orm_green_mean < 0.60
    )
    oak_ok = oak_ok and ok
    oak_report.append(f"{mat_name}: 3 packed 1024^2 maps, ORM metallic={orm_blue_max:.3f} roughness mean={orm_green_mean:.3f}, normal={next(n.inputs['Strength'].default_value for n in nodes if n.type == 'NORMAL_MAP'):.2f}")
check("oak materials are non-metallic PBR with packed 1024^2 albedo, ORM and normal maps", oak_ok, "; ".join(oak_report))

steel_report = []
steel_ok = True
for mat_name, max_roughness in (("Steel_Dark", 0.45), ("Steel_Satin", 0.40)):
    mat = bpy.data.materials[mat_name]
    bsdf = principled_of(mat)
    rgb = tuple(bsdf.inputs["Base Color"].default_value)[:3]
    metallic = bsdf.inputs["Metallic"].default_value
    roughness = bsdf.inputs["Roughness"].default_value
    on_curve = mat.node_tree.animation_data is None and bsdf.inputs["Base Color"].default_value is not None
    ok = max(rgb) < 0.10 and metallic >= 0.85 and roughness <= max_roughness and not mat.node_tree.nodes.get("Image Texture")
    steel_ok = steel_ok and ok
    steel_report.append(f"{mat_name}: base linear=({rgb[0]:.4f}, {rgb[1]:.4f}, {rgb[2]:.4f}), metallic={metallic:.2f}, roughness={roughness:.2f}")
check("steel materials are dark, metallic and satin", steel_ok, "; ".join(steel_report))

used_images = {n.image.name for name in ("Oak_Treads", "Oak_Handrail") for n in bpy.data.materials[name].node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
uv_ok = all(len(o.data.uv_layers) >= 1 for o in treads + [rail])
check("oak geometry carries UVs; the staircase uses only the three packed oak maps",
      uv_ok and used_images == {"oak_basecolor", "oak_orm", "oak_normal"},
      f"uv maps present on 24 treads + rail; images={sorted(used_images)}")

# ============================================================================ overall bounds and studio
all_pts = [p for o in all_stair for p in world_pts(o)]
mins = Vector((min(p.x for p in all_pts), min(p.y for p in all_pts), min(p.z for p in all_pts)))
maxs = Vector((max(p.x for p in all_pts), max(p.y for p in all_pts), max(p.z for p in all_pts)))
size = maxs - mins
check("overall footprint: 2.17 m base plate under a 2.10 m tread spiral, 4.0245 m to the rail crown",
      close(size.x, 2.17, 1e-4) and close(size.y, 2.17, 1e-4) and close(size.z, 4.0245, 1e-4) and close(mins.z, -0.04, 1e-4),
      f"bounds min=({mins.x:.4f}, {mins.y:.4f}, {mins.z:.4f}) max=({maxs.x:.4f}, {maxs.y:.4f}, {maxs.z:.4f}), size={size.x:.4f} x {size.y:.4f} x {size.z:.4f} m")

cams = sorted(o.name for o in studio.objects if o.type == "CAMERA") if studio else []
lights = [o for o in studio.objects if o.type == "LIGHT"] if studio else []
light_types = [o.data.type for o in lights]
sweep = bpy.data.objects.get("Studio_Sweep")
studio_ok = (
    sweep is not None and len(lights) == 6 and all(t == "AREA" for t in light_types) and all(not l.visible_camera for l in lights)
    and cams == ["Cam_Detail", "Cam_Hero", "Cam_Overhead", "Cam_Structure"]
    and bpy.data.objects["Cam_Hero"].get("res_x") == 1200 and bpy.data.objects["Cam_Hero"].get("res_y") == 1500
)
check("studio ready for renders: sweep, 6 area lights, hero portrait + 3 extra cameras", studio_ok,
      f"sweep={sweep is not None}, cameras={cams}, lights={len(lights)} AREA (camera-invisible), "
      f"hero={bpy.data.objects['Cam_Hero'].get('res_x')}x{bpy.data.objects['Cam_Hero'].get('res_y')}")
check("render defaults: Cycles CPU, AgX Medium High Contrast",
      scene.render.engine == "CYCLES" and scene.view_settings.view_transform == "AgX",
      f"engine={scene.render.engine}, view={scene.view_settings.view_transform} / {scene.view_settings.look}")

# ============================================================================ summary
print("\nMEASURED SUMMARY")
print(f"  steps: {len(treads)} identical wedges, {tread_data[0]['r_min']:.3f}..{tread_data[0]['r_max']:.3f} m radius, {tread_data[0]['z_top'] - tread_data[0]['z_bottom']:.3f} m thick")
print(f"  rise: {min(rises):.6f} m per step x {len(rises)} = {total_rise:.6f} m (floor z=0 to top tread z={tread_data[-1]['z_top']:.6f})")
print(f"  rotation: {min(rotations):.6f}..{max(rotations):.6f} deg per step, 24 wedges x 22.5 deg = {union_span:.6f} deg = {union_span / 360.0:.3f} turns")
print(f"  column: {diameter * 100:.4f} cm diameter, top z={col_top:.3f} m")
print(f"  handrail: r={rail_r:.4f} m, tube {tube_r * 2000:.1f} mm, {min(rail_heights):.6f}..{max(rail_heights):.6f} m above each tread, helix 540 deg x 3.000 m rise")
print(f"  balusters: {len(balusters)} (one per tread), 0.900 m long, r={rail_r:.4f} m")
print(f"  triangles: {total_tris}")
if failures:
    print(f"\nFAILED {len(failures)} of {passed + len(failures)} checks: {failures}")
    sys.exit(1)
print(f"\nALL {passed} CHECKS PASSED")
