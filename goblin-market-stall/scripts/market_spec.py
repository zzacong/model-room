"""Shared specification for Twilight Bazaar (pure Python, no bpy).

Both the builder, the exporter and the read-only audit import this module so
the palette, the catenary, the layout and the animation timing are defined in
exactly one place. The audit never trusts these values blindly: it measures
the saved artifacts and compares them against the targets declared here.
"""
from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
RENDERS = ROOT / "renders"
BLEND_PATH = ROOT / "scene.blend"
GLB_PATH = ROOT / "model.glb"
ATLAS_PNG = ASSETS / "palette_atlas.png"
SWATCH_JSON = ASSETS / "palette_swatches.json"
REPORT_JSON = ASSETS / "report.json"
GLB_REPORT_JSON = ASSETS / "glb_report.json"

TITLE = "Twilight Bazaar"

CLIP_NAME = "Campfire_Flicker_48f"
FPS = 24
FRAME_START = 1
FRAME_END = 49
LOOP_FRAMES = 48  # frame 49 repeats frame 1 verbatim -> 2.0 s seamless loop

# ---------------------------------------------------------------------------
# Palette atlas: 256 x 256 px, 16 x 16 swatches of 16 px, vertical gradients
# ---------------------------------------------------------------------------
ATLAS_SIZE = 256
ATLAS_GRID = 16
ATLAS_CELL_PX = ATLAS_SIZE // ATLAS_GRID
UV_INSET = 0.13  # fraction of a cell kept away from its border (inside the gradient band)
TONE_BANDS = {0: (0.13, 0.37), 1: (0.39, 0.61), 2: (0.63, 0.87)}  # dark / mid / light v-bands in cell

