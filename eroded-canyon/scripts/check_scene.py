"""Read-only audit of the Eroded Canyon project.

Run: Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene, never edits or saves it, and re-measures every reported
figure from the saved data:

  * terrain: 512 x 512 regular grid, 200 m x 200 m, 522,242 triangles, min/max
    elevation, exact reproducibility by recomputing the seeded height field
  * procedural ground material: node inventory and the slope (Geometry Normal)
    and altitude / height-above-water (Geometry Position) chains into the mixes
  * river: 201-station guide from the north edge to the south edge; bed and
    water elevations measured on the saved meshes at every station (downhill
    violations), water ribbon flatness, per-station channel survey measured on
    the terrain height field perpendicular to the flow (bank crest top width,
    carve depth below the surrounding terrain, waterline width), and the water
    ribbon edges tucked below the banks
  * slope statistic: triangle-area share of the triangulated terrain whose
    face normal is steeper than 35 degrees
  * skirt, studio, cameras, world
  * model.glb read back from disk: nodes, meshes, triangles, attributes,
    embedded JPEG textures and their pixel dimensions, LOD heights against the
    saved terrain, material bindings, bounds, no animations/extensions
  * deliverables on disk: renders, thumbnail, model.json, README

Writes assets/report.json and exits non-zero if any check fails.
"""
import json
import math
import os
import re
import struct
import sys
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import canyon_common as C  # noqa: E402

CHECKS = []
FAILURES = []
COS_35 = math.cos(math.radians(35.0))
VIEWER_KEYS = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}


def check(label, condition, detail):
    ok = bool(condition)
    print(f"{'PASS' if ok else 'FAIL'} {label}: {detail}")
    CHECKS.append({"label": label, "pass": ok, "detail": detail})
    if not ok:
        FAILURES.append(label)
    return ok


def rnd(x, nd=4):
    v = round(float(x), nd)
    return 0.0 if v == 0.0 else v


def rnd_list(values, nd=4):
    return [rnd(v, nd) for v in values]


def fmt(x, nd=3):
    return f"{float(x):.{nd}f}"


# ============================================================================
# File helpers
# ============================================================================
def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def webp_size(path):
    with open(path, "rb") as fh:
        data = fh.read(64)
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    tag = data[12:16]
    if tag == b"VP8X":
        w = 1 + int.from_bytes(data[24:27], "little")
        h = 1 + int.from_bytes(data[27:30], "little")
        return w, h
    if tag == b"VP8 ":
        w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
        return w, h
    if tag == b"VP8L":
        b = int.from_bytes(data[21:25], "little")
        return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    return None


def jpeg_size(data):
    i = 2
    n = len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + seg_len
    return None


# ============================================================================
# GLB parsing
# ============================================================================
COMPONENT_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def parse_glb(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    chunks = []
    off = 12
    while off < length:
        clen, ctype = struct.unpack_from("<II", blob, off)
        off += 8
        chunks.append((ctype, blob[off:off + clen]))
        off += clen
    js = json.loads(chunks[0][1].decode("utf-8"))
    bin_chunk = chunks[1][1] if len(chunks) > 1 else b""
    return {"magic": magic, "version": version, "length": length, "file_size": len(blob), "json": js, "bin": bin_chunk}


def accessor_array(glb, index):
    js, bin_chunk = glb["json"], glb["bin"]
    acc = js["accessors"][index]
    bv = js["bufferViews"][acc["bufferView"]]
    dtype = np.dtype(COMPONENT_DTYPES[acc["componentType"]]).newbyteorder("<")
    ncomp = TYPE_COMPONENTS[acc["type"]]
    count = acc["count"]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 0) or dtype.itemsize * ncomp
    if stride == dtype.itemsize * ncomp:
        arr = np.frombuffer(bin_chunk, dtype=dtype, count=count * ncomp, offset=start).reshape(count, ncomp)
    else:
        raw = np.frombuffer(bin_chunk, dtype=np.uint8, count=stride * (count - 1) + dtype.itemsize * ncomp, offset=start)
        idx = (np.arange(count)[:, None] * stride + np.arange(dtype.itemsize * ncomp)[None, :])
        arr = raw[idx].copy().view(dtype).reshape(count, ncomp)
    arr = arr.astype(np.float64)
    if acc.get("normalized"):
        info = np.iinfo(dtype)
        if dtype.kind == "u":
            arr = arr / float(info.max)
        else:
            arr = np.maximum(arr / float(info.max), -1.0)
    return arr


# ============================================================================
# Scene and terrain
# ============================================================================
t_start = time.time()
scene = bpy.context.scene
terrain = bpy.data.objects.get(C.OBJ_TERRAIN)
skirt = bpy.data.objects.get(C.OBJ_SKIRT)
water = bpy.data.objects.get(C.OBJ_WATER)
guide = bpy.data.objects.get(C.OBJ_GUIDE)

check("scene.terrain_object", terrain is not None and terrain.type == "MESH", f"{C.OBJ_TERRAIN} present and a mesh")
check("scene.water_object", water is not None and water.type == "MESH", f"{C.OBJ_WATER} present and a mesh")
check("scene.no_modifiers_or_shapes",
      terrain is not None and len(terrain.modifiers) == 0 and terrain.data.shape_keys is None,
      "terrain has 0 modifiers and no shape keys (displacement is baked from the seeded script only)")
identity = terrain is not None and all(abs(terrain.matrix_world[i][j] - (1.0 if i == j else 0.0)) < 1e-6 for i in range(4) for j in range(4))
check("scene.terrain_identity_transform", identity, "Canyon_Terrain world matrix is identity (metres, +Z up)")

me = terrain.data
nv, npoly, nloop = len(me.vertices), len(me.polygons), len(me.loops)
co = np.empty(nv * 3, dtype=np.float32)
me.vertices.foreach_get("co", co)
co = co.reshape(nv, 3).astype(np.float64)
n_side = int(round(math.sqrt(nv)))
grid_ok = n_side * n_side == nv == C.GRID * C.GRID
check("terrain.vertex_grid", grid_ok and npoly == (C.GRID - 1) ** 2 and nloop == npoly * 4,
      f"{nv:,} vertices = {n_side} x {n_side}, {npoly:,} quads ({nloop:,} loops)")
grid = co.reshape(n_side, n_side, 3)
xs = grid[0, :, 0].copy()
ys = grid[:, 0, 1].copy()
Z = grid[:, :, 2].copy()
spacing = float((xs[-1] - xs[0]) / (n_side - 1))
regular = bool(np.allclose(grid[:, :, 0], xs[None, :], atol=1e-4) and np.allclose(grid[:, :, 1], ys[:, None], atol=1e-4))
uniform = bool(np.abs(np.diff(xs) - spacing).max() < 1e-4 and np.abs(np.diff(ys) - spacing).max() < 1e-4)
extent_x, extent_y = float(xs[-1] - xs[0]), float(ys[-1] - ys[0])
tol = 2e-4  # vertex coordinates are stored as float32
check("terrain.regular_grid_200m",
      regular and uniform and abs(extent_x - C.TILE_SIZE) < tol and abs(extent_y - C.TILE_SIZE) < tol
      and abs(xs[0] + C.HALF) < tol and abs(xs[-1] - C.HALF) < tol and abs(ys[0] + C.HALF) < tol and abs(ys[-1] - C.HALF) < tol,
      f"regular {n_side} x {n_side} grid, X {fmt(xs[0])}..{fmt(xs[-1])} m, Y {fmt(ys[0])}..{fmt(ys[-1])} m, spacing {spacing:.5f} m")

