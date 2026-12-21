"""Build the Fuzzy Tennis project: scene.blend from factory startup.

Run: Blender -b --factory-startup --python scripts/build_tennis_ball.py

Everything is generated procedurally and deterministically from SEED:
  - 65.0 mm felt core sphere (UV sphere with the `seam_density_mask` vertex group)
  - 3.0 mm curved white rubber/cloth seam band on the analytic tennis-ball curve
  - 32,000 real Blender hair curves (bpy.types.Curves) rooted on the core, screened
    by the seam density mask, with 0.60-1.20 mm arc lengths, tangent lean, curl,
    taper and per-strand optic yellow-green colour
  - blue court studio cyclorama, four area lights, cameras, Cycles settings
"""
import hashlib
import json
import math
import os
import time

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
os.makedirs(ASSETS, exist_ok=True)

# --------------------------------------------------------------------------- parameters
SEED = 20260621
N_STRANDS = 32000
N_CANDIDATES_PER_CHUNK = 8192
TARGET_COUNT = N_STRANDS
PTS = 6
R_SKIN = 0.0325          # felt core radius: 65.0 mm diameter
R_ENV = 0.0335           # overall envelope radius including fuzz: 67.0 mm diameter
BALL_Z = R_ENV           # ball centre height above the studio floor (z = 0)
HAIR_MIN = 0.0006        # m
HAIR_MAX = 0.0012        # m
SEAM_WIDTH = 0.003       # m, geodesic width across the spherical surface
SEAM_HALF = SEAM_WIDTH * 0.5
SEAM_CROWN = 0.00016     # m above the felt core at the seam centre line
SEAM_SEGS = 640
SEAM_CROSS = 12          # cross segments -> 13 vertices across the band
SEAM_SAMPLES_FINE = 2880
MASK_CLEARANCE = 0.00035  # zero-density margin outside each seam edge
MASK_FADE = 0.00050       # smoothstep fade from 0 to full density
MASK_ZERO = SEAM_HALF + MASK_CLEARANCE          # 0.00185 m arc half-width of zero density
MASK_ONE = MASK_ZERO + MASK_FADE                # 0.00235 m arc half-width at full density
ALPHA_MAX = math.radians(40.0)
CURL_MAX = math.radians(24.0)
FRINGE_REACH = 0.0014    # m beyond MASK_ZERO over which strands lean away from the seam
ROOT_RADIUS_MIN = 0.000080
ROOT_RADIUS_MAX = 0.000117
TAPER = np.array([1.0, 0.95, 0.88, 0.80, 0.70, 0.58], dtype=np.float64)

CORE_SEGMENTS, CORE_RINGS = 240, 120
CORE_MASK_THRESHOLD = 1e-6


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def hex_to_linear(h):
    h = h.lstrip("#")
    rgb = np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0
    return srgb_to_linear(rgb)


# --------------------------------------------------------------------------- seam curve
def seam_unit(t):
    """Analytic tennis-ball seam on the unit sphere (rational sextic, D2 symmetric).

    (x, y, z) = (3 cos t + cos 3t, 3 sin t - sin 3t, 2 sqrt(3) sin 2t) / 4
    Lies exactly on |r| = 1 and is a smooth simple closed curve dividing the
    sphere into two congruent halves.
    """
    t = np.asarray(t, dtype=np.float64)
    x = (3.0 * np.cos(t) + np.cos(3.0 * t)) * 0.25
    y = (3.0 * np.sin(t) - np.sin(3.0 * t)) * 0.25
    z = (math.sqrt(3.0) * 0.5) * np.sin(2.0 * t)
    return np.stack([x, y, z], axis=-1)


