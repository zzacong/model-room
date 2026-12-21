"""Build The Verdant Crucible: a low-poly isometric alchemist's workshop diorama.

Run: Blender -b --factory-startup --python scripts/build_workshop.py

Everything is generated from code: a chamfered 2.0 x 2.0 x 0.15 m stone-tile
plinth, two perpendicular 1.6 m plank walls with timber framing, a hearth and
iron cauldron bubbling with emissive green elixir, a cluttered workbench, a
bookcase of tilted books, exactly twelve potion bottles in five colours, a
hanging lantern with a real warm point light, a cool blue fill rig, black world
and an orthographic isometric camera (elevation 35.264 deg, azimuth 45 deg).

Geometry (collection `AlchemistsWorkshop`, child collection `Props`) and studio
(collection `Studio`) are kept apart so the GLB export ships only the diorama.
Every polygon is flat shaded.
"""
import sys
from math import atan2, cos, degrees, pi, radians, sin, sqrt
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workshop_kit import (  # noqa: E402
    BOX_FACES, I4, MAT, PALETTE, TWO_PI, Z_AXIS, MeshBuilder, build_materials,
    clamp, frame_matrix, hash01, hex_lin, rot_x, rot_y, rot_z, trans, tri_count,
)


def use_cycles_gpu():
    """Render on the Metal GPU when available, falling back to CPU."""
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
    except Exception as exc:  # pragma: no cover - host dependent
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


ROOT = Path(__file__).resolve().parent.parent
SCENE_FILE = str(ROOT / "scene.blend")

# ---------------------------------------------------------------------------
# Layout constants (metres, Blender Z-up)
# ---------------------------------------------------------------------------
FLOOR_Z = 0.15            # top of the stone-tile base
BASE_HALF = 1.0           # 2.0 x 2.0 m footprint
BASE_BED_H = 0.138        # top of the bevelled bed; tiles rise to exactly 0.15
CHAMFER = 0.022           # 45-degree chamfer on all twelve slab edges
TILE_EDGE = 0.956         # tile field half-size
WALL_H = 1.6              # plank + frame height above FLOOR_Z
WALL_PLANK_X = -0.888     # left wall plank-face plane (world x)
WALL_PLANK_Y = 0.888      # right wall plank-face plane (world y)
WALL_SIDE = (-0.978, 0.978)  # outer faces of the two walls

# Wall frames: local +x runs along the wall, local +z is up, local +y points
# out through the wall (into the room is local -y).
WALL_L = frame_matrix((WALL_PLANK_X, -1.0, FLOOR_Z), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
WALL_R = frame_matrix((-1.0, WALL_PLANK_Y, FLOOR_Z), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))

# Hero props anchors
CAULDRON_XY = (-0.30, 0.28)
HEARTH_H = 0.095
BENCH_XY = (-0.648, -0.34)
BENCH_TOP = 0.54          # above FLOOR_Z -> world 0.69
BENCH_ROT = 90.0
SHELF_W = 0.64
SHELF_S = [0.070, 0.388, 0.668, 0.948]      # shelf top surfaces (local z above FLOOR_Z)
SHELF_CLEAR = [0.318, 0.258, 0.254, 0.227]  # clear height under the next board
SHELF_INNER_X = 0.285
SHELF_FRONT_Y = -0.205
SHELF_BACK_Y = -0.022
LANTERN_Y = -0.30
LANTERN_Z = 1.42          # local z above FLOOR_Z -> world 1.57 bracket arm height
LANTERN_REACH = 0.335
LANTERN_DROP = 0.33       # flame centre below bracket origin
SHELF_WALL_CENTRE = 1.47  # WALL_L local x for the jar shelf (world y = 0.47)
LANTERN_MATRIX = frame_matrix((WALL_PLANK_X, LANTERN_Y, FLOOR_Z + LANTERN_Z), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
LANTERN_FLAME_WORLD = Vector((WALL_PLANK_X + LANTERN_REACH, LANTERN_Y, FLOOR_Z + LANTERN_Z - LANTERN_DROP))
CAULDRON_MATRIX = trans(CAULDRON_XY[0], CAULDRON_XY[1], FLOOR_Z)
BENCH_MATRIX = trans(BENCH_XY[0], BENCH_XY[1], FLOOR_Z) @ rot_z(BENCH_ROT)
BOOKSHELF_MATRIX = WALL_R @ trans(0.82, 0.0, 0.0)   # world (-0.18, 0.888, 0.15)


def world_of(M, x, y, z):
    return M @ Vector((x, y, z))


def circ(r, a_deg, z):
    a = radians(a_deg)
    return Vector((r * cos(a), r * sin(a), z))


# ---------------------------------------------------------------------------
# Base plinth: chamfered bed + stone tiles
# ---------------------------------------------------------------------------
TILE_TONES = ["Stone_Tile_Slate", "Stone_Tile_Blue", "Stone_Tile_Mauve", "Stone_Tile_Light", "Stone_Tile_Dark"]


def build_base(collection, root):
    mb = MeshBuilder("Base_Plinth")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= 2.0 * BASE_HALF
        v.co.y *= 2.0 * BASE_HALF
        v.co.z = v.co.z * BASE_BED_H + BASE_BED_H * 0.5
    bmesh.ops.bevel(bm, geom=bm.edges[:] + bm.verts[:], offset=CHAMFER, offset_type="OFFSET",
                    segments=1, profile=0.5, affect="EDGES", clamp_overlap=True)
    bm.normal_update()
    bm.verts.index_update()
    bverts = [v.co.copy() for v in bm.verts]
    for f in bm.faces:
        n = f.normal
        if n.z > 0.9:
            mat = "Stone_Grout"
        elif n.z < -0.9:
            mat = "Stone_Base_Dark"
        elif abs(n.z) > 0.3:
            mat = "Stone_Rim_Hi" if n.z > 0 else "Stone_Base_Mid"
        elif abs(n.x) < 0.9 and abs(n.y) < 0.9:
            mat = "Stone_Base_Dark"          # vertical corner chamfers
        elif abs(n.x) > abs(n.y):
            mat = "Stone_Base_Light" if n.x > 0 else "Stone_Base_Mid"
        else:
            mat = "Stone_Base_Light" if n.y > 0 else "Stone_Base_Mid"
        mb.add(bverts, [tuple(v.index for v in f.verts)], mat)
    bm.free()

    # 8 x 8 tile field; tops sit between 0.145 and 0.150 m.
    n = 8
    cell = 2.0 * TILE_EDGE / n
    gap = 0.006
    for i in range(n):
        for j in range(n):
            x0 = -TILE_EDGE + i * cell + gap
            x1 = -TILE_EDGE + (i + 1) * cell - gap
            y0 = -TILE_EDGE + j * cell + gap
            y1 = -TILE_EDGE + (j + 1) * cell - gap
            h = hash01(i * 3.1 + 0.7, j * 5.3 + 1.9)
            top = 0.150 - 0.005 * h
            if i == 4 and j == 3:
                top = 0.150
            tone = TILE_TONES[int(hash01(i * 1.7 + 4.0, j * 2.3 + 0.5) * len(TILE_TONES)) % len(TILE_TONES)]
            if (i + j) % 2 == 0 and tone == "Stone_Tile_Dark":
                tone = "Stone_Tile_Slate"
            poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            mb.prism(I4, poly, 0.132, top, "Stone_Grout", mat_top=tone)
    obj = mb.build("Base_Plinth", collection, root, props={
        "role": "base", "width_m": 2.0, "depth_m": 2.0, "thickness_m": 0.15, "chamfer_m": CHAMFER,
    })
    return obj


# ---------------------------------------------------------------------------
# Walls
# ---------------------------------------------------------------------------
def build_wall(name, frame, collection, root, variant):
    mb = MeshBuilder(name)
    H = WALL_H
    # backing boards visible through the plank gaps
    mb.box(I4, (1.0, 0.062, H * 0.5), (2.0, 0.056, H), "Wood_Dark")
    widths = ([0.29, 0.36, 0.32, 0.35, 0.33, 0.35] if variant == 0
              else [0.34, 0.31, 0.36, 0.30, 0.34, 0.35])
    tones = (["Wood_Plank_A", "Wood_Plank_B", "Wood_Plank_C", "Wood_Plank_D", "Wood_Plank_B", "Wood_Plank_A"]
             if variant == 0 else
             ["Wood_Plank_C", "Wood_Plank_A", "Wood_Plank_D", "Wood_Plank_B", "Wood_Plank_C", "Wood_Plank_B"])
    proud = [0.0, 0.004, 0.001, 0.006, 0.002, 0.0]
    gap = 0.009
    x = 0.0
    for w, tone, p in zip(widths, tones, proud):
        xa = x + gap * 0.5
        xb = x + w - gap * 0.5
        mb.box(I4, ((xa + xb) * 0.5, (0.045 - p) * 0.5, H * 0.5), (xb - xa, 0.045 + p, H),
               {"all": tone, "front": tone, "top": "Wood_Mid", "back": "Wood_Dark"})
        x += w
    # skirting board
    mb.box(I4, (1.0, 0.030, 0.055), (2.0, 0.10, 0.11),
           {"all": "Wood_Post", "front": "Wood_Post_Hi", "top": "Wood_Post_Hi"})
    # top cap rail (outer face flush with the plinth edge)
    mb.box(I4, (1.0, 0.0275, H - 0.035), (2.0, 0.125, 0.07),
           {"all": "Wood_Post", "front": "Wood_Post_Hi", "top": "Wood_Mid", "bottom": "Wood_Dark"})
    # posts: corner, middle, outer end
    posts = ([(0.0, 0.10), (0.985, 0.06), (1.93, 0.07)] if variant == 0
             else [(0.0, 0.085), (0.965, 0.06), (1.94, 0.06)])
    for (px, pw) in posts:
        mb.box(I4, (px + pw * 0.5, 0.019, (H - 0.07) * 0.5), (pw, 0.082, H - 0.07),
               {"all": "Wood_Post", "front": "Wood_Post_Hi", "right": "Wood_Mid", "left": "Wood_Mid"})
    # middle rail
    mb.box(I4, (1.0, 0.023, 0.8225), (1.86, 0.074, 0.045),
           {"all": "Wood_Post", "front": "Wood_Post_Hi", "top": "Wood_Post_Hi"})
    obj = mb.build(name, collection, root, matrix=frame, props={
        "role": "wall", "height_m": WALL_H, "planks": len(widths), "variant": variant,
    })
    return obj


def add_octa(mb, M, center, r, mat, sy=1.0, sz=1.0, rot=None):
    c = Vector(center)
    pts = [Vector((r, 0, 0)), Vector((-r, 0, 0)), Vector((0, r * sy, 0)),
           Vector((0, -r * sy, 0)), Vector((0, 0, r * sz)), Vector((0, 0, -r * sz))]
    faces = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    if rot is not None:
        pts = [rot @ p for p in pts]
    mb.add([M @ (c + p) for p in pts], faces, mat)


# ---------------------------------------------------------------------------
# Hearth, cauldron, steam
# ---------------------------------------------------------------------------
def build_hearth(collection, root):
    mb = MeshBuilder("Prop_Hearth")
    a0 = 22.5
    oct_bot = [(0.255 * cos(radians(a0 + 45 * k)), 0.255 * sin(radians(a0 + 45 * k))) for k in range(8)]
    oct_top = [(0.212 * cos(radians(a0 + 45 * k)), 0.212 * sin(radians(a0 + 45 * k))) for k in range(8)]
    mb.prism(I4, oct_bot, 0.0, 0.048, "Stone_Pot_Dark", mat_top="Stone_Pot_Dark",
             side_mats=["Stone_Pot_Dark", "Slate_Rock_Dark", "Stone_Pot_Dark", "Slate_Rock_Dark"])
    mb.prism(I4, oct_top, 0.048, HEARTH_H, "Stone_Pot", mat_top="Stone_Pot",
             side_mats=["Stone_Pot_Dark", "Stone_Pot"])
    # glowing ember bed under the pot
    dec = [(0.155 * cos(radians(18 + 36 * k)), 0.155 * sin(radians(18 + 36 * k))) for k in range(10)]
    mb.prism(I4, dec, HEARTH_H, HEARTH_H + 0.004, "Emit_Embers", mat_top="Emit_Embers")
    # six radial logs poking out from under the cauldron belly
    for k in range(6):
        a = -67.5 + k * 60.0
        p1 = circ(0.045, a, 0.126)
        p2 = circ(0.262, a, 0.130)
        mb.cyl(I4, p1, p2, 0.031, 0.036, 6, "Bark", mat_top="Wood_End", mat_bottom="Wood_End")
    # ember chunks and a few charred coals between the logs
    embers = [(-0.170, -0.140, 0.030, "Emit_Embers"), (-0.095, -0.185, 0.026, "Emit_Embers"),
              (0.165, -0.150, 0.032, "Emit_Embers"), (0.195, 0.020, 0.028, "Emit_Embers"),
              (0.110, 0.180, 0.030, "Emit_Embers"), (-0.060, 0.195, 0.026, "Emit_Embers"),
              (-0.190, 0.075, 0.028, "Emit_Embers"), (0.045, -0.215, 0.024, "Iron_Dark"),
              (-0.135, -0.050, 0.022, "Iron_Dark"), (0.140, -0.070, 0.023, "Iron_Dark"),
              (0.060, 0.105, 0.021, "Iron_Dark"), (-0.085, 0.110, 0.022, "Iron_Dark")]
    for k, (ex, ey, er, mat) in enumerate(embers):
        add_octa(mb, I4, (ex, ey, HEARTH_H + 0.006 + er * 0.55), er, mat, sy=0.85, sz=0.8)
    return mb.build("Prop_Hearth", collection, root, matrix=CAULDRON_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Hearth with firewood and embers",
        "glow_z": HEARTH_H + 0.05,
    })


