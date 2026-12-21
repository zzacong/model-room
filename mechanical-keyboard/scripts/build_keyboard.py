"""Build Keycap Sixty: a compact 60% mechanical keyboard in cream, graphite and orange.

Run:  Blender -b --factory-startup --python scripts/build_keyboard.py

Everything is modelled at real scale in metres (design dimensions below are in
millimetres and converted once). The exported geometry lives in the `Keyboard`
collection tree: `Keycaps` (61 individually modelled caps with legends),
`Chassis` (aluminium case, recessed mounting plate, switch housings) and
`Accessories` (four rubber feet, USB-C receptacle). The sweep, lights and
cameras live in `Studio` and are never exported.
"""
import math
import os

import bmesh
import bpy
from mathutils import Vector


def use_cycles_gpu():
    """Render and bake on the Metal GPU when available, falling back to CPU."""
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(device.type == "METAL" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MM = 0.001
R = math.radians

# ----------------------------------------------------------------------------- dimensions (mm)
PITCH = 19.05  # standard MX key pitch (0.75 in)
ROWS_N = 5
COLS_UNITS = 15.0
FIELD_W = COLS_UNITS * PITCH
FIELD_D = ROWS_N * PITCH

CHASSIS_W = 310.0
CHASSIS_D = 118.5
CHASSIS_R = 10.0
CHASSIS_Z0 = 1.8  # underside, resting on the rubber feet
CHASSIS_Z1 = 16.0
SEAM_Z = 5.5  # shadow groove between the lower tray and upper case

POCKET_W = 292.2  # recessed key bed
POCKET_D = 101.7
POCKET_R = 5.1
POCKET_FLOOR = 10.8

PLATE_W = 291.2  # mounting plate sits on the pocket floor
PLATE_D = 100.7
PLATE_R = 4.6
PLATE_Z0 = 10.83
PLATE_Z1 = 12.23
SWITCH_HOLE = 14.2
SWITCH_TOP = 15.92

KEYCAP_BASE_Z = 15.5  # skirt bottom, over the switch housings
CAP_BASE_GAP = 1.25
CAP_TOP_INSET_X = 2.35
CAP_TOP_INSET_Y = 2.3
CAP_BASE_R = 1.75
CAP_TOP_R = 1.9
DISH_R = 50.0  # spherical dish radius of the key top
CORNER_SEGS = 5  # 5 arc segments per rounded corner
EDGE_SEGS = 4  # 4 intervals along each straight side so the dish interpolates truly
RING_SIZE = 4 * (CORNER_SEGS + EDGE_SEGS)  # 36 points per ring
TOP_RING_SCALES = (0.20, 0.42, 0.64, 0.84)

# Subtle OEM-style row sculpt: rear rows lean toward the typist, front rows
# away, so the key tops form one shallow arc.
ROW_H = (8.75, 8.0, 7.65, 8.0, 8.7)
ROW_TILT_DEG = (4.0, 1.8, 0.0, -1.8, -4.0)

# Rubber feet: pills under the four corners of the chassis.
FEET_W = 24.0
FEET_D = 10.0
FEET_H = 1.85
FEET_X = CHASSIS_W / 2 - 30.0
FEET_Y = CHASSIS_D / 2 - 17.0

# Rear USB-C: a pill recess in the rear wall with a recessed steel socket.
USB_Z = 7.6
USB_RECESS_W = 15.0
USB_RECESS_H = 7.2
USB_RECESS_Y = 52.9  # inner end of the milled pocket
USB_SHELL_W = 9.5
USB_SHELL_H = 3.5
USB_SHELL_Y_FRONT = 57.35  # 1.9 mm inside the rear face
USB_SHELL_Y_BACK = 53.25
USB_TONGUE_Y = (54.5, 57.2)

# Colours (sRGB 0-255).
PALETTE = {
    "case": (74, 78, 85),
    "plate": (38, 41, 46),
    "switch": (28, 29, 32),
    "cream": (232, 219, 192),
    "graphite": (45, 48, 54),
    "orange": (236, 99, 27),
    "legend_dark": (36, 38, 42),
    "legend_cream": (240, 231, 210),
    "rubber": (18, 19, 21),
    "usb_steel": (186, 189, 194),
    "usb_dark": (22, 23, 26),
    "sweep": (178, 171, 160),
}

LEGEND_EXTRUDE = 0.012
LEGEND_LIFT = 0.035

# ----------------------------------------------------------------------------- layout
ALPHA, MOD, ACCENT = "cream", "graphite", "orange"


def dual(top, bottom):
    """Two stacked centred glyphs on one key: shifted symbol above, base below."""
    return [(top, 2.0, 2.08), (bottom, 3.3, -1.22)]


def stacked(top, bottom, top_h, bottom_h, top_y=2.08, bottom_y=-1.22):
    """Stacked legend with explicit nominal cap heights for punctuation."""
    return [(top, top_h, top_y), (bottom, bottom_h, bottom_y)]


def label(text, height):
    return [(text, height, 0.0)]


def glyph(ch, height=3.5):
    return [(ch, height, 0.0)]


ROWS = [
    # Row 0 — number row, 14 keys
    [
        ("Esc", 1.0, ACCENT, label("ESC", 2.7)),
        ("1", 1.0, ALPHA, dual("!", "1")),
        ("2", 1.0, ALPHA, dual("@", "2")),
        ("3", 1.0, ALPHA, dual("#", "3")),
        ("4", 1.0, ALPHA, dual("$", "4")),
        ("5", 1.0, ALPHA, dual("%", "5")),
        ("6", 1.0, ALPHA, dual("^", "6")),
        ("7", 1.0, ALPHA, dual("&", "7")),
        ("8", 1.0, ALPHA, dual("*", "8")),
        ("9", 1.0, ALPHA, dual("(", "9")),
        ("0", 1.0, ALPHA, dual(")", "0")),
        ("Minus", 1.0, ALPHA, stacked("_", "-", 4.4, 4.0, 1.6, -1.3)),
        ("Equal", 1.0, ALPHA, stacked("+", "=", 2.8, 4.0, 2.0, -1.35)),
        ("Backspace", 2.0, MOD, label("BACKSPACE", 2.0)),
    ],
    # Row 1 — QWERTY row, 14 keys
    [
        ("Tab", 1.5, MOD, label("TAB", 2.6)),
        ("Q", 1.0, ALPHA, glyph("Q")),
        ("W", 1.0, ALPHA, glyph("W")),
        ("E", 1.0, ALPHA, glyph("E")),
        ("R", 1.0, ALPHA, glyph("R")),
        ("T", 1.0, ALPHA, glyph("T")),
        ("Y", 1.0, ALPHA, glyph("Y")),
        ("U", 1.0, ALPHA, glyph("U")),
        ("I", 1.0, ALPHA, glyph("I")),
        ("O", 1.0, ALPHA, glyph("O")),
        ("P", 1.0, ALPHA, glyph("P")),
        ("BracketLeft", 1.0, MOD, stacked("{", "[", 2.0, 3.0, 2.25, -1.35)),
        ("BracketRight", 1.0, MOD, stacked("}", "]", 2.0, 3.0, 2.25, -1.35)),
        ("Backslash", 1.5, MOD, stacked("|", "\\", 2.0, 3.1, 2.25, -1.35)),
    ],
    # Row 2 — home row, 13 keys
    [
        ("CapsLock", 1.75, MOD, label("CAPS", 2.4)),
        ("A", 1.0, ALPHA, glyph("A")),
        ("S", 1.0, ALPHA, glyph("S")),
        ("D", 1.0, ALPHA, glyph("D")),
        ("F", 1.0, ALPHA, glyph("F")),
        ("G", 1.0, ALPHA, glyph("G")),
        ("H", 1.0, ALPHA, glyph("H")),
        ("J", 1.0, ALPHA, glyph("J")),
        ("K", 1.0, ALPHA, glyph("K")),
        ("L", 1.0, ALPHA, glyph("L")),
        ("Semicolon", 1.0, ALPHA, stacked(":", ";", 2.8, 3.5, 2.05, -1.25)),
        ("Quote", 1.0, ALPHA, stacked("\"", "'", 3.4, 3.8, 2.0, -1.35)),
        ("Enter", 2.25, MOD, label("ENTER", 2.3)),
    ],
    # Row 3 — shift row, 12 keys
    [
        ("ShiftLeft", 2.25, MOD, label("SHIFT", 2.3)),
        ("Z", 1.0, ALPHA, glyph("Z")),
        ("X", 1.0, ALPHA, glyph("X")),
        ("C", 1.0, ALPHA, glyph("C")),
        ("V", 1.0, ALPHA, glyph("V")),
        ("B", 1.0, ALPHA, glyph("B")),
        ("N", 1.0, ALPHA, glyph("N")),
        ("M", 1.0, ALPHA, glyph("M")),
        ("Comma", 1.0, ALPHA, stacked("<", ",", 2.4, 4.2, 1.8, -1.5)),
        ("Period", 1.0, ALPHA, stacked(">", ".", 2.2, 5.2, 1.55, -1.45)),
        ("Slash", 1.0, ALPHA, stacked("?", "/", 2.2, 3.2, 2.15, -1.3)),
        ("ShiftRight", 2.75, MOD, label("SHIFT", 2.3)),
    ],
    # Row 4 — bottom row, 8 keys
    [
        ("ControlLeft", 1.25, MOD, label("CTRL", 2.4)),
        ("MetaLeft", 1.25, MOD, label("WIN", 2.4)),
        ("AltLeft", 1.25, MOD, label("ALT", 2.6)),
        ("Space", 6.25, ALPHA, label("SPACE", 2.1)),
        ("AltRight", 1.25, MOD, label("ALT", 2.6)),
        ("MetaRight", 1.25, MOD, label("WIN", 2.4)),
        ("Menu", 1.25, MOD, label("MENU", 2.0)),
        ("ControlRight", 1.25, MOD, label("CTRL", 2.4)),
    ],
]

# Convert unit layout into millimetre key centres and spans.
KEYS = []  # (row, name, x_center, y_center, width_u, cap_kind, legends)
for row_index, row in enumerate(ROWS):
    cursor = 0.0
    y_center = (ROWS_N - 1) * PITCH / 2 - row_index * PITCH
    for name, width_u, cap_kind, legends in row:
        x_center = -FIELD_W / 2 + (cursor + width_u / 2) * PITCH
        KEYS.append((row_index, name, x_center, y_center, width_u, cap_kind, legends))
        cursor += width_u
    if abs(cursor - COLS_UNITS) > 1e-9:
        raise SystemExit(f"row {row_index} spans {cursor}u, expected {COLS_UNITS}u")
if len(KEYS) != 61:
    raise SystemExit(f"expected 61 keys, built layout with {len(KEYS)}")

# ----------------------------------------------------------------------------- scene reset
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for coll in list(bpy.data.collections):
    bpy.data.collections.remove(coll)
for block in (
    bpy.data.meshes,
    bpy.data.curves,
    bpy.data.materials,
    bpy.data.lights,
    bpy.data.cameras,
    bpy.data.worlds,
):
    for item in list(block):
        block.remove(item)

scene = bpy.context.scene
scene.name = "KeycapSixty"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "MILLIMETERS"


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


C_KEYBOARD = new_collection("Keyboard", scene.collection)
C_KEYCAPS = new_collection("Keycaps", C_KEYBOARD)
C_CHASSIS = new_collection("Chassis", C_KEYBOARD)
C_ACCESSORIES = new_collection("Accessories", C_KEYBOARD)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def principled(name, rgb, roughness, metallic=0.0, specular=0.5, coat=0.0, coat_roughness=0.25, ior=1.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = srgb(*rgb)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["IOR"].default_value = ior
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if "Coat Weight" in bsdf.inputs and coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    mat.diffuse_color = srgb(*rgb)
    return mat


MAT_CASE = principled("Aluminum_Case", PALETTE["case"], 0.34, metallic=0.85, specular=0.5)
MAT_PLATE = principled("Aluminum_Plate", PALETTE["plate"], 0.42, metallic=0.8, specular=0.5)
MAT_SWITCH = principled("Switch_Charcoal", PALETTE["switch"], 0.38, metallic=0.0)
MAT_CREAM = principled("Keycap_Cream", PALETTE["cream"], 0.46, coat=0.06, coat_roughness=0.35, specular=0.45)
MAT_GRAPHITE = principled("Keycap_Graphite", PALETTE["graphite"], 0.44, coat=0.06, coat_roughness=0.35, specular=0.45)
MAT_ORANGE = principled("Keycap_Orange", PALETTE["orange"], 0.42, coat=0.08, coat_roughness=0.3, specular=0.45)
MAT_LEGEND_DARK = principled("Legend_Ink", PALETTE["legend_dark"], 0.5, specular=0.35)
MAT_LEGEND_CREAM = principled("Legend_Cream", PALETTE["legend_cream"], 0.5, specular=0.35)
MAT_RUBBER = principled("Rubber_Black", PALETTE["rubber"], 0.9, specular=0.3)
MAT_USB_STEEL = principled("USB_Steel", PALETTE["usb_steel"], 0.2, metallic=0.95, specular=0.5)
MAT_USB_DARK = principled("USB_Insert", PALETTE["usb_dark"], 0.5, specular=0.35)
MAT_SWEEP = principled("Studio_Sweep", PALETTE["sweep"], 0.85, specular=0.25)

CAP_MATERIALS = {"cream": MAT_CREAM, "graphite": MAT_GRAPHITE, "orange": MAT_ORANGE}
LEGEND_FOR_CAP = {
    "cream": MAT_LEGEND_DARK,
    "graphite": MAT_LEGEND_CREAM,
    "orange": MAT_LEGEND_CREAM,
}

# ----------------------------------------------------------------------------- geometry helpers
def make_object(name, verts_mm, faces, collection, materials, face_mats=None, smooth=True, sharp_angle=35.0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(x * MM, y * MM, z * MM) for (x, y, z) in verts_mm], [], faces)
    for mat in materials:
        mesh.materials.append(mat)
    if face_mats is not None:
        for poly, mat_index in zip(mesh.polygons, face_mats):
            poly.material_index = mat_index
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if smooth:
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=R(sharp_angle))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def rounded_rect_ring(a, b, r, segs, edge_segs=EDGE_SEGS):
    """Counter-clockwise rounded-rectangle outline with 4*(segs+edge_segs) points.

    Extra points along each straight side let the dished top follow the analytic
    surface between the corner arcs instead of cutting across on a flat chord.
    """
    r = max(0.0, min(r, a, b))
    corners = (
        (a - r, b - r, 0.0),
        (-(a - r), b - r, math.pi / 2),
        (-(a - r), -(b - r), math.pi),
        (a - r, -(b - r), 1.5 * math.pi),
    )
    arcs = []
    for cx, cy, start in corners:
        arc = []
        for i in range(segs + 1):
            ang = start + (math.pi / 2) * i / segs
            arc.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        arcs.append(arc)
    pts = []
    for c in range(4):
        pts.extend(arcs[c])
        p0 = arcs[c][-1]
        p1 = arcs[(c + 1) % 4][0]
        for i in range(1, edge_segs):
            t = i / edge_segs
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    return pts


