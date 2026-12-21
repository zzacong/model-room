"""Pure-Python specification for The Cutaway Spire (no bpy imports).

Shared by the builder, exporter, renderer and read-only audit so the nominal
dimensions, names, lights, animation timing and palette live in one place.
The audit never trusts these values on their own: it measures the evaluated
geometry in scene.blend and the exported GLB, then compares against them.
"""
from __future__ import annotations

import math

# --------------------------------------------------------------------------- paths
# Paths are always derived from this file's location, never hard-coded.
import os as _os

SCRIPTS_DIR = _os.path.dirname(_os.path.abspath(__file__))
ROOT = _os.path.dirname(SCRIPTS_DIR)
RENDERS_DIR = _os.path.join(ROOT, "renders")
ASSETS_DIR = _os.path.join(ROOT, "assets")
SCENE_PATH = _os.path.join(ROOT, "scene.blend")
GLB_PATH = _os.path.join(ROOT, "model.glb")
REPORT_PATH = _os.path.join(ASSETS_DIR, "report.json")
GLB_REPORT_PATH = _os.path.join(ASSETS_DIR, "glb_report.json")

TITLE = "The Cutaway Spire"
SHAPE = "tall"
ACCENT = "#9B7BFF"

# --------------------------------------------------------------------------- collections
COLL_TOWER = "WizardTower"
COLL_CUTTERS = "Cutters"
COLL_STUDIO = "Studio"
SUB_COLLS = {
    "shell": "Tower_Shell",
    "floors": "Tower_Floors",
    "stairs": "Tower_Stairs",
    "roof": "Tower_Roof",
    "library": "Floor1_Library",
    "observatory": "Floor2_Observatory",
    "study": "Floor3_Study",
    "base": "Base_Rock",
}
# Group order used for triangle breakdown tables.
GROUP_KEYS = ["shell", "floors", "stairs", "roof", "base", "library", "observatory", "study"]

# --------------------------------------------------------------------------- tower shell
N_SIDES = 64
PHASE_DEG = 360.0 / N_SIDES / 2.0      # half a facet: cut planes fall mid-face
R_OUT = 1.000
R_IN = 0.860                            # 0.14 m wall
SHELL_Z0 = 0.0
SHELL_Z1 = 3.000
# Masonry course heights on the outer wall (m). Courses 0.875-1.125 and
# 1.875-2.125 are string-course trim bands at the two intermediate floors.
SHELL_Z_LEVELS = [
    0.000, 0.120, 0.300, 0.500, 0.700, 0.875, 1.000, 1.125, 1.300, 1.500,
    1.700, 1.875, 2.000, 2.125, 2.300, 2.500, 2.700, 2.875, 3.000,
]
TRIM_ROWS = {0, 5, 6, 11, 12, 17}

# --------------------------------------------------------------------------- Boolean cutaway
WEDGE_A0_DEG = 225.0                    # removed sector 225 deg -> 315 deg (towards -Y)
WEDGE_A1_DEG = 315.0
WEDGE_ANGLE_DEG = WEDGE_A1_DEG - WEDGE_A0_DEG   # 90 deg
WEDGE_R = 2.20                          # overshoots the R 1.0 wall
WEDGE_Z0 = -0.60
WEDGE_Z1 = 3.60
WEDGE_SEGS = 10
CUT_WEDGE = "CUT_Wedge_90deg"
CUT_HATCH_F2 = "CUT_Hatch_F2"
CUT_HATCH_F3 = "CUT_Hatch_F3"
CUTTER_NAMES = [CUT_WEDGE, CUT_HATCH_F2, CUT_HATCH_F3]

# --------------------------------------------------------------------------- floors
SLAB_R = 0.865                          # tucks 5 mm into the R 0.86 inner wall
SLAB_T = 0.100
SLAB_SIDES = 64
FLOORS = [
    {"key": "library", "name": "Floor_Library_Slab", "z0": 0.000, "z1": 0.100,
     "label": "Ground floor - Library", "hatch": None, "mat": "Floor_Library_Oak"},
    {"key": "observatory", "name": "Floor_Observatory_Slab", "z0": 1.000, "z1": 1.100,
     "label": "Middle floor - Observatory", "hatch": CUT_HATCH_F2, "mat": "Floor_Observatory_Slate"},
    {"key": "study", "name": "Floor_Study_Slab", "z0": 2.000, "z1": 2.100,
     "label": "Top floor - Study", "hatch": CUT_HATCH_F3, "mat": "Floor_Study_Plum"},
]
FLOOR_TOP = {"library": 0.100, "observatory": 1.100, "study": 2.100}

