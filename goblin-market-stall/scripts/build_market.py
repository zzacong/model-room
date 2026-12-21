"""Procedural builder for Twilight Bazaar (goblin-market-stall).

Run:  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scripts/build_market.py

Builds the whole diorama from nothing: the 256 x 256 gradient palette atlas
and its two materials, the chamfered mortar slab with 116 individually bevelled
cobblestones, three striped market stalls, real collection-instance goods,
the hunched goblin merchant, the catenary lantern string with ten emissive
paper lanterns, the animated campfire, the market clutter, and the Studio
collection (twilight world, lights, three cameras, bloom compositor).
Saves scene.blend next to the scripts.
"""
from __future__ import annotations

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import market_spec as S  # noqa: E402
import market_kit as K  # noqa: E402

V = K.V
rng_global = random.Random(S.COBBLE_SEED)

# ===========================================================================
# Scene reset and collections
# ===========================================================================
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "TwilightBazaar"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.render.fps = S.FPS
scene.render.fps_base = 1.0
scene.frame_start = S.FRAME_START
scene.frame_end = S.FRAME_END
scene.frame_set(S.FRAME_START)

MAIN = scene.collection
for stale in list(bpy.data.collections):
    bpy.data.collections.remove(stale)


def new_coll(name, parent):
    c = bpy.data.collections.new(name)
    parent.children.link(c)
    return c


C_DIORAMA = new_coll("Diorama", MAIN)
C_BASE = new_coll("Base", C_DIORAMA)
C_STALLS = new_coll("Stalls", C_DIORAMA)
C_PROPS = new_coll("Props", C_DIORAMA)
C_GOBLIN = new_coll("Goblin", C_DIORAMA)
C_LANTERNS = new_coll("Lanterns", C_DIORAMA)
C_CAMPFIRE = new_coll("Campfire", C_DIORAMA)
C_GOODS = new_coll("Goods_Instances", C_DIORAMA)
C_LIGHTS = new_coll("Lights", C_DIORAMA)
C_STUDIO = new_coll("Studio", MAIN)
C_ASSETS = new_coll(S.GOODS_SOURCE_ROOT, MAIN)

# the asset source collections are excluded from the view layer: only their instances render
bpy.context.view_layer.update()
bpy.context.view_layer.layer_collection.children[S.GOODS_SOURCE_ROOT].exclude = True

# ===========================================================================
# Palette atlas, image, materials
# ===========================================================================
table = K.generate_atlas()
atlas_img = bpy.data.images.load(str(S.ATLAS_PNG))
atlas_img.name = S.ATLAS_IMAGE_NAME
atlas_img.colorspace_settings.name = "sRGB"
atlas_img.pack()
atlas_img.filepath = "//assets/palette_atlas.png"
MATS = K.create_materials(atlas_img, emission_strength=2.6)

# root empty: every diorama object is parented to it -> a single GLB root node
root = bpy.data.objects.new("Diorama", None)
root.empty_display_type = "PLAIN_AXES"
root.empty_display_size = 0.15
C_DIORAMA.objects.link(root)


def stall_world(spec, lx=0.0, ly=0.0, lz=0.0):
    return Vector((spec["x"] + lx, S.STALL_Y + ly, S.GROUND_Z + lz))


# ===========================================================================
# Base: chamfered dark mortar slab + individually bevelled cobblestones
# ===========================================================================
COBBLE_TONES = [
    ("cobble_grey", 3.0), ("cobble_slate", 2.2), ("cobble_sand", 2.0), ("cobble_rose", 1.5),
    ("cobble_blue", 1.6), ("cobble_moss", 1.0), ("cobble_dark", 0.9),
]


def build_base():
    mb = K.MeshBuilder("Base_Mortar")
    HX, HY = S.BASE_HALF_X, S.BASE_HALF_Y
    z0, z1, r = S.BASE_Z0, S.SLAB_TOP, S.COBBLE_RIM
    skirt = 0.032
    zh = z1 - r
    tx, ty = HX - r, HY - r
    # bottom, skirt top, chamfer top, top rectangles (CCW from above)
    def ring(hx, hy, z):
        return [V((-hx, -hy, z)), V((hx, -hy, z)), V((hx, hy, z)), V((-hx, hy, z))]
    r_bot, r_sk, r_hi, r_top = ring(HX, HY, z0), ring(HX, HY, z0 + skirt), ring(HX, HY, zh), ring(tx, ty, z1)
    names = ["front", "right", "back", "left"]
    for k in range(4):
        k2 = (k + 1) % 4
        mb.add([r_bot[k], r_bot[k2], r_sk[k2], r_sk[k]], "base_earth", group=None)            # dark foot skirt
        mb.add([r_sk[k], r_sk[k2], r_hi[k2], r_hi[k]], "base_trim", group=None)               # earth-brown side
        mb.add([r_hi[k], r_hi[k2], r_top[k2], r_top[k]], "base_trim", group=None)             # 45 deg chamfer
    mb.add(r_top, "mortar_dark", tone=1)                                                       # mortar bed
    mb.add(list(reversed(r_bot)), "base_earth", tone=0)                                        # underside
    return mb.finish(C_BASE, MATS, parent=root, props={"part": "base_slab", "size_x": 2.0, "size_y": 1.5})


def build_cobbles():
    rng = random.Random(S.COBBLE_SEED)
    rows = S.COBBLE_ROWS
    row_d = 2.0 * S.COBBLE_FIELD_Y / rows
    names = [n for n, _ in COBBLE_TONES]
    weights = [w for _, w in COBBLE_TONES]
    stones = []
    idx = 0
    for r in range(rows):
        n = S.COBBLE_COLS_EVEN if r % 2 == 0 else S.COBBLE_COLS_ODD
        cell_w = 2.0 * S.COBBLE_FIELD_X / n
        ycen = -S.COBBLE_FIELD_Y + (r + 0.5) * row_d
        for c in range(n):
            idx += 1
            xcen = -S.COBBLE_FIELD_X + (c + 0.5) * cell_w
            gap_x = rng.uniform(0.028, 0.042)
            gap_y = rng.uniform(0.028, 0.042)
            w = cell_w - gap_x
            d = row_d - gap_y
            h = rng.uniform(S.COBBLE_H_MIN, S.COBBLE_H_MAX)
            jx = rng.uniform(-0.0045, 0.0045)
            jy = rng.uniform(-0.004, 0.004)
            rz = rng.uniform(-3.2, 3.2)
            sw = rng.choices(names, weights=weights, k=1)[0]
            stones.append((idx, xcen + jx, ycen + jy, w, d, h, rz, sw))

    info = []
    for idx, x, y, w, d, h, rz, sw in stones:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x *= w
            v.co.y *= d
            v.co.z = (v.co.z + 0.5) * h  # z from 0 (on mortar) to h
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(0.0105, h * 0.42, w * 0.16, d * 0.16),
                        offset_type="OFFSET", segments=1, profile=0.5, affect="EDGES", clamp_overlap=True)
        bm.normal_update()
        faces = []
        # local face order is deterministic; swatch/tone chosen from face normal
        for f in bm.faces:
            n = f.normal
            if n.z > 0.94:
                tone = 2
            elif n.z < -0.6:
                tone = 0
            else:
                score = -0.30 * n.x - 0.45 * n.y + 0.84 * n.z
                tone = 2 if score >= 0.42 else (0 if score <= -0.16 else 1)
            pts = [Vector(v.co) for v in f.verts]
            faces.append({"pts": pts, "swatch": sw, "tone": tone, "mat": 0, "group": None})
        bm.free()
        name = f"Cobble_{idx:03d}"
        obj = K.create_mesh_object(name, faces, C_BASE, MATS, location=(x, y, S.SLAB_TOP), rot_z=rz, parent=root,
                                   props={"part": "cobble", "index": idx, "height": round(h, 6), "swatch": sw})
        info.append({"index": idx, "height": h, "x": x, "y": y, "w": w, "d": d, "rot": rz, "swatch": sw})
    return info


# ===========================================================================
# Stalls
# ===========================================================================
def stripe_swatches(spec, k):
    """Return (light swatch, dark swatch) of stripe k."""
    if k % 2 == 0:
        return spec["col_a"], spec["dark_a"]
    return spec["col_b"], spec["dark_b"]


def add_sign(mb, kind):
    """Hanging shield plaque on the awning valance front, local x=0, y=-0.345."""
    y = -0.347
    zc = 0.748
    outer = [(-0.058, 0.804), (0.058, 0.804), (0.058, zc - 0.012), (0.0, 0.690), (-0.058, zc - 0.012)]
    def pent(pts, yy, sw, tone):
        mb.add([(x, yy, z) for x, z in pts], sw, tone, outward_center=(0.0, 0.0, zc))
    # plaque front (faces -Y) + rim sides
    pent(outer, y, "wood_light", 2)
    inner = [(-0.044, 0.790), (0.044, 0.790), (0.044, zc - 0.008), (0.0, 0.706), (-0.044, zc - 0.008)]
    pent(inner, y - 0.004, "wood_deep", 1)
    # dangling strings up to the roof front edge
    for sx in (-0.036, 0.036):
        mb.beam((sx, y + 0.004, 0.802), (sx, y + 0.018, 0.836), 0.008, 0.008, "rope_twine")
    ye = y - 0.010
    if kind == "flask":
        mb.ellipsoid((0.0, ye, 0.752), (0.021, 0.006, 0.022), segs=6, rings=2, swatch="emit_potion_cyan", tone=2)
        mb.box((0.0, ye, 0.775), (0.011, 0.008, 0.016), "glass_pale", tone=2)
        mb.box((0.0, ye, 0.786), (0.014, 0.010, 0.008), "cork", tone=1)
    elif kind == "apple":
        mb.ellipsoid((0.0, ye, 0.752), (0.024, 0.006, 0.023), segs=7, rings=2, swatch="apple_red", tone=2)
        mb.beam((0.0, ye, 0.772), (0.005, ye, 0.790), 0.007, 0.006, "bark_dark")
        mb.diamond((0.004, ye, 0.780), (0.028, ye, 0.792), 0.010, "leaf_green", sides=4)
    else:
        for sgn in (-1, 1):
            mb.beam((-0.030 * sgn, ye, 0.728), (0.030 * sgn, ye, 0.782), 0.008, 0.006, "steel_bright", up=(0, 1, 0), tone=2)
            mb.beam((0.020 * sgn, ye - 0.002, 0.736), (0.036 * sgn, ye - 0.002, 0.722), 0.009, 0.008, "trim_gold", up=(0, 1, 0), tone=2)
            mb.beam((-0.036 * sgn, ye - 0.002, 0.722), (-0.021 * sgn, ye - 0.002, 0.738), 0.010, 0.009, "grip_red", up=(0, 1, 0), tone=1)


