"""Shared constants and paths for the Boulder LOD project.

Imported by the build, bake, export, render and audit scripts. Everything is
in metres; Blender is Z-up and the boulder's AABB is centred on the origin.
This module deliberately imports no bpy so boulder_shape can be unit-tested
with Blender's bundled Python.
"""
import os

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
ASSETS_DIR = os.path.join(ROOT, "assets")
WEB_DIR = os.path.join(ASSETS_DIR, "web")
RENDERS_DIR = os.path.join(ROOT, "renders")

SCENE_PATH = os.path.join(ROOT, "scene.blend")
MODEL_JSON_PATH = os.path.join(ROOT, "model.json")
MODEL_GLB_PATH = os.path.join(ROOT, "model.glb")
THUMBNAIL_PATH = os.path.join(ROOT, "thumbnail.webp")
REPORT_PATH = os.path.join(ASSETS_DIR, "report.json")
BAKE_REPORT_PATH = os.path.join(ASSETS_DIR, "bake_report.json")
AUDIT_PATH = os.path.join(ASSETS_DIR, "audit.json")
GLB_REPORT_PATH = os.path.join(ASSETS_DIR, "glb_report.json")
NORMAL_MAP_RELPATH = "assets/boulder_lod2_normal_2048.png"
NORMAL_MAP_PATH = os.path.join(ROOT, NORMAL_MAP_RELPATH)

# ----------------------------------------------------------------------------- high-poly definition
SEED = 20261221
CUBE_N = 210                      # 210 x 210 quads per cube face -> 529,200 triangles
TARGET_SIZE = (2.0, 1.5, 1.2)     # X width, Y depth, Z height of the final AABB
HIGH_POLY_MIN_TRIANGLES = 500_000

# Base solid (before displacement): rounded-box superellipsoid semi-axes and exponent.
BASE_AXES = (1.00, 0.76, 0.62)
BASE_EXPONENT = 3.0

# Multi-scale displacement layers, applied to the base vertices in this order.
MACRO = {
    "freq": 1.25, "normal_amp": 0.118, "octaves": 3, "gain": 0.5, "lacunarity": 2.03, "seed_offset": 11,
}
MACRO_MEDIUM = {"freq": 2.55, "amp": 0.036, "octaves": 2, "gain": 0.5, "seed_offset": 47}
# Large planar fracture planes that clip the macro-lumped solid (unit normals, support radii in metres).
FACET_PLANES = {
    "count": 26, "seed_offset": 101,
    "min_factor": 0.855, "max_factor": 1.035,
    "twist": 0.55,
    "bottom_factor": 0.935,
}
WARP = {"freq": 1.35, "amp": 0.20, "seed_offset": 211}
MEDIUM_RIDGED = {"freq": 3.9, "amp": 0.026, "octaves": 3, "gain": 0.52, "seed_offset": 307}
MEDIUM_ROUGH = {"freq": 8.2, "amp": 0.0078, "octaves": 3, "gain": 0.52, "seed_offset": 251}
MAJOR_CRACKS = {"scale": 1.72, "width": 0.115, "depth": 0.026, "fade_freq": 1.5, "fade_lo": 0.44, "fade_hi": 0.64, "seed_offset": 401, "warp": 0.21}
MINOR_CRACKS = {"scale": 4.0, "width": 0.088, "depth": 0.0085, "step": 0.0095, "fade_freq": 2.7, "fade_lo": 0.52, "fade_hi": 0.70, "seed_offset": 503, "jitter": 0.92, "warp": 0.075}
PITS = {"scale": 15.0, "radius": 0.34, "depth": 0.009, "mask_freq": 1.9, "mask_lo": 0.38, "mask_hi": 0.62, "seed_offset": 601}
MICRO_PITS = {"scale": 33.0, "radius": 0.32, "depth": 0.003, "mask_lo": 0.38, "mask_hi": 0.62, "seed_offset": 701}
FINE_ROUGH = {"freq": 29.0, "amp": 0.0028, "octaves": 2, "gain": 0.5, "seed_offset": 733}
GRAIN = {"freq": 21.0, "amp": 0.0038, "octaves": 3, "gain": 0.55, "seed_offset": 809}
GRAIN_FINE = {"freq": 46.0, "amp": 0.0014, "seed_offset": 907}