def build_cauldron(collection, root):
    mb = MeshBuilder("Prop_Cauldron")
    sides = 12
    phase = radians(15.0)
    zb = HEARTH_H + 0.055
    profile = [
        (0.100, zb), (0.155, zb + 0.035), (0.196, zb + 0.095), (0.207, zb + 0.155),
        (0.196, zb + 0.215), (0.178, zb + 0.248), (0.197, zb + 0.262),
        (0.172, zb + 0.262), (0.160, zb + 0.238),
    ]
    iron_bands = [
        ["Iron_Dark", "Iron_Dark", "Iron_Mid", "Iron_Dark"],
        ["Iron_Dark", "Iron_Mid", "Iron_Dark", "Iron_Mid"],
        ["Iron_Mid", "Iron_Dark", "Iron_Mid", "Iron_Hi"],
        ["Iron_Dark", "Iron_Mid", "Iron_Dark", "Iron_Mid"],
        ["Iron_Mid", "Iron_Dark", "Iron_Hi", "Iron_Dark"],
        ["Iron_Dark", "Iron_Mid", "Iron_Dark", "Iron_Mid"],
        ["Iron_Hi", "Iron_Mid", "Iron_Hi", "Iron_Mid"],
        ["Iron_Mid", "Iron_Dark", "Iron_Mid", "Iron_Dark"],
    ]

    def pot_mat(band, seg):
        palette = iron_bands[min(band, len(iron_bands) - 1)]
        return palette[(seg + band * 2) % len(palette)]

    mb.lathe(I4, (0.0, 0.0, 0.0), profile, sides, pot_mat, phase=phase, cap_bottom="Iron_Dark")
    # faceted elixir surface, slightly domed toward the middle
    liq = [(0.160, zb + 0.238), (0.100, zb + 0.244), (0.0, zb + 0.250)]

    def liq_mat(band, seg):
        return "Emit_Elixir"

    mb.lathe(I4, (0.0, 0.0, 0.0), liq, sides, liq_mat, phase=phase)
    # three stubby legs standing on the hearth
    for a in (75.0, 195.0, 315.0):
        p1 = circ(0.172, a, HEARTH_H)
        p2 = circ(0.130, a, zb + 0.055)
        mb.cyl(I4, p1, p2, 0.030, 0.024, 4, "Iron_Dark", mat_bottom="Iron_Dark", phase=radians(45 + a))
    # lug + hanging ring handles on the two screen-lateral sides
    for a in (45.0, 225.0):
        ar = radians(a)
        radial = Vector((cos(ar), sin(ar), 0.0))
        tangent = Vector((-sin(ar), cos(ar), 0.0))
        lug_c = radial * 0.196 + Vector((0.0, 0.0, zb + 0.232))
        lug_M = Matrix(((radial.x, tangent.x, 0.0, lug_c.x),
                        (radial.y, tangent.y, 0.0, lug_c.y),
                        (0.0, 0.0, 1.0, lug_c.z),
                        (0.0, 0.0, 0.0, 1.0)))
        mb.box(lug_M, (0.0, 0.0, 0.0), (0.040, 0.050, 0.052), "Iron_Dark")
        ring_c = radial * 0.222 + Vector((0.0, 0.0, zb + 0.182))
        angs = [radians(-55.0), radians(15.0), radians(85.0), radians(155.0)]
        pts = [ring_c + tangent * (0.046 * cos(t)) + Vector((0.0, 0.0, 0.046 * sin(t))) for t in angs]
        for p, q in zip(pts[:-1], pts[1:]):
            mb.beam(I4, p, q, 0.013, 0.013, "Iron_Mid", up=(radial.x, radial.y, 0.0))
    # bubbles rising out of the elixir
    liquid_top = zb + 0.246
    bubbles = [(-0.048, -0.038, 0.038), (0.030, -0.066, 0.029), (0.074, 0.016, 0.023),
               (-0.088, 0.042, 0.021), (0.008, 0.058, 0.033), (-0.014, -0.004, 0.025),
               (0.046, 0.078, 0.019), (-0.058, 0.088, 0.016), (0.090, -0.048, 0.017),
               (-0.104, -0.030, 0.015)]
    for k, (bx, by, br) in enumerate(bubbles):
        cz = liquid_top + br * 0.22 + 0.008 * hash01(k, 2.2)
        mb.ico(I4, (bx, by, cz), (br, br, br * 0.92), 1, "Emit_Bubble", jitter=0.05, seed=k * 3.3)
    # two small bubbles floating just above the surface (popping)
    mb.ico(I4, (0.020, -0.020, liquid_top + 0.085), (0.016, 0.016, 0.016), 1, "Emit_Bubble", jitter=0.04, seed=91.0)
    mb.ico(I4, (-0.050, 0.030, liquid_top + 0.125), (0.011, 0.011, 0.011), 1, "Emit_Bubble", jitter=0.04, seed=92.0)
    # elixir drips running down the outside of the rim
    for a, zl in ((-22.0, 0.062), (18.0, 0.046), (54.0, 0.036)):
        ar = radians(a)
        radial = Vector((cos(ar), sin(ar), 0.0))
        p_top = radial * 0.196 + Vector((0.0, 0.0, zb + 0.256))
        p_bot = radial * 0.203 + Vector((0.0, 0.0, zb + 0.256 - zl))
        mb.beam(I4, p_top, p_bot, 0.013, 0.007, "Emit_Elixir", up=(radial.x, radial.y, 0.0))
    return mb.build("Prop_Cauldron", collection, root, matrix=CAULDRON_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Iron cauldron with emissive green elixir",
        "liquid_z": FLOOR_Z + liquid_top, "bubble_count": len(bubbles),
    })


def build_steam(collection, root):
    mb = MeshBuilder("Prop_Steam_Wisps")
    zb = HEARTH_H + 0.055
    puffs = [
        # dx, dy, z, rx, ry, rz, subdiv
        (0.000, 0.000, zb + 0.325, 0.040, 0.038, 0.034, 1),
        (-0.026, 0.014, zb + 0.400, 0.054, 0.048, 0.044, 2),
        (0.020, -0.016, zb + 0.492, 0.064, 0.055, 0.050, 2),
        (-0.016, 0.008, zb + 0.598, 0.052, 0.046, 0.043, 2),
        (0.034, 0.022, zb + 0.694, 0.038, 0.035, 0.031, 1),
        (-0.044, -0.012, zb + 0.770, 0.030, 0.028, 0.026, 1),
        (0.008, -0.026, zb + 0.860, 0.024, 0.023, 0.022, 1),
    ]
    for k, (dx, dy, z, rx, ry, rz, sub) in enumerate(puffs):
        mb.ico(I4, (dx, dy, z), (rx, ry, rz), sub, "Emit_Steam", jitter=0.10, seed=17.0 + k * 5.1)
    return mb.build("Prop_Steam_Wisps", collection, root, matrix=CAULDRON_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Elixir steam puffs",
    })


# ---------------------------------------------------------------------------
# Workbench and its clutter
# ---------------------------------------------------------------------------
def build_workbench(collection, root):
    mb = MeshBuilder("Prop_Workbench")
    top = BENCH_TOP
    # three thick top planks along the bench length
    for yc, tone in ((-0.136, "Wood_Light"), (0.0, "Wood_Light_B"), (0.136, "Wood_Light")):
        mb.box(I4, (0.0, yc, top - 0.0225), (0.74, 0.133, 0.045),
               {"all": "Wood_Mid", "top": tone, "front": "Wood_Mid", "back": "Wood_Mid"})
    # legs
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(I4, (sx * 0.325, sy * 0.165, 0.2475), (0.058, 0.058, 0.495),
                   {"all": "Wood_Post", "front": "Wood_Mid", "right": "Wood_Mid", "left": "Wood_Mid"})
    # aprons
    for sy in (-1, 1):
        mb.box(I4, (0.0, sy * 0.180, 0.4625), (0.66, 0.028, 0.066), "Wood_Mid")
    for sx in (-1, 1):
        mb.box(I4, (sx * 0.325, 0.0, 0.4625), (0.028, 0.33, 0.066), "Wood_Mid")
    # drawer front + brass knob on the room-facing side
    mb.box(I4, (0.05, -0.197, 0.4625), (0.27, 0.022, 0.078), {"all": "Wood_Light", "top": "Wood_Light_B"})
    mb.cyl(I4, (0.05, -0.206, 0.4625), (0.05, -0.230, 0.4625), 0.017, 0.010, 8, "Brass",
           mat_top="Brass", mat_bottom="Brass")
    # lower shelf: two boards
    for yc in (-0.086, 0.086):
        mb.box(I4, (0.0, yc, 0.176), (0.64, 0.166, 0.028),
               {"all": "Wood_Mid", "top": "Wood_Light_B", "front": "Wood_Light_B"})
    # clutter stored on the lower shelf
    shelf_top = 0.190
    mb.box(I4, (-0.185, 0.0, shelf_top + 0.060), (0.19, 0.20, 0.12),
           {"all": "Wood_Mid", "top": "Wood_Light_B", "front": "Wood_Light_B"})
    for bx in (-0.26, -0.11):
        mb.box(I4, (bx, -0.101, shelf_top + 0.060), (0.028, 0.012, 0.124), "Wood_Dark")
    # two chunky books lying flat
    mb.box(I4, (0.165, 0.0, shelf_top + 0.018), (0.175, 0.125, 0.036), "Book_Plum")
    mb.box(I4, (0.150, 0.010, shelf_top + 0.052), (0.160, 0.112, 0.032), "Book_Ochre")
    # small clay jug
    mb.lathe(I4, (0.015, 0.0, shelf_top), [(0.032, 0.0), (0.050, 0.035), (0.048, 0.075), (0.026, 0.105),
                                           (0.024, 0.128), (0.032, 0.136), (0.022, 0.136)],
             8, lambda b, i: "Terracotta" if b < 4 else "Terracotta_Dark", cap_bottom="Terracotta_Dark")
    return mb.build("Prop_Workbench", collection, root, matrix=BENCH_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Workbench with drawer, lower shelf and stored clutter",
        "top_local_z": top, "top_world_z": FLOOR_Z + top,
        "top_half_x": 0.37, "top_half_y": 0.205,
    })


def bench_spot(bx, by):
    return BENCH_MATRIX @ trans(bx, by, BENCH_TOP)


def build_alembic(collection, root):
    mb = MeshBuilder("Prop_Alembic")
    for a in (90.0, 210.0, 330.0):
        mb.beam(I4, circ(0.064, a, 0.0065), circ(0.040, a, 0.084), 0.013, 0.013, "Iron_Dark")
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.034, 0.072), (0.048, 0.079), (0.048, 0.089), (0.034, 0.096)],
             8, lambda b, i: "Iron_Mid" if b != 1 else "Iron_Hi")
    # burner dish with glowing embers and a small flame
    mb.prism(I4, [(0.034 * cos(radians(22.5 + 45 * k)), 0.034 * sin(radians(22.5 + 45 * k))) for k in range(8)],
             0.004, 0.018, "Iron_Dark", mat_top="Iron_Dark")
    mb.prism(I4, [(0.025 * cos(radians(22.5 + 45 * k)), 0.025 * sin(radians(22.5 + 45 * k))) for k in range(8)],
             0.018, 0.021, "Emit_Embers", mat_top="Emit_Embers")
    add_octa(mb, I4, (0.0, 0.0, 0.038), 0.011, "Emit_Candle", sz=2.2)
    # glass flask
    flask = [(0.012, 0.086), (0.040, 0.094), (0.060, 0.120), (0.061, 0.142), (0.050, 0.164),
             (0.026, 0.180), (0.020, 0.190), (0.020, 0.214)]
    mb.lathe(I4, (0.0, 0.0, 0.0), flask, 8,
             lambda b, i: "Glass_Alembic" if b in (1, 2) or i % 2 == 0 else "Glass_Pale")
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.027, 0.202), (0.030, 0.208), (0.030, 0.220), (0.024, 0.226)],
             8, lambda b, i: "Copper")
    # swan neck and receiver
    neck = [(0.0, 0.0, 0.212), (0.0, 0.0, 0.246), (0.028, 0.0, 0.270), (0.074, 0.0, 0.276),
            (0.116, 0.0, 0.254), (0.137, 0.0, 0.208), (0.137, 0.0, 0.164)]
    for p, q in zip(neck[:-1], neck[1:]):
        mb.beam(I4, p, q, 0.026, 0.026, "Copper", up=(0.0, 1.0, 0.0))
    mb.cyl(I4, (0.137, 0.0, 0.150), (0.137, 0.0, 0.170), 0.017, 0.015, 6, "Copper", mat_top="Copper", mat_bottom="Copper")
    recv = [(0.026, 0.0), (0.040, 0.016), (0.032, 0.042), (0.014, 0.058), (0.014, 0.098)]
    mb.lathe(I4, (0.137, 0.0, 0.0), recv, 8, lambda b, i: "Glass_Pale" if i % 3 else "Glass_Alembic", cap_bottom="Glass_Pale")
    return mb.build("Prop_Alembic", collection, root, matrix=bench_spot(0.185, 0.070), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Glass alembic still on tripod",
        "support": "Prop_Workbench",
    })


def build_candles(collection, root):
    mb = MeshBuilder("Prop_Candles")
    dish = [(0.066, 0.0), (0.080, 0.007), (0.082, 0.018), (0.072, 0.018)]
    mb.lathe(I4, (0.0, 0.0, 0.0), dish, 10, lambda b, i: "Copper" if b != 1 else "Brass", cap_bottom="Copper")
    candles = [(-0.028, 0.012, 0.080, 0.019, "Candle_Wax"), (0.028, 0.018, 0.122, 0.021, "Candle_Wax"),
               (0.006, -0.034, 0.054, 0.017, "Candle_Red")]
    for k, (cx, cy, h, r, wax) in enumerate(candles):
        z0 = 0.018
        mb.lathe(I4, (cx, cy, z0), [(r, 0.0), (r * 1.02, h * 0.86), (r * 0.86, h), (r * 0.5, h * 0.985)],
                 8, lambda b, i, w=wax: w if b < 2 else "Wax_Seal" if w == "Candle_Red" else "Candle_Wax")
        # a little wax drip
        mb.box(I4, (cx + r * 0.85, cy, z0 + h * 0.62), (0.010, 0.012, h * 0.36), wax)
        fz = z0 + h + 0.004
        mb.cyl(I4, (cx, cy, fz), (cx, cy, fz + 0.027), 0.0105, 0.0, 4, "Emit_Candle", phase=radians(45))
        mb.cyl(I4, (cx, cy, fz - 0.004), (cx, cy, fz + 0.013), 0.0, 0.0105, 4, "Emit_Candle", phase=radians(45))
    return mb.build("Prop_Candles", collection, root, matrix=bench_spot(0.272, -0.100), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Three candles on a brass dish",
        "support": "Prop_Workbench", "flame_world": [round(v, 4) for v in world_of(bench_spot(0.272, -0.100), -0.028, 0.012, 0.132)],
    })


def build_scales(collection, root):
    mb = MeshBuilder("Prop_Scales")
    mb.box(I4, (0.0, 0.0, 0.009), (0.112, 0.062, 0.018), {"all": "Wood_Dark", "top": "Wood_Mid"})
    mb.cyl(I4, (0.0, 0.0, 0.018), (0.0, 0.0, 0.186), 0.0075, 0.0055, 6, "Brass", mat_top="Brass", phase=radians(30))
    add_octa(mb, I4, (0.0, 0.0, 0.194), 0.012, "Brass", sz=1.2)
    p_l = Vector((-0.108, 0.0, 0.176))
    p_r = Vector((0.108, 0.0, 0.186))
    mb.beam(I4, p_l, p_r, 0.013, 0.010, "Brass")
    for k, (end, drop) in enumerate(((p_l, 0.086), (p_r, 0.070))):
        pc = Vector((end.x, 0.0, end.z - drop))
        rc = 0.036
        # three strings from the beam end down to the pan rim
        for a in (90.0, 210.0, 330.0):
            ar = radians(a)
            mb.beam(I4, end + Vector((0.010 * cos(ar), 0.0, -0.004)),
                    pc + Vector((rc * 0.9 * cos(ar), 0.0, 0.012)), 0.0035, 0.0035, "Iron_Dark", up=(0.0, 1.0, 0.0))
        mb.lathe(I4, tuple(pc), [(0.008, 0.0), (0.030, 0.010), (0.036, 0.022), (0.031, 0.022)],
                 8, lambda b, i: "Brass" if (b + i) % 3 else "Gold_Trim")
        if k == 0:
            add_octa(mb, I4, (pc.x, 0.0, pc.z + 0.018), 0.011, "Gold_Trim", sz=0.9)
            add_octa(mb, I4, (pc.x + 0.014, 0.006, pc.z + 0.014), 0.008, "Gold_Trim", sz=0.9)
    return mb.build("Prop_Brass_Scales", collection, root, matrix=bench_spot(-0.270, 0.090), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Brass balance scales with weights",
        "support": "Prop_Workbench",
    })