def seam_tangent_unit(t):
    t = np.asarray(t, dtype=np.float64)
    dx = (-3.0 * np.sin(t) - 3.0 * np.sin(3.0 * t)) * 0.25
    dy = (3.0 * np.cos(t) - 3.0 * np.cos(3.0 * t)) * 0.25
    dz = math.sqrt(3.0) * np.cos(2.0 * t)
    v = np.stack([dx, dy, dz], axis=-1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


FINE_T = np.arange(SEAM_SAMPLES_FINE) * (2.0 * math.pi / SEAM_SAMPLES_FINE)
FINE_SEAM = seam_unit(FINE_T)
COARSE_STRIDE = 8
COARSE_SEAM = FINE_SEAM[::COARSE_STRIDE]
COARSE_N = len(COARSE_SEAM)
FINE_N = SEAM_SAMPLES_FINE
REFINE_BACK = 5
REFINE_FWD = 9


def seam_nearest(u):
    """For unit vectors u (N,3): (arc distance m to the seam centre line, index of nearest fine sample, nearest seam point)."""
    u = np.asarray(u, dtype=np.float64)
    n = len(u)
    best_idx = np.empty(n, dtype=np.int64)
    best_chord = np.empty(n, dtype=np.float64)
    step = 4096
    for i in range(0, n, step):
        a = u[i:i + step]
        # squared chord distance to coarse samples
        d2 = ((a[:, None, :] - COARSE_SEAM[None, :, :]) ** 2).sum(axis=-1)
        k = np.argmin(d2, axis=1)
        lo = k * COARSE_STRIDE - REFINE_BACK
        offs = np.arange(-REFINE_BACK, REFINE_FWD + 1)
        cand = (lo[:, None] + offs[None, :]) % FINE_N
        diff = a[:, None, :] - FINE_SEAM[cand]
        c2 = (diff ** 2).sum(axis=-1)
        j = np.argmin(c2, axis=1)
        rows = np.arange(len(a))
        best_idx[i:i + step] = cand[rows, j]
        best_chord[i:i + step] = np.sqrt(np.maximum(c2[rows, j], 0.0))
    chord = np.clip(best_chord, 0.0, 2.0)
    angle = 2.0 * np.arcsin(chord * 0.5)          # great-circle angle (rad)
    arc = R_SKIN * angle
    return arc, best_idx, FINE_SEAM[best_idx]


def density_mask_from_arc(d):
    """Density mask: 0 in the seam + clearance band, smoothstep fade, 1 on open felt."""
    t = np.clip((d - MASK_ZERO) / (MASK_ONE - MASK_ZERO), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# --------------------------------------------------------------------------- fuzz generation
COLOR_TONES = [
    # (root hex, tip hex) ordered green-lime -> optic yellow-green -> lemon; strands blend along this ramp
    ("#8FCB06", "#C6F41C"),
    ("#A6D80A", "#DBFF24"),
    ("#C2E20C", "#F0FF3C"),
    ("#D8EC14", "#FAFF5C"),
]


def generate_fuzz():
    rng = np.random.default_rng(SEED)
    accepted_u, accepted_d, accepted_near = [], [], []
    have = 0
    draws = 0
    while have < N_STRANDS:
        cand = rng.normal(size=(N_CANDIDATES_PER_CHUNK, 3))
        cand /= np.linalg.norm(cand, axis=1, keepdims=True)
        d, idx, near = seam_nearest(cand)
        m = density_mask_from_arc(d)
        accept = rng.random(N_CANDIDATES_PER_CHUNK) < m
        draws += N_CANDIDATES_PER_CHUNK
        take = int(accept.sum())
        need = N_STRANDS - have
        sel = np.flatnonzero(accept)[:need]
        accepted_u.append(cand[sel])
        accepted_d.append(d[sel])
        accepted_near.append(near[sel])
        have += len(sel)
    u = np.concatenate(accepted_u, axis=0)
    d_root = np.concatenate(accepted_d, axis=0)
    near = np.concatenate(accepted_near, axis=0)
    N = len(u)
    print(f"[fuzz] draws={draws} accepted={N} acceptance={N / draws:.4f}")

    # lengths: stratified uniform over [HAIR_MIN, HAIR_MAX] for full coverage of the range
    strata = (np.arange(N) + rng.random(N)) / N
    rng.shuffle(strata)
    L = HAIR_MIN + (HAIR_MAX - HAIR_MIN) * strata

    # tangent frames
    r = rng.normal(size=(N, 3))
    t1 = r - (r * u).sum(axis=1, keepdims=True) * u
    t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
    t2 = np.cross(u, t1)

    # away-from-seam tangent direction (root minus nearest seam point) for the fringe bias
    away = R_SKIN * u - near
    away = away - (away * u).sum(axis=1, keepdims=True) * u
    away_n = np.linalg.norm(away, axis=1, keepdims=True)
    away = np.where(away_n > 1e-9, away / np.maximum(away_n, 1e-12), t1)
    fringe = np.clip(1.0 - (d_root - MASK_ZERO) / FRINGE_REACH, 0.0, 1.0)
    fringe = fringe * fringe * (3.0 - 2.0 * fringe)

    phi = rng.random(N) * (2.0 * math.pi)
    lean = np.cos(phi)[:, None] * t1 + np.sin(phi)[:, None] * t2
    # keep the random lean component orthogonal to the away gradient so blending is clean
    lean = lean - (lean * away).sum(axis=1, keepdims=True) * away
    ln = np.linalg.norm(lean, axis=1, keepdims=True)
    lean = np.where(ln > 1e-9, lean / np.maximum(ln, 1e-12), t1)
    # fringe: rotate the lean azimuth toward the away gradient (never fully removes random lean)
    w_away = fringe * 0.88
    lean = (1.0 - w_away)[:, None] * lean + w_away[:, None] * away
    lean /= np.linalg.norm(lean, axis=1, keepdims=True)

    # tilt from the surface normal: skewed to moderate angles, then floored where needed so the
    # tip never crosses the 67.0 mm envelope: radial advance = L cos(alpha0) sinc(curl) <= H_MAX
    alpha_nom = ALPHA_MAX * np.power(rng.random(N), 1.15)
    curl = CURL_MAX * (2.0 * rng.random(N) - 1.0)
    sinc_curl = np.where(np.abs(curl) < 1e-9, 1.0, np.sin(curl) / np.where(np.abs(curl) < 1e-9, 1.0, curl))
    # tip radius^2 = R_SKIN^2 + 2 R_SKIN L sinc cos(alpha0) + (L sinc)^2 <= R_ENV^2
    reach = L * sinc_curl
    r_limit = R_ENV - 4e-6          # 4 um construction margin so no tip crosses 33.500 mm
    cos_limit = (r_limit ** 2 - R_SKIN ** 2 - reach ** 2) / (2.0 * R_SKIN * reach)
    alpha_min = np.arccos(np.clip(cos_limit, -1.0, 1.0))   # 0 when the strand already fits under the envelope
    alpha0 = np.maximum(alpha_nom, alpha_min)
    limited = int((alpha_min > alpha_nom).sum())

    ds = 1.0 / (PTS - 1)
    s_nodes = np.linspace(0.0, 1.0, PTS)
    h = np.zeros((N, PTS), dtype=np.float64)
    g = np.zeros((N, PTS), dtype=np.float64)
    for j in range(1, PTS):
        s_mid = 0.5 * (s_nodes[j - 1] + s_nodes[j])
        theta = alpha0 + curl * (2.0 * s_mid - 1.0)   # tilt sweeps alpha0 +- curl around the strand's mid-point
        h[:, j] = h[:, j - 1] + L * ds * np.cos(theta)
        g[:, j] = g[:, j - 1] + L * ds * np.sin(theta)
    pts = (u[:, None, :] * (R_SKIN + h[..., None])
           + lean[:, None, :] * g[..., None])
    # every step advances radially with |alpha(s)| < 90 deg, so h(s) is monotone and the tip is
    # the farthest point: the envelope is respected by construction, with no clamp shortening
    rad = np.linalg.norm(pts, axis=-1)

    # measure true polyline arc lengths
    seg = np.diff(pts, axis=1)
    strand_len = np.linalg.norm(seg, axis=-1).sum(axis=1)
    seg_dir = seg / np.maximum(np.linalg.norm(seg, axis=-1, keepdims=True), 1e-12)
    tip_radial = np.linalg.norm(pts[:, -1, :], axis=1)

    # radii (m) along each strand
    r_root = ROOT_RADIUS_MIN + (ROOT_RADIUS_MAX - ROOT_RADIUS_MIN) * rng.random(N)
    radii = r_root[:, None] * TAPER[None, :]

    # colours: linear RGB per point, root -> tip gradient + per-strand tone/value jitter
    roots = np.array([hex_to_linear(c[0]) for c in COLOR_TONES])
    tips = np.array([hex_to_linear(c[1]) for c in COLOR_TONES])
    # continuous blend across the four palette tones so every strand gets its own hue, then a
    # smooth root -> tip lightening and an independent per-strand value jitter
    tone_pos = rng.random(N) * (len(COLOR_TONES) - 1)
    tone_i = np.minimum(tone_pos.astype(np.int64), len(COLOR_TONES) - 2)
    tone_f = (tone_pos - tone_i)[:, None]
    root_col = roots[tone_i] * (1.0 - tone_f) + roots[tone_i + 1] * tone_f
    tip_col = tips[tone_i] * (1.0 - tone_f) + tips[tone_i + 1] * tone_f
    jitter_val = 0.89 + 0.20 * rng.random(N)                    # +-9% strand brightness
    tip_reach = 0.86 + 0.16 * rng.random(N)                     # some tips stay deeper, some reach lemon
    tip_col = root_col + (tip_col - root_col) * tip_reach[:, None]
    g_mix = np.power(s_nodes, 0.85)                              # faster brightening near the root
    col = root_col[:, None, :] * (1.0 - g_mix[None, :, None]) + tip_col[:, None, :] * g_mix[None, :, None]
    col *= jitter_val[:, None, None]
    col = np.clip(col, 0.0, 1.0)
    # linear -> curve attribute stores linear RGBA
    col_rgba = np.concatenate([col, np.ones((N, PTS, 1))], axis=-1)

    data = {
        "u": u, "pts": pts, "col_rgba": col_rgba, "radii": radii, "len": strand_len,
        "d_root": d_root, "limited": limited, "rng": rng, "seg_dir": seg_dir, "alpha0": alpha0, "curl": curl,
        "tip_radial": tip_radial, "draws": draws, "near": near,
    }
    return data


# --------------------------------------------------------------------------- blender helpers
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "FuzzyTennis"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    return scene


def new_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def make_smooth(obj):
    for p in obj.data.polygons:
        p.use_smooth = True


# --------------------------------------------------------------------------- collections, core
def build_core(col):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=CORE_SEGMENTS, ring_count=CORE_RINGS,
                                         radius=R_SKIN, calc_uvs=True, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = "TennisBall_Core"
    obj.data.name = "TennisBall_CoreMesh"
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    obj.location = (0.0, 0.0, BALL_Z)
    make_smooth(obj)

    me = obj.data
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    dirs = co / np.linalg.norm(co, axis=1, keepdims=True)
    d, _, _ = seam_nearest(dirs)
    masks = density_mask_from_arc(d)

    vg = obj.vertex_groups.new(name="seam_density_mask")
    # group vertices by quantised weight to keep the add() calls to a few hundred
    quant = np.round(masks, 4)
    for w in np.unique(quant):
        idx = np.flatnonzero(quant == w).tolist()
        vg.add(idx, float(w), "REPLACE")

    a_d = me.attributes.new("seam_distance_m", "FLOAT", "POINT")
    a_d.data.foreach_set("value", d.astype(np.float32))
    a_m = me.attributes.new("seam_density_mask", "FLOAT", "POINT")
    a_m.data.foreach_set("value", masks.astype(np.float32))
    obj["role"] = "felt core sphere (65.0 mm) carrying the seam density mask"
    obj["core_diameter_m"] = 2.0 * R_SKIN
    obj["mask_zero_fraction_of_verts"] = float((masks <= CORE_MASK_THRESHOLD).mean())
    return obj, d, masks


# --------------------------------------------------------------------------- hair curves
def build_fuzz_object(col, f):
    t0 = time.time()
    N = len(f["u"])
    hc = bpy.data.hair_curves.new("TennisBall_FuzzCurves")
    hc.add_curves([PTS] * N)
    try:
        hc.set_types(type="POLY", indices=np.arange(N, dtype=np.int32))
    except TypeError:
        hc.set_types(type="POLY", indices=np.arange(N).tolist())
    pos_attr = hc.attributes["position"]
    pos_attr.data.foreach_set("vector", f["pts"].astype(np.float32).ravel())
    rad_attr = hc.attributes.get("radius") or hc.attributes.new("radius", "FLOAT", "POINT")
    rad_attr.data.foreach_set("value", f["radii"].astype(np.float32).ravel())
    col_attr = hc.attributes.get("fuzz_color") or hc.attributes.new("fuzz_color", "FLOAT_COLOR", "POINT")
    col_attr.data.foreach_set("color", f["col_rgba"].astype(np.float32).ravel())
    # per-curve tint (average of root/tip) for easy inspection
    curve_col = hc.attributes.new("fuzz_tint", "FLOAT_COLOR", "CURVE")
    tint = (f["col_rgba"][:, 0, :] * 0.45 + f["col_rgba"][:, -1, :] * 0.55)
    curve_col.data.foreach_set("color", tint.astype(np.float32).ravel())

    obj = bpy.data.objects.new("TennisBall_Fuzz", hc)
    col.objects.link(obj)
    obj.location = (0.0, 0.0, BALL_Z)
    digest = hashlib.sha256(
        f["pts"].astype("<f4").tobytes() + f["radii"].astype("<f4").tobytes()
        + f["col_rgba"].astype("<f4").tobytes()
    ).hexdigest()
    obj["seed"] = SEED
    obj["generator"] = "numpy PCG64 default_rng(SEED); rejection-sampled on the seam density mask"
    obj["target_strand_count"] = N_STRANDS
    obj["points_per_strand"] = PTS
    obj["hair_min_m"] = HAIR_MIN
    obj["hair_max_m"] = HAIR_MAX
    obj["skin_radius_m"] = R_SKIN
    obj["envelope_radius_m"] = R_ENV
    obj["geometry_sha256"] = digest
    print(f"[fuzz] hair curves object built in {time.time() - t0:.1f}s sha={digest[:16]}")
    return obj, digest


# --------------------------------------------------------------------------- seam band
def build_seam(col):
    T, C = SEAM_SEGS, SEAM_CROSS
    t = np.arange(T) * (2.0 * math.pi / T)
    u = seam_unit(t)
    tan = seam_tangent_unit(t)
    side = np.cross(u, tan)
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    delta = SEAM_HALF / R_SKIN
    v = np.linspace(-1.0, 1.0, C + 1)
    profile = np.power(np.clip(1.0 - np.abs(v) ** 5, 0.0, 1.0), 0.85)
    verts = np.empty((T, C + 1, 3), dtype=np.float64)
    for j, (vj, pj) in enumerate(zip(v, profile)):
        ang = vj * delta
        w = np.cos(ang) * u + np.sin(ang) * side
        w /= np.linalg.norm(w, axis=1, keepdims=True)
        rho = R_SKIN + SEAM_CROWN * pj
        verts[:, j, :] = w * rho
    verts = verts.reshape(-1, 3)

    faces, uv_per_loop = [], []
    for k in range(T):
        k2 = (k + 1) % T
        for j in range(C):
            a = k * (C + 1) + j
            b = k2 * (C + 1) + j
            c_ = k2 * (C + 1) + j + 1
            d_ = k * (C + 1) + j + 1
            faces.append((a, b, c_, d_))
            # u along the seam (arc-normalised), v across the band
            uv_per_loop.extend([(k / T, j / C), ((k + 1) / T, j / C),
                                ((k + 1) / T, (j + 1) / C), (k / T, (j + 1) / C)])
    me = bpy.data.meshes.new("Seam_BandMesh")
    me.from_pydata(verts.tolist(), [], faces)
    me.update()
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", np.asarray(uv_per_loop, dtype=np.float32).ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    # validation
    me.validate(verbose=False)
    me.update()
    obj = bpy.data.objects.new("Seam_Band", me)
    col.objects.link(obj)
    obj.location = (0.0, 0.0, BALL_Z)

    # measured seam length / band area from the analytic curve
    fine = seam_unit(FINE_T) * R_SKIN
    length = float(np.linalg.norm(np.diff(np.vstack([fine, fine[:1]]), axis=0), axis=1).sum())
    obj["seam_width_m"] = SEAM_WIDTH
    obj["seam_half_width_arc_m"] = SEAM_HALF
    obj["crown_height_m"] = SEAM_CROWN
    obj["seam_length_m"] = length
    obj["seam_parameters"] = "(3cos t + cos 3t, 3sin t - sin 3t, 2 sqrt3 sin 2t)/4 on the unit sphere, scaled to R_SKIN"
    print(f"[seam] band {len(me.vertices)} verts {len(me.polygons)} quads, centre-line length {length * 1000:.2f} mm")
    return obj, length


# --------------------------------------------------------------------------- materials
def new_material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return mat, nt


def build_materials():
    mats = {}

    # --- felt core (mostly covered): deep optic yellow-green with a napped noise bump
    mat, nt = new_material("Core_FeltUndercoat")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*hex_to_linear("#9CC80E"), 1.0)
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Sheen Weight"].default_value = 0.35
    bsdf.inputs["Sheen Roughness"].default_value = 0.6
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 520.0
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = (*hex_to_linear("#82AE0A"), 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (*hex_to_linear("#ABD412"), 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.00025
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["core"] = mat

    # --- fuzz: Principled Hair (Chiang, direct colour) + faint emission for the fluorescent lift
    mat, nt = new_material("Fuzz_OpticYellow")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "fuzz_color"
    attr.attribute_type = "GEOMETRY"
    hair = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    hair.model = "CHIANG"
    hair.parametrization = "COLOR"
    hair.inputs["Roughness"].default_value = 0.48
    hair.inputs["Radial Roughness"].default_value = 0.60
    hair.inputs["Coat"].default_value = 0.05
    hair.inputs["IOR"].default_value = 1.55
    hair.inputs["Random Roughness"].default_value = 0.25
    nt.links.new(attr.outputs["Color"], hair.inputs["Color"])
    # a touch of diffuse scattering gives the felt its matte body
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Roughness"].default_value = 0.8
    nt.links.new(attr.outputs["Color"], diff.inputs["Color"])
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.22
    nt.links.new(hair.outputs["BSDF"], mix.inputs[1])
    nt.links.new(diff.outputs["BSDF"], mix.inputs[2])
    add = nt.nodes.new("ShaderNodeAddShader")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 0.04
    nt.links.new(attr.outputs["Color"], em.inputs["Color"])
    nt.links.new(mix.outputs["Shader"], add.inputs[0])
    nt.links.new(em.outputs["Emission"], add.inputs[1])
    nt.links.new(add.outputs["Shader"], out.inputs["Surface"])
    mats["fuzz"] = mat

    # --- seam: warm white cloth with a fine felted bump and soft colour drift
    mat, nt = new_material("Seam_WhiteCloth")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.82
    bsdf.inputs["Sheen Weight"].default_value = 0.45
    bsdf.inputs["Sheen Roughness"].default_value = 0.5
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / 0.0055, 1.0 / 0.0030, 1.0)   # fibre-scale UVs
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    # woven cross-hatch: two rotated wave bands
    w1 = nt.nodes.new("ShaderNodeTexWave")
    w1.wave_type = "BANDS"
    w1.bands_direction = "X"
    w1.wave_profile = "SIN"
    w1.inputs["Scale"].default_value = 5.0
    w1.inputs["Distortion"].default_value = 1.6
    w1.inputs["Detail"].default_value = 2.0
    w1.inputs["Detail Scale"].default_value = 1.2
    nt.links.new(mp.outputs["Vector"], w1.inputs["Vector"])
    w2 = nt.nodes.new("ShaderNodeTexWave")
    w2.wave_type = "BANDS"
    w2.bands_direction = "Y"
    w2.wave_profile = "SIN"
    w2.inputs["Scale"].default_value = 7.0
    w2.inputs["Distortion"].default_value = 2.2
    w2.inputs["Detail"].default_value = 2.0
    w2.inputs["Detail Scale"].default_value = 1.5
    nt.links.new(mp.outputs["Vector"], w2.inputs["Vector"])
    weave = nt.nodes.new("ShaderNodeMath")
    weave.operation = "MULTIPLY"
    nt.links.new(w1.outputs["Fac"], weave.inputs[0])
    nt.links.new(w2.outputs["Fac"], weave.inputs[1])
    grain = nt.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 2.4
    grain.inputs["Detail"].default_value = 3.0
    nt.links.new(mp.outputs["Vector"], grain.inputs["Vector"])
    hsum = nt.nodes.new("ShaderNodeMath")
    hsum.operation = "ADD"
    nt.links.new(weave.outputs["Value"], hsum.inputs[0])
    hsum.inputs[1].default_value = 0.0
    hmix = nt.nodes.new("ShaderNodeMix")
    hmix.data_type = "FLOAT"
    hmix.inputs["Factor"].default_value = 0.45
    nt.links.new(weave.outputs["Value"], hmix.inputs[2])
    nt.links.new(grain.outputs["Fac"], hmix.inputs[3])
    # colour: ivory white drifting to soft grey in the weave hollows
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.18
    ramp.color_ramp.elements[0].color = (*hex_to_linear("#C9C7BE"), 1.0)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (*hex_to_linear("#F4F1E6"), 1.0)
    nt.links.new(hmix.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.42
    bump.inputs["Distance"].default_value = 0.00035
    nt.links.new(hmix.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["seam"] = mat

    # --- studio backdrop: matte court blue with faint speckle and nap
    mat, nt = new_material("Studio_CourtBlue")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Specular IOR Level"].default_value = 0.18
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (3.1, 1.7, 0.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 16.0
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.58
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (*hex_to_linear("#0B2A4C"), 1.0)
    ramp.color_ramp.elements[1].position = 0.74
    ramp.color_ramp.elements[1].color = (*hex_to_linear("#18436F"), 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nap = nt.nodes.new("ShaderNodeTexNoise")
    nap.inputs["Scale"].default_value = 900.0
    nap.inputs["Detail"].default_value = 2.0
    nt.links.new(tc.outputs["Object"], nap.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.0006
    nt.links.new(nap.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["studio"] = mat
    return mats


# --------------------------------------------------------------------------- studio
def aim(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def build_backdrop(col, mat):
    cove_y, cove_r, wall_top, half_x = 0.26, 0.32, 1.9, 2.4
    prof = [(-1.6, 0.0), (cove_y, 0.0)]
    for i in range(1, 25):
        a = (i / 24.0) * (math.pi * 0.5)
        prof.append((cove_y + cove_r * math.sin(a), cove_r * (1.0 - math.cos(a))))
    for i in range(1, 13):
        prof.append((cove_y + cove_r, cove_r + (wall_top - cove_r) * i / 12.0))
    xs = [-half_x, -half_x * 0.5, 0.0, half_x * 0.5, half_x]
    verts, faces = [], []
    for (y, z) in prof:
        for x in xs:
            verts.append((x, y, z))
    nx = len(xs)
    for i in range(len(prof) - 1):
        for j in range(nx - 1):
            a = i * nx + j
            faces.append((a, a + 1, a + nx + 1, a + nx))
    me = bpy.data.meshes.new("Studio_CycloramaMesh")
    me.from_pydata(verts, [], faces)
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    obj = bpy.data.objects.new("Studio_Cyclorama", me)
    col.objects.link(obj)
    me.materials.append(mat)
    return obj


def add_area_light(col, name, loc, target, power, color, size, size_y=None, spread=math.radians(120)):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = power
    ld.color = color
    ld.shape = "RECTANGLE" if size_y else "SQUARE"
    ld.size = size
    if size_y:
        ld.size_y = size_y
    ld.spread = spread
    ob = bpy.data.objects.new(name, ld)
    col.objects.link(ob)
    ob.location = loc
    aim(ob, target)
    return ob


def add_camera(col, name, loc, target, lens, res_x=1600, res_y=1000, exposure=0.0, ortho_scale=None, fstop=None, focus=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = 36.0
    cd.sensor_fit = "HORIZONTAL"
    cd.clip_start = 0.002
    cd.clip_end = 50.0
    if ortho_scale is not None:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    if fstop is not None:
        cd.dof.use_dof = True
        cd.dof.aperture_fstop = fstop
        cd.dof.focus_distance = focus if focus is not None else (Vector(target) - Vector(loc)).length
        cd.dof.aperture_blades = 9
    ob = bpy.data.objects.new(name, cd)
    col.objects.link(ob)
    ob.location = loc
    aim(ob, target)
    ob["res_x"] = int(res_x)
    ob["res_y"] = int(res_y)
    ob["exposure"] = float(exposure)
    return ob


def build_studio(col, mats):
    C = Vector((0.0, 0.0, BALL_Z))
    build_backdrop(col, mats["studio"])

    add_area_light(col, "Light_Key", C + Vector((-0.34, -0.40, 0.42)), C, 8.5, (1.0, 0.955, 0.895),
                   0.36, size_y=0.46, spread=math.radians(110))
    add_area_light(col, "Light_Fill", C + Vector((0.50, -0.34, 0.12)), C, 1.4, (0.70, 0.83, 1.0),
                   0.50, spread=math.radians(140))
    add_area_light(col, "Light_RimRight", C + Vector((0.30, 0.30, 0.24)), C, 5.0, (1.0, 0.94, 0.80),
                   0.07, size_y=0.40, spread=math.radians(90))
    add_area_light(col, "Light_RimLeft", C + Vector((-0.33, 0.24, 0.22)), C, 2.2, (0.86, 0.94, 1.0),
                   0.06, size_y=0.34, spread=math.radians(90))

    # cameras -----------------------------------------------------------------
    # hero: ball left of centre, seam junction facing the lens
    add_camera(col, "Cam_Hero", (0.066, -0.352, 0.1185), (0.0155, 0.0, 0.0315), 90.0, 1600, 1000, exposure=0.0)

    # seam close-up: 105 mm on the upper-front lobe as it sweeps down to the front junction
    t_seam = 4.62
    sp = seam_unit(t_seam) * (R_SKIN + SEAM_CROWN)
    target = Vector((sp[0], sp[1], BALL_Z + sp[2]))
    d_cam = Vector((0.26, -0.92, 0.27)).normalized()
    add_camera(col, "Cam_Seam", target + d_cam * 0.172, target, 98.0, 1600, 1000, exposure=-0.12)

    # fuzz macro: 100 mm grazing view on the upper-left limb against the dark cove,
    # with the rim light glowing through the individual strands
    az = math.radians(-50.0)
    el = math.radians(24.0)
    d_from_ball = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    loc_f = C + d_from_ball * 0.166
    v = (C - loc_f).normalized()
    right = v.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up_o = right.cross(v).normalized()
    limb_dir = (-right * 0.78 + up_o * 0.62).normalized()
    limb = C + limb_dir * (R_SKIN * 1.0)
    add_camera(col, "Cam_Fuzz", loc_f, limb, 100.0, 1600, 1000, exposure=-0.80)

    # back three-quarter: opposite hemisphere, higher camera, shows the other half of the seam
    add_camera(col, "Cam_Back", (-0.165, 0.300, 0.190), (0.0, 0.0, BALL_Z - 0.002), 90.0, 1600, 1000, exposure=-0.05)

    # world -------------------------------------------------------------------
    world = bpy.data.worlds.new("Studio_World")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.009, 0.017, 0.032, 1.0)
    bg.inputs["Strength"].default_value = 0.22
    bpy.context.scene.world = world


def configure_render(scene):
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    cy.samples = 160
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.01
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    cy.max_bounces = 8
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 4
    cy.transmission_bounces = 4
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    try:
        bpy.context.scene.cycles_curves.shape = "RIBBONS"
        bpy.context.scene.cycles_curves.subdivisions = 2
    except Exception as exc:  # pragma: no cover
        print("cycles curves settings:", exc)
    scene.view_settings.view_transform = "Khronos PBR Neutral"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:
        print("view look fallback:", exc)
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.frame_start = 1
    scene.frame_end = 1
    scene.camera = bpy.data.objects["Cam_Hero"]


# --------------------------------------------------------------------------- report
def write_report(f, core_d, core_masks, seam_length, digest, timings):
    N = len(f["u"])
    L = f["len"]
    d = f["d_root"]
    inside = d < SEAM_HALF
    in_zero = d < MASK_ZERO
    rad = np.linalg.norm(f["pts"], axis=-1)
    root_rad = rad[:, 0]
    tip_rad = rad[:, -1]
    max_rad = float(rad.max())
    max_rad_tip = float(tip_rad.max())
    seg_span = np.percentile(tip_rad - root_rad, [5, 50, 95, 99]).tolist() if hasattr(np, "percentile") else []
    tint = (f["col_rgba"][:, 0, :3] * 0.45 + f["col_rgba"][:, -1, :3] * 0.55)
    # linear -> sRGB for reporting
    tint_srgb = np.where(tint <= 0.0031308, tint * 12.92, 1.055 * np.power(np.clip(tint, 0, None), 1 / 2.4) - 0.055)
    mean_srgb = tint_srgb.mean(axis=0) * 255
    root_srgb = np.where(f["col_rgba"][:, 0, :3] <= 0.0031308, f["col_rgba"][:, 0, :3] * 12.92,
                         1.055 * np.power(np.clip(f["col_rgba"][:, 0, :3], 0, None), 1 / 2.4) - 0.055).mean(axis=0) * 255
    tip_srgb_v = np.where(f["col_rgba"][:, -1, :3] <= 0.0031308, f["col_rgba"][:, -1, :3] * 12.92,
                          1.055 * np.power(np.clip(f["col_rgba"][:, -1, :3], 0, None), 1 / 2.4) - 0.055).mean(axis=0) * 255

    # sampled root density inside/outside seam: Monte Carlo of the mask field over the unit sphere
    rng = np.random.default_rng(SEED + 1)
    samp = rng.normal(size=(40000, 3))
    samp /= np.linalg.norm(samp, axis=1, keepdims=True)
    d_s, _, _ = seam_nearest(samp)

    def ml(vals):
        return float(np.mean(vals)) * 100.0      # area percentage of the sphere

    report = {
        "project": "fuzzy-tennis",
        "title": "Fluoro Fuzz",
        "generator": {
            "script": "scripts/build_tennis_ball.py",
            "blender": bpy.app.version_string,
            "seed": SEED,
            "prng": "numpy.random.default_rng(PCG64) for strand data; Python math for geometry",
            "hair_representation": "bpy.types.Curves (Hair Curves object 'TennisBall_Fuzz', POLY type, 6 points per strand)",
            "geometry_sha256": digest,
        },
        "ball": {
            "target_overall_diameter_m": 2.0 * R_ENV,
            "felt_core_diameter_m": 2.0 * R_SKIN,
            "measured_envelope_diameter_m": 2.0 * max_rad,
            "measured_envelope_diameter_max_tip_m": 2.0 * max_rad_tip,
            "core_radius_m": R_SKIN,
            "envelope_radius_m": R_ENV,
            "fuzz_height_mean_m": float((tip_rad - root_rad).mean()),
            "fuzz_height_min_m": float((tip_rad - root_rad).min()),
            "fuzz_height_max_m": float((tip_rad - root_rad).max()),
            "fuzz_height_p05_p50_p95_p99_m": seg_span,
        },
        "strands": {
            "count": int(N),
            "target_count": int(N_STRANDS),
            "points_per_strand": PTS,
            "curve_type": "POLY",
            "length_min_m": float(L.min()),
            "length_max_m": float(L.max()),
            "length_mean_m": float(L.mean()),
            "length_median_m": float(np.median(L)),
            "length_std_m": float(L.std()),
            "length_p05_m": float(np.percentile(L, 5)),
            "length_p95_m": float(np.percentile(L, 95)),
            "target_length_min_m": HAIR_MIN,
            "target_length_max_m": HAIR_MAX,
            "nominal_length_min_m": float(L.min()),
            "root_radius_min_m": float(f["radii"][:, 0].min()),
            "root_radius_max_m": float(f["radii"][:, 0].max()),
            "tip_radius_min_m": float(f["radii"][:, -1].min()),
            "tip_radius_max_m": float(f["radii"][:, -1].max()),
            "taper_profile": TAPER.tolist(),
            "tilt_max_deg": math.degrees(ALPHA_MAX),
            "curl_max_deg": math.degrees(CURL_MAX),
            "strands_flattened_to_respect_envelope": int(f["limited"]),
            "envelope_clamp_shortening": 0,
            "candidates_drawn": int(f["draws"]),
            "candidate_acceptance": float(N / f["draws"]),
        },
        "seam": {
            "width_m": SEAM_WIDTH,
            "half_width_arc_m": SEAM_HALF,
            "crown_height_m": SEAM_CROWN,
            "centre_line_length_m": seam_length,
            "band_surface_area_cm2": seam_length * SEAM_WIDTH * 1e4,
            "spherical_fraction_pct": seam_length * SEAM_WIDTH / (4.0 * math.pi * R_SKIN ** 2) * 100.0,
            "segments_around": SEAM_SEGS,
            "vertices_across": SEAM_CROSS + 1,
            "curve": "(3cos t + cos 3t, 3sin t - sin 3t, 2 sqrt3 sin 2t)/4 on the unit sphere, scaled by the 32.5 mm core radius",
        },
        "density_mask": {
            "vertex_group": "seam_density_mask on TennisBall_Core",
            "role": "screens every candidate root; roots are accepted with probability = mask(p); 0 inside the seam + clearance band",
            "zero_half_width_arc_m": MASK_ZERO,
            "full_half_width_arc_m": MASK_ONE,
            "clearance_beyond_seam_edge_m": MASK_CLEARANCE,
            "fade_width_m": MASK_FADE,
            "mask_zero_area_fraction_pct": ml(d_s < MASK_ZERO),
            "mask_one_area_fraction_pct": ml(d_s >= MASK_ONE),
            "core_vertices": int(len(core_d)),
            "core_vertices_zero_weight": int((core_masks <= 1e-6).sum()),
            "core_mesh_vertex_count": int(len(core_d)),
            "strand_roots_in_zero_mask_band": int(in_zero.sum()),
        },
        "seam_mask_audit": {
            "roots_total": int(N),
            "roots_inside_seam": int(inside.sum()),
            "pct_roots_inside_seam": float(inside.mean() * 100.0),
            "roots_in_zero_density_band": int(in_zero.sum()),
            "pct_roots_in_zero_density_band": float(in_zero.mean() * 100.0),
            "min_root_arc_distance_m": float(d.min()),
            "p10_root_arc_distance_m": float(np.percentile(d, 10)),
            "median_root_arc_distance_m": float(np.median(d)),
            "clearance_min_beyond_seam_edge_m": float(d.min() - SEAM_HALF),
        },
        "colour": {
            "name": "fluorescent optic yellow-green",
            "palette_srgb": [{"root": c[0], "tip": c[1]} for c in COLOR_TONES],
            "mean_root_srgb": [round(float(v), 1) for v in root_srgb],
            "mean_tip_srgb": [round(float(v), 1) for v in tip_srgb_v],
            "mean_strand_srgb": [round(float(v), 1) for v in mean_srgb],
            "mean_fuzz_color_hex": "#%02X%02X%02X" % tuple(int(round(v)) for v in mean_srgb),
        },
        "timings_s": timings,
    }
    with open(os.path.join(ASSETS, "report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    return report


# --------------------------------------------------------------------------- main
def main():
    t_start = time.time()
    scene = reset_scene()

    ball_col = new_collection("TennisBall")
    studio_col = new_collection("Studio")

    timings = {}
    t0 = time.time()
    core_obj, core_d, core_masks = build_core(ball_col)
    timings["core_mask_s"] = round(time.time() - t0, 2)

    t0 = time.time()
    f = generate_fuzz()
    timings["fuzz_generate_s"] = round(time.time() - t0, 2)

    t0 = time.time()
    fuzz_obj, digest = build_fuzz_object(ball_col, f)
    timings["fuzz_curves_s"] = round(time.time() - t0, 2)

    t0 = time.time()
    seam_obj, seam_length = build_seam(ball_col)
    timings["seam_s"] = round(time.time() - t0, 2)

    mats = build_materials()
    core_obj.data.materials.append(mats["core"])
    fuzz_obj.data.materials.append(mats["fuzz"])
    seam_obj.data.materials.append(mats["seam"])

    build_studio(studio_col, mats)
    configure_render(scene)

    # scene-level provenance
    scene["fuzzy_tennis_seed"] = SEED
    scene["fuzzy_tennis_strand_count"] = N_STRANDS
    scene["fuzzy_tennis_hair_min_m"] = HAIR_MIN
    scene["fuzzy_tennis_hair_max_m"] = HAIR_MAX
    scene["fuzzy_tennis_envelope_diameter_m"] = 2.0 * R_ENV
    scene["fuzzy_tennis_seam_width_m"] = SEAM_WIDTH
    scene["fuzzy_tennis_geometry_sha256"] = digest
    scene["fuzzy_tennis_report"] = "assets/report.json"

    timings["total_build_s"] = round(time.time() - t_start, 1)
    report = write_report(f, core_d, core_masks, seam_length, digest, timings)

    out_blend = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    print("SAVED", out_blend, "in", timings["total_build_s"], "s")
    print("REPORT strands", report["strands"]["count"],
          "len_mm", round(report["strands"]["length_min_m"] * 1000, 4), round(report["strands"]["length_max_m"] * 1000, 4),
          "mean_mm", round(report["strands"]["length_mean_m"] * 1000, 4))
    print("REPORT envelope_mm", round(report["ball"]["measured_envelope_diameter_m"] * 1000, 4),
          "seam_width_mm", SEAM_WIDTH * 1000, "seam_len_mm", round(seam_length * 1000, 2))
    print("REPORT roots_inside_seam", report["seam_mask_audit"]["roots_inside_seam"],
          f"({report['seam_mask_audit']['pct_roots_inside_seam']:.4f}%)",
          "min_root_dist_mm", round(report["seam_mask_audit"]["min_root_arc_distance_m"] * 1000, 4))


if __name__ == "__main__":
    main()