# index = row * 16 + col, row 0 is the bottom row of the PNG (v = 0)
SWATCHES = [
    # --- stone & earth (16) ---
    ("cobble_grey", "#8E8880"), ("cobble_slate", "#6C7480"), ("cobble_sand", "#A9977D"),
    ("cobble_rose", "#9B7B6E"), ("cobble_blue", "#5F6D80"), ("cobble_moss", "#7A8360"),
    ("cobble_dark", "#5C5856"), ("mortar_dark", "#2A2420"), ("mortar_warm", "#3A3028"),
    ("base_earth", "#221A18"), ("base_trim", "#4C3B30"), ("stone_dark", "#3E3C44"),
    ("stone_mid", "#5C5A65"), ("stone_light", "#837F8A"), ("ash_grey", "#4B474E"),
    ("ember_coal", "#2A2226"),
    # --- wood, rope, iron (16) ---
    ("wood_light", "#C8935A"), ("wood_mid", "#9C6B3F"), ("wood_dark", "#6E472A"),
    ("wood_deep", "#4A2E1C"), ("wood_red", "#A65A3B"), ("wood_grey", "#7D7268"),
    ("wood_plank", "#B98450"), ("wood_pale", "#DDB077"), ("bark_dark", "#52351F"),
    ("bark_light", "#6E4A2C"), ("endgrain", "#D9B27C"), ("rope_twine", "#CDB48A"),
    ("rope_dark", "#3A2A22"), ("iron_dark", "#383D46"), ("iron_mid", "#5D6470"),
    ("iron_light", "#8E96A3"),
    # --- awning cloths & trims (22) ---
    ("cloth_teal", "#17A39E"), ("cloth_teal_dark", "#0E7A79"), ("cloth_ivory", "#F5EEDB"),
    ("cloth_ivory_dark", "#D8CDB0"), ("cloth_crimson", "#D5332B"),
    ("cloth_crimson_dark", "#A3211F"), ("cloth_cream", "#F8E4BE"),
    ("cloth_cream_dark", "#E2C493"), ("trim_gold", "#F3B43A"), ("gold_dark", "#BD8420"),
    ("bronze", "#C48A45"), ("cloth_purple", "#7C3FB8"), ("cloth_purple_dark", "#552A87"),
    ("cloth_gold", "#F6BA3E"), ("cloth_gold_dark", "#CE8E22"), ("cloth_plum", "#5F2F78"),
    ("cloth_plum_dark", "#40205A"), ("cloth_rose", "#E8608A"), ("cloth_orange", "#F2842D"),
    ("cloth_yellow", "#F6D24A"), ("cloth_sky", "#4FB3E8"), ("cloth_navy", "#2C3E76"),
    # --- leather & hide (8) ---
    ("leather_tan", "#B88252"), ("leather_brown", "#7A4E2C"), ("leather_dark", "#45291B"),
    ("leather_red", "#A8402F"), ("leather_olive", "#6F6A3A"), ("leather_cream", "#E2CEA6"),
    ("leather_strap", "#3A2418"), ("hide_tan", "#D2B58A"),
    # --- goblin (14) ---
    ("goblin_skin", "#6FAF3E"), ("goblin_skin_dark", "#4E8A2E"),
    ("goblin_skin_light", "#93C756"), ("goblin_belly", "#B9D36C"),
    ("goblin_ear", "#D98E6C"), ("goblin_nose", "#7FBC4A"), ("goblin_nose_tip", "#CC8264"),
    ("goblin_wart", "#3C6E29"), ("goblin_tooth", "#F3E9CC"), ("goblin_mouth", "#3A1F22"),
    ("goblin_apron", "#E3CE9C"), ("goblin_apron_dark", "#C0A570"),
    ("goblin_trousers", "#3E3550"), ("goblin_sleeve", "#E6D6BC"),
    # --- fruit & vegetables (22) ---
    ("apple_red", "#D8263A"), ("apple_dark", "#A11C2D"), ("apple_shine", "#F2645C"),
    ("orange", "#F68B1F"), ("orange_dark", "#C96A12"), ("lemon", "#F8D63E"),
    ("lemon_dark", "#D2AE1F"), ("lime_green", "#8DC63F"), ("lime_dark", "#5E9427"),
    ("leaf_green", "#3F9038"), ("leaf_dark", "#2A6A2C"), ("cabbage", "#A9D573"),
    ("cabbage_dark", "#7FAF4F"), ("plum_fruit", "#6B3FA2"), ("grape", "#8450CC"),
    ("banana", "#F6D250"), ("pumpkin", "#F27B24"), ("pumpkin_dark", "#C55812"),
    ("stem_green", "#5B7A2E"), ("melon_rind", "#2F7D46"), ("melon_flesh", "#E8475A"),
    ("carrot", "#EE7A22"),
    # --- sausage & smokehouse (8) ---
    ("sausage", "#B9543C"), ("sausage_dark", "#8A3A2A"), ("sausage_light", "#D27C5C"),
    ("cured_red", "#A3322B"), ("cured_dark", "#7A221E"), ("ham_pink", "#E6958A"),
    ("twine_pale", "#E2D2AE"), ("hook_steel", "#A6AEB8"),
    # --- bottles & glass (8) ---
    ("glass_teal", "#1E6E78"), ("glass_teal_light", "#A6E0E2"), ("glass_pale", "#CFE9E6"),
    ("cork", "#C9A06A"), ("label_parchment", "#EADCB8"), ("label_wax", "#B33A3A"),
    ("bottle_blue", "#2F5FA8"), ("bottle_green", "#2E7D4F"),
    # --- steel & weapons (14) ---
    ("steel_bright", "#CDD6E0"), ("steel_mid", "#9AA5B4"), ("steel_dark", "#6B7482"),
    ("steel_edge", "#EEF3F8"), ("blade_blue", "#A9C4E8"), ("grip_purple", "#5A3A6B"),
    ("grip_red", "#8E2F2F"), ("shield_red", "#C8302E"), ("shield_blue", "#2F5FA8"),
    ("shield_wood", "#A6743E"), ("shield_rim", "#D9B45A"), ("wood_shaft", "#8F6238"),
    ("axe_bronze", "#B98545"), ("hammer_stone", "#7C8088"),
    # --- emissive swatches (16), used through M_Palette_Emissive ---
    ("emit_lantern_gold", "#FFC85A"), ("emit_lantern_amber", "#FF9E3D"),
    ("emit_lantern_coral", "#FF7048"), ("emit_lantern_pale", "#FFE08F"),
    ("emit_flame_orange", "#FF7A1E"), ("emit_flame_yellow", "#FFC12E"),
    ("emit_flame_core", "#FFF2B0"), ("emit_ember", "#FF5A1A"),
    ("emit_potion_green", "#52F26E"), ("emit_potion_cyan", "#3FE0FF"),
    ("emit_potion_magenta", "#FF4FD0"), ("emit_potion_amber", "#FFB340"),
    ("emit_eye", "#FFE04A"), ("emit_glow_cyan", "#7FEAFF"), ("emit_glow_magenta", "#FF7AE0"),
    ("emit_glow_gold", "#FFD466"),
    # --- market clutter (20) ---
    ("sack_burlap", "#C2A06B"), ("sack_dark", "#9A7B4C"), ("sack_patch", "#8A6A44"),
    ("hay", "#E9C766"), ("hay_dark", "#C6A043"), ("cat_orange", "#E8913A"),
    ("cat_dark", "#B5672A"), ("cat_cream", "#F4E3C8"), ("cat_eye", "#A8E05A"),
    ("cat_nose", "#E88A8A"), ("garlic_white", "#F2EAD8"), ("herb_green", "#6E9A46"),
    ("herb_dry", "#A89A4E"), ("bread_crust", "#D9A24E"), ("bread_crumb", "#F0D08A"),
    ("cheese_yellow", "#F6C93C"), ("coin_edge", "#C9932E"), ("bell_gold", "#FFD35A"),
    ("moss_green", "#5E8A3E"), ("water_blue", "#3E8FB8"),
]

