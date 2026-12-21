"""Procedural builder for The Sunken Hoard — a low-poly underwater diorama.

Run: Blender -b --factory-startup --python scripts/build_sunken_shipwreck.py
Builds every mesh, material, world, light, camera and keyframe from code,
saves scene.blend next to model.json and writes assets/build_report.json.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
import time

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import scene_spec as spec  # noqa: E402

TWO_PI = spec.TWO_PI
D2R = math.pi / 180.0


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
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


# =========================================================================== materials
_MATS: dict[str, bpy.types.Material] = {}


def get_mat(name: str):
    if name in _MATS:
        return _MATS[name]
    if name not in spec.PALETTE:
        raise KeyError(f"palette entry missing: {name}")
    hexcol, metallic, roughness, emis = spec.PALETTE[name]
    rgba = spec.hex_to_linear_rgba(hexcol)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    alpha = spec.ALPHA_MATERIALS.get(name, 1.0)
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    if emis:
        ecol, estr = emis
        bsdf.inputs["Emission Color"].default_value = spec.hex_to_linear_rgba(ecol)
        bsdf.inputs["Emission Strength"].default_value = estr
    mat.diffuse_color = rgba
    mat.metallic = metallic
    mat.roughness = roughness
    mat.use_backface_culling = False
    _MATS[name] = mat
    return mat


# =========================================================================== mesh builder
class MB:
    """Accumulates flat-shaded faces with per-face materials; optional transform stack."""

    def __init__(self):
        self.verts: list[tuple[float, float, float]] = []
        self.faces: list[tuple[int, ...]] = []
        self.fmat: list[int] = []
        self.mats: list[str] = []
        self.xf: Matrix | None = None
        self._stack: list[Matrix | None] = []

    # ----- transform stack
    def push(self, m: Matrix):
        self._stack.append(self.xf)
        self.xf = m if self.xf is None else self.xf @ m

    def pop(self):
        self.xf = self._stack.pop()

    def _p(self, p):
        v = Vector(p)
        if self.xf is not None:
            v = self.xf @ v
        return (v.x, v.y, v.z)

    def _mat_index(self, name: str) -> int:
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    # ----- primitives
    def add_verts(self, pts) -> int:
        base = len(self.verts)
        for p in pts:
            self.verts.append(self._p(p))
        return base

    def tri(self, a, b, c, mat):
        i = self.add_verts((a, b, c))
        self.faces.append((i, i + 1, i + 2))
        self.fmat.append(self._mat_index(mat))

    def quad(self, a, b, c, d, mat):
        i = self.add_verts((a, b, c, d))
        self.faces.append((i, i + 1, i + 2, i + 3))
        self.fmat.append(self._mat_index(mat))

    def poly(self, pts, mat):
        i = self.add_verts(pts)
        self.faces.append(tuple(range(i, i + len(pts))))
        self.fmat.append(self._mat_index(mat))

    def box(self, center, size, mat, rot: Matrix | None = None):
        cx, cy, cz = center
        sx, sy, sz = size
        raw = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
               (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
        pts = []
        for x, y, z in raw:
            v = Vector((x * sx / 2, y * sy / 2, z * sz / 2))
            if rot is not None:
                v = rot @ v
            pts.append(v + Vector((cx, cy, cz)))
        for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.poly([pts[i] for i in f], mat)

    def beam(self, p0, p1, width, height, mat, up_hint=(0, 0, 1), mat_end=None):
        p0 = Vector(p0)
        p1 = Vector(p1)
        d = p1 - p0
        if d.length < 1e-9:
            return
        d.normalize()
        uh = Vector(up_hint)
        s = d.cross(uh)
        if s.length < 1e-5:
            s = d.cross(Vector((1, 0, 0)))
        s.normalize()
        u = s.cross(d)
        u.normalize()
        hw, hh = width / 2.0, height / 2.0
        ring = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
        a = [p0 + s * (cs * hw) + u * (cu * hh) for cs, cu in ring]
        b = [p1 + s * (cs * hw) + u * (cu * hh) for cs, cu in ring]
        for k in range(4):
            k2 = (k + 1) % 4
            self.quad(a[k], a[k2], b[k2], b[k], mat)
        self.poly([a[3], a[2], a[1], a[0]], mat)
        self.poly([b[0], b[1], b[2], b[3]], mat_end or mat)

    def prism(self, p0, p1, r0, r1, sides, mat, cap0=False, cap1=True, mat1=None, roll=0.0):
        p0 = Vector(p0)
        p1 = Vector(p1)
        d = p1 - p0
        if d.length < 1e-9:
            return
        d.normalize()
        ref = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        e1 = d.cross(ref)
        if e1.length < 1e-6:
            e1 = d.cross(Vector((1, 0, 0)))
        e1.normalize()
        e2 = d.cross(e1)
        ring0, ring1 = [], []
        for k in range(sides):
            a = roll + TWO_PI * k / sides
            off = math.cos(a) * e1 + math.sin(a) * e2
            ring0.append(p0 + off * r0)
            ring1.append(p1 + off * r1)
        for k in range(sides):
            k2 = (k + 1) % sides
            self.quad(ring0[k], ring0[k2], ring1[k2], ring1[k], mat)
        if cap0:
            for k in range(1, sides - 1):
                self.tri(ring0[0], ring0[k + 1], ring0[k], mat)
        if cap1:
            for k in range(1, sides - 1):
                self.tri(ring1[0], ring1[k], ring1[k + 1], mat1 or mat)

    def octa(self, center, radii, mat, rot: Matrix | None = None):
        c = Vector(center)
        rx, ry, rz = radii
        raw = [Vector((rx, 0, 0)), Vector((-rx, 0, 0)), Vector((0, ry, 0)),
               Vector((0, -ry, 0)), Vector((0, 0, rz)), Vector((0, 0, -rz))]
        if rot is not None:
            raw = [rot @ v for v in raw]
        v = [c + p for p in raw]
        for f in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)):
            self.tri(v[f[0]], v[f[1]], v[f[2]], mat)

    def build(self, name, collection, parent=None, location=(0, 0, 0), rotation_euler=None,
              mesh_name=None, scale=(1, 1, 1), rotation_mode="XYZ"):
        mesh = bpy.data.meshes.new(mesh_name or f"{name}_Mesh")
        mesh.from_pydata(self.verts, [], self.faces)
        for mname in self.mats:
            mesh.materials.append(get_mat(mname))
        if len(mesh.polygons) == len(self.fmat):
            mesh.polygons.foreach_set("material_index", self.fmat)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        if parent is not None:
            obj.parent = parent
        obj.location = location
        obj.scale = scale
        if rotation_euler is not None:
            obj.rotation_euler = rotation_euler
        obj.rotation_mode = rotation_mode
        return obj


def hash01(*args) -> float:
    x = math.sin(sum((i + 1) * 12.9898 * a for i, a in enumerate(args)) + 4.1414) * 43758.5453
    return x - math.floor(x)


# =========================================================================== scene reset
def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
                  bpy.data.images, bpy.data.curves, bpy.data.worlds):
        for item in list(block):
            if item.users == 0:
                block.remove(item)


def new_collection(name, parent=None):
    coll = bpy.data.collections.new(name)
    if parent is not None:
        parent.children.link(coll)
    else:
        bpy.context.scene.collection.children.link(coll)
    return coll


# =========================================================================== seabed slab
def zip_rings(mb: MB, inner, outer, mat_fn, tri_counter=None):
    """Triangulate the annulus between two CCW star-shaped loops sorted by polar angle."""
    if tri_counter is None:
        tri_counter = [0]
    if len(inner) == 1:
        c = inner[0]
        n = len(outer)
        for k in range(n):
            a, b = outer[k], outer[(k + 1) % n]
            cx, cy, cz = (c[0] + a[0] + b[0]) / 3.0, (c[1] + a[1] + b[1]) / 3.0, (c[2] + a[2] + b[2]) / 3.0
            mb.tri(c, a, b, mat_fn(cx, cy, cz, tri_counter[0]))
            tri_counter[0] += 1
        return
    ni, no = len(inner), len(outer)
    ai = [math.atan2(p[1], p[0]) for p in inner]
    ao = [math.atan2(p[1], p[0]) for p in outer]
    i = j = 0
    guard = 0
    while (i < ni or j < no) and guard < 4 * (ni + no):
        guard += 1
        next_i = ai[(i + 1) % ni] + (TWO_PI if i + 1 >= ni else 0.0)
        next_o = ao[(j + 1) % no] + (TWO_PI if j + 1 >= no else 0.0)
        if j >= no or (i < ni and next_i <= next_o):
            a, b, c = inner[i % ni], inner[(i + 1) % ni], outer[j % no]
            i += 1
        else:
            a, b, c = inner[i % ni], outer[(j + 1) % no], outer[j % no]
            j += 1
        cx, cy, cz = (a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0, (a[2] + b[2] + c[2]) / 3.0
        mb.tri(a, b, c, mat_fn(cx, cy, cz, tri_counter[0]))
        tri_counter[0] += 1


def sand_material(cx, cy, cz, idx):
    r = (hash01(cx * 3.1 + 0.7, cy * 5.7 + 1.3) + idx * 0.6180339) % 1.0
    if cz > 0.085:
        return "Sand_Cream" if r < 0.36 else ("Sand_Gold" if r < 0.78 else "Sand_Warm")
    if cz < 0.014:
        return "Sand_Wet" if r < 0.34 else ("Sand_Shade" if r < 0.66 else "Sand_Warm")
    if r < 0.30:
        return "Sand_Cream"
    if r < 0.63:
        return "Sand_Gold"
    if r < 0.86:
        return "Sand_Warm"
    return "Sand_Shade"


def build_slab(coll):
    mb = MB()
    R = spec.HEX_RADIUS
    rings = []
    rng = random.Random(4242)
    for j in range(0, spec.SLAB_RINGS + 1):
        if j == 0:
            rings.append([(0.0, 0.0, spec.sand_height(0.0, 0.0))])
            continue
        n = 6 * j
        pts = []
        for m in range(n):
            if j == spec.SLAB_RINGS:
                # exact hexagon boundary: corners at r = 1.25, edge points on the chords
                k = m // j
                t = (m % j) / j
                a0, a1 = 60.0 * k * D2R, 60.0 * (k + 1) * D2R
                x = (1 - t) * R * math.cos(a0) + t * R * math.cos(a1)
                y = (1 - t) * R * math.sin(a0) + t * R * math.sin(a1)
                pts.append((x, y, 0.0))
            else:
                ang = TWO_PI * m / n
                rad = R * j / spec.SLAB_RINGS
                if m % j != 0:  # keep scaled hex corners, jitter the rest
                    rad *= 1.0 + 0.060 * rng.uniform(-1.0, 1.0)
                    ang += 2.4 * D2R * rng.uniform(-1.0, 1.0)
                x, y = rad * math.cos(ang), rad * math.sin(ang)
                # keep every interior vertex strictly inside the hex outline
                e = spec.hex_edge_factor(x, y)
                if e > 0.992:
                    x, y = x * 0.992 / e, y * 0.992 / e
                pts.append((x, y, spec.sand_height(x, y)))
        # sort CCW by polar angle
        pts.sort(key=lambda p: math.atan2(p[1], p[0]))
        rings.append(pts)

    tri_counter = [0]
    for j in range(len(rings) - 1):
        zip_rings(mb, rings[j], rings[j + 1], sand_material, tri_counter)
    top_tris = tri_counter[0]

    # ---- rim strata
    boundary = rings[-1]
    n = len(boundary)
    bands = [(1.016, -0.078, 0.010), (0.990, -0.195, 0.014), (0.905, spec.SLAB_BOTTOM_Z, 0.008)]
    strata = [boundary]
    rng2 = random.Random(777)
    for bi, (fac, z, jit) in enumerate(bands):
        ring = []
        for i, p in enumerate(boundary):
            corner = (i % 6 == 0) and n == 36
            rr = fac + (0.0 if bi == 2 else (0.026 * rng2.uniform(-1, 1)) * (0.45 if corner else 1.0))
            x, y = p[0] * rr, p[1] * rr
            zz = z + (0.0 if bi == 2 else jit * rng2.uniform(-1, 1))
            ring.append((x, y, zz))
        strata.append(ring)

    band_mats = [
        ["Rim_Sand", "Rim_Sand", "Rim_Terracotta", "Rim_Sand", "Rim_Teal", "Rim_Sand"],
        ["Rim_Terracotta", "Rim_Terracotta", "Rim_Plum", "Rim_Slate", "Rim_Terracotta", "Rim_Teal", "Rim_Plum"],
        ["Rim_Slate", "Rim_Plum", "Rim_Slate", "Rim_Plum", "Rim_Deep", "Rock_Bottom"],
    ]
    for bi in range(len(bands)):
        top, bot = strata[bi], strata[bi + 1]
        for i in range(n):
            i2 = (i + 1) % n
            r = hash01(i * 1.37 + bi * 7.1, 2.2)
            pool = band_mats[bi]
            mat = pool[int(r * len(pool)) % len(pool)]
            # wind so the face normal points outward
            mb.quad(top[i], bot[i], bot[i2], top[i2], mat)
    # bottom cap
    bot = strata[-1]
    c = (0.0, 0.0, spec.SLAB_BOTTOM_Z)
    for i in range(n):
        i2 = (i + 1) % n
        mb.tri(c, bot[i2], bot[i], "Rock_Bottom" if i % 3 else "Rim_Deep")

    obj = mb.build("Seabed_Slab", coll)
    obj["part"] = "hex seabed slab"
    return obj, {"top_tris": top_tris, "total_tris": len(mb.faces)}


# =========================================================================== shipwreck
class HullProfile:
    def __init__(self, xs, ws, gs, ks):
        self.xs, self.ws, self.gs, self.ks = xs, ws, gs, ks

    def interp(self, x):
        xs = self.xs
        if x >= xs[0]:
            return self.ws[0], self.gs[0], self.ks[0]
        if x <= xs[-1]:
            return self.ws[-1], self.gs[-1], self.ks[-1]
        for i in range(len(xs) - 1):
            if xs[i] >= x >= xs[i + 1]:
                t = (xs[i] - x) / (xs[i] - xs[i + 1])
                w = self.ws[i] * (1 - t) + self.ws[i + 1] * t
                g = self.gs[i] * (1 - t) + self.gs[i + 1] * t
                k = self.ks[i] * (1 - t) + self.ks[i + 1] * t
                return w, g, k
        return self.ws[-1], self.gs[-1], self.ks[-1]

    @staticmethod
    def _shape(t):
        if t >= 1.0:
            return 0.0
        return (1.0 - t ** 2.2) ** 0.55

    @staticmethod
    def _shape_d(t):
        if t >= 1.0:
            return 0.0
        return 0.55 * (1.0 - t ** 2.2) ** (-0.45) * (-2.2 * t ** 1.2)

    def point(self, side, x, t, off=0.0):
        w, g, k = self.interp(x)
        d = g - k
        sh = self._shape(t)
        y = side * w * sh
        z = g - t * d
        if off:
            ny = side * d
            nz = w * self._shape_d(t)
            nl = math.hypot(ny, nz) or 1.0
            y += off * ny / nl
            z += off * nz / nl
        return (x, y, z)

    def normal(self, side, x, t):
        w, g, k = self.interp(x)
        d = g - k
        ny = side * d
        nz = w * self._shape_d(t)
        nl = math.hypot(ny, nz) or 1.0
        return (0.0, ny / nl, nz / nl)


MAIN_XS = [0.50, 0.43, 0.33, 0.21, 0.07, -0.08, -0.22, -0.30]
MAIN_WS = [0.030, 0.100, 0.150, 0.178, 0.188, 0.190, 0.186, 0.180]
MAIN_GS = [0.118, 0.082, 0.064, 0.056, 0.054, 0.056, 0.060, 0.062]
MAIN_KS = [0.030, -0.040, -0.098, -0.130, -0.146, -0.150, -0.150, -0.148]
MAIN_PROFILE = HullProfile(MAIN_XS, MAIN_WS, MAIN_GS, MAIN_KS)

STERN_XS = [-0.345, -0.43, -0.52, -0.58]
STERN_WS = [0.176, 0.168, 0.140, 0.105]
STERN_GS = [0.070, 0.085, 0.105, 0.125]
STERN_KS = [-0.140, -0.125, -0.095, -0.035]
STERN_PROFILE = HullProfile(STERN_XS, STERN_WS, STERN_GS, STERN_KS)

STRAKE_T = [0.0, 0.22, 0.44, 0.66, 0.84, 1.0]
HOLE_CELLS = {(1, 1, 3), (1, 2, 3), (1, 3, 3), (1, 2, 4), (1, 3, 4)}


def main_break_x(side, j):
    return -0.30 + 0.085 * ((j * 37 + (0 if side > 0 else 11)) % 5) / 4.0


def stern_front_x(side, j):
    return -0.345 - 0.085 * ((j * 29 + (3 if side > 0 else 7)) % 5) / 4.0


def skin_wood(side, j, i, salt=0.0):
    r = hash01(side * 3.1 + j * 1.7 + i * 2.3, 5.5 + salt)
    if j >= 3:
        pool = ["Wood_Walnut", "Wood_Dark", "Wood_Walnut", "Wood_Moss", "Wood_Dark", "Wood_Barnacle", "Wood_Oak"]
    elif j == 2:
        pool = ["Wood_Oak", "Wood_Walnut", "Wood_Plank", "Wood_Dark", "Wood_Oak", "Wood_Moss"]
    elif j == 1:
        pool = ["Wood_Oak", "Wood_Plank", "Wood_Sun", "Wood_Walnut", "Wood_Plank", "Wood_Barnacle"]
    else:
        pool = ["Wood_Plank", "Wood_Oak", "Wood_Sun", "Wood_Plank", "Wood_Walnut", "Wood_Oak"]
    return pool[int(r * len(pool)) % len(pool)]


def add_hull_skin(mb, prof, xs, break_fn, skip_fn, salt, jagged="end"):
    """Planked hull skin. jagged='end' = bow piece (break at the aft end, xs[-1] replaced by
    break_fn per strake); jagged='start' = stern piece (break at the front end, xs[0] replaced)."""
    for side in (1, -1):
        for j in range(len(STRAKE_T) - 1):
            t0, t1 = STRAKE_T[j], STRAKE_T[j + 1]
            for i in range(len(xs) - 1):
                if skip_fn(side, j, i):
                    continue
                x0 = break_fn(side, j) if (i == 0 and jagged == "start") else xs[i]
                x1 = break_fn(side, j) if (i == len(xs) - 2 and jagged == "end") else xs[i + 1]
                p00 = prof.point(side, x0, t0)
                p01 = prof.point(side, x0, t1)
                p11 = prof.point(side, x1, t1)
                p10 = prof.point(side, x1, t0)
                mat = skin_wood(side, j, i, salt)
                if side > 0:
                    mb.quad(p00, p01, p11, p10, mat)
                else:
                    mb.quad(p00, p10, p11, p01, mat)


def add_rib(mb, prof, x, top_ext=0.0, mat="Wood_Rib", tip_mat="Wood_Raw", t_pts=None, offset_in=0.016,
            thick=0.017, half_w=0.0105, shift=(0.0, 0.0, 0.0), broken_side=None):
    """U-shaped frame rib following the hull cross-section, proud at the gunwale ends."""
    if t_pts is None:
        t_pts = [0.05, 0.28, 0.52, 0.76, 0.96]
    path = []
    # +Y side from gunwale down to keel, then -Y side from keel up to gunwale
    for t in t_pts:
        path.append((1, t))
    for t in reversed(t_pts[:-1]):
        path.append((-1, t))
    if broken_side == -1:
        path = [p for p in path if p[0] == 1]  # only the +Y half survives
    elif broken_side == 1:
        path = [p for p in path if p[0] == -1]
    pts = []
    for side, t in path:
        pts.append(Vector(prof.point(side, x, t, off=-offset_in)))
    # extend the cut ends proud of the planking / break
    if top_ext > 0.0 and len(pts) >= 2:
        pts[0] = pts[0] + Vector((0.0, 0.0, top_ext))
        pts[-1] = pts[-1] + Vector((0.0, 0.0, top_ext * 0.85))
    # 2D normals in the YZ plane along the path
    npts = len(pts)
    rings = []
    for k, p in enumerate(pts):
        a = pts[max(0, k - 1)]
        b = pts[min(npts - 1, k + 1)]
        ty, tz = b.y - a.y, b.z - a.z
        L = math.hypot(ty, tz) or 1.0
        ny, nz = tz / L, -ty / L  # perpendicular in YZ
        ring = []
        for dx, dn in ((-half_w, -thick), (half_w, -thick), (half_w, thick), (-half_w, thick)):
            ring.append(Vector((p.x + dx + shift[0], p.y + ny * dn + shift[1], p.z + nz * dn + shift[2])))
        rings.append(ring)
    for k in range(npts - 1):
        is_tip = (k == 0 or k == npts - 2) and top_ext > 0.0
        m = tip_mat if is_tip and top_ext > 0.035 else mat
        r0, r1 = rings[k], rings[k + 1]
        for s in range(4):
            s2 = (s + 1) % 4
            mb.quad(r0[s], r0[s2], r1[s2], r1[s], m)
    mb.poly([rings[0][3], rings[0][2], rings[0][1], rings[0][0]], tip_mat if top_ext > 0 else mat)
    mb.poly([rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]], tip_mat if top_ext > 0 else mat)


def add_porthole(mb, prof, side, x, t, off=0.011, r_out=0.031, r_in=0.0205, sides=8, frame_mat="Metal_Brass",
                 glass_mat="Porthole_Glass", shift=(0.0, 0.0, 0.0), scale=1.0):
    c = Vector(prof.point(side, x, t, off=off))
    n = Vector(prof.normal(side, x, t)).normalized()
    u = Vector((1.0, 0.0, 0.0))
    v = n.cross(u).normalized()  # in the YZ plane, perpendicular to the normal
    ro, ri = r_out * scale, r_in * scale
    outer, inner, inner_g = [], [], []
    for k in range(sides):
        a = TWO_PI * k / sides + 0.2
        d = math.cos(a) * u + math.sin(a) * v
        outer.append(c + d * ro)
        inner.append(c + d * ri + n * 0.002)
        inner_g.append(c + d * (ri * 0.96) + n * 0.0005)
    for k in range(sides):
        k2 = (k + 1) % sides
        mb.quad(outer[k], outer[k2], inner[k2], inner[k], frame_mat)
    for k in range(1, sides - 1):
        mb.tri(inner_g[0], inner_g[k + 1], inner_g[k], glass_mat)
    # dark backing so the hole never shows the sand through grazing angles
    mb.poly(list(reversed(inner_g)), glass_mat)


def build_wreck(coll):
    root = bpy.data.objects.new("Wreck_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.25
    coll.objects.link(root)
    root.location = spec.WRECK_ROOT
    root.rotation_mode = "XYZ"
    # world R = Rz(yaw) @ Ry(trim) @ Rx(roll)
    root.rotation_euler = Euler((spec.HULL_ROLL_DEG * D2R, spec.HULL_TRIM_DEG * D2R, spec.HULL_YAW_DEG * D2R), "XYZ")

    S = spec.HULL_SCALE
    sm = Matrix.Scale(S, 4)
    shift_m = Matrix.Translation(Vector(spec.STERN_SHIFT))

    def child(mb, name):
        obj = mb.build(name, coll, parent=root)
        obj.matrix_parent_inverse = Matrix.Identity(4)
        return obj

    # ---------------- hull skin
    mb = MB()
    mb.push(sm)
    add_hull_skin(mb, MAIN_PROFILE, MAIN_XS, main_break_x, lambda s, j, i: (s, j, i) in HOLE_CELLS, 1.0, jagged="end")
    mb.push(shift_m)
    add_hull_skin(mb, STERN_PROFILE, STERN_XS, stern_front_x, lambda s, j, i: False, 2.0, jagged="start")
    # transom plate closing the stern
    tx = -0.58
    plate = [(-0.085, 0.010), (0.085, 0.010), (0.100, 0.070), (0.100, 0.112), (0.070, 0.130),
             (-0.070, 0.130), (-0.100, 0.112), (-0.100, 0.070)]
    for k in range(1, len(plate) - 1):
        mb.tri((tx, plate[0][0], plate[0][1]), (tx, plate[k + 1][0], plate[k + 1][1]),
               (tx, plate[k][0], plate[k][1]), "Wood_Walnut" if k % 2 else "Wood_Oak")
    # transom top trim
    mb.box((tx - 0.006, 0.0, 0.132), (0.030, 0.215, 0.024), "Wood_Gunwale")
    mb.box((tx - 0.022, 0.0, 0.132), (0.010, 0.160, 0.012), "Gold_Trim")
    mb.pop()
    mb.pop()
    hull = child(mb, "Wreck_Hull")
    hull["part"] = "hull skin (main + severed stern + transom)"

    # ---------------- ribs
    mb = MB()
    mb.push(sm)
    for x, ext in ((0.255, 0.0), (0.115, 0.0), (-0.03, 0.0), (-0.165, 0.0)):
        add_rib(mb, MAIN_PROFILE, x, top_ext=ext)
    # exposed skeleton ribs bridging the break (two full frames + one snapped half rib)
    add_rib(mb, MAIN_PROFILE, -0.252, top_ext=0.060)
    add_rib(mb, MAIN_PROFILE, -0.300, top_ext=0.034, broken_side=1)
    mb.push(shift_m)
    add_rib(mb, STERN_PROFILE, -0.372, top_ext=0.048, t_pts=[0.10, 0.30, 0.52, 0.74, 0.94])
    add_rib(mb, STERN_PROFILE, -0.470, top_ext=0.0, t_pts=[0.14, 0.34, 0.55, 0.76, 0.94])
    add_rib(mb, STERN_PROFILE, -0.552, top_ext=0.0, t_pts=[0.14, 0.34, 0.55, 0.76, 0.94])
    mb.pop()
    mb.pop()
    ribs = child(mb, "Wreck_Ribs")
    ribs["part"] = "hull ribs incl. exposed break skeleton"

    # ---------------- decks & hold
    mb = MB()
    mb.push(sm)
    deck_z = 0.042
    n_planks = 10
    pw = 2 * 0.145 / n_planks
    for k in range(n_planks):
        yc = -0.145 + pw * (k + 0.5)
        # bow limit: where the hull half-beam exceeds the plank edge
        xb = 0.24
        for xi in range(240, 10, -1):
            x_try = xi / 1000.0
            if MAIN_PROFILE.interp(x_try)[0] >= abs(yc) + 0.006:
                xb = x_try
                break
        xs0 = -0.150 - 0.078 * ((k * 3 + 1) % 4) / 3.0
        mat = ["Deck_Light", "Deck_Mid", "Deck_Dark", "Deck_Light", "Deck_Mid"][k % 5]
        spans = [(xs0, xb)]
        if k in (5, 6):  # broken planks over the hold opening
            g0, g1 = (0.020, 0.135) if k == 5 else (0.055, 0.155)
            spans = [(xs0, g0), (g1, xb)]
        elif k == 4:
            xs0 = -0.092  # shorter plank, torn away at the break
            spans = [(xs0, xb)]
        for xa, xb2 in spans:
            if xb2 - xa > 0.02:
                mb.box(((xa + xb2) / 2, yc, deck_z), (xb2 - xa, pw - 0.004, 0.011), mat)
    for x in (0.185, -0.015, -0.165):
        w = MAIN_PROFILE.interp(x)[0]
        mb.box((x, 0.0, 0.030), (0.024, 2 * (w - 0.02), 0.016), "Wood_Walnut")
    # dark hold floor + bow bulkhead seen through the hole in the side / deck
    mb.quad((-0.24, -0.11, -0.075), (0.30, -0.11, -0.075), (0.30, 0.11, -0.075), (-0.24, 0.11, -0.075), "Wood_Hold")
    mb.quad((0.30, -0.11, -0.075), (0.33, -0.11, 0.05), (0.33, 0.11, 0.05), (0.30, 0.11, -0.075), "Wood_Dark")
    mb.box((0.08, 0.02, -0.062), (0.16, 0.10, 0.045), "Wood_Hold")  # ballast/chest shapes in the hold
    mb.box((-0.10, -0.03, -0.064), (0.10, 0.085, 0.04), "Wood_Dark")
    # stern quarterdeck planks (built in stern-local frame)
    mb.push(shift_m)
    qz = 0.096
    for k in range(7):
        yc = -0.105 + 0.035 * k
        x_back = -0.578
        x_front = -0.478 if abs(yc) < 0.08 else -0.505
        mb.box(((x_front + x_back) / 2, yc, qz), (x_front - x_back, 0.0305, 0.011),
               ["Deck_Dark", "Deck_Mid", "Deck_Light"][k % 3])
    mb.box((-0.482, 0.0, 0.068), (0.022, 0.25, 0.050), "Wood_Walnut")  # step riser
    mb.box((-0.545, 0.0, 0.128), (0.060, 0.17, 0.012), "Deck_Light")  # poop step
    mb.pop()
    mb.pop()
    deck = child(mb, "Wreck_Deck")
    deck["part"] = "main deck planks, beams, quarterdeck, hold"

    # ---------------- gunwales + railings
    mb = MB()
    mb.push(sm)
    for side in (1, -1):
        # main hull gunwale cap
        gx = [0.455, 0.43, 0.33, 0.21, 0.07, -0.08, -0.22, -0.20]
        pts = []
        for i, x in enumerate(gx[:-1]):
            pts.append(Vector(MAIN_PROFILE.point(side, x, 0.0, off=0.004)))
        pts.append(Vector(MAIN_PROFILE.point(side, main_break_x(side, 0), 0.0, off=0.004)))
        for a, b in zip(pts[:-1], pts[1:]):
            mb.beam(a, b, 0.040, 0.026, "Wood_Gunwale")
        # railing: three chunky posts + a continuous top rail from the foredeck to the break
        posts = [0.25, 0.09, -0.075, -0.185]
        for x in posts:
            p = MAIN_PROFILE.point(side, x, 0.0)
            mb.beam((x, p[1], p[2] + 0.004), (x, p[1], p[2] + 0.060), 0.024, 0.024, "Wood_Oak")
        for xa, xb in zip(posts[:-1], posts[1:]):
            pa, pb = MAIN_PROFILE.point(side, xa, 0.0), MAIN_PROFILE.point(side, xb, 0.0)
            mb.beam((xa, pa[1], pa[2] + 0.062), (xb, pb[1], pb[2] + 0.062), 0.026, 0.020, "Wood_Sun")

    mb.push(shift_m)
    for side in (1, -1):
        # stern gunwale cap
        sp = [Vector(STERN_PROFILE.point(side, x, 0.0, off=0.004)) for x in (-0.43, -0.52, -0.58)]
        sp.insert(0, Vector(STERN_PROFILE.point(side, stern_front_x(side, 0), 0.0, off=0.004)))
        for a, b in zip(sp[:-1], sp[1:]):
            mb.beam(a, b, 0.038, 0.024, "Wood_Gunwale")
        # quarterdeck rail: two posts per side with a short top rail
        for x in (-0.475, -0.560):
            p = STERN_PROFILE.point(side, x, 0.0)
            mb.beam((x, p[1] - side * 0.012, p[2]), (x, p[1] - side * 0.012, p[2] + 0.058), 0.024, 0.022, "Wood_Oak")
        pa, pb = STERN_PROFILE.point(side, -0.475, 0.0), STERN_PROFILE.point(side, -0.560, 0.0)
        mb.beam((-0.475, pa[1] - side * 0.012, pa[2] + 0.060), (-0.560, pb[1] - side * 0.012, pb[2] + 0.064), 0.028, 0.020, "Wood_Sun")
        # transom gallery rail
        mb.beam((-0.592, side * 0.105, 0.196), (-0.592, side * 0.004, 0.200), 0.032, 0.022, "Wood_Sun")
    # stern lantern hanging above the transom
    mb.beam((-0.600, 0.0, 0.196), (-0.618, 0.0, 0.250), 0.014, 0.014, "Wood_Oak")
    mb.box((-0.618, 0.0, 0.238), (0.034, 0.044, 0.012), "Gold_Trim")
    mb.box((-0.618, 0.0, 0.218), (0.028, 0.036, 0.036), "Lantern_Warm")
    for sy in (-0.021, 0.021):
        for sx in (-0.018, 0.018):
            mb.box((-0.618 + sx, sy, 0.218), (0.006, 0.006, 0.040), "Metal_DarkIron")
    mb.box((-0.618, 0.0, 0.196), (0.036, 0.044, 0.010), "Gold_Trim")
    mb.pop()
    mb.pop()
    rails = child(mb, "Wreck_Rails")
    rails["part"] = "gunwale caps, railings, stern lantern"

    # ---------------- portholes & glowing stern windows
    mb = MB()
    mb.push(sm)
    portholes = [(1, 0.395, 0.42), (-1, 0.385, 0.42), (-1, 0.27, 0.40), (-1, 0.03, 0.40), (1, -0.168, 0.40), (-1, -0.165, 0.40)]
    for side, x, t in portholes:
        add_porthole(mb, MAIN_PROFILE, side, x, t)
    mb.push(shift_m)
    add_porthole(mb, STERN_PROFILE, 1, -0.515, 0.30, scale=0.92)
    add_porthole(mb, STERN_PROFILE, -1, -0.50, 0.30, scale=0.92)
    # stern gallery windows (warm glow) on the transom, facing aft (-X)
    for wy in (-0.048, 0.048):
        mb.box((-0.588, wy, 0.090), (0.018, 0.066, 0.060), "Gold_Trim")
        mb.box((-0.596, wy, 0.090), (0.012, 0.050, 0.045), "Window_Glow")
        mb.box((-0.600, wy, 0.090), (0.010, 0.008, 0.046), "Gold_Trim")
    mb.box((-0.590, 0.0, 0.122), (0.022, 0.20, 0.016), "Metal_Brass")
    mb.pop()
    mb.pop()
    portholes_obj = child(mb, "Wreck_Portholes")
    portholes_obj["part"] = "portholes + glowing stern gallery windows"
    portholes_obj.visible_shadow = True

    # ---------------- masts, bowsprit, yard, tattered sail, rigging
    mb = MB()
    mb.push(sm)
    # bowsprit (rises out of the burial mound)
    mb.prism((0.455, 0.0, 0.075), (0.800, 0.0, 0.262), 0.034, 0.017, 6, "Wood_Sun", cap0=True, cap1=True, mat1="Wood_Raw")
    mb.prism((0.515, 0.0, 0.100), (0.545, 0.0, 0.116), 0.041, 0.040, 6, "Metal_Iron", cap1=False)
    # stem post
    mb.beam((0.492, 0.0, 0.020), (0.505, 0.0, 0.122), 0.050, 0.030, "Wood_Walnut")
    # foremast stump
    mb.prism((0.345, 0.0, 0.010), (0.354, 0.006, 0.290), 0.032, 0.025, 6, "Wood_Oak", cap1=False)
    mb.prism((0.354, 0.006, 0.290), (0.364, 0.010, 0.345), 0.024, 0.006, 4, "Wood_Raw", roll=0.5)
    mb.prism((0.358, -0.012, 0.290), (0.352, -0.022, 0.322), 0.015, 0.005, 4, "Wood_Raw", roll=0.2)
    # main mast, two stepped sections slightly raked, splintered top
    mb.prism((0.070, 0.0, -0.02), (0.080, 0.004, 0.320), 0.042, 0.036, 6, "Wood_Oak", cap0=True, cap1=False)
    mb.prism((0.080, 0.004, 0.320), (0.106, 0.014, 0.640), 0.034, 0.026, 6, "Wood_Sun", cap1=False)
    mb.prism((0.074, 0.002, 0.308), (0.088, 0.006, 0.330), 0.047, 0.046, 6, "Metal_Iron", cap1=False)
    mb.prism((0.080, 0.005, 0.140), (0.080, 0.005, 0.162), 0.046, 0.045, 6, "Metal_Iron", cap1=False)
    mb.prism((0.106, 0.014, 0.640), (0.116, 0.020, 0.742), 0.022, 0.005, 4, "Wood_Raw", roll=0.3)
    mb.prism((0.098, -0.012, 0.640), (0.088, -0.028, 0.696), 0.016, 0.005, 4, "Wood_Raw", roll=0.9)
    mb.prism((0.111, 0.026, 0.640), (0.122, 0.042, 0.682), 0.014, 0.005, 4, "Wood_Raw", roll=1.2)
    # broken yard across the main mast
    mb.prism((0.101, 0.262, 0.448), (0.103, -0.105, 0.476), 0.020, 0.017, 5, "Wood_Sun", cap0=True, cap1=True, mat1="Wood_Raw")
    mb.prism((0.102, 0.078, 0.464), (0.102, 0.100, 0.463), 0.025, 0.025, 6, "Metal_Iron", cap1=False)
    # tattered sail hanging from the +Y side of the yard
    sail_cols = 5
    ys = [0.052, 0.098, 0.144, 0.190, 0.236, 0.282]
    top_z = [0.470, 0.466, 0.462, 0.458, 0.454, 0.450]
    def sail_pt(c, r):
        depth = [0.0, 0.22, 0.50, 0.80, 1.0][r]
        bottom = [0.300, 0.245, 0.322, 0.262, 0.340, 0.278]
        z = top_z[c] * (1 - depth) + bottom[c] * depth
        x = 0.112 + 0.055 * math.sin(depth * math.pi * 0.95 + c * 0.42) + 0.026 * depth
        y = ys[c] + 0.022 * math.sin(depth * 4.4 + c * 1.25) - 0.022 * depth
        return (x, y, z)
    skip_sail = {(2, 3), (4, 2)}
    for c in range(sail_cols):
        for r in range(4):
            if (c, r) in skip_sail:
                continue
            a, b, cc, d = sail_pt(c, r), sail_pt(c + 1, r), sail_pt(c + 1, r + 1), sail_pt(c, r + 1)
            mat = "Sail_Shadow" if (c == 1 and r == 1) or (c == 3 and r == 2) else "Sail_Canvas"
            mb.quad(a, b, cc, d, mat)
    # rigging lines (thin beams)
    for p0, p1 in (((0.094, 0.006, 0.585), (0.295, 0.118, 0.072)),
                   ((0.098, 0.006, 0.545), (-0.19, 0.168, 0.070)),
                   ((0.350, 0.004, 0.26), (0.435, 0.074, 0.070))):
        mb.beam(p0, p1, 0.008, 0.008, "Wood_Hold")

    # stern mizzen mast (stern-local, shifted)
    mb.push(shift_m)
    mb.prism((-0.505, 0.0, 0.060), (-0.497, 0.004, 0.268), 0.028, 0.021, 6, "Wood_Oak", cap1=False)
    mb.prism((-0.497, 0.004, 0.268), (-0.492, 0.008, 0.312), 0.016, 0.004, 4, "Wood_Raw", roll=0.4)
    mb.prism((-0.497, 0.004, 0.268), (-0.505, 0.020, 0.300), 0.011, 0.004, 4, "Wood_Raw", roll=1.1)
    mb.prism((-0.499, -0.085, 0.228), (-0.498, 0.062, 0.232), 0.013, 0.011, 5, "Wood_Sun", cap0=True, cap1=True)
    mb.prism((-0.502, 0.002, 0.150), (-0.5025, 0.002, 0.166), 0.032, 0.031, 6, "Metal_Iron", cap1=False)
    # small rag of sail on the mizzen yard
    mb.quad((-0.495, 0.012, 0.230), (-0.494, 0.058, 0.231), (-0.488, 0.048, 0.172), (-0.491, 0.018, 0.190), "Sail_Canvas")
    # rigging from mizzen to transom
    mb.beam((-0.499, 0.004, 0.255), (-0.575, 0.085, 0.185), 0.0075, 0.0075, "Wood_Hold")
    mb.pop()
    mb.pop()
    masts = child(mb, "Wreck_Masts")
    masts["part"] = "bowsprit, broken masts, yard, tattered sails, rigging"

    # ---------------- splinters around the hole & break
    mb = MB()
    mb.push(sm)
    splinters = []
    # hole edges on +Y side (outward spikes around the missing cells)
    for x, t, dx, dt, ln in ((0.20, 0.24, 0.035, -0.05, 0.095), (-0.07, 0.40, -0.045, -0.06, 0.10),
                             (0.05, 0.845, 0.015, 0.035, 0.090)):
        p0 = Vector(MAIN_PROFILE.point(1, x, t, off=0.002))
        p1 = Vector(MAIN_PROFILE.point(1, x + dx, t + dt, off=ln))
        mb.prism(p0, p1, 0.018, 0.005, 4, "Wood_Raw", cap0=False, cap1=True)
    # break spikes on main hull & stern edges
    for side, j, dxx, t, dz in ((1, 1, -0.080, 0.15, 0.03), (1, 2, -0.100, 0.36, -0.01),
                                (-1, 1, -0.075, 0.16, 0.02)):
        x0 = main_break_x(side, j)
        p0 = Vector(MAIN_PROFILE.point(side, x0, t, off=-0.004))
        p1 = Vector((x0 + dxx, p0.y * 1.07, p0.z + dz))
        mb.prism(p0, p1, 0.022, 0.006, 4, "Wood_Raw", cap1=True)
    mb.push(shift_m)
    for side, j, dxx, t, dz in ((1, 1, 0.075, 0.17, 0.035), (-1, 2, 0.080, 0.40, 0.015)):
        x0 = stern_front_x(side, j)
        p0 = Vector(STERN_PROFILE.point(side, x0, t, off=-0.004))
        p1 = Vector((x0 + dxx, p0.y * 1.06, p0.z + dz))
        mb.prism(p0, p1, 0.022, 0.006, 4, "Wood_Raw", cap1=True)
    mb.pop()
    mb.pop()
    splinters_obj = child(mb, "Wreck_Splinters")
    splinters_obj["part"] = "splintered planks at hole and break"

    return root, [hull, ribs, deck, rails, portholes_obj, masts, splinters_obj]


# =========================================================================== loose wreck debris
def build_wreck_debris(coll):
    mb = MB()
    rng = random.Random(909)
    planks = [
        (0.415, -0.250, 32.0, 0.170, 0.030, 0.014, "Wood_Sun"),
        (0.335, -0.310, -24.0, 0.130, 0.026, 0.013, "Wood_Plank"),
        (0.500, -0.240, 64.0, 0.145, 0.032, 0.015, "Wood_Oak"),
        (0.268, -0.365, -52.0, 0.105, 0.022, 0.011, "Wood_Raw"),
        (0.452, -0.338, 8.0, 0.095, 0.024, 0.012, "Wood_Sun"),
        (0.372, -0.392, 81.0, 0.075, 0.020, 0.010, "Wood_Bleach"),
    ]
    for x, y, yaw, ln, w, t, mat in planks:
        z = spec.sand_height(x, y) + t * 0.32
        rot = Euler((math.radians(rng.uniform(-7, 7)), math.radians(rng.uniform(-6, 6)), math.radians(yaw)), "XYZ").to_matrix()
        mb.box((x, y, z), (ln, w, t), mat, rot=rot)
    obj = mb.build("Wreck_Debris", coll)
    obj["part"] = "loose planks on the sand near the break"
    return obj


# =========================================================================== anchor + seabed decor
def add_rock(mb, x, y, r, mat_a, mat_b, rng, squash=0.72, sides=6, yaw=0.0):
    z0 = spec.sand_height(x, y) - 0.012
    base, mid, top = [], [], []
    for k in range(sides):
        a = yaw + TWO_PI * k / sides + rng.uniform(-0.16, 0.16)
        rr = r * rng.uniform(0.86, 1.12)
        base.append(Vector((x + rr * math.cos(a), y + rr * math.sin(a), z0)))
    for k in range(sides):
        a = yaw + TWO_PI * k / sides + rng.uniform(-0.14, 0.14)
        rr = r * rng.uniform(0.56, 0.76)
        mid.append(Vector((x + rr * math.cos(a) + rng.uniform(-0.1, 0.1) * r, y + rr * math.sin(a) + rng.uniform(-0.1, 0.1) * r,
                           z0 + r * squash * rng.uniform(0.62, 0.86))))
    apex = Vector((x + rng.uniform(-0.15, 0.15) * r, y + rng.uniform(-0.15, 0.15) * r, z0 + r * squash * 1.02))
    for k in range(sides):
        k2 = (k + 1) % sides
        mb.quad(base[k], base[k2], mid[k2], mid[k], mat_a if k % 2 else mat_b)
        mb.tri(mid[k], mid[k2], apex, mat_b if k % 2 else mat_a)


def add_shell(mb, x, y, yaw, scale, mat, tilt=0.0):
    z = spec.sand_height(x, y) + 0.004
    n = 6
    hub = Vector((x - 0.048 * scale * math.cos(yaw), y - 0.048 * scale * math.sin(yaw), z + tilt))
    apex = Vector((x - 0.02 * scale * math.cos(yaw), y - 0.02 * scale * math.sin(yaw), z + 0.020 * scale))
    pts = []
    for k in range(n + 1):
        a = yaw + math.radians(-58 + 116 * k / n)
        rr = 0.070 * scale * (1.0 - 0.18 * abs(k - n / 2) / (n / 2))
        pts.append(Vector((hub.x + rr * math.cos(a), hub.y + rr * math.sin(a), z + 0.002 + 0.008 * scale * (1 - abs(k - n / 2) / (n / 2)))))
    for k in range(n):
        mb.tri(apex, pts[k], pts[k + 1], mat)
        mb.tri(hub, pts[k + 1], pts[k], mat)


def add_starfish(mb, x, y, r, yaw, mat, rng):
    z = spec.sand_height(x, y) + 0.003
    c = Vector((x, y, z + r * 0.52))
    inner, tips = [], []
    for k in range(5):
        a = yaw + TWO_PI * k / 5
        ai = a + math.pi / 5
        inner.append(Vector((x + r * 0.38 * math.cos(a - 0.42), y + r * 0.38 * math.sin(a - 0.42), z + r * 0.26)))
        tips.append(Vector((x + r * rng.uniform(0.92, 1.08) * math.cos(a), y + r * rng.uniform(0.92, 1.08) * math.sin(a),
                            z + r * 0.10 + r * 0.10 * math.sin(a * 2 + 0.5))))
    for k in range(5):
        k2 = (k + 1) % 5
        mb.tri(c, inner[k], tips[k], mat)
        mb.tri(c, tips[k], tips[k], mat) if False else None
        mb.tri(c, tips[k], inner[(k + 1) % 5], mat)
        # low outer skirt down to the sand so the arms read from low angles
        mb.tri(inner[k], tips[k], Vector((x + (tips[k].x - x) * 0.55, y + (tips[k].y - y) * 0.55, z)), mat)
    # outer skirt wedges
    outer = []
    for k in range(5):
        a = yaw + TWO_PI * (k + 0.5) / 5
        outer.append(Vector((x + r * 0.52 * math.cos(a), y + r * 0.52 * math.sin(a), z + 0.002)))
    for k in range(5):
        k2 = (k + 1) % 5
        mb.quad(inner[k], Vector((tips[k].x, tips[k].y, z + 0.002)), outer[k], inner[k2] if False else inner[k], mat)


def build_anchor(coll):
    mb = MB()
    yaw = math.radians(22.0)
    x, y = -0.33, -0.46
    z = spec.sand_height(x, y) + 0.026
    mb.push(Matrix.Translation(Vector((x, y, z))) @ Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(math.radians(6), 4, "X"))
    L = 0.36
    # shank, stock, crown, arms, flukes, ring (lies on the sand, thickness along local Z)
    mb.beam((-L * 0.5, 0, 0), (L * 0.5, 0, 0), 0.030, 0.030, "Metal_Iron")
    mb.beam((L * 0.34, -0.125, 0), (L * 0.34, 0.125, 0), 0.060, 0.028, "Metal_DarkIron")
    mb.box((L * 0.34, 0, 0.018), (0.042, 0.050, 0.026), "Metal_Brass")
    mb.octa((-L * 0.5 - 0.012, 0, 0), (0.030, 0.034, 0.020), "Metal_DarkIron")
    # curved arms
    for side in (1, -1):
        p0 = (L * 0.5, 0.0, 0.0)
        p1 = (L * 0.415, side * 0.085, 0.0)
        p2 = (L * 0.265, side * 0.158, 0.0)
        p3 = (L * 0.105, side * 0.165, 0.0)
        mb.beam(p0, p1, 0.034, 0.030, "Metal_Iron")
        mb.beam(p1, p2, 0.032, 0.028, "Metal_Iron")
        mb.beam(p2, p3, 0.028, 0.026, "Metal_Iron")
        # fluke (triangular palm)
        a = Vector((p3[0] - 0.025, side * 0.155, 0.004))
        b = Vector((p3[0] + 0.070, side * 0.150, 0.004))
        c = Vector((p3[0] + 0.020, side * 0.245, 0.004))
        mb.tri(a, b, c, "Metal_Brass")
        mb.tri(a, c, b, "Metal_Iron")
    # ring at the head (octagonal annulus lying flat)
    cx, cy = -L * 0.5 - 0.055, 0.0
    ro, ri, n = 0.048, 0.028, 8
    for k in range(n):
        a0, a1 = TWO_PI * k / n, TWO_PI * (k + 1) / n
        o0 = (cx + ro * math.cos(a0), cy + ro * math.sin(a0), 0.0)
        o1 = (cx + ro * math.cos(a1), cy + ro * math.sin(a1), 0.0)
        i0 = (cx + ri * math.cos(a0), cy + ri * math.sin(a0), 0.0)
        i1 = (cx + ri * math.cos(a1), cy + ri * math.sin(a1), 0.0)
        mb.quad(o0, o1, i1, i0, "Metal_Iron")
        mb.quad(o0, i0, i1, o1, "Metal_Rust")
    mb.pop()
    obj = mb.build("Wreck_Anchor", coll)
    obj["part"] = "iron anchor resting on the sand"
    return obj


def build_seabed_decor(coll):
    mb = MB()
    rng = random.Random(3131)
    rocks = [
        (-1.03, -0.10, 0.052, "Rim_Plum", "Rim_Slate"), (-0.84, 0.72, 0.048, "Rim_Terracotta", "Rim_Teal"),
        (-0.60, 0.66, 0.036, "Rim_Slate", "Rim_Teal"), (0.42, 0.93, 0.052, "Rim_Plum", "Rim_Teal"),
        (0.82, 0.62, 0.048, "Rim_Terracotta", "Rim_Plum"), (1.055, -0.14, 0.044, "Rim_Slate", "Rim_Deep"),
        (0.84, -0.44, 0.038, "Rim_Plum", "Rim_Terracotta"), (-0.88, -0.42, 0.050, "Rim_Slate", "Rim_Teal"),
        (-0.14, 0.60, 0.042, "Rim_Terracotta", "Rim_Slate"), (0.16, -0.40, 0.030, "Rim_Plum", "Rim_Slate"),
        (-0.40, -0.30, 0.030, "Rim_Sand", "Rim_Terracotta"), (0.95, 0.10, 0.034, "Rim_Sand", "Rim_Slate"),
    ]
    for x, y, r, ma, mb_mat in rocks:
        add_rock(mb, x, y, r, ma, mb_mat, rng, squash=rng.uniform(0.6, 0.85), yaw=rng.uniform(0, 1.0))
    shells = [(-0.44, -0.74, 0.35, 1.0, "Shell_Peach"), (-0.78, 0.18, -0.9, 0.9, "Shell_Pink"),
              (0.64, 0.62, 2.2, 1.05, "Shell_Cream"), (-0.20, -0.45, 0.9, 0.85, "Shell_Cream"),
              (0.56, 0.24, -0.3, 1.0, "Shell_Pink"), (-0.66, 0.82, 2.8, 0.9, "Shell_Peach")]
    for x, y, yaw, sc, mat in shells:
        add_shell(mb, x, y, yaw, sc, mat)
    add_starfish(mb, -0.72, -0.30, 0.070, 0.4, "Starfish_Coral", rng)
    add_starfish(mb, 0.52, -0.74, 0.058, 1.9, "Starfish_Rose", rng)
    obj = mb.build("Seabed_Decor", coll)
    obj["part"] = "pebbles, boulders, shells, starfish"
    return obj


# =========================================================================== treasure chest
def chest_frame_matrix():
    (ox, oy, oz), _ax, _ay = spec.chest_frame()
    return (Matrix.Translation(Vector((ox, oy, oz))) @ Matrix.Rotation(spec.CHEST_YAW_DEG * D2R, 4, "Z")
            @ Matrix.Scale(spec.CHEST_SCALE, 4))


def build_chest(treasure_c, coins_c):
    (ox, oy, oz), _ax, _ay = spec.chest_frame()
    D, W, H = spec.CHEST_D, spec.CHEST_W, spec.CHEST_BODY_H
    root = bpy.data.objects.new("Chest_Root", None)
    root.empty_display_type = "CUBE"
    root.empty_display_size = 0.12
    treasure_c.objects.link(root)
    root.location = (ox, oy, oz)
    root.rotation_euler = (0.0, 0.0, spec.CHEST_YAW_DEG * D2R)
    root.scale = (spec.CHEST_SCALE,) * 3

    # ---- base body
    mb = MB()
    t = 0.020
    fx, bx, sy = D / 2 - t / 2, -D / 2 + t / 2, W / 2 - t / 2
    mb.box((fx, 0, H / 2), (t, W, H), "Chest_Wood")
    mb.box((bx, 0, H / 2), (t, W, H), "Chest_WoodDark")
    mb.box((0, sy, H / 2), (D - 2 * t, t, H), "Chest_Wood")
    mb.box((0, -sy, H / 2), (D - 2 * t, t, H), "Chest_Wood")
    mb.box((0, 0, 0.014), (D - 0.012, W - 0.012, 0.026), "Chest_WoodDark")
    mb.box((0, 0, 0.040), (D - 2 * t - 0.004, W - 2 * t - 0.004, 0.014), "Chest_WoodDark")
    for zz in (0.040, 0.078, 0.116):
        c = "Chest_Red" if zz == 0.078 else "Chest_WoodDark"
        mb.box((D / 2 + 0.004, 0, zz), (0.009, W + 0.006, 0.028), c)
        mb.box((0, W / 2 + 0.004, zz), (D - 0.006, 0.009, 0.028), c)
        mb.box((0, -W / 2 - 0.004, zz), (D - 0.006, 0.009, 0.028), c)
        mb.box((-D / 2 - 0.002, 0, zz), (0.007, W - 0.02, 0.028), "Chest_Wood")
    for sx in (-1, 1):
        for sy2 in (-1, 1):
            mb.box((sx * (D / 2 - 0.011), sy2 * (W / 2 - 0.011), H / 2 + 0.002), (0.030, 0.030, H + 0.006), "Chest_WoodDark")
            mb.box((sx * (D / 2 - 0.035), sy2 * (W / 2 - 0.035), -0.010), (0.044, 0.044, 0.022), "Chest_WoodDark")
    base = mb.build("Chest_Base", treasure_c, parent=root)
    base["part"] = "open treasure chest body"

    # ---- arched lid (geometry in hinge-local closed coordinates; object rotated open)
    mb = MB()
    R, HA, L, th, segs = spec.CHEST_LID_R, 0.090, spec.CHEST_LID_LEN, 0.018, 6
    ycs = [-L / 2, 0.0, L / 2]
    def lid_pt(phi, r_off, y, inner=False):
        r = R + r_off
        xr = r - R * math.cos(phi) if False else (R - (R + r_off) * math.cos(phi)) if False else 0.0
        return None
    # explicit arc: outer surface (x = R + (R+off)*cos(phi) shifted so phi=pi -> x=0; z=(HA+off)*sin(phi))
    def outer_pt(k, ci, off=0.0):
        phi = math.pi * (1.0 - k / segs)
        y = ycs[ci]
        return Vector((R + (R + off) * math.cos(phi), y, (HA + off) * math.sin(phi)))
    def inner_pt(k, ci):
        phi = math.pi * (1.0 - k / segs)
        y = ycs[ci]
        return Vector((R + (R - th) * math.cos(phi), y, (HA - th) * math.sin(phi)))
    for k in range(segs):
        for ci in range(2):
            mat_h = "Chest_Wood" if (k + ci) % 2 == 0 else "Chest_WoodDark"
            mb.quad(outer_pt(k, ci), outer_pt(k, ci + 1), outer_pt(k + 1, ci + 1), outer_pt(k + 1, ci), mat_h)
            mb.quad(inner_pt(k, ci), inner_pt(k + 1, ci), inner_pt(k + 1, ci + 1), inner_pt(k, ci + 1), "Chest_Red")
    # end caps (y = -L/2 and +L/2)
    for ci, rev in ((0, True), (2, False)):
        for k in range(segs):
            o0, o1, i0, i1 = outer_pt(k, ci), outer_pt(k + 1, ci), inner_pt(k, ci), inner_pt(k + 1, ci)
            if rev:
                mb.quad(o0, o1, i1, i0, "Chest_WoodDark")
            else:
                mb.quad(o0, i0, i1, o1, "Chest_WoodDark")
    # rims at phi=pi (back) and phi=0 (front lip)
    for ci in range(2):
        mb.quad(outer_pt(segs, ci), inner_pt(segs, ci), inner_pt(segs, ci + 1), outer_pt(segs, ci + 1), "Gold_Trim")
        mb.quad(outer_pt(0, ci), outer_pt(0, ci + 1), inner_pt(0, ci + 1), inner_pt(0, ci), "Metal_Iron")
    # three metal bands following the arch
    for yb, bw, mat_b in ((0.0, 0.034, "Gold_Trim"), (-0.098, 0.028, "Metal_Iron"), (0.098, 0.028, "Metal_Iron")):
        off, bw2 = 0.006, bw / 2
        for k in range(segs):
            a0 = outer_pt(k, 0, off) + Vector((0, yb, 0))
            a1 = outer_pt(k + 1, 0, off) + Vector((0, yb, 0))
            b0 = a0 + Vector((0, bw2, 0))
            b1 = a1 + Vector((0, bw2, 0))
            c0 = a0 - Vector((0, bw2, 0))
            c1 = a1 - Vector((0, bw2, 0))
            mb.quad(c0, b0, b1, c1, mat_b)
            # side lips of the band
            mb.quad(c0, c1, outer_pt(k + 1, 0) + Vector((0, yb - bw2, 0)), outer_pt(k, 0) + Vector((0, yb - bw2, 0)), mat_b)
            mb.quad(b0, outer_pt(k, 0) + Vector((0, yb + bw2, 0)), outer_pt(k + 1, 0) + Vector((0, yb + bw2, 0)), b1, mat_b)
    # hasp hanging from the front lip
    mb.box((2 * R + 0.004, 0.0, -0.040), (0.016, 0.050, 0.070), "Gold_Trim")
    mb.box((2 * R + 0.012, 0.0, -0.052), (0.008, 0.016, 0.028), "Metal_DarkIron")
    lid = mb.build("Chest_Lid", treasure_c, parent=root)
    lid.location = (-D / 2 + 0.004, 0.0, H + 0.004)
    lid.rotation_euler = (0.0, -spec.CHEST_LID_OPEN_DEG * D2R, 0.0)
    lid["part"] = "arched lid, hinged open"

    # ---- lock, bands, brackets, handles
    mb = MB()
    mb.box((D / 2 + 0.009, 0.0, H - 0.046), (0.018, 0.060, 0.074), "Gold_Trim")
    mb.box((D / 2 + 0.019, 0.0, H - 0.040), (0.006, 0.014, 0.024), "Metal_DarkIron")
    mb.tri((D / 2 + 0.023, -0.007, H - 0.048), (D / 2 + 0.023, 0.007, H - 0.048), (D / 2 + 0.023, 0.0, H - 0.060), "Metal_DarkIron")
    for sx in (D / 2 + 0.005, -D / 2 - 0.003):
        for sy2 in (-W / 2 - 0.004, W / 2 + 0.004):
            mb.box((sx, sy2, 0.020), (0.014, 0.036, 0.040), "Gold_Trim")
            mb.box((sx, sy2, H - 0.006), (0.018, 0.050, 0.016), "Gold_Trim")
    for sy2 in (-W / 2 - 0.008, W / 2 + 0.008):
        mb.box((0.0, sy2, H - 0.048), (0.078, 0.012, 0.026), "Gold_Trim")
        for xx in (-0.045, 0.045):
            mb.box((xx, sy2, H - 0.048), (0.016, 0.016, 0.040), "Metal_Iron")
    for zz in (0.014, H - 0.006):
        mb.box((D / 2 + 0.008, 0.0, zz), (0.016, W - 0.05, 0.014), "Metal_Iron")
    # studs across the front band
    for yy in (-0.095, -0.048, 0.048, 0.095):
        mb.box((D / 2 + 0.011, yy, 0.078), (0.012, 0.018, 0.018), "Gold_Trim")
    trim = mb.build("Chest_Trim", treasure_c, parent=root)
    trim["part"] = "lock plate, gold brackets, handles, bands"

    # ---- overflowing gold heap inside the chest
    mb = MB()
    n = 10
    apex = Vector((-0.006, 0.004, H + 0.074))
    ring_specs = [(0.0, 0.072, 0.118, H - 0.010), (0.42, 0.070, 0.112, H + 0.030), (0.78, 0.044, 0.070, H + 0.056)]
    rings = []
    for li, (zf, rx, ry, z) in enumerate(ring_specs):
        ring = []
        for k in range(n):
            a = TWO_PI * k / n + li * 0.22
            jr = 0.90 + 0.20 * hash01(k * 1.7, li * 3.1)
            ring.append(Vector((-0.006 + rx * jr * math.cos(a), 0.004 + ry * jr * math.sin(a), z + 0.008 * (hash01(k * 2.9, li) - 0.5))))
        rings.append(ring)
    for li in range(len(rings) - 1):
        for k in range(n):
            k2 = (k + 1) % n
            mb.quad(rings[li][k], rings[li][k2], rings[li + 1][k2], rings[li + 1][k], "Gold_Coin")
    for k in range(n):
        k2 = (k + 1) % n
        mb.tri(rings[-1][k], rings[-1][k2], apex, "Gold_Goblet")
    heap = mb.build("Chest_GoldHeap", treasure_c, parent=root)
    heap["part"] = "gold heap brimming inside the chest"

    # ---- coin instances (72 linked duplicates sharing one mesh datablock)
    coin_mb = MB()
    cs = spec.COIN_SIDES
    Rc, Tc = spec.COIN_RADIUS, spec.COIN_THICK
    zt = Tc * 0.5
    zb = -zt
    ri = Rc * 0.66
    zu = zt + 0.0014
    ring_b = [Vector((Rc * math.cos(TWO_PI * k / cs), Rc * math.sin(TWO_PI * k / cs), zb)) for k in range(cs)]
    ring_t = [Vector((Rc * math.cos(TWO_PI * k / cs), Rc * math.sin(TWO_PI * k / cs), zt)) for k in range(cs)]
    ring_i = [Vector((ri * math.cos(TWO_PI * k / cs), ri * math.sin(TWO_PI * k / cs), zu)) for k in range(cs)]
    for k in range(cs):
        k2 = (k + 1) % cs
        coin_mb.quad(ring_b[k], ring_b[k2], ring_t[k2], ring_t[k], "Gold_Coin")      # edge
        coin_mb.quad(ring_t[k], ring_t[k2], ring_i[k2], ring_i[k], "Gold_Goblet")    # raised rim ring
        coin_mb.tri(Vector((0, 0, zb)), ring_b[k2], ring_b[k], "Gold_Coin")          # underside
        coin_mb.tri(Vector((0, 0, zu + 0.0008)), ring_i[k], ring_i[k2], "Gold_Coin") # stamped face
    coin_objs = []
    layout = spec.coin_layout()
    coin_mesh = None
    for i, (x, y, z, rx, ry, rz, grp) in enumerate(layout):
        name = f"Coin_{i + 1:02d}"
        if coin_mesh is None:
            cobj = coin_mb.build(name, coins_c, mesh_name="Coin_SourceMesh")
            coin_mesh = cobj.data
        else:
            cobj = bpy.data.objects.new(name, coin_mesh)
            coins_c.objects.link(cobj)
        cobj.location = (x, y, z)
        cobj.rotation_mode = "XYZ"
        cobj.rotation_euler = (rx * D2R, ry * D2R, rz * D2R)
        cobj["group"] = grp
        coin_objs.append(cobj)

    # ---- gems (one mesh, four gem materials) + spilled goblet
    mb = MB()
    cm = chest_frame_matrix()
    def gem_world(p):
        return cm @ Vector(p)
    gem_specs = [
        (gem_world((0.020, 0.048, H + 0.050)), 0.026, "Gem_Ruby", (0.3, 0.2)),
        (gem_world((-0.012, -0.055, H + 0.058)), 0.024, "Gem_Emerald", (0.1, 0.5)),
        (gem_world((0.036, -0.004, H + 0.062)), 0.027, "Gem_Sapphire", (0.5, 0.1)),
        ((0.255, -0.495, spec.sand_height(0.255, -0.495) + 0.016), 0.022, "Gem_Amethyst", (0.2, 0.4)),
        ((0.342, -0.600, spec.sand_height(0.342, -0.600) + 0.017), 0.023, "Gem_Ruby", (0.6, 0.1)),
        ((0.372, -0.512, spec.sand_height(0.372, -0.512) + 0.018), 0.022, "Gem_Emerald", (0.1, 0.7)),
        ((0.225, -0.592, spec.sand_height(0.225, -0.592) + 0.016), 0.021, "Gem_Sapphire", (0.4, 0.3)),
    ]
    for (p, r, mat, (tilt_x, tilt_y)) in gem_specs:
        rot = Euler((tilt_x, tilt_y, 0.4), "XYZ").to_matrix()
        mb.octa(p, (r, r * 0.92, r * 1.20), mat, rot=rot)
    gems = mb.build("Treasure_Gems", treasure_c)
    gems["part"] = "cut gems in the chest heap and on the spill dune"

    gmb = MB()
    sides = 6
    rings_g = [(0.034, 0.000), (0.014, 0.012), (0.012, 0.046), (0.022, 0.058), (0.036, 0.078), (0.047, 0.104), (0.048, 0.122)]
    for r, z in rings_g:
        pass
    def gring(r, z, off=0.0):
        return [Vector((r * math.cos(TWO_PI * k / sides + off), r * math.sin(TWO_PI * k / sides + off), z)) for k in range(sides)]
    g_rings = [gring(r, z) for r, z in rings_g]
    g_mats = ["Gold_Goblet", "Gold_Coin", "Gold_Goblet", "Gold_Coin", "Gold_Goblet", "Gold_Goblet"]
    for ri_ in range(len(g_rings) - 1):
        a, b = g_rings[ri_], g_rings[ri_ + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            gmb.quad(a[k], a[k2], b[k2], b[k], g_mats[ri_])
    # rim, inner cup, closed bottom & base
    rim_o, rim_i = g_rings[-1], gring(0.041, 0.122, 0.0)
    cup1, cup2 = gring(0.036, 0.096, 0.0), gring(0.016, 0.080, 0.0)
    for k in range(sides):
        k2 = (k + 1) % sides
        gmb.quad(rim_o[k], rim_o[k2], rim_i[k2], rim_i[k], "Gold_Goblet")
        gmb.quad(rim_i[k], rim_i[k2], cup1[k2], cup1[k], "Gold_Coin")
        gmb.quad(cup1[k], cup1[k2], cup2[k2], cup2[k], "Gold_Coin")
    for k in range(1, sides - 1):
        gmb.tri(Vector((0, 0, 0.0)), g_rings[0][k + 1], g_rings[0][k], "Gold_Goblet")
        gmb.tri(Vector((0, 0, 0.078)), cup2[k], cup2[k + 1], "Gold_Coin")
    gob_x, gob_y = 0.43, -0.625
    gob = gmb.build("Treasure_Goblet", treasure_c, location=(gob_x, gob_y, spec.sand_height(gob_x, gob_y) + 0.030),
                    rotation_euler=(78 * D2R, 10 * D2R, -35 * D2R))
    gob["part"] = "gold goblet tipped onto the sand"

    return root, base, lid, trim, heap, coin_objs, gems, gob


# =========================================================================== coral clusters
def add_limb(mb, p0, p1, r0, r1, mat_lo, mat_hi, frac=0.42, sides=5, cap=True):
    p0, p1 = Vector(p0), Vector(p1)
    pm = p0.lerp(p1, 1.0 - frac)
    rm = r0 + (r1 - r0) * (1.0 - frac)
    mb.prism(p0, pm, r0, rm, sides, mat_lo, cap0=False, cap1=False)
    mb.prism(pm, p1, rm, r1, sides, mat_hi, cap0=False, cap1=cap, mat1=mat_hi)


def add_octo_nub(mb, c, r, mat):
    mb.octa(c, (r * 1.15, r * 1.15, r * 1.25), mat)


def coral_branch(mb, main, tip, rng, sc=1.0):
    # trunk
    top = Vector((0.018 * sc, 0.006 * sc, 0.118 * sc))
    add_limb(mb, Vector((0, 0, -0.02 * sc)), top, 0.042 * sc, 0.030 * sc, main, main, frac=0.2, sides=6)
    add_octo_nub(mb, Vector((0.012 * sc, 0.0, 0.078 * sc)), 0.034 * sc, main)
    prim = [
        (Vector((0.018, 0.004, 0.102)), (0.62, 0.16, 0.77), 0.135),
        (Vector((0.004, 0.012, 0.086)), (-0.44, 0.40, 0.80), 0.128),
        (Vector((0.022, -0.008, 0.078)), (-0.08, -0.66, 0.74), 0.112),
    ]
    rng_l = random.Random(rng.randint(0, 1 << 30))
    for bi, (base, d, ln) in enumerate(prim):
        d = Vector(d).normalized()
        b = Vector(base) * sc
        p1 = b + d * (ln * sc * rng_l.uniform(0.94, 1.08))
        add_limb(mb, b, p1, 0.029 * sc, 0.021 * sc, main, main, frac=0.30, sides=5, cap=False)
        # two secondaries fanning from the primary tip
        axis = d.cross(Vector((0.3, 0.1, 1.0))).normalized()
        for sgn in (1, -1):
            rot = Matrix.Rotation(math.radians(sgn * rng_l.uniform(30, 46)), 3, axis)
            d2 = (rot @ d).normalized()
            d2 = (d2 + Vector((rng_l.uniform(-0.18, 0.18), rng_l.uniform(-0.18, 0.18), 0.22))).normalized()
            p2 = p1 + d2 * (rng_l.uniform(0.078, 0.108) * sc)
            add_limb(mb, p1 - d * 0.012 * sc, p2, 0.019 * sc, 0.010 * sc, main, tip, frac=0.46, sides=5, cap=True)
            add_octo_nub(mb, p2, 0.0115 * sc, tip)
        # small side bud on the primary
        axis2 = d.cross(Vector((0.0, 1.0, 0.2))).normalized()
        d3 = (Matrix.Rotation(math.radians(rng_l.uniform(38, 58)), 3, axis2) @ d).normalized()
        pb = b.lerp(p1, 0.55)
        add_limb(mb, pb, pb + d3 * 0.062 * sc, 0.014 * sc, 0.008 * sc, main, tip, frac=0.45, sides=4, cap=True)


def coral_brain(mb, main, groove, rng, sc=1.0):
    sides = 10
    R, Hh = 0.132 * sc, 0.100 * sc
    lv = [(0.0, 0.95), (0.24, 1.02), (0.52, 0.95), (0.80, 0.72), (0.97, 0.36)]
    rings = []
    for li, (zf, rf) in enumerate(lv):
        ring = []
        for k in range(sides):
            a = TWO_PI * k / sides + li * 0.31
            ridge = 1.0 + (0.065 if k % 2 == 0 else -0.065) + rng.uniform(-0.035, 0.035)
            rad = R * rf * ridge
            z = zf * Hh + (rng.uniform(-0.006, 0.006) * sc if li > 0 else 0.0)
            ring.append(Vector((rad * math.cos(a), rad * 0.93 * math.sin(a), z)))
        rings.append(ring)
    for li in range(len(lv) - 1):
        for k in range(sides):
            k2 = (k + 1) % sides
            mat = groove if (k + li) % 2 == 0 else main
            mb.quad(rings[li][k], rings[li][k2], rings[li + 1][k2], rings[li + 1][k], mat)
    apex = Vector((0.004 * sc, 0.0, Hh * 1.03))
    for k in range(sides):
        k2 = (k + 1) % sides
        mb.tri(rings[-1][k], rings[-1][k2], apex, main if k % 2 else groove)
    c0 = Vector((0, 0, -0.004))
    for k in range(sides):
        k2 = (k + 1) % sides
        mb.tri(c0, rings[0][k2], rings[0][k], groove)


def coral_tubes(mb, main, rim, rng, sc=1.0):
    tubes = [
        ((0.000, 0.018), 0.250, 0.040, 0.053, (0.010, 0.006)),
        ((-0.070, 0.010), 0.176, 0.032, 0.044, (-0.022, 0.004)),
        ((0.070, -0.022), 0.198, 0.035, 0.046, (0.028, -0.006)),
        ((0.012, -0.078), 0.136, 0.028, 0.038, (0.008, -0.020)),
        ((-0.052, -0.062), 0.104, 0.026, 0.034, (-0.012, -0.016)),
        ((0.058, 0.066), 0.086, 0.022, 0.030, (0.014, 0.018)),
    ]
    sides = 6
    for (bx, by), h, r0, r1, lean in tubes:
        h *= sc * rng.uniform(0.92, 1.08)
        r0 *= sc
        r1 *= sc
        b = Vector((bx * sc, by * sc, -0.016 * sc))
        t = Vector(((bx + lean[0]) * sc, (by + lean[1]) * sc, h * 0.98))
        d = (t - b).normalized()
        th = r1 * 0.25
        # basis around the leaning axis
        ref = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((1, 0, 0))
        e1 = d.cross(ref).normalized()
        e2 = d.cross(e1).normalized()
        def ringp(center, r, off=0.0, basis_shift=False):
            pts = []
            for k in range(sides):
                a = TWO_PI * k / sides + off
                pts.append(center + (math.cos(a) * e1 + math.sin(a) * e2) * r)
            return pts
        rb = ringp(b, r0, 0.2)
        rt = ringp(t, r1, 0.32)
        ri = ringp(t, max(r1 - th * 2.2, 0.006 * sc), 0.32)
        rl = ringp(t - d * (h * 0.55), max(r1 - th * 2.5, 0.005 * sc), 0.32)
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.quad(rb[k], rb[k2], rt[k2], rt[k], main)          # outer wall
            mb.quad(rt[k], rt[k2], ri[k2], ri[k], rim)           # lip
            mb.quad(ri[k], ri[k2], rl[k2], rl[k], rim)           # inner wall
        center = t - d * (h * 0.60)
        for k in range(1, sides - 1):
            mb.tri(center, rl[k], rl[k + 1], "Coral_TubeInside")


def coral_fan(mb, main, tip, rng, sc=1.0):
    rng_l = random.Random(rng.randint(0, 1 << 30))
    # short trunk
    add_limb(mb, Vector((0, 0, -0.02)), Vector((0.0, 0.0, 0.070 * sc)), 0.028 * sc, 0.020 * sc, main, main, frac=0.25, sides=5, cap=True)
    hub = Vector((0.0, 0.0, 0.066 * sc))

    def blade(origin, ang_deg, length, bend_deg, w0, segs=3, hi_frac=0.45):
        rows = []
        for s in range(segs + 1):
            f = s / segs
            ang = ang_deg + bend_deg * f * f
            ln = length * f
            cx = origin.x + math.sin(ang * D2R) * ln
            cz = origin.z + math.cos(ang * D2R) * ln
            cy = origin.y + 0.014 * math.sin(f * 3.6 + ang_deg * 0.2) * f
            w = w0 * (1.0 - 0.72 * f) + 0.0035
            px, pz = math.cos(ang * D2R), -math.sin(ang * D2R)  # perpendicular in XZ plane
            L = Vector((cx - px * w, cy + 0.004, cz - pz * w))
            C = Vector((cx, cy, cz))
            R = Vector((cx + px * w, cy + 0.004, cz + pz * w))
            rows.append((L, C, R))
        for s in range(segs):
            mat = main if (s / segs) < 1.0 - hi_frac else tip
            l0, c0, r0 = rows[s]
            l1, c1, r1 = rows[s + 1]
            mb.quad(l0, c0, c1, l1, mat)
            mb.quad(c0, r0, r1, c1, mat)
        l1, c1, r1 = rows[-1]
        prev = rows[-2]
        mb.tri(prev[1], l1, c1, tip)
        mb.tri(prev[1], c1, r1, tip)

    angles = [-74, -56, -38, -20, 0, 20, 38, 56, 74]
    lens = [0.225, 0.285, 0.330, 0.365, 0.390, 0.365, 0.330, 0.285, 0.225]
    for a, ln in zip(angles, lens):
        jl = ln * rng_l.uniform(0.92, 1.06) * sc
        bend = (8.0 if a > 0 else -8.0) * rng_l.uniform(0.6, 1.3) + a * 0.06
        blade(hub, a, jl, bend, 0.0155 * sc * rng_l.uniform(0.88, 1.12))
    # twigs
    for a, ln, bend in ((-48, 0.120, -20), (-10, 0.135, -16), (30, 0.125, 22), (62, 0.105, 18)):
        base = hub + Vector((math.sin(a * 0.8 * D2R) * 0.13 * sc, 0.006, math.cos(a * 0.8 * D2R) * 0.15 * sc))
        blade(base, a + (12 if a > 0 else -12), ln * sc, bend, 0.011 * sc, segs=2)


def build_corals(coll):
    objs = []
    for ci, cs in enumerate(spec.CORAL_CLUSTERS):
        rng = random.Random(1000 + ci * 37)
        mb = MB()
        main, tip = cs["palette"]
        if cs["kind"] == "branch":
            coral_branch(mb, main, tip, rng, cs["scale"])
        elif cs["kind"] == "brain":
            coral_brain(mb, main, tip, rng, cs["scale"])
        elif cs["kind"] == "tube":
            coral_tubes(mb, main, tip, rng, cs["scale"])
        elif cs["kind"] == "fan":
            coral_fan(mb, main, tip, rng, cs["scale"])
        x, y = cs["x"], cs["y"]
        z = spec.sand_height(x, y) - 0.014
        obj = mb.build(cs["name"], coll, location=(x, y, z), rotation_euler=(0.0, 0.0, cs["yaw"] * D2R))
        obj["cluster_kind"] = cs["kind"]
        obj["cluster_palette"] = f"{main}/{tip}"
        objs.append(obj)
    return objs


# =========================================================================== kelp strands
KELP_TINTS = {
    0: ("Kelp_Deep", "Kelp_Green", "Kelp_Lime"),
    1: ("Kelp_Deep", "Kelp_Teal", "Kelp_Lime"),
    2: ("Kelp_Teal", "Kelp_Green", "Kelp_Olive"),
}


def build_kelp_strands(coll):
    objs = []
    for idx, s in enumerate(spec.KELP_SPECS):
        mb = MB()
        H = s["h"]
        deep, mid, top = KELP_TINTS[s["tint"]]
        for bi, (lat, lean, hf, ph_deg, ws) in enumerate(s["blades"]):
            segs = 7 if bi == 0 else (6 if ws >= 0.84 else 5)
            ph = ph_deg * D2R
            maxw = 0.070 * (H / 0.85) * ws
            twist_max = (44.0 if bi == 0 else 34.0) * D2R
            rows = []
            for k in range(segs + 1):
                f = k / segs
                z = H * hf * f
                cx = lat * 0.6 + (0.055 * ws * math.sin(f * 2.3 + bi * 1.6 + ph) + lean * 1.3) * f
                cy = (lean * 0.9 + 0.050 * ws * math.sin(f * 3.1 + ph)) * f + 0.012 * f * f
                w = maxw * (0.36 + 0.64 * math.sin(min(1.0, 0.14 + f * 1.02) * math.pi * 0.72)) * (1.0 - 0.30 * f ** 3)
                tw = twist_max * math.sin(f * 2.5 + ph + bi) * (0.35 + 0.65 * f)
                fold = 0.014 * ws * math.sin(f * 4.6 + ph * 2.0 + bi)
                c = Vector((cx, cy + fold, z))
                ax = Vector((math.cos(tw), math.sin(tw), 0.0))
                L = c - ax * w
                R = c + ax * w
                C = Vector((cx, cy, z))
                rows.append((L, C, R))
            for k in range(segs):
                f = (k + 0.5) / segs
                mat = deep if f < 0.36 else (mid if f < 0.70 else top)
                l0, c0, r0 = rows[k]
                l1, c1, r1 = rows[k + 1]
                mb.quad(l0, c0, c1, l1, mat)
                mb.quad(c0, r0, r1, c1, mat)
            l1, c1, r1 = rows[-1]
            mb.tri(rows[-2][1], l1, c1, top)
            mb.tri(rows[-2][1], c1, r1, top)
        x, y = s["x"], s["y"]
        z = spec.sand_height(x, y) - 0.012
        obj = mb.build(s["name"], coll, location=(x, y, z))
        obj.rotation_mode = "XYZ"
        obj["strand_index"] = idx
        obj["height_m"] = H
        objs.append(obj)
    return objs


# =========================================================================== fish school
def build_fish(coll):
    mb = MB()
    xs = [-0.074, -0.050, -0.020, 0.012, 0.040, 0.058, 0.072]
    hs = [0.018, 0.036, 0.048, 0.044, 0.032, 0.018, 0.0]
    ws = [0.010, 0.021, 0.028, 0.025, 0.018, 0.010, 0.0]
    rings = []
    for x, h, w in zip(xs, hs, ws):
        if h <= 0.0:
            rings.append(None)
            continue
        rings.append([Vector((x, 0.0, h)), Vector((x, 0.78 * w, 0.50 * h)), Vector((x, 0.92 * w, -0.30 * h)),
                      Vector((x, 0.0, -0.95 * h)), Vector((x, -0.92 * w, -0.30 * h)), Vector((x, -0.78 * w, 0.50 * h))])
    n = 6
    for ri in range(len(xs) - 2):
        a, b = rings[ri], rings[ri + 1]
        for k in range(n):
            k2 = (k + 1) % n
            mat_b = "Fish_Belly" if k in (2, 3) else "Fish_Body"
            mb.quad(a[k], a[k2], b[k2], b[k], mat_b)
    # nose cap
    nose = Vector((0.072, 0.0, 0.0))
    last = rings[-2]
    for k in range(n):
        k2 = (k + 1) % n
        mb.tri(last[k], last[k2], nose, "Fish_Body")
    # peduncle cap
    first = rings[0]
    for k in range(1, n - 1):
        mb.tri(first[0], first[k], first[k + 1], "Fish_Body")
    # forked tail fin
    pt, pb, pn = Vector((-0.070, 0.0, 0.016)), Vector((-0.070, 0.0, -0.016)), Vector((-0.100, 0.0, 0.0))
    t1, t2 = Vector((-0.132, 0.0, 0.050)), Vector((-0.132, 0.0, -0.050))
    mb.tri(pt, t1, pn, "Fish_Fin")
    mb.tri(pn, t2, pb, "Fish_Fin")
    mb.tri(pt, pn, pb, "Fish_Fin")
    # dorsal fin + rear dorsal
    d0, d1, dt = Vector((0.036, 0.0, 0.030)), Vector((-0.018, 0.0, 0.042)), Vector((-0.006, 0.0, 0.078))
    mb.tri(d0, d1, dt, "Fish_Fin")
    d2, d3 = Vector((-0.034, 0.0, 0.031)), Vector((-0.056, 0.0, 0.016))
    mb.quad(d2, d3, Vector((-0.050, 0.0, 0.044)), Vector((-0.028, 0.0, 0.056)), "Fish_Fin")
    # anal fin
    a0, a1, at = Vector((-0.018, 0.0, -0.040)), Vector((0.012, 0.0, -0.036)), Vector((-0.004, 0.0, -0.070))
    mb.tri(a0, a1, at, "Fish_Fin")
    # pectoral fins
    for sgn in (1, -1):
        p0 = Vector((0.022, sgn * 0.022, -0.006))
        p1 = Vector((0.002, sgn * 0.020, -0.012))
        p2 = Vector((-0.022, sgn * 0.056, -0.034))
        mb.tri(p0, p1, p2, "Fish_Fin")
    # eyes (little diamonds on each flank)
    for sgn in (1, -1):
        ex, ez = 0.046, 0.012
        w_at = 0.021 * 0.80
        ey = sgn * (w_at + 0.0025)
        e = [Vector((ex + 0.0065, ey, ez)), Vector((ex, ey, ez + 0.0065)), Vector((ex - 0.0065, ey, ez)), Vector((ex, ey, ez - 0.0065))]
        mb.quad(e[0], e[1], e[2], e[3], "Fish_Eye")

    fish_objs = []
    obj = None
    for j in range(spec.FISH_COUNT):
        name = spec.FISH_NAMES[j]
        if obj is None:
            obj = mb.build(name, coll, mesh_name="Fish_SourceMesh")
            fish_mesh = obj.data
        else:
            obj = bpy.data.objects.new(name, fish_mesh)
            coll.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        sc = spec.FISH_SCALES[j]
        obj.scale = (sc, sc, sc)
        obj["school_index"] = j
        fish_objs.append(obj)
    return fish_objs


# =========================================================================== FX: caustics, shafts, bubbles
def build_fx(coll):
    rng = random.Random(555)
    # ---- caustic web overlay, 8 mm above the sand (vertex z = sand_height + 0.008)
    mb = MB()
    def in_hex(x, y, margin=0.03):
        return all(x * nx + y * ny <= spec.HEX_INRADIUS - margin for nx, ny in spec.HEX_NORMALS)
    for fam, (ang_deg, n_lines) in enumerate(((-24.0, 7), (52.0, 7))):
        da = ang_deg * D2R
        dx, dy = math.cos(da), math.sin(da)
        nx_v, ny_v = -dy, dx
        for li in range(n_lines):
            off = -0.95 + 1.90 * li / (n_lines - 1) + (0.05 if fam else -0.04)
            phase = rng.uniform(0, TWO_PI)
            amp = 0.062 + 0.032 * rng.random()
            k1 = 6.0 + 1.2 * rng.random()
            hwid = 0.0062 + 0.0030 * rng.random()
            prev = None
            for s in range(-9, 10):
                t = s * 0.135
                wav = amp * math.sin(t * k1 + phase) + 0.022 * math.sin(t * 11.0 + phase * 1.7)
                lat = off + wav
                x = dx * t + nx_v * lat
                y = dy * t + ny_v * lat
                if not in_hex(x, y):
                    prev = None
                    continue
                # tangent/normal from the analytic wave derivative
                dw = amp * k1 * math.cos(t * k1 + phase) + 0.022 * 11.0 * math.cos(t * 11.0 + phase * 1.7)
                tx, ty = dx + nx_v * dw, dy + ny_v * dw
                tl = math.hypot(tx, ty)
                pxn, pyn = -ty / tl, tx / tl
                hw = hwid * (0.65 + 0.35 * math.sin(t * 4.0 + phase * 2.0) ** 2)
                lx, ly = x - pxn * hw, y - pyn * hw
                rx, ry = x + pxn * hw, y + pyn * hw
                # every vertex floats exactly 8 mm above the analytic sand surface below it
                L = Vector((lx, ly, spec.sand_height(lx, ly) + 0.008))
                R = Vector((rx, ry, spec.sand_height(rx, ry) + 0.008))
                if prev is not None:
                    mb.quad(prev[0], prev[1], R, L, "FX_CausticGlow")
                prev = (L, R)
    caustic = mb.build("FX_CausticVeil", coll)
    caustic.visible_shadow = False
    caustic["part"] = "emissive caustic web 8 mm above sand (GLB caustic approximation)"

    # ---- light shafts (crossed translucent emissive ribbons)
    shafts = []
    shaft_defs = [
        # base x, y, top z, width, lean x, lean y, yaw, phase
        (-0.56, 0.26, 1.04, 0.085, -0.14, 0.07, 18.0, 0.3),
        (-0.24, 0.46, 0.98, 0.070, -0.12, 0.06, -32.0, 1.1),
        (0.24, 0.40, 1.06, 0.090, -0.15, 0.07, 46.0, 2.0),
        (0.68, 0.30, 0.96, 0.070, -0.12, 0.06, 8.0, 2.9),
        (-0.82, -0.02, 1.00, 0.075, -0.13, 0.06, -58.0, 3.7),
    ]
    for i, (bx, by, zt, wmax, lx, ly, yaw_deg, ph) in enumerate(shaft_defs):
        mb = MB()
        zb = spec.sand_height(bx, by) + 0.10
        rows = 4
        yaw = yaw_deg * D2R
        for plane in range(2):
            pa = yaw + plane * math.pi / 2.0
            ux, uy = math.cos(pa), math.sin(pa)
            grid = []
            for r in range(rows + 1):
                f = r / rows
                cx = bx + lx * f + 0.03 * math.sin(f * 5.0 + ph)
                cy = by + ly * f + 0.03 * math.cos(f * 4.2 + ph)
                cz = zb + (zt - zb) * f
                half = wmax * (0.35 + 0.65 * f) * (0.86 + 0.14 * math.sin(f * 9.0 + ph + plane))
                grid.append((Vector((cx - ux * half, cy - uy * half, cz)), Vector((cx + ux * half, cy + uy * half, cz))))
            for r in range(rows):
                mb.quad(grid[r][0], grid[r][1], grid[r + 1][1], grid[r + 1][0], "FX_Shaft")
        sob = mb.build(f"FX_LightShaft_{i + 1:02d}", coll)
        sob.visible_shadow = False
        shafts.append(sob)

    # ---- bubbles (small transparent octahedra near the wreck)
    mb = MB()
    bub = [(0.33, -0.36, 0.55, 0.024), (0.36, -0.33, 0.68, 0.018), (0.30, -0.39, 0.82, 0.028), (0.39, -0.31, 0.94, 0.014),
           (-0.16, -0.24, 0.42, 0.020), (-0.19, -0.21, 0.58, 0.026), (-0.13, -0.27, 0.74, 0.016), (-0.42, 0.24, 0.50, 0.022),
           (0.62, 0.34, 0.44, 0.018), (-0.05, 0.44, 0.62, 0.020)]
    for x, y, z, r in bub:
        mb.octa((x, y, z), (r, r, r * 1.08), "FX_Bubble")
    bubbles = mb.build("FX_Bubbles", coll)
    bubbles.visible_shadow = False
    bubbles["part"] = "rising bubbles"
    return caustic, shafts, bubbles


# =========================================================================== studio: world, haze, single light, cameras
WORLD_STOPS = [(0.00, "#020A14"), (0.26, "#041C2B"), (0.46, "#083848"), (0.64, "#0E5E73"), (0.82, "#17879B"), (1.00, "#38C2CC")]


def build_world():
    world = bpy.data.worlds.new("Ocean_World")
    bpy.context.scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (620, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (400, 0)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-760, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-580, 0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-400, 0)
    mr.clamp = True
    mr.inputs["From Min"].default_value = -0.85
    mr.inputs["From Max"].default_value = 0.95
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-170, 0)
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = WORLD_STOPS[0][0]
    cr.elements[0].color = spec.hex_to_linear_rgba(WORLD_STOPS[0][1])
    cr.elements[1].position = WORLD_STOPS[-1][0]
    cr.elements[1].color = spec.hex_to_linear_rgba(WORLD_STOPS[-1][1])
    for pos, hexc in WORLD_STOPS[1:-1]:
        el = cr.elements.new(pos)
        el.color = spec.hex_to_linear_rgba(hexc)
    bg.inputs["Strength"].default_value = 0.50
    # camera rays see a brighter teal water column; the same gradient still lights the scene at 0.50
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    bg_cam.location = (400, -180)
    bg_cam.inputs["Strength"].default_value = 1.35
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (580, -40)
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (360, 200)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(ramp.outputs["Color"], bg_cam.inputs["Color"])
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(bg.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    out.location = (800, 0)
    world["gradient_stops"] = [hexc for _, hexc in WORLD_STOPS]
    world["ambient_strength"] = 0.50
    world["backdrop_strength"] = 1.35
    return world


def build_volume(studio_c):
    mesh = bpy.data.meshes.new("Ocean_Volume_Mesh")
    hx, hy, z0, z1 = 6.5, 6.5, -0.8, 6.2
    verts = [(-hx, -hy, z0), (hx, -hy, z0), (hx, hy, z0), (-hx, hy, z0),
             (-hx, -hy, z1), (hx, -hy, z1), (hx, hy, z1), (-hx, hy, z1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mat = bpy.data.materials.new("Ocean_Haze")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (260, 0)
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.location = (0, 0)
    vol.inputs["Color"].default_value = spec.hex_to_linear_rgba("#A9E4EE")
    vol.inputs["Density"].default_value = 0.0085
    vol.inputs["Anisotropy"].default_value = 0.42
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("Ocean_Volume", mesh)
    studio_c.objects.link(obj)
    obj.hide_select = True
    obj["purpose"] = "render-only volumetric scatter haze (not exported)"
    return obj


def build_light(studio_c):
    ld = bpy.data.lights.new("Caustic_Light", type="SPOT")
    ld.energy = 2560.0
    ld.spot_size = math.radians(64.0)
    ld.spot_blend = 0.42
    ld.color = (1.0, 1.0, 1.0)
    ld.shadow_soft_size = 0.03
    ob = bpy.data.objects.new("Caustic_Light", ld)
    studio_c.objects.link(ob)
    ob.location = (0.88, -1.05, 3.40)
    target = Vector((0.00, 0.03, 0.12))
    ob.rotation_mode = "XYZ"
    ob.rotation_euler = (target - Vector(ob.location)).to_track_quat("-Z", "Y").to_euler()

    ld.use_nodes = True
    nt = ld.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputLight")
    out.location = (760, 0)
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (540, 0)
    em.inputs["Strength"].default_value = 1.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-820, 0)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-620, 0)
    mp.vector_type = "POINT"
    mp.inputs["Scale"].default_value = (1.0, 1.0, 0.62)
    mp.inputs["Rotation"].default_value = (0.35, 0.25, 0.0)
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.location = (-380, 100)
    n1.noise_dimensions = "3D"
    n1.inputs["Scale"].default_value = 1.55
    n1.inputs["Detail"].default_value = 2.6
    n1.inputs["Roughness"].default_value = 0.52
    n1.inputs["Distortion"].default_value = 1.35
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.location = (-380, -180)
    n2.noise_dimensions = "3D"
    n2.inputs["Scale"].default_value = 4.3
    n2.inputs["Detail"].default_value = 1.6
    n2.inputs["Roughness"].default_value = 0.45
    n2.inputs["Distortion"].default_value = 2.1
    m1 = nt.nodes.new("ShaderNodeMath")
    m1.location = (-140, 100)
    m1.operation = "MULTIPLY"
    m1.inputs[1].default_value = 0.58
    m2 = nt.nodes.new("ShaderNodeMath")
    m2.location = (-140, -180)
    m2.operation = "MULTIPLY"
    m2.inputs[1].default_value = 0.42
    add = nt.nodes.new("ShaderNodeMath")
    add.location = (40, -40)
    add.operation = "ADD"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (220, -40)
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    stops = [(0.30, "#2E7A92"), (0.43, "#8FD9E4"), (0.55, "#FFEFD2"), (0.72, "#FFF8E6")]
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = spec.hex_to_linear_rgba(stops[0][1])
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = spec.hex_to_linear_rgba(stops[-1][1])
    for pos, hexc in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = spec.hex_to_linear_rgba(hexc)
    nt.links.new(tc.outputs["Normal"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], n1.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], n2.inputs["Vector"])
    nt.links.new(n1.outputs["Fac"], m1.inputs[0])
    nt.links.new(n2.outputs["Fac"], m2.inputs[0])
    nt.links.new(m1.outputs[0], add.inputs[0])
    nt.links.new(m2.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    ob["purpose"] = "single caustic-style spot light; noise gobo drives colour/strength"
    return ob


def fit_camera(cam_obj, direction, target, lens, points, margin=0.90, aspect=1.6, sensor=36.0, crop=1.0):
    d = Vector(direction).normalized()
    f = -d
    r = f.cross(Vector((0, 0, 1))).normalized()
    u = r.cross(f).normalized()
    tan_h = (sensor * 0.5) / lens
    tan_v = tan_h / aspect
    t = Vector(target)
    dist = 0.0
    worst = None
    for p in points:
        q = Vector(p) - t
        x, y, z = q.dot(r), q.dot(u), q.dot(f)
        need = max(abs(x) / (margin * tan_h) - z, abs(y) / (margin * tan_v) - z)
        if need > dist:
            dist = need
            worst = p
    dist = max(dist * 1.02 * crop, 0.7)
    cam_obj.location = t + d * dist
    cam_obj.rotation_mode = "XYZ"
    cam_obj.rotation_euler = f.to_track_quat("-Z", "Y").to_euler()
    cam_obj.data.lens = lens
    cam_obj.data.sensor_width = sensor
    cam_obj.data.sensor_fit = "HORIZONTAL"
    return dist, worst


def hero_fit_points():
    pts = []
    for cx, cy in spec.hex_corners():
        pts += [(cx, cy, 0.0), (cx, cy, spec.SLAB_BOTTOM_Z)]
    for s in spec.KELP_SPECS:
        z = spec.sand_height(s["x"], s["y"]) + s["h"] + 0.06
        for dx in (-0.10, 0.10):
            for dy in (-0.06, 0.06):
                pts.append((s["x"] + dx, s["y"] + dy, z))
    # wreck extremes
    for p in ((0.50, 0.0, 0.13), (0.80, 0.0, 0.27), (-0.66, 0.0, 0.14), (-0.66, 0.10, 0.14), (0.10, 0.02, 0.66), (0.11, 0.02, 0.64)):
        pts.append(spec.wreck_world(p))
    # fish loop envelope
    for k in range(24):
        u = k / 24.0
        x, y, z = spec.fish_path(u)
        pts += [(x, y, z + 0.08), (x, y, z - 0.08)]
    # coins / chest
    (ox, oy, oz), ax, ay = spec.chest_frame()
    for dx in (-0.16, 0.16):
        for dy in (-0.16, 0.16):
            pts.append((ox + ax[0] * dx + ay[0] * dy, oy + ax[1] * dx + ay[1] * dy, oz + 0.36))
    for k in range(10):
        a = TWO_PI * k / 10
        x, y = spec.COIN_DUNE["cx"] + 0.24 * math.cos(a), spec.COIN_DUNE["cy"] + 0.18 * math.sin(a)
        pts.append((x, y, spec.sand_height(x, y) + 0.02))
    return pts


def build_cameras(studio_c, diorama_c):
    scene = bpy.context.scene
    cams = {}

    def add_cam(name, lens, res, frame, exposure, direction=None, target=None, ortho=None, points=None, margin=0.90):
        cd = bpy.data.cameras.new(name)
        if ortho is not None:
            cd.type = "ORTHO"
            cd.ortho_scale = ortho
        cd.clip_start = 0.05
        cd.clip_end = 60.0
        co = bpy.data.objects.new(name, cd)
        studio_c.objects.link(co)
        co["res_x"], co["res_y"] = res
        co["frame"] = frame
        co["exposure"] = exposure
        if ortho is not None:
            co.location = (0.0, 0.0, 5.5)
            co.rotation_euler = (0.0, 0.0, 0.0)
            info = {"distance": 5.5, "ortho_scale": ortho}
        else:
            dist, worst = fit_camera(co, direction, target, lens, points, margin=margin, crop=0.945 if name == "Cam_Hero" else 1.0)
            info = {"distance": round(dist, 4), "worst_point": [round(v, 4) for v in worst] if worst else None}
        co["camera_info"] = info
        cams[name] = {"location": [round(v, 5) for v in co.location], "rotation_euler": [round(v, 6) for v in co.rotation_euler],
                      "lens": lens, "ortho_scale": ortho, "res": list(res), "frame": frame, "exposure": exposure, **info}
        return co

    hero_dir = (0.38, -1.0, 0.44)
    add_cam("Cam_Hero", 80.0, (1600, 1000), 1, 0.02, direction=hero_dir, target=(0.02, 0.0, 0.32),
            points=hero_fit_points(), margin=0.96)

    # detail: chest, coin spill, broken stern & gap
    detail_pts = []
    (ox, oy, oz), ax, ay = spec.chest_frame()
    for dx in (-0.15, 0.20):
        for dy in (-0.18, 0.18):
            for dz in (0.0, 0.34):
                detail_pts.append((ox + ax[0] * dx + ay[0] * dy, oy + ax[1] * dx + ay[1] * dy, oz + dz))
    for k in range(12):
        a = TWO_PI * k / 12
        x, y = spec.COIN_DUNE["cx"] + 0.22 * math.cos(a), spec.COIN_DUNE["cy"] + 0.16 * math.sin(a)
        detail_pts.append((x, y, spec.sand_height(x, y)))
    for p in ((-0.50, 0.0, 0.20), (-0.36, 0.0, 0.30), (-0.66, 0.0, 0.32), (-0.50, 0.0, 0.42), (0.10, 0.02, 0.66), (0.35, 0.12, 0.40)):
        detail_pts.append(spec.wreck_world(p))
    detail_pts += [(0.10, -0.88, 0.12), (0.99, -0.24, 0.16), (0.10, -0.84, 0.0)]
    add_cam("Cam_Detail", 58.0, (1600, 1000), 1, 0.02, direction=(0.50, -1.0, 0.44), target=(0.37, -0.27, 0.22),
            points=detail_pts, margin=0.94)

    add_cam("Cam_Top", 50.0, (1600, 1000), 1, -0.30, ortho=3.72)

    caustic_pts = hero_fit_points()
    add_cam("Cam_Caustics", 45.0, (1600, 1000), 12, -0.08, direction=(0.30, -0.74, 1.00), target=(0.02, -0.06, 0.12),
            points=caustic_pts, margin=0.94)
    return cams


# =========================================================================== animation
def heading_quat(tan):
    x = Vector(tan).normalized()
    y = Vector((0, 0, 1)).cross(x)
    if y.length < 1e-5:
        y = Vector((0, 1, 0))
    y.normalize()
    z = x.cross(y).normalized()
    m = Matrix(((x.x, y.x, z.x), (x.y, y.y, z.y), (x.z, y.z, z.z)))
    return m.to_quaternion()


def action_fcurves(action):
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    out.extend(cb.fcurves)
    except Exception as exc:  # pragma: no cover
        print("fcurve walk warning:", exc)
    return out


def set_linear(action):
    for fc in action_fcurves(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        try:
            fc.update()
        except Exception:
            pass


def key_animations(kelp_objs, fish_objs):
    scene = bpy.context.scene
    scene.render.fps = spec.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = spec.FRAME_START
    scene.frame_end = spec.FRAME_END
    frames = list(range(spec.FRAME_START, spec.FRAME_END + 1))

    for idx, obj in enumerate(kelp_objs):
        obj.rotation_mode = "XYZ"
        for f in frames:
            ff = (f - spec.FRAME_START) % spec.LOOP_FRAMES
            obj.rotation_euler = spec.kelp_sway(idx, ff / spec.LOOP_FRAMES)
            obj.keyframe_insert("rotation_euler", frame=f)
        obj.animation_data.action.name = f"{obj.name}_Sway"
        set_linear(obj.animation_data.action)

    for j, obj in enumerate(fish_objs):
        obj.rotation_mode = "QUATERNION"
        prev = None
        first = None
        for f in frames:
            ff = (f - spec.FRAME_START) % spec.LOOP_FRAMES
            if f == spec.FRAME_START or first is None:
                pos, tan, _u = spec.fish_pose(j, ff / spec.LOOP_FRAMES)
                q = heading_quat(tan)
                first = (Vector(pos), q.copy())
            elif f == spec.FRAME_END:
                pos, q = first[0].copy(), first[1].copy()
            else:
                pos, tan, _u = spec.fish_pose(j, ff / spec.LOOP_FRAMES)
                q = heading_quat(tan)
            if f != spec.FRAME_END and prev is not None and q.dot(prev) < 0.0:
                q.negate()  # keep component continuity inside the loop; frame 97 repeats frame 1 verbatim
            prev = q.copy()
            obj.location = pos
            obj.rotation_quaternion = q
            obj.keyframe_insert("location", frame=f)
            obj.keyframe_insert("rotation_quaternion", frame=f)
        obj.animation_data.action.name = f"{obj.name}_Swim"
        set_linear(obj.animation_data.action)


# =========================================================================== report helpers
GROUP_RULES = [
    ("seabed", ("Seabed_",)),
    ("wreck", ("Wreck_",)),
    ("chest", ("Chest_",)),
    ("coins", ("Coin_",)),
    ("treasure_extra", ("Treasure_",)),
    ("corals", ("Coral_",)),
    ("kelp", ("Kelp_",)),
    ("fish", ("Fish_",)),
    ("fx", ("FX_",)),
]


def group_of(name):
    for grp, prefixes in GROUP_RULES:
        if name.startswith(prefixes):
            return grp
    return "other"


def eval_triangles(obj, depsgraph):
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


def compute_diorama_census(diorama):
    scene = bpy.context.scene
    scene.frame_set(spec.FRAME_START)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    groups = {}
    per_obj = {}
    total = 0
    for obj in diorama.all_objects:
        if obj.type != "MESH":
            continue
        n = eval_triangles(obj, dg)
        per_obj[obj.name] = n
        g = group_of(obj.name)
        groups[g] = groups.get(g, 0) + n
        total += n
    return {"total_triangles": total, "by_group": dict(sorted(groups.items())), "objects": len(per_obj)}


# =========================================================================== main
def main():
    t0 = time.time()
    reset_scene()
    scene = bpy.context.scene
    scene.name = "SunkenHoard"

    diorama = new_collection("SunkenHoard")
    seabed_c = new_collection("Seabed", diorama)
    wreck_c = new_collection("Wreck", diorama)
    treasure_c = new_collection("Treasure", diorama)
    coins_c = new_collection("Coins", diorama)
    corals_c = new_collection("Corals", diorama)
    kelp_c = new_collection("Kelp", diorama)
    fish_c = new_collection("Fish_School", diorama)
    fx_c = new_collection("FX", diorama)
    studio_c = new_collection("Studio")

    # ---------------- build diorama
    slab, slab_stats = build_slab(seabed_c)
    decor = build_seabed_decor(seabed_c)
    anchor = build_anchor(seabed_c)
    wreck_root, wreck_parts = build_wreck(wreck_c)
    debris = build_wreck_debris(wreck_c)
    chest_root, chest_base, chest_lid, chest_trim, chest_heap, coins, gems, goblet = build_chest(treasure_c, coins_c)
    corals = build_corals(corals_c)
    kelps = build_kelp_strands(kelp_c)
    fishes = build_fish(fish_c)
    caustic, shafts, bubbles = build_fx(fx_c)

    # ---------------- animate
    key_animations(kelps, fishes)

    # ---------------- studio
    world = build_world()
    volume = build_volume(studio_c)
    light = build_light(studio_c)
    cams = build_cameras(studio_c, diorama)

    # ---------------- render settings
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 128
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.02
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    cy.max_bounces = 8
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 4
    cy.volume_bounces = 2
    cy.transparent_max_bounces = 16
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "Khronos PBR Neutral"
    try:
        scene.view_settings.look = "None"
    except Exception as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.gamma = 1.0
    scene.view_settings.exposure = 0.02
    scene.camera = bpy.data.objects["Cam_Hero"]
    scene.frame_set(spec.FRAME_START)
    bpy.context.view_layer.update()

    # ---------------- census & checks preview
    census = compute_diorama_census(diorama)
    print("DIORAMA_CENSUS", census["total_triangles"], census["by_group"], "objects", census["objects"])

    # bow burial preview using evaluated hull & the analytic sand height
    dg = bpy.context.evaluated_depsgraph_get()
    ev = bpy.data.objects["Wreck_Hull"].evaluated_get(dg)
    me = ev.to_mesh()
    S = spec.HULL_SCALE
    bow_total = bow_buried = 0
    for v in me.vertices:
        if v.co.x / S >= spec.BOW_ZONE_X:
            w = ev.matrix_world @ v.co
            bow_total += 1
            if w.z < spec.sand_height(w.x, w.y):
                bow_buried += 1
    ev.to_mesh_clear()
    print(f"BOW_PREVIEW {bow_buried}/{bow_total} = {bow_buried / max(1, bow_total):.3f} buried; mound peak {spec.sand_mound_peak():.4f}")

    # coin stats
    xs_c = [c.location.x for c in coins]
    flow = [c for c in coins if c.get("group") in ("spill", "scatter")]
    print("COINS", len(coins), "flow", len(flow), "z range", round(min(c.location.z for c in coins), 3), round(max(c.location.z for c in coins), 3))

    # ---------------- save
    blend_path = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("SAVED", blend_path, os.path.getsize(blend_path), "bytes")

    report = {
        "blend": "scene.blend",
        "built_at_local": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frames": {"start": spec.FRAME_START, "end": spec.FRAME_END, "fps": spec.FPS, "loop_frames": spec.LOOP_FRAMES, "duration_s": spec.LOOP_FRAMES / spec.FPS},
        "diorama_census": census,
        "slab": slab_stats,
        "wreck": {"root": [round(v, 5) for v in spec.WRECK_ROOT], "tilt_deg": spec.HULL_TILT_DEG, "trim_deg": spec.HULL_TRIM_DEG,
                  "roll_deg": round(spec.HULL_ROLL_DEG, 5), "yaw_deg": spec.HULL_YAW_DEG, "scale": spec.HULL_SCALE,
                  "parts": [o.name for o in wreck_parts]},
        "bow_preview": {"buried": bow_buried, "total": bow_total, "fraction": round(bow_buried / max(1, bow_total), 4)},
        "coins": {"count": len(coins), "flow_count": len(flow)},
        "corals": [c.name for c in corals],
        "kelp": [k.name for k in kelps],
        "fish": [f.name for f in fishes],
        "cameras": cams,
        "materials": sorted(m.name for m in bpy.data.materials if m.users > 0),
        "build_seconds": round(time.time() - t0, 2),
    }
    assets_dir = os.path.join(ROOT, "assets")
    os.makedirs(assets_dir, exist_ok=True)
    with open(os.path.join(assets_dir, "build_report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
        fh.write("\n")
    print("BUILD_DONE", round(time.time() - t0, 2), "s")


if __name__ == "__main__":
    main()