def build_mortar(collection, root):
    mb = MeshBuilder("Prop_Mortar_Pestle")
    bowl = [(0.040, 0.0), (0.050, 0.014), (0.066, 0.044), (0.070, 0.072), (0.060, 0.080),
            (0.050, 0.058), (0.034, 0.040), (0.0, 0.034)]
    mb.lathe(I4, (0.0, 0.0, 0.0), bowl, 8,
             lambda b, i: ("Stone_Pot_Dark" if b == 0 else "Stone_Pot" if (i + b) % 3 else "Stone_Pot_Dark"),
             cap_bottom="Stone_Pot_Dark")
    # crushed herbs in the bowl
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.044, 0.049), (0.024, 0.055), (0.0, 0.058)], 8,
             lambda b, i: "Herb_Green" if i % 2 else "Herb_Light")
    # pestle resting inside
    mb.cyl(I4, (0.008, 0.0, 0.042), (0.060, 0.004, 0.150), 0.022, 0.017, 6, "Wood_Light", mat_bottom="Wood_Light")
    mb.cyl(I4, (0.060, 0.004, 0.150), (0.076, 0.006, 0.185), 0.021, 0.011, 6, "Wood_Light_B", mat_top="Wood_Light_B")
    return mb.build("Prop_Mortar_Pestle", collection, root, matrix=bench_spot(0.020, -0.085), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Stone mortar and pestle with crushed herbs",
        "support": "Prop_Workbench",
    })


def build_tongs(collection, root):
    mb = MeshBuilder("Prop_Tongs")
    mb.beam(I4, (-0.078, 0.014, 0.007), (0.0, 0.0, 0.012), 0.012, 0.010, "Iron_Dark")
    mb.beam(I4, (0.0, 0.0, 0.012), (0.078, -0.020, 0.007), 0.012, 0.010, "Iron_Mid")
    mb.beam(I4, (-0.078, -0.014, 0.007), (0.0, 0.0, 0.019), 0.012, 0.010, "Iron_Dark")
    mb.beam(I4, (0.0, 0.0, 0.019), (0.078, 0.020, 0.007), 0.012, 0.010, "Iron_Mid")
    add_octa(mb, I4, (0.0, 0.0, 0.0155), 0.011, "Brass", sz=0.9)
    return mb.build("Prop_Tongs", collection, root, matrix=bench_spot(-0.020, -0.180), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Iron crucible tongs",
        "support": "Prop_Workbench",
    })


def build_scrolls(collection, root):
    mb = MeshBuilder("Prop_Scrolls")
    r = 0.016
    mb.cyl(I4, (-0.072, -0.020, r), (0.070, -0.020, r), r, r, 6, "Paper", mat_top="Paper_Shade", mat_bottom="Paper_Shade")
    mb.cyl(I4, (-0.064, 0.020, r), (0.076, 0.020, r), r, r, 6, "Paper", mat_top="Paper_Shade", mat_bottom="Paper_Shade")
    mb.cyl(I4, (-0.066, 0.000, 0.048), (0.068, 0.004, 0.048), r, r, 6, "Paper", mat_top="Paper_Shade", mat_bottom="Paper_Shade")
    mb.box(I4, (0.022, 0.002, 0.048), (0.016, 0.037, 0.037), "Wax_Seal")
    mb.box(I4, (-0.040, -0.020, r), (0.012, 0.035, 0.035), "Wax_Seal")
    return mb.build("Prop_Scrolls", collection, root, matrix=bench_spot(-0.090, 0.118), props={
        "prop": True, "prop_group": "bench_clutter", "label": "Rolled parchment scrolls with wax seals",
        "support": "Prop_Workbench",
    })


# ---------------------------------------------------------------------------
# Hanging lantern (bracket, chain, cage, flame) - the warm point-light prop
# ---------------------------------------------------------------------------
def build_lantern(collection, root):
    mb = MeshBuilder("Prop_Hanging_Lantern")
    # local +x out of the wall, +y along wall, +z up; origin on the wall plank face
    xr = LANTERN_REACH
    mb.box(I4, (0.011, 0.0, 0.0), (0.022, 0.078, 0.17), {"all": "Iron_Dark", "right": "Iron_Mid"})
    mb.box(I4, (0.014, 0.0, 0.062), (0.016, 0.024, 0.024), "Iron_Mid")
    mb.box(I4, (0.014, 0.0, -0.062), (0.016, 0.024, 0.024), "Iron_Mid")
    mb.beam(I4, (0.010, 0.0, 0.064), (xr, 0.0, 0.064), 0.028, 0.028, "Iron_Dark")
    mb.beam(I4, (xr, 0.0, 0.078), (xr + 0.036, 0.0, 0.078), 0.026, 0.024, "Iron_Mid")
    add_octa(mb, I4, (xr + 0.040, 0.0, 0.094), 0.016, "Iron_Mid", sz=1.4)
    mb.beam(I4, (0.010, 0.0, -0.088), (0.205, 0.0, 0.052), 0.020, 0.020, "Iron_Dark")
    # swivel hook and chain
    mb.box(I4, (xr, 0.0, 0.036), (0.018, 0.018, 0.032), "Iron_Mid")
    for k in range(6):
        zc = 0.006 - k * 0.034
        if k % 2 == 0:
            mb.box(I4, (xr, 0.0, zc), (0.012, 0.028, 0.042), "Iron_Mid")
        else:
            mb.box(I4, (xr, 0.0, zc), (0.028, 0.012, 0.042), "Iron_Mid")
    # lantern hanging ring
    ring_z = -0.188
    pts = [Vector((xr, 0.0, ring_z - 0.022)), Vector((xr + 0.020, 0.0, ring_z)),
           Vector((xr, 0.0, ring_z + 0.022)), Vector((xr - 0.020, 0.0, ring_z))]
    for p, q in zip(pts, pts[1:] + pts[:1]):
        mb.beam(I4, p, q, 0.008, 0.010, "Iron_Mid", up=(0.0, 1.0, 0.0))
    L = Matrix.Translation(Vector((xr, 0.0, 0.0)))
    # pagoda cap roof
    k4 = sqrt(2.0)
    roof = [(0.094 * k4, -0.200), (0.084 * k4, -0.210), (0.034 * k4, -0.236),
            (0.038 * k4, -0.244), (0.0, -0.256)]

    def roof_mat(band, seg):
        if band == 0:
            return "Iron_Hi" if seg in (1, 2) else "Iron_Mid"
        return "Iron_Dark" if band == 1 else "Iron_Mid" if band == 2 else "Iron_Dark"

    mb.lathe(L, (0.0, 0.0, 0.0), roof, 4, roof_mat, phase=radians(45.0))
    mb.box(L, (0.0, 0.0, -0.197), (0.094, 0.094, 0.016), "Iron_Dark")
    # glass cage + corner posts
    mb.lathe(L, (0.0, 0.0, 0.0), [(0.050 * k4, -0.372), (0.043 * k4, -0.203)], 4,
             lambda b, i: "Emit_Lantern_Glass", phase=radians(45.0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(L, (sx * 0.049, sy * 0.049, -0.287), (0.014, 0.014, 0.174), "Iron_Dark")
    mb.box(L, (0.0, 0.0, -0.378), (0.112, 0.112, 0.018), {"all": "Iron_Mid", "top": "Iron_Hi", "bottom": "Iron_Dark"})
    mb.box(L, (0.0, 0.0, -0.392), (0.070, 0.070, 0.012), "Iron_Dark")
    add_octa(mb, L, (0.0, 0.0, -0.412), 0.018, "Iron_Mid", sz=1.5)
    # candle stub and faceted flame
    mb.cyl(L, (0.0, 0.0, -0.369), (0.0, 0.0, -0.340), 0.015, 0.014, 6, "Candle_Wax", mat_top="Candle_Wax")
    flame_c = Vector((0.0, 0.0, -LANTERN_DROP))
    mb.cyl(L, (0.0, 0.0, flame_c.z - 0.030), (0.0, 0.0, flame_c.z), 0.007, 0.023, 6, "Emit_Flame_Lantern")
    mb.cyl(L, (0.0, 0.0, flame_c.z), (0.0, 0.0, flame_c.z + 0.048), 0.023, 0.0, 6, "Emit_Flame_Lantern")
    return mb.build("Prop_Hanging_Lantern", collection, root, matrix=LANTERN_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Iron hanging lantern on a wall bracket and chain",
        "flame_world": [round(v, 5) for v in LANTERN_FLAME_WORLD],
        "light_name": "Light_Lantern_Warm",
    })


# ---------------------------------------------------------------------------
# Bookshelf frame and tilted books
# ---------------------------------------------------------------------------
def _u(t, h, d, cover, band=False):
    return ("u", t, h, d, cover, band)


def _lean_next(angle, t, h, d, cover, band, before):
    return ("lean_next", angle, t, h, d, cover, band, before)


def _lean_panel(angle, t, h, d, cover, band=False):
    return ("lean_panel", angle, t, h, d, cover, band)


GAP = lambda g: ("gap", g)

BOOK_ROWS = [
    # shelf 1 (bottom, clear 0.318): 7 books, two leaning
    [_u(0.044, 0.238, 0.158, "Book_Navy"), _u(0.034, 0.214, 0.150, "Book_Ochre", True),
     _u(0.050, 0.244, 0.160, "Book_Red"), _lean_next(22.0, 0.038, 0.226, 0.156, "Book_Plum", True, 0.126),
     _u(0.046, 0.232, 0.158, "Book_Teal"), _u(0.040, 0.222, 0.152, "Book_Ochre", True),
     GAP(0.040), _lean_panel(15.0, 0.040, 0.212, 0.154, "Book_Sky")],
    # shelf 2 (clear 0.258): 6 books, two leaning
    [_u(0.046, 0.226, 0.156, "Book_Red"), _u(0.032, 0.202, 0.148, "Book_Cream"),
     _lean_next(19.0, 0.036, 0.214, 0.152, "Book_Rust", False, 0.136),
     _u(0.048, 0.230, 0.158, "Book_Navy", True), _u(0.052, 0.228, 0.158, "Book_Ochre", True),
     _u(0.040, 0.232, 0.154, "Book_Teal"), GAP(0.058), _lean_panel(17.0, 0.038, 0.202, 0.150, "Book_Plum")],
    # shelf 3 (clear 0.254): 6 books, two leaning
    [_u(0.050, 0.228, 0.156, "Book_Forest", True), _u(0.042, 0.210, 0.150, "Book_Plum"),
     _u(0.034, 0.200, 0.146, "Book_Cream"), GAP(0.060),
     _lean_next(20.0, 0.038, 0.206, 0.152, "Book_Ochre", True, 0.110),
     _u(0.046, 0.226, 0.158, "Book_Red"), GAP(0.085), _lean_panel(21.0, 0.040, 0.196, 0.150, "Book_Teal")],
    # shelf 4 (top, clear 0.227): 5 books, two leaning
    [_u(0.046, 0.206, 0.150, "Book_Teal"), _u(0.040, 0.196, 0.146, "Book_Ochre", True),
     _u(0.050, 0.210, 0.156, "Book_Red"),
     _lean_next(23.0, 0.036, 0.196, 0.148, "Book_Cream", False, 0.112),
     _u(0.044, 0.200, 0.148, "Book_Navy"), GAP(0.060), _lean_panel(18.0, 0.038, 0.190, 0.146, "Book_Sky", True)],
]


def layout_books():
    """Resolve BOOK_ROWS into concrete book placements (bookshelf-local coords)."""
    out = []
    for si, tokens in enumerate(BOOK_ROWS):
        S = SHELF_S[si]
        clear = SHELF_CLEAR[si]
        cursor = -SHELF_INNER_X
        pending = None
        items = []
        for tok in tokens:
            kind = tok[0]
            if kind == "gap":
                cursor += tok[1]
            elif kind == "lean_next":
                _, angle, t, h, d, cover, band, before = tok
                pending = {"angle": angle, "t": t, "h": h, "d": d, "cover": cover, "band": band,
                           "xR": cursor + before, "prev_end": cursor}
            elif kind == "u":
                _, t, h, d, cover, band = tok
                if pending is not None:
                    x_start = pending["xR"]
                    prev_end = pending["prev_end"]
                else:
                    x_start = cursor + (0.003 if cursor > -SHELF_INNER_X + 1e-6 else 0.0)
                    prev_end = cursor
                assert x_start >= prev_end - 1e-9, (si, "u overlap", x_start, prev_end)
                assert x_start + t <= SHELF_INNER_X + 1e-9, (si, "u overflow")
                y_c = SHELF_FRONT_Y + 0.008 + d * 0.5
                items.append({"kind": "upright", "x": x_start + t * 0.5, "y": y_c, "z": S, "tilt": 0.0,
                              "t": t, "h": h, "d": d, "cover": cover, "band": band, "rest": "shelf",
                              "x_left": x_start, "x_right": x_start + t, "top": S + h})
                cursor = x_start + t
                if pending is not None:
                    angle = pending["angle"]
                    th = radians(angle)
                    t2, h2, d2 = pending["t"], pending["h"], pending["d"]
                    x0 = x_start - h2 * sin(th) - (t2 * 0.5) * cos(th)
                    bottom_left = x0 - (t2 * 0.5) * cos(th)
                    assert bottom_left >= prev_end + 0.002, (si, "lean_next collides", bottom_left, prev_end)
                    y_c2 = SHELF_FRONT_Y + 0.008 + d2 * 0.5
                    items.append({"kind": "leaning", "x": x0, "y": y_c2, "z": S + (t2 * 0.5) * sin(th),
                                  "tilt": angle, "t": t2, "h": h2, "d": d2, "cover": pending["cover"],
                                  "band": pending["band"], "rest": "book", "x_left": bottom_left,
                                  "x_right": x0 + (t2 * 0.5) * cos(th), "top": S + h2 * cos(th)})
                    pending = None
            elif kind == "lean_panel":
                _, angle, t, h, d, cover, band = tok
                th = radians(angle)
                x0 = SHELF_INNER_X - h * sin(th) - (t * 0.5) * cos(th)
                bottom_left = x0 - (t * 0.5) * cos(th)
                assert bottom_left >= cursor + 0.002, (si, "lean_panel collides", bottom_left, cursor)
                y_c = SHELF_FRONT_Y + 0.008 + d * 0.5
                items.append({"kind": "leaning", "x": x0, "y": y_c, "z": S + (t * 0.5) * sin(th),
                              "tilt": angle, "t": t, "h": h, "d": d, "cover": cover, "band": band,
                              "rest": "panel", "x_left": bottom_left, "x_right": x0 + (t * 0.5) * cos(th),
                              "top": S + h * cos(th)})
                cursor = SHELF_INNER_X
        assert pending is None, "dangling lean_next"
        items.sort(key=lambda b: (round(b["x"], 6), b["tilt"]))
        for b in items:
            b["shelf"] = si + 1
            assert b["top"] <= S + clear - 0.004, (si, "too tall", b["top"], S + clear)
            out.append(b)
    return out


def build_bookshelf(collection, root):
    mb = MeshBuilder("Prop_Bookshelf")
    # local +x along the right wall (world +X), -y into the room, z above FLOOR_Z
    for sx in (-1, 1):
        mb.box(I4, (sx * 0.3025, -0.110, (0.07 + 1.175) * 0.5), (0.035, 0.22, 1.105),
               {"all": "Wood_Mid", "front": "Wood_Light_B", "top": "Wood_Light_B"})
    mb.box(I4, (0.0, -0.1175, 0.035), (0.67, 0.235, 0.07),
           {"all": "Wood_Dark", "front": "Wood_Mid", "top": "Wood_Mid"})
    for S in SHELF_S[1:]:
        mb.box(I4, (0.0, -0.1075, S - 0.013), (0.57, 0.215, 0.026),
               {"all": "Wood_Mid", "top": "Wood_Light_B", "front": "Wood_Light_B"})
    mb.box(I4, (0.0, -0.130, 1.199), (0.70, 0.26, 0.048),
           {"all": "Wood_Dark", "front": "Wood_Post_Hi", "top": "Wood_Mid", "bottom": "Wood_Dark"})
    mb.box(I4, (0.0, -0.240, 1.238), (0.72, 0.06, 0.030),
           {"all": "Wood_Dark", "front": "Wood_Post_Hi", "top": "Wood_Mid"})
    # painted teal back boards
    for k, (xa, xb, tone) in enumerate(((-0.285, -0.095, "Paint_Teal_Deep"), (-0.095, 0.095, "Paint_Teal_Mid"),
                                        (0.095, 0.285, "Paint_Teal_Deep"))):
        mb.box(I4, ((xa + xb) * 0.5, -0.011, (0.07 + 1.175) * 0.5), (xb - xa - 0.004, 0.022, 1.105),
               {"all": tone, "front": tone})
    # small ornaments in the gaps between book clusters
    # shelf 3: squat ochre jar
    S3 = SHELF_S[2]
    mb.lathe(I4, (0.112, -0.100, S3), [(0.026, 0.0), (0.040, 0.022), (0.036, 0.060), (0.022, 0.076),
                                       (0.024, 0.088), (0.0, 0.088)], 8,
             lambda b, i: "Jar_Ochre" if b < 3 else "Cork", cap_bottom="Jar_Ochre")
    # shelf 4: little plum vial and a candle stub
    S4 = SHELF_S[3]
    mb.lathe(I4, (0.145, -0.100, S4), [(0.024, 0.0), (0.032, 0.018), (0.026, 0.058), (0.014, 0.074),
                                       (0.016, 0.086), (0.0, 0.086)], 8,
             lambda b, i: "Jar_Plum" if b < 3 else "Cork", cap_bottom="Jar_Plum")
    return mb.build("Prop_Bookshelf", collection, root, matrix=BOOKSHELF_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Timber bookcase with teal back boards and shelf ornaments",
        "top_local_z": 1.223, "top_world_z": FLOOR_Z + 1.223, "shelf_tops_local_z": SHELF_S,
        "inner_half_x": SHELF_INNER_X, "front_y": SHELF_FRONT_Y, "clear_heights": SHELF_CLEAR,
    })