def build_stall(spec):
    mb = K.MeshBuilder(spec["key"])
    post = 0.038
    # ---- posts ------------------------------------------------------------
    for sx in (-1, 1):
        fx = sx * 0.235
        mb.box((fx, -0.24, 0.395), (post, post, 0.79), "wood_dark", face_swatches={"front": "wood_mid"})
        mb.box((fx, 0.24, 0.47), (post, post, 0.94), "wood_dark", face_swatches={"back": "wood_mid", "front": "wood_mid"})
        # stone foot under each post
        mb.box((fx, -0.24, 0.022), (0.06, 0.06, 0.044), "stone_mid")
        mb.box((fx, 0.24, 0.022), (0.06, 0.06, 0.044), "stone_mid")
        # side rail under the shelf
        mb.box((fx, 0.0, 0.60), (0.03, 0.48, 0.03), "wood_mid")
        # rafter along the roof slope
        mb.beam((fx, -0.275, 0.775), (fx, 0.27, 0.922), 0.032, 0.03, "wood_dark")
    # ---- counter ----------------------------------------------------------
    mb.box((0.0, -0.03, 0.22), (0.49, 0.36, 0.34), "wood_dark")
    mb.box((0.0, -0.03, 0.03), (0.51, 0.37, 0.06), "wood_deep", face_swatches={"front": "wood_deep", "top": "wood_dark"})
    for k, zc in enumerate((0.115, 0.215, 0.315)):
        sw = ("wood_plank", "wood_light", "wood_plank")[k]
        mb.box((0.0, -0.214, zc), (0.468, 0.012, 0.082), sw, face_swatches={"front": sw, "top": "wood_pale" if k == 1 else sw, "bottom": "wood_dark"})
    for sx in (-1, 1):
        mb.box((sx * 0.252, -0.03, 0.222), (0.014, 0.345, 0.31), "wood_mid")
    # counter top: overhanging slab with a lighter work surface
    mb.box((0.0, -0.03, 0.4025), (0.55, 0.41, 0.035), "wood_red",
           face_swatches={"top": "wood_plank", "front": "wood_mid", "back": "wood_dark", "left": "wood_mid", "right": "wood_mid"},
           face_tones={"top": 1})
    # ---- back panel and shelf --------------------------------------------
    mb.box((0.0, 0.248, 0.665), (0.468, 0.016, 0.50), "wood_dark", face_swatches={"front": "wood_grey"})
    for bx in (-0.17, 0.0, 0.17):
        mb.box((bx, 0.237, 0.665), (0.022, 0.01, 0.495), "wood_mid", face_swatches={"front": "wood_mid"})
    mb.box((0.0, 0.18, 0.6125), (0.47, 0.13, 0.025), "wood_light", face_swatches={"top": "wood_plank", "front": "wood_pale"})
    for bx in (-0.185, 0.185):
        mb.beam((bx, 0.235, 0.555), (bx, 0.125, 0.60), 0.024, 0.022, "wood_mid")
    # ---- roof beams -------------------------------------------------------
    mb.box((0.0, -0.30, 0.768), (0.56, 0.034, 0.036), "wood_dark", face_swatches={"front": "wood_mid", "bottom": "wood_deep"})
    mb.box((0.0, 0.27, 0.918), (0.56, 0.034, 0.036), "wood_dark", face_swatches={"back": "wood_mid", "bottom": "wood_deep"})
    # ---- striped awning ---------------------------------------------------
    n = spec["stripes"]
    x0, x1 = -S.STALL_ROOF_HALF_W, S.STALL_ROOF_HALF_W
    sw_w = (x1 - x0) / n
    yF, yB = S.STALL_ROOF_FRONT_Y, S.STALL_ROOF_BACK_Y
    zF, zB = S.STALL_ROOF_FRONT_Z, S.STALL_ROOF_BACK_Z
    t = S.STALL_ROOF_THICK
    for k in range(n):
        xa, xb = x0 + k * sw_w, x0 + (k + 1) * sw_w
        xm = (xa + xb) / 2.0
        col, dark = stripe_swatches(spec, k)
        # top cloth (sloping up toward the back)
        mb.quad((xa, yF, zF), (xb, yF, zF), (xb, yB, zB), (xa, yB, zB), col, tone=2)
        # underside cloth
        mb.quad((xa, yB, zB - t), (xb, yB, zB - t), (xb, yF, zF - t), (xa, yF, zF - t), dark, tone=1)
        # front and back thickness strips
        mb.quad((xa, yF, zF - t), (xb, yF, zF - t), (xb, yF, zF), (xa, yF, zF), dark, tone=1)
        mb.quad((xb, yB, zB - t), (xa, yB, zB - t), (xa, yB, zB), (xb, yB, zB), dark, tone=0)
        # scalloped valance tab hanging from the front edge (faces -Y)
        yv = yF - 0.004
        mb.add([(xa, yv, zF - 0.050), (xm, yv, zF - 0.086), (xb, yv, zF - 0.050), (xb, yv, zF), (xa, yv, zF)],
               col, tone=2 if k % 2 == 0 else 1)
        # valance tab back face for thickness
        mb.add([(xb, yv + 0.008, zF - 0.050), (xm, yv + 0.008, zF - 0.086), (xa, yv + 0.008, zF - 0.050),
                (xa, yv + 0.008, zF), (xb, yv + 0.008, zF)], dark, tone=0)
    # roof side thickness strips
    mb.quad((x0, yB, zB - t), (x0, yF, zF - t), (x0, yF, zF), (x0, yB, zB), spec["dark_a"], tone=0)
    mb.quad((x1, yF, zF - t), (x1, yB, zB - t), (x1, yB, zB), (x1, yF, zF), spec["dark_b"], tone=0)
    # ---- sausage rail on the orchard stall -------------------------------
    if spec["sign"] == "apple":
        rz = S.SAUSAGE_RAIL_Z
        ry = S.SAUSAGE_RAIL_Y
        mb.beam((-0.215, ry, rz), (0.195, ry, rz), 0.024, 0.024, "wood_mid", end_swatch="wood_pale")
        for hx in (-0.19, 0.175):
            mb.beam((hx, ry, rz + 0.008), (hx, ry + 0.0, 0.778), 0.016, 0.016, "rope_twine")
        # iron hooks
        for hx in (-0.15, 0.0, 0.14):
            mb.box((hx, ry, rz - 0.018), (0.014, 0.014, 0.03), "iron_mid")
    # ---- sign plaque ------------------------------------------------------
    add_sign(mb, spec["sign"])
    obj = mb.finish(C_STALLS, MATS, location=(spec["x"], S.STALL_Y, S.GROUND_Z), parent=root,
                    props={"part": "stall", "title": spec["title"], "stripes": spec["stripes"],
                           "colour_a": spec["col_a"], "colour_b": spec["col_b"]})
    return obj


# ===========================================================================
# Studio: world, lights, cameras, render settings
# ===========================================================================
def setup_world():
    world = bpy.data.worlds.new("Twilight_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    # vertical twilight gradient from the view direction's z component mapped to 0..1
    mapz = nt.nodes.new("ShaderNodeMapRange")
    mapz.inputs["From Min"].default_value = -1.0
    mapz.inputs["From Max"].default_value = 1.0
    nt.links.new(sep.outputs["Z"], mapz.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.005, 0.003, 0.012, 1.0)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (0.001, 0.002, 0.010, 1.0)
    e = cr.elements.new(0.40)
    e.color = (0.010, 0.005, 0.028, 1.0)
    e = cr.elements.new(0.495)
    e.color = (0.042, 0.016, 0.072, 1.0)
    e = cr.elements.new(0.56)
    e.color = (0.016, 0.009, 0.050, 1.0)
    e = cr.elements.new(0.72)
    e.color = (0.004, 0.005, 0.024, 1.0)
    nt.links.new(mapz.outputs["Result"], ramp.inputs["Fac"])
    # warm horizon glow behind the market (direction +Y, low)
    dist = nt.nodes.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    nt.links.new(tc.outputs["Generated"], dist.inputs[0])
    gdir = nt.nodes.new("ShaderNodeCombineXYZ")
    gdir.inputs["X"].default_value = 0.0
    gdir.inputs["Y"].default_value = 0.97
    gdir.inputs["Z"].default_value = 0.10
    nt.links.new(gdir.outputs["Vector"], dist.inputs[1])
    gramp = nt.nodes.new("ShaderNodeValToRGB")
    gcr = gramp.color_ramp
    gcr.elements[0].position = 0.0
    gcr.elements[0].color = (0.50, 0.17, 0.07, 1.0)
    gcr.elements[1].position = 0.34
    gcr.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    gcr.interpolation = "EASE"
    nt.links.new(dist.outputs["Value"], gramp.inputs["Fac"])
    add = nt.nodes.new("ShaderNodeMixRGB")
    add.blend_type = "ADD"
    add.inputs["Fac"].default_value = 0.5
    nt.links.new(ramp.outputs["Color"], add.inputs["Color1"])
    nt.links.new(gramp.outputs["Color"], add.inputs["Color2"])
    nt.links.new(add.outputs["Color"], bg.inputs["Color"])
    return world


def add_area_light(name, loc, target, energy, colour, size):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "DISK"
    data.size = size
    data.energy = energy
    data.color = colour
    obj = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(obj)
    obj.location = loc
    d = Vector(target) - Vector(loc)
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return obj


def add_point_light(name, loc, energy, colour, radius, collection=C_STUDIO):
    data = bpy.data.lights.new(name, "POINT")
    data.energy = energy
    data.color = colour
    data.shadow_soft_size = radius
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = loc
    return obj


def setup_lights():
    add_area_light("Light_Key_Warm", (1.1, -3.1, 3.0), (0.0, 0.05, 0.65), 350.0, (1.0, 0.84, 0.70), 2.6)
    add_area_light("Light_Fill_Cool", (-2.9, -2.3, 2.2), (0.0, 0.05, 0.65), 185.0, (0.46, 0.60, 1.0), 2.8)
    add_area_light("Light_Rim_Violet", (-1.2, 2.7, 2.8), (0.0, 0.25, 0.85), 280.0, (0.70, 0.52, 1.0), 2.2)
    add_area_light("Light_Rim_Warm", (2.3, 2.3, 2.0), (0.3, 0.25, 0.85), 135.0, (1.0, 0.60, 0.40), 1.4)
    for i, lx in enumerate((-0.62, 0.0, 0.62)):
        add_point_light(f"Light_LanternGlow_{i + 1}", (lx, 0.36, 1.20), 4.8, (1.0, 0.56, 0.26), 0.14)
    add_point_light("Light_PotionGlow", (-0.625, 0.25, 0.74), 1.9, (0.30, 0.95, 0.85), 0.10)


def setup_compositor():
    ng = bpy.data.node_groups.new("Bazaar_Compositor", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.location = (-480, 40)
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.location = (-140, 40)
    glare.label = "Bloom"
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 0.95
    glare.inputs["Smoothness"].default_value = 0.30
    glare.inputs["Strength"].default_value = 0.42
    glare.inputs["Saturation"].default_value = 1.05
    glare.inputs["Size"].default_value = 0.52
    glare.inputs["Clamp"].default_value = True
    glare.inputs["Maximum"].default_value = 12.0
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (220, 40)
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    return ng


def setup_render():
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser fallback:", exc)
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = -1.25
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.world.color = (0.01, 0.008, 0.02)


# ===========================================================================
# Market goods: source collections (real collection instances)
# ===========================================================================
def new_source(name):
    c = bpy.data.collections.new(name)
    C_ASSETS.children.link(c)
    return c, K.MeshBuilder(name)


def add_leaf(mb, base, tip, width=0.014, swatch="leaf_green", group=None):
    mb.diamond(base, tip, width, swatch, sides=4, group=group, tone=2)


def add_apple(mb, centre, r=0.033, swatch="apple_red", stem=True, leaf=False, rot_z=0.0):
    c = Vector(centre)
    mb.ellipsoid(c, (r, r, r * 0.9), segs=6, rings=3, swatch=swatch, phase=rot_z)
    if stem:
        mb.beam(c + Vector((0, 0, r * 0.78)), c + Vector((0.004, 0.0, r * 0.78 + 0.016)), 0.006, 0.006, "bark_dark")
    if leaf:
        add_leaf(mb, c + Vector((0.003, 0.0, r * 0.8 + 0.012)), c + Vector((0.034, 0.004, r * 0.8 + 0.03)), 0.011, "leaf_green")


def add_crate(mb, w=0.20, d=0.14, h=0.085):
    mb.box((0, 0, 0.008), (w - 0.016, d - 0.016, 0.016), "wood_mid")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * (w / 2 - 0.011), sy * (d / 2 - 0.011), h / 2 + 0.004), (0.022, 0.022, h + 0.008), "wood_dark")
    for sy in (-1, 1):
        for k, zc in enumerate((0.036, 0.074)):
            sw = "wood_plank" if k == 0 else "wood_light"
            mb.box((0, sy * (d / 2 - 0.006), zc), (w, 0.012, 0.028), sw,
                   face_swatches={"front": sw if sy < 0 else "wood_plank", "back": sw if sy > 0 else "wood_plank", "top": "wood_pale"})
    for sx in (-1, 1):
        for k, zc in enumerate((0.036, 0.074)):
            sw = "wood_plank" if k == 0 else "wood_light"
            mb.box((sx * (w / 2 - 0.006), 0, zc), (0.012, d - 0.022, 0.028), "wood_mid", face_swatches={"left": sw, "right": sw})


def build_source_crate_apples():
    coll, mb = new_source("Src_CrateFruit_Apples")
    add_crate(mb)
    apples = [(-0.050, -0.034, 0.066, "apple_red"), (0.048, -0.034, 0.066, "apple_red"),
              (-0.050, 0.034, 0.066, "apple_dark"), (0.048, 0.034, 0.066, "apple_red"),
              (-0.006, -0.002, 0.102, "apple_red"), (0.022, 0.010, 0.104, "apple_red")]
    for i, (x, y, z, sw) in enumerate(apples):
        add_apple(mb, (x, y, z), 0.034 if i < 5 else 0.031, sw, stem=True, leaf=(i in (0, 4)), rot_z=0.3 * i)
    mb.finish(coll, MATS)
    return coll


def build_source_crate_citrus():
    coll, mb = new_source("Src_CrateFruit_Citrus")
    add_crate(mb)
    for i, (x, y, z) in enumerate([(-0.050, -0.032, 0.066), (0.050, -0.034, 0.066), (-0.048, 0.036, 0.066),
                                   (0.050, 0.036, 0.066), (-0.004, 0.0, 0.102)]):
        mb.ellipsoid((x, y, z), (0.034, 0.034, 0.031), segs=6, rings=3, swatch="orange" if i != 2 else "orange_dark", phase=0.4 * i)
        mb.beam((x, y, z + 0.026), (x + 0.004, y, z + 0.038), 0.007, 0.007, "stem_green")
    # lemons and a lime tucked in front
    for i, (x, y, z, sw) in enumerate([(0.0, -0.05, 0.074, "lemon"), (0.062, 0.0, 0.082, "lemon"), (-0.03, 0.02, 0.116, "lemon")]):
        c = Vector((x, y, z))
        mb.ellipsoid(c, (0.034, 0.023, 0.023), segs=6, rings=3, swatch=sw, rot=(0, 0, 25 + 65 * i))
        mb.diamond(c + Vector((0.028, 0.008, 0.0)), c + Vector((0.042, 0.012, 0.0)), 0.009, "lemon_dark", sides=4)
    mb.ellipsoid((-0.028, -0.05, 0.08), (0.024, 0.024, 0.022), segs=6, rings=3, swatch="lime_green")
    add_leaf(mb, (0.02, 0.01, 0.128), (0.055, 0.02, 0.15), 0.012)
    mb.finish(coll, MATS)
    return coll


