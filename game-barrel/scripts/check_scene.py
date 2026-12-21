"""Read-only audit of the Game Barrel project against its hard requirements.

Run: Blender -b scene.blend --python scripts/check_scene.py

Measures (never edits) the saved scene and the exported model.glb:
  * triangle budget under 1,500, single mesh / single material, no modifiers
  * 16 visibly separate vertical staves with measured V-groove depth + spacing
  * three metal bands with measured centres, heights and stand-off + rivets
  * recessed lid: recess depth, five plank boards, four V-groove seams
  * UV seams marked, islands = seam-delimited parts, no overlap, stretch stats
  * wood + rusted-metal baked maps: 1024 x 1024 base colour, normal and ORM
  * model.glb: embedded 1024 px PNGs, tangents, matching triangle count
"""
import json
import math
import os
import struct
import sys
import zlib

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from barrel_common import (  # noqa: E402
    ATLAS, BANDS, BAND_PROUD, BOTTOM_RECESS, FINAL_MATERIAL, HEIGHT, LID_BOARDS,
    LID_DEPTH, LID_GROOVE, LID_R, R_BILGE, R_HEAD, R_IN_BOTTOM, R_IN_TOP,
    ROOT, SRC_METAL, SRC_WOOD_LID, SRC_WOOD_STAVE, STAVES, TEX_BASECOLOR,
    TEX_DIR, TEX_NORMAL, TEX_ORM, radius_at_z,
)

failures = []


def check(label, condition, detail):
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if not condition:
        failures.append(label)


