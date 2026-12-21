"""Pure-Python scene specification for The Sunken Hoard (no bpy imports).

Shared by the builder, exporter and audit so the analytic sand surface, wreck
pose, school path and placement tables have one definition.
"""
from __future__ import annotations

import math
import random

# --------------------------------------------------------------------------- timing
FPS = 24
FRAME_START = 1
LOOP_FRAMES = 96                       # unique frames 1..96, 96 intervals = 4.0 s
FRAME_END = FRAME_START + LOOP_FRAMES  # frame 97 duplicates frame 1
CLIP_NAME = "OceanLoop_96f"
TWO_PI = 2.0 * math.pi

# --------------------------------------------------------------------------- slab
HEX_RADIUS = 1.25                      # circumradius: vertices sit on r = 1.25 m
HEX_INRADIUS = HEX_RADIUS * math.cos(math.radians(30.0))  # 1.08253 m (across flats 2.16506 m)
SLAB_BOTTOM_Z = -0.34
SLAB_RINGS = 6                         # 6 segments per hex half-edge on the sand top
HEX_CORNER_ANGLES = [60.0 * k for k in range(6)]
HEX_NORMALS = [(math.cos(math.radians(30.0 + 60.0 * k)), math.sin(math.radians(30.0 + 60.0 * k))) for k in range(6)]

# --------------------------------------------------------------------------- sand terrain
SAND_BASE = 0.030
# Bow burial mound: centred under the buried bow, peak ~0.165 m above datum.
MOUND = {"cx": -0.52, "cy": 0.135, "sx": 0.255, "sy": 0.21, "h": 0.126}
# Small sandy rise under the coin landing zone (coins spill from the chest down it).
COIN_DUNE = {"cx": 0.30, "cy": -0.55, "s": 0.155, "h": 0.036}
# Low dune swell in the back-left kelp bed.
KELP_DUNE = {"cx": -0.78, "cy": 0.46, "s": 0.22, "h": 0.022}
# Slight seat pressed under the chest.
CHEST_SEAT = {"cx": 0.60, "cy": -0.43, "s": 0.16, "depth": 0.016}


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _gauss(dx: float, dy: float, sx: float, sy: float) -> float:
    return math.exp(-0.5 * ((dx / sx) ** 2 + (dy / sy) ** 2))


def hex_edge_factor(x: float, y: float) -> float:
    """0 at the slab centre, 1 on the hexagonal rim (support over the 6 edge normals)."""
    return max(x * nx + y * ny for nx, ny in HEX_NORMALS) / HEX_INRADIUS


def hex_inside(x: float, y: float, margin: float = 0.0) -> bool:
    return all(x * nx + y * ny <= HEX_INRADIUS - margin for nx, ny in HEX_NORMALS)


def hex_corners(radius: float = HEX_RADIUS):
    return [(radius * math.cos(math.radians(a)), radius * math.sin(math.radians(a))) for a in HEX_CORNER_ANGLES]


def sand_height(x: float, y: float) -> float:
    """Analytic top sand surface (world metres) before the rim fade."""
    h = (
        SAND_BASE
        + 0.020 * math.sin(2.9 * x + 0.55)
        + 0.016 * math.cos(3.4 * y - 0.35)
        + 0.010 * math.sin(5.1 * x + 3.9 * y + 1.1)
        + 0.008 * math.cos(6.3 * x - 4.2 * y + 0.2)
    )
    h += KELP_DUNE["h"] * _gauss(x - KELP_DUNE["cx"], y - KELP_DUNE["cy"], KELP_DUNE["s"], KELP_DUNE["s"])
    h += MOUND["h"] * _gauss(x - MOUND["cx"], y - MOUND["cy"], MOUND["sx"], MOUND["sy"])
    h += COIN_DUNE["h"] * _gauss(x - COIN_DUNE["cx"], y - COIN_DUNE["cy"], COIN_DUNE["s"], COIN_DUNE["s"])
    h -= CHEST_SEAT["depth"] * _gauss(x - CHEST_SEAT["cx"], y - CHEST_SEAT["cy"], CHEST_SEAT["s"], CHEST_SEAT["s"])
    e = hex_edge_factor(x, y)
    # faint diagonal sand ripples across the open sand
    h += 0.0075 * math.sin(11.0 * (x * 0.55 + y * 0.83) + 1.3) * _smoothstep(0.95, 0.55, e)
    return h * _smoothstep(1.0, 0.80, e)