def build_source_crate_mixed():
    coll, mb = new_source("Src_CrateFruit_Mixed")
    add_crate(mb)
    # cabbages, carrots, apples and plums
    for i, (x, y, z, sw) in enumerate([(-0.052, -0.03, 0.068, "cabbage"), (0.045, -0.032, 0.068, "cabbage_dark"),
                                       (-0.004, 0.034, 0.07, "cabbage"), (0.004, 0.0, 0.108, "cabbage")]):
        mb.ellipsoid((x, y, z), (0.04, 0.038, 0.034), segs=7, rings=3, swatch=sw, phase=0.5 * i)
        # leaf wrap suggestion: two small darker leaf diamonds
        add_leaf(mb, (x - 0.03, y - 0.02, z - 0.01), (x - 0.048, y - 0.034, z + 0.012), 0.018, "leaf_green")
        add_leaf(mb, (x + 0.03, y - 0.02, z - 0.01), (x + 0.048, y - 0.036, z + 0.01), 0.018, "leaf_dark")
    add_apple(mb, (0.066, 0.036, 0.074), 0.029, "apple_red", stem=True, leaf=True)
    add_apple(mb, (-0.068, 0.04, 0.074), 0.029, "apple_red", stem=True)
    # carrots poking out at the front-right
    for i, (x, z) in enumerate([(0.055, 0.074), (0.072, 0.066)]):
        mb.cone((x + 0.03, -0.045, z + 0.01), (x - 0.045, -0.075, z - 0.008), 0.014, sides=5, swatch="carrot")
        mb.diamond((x + 0.03, -0.045, z + 0.01), (x + 0.052, -0.04, z + 0.03), 0.012, "leaf_green", sides=4)
    # plums
    for i, (x, y, z) in enumerate([(-0.012, -0.052, 0.086), (0.022, 0.046, 0.098)]):
        mb.ellipsoid((x, y, z), (0.022, 0.022, 0.024), segs=6, rings=3, swatch="plum_fruit" if i == 0 else "grape")
    mb.finish(coll, MATS)
    return coll


def add_sausage(mb, x, y, z_top, length=0.07, r=0.018, swatch="sausage", yaw=0.0, side=6):
    """One plump link hanging from (x, y, z_top)."""
    dx = 0.006 * math.cos(yaw)
    dy = 0.006 * math.sin(yaw)
    pts = [(x, y, z_top + 0.008), (x + dx * 0.4, y + dy * 0.4, z_top - length * 0.25),
           (x + dx, y + dy, z_top - length * 0.65), (x + dx * 0.5, y + dy * 0.5, z_top - length)]
    mb.tube(pts, [0.006, r, r * 0.94, 0.006], sides=side, swatch=swatch, caps=True, up_hint=(0, 1, 0))
    # twine tie at the top
    mb.box((x, y, z_top + 0.004), (0.012, 0.012, 0.01), "twine_pale")


def build_source_sausage_a():
    coll, mb = new_source("Src_SausageString_A")
    # iron hook + hanging twine
    mb.tube([(0, 0, 0.022), (0, 0, -0.006), (0.004, 0, -0.026)], 0.005, sides=5, swatch="iron_mid")
    mb.tube([(0, 0, -0.02), (0.0, 0, -0.07)], 0.005, sides=4, swatch="twine_pale")
    mb.box((0, 0, -0.032), (0.016, 0.016, 0.012), "rope_twine")
    left = [(-0.03, 0.0, -0.130, 0.062, "sausage"), (-0.032, 0.0, -0.200, 0.064, "sausage_light"), (-0.028, 0.0, -0.268, 0.06, "sausage")]
    right = [(0.03, 0.0, -0.105, 0.066, "cured_red"), (0.032, 0.0, -0.178, 0.066, "sausage_dark"), (0.028, 0.0, -0.25, 0.062, "sausage_light")]
    for k, (x, y, zt, ln, sw) in enumerate(left + right):
        add_sausage(mb, x, y, zt, ln, 0.0185 + 0.001 * (k % 3), sw, yaw=(0.0 if k % 2 else math.pi))
        # short twine from the branch rope to each link
        mb.tube([(x * 0.5, 0, zt + 0.036), (x, 0, zt + 0.006)], 0.0035, sides=4, swatch="twine_pale")
    # central knot
    mb.ellipsoid((0, 0, -0.075), (0.016, 0.016, 0.022), segs=6, rings=3, swatch="rope_twine")
    mb.finish(coll, MATS)
    return coll


def build_source_sausage_b():
    coll, mb = new_source("Src_SausageString_B")
    mb.tube([(0, 0, 0.022), (0, 0, -0.006), (0.004, 0, -0.026)], 0.005, sides=5, swatch="iron_mid")
    mb.tube([(0, 0, -0.02), (0, 0, -0.075)], 0.005, sides=4, swatch="twine_pale")
    mb.box((0, 0, -0.034), (0.016, 0.016, 0.012), "rope_twine")
    # big cured sausage links on the left, thick fresh ones on the right
    for k, (x, zt, ln, sw) in enumerate([(-0.036, -0.095, 0.085, "cured_red"), (-0.038, -0.19, 0.085, "sausage_dark"),
                                         (0.032, -0.085, 0.075, "sausage_light"), (0.034, -0.168, 0.075, "sausage"), (0.03, -0.248, 0.068, "cured_red")]):
        add_sausage(mb, x, 0, zt, ln, 0.024 if k < 2 else 0.0195, sw, yaw=(0.4 * k), side=6)
    # a curved horseshoe sausage hanging at the bottom centre
    pts = [(-0.03, 0, -0.265), (-0.034, 0, -0.318), (-0.012, 0, -0.352), (0.016, 0, -0.345), (0.026, 0, -0.305)]
    mb.tube(pts, [0.007, 0.017, 0.019, 0.019, 0.008], sides=6, swatch="sausage_light", up_hint=(0, 1, 0))
    mb.ellipsoid((0.0, 0, -0.08), (0.018, 0.018, 0.024), segs=6, rings=3, swatch="rope_twine")
    mb.finish(coll, MATS)
    return coll


def add_bottle_base(mb, swatch_glass="glass_teal"):
    mb.tube([(0, 0, 0.0), (0, 0, 0.006), (0, 0, 0.014)], [0.034, 0.04, 0.036], sides=8, swatch=swatch_glass, tone=1, caps=True)


def add_label(mb, y, zc, w=0.034, h=0.03, swatch="label_parchment", wax="label_wax"):
    mb.box((0, y, zc), (w, 0.004, h), swatch, tone=2, face_swatches={"front": swatch}, face_tones={"front": 2})
    mb.octa((0, y - 0.004, zc), (0.007, 0.004, 0.007), wax, tone=2)


def build_source_potions():
    colls = []
    # ---- green round flask -------------------------------------------------
    coll, mb = new_source("Src_PotionJar_Green")
    add_bottle_base(mb)
    mb.ellipsoid((0, 0, 0.058), (0.046, 0.046, 0.05), segs=8, rings=4, swatch="emit_potion_green")
    mb.tube([(0, 0, 0.098), (0, 0, 0.114), (0, 0, 0.128)], [0.02, 0.016, 0.017], sides=8, swatch="glass_pale", caps=False)
    mb.tube([(0, 0, 0.126), (0, 0, 0.152)], [0.014, 0.016], sides=7, swatch="cork", caps=True)
    add_label(mb, -0.049, 0.055)
    # glass highlight shard
    mb.beam((-0.026, -0.036, 0.04), (-0.02, -0.042, 0.075), 0.008, 0.006, "glass_teal_light", up=(0, 1, 0), tone=2)
    mb.finish(coll, MATS)
    colls.append(coll)
    # ---- cyan tall vial ----------------------------------------------------
    coll, mb = new_source("Src_PotionJar_Cyan")
    mb.tube([(0, 0, 0.0), (0, 0, 0.012), (0, 0, 0.03), (0, 0, 0.13), (0, 0, 0.152), (0, 0, 0.168)],
            [0.032, 0.038, 0.033, 0.03, 0.022, 0.015], sides=6, swatch="emit_potion_cyan", caps=True, phase=math.pi / 6)
    mb.tube([(0, 0, 0.166), (0, 0, 0.19)], [0.015, 0.017], sides=6, swatch="cork", caps=True)
    mb.tube([(0, 0.0, 0.162), (-0.026, 0.0, 0.15), (-0.03, 0.0, 0.112)], 0.005, sides=4, swatch="twine_pale")
    add_label(mb, -0.033, 0.085)
    # little glass foot ring
    mb.tube([(0, 0, 0.0), (0, 0, 0.016)], [0.036, 0.039], sides=6, swatch="glass_teal", tone=1, caps=False, phase=math.pi / 6)
    mb.finish(coll, MATS)
    colls.append(coll)
    # ---- magenta squat jar -------------------------------------------------
    coll, mb = new_source("Src_PotionJar_Magenta")
    mb.tube([(0, 0, 0.0), (0, 0, 0.012), (0, 0, 0.035), (0, 0, 0.078), (0, 0, 0.098), (0, 0, 0.108)],
            [0.038, 0.048, 0.052, 0.05, 0.038, 0.03], sides=8, swatch="emit_potion_magenta", caps=True)
    mb.tube([(0, 0, 0.104), (0, 0, 0.118)], [0.032, 0.034], sides=8, swatch="leather_tan", caps=True)
    mb.tube([(0, 0, 0.116), (0, 0, 0.136)], [0.022, 0.026], sides=7, swatch="cork", caps=True)
    add_label(mb, -0.054, 0.055, w=0.036, h=0.032)
    # spoon handle poking out of the rim
    mb.beam((0.024, 0.0, 0.105), (0.05, 0.0, 0.16), 0.008, 0.008, "wood_light", up=(0, 1, 0), tone=2)
    mb.finish(coll, MATS)
    colls.append(coll)
    # ---- hanging amber jar -------------------------------------------------
    coll, mb = new_source("Src_PotionJar_Hanging")
    add_bottle_base(mb)
    mb.ellipsoid((0, 0, 0.06), (0.042, 0.042, 0.048), segs=8, rings=4, swatch="emit_potion_amber")
    mb.tube([(0, 0, 0.096), (0, 0, 0.118), (0, 0, 0.13)], [0.02, 0.015, 0.016], sides=8, swatch="glass_pale", caps=False)
    mb.tube([(0, 0, 0.128), (0, 0, 0.142)], [0.015, 0.017], sides=7, swatch="cork", caps=True)
    add_label(mb, -0.047, 0.056)
    # rope up to the awning underside
    mb.tube([(0, 0, 0.138), (0.0, 0, 0.165), (0, 0, 0.195)], [0.006, 0.006, 0.008], sides=5, swatch="rope_twine")
    mb.box((0, 0, 0.172), (0.02, 0.02, 0.012), "twine_pale")
    mb.finish(coll, MATS)
    colls.append(coll)
    return colls


