"""Shared, pure-Python specification for Demon-Sealing Pagoda.

Used by the builder, exporter, renderer and the read-only audit.  Geometry
numbers live here once so the saved scene, the GLB and the measurements can be
compared without magic constants scattered through the scripts.
"""
from __future__ import annotations

import math
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
GLB_PATH = os.path.join(ROOT, "model.glb")
REPORT_PATH = os.path.join(ROOT, "assets", "report.json")
GLB_REPORT_PATH = os.path.join(ROOT, "assets", "glb_report.json")
RENDERS_DIR = os.path.join(ROOT, "renders")

TAU = 2.0 * math.pi
RAD = math.radians
DEG = math.degrees

PROJECT = "demon-sealing-pagoda"
TITLE = "Demon-Sealing Pagoda"
ROOT_EMPTY = "DemonSealingPagoda"
DIORAMA_COLL = "DemonSealingPagoda"
STUDIO_COLL = "Studio"
VOLUME_COLL = "Energy_Volumes"

# ---------------------------------------------------------------------------
# Pagoda dimensions (metres, Blender Z-up, axis at world origin)
# ---------------------------------------------------------------------------
STOREY_COUNT = 7
RADIUS_RATIO = 0.9
EAVE_RADII = tuple(round(0.6 * (RADIUS_RATIO ** k), 10) for k in range(STOREY_COUNT))
BODY_RATIO = 0.58                       # wall apothem / eave circumradius
STOREY_BASE_Z = 0.180                   # base top
STOREY_PITCH = 0.266
BODY_HEIGHT = 0.218
EAVE_Z_OFFSET = 0.202                   # eave mid-edge relative to storey base
ROOF_RISE = 0.072
CORNER_LIFT = 0.058
ROOF_RINGS = ((1.00, 0.000), (0.84, 0.018), (0.66, 0.045), (0.55, 0.072))
PAGODA_TOP_Z = 2.400
ROOF7_TOP_Z = STOREY_BASE_Z + (STOREY_COUNT - 1) * STOREY_PITCH + EAVE_Z_OFFSET + ROOF_RISE
CORNER_ANGLES_DEG = tuple(-22.5 + 45.0 * c for c in range(8))
FACE_NORMALS_DEG = tuple(45.0 * f for f in range(8))
OCT_APOTHEM = math.cos(RAD(22.5))

ROOF_SHELL_MATS = ("Roof_Charcoal", "Roof_Teal", "Roof_Highlight", "Roof_Edge")
WALL_MATS = ("Wall_Plaster", "Wall_Plaster_Shade")
ROOF_MATERIAL_PREFIXES = ("Roof_",)


def storey_base_z(storey: int) -> float:
    """storey is 1..7."""
    return STOREY_BASE_Z + (storey - 1) * STOREY_PITCH


def storey_eave_radius(storey: int) -> float:
    return EAVE_RADII[storey - 1]


def storey_apothem(storey: int) -> float:
    return EAVE_RADII[storey - 1] * BODY_RATIO


def storey_eave_z(storey: int) -> float:
    return storey_base_z(storey) + EAVE_Z_OFFSET


# ---------------------------------------------------------------------------
# Bells: 56, eight per storey, sway loop 60 frames at 24 fps
# ---------------------------------------------------------------------------
BELLS_PER_STOREY = 8
BELL_COUNT = STOREY_COUNT * BELLS_PER_STOREY
BELL_PIVOT_BELOW_TIP = 0.004
BELL_SWING_AXIS = "rotation_euler.x"
FPS = 24
LOOP_FRAMES = 60
FRAME_START = 1
FRAME_END = FRAME_START + LOOP_FRAMES      # frame 61 repeats frame 1
CLIP_NAME = "Bells_Sway_60f"
BELL_AMP_MIN_DEG = 6.0
BELL_AMP_MAX_DEG = 11.0


def bell_name(storey: int, corner: int) -> str:
    return f"Bell_S{storey}_C{corner + 1:02d}"


def bell_pivot_world(storey: int, corner: int) -> tuple[float, float, float]:
    a = RAD(CORNER_ANGLES_DEG[corner])
    r = storey_eave_radius(storey)
    z = (storey_base_z(storey) + EAVE_Z_OFFSET + CORNER_LIFT - BELL_PIVOT_BELOW_TIP)
    return (r * math.cos(a), r * math.sin(a), z)