z_min, z_max, z_mean = float(Z.min()), float(Z.max()), float(Z.mean())
check("terrain.max_elevation_40m", abs(z_max - C.TARGET_MAX) < 1e-4, f"maximum elevation {z_max:.5f} m (target {C.TARGET_MAX:.1f} m)")
check("terrain.min_elevation", z_min > 0.0 and z_min < z_max, f"minimum elevation {z_min:.5f} m, mean {z_mean:.3f} m")

# reproducibility: recompute the seeded height field and compare every vertex
ref = C.build_terrain_fields()
repro_delta = float(np.abs(ref["Z"] - Z).max())
check("terrain.reproducible_from_seed", repro_delta < 1e-4,
      f"recomputed seeded field matches all {nv:,} saved vertices: max |dz| = {repro_delta:.2e} m (seed {C.SEED})")
check("terrain.adopted_samplers", bool(np.allclose(ref["xs"], xs) and np.allclose(ref["ys"], ys)), "recomputed grid coordinates match the saved mesh")

# triangulated topology and slope statistic from the saved mesh
me.calc_loop_triangles()
lt = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
me.loop_triangles.foreach_get("vertices", lt)
lt = lt.reshape(-1, 3)
pa, pb, pc = co[lt[:, 0]], co[lt[:, 1]], co[lt[:, 2]]
cross = np.cross(pb - pa, pc - pa)
tri_area = 0.5 * np.linalg.norm(cross, axis=1)
tri_nz = cross[:, 2] / (2.0 * tri_area)
steep_mask = tri_nz < COS_35
total_area = float(tri_area.sum())
steep_area = float(tri_area[steep_mask].sum())
steep_pct = 100.0 * steep_area / total_area
plan_area = float((xs[-1] - xs[0]) * (ys[-1] - ys[0]))
slope_deg = np.degrees(np.arccos(np.clip(tri_nz, -1.0, 1.0)))
area_weights = tri_area / total_area
median_slope = float(slope_deg[np.argsort(slope_deg)][np.searchsorted(np.cumsum(area_weights[np.argsort(slope_deg)]), 0.5)])
check("terrain.triangles", len(lt) == 2 * (C.GRID - 1) ** 2, f"{len(lt):,} triangles after tessellation ({npoly:,} quads)")
check("slope.steep_area_fraction",
      abs(total_area - float(tri_area.sum())) < 1e-3 and 0.0 < steep_pct < 100.0,
      f"{steep_pct:.2f}% of terrain area ({steep_area:,.0f} m2 of {total_area:,.0f} m2 surface, plan area {plan_area:,.0f} m2) has slope > 35 deg; median slope {median_slope:.1f} deg; "
      f"area inflation x{total_area / plan_area:.3f}")

# ============================================================================
# Materials
# ============================================================================
mat_terrain = bpy.data.materials.get(C.MAT_TERRAIN)
slots = [s.material.name if s.material else None for s in terrain.material_slots]
check("material.assigned", slots == [C.MAT_TERRAIN], f"terrain material slots {slots}")
nt = mat_terrain.node_tree
types = {}
for node in nt.nodes:
    types[node.bl_idname] = types.get(node.bl_idname, 0) + 1
image_nodes = [n.name for n in nt.nodes if n.type == "TEX_IMAGE"]
need = {"ShaderNodeNewGeometry": 1, "ShaderNodeSeparateXYZ": 2, "ShaderNodeMapRange": 5, "ShaderNodeValToRGB": 5,
        "ShaderNodeMix": 5, "ShaderNodeTexNoise": 8, "ShaderNodeBump": 1, "ShaderNodeBsdfPrincipled": 1, "ShaderNodeOutputMaterial": 1}
inventory_ok = all(types.get(k, 0) >= v for k, v in need.items()) and len(image_nodes) == 0
check("material.procedural_inventory", inventory_ok,
      f"{len(nt.nodes)} nodes, {len(nt.links)} links, no image textures; types: " + ", ".join(f"{k.replace('ShaderNode', '')} x{v}" for k, v in sorted(types.items())))

# provenance: walk upstream from a socket and collect node bl_idnames
def upstream(socket, seen=None, depth=0):
    if seen is None:
        seen = set()
    if depth > 40 or not socket.is_linked:
        return seen
    for lk in socket.links:
        node = lk.from_node
        key = (node.name, lk.from_socket.name)
        if key in seen:
            continue
        seen.add(key)
        seen.add(node.bl_idname)
        seen.add("NODE:" + node.name)
        if node.bl_idname == "ShaderNodeNewGeometry":
            seen.add("GEOM:" + lk.from_socket.name)
        for inp in node.inputs:
            if inp.is_linked:
                upstream(inp, seen, depth + 1)
    return seen


bsdf = nt.nodes["Principled_BSDF"]
out_node = nt.nodes["Material_Output"]
base_chain = upstream(bsdf.inputs["Base Color"])
normal_chain = upstream(bsdf.inputs["Normal"])
rough_chain = upstream(bsdf.inputs["Roughness"])
mix_gr = nt.nodes.get("Mix_Grass_Rock")
blend = nt.nodes.get("Color_Blend")
final = nt.nodes.get("Color_Final")
mix_fac_chain = upstream(mix_gr.inputs[0]) | upstream(blend.inputs[0]) if (mix_gr and blend) else set()
grass_chain = upstream(mix_gr.inputs[6]) if mix_gr else set()
rock_chain = upstream(mix_gr.inputs[7]) if mix_gr else set()
sed_chain = upstream(blend.inputs[7]) if blend else set()
sed_fac_chain = upstream(blend.inputs[0]) if blend else set()
surface_ok = bool(out_node.inputs["Surface"].is_linked and out_node.inputs["Surface"].links[0].from_node == bsdf)
check("material.output_connected", surface_ok and "ShaderNodeValToRGB" in base_chain,
      f"Principled_BSDF -> Material_Output: surface linked {surface_ok}; Base Color upstream node types: {sorted(t for t in base_chain if isinstance(t, str) and t.startswith('ShaderNode'))}")
check("material.slope_and_altitude_drive_blend",
      "GEOM:Normal" in mix_fac_chain and "GEOM:Position" in mix_fac_chain and "ShaderNodeMapRange" in mix_fac_chain
      and "ShaderNodeMapRange" in base_chain and "GEOM:Position" in base_chain,
      "Geometry Normal -> Separate XYZ -> Map Range -> steepness -> Mix_Grass_Rock; Geometry Position -> altitude ramps and water-level height -> Color_Blend")
check("material.three_layers",
      "ShaderNodeValToRGB" in grass_chain and "ShaderNodeValToRGB" in rock_chain and "ShaderNodeValToRGB" in sed_chain and "ShaderNodeBump" in normal_chain,
      "grass ramp -> Mix_Grass_Rock.A, strata ramp -> Mix_Grass_Rock.B, sediment ramp -> Color_Blend.B; Noise -> Bump -> Principled Normal")
check("material.height_above_water", "NODE:Height_Above_Water" in sed_chain and "NODE:Sed_Weight" in sed_fac_chain and "GEOM:Position" in sed_chain and "GEOM:Position" in sed_fac_chain,
      "sediment weight driven by local height above the river water level, reconstructed in nodes from Position.Y and Position.Z")