# --------------------------------------------------------------------------- roof
ROOF_EAVE_Z = 2.900                     # soffit underside: top-floor ceiling
ROOF_APEX_Z = 4.040
ROOF_SEGMENTS = 12
ROOF_CORE_R = 1.060
ROOF_EAVE_R = 1.170                     # overhangs the R 1.0 wall
ROOF_TILE_ROWS = 5
ROOF_PANEL_HALF_DEG = 14.10             # each gore panel spans 28.2 deg of its 30 deg sector
ROOF_ROW_EDGES = [(0.020, 0.215), (0.190, 0.405), (0.380, 0.595), (0.570, 0.785), (0.760, 0.950)]
ROOF_SCALLOP_DROP = 0.050               # in slope fraction
ROOF_SCALLOP_LIFT = 0.012
ROOF_SCALLOP_DROP_FRAC = 0.050
ROOF_EAVE_TRIM_Z = (2.860, 2.945)
ROOF_FINIAL_TOP = 4.500                 # nominal; measured from evaluated geometry

# --------------------------------------------------------------------------- staircase
STAIR_NEWEL_R = 0.480
STAIR_NEWEL_ANGLE_DEG = 160.0
STAIR_CX = STAIR_NEWEL_R * math.cos(math.radians(STAIR_NEWEL_ANGLE_DEG))
STAIR_CY = STAIR_NEWEL_R * math.sin(math.radians(STAIR_NEWEL_ANGLE_DEG))
STAIR_TREADS = 24
STAIR_Z0 = 0.100
STAIR_Z1 = 2.100
STAIR_RISE = (STAIR_Z1 - STAIR_Z0) / STAIR_TREADS          # 0.083333 m
STAIR_ANGLE_STEP_DEG = 22.5                                # 24 * 22.5 = 540 deg (1.5 turns)
STAIR_START_DEG = -90.0
STAIR_TREAD_R0 = 0.045
STAIR_TREAD_R1 = 0.325
STAIR_TREAD_HALF_DEG = 10.6                                # 21.2 deg tread, 1.3 deg reveal
STAIR_TREAD_THICK = 0.028
STAIR_BALUSTER_R = 0.295
STAIR_RAIL_RISE = 0.240
STAIR_RAIL_HALF = 0.019
STAIR_NEWEL_TOP = 2.240
HATCH_R = 0.340
HATCH_SIDES = 40
HATCH_OVER = 0.060

# --------------------------------------------------------------------------- orb animation
FPS = 24
FRAME_START = 1
LOOP_FRAMES = 48                        # unique frames 1..48, 48 intervals = 2.0 s
FRAME_END = FRAME_START + LOOP_FRAMES   # frame 49 duplicates frame 1
CLIP_NAME = "Orb_Bob_48f"
ORB_NAME = "Orb_Crystal"
ORB_X, ORB_Y, ORB_Z0 = 0.130, 0.060, 2.580
ORB_RADIUS = 0.132
ORB_BOB_AMPLITUDE = 0.025               # +/- 0.025 m -> 0.050 m peak-to-peak
ORB_BOB_P2P = 2.0 * ORB_BOB_AMPLITUDE
ORB_SPIN_DEG = 360.0                    # one seamless turn per loop


def orb_z(frame: int) -> float:
    """Orb centre world z at frame (1..49); frame 49 == frame 1."""
    ff = (frame - FRAME_START) % LOOP_FRAMES
    return ORB_Z0 + ORB_BOB_AMPLITUDE * math.sin(2.0 * math.pi * ff / LOOP_FRAMES)


def orb_spin(frame: int) -> float:
    """Orb rotation about Z in radians; frame 49 completes exactly one turn."""
    ff = (frame - FRAME_START) % LOOP_FRAMES
    return math.radians(ORB_SPIN_DEG) * ff / LOOP_FRAMES


