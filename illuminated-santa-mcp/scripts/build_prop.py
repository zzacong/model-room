"""Procedural illuminated Santa photo-op prop (local soles at z=0, parented to Prop_Root at world z=Z0)."""
from __future__ import annotations

import math
import random

import bpy
import numpy as np
from mathutils import Euler, Vector

from santa_lib import (
    BulbBuilder, SweepPath, TAU, WireBuilder, Z0, clamp, ellipse_perimeter, ensure_collection,
    grid_faces, lerp, make_ellipsoid, make_empty, make_loft, make_sweep_mesh, make_tinsel_fibres,
    new_mesh, smoothstep,
)


# --------------------------------------------------------------------------- #
# coat profile
# --------------------------------------------------------------------------- #
COAT_Z = [0.72, 0.76, 0.84, 0.93, 1.00, 1.045, 1.10, 1.18, 1.28, 1.355, 1.405, 1.43, 1.44]
COAT_RX = [0.315, 0.310, 0.285, 0.260, 0.245, 0.238, 0.245, 0.253, 0.258, 0.250, 0.220, 0.160, 0.105]
COAT_RY = [0.200, 0.198, 0.185, 0.170, 0.160, 0.155, 0.160, 0.168, 0.173, 0.170, 0.155, 0.125, 0.100]
HEM_Z = [0.61, 0.625, 0.66, 0.70, 0.74, 0.76]
HEM_RX = [0.322, 0.342, 0.356, 0.356, 0.345, 0.328]
HEM_RY = [0.204, 0.217, 0.226, 0.226, 0.219, 0.207]


def coat_r(z: float) -> tuple[float, float]:
    return float(np.interp(z, COAT_Z, COAT_RX)), float(np.interp(z, COAT_Z, COAT_RY))


def hem_r(z: float) -> tuple[float, float]:
    return float(np.interp(z, HEM_Z, HEM_RX)), float(np.interp(z, HEM_Z, HEM_RY))


def pleat(theta: float, z: float) -> float:
    k = 1.0 - smoothstep(0.74, 1.055, z)
    return 1.0 + 0.050 * math.cos(8 * theta + 0.25) * k + 0.011 * math.cos(13 * theta + 1.1) * k


def coat_surface(theta: float, z: float, offset: float = 0.0) -> tuple[Vector, Vector]:
    rx, ry = coat_r(z)
    k = pleat(theta, z)
    p = Vector((rx * k * math.cos(theta), ry * k * math.sin(theta), z))
    n = Vector((math.cos(theta) / rx, math.sin(theta) / ry, 0.28 * (z - 1.0))).normalized()
    return p + n * offset, n


def coat_front_y(z: float, x: float = 0.0, extra: float = 0.0) -> float:
    rx, ry = coat_r(z)
    return -ry * math.sqrt(max(0.04, 1.0 - (x / rx) ** 2)) - extra


# --------------------------------------------------------------------------- #
# shared LED / wire helpers
# --------------------------------------------------------------------------- #
def add_strand(
    points: list[Vector],
    bulbs: BulbBuilder,
    wires: WireBuilder,
    rng: random.Random,
    radius: float,
    wire_radius: float = 0.0016,
    jitter: float = 0.0022,
    make_wire: bool = True,
    bulb_scale: float = 1.0,
) -> None:
    if not points:
        return
    wire_pts = []
    for p in points:
        j = Vector((rng.gauss(0, jitter), rng.gauss(0, jitter), rng.gauss(0, jitter)))
        q = p + j
        bulbs.add(q, radius * bulb_scale, rng)
        wire_pts.append(q)
    if make_wire:
        wires.add_polyline(wire_pts, radius=wire_radius, sides=4)


def loop_on_torus(
    base_center: tuple[float, float, float],
    a: float,
    b: float,
    rt_r: float,
    rt_y: float,
    zc: float,
    s_angle: float,
    spacing: float,
    rng: random.Random,
    s_wobble: float = 0.11,
    wave_freq: int = 5,
    t_range: tuple[float, float] = (0.0, TAU),
    offset: float = 0.007,
    closed: bool = True,
) -> list[Vector]:
    """A wavy strand wrapped around an elliptical torus tube (t = angle around opening, s = around tube)."""
    cx, cy, _ = base_center
    rr = rt_r * math.cos(s_angle)
    aa, bb = a + rr, b + rr
    perim = ellipse_perimeter(aa, bb, 48)
    span = t_range[1] - t_range[0]
    n = max(4, round(perim * (span / TAU) / spacing))
    pts = []
    count = n if closed else n + 1
    phase = rng.uniform(0, TAU)
    for k in range(count):
        t = t_range[0] + span * (k / n if closed else k / n)
        s = s_angle + s_wobble * math.sin(wave_freq * t + phase)
        radial = math.cos(s)
        nrm = Vector((math.cos(t) * radial, math.sin(s), math.sin(t) * radial)).normalized()
        p = Vector((
            cx + (a + rt_r * math.cos(s)) * math.cos(t),
            cy + rt_y * math.sin(s),
            zc + (b + rt_r * math.cos(s)) * math.sin(t),
        ))
        pts.append(p + nrm * offset)
    return pts