def build_book(index, spec, collection, root):
    name = f"Prop_Book_{index:02d}"
    mb = MeshBuilder(name)
    t, h, d, cover = spec["t"], spec["h"], spec["d"], spec["cover"]
    mb.box(I4, (0.0, -d * 0.5 + 0.007, h * 0.5), (t, 0.014, h), cover)                    # spine
    mb.box(I4, (-t * 0.5 + 0.0045, 0.001, h * 0.5), (0.009, d - 0.002, h), cover)       # left cover
    mb.box(I4, (t * 0.5 - 0.0045, 0.001, h * 0.5), (0.009, d - 0.002, h), cover)        # right cover
    mb.box(I4, (0.0, 0.006, h * 0.5), (t - 0.021, d - 0.030, h - 0.018), "Pages")       # page block
    if spec["band"]:
        mb.box(I4, (0.0, -d * 0.5 - 0.002, h * 0.74), (t + 0.0004, 0.014, 0.012), "Gold_Trim")
        mb.box(I4, (0.0, -d * 0.5 - 0.002, h * 0.30), (t + 0.0004, 0.014, 0.010), "Gold_Trim")
    M = BOOKSHELF_MATRIX @ trans(spec["x"], spec["y"], spec["z"]) @ rot_y(spec["tilt"])
    tone = cover.replace("Book_", "")
    if spec["tilt"] > 0.0:
        rest_txt = "bookcase side panel" if spec["rest"] == "panel" else "next upright book"
        label = f"Leaning book, {tone} cover, shelf {spec['shelf']}, tilt {spec['tilt']:.1f} deg, rests on {rest_txt}"
    else:
        label = f"Upright book, {tone} cover, shelf {spec['shelf']}"
    return mb.build(name, collection, root, matrix=M, props={
        "prop": True, "prop_group": "book", "book_index": index, "shelf": spec["shelf"],
        "tilt_deg": spec["tilt"], "cover_material": cover, "rest": spec["rest"],
        "support": "Prop_Bookshelf", "label": label,
    })


# ---------------------------------------------------------------------------
# Potion bottles (exactly twelve, five liquid colours)
# ---------------------------------------------------------------------------
BOTTLE_HEIGHT = {"round": 0.152, "conical": 0.155, "vial": 0.167, "square": 0.164, "teardrop": 0.160}


def bottle_mesh(mb, shape, liquid, sides=8, phase=radians(22.5)):
    def body_mat(liquid_bands):
        def fn(band, seg):
            return liquid if band < liquid_bands else "Glass_Pale"
        return fn

    if shape == "round":
        prof = [(0.022, 0.0), (0.046, 0.018), (0.050, 0.046), (0.040, 0.074), (0.016, 0.090),
                (0.016, 0.126), (0.020, 0.130), (0.0, 0.130)]
        mb.lathe(I4, (0.0, 0.0, 0.0), prof, sides, body_mat(3), phase=phase, cap_bottom=liquid)
        mb.cyl(I4, (0.0, 0.0, 0.130), (0.0, 0.0, 0.152), 0.014, 0.017, sides, "Cork", mat_top="Cork", phase=phase)
        mb.box(I4, (0.0, -0.0505, 0.046), (0.028, 0.004, 0.024), "Paper")
    elif shape == "conical":
        prof = [(0.048, 0.0), (0.050, 0.012), (0.030, 0.068), (0.018, 0.096), (0.016, 0.128),
                (0.021, 0.133), (0.0, 0.133)]
        mb.lathe(I4, (0.0, 0.0, 0.0), prof, sides, body_mat(3), phase=phase, cap_bottom=liquid)
        mb.cyl(I4, (0.0, 0.0, 0.133), (0.0, 0.0, 0.155), 0.014, 0.017, sides, "Cork", mat_top="Cork", phase=phase)
    elif shape == "vial":
        prof = [(0.022, 0.0), (0.028, 0.010), (0.028, 0.090), (0.021, 0.104), (0.021, 0.134),
                (0.027, 0.139), (0.0, 0.139)]
        mb.lathe(I4, (0.0, 0.0, 0.0), prof, sides, body_mat(3), phase=phase, cap_bottom=liquid)
        mb.ico(I4, (0.0, 0.0, 0.150), (0.017, 0.017, 0.017), 1, "Cork", jitter=0.05, seed=5.5)
        mb.box(I4, (0.0, -0.0285, 0.050), (0.020, 0.004, 0.030), "Paper")
    elif shape == "square":
        mb.box(I4, (0.0, 0.0, 0.045), (0.062, 0.062, 0.090), {"all": liquid, "top": "Glass_Pale"})
        mb.box(I4, (0.0, 0.0, 0.099), (0.050, 0.050, 0.018), "Glass_Pale")
        mb.box(I4, (0.0, 0.0, 0.122), (0.026, 0.026, 0.030), "Glass_Pale")
        mb.box(I4, (0.0, 0.0, 0.140), (0.032, 0.032, 0.010), "Glass_Pale")
        mb.box(I4, (0.0, 0.0, 0.154), (0.022, 0.022, 0.022), "Cork")
        mb.box(I4, (0.0, -0.033, 0.048), (0.040, 0.004, 0.038), "Paper")
    elif shape == "teardrop":
        prof = [(0.012, 0.0), (0.038, 0.012), (0.050, 0.046), (0.038, 0.080), (0.016, 0.096),
                (0.016, 0.128), (0.021, 0.133), (0.0, 0.133)]
        mb.cyl(I4, (0.0, 0.0, 0.0), (0.0, 0.0, 0.008), 0.028, 0.026, sides, "Glass_Pale", mat_bottom="Glass_Pale", phase=phase)
        mb.lathe(I4, (0.0, 0.0, 0.004), prof, sides, body_mat(4), phase=phase, cap_bottom=liquid)
        mb.cyl(I4, (0.0, 0.0, 0.133), (0.0, 0.0, 0.156), 0.013, 0.017, sides, "Cork", mat_top="Cork", phase=phase)
        mb.box(I4, (0.0, -0.0505, 0.046), (0.028, 0.004, 0.024), "Paper")
    else:
        raise ValueError(shape)


def build_bottle(index, shape, colour, matrix, support, collection, root):
    liquid = f"Potion_{colour}"
    name = f"Prop_PotionBottle_{index:02d}"
    mb = MeshBuilder(name)
    bottle_mesh(mb, shape, liquid)
    return mb.build(name, collection, root, matrix=matrix, props={
        "prop": True, "prop_group": "potion_bottle", "bottle_index": index, "shape": shape,
        "colour_name": colour, "liquid_material": liquid, "support": support,
        "label": f"{shape.capitalize()} potion bottle, {colour.lower()} elixir",
    })


# ---------------------------------------------------------------------------
# Wall shelf with jars (left wall)
# ---------------------------------------------------------------------------
WALL_SHELF_MATRIX = WALL_L @ trans(SHELF_WALL_CENTRE, 0.0, 1.02)   # origin: shelf top centre, world (-0.888, 0.47, 1.17)


def build_wall_shelf(collection, root):
    mb = MeshBuilder("Prop_Wall_Shelf_Jars")
    # origin on the plank face, shelf top at local z=0; +x along wall (+Y), -y into room (+X)
    mb.box(I4, (0.0, -0.075, -0.015), (0.57, 0.160, 0.030),
           {"all": "Wood_Mid", "top": "Wood_Light", "front": "Wood_Light_B"})
    mb.box(I4, (0.0, -0.150, 0.004), (0.57, 0.016, 0.030),
           {"all": "Wood_Light_B", "top": "Wood_Light_B", "front": "Wood_Light"})
    for bx in (-0.19, 0.19):
        mb.box(I4, (bx, -0.008, -0.095), (0.030, 0.018, 0.130), "Wood_Dark")
        mb.beam(I4, (bx, -0.006, -0.128), (bx, -0.118, -0.046), 0.030, 0.024, "Wood_Mid", up=(1.0, 0.0, 0.0))
    # four jars standing on the shelf
    jar_y = -0.078
    out = []
    # A: squat jar, ochre contents
    mb.lathe(I4, (-0.110, jar_y, 0.0), [(0.030, 0.0), (0.044, 0.018), (0.042, 0.058), (0.030, 0.078),
                                        (0.030, 0.092), (0.0, 0.092)], 8,
             lambda b, i: "Jar_Ochre" if b < 3 else "Glass_Pale", phase=radians(22.5), cap_bottom="Jar_Ochre")
    mb.cyl(I4, (-0.110, jar_y, 0.092), (-0.110, jar_y, 0.110), 0.021, 0.023, 8, "Cork", mat_top="Cork", phase=radians(22.5))
    mb.box(I4, (-0.110, jar_y - 0.044, 0.040), (0.036, 0.004, 0.026), "Paper")
    # B: tall slim jar, plum contents
    mb.lathe(I4, (-0.018, jar_y, 0.0), [(0.028, 0.0), (0.036, 0.016), (0.036, 0.090), (0.026, 0.104),
                                        (0.026, 0.118), (0.0, 0.118)], 8,
             lambda b, i: "Jar_Plum" if b < 3 else "Glass_Pale", phase=radians(22.5), cap_bottom="Jar_Plum")
    mb.cyl(I4, (-0.018, jar_y, 0.118), (-0.018, jar_y, 0.134), 0.019, 0.021, 8, "Cork", mat_top="Cork", phase=radians(22.5))
    # C: big round jar, teal contents
    mb.lathe(I4, (0.155, jar_y, 0.0), [(0.034, 0.0), (0.048, 0.020), (0.046, 0.068), (0.032, 0.088),
                                       (0.032, 0.102), (0.0, 0.102)], 8,
             lambda b, i: "Jar_Teal" if b < 3 else "Glass_Pale", phase=radians(22.5), cap_bottom="Jar_Teal")
    mb.cyl(I4, (0.155, jar_y, 0.102), (0.155, jar_y, 0.120), 0.022, 0.024, 8, "Cork", mat_top="Cork", phase=radians(22.5))
    mb.box(I4, (0.155, jar_y - 0.048, 0.042), (0.038, 0.004, 0.028), "Paper")
    # D: small jar, olive contents, cork ball
    mb.lathe(I4, (0.244, jar_y, 0.0), [(0.026, 0.0), (0.036, 0.014), (0.034, 0.052), (0.024, 0.068),
                                       (0.024, 0.078), (0.0, 0.078)], 8,
             lambda b, i: "Jar_Olive" if b < 3 else "Glass_Pale", phase=radians(22.5), cap_bottom="Jar_Olive")
    mb.ico(I4, (0.244, jar_y, 0.088), (0.018, 0.018, 0.016), 1, "Cork", jitter=0.05, seed=7.7)
    return mb.build("Prop_Wall_Shelf_Jars", collection, root, matrix=WALL_SHELF_MATRIX, props={
        "prop": True, "prop_group": "core", "label": "Wall shelf with four ingredient jars and brackets",
        "support": "Wall_Left", "shelf_top_world_z": FLOOR_Z + 1.02,
        "shelf_rect": [WALL_PLANK_X + 0.005, WALL_PLANK_X + 0.155,
                       -1.0 + SHELF_WALL_CENTRE - 0.285, -1.0 + SHELF_WALL_CENTRE + 0.285],
    })