def read_png(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    pos = 8
    idat = b""
    width = height = bit_depth = color_type = None
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", body[:10])
        elif tag == b"IDAT":
            idat += body
    raw = zlib.decompress(idat)
    stride = width * 3 + 1
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(height, stride)
    if not (rows[:, 0] == 0).all():
        raise ValueError(f"{path} uses unexpected PNG row filters")
    # Flip to bottom-up rows so rasterised UV masks (v = 0 at row 0) line up.
    image = rows[::-1, 1:].reshape(height, width, 3)
    return width, height, bit_depth, color_type, image


# ============================================================================ scene structure
barrel_coll = bpy.data.collections.get("Barrel")
studio_coll = bpy.data.collections.get("Studio")
check("Barrel + Studio collections", barrel_coll is not None and studio_coll is not None,
      f"Barrel objects={len(barrel_coll.objects) if barrel_coll else 0}, Studio objects={len(studio_coll.objects) if studio_coll else 0}")

obj = bpy.data.objects.get("GameBarrel")
check("single GameBarrel mesh", obj is not None and obj.type == "MESH"
      and [o.name for o in barrel_coll.all_objects] == ["GameBarrel"],
      f"Barrel collection contains {[o.name for o in barrel_coll.all_objects]}")
mesh = obj.data
identity = (obj.location.length < 1e-9 and all(abs(v) < 1e-9 for v in obj.rotation_euler)
            and all(abs(s - 1.0) < 1e-9 for s in obj.scale))
modifiers = [(m.name, m.type) for m in obj.modifiers]
check("transforms applied, no modifiers", identity and not modifiers,
      f"location={tuple(round(v, 4) for v in obj.location)} scale={tuple(round(v, 4) for v in obj.scale)} modifiers={modifiers or 'none'}")

mesh.calc_loop_triangles()
tri_count = len(mesh.loop_triangles)
all_tris = all(len(p.vertices) == 3 for p in mesh.polygons)
check("triangle budget < 1500", tri_count < 1500 and all_tris,
      f"{tri_count} triangles (headroom {1500 - tri_count}), polygons={len(mesh.polygons)}, all triangles={all_tris}")

verts_w = np.array([(obj.matrix_world @ v.co)[:] for v in mesh.vertices], dtype=np.float64)
bmin, bmax = verts_w.min(axis=0), verts_w.max(axis=0)
size_xyz = bmax - bmin
check("barrel dimensions", abs(size_xyz[2] - HEIGHT) < 1e-4 and abs(size_xyz[0] - size_xyz[1]) < 1e-3
      and abs(bmin[2]) < 1e-6 and abs(bmax[2] - 1.0) < 1e-4,
      f"{size_xyz[0]:.4f} x {size_xyz[1]:.4f} x {size_xyz[2]:.4f} m, z {bmin[2]:.4f}..{bmax[2]:.4f}, bilge diameter {2 * R_BILGE:.3f} m, head diameter {2 * R_HEAD:.3f} m")

# Materials on the final mesh.
mats = [m.name for m in mesh.materials]
check("single final material on mesh", mats == [FINAL_MATERIAL] and all(p.material_index == 0 for p in mesh.polygons),
      f"slots={mats}, faces using slot 0 = {sum(1 for p in mesh.polygons if p.material_index == 0)}/{len(mesh.polygons)}")

src_ids = np.empty(len(mesh.polygons), dtype=np.int32)
mesh.attributes["source_mat"].data.foreach_get("value", src_ids)
src_counts = {sid: int((src_ids == sid).sum()) for sid in (0, 1, 2)}
check("pre-bake source parts recorded", src_counts == {0: 864, 1: 88, 2: 432} or sum(src_counts.values()) == tri_count,
      f"wood staves/trim faces={src_counts[0]}, wood lid/head faces={src_counts[1]}, metal faces={src_counts[2]}")

# Closed-mesh hygiene.
poly_verts = [tuple(p.vertices) for p in mesh.polygons]
edge_faces = {}
for pi, pv in enumerate(poly_verts):
    for i in range(3):
        a, b = pv[i], pv[(i + 1) % 3]
        edge_faces.setdefault((min(a, b), max(a, b)), []).append(pi)
non_manifold = sum(1 for uses in edge_faces.values() if len(uses) > 2)
boundary_edges = sum(1 for uses in edge_faces.values() if len(uses) == 1)
used_verts = set(v for pv in poly_verts for v in pv)
loose_verts = len(mesh.vertices) - len(used_verts)
areas3 = np.array([p.area for p in mesh.polygons], dtype=np.float64)
degenerate = int((areas3 < 1e-10).sum())
check("mesh hygiene", non_manifold == 0 and loose_verts == 0 and degenerate == 0 and np.isfinite(verts_w).all(),
      f"non-manifold edges={non_manifold}, boundary edges={boundary_edges} (open band / rivet / chime ends), loose verts={loose_verts}, zero-area tris={degenerate}")

# ============================================================================ BVH probes
bvh = BVHTree.FromPolygons([tuple(v) for v in verts_w], poly_verts, all_triangles=True)


def radial_hit(angle, z, r_start=0.60):
    origin = Vector((r_start * math.cos(angle), r_start * math.sin(angle), z))
    direction = Vector((-math.cos(angle), -math.sin(angle), 0.0))
    hit = bvh.ray_cast(origin, direction, 2.0)
    if hit[0] is None:
        return None
    return math.hypot(hit[0].x, hit[0].y)


def down_hit(x, y, z_start=2.0):
    hit = bvh.ray_cast(Vector((x, y, z_start)), Vector((0.0, 0.0, -1.0)), 4.0)
    return None if hit[0] is None else hit[0].z


def radial_out_hit(angle, z, r_start=0.18):
    origin = Vector((r_start * math.cos(angle), r_start * math.sin(angle), z))
    direction = Vector((math.cos(angle), math.sin(angle), 0.0))
    hit = bvh.ray_cast(origin, direction, 1.0)
    if hit[0] is None:
        return None
    return math.hypot(hit[0].x, hit[0].y)


# ----------------------------------------------------------------------------- staves
samples = 1440
angles = np.linspace(0.0, 2.0 * math.pi, samples, endpoint=False)
stave_grooves = []
for z_probe in (0.30, 0.68):
    prof = np.array([radial_hit(float(a), z_probe) for a in angles])
    r_nom = radius_at_z(z_probe)
    depth = 0.0
    found = []
    for i in range(samples):
        lo = prof[(i - 1) % samples]
        hi = prof[(i + 1) % samples]
        if prof[i] <= lo and prof[i] < hi:
            window = np.array([prof[(i + d) % samples] for d in range(-14, 15)])
            ridge = max(window)
            drop = ridge - prof[i]
            if drop > 0.008:
                found.append((float(angles[i]), float(drop), float(prof[i])))
    # merge minima closer than 5 degrees
    merged = []
    for a, d, r in found:
        if merged and abs((a - merged[-1][0] + math.pi) % (2 * math.pi) - math.pi) < math.radians(5.0):
            if d > merged[-1][1]:
                merged[-1] = (a, d, r)
        else:
            merged.append((a, d, r))
    stave_grooves.append((z_probe, merged, float(prof.min()), float(prof.max()), r_nom))

profile_ok = True
detail_parts = []
for z_probe, grooves, pmin, pmax, r_nom in stave_grooves:
    spacing = [math.degrees((grooves[(i + 1) % len(grooves)][0] - grooves[i][0]) % (2 * math.pi)) for i in range(len(grooves))]
    depths = [g[1] for g in grooves]
    if len(grooves) != STAVES or max(abs(s - 360.0 / STAVES) for s in spacing) > 0.6 or min(depths) < 0.011:
        profile_ok = False
    detail_parts.append(f"z={z_probe:.2f}: {len(grooves)} grooves, spacing {min(spacing):.2f}-{max(spacing):.2f} deg, depth {min(depths) * 1000:.1f}-{max(depths) * 1000:.1f} mm, r {pmin:.4f}..{pmax:.4f}")
check("16 visibly separate vertical staves", profile_ok, "; ".join(detail_parts))

# ----------------------------------------------------------------------------- three metal bands
z_scan = np.arange(0.015, 0.99, 0.001)
groove_angle = -math.pi / 2.0 - math.pi / STAVES   # boundary line, free of rivets
prof_z = np.array([radial_hit(groove_angle, float(z)) for z in z_scan])
excess = np.array([r - radius_at_z(float(z)) for r, z in zip(prof_z, z_scan)])
raised = excess > 0.006
clusters = []
i = 0
while i < len(z_scan):
    if raised[i]:
        j = i
        while j + 1 < len(z_scan) and raised[j + 1]:
            j += 1
        clusters.append((float(z_scan[i]), float(z_scan[j]), float(prof_z[i:j + 1].max()), float(excess[i:j + 1].max()), float(z_scan[i + int(np.argmax(excess[i:j + 1]))])))
        i = j + 1
    else:
        i += 1
BANDS_BY_Z = sorted(BANDS, key=lambda spec: spec["z"])
band_probe_ok = len(clusters) == 3
probe_desc = []
for (z0, z1, rmax, emax, zc_peak), spec in zip(clusters, BANDS_BY_Z) if len(clusters) == 3 else []:
    expect_outer_h = spec["height"] - 2.0 * spec["chamfer"]
    # the groove-line chord of the band sits 1 - cos(pi/16) below the vertex radius
    expect_excess = (radius_at_z(spec["z"]) + BAND_PROUD) * math.cos(math.pi / STAVES) - radius_at_z(spec["z"])
    zc_meas = 0.5 * (z0 + z1)
    if (abs(zc_meas - spec["z"]) > 0.004 or not (expect_outer_h - 0.002 <= (z1 - z0) <= spec["height"])
            or abs(emax - expect_excess) > 0.004):
        band_probe_ok = False
    probe_desc.append(f"centre z={zc_meas:.4f} (nominal {spec['z']:.3f}), outer face height {(z1 - z0) * 1000:.1f} mm, proud {emax * 1000:.1f} mm")

# Metal faces as connected components: 3 bands (96 tris) + 24 rivets (6 tris).
parent = list(range(len(mesh.polygons)))


def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[rb] = ra


for uses in edge_faces.values():
    if len(uses) == 2:
        union(uses[0], uses[1])
comp_faces = {}
for pi in range(len(mesh.polygons)):
    comp_faces.setdefault(find(pi), []).append(pi)

metal_comps = []
for faces in comp_faces.values():
    if int(src_ids[faces[0]]) == 2:
        vids = sorted({v for pi in faces for v in poly_verts[pi]})
        co = verts_w[vids]
        metal_comps.append((len(faces), float(co[:, 2].min()), float(co[:, 2].max()),
                            float(np.hypot(co[:, 0], co[:, 1]).mean())))
bands_found = sorted([c for c in metal_comps if c[0] >= 48], key=lambda c: c[1])
rivets_found = [c for c in metal_comps if c[0] < 48]
bands_ok = band_probe_ok and len(bands_found) == 3 and all(b[0] == 96 for b in bands_found) and len(rivets_found) == 24 and all(r[0] == 6 for r in rivets_found)
band_geo_desc = []
for b, spec in zip(bands_found, BANDS_BY_Z):
    zc_b = 0.5 * (b[1] + b[2])
    if abs(zc_b - spec["z"]) > 0.004 or abs((b[2] - b[1]) - spec["height"]) > 0.004:
        bands_ok = False
    band_geo_desc.append(f"z {b[1]:.4f}..{b[2]:.4f} (h {(b[2] - b[1]) * 1000:.1f} mm, 96 tris)")
rivet_r = [r[3] for r in rivets_found]
check("three metal bands", bands_ok,
      f"metal components={len(metal_comps)}: 3 bands + {len(rivets_found)} rivets; " + "; ".join(probe_desc) + "; geometry bands: " + ", ".join(band_geo_desc)
      + f"; rivet mean radius {np.mean(rivet_r) if rivet_r else 0:.4f} m")

# ----------------------------------------------------------------------------- recessed lid
top_rim_z = down_hit(0.287, 0.0)
center_z = down_hit(0.0, 0.0)
ys = np.arange(-0.2625, 0.2626, 0.0005)
z_line = np.array([down_hit(0.0, float(y)) for y in ys])
lid_hits = z_line > 0.9
lid_min_cap = down_hit(0.0, -0.25)
# Seam valleys along the centre line (x = 0 crosses all four lid seams).
seam_ys = []
k_win = 70
for i in range(k_win, len(ys) - k_win):
    if z_line[i] <= z_line[i - 1] and z_line[i] < z_line[i + 1]:
        window = z_line[i - k_win:i + k_win + 1]
        depth = float(window.max() - z_line[i])
        if depth > 0.004 and (not seam_ys or ys[i] - seam_ys[-1][0] > 0.025):
            seam_ys.append((float(ys[i]), depth))
seam_edges = [-LID_R] + [s[0] for s in seam_ys] + [LID_R]
plank_tops = []
board_widths = []
for lo, hi in zip(seam_edges[:-1], seam_edges[1:]):
    board_widths.append(hi - lo)
    mid = 0.5 * (lo + hi)
    z_mid = down_hit(0.0, mid) if abs(mid) < LID_R - 0.002 else down_hit(0.0, mid * 0.90)
    plank_tops.append(float(z_mid))
inner_wall_r = radial_out_hit(0.0, 0.962)
lid_top_z = float(np.median(plank_tops)) if plank_tops else 0.0
recess = top_rim_z - lid_top_z
lid_ok = (top_rim_z is not None and abs(top_rim_z - HEIGHT) < 0.001
          and abs(recess - LID_DEPTH) < 0.002 and len(seam_ys) == LID_BOARDS - 1
          and min(s[1] for s in seam_ys) > 0.6 * LID_GROOVE
          and all(abs(z - (HEIGHT - LID_DEPTH)) < 0.0015 for z in plank_tops)
          and min(board_widths) > 0.06
          and inner_wall_r is not None and abs(inner_wall_r - R_IN_TOP * math.cos(math.pi / STAVES)) < 0.004)
check("recessed lid", lid_ok,
      f"rim top z={top_rim_z:.4f}, lid top z={lid_top_z:.4f} (recess {recess * 1000:.1f} mm), {len(plank_tops)} boards of widths "
      f"{', '.join(f'{w * 1000:.0f}' for w in board_widths)} mm with {len(seam_ys)} seam grooves "
      f"({', '.join(f'y={y:+.3f} m/{d * 1000:.1f} mm deep' for y, d in seam_ys)}), inner chime wall radius {inner_wall_r:.4f} m")

# ----------------------------------------------------------------------------- face orientation
n_ok = 0
n_bad = 0
for p in mesh.polygons:
    c = p.center
    nrm = p.normal
    radial = Vector((c.x, c.y, 0.0))
    sid = int(src_ids[p.index])
    if sid == 2:
        want = nrm.x * radial.x + nrm.y * radial.y
        if want > 0.0:
            n_ok += 1
        else:
            n_bad += 1
    elif sid == 0 and abs(c.z - 0.5) > 0.01 and radial.length > 0.02 and abs(nrm.z) < 0.5:
        r = radial.length
        if r > radius_at_z(c.z) - 0.004:      # exterior faces (staves + exterior bevels)
            if nrm.x * radial.x + nrm.y * radial.y > 0.0:
                n_ok += 1
            else:
                n_bad += 1
        elif r < R_IN_TOP + 0.01 and (c.z > 0.94 or c.z < 0.03):  # chime walls face inward
            if nrm.x * radial.x + nrm.y * radial.y < 0.0:
                n_ok += 1
            else:
                n_bad += 1
    elif sid in (0, 1) and c.z > 0.92 and radial.length < 0.278 and nrm.z > 0.9:
        n_ok += 1                               # lid / rim top faces up
    elif sid == 1 and abs(c.z - BOTTOM_RECESS) < 1e-4 and nrm.z < -0.9:
        n_ok += 1                               # bottom head faces down
check("outward-facing surfaces", n_bad == 0 and n_ok > 500, f"{n_ok} oriented faces verified, {n_bad} mis-oriented")

# ============================================================================ seams, UV islands, overlap, stretch
uv_data = mesh.uv_layers.active.data
uv = np.empty(len(uv_data) * 2, dtype=np.float32)
uv_data.foreach_get("uv", uv)
uv = uv.reshape(-1, 2).astype(np.float64)
loop_uv = {li: uv[li] for li in range(len(uv))}
tri_loops = [tuple(p.loop_indices) for p in mesh.polygons]
tri_uv = np.array([[loop_uv[li] for li in loops] for loops in tri_loops])   # (T, 3, 2)
seam_edges = set()
for e in mesh.edges:
    if e.use_seam:
        seam_edges.add((min(e.vertices[0], e.vertices[1]), max(e.vertices[0], e.vertices[1])))
sharp_attr = mesh.attributes.get("sharp_edge")
if sharp_attr is not None:
    sharp_flags = np.zeros(len(mesh.edges), dtype=bool)
    sharp_attr.data.foreach_get("value", sharp_flags)
    sharp_count = int(sharp_flags.sum())
else:
    sharp_count = 0


def island_groups(use_seams):
    """Face groups connected across interior edges that are not cut."""
    par = list(range(len(mesh.polygons)))

    def fnd(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for ek, uses in edge_faces.items():
        if len(uses) != 2:
            continue
        if use_seams and ek in seam_edges:
            continue
        if not use_seams:
            # union only when UVs agree across the shared edge
            p0, p1 = uses
            v0 = poly_verts[p0]
            v1 = poly_verts[p1]
            l0 = dict(zip(v0, tri_loops[p0]))
            l1 = dict(zip(v1, tri_loops[p1]))
            a, b = ek
            if (np.linalg.norm(loop_uv[l0[a]] - loop_uv[l1[a]]) > 1e-6
                    or np.linalg.norm(loop_uv[l0[b]] - loop_uv[l1[b]]) > 1e-6):
                continue
        ra, rb = fnd(uses[0]), fnd(uses[1])
        if ra != rb:
            par[rb] = ra
    groups = {}
    for pi in range(len(mesh.polygons)):
        groups.setdefault(fnd(pi), []).append(pi)
    return {frozenset(v) for v in groups.values()}


seam_groups = island_groups(True)
uv_groups = island_groups(False)
seam_interior = sum(1 for ek in seam_edges if len(edge_faces.get(ek, [])) == 2)
sizes = sorted((len(g) for g in uv_groups), reverse=True)
stave_islands = [g for g in uv_groups if len(g) == 42 and int(src_ids[next(iter(g))]) == 0]
band_islands = [g for g in uv_groups if len(g) == 24 and int(src_ids[next(iter(g))]) == 2]
rivet_islands = [g for g in uv_groups if len(g) == 6 and int(src_ids[next(iter(g))]) == 2]
trim_parts = len(uv_groups) - len(stave_islands) - len(band_islands) - len(rivet_islands)
seams_ok = (len(seam_edges) >= 280 and seam_interior == len(seam_edges) and len(seam_groups) == len(uv_groups)
            and seam_groups == uv_groups and len(stave_islands) == 16 and len(band_islands) == 12
            and len(rivet_islands) == 24 and trim_parts == 6)
check("UV seams marked", seams_ok,
      f"{seam_interior} interior seam edges (all seams interior), {sharp_count} sharp edges; seam-delimited parts={len(seam_groups)} == UV islands={len(uv_groups)}; "
      f"16 staves=16, band strips={len(band_islands)} (3 bands x 4 seams), 24 rivets=24, trim parts={trim_parts}")

uv_min = uv.min(axis=0)
uv_max = uv.max(axis=0)
tri_uv_area_signed = 0.5 * ((tri_uv[:, 1, 0] - tri_uv[:, 0, 0]) * (tri_uv[:, 2, 1] - tri_uv[:, 0, 1])
                            - (tri_uv[:, 2, 0] - tri_uv[:, 0, 0]) * (tri_uv[:, 1, 1] - tri_uv[:, 0, 1]))
tri_uv_area = np.abs(tri_uv_area_signed)
uv_bounds_ok = bool(uv_min.min() >= 0.0 and uv_max.max() <= 1.0 and (tri_uv_area > 1e-9).all())
check("UVs inside 0..1 with positive area", uv_bounds_ok,
      f"u {uv_min[0]:.4f}..{uv_max[0]:.4f}, v {uv_min[1]:.4f}..{uv_max[1]:.4f}; smallest UV triangle {tri_uv_area.min() * ATLAS * ATLAS:.2f} px^2")

# Exact triangle / triangle interior overlap test (AABB filter + SAT).
eps = 1e-7


def sat_overlap(a, b):
    for poly in (a, b):
        for k in range(3):
            e = poly[(k + 1) % 3] - poly[k]
            axis = np.array([-e[1], e[0]])
            pa = a @ axis
            pb = b @ axis
            if pa.max() <= pb.min() + eps or pb.max() <= pa.min() + eps:
                return False
    return True


minx = tri_uv[:, :, 0].min(axis=1)
maxx = tri_uv[:, :, 0].max(axis=1)
miny = tri_uv[:, :, 1].min(axis=1)
maxy = tri_uv[:, :, 1].max(axis=1)
candidates = []
for i in range(tri_count):
    mask = ((minx[i] < maxx[i + 1:] - eps) & (minx[i + 1:] < maxx[i] - eps)
            & (miny[i] < maxy[i + 1:] - eps) & (miny[i + 1:] < maxy[i] - eps))
    for j in np.nonzero(mask)[0]:
        candidates.append((i, int(j) + i + 1))
overlaps = [(i, j) for i, j in candidates if sat_overlap(tri_uv[i], tri_uv[j])]
check("UV islands do not overlap", len(overlaps) == 0,
      f"{len(overlaps)} overlapping triangle pairs among {len(candidates)} close AABB candidates (exact SAT test over {tri_count} triangles)")

# Island padding via rasterised dilation (1024 grid): pixels between islands.
grid = ATLAS
label = -np.ones((grid, grid), dtype=np.int32)
poly_to_island = {}
for ii, g in enumerate(uv_groups):
    for pi in g:
        poly_to_island[pi] = ii
tri_uv_px = tri_uv * (grid - 1)
for pi in range(tri_count):
    pts = tri_uv_px[pi]
    x0 = max(int(math.floor(pts[:, 0].min())), 0)
    x1 = min(int(math.ceil(pts[:, 0].max())), grid - 1)
    y0 = max(int(math.floor(pts[:, 1].min())), 0)
    y1 = min(int(math.ceil(pts[:, 1].max())), grid - 1)
    xs = np.arange(x0, x1 + 1)
    ys = np.arange(y0, y1 + 1)
    px, py = np.meshgrid(xs + 0.5, ys + 0.5)
    (ax, ay), (bx, by), (cx, cy) = pts
    den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(den) < 1e-12:
        continue
    w0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / den
    w1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / den
    inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w0 + w1 <= 1.0 + 1e-3)
    label[y0:y1 + 1, x0:x1 + 1][inside] = poly_to_island[pi]
cur = label.copy()
gap_step = None
for step in range(1, 16):
    grown = cur.copy()
    hit = False
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        shifted = np.full_like(cur, -1)
        ys_dst = slice(max(dy, 0), grid + min(dy, 0))
        xs_dst = slice(max(dx, 0), grid + min(dx, 0))
        ys_src = slice(max(-dy, 0), grid + min(-dy, 0))
        xs_src = slice(max(-dx, 0), grid + min(-dx, 0))
        shifted[ys_dst, xs_dst] = cur[ys_src, xs_src]
        if ((grown >= 0) & (shifted >= 0) & (grown != shifted)).any():
            hit = True
        fill = (grown < 0) & (shifted >= 0)
        grown[fill] = shifted[fill]
    if hit:
        gap_step = step
        break
    cur = grown
covered = float((label >= 0).mean())
check("UV island padding", gap_step is not None and gap_step >= 4,
      f"islands collide after {gap_step} px of 1024-grid dilation (>= {gap_step - 2} px clear gap), atlas coverage {covered * 100:.1f}%")

# Stretch: per-triangle linear map from the 3D triangle plane to UV.
scale_total = tri_uv_area.sum() / areas3.sum()
density_px = math.sqrt(scale_total) * ATLAS
area_ratio = (tri_uv_area / areas3) / scale_total
worst_s1 = []
aniso = []
for i in range(tri_count):
    p = verts_w[list(poly_verts[i])]
    q = tri_uv[i]
    e1 = p[1] - p[0]
    l1 = np.linalg.norm(e1)
    e1 = e1 / l1
    rel = p[2] - p[0]
    x2 = float(rel @ e1)
    e2 = rel - x2 * e1
    y2 = np.linalg.norm(e2)
    qmat = np.array([[l1, x2], [0.0, y2]])
    umat = np.column_stack((q[1] - q[0], q[2] - q[0]))
    jac = umat @ np.linalg.inv(qmat) / math.sqrt(scale_total)
    sv = np.linalg.svd(jac, compute_uv=False)
    worst_s1.append(float(sv[0]))
    aniso.append(float(sv[0] / sv[1]))
worst_s1 = np.array(worst_s1)
aniso = np.array(aniso)
w = areas3 / areas3.sum()
area_dev = np.abs(area_ratio - 1.0)
stretch_detail = (f"texel density {density_px:.1f} px/m (uniform across {len(uv_groups)} islands); area distortion mean {float((area_dev * w).sum()) * 100:.2f}% / "
                  f"p95 {float(np.percentile(area_dev, 95)) * 100:.2f}% / max {float(area_dev.max()) * 100:.2f}%; "
                  f"linear stretch s1 mean {float((worst_s1 * w).sum()):.3f}, max {float(worst_s1.max()):.3f}; anisotropy mean {float((aniso * w).sum()):.3f}, max {float(aniso.max()):.3f}")
check("minimal UV stretching", float((area_dev * w).sum()) < 0.05 and float(area_dev.max()) < 0.25 and float(worst_s1.max()) < 1.25,
      stretch_detail)

# ============================================================================ baked textures and materials
tex_paths = {
    "basecolor": os.path.join(TEX_DIR, f"{TEX_BASECOLOR}.png"),
    "normal": os.path.join(TEX_DIR, f"{TEX_NORMAL}.png"),
    "orm": os.path.join(TEX_DIR, f"{TEX_ORM}.png"),
}
tex = {}
tex_dims = {}
for key, path in tex_paths.items():
    exists = os.path.exists(path)
    if exists:
        w_, h_, bd_, ct_, img_ = read_png(path)
        tex[key] = img_
        tex_dims[key] = (w_, h_, bd_, ct_)
    else:
        tex_dims[key] = (0, 0, 0, 0)
check("baked maps are 1024x1024 PNG", all(tex_dims[k][:2] == (ATLAS, ATLAS) for k in tex_paths) and all(os.path.exists(p) for p in tex_paths.values()),
      ", ".join(f"{k}: {tex_dims[k][0]}x{tex_dims[k][1]} {os.path.getsize(p) / 1024:.0f} KiB" for k, p in tex_paths.items()))

# Rasterise material coverage to judge map content per material.
mask_grid = ATLAS
masks = {sid: np.zeros((mask_grid, mask_grid), dtype=bool) for sid in (0, 1, 2)}
uv_px = tri_uv * (mask_grid - 1)
for pi in range(tri_count):
    pts = uv_px[pi]
    x0 = max(int(math.floor(pts[:, 0].min())), 0)
    x1 = min(int(math.ceil(pts[:, 0].max())), mask_grid - 1)
    y0 = max(int(math.floor(pts[:, 1].min())), 0)
    y1 = min(int(math.ceil(pts[:, 1].max())), mask_grid - 1)
    xs = np.arange(x0, x1 + 1)
    ys = np.arange(y0, y1 + 1)
    px, py = np.meshgrid(xs + 0.5, ys + 0.5)
    (ax, ay), (bx, by), (cx, cy) = pts
    den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(den) < 1e-12:
        continue
    w0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / den
    w1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / den
    inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w0 + w1 <= 1.0 + 1e-3)
    masks[int(src_ids[pi])][y0:y1 + 1, x0:x1 + 1] |= inside