def loft_side_faces(n_rings, ring_size, base_vertex=0):
    """Quads between consecutive rings; ring vertices are stored back to back."""
    faces = []
    for ring in range(n_rings - 1):
        r0 = base_vertex + ring * ring_size
        r1 = r0 + ring_size
        for k in range(ring_size):
            k2 = (k + 1) % ring_size
            faces.append((r0 + k, r0 + k2, r1 + k2, r1 + k))
    return faces


def dish(x, y, cylindrical=False):
    """Concave key-top height above the centre: spherical, or cylindrical for wide keys."""
    return (y * y + (0.0 if cylindrical else x * x)) / (2.0 * DISH_R)


# ----------------------------------------------------------------------------- keycap legends
_GLYPH_RAW = {}
_GLYPH_SCALED = {}
TMP_COLL = new_collection("_tmp", scene.collection)


def legend_weight(text):
    """Bfont runs light; thicken letters and words, but keep punctuation shapes open."""
    if len(text) == 1:
        return 0.020 if text.isalnum() else 0.011
    if len(text) <= 3:
        return 0.014
    return 0.008


def glyph_raw(text):
    if text in _GLYPH_RAW:
        return _GLYPH_RAW[text]
    curve = bpy.data.curves.new("_legend", "FONT")
    curve.body = text
    curve.size = 1.0
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.extrude = LEGEND_EXTRUDE
    curve.offset = legend_weight(text)
    curve.resolution_u = 2
    obj = bpy.data.objects.new("_legend", curve)
    TMP_COLL.objects.link(obj)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    verts = [(v.co.x, v.co.y, v.co.z) for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.curves.remove(curve)
    bpy.data.meshes.remove(mesh)
    _GLYPH_RAW[text] = (verts, faces)
    return _GLYPH_RAW[text]


REF_CAP_HEIGHT = None


def glyph_scaled(text, target_height):
    """Glyph mesh in millimetres, bounding box centred on the origin.

    Scaling against the capital-H height rather than each glyph's own bbox
    keeps commas, quotes and underscores in their natural proportions.
    """
    global REF_CAP_HEIGHT
    if REF_CAP_HEIGHT is None:
        h_verts, _ = glyph_raw("H")
        ys = [v[1] for v in h_verts]
        REF_CAP_HEIGHT = max(ys) - min(ys)
    key = (text, round(target_height, 3))
    if key in _GLYPH_SCALED:
        return _GLYPH_SCALED[key]
    verts, faces = glyph_raw(text)
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    scale = target_height / REF_CAP_HEIGHT
    cx = (max(xs) + min(xs)) / 2.0
    cy = (max(ys) + min(ys)) / 2.0
    out = [((x - cx) * scale, (y - cy) * scale, z * scale) for (x, y, z) in verts]
    _GLYPH_SCALED[key] = (out, faces)
    return _GLYPH_SCALED[key]


# ----------------------------------------------------------------------------- keycap builder
def build_keycap_mesh(width_u, row_index, cap_kind, legends):
    """Return local millimetre vertices, faces and material indices (z=0 at skirt bottom)."""
    height = ROW_H[row_index]
    tilt_tan = math.tan(R(math.radians(ROW_TILT_DEG[row_index])))
    cylindrical = width_u > 1.25
    base_len = width_u * PITCH - CAP_BASE_GAP
    base_dep = PITCH - CAP_BASE_GAP
    a_b, b_b = base_len / 2.0, base_dep / 2.0
    a_t = a_b - CAP_TOP_INSET_X
    b_t = b_b - CAP_TOP_INSET_Y

    base_ring = rounded_rect_ring(a_b, b_b, CAP_BASE_R, CORNER_SEGS)
    top_boundary = rounded_rect_ring(a_t, b_t, CAP_TOP_R, CORNER_SEGS)
    rim_z = [height + dish(x, y, cylindrical) for (x, y) in top_boundary]

    rings = []
    # Concave top: concentric rings shrinking to the dished centre.
    for scale in TOP_RING_SCALES:
        ring = rounded_rect_ring(a_t * scale, b_t * scale, max(0.35, CAP_TOP_R * scale), CORNER_SEGS)
        rings.append([(x, y, height + dish(x, y, cylindrical)) for (x, y) in ring])
    # Rounded top shoulder rolling over into the tapered side wall.
    bevel = rounded_rect_ring(a_t + 0.32, b_t + 0.32, CAP_TOP_R + 0.32, CORNER_SEGS)
    rings.append([(x, y, rim_z[k] - 0.085) for k, (x, y) in enumerate(bevel)])
    shoulder = rounded_rect_ring(a_t + 0.95, b_t + 0.95, CAP_TOP_R + 0.95, CORNER_SEGS)
    shoulder_ring = [(x, y, rim_z[k] - 0.48) for k, (x, y) in enumerate(shoulder)]
    rings.append(shoulder_ring)
    base_side = [(x, y, 0.55) for (x, y) in base_ring]
    mid = [
        (
            shoulder_ring[k][0] + (base_side[k][0] - shoulder_ring[k][0]) * 0.52,
            shoulder_ring[k][1] + (base_side[k][1] - shoulder_ring[k][1]) * 0.52,
            shoulder_ring[k][2] + (base_side[k][2] - shoulder_ring[k][2]) * 0.52,
        )
        for k in range(len(base_ring))
    ]
    rings.append(mid)
    rings.append(base_side)
    # Bottom chamfer, flat skirt rim, then the hollow underside.
    bottom_bevel = rounded_rect_ring(a_b - 0.32, b_b - 0.32, CAP_BASE_R - 0.28, CORNER_SEGS)
    rings.append([(x, y, 0.06) for (x, y) in bottom_bevel])
    bottom_outer = rounded_rect_ring(a_b - 0.5, b_b - 0.5, CAP_BASE_R - 0.42, CORNER_SEGS)
    rings.append([(x, y, 0.0) for (x, y) in bottom_outer])
    inset = rounded_rect_ring(a_b - 1.35, b_b - 1.35, CAP_BASE_R - 0.95, CORNER_SEGS)
    rings.append([(x, y, 0.0) for (x, y) in inset])
    rings.append([(x, y, 3.1) for (x, y) in inset])
    ceiling = rounded_rect_ring((a_b - 1.35) * 0.86, (b_b - 1.35) * 0.86, (CAP_BASE_R - 0.95) * 0.86, CORNER_SEGS)
    rings.append([(x, y, 3.65) for (x, y) in ceiling])

    ring_size = len(base_ring)
    verts = []
    for ring in rings:
        verts.extend(ring)
    top_center_index = len(verts)
    verts.append((0.0, 0.0, height))
    under_center_index = len(verts)
    verts.append((0.0, 0.0, 3.72))

    faces = []
    face_mats = []
    # Top fan and the concentric top rings.
    for k in range(ring_size):
        k2 = (k + 1) % ring_size
        faces.append((top_center_index, k, k2))
        face_mats.append(0)
    faces.extend(loft_side_faces(len(rings), ring_size, 0))
    face_mats.extend([0] * (len(faces) - len(face_mats)))
    last_ring_start = (len(rings) - 1) * ring_size
    for k in range(ring_size):
        k2 = (k + 1) % ring_size
        faces.append((under_center_index, last_ring_start + k2, last_ring_start + k))
        face_mats.append(0)

    # Shear instead of rotating so the skirt bottom stays level on the switches.
    def to_local(x, y, z):
        return (x, y, z + y * tilt_tan)

    local_verts = [to_local(x, y, z) for (x, y, z) in verts]

    # Legends follow the dished top surface, staggered slightly above it.
    for text, target_height, y_offset in legends:
        g_verts, g_faces = glyph_scaled(text, target_height)
        offset = len(local_verts)
        for gx, gy, gz in g_verts:
            x = gx
            y = gy + y_offset
            z = height + dish(x, y, cylindrical) + LEGEND_LIFT + gz
            local_verts.append(to_local(x, y, z))
        for face in g_faces:
            faces.append(tuple(offset + i for i in face))
            face_mats.append(1)

    return local_verts, faces, face_mats


def build_keycaps():
    for row_index, name, x_center, y_center, width_u, cap_kind, legends in KEYS:
        local_verts, faces, face_mats = build_keycap_mesh(width_u, row_index, cap_kind, legends)
        verts = [(x + x_center, y + y_center, z + KEYCAP_BASE_Z) for (x, y, z) in local_verts]
        obj = make_object(
            f"Keycap_{name}",
            verts,
            faces,
            C_KEYCAPS,
            [CAP_MATERIALS[cap_kind], LEGEND_FOR_CAP[cap_kind]],
            face_mats,
            smooth=True,
            sharp_angle=35.0,
        )
        obj["row"] = row_index
        obj["units"] = width_u
        obj["cap_colour"] = cap_kind
        obj["legend"] = " ".join(text for text, _, _ in legends)


# ----------------------------------------------------------------------------- chassis pieces
def build_chassis_case():
    segs = 8
    A, B, Rr = CHASSIS_W / 2, CHASSIS_D / 2, CHASSIS_R
    # Rounded profile rings from the bottom face up to the top face.
    profile = [
        (2.2, CHASSIS_Z0),
        (1.35, CHASSIS_Z0 + 0.05),
        (0.65, CHASSIS_Z0 + 0.25),
        (0.18, CHASSIS_Z0 + 0.65),
        (0.0, CHASSIS_Z0 + 1.10),
        (0.0, SEAM_Z - 0.25),
        (0.45, SEAM_Z - 0.08),
        (0.45, SEAM_Z + 0.32),
        (0.0, SEAM_Z + 0.50),
        (0.0, CHASSIS_Z1 - 2.40),
        (0.18, CHASSIS_Z1 - 1.60),
        (0.60, CHASSIS_Z1 - 0.90),
        (1.25, CHASSIS_Z1 - 0.35),
        (2.15, CHASSIS_Z1 - 0.07),
        (3.00, CHASSIS_Z1),
    ]
    verts = []
    for inset, z in profile:
        ring = rounded_rect_ring(A - inset, B - inset, Rr - inset, segs)
        verts.extend((x, y, z) for (x, y) in ring)
    ring_size = 4 * (segs + EDGE_SEGS)
    faces = loft_side_faces(len(profile), ring_size, 0)
    # Top and bottom caps are single convex n-gons; booleans cleanly replace the top.
    faces.append(tuple(reversed(range(ring_size))))
    top_start = (len(profile) - 1) * ring_size
    faces.append(tuple(top_start + k for k in range(ring_size)))
    case = make_object("Chassis_Case", verts, faces, C_CHASSIS, [MAT_CASE], smooth=False)

    # Recessed mounting pocket cut from the top.
    pocket = rounded_rect_ring(POCKET_W / 2, POCKET_D / 2, POCKET_R, segs)
    pocket_verts = [(x, y, POCKET_FLOOR) for (x, y) in pocket] + [(x, y, CHASSIS_Z1 + 4.0) for (x, y) in pocket]
    pocket_faces = loft_side_faces(2, ring_size, 0)
    pocket_faces.append(tuple(reversed(range(ring_size))))
    pocket_faces.append(tuple(ring_size + k for k in range(ring_size)))
    cutter = make_object("_pocket_cutter", pocket_verts, pocket_faces, TMP_COLL, [MAT_CASE], smooth=False)

    # Stadium-shaped USB-C recess bored into the rear wall.
    usb_ring = rounded_rect_ring(USB_RECESS_W / 2, USB_RECESS_H / 2, USB_RECESS_H / 2, 6)
    usb_size = len(usb_ring)
    usb_verts = [(x, USB_RECESS_Y, USB_Z + z) for (x, z) in usb_ring] + [
        (x, B + 3.0, USB_Z + z) for (x, z) in usb_ring
    ]
    usb_faces = loft_side_faces(2, usb_size, 0)
    usb_faces.append(tuple(reversed(range(usb_size))))
    usb_faces.append(tuple(usb_size + k for k in range(usb_size)))
    usb_cutter = make_object("_usb_cutter", usb_verts, usb_faces, TMP_COLL, [MAT_CASE], smooth=False)

    for target, label, solver in ((cutter, "Pocket", "EXACT"), (usb_cutter, "UsbRecess", "EXACT")):
        bpy.context.view_layer.objects.active = case
        case.select_set(True)
        modifier = case.modifiers.new(label, "BOOLEAN")
        modifier.operation = "DIFFERENCE"
        modifier.solver = solver
        modifier.object = target
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        bpy.data.objects.remove(target, do_unlink=True)

    # Tiny machined chamfer on the two cut openings.
    bevel = case.modifiers.new("EdgeChamfer", "BEVEL")
    bevel.width = 0.22 * MM
    bevel.segments = 2
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = R(55.0)
    bevel.harden_normals = False
    bpy.ops.object.modifier_apply(modifier=bevel.name)

    case.data.materials.clear()
    case.data.materials.append(MAT_CASE)
    case.data.update()
    case.data.shade_smooth()
    case.data.set_sharp_from_angle(angle=R(38.0))
    return case


def build_mounting_plate():
    a_out, b_out, r_out = PLATE_W / 2, PLATE_D / 2, PLATE_R
    hole = SWITCH_HOLE / 2
    holes = [(x_center - hole, y_center - hole, x_center + hole, y_center + hole)
             for (_, _, x_center, y_center, _, _, _) in KEYS]
    xs = {-a_out, a_out}
    ys = {-b_out, b_out}
    for x0, y0, x1, y1 in holes:
        xs.update((round(x0, 4), round(x1, 4)))
        ys.update((round(y0, 4), round(y1, 4)))
    xs = sorted(xs)
    ys = sorted(ys)
    nx, ny = len(xs) - 1, len(ys) - 1

    def in_hole(cx, cy):
        for x0, y0, x1, y1 in holes:
            if x0 < cx < x1 and y0 < cy < y1:
                return True
        return False

    def round_corner(x, y):
        ax, by = a_out - r_out, b_out - r_out
        sx = 1.0 if x >= 0 else -1.0
        sy = 1.0 if y >= 0 else -1.0
        if abs(x) > ax and abs(y) > by:
            dx, dy = abs(x) - ax, abs(y) - by
            length = math.hypot(dx, dy)
            if length > r_out:
                return sx * (ax + dx / length * r_out), sy * (by + dy / length * r_out)
        return x, y

    solid = [[False] * ny for _ in range(nx)]
    for i in range(nx):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(ny):
            cy = (ys[j] + ys[j + 1]) / 2
            solid[i][j] = not in_hole(cx, cy)

    points = {}
    verts = []

    def vid(i, j, z):
        key = (i, j, z)
        if key not in points:
            x, y = round_corner(xs[i], ys[j])
            points[key] = len(verts)
            verts.append((x, y, z))
        return points[key]

    faces = []
    for i in range(nx):
        for j in range(ny):
            if not solid[i][j]:
                continue
            faces.append((vid(i, j, PLATE_Z1), vid(i + 1, j, PLATE_Z1), vid(i + 1, j + 1, PLATE_Z1), vid(i, j + 1, PLATE_Z1)))
            faces.append((vid(i, j, PLATE_Z0), vid(i, j + 1, PLATE_Z0), vid(i + 1, j + 1, PLATE_Z0), vid(i + 1, j, PLATE_Z0)))
            neighbors = (
                (i - 1, j, (i, j), (i, j + 1)),
                (i + 1, j, (i + 1, j + 1), (i + 1, j)),
                (i, j - 1, (i + 1, j), (i, j)),
                (i, j + 1, (i, j + 1), (i + 1, j + 1)),
            )
            for ni, nj, p0, p1 in neighbors:
                if 0 <= ni < nx and 0 <= nj < ny and solid[ni][nj]:
                    continue
                a0, a1 = p0
                b0, b1 = p1
                faces.append((vid(a0, a1, PLATE_Z0), vid(b0, b1, PLATE_Z0), vid(b0, b1, PLATE_Z1), vid(a0, a1, PLATE_Z1)))

    return make_object("Chassis_MountingPlate", verts, faces, C_CHASSIS, [MAT_PLATE], smooth=False, sharp_angle=30.0)


def build_switches():
    segs = 3
    ring_size = 4 * (segs + EDGE_SEGS)
    verts, faces = [], []
    base_z = PLATE_Z1 - 0.55
    for (_, _, x_center, y_center, _, _, _) in KEYS:
        start = len(verts)
        a0, r0 = 6.7, 1.25
        profiles = [
            (rounded_rect_ring(a0, a0, r0, segs), base_z),
            (rounded_rect_ring(a0, a0, r0, segs), 15.15),
            (rounded_rect_ring(a0 - 0.42, a0 - 0.42, r0 - 0.3, segs), 15.70),
            (rounded_rect_ring(a0 - 0.85, a0 - 0.85, r0 - 0.55, segs), SWITCH_TOP),
        ]
        for ring, z in profiles:
            verts.extend((x_center + x, y_center + y, z) for (x, y) in ring)
        faces.extend(loft_side_faces(len(profiles), ring_size, start))
        faces.append(tuple(reversed([start + k for k in range(ring_size)])))
        top_start = start + (len(profiles) - 1) * ring_size
        faces.append(tuple(top_start + k for k in range(ring_size)))
    return make_object("Chassis_Switches", verts, faces, C_CHASSIS, [MAT_SWITCH], smooth=True, sharp_angle=40.0)


# ----------------------------------------------------------------------------- accessories
def build_feet():
    segs = 5
    ring_size = 4 * (segs + EDGE_SEGS)
    names = (("Foot_FrontLeft", -FEET_X, -FEET_Y), ("Foot_FrontRight", FEET_X, -FEET_Y),
             ("Foot_RearLeft", -FEET_X, FEET_Y), ("Foot_RearRight", FEET_X, FEET_Y))
    for name, fx, fy in names:
        a, b, r = FEET_W / 2, FEET_D / 2, FEET_D / 2
        profile = [
            (rounded_rect_ring(a - 0.55, b - 0.55, r - 0.55, segs), 0.0),
            (rounded_rect_ring(a - 0.14, b - 0.14, r - 0.14, segs), 0.26),
            (rounded_rect_ring(a, b, r, segs), 0.85),
            (rounded_rect_ring(a, b, r, segs), FEET_H),
        ]
        verts = []
        for ring, z in profile:
            verts.extend((fx + x, fy + y, z) for (x, y) in ring)
        faces = loft_side_faces(len(profile), ring_size, 0)
        faces.append(tuple(reversed(range(ring_size))))
        top_start = (len(profile) - 1) * ring_size
        faces.append(tuple(top_start + k for k in range(ring_size)))
        obj = make_object(f"Accessory_{name}", verts, faces, C_ACCESSORIES, [MAT_RUBBER], smooth=True, sharp_angle=45.0)
        obj["placement"] = name.split("_", 1)[1]


def build_usb_c():
    segs = 5
    ring_size = 4 * (segs + EDGE_SEGS)

    # Hollow steel receptacle shell, open toward the rear.
    outer = rounded_rect_ring(USB_SHELL_W / 2, USB_SHELL_H / 2, USB_SHELL_H / 2, segs)
    inner = rounded_rect_ring(USB_SHELL_W / 2 - 0.5, USB_SHELL_H / 2 - 0.5, USB_SHELL_H / 2 - 0.5, segs)
    yf, yb = USB_SHELL_Y_FRONT, USB_SHELL_Y_BACK
    verts = []
    # 0 outer front, 1 outer back, 2 inner front, 3 inner back
    for ring, y in ((outer, yf), (outer, yb), (inner, yf), (inner, yb)):
        verts.extend((x, y, USB_Z + z) for (x, z) in ring)
    faces = []
    for k in range(ring_size):
        k2 = (k + 1) % ring_size
        of, ob, inf, inb = k, ring_size + k, 2 * ring_size + k, 3 * ring_size + k
        of2, ob2, inf2, inb2 = k2, ring_size + k2, 2 * ring_size + k2, 3 * ring_size + k2
        faces.append((of, of2, ob2, ob))  # outer wall
        faces.append((inf, inb, inb2, inf2))  # inner wall
        faces.append((of, inf, inf2, of2))  # front lip
        faces.append((ob, ob2, inb2, inb))  # back lip
    make_object("Accessory_USBC_Shell", verts, faces, C_ACCESSORIES, [MAT_USB_STEEL], smooth=True, sharp_angle=45.0)

    # Dark back insert closing the shell interior.
    back_ring = rounded_rect_ring(USB_SHELL_W / 2 - 0.52, USB_SHELL_H / 2 - 0.52, USB_SHELL_H / 2 - 0.52, segs)
    b0, b1 = USB_RECESS_Y + 0.05, yb + 0.25
    verts = [(x, b0, USB_Z + z) for (x, z) in back_ring] + [(x, b1, USB_Z + z) for (x, z) in back_ring]
    faces = loft_side_faces(2, ring_size, 0)
    faces.append(tuple(reversed(range(ring_size))))
    faces.append(tuple(ring_size + k for k in range(ring_size)))
    make_object("Accessory_USBC_Back", verts, faces, C_ACCESSORIES, [MAT_USB_DARK], smooth=True, sharp_angle=45.0)

    # Central contact tongue, lightly chamfered at both ends.
    t_back, t_front = USB_TONGUE_Y
    chamfer = 0.14
    tongue_profiles = [
        (3.4 - chamfer, 0.36 - chamfer, 0.34 - chamfer, t_back),
        (3.4, 0.36, 0.34, t_back + chamfer),
        (3.4, 0.36, 0.34, t_front - chamfer),
        (3.4 - chamfer, 0.36 - chamfer, 0.34 - chamfer, t_front),
    ]
    verts = []
    for a, b, r, y in tongue_profiles:
        ring = rounded_rect_ring(a, b, max(0.05, r), segs)
        verts.extend((x, y, USB_Z + z) for (x, z) in ring)
    faces = loft_side_faces(4, ring_size, 0)
    faces.append(tuple(reversed(range(ring_size))))
    top_start = 3 * ring_size
    faces.append(tuple(top_start + k for k in range(ring_size)))
    make_object("Accessory_USBC_Tongue", verts, faces, C_ACCESSORIES, [MAT_USB_DARK], smooth=True, sharp_angle=45.0)


# ----------------------------------------------------------------------------- build geometry
build_keycaps()
build_chassis_case()
build_mounting_plate()
build_switches()
build_feet()
build_usb_c()

# Drop the temporary text collection and orphaned cutter meshes so they never
# land in the saved file.
bpy.data.collections.remove(TMP_COLL)
for mesh in list(bpy.data.meshes):
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)