SPARE_COUNT = ATLAS_GRID * ATLAS_GRID - len(SWATCHES)
SPARE_HEX = "#2B2B36"

SWATCH_NAMES = [name for name, _ in SWATCHES] + [f"spare_{i + 1:02d}" for i in range(SPARE_COUNT)]
SWATCH_HEX = [hexv for _, hexv in SWATCHES] + [SPARE_HEX] * SPARE_COUNT
SWATCH_INDEX = {name: i for i, name in enumerate(SWATCH_NAMES)}
if len(set(SWATCH_NAMES)) != len(SWATCH_NAMES) or len(SWATCH_NAMES) != ATLAS_GRID * ATLAS_GRID:
    raise RuntimeError("palette table broken")

EMISSIVE_SWATCHES = {n for n in SWATCH_NAMES if n.startswith("emit_")}


def swatch_index(name: str) -> int:
    return SWATCH_INDEX[name]


def cell_rect(index: int):
    """UV rect (u0, v0, u1, v1) of a swatch cell; row 0 sits at v = 0."""
    col = index % ATLAS_GRID
    row = index // ATLAS_GRID
    s = 1.0 / ATLAS_GRID
    return col * s, row * s, (col + 1) * s, (row + 1) * s


def hex_to_rgb(hexv: str):
    h = hexv.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---------------------------------------------------------------------------
# Catenary lantern string
#   z(x) = A * cosh((x - X0) / A) + C
# ---------------------------------------------------------------------------
A_CAT = 1.75            # m, catenary parameter
X0_CAT = 0.0            # m, vertex x (lowest point of the curve)
POLE_X = 0.94           # m, pole centres at x = -POLE_X and +POLE_X
POLE_Y = 0.42           # m, string plane (above the stall roofs)
Z_ATTACH = 1.50         # m, cord attachment height on both poles
C_CAT = Z_ATTACH - A_CAT * math.cosh((POLE_X - X0_CAT) / A_CAT)
Z_MIN_CURVE = A_CAT + C_CAT  # lowest point of the catenary at x = X0
LANTERN_COUNT = 10
LANTERN_XS = [-POLE_X + (i + 1) * (2.0 * POLE_X) / (LANTERN_COUNT + 1) for i in range(LANTERN_COUNT)]
CORD_SAMPLES = 48  # straight cord segments sampled along the catenary


def catenary_z(x: float) -> float:
    return A_CAT * math.cosh((x - X0_CAT) / A_CAT) + C_CAT


def catenary_slope(x: float) -> float:
    return math.sinh((x - X0_CAT) / A_CAT)


LANTERN_SAG_DEPTH = Z_ATTACH - Z_MIN_CURVE
LOWEST_LANTERN_X = min(LANTERN_XS, key=lambda x: abs(x - X0_CAT))
LOWEST_LANTERN_Z = catenary_z(LOWEST_LANTERN_X)