# --------------------------------------------------------------------------- lights
# Interior practicals (each sits inside its floor's clear height).
LIGHTS_INTERIOR = [
    {"name": "Light_Library_Warm", "type": "POINT", "floor": "library",
     "location": (0.20, 0.06, 0.905), "color": "#FFAE52", "power": 40.0, "radius": 0.06},
    {"name": "Light_Observatory_Blue", "type": "POINT", "floor": "observatory",
     "location": (0.40, 0.02, 1.545), "color": "#4FA8FF", "power": 15.0, "radius": 0.06},
    {"name": "Light_Orb_Glow", "type": "POINT", "floor": "study",
     "parent": "Orb_Crystal", "location": (0.0, 0.0, -0.185), "color": "#7F80FF", "power": 18.0, "radius": 0.09},
]
# Exterior studio rig (never exported).
LIGHTS_STUDIO = [
    {"name": "Light_Studio_Key", "type": "AREA", "shape": "DISK", "size": 3.2,
     "location": (-4.5, -5.2, 5.6), "aim": (0.0, 0.0, 1.9), "color": "#A9B8FF", "power": 155.0},
    {"name": "Light_Studio_Fill", "type": "AREA", "shape": "DISK", "size": 2.6,
     "location": (4.8, -4.6, 2.2), "aim": (0.0, 0.0, 1.5), "color": "#C3A2FF", "power": 36.0},
    {"name": "Light_Studio_Rim", "type": "AREA", "shape": "DISK", "size": 2.2,
     "location": (3.4, 4.2, 4.6), "aim": (0.0, 0.0, 2.8), "color": "#FF9A6E", "power": 340.0},
    {"name": "Light_Studio_Top", "type": "AREA", "shape": "DISK", "size": 2.2,
     "location": (0.6, -2.4, 6.6), "aim": (0.0, 0.0, 3.2), "color": "#D6C8FF", "power": 95.0},
]
TOTAL_LIGHTS = len(LIGHTS_INTERIOR) + len(LIGHTS_STUDIO)   # 7

# --------------------------------------------------------------------------- cameras / viewer
CAM_HERO = {
    "name": "Cam_Hero", "lens": 100.0, "res": (1200, 1500),
    "az": 280.0, "elev": 11.0, "target": (0.0, 0.0, 1.94), "fill": 0.93,
    "exposure": 0.35,
}
CAM_WIDE = {
    "name": "Cam_Wide", "lens": 80.0, "res": (1600, 1000),
    "az": 262.0, "elev": 14.0, "target": (0.0, 0.0, 1.90), "fill": 0.90,
    "exposure": 0.35,
}
# Per-floor close-ups: lens, res, az, elev, target (x, y, z) and framing fill.
CAM_FLOORS = {
    "library": {"name": "Cam_Floor1_Library", "lens": 78.0, "res": (1200, 1200), "az": 279.0,
                "elev": 5.0, "target": (0.10, 0.05, 0.56), "fill": 0.88, "exposure": 0.4},
    "observatory": {"name": "Cam_Floor2_Observatory", "lens": 78.0, "res": (1200, 1200), "az": 278.0,
                    "elev": 4.0, "target": (0.10, 0.08, 1.56), "fill": 0.88, "exposure": 0.45},
    "study": {"name": "Cam_Floor3_Study", "lens": 78.0, "res": (1200, 1200), "az": 281.0,
              "elev": 4.0, "target": (0.12, 0.10, 2.51), "fill": 0.88, "exposure": 0.45},
}

# Output stems for render_views.py
CAM_OUTPUTS = {
    "Cam_Hero": "hero",
    "Cam_Wide": "wide",
    "Cam_Floor1_Library": "floor1_library",
    "Cam_Floor2_Observatory": "floor2_observatory",
    "Cam_Floor3_Study": "floor3_study",
}

# Viewer overrides stored in model.json. heroDirection is the glTF/Three-space
# direction from the target to the hero camera: (x_b, z_b, -y_b).
VIEWER = {
    "defaultView": "hero",
    "exposure": 1.12,
    "bloom": 0.42,
    "bloomThreshold": 0.8,
    "environmentIntensity": 0.72,
    "heroDirection": None,   # filled by the builder from CAM_HERO
}


def cam_direction_gltf(az_deg: float, elev_deg: float):
    """Unit direction from target to camera in glTF (Y-up) axes."""
    az, el = math.radians(az_deg), math.radians(elev_deg)
    x = math.cos(el) * math.cos(az)
    y = math.cos(el) * math.sin(az)
    z = math.sin(el)
    return [round(x, 4), round(z, 4), round(-y, 4)]