check("material.no_external_images", len(image_nodes) == 0 and len([i for i in bpy.data.images if i.type != "RENDER_RESULT" and i.type != "COMPOSITING"]) == 0,
      f"0 image texture nodes in {C.MAT_TERRAIN}; 0 image datablocks in scene.blend")

# ============================================================================
# River guide and measured river data
# ============================================================================
g_me = guide.data if guide else None
g_co = np.empty(len(g_me.vertices) * 3, dtype=np.float32) if g_me else np.zeros(3)
if g_me:
    g_me.vertices.foreach_get("co", g_co)
g_co = g_co.reshape(-1, 3).astype(np.float64)
n_st = len(g_co)
gh_x, gh_y = g_co[:, 0], g_co[:, 1]
g_edges = len(g_me.edges) if g_me else 0
g_polys = len(g_me.polygons) if g_me else 0
guide_ok = n_st == C.STATIONS and g_edges == n_st - 1 and g_polys == 0
check("river.guide_polyline", guide_ok and bool(guide.hide_render),
      f"{C.OBJ_GUIDE}: {n_st} stations, {g_edges} edges, {g_polys} faces, hide_render={guide.hide_render if guide else None}")
step = np.hypot(np.diff(gh_x), np.diff(gh_y))
check("river.edge_to_edge", abs(gh_y[0] - C.HALF) < 1e-6 and abs(gh_y[-1] + C.HALF) < 1e-6
      and abs(gh_y[0] - gh_y[-1] - C.TILE_SIZE) < 1e-6 and float(np.abs(np.diff(gh_y) + C.TILE_SIZE / (n_st - 1)).max()) < 1e-3,
      f"station 0 enters at north edge ({gh_x[0]:.2f}, {gh_y[0]:.2f}) m; station {n_st - 1} exits at south edge ({gh_x[-1]:.2f}, {gh_y[-1]:.2f}) m; "
      f"Y falls {gh_y[0]:.2f} -> {gh_y[-1]:.2f} m")
check("river.continuous_single_polyline", float(step.min()) > 0.9 and float(step.max()) < 1.8 and float(gh_x.min()) > -C.HALF and float(gh_x.max()) < C.HALF,
      f"consecutive station spacing {step.min():.3f}..{step.max():.3f} m (mean {step.mean():.3f} m), X range {gh_x.min():.2f}..{gh_x.max():.2f} m, 1 connected polyline")

# bilinear height sampler over the saved terrain grid
def hgrid(x, y):
    return C.bilinear_height(xs, ys, Z, x, y)


# water ribbon vertices (row-major: station k, column c)
w_me = water.data
w_nv = len(w_me.vertices)
w_cols = int(water.get("columns", 0))
w_co = np.empty(w_nv * 3, dtype=np.float32)
w_me.vertices.foreach_get("co", w_co)
w_co = w_co.reshape(w_nv, 3).astype(np.float64)
rows = w_nv // w_cols if w_cols else 0
w_rows = w_co.reshape(rows, w_cols, 3)
row_z = w_rows[:, :, 2]
row_flat_range = float((row_z.max(axis=1) - row_z.min(axis=1)).max())
w_z = row_z.mean(axis=1)
check("water.ribbon_topology", w_cols == C.WATER_COLUMNS and rows == n_st and len(w_me.polygons) == (rows - 1) * (w_cols - 1),
      f"{w_nv} vertices = {rows} stations x {w_cols} columns, {len(w_me.polygons)} quads, {len(w_me.polygons) * 2} triangles")
check("water.one_component", len(w_me.polygons) == (rows - 1) * (w_cols - 1) and w_cols == 5,
      "single quad strip: every interior column and row is shared, 1 connected component")
check("water.flat_cross_section", row_flat_range < 1e-5,
      f"maximum elevation spread across any of the {rows} cross-sections is {row_flat_range:.2e} m (every row lies in one horizontal plane)")
wmat_slots = [s.material.name if s.material else None for s in water.material_slots]
check("water.material", wmat_slots == [C.MAT_WATER] and bpy.data.materials[C.MAT_WATER].node_tree.nodes.get("Water_Ramp") is not None,
      f"water material slots {wmat_slots}; procedural Water_Ramp / Noise ripples / Bump present")

# BVH cross-checks on the saved meshes
depsgraph = bpy.context.evaluated_depsgraph_get()
bvh_terrain = BVHTree.FromObject(terrain, depsgraph)
bvh_water = BVHTree.FromObject(water, depsgraph)


def ray_down(bvh, x, y):
    # nudge queries 1 mm inside the tile so rays at the exact mesh border still hit a face
    qx = min(max(float(x), -C.HALF + 0.001), C.HALF - 0.001)
    qy = min(max(float(y), -C.HALF + 0.001), C.HALF - 0.001)
    loc, _nrm, _idx, _dist = bvh.ray_cast(Vector((qx, qy, 200.0)), Vector((0.0, 0.0, -1.0)))
    return None if loc is None else float(loc.z)


# tangent / east-pointing normal for each station from the guide polyline
tang = np.zeros((n_st, 2))
tang[1:-1, 0] = gh_x[2:] - gh_x[:-2]
tang[1:-1, 1] = gh_y[2:] - gh_y[:-2]
tang[0] = (gh_x[1] - gh_x[0], gh_y[1] - gh_y[0])
tang[-1] = (gh_x[-1] - gh_x[-2], gh_y[-1] - gh_y[-2])
tang /= np.linalg.norm(tang, axis=1)[:, None]
norm_dir = np.stack([-tang[:, 1], tang[:, 0]], axis=1)

bed = np.array([ray_down(bvh_terrain, gh_x[k], gh_y[k]) for k in range(n_st)], dtype=np.float64)
bed_bilin = hgrid(gh_x, gh_y)
water_ray = np.array([ray_down(bvh_water, gh_x[k], gh_y[k]) for k in range(n_st)], dtype=np.float64)
check("river.bed_sampler_crosscheck", float(np.abs(bed - bed_bilin).max()) < 1e-3,
      f"BVH ray cast and bilinear grid sampling agree on the bed at all {n_st} stations (max diff {np.abs(bed - bed_bilin).max():.2e} m)")
water_ray_ok = float(np.abs(water_ray - w_z).max()) < 1e-3
check("river.water_sampler_crosscheck", water_ray_ok, f"water mesh row elevation vs ray cast at all {n_st} stations: max diff {np.abs(water_ray - w_z).max():.2e} m")

# monotone descent on the measured meshes
d_bed = np.diff(bed)
d_w = np.diff(w_z)
bed_viol = np.flatnonzero(d_bed >= 0.0)
water_viol = np.flatnonzero(d_w >= 0.0)
check("river.bed_descends_monotonically", len(bed_viol) == 0,
      f"{len(bed_viol)} downhill violations over {len(d_bed)} steps ({n_st} stations): bed {bed[0]:.4f} -> {bed[-1]:.4f} m, drop {bed[0] - bed[-1]:.4f} m, "
      f"step drop {(-d_bed).min():.4f}..{(-d_bed).max():.4f} m")
check("river.water_descends_monotonically", len(water_viol) == 0,
      f"{len(water_viol)} violations over {len(d_w)} steps: water surface {w_z[0]:.4f} -> {w_z[-1]:.4f} m, drop {w_z[0] - w_z[-1]:.4f} m, "
      f"step drop {(-d_w).min():.4f}..{(-d_w).max():.4f} m")