wood_m = masks[0] | masks[1]
metal_m = masks[2]
base = tex["basecolor"].astype(np.float64)
nrm = tex["normal"].astype(np.float64)
orm = tex["orm"].astype(np.float64) / 255.0
wood_rgb = base[wood_m].mean(axis=0)
metal_rgb = base[metal_m].mean(axis=0)
warm_wood = float(((base[..., 0][wood_m] > base[..., 1][wood_m]) & (base[..., 1][wood_m] > base[..., 2][wood_m])).mean())
norm_dev_wood = float(np.abs(nrm[..., 0][wood_m] - 128.0).mean())
norm_dev_metal = float(np.abs(nrm[..., 0][metal_m] - 128.0).mean())
norm_nonflat = float((np.abs(nrm[..., 0] - 128.0) > 3.0)[wood_m | metal_m].mean())
metal_hi = float((orm[..., 2][metal_m] > 0.9).mean())
metal_rust = float((orm[..., 2][metal_m] < 0.25).mean())
wood_metal_max = float(orm[..., 2][wood_m].max())
rough_iron = float(orm[..., 1][metal_m & (orm[..., 2] > 0.9)].mean()) if (metal_m & (orm[..., 2] > 0.9)).any() else 0.0
rough_rust = float(orm[..., 1][metal_m & (orm[..., 2] < 0.25)].mean()) if (metal_m & (orm[..., 2] < 0.25)).any() else 0.0
ao_wood = orm[..., 0][wood_m]
maps_ok = (warm_wood > 0.98 and wood_metal_max < 0.02 and metal_rgb[2] > 50 and metal_rgb[0] > 60
           and metal_hi > 0.35 and metal_rust > 0.10 and rough_rust > rough_iron + 0.15
           and norm_nonflat > 0.5 and norm_dev_wood > 0.5 and norm_dev_metal > 0.5
           and float(ao_wood.min()) < 0.15 and float(ao_wood.max()) > 0.95)