def sand_mound_peak() -> float:
    return sand_height(MOUND["cx"], MOUND["cy"])


# --------------------------------------------------------------------------- wreck pose
HULL_TILT_DEG = 20.0        # angle between hull local +Z (deck normal) and world +Z
HULL_TRIM_DEG = 12.0        # bow-down pitch component about local Y
HULL_ROLL_DEG = -math.degrees(math.acos(math.cos(math.radians(HULL_TILT_DEG)) / math.cos(math.radians(HULL_TRIM_DEG))))
HULL_YAW_DEG = 167.0        # swings the bow toward (-X, +Y)
HULL_SCALE = 1.22
WRECK_ROOT = (0.035, 0.035, 0.208)
STERN_SHIFT = (-0.085, 0.030, -0.045)  # stern piece local offset across the break
BOW_ZONE_X = 0.30           # design units: local x >= 0.30 counts as the bow


def _mm(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def _rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def _rot_y(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def _rot_z(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


WRECK_ROT = _mm(_mm(_rot_z(HULL_YAW_DEG), _rot_y(HULL_TRIM_DEG)), _rot_x(HULL_ROLL_DEG))


def wreck_world(p, shift=(0.0, 0.0, 0.0)):
    """Design-space hull point -> world metres (scale, optional local shift, tilt, root)."""
    q = [(p[i] + shift[i]) * HULL_SCALE for i in range(3)]
    return tuple(sum(WRECK_ROT[i][k] * q[k] for k in range(3)) + WRECK_ROOT[i] for i in range(3))


def wreck_world_dir(d):
    return tuple(sum(WRECK_ROT[i][k] * d[k] for k in range(3)) for i in range(3))


# --------------------------------------------------------------------------- chest & coins
CHEST_POS = (0.60, -0.43)
CHEST_SCALE = 1.24
CHEST_YAW_DEG = -112.0      # local +X (front) points front-left, toward the coin spill
CHEST_W = 0.27              # along local Y (width)
CHEST_D = 0.185             # along local X (depth)
CHEST_BODY_H = 0.150
CHEST_LID_R = 0.105
CHEST_LID_LEN = 0.285
CHEST_LID_OPEN_DEG = 108.0  # lid rotates back about the rear hinge (local Y)
COIN_COUNT = 72
COIN_RADIUS = 0.0310
COIN_THICK = 0.0068
COIN_SIDES = 12


def _rot2(x, y, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return x * c - y * s, x * s + y * c


def chest_frame():
    """(origin world, ax, ay): world position of chest base centre and unit X/Y axes."""
    cx, cy = CHEST_POS
    c, s = math.cos(math.radians(CHEST_YAW_DEG)), math.sin(math.radians(CHEST_YAW_DEG))
    ax, ay = (c, s), (-s, c)
    # seat the chest on the highest sand under its footprint, pressed in 8 mm
    zs = []
    for lx in (-CHEST_D / 2, CHEST_D / 2):
        for ly in (-CHEST_W / 2, CHEST_W / 2):
            wx = cx + lx * ax[0] + ly * ay[0]
            wy = cy + lx * ax[1] + ly * ay[1]
            zs.append(sand_height(wx, wy))
    base_z = max(zs) - 0.008
    return (cx, cy, base_z), (ax[0], ax[1]), (ay[0], ay[1])


def spill_centerline():
    """Horizontal polyline from the chest front lip toward the landing dune (world xy, z ignored)."""
    (ox, oy, _), ax, _ay = chest_frame()
    p0 = (ox + ax[0] * (CHEST_D / 2 - 0.01), oy + ax[1] * (CHEST_D / 2 - 0.01))
    target = (COIN_DUNE["cx"], COIN_DUNE["cy"])
    # gentle S-curve: midpoint pushed sideways toward camera-left
    mx, my = (p0[0] + target[0]) / 2, (p0[1] + target[1]) / 2
    sx, sy = _rot2(1.0, 0.0, CHEST_YAW_DEG - 68.0)
    mid = (mx + sx * 0.075, my + sy * 0.075)
    return [p0, ((p0[0] * 0.66 + mid[0] * 0.34), (p0[1] * 0.66 + mid[1] * 0.34)),
            ((p0[0] * 0.33 + mid[0] * 0.67), (p0[1] * 0.33 + mid[1] * 0.67)), mid, target]


def _bezier(points, t):
    """De Casteljau on a list of 2D/3D control points."""
    pts = [tuple(p) for p in points]
    while len(pts) > 1:
        pts = [tuple(pts[i][k] * (1 - t) + pts[i + 1][k] * t for k in range(len(pts[0]))) for i in range(len(pts) - 1)]
    return pts[0]


def coin_layout():
    """Deterministic coin transforms: (x, y, z, rx, ry, rz, group) for every coin."""
    rng = random.Random(20261221)
    (ox, oy, oz), ax, ay = chest_frame()
    ax3 = (ax[0], ax[1], 0.0)
    ay3 = (ay[0], ay[1], 0.0)
    az3 = (0.0, 0.0, 1.0)
    coins = []

    def chest_local(lx, ly, lz, rx, ry, rz):
        # local -> world (chest base frame is axis aligned in Z)
        s = CHEST_SCALE
        wx = ox + (ax[0] * lx + ay[0] * ly) * s
        wy = oy + (ax[1] * lx + ay[1] * ly) * s
        wz = oz + lz * s
        return (wx, wy, wz, rx, ry, rz + CHEST_YAW_DEG)

    # 1) 12 coins heaped inside the chest, riding the open lips and the gold heap
    for i in range(12):
        lx = rng.uniform(-0.055, 0.075)
        ly = rng.uniform(-0.105, 0.105)
        lip = abs(lx - 0.01) / 0.085
        lz = CHEST_BODY_H - 0.022 + 0.058 * (1.0 - min(1.0, lip)) + 0.014 * (i % 3)
        if i in (3, 7, 10):  # teetering on the front lip, about to fall
            lx = 0.078 + 0.012 * (i % 2)
            lz = CHEST_BODY_H + 0.012 + 0.006 * (i % 3)
            rx = rng.uniform(48, 78)
            ry = rng.uniform(-18, 18)
            rz = rng.uniform(-40, 40)
        else:
            rx = rng.uniform(-26, 26)
            ry = rng.uniform(-26, 26)
            rz = rng.uniform(0, 360)
        coins.append(chest_local(lx, ly, lz, rx, ry, rz) + ("chest",))

    # 2) 26 coins tumbling down the spill stream (chest lip -> dune)
    pts = spill_centerline()
    ctrl = [(p[0], p[1], 0.0) for p in pts]
    # heights: start at the chest lip, tumble down to the sand surface
    lip_x, lip_y = pts[0]
    lip_z = oz + CHEST_BODY_H + 0.004
    end_x, end_y = pts[-1]
    end_z = sand_height(end_x, end_y) + 0.004
    for i in range(26):
        t = (i + 0.6) / 26.6
        t = t ** 0.92
        bx, by = _bezier(ctrl, t)[:2]
        # tangent for lateral jitter
        bx2, by2 = _bezier(ctrl, min(1.0, t + 0.02))[:2]
        tx, ty = bx2 - bx, by2 - by
        nlen = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / nlen, tx / nlen
        lat = rng.uniform(-0.052, 0.052) * (0.55 + 0.65 * t)
        x, y = bx + nx * lat, by + ny * lat
        sand = sand_height(x, y)
        stream_z = lip_z * (1 - t) ** 1.7 + (sand + 0.008) * (1 - (1 - t) ** 1.7)
        stream_z = max(stream_z, sand + 0.005)
        if i < 3:
            z = stream_z
            rx, ry = rng.uniform(34, 66), rng.uniform(-30, 30)
        else:
            # rest on the dune, stacked at most 2-3 high
            z = sand + 0.004 + rng.choice([0.0, 0.0, 0.0, 0.0055, 0.011])
            rx, ry = rng.uniform(-16, 16), rng.uniform(-16, 16)
        coins.append((x, y, z, rx, ry, rng.uniform(0, 360), "spill"))

    # 3) 34 coins scattered around the landing dune in a soft fan
    lx0, ly0 = COIN_DUNE["cx"], COIN_DUNE["cy"]
    for i in range(34):
        ang = rng.uniform(0, TWO_PI)
        rad = 0.035 + 0.235 * (rng.random() ** 1.35)
        x = lx0 + math.cos(ang) * rad * 1.15 + 0.02 * (i % 3 - 1)
        y = ly0 + math.sin(ang) * rad * 0.82 - 0.02 * (i % 4)
        # keep every coin inside the slab and clear of the outer rim
        while not hex_inside(x, y, margin=0.14):
            rad *= 0.9
            x = lx0 + math.cos(ang) * rad * 1.15
            y = ly0 + math.sin(ang) * rad * 0.82
        sand = sand_height(x, y)
        stack = [0.0, 0.0, 0.0, 0.0, 0.006, 0.012][i % 6] if rad < 0.16 else [0.0, 0.0, 0.0, 0.0][i % 4]
        z = sand + 0.004 + stack
        rx, ry = rng.uniform(-15, 15), rng.uniform(-15, 15)
        coins.append((x, y, z, rx, ry, rng.uniform(0, 360), "scatter"))

    assert len(coins) == COIN_COUNT
    return coins


# --------------------------------------------------------------------------- fish school
FISH_COUNT = 15
FISH_A = 0.80
FISH_B = 0.64
FISH_ROT_DEG = -16.0
FISH_CENTER = (0.01, 0.02)
FISH_Z0 = 0.72
FISH_NAMES = [f"Fish_{i:02d}" for i in range(1, FISH_COUNT + 1)]


def fish_path(u: float, phase_shift: float = 0.0):
    """Closed curved flight path over the wreck; u in turns. Returns (x, y, z, dz/du factors)."""
    a = TWO_PI * u + phase_shift
    rr = 1.0 + 0.050 * math.sin(2 * a + 0.5) + 0.022 * math.cos(3 * a - 0.2)
    ex, ey = FISH_A * rr * math.cos(a), FISH_B * rr * math.sin(a)
    rx, ry = _rot2(ex, ey, FISH_ROT_DEG)
    x = FISH_CENTER[0] + rx
    y = FISH_CENTER[1] + ry
    z = FISH_Z0 + 0.165 * math.sin(2 * a + 0.75) + 0.045 * math.cos(3 * a + 0.35)
    return (x, y, z)


def fish_tangent(u: float):
    e = 1e-4
    p1 = fish_path(u + e)
    p0 = fish_path(u - e)
    d = [p1[i] - p0[i] for i in range(3)]
    n = math.sqrt(sum(v * v for v in d)) or 1.0
    return tuple(v / n for v in d)


def _fish_profiles():
    phases, lanes, zoffs, scales = [], [], [], []
    for j in range(FISH_COUNT):
        phases.append((j / FISH_COUNT + 0.011 * math.sin(2.3 * j + 0.4)) % 1.0)
        lanes.append(1.12 * [0.0, 0.062, -0.058, 0.030, -0.030, 0.090, -0.086, 0.015, -0.015, 0.046, -0.044, 0.078, -0.072, 0.024, -0.022][j])
        zoffs.append(0.036 * math.sin(1.7 * j + 0.6))
        scales.append(1.14 * [1.08, 0.92, 1.20, 1.00, 0.86, 1.12, 0.96, 1.18, 0.90, 1.04, 0.88, 1.14, 0.98, 1.22, 0.94][j])
    return phases, lanes, zoffs, scales


FISH_PHASES, FISH_LANES, FISH_ZOFFS, FISH_SCALES = _fish_profiles()


def fish_pose(j: int, loop_fraction: float):
    """World position and heading basis for fish j at loop fraction t in [0,1)."""
    u = (FISH_PHASES[j] + loop_fraction) % 1.0
    px, py, pz = fish_path(u)
    tx, ty, tz = fish_tangent(u)
    # lane offset along the horizontal normal, plus a gentle individual bob (periodic in u)
    nl = math.hypot(tx, ty) or 1.0
    nx, ny = -ty / nl, tx / nl
    lane = FISH_LANES[j] * (1.0 + 0.20 * math.sin(TWO_PI * (2 * u + 0.31 * j)))
    bob = FISH_ZOFFS[j] * math.cos(TWO_PI * (2 * u + 0.17 * j))
    pos = (px + nx * lane, py + ny * lane, pz + bob)
    return pos, (tx, ty, tz), u


# --------------------------------------------------------------------------- kelp
KELP_COUNT = 9
KELP_SPECS = [
    # name, x, y, height, ribbons [(lateral, lean, height_frac, phase_deg, width_scale)], sway amp X/Y deg, phase
    {"name": "Kelp_01", "x": -1.00, "y": 0.34, "h": 0.71, "blades": [(-0.035, -0.02, 1.00, 0, 1.0), (0.045, 0.05, 0.74, 40, 0.85)], "amp": (5.6, 4.2), "phase": 0.00, "tint": 0},
    {"name": "Kelp_02", "x": -0.86, "y": 0.60, "h": 0.85, "blades": [(-0.04, 0.02, 1.00, 0, 1.0), (0.04, -0.04, 0.80, 55, 0.9), (0.0, 0.07, 0.62, 20, 0.75)], "amp": (6.2, 4.6), "phase": 0.11, "tint": 1},
    {"name": "Kelp_03", "x": -0.55, "y": 0.80, "h": 0.77, "blades": [(0.035, 0.03, 1.00, 0, 1.0), (-0.045, -0.03, 0.72, 60, 0.82)], "amp": (5.0, 4.8), "phase": 0.24, "tint": 2},
    {"name": "Kelp_04", "x": -0.24, "y": 0.95, "h": 0.63, "blades": [(0.03, -0.04, 1.00, 0, 1.0), (-0.04, 0.04, 0.78, 45, 0.85)], "amp": (5.8, 3.8), "phase": 0.37, "tint": 0},
    {"name": "Kelp_05", "x": 0.20, "y": 0.93, "h": 0.83, "blades": [(-0.035, 0.03, 1.00, 0, 1.0), (0.045, -0.03, 0.76, 50, 0.9), (-0.01, -0.06, 0.60, 25, 0.72)], "amp": (6.0, 4.4), "phase": 0.52, "tint": 1},
    {"name": "Kelp_06", "x": 0.56, "y": 0.79, "h": 0.71, "blades": [(0.035, 0.02, 1.00, 0, 1.0), (-0.045, -0.02, 0.70, 58, 0.84)], "amp": (5.2, 4.6), "phase": 0.66, "tint": 2},
    {"name": "Kelp_07", "x": 0.93, "y": 0.48, "h": 0.86, "blades": [(0.04, -0.02, 1.00, 0, 1.0), (-0.04, 0.04, 0.78, 48, 0.9), (0.01, 0.06, 0.60, 22, 0.72)], "amp": (6.3, 4.3), "phase": 0.80, "tint": 0},
    {"name": "Kelp_08", "x": 1.04, "y": 0.06, "h": 0.64, "blades": [(-0.03, 0.03, 1.00, 0, 1.0), (0.04, -0.03, 0.74, 44, 0.85)], "amp": (5.4, 3.9), "phase": 0.91, "tint": 1},
    {"name": "Kelp_09", "x": -0.94, "y": -0.27, "h": 0.59, "blades": [(0.03, -0.02, 1.00, 0, 1.0), (-0.04, 0.03, 0.72, 52, 0.82)], "amp": (5.7, 4.1), "phase": 0.30, "tint": 2},
]


def kelp_sway(idx: int, loop_fraction: float):
    """Euler XYZ (radians) for strand idx at loop fraction t (period 1)."""
    s = KELP_SPECS[idx]
    ax, ay = s["amp"]
    p = s["phase"]
    a = TWO_PI * (loop_fraction + p)
    rx = math.radians(ax) * math.sin(a)
    ry = math.radians(ay) * math.sin(a + 1.15) + math.radians(ay * 0.35) * math.sin(2 * a + 0.4)
    rz = math.radians(1.6) * math.sin(a + 0.6)
    return (rx, ry, rz)


# --------------------------------------------------------------------------- corals
CORAL_CLUSTERS = [
    {"name": "Coral_01_Staghorn_Red", "kind": "branch", "x": -0.88, "y": 0.44, "yaw": 20.0, "scale": 1.21, "palette": ("Coral_Red", "Coral_RedTip")},
    {"name": "Coral_02_Staghorn_Rose", "kind": "branch", "x": -0.25, "y": -0.80, "yaw": 140.0, "scale": 1.03, "palette": ("Coral_Rose", "Coral_RoseTip")},
    {"name": "Coral_03_Staghorn_Violet", "kind": "branch", "x": 0.88, "y": 0.27, "yaw": 250.0, "scale": 1.12, "palette": ("Coral_Violet", "Coral_VioletTip")},
    {"name": "Coral_04_Brain_Salmon", "kind": "brain", "x": -0.62, "y": -0.55, "yaw": 10.0, "scale": 1.18, "palette": ("Coral_Salmon", "Coral_SalmonGroove")},
    {"name": "Coral_05_Brain_Amber", "kind": "brain", "x": 0.99, "y": -0.24, "yaw": 75.0, "scale": 1.06, "palette": ("Coral_Amber", "Coral_AmberGroove")},
    {"name": "Coral_06_Tube_Orange", "kind": "tube", "x": 0.10, "y": -0.88, "yaw": -15.0, "scale": 1.12, "palette": ("Coral_Orange", "Coral_OrangeRim")},
    {"name": "Coral_07_Tube_Magenta", "kind": "tube", "x": -0.97, "y": 0.05, "yaw": 60.0, "scale": 1.14, "palette": ("Coral_Magenta", "Coral_MagentaRim")},
    {"name": "Coral_08_Tube_Purple", "kind": "tube", "x": 0.46, "y": 0.84, "yaw": 200.0, "scale": 1.05, "palette": ("Coral_Purple", "Coral_PurpleRim")},
    {"name": "Coral_09_Fan_Orchid", "kind": "fan", "x": -0.32, "y": 0.92, "yaw": 8.0, "scale": 1.18, "palette": ("Coral_Orchid", "Coral_OrchidTip")},
    {"name": "Coral_10_Fan_Coral", "kind": "fan", "x": 0.03, "y": 0.97, "yaw": -22.0, "scale": 1.06, "palette": ("Coral_Pink", "Coral_PinkTip")},
]
CORAL_COUNT = len(CORAL_CLUSTERS)

# --------------------------------------------------------------------------- palette (sRGB hex)
PALETTE = {
    # sand top
    "Sand_Cream": ("#F7D998", 0.0, 0.92, None), "Sand_Gold": ("#EEB85F", 0.0, 0.92, None),
    "Sand_Warm": ("#DF9F50", 0.0, 0.92, None), "Sand_Shade": ("#C58547", 0.0, 0.94, None),
    "Sand_Wet": ("#A06F46", 0.0, 0.9, None),
    # slab rim strata
    "Rim_Sand": ("#C0905F", 0.0, 0.95, None), "Rim_Terracotta": ("#A8604A", 0.0, 0.95, None),
    "Rim_Plum": ("#76506C", 0.0, 0.95, None), "Rim_Slate": ("#4B557C", 0.0, 0.95, None),
    "Rim_Deep": ("#2F3A5E", 0.0, 0.95, None), "Rim_Teal": ("#2D8783", 0.0, 0.9, None),
    "Rock_Bottom": ("#232B46", 0.0, 0.95, None),
    # wreck wood
    "Wood_Dark": ("#4B2D20", 0.0, 0.88, None), "Wood_Walnut": ("#663C26", 0.0, 0.86, None),
    "Wood_Oak": ("#7E4E2C", 0.0, 0.84, None), "Wood_Plank": ("#9C683B", 0.0, 0.82, None),
    "Wood_Sun": ("#BB8550", 0.0, 0.8, None), "Wood_Bleach": ("#D2A26C", 0.0, 0.8, None),
    "Wood_Raw": ("#E9C089", 0.0, 0.78, None), "Wood_Gunwale": ("#583423", 0.0, 0.82, None),
    "Wood_Rib": ("#6D4328", 0.0, 0.86, None), "Deck_Light": ("#C1935E", 0.0, 0.84, None),
    "Deck_Mid": ("#A77647", 0.0, 0.84, None), "Deck_Dark": ("#895B38", 0.0, 0.86, None),
    "Wood_Hold": ("#33231D", 0.0, 0.92, None), "Wood_Moss": ("#4E7A54", 0.0, 0.9, None),
    "Wood_Barnacle": ("#2F8A7C", 0.0, 0.86, None), "Sail_Canvas": ("#F4E4C2", 0.0, 0.92, ("#E8D3A4", 0.08)),
    "Sail_Shadow": ("#CDB68B", 0.0, 0.92, None),
    "Porthole_Glass": ("#162B3D", 0.25, 0.12, ("#0F3B55", 0.15)),
    # shells & starfish
    "Shell_Peach": ("#FFD7C2", 0.0, 0.55, ("#FF9A78", 0.06)), "Shell_Pink": ("#FFB7C9", 0.0, 0.55, ("#FF7FA6", 0.06)),
    "Shell_Cream": ("#FFF1D8", 0.0, 0.55, None),
    "Starfish_Coral": ("#FF8A5B", 0.0, 0.62, ("#9E3A1B", 0.07)), "Starfish_Rose": ("#FF6FA3", 0.0, 0.62, ("#8E2257", 0.07)),
    # metals & glow
    "Metal_Iron": ("#3D4554", 0.6, 0.5, None), "Metal_DarkIron": ("#282D39", 0.55, 0.55, None),
    "Metal_Brass": ("#C9973F", 0.8, 0.32, None), "Metal_Rust": ("#8C5B3D", 0.3, 0.75, None),
    "Gold_Coin": ("#FFD84A", 0.62, 0.24, ("#FFAE1E", 0.42)),
    "Gold_Trim": ("#FFC63E", 0.7, 0.3, ("#FFA51F", 0.22)),
    "Gold_Goblet": ("#FFD24E", 0.68, 0.24, ("#FFAE24", 0.32)),
    "Lantern_Warm": ("#FFD37A", 0.0, 0.4, ("#FFB347", 2.8)),
    "Window_Glow": ("#FFD98A", 0.0, 0.45, ("#FFB24A", 1.4)),
    # chest
    "Chest_Wood": ("#7B4326", 0.0, 0.82, None), "Chest_WoodDark": ("#592E1C", 0.0, 0.86, None),
    "Chest_Red": ("#8E3A2E", 0.0, 0.82, None),
    # gems
    "Gem_Ruby": ("#FF2E5B", 0.15, 0.12, ("#FF1F4C", 0.5)),
    "Gem_Emerald": ("#22E08A", 0.15, 0.12, ("#19D67B", 0.42)),
    "Gem_Sapphire": ("#3F7DFF", 0.15, 0.12, ("#2F6BFF", 0.42)),
    "Gem_Amethyst": ("#B05CFF", 0.15, 0.12, ("#9A45FF", 0.42)),
    # coral
    "Coral_Red": ("#F2463A", 0.0, 0.62, ("#7A150F", 0.08)), "Coral_RedTip": ("#FF9C80", 0.0, 0.6, ("#FF6A4A", 0.12)),
    "Coral_Rose": ("#FF5E8C", 0.0, 0.6, ("#8E1F45", 0.08)), "Coral_RoseTip": ("#FFC2D4", 0.0, 0.6, ("#FF88AC", 0.1)),
    "Coral_Violet": ("#9859E8", 0.0, 0.6, ("#3D1E78", 0.08)), "Coral_VioletTip": ("#D9BCFF", 0.0, 0.6, ("#A97BFF", 0.1)),
    "Coral_Salmon": ("#FF5A6A", 0.0, 0.62, ("#8A2530", 0.06)), "Coral_SalmonGroove": ("#D8324C", 0.0, 0.66, ("#7A1528", 0.06)),
    "Coral_Amber": ("#FFA13D", 0.0, 0.62, ("#8E4A0F", 0.06)), "Coral_AmberGroove": ("#F0742B", 0.0, 0.66, ("#8A3C10", 0.06)),
    "Coral_Orange": ("#FF8838", 0.0, 0.6, ("#8E3E10", 0.08)), "Coral_OrangeRim": ("#FFD28E", 0.0, 0.55, ("#FFA24A", 0.12)),
    "Coral_Magenta": ("#E34BA8", 0.0, 0.6, ("#6E1550", 0.08)), "Coral_MagentaRim": ("#FFA8DC", 0.0, 0.55, ("#FF6CC2", 0.1)),
    "Coral_Purple": ("#8B4CDF", 0.0, 0.6, ("#35196B", 0.08)), "Coral_PurpleRim": ("#C7A2FF", 0.0, 0.55, ("#9C6BFF", 0.1)),
    "Coral_Orchid": ("#B44DFF", 0.0, 0.6, ("#4E1683", 0.08)), "Coral_OrchidTip": ("#EAC8FF", 0.0, 0.55, ("#C27CFF", 0.1)),
    "Coral_Pink": ("#FF4E80", 0.0, 0.6, ("#8A1840", 0.08)), "Coral_PinkTip": ("#FFB8C8", 0.0, 0.55, ("#FF7FA4", 0.1)),
    "Coral_TubeInside": ("#3A1C3A", 0.0, 0.85, None),
    # kelp
    "Kelp_Deep": ("#126A47", 0.0, 0.55, ("#052E1E", 0.07)), "Kelp_Green": ("#1E9A54", 0.0, 0.55, ("#0B4524", 0.07)),
    "Kelp_Lime": ("#72C844", 0.0, 0.55, ("#3C7A1C", 0.07)), "Kelp_Olive": ("#9DB63C", 0.0, 0.55, ("#566B16", 0.07)),
    "Kelp_Teal": ("#128A70", 0.0, 0.55, ("#064538", 0.07)),
    # fish
    "Fish_Body": ("#FF6412", 0.0, 0.48, ("#B84A0A", 0.06)), "Fish_Belly": ("#FFE8B8", 0.0, 0.45, ("#E0A052", 0.06)),
    "Fish_Fin": ("#FFD21F", 0.0, 0.45, ("#FF9E1C", 0.10)), "Fish_Eye": ("#1B1424", 0.0, 0.3, None),
    # fx (GLB depth / caustic approximation)
    "FX_CausticGlow": ("#8FF6F0", 0.0, 0.5, ("#6FF2EC", 1.05)),
    "FX_Shaft": ("#B4F4FF", 0.0, 0.5, ("#8FE8FF", 0.7)),
    "FX_Bubble": ("#D2F7FF", 0.0, 0.08, ("#9FE8FF", 0.3)),
}
ALPHA_MATERIALS = {"FX_CausticGlow": 0.37, "FX_Shaft": 0.045, "FX_Bubble": 0.36}


def hex_to_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(h: str):
    r, g, b = hex_to_rgb(h)
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), 1.0)