def bell_tangent_z_rot(storey: int, corner: int) -> float:
    return RAD(CORNER_ANGLES_DEG[corner]) + math.pi / 2.0


def bell_phase_rad(storey: int, corner: int) -> float:
    return TAU * ((corner / BELLS_PER_STOREY + storey / (2.0 * STOREY_COUNT)) % 1.0)


def bell_amplitude_deg(storey: int, corner: int) -> float:
    raw = 8.5 + 1.8 * math.sin(TAU * (corner / BELLS_PER_STOREY + 0.37 * storey + 0.19))
    return round(min(BELL_AMP_MAX_DEG - 0.2, max(BELL_AMP_MIN_DEG + 0.2, raw)), 4)


def bell_sway_rad(storey: int, corner: int, frame: int) -> float:
    theta = TAU * (frame - FRAME_START) / LOOP_FRAMES + bell_phase_rad(storey, corner)
    return RAD(bell_amplitude_deg(storey, corner)) * math.sin(theta)


def bell_rows():
    rows = []
    for s in range(1, STOREY_COUNT + 1):
        for c in range(BELLS_PER_STOREY):
            rows.append({
                "name": bell_name(s, c),
                "storey": s,
                "corner": c,
                "pivot": bell_pivot_world(s, c),
                "rot_z": bell_tangent_z_rot(s, c),
                "amplitude_deg": bell_amplitude_deg(s, c),
                "phase_rad": bell_phase_rad(s, c),
            })
    return rows


# ---------------------------------------------------------------------------
# Talismans: 36, paper 0.055 x 0.160 m, seven raised glyph strokes each
# ---------------------------------------------------------------------------
TALISMAN_COUNT = 36
TALISMAN_W = 0.055
TALISMAN_H = 0.160
TALISMAN_Z_OFFSET = 0.108               # centre above storey base
PILLAR_HALF_TANGENT = 0.020             # corner pillars intrude 2 cm into each face edge
PAPER_EDGE_PROUD = 0.0014
PAPER_CREASE_PROUD = 0.0028
GLYPH_Y0 = 0.0054                       # back of glyph stroke, local -Y is outward
GLYPH_Y1 = 0.0064                       # front of glyph stroke
GLYPH_STROKES = 7
TALISMAN_FACE_PLAN = {
    1: {7: 2, 0: 2, 6: 2, 1: 1},
    2: {7: 2, 0: 2, 6: 1, 1: 1},
    3: {7: 2, 0: 1, 6: 1, 1: 1},
    4: {7: 2, 0: 1, 6: 1, 5: 1},
    5: {7: 1, 0: 2, 6: 1, 2: 1},
    6: {7: 1, 0: 1, 6: 1, 1: 1},
    7: {7: 1, 0: 1, 6: 1, 1: 1},
}


def talisman_rows():
    rows = []
    idx = 0
    for s in range(1, STOREY_COUNT + 1):
        A = storey_apothem(s)
        face_w = 2.0 * A * math.tan(RAD(22.5))
        for face, count in sorted(TALISMAN_FACE_PLAN[s].items(), key=lambda kv: (-(kv[0] in (7, 0, 6)), kv[0])):
            alpha = RAD(FACE_NORMALS_DEG[face])
            n = (math.cos(alpha), math.sin(alpha))
            t = (-math.sin(alpha), math.cos(alpha))
            if count == 1:
                offsets = [0.0]
            else:
                half_face = 0.5 * face_w
                span = min(0.076, half_face - PILLAR_HALF_TANGENT - 0.0070 - 0.5 * TALISMAN_W * 1.0001)
                offsets = [-span, span]
            for slot, u in enumerate(offsets):
                idx += 1
                zc = storey_base_z(s) + TALISMAN_Z_OFFSET
                loc = (A * n[0] + u * t[0], A * n[1] + u * t[1], zc)
                rows.append({
                    "name": f"Talisman_S{s}_{idx:02d}",
                    "index": idx,
                    "storey": s,
                    "face": face,
                    "normal_deg": FACE_NORMALS_DEG[face],
                    "apothem": A,
                    "u": u,
                    "z": zc,
                    "loc": loc,
                    "rot_z": alpha + math.pi / 2.0,
                    "scale": 1.0 + 0.025 * math.sin(1.7 * idx),
                })
    return rows


