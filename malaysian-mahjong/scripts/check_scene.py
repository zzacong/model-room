"""Read-only audit of Malaysian Mahjong: collections, tile layout, geometry,
materials, textures, table, chips and dice.

Run: Blender -b scene.blend --python scripts/check_scene.py
"""
import math
import os
from collections import Counter

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MM = 0.001
failures = []


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if not condition:
        failures.append(label)


def world_bounds(objs):
    pts = [obj.matrix_world @ Vector(c) for obj in objs for c in obj.bound_box]
    xs, ys, zs = zip(*pts)
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


# ----------------------------------------------------------------------------- expected layout
UP_BACK = ["autumn", "mouse", "fei", "flower4", "green_dragon", "green_dragon", "green_dragon",
           "cat", "summer", "orchid2", "fei", "plum1", "winter"]
UP_FRONT = ["circles_2", "circles_2", "gongzai", "circles_5", "circles_5", "circles_5",
            "circles_6", "circles_6", "gongzai", "circles_9", "circles_9"]
LEFT_LONG = ["circles_8", "circles_6", "circles_7", "ink_a", "ink_b",
             "ink_c", "ink_d", "circles_3", "circles_3", "circles_3"]
LEFT_SHORT = ["circles_9", "circles_8", "circles_7", "spring", "summer"]
SCATTER = ["north_wind", "circles_4", "circles_4", "red_dragon", "green_dragon",
           "red_dragon", "west_wind", "circles_4", "circles_8"]
FAR = ["east_wind", "south_wind", "circles_3", "fei"]
HAND_ROW = ["plum1", "circles_1", "circles_1", "circles_1",
            "characters_4", "characters_5", "characters_6", "characters_7"]
FACE_ORDER = ["autumn", "mouse", "fei", "flower4", "green_dragon", "cat",
              "summer", "orchid2", "plum1", "winter", "circles_2", "gongzai",
              "circles_5", "circles_6", "circles_9", "circles_1", "circles_3", "circles_4",
              "circles_7", "circles_8", "east_wind", "south_wind", "west_wind", "north_wind",
              "red_dragon", "white_dragon", "spring", "characters_4", "characters_5",
              "characters_6", "characters_7", "ink_a", "ink_b", "ink_c", "ink_d"]