# ---------------------------------------------------------------------------
# Base, cobbles and plaza layout
# ---------------------------------------------------------------------------
BASE_HALF_X = 1.0
BASE_HALF_Y = 0.75
BASE_Z0 = 0.0
SLAB_TOP = 0.10            # top of the mortar slab; cobbles rise from here
COBBLE_SEED = 20261221
COBBLE_ROWS = 10
COBBLE_COLS_EVEN = 12      # rows alternate 12 / 11 stones -> 6*12 + 4*11 = 116
COBBLE_COLS_ODD = 11
COBBLE_FIELD_X = 0.965     # stones stay inside x in [-0.965, 0.965]
COBBLE_FIELD_Y = 0.715     # stones stay inside y in [-0.715, 0.715]
COBBLE_H_MIN = 0.012
COBBLE_H_MAX = 0.030
COBBLE_RIM = 0.012         # top chamfer of the mortar slab
GROUND_Z = 0.126           # nominal standing height on the cobble field

# ---------------------------------------------------------------------------
# Stalls (front faces -Y, local ground z = 0)
# ---------------------------------------------------------------------------
STALL_Y = 0.33
STALL_SPECS = [
    {
        "key": "Stall_01_Apothecary", "title": "apothecary", "x": -0.625,
        "stripes": 8, "col_a": "cloth_teal", "col_b": "cloth_ivory",
        "dark_a": "cloth_teal_dark", "dark_b": "cloth_ivory_dark",
        "sign": "flask",
    },
    {
        "key": "Stall_02_Orchard", "title": "orchard and smokehouse", "x": 0.0,
        "stripes": 9, "col_a": "cloth_crimson", "col_b": "cloth_cream",
        "dark_a": "cloth_crimson_dark", "dark_b": "cloth_cream_dark",
        "sign": "apple",
    },
    {
        "key": "Stall_03_Bladesmith", "title": "bladesmith", "x": 0.625,
        "stripes": 7, "col_a": "cloth_purple", "col_b": "cloth_gold",
        "dark_a": "cloth_purple_dark", "dark_b": "cloth_gold_dark",
        "sign": "swords",
    },
]
STALL_ROOF_HALF_W = 0.28
STALL_ROOF_FRONT_Y = -0.33
STALL_ROOF_BACK_Y = 0.30
STALL_ROOF_FRONT_Z = 0.80
STALL_ROOF_BACK_Z = 0.95
STALL_ROOF_THICK = 0.018
COUNTER_TOP_Z = 0.42
SHELF_TOP_Z = 0.625
STALL_GOODS_Z = GROUND_Z + COUNTER_TOP_Z
STALL_SHELF_Z = GROUND_Z + SHELF_TOP_Z
SAUSAGE_RAIL_Z = 0.735
SAUSAGE_RAIL_Y = -0.30

# ---------------------------------------------------------------------------
# Market goods: real Blender collection instances
# ---------------------------------------------------------------------------
GOODS_SOURCE_ROOT = "Assets_Goods"
GOODS_CATEGORIES = [
    ("crates_of_fruit", "Goods_CrateFruit_", "Src_CrateFruit_"),
    ("hanging_sausages", "Goods_Sausages_", "Src_SausageString_"),
    ("potion_jars", "Goods_PotionJar_", "Src_PotionJar_"),
    ("stacked_weapons", "Goods_WeaponStack_", "Src_WeaponStack_"),
]

