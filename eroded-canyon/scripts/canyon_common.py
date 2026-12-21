"""Shared design constants, analytic river and procedural height field for Eroded Canyon.

Everything in the scene is deterministic from SEED and the closed-form fields in
this module.  `build_eroded_canyon.py` samples them onto the 512 x 512 terrain
grid and builds the Blender scene; `check_scene.py` re-measures the saved scene
independently (and recomputes the field here only to prove reproducibility).

Coordinates: metres, +X east, +Y north, +Z up.  The tile spans [-100, 100] in
X and Y.  The river centreline is a single-valued function of Y running from the
north edge (y = +100) to the south edge (y = -100), so every tile row crosses it
once and s = (100 - y) / 200 measures distance downstream as a fraction of the
200 m run.
"""
import math
import os
import random

import numpy as np

# ---------------------------------------------------------------------------
# Project identity and paths
# ---------------------------------------------------------------------------
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENE_PATH = os.path.join(ROOT, "scene.blend")
GLB_PATH = os.path.join(ROOT, "model.glb")
ASSETS_DIR = os.path.join(ROOT, "assets")
REPORT_PATH = os.path.join(ASSETS_DIR, "report.json")
RENDERS_DIR = os.path.join(ROOT, "renders")
THUMB_PATH = os.path.join(ROOT, "thumbnail.webp")
SCRATCH_DIR = os.path.join(ROOT, ".scratch")

SEED = 20261221
TILE_SIZE = 200.0
HALF = 100.0
GRID = 512
TARGET_MAX = 40.0
STATIONS = 201
WATER_COLUMNS = 5

# Names
OBJ_TERRAIN = "Canyon_Terrain"
OBJ_SKIRT = "Canyon_Skirt"
OBJ_WATER = "River_Water"
OBJ_GUIDE = "River_Centerline"
COLL_CANYON = "Canyon"
COLL_GUIDES = "Guides"
COLL_STUDIO = "Studio"
MAT_TERRAIN = "Canyon_Ground_Procedural"
MAT_WATER = "Canyon_Water_Procedural"
MAT_SKIRT = "Canyon_Strata_Cut"
MAT_SKIRT_WEB = "Canyon_Strata_Web"
MAT_BAKED_TERRAIN = "Canyon_Ground_Baked"
MAT_WATER_BAKED = "Canyon_Water_Baked"
MAT_SLOPE = "Diagnostic_Slope_35deg"

# Export LOD
LOD_GRID = 288
ALBEDO_RES = 2048
NORMAL_RES = 1024
WATER_TEX_W, WATER_TEX_H = 256, 1024
SKIRT_ROWS = 9

# Cameras -> output file stems and render sizes
CAMERAS = {
    "Cam_Hero": {"stem": "hero", "res_x": 1200, "res_y": 1500},
    "Cam_Top": {"stem": "top", "res_x": 1400, "res_y": 1400},
    "Cam_Detail": {"stem": "detail", "res_x": 1600, "res_y": 1000},
    "Cam_Slope": {"stem": "slope", "res_x": 1400, "res_y": 1400},
}

TWO_PI = 2.0 * math.pi

# ---------------------------------------------------------------------------
# Analytic river and valley
# ---------------------------------------------------------------------------
RIVER_FLAT_FRAC = 0.35     # flat bed half-width as a fraction of the top half-width
RIVER_POWER = 1.5          # bank curvature exponent
FLOOR_CORE = 0.28          # fraction of valley half-width that is flat valley floor
FLOOR_RISE = 0.075         # valley floor rise per metre beyond the bank crest
FLOOR_RISE_START = 0.15    # gap beyond the top half-width where the rise starts
FLOOR_UNDULATION = 0.34    # valley floor noise amplitude (m), zero on the channel
WALL_GULLY = 1.8           # ablation flutes on the canyon walls (m)
# Canyon-wall cross-section: (start, end, share of wall height) in blend coordinate t.
# Gentle apron and benches alternate with two steep strata cliffs, then the rim rolls
# into the upland. Shares sum to 1.
WALL_STEPS = (
    (0.00, 0.22, 0.13),
    (0.22, 0.36, 0.40),
    (0.36, 0.58, 0.14),
    (0.58, 0.70, 0.21),
    (0.70, 1.00, 0.12),
)
WALL_EROSION = 0.085       # along-wall erosion noise perturbing the blend coordinate
WALL_EROSION_LEN = 36.0    # along-river wavelength of wall buttresses / gullies (m)
WALL_EROSION_ARCS = 3.2    # how many noise cells span the wall radially
UPLAND_LOW = 24.5          # quantile-mapped upland elevation at z -> -inf (m)
UPLAND_HIGH = 39.5         # quantile-mapped upland elevation at z -> +inf (m)
UPLAND_SPREAD = 1.10       # normal-CDF spread of the upland quantile map
UPLAND_BLUR = 1            # 3x3 binomial smoothing passes on the upland
RIBBON_EXT = 1.07          # water ribbon reaches past the analytic waterline
RIBBON_PAD = 0.06


