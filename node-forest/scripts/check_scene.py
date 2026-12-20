"""Read-only audit of scene.blend: Geometry Nodes graph, terrain, path and trees.

Run: Blender -b scene.blend --python scripts/check_scene.py
Exits non-zero if any invariant fails. Nothing is saved: Density and Seed are
changed in memory only to prove the modifier inputs work, then restored.
"""
import math
import statistics
from collections import Counter, defaultdict

import bpy

ROOT_CONST = {
    "HALF": 10.0,
    "BOTTOM_Z": -1.35,
    "PATH_HALF": 1.5,
    "COS30": math.cos(math.radians(30.0)),
    "KNOLL_CENTER": (-6.1, 0.6),
    "KNOLL_RADIUS": 2.6,
    "DEFAULT_DENSITY": 1.0,
    "DEFAULT_SEED": 11,
}

scene = bpy.context.scene
failures = []


def check(condition, message):
    print(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        failures.append(message)


def dist_to_polyline(x, y, pts):
    best = 1e9
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 == 0.0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
        px, py = ax + t * dx, ay + t * dy
        d = math.hypot(x - px, y - py)
        if d < best:
            best = d
    return best


def eval_mesh(forest):
    forest.update_tag()
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = forest.evaluated_get(dg)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    return ev, mesh


def clear_mesh(ev):
    ev.to_mesh_clear()


# ----------------------------------------------------------------------------- scene structure
forest = bpy.data.objects.get("NodeForest")
check(forest is not None and forest.type == "MESH", "NodeForest mesh object exists")
mod = next((m for m in forest.modifiers if m.type == "NODES"), None) if forest else None
check(mod is not None and mod.name == "Forest Generator", "NodeForest carries the Forest Generator Geometry Nodes modifier")
main_g = bpy.data.node_groups.get("NF Forest Generator")
check(main_g is not None and mod is not None and mod.node_group == main_g,
      "modifier uses the NF Forest Generator node group")

for name in ("NF Terrain Surface", "NF Terrain Slab", "NF Tree Scatter", "NF Ground Cover",
             "NF Path Field", "NF Realize Tint"):
    check(name in bpy.data.node_groups, f"node group {name} exists")

# Exposed modifier inputs
iface = {i.name: i for i in main_g.interface.items_tree if i.in_out == "INPUT"} if main_g else {}
density_sock = iface.get("Density")
seed_sock = iface.get("Seed")
check(density_sock is not None and density_sock.socket_type == "NodeSocketFloat",
      "Density is an exposed float modifier input")
check(seed_sock is not None and seed_sock.socket_type == "NodeSocketInt",
      "Seed is an exposed integer modifier input")
if density_sock is not None:
    check(abs(density_sock.default_value - ROOT_CONST["DEFAULT_DENSITY"]) < 1e-6 and density_sock.min_value == 0.0,
          f"Density defaults to 1.0 with minimum 0.0 (got {density_sock.default_value}, min {density_sock.min_value})")
if seed_sock is not None:
    check(seed_sock.default_value == ROOT_CONST["DEFAULT_SEED"], f"Seed defaults to 11 (got {seed_sock.default_value})")


def mod_input(name):
    sock = iface[name]
    return getattr(mod.properties.inputs, sock.identifier)


def set_input(name, value):
    mod_input(name).value = value
    forest.update_tag()
    bpy.context.view_layer.update()


# Graph content checks
terrain_g = bpy.data.node_groups.get("NF Terrain Surface")
tree_grp = bpy.data.node_groups.get("NF Tree Scatter")
path_grp = bpy.data.node_groups.get("NF Path Field")
cover_g = bpy.data.node_groups.get("NF Ground Cover")
check(terrain_g is not None and sum(1 for n in terrain_g.nodes if n.bl_idname == "ShaderNodeTexNoise") >= 2,
      "terrain height is built from multiple noise textures")
check(tree_grp is not None and any(n.bl_idname == "GeometryNodeDistributePointsOnFaces" and n.distribute_method == "POISSON"
                                   for n in tree_grp.nodes),
      "tree scatter uses Poisson-disk point distribution")
cos_hits = []
if tree_grp is not None:
    for n in tree_grp.nodes:
        if n.bl_idname == "FunctionNodeCompare":
            for s in n.inputs:
                if s.enabled and s.type == "VALUE" and abs(s.default_value - ROOT_CONST["COS30"]) < 1e-4:
                    cos_hits.append(n.label or n.name)
check(len(cos_hits) >= 1, f"slope filter compares face normal.z against cos(30 deg) = {ROOT_CONST['COS30']:.5f}")
if tree_grp is not None:
    has_scale_range = False
    for n in tree_grp.nodes:
        if n.bl_idname == "FunctionNodeRandomValue" and n.data_type == "FLOAT":
            lo, hi = n.inputs["Min"].default_value, n.inputs["Max"].default_value
            if abs(lo - 0.7) < 1e-5 and abs(hi - 1.3) < 1e-5:
                has_scale_range = True
    check(has_scale_range, "random scale range is 0.7 - 1.3")
if path_grp is not None:
    check(any(n.bl_idname == "GeometryNodeProximity" for n in path_grp.nodes), "path field uses Geometry Proximity")
    half_hits = [n for n in path_grp.nodes if n.bl_idname == "ShaderNodeMath"
                 and any(abs(s.default_value - 1.5) < 1e-6 for s in n.inputs if s.enabled and s.type == "VALUE" and not s.is_linked)]
    check(len(half_hits) >= 1, "path field subtracts the 1.5 m half-width (3 m total)")
# Count nodes per group for the record
print("      node counts:", {g.name: len(g.nodes) for g in bpy.data.node_groups if g.name.startswith("NF ")})

# Collections and prototype objects
tree_coll = bpy.data.collections.get("TreePrototypes")
rock_coll = bpy.data.collections.get("RockPrototypes")
bush_coll = bpy.data.collections.get("BushPrototypes")
tuft_coll = bpy.data.collections.get("TuftPrototypes")
studio_coll = bpy.data.collections.get("Studio")
check(all(c is not None for c in (tree_coll, rock_coll, bush_coll, tuft_coll, studio_coll)),
      "prototype collections and Studio exist")
tree_names = sorted(o.name for o in tree_coll.objects) if tree_coll else []
check(tree_names == ["Tree_0_Pine", "Tree_1_Deciduous", "Tree_2_Dead"],
      f"exactly three tree variants exist: {tree_names}")
proto_heights = {}
proto_tris = {}
for name in ("Tree_0_Pine", "Tree_1_Deciduous", "Tree_2_Dead", "Rock_0_Boulder", "Rock_1_Crag",
             "Bush_0_Shrub", "Bush_1_Bracken", "Tuft_0_Grass"):
    obj = bpy.data.objects.get(name)
    if obj is None:
        check(False, f"prototype {name} exists")
        continue
    zs = [v.co.z for v in obj.data.vertices]
    obj.data.calc_loop_triangles()
    proto_heights[name] = max(zs) - min(zs)
    proto_tris[name] = len(obj.data.loop_triangles)
    if name.startswith("Tree_"):
        check(min(zs) > -0.1 and max(zs) > 3.0, f"{name} has its origin at the trunk base and stands {max(zs):.2f} m tall")
check(all(len(o.data.polygons) > 0 for o in tree_coll.objects), "tree prototypes have geometry")
print("      prototype heights:", {k: round(v, 2) for k, v in proto_heights.items()})
print("      prototype tris:   ", proto_tris)

# Path guide curve
path_obj = bpy.data.objects.get("Path_Centerline")
check(path_obj is not None and path_obj.type == "CURVE", "Path_Centerline guide curve exists")
path_pts = [(p.co.x, p.co.y) for p in path_obj.data.splines[0].points]
check(len(path_pts) >= 40, f"path centreline sampled densely ({len(path_pts)} points)")
center_gap = dist_to_polyline(0.0, 0.0, path_pts)
check(center_gap < 0.25, f"path centreline passes through the tile centre (gap {center_gap:.3f} m)")
xs_in = [p[0] for p in path_pts if -10 <= p[1] <= 10]
ys_in = [p[1] for p in path_pts if -10 <= p[1] <= 10]
check(max(xs_in) - min(xs_in) > 3.5 and min(ys_in) <= -9.9 and max(ys_in) >= 9.9,
      f"path winds across the whole tile (x {min(xs_in):.1f}..{max(xs_in):.1f}, y {min(ys_in):.1f}..{max(ys_in):.1f})")

# ----------------------------------------------------------------------------- evaluated mesh: default
ev, mesh = eval_mesh(forest)
attrs = mesh.attributes
kind = attrs["nf_kind"].data
stype = attrs["surf_type"].data
fn = attrs["fn"].data
polys = mesh.polygons
verts = mesh.vertices

used_slots = sorted({p.material_index for p in mesh.polygons})
slot_names = [mesh.materials[i].name if i < len(mesh.materials) and mesh.materials[i] else None for i in used_slots]
check(slot_names == ["Forest_Matte"], f"single vertex-colour material in use across all faces: {slot_names}")
mat = bpy.data.materials.get("Forest_Matte")
if mat is not None:
    nt = mat.node_tree
    has_vc = any(n.bl_idname == "ShaderNodeVertexColor" and n.layer_name == "Col" for n in nt.nodes)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    linked = bsdf.inputs["Base Color"].is_linked
    check(has_vc and linked, "Forest_Matte reads the Col colour attribute into Base Color")
    check(not any(n.bl_idname == "ShaderNodeTexImage" for n in nt.nodes), "no image textures are needed")
    check(abs(bsdf.inputs["Roughness"].default_value - 0.86) < 1e-4, "matte roughness 0.86")
check(not mat.use_backface_culling, "material is double-sided (grass blades visible from both sides)")

# --- terrain slab: faces with nf_kind == 0
slab_xs, slab_ys, slab_zs = [], [], []
top_area = 0.0
top_plan_area = 0.0
steep_area = 0.0
top_slopes = []
type_area = defaultdict(float)
type_count = Counter()
top_tris = []  # (x0,y0,x1,y1,x2,y2, nz, type, face_index)
for p in polys:
    if kind[p.index].value != 0:
        continue
    t = stype[p.index].value
    type_area[t] += p.area
    type_count[t] += 1
    for vi in p.vertices:
        co = verts[vi].co
        slab_xs.append(co.x)
        slab_ys.append(co.y)
        slab_zs.append(co.z)
    if t in (0, 1, 2):
        top_area += p.area
        c0, c1, c2 = (verts[vi].co for vi in p.vertices)
        top_plan_area += 0.5 * abs((c1.x - c0.x) * (c2.y - c0.y) - (c2.x - c0.x) * (c1.y - c0.y))
        nz = fn[p.index].vector.z
        slope = math.degrees(math.acos(max(-1.0, min(1.0, nz))))
        top_slopes.append(slope)
        if slope > 30.0:
            steep_area += p.area
        coords = [verts[vi].co for vi in p.vertices]
        top_tris.append((coords[0].x, coords[0].y, coords[1].x, coords[1].y, coords[2].x, coords[2].y, nz, t, p.index))

check(abs(min(slab_xs) + 10.0) < 1e-4 and abs(max(slab_xs) - 10.0) < 1e-4
      and abs(min(slab_ys) + 10.0) < 1e-4 and abs(max(slab_ys) - 10.0) < 1e-4,
      f"terrain slab spans exactly 20 x 20 m in plan (x {min(slab_xs):.2f}..{max(slab_xs):.2f}, y {min(slab_ys):.2f}..{max(slab_ys):.2f})")
check(abs(min(slab_zs) - ROOT_CONST["BOTTOM_Z"]) < 1e-4, f"flat underside sits at z = {ROOT_CONST['BOTTOM_Z']} m")
check(abs(top_plan_area - 400.0) < 0.5 and 400.0 <= top_area < 425.0,
      f"top surface covers the 20 x 20 m plan area ({top_plan_area:.2f} m^2 plan, {top_area:.2f} m^2 on the slopes)")
top_z = [c[2] for c in (verts[vi].co for p in polys if kind[p.index].value == 0 and stype[p.index].value in (0, 1, 2) for vi in p.vertices)]
slope_sorted = sorted(top_slopes)
median_slope = slope_sorted[len(slope_sorted) // 2]
p90_slope = slope_sorted[int(len(slope_sorted) * 0.90)]
check(min(top_z) > -0.9 and 1.4 < max(top_z) < 2.8,
      f"noise hills are gentle: top z range {min(top_z):.2f}..{max(top_z):.2f} m (median {statistics.median(top_z):.2f})")
check(4.0 < median_slope < 20.0 and p90_slope < 30.0,
      f"most of the terrain is gentle (median slope {median_slope:.1f} deg, p90 {p90_slope:.1f} deg, max {max(top_slopes):.1f} deg)")
check(steep_area > 5.0 and steep_area < 45.0,
      f"rocky knoll creates faces steeper than 30 deg (area {steep_area:.2f} m^2, {sum(1 for s in top_slopes if s > 30.0)} faces)")
check(type_area[3] > 20 and type_area[4] > 60, f"slab sides carry soil ({type_area[3]:.1f} m^2) and bedrock ({type_area[4]:.1f} m^2) bands")
check(type_count[5] == 1 and abs(type_area[5] - 400.0) < 1e-3, "slab underside is closed by one 20 x 20 m face")

# Spatial hash for point-in-triangle lookups on the top terrain surface
CELL = 0.6
grid = defaultdict(list)


def tri_key(cx, cy):
    return (int(math.floor(cx / CELL)), int(math.floor(cy / CELL)))


for ti, (x0, y0, x1, y1, x2, y2, nz, t, pi) in enumerate(top_tris):
    xa, xb = int(math.floor(min(x0, x1, x2) / CELL)), int(math.floor(max(x0, x1, x2) / CELL))
    ya, yb = int(math.floor(min(y0, y1, y2) / CELL)), int(math.floor(max(y0, y1, y2) / CELL))
    for gx in range(xa, xb + 1):
        for gy in range(ya, yb + 1):
            grid[(gx, gy)].append(ti)


def top_face_at(x, y):
    for ti in grid.get(tri_key(x, y), ()):
        x0, y0, x1, y1, x2, y2, nz, t, pi = top_tris[ti]
        d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(d) < 1e-12:
            continue
        a = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / d
        b = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / d
        c = 1.0 - a - b
        if a >= -1e-6 and b >= -1e-6 and c >= -1e-6:
            return ti
    return None


# --- path: dirt faces vs. centreline distance, plus measured width across stations
dirt_area = type_area[1]
dirt_centers = []
for p in polys:
    if kind[p.index].value == 0 and stype[p.index].value == 1:
        c = p.center
        dirt_centers.append(dist_to_polyline(c.x, c.y, path_pts))
check(type_area[0] > 200 and dirt_area > 60 and type_area[2] > 8,
      f"surface classes cover grass ({type_area[0]:.1f} m^2), dirt ({dirt_area:.1f} m^2) and rock ({type_area[2]:.1f} m^2)")
check(max(dirt_centers) <= 1.86,
      f"every dirt face lies inside the 3 m corridor + edge wobble (max centre distance {max(dirt_centers):.2f} m)")
# Stations every ~0.55 m along the curve inside the tile.
cum = [0.0]
for (a, b) in zip(path_pts, path_pts[1:]):
    cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
station_pts = []
acc = 0.0
for i in range(1, len(path_pts) - 1):
    if cum[i] - acc < 0.55:
        continue
    acc = cum[i]
    x, y = path_pts[i]
    if -9.3 <= y <= 9.3:
        tx, ty = path_pts[i + 1][0] - path_pts[i - 1][0], path_pts[i + 1][1] - path_pts[i - 1][1]
        ln = math.hypot(tx, ty)
        station_pts.append((x, y, -ty / ln, tx / ln))
widths = []
center_is_dirt = True
STEP = 0.04
for (x, y, nx, ny) in station_pts:
    half = 3.6
    n_steps = int(round(2 * half / STEP)) + 1
    flags = []
    for k in range(n_steps):
        s = -half + k * STEP
        ti = top_face_at(x + nx * s, y + ny * s)
        flags.append(ti is not None and top_tris[ti][7] == 1)
    mid = n_steps // 2
    if not flags[mid]:
        center_is_dirt = False
        continue
    if any(flags):
        lo = mid
        while lo > 0 and flags[lo - 1]:
            lo -= 1
        hi = mid
        while hi < n_steps - 1 and flags[hi + 1]:
            hi += 1
        widths.append((hi - lo + 1) * STEP)
mean_width = statistics.mean(widths) if widths else 0.0
check(center_is_dirt, f"all {len(station_pts)} path stations have dirt on the centreline")
check(2.55 <= mean_width <= 3.45 and min(widths) >= 1.75 and max(widths) <= 4.25,
      f"measured dirt path width: mean {mean_width:.2f} m, min {min(widths):.2f} m, max {max(widths):.2f} m over {len(widths)} stations")

# --- trees
tid = attrs["nf_tid"].data
var = attrs["nf_variant"].data
scl = attrs["nf_scale"].data
rot = attrs["nf_rot"].data
org = attrs["nf_origin"].data
tree_verts = defaultdict(set)
tree_info = {}
tree_tris = Counter()
for p in polys:
    if kind[p.index].value != 1:
        continue
    tv = {tid[verts[vi].index].value for vi in p.vertices}
    assert len(tv) == 1
    t = next(iter(tv))
    tree_verts[t].update(p.vertices)
    if t not in tree_info:
        vi = p.vertices[0]
        o = org[vi].vector
        tree_info[t] = {"variant": var[vi].value, "scale": scl[vi].value, "rot": rot[vi].value,
                        "origin": (o.x, o.y, o.z), "tris": 0}
    tree_info[t]["tris"] += 1
for t, d in tree_info.items():
    zs = [verts[vi].co.z for vi in tree_verts[t]]
    d["height"] = max(zs) - d["origin"][2]
    d["zmin"] = min(zs) - d["origin"][2]
    d["zmax"] = max(zs) - d["origin"][2]


def tree_stats(info):
    return {
        "count": len(info),
        "variants": Counter(d["variant"] for d in info.values()),
        "scales": [d["scale"] for d in info.values()],
        "rots": [d["rot"] for d in info.values()],
        "min_path": min(dist_to_polyline(d["origin"][0], d["origin"][1], path_pts) for d in info.values()) if info else None,
        "max_abs": max((max(abs(d["origin"][0]), abs(d["origin"][1])) for d in info.values()), default=0.0),
        "min_slope": None,
    }


def validate_placement(info, label):
    ok = True
    worst_slope = 0.0
    for d in info.values():
        x, y, z = d["origin"]
        ti = top_face_at(x, y)
        if ti is None:
            ok = False
            continue
        nz = top_tris[ti][6]
        slope = math.degrees(math.acos(max(-1.0, min(1.0, nz))))
        worst_slope = max(worst_slope, slope)
        if slope > 30.0 + 1e-3:
            ok = False
    return ok, worst_slope


default_count = len(tree_info)
default_origins = {(round(d["origin"][0], 4), round(d["origin"][1], 4)) for d in tree_info.values()}
st0 = tree_stats(tree_info)
print("      TREE SUMMARY:", default_count, "trees, variants", dict(st0["variants"]),
      "tris", sum(d["tris"] for d in tree_info.values()))
check(default_count >= 200, f"at least 200 trees are scattered at default Density/Seed ({default_count})")
check(set(st0["variants"]) == {0, 1, 2} and min(st0["variants"].values()) >= 25,
      f"all three variants are represented: pine {st0['variants'][0]}, deciduous {st0['variants'][1]}, dead {st0['variants'][2]}")
check(all(0.699 <= s <= 1.301 for s in st0["scales"]) and min(st0["scales"]) < 0.78 and max(st0["scales"]) > 1.22
      and len({round(s, 4) for s in st0["scales"]}) > 0.95 * default_count,
      f"random scales lie in 0.70-1.30 and span the range: {min(st0['scales']):.3f}..{max(st0['scales']):.3f}")
rot_bins = Counter(int((r % (2 * math.pi)) / (2 * math.pi) * 6) for r in st0["rots"])
check(all(0.0 <= r < 2 * math.pi for r in st0["rots"]) and len({round(r, 4) for r in st0["rots"]}) > 0.9 * default_count
      and min(rot_bins.values()) > 0.08 * default_count,
      f"random Z rotations fill 0-360 deg: {len(set(round(r, 3) for r in st0['rots']))} distinct values, 6-bin spread {sorted(rot_bins.values())}")
check(st0["min_path"] > 1.5 + 0.3, f"no tree stands in or beside the 3 m path (closest trunk {st0['min_path']:.2f} m from the centreline)")
check(st0["max_abs"] <= 10.0 - 0.5 + 1e-3, f"all tree origins stay inside the tile (max |x|,|y| = {st0['max_abs']:.2f} m)")
slope_ok, worst_slope = validate_placement(tree_info, "default")
check(slope_ok, f"every tree origin sits on a terrain face gentler than 30 deg (steepest {worst_slope:.1f} deg; steep faces cover {steep_area:.1f} m^2 elsewhere)")
# Height equals prototype height * instance scale for every tree: uniform scale, upright Z-only rotation.
height_err = 0.0
for d in tree_info.values():
    proto_name = ("Tree_0_Pine", "Tree_1_Deciduous", "Tree_2_Dead")[d["variant"]]
    expected = proto_heights[proto_name] * d["scale"]
    height_err = max(height_err, abs((d["zmax"] - d["zmin"]) - expected))
check(height_err < 0.02, f"uniform scale and upright Z-only rotation confirmed on all trees (max height error {height_err:.4f} m)")
var_heights = {v: statistics.median(d["height"] for d in tree_info.values() if d["variant"] == v) for v in (0, 1, 2)}
check(var_heights[0] > var_heights[1] and var_heights[0] > var_heights[2],
      f"variant heights match the prototypes: pine {var_heights[0]:.2f} m, deciduous {var_heights[1]:.2f} m, dead {var_heights[2]:.2f} m (median)")

# --- ground cover
detail = attrs["nf_detail"].data
cover_tris = Counter()
cover_area = Counter()
for p in polys:
    if kind[p.index].value == 2:
        cover_tris[detail[p.index].value] += 1
        cover_area[detail[p.index].value] += p.area
print("      COVER tris by layer (boulders, meadow rocks, path stones, shrubs, tufts):",
      [cover_tris[i] for i in range(5)])
check(sum(cover_tris.values()) > 4000 and all(cover_tris[i] > 0 for i in range(5)),
      "all five ground-cover layers are present")
approx_boulders = cover_tris[0] / proto_tris["Rock_0_Boulder"]
approx_stones = cover_tris[2] / proto_tris["Rock_0_Boulder"]
approx_shrubs = cover_tris[3] / 75.0
approx_tufts = cover_tris[4] / proto_tris["Tuft_0_Grass"]
print(f"      cover estimate: ~{approx_boulders:.0f} boulders, ~{cover_tris[1] / 90:.0f} meadow rocks, "
      f"~{approx_stones:.0f} path stones, ~{approx_shrubs:.0f} shrubs, ~{approx_tufts:.0f} tufts")
# Placement samples by layer (face centroids)
layer_samples = defaultdict(list)
for p in polys:
    if kind[p.index].value == 2:
        layer_samples[detail[p.index].value].append((p.center.x, p.center.y))
knoll = ROOT_CONST["KNOLL_CENTER"]
boulder_far = max((math.hypot(x - knoll[0], y - knoll[1]) for x, y, in layer_samples[0]), default=0.0)
check(boulder_far <= ROOT_CONST["KNOLL_RADIUS"] + 1.3,
      f"steep-slope boulders cluster on the rocky knoll (max {boulder_far:.2f} m from its centre)")
stone_far = max((dist_to_polyline(x, y, path_pts) for x, y in layer_samples[2]), default=0.0)
check(stone_far <= 1.5, f"stepping stones sit inside the dirt path (max {stone_far:.2f} m from centreline)")
clear_min = {}
for layer, name in ((1, "meadow rocks"), (3, "shrubs"), (4, "tufts")):
    clear_min[layer] = min(dist_to_polyline(x, y, path_pts) for x, y in layer_samples[layer])
check(clear_min[1] > 1.25 and clear_min[3] > 1.0 and clear_min[4] > 1.0,
      f"meadow rocks, shrubs and tufts keep out of the path (closest {clear_min[1]:.2f}, {clear_min[3]:.2f}, {clear_min[4]:.2f} m)")

# --- default Density/Seed consistency after restoring later
print("      default parameters: Density", mod_input("Density").value, "Seed", mod_input("Seed").value)
check(abs(mod_input("Density").value - 1.0) < 1e-6 and mod_input("Seed").value == 11,
      "saved defaults are Density = 1.0 and Seed = 11")

# Release the default mesh before re-evaluating with modified inputs.
cover_default = sum(cover_tris.values())
slab_default = sum(type_count.values())
ev.to_mesh_clear()

# ----------------------------------------------------------------------------- Density input tests
set_input("Density", 0.5)
ev, mesh = eval_mesh(forest)
attrs = mesh.attributes
kind = attrs["nf_kind"].data
tid = attrs["nf_tid"].data
ids_half = set()
for p in mesh.polygons:
    if kind[p.index].value == 1:
        ids_half.add(tid[mesh.vertices[p.vertices[0]].index].value)
cover_half = sum(1 for p in mesh.polygons if kind[p.index].value == 2)
check(70 <= len(ids_half) <= 0.68 * default_count,
      f"Density 0.5 lowers the tree count to {len(ids_half)} (from {default_count})")
check(cover_half == cover_default, "changing Density leaves ground cover untouched")
ev.to_mesh_clear()

set_input("Density", 0.0)
ev, mesh = eval_mesh(forest)
kind0 = mesh.attributes["nf_kind"].data
zero_trees = sum(1 for p in mesh.polygons if kind0[p.index].value == 1)
zero_cover = sum(1 for p in mesh.polygons if kind0[p.index].value == 2)
zero_slab = sum(1 for p in mesh.polygons if kind0[p.index].value == 0)
check(zero_trees == 0, "Density 0 removes every tree")
check(zero_cover > 4000 and zero_slab > 9000, "terrain and ground cover remain at Density 0")
ev.to_mesh_clear()

set_input("Density", 2.0)
ev, mesh = eval_mesh(forest)
kind2 = mesh.attributes["nf_kind"].data
tid2 = mesh.attributes["nf_tid"].data
var2 = mesh.attributes["nf_variant"].data
ids2 = set()
vars2 = set()
for p in mesh.polygons:
    if kind2[p.index].value == 1:
        ids2.add(tid2[mesh.vertices[p.vertices[0]].index].value)
        vars2.add(var2[mesh.vertices[p.vertices[0]].index].value)
check(len(ids2) > 1.3 * default_count,
      f"Density 2.0 raises the tree count to {len(ids2)} (from {default_count})")
check(vars2 == {0, 1, 2}, "all three variants still appear at Density 2.0")
ev.to_mesh_clear()

set_input("Density", 1.0)
ev, mesh = eval_mesh(forest)
kindr = mesh.attributes["nf_kind"].data
tids_r = set(mesh.attributes["nf_tid"].data[mesh.vertices[p.vertices[0]].index].value
             for p in mesh.polygons if kindr[p.index].value == 1)
check(len(tids_r) == default_count, f"restoring Density 1.0 returns to {len(tids_r)} trees")
ev.to_mesh_clear()

# ----------------------------------------------------------------------------- Seed input tests
set_input("Seed", 29)
ev, mesh = eval_mesh(forest)
# Reuse the tree analysis helpers on this mesh.
attrs_s = mesh.attributes
kind_s = attrs_s["nf_kind"].data
tid_s = attrs_s["nf_tid"].data
var_s = attrs_s["nf_variant"].data
scl_s = attrs_s["nf_scale"].data
rot_s = attrs_s["nf_rot"].data
org_s = attrs_s["nf_origin"].data
info_s = {}
tv_s = defaultdict(set)
for p in mesh.polygons:
    if kind_s[p.index].value != 1:
        continue
    vi = p.vertices[0]
    t = tid_s[mesh.vertices[vi].index].value
    tv_s[t].update(p.vertices)
    if t not in info_s:
        o = org_s[vi].vector
        info_s[t] = {"variant": var_s[vi].value, "scale": scl_s[vi].value, "rot": rot_s[vi].value,
                     "origin": (o.x, o.y, o.z), "tris": 0}
for t, d in info_s.items():
    zs = [mesh.vertices[vi].co.z for vi in tv_s[t]]
    d["height"] = max(zs) - d["origin"][2]
    d["zmax"] = max(zs) - d["origin"][2]
    d["zmin"] = min(zs) - d["origin"][2]
st_s = tree_stats(info_s)
origins_s = {(round(d["origin"][0], 4), round(d["origin"][1], 4)) for d in info_s.values()}
slope_ok_s, worst_s_s = validate_placement(info_s, "seed29")
check(st_s["count"] >= 200, f"Seed 29 still scatters at least 200 trees ({st_s['count']})")
check(len(origins_s - default_origins) > 0.8 * st_s["count"], "changing Seed relocates the forest")
check(set(st_s["variants"]) == {0, 1, 2} and all(0.699 <= s <= 1.301 for s in st_s["scales"])
      and all(0.0 <= r < 2 * math.pi for r in st_s["rots"]),
      "Seed 29 keeps all three variants, scales in 0.70-1.30 and Z rotations in 0-360 deg")
check(st_s["min_path"] > 1.5 + 0.3 and slope_ok_s,
      f"Seed 29 still avoids the path (closest {st_s['min_path']:.2f} m) and slopes > 30 deg (steepest {worst_s_s:.1f} deg)")
ev.to_mesh_clear()

set_input("Seed", 11)
ev, mesh = eval_mesh(forest)
kind_b = mesh.attributes["nf_kind"].data
tid_b = mesh.attributes["nf_tid"].data
org_b = mesh.attributes["nf_origin"].data
origins_b = set()
for p in mesh.polygons:
    if kind_b[p.index].value == 1:
        o = org_b[p.vertices[0]].vector
        origins_b.add((round(o.x, 4), round(o.y, 4)))
check(origins_b == default_origins, "restoring Seed 11 reproduces the original forest exactly")
ev.to_mesh_clear()

# ----------------------------------------------------------------------------- studio isolation
studio_objs = list(studio_coll.all_objects) if studio_coll else []
check(any(o.type == "LIGHT" for o in studio_objs) and any(o.type == "CAMERA" for o in studio_objs),
      "Studio holds the render lights and cameras")
check(all(not o.name.startswith(("Light_", "Cam_", "Studio_")) for o in bpy.data.collections["NodeForest"].objects),
      "no studio lights, cameras or ground are in the exported NodeForest collection")
proto_coll = bpy.data.collections.get("Prototypes")
check(proto_coll is not None and proto_coll.hide_render
      and not (set(proto_coll.all_objects) & set(bpy.data.collections["NodeForest"].objects)),
      "prototype collection is hidden from render and separate from the exported NodeForest collection")
check(abs(mod_input("Density").value - 1.0) < 1e-6 and mod_input("Seed").value == 11,
      "Density and Seed are restored to their saved defaults after the audit")

print(f"\n{len(failures)} failure(s)")
if failures:
    for f in failures:
        print("  FAILED:", f)
    raise SystemExit(1)