def add_leaf(mb, p_top, p_bot, width, thick, mat):
    a = Vector(p_top)
    b = Vector(p_bot)
    axis = b - a
    length = axis.length
    mid = (a + b) * 0.5
    z = axis.normalized()
    x = z.cross(Vector((0.0, 0.0, 1.0)))
    if x.length < 1e-3:
        x = Vector((1.0, 0.0, 0.0))
    F = frame_matrix(mid, x, z)
    pts = [F @ Vector((0.0, 0.0, length * 0.5)), F @ Vector((width * 0.5, 0.0, 0.0)),
           F @ Vector((0.0, thick * 0.5, 0.0)), F @ Vector((-width * 0.5, 0.0, 0.0)),
           F @ Vector((0.0, -thick * 0.5, 0.0)), F @ Vector((0.0, 0.0, -length * 0.5))]
    faces = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (5, 2, 1), (5, 3, 2), (5, 4, 3), (5, 1, 4)]
    mb.add(pts, faces, mat)


# ---------------------------------------------------------------------------
# Firewood stack
# ---------------------------------------------------------------------------
def build_firewood(collection, root):
    mb = MeshBuilder("Prop_Firewood_Stack")
    logs = [(-0.090, 0.0, 0.043, 0.32), (0.0, 0.014, 0.043, 0.345), (0.090, -0.010, 0.043, 0.31),
            (-0.045, 0.008, 0.117, 0.33), (0.045, -0.006, 0.117, 0.30)]
    for k, (lx, ly, lz, ll) in enumerate(logs):
        ph = hash01(k, 3.7) * 1.0
        mb.cyl(I4, (lx, ly - ll * 0.5, lz), (lx, ly + ll * 0.5, lz + 0.008), 0.041, 0.039, 7, "Bark",
               mat_top="Wood_End", mat_bottom="Wood_End", phase=ph)
    M = trans(-0.700, 0.360, FLOOR_Z)
    return mb.build("Prop_Firewood_Stack", collection, root, matrix=M, props={
        "prop": True, "prop_group": "decor", "label": "Stack of five firewood logs",
    })


# ---------------------------------------------------------------------------
# Hanging herbs (right wall, near the back corner)
# ---------------------------------------------------------------------------
def build_herbs(collection, root):
    mb = MeshBuilder("Prop_Hanging_Herbs")
    # origin on right wall plank face at (-0.70, 0.888, 1.60); +x along wall (+X), -y into room (-Y)
    mb.beam(I4, (-0.155, -0.062, 0.0), (0.155, -0.062, 0.0), 0.026, 0.026, "Wood_Dark", up=(0.0, 0.0, 1.0))
    for px in (-0.115, 0.115):
        mb.box(I4, (px, -0.028, 0.0), (0.024, 0.075, 0.024), {"all": "Wood_Post", "front": "Wood_Mid"})
        add_octa(mb, I4, (px, -0.069, 0.0), 0.017, "Brass", sz=1.0)
    bundles = [(-0.098, ["Herb_Green", "Herb_Deep", "Herb_Green"],
                0.0), (0.0, ["Herb_Dry", "Straw_Dark", "Herb_Dry"], 1.3),
               (0.098, ["Herb_Lavender", "Herb_Deep", "Herb_Lavender"], 2.6)]
    for bx, tones, sd in bundles:
        top = Vector((bx, -0.062, -0.012))
        # twine
        mb.cyl(I4, top, top + Vector((0.0, 0.0, -0.075)), 0.0045, 0.0045, 5, "Rope")
        hub = top + Vector((0.0, 0.0, -0.052))
        mb.cyl(I4, hub + Vector((0.0, 0.0, 0.020)), hub + Vector((0.0, 0.0, -0.022)), 0.016, 0.017, 6, "Rope")
        for j in range(7):
            ang = radians(j * 51.4 + sd * 37.0)
            spread = 0.020 + 0.016 * (j % 3) + 0.02 * hash01(j, sd)
            tip = hub + Vector((cos(ang) * spread, sin(ang) * spread * 0.75, -(0.150 + 0.095 * hash01(j, sd, 1.9))))
            add_leaf(mb, hub + Vector((cos(ang) * 0.010, sin(ang) * 0.008, -0.018)), tip,
                     0.024 + 0.008 * hash01(j, sd, 4.2), 0.010, tones[j % 3])
    out = WALL_R @ trans(0.30, 0.0, 1.45)
    return mb.build("Prop_Hanging_Herbs", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Three dried-herb bundles hanging from a wall bar",
        "support": "Wall_Right",
    })


# ---------------------------------------------------------------------------
# Corner cobweb
# ---------------------------------------------------------------------------
def build_cobweb(collection, root):
    mb = MeshBuilder("Prop_Cobweb")
    u_hat = Vector((1.0, -1.0, 0.0)).normalized()
    v_hat = Vector((1.0, 1.0, 0.0)).normalized()
    ks = [-1.0, -0.62, -0.24, 0.24, 0.62, 1.0]
    lens = [0.275, 0.240, 0.262, 0.248, 0.246, 0.275]

    def P(ray, t):
        k = ks[ray]
        phi = atan2(k, 1.0)
        d = u_hat * cos(phi) + v_hat * sin(phi)
        s = t * lens[ray]
        return d * s + Vector((0.0, 0.0, -0.085 * t * (1.0 - 0.35 * t)))

    origin = Vector((0.0, 0.0, 0.0))
    for r in range(len(ks)):
        mb.ribbon([origin, P(r, 0.5), P(r, 1.0)], 0.0045, Z_AXIS, "Emit_Cobweb", double=True)
    for band_i, t in enumerate((0.40, 0.68, 1.0)):
        for r in range(len(ks) - 1):
            jit_a = 0.0 if t == 1.0 else 0.10 * (hash01(r, band_i, 1.3) - 0.5)
            jit_b = 0.0 if t == 1.0 else 0.10 * (hash01(r + 1, band_i, 2.7) - 0.5)
            a = P(r, t + jit_a)
            b = P(r + 1, t + jit_b)
            mid = (a + b) * 0.5 + Vector((0.0, 0.0, -0.016 * t))
            mb.ribbon([a, mid, b], 0.0045, Z_AXIS, "Emit_Cobweb", double=True)
    M = trans(WALL_PLANK_X, WALL_PLANK_Y, FLOOR_Z + 1.50)
    return mb.build("Prop_Cobweb", collection, root, matrix=M, props={
        "prop": True, "prop_group": "decor", "label": "Corner cobweb spanning both plank walls",
        "support": "Wall_Corner",
    })


# ---------------------------------------------------------------------------
# Wall banner with elixir-flask crest (right wall)
# ---------------------------------------------------------------------------
def build_banner(collection, root):
    mb = MeshBuilder("Prop_Wall_Banner")
    # local +x along wall (+X), -y into room (-Y), z above floor; origin on the plank face
    z_top = 1.35
    xs = [-0.17, -0.085, 0.0, 0.085, 0.17]
    z_bot = [0.705, 0.695, 0.815, 0.695, 0.705]
    z_rows = [1.35, 1.13, 0.92]
    tones = ["Cloth_Plum", "Cloth_Plum_Deep", "Cloth_Plum", "Cloth_Plum_Deep"]
    y_rows = [-0.036, -0.042, -0.047]

    def yv(col, row, extra=0.0):
        return y_rows[row] - 0.008 * (col % 2) - extra

    for c in range(4):
        col_pts = [(xs[c], 0), (xs[c + 1], 0)]
        for r in range(2):
            a = Vector((xs[c], yv(c, r), z_rows[r + 1]))
            b = Vector((xs[c + 1], yv(c + 1, r), z_rows[r + 1]))
            d = Vector((xs[c], yv(c, r + 1), z_rows[r]))
            e = Vector((xs[c + 1], yv(c + 1, r + 1), z_rows[r]))
            mb.quad(a, b, e, d, tones[c])
        a = Vector((xs[c], yv(c, 2), z_bot[c]))
        b = Vector((xs[c + 1], yv(c + 1, 2), z_bot[c + 1]))
        d = Vector((xs[c], yv(c, 2), z_rows[2]))
        e = Vector((xs[c + 1], yv(c + 1, 2), z_rows[2]))
        mb.quad(a, b, e, d, tones[c])
    # cloth back faces (so the banner is solid from any orbit angle)
    for c in range(4):
        for r in range(3):
            za = z_rows[r + 1] if r < 2 else z_bot[c]
            zb = z_rows[r + 1] if r < 2 else z_bot[c + 1]
            zt = z_rows[r]
            a = Vector((xs[c], yv(c, r) + 0.004, za))
            b = Vector((xs[c + 1], yv(c + 1, r) + 0.004, zb))
            d = Vector((xs[c], yv(c, r) + 0.004, zt))
            e = Vector((xs[c + 1], yv(c + 1, r) + 0.004, zt))
            mb.quad(b, a, d, e, "Cloth_Plum_Deep")

    def strip(xa, xb, ya, yb, za, zb, mat):
        # flat quad facing -y with corners (xa,za) (xb,zb) bottom and (xa,ya) (xb,yb) top
        mb.quad(Vector((xa, -0.058, za)), Vector((xb, -0.058, zb)),
                Vector((xb, -0.058, yb)), Vector((xa, -0.058, ya)), mat)

    # gold border
    gy = -0.012
    for xa, xb in ((-0.17, -0.152), (0.152, 0.17)):
        for r, (zt, zb, yy) in enumerate(((1.35, 1.13, -0.036), (1.13, 0.92, -0.042), (0.92, 0.72, -0.047))):
            off = -0.008 * (0 if xa < 0 else 3) + 0.0
            strip(xa, xb, zt, zt, zb + (0.02 if r == 2 else 0.0), zb + (0.02 if r == 2 else 0.0), "Cloth_Gold")
    strip(-0.17, 0.17, 1.35, 1.35, 1.308, 1.308, "Cloth_Gold")
    # hem lines along the swallowtail bottom
    strip(-0.17, -0.085, 0.728, 0.718, 0.705, 0.695, "Cloth_Gold")
    strip(-0.085, 0.0, 0.718, 0.838, 0.695, 0.815, "Cloth_Gold")
    strip(0.0, 0.085, 0.838, 0.718, 0.815, 0.695, "Cloth_Gold")
    strip(0.085, 0.17, 0.718, 0.728, 0.695, 0.705, "Cloth_Gold")
    # elixir-flask crest: neck, conical body, rim, glowing green contents, two stars
    strip(-0.030, 0.030, 1.262, 1.262, 1.190, 1.190, "Cloth_Gold")
    strip(-0.036, 0.036, 1.276, 1.276, 1.262, 1.262, "Cloth_Gold")
    strip(-0.090, 0.090, 1.012, 1.012, 1.040, 1.040, "Cloth_Gold")
    strip(-0.032, 0.032, 1.190, 1.190, 1.118, 1.118, "Cloth_Gold")  # upper shoulder band (trapezoid lower half)
    for sgn in (-1, 1):
        mb.quad(Vector((sgn * 0.030, -0.058, 1.190)), Vector((sgn * 0.084, -0.058, 1.040)),
                Vector((sgn * 0.058, -0.058, 1.040)), Vector((sgn * 0.030, -0.058, 1.190)), "Cloth_Gold")
    # green liquid inside the flask
    strip(-0.050, 0.050, 1.120, 1.120, 1.042, 1.042, "Cloth_Green")
    # a rising bubble inside the neck
    strip(-0.022, 0.022, 1.212, 1.212, 1.200, 1.200, "Cloth_Green")
    # two four-point stars (flat diamonds)
    for cx, cz, r in ((-0.112, 1.225, 0.026), (0.108, 1.165, 0.020)):
        mb.quad(Vector((cx, -0.058, cz)), Vector((cx + r, -0.058, cz + r)),
                Vector((cx, -0.058, cz + 2 * r)), Vector((cx - r, -0.058, cz + r)), "Cloth_Gold")
        mb.quad(Vector((cx, -0.058, cz)), Vector((cx + r * 0.55, -0.058, cz - r * 0.55)),
                Vector((cx, -0.058, cz - 1.4 * r)), Vector((cx - r * 0.55, -0.058, cz - r * 0.55)), "Cloth_Gold")
    # hanging rod with brass finials and iron wall hooks
    mb.cyl(I4, (-0.205, -0.044, 1.372), (0.205, -0.044, 1.372), 0.013, 0.013, 6, "Wood_Dark",
           mat_top="Wood_Mid", mat_bottom="Wood_Mid")
    add_octa(mb, I4, (-0.222, -0.044, 1.372), 0.021, "Brass", sz=1.1)
    add_octa(mb, I4, (0.222, -0.044, 1.372), 0.021, "Brass", sz=1.1)
    for hx in (-0.165, 0.165):
        mb.box(I4, (hx, -0.020, 1.372), (0.026, 0.046, 0.024), "Iron_Dark")
    out = WALL_R @ trans(1.63, 0.0, 0.0)
    return mb.build("Prop_Wall_Banner", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Plum wall banner with gold border and elixir-flask crest",
        "support": "Wall_Right",
    })


# ---------------------------------------------------------------------------
# Wall tool rack (left wall, above the workbench)
# ---------------------------------------------------------------------------
def build_tool_rack(collection, root):
    mb = MeshBuilder("Prop_Wall_ToolRack")
    # origin on left wall plank face at world (-0.888, -0.74, 1.31); +x along wall (+Y), -y into room (+X)
    mb.box(I4, (0.0, -0.012, 0.0), (0.26, 0.024, 0.085),
           {"all": "Wood_Mid", "front": "Wood_Light_B", "top": "Wood_Light_B"})
    for px in (-0.11, -0.037, 0.037, 0.11):
        mb.cyl(I4, (px, -0.024, 0.012), (px, -0.060, 0.022), 0.010, 0.012, 6, "Brass", mat_top="Brass", mat_bottom="Brass")
    # copper ladle
    mb.cyl(I4, (-0.095, -0.046, 0.02), (-0.095, -0.060, -0.185), 0.008, 0.008, 6, "Copper", mat_top="Copper")
    mb.lathe(I4, (-0.095, -0.062, -0.205), [(0.010, -0.040), (0.036, -0.022), (0.046, 0.000), (0.040, 0.004)],
             8, lambda b, i: "Copper" if b else "Iron_Dark", cap_bottom="Copper")
    # iron skillet
    mb.cyl(I4, (0.0, -0.046, 0.02), (0.0, -0.052, -0.118), 0.009, 0.008, 6, "Iron_Dark", mat_top="Iron_Dark")
    mb.lathe(I4, (0.0, -0.054, -0.142), [(0.052, -0.016), (0.064, 0.010), (0.054, 0.010), (0.044, -0.004)],
             10, lambda b, i: "Iron_Mid" if i % 2 else "Iron_Dark", cap_bottom="Iron_Dark")
    add_octa(mb, I4, (0.0, -0.054, -0.142), 0.014, "Iron_Hi", sz=0.6)
    # ring with two brass keys
    ring_pts = [Vector((0.095 + 0.024 * cos(radians(a)), -0.048, -0.025 + 0.024 * sin(radians(a)))) for a in (90, 210, 330)]
    for p, q in zip(ring_pts, ring_pts[1:] + ring_pts[:1]):
        mb.beam(I4, p, q, 0.007, 0.007, "Brass", up=(0.0, 1.0, 0.0))
    for kx, klen, ang in ((0.078, -0.130, 12.0), (0.112, -0.105, -14.0)):
        ar = radians(ang)
        p1 = Vector((kx, -0.048, -0.045))
        p2 = p1 + Vector((sin(ar) * 0.0 + sin(ar), 0.0, -1.0)) * (-klen)
        p2.x = kx + sin(ar) * (-klen) * 0.4
        mb.beam(I4, p1, p2, 0.010, 0.010, "Brass", up=(0.0, 1.0, 0.0))
        mb.box(I4, (p2.x + 0.016, p2.y, p2.z + 0.012), (0.026, 0.010, 0.012), "Brass")
    out = WALL_L @ trans(0.26, 0.0, 1.16)
    return mb.build("Prop_Wall_ToolRack", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Wall tool rack with copper ladle, iron skillet and brass keys",
        "support": "Wall_Left",
    })