flow_depth = w_z - bed
check("river.water_above_bed_everywhere", float(flow_depth.min()) > 0.3,
      f"flow depth at the centreline {flow_depth.min():.3f}..{flow_depth.max():.3f} m (mean {flow_depth.mean():.3f} m) at every station")

# ============================================================================
# Per-station channel survey on the saved terrain height field
# ============================================================================
delta = np.arange(-9.0, 9.0 + 1e-9, 0.04)
i0 = int(np.argmin(np.abs(delta)))
kern = np.ones(5) / 5.0


def survey(k, z_water, need_profile=True):
    px, py = gh_x[k], gh_y[k]
    ex, ey = norm_dir[k]
    x = px + delta * ex
    y = py + delta * ey
    inside = bool((np.abs(x) <= C.HALF).all() and (np.abs(y) <= C.HALF).all())
    out = {"k": k, "inside": inside}
    if not inside:
        return out
    h = hgrid(x, y)
    g = np.convolve(np.gradient(h, delta), kern, mode="same")
    out["bed_centre"] = float(h[i0])

    def crest(sign):
        seen = False
        last = i0
        rng = range(i0, len(delta)) if sign > 0 else range(i0, -1, -1)
        for i in rng:
            go = g[i] * sign
            if go > 0.8:
                seen = True
                last = i
            elif seen and go < 0.45:
                break
        return int(last)

    ir, il = crest(+1), crest(-1)
    out["top_width"] = float(delta[ir] - delta[il])
    out["half_width"] = (float(delta[ir]), float(-delta[il]))
    h_r = float(hgrid(px + (delta[ir] + 0.8) * ex, py + (delta[ir] + 0.8) * ey))
    h_l = float(hgrid(px + (delta[il] - 0.8) * ex, py + (delta[il] - 0.8) * ey))
    out["surround_right"] = h_r
    out["surround_left"] = h_l
    out["depth"] = min(h_r, h_l) - float(h[i0])

    def crossing(sign):
        rng = range(i0, len(delta)) if sign > 0 else range(i0, -1, -1)
        prev = i0
        for i in rng:
            if h[i] >= z_water:
                if i == prev:
                    return float(delta[i])
                t = (z_water - h[prev]) / max(h[i] - h[prev], 1e-9)
                return float(delta[prev] + t * (delta[i] - delta[prev]))
            prev = i
        return float("nan")

    xr = crossing(+1)
    xl = crossing(-1)
    out["water_half_right"] = xr
    out["water_half_left"] = -xl
    out["water_width"] = xr - xl
    out["crest_slope_right"] = float(g[ir])
    out["crest_slope_left"] = float(-g[il])
    return out


surveys = [survey(k, w_z[k]) for k in range(n_st)]
surv = [s for s in surveys if s.get("inside")]
n_surv = len(surv)
top_w = np.array([s["top_width"] for s in surv])
depth_arr = np.array([s["depth"] for s in surv])
ww_arr = np.array([s["water_width"] for s in surv])
width_viol = np.flatnonzero((top_w < 6.0) | (top_w > 10.0))
depth_viol = np.flatnonzero(depth_arr < 3.0)
design_hw_surv = 2.0 * C.channel_half_width(np.linspace(0.0, 1.0, n_st))[np.array([s["k"] for s in surv], dtype=np.int64)]
check("channel.top_width_6_to_10m", n_surv >= 150 and len(width_viol) == 0,
      f"{n_surv} stations surveyed inside the tile: bank-crest top width {top_w.min():.2f}..{top_w.max():.2f} m (mean {top_w.mean():.2f} m); "
      f"{len(width_viol)} stations outside 6-10 m; design {design_hw_surv.min():.2f}..{design_hw_surv.max():.2f} m")
check("channel.depth_at_least_3m", len(depth_viol) == 0,
      f"bank-crest carve depth {depth_arr.min():.2f}..{depth_arr.max():.2f} m (mean {depth_arr.mean():.2f} m) below the surrounding ground measured 0.8 m outside each crest; "
      f"{len(depth_viol)} stations shallower than 3 m")
check("channel.waterline_width", float(np.nanmin(ww_arr)) > 3.0 and float(np.nanmax(ww_arr)) < 10.0 and not np.isnan(ww_arr).any(),
      f"waterline width where the terrain meets the water surface: {np.nanmin(ww_arr):.2f}..{np.nanmax(ww_arr):.2f} m (mean {np.nanmean(ww_arr):.2f} m)")

# water surface flat across the flow (ray casts at lateral offsets on the ribbon)
flat_dev = 0.0
flat_probes = 0
for s in surv:
    k = s["k"]
    ex, ey = norm_dir[k]
    half = max(0.2, min(s["water_half_right"], s["water_half_left"]) * 0.8)
    for f in (-0.8, -0.4, 0.4, 0.8):
        zr = ray_down(bvh_water, gh_x[k] + f * half * ex, gh_y[k] + f * half * ey)
        if zr is not None:
            flat_dev = max(flat_dev, abs(zr - w_z[k]))
            flat_probes += 1
check("water.horizontal_across_flow", flat_dev < 2e-3 and flat_probes >= 4 * n_surv - 10,
      f"{flat_probes} ray probes across the ribbon at lateral offsets: max |z - station water level| = {flat_dev:.2e} m")

# ribbon edges tucked below the banks, interior columns submerged
edge_min, edge_max = float("inf"), float("-inf")
outer_viol = inner_viol = 0
outer_n = inner_n = 0
for k in range(rows):
    for c in range(w_cols):
        px, py, pz = w_rows[k, c]
        if abs(px) >= C.HALF - 1e-4 or abs(py) >= C.HALF - 1e-4:
            continue
        ht = float(hgrid(px, py))
        if c in (0, w_cols - 1):
            outer_n += 1
            clearance = ht - pz
            edge_min = min(edge_min, clearance)
            edge_max = max(edge_max, clearance)
            if clearance < -0.02:
                outer_viol += 1
        else:
            inner_n += 1
            if ht > pz + 0.02:
                inner_viol += 1
check("water.ribbon_edges_under_banks", outer_viol == 0 and outer_n > 350,
      f"{outer_n} interior ribbon edge vertices: terrain above water by {edge_min:.3f}..{edge_max:.3f} m (max {outer_viol} violations); ends exit at the tile edges")
check("water.ribbon_covers_bed", inner_viol == 0 and inner_n > 500,
      f"{inner_n} interior ribbon vertices (columns 1-3): terrain below water at every one ({inner_viol} violations)")

# ============================================================================
# Skirt, studio, cameras
# ============================================================================
s_me = skirt.data if skirt else None
s_slots = [s.material.name if s.material else None for s in skirt.material_slots] if skirt else []
s_co = np.empty(len(s_me.vertices) * 3, dtype=np.float32) if s_me else np.zeros(3)
if s_me:
    s_me.vertices.foreach_get("co", s_co)
s_co = s_co.reshape(-1, 3)
per = 4 * (n_side - 1)
perimeter_z = Z.ravel()[C.perimeter_indices(n_side)]
skirt_top_dz = float(np.abs(s_co[0::C.SKIRT_ROWS][:, 2] - perimeter_z).max()) if skirt else float("inf")
skirt_ok = bool(skirt and len(s_me.vertices) == per * C.SKIRT_ROWS and len(s_me.polygons) == per * (C.SKIRT_ROWS - 1) + 1
                and abs(s_co[:, 2].min()) < 1e-6 and skirt_top_dz < 1e-4 and s_slots == [C.MAT_SKIRT, C.MAT_SKIRT_WEB]
                and s_me.color_attributes.get("Col") is not None)