def _slanted_bar(p0, p1, halfwidth):
    """CCW parallelogram along the segment p0 -> p1."""
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    ln = math.hypot(dx, dz)
    nx, nz = -dz / ln * halfwidth, dx / ln * halfwidth
    return [(p0[0] - nx, p0[1] - nz), (p1[0] - nx, p1[1] - nz),
            (p1[0] + nx, p1[1] + nz), (p0[0] + nx, p0[1] + nz)]


def glyph_stroke_polygons():
    """Seven disjoint glyph strokes as CCW polygons in talisman local (x, z).

    Each stroke is one simple polygon extruded as a thin prism, so the glyph
    has exactly seven edge-connected components.  Together they read as a
    faux Daoist fu command: command bar, paired hooks, cross, thunder zigzag,
    seal stamp and a bottom binding U.
    """
    return [
        # 1: top command bar
        [(-0.020, 0.057), (0.020, 0.057), (0.020, 0.0605), (-0.020, 0.0605)],
        # 2: left descending hook (L)
        [(-0.0185, 0.030), (-0.0030, 0.030), (-0.0030, 0.0335),
         (-0.0150, 0.0335), (-0.0150, 0.052), (-0.0185, 0.052)],
        # 3: right descending hook (reversed L)
        [(0.0020, 0.039), (0.0185, 0.039), (0.0185, 0.052),
         (0.0150, 0.052), (0.0150, 0.0425), (0.0020, 0.0425)],
        # 4: central spine and crossbar
        [(-0.0020, -0.012), (0.0020, -0.012), (0.0020, 0.004),
         (0.0140, 0.004), (0.0140, 0.0075), (0.0020, 0.0075),
         (0.0020, 0.024), (-0.0020, 0.024), (-0.0020, 0.0075),
         (-0.0140, 0.0075), (-0.0140, 0.004), (-0.0020, 0.004)],
        # 5: thunder zigzag (slanted slash)
        _slanted_bar((-0.0175, -0.0190), (-0.0085, -0.0370), 0.0021),
        # 6: seal stamp (filled diamond)
        [(0.0000, -0.0190), (0.0110, -0.0285), (0.0220, -0.0190), (0.0110, -0.0095)],
        # 7: bottom binding U
        [(-0.0210, -0.0640), (0.0150, -0.0640), (0.0150, -0.0530),
         (0.0115, -0.0530), (0.0115, -0.0605), (-0.0175, -0.0605),
         (-0.0175, -0.0470), (-0.0210, -0.0470)],
    ]


# ---------------------------------------------------------------------------
# Base, posts, chains
# ---------------------------------------------------------------------------
BASE_HALF = 1.0
BASE_HEIGHT = 0.180
BASE_CORE_HALF = 0.968
BASE_CORE_TOP = 0.084
POST_XY = ((-0.84, -0.84), (0.84, -0.84), (0.84, 0.84), (-0.84, 0.84))
POST_HALF = 0.036
POST_SHAFT_TOP = 0.385
POST_CAP_HALF = 0.054
POST_CAP_TOP = 0.427
POST_APEX_Z = 0.448

CHAIN_ANCHOR_Z = 0.360
CHAIN_INNER_R = storey_apothem(1) + 0.012      # 0.360 m from axis
CHAIN_OUTER_R = 0.84 * math.sqrt(2.0) - POST_HALF - 0.008     # 1.1439 m
CHAIN_SAG_CENTER = 0.120
CHAIN_LINK_COUNT = 30
CHAIN_LINK_MAJOR_T = 0.0155
CHAIN_LINK_MAJOR_B = 0.0100
CHAIN_LINK_TUBE_R = 0.0032
CHAIN_MAJOR_SEGS = 6
CHAIN_MINOR_SEGS = 4
CHAIN_ANGLES_DEG = (45.0, 135.0, 225.0, 315.0)
CHAIN_NAMES = ("Chain_1", "Chain_2", "Chain_3", "Chain_4")


def _solve_cosh_sag(half_span: float, sag: float) -> float:
    lo, hi = 1e-4, 50.0
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        if mid * (math.cosh(half_span / mid) - 1.0) > sag:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