# ---------------------------------------------------------------------------
# Ladder (leaning on the right wall)
# ---------------------------------------------------------------------------
def build_ladder(collection, root):
    mb = MeshBuilder("Prop_Ladder")
    # local +x along wall (+X), -y into room (-Y), z above FLOOR_Z
    top = Vector((0.0, -0.030, 1.02))
    foot = Vector((0.0, -0.250, 0.019))
    for sx in (-1, 1):
        mb.beam(I4, Vector((sx * 0.115, foot.y, foot.z)), Vector((sx * 0.115, top.y, top.z)), 0.036, 0.038, "Wood_Mid")
    for t in (0.16, 0.33, 0.50, 0.67, 0.84):
        c = foot.lerp(top, t)
        mb.beam(I4, (c.x - 0.132, c.y, c.z), (c.x + 0.132, c.y, c.z), 0.028, 0.024, "Wood_Light_B")
    out = WALL_R @ trans(1.26, 0.0, 0.0)
    return mb.build("Prop_Ladder", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Five-rung wooden ladder leaning on the right wall",
        "support": "Wall_Right_Floor",
    })


# ---------------------------------------------------------------------------
# Broom (leaning into the right-hand corner)
# ---------------------------------------------------------------------------
def build_broom(collection, root):
    mb = MeshBuilder("Prop_Broom")
    d = Vector((0.060, 0.260, 1.02))
    lift = 0.086 * sqrt(d.x * d.x + d.y * d.y) / d.length   # tilted bristle rim touches the floor exactly
    foot = Vector((0.800, 0.580, FLOOR_Z + lift))
    F = frame_matrix(foot, Vector((d.y, -d.x, 0.0)), d)
    mb.cyl(I4, (0.0, 0.0, 0.215), (0.0, 0.0, 1.045), 0.013, 0.015, 6, "Wood_Mid", mat_top="Wood_End")
    bristle = [(0.086, 0.0), (0.076, 0.050), (0.050, 0.160), (0.032, 0.225), (0.023, 0.268)]
    mb.lathe(I4, (0.0, 0.0, 0.0), bristle, 8,
             lambda b, i: "Straw" if (i + b) % 3 else "Straw_Dark", phase=radians(22.5), cap_bottom="Straw_Dark")
    for zb in (0.165, 0.232):
        r = 0.050 if zb < 0.2 else 0.032
        mb.lathe(I4, (0.0, 0.0, 0.0), [(r + 0.004, zb - 0.012), (r + 0.007, zb), (r + 0.004, zb + 0.012)],
                 8, lambda b, i: "Rope", phase=radians(22.5))
    return mb.build("Prop_Broom", collection, root, matrix=F, props={
        "prop": True, "prop_group": "decor", "label": "Straw broom leaning into the right corner",
    })


# ---------------------------------------------------------------------------
# Small chest (under the banner)
# ---------------------------------------------------------------------------
def build_chest(collection, root):
    mb = MeshBuilder("Prop_Small_Chest")
    mb.box(I4, (0.0, 0.0, 0.050), (0.280, 0.200, 0.100),
           {"all": "Wood_Mid", "front": "Wood_Light_B", "top": "Wood_Mid"})
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(I4, (sx * 0.132, sy * 0.092, 0.052), (0.024, 0.024, 0.104), "Wood_Dark")
    # lid: extruded chamfered profile in (y, z)
    prof = [(0.106, 0.100), (0.106, 0.128), (0.070, 0.172), (-0.070, 0.172), (-0.106, 0.128), (-0.106, 0.100)]
    x0, x1 = -0.147, 0.147
    n = len(prof)
    pts = [Vector((x0, y, z)) for y, z in prof] + [Vector((x1, y, z)) for y, z in prof]
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append(((i, j, n + j, n + i), "Wood_Light" if prof[i][1] > 0.12 and prof[j][1] > 0.12 else "Wood_Mid"))
    faces.append((tuple(range(n - 1, -1, -1)), "Wood_Dark"))
    faces.append((tuple(range(n, 2 * n)), "Wood_Mid"))
    mb.add_multi(pts, faces)
    # brass straps, lock plate and hinges
    for sx in (-0.085, 0.085):
        mb.box(I4, (sx, 0.0, 0.174), (0.024, 0.142, 0.014), "Brass")
        mb.box(I4, (sx, 0.0705, 0.148), (0.024, 0.008, 0.040), "Brass")
        mb.box(I4, (sx, 0.109, 0.104), (0.030, 0.012, 0.030), "Iron_Dark")
    mb.box(I4, (0.0, -0.108, 0.108), (0.050, 0.014, 0.056), "Brass")
    mb.box(I4, (0.0, -0.116, 0.106), (0.012, 0.006, 0.020), "Void")
    out = trans(0.600, 0.760, FLOOR_Z)
    return mb.build("Prop_Small_Chest", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Small banded wooden chest with brass lock",
        "lid_top_z": 0.172, "lid_top_world_z": FLOOR_Z + 0.172,
    })


def build_crystal_ball(collection, root):
    mb = MeshBuilder("Prop_Crystal_Ball")
    mb.cyl(I4, (0.0, 0.0, 0.0), (0.0, 0.0, 0.010), 0.032, 0.028, 8, "Brass", mat_top="Brass", mat_bottom="Brass")
    for a in (90.0, 210.0, 330.0):
        mb.beam(I4, circ(0.058, a, 0.006), circ(0.042, a, 0.052), 0.013, 0.013, "Brass")
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.036, 0.046), (0.052, 0.052), (0.052, 0.060), (0.036, 0.066)],
             8, lambda b, i: "Brass" if (i + b) % 4 else "Gold_Trim")
    mb.ico(I4, (0.0, 0.0, 0.106), (0.056, 0.056, 0.058), 2, "Emit_Orb", jitter=0.02, seed=3.2)
    out = trans(0.600, 0.755, FLOOR_Z + 0.172)
    return mb.build("Prop_Crystal_Ball", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Glowing crystal ball on a brass tripod",
        "support": "Prop_Small_Chest", "orb_world": [0.600, 0.755, round(FLOOR_Z + 0.172 + 0.106, 4)],
    })


# ---------------------------------------------------------------------------
# Skull candle (on top of the bookcase)
# ---------------------------------------------------------------------------
def build_skull_candle(collection, root):
    mb = MeshBuilder("Prop_Skull_Candle")
    mb.ico(I4, (0.0, 0.006, 0.050), (0.047, 0.052, 0.046), 2, "Bone", jitter=0.05, seed=8.1)
    mb.box(I4, (0.0, -0.030, 0.025), (0.060, 0.046, 0.040), {"all": "Bone", "bottom": "Bone"})
    mb.box(I4, (0.0, -0.044, 0.052), (0.072, 0.022, 0.015), "Bone")
    for sx in (-1, 1):
        mb.box(I4, (sx * 0.0175, -0.0545, 0.040), (0.019, 0.008, 0.021), "Void")
        mb.box(I4, (sx * 0.031, -0.032, 0.022), (0.012, 0.034, 0.016), "Bone")
    add_octa(mb, I4, (0.0, -0.0545, 0.022), 0.010, "Void", sy=0.35, sz=1.15)
    mb.box(I4, (0.0, -0.051, 0.003), (0.056, 0.010, 0.018), "Void")
    for k in range(5):
        mb.box(I4, (-0.024 + k * 0.012, -0.056, 0.003), (0.008, 0.008, 0.017), "Bone")
    # candle sitting in a wax pool on the cranium
    mb.cyl(I4, (0.0, 0.006, 0.088), (0.0, 0.006, 0.112), 0.034, 0.030, 8, "Candle_Wax", mat_top="Candle_Wax", mat_bottom="Candle_Wax")
    mb.cyl(I4, (0.0, 0.006, 0.112), (0.0, 0.006, 0.150), 0.021, 0.019, 8, "Candle_Wax", mat_top="Candle_Wax")
    mb.box(I4, (0.019, 0.000, 0.130), (0.010, 0.012, 0.040), "Candle_Wax")
    mb.box(I4, (-0.018, 0.012, 0.121), (0.010, 0.011, 0.026), "Candle_Wax")
    fz = 0.152
    mb.cyl(I4, (0.0, 0.006, fz), (0.0, 0.006, fz + 0.016), 0.011, 0.012, 4, "Emit_Candle", phase=radians(45))
    mb.cyl(I4, (0.0, 0.006, fz + 0.016), (0.0, 0.006, fz + 0.046), 0.012, 0.0, 4, "Emit_Candle", phase=radians(45))
    out = BOOKSHELF_MATRIX @ trans(-0.130, -0.128, 1.223)
    return mb.build("Prop_Skull_Candle", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Skull candle on the bookcase cornice",
        "support": "Prop_Bookshelf",
    })


# ---------------------------------------------------------------------------
# Ingredient sacks
# ---------------------------------------------------------------------------
def build_sacks(collection, root):
    mb = MeshBuilder("Prop_Ingredient_Sacks")
    # open sack spilling herb powder
    mb.lathe(I4, (-0.060, 0.020, 0.0),
             [(0.072, 0.0), (0.096, 0.030), (0.102, 0.085), (0.088, 0.132), (0.098, 0.154),
              (0.092, 0.168), (0.074, 0.160), (0.064, 0.128)], 8,
             lambda b, i: "Burlap" if (i + b) % 3 else "Burlap_Dark", phase=radians(22.5), cap_bottom="Burlap_Dark")
    mb.lathe(I4, (-0.060, 0.020, 0.0), [(0.064, 0.126), (0.034, 0.140), (0.0, 0.148)], 8,
             lambda b, i: "Herb_Green" if i % 2 else "Herb_Light", phase=radians(22.5))
    mb.lathe(I4, (-0.060, 0.020, 0.0), [(0.090, 0.130), (0.094, 0.140), (0.090, 0.150)], 8,
             lambda b, i: "Rope", phase=radians(22.5))
    # lying sack with tied neck
    mb.ico(I4, (0.090, -0.082, 0.058), (0.086, 0.060, 0.058), 2,
           None, jitter=0.09, seed=4.4,
           mat_fn=lambda fi, c, f: "Burlap" if (fi * 7 + 3) % 5 else "Burlap_Dark")
    mb.cyl(I4, (0.160, -0.082, 0.052), (0.200, -0.086, 0.062), 0.026, 0.034, 6, "Burlap_Dark",
           mat_top="Burlap_Dark", mat_bottom="Burlap_Dark")
    mb.cyl(I4, (0.156, -0.082, 0.051), (0.166, -0.083, 0.054), 0.031, 0.031, 6, "Rope")
    # small tied sack
    mb.lathe(I4, (-0.130, -0.100, 0.0),
             [(0.050, 0.0), (0.068, 0.025), (0.070, 0.070), (0.045, 0.104), (0.028, 0.112),
              (0.044, 0.132), (0.032, 0.142), (0.0, 0.142)], 8,
             lambda b, i: "Burlap" if (i + 2 * b) % 4 else "Burlap_Dark", phase=radians(22.5),
             cap_bottom="Burlap_Dark")
    mb.lathe(I4, (-0.130, -0.100, 0.0), [(0.046, 0.106), (0.050, 0.114), (0.046, 0.122)], 8,
             lambda b, i: "Rope", phase=radians(22.5))
    out = trans(0.490, 0.470, FLOOR_Z) @ rot_z(-15.0)
    return mb.build("Prop_Ingredient_Sacks", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Three burlap ingredient sacks, one open with green herbs",
    })


# ---------------------------------------------------------------------------
# Stacked crates (foreground, carry three potion bottles)
# ---------------------------------------------------------------------------
CRATE_XY = (0.040, -0.640)
CRATE_TOP_OFFSET = (0.012, 0.006, 0.240)
CRATE_TOP_ROT = 7.0
CRATE_LID_LOCAL_Z = 0.160
CRATE_TOP_MATRIX = trans(CRATE_XY[0], CRATE_XY[1], FLOOR_Z) @ trans(*CRATE_TOP_OFFSET) @ rot_z(CRATE_TOP_ROT)
CRATE_LID_WORLD_Z = FLOOR_Z + CRATE_TOP_OFFSET[2] + CRATE_LID_LOCAL_Z


def build_crates(collection, root):
    mb = MeshBuilder("Prop_Crates")
    # bottom crate: 0.32 x 0.27 x 0.24
    rows = [(0.039, "Wood_Light_B"), (0.119, "Wood_Mid"), (0.199, "Wood_Light_B")]
    for zc, tone in rows:
        for sy in (-1, 1):
            mb.box(I4, (0.0, sy * 0.125, zc), (0.32, 0.020, 0.074), {"all": "Wood_Mid", "front": tone, "back": tone, "top": tone})
        for sx in (-1, 1):
            mb.box(I4, (sx * 0.150, 0.0, zc), (0.020, 0.25, 0.074), {"all": "Wood_Mid", "right": tone, "left": tone, "top": tone})
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(I4, (sx * 0.148, sy * 0.123, 0.119), (0.036, 0.036, 0.238), "Wood_Dark")
    lid_tones = ["Wood_Light", "Wood_Light_B", "Wood_Light_B", "Wood_Light"]
    for k, yc in enumerate((-0.1005, -0.0335, 0.0335, 0.1005)):
        mb.box(I4, (0.0, yc, 0.230), (0.32, 0.063, 0.020), {"all": "Wood_Mid", "top": lid_tones[k]})
    mb.beam(I4, (-0.112, -0.138, 0.030), (0.112, -0.138, 0.205), 0.044, 0.016, "Wood_Plank_B", up=(0.0, 1.0, 0.0))
    mb.beam(I4, (0.163, -0.098, 0.030), (0.163, 0.098, 0.205), 0.044, 0.016, "Wood_Plank_B", up=(1.0, 0.0, 0.0))
    # top crate: 0.26 x 0.21 x 0.16, rotated on the lid
    M2 = trans(*CRATE_TOP_OFFSET) @ rot_z(CRATE_TOP_ROT)
    for zc, tone in ((0.039, "Wood_Light_B"), (0.113, "Wood_Mid")):
        for sy in (-1, 1):
            mb.box(M2, (0.0, sy * 0.097, zc), (0.26, 0.018, 0.074), {"all": "Wood_Mid", "front": tone, "back": tone, "top": tone})
        for sx in (-1, 1):
            mb.box(M2, (sx * 0.122, 0.0, zc), (0.018, 0.194, 0.074), {"all": "Wood_Mid", "right": tone, "left": tone, "top": tone})
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box(M2, (sx * 0.118, sy * 0.093, 0.079), (0.030, 0.030, 0.158), "Wood_Dark")
    for k, yc in enumerate((-0.068, 0.0, 0.068)):
        mb.box(M2, (0.0, yc, 0.151), (0.26, 0.063, 0.018), {"all": "Wood_Mid", "top": "Wood_Light" if k != 1 else "Wood_Light_B"})
    mb.beam(M2, (-0.088, -0.108, 0.020), (0.088, -0.108, 0.138), 0.036, 0.014, "Wood_Plank_B", up=(0.0, 1.0, 0.0))
    out = trans(CRATE_XY[0], CRATE_XY[1], FLOOR_Z)
    corners = [CRATE_TOP_MATRIX @ Vector((sx * 0.13, sy * 0.105, CRATE_LID_LOCAL_Z))
               for sx in (-1, 1) for sy in (-1, 1)]
    return mb.build("Prop_Crates", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Two stacked slatted wooden crates",
        "top_local_z": CRATE_TOP_OFFSET[2] + CRATE_LID_LOCAL_Z,
        "top_world_z": CRATE_LID_WORLD_Z,
        "top_rect": [round(min(c.x for c in corners), 5), round(max(c.x for c in corners), 5),
                     round(min(c.y for c in corners), 5), round(max(c.y for c in corners), 5)],
        "top_crate_rot_deg": CRATE_TOP_ROT,
    })