def river_x(s):
    """Centreline x in metres as a function of downstream fraction s in [0, 1]."""
    s = np.asarray(s, dtype=np.float64)
    return (25.0 * np.sin(TWO_PI * s + 0.50)
            + 0.6 * np.sin(2.0 * TWO_PI * s + 1.20))


def river_y(s):
    return HALF - TILE_SIZE * np.asarray(s, dtype=np.float64)


def river_bed(s):
    """Bed (thalweg) elevation in metres: strictly decreasing downstream."""
    s = np.asarray(s, dtype=np.float64)
    return 14.0 - 8.8 * s - 0.90 * s * (1.0 - s)


def river_flow_depth(s):
    s = np.asarray(s, dtype=np.float64)
    return 1.25 + 0.30 * np.sin(TWO_PI * 2.2 * s + 0.7)


def river_water(s):
    """Water surface elevation at each station (flat across the channel)."""
    return river_bed(s) + river_flow_depth(s)


def carve_depth(s):
    """Bank-full carve depth: bank crest elevation minus bed elevation."""
    s = np.asarray(s, dtype=np.float64)
    return 4.05 + 0.48 * np.sin(2.0 * TWO_PI * 1.6 * s + 2.4)


def channel_half_width(s):
    """Half-width of the channel at its top (bank crest), 3.16-4.54 m."""
    s = np.asarray(s, dtype=np.float64)
    return (3.85 + 0.50 * np.sin(2.0 * TWO_PI * 2.3 * s + 0.4)
            + 0.19 * np.sin(2.0 * TWO_PI * 4.7 * s + 1.3))


def valley_half_width(s):
    s = np.asarray(s, dtype=np.float64)
    return (30.0 + 4.0 * np.sin(2.0 * TWO_PI * 1.2 * s + 0.8)
            + 1.2 * np.sin(2.0 * TWO_PI * 2.8 * s + 2.1))


def channel_profile(rho):
    """Fraction of the carve depth still applied at |u| / half_width = rho.

    1 on the flat bed (rho <= 0.35), falling as 1 - t^1.5 across the banks to 0
    at the bank crest rho = 1 (a crisp, non-tangent crest) and beyond.
    """
    rho = np.asarray(rho, dtype=np.float64)
    t = np.clip((rho - RIVER_FLAT_FRAC) / (1.0 - RIVER_FLAT_FRAC), 0.0, 1.0)
    return 1.0 - t ** RIVER_POWER


def waterline_rho(s):
    """|u| / half_width where the water surface meets the channel bank."""
    s = np.asarray(s, dtype=np.float64)
    frac = np.clip(river_flow_depth(s) / carve_depth(s), 0.0, 1.0)
    return RIVER_FLAT_FRAC + (1.0 - RIVER_FLAT_FRAC) * frac ** (2.0 / 3.0)


def waterline_half_width(s):
    return channel_half_width(s) * waterline_rho(s)


def ribbon_half_width(s):
    return RIBBON_EXT * waterline_half_width(s) + RIBBON_PAD


def river_frame(s):
    """Centre and orthonormal frame of the centreline at downstream fraction s.

    Returns (x, y, tx, ty, nx, ny): unit tangent T pointing downstream and unit
    left-bank normal N = (-ty, tx) which points east while the river runs south.
    """
    s = np.asarray(s, dtype=np.float64)
    x = river_x(s)
    y = river_y(s)
    h = 1e-4
    sp = np.clip(s + h, 0.0, 1.0)
    sm = np.clip(s - h, 0.0, 1.0)
    dx = (river_x(sp) - river_x(sm)) / (sp - sm)
    dy = -TILE_SIZE * np.ones_like(s)
    length = np.hypot(dx, dy)
    tx = dx / length
    ty = dy / length
    return x, y, tx, ty, -ty, tx


