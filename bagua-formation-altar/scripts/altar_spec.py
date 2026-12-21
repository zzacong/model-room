"""Shared pure-Python specification for Bagua Formation Altar.

Every script (build, export, render, audit) imports the targets from here so
the geometry, the animation and the checks can never drift apart.  Nothing in
this module measures anything: all reported figures come from the saved
artifacts.
"""
from __future__ import annotations

import math
import os

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPTS_DIR)
BLEND_PATH = os.path.join(PROJECT_ROOT, "scene.blend")
GLB_PATH = os.path.join(PROJECT_ROOT, "model.glb")
MANIFEST_PATH = os.path.join(PROJECT_ROOT, "model.json")
THUMB_PATH = os.path.join(PROJECT_ROOT, "thumbnail.webp")
RENDERS_DIR = os.path.join(PROJECT_ROOT, "renders")
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")
REPORT_PATH = os.path.join(ASSETS_DIR, "report.json")
GLB_REPORT_PATH = os.path.join(ASSETS_DIR, "glb_report.json")

# --------------------------------------------------------------------------- collections / clip
DIORAMA_COLL = "BaguaAltar"
STUDIO_COLL = "Studio"
ROOT_EMPTY = "BaguaAltar"
SCENE_NAME = "BaguaFormationAltarScene"

FPS = 24
FRAME_START = 1
FRAME_END = 121
LOOP_FRAMES = 120
CLIP_NAME = "Bagua_Formation_120f"

# --------------------------------------------------------------------------- platform
TIER_SEGMENTS = 48
TIERS = (
    {"name": "Tier_01", "radius": 1.20, "z0": 0.00, "z1": 0.15},
    {"name": "Tier_02", "radius": 0.90, "z0": 0.15, "z1": 0.30},
    {"name": "Tier_03", "radius": 0.60, "z0": 0.30, "z1": 0.45},
)
TOP_Z = 0.45
TIER_BEVEL_TOP = 0.045     # R - 0.045 = flat top radius
TIER_BEVEL_BOTTOM = 0.035  # R - 0.035 = bottom face radius

# --------------------------------------------------------------------------- taiji inlay
TAIJI_DIAMETER = 0.800
TAIJI_R = 0.400
TAIJI_ARC_R = 0.200        # radius of the two S-curve semicircles
TAIJI_ARC_C = 0.200        # their centres at (+/-0.200, 0)
TAIJI_DOT_R = 0.100        # dots centred on the semicircle centres
TAIJI_Z_TOP = 0.4530       # 3.0 mm proud of the 0.450 top tier
TAIJI_Z_BOTTOM = 0.4504
TAIJI_OUTER_SEGS = 36
TAIJI_ARC_SEGS = 24
TAIJI_DOT_SEGS = 20
TAIJI_RIM = {"name": "Taiji_Rim", "r_inner": 0.404, "r_outer": 0.436, "z_bottom": 0.4502, "z_top": 0.4570, "segments": 48}
TAIJI_MAT_GOLD = "Taiji_Gold"
TAIJI_MAT_AZURE = "Taiji_Azure"

# --------------------------------------------------------------------------- bagua trigrams
TRIGRAM_OBJ = "Trigram_Ring"
TRIGRAM_MAT = "Trigram_Glow"
TRIGRAM_ROWS = (0.480, 0.508, 0.536)   # radial centres: inner (bottom line) -> outer (top line)
TRIGRAM_BAR_HALF_R = 0.008
TRIGRAM_Z_BOTTOM = 0.4505
TRIGRAM_Z_TOP = 0.4540                 # 4.0 mm proud of the 0.450 top tier
TRIGRAM_SOLID_LEN = 0.128
TRIGRAM_BROKEN_GAP = 0.041             # 1.464 x the 0.028 m radial spacing
TRIGRAM_BROKEN_HALF = (TRIGRAM_SOLID_LEN - TRIGRAM_BROKEN_GAP) / 2.0
# King Wen / Later Heaven (后天八卦), traditional Chinese map orientation:
# South (+Y) at the top, reading clockwise.  `lines` is inner -> outer = bottom (初爻) -> top (上爻).
TRIGRAMS = (
    {"name": "Li", "hanzi": "離", "symbol": "☲", "element": "Fire", "azimuth": 90.0, "lines": (1, 0, 1)},
    {"name": "Kun", "hanzi": "坤", "symbol": "☷", "element": "Earth", "azimuth": 45.0, "lines": (0, 0, 0)},
    {"name": "Dui", "hanzi": "兌", "symbol": "☱", "element": "Lake", "azimuth": 0.0, "lines": (1, 1, 0)},
    {"name": "Qian", "hanzi": "乾", "symbol": "☰", "element": "Heaven", "azimuth": 315.0, "lines": (1, 1, 1)},
    {"name": "Kan", "hanzi": "坎", "symbol": "☵", "element": "Water", "azimuth": 270.0, "lines": (0, 1, 0)},
    {"name": "Gen", "hanzi": "艮", "symbol": "☶", "element": "Mountain", "azimuth": 225.0, "lines": (0, 0, 1)},
    {"name": "Zhen", "hanzi": "震", "symbol": "☳", "element": "Thunder", "azimuth": 180.0, "lines": (1, 0, 0)},
    {"name": "Xun", "hanzi": "巽", "symbol": "☴", "element": "Wind", "azimuth": 135.0, "lines": (0, 1, 1)},
)
assert len(TRIGRAMS) == 8 and sum(sum(t["lines"]) for t in TRIGRAMS) == 12