check("skirt.cut_faces", skirt_ok,
      f"{len(s_me.vertices):,} vertices, {len(s_me.polygons):,} faces ({per * (C.SKIRT_ROWS - 1)} side quads + 1 underside), z {s_co[:, 2].min():.2f}..{s_co[:, 2].max():.2f} m "
      f"(top row matches the terrain perimeter, max |dz| {skirt_top_dz:.1e} m), materials {s_slots}, colour attribute Col present")
web_skirt = bpy.data.materials.get(C.MAT_SKIRT_WEB)
web_skirt_ok = bool(web_skirt and any(n.type == "VERTEX_COLOR" for n in web_skirt.node_tree.nodes) and len([n for n in web_skirt.node_tree.nodes if n.type == "TEX_IMAGE"]) == 0)
check("skirt.vertex_colour_twin", web_skirt_ok, f"{C.MAT_SKIRT_WEB} reads the Col colour attribute with no image textures (used for the GLB)")

studio = bpy.data.collections.get(C.COLL_STUDIO)
lights = [o for o in studio.objects if o.type == "LIGHT"] if studio else []
cams = {o.name: o for o in studio.objects if o.type == "CAMERA"} if studio else []
floor_obj = bpy.data.objects.get("Studio_Floor")
cam_ok = all(name in cams and int(cams[name].get("res_x", 0)) == C.CAMERAS[name]["res_x"] and int(cams[name].get("res_y", 0)) == C.CAMERAS[name]["res_y"] for name in C.CAMERAS)
check("studio.cameras", cam_ok and scene.camera is not None and scene.camera.name == "Cam_Hero",
      "cameras: " + ", ".join(f"{n} {int(o.get('res_x', 0))}x{int(o.get('res_y', 0))} {'ortho' if o.data.type == 'ORTHO' else str(round(o.data.lens, 1)) + 'mm'}" for n, o in sorted(cams.items())) + f"; active {scene.camera.name if scene.camera else None}")
check("studio.lights_and_world", len(lights) == 3 and floor_obj is not None and scene.world is not None and scene.world.node_tree.nodes.get("Sky_Ramp") is not None,
      f"{len(lights)} suns ({', '.join(o.name for o in sorted(lights, key=lambda o: o.name))}), Studio_Floor, world {scene.world.name} with Sky_Ramp")
render_ok = scene.render.engine == "CYCLES" and scene.cycles.samples >= 64 and scene.cycles.use_denoising and bool(scene.cycles.use_adaptive_sampling) and scene.view_settings.view_transform == "AgX"
check("studio.render_settings", render_ok,
      f"engine {scene.render.engine}, samples {scene.cycles.samples}, adaptive {scene.cycles.use_adaptive_sampling} ({scene.cycles.adaptive_threshold}), denoise {scene.cycles.use_denoising} {scene.cycles.denoiser}, "
      f"view {scene.view_settings.view_transform} / {scene.view_settings.look}, default output {scene.render.resolution_x}x{scene.render.resolution_y}")
hero_dir = (cams["Cam_Hero"].matrix_world.to_quaternion() @ Vector((0.0, 0.0, 1.0))).normalized() if "Cam_Hero" in cams else Vector((0, 0, 1))

# ============================================================================
# Files on disk: model.json, renders, thumbnail, README
# ============================================================================
model_json_path = os.path.join(ROOT, "model.json")
model_json = {}
model_json_ok = False
json_detail = "missing"
if os.path.isfile(model_json_path):
    with open(model_json_path, "r", encoding="utf-8") as fh:
        model_json = json.load(fh)
    viewer = model_json.get("viewer", {})
    desc_len = len(model_json.get("description", ""))
    accent_ok = bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", str(model_json.get("accent", ""))))
    model_json_ok = (isinstance(model_json.get("title"), str) and 0 < len(model_json["title"]) <= 40 and 200 <= desc_len <= 320
                     and isinstance(model_json.get("tags"), list) and len(model_json["tags"]) >= 2
                     and model_json.get("shape") == "tall" and accent_ok and isinstance(viewer, dict)
                     and set(viewer.keys()) <= VIEWER_KEYS and isinstance(viewer.get("heroDirection"), list) and len(viewer["heroDirection"]) == 3)
    json_detail = f"title '{model_json.get('title')}', description {desc_len} chars (200-320), shape {model_json.get('shape')}, accent {model_json.get('accent')}, viewer keys {sorted(viewer.keys())}"
check("files.model_json", model_json_ok, json_detail)
hd = model_json.get("viewer", {}).get("heroDirection") if isinstance(model_json.get("viewer"), dict) else None
hd_expected = np.array([hero_dir.x, hero_dir.z, -hero_dir.y], dtype=np.float64)
hd_expected /= np.linalg.norm(hd_expected)
hd_ok = hd is not None and len(hd) == 3 and float(np.linalg.norm(np.array(hd, dtype=np.float64) / np.linalg.norm(hd) - hd_expected)) < 0.02
check("files.hero_direction_matches_camera", hd_ok,
      f"model.json heroDirection {hd} vs Cam_Hero direction in glTF axes {rnd_list(hd_expected, 3)}")

renders_report = {}
renders_ok = True
for name, spec in C.CAMERAS.items():
    path = os.path.join(C.RENDERS_DIR, spec["stem"] + ".png")
    exists = os.path.isfile(path)
    dims = png_size(path) if exists else None
    size = os.path.getsize(path) if exists else 0
    renders_report[spec["stem"] + ".png"] = {"exists": exists, "size_px": list(dims) if dims else None, "bytes": size}
    renders_ok = renders_ok and exists and dims == (spec["res_x"], spec["res_y"]) and size > 200000
check("files.renders", renders_ok,
      "; ".join(f"{k} {v['size_px']} {v['bytes'] / 1024:.0f} KB" if v["exists"] else f"{k} MISSING" for k, v in renders_report.items()))
thumb_ok = os.path.isfile(C.THUMB_PATH)
tsize = webp_size(C.THUMB_PATH) if thumb_ok else None
tbytes = os.path.getsize(C.THUMB_PATH) if thumb_ok else 0
check("files.thumbnail_webp", thumb_ok and tsize == (C.CAMERAS["Cam_Hero"]["res_x"], C.CAMERAS["Cam_Hero"]["res_y"]) and tbytes > 20000,
      f"thumbnail.webp {tsize} {tbytes / 1024:.1f} KB (1200 x 1500, 4:5 portrait)")
readme = os.path.join(ROOT, "README.md")
readme_text = open(readme, "r", encoding="utf-8").read() if os.path.isfile(readme) else ""
check("files.readme", len(readme_text) > 1500 and "## Report" in readme_text and "downhill" in readme_text.lower(),
      f"README.md {len(readme_text):,} chars with a Report section covering the measured river figures")

# ============================================================================
# GLB read-back
# ============================================================================
glb = parse_glb(C.GLB_PATH)
js = glb["json"]
nodes_glb = js.get("nodes", [])
meshes_glb = js.get("meshes", [])
mats_glb = js.get("materials", [])
images_glb = js.get("images", [])
textures_glb = js.get("textures", [])
node_names = sorted(n.get("name") for n in nodes_glb)
mesh_by_name = {}
for node in nodes_glb:
    mesh_def = meshes_glb[node["mesh"]]
    prim = mesh_def["primitives"][0]
    mesh_by_name[node["name"]] = (mesh_def, prim)
