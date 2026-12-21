"""Build Pastel Isle, a stylized low-poly floating island diorama (Blender 5.3).

Run: Blender -b --factory-startup --python scripts/build_floating_island.py

Everything is generated from code: the faceted grass top and jagged pastel rock
underside, a storybook cottage, three pine trees, a winding stepping-stone path,
a wooden fence, a pond that spills over the rim as a waterfall into low-poly mist,
five satellite floating rocks, wildflowers, studio lights, cameras and world.
Geometry (collection `FloatingIsland`) and studio (collection `Studio`) are kept
apart so the GLB export only ships the diorama.
"""
import math
import random
from math import atan2, cos, exp, hypot, pi, radians, sin, sqrt
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector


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


ROOT = Path(__file__).resolve().parent.parent
SCENE_FILE = str(ROOT / "scene.blend")
TWO_PI = 2.0 * pi
Z = Vector((0.0, 0.0, 1.0))
I4 = Matrix.Identity(4)


# ---------------------------------------------------------------------------
# Small math helpers
# ---------------------------------------------------------------------------
def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def hash01(*args):
    s = 0.0
    for i, a in enumerate(args):
        s += (i + 1) * 12.9898 * float(a) + (i + 1) * 4.1414
    v = sin(s) * 43758.5453
    return v - math.floor(v)


def angdiff(a, b):
    return atan2(sin(a - b), cos(a - b))


def hex_lin(h):
    h = h.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)


def frame_matrix(origin, xaxis, zaxis):
    x = Vector(xaxis).normalized()
    z = Vector(zaxis).normalized()
    y = z.cross(x).normalized()
    o = Vector(origin)
    return Matrix(((x.x, y.x, z.x, o.x),
                   (x.y, y.y, z.y, o.y),
                   (x.z, y.z, z.z, o.z),
                   (0.0, 0.0, 0.0, 1.0)))


# ---------------------------------------------------------------------------
# Palette and materials
# ---------------------------------------------------------------------------
PALETTE = {
    # Grass top
    "Grass_Mint": ("#9FDC9F", 0.86),
    "Grass_Meadow": ("#85CF99", 0.86),
    "Grass_Sage": ("#73C29C", 0.86),
    "Grass_Lime": ("#B6E4A4", 0.86),
    "Grass_Deep": ("#5EB394", 0.88),
    "Grass_Teal": ("#52A892", 0.88),
    # Rock strata and underside
    "Rock_Cream": ("#F2DECA", 0.84),
    "Rock_Peach": ("#F0C0A0", 0.84),
    "Rock_Sand": ("#E2B2A8", 0.84),
    "Rock_Lilac": ("#C8A9DA", 0.83),
    "Rock_Mauve": ("#B491CE", 0.83),
    "Rock_Periwinkle": ("#9590D6", 0.82),
    "Rock_Indigo": ("#7B7BC8", 0.82),
    "Rock_Slate": ("#A29DD8", 0.82),
    # Water
    "Water_Aqua": ("#5CCDE5", 0.24, 0.0, 0.28),
    "Water_Sky": ("#8CDFF1", 0.24, 0.0, 0.28),
    "Water_Light": ("#BEEEF9", 0.22, 0.0, 0.30),
    "Water_Deep": ("#3FB2D2", 0.26, 0.0, 0.26),
    "Water_White": ("#F2FDFF", 0.30, 0.0, 0.15),
    "Water_Foam": ("#D6F4FC", 0.34, 0.0, 0.10),
    # Cottage
    "Plaster_Cream": ("#F8EAD5", 0.88),
    "Plaster_Shade": ("#EFDFC7", 0.88),
    "Timber_Cocoa": ("#A6765B", 0.82),
    "Timber_Light": ("#D0A17C", 0.82),
    "Timber_Dark": ("#835A48", 0.84),
    "Roof_Coral": ("#ED8C83", 0.74),
    "Roof_Salmon": ("#F5AA9A", 0.72),
    "Roof_Rose": ("#DF7C80", 0.75),
    "Roof_Deep": ("#C56975", 0.76),
    "Door_Teal": ("#5FB0AC", 0.62),
    "Door_Teal_Hi": ("#84C7C0", 0.60),
    "Door_Teal_Deep": ("#488F8F", 0.66),
    "Brass_Warm": ("#F3C468", 0.36, 0.55),
    "Window_Glow": ("#FFE39A", 0.42, 0.0, 0.0, "#FFD780", 1.05),
    "Stone_Base": ("#CBBFD6", 0.86),
    "Stone_Base_Hi": ("#DDD2E4", 0.84),
    "Stone_Base_Dark": ("#AEA2C2", 0.87),
    "Path_Cream": ("#F2E2CF", 0.86),
    "Path_Lilac": ("#DFCADE", 0.86),
    "Path_Sand": ("#E9CDBF", 0.86),
    "Path_Shadow": ("#B49EBC", 0.88),
    # Pines and foliage
    "Pine_Jade": ("#6DCBB0", 0.84),
    "Pine_Mint": ("#8ADBC3", 0.84),
    "Pine_Teal": ("#54B49F", 0.85),
    "Pine_Deep": ("#429A8A", 0.86),
    "Pine_Lime": ("#A6E5CB", 0.83),
    "Trunk_Warm": ("#B98B70", 0.86),
    "Trunk_Light": ("#D0A587", 0.85),
    "Trunk_Dark": ("#97705B", 0.88),
    "Leaf_Green": ("#62B592", 0.84),
    # Mist, smoke, flowers
    "Mist_White": ("#F8FDFF", 0.90, 0.0, 0.0, "#F2FBFF", 0.10),
    "Mist_Pale": ("#DFF1FC", 0.90, 0.0, 0.0, "#DDEFFC", 0.07),
    "Mist_Sky": ("#C3E4F7", 0.90, 0.0, 0.0, "#C4E5F8", 0.04),
    "Smoke_Pale": ("#EFF6FB", 0.92, 0.0, 0.0, "#EBF4FB", 0.08),
    "Flower_Pink": ("#F9AAC6", 0.78),
    "Flower_Cream": ("#FFF7EB", 0.78),
    "Flower_Butter": ("#FCE08A", 0.78),
    "Flower_Lavender": ("#BFA9F2", 0.78),
    "Flower_Center": ("#F7C35C", 0.70),
    "Reed_Brown": ("#C79772", 0.84),
}
MAT = {}


def build_materials():
    for name, spec in PALETTE.items():
        hexcol, rough = spec[0], spec[1]
        metallic = spec[2] if len(spec) > 2 else 0.0
        coat = spec[3] if len(spec) > 3 else 0.0
        emission, emit_strength = (spec[4], spec[5]) if len(spec) > 5 else (None, 0.0)
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bs = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        col = hex_lin(hexcol)
        bs.inputs["Base Color"].default_value = (*col, 1.0)
        bs.inputs["Metallic"].default_value = metallic
        bs.inputs["Roughness"].default_value = rough
        bs.inputs["Specular IOR Level"].default_value = 0.5
        if coat > 0.0:
            bs.inputs["Coat Weight"].default_value = coat
            bs.inputs["Coat Roughness"].default_value = 0.12
        if emission:
            bs.inputs["Emission Color"].default_value = (*hex_lin(emission), 1.0)
            bs.inputs["Emission Strength"].default_value = emit_strength
        mat.diffuse_color = (*col, 1.0)
        mat.use_backface_culling = False
        MAT[name] = mat


# ---------------------------------------------------------------------------
# Geometry accumulator
# ---------------------------------------------------------------------------
class Geo:
    def __init__(self):
        self.v = []
        self.f = []
        self.m = []

    def add_verts(self, pts):
        off = len(self.v)
        for p in pts:
            self.v.append((float(p[0]), float(p[1]), float(p[2])))
        return off

    def add_face(self, idxs, mat):
        self.f.append(tuple(int(i) for i in idxs))
        self.m.append(mat)

    def add_raw(self, verts, faces, mats):
        off = self.add_verts(verts)
        for face, mat in zip(faces, mats):
            self.add_face(tuple(i + off for i in face), mat)

    def add_box(self, M, center, size, mat, face_mats=None):
        cx, cy, cz = center
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        local = [
            Vector((cx - hx, cy - hy, cz - hz)), Vector((cx + hx, cy - hy, cz - hz)),
            Vector((cx + hx, cy + hy, cz - hz)), Vector((cx - hx, cy + hy, cz - hz)),
            Vector((cx - hx, cy - hy, cz + hz)), Vector((cx + hx, cy - hy, cz + hz)),
            Vector((cx + hx, cy + hy, cz + hz)), Vector((cx - hx, cy + hy, cz + hz)),
        ]
        pts = [tuple(M @ p) for p in local] if M is not None else [tuple(p) for p in local]
        off = self.add_verts(pts)
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (3, 0, 4, 7), (1, 2, 6, 5)]
        fm = face_mats if face_mats is not None else mat
        if isinstance(fm, str):
            fm = [fm] * 6
        for face, m in zip(faces, fm):
            self.add_face(tuple(i + off for i in face), m)

    def add_beam(self, M, p1, p2, width, thickness, mat, up=(0, 0, 1), face_mats=None):
        a, b = Vector(p1), Vector(p2)
        d = b - a
        L = d.length
        if L < 1e-6:
            return
        x = d / L
        u = Vector(up)
        y = u.cross(x)
        if y.length < 1e-4:
            y = Vector((0, 1, 0)).cross(x)
        y.normalize()
        z = x.cross(y).normalized()
        B = Matrix(((x.x, y.x, z.x, 0.0), (x.y, y.y, z.y, 0.0), (x.z, y.z, z.z, 0.0), (0, 0, 0, 1)))
        T = Matrix.Translation((a + b) * 0.5)
        matrix = T @ B if M is None else M @ T @ B
        self.add_box(matrix, (0, 0, 0), (L, width, thickness), mat, face_mats)

    def add_ico(self, center, radii, subdiv, mat_fn, seed=0.0, rot_z=0.0, jitter=0.0, z_clip=None):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.verts.index_update()
        for v in bm.verts:
            n = v.co.normalized()
            if jitter:
                j = 1.0 + jitter * (hash01(v.index * 1.71 + seed * 0.37, seed * 1.31) - 0.5) * 2.0
                v.co = n * j
            else:
                v.co = n
        cr, sr = cos(rot_z), sin(rot_z)
        verts = []
        for v in bm.verts:
            x, y, z = v.co.x * radii[0], v.co.y * radii[1], v.co.z * radii[2]
            x, y = x * cr - y * sr, x * sr + y * cr
            pz = center[2] + z
            if z_clip is not None and pz < z_clip:
                pz = z_clip
            verts.append((center[0] + x, center[1] + y, pz))
        faces, mats = [], []
        for f in bm.faces:
            faces.append(tuple(v.index for v in f.verts))
            c = f.calc_center_median()
            mats.append(mat_fn(c, f.index, f.normal))
        bm.free()
        self.add_raw(verts, faces, mats)

    def add_loft(self, ring_a, ring_b, mat_fn, closed=True, triangulate=True, alternate=True):
        """Connect ring_a (upper/inner) to ring_b (lower/outer).

        Quad order (a_i, b_i, b_{i+1}, a_{i+1}) faces outward when a is upper
        and b is lower; for a top surface pass a inner, b outer.
        """
        oa = self.add_verts(ring_a)
        ob = self.add_verts(ring_b)
        n = len(ring_a)
        count = n if closed else n - 1
        for i in range(count):
            j = (i + 1) % n
            a0, a1 = oa + i, oa + j
            b0, b1 = ob + i, ob + j
            if not triangulate:
                self.add_face((a0, b0, b1, a1), mat_fn(i, 0))
                continue
            if alternate and i % 2 == 1:
                self.add_face((a0, b0, a1), mat_fn(i, 0))
                self.add_face((b0, b1, a1), mat_fn(i, 1))
            else:
                self.add_face((a0, b0, b1), mat_fn(i, 0))
                self.add_face((a0, b1, a1), mat_fn(i, 1))

    def add_cone(self, ring, apex, mat_fn, cap_center=None, cap_mat_fn=None):
        """Closed-base cone: ring points (CCW seen from +Z), apex above/below."""
        oring = self.add_verts(ring)
        oapex = self.add_verts([apex])
        n = len(ring)
        for i in range(n):
            j = (i + 1) % n
            self.add_face((oring + i, oring + j, oapex), mat_fn(i))
        if cap_center is not None:
            oc = self.add_verts([cap_center])
            for i in range(n):
                j = (i + 1) % n
                self.add_face((oc, oring + j, oring + i), cap_mat_fn(i) if cap_mat_fn else mat_fn(i))

    def build(self, name, collection, parent=None):
        mats, index = [], {}
        for mn in self.m:
            if mn not in index:
                index[mn] = len(mats)
                mats.append(MAT[mn])
        mesh = bpy.data.meshes.new(name + "_Mesh")
        mesh.from_pydata(self.v, [], self.f)
        for mat in mats:
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", [index[mn] for mn in self.m])
        changed = mesh.validate(verbose=False)
        mesh.update()
        if changed:
            print("WARNING mesh.validate corrected", name)
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        if parent is not None:
            obj.parent = parent
        return obj