# ----------------------------------------------------------------------------- studio sweep
def build_sweep_mesh(name, width, y_floor_end, bend_radius, wall_height):
    profile = [(-3.0, 0.0)]
    steps = 24
    for i in range(1, steps + 1):
        t = (math.pi / 2.0) * i / steps
        profile.append((y_floor_end + bend_radius * math.sin(t), bend_radius * (1.0 - math.cos(t))))
    profile.append((y_floor_end + bend_radius, wall_height))
    verts, faces = [], []
    for y, z in profile:
        verts.append((-width / 2.0, y, z))
        verts.append((width / 2.0, y, z))
    for i in range(len(profile) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new("Studio_Sweep")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(MAT_SWEEP)
    mesh.update()
    mesh.shade_smooth()
    obj = bpy.data.objects.new("Studio_Sweep", mesh)
    C_STUDIO.objects.link(obj)
    obj.location = (0.0, 0.0, -0.0002)
    return obj


build_sweep_mesh("Studio_Sweep", 4.0, 0.52, 0.46, 2.6)

# ----------------------------------------------------------------------------- world + lights
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.46, 0.43, 0.39, 1.0)
bg.inputs[1].default_value = 0.22
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = "RECTANGLE" if size_y is not None else "SQUARE"
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


add_area("Light_Key_Softbox", (-0.42, -0.46, 0.50), (0.0, -0.005, 0.012), 0.58, 9.5,
         color=(1.0, 0.96, 0.90), size_y=0.42)