CHAIN_HALF_SPAN = 0.5 * (CHAIN_OUTER_R - CHAIN_INNER_R)
CHAIN_A = _solve_cosh_sag(CHAIN_HALF_SPAN, CHAIN_SAG_CENTER)     # ~0.659
CHAIN_U_C = 0.5 * (CHAIN_INNER_R + CHAIN_OUTER_R)
CHAIN_Z_MIN = CHAIN_ANCHOR_Z - CHAIN_SAG_CENTER
CHAIN_C = CHAIN_Z_MIN - CHAIN_A       # additive constant in a*cosh((r-uc)/a) + c
CHAIN_ARC_LENGTH = 2.0 * CHAIN_A * math.sinh(CHAIN_HALF_SPAN / CHAIN_A)


def chain_catenary_z(r: float, a: float | None = None, uc: float | None = None, c: float | None = None) -> float:
    """z at radial coordinate r for the symmetric chain (or a fitted one)."""
    if a is None:
        a = CHAIN_A
    if uc is None:
        uc = CHAIN_U_C
    if c is None:
        c = CHAIN_C
    return a * math.cosh((r - uc) / a) + c


def chain_link_centers():
    """List of (s, r, z) for the link centres, equal arc length along the catenary."""
    pitch = CHAIN_ARC_LENGTH / CHAIN_LINK_COUNT
    half_s = 0.5 * CHAIN_ARC_LENGTH
    rows = []
    for j in range(CHAIN_LINK_COUNT):
        s = (j + 0.5) * pitch - half_s
        u = CHAIN_A * math.asinh(s / CHAIN_A)
        r = CHAIN_U_C + u
        rows.append((s, r, chain_catenary_z(r)))
    return rows


# ---------------------------------------------------------------------------
# Crack energy: live Principled Volume domains + exportable opaque stand-ins
# ---------------------------------------------------------------------------
VOLUME_COUNT = 8
WISP_COUNT = 32
CRACK_SEAM_Z = 0.128
VIOLET_HEX = "#A64BFF"
VIOLET_SEAM_HEX = "#9A3CFF"
WISP_HEX = "#B24DFF"

# name, centre xyz, half-extents xyz
VOLUME_DOMAINS = (
    ("Volume_CrackEnergy_01", (-0.655, -0.480, 0.146), (0.024, 0.270, 0.040)),
    ("Volume_CrackEnergy_02", (-0.130, -0.555, 0.150), (0.026, 0.235, 0.042)),
    ("Volume_CrackEnergy_03", (0.345, -0.245, 0.148), (0.028, 0.225, 0.040)),
    ("Volume_CrackEnergy_04", (-0.060, -0.635, 0.154), (0.285, 0.024, 0.036)),
    ("Volume_CrackEnergy_05", (-0.380, -0.165, 0.150), (0.225, 0.024, 0.038)),
    ("Volume_CrackEnergy_06", (0.365, 0.095, 0.148), (0.026, 0.200, 0.040)),
    ("Volume_CrackEnergy_07", (-0.610, 0.095, 0.148), (0.024, 0.195, 0.038)),
    ("Volume_CrackEnergy_08", (0.555, -0.972, 0.142), (0.200, 0.024, 0.048)),
)
VOLUME_MATS = (
    # name, density, emission strength, emission hex
    ("Demon_Vol_Dense", 7.0, 7.5, "#A64BFF"),
    ("Demon_Vol_Wispy", 4.5, 5.5, "#9A3CFF"),
)
VOLUME_MAT_BY_INDEX = (0, 0, 0, 1, 1, 1, 1, 0)

# ---------------------------------------------------------------------------
# Studio / render
# ---------------------------------------------------------------------------
HERO_AZ_DEG = 22.0          # camera azimuth measured from +X toward -Y
HERO_EL_DEG = 22.0
HERO_RES = (1200, 1500)
HERO_MARGIN = 1.10
HERO_EXPOSURE = 0.55
SUN_TO_DIR = (0.40, -0.64, 0.66)
SUN_ENERGY = 3.2
SUN_COLOR_HEX = "#A8C2FF"
SUN_ANGLE_DEG = 2.2
WORLD_COLOR_HEX = "#0A0B20"
WORLD_STRENGTH = 0.32
WARM_LIGHT_HEX = "#FFB45A"
VIEWER = {
    "defaultView": "hero",
    "exposure": 1.00,
    "bloom": 0.50,
    "bloomThreshold": 0.80,
    "environmentIntensity": 0.90,
}