# ---------------------------------------------------------------------------
# Oak barrel (foreground right, carries two potion bottles)
# ---------------------------------------------------------------------------
BARREL_XY = (0.790, -0.660)
BARREL_PROFILE = [(0.120, 0.0), (0.136, 0.035), (0.150, 0.130), (0.152, 0.210), (0.142, 0.310), (0.124, 0.420)]
BARREL_LID_Z = 0.416


def _barrel_r(z):
    for (r0, z0), (r1, z1) in zip(BARREL_PROFILE[:-1], BARREL_PROFILE[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / (z1 - z0)
            return r0 + (r1 - r0) * t
    return BARREL_PROFILE[-1][0]


def build_barrel(collection, root):
    mb = MeshBuilder("Prop_Barrel")
    sides = 12
    phase = radians(15.0)
    staves = ["Wood_Plank_A", "Wood_Plank_B", "Wood_Plank_C", "Wood_Plank_B", "Wood_Plank_A", "Wood_Plank_D"]

    def stave_mat(band, seg):
        return staves[(seg + band) % len(staves)]

    prof = BARREL_PROFILE + [(0.112, 0.420), (0.112, BARREL_LID_Z)]
    mb.lathe(I4, (0.0, 0.0, 0.0), prof, sides, stave_mat, phase=phase, cap_bottom="Wood_Dark")
    for z0, z1 in ((0.050, 0.088), (0.182, 0.222), (0.336, 0.372)):
        mb.lathe(I4, (0.0, 0.0, 0.0), [(_barrel_r(z0) + 0.006, z0), (_barrel_r(z1) + 0.006, z1)], sides,
                 lambda b, i: "Iron_Mid" if i % 3 else "Iron_Hi", phase=phase)
    # recessed plank lid
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.112, BARREL_LID_Z), (0.056, BARREL_LID_Z + 0.002), (0.0, BARREL_LID_Z + 0.002)],
             sides, lambda b, i: "Wood_Light" if i % 2 else "Wood_Light_B", phase=phase)
    mb.cyl(I4, (0.040, 0.020, BARREL_LID_Z + 0.002), (0.040, 0.020, BARREL_LID_Z + 0.016), 0.017, 0.019, 8, "Cork", mat_top="Cork", mat_bottom="Cork")
    out = trans(BARREL_XY[0], BARREL_XY[1], FLOOR_Z)
    return mb.build("Prop_Barrel", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Oak barrel with three iron hoops and corked bung",
        "lid_world_z": FLOOR_Z + BARREL_LID_Z + 0.002, "radius": 0.152,
        "lid_centre": [BARREL_XY[0], BARREL_XY[1]], "lid_radius": 0.111,
    })


# ---------------------------------------------------------------------------
# Potted mushrooms (foreground)
# ---------------------------------------------------------------------------
def add_mushroom(mb, base, stem_h, cap_r, cap_h, mat_cap, sides=8, lean=(0.0, 0.0), spots=0, seed=0.0):
    bx, by, bz = base
    top = Vector((bx + lean[0], by + lean[1], bz + stem_h))
    mb.cyl(I4, (bx, by, bz), top, cap_r * 0.30, cap_r * 0.22, 6, "Mushroom_Stem")
    F = Matrix.Translation(top)
    ph = radians(22.5) if sides == 8 else 0.0
    under = [(cap_r * 0.22, -0.10 * cap_h), (cap_r, 0.0)]
    mb.lathe(F, (0.0, 0.0, 0.0), under, sides, lambda b, i: "Mushroom_Stem", phase=ph)
    dome = [(cap_r, 0.0), (cap_r * 0.90, cap_h * 0.45), (cap_r * 0.52, cap_h * 0.86), (0.0, cap_h)]
    mb.lathe(F, (0.0, 0.0, 0.0), dome, sides, lambda b, i, m=mat_cap: m, phase=ph)
    for k in range(spots):
        a = radians(k * 137.5 + seed * 53.0)
        rr = cap_r * (0.34 + 0.22 * (k % 2))
        zz = cap_h * (0.80 - 0.42 * (rr / cap_r) ** 1.5)
        pos = top + Vector((rr * cos(a), rr * sin(a), zz))
        add_octa(mb, I4, pos, cap_r * 0.17, "Mushroom_Spot", sz=0.36)


def build_mushrooms(collection, root):
    mb = MeshBuilder("Prop_Potted_Mushrooms")
    pot = [(0.062, 0.0), (0.090, 0.020), (0.100, 0.085), (0.090, 0.140), (0.104, 0.150),
           (0.106, 0.172), (0.086, 0.172), (0.086, 0.150)]
    mb.lathe(I4, (0.0, 0.0, 0.0), pot, 10,
             lambda b, i: "Terracotta" if (i + b) % 4 else "Terracotta_Dark", phase=radians(18.0), cap_bottom="Terracotta_Dark")
    mb.lathe(I4, (0.0, 0.0, 0.0), [(0.086, 0.150), (0.040, 0.154), (0.0, 0.152)], 10,
             lambda b, i: "Soil" if i % 3 else "Bark", phase=radians(18.0))
    soil_z = 0.152
    add_mushroom(mb, (-0.018, 0.012, soil_z), 0.115, 0.060, 0.052, "Mushroom_Red", lean=(0.008, 0.004), spots=4, seed=1.0)
    add_mushroom(mb, (0.045, -0.030, soil_z), 0.082, 0.046, 0.041, "Mushroom_Red", lean=(-0.006, 0.004), spots=3, seed=2.3)
    add_mushroom(mb, (-0.048, -0.034, soil_z), 0.058, 0.034, 0.031, "Mushroom_Red", lean=(0.004, -0.004), spots=2, seed=3.7)
    add_mushroom(mb, (0.052, 0.042, soil_z), 0.050, 0.026, 0.024, "Emit_Mushroom", sides=6, lean=(-0.004, -0.004), seed=4.9)
    add_mushroom(mb, (-0.014, 0.060, soil_z), 0.036, 0.019, 0.018, "Emit_Mushroom", sides=6, lean=(0.002, -0.006), seed=6.1)
    out = trans(0.440, -0.840, FLOOR_Z)
    return mb.build("Prop_Potted_Mushrooms", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Terracotta pot with three red-capped mushrooms and two glowing sprouts",
    })


# ---------------------------------------------------------------------------
# Crystal cluster
# ---------------------------------------------------------------------------
def add_crystal(mb, base, rx_deg, ry_deg, height, radius, mat, sides=6):
    M = trans(*base) @ rot_x(rx_deg) @ rot_y(ry_deg)
    prof = [(radius * 0.72, 0.0), (radius, height * 0.16), (radius * 0.90, height * 0.74), (0.0, height)]
    mb.lathe(M, (0.0, 0.0, 0.0), prof, sides,
             lambda b, i: mat if (i + b) % 3 else ("Emit_Crystal" if mat == "Emit_Crystal_Violet" else "Emit_Crystal_Violet"),
             phase=radians(30.0))


def build_crystals(collection, root):
    mb = MeshBuilder("Prop_Crystal_Cluster")
    mb.ico(I4, (0.0, 0.0, 0.046), (0.115, 0.105, 0.042), 2, None, jitter=0.10, seed=12.0,
           mat_fn=lambda fi, c, f: "Slate_Rock" if (fi * 5 + 1) % 3 else "Slate_Rock_Dark")
    specs = [((-0.020, 0.010, 0.050), 6.0, -8.0, 0.220, 0.036, "Emit_Crystal"),
             ((0.040, 0.020, 0.045), -10.0, 16.0, 0.170, 0.030, "Emit_Crystal_Violet"),
             ((-0.055, -0.020, 0.040), 14.0, -24.0, 0.130, 0.026, "Emit_Crystal"),
             ((0.010, -0.050, 0.036), -28.0, 4.0, 0.110, 0.024, "Emit_Crystal_Violet"),
             ((0.070, -0.030, 0.032), -16.0, 32.0, 0.090, 0.020, "Emit_Crystal"),
             ((-0.020, 0.060, 0.036), 30.0, -4.0, 0.085, 0.019, "Emit_Crystal_Violet")]
    for b, rx, ry, h, r, mat in specs:
        add_crystal(mb, b, rx, ry, h, r, mat)
    out = trans(0.500, 0.170, FLOOR_Z)
    return mb.build("Prop_Crystal_Cluster", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Six glowing aqua and violet crystals on a slate base",
    })


# ---------------------------------------------------------------------------
# Stool (carries one potion bottle)
# ---------------------------------------------------------------------------
STOOL_XY = (0.170, 0.420)
STOOL_TOP_Z = 0.305


def build_stool(collection, root):
    mb = MeshBuilder("Prop_Stool")
    octo = [(0.105 * cos(radians(18 + 36 * k)), 0.105 * sin(radians(18 + 36 * k))) for k in range(10)]
    mb.prism(I4, octo, 0.270, STOOL_TOP_Z, "Wood_Mid", mat_top="Wood_Light", mat_bottom="Wood_Dark")
    feet = []
    for a in (90.0, 210.0, 330.0):
        p_foot = circ(0.100, a, 0.003)
        p_top = circ(0.060, a, 0.274)
        feet.append((p_foot, p_top))
        mb.beam(I4, p_foot, p_top, 0.038, 0.038, "Wood_Mid", up=(sin(radians(a)), -cos(radians(a)), 0.0))
    for k in range(3):
        p0, q0 = feet[k]
        p1, q1 = feet[(k + 1) % 3]
        a0 = p0.lerp(q0, 0.40)
        a1 = p1.lerp(q1, 0.40)
        mb.beam(I4, a0, a1, 0.022, 0.022, "Wood_Dark")
    out = trans(STOOL_XY[0], STOOL_XY[1], FLOOR_Z)
    return mb.build("Prop_Stool", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Three-legged oak stool with stretchers",
        "seat_world_z": FLOOR_Z + STOOL_TOP_Z, "seat_radius": 0.100,
        "seat_centre": [STOOL_XY[0], STOOL_XY[1]],
    })


# ---------------------------------------------------------------------------
# Rune-engraved floor sigil (foreground centre)
# ---------------------------------------------------------------------------
SIGIL_XY = (0.200, -0.200)


def build_sigil(collection, root):
    mb = MeshBuilder("Prop_Rune_Sigil")
    n = 12
    outer = [(0.272 * cos(radians(15 + 30 * k)), 0.272 * sin(radians(15 + 30 * k))) for k in range(n)]
    mb.prism(I4, outer, 0.0, 0.006, "Rune_Inlay", mat_top="Rune_Inlay_Mid")
    ph = radians(15.0)
    # raised outer ring
    mb.annulus(I4, 0.244, 0.272, 0.012, n, "Rune_Inlay", phase=ph, z0=0.004,
               outer_side="Rune_Inlay", inner_side="Rune_Inlay")
    # glowing circle lines
    zl = 0.0078
    mb.annulus(I4, 0.226, 0.238, zl, n, "Emit_Rune", phase=ph)
    mb.annulus(I4, 0.108, 0.117, zl, n, "Emit_Rune", phase=ph)
    # pentagram chords between inner-circle points
    pts = [Vector((0.110 * cos(radians(-90 + 72 * k + 36)), 0.110 * sin(radians(-90 + 72 * k + 36)))) for k in range(5)]
    for k in range(5):
        a = pts[k]
        b = pts[(k + 2) % 5]
        mb.bar((a.x, a.y), (b.x, b.y), 0.0105, "Emit_Rune", z=zl + 0.0004)
    # eight angular rune glyphs between the circles
    for k in range(8):
        a = radians(22.5 + 45 * k)
        radial = Vector((cos(a), sin(a)))
        tang = Vector((-sin(a), cos(a)))
        c = radial * 0.172
        L = 0.030
        hw = 0.0065
        # every glyph has a stem tangent to the ring
        mb.bar((c.x - tang.x * L, c.y - tang.y * L), (c.x + tang.x * L, c.y + tang.y * L), hw, "Emit_Rune", z=zl + 0.0006)
        kind = k % 4
        if kind == 0:      # T with radial stem inward
            mb.bar((c.x, c.y), (c.x - radial.x * 0.034, c.y - radial.y * 0.034), hw, "Emit_Rune", z=zl + 0.0006)
        elif kind == 1:    # V pointing outward
            mb.bar((c.x + tang.x * L, c.y + tang.y * L), (c.x + radial.x * 0.030, c.y + radial.y * 0.030), hw, "Emit_Rune", z=zl + 0.0006)
            mb.bar((c.x - tang.x * L, c.y - tang.y * L), (c.x + radial.x * 0.030, c.y + radial.y * 0.030), hw, "Emit_Rune", z=zl + 0.0006)
        elif kind == 2:    # fork outward
            mb.bar((c.x, c.y), (c.x + radial.x * 0.032, c.y + radial.y * 0.032), hw, "Emit_Rune", z=zl + 0.0006)
            mb.bar((c.x - tang.x * L * 0.7, c.y - tang.y * L * 0.7), (c.x + radial.x * 0.028, c.y + radial.y * 0.028), hw, "Emit_Rune", z=zl + 0.0006)
        else:              # double stem inward
            mb.bar((c.x + tang.x * L * 0.6, c.y + tang.y * L * 0.6), (c.x - radial.x * 0.030, c.y - radial.y * 0.030), hw, "Emit_Rune", z=zl + 0.0006)
            mb.bar((c.x - tang.x * L * 0.6, c.y - tang.y * L * 0.6), (c.x - radial.x * 0.030, c.y - radial.y * 0.030), hw, "Emit_Rune", z=zl + 0.0006)
    out = trans(SIGIL_XY[0], SIGIL_XY[1], FLOOR_Z)
    return mb.build("Prop_Rune_Sigil", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Rune-engraved floor sigil with pentagram and glowing glyphs",
        "radius": 0.272,
    })