add_area("Light_Fill_Cool", (0.52, -0.30, 0.34), (0.0, 0.0, 0.012), 0.52, 3.6,
         color=(0.90, 0.95, 1.0), size_y=0.40)
add_area("Light_Rim_Warm", (-0.40, 0.46, 0.30), (0.0, 0.01, 0.02), 0.50, 9.0,
         color=(1.0, 0.94, 0.86), size_y=0.16)
add_area("Light_Rim_Cool", (0.44, 0.40, 0.30), (0.0, 0.01, 0.02), 0.46, 5.5,
         color=(0.86, 0.93, 1.0), size_y=0.14)
add_area("Light_Top_Softbox", (0.02, 0.02, 0.76), (0.0, 0.0, 0.0), 0.60, 3.0,
         color=(0.96, 0.97, 1.0), size_y=0.42)
add_area("Light_Backdrop_Wash", (0.0, 0.46, 0.78), (0.0, 1.05, 0.34), 0.95, 6.5,
         color=(0.86, 0.96, 1.0), size_y=0.55)

# ----------------------------------------------------------------------------- cameras
CAMERAS = {}


def add_camera(name, loc, target, lens, res, ortho_scale=None, exposure=0.0, euler=None):
    data = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    if euler is not None:
        ob.rotation_euler = euler
    else:
        direction = Vector(target) - Vector(loc)
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    data.sensor_fit = "VERTICAL"
    data.sensor_height = 24.0
    data.lens = lens
    data.clip_start = 0.005
    data.clip_end = 80.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


