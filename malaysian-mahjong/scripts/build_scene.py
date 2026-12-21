"""Build the Malaysian Mahjong tabletop scene (84 tiles + 4 chips + 2 dice).

Run: Blender --background --factory-startup --python scripts/build_scene.py

Low-poly but realistic: faceted rounded-rectangle tiles, 20-sided chips and a
chamfered mat, dressed with compact PBR textures (one 2048 px face atlas, two
tiling fabric colour + normal sets) and a soft studio rig. All dimensions in
this file are millimetres unless noted; geometry is stored in metres.

Collections:
  Mahjong (exported)  Table, Tiles_FaceUp, Tiles_FaceDown, Chips, Dice
  Studio              backdrop, lights, cameras (never exported)
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Matrix, Vector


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
rnd = random.Random(11)

# ----------------------------------------------------------------------------- dimensions
TILE_W, TILE_D, TILE_H = 23.0, 33.0, 15.0
PURPLE_H = 3.8
TILE_R = 4.2
SEG_TILE = 2            # outline segments per tile corner -> 12-sided rounded rectangle

CHIP_R, CHIP_T, CHIP_SEG = 15.0, 4.6, 20

DIE_SIZE, DIE_BEVEL, PIP_R, PIP_H, PIP_SPACING = 14.0, 2.4, 1.35, 0.34, 3.1

MAT_W, MAT_D, MAT_R = 824.0, 1056.0, 72.0
BORDER = 56.0
FELT_W, FELT_D, FELT_R = MAT_W - 2 * BORDER, MAT_D - 2 * BORDER, 24.0
RAIL_TOP, SLAB_BOTTOM = 2.4, -30.0
SEG_TABLE = 5           # outline segments per table corner -> 24-sided rounded rectangle
FELT_REPEAT, BLUE_REPEAT = 96.0, 32.0

ATLAS, GRID, CELL = 2304, 6, 384
ART_W, ART_H = 270, 384
FACE_ORDER = [
    "autumn", "mouse", "fei", "flower4", "green_dragon", "cat",
    "summer", "orchid2", "plum1", "winter", "circles_2", "gongzai",
    "circles_5", "circles_6", "circles_9", "circles_1", "circles_3", "circles_4",
    "circles_7", "circles_8", "east_wind", "south_wind", "west_wind", "north_wind",
    "red_dragon", "white_dragon", "spring", "characters_4", "characters_5", "characters_6",
    "characters_7", "ink_a", "ink_b", "ink_c", "ink_d",
]
FACE_CELLS = {name: (i % GRID, i // GRID) for i, name in enumerate(FACE_ORDER)}
assert len(FACE_ORDER) == 35 and len(FACE_CELLS) == 35

# ----------------------------------------------------------------------------- helpers
def srgb_to_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def col(r, g, b):
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def new_coll(name, parent):
    c = bpy.data.collections.new(name)
    parent.children.link(c)
    return c


def set_active(ob):
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def rounded_rect(w, d, r, seg):
    """CCW outline of a rounded rectangle centred on the origin (mm)."""
    r = max(0.2, min(r, w / 2 - 0.01, d / 2 - 0.01))
    pts = []
    corners = (
        (w / 2 - r, d / 2 - r, 0.0),
        (-w / 2 + r, d / 2 - r, 90.0),
        (-w / 2 + r, -d / 2 + r, 180.0),
        (w / 2 - r, -d / 2 + r, 270.0),
    )
    for cx, cy, a0 in corners:
        for i in range(seg + 1):
            a = math.radians(a0 + 90.0 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def loft_mesh(name, rings, band_mats, bottom_mat, top_mat, mats, smooth_bands=True):
    """Loft a stack of CCW outlines (pts in mm, z in mm) into a closed solid."""
    n = len(rings[0][0])
    verts = [(x * MM, y * MM, z * MM) for pts, z in rings for (x, y) in pts]
    faces, fmats = [], []
    for i in range(len(rings) - 1):
        a, b = i * n, (i + 1) * n
        for j in range(n):
            j2 = (j + 1) % n
            faces.append((a + j, a + j2, b + j2, b + j))
            fmats.append(band_mats[i])
    faces.append(tuple(range(n - 1, -1, -1)))
    fmats.append(bottom_mat)
    top = (len(rings) - 1) * n
    faces.append(tuple(range(top, top + n)))
    fmats.append(top_mat)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in mats:
        me.materials.append(m)
    band_faces = (len(rings) - 1) * n
    for p, mi in zip(me.polygons, fmats):
        p.material_index = mi
        p.use_smooth = smooth_bands and p.index < band_faces
    me.update()
    return me


# ----------------------------------------------------------------------------- reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "MahjongScene"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

root = scene.collection
C_MAHJONG = new_coll("Mahjong", root)
C_TABLE = new_coll("Table", C_MAHJONG)
C_UP = new_coll("Tiles_FaceUp", C_MAHJONG)
C_DOWN = new_coll("Tiles_FaceDown", C_MAHJONG)
C_CHIPS = new_coll("Chips", C_MAHJONG)
C_DICE = new_coll("Dice", C_MAHJONG)
C_STUDIO = new_coll("Studio", root)


# ----------------------------------------------------------------------------- materials
def principled(name, base, rough=0.5, coat=0.0, coat_rough=0.06, sheen=0.0, sheen_rough=0.55,
               metallic=0.0, specular=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = base
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = coat_rough
    if sheen > 0.0 and "Sheen Weight" in b.inputs:
        b.inputs["Sheen Weight"].default_value = sheen
        b.inputs["Sheen Roughness"].default_value = sheen_rough
    if specular is not None and "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = specular
    # Every mesh here is a closed solid, so single-sided keeps the web export clean.
    mat.use_backface_culling = True
    return mat, b


def load_image(path, non_color=False):
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return img


def image_node(nt, path, non_color=False, loc=(-500, 250)):
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = load_image(path, non_color)
    node.location = loc
    return node


def fabric_material(name, color_path, normal_path, rough, normal_strength):
    # No sheen layer: glTF's KHR_materials_sheen would add a full-white velvet rim
    # in three.js that washes the cloth out (the Blender sheen weight is not exported).
    mat, b = principled(name, (0.2, 0.4, 0.2, 1), rough=rough, specular=0.35)
    nt = mat.node_tree
    tex = image_node(nt, color_path, loc=(-520, 260))
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    ntex = image_node(nt, normal_path, non_color=True, loc=(-720, -140))
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = normal_strength
    nmap.location = (-360, -140)
    nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], b.inputs["Normal"])
    return mat


def face_material(path):
    mat, b = principled("Tile_FaceAtlas", col(244, 240, 228), rough=0.50, coat=0.0, specular=0.28)
    nt = mat.node_tree
    tex = image_node(nt, path, loc=(-360, 220))
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    return mat


TEX = f"{ROOT}/assets/tex"
MAT_IVORY, _ = principled("Tile_Ivory", col(241, 237, 224), rough=0.24, coat=0.32, coat_rough=0.07)
MAT_PURPLE, _ = principled("Tile_PurpleBack", col(148, 35, 107), rough=0.22, coat=0.34, coat_rough=0.07)
MAT_FACE = face_material(f"{TEX}/faces_atlas.png")
MAT_CHIP, _ = principled("Chip_Lavender", col(170, 106, 224), rough=0.36, coat=0.18, coat_rough=0.09)
MAT_PIP, _ = principled("Dice_Pip", col(26, 30, 44), rough=0.34, coat=0.2)
MAT_BACKDROP, _ = principled("Studio_Backdrop", col(21, 23, 29), rough=1.0, specular=0.1)
MAT_FELT = fabric_material("Table_GreenFelt", f"{TEX}/felt_color.jpg", f"{TEX}/felt_normal.jpg",
                           rough=0.92, normal_strength=0.7)
MAT_BLUE = fabric_material("Table_BlueBorder", f"{TEX}/blue_color.jpg", f"{TEX}/blue_normal.jpg",
                           rough=0.82, normal_strength=0.55)


# ----------------------------------------------------------------------------- tile meshes
IVORY_I, PURPLE_I, FACE_I = 0, 1, 2


def build_tile_mesh(name, face_key=None):
    profile = [
        (0.0, 1.05),               # purple bottom chamfer (hidden when face-up)
        (0.55, 0.0),
        (PURPLE_H, 0.0),           # purple / ivory seam
        (TILE_H - 1.0, 0.0),
        (TILE_H - 0.38, 0.40),     # rounded top shoulder, two low-poly steps
        (TILE_H, 1.05),
    ]
    rings = [(rounded_rect(TILE_W - 2 * ins, TILE_D - 2 * ins, TILE_R - ins, SEG_TILE), z)
             for z, ins in profile]
    bands = [PURPLE_I, PURPLE_I, IVORY_I, IVORY_I, IVORY_I]
    if face_key is None:
        me = loft_mesh(name, rings, bands, PURPLE_I, IVORY_I, [MAT_IVORY, MAT_PURPLE])
    else:
        me = loft_mesh(name, rings, bands, PURPLE_I, FACE_I, [MAT_IVORY, MAT_PURPLE, MAT_FACE])
        uvl = me.uv_layers.new(name="UVMap")
        col_i, row_i = FACE_CELLS[face_key]
        pad = (CELL - ART_W) // 2
        u0 = (col_i * CELL + pad) / ATLAS
        u1 = (col_i * CELL + pad + ART_W) / ATLAS
        v1 = 1.0 - row_i / GRID
        v0 = 1.0 - (row_i + 1) / GRID
        top_inset = profile[-1][1]
        hx, hy = (TILE_W - 2 * top_inset) / 2, (TILE_D - 2 * top_inset) / 2
        top_poly = me.polygons[-1]
        assert len(top_poly.vertices) == len(rings[0][0])
        for li in top_poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            x, y = co.x / MM, co.y / MM
            uvl.data[li].uv = (u0 + (x + hx) / (2 * hx) * (u1 - u0), v0 + (y + hy) / (2 * hy) * (v1 - v0))
    return me


TILE_MESHES = {"down": build_tile_mesh("TileMesh_Down", None)}
for _key in FACE_ORDER:
    TILE_MESHES[_key] = build_tile_mesh(f"TileMesh_{_key}", _key)

TILE_RECORDS = []   # (name, face, x, y, yaw_deg, down, zextra)


def add_tile(name, face, x, y, yaw, down, coll, zextra=0.0):
    me = TILE_MESHES["down" if face is None else face]
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if down:
        # Flipped 180 deg about X puts the purple back on top and hangs the tile
        # down to -TILE_H, so the origin is lifted by one tile height per level.
        ob.rotation_euler = (math.pi, 0.0, R(yaw))
        ob.location = (x * MM, y * MM, (TILE_H + zextra) * MM)
    else:
        ob.rotation_euler = (0.0, 0.0, R(yaw))
        ob.location = (x * MM, y * MM, zextra * MM)
    TILE_RECORDS.append((name, face, x, y, yaw, down, zextra))
    return ob


# ----------------------------------------------------------------------------- tile layout
# Photo-rectified layout in table-centred millimetres (+X right, +Y away from the
# player's seat).  Yaw is the rotation about +Z from the upright pose where the
# printed top of the face points +Y.  All 80 tiles visible in reference.jpg are
# placed: 62 face-up and 18 face-down (the two-high wall and the cropped stack).
FACE_UP_GROUPS = []
FACE_DOWN_GROUPS = []


def add_up(group, idx, face, x, y, yaw):
    ob = add_tile(f"Tile_Up_{group}_{idx:02d}_{face}", face, x, y, yaw, False, C_UP)
    FACE_UP_GROUPS.append((group, idx, face, x, y, yaw))
    return ob


def add_down(group, idx, x, y, yaw, zextra=0.0):
    ob = add_tile(f"Tile_Down_{group}_{idx:02d}", None, x, y, yaw, True, C_DOWN, zextra)
    FACE_DOWN_GROUPS.append((group, idx, x, y, yaw, zextra))
    return ob


# --- Two face-up rows in front of the player ---------------------------------
UP_BACK = ["autumn", "mouse", "fei", "flower4", "green_dragon", "green_dragon", "green_dragon",
           "cat", "summer", "orchid2", "fei", "plum1", "winter"]
UP_FRONT = ["circles_2", "circles_2", "gongzai", "circles_5", "circles_5", "circles_5",
            "circles_6", "circles_6", "gongzai", "circles_9", "circles_9"]
YAW_BACK = [-1.2, -0.6, 0.6, 1.4, 0.2, -0.4, 0.6, 0.8, 1.0, 1.2, 1.0, 1.8, -2.2]
YAW_FRONT = [0.6, 0.2, -0.6, 0.0, 0.4, 0.9, 0.6, -0.2, 0.4, 1.4, 0.8]
PITCH = 23.7
ROW_BACK_Y, ROW_BACK_X = -215.0, -187.7
ROW_FRONT_Y, ROW_FRONT_X = ROW_BACK_Y - 38.0, ROW_BACK_X + 23.7
for i, face in enumerate(UP_BACK):
    add_up("BackRow", i + 1, face, ROW_BACK_X + i * PITCH, ROW_BACK_Y + rnd.uniform(-0.25, 0.25),
           YAW_BACK[i] + rnd.uniform(-0.25, 0.25))
for i, face in enumerate(UP_FRONT):
    add_up("FrontRow", i + 1, face, ROW_FRONT_X + i * PITCH, ROW_FRONT_Y + rnd.uniform(-0.25, 0.25),
           YAW_FRONT[i] + rnd.uniform(-0.25, 0.25))

# --- Left long column: 10 face-up tiles turned 90 deg clockwise --------------
# Near (partly cropped by the photo's left edge) to far.
LEFT_LONG = ["circles_8", "circles_6", "circles_7", "ink_a", "ink_b",
             "ink_c", "ink_d", "circles_3", "circles_3", "circles_3"]
LONG_HEAD = R(2.2)
LONG_X, LONG_Y, COL_PITCH = -237.1, 38.3, 23.9
for k, face in enumerate(LEFT_LONG):
    x = LONG_X + k * COL_PITCH * math.sin(LONG_HEAD) + rnd.uniform(-0.3, 0.3)
    y = LONG_Y + k * COL_PITCH * math.cos(LONG_HEAD) + rnd.uniform(-0.3, 0.3)
    add_up("LeftLong", k + 1, face, x, y, -90.0 + rnd.uniform(-1.6, 1.6))

# --- Left short column: 5 face-up tiles turned 90 deg counter-clockwise -----
# The spring tile (4th) is turned the opposite way, upside-down to its neighbours.
LEFT_SHORT = ["circles_9", "circles_8", "circles_7", "spring", "summer"]
SHORT_HEAD = R(-2.0)
SHORT_X, SHORT_Y = -180.8, 26.2
for k, face in enumerate(LEFT_SHORT):
    x = SHORT_X + k * COL_PITCH * math.sin(SHORT_HEAD) + rnd.uniform(-0.3, 0.3)
    y = SHORT_Y + k * COL_PITCH * math.cos(SHORT_HEAD) + rnd.uniform(-0.3, 0.3)
    yaw = (-90.0 if face == "spring" else 90.0) + rnd.uniform(-1.6, 1.6)
    add_up("LeftShort", k + 1, face, x, y, yaw)

# --- Centre scatter: nine loose face-up discards -----------------------------
SCATTER = [
    ("north_wind", -99.2, 14.9, 48.0),
    ("circles_4", -75.6, -38.1, -6.0),
    ("circles_4", -66.4, -101.3, 4.0),
    ("red_dragon", -50.0, 33.2, 42.0),
    ("green_dragon", -31.8, -56.5, -65.0),
    ("red_dragon", -3.6, 27.2, -90.0),
    ("west_wind", 0.7, -27.3, 180.0),
    ("circles_4", -3.0, -108.5, -82.0),
    ("circles_8", 34.0, -55.6, -4.0),
]
for idx, (face, x, y, yaw) in enumerate(SCATTER, 1):
    add_up("Scatter", idx, face, x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3),
           yaw + rnd.uniform(-1.0, 1.0))

# --- Far cluster: four face-up tiles at the dealer's side --------------------
FAR = [
    ("east_wind", -36.0, 305.0, -10.0),
    ("south_wind", -18.0, 311.0, -8.0),
    ("circles_3", -29.3, 231.3, -8.0),
    ("fei", -16.9, 166.0, 82.0),
]
for idx, (face, x, y, yaw) in enumerate(FAR, 1):
    add_up("FarCluster", idx, face, x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3),
           yaw + rnd.uniform(-1.0, 1.0))

# --- Top-right hand row: eight face-up tiles along the right edge ------------
# Nearest is plum 1, then three circles-1, then four characters tiles.
HAND_ROW = ["plum1", "circles_1", "circles_1", "circles_1",
            "characters_4", "characters_5", "characters_6", "characters_7"]
HAND_HEAD = R(-16.4)
HAND_X, HAND_Y = 131.8, 154.2
for k, face in enumerate(HAND_ROW):
    x = HAND_X + k * COL_PITCH * math.sin(HAND_HEAD) + rnd.uniform(-0.3, 0.3)
    y = HAND_Y + k * COL_PITCH * math.cos(HAND_HEAD) + rnd.uniform(-0.3, 0.3)
    yaw = (90.0 + 16.4) + rnd.uniform(-1.8, 1.8)
    add_up("HandRow", k + 1, face, x, y, yaw)
# The tile lying beside the row under the player's fingers.
add_up("HandSide", 1, "gongzai", 137.4, 244.0, 118.0 + rnd.uniform(-2.0, 2.0))

# --- Right-edge tiles cropped by the photo frame -----------------------------
# Nothing but the purple backs of the 2-high stack and a corner of ivory are
# visible, so the hidden face is supplied as a valid white dragon.
for lvl in range(2):
    add_down("RightStack", lvl + 1, 160.0, 206.0, 25.0 + rnd.uniform(-1.0, 1.0), 15.15 * lvl)
add_up("RightEdge", 1, "white_dragon", 155.0, 3.0, 24.0)

# --- Face-down wall: 7 two-high columns plus the turned corner column --------
WALL_DIR = 15.5
TH_WALL = R(WALL_DIR)
WALL_NEAR_X, WALL_NEAR_Y = 118.5, 37.0
WALL_COLS = 7
for k in range(WALL_COLS):
    x = WALL_NEAR_X - k * COL_PITCH * math.sin(TH_WALL)
    y = WALL_NEAR_Y + k * COL_PITCH * math.cos(TH_WALL)
    for lvl in range(2):
        add_down("Wall", k * 2 + lvl + 1, x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3),
                 WALL_DIR + 90.0 + rnd.uniform(-0.8, 0.8), 15.15 * lvl)
# Corner column: sits beyond the far end of the run, flush with the near edge
# of the wall and turned 90 degrees.
CORNER_X = (WALL_NEAR_X - WALL_COLS * COL_PITCH * math.sin(TH_WALL) - 28.45 * math.sin(TH_WALL)
            - 6.5 * math.cos(TH_WALL))
CORNER_Y = (WALL_NEAR_Y + WALL_COLS * COL_PITCH * math.cos(TH_WALL) + 28.45 * math.cos(TH_WALL)
            - 6.5 * math.sin(TH_WALL))
for lvl in range(2):
    add_down("WallCorner", lvl + 1, CORNER_X + rnd.uniform(-0.3, 0.3), CORNER_Y + rnd.uniform(-0.3, 0.3),
             WALL_DIR + rnd.uniform(-0.8, 0.8), 15.15 * lvl)

print("Tile count:", len(TILE_RECORDS), "face-up:", len(FACE_UP_GROUPS), "face-down:", len(FACE_DOWN_GROUPS))
assert len(TILE_RECORDS) == 80, len(TILE_RECORDS)

# ----------------------------------------------------------------------------- chips
def build_chip_mesh(name):
    def circle(radius):
        return [(radius * math.cos(2 * math.pi * i / CHIP_SEG), radius * math.sin(2 * math.pi * i / CHIP_SEG))
                for i in range(CHIP_SEG)]

    rings = [
        (circle(CHIP_R - 0.95), 0.0),
        (circle(CHIP_R), 0.6),
        (circle(CHIP_R), CHIP_T - 0.6),
        (circle(CHIP_R - 0.95), CHIP_T),
    ]
    return loft_mesh(name, rings, [0, 0, 0], 0, 0, [MAT_CHIP])


CHIP_MESH = build_chip_mesh("ChipMesh")
CHIPS = [("Chip_1", -12.0, -385.0, 10), ("Chip_2", -28.0, -410.0, 40),
         ("Chip_3", -45.0, -436.0, -15), ("Chip_4", 26.0, -408.0, 25)]
for name, x, y, yaw in CHIPS:
    ob = bpy.data.objects.new(name, CHIP_MESH)
    C_CHIPS.objects.link(ob)
    ob.location = (x * MM, y * MM, 0.0)
    ob.rotation_euler = (0.0, 0.0, R(yaw))


# ----------------------------------------------------------------------------- dice
def build_dice_mesh(name):
    s = DIE_SIZE * MM
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = v.co * s
    result = bmesh.ops.bevel(bm, geom=list(bm.edges), offset=DIE_BEVEL * MM, segments=2, profile=0.5,
                             affect="EDGES", clamp_overlap=True)
    for f in bm.faces:
        f.material_index = 0
    spacing = PIP_SPACING * MM
    layouts = {
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (-1, 1), (1, -1), (1, 1)],
        5: [(-1, -1), (-1, 1), (0, 0), (1, -1), (1, 1)],
        6: [(-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 0), (1, 1)],
    }
    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
    pip_faces = [(Z, X, Y, 3), (-Z, X, -Y, 4), (-Y, X, Z, 5), (Y, X, Z, 2), (X, Y, Z, 6), (-X, Y, Z, 1)]
    for n, t1, t2, value in pip_faces:
        n, t1, t2 = n.normalized(), t1.normalized(), t2.normalized()
        basis = Matrix(((t1.x, t2.x, n.x, 0), (t1.y, t2.y, n.y, 0), (t1.z, t2.z, n.z, 0), (0, 0, 0, 1)))
        for u, v in layouts[value]:
            center = t1 * (u * spacing) + t2 * (v * spacing) + n * (s / 2 - 0.10 * MM + PIP_H * MM / 2)
            m = Matrix.Translation(center) @ basis
            before = set(bm.faces)
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8,
                                  radius1=PIP_R * MM, radius2=PIP_R * MM, depth=PIP_H * MM, matrix=m)
            for f in bm.faces:
                if f not in before:
                    f.material_index = 1
    for f in bm.faces:
        f.smooth = True
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(MAT_IVORY)
    me.materials.append(MAT_PIP)
    # Keep the flat pip caps and cube face centres crisp.
    for p in me.polygons:
        if len(p.vertices) > 4:
            p.use_smooth = False
    me.update()
    return me


DICE_MESH = build_dice_mesh("DiceMesh")
DICE = [("Die_1", -228.0, 374.0, (0.0, 0.0, R(24.0))),
        ("Die_2", -213.5, 376.0, (R(-90.0), 0.0, R(-18.0)))]
for name, x, y, rot in DICE:
    ob = bpy.data.objects.new(name, DICE_MESH)
    C_DICE.objects.link(ob)
    ob.location = (x * MM, y * MM, (DIE_SIZE / 2 + 0.002) * MM)
    ob.rotation_euler = rot


# ----------------------------------------------------------------------------- table
def build_table_blue():
    seg = SEG_TABLE
    W, D, R0 = MAT_W, MAT_D, MAT_R
    FW, FD, FR = FELT_W, FELT_D, FELT_R

    def rr(w, d, r):
        return rounded_rect(w, d, max(r, 0.6), seg)

    rings = [
        (rr(W - 10, D - 10, R0 - 5), SLAB_BOTTOM),
        (rr(W - 2.6, D - 2.6, R0 - 1.3), SLAB_BOTTOM + 1.5),
        (rr(W, D, R0), SLAB_BOTTOM + 6.0),
        (rr(W, D, R0), RAIL_TOP - 4.6),
        (rr(W - 2.0, D - 2.0, R0 - 1.0), RAIL_TOP - 1.4),
        (rr(W - 4.8, D - 4.8, R0 - 2.4), RAIL_TOP),
        (rr(FW + 3.0, FD + 3.0, FR + 1.5), RAIL_TOP),
        (rr(FW + 0.9, FD + 0.9, FR + 0.45), RAIL_TOP - 1.4),
        (rr(FW + 0.9, FD + 0.9, FR + 0.45), -2.0),
    ]
    nb = len(rings) - 1
    me = loft_mesh("Table_BlueBorder_mesh", rings, [0] * nb, 0, 0, [MAT_BLUE])
    n = len(rings[0][0])
    side = rings[2][0]
    s_acc = [0.0]
    for j in range(n):
        x0, y0 = side[j]
        x1, y1 = side[(j + 1) % n]
        s_acc.append(s_acc[-1] + math.hypot(x1 - x0, y1 - y0))
    uvl = me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        planar = abs(p.normal.z) > 0.55
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            x, y, z = co.x / MM, co.y / MM, co.z / MM
            if planar:
                uvl.data[li].uv = (x / BLUE_REPEAT, y / BLUE_REPEAT)
            else:
                j = me.loops[li].vertex_index % n
                uvl.data[li].uv = (s_acc[j] / BLUE_REPEAT, z / BLUE_REPEAT)
    return me


def build_table_felt():
    seg = SEG_TABLE
    FW, FD, FR = FELT_W + 0.8, FELT_D + 0.8, FELT_R + 0.4
    rings = [
        (rounded_rect(FW - 8, FD - 8, FR - 4, seg), -1.8),
        (rounded_rect(FW, FD, FR, seg), -0.6),
        (rounded_rect(FW, FD, FR, seg), 0.0),
    ]
    me = loft_mesh("Table_GreenFelt_mesh", rings, [0, 0], 0, 0, [MAT_FELT])
    uvl = me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uvl.data[li].uv = ((co.x / MM) / FELT_REPEAT, (co.y / MM) / FELT_REPEAT)
    return me


blue = bpy.data.objects.new("Table_BlueBorder", build_table_blue())
C_TABLE.objects.link(blue)
felt = bpy.data.objects.new("Table_GreenFelt", build_table_felt())
C_TABLE.objects.link(felt)

# Studio backdrop (render only).
bd_me = bpy.data.meshes.new("BackdropMesh")
S = 6.0
bd_me.from_pydata([(-S, -S, 0), (S, -S, 0), (S, S, 0), (-S, S, 0)], [], [(0, 1, 2, 3)])
bd_me.materials.append(MAT_BACKDROP)
bd = bpy.data.objects.new("Studio_Backdrop", bd_me)
C_STUDIO.objects.link(bd)
bd.location = (0.0, 0.0, SLAB_BOTTOM * MM)

# ----------------------------------------------------------------------------- world, lights, cameras
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.16, 0.19, 0.27, 1.0)
bg.inputs[1].default_value = 0.14
scene.world = world


def add_area(name, loc_mm, target_mm, size_mm, power, color=(1, 1, 1), size2_mm=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = power
    ld.color = color
    if size2_mm:
        ld.shape = "RECTANGLE"
        ld.size = size_mm * MM
        ld.size_y = size2_mm * MM
    else:
        ld.shape = "SQUARE"
        ld.size = size_mm * MM
    ob = bpy.data.objects.new(name, ld)
    C_STUDIO.objects.link(ob)
    ob.location = Vector(loc_mm) * MM
    direction = Vector(target_mm) * MM - ob.location
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return ob


add_area("Light_Key", (-600, -860, 1120), (0, -20, 0), 1050, 38.0, (1.0, 0.95, 0.88), size2_mm=720)
add_area("Light_Fill", (860, -500, 700), (0, -40, 0), 900, 3.5, (0.78, 0.87, 1.0), size2_mm=700)
add_area("Light_Rim", (260, 900, 820), (0, 120, 0), 760, 22.0, (1.0, 0.96, 0.90), size2_mm=220)

CAMERAS = {}


def add_camera(name, loc_mm, target_mm, lens, res, exposure=0.0, ortho_scale=None, straight_down=False):
    cd = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, cd)
    C_STUDIO.objects.link(ob)
    ob.location = Vector(loc_mm) * MM
    if straight_down:
        ob.rotation_euler = (0.0, 0.0, 0.0)
    else:
        direction = Vector(target_mm) * MM - ob.location
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 24.0
    cd.lens = lens
    cd.clip_start = 0.02
    cd.clip_end = 60.0
    if ortho_scale:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


add_camera("Cam_Hero", (1406.6, -1196.7, 1030.0), (40, -50, 0), 57.0, (1600, 1000), exposure=0.62)
add_camera("Cam_Photo", (32.8, -1416.0, 571.2), (-40.1, -118.3, 0), 67.7, (1200, 1600), exposure=0.55)
add_camera("Cam_Closeup", (-66, -690, 300), (-22, -250, 0), 36.0, (1600, 1100), exposure=0.50)
add_camera("Cam_Chips", (40, -790, 250), (-8, -318, 4), 42.0, (1500, 1000), exposure=0.50)
add_camera("Cam_TopDown", (0, 0, 2000), (0, 0.01, 0), 50.0, (1200, 1500), exposure=0.50,
           ortho_scale=1.17, straight_down=True)
scene.camera = CAMERAS["Cam_Hero"]

# ----------------------------------------------------------------------------- render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 3
scene.cycles.glossy_bounces = 4
scene.cycles.transmission_bounces = 2
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
scene.render.resolution_percentage = 100

# ----------------------------------------------------------------------------- save
bpy.context.view_layer.update()
try:
    bpy.ops.file.pack_all()
except Exception as exc:
    print("pack failed:", repr(exc))
blend_path = os.path.join(ROOT, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)
print("Objects:", len([o for o in C_MAHJONG.all_objects if o.type == "MESH"]), "meshes in Mahjong;",
      "data meshes:", len(bpy.data.meshes))
print("BUILD DONE")