def river_coordinates(X, Y, stations=STATIONS):
    """Nearest-point river coordinates (s, u) for every point in X, Y.

    s in [0, 1] is the downstream fraction of the nearest centreline point and
    u is the signed perpendicular offset in metres (positive east / left bank).
    """
    X = np.asarray(X, dtype=np.float64)
    Y = np.asarray(Y, dtype=np.float64)
    shape = X.shape
    x = X.ravel()
    y = Y.ravel()
    s_grid = np.linspace(0.0, 1.0, stations)
    xc = river_x(s_grid)
    yc = river_y(s_grid)
    idx = np.empty(x.size, dtype=np.int64)
    chunk = 8192
    for a in range(0, x.size, chunk):
        b = min(a + chunk, x.size)
        dx = x[a:b, None] - xc[None, :]
        dy = y[a:b, None] - yc[None, :]
        idx[a:b] = np.argmin(dx * dx + dy * dy, axis=1)
    s = s_grid[idx]
    h = 1e-4
    for _ in range(4):  # Newton projection onto the smooth curve, clamped to [0, 1]
        cx = river_x(s)
        cy = river_y(s)
        sp = np.clip(s + h, 0.0, 1.0)
        sm = np.clip(s - h, 0.0, 1.0)
        ds = sp - sm
        d1x = (river_x(sp) - river_x(sm)) / ds
        d1y = -TILE_SIZE
        d2x = (river_x(np.clip(s + h, 0.0, 1.0)) - 2.0 * river_x(s) + river_x(np.clip(s - h, 0.0, 1.0))) / (h * h)
        px = x - cx
        py = y - cy
        f1 = px * d1x + py * d1y
        f2 = d1x * d1x + d1y * d1y - px * d2x
        step = np.where(f2 > 1e-6, f1 / f2, 0.0)
        step = np.clip(step, -0.05, 0.05)
        s = np.clip(s + step, 0.0, 1.0)
    cx, cy, _tx, _ty, nx, ny = river_frame(s)
    u = (x - cx) * nx + (y - cy) * ny
    return s.reshape(shape), u.reshape(shape)


# ---------------------------------------------------------------------------
# Deterministic seeded gradient noise (numpy, no Blender dependency)
# ---------------------------------------------------------------------------
def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, dtype=np.float64) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _perm(seed):
    rng = random.Random(seed)
    p = list(range(256))
    rng.shuffle(p)
    return np.array(p + p, dtype=np.int64)


def _grads(seed):
    rng = random.Random(seed)
    ang = np.array([rng.random() * TWO_PI for _ in range(256)], dtype=np.float64)
    return np.cos(ang), np.sin(ang)


class GradientNoise2D:
    """Perlin's improved gradient noise on the integer lattice, range ~[-1, 1]."""

    def __init__(self, seed):
        self.perm = _perm(seed)
        self.gx, self.gy = _grads(seed * 2654435761 % 4294967296)

    def __call__(self, x, y):
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        x0 = np.floor(x)
        y0 = np.floor(y)
        xf = x - x0
        yf = y - y0
        xi = x0.astype(np.int64) & 255
        yi = y0.astype(np.int64) & 255
        u = xf * xf * xf * (xf * (xf * 6.0 - 15.0) + 10.0)
        v = yf * yf * yf * (yf * (yf * 6.0 - 15.0) + 10.0)
        perm, gx, gy = self.perm, self.gx, self.gy
        xb = (xi + 1) & 255
        yb = (yi + 1) & 255

        def corner(ix, iy, dx, dy):
            h = perm[perm[ix] + iy]
            return gx[h] * dx + gy[h] * dy

        n00 = corner(xi, yi, xf, yf)
        n10 = corner(xb, yi, xf - 1.0, yf)
        n01 = corner(xi, yb, xf, yf - 1.0)
        n11 = corner(xb, yb, xf - 1.0, yf - 1.0)
        nx0 = n00 + u * (n10 - n00)
        nx1 = n01 + u * (n11 - n01)
        return (nx0 + v * (nx1 - nx0)) * 1.4142135623730951