def orbit_camera(name, target, azimuth_deg, elevation_deg, distance, lens, res, exposure=0.0):
    az = R(azimuth_deg)
    el = R(elevation_deg)
    target = Vector(target)
    loc = target + Vector(
        (
            distance * math.cos(el) * math.sin(az),
            -distance * math.cos(el) * math.cos(az),
            distance * math.sin(el),
        )
    )
    return add_camera(name, loc, target, lens, res, exposure=exposure)


cam_hero = orbit_camera("Cam_Hero", (0.004, -0.002, 0.011), -22.0, 38.0, 0.69, 72.0, (1600, 1000))
scene.camera = cam_hero
orbit_camera("Cam_Detail", (-0.090, 0.006, 0.018), -30.0, 35.0, 0.33, 82.0, (1600, 1000))
add_camera(
    "Cam_Top",
    (0.0, 0.0, 0.80),
    (0.0, 0.0, 0.0),
    50.0,
    (1600, 1000),
    ortho_scale=0.234,
    euler=(0.0, 0.0, 0.0),
)
orbit_camera("Cam_Rear", (0.018, 0.040, 0.011), 157.0, 19.0, 0.34, 82.0, (1600, 1000))
orbit_camera("Cam_Underside", (0.0, 0.002, 0.047), -22.0, 58.0, 0.62, 68.0, (1600, 1000))

# ----------------------------------------------------------------------------- render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
scene.cycles.max_bounces = 10
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 4
scene.cycles.transparent_max_bounces = 8
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = 1600
scene.render.resolution_y = 1000
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- report + save
bpy.context.view_layer.update()
print("COLLECTIONS", [(c.name, len(c.objects)) for c in (C_KEYCAPS, C_CHASSIS, C_ACCESSORIES, C_STUDIO)])
print("KEYCAPS", len(C_KEYCAPS.objects), "CHASSIS", len(C_CHASSIS.objects), "ACCESSORIES", len(C_ACCESSORIES.objects))
print("Saved", os.path.join(ROOT, "scene.blend"))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BUILD DONE")
