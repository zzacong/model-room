"""Build the Margin Notes walnut bookshelf scene in Blender.

Run:  Blender --background --factory-startup --python scripts/build_bookshelf.py

Everything is modelled in metres at real scale: a 1.20 x 0.30 x 1.80 m walnut
case with a recessed plinth, a solid oak back panel, four evenly spaced shelf
boards, 73 cloth-, leather- and paper-bound books (upright, leaning and one
three-book stack) and a terracotta pot of echeveria on the top shelf. The
exportable meshes live in the `BookshelfSetup` collection; the cyclorama,
lights and cameras live in `Studio` and are never exported.
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")
R = math.radians

# ----------------------------------------------------------------------------- dimensions (m)
WIDTH = 1.200
HEIGHT = 1.800
DEPTH = 0.300
HALF_W = WIDTH * 0.5
HALF_D = DEPTH * 0.5

TOP_T = 0.026  # top cap thickness
PANEL_T = 0.024  # side panel thickness
BOTTOM_T = 0.024
SHELF_T = 0.022
BACK_T = 0.012
PLINTH_H = 0.060
PLINTH_INSET = 0.020

SIDE_INNER_X = HALF_W - PANEL_T  # 0.576
CARGO_TOP_Z = HEIGHT - TOP_T  # 1.774
CARGO_BOTTOM_Z = PLINTH_H + BOTTOM_T  # 0.084
BACK_FRONT_Y = HALF_D - BACK_T  # 0.138
SHELF_FRONT_Y = -0.138
SHELF_BACK_Y = BACK_FRONT_Y

N_SHELVES = 4
CLEAR_H = (CARGO_TOP_Z - CARGO_BOTTOM_Z - N_SHELVES * SHELF_T) / (N_SHELVES + 1)
SHELF_PITCH = CLEAR_H + SHELF_T
SHELF_BOTTOMS = [CARGO_BOTTOM_Z + CLEAR_H + k * SHELF_PITCH for k in range(N_SHELVES)]
SHELF_TOPS = [z + SHELF_T for z in SHELF_BOTTOMS]
# The five usable surfaces, bottom bay first; the last is the top shelf.
SHELF_SURFACES = [CARGO_BOTTOM_Z] + SHELF_TOPS
CEILINGS = SHELF_BOTTOMS + [CARGO_TOP_Z]

# Books sit a hair above the boards and a fraction of a millimetre apart so
# contact faces never coincide in the renderer or the mesh checks.
REST_GAP = 0.0002
BOOK_GAP = 0.0008
STACK_GAP = 0.0002
SPINE_FRONT_Y = -0.112
Y_JITTER = [-0.003, 0.002, -0.001, 0.004, 0.0, -0.002, 0.003, -0.004, 0.001, 0.005,
            -0.005, 0.002, -0.001, 0.003, -0.003, 0.0, 0.004, -0.002]

# Texture tile sizes in metres (U runs along the grain).
WOOD_TILES = {"walnut": (1.08, 0.54), "oak": (0.92, 0.46)}

# Succulent placement on the top shelf.
SUCCULENT_X = 0.325
SUCCULENT_Y = -0.012
SOIL_BASE_Z = 0.076
SOIL_TOP_Z = 0.0815


# ----------------------------------------------------------------------------- helpers
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def load_image(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path)
    if non_color:
        image.colorspace_settings.name = "Non-Color"
    image.pack()
    return image


def principled(name, base, roughness, metallic=0.0, specular=0.5, sheen=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if sheen > 0.0:
        if "Sheen Weight" in bsdf.inputs:
            bsdf.inputs["Sheen Weight"].default_value = sheen
            bsdf.inputs["Sheen Roughness"].default_value = 0.55
    return mat


def wood_material(name, wood, normal_strength=0.55):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.45

    base_tex = nt.nodes.new("ShaderNodeTexImage")
    base_tex.image = load_image(f"{wood}_basecolor.png", non_color=False)
    base_tex.label = f"{wood.title()} albedo"
    base_tex.location = (-640, 260)
    nt.links.new(base_tex.outputs["Color"], bsdf.inputs["Base Color"])

    orm_tex = nt.nodes.new("ShaderNodeTexImage")
    orm_tex.image = load_image(f"{wood}_orm.png", non_color=True)
    orm_tex.label = f"{wood.title()} ORM (G roughness)"
    orm_tex.location = (-640, -40)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-320, -40)
    nt.links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    normal_tex = nt.nodes.new("ShaderNodeTexImage")
    normal_tex.image = load_image(f"{wood}_normal.png", non_color=True)
    normal_tex.label = f"{wood.title()} grain relief"
    normal_tex.location = (-640, -340)
    normal_map = nt.nodes.new("ShaderNodeNormalMap")
    normal_map.inputs["Strength"].default_value = normal_strength
    normal_map.location = (-320, -340)
    nt.links.new(normal_tex.outputs["Color"], normal_map.inputs["Color"])
    nt.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "MarginNotes"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_SETUP = new_collection("BookshelfSetup", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
MAT_WALNUT = wood_material("Walnut_Oiled", "walnut", normal_strength=0.5)
MAT_OAK = wood_material("Oak_BackPanel", "oak", normal_strength=0.45)
MAT_PAPER_CREAM = principled("Paper_Cream", srgb(240, 231, 210), 0.88, specular=0.3)
MAT_PAPER_AGED = principled("Paper_Aged", srgb(226, 208, 176), 0.9, specular=0.3)
MAT_GOLD = principled("Foil_AntiqueGold", srgb(207, 160, 78), 0.3, metallic=0.9, specular=0.5)

# Cover palette: display name, sRGB, finish, roughness.
PALETTE = {
    "sienna": ("Sienna", (180, 88, 58), "cloth", 0.84),
    "peacock": ("Peacock", (24, 84, 90), "cloth", 0.82),
    "saffron": ("Saffron", (206, 148, 52), "cloth", 0.84),
    "rose": ("Rosewood", (196, 122, 114), "cloth", 0.86),
    "midnight": ("Midnight", (28, 44, 82), "cloth", 0.82),
    "pine": ("Pine", (38, 80, 58), "cloth", 0.84),
    "linen": ("Oatmeal", (230, 218, 194), "cloth", 0.88),
    "charcoal": ("Charcoal", (52, 54, 58), "cloth", 0.82),
    "aubergine": ("Aubergine", (86, 50, 82), "cloth", 0.84),
    "fjord": ("Fjord", (112, 154, 184), "cloth", 0.86),
    "moss": ("Moss", (102, 112, 58), "cloth", 0.86),
    "vermilion": ("Vermilion", (208, 86, 64), "cloth", 0.82),
    "eucalyptus": ("Eucalyptus", (140, 164, 138), "cloth", 0.88),
    "honey": ("Honey", (220, 172, 72), "cloth", 0.84),
    "indigo": ("Indigo", (52, 60, 120), "cloth", 0.82),
    "blush": ("Blush", (212, 160, 152), "cloth", 0.88),
    "bottle": ("Bottle", (38, 88, 70), "cloth", 0.82),
    "oxblood": ("Oxblood", (100, 30, 40), "leather", 0.44),
    "cognac": ("Cognac", (160, 108, 64), "leather", 0.46),
    "espresso": ("Espresso", (68, 44, 33), "leather", 0.42),
    "butter": ("Butter", (230, 196, 112), "wrap", 0.54),
    "coral": ("Coral", (220, 110, 84), "wrap", 0.52),
    "sky": ("Sky", (140, 176, 202), "wrap", 0.54),
    "sage": ("Sage", (156, 180, 148), "wrap", 0.56),
    "sand": ("Sand", (212, 192, 156), "wrap", 0.56),
    "berry": ("Berry", (132, 48, 82), "wrap", 0.52),
}

COVER_MATS = {}
for key, (display, rgb, finish, roughness) in PALETTE.items():
    sheen = 0.06 if finish == "cloth" else 0.0
    specular = 0.3 if finish == "cloth" else (0.5 if finish == "leather" else 0.42)
    COVER_MATS[key] = principled(f"Cover_{display}", srgb(*rgb), roughness, specular=specular, sheen=sheen)

# ----------------------------------------------------------------------------- boards
def box_faces():
    return [
        (0, 3, 2, 1),  # -Z
        (4, 5, 6, 7),  # +Z
        (0, 1, 5, 4),  # -Y front
        (2, 3, 7, 6),  # +Y back
        (1, 2, 6, 5),  # +X
        (3, 0, 4, 7),  # -X
    ]


def make_board(name, x0, x1, y0, y1, z0, z1, grain_axis, material, wood, bevel_width,
               bevel_segments, uv_offset):
    verts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = box_faces()
    face_axes = [
        (2, 0, 1),  # -Z: normal Z, in-plane X/Y
        (2, 0, 1),  # +Z
        (1, 0, 2),  # -Y: normal Y, in-plane X/Z
        (1, 0, 2),  # +Y
        (0, 1, 2),  # +X: normal X, in-plane Y/Z
        (0, 1, 2),  # -X
    ]
    u_tile, v_tile = WOOD_TILES[wood]
    u0, v0 = uv_offset
    axis_index = {"X": 0, "Y": 1, "Z": 2}
    grain = axis_index[grain_axis]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly, (normal_axis, plane_a, plane_b) in zip(mesh.polygons, face_axes):
        if grain == plane_a:
            u_axis, v_axis = plane_a, plane_b
        elif grain == plane_b:
            u_axis, v_axis = plane_b, plane_a
        else:
            u_axis, v_axis = plane_a, plane_b
        for loop_index in poly.loop_indices:
            co = verts[mesh.loops[loop_index].vertex_index]
            uv_layer.data[loop_index].uv = (
                u0 + co[u_axis] / u_tile,
                v0 + co[v_axis] / v_tile,
            )
    mesh.materials.append(material)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    C_SETUP.objects.link(obj)
    bevel = obj.modifiers.new("Bevel", "BEVEL")
    bevel.width = bevel_width
    bevel.segments = bevel_segments
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = R(30.0)
    bevel.use_clamp_overlap = True
    bevel.harden_normals = True
    bevel.miter_outer = "MITER_ARC"
    weighted = obj.modifiers.new("Weighted Normal", "WEIGHTED_NORMAL")
    weighted.mode = "FACE_AREA"
    weighted.weight = 50
    weighted.keep_sharp = True
    return obj


CARCASS = {}
CARCASS["Top"] = make_board(
    "Carcass_Top", -HALF_W, HALF_W, -HALF_D, HALF_D, CARGO_TOP_Z, HEIGHT,
    "X", MAT_WALNUT, "walnut", 0.0030, 3, (0.13, 0.41))
CARCASS["Bottom"] = make_board(
    "Carcass_Bottom", -SIDE_INNER_X, SIDE_INNER_X, -HALF_D, HALF_D, PLINTH_H, CARGO_BOTTOM_Z,
    "X", MAT_WALNUT, "walnut", 0.0025, 3, (0.57, 0.12))
CARCASS["Side_L"] = make_board(
    "Carcass_Side_L", -HALF_W, -SIDE_INNER_X, -HALF_D, HALF_D, PLINTH_H, CARGO_TOP_Z,
    "Z", MAT_WALNUT, "walnut", 0.0030, 3, (0.31, 0.66))
CARCASS["Side_R"] = make_board(
    "Carcass_Side_R", SIDE_INNER_X, HALF_W, -HALF_D, HALF_D, PLINTH_H, CARGO_TOP_Z,
    "Z", MAT_WALNUT, "walnut", 0.0030, 3, (0.78, 0.23))
CARCASS["Plinth"] = make_board(
    "Carcass_Plinth", -HALF_W + PLINTH_INSET, HALF_W - PLINTH_INSET, -HALF_D + PLINTH_INSET, HALF_D,
    0.0, PLINTH_H, "X", MAT_WALNUT, "walnut", 0.0020, 2, (0.44, 0.83))
CARCASS["Back"] = make_board(
    "Carcass_Back", -SIDE_INNER_X, SIDE_INNER_X, BACK_FRONT_Y, HALF_D, CARGO_BOTTOM_Z, CARGO_TOP_Z,
    "Z", MAT_OAK, "oak", 0.0015, 2, (0.21, 0.35))

SHELF_OBJECTS = []
for index, (zb, zt) in enumerate(zip(SHELF_BOTTOMS, SHELF_TOPS), start=1):
    shelf = make_board(
        f"Shelf_{index}", -SIDE_INNER_X, SIDE_INNER_X, SHELF_FRONT_Y, SHELF_BACK_Y, zb, zt,
        "X", MAT_WALNUT, "walnut", 0.0024, 3, (0.07 * index + 0.05, 0.17 * index + 0.09))
    SHELF_OBJECTS.append(shelf)


# ----------------------------------------------------------------------------- book meshes
def add_box(verts, faces, mats, smooths, x0, x1, y0, y1, z0, z1, mat_index):
    base = len(verts)
    verts.extend([
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ])
    for face in box_faces():
        faces.append(tuple(base + i for i in face))
        mats.append(mat_index)
        smooths.append(False)


def add_prism(verts, faces, mats, smooths, polygon, z0, z1, mat_index, smooth_edges=frozenset()):
    n = len(polygon)
    base = len(verts)
    for x, y in polygon:
        verts.append((x, y, z0))
    for x, y in polygon:
        verts.append((x, y, z1))
    faces.append(tuple(base + i for i in reversed(range(n))))
    mats.append(mat_index)
    smooths.append(False)
    faces.append(tuple(base + n + i for i in range(n)))
    mats.append(mat_index)
    smooths.append(False)
    for i in range(n):
        j = (i + 1) % n
        faces.append((base + i, base + j, base + n + j, base + n + i))
        mats.append(mat_index)
        smooths.append(i in smooth_edges)


def cover_profile(t, d, bt, r_s, arc_segments=6):
    hx = t * 0.5
    y_front = -d * 0.5
    y_back = d * 0.5
    cz = y_front + r_s
    pts = [(-hx, y_back)]
    cx_left = -hx + r_s
    for k in range(arc_segments + 1):
        ang = math.pi + (math.pi * 0.5) * k / arc_segments
        pts.append((cx_left + r_s * math.cos(ang), cz + r_s * math.sin(ang)))
    cx_right = hx - r_s
    for k in range(arc_segments + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * k / arc_segments
        pts.append((cx_right + r_s * math.cos(ang), cz + r_s * math.sin(ang)))
    pts.append((hx, y_back))
    pts.append((hx - bt, y_back))
    pts.append((hx - bt, y_front + bt))
    pts.append((-hx + bt, y_front + bt))
    pts.append((-hx + bt, y_back))
    smooth = set(range(1, arc_segments + 1)) | set(range(arc_segments + 2, 2 * arc_segments + 2))
    return pts, smooth


def band_profile(t, d, r_s, delta, eps, y_end, arc_segments=6):
    hx = t * 0.5
    cz = -d * 0.5 + r_s
    cx_left = -hx + r_s
    cx_right = hx - r_s
    radius = r_s + delta
    inner = radius - eps
    outer = [(-(hx + delta), y_end)]
    for k in range(arc_segments + 1):
        ang = math.pi + (math.pi * 0.5) * k / arc_segments
        outer.append((cx_left + radius * math.cos(ang), cz + radius * math.sin(ang)))
    for k in range(arc_segments + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * k / arc_segments
        outer.append((cx_right + radius * math.cos(ang), cz + radius * math.sin(ang)))
    outer.append((hx + delta, y_end))
    back = [(hx + delta - eps, y_end)]
    for k in range(arc_segments, -1, -1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * k / arc_segments
        back.append((cx_right + inner * math.cos(ang), cz + inner * math.sin(ang)))
    for k in range(arc_segments, -1, -1):
        ang = math.pi + (math.pi * 0.5) * k / arc_segments
        back.append((cx_left + inner * math.cos(ang), cz + inner * math.sin(ang)))
    back.append((-(hx + delta - eps), y_end))
    pts = outer + back
    outer_count = len(outer)
    smooth = set()
    for k in range(1, arc_segments + 1):
        smooth.add(k)
    for k in range(arc_segments + 2, 2 * arc_segments + 2):
        smooth.add(k)
    for k in range(1, arc_segments + 1):
        smooth.add(outer_count + k)
    for k in range(arc_segments + 2, 2 * arc_segments + 2):
        smooth.add(outer_count + k)
    return pts, smooth


def gold_rule_profile(t, d, r_s, delta=0.0009, embed=0.0008, arc_segments=6):
    """Foil rule wrapping the rounded spine; proud of the front only, never wider than the book."""
    hx = t * 0.5
    cz = -d * 0.5 + r_s
    outer_radius = r_s + delta
    outer_centre = hx - r_s - delta
    inner_radius = r_s - embed
    inner_centre = hx - r_s
    pts = []
    for k in range(arc_segments + 1):
        ang = math.pi + (math.pi * 0.5) * k / arc_segments
        pts.append((-outer_centre + outer_radius * math.cos(ang), cz + outer_radius * math.sin(ang)))
    for k in range(arc_segments + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * k / arc_segments
        pts.append((outer_centre + outer_radius * math.cos(ang), cz + outer_radius * math.sin(ang)))
    for k in range(arc_segments, -1, -1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * k / arc_segments
        pts.append((inner_centre + inner_radius * math.cos(ang), cz + inner_radius * math.sin(ang)))
    for k in range(arc_segments, -1, -1):
        ang = math.pi + (math.pi * 0.5) * k / arc_segments
        pts.append((-inner_centre + inner_radius * math.cos(ang), cz + inner_radius * math.sin(ang)))
    smooth = set()
    for start in (0, arc_segments + 1, 2 * (arc_segments + 1), 3 * (arc_segments + 1)):
        for k in range(arc_segments):
            smooth.add(start + k)
    return pts, smooth


def book_bulge(spec):
    """Extra half-width added by raised leather bands wrapping onto the boards."""
    finish = PALETTE[spec["color"]][2]
    if finish == "leather" and int(spec.get("bands", 4)) > 0:
        return 0.0024
    return 0.0


def build_book_mesh(name, spec, cover_mat, paper_mat):
    color_key = spec["color"]
    _, _, finish, _ = PALETTE[color_key]
    t, h, d = spec["t"], spec["h"], spec["d"]
    hardcover = finish != "wrap"
    bt = 0.0028 if hardcover else 0.0016
    if finish == "leather":
        r_s = min(0.0075, 0.22 * t)
    elif finish == "cloth":
        r_s = min(0.0055, 0.19 * t)
    else:
        r_s = 0.0012

    verts, faces, mats, smooths = [], [], [], []
    cover_poly, cover_smooth = cover_profile(t, d, bt, r_s)
    add_prism(verts, faces, mats, smooths, cover_poly, -h * 0.5, h * 0.5, 0, cover_smooth)

    overhang = 0.0038 if hardcover else 0.0024
    fore_recess = 0.0046 if hardcover else 0.0025
    px = t * 0.5 - bt - 0.0002
    add_box(
        verts, faces, mats, smooths,
        -px, px,
        -d * 0.5 + bt + 0.0003, d * 0.5 - fore_recess,
        -h * 0.5 + overhang, h * 0.5 - overhang,
        1,
    )

    tangent_y = -d * 0.5 + r_s
    if finish == "leather":
        band_count = int(spec.get("bands", 4))
        band_h = 0.0048
        if band_count == 1:
            fractions = [0.5]
        else:
            fractions = [0.16 + 0.68 * i / (band_count - 1) for i in range(band_count)]
        for frac in fractions:
            zc = -h * 0.5 + frac * h
            band_poly, band_smooth = band_profile(t, d, r_s, 0.0024, 0.0034, tangent_y + 0.0050)
            add_prism(verts, faces, mats, smooths, band_poly, zc - band_h * 0.5, zc + band_h * 0.5, 0, band_smooth)
            for offset in (-(band_h * 0.5 + 0.0023), band_h * 0.5 + 0.0023):
                rule_poly, rule_smooth = gold_rule_profile(t, d, r_s)
                add_prism(verts, faces, mats, smooths, rule_poly, zc + offset - 0.0009, zc + offset + 0.0009, 2, rule_smooth)
    elif finish == "cloth" and spec.get("rules", True):
        for zc in (h * 0.5 - 0.020, h * 0.5 - 0.0265, -h * 0.5 + 0.020, -h * 0.5 + 0.0265):
            rule_poly, rule_smooth = gold_rule_profile(t, d, r_s)
            add_prism(verts, faces, mats, smooths, rule_poly, zc - 0.0009, zc + 0.0009, 2, rule_smooth)

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for mat in (cover_mat, paper_mat, MAT_GOLD):
        mesh.materials.append(mat)
    for poly, mat_index, smooth in zip(mesh.polygons, mats, smooths):
        poly.material_index = mat_index
        poly.use_smooth = smooth
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def B(color, t, h, d, **opts):
    return {"color": color, "t": t, "h": h, "d": d, **opts}


# ----------------------------------------------------------------------------- book layout
# Each bay is a list of moves from left to right:
#   ("U", book)               upright, resting on the shelf
#   ("G", gap)                breathing space before the next cluster
#   ("L", book, angle_deg)    leans left at that angle against the book before it
#   ("R", book, angle_deg)    leans right against the upright book that follows
BAY_ITEMS = {
    0: [
        ("U", B("sienna", 0.052, 0.296, 0.215, rules=True)),
        ("U", B("oxblood", 0.042, 0.282, 0.205, bands=4)),
        ("U", B("linen", 0.030, 0.266, 0.185, rules=True)),
        ("U", B("pine", 0.048, 0.292, 0.210, rules=True)),
        ("L", B("saffron", 0.034, 0.258, 0.190, rules=True), 14.0),
        ("G", 0.062),
        ("U", B("cognac", 0.050, 0.298, 0.220, bands=4)),
        ("U", B("fjord", 0.030, 0.272, 0.190, rules=True)),
        ("U", B("charcoal", 0.040, 0.286, 0.205, rules=True)),
        ("U", B("berry", 0.028, 0.258, 0.185)),
        ("L", B("moss", 0.032, 0.250, 0.180, rules=True), 13.0),
        ("G", 0.058),
        ("U", B("midnight", 0.046, 0.294, 0.210, rules=True)),
        ("U", B("rose", 0.034, 0.276, 0.195, rules=False)),
        ("U", B("espresso", 0.042, 0.288, 0.205, bands=4)),
        ("U", B("honey", 0.030, 0.262, 0.190, rules=True)),
        ("L", B("eucalyptus", 0.034, 0.248, 0.185, rules=True), 15.0),
    ],
    1: [
        ("U", B("peacock", 0.042, 0.286, 0.200, rules=True)),
        ("U", B("peacock", 0.034, 0.280, 0.195, rules=True)),
        ("U", B("linen", 0.028, 0.260, 0.180, rules=True)),
        ("U", B("vermilion", 0.040, 0.292, 0.205, rules=True)),
        ("U", B("midnight", 0.032, 0.268, 0.190, rules=False)),
        ("L", B("honey", 0.030, 0.250, 0.185, rules=True), 12.0),
        ("G", 0.066),
        ("U", B("indigo", 0.046, 0.296, 0.210, rules=True)),
        ("U", B("blush", 0.030, 0.270, 0.190, rules=True)),
        ("U", B("espresso", 0.048, 0.288, 0.210, bands=4)),
        ("U", B("sand", 0.026, 0.246, 0.175, paper="aged")),
        ("U", B("sky", 0.028, 0.254, 0.180)),
        ("L", B("coral", 0.026, 0.238, 0.175), 15.0),
        ("G", 0.062),
        ("U", B("bottle", 0.044, 0.294, 0.205, rules=True)),
        ("U", B("rose", 0.034, 0.266, 0.190, rules=False)),
        ("U", B("cognac", 0.040, 0.280, 0.200, bands=3)),
        ("L", B("aubergine", 0.032, 0.252, 0.185, rules=True), 13.0),
    ],
    2: [
        ("U", B("pine", 0.046, 0.296, 0.210, rules=True)),
        ("U", B("oxblood", 0.038, 0.282, 0.200, bands=3)),
        ("U", B("linen", 0.030, 0.266, 0.190, rules=True)),
        ("U", B("vermilion", 0.036, 0.288, 0.200, rules=True)),
        ("U", B("fjord", 0.032, 0.272, 0.190, rules=False)),
        ("L", B("honey", 0.030, 0.248, 0.185, rules=True), 14.0),
        ("G", 0.060),
        ("U", B("midnight", 0.044, 0.294, 0.210, rules=True)),
        ("U", B("eucalyptus", 0.034, 0.276, 0.195, rules=True)),
        ("U", B("cognac", 0.042, 0.286, 0.205, bands=3)),
        ("U", B("aubergine", 0.030, 0.264, 0.190, rules=False)),
        ("L", B("saffron", 0.030, 0.252, 0.185, rules=True), 13.0),
    ],
    3: [
        ("U", B("vermilion", 0.042, 0.292, 0.205, rules=True)),
        ("U", B("linen", 0.028, 0.262, 0.185, rules=True)),
        ("U", B("peacock", 0.036, 0.280, 0.195, rules=True)),
        ("U", B("saffron", 0.048, 0.296, 0.215, rules=True)),
        ("L", B("charcoal", 0.032, 0.256, 0.190, rules=True), 14.0),
        ("G", 0.060),
        ("U", B("rose", 0.044, 0.290, 0.205, rules=True)),
        ("U", B("sky", 0.028, 0.252, 0.180)),
        ("U", B("butter", 0.026, 0.244, 0.175)),
        ("U", B("midnight", 0.038, 0.284, 0.200, rules=True)),
        ("U", B("cognac", 0.044, 0.294, 0.210, bands=4)),
        ("L", B("sage", 0.028, 0.242, 0.175), 12.0),
        ("G", 0.060),
        ("U", B("indigo", 0.042, 0.290, 0.205, rules=True)),
        ("U", B("moss", 0.034, 0.272, 0.195, rules=False)),
        ("U", B("blush", 0.030, 0.260, 0.185, rules=True)),
        ("L", B("oxblood", 0.034, 0.250, 0.190, bands=2), 15.0),
    ],
    4: [
        ("U", B("oxblood", 0.046, 0.296, 0.210, bands=4)),
        ("U", B("oxblood", 0.038, 0.288, 0.200, bands=4)),
        ("U", B("peacock", 0.036, 0.276, 0.195, rules=True)),
        ("U", B("saffron", 0.030, 0.262, 0.185, rules=True)),
        ("L", B("linen", 0.034, 0.252, 0.190, rules=True), 13.0),
        ("G", 0.060),
        ("U", B("cognac", 0.048, 0.298, 0.215, bands=4)),
        ("U", B("fjord", 0.030, 0.270, 0.190, rules=True)),
        ("U", B("eucalyptus", 0.040, 0.284, 0.200, rules=True)),
        ("U", B("aubergine", 0.034, 0.258, 0.185, rules=False)),
        ("L", B("moss", 0.032, 0.246, 0.185, rules=True), 14.0),
    ],
}

# The horizontal stack of three books on bay 2, listed bottom to top.
STACK_SPECS = [
    {"color": "saffron", "t": 0.048, "h": 0.286, "d": 0.205, "rules": True, "cx": -0.372, "y_front": -0.112},
    {"color": "peacock", "t": 0.040, "h": 0.262, "d": 0.190, "rules": True, "cx": -0.364, "y_front": -0.110},
    {"color": "rose", "t": 0.032, "h": 0.242, "d": 0.178, "rules": True, "cx": -0.368, "y_front": -0.107},
]

BOOKS = []  # placement records for reporting and checks


def spawn_book(bay, spec, pose, matrix, y_front, support_x=None, lean_deg=None, stack_index=None):
    index = len(BOOKS) + 1
    display = PALETTE[spec["color"]][0].replace(" ", "")
    name = f"Book_{index:02d}_{display}"
    paper = MAT_PAPER_AGED if spec.get("paper") == "aged" else MAT_PAPER_CREAM
    mesh = build_book_mesh(name, spec, COVER_MATS[spec["color"]], paper)
    obj = bpy.data.objects.new(name, mesh)
    C_SETUP.objects.link(obj)
    obj.matrix_world = matrix
    obj["pose"] = pose
    obj["bay"] = bay
    obj["book_t"] = float(spec["t"])
    obj["book_h"] = float(spec["h"])
    obj["book_d"] = float(spec["d"])
    obj["color"] = spec["color"]
    if support_x is not None:
        obj["support_x"] = float(support_x)
    if lean_deg is not None:
        obj["lean_deg"] = float(lean_deg)
    if stack_index is not None:
        obj["stack_index"] = int(stack_index)
    record = {
        "name": name, "bay": bay, "pose": pose, "spec": spec, "matrix": matrix,
        "y_front": y_front, "support_x": support_x, "lean_deg": lean_deg,
        "stack_index": stack_index,
    }
    BOOKS.append(record)
    return record


def place_upright(bay, spec, left_x, y_front):
    t, h, d = spec["t"], spec["h"], spec["d"]
    half_width = t * 0.5 + book_bulge(spec)
    cx = left_x + half_width
    cz = SHELF_SURFACES[bay] + REST_GAP + h * 0.5
    cy = y_front + d * 0.5
    matrix = Matrix.Translation((cx, cy, cz))
    spawn_book(bay, spec, "upright", matrix, y_front)
    return left_x + 2.0 * half_width


def place_leaning(bay, spec, theta, support_x, y_front, lean_deg):
    t, h, d = spec["t"], spec["h"], spec["d"]
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    if theta > 0.0:  # leans right: top-right corner meets support_x from the left
        cx = support_x - BOOK_GAP - t * 0.5 * cos_t - h * 0.5 * sin_t
    else:  # leans left: top-left corner meets support_x from the right
        cx = support_x + BOOK_GAP + t * 0.5 * cos_t - h * 0.5 * sin_t
    cz = SHELF_SURFACES[bay] + REST_GAP + h * 0.5 * cos_t + t * 0.5 * abs(sin_t)
    cy = y_front + d * 0.5
    matrix = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(theta, 4, "Y")
    spawn_book(bay, spec, "leaning", matrix, y_front, support_x=support_x, lean_deg=lean_deg)


def layout_bay(bay, items, x_start):
    x = x_start
    for item in items:
        kind = item[0]
        if kind == "G":
            x += item[1]
        elif kind == "U":
            spec = item[1]
            y_front = SPINE_FRONT_Y + Y_JITTER[len(BOOKS) % len(Y_JITTER)]
            x = place_upright(bay, spec, x, y_front) + BOOK_GAP
        elif kind == "L":
            spec, angle = item[1], item[2]
            support_x = x - BOOK_GAP
            y_front = SPINE_FRONT_Y + Y_JITTER[len(BOOKS) % len(Y_JITTER)]
            place_leaning(bay, spec, -R(angle), support_x, y_front, -angle)
            outer_half = spec["t"] * 0.5 + book_bulge(spec)
            x = (support_x + BOOK_GAP + (spec["t"] * 0.5 + outer_half) * math.cos(R(angle))
                 + spec["h"] * math.sin(R(angle)) + BOOK_GAP)
        elif kind == "R":
            spec, angle = item[1], item[2]
            outer_half = spec["t"] * 0.5 + book_bulge(spec)
            support_x = (x + BOOK_GAP + (spec["t"] * 0.5 + outer_half) * math.cos(R(angle))
                         + spec["h"] * math.sin(R(angle)))
            y_front = SPINE_FRONT_Y + Y_JITTER[len(BOOKS) % len(Y_JITTER)]
            place_leaning(bay, spec, R(angle), support_x, y_front, angle)
            x = support_x
        else:
            raise ValueError(f"unknown layout move {kind}")
    return x


def stack_placements():
    placements = []
    top_z = SHELF_SURFACES[2] + REST_GAP
    extents = None
    for layer, spec in enumerate(STACK_SPECS):
        t, h, d = spec["t"], spec["h"], spec["d"]
        cx = spec["cx"]
        y_front = spec["y_front"]
        cz = top_z + t * 0.5
        matrix = Matrix.Translation((cx, y_front + d * 0.5, cz)) @ Matrix.Rotation(-math.pi * 0.5, 4, "Y")
        placements.append((layer, spec, matrix, y_front))
        extent = (cx - h * 0.5, cx + h * 0.5, y_front, y_front + d, cz - t * 0.5, cz + t * 0.5)
        if extents is None:
            extents = extent
        else:
            extents = (
                min(extents[0], extent[0]), max(extents[1], extent[1]),
                min(extents[2], extent[2]), max(extents[3], extent[3]),
                min(extents[4], extent[4]), max(extents[5], extent[5]),
            )
        top_z = cz + t * 0.5 + STACK_GAP
    return placements, extents


STACK_PLACEMENTS, STACK_EXTENTS = stack_placements()

BAY_EXTENTS = {}
for bay in range(5):
    if bay == 2:
        # The three-book stack owns the left end of bay 2; its upright row follows it.
        for layer, spec, matrix, y_front in STACK_PLACEMENTS:
            spawn_book(2, spec, "flat", matrix, y_front, stack_index=layer)
        start_x = STACK_EXTENTS[1] + 0.065
    else:
        start_x = -SIDE_INNER_X + 0.041
    end_x = layout_bay(bay, BAY_ITEMS[bay], start_x)
    BAY_EXTENTS[bay] = (start_x, end_x)


# ----------------------------------------------------------------------------- succulent
MAT_TERRACOTTA = principled("Terracotta_Clay", srgb(188, 98, 68), 0.74, specular=0.35)
MAT_TERRACOTTA_DARK = principled("Terracotta_Saucer", srgb(164, 82, 56), 0.78, specular=0.32)
MAT_SOIL = principled("Soil_Dark", srgb(44, 31, 23), 0.95, specular=0.2)
MAT_PEBBLE_LIGHT = principled("Pebble_Limestone", srgb(192, 180, 158), 0.8, specular=0.35)
MAT_PEBBLE_DARK = principled("Pebble_Slate", srgb(102, 98, 92), 0.72, specular=0.4)
MAT_LEAF_DEEP = principled("Leaf_DeepSage", srgb(74, 120, 94), 0.5, specular=0.45, sheen=0.12)
MAT_LEAF_SAGE = principled("Leaf_SoftSage", srgb(120, 158, 118), 0.52, specular=0.45, sheen=0.12)
MAT_LEAF_BLUSH = principled("Leaf_BlushTips", srgb(198, 124, 108), 0.48, specular=0.45)
SUCCULENT_SCALE = 1.36


def lathe_mesh(name, profile, segments, materials, smooth=True):
    verts, rings = [], []
    for r, z in profile:
        if r < 1e-9:
            rings.append(("pole", len(verts)))
            verts.append((0.0, 0.0, z))
            continue
        indices = []
        for k in range(segments):
            angle = 2.0 * math.pi * k / segments
            indices.append(len(verts))
            verts.append((r * math.cos(angle), r * math.sin(angle), z))
        rings.append(("ring", indices))
    faces = []
    for (kind_a, a), (kind_b, b) in zip(rings, rings[1:]):
        if kind_a == "pole" and kind_b == "ring":
            for k in range(segments):
                faces.append((a, b[k], b[(k + 1) % segments]))
        elif kind_a == "ring" and kind_b == "pole":
            for k in range(segments):
                faces.append((a[k], b, a[(k + 1) % segments]))
        elif kind_a == "ring" and kind_b == "ring":
            for k in range(segments):
                faces.append((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for mat in materials:
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = smooth
    mesh.update()
    return mesh


SUCCULENT_BASE = Vector((SUCCULENT_X, SUCCULENT_Y, SHELF_SURFACES[4]))
SUCCULENT_OBJECTS = []


def add_succulent_object(name, mesh, material=None):
    obj = bpy.data.objects.new(name, mesh)
    C_SETUP.objects.link(obj)
    obj.location = SUCCULENT_BASE
    obj.scale = (SUCCULENT_SCALE, SUCCULENT_SCALE, SUCCULENT_SCALE)
    SUCCULENT_OBJECTS.append(obj)
    return obj


SAUCER_PROFILE = [
    (0.0, 0.0), (0.049, 0.0), (0.055, 0.0012), (0.059, 0.0038), (0.061, 0.0072),
    (0.061, 0.0112), (0.059, 0.0138), (0.054, 0.0138), (0.051, 0.0118), (0.046, 0.0094),
    (0.038, 0.0086), (0.0, 0.0086),
]
add_succulent_object(
    "Succulent_Saucer",
    lathe_mesh("Succulent_Saucer", SAUCER_PROFILE, 48, [MAT_TERRACOTTA_DARK]),
)

POT_PROFILE = [
    (0.0, 0.0086), (0.030, 0.0086), (0.034, 0.0105), (0.037, 0.0180), (0.041, 0.0380),
    (0.046, 0.0640), (0.050, 0.0780), (0.053, 0.0820), (0.0565, 0.0845), (0.0580, 0.0865),
    (0.0580, 0.0935), (0.0560, 0.0965), (0.0510, 0.0970), (0.0475, 0.0950), (0.0455, 0.0870),
    (0.0440, 0.0800), (0.0432, 0.0760), (0.0, 0.0760),
]
add_succulent_object(
    "Succulent_Pot",
    lathe_mesh("Succulent_Pot", POT_PROFILE, 48, [MAT_TERRACOTTA]),
)

SOIL_PROFILE = [
    (0.0, 0.0838), (0.014, 0.0835), (0.028, 0.0826), (0.038, 0.0814),
    (0.0438, 0.0800), (0.0446, 0.0770), (0.0446, 0.0740), (0.0, 0.0740),
]
add_succulent_object(
    "Succulent_Soil",
    lathe_mesh("Succulent_Soil", SOIL_PROFILE, 40, [MAT_SOIL]),
)


def soil_height(x, y):
    r = math.hypot(x, y)
    return 0.0838 - 0.0026 * (r / 0.044) ** 2


# Echeveria rosette: rings from outer (open, low) to core (tight, upright).
ROSETTE_RINGS = [
    # count, length, width, thickness, elevation, azimuth offset, bend, cup, base radius, deep colour
    (9, 0.068, 0.031, 0.0130, 16.0, 0.0, 0.24, 0.16, 0.0085, True),
    (9, 0.064, 0.029, 0.0125, 28.0, 20.0, 0.22, 0.15, 0.0078, True),
    (8, 0.056, 0.026, 0.0115, 42.0, 8.0, 0.20, 0.14, 0.0068, False),
    (7, 0.046, 0.022, 0.0105, 56.0, 24.0, 0.17, 0.12, 0.0055, False),
    (5, 0.036, 0.017, 0.0095, 69.0, 12.0, 0.13, 0.10, 0.0040, False),
    (3, 0.024, 0.012, 0.0085, 81.0, 45.0, 0.08, 0.08, 0.0020, False),
]


def add_leaf(verts, faces, mats, smooths, length, width, thickness, bend, cup,
             matrix, mat_body, mat_tip, tip_start=0.80, ring_count=9, sides=8):
    base = len(verts)
    stations = [i / (ring_count + 1) for i in range(1, ring_count + 1)]

    def centre(s):
        x_c = length * s
        z_c = length * bend * s * s
        dx, dz = length, 2.0 * length * bend * s
        norm = math.hypot(dx, dz)
        return x_c, z_c, -dz / norm, dx / norm

    def ring_point(s, phi):
        w = width * (math.sin(math.pi * (s ** 1.15))) ** 0.9
        th = thickness * (math.sin(math.pi * (s ** 1.05))) ** 0.75
        x_c, z_c, nx, nz = centre(s)
        y = 0.5 * w * math.cos(phi)
        z_off = 0.5 * th * math.sin(phi) + cup * 0.5 * width * (math.cos(phi) ** 2)
        return (x_c + nx * z_off, y, z_c + nz * z_off)

    ring_indices = []
    for s in stations:
        indices = []
        for k in range(sides):
            phi = 2.0 * math.pi * k / sides
            indices.append(len(verts))
            verts.append(tuple(matrix @ Vector(ring_point(s, phi))))
        ring_indices.append(indices)
    base_point = len(verts)
    verts.append(tuple(matrix @ Vector((0.0, 0.0, 0.0))))
    tip_point = len(verts)
    verts.append(tuple(matrix @ Vector((length, 0.0, length * bend))))

    for k in range(sides):
        k2 = (k + 1) % sides
        faces.append((base_point, ring_indices[0][k2], ring_indices[0][k]))
        mats.append(mat_body)
        smooths.append(True)
    for r in range(len(ring_indices) - 1):
        s_mid = 0.5 * (stations[r] + stations[r + 1])
        mat_index = mat_tip if s_mid > tip_start else mat_body
        a, b = ring_indices[r], ring_indices[r + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            faces.append((a[k], a[k2], b[k2], b[k]))
            mats.append(mat_index)
            smooths.append(True)
    last = ring_indices[-1]
    for k in range(sides):
        k2 = (k + 1) % sides
        faces.append((last[k], last[k2], tip_point))
        mats.append(mat_tip)
        smooths.append(True)


def build_rosette(verts, faces, mats, smooths, origin, scale, rings):
    for ring_index, (count, length, width, thickness, elevation, azimuth_offset, bend, cup,
                     base_radius, deep) in enumerate(rings):
        for i in range(count):
            azimuth = R(azimuth_offset + 360.0 * i / count + ring_index * 7.5)
            elev = R(elevation)
            r0 = base_radius * scale
            z0 = soil_height(origin[0], origin[1]) + 0.0006 * ring_index
            base_world = Vector((origin[0] + r0 * math.cos(azimuth), origin[1] + r0 * math.sin(azimuth), z0))
            matrix = Matrix.Translation(base_world) @ Matrix.Rotation(azimuth, 4, "Z") @ Matrix.Rotation(-elev, 4, "Y")
            add_leaf(
                verts, faces, mats, smooths,
                length * scale, width * scale, thickness * scale, bend, cup,
                matrix, 0 if deep else 1, 2,
            )


leaf_verts, leaf_faces, leaf_mats, leaf_smooths = [], [], [], []
build_rosette(leaf_verts, leaf_faces, leaf_mats, leaf_smooths, (0.0, 0.0), 1.0, ROSETTE_RINGS)
PUP_CENTRE = (0.043, 0.026)
PUP_RINGS = ROSETTE_RINGS[:5]
build_rosette(leaf_verts, leaf_faces, leaf_mats, leaf_smooths, PUP_CENTRE, 0.46, PUP_RINGS)

leaf_mesh = bpy.data.meshes.new("Succulent_Leaves")
leaf_mesh.from_pydata(leaf_verts, [], leaf_faces)
leaf_mesh.update()
for mat in (MAT_LEAF_DEEP, MAT_LEAF_SAGE, MAT_LEAF_BLUSH):
    leaf_mesh.materials.append(mat)
for poly, mat_index, smooth in zip(leaf_mesh.polygons, leaf_mats, leaf_smooths):
    poly.material_index = mat_index
    poly.use_smooth = smooth
bm = bmesh.new()
bm.from_mesh(leaf_mesh)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(leaf_mesh)
bm.free()
leaf_mesh.update()
add_succulent_object("Succulent_Leaves", leaf_mesh)

# Top-dressing pebbles around the rosettes.
rng = random.Random(20261220)
pebble_verts, pebble_faces, pebble_mats, pebble_smooths = [], [], [], []
PUP_VEC = Vector((PUP_CENTRE[0], PUP_CENTRE[1]))
pebble_spots = [
    (-0.030, -0.022, 0.0040, 0), (-0.012, -0.036, 0.0032, 1), (0.016, -0.034, 0.0044, 0),
    (-0.038, 0.008, 0.0034, 0), (-0.028, 0.030, 0.0042, 1), (0.008, 0.037, 0.0036, 0),
    (0.034, -0.012, 0.0030, 1), (-0.004, 0.022, 0.0028, 0), (0.020, 0.008, 0.0026, 0),
]
for px, py, radius, mat_index in pebble_spots:
    centre = Vector((px, py, soil_height(px, py) + radius * 0.35))
    spin = rng.uniform(0.0, math.tau)
    squash = rng.uniform(0.58, 0.78)
    stretch = rng.uniform(0.88, 1.18)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    rot = Matrix.Rotation(spin, 4, "Z")
    for vert in bm.verts:
        p = Vector((vert.co.x * stretch, vert.co.y / stretch, vert.co.z * squash)) * radius
        vert.co = rot @ p + centre
    bm.verts.ensure_lookup_table()
    base = len(pebble_verts)
    for vert in bm.verts:
        pebble_verts.append(tuple(vert.co))
    for face in bm.faces:
        pebble_faces.append(tuple(base + v.index for v in face.verts))
        pebble_mats.append(mat_index)
        pebble_smooths.append(True)
    bm.free()

pebble_mesh = bpy.data.meshes.new("Succulent_Pebbles")
pebble_mesh.from_pydata(pebble_verts, [], pebble_faces)
pebble_mesh.update()
for mat in (MAT_PEBBLE_LIGHT, MAT_PEBBLE_DARK):
    pebble_mesh.materials.append(mat)
for poly, mat_index, smooth in zip(pebble_mesh.polygons, pebble_mats, pebble_smooths):
    poly.material_index = mat_index
    poly.use_smooth = smooth
bm = bmesh.new()
bm.from_mesh(pebble_mesh)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(pebble_mesh)
bm.free()
pebble_mesh.update()
add_succulent_object("Succulent_Pebbles", pebble_mesh)


# ----------------------------------------------------------------------------- studio
MAT_BACKDROP = principled("Studio_WarmPlaster", srgb(160, 146, 129), 0.9, specular=0.25)
_bd_nt = MAT_BACKDROP.node_tree
_bd_bsdf = next(n for n in _bd_nt.nodes if n.type == "BSDF_PRINCIPLED")
_bd_noise = _bd_nt.nodes.new("ShaderNodeTexNoise")
_bd_noise.inputs["Scale"].default_value = 2.4
_bd_noise.inputs["Detail"].default_value = 5.0
_bd_noise.inputs["Roughness"].default_value = 0.6
_bd_ramp = _bd_nt.nodes.new("ShaderNodeValToRGB")
_bd_ramp.color_ramp.elements[0].position = 0.36
_bd_ramp.color_ramp.elements[0].color = srgb(146, 132, 116)
_bd_ramp.color_ramp.elements[1].position = 0.68
_bd_ramp.color_ramp.elements[1].color = srgb(178, 163, 145)
_bd_coords = _bd_nt.nodes.new("ShaderNodeTexCoord")
_bd_nt.links.new(_bd_coords.outputs["Object"], _bd_noise.inputs["Vector"])
_bd_nt.links.new(_bd_noise.outputs["Fac"], _bd_ramp.inputs["Fac"])
_bd_nt.links.new(_bd_ramp.outputs["Color"], _bd_bsdf.inputs["Base Color"])

SWEEP_FRONT_Y = -6.0
SWEEP_FLOOR_Y = 0.85
SWEEP_RADIUS = 0.70
SWEEP_TOP_Z = 3.8
SWEEP_HALF_WIDTH = 4.5


def build_sweep():
    profile = [(SWEEP_FRONT_Y, 0.0), (SWEEP_FLOOR_Y, 0.0)]
    for i in range(1, 21):
        angle = -math.pi * 0.5 + (math.pi * 0.5) * i / 20.0
        profile.append((SWEEP_FLOOR_Y + SWEEP_RADIUS * math.cos(angle), SWEEP_RADIUS + SWEEP_RADIUS * math.sin(angle)))
    profile.append((SWEEP_FLOOR_Y + SWEEP_RADIUS, SWEEP_TOP_Z))
    xs = [-SWEEP_HALF_WIDTH, -SWEEP_HALF_WIDTH * 0.5, 0.0, SWEEP_HALF_WIDTH * 0.5, SWEEP_HALF_WIDTH]
    verts, faces = [], []
    for x in xs:
        for y, z in profile:
            verts.append((x, y, z))
    n = len(profile)
    for i in range(len(xs) - 1):
        for j in range(n - 1):
            faces.append((i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j))
    mesh = bpy.data.meshes.new("Studio_Sweep")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(MAT_BACKDROP)
    for poly in mesh.polygons:
        poly.use_smooth = True
    return mesh


sweep = bpy.data.objects.new("Studio_Sweep", build_sweep())
C_STUDIO.objects.link(sweep)

world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.32, 0.29, 0.26, 1.0)
bg.inputs[1].default_value = 0.20
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    if size_y is not None:
        data.shape = "RECTANGLE"
        data.size = size
        data.size_y = size_y
    else:
        data.shape = "SQUARE"
        data.size = size
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return ob


add_area("Light_Key_Window", (-2.55, -3.30, 2.95), (-0.05, 0.0, 1.02), 2.3, 310.0,
         color=(1.0, 0.925, 0.83), size_y=2.0)
add_area("Light_Fill_Cool", (2.95, -2.75, 1.55), (0.0, 0.0, 1.00), 2.6, 88.0,
         color=(0.84, 0.91, 1.0))
add_area("Light_Top_Soft", (0.35, -1.55, 3.85), (0.0, 0.0, 1.15), 2.6, 135.0,
         color=(1.0, 0.965, 0.92), size_y=2.0)
add_area("Light_Rim_Warm", (2.15, 0.75, 2.95), (0.20, 0.0, 1.25), 0.85, 150.0,
         color=(1.0, 0.86, 0.70), size_y=1.7)
add_area("Light_Backdrop_Wash", (0.85, 0.95, 3.55), (0.20, 1.55, 1.55), 1.9, 92.0,
         color=(1.0, 0.90, 0.78))
add_area("Light_Rear_Softbox", (-1.95, 3.30, 2.65), (0.0, 0.15, 1.00), 2.0, 140.0,
         color=(1.0, 0.94, 0.86))
for ob in C_STUDIO.objects:
    if ob.type == "LIGHT":
        ob.visible_camera = False

# ----------------------------------------------------------------------------- cameras
CAMERAS = {}


def add_camera(name, loc, target, lens, res, ortho_scale=None, exposure=0.0):
    data = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    data.sensor_fit = "VERTICAL"
    data.sensor_height = 24.0
    data.lens = lens
    data.clip_start = 0.05
    data.clip_end = 80.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


# Hero: 4:5 portrait, right-front three-quarter view with the top shelf in clear sight.
add_camera("Cam_Hero", (2.42, -5.35, 2.02), (0.0, 0.0, 0.90), 62.0, (1200, 1500), exposure=0.0)
# Detail: close-up of the succulent and the top-shelf books.
add_camera("Cam_Detail", (1.12, -1.52, 1.79), (0.185, -0.015, 1.535), 80.0, (1600, 1000), exposure=0.0)
# Elevation: near-front orthographic view documenting the four evenly spaced shelves.
add_camera("Cam_Elevation", (0.0, -8.0, 1.42), (0.0, 0.0, 0.88), 70.0, (1000, 1400), ortho_scale=2.04, exposure=0.0)
# Back: three-quarter rear view of the solid oak back panel.
add_camera("Cam_Back", (-2.35, 5.15, 1.98), (0.0, 0.0, 0.90), 62.0, (1200, 1500), exposure=0.0)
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
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 2
scene.cycles.transparent_max_bounces = 4
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = 1200
scene.render.resolution_y = 1500
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- report + save
bpy.context.view_layer.update()
print("SHELF LAYOUT")
print("  interior clear height (m):", round(CLEAR_H, 4))
print("  shelf pitch (m):", round(SHELF_PITCH, 4))
print("  shelf surfaces z (m):", [round(v, 4) for v in SHELF_SURFACES])
print("  ceilings z (m):", [round(v, 4) for v in CEILINGS])
print("  bay extents x (m):", {k: [round(v, 3) for v in val] for k, val in BAY_EXTENTS.items()})
print("  stack extents (x0,x1,y0,y1,z0,z1):", [round(v, 4) for v in STACK_EXTENTS])
print("BOOKS", len(BOOKS))
from collections import Counter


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


print("  poses:", dict(Counter(b["pose"] for b in BOOKS)))
print("  per bay:", dict(Counter(b["bay"] for b in BOOKS)))
print("SUCCULENT objects:", [(o.name, len(o.data.polygons)) for o in SUCCULENT_OBJECTS])
print("BookshelfSetup objects:", len(C_SETUP.objects))

# Cheap in-build sanity pass on oriented book bounds.
for book in BOOKS:
    spec = book["spec"]
    t, h, d = spec["t"], spec["h"], spec["d"]
    corners = []
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            for sz in (-0.5, 0.5):
                corners.append(book["matrix"] @ Vector((sx * t, sy * d, sz * h)))
    min_x = min(c.x for c in corners)
    max_x = max(c.x for c in corners)
    min_y = min(c.y for c in corners)
    max_y = max(c.y for c in corners)
    min_z = min(c.z for c in corners)
    max_z = max(c.z for c in corners)
    assert min_x > -SIDE_INNER_X and max_x < SIDE_INNER_X, (book["name"], min_x, max_x)
    assert min_y > SHELF_FRONT_Y and max_y < SHELF_BACK_Y, (book["name"], min_y, max_y)
    assert max_z < CEILINGS[book["bay"]], (book["name"], max_z, CEILINGS[book["bay"]])
    if book["pose"] != "flat":
        assert abs(min_z - (SHELF_SURFACES[book["bay"]] + REST_GAP)) < 1e-5, book["name"]

blend_path = os.path.join(ROOT, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)
print("BUILD DONE")
