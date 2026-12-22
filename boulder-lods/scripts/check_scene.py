"""Read-only audit of the Boulder LOD project.

Run: Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene, never edits or saves it, and measures every requested
figure independently from the build script's constants:

  * Boulder_LOD0..3: existence, identity transforms, shared origin, raw and
    depsgraph-evaluated triangle counts, triangle targets, AABB dimensions and
    signed deviations per axis against Boulder_LOD0
  * closed-manifold topology of every LOD: edge/face incidence, non-manifold
    and boundary/wire/multi-face edges, inverted edges, non-manifold and loose
    vertices/edges, components, degenerate faces, signed volume, mesh.validate
  * LOD2 UVs: exact integer fixed-point rasterisation with the top-left rule at
    2048, 2x2 and 4x4 sub-texel sample grids (overlap count), island padding
    by 4-neighbour BFS on island labels, island count, UV bounds, zero-area
    triangles, texel density and area distortion
  * normal map: image datablock, packed file, saved PNG header, decoded pixel
    statistics, coverage-aware miss / invalid-normal analysis, and the bake
    material wiring on Boulder_LOD2
  * model.json, renders, thumbnail, README consistency tokens, the baked web
    masters and model.glb read back from disk (nodes, meshes, triangles,
    materials, embedded JPEG dimensions and bytes, bounds, budget)

Writes assets/audit.json and exits non-zero if any check fails.
"""
import json
import math
import os
import re
import struct
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, SCRIPTS_DIR)
import boulder_common as C  # noqa: E402

AUDIT_PATH = os.path.join(C.ASSETS_DIR, "audit.json")
checks = []
failures = []
T0 = time.time()


def check(label, condition, detail):
    ok = bool(condition)
    print(f"{'PASS' if ok else 'FAIL'} {label}: {detail}")
    checks.append({"label": label, "pass": ok, "detail": detail})
    if not ok:
        failures.append(label)
    return ok


def rnd(x, nd=6):
    value = round(float(x), nd)
    return 0.0 if value == 0.0 else value


def rnd_list(values, nd=6):
    return [rnd(v, nd) for v in values]


# ============================================================================ file helpers
def png_info(path):
    with open(path, "rb") as fh:
        head = fh.read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a PNG")
    w, h = struct.unpack(">II", head[16:24])
    return {"width": w, "height": h, "bit_depth": head[24], "color_type": head[25], "bytes": os.path.getsize(path)}


def webp_info(path):
    with open(path, "rb") as fh:
        data = fh.read(40)
    size = os.path.getsize(path)
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError(f"{path} is not a WebP")
    kind = data[12:16]
    if kind == b"VP8X":
        w = 1 + int.from_bytes(data[24:27], "little")
        h = 1 + int.from_bytes(data[27:30], "little")
    elif kind == b"VP8 ":
        w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
    elif kind == b"VP8L":
        bits = struct.unpack("<I", data[21:25])[0]
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
    else:
        raise ValueError(f"unknown WebP chunk {kind!r}")
    return {"width": w, "height": h, "bytes": size, "chunk": kind.decode("ascii")}


