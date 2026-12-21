"""Shared dimensions, names and paths for the Machined Mounting Flange project.

All modelling happens in metres (1 Blender unit = 1 m) so the GLB exports at
true scale, while the nominal drawing dimensions below are kept in millimetres
and converted with MM.
"""
import os

MM = 0.001

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT, "scripts")
RENDERS_DIR = os.path.join(ROOT, "renders")
ASSETS_DIR = os.path.join(ROOT, "assets")
SCENE_PATH = os.path.join(ROOT, "scene.blend")
GLB_PATH = os.path.join(ROOT, "model.glb")
REPORT_PATH = os.path.join(ASSETS_DIR, "report.json")

# ---------------------------------------------------------------- drawing specs (mm)
OUTER_DIA_MM = 200.0
OUTER_R_MM = OUTER_DIA_MM / 2.0
THICKNESS_MM = 16.0
BORE_DIA_MM = 80.0
BORE_R_MM = BORE_DIA_MM / 2.0

PCD_MM = 160.0
PCD_R_MM = PCD_MM / 2.0
HOLE_COUNT = 8
HOLE_DIA_MM = 12.0
HOLE_R_MM = HOLE_DIA_MM / 2.0
HOLE_ANGLES_DEG = [i * 360.0 / HOLE_COUNT for i in range(HOLE_COUNT)]

CB_DIA_MM = 20.0
CB_R_MM = CB_DIA_MM / 2.0
CB_DEPTH_MM = 5.0
CB_FLOOR_Z_MM = THICKNESS_MM - CB_DEPTH_MM

BEVEL_MM = 1.0
BEVEL_ANGLE_DEG = 30.0
BEVEL_SEGMENTS = 1

# Tessellation of the revolved faces. Chord sagitta at these counts is
# 0.013 mm (outer), 0.005 mm (bore), 0.013 mm (bolt holes), 0.014 mm (counterbores).
# 60 is deliberate for the counterbores: with 48/64/80 sides the Exact solver's
# top-face loop bridges land on existing cutter vertices and leave zero-length
# edges, and with 52..68 the bridge vertices can crowd a cutter vertex into a
# sub-0.02 mm arc. 60 sides keeps every pre-bevel edge at least 0.11 mm long.
SEG_OUTER = 192
SEG_BORE = 192
SEG_HOLE = 48
SEG_CB = 60

# Cutters overshoot the faces they open so no cutter cap is coplanar with the
# flange faces, except for the counterbore floor which is a real machined step.
CUTTER_OVER_MM = 4.0

# ---------------------------------------------------------------- names
COLL_FLANGE = "Flange"
COLL_CUTTERS = "Cutters"
COLL_STUDIO = "Studio"

OBJ_FLANGE = "Flange_Machined"
CUT_BORE = "CUT_ThroughBore_D80"
CUT_HOLES = "CUT_BoltHoles_8x_D12"
CUT_CB = "CUT_Counterbores_8x_D20x5"
BASE_SOLID_MESH = "Flange_Blank_D200x16"

MOD_BORE = "Cut_ThroughBore_D80"
MOD_HOLES = "Cut_BoltHoles_8x_D12"
MOD_CB = "Cut_Counterbores_8x_D20x5"
MOD_BEVEL = "Bevel_1mm_MachinedEdges"

MAT_STEEL = "Steel_Machined"
MAT_STEEL_WEB = "Steel_Machined_Satin"
MAT_SECTION = "Section_CutFace"

# ---------------------------------------------------------------- cameras
# output filename stem per camera object
CAMERA_OUTPUTS = {
    "Cam_Hero": "hero",
    "Cam_Top": "top",
    "Cam_Detail": "detail",
    "Cam_Section": "section",
}


def hole_centres_mm():
    """Return [(x_mm, y_mm, angle_deg)] for the eight bolt holes, measured
    counter-clockwise from +X in the flange plane."""
    import math

    return [
        (PCD_R_MM * math.cos(math.radians(a)), PCD_R_MM * math.sin(math.radians(a)), a)
        for a in HOLE_ANGLES_DEG
    ]
