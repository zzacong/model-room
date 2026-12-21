"""Procedural builder for The Cutaway Spire - a low-poly wizard tower cutaway.

Run: Blender -b --factory-startup --python scripts/build_tower.py

Builds every mesh, material, live Exact Boolean, light, camera, world and
keyframe from code; saves scene.blend, model.json and assets/build_report.json.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

import bmesh
import bpy
from mathutils import Matrix, Vector

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
import tower_spec as spec  # noqa: E402
import tower_kit as K  # noqa: E402
from tower_kit import MB, T, RZ, RY, RX, SC, frame  # noqa: E402
from tower_spec import PALETTE  # noqa: E402

COS, SIN, RAD, DEG = math.cos, math.sin, math.radians, math.degrees
BUILD_STARTED = time.time()


# =========================================================================== render device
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
    except Exception as exc:  # pragma: no cover - host dependent
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


# =========================================================================== small utilities
class Rng:
    """Deterministic LCG so every rebuild produces identical clutter."""

    def __init__(self, seed: int):
        self.s = (seed * 2654435761 + 12345) & 0xFFFFFFFF

    def next(self) -> float:
        self.s = (1664525 * self.s + 1013904223) & 0xFFFFFFFF
        return self.s / 4294967296.0

    def pick(self, seq):
        return seq[int(self.next() * len(seq)) % len(seq)]

    def range(self, a, b):
        return a + (b - a) * self.next()


def CYL(p, a_deg, r):
    """Point on a horizontal circle: centre p (x, y, z), azimuth a, radius r."""
    a = RAD(a_deg)
    return (p[0] + r * COS(a), p[1] + r * SIN(a), p[2])


def orient_face(cx, cy, z, alpha_deg):
    """Local +y maps to world direction alpha_deg; local +x is its right."""
    return T(cx, cy, z) @ RZ(alpha_deg - 90.0)


def orient_radial(cx, cy, z, phi_deg):
    """Frame on a wall at azimuth phi: local +y faces the tower axis."""
    return T(cx, cy, z) @ RZ(phi_deg + 90.0)


def new_coll(name, parent):
    c = bpy.data.collections.new(name)
    parent.children.link(c)
    return c


def recalc_mesh(obj):
    K.recalc_normals_outward(obj.data)


# =========================================================================== closed solids (Boolean operands)
def build_shell_solid(coll):
    """Closed watertight shell: outer wall + inner wall + top/bottom rims."""
    n = spec.N_SIDES
    ph = RAD(spec.PHASE_DEG)
    levels = spec.SHELL_Z_LEVELS
    nl = len(levels)
    verts = []
    for z in levels:                      # outer rings
        for i in range(n):
            a = ph + 2.0 * math.pi * i / n
            verts.append((spec.R_OUT * COS(a), spec.R_OUT * SIN(a), z))
    for z in levels:                      # inner rings
        for i in range(n):
            a = ph + 2.0 * math.pi * i / n
            verts.append((spec.R_IN * COS(a), spec.R_IN * SIN(a), z))

    def ov(k, i):
        return k * n + (i % n)

    def iv(k, i):
        return nl * n + k * n + (i % n)

    tones = ["Stone_Outer_A", "Stone_Outer_B", "Stone_Outer_C", "Stone_Outer_D"]
    faces, fmats = [], []

    def outer_mat(k, i):
        if k in spec.TRIM_ROWS:
            return "Stone_Base" if k == 0 else "Stone_Trim"
        band = (i + (k // 2 if k % 2 else 0)) // 2
        h = math.sin(band * 12.9898 + k * 78.233) * 43758.5453
        frac = h - math.floor(h)
        return tones[int(frac * 4) % 4]

    def inner_mat(k):
        zmid = 0.5 * (levels[k] + levels[k + 1])
        if zmid < 1.0:
            base = "Wall_Library"
        elif zmid < 2.0:
            base = "Wall_Observatory"
        else:
            base = "Wall_Study"
        return f"{base}_{'A' if k % 2 == 0 else 'B'}"

    for k in range(nl - 1):
        for i in range(n):
            j = (i + 1) % n
            faces.append((ov(k, i), ov(k, j), ov(k + 1, j), ov(k + 1, i)))
            fmats.append(outer_mat(k, i))
            faces.append((iv(k, j), iv(k, i), iv(k + 1, i), iv(k + 1, j)))
            fmats.append(inner_mat(k))
    for i in range(n):
        j = (i + 1) % n
        faces.append((ov(nl - 1, i), ov(nl - 1, j), iv(nl - 1, j), iv(nl - 1, i)))
        fmats.append("Stone_Trim")
        faces.append((ov(0, j), ov(0, i), iv(0, i), iv(0, j)))
        fmats.append("Stone_Base")

    mats = sorted(set(fmats))
    obj = K.mesh_from_pydata("Shell_Tower", verts, faces, fmats, mats, coll)
    recalc = bmesh.new()
    recalc.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(recalc, faces=recalc.faces)
    recalc.to_mesh(obj.data)
    recalc.free()
    obj.data.update()
    return obj


def closed_cylinder_data(name, r, z0, z1, cx=0.0, cy=0.0, n=32, phase=0.0):
    verts, faces = [], []
    for z in (z0, z1):
        for i in range(n):
            a = phase + 2.0 * math.pi * i / n
            verts.append((cx + r * COS(a), cy + r * SIN(a), z))
    bot = list(range(n))
    top = list(range(n, 2 * n))
    faces.append(tuple(reversed(bot)))
    faces.append(tuple(top))
    for i in range(n):
        j = (i + 1) % n
        faces.append((bot[i], bot[j], top[j], top[i]))
    return verts, faces


def make_closed_cylinder(name, r, z0, z1, cx, cy, n, phase, mat, coll):
    verts, faces = closed_cylinder_data(name, r, z0, z1, cx, cy, n, phase)
    obj = K.mesh_from_pydata(name, verts, faces, [mat] * len(faces), [mat], coll)
    K.recalc_normals_outward(obj.data)
    return obj


def make_wedge(name, a0, a1, r, z0, z1, segs, mat, coll):
    """Closed pie-wedge prism: apex on the Z axis, arc from a0 to a1."""
    verts = [(0.0, 0.0, z0), (0.0, 0.0, z1)]
    for k in range(segs + 1):
        a = RAD(a0 + (a1 - a0) * k / segs)
        x, y = r * COS(a), r * SIN(a)
        verts.append((x, y, z0))
        verts.append((x, y, z1))
    bi = [0] + [2 + 2 * k for k in range(segs + 1)]
    ti = [1] + [3 + 2 * k for k in range(segs + 1)]
    faces = [tuple(bi), tuple(reversed(ti))]
    for k in range(segs):
        faces.append((bi[k + 1], bi[k + 2], ti[k + 2], ti[k + 1]))   # outer arc wall
    faces.append((bi[1], bi[0], ti[0], ti[1]))                          # radial face at a0 (arc start -> apex)
    faces.append((bi[0], bi[segs + 1], ti[segs + 1], ti[0]))            # radial face at a1 (apex -> arc end)
    obj = K.mesh_from_pydata(name, verts, faces, [mat] * len(faces), [mat], coll)
    K.recalc_normals_outward(obj.data)
    return obj


def add_bool(obj, name, cutter, operation="DIFFERENCE", solver="EXACT", material_mode="TRANSFER"):
    mod = obj.modifiers.new(name, "BOOLEAN")
    mod.operation = operation
    mod.operand_type = "OBJECT"
    mod.object = cutter
    mod.solver = solver
    mod.material_mode = material_mode
    return mod


# =========================================================================== shared geometry helpers
def book_upright(mb, x_left, y_c, z, t, d, h, cover, pages="Page_Cream", label="Metal_Gold",
                 lean=0.0, label_on=True):
    mb.push(T(x_left, y_c, z) @ RY(lean))
    cx, cz = t * 0.5, h * 0.5
    mb.box((cx, 0, cz), (t, d, h), cover, face_mats={"+z": pages, "-z": cover})
    if label_on:
        yb = d * 0.5 + 0.0018
        x0, x1 = cx - t * 0.24, cx + t * 0.24
        z0, z1 = h * 0.62, h * 0.80
        mb.quad((x1, yb, z0), (x0, yb, z0), (x0, yb, z1), (x1, yb, z1), label)
    mb.pop()


def book_flat(mb, cx, cy, z_bottom, length, depth, thick, cover, pages="Page_Cream"):
    mb.box((cx, cy, z_bottom + thick * 0.5), (length, depth, thick), cover,
           face_mats={"+x": pages, "-x": pages, "+y": pages, "-y": cover, "+z": cover, "-z": cover})


def book_stack(mb, cx, cy, z0, rng, count, colors, size=0.145, yaw0=0.0, max_len=0.17):
    z = z0
    yy = yaw0
    for k in range(count):
        th = rng.range(0.022, 0.036)
        ln = size * rng.range(0.86, 1.0)
        dp = size * rng.range(0.68, 0.80)
        yy += rng.range(-14.0, 14.0)
        mb.push(T(cx, cy, 0) @ RZ(yy))
        book_flat(mb, 0, 0, z, ln, dp, th, rng.pick(colors))
        mb.pop()
        z += th
    return z


def fill_shelf(mb, x0, x1, z_floor, y_spine, clear_h, rng, colors, label_chance=0.55):
    """Fill one shelf board with upright, leaning and stacked books (local frame)."""
    cursor = x0 + 0.004
    end = x1 - 0.004
    last = None
    max_h = clear_h - 0.014
    while cursor < end - 0.02:
        if rng.next() < 0.11 and (end - cursor) > 0.135:
            n = 2 + int(rng.next() * 2.0)
            ln = rng.range(0.095, 0.125)
            yy = y_spine - 0.004 - ln * 0.72 * 0.5
            zz = z_floor
            for _ in range(n):
                th = rng.range(0.018, 0.028)
                if zz - z_floor + th > max_h * 0.74:
                    break
                col = rng.pick(colors)
                book_flat(mb, cursor + 0.006 + ln * 0.5, yy, zz, ln, ln * 0.72, th, col)
                zz += th
            cursor += ln + 0.022
            last = None
            continue
        t = rng.range(0.024, 0.046)
        h = max_h - rng.range(0.0, 0.032)
        d = rng.range(0.092, 0.126)
        gap = 0.014 if rng.next() < 0.10 else 0.0015
        if cursor + t > end:
            break
        col = rng.pick(colors)
        if col == last:
            col = colors[(colors.index(col) + 1 + int(rng.next() * 3)) % len(colors)]
        last = col
        lab = "Metal_Gold" if rng.next() < label_chance else "Wood_Cream"
        book_upright(mb, cursor, y_spine - d * 0.5, z_floor, t, d, h, col, label=lab)
        cursor += t + gap
        if rng.next() < 0.17 and cursor + 0.07 < end:
            angle = rng.range(10.0, 17.0)
            lt = 0.028
            lh = max_h - rng.range(0.012, 0.026)
            ext = lt * COS(RAD(angle)) + lh * SIN(RAD(angle))
            if cursor + ext + 0.018 < end:
                col2 = rng.pick(colors)
                if col2 == last:
                    col2 = colors[(colors.index(col2) + 2) % len(colors)]
                cursor += 0.004
                book_upright(mb, cursor, y_spine - 0.11 * 0.5, z_floor, lt, 0.11, lh, col2,
                             label="Wood_Cream", lean=angle)
                cursor += ext + 0.014
                last = col2


def build_bookcase(mb, W, H, D, rows, rng, decor=None, wood="Wood_Walnut", shelf_wood="Wood_Oak"):
    """Bookshelf in its local frame: x across, +y front, z up from 0."""
    side_t, board_t, back_t, plinth_h, top_t = 0.026, 0.024, 0.018, 0.045, 0.040
    mb.box((-W / 2 + side_t / 2, 0, H / 2), (side_t, D, H), wood)
    mb.box((W / 2 - side_t / 2, 0, H / 2), (side_t, D, H), wood)
    mb.box((0, -D / 2 + back_t / 2, H / 2), (W - 2 * side_t, back_t, H), "Wood_Dark")
    mb.box((0, 0.004, plinth_h / 2), (W, D + 0.012, plinth_h), "Wood_Dark")
    mb.box((0, 0.006, H - top_t / 2), (W + 0.036, D + 0.03, top_t), shelf_wood)
    mb.box((0, 0.006, H - top_t - 0.012), (W + 0.02, D + 0.018, 0.022), wood)
    inner_w = W - 2 * side_t
    comp_h = (H - top_t - plinth_h) / rows
    clear_h = comp_h - board_t
    y_spine = D / 2 - 0.010
    colors = spec.BOOK_MATS
    for r in range(rows):
        z_board = plinth_h + r * comp_h
        if r > 0:
            mb.box((0, 0, z_board - board_t / 2), (inner_w, D - 0.02, board_t), shelf_wood)
        # small brass shelf label holders at the left of each shelf
        mb.box((0, 0.004, z_board - board_t / 2), (inner_w, 0.010, board_t + 0.004), "Wood_Dark")
        fill_shelf(mb, -inner_w / 2, inner_w / 2, z_board, y_spine, clear_h, rng, colors)
    return H


def open_book(mb, cx, cy, z, w=0.17, d=0.12, cover="Book_04_Violet", rune=False, rune_mat="Emit_Grimoire_Rune"):
    """Open book lying flat: two fanned page blocks, optional glowing glyph lines."""
    mb.push(T(cx, cy, z))
    mb.box((0, 0, 0.006), (w + 0.012, d + 0.012, 0.012), cover)
    for side in (-1, 1):
        # page block rising slightly toward the gutter
        x0, x1 = (0.004, w / 2 - 0.002) if side > 0 else (-w / 2 + 0.002, -0.004)
        mb.push(T(0, 0, 0.012) @ RY(side * -4.0))
        if side > 0:
            mb.box(((x0 + x1) / 2, 0, 0.006), (x1 - x0, d - 0.004, 0.012), "Page_Cream")
        else:
            mb.box(((x0 + x1) / 2, 0, 0.006), (x1 - x0, d - 0.004, 0.012), "Page_Cream")
        zt = 0.0128
        if rune:
            for k in range(4):
                yy = -d * 0.32 + k * d * 0.21
                ln = (x1 - x0) * (0.55 if k % 2 else 0.70)
                xc = side * ((abs(x0) + abs(x1)) * 0.5)
                qx0, qx1 = xc - ln * 0.5, xc + ln * 0.5
                mb.quad((qx0, yy - 0.005, zt), (qx1, yy - 0.005, zt), (qx1, yy + 0.005, zt), (qx0, yy + 0.005, zt), rune_mat)
        else:
            for k in range(5):
                yy = -d * 0.33 + k * d * 0.165
                ln = (x1 - x0) * (0.72 if k % 3 else 0.52)
                xc = side * ((abs(x0) + abs(x1)) * 0.5)
                qx0, qx1 = xc - ln * 0.5, xc + ln * 0.5
                mb.quad((qx0, yy - 0.004, zt), (qx1, yy - 0.004, zt), (qx1, yy + 0.004, zt), (qx0, yy + 0.004, zt), "Ink_Dark")
        mb.pop()
    # ribbon bookmark
    mb.box((0.012, d * 0.5 + 0.008, 0.010), (0.012, 0.03, 0.003), "Fabric_Crimson")
    mb.pop()


def candle(mb, x, y, z, h=0.07, r=0.014, flame=True, flame_mat="Emit_Flame_Warm", wax_mat="Emit_Candle_Wax", holder=False):
    if holder:
        mb.cyl((x, y, z), (x, y, z + 0.010), 0.032, 0.024, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
        z += 0.010
    mb.cyl((x, y, z), (x, y, z + h), r, r * 0.9, 7, wax_mat, cap0=wax_mat, cap1=wax_mat)
    if flame:
        zc = z + h + 0.020
        mb.octa((x, y, zc), (0.011, 0.011, 0.026), flame_mat)


def quill(mb, x, y, z, height=0.15, lean_x=12.0, lean_y=-10.0, mat="Fabric_Cream"):
    mb.push(T(x, y, z) @ RY(lean_x) @ RX(lean_y))
    mb.cyl((0, 0, 0), (0, 0, height), 0.0035, 0.002, 4, "Metal_Brass", cap0=None, cap1=None)
    for k in range(3):
        z0 = height * (0.45 + 0.17 * k)
        w = 0.022 - 0.004 * k
        ln = 0.075 - 0.012 * k
        mb.quad((0, -w, z0), (0, w, z0), (0.010, w * 0.7, z0 + ln), (0.010, -w * 0.7, z0 + ln), mat)
    mb.pop()


def scroll_roll(mb, p0, p1, r=0.018, mat="Chart_Paper", tie="Fabric_Crimson"):
    p0, p1 = Vector(p0), Vector(p1)
    mb.cyl(p0, p1, r, r, 8, mat, cap0=mat, cap1=mat)
    d = (p1 - p0)
    a = p0 + d * 0.32
    b = p0 + d * 0.42
    mb.cyl(a, b, r + 0.004, r + 0.004, 8, tie, cap0=None, cap1=None)


def icicle_crystal(mb, x, y, z, h=0.09, r=0.022, mat="Emit_Crystal_Teal", tilt_x=0.0, tilt_y=0.0, n=5):
    mb.push(T(x, y, z) @ RY(tilt_y) @ RX(tilt_x))
    mb.cyl((0, 0, 0), (0, 0, h * 0.72), r, r * 0.92, n, mat, cap0=None, cap1=None)
    mb.cyl((0, 0, h * 0.72), (0, 0, h), r * 0.92, 0.0, n, mat)
    mb.pop()


# =========================================================================== the scene
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "CutawaySpire"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.fps = spec.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = spec.FRAME_START
    scene.frame_end = spec.FRAME_END
    scene.frame_set(spec.FRAME_START)

    root = bpy.data.collections.new(spec.COLL_TOWER)
    scene.collection.children.link(root)
    subs = {key: new_coll(name, root) for key, name in spec.SUB_COLLS.items()}
    cutters = bpy.data.collections.new(spec.COLL_CUTTERS)
    scene.collection.children.link(cutters)
    studio = bpy.data.collections.new(spec.COLL_STUDIO)
    scene.collection.children.link(studio)

    # ----------------------------------------------------------------- cutters first
    wedge = make_wedge(spec.CUT_WEDGE, spec.WEDGE_A0_DEG, spec.WEDGE_A1_DEG, spec.WEDGE_R,
                       spec.WEDGE_Z0, spec.WEDGE_Z1, spec.WEDGE_SEGS, "Section_Cut", cutters)
    hatches = {}
    for fl in spec.FLOORS:
        if not fl["hatch"]:
            continue
        hatches[fl["hatch"]] = make_closed_cylinder(
            fl["hatch"], spec.HATCH_R, fl["z0"] - spec.HATCH_OVER, fl["z1"] + spec.HATCH_OVER,
            spec.STAIR_CX, spec.STAIR_CY, spec.HATCH_SIDES, 0.0, "Section_Cut", cutters)
    for obj in (wedge, *hatches.values()):
        obj.hide_render = True
        obj.display_type = "WIRE"
        obj["role"] = "boolean_cutter"

    # ----------------------------------------------------------------- tower shell + live Boolean
    shell = build_shell_solid(subs["shell"])
    add_bool(shell, "Cut_Wedge_90deg", wedge)
    shell["role"] = "tower_shell"

    # ----------------------------------------------------------------- floor slabs + live Booleans
    slabs = {}
    for fl in spec.FLOORS:
        slab = make_closed_cylinder(fl["name"], spec.SLAB_R, fl["z0"], fl["z1"], 0.0, 0.0,
                                    spec.SLAB_SIDES, RAD(spec.PHASE_DEG), fl["mat"], subs["floors"])
        add_bool(slab, "Cut_Wedge_90deg", wedge)
        if fl["hatch"]:
            add_bool(slab, f"Cut_Hatch_{'F2' if fl['key'] == 'observatory' else 'F3'}", hatches[fl["hatch"]])
        slab["role"] = "floor_slab"
        slab["floor_key"] = fl["key"]
        slabs[fl["key"]] = slab

    cutters.hide_viewport = True
    cutters.hide_render = True

    # ----------------------------------------------------------------- roof
    build_roof(subs["roof"])
    # ----------------------------------------------------------------- staircase
    build_stairs(subs["stairs"])
    # ----------------------------------------------------------------- rock base
    build_base(subs["base"])
    # ----------------------------------------------------------------- interiors
    build_library(subs["library"])
    build_observatory(subs["observatory"])
    orb = build_study(subs["study"])
    # ----------------------------------------------------------------- orb animation + light
    build_orb_animation(orb)
    # ----------------------------------------------------------------- studio, lights, cameras, world
    cam_info = build_studio(studio)
    # ----------------------------------------------------------------- render settings, metadata, save
    configure_render(scene)
    bpy.context.view_layer.update()
    write_metadata_and_save(scene, cam_info)
    print(f"BUILD DONE in {time.time() - BUILD_STARTED:.1f}s")


# =========================================================================== roof
def build_roof(coll):
    segs = spec.ROOF_SEGMENTS
    eave_z, apex_z = spec.ROOF_EAVE_Z, spec.ROOF_APEX_Z
    rc = spec.ROOF_CORE_R
    Hc = apex_z - eave_z
    Lc = math.hypot(rc, Hc)
    nr, nz = Hc / Lc, rc / Lc

    def cone_pt(theta_deg, t, off):
        r = rc * (1.0 - t) + off * nr
        z = eave_z + t * Hc + off * nz
        a = RAD(theta_deg)
        return (r * COS(a), r * SIN(a), z)

    # ----- closed 12-sided core cone (soffit underside + core surface)
    n = segs
    verts = [(rc * COS(RAD(15 + 360.0 * k / n)), rc * SIN(RAD(15 + 360.0 * k / n)), eave_z) for k in range(n)]
    apex_i = len(verts)
    verts.append((0.0, 0.0, apex_z))
    faces = [tuple(reversed(range(n)))]
    for k in range(n):
        faces.append((k, (k + 1) % n, apex_i))
    core = K.mesh_from_pydata("Roof_Core", verts, faces, ["Roof_Soffit"] + ["Roof_Indigo"] * n,
                              ["Roof_Soffit", "Roof_Indigo"], coll)
    K.recalc_normals_outward(core.data)
    # after recalc assign materials by measured face normal (soffit faces down, core slopes outward)
    for poly in core.data.polygons:
        poly.material_index = 0 if poly.normal.z < -0.9 else 1

    # ----- scalloped tile gores: 12 segments x 5 overlapping rows x 2 scallops
    mb = MB()
    seg_center0 = 15.0
    half = spec.ROOF_PANEL_HALF_DEG
    row_edges = spec.ROOF_ROW_EDGES
    row_off = [0.050, 0.042, 0.034, 0.026, 0.018]
    drop, lift = spec.ROOF_SCALLOP_DROP_FRAC, 0.012
    even_rows = ["Roof_Amethyst", "Roof_Violet", "Roof_Amethyst", "Roof_Violet", "Roof_Amethyst"]
    odd_rows = ["Roof_Plum", "Roof_Indigo", "Roof_Plum", "Roof_Indigo", "Roof_Plum"]
    tile_panels = 0
    for k in range(segs):
        c = seg_center0 + k * 360.0 / segs
        mats = even_rows if k % 2 == 0 else odd_rows
        for r in range(spec.ROOF_TILE_ROWS):
            t0, t1 = row_edges[r]
            off = row_off[r]
            mat = mats[r]
            a_l, a_r = c - half, c + half
            a_m = c
            TL = cone_pt(a_l, t1, off)
            TM = cone_pt(a_m, t1, off)
            TR = cone_pt(a_r, t1, off)
            b = []
            for frac, dt in ((0.0, 0.0), (0.25, -drop), (0.5, lift), (0.75, -drop), (1.0, 0.0)):
                b.append(cone_pt(a_l + (a_r - a_l) * frac, t0 + dt * 2.6, off))
            mb.tri(TM, TR, b[4], mat)
            mb.tri(TM, b[4], b[3], mat)
            mb.tri(TM, b[3], b[2], mat)
            mb.tri(TM, b[2], b[1], mat)
            mb.tri(TM, b[1], b[0], mat)
            mb.tri(TM, b[0], TL, mat)
            tile_panels += 1
    tiles = K.make_object("Roof_Tiles", mb, coll)

    # ----- 12 ridge ribs on the segment seams
    mb = MB()
    t_sections = [0.018, 0.30, 0.60, 0.86, 0.972]
    for k in range(segs):
        seam = seg_center0 - 180.0 / segs + k * 360.0 / segs
        w = 1.75
        prev = None
        for idx, t in enumerate(t_sections):
            taper = 1.0 - 0.45 * (t / 0.972)
            ridge_off = 0.050 + 0.050 * taper
            base_off = 0.030
            L = cone_pt(seam - w * taper, t, base_off)
            A = cone_pt(seam, t, ridge_off)
            R = cone_pt(seam + w * taper, t, base_off)
            if prev is not None:
                Lp, Ap, Rp = prev
                mb.quad(Lp, L, A, Ap, "Roof_Ridge")
                mb.quad(Ap, A, R, Rp, "Roof_Ridge")
            prev = (L, A, R)
    ribs = K.make_object("Roof_Ribs", mb, coll)

    # ----- eave fascia ring, gold bead and 12 studs
    mb = MB()
    n_e = 12
    ph = 15.0

    def ring_prism(mb, r_out, r_in, z0, z1, mat_outer, mat_bottom, mat_top, mat_inner):
        for k in range(n_e):
            a0 = RAD(ph + 360.0 * k / n_e)
            a1 = RAD(ph + 360.0 * (k + 1) / n_e)
            o0b, o1b = (r_out * COS(a0), r_out * SIN(a0), z0), (r_out * COS(a1), r_out * SIN(a1), z0)
            o0t, o1t = (r_out * COS(a0), r_out * SIN(a0), z1), (r_out * COS(a1), r_out * SIN(a1), z1)
            i0b, i1b = (r_in * COS(a0), r_in * SIN(a0), z0), (r_in * COS(a1), r_in * SIN(a1), z0)
            i0t, i1t = (r_in * COS(a0), r_in * SIN(a0), z1), (r_in * COS(a1), r_in * SIN(a1), z1)
            mb.quad(o0b, o1b, o1t, o0t, mat_outer)
            mb.quad(i1b, i0b, i0t, i1t, mat_inner)
            mb.quad(o0b, i0b, i1b, o1b, mat_bottom)
            mb.quad(o0t, o1t, i1t, i0t, mat_top)

    z0, z1 = spec.ROOF_EAVE_TRIM_Z
    ring_prism(mb, spec.ROOF_EAVE_R, 0.985, z0, z1, "Roof_Fascia", "Roof_Ridge", "Roof_Ridge", "Roof_Ridge")
    ring_prism(mb, spec.ROOF_EAVE_R + 0.014, 0.99, z0 - 0.022, z0 + 0.002, "Metal_Gold", "Roof_Ridge", "Metal_Gold", "Metal_Gold")
    for k in range(n_e):
        a = RAD(ph + 360.0 * k / n_e)
        mb.octa(((spec.ROOF_EAVE_R + 0.004) * COS(a), (spec.ROOF_EAVE_R + 0.004) * SIN(a), (z0 + z1) * 0.5),
                (0.022, 0.022, 0.036), "Metal_Gold", rot=RZ(DEG(a)))
    K.make_object("Roof_Eave", mb, coll)

    # ----- finial: collar, orb, spire, glowing star tip
    mb = MB()
    mb.cyl((0, 0, 3.955), (0, 0, 4.045), 0.092, 0.070, 10, "Metal_Gold", cap0="Metal_Brass", cap1="Metal_Gold")
    mb.icosphere((0, 0, 4.105), 0.088, "Metal_Gold", subdiv=1)
    mb.cyl((0, 0, 4.160), (0, 0, 4.185), 0.052, 0.040, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.cyl((0, 0, 4.185), (0, 0, 4.425), 0.036, 0.0, 6, "Metal_Gold")
    mb.octa((0, 0, 4.452), (0.046, 0.046, 0.052), "Emit_Star_Tip")
    K.make_object("Roof_Finial", mb, coll)
    print(f"ROOF built: segments={segs} tile_panels={tile_panels} ribs={segs}")


# =========================================================================== staircase
def build_stairs(coll):
    cx, cy = spec.STAIR_CX, spec.STAIR_CY
    # ----- newel post
    mb = MB()
    mb.cyl((cx, cy, 0.10), (cx, cy, 0.135), 0.070, 0.055, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.cyl((cx, cy, 0.135), (cx, cy, spec.STAIR_NEWEL_TOP), 0.036, 0.036, 8, "Wood_Walnut", cap0=None, cap1=None)
    mb.cyl((cx, cy, 2.06), (cx, cy, 2.105), 0.052, 0.052, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.icosphere((cx, cy, spec.STAIR_NEWEL_TOP + 0.015), 0.055, "Metal_Brass", subdiv=1)
    K.make_object("Stair_Newel", mb, coll)

    # ----- 24 wedge treads (each a closed prism)
    mb = MB()
    n_arc = 3
    for i in range(spec.STAIR_TREADS):
        a_c = spec.STAIR_START_DEG + i * spec.STAIR_ANGLE_STEP_DEG
        a_l, a_r = a_c - spec.STAIR_TREAD_HALF_DEG, a_c + spec.STAIR_TREAD_HALF_DEG
        zt = spec.STAIR_Z0 + (i + 1) * spec.STAIR_RISE
        zb = zt - spec.STAIR_TREAD_THICK
        r0, r1 = spec.STAIR_TREAD_R0, spec.STAIR_TREAD_R1
        top_mat = "Wood_Oak" if i % 2 == 0 else "Wood_Cherry"
        ang = [a_l + (a_r - a_l) * k / n_arc for k in range(n_arc + 1)]

        def P(r, a_deg, z):
            return (cx + r * COS(RAD(a_deg)), cy + r * SIN(RAD(a_deg)), z)

        for k in range(n_arc):
            in0t, in1t = P(r0, ang[k], zt), P(r0, ang[k + 1], zt)
            ou0t, ou1t = P(r1, ang[k], zt), P(r1, ang[k + 1], zt)
            in0b, in1b = P(r0, ang[k], zb), P(r0, ang[k + 1], zb)
            ou0b, ou1b = P(r1, ang[k], zb), P(r1, ang[k + 1], zb)
            mb.quad(in0t, ou0t, ou1t, in1t, top_mat)          # top
            mb.quad(in0b, in1b, ou1b, ou0b, "Wood_Walnut")    # bottom
            mb.quad(ou0b, ou1b, ou1t, ou0t, "Wood_Walnut")    # outer riser edge
            mb.quad(in0t, in1t, in1b, in0b, "Wood_Walnut")    # inner edge
        for a_edge, m in ((a_l, "Wood_Walnut"), (a_r, "Wood_Walnut")):
            mb.quad(P(r0, a_edge, zb), P(r0, a_edge, zt), P(r1, a_edge, zt), P(r1, a_edge, zb), m)
    treads = K.make_object("Stair_Treads", mb, coll)
    K.recalc_normals_outward(treads.data)

    # ----- balusters + end posts
    mb = MB()
    for i in range(spec.STAIR_TREADS):
        a_c = spec.STAIR_START_DEG + i * spec.STAIR_ANGLE_STEP_DEG
        zt = spec.STAIR_Z0 + (i + 1) * spec.STAIR_RISE
        px, py = CYL((cx, cy, 0), a_c, spec.STAIR_BALUSTER_R)[:2]
        mb.cyl((px, py, zt), (px, py, zt + spec.STAIR_RAIL_RISE), 0.011, 0.009, 4, "Metal_Brass")
        # tread nose stud under each baluster
        mb.cyl((px, py, zt - 0.004), (px, py, zt + 0.012), 0.020, 0.014, 6, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    # start and end posts of the handrail
    for u, z_base in ((-0.5, spec.STAIR_Z0), (spec.STAIR_TREADS - 0.5, spec.STAIR_Z1)):
        a = spec.STAIR_START_DEG + u * spec.STAIR_ANGLE_STEP_DEG
        px, py = CYL((cx, cy, 0), a, spec.STAIR_BALUSTER_R)[:2]
        z_top = spec.STAIR_Z0 + (u + 1.0) * spec.STAIR_RISE + spec.STAIR_RAIL_RISE + 0.035
        mb.cyl((px, py, z_base), (px, py, z_top), 0.022, 0.018, 6, "Wood_Walnut", cap0=None, cap1=None)
        mb.icosphere((px, py, z_top + 0.018), 0.032, "Metal_Brass", subdiv=1)
    K.make_object("Stair_Balusters", mb, coll)

    # ----- continuous helical handrail (4-sided tube swept along the helix)
    mb = MB()
    cu, hu = COS(RAD(spec.STAIR_ANGLE_STEP_DEG)), RAD(spec.STAIR_ANGLE_STEP_DEG)
    samples = 48
    rings = []
    for s in range(samples + 1):
        u = -0.5 + (spec.STAIR_TREADS / samples) * s          # tread units, -0.5 .. 23.5
        a = RAD(spec.STAIR_START_DEG + u * spec.STAIR_ANGLE_STEP_DEG)
        z = spec.STAIR_Z0 + (u + 1.0) * spec.STAIR_RISE + spec.STAIR_RAIL_RISE
        r = spec.STAIR_BALUSTER_R
        p = Vector((cx + r * COS(a), cy + r * SIN(a), z))
        # derivative with respect to u
        d = Vector((-r * SIN(a) * RAD(spec.STAIR_ANGLE_STEP_DEG), r * COS(a) * RAD(spec.STAIR_ANGLE_STEP_DEG), spec.STAIR_RISE))
        t = d.normalized()
        radial = Vector((COS(a), SIN(a), 0.0))
        up = t.cross(radial).normalized()
        h = spec.STAIR_RAIL_HALF
        rings.append([p + radial * h + up * h, p - radial * h + up * h, p - radial * h - up * h, p + radial * h - up * h])
    for s in range(samples):
        r0, r1 = rings[s], rings[s + 1]
        for k in range(4):
            k2 = (k + 1) % 4
            mb.quad(r0[k], r0[k2], r1[k2], r1[k], "Wood_Cherry")
    mb.quad(*reversed(rings[0]), "Wood_Cherry")
    mb.quad(*rings[-1], "Wood_Cherry")
    rail = K.make_object("Stair_Handrail", mb, coll)
    K.recalc_normals_outward(rail.data)
    print(f"STAIRS built: treads={spec.STAIR_TREADS} rise={spec.STAIR_RISE:.5f} step={spec.STAIR_ANGLE_STEP_DEG}")


# =========================================================================== rock base
def build_base(coll):
    mb = MB()
    n = 16
    pitch = 360.0 / n

    def ring_pts(z, radii, phase=0.0):
        return [(radii[i] * COS(RAD(phase + i * pitch)), radii[i] * SIN(RAD(phase + i * pitch)), z) for i in range(n)]

    r0 = [1.16 + 0.10 * SIN(RAD(3 * i * pitch + 40)) + 0.05 * SIN(RAD(5 * i * pitch + 10)) for i in range(n)]
    r1 = [r0[i] * 1.05 + 0.05 * SIN(RAD(4 * i * pitch + 70)) for i in range(n)]
    r2 = [r0[i] * 0.80 + 0.04 * SIN(RAD(3 * i * pitch + 200)) for i in range(n)]
    r3 = [r0[i] * 0.40 for i in range(n)]
    rings = [
        (0.000, r0, 0.0),
        (-0.150, r1, 3.0),
        (-0.330, r2, 7.0),
        (-0.500, r3, 11.0),
    ]
    pts = [ring_pts(z, r, p) for z, r, p in rings]
    tip = (0.04, -0.03, -0.64)
    top_center = (0.0, 0.0, -0.004)
    # top cap fan
    for i in range(n):
        j = (i + 1) % n
        mb.tri(top_center, pts[0][i], pts[0][j], "Rock_C")
    # strata bands
    band_mats = [
        ["Rock_C", "Rock_B"],
        ["Rock_B", "Rock_A"],
        ["Rock_A", "Rock_D"],
    ]
    for b in range(len(rings) - 1):
        for i in range(n):
            j = (i + 1) % n
            m = band_mats[b][(i + b) % 2]
            mb.quad(pts[b][i], pts[b + 1][i], pts[b + 1][j], pts[b][j], m)
    for i in range(n):
        j = (i + 1) % n
        mb.tri(pts[-1][i], tip, pts[-1][j], "Rock_D")
    # small rock shoulders around the foot
    for ang, rad, z, s in ((238.0, 1.34, -0.10, 0.17), (292.0, 1.30, -0.08, 0.15), (332.0, 1.28, -0.12, 0.16), (150.0, 1.30, -0.11, 0.15)):
        p = CYL((0, 0, z), ang, rad)
        mb.icosphere(p, s, "Rock_B", subdiv=1, scale=(1.25, 1.0, 0.72), rot=RZ(ang))
    # glowing teal crystal clusters on the front of the rock
    for (ang, rad, z, h, r, tx, ty) in (
        (247.0, 1.235, -0.06, 0.20, 0.040, 6.0, 14.0),
        (243.0, 1.19, -0.08, 0.12, 0.028, -8.0, -22.0),
        (297.0, 1.21, -0.07, 0.17, 0.034, -6.0, 18.0),
        (302.0, 1.255, -0.10, 0.10, 0.026, 10.0, -24.0),
        (271.0, 1.10, -0.03, 0.115, 0.026, 4.0, 6.0),
    ):
        p = CYL((0, 0, z), ang, rad)
        icicle_crystal(mb, p[0], p[1], p[2], h=h, r=r, mat="Emit_Crystal_Teal", tilt_x=tx, tilt_y=ty)
    K.make_object("Base_Rock", mb, coll)


# =========================================================================== floor 1: library
def build_library(coll):
    zf = spec.FLOOR_TOP["library"]  # 0.10
    mb = MB()  # rug
    cx, cy = 0.27, 0.02
    for r_out, r_in, mat in ((0.305, 0.272, "Carpet_Gold"), (0.272, 0.11, "Carpet_Red"),
                             (0.11, 0.082, "Carpet_Gold"), (0.082, 0.0, "Fabric_Crimson")):
        mb.disc((cx, cy, zf + 0.0015), r_out, 24, mat, inner=r_in)
    K.make_object("Lib_Rug", mb, coll)

    # ----- three bookcases along the curved wall at 0, 45, 90 degrees
    for idx, (phi, seed, W, rows) in enumerate(((0.0, 101, 0.54, 4), (45.0, 202, 0.54, 4), (90.0, 303, 0.54, 4))):
        r_c = 0.700
        D, H = 0.170, 0.680
        px, py = CYL((0, 0, 0), phi, r_c)[:2]
        rng = Rng(seed)
        mb = MB()
        mb.push(orient_radial(px, py, zf, phi))
        build_bookcase(mb, W, H, D, rows, rng)
        # top-of-case clutter
        if idx == 2:  # centre back: little brass orrery globe + 2 books + candle
            mb.cyl((-0.15, 0.0, H), (-0.15, 0.0, H + 0.028), 0.034, 0.022, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
            mb.icosphere((-0.15, 0.0, H + 0.075), 0.055, "Obs_Globe_Teal", subdiv=1)
            mb.torus((-0.15, 0.0, H + 0.075), 0.060, 0.007, 12, 4, "Metal_Gold", rot=RX(90))
            for k in range(2):
                book_flat(mb, 0.06, 0.0, H + k * 0.026, 0.13, 0.095, 0.024, ("Book_02_Teal", "Book_08_Orange")[k])
            candle(mb, 0.205, 0.0, H, h=0.060, r=0.013, holder=True)
        elif idx == 1:  # right-back: stack + potion + mushroom
            book_stack(mb, -0.10, 0.0, H, rng, 3, spec.BOOK_MATS, size=0.12, yaw0=8.0)
            mb.cyl((0.07, 0.0, H), (0.07, 0.0, H + 0.018), 0.028, 0.030, 8, "Page_Cream", cap0="Page_Cream", cap1="Page_Cream")
            mb.cyl((0.07, 0.0, H + 0.018), (0.07, 0.0, H + 0.070), 0.024, 0.010, 8, "Emit_Potion_Pink", cap0="Emit_Potion_Pink", cap1="Emit_Potion_Pink")
            mb.cyl((0.07, 0.0, H + 0.070), (0.07, 0.0, H + 0.086), 0.009, 0.011, 6, "Wood_Cream", cap0="Wood_Cream", cap1="Wood_Cream")
            icicle_crystal(mb, 0.185, 0.0, H, h=0.095, r=0.026, tilt_y=-10)
            icicle_crystal(mb, 0.150, 0.01, H, h=0.062, r=0.020, tilt_y=-24)
        else:  # right wall case: crystal cluster + candle
            icicle_crystal(mb, -0.13, 0.0, H, h=0.10, r=0.028, mat="Emit_Crystal_Teal", tilt_y=8)
            icicle_crystal(mb, -0.165, 0.0, H, h=0.065, r=0.022, mat="Emit_Crystal_Teal", tilt_y=-18)
            icicle_crystal(mb, -0.10, 0.0, H, h=0.05, r=0.018, mat="Emit_Crystal_Teal", tilt_y=26)
            candle(mb, 0.12, 0.0, H, h=0.065, r=0.015, holder=True)
        mb.pop()
        K.make_object(f"Lib_Bookcase_{idx + 1}", mb, coll)

    # ----- reading table with clutter
    tx, ty, top_h = 0.275, 0.020, 0.270
    zt = zf + top_h
    mb = MB()
    build_table(mb, tx, ty, zf, top_h, 0.44, 0.28, yaw=0.0, wood="Wood_Walnut", top_wood="Wood_Oak", drawer=True)
    # things on the table (world coords, table unrotated)
    open_book(mb, tx - 0.085, ty + 0.010, zt + 0.001, w=0.150, d=0.105, cover="Book_04_Violet")
    book_stack(mb, tx + 0.135, ty - 0.070, zt, Rng(404), 2, spec.BOOK_MATS, size=0.115, yaw0=-12.0)
    candle(mb, tx + 0.135, ty + 0.075, zt, h=0.070, r=0.014, holder=True)
    # ink pot and quill
    mb.cyl((tx - 0.165, ty + 0.085, zt), (tx - 0.165, ty + 0.085, zt + 0.030), 0.018, 0.016, 8, "Book_06_Navy", cap0="Book_06_Navy", cap1="Book_06_Navy")
    mb.cyl((tx - 0.165, ty + 0.085, zt + 0.030), (tx - 0.165, ty + 0.085, zt + 0.042), 0.011, 0.013, 8, "Metal_Gold", cap0="Metal_Gold", cap1="Metal_Gold")
    quill(mb, tx - 0.165, ty + 0.085, zt + 0.030, height=0.16, lean_x=14.0, lean_y=-16.0)
    # loose scroll + spectacles-ish brass ring
    scroll_roll(mb, (tx - 0.02, ty - 0.095, zt + 0.016), (tx + 0.055, ty - 0.10, zt + 0.016), r=0.015)
    K.make_object("Lib_Table", mb, coll)

    # ----- armchair facing the table
    mb = MB()
    ax, ay = 0.585, -0.215
    alpha = DEG(math.atan2(ty - ay, tx - ax))
    mb.push(orient_face(ax, ay, zf, alpha))
    build_armchair(mb, fabric="Fabric_Teal", piping="Fabric_Cream")
    mb.pop()
    K.make_object("Lib_Armchair", mb, coll)

    # ----- floor book stacks and loose clutter
    mb = MB()
    rng = Rng(777)
    z = book_stack(mb, 0.610, 0.300, zf, rng, 5, spec.BOOK_MATS, size=0.15, yaw0=15.0)
    # potion bottle on the stack
    mb.cyl((0.610, 0.300, z), (0.610, 0.300, z + 0.024), 0.030, 0.034, 8, "Emit_Potion_Green", cap0="Emit_Potion_Green", cap1="Emit_Potion_Green")
    mb.cyl((0.610, 0.300, z + 0.024), (0.610, 0.300, z + 0.056), 0.013, 0.011, 6, "Emit_Potion_Green", cap0="Emit_Potion_Green", cap1="Emit_Potion_Green")
    mb.cyl((0.610, 0.300, z + 0.056), (0.610, 0.300, z + 0.072), 0.013, 0.010, 6, "Wood_Cream", cap0="Wood_Cream", cap1="Wood_Cream")
    book_stack(mb, 0.545, 0.435, zf, rng, 3, spec.BOOK_MATS, size=0.14, yaw0=-25.0)
    book_stack(mb, 0.005, 0.430, zf, Rng(778), 2, spec.BOOK_MATS, size=0.13, yaw0=32.0)
    # standing books leaning against nothing near the right wall
    K.make_object("Lib_BookStacks", mb, coll)

    # ----- chandelier above the reading table
    mb = MB()
    hx, hy = 0.20, 0.06
    mb.cyl((hx, hy, 0.995), (hx, hy, 0.870), 0.008, 0.008, 5, "Metal_Iron", cap0=None, cap1=None)
    mb.cyl((hx, hy, 0.985), (hx, hy, 1.000), 0.050, 0.030, 10, "Metal_Iron", cap0="Metal_Iron", cap1=None)
    mb.torus((hx, hy, 0.855), 0.115, 0.013, 16, 5, "Metal_Iron")
    mb.torus((hx, hy, 0.900), 0.062, 0.009, 12, 4, "Metal_Brass")
    for k in range(6):
        a = 60.0 * k + 15.0
        px, py = CYL((hx, hy, 0), a, 0.115)[:2]
        qx, qy = CYL((hx, hy, 0), a, 0.062)[:2]
        mb.cyl((qx, qy, 0.900), (px, py, 0.868), 0.007, 0.007, 4, "Metal_Iron")
        mb.cyl((px, py, 0.865), (px, py, 0.876), 0.027, 0.022, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
        ztop = 0.876 + 0.050
        mb.cyl((px, py, 0.876), (px, py, ztop), 0.012, 0.010, 6, "Emit_Candle_Wax", cap0="Emit_Candle_Wax", cap1="Emit_Candle_Wax")
        mb.octa((px, py, ztop + 0.019), (0.010, 0.010, 0.024), "Emit_Flame_Warm")
    # centre drop finial
    mb.icosphere((hx, hy, 0.822), 0.024, "Metal_Brass", subdiv=1)
    mb.cyl((hx, hy, 0.855), (hx, hy, 0.838), 0.008, 0.008, 5, "Metal_Iron", cap0=None, cap1=None)
    K.make_object("Lib_Chandelier", mb, coll)


def build_table(mb, cx, cy, z0, h, w, d, yaw=0.0, wood="Wood_Walnut", top_wood="Wood_Oak", drawer=True, legs_at=None):
    mb.push(T(cx, cy, z0) @ RZ(yaw))
    top_t, apron_h, leg = 0.028, 0.055, 0.034
    mb.box((0, 0, h - top_t / 2), (w, d, top_t), top_wood, face_mats={"+z": top_wood, "-z": wood})
    mb.box((0, 0, h - top_t - 0.006), (w + 0.022, d + 0.022, 0.014), wood)
    # apron rails
    mb.box((0, d / 2 - 0.02, h - top_t - apron_h / 2), (w - 0.05, 0.018, apron_h), wood)
    mb.box((0, -d / 2 + 0.02, h - top_t - apron_h / 2), (w - 0.05, 0.018, apron_h), wood)
    mb.box((w / 2 - 0.02, 0, h - top_t - apron_h / 2), (0.018, d - 0.05, apron_h), wood)
    mb.box((-w / 2 + 0.02, 0, h - top_t - apron_h / 2), (0.018, d - 0.05, apron_h), wood)
    lx, ly = (legs_at if legs_at else (w / 2 - 0.035, d / 2 - 0.035))
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * lx, sy * ly, (h - top_t) / 2), (leg, leg, h - top_t), wood)
    if drawer:
        # drawer front on the camera-facing (-y) side with a brass knob
        mb.box((0.02, -d / 2 - 0.001, h - top_t - apron_h / 2), (w * 0.42, 0.016, apron_h * 0.78), "Wood_Mahogany")
        mb.icosphere((0.02, -d / 2 - 0.018, h - top_t - apron_h / 2), 0.014, "Metal_Brass", subdiv=1)
    mb.pop()


def build_armchair(mb, fabric="Fabric_Teal", piping="Fabric_Cream"):
    """Local frame: origin on floor, front +y, width along x."""
    leg = 0.045
    # legs
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * 0.092, sy * 0.085, leg / 2), (0.032, 0.032, leg), "Wood_Dark")
    # seat base + cushion
    mb.box((0, 0.01, leg + 0.035), (0.225, 0.21, 0.07), fabric)
    mb.box((0, 0.02, leg + 0.092), (0.19, 0.185, 0.052), fabric, face_mats={"+z": "Fabric_Cream" if False else fabric})
    # back rest, slightly reclined
    mb.push(T(0, -0.088, leg + 0.06) @ RX(-9.0))
    mb.box((0, 0, 0.15), (0.225, 0.062, 0.30), fabric)
    mb.cyl((-0.1125, 0, 0.30), (0.1125, 0, 0.30), 0.031, 0.031, 8, fabric, cap0=fabric, cap1=fabric)
    mb.pop()
    # rolled arms
    for sx in (-1, 1):
        mb.box((sx * 0.125, 0.01, leg + 0.095), (0.052, 0.20, 0.19), fabric)
        mb.cyl((sx * 0.125, -0.10, leg + 0.19), (sx * 0.125, 0.115, leg + 0.19), 0.030, 0.030, 8, fabric, cap0=fabric, cap1=fabric)
    # cream throw pillow leaning on the back
    mb.push(T(0.02, -0.035, leg + 0.125) @ RX(-18.0) @ RZ(8.0))
    mb.box((0, 0, 0.07), (0.13, 0.035, 0.13), piping, rot=None)
    mb.pop()
    # piping strip under the seat cushion
    mb.box((0, 0.118, leg + 0.062), (0.19, 0.012, 0.022), piping)


# =========================================================================== floor 2: observatory
def build_observatory(coll):
    zf = spec.FLOOR_TOP["observatory"]  # 1.10

    # ----- floor medallion (8-point compass star)
    mb = MB()
    cx, cy = 0.14, 0.02
    z = zf + 0.0015
    mb.disc((cx, cy, z), 0.315, 24, "Carpet_Sky", inner=0.275)
    mb.disc((cx, cy, z), 0.275, 24, "Carpet_Navy", inner=0.185)
    pts = []
    for k in range(16):
        a = 22.5 * k + 11.25
        r = 0.185 if k % 2 == 0 else 0.085
        pts.append((cx + r * COS(RAD(a)), cy + r * SIN(RAD(a)), z + 0.0004))
    for k in range(16):
        mb.tri((cx, cy, z + 0.0004), pts[k], pts[(k + 1) % 16], "Carpet_Gold")
    mb.disc((cx, cy, z + 0.0008), 0.052, 16, "Carpet_Sky")
    mb.disc((cx, cy, z + 0.0012), 0.022, 12, "Metal_Gold")
    K.make_object("Obs_FloorMedallion", mb, coll)

    # ----- telescope on tripod
    mb = MB()
    bx, by = 0.14, 0.00
    head_z = zf + 0.445
    feet_z = zf
    for ang in (95.0, 215.0, 335.0):
        top = CYL((bx, by, head_z - 0.01), ang, 0.030)
        foot = CYL((bx, by, feet_z), ang, 0.205)
        mb.cyl(foot, top, 0.026, 0.018, 6, "Wood_Mahogany", cap0="Metal_Brass", cap1=None)
        # brass shoe
        mb.cyl((foot[0], foot[1], feet_z), (foot[0], foot[1], feet_z + 0.022), 0.032, 0.028, 6, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
        # spreader bar to mid height
        mid = Vector(foot).lerp(Vector(top), 0.36)
        mb.icosphere((mid.x, mid.y, mid.z), 0.024, "Metal_Brass", subdiv=1)
    for a0, a1 in ((95.0, 215.0), (215.0, 335.0), (335.0, 95.0)):
        ends = []
        for a in (a0, a1):
            ends.append(Vector(CYL((bx, by, feet_z), a, 0.205)).lerp(Vector(CYL((bx, by, head_z - 0.01), a, 0.030)), 0.36))
        mb.cyl(ends[0], ends[1], 0.0085, 0.0085, 4, "Metal_Brass", cap0=None, cap1=None)
    # hub + yoke
    mb.cyl((bx, by, head_z - 0.02), (bx, by, head_z + 0.055), 0.048, 0.040, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.icosphere((bx, by, head_z - 0.045), 0.036, "Metal_Iron", subdiv=1)
    az = RAD(-65.0)
    hx, hy = COS(az), SIN(az)              # horizontal tube heading
    px, py = -hy, hx                       # horizontal pivot axis (to the right)
    el = RAD(29.0)
    a_vec = Vector((hx * COS(el), hy * COS(el), SIN(el)))      # tube axis
    up_vec = Vector((-hx * SIN(el), -hy * SIN(el), COS(el)))   # perpendicular in the vertical plane
    P = Vector((bx, by, head_z + 0.085))
    for sgn in (-1, 1):
        base = Vector((bx + sgn * px * 0.070, by + sgn * py * 0.070, head_z + 0.045))
        top = Vector((bx + sgn * px * 0.070, by + sgn * py * 0.070, P.z))
        mb.cyl(base, top, 0.016, 0.014, 6, "Metal_Brass", cap0=None, cap1="Metal_Brass")
        mb.cyl(top - Vector((px, py, 0)) * sgn * 0.022, top + Vector((px, py, 0)) * sgn * 0.022, 0.026, 0.026, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    # main barrel
    s_eye0, s_eye1 = -0.175, -0.155
    s_foc0, s_foc1 = -0.16, -0.095
    s_bar0, s_bar1 = -0.10, 0.26
    s_bell1 = 0.365
    mb.cyl(P + a_vec * s_eye0, P + a_vec * s_eye1, 0.023, 0.020, 8, "Metal_Brass", cap0="Metal_Brass", cap1=None)
    mb.cyl(P + a_vec * s_foc0, P + a_vec * s_foc1, 0.024, 0.034, 10, "Metal_Iron", cap0="Metal_Iron", cap1=None)
    mb.cyl(P + a_vec * s_bar0, P + a_vec * s_bar1, 0.048, 0.048, 12, "Obs_Tube_Blue", cap0="Metal_Iron", cap1=None)
    mb.cyl(P + a_vec * s_bar1, P + a_vec * s_bell1, 0.048, 0.070, 12, "Obs_Tube_Blue", cap0=None, cap1=None)
    mb.cyl(P + a_vec * (s_bell1 - 0.004), P + a_vec * (s_bell1 + 0.022), 0.074, 0.074, 12, "Metal_Gold", cap0="Metal_Gold", cap1="Metal_Gold")
    # objective lens (recessed glowing disc)
    mb.cyl(P + a_vec * (s_bell1 + 0.004), P + a_vec * (s_bell1 + 0.012), 0.064, 0.064, 12, "Emit_Lens_Cyan", cap0=None, cap1="Emit_Lens_Cyan")
    # brass bands
    for sb in (-0.085, 0.105, 0.245):
        mb.cyl(P + a_vec * (sb - 0.011), P + a_vec * (sb + 0.011), 0.052, 0.052, 12, "Metal_Gold", cap0=None, cap1=None)
    # finder scope
    f_c = P + a_vec * 0.075 + up_vec * 0.090
    mb.cyl(f_c - a_vec * 0.075, f_c + a_vec * 0.075, 0.016, 0.016, 8, "Metal_Brass", cap0="Metal_Iron", cap1="Metal_Gold")
    for sb in (-0.045, 0.045):
        mb.cyl(f_c + a_vec * sb - up_vec * 0.030, f_c + a_vec * sb, 0.006, 0.006, 4, "Metal_Brass", cap0=None, cap1=None)
    K.make_object("Obs_Telescope", mb, coll)

    # ----- wall star chart (back wall, facing the camera)
    mb = MB()
    chx, chz = 0.02, 1.53
    mb.box((chx, 0.786, chz), (0.60, 0.028, 0.47), "Wood_Walnut")
    mb.box((chx, 0.798, chz), (0.66, 0.012, 0.045), "Wood_Oak"); mb.box((chx, 0.798, chz - 0.2125), (0.66, 0.012, 0.045), "Wood_Oak")
    mb.box((chx - 0.307, 0.798, chz), (0.045, 0.012, 0.47), "Wood_Oak"); mb.box((chx + 0.307, 0.798, chz), (0.045, 0.012, 0.47), "Wood_Oak")
    yp = 0.768
    mb.box((chx, yp, chz), (0.565, 0.008, 0.425), "Chart_Paper")
    yface = yp - 0.0065

    def cp(u, v):
        return (chx + u, chz + v)

    # constellation "The Great Dipper" + bonus stars
    stars = [(-0.185, 0.060), (-0.115, 0.092), (-0.045, 0.070), (0.015, 0.005), (0.080, 0.088), (0.160, 0.100), (0.190, 0.010), (0.105, -0.062), (0.015, 0.005)]
    segs = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 3)]
    for i, j in segs:
        a, b = cp(*stars[i]), cp(*stars[j])
        line_xz(mb, a, b, yface - 0.002, 0.007, "Emit_Chart_Line")
    seen = set()
    for s in stars:
        if s in seen:
            continue
        seen.add(s)
        x, z = cp(*s)
        r = 0.015 if s in (stars[3], stars[5]) else 0.011
        star_dot(mb, x, yface - 0.004, z, r, "Emit_Star_Gold")
    # crescent moon top-left
    mx, mz = cp(-0.165, -0.105)
    disc_xz(mb, mx, mz, yface - 0.001, 0.046, 16, "Emit_Star_Gold")
    disc_xz(mb, mx + 0.020, mz + 0.012, yface - 0.003, 0.040, 16, "Chart_Paper")
    # dotted ecliptic ring (ring made of 18 dashes) + scattered faint stars
    for k in range(16):
        a0 = RAD(k * 22.5 + 4)
        a1 = RAD(k * 22.5 + 15)
        rr = 0.165
        p0 = cp(rr * COS(a0) * 0.62 + 0.03, rr * SIN(a0) * 0.92 - 0.04)
        p1 = cp(rr * COS(a1) * 0.62 + 0.03, rr * SIN(a1) * 0.92 - 0.04)
        line_xz(mb, p0, p1, yface - 0.001, 0.0045, "Emit_Star_Gold")
    for (u, v, r) in ((0.10, -0.14, 0.008), (-0.03, -0.16, 0.007), (0.235, -0.12, 0.008), (0.22, -0.155, 0.006),
                      (-0.235, 0.13, 0.007), (0.05, 0.16, 0.008), (-0.24, -0.03, 0.006), (0.14, 0.165, 0.006)):
        x, z = cp(u, v)
        star_dot(mb, x, yface - 0.002, z, r, "Emit_Star_Gold")
    # brass corner pins
    for sx in (-1, 1):
        for sz in (-1, 1):
            mb.icosphere((chx + sx * 0.268, yp - 0.006, chz + sz * 0.192), 0.011, "Metal_Brass", subdiv=1)
    # ledge under the chart with scrolls
    mb.box((chx, 0.765, 1.268), (0.50, 0.085, 0.024), "Wood_Oak")
    mb.box((chx - 0.20, 0.775, 1.238), (0.03, 0.06, 0.05), "Wood_Walnut"); mb.box((chx + 0.20, 0.775, 1.238), (0.03, 0.06, 0.05), "Wood_Walnut")
    scroll_roll(mb, (chx - 0.19, 0.765, 1.300), (chx - 0.06, 0.760, 1.300), r=0.017)
    scroll_roll(mb, (chx + 0.07, 0.760, 1.298), (chx + 0.19, 0.768, 1.298), r=0.016, tie="Metal_Brass")
    K.make_object("Obs_Chart_Wall", mb, coll)

    # ----- chart table with star map and instruments
    mb = MB()
    tx, ty = 0.50, 0.27
    top_h = 0.265
    zt = zf + top_h
    build_table(mb, tx, ty, zf, top_h, 0.44, 0.30, yaw=-15.0, wood="Wood_Walnut", top_wood="Wood_Oak", drawer=True)
    mb.push(T(tx, ty, zt) @ RZ(-15.0))
    # star chart parchment on the table
    mb.box((-0.02, 0.00, 0.006), (0.34, 0.24, 0.008), "Chart_Paper")
    zc = 0.0105
    # compass rose ring + star on chart
    for k in range(20):
        a0, a1 = RAD(k * 18), RAD(k * 18 + 11)
        p0 = (-0.075 + 0.062 * COS(a0), -0.012 + 0.062 * SIN(a0))
        p1 = (-0.075 + 0.062 * COS(a1), -0.012 + 0.062 * SIN(a1))
        flat_line(mb, p0, p1, zc, 0.006, "Emit_Star_Gold")
    for k in range(8):
        a = RAD(45.0 * k)
        rr = 0.052 if k % 2 == 0 else 0.022
        flat_line(mb, (-0.075, -0.012), (-0.075 + rr * COS(a), -0.012 + rr * SIN(a)), zc, 0.007, "Metal_Brass")
    # little constellation lines
    pts = [(0.05, -0.07), (0.085, -0.02), (0.07, 0.045), (0.12, 0.075), (0.155, 0.02), (0.115, -0.04)]
    for i in range(len(pts) - 1):
        flat_line(mb, pts[i], pts[i + 1], zc, 0.006, "Emit_Chart_Line")
    for (u, v) in pts:
        star_dot(mb, u, v, zc + 0.002, 0.009, "Emit_Star_Gold")
    # instruments and clutter (table-local coords)
    scroll_roll(mb, (0.08, -0.095, 0.020), (0.20, -0.10, 0.020), r=0.015)
    scroll_roll(mb, (0.125, -0.075, 0.020), (0.19, 0.085, 0.020), r=0.013, tie="Metal_Brass")
    # dividers
    mb.cyl((0.015, -0.085, 0.012), (0.07, -0.03, 0.012), 0.005, 0.004, 4, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.cyl((0.015, -0.085, 0.012), (0.045, -0.012, 0.012), 0.005, 0.004, 4, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    # blue-glass candle at the corner
    mb.cyl((0.165, 0.085, 0.0), (0.165, 0.085, 0.014), 0.030, 0.026, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.cyl((0.165, 0.085, 0.014), (0.165, 0.085, 0.070), 0.016, 0.015, 7, "Emit_Flame_Blue", cap0="Emit_Flame_Blue", cap1="Emit_Flame_Blue")
    mb.octa((0.165, 0.085, 0.098), (0.013, 0.013, 0.030), "Emit_Flame_Blue")
    mb.pop()
    K.make_object("Obs_Chart_Table", mb, coll)

    # ----- celestial globe on a stand
    mb = MB()
    gx, gy = 0.36, 0.435
    mb.cyl((gx, gy, zf), (gx, gy, zf + 0.028), 0.075, 0.060, 10, "Wood_Walnut", cap0="Wood_Walnut", cap1="Wood_Walnut")
    mb.cyl((gx, gy, zf + 0.028), (gx, gy, zf + 0.105), 0.036, 0.022, 8, "Wood_Walnut", cap0=None, cap1=None)
    mb.cyl((gx, gy, zf + 0.105), (gx, gy, zf + 0.125), 0.030, 0.030, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    mb.cyl((gx, gy, zf + 0.125), (gx, gy, zf + 0.150), 0.020, 0.020, 6, "Metal_Brass", cap0=None, cap1=None)
    gz = zf + 0.150 + 0.112
    tilt = RZ(20.0) @ RX(23.5)
    mb.icosphere((gx, gy, gz), 0.108, "Obs_Globe_Teal", subdiv=2, rot=tilt)
    mb.torus((gx, gy, gz), 0.112, 0.0085, 16, 5, "Metal_Gold", rot=tilt)
    # meridian brass ring (vertical) + axis pin
    mb.torus((gx, gy, gz), 0.130, 0.009, 16, 5, "Metal_Brass", rot=RX(90) @ RZ(15))
    mb.cyl((gx - 0.015, gy - 0.055, gz + 0.135), (gx + 0.015, gy + 0.055, gz + 0.150), 0.008, 0.008, 5, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    # gold star dots on the globe surface
    for (az, elv, r) in ((20, 25, 0.013), (75, 5, 0.011), (140, 40, 0.012), (200, -15, 0.012), (260, 30, 0.010), (310, -30, 0.011), (100, -40, 0.010)):
        v = tilt @ Vector((COS(RAD(elv)) * COS(RAD(az)), COS(RAD(elv)) * SIN(RAD(az)), SIN(RAD(elv)))) * 0.108
        star_dot_3d(mb, gx + v.x, gy + v.y, gz + v.z, r, "Emit_Star_Gold", normal=v.normalized())
    K.make_object("Obs_Globe", mb, coll)

    # ----- hanging blue star lantern
    mb = MB()
    lx, ly = 0.40, 0.02
    mb.cyl((lx, ly, 2.000), (lx, ly, 1.790), 0.007, 0.007, 5, "Metal_Iron", cap0=None, cap1=None)
    mb.cyl((lx, ly, 1.996), (lx, ly, 2.000), 0.040, 0.028, 8, "Metal_Iron", cap0="Metal_Iron", cap1=None)
    mb.cyl((lx, ly, 1.725), (lx, ly, 1.790), 0.090, 0.026, 8, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    for k in range(8):
        a = RAD(45.0 * k + 22.5)
        mb.cyl((lx + 0.086 * COS(a), ly + 0.086 * SIN(a), 1.735), (lx + 0.016 * COS(a), ly + 0.016 * SIN(a), 1.788), 0.006, 0.006, 4, "Metal_Brass", cap0=None, cap1=None)
    mb.octa((lx, ly, 1.680), (0.064, 0.064, 0.080), "Emit_StarLantern")
    mb.octa((lx, ly, 1.588), (0.026, 0.026, 0.020), "Metal_Brass")
    K.make_object("Obs_StarLantern", mb, coll)

    # ----- small floor clutter
    mb = MB()
    rng = Rng(909)
    book_stack(mb, 0.640, 0.470, zf, rng, 4, spec.BOOK_MATS, size=0.135, yaw0=20.0)
    scroll_roll(mb, (0.66, 0.36, zf + 0.018), (0.60, 0.19, zf + 0.018), r=0.018, tie="Metal_Brass")
    # standing scroll basket
    mb.cyl((0.70, 0.33, zf), (0.70, 0.33, zf + 0.11), 0.050, 0.062, 10, "Wood_Oak", cap0="Wood_Oak", cap1="Wood_Dark")
    for k, (dx, dy, h) in enumerate(((-0.015, 0.01, 0.20), (0.02, -0.012, 0.17), (0.004, 0.022, 0.16))):
        scroll_roll(mb, (0.70 + dx, 0.33 + dy, zf + 0.03), (0.70 + dx * 1.8, 0.33 + dy * 1.8, zf + h), r=0.015)
    K.make_object("Obs_Clutter", mb, coll)


def flat_line(mb, p0, p1, z, w, mat):
    """Thin horizontal quad in the XY plane at height z, facing +Z."""
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    ln = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / ln * w * 0.5, dx / ln * w * 0.5
    mb.quad((x0 - nx, y0 - ny, z), (x1 - nx, y1 - ny, z), (x1 + nx, y1 + ny, z), (x0 + nx, y0 + ny, z), mat)


def line_xz(mb, p0, p1, y, w, mat):
    """Thin vertical line quad in the XZ plane facing -Y (toward the camera)."""
    x0, z0 = p0
    x1, z1 = p1
    dx, dz = x1 - x0, z1 - z0
    ln = math.hypot(dx, dz) or 1.0
    nx, nz = -dz / ln * w * 0.5, dx / ln * w * 0.5
    mb.quad((x0 + nx, y, z0 + nz), (x0 - nx, y, z0 - nz), (x1 - nx, y, z1 - nz), (x1 + nx, y, z1 + nz), mat)


def tri_xz(mb, a, b, c, y, mat):
    """Triangle in the XZ plane at depth y, oriented to face -Y (toward the camera)."""
    cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if cross < 0:
        b, c = c, b
    mb.tri((a[0], y, a[1]), (b[0], y, b[1]), (c[0], y, c[1]), mat)


def disc_xz(mb, cx, cz, y, r, n, mat):
    """Flat disc in the XZ plane facing -Y."""
    pts = [(cx + r * COS(2 * math.pi * k / n), y, cz + r * SIN(2 * math.pi * k / n)) for k in range(n)]
    mb.poly(pts, mat)


def star_dot(mb, x, y, z, r, mat):
    """Small faceted diamond dot on a wall plane (normal -Y)."""
    mb.octa((x, y, z), (r, r * 0.45, r), mat)


def star_dot_3d(mb, x, y, z, r, mat, normal=None):
    rot = None
    if normal is not None:
        rot = Vector((0, 0, 1)).rotation_difference(Vector(normal)).to_matrix().to_4x4()
    mb.octa((x, y, z), (r, r, r * 0.55), mat, rot=rot)


# =========================================================================== floor 3: study + orb
def build_study(coll):
    zf = spec.FLOOR_TOP["study"]  # 2.10

    # ----- 270-degree rune inlay concentric with the tower axis (clipped by the cut wedge planes)
    mb = MB()
    z = zf + 0.0015
    a0, a1, steps = -45.0, 225.0, 54

    def band(r0, r1, mat, zz=z):
        for k in range(steps):
            t0 = RAD(a0 + (a1 - a0) * k / steps)
            t1 = RAD(a0 + (a1 - a0) * (k + 1) / steps)
            p = lambda r, t: (r * COS(t), r * SIN(t), zz)
            if r0 <= 0:
                mb.tri((0, 0, zz), p(r1, t0), p(r1, t1), mat)
            else:
                mb.quad(p(r0, t0), p(r1, t0), p(r1, t1), p(r0, t1), mat)

    band(0.0, 0.150, "Carpet_Navy")
    band(0.150, 0.200, "Emit_Rune_Violet")
    band(0.200, 0.278, "Carpet_Navy")
    band(0.278, 0.332, "Emit_Rune_Cyan")
    band(0.332, 0.398, "Fabric_Indigo")
    band(0.398, 0.426, "Emit_Rune_Violet")
    # rune ticks between the two glow rings
    for k in range(28):
        ang = -45.0 + 7.5 + k * 9.64
        if ang > 224:
            continue
        r0, r1 = 0.212, 0.268
        w = 0.011 if k % 2 == 0 else 0.007
        t = RAD(ang)
        ux, uy = COS(t), SIN(t)
        vx, vy = -uy * w, ux * w
        p = lambda r, s: (r * ux + s * vx, r * uy + s * vy, z + 0.0005)
        mat = "Emit_Rune_Cyan" if k % 2 == 0 else "Emit_Rune_Violet"
        mb.quad(p(r0, -1), p(r1, -1), p(r1, 1), p(r0, 1), mat)
    K.make_object("Study_RuneInlay", mb, coll)

    # ----- dais, magic ring, arms
    ox, oy = spec.ORB_X, spec.ORB_Y
    mb = MB()
    mb.cyl((ox, oy, zf), (ox, oy, zf + 0.036), 0.245, 0.235, 12, "Stone_Trim", cap0=None, cap1="Stone_Outer_C", phase=RAD(15))
    mb.cyl((ox, oy, zf + 0.036), (ox, oy, zf + 0.072), 0.198, 0.188, 12, "Stone_Outer_C", cap0=None, cap1="Roof_Amethyst", phase=RAD(15))
    mb.torus((ox, oy, zf + 0.074), 0.190, 0.010, 24, 5, "Metal_Gold")
    mb.torus((ox, oy, zf + 0.076), 0.135, 0.009, 24, 5, "Emit_Rune_Cyan")
    for k in range(8):
        a = RAD(45.0 * k)
        line_xz_local(mb, (ox + 0.148 * COS(a), oy + 0.148 * SIN(a), zf + 0.0775),
                      (ox + 0.180 * COS(a), oy + 0.180 * SIN(a), zf + 0.0775), 0.008, "Emit_Rune_Violet")
    K.make_object("Study_Dais", mb, coll)

    # magic ring hovering between dais and orb, carried by three brass arms
    mb = MB()
    ring_z = zf + 0.200   # 2.30
    mb.torus((ox, oy, ring_z), 0.175, 0.017, 28, 6, "Metal_Gold")
    for k in range(6):
        a = RAD(60.0 * k + 30.0)
        mb.octa((ox + 0.175 * COS(a), oy + 0.175 * SIN(a), ring_z + 0.022), (0.020, 0.020, 0.030),
                "Emit_Rune_Cyan" if k % 2 == 0 else "Emit_Rune_Violet")
    for k in range(3):
        a = RAD(120.0 * k + 30.0)
        ux, uy = COS(a), SIN(a)
        p0 = (ox + 0.232 * ux, oy + 0.232 * uy, zf + 0.070)
        p1 = (ox + 0.215 * ux, oy + 0.215 * uy, zf + 0.118)
        p2 = (ox + 0.192 * ux, oy + 0.192 * uy, zf + 0.162)
        p3 = (ox + 0.175 * ux, oy + 0.175 * uy, ring_z - 0.012)
        mb.cyl(p0, p1, 0.014, 0.012, 6, "Metal_Brass", cap0="Metal_Brass", cap1=None)
        mb.cyl(p1, p2, 0.012, 0.011, 6, "Metal_Brass", cap0=None, cap1=None)
        mb.cyl(p2, p3, 0.011, 0.010, 6, "Metal_Brass", cap0=None, cap1="Metal_Brass")
        mb.icosphere(p1, 0.017, "Metal_Gold", subdiv=1)
    K.make_object("Study_MagicRing", mb, coll)

    # ----- study desk (back-right) with glowing grimoire
    dx, dy = 0.440, 0.310
    alpha = 215.0   # local +y points toward the dais / camera
    top_h = 0.265
    zt = zf + top_h
    mb = MB()
    build_table(mb, dx, dy, zf, top_h, 0.38, 0.20, yaw=alpha - 90.0, wood="Wood_Walnut", top_wood="Wood_Oak", drawer=True)
    mb.push(orient_face(dx, dy, zt, alpha))
    open_book(mb, -0.015, 0.010, 0.001, w=0.20, d=0.14, cover="Book_04_Violet", rune=True)
    book_stack(mb, 0.135, -0.045, 0.0, Rng(515), 2, spec.BOOK_MATS, size=0.10, yaw0=18.0)
    candle(mb, 0.148, 0.052, 0.0, h=0.066, r=0.014, holder=True)
    mb.cyl((-0.155, 0.055, 0.0), (-0.155, 0.055, 0.028), 0.018, 0.016, 8, "Book_06_Navy", cap0="Book_06_Navy", cap1="Book_06_Navy")
    quill(mb, -0.155, 0.055, 0.028, height=0.15, lean_x=-14.0, lean_y=10.0)
    mb.pop()
    K.make_object("Study_Desk", mb, coll)

    # ----- bookcase on the right wall (books, potions, moon globe)
    phi, r_c, W, H, D, rows = 62.0, 0.70, 0.44, 0.54, 0.15, 3
    px, py = CYL((0, 0, 0), phi, r_c)[:2]
    mb = MB()
    mb.push(orient_radial(px, py, zf, phi))
    rng = Rng(606)
    build_bookcase(mb, W, H, D, rows, rng)
    # top decor: two potions, crystal, candle
    for i, (x, mat) in enumerate(((-0.14, "Emit_Potion_Green"), (-0.085, "Emit_Potion_Pink"))):
        mb.cyl((x, 0.0, H), (x, 0.0, H + 0.020), 0.026, 0.030, 8, "Page_Cream", cap0="Page_Cream", cap1="Page_Cream")
        mb.cyl((x, 0.0, H + 0.020), (x, 0.0, H + 0.068), 0.024, 0.011, 8, mat, cap0=mat, cap1=mat)
        mb.cyl((x, 0.0, H + 0.068), (x, 0.0, H + 0.084), 0.010, 0.012, 6, "Wood_Cream", cap0="Wood_Cream", cap1="Wood_Cream")
    icicle_crystal(mb, 0.01, 0.0, H, h=0.10, r=0.027, mat="Emit_Potion_Amber", tilt_y=-8)
    icicle_crystal(mb, 0.045, 0.0, H, h=0.065, r=0.021, mat="Emit_Potion_Amber", tilt_y=20)
    candle(mb, 0.145, 0.0, H, h=0.055, r=0.013, holder=True)
    mb.pop()
    K.make_object("Study_Bookcase", mb, coll)

    # ----- crescent-moon banner on the back wall
    mb = MB()
    bx, bz = -0.200, 2.600
    mb.cyl((-0.385, 0.768, 2.745), (-0.015, 0.768, 2.745), 0.013, 0.013, 8, "Metal_Brass", cap0="Metal_Gold", cap1="Metal_Gold")
    mb.icosphere((-0.398, 0.768, 2.745), 0.024, "Metal_Gold", subdiv=1)
    mb.icosphere((-0.002, 0.768, 2.745), 0.024, "Metal_Gold", subdiv=1)
    for sx in (-0.33, -0.07):
        mb.cyl((sx, 0.768, 2.745), (sx, 0.790, 2.745), 0.012, 0.012, 5, "Metal_Brass", cap0=None, cap1=None)
    yb = 0.762
    hl, hr = 0.180, 0.180
    tl, tr, br, notch, bl = (bx - hl, 2.735), (bx + hr, 2.735), (bx + hr, 2.365), (bx, 2.415), (bx - hl, 2.365)
    for a, b, c in ((tl, tr, br), (tl, br, notch), (tl, notch, bl)):
        tri_xz(mb, a, b, c, yb, "Fabric_Indigo")
    # gold border strips
    line_xz(mb, (bx - hl, 2.722), (bx + hr, 2.722), yb - 0.002, 0.014, "Metal_Gold")
    line_xz(mb, (bx - hl, 2.722), (bx - hl, 2.372), yb - 0.002, 0.012, "Metal_Gold")
    line_xz(mb, (bx + hr, 2.722), (bx + hr, 2.372), yb - 0.002, 0.012, "Metal_Gold")
    # crescent moon
    disc_xz(mb, bx, bz, yb - 0.004, 0.064, 20, "Emit_Star_Gold")
    disc_xz(mb, bx + 0.027, bz + 0.014, yb - 0.006, 0.055, 20, "Fabric_Indigo")
    for (u, v, r) in ((-0.10, 0.11, 0.016), (0.13, 0.09, 0.013), (-0.115, -0.10, 0.012), (0.13, -0.13, 0.014), (0.02, 0.12, 0.010)):
        star_dot(mb, bx + u, yb - 0.004, bz + v, r, "Emit_Star_Gold")
    K.make_object("Study_Banner", mb, coll)

    # ----- three candles on the floor in front-right of the dais
    mb = MB()
    mb.cyl((0.44, -0.05, zf), (0.44, -0.05, zf + 0.016), 0.062, 0.052, 10, "Metal_Brass", cap0="Metal_Brass", cap1="Metal_Brass")
    for (dx, dy, h, r) in ((-0.024, 0.008, 0.070, 0.016), (0.020, 0.016, 0.105, 0.017), (0.012, -0.024, 0.052, 0.015)):
        candle(mb, 0.44 + dx, -0.05 + dy, zf + 0.016, h=h, r=r)
    K.make_object("Study_Candles", mb, coll)

    # ----- the orb (origin at its centre; object location carries the bob)
    mb = MB()
    iv, ifc = K.icosphere_geo(2)
    R = spec.ORB_RADIUS
    for fi, (ia, ib, ic) in enumerate(ifc):
        pts = []
        for idx in (ia, ib, ic):
            v = iv[idx]
            pts.append((v[0] * R, v[1] * R, v[2] * R * 1.10))
        nz = (iv[ia][2] + iv[ib][2] + iv[ic][2]) / 3.0
        if nz > 0.45:
            mat = "Emit_Orb_Core" if fi % 2 == 0 else "Emit_Orb_Mid"
        elif nz < -0.45:
            mat = "Emit_Orb_Deep" if fi % 2 == 0 else "Emit_Orb_Mid"
        else:
            mat = ("Emit_Orb_Core", "Emit_Orb_Mid", "Emit_Orb_Deep")[fi % 3]
        mb.tri(pts[0], pts[1], pts[2], mat)
    for k in range(8):
        a = RAD(45.0 * k + 22.5)
        zoff = 0.072 if k % 2 == 0 else -0.072
        rad = 0.205 if k % 2 == 0 else 0.185
        c = (rad * COS(a), rad * SIN(a), zoff)
        tilt = 58.0 if k % 2 == 0 else -58.0
        rot = RZ(DEG(a)) @ RY(tilt)
        mat = "Emit_Orb_Cyan" if k % 2 == 0 else "Emit_Orb_Violet"
        mb.octa(c, (0.028, 0.028, 0.062), mat, rot=rot)
    orb = K.make_object(spec.ORB_NAME, mb, coll)
    orb.location = (spec.ORB_X, spec.ORB_Y, spec.ORB_Z0)
    orb.rotation_mode = "XYZ"
    orb["role"] = "animated_orb"
    return orb


def line_xz_local(mb, p0, p1, w, mat):
    """Horizontal thick line on a floor decal (p0/p1 are (x, y, z)); faces +Z."""
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    dx, dy = x1 - x0, y1 - y0
    ln = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / ln * w * 0.5, dx / ln * w * 0.5
    mb.quad((x0 - nx, y0 - ny, z0), (x1 - nx, y1 - ny, z1), (x1 + nx, y1 + ny, z1), (x0 + nx, y0 + ny, z0), mat)


# =========================================================================== orb animation
def build_orb_animation(orb):
    scene = bpy.context.scene
    orb.rotation_mode = "XYZ"
    for f in range(spec.FRAME_START, spec.FRAME_END + 1):
        orb.location = (spec.ORB_X, spec.ORB_Y, spec.orb_z(f))
        orb.rotation_euler = (0.0, 0.0, spec.orb_spin(f))
        orb.keyframe_insert("location", frame=f)
        orb.keyframe_insert("rotation_euler", frame=f)
    action = orb.animation_data.action
    action.name = spec.CLIP_NAME
    for fc in action_fcurves(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()
    orb.location = (spec.ORB_X, spec.ORB_Y, spec.orb_z(spec.FRAME_START))
    orb.rotation_euler = (0.0, 0.0, spec.orb_spin(spec.FRAME_START))
    scene.frame_set(spec.FRAME_START)
    bpy.context.view_layer.update()
    print("ORB keyed frames", spec.FRAME_START, "..", spec.FRAME_END)


def action_fcurves(action):
    out = []
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    out.extend(bag.fcurves)
    except Exception as exc:  # pragma: no cover - older action API fallback
        print("fcurve walk fallback:", exc)
        out = list(action.fcurves)
    if not out:
        out = list(action.fcurves)
    return out


# =========================================================================== studio, world, lights, cameras
def build_studio(studio):
    scene = bpy.context.scene

    # ----- world: near-black night gradient
    world = bpy.data.worlds.new("Night_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapRange")
    mp.inputs["From Min"].default_value = -0.35
    mp.inputs["From Max"].default_value = 0.75
    mp.inputs["To Min"].default_value = 0.0
    mp.inputs["To Max"].default_value = 1.0
    cr = ramp.color_ramp
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.0045, 0.0032, 0.0140, 1.0)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (0.0040, 0.0030, 0.0130, 1.0)
    e = cr.elements.new(0.45)
    e.color = (0.0050, 0.0036, 0.0160, 1.0)
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mp.inputs["Value"])
    nt.links.new(mp.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.55
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # ----- stage disc
    mb = MB()
    mb.cyl((0, 0, -0.72), (0, 0, -0.66), 300.0, 300.0, 64, "Studio_Stage", cap0="Studio_Stage", cap1="Studio_Stage")
    K.make_object("Studio_Stage", mb, studio)

    # ----- soft radial violet halo behind the tower (disc facing the hero camera, camera-only glow)
    halo_mat = bpy.data.materials.new("Studio_Halo_Mat")
    halo_mat.use_nodes = True
    hnt = halo_mat.node_tree
    hnt.nodes.clear()
    hout = hnt.nodes.new("ShaderNodeOutputMaterial")
    hem = hnt.nodes.new("ShaderNodeEmission")
    hramp = hnt.nodes.new("ShaderNodeValToRGB")
    hlen = hnt.nodes.new("ShaderNodeVectorMath")
    hlen.operation = "LENGTH"
    hmap = hnt.nodes.new("ShaderNodeMapRange")
    hmap.inputs["From Min"].default_value = 0.0
    hmap.inputs["From Max"].default_value = 3.2
    hmap.inputs["To Min"].default_value = 0.0
    hmap.inputs["To Max"].default_value = 1.0
    htc = hnt.nodes.new("ShaderNodeTexCoord")
    hcr = hramp.color_ramp
    hcr.interpolation = "EASE"
    hcr.elements[0].position = 0.0
    hcr.elements[0].color = (0.165, 0.092, 0.50, 1.0)
    hcr.elements[1].position = 1.0
    hcr.elements[1].color = (0.0027, 0.0020, 0.0090, 1.0)
    he = hcr.elements.new(0.32)
    he.color = (0.075, 0.042, 0.235, 1.0)
    he2 = hcr.elements.new(0.62)
    he2.color = (0.022, 0.012, 0.062, 1.0)
    he3 = hcr.elements.new(0.86)
    he3.color = (0.0027, 0.0020, 0.0090, 1.0)
    hnt.links.new(htc.outputs["Object"], hlen.inputs[0])
    hnt.links.new(hlen.outputs["Value"], hmap.inputs["Value"])
    hnt.links.new(hmap.outputs["Result"], hramp.inputs["Fac"])
    hnt.links.new(hramp.outputs["Color"], hem.inputs["Color"])
    hem.inputs["Strength"].default_value = 1.0
    hnt.links.new(hem.outputs["Emission"], hout.inputs["Surface"])
    mb = MB()
    R_halo = 30.0
    n_halo = 40
    for k in range(n_halo):
        a0, a1 = 2 * math.pi * k / n_halo, 2 * math.pi * (k + 1) / n_halo
        mb.tri((0, 0, 0), (R_halo * COS(a0), R_halo * SIN(a0), 0), (R_halo * COS(a1), R_halo * SIN(a1), 0), "Studio_Halo")
    halo = K.make_object("Studio_Halo_Backdrop", mb, studio)
    halo.data.materials.clear()
    halo.data.materials.append(halo_mat)
    for poly in halo.data.polygons:
        poly.material_index = 0
    halo.matrix_world = T(-1.15, 7.2, 1.95) @ RX(90.0)
    halo.visible_shadow = False

    # ----- lights
    for cfg in spec.LIGHTS_INTERIOR:
        data = bpy.data.lights.new(cfg["name"], "POINT")
        data.color = K.hex_to_linear(cfg["color"])
        data.energy = cfg["power"]
        data.shadow_soft_size = cfg["radius"]
        obj = bpy.data.objects.new(cfg["name"], data)
        obj.location = cfg["location"]
        studio.objects.link(obj)                 # every light lives in Studio; interior practicals are tagged
        if cfg.get("parent"):
            obj.parent = bpy.data.objects[cfg["parent"]]
        obj["interior_floor"] = cfg["floor"]
        obj["role"] = "interior_light"

    for cfg in spec.LIGHTS_STUDIO:
        data = bpy.data.lights.new(cfg["name"], cfg["type"])
        data.shape = cfg.get("shape", "DISK")
        data.size = cfg.get("size", 2.0)
        data.color = K.hex_to_linear(cfg["color"])
        data.energy = cfg["power"]
        obj = bpy.data.objects.new(cfg["name"], data)
        obj.location = cfg["location"]
        studio.objects.link(obj)
        K.aim_object(obj, cfg["aim"])
        obj["role"] = "studio_light"

    # ----- collect diorama sample points for camera auto-fit
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    all_pts = []
    floor_pts = {k: [] for k in ("library", "observatory", "study")}
    bands = {"library": (0.101, 0.998), "observatory": (1.101, 1.998), "study": (2.101, 2.895)}
    root = bpy.data.collections[spec.COLL_TOWER]
    for obj in root.all_objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        step = 3
        for i in range(0, len(me.vertices), step):
            w = ev.matrix_world @ me.vertices[i].co
            all_pts.append(w.copy())
            if w.x * w.x + w.y * w.y <= 0.85 * 0.85:
                for key, (za, zb) in bands.items():
                    if za <= w.z <= zb:
                        floor_pts[key].append(w.copy())
        ev.to_mesh_clear()
    print("fit points:", len(all_pts), {k: len(v) for k, v in floor_pts.items()})

    # ----- cameras
    cams = {}
    cam_cfgs = [dict(spec.CAM_HERO, pts=all_pts), dict(spec.CAM_WIDE, pts=all_pts)]
    for key, cfg in spec.CAM_FLOORS.items():
        c = dict(cfg)
        c["pts"] = floor_pts[key]
        cams[key] = c
    cams["hero"] = cam_cfgs[0]
    cams["wide"] = cam_cfgs[1]
    cam_info = {}
    for key, cfg in cams.items():
        cam_obj, info = make_camera(cfg, studio)
        cam_info[key] = info
        cam_obj["exposure"] = cfg["exposure"]
        cam_obj["res_x"] = cfg["res"][0]
        cam_obj["res_y"] = cfg["res"][1]
        cam_obj["output"] = spec.CAM_OUTPUTS[cfg["name"]]
    scene.camera = bpy.data.objects[spec.CAM_HERO["name"]]
    for key, info in cam_info.items():
        print("CAM", key, "dist", info["distance"], "loc", info["location"], "ndc_x", info["ndc_x"], "ndc_y", info["ndc_y"])
    return cam_info


def make_camera(cfg, coll):
    scene = bpy.context.scene
    data = bpy.data.cameras.new(cfg["name"])
    data.lens = cfg["lens"]
    data.sensor_width = 36.0
    data.sensor_fit = "AUTO"
    data.clip_start = 0.05
    data.clip_end = 100.0
    cam = bpy.data.objects.new(cfg["name"], data)
    coll.objects.link(cam)
    rx, ry = cfg["res"]
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.resolution_percentage = 100
    az, el = RAD(cfg["az"]), RAD(cfg["elev"])
    target = Vector(cfg["target"])
    dir_v = Vector((COS(el) * COS(az), COS(el) * SIN(az), SIN(el)))
    pts = cfg["pts"]

    import bpy_extras.object_utils as ou

    def place(dist):
        cam.location = target + dir_v * dist
        K.aim_object(cam, target)
        bpy.context.view_layer.update()

    def extent(dist):
        place(dist)
        m = 0.0
        for p in pts:
            co = ou.world_to_camera_view(scene, cam, p)
            m = max(m, abs(co.x - 0.5) * 2.0, abs(co.y - 0.5) * 2.0)
        return m

    lo, hi = 0.8, 60.0
    for _ in range(26):
        mid = 0.5 * (lo + hi)
        if extent(mid) > cfg["fill"]:
            lo = mid
        else:
            hi = mid
    dist = 0.5 * (lo + hi)
    place(dist)
    # measure margins
    xs, ys = [], []
    for p in pts:
        co = ou.world_to_camera_view(scene, cam, p)
        xs.append(co.x)
        ys.append(co.y)
    info = {
        "name": cfg["name"], "lens": cfg["lens"], "res": [rx, ry], "distance": round(dist, 4),
        "location": [round(v, 4) for v in cam.location],
        "direction_to_camera": [round(v, 5) for v in dir_v],
        "az_deg": cfg["az"], "elev_deg": cfg["elev"], "target": list(target),
        "ndc_x": [round(min(xs), 4), round(max(xs), 4)], "ndc_y": [round(min(ys), 4), round(max(ys), 4)],
        "exposure": cfg["exposure"],
    }
    return cam, info


# =========================================================================== render settings + save
def configure_render(scene):
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    use_cycles_gpu()
    cy.samples = 128
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    cy.max_bounces = 9
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 4
    cy.transmission_bounces = 2
    cy.transparent_max_bounces = 4
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.sample_clamp_indirect = 8.0
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = spec.CAM_HERO["exposure"]
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1500
    scene.render.resolution_percentage = 100


def write_metadata_and_save(scene, cam_info=None):
    # ----- model.json
    description = ("A low-poly wizard tower sliced open by a live 90-degree Boolean cutaway. Three lit floors spiral "
                   "past a book-walled library, a brass telescope under glowing star charts, and a crystal orb that "
                   "bobs on a seamless 48-frame loop beneath a 12-segment tiled cone roof.")
    viewer = dict(spec.VIEWER)
    viewer["heroDirection"] = list(viewer["heroDirection"])
    manifest = {
        "title": spec.TITLE,
        "description": description,
        "tags": ["Low-poly diorama", "Wizard tower", "Cutaway", "Animated", "Emissive"],
        "shape": spec.SHAPE,
        "accent": spec.ACCENT,
        "viewer": viewer,
    }
    with open(os.path.join(spec.ROOT, "model.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    print("description chars:", len(description))

    # ----- build report (measured on the evaluated depsgraph right now)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    root = bpy.data.collections[spec.COLL_TOWER]
    groups = {k: {"tris": 0, "objects": 0} for k in spec.GROUP_KEYS}
    sub_by_name = {v: k for k, v in spec.SUB_COLLS.items()}
    obj_rows = []
    for obj in sorted(root.all_objects, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        tris = len(me.loop_triangles)
        ev.to_mesh_clear()
        grp = None
        for c in obj.users_collection:
            if c.name in sub_by_name:
                grp = sub_by_name[c.name]
        groups.setdefault(grp, {"tris": 0, "objects": 0})
        groups[grp]["tris"] += tris
        groups[grp]["objects"] += 1
        obj_rows.append({"name": obj.name, "group": grp, "tris": tris, "modifiers": [m.name for m in obj.modifiers]})
    total = sum(g["tris"] for g in groups.values())

    shell_report = {}
    for obj in [bpy.data.objects["Shell_Tower"], *[bpy.data.objects[f["name"]] for f in spec.FLOORS]]:
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        hist = K.edge_face_histogram(me)
        base_hist = K.edge_face_histogram(obj.data)
        shell_report[obj.name] = {
            "base_v": len(obj.data.vertices), "base_f": len(obj.data.polygons), "base_edge_face": base_hist,
            "eval_v": len(me.vertices), "eval_f": len(me.polygons), "eval_edge_face": hist,
            "modifiers": [m.name for m in obj.modifiers],
            "materials": [m.name for m in me.materials],
        }
        ev.to_mesh_clear()

    # studio tris
    studio_tris = 0
    for obj in bpy.data.collections[spec.COLL_STUDIO].all_objects:
        if obj.type == "MESH":
            ev = obj.evaluated_get(dg)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            studio_tris += len(me.loop_triangles)
            ev.to_mesh_clear()

    light_rows = []
    for obj in bpy.data.objects:
        if obj.type == "LIGHT":
            light_rows.append({
                "name": obj.name, "type": obj.data.type, "energy_w": obj.data.energy,
                "location": [round(v, 4) for v in obj.matrix_world.translation],
                "role": obj.get("role", ""), "floor": obj.get("interior_floor", ""),
            })

    os.makedirs(spec.ASSETS_DIR, exist_ok=True)
    os.makedirs(spec.RENDERS_DIR, exist_ok=True)
    build_report = {
        "groups": groups, "total_tris": total, "studio_tris": studio_tris,
        "objects": obj_rows, "shell_and_slabs": shell_report, "lights": light_rows,
        "description_chars": len(description), "cameras": cam_info or {},
    }
    with open(os.path.join(spec.ASSETS_DIR, "build_report.json"), "w") as fh:
        json.dump(build_report, fh, indent=2)
        fh.write("\n")
    print("BUILD tris total:", total, {k: v["tris"] for k, v in groups.items()})
    print("BUILD lights:", len(light_rows))

    scene.frame_set(spec.FRAME_START)
    bpy.ops.wm.save_as_mainfile(filepath=spec.SCENE_PATH)
    print("SAVED", spec.SCENE_PATH)


if __name__ == "__main__":
    build()