# --------------------------------------------------------------------------- #
# main prop build
# --------------------------------------------------------------------------- #
def build_prop(mats: dict[str, bpy.types.Material], scene_coll: bpy.types.Collection) -> dict:
    prop_coll = ensure_collection("Hero_Prop", scene_coll)
    prop_root = make_empty("Prop_Root", prop_coll, (0, 0, Z0))
    c_tinsel = ensure_collection("Prop_Tinsel", prop_coll)
    c_leds = ensure_collection("Prop_LEDs", prop_coll)
    c_fibers = ensure_collection("Prop_Fibers", prop_coll)
    c_wires = ensure_collection("Prop_Wireframe", prop_coll)

    rng = random.Random(4400)
    red_fib_objs: list[bpy.types.Object] = []
    white_fib_objs: list[bpy.types.Object] = []
    gold_fib_objs: list[bpy.types.Object] = []

    red_bulbs = BulbBuilder(jitter_radius=0.00055)
    white_bulbs = BulbBuilder(jitter_radius=0.00055)
    gold_bulbs = BulbBuilder(jitter_radius=0.0006)
    led_wires = WireBuilder()

    def red_obj(o):
        red_fib_objs.append(o)
        return o

    def white_obj(o):
        white_fib_objs.append(o)
        return o

    def gold_obj(o):
        gold_fib_objs.append(o)
        return o

    # ------------------------------------------------------------------ #
    # Coat (combined bodice + flared skirt)
    # ------------------------------------------------------------------ #
    cols = 72
    zs = np.linspace(0.72, 1.44, 37)
    rings = [[coat_surface(TAU * j / cols, float(z))[0] for j in range(cols)] for z in zs]
    red_obj(make_loft("TINSEL_Coat", rings, mats["red"], c_tinsel, parent=prop_root, uv_scale=(6.0, 4.2)))
    for ri, z in enumerate(np.arange(0.742, 1.405, 0.047)):
        pts = []
        rx, ry = coat_r(float(z))
        n = max(22, round(ellipse_perimeter(rx, ry) / 0.040))
        ph = rng.uniform(0, TAU)
        for k in range(n):
            th = TAU * k / n + rng.uniform(-0.018, 0.018)
            zz = float(z) + 0.020 * math.sin(2 * th + ph) + 0.008 * math.sin(5 * th + ph * 1.7) + rng.uniform(-0.006, 0.006)
            p, nrm = coat_surface(th, zz, 0.0095)
            pts.append(p)
        add_strand(pts, red_bulbs, led_wires, rng, 0.0058)

    # ------------------------------------------------------------------ #
    # White hem
    # ------------------------------------------------------------------ #
    rings = []
    for z in np.linspace(0.61, 0.76, 11):
        rx, ry = hem_r(float(z))
        ring = []
        for j in range(cols):
            th = TAU * j / cols
            k = 1.0 + 0.045 * math.cos(8 * th + 0.25) * (1.0 - smoothstep(0.64, 0.76, float(z)))
            ring.append(Vector((rx * k * math.cos(th), ry * k * math.sin(th), float(z))))
        rings.append(ring)
    white_obj(make_loft("TINSEL_HemTrim", rings, mats["white"], c_tinsel, parent=prop_root, cap_start=True, cap_end=True, uv_scale=(6.0, 1.2)))
    for ri, z in enumerate((0.634, 0.661, 0.688, 0.716)):
        pts = []
        rx, ry = hem_r(z)
        n = round(ellipse_perimeter(rx, ry) / 0.037)
        ph = rng.uniform(0, TAU)
        for k in range(n):
            th = TAU * k / n + rng.uniform(-0.015, 0.015)
            zz = z + 0.018 * math.sin(2 * th + ph) + 0.008 * math.sin(5 * th + ph * 1.6) + rng.uniform(-0.006, 0.006)
            rr_x, rr_y = hem_r(float(zz))
            kk = 1.0 + 0.045 * math.cos(8 * th + 0.25) * (1.0 - smoothstep(0.64, 0.76, zz))
            p = Vector((rr_x * kk * math.cos(th), rr_y * kk * math.sin(th), zz))
            nrm = Vector((math.cos(th) / rr_x, math.sin(th) / rr_y, -0.22)).normalized()
            pts.append(p + nrm * 0.009)
        add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Belt band
    # ------------------------------------------------------------------ #
    belt_keys = [(1.036, 0.0), (1.045, 0.017), (1.062, 0.024), (1.084, 0.024), (1.100, 0.017), (1.108, 0.0)]
    rings = []
    for z, add in belt_keys:
        rx, ry = coat_r(z)
        rings.append([Vector(((rx + add) * math.cos(TAU * j / cols), (ry + add) * math.sin(TAU * j / cols), z)) for j in range(cols)])
    white_obj(make_loft("TINSEL_BeltBand", rings, mats["white"], c_tinsel, parent=prop_root, cap_start=False, cap_end=False, uv_scale=(6.0, 0.7)))
    for li, z in enumerate((1.052, 1.071, 1.090)):
        rx, ry = coat_r(z)
        rx += 0.024
        ry += 0.024
        n = round(ellipse_perimeter(rx, ry) / 0.036)
        ph = (li * 1.1) + 0.4
        pts = []
        for k in range(n):
            th = TAU * k / n + 0.035 * math.sin(3 * TAU * k / n + ph)
            zz = z + 0.007 * math.sin(2 * th + ph) + 0.003 * math.sin(5 * th + ph * 1.4)
            pts.append(Vector((rx * math.cos(th), ry * math.sin(th), zz)) + Vector((math.cos(th), math.sin(th), 0)) * 0.006)
        add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Placket + pom buttons
    # ------------------------------------------------------------------ #
    nz = 34
    nx = 11
    verts, uvs = [], []
    for i in range(nz + 1):
        z = lerp(1.075, 1.418, i / nz)
        for j in range(nx):
            x = lerp(-0.046, 0.046, j / (nx - 1))
            bulge = 0.013 * math.sqrt(max(0.0, 1.0 - (x / 0.050) ** 2))
            y = coat_front_y(z, x, extra=0.012 + bulge)
            verts.append(Vector((x, y, z)))
            uvs.append((j / (nx - 1) * 1.0, i / nz * 5.0))
    faces = []
    for i in range(nz):
        for j in range(nx - 1):
            a = i * nx + j
            faces.append((a, a + 1, a + nx + 1, a + nx))
    white_obj(new_mesh("TINSEL_Placket", verts, faces, mats["white"], c_tinsel, parent=prop_root, uvs=uvs, smooth=True))
    for ci, x in enumerate((-0.026, 0.0, 0.026)):
        pts = []
        for k in range(8):
            z = lerp(1.095, 1.402, k / 7)
            xx = x + 0.006 * math.sin(k * 1.7 + ci)
            bulge = 0.013 * math.sqrt(max(0.0, 1.0 - (xx / 0.050) ** 2))
            y = coat_front_y(z, xx, extra=0.012 + bulge + 0.008)
            if abs(xx) < 0.036:
                pts.append(Vector((xx, y, z)))
        if pts:
            add_strand(pts, white_bulbs, led_wires, rng, 0.0058)

    for pi, (pz, px, pr) in enumerate(((1.19, 0.003, 0.046), (1.295, -0.005, 0.041), (1.398, 0.002, 0.043))):
        cy = coat_front_y(pz, px, extra=0.020 + pr * 0.88)
        white_obj(make_ellipsoid(f"TINSEL_PomButton_{pi+1}", (px, cy, pz), (pr, pr * 0.82, pr), mats["white"], c_tinsel, parent=prop_root, segments=24, rings=14))
        # little ring of lights curling over each pom
        pts = []
        for k in range(7):
            th = TAU * k / 7 + pi * 0.6
            pts.append(Vector((px + pr * 0.78 * math.cos(th), cy - pr * 0.64 - 0.004, pz + pr * 0.78 * math.sin(th))))
        add_strand(pts, white_bulbs, led_wires, rng, 0.0052, make_wire=False)

    # ------------------------------------------------------------------ #
    # Legs (straight white tinsel trousers)
    # ------------------------------------------------------------------ #
    leg_centres = []
    for sx in (-1, 1):
        cx = sx * 0.112
        leg_centres.append((cx, 0.008))
        zvals = [0.292, 0.31, 0.37, 0.45, 0.53, 0.60, 0.635]
        rxs = [0.084, 0.087, 0.089, 0.089, 0.092, 0.094, 0.095]
        rys = [0.089, 0.092, 0.094, 0.094, 0.097, 0.099, 0.100]
        lcols = 44
        rings = []
        for zi, (z, rx, ry) in enumerate(zip(zvals, rxs, rys)):
            ring = []
            for j in range(lcols):
                th = TAU * j / lcols
                k = 1.0 + 0.028 * math.cos(6 * th + 0.3 * sx) + 0.012 * math.cos(11 * th + zi)
                ring.append(Vector((cx + rx * k * math.cos(th), 0.008 + ry * k * math.sin(th), z)))
            rings.append(ring)
        white_obj(make_loft(f"TINSEL_Leg_{'L' if sx < 0 else 'R'}", rings, mats["white"], c_tinsel, parent=prop_root, uv_scale=(3.0, 2.4)))
        lvl_zs = [0.313, 0.350, 0.387, 0.424, 0.461, 0.498, 0.535, 0.572, 0.603]
        for li, z in enumerate(lvl_zs):
            rx = float(np.interp(z, zvals, rxs)) + 0.009
            ry = float(np.interp(z, zvals, rys)) + 0.009
            n = max(11, round(ellipse_perimeter(rx, ry) / 0.033))
            pts = []
            ph = rng.uniform(0, TAU)
            for k in range(n):
                th = TAU * k / n + rng.uniform(-0.02, 0.02)
                zz = z + 0.018 * math.sin(2 * th + ph) + 0.007 * math.sin(5 * th + ph * 1.7) + rng.uniform(-0.006, 0.006)
                rr_x = float(np.interp(zz, zvals, rxs)) + 0.009
                rr_y = float(np.interp(zz, zvals, rys)) + 0.009
                pts.append(Vector((cx + rr_x * math.cos(th), 0.008 + rr_y * math.sin(th), zz)))
            add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Gold lattice boots
    # ------------------------------------------------------------------ #
    for si, (sx, (cx, cy_leg)) in enumerate(zip((-1, 1), leg_centres)):
        side = "L" if sx < 0 else "R"
        # sole
        sole_rings = []
        for z, rx, ry in ((0.0, 0.088, 0.172), (0.006, 0.100, 0.190), (0.019, 0.102, 0.192), (0.027, 0.096, 0.184)):
            sole_rings.append([Vector((cx + rx * math.cos(TAU * j / 32), -0.060 + ry * math.sin(TAU * j / 32), z)) for j in range(32)])
        make_loft(f"BOOT_Sole_{side}", sole_rings, mats["sole"], c_tinsel, parent=prop_root, uv_scale=(1, 1))
        # shaft
        shaft_z = [0.115, 0.14, 0.18, 0.225, 0.27, 0.305]
        shaft_rx = [0.098, 0.098, 0.095, 0.093, 0.095, 0.100]
        shaft_ry = [0.102, 0.102, 0.099, 0.097, 0.099, 0.103]
        rings = []
        for z, rx, ry in zip(shaft_z, shaft_rx, shaft_ry):
            rings.append([Vector((cx + rx * math.cos(TAU * j / 28), 0.008 + ry * math.sin(TAU * j / 28), z)) for j in range(28)])
        sh = make_loft(f"BOOT_Shaft_{side}", rings, mats["boot_base"], c_tinsel, parent=prop_root, uv_scale=(2.0, 2.0))
        gold_fib_objs.append(sh)
        # foot
        fy, fz = -0.070, 0.080
        frx, fry, frz = 0.096, 0.176, 0.073
        ft = make_ellipsoid(f"BOOT_Foot_{side}", (cx, fy, fz), (frx, fry, frz), mats["boot_base"], c_tinsel, parent=prop_root, segments=28, rings=16, uv_scale=(2, 2))
        gold_fib_objs.append(ft)

        def shaft_top(theta, z):
            rx = float(np.interp(z, shaft_z, shaft_rx))
            ry = float(np.interp(z, shaft_z, shaft_ry))
            n = Vector((math.cos(theta) / rx, math.sin(theta) / ry, 0.0)).normalized()
            return Vector((cx + rx * math.cos(theta), 0.008 + ry * math.sin(theta), z)) + n * 0.010

        # Shaft: crossed diagonal ribbons.
        for k in range(12):
            th0 = TAU * k / 12 + 0.08
            tw = 0.60 if k % 2 == 0 else -0.60
            ph = rng.uniform(0, TAU)
            nled = 7
            pts = []
            for q in range(nled):
                t = q / (nled - 1)
                z = lerp(0.132, 0.303, t)
                th = th0 + tw * (t - 0.5) + 0.22 * math.sin(TAU * 1.15 * t + ph)
                pts.append(shaft_top(th, z + 0.005 * math.sin(TAU * t * 2 + ph)))
            add_strand(pts, gold_bulbs, led_wires, rng, 0.0062, wire_radius=0.0019)
        # Shaft: horizontal hoops.
        for hi, z in enumerate((0.150, 0.200, 0.250, 0.296)):
            ph = rng.uniform(0, TAU)
            nled = 18
            pts = []
            for q in range(nled):
                th = TAU * q / nled
                zz = z + 0.010 * math.sin(3 * th + ph)
                pts.append(shaft_top(th, zz))
            add_strand(pts, gold_bulbs, led_wires, rng, 0.0060, wire_radius=0.0019)

        # Foot: longitudinal lattice strands running ankle -> toe across the top.
        def foot_top(dx, dy, lift=0.011):
            q = 1.0 - (dx / frx) ** 2 - (dy / fry) ** 2
            return Vector((cx + dx, fy + dy, fz + frz * math.sqrt(max(0.02, q)) + lift))

        for ui, u in enumerate((-0.82, -0.52, -0.20, 0.20, 0.52, 0.82)):
            pts = []
            nled = 9
            for q in range(nled):
                tt = lerp(-0.93, 0.46, q / (nled - 1))
                widthk = 0.82 - 0.36 * ((tt + 0.3) ** 2)
                dx = u * frx * widthk
                pts.append(foot_top(dx, tt * fry))
            add_strand(pts, gold_bulbs, led_wires, rng, 0.0060, wire_radius=0.0019)
        # Foot: crosswise arcs.
        for fi, tf in enumerate((-0.82, -0.64, -0.46, -0.28, -0.10, 0.08, 0.24)):
            pts = []
            nled = 8
            for q in range(nled):
                u = lerp(-0.86, 0.86, q / (nled - 1))
                widthk = 0.8 + 0.03 * math.sin(fi)
                dx = u * frx * widthk
                dy = tf * fry
                qv = 1.0 - (dx / frx) ** 2 - dy * dy / (fry * fry)
                z = fz + frz * math.sqrt(max(0.02, qv)) + 0.012
                pts.append(Vector((cx + dx, fy + dy, z)))
            add_strand(pts, gold_bulbs, led_wires, rng, 0.0060, wire_radius=0.0019)
        # Ankle transition ring between shaft and foot.
        pts = []
        for q in range(14):
            th = TAU * q / 14
            dx = frx * 0.76 * math.cos(th)
            dy = 0.035 + frx * 0.50 * math.sin(th)
            pts.append(foot_top(dx, dy, lift=0.010))
        add_strand(pts, gold_bulbs, led_wires, rng, 0.0058, wire_radius=0.0019)

    # ------------------------------------------------------------------ #
    # Sleeves + cuffs
    # ------------------------------------------------------------------ #
    def arm_path(sx: int) -> SweepPath:
        if sx < 0:
            ctrl = [(-0.212, 0.0, 1.345), (-0.262, -0.004, 1.30), (-0.291, -0.012, 1.215),
                    (-0.310, -0.035, 1.125), (-0.336, -0.070, 1.055), (-0.352, -0.100, 1.005)]
        else:
            ctrl = [(0.212, 0.0, 1.345), (0.262, -0.004, 1.30), (0.298, -0.015, 1.215),
                    (0.325, -0.040, 1.125), (0.350, -0.072, 1.060), (0.368, -0.095, 1.010)]
        return SweepPath(ctrl, [0.102, 0.105, 0.098, 0.090, 0.084, 0.079], ref=(0, 1, 0))

    cuff_paths = []
    for sx in (-1, 1):
        side = "L" if sx < 0 else "R"
        # Rounded tinsel shoulder puffs hide the sleeve start caps and slope down from the collar.
        red_obj(make_ellipsoid(f"TINSEL_Shoulder_{side}", (sx * 0.218, 0.002, 1.358), (0.098, 0.102, 0.091), mats["red"], c_tinsel,
                               parent=prop_root, segments=30, rings=18, uv_scale=(2.0, 2.0)))
        ap = arm_path(sx)
        red_obj(make_sweep_mesh(f"TINSEL_Sleeve_{side}", ap, mats["red"], c_tinsel, parent=prop_root, steps=38, cols=24, uv_scale=(2.4, 2.8)))
        # diagonal wraps
        for h in range(8):
            phi0 = TAU * h / 8 + rng.uniform(-0.14, 0.14)
            turns = 0.86 if h % 2 == 0 else -0.86
            t0, t1 = 0.09 + rng.uniform(-0.02, 0.03), 0.92
            nled = 14
            pts = []
            for q in range(nled):
                tt = lerp(t0, t1, q / (nled - 1))
                phi = phi0 + turns * TAU * (q / (nled - 1))
                pts.append(ap.point(tt, phi, 0.0095))
            add_strand(pts, red_bulbs, led_wires, rng, 0.0058)
        # rings around the puffy shoulder / bicep
        for ri, tt in enumerate((0.14, 0.31, 0.48, 0.65)):
            ph = rng.uniform(0, TAU)
            rad = ap.radius(tt) + 0.009
            nled = round(TAU * rad / 0.036)
            pts = []
            for q in range(nled):
                phi = TAU * q / nled
                w = 0.022 * math.sin(2 * phi + ph) + 0.008 * math.sin(5 * phi + ph * 1.5)
                pts.append(ap.point(tt + w, phi, 0.0095))
            add_strand(pts, red_bulbs, led_wires, rng, 0.0058)

        # White cuff: rounded plush band over the wrist.
        base = ap.center(0.935)
        axis = (ap.center(0.975) - ap.center(0.905)).normalized()
        offsets = [-0.025, 0.012, 0.055, 0.095, 0.125, 0.146]
        c_radii = [0.066, 0.091, 0.102, 0.101, 0.090, 0.061]
        ctrl = [base + axis * o for o in offsets]
        cp = SweepPath(ctrl, c_radii, ref=(0, 1, 0))
        cuff_paths.append((sx, cp))
        white_obj(make_sweep_mesh(f"TINSEL_Cuff_{side}", cp, mats["white"], c_tinsel, parent=prop_root, steps=22, cols=26, uv_scale=(2.4, 1.6)))
        for ri, tt in enumerate((0.27, 0.43, 0.59, 0.75)):
            ph = rng.uniform(0, TAU)
            rad = cp.radius(tt) + 0.008
            nled = max(15, round(TAU * rad / 0.032))
            pts = []
            for q in range(nled):
                phi = TAU * q / nled
                w = 0.040 * math.sin(2 * phi + ph)
                pts.append(cp.point(tt + w, phi, 0.008))
            add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Collar
    # ------------------------------------------------------------------ #
    col_base = (0.0, 0.008, 1.425)
    col_a, col_b, col_rt, col_tz = 0.158, 0.116, 0.056, 0.054
    nt, ns = 80, 20
    rings = []
    for i in range(nt + 1):
        t = TAU * i / nt
        rt = col_rt * (1.0 + 0.10 * math.sin(5 * t + 0.4))
        ring = []
        for j in range(ns):
            s = TAU * j / ns
            ring.append(Vector((
                (col_a + rt * math.cos(s)) * math.cos(t),
                col_base[1] + (col_b + rt * math.cos(s)) * math.sin(t),
                col_base[2] + col_tz * math.sin(s),
            )))
        rings.append(ring)
    white_obj(make_loft("TINSEL_Collar", rings, mats["white"], c_tinsel, parent=prop_root, cap_start=False, cap_end=False, uv_scale=(6.0, 1.2)))
    # Only run the collar strands around the visible front/sides; back lights would float like
    # earrings in the gaps behind Ajay's jaw inside the hood.
    for li, sang in enumerate((-1.02, -0.52, -0.02, 0.48, 0.96)):
        pts = loop_on_torus(col_base, col_a, col_b, col_rt, col_tz, col_base[2], sang, 0.035, rng, s_wobble=0.09, wave_freq=5,
                            t_range=(-math.pi * 0.97, -0.03), offset=0.007, closed=False)
        add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Hood: red shell, white rim, gold inner halo
    # ------------------------------------------------------------------ #
    hood_z = 1.560
    hc = Vector((0.0, 0.060, hood_z + 0.020))
    hrx, hry, hrz = 0.265, 0.225, 0.292
    ycut = -0.005
    gamma0 = math.acos(clamp((ycut - hc.y) / hry, -0.99, 0.99))
    rows, hcols = 20, 64
    # gamma runs from the front cut (towards the camera, small y) to the back of the head (large y).
    # y = hc.y + hry*cos(gamma), so the front cut is at gamma ~ 1.86 and the back pole at gamma ~ 0.
    rings = []
    for i in range(rows + 1):
        g = lerp(gamma0, 0.04, i / rows)
        sg, cg = math.sin(g), math.cos(g)
        rings.append([Vector((hrx * sg * math.cos(TAU * j / hcols), hc.y + hry * cg, hc.z + hrz * sg * math.sin(TAU * j / hcols))) for j in range(hcols)])
    red_obj(make_loft("TINSEL_HoodShell", rings, mats["red"], c_tinsel, parent=prop_root, cap_start=False, cap_end=True, uv_scale=(5.0, 3.2)))
    for ri, g in enumerate(np.linspace(gamma0 + 0.14, 0.36, 9)):
        sg = math.sin(float(g))
        n = max(6, round(TAU * hrx * sg / 0.042))
        ph = rng.uniform(0, TAU)
        pts = []
        for k in range(n):
            phi = TAU * k / n
            gg = float(g) + 0.065 * math.sin(2 * phi + ph) + 0.030 * math.sin(5 * phi + ph * 1.6)
            rg = Vector((math.sin(gg) * math.cos(phi) / hrx, math.cos(gg) / hry, math.sin(gg) * math.sin(phi) / hrz)).normalized()
            p = Vector((hc.x + hrx * math.sin(gg) * math.cos(phi), hc.y + hry * math.cos(gg), hc.z + hrz * math.sin(gg) * math.sin(phi)))
            pts.append(p + rg * 0.010)
        add_strand(pts, red_bulbs, led_wires, rng, 0.0058)

    # White outer hood rim
    rim_center = (0.0, -0.020, hood_z)
    rim_a, rim_b, rim_rt, rim_ry = 0.238, 0.252, 0.040, 0.046
    rings = []
    for i in range(nt + 1):
        t = TAU * i / nt
        rt = rim_rt * (1.0 + 0.055 * math.sin(5 * t + 0.7))
        ring = []
        for j in range(ns):
            s = TAU * j / ns
            ring.append(Vector((
                (rim_a + rt * math.cos(s)) * math.cos(t),
                rim_center[1] + rim_ry * math.sin(s),
                rim_center[2] + (rim_b + rt * math.cos(s)) * math.sin(t),
            )))
        rings.append(ring)
    white_obj(make_loft("TINSEL_HoodRim", rings, mats["white"], c_tinsel, parent=prop_root, cap_start=False, cap_end=False, uv_scale=(6.0, 1.2)))
    for li, sang in enumerate((-1.05, -0.55, -0.05, 0.45, 0.92)):
        pts = loop_on_torus(rim_center, rim_a, rim_b, rim_rt, rim_ry, rim_center[2], sang, 0.034, rng, s_wobble=0.10, wave_freq=5, offset=0.0060)
        add_strand(pts, white_bulbs, led_wires, rng, 0.0058)

    # Gold inner halo lining the face opening
    gold_center = (0.0, -0.078, hood_z + 0.002)
    ga, gb, grt, gry = 0.185, 0.244, 0.050, 0.040
    rings = []
    for i in range(nt + 1):
        t = TAU * i / nt
        rt = grt * (1.0 + 0.04 * math.sin(6 * t + 1.2))
        ring = []
        for j in range(ns):
            s = TAU * j / ns
            ring.append(Vector((
                (ga + rt * math.cos(s)) * math.cos(t),
                gold_center[1] + gry * math.sin(s),
                gold_center[2] + (gb + rt * math.cos(s)) * math.sin(t),
            )))
        rings.append(ring)
    gold_obj(make_loft("TINSEL_GoldLining", rings, mats["gold"], c_tinsel, parent=prop_root, cap_start=False, cap_end=False, uv_scale=(6.0, 1.2)))
    for li, sang in enumerate((-1.12, -0.64, -0.16, 0.32, 0.80, 1.18)):
        pts = loop_on_torus(gold_center, ga, gb, grt, gry, gold_center[2], sang, 0.031, rng, s_wobble=0.08, wave_freq=6, offset=0.0055)
        add_strand(pts, gold_bulbs, led_wires, rng, 0.0060)

    # ------------------------------------------------------------------ #
    # Hat: white brim arch, floppy red crown swept to viewer-left, white pom
    # ------------------------------------------------------------------ #
    zh = hood_z
    ax_brim, bz_brim = 0.246, 0.258
    phi0, phi1 = math.radians(40.0), math.radians(140.0)
    y_brim = -0.078
    br_steps, br_cols = 46, 24
    rings = []
    for i in range(br_steps + 1):
        u = i / br_steps
        phi = lerp(phi0, phi1, u)
        rt = 0.044 + 0.020 * math.sin(math.pi * u)
        base = Vector((ax_brim * math.cos(phi), y_brim, zh + bz_brim * math.sin(phi)))
        n_xz = Vector((bz_brim * math.cos(phi), 0.0, ax_brim * math.sin(phi))).normalized()
        ring = []
        for j in range(br_cols):
            s = TAU * j / br_cols
            ruffle = 1.0 + 0.05 * math.sin(7 * phi + 3 * s)
            ring.append(base + n_xz * (rt * ruffle * math.cos(s)) + Vector((0, rt * 1.04 * math.sin(s), 0)))
        rings.append(ring)
    white_obj(make_loft("TINSEL_HatBrim", rings, mats["white"], c_tinsel, parent=prop_root, cap_start=True, cap_end=True, uv_scale=(2.8, 1.8)))

    def brim_point(u, s_ang, offset=0.007):
        phi = lerp(phi0, phi1, u)
        rt = 0.044 + 0.020 * math.sin(math.pi * u)
        base = Vector((ax_brim * math.cos(phi), y_brim, zh + bz_brim * math.sin(phi)))
        n_xz = Vector((bz_brim * math.cos(phi), 0.0, ax_brim * math.sin(phi))).normalized()
        ruffle = 1.0 + 0.05 * math.sin(7 * phi + 3 * s_ang)
        offdir = (n_xz * math.cos(s_ang) + Vector((0, 1, 0)) * math.sin(s_ang)).normalized()
        return base + n_xz * (rt * ruffle * math.cos(s_ang)) + Vector((0, rt * 1.04 * math.sin(s_ang), 0)) + offdir * offset

    for li, sang in enumerate((-1.16, -0.72, -0.28, 0.16, 0.60, 1.06)):
        nled = 22
        pts = []
        ph = rng.uniform(0, TAU)
        for q in range(nled):
            u = lerp(0.03, 0.97, q / (nled - 1))
            s = sang + 0.16 * math.sin(8 * TAU * u + ph)
            pts.append(brim_point(u, s))
        add_strand(pts, white_bulbs, led_wires, rng, 0.0060)

    # Floppy crown rising clearly above the hood, folding over to viewer-left.
    hat_ctrl = [(0.030, -0.028, 1.822), (-0.005, -0.034, 1.850), (-0.075, -0.036, 1.856), (-0.150, -0.032, 1.840),
                (-0.218, -0.026, 1.812), (-0.264, -0.024, 1.786), (-0.290, -0.026, 1.762)]
    hat_r = [0.104, 0.088, 0.074, 0.062, 0.050, 0.033, 0.016]
    hp = SweepPath(hat_ctrl, hat_r, ref=(0, 1, 0))
    red_obj(make_sweep_mesh("TINSEL_HatCrown", hp, mats["red"], c_tinsel, parent=prop_root, steps=48, cols=28, uv_scale=(3.2, 2.8)))
    # LED loops around the crown
    for li, tt in enumerate((0.08, 0.18, 0.28, 0.38, 0.48, 0.58, 0.69, 0.80, 0.90)):
        rad = hp.radius(tt) + 0.008
        nled = max(5, round(TAU * rad / 0.031))
        ph = rng.uniform(0, TAU)
        pts = []
        for q in range(nled):
            phi = TAU * q / nled
            tt2 = tt + 0.024 * math.sin(2 * phi + ph)
            pts.append(hp.point(tt2, phi, 0.008))
        add_strand(pts, red_bulbs, led_wires, rng, 0.0056)
    # spiralling strands along the flop
    for h in range(5):
        ph0 = TAU * h / 5 + 0.2
        turns = 0.72 if h % 2 == 0 else -0.72
        nled = 15
        pts = []
        for q in range(nled):
            u = q / (nled - 1)
            tt = lerp(0.05, 0.92, u)
            pts.append(hp.point(tt, ph0 + turns * TAU * u, 0.0085))
        add_strand(pts, red_bulbs, led_wires, rng, 0.0056)

    pom_c = Vector((-0.300, -0.030, 1.738))
    white_obj(make_ellipsoid("TINSEL_HatPom", pom_c, (0.039, 0.036, 0.039), mats["white"], c_tinsel, parent=prop_root, segments=24, rings=16))
    for q in range(9):
        th = TAU * q / 9 + 0.3
        pts = []
        for r in range(3):
            ph = rng.uniform(-0.7, 0.7)
            pts.append(pom_c + Vector((0.039 * math.cos(th) * math.cos(ph), 0.036 * math.sin(th) * math.cos(ph), 0.039 * math.sin(ph))))
        add_strand(pts, white_bulbs, led_wires, rng, 0.0050, make_wire=False)

    # ------------------------------------------------------------------ #
    # Fuzzy tinsel fibres (short metallic ribbons radiating from the garments)
    # ------------------------------------------------------------------ #
    red_fib = make_tinsel_fibres("FIBERS_RedTinsel", red_fib_objs, 6200, mats["red_fiber"], c_fibers, parent=prop_root, seed=11,
                                 length=(0.011, 0.030), width=(0.0011, 0.0025), droop=0.16, normal_weight=0.9,
                                 outward_bias=(0, -0.03, -0.03))
    white_fib = make_tinsel_fibres("FIBERS_WhiteTinsel", white_fib_objs, 5600, mats["white_fiber"], c_fibers, parent=prop_root, seed=22,
                                   length=(0.011, 0.028), width=(0.0011, 0.0024), droop=0.15, normal_weight=0.9,
                                   outward_bias=(0, -0.03, -0.03))
    gold_fib = make_tinsel_fibres("FIBERS_GoldTinsel", gold_fib_objs, 1200, mats["gold_fiber"], c_fibers, parent=prop_root, seed=33,
                                  length=(0.009, 0.022), width=(0.0009, 0.0020), droop=0.16, normal_weight=0.92,
                                  outward_bias=(0, -0.03, -0.02))

    # ------------------------------------------------------------------ #
    # Build LED bulbs and light cables
    # ------------------------------------------------------------------ #
    led_red = red_bulbs.build("LED_Red", mats["led_red"], c_leds, parent=prop_root)
    led_white = white_bulbs.build("LED_CoolWhite", mats["led_cool"], c_leds, parent=prop_root)
    led_gold = gold_bulbs.build("LED_WarmGold", mats["led_gold"], c_leds, parent=prop_root)
    for ob in (led_red, led_white, led_gold):
        # The bulbs are meant to read as luminous points and to be lit by dedicated practicals;
        # keeping them camera-only avoids five thousand tiny emitters slowing Cycles to a crawl.
        ob.visible_diffuse = False
        ob.visible_glossy = False
        ob.visible_transmission = False
        ob.visible_volume_scatter = False
        ob.visible_shadow = False
    wire_obj = led_wires.build("WIRE_LightStrings", mats["wire"], c_wires, parent=prop_root)

    # ------------------------------------------------------------------ #
    # Steel armature / wire frame inside the tinsel
    # ------------------------------------------------------------------ #
    fb = WireBuilder()
    # base rails under the boots
    for y in (-0.235, 0.145):
        fb.add_polyline([(-0.25, y, 0.030), (0.25, y, 0.030)], radius=0.007, sides=6)
    for x in (-0.25, 0.25):
        fb.add_polyline([(x, -0.235, 0.030), (x, 0.145, 0.030)], radius=0.007, sides=6)
    fb.add_polyline([(-0.25, 0.01, 0.030), (0.25, 0.01, 0.030)], radius=0.006, sides=6)
    # legs cages
    for sx, (cx, cy) in zip((-1, 1), leg_centres):
        for ox in (-0.067, 0.067):
            for oy in (-0.067, 0.067):
                fb.add_polyline([(cx + ox, cy + oy, 0.035), (cx + ox, cy + oy, 0.67)], radius=0.0055, sides=5)
        for z in (0.055, 0.18, 0.36, 0.54, 0.66):
            fb.add_ellipse((cx, cy, z), 0.074, 0.077, plane="xy", radius=0.0046, n=20, sides=4)
    # coat hoops
    for z in (0.735, 0.88, 1.00, 1.07, 1.20, 1.33, 1.405):
        rx, ry = coat_r(z)
        fb.add_ellipse((0, 0, z), rx * 0.88, ry * 0.88, plane="xy", radius=0.0055, n=36, sides=5)
    for k in range(8):
        th = TAU * k / 8 + 0.15
        pts = []
        for z in np.linspace(0.72, 1.415, 14):
            rx, ry = coat_r(float(z))
            pts.append((rx * 0.88 * math.cos(th), ry * 0.88 * math.sin(th), float(z)))
        fb.add_polyline(pts, radius=0.0048, sides=5)
    # spine and shoulder yoke
    fb.add_polyline([(0, 0.015, 0.035), (0, 0.015, 0.74), (0, 0.020, 1.08), (0, 0.025, 1.40)], radius=0.007, sides=6)
    fb.add_polyline([(-0.225, 0.01, 1.385), (0.225, 0.01, 1.385)], radius=0.007, sides=6)
    # arm supports and elbow hoops
    for sx in (-1, 1):
        ap = arm_path(sx)
        pts = [ap.center(t) for t in np.linspace(0.05, 0.94, 20)]
        fb.add_polyline(pts, radius=0.0055, sides=6)
        for tt in (0.34, 0.66):
            c = ap.center(tt)
            tan, side, other = ap.frame(tt)
            r = ap.radius(tt) * 0.78
            loop = [c + (side * math.cos(TAU * q / 24) + other * math.sin(TAU * q / 24)) * r for q in range(25)]
            fb.add_polyline(loop, radius=0.0046, sides=5)
        # strap rods from the spine hoop to shoulder
        fb.add_polyline([(sx * 0.10, 0.02, 1.40), (sx * 0.225, 0.01, 1.385)], radius=0.006, sides=5)
        # rods holding the hood hoop from shoulders
        fb.add_polyline([(sx * 0.215, 0.045, 1.40), (sx * 0.225, 0.11, 1.55), (sx * 0.21, 0.10, 1.66)], radius=0.006, sides=6)
    # hood support hoop behind Ajay's head
    fb.add_ellipse((0, 0.115, 1.575), 0.222, 0.250, plane="xz", radius=0.006, n=40, sides=6)
    for ztop in (1.575, 1.73, 1.82):
        fb.add_polyline([(-0.223, 0.115, 1.575), (-0.14, 0.08, ztop), (0.0, 0.04, ztop + 0.02)], radius=0.0048, sides=5)
        fb.add_polyline([(0.223, 0.115, 1.575), (0.14, 0.08, ztop), (0.0, 0.04, ztop + 0.02)], radius=0.0048, sides=5)
    # hat spine (keeps the floppy crown aloft)
    hp_pts = [hp.center(t) for t in np.linspace(0.02, 0.98, 18)]
    fb.add_polyline(hp_pts, radius=0.0055, sides=6)
    fb.add_polyline([(0.035, 0.10, 1.575), (0.025, 0.06, 1.74), (0.010, -0.015, 1.812)], radius=0.006, sides=6)
    frame_obj = fb.build("FRAME_Armature", mats["frame"], c_wires, parent=prop_root)

    info = {
        "led_counts": {"red": red_bulbs.count, "cool_white": white_bulbs.count, "gold": gold_bulbs.count},
        "prop_root": prop_root,
        "fiber_objects": [red_fib, white_fib, gold_fib],
        "led_objects": [led_red, led_white, led_gold],
        "wire_objects": [wire_obj, frame_obj],
        "collections": {"hero": prop_coll, "tinsel": c_tinsel, "leds": c_leds, "fibers": c_fibers, "wires": c_wires},
    }
    print("PROP BUILT:", info["led_counts"])
    return info