FACE_CELL = {name: (i % 6, i // 6) for i, name in enumerate(FACE_ORDER)}
CHIPS = [("Chip_1", -12.0, -385.0), ("Chip_2", -28.0, -410.0), ("Chip_3", -45.0, -436.0), ("Chip_4", 26.0, -408.0)]
DICE = [("Die_1", -228.0, 374.0), ("Die_2", -213.5, 376.0)]
MAT_W, MAT_D, MAT_R = 824.0, 1056.0, 72.0
BORDER = 56.0
FELT_W, FELT_D = MAT_W - 2 * BORDER, MAT_D - 2 * BORDER
RAIL_TOP, SLAB_BOTTOM = 2.4, -30.0
TILE_H, TILE_W, TILE_D = 15.0, 23.0, 33.0
PURPLE_H = 3.8
CHIP_R, CHIP_T = 15.0, 4.6
DIE_SIZE = 14.0
ATLAS, GRID, CELL = 2304, 6, 384
ART_W = 270
PAD = (CELL - ART_W) // 2
PITCH = 23.7
COL_PITCH = 23.9


def parse(name):
    """Tile_Up_<Group>_<idx>_<face> or Tile_Down_<Group>_<idx> -> (kind, group, idx, face)."""
    import re
    m = re.match(r"^Tile_(Up|Down)_([A-Za-z]+)_(\d{2})(?:_(.+))?$", name)
    if not m:
        raise ValueError(name)
    kind, group, idx, face = m.group(1), m.group(2), int(m.group(3)), m.group(4)
    return kind, group, idx, face


# ----------------------------------------------------------------------------- collections
mahjong = bpy.data.collections.get("Mahjong")
studio = bpy.data.collections.get("Studio")
check("Mahjong collection", mahjong is not None, "Mahjong root present")
check("Studio collection", studio is not None, "Studio is separate from Mahjong")
children = {c.name: c for c in mahjong.children} if mahjong else {}
check("Mahjong sub-collections", set(children) == {"Table", "Tiles_FaceUp", "Tiles_FaceDown", "Chips", "Dice"},
      ", ".join(sorted(children)))

up = [o for o in children.get("Tiles_FaceUp", []).objects if o.type == "MESH"]
down = [o for o in children.get("Tiles_FaceDown", []).objects if o.type == "MESH"]
chips = [o for o in children.get("Chips", []).objects if o.type == "MESH"]
dice = [o for o in children.get("Dice", []).objects if o.type == "MESH"]
table = [o for o in children.get("Table", []).objects if o.type == "MESH"]
exported = [o for o in mahjong.all_objects if o.type == "MESH"] if mahjong else []

check("Object counts", (len(up), len(down), len(chips), len(dice), len(table)) == (62, 18, 4, 2, 2) and len(exported) == 88,
      f"face-up {len(up)}, face-down {len(down)}, chips {len(chips)}, dice {len(dice)}, table {len(table)}, total {len(exported)}")
check("Tile total is 80", len(up) + len(down) == 80, f"{len(up)} face-up + {len(down)} face-down")
studio_names = {o.name for o in studio.all_objects} if studio else set()
check("No studio objects in Mahjong", not any(o.name in studio_names for o in exported) and
      not any(o.name.startswith(("Light_", "Cam_", "Studio_")) for o in exported), "lights, cameras, backdrop stay in Studio")

used_data = {o.data.name for o in exported}
tile_meshes = {o.data.name for o in up + down}
check("Instanced meshes", len(used_data) == 40 and len(tile_meshes) == 36,
      f"40 mesh datablocks in Mahjong (36 tile variants + chip + dice + 2 table); found {len(used_data)} / {len(tile_meshes)}")
check("Tile meshes shared", len({o.data.name for o in down}) == 1 and len({o.data.name for o in up}) == 35,
      "18 face-down tiles share one mesh; 35 face-up designs share one mesh each")

# ----------------------------------------------------------------------------- tile geometry
bad_dims = []
for me_name in sorted(tile_meshes):
    me = bpy.data.meshes[me_name]
    xs = [v.co.x / MM for v in me.vertices]
    ys = [v.co.y / MM for v in me.vertices]
    zs = [v.co.z / MM for v in me.vertices]
    size = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    if (abs(size[0] - TILE_W) > 0.05 or abs(size[1] - TILE_D) > 0.05 or abs(size[2] - TILE_H) > 0.05
            or abs(min(zs)) > 1e-6):
        bad_dims.append((me_name, size))
check("Tile size 23 x 33 x 15 mm", not bad_dims, "36 variants measured" if not bad_dims else str(bad_dims))

tri_counts = {}
for me_name in sorted(tile_meshes):
    me = bpy.data.meshes[me_name]
    me.calc_loop_triangles()
    tri_counts[me_name] = len(me.loop_triangles)
check("Low-poly tile mesh", set(tri_counts.values()) == {140},
      f"every tile variant is 140 triangles ({min(tri_counts.values())}-{max(tri_counts.values())})")
check("12-sided rounded outline", all(len(p.vertices) in (4, 12) for p in bpy.data.meshes["TileMesh_Down"].polygons),
      "caps are 12-gons, bands are quads")

down_me = bpy.data.meshes["TileMesh_Down"]
slots = [m.name for m in down_me.materials]
check("Face-down mesh slots", slots == ["Tile_Ivory", "Tile_PurpleBack"], str(slots))
purple_z = [down_me.vertices[vi].co.z / MM for p in down_me.polygons if down_me.materials[p.material_index].name == "Tile_PurpleBack" for vi in p.vertices]
ivory_z = [down_me.vertices[vi].co.z / MM for p in down_me.polygons if down_me.materials[p.material_index].name == "Tile_Ivory" for vi in p.vertices]
check("Purple back is the bottom layer", abs(max(purple_z) - PURPLE_H) < 1e-3 and abs(min(ivory_z) - PURPLE_H) < 1e-3,
      f"purple spans z 0..{max(purple_z):.2f} mm, ivory {min(ivory_z):.2f}..15.0 mm")

# face-up meshes: top cap is a single Tile_FaceAtlas ngon mapped into the right atlas cell
uv_errors = []
for face in FACE_ORDER:
    me = bpy.data.meshes[f"TileMesh_{face}"]
    names = [m.name for m in me.materials]
    if names != ["Tile_Ivory", "Tile_PurpleBack", "Tile_FaceAtlas"]:
        uv_errors.append((face, "slots", names))
        continue
    face_polys = [p for p in me.polygons if names[p.material_index] == "Tile_FaceAtlas"]
    if len(face_polys) != 1 or len(face_polys[0].vertices) != 12:
        uv_errors.append((face, "top polys", len(face_polys)))
        continue
    poly = face_polys[0]
    if abs(poly.normal.z - 1.0) > 1e-4 or any(me.vertices[vi].co.z / MM < 14.999 for vi in poly.vertices):
        uv_errors.append((face, "top normal/z"))
    uv = me.uv_layers.active.data
    col, row = FACE_CELL[face]
    u0, u1 = (col * CELL + PAD) / ATLAS, (col * CELL + PAD + ART_W) / ATLAS
    v0, v1 = 1.0 - (row + 1) / GRID, 1.0 - row / GRID
    for li in poly.loop_indices:
        u, v = uv[li].uv
        if not (u0 - 1e-5 <= u <= u1 + 1e-5 and v0 - 1e-5 <= v <= v1 + 1e-5):
            uv_errors.append((face, "uv outside cell", round(u, 4), round(v, 4)))
    us = [uv[li].uv.x for li in poly.loop_indices]
    vs = [uv[li].uv.y for li in poly.loop_indices]
    if abs((max(us) - min(us)) - (u1 - u0)) > 1e-5 or abs((max(vs) - min(vs)) - (v1 - v0)) > 1e-5:
        uv_errors.append((face, "uv not filling artwork rect"))
check("35 face-up variants map to their atlas cell", not uv_errors,
      "all UVs inside the 270 x 384 artwork rect of their cell" if not uv_errors else str(uv_errors[:3]))

# ----------------------------------------------------------------------------- groups & faces
BY_GROUP = {}
for o in up + down:
    kind, group, idx, face = parse(o.name)
    BY_GROUP.setdefault((kind, group), []).append((idx, face, o))
for v in BY_GROUP.values():
    v.sort(key=lambda t: t[0])


def faces(kind, group):
    return [f for _, f, _ in BY_GROUP.get((kind, group), [])]


check("Back row order (13)", faces("Up", "BackRow") == UP_BACK, " ".join(faces("Up", "BackRow")))
check("Front row order (11)", faces("Up", "FrontRow") == UP_FRONT, " ".join(faces("Up", "FrontRow")))
check("Left long column order (10)", faces("Up", "LeftLong") == LEFT_LONG, " ".join(faces("Up", "LeftLong")))
check("Left short column order (5)", faces("Up", "LeftShort") == LEFT_SHORT, " ".join(faces("Up", "LeftShort")))
check("Centre scatter faces (9)", faces("Up", "Scatter") == SCATTER, " ".join(faces("Up", "Scatter")))
check("Far cluster faces (4)", faces("Up", "FarCluster") == FAR, " ".join(faces("Up", "FarCluster")))
check("Hand row order (8)", faces("Up", "HandRow") == HAND_ROW, " ".join(faces("Up", "HandRow")))
check("Cropped/guessed tiles", faces("Up", "HandSide") == ["gongzai"] and faces("Up", "RightEdge") == ["white_dragon"],
      "hand side gongzai, right-edge face-up white_dragon")
check("Face-down groups", len(BY_GROUP.get(("Down", "Wall"), [])) == 14 and len(BY_GROUP.get(("Down", "WallCorner"), [])) == 2
      and len(BY_GROUP.get(("Down", "RightStack"), [])) == 2, "wall 14 + corner 2 + right stack 2")

# ----------------------------------------------------------------------------- rows
back = [o for _, _, o in BY_GROUP[("Up", "BackRow")]]
front = [o for _, _, o in BY_GROUP[("Up", "FrontRow")]]
back_x = sorted(o.location.x / MM for o in back)
front_x = sorted(o.location.x / MM for o in front)
check("Row pitch", all(abs((back_x[i + 1] - back_x[i]) - PITCH) < 0.05 for i in range(12))
      and all(abs((front_x[i + 1] - front_x[i]) - PITCH) < 0.05 for i in range(10)), "23.7 mm centre-to-centre")
back_y = sum(o.location.y / MM for o in back) / 13
front_y = sum(o.location.y / MM for o in front) / 11
check("Two parallel face-up rows", max(abs(o.location.y / MM - back_y) for o in back) < 0.4
      and max(abs(o.location.y / MM - front_y) for o in front) < 0.4 and 36.0 < back_y - front_y < 40.0,
      f"back row y = {back_y:.1f} mm, front row y = {front_y:.1f} mm, 38 mm apart")
check("Rows share a centre line", abs((back_x[0] + back_x[-1]) / 2 - (front_x[0] + front_x[-1]) / 2) < 0.05,
      f"back centre {(back_x[0] + back_x[-1]) / 2:.2f} mm, front centre {(front_x[0] + front_x[-1]) / 2:.2f} mm")

# ----------------------------------------------------------------------------- orientations
def yaw_deg(o):
    return math.degrees(o.rotation_euler.z) % 360.0


bad_rot = []
for o in up:
    rx, ry, rz = o.rotation_euler
    if abs(rx) > 1e-6 or abs(ry) > 1e-6:
        bad_rot.append(o.name)
for o in down:
    rx, ry, rz = o.rotation_euler
    if abs(rx - math.pi) > 1e-6 or abs(ry) > 1e-6:
        bad_rot.append(o.name)
check("Face-up tiles upright, face-down tiles flipped", not bad_rot, f"{len(up)} upright, {len(down)} rotated 180 deg about X")

group_yaw = {}
for o in up:
    _, group, _, _ = parse(o.name)
    group_yaw.setdefault(group, []).append(yaw_deg(o))
check("Left long column turned 90 deg clockwise", all(abs(y - 270.0) < 3.0 for y in group_yaw["LeftLong"]),
      f"yaw {min(group_yaw['LeftLong']):.1f}..{max(group_yaw['LeftLong']):.1f} deg")
short = BY_GROUP[("Up", "LeftShort")]
short_yaws = {face: yaw_deg(o) for _, face, o in short}
check("Left short column turned 90 deg counter-clockwise", all(abs(yaw_deg(o) - 90.0) < 3.0 for _, f, o in short if f != "spring"),
      ", ".join(f"{f} {yaw_deg(o):.0f}" for _, f, o in short))
check("Spring tile turned the opposite way", abs(short_yaws["spring"] - 270.0) < 3.0, f"spring yaw {short_yaws['spring']:.1f} deg")
scatter_exp = {"north_wind": 48.0, "circles_4": None, "red_dragon": None, "green_dragon": -65.0,
               "west_wind": 180.0, "circles_8": -4.0}
sc_yaws = [(f, yaw_deg(o)) for _, f, o in BY_GROUP[("Up", "Scatter")]]
sc_map = {}
for f, y in sc_yaws:
    sc_map.setdefault(f, []).append(y)
check("Scatter faces point as in the photo",
      abs(sc_map["north_wind"][0] - 48) < 2.5 and abs(sc_map["west_wind"][0] - 180) < 2.5
      and abs(sc_map["green_dragon"][0] - 295.0) < 2.5 and any(abs(y - 270.0) < 2.5 for y in sc_map["red_dragon"])
      and any(abs(y - 42.0) < 2.5 for y in sc_map["red_dragon"])
      and any(abs(y - 278.0) < 3.0 for y in sc_map["circles_4"]),
      "north +48, west 180, green -65, red +42 / -90, turned circles_4 -82")
far_yaws = {f: yaw_deg(o) for _, f, o in BY_GROUP[("Up", "FarCluster")]}
def angdiff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


check("Far cluster directions", angdiff(far_yaws["fei"], 82.0) < 3.0 and angdiff(far_yaws["east_wind"], -10.0) < 3.0
      and angdiff(far_yaws["south_wind"], -8.0) < 3.0, f"fei {far_yaws['fei']:.0f}, east {far_yaws['east_wind']:.0f}, south {far_yaws['south_wind']:.0f}")
hand_yaws = group_yaw["HandRow"]
check("Hand row aligned with its row", all(abs(y - 106.4) < 3.5 for y in hand_yaws),
      f"yaw {min(hand_yaws):.1f}..{max(hand_yaws):.1f} deg (top toward the left, slightly down)")

# ----------------------------------------------------------------------------- positions & stacking
outside = []
felt_hx, felt_hy = FELT_W / 2, FELT_D / 2
radius = 0.5 * math.hypot(TILE_W, TILE_D)
for o in up + down:
    x, y = o.location.x / MM, o.location.y / MM
    if abs(x) + radius > felt_hx + 25.0 or abs(y) + radius > felt_hy + 25.0:
        outside.append((o.name, round(x, 1), round(y, 1)))
check("All tiles sit on the felt", not outside, f"felt +/-{felt_hx:.0f} x +/-{felt_hy:.0f} mm" if not outside else str(outside[:3]))

bad_rest = []
for o in up:
    if abs(o.location.z / MM) > 0.02:
        bad_rest.append((o.name, o.location.z / MM))
for o in down:
    z = o.location.z / MM
    if min(abs(z - TILE_H), abs(z - (2 * TILE_H + 0.15))) > 0.02:
        bad_rest.append((o.name, z))
check("Tiles rest on the felt", not bad_rest, "face-up z = 0; face-down z = 15.0 mm; stacked upper tiles at 30.15 mm")
stacked = [o for o in down if o.location.z / MM > 20.0]
check("Stacked wall tiles", len(stacked) == 9, f"{len(stacked)} upper tiles: 7 wall columns + corner + right stack")

purple_up = 0
for o in down:
    me = o.data
    rot = o.matrix_world.to_3x3()
    for p in me.polygons:
        if me.materials[p.material_index].name == "Tile_PurpleBack" and (rot @ p.normal).z > 0.99:
            purple_up += 1
            break
check("Every face-down tile has an upward purple face", purple_up == len(down), f"{purple_up}/{len(down)}")

# wall straightness: 7 columns two high along a line, corner turned 90 deg
wall = BY_GROUP[("Down", "Wall")]
walls_by_idx = {i: o for i, _, o in wall}
wall_ok = True
for k in range(7):
    lo = walls_by_idx[k * 2 + 1].location / MM
    hi = walls_by_idx[k * 2 + 2].location / MM
    if abs(lo.x - hi.x) > 0.7 or abs(lo.y - hi.y) > 0.7:
        wall_ok = False
centres = [((walls_by_idx[k * 2 + 1].location.x + walls_by_idx[k * 2 + 2].location.x) / 2 / MM,
            (walls_by_idx[k * 2 + 1].location.y + walls_by_idx[k * 2 + 2].location.y) / 2 / MM) for k in range(7)]
steps = [math.dist(centres[k], centres[k + 1]) for k in range(6)]
check("Wall: 7 two-high columns in a line", wall_ok and all(abs(s - COL_PITCH) < 0.8 for s in steps),
      f"column pitch {min(steps):.1f}..{max(steps):.1f} mm")
wall_yaws = [yaw_deg(o) for _, _, o in wall]
check("Wall tiles turned 90 deg to the run", all(abs(y - (90.0 + 15.5)) < 3.0 for y in wall_yaws),
      f"yaw {min(wall_yaws):.1f}..{max(wall_yaws):.1f} deg")
corner = BY_GROUP[("Down", "WallCorner")]
corner_yaws = [yaw_deg(o) for _, _, o in corner]
check("Corner column turned across the wall", all(abs(y - 15.5) < 3.0 for y in corner_yaws),
      f"yaw {min(corner_yaws):.1f}..{max(corner_yaws):.1f} deg")

# ----------------------------------------------------------------------------- chips, dice, table
chip_me = bpy.data.meshes["ChipMesh"]
zs = [v.co.z / MM for v in chip_me.vertices]
rs = [math.hypot(v.co.x, v.co.y) / MM for v in chip_me.vertices]
chip_me.calc_loop_triangles()
check("Chip mesh", abs(max(zs) - CHIP_T) < 1e-4 and abs(min(zs)) < 1e-6 and abs(max(rs) - CHIP_R) < 1e-3 and len(chip_me.loop_triangles) == 156,
      f"O{2 * max(rs):.1f} x {max(zs):.1f} mm, 20 sides, {len(chip_me.loop_triangles)} triangles")
chip_ok = all(
    (o.name, round(o.location.x / MM, 1), round(o.location.y / MM, 1)) == exp and abs(o.location.z) < 1e-6
    for o, exp in zip(sorted(chips, key=lambda o: o.name), sorted(CHIPS, key=lambda t: t[0])))
check("Four chips placed as in the photo", chip_ok, "cluster of three + one to the right, in front of the rows")

dice_me = bpy.data.meshes["DiceMesh"]
dice_me.calc_loop_triangles()
dx = [v.co.x / MM for v in dice_me.vertices]
check("Dice mesh", DIE_SIZE <= (max(dx) - min(dx)) <= DIE_SIZE + 0.6 and len(dice_me.loop_triangles) < 700
      and {"Tile_Ivory", "Dice_Pip"} <= {m.name for m in dice_me.materials},
      f"{DIE_SIZE} mm rounded cube with 21 raised pips, {len(dice_me.loop_triangles)} triangles")
dice_ok = all((o.name, round(o.location.x / MM, 1), round(o.location.y / MM, 1)) == exp
              for o, exp in zip(sorted(dice, key=lambda o: o.name), sorted(DICE, key=lambda t: t[0])))
check("Two dice near the far-left corner", len(dice) == 2 and dice_ok, "at the far-left edge of the mat")

bounds = world_bounds(table)
size_mm = [(bounds[1] - bounds[0]) / MM, (bounds[3] - bounds[2]) / MM]
check("Mat footprint 824 x 1056 mm", all(abs(a - b) < 0.15 for a, b in zip(size_mm, (MAT_W, MAT_D))) and abs(bounds[4] / MM - SLAB_BOTTOM) < 0.01,
      f"{size_mm[0]:.1f} x {size_mm[1]:.1f} mm, slab bottom z = {bounds[4] / MM:.1f} mm")
felt = bpy.data.objects["Table_GreenFelt"]
felt_top = max((felt.matrix_world @ v.co).z / MM for v in felt.data.vertices)
blue = bpy.data.objects["Table_BlueBorder"]
blue_top = max((blue.matrix_world @ v.co).z / MM for v in blue.data.vertices)
check("Recessed felt inside padded rail", abs(felt_top) < 1e-6 and abs(blue_top - RAIL_TOP) < 1e-3 and blue_top - felt_top > 2.0,
      f"felt top z = {felt_top:.2f} mm, blue rail top z = {blue_top:.2f} mm (lip {blue_top - felt_top:.1f} mm)")
felt_x = max(v.co.x / MM for v in felt.data.vertices)
felt_y = max(v.co.y / MM for v in felt.data.vertices)
check("Felt inset", abs(2 * (felt_x - felt_y) - (FELT_W - FELT_D)) < 0.01 and felt_x < MAT_W / 2 - BORDER + 1.0,
      f"felt {2 * felt_x:.1f} x {2 * felt_y:.1f} mm, border {MAT_W / 2 - felt_x:.1f} mm")
for ob in table:
    ob.data.calc_loop_triangles()
table_tris = sum(len(o.data.loop_triangles) for o in table)
check("Low-poly table", table_tris < 700, f"{table_tris} triangles for blue rail + felt")

# ----------------------------------------------------------------------------- materials, textures, studio
mats = {m.name for o in exported for m in o.data.materials}
check("Material set", mats == {"Tile_Ivory", "Tile_PurpleBack", "Tile_FaceAtlas", "Chip_Lavender", "Dice_Pip", "Table_GreenFelt", "Table_BlueBorder"}, ", ".join(sorted(mats)))
images = {img.name: img for img in bpy.data.images if img.name != "Render Result"}
expected_imgs = {"faces_atlas.png", "felt_color.jpg", "felt_normal.jpg", "blue_color.jpg", "blue_normal.jpg"}
check("Five packed textures", set(images) == expected_imgs and all(img.packed_file for img in images.values()),
      ", ".join(f"{n} {img.size[0]}px" for n, img in sorted(images.items())))
atlas_img = images.get("faces_atlas.png")
check("Face atlas 2304 px, 6 x 6 cells", atlas_img is not None and tuple(atlas_img.size) == (ATLAS, ATLAS),
      "35 designs + blank ivory cell")
normals = [n for n in images if n.endswith("_normal.jpg")]
check("Normal maps are non-colour", all(images[n].colorspace_settings.name == "Non-Color" for n in normals), ", ".join(sorted(normals)))
lights = [o for o in studio.all_objects if o.type == "LIGHT"]
cams = [o for o in studio.all_objects if o.type == "CAMERA"]
check("Studio rig", len(lights) == 3 and len(cams) == 5,
      f"{len(lights)} area lights, {len(cams)} cameras: {', '.join(sorted(c.name for c in cams))}")
check("Scene camera is Cam_Hero", bpy.context.scene.camera and bpy.context.scene.camera.name == "Cam_Hero", str(bpy.context.scene.camera.name))

# ----------------------------------------------------------------------------- GLB on disk
glb_path = os.path.join(ROOT, "model.glb")
if os.path.exists(glb_path):
    import json
    import struct
    with open(glb_path, "rb") as fh:
        blob = fh.read()
    jlen, = struct.unpack_from("<I", blob, 12)
    doc = json.loads(blob[20:20 + jlen])
    gb_nodes = doc["nodes"]
    counts = Counter(n.get("name", "").split("_")[0] for n in gb_nodes if n.get("name", "").startswith(("Tile", "Chip", "Die", "Table")))
    imgs = doc.get("images", [])
    check("GLB nodes and meshes", len(gb_nodes) == 88 and len(doc["meshes"]) == 40 and len(doc["materials"]) == 7 and len(imgs) == 5,
          f"{len(gb_nodes)} nodes, {len(doc['meshes'])} meshes, {len(doc['materials'])} materials, {len(imgs)} images, {len(blob) / 1024:.0f} KB")
    check("GLB has 80 tiles, 4 chips, 2 dice", counts["Tile"] == 80 and counts["Chip"] == 4 and counts["Die"] == 2 and counts["Table"] == 2, str(dict(counts)))
    check("GLB has no lights/cameras/animation", not doc.get("cameras") and not doc.get("animations") and not any("Light" in n.get("name", "") for n in gb_nodes), "studio excluded")
    check("GLB under 1 MB", len(blob) < 1_000_000, f"{len(blob):,} bytes")
else:
    check("model.glb exists", False, "run scripts/export_glb.py first")

print()
if failures:
    print(f"FAILED {len(failures)} checks:", failures)
    raise SystemExit(1)
print("ALL CHECKS PASSED")