def hero_direction(az_deg: float = HERO_AZ_DEG, el_deg: float = HERO_EL_DEG):
    az, el = RAD(az_deg), RAD(el_deg)
    return (math.cos(el) * math.cos(az), -math.cos(el) * math.sin(az), math.sin(el))


def hero_direction_three():
    d = hero_direction()
    x, y, z = d
    v = (x, z, -y)
    n = math.sqrt(sum(c * c for c in v))
    return [round(c / n, 4) for c in v]


# ---------------------------------------------------------------------------
# Palette: name -> (base hex, roughness, metallic, emission hex or None, emission strength)
# Every exported material is OPAQUE Principled BSDF; volumes are handled separately.
# ---------------------------------------------------------------------------
PALETTE = {
    # base
    "Stone_Core": ("#0A0C15", 0.94, 0.0, None, 0.0),
    "Stone_SlabSide": ("#202734", 0.90, 0.0, None, 0.0),
    "Stone_Base_A": ("#45515F", 0.86, 0.0, None, 0.0),
    "Stone_Base_B": ("#343F4E", 0.88, 0.0, None, 0.0),
    "Stone_Base_C": ("#525F6E", 0.84, 0.0, None, 0.0),
    "Stone_Base_D": ("#3C4757", 0.88, 0.0, None, 0.0),
    "Stone_Post": ("#58616E", 0.84, 0.0, None, 0.0),
    "Stone_Post_Dark": ("#3D4653", 0.88, 0.0, None, 0.0),
    "Stone_Post_Cap": ("#707986", 0.80, 0.0, None, 0.0),
    # pagoda
    "Wall_Plaster": ("#9A8165", 0.86, 0.0, None, 0.0),
    "Wall_Plaster_Shade": ("#6C5D53", 0.88, 0.0, None, 0.0),
    "Vermilion": ("#B33A2C", 0.62, 0.0, None, 0.0),
    "Vermilion_Dark": ("#79251F", 0.70, 0.0, None, 0.0),
    "Vermilion_Hi": ("#D4563B", 0.58, 0.0, None, 0.0),
    "Wood_Dark": ("#2A1B22", 0.80, 0.0, None, 0.0),
    "Wood_Mid": ("#4A2E2B", 0.80, 0.0, None, 0.0),
    "Roof_Edge": ("#0B141C", 0.70, 0.0, None, 0.0),
    "Roof_Charcoal": ("#15242F", 0.58, 0.0, None, 0.0),
    "Roof_Teal": ("#1B4C4C", 0.52, 0.0, None, 0.0),
    "Roof_Highlight": ("#2B726B", 0.48, 0.0, None, 0.0),
    "Roof_Under": ("#0A1018", 0.84, 0.0, None, 0.0),
    "Shoji_Glow": ("#9C6437", 0.60, 0.0, "#FFA348", 1.05),
    # metals
    "Bronze_Gold": ("#C8923A", 0.34, 0.82, None, 0.0),
    "Bronze_Bright": ("#F1BD58", 0.28, 0.86, None, 0.0),
    "Bronze_Dark": ("#7D5526", 0.42, 0.72, None, 0.0),
    "Bell_Bronze": ("#C68B36", 0.30, 0.80, None, 0.0),
    "Bell_Rim": ("#F0BF5C", 0.26, 0.86, None, 0.0),
    "Bell_Dark": ("#4B331C", 0.50, 0.60, None, 0.0),
    "Iron_Dark": ("#343842", 0.56, 0.68, None, 0.0),
    "Iron_Mid": ("#505662", 0.48, 0.74, None, 0.0),
    # talismans
    "Talisman_Paper": ("#F4D24E", 0.80, 0.0, "#F4D24E", 0.80),
    "Talisman_Glyph": ("#FF2E1F", 0.55, 0.0, "#FF2E1F", 7.0),
    # violet demonic energy (opaque GLB stand-ins)
    "Crack_Seam_Violet": ("#7B2FE0", 0.50, 0.0, "#A64BFF", 7.4),
    "Demon_Wisp_Violet": ("#8B3DF0", 0.45, 0.0, "#B24DFF", 4.8),
}