# ---------------------------------------------------------------------------
# Island layout and terrain
# ---------------------------------------------------------------------------
RX, RY = 3.68, 3.04
SECTORS = 24
POND = {"cx": 2.30, "cy": -0.62, "a": 1.06, "b": 0.80, "ang": radians(-17.0), "z": 0.10}
COTTAGE = {"x": -1.15, "y": 0.48, "rot": radians(24.0), "floor": 0.155}
FLOOR_Z = COTTAGE["floor"]
POND_U = Vector((cos(POND["ang"]), sin(POND["ang"]), 0.0))
POND_V = Vector((-sin(POND["ang"]), cos(POND["ang"]), 0.0))


def boundary_factor(w):
    lobe = 0.095 * exp(-((angdiff(w, -0.32) / 0.40) ** 2))
    return (1.0 + 0.070 * sin(3.0 * w + 0.70) + 0.045 * sin(5.0 * w + 2.10)
            + 0.030 * sin(2.0 * w - 0.50) + lobe)


def boundary_pt(w, frac=1.0):
    f = boundary_factor(w) * frac
    return (RX * f * cos(w), RY * f * sin(w))


def pond_local(x, y):
    dx, dy = x - POND["cx"], y - POND["cy"]
    u = dx * POND_U.x + dy * POND_U.y
    v = dx * POND_V.x + dy * POND_V.y
    return u, v


def pond_metric(x, y):
    u, v = pond_local(x, y)
    return hypot(u / POND["a"], v / POND["b"])


def pond_world(u, v, z=None):
    x = POND["cx"] + u * POND_U.x + v * POND_V.x
    y = POND["cy"] + u * POND_U.y + v * POND_V.y
    return (x, y, POND["z"] if z is None else z)


def terrain_raw(x, y):
    h = (0.075 + 0.075 * sin(0.55 * x + 0.40) * cos(0.60 * y - 0.20)
         + 0.042 * sin(1.15 * x - 1.05 * y + 0.80) + 0.022 * cos(2.10 * x + 1.70 * y + 0.30))
    h += 0.15 * exp(-(((x + 2.25) / 1.45) ** 2 + ((y - 1.55) / 1.20) ** 2))
    wc = exp(-((((x - COTTAGE["x"]) / 1.48) ** 2 + ((y - COTTAGE["y"]) / 1.32) ** 2) ** 1.7))
    return h * (1.0 - wc) + FLOOR_Z * wc


def terrain_h(x, y):
    h = terrain_raw(x, y)
    m = pond_metric(x, y)
    if m < 1.48:
        shore = POND["z"] - 0.055
        if m >= 1.04:
            t = smoothstep(1.48, 1.04, m)
            h = h * (1.0 - t) + shore * t
        else:
            h = shore - 0.16 * smoothstep(1.0, 0.25, m)
    return h


def footprint_frac(x, y):
    """Radial fraction of the irregular boundary (1.0 on the rim)."""
    ex, ey = x / RX, y / RY
    rho = hypot(ex, ey)
    if rho < 1e-9:
        return 0.0
    return rho / boundary_factor(atan2(ey, ex))


def inside_island(x, y, frac=1.0):
    return footprint_frac(x, y) <= frac


# Grass material picker
def pick_grass(x, y, z, k):
    r = hash01(x * 3.1, y * 2.7, k * 1.37)
    m = pond_metric(x, y)
    patch = 0.5 + 0.5 * sin(0.9 * x + 1.3 * y + 0.7)
    if m < 1.40:
        pool = ["Grass_Sage", "Grass_Deep", "Grass_Meadow", "Grass_Sage", "Grass_Teal"]
    elif patch > 0.63:
        pool = ["Grass_Lime", "Grass_Mint", "Grass_Lime", "Grass_Meadow"]
    elif patch < 0.32:
        pool = ["Grass_Sage", "Grass_Deep", "Grass_Meadow", "Grass_Sage", "Grass_Teal"]
    else:
        pool = ["Grass_Mint", "Grass_Meadow", "Grass_Sage", "Grass_Lime", "Grass_Meadow"]
    return pool[int(r * len(pool)) % len(pool)]


# ---------------------------------------------------------------------------
# Main island top, rim lip and rocky underside
# ---------------------------------------------------------------------------
TOP_FRACS = [0.20, 0.42, 0.63, 0.82, 1.0]
UNDER_ROWS = [
    (0.88, -0.56, 0.06),
    (0.80, -0.92, 0.09),
    (0.69, -1.34, 0.11),
    (0.56, -1.80, 0.13),
    (0.43, -2.28, 0.15),
    (0.29, -2.76, 0.16),
    (0.16, -3.20, 0.15),
    (0.065, -3.56, 0.10),
]
TIP_PT = (0.13, -0.12, -3.90)
GRASS_EDGE = ["Grass_Deep", "Grass_Sage", "Grass_Teal", "Grass_Deep", "Grass_Meadow", "Grass_Teal"]
SOIL_BAND = ["Rock_Cream", "Rock_Peach", "Rock_Sand", "Rock_Cream", "Rock_Peach"]
UNDER_PALETTES = [
    ["Rock_Peach", "Rock_Cream", "Rock_Sand", "Rock_Peach", "Rock_Cream"],
    ["Rock_Peach", "Rock_Sand", "Rock_Lilac", "Rock_Peach", "Rock_Cream"],
    ["Rock_Lilac", "Rock_Mauve", "Rock_Sand", "Rock_Peach", "Rock_Lilac"],
    ["Rock_Lilac", "Rock_Periwinkle", "Rock_Mauve", "Rock_Slate", "Rock_Lilac"],
    ["Rock_Mauve", "Rock_Periwinkle", "Rock_Indigo", "Rock_Slate", "Rock_Mauve"],
    ["Rock_Periwinkle", "Rock_Indigo", "Rock_Mauve", "Rock_Lilac", "Rock_Periwinkle"],
    ["Rock_Indigo", "Rock_Periwinkle", "Rock_Slate", "Rock_Mauve", "Rock_Indigo"],
    ["Rock_Indigo", "Rock_Slate", "Rock_Mauve", "Rock_Periwinkle", "Rock_Slate"],
    ["Rock_Slate", "Rock_Indigo", "Rock_Mauve", "Rock_Indigo", "Rock_Periwinkle"],
]