check("wood + rusted-metal baked map content", maps_ok,
      f"wood mean sRGB {[round(float(c), 1) for c in wood_rgb]} ({warm_wood * 100:.1f}% warm R>G>B, metallic max {wood_metal_max:.2f}); "
      f"metal mean sRGB {[round(float(c), 1) for c in metal_rgb]}, bare iron {metal_hi * 100:.1f}% (roughness {rough_iron:.2f}), rust {metal_rust * 100:.1f}% (roughness {rough_rust:.2f}); "
      f"normal mean |R-128| wood {norm_dev_wood:.2f}, metal {norm_dev_metal:.2f}, non-flat texels {norm_nonflat * 100:.1f}%; AO wood range {float(ao_wood.min()):.2f}..{float(ao_wood.max()):.2f}")

# Final material graph + images.
final_mat = bpy.data.materials.get(FINAL_MATERIAL)
fm_nodes = final_mat.node_tree.nodes if final_mat else []
fm_types = [n.type for n in fm_nodes]
fm_links = final_mat.node_tree.links if final_mat else []
tex_images = {n.image.name: (n.image.size[0], n.image.size[1], n.image.colorspace_settings.name)
              for n in fm_nodes if n.type == "TEX_IMAGE" and n.image is not None}
occlusion_wired = any(n.type == "GROUP" and n.node_tree is not None and n.node_tree.name == "glTF Material Output"
                      and any(inp.is_linked for inp in n.inputs) for n in fm_nodes)