def _octave_offsets(k):
    return 13.37 * (k + 1) + 5.1 * k * k, 7.91 * (k + 1) - 3.3 * k * k


def fbm(x, y, seed, wavelength, octaves=4, gain=0.5, lacunarity=2.0):
    """Layered gradient noise (fractional Brownian motion), roughly [-0.6, 0.6]."""
    total = 0.0
    amp = 1.0
    norm = 0.0
    freq = 1.0 / wavelength
    for k in range(octaves):
        ox, oy = _octave_offsets(k)
        noise = GradientNoise2D(seed + 7919 * k)
        total = total + amp * noise(x * freq + ox, y * freq + oy)
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


def ridged_fbm(x, y, seed, wavelength, octaves=4, gain=0.5, lacunarity=2.0):
    """Layered ridged noise (1 - |n|)^2 in ~[0, 1], high on ridge lines."""
    total = 0.0
    amp = 1.0
    norm = 0.0
    freq = 1.0 / wavelength
    for k in range(octaves):
        ox, oy = _octave_offsets(k + 5)
        noise = GradientNoise2D(seed + 104729 * k)
        r = 1.0 - np.abs(noise(x * freq + ox, y * freq + oy))
        total = total + amp * r * r
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


# ---------------------------------------------------------------------------
# Terrain height field
# ---------------------------------------------------------------------------
def _zs(a):
    return (a - float(a.mean())) / float(a.std())


def blur3(a, passes=1):
    """Separable 3x3 binomial blur with edge clamping (deterministic smoothing)."""
    for _ in range(passes):
        p = np.pad(a, 1, mode="edge")
        a = (4.0 * p[1:-1, 1:-1]
             + 2.0 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
             + p[:-2, :-2] + p[:-2, 2:] + p[2:, :-2] + p[2:, 2:]) / 16.0
    return a


def _upland(X, Y):
    """Seeded layered-noise upland (metres): domain-warped fbm, dendritic drainage,
    crests and detail, equalised through a normal CDF to [UPLAND_LOW, UPLAND_HIGH]
    and smoothed so it forms rolling mesas and erosion scarps."""
    w1 = fbm(X, Y, SEED + 101, 120.0, octaves=2, gain=0.5)
    w2 = fbm(X, Y, SEED + 131, 120.0, octaves=2, gain=0.5)
    Xw = X + 34.0 * w1
    Yw = Y + 34.0 * w2
    base = fbm(Xw, Yw, SEED + 211, 190.0, octaves=3, gain=0.45)
    drain1 = np.abs(fbm(Xw, Yw, SEED + 223, 105.0, octaves=3, gain=0.45))
    drain2 = np.abs(fbm(Xw, Yw, SEED + 227, 52.0, octaves=2, gain=0.45))
    crest = (1.0 - np.abs(fbm(Xw, Yw, SEED + 229, 82.0, octaves=2, gain=0.45))) ** 2
    mid = fbm(X, Y, SEED + 233, 40.0, octaves=2, gain=0.45)
    fine = fbm(X, Y, SEED + 239, 12.0, octaves=2, gain=0.45)
    runnel = ridged_fbm(Xw, Yw, SEED + 241, 26.0, octaves=2, gain=0.45)
    valley_mid = np.abs(fbm(Xw, Yw, SEED + 257, 30.0, octaves=2, gain=0.45))
    z = (2.2 * _zs(base) - 1.1 * (drain1 / float(drain1.std()))
         + 0.7 * (-drain2 / float(drain2.std())) + 1.1 * _zs(crest)
         + 0.65 * _zs(mid) + 0.16 * _zs(fine) + 0.30 * _zs(runnel)
         + 0.55 * (-(valley_mid - float(valley_mid.mean())) / float(valley_mid.std())))
    n = _zs(z)
    cdf = np.vectorize(math.erf)(n / (UPLAND_SPREAD * math.sqrt(2.0)))
    u = UPLAND_LOW + (UPLAND_HIGH - UPLAND_LOW) * 0.5 * (1.0 + cdf)
    return blur3(u, UPLAND_BLUR)