# ----------------------------------------------------------------------------- LOD ladder
LOD_NAMES = ["Boulder_LOD0", "Boulder_LOD1", "Boulder_LOD2", "Boulder_LOD3"]
LOD_TARGETS = [None, 20_000, 5_000, 1_000]      # triangle targets; LOD0 only has a floor
LOD_TOLERANCE = 0.05                            # +/-5 % around each decimation target
LOD2_INDEX = 2
LOD_UV_NAME = "UVMap"
LOD2_UV_PATCHES = 6               # cube-face seam patches (+/-X, +/-Y, +/-Z)
LOD2_UV_UNWRAP_METHOD = "ANGLE_BASED"
LOD2_UV_ISLAND_MARGIN = 0.006     # FRACTION of UV space per gap between islands (12.3 px at 2048)
BBOX_FIT_TOLERANCE = 0.02                        # each LOD AABB must stay within 2 % of LOD0 per axis

# ----------------------------------------------------------------------------- names
COLL_BOULDER = "Boulder"
COLL_STUDIO = "Studio"
NORMAL_MAP_NAME = "Boulder_LOD2_Normal"
NORMAL_MAP_SIZE = 2048
MAT_GRANITE = "Boulder_Granite"
MAT_GRANITE_BAKED = "Boulder_Granite_Baked"
MAT_BACKDROP = "Studio_Slate"
MAT_PEBBLE = "Studio_Pebble_Stone"

CAM_HERO = "Cam_Hero"
CAM_LINEUP = "Cam_Lineup"
CAM_CLOSE = "Cam_Close"
HERO_RES = (1200, 1500)
STILL_RES = (1600, 1000)

# ----------------------------------------------------------------------------- web presentation (export_glb.py)
# The GLB is a viewer diorama: four presentation copies side by side on plinths.
WEB_LOD0_TRIANGLES = 92_000          # stand-in for the 529,200-triangle Boulder_LOD0 (range 80k-120k)
WEB_LOD0_RANGE = (80_000, 120_000)
WEB_NODE_NAMES = ["Boulder_LOD0_Web", "Boulder_LOD1", "Boulder_LOD2", "Boulder_LOD3"]
WEB_PLINTH_HEIGHT = 0.24
WEB_PLINTH_SIZE = (2.24, 1.78, WEB_PLINTH_HEIGHT)
WEB_PLINTH_GAP = 0.44
WEB_PLINTH_CORNER_RADIUS = 0.035
WEB_PLAQUE_SIZE = (0.36, 0.012, 0.085)
WEB_SLAB_THICKNESS = 0.07
WEB_SLAB_MARGIN = 0.26
WEB_MAX_BYTES = 8_500_000            # keep the single-digit-MB export comfortably under 9 MB
WEB_NORMAL_MAP_SIZES = {0: 2048, 1: 1024, 2: 2048, 3: 1024}  # index = LOD slot; 0 is the web stand-in
WEB_BASECOLOR_SIZES = {0: 1024, 1: 1024, 2: 1024, 3: 512}
WEB_JPEG_QUALITY = 90
WEB_MAT_NAMES = ["Boulder_Rock_LOD0Web", "Boulder_Rock_LOD1", "Boulder_Rock_LOD2", "Boulder_Rock_LOD3"]
WEB_BAKE_EXTRUSION = {0: (0.035, 0.07), 1: (0.05, 0.10), 2: (0.075, 0.15), 3: (0.11, 0.22)}  # (cage extrusion m, max ray distance m)
WEB_ALTAR_NAMES = ["Plinth_LOD0", "Plinth_LOD1", "Plinth_LOD2", "Plinth_LOD3"]
WEB_PLAQUE_NAMES = ["Plaque_LOD0", "Plaque_LOD1", "Plaque_LOD2", "Plaque_LOD3"]
WEB_SLAB_NAME = "Display_Slab"
WEB_MAT_PLINTH = "Display_Plinth_Slate"
WEB_MAT_PLAQUE = "Display_Plaque_Brass"
WEB_MAT_SLAB = "Display_Slab_Graphite"


def normal_map_file(slot):
    """JPEG master embedded in the GLB for presentation slot `slot` (0 = web stand-in)."""
    names = {0: "boulder_lod0web_normal_2048.jpg", 1: "boulder_lod1_normal_1024.jpg", 2: "boulder_lod2_normal_2048.jpg", 3: "boulder_lod3_normal_1024.jpg"}
    return os.path.join(WEB_DIR, names[slot])


def basecolor_file(slot):
    names = {0: "boulder_lod0web_basecolor_1024.jpg", 1: "boulder_lod1_basecolor_1024.jpg", 2: "boulder_lod2_basecolor_1024.jpg", 3: "boulder_lod3_basecolor_512.jpg"}
    return os.path.join(WEB_DIR, names[slot])