def add_sword(mb, base, tip, blade_w=0.036, blade_t=0.011, blade="steel_bright", blade_side="steel_mid",
              guard="trim_gold", grip="grip_red", guard_len=0.09, pommel="trim_gold", grip_len=0.058):
    b, t = V(base), V(tip)
    axis = t - b
    L = axis.length
    d = axis / L
    up = Vector((0.0, 1.0, 0.0))
    if abs(d.dot(up)) > 0.92:
        up = Vector((0.0, 0.0, 1.0))
    side = d.cross(up).normalized()
    up2 = side.cross(d).normalized()
    # pommel + wrapped grip
    mb.octa(b, (0.015, 0.015, 0.015), pommel, tone=2)
    mb.beam(b + d * 0.008, b + d * grip_len, 0.018, 0.016, grip, up=up2)
    # crossguard
    gp = b + d * (grip_len + 0.008)
    mb.beam(gp - side * (guard_len / 2), gp + side * (guard_len / 2), 0.024, 0.022, guard, up=up2, tone=2)
    for sgn in (-1, 1):
        mb.octa(gp + side * (guard_len / 2 * sgn), (0.012, 0.012, 0.012), guard, tone=2)
    # blade + pointed tip
    b0 = gp + d * 0.014
    b1 = t - d * 0.05
    mb.beam(b0, b1, blade_w, blade_t, blade, up=up2, tone=2,
            face_swatches={"side_pos": blade_side, "side_neg": blade_side},
            face_tones={"u_neg": 2, "u_pos": 1, "side_pos": 1, "side_neg": 1})
    hw, ht = blade_w / 2, blade_t / 2
    corners = [b1 + side * (sx * hw) + up2 * (st * ht) for sx, st in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mid_tip = t
    for k in range(4):
        k2 = (k + 1) % 4
        sw = blade if k in (0, 2) else blade_side
        mb.add([corners[k], corners[k2], mid_tip], sw, 2 if k == 0 else 1, outward_center=b1)


def add_round_shield(mb, centre, radius, rot=(0.0, 0.0, 0.0), sectors=("shield_red", "cloth_cream"),
                     rim="trim_gold", back="shield_wood", thickness=0.022, boss="trim_gold"):
    c = V(centre)
    rm = Euler([math.radians(a) for a in rot], "XYZ").to_matrix()
    def xf(p):
        return c + rm @ Vector(p)
    n = 8
    r_in = radius * 0.76
    yf, yb = -thickness / 2, thickness / 2
    def ring(r, y, phase=0.0):
        return [Vector((r * math.cos(phase + 2 * math.pi * k / n), y, r * math.sin(phase + 2 * math.pi * k / n))) for k in range(n)]
    front_in = ring(r_in, yf)
    front_out = ring(radius, yf - 0.007)
    back_out = ring(radius, yb)
    # painted field (front) - triangle fan around a low boss plate
    for k in range(n):
        k2 = (k + 1) % n
        mb.add([xf((0, yf, 0)), xf(front_in[k]), xf(front_in[k2])], sectors[k % len(sectors)], 2 if k % 2 == 0 else 1, outward_center=c)
    # raised rim ring (front + outer edge)
    for k in range(n):
        k2 = (k + 1) % n
        mb.add([xf(front_in[k]), xf(front_in[k2]), xf(front_out[k2]), xf(front_out[k])], rim, 2, outward_center=c)
        mb.add([xf(front_out[k]), xf(front_out[k2]), xf(back_out[k2]), xf(back_out[k])], rim, 1, outward_center=c)
        mb.add([xf((0, yb, 0)), xf(back_out[k2]), xf(back_out[k])], back, 0, outward_center=c)
    # boss (built in the shield's own rotated frame, then placed at the centre)
    bc = c + rm @ Vector((0.0, yf - 0.012, 0.0))
    mb.ellipsoid(bc, (radius * 0.24, 0.02, radius * 0.24), segs=6, rings=2, swatch=boss, tone=2, rot=rot)


def add_heater_shield(mb, centre, w=0.13, h=0.17, rot=(0.0, 0.0, 0.0), field="shield_blue", trim="trim_gold", thickness=0.02):
    c = V(centre)
    rm = Euler([math.radians(a) for a in rot], "XYZ").to_matrix()
    def xf(x, y, z):
        return c + rm @ Vector((x, y, z))
    yf, yb = -thickness / 2, thickness / 2
    outline = [(-w / 2, h / 2), (w / 2, h / 2), (w / 2, 0.02), (0.0, -h / 2), (-w / 2, 0.02)]
    k = len(outline)
    # front face: trim band at top + field below, fan from a low centre point
    fc = (0.0, h * 0.06)
    for i in range(k):
        p0, p1 = outline[i], outline[(i + 1) % k]
        sw = trim if i == 0 else field
        mb.add([xf(fc[0], yf, fc[1]), xf(p0[0], yf, p0[1]), xf(p1[0], yf, p1[1])], sw, 2 if i in (0, 1, 4) else 1,
               outward_center=c)
    # side walls + back face
    for i in range(k):
        p0, p1 = outline[i], outline[(i + 1) % k]
        mb.add([xf(p0[0], yf, p0[1]), xf(p1[0], yf, p1[1]), xf(p1[0], yb, p1[1]), xf(p0[0], yb, p0[1])], "steel_dark", 1, outward_center=c)
        mb.add([xf(fc[0], yb, fc[1]), xf(p1[0], yb, p1[1]), xf(p0[0], yb, p0[1])], "shield_wood", 0, outward_center=c)
    # heraldic chevron + boss on the front
    for sgn in (-1, 1):
        mb.beam(xf(0.0, yf - 0.007, h * 0.1), xf(sgn * w * 0.36, yf - 0.007, h * 0.33), 0.018, 0.008, trim, up=tuple(rm @ Vector((0, 1, 0))), tone=2)
    mb.octa(xf(0, yf - 0.016, h * 0.1), (0.018, 0.012, 0.018), trim, tone=2)


def build_source_weapons():
    colls = []
    # ---- swords on a wooden rack ------------------------------------------
    coll, mb = new_source("Src_WeaponStack_Swords")
    # A-frame rack: back uprights + top/back rails + angled front feet
    for sx in (-1, 1):
        x = sx * 0.092
        mb.beam((x, 0.045, 0.0), (x, 0.04, 0.205), 0.022, 0.022, "wood_dark")
        mb.beam((x, -0.075, 0.0), (x, 0.045, 0.02), 0.024, 0.022, "wood_mid")
        mb.beam((x, -0.065, 0.0), (x, 0.042, 0.10), 0.018, 0.018, "wood_plank")
    mb.box((0, 0.04, 0.15), (0.205, 0.022, 0.026), "wood_light")
    mb.box((0, 0.042, 0.085), (0.205, 0.02, 0.022), "wood_plank")
    mb.box((0, -0.068, 0.006), (0.205, 0.026, 0.016), "wood_mid")
    # three blades leaning back on the rack (+z up, +y toward the rail)
    add_sword(mb, (-0.055, -0.072, 0.016), (-0.068, 0.05, 0.315), blade_w=0.038, blade="steel_bright", guard="trim_gold", grip="grip_red", guard_len=0.1)
    add_sword(mb, (0.02, -0.07, 0.016), (0.03, 0.055, 0.30), blade_w=0.036, blade="blade_blue", blade_side="steel_mid", guard="bronze", grip="grip_purple", guard_len=0.095)
    add_sword(mb, (0.072, -0.066, 0.016), (0.06, 0.05, 0.20), blade_w=0.03, blade="steel_mid", blade_side="steel_dark", guard="iron_light", grip="leather_brown", guard_len=0.075, grip_len=0.05)
    # small round buckler leaning in front of the rack
    add_round_shield(mb, (0.0, -0.092, 0.058), 0.062, rot=(-16, 0, 0), sectors=("shield_red", "shield_wood"), rim="iron_mid")
    mb.finish(coll, MATS)
    colls.append(coll)
    # ---- axes in a chopping stump -----------------------------------------
    coll, mb = new_source("Src_WeaponStack_Axes")
    mb.tube([(0, 0.02, 0.0), (0, 0.02, 0.045), (0, 0.02, 0.10)], [0.082, 0.086, 0.08], sides=8, swatch="bark_dark", tone=1, cap_swatch="endgrain", phase=math.pi / 8)
    # growth ring hint on the stump top
    mb.diamond((0, 0.02, 0.1), (0, 0.02, 0.106), 0.045, "bark_light", sides=8, tone=2)
    # big axe stuck into the stump
    def add_axe(mb, shaft_a, shaft_b, head_at_top=True, edge="steel_edge", head="axe_bronze", bevel=1.0, length=0.115):
        a, b = V(shaft_a), V(shaft_b)
        d = (b - a).normalized()
        mb.beam(a, b, 0.024, 0.022, "wood_shaft", tone=1, end_swatch="wood_pale")
        hp = b - d * 0.035 if head_at_top else a + d * 0.035
        up = Vector((0, 1, 0))
        side = d.cross(up).normalized()  # blade sweeps toward `side`
        # head: block near the shaft + flaring wedge + bright edge
        mb.beam(hp - side * 0.012, hp + side * 0.045, 0.05, 0.026, head, up=up, tone=1)
        wide = 0.075 * bevel
        mb.beam(hp + side * 0.04, hp + side * 0.085, wide, 0.02, head, up=up, tone=2)
        mb.beam(hp + side * 0.08, hp + side * 0.098, wide * 1.18, 0.012, edge, up=up, tone=2)
        mb.octa(hp - side * 0.018, (0.016, 0.016, 0.016), "iron_mid", tone=2)
    add_axe(mb, (0.018, 0.0, 0.095), (0.085, 0.05, 0.30), head_at_top=False, length=0.12)
    # second smaller hatchet leaning against the stump
    add_axe(mb, (-0.105, -0.07, 0.004), (-0.052, 0.012, 0.225), head_at_top=True, head="steel_mid", edge="steel_bright", bevel=0.85)
    # small buckler hanging on the stump side
    add_round_shield(mb, (0.085, -0.055, 0.06), 0.058, rot=(-22, 24, -20), sectors=("shield_blue", "steel_mid"), rim="bronze")
    mb.finish(coll, MATS)
    colls.append(coll)
    # ---- stacked shields ---------------------------------------------------
    coll, mb = new_source("Src_WeaponStack_Shields")
    # big round shield leaning back
    add_round_shield(mb, (0.0, 0.045, 0.108), 0.105, rot=(-14, 0, 0), sectors=("shield_red", "cloth_cream"), rim="trim_gold")
    # kite shield leaning against it from the front-left
    add_heater_shield(mb, (-0.03, -0.045, 0.092), w=0.125, h=0.165, rot=(-16, 0, -10), field="shield_blue", trim="trim_gold")
    # small buckler propped at the right, bound to the others with a leather strap
    add_round_shield(mb, (0.095, -0.02, 0.062), 0.066, rot=(-10, 18, 18), sectors=("shield_wood", "steel_bright"), rim="iron_mid", back="bark_light")
    mb.tube([(-0.085, 0.0, 0.05), (-0.03, -0.07, 0.09), (0.04, -0.07, 0.075), (0.092, -0.04, 0.05)], 0.007, sides=4, swatch="leather_strap")
    mb.finish(coll, MATS)
    colls.append(coll)
    return colls


GOODS_SOURCES = {}


def build_goods():
    GOODS_SOURCES["Src_CrateFruit_Apples"] = build_source_crate_apples()
    GOODS_SOURCES["Src_CrateFruit_Citrus"] = build_source_crate_citrus()
    GOODS_SOURCES["Src_CrateFruit_Mixed"] = build_source_crate_mixed()
    GOODS_SOURCES["Src_SausageString_A"] = build_source_sausage_a()
    GOODS_SOURCES["Src_SausageString_B"] = build_source_sausage_b()
    for c in build_source_potions():
        GOODS_SOURCES[c.name] = c
    for c in build_source_weapons():
        GOODS_SOURCES[c.name] = c
    cat_of = {}
    for cat, inst_prefix, src_prefix in S.GOODS_CATEGORIES:
        cat_of[src_prefix] = cat
    empties = []
    for name, src_name, loc, rz in S.GOODS_INSTANCES:
        src = GOODS_SOURCES.get(src_name)
        if src is None:
            raise RuntimeError(f"missing goods source {src_name}")
        e = bpy.data.objects.new(name, None)
        e.empty_display_type = "CUBE"
        e.empty_display_size = 0.035
        e.instance_type = "COLLECTION"
        e.instance_collection = src
        e.location = loc
        if rz:
            e.rotation_euler = (0.0, 0.0, math.radians(rz))
        e.parent = root
        prefix = next(p for p in cat_of if src_name.startswith(p))
        e["part"] = "goods_instance"
        e["category"] = cat_of[prefix]
        e["source_collection"] = src_name
        C_GOODS.objects.link(e)
        empties.append(e)
    return empties


# ===========================================================================
# Lantern string: two poles, catenary cord and ten emissive paper lanterns
# ===========================================================================
LANTERN_TONES = ["emit_lantern_gold", "emit_lantern_amber", "emit_lantern_coral"]
LANTERN_PATTERN = [0, 1, 2, 0, 2, 1, 0, 1, 2, 0]
LANTERN_TASSELS = ["cloth_crimson", "cloth_plum", "trim_gold", "cloth_teal"]


def lantern_pattern(i):
    """Deterministic warm colour pattern for lantern i (0-based): 4 gold, 3 amber, 3 coral."""
    return LANTERN_TONES[LANTERN_PATTERN[i % len(LANTERN_PATTERN)]]


def build_pole(side, sx):
    px, py = sx * S.POLE_X, S.POLE_Y
    mb = K.MeshBuilder(f"LanternPole_{side}")
    # octagonal stone footing
    mb.tube([(px, py, 0.10), (px, py, 0.135), (px, py, 0.175)], [0.052, 0.05, 0.04], sides=8, swatch="stone_mid",
            seg_swatches=["stone_dark", "stone_mid"], cap_swatch="stone_light", phase=math.pi / 8)
    # shaft: six-sided, gently tapered, up to just past the cord attachment
    mb.tube([(px, py, 0.172), (px, py, 0.55), (px, py, 0.98), (px, py, 1.36), (px, py, 1.545)],
            [0.032, 0.029, 0.026, 0.022, 0.021], sides=6, swatch="wood_mid", seg_swatches=["wood_mid", "wood_grey", "wood_mid", "wood_mid"],
            cap_swatch="wood_pale", phase=math.pi / 6)
    # rope bindings
    for zc, r in ((0.23, 0.035), (0.245, 0.035), (1.30, 0.0265), (1.312, 0.0265), (1.435, 0.025)):
        mb.tube([(px, py, zc - 0.009), (px, py, zc + 0.009)], [r, r], sides=6, swatch="rope_twine", tone=1, caps=False, phase=math.pi / 6)
    # iron cord ring around the pole at the attachment height
    mb.tube([(px, py, S.Z_ATTACH - 0.018), (px, py, S.Z_ATTACH + 0.018)], [0.034, 0.034], sides=6, swatch="iron_dark", caps=False, phase=math.pi / 6)
    mb.tube([(px, py, S.Z_ATTACH - 0.03), (px, py, S.Z_ATTACH - 0.018)], [0.026, 0.035], sides=6, swatch="iron_mid", caps=False, phase=math.pi / 6)
    # gold collar, bulb finial and spike
    mb.tube([(px, py, 1.54), (px, py, 1.558)], [0.031, 0.034], sides=6, swatch="trim_gold", tone=2, caps=True, phase=math.pi / 6)
    mb.ellipsoid((px, py, 1.585), (0.032, 0.032, 0.036), segs=6, rings=3, swatch="trim_gold")
    mb.cone((px, py, 1.612), (px, py, 1.655), 0.016, sides=5, swatch="trim_gold", tone=2)
    # pennant flag pointing toward the front (-Y), two-sided
    fsw = "cloth_gold" if sx < 0 else "cloth_crimson"
    fsw_d = "cloth_gold_dark" if sx < 0 else "cloth_crimson_dark"
    zc = 1.40
    ox = px
    for off, sgn, sw, tn in ((0.0, 1, fsw, 2), (0.006, -1, fsw_d, 1)):
        yy = py + off
        pts = [(ox + sx * 0.012, yy, zc + 0.062), (ox + sx * 0.012, yy, zc - 0.05), (ox - 0.035, yy - 0.13, zc - 0.012)]
        mb.add(pts, sw, tn, outward_center=(ox + 0.0, yy + sgn * 0.1, zc))
    # wooden peg under the pennant
    mb.beam((px + sx * 0.02, py, zc + 0.055), (px - 0.03, py - 0.12, zc + 0.04), 0.012, 0.012, "wood_dark")
    return mb.finish(C_LANTERNS, MATS, parent=root, props={"part": "lantern_pole", "role": f"pole_{side}", "attach_z": S.Z_ATTACH})


def build_lanterns():
    build_pole("L", -1)
    build_pole("R", 1)
    # ---- catenary cord ----------------------------------------------------
    xs = [-S.POLE_X + (2.0 * S.POLE_X) * k / S.CORD_SAMPLES for k in range(S.CORD_SAMPLES + 1)]
    for lx in S.LANTERN_XS:
        xs.append(lx)
    xs = sorted(set(round(x, 7) for x in xs))
    pts = [(x, S.POLE_Y, S.catenary_z(x)) for x in xs]
    mb = K.MeshBuilder("LanternCord")
    mb.tube(pts, 0.0042, sides=4, swatch="rope_dark", caps=True, up_hint=(0, 1, 0))
    # small knots where the cord meets each pole
    for sx in (-1, 1):
        mb.octa((sx * S.POLE_X, S.POLE_Y, S.Z_ATTACH), (0.016, 0.016, 0.016), "rope_twine", tone=1)
    mb.finish(C_LANTERNS, MATS, parent=root, props={"part": "lantern_cord", "samples": len(xs), "catenary_a": S.A_CAT, "catenary_x0": S.X0_CAT, "catenary_c": round(S.C_CAT, 6)})
    # ---- ten paper lanterns ----------------------------------------------
    objs = []
    for i, lx in enumerate(S.LANTERN_XS):
        x, y, z = lx, S.POLE_Y, S.catenary_z(lx)
        main = lantern_pattern(i)
        top_sw = "emit_lantern_pale"
        mb = K.MeshBuilder(f"Lantern_{i + 1:02d}")
        # glowing paper body: three bands of an eight-sided barrel (two bands in the main warm tone, a paler crown)
        mb.tube([(0, 0, -0.062), (0, 0, -0.02), (0, 0, 0.022), (0, 0, 0.062)], [0.028, 0.054, 0.054, 0.028],
                sides=8, swatch=main, tone=2, caps=False, seg_swatches=[main, main, top_sw], seg_tones=[1, 2, 2], phase=math.pi / 8,
                cap_swatch=main)
        # bamboo/wood top and bottom caps with gold rims
        mb.tube([(0, 0, 0.058), (0, 0, 0.074)], [0.033, 0.029], sides=8, swatch="wood_deep", cap_swatch="wood_dark", phase=math.pi / 8)
        mb.tube([(0, 0, 0.056), (0, 0, 0.064)], [0.036, 0.035], sides=8, swatch="trim_gold", tone=2, caps=False, phase=math.pi / 8)
        mb.tube([(0, 0, -0.074), (0, 0, -0.058)], [0.029, 0.033], sides=8, swatch="wood_deep", cap_swatch="wood_dark", phase=math.pi / 8)
        mb.tube([(0, 0, -0.064), (0, 0, -0.056)], [0.035, 0.036], sides=8, swatch="trim_gold", tone=2, caps=False, phase=math.pi / 8)
        # tassel: gold knot, bright bead and a cloth skirt
        mb.octa((0, 0, -0.082), (0.013, 0.013, 0.014), "trim_gold", tone=2)
        mb.octa((0, 0, -0.098), (0.010, 0.010, 0.011), "bell_gold", tone=2)
        mb.tube([(0, 0, -0.104), (0, 0, -0.128), (0, 0, -0.152)], [0.011, 0.017, 0.016], sides=5, swatch=LANTERN_TASSELS[i % len(LANTERN_TASSELS)], cap_swatch=LANTERN_TASSELS[i % len(LANTERN_TASSELS)])
        mb.cone((0, 0, -0.152), (0, 0, -0.176), 0.016, sides=5, swatch=LANTERN_TASSELS[i % len(LANTERN_TASSELS)])
        # little top loop
        mb.octa((0, 0, 0.078), (0.012, 0.012, 0.012), "iron_mid", tone=1)
        obj = mb.finish(C_LANTERNS, MATS, location=(x, y, z), parent=root,
                        props={"part": "lantern", "index": i + 1, "main_swatch": main, "x_on_catenary": round(lx, 6),
                               "z_predicted": round(S.catenary_z(lx), 6), "tassel": LANTERN_TASSELS[i % len(LANTERN_TASSELS)]})
        objs.append(obj)
    return objs


# ===========================================================================
# Campfire: stone ring, crossed logs, layered flames, animated point light
# ===========================================================================
def action_fcurves(action):
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out


def set_linear(action):
    for fc in action_fcurves(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()


def fire_light_curves():
    """Periodic pseudo-random flicker: 13 keys (frames 1..49 step 4), frame 49 repeats frame 1."""
    rng = random.Random(0xF1A3)
    k = S.FIRE_LIGHT_KEYS - 1
    raw = []
    for i in range(k):
        a = 2.0 * math.pi * i / k
        raw.append(0.62 * math.sin(2 * a + 0.4) + 0.28 * math.sin(5 * a + 1.7) + 0.22 * rng.uniform(-1.0, 1.0) + 0.12 * math.sin(7 * a + 0.2))
    lo, hi = min(raw), max(raw)
    energies = [S.FIRE_LIGHT_MIN_KEY + (S.FIRE_LIGHT_MAX_KEY - S.FIRE_LIGHT_MIN_KEY) * (v - lo) / (hi - lo) for v in raw]
    # make sure the loop touches both target bounds closely
    energies[energies.index(min(energies))] = S.FIRE_LIGHT_MIN_KEY
    energies[energies.index(max(energies))] = S.FIRE_LIGHT_MAX_KEY
    energies.append(energies[0])
    colours = []
    for i in range(k):
        a = 2.0 * math.pi * i / k
        g = 0.52 + 0.065 * math.sin(2 * a + 1.1) + 0.025 * math.sin(5 * a + 0.3)
        b = 0.17 + 0.045 * math.sin(2 * a + 2.2) + 0.02 * math.sin(4 * a + 0.9)
        colours.append((1.0, g, b))
    colours.append(colours[0])
    return energies, colours


def flame_curve(i, fidx, p):
    """Periodic flicker pose at loop phase p in [0, 1). Returns (loc_offset, rot_euler, scale)."""
    w = 2.0 * math.pi * p
    ph = 0.9 * fidx + 0.35 * i
    sz = 1.0 + 0.17 * math.sin(3 * w + ph) + 0.09 * math.sin(5 * w + 1.7 * ph) + 0.055 * math.sin(8 * w + 0.4 + ph)
    sx = 1.0 - 0.42 * (sz - 1.0) + 0.04 * math.sin(4 * w + ph * 0.5)
    sy = 1.0 - 0.42 * (sz - 1.0) + 0.04 * math.sin(4 * w + 1.2 + ph * 0.5)
    loc = (0.007 * math.sin(2 * w + ph), 0.005 * math.sin(3 * w + 0.6 + ph), 0.004 * math.sin(4 * w + 1.4 + ph))
    rot = (0.08 * math.sin(2 * w + 0.5 + ph), 0.09 * math.sin(3 * w + 1.3 + ph), 0.16 * math.sin(2 * w + 0.2 + ph))
    return loc, rot, (sx, sy, sz)


def build_campfire():
    cx, cy = S.CAMPFIRE_POS
    cz = S.GROUND_Z
    rng = random.Random(0xCAFE)
    # ---- stone ring, ash bed and embers ------------------------------------
    mb = K.MeshBuilder("Campfire_Ring")
    n_st = 9
    for k in range(n_st):
        ang = 2 * math.pi * k / n_st + 0.2
        rr = 0.142 + rng.uniform(-0.006, 0.006)
        sx_, sy_ = cx + rr * math.cos(ang), cy + rr * math.sin(ang)
        sw = ("stone_mid", "stone_dark", "stone_light", "cobble_rose")[k % 4]
        mb.ellipsoid((sx_, sy_, S.GROUND_Z + 0.026), (0.048 + rng.uniform(-0.004, 0.006), 0.038, 0.032),
                     segs=5, rings=3, swatch=sw, rot=(rng.uniform(-8, 8), rng.uniform(-8, 8), math.degrees(ang) + rng.uniform(-15, 15)), phase=rng.uniform(0, 1))
    # ash disc + charcoal + glowing embers
    mb.tube([(cx, cy, S.GROUND_Z + 0.001), (cx, cy, S.GROUND_Z + 0.016), (cx, cy, S.GROUND_Z + 0.022)], [0.118, 0.108, 0.088],
            sides=9, swatch="ash_grey", tone=1, caps=True, cap_swatch="ash_grey")
    for k in range(6):
        ang = 2 * math.pi * k / 6 + 0.5
        rr = 0.052 + 0.018 * (k % 2)
        mb.octa((cx + rr * math.cos(ang), cy + rr * math.sin(ang), S.GROUND_Z + 0.03), (0.02, 0.018, 0.014), "emit_ember", tone=2,
                mat=1)
    for k in range(4):
        ang = 2 * math.pi * k / 4 + 1.1
        mb.octa((cx + 0.085 * math.cos(ang), cy + 0.085 * math.sin(ang), S.GROUND_Z + 0.026), (0.02, 0.016, 0.013), "ember_coal", tone=0)
    mb.finish(C_CAMPFIRE, MATS, parent=root, props={"part": "campfire_ring", "ring_stones": n_st})
    # ---- crossed logs ------------------------------------------------------
    mb = K.MeshBuilder("Campfire_Logs")
    logs = [
        ((cx - 0.115, cy - 0.035, cz + 0.034), (cx + 0.085, cy + 0.02, cz + 0.04), 0.021),
        ((cx - 0.06, cy + 0.085, cz + 0.032), (cx + 0.05, cy - 0.085, cz + 0.042), 0.02),
        ((cx - 0.09, cy + 0.012, cz + 0.04), (cx + 0.022, cy - 0.012, cz + 0.135), 0.019),
        ((cx + 0.09, cy - 0.03, cz + 0.038), (cx - 0.016, cy + 0.014, cz + 0.14), 0.018),
        ((cx + 0.012, cy + 0.09, cz + 0.038), (cx - 0.004, cy - 0.012, cz + 0.146), 0.018),
    ]
    for a, b, r in logs:
        mb.tube([a, b], r, sides=6, swatch="bark_dark", tone=1, cap_swatch="endgrain", phase=0.3)
        # scorched inner tip collar
    mb.finish(C_CAMPFIRE, MATS, parent=root, props={"part": "campfire_logs", "logs": len(logs)})
    # ---- flames: three layered faceted tongues, origin at their base -------
    flame_defs = [
        ("Campfire_Flame_Outer", 0, (cx, cy, cz + 0.018), "emit_flame_orange",
         [(0.0, 0.0, 0.0), (0.008, 0.0, 0.055), (-0.008, 0.008, 0.12), (0.01, 0.0, 0.185), (0.034, 0.004, 0.245), (0.052, 0.0, 0.30)],
         [0.072, 0.088, 0.07, 0.047, 0.025, 0.0]),
        ("Campfire_Flame_Mid", 1, (cx - 0.012, cy - 0.022, cz + 0.022), "emit_flame_yellow",
         [(0.0, 0.0, 0.0), (-0.005, 0.004, 0.04), (0.004, -0.003, 0.09), (-0.006, 0.003, 0.14), (-0.018, 0.0, 0.185), (-0.03, 0.0, 0.222)],
         [0.05, 0.06, 0.046, 0.031, 0.016, 0.0]),
        ("Campfire_Flame_Inner", 2, (cx + 0.008, cy - 0.042, cz + 0.024), "emit_flame_core",
         [(0.0, 0.0, 0.0), (0.004, 0.0, 0.026), (-0.003, 0.002, 0.055), (0.004, -0.002, 0.085), (0.01, 0.0, 0.11), (0.016, 0.0, 0.136)],
         [0.032, 0.038, 0.03, 0.02, 0.011, 0.0]),
    ]
    flames = []
    for name, fidx, loc, sw, pts, radii in flame_defs:
        mb = K.MeshBuilder(name)
        mb.tube(pts, radii, sides=5, swatch=sw, tone=2, caps=True, cap_swatch="emit_ember", up_hint=(0, 1, 0), phase=0.25 * fidx)
        # inner bright throat at the base
        mb.diamond((pts[1][0], pts[1][1], 0.012), (pts[1][0], pts[1][1], 0.085), radii[1] * 0.66, "emit_flame_yellow" if fidx == 0 else "emit_flame_core", sides=5, tone=2)
        obj = mb.finish(C_CAMPFIRE, MATS, location=loc, parent=root,
                        props={"part": "campfire_flame", "layer": fidx, "main_swatch": sw})
        flames.append(obj)
    # ---- animation: flames (location, rotation, scale) + real point light ----
    for fidx, obj in enumerate(flames):
        base_loc = Vector(obj.location)
        for f in range(S.FRAME_START, S.FRAME_END + 1):
            p = ((f - S.FRAME_START) % S.LOOP_FRAMES) / S.LOOP_FRAMES
            loc, rot, scl = flame_curve(fidx, fidx, p)
            obj.location = base_loc + Vector(loc)
            obj.rotation_euler = rot
            obj.scale = scl
            obj.keyframe_insert("location", frame=f)
            obj.keyframe_insert("rotation_euler", frame=f)
            obj.keyframe_insert("scale", frame=f)
        obj.animation_data.action.name = f"{obj.name}_Flicker"
        set_linear(obj.animation_data.action)
    # real point light
    light_data = bpy.data.lights.new("Light_Campfire", "POINT")
    light_data.shadow_soft_size = 0.07
    light_data.use_shadow = True
    light = bpy.data.objects.new("Light_Campfire", light_data)
    C_LIGHTS.objects.link(light)
    light.location = (cx, cy, cz + 0.58)
    light.parent = root
    light["part"] = "campfire_light"
    energies, colours = fire_light_curves()
    for f, en, col in zip(S.FIRE_LIGHT_FRAMES, energies, colours):
        light_data.energy = en
        light_data.color = col
        light_data.keyframe_insert("energy", frame=f)
        light_data.keyframe_insert("color", frame=f)
    light_data.animation_data.action.name = "Light_Campfire_Flicker"
    set_linear(light_data.animation_data.action)
    scene.frame_set(S.FRAME_START)
    return flames, light


# ===========================================================================
# Goblin merchant (local frame: origin at the soles, facing -Y)
# ===========================================================================
def lerp(a, b, t):
    return V(a) * (1.0 - t) + V(b) * t


def add_ear(mb, sx):
    spine = [V((sx * 0.080, -0.112, 0.506)), V((sx * 0.150, -0.116, 0.528)), V((sx * 0.214, -0.086, 0.558)), V((sx * 0.300, -0.030, 0.612))]
    hs = [0.054, 0.062, 0.045]
    ts = [0.021, 0.017, 0.010]
    up_e = Vector((0.0, 0.0, 1.0))
    rings = []
    for i in range(3):
        p = spine[i]
        d = (spine[i + 1] - spine[i]).normalized()
        side = d.cross(up_e).normalized()
        up2 = side.cross(d).normalized()
        if up2.z < 0:
            up2 = -up2
        rings.append([p + up2 * hs[i], p + side * ts[i], p - up2 * hs[i], p - side * ts[i]])
    sws = ["goblin_ear", "goblin_ear", "goblin_skin_dark", "goblin_skin"]
    for i in range(2):
        mid = (spine[i] + spine[i + 1]) * 0.5
        ra, rb = rings[i], rings[i + 1]
        for k in range(4):
            k2 = (k + 1) % 4
            mb.add([ra[k], ra[k2], rb[k2], rb[k]], sws[k], None, group="Head", outward_center=mid)
    mid = (spine[2] + spine[3]) * 0.5
    ra = rings[2]
    for k in range(4):
        k2 = (k + 1) % 4
        mb.add([ra[k], ra[k2], spine[3]], sws[k], None, group="Head", outward_center=mid)
    mb.add(list(reversed(rings[0])), "goblin_skin_dark", None, group="Head", outward_center=spine[1])


def build_goblin():
    mb = K.MeshBuilder(S.GOBLIN_OBJ)
    # ------------------------------------------------------------------ legs
    for sx in (-1, 1):
        hip = (sx * 0.062, 0.035, 0.242)
        knee = (sx * 0.078, -0.032, 0.142)
        ankle = (sx * 0.074, 0.024, 0.062)
        mb.tube([hip, knee], [0.054, 0.04], sides=7, swatch="goblin_trousers", group="Legs")
        mb.tube([lerp(hip, knee, 0.78), lerp(hip, knee, 0.93)], [0.045, 0.046], sides=7, swatch="cloth_plum_dark", group="Legs", caps=False)
        mb.ellipsoid(knee, (0.036, 0.036, 0.036), segs=6, rings=3, swatch="goblin_skin", group="Legs")
        mb.tube([knee, ankle], [0.032, 0.025], sides=6, swatch="goblin_skin", group="Legs")
        mb.ellipsoid((knee[0], knee[1] - 0.02, knee[2] + 0.004), (0.024, 0.02, 0.024), segs=6, rings=2, swatch="goblin_skin_light", group="Legs")
        # big flat bare foot + three toes, splayed outward
        yaw = sx * 10.0
        foot_c = (sx * 0.08, -0.012, 0.027)
        mb.box(foot_c, (0.078, 0.135, 0.048), "goblin_skin", rot_z=yaw, group="Legs",
               face_swatches={"top": "goblin_skin_light", "front": "goblin_skin"}, face_tones={"bottom": 0})
        rm = Matrix.Rotation(math.radians(yaw), 3, "Z")
        for k, (dx, rr) in enumerate(((0.027, 0.0145), (0.0, 0.013), (-0.026, 0.011))):
            base = V(foot_c) + rm @ Vector((dx, -0.064, -0.006))
            tip = V(foot_c) + rm @ Vector((dx * 1.3, -0.108 + 0.004 * abs(k - 1), -0.008))
            mb.tube([base, tip], [rr, rr * 0.72], sides=5, swatch="goblin_skin_light", group="Legs")
    # ------------------------------------------------------------------ hips, belly, chest, hump
    mb.ellipsoid((0, 0.035, 0.248), (0.104, 0.086, 0.068), segs=10, rings=4, swatch="goblin_trousers", group="Hips")
    mb.ellipsoid((0, 0.0, 0.318), (0.118, 0.108, 0.118), segs=12, rings=6, swatch="leather_brown", group="Torso")
    mb.ellipsoid((0, 0.012, 0.408), (0.128, 0.108, 0.088), segs=12, rings=5, swatch="leather_brown", group="Torso")
    mb.ellipsoid((0, 0.088, 0.448), (0.098, 0.086, 0.084), segs=10, rings=5, swatch="leather_brown", group="Hump")
    # darker vest yoke across the hump + leather patch and stitches
    mb.ellipsoid((0, 0.10, 0.452), (0.072, 0.068, 0.07), segs=8, rings=4, swatch="leather_dark", group="Hump", lat0=5, lat1=170)
    mb.quad((-0.045, 0.074, 0.492), (0.005, 0.066, 0.512), (0.02, 0.106, 0.508), (-0.03, 0.111, 0.486), "leather_tan", tone=1, group="Hump", facing=(0, 0.3, 1))
    # shirt collar roll at the neck
    ring_pts = []
    for k in range(11):
        a = 2 * math.pi * k / 10
        ring_pts.append((0.066 * math.cos(a), -0.012 + 0.058 * math.sin(a), 0.458 + 0.012 * math.sin(a)))
    mb.tube(ring_pts, 0.018, sides=6, swatch="goblin_sleeve", group="Torso")
    # neck (thrust forward)
    mb.tube([(0, 0.0, 0.445), (0, -0.07, 0.478)], [0.048, 0.046], sides=8, swatch="goblin_skin_dark", group="Torso")
    # ------------------------------------------------------------------ head
    hc = V((0.0, -0.128, 0.498))
    mb.ellipsoid(hc, (0.096, 0.098, 0.088), segs=12, rings=6, swatch="goblin_skin", group="Head")
    mb.ellipsoid((0, -0.152, 0.444), (0.083, 0.08, 0.05), segs=10, rings=4, swatch="goblin_skin_light", group="Head")  # jaw
    mb.ellipsoid((0, -0.166, 0.43), (0.052, 0.05, 0.03), segs=8, rings=3, swatch="goblin_skin", group="Head")        # chin
    for sx in (-1, 1):
        mb.ellipsoid((sx * 0.06, -0.178, 0.47), (0.036, 0.032, 0.03), segs=6, rings=3, swatch="goblin_skin", group="Head")  # cheeks
    # wide grin
    mb.ellipsoid((0, -0.208, 0.452), (0.058, 0.02, 0.017), segs=10, rings=2, swatch="goblin_mouth", group="Head")
    mb.ellipsoid((0, -0.21, 0.435), (0.048, 0.02, 0.014), segs=8, rings=2, swatch="goblin_skin_light", group="Head")
    for sx in (-1, 1):
        mb.tube([(sx * 0.036, -0.208, 0.444), (sx * 0.043, -0.22, 0.487)], [0.0125, 0.003], sides=5, swatch="goblin_tooth", group="Head")
    for tx, tz in ((-0.019, 0.457), (0.0, 0.459), (0.019, 0.457)):
        mb.box((tx, -0.214, tz), (0.013, 0.008, 0.014), "goblin_tooth", tone=2, group="Head")
    # long hooked nose
    nose_pts = [(0, -0.185, 0.516), (0, -0.245, 0.508), (0, -0.3, 0.488), (0, -0.342, 0.453), (0, -0.36, 0.413), (0, -0.345, 0.383), (0, -0.315, 0.365)]
    nose_r = [0.027, 0.027, 0.025, 0.022, 0.019, 0.013, 0.0]
    mb.tube(nose_pts, nose_r, sides=7, swatch="goblin_nose", group="Head", caps=True,
            seg_swatches=["goblin_nose", "goblin_nose", "goblin_nose", "goblin_nose_tip", "goblin_nose_tip", "goblin_nose_tip"])
    # nose bridge joins the brow
    mb.ellipsoid((0, -0.19, 0.522), (0.03, 0.022, 0.02), segs=6, rings=2, swatch="goblin_nose", group="Head")
    # warts
    mb.octa((0.022, -0.296, 0.506), (0.014, 0.014, 0.012), "goblin_wart", group="Head")
    mb.octa((-0.072, -0.19, 0.494), (0.012, 0.012, 0.01), "goblin_wart", group="Head")
    mb.octa((0.034, -0.19, 0.562), (0.012, 0.01, 0.011), "goblin_wart", group="Head")
    # brows, glowing eyes with slit pupils
    for sx in (-1, 1):
        mb.beam((sx * 0.01, -0.212, 0.536), (sx * 0.092, -0.17, 0.552), 0.026, 0.028, "goblin_skin_dark", group="Head")
        mb.beam((sx * 0.014, -0.218, 0.532), (sx * 0.06, -0.198, 0.542), 0.012, 0.014, "goblin_wart", group="Head")
        mb.ellipsoid((sx * 0.046, -0.198, 0.513), (0.027, 0.016, 0.023), segs=8, rings=3, swatch="emit_eye", tone=2, group="Head")
        mb.box((sx * 0.043, -0.2145, 0.512), (0.009, 0.006, 0.023), "goblin_mouth", tone=0, group="Head", rot_z=sx * -6)
    # ears + a gold hoop earring
    add_ear(mb, -1)
    add_ear(mb, 1)
    hoop = [(0.222 + 0.02 * math.cos(2 * math.pi * k / 7), -0.084, 0.512 + 0.022 * math.sin(2 * math.pi * k / 7)) for k in range(8)]
    mb.tube(hoop, 0.0045, sides=4, swatch="trim_gold", group="Head")
    # floppy plum cap with gold band, patch and bell
    mb.tube([(0.004, -0.126, 0.578), (0.008, -0.13, 0.597)], [0.102, 0.108], sides=9, swatch="cloth_plum_dark", cap_swatch="cloth_plum", group="Head", phase=0.2)
    mb.tube([(0.008, -0.13, 0.595), (0.012, -0.135, 0.628), (0.022, -0.13, 0.662), (0.042, -0.114, 0.695), (0.06, -0.088, 0.714)],
            [0.09, 0.074, 0.052, 0.027, 0.0], sides=9, swatch="cloth_plum", group="Head", cap_swatch="cloth_plum", phase=0.2)
    mb.tube([(0.008, -0.13, 0.597), (0.011, -0.134, 0.621)], [0.091, 0.08], sides=9, swatch="trim_gold", tone=2, group="Head", caps=False, phase=0.2)
    mb.octa((0.062, -0.086, 0.712), (0.019, 0.019, 0.019), "bell_gold", tone=2, group="Head")
    mb.diamond((-0.036, -0.199, 0.632), (-0.022, -0.197, 0.66), 0.022, "leather_red", sides=4, group="Head", tone=2)
    # ------------------------------------------------------------------ apron (over the belly)
    rows = [(0.405, -0.092, 0.06, 0.002), (0.345, -0.118, 0.08, 0.012), (0.285, -0.123, 0.092, 0.014),
            (0.215, -0.105, 0.09, 0.01), (0.135, -0.089, 0.102, 0.006)]
    cols = [-1.0, -0.5, 0.0, 0.5, 1.0]
    def ap_pt(r, f):
        z, yc, hw, bulge = rows[r]
        return Vector((f * hw, yc + bulge * f * f, z))
    for r in range(4):
        for c in range(4):
            p0, p1 = ap_pt(r, cols[c]), ap_pt(r, cols[c + 1])
            p2, p3 = ap_pt(r + 1, cols[c + 1]), ap_pt(r + 1, cols[c])
            sw = "goblin_apron" if (r + c) % 3 else "leather_cream"
            mb.quad(p3, p2, p1, p0, sw, tone=2 if r < 2 else 1, group="Apron", facing=(0, -1, 0))
    # top hem, neck straps
    mb.beam((-0.062, -0.09, 0.408), (0.062, -0.09, 0.408), 0.022, 0.014, "goblin_apron_dark", up=(0, 1, 0), group="Apron")
    for sx in (-1, 1):
        mb.beam((sx * 0.05, -0.09, 0.41), (sx * 0.058, 0.025, 0.468), 0.02, 0.012, "goblin_apron_dark", up=(1, 0, 0), group="Apron")
    # pocket with a gold button and two stitches
    yp = -0.142
    mb.quad((-0.05, yp, 0.188), (0.05, yp, 0.188), (0.05, yp, 0.256), (-0.05, yp, 0.256), "goblin_apron_dark", tone=1, group="Apron", facing=(0, -1, 0))
    mb.box((0.0, yp - 0.004, 0.248), (0.026, 0.01, 0.02), "goblin_apron", tone=2, group="Apron")
    mb.octa((0.0, yp - 0.01, 0.246), (0.009, 0.006, 0.009), "trim_gold", tone=2, group="Apron")
    # apron waist ties (a little bow at the back-left hip)
    for sx in (-1, 1):
        mb.beam((sx * 0.09, -0.085, 0.284), (sx * 0.096, 0.075, 0.288), 0.02, 0.012, "goblin_apron_dark", up=(0, 0, 1), group="Apron")
    mb.octa((0.108, 0.086, 0.288), (0.024, 0.02, 0.024), "goblin_apron_dark", group="Apron")
    # belt, gold buckle, pouch
    belt_pts = [(0.115 * math.cos(2 * math.pi * k / 12), 0.0 + 0.104 * math.sin(2 * math.pi * k / 12), 0.272) for k in range(13)]
    mb.tube(belt_pts, 0.014, sides=5, swatch="leather_strap", group="Apron")
    mb.box((0.0, -0.118, 0.272), (0.044, 0.018, 0.038), "trim_gold", tone=2, group="Apron")
    mb.box((0.0, -0.128, 0.272), (0.02, 0.012, 0.018), "leather_strap", group="Apron")
    mb.ellipsoid((0.118, -0.012, 0.232), (0.038, 0.034, 0.044), segs=7, rings=3, swatch="leather_tan", group="Apron")
    mb.ellipsoid((0.12, -0.036, 0.252), (0.036, 0.02, 0.022), segs=6, rings=2, swatch="leather_dark", group="Apron")
    mb.octa((0.12, -0.056, 0.248), (0.01, 0.007, 0.01), "trim_gold", tone=2, group="Apron")
    # ------------------------------------------------------------------ necklace + tooth pendant
    chain = [(0.07 * math.cos(2 * math.pi * k / 10), -0.03 + 0.06 * math.sin(2 * math.pi * k / 10), 0.432 - 0.03 * max(0.0, -math.sin(2 * math.pi * k / 10))) for k in range(11)]
    mb.tube(chain, 0.0075, sides=5, swatch="trim_gold", group="Torso")
    mb.tube([(0, -0.098, 0.402), (0, -0.128, 0.386)], 0.005, sides=4, swatch="twine_pale", group="Torso")
    mb.tube([(0, -0.13, 0.394), (0, -0.142, 0.352)], [0.013, 0.002], sides=5, swatch="goblin_tooth", tone=2, group="Torso")
    # ------------------------------------------------------------------ arms
    # goblin's right arm (viewer's left): raised, holding a glowing potion
    S_l, E_l, W_l, H_l = V((-0.122, 0.005, 0.432)), V((-0.19, -0.052, 0.408)), V((-0.218, -0.138, 0.478)), V((-0.224, -0.165, 0.508))
    for S_, E_, W_, H_, sx in ((S_l, E_l, W_l, H_l, -1),):
        mb.tube([S_, lerp(S_, E_, 0.58)], [0.054, 0.048], sides=8, swatch="goblin_sleeve", group="Arms")
        mb.tube([lerp(S_, E_, 0.52), lerp(S_, E_, 0.68)], [0.05, 0.046], sides=8, swatch="leather_tan", group="Arms", caps=False)
        mb.tube([lerp(S_, E_, 0.6), E_], [0.027, 0.025], sides=6, swatch="goblin_skin", group="Arms")
        mb.ellipsoid(E_, (0.028, 0.028, 0.028), segs=6, rings=3, swatch="goblin_skin", group="Arms")
        mb.tube([E_, W_], [0.025, 0.021], sides=6, swatch="goblin_skin", group="Arms")
        mb.ellipsoid(H_, (0.034, 0.028, 0.03), segs=7, rings=3, swatch="goblin_skin", group="Arms")
        # fingers wrapped around the flask
        for k in range(4):
            fx = H_.x - 0.026 + k * 0.017
            mb.tube([(fx, H_.y - 0.012, H_.z - 0.008), (fx, H_.y - 0.042, H_.z + 0.004), (fx + 0.002, H_.y - 0.044, H_.z + 0.026)],
                    [0.0095, 0.0095, 0.006], sides=5, swatch="goblin_skin", group="Arms")
        mb.tube([(H_.x + 0.03, H_.y - 0.004, H_.z - 0.004), (H_.x + 0.04, H_.y - 0.036, H_.z + 0.03)], [0.011, 0.007], sides=5, swatch="goblin_skin_light", group="Arms")
    # potion flask in the raised hand
    bc = V((-0.224, -0.197, 0.592))
    mb.tube([(bc.x, bc.y, bc.z - 0.052), (bc.x, bc.y, bc.z - 0.04)], [0.036, 0.04], sides=8, swatch="glass_teal", group="Bottle", caps=True)
    mb.ellipsoid(bc, (0.039, 0.039, 0.042), segs=9, rings=5, swatch="emit_potion_cyan", tone=2, group="Bottle")
    mb.tube([(bc.x, bc.y, bc.z + 0.034), (bc.x, bc.y, bc.z + 0.056)], [0.022, 0.016], sides=8, swatch="glass_pale", group="Bottle", caps=False)
    mb.tube([(bc.x, bc.y, bc.z + 0.054), (bc.x, bc.y, bc.z + 0.076)], [0.015, 0.017], sides=7, swatch="cork", group="Bottle", caps=True)
    mb.box((bc.x, bc.y - 0.04, bc.z - 0.002), (0.028, 0.006, 0.026), "label_parchment", tone=2, group="Bottle")
    mb.octa((bc.x, bc.y - 0.045, bc.z - 0.002), (0.007, 0.004, 0.007), "label_wax", tone=2, group="Bottle")
    # goblin's left arm (viewer's right): open-palm welcome gesture
    S_r, E_r, W_r, H_r = V((0.122, 0.005, 0.432)), V((0.198, -0.028, 0.368)), V((0.248, -0.098, 0.372)), V((0.264, -0.13, 0.376))
    mb.tube([S_r, lerp(S_r, E_r, 0.58)], [0.054, 0.048], sides=8, swatch="goblin_sleeve", group="Arms")
    mb.tube([lerp(S_r, E_r, 0.52), lerp(S_r, E_r, 0.68)], [0.05, 0.046], sides=8, swatch="leather_tan", group="Arms", caps=False)
    mb.tube([lerp(S_r, E_r, 0.6), E_r], [0.027, 0.025], sides=6, swatch="goblin_skin", group="Arms")
    mb.ellipsoid(E_r, (0.028, 0.028, 0.028), segs=6, rings=3, swatch="goblin_skin", group="Arms")
    mb.tube([E_r, W_r], [0.025, 0.021], sides=6, swatch="goblin_skin", group="Arms")
    mb.ellipsoid(H_r, (0.032, 0.036, 0.018), segs=7, rings=3, swatch="goblin_skin_light", group="Arms", rot=(0, 0, 35))
    for k, dx in enumerate((-0.026, -0.009, 0.009, 0.025)):
        b0 = H_r + Vector((dx, -0.028, 0.004))
        b1 = H_r + Vector((dx * 1.45 + 0.004, -0.066, 0.018))
        b2 = H_r + Vector((dx * 1.6 + 0.006, -0.092, 0.036))
        mb.tube([b0, b1, b2], [0.0095, 0.009, 0.0055], sides=5, swatch="goblin_skin", group="Arms")
    mb.tube([H_r + Vector((-0.026, -0.004, 0.006)), H_r + Vector((-0.048, -0.028, 0.026)), H_r + Vector((-0.05, -0.046, 0.04))],
            [0.011, 0.01, 0.006], sides=5, swatch="goblin_skin", group="Arms")
    obj = mb.finish(C_GOBLIN, MATS, location=S.GOBLIN_POS, rot_z=S.GOBLIN_ROT_Z_DEG, parent=root,
                    props={"part": "goblin_merchant", "facing": "toward camera, slightly toward the campfire side"})
    return obj


# ===========================================================================
# Market clutter (single palette mesh props)
# ===========================================================================
def add_barrel(mb, cx, cy, cz, h=0.33, r=0.105, sw="wood_red", sw2="wood_plank"):
    rings = [(0.0, r * 0.84), (h * 0.28, r * 0.97), (h * 0.55, r * 1.0), (h * 0.82, r * 0.95), (h, r * 0.84)]
    pts = [(cx, cy, cz + z) for z, _ in rings]
    mb.tube(pts, [rr for _, rr in rings], sides=10, swatch=sw, caps=True, cap_swatch=sw2, phase=math.pi / 10,
            seg_swatches=[sw2, sw, sw2, sw])
    for zf in (0.17, 0.80):
        zz = cz + h * zf
        rr = r * (0.94 + 0.08 * math.sin(math.pi * zf))
        mb.tube([(cx, cy, zz - 0.014), (cx, cy, zz + 0.014)], [rr + 0.004, rr + 0.004], sides=10, swatch="iron_dark", tone=1, caps=False, phase=math.pi / 10)
    # plank line across the lid
    mb.box((cx, cy, cz + h + 0.002), (r * 1.5, 0.012, 0.006), "wood_dark", tone=1, rot_z=25)


def add_pumpkin(mb, cx, cy, cz, r=0.08, rot=0.0):
    mb.ellipsoid((cx, cy, cz + r * 0.74), (r, r, r * 0.76), segs=8, rings=4, swatch="pumpkin", phase=rot)
    # crease ribs: two darker crescent bands wrapped over the top
    for k in range(2):
        a = rot + k * math.pi / 2 + 0.3
        dx, dy = math.cos(a) * r * 0.52, math.sin(a) * r * 0.52
        mb.ellipsoid((cx + dx, cy + dy, cz + r * 0.76), (r * 0.26, r * 0.9, r * 0.72), segs=5, rings=3, swatch="pumpkin_dark", rot=(0, 0, math.degrees(a) + 90))
    top = cz + r * 1.48
    mb.tube([(cx, cy, top - 0.01), (cx + 0.006, cy - 0.004, top + 0.035), (cx + 0.022, cy - 0.012, top + 0.055)], [0.016, 0.012, 0.008], sides=5, swatch="stem_green")
    add_leaf(mb, (cx + 0.012, cy - 0.008, top + 0.03), (cx + 0.065, cy - 0.02, top + 0.045), 0.02, "leaf_green")


def build_props():
    objs = []
    gz = S.GROUND_Z
    # ---- barrels -----------------------------------------------------------
    mb = K.MeshBuilder("Prop_Barrel_L")
    add_barrel(mb, -0.85, -0.16, gz, h=0.33, r=0.108)
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "barrel", "supports": "Goods_CrateFruit_05"}))
    # ---- pumpkins ----------------------------------------------------------
    mb = K.MeshBuilder("Prop_Pumpkins")
    add_pumpkin(mb, -0.56, -0.50, gz, 0.082, rot=0.3)
    add_pumpkin(mb, -0.43, -0.55, gz, 0.058, rot=1.1)
    add_pumpkin(mb, -0.30, -0.60, gz, 0.07, rot=0.5)
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "pumpkins", "count": 3}))
    # ---- sacks -------------------------------------------------------------
    mb = K.MeshBuilder("Prop_Sacks")
    # open grain sack
    cx, cy = -0.875, -0.51
    mb.tube([(cx, cy, gz), (cx, cy, gz + 0.045), (cx, cy, gz + 0.15), (cx, cy, gz + 0.215), (cx, cy, gz + 0.245)],
            [0.078, 0.098, 0.103, 0.086, 0.092], sides=9, swatch="sack_burlap", caps=True, cap_swatch="hay", phase=0.2)
    # rolled rim
    rim = [(cx + 0.092 * math.cos(2 * math.pi * k / 9), cy + 0.092 * math.sin(2 * math.pi * k / 9), gz + 0.242) for k in range(10)]
    mb.tube(rim, 0.02, sides=5, swatch="sack_dark", tone=1)
    # grain heap
    mb.ellipsoid((cx, cy, gz + 0.235), (0.072, 0.072, 0.03), segs=8, rings=3, swatch="hay", tone=2)
    # patch
    mb.quad((cx - 0.03, cy - 0.103, gz + 0.08), (cx + 0.035, cy - 0.106, gz + 0.08), (cx + 0.032, cy - 0.101, gz + 0.135), (cx - 0.032, cy - 0.099, gz + 0.135),
            "sack_patch", tone=1, facing=(0, -1, 0))
    # slumped tied sack
    sx_, sy_ = -0.70, -0.615
    mb.ellipsoid((sx_, sy_, gz + 0.078), (0.11, 0.088, 0.08), segs=9, rings=4, swatch="sack_burlap", rot=(0, 10, 32))
    mb.tube([(sx_ + 0.074, sy_ + 0.046, gz + 0.13), (sx_ + 0.108, sy_ + 0.068, gz + 0.165), (sx_ + 0.122, sy_ + 0.08, gz + 0.185)],
            [0.036, 0.026, 0.04], sides=7, swatch="sack_dark", tone=1)
    mb.tube([(sx_ + 0.095, sy_ + 0.06, gz + 0.148), (sx_ + 0.1, sy_ + 0.064, gz + 0.158)], [0.034, 0.034], sides=7, swatch="rope_twine", caps=False)
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "sacks", "count": 2}))
    # ---- ginger cat by the fire -------------------------------------------
    mb = K.MeshBuilder("Prop_Cat")
    cat_parts = []
    mb.ellipsoid((0, 0.022, 0.072), (0.056, 0.062, 0.072), segs=8, rings=4, swatch="cat_orange")
    mb.ellipsoid((0, -0.028, 0.098), (0.04, 0.042, 0.06), segs=8, rings=4, swatch="cat_orange")
    for sx in (-1, 1):
        mb.tube([(sx * 0.021, -0.05, 0.10), (sx * 0.022, -0.062, 0.05), (sx * 0.022, -0.066, 0.012)], [0.016, 0.0145, 0.015], sides=6, swatch="cat_orange")
        mb.ellipsoid((sx * 0.022, -0.072, 0.012), (0.018, 0.022, 0.012), segs=6, rings=2, swatch="cat_cream")
    mb.ellipsoid((0, -0.046, 0.158), (0.044, 0.041, 0.038), segs=9, rings=4, swatch="cat_orange")
    mb.ellipsoid((0, -0.08, 0.148), (0.022, 0.018, 0.015), segs=6, rings=3, swatch="cat_cream")
    mb.octa((0, -0.096, 0.152), (0.007, 0.005, 0.006), "cat_nose", tone=2)
    for sx in (-1, 1):
        mb.tube([(sx * 0.027, -0.036, 0.182), (sx * 0.036, -0.032, 0.228)], [0.019, 0.0], sides=4, swatch="cat_orange", up_hint=(0, 1, 0))
        mb.tube([(sx * 0.027, -0.044, 0.184), (sx * 0.033, -0.042, 0.213)], [0.011, 0.0], sides=3, swatch="cat_cream", up_hint=(0, 1, 0))
        mb.ellipsoid((sx * 0.017, -0.083, 0.164), (0.0085, 0.006, 0.0095), segs=5, rings=2, swatch="cat_eye", tone=2)
    # darker tabby stripes over the back
    for k, yy in enumerate((0.02, 0.045, 0.07)):
        mb.box((0, yy, 0.072 + 0.07 - 0.012 * k), (0.07 - 0.008 * k, 0.012, 0.012), "cat_dark", tone=1, rot_z=0)
    # curled tail
    mb.tube([(0, 0.072, 0.03), (0.045, 0.07, 0.022), (0.082, 0.03, 0.02), (0.086, -0.02, 0.024), (0.066, -0.064, 0.034), (0.036, -0.082, 0.046)],
            [0.017, 0.017, 0.016, 0.015, 0.014, 0.008], sides=6, swatch="cat_orange")
    mb.ellipsoid((0.033, -0.085, 0.048), (0.012, 0.014, 0.012), segs=5, rings=2, swatch="cat_cream")
    objs.append(mb.finish(C_PROPS, MATS, location=(0.86, -0.665, gz), parent=root, rot_z=-78.0, props={"part": "cat"}))
    # ---- coins and a coin pouch at the goblin's feet -----------------------
    mb = K.MeshBuilder("Prop_Coins")
    rngc = random.Random(77)
    gx, gy = 0.135, -0.265
    for k in range(8):
        a = 2 * math.pi * k / 8 + 0.3
        rr = 0.035 + 0.04 * (k % 3) / 2.0
        cx_, cy_ = gx + rr * math.cos(a), gy + rr * 0.7 * math.sin(a)
        zz = gz + rngc.uniform(0.004, 0.02)
        tilt = rngc.uniform(-0.12, 0.12)
        mb.tube([(cx_, cy_, zz), (cx_, cy_, zz + 0.007)], [0.021, 0.021], sides=7, swatch="trim_gold", tone=2, caps=True, cap_swatch="trim_gold")
        # stamp on the top face
        mb.octa((cx_, cy_, zz + 0.008), (0.008, 0.008, 0.003), "gold_dark", tone=1)
    # small pouch on its side
    mb.ellipsoid((gx + 0.075, gy - 0.03, gz + 0.032), (0.04, 0.036, 0.034), segs=8, rings=3, swatch="leather_tan", rot=(0, 20, 30))
    mb.tube([(gx + 0.106, gy - 0.048, gz + 0.05), (gx + 0.13, gy - 0.058, gz + 0.07)], [0.02, 0.028], sides=7, swatch="leather_dark", tone=1)
    mb.tube([(gx + 0.113, gy - 0.051, gz + 0.056), (gx + 0.117, gy - 0.053, gz + 0.06)], [0.022, 0.022], sides=7, swatch="rope_twine", caps=False)
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "coins", "coins": 8}))
    # ---- hanging garlic and herbs under the awning corners ----------------
    mb = K.MeshBuilder("Prop_Herbs_Garlic")
    hx, hy, hz = -0.873, 0.03, 0.905
    mb.tube([(hx, hy, hz), (hx, hy, hz - 0.06), (hx + 0.004, hy, hz - 0.09)], 0.006, sides=4, swatch="rope_twine")
    mb.octa((hx, hy, hz - 0.07), (0.018, 0.018, 0.022), "rope_twine", tone=1)
    for k, (dx, dz, rr) in enumerate(((-0.022, -0.115, 0.03), (0.02, -0.13, 0.032), (0.0, -0.165, 0.034), (0.012, -0.205, 0.028))):
        mb.ellipsoid((hx + dx, hy, hz + dz), (rr, rr, rr * 1.05), segs=7, rings=3, swatch="garlic_white", phase=0.4 * k)
        mb.cone((hx + dx, hy, hz + dz + rr * 0.7), (hx + dx + 0.004, hy, hz + dz + rr * 1.35), 0.007, sides=4, swatch="herb_dry")
        mb.tube([(hx + dx * 0.5, hy, hz - 0.07 + (dz + 0.05) * 0.3), (hx + dx, hy, hz + dz + rr * 0.7)], 0.004, sides=4, swatch="rope_twine")
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "garlic_braid"}))
    mb = K.MeshBuilder("Prop_Herbs_Herbs")
    hx, hy, hz = 0.873, 0.03, 0.905
    mb.tube([(hx, hy, hz), (hx, hy, hz - 0.07)], 0.006, sides=4, swatch="rope_twine")
    mb.octa((hx, hy, hz - 0.075), (0.02, 0.02, 0.018), "rope_twine", tone=1)
    for k, (ang, sw, ln) in enumerate(((0.0, "herb_green", 0.14), (0.9, "herb_dry", 0.125), (-0.9, "herb_green", 0.12), (2.0, "herb_dry", 0.11), (-2.2, "herb_green", 0.13))):
        dx, dy = 0.035 * math.sin(ang), 0.03 * math.cos(ang)
        mb.tube([(hx, hy, hz - 0.09), (hx + dx * 0.6, hy + dy * 0.6, hz - 0.09 - ln * 0.5), (hx + dx, hy + dy, hz - 0.09 - ln)],
                [0.016, 0.022, 0.006], sides=5, swatch=sw)
    objs.append(mb.finish(C_PROPS, MATS, parent=root, props={"part": "herb_bundle"}))
    return objs