def build_terrain_fields(grid=GRID, stations=STATIONS):
    """Sample every field on the grid and return a dict of arrays plus metadata.

    Keys: xs, ys, X, Y, Z (final carved terrain), N (pre-channel surface), U
    (upland), s, u, hw, depth, bed, water.  Row j of the 2-D arrays is y = ys[j],
    column i is x = xs[i] (numpy meshgrid indexing 'xy').
    """
    xs = np.linspace(-HALF, HALF, grid)
    ys = np.linspace(-HALF, HALF, grid)
    X, Y = np.meshgrid(xs, ys)
    s, u = river_coordinates(X, Y, stations=stations)
    au = np.abs(u)

    U = _upland(X, Y)
    hw = channel_half_width(s)
    depth = carve_depth(s)
    wv_hw = valley_half_width(s)
    bed = river_bed(s)
    water = river_water(s)

    rise = FLOOR_RISE * np.maximum(0.0, au - hw - FLOOR_RISE_START) ** 1.25
    ramp = smoothstep(hw + FLOOR_RISE_START, hw + 1.5, au)
    floor_noise = fbm(X, Y, SEED + 71, 26.0, octaves=3, gain=0.5)
    L = bed + depth + rise + ramp * (FLOOR_UNDULATION / 0.5) * floor_noise

    rho_v = au / wv_hw
    # Along-wall erosion: noise in (arc length, radial) coordinates wobbles the
    # wall blend so the cliffs form buttresses and gullies instead of a clean trough.
    arc = river_arc_length(s)
    wobble = fbm(arc / WALL_EROSION_LEN, rho_v * WALL_EROSION_ARCS, SEED + 313, 1.0, octaves=3, gain=0.5)
    rho_eff = rho_v + WALL_EROSION * wobble * smoothstep(0.0, 0.45, rho_v)
    t_raw = smoothstep(FLOOR_CORE, 1.0, rho_eff)
    t_prof = wall_profile(t_raw)
    wv = 1.0 - t_prof
    flutes = ridged_fbm(arc / 17.0, rho_v * 2.0, SEED + 89, 1.0, octaves=3, gain=0.5)
    flutes = flutes - float(flutes.mean())
    wall_mask = 4.0 * t_prof * (1.0 - t_prof)

    def compose(upland):
        return upland * (1.0 - wv) + L * wv - WALL_GULLY * flutes * wall_mask

    N = compose(U)
    # Shift the upland only, so the valley floor and river bed keep their
    # designed elevations, until the pre-channel surface peaks at TARGET_MAX.
    for _ in range(40):
        gap = TARGET_MAX - float(N.max())
        if abs(gap) < 1e-10:
            break
        U = U + gap
        N = compose(U)
    if abs(float(N.max()) - TARGET_MAX) > 1e-8:
        raise RuntimeError("uplands did not converge to the target maximum elevation")

    rho = au / hw
    Z = N - depth * channel_profile(rho)
    Z = np.where(rho < 1.0, Z, N)  # bit-exact continuity with the valley floor outside the channel
    return {
        "xs": xs, "ys": ys, "X": X, "Y": Y, "Z": Z, "N": N, "U": U, "L": L,
        "s": s, "u": u, "hw": hw, "depth": depth, "bed": bed, "water": water,
        "wv": wv, "rho": rho, "t_raw": t_raw, "arc": arc,
    }