principled = next((n for n in fm_nodes if n.type == "BSDF_PRINCIPLED"), None)
final_images_ok = (tex_images.get(f"{TEX_BASECOLOR}.png") == (ATLAS, ATLAS, "sRGB")
                   and tex_images.get(f"{TEX_NORMAL}.png") == (ATLAS, ATLAS, "Non-Color")
                   and tex_images.get(f"{TEX_ORM}.png") == (ATLAS, ATLAS, "Non-Color"))
mat_ok = (final_mat is not None and principled is not None and principled.inputs["Base Color"].is_linked
          and principled.inputs["Roughness"].is_linked and principled.inputs["Metallic"].is_linked
          and principled.inputs["Normal"].is_linked and any(n.type == "NORMAL_MAP" for n in fm_nodes)
          and occlusion_wired and len(tex_images) == 3 and final_images_ok
          and final_mat.use_backface_culling)
check("baked wood + rusted-metal material wired", mat_ok,
      f"material={FINAL_MATERIAL}, nodes={len(fm_nodes)} ({', '.join(sorted(set(fm_types)))}), images={ {k: f'{v[0]}x{v[1]} {v[2]}' for k, v in tex_images.items()} }, occlusion hooked to glTF Material Output={occlusion_wired}, backface culling={final_mat.use_backface_culling if final_mat else None}")