VIEWER["heroDirection"] = cam_direction_gltf(CAM_HERO["az"], CAM_HERO["elev"])

# --------------------------------------------------------------------------- palette
# name: (sRGB hex, metallic, roughness, (emission hex, strength) or None)
PALETTE = {
    # cool blue-violet masonry
    "Stone_Outer_A": ("#5C63A8", 0.0, 0.88, None),
    "Stone_Outer_B": ("#6C74BC", 0.0, 0.86, None),
    "Stone_Outer_C": ("#4C5394", 0.0, 0.90, None),
    "Stone_Outer_D": ("#7D85CC", 0.0, 0.84, None),
    "Stone_Trim": ("#343A78", 0.0, 0.80, None),
    "Stone_Base": ("#2C3062", 0.0, 0.88, None),
    # interior plasters, one pair per floor
    "Wall_Library_A": ("#C98A72", 0.0, 0.92, None),
    "Wall_Library_B": ("#B57864", 0.0, 0.92, None),
    "Wall_Observatory_A": ("#6377C2", 0.0, 0.92, None),
    "Wall_Observatory_B": ("#5264AE", 0.0, 0.92, None),
    "Wall_Study_A": ("#9478D2", 0.0, 0.92, None),
    "Wall_Study_B": ("#7F64BE", 0.0, 0.92, None),
    # cut faces
    "Section_Cut": ("#F7D28C", 0.0, 0.55, None),
    # slabs
    "Floor_Library_Oak": ("#A8703F", 0.0, 0.62, None),
    "Floor_Observatory_Slate": ("#2F3B7C", 0.0, 0.55, None),
    "Floor_Study_Plum": ("#3D2C78", 0.0, 0.55, None),
    # roof
    "Roof_Indigo": ("#382E8A", 0.0, 0.62, None),
    "Roof_Amethyst": ("#6C48CC", 0.0, 0.52, None),
    "Roof_Violet": ("#5440BE", 0.0, 0.56, None),
    "Roof_Plum": ("#8C50CC", 0.0, 0.52, None),
    "Roof_Ridge": ("#261F60", 0.0, 0.50, None),
    "Roof_Soffit": ("#3A2B4E", 0.0, 0.80, None),
    "Roof_Fascia": ("#2C2568", 0.0, 0.60, None),
    # rock base
    "Rock_A": ("#35336A", 0.0, 0.92, None),
    "Rock_B": ("#454282", 0.0, 0.90, None),
    "Rock_C": ("#56519A", 0.0, 0.88, None),
    "Rock_D": ("#2A2754", 0.0, 0.94, None),
    # metals
    "Metal_Gold": ("#EBB44A", 0.90, 0.28, None),
    "Metal_Brass": ("#C9963F", 0.85, 0.34, None),
    "Metal_Iron": ("#2A2D46", 0.55, 0.50, None),
    "Metal_Copper": ("#B8693E", 0.85, 0.36, None),
    # instrument enamels and ink
    "Obs_Tube_Blue": ("#2A4C9E", 0.15, 0.32, None),
    "Obs_Globe_Teal": ("#2E6E9E", 0.10, 0.42, None),
    "Ink_Dark": ("#3A2F45", 0.0, 0.80, None),
    # woods
    "Wood_Oak": ("#B9824B", 0.0, 0.60, None),
    "Wood_Cherry": ("#A0613C", 0.0, 0.60, None),
    "Wood_Walnut": ("#5C3B2B", 0.0, 0.65, None),
    "Wood_Dark": ("#3D2A24", 0.0, 0.70, None),
    "Wood_Mahogany": ("#7C3C30", 0.0, 0.60, None),
    "Wood_Cream": ("#D8C29A", 0.0, 0.70, None),
    # fabrics
    "Fabric_Teal": ("#2C8E8C", 0.0, 0.85, None),
    "Fabric_Crimson": ("#A02C46", 0.0, 0.85, None),
    "Fabric_Indigo": ("#3B3F9C", 0.0, 0.85, None),
    "Fabric_Cream": ("#EADBBB", 0.0, 0.90, None),
    "Fabric_Plum": ("#6E3A8C", 0.0, 0.85, None),
    "Carpet_Red": ("#7C2A44", 0.0, 0.95, None),
    "Carpet_Gold": ("#D9A441", 0.0, 0.90, None),
    "Carpet_Navy": ("#27337A", 0.0, 0.95, None),
    "Carpet_Sky": ("#3E6FB8", 0.0, 0.95, None),
    # books
    "Book_01_Crimson": ("#B23A48", 0.0, 0.62, None),
    "Book_02_Teal": ("#2C9C9C", 0.0, 0.62, None),
    "Book_03_Mustard": ("#DBA83A", 0.0, 0.62, None),
    "Book_04_Violet": ("#7E4BCB", 0.0, 0.62, None),
    "Book_05_Forest": ("#3E8E5C", 0.0, 0.62, None),
    "Book_06_Navy": ("#2F4BA4", 0.0, 0.62, None),
    "Book_07_Cream": ("#E8D5AE", 0.0, 0.62, None),
    "Book_08_Orange": ("#DB7836", 0.0, 0.62, None),
    "Book_09_Magenta": ("#C74C9F", 0.0, 0.62, None),
    "Book_10_Sky": ("#5EA9DE", 0.0, 0.62, None),
    # paper
    "Page_Cream": ("#F0E2C1", 0.0, 0.80, None),
    "Chart_Paper": ("#F3E2B8", 0.0, 0.80, ("#F3E2B8", 0.32)),
    # emissives
    "Emit_Flame_Warm": ("#FFA63A", 0.0, 0.50, ("#FF9A2E", 9.0)),
    "Emit_Flame_Blue": ("#6FC8FF", 0.0, 0.50, ("#4FB4FF", 10.0)),
    "Emit_Candle_Wax": ("#FFE7BC", 0.0, 0.60, ("#FFC978", 0.5)),
    "Emit_Orb_Core": ("#45D2FF", 0.0, 0.12, ("#24BEFF", 2.7)),
    "Emit_Orb_Mid": ("#4A9CFF", 0.0, 0.16, ("#2F86FF", 2.3)),
    "Emit_Orb_Deep": ("#8A6CFF", 0.0, 0.16, ("#744CFF", 3.0)),
    "Emit_Orb_Cyan": ("#33C8FF", 0.0, 0.25, ("#10B4FF", 3.2)),
    "Emit_Orb_Violet": ("#8C5CFF", 0.0, 0.25, ("#7338FF", 3.6)),
    "Emit_Star_Gold": ("#FFD46A", 0.0, 0.40, ("#FFD46A", 4.0)),
    "Emit_Chart_Line": ("#7FE0FF", 0.0, 0.50, ("#5FD4FF", 2.4)),
    "Emit_StarLantern": ("#5FB4FF", 0.0, 0.20, ("#2594FF", 2.3)),
    "Emit_Rune_Cyan": ("#6FEAF4", 0.0, 0.50, ("#55E4F2", 3.5)),
    "Emit_Rune_Violet": ("#A47CFF", 0.0, 0.50, ("#9A6BFF", 3.5)),
    "Emit_Potion_Green": ("#4BE07A", 0.0, 0.20, ("#3EDC6E", 2.2)),
    "Emit_Potion_Pink": ("#FF60B2", 0.0, 0.20, ("#FF4FA8", 2.2)),
    "Emit_Potion_Amber": ("#FFB03A", 0.0, 0.20, ("#FFA02A", 2.0)),
    "Emit_Crystal_Teal": ("#46E0CC", 0.0, 0.25, ("#38DCC6", 3.0)),
    "Emit_Grimoire_Rune": ("#8FF0FF", 0.0, 0.40, ("#72E8FF", 3.0)),
    "Emit_Star_Tip": ("#FFD470", 0.0, 0.40, ("#FFD470", 4.5)),
    "Emit_Lens_Cyan": ("#6FD8FF", 0.0, 0.15, ("#5FC8FF", 2.5)),
    # studio-only materials (never exported)
    "Studio_Stage": ("#0C0A1A", 0.0, 0.40, None),
    "Studio_Halo": ("#2A1F6E", 0.0, 0.90, ("#2A1F6E", 1.0)),
}

BOOK_MATS = [k for k in PALETTE if k.startswith("Book_")]

# Viewer / studio look targets checked by the audit.
BUDGET_TRIS = 45000
MAX_GLB_BYTES = 8 * 1024 * 1024
DESCRIPTION_MIN, DESCRIPTION_MAX = 200, 320
