"""Stage 4b: thatched beach bar 'Tide & Palms' built from Poly Haven wood, bamboo and reed textures."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import (  # noqa: E402
    BLEND_PATH, ensure_collection, make_uv_material, new_node, principled, sand_height,
    select_only, apply_modifier, smooth_mesh,
)
from instancing import instance, proto_map  # noqa: E402

PALAPA_X, PALAPA_Y = -6.2, 2.4
PALAPA_ROT = math.radians(10.0)
W, D = 5.8, 3.8          # deck
ROOF_W, ROOF_D = 6.9, 5.1
EAVE_Z, APEX_Z = 2.95, 5.25
FONT_PATH = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"


def load_manifest_maps(tex_id):
    import json
    from common import ASSETS
    manifest = json.loads((ASSETS / "manifest.json").read_text())
    for entry in manifest["textures"]:
        if entry["id"] == tex_id:
            return entry["maps"]
    raise KeyError(tex_id)


def move_col(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def finish(obj, name, mat, col, root=None, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, uv_mul=None, smooth=False, shade_angle=None):
    obj.name = name
    if obj.data:
        obj.data.name = name + "_Mesh"
    move_col(obj, col)
    if obj.data and mat is not None:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    if uv_mul and obj.type == "MESH" and obj.data.uv_layers.active:
        for l in obj.data.uv_layers.active.data:
            l.uv.x *= uv_mul[0]
            l.uv.y *= uv_mul[1]
    if obj.type == "MESH":
        obj.location = loc
        obj.rotation_euler = rot
    else:
        obj.location = loc
        obj.rotation_euler = rot
    if bevel > 0:
        mod = obj.modifiers.new("Soft_Edges", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(35)
        apply_modifier(obj, mod.name)
    if smooth and obj.type == "MESH":
        smooth_mesh(obj, shade_angle)
    if root is not None:
        obj.parent = root
    return obj


def add_box(name, size, loc, mat, col, root=None, rot=(0, 0, 0), bevel=0.02, uv_mul=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    obj = bpy.context.object
    obj.scale = size
    select_only(obj)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, name, mat, col, root, loc, rot, bevel, uv_mul)


def add_cyl(name, radius, depth, loc, mat, col, root=None, rot=(0, 0, 0), verts=18, bevel=0.012, uv_mul=None, smooth=True):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth)
    obj = bpy.context.object
    return finish(obj, name, mat, col, root, loc, rot, bevel, uv_mul, smooth=smooth, shade_angle=None)


def add_ico(name, radius, loc, mat, col, root=None, subdiv=2, scale=(1, 1, 1), smooth=True):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=radius)
    obj = bpy.context.object
    obj.scale = scale
    select_only(obj)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, name, mat, col, root, loc, smooth=smooth)


def add_beam(name, p1, p2, width, mat, col, root=None, bevel=0.012, uv_mul=None):
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    obj = bpy.context.object
    obj.scale = (width, width, d.length)
    select_only(obj)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    obj.location = (p1 + p2) * 0.5
    finish(obj, name, mat, col, root, tuple(obj.location), tuple(obj.rotation_euler), bevel, uv_mul)
    if root is not None:
        obj.parent = root
        # parent after assigning world-local transform; root sits at the palapa origin
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.location = (p1 + p2) * 0.5
        obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return obj


def add_torus(name, major, minor, loc, mat, col, root=None, rot=(0, 0, 0), major_segments=24, minor_segments=8):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, major_segments=major_segments, minor_segments=minor_segments)
    obj = bpy.context.object
    return finish(obj, name, mat, col, root, loc, rot, 0.0, None, smooth=True)


def add_curve(name, pts, radius, mat, col, root=None):
    cu = bpy.data.curves.new(name + "_Curve", type="CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 2
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p[0], p[1], p[2], 1.0)
    obj = bpy.data.objects.new(name, cu)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    if root is not None:
        obj.parent = root
    return obj


def perimeter(hw, hd, n):
    pts = []
    W2, D2 = 2 * hw, 2 * hd
    for i in range(n):
        pts.append((-hw + W2 * i / n, -hd))
    for i in range(n):
        pts.append((hw, -hd + D2 * i / n))
    for i in range(n):
        pts.append((hw - W2 * i / n, hd))
    for i in range(n):
        pts.append((-hw, hd - D2 * i / n))
    return pts


def build_materials():
    mats = {}
    mats["wood"] = make_uv_material("PH_BrownPlanks09_Deck", "brown_planks_09", load_manifest_maps("brown_planks_09"),
                                    tile=(1, 1, 1), bump_strength=0.9, value=1.08, saturation=0.9)
    mats["wood_dark"] = make_uv_material("PH_BrownPlanks09_Dark", "brown_planks_09", load_manifest_maps("brown_planks_09"),
                                         tile=(1, 1, 1), bump_strength=0.9, value=0.62, saturation=0.88)
    mats["bamboo_post"] = make_uv_material("PH_BambooWall_Posts", "bamboo_wall", load_manifest_maps("bamboo_wall"),
                                           tile=(0.22, 1.7, 1.0), bump_strength=0.9, value=1.08, saturation=0.95)
    mats["bamboo_front"] = make_uv_material("PH_BambooWall_BarFront", "bamboo_wall", load_manifest_maps("bamboo_wall"),
                                            tile=(0.16, 1.3, 1.0), bump_strength=0.9, value=1.05, saturation=0.96)
    mats["bamboo_wall"] = make_uv_material("PH_BambooWall_Backdrop", "bamboo_wall", load_manifest_maps("bamboo_wall"),
                                           tile=(1.0, 1.0, 1.0), bump_strength=0.9, value=0.9, saturation=0.95)
    mats["reed"] = make_uv_material("PH_ReedRoof04_Thatch", "reed_roof_04", load_manifest_maps("reed_roof_04"),
                                    tile=(1, 1, 1), bump_strength=1.25, value=0.96, saturation=0.92)
    mats["reed_dark"] = make_uv_material("PH_ReedRoof04_Eave", "reed_roof_04", load_manifest_maps("reed_roof_04"),
                                         tile=(1, 1, 1), bump_strength=1.2, value=0.72, saturation=0.95)

    # painted sign board — deep lagoon teal
    m = bpy.data.materials.new("Palapa_Sign_Teal")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (0.008, 0.070, 0.075, 1)
    b.inputs["Roughness"].default_value = 0.42
    b.inputs["Coat Weight"].default_value = 0.25
    mats["sign"] = m

    # warm painted lettering with a soft self-lit glow so it reads under the thatch
    m = bpy.data.materials.new("Palapa_Sign_CreamGold")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (0.96, 0.72, 0.36, 1)
    b.inputs["Roughness"].default_value = 0.32
    b.inputs["Metallic"].default_value = 0.25
    b.inputs["Emission Color"].default_value = (1.0, 0.62, 0.26, 1)
    b.inputs["Emission Strength"].default_value = 1.7
    mats["gold"] = m

    m = bpy.data.materials.new("Palapa_HoneyTrim")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (0.50, 0.29, 0.10, 1)
    b.inputs["Roughness"].default_value = 0.46
    mats["trim"] = m

    m = bpy.data.materials.new("Palapa_Rope")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (0.38, 0.26, 0.13, 1)
    b.inputs["Roughness"].default_value = 0.85
    mats["rope"] = m

    m = bpy.data.materials.new("Palapa_Wire")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (0.035, 0.028, 0.02, 1)
    b.inputs["Roughness"].default_value = 0.5
    mats["wire"] = m

    m = bpy.data.materials.new("Palapa_Bulb_Warm")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (1.0, 0.38, 0.08, 1)
    b.inputs["Emission Color"].default_value = (1.0, 0.38, 0.08, 1)
    b.inputs["Emission Strength"].default_value = 16.0
    b.inputs["Roughness"].default_value = 0.25
    mats["bulb"] = m

    m = bpy.data.materials.new("Palapa_Bulb_Cool")
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (1.0, 0.72, 0.38, 1)
    b.inputs["Emission Color"].default_value = (1.0, 0.72, 0.38, 1)
    b.inputs["Emission Strength"].default_value = 13.0
    mats["bulb_cool"] = m

    glass_specs = [
        ("Coral", (0.85, 0.18, 0.08)), ("Teal", (0.02, 0.50, 0.48)), ("Mango", (0.95, 0.52, 0.05)),
        ("Lime", (0.30, 0.62, 0.08)), ("Berry", (0.55, 0.05, 0.20)), ("SeaBlue", (0.04, 0.22, 0.65)),
        ("Clear", (0.86, 0.90, 0.86)),
    ]
    mats["glass"] = []
    for nm, col in glass_specs:
        gm = bpy.data.materials.new("Palapa_Bottle_" + nm)
        gm.use_nodes = True
        b = principled(gm.node_tree)
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Roughness"].default_value = 0.07
        b.inputs["Transmission Weight"].default_value = 0.55
        b.inputs["IOR"].default_value = 1.45
        b.inputs["Coat Weight"].default_value = 0.35
        mats["glass"].append(gm)
    return mats


def build_roof(col, root, mats):
    n = 14
    perim = perimeter(ROOF_W / 2, ROOF_D / 2, n)
    perim_n = len(perim)
    s_vals = (0.08, 0.16, 0.26, 0.38, 0.51, 0.65, 0.79, 0.90, 1.0)
    drop = APEX_Z - EAVE_Z
    verts, uvs, faces = [], [], []
    slope_len = math.sqrt((ROOF_W / 2) ** 2 + (ROOF_D / 2) ** 2 + drop ** 2)
    # apex
    verts.append((0.0, 0.0, APEX_Z)); uvs.append((0.5, 0.0))
    for s in s_vals:
        z = EAVE_Z + drop * ((1.0 - s) ** 1.28)
        for k, (px, py) in enumerate(perim):
            # tiny sag toward the eaves gives hand-thatched softness
            zz = z + 0.035 * math.sin(math.radians(360.0 * k / perim_n) * 7.0) * s
            verts.append((px * s, py * s, zz))
            uvs.append((k / perim_n * 5.0, s * slope_len / 2.0))
    # apex fan
    for k in range(perim_n):
        a = 1 + k
        b = 1 + (k + 1) % perim_n
        faces.append((0, a, b))
    # rings
    for r in range(len(s_vals) - 1):
        row0 = 1 + r * perim_n
        row1 = 1 + (r + 1) * perim_n
        for k in range(perim_n):
            a = row0 + k
            b = row0 + (k + 1) % perim_n
            faces.append((a, a + perim_n, b + perim_n, b))
    mesh = bpy.data.meshes.new("Palapa_ThatchRoof_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            uv.data[li].uv = uvs[mesh.loops[li].vertex_index]
    obj = bpy.data.objects.new("Palapa_ThatchRoof", mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["reed"])
    for p in mesh.polygons:
        p.use_smooth = True
    mod = obj.modifiers.new("Thatch_Thickness", "SOLIDIFY")
    mod.thickness = 0.22
    mod.offset = 0.0
    apply_modifier(obj, mod.name)
    obj.parent = root

    # ragged eave fringe
    f_perim = perimeter(ROOF_W / 2, ROOF_D / 2, 28)
    fn = len(f_perim)
    verts, faces = [], []
    rng = random.Random(7)
    jag = [rng.uniform(-0.11, 0.11) for _ in range(fn)]
    for ring, (scale, zdelta) in enumerate(((1.015, 0.05), (1.035, -0.12), (1.045, -0.36))):
        for k, (px, py) in enumerate(f_perim):
            zz = EAVE_Z + zdelta + (jag[k] if ring == 2 else jag[k] * 0.35)
            verts.append((px * scale, py * scale, zz))
    for ring in range(2):
        for k in range(fn):
            a = ring * fn + k
            b = ring * fn + (k + 1) % fn
            faces.append((a, a + fn, b + fn, b))
    fm = bpy.data.meshes.new("Palapa_EaveFringe_Mesh")
    fm.from_pydata(verts, [], faces)
    fm.update()
    fringe = bpy.data.objects.new("Palapa_EaveFringe", fm)
    col.objects.link(fringe)
    fringe.data.materials.append(mats["reed_dark"])
    for p in fm.polygons:
        p.use_smooth = True
    fmod = fringe.modifiers.new("Fringe_Thickness", "SOLIDIFY")
    fmod.thickness = 0.035
    apply_modifier(fringe, fmod.name)
    fringe.parent = root

    # thatch bundle at the apex
    add_cyl("Palapa_ApexBundle", 0.21, 0.42, (0, 0, APEX_Z + 0.02), mats["reed_dark"], col, root, verts=16, bevel=0.03)
    add_torus("Palapa_ApexRope_1", 0.215, 0.028, (0, 0, APEX_Z - 0.04), mats["rope"], col, root)
    add_torus("Palapa_ApexRope_2", 0.205, 0.028, (0, 0, APEX_Z + 0.12), mats["rope"], col, root)
    return obj, fringe


def build_bar(col, root, mats):
    # --- deck ---
    add_box("Palapa_Deck", (W, D, 0.16), (0, 0, -0.08), mats["wood"], col, root, bevel=0.035, uv_mul=(2.7, 1.7))
    # deck skirt beams
    add_box("Palapa_DeckSkirt_Front", (W + 0.06, 0.12, 0.17), (0, -D / 2 + 0.04, -0.17), mats["wood_dark"], col, root, bevel=0.025, uv_mul=(2.8, 0.3))
    add_box("Palapa_DeckSkirt_Back", (W + 0.06, 0.12, 0.17), (0, D / 2 - 0.04, -0.17), mats["wood_dark"], col, root, bevel=0.025, uv_mul=(2.8, 0.3))
    for i, x in enumerate((-2.97, 2.97)):
        add_box(f"Palapa_DeckSkirt_Side{i}", (0.12, D, 0.17), (x, 0, -0.17), mats["wood_dark"], col, root, bevel=0.025, uv_mul=(1.9, 0.3))
    # stilts under deck, reaching below the sloping sand
    for i, (x, y) in enumerate(((-2.65, -1.65), (0.0, -1.65), (2.65, -1.65), (-2.65, 1.65), (0.0, 1.65), (2.65, 1.65))):
        add_box(f"Palapa_DeckStilt_{i}", (0.16, 0.16, 1.5), (x, y, -0.90), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(0.25, 1.8))
    # two front steps
    add_box("Palapa_StepTop", (1.7, 0.44, 0.09), (0.85, -2.12, -0.23), mats["wood"], col, root, bevel=0.025, uv_mul=(0.8, 0.3))
    add_box("Palapa_StepLow", (1.7, 0.44, 0.09), (0.85, -2.52, -0.42), mats["wood"], col, root, bevel=0.025, uv_mul=(0.8, 0.3))

    # --- structural bamboo posts ---
    post_xy = [(-2.63, -1.62), (2.63, -1.62), (-2.63, 1.62), (2.63, 1.62), (0.82, -1.62)]
    for i, (x, y) in enumerate(post_xy):
        add_cyl(f"Palapa_Post_{i}", 0.105, EAVE_Z + 0.08, (x, y, EAVE_Z / 2), mats["bamboo_post"], col, root,
                verts=20, bevel=0.018, uv_mul=(1.0, 1.2))
        for j, z in enumerate((0.08, 1.42, 2.74)):
            add_torus(f"Palapa_PostRope_{i}_{j}", 0.108, 0.024, (x, y, z + 0.03 * (i % 2)), mats["rope"], col, root)

    # tie beams and rafters under the roof
    add_box("Palapa_TieBeam_Front", (5.5, 0.11, 0.13), (0, -1.62, EAVE_Z - 0.08), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(2.4, 0.18))
    add_box("Palapa_TieBeam_Back", (5.5, 0.11, 0.13), (0, 1.62, EAVE_Z - 0.08), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(2.4, 0.18))
    add_box("Palapa_TieBeam_Left", (0.11, 3.4, 0.13), (-2.63, 0, EAVE_Z - 0.08), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.5, 0.18))
    add_box("Palapa_TieBeam_Right", (0.11, 3.4, 0.13), (2.63, 0, EAVE_Z - 0.08), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.5, 0.18))
    apex_under = Vector((0, 0, APEX_Z - 0.50))
    for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        add_beam(f"Palapa_Rafter_{i}", (sx * 2.63, sy * 1.62, EAVE_Z - 0.02), apex_under, 0.10, mats["wood_dark"], col, root, bevel=0.015)
    add_cyl("Palapa_CenterKingPost", 0.085, 1.9, (0, 0.0, EAVE_Z - 0.25), mats["bamboo_post"], col, root, verts=16, bevel=0.012, uv_mul=(1.0, 0.9))

    # --- bamboo bar front (local +X side, facing the deck's front edge) ---
    bx0, bx1 = 0.12, 2.56
    bar_center_x = (bx0 + bx1) / 2
    bar_front_y = -1.05
    rng = random.Random(19)
    npoles = 15
    for i in range(npoles):
        x = bx0 + (bx1 - bx0) * i / (npoles - 1)
        h = 1.02 + rng.uniform(-0.015, 0.02)
        add_cyl(f"Palapa_BarPole_{i}", 0.061 + rng.uniform(-0.004, 0.005), h, (x, bar_front_y, h / 2 + 0.02),
                mats["bamboo_front"], col, root, verts=14, bevel=0.01)
        # dark node rings on every other culm
        if i % 2 == 0:
            add_torus(f"Palapa_BarNode_{i}", 0.063, 0.012, (x, bar_front_y, 0.43 + rng.uniform(-0.06, 0.06)), mats["rope"], col, root, major_segments=16, minor_segments=6)
    # side panel of the bar on its left end
    for i in range(4):
        y = bar_front_y + 0.08 + i * 0.17
        add_cyl(f"Palapa_BarSidePole_{i}", 0.058, 1.0, (bx0 - 0.04, y, 0.52), mats["bamboo_front"], col, root, verts=14, bevel=0.01)
    # rails and thick slab counter
    add_box("Palapa_BarRailBottom", (bx1 - bx0 + 0.22, 0.10, 0.08), (bar_center_x, bar_front_y, 0.055), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.1, 0.15))
    add_box("Palapa_BarRailTop", (bx1 - bx0 + 0.22, 0.11, 0.085), (bar_center_x, bar_front_y, 1.02), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.1, 0.15))
    add_box("Palapa_BarCounter", (bx1 - bx0 + 0.42, 0.80, 0.085), (bar_center_x, -0.72, 1.105), mats["wood"], col, root, bevel=0.035, uv_mul=(1.3, 0.5))
    add_box("Palapa_BarBackPanel", (bx1 - bx0 + 0.10, 0.12, 0.80), (bar_center_x, -0.42, 0.55), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.2, 0.5))

    # --- back-bar: bamboo mat wall, two shelves, bottles ---
    add_box("Palapa_BackWall", (3.1, 0.07, 2.38), (1.28, 1.48, 1.21), mats["bamboo_wall"], col, root, bevel=0.01, uv_mul=(1.05, 1.0))
    add_box("Palapa_BackWallFrame_L", (0.10, 0.11, 2.42), (-0.29, 1.45, 1.21), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(0.15, 1.4))
    add_box("Palapa_BackWallFrame_R", (0.10, 0.11, 2.42), (2.85, 1.45, 1.21), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(0.15, 1.4))
    add_box("Palapa_BackWallFrame_T", (3.24, 0.11, 0.10), (1.28, 1.45, 2.39), mats["wood_dark"], col, root, bevel=0.02, uv_mul=(1.5, 0.15))
    for j, z in enumerate((1.25, 1.80)):
        add_box(f"Palapa_BackShelf_{j}", (2.82, 0.34, 0.055), (1.28, 1.25, z), mats["wood"], col, root, bevel=0.018, uv_mul=(1.4, 0.2))
        add_box(f"Palapa_BackShelfBracket_{j}", (2.82, 0.07, 0.08), (1.28, 1.38, z - 0.06), mats["wood_dark"], col, root, bevel=0.015, uv_mul=(1.4, 0.12))

    rng = random.Random(31)
    bottle_specs = []
    for shelf_i, z in enumerate((1.25, 1.80)):
        n = 6 if shelf_i == 0 else 5
        for b in range(n):
            x = 0.10 + (2.38 * b / (n - 1)) + rng.uniform(-0.05, 0.05) + 0.02
            r = rng.uniform(0.045, 0.065)
            h = rng.uniform(0.26, 0.40)
            y = 1.19 + rng.uniform(-0.04, 0.04)
            mat_g = mats["glass"][rng.randrange(len(mats["glass"]))]
            add_cyl(f"Palapa_Bottle_{shelf_i}_{b}", r, h, (x, y, z + 0.028 + h / 2), mat_g, col, root, verts=14, bevel=0.012)
            add_cyl(f"Palapa_BottleNeck_{shelf_i}_{b}", r * 0.38, h * 0.36, (x, y, z + 0.028 + h + h * 0.15), mat_g, col, root, verts=10, bevel=0.005)
            add_cyl(f"Palapa_BottleCap_{shelf_i}_{b}", r * 0.42, 0.035, (x, y, z + 0.028 + h + h * 0.34), mats["rope"], col, root, verts=10, bevel=0.008)
            bottle_specs.append((x, y, h, r))

    # --- three wooden bar stools in front of the bar ---
    for s_i, sx in enumerate((0.40, 1.32, 2.24)):
        sy = -1.45
        seat_z = 0.66
        add_cyl(f"Palapa_StoolSeat_{s_i}", 0.215, 0.065, (sx, sy, seat_z), mats["wood"], col, root, verts=24, bevel=0.025, uv_mul=(0.5, 0.5))
        add_torus(f"Palapa_StoolRim_{s_i}", 0.205, 0.022, (sx, sy, seat_z - 0.035), mats["wood_dark"], col, root, major_segments=24)
        for leg in range(3):
            a = math.radians(90 + leg * 120 + s_i * 15)
            p_top = (sx + 0.13 * math.cos(a), sy + 0.13 * math.sin(a), seat_z - 0.05)
            p_bot = (sx + 0.21 * math.cos(a), sy + 0.21 * math.sin(a), 0.01)
            add_beam(f"Palapa_StoolLeg_{s_i}_{leg}", p_bot, p_top, 0.042, mats["wood_dark"], col, root, bevel=0.008)
        add_torus(f"Palapa_StoolRing_{s_i}", 0.17, 0.017, (sx, sy, 0.25), mats["wood_dark"], col, root, major_segments=24)

    # --- hanging 'TIDE & PALMS' sign ---
    sign_c = Vector((1.80, -2.02, 2.30))
    sign_rot_x = math.radians(-7.0)
    add_box("Palapa_SignBoard", (2.72, 0.065, 0.50), tuple(sign_c), mats["sign"], col, root, rot=(sign_rot_x, 0, 0), bevel=0.035)
    # honey-wood frame
    frame_y_off = -0.045
    add_box("Palapa_SignFrame_T", (2.84, 0.085, 0.055), (sign_c.x, sign_c.y + frame_y_off, sign_c.z + 0.265), mats["trim"], col, root, rot=(sign_rot_x, 0, 0), bevel=0.02)
    add_box("Palapa_SignFrame_B", (2.84, 0.085, 0.055), (sign_c.x, sign_c.y + frame_y_off - 0.04, sign_c.z - 0.265), mats["trim"], col, root, rot=(sign_rot_x, 0, 0), bevel=0.02)
    for i, dx in enumerate((-1.39, 1.39)):
        add_box(f"Palapa_SignFrame_{i}", (0.055, 0.085, 0.58), (sign_c.x + dx, sign_c.y + frame_y_off, sign_c.z), mats["trim"], col, root, rot=(sign_rot_x, 0, 0), bevel=0.018)
    # lettering
    font = bpy.data.fonts.load(FONT_PATH, check_existing=True)
    cu = bpy.data.curves.new("Palapa_SignText_Curve", type="FONT")
    cu.body = "TIDE & PALMS"
    cu.font = font
    cu.size = 0.325
    cu.extrude = 0.022
    cu.bevel_depth = 0.003
    cu.bevel_resolution = 1
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.space_character = 1.12
    txt = bpy.data.objects.new("Palapa_SignText", cu)
    col.objects.link(txt)
    txt.location = (sign_c.x, sign_c.y - 0.06, sign_c.z - 0.025)
    txt.rotation_euler = (math.radians(90.0) + sign_rot_x, 0, 0)
    txt.data.materials.append(mats["gold"])
    select_only(txt)
    bpy.ops.object.convert(target="MESH")
    txt = bpy.context.object
    txt.name = "Palapa_SignText"
    txt.parent = root
    # little star ornaments flanking the name
    for i, dx in enumerate((-1.15, 1.15)):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.045)
        star = bpy.context.object
        finish(star, f"Palapa_SignStar_{i}", mats["gold"], col, root, (sign_c.x + dx * 1.08, sign_c.y - 0.06, sign_c.z - 0.02), smooth=False)
    # thin hanging cords from the tie beam to the board
    for i, dx in enumerate((-0.92, 0.92)):
        add_cyl(f"Palapa_SignHanger_{i}", 0.009, 0.48, (sign_c.x + dx, sign_c.y + 0.08, sign_c.z + 0.47), mats["rope"], col, root, verts=8, bevel=0.0)

    # --- string lights across the front eave in two soft swags ---
    anchors = [(-2.55, -1.82, 2.86), (0.0, -1.92, 2.86), (2.55, -1.82, 2.86)]
    bulb_i = 0
    for swag in range(2):
        a, b = Vector(anchors[swag]), Vector(anchors[swag + 1])
        pts = []
        for i in range(21):
            u = i / 20.0
            p = a.lerp(b, u)
            p.z -= 0.37 * (1.0 - (2 * u - 1) ** 2)
            pts.append(tuple(p))
        add_curve(f"Palapa_LightWire_{swag}", pts, 0.008, mats["wire"], col, root)
        for i in range(1, 7):
            u = i / 7.0
            p = a.lerp(b, u)
            p.z -= 0.37 * (1.0 - (2 * u - 1) ** 2) + 0.085
            mat_b = mats["bulb"] if (bulb_i % 3 != 1) else mats["bulb_cool"]
            add_ico(f"Palapa_LightBulb_{bulb_i}", 0.064, tuple(p), mat_b, col, root, subdiv=2, scale=(1, 1, 1.18))
            add_cyl(f"Palapa_LightCap_{bulb_i}", 0.034, 0.07, (p.x, p.y, p.z + 0.085), mats["wire"], col, root, verts=10, bevel=0.006)
            bulb_i += 1
    # anchor clips at the ends
    for i, a in enumerate(anchors):
        add_torus(f"Palapa_LightClip_{i}", 0.036, 0.011, (a[0], a[1], a[2]), mats["wire"], col, root, rot=(math.radians(90), 0, 0), major_segments=12, minor_segments=6)

    # warm practical lights inside the bar
    for nm, loc, energy, color in (
        ("Palapa_WarmFill_A", (1.15, -0.45, 2.25), 85, (1.0, 0.60, 0.32)),
        ("Palapa_WarmFill_B", (-1.15, -1.05, 2.35), 55, (1.0, 0.62, 0.35)),
    ):
        ld = bpy.data.lights.new(nm, "POINT")
        ld.energy = energy
        ld.color = color
        ld.shadow_soft_size = 0.35
        lo = bpy.data.objects.new(nm, ld)
        col.objects.link(lo)
        lo.parent = root
        lo.location = loc


def main():
    scene = bpy.context.scene
    palapa_col = ensure_collection("02_Palapa_Bar")
    for obj in list(palapa_col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    plant_col = ensure_collection("02b_Palapa_Plants")
    for obj in list(plant_col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    ground_z = sand_height(PALAPA_X, PALAPA_Y)
    z_deck = ground_z + 0.44
    root = bpy.data.objects.new("Palapa_Root", None)
    root.empty_display_type = "PLAIN_AXES"
    palapa_col.objects.link(root)
    root.location = (PALAPA_X, PALAPA_Y, z_deck)
    root.rotation_euler = (0, 0, PALAPA_ROT)
    print(f"PALAPA deck_top_z={z_deck:.2f} ground_z={ground_z:.2f}")

    mats = build_materials()
    build_roof(palapa_col, root, mats)
    build_bar(palapa_col, root, mats)

    # planting around the deck corners so the bar sits in the landscape
    protos = proto_map()
    rng = random.Random(77)
    accents = [
        ("calathea_orbifolia_01_a", -2.45, 0.35, 2.05, 15),
        ("fern_02_b", -3.15, 5.25, 2.35, 80),
        ("calathea_orbifolia_01_c", -9.05, 0.20, 2.05, 140),
        ("anthurium_botany_01_b", -9.80, 5.20, 2.2, 200),
        ("fern_02_c", -6.70, 6.05, 2.4, 260),
        ("shrub_04", -4.05, 6.20, 3.1, 310),
        ("shrub_04", -8.30, 1.15, 2.7, 50),
        ("calathea_orbifolia_01_b", -3.25, 7.25, 2.0, 35),
        ("fern_02_b", -3.75, 8.25, 2.15, 115),
        ("anthurium_botany_01_b", -4.55, 6.65, 1.9, 225),
        ("shrub_04", -2.95, 8.95, 3.0, 300),
        ("fern_02_c", -5.25, 6.25, 2.1, 170),
    ]
    for i, (proto, x, y, sc, deg) in enumerate(accents):
        z = sand_height(x, y) - 0.04
        instance(proto, (x, y, z), rot_z=math.radians(deg), scale=sc, col=plant_col,
                 name=f"PH_PalapaPlant_{i}", proto=protos, scale_xyz=(sc * 1.05, sc, sc * 0.92))

    scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE4B_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
