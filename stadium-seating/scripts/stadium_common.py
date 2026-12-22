"""Shared constants and layout maths for the Home End stadium seating project.

Everything is in metres, Blender Z-up. The arc centre (the centre spot of the
pitch wedge) is the world origin. Tier 1 is the innermost row and every tier
steps 0.8 m outward and 0.4 m upward from the one in front.
"""
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
ASSETS = os.path.join(ROOT, "assets")
RENDERS = os.path.join(ROOT, "renders")
BLEND_PATH = os.path.join(ROOT, "scene.blend")
GLB_PATH = os.path.join(ROOT, "model.glb")
REPORT_PATH = os.path.join(ASSETS, "report.json")
GLB_REPORT_PATH = os.path.join(ASSETS, "glb_report.json")
MODEL_JSON_PATH = os.path.join(ROOT, "model.json")
THUMBNAIL_PATH = os.path.join(ROOT, "thumbnail.webp")

# ----------------------------------------------------------------------------- layout
TIERS = 12
SEATS_PER_TIER = 40
INSTANCE_COUNT = TIERS * SEATS_PER_TIER  # 480
ARC_DEG = 120.0
THETA_START_DEG = -60.0
THETA_END_DEG = 60.0
R0 = 20.0                 # tier 1 seat origin radius from the arc centre
TIER_STEP_R = 0.8         # each tier steps 0.8 m outward
TIER_STEP_Z = 0.4         # each tier rises 0.4 m
Z0 = 0.4                  # tier 1 tread top above the pitch (pitch top is z = 0)
TREAD_DEPTH = 0.8         # radial tread depth, equal to the tier step
TREAD_FRONT_OFFSET = 0.30 # tread front edge sits this far inside the seat origin radius
R_IN = R0 - TREAD_FRONT_OFFSET            # 19.70
R_OUT = R_IN + TIERS * TREAD_DEPTH        # 29.30
SEAT_Z_TOP = Z0 + (TIERS - 1) * TIER_STEP_Z  # 4.80
SEAT_FORWARD_LOCAL = (0.0, -1.0, 0.0)     # the Seat_Source mesh faces local -Y

# Seat shell footprint used only for documentation / placement margin checks.
SEAT_BBOX_NOMINAL = {"x": 0.472, "y": 0.540, "z": 0.820}

# ----------------------------------------------------------------------------- names
SCENE_NAME = "Stadium_Home_End"
COLL_SOURCE = "Seat_Source"
COLL_SEATS = "Grandstand_Seats"
COLL_STRUCTURE = "Grandstand_Structure"
COLL_STUDIO = "Studio"
OBJ_SEAT = "Seat_Source"
MESH_SEAT = "Seat_Source"
OBJ_CONCRETE = "Concrete_Tiers"
MESH_CONCRETE = "Concrete_Tiers"
OBJ_APRON = "Apron_Pitch"
MESH_APRON = "Apron_Pitch"
OBJ_PLINTH = "Apron_Plinth"
MESH_PLINTH = "Apron_Plinth"

MAT_SEAT = "Seat_Plastic"
MAT_CONCRETE = "Concrete_Formwork"
MAT_TURF = "Turf_Striped"
MAT_TRACK = "Track_Clay"
MAT_PAINT = "Paint_White"
MAT_PLINTH = "Plinth_Graphite"
STRUCTURE_MATERIALS = [MAT_CONCRETE, MAT_TURF, MAT_TRACK, MAT_PAINT, MAT_PLINTH]

# ----------------------------------------------------------------------------- sections
# Three contiguous angular blocks per tier, 14 | 12 | 14 = 40 seats.
SECTIONS = [
    {"key": "A", "index": 0, "name": "Cobalt", "hex": "#2B4FC4", "seat_from": 1, "seat_to": 14},
    {"key": "B", "index": 1, "name": "Signal", "hex": "#F26A1B", "seat_from": 15, "seat_to": 26},
    {"key": "C", "index": 2, "name": "Teal", "hex": "#0FA59B", "seat_from": 27, "seat_to": 40},
]
SECTION_BY_KEY = {s["key"]: s for s in SECTIONS}

# ----------------------------------------------------------------------------- apron / plinth
PITCH_ARC_HALF_DEG = 63.5
TRACK_INNER_R = 18.2       # pitch ends and the clay warning track begins
TRACK_OUTER_R = R_IN       # 19.70, flush with the concrete front wall
PLINTH_ARC_HALF_DEG = 66.0
PLINTH_R = 30.15
PLINTH_TOP_Z = -0.05
PLINTH_BOTTOM_Z = -0.65
MARKING_Z = 0.006
MARKING_WIDTH = 0.12
CENTRE_CIRCLE_R = 9.15     # real football centre circle radius
CENTRE_SPOT_R = 0.15