def bilinear_height(grid_xs, grid_ys, Z, x, y):
    """Bilinear sample of a regular height grid (row index = y, column = x)."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    n = grid_xs.size
    fx = np.clip((x - grid_xs[0]) / (grid_xs[1] - grid_xs[0]), 0.0, n - 1.0000001)
    fy = np.clip((y - grid_ys[0]) / (grid_ys[1] - grid_ys[0]), 0.0, n - 1.0000001)
    ix = fx.astype(np.int64)
    iy = fy.astype(np.int64)
    tx = fx - ix
    ty = fy - iy
    z00 = Z[iy, ix]
    z10 = Z[iy, ix + 1]
    z01 = Z[iy + 1, ix]
    z11 = Z[iy + 1, ix + 1]
    return (z00 * (1 - tx) + z10 * tx) * (1 - ty) + (z01 * (1 - tx) + z11 * tx) * ty


def sample_field(grid_xs, grid_ys, F, x, y):
    return bilinear_height(grid_xs, grid_ys, F, x, y)


def stations_xy(stations=STATIONS):
    s = np.linspace(0.0, 1.0, stations)
    return river_x(s), river_y(s)


def river_arc_length(s):
    """Arc length in metres from the north entry to downstream fraction s."""
    s = np.asarray(s, dtype=np.float64)
    fine = np.linspace(0.0, 1.0, 4097)
    h = 1e-4
    dx = (river_x(np.clip(fine + h, 0.0, 1.0)) - river_x(np.clip(fine - h, 0.0, 1.0))) / (np.clip(fine + h, 0.0, 1.0) - np.clip(fine - h, 0.0, 1.0))
    speed = np.hypot(dx, -TILE_SIZE)
    seg = 0.5 * (speed[:-1] + speed[1:]) * np.diff(fine)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    return np.interp(s, fine, cum)


def wall_profile(t):
    """Piecewise-smooth canyon wall cross-section: share of wall height vs blend t."""
    t = np.asarray(t, dtype=np.float64)
    out = np.zeros_like(t)
    for a, b, share in WALL_STEPS:
        out = out + share * smoothstep(a, b, t)
    return out


# ---------------------------------------------------------------------------
# Palette (sRGB hex -> linear RGB) shared by materials, skirt colours and docs
# ---------------------------------------------------------------------------
def hex_lin(h):
    h = h.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)


PALETTE = {
    # Grass ramp (deep sage -> sun-dried straw), soil and straw patches
    "Grass_Deep": "#38472B",
    "Grass_Meadow": "#586D3B",
    "Grass_Olive": "#7B884E",
    "Grass_Dry": "#9E9465",
    "Grass_Straw": "#B1A377",
    "Grass_Soil": "#7C6A52",
    # Rock strata ramp (deep red-brown base -> pale cap), muted sedimentary palette
    "Rock_Base": "#6C4735",
    "Rock_Terracotta": "#91583D",
    "Rock_Sienna": "#AB6E4C",
    "Rock_Ochre": "#C38E63",
    "Rock_Buff": "#D0B088",
    "Rock_Cap": "#887262",
    "Rock_PaleCap": "#BBA893",
    # Sediment ramp (wet gravel -> pale sand)
    "Sed_Wet": "#5B544B",
    "Sed_Gravel": "#877B6A",
    "Sed_Sand": "#AD9E86",
    "Sed_PaleSand": "#C9BCA4",
    # Water ramp (deep -> foam)
    "Water_Deep": "#0B3540",
    "Water_Mid": "#15606C",
    "Water_Light": "#35939E",
    "Water_Foam": "#BEDEDD",
    # Studio
    "Backdrop": "#141C26",
    "Backdrop_Warm": "#2A2622",
}

SLOPE_DIAGNOSTIC = {
    "Gentle_lt20": "#3E7C4B",
    "Moderate_20_35": "#E3C14B",
    "Steep_gt35": "#D9482B",
}

# Cut-face strata bands, bottom to top (soft-rock palette for the block sides).
SKIRT_BANDS = ["Rock_Base", "Rock_Terracotta", "Rock_Sienna", "Rock_Ochre", "Rock_Buff", "Rock_Base",
               "Rock_Terracotta", "Rock_Cap", "Rock_Ochre", "Rock_Buff"]


def skirt_colour(z, warp, darken):
    """Linear RGB (3,) for one cut-face vertex: impure strata bands by altitude."""
    bands = SKIRT_BANDS
    nb = len(bands)
    t = min(max((z + warp) / 40.0, 0.0), 0.999999)
    q = t * nb
    idx = int(q)
    frac = q - idx
    # each band keeps its colour for the first ~62% of its height, then blends up
    f = min(max((frac - 0.62) / 0.26, 0.0), 1.0)
    c0 = hex_lin(PALETTE[bands[idx]])
    c1 = hex_lin(PALETTE[bands[(idx + 1) % nb]])
    col = [c0[k] * (1.0 - f) + c1[k] * f for k in range(3)]
    # mute toward a cooler grey-brown so the cut faces read as raw bedrock, not plywood
    grey = 0.30 * col[0] + 0.59 * col[1] + 0.11 * col[2]
    return tuple((col[k] * 0.72 + grey * 0.28) * 0.84 * darken for k in range(3))


def perimeter_indices(n):
    """Flat vertex indices of a square (n x n, row-major, row = y) grid perimeter.

    The loop runs counter-clockwise seen from +Z: south edge west->east, east edge
    south->north, north edge east->west, west edge north->south.  4(n - 1) points.
    """
    pts = []
    for i in range(n):
        pts.append(i)
    for j in range(1, n):
        pts.append(j * n + (n - 1))
    for i in range(n - 2, -1, -1):
        pts.append((n - 1) * n + i)
    for j in range(n - 2, 0, -1):
        pts.append(j * n)
    return np.array(pts, dtype=np.int64)


def build_skirt(xs, ys, Z, rows=SKIRT_ROWS):
    """Cut-face walls and underside of the terrain block, down to z = 0.

    Returns verts (P*rows, 3), quads (P*(rows-1), 4), quad_cols (quads*4, 4) linear
    RGBA per loop, bottom_loop (P,) indices for the underside n-gon, bottom_col (4,).
    """
    n = xs.size
    per = perimeter_indices(n)
    P = per.size
    X, Y = np.meshgrid(xs, ys)
    px = X.ravel()[per]
    py = Y.ravel()[per]
    pz = Z.ravel()[per]
    f = np.linspace(0.0, 1.0, rows)
    verts = np.empty((P, rows, 3), dtype=np.float64)
    verts[:, :, 0] = px[:, None]
    verts[:, :, 1] = py[:, None]
    verts[:, :, 2] = pz[:, None] * (1.0 - f[None, :])
    cols = np.empty((P, rows, 4), dtype=np.float64)
    for k in range(P):
        warp = 2.2 * math.sin(0.37 * k + 0.6) * math.sin(0.11 * k + 1.3) + 1.3 * math.sin(0.061 * k)
        for r in range(rows):
            dark = 0.50 + 0.50 * (1.0 - f[r]) ** 0.8
            c = skirt_colour(float(verts[k, r, 2]), warp, dark)
            cols[k, r] = (c[0], c[1], c[2], 1.0)
    k = np.arange(P)
    k2 = (k + 1) % P
    r = np.arange(rows - 1)
    kk, rr = np.meshgrid(k, r, indexing="ij")
    kk2 = (kk + 1) % P
    # quad loop order: top_k, low_k, low_k2, top_k2 (outward-facing)
    q = np.stack([kk * rows + rr, kk * rows + rr + 1, kk2 * rows + rr + 1, kk2 * rows + rr], axis=-1).reshape(-1, 4)
    flat_cols = cols.reshape(-1, 4)
    quad_cols = flat_cols[q.ravel()]
    bottom_loop = (np.arange(P)[::-1] * rows + (rows - 1)).astype(np.int64)
    cb = hex_lin(PALETTE["Rock_Base"])
    bottom_col = (cb[0] * 0.45, cb[1] * 0.45, cb[2] * 0.45, 1.0)
    return {"verts": verts.reshape(-1, 3), "quads": q.astype(np.int32), "quad_cols": quad_cols,
            "bottom_loop": bottom_loop, "bottom_col": np.array(bottom_col), "rows": rows, "perimeter": per}


if __name__ == "__main__":
    fields = build_terrain_fields()
    Z = fields["Z"]
    print("grid", Z.shape, "Z min/max", Z.min(), Z.max())
    s = np.linspace(0, 1, STATIONS)
    print("bed", river_bed(0.0), river_bed(1.0), "water", river_water(0.0), river_water(1.0))
    print("hw", channel_half_width(s).min(), channel_half_width(s).max())
    print("depth", carve_depth(s).min(), carve_depth(s).max())
    print("xc", river_x(s).min(), river_x(s).max())
    water_w = 2.0 * waterline_half_width(s)
    print("water width min/max", water_w.min(), water_w.max())
    print("ribbon halfwidth max", ribbon_half_width(s).max(), "hw min", channel_half_width(s).min())
    print("flow depth", river_flow_depth(s).min(), river_flow_depth(s).max())
