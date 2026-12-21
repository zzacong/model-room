"""Shared dimensions and helpers for the Barrel project scripts.

Imported by build_barrel.py, bake_textures.py, check_scene.py, render_views.py
and export_glb.py. Everything is metres, Z up, barrel base on z = 0.
"""
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")

# ----------------------------------------------------------------------------- dimensions (m)
HEIGHT = 1.000
STAVES = 16
SECTOR = 2.0 * math.pi / STAVES
R_HEAD = 0.300          # outer radius at the top and bottom chime
R_BILGE = 0.375         # outer radius at the bilge
BULGE_POWER = 0.90
GROOVE_DEPTH = 0.014    # radial depth of the V-groove between staves
BEVEL_DEG = 1.25        # angular share of each stave edge taken by the groove bevel
WALL_TOP = 0.027        # stave thickness at the top chime
WALL_BOTTOM = 0.024     # stave thickness at the bottom chime
R_IN_TOP = R_HEAD - WALL_TOP
R_IN_BOTTOM = R_HEAD - WALL_BOTTOM
LID_DEPTH = 0.068       # recess of the lid below the top rim
LID_GROOVE = 0.009      # V-groove depth between the lid boards
LID_BOARDS = 5
LID_R = R_IN_TOP + 0.004
BOTTOM_RECESS = 0.016   # recess of the bottom head above the floor
CHIME_EXTRA = 0.004     # chime wall run below the lid / above the bottom head

# Ring heights (t = z / HEIGHT) for the stave exterior. 8 rings = 7 rows.
STAVE_T = [0.0, 0.09, 0.23, 0.39, 0.61, 0.77, 0.91, 1.0]

# Three metal bands: (centre z, height, chamfer height, rivet stave parity)
BANDS = [
    {"name": "Top", "z": 0.855, "height": 0.076, "chamfer": 0.012, "parity": 0},
    {"name": "Middle", "z": 0.500, "height": 0.088, "chamfer": 0.013, "parity": 1},
    {"name": "Bottom", "z": 0.145, "height": 0.076, "chamfer": 0.012, "parity": 0},
]
BAND_TUCK = 0.0008      # band edge sits just off the nominal stave radius
BAND_PROUD = 0.016      # band outer face stands this far proud of the stave
BAND_RIVETS = 8         # rivets per band, on every other stave centre
BAND_CUTS = 4           # seam cuts per band (90-degree islands keep stretch low)
RIVET_RADIUS = 0.0088
RIVET_HEIGHT = 0.0062

SEED = 1701

# Material slot order on the single `GameBarrel` mesh (pre-bake sources).
MAT_WOOD_STAVE = 0
MAT_WOOD_LID = 1
MAT_METAL = 2

SRC_WOOD_STAVE = "Wood_Staves_Source"
SRC_WOOD_LID = "Wood_Lid_Source"
SRC_METAL = "Metal_RustedIron_Source"
FINAL_MATERIAL = "Barrel_WoodRustedMetal"

TEX_BASECOLOR = "barrel_basecolor"
TEX_NORMAL = "barrel_normal"
TEX_ORM = "barrel_orm"

SHARP_ANGLE_DEG = 34.0
UV_MARGIN = 0.004
ATLAS = 1024


def radius_at(t):
    """Barrel outer radius at normalised height t in [0, 1]."""
    t = min(max(t, 0.0), 1.0)
    return R_HEAD + (R_BILGE - R_HEAD) * (math.sin(math.pi * t) ** BULGE_POWER)


def radius_at_z(z):
    return radius_at(z / HEIGHT)


def stave_center_angle(k):
    """Stave k centre angle; stave 0 faces the front (-Y)."""
    return -math.pi / 2.0 + k * SECTOR


def boundary_angle(k):
    """Boundary between stave k-1 and stave k (left edge of stave k)."""
    return stave_center_angle(0) - 0.5 * SECTOR + k * SECTOR


def polar(radius, angle, z):
    return (radius * math.cos(angle), radius * math.sin(angle), z)


def srgb_to_linear(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b, a=1.0):
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a)