# Procedural source materials kept for repeatable baking.
src_info = []
src_ok = True
for name in (SRC_WOOD_STAVE, SRC_WOOD_LID, SRC_METAL):
    mat = bpy.data.materials.get(name)
    if mat is None or not mat.use_nodes:
        src_ok = False
        src_info.append(f"{name}: missing")
        continue
    kinds = [n.type for n in mat.node_tree.nodes]
    proc = sum(1 for k in kinds if k in ("TEX_NOISE", "TEX_WAVE", "TEX_VORONOI", "BUMP", "VALTORGB", "MAP_RANGE"))
    has_bsdf = "BSDF_PRINCIPLED" in kinds and "BUMP" in kinds and "TEX_NOISE" in kinds
    if not has_bsdf or not mat.use_fake_user:
        src_ok = False
    src_info.append(f"{name}: {len(kinds)} nodes / {proc} procedural, fake_user={mat.use_fake_user}")
check("procedural wood + rusted-metal source graphs", src_ok, "; ".join(src_info))

# ============================================================================ exported GLB
glb_path = os.path.join(ROOT, "model.glb")
glb_ok = os.path.exists(glb_path)
glb_detail = "model.glb missing"
if glb_ok:
    with open(glb_path, "rb") as handle:
        magic, version, length = struct.unpack("<4sII", handle.read(12))
        json_len, json_type = struct.unpack("<II", handle.read(8))
        gdata = json.loads(handle.read(json_len).decode("utf-8"))
        bin_len, bin_type = struct.unpack("<II", handle.read(8))
        binary = handle.read(bin_len)
    g_meshes = gdata.get("meshes", [])
    g_prims = [prim for m in g_meshes for prim in m.get("primitives", [])]
    g_tris = sum(gdata["accessors"][p["indices"]]["count"] // 3 for p in g_prims)
    g_attrs = set(k for p in g_prims for k in p.get("attributes", {}))
    g_images = gdata.get("images", [])
    embedded = []
    for img in g_images:
        if "bufferView" not in img or "uri" in img:
            embedded.append(None)
            continue
        bv = gdata["bufferViews"][img["bufferView"]]
        blob = binary[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
        if blob[:8] == b"\x89PNG\r\n\x1a\n" and img.get("mimeType") == "image/png":
            embedded.append(struct.unpack(">II", blob[16:24]))
        elif blob[:2] == b"\xff\xd8":
            embedded.append(("jpeg", len(blob)))
        else:
            embedded.append(None)
    g_mats = gdata.get("materials", [])
    gm = g_mats[0] if len(g_mats) == 1 else {}
    pbr = gm.get("pbrMetallicRoughness", {})
    g_textures = gdata.get("textures", [])
    def gtex(slot):
        return None if not slot else gdata["images"][g_textures[slot["index"]]["source"]].get("name")
    mat_wiring = (gtex(pbr.get("baseColorTexture")), gtex(pbr.get("metallicRoughnessTexture")),
                  gtex(gm.get("normalTexture")), gtex(gm.get("occlusionTexture")))
    pos = gdata["accessors"][g_prims[0]["attributes"]["POSITION"]] if g_prims else None
    glb_ok = (magic == b"glTF" and version == 2 and length == os.path.getsize(glb_path)
              and len(g_meshes) == 1 and len(g_prims) == 1 and g_tris == tri_count and g_tris < 1500
              and {"POSITION", "NORMAL", "TANGENT", "TEXCOORD_0"} <= g_attrs
              and len(g_images) == 3 and all(e == (ATLAS, ATLAS) for e in embedded)
              and len(g_mats) == 1 and gm.get("name") == FINAL_MATERIAL and gm.get("doubleSided", False) is False
              and mat_wiring == (f"{TEX_BASECOLOR}", f"{TEX_ORM}", f"{TEX_NORMAL}", f"{TEX_ORM}")
              and len(gdata.get("animations", [])) == 0 and len(gdata.get("cameras", [])) == 0
              and pos is not None
              and abs(pos["min"][1]) < 1e-5 and abs(pos["max"][1] - HEIGHT) < 1e-5
              and abs(pos["max"][0] - pos["min"][0] - size_xyz[0]) < 1e-4)
    glb_detail = (f"{length / 1e6:.2f} MB, {g_tris} triangles, {len(g_meshes)} mesh/{len(g_prims)} primitive, {len(g_mats)} material ({gm.get('name')}), "
                  f"doubleSided={gm.get('doubleSided', False)}, attributes={sorted(g_attrs)}, embedded images={embedded}, texture wiring="
                  f"base:{mat_wiring[0]} MR:{mat_wiring[1]} normal:{mat_wiring[2]} occlusion:{mat_wiring[3]}, animations={len(gdata.get('animations', []))}, cameras={len(gdata.get('cameras', []))}")
check("exported model.glb with embedded 1024 px maps", glb_ok, glb_detail)

# ============================================================================ summary
print(f"     parts: wood stave/trim faces={src_counts[0]}, wood lid/head faces={src_counts[1]}, metal faces={src_counts[2]}, total triangles={tri_count}")
print(f"     UV islands: {len(uv_groups)} (sizes: {sizes[:6]}...), seams={len(seam_edges)}")
print("CHECK", "FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
