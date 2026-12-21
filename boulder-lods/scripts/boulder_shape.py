"""Pure-numpy generator for the displaced high-poly boulder.

`build_highpoly()` returns the final welded triangle mesh (numpy arrays) plus a
provenance dictionary describing every procedural layer. It imports no bpy, so
the geometry can be measured on its own with Blender's bundled Python:

    /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/boulder_shape.py
"""
import math
import sys
import time

import numpy as np

import boulder_common as C
import boulder_noise as N
from boulder_noise import cell_uniform, fbm, gradient_noise, ridged, smoothstep, vector_noise, voronoi


def cube_sphere_topology(n):
    """Welded triangulated cube surface: 6 n^2 quads split into 2 triangles each."""
    size = n + 1
    g = np.linspace(-1.0, 1.0, size)
    index = np.full((size, size, size), -1, dtype=np.int64)
    chunks = []
    tris = []
    vertex_count = 0
    for axis in (0, 1, 2):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        gu, gv = np.meshgrid(np.arange(size), np.arange(size), indexing="ij")
        for sign in (1, -1):
            grids = [None, None, None]
            grids[axis] = np.full((size, size), n if sign > 0 else 0, dtype=np.int64)
            grids[u], grids[v] = gu, gv
            slot = index[grids[0], grids[1], grids[2]]
            new = slot < 0
            count = int(new.sum())
            ids = np.arange(vertex_count, vertex_count + count, dtype=np.int64)
            slot = slot.copy()
            slot[new] = ids
            index[grids[0], grids[1], grids[2]] = slot
            coords = np.stack([g[grids[0]], g[grids[1]], g[grids[2]]], axis=-1)
            chunks.append(coords[new])
            vertex_count += count
            q00, q10, q11, q01 = slot[:-1, :-1].ravel(), slot[1:, :-1].ravel(), slot[1:, 1:].ravel(), slot[:-1, 1:].ravel()
            if sign > 0:  # (u, v) cyclic after axis -> e_u x e_v points outward
                tris.append(np.stack([q00, q10, q11], axis=1))
                tris.append(np.stack([q00, q11, q01], axis=1))
            else:
                tris.append(np.stack([q00, q01, q11], axis=1))
                tris.append(np.stack([q00, q11, q10], axis=1))
    return np.concatenate(chunks, axis=0), np.concatenate(tris, axis=0)


def superellipsoid(c, axes, exponent):
    """Radial projection of cube points onto |x/a|^p + |y/b|^p + |z/c|^p = 1 plus outward normals."""
    d = c / np.linalg.norm(c, axis=1, keepdims=True)
    ax = np.asarray(axes, dtype=np.float64)
    t = (np.abs(c / ax) ** exponent).sum(axis=1) ** (-1.0 / exponent)
    p0 = c * t[:, None]
    grad = np.sign(p0) * (np.abs(p0 / ax) ** (exponent - 1.0)) / ax
    n0 = grad / np.linalg.norm(grad, axis=1, keepdims=True)
    return p0, n0, d


def _rotate_about_axis(points, axis, angle):
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    c, s = math.cos(angle), math.sin(angle)
    return points * c + np.cross(axis, points) * s + np.outer(points @ axis, axis) * (1.0 - c)


def facet_planes(cfg, axes, exponent, seed):
    """Deterministic Fibonacci-distributed fracture planes clipping the base solid."""
    rng = np.random.default_rng(seed + cfg["seed_offset"])
    count = cfg["count"]
    k = np.arange(count, dtype=np.float64) + 0.5
    polar = np.arccos(1.0 - 2.0 * k / count)
    azimuth = math.pi * (1.0 + math.sqrt(5.0)) * k
    normals = np.stack([np.cos(azimuth) * np.sin(polar), np.sin(azimuth) * np.sin(polar), np.cos(polar)], axis=1)
    normals = _rotate_about_axis(normals, (0.31, 0.83, 0.46), 0.37)
    # Stratified depth factors so big chips and barely-touching planes are well mixed.
    bins = (np.arange(count, dtype=np.float64) + rng.uniform(0.05, 0.95, count)) / count
    order = rng.permutation(count)
    factors = cfg["min_factor"] + (cfg["max_factor"] - cfg["min_factor"]) * bins
    normals = _rotate_about_axis(normals[order], (0.12, 0.27, 0.95), rng.uniform(-0.35, 0.35))
    ax = np.asarray(axes, dtype=np.float64)
    base_r = (np.abs(normals / ax) ** exponent).sum(axis=1) ** (-1.0 / exponent)
    supports = base_r * factors
    planes = [(normals[i], float(supports[i])) for i in range(count)]
    # A broad, slightly tilted base plane flattens the underside so the stone sits convincingly.
    base_n = np.array([0.035, -0.02, -1.0])
    base_n = base_n / np.linalg.norm(base_n)
    base_r_bottom = (np.abs(base_n / ax) ** exponent).sum() ** (-1.0 / exponent)
    planes.append((base_n, float(cfg["bottom_factor"] * base_r_bottom)))
    return planes