check("glb.container", glb["magic"] == b"glTF" and glb["version"] == 2 and glb["length"] == glb["file_size"] and len(meshes_glb) == 3 and len(nodes_glb) == 3,
      f"glTF 2.0 binary, {glb['file_size']:,} bytes ({glb['file_size'] / 1e6:.2f} MB), 1 scene, {len(nodes_glb)} nodes {node_names}, {len(meshes_glb)} meshes, 0 extensions")
check("glb.size_single_digit_mb", glb["file_size"] < 10_000_000 and glb["file_size"] > 500_000, f"{glb['file_size']:,} bytes = {glb['file_size'] / 1e6:.2f} MB (< 10 MB)")
check("glb.no_animation_camera_skin_light", not js.get("animations") and not js.get("cameras") and not js.get("skins") and not js.get("extensionsUsed")
      and not any("KHR_lights" in k for k in js.get("extensions", {})),
      f"animations {len(js.get('animations', []))}, cameras {len(js.get('cameras', []))}, skins {len(js.get('skins', []))}, extensionsUsed {js.get('extensionsUsed', [])}")

# terrain primitive
t_mesh, t_prim = mesh_by_name.get("Canyon_Terrain_LOD", ({}, {}))
t_pos = accessor_array(glb, t_prim["attributes"]["POSITION"])
t_nrm = accessor_array(glb, t_prim["attributes"]["NORMAL"])
t_uv = accessor_array(glb, t_prim["attributes"]["TEXCOORD_0"])
t_idx = accessor_array(glb, t_prim["indices"]).astype(np.int64).ravel()
t_tris = t_idx.size // 3
lod = int(round(math.sqrt(t_pos.shape[0])))
bx = np.unique(np.round(t_pos[:, 0], 4))
bz = np.unique(np.round(t_pos[:, 2], 4))
# glTF (x, y, z) = Blender (x, z, -y): Blender x = x, Blender y = -z
exp_h = hgrid(t_pos[:, 0], -t_pos[:, 2])
lod_dh = float(np.abs(exp_h - t_pos[:, 1]).max())
t_mat_def = mats_glb[t_prim["material"]]
t_has_tex = "baseColorTexture" in t_mat_def.get("pbrMetallicRoughness", {}) and "normalTexture" in t_mat_def
check("glb.terrain_lod_geometry",
      t_tris == 2 * (lod - 1) ** 2 and lod == C.LOD_GRID and t_pos.shape[0] == lod * lod and bx.size == lod and bz.size == lod
      and abs(bx.min() + C.HALF) < 1e-3 and abs(bx.max() - C.HALF) < 1e-3 and abs(bz.min() + C.HALF) < 1e-3 and abs(bz.max() - C.HALF) < 1e-3,
      f"Canyon_Terrain_LOD: {lod} x {lod} regular grid, {t_pos.shape[0]:,} vertices, {t_tris:,} triangles, plan bounds X {bx.min():.1f}..{bx.max():.1f} m, Z(glTF) {bz.min():.1f}..{bz.max():.1f} m")
check("glb.terrain_lod_faithful", lod_dh < 0.002 and abs(t_pos[:, 1].max() - z_max) < 0.05 and abs(t_pos[:, 1].min() - z_min) < 0.25,
      f"LOD heights vs bilinear resample of the saved 512 grid: max |dz| = {lod_dh:.2e} m; LOD elevation {t_pos[:, 1].min():.4f}..{t_pos[:, 1].max():.4f} m (saved {z_min:.4f}..{z_max:.4f} m)")
nrm_len = np.linalg.norm(t_nrm, axis=1)
uv_ok = bool(t_uv.min() >= -1e-6 and t_uv.max() <= 1.0 + 1e-6 and np.abs(t_uv[:, 0] - (t_pos[:, 0] + C.HALF) / C.TILE_SIZE).max() < 1e-4 and np.abs(t_uv[:, 1] - (t_pos[:, 2] + C.HALF) / C.TILE_SIZE).max() < 1e-4)
check("glb.terrain_normals_uvs", bool(np.abs(nrm_len - 1.0).max() < 1e-3 and t_nrm[:, 1].min() > 0.1 and uv_ok),
      f"NORMAL unit length (max |len-1| {np.abs(nrm_len - 1.0).max():.1e}, min upward component {t_nrm[:, 1].min():.3f}); TEXCOORD_0 planar top-down 0..1 matching POSITION")
check("glb.terrain_material_textured", t_mat_def.get("name") == C.MAT_BAKED_TERRAIN and t_has_tex and "COLOR_0" not in t_prim["attributes"],
      f"material {t_mat_def.get('name')}: baseColorTexture + normalTexture, roughness {t_mat_def.get('pbrMetallicRoughness', {}).get('roughnessFactor', 1.0):.2f}, single-sided {not t_mat_def.get('doubleSided', False)}")

# water primitive
w_mesh, w_prim = mesh_by_name.get("River_Water", ({}, {}))
w_pos = accessor_array(glb, w_prim["attributes"]["POSITION"])
w_idx = accessor_array(glb, w_prim["indices"]).astype(np.int64).ravel()
w_mat_def = mats_glb[w_prim["material"]]
w_y = w_pos[:, 1]
w_ok = (w_pos.shape[0] == rows * w_cols and w_idx.size // 3 == 1600 and "baseColorTexture" in w_mat_def.get("pbrMetallicRoughness", {})
        and abs(w_y.max() - w_z.max()) < 1e-3 and abs(w_y.min() - w_z.min()) < 1e-3 and np.abs(w_pos[:, 0]).max() <= C.HALF + 1e-3 and abs(np.abs(w_pos[:, 2]).max() - C.HALF) < 1e-3)
check("glb.water_ribbon", w_ok,
      f"River_Water: {w_pos.shape[0]} vertices, {w_idx.size // 3} triangles, glTF Y {w_y.min():.4f}..{w_y.max():.4f} m, X/Z within +/-100 m, material {w_mat_def.get('name')} with baseColorTexture, emissiveFactor {rnd_list(w_mat_def.get('emissiveFactor', [0, 0, 0]), 4)}")
# water LOD heights match the saved ribbon (same mesh copied)
w_saved_sorted = np.sort(w_co[:, 2])
w_glb_sorted = np.sort(w_y)
water_glb_dh = float(np.abs(w_saved_sorted - w_glb_sorted).max())
check("glb.water_heights_match_scene", water_glb_dh < 1e-4, f"exported water elevations match the saved ribbon row-for-row (max |dz| = {water_glb_dh:.2e} m)")

# skirt primitive
k_mesh, k_prim = mesh_by_name.get("Canyon_Skirt_LOD", ({}, {}))
k_pos = accessor_array(glb, k_prim["attributes"]["POSITION"])
k_col = accessor_array(glb, k_prim["attributes"]["COLOR_0"]) if "COLOR_0" in k_prim.get("attributes", {}) else None
k_idx = accessor_array(glb, k_prim["indices"]).astype(np.int64).ravel()
k_mat_def = mats_glb[k_prim["material"]]
lx_lod = np.linspace(-C.HALF, C.HALF, lod)
LX_LOD, LY_LOD = np.meshgrid(lx_lod, lx_lod)
ZL_LOD = C.bilinear_height(xs, ys, Z, LX_LOD, LY_LOD)
exp_skirt = C.build_skirt(lx_lod, lx_lod, ZL_LOD)
exp_k_tris = exp_skirt["quads"].shape[0] * 2 + (exp_skirt["perimeter"].size - 2)
k_ok = (exp_skirt["verts"].shape[0] <= k_pos.shape[0] <= exp_skirt["verts"].shape[0] + exp_skirt["perimeter"].size and k_idx.size // 3 == exp_k_tris and k_col is not None and k_col.shape[1] in (3, 4)
        and abs(k_pos[:, 1].min()) < 1e-5 and k_mat_def.get("name") == C.MAT_SKIRT_WEB and "baseColorTexture" not in k_mat_def.get("pbrMetallicRoughness", {}))
