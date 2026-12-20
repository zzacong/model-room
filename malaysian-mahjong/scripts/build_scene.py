"""Build the Malaysian 3-player mahjong tabletop scene (84 tiles) in Blender.

Run:  Blender --background --factory-startup --python scripts/build_scene.py
All dimensions in this file are millimetres unless noted; converted to metres on creation.
"""
import bpy
import bmesh
import math
import os
import random
from mathutils import Vector, Matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MM = 0.001
R = math.radians
rnd = random.Random(11)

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

# ----------------------------------------------------------------------------- reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "MahjongScene"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

root = scene.collection
C_TABLE = new_coll("Table", root)
C_UP = new_coll("Tiles_FaceUp", root)
C_DOWN = new_coll("Tiles_FaceDown", root)
C_CHIPS = new_coll("Chips", root)
C_DICE = new_coll("Dice", root)
C_STUDIO = new_coll("Studio", root)

# ----------------------------------------------------------------------------- materials
def principled(name, base, rough=0.5, coat=0.0, coat_rough=0.05, sheen=0.0, sheen_rough=0.5,
               metallic=0.0, ior=1.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = base
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    b.inputs["IOR"].default_value = ior
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = coat_rough
    if "Sheen Weight" in b.inputs:
        b.inputs["Sheen Weight"].default_value = sheen
        b.inputs["Sheen Roughness"].default_value = sheen_rough
    return mat, b

def load_image(path, non_color=False):
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return img

def fabric_material(name, color_path, normal_path, rough, sheen, normal_strength):
    mat, b = principled(name, (0.2, 0.4, 0.2, 1), rough=rough, sheen=sheen, sheen_rough=0.45)
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = load_image(color_path)
    tex.location = (-500, 250)
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    if normal_path:
        nimg = nt.nodes.new("ShaderNodeTexImage")
        nimg.image = load_image(normal_path, non_color=True)
        nimg.location = (-700, -150)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nm.location = (-350, -150)
        nt.links.new(nimg.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return mat

MAT_WHITE, _ = principled("Tile_WhiteBody", col(242, 239, 228), rough=0.22, coat=0.25, coat_rough=0.07)
MAT_FACE_SLOT, _ = principled("Tile_FaceSlot", col(247, 244, 235), rough=0.30, coat=0.06, coat_rough=0.08)
MAT_PURPLE, _ = principled("Tile_PurpleBack", col(146, 34, 112), rough=0.18, coat=0.34, coat_rough=0.06)
MAT_CHIP, _ = principled("Chip_Lavender", col(168, 118, 214), rough=0.30, coat=0.22, coat_rough=0.08)
MAT_PIP, _ = principled("Dice_Pip", col(26, 32, 50), rough=0.30, coat=0.2)
MAT_BACKDROP, _ = principled("Studio_Backdrop", col(9, 10, 14), rough=1.0)
MAT_FELT = fabric_material("Table_GreenFelt", f"{ROOT}/assets/tex/felt_color.png",
                           f"{ROOT}/assets/tex/felt_normal.png", rough=0.92, sheen=0.06, normal_strength=0.85)
MAT_BLUE = fabric_material("Table_BlueBorder", f"{ROOT}/assets/tex/blue_color.png",
                           f"{ROOT}/assets/tex/blue_normal.png", rough=0.68, sheen=0.08, normal_strength=0.5)

def face_material(key):
    name = f"Face_{key}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat, b = principled(name, col(247, 244, 235), rough=0.34, coat=0.0, coat_rough=0.08)
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = 0.22
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = load_image(f"{ROOT}/assets/faces/face_{key}.png")
    tex.interpolation = "Cubic"
    tex.location = (-350, 250)
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    return mat

# ----------------------------------------------------------------------------- mesh helpers
def beveled_box_mesh(name, sx, sy, sz, bevel, segs, z_center=0.0, profile=0.5):
    """Box with all edges bevelled. Dimensions/bevel in mm; z_center in mm. Mesh stored in metres."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx * MM
        v.co.y *= sy * MM
        v.co.z = v.co.z * sz * MM + z_center * MM
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel * MM, segments=segs, profile=profile,
                    affect="EDGES", clamp_overlap=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me

WN_MOD_COUNT = 0

def smooth_weighted(ob, weight=70):
    me = ob.data
    for p in me.polygons:
        p.use_smooth = True
    mod = ob.modifiers.new("WeightedNormals", "WEIGHTED_NORMAL")
    try:
        mod.weight = weight
        mod.mode = "FACE_AREA"
        mod.keep_sharp = False
    except Exception as e:
        print("WN prop:", e)
    set_active(ob)
    bpy.ops.object.modifier_apply(modifier=mod.name)

# ----------------------------------------------------------------------------- tile template
TILE_W, TILE_D, TILE_H = 23.0, 33.0, 15.0
BACK_H = 3.9
BODY_H = 11.3
BODY_Z0 = 3.7            # body spans 3.7 .. 15.0 ; back spans 0 .. 3.9 (0.2 overlap)
BEV_BACK = 1.45
BEV_BODY = 1.9

def build_tile_template():
    tmp = new_coll("_tmp", root)
    # body
    bme = beveled_box_mesh("TileBodyMesh", TILE_W, TILE_D, BODY_H, BEV_BODY, 4, z_center=BODY_Z0 + BODY_H / 2)
    body = bpy.data.objects.new("TileBodyTmp", bme)
    tmp.objects.link(body)
    bme.materials.append(MAT_WHITE)
    bme.materials.append(MAT_FACE_SLOT)
    zmax = max(v.co.z for v in bme.vertices)
    top_polys = [p for p in bme.polygons if all(bme.vertices[vi].co.z > zmax - 1e-7 for vi in p.vertices)]
    # choose the largest such polygon as the flat top
    top_polys.sort(key=lambda p: p.area, reverse=True)
    top = top_polys[0]
    top.material_index = 1
    # planar UV across the flat top
    uv = bme.uv_layers.new(name="UVMap")
    xs = [bme.vertices[vi].co.x for vi in top.vertices]
    ys = [bme.vertices[vi].co.y for vi in top.vertices]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for li in top.loop_indices:
        co = bme.vertices[bme.loops[li].vertex_index].co
        uv.data[li].uv = ((co.x - x0) / (x1 - x0), (co.y - y0) / (y1 - y0))
    smooth_weighted(body)

    # purple back
    kme = beveled_box_mesh("TileBackMesh", TILE_W, TILE_D, BACK_H, BEV_BACK, 3, z_center=BACK_H / 2)
    back = bpy.data.objects.new("TileBackTmp", kme)
    tmp.objects.link(back)
    kme.materials.append(MAT_PURPLE)
    smooth_weighted(back)

    set_active(body)
    back.select_set(True)
    bpy.ops.object.join()
    tpl = body
    tpl.name = "TileTemplate"
    tpl.data.name = "TileTemplateMesh"
    # material slot order: [white body, face, purple back]
    print("Template slots:", [m.name if m else None for m in tpl.data.materials])
    return tpl

tpl = build_tile_template()
TILE_MESH = tpl.data
TILE_MESH.use_fake_user = True

# sanity: slot indices
slot_names = [m.name for m in TILE_MESH.materials]
IDX_WHITE = slot_names.index("Tile_WhiteBody")
IDX_PURPLE = slot_names.index("Tile_PurpleBack")
IDX_FACE = slot_names.index("Tile_FaceSlot")
# verify the flat top face really uses the face slot
top_faces = [p for p in TILE_MESH.polygons if p.material_index == IDX_FACE]
assert len(top_faces) == 1, len(top_faces)
print("Slot indices:", IDX_WHITE, IDX_FACE, IDX_PURPLE)

Z0 = 1.2  # felt top above blue slab

TILE_RECORDS = []   # (name, face, x, y, yaw, down, zextra, coll)

def add_tile(name, face, x, y, yaw, down, coll, zextra=0.0):
    me = TILE_MESH.copy()
    me.name = f"{name}_mesh"
    me.materials[IDX_WHITE] = MAT_WHITE
    me.materials[IDX_PURPLE] = MAT_PURPLE
    me.materials[IDX_FACE] = face_material(face) if face else MAT_WHITE
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if down:
        # flipped 180 deg about X: local geometry hangs down to -TILE_H, so lift by the tile height
        ob.rotation_euler = (math.pi, 0.0, R(yaw))
        ob.location = (x * MM, y * MM, (Z0 + TILE_H + zextra) * MM)
    else:
        ob.rotation_euler = (0.0, 0.0, R(yaw))
        ob.location = (x * MM, y * MM, (Z0 + zextra) * MM)
    TILE_RECORDS.append(ob)
    return ob

# ----------------------------------------------------------------------------- face-up rows
UP_BACK = ["autumn", "mouse", "fei", "flower4", "green_dragon", "green_dragon", "green_dragon",
           "cat", "summer", "orchid2", "fei", "plum1", "winter"]
UP_FRONT = ["circles_2", "circles_2", "gongzai", "circles_5", "circles_5", "circles_5",
            "circles_6", "circles_6", "gongzai", "circles_9", "circles_9"]
YAW_BACK = [-1.2, -0.6, 0.6, 1.4, 0.2, -0.4, 0.6, 0.8, 1.0, 1.2, 1.0, 1.8, -2.2]
YAW_FRONT = [0.6, 0.2, -0.6, 0.0, 0.4, 0.9, 0.6, -0.2, 0.4, 1.4, 0.8]
PITCH = 23.7
ROW_BACK_Y = -195.0
ROW_BACK_X = -12.0
ROW_FRONT_Y = ROW_BACK_Y - 34.0
ROW_FRONT_X = -8.0
for i, face in enumerate(UP_BACK):
    x = ROW_BACK_X + (i - 6) * PITCH
    add_tile(f"Tile_Up_BackRow_{i+1:02d}_{face}", face, x, ROW_BACK_Y + rnd.uniform(-0.25, 0.25),
             YAW_BACK[i] + rnd.uniform(-0.25, 0.25), False, C_UP)
for i, face in enumerate(UP_FRONT):
    x = ROW_FRONT_X + (i - 5) * PITCH
    add_tile(f"Tile_Up_FrontRow_{i+1:02d}_{face}", face, x, ROW_FRONT_Y + rnd.uniform(-0.25, 0.25),
             YAW_FRONT[i] + rnd.uniform(-0.25, 0.25), False, C_UP)

# ----------------------------------------------------------------------------- face-down tiles
down_idx = 0

def add_down(label, x, y, yaw, zextra=0.0):
    global down_idx
    down_idx += 1
    return add_tile(f"Tile_Down_{down_idx:02d}_{label}", None, x, y, yaw, True, C_DOWN, zextra)

# Left long column (10 tiles, near -> far); leans slightly to the right going away
th = R(-6.4)
for k in range(10):
    x = -188.0 + k * 33.7 * math.sin(-th) + rnd.uniform(-0.4, 0.4)
    y = -35.0 + k * 33.7 * math.cos(th) + rnd.uniform(-0.5, 0.5)
    add_down("LeftLong", x, y, -6.4 + rnd.uniform(-1.2, 1.2))

# Left short column (5 tiles, near -> far)
th = R(-3.0)
for k in range(5):
    x = -124.0 + k * 33.7 * math.sin(-th) + rnd.uniform(-0.4, 0.4)
    y = -55.0 + k * 33.7 * math.cos(th) + rnd.uniform(-0.5, 0.5)
    add_down("LeftShort", x, y, -3.0 + rnd.uniform(-1.5, 1.5))

# Middle scatter (9 tiles)
SCATTER = [(-63, -9, -33), (-43, -40, -10), (-31, -82, -6), (-4, 19, 22), (6, -44, -12),
           (60, 19, 10), (56, -17, -6), (40, -76, 4), (90, -45, 10)]
for x, y, yaw in SCATTER:
    add_down("Scatter", x + rnd.uniform(-0.8, 0.8), y + rnd.uniform(-0.8, 0.8), yaw + rnd.uniform(-1, 1))

# Far cluster (4 tiles)
for x, y, yaw in [(33, 357, -18), (56.5, 350, -22), (39, 272, 8), (48, 204, 2)]:
    add_down("FarCluster", x + rnd.uniform(-0.6, 0.6), y + rnd.uniform(-0.6, 0.6), yaw + rnd.uniform(-1, 1))

# Right wall: 8 stacks (near -> far) + 1 corner stack, each 2 tiles high
WALL_DIR = 12.4  # degrees, leans slightly left going away
th = R(WALL_DIR)
for k in range(8):
    x = 180.0 - k * 33.6 * math.sin(th)
    y = 55.0 + k * 33.6 * math.cos(th)
    j = rnd.uniform(-0.35, 0.35)
    add_down("Wall", x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3), WALL_DIR + j, 0.0)
    add_down("Wall", x + rnd.uniform(-0.3, 0.3), y + rnd.uniform(-0.3, 0.3), WALL_DIR + j + rnd.uniform(-0.6, 0.6), 15.15)
# corner stack at far end, rotated the other way
cx, cy, cyaw = 180.0 - 8 * 33.6 * math.sin(th) - 14.5, 55.0 + 8 * 33.6 * math.cos(th) + 8.5, -26.0
add_down("WallCorner", cx, cy, cyaw, 0.0)
add_down("WallCorner", cx + 0.5, cy - 0.3, cyaw + 1.5, 15.15)

# Top-right hand row (11 in line + 1 side tile) + 2 frame-edge tiles = 14
F_DX, F_DY = -3.5, 32.5      # per-tile step; row is 339 mm long and leans slightly left going away
F_ANGLE = 6.14               # yaw = atan2(-F_DX, F_DY)
for k in range(11):
    x = 210.0 + k * F_DX + rnd.uniform(-0.4, 0.4)
    y = 120.0 + k * F_DY + rnd.uniform(-0.4, 0.4)
    add_down("RightHandRow", x, y, F_ANGLE + rnd.uniform(-1.2, 1.2))
# side tile sitting to the right of the row at about tile 5.4
kx, ky = 5.4, 5.4
bx = 210.0 + kx * F_DX
by = 120.0 + ky * F_DY
L = math.hypot(F_DX, F_DY)
add_down("RightHandSide", bx + 27.0 * (F_DY / L), by + 27.0 * (-F_DX / L), F_ANGLE - 9.0)
# frame-edge tiles (partly cut by the right edge of the photo-like camera)
add_down("RightEdge", 255.0, 432.0, 34.0)
add_down("RightEdge", 225.0, 40.0, -38.0)

print("Tile count:", len(TILE_RECORDS), "face-up:", len(UP_BACK) + len(UP_FRONT), "face-down:", down_idx)
assert len(TILE_RECORDS) == 84, len(TILE_RECORDS)

# ----------------------------------------------------------------------------- chips
def make_chip_mesh(name, radius=15.0, thick=4.6, bevel=1.25):
    bm = bmesh.new()
    r = radius * MM
    t = thick * MM
    try:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72, radius1=r, radius2=r, depth=t)
    except TypeError:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72, diameter1=r, diameter2=r, depth=t)
    rim = [e for e in bm.edges
           if abs(abs(e.verts[0].co.z) - t / 2) < 1e-7 and abs(abs(e.verts[1].co.z) - t / 2) < 1e-7]
    bmesh.ops.bevel(bm, geom=rim, offset=bevel * MM, segments=4, profile=0.5, affect="EDGES", clamp_overlap=True)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(MAT_CHIP)
    return me

CHIP_R, CHIP_T = 15.0, 4.6
CHIP_MESH = make_chip_mesh("ChipMesh", CHIP_R, CHIP_T, 1.3)
tmp_chip = bpy.data.objects.new("ChipTmp", CHIP_MESH)
C_CHIPS.objects.link(tmp_chip)
smooth_weighted(tmp_chip, 60)
C_CHIPS.objects.unlink(tmp_chip)
bpy.data.objects.remove(tmp_chip)

CHIPS = [("Chip_1", 16.0, -356.0, 10), ("Chip_2", -2.0, -383.0, 40),
         ("Chip_3", -20.0, -410.0, -15), ("Chip_4", 58.0, -384.0, 25)]
for name, x, y, yaw in CHIPS:
    ob = bpy.data.objects.new(name, CHIP_MESH)
    C_CHIPS.objects.link(ob)
    ob.location = (x * MM, y * MM, (Z0 + CHIP_T / 2) * MM)
    ob.rotation_euler = (0, 0, R(yaw))

# ----------------------------------------------------------------------------- dice
def make_dice_mesh(name, size=14.0, bev=2.3, pip_r=1.34, pip_h=0.34, spacing=3.1):
    s = size * MM
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = v.co * s
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bev * MM, segments=5, profile=0.55,
                    affect="EDGES", clamp_overlap=True)
    for f in bm.faces:
        f.material_index = 0
    D = spacing * MM
    layouts = {
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (-1, 1), (1, -1), (1, 1)],
        5: [(-1, -1), (-1, 1), (0, 0), (1, -1), (1, 1)],
        6: [(-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 0), (1, 1)],
    }
    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
    faces = [(Z, X, Y, 3), (-Z, X, -Y, 4), (-Y, X, Z, 5), (Y, X, Z, 2), (X, Y, Z, 6), (-X, Y, Z, 1)]
    for n, t1, t2, val in faces:
        n = n.normalized(); t1 = t1.normalized(); t2 = t2.normalized()
        basis = Matrix(((t1.x, t2.x, n.x, 0), (t1.y, t2.y, n.y, 0), (t1.z, t2.z, n.z, 0), (0, 0, 0, 1)))
        for u, v in layouts[val]:
            center = t1 * (u * D) + t2 * (v * D) + n * (s / 2 - 0.09 * MM + pip_h * MM / 2)
            M = Matrix.Translation(center) @ basis
            before = set(bm.faces)
            try:
                bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=20,
                                      radius1=pip_r * MM, radius2=pip_r * MM, depth=pip_h * MM, matrix=M)
            except TypeError:
                bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=20,
                                      diameter1=pip_r * MM, diameter2=pip_r * MM, depth=pip_h * MM, matrix=M)
            for f in bm.faces:
                if f not in before:
                    f.material_index = 1
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(MAT_WHITE)
    me.materials.append(MAT_PIP)
    return me

DICE_MESH = make_dice_mesh("DiceMesh")
tmp_die = bpy.data.objects.new("DiceTmp", DICE_MESH)
C_DICE.objects.link(tmp_die)
smooth_weighted(tmp_die, 70)
C_DICE.objects.unlink(tmp_die)
bpy.data.objects.remove(tmp_die)

DICE = [("Die_1", -161.5, 382.0, 13.0, (0.0, 0.0, 24.0)),
        ("Die_2", -147.0, 380.5, 13.0, (math.radians(90.0), 0.0, -18.0))]
for name, x, y, sz, rot in DICE:
    ob = bpy.data.objects.new(name, DICE_MESH)
    C_DICE.objects.link(ob)
    ob.location = (x * MM, y * MM, (Z0 + sz / 2 + 0.15) * MM)
    ob.rotation_euler = rot

# ----------------------------------------------------------------------------- table
def triplanar_uv(me, scale_mm, only_top_z=False):
    uv = me.uv_layers.active or me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        n = p.normal
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            x, y, z = co.x / MM, co.y / MM, co.z / MM
            if abs(n.z) >= max(abs(n.x), abs(n.y)) or only_top_z:
                uv.data[li].uv = (x / scale_mm, y / scale_mm)
            elif abs(n.x) >= abs(n.y):
                uv.data[li].uv = (y / scale_mm, z / scale_mm)
            else:
                uv.data[li].uv = (x / scale_mm, z / scale_mm)

MAT_MAP = {"blue": MAT_BLUE, "felt": MAT_FELT}
TABLE_MS = 0.0  # mesh top is at z=0

# blue padded base 1120 x 1120 x 36, top at z=0, centred at y=+20
blue_me = beveled_box_mesh("Table_BlueBase_mesh", 1120, 1120, 36, 26, 5, z_center=-18.0)
blue_me.materials.append(MAT_BLUE)
triplanar_uv(blue_me, 150.0)
blue = bpy.data.objects.new("Table_BlueBorder", blue_me)
C_TABLE.objects.link(blue)
blue.location = (0.0, 30.0 * MM, 0.0)

# green felt inset 960 x 960 x 4.5, top at z=+1.2, centred at y=+30
felt_me = beveled_box_mesh("Table_Felt_mesh", 960, 960, 4.5, 4.0, 3, z_center=-2.25 + 1.2)
felt_me.materials.append(MAT_FELT)
uvl = felt_me.uv_layers.new(name="UVMap")
fm = felt_me
for p in fm.polygons:
    for li in p.loop_indices:
        vi = fm.loops[li].vertex_index
        x = fm.vertices[vi].co.x / MM
        y = fm.vertices[vi].co.y / MM
        uvl.data[li].uv = (x / 230.0, y / 230.0)
felt = bpy.data.objects.new("Table_GreenFelt", felt_me)
C_TABLE.objects.link(felt)
felt.location = (0.0, 40.0 * MM, 0.0)

# shadow-catching dark backdrop
bd_me = bpy.data.meshes.new("BackdropMesh")
S = 4.0
bd_me.from_pydata([(-S, -S, 0), (S, -S, 0), (S, S, 0), (-S, S, 0)], [], [(0, 1, 2, 3)])
bd_me.materials.append(MAT_BACKDROP)
bd = bpy.data.objects.new("Studio_Backdrop", bd_me)
C_STUDIO.objects.link(bd)
bd.location = (0, 0, -36.0 * MM)

# ----------------------------------------------------------------------------- world, lights, cameras
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.018, 0.020, 0.026, 1.0)
bg.inputs[1].default_value = 0.18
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
    d = Vector(target_mm) * MM - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob

add_area("Light_Key", (-330, -230, 980), (0, 0, 0), 1300, 46.0, (1.0, 0.965, 0.91), size2_mm=950)
add_area("Light_FrontFill", (40, -900, 520), (0, -160, 0), 1100, 8.0, (0.93, 0.96, 1.0), size2_mm=620)
add_area("Light_RightFill", (720, -180, 760), (0, -20, 0), 950, 10.0, (0.95, 0.97, 1.0))
add_area("Light_BackFill", (120, 700, 820), (0, 120, 0), 900, 14.0, (1.0, 0.98, 0.95))

CAMERAS = {}
def add_camera(name, loc_mm, target_mm, lens, res, ortho_scale=None, straight_down=False):
    cd = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, cd)
    C_STUDIO.objects.link(ob)
    ob.location = Vector(loc_mm) * MM
    if straight_down:
        ob.rotation_euler = (0, 0, 0)
    else:
        d = Vector(target_mm) * MM - ob.location
        ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 24.0
    cd.lens = lens
    cd.clip_start = 0.02
    cd.clip_end = 60.0
    if ortho_scale:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    CAMERAS[name] = ob
    return ob

add_camera("Cam_Photo", (4, -1490, 630), (2, -75, 0), 70.2, (1200, 1600))
add_camera("Cam_ThreeQuarter", (760, -1130, 880), (5, 40, 0), 46.0, (1600, 1200))
add_camera("Cam_TopDown", (0, 30, 1900), (0, 30.01, 0), 50.0, (1400, 1400), ortho_scale=1.22, straight_down=True)
add_camera("Cam_Closeup", (-105, -640, 330), (-15, -260, 0), 34.0, (1600, 1100))
add_camera("Cam_Chips", (70, -735, 235), (0, -322, 4), 39.0, (1500, 1000))
scene.camera = CAMERAS["Cam_Photo"]

# ----------------------------------------------------------------------------- remove template helper collection
for o in list(bpy.data.objects):
    if o.name == "TileTemplate":
        bpy.data.objects.remove(o, do_unlink=True)
bpy.data.collections.remove(bpy.data.collections["_tmp"])

# ----------------------------------------------------------------------------- save + export
bpy.context.view_layer.update()
try:
    bpy.ops.file.pack_all()
except Exception as e:
    print("pack failed:", repr(e))
blend_path = f"{ROOT}/scene.blend"
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)

# select exportable objects
for o in list(bpy.context.selected_objects):
    o.select_set(False)
export_objs = [o for o in bpy.data.objects if o.type == "MESH" and o.name != "Studio_Backdrop"]
for o in export_objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = export_objs[0]

glb_path = f"{ROOT}/model.glb"
try:
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB", use_selection=True,
                              export_apply=True, export_yup=True, export_animations=False)
    print("Exported", glb_path, os.path.getsize(glb_path) if os.path.exists(glb_path) else "missing")
except Exception as e:
    print("GLB export failed:", repr(e))

os.makedirs(f"{ROOT}/exports", exist_ok=True)
usdz_path = f"{ROOT}/exports/malaysian-mahjong.usdz"
try:
    try:
        bpy.ops.wm.usd_export(filepath=usdz_path, selected_objects_only=True, export_animation=False,
                              export_materials=True, export_textures=True, overwrite_textures=True,
                              generate_preview_surface=True, export_lights=False, export_cameras=False)
    except TypeError:
        bpy.ops.wm.usd_export(filepath=usdz_path, selected_objects_only=True)
    print("Exported", usdz_path, os.path.getsize(usdz_path) if os.path.exists(usdz_path) else "missing")
except Exception as e:
    print("USDZ export failed:", repr(e))

print("BUILD DONE")