# name, source collection, location (x, y, z from ground), rotation z (deg)
GOODS_INSTANCES = [
    # apothecary (left stall) -------------------------------------------------
    ("Goods_PotionJar_01", "Src_PotionJar_Green", (-0.785, 0.27, STALL_GOODS_Z), 0.0),
    ("Goods_PotionJar_02", "Src_PotionJar_Cyan", (-0.645, 0.26, STALL_GOODS_Z), 0.0),
    ("Goods_PotionJar_03", "Src_PotionJar_Magenta", (-0.495, 0.27, STALL_GOODS_Z), 0.0),
    ("Goods_PotionJar_04", "Src_PotionJar_Cyan", (-0.72, 0.52, STALL_SHELF_Z), 0.0),
    ("Goods_PotionJar_05", "Src_PotionJar_Green", (-0.52, 0.52, STALL_SHELF_Z), 0.0),
    ("Goods_PotionJar_06", "Src_PotionJar_Hanging", (-0.425, 0.055, GROUND_Z + 0.60), 0.0),
    # orchard & smokehouse (middle stall) ------------------------------------
    ("Goods_CrateFruit_01", "Src_CrateFruit_Apples", (-0.125, 0.275, STALL_GOODS_Z), 0.0),
    ("Goods_CrateFruit_02", "Src_CrateFruit_Citrus", (0.125, 0.275, STALL_GOODS_Z), 0.0),
    ("Goods_CrateFruit_03", "Src_CrateFruit_Mixed", (-0.315, 0.02, GROUND_Z), 12.0),
    ("Goods_CrateFruit_04", "Src_CrateFruit_Apples", (0.30, -0.03, GROUND_Z), -14.0),
    ("Goods_CrateFruit_05", "Src_CrateFruit_Citrus", (-0.85, -0.16, GROUND_Z + 0.33), 8.0),
    ("Goods_Sausages_01", "Src_SausageString_A", (-0.15, STALL_Y + SAUSAGE_RAIL_Y, GROUND_Z + SAUSAGE_RAIL_Z), 0.0),
    ("Goods_Sausages_02", "Src_SausageString_B", (0.0, STALL_Y + SAUSAGE_RAIL_Y, GROUND_Z + SAUSAGE_RAIL_Z), 0.0),
    ("Goods_Sausages_03", "Src_SausageString_A", (0.14, STALL_Y + SAUSAGE_RAIL_Y, GROUND_Z + SAUSAGE_RAIL_Z), 0.0),
    # bladesmith (right stall) -----------------------------------------------
    ("Goods_WeaponStack_01", "Src_WeaponStack_Swords", (0.505, 0.335, STALL_GOODS_Z), 0.0),
    ("Goods_WeaponStack_02", "Src_WeaponStack_Axes", (0.745, 0.335, STALL_GOODS_Z), 0.0),
    ("Goods_WeaponStack_03", "Src_WeaponStack_Shields", (0.805, -0.075, GROUND_Z), -15.0),
    ("Goods_WeaponStack_04", "Src_WeaponStack_Swords", (0.86, -0.405, GROUND_Z), -30.0),
]

# ---------------------------------------------------------------------------
# Campfire (animated light + flames)
# ---------------------------------------------------------------------------
CAMPFIRE_POS = (0.55, -0.55)
CAMPFIRE_Z = GROUND_Z + 0.005
FIRE_LIGHT_ENERGY_RANGE = (140.0, 260.0)
FIRE_LIGHT_KEYS = 13          # frames 1, 5, 9, ... 49
FIRE_LIGHT_FRAMES = [FRAME_START + i * 4 for i in range(FIRE_LIGHT_KEYS)]
FIRE_LIGHT_MIN_KEY = 150.0
FIRE_LIGHT_MAX_KEY = 250.0
FIRE_FLAMES = ["Campfire_Flame_Outer", "Campfire_Flame_Mid", "Campfire_Flame_Inner"]

GOBLIN_OBJ = "Goblin_Merchant"
GOBLIN_POS = (-0.12, -0.10, GROUND_Z - 0.004)
GOBLIN_ROT_Z_DEG = 10.0
GOBLIN_MAX_TRIS = 3000
GOBLIN_SKIN_SWATCHES = {
    "goblin_skin", "goblin_skin_dark", "goblin_skin_light", "goblin_belly",
    "goblin_ear", "goblin_nose", "goblin_nose_tip", "goblin_wart",
}

# materials
MAT_PALETTE = "M_Palette"
MAT_EMISSIVE = "M_Palette_Emissive"
ATLAS_IMAGE_NAME = "Palette_Atlas_256"
MAX_MATERIALS = 2

# cameras
CAMERAS = {
    "Cam_Hero": {"res_x": 1600, "res_y": 1000, "exposure": 0.0},
    "Cam_Detail": {"res_x": 1600, "res_y": 1000, "exposure": 0.0},
    "Cam_Lanterns": {"res_x": 1400, "res_y": 1000, "exposure": 0.0},
}