# ===========================================================================
# Cameras
# ===========================================================================
def collect_diorama_points():
    """World-space vertices of every rendered diorama mesh, goods instances included."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for di in dg.object_instances:
        obj = di.object
        if obj.type != "MESH":
            continue
        mw = di.matrix_world
        me = obj.data
        for v in me.vertices:
            pts.append(mw @ v.co)
    return pts


def ndc_extents(cam, pts):
    xs, ys = [], []
    for p in pts:
        co = world_to_camera_view(scene, cam, p)
        xs.append(co.x)
        ys.append(co.y)
    return min(xs), max(xs), min(ys), max(ys)


def fit_perspective_camera(name, pts, target, direction, lens, res_x, res_y, margin_x=0.035, margin_y=0.05):
    cam_data = bpy.data.cameras.new(name)
    cam = bpy.data.objects.new(name, cam_data)
    C_STUDIO.objects.link(cam)
    cam_data.type = "PERSP"
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.sensor_fit = "HORIZONTAL"
    dirv = Vector(direction).normalized()
    tgt = Vector(target)
    hfov = 2.0 * math.atan(18.0 / lens)
    vfov = 2.0 * math.atan((18.0 * res_y / res_x) / lens)
    dist = 4.0
    for _ in range(8):
        lo, hi = 1.0, 14.0
        for _ in range(36):
            mid = 0.5 * (lo + hi)
            cam.location = tgt + dirv * mid
            cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
            bpy.context.view_layer.update()
            x0, x1, y0, y1 = ndc_extents(cam, pts)
            if x0 >= margin_x and x1 <= 1.0 - margin_x and y0 >= margin_y and y1 <= 1.0 - margin_y:
                hi = mid
            else:
                lo = mid
        dist = hi
        cam.location = tgt + dirv * dist
        cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()
        x0, x1, y0, y1 = ndc_extents(cam, pts)
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        w = 2.0 * dist * math.tan(hfov / 2.0)
        h = 2.0 * dist * math.tan(vfov / 2.0)
        rot = cam.matrix_world.to_3x3()
        right = rot @ Vector((1, 0, 0))
        up = rot @ Vector((0, 1, 0))
        tgt = tgt + right * ((cx - 0.5) * w) + up * ((cy - 0.5) * h)
        if abs(cx - 0.5) < 0.0015 and abs(cy - 0.5) < 0.0015:
            break
    cam.location = tgt + dirv * dist
    cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    x0, x1, y0, y1 = ndc_extents(cam, pts)
    spec = S.CAMERAS[name]
    cam["res_x"] = spec["res_x"]
    cam["res_y"] = spec["res_y"]
    cam["exposure"] = spec["exposure"]
    cam["lens_mm"] = lens
    cam["direction"] = [round(v, 6) for v in dirv]
    cam["target"] = [round(v, 6) for v in tgt]
    cam["distance"] = round(dist, 6)
    cam["ndc_bounds"] = [round(x0, 5), round(x1, 5), round(y0, 5), round(y1, 5)]
    return cam


def setup_cameras(pts):
    # ---- hero: three-quarter view from the front-right, fitted to the card ----
    az, el = math.radians(22.0), math.radians(13.5)
    d_hero = (math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))
    cam_hero = fit_perspective_camera("Cam_Hero", pts, (0.0, 0.02, 0.70), d_hero, 50.0, 1600, 1000, 0.022, 0.03)
    # ---- detail: close-up of the goblin, fruit crates, sausages and potions ----
    cam_d = bpy.data.objects.new("Cam_Detail", bpy.data.cameras.new("Cam_Detail"))
    C_STUDIO.objects.link(cam_d)
    cam_d.data.lens = 50.0
    cam_d.data.sensor_width = 36.0
    cam_d.location = (-0.72, -2.25, 1.08)
    cam_d.rotation_euler = (Vector((-0.02, 0.02, 0.52)) - Vector(cam_d.location)).to_track_quat("-Z", "Y").to_euler()
    cam_d["res_x"], cam_d["res_y"], cam_d["exposure"] = 1600, 1000, 0.0
    # ---- lanterns: straight-on orthographic front elevation of the catenary ----
    cam_l = bpy.data.objects.new("Cam_Lanterns", bpy.data.cameras.new("Cam_Lanterns"))
    C_STUDIO.objects.link(cam_l)
    cam_l.data.type = "ORTHO"
    cam_l.data.ortho_scale = 2.94
    cam_l.data.sensor_fit = "HORIZONTAL"
    cam_l.location = (0.0, -6.0, 0.90)
    cam_l.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    cam_l["res_x"], cam_l["res_y"], cam_l["exposure"] = 1400, 1000, 0.0
    scene.camera = cam_hero
    return cam_hero, cam_d, cam_l


# ===========================================================================
# Main assembly
# ===========================================================================
def build_all():
    setup_world()
    setup_lights()
    setup_compositor()
    setup_render()
    build_base()
    cobble_info = build_cobbles()
    for spec in S.STALL_SPECS:
        build_stall(spec)
    empties = build_goods()
    lanterns = build_lanterns()
    flames, light = build_campfire()
    goblin = build_goblin()
    props = build_props()
    scene.frame_set(S.FRAME_START)
    pts = collect_diorama_points()
    cams = setup_cameras(pts)
    print("POINTS", len(pts), "HERO", {k: cams[0][k] for k in ("target", "distance", "ndc_bounds")})
    bpy.context.view_layer.update()
    print(f"BUILT base + {len(cobble_info)} cobbles + {len(S.STALL_SPECS)} stalls + {len(empties)} goods instances + {len(lanterns)} lanterns + campfire + goblin ({K.tri_count(goblin)} tris) + {len(props)} props")


if __name__ == "__main__":
    build_all()
    bpy.context.view_layer.update()
    print("SAVED", bpy.ops.wm.save_as_mainfile(filepath=str(S.BLEND_PATH)))