def _fbm_mask(p, seed, octaves=2):
    """fbm remapped to a 0-centred, unit-ish spread mask (~std 0.75 + 0.5)."""
    return fbm(p, seed, octaves) * 6.0 + 0.5


def build_highpoly(seed=None, n=None, verbose=False):
    seed = C.SEED if seed is None else int(seed)
    n = C.CUBE_N if n is None else int(n)
    t0 = time.time()
    cube, tris = cube_sphere_topology(n)
    p0, n0, d = superellipsoid(cube, C.BASE_AXES, C.BASE_EXPONENT)
    if verbose:
        print(f"topology: {len(cube)} verts, {len(tris)} tris ({time.time() - t0:.1f}s)", flush=True)

    # ---- 1. macro lumps along the base normal: broad asymmetric boulder silhouette
    mc = C.MACRO
    lump = fbm(p0 * mc["freq"] + np.array([0.37, -0.81, 0.53]), seed + mc["seed_offset"], mc["octaves"], mc["lacunarity"], mc["gain"])
    macro = mc["normal_amp"] * lump * 2.0
    mm = C.MACRO_MEDIUM
    lump2 = mm["amp"] * 2.0 * fbm(p0 * mm["freq"] + np.array([-1.42, 0.63, 2.15]), seed + mm["seed_offset"], mm["octaves"], gain=mm["gain"])
    p1 = p0 + n0 * (macro + lump2)[:, None]
    if verbose:
        print(f"macro: range {macro.min():+.3f}..{macro.max():+.3f} m, medium {lump2.min():+.3f}..{lump2.max():+.3f} m ({time.time() - t0:.1f}s)", flush=True)

    # ---- 2. planar fracture clipping (ray radius = min(surface radius, plane intersection radius))
    planes = facet_planes(C.FACET_PLANES, C.BASE_AXES, C.BASE_EXPONENT, seed)
    rad = p1 / np.linalg.norm(p1, axis=1, keepdims=True)
    radius = np.linalg.norm(p1, axis=1)
    radius_unclipped = radius.copy()
    for normal, support in planes:
        denom = rad @ normal
        with np.errstate(divide="ignore", invalid="ignore"):
            hit = np.where(denom > 0.08, support / denom, np.inf)
        radius = np.minimum(radius, hit)
    clipped = radius < radius_unclipped - 1e-12
    p2 = rad * radius[:, None]
    if verbose:
        print(f"planes: {len(planes)} planes, {clipped.mean() * 100:.1f}% of verts clipped, max cut {1000 * (radius_unclipped - radius).max():.0f} mm ({time.time() - t0:.1f}s)", flush=True)

    # ---- 3. post-clip displacement layers along the radial direction of the clipped solid
    cart = p2 / radius[:, None]
    disp = np.zeros(len(p2), dtype=np.float64)
    layers = {}

    # domain warp for cracks / ridges
    wc = C.WARP
    warped = p2 + wc["amp"] * vector_noise(p2 * wc["freq"] + np.array([2.1, -1.3, 0.7]), seed + wc["seed_offset"])

    mrough = C.MEDIUM_ROUGH
    medium_rough = mrough["amp"] * 2.0 * fbm(p2 * mrough["freq"] + np.array([0.9, 1.8, -2.6]), seed + mrough["seed_offset"], mrough["octaves"], gain=mrough["gain"])
    disp += medium_rough
    layers["medium_rough"] = [float(medium_rough.min()), float(medium_rough.max())]

    mrc = C.MEDIUM_RIDGED
    ridges = mrc["amp"] * ridged(p2 * mrc["freq"] + np.array([1.3, 2.7, -0.4]), seed + mrc["seed_offset"], mrc["octaves"], gain=mrc["gain"])
    disp += ridges
    layers["medium_ridged"] = [float(ridges.min()), float(ridges.max())]

    cc = C.MAJOR_CRACKS
    f1, f2, _, _ = voronoi(warped * cc["scale"] + np.array([4.2, 1.9, -3.3]), seed + cc["seed_offset"], jitter=1.0)
    gap = f2 - f1
    groove = (1.0 - smoothstep(0.0, cc["width"], gap)) ** 1.55
    fade = smoothstep(cc["fade_lo"], cc["fade_hi"], _fbm_mask(p2 * cc["fade_freq"] + np.array([-0.8, 1.1, 2.4]), seed + cc["seed_offset"] + 17))
    major = -cc["depth"] * groove * fade
    disp += major
    layers["major_cracks"] = [float(major.min()), float(major.max())]

    c2 = C.MINOR_CRACKS
    warped2 = p2 + c2["warp"] * vector_noise(p2 * (c2["scale"] * 0.85) + np.array([-3.1, 0.4, 1.7]), seed + c2["seed_offset"] + 5)
    f1b, f2b, cellb, _ = voronoi(warped2 * c2["scale"] + np.array([0.6, -2.2, 3.1]), seed + c2["seed_offset"], jitter=c2["jitter"])
    gapb = f2b - f1b
    grooveb = (1.0 - smoothstep(0.0, c2["width"], gapb)) ** 1.5
    fadeb = smoothstep(c2["fade_lo"], c2["fade_hi"], _fbm_mask(p2 * c2["fade_freq"] + np.array([2.9, 0.6, -1.4]), seed + c2["seed_offset"] + 29))
    cell_offset = (cell_uniform(cellb, 77) - 0.5) * 2.0 * smoothstep(0.0, 0.11, gapb)
    minor = (c2["step"] * cell_offset - c2["depth"] * grooveb) * fadeb
    disp += minor
    layers["minor_cracks_and_chips"] = [float(minor.min()), float(minor.max())]

    pc = C.PITS
    f1c, _, cellc, _ = voronoi(p2 * pc["scale"] + np.array([1.1, 3.4, -0.9]), seed + pc["seed_offset"], jitter=1.0)
    pit_r = pc["radius"] + 0.09 * (cell_uniform(cellc, 91) - 0.5)
    pit = smoothstep(pit_r, 0.02, f1c) ** 1.15
    pit_mask = smoothstep(pc["mask_lo"], pc["mask_hi"], _fbm_mask(p2 * pc["mask_freq"] + np.array([-2.3, 0.9, 1.6]), seed + pc["seed_offset"] + 13))
    pits = -pc["depth"] * pit * pit_mask
    disp += pits
    layers["pits"] = [float(pits.min()), float(pits.max())]

    mp = C.MICRO_PITS
    f1d, _, celld, _ = voronoi(p2 * mp["scale"] + np.array([-1.6, 2.2, 0.3]), seed + mp["seed_offset"], jitter=1.0)
    pit_d = smoothstep(mp["radius"] + 0.08 * (cell_uniform(celld, 53) - 0.5), 0.03, f1d) ** 1.1
    pit_mask_d = smoothstep(mp["mask_lo"], mp["mask_hi"], _fbm_mask(p2 * 3.1 + np.array([0.7, -1.8, 2.9]), seed + mp["seed_offset"] + 41))
    micro_pits = -mp["depth"] * pit_d * pit_mask_d
    disp += micro_pits
    layers["micro_pits"] = [float(micro_pits.min()), float(micro_pits.max())]

    fr = C.FINE_ROUGH
    fine_rough = fr["amp"] * 2.0 * fbm(p2 * fr["freq"] + np.array([-1.1, 0.5, 2.4]), seed + fr["seed_offset"], fr["octaves"], gain=fr["gain"])
    disp += fine_rough
    layers["fine_rough"] = [float(fine_rough.min()), float(fine_rough.max())]

    gc = C.GRAIN
    grain = gc["amp"] * fbm(p2 * gc["freq"] + np.array([1.9, -0.2, 0.8]), seed + gc["seed_offset"], gc["octaves"], gain=gc["gain"]) * 1.8
    grain_fine = C.GRAIN_FINE["amp"] * gradient_noise(p2 * C.GRAIN_FINE["freq"] + np.array([-0.4, 1.7, 2.1]), seed + C.GRAIN_FINE["seed_offset"]) * 1.8
    disp += grain + grain_fine
    layers["grain"] = [float((grain + grain_fine).min()), float((grain + grain_fine).max())]
    if verbose:
        print(f"layers done ({time.time() - t0:.1f}s)", flush=True)

    p3 = p2 + cart * disp[:, None]

    # ---- 4. exact AABB normalisation: 2.0 x 1.5 x 1.2 m centred on the origin
    raw_min = p3.min(axis=0)
    raw_max = p3.max(axis=0)
    raw_size = raw_max - raw_min
    target = np.asarray(C.TARGET_SIZE, dtype=np.float64)
    scale = target / raw_size
    centre = 0.5 * (raw_min + raw_max)
    verts = (p3 - centre) * scale
    if verbose:
        print(f"raw AABB {np.round(raw_size, 4).tolist()} -> scale {np.round(scale, 5).tolist()} ({time.time() - t0:.1f}s)", flush=True)

    info = {
        "cube_n": n,
        "topology": {"vertices": int(len(verts)), "triangles": int(len(tris)), "edges": int(3 * len(tris) // 2)},
        "base_axes_m": list(C.BASE_AXES),
        "base_exponent": C.BASE_EXPONENT,
        "macro_displacement_m": [float((macro + lump2).min()), float((macro + lump2).max())],
        "macro_normal_amplitude_m": mc["normal_amp"],
        "macro_medium_amplitude_m": mm["amp"],
        "facet_planes": {
            "count": len(planes),
            "clipped_vertex_fraction": float(clipped.mean()),
            "max_cut_m": float((radius_unclipped - radius).max()),
            "mean_cut_on_clipped_m": float((radius_unclipped - radius)[clipped].mean()),
            "factors": [float(pl[1] / ((abs(pl[0][0] / C.BASE_AXES[0]) ** C.BASE_EXPONENT + abs(pl[0][1] / C.BASE_AXES[1]) ** C.BASE_EXPONENT + abs(pl[0][2] / C.BASE_AXES[2]) ** C.BASE_EXPONENT) ** (-1.0 / C.BASE_EXPONENT))) for pl in planes],
        },
        "layers_m": layers,
        "raw_aabb_size_m": [float(v) for v in raw_size],
        "raw_aabb_centre_m": [float(v) for v in centre],
        "aabb_normalise_scale": [float(v) for v in scale],
        "final_aabb_min_m": [float(v) for v in verts.min(axis=0)],
        "final_aabb_max_m": [float(v) for v in verts.max(axis=0)],
        "final_size_m": [float(v) for v in (verts.max(axis=0) - verts.min(axis=0))],
        "seconds": time.time() - t0,
    }
    return verts.astype(np.float32), tris.astype(np.int32), info


def mesh_topology_stats(verts, tris):
    """Quick pure-numpy closed-manifold summary for the generated arrays."""
    edges = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]], axis=0)
    edges = np.sort(edges, axis=1)
    key = edges[:, 0].astype(np.int64) * len(verts) + edges[:, 1]
    _, counts = np.unique(key, return_counts=True)
    tri = verts[tris]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    volume = float(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0)
    return {
        "edges": int(len(counts)),
        "edges_not_shared_by_two": int((counts != 2).sum()),
        "min_triangle_area_m2": float(area.min()),
        "max_triangle_area_m2": float(area.max()),
        "median_triangle_area_m2": float(np.median(area)),
        "zero_area_triangles": int((area < 1e-12).sum()),
        "signed_volume_m3": volume,
    }


if __name__ == "__main__":
    v, t, info = build_highpoly(verbose=True)
    print("INFO", {k: info[k] for k in ("topology", "raw_aabb_size_m", "aabb_normalise_scale", "final_size_m", "final_aabb_min_m", "final_aabb_max_m")})
    print("LAYERS", info["layers_m"])
    print("TOPO", mesh_topology_stats(v.astype(np.float64), t))
    sys.exit(0)