# ---------------------------------------------------------------------------
# Strip rug (between workbench and sigil)
# ---------------------------------------------------------------------------
def build_rug(collection, root):
    mb = MeshBuilder("Prop_Rug")
    W, L = 0.30, 0.50
    mb.box(I4, (0.0, 0.0, 0.004), (W, L, 0.008), {"all": "Cloth_Red_Deep", "top": "Cloth_Red"})
    zt = 0.0088

    def top_quad(xa, xb, ya, yb, mat):
        mb.quad(Vector((xa, ya, zt)), Vector((xb, ya, zt)), Vector((xb, yb, zt)), Vector((xa, yb, zt)), mat)

    # cream borders
    top_quad(-0.138, -0.112, -0.225, 0.225, "Cloth_Cream")
    top_quad(0.112, 0.138, -0.225, 0.225, "Cloth_Cream")
    top_quad(-0.138, 0.138, 0.206, 0.228, "Cloth_Cream")
    top_quad(-0.138, 0.138, -0.228, -0.206, "Cloth_Cream")
    # teal bands and gold centre stripe
    top_quad(-0.078, -0.050, -0.200, 0.200, "Cloth_Teal")
    top_quad(0.050, 0.078, -0.200, 0.200, "Cloth_Teal")
    top_quad(-0.014, 0.014, -0.200, 0.200, "Cloth_Gold")
    # three gold diamonds on the centre line
    for cy in (-0.13, 0.0, 0.13):
        mb.quad(Vector((0.0, cy - 0.036, zt)), Vector((0.034, cy, zt)), Vector((0.0, cy + 0.036, zt)),
                Vector((-0.034, cy, zt)), "Cloth_Gold")
    # fringe tassels on both ends (two-sided thin quads)
    for sy in (-1, 1):
        y0 = sy * 0.250
        y1 = sy * 0.279
        for k in range(7):
            fx = -0.132 + k * 0.044
            a = Vector((fx - 0.008, y0, 0.006))
            b = Vector((fx + 0.008, y0, 0.006))
            c = Vector((fx + 0.004, y1, 0.006))
            d = Vector((fx - 0.004, y1, 0.006))
            mb.add([a, b, c, d], [(0, 1, 2, 3), (3, 2, 1, 0)], "Cloth_Cream")
    out = trans(-0.270, -0.295, FLOOR_Z)
    return mb.build("Prop_Rug", collection, root, matrix=out, props={
        "prop": True, "prop_group": "decor", "label": "Woven strip rug with cream, teal and gold bands and fringe",
        "width_m": W, "length_m": L,
    })


# ---------------------------------------------------------------------------
# Studio: black world, practical + cool lights, cameras, render settings
# ---------------------------------------------------------------------------
HERO_AZ_DEG = 45.0
HERO_EL_DEG = degrees(atan2(1.0, sqrt(2.0)))    # 35.2643897 deg (atan(1/sqrt 2))
HERO_DIR = Vector((sin(radians(HERO_AZ_DEG)) * cos(radians(HERO_EL_DEG)),
                   -cos(radians(HERO_AZ_DEG)) * cos(radians(HERO_EL_DEG)),
                   sin(radians(HERO_EL_DEG))))


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.worlds):
        for item in list(block):
            if item.users == 0:
                block.remove(item)


def setup_world(scene):
    world = bpy.data.worlds.new("Workshop_Black_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bg.inputs["Strength"].default_value = 0.0
    world.color = (0.0, 0.0, 0.0)
    return world


def add_light(collection, name, kind, loc, target, energy, color_hex, size=None, radius=None, tags=None):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = hex_lin(color_hex)
    if kind == "AREA":
        data.shape = "DISK"
        data.size = size or 1.0
    if kind == "POINT":
        data.shadow_soft_size = radius or 0.05
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = Vector(loc)
    if target is not None:
        direction = Vector(loc) - Vector(target)
        obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    obj["role"] = tags.get("role", "studio") if tags else "studio"
    obj["color_hex"] = color_hex
    if tags:
        for key, value in tags.items():
            obj[key] = value
    return obj


CANDLE_FLAME = world_of(bench_spot(0.272, -0.100), -0.028, 0.012, 0.132)
ORB_CENTRE = Vector((0.600, 0.755, FLOOR_Z + 0.172 + 0.106))


def setup_studio(scene, diorama_collection):
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)

    # --- Lamps: three warm practicals + a cool blue fill rig ---
    add_light(studio, "Light_Lantern_Warm", "POINT", tuple(LANTERN_FLAME_WORLD), None, 26.0, "#FFA24A",
              radius=0.035, tags={"role": "practical_lantern", "warm": True})
    add_light(studio, "Light_Hearth_Embers", "POINT",
              (CAULDRON_XY[0] + 0.150, CAULDRON_XY[1] - 0.150, FLOOR_Z + 0.135), None, 6.0, "#FF6A2A",
              radius=0.055, tags={"role": "practical_hearth", "warm": True})
    add_light(studio, "Light_Cauldron_Elixir", "POINT",
              (CAULDRON_XY[0] + 0.02, CAULDRON_XY[1] - 0.02, FLOOR_Z + 0.64), None, 8.0, "#58F07C",
              radius=0.10, tags={"role": "practical_elixir", "cool": True})
    add_light(studio, "Light_Candles_Warm", "POINT", tuple(CANDLE_FLAME + Vector((0.0, 0.0, 0.04))), None, 2.2, "#FFC46B",
              radius=0.03, tags={"role": "practical_candles", "warm": True})
    add_light(studio, "Light_Orb_Glow", "POINT", (ORB_CENTRE.x, ORB_CENTRE.y - 0.04, ORB_CENTRE.z + 0.02), None, 1.4, "#6FE9FF",
              radius=0.05, tags={"role": "practical_orb", "cool": True})
    add_light(studio, "Light_Fill_Cool", "AREA", (3.0, -2.2, 3.2), (0.0, 0.1, 0.8), 155.0, "#86AEFF",
              size=3.0, tags={"role": "cool_fill", "cool": True})
    add_light(studio, "Light_Rim_Cool", "AREA", (-1.6, -3.4, 2.9), (-0.1, 0.0, 0.8), 72.0, "#6F9BFF",
              size=2.4, tags={"role": "cool_fill", "cool": True})
    add_light(studio, "Light_Top_Frost", "AREA", (0.6, -0.6, 4.2), (0.0, 0.0, 0.8), 55.0, "#C4D4FF",
              size=1.8, tags={"role": "cool_fill", "cool": True})

    # --- Hero camera: orthographic isometric, elevation 35.264 deg, azimuth 45 deg ---
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    cam["res_x"] = 1200
    cam["res_y"] = 1500
    cam["exposure"] = 0.0
    fit_ortho_camera(cam, HERO_DIR, diorama_collection, aspect=1200.0 / 1500.0, margin=1.06)

    # --- Detail camera: close-up of cauldron, workbench and bookcase ---
    cam_d = bpy.data.cameras.new("Cam_Detail")
    cam_do = bpy.data.objects.new("Cam_Detail", cam_d)
    studio.objects.link(cam_do)
    cam_d.lens = 50.0
    cam_d.clip_start = 0.05
    cam_d.clip_end = 100.0
    cam_do["res_x"] = 1600
    cam_do["res_y"] = 1000
    cam_do["exposure"] = 0.0
    d_target = Vector((-0.34, 0.06, 0.63))
    d_dir = Vector((0.64, -0.70, 0.32)).normalized()
    cam_do.location = d_target + d_dir * 2.25
    cam_do.rotation_euler = d_dir.to_track_quat("Z", "Y").to_euler()

    # --- Top camera: straight-down orthographic plan of the base ---
    cam_t = bpy.data.cameras.new("Cam_Top")
    cam_to = bpy.data.objects.new("Cam_Top", cam_t)
    studio.objects.link(cam_to)
    cam_t.type = "ORTHO"
    cam_t.ortho_scale = 2.24
    cam_t.clip_start = 0.1
    cam_t.clip_end = 50.0
    cam_to.location = (0.0, 0.0, 8.0)
    cam_to.rotation_euler = (0.0, 0.0, 0.0)
    cam_to["res_x"] = 1200
    cam_to["res_y"] = 1200
    cam_to["exposure"] = 0.0

    scene.camera = cam
    return studio, cam


def fit_ortho_camera(cam_obj, direction, collection, aspect=0.8, margin=1.06):
    bpy.context.view_layer.update()
    d = direction.normalized()
    cam_obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    rot = cam_obj.rotation_euler.to_matrix()
    right = rot @ Vector((1, 0, 0))
    up = rot @ Vector((0, 1, 0))
    fwd = rot @ Vector((0, 0, -1))
    minx = miny = float("inf")
    maxx = maxy = float("-inf")
    for obj in collection.all_objects:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            sx, sy = p.dot(right), p.dot(up)
            minx, maxx = min(minx, sx), max(maxx, sx)
            miny, maxy = min(miny, sy), max(maxy, sy)
    cx, cy = (minx + maxx) * 0.5, (miny + maxy) * 0.5
    width, height = maxx - minx, maxy - miny
    Pc = right * cx + up * cy
    cam_obj.location = Pc - fwd * 30.0
    # Blender's AUTO sensor fit maps ortho_scale to the larger image dimension:
    # landscape -> width, portrait -> height.
    if aspect >= 1.0:
        cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    else:
        cam_obj.data.ortho_scale = max(height, width / aspect) * margin
    print(f"ORTHO_FIT width={width:.3f} height={height:.3f} aspect={aspect:.3f} "
          f"ortho_scale={cam_obj.data.ortho_scale:.4f} centre=({cx:.3f},{cy:.3f})")
    cam_obj["fit_width"] = width
    cam_obj["fit_height"] = height
    cam_obj["fit_margin"] = margin
    return (minx, maxx, miny, maxy)


def setup_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 96
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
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
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1500
    scene.render.resolution_percentage = 100


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def build_bottles(props_coll, root):
    bs = BENCH_MATRIX @ trans(0.0, 0.0, BENCH_TOP)
    cr = CRATE_TOP_MATRIX
    bar = trans(BARREL_XY[0], BARREL_XY[1], FLOOR_Z + BARREL_LID_Z + 0.002)
    stool = trans(STOOL_XY[0], STOOL_XY[1], FLOOR_Z + STOOL_TOP_Z)
    specs = [
        (1, "round", "Green", bs @ trans(-0.310, -0.030, 0.0), "Prop_Workbench"),
        (2, "conical", "Cyan", bs @ trans(-0.200, -0.150, 0.0), "Prop_Workbench"),
        (3, "vial", "Amber", bs @ trans(-0.200, -0.030, 0.0), "Prop_Workbench"),
        (4, "square", "Magenta", bs @ trans(-0.090, -0.040, 0.0), "Prop_Workbench"),
        (5, "teardrop", "Violet", cr @ trans(-0.070, 0.020, CRATE_LID_LOCAL_Z), "Prop_Crates"),
        (6, "round", "Amber", cr @ trans(0.020, -0.030, CRATE_LID_LOCAL_Z), "Prop_Crates"),
        (7, "vial", "Green", cr @ trans(0.080, 0.035, CRATE_LID_LOCAL_Z), "Prop_Crates"),
        (8, "square", "Cyan", bar @ trans(-0.042, 0.040, 0.0), "Prop_Barrel"),
        (9, "round", "Magenta", bar @ trans(0.048, -0.030, 0.0), "Prop_Barrel"),
        (10, "teardrop", "Amber", WALL_SHELF_MATRIX @ trans(-0.212, -0.078, 0.0), "Prop_Wall_Shelf_Jars"),
        (11, "vial", "Violet", WALL_SHELF_MATRIX @ trans(0.065, -0.078, 0.0), "Prop_Wall_Shelf_Jars"),
        (12, "conical", "Green", stool, "Prop_Stool"),
    ]
    out = []
    for index, shape, colour, matrix, support in specs:
        out.append(build_bottle(index, shape, colour, matrix, support, props_coll, root))
    return out


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "The Verdant Crucible"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    build_materials()
    coll = bpy.data.collections.new("AlchemistsWorkshop")
    scene.collection.children.link(coll)
    root = bpy.data.objects.new("AlchemistsWorkshop", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.3
    coll.objects.link(root)
    props_coll = bpy.data.collections.new("Props")
    coll.children.link(props_coll)

    build_base(coll, root)
    build_wall("Wall_Left", WALL_L, coll, root, 0)
    build_wall("Wall_Right", WALL_R, coll, root, 1)

    build_hearth(props_coll, root)
    build_cauldron(props_coll, root)
    build_steam(props_coll, root)
    build_workbench(props_coll, root)
    build_alembic(props_coll, root)
    build_candles(props_coll, root)
    build_scales(props_coll, root)
    build_mortar(props_coll, root)
    build_tongs(props_coll, root)
    build_scrolls(props_coll, root)
    build_lantern(props_coll, root)
    build_bookshelf(props_coll, root)
    for index, spec in enumerate(layout_books(), start=1):
        build_book(index, spec, props_coll, root)
    build_wall_shelf(props_coll, root)
    build_firewood(props_coll, root)
    build_herbs(props_coll, root)
    build_cobweb(props_coll, root)
    build_banner(props_coll, root)
    build_tool_rack(props_coll, root)
    build_ladder(props_coll, root)
    build_broom(props_coll, root)
    build_chest(props_coll, root)
    build_crystal_ball(props_coll, root)
    build_skull_candle(props_coll, root)
    build_sacks(props_coll, root)
    build_crates(props_coll, root)
    build_barrel(props_coll, root)
    build_mushrooms(props_coll, root)
    build_crystals(props_coll, root)
    build_stool(props_coll, root)
    build_sigil(props_coll, root)
    build_rug(props_coll, root)
    build_bottles(props_coll, root)

    setup_world(scene)
    setup_studio(scene, coll)
    setup_render(scene)
    bpy.context.view_layer.update()

    # compact build summary
    mesh_objs = [o for o in coll.all_objects if o.type == "MESH"]
    prop_objs = [o for o in props_coll.all_objects if o.type == "MESH"]
    total = sum(tri_count(o) for o in mesh_objs)
    biggest = max(prop_objs, key=tri_count)
    print("DIORAMA meshes", len(mesh_objs), "props", len(prop_objs), "triangles", total,
          "largest_prop", biggest.name, tri_count(biggest))
    print("EMISSIVE", sorted(m.name for m in bpy.data.materials
                              if next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
                              .inputs["Emission Strength"].default_value > 0.0))
    bpy.ops.wm.save_as_mainfile(filepath=SCENE_FILE)
    print("SAVED", SCENE_FILE)


if __name__ == "__main__":
    main()