# --------------------------------------------------------------------------- stairways
STAIR_STEP_COUNT = 9
STAIR_RISE = 0.05
STAIR_TREAD = 0.09
STAIR_WIDTH = 0.26
STAIR_TOP_R = 0.60
STAIR_OUTER_R = STAIR_TOP_R + STAIR_STEP_COUNT * STAIR_TREAD   # 1.41
STAIR_NOSING = 0.022
STAIRS = (
    {"name": "Stair_E", "azimuth": 0.0, "cardinal": "E"},
    {"name": "Stair_N", "azimuth": 90.0, "cardinal": "N"},
    {"name": "Stair_W", "azimuth": 180.0, "cardinal": "W"},
    {"name": "Stair_S", "azimuth": 270.0, "cardinal": "S"},
)
RAIL_R_OUT = 1.435
RAIL_R_IN = 0.60
RAIL_T_OFFSET = 0.147
RAIL_HALF_W = 0.017
RAIL_Z_TOP_OUT = 0.10
RAIL_Z_TOP_IN = 0.55
RAIL_Z_BOT_OUT = 0.0
RAIL_Z_BOT_IN = 0.45
RAIL_FINIAL_R = 0.026
RAIL_FINIAL_H = 0.028

# --------------------------------------------------------------------------- formation rings
RINGS = (
    {"name": "Formation_Ring_1", "radius": 0.860, "z": 1.00, "turns": 1, "mat": "Rune_Cyan", "hex": "#35E0FF", "strength": 7.0},
    {"name": "Formation_Ring_2", "radius": 0.620, "z": 1.14, "turns": -2, "mat": "Rune_Gold", "hex": "#FFB53C", "strength": 7.0},
    {"name": "Formation_Ring_3", "radius": 0.400, "z": 1.28, "turns": 3, "mat": "Rune_Violet", "hex": "#B66BFF", "strength": 8.0},
)
RING_MAJOR_SEG = 64
RING_TUBE_R = 0.016
RING_TUBE_SIDES = 8
RING_INNER_OFFSET = 0.040
RING_INNER_TUBE_R = 0.007
RING_INNER_TUBE_SIDES = 8
RING_GLYPH_COUNT = 12
RING_GLYPH_R_OFFSET = 0.062
RING_GLYPH_Z_HALF = 0.0065
RING_GLYPH_PHASE_DEG = 15.0
RING_DIAMOND_R_OFFSET = 0.070
RING_DIAMOND_R = 0.013

# --------------------------------------------------------------------------- flying swords
SWORD_NAMES = tuple(f"Sword_{k:02d}" for k in range(1, 10))
SWORD_ORBIT_R = 1.500
SWORD_Z0 = 1.050
SWORD_BOB = 0.100
SWORD_LENGTH = 0.600
SWORD_TIP_Y = 0.300
SWORD_POMMEL_Y = -0.300
SWORD_GUARD_Y = -0.085

# --------------------------------------------------------------------------- motes
MOTE_OBJ = "Spark_Motes"
MOTE_COUNT = 48
MOTE_SEED = 20261221