def jpeg_info_bytes(raw):
    if raw[:2] != b"\xff\xd8":
        return None
    i = 2
    while i < len(raw) - 9:
        if raw[i] != 0xFF:
            i += 1
            continue
        marker = raw[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", raw[i + 5:i + 9])
            return w, h
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        if i + 4 > len(raw):
            break
        i += 2 + struct.unpack(">H", raw[i + 2:i + 4])[0]
    return None


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


# ============================================================================ mesh helpers
def mesh_co(mesh):
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def topology_audit(mesh):
    """Independent bmesh incidence audit of one raw mesh datablock."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    nonmanifold_edges = boundary_edges = wire_edges = multi_face_edges = inconsistent_edges = 0
    zero_length_edges = 0
    for edge in bm.edges:
        count = len(edge.link_faces)
        if count != 2:
            nonmanifold_edges += 1
            if count == 0:
                wire_edges += 1
            elif count == 1:
                boundary_edges += 1
            else:
                multi_face_edges += 1
        elif not edge.is_contiguous:
            inconsistent_edges += 1
        if edge.calc_length() < 1e-9:
            zero_length_edges += 1
    nonmanifold_verts = sum(1 for v in bm.verts if not v.is_manifold)
    loose_verts = sum(1 for v in bm.verts if not v.link_edges)
    loose_edges = sum(1 for e in bm.edges if not e.link_faces)
    degenerate_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-12)
    non_triangle_faces = sum(1 for f in bm.faces if len(f.verts) != 3)
    seen = bytearray(len(bm.verts))
    components = 0
    comp_sizes = []
    for start in bm.verts:
        if seen[start.index]:
            continue
        components += 1
        stack = [start]
        seen[start.index] = 1
        n = 0
        while stack:
            v = stack.pop()
            n += 1
            for e in v.link_edges:
                other = e.other_vert(v)
                if not seen[other.index]:
                    seen[other.index] = 1
                    stack.append(other)
        comp_sizes.append(n)
    out = {
        "vertices": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces),
        "triangles": sum(len(f.verts) - 2 for f in bm.faces), "non_triangle_faces": non_triangle_faces,
        "components": components, "component_vertex_sizes": sorted(comp_sizes, reverse=True),
        "non_manifold_edges": nonmanifold_edges, "boundary_edges": boundary_edges, "wire_edges": wire_edges,
        "multi_face_edges": multi_face_edges, "inconsistent_orientation_edges": inconsistent_edges,
        "non_manifold_vertices": nonmanifold_verts, "loose_vertices": loose_verts, "loose_edges": loose_edges,
        "degenerate_faces": degenerate_faces, "zero_length_edges": zero_length_edges,
        "euler_characteristic": len(bm.verts) - len(bm.edges) + len(bm.faces),
        "genus": (2 - (len(bm.verts) - len(bm.edges) + len(bm.faces))) // 2,
        "signed_volume_m3": float(bm.calc_volume(signed=True)),
    }
    bm.free()
    return out


def validate_is_clean(mesh):
    copy = mesh.copy()
    try:
        changed = copy.validate(verbose=False, clean_customdata=False)
        return not changed
    finally:
        bpy.data.meshes.remove(copy)


# ============================================================================ exact UV rasteriser
SUB = 1 << 12  # fixed-point sub-pixel units per texel


def uv_triangles(mesh):
    mesh.calc_loop_triangles()
    nt = len(mesh.loop_triangles)
    loops = np.empty(nt * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("loops", loops)
    loops = loops.reshape(-1, 3)
    layer = mesh.uv_layers.active
    uv_all = np.empty(len(layer.data) * 2, dtype=np.float32)
    layer.data.foreach_get("uv", uv_all)
    uv_all = uv_all.reshape(-1, 2).astype(np.float64)
    lv = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", lv)
    return uv_all[loops], loops, lv[loops]


def uv_islands(mesh, loops, loop_verts):
    """Union triangles across edges whose UVs agree on both endpoints (seam-bounded islands)."""
    nt = len(loops)
    parent = list(range(nt))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    layer = mesh.uv_layers.active
    uv_all = np.empty(len(layer.data) * 2, dtype=np.float32)
    layer.data.foreach_get("uv", uv_all)
    uv_all = uv_all.reshape(-1, 2).astype(np.float64)
    edge_map = {}
    for ti in range(nt):
        l3 = loops[ti]
        v3 = loop_verts[ti]
        u3 = uv_all[l3]
        for k in range(3):
            a, b = int(v3[k]), int(v3[(k + 1) % 3])
            ua = (round(float(u3[k, 0]), 6), round(float(u3[k, 1]), 6))
            ub = (round(float(u3[(k + 1) % 3, 0]), 6), round(float(u3[(k + 1) % 3, 1]), 6))
            if a < b:
                key = (a, b, ua, ub)
            elif b < a:
                key = (b, a, ub, ua)
            else:
                continue
            prev = edge_map.get(key)
            if prev is None:
                edge_map[key] = ti
            else:
                ra, rb = find(prev), find(ti)
                if ra != rb:
                    parent[rb] = ra
    roots = {}
    ids = np.empty(nt, dtype=np.int32)
    for ti in range(nt):
        r = find(ti)
        ids[ti] = roots.setdefault(r, len(roots))
    return ids, len(roots)


def rasterize_uv(uv_tris, size, subsamples=1):
    """Integer top-left-rule rasterisation of UV triangles at texel centres or sub-sample grids.

    Returns (covered mask, overlap mask, owner map). Each sub-sample grid is
    rasterised independently, so two triangles claiming the same sample point
    set `overlap` without false positives from different samples inside one triangle.
    """
    cover = np.zeros((size, size), dtype=bool)
    overlap = np.zeros((size, size), dtype=bool)
    owner = np.zeros((size, size), dtype=np.int32)
    claims = np.zeros((size, size), dtype=bool)
    offs = [int(round((k + 0.5) * SUB / subsamples)) for k in range(subsamples)]
    tris = np.rint(np.asarray(uv_tris, dtype=np.float64) * size * SUB).astype(np.int64)
    for oy in offs:
        for ox in offs:
            claims[:] = False
            for ti in range(len(tris)):
                t = tris[ti].copy()
                area2 = (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[2, 0] - t[0, 0]) * (t[1, 1] - t[0, 1])
                if area2 == 0:
                    continue
                if area2 < 0:
                    t[[1, 2]] = t[[2, 1]]
                edges = []
                for a, b in ((0, 1), (1, 2), (2, 0)):
                    dx = int(t[b, 0] - t[a, 0])
                    dy = int(t[b, 1] - t[a, 1])
                    edges.append((dx, dy, int(t[a, 0]), int(t[a, 1]), dy > 0 or (dy == 0 and dx < 0)))
                minx, maxx = int(t[:, 0].min()), int(t[:, 0].max())
                miny, maxy = int(t[:, 1].min()), int(t[:, 1].max())
                cys, cye = max(math.ceil((miny - oy) / SUB), 0), min(math.floor((maxy - oy) / SUB), size - 1)
                if cye < cys:
                    continue
                cxs, cxe = max(math.ceil((minx - ox) / SUB), 0), min(math.floor((maxx - ox) / SUB), size - 1)
                if cxe < cxs:
                    continue
                xs = np.arange(cxs, cxe + 1, dtype=np.int64) * SUB + ox
                ys = np.arange(cys, cye + 1, dtype=np.int64) * SUB + oy
                gx, gy = np.meshgrid(xs, ys)
                inside = np.ones(gx.shape, dtype=bool)
                for dx, dy, xa, ya, top_left in edges:
                    e = dx * (gy - ya) - dy * (gx - xa)
                    inside &= (e > 0) | ((e == 0) & top_left)
                if inside.any():
                    sl = (slice(cys, cye + 1), slice(cxs, cxe + 1))
                    cl = claims[sl]
                    double = inside & cl
                    if double.any():
                        overlap[sl] |= double
                    own = owner[sl]
                    own[inside & ~cl] = ti + 1
                    cl |= inside
                    cover[sl] |= inside
    return cover, overlap, owner


def island_margin_texels(owner, tri_island, max_gap=64):
    """Smallest number of empty texels separating two different UV islands (4-neighbour steps)."""
    lab = np.zeros(owner.shape, dtype=np.int32)
    nz = owner > 0
    lab[nz] = tri_island[owner[nz] - 1] + 1

    def neighbour_lo_hi(arr):
        hi = np.zeros_like(arr)
        lo = np.full(arr.shape, np.iinfo(np.int32).max, dtype=np.int32)
        for sl_dst, sl_src in (((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
                               ((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
                               ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                               ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
            nb = arr[sl_src]
            hi[sl_dst] = np.maximum(hi[sl_dst], nb)
            lo[sl_dst] = np.minimum(lo[sl_dst], np.where(nb > 0, nb, np.iinfo(np.int32).max))
        return lo, hi

    def adjacent_conflict(arr):
        for sl_a, sl_b in (((slice(1, None), slice(None)), (slice(None, -1), slice(None))),
                           ((slice(None), slice(1, None)), (slice(None), slice(None, -1)))):
            a, b = arr[sl_a], arr[sl_b]
            if ((a > 0) & (b > 0) & (a != b)).any():
                return True
        return False

    if adjacent_conflict(lab):
        return 0
    for step in range(1, max_gap // 2 + 1):
        lo, hi = neighbour_lo_hi(lab)
        empty = lab == 0
        if (empty & (hi > 0) & (lo < hi)).any():
            return 2 * step - 1
        fill = empty & (hi > 0)
        if not fill.any():
            return None
        lab[fill] = hi[fill]
        if adjacent_conflict(lab):
            return 2 * step
    return None


# ============================================================================ image helpers
def image_array(img, channels=3):
    buf = np.empty(img.size[0] * img.size[1] * img.channels, dtype=np.float32)
    img.pixels.foreach_get(buf)
    return buf.reshape(img.size[1], img.size[0], img.channels)[:, :, :channels].astype(np.float64)


# ============================================================================ 1. scene + objects
scene = bpy.context.scene
print(f"scene: {scene.name} | file: {bpy.data.filepath}")
boulder_coll = bpy.data.collections.get(C.COLL_BOULDER)
studio_coll = bpy.data.collections.get(C.COLL_STUDIO)
check("scene.collection Boulder exists", boulder_coll is not None, f"objects: {sorted(o.name for o in boulder_coll.all_objects) if boulder_coll else None}")
check("scene.collection Studio exists", studio_coll is not None, f"{len(studio_coll.all_objects) if studio_coll else 0} studio objects")
boulder_names = sorted(o.name for o in boulder_coll.all_objects) if boulder_coll else []
check("Boulder collection holds exactly Boulder_LOD0..3", boulder_names == sorted(C.LOD_NAMES), str(boulder_names))

lods = {}
results = {}
lod0_dims = None
origin_errors = []
raw_report = load_json(C.REPORT_PATH) if os.path.exists(C.REPORT_PATH) else None

for index, name in enumerate(C.LOD_NAMES):
    entry = {"index": index, "name": name}
    obj = bpy.data.objects.get(name)
    ok_obj = check(f"{name}.exists", obj is not None and obj.type == "MESH", f"type={getattr(obj, 'type', None)}")
    if not ok_obj:
        results[name] = entry
        continue
    mesh = obj.data
    lods[index] = obj
    entry["mesh"] = mesh.name
    # ---- transform / origin
    loc = tuple(round(float(v), 9) for v in obj.location)
    rot = tuple(round(float(v), 9) for v in obj.rotation_euler)
    scl = tuple(round(float(v), 9) for v in obj.scale)
    ident = np.allclose(np.array(obj.matrix_world), np.eye(4), atol=1e-9)
    entry["transform"] = {"location": loc, "rotation_euler": rot, "scale": scl, "matrix_world_identity": bool(ident), "parent": obj.parent.name if obj.parent else None,
                          "modifiers": [m.name for m in obj.modifiers], "hide_render": bool(obj.hide_render), "display_type": obj.display_type}
    origin_errors.append(max(abs(v) for v in loc) + max(abs(v) for v in rot) + max(abs(v - 1.0) for v in scl))
    check(f"{name}.identity_transform", ident and loc == (0.0, 0.0, 0.0) and rot == (0.0, 0.0, 0.0) and scl == (1.0, 1.0, 1.0) and obj.parent is None and len(obj.modifiers) == 0,
          f"location={loc}, rotation={rot}, scale={scl}, parent={obj.parent}, modifiers={[m.name for m in obj.modifiers]}, matrix_world identity={bool(ident)}")
    # ---- triangles raw + evaluated
    mesh.calc_loop_triangles()
    raw_tris = len(mesh.loop_triangles)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    eval_mesh = evaluated.to_mesh()
    eval_mesh.calc_loop_triangles()
    eval_tris = len(eval_mesh.loop_triangles)
    eval_verts = len(eval_mesh.vertices)
    evaluated.to_mesh_clear()
    entry["triangles"] = {"raw": raw_tris, "evaluated": eval_tris, "vertices": len(mesh.vertices), "evaluated_vertices": eval_verts, "edges": len(mesh.edges), "polygons": len(mesh.polygons),
                          "all_triangles": len(mesh.polygons) == raw_tris}
    check(f"{name}.raw_equals_evaluated_triangles", raw_tris == eval_tris and len(mesh.vertices) == eval_verts, f"raw {raw_tris} tris / {len(mesh.vertices)} verts, evaluated {eval_tris} tris / {eval_verts} verts")
    if index == 0:
        check("Boulder_LOD0.high_poly_at_least_500000", raw_tris >= C.HIGH_POLY_MIN_TRIANGLES, f"{raw_tris:,} triangles >= 500,000 ({raw_tris - C.HIGH_POLY_MIN_TRIANGLES:+,})")
        check("Boulder_LOD0.all_faces_triangles", len(mesh.polygons) == raw_tris, f"{len(mesh.polygons):,} polygons == {raw_tris:,} triangles")
    else:
        target = C.LOD_TARGETS[index]
        dev = (raw_tris - target) / target
        entry["triangle_target"] = {"target": target, "triangles": raw_tris, "delta": raw_tris - target, "deviation_percent": 100.0 * dev, "tolerance_percent": 100.0 * C.LOD_TOLERANCE}
        check(f"{name}.triangles_within_5pct_of_target", abs(dev) <= C.LOD_TOLERANCE and eval_tris == raw_tris,
              f"{raw_tris:,} triangles vs target {target:,} ({raw_tris - target:+,}, {100.0 * dev:+.4f} %, allowed ±{100.0 * C.LOD_TOLERANCE:.0f} %)")
        check(f"{name}.all_faces_triangles", len(mesh.polygons) == raw_tris, f"{len(mesh.polygons):,} polygons == {raw_tris:,} triangles")
    # ---- bounds
    co = mesh_co(mesh)
    mins, maxs = co.min(axis=0), co.max(axis=0)
    dims = maxs - mins
    centre = 0.5 * (mins + maxs)
    entry["bounds"] = {"min_m": rnd_list(mins), "max_m": rnd_list(maxs), "size_m": rnd_list(dims), "centre_m": rnd_list(centre)}
    if index == 0:
        lod0_dims = dims.copy()
        target = np.asarray(C.TARGET_SIZE)
        delta = dims - target
        entry["size_vs_nominal"] = {"nominal_m": list(C.TARGET_SIZE), "delta_m": rnd_list(delta), "delta_percent": rnd_list(100.0 * delta / target)}
        check("Boulder_LOD0.size_is_2.000x1.500x1.200m", np.allclose(dims, target, atol=1e-5),
              f"{dims[0]:.6f} x {dims[1]:.6f} x {dims[2]:.6f} m (delta {rnd_list(delta, 6)} m)")
        check("Boulder_LOD0.origin_is_aabb_centre", np.allclose(centre, 0.0, atol=1e-5) and np.allclose(mins, -target / 2.0, atol=1e-5) and np.allclose(maxs, target / 2.0, atol=1e-5),
              f"bounds [{rnd_list(mins, 4)}] .. [{rnd_list(maxs, 4)}] m, centre {rnd_list(centre, 6)}")
    else:
        signed = dims - lod0_dims
        pct = 100.0 * signed / lod0_dims
        entry["size_vs_lod0"] = {"signed_delta_m": rnd_list(signed, 5), "signed_delta_percent": rnd_list(pct, 4), "abs_percent": rnd_list(np.abs(pct), 4)}
        check(f"{name}.bbox_within_2pct_of_lod0", bool(np.all(np.abs(pct) <= 100.0 * C.BBOX_FIT_TOLERANCE)),
              f"dims {dims[0]:.4f} x {dims[1]:.4f} x {dims[2]:.4f} m; delta X {signed[0] * 1000:+.2f} mm ({pct[0]:+.3f} %), Y {signed[1] * 1000:+.2f} mm ({pct[1]:+.3f} %), Z {signed[2] * 1000:+.2f} mm ({pct[2]:+.3f} %)")
    # ---- topology
    topo = topology_audit(mesh)
    topo["validate_clean"] = validate_is_clean(mesh)
    entry["topology"] = topo
    pfx = f"{name}.topology"
    check(f"{pfx}.single_component", topo["components"] == 1, f"{topo['components']} connected component(s), vertex sizes {topo['component_vertex_sizes'][:4]}")
    check(f"{pfx}.zero_non_manifold_edges", topo["non_manifold_edges"] == 0, f"{topo['non_manifold_edges']} of {topo['edges']:,} edges have link_faces != 2 (boundary {topo['boundary_edges']}, wire {topo['wire_edges']}, >2 faces {topo['multi_face_edges']})")
    check(f"{pfx}.zero_boundary_edges", topo["boundary_edges"] == 0, f"{topo['boundary_edges']} boundary edges")
    check(f"{pfx}.zero_wire_and_multi_face_edges", topo["wire_edges"] == 0 and topo["multi_face_edges"] == 0, f"wire {topo['wire_edges']}, multi-face {topo['multi_face_edges']}")
    check(f"{pfx}.consistent_edge_orientation", topo["inconsistent_orientation_edges"] == 0, f"{topo['inconsistent_orientation_edges']} edges whose two faces traverse them in the same direction")
    check(f"{pfx}.zero_non_manifold_vertices", topo["non_manifold_vertices"] == 0, f"{topo['non_manifold_vertices']} non-manifold vertices")
    check(f"{pfx}.zero_loose_vertices_and_edges", topo["loose_vertices"] == 0 and topo["loose_edges"] == 0, f"loose vertices {topo['loose_vertices']}, loose edges {topo['loose_edges']}")
    check(f"{pfx}.zero_degenerate_faces_and_edges", topo["degenerate_faces"] == 0 and topo["zero_length_edges"] == 0, f"zero-area faces {topo['degenerate_faces']}, zero-length edges {topo['zero_length_edges']}")
    check(f"{pfx}.outward_normals_positive_volume", topo["signed_volume_m3"] > 0, f"signed volume {topo['signed_volume_m3']:.6f} m3, Euler V-E+F = {topo['euler_characteristic']} (genus {topo['genus']})")
    check(f"{pfx}.mesh_validate_clean", topo["validate_clean"], f"mesh.validate() on a copy changed nothing: {topo['validate_clean']}")
    results[name] = entry

check("all_lods.share_identical_origin", len(origin_errors) == 4 and max(origin_errors) == 0.0, f"max transform deviation from identity across the four LODs: {max(origin_errors) if origin_errors else 'n/a'}")

# default render visibility of the saved scene
if len(lods) == 4:
    vis = {name: {"hide_render": bool(lods[i].hide_render), "hide_viewport": bool(lods[i].hide_viewport), "display_type": lods[i].display_type} for i, name in enumerate(C.LOD_NAMES)}
    check("saved_scene.default_render_visibility", (not vis[C.LOD_NAMES[0]]["hide_render"]) and all(vis[n]["hide_render"] for n in C.LOD_NAMES[1:3 + 1]),
          f"{vis} (LOD0 renders by default; LOD1-3 are render-muted in the saved scene and toggled in memory by render_views.py / export_glb.py)")

# ============================================================================ 2. LOD2 UV audit
uv_report = {}
lod2 = lods.get(C.LOD2_INDEX)
if lod2 is not None:
    mesh2 = lod2.data
    has_uv = len(mesh2.uv_layers) == 1 and mesh2.uv_layers[0].name == C.LOD_UV_NAME
    check("Boulder_LOD2.single_uv_layer", has_uv, f"UV layers: {[l.name for l in mesh2.uv_layers]}")
    uv_tris, loops, loop_verts = uv_triangles(mesh2)
    uv_min, uv_max = uv_tris.reshape(-1, 2).min(axis=0), uv_tris.reshape(-1, 2).max(axis=0)
    island_ids, island_count = uv_islands(mesh2, loops, loop_verts)
    tri = uv_tris.astype(np.float64)
    signed_uv_area = 0.5 * ((tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1]) - (tri[:, 2, 0] - tri[:, 0, 0]) * (tri[:, 1, 1] - tri[:, 0, 1]))
    uv_area = np.abs(signed_uv_area)
    co3 = mesh_co(mesh2)
    p3 = co3[loop_verts]
    area3 = 0.5 * np.linalg.norm(np.cross(p3[:, 1] - p3[:, 0], p3[:, 2] - p3[:, 0]), axis=1)
    uv_total, a3_total = float(uv_area.sum()), float(area3.sum())
    area_ratio = (uv_area / uv_total) / (area3 / a3_total)
    texel_density = uv_area * (C.NORMAL_MAP_SIZE ** 2) / area3  # texels per square metre
    density_px_per_m = np.sqrt(texel_density)
    island_areas = np.bincount(island_ids, weights=uv_area, minlength=island_count)
    island_faces = np.bincount(island_ids, minlength=island_count)
    uv_report.update({
        "layer": mesh2.uv_layers[0].name if mesh2.uv_layers else None, "uv_min": rnd_list(uv_min, 6), "uv_max": rnd_list(uv_max, 6),
        "uv_bounds_within_0_1": bool(uv_min.min() >= 0.0 and uv_max.max() <= 1.0),
        "border_clearance_px": rnd(min(uv_min[0], uv_min[1], 1.0 - uv_max[0], 1.0 - uv_max[1]) * C.NORMAL_MAP_SIZE, 2),
    })
    check("LOD2_uv.within_0_1_bounds", uv_report["uv_bounds_within_0_1"], f"UV range [{rnd_list(uv_min, 5)}] .. [{rnd_list(uv_max, 5)}], border clearance {uv_report['border_clearance_px']:.1f} px at 2048")
    zero_uv = int((uv_area < 1e-13).sum())
    flipped = int((signed_uv_area <= 0).sum())
    uv_report.update({"triangles": int(len(uv_tris)), "zero_area_uv_triangles": zero_uv, "non_positive_orientation_uv_triangles": flipped,
                      "uv_area_total": rnd(uv_total, 6), "island_count": int(island_count), "island_face_counts": [int(v) for v in island_faces],
                      "island_uv_areas": rnd_list(island_areas, 6)})
    check("LOD2_uv.no_zero_area_triangles", zero_uv == 0, f"{zero_uv} zero-area UV triangles (minimum UV area {uv_area.min():.3e})")
    check("LOD2_uv.six_islands", island_count == C.LOD2_UV_PATCHES, f"{island_count} islands from {int(island_faces.sum())} triangles, faces per island {sorted(int(v) for v in island_faces)}")
    check("LOD2_uv.island_orientations_consistent", flipped == 0, f"{flipped} triangles with non-positive signed UV area (all islands share one winding)")
    # exact rasterisation
    raster = {}
    for sub, size in ((1, 2048), (2, 2048), (4, 2048)):
        cover, overlap, owner = rasterize_uv(uv_tris, size, sub)
        raster[f"{sub}x{sub}"] = {"size": size, "sample_grid": size * sub, "coverage_fraction": rnd(float(cover.mean()), 6), "covered_texels": int(cover.sum()),
                                  "overlap_texels": int(overlap.sum()), "overlap_area_fraction_of_atlas": rnd(float(overlap.mean()), 8)}
        check(f"LOD2_uv.no_overlap_at_{sub}x{sub}_subtexel_grid", int(overlap.sum()) == 0,
              f"integer top-left rasterisation, {size} texels, {sub}x{sub} samples per texel ({size * sub} grid): {int(overlap.sum())} texels/sample points claimed by two triangles; coverage {100.0 * float(cover.mean()):.2f} %")
        if sub == 1:
            owner_1 = owner
            cover_1 = cover
    margin = island_margin_texels(owner_1, island_ids, max_gap=64)
    uv_report["raster"] = raster
    uv_report["island_margin_texels_4neighbour_bfs"] = margin
    check("LOD2_uv.island_margin_at_least_8px", margin is not None and margin >= 8, f"minimum gap between different islands: {margin} texels at 2048 (4-neighbour BFS on island labels; pack margin {C.LOD2_UV_ISLAND_MARGIN} FRACTION)")
    check("LOD2_uv.border_clearance_at_least_8px", uv_report["border_clearance_px"] >= 8.0, f"closest UV coordinate to the 0..1 border: {uv_report['border_clearance_px']:.2f} px")
    uv_report["distortion"] = {
        "area_distortion_ratio": {"mean": rnd(float(area_ratio.mean()), 4), "median": rnd(float(np.median(area_ratio)), 4), "p05": rnd(float(np.percentile(area_ratio, 5)), 4),
                                  "p95": rnd(float(np.percentile(area_ratio, 95)), 4), "min": rnd(float(area_ratio.min()), 4), "max": rnd(float(area_ratio.max()), 4)},
        "linear_stretch": {"mean": rnd(float(np.sqrt(area_ratio).mean()), 4), "p05": rnd(float(np.sqrt(np.percentile(area_ratio, 5))), 4), "p95": rnd(float(np.sqrt(np.percentile(area_ratio, 95))), 4),
                           "min": rnd(float(np.sqrt(area_ratio.min())), 4), "max": rnd(float(np.sqrt(area_ratio.max())), 4)},
        "texel_density_px_per_m_at_2048": {"mean": rnd(float(density_px_per_m.mean()), 2), "median": rnd(float(np.median(density_px_per_m)), 2),
                                           "p05": rnd(float(np.percentile(density_px_per_m, 5)), 2), "p95": rnd(float(np.percentile(density_px_per_m, 95)), 2),
                                           "min": rnd(float(density_px_per_m.min()), 2), "max": rnd(float(density_px_per_m.max()), 2)},
        "note": "area ratio = (UV area share) / (3D area share); 1.0 is uniform texel density",
    }
    check("LOD2_uv.area_distortion_mean_within_20pct", abs(float(area_ratio.mean()) - 1.0) <= 0.20, f"area distortion ratio mean {float(area_ratio.mean()):.4f}, median {float(np.median(area_ratio)):.4f}, p05 {float(np.percentile(area_ratio, 5)):.3f}, p95 {float(np.percentile(area_ratio, 95)):.3f}, max {float(area_ratio.max()):.3f}")
    check("LOD2_uv.area_distortion_p95_below_2x", float(np.percentile(area_ratio, 95)) <= 2.0, f"p95 area ratio {float(np.percentile(area_ratio, 95)):.3f} (linear stretch p95 {math.sqrt(float(np.percentile(area_ratio, 95))):.3f}x)")
    results[C.LOD_NAMES[C.LOD2_INDEX]]["uv"] = uv_report

# ============================================================================ 3. normal map + bake material
nm = {}
img = bpy.data.images.get(C.NORMAL_MAP_NAME)
check("normal_map.datablock_exists", img is not None, f"bpy.data.images['{C.NORMAL_MAP_NAME}'] = {img.name if img else None}")
if img is not None:
    size = tuple(int(v) for v in img.size)
    nm["datablock"] = {"name": img.name, "size": list(size), "channels": int(img.channels), "depth": int(img.depth), "colorspace": img.colorspace_settings.name,
                       "source": img.source, "filepath": img.filepath, "packed": img.packed_file is not None, "packed_bytes": int(img.packed_file.size) if img.packed_file else 0,
                       "alpha_mode": img.alpha_mode}
    check("normal_map.datablock_is_2048x2048", size == (C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE), f"size {size[0]} x {size[1]}")
    check("normal_map.datablock_is_non_color", img.colorspace_settings.name == "Non-Color", f"colorspace {img.colorspace_settings.name}")
    rel = "//" + C.NORMAL_MAP_RELPATH
    check("normal_map.datablock_points_at_saved_png", os.path.normpath(bpy.path.abspath(img.filepath)) == os.path.normpath(C.NORMAL_MAP_PATH) and img.filepath == rel,
          f"filepath {img.filepath!r} -> {bpy.path.abspath(img.filepath)}")
    check("normal_map.datablock_is_packed", img.packed_file is not None and img.packed_file.size > 0, f"packed {img.packed_file.size if img.packed_file else 0:,} bytes")
    packed_px = image_array(img)[:, :, :3]

# on-disk PNG
if os.path.exists(C.NORMAL_MAP_PATH):
    info = png_info(C.NORMAL_MAP_PATH)
    nm["file"] = {"path": C.NORMAL_MAP_RELPATH, "bytes": info["bytes"], "width": info["width"], "height": info["height"], "bit_depth": info["bit_depth"], "png_color_type": info["color_type"]}
    check("normal_map.file_is_2048x2048_rgb8_png", info["width"] == C.NORMAL_MAP_SIZE and info["height"] == C.NORMAL_MAP_SIZE and info["bit_depth"] == 8 and info["color_type"] == 2,
          f"{C.NORMAL_MAP_RELPATH}: {info['width']} x {info['height']}, {info['bit_depth']}-bit, PNG colour type {info['color_type']} (RGB), {info['bytes']:,} bytes")
    disk_img = bpy.data.images.load(C.NORMAL_MAP_PATH, check_existing=False)
    disk_img.colorspace_settings.name = "Non-Color"
    disk_px = image_array(disk_img)[:, :, :3]
    bpy.data.images.remove(disk_img)
    if img is not None:
        max_diff = float(np.abs(disk_px - packed_px).max()) if disk_px.shape == packed_px.shape else 1.0
        nm["packed_vs_file_max_abs_diff"] = rnd(max_diff, 6)
        check("normal_map.packed_matches_saved_file", max_diff <= 1.5 / 255.0, f"max |packed - file| over all channels: {max_diff * 255.0:.3f} / 255")
    rgb = disk_px
    nx, ny, nz = 2.0 * rgb[:, :, 0] - 1.0, 2.0 * rgb[:, :, 1] - 1.0, 2.0 * rgb[:, :, 2] - 1.0
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    # Strict: within one 8-bit step of the (0.5, 0.5, 1.0) prefill (dither tolerance); loose: near-flat normals.
    neutral = (np.abs(rgb[:, :, 0] - 0.5) <= 0.004) & (np.abs(rgb[:, :, 1] - 0.5) <= 0.004) & (rgb[:, :, 2] >= 0.992)
    loose_neutral = (np.abs(rgb[:, :, 0] - 0.5) <= 0.012) & (np.abs(rgb[:, :, 1] - 0.5) <= 0.012) & (rgb[:, :, 2] >= 0.985)
    black = (rgb[:, :, 0] <= 1.5 / 255.0) & (rgb[:, :, 1] <= 1.5 / 255.0) & (rgb[:, :, 2] <= 1.5 / 255.0)
    magenta = (rgb[:, :, 0] > 0.9) & (rgb[:, :, 1] < 0.15) & (rgb[:, :, 2] > 0.9) | ((rgb[:, :, 1] > 0.9) & (rgb[:, :, 0] < 0.15) & (rgb[:, :, 2] > 0.9))
    stats = {
        "mean_rgb": rnd_list(rgb.reshape(-1, 3).mean(axis=0), 5), "std_rgb": rnd_list(rgb.reshape(-1, 3).std(axis=0), 5),
        "min_rgb": rnd_list(rgb.reshape(-1, 3).min(axis=0), 5), "max_rgb": rnd_list(rgb.reshape(-1, 3).max(axis=0), 5),
        "mean_abs_xy_deviation_from_flat": rnd(float(np.abs(rgb[:, :, :2] - 0.5).mean()), 5),
        "normal_length_mean": rnd(float(length.mean()), 5), "normal_length_p01": rnd(float(np.percentile(length, 1)), 5),
        "neutral_texel_fraction_atlas": rnd(float(neutral.mean()), 6), "black_texel_fraction_atlas": rnd(float(black.mean()), 8),
        "blue_below_0_5_fraction_atlas": rnd(float((rgb[:, :, 2] < 0.5).mean()), 8), "extreme_magenta_green_fraction_atlas": rnd(float(magenta.mean()), 8),
        "blue_mean": rnd(float(rgb[:, :, 2].mean()), 5),
    }
    nm["stats_atlas"] = stats
    check("normal_map.non_trivial_variation", stats["std_rgb"][0] > 0.03 and stats["std_rgb"][1] > 0.03 and stats["mean_abs_xy_deviation_from_flat"] > 0.02,
          f"std R {stats['std_rgb'][0]:.4f}, std G {stats['std_rgb'][1]:.4f}, std B {stats['std_rgb'][2]:.4f}, mean |R-0.5|,|G-0.5| {stats['mean_abs_xy_deviation_from_flat']:.4f}")
    check("normal_map.unit_length_normals", abs(stats["normal_length_mean"] - 1.0) < 0.03 and stats["normal_length_p01"] > 0.6,
          f"|decoded normal| mean {stats['normal_length_mean']:.4f}, p01 {stats['normal_length_p01']:.4f}")
    if uv_report:
        cov = cover_1
        cov_n = int(cov.sum())
        strict_cov = neutral & cov
        loose_cov = loose_neutral & cov
        # 8-connected clusters (in texel space) of prefill-valued texels inside the UV coverage
        cluster_sizes = []
        seen = np.zeros(strict_cov.shape, dtype=bool)
        ys_n, xs_n = np.nonzero(strict_cov)
        for y0, x0 in zip(ys_n, xs_n):
            if seen[y0, x0]:
                continue
            queue = [(int(y0), int(x0))]
            seen[y0, x0] = True
            size = 0
            while queue:
                y, x = queue.pop()
                size += 1
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        yy, xx = y + dy, x + dx
                        if 0 <= yy < strict_cov.shape[0] and 0 <= xx < strict_cov.shape[1] and strict_cov[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True
                            queue.append((yy, xx))
            cluster_sizes.append(size)
        st = {
            "covered_texels": cov_n,
            "covered_fraction_of_atlas": rnd(float(cov.mean()), 6),
            "std_r_within_coverage": rnd(float(rgb[:, :, 0][cov].std()), 5), "std_g_within_coverage": rnd(float(rgb[:, :, 1][cov].std()), 5),
            "std_b_within_coverage": rnd(float(rgb[:, :, 2][cov].std()), 5),
            "prefill_valued_texels_within_coverage": int(strict_cov.sum()),
            "prefill_valued_fraction_within_coverage": rnd(float(strict_cov.sum()) / cov_n, 6),
            "prefill_clusters_within_coverage": len(cluster_sizes),
            "prefill_max_cluster_texels": int(max(cluster_sizes)) if cluster_sizes else 0,
            "prefill_cluster_singletons": int(sum(1 for v in cluster_sizes if v == 1)),
            "near_flat_loose_fraction_within_coverage": rnd(float(loose_cov.sum()) / cov_n, 5),
            "black_texels_within_coverage": int((black & cov).sum()),
            "blue_below_0_5_within_coverage": int(((rgb[:, :, 2] < 0.5) & cov).sum()),
            "extreme_magenta_green_within_coverage": int((magenta & cov).sum()),
            "normal_length_p01_within_coverage": rnd(float(np.percentile(length[cov], 1)), 5),
            "normal_length_below_0_7_fraction_within_coverage": rnd(float((length[cov] < 0.7).mean()), 6),
            "fraction_covered_with_tilt_over_2deg": rnd(float(((np.abs(rgb[:, :, 0] - 0.5) > 0.008) | (np.abs(rgb[:, :, 1] - 0.5) > 0.008))[cov].mean()), 5),
        }
        nm["stats_within_uv_coverage"] = st
        check("normal_map.no_ray_miss_holes_inside_uv_coverage",
              st["prefill_valued_fraction_within_coverage"] < 0.005 and st["prefill_max_cluster_texels"] <= 8,
              f"{st['prefill_valued_texels_within_coverage']} of {cov_n:,} covered texels ({100.0 * st['prefill_valued_fraction_within_coverage']:.4f} %) sit within one 8-bit step of the (0.5, 0.5, 1.0) prefill; "
              f"they form {st['prefill_clusters_within_coverage']} isolated 8-connected clusters ({st['prefill_cluster_singletons']} singletons, largest {st['prefill_max_cluster_texels']} texels) -> near-flat tangent normals, no contiguous missed-ray hole")
        check("normal_map.no_black_or_magenta_holes", st["black_texels_within_coverage"] == 0 and st["extreme_magenta_green_within_coverage"] == 0 and st["blue_below_0_5_within_coverage"] == 0,
              f"inside coverage: black {st['black_texels_within_coverage']}, extreme magenta/green {st['extreme_magenta_green_within_coverage']}, B<0.5 {st['blue_below_0_5_within_coverage']}")
        check("normal_map.valid_tangent_normals_within_coverage", st["normal_length_below_0_7_fraction_within_coverage"] == 0.0,
              f"|n| p01 {st['normal_length_p01_within_coverage']:.4f}, fraction with |n|<0.7: {st['normal_length_below_0_7_fraction_within_coverage']:.6f}")
        check("normal_map.detail_covers_surface", st["std_r_within_coverage"] > 0.04 and st["std_g_within_coverage"] > 0.04 and st["fraction_covered_with_tilt_over_2deg"] > 0.6,
              f"within coverage std R {st['std_r_within_coverage']:.4f}, std G {st['std_g_within_coverage']:.4f}; {100.0 * st['fraction_covered_with_tilt_over_2deg']:.1f} % of covered texels tilt more than 2 deg; near-flat loose fraction {st['near_flat_loose_fraction_within_coverage']:.4f}")
else:
    check("normal_map.file_exists_on_disk", False, f"missing {C.NORMAL_MAP_RELPATH}")

# bake material wiring on LOD2
if lod2 is not None:
    mats = [m for m in lod2.data.materials]
    wiring = {"slots": [m.name if m else None for m in mats]}
    ok_mat = len(mats) == 1 and mats[0] is not None and mats[0].name == C.MAT_GRANITE_BAKED
    check("LOD2.material_is_bake_material", ok_mat, f"material slots: {wiring['slots']} (expected ['{C.MAT_GRANITE_BAKED}'])")
    if mats and mats[0] is not None:
        nt = mats[0].node_tree
        tex = nt.nodes.get("Image_Baked_LOD2")
        nmap = nt.nodes.get("Normal_Map_Baked")
        bsdf = nt.nodes.get("Principled_BSDF")
        wiring.update({"image_node": tex.name if tex else None, "normal_map_node": nmap.name if nmap else None, "principled": bsdf.name if bsdf else None})
        ok_tex = tex is not None and tex.type == "TEX_IMAGE" and tex.image is not None and tex.image.name == C.NORMAL_MAP_NAME and tex.image.colorspace_settings.name == "Non-Color"
        check("LOD2.bake_image_node_wired_to_normal_datablock", ok_tex, f"Image_Baked_LOD2 -> image {tex.image.name if tex and tex.image else None} (colour space {tex.image.colorspace_settings.name if tex and tex.image else None})")
        ok_nmap = nmap is not None and nmap.type == "NORMAL_MAP" and nmap.space == "TANGENT" and nmap.uv_map == C.LOD_UV_NAME
        wiring["normal_map_space"] = nmap.space if nmap else None
        wiring["normal_map_uv_map"] = nmap.uv_map if nmap else None
        check("LOD2.normal_map_node_is_tangent_on_uvmap", ok_nmap, f"Normal_Map_Baked: space={wiring['normal_map_space']}, uv_map={wiring['normal_map_uv_map']}")
        if tex is not None and nmap is not None and bsdf is not None:
            def node_by_name(name):
                return nt.nodes.get(name)
            to_nmap = any(l.from_node.name == "Image_Baked_LOD2" and l.to_node.name == "Normal_Map_Baked" for l in nt.links)
            chain = []
            frontier = [l.from_node.name for l in nt.links if l.to_node.name == "Principled_BSDF" and l.to_socket.name == "Normal"]
            found = False
            while frontier:
                cur = frontier.pop()
                chain.append(cur)
                if cur == "Normal_Map_Baked":
                    found = True
                    break
                cur_node = node_by_name(cur)
                if cur_node is not None and cur_node.type == "BUMP":
                    frontier.extend(l.from_node.name for l in nt.links if l.to_node.name == cur and l.to_socket.name == "Normal")
            wiring["normal_path"] = " -> ".join(chain)
            ok_path = to_nmap and found
            check("LOD2.normal_map_feeds_principled_normal", ok_path, f"links: Image_Baked_LOD2.Color -> Normal_Map_Baked.Color; traced from Principled_BSDF.Normal upstream: {wiring['normal_path']}")
        wiring["active_node"] = nt.nodes.active.name if nt.nodes.active else None
        check("LOD2.bake_image_node_is_active", wiring["active_node"] == "Image_Baked_LOD2", f"active material node: {wiring['active_node']}")
    nm["bake_material"] = wiring

# other LOD materials
for index in (0, 1, 3):
    if index in lods:
        names = [m.name if m else None for m in lods[index].data.materials]
        check(f"{C.LOD_NAMES[index]}.uses_render_granite_material", names == [C.MAT_GRANITE], f"materials: {names}")

# bake report cross-check
if os.path.exists(C.BAKE_REPORT_PATH):
    br = load_json(C.BAKE_REPORT_PATH)
    nm["bake_report"] = {"source": br.get("source"), "target": br.get("target"), "cage_extrusion_m": br.get("cage_extrusion_m"), "max_ray_distance_m": br.get("max_ray_distance_m"),
                         "margin_px": br.get("margin_px"), "normal_space": br.get("normal_space"), "bake_seconds": br.get("bake_seconds")}
    check("bake_report.matches_measured_file", br.get("saved_file", {}).get("bytes") == nm.get("file", {}).get("bytes") and br.get("target") == C.LOD_NAMES[C.LOD2_INDEX] and br.get("source") == C.LOD_NAMES[0],
          f"bake_report: {br.get('source')} -> {br.get('target')}, extrusion {br.get('cage_extrusion_m')} m, max ray {br.get('max_ray_distance_m')} m, bytes {br.get('saved_file', {}).get('bytes'):,} == measured {nm.get('file', {}).get('bytes'):,}")

# ============================================================================ 4. model.json
manifest = {}
if os.path.exists(C.MODEL_JSON_PATH):
    manifest = load_json(C.MODEL_JSON_PATH)
    desc = manifest.get("description", "")
    manifest_checks = {
        "title": isinstance(manifest.get("title"), str) and len(manifest["title"].strip()) > 0,
        "description_length_200_320": isinstance(desc, str) and 200 <= len(desc) <= 320,
        "tags": isinstance(manifest.get("tags"), list) and len(manifest["tags"]) >= 1 and all(isinstance(t, str) and t.strip() for t in manifest["tags"]),
        "shape_tall": manifest.get("shape") == "tall",
        "accent_hex": isinstance(manifest.get("accent"), str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", manifest["accent"])),
    }
    allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
    viewer = manifest.get("viewer", {})
    manifest_checks["viewer_keys_allowed"] = isinstance(viewer, dict) and set(viewer.keys()) <= allowed_viewer
    manifest_checks["viewer_default_view"] = viewer.get("defaultView") in {"hero", "front", "side", "top"}
    manifest_checks["viewer_hero_direction"] = isinstance(viewer.get("heroDirection"), list) and len(viewer["heroDirection"]) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in viewer["heroDirection"]) and any(abs(v) > 0 for v in viewer["heroDirection"])
    manifest["_description_length"] = len(desc)
    check("model_json.title", manifest_checks["title"], f"title {manifest.get('title')!r}")
    check("model_json.description_length_200_320", manifest_checks["description_length_200_320"], f"{len(desc)} characters")
    check("model_json.tags_non_empty", manifest_checks["tags"], f"tags {manifest.get('tags')}")
    check("model_json.shape_is_tall", manifest_checks["shape_tall"], f"shape {manifest.get('shape')!r}")
    check("model_json.accent_is_hex", manifest_checks["accent_hex"], f"accent {manifest.get('accent')!r}")
    check("model_json.viewer_keys_allowed", manifest_checks["viewer_keys_allowed"], f"viewer keys {sorted(viewer.keys())} (allowed {sorted(allowed_viewer)})")
    check("model_json.viewer_default_view_valid", manifest_checks["viewer_default_view"], f"defaultView {viewer.get('defaultView')!r}")
    check("model_json.viewer_hero_direction_valid", manifest_checks["viewer_hero_direction"], f"heroDirection {viewer.get('heroDirection')}")
    cam_hero = bpy.data.objects.get(C.CAM_HERO)
    if cam_hero is not None and manifest_checks["viewer_hero_direction"]:
        d = cam_hero.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))
        d.normalize()
        cam_dir_gltf = Vector((d.x, d.z, -d.y))
        cam_dir_gltf.normalize()
        hv = Vector(viewer["heroDirection"]).normalized()
        dot = max(-1.0, min(1.0, cam_dir_gltf.dot(hv)))
        angle = math.degrees(math.acos(dot))
        manifest["_hero_direction_check"] = {"camera_forward_to_viewer_blender": rnd_list(d), "camera_direction_gltf_y_up": rnd_list(cam_dir_gltf),
                                             "hero_direction_gltf_y_up": rnd_list(hv), "dot": rnd(dot, 6), "angle_deg": rnd(angle, 3)}
        check("model_json.heroDirection_matches_Cam_Hero", angle <= 1.0, f"camera direction (glTF Y-up) {rnd_list(cam_dir_gltf, 4)} vs heroDirection {rnd_list(hv, 4)}: {angle:.3f} deg apart")
else:
    check("model_json.exists", False, "model.json is missing")

# cameras / studio saved state
studio = {}
for cam_name in (C.CAM_HERO, C.CAM_CLOSE, C.CAM_LINEUP):
    cam = bpy.data.objects.get(cam_name)
    ok = cam is not None and cam.type == "CAMERA"
    studio[cam_name] = {"exists": ok, "lens_mm": rnd(cam.data.lens, 2) if ok else None, "resolution": [int(cam.get("res_x", 0)), int(cam.get("res_y", 0))] if ok else None,
                        "exposure": rnd(cam.get("exposure", 0.0), 3) if ok else None}
    check(f"studio.camera_{cam_name}", ok, f"{studio[cam_name]}")
check("studio.active_camera_is_Cam_Hero", scene.camera is not None and scene.camera.name == C.CAM_HERO, f"scene.camera = {scene.camera.name if scene.camera else None}")
check("studio.render_engine_cycles", scene.render.engine == "CYCLES", f"engine {scene.render.engine}, samples {scene.cycles.samples}, denoise {scene.cycles.use_denoising}, view {scene.view_settings.view_transform} / {scene.view_settings.look}")
check("studio.render_defaults_saved_for_production", scene.cycles.samples >= 64 and scene.cycles.use_denoising and scene.cycles.use_adaptive_sampling,
      f"saved Cycles defaults: samples {scene.cycles.samples}, adaptive {scene.cycles.use_adaptive_sampling} (threshold {rnd(scene.cycles.adaptive_threshold, 4)}), denoise {scene.cycles.use_denoising} ({scene.cycles.denoiser}), view {scene.view_settings.view_transform} / {scene.view_settings.look}")
if cam_hero := bpy.data.objects.get(C.CAM_HERO):
    check("studio.Cam_Hero_resolution_matches_hero_card", (int(cam_hero.get("res_x", 0)), int(cam_hero.get("res_y", 0))) == C.HERO_RES, f"Cam_Hero res {int(cam_hero.get('res_x', 0))} x {int(cam_hero.get('res_y', 0))}")
lights = [o for o in scene.objects if o.type == "LIGHT"]
check("studio.at_least_four_area_lights", len(lights) >= 4 and all(o.data.type == "AREA" for o in lights), f"{len(lights)} lights: {[(o.name, round(o.data.energy)) for o in lights]}")
sweep = bpy.data.objects.get("Studio_Cyclorama")
check("studio.cyclorama_exists", sweep is not None and sweep.type == "MESH", f"Studio_Cyclorama {'present' if sweep else 'missing'}")

# ============================================================================ 5. renders / thumbnail
files_report = {}
expected_renders = {"renders/hero.png": (1200, 1500), "renders/lineup.png": (1600, 1000), "renders/closeup.png": (1600, 1000), "renders/normal_map.png": (1600, 1000)}
for rel, (ew, eh) in expected_renders.items():
    path = os.path.join(ROOT, rel)
    if os.path.exists(path):
        info = png_info(path)
        files_report[rel] = info
        check(f"render.{rel}_is_{ew}x{eh}", (info["width"], info["height"]) == (ew, eh) and info["bit_depth"] == 8, f"{info['width']} x {info['height']}, {info['bytes']:,} bytes")
    else:
        check(f"render.{rel}_exists", False, "missing")
if os.path.exists(C.THUMBNAIL_PATH):
    wi = webp_info(C.THUMBNAIL_PATH)
    files_report["thumbnail.webp"] = wi
    check("thumbnail.webp_is_1200x1500", (wi["width"], wi["height"]) == (1200, 1500), f"{wi['width']} x {wi['height']} ({wi['chunk']}), {wi['bytes']:,} bytes")
else:
    check("thumbnail.webp_exists", False, "missing")

# baked web masters on disk
web_images = {}
for slot in range(4):
    for kind, path in (("normal", C.normal_map_file(slot)), ("basecolor", C.basecolor_file(slot))):
        if os.path.exists(path):
            raw = open(path, "rb").read()
            dims = jpeg_info_bytes(raw)
            web_images[os.path.basename(path)] = {"kind": kind, "slot": slot, "relpath": os.path.relpath(path, ROOT), "bytes": len(raw),
                                                  "width": dims[0] if dims else None, "height": dims[1] if dims else None}
check("web_masters.eight_jpeg_files_exist", len(web_images) == 8, f"{len(web_images)} files in assets/web/: {sorted(web_images)}")
for slot in range(4):
    nm_path = C.normal_map_file(slot)
    bc_path = C.basecolor_file(slot)
    if os.path.exists(nm_path) and os.path.exists(bc_path):
        ni, bi = web_images[os.path.basename(nm_path)], web_images[os.path.basename(bc_path)]
        check(f"web_masters.slot{slot}_resolutions", (ni["width"], ni["height"]) == (C.WEB_NORMAL_MAP_SIZES[slot], C.WEB_NORMAL_MAP_SIZES[slot]) and (bi["width"], bi["height"]) == (C.WEB_BASECOLOR_SIZES[slot], C.WEB_BASECOLOR_SIZES[slot]),
              f"normal {ni['width']}x{ni['height']} ({ni['bytes'] / 1024:.0f} KiB), base colour {bi['width']}x{bi['height']} ({bi['bytes'] / 1024:.0f} KiB)")

# ============================================================================ 6. GLB read back
glb = {}
if os.path.exists(C.MODEL_GLB_PATH):
    blob = open(C.MODEL_GLB_PATH, "rb").read()
    magic, version, total_length = struct.unpack_from("<4sII", blob, 0)
    glb["header"] = {"magic": magic.decode("ascii"), "version": version, "declared_length": total_length, "actual_bytes": len(blob), "length_matches": total_length == len(blob)}
    chunks = []
    off = 12
    while off + 8 <= len(blob):
        clen, ctype = struct.unpack_from("<II", blob, off)
        chunks.append((ctype, blob[off + 8:off + 8 + clen]))
        off += 8 + clen
    doc = json.loads(chunks[0][1].decode("utf-8"))
    binary = chunks[1][1] if len(chunks) > 1 else b""
    glb["asset"] = doc.get("asset", {})
    glb["chunk_layout"] = [{"type": ("JSON" if t == 0x4E4F534A else "BIN" if t == 0x004E4942 else hex(t)), "bytes": len(d)} for t, d in chunks]
    check("glb.valid_header_and_size", magic == b"glTF" and version == 2 and total_length == len(blob) and len(chunks) == 2 and glb["chunk_layout"][1]["type"] == "BIN",
          f"glTF v{version}, {len(blob):,} bytes, chunks {[(c['type'], c['bytes']) for c in glb['chunk_layout']]}")
    check("glb.asset_is_gltf_2_0", str(doc.get("asset", {}).get("version")) == "2.0", f"asset {doc.get('asset')}")
    glb["extensions_used"] = doc.get("extensionsUsed", [])
    glb["extensions_required"] = doc.get("extensionsRequired", [])
    nodes = doc.get("nodes", [])
    meshes_doc = doc.get("meshes", [])
    mats_doc = doc.get("materials", [])
    images_doc = doc.get("images", [])
    textures_doc = doc.get("textures", [])
    accessors = doc.get("accessors", [])
    glb["counts"] = {"nodes": len(nodes), "meshes": len(meshes_doc), "materials": len(mats_doc), "textures": len(textures_doc), "images": len(images_doc),
                     "animations": len(doc.get("animations", [])), "cameras": len(doc.get("cameras", [])), "skins": len(doc.get("skins", [])),
                     "scenes": len(doc.get("scenes", [])), "samplers": len(doc.get("samplers", []))}
    node_names = [n.get("name") for n in nodes]
    glb["node_names"] = node_names
    expected_nodes = list(C.WEB_NODE_NAMES) + list(C.WEB_ALTAR_NAMES) + list(C.WEB_PLAQUE_NAMES) + [C.WEB_SLAB_NAME]
    check("glb.node_names", sorted(n for n in node_names if n) == sorted(expected_nodes), f"nodes: {sorted(n for n in node_names if n)}")
    check("glb.no_animations_cameras_lights_skins", glb["counts"]["animations"] == 0 and glb["counts"]["cameras"] == 0 and glb["counts"]["skins"] == 0 and not doc.get("extensions", {}).get("KHR_lights_punctual"),
          f"animations {glb['counts']['animations']}, cameras {glb['counts']['cameras']}, skins {glb['counts']['skins']}, extensionsUsed {glb['extensions_used']}")
    check("glb.extensions_none_required", not glb["extensions_required"], f"extensionsRequired {glb['extensions_required']} (core glTF 2.0 only)")

    # meshes
    mesh_info = []
    for m in meshes_doc:
        prims = []
        for p in m.get("primitives", []):
            pos_acc = accessors[p["attributes"]["POSITION"]]
            tris_p = accessors[p["indices"]]["count"] // 3 if "indices" in p else pos_acc["count"] // 3
            prims.append({"triangles": tris_p, "vertices": pos_acc["count"], "attributes": sorted(p["attributes"].keys()),
                          "material_index": p.get("material"), "material": mats_doc[p["material"]]["name"] if "material" in p else None,
                          "pos_min": pos_acc.get("min"), "pos_max": pos_acc.get("max")})
        mesh_info.append({"name": m.get("name"), "triangles": sum(p["triangles"] for p in prims), "vertices": sum(p["vertices"] for p in prims), "primitives": prims})
    total_tris = sum(m["triangles"] for m in mesh_info)
    total_verts = sum(m["vertices"] for m in mesh_info)
    glb["meshes"] = [{"name": m["name"], "triangles": m["triangles"], "vertices": m["vertices"], "material": m["primitives"][0]["material"],
                      "attributes": m["primitives"][0]["attributes"], "pos_min": m["primitives"][0]["pos_min"], "pos_max": m["primitives"][0]["pos_max"]} for m in mesh_info]
    glb["total_triangles"] = total_tris
    glb["total_vertices"] = total_verts
    check("glb.mesh_count_and_total_triangles", len(mesh_info) == 7 and total_tris == C.WEB_LOD0_TRIANGLES + 20000 + 5000 + 1000 + sum(m["triangles"] for m in mesh_info[4:]),
          f"{len(mesh_info)} meshes, {total_tris:,} triangles total, {total_verts:,} vertices: {[(m['name'], m['triangles']) for m in mesh_info]}")

    # boulder nodes
    images_info = []
    for im in images_doc:
        bv = doc["bufferViews"][im["bufferView"]]
        raw = binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        dims = jpeg_info_bytes(raw) if raw[:2] == b"\xff\xd8" else None
        if dims is None and raw[:8] == b"\x89PNG\r\n\x1a\n":
            dims = struct.unpack(">II", raw[16:24])
        images_info.append({"name": im.get("name"), "mimeType": im.get("mimeType"), "width": dims[0] if dims else None, "height": dims[1] if dims else None, "bytes": len(raw), "raw": raw})
    glb["images"] = [{k: v for k, v in im.items() if k != "raw"} for im in images_info]
    img_by_name = {im["name"]: im for im in images_info}

    def tex_slot(ref):
        if not ref:
            return None
        t = textures_doc[ref["index"]]
        return images_doc[t["source"]].get("name") if "source" in t else None

    glb["materials"] = []
    for mat in mats_doc:
        pbr = mat.get("pbrMetallicRoughness", {})
        glb["materials"].append({"name": mat.get("name"), "baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]), "metallicFactor": rnd(pbr.get("metallicFactor", 1.0), 4),
                                 "roughnessFactor": rnd(pbr.get("roughnessFactor", 1.0), 4), "baseColorTexture": tex_slot(pbr.get("baseColorTexture")),
                                 "normalTexture": tex_slot(mat.get("normalTexture")), "doubleSided": bool(mat.get("doubleSided", False)), "alphaMode": mat.get("alphaMode", "OPAQUE")})
    check("glb.materials_seven_expected", len(glb["materials"]) == 7, f"materials: {[m['name'] for m in glb['materials']]}")
    boulder_nodes = {n.get("name"): n for n in nodes if (n.get("name") or "").startswith("Boulder_")}
    glb["boulder_nodes"] = {}
    expected_tris = {"Boulder_LOD0_Web": C.WEB_LOD0_TRIANGLES, "Boulder_LOD1": 20000, "Boulder_LOD2": 5000, "Boulder_LOD3": 1000}
    for i, node_name in enumerate(C.WEB_NODE_NAMES):
        node = boulder_nodes.get(node_name)
        if node is None:
            check(f"glb.node_{node_name}", False, "missing")
            continue
        mesh = mesh_info[node["mesh"]]
        prim = mesh["primitives"][0]
        mat = glb["materials"][prim["material_index"]]
        t = node.get("translation", [0, 0, 0])
        dims_pos = [prim["pos_max"][k] - prim["pos_min"][k] for k in range(3)]
        info = {"node": node_name, "mesh": mesh["name"], "translation": [rnd(v, 6) for v in t], "triangles": mesh["triangles"], "vertices": mesh["vertices"],
                "attributes": prim["attributes"], "material": mat["name"], "normal_texture": mat["normalTexture"], "basecolor_texture": mat["baseColorTexture"],
                "mesh_bounds_min_yup_m": [rnd(v, 5) for v in prim["pos_min"]], "mesh_bounds_max_yup_m": [rnd(v, 5) for v in prim["pos_max"]],
                "mesh_size_yup_m": [rnd(v, 5) for v in dims_pos]}
        glb["boulder_nodes"][node_name] = info
        check(f"glb.{node_name}.triangle_count", mesh["triangles"] == expected_tris[node_name], f"{mesh['triangles']:,} triangles (expected {expected_tris[node_name]:,})")
        check(f"glb.{node_name}.attributes", all(a in prim["attributes"] for a in ("POSITION", "NORMAL", "TEXCOORD_0", "TANGENT")), f"attributes {prim['attributes']}")
        if node_name == "Boulder_LOD0_Web":
            check("glb.Boulder_LOD0_Web.is_80k_to_120k_standin", C.WEB_LOD0_RANGE[0] <= mesh["triangles"] <= C.WEB_LOD0_RANGE[1], f"stand-in for the 529,200-triangle Boulder_LOD0 has {mesh['triangles']:,} triangles (allowed 80,000-120,000)")
        if node_name == "Boulder_LOD2":
            check("glb.Boulder_LOD2.normal_texture_is_2048px", mat["normalTexture"] == "boulder_lod2_normal_2048" and (img_by_name.get("boulder_lod2_normal_2048", {}).get("width"), img_by_name.get("boulder_lod2_normal_2048", {}).get("height")) == (2048, 2048),
                  f"normalTexture -> {mat['normalTexture']} ({img_by_name.get(mat['normalTexture'], {}).get('width')} x {img_by_name.get(mat['normalTexture'], {}).get('height')})")
        check(f"glb.{node_name}.mesh_bbox_matches_lod0", bool(np.allclose(dims_pos, [2.0, 1.2, 1.5], atol=1e-4)),
              f"glTF Y-up mesh bounds {info['mesh_size_yup_m']} m (expected [2.0, 1.2, 1.5])")
    xs = [glb["boulder_nodes"][n]["translation"][0] for n in C.WEB_NODE_NAMES if n in glb["boulder_nodes"]]
    ys = [glb["boulder_nodes"][n]["translation"][1] for n in C.WEB_NODE_NAMES if n in glb["boulder_nodes"]]
    zs = [glb["boulder_nodes"][n]["translation"][2] for n in C.WEB_NODE_NAMES if n in glb["boulder_nodes"]]
    check("glb.boulders_offset_side_by_side_on_plinths", xs == sorted(xs) and len(set(round(v, 4) for v in xs)) == 4 and abs(xs[1] - xs[0] - (C.WEB_PLINTH_SIZE[0] + C.WEB_PLINTH_GAP)) < 1e-4 and all(abs(v - 0.91) < 1e-6 for v in ys) and all(abs(v) < 1e-6 for v in zs),
          f"glTF translations: X {[rnd(v, 3) for v in xs]} (pitch {rnd(xs[1] - xs[0], 3) if len(xs) > 1 else None} m), height Y {[rnd(v, 3) for v in ys]}, Z {[rnd(v, 3) for v in zs]}")
    check("glb.eight_embedded_jpeg_images", len(images_info) == 8 and all(im["mimeType"] == "image/jpeg" for im in images_info) and len(doc.get("textures", [])) == 8,
          f"{len(images_info)} images, {len(doc.get('textures', []))} textures; " + ", ".join(f"{im['name']} {im['width']}x{im['height']} {im['bytes'] / 1024:.0f} KiB" for im in images_info))
    # embedded bytes equal the on-disk masters
    same = []
    for slot in range(4):
        for kind, path in (("normal", C.normal_map_file(slot)), ("basecolor", C.basecolor_file(slot))):
            stem = os.path.splitext(os.path.basename(path))[0]
            im = img_by_name.get(stem)
            disk = open(path, "rb").read() if os.path.exists(path) else b""
            same.append(im is not None and im["raw"] == disk)
    check("glb.embedded_images_equal_assets_web_masters", all(same), f"{sum(same)} / {len(same)} embedded image blobs are byte-identical to assets/web/*.jpg")
    # decode master JPEGs for content checks
    jpg_stats = {}
    for slot in range(4):
        nimg = bpy.data.images.load(C.normal_map_file(slot), check_existing=False)
        nimg.colorspace_settings.name = "Non-Color"
        na = image_array(nimg)[:, :, :3]
        nlen = np.sqrt(((2 * na - 1.0) ** 2).sum(axis=2))
        jpg_stats[f"slot{slot}_normal"] = {"mean_rgb": rnd_list(na.reshape(-1, 3).mean(axis=0), 5), "std_rgb": rnd_list(na.reshape(-1, 3).std(axis=0), 5),
                                           "normal_length_mean": rnd(float(nlen.mean()), 5)}
        bpy.data.images.remove(nimg)
        bimg = bpy.data.images.load(C.basecolor_file(slot), check_existing=False)
        ba = image_array(bimg)[:, :, :3]
        magenta_frac = float(((ba[:, :, 0] > 0.85) & (ba[:, :, 1] < 0.15) & (ba[:, :, 2] > 0.85)).mean())
        jpg_stats[f"slot{slot}_basecolor"] = {"mean_rgb": rnd_list(ba.reshape(-1, 3).mean(axis=0), 5), "std_rgb": rnd_list(ba.reshape(-1, 3).std(axis=0), 5),
                                              "magenta_atlas_fraction": rnd(magenta_frac, 6)}
        bpy.data.images.remove(bimg)
        check(f"glb.web_slot{slot}_maps_non_blank", jpg_stats[f"slot{slot}_normal"]["std_rgb"][0] > 0.015 and jpg_stats[f"slot{slot}_basecolor"]["std_rgb"][0] > 0.02,
              f"slot {slot}: normal std RGB {jpg_stats[f'slot{slot}_normal']['std_rgb']}, base colour mean RGB {jpg_stats[f'slot{slot}_basecolor']['mean_rgb']}, std {jpg_stats[f'slot{slot}_basecolor']['std_rgb'][0]:.3f}")
        check(f"glb.web_slot{slot}_basecolor_has_no_magenta_gutter", magenta_frac < 0.001, f"magenta-like texels in base-colour master: {100.0 * magenta_frac:.4f} % (gutters filled with neutral stone tone for mip safety)")
    glb["web_master_jpeg_stats"] = jpg_stats
    # glTF sampled axis: bounds
    all_min = [min(prim["pos_min"][k] + node.get("translation", [0, 0, 0])[k] for node in nodes if "mesh" in node for prim in mesh_info[node["mesh"]]["primitives"]) for k in range(3)]
    all_max = [max(prim["pos_max"][k] + node.get("translation", [0, 0, 0])[k] for node in nodes if "mesh" in node for prim in mesh_info[node["mesh"]]["primitives"]) for k in range(3)]
    glb["bounds_y_up_m"] = {"min": rnd_list(all_min, 4), "max": rnd_list(all_max, 4), "size": rnd_list([b - a for a, b in zip(all_min, all_max)], 4)}
    check("glb.budget_single_digit_mb", len(blob) < C.WEB_MAX_BYTES and len(blob) < 9_000_000, f"{len(blob):,} bytes = {len(blob) / 1e6:.3f} MB (decimal), {len(blob) / 1048576:.3f} MiB; budget < {C.WEB_MAX_BYTES:,} bytes")
    if os.path.exists(C.GLB_REPORT_PATH):
        gr = load_json(C.GLB_REPORT_PATH)
        check("glb_report.matches_readback", gr.get("bytes") == len(blob) and gr.get("counts", {}).get("triangles") == total_tris and gr.get("counts", {}).get("nodes") == len(nodes) and gr.get("counts", {}).get("images") == len(images_info),
              f"glb_report.json: {gr.get('bytes'):,} bytes, {gr.get('counts')} == measured {len(blob):,} bytes, {total_tris:,} tris, {len(nodes)} nodes, {len(images_info)} images")
    glb["bytes"] = len(blob)
    glb["megabytes_decimal"] = rnd(len(blob) / 1e6, 4)
else:
    check("glb.model.glb_exists", False, "model.glb is missing")

# ============================================================================ 7. report.json / README agreement
if raw_report:
    rep_ok = True
    rep_detail = []
    for i, name in enumerate(C.LOD_NAMES):
        if name in results and "triangles" in results[name]:
            r_lods = raw_report.get("lods", [])
            r_val = next((x.get("triangles") for x in r_lods if x.get("name") == name), None)
            rep_ok &= r_val == results[name]["triangles"]["raw"]
            rep_detail.append(f"{name} report {r_val} vs measured {results[name]['triangles']['raw']}")
    check("report_json.triangle_counts_match_measured", rep_ok, "; ".join(rep_detail))
    if nm.get("file") and glb.get("bytes"):
        readme_path = os.path.join(ROOT, "README.md")
        if os.path.exists(readme_path):
            text = open(readme_path, encoding="utf-8").read()
            target_tokens = ["529,200", "20,000", "5,000", "1,000", "assets/boulder_lod2_normal_2048.png", "2048 × 2048", f"{glb['bytes']:,} bytes", "Boulder_LOD0", "Boulder_LOD1", "Boulder_LOD2", "Boulder_LOD3",
                             "1200 × 1500", "1600 × 1000", "0 non-manifold edges"]
            missing = [t for t in target_tokens if t not in text]
            check("readme.contains_audited_figures", not missing, f"checked {len(target_tokens)} tokens: {target_tokens}; missing {missing}")

# ============================================================================ summary + write
summary = {"checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["pass"]), "checks_failed": len(failures), "failed_labels": failures}
audit = {
    "generator": "scripts/check_scene.py", "blender": bpy.app.version_string, "scene_blend": "scene.blend", "read_only": True,
    "seconds": round(time.time() - T0, 2), "summary": summary,
    "requested": {
        "high_poly_min_triangles": C.HIGH_POLY_MIN_TRIANGLES, "lod_targets": {"Boulder_LOD1": 20000, "Boulder_LOD2": 5000, "Boulder_LOD3": 1000}, "lod_tolerance_percent": 5.0,
        "aabb_tolerance_percent_per_axis": 2.0, "normal_map": {"target": "Boulder_LOD2", "path": C.NORMAL_MAP_RELPATH, "resolution": [2048, 2048]},
    },
    "measurements": {
        "lods": [results.get(n, {}) for n in C.LOD_NAMES],
        "origin": {"shared_origin": [0.0, 0.0, 0.0], "max_transform_deviation": max(origin_errors) if origin_errors else None, "policy": "AABB centre; boulder spans [-1,1] x [-0.75,0.75] x [-0.6,0.6] m"},
        "lod2_uv": uv_report, "normal_map": nm, "studio": studio, "manifest": {k: v for k, v in manifest.items()}, "files": files_report, "web_masters": web_images,
    },
    "glb": glb, "checks": checks,
}
os.makedirs(C.ASSETS_DIR, exist_ok=True)
with open(AUDIT_PATH, "w", encoding="utf-8") as fh:
    json.dump(audit, fh, indent=2)
    fh.write("\n")

print("--- summary ---")
for name in C.LOD_NAMES:
    r = results.get(name, {})
    if "triangles" in r:
        t = r["triangles"]
        b = r["bounds"]
        topo = r["topology"]
        extra = ""
        if "triangle_target" in r:
            extra = f" | target {r['triangle_target']['target']:,} ({r['triangle_target']['deviation_percent']:+.3f} %)"
        vs = ""
        if "size_vs_lod0" in r:
            vs = " | vs LOD0 %: " + ", ".join(f"{v:+.3f}" for v in r["size_vs_lod0"]["signed_delta_percent"])
        print(f"{name}: {t['raw']:,} tris{extra} | size {b['size_m'][0]:.4f} x {b['size_m'][1]:.4f} x {b['size_m'][2]:.4f} m{vs} | non-manifold edges {topo['non_manifold_edges']}, components {topo['components']}, validate clean {topo['validate_clean']}")
if uv_report:
    print(f"LOD2 UV: islands {uv_report['island_count']}, overlap texels {[uv_report['raster'][k]['overlap_texels'] for k in ('1x1', '2x2', '4x4')]}, margin {uv_report['island_margin_texels_4neighbour_bfs']} px, coverage {100 * uv_report['raster']['1x1']['coverage_fraction']:.2f} %")
if nm.get("file"):
    cov_stats = nm.get("stats_within_uv_coverage", {})
    print(f"normal map: {nm['file']['path']} {nm['file']['width']} x {nm['file']['height']} {nm['file']['bytes']:,} bytes, std RGB {nm.get('stats_atlas', {}).get('std_rgb')}, prefill-valued in coverage {cov_stats.get('prefill_valued_fraction_within_coverage')} (largest cluster {cov_stats.get('prefill_max_cluster_texels')} texels)")
if glb.get("counts"):
    print(f"GLB: {glb['bytes']:,} bytes, {glb['counts']}")
print(f"checks: {summary['checks_passed']} passed, {summary['checks_failed']} failed, {summary['checks_total']} total -> {'ALL PASS' if not failures else 'FAILED: ' + ', '.join(failures[:6])}")
print("WROTE", AUDIT_PATH)
sys.exit(1 if failures else 0)