# ----------------------------------------------------------------------------- colour helpers
def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c):
    c = max(0.0, min(1.0, c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def hex_to_srgb_rgb(hex_colour):
    text = hex_colour.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"bad hex colour: {hex_colour}")
    return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def hex_to_linear_rgb(hex_colour):
    return tuple(_srgb_to_linear(c) for c in hex_to_srgb_rgb(hex_colour))


def linear_to_hex(rgb):
    return "#" + "".join(f"{int(round(_linear_to_srgb(c) * 255)):02X}" for c in rgb[:3])


for _section in SECTIONS:
    _section["linear"] = hex_to_linear_rgb(_section["hex"])


def section_for_seat(seat_in_tier):
    """seat_in_tier is 1..40."""
    for section in SECTIONS:
        if section["seat_from"] <= seat_in_tier <= section["seat_to"]:
            return section
    raise ValueError(f"seat index out of range: {seat_in_tier}")


# ----------------------------------------------------------------------------- layout maths
def smoothstep(edge0, edge1, x):
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def seat_theta_deg(seat_in_tier):
    """40 seat centres span the full 120 degrees inclusively: -60 ... +60."""
    return THETA_START_DEG + (seat_in_tier - 1) * ARC_DEG / (SEATS_PER_TIER - 1)


def seat_radius(tier):
    """tier is 1..12."""
    return R0 + TIER_STEP_R * (tier - 1)


def seat_z(tier):
    """tier is 1..12."""
    return Z0 + TIER_STEP_Z * (tier - 1)


def seat_xy(tier, seat_in_tier):
    theta = math.radians(seat_theta_deg(seat_in_tier))
    radius = seat_radius(tier)
    return radius * math.cos(theta), radius * math.sin(theta)


def seat_location(tier, seat_in_tier):
    x, y = seat_xy(tier, seat_in_tier)
    return (x, y, seat_z(tier))


def seat_yaw_rad(tier, seat_in_tier):
    """Z rotation that turns the seat's local forward -Y to face the arc centre."""
    return math.radians(seat_theta_deg(seat_in_tier)) - math.pi / 2.0


def seat_yaw_deg(tier, seat_in_tier):
    return seat_theta_deg(seat_in_tier) - 90.0


def seat_name(tier, seat_in_tier):
    return f"Seat_T{tier:02d}_S{seat_in_tier:02d}"


def iter_seats():
    """Yield (name, tier, seat_in_tier) in tier-then-seat order."""
    for tier in range(1, TIERS + 1):
        for seat in range(1, SEATS_PER_TIER + 1):
            yield seat_name(tier, seat), tier, seat


def seat_world_forward(tier, seat_in_tier):
    """Seat local -Y in world space after its Z rotation."""
    yaw = seat_yaw_rad(tier, seat_in_tier)
    return (math.sin(yaw), -math.cos(yaw))


def section_counts():
    counts = {s["key"]: 0 for s in SECTIONS}
    for _, _, seat in iter_seats():
        counts[section_for_seat(seat)["key"]] += 1
    return counts


# ----------------------------------------------------------------------------- studio & cameras
# Cameras are created in build_stadium_seating.py; render_views.py reads these
# per-camera settings back from object custom properties.
CAMERAS = {
    # name: (res_x, res_y, exposure)
    "Cam_Hero": (1600, 1000, 0.0),
    "Cam_Top": (1600, 1000, 0.30),
    "Cam_Seat": (1600, 1000, 0.1),
    "Cam_Low": (1600, 1000, 0.0),
    "Cam_Rise": (1600, 1000, 0.0),
}
RENDER_OUTPUT = {
    "Cam_Hero": "hero",
    "Cam_Top": "top",
    "Cam_Seat": "seat",
    "Cam_Low": "low",
    "Cam_Rise": "rise",
}
RENDER_VIEWS = ["hero", "top", "seat", "low", "rise"]

# Hero framing (Blender Z-up): look-at target, camera position, lens in mm.
HERO_TARGET = (16.5, -0.9, 2.5)
HERO_CAMERA_LOCATION = (-31.0, -31.5, 35.0)
HERO_LENS_MM = 45.0

ALLOWED_VIEWER_KEYS = {
    "defaultView", "exposure", "bloom", "bloomThreshold",
    "environmentIntensity", "heroDirection", "hideNodes", "rig",
}