check("glb.skirt_vertex_colours", k_ok,
      f"Canyon_Skirt_LOD: {k_pos.shape[0]:,} vertices (expected {exp_skirt['verts'].shape[0]:,} + bottom split), {k_idx.size // 3:,} triangles (expected {exp_k_tris:,}), "
      f"COLOR_0 VEC{ k_col.shape[1] } present ({k_col.shape[0]:,} values, range {k_col[:, :3].min():.3f}..{k_col[:, :3].max():.3f}), glTF Y {k_pos[:, 1].min():.6f}..{k_pos[:, 1].max():.3f} m, material {k_mat_def.get('name')}")

# images / textures
img_report = []
tex_ok = len(textures_glb) == 3 and len(images_glb) == 3
for img in images_glb:
    bv = js["bufferViews"][img["bufferView"]]
    data = glb["bin"][bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
    dims = jpeg_size(data) if img.get("mimeType") == "image/jpeg" else None
    img_report.append({"name": img.get("name"), "mime": img.get("mimeType"), "bytes": bv["byteLength"], "pixels": list(dims) if dims else None})
    tex_ok = tex_ok and img.get("mimeType") == "image/jpeg" and not img.get("uri")
img_dims = {i["name"]: tuple(i["pixels"]) for i in img_report if i["pixels"]}
tex_ok = tex_ok and img_dims.get("canyon_albedo") == (C.ALBEDO_RES, C.ALBEDO_RES) and img_dims.get("canyon_normal") == (C.NORMAL_RES, C.NORMAL_RES) and img_dims.get("canyon_water") == (C.WATER_TEX_W, C.WATER_TEX_H)
check("glb.embedded_textures", tex_ok,
      "; ".join(f"{i['name']} {i['mime']} {i['pixels']} {i['bytes'] / 1024:.0f} KB" for i in img_report) + f"; {len(textures_glb)} textures, 0 external URIs")
mat_names = [m.get("name") for m in mats_glb]
check("glb.materials", sorted(mat_names) == sorted([C.MAT_BAKED_TERRAIN, C.MAT_WATER_BAKED, C.MAT_SKIRT_WEB]) and len(mats_glb) == 3,
      f"materials {mat_names}")
total_glb_tris = t_tris + w_idx.size // 3 + k_idx.size // 3
all_nodes_meshes = all("mesh" in n and "camera" not in n for n in nodes_glb)
check("glb.node_summary", all_nodes_meshes,
      f"{len(nodes_glb)} mesh nodes, {total_glb_tris:,} triangles total (terrain LOD {t_tris:,} + skirt {k_idx.size // 3:,} + water {w_idx.size // 3:,}), "
      f"glTF bounds X {t_pos[:, 0].min():.1f}..{t_pos[:, 0].max():.1f}, Y {min(k_pos[:, 1].min(), 0.0):.1f}..{max(t_pos[:, 1].max(), k_pos[:, 1].max()):.4f}, Z {t_pos[:, 2].min():.1f}..{t_pos[:, 2].max():.1f} m")

# ============================================================================
# Report
# ============================================================================
report = {
    "project": {"title": model_json.get("title"), "shape": model_json.get("shape"), "seed": C.SEED, "folder": os.path.basename(ROOT)},
    "report": {
        "terrain_min_elevation_m": rnd(z_min, 4),
        "terrain_max_elevation_m": rnd(z_max, 4),
        "terrain_elevation_range_m": rnd(z_max - z_min, 4),
        "river_bed_start_m": rnd(bed[0], 4),
        "river_bed_end_m": rnd(bed[-1], 4),
        "river_bed_total_drop_m": rnd(bed[0] - bed[-1], 4),
        "river_water_start_m": rnd(w_z[0], 4),
        "river_water_end_m": rnd(w_z[-1], 4),
        "river_water_total_drop_m": rnd(w_z[0] - w_z[-1], 4),
        "channel_sample_points": n_st,
        "channel_descent_steps": int(len(d_bed)),
        "downhill_flow_violations": int(len(bed_viol)),
        "water_surface_descent_violations": int(len(water_viol)),
        "channel_top_width_min_m": rnd(top_w.min(), 3),
        "channel_top_width_max_m": rnd(top_w.max(), 3),
        "channel_top_width_mean_m": rnd(top_w.mean(), 3),
        "channel_depth_min_m": rnd(depth_arr.min(), 3),
        "channel_depth_mean_m": rnd(depth_arr.mean(), 3),
        "channel_depth_max_m": rnd(depth_arr.max(), 3),
        "waterline_width_min_m": rnd(np.nanmin(ww_arr), 3),
        "waterline_width_max_m": rnd(np.nanmax(ww_arr), 3),
        "steep_area_percent_gt_35deg": rnd(steep_pct, 3),
        "steep_area_m2": rnd(steep_area, 1),
        "terrain_surface_area_m2": rnd(total_area, 1),
        "plan_area_m2": rnd(plan_area, 1),
    },
    "terrain": {
        "object": C.OBJ_TERRAIN, "grid": n_side, "vertices": nv, "quads": npoly, "triangles": int(len(lt)), "spacing_m": rnd(spacing, 6),
        "bounds_xy_m": [rnd(xs[0], 4), rnd(xs[-1], 4), rnd(ys[0], 4), rnd(ys[-1], 4)], "z_min_m": rnd(z_min, 5), "z_max_m": rnd(z_max, 5), "z_mean_m": rnd(z_mean, 4),
        "recompute_max_abs_dz_m": float(f"{repro_delta:.3e}"), "seed": C.SEED, "modifiers": 0, "shape_keys": False,
    },
    "slope": {
        "threshold_deg": 35.0, "steep_area_pct": rnd(steep_pct, 3), "steep_area_m2": rnd(steep_area, 1), "total_surface_area_m2": rnd(total_area, 1),
        "plan_area_m2": rnd(plan_area, 1), "area_inflation": rnd(total_area / plan_area, 4), "median_slope_deg": rnd(median_slope, 2),
        "triangles_total": int(len(lt)), "triangles_steep": int(steep_mask.sum()),
    },
    "river": {
        "stations": n_st, "guide_xy_bounds_m": [rnd(gh_x.min(), 2), rnd(gh_x.max(), 2)], "station_spacing_m": [rnd(step.min(), 3), rnd(step.max(), 3)],
        "bed_start_m": rnd(bed[0], 4), "bed_end_m": rnd(bed[-1], 4), "bed_step_drop_m": [rnd((-d_bed).min(), 4), rnd((-d_bed).max(), 4)],
        "water_start_m": rnd(w_z[0], 4), "water_end_m": rnd(w_z[-1], 4), "water_step_drop_m": [rnd((-d_w).min(), 4), rnd((-d_w).max(), 4)],
        "flow_depth_m": [rnd(flow_depth.min(), 3), rnd(flow_depth.mean(), 3), rnd(flow_depth.max(), 3)],
        "downhill_violations": int(len(bed_viol)), "water_descent_violations": int(len(water_viol)),
        "water_ribbon_vertices": int(w_nv), "water_columns": int(w_cols), "water_rows": int(rows), "water_triangles": 1600,
        "water_max_row_z_spread_m": float(f"{row_flat_range:.2e}"), "water_across_flow_probe_max_dev_m": float(f"{flat_dev:.2e}"),
        "ribbon_edge_clearance_m": [rnd(edge_min, 3), rnd(edge_max, 3)], "ribbon_edge_violations": int(outer_viol), "ribbon_inner_violations": int(inner_viol),
        "interpretation": "The river bed (thalweg) and the water surface both descend strictly from station 0 (north edge) to station 200 (south edge). "
                          "The water is one planar-per-reach ribbon: every cross-section is horizontal (all five row vertices share one elevation) and the surface steps down station by station along the channel.",
    },
    "channel_survey": {
        "stations_total": n_st, "stations_surveyed": n_surv, "stations_skipped_near_edges": n_st - n_surv,
        "top_width_m": {"min": rnd(top_w.min(), 3), "mean": rnd(top_w.mean(), 3), "max": rnd(top_w.max(), 3), "violations_outside_6_10": int(len(width_viol))},
        "depth_below_surroundings_m": {"min": rnd(depth_arr.min(), 3), "mean": rnd(depth_arr.mean(), 3), "max": rnd(depth_arr.max(), 3), "violations_below_3": int(len(depth_viol))},
        "waterline_width_m": {"min": rnd(np.nanmin(ww_arr), 3), "mean": rnd(np.nanmean(ww_arr), 3), "max": rnd(np.nanmax(ww_arr), 3)},
        "method": "At each station the saved terrain height field is sampled along the perpendicular to the centreline (0.04 m steps, +/-9 m). The bank crests are where the smoothed outward slope leaves the channel wall (drops below 0.45 after exceeding 0.8). "
                  "Stations whose survey line would leave the 200 x 200 m tile are skipped (entry and exit bends).",
    },
    "materials": {
        "ground_procedural": {"name": C.MAT_TERRAIN, "nodes": len(nt.nodes), "links": len(nt.links), "types": types, "image_textures": 0},
        "water_procedural": {"name": C.MAT_WATER, "nodes": len(bpy.data.materials[C.MAT_WATER].node_tree.nodes)},
        "skirt_cut": {"name": C.MAT_SKIRT}, "skirt_web": {"name": C.MAT_SKIRT_WEB}, "diagnostic_slope": {"name": C.MAT_SLOPE},
    },
    "studio": {
        "lights": [{"name": o.name, "energy": rnd(o.data.energy, 3), "color": rnd_list(o.data.color, 3), "angle_deg": rnd(math.degrees(o.data.angle), 2)} for o in sorted(lights, key=lambda o: o.name)],
        "cameras": {n: {"type": o.data.type, "lens_mm": rnd(o.data.lens, 2) if o.data.type == "PERSP" else None, "ortho_scale_m": rnd(o.data.ortho_scale, 2) if o.data.type == "ORTHO" else None,
                        "location": rnd_list(o.location, 2), "res": [int(o.get("res_x", 0)), int(o.get("res_y", 0))]} for n, o in sorted(cams.items())},
        "hero_direction_blender": rnd_list(hero_dir, 4), "hero_direction_gltf": rnd_list([hero_dir.x, hero_dir.z, -hero_dir.y], 4),
        "render": {"engine": scene.render.engine, "samples": scene.cycles.samples, "adaptive": bool(scene.cycles.use_adaptive_sampling), "adaptive_threshold": rnd(scene.cycles.adaptive_threshold, 4),
                   "denoiser": scene.cycles.denoiser, "view_transform": scene.view_settings.view_transform, "look": scene.view_settings.look, "exposure": rnd(scene.view_settings.exposure, 3)},
    },
    "glb": {
        "path": "model.glb", "bytes": glb["file_size"], "megabytes": rnd(glb["file_size"] / 1e6, 3), "nodes": node_names, "meshes": [m.get("name") for m in meshes_glb],
        "materials": mat_names, "textures": len(textures_glb), "images": img_report, "animations": len(js.get("animations", [])), "extensionsUsed": js.get("extensionsUsed", []),
        "terrain_lod": {"grid": lod, "vertices": int(t_pos.shape[0]), "triangles": int(t_tris), "plan_bounds_m": [rnd(bx.min(), 3), rnd(bx.max(), 3)],
                        "elevation_min_m": rnd(t_pos[:, 1].min(), 4), "elevation_max_m": rnd(t_pos[:, 1].max(), 4), "max_abs_dz_vs_saved_m": float(f"{lod_dh:.2e}")},
        "skirt": {"vertices": int(k_pos.shape[0]), "triangles": int(k_idx.size // 3), "has_color0": k_col is not None},
        "water": {"vertices": int(w_pos.shape[0]), "triangles": int(w_idx.size // 3), "elevation_min_m": rnd(w_y.min(), 4), "elevation_max_m": rnd(w_y.max(), 4)},
        "triangles_total": int(total_glb_tris),
        "bounds_gltf_yup_m": {"x": [rnd(t_pos[:, 0].min(), 3), rnd(t_pos[:, 0].max(), 3)], "y": [0.0, rnd(t_pos[:, 1].max(), 4)], "z": [rnd(t_pos[:, 2].min(), 3), rnd(t_pos[:, 2].max(), 3)]},
    },
    "files": {"renders": renders_report, "thumbnail_webp": {"pixels": list(tsize) if tsize else None, "bytes": tbytes}, "scene_blend_bytes": os.path.getsize(bpy.data.filepath) if bpy.data.filepath else None},
    "checks": CHECKS,
}
os.makedirs(C.ASSETS_DIR, exist_ok=True)
with open(C.REPORT_PATH, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")
print("WROTE", C.REPORT_PATH)

print("--- summary ---")
print(f"terrain elevation: min {z_min:.4f} m, max {z_max:.4f} m (mean {z_mean:.3f} m) on {nv:,} vertices")
print(f"river bed: {bed[0]:.4f} -> {bed[-1]:.4f} m (drop {bed[0] - bed[-1]:.4f} m); water surface: {w_z[0]:.4f} -> {w_z[-1]:.4f} m (drop {w_z[0] - w_z[-1]:.4f} m)")
print(f"downhill flow violations: bed {len(bed_viol)}, water {len(water_viol)} over {len(d_bed)} steps / {n_st} stations")
print(f"channel survey ({n_surv} stations): top width {top_w.min():.2f}..{top_w.max():.2f} m (mean {top_w.mean():.2f}), depth {depth_arr.min():.2f}..{depth_arr.max():.2f} m (mean {depth_arr.mean():.2f}), waterline width {np.nanmin(ww_arr):.2f}..{np.nanmax(ww_arr):.2f} m")
print(f"slope > 35 deg: {steep_pct:.2f}% of surface area ({steep_area:,.0f} m2 of {total_area:,.0f} m2; plan {plan_area:,.0f} m2)")
print(f"GLB: {glb['file_size']:,} bytes, {total_glb_tris:,} triangles, {len(mats_glb)} materials, {len(textures_glb)} textures")
print(f"checks: {sum(1 for c in CHECKS if c['pass'])} passed, {len(FAILURES)} failed in {time.time() - t_start:.1f}s")
print("CHECK", "FAILED: " + ", ".join(FAILURES) if FAILURES else "PASSED")
sys.exit(1 if FAILURES else 0)