# --------------------------------------------------------------------------- materials
# hex colours are sRGB; metallic / roughness are Principled inputs.  Materials
# with "emission" use the same hue for Emission Color with Emission Strength.
MATERIALS = {
    "Altar_Stone_A": {"hex": "#AAC8BE", "metallic": 0.0, "roughness": 0.56},
    "Altar_Stone_B": {"hex": "#8FB0A9", "metallic": 0.0, "roughness": 0.62},
    "Altar_Stone_C": {"hex": "#5E8382", "metallic": 0.0, "roughness": 0.68},
    "Altar_Stone_Light": {"hex": "#D6E8DF", "metallic": 0.0, "roughness": 0.46},
    "Altar_Stone_Dark": {"hex": "#33474C", "metallic": 0.0, "roughness": 0.76},
    "Altar_Gold": {"hex": "#EDBB5C", "metallic": 0.92, "roughness": 0.24},
    "Altar_Gold_Dark": {"hex": "#A0742F", "metallic": 0.88, "roughness": 0.38},
    "Taiji_Gold": {"hex": "#FFE39A", "metallic": 0.0, "roughness": 0.35, "emission": "#FFBE48", "strength": 2.0},
    "Taiji_Azure": {"hex": "#38C8FF", "metallic": 0.0, "roughness": 0.35, "emission": "#1FAEFF", "strength": 2.3},
    "Trigram_Glow": {"hex": "#FFE08F", "metallic": 0.0, "roughness": 0.35, "emission": "#FFC24D", "strength": 2.8},
    "Rune_Cyan": {"hex": "#35E0FF", "metallic": 0.0, "roughness": 0.30, "emission": "#27DCFF", "strength": 7.0},
    "Rune_Gold": {"hex": "#FFB53C", "metallic": 0.0, "roughness": 0.30, "emission": "#FFA828", "strength": 7.0},
    "Rune_Violet": {"hex": "#B66BFF", "metallic": 0.0, "roughness": 0.30, "emission": "#5226FF", "strength": 8.0},
    "Sword_Blade": {"hex": "#9FBFE6", "metallic": 0.88, "roughness": 0.24},
    "Sword_Blade_Light": {"hex": "#D4E5FA", "metallic": 0.92, "roughness": 0.18},
    "Sword_Gold": {"hex": "#F2C56C", "metallic": 0.92, "roughness": 0.24},
    "Sword_Grip": {"hex": "#17575B", "metallic": 0.05, "roughness": 0.55},
    "Sword_Rune": {"hex": "#A8F6FF", "metallic": 0.0, "roughness": 0.30, "emission": "#6FEAFF", "strength": 3.4},
    "Sword_Tassel": {"hex": "#D8433C", "metallic": 0.0, "roughness": 0.60},
    "Mote_Glow": {"hex": "#FFE7A8", "metallic": 0.0, "roughness": 0.35, "emission": "#FFC66E", "strength": 3.6},
}
EMISSIVE_MATS = tuple(name for name, spec in MATERIALS.items() if "emission" in spec)
EMISSIVE_STRENGTH = {name: spec["strength"] for name, spec in MATERIALS.items() if "emission" in spec}

# Expected root children (mesh nodes only) of the exported GLB.
ROOT_CHILDREN = (
    "Tier_01", "Tier_02", "Tier_03",
    "Stair_E", "Stair_E_Rail", "Stair_N", "Stair_N_Rail",
    "Stair_W", "Stair_W_Rail", "Stair_S", "Stair_S_Rail",
    "Taiji_Inlay", "Taiji_Rim", "Trigram_Ring", "Spark_Motes",
    "Formation_Ring_1", "Formation_Ring_2", "Formation_Ring_3",
) + SWORD_NAMES

# --------------------------------------------------------------------------- compositor
COMP_GROUP = "Bagua_Qi_Compositor"
# Blender 5.3 reworked the Glare node: Size is normalised to 0..1 (the legacy
# 7-9 pixel radius corresponds to the wide end, ~0.6-0.7); Threshold is in
# scene-linear luminance, so strengths 3.5-8 sit above it and stone does not.
BLOOM = {"type": "Bloom", "quality": "High", "threshold": 1.20, "smoothness": 0.30,
         "strength": 0.26, "saturation": 1.08, "size": 0.50, "clamp": True, "maximum": 20.0}
HALO = {"type": "Fog Glow", "quality": "High", "threshold": 1.55, "smoothness": 0.25,
        "strength": 0.08, "saturation": 1.05, "size": 0.28, "clamp": True, "maximum": 20.0}

# --------------------------------------------------------------------------- hero camera / render
HERO_RES = (1200, 1500)
HERO_AZIMUTH_DEG = -66.0     # camera sits toward -Y, so +Y (South, Li) reads at the top of the card
HERO_ELEVATION_DEG = 40.0
HERO_MARGIN = 1.135          # fit across every animation frame -> width fill ~88 %
HERO_EXPOSURE = 0.22
DETAIL_RES = (1400, 1000)
DIAG_FRAME = 41
WORLD_HEX = "#070A1C"
WORLD_STRENGTH = 0.28


def hex_to_srgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin(hex_color, alpha=1.0):
    r, g, b = hex_to_srgb(hex_color)
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha)


def hero_direction():
    """Unit vector from the altar centre toward the hero camera (Blender Z-up)."""
    az = math.radians(HERO_AZIMUTH_DEG)
    el = math.radians(HERO_ELEVATION_DEG)
    return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))


def hero_direction_three():
    """Same direction converted to Three.js Y-up as (x, z, -y), normalised."""
    x, y, z = hero_direction()
    v = (x, z, -y)
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def sword_state(k, frame):
    """Analytic orbit state for sword k (0-based) at a Blender frame (1..121)."""
    t = (frame - FRAME_START) / LOOP_FRAMES
    phase = 2.0 * math.pi * k / 9.0
    theta = 2.0 * math.pi * t + phase
    x = SWORD_ORBIT_R * math.cos(theta)
    y = SWORD_ORBIT_R * math.sin(theta)
    z = SWORD_Z0 + SWORD_BOB * math.sin(theta)
    return x, y, z, theta