def build_island(collection, root):
    geo = Geo()
    angs = [TWO_PI * i / SECTORS for i in range(SECTORS)]
    step = TWO_PI / SECTORS

    # --- Top grass surface (center + 5 rings) ---
    tx, ty = 0.0, 0.0
    top_rings = []
    for r, fr in enumerate(TOP_FRACS):
        ring = []
        for i, w in enumerate(angs):
            outer = (r == len(TOP_FRACS) - 1)
            if outer:
                x, y = boundary_pt(w)
            else:
                wj = w + (0.22 * step) * sin(r * 1.7 + i * 2.3)
                rj = fr * (1.0 + 0.035 * sin(3.0 * w + r * 1.1) + 0.025 * sin(5.0 * w - r * 0.7 + 0.4))
                x, y = boundary_pt(wj, rj)
            ring.append((x, y, terrain_h(x, y)))
        top_rings.append(ring)

    # top faces: center fan + ring quads split into triangles
    cidx = geo.add_verts([(0.0, 0.0, terrain_h(0.0, 0.0))])
    ring_offs = [geo.add_verts(ring) for ring in top_rings]
    n = SECTORS
    for i in range(n):
        j = (i + 1) % n
        a, b = top_rings[0][i], top_rings[0][j]
        gx, gy, gz = (a[0] + b[0]) / 3.0, (a[1] + b[1]) / 3.0, (a[2] + b[2]) / 3.0
        geo.add_face((cidx, ring_offs[0] + i, ring_offs[0] + j), pick_grass(gx, gy, gz, i * 2.0))
    for r in range(len(TOP_FRACS) - 1):
        oa, ob = ring_offs[r], ring_offs[r + 1]
        for i in range(n):
            j = (i + 1) % n
            a0, a1 = oa + i, oa + j
            b0, b1 = ob + i, ob + j
            pa0, pa1, pb0, pb1 = top_rings[r][i], top_rings[r][j], top_rings[r + 1][i], top_rings[r + 1][j]
            for tri, tx_, ty_, tz_ in [
                ((a0, b0, b1), (pa0[0] + pb0[0] + pb1[0]) / 3, (pa0[1] + pb0[1] + pb1[1]) / 3, (pa0[2] + pb0[2] + pb1[2]) / 3),
                ((a0, b1, a1), (pa0[0] + pb1[0] + pa1[0]) / 3, (pa0[1] + pb1[1] + pa1[1]) / 3, (pa0[2] + pb1[2] + pa1[2]) / 3),
            ]:
                geo.add_face(tri, pick_grass(tx_, ty_, tz_, r * 7.0 + i * 1.3 + len(geo.f) * 0.07))

    # --- Rim lip: grass overhang, soil band, then underside taper ---
    b_ring = top_rings[-1]
    ring_lip1, ring_lip2, ring_soil = [], [], []
    for i, w in enumerate(angs):
        zb = b_ring[i][2]
        x1, y1 = boundary_pt(w, 1.028)
        ring_lip1.append((x1, y1, zb - 0.105 - 0.015 * sin(3.0 * w)))
        x2, y2 = boundary_pt(w, 1.018)
        ring_lip2.append((x2, y2, zb - 0.205 - 0.02 * sin(2.0 * w + 0.8)))
        x3, y3 = boundary_pt(w, 0.945)
        ring_soil.append((x3, y3, -0.36 - 0.035 * sin(2.0 * w + 0.5)))

    def edge_mat(i, k):
        return GRASS_EDGE[(i * 2 + k) % len(GRASS_EDGE)]

    def soil_mat(i, k):
        return SOIL_BAND[(i + k * 2) % len(SOIL_BAND)]

    geo.add_loft(b_ring, ring_lip1, edge_mat)
    geo.add_loft(ring_lip1, ring_lip2, lambda i, k: "Grass_Teal" if (i + k) % 3 else "Grass_Deep")
    geo.add_loft(ring_lip2, ring_soil, soil_mat)

    soil_ring = ring_soil

    def under_ring(row_idx, fr, zb, amp):
        ring = []
        for i, w in enumerate(angs):
            wj = w + row_idx * 0.075
            f = boundary_factor(w)
            frj = fr * (1.0 + 0.060 * sin(3.0 * w + row_idx * 1.4) + 0.035 * sin(5.0 * w - row_idx * 0.8 + 0.6))
            x = RX * f * frj * cos(wj)
            y = RY * f * frj * sin(wj)
            z = zb + amp * (0.70 * sin(2.0 * w + row_idx * 1.1) + 0.95 * (hash01(i * 1.31, row_idx * 2.07) - 0.5) * 2.0)
            ring.append((x, y, z))
        return ring

    prev_ring = soil_ring
    prev_rings_cache = []
    for row_idx, (fr, zb, amp) in enumerate(UNDER_ROWS):
        pal = UNDER_PALETTES[min(row_idx, len(UNDER_PALETTES) - 1)]
        ring = under_ring(row_idx, fr, zb, amp)
        prev_rings_cache.append(ring)

        def make_under_mat(row_idx_, pal_, cur_ring=ring, prev=prev_ring):
            def fn(i, k):
                w = angs[i]
                t = 0.5 + 0.5 * sin(2.0 * w + row_idx_ * 0.85 + k * 1.1)
                idx = int((t * 0.68 + hash01(i * 1.9 + k * 3.3, row_idx_ * 1.7) * 0.32) * len(pal_)) % len(pal_)
                return pal_[idx]
            return fn

        geo.add_loft(prev_ring, ring, make_under_mat(row_idx, pal))
        prev_ring = ring

    # Jagged tip: last ring to a slightly off-center point
    last_off = geo.add_verts(prev_ring)
    tip_off = geo.add_verts([TIP_PT])
    tip_pal = ["Rock_Indigo", "Rock_Mauve", "Rock_Slate", "Rock_Periwinkle"]
    for i in range(n):
        j = (i + 1) % n
        geo.add_face((last_off + i, last_off + j, tip_off), tip_pal[(i + (i // 3)) % len(tip_pal)])

    # Hanging rock teeth anchored inside the taper for a craggier silhouette.
    def add_fin(ring_row, col, drop, radius):
        p = prev_rings_cache[ring_row][col % n]
        out = Vector((p[0], p[1], 0.0)).normalized()
        side_dir = Vector((-out.y, out.x, 0.0))
        base = Vector((p[0], p[1], p[2])) - out * 0.22 + Vector((0, 0, 0.22))
        tip = Vector((p[0], p[1], p[2])) + out * 0.16 + Vector((0, 0, -drop))
        ring = []
        for k in range(6):
            a = TWO_PI * k / 6.0
            ring.append(tuple(base + side_dir * (radius * cos(a)) + out * (radius * 0.55 * sin(a) + 0.05)))
        offs = geo.add_verts(ring)
        to = geo.add_verts([tuple(tip)])
        pal = ["Rock_Lilac", "Rock_Periwinkle", "Rock_Mauve", "Rock_Indigo"]
        for k in range(6):
            k2 = (k + 1) % 6
            geo.add_face((offs + k, offs + k2, to), pal[(k + ring_row) % len(pal)])

    add_fin(2, 20, 0.68, 0.27)
    add_fin(3, 1, 0.62, 0.25)
    add_fin(3, 17, 0.66, 0.25)
    add_fin(2, 22, 0.56, 0.23)
    add_fin(4, 19, 0.40, 0.19)

    return geo.build("Island_Body", collection, root)


# ---------------------------------------------------------------------------
# Pond, ripples, lily pads, reeds, waterfall
# ---------------------------------------------------------------------------
def build_pond(collection, root):
    geo = Geo()
    n = 20
    rings = [0.36, 0.70, 1.065]
    ring_pts = []
    for m in rings:
        ring = []
        for i in range(n):
            t = TWO_PI * i / n
            mj = m * (1.0 + 0.025 * sin(3.0 * t + m * 2.0))
            ring.append(pond_world(POND["a"] * mj * cos(t), POND["b"] * mj * sin(t),
                                   POND["z"] + (0.004 if m < 0.5 else (0.001 if m < 0.9 else -0.02))))
        ring_pts.append(ring)

    cidx = geo.add_verts([pond_world(0.0, 0.0, POND["z"] + 0.004)])
    offs = [geo.add_verts(r) for r in ring_pts]

    def water_mat(t, k, ring_i):
        d = 0.5 + 0.5 * sin(2.0 * t + 0.6) * cos(1.0 * t - 0.4)
        r = hash01(t * 2.3 + k * 1.7, ring_i * 1.9)
        pool = ["Water_Aqua", "Water_Sky", "Water_Aqua", "Water_Light", "Water_Deep", "Water_Sky"] if ring_i < 2 else \
               ["Water_Deep", "Water_Aqua", "Water_Aqua", "Water_Sky", "Water_Deep"]
        idx = int(clamp(d * 0.62 + r * 0.38) * len(pool)) % len(pool)
        return pool[idx]

    for i in range(n):
        j = (i + 1) % n
        t = TWO_PI * (i + 0.5) / n
        geo.add_face((cidx, offs[0] + i, offs[0] + j), water_mat(t, 0, 0))
    for r_i in range(len(rings) - 1):
        oa, ob = offs[r_i], offs[r_i + 1]
        for i in range(n):
            j = (i + 1) % n
            t = TWO_PI * (i + 0.5) / n
            geo.add_face((oa + i, ob + i, ob + j), water_mat(t, 0, r_i + 1))
            geo.add_face((oa + i, ob + j, oa + j), water_mat(t + 0.4, 1, r_i + 1))

    # Ripple arcs (thin curved ribbons just above the surface)
    def add_ripple(m, t0, t1, width=0.032, mat="Water_White"):
        segs = 6
        pts_a, pts_b = [], []
        for s in range(segs + 1):
            t = t0 + (t1 - t0) * s / segs
            for m_, lst in ((m, pts_a), (m + width, pts_b)):
                lst.append(pond_world(POND["a"] * m_ * cos(t), POND["b"] * m_ * sin(t), POND["z"] + 0.028))
        oa = geo.add_verts(pts_a)
        ob = geo.add_verts(pts_b)
        for s in range(segs):
            geo.add_face((oa + s, ob + s, ob + s + 1, oa + s + 1), mat)

    add_ripple(0.46, 2.35, 2.95)
    add_ripple(0.62, 0.35, 1.05)
    add_ripple(0.80, 3.55, 4.15, 0.028, "Water_Light")
    add_ripple(0.78, 1.45, 1.85, 0.026, "Water_Light")

    # Lily pads
    def add_lily_pad(u, v, radius, notch, mats, rot=0.0):
        center = pond_world(u, v, POND["z"] + 0.035)
        k = 10
        pts = []
        for s in range(k + 1):
            a = notch + 0.38 + (TWO_PI - 0.76) * s / k + rot
            pts.append((center[0] + radius * cos(a), center[1] + radius * sin(a), center[2] + 0.004 * sin(s * 1.7)))
        oc = geo.add_verts([center])
        op = geo.add_verts(pts)
        for s in range(k):
            geo.add_face((oc, op + s, op + s + 1), mats[s % len(mats)])
        # small raised second wedge? skip

    add_lily_pad(-0.28, 0.18, 0.21, 0.6, ["Leaf_Green", "Pine_Jade", "Grass_Sage"], rot=0.2)
    add_lily_pad(0.28, -0.26, 0.17, 2.4, ["Grass_Sage", "Pine_Jade"], rot=0.5)
    add_lily_pad(-0.04, -0.34, 0.135, 4.0, ["Leaf_Green", "Grass_Sage"], rot=0.1)

    # Lotus on first pad
    lc = Vector(pond_world(-0.28, 0.18, POND["z"] + 0.06))
    for k in range(6):
        a = TWO_PI * k / 6.0 + 0.3
        d = Vector((cos(a), sin(a), 0.0))
        s = Vector((-sin(a), cos(a), 0.0))
        base = lc + d * 0.035 + Vector((0, 0, 0.0))
        tip = lc + d * 0.155 + Vector((0, 0, 0.075))
        p1 = base + s * 0.055
        p2 = base - s * 0.055
        o = geo.add_verts([tuple(p1), tuple(p2), tuple(tip)])
        geo.add_face((o, o + 1, o + 2), "Flower_Pink" if k % 2 == 0 else "Flower_Cream")
    geo.add_ico(tuple(lc + Vector((0, 0, 0.062))), (0.045, 0.045, 0.04), 1,
                lambda c, i, nm: "Flower_Center", seed=5.0)

    # Cattails / reeds on the back-left shore
    for j, (u, v, h, lean) in enumerate([(-0.62, 0.52, 0.46, 0.05), (-0.55, 0.60, 0.38, -0.04), (-0.69, 0.57, 0.52, 0.03),
                                         (-0.58, 0.45, 0.34, 0.06)]):
        x, y, _ = pond_world(u, v, 0.0)
        z0 = terrain_h(x, y) - 0.03
        top = (x + lean, y + 0.03 * sin(j * 2.1), z0 + h)
        geo.add_beam(None, (x, y, z0), top, 0.028, 0.028, "Leaf_Green" if j % 2 else "Grass_Sage")
        tip = Vector(top)
        cap_b = Vector((x + lean * 0.85, top[1], z0 + h * 0.76))
        geo.add_beam(None, cap_b, tip, 0.062, 0.062, "Reed_Brown")
        geo.add_ico(tuple(tip + Vector((0, 0, 0.012))), (0.036, 0.036, 0.05), 1,
                    lambda c, i, nm: "Reed_Brown", seed=j + 0.5)

    return geo.build("Pond_Water", collection, root)


def rim_edge_point():
    dx, dy = POND_U.x, POND_U.y
    t = 0.9
    while t < 3.0:
        x = POND["cx"] + dx * t
        y = POND["cy"] + dy * t
        if footprint_frac(x, y) >= 0.945:
            break
        t += 0.004
    return (POND["cx"] + dx * t, POND["cy"] + dy * t), t


def build_waterfall(collection, root):
    geo = Geo()
    rim, t_rim = rim_edge_point()
    d = POND_U
    e = POND_V
    # rows: (xy, z, half_width, zone)
    rows = [
        (Vector((POND["cx"], POND["cy"], 0)) + d * (POND["a"] * 0.70), POND["z"] + 0.046, 0.26, "channel"),
        (Vector((POND["cx"], POND["cy"], 0)) + d * (POND["a"] * 0.97), POND["z"] + 0.040, 0.285, "channel"),
        (Vector((POND["cx"], POND["cy"], 0)) + d * (POND["a"] + 0.065), POND["z"] + 0.020, 0.305, "lip"),
        (Vector((rim[0], rim[1], 0)) + d * 0.02, POND["z"] - 0.03, 0.32, "lip"),
        (Vector((rim[0], rim[1], 0)) + d * 0.065, -0.19, 0.335, "top"),
        (Vector((rim[0], rim[1], 0)) + d * 0.095, -0.56, 0.355, "fall"),
        (Vector((rim[0], rim[1], 0)) + d * 0.115, -0.98, 0.38, "fall"),
        (Vector((rim[0], rim[1], 0)) + d * 0.125, -1.36, 0.41, "fall"),
        (Vector((rim[0], rim[1], 0)) + d * 0.122, -1.74, 0.45, "fall"),
        (Vector((rim[0], rim[1], 0)) + d * 0.112, -2.04, 0.49, "base"),
        (Vector((rim[0], rim[1], 0)) + d * 0.100, -2.30, 0.53, "base"),
    ]
    cols = [-1.0, -0.34, 0.34, 1.0]
    col_bulge = [0.0, 0.048, 0.048, 0.0]
    col_zoff = [0.012, -0.012, -0.012, 0.012]
    grid = []
    for r_i, (c, z, hw, zone) in enumerate(rows):
        row = []
        for c_i, off in enumerate(cols):
            bulge = col_bulge[c_i] * (0.35 if r_i < 3 else 1.0)
            p = c + d * bulge + e * (off * hw)
            row.append((p.x, p.y, z + col_zoff[c_i] * (0.3 if r_i < 3 else 1.0)))
        grid.append(row)

    # grid faces
    def wf_mat(r_i, c_i, k):
        zone = rows[r_i][3]
        nz = rows[r_i + 1][3]
        hval = hash01(r_i * 1.77 + k * 2.9, c_i * 1.31 + 0.5)
        if zone in ("channel", "lip"):
            pool = ["Water_Sky", "Water_Aqua", "Water_Light", "Water_White", "Water_Sky"]
        elif zone == "top" or nz == "top":
            pool = ["Water_White", "Water_Light", "Water_Foam", "Water_Light", "Water_White"]
        elif nz == "base":
            pool = ["Water_Foam", "Water_White", "Water_Sky", "Water_Light", "Water_White", "Water_Sky"]
        else:
            if c_i in (1, 2):
                pool = ["Water_Sky", "Water_Light", "Water_White", "Water_Sky", "Water_Aqua"]
            else:
                pool = ["Water_Aqua", "Water_Deep", "Water_Sky", "Water_Aqua", "Water_Deep"]
        return pool[int(hval * len(pool)) % len(pool)]

    offs = [geo.add_verts(row) for row in grid]
    for r_i in range(len(rows) - 1):
        for c_i in range(len(cols) - 1):
            a0, a1 = offs[r_i] + c_i, offs[r_i] + c_i + 1
            b0, b1 = offs[r_i + 1] + c_i, offs[r_i + 1] + c_i + 1
            geo.add_face((a0, b0, b1), wf_mat(r_i, c_i, 0))
            geo.add_face((a0, b1, a1), wf_mat(r_i, c_i, 1))

    # Side skirts for thickness on the outer columns (from row 3 downward)
    for side_c, dir_sign in ((0, -1.0), (3, 1.0)):
        top_pts, bot_pts = [], []
        for r_i in range(3, len(rows)):
            p = Vector(grid[r_i][side_c])
            top_pts.append(tuple(p))
            bot_pts.append((p.x - d.x * 0.055, p.y - d.y * 0.055, p.z - 0.05))
        ot = geo.add_verts(top_pts)
        ob = geo.add_verts(bot_pts)
        for s in range(len(top_pts) - 1):
            if dir_sign < 0:
                geo.add_face((ot + s, ob + s, ob + s + 1, ot + s + 1), "Water_Deep")
            else:
                geo.add_face((ot + s, ot + s + 1, ob + s + 1, ob + s), "Water_Deep")

    # Spray blobs at the foot
    foot = Vector((rim[0], rim[1], 0)) + d * 0.11
    for j, (ox, oy, oz, rad) in enumerate([
        (-0.22, 0.02, -2.22, 0.17), (0.16, -0.03, -2.28, 0.20), (-0.04, 0.10, -2.14, 0.13),
        (0.28, 0.08, -2.19, 0.12),
    ]):
        c = (foot.x + ox, foot.y + oy, oz)
        geo.add_ico(c, (rad, rad, rad * 0.82), 2,
                    lambda cc, i, nm, jj=j: ("Water_White", "Water_Foam", "Water_Light")[(i + jj) % 3],
                    seed=j * 1.7 + 2.0, jitter=0.10)

    return geo.build("Waterfall", collection, root)


# ---------------------------------------------------------------------------
# Cottage
# ---------------------------------------------------------------------------
C_W, C_D = 1.88, 1.54
HALF_W, HALF_D = C_W / 2.0, C_D / 2.0
FLOOR = 0.22
EAVES = 1.38
GABLE_PEAK = 2.34
ROOF_RIDGE = 2.36
ROOF_EAVE_X = 1.13
ROOF_DROP = 1.12
ROOF_SLOPE = hypot(ROOF_EAVE_X, ROOF_DROP)
ROOF_ANG = atan2(ROOF_DROP, ROOF_EAVE_X)
ROOF_HALF_D = 0.95
DOOR_X = 0.30
DOOR_HW = 0.25
DOOR_SPRING = 0.86


def cottage_matrix():
    return Matrix.Translation((COTTAGE["x"], COTTAGE["y"], FLOOR_Z)) @ Matrix.Rotation(COTTAGE["rot"], 4, "Z")


def local_M(loc=(0, 0, 0), rot=(0, 0, 0)):
    return Matrix.Translation(loc) @ Euler(rot, "XYZ").to_matrix().to_4x4()


def slope_frame(M, sx, ridge_z=ROOF_RIDGE, y=0.0):
    ca, sa = cos(ROOF_ANG), sin(ROOF_ANG)
    xaxis = Vector((sx * ca, 0.0, -sa))
    zaxis = Vector((sx * sa, 0.0, ca))
    origin = Vector((0.0, y, ridge_z))
    return M @ frame_matrix(origin, xaxis, zaxis)


def build_cottage(collection, root):
    geo = Geo()
    M = cottage_matrix()

    def box(center, size, mat, face_mats=None):
        geo.add_box(M, center, size, mat, face_mats)

    def lbox(loc, rot, center, size, mat, face_mats=None):
        geo.add_box(M @ local_M(loc, rot), center, size, mat, face_mats)

    # --- Stone plinth ---
    box((0, 0, 0.04), (2.08, 1.74, 0.36), "Stone_Base",
        ["Stone_Base_Dark", "Stone_Base_Hi", "Stone_Base", "Stone_Base_Dark", "Stone_Base_Dark", "Stone_Base"])
    # masonry blocks along front and right faces
    stone_mats = ["Stone_Base_Hi", "Stone_Base", "Stone_Base_Dark", "Stone_Base"]
    blocks_front = [
        (-0.80, -0.885, 0.015, 0.36, 0.075, 0.135),
        (-0.38, -0.878, 0.015, 0.40, 0.07, 0.135),
        (0.08, -0.886, 0.015, 0.42, 0.075, 0.14),
        (0.55, -0.88, 0.015, 0.40, 0.07, 0.13),
        (0.93, -0.885, 0.02, 0.17, 0.08, 0.15),
        (-0.60, -0.884, 0.142, 0.33, 0.07, 0.10),
        (-0.20, -0.878, 0.142, 0.36, 0.065, 0.10),
        (0.22, -0.886, 0.142, 0.34, 0.07, 0.105),
        (0.64, -0.881, 0.142, 0.38, 0.065, 0.10),
    ]
    for k, (x, y, z, sx, sy, sz) in enumerate(blocks_front):
        box((x, y, z), (sx, sy, sz), stone_mats[k % len(stone_mats)])
    blocks_right = [
        (1.058, -0.64, 0.025, 0.07, 0.34, 0.15),
        (1.062, -0.21, 0.02, 0.075, 0.38, 0.14),
        (1.058, 0.24, 0.025, 0.07, 0.40, 0.15),
        (1.062, 0.66, 0.02, 0.075, 0.32, 0.14),
        (1.058, -0.44, 0.15, 0.07, 0.33, 0.10),
        (1.062, 0.01, 0.15, 0.075, 0.36, 0.10),
        (1.058, 0.44, 0.15, 0.07, 0.34, 0.10),
    ]
    for k, (x, y, z, sx, sy, sz) in enumerate(blocks_right):
        box((x, y, z), (sx, sy, sz), stone_mats[(k + 1) % len(stone_mats)])
    blocks_left = [
        (-1.058, -0.64, 0.025, 0.07, 0.34, 0.15),
        (-1.062, -0.21, 0.02, 0.075, 0.38, 0.14),
        (-1.058, 0.24, 0.025, 0.07, 0.40, 0.15),
        (-1.062, 0.66, 0.02, 0.075, 0.32, 0.14),
        (-1.058, -0.42, 0.15, 0.07, 0.32, 0.10),
        (-1.062, 0.05, 0.15, 0.075, 0.36, 0.10),
        (-1.058, 0.47, 0.15, 0.07, 0.32, 0.10),
    ]
    for k, (x, y, z, sx, sy, sz) in enumerate(blocks_left):
        box((x, y, z), (sx, sy, sz), stone_mats[(k + 2) % len(stone_mats)])

    # Steps in front of the door
    box((DOOR_X, -1.02, -0.015), (1.05, 0.36, 0.12), "Stone_Base", ["Stone_Base_Dark", "Stone_Base_Hi", "Stone_Base", "Stone_Base_Dark", "Stone_Base", "Stone_Base"])
    box((DOOR_X, -0.90, 0.085), (0.88, 0.30, 0.12), "Stone_Base", ["Stone_Base_Dark", "Stone_Base_Hi", "Stone_Base", "Stone_Base_Dark", "Stone_Base_Hi", "Stone_Base"])
    box((DOOR_X, -1.25, -0.065), (0.62, 0.20, 0.09), "Path_Lilac", ["Path_Shadow", "Path_Lilac", "Path_Lilac", "Path_Shadow", "Path_Shadow", "Path_Lilac"])

    # --- Plaster walls and gables ---
    wall_mats = ["Timber_Dark", "Timber_Dark", "Plaster_Cream", "Plaster_Shade", "Plaster_Shade", "Plaster_Cream"]
    box((0, 0, FLOOR + (EAVES - FLOOR) / 2.0), (C_W, C_D, EAVES - FLOOR), "Plaster_Cream", wall_mats)
    # gable prism
    y0, y1 = -HALF_D, HALF_D
    front = [(-HALF_W, y0, EAVES), (HALF_W, y0, EAVES), (0.0, y0, GABLE_PEAK)]
    back = [(-HALF_W, y1, EAVES), (HALF_W, y1, EAVES), (0.0, y1, GABLE_PEAK)]
    gverts = [tuple(M @ Vector(p)) for p in front + back]
    goff = geo.add_verts(gverts)
    geo.add_face((goff, goff + 1, goff + 2), "Plaster_Cream")       # front (-Y)
    geo.add_face((goff + 4, goff + 3, goff + 5), "Plaster_Shade")   # back (+Y)
    geo.add_face((goff + 3, goff + 0, goff + 2, goff + 5), "Plaster_Cream")
    geo.add_face((goff + 1, goff + 4, goff + 5, goff + 2), "Plaster_Shade")
    geo.add_face((goff + 3, goff + 4, goff + 1, goff + 0), "Timber_Dark")

    # --- Half-timber framing ---
    for sx in (-1, 1):
        for sy in (-1, 1):
            box((sx * HALF_W, sy * HALF_D, (FLOOR + EAVES) / 2.0 + 0.01), (0.10, 0.10, EAVES - FLOOR + 0.04), "Timber_Cocoa")
    # sill beams
    for sy in (-1, 1):
        box((0, sy * (HALF_D + 0.012), FLOOR + 0.065), (C_W + 0.10, 0.085, 0.09), "Timber_Light")
    for sx in (-1, 1):
        box((sx * (HALF_W + 0.012), 0, FLOOR + 0.065), (0.085, C_D + 0.08, 0.09), "Timber_Light")
    # top plates
    for sy in (-1, 1):
        box((0, sy * (HALF_D + 0.02), EAVES - 0.02), (C_W + 0.16, 0.095, 0.10), "Timber_Cocoa")
    for sx in (-1, 1):
        box((sx * (HALF_W + 0.02), 0, EAVES - 0.02), (0.095, C_D + 0.12, 0.10), "Timber_Cocoa")
    # front stud & rail (left of door)
    box((-0.56, -HALF_D - 0.018, FLOOR + (EAVES - FLOOR) / 2.0), (0.075, 0.075, EAVES - FLOOR - 0.08), "Timber_Light")
    box((-0.74, -HALF_D - 0.014, 0.76), (0.40, 0.07, 0.075), "Timber_Light")
    # small diagonal brace under the front left
    geo.add_beam(M, (-0.90, -HALF_D - 0.02, 0.74), (-0.58, -HALF_D - 0.02, 1.28), 0.065, 0.07, "Timber_Light")
    # right & left side studs and mid rails
    for sx, wname in ((1, "Timber_Light"), (-1, "Timber_Light")):
        for sy in (-0.52, 0.52):
            box((sx * (HALF_W + 0.018), sy, FLOOR + (EAVES - FLOOR) / 2.0), (0.075, 0.075, EAVES - FLOOR - 0.08), wname)
        box((sx * (HALF_W + 0.014), 0.0, 0.55), (0.07, 1.34, 0.075), "Timber_Cocoa")

    # front gable truss
    box((0, -HALF_D - 0.02, 1.425), (C_W + 0.14, 0.085, 0.085), "Timber_Cocoa")
    for sx in (-1, 1):
        gtop = GABLE_PEAK - 0.02 - 0.36 * (ROOF_DROP / ROOF_EAVE_X)
        geo.add_beam(M, (sx * 0.34, -HALF_D - 0.02, 1.44), (sx * 0.34, -HALF_D - 0.02, gtop), 0.07, 0.07, "Timber_Light")
    box((0, -HALF_D - 0.025, 2.045), (0.66, 0.08, 0.08), "Timber_Cocoa")

    # --- Roof: two slabs + stepped shingle courses + ridge cap + bargeboards ---
    for sx, ridge_y in ((1, 0.0), (-1, 0.0)):
        RF = slope_frame(M, sx)
        # slab
        geo.add_box(RF, (ROOF_SLOPE / 2.0, 0.0, 0.0), (ROOF_SLOPE + 0.03, ROOF_HALF_D * 2.0, 0.11),
                    "Roof_Coral", ["Roof_Rose", "Roof_Coral", "Roof_Deep", "Roof_Deep", "Roof_Rose", "Roof_Rose"])
        strips = [(0.13, 0.40, "Roof_Salmon"), (0.52, 0.39, "Roof_Coral"), (0.90, 0.39, "Roof_Salmon"), (1.28, 0.33, "Roof_Rose")]
        for s_start, s_len, smat in strips:
            geo.add_box(RF, (s_start + s_len / 2.0, 0.0, 0.081), (s_len, ROOF_HALF_D * 2.0 + 0.015, 0.052), smat)
        # bargeboards front and back
        for by in (-ROOF_HALF_D - 0.01, ROOF_HALF_D + 0.01):
            geo.add_box(RF, (ROOF_SLOPE / 2.0 + 0.015, by, 0.012), (ROOF_SLOPE + 0.10, 0.08, 0.125), "Timber_Cocoa")
    # ridge cap
    box((0, 0, ROOF_RIDGE + 0.045), (0.175, ROOF_HALF_D * 2.0 + 0.05, 0.105), "Roof_Deep")

    # --- Chimney and smoke ---
    cx, cy = -0.52, 0.20
    box((cx, cy, 2.02), (0.34, 0.30, 0.84), "Stone_Base",
        ["Stone_Base_Dark", "Stone_Base_Dark", "Stone_Base", "Stone_Base_Dark", "Stone_Base", "Stone_Base_Hi"])
    box((cx, cy, 2.47), (0.42, 0.38, 0.085), "Stone_Base_Hi", ["Stone_Base", "Stone_Base_Hi", "Stone_Base_Hi", "Stone_Base", "Stone_Base_Hi", "Stone_Base_Hi"])
    box((cx, cy, 2.535), (0.21, 0.19, 0.055), "Rock_Indigo")
    for j, (px, py, pz, rad, mname) in enumerate([
        (-0.52, 0.20, 2.72, 0.095, "Smoke_Pale"),
        (-0.45, 0.22, 2.96, 0.135, "Smoke_Pale"),
        (-0.33, 0.26, 3.20, 0.175, "Mist_Pale"),
        (-0.17, 0.30, 3.43, 0.115, "Smoke_Pale"),
    ]):
        wp = M @ Vector((px, py, pz))
        geo.add_ico(tuple(wp), (rad * 1.05, rad, rad * 0.92), 2,
                    lambda c, i, nm, mname_=mname: mname_ if nm.z > -0.35 else "Mist_Pale",
                    seed=j * 2.3 + 0.8, jitter=0.10)

    # --- Arched front door ---
    door_profile = [(DOOR_X - DOOR_HW, FLOOR), (DOOR_X + DOOR_HW, FLOOR)]
    for s in range(1, 7):
        t = pi * s / 7.0
        door_profile.append((DOOR_X + DOOR_HW * cos(t), DOOR_SPRING + DOOR_HW * sin(t)))
    door_profile.extend([(DOOR_X - DOOR_HW, DOOR_SPRING), (DOOR_X - DOOR_HW, FLOOR)])
    # de-duplicate consecutive identical points
    prof = [door_profile[0]]
    for p in door_profile[1:]:
        if hypot(p[0] - prof[-1][0], p[1] - prof[-1][1]) > 1e-6:
            prof.append(p)
    if hypot(prof[0][0] - prof[-1][0], prof[0][1] - prof[-1][1]) < 1e-6:
        prof.pop()
    yf, yb = -HALF_D - 0.070, -HALF_D - 0.012
    o_front = geo.add_verts([tuple(M @ Vector((p[0], yf, p[1]))) for p in prof])
    o_back = geo.add_verts([tuple(M @ Vector((p[0], yb, p[1]))) for p in prof])
    zc = (FLOOR + DOOR_SPRING + DOOR_HW) / 2.0
    oc = geo.add_verts([tuple(M @ Vector((DOOR_X, yf, zc)))])
    npf = len(prof)
    # front fan: prof is CCW in (x,z) -> normal -Y
    for k in range(npf):
        k2 = (k + 1) % npf
        geo.add_face((oc, o_front + k, o_front + k2), "Door_Teal")
    # dark reveal rim behind the door
    for k in range(npf):
        k2 = (k + 1) % npf
        geo.add_face((o_front + k, o_back + k, o_back + k2, o_front + k2), "Door_Teal_Deep")

    # plank grooves on the door
    for gx in (-0.085, 0.085):
        h_top = DOOR_SPRING + sqrt(max(0.0, DOOR_HW ** 2 - gx ** 2)) - 0.02
        box((DOOR_X + gx, yf - 0.004, (FLOOR + h_top) / 2.0 + 0.015), (0.018, 0.012, h_top - FLOOR - 0.03), "Door_Teal_Deep")
    box((DOOR_X, yf - 0.004, FLOOR + 0.28), (DOOR_HW * 2.0 - 0.06, 0.012, 0.026), "Door_Teal_Hi")

    # Door frame: jambs + arch ring
    for sx in (-1, 1):
        box((DOOR_X + sx * (DOOR_HW + 0.040), -HALF_D - 0.035, (FLOOR + DOOR_SPRING) / 2.0), (0.082, 0.09, DOOR_SPRING - FLOOR + 0.02), "Timber_Light")
    outer_r = DOOR_HW + 0.080
    inner_r = DOOR_HW
    yfr = -HALF_D - 0.062
    segs = 8
    for s in range(segs):
        t0, t1 = pi * s / segs, pi * (s + 1) / segs
        inner_pts = [(DOOR_X + inner_r * cos(t0), DOOR_SPRING + inner_r * sin(t0)), (DOOR_X + inner_r * cos(t1), DOOR_SPRING + inner_r * sin(t1))]
        outer_pts = [(DOOR_X + outer_r * cos(t0), DOOR_SPRING + outer_r * sin(t0)), (DOOR_X + outer_r * cos(t1), DOOR_SPRING + outer_r * sin(t1))]
        pts = [Vector((inner_pts[0][0], yfr, inner_pts[0][1])), Vector((outer_pts[0][0], yfr, outer_pts[0][1])),
               Vector((outer_pts[1][0], yfr, outer_pts[1][1])), Vector((inner_pts[1][0], yfr, inner_pts[1][1]))]
        o = geo.add_verts([tuple(M @ p) for p in pts])
        geo.add_face((o, o + 1, o + 2, o + 3), "Timber_Light")
        # outer rim face toward the outside
        rim_pts = [Vector((outer_pts[0][0], yfr, outer_pts[0][1])), Vector((outer_pts[0][0], yb, outer_pts[0][1])),
                   Vector((outer_pts[1][0], yb, outer_pts[1][1])), Vector((outer_pts[1][0], yfr, outer_pts[1][1]))]
        o2 = geo.add_verts([tuple(M @ p) for p in rim_pts])
        geo.add_face((o2, o2 + 1, o2 + 2, o2 + 3), "Timber_Cocoa")
    # keystone at the top of the arch
    box((DOOR_X, -HALF_D - 0.078, DOOR_SPRING + outer_r - 0.015), (0.11, 0.075, 0.13), "Timber_Cocoa")

    # Knob + plate
    box((DOOR_X + 0.155, yf - 0.015, 0.68), (0.055, 0.024, 0.13), "Brass_Warm")
    kp = M @ Vector((DOOR_X + 0.155, yf - 0.050, 0.68))
    geo.add_ico(tuple(kp), (0.043, 0.043, 0.043), 1,
                lambda c, i, nm: "Brass_Warm", seed=9.1)

    # Wall lantern left of the door
    lx = DOOR_X - 0.46
    box((lx, -HALF_D - 0.045, 1.02), (0.045, 0.115, 0.04), "Timber_Dark")
    geo.add_beam(M, (lx, -HALF_D - 0.095, 1.02), (lx, -HALF_D - 0.105, 0.88), 0.022, 0.022, "Timber_Dark")
    box((lx, -HALF_D - 0.11, 0.86), (0.10, 0.10, 0.03), "Timber_Dark")
    box((lx, -HALF_D - 0.11, 0.945), (0.086, 0.086, 0.14), "Window_Glow")
    box((lx, -HALF_D - 0.11, 1.032), (0.135, 0.135, 0.038), "Timber_Cocoa")
    box((lx, -HALF_D - 0.11, 1.065), (0.04, 0.04, 0.045), "Timber_Dark")

    # --- Gable round window ---
    gwy = -HALF_D - 0.02
    gwz = 1.735
    gwr = 0.17
    for ring_r, ring_y, mat, y0_, y1_ in [(gwr, -HALF_D - 0.032, "Window_Glow", -HALF_D - 0.045, -HALF_D - 0.02)]:
        c3 = Vector((0.0, ring_y, gwz))
        c_off = geo.add_verts([tuple(M @ c3)])
        ring = []
        for s in range(14):
            t = TWO_PI * s / 14.0
            ring.append(tuple(M @ Vector((ring_r * cos(t), ring_y, gwz + ring_r * sin(t)))))
        or_ = geo.add_verts(ring)
        for s in range(14):
            s2 = (s + 1) % 14
            geo.add_face((c_off, or_ + s, or_ + s2), mat)  # faces -Y
    # frame ring
    y_fr = -HALF_D - 0.052
    for s in range(16):
        t0, t1 = TWO_PI * s / 16.0, TWO_PI * (s + 1) / 16.0
        pts = []
        for rr, yy in ((gwr, y_fr), (gwr + 0.065, y_fr), (gwr + 0.065, -HALF_D - 0.012), (gwr, -HALF_D - 0.012)):
            pts.append((rr * cos(t0), yy, gwz + rr * sin(t0)))
        pts2 = []
        for rr, yy in ((gwr, y_fr), (gwr + 0.065, y_fr), (gwr + 0.065, -HALF_D - 0.012), (gwr, -HALF_D - 0.012)):
            pts2.append((rr * cos(t1), yy, gwz + rr * sin(t1)))
        a = geo.add_verts([tuple(M @ Vector(p)) for p in pts])
        b = geo.add_verts([tuple(M @ Vector(p)) for p in pts2])
        # front ring face
        geo.add_face((a, a + 1, b + 1, b), "Timber_Light")
        # outer rim
        geo.add_face((a + 1, a + 2, b + 2, b + 1), "Timber_Cocoa")
    # mullions
    box((0.0, -HALF_D - 0.062, gwz), (0.028, 0.045, gwr * 2.0), "Timber_Cocoa")
    box((0.0, -HALF_D - 0.062, gwz), (gwr * 2.0, 0.045, 0.028), "Timber_Cocoa")

    # --- Side windows (right +X and left -X) with flower boxes ---
    for sx in (1, -1):
        wx = sx * (HALF_W + 0.035)
        wy, wz = 0.02, 0.95
        ww, wh = 0.38, 0.36
        box((sx * (HALF_W + 0.012), wy, wz), (0.03, ww, wh), "Window_Glow")
        # glass slightly proud panel + frame
        fx = sx * (HALF_W + 0.055)
        box((fx, wy, wz + wh / 2 + 0.035), (0.075, ww + 0.14, 0.07), "Timber_Light")
        box((fx + sx * 0.012, wy, wz - wh / 2 - 0.032), (0.13, ww + 0.16, 0.06), "Timber_Cocoa")
        box((fx, wy - ww / 2 - 0.035, wz), (0.075, 0.07, wh + 0.04), "Timber_Light")
        box((fx, wy + ww / 2 + 0.035, wz), (0.075, 0.07, wh + 0.04), "Timber_Light")
        # mullions
        box((sx * (HALF_W + 0.075), wy, wz), (0.045, 0.028, wh), "Timber_Cocoa")
        box((sx * (HALF_W + 0.075), wy, wz), (0.045, ww, 0.028), "Timber_Cocoa")
        # flower box
        fbx = sx * (HALF_W + 0.105)
        box((fbx, wy, wz - wh / 2 - 0.125), (0.15, 0.46, 0.125), "Timber_Light",
            ["Timber_Cocoa", "Timber_Dark", "Timber_Light", "Timber_Light", "Timber_Light", "Timber_Light"])
        petal_mats = ["Flower_Pink", "Flower_Cream", "Flower_Butter", "Flower_Lavender"]
        for k, fy in enumerate((-0.15, -0.05, 0.05, 0.15)):
            wp = M @ Vector((fbx + sx * 0.01, wy + fy, wz - wh / 2 - 0.045))
            geo.add_ico(tuple(wp), (0.085, 0.078, 0.075), 1,
                        lambda c, i, nm, kk=k: ("Leaf_Green", "Pine_Jade", "Grass_Sage")[(i + kk) % 3],
                        seed=k * 1.3 + sx * 0.7, jitter=0.16)
            fp = M @ Vector((fbx + sx * 0.035, wy + fy + 0.01 * sin(k), wz - wh / 2 + 0.035))
            geo.add_ico(tuple(fp), (0.045, 0.045, 0.038), 1,
                        lambda c, i, nm, kk=k: petal_mats[(kk + sx) % len(petal_mats)],
                        seed=k * 2.1 + sx, jitter=0.10)

    # --- Porch awning over the door ---
    aw_loc = (DOOR_X, -0.985, 1.285)
    aw_rot = (radians(16.0), 0.0, 0.0)
    lbox(aw_loc, aw_rot, (0, 0, 0), (0.98, 0.46, 0.065), "Roof_Rose",
         ["Roof_Deep", "Roof_Salmon", "Roof_Deep", "Roof_Deep", "Roof_Deep", "Roof_Deep"])
    # front trim strip
    geo.add_beam(M, (DOOR_X - 0.49, -1.205, 1.222), (DOOR_X + 0.49, -1.205, 1.222), 0.05, 0.075, "Timber_Cocoa")
    for sx in (-1, 1):
        bx = DOOR_X + sx * 0.37
        geo.add_beam(M, (bx, -HALF_D - 0.02, 1.035), (bx, -1.135, 1.225), 0.058, 0.068, "Timber_Cocoa")

    return geo.build("Cottage", collection, root)


# ---------------------------------------------------------------------------
# Pine trees, fence, stepping-stone path
# ---------------------------------------------------------------------------
def build_pine(collection, root, name, x, y, height, seed):
    rng = random.Random(seed)
    geo = Geo()
    z0 = terrain_h(x, y)
    # trunk
    sides = 6
    r_base = 0.052 * height
    r_top = 0.036 * height
    trunk_h = 0.40 * height
    base_ring = []
    top_ring = []
    for s in range(sides):
        t = TWO_PI * s / sides
        rr = r_base * (1.0 + 0.12 * (s % 2))
        base_ring.append((x + rr * cos(t), y + rr * sin(t), z0 - 0.14))
        top_ring.append((x + r_top * cos(t + 0.2), y + r_top * sin(t + 0.2), z0 + trunk_h))
    trunk_pal = ["Trunk_Warm", "Trunk_Light", "Trunk_Warm", "Trunk_Dark", "Trunk_Warm", "Trunk_Light"]
    offs_a = geo.add_verts(base_ring)
    offs_b = geo.add_verts(top_ring)
    for s in range(sides):
        s2 = (s + 1) % sides
        geo.add_face((offs_a + s, offs_a + s2, offs_b + s2, offs_b + s), trunk_pal[s % len(trunk_pal)])

    # stacked jagged cone tiers
    tiers = [
        (0.16, 0.60, 0.275, ["Pine_Teal", "Pine_Deep", "Pine_Jade", "Pine_Deep"]),
        (0.35, 0.78, 0.235, ["Pine_Jade", "Pine_Teal", "Pine_Deep", "Pine_Jade"]),
        (0.54, 0.94, 0.195, ["Pine_Mint", "Pine_Jade", "Pine_Teal", "Pine_Jade"]),
        (0.72, 1.025, 0.152, ["Pine_Lime", "Pine_Mint", "Pine_Jade", "Pine_Mint"]),
    ]
    ns = 9
    for ti, (bf, af, rf, pal) in enumerate(tiers):
        zb = z0 + height * bf
        za = z0 + height * af
        rad = height * rf
        phase = ti * 0.35 + rng.uniform(-0.1, 0.1)
        ring = []
        for s in range(ns):
            t = phase + TWO_PI * s / ns
            rr = rad * (1.0 + 0.16 * (s % 2) + rng.uniform(-0.03, 0.03))
            zz = zb + 0.03 * height * (0.5 if s % 2 else -0.5)
            ring.append((x + rr * cos(t), y + rr * sin(t), zz))
        apex = (x + rad * 0.05 * sin(ti * 2.1 + seed), y + rad * 0.05 * cos(ti * 1.7), za)
        # side faces + bottom cap
        oring = geo.add_verts(ring)
        oapex = geo.add_verts([apex])
        for s in range(ns):
            s2 = (s + 1) % ns
            m = pal[int(hash01(seed * 0.7 + s * 1.9, ti * 2.3) * len(pal)) % len(pal)]
            geo.add_face((oring + s, oring + s2, oapex), m)
        ocap = geo.add_verts([(x, y, zb + 0.055 * height)])
        for s in range(ns):
            s2 = (s + 1) % ns
            geo.add_face((ocap, oring + s2, oring + s), "Pine_Deep" if ti < 2 else "Pine_Teal")

    return geo.build(name, collection, root)


def fence_post_positions():
    return [boundary_pt(radians(a), 0.80) for a in (194.0, 212.0, 230.0, 247.0)]


def build_fence(collection, root):
    geo = Geo()
    posts = fence_post_positions()
    tops = []
    for k, (x, y) in enumerate(posts):
        z0 = terrain_h(x, y)
        mat = "Timber_Light" if k % 2 == 0 else "Timber_Warm" if "Timber_Warm" in MAT else "Timber_Light"
        geo.add_box(None, (x, y, z0 + 0.27), (0.095, 0.095, 0.68),
                    "Timber_Light", ["Timber_Cocoa", "Timber_Light", "Timber_Light", "Timber_Cocoa", "Timber_Cocoa", "Timber_Light"])
        # post cap
        geo.add_box(None, (x, y, z0 + 0.635), (0.135, 0.135, 0.045), "Timber_Light")
        geo.add_box(None, (x, y, z0 + 0.675), (0.075, 0.075, 0.04), "Timber_Cocoa")
        tops.append((x, y, z0))
    for k in range(len(posts) - 1):
        x1, y1, z1 = tops[k]
        x2, y2, z2 = tops[k + 1]
        for rail_i, (hfrac, w, t, mat) in enumerate([(0.34, 0.062, 0.07, "Timber_Light"), (0.535, 0.055, 0.062, "Timber_Cocoa")]):
            p1 = (x1, y1, z1 + hfrac)
            p2 = (x2, y2, z2 + hfrac)
            # extend slightly into posts
            d = (Vector(p2) - Vector(p1))
            d.normalize()
            geo.add_beam(None, Vector(p1) - d * 0.035, Vector(p2) + d * 0.035, w, t, mat)
    return geo.build("Fence", collection, root)


def catmull_rom(points, samples_per_seg=18):
    pts = [Vector((p[0], p[1], 0.0)) for p in points]
    ext = [pts[0] + (pts[0] - pts[1])] + pts + [pts[-1] + (pts[-1] - pts[-2])]
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            p = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            out.append((p.x, p.y))
    out.append((pts[-1].x, pts[-1].y))
    return out


def path_stone_positions():
    ctrl = [(-0.36, -0.74), (-0.08, -1.04), (0.34, -1.34), (0.62, -1.76), (0.42, -2.18), (-0.08, -2.44), (-0.62, -2.48), (-0.93, -2.40)]
    curve = catmull_rom(ctrl, 24)
    # walk along arc length, emitting a stone every ~0.34 m
    acc = 0.0
    next_at = 0.0
    positions = []
    prev = Vector((curve[0][0], curve[0][1], 0.0))
    for idx in range(1, len(curve)):
        cur = Vector((curve[idx][0], curve[idx][1], 0.0))
        seg = (cur - prev).length
        while acc + seg >= next_at:
            f = (next_at - acc) / seg if seg > 1e-9 else 0.0
            p = prev.lerp(cur, f)
            tangent = (cur - prev).normalized()
            positions.append((p.x, p.y, tangent.x, tangent.y, len(positions)))
            next_at += 0.355 if len(positions) % 3 else 0.33
        acc += seg
        prev = cur
    return positions


def build_path(collection, root, stone_positions):
    geo = Geo()
    rng = random.Random(7701)
    top_mats = ["Path_Cream", "Path_Lilac", "Path_Cream", "Path_Sand", "Path_Lilac"]
    side_mats = ["Path_Shadow", "Path_Sand", "Path_Shadow", "Path_Lilac"]
    for sx_, sy_, tx_, ty_, idx in stone_positions:
        # jitter stone sideways a touch for an organic stepping-stone rhythm
        off = (hash01(idx * 1.31) - 0.5) * 0.13
        x = sx_ - ty_ * off
        y = sy_ + tx_ * off
        th = terrain_h(x, y)
        z_bot = th - 0.075
        z_top = th + 0.055
        sides = 8 if idx % 2 == 0 else 9
        rot = rng.uniform(0, TWO_PI)
        rx = rng.uniform(0.19, 0.235) * (1.12 if idx == 0 else 1.0)
        ry = rng.uniform(0.145, 0.175)
        bot, top = [], []
        for s in range(sides):
            t = rot + TWO_PI * s / sides
            jr = 1.0 + 0.11 * (hash01(idx * 3.7 + s * 1.9) - 0.5) * 2.0
            ex = cos(t) * rx * jr
            ey = sin(t + 0.12) * ry * jr
            bot.append((x + ex * 0.90, y + ey * 0.90, z_bot))
            top.append((x + ex, y + ey, z_top))
        ob = geo.add_verts(bot)
        ot = geo.add_verts(top)
        for s in range(sides):
            s2 = (s + 1) % sides
            geo.add_face((ob + s, ob + s2, ot + s2, ot + s), side_mats[(s + idx) % len(side_mats)])
        # domed top fan
        oc = geo.add_verts([(x, y, z_top + 0.022)])
        for s in range(sides):
            s2 = (s + 1) % sides
            m = top_mats[(idx + s) % len(top_mats)]
            geo.add_face((oc, ot + s, ot + s2), m)
        # little companion pebble beside some stones
        if idx % 2 == 1:
            px = x + ty_ * rng.choice((-1, 1)) * rng.uniform(0.24, 0.30)
            py = y - tx_ * rng.choice((-1, 1)) * rng.uniform(0.20, 0.28)
            if pond_metric(px, py) > 1.45 and inside_island(px, py, 0.93):
                pth = terrain_h(px, py)
                geo.add_ico((px, py, pth + 0.025), (0.085, 0.07, 0.05), 1,
                            lambda c, i, nm, kk=idx: ("Path_Lilac", "Path_Cream", "Path_Sand")[(i + kk) % 3],
                            seed=idx * 1.3, rot_z=rng.uniform(0, TWO_PI), jitter=0.18)
    return geo.build("Stone_Path", collection, root)


# ---------------------------------------------------------------------------
# Satellite floating rocks
# ---------------------------------------------------------------------------
def build_floating_rock(collection, root, name, cx, cy, ztop, s, seed, tiny_flower=False):
    rng = random.Random(seed)
    geo = Geo()
    ns = 10
    phases = [rng.uniform(0, TWO_PI) for _ in range(3)]

    def rad_xy(w, f, jit=0.11, ph=0.0, row=0):
        j = 1.0 + jit * (0.6 * sin(2.0 * w + ph) + 0.4 * sin(3.0 * w + ph * 1.7)) + 0.05 * (hash01(w * 2.1 + row * 1.3, seed * 0.7) - 0.5)
        return cx + 1.32 * s * f * j * cos(w), cy + 0.98 * s * f * j * sin(w)

    # top rings: center, mid, rim
    w_list = [TWO_PI * i / ns for i in range(ns)]
    ring_mid, ring_rim = [], []
    for i, w in enumerate(w_list):
        x, y = rad_xy(w + 0.08 * sin(i * 1.7), 0.56, 0.07, phases[0], 0)
        ring_mid.append((x, y, ztop + 0.11 * s * (0.85 + 0.15 * sin(2 * w + phases[0]))))
        x, y = rad_xy(w, 1.0, 0.11, phases[0], 1)
        ring_rim.append((x, y, ztop + 0.035 * s * sin(3 * w + phases[1])))
    c_idx = geo.add_verts([(cx, cy, ztop + 0.15 * s)])
    om = geo.add_verts(ring_mid)
    or_ = geo.add_verts(ring_rim)
    grass_pool = ["Grass_Mint", "Grass_Medow" if False else "Grass_Meadow", "Grass_Lime", "Grass_Sage", "Grass_Meadow"]
    for i in range(ns):
        j = (i + 1) % ns
        geo.add_face((c_idx, om + i, om + j), grass_pool[i % len(grass_pool)])
        m1 = grass_pool[(i + 1) % len(grass_pool)]
        m2 = grass_pool[(i + 3) % len(grass_pool)]
        geo.add_face((om + i, or_ + i, or_ + j), m1)
        geo.add_face((om + i, or_ + j, om + j), m2)

    # rim lip and underside rows
    rim_r = [Vector((p[0], p[1], p[2])) for p in ring_rim]
    lip = []
    for i, w in enumerate(w_list):
        x, y = rad_xy(w, 1.05, 0.10, phases[0], 1)
        lip.append((x, y, rim_rim_z(ring_rim[i][2], ztop, s, 0.115)))
    geo.add_loft(ring_rim, lip, lambda i, k: "Grass_Deep" if (i + k) % 2 else "Grass_Teal")

    rows_spec = [(0.95, -0.22, 0.05), (0.80, -0.52, 0.08), (0.63, -0.85, 0.09), (0.45, -1.16, 0.10), (0.27, -1.44, 0.09), (0.12, -1.66, 0.06)]
    prev = lip
    soil_pal = ["Rock_Cream", "Rock_Peach", "Rock_Lilac", "Rock_Sand"]
    under_pal = [["Rock_Peach", "Rock_Lilac", "Rock_Sand", "Rock_Cream"],
                 ["Rock_Lilac", "Rock_Mauve", "Rock_Peach", "Rock_Sand"],
                 ["Rock_Lilac", "Rock_Periwinkle", "Rock_Mauve", "Rock_Slate"],
                 ["Rock_Mauve", "Rock_Periwinkle", "Rock_Indigo", "Rock_Mauve"],
                 ["Rock_Periwinkle", "Rock_Indigo", "Rock_Slate", "Rock_Lilac"],
                 ["Rock_Indigo", "Rock_Slate", "Rock_Mauve", "Rock_Periwinkle"]]
    for r_i, (fr, dz, amp) in enumerate(rows_spec):
        ring = []
        for i, w in enumerate(w_list):
            wj = w + r_i * 0.06
            x, y = rad_xy(wj, fr, 0.13, phases[1], r_i + 2)
            z = ztop + dz * s + amp * s * (0.6 * sin(2 * w + r_i * 1.2 + phases[2]) + 0.8 * (hash01(i * 1.7, r_i * 2.3 + seed) - 0.5))
            ring.append((x, y, z))
        pal = soil_pal if r_i == 0 else under_pal[min(r_i, len(under_pal) - 1)]
        geo.add_loft(prev, ring, lambda i, k, pal_=pal, r_i_=r_i: pal_[(i + k + r_i_) % len(pal_)])
        prev = ring
    tip = (cx + 0.13 * s * cos(phases[0]), cy - 0.11 * s + 0.10 * s * sin(phases[1]), ztop - 2.05 * s)
    op = geo.add_verts(prev)
    ot = geo.add_verts([tip])
    tip_pal = ["Rock_Indigo", "Rock_Mauve", "Rock_Slate", "Rock_Periwinkle"]
    for i in range(ns):
        j = (i + 1) % ns
        geo.add_face((op + i, op + j, ot), tip_pal[i % len(tip_pal)])

    if tiny_flower:
        fx, fy = cx - 0.18 * s, cy + 0.10 * s
        fz = ztop + 0.155 * s
        geo.add_beam(None, (fx, fy, fz - 0.01), (fx + 0.02, fy + 0.03, fz + 0.20 * s), 0.022, 0.022, "Leaf_Green")
        for k in range(5):
            a = TWO_PI * k / 5.0 + 0.4
            d = Vector((cos(a), sin(a), 0.0))
            sd = Vector((-sin(a), cos(a), 0.0))
            ct = Vector((fx + 0.02, fy + 0.03, fz + 0.20 * s))
            p1 = ct + d * 0.022 * s + sd * 0.03 * s
            p2 = ct + d * 0.022 * s - sd * 0.03 * s
            tip_p = ct + d * 0.11 * s + Vector((0, 0, 0.02 * s))
            o1 = geo.add_verts([tuple(ct), tuple(p1), tuple(tip_p)])
            geo.add_face((o1, o1 + 1, o1 + 2), "Flower_Pink")
            o2 = geo.add_verts([tuple(ct), tuple(tip_p), tuple(p2)])
            geo.add_face((o2, o2 + 1, o2 + 2), "Flower_Pink")

    return geo.build(name, collection, root)


def rim_rim_z(z_rim, ztop, s, drop):
    return z_rim - drop * s


# ---------------------------------------------------------------------------
# Mist, clouds and spray
# ---------------------------------------------------------------------------
def mist_mat(palette, seed):
    def fn(c, idx, nm):
        if nm.z > 0.45:
            return palette[0]
        if nm.z > -0.15:
            return palette[min(len(palette) - 1, 1 + int(hash01(idx * 1.7, seed) * 1.9))]
        return palette[-1]
    return fn


def build_mist(collection, root):
    geo = Geo()
    # Waterfall landing puffs
    white_pal = ["Mist_White", "Mist_Pale", "Mist_Sky"]
    pale_pal = ["Mist_Pale", "Mist_White", "Mist_Sky"]
    sky_pal = ["Mist_Sky", "Mist_Pale", "Mist_Pale"]
    puffs = [
        (3.56, -1.04, -2.66, (0.60, 0.52, 0.40), 2, white_pal, 1.0),
        (3.18, -0.84, -2.78, (0.44, 0.40, 0.32), 2, pale_pal, 2.0),
        (3.96, -1.10, -2.80, (0.50, 0.44, 0.34), 2, white_pal, 3.0),
        (3.50, -1.24, -3.00, (0.66, 0.54, 0.36), 2, pale_pal, 4.0),
        (3.90, -1.42, -3.10, (0.46, 0.40, 0.28), 2, sky_pal, 5.0),
        (3.04, -1.12, -3.04, (0.40, 0.36, 0.25), 2, sky_pal, 6.0),
        (3.38, -0.76, -2.96, (0.42, 0.36, 0.28), 1, pale_pal, 7.0),
        (3.10, -0.82, -2.78, (0.25, 0.23, 0.19), 2, pale_pal, 8.0),
        (4.10, -0.96, -2.80, (0.27, 0.24, 0.19), 2, pale_pal, 9.0),
        (3.56, -1.54, -2.94, (0.32, 0.26, 0.20), 2, sky_pal, 10.0),
    ]
    for x, y, z, rad, sub, pal, sd in puffs:
        geo.add_ico((x, y, z), rad, sub, mist_mat(pal, sd), seed=sd * 3.1, jitter=0.11)

    # Soft cloud bank under and behind the island
    clouds = [
        (-1.55, 0.42, -3.78, (0.80, 0.56, 0.34), 2, sky_pal, 11.0),
        (-2.12, 0.82, -3.92, (0.60, 0.48, 0.28), 2, pale_pal, 12.0),
        (-0.88, 0.92, -4.00, (0.54, 0.42, 0.26), 2, sky_pal, 13.0),
        (1.30, 1.05, -3.86, (0.68, 0.48, 0.30), 2, sky_pal, 14.0),
        (1.95, 0.78, -3.64, (0.50, 0.40, 0.25), 2, pale_pal, 15.0),
    ]
    for x, y, z, rad, sub, pal, sd in clouds:
        geo.add_ico((x, y, z), rad, sub, mist_mat(pal, sd), seed=sd * 1.9, jitter=0.09)

    return geo.build("Mist_Clouds", collection, root)


# ---------------------------------------------------------------------------
# Decor: bushes, boulders, flowers, grass tufts, shoreline stones
# ---------------------------------------------------------------------------
def cottage_local_xy(x, y):
    dx, dy = x - COTTAGE["x"], y - COTTAGE["y"]
    ca, sa = cos(-COTTAGE["rot"]), sin(-COTTAGE["rot"])
    return dx * ca - dy * sa, dx * sa + dy * ca


def is_clear_for_decor(x, y, path_stones, margin=1.0, allow_near_tree=0.28):
    if not inside_island(x, y, 0.90):
        return False
    if pond_metric(x, y) < 1.48 + 0.10 * margin:
        return False
    lx, ly = cottage_local_xy(x, y)
    if abs(lx) < 1.16 + 0.08 * margin and abs(ly) < 1.02 + 0.08 * margin:
        return False
    # path clearance
    for sx_, sy_, _, _, _ in path_stones:
        if hypot(x - sx_, y - sy_) < (0.33 + 0.10 * margin):
            return False
    # fence clearance
    posts = fence_post_positions()
    for k in range(len(posts) - 1):
        a = Vector((posts[k][0], posts[k][1], 0.0))
        b = Vector((posts[k + 1][0], posts[k + 1][1], 0.0))
        ab = b - a
        t = clamp((Vector((x, y, 0.0)) - a).dot(ab) / ab.length_squared)
        if (a + ab * t - Vector((x, y, 0.0))).length < (0.20 + 0.10 * margin):
            return False
    # tree trunks
    for tx_, ty_, _th in TREE_SPECS:
        if hypot(x - tx_, y - ty_) < allow_near_tree + 0.12 * margin:
            return False
    return True


TREE_SPECS = [(-3.02, 0.42, 2.94), (-0.12, 2.10, 2.58), (2.52, 1.22, 2.08)]
BUSH_SPECS = [(-1.78, -0.86, 0.27), (-0.08, 1.18, 0.30), (2.96, 0.56, 0.28), (-2.10, -1.08, 0.24), (1.02, 0.46, 0.23)]
BOULDER_SPECS = [(-2.82, 0.74, 0.23), (0.95, 2.02, 0.19), (2.92, 0.42, 0.20), (-0.48, -1.78, 0.14), (1.14, -2.36, 0.16), (-1.62, -2.12, 0.17)]


def build_decor(collection, root, path_stones):
    rng = random.Random(424242)
    geo = Geo()

    # Bushes (icosphere blobs, varied greens)
    bush_palettes = [
        ["Leaf_Green", "Pine_Jade", "Grass_Sage", "Grass_Deep"],
        ["Pine_Jade", "Leaf_Green", "Pine_Mint", "Grass_Sage"],
        ["Grass_Sage", "Pine_Teal", "Leaf_Green", "Pine_Deep"],
        ["Leaf_Green", "Grass_Sage", "Pine_Mint", "Pine_Jade"],
        ["Pine_Jade", "Grass_Sage", "Pine_Deep", "Leaf_Green"],
    ]
    for k, (x, y, rad) in enumerate(BUSH_SPECS):
        z0 = terrain_h(x, y)
        pal = bush_palettes[k % len(bush_palettes)]

        def bush_mat(c, i, nm, pal_=pal, kk=k):
            if nm.z > 0.35:
                return pal_[0 if hash01(i * 1.7, kk) > 0.4 else 1]
            if nm.z > -0.2:
                return pal_[2 if hash01(i * 2.3, kk + 1) > 0.45 else 0]
            return pal_[3]
        # main blob + one or two secondary lobes
        geo.add_ico((x, y, z0 + rad * 0.72), (rad * 1.05, rad * 0.98, rad * 0.86), 2, bush_mat, seed=k * 2.3 + 1.0, rot_z=k * 0.9, jitter=0.16, z_clip=z0 - 0.03)
        ox, oy = rad * 0.72 * cos(k * 1.7 + 0.4), rad * 0.72 * sin(k * 1.7 + 0.4)
        geo.add_ico((x + ox, y + oy, z0 + rad * 0.48), (rad * 0.68, rad * 0.64, rad * 0.56), 1, bush_mat, seed=k * 3.1 + 2.0, rot_z=k * 1.3, jitter=0.16, z_clip=z0 - 0.03)

    # Boulders (pastel stone blobs)
    boulder_pals = [
        ["Path_Lilac", "Stone_Base_Hi", "Stone_Base", "Stone_Base_Dark"],
        ["Stone_Base_Hi", "Path_Lilac", "Stone_Base", "Path_Shadow"],
        ["Path_Cream", "Path_Lilac", "Stone_Base", "Path_Shadow"],
        ["Path_Lilac", "Path_Cream", "Stone_Base_Hi", "Stone_Base_Dark"],
    ]
    for k, (x, y, rad) in enumerate(BOULDER_SPECS):
        z0 = terrain_h(x, y)
        pal = boulder_pals[k % len(boulder_pals)]

        def rock_mat(c, i, nm, pal_=pal, kk=k):
            if nm.z > 0.45:
                return pal_[1]
            if nm.z > -0.1:
                return pal_[0 if (i + kk) % 2 else 2]
            return pal_[3]
        geo.add_ico((x, y, z0 + rad * 0.50), (rad * 1.08, rad * 0.94, rad * 0.64), 1, rock_mat,
                    seed=k * 1.9 + 0.5, rot_z=k * 0.8 + 0.2, jitter=0.2, z_clip=z0 - 0.03)

    # Shoreline stones around the pond (leave the outflow channel open)
    shore_count = 11
    for k in range(shore_count):
        t = -0.05 + (TWO_PI - 0.10) * k / (shore_count - 1)
        # skip stones around the outflow lip so the spill channel stays clean
        if abs(angdiff(t, 0.0)) < 0.62:
            continue
        m = 1.035 + 0.02 * sin(k * 2.3)
        x = POND["cx"] + (POND["a"] * m * cos(t)) * POND_U.x + (POND["b"] * m * sin(t)) * POND_V.x
        y = POND["cy"] + (POND["a"] * m * cos(t)) * POND_U.y + (POND["b"] * m * sin(t)) * POND_V.y
        if footprint_frac(x, y) > 0.88:
            continue
        rad = rng.uniform(0.115, 0.185) * (1.15 if k % 3 == 0 else 1.0)
        z0 = terrain_h(x, y)
        pal = ["Path_Lilac", "Stone_Base_Hi", "Path_Cream", "Stone_Base_Dark"]
        geo.add_ico((x, y, z0 + rad * 0.35), (rad * 1.1, rad * 0.92, rad * 0.72), 1,
                    lambda c, i, nm, kk=k, p_=pal: p_[i % len(p_)] if nm.z < 0.55 else p_[(i + kk) % len(p_)],
                    seed=k * 1.37 + 3.0, rot_z=k * 1.1, jitter=0.20, z_clip=z0 - 0.035)

    # Grass tufts
    tuft_positions = []
    attempts = 0
    while len(tuft_positions) < 26 and attempts < 500:
        attempts += 1
        w = rng.uniform(0, TWO_PI)
        fr = sqrt(rng.uniform(0.0, 0.80))
        x, y = boundary_pt(w, fr)
        if is_clear_for_decor(x, y, path_stones, margin=0.55, allow_near_tree=0.25):
            tuft_positions.append((x, y))
    for k, (x, y) in enumerate(tuft_positions):
        z0 = terrain_h(x, y)
        for b in range(5):
            a = rng.uniform(0, TWO_PI)
            h = rng.uniform(0.11, 0.21)
            lean = rng.uniform(0.03, 0.10)
            w = 0.032
            base = Vector((x + 0.035 * cos(a + 1.2), y + 0.035 * sin(a + 1.2), z0 - 0.025))
            side = Vector((-sin(a), cos(a), 0.0)) * w
            tip = Vector((x + lean * cos(a), y + lean * sin(a), z0 + h))
            p1, p2 = base - side, base + side
            o = geo.add_verts([tuple(p1), tuple(p2), tuple(tip)])
            geo.add_face((o, o + 1, o + 2), ("Grass_Lime", "Grass_Mint", "Grass_Sage", "Grass_Lime", "Grass_Mint")[(b + k) % 5])

    # Flowers
    flower_mats = ["Flower_Pink", "Flower_Cream", "Flower_Butter", "Flower_Lavender"]
    flower_positions = []
    attempts = 0
    while len(flower_positions) < 20 and attempts < 900:
        attempts += 1
        w = rng.uniform(0, TWO_PI)
        fr = sqrt(rng.uniform(0.0, 0.84))
        x, y = boundary_pt(w, fr)
        if is_clear_for_decor(x, y, path_stones, margin=0.9, allow_near_tree=0.32):
            # keep flowers away from each other slightly
            if all(hypot(x - fx, y - fy) > 0.24 for fx, fy, _, _ in flower_positions):
                flower_positions.append((x, y, flower_mats[len(flower_positions) % 4], rng.uniform(0.0, 1.0)))
    for k, (x, y, pmat, rv) in enumerate(flower_positions):
        z0 = terrain_h(x, y)
        h = 0.13 + 0.085 * rv
        tx_ = x + 0.03 * cos(k * 1.9)
        ty_ = y + 0.03 * sin(k * 1.9)
        top = Vector((tx_, ty_, z0 + h))
        geo.add_beam(None, (x, y, z0 - 0.025), tuple(top), 0.022, 0.022, "Leaf_Green")
        rot = k * 1.13
        for p in range(5):
            a = TWO_PI * p / 5.0 + rot
            d = Vector((cos(a), sin(a), 0.0))
            sd = Vector((-sin(a), cos(a), 0.0))
            ct = top + Vector((0, 0, 0.012))
            s1 = ct + sd * 0.028 + d * 0.018
            s2 = ct - sd * 0.028 + d * 0.018
            tip = ct + d * 0.095 + Vector((0, 0, 0.02))
            o = geo.add_verts([tuple(ct), tuple(s1), tuple(tip), tuple(s2)])
            geo.add_face((o, o + 1, o + 2), pmat)
            geo.add_face((o, o + 2, o + 3), pmat)
        geo.add_ico(tuple(top + Vector((0, 0, 0.028))), (0.034, 0.034, 0.03), 1,
                    lambda c, i, nm: "Flower_Center", seed=k * 1.2 + 0.3, jitter=0.05)

    return geo.build("Decor", collection, root)


# ---------------------------------------------------------------------------
# Studio: world, lights, cameras
# ---------------------------------------------------------------------------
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
    # Flat sky-blue ambient for lighting; camera rays see the gradient Studio_Backdrop.
    world = bpy.data.worlds.new("Pastel_Sky_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (*hex_lin("#DCEBFF"), 1.0)
    bg.inputs["Strength"].default_value = 0.46


def setup_backdrop(studio):
    """Huge inward-facing gradient sphere visible only to camera rays."""
    mat = bpy.data.materials.new("Studio_Backdrop_Sky")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mapr = nt.nodes.new("ShaderNodeMapRange")
    mapr.inputs["From Min"].default_value = -8.5
    mapr.inputs["From Max"].default_value = 10.0
    mapr.inputs["To Min"].default_value = 0.0
    mapr.inputs["To Max"].default_value = 1.0
    mapr.clamp = True
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = 0.0
    cr.elements[0].color = (*hex_lin("#E9F6FE"), 1.0)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (*hex_lin("#86C7EF"), 1.0)
    for pos, hx in ((0.42, "#C4E7FA"), (0.74, "#A6DBF7")):
        el = cr.elements.new(pos)
        el.color = (*hex_lin(hx), 1.0)
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    nt.links.new(tex.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mapr.inputs["Value"])
    nt.links.new(mapr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])

    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=75.0)
    mesh = bpy.data.meshes.new("Studio_Backdrop_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("Studio_Backdrop", mesh)
    studio.objects.link(obj)
    obj.visible_camera = True
    obj.visible_diffuse = False
    obj.visible_glossy = False
    obj.visible_transmission = False
    obj.visible_volume_scatter = False
    obj.visible_shadow = False
    return obj


def add_light(collection, name, kind, loc, target, energy, color_hex, size=None, angle=None, radius=None):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = hex_lin(color_hex)
    if kind == "SUN" and angle is not None:
        data.angle = angle
    if kind == "AREA":
        data.shape = "DISK"
        data.size = size or 5.0
    if kind == "POINT":
        data.shadow_soft_size = radius or 0.06
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = loc
    direction = Vector(loc) - Vector(target)
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    return obj


def setup_studio(scene, island_collection):
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)
    setup_backdrop(studio)

    # Key sun: warm soft light from front-right-top
    add_light(studio, "Key_Sun", "SUN", (4.5, -5.2, 7.2), (0, 0, 0), 1.88, "#FFF2DE", angle=radians(10.0))
    # Cool fill from front-left
    add_light(studio, "Fill_Sky", "AREA", (-3.8, -6.0, 3.6), (0.0, 0.0, -0.2), 80.0, "#D4E8FF", size=7.5)
    # Cool rim from back-left to pop the silhouette
    add_light(studio, "Rim_Cool", "AREA", (-5.4, 4.2, 4.6), (0.0, 0.0, 0.0), 130.0, "#C4DEFF", size=6.0)
    # Warm bounce from low front-left for pastel underside
    add_light(studio, "Bounce_Warm", "AREA", (-4.0, -3.2, -2.0), (0.0, 0.0, -1.4), 55.0, "#FFE3CC", size=6.0)

    # Cozy lantern + window spill lights (small, subtle)
    M = cottage_matrix()
    lp = M @ Vector((DOOR_X - 0.46, -HALF_D - 0.20, 0.94))
    add_light(studio, "Lantern_Glow", "POINT", tuple(lp), (lp.x, lp.y - 1, lp.z), 4.0, "#FFD489", radius=0.05)
    wp = M @ Vector((HALF_W + 0.24, 0.02, 0.95))
    add_light(studio, "Window_Glow_Light", "POINT", tuple(wp), (wp.x + 1, wp.y, wp.z), 3.0, "#FFE0A0", radius=0.08)

    # --- Cameras ---
    # Hero: orthographic isometric camera
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    cam["res_x"] = 1600
    cam["res_y"] = 1000
    cam["exposure"] = 0.0
    hero_dir = Vector((1.0, -0.94, 0.80)).normalized()
    cam.rotation_euler = hero_dir.to_track_quat("Z", "Y").to_euler()
    fit_ortho_camera(cam, hero_dir, island_collection, aspect=1.6, margin=1.075)

    # Detail camera: 3/4 close-up of cottage and pines (perspective)
    cam_d = bpy.data.cameras.new("Cam_Detail")
    cam_d.lens = 58.0
    cam_do = bpy.data.objects.new("Cam_Detail", cam_d)
    studio.objects.link(cam_do)
    cam_do["res_x"] = 1600
    cam_do["res_y"] = 1000
    cam_do["exposure"] = 0.0
    cam_d.clip_start = 0.1
    cam_d.clip_end = 200.0
    d_target = Vector((-0.40, 0.55, 1.00))
    d_dir = Vector((0.92, -0.86, 0.47)).normalized()
    d_pos = d_target + d_dir * 12.6
    cam_do.location = d_pos
    cam_do.rotation_euler = (d_pos - d_target).to_track_quat("Z", "Y").to_euler()

    # Waterfall camera: square three-quarter shot of pond, spill, mist and underside
    cam_w = bpy.data.cameras.new("Cam_Waterfall")
    cam_w.lens = 50.0
    cam_wo = bpy.data.objects.new("Cam_Waterfall", cam_w)
    studio.objects.link(cam_wo)
    cam_wo["res_x"] = 1200
    cam_wo["res_y"] = 1200
    cam_wo["exposure"] = 0.0
    cam_w.clip_start = 0.1
    cam_w.clip_end = 200.0
    w_target = Vector((0.25, -0.25, -0.45))
    w_dir = Vector((0.86, -0.90, 0.38)).normalized()
    w_pos = w_target + w_dir * 14.2
    cam_wo.location = w_pos
    cam_wo.rotation_euler = (w_pos - w_target).to_track_quat("Z", "Y").to_euler()

    # High three-quarter camera showing the full top layout
    cam_t = bpy.data.cameras.new("Cam_Top")
    cam_t.lens = 50.0
    cam_to = bpy.data.objects.new("Cam_Top", cam_t)
    studio.objects.link(cam_to)
    cam_to["res_x"] = 1400
    cam_to["res_y"] = 1000
    cam_to["exposure"] = 0.0
    cam_t.clip_start = 0.1
    cam_t.clip_end = 200.0
    t_target = Vector((0.20, -0.15, -0.25))
    t_dir = Vector((0.36, -0.44, 1.0)).normalized()
    t_pos = t_target + t_dir * 18.2
    cam_to.location = t_pos
    cam_to.rotation_euler = (t_pos - t_target).to_track_quat("Z", "Y").to_euler()

    scene.camera = cam
    return studio, cam


def fit_ortho_camera(cam_obj, direction, collection, aspect=1.6, margin=1.11):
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
    cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    print(f"ORTHO_FIT center_screen=({cx:.2f},{cy:.2f}) width={width:.2f} height={height:.2f} scale={cam_obj.data.ortho_scale:.2f}")
    print(f"ORTHO_BOUNDS x[{minx:.2f},{maxx:.2f}] y[{miny:.2f},{maxy:.2f}]")


def setup_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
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
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "Pastel Isle"

    build_materials()
    island = bpy.data.collections.new("FloatingIsland")
    scene.collection.children.link(island)
    root = bpy.data.objects.new("FloatingIsland", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.4
    island.objects.link(root)

    build_island(island, root)
    build_pond(island, root)
    build_waterfall(island, root)
    build_cottage(island, root)
    for k, (tx_, ty_, th) in enumerate(TREE_SPECS, start=1):
        build_pine(island, root, f"Pine_{k}", tx_, ty_, th, seed=k * 3.17 + 1.0)
    build_fence(island, root)
    stone_positions = path_stone_positions()
    build_path(island, root, stone_positions)
    rocks = [
        ("FloatingRock_1", -4.36, -0.05, -0.35, 0.64, 11.0, False),
        ("FloatingRock_2", -1.55, -3.05, -1.55, 0.45, 12.0, False),
        ("FloatingRock_3", 4.48, 1.38, 0.62, 0.55, 13.0, True),
        ("FloatingRock_4", 4.25, 0.16, -1.35, 0.60, 14.0, False),
        ("FloatingRock_5", 1.05, -3.25, -1.60, 0.42, 15.0, False),
    ]
    for name, rx, ry, rz, rs, sd, tf in rocks:
        build_floating_rock(island, root, name, rx, ry, rz, rs, sd, tiny_flower=tf)
    build_mist(island, root)
    build_decor(island, root, stone_positions)

    setup_world(scene)
    setup_studio(scene, island)
    setup_render(scene)

    bpy.context.view_layer.update()

    # Print a compact summary
    tris = 0
    objs = [o for o in island.all_objects if o.type == "MESH"]
    for o in objs:
        o.data.calc_loop_triangles()
        tris += len(o.data.loop_triangles)
    print("DIORAMA objects", len(objs), "triangles", tris, "materials", len(bpy.data.materials))
    bpy.ops.wm.save_as_mainfile(filepath=SCENE_FILE)
    print("SAVED", SCENE_FILE)


if __name__ == "__main__":
    main()
