"""Build Sakura Summit Shrine: a procedural low-poly Japanese mountain-shrine diorama.

Run:  Blender -b --factory-startup --python scripts/build_shrine.py

Everything on the floating island is generated from code: the faceted rock base
with coloured strata tapering to a jagged tip, the terraced terrain, a 14-step
winding stone staircase, a vermilion torii gate exactly 0.60 m tall, a small
shrine with a curved two-tier teal roof, two stone lanterns with shared emissive
cores, a twisting cherry tree carrying 28 faceted pink blossom clusters, and 150
fallen petals scattered by a live Geometry Nodes modifier ("Petal Scatter (GN)")
with exposed Density, Seed and Count inputs.

The render-only `Studio` collection holds the twilight backdrop, the low golden
sun (15 deg elevation), cool fills, the two warm lantern point lights and all
cameras. Only the `MountainShrine` collection goes to model.glb.
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector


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


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQ2 = math.sqrt(2.0)
TAU = 2.0 * math.pi
RAD = math.radians

# ---------------------------------------------------------------------------
# Palette: name -> (hex, roughness, metallic, emission hex or None, emission strength)
# ---------------------------------------------------------------------------
PALETTE = {
    # shrine + torii lacquer
    "Vermilion": ("#E44A30", 0.58, 0.0, None, 0.0),
    "Vermilion_Deep": ("#BC3324", 0.62, 0.0, None, 0.0),
    "Vermilion_Dark": ("#8E241D", 0.70, 0.0, None, 0.0),
    # teal copper roofs
    "Roof_Deep": ("#16666F", 0.55, 0.0, None, 0.0),
    "Roof_Teal": ("#229699", 0.52, 0.0, None, 0.0),
    "Roof_Jade": ("#3FBFB0", 0.50, 0.0, None, 0.0),
    "Roof_Mint": ("#78DFC8", 0.48, 0.0, None, 0.0),
    "Roof_Fascia": ("#0F4E5A", 0.62, 0.0, None, 0.0),
    "Roof_Soffit": ("#3A2A33", 0.80, 0.0, None, 0.0),
    # metals
    "Gold_Bright": ("#FFD36B", 0.30, 0.85, None, 0.0),
    "Gold_Warm": ("#F2B84A", 0.36, 0.80, None, 0.0),
    "Gold_Deep": ("#C48A2E", 0.42, 0.75, None, 0.0),
    # walls, wood, paper
    "Wall_Cream": ("#F2DFC0", 0.82, 0.0, None, 0.0),
    "Wall_Shadow": ("#D6BC97", 0.84, 0.0, None, 0.0),
    "Wood_Dark": ("#472B2A", 0.78, 0.0, None, 0.0),
    "Wood_Red": ("#78392D", 0.74, 0.0, None, 0.0),
    "Wood_Mid": ("#6B4636", 0.78, 0.0, None, 0.0),
    "Wood_Light": ("#9B6B4A", 0.76, 0.0, None, 0.0),
    "Ema_Wood": ("#D9B682", 0.78, 0.0, None, 0.0),
    "Paper_White": ("#FBF4E4", 0.86, 0.0, None, 0.0),
    "Straw_Rope": ("#D8BC86", 0.88, 0.0, None, 0.0),
    # stone
    "Stone_Base_A": ("#BDB4A4", 0.86, 0.0, None, 0.0),
    "Stone_Base_B": ("#938C82", 0.88, 0.0, None, 0.0),
    "Stone_Step_Top_A": ("#D6CBB6", 0.86, 0.0, None, 0.0),
    "Stone_Step_Top_B": ("#AEA494", 0.88, 0.0, None, 0.0),
    "Stone_Step_Side_A": ("#736E68", 0.90, 0.0, None, 0.0),
    "Stone_Step_Side_B": ("#5E5A55", 0.90, 0.0, None, 0.0),
    "Stone_Lantern_A": ("#BDB5A3", 0.86, 0.0, None, 0.0),
    "Stone_Lantern_B": ("#8C887E", 0.88, 0.0, None, 0.0),
    "Stone_Lantern_Moss": ("#78826C", 0.90, 0.0, None, 0.0),
    "Stone_Rock_A": ("#9E9490", 0.88, 0.0, None, 0.0),
    "Stone_Rock_B": ("#7C747B", 0.90, 0.0, None, 0.0),
    "Stone_Rock_Warm": ("#B79B8A", 0.86, 0.0, None, 0.0),
    # ground
    "Ground_Gravel_A": ("#D0BC9E", 0.92, 0.0, None, 0.0),
    "Ground_Gravel_B": ("#BAA68C", 0.92, 0.0, None, 0.0),
    "Grass_Deep": ("#3B7350", 0.90, 0.0, None, 0.0),
    "Grass_Mid": ("#55925A", 0.88, 0.0, None, 0.0),
    "Grass_Light": ("#7CB662", 0.86, 0.0, None, 0.0),
    "Grass_Sun": ("#A0C466", 0.84, 0.0, None, 0.0),
    "Grass_Moss": ("#467C5E", 0.90, 0.0, None, 0.0),
    "Grass_Dry": ("#B7A566", 0.88, 0.0, None, 0.0),
    "Soil_Warm": ("#96684F", 0.90, 0.0, None, 0.0),
    "Soil_Dark": ("#6F4C42", 0.92, 0.0, None, 0.0),
    # rock strata under the floating island
    "Rock_Sun": ("#F0A070", 0.86, 0.0, None, 0.0),
    "Rock_Peach": ("#E58D70", 0.86, 0.0, None, 0.0),
    "Rock_Rose": ("#DA708C", 0.86, 0.0, None, 0.0),
    "Rock_Terracotta": ("#C25A68", 0.88, 0.0, None, 0.0),
    "Rock_Plum": ("#A05696", 0.88, 0.0, None, 0.0),
    "Rock_Mauve": ("#8258A8", 0.88, 0.0, None, 0.0),
    "Rock_Violet": ("#6656B0", 0.88, 0.0, None, 0.0),
    "Rock_Indigo": ("#554B9A", 0.88, 0.0, None, 0.0),
    "Rock_Slate": ("#3D4084", 0.88, 0.0, None, 0.0),
    "Rock_Deep": ("#2B2E64", 0.88, 0.0, None, 0.0),
    "Rock_Tip": ("#1D2048", 0.88, 0.0, None, 0.0),
    # sakura
    "Sakura_Deep": ("#CC3A76", 0.74, 0.0, None, 0.0),
    "Sakura_Rose": ("#F0588F", 0.72, 0.0, None, 0.0),
    "Sakura_Pink": ("#FF84B2", 0.70, 0.0, None, 0.0),
    "Sakura_Blush": ("#FFA3C6", 0.70, 0.0, None, 0.0),
    "Sakura_Pale": ("#FFC6DC", 0.68, 0.0, None, 0.0),
    "Petal_Rose": ("#FF6FA6", 0.70, 0.0, None, 0.0),
    "Petal_Pink": ("#FF96BE", 0.70, 0.0, None, 0.0),
    "Petal_Pale": ("#FFBED6", 0.70, 0.0, None, 0.0),
    "Bark_Dark": ("#4A3038", 0.88, 0.0, None, 0.0),
    "Bark_Mid": ("#6C4A50", 0.86, 0.0, None, 0.0),
    "Bark_Hi": ("#8E6260", 0.84, 0.0, None, 0.0),
    # leaves and flowers
    "Leaf_Deep": ("#2E5D49", 0.86, 0.0, None, 0.0),
    "Leaf_Mid": ("#4C8857", 0.84, 0.0, None, 0.0),
    "Leaf_Light": ("#7DB55F", 0.82, 0.0, None, 0.0),
    "Flower_Yellow": ("#FFD75E", 0.70, 0.0, None, 0.0),
    "Flower_White": ("#FFF1E0", 0.72, 0.0, None, 0.0),
    "Flower_Coral": ("#FF7E7E", 0.70, 0.0, None, 0.0),
    "Flower_Violet": ("#B48CFF", 0.70, 0.0, None, 0.0),
    # emissive glows (also exported as glTF emissive materials)
    "Lantern_Glow": ("#FFE2AE", 0.45, 0.0, "#FFA63F", 7.5),
    "Shoji_Glow": ("#FFE7BC", 0.60, 0.0, "#FFC36A", 3.0),
    "Scatter_Guide": ("#D85C8A", 0.90, 0.0, None, 0.0),
}

MAT = {}
MAT_INFO = {}


def lin(hex_color, alpha=1.0):
    """sRGB hex -> linear RGBA."""
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], alpha)


def make_materials():
    for name, (hexc, rough, metal, emit, strength) in PALETTE.items():
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = lin(hexc)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if emit:
            bsdf.inputs["Emission Color"].default_value = lin(emit)
            bsdf.inputs["Emission Strength"].default_value = strength
        else:
            bsdf.inputs["Emission Strength"].default_value = 0.0
        mat.diffuse_color = lin(hexc)
        mat.use_backface_culling = False
        MAT[name] = mat
        MAT_INFO[name] = {"hex": hexc, "roughness": rough, "metallic": metal,
                          "emission": emit, "emission_strength": strength}


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def smoothstep(e0, e1, x):
    if e0 == e1:
        return 0.0 if x < e0 else 1.0
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def uw_to_xy(u, w):
    return ((u - w) / SQ2, (u + w) / SQ2)


def xy_to_uw(x, y):
    return ((x + y) / SQ2, (y - x) / SQ2)


_ICO = {}


def ico_template(subdiv):
    if subdiv in _ICO:
        return _ICO[subdiv]
    t = (1.0 + math.sqrt(5.0)) / 2.0
    v = [Vector(p).normalized() for p in [
        (-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
        (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
         (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
         (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for _ in range(max(0, subdiv - 1)):
        cache = {}
        nf = []

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                v.append((v[a] + v[b]).normalized())
                cache[key] = len(v) - 1
            return cache[key]

        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    _ICO[subdiv] = (v, f)
    return v, f


class MB:
    """Tiny mesh builder: vertices + (indices, material name) faces."""

    def __init__(self):
        self.v = []
        self.f = []

    def add(self, p):
        self.v.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.v) - 1

    def face(self, idx, mat):
        self.f.append((tuple(idx), mat))

    def tris(self, idx, mat):
        self.f.append((tuple(idx), mat))

    def tri_count(self):
        return sum(len(f) - 2 for f, _ in self.f)

    def build(self, name, coll, *, parent=None, location=(0, 0, 0), rot_z=0.0,
              recalc=True, quiet=False):
        mats = []
        for _, m in self.f:
            if m not in mats:
                mats.append(m)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.v, [], [f for f, _ in self.f])
        mesh.update()
        for m in mats:
            mesh.materials.append(MAT[m])
        idx_of = {m: i for i, m in enumerate(mats)}
        for poly, (_, m) in zip(mesh.polygons, self.f):
            poly.material_index = idx_of[m]
            poly.use_smooth = False
        if recalc:
            bm = bmesh.new()
            bm.from_mesh(mesh)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="FIXED", ngon_method="EAR_CLIP")
            bm.to_mesh(mesh)
            bm.free()
            for poly in mesh.polygons:
                poly.use_smooth = False
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        coll.objects.link(obj)
        obj.location = Vector(location)
        obj.rotation_euler = Euler((0.0, 0.0, rot_z), "XYZ")
        if parent is not None:
            obj.parent = parent
        if not quiet:
            print(f"  built {name}: {len(self.v)} verts, {len(self.f)} faces, {self.tri_count()} tris")
        return obj


def mb_box(mb, center, size, mat, *, rot_z=0.0, M=None, top_mat=None, bottom_mat=None,
           side_mat=None, skip_bottom=False, skip_top=False):
    cx, cy, cz = center
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c, s = math.cos(rot_z), math.sin(rot_z)
    corners = []
    for dz in (-sz, sz):
        for dy in (-sy, sy):
            for dx in (-sx, sx):
                x, y, z = dx, dy, dz
                px = cx + x * c - y * s
                py = cy + x * s + y * c
                pz = cz + z
                p = Vector((px, py, pz))
                if M is not None:
                    p = M @ p
                corners.append(mb.add(p))
    b = corners
    top = top_mat or mat
    bot = bottom_mat or mat
    side = side_mat or mat
    # index layout: [z-] 0..3 (x-,y-),(x+,y-),(x-,y+),(x+,y+); [z+] 4..7
    if not skip_bottom:
        mb.face((b[0], b[1], b[3], b[2]), bot)
    if not skip_top:
        mb.face((b[4], b[6], b[7], b[5]), top)
    mb.face((b[0], b[4], b[5], b[1]), side)   # -y
    mb.face((b[2], b[3], b[7], b[6]), side)   # +y
    mb.face((b[0], b[2], b[6], b[4]), side)   # -x
    mb.face((b[1], b[5], b[7], b[3]), side)   # +x
    return b


def _basis(axis):
    a = Vector(axis).normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(a.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = a.cross(ref)
    if u.length < 1e-6:
        u = Vector((1.0, 0.0, 0.0))
    u.normalize()
    v = a.cross(u).normalized()
    return u, v


def mb_tube(mb, pts, radii, sides, mats, *, cap_start=True, cap_end=True, phase=0.0,
            M=None, scale_xy=None):
    """Low-poly tube through `pts` with per-ring radii; mats is a name or list per segment."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if isinstance(mats, str):
        mats = [mats] * (n - 1)
    rings = []
    # parallel transport frames
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = (pts[i + 1] - pts[i - 1])
        tangents.append(t.normalized())
    u, v = _basis(tangents[0])
    for i in range(n):
        t = tangents[i]
        if i > 0:
            # transport previous u onto plane of new tangent
            u = (u - t * u.dot(t))
            if u.length < 1e-6:
                u, v = _basis(t)
            else:
                u.normalize()
            v = t.cross(u).normalized()
        ring = []
        for k in range(sides):
            ang = phase + TAU * k / sides
            r = radii[i]
            sx, sy = (scale_xy[i] if scale_xy else (1.0, 1.0))
            p = pts[i] + u * (math.cos(ang) * r * sx) + v * (math.sin(ang) * r * sy)
            if M is not None:
                p = M @ p
            ring.append(mb.add(p))
        rings.append(ring)
    for i in range(n - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.face((a[k], a[k2], b[k2], b[k]), mats[i])
    if cap_start:
        c = mb.add(Vector(pts[0]) if M is None else M @ Vector(pts[0]))
        for k in range(sides):
            mb.face((c, rings[0][(k + 1) % sides], rings[0][k]), mats[0])
    if cap_end:
        c = mb.add(Vector(pts[-1]) if M is None else M @ Vector(pts[-1]))
        for k in range(sides):
            mb.face((c, rings[-1][k], rings[-1][(k + 1) % sides]), mats[-1])
    return rings


def mb_prism(mb, p0, p1, r0, r1, sides, mat, *, caps=True, phase=0.0, M=None, scale_xy=None):
    return mb_tube(mb, [p0, p1], [r0, r1], sides, mat, cap_start=caps, cap_end=caps,
                   phase=phase, M=M, scale_xy=scale_xy)


def mb_blob(mb, center, radii, mat, *, subdiv=1, rng=None, jitter=0.0, rot=None,
            mat_fn=None):
    """Faceted ellipsoid from a subdivided icosahedron. Returns (first_vert, n_verts)."""
    tv, tf = ico_template(subdiv)
    c = Vector(center)
    rv = Vector(radii)
    if rot is None:
        R = Matrix.Identity(3)
    elif isinstance(rot, Matrix):
        R = rot.to_3x3()
    elif isinstance(rot, (Euler, Quaternion)):
        R = rot.to_matrix()
    else:
        R = Euler(rot, "XYZ").to_matrix()
    first = len(mb.v)
    world_pts = []
    for p in tv:
        q = Vector((p.x * rv.x, p.y * rv.y, p.z * rv.z))
        if jitter and rng is not None:
            q *= 1.0 + rng.uniform(-jitter, jitter)
        q = R @ q
        wp = c + q
        world_pts.append(wp)
        mb.add(wp)
    for a, b, cc in tf:
        m = mat
        if mat_fn is not None:
            nrm = (world_pts[b] - world_pts[a]).cross(world_pts[cc] - world_pts[a])
            cen = (world_pts[a] + world_pts[b] + world_pts[cc]) / 3.0
            m = mat_fn(cen, nrm)
        mb.face((first + a, first + b, first + cc), m)
    return first, len(tv)


def mb_ring_band(mb, lower, upper, mat, *, sides=None):
    """Connect two closed rings of vertex indices with quads."""
    n = len(lower)
    for k in range(n):
        k2 = (k + 1) % n
        mb.face((lower[k], lower[k2], upper[k2], upper[k]), mat)


def mb_gem(mb, center, radii, mat, *, rot_z=0.0):
    """8-triangle octahedron gem (cheap petals, buds, studs)."""
    c = Vector(center)
    rx, ry, rz = radii
    cs, sn = math.cos(rot_z), math.sin(rot_z)

    def P(x, y, z):
        return (c.x + x * cs - y * sn, c.y + x * sn + y * cs, c.z + z)

    px = mb.add(P(rx, 0, 0)); nx = mb.add(P(-rx, 0, 0))
    py = mb.add(P(0, ry, 0)); ny = mb.add(P(0, -ry, 0))
    pz = mb.add(P(0, 0, rz)); nz = mb.add(P(0, 0, -rz))
    for a, b in ((px, py), (py, nx), (nx, ny), (ny, px)):
        mb.face((a, b, pz), mat)
        mb.face((b, a, nz), mat)


# ===========================================================================
# PART 1: layout constants, stair path, terrain height field, island + rock
# ===========================================================================
SEED = 271
N_SECTORS = 36
RIM_U = 0.885
Z_MEADOW = 0.026
Z_SUMMIT = 0.46
Z_START = 0.045
RISE_TOTAL = Z_SUMMIT - Z_START
STEP_RISE = RISE_TOTAL / 14.0
STEP_CLEAR_DROP = 0.034
N_STEPS = 14
TIP_Z = -1.46


def rim_radius(theta):
    return (RIM_U + 0.026 * math.sin(2 * theta + 0.4) + 0.020 * math.sin(3 * theta + 1.3)
            + 0.018 * math.sin(5 * theta + 0.2) - 0.016 * math.cos(4 * theta))


# Stair path control points in (u, w) screen-plan coordinates: foot at front
# right, bulging right, then swinging back left to the summit landing.
STAIR_UV_CTRL = [(0.240, -0.620), (0.440, -0.500), (0.520, -0.360),
                 (0.420, -0.240), (0.325, -0.197), (0.252, -0.078)]
STAIR_XY_CTRL = [uw_to_xy(u, w) for u, w in STAIR_UV_CTRL]
STAIR_TOP_XY = STAIR_XY_CTRL[-1]          # top (14th) step centre at the summit
STAIR_FOOT_XY = STAIR_XY_CTRL[0]


def _catmull_rom_dense(ctrl, per_seg=160):
    ext = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    pts = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = (Vector(ext[i - 1]), Vector(ext[i]), Vector(ext[i + 1]), Vector(ext[i + 2]))
        for k in range(per_seg):
            t = k / per_seg
            t2, t3 = t * t, t * t * t
            p = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                       + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            pts.append(p)
    pts.append(Vector(ext[-2]))
    return pts


def _resample_polyline(pts, n):
    cum = [0.0]
    for a, b in zip(pts[:-1], pts[1:]):
        cum.append(cum[-1] + (b - a).length)
    total = cum[-1]
    out = []
    j = 0
    for i in range(n):
        target = total * i / (n - 1)
        while j < len(cum) - 2 and cum[j + 1] < target:
            j += 1
        seg = cum[j + 1] - cum[j]
        f = 0.0 if seg < 1e-12 else (target - cum[j]) / seg
        p = pts[j].lerp(pts[j + 1], min(1.0, max(0.0, f)))
        out.append((p.x, p.y, target / total))
    return out


_RAW_PATH = _catmull_rom_dense(STAIR_XY_CTRL)
PATH_N = 241
PATH = _resample_polyline(_RAW_PATH, PATH_N)
PATH_LEN = sum(math.hypot(PATH[i + 1][0] - PATH[i][0], PATH[i + 1][1] - PATH[i][1])
               for i in range(PATH_N - 1))


def path_at(s):
    """Point and unit tangent at arc fraction s in [0, 1]."""
    s = min(1.0, max(0.0, s))
    f = s * (PATH_N - 1)
    i = min(PATH_N - 2, int(f))
    t = f - i
    x = PATH[i][0] * (1 - t) + PATH[i + 1][0] * t
    y = PATH[i][1] * (1 - t) + PATH[i + 1][1] * t
    tx = PATH[i + 1][0] - PATH[i][0]
    ty = PATH[i + 1][1] - PATH[i][1]
    L = math.hypot(tx, ty) or 1.0
    return x, y, tx / L, ty / L


def nearest_path(x, y):
    """Brute-force nearest stair-path sample: returns (s, distance)."""
    best_d2 = 1e18
    best_s = 0.0
    for px, py, s in PATH:
        d2 = (px - x) ** 2 + (py - y) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_s = s
    return best_s, math.sqrt(best_d2)


SHRINE_XY = (-0.10, 0.19)
S_UV = xy_to_uw(*SHRINE_XY)
SHRINE_ROT = math.atan2(STAIR_TOP_XY[1] - SHRINE_XY[1], STAIR_TOP_XY[0] - SHRINE_XY[0])


HILL_AU, HILL_AW = 0.62, 0.44          # plateau/bluff ellipse radii in (u, w)
HILL_R0, HILL_R1 = 0.62, 1.90          # plateau core -> meadow falloff in ellipse units


def z_hill(x, y):
    u, w = xy_to_uw(x, y)
    du = u - S_UV[0]
    dw = w - S_UV[1]
    r = math.hypot(du / HILL_AU, dw / HILL_AW)
    s = smoothstep(HILL_R0, HILL_R1, r)
    z = Z_MEADOW + (Z_SUMMIT - Z_MEADOW) * (1.0 - s)
    bump = (0.018 * math.sin(u * 8.5 + 1.3) * math.cos(w * 7.5 - 0.4)
            + 0.008 * math.sin(u * 17.0 + w * 13.0))
    z += bump * (4.0 * s * (1.0 - s))
    return z


def z_terrain(x, y):
    zh = z_hill(x, y)
    s, d = nearest_path(x, y)
    zc = Z_START + s * RISE_TOTAL - STEP_CLEAR_DROP
    wgt = 1.0 - smoothstep(0.24, 0.58, d)
    return zh * (1.0 - wgt) + zc * wgt


def rim_rho(x, y):
    u, w = xy_to_uw(x, y)
    r = math.hypot(u, w)
    th = math.atan2(w, u)
    return r / rim_radius(th)


# ---------------------------------------------------------------------------
# Floating island: faceted terrain top, grass lip, strata rock, satellite rocks
# ---------------------------------------------------------------------------
RING_FR = [0.13, 0.27, 0.41, 0.54, 0.66, 0.77, 0.86, 0.94, 1.0]
GRASS_CYCLE = ["Grass_Mid", "Grass_Light", "Grass_Deep", "Grass_Moss", "Grass_Sun", "Grass_Light"]


def build_island(coll, root):
    rng = random.Random(SEED + 1)
    mb = MB()
    n = N_SECTORS
    # --- terrain top vertices (center + rings)
    center_z = z_terrain(*uw_to_xy(0.0, 0.0))
    center = mb.add((0.0, 0.0, center_z))
    rings = []
    for ri, rf in enumerate(RING_FR):
        ring = []
        for k in range(n):
            th = TAU * k / n
            R = rim_radius(th)
            if ri < len(RING_FR) - 1:
                # organic jitter for interior rings only; the rim stays a clean outline
                th_j = th + rng.uniform(-0.035, 0.035)
                rf_j = rf + rng.uniform(-0.018, 0.018)
                R_j = rim_radius(th_j)
            else:
                th_j, rf_j, R_j = th, 1.0, R
            u = rf_j * R_j * math.cos(th_j)
            w = rf_j * R_j * math.sin(th_j)
            x, y = uw_to_xy(u, w)
            z = z_terrain(x, y)
            ring.append(mb.add((x, y, z)))
        rings.append(ring)

    top_faces = []  # (tri indices tuple, material)

    def grass_material(u, w, rho, z):
        if rho > 0.93:
            return "Grass_Moss" if (int(abs(u * 37 + w * 53) * 10) % 2) else "Grass_Deep"
        h = 0.5 + 0.5 * math.sin(u * 9.1 + w * 6.7 + 0.9) * math.cos(w * 8.3 - u * 4.1 + 0.3)
        h = 0.62 * h + 0.38 * rng.random()
        if h < 0.18:
            return "Grass_Deep"
        if h < 0.38:
            return "Grass_Moss"
        if h < 0.60:
            return "Grass_Mid"
        if h < 0.80:
            return "Grass_Light"
        if h < 0.93:
            return "Grass_Sun"
        return "Grass_Dry"

    def ground_material(pts):
        c = Vector((0, 0, 0))
        for p in pts:
            c += Vector(mb.v[p])
        c /= len(pts)
        u, w = xy_to_uw(c.x, c.y)
        rho = rim_rho(c.x, c.y)
        du, dw = u - S_UV[0], w - S_UV[1]
        r_e = math.hypot(du / HILL_AU, dw / HILL_AW)
        # summit shrine court: raked warm gravel with mottled patches
        if r_e < 0.50:
            return "Ground_Gravel_A" if ((int(abs(u * 31 + w * 47) * 7)) % 3) else "Ground_Gravel_B"
        if r_e < 0.60:
            if rng.random() < 0.65:
                return "Ground_Gravel_B" if rng.random() < 0.5 else "Ground_Gravel_A"
            return grass_material(u, w, rho, c.z)
        # oak-warm soil under the cherry tree and along the rim shoulder
        tdx, tdy = c.x - TREE_XY[0], c.y - TREE_XY[1]
        if tdx * tdx + tdy * tdy < 0.12 ** 2 and rng.random() < 0.7:
            return "Soil_Warm" if rng.random() < 0.5 else "Soil_Dark"
        if rho > 0.955:
            return "Soil_Warm" if rng.random() < 0.6 else "Grass_Deep"
        return grass_material(u, w, rho, c.z)

    # center fan
    for k in range(n):
        a, b = rings[0][k], rings[0][(k + 1) % n]
        mat = ground_material((center, a, b))
        mb.face((center, a, b), mat)
        top_faces.append(((center, a, b), mat))
    # ring bands, alternating diagonals
    for ri in range(len(rings) - 1):
        lo, hi = rings[ri], rings[ri + 1]
        for k in range(n):
            k2 = (k + 1) % n
            if (ri + k) % 2 == 0:
                tris = [(lo[k], hi[k], lo[k2]), (lo[k2], hi[k], hi[k2])]
            else:
                tris = [(lo[k], hi[k], hi[k2]), (lo[k], hi[k2], lo[k2])]
            for tr in tris:
                mat = ground_material(tr)
                mb.face(tr, mat)
                top_faces.append((tr, mat))

    # --- grass lip: overhanging skirt ring then soil band
    outer_rim = rings[-1]
    lip_r = []
    for k in range(n):
        th = TAU * k / n
        th_j = th + rng.uniform(-0.02, 0.02)
        rr = rim_radius(th_j) * (1.035 + rng.uniform(-0.012, 0.012))
        u, w = rr * math.cos(th_j), rr * math.sin(th_j)
        x, y = uw_to_xy(u, w)
        z = z_terrain(x, y) - 0.040 - rng.uniform(0.0, 0.024)
        lip_r.append(mb.add((x, y, z)))
    for k in range(n):
        k2 = (k + 1) % n
        mb.face((outer_rim[k], lip_r[k], lip_r[k2], outer_rim[k2]),
                "Grass_Moss" if k % 3 else "Grass_Deep")
    # soil band under the lip
    soil_top = lip_r
    soil_bot = []
    for k in range(n):
        th = TAU * k / n
        rr = rim_radius(th) * (0.985 + rng.uniform(-0.012, 0.012))
        u, w = rr * math.cos(th), rr * math.sin(th)
        x, y = uw_to_xy(u, w)
        z = z_terrain(*uw_to_xy(rim_radius(th) * math.cos(th), rim_radius(th) * math.sin(th))) - 0.145 - rng.uniform(0.0, 0.03)
        soil_bot.append(mb.add((x, y, z)))
    for k in range(n):
        k2 = (k + 1) % n
        mb.face((soil_top[k], soil_bot[k], soil_bot[k2], soil_top[k2]),
                "Soil_Dark" if k % 2 else "Rock_Terracotta")

    # --- rock underside: descending twisted strata rings to a jagged tip
    # (z, radius factor, twist rad, jitter)
    # (z, radius factor, twist rad, jitter, camera-ward drift in w)
    strata = [
        (-0.20, 0.970, 0.00, 0.035, 0.000),
        (-0.40, 0.895, 0.06, 0.060, 0.000),
        (-0.59, 0.765, 0.13, 0.078, -0.010),
        (-0.76, 0.610, 0.21, 0.082, -0.030),
        (-0.92, 0.455, 0.30, 0.076, -0.055),
        (-1.06, 0.315, 0.40, 0.070, -0.080),
        (-1.18, 0.190, 0.50, 0.062, -0.100),
        (-1.28, 0.092, 0.60, 0.070, -0.112),
    ]
    STRATA_MATS = [
        ["Rock_Sun", "Rock_Peach"],
        ["Rock_Peach", "Rock_Rose"],
        ["Rock_Rose", "Rock_Terracotta"],
        ["Rock_Terracotta", "Rock_Plum"],
        ["Rock_Plum", "Rock_Mauve"],
        ["Rock_Mauve", "Rock_Violet"],
        ["Rock_Violet", "Rock_Indigo"],
        ["Rock_Indigo", "Rock_Slate"],
        ["Rock_Slate", "Rock_Deep"],
    ]
    prev_ring = soil_bot
    rock_rings = []
    for ri, (zr, rf, tw, jit, drift) in enumerate(strata):
        ring = []
        for k in range(n):
            th = TAU * k / n
            # facet ridges: alternate sectors pushed in/out for a chiselled rock silhouette
            ridge = 1.0 + 0.075 * math.sin(3 * th + ri * 0.9) + 0.045 * math.sin(5 * th - ri * 0.6)
            if (k + ri) % 2 == 0:
                ridge += 0.045
            rr = rim_radius(th + tw) * rf * ridge * (1.0 + rng.uniform(-jit, jit) * 0.55)
            u, w = rr * math.cos(th + tw), rr * math.sin(th + tw) + drift
            x, y = uw_to_xy(u, w)
            z = zr + rng.uniform(-0.035, 0.035) - 0.012 * math.cos(2 * th + ri * 0.7)
            ring.append(mb.add((x, y, z)))
        rock_rings.append(ring)
        mats = STRATA_MATS[ri]
        for k in range(n):
            k2 = (k + 1) % n
            if (ri + k) % 3 == 0:
                tris = [(prev_ring[k], ring[k], prev_ring[k2]), (prev_ring[k2], ring[k], ring[k2])]
            else:
                tris = [(prev_ring[k], ring[k], ring[k2]), (prev_ring[k], ring[k2], prev_ring[k2])]
            for ti, tr in enumerate(tris):
                # colour by average ring depth + facet index
                m = mats[(k + ti + ri) % 2] if ri < len(STRATA_MATS) - 1 else mats[(k + ti) % 2]
                mb.face(tr, m)
        prev_ring = ring

    # central hanging spike + four jagged teeth around it
    tip_uv = (0.028, -0.132)
    tip_x, tip_y = uw_to_xy(*tip_uv)
    tip = mb.add((tip_x, tip_y, TIP_Z))
    last = rock_rings[-1]
    for k in range(n):
        k2 = (k + 1) % n
        mb.face((last[k], tip, last[k2]), ["Rock_Slate", "Rock_Deep", "Rock_Tip"][k % 3])
    # a few jagged hanging teeth under the lower rings
    rng_t = random.Random(SEED + 77)
    for ti, (uz, rd, zb, drop) in enumerate([(0.0, 0.36, -0.94, 0.19), (1.9, 0.30, -1.04, 0.16),
                                              (3.5, 0.37, -0.91, 0.19), (4.7, 0.23, -1.12, 0.15),
                                              (5.6, 0.18, -1.18, 0.13)]):
        u0, w0 = rd * 0.85 * math.cos(uz), rd * 0.85 * math.sin(uz)
        bx, by = uw_to_xy(u0, w0)
        base_r = 0.050 + 0.018 * rng_t.random()
        apex = (bx * 1.06 + 0.012, by * 1.06 - 0.008, zb - drop)
        # 4-sided shard with a wider base
        pts = []
        for k in range(4):
            th = TAU * k / 4 + uz
            pts.append((bx + base_r * math.cos(th), by + base_r * math.sin(th), zb))
        ids = [mb.add(p) for p in pts]
        ap = mb.add(apex)
        for k in range(4):
            mb.face((ids[k], ids[(k + 1) % 4], ap), "Rock_Deep" if (k + ti) % 2 else "Rock_Indigo")
        mb.face((ids[3], ids[2], ids[1], ids[0]), "Rock_Slate")

    # stretch so world plan width of the grassy top lands on ~1.80 m
    obj = mb.build("Rock_Base", coll, parent=root)
    # move geometry into world coordinates with object at origin: done, location = 0
    print(f"  island top tris {len(top_faces)}, base total {mb.tri_count()}")

    # --- three small satellite rocks drifting beside the underside
    sat_defs = [((0.95, -0.20), -0.46, 0.092, 3), ((-0.90, 0.30), -0.40, 0.082, 5), ((0.82, -0.52), -0.52, 0.066, 7)]
    for si, ((su, sw), sz, sc, seed_off) in enumerate(sat_defs):
        sx, sy = uw_to_xy(su, sw)
        r2 = random.Random(SEED + 300 + seed_off)
        mb2 = MB()
        m = 8
        ring_top, ring_mid, ring_low = [], [], []
        for k in range(m):
            th = TAU * k / m
            rr = 1.0 + 0.16 * math.sin(3 * th + si) - 0.10 * math.cos(2 * th)
            ring_top.append(mb2.add((sc * rr * math.cos(th), sc * rr * 0.9 * math.sin(th), 0.0)))
            ring_mid.append(mb2.add((sc * 0.74 * rr * math.cos(th + 0.1), sc * 0.68 * rr * math.sin(th + 0.1), -sc * 0.55)))
            ring_low.append(mb2.add((sc * 0.32 * rr * math.cos(th + 0.22), sc * 0.30 * rr * math.sin(th + 0.22), -sc * 1.05 + 0.02 * r2.uniform(-1, 1))))
        ctop = mb2.add((0.0, 0.0, sc * 0.16))
        tip2 = mb2.add((sc * 0.14, -sc * 0.10, -sc * 1.70))
        for k in range(m):
            k2 = (k + 1) % m
            mb2.face((ctop, ring_top[k], ring_top[k2]), "Grass_Mid" if k % 2 else "Grass_Light")
            mb2.face((ring_top[k], ring_mid[k], ring_mid[k2], ring_top[k2]), "Rock_Peach" if k % 2 else "Rock_Terracotta")
            mb2.face((ring_mid[k], ring_low[k], ring_low[k2], ring_mid[k2]), "Rock_Plum" if k % 2 else "Rock_Violet")
            mb2.face((ring_low[k], tip2, ring_low[k2]), "Rock_Indigo" if k % 2 else "Rock_Slate")
        mb2.build(f"FloatingRock_{si + 1}", coll, parent=root, location=(sx, sy, sz), quiet=True)
    print("  built 3 satellite rocks")
    return obj, top_faces


# TREE_XY is read by ground_material above; defined here before build_island runs.
TREE_XY = (-0.537, -0.141)

# ===========================================================================
# PART 2: staircase, torii, lanterns, shrine, ema rack, cherry tree, decor
# ===========================================================================
def build_stairs(coll, root, guides):
    """14 discrete stone steps winding up the spur; also builds the keep-out proxy."""
    rng = random.Random(SEED + 21)
    step_defs = []
    keep = MB()
    for i in range(1, N_STEPS + 1):
        s = (i - 0.5) / N_STEPS
        px, py, tx, ty = path_at(s)
        top_z = Z_START + i * STEP_RISE
        yaw = math.atan2(-tx, ty)
        W = 0.356 + rng.uniform(-0.010, 0.010) + (0.008 if i % 2 else 0.0)
        D = 0.084
        H = 0.120
        mb = MB()
        c_full = [(-W / 2, -D / 2), (W / 2, -D / 2), (W / 2, D / 2), (-W / 2, D / 2)]
        ix, iy = 0.009, 0.011
        c_top = [(-W / 2 + ix, -D / 2 + iy), (W / 2 - ix, -D / 2 + iy),
                 (W / 2 - ix, D / 2 - iy), (-W / 2 + ix, D / 2 - iy)]
        z_bot, z_mid, z_top = -H, -0.024, 0.0
        b = [mb.add((x, y, z_bot)) for x, y in c_full]
        m = [mb.add((x, y, z_mid)) for x, y in c_full]
        t = [mb.add((x, y, z_top)) for x, y in c_top]
        side_mat = "Stone_Step_Side_A" if i % 2 else "Stone_Step_Side_B"
        top_mat = "Stone_Step_Top_A" if i % 2 else "Stone_Step_Top_B"
        cham_mat = "Stone_Step_Top_B" if i % 2 else "Stone_Step_Top_A"
        for k in range(4):
            k2 = (k + 1) % 4
            mb.face((b[k], b[k2], m[k2], m[k]), side_mat)
            mb.face((m[k], m[k2], t[k2], t[k]), cham_mat)
        mb.face((t[0], t[1], t[2], t[3]), top_mat)
        mb.face((b[3], b[2], b[1], b[0]), side_mat)
        name = f"Step_{i:02d}"
        obj = mb.build(name, coll, parent=root, location=(px, py, top_z), rot_z=yaw, quiet=True)
        step_defs.append({"name": name, "i": i, "x": px, "y": py, "z_top": top_z, "yaw": yaw,
                          "width": W, "depth": D, "height": H, "s": s})
        # keep-out proxy copy (world space, exact step boxes)
        c, sn = math.cos(yaw), math.sin(yaw)
        base = len(keep.v)
        for lx, ly, lz in mb.v:
            wx = px + lx * c - ly * sn
            wy = py + lx * sn + ly * c
            keep.add((wx, wy, top_z + lz))
        for idxs, mat in mb.f:
            keep.face(tuple(base + q for q in idxs), mat)
    kobj = keep.build("Stair_Keepout", guides, recalc=True, quiet=True)
    kobj.hide_render = True
    kobj.display_type = "WIRE"
    print(f"  built {N_STEPS} steps; path length {PATH_LEN:.3f} m, run {PATH_LEN / N_STEPS:.4f} m, "
          f"rise {STEP_RISE:.4f} m, top step z {Z_START + N_STEPS * STEP_RISE:.3f}")
    return step_defs, kobj


# ---------------------------------------------------------------------------
# Torii gate: local X = span, local Y = through the gate, local Z = up
# ---------------------------------------------------------------------------
TORII_TARGET_H = 0.600


def build_torii(coll, root):
    fx, fy, ftx, fty = path_at(0.0)
    cx = fx - 0.085 * ftx
    cy = fy - 0.085 * fty
    z0 = z_terrain(cx, cy) - 0.004
    rot = RAD(-6.0)
    mb = MB()
    # pillars: slight inward lean (uchikorobi)
    for sgn in (-1.0, 1.0):
        mb_tube(mb, [(sgn * 0.150, 0.0, 0.0), (sgn * 0.150, 0.0, 0.028), (sgn * 0.128, 0.0, 0.470)],
                [0.028, 0.028, 0.022], 8, "Vermilion", phase=0.2)
        # black base collar + footing stone
        mb_prism(mb, (sgn * 0.150, 0.0, 0.0), (sgn * 0.150, 0.0, 0.040), 0.040, 0.034, 8,
                 "Stone_Step_Side_B", caps=True, phase=0.2)
        mb_prism(mb, (sgn * 0.150, 0.0, 0.040), (sgn * 0.150, 0.0, 0.062), 0.033, 0.031, 8,
                 "Vermilion_Dark", caps=True, phase=0.2)
    # nuki (lower tie beam) with protruding ends and wedges
    mb_box(mb, (0.0, 0.0, 0.336), (0.462, 0.030, 0.036), "Vermilion")
    for sgn in (-1.0, 1.0):
        for off in (0.112, 0.190):
            mb_box(mb, (sgn * off, 0.0, 0.336), (0.015, 0.054, 0.036), "Vermilion_Dark")
    # gakuzuka (centre tablet strut) with cream plaque and gold emblem front/back
    mb_box(mb, (0.0, 0.0, 0.402), (0.074, 0.028, 0.104), "Vermilion")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.0, sy * 0.018, 0.402), (0.048, 0.008, 0.072), "Ema_Wood")
        mb_box(mb, (0.0, sy * 0.024, 0.405), (0.022, 0.006, 0.026), "Gold_Bright")
    # shimaki (second lintel)
    mb_box(mb, (0.0, 0.0, 0.471), (0.405, 0.038, 0.038), "Vermilion_Deep")
    # kasagi (top lintel): nine stations, ends sweep upward
    stations = [-0.285, -0.222, -0.150, -0.076, 0.0, 0.076, 0.150, 0.222, 0.285]
    hh, hd_c, hd_e = 0.026, 0.031, 0.026
    rings = []
    for x in stations:
        t = abs(x) / 0.285
        zc = 0.542 + 0.032 * (t ** 2.4)
        hd = hd_c + (hd_e - hd_c) * t
        rings.append([mb.add((x, -hd, zc - hh)), mb.add((x, hd, zc - hh)),
                      mb.add((x, hd, zc + hh)), mb.add((x, -hd, zc + hh))])
    for a, b in zip(rings[:-1], rings[1:]):
        mb.face((a[0], a[1], b[1], b[0]), "Vermilion_Deep")   # underside
        mb.face((a[1], a[2], b[2], b[1]), "Vermilion")        # +y face
        mb.face((a[2], a[3], b[3], b[2]), "Vermilion")        # top
        mb.face((a[3], a[0], b[0], b[3]), "Vermilion")        # -y face
    mb.face((rings[0][0], rings[0][3], rings[0][2], rings[0][1]), "Vermilion_Deep")
    mb.face((rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]), "Vermilion_Deep")
    obj = mb.build("Torii_Gate", coll, parent=root, location=(cx, cy, z0), rot_z=rot)
    mesh = obj.data
    zmax = max(v.co.z for v in mesh.vertices)
    zmin = min(v.co.z for v in mesh.vertices)
    print(f"  torii centre ({cx:.3f},{cy:.3f},{z0:.3f}) rot {math.degrees(rot):.2f} deg; local z {zmin:.4f}..{zmax:.4f}")
    return {"obj": obj, "xy": (cx, cy), "z0": z0, "rot": rot, "height": zmax - zmin, "path_rad": RAD(-6.0)}


# ---------------------------------------------------------------------------
# Stone lantern (toro): emissive firebox core shared by both lanterns
# ---------------------------------------------------------------------------
def build_lantern(name, coll, root, xy, phase_deg):
    x, y = xy
    z0 = z_terrain(x, y) - 0.012
    mb = MB()
    oct_phase = RAD(22.5)
    # mossy base plinth, collar, shaft, platform
    mb_prism(mb, (0, 0, -0.03), (0, 0, 0.048), 0.110, 0.100, 8, "Stone_Lantern_Moss", phase=oct_phase)
    mb_prism(mb, (0, 0, 0.048), (0, 0, 0.078), 0.078, 0.064, 8, "Stone_Lantern_A", phase=oct_phase)
    mb_prism(mb, (0, 0, 0.078), (0, 0, 0.226), 0.044, 0.038, 8, "Stone_Lantern_B", phase=oct_phase)
    mb_prism(mb, (0, 0, 0.140), (0, 0, 0.162), 0.056, 0.056, 8, "Stone_Lantern_A", phase=oct_phase)
    mb_prism(mb, (0, 0, 0.226), (0, 0, 0.272), 0.060, 0.094, 8, "Stone_Lantern_A", phase=oct_phase)
    mb_prism(mb, (0, 0, 0.272), (0, 0, 0.288), 0.094, 0.076, 8, "Stone_Lantern_B", phase=oct_phase)
    # firebox: emissive octagonal core + four stone corner posts + rims
    mb_prism(mb, (0, 0, 0.284), (0, 0, 0.372), 0.066, 0.066, 8, "Lantern_Glow", phase=oct_phase)
    for k in range(4):
        a = RAD(45.0 + 90.0 * k)
        mb_box(mb, (0.067 * math.cos(a), 0.067 * math.sin(a), 0.328), (0.021, 0.021, 0.092),
               "Stone_Lantern_A", rot_z=a)
    # eave underside and curved cap roof
    mb_prism(mb, (0, 0, 0.366), (0, 0, 0.378), 0.100, 0.138, 8, "Stone_Lantern_B", phase=oct_phase)
    mb_tube(mb, [(0, 0, 0.378), (0, 0, 0.398), (0, 0, 0.430), (0, 0, 0.466)],
            [0.138, 0.118, 0.080, 0.030], 8, ["Stone_Lantern_A", "Stone_Lantern_A", "Stone_Lantern_B"],
            cap_start=False, cap_end=True, phase=oct_phase)
    # finial jewel + tip
    mb_blob(mb, (0, 0, 0.486), (0.026, 0.026, 0.026), "Stone_Lantern_A", subdiv=1)
    mb_prism(mb, (0, 0, 0.500), (0, 0, 0.536), 0.014, 0.003, 6, "Stone_Lantern_B")
    obj = mb.build(name, coll, parent=root, location=(x, y, z0), rot_z=RAD(phase_deg))
    core = (x, y, z0 + 0.329)
    print(f"  {name} at ({x:.3f},{y:.3f},{z0:.3f}); core {tuple(round(v, 3) for v in core)}")
    return {"obj": obj, "core": core, "xy": (x, y), "z0": z0}


# ---------------------------------------------------------------------------
# Curved pagoda-style roof tiers
# ---------------------------------------------------------------------------
def _perimeter_ring(mb, cx, cy, ax, ay, f, z_base, lift, *, segs=6, pow_corner=2.3, pow_lift=2.2):
    ids = []
    for side in range(4):
        for t in range(segs):
            along = -1.0 + 2.0 * (t / segs)
            if side == 0:
                px_, py_ = ax * f, ay * f * along
            elif side == 1:
                px_, py_ = -ax * f * along, ay * f
            elif side == 2:
                px_, py_ = -ax * f, -ay * f * along
            else:
                px_, py_ = ax * f * along, -ay * f
            pz = z_base + lift * (abs(along) ** pow_corner)
            ids.append(mb.add((cx + px_, cy + py_, pz)))
    return ids


def add_curved_roof(mb, cx, cy, ax, ay, z_eave, corner_lift, rings, band_mats, *,
                    segs=6, fascia=0.024, soffit_inner=0.68, soffit_drop=0.044,
                    fascia_mat="Roof_Fascia", soffit_mat="Roof_Soffit",
                    ridge_mat="Gold_Warm", ridge_r=(0.017, 0.015, 0.013, 0.011, 0.010),
                    top_cap_mat=None):
    """rings: [(f, dz)] eave -> top; band_mats: one material per ring band."""
    P = 4 * segs
    ring_ids = []
    for (f, dz) in rings:
        ring_ids.append(_perimeter_ring(mb, cx, cy, ax, ay, f, z_eave + dz,
                                        corner_lift * (f ** 2.2), segs=segs))
    for k in range(len(rings) - 1):
        a, b = ring_ids[k], ring_ids[k + 1]
        mat = band_mats[k]
        for j in range(P):
            j2 = (j + 1) % P
            mb.face((a[j], a[j2], b[j2], b[j]), mat)
    # fascia thickness at the eave
    eave = ring_ids[0]
    fas = []
    for j in range(P):
        vx, vy, vz = mb.v[eave[j]]
        fas.append(mb.add((vx, vy, vz - fascia)))
    for j in range(P):
        j2 = (j + 1) % P
        mb.face((eave[j2], eave[j], fas[j], fas[j2]), fascia_mat)
    # soffit underside: from fascia bottom inward to a ring tucked under the roof shell
    def dz_at(f):
        for k in range(len(rings) - 1):
            f0, d0 = rings[k]
            f1, d1 = rings[k + 1]
            if f1 <= f <= f0:
                t = (f0 - f) / (f0 - f1)
                return d0 + (d1 - d0) * t
        return rings[-1][1]

    sof = _perimeter_ring(mb, cx, cy, ax, ay, soffit_inner,
                          z_eave + dz_at(soffit_inner) - soffit_drop, corner_lift * 0.25, segs=segs)
    for j in range(P):
        j2 = (j + 1) % P
        mb.face((fas[j], fas[j2], sof[j2], sof[j]), soffit_mat)
    # hip ridges along the four diagonals
    for csx, csy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        pts = []
        radii = []
        for ri, (f, dz) in enumerate(rings):
            pts.append((cx + csx * ax * f * 1.045 if ri == 0 else cx + csx * ax * f,
                        cy + csy * ay * f * 1.045 if ri == 0 else cy + csy * ay * f,
                        z_eave + dz + corner_lift * (f ** 2.2) + (0.014 if ri == 0 else 0.007)))
            radii.append(ridge_r[min(ri, len(ridge_r) - 1)] * (1.15 if ri == 0 else 1.0))
        mb_tube(mb, pts, radii, 4, ridge_mat, cap_start=True, cap_end=True, phase=RAD(45))
    if top_cap_mat:
        top = ring_ids[-1]
        mb.face((top[0], top[segs], top[2 * segs], top[3 * segs]), top_cap_mat)


# ---------------------------------------------------------------------------
# Shrine: local frame origin on the summit court under the shrine centre,
# local +X = front, +Z = up. Objects carry the summit location + rotation.
# ---------------------------------------------------------------------------
def build_shrine(coll, root):
    loc = (SHRINE_XY[0], SHRINE_XY[1], Z_SUMMIT)
    rot = SHRINE_ROT
    out = {}

    # ---- Shrine_Base (plinth, cap slab, two front steps)
    mb = MB()
    mb_box(mb, (-0.04, 0.0, 0.006), (0.50, 0.60, 0.165), "Stone_Base_B", side_mat="Stone_Base_B")
    mb_box(mb, (-0.04, 0.0, 0.108), (0.58, 0.66, 0.036), "Stone_Base_B", top_mat="Stone_Base_A")
    mb_box(mb, (0.339, 0.0, 0.004), (0.078, 0.24, 0.092), "Stone_Base_B", top_mat="Stone_Step_Top_A")
    mb_box(mb, (0.276, 0.0, 0.036), (0.074, 0.22, 0.108), "Stone_Base_B", top_mat="Stone_Step_Top_B")
    # little stone cheek blocks flanking the steps
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.30, sy * 0.128, 0.04), (0.16, 0.035, 0.13), "Stone_Base_B", top_mat="Stone_Base_A")
    out["Shrine_Base"] = mb.build("Shrine_Base", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Body (veranda, walls, lattice, pillars, brackets, clerestory drum)
    mb = MB()
    # veranda planks (alternating tones)
    y_strips = [-0.192, -0.096, 0.0, 0.096, 0.192]
    for i, ys in enumerate(y_strips):
        mb_box(mb, (0.200, ys, 0.142), (0.19, 0.092, 0.032), "Wood_Mid",
               top_mat="Wood_Light" if i % 2 == 0 else "Wood_Mid", bottom_mat="Wood_Dark")
    mb_box(mb, (0.298, 0.0, 0.146), (0.024, 0.50, 0.046), "Wood_Dark")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.20, sy * 0.248, 0.146), (0.20, 0.022, 0.046), "Wood_Dark")
    # wall core, sill and top plate
    mb_box(mb, (-0.050, 0.0, 0.278), (0.310, 0.380, 0.300), "Wall_Cream",
           top_mat="Wall_Shadow", bottom_mat="Wall_Shadow")
    mb_box(mb, (-0.050, 0.0, 0.142), (0.340, 0.410, 0.036), "Wood_Dark")
    mb_box(mb, (-0.050, 0.0, 0.416), (0.340, 0.410, 0.034), "Wood_Dark")
    # corner pillars (round, vermilion)
    for px_, py_ in ((-0.196, -0.190), (-0.196, 0.190), (0.100, -0.190), (0.100, 0.190)):
        mb_prism(mb, (px_, py_, 0.124), (px_, py_, 0.436), 0.025, 0.023, 8, "Vermilion")
    # front facade: central glowing shoji doors with lattice + frame
    mb_box(mb, (0.110, 0.0, 0.288), (0.014, 0.132, 0.214), "Shoji_Glow")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.116, sy * 0.075, 0.288), (0.026, 0.022, 0.238), "Vermilion")
    mb_box(mb, (0.116, 0.0, 0.406), (0.028, 0.184, 0.026), "Vermilion")
    for yb in (-0.023, 0.0, 0.023):
        mb_box(mb, (0.120, yb, 0.288), (0.010, 0.009, 0.214), "Wood_Dark")
    for zb in (0.234, 0.288, 0.342):
        mb_box(mb, (0.120, 0.0, zb), (0.010, 0.132, 0.010), "Wood_Dark")
    # flanking glowing lattice windows on the front
    for sy in (-1.0, 1.0):
        yc = sy * 0.135
        mb_box(mb, (0.111, yc, 0.292), (0.014, 0.064, 0.126), "Shoji_Glow")
        mb_box(mb, (0.120, yc, 0.292), (0.010, 0.009, 0.126), "Wood_Dark")
        for zb in (0.260, 0.324):
            mb_box(mb, (0.120, yc, zb), (0.010, 0.064, 0.009), "Wood_Dark")
        mb_box(mb, (0.113, yc - 0.036, 0.292), (0.014, 0.010, 0.142), "Wood_Red")
        mb_box(mb, (0.113, yc + 0.036, 0.292), (0.014, 0.010, 0.142), "Wood_Red")
    # -Y side wall (the visible side): glowing shoji window + timber beam
    mb_box(mb, (-0.055, -0.191, 0.295), (0.108, 0.014, 0.116), "Shoji_Glow")
    for xb in (-0.085, -0.055, -0.025):
        mb_box(mb, (xb, -0.200, 0.295), (0.009, 0.010, 0.116), "Wood_Dark")
    mb_box(mb, (-0.055, -0.200, 0.295), (0.108, 0.010, 0.009), "Wood_Dark")
    mb_box(mb, (-0.055, -0.195, 0.366), (0.30, 0.018, 0.020), "Vermilion_Deep")
    for xb in (-0.118, 0.010):
        mb_box(mb, (xb, -0.199, 0.295), (0.012, 0.012, 0.150), "Wood_Red")
    # +Y side wall: shuttered dark window for balance
    mb_box(mb, (-0.055, 0.191, 0.295), (0.108, 0.014, 0.116), "Wood_Dark")
    mb_box(mb, (-0.055, 0.200, 0.295), (0.009, 0.010, 0.116), "Wood_Light")
    mb_box(mb, (-0.055, 0.200, 0.295), (0.108, 0.010, 0.009), "Wood_Light")
    # veranda posts and railing
    for sy in (-1.0, 1.0):
        mb_prism(mb, (0.283, sy * 0.228, 0.158), (0.283, sy * 0.228, 0.492), 0.017, 0.015, 8, "Vermilion")
        mb_box(mb, (0.283, sy * 0.228, 0.168), (0.046, 0.046, 0.028), "Gold_Deep")
        # front railing segment
        mb_box(mb, (0.292, sy * 0.158, 0.236), (0.022, 0.150, 0.022), "Vermilion")
        mb_box(mb, (0.292, sy * 0.158, 0.198), (0.018, 0.150, 0.018), "Vermilion_Deep")
        for yb in (0.090, 0.158, 0.228):
            mb_box(mb, (0.292, sy * yb, 0.196), (0.016, 0.016, 0.086), "Vermilion")
    # bracket band under the lower roof + bracket arms + rafter tails
    mb_box(mb, (-0.030, 0.0, 0.451), (0.40, 0.48, 0.038), "Vermilion_Deep")
    for yb in (-0.21, -0.105, 0.0, 0.105, 0.21):
        mb_box(mb, (0.205, yb, 0.462), (0.085, 0.028, 0.030), "Vermilion")
        mb_box(mb, (0.252, yb, 0.466), (0.028, 0.040, 0.022), "Gold_Warm")
    for xb in (-0.16, -0.03, 0.10):
        mb_box(mb, (xb, -0.255, 0.462), (0.028, 0.085, 0.030), "Vermilion")
        mb_box(mb, (xb, -0.302, 0.466), (0.040, 0.028, 0.022), "Gold_Warm")
    # rafter tails peeking under the front (+x) eave
    for yb in (-0.24, -0.16, -0.08, 0.0, 0.08, 0.16, 0.24):
        frac = abs(yb) / 0.37
        zz = 0.503 - 0.030 * (frac ** 2.2) - 0.018
        mb_box(mb, (0.292, yb, zz), (0.070, 0.018, 0.020), "Vermilion_Deep")
    # clerestory drum between the two roof tiers with glowing slit windows
    mb_box(mb, (-0.020, 0.0, 0.700), (0.300, 0.345, 0.140), "Vermilion_Deep", top_mat="Wood_Dark")
    mb_box(mb, (0.131, 0.0, 0.700), (0.012, 0.250, 0.072), "Shoji_Glow")
    for yb in (-0.085, 0.0, 0.085):
        mb_box(mb, (0.140, yb, 0.700), (0.010, 0.012, 0.072), "Wood_Dark")
    mb_box(mb, (-0.020, -0.174, 0.700), (0.220, 0.012, 0.072), "Shoji_Glow")
    for xb in (-0.085, 0.045):
        mb_box(mb, (xb, -0.183, 0.700), (0.012, 0.010, 0.072), "Wood_Dark")
    mb_box(mb, (-0.020, 0.0, 0.772), (0.34, 0.39, 0.030), "Vermilion")
    out["Shrine_Body"] = mb.build("Shrine_Body", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Saisen (offering box, bell and rope)
    mb = MB()
    mb_box(mb, (0.222, 0.0, 0.202), (0.112, 0.142, 0.090), "Wood_Mid", top_mat="Wood_Dark")
    mb_box(mb, (0.280, 0.0, 0.198), (0.008, 0.100, 0.050), "Wood_Red")
    mb_box(mb, (0.285, 0.0, 0.200), (0.006, 0.030, 0.028), "Gold_Warm")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.222, sy * 0.066, 0.250), (0.116, 0.014, 0.016), "Wood_Dark")
    for ix in range(6):
        xb = 0.222 - 0.045 + ix * 0.018
        mb_box(mb, (xb, 0.0, 0.254), (0.011, 0.126, 0.014), "Wood_Light" if ix % 2 == 0 else "Wood_Mid",
               rot_z=RAD(18.0))
    # golden bell and striped bell rope hanging in front of the offering box
    mb_blob(mb, (0.258, 0.0, 0.474), (0.030, 0.030, 0.034), "Gold_Bright", subdiv=1)
    mb_prism(mb, (0.258, 0.0, 0.500), (0.258, 0.0, 0.520), 0.008, 0.012, 6, "Gold_Deep")
    mb_tube(mb, [(0.258, 0.0, 0.452), (0.258, 0.006, 0.400), (0.258, 0.0, 0.345), (0.258, -0.004, 0.300)],
            [0.011, 0.012, 0.013, 0.016], 6, ["Vermilion", "Paper_White", "Vermilion"], phase=0.3)
    mb_prism(mb, (0.258, -0.004, 0.300), (0.258, -0.006, 0.262), 0.018, 0.004, 6, "Vermilion")
    out["Shrine_Saisen"] = mb.build("Shrine_Saisen", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Shide (shimenawa straw rope, tassels and four paper streamers)
    mb = MB()
    mb_tube(mb, [(0.246, -0.216, 0.492), (0.258, -0.120, 0.474), (0.262, 0.0, 0.464),
                 (0.258, 0.120, 0.474), (0.246, 0.216, 0.492)],
            [0.012, 0.017, 0.019, 0.017, 0.012], 6, "Straw_Rope")
    for sy in (-1.0, 1.0):
        mb_prism(mb, (0.262, sy * 0.088, 0.452), (0.262, sy * 0.088, 0.392), 0.017, 0.006, 6, "Straw_Rope")
        mb_prism(mb, (0.262, sy * 0.088, 0.452), (0.262, sy * 0.088, 0.466), 0.020, 0.018, 6, "Straw_Rope")
    for yc in (-0.155, -0.052, 0.052, 0.155):
        z_top = 0.464 + 0.008 * (abs(yc) / 0.155)
        w = 0.030
        for seg in range(4):
            xa = 0.268 + (0.014 if seg % 2 == 0 else -0.008)
            xb = 0.268 + (-0.008 if seg % 2 == 0 else 0.014)
            z0 = z_top - seg * 0.030
            z1 = z0 - 0.031
            a = mb.add((xa, yc - w / 2, z0))
            b = mb.add((xa, yc + w / 2, z0))
            c = mb.add((xb, yc + w / 2, z1))
            d = mb.add((xb, yc - w / 2, z1))
            mb.face((a, b, c, d), "Paper_White")
    out["Shrine_Shide"] = mb.build("Shrine_Shide", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Roof_Lower
    mb = MB()
    lower_rings = [(1.0, 0.0), (0.86, 0.024), (0.68, 0.070), (0.47, 0.136), (0.26, 0.198)]
    add_curved_roof(mb, -0.030, 0.0, 0.360, 0.370, 0.500, 0.064, lower_rings,
                    ["Roof_Deep", "Roof_Teal", "Roof_Jade", "Roof_Mint"], segs=6)
    out["Shrine_Roof_Lower"] = mb.build("Shrine_Roof_Lower", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Roof_Upper
    mb = MB()
    upper_rings = [(1.0, 0.0), (0.80, 0.036), (0.55, 0.105), (0.30, 0.170)]
    add_curved_roof(mb, -0.020, 0.0, 0.272, 0.288, 0.772, 0.052, upper_rings,
                    ["Roof_Deep", "Roof_Teal", "Roof_Jade"], segs=6, top_cap_mat="Roof_Deep",
                    soffit_inner=0.70, soffit_drop=0.048,
                    ridge_r=(0.015, 0.014, 0.012))
    out["Shrine_Roof_Upper"] = mb.build("Shrine_Roof_Upper", coll, parent=root, location=loc, rot_z=rot)

    # ---- Shrine_Crest (ridge beam, gold horns, jewel)
    mb = MB()
    mb_box(mb, (-0.020, 0.0, 0.948), (0.105, 0.300, 0.040), "Roof_Deep")
    mb_box(mb, (-0.020, 0.0, 0.976), (0.060, 0.340, 0.030), "Gold_Warm")
    for sy in (-1.0, 1.0):
        mb_tube(mb, [(-0.020, sy * 0.150, 0.980), (-0.020, sy * 0.186, 0.992), (-0.020, sy * 0.214, 1.040)],
                [0.030, 0.022, 0.007], 4, "Gold_Bright", phase=RAD(45))
        mb_box(mb, (-0.020, sy * 0.160, 0.955), (0.118, 0.024, 0.048), "Gold_Deep")
    mb_prism(mb, (-0.020, 0.0, 0.986), (-0.020, 0.0, 1.002), 0.036, 0.024, 8, "Gold_Deep")
    mb_blob(mb, (-0.020, 0.0, 1.014), (0.034, 0.034, 0.042), "Gold_Bright", subdiv=1)
    out["Shrine_Crest"] = mb.build("Shrine_Crest", coll, parent=root, location=loc, rot_z=rot)
    print(f"  shrine local front normal = ({math.cos(SHRINE_ROT):.4f}, {math.sin(SHRINE_ROT):.4f}), rot_z = {math.degrees(SHRINE_ROT):.2f} deg")
    return out


# ---------------------------------------------------------------------------
# Ema rack: small roofed wooden rack hung with pentagonal votive plaques
# ---------------------------------------------------------------------------
def build_ema_rack(coll, root):
    ex, ey = -0.226, -0.255
    ez = z_terrain(ex, ey) - 0.008
    rot = RAD(-34.0)
    mb = MB()
    mb_box(mb, (0.0, 0.0, 0.012), (0.10, 0.38, 0.05), "Stone_Base_B", top_mat="Stone_Base_A")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.0, sy * 0.165, 0.145), (0.028, 0.028, 0.275), "Wood_Dark")
    mb_box(mb, (0.0, 0.0, 0.262), (0.030, 0.375, 0.030), "Wood_Mid")
    mb_box(mb, (0.0, 0.0, 0.172), (0.026, 0.345, 0.022), "Wood_Mid")
    for sy in (-1.0, 1.0):
        tilt = Matrix.Rotation(RAD(-26.0 * sy), 4, "X")
        M = Matrix.Translation((0.0, sy * 0.072, 0.308)) @ tilt
        mb_box(mb, (0, 0, 0), (0.118, 0.200, 0.020), "Roof_Teal", M=M, top_mat="Roof_Jade")
    mb_box(mb, (0.0, 0.0, 0.352), (0.128, 0.040, 0.026), "Vermilion")
    for sy in (-1.0, 1.0):
        mb_box(mb, (0.0, sy * 0.168, 0.356), (0.110, 0.036, 0.040), "Gold_Warm")
    # ema plaques: pentagonal tablets in two rows, painted faces toward +X
    ema_mats = ["Flower_Coral", "Sakura_Pink", "Gold_Warm", "Roof_Jade", "Flower_Violet", "Flower_Yellow"]
    rows = [(0.222, [-0.135, -0.075, -0.015, 0.045, 0.105, 0.155]), (0.134, [-0.105, -0.045, 0.015, 0.075, 0.130])]
    k = 0
    for zc, ys in rows:
        for yc in ys:
            w, h, t = 0.052, 0.042, 0.009
            # tablet body (pentagon profile in Y-Z, thickness along X)
            prof = [(-w / 2, -h * 0.52), (w / 2, -h * 0.52), (w / 2, h * 0.30), (0.0, h * 0.62), (-w / 2, h * 0.30)]
            front = [mb.add((0.028, yc + py_, zc + pz_)) for py_, pz_ in prof]
            back = [mb.add((0.028 - t, yc + py_, zc + pz_)) for py_, pz_ in prof]
            mb.face(tuple(front), "Ema_Wood")
            mb.face(tuple(reversed(back)), "Ema_Wood")
            for j in range(5):
                j2 = (j + 1) % 5
                mb.face((front[j], back[j], back[j2], front[j2]), "Ema_Wood")
            # painted motif square and hanging cord
            mb_box(mb, (0.034, yc, zc - 0.004), (0.004, 0.022, 0.020), ema_mats[k % len(ema_mats)])
            bar_z = 0.262 if zc > 0.18 else 0.172
            mb_box(mb, (0.024, yc, (zc + h * 0.55 + bar_z) / 2), (0.006, 0.006, bar_z - zc - h * 0.55), "Vermilion")
            k += 1
    obj = mb.build("Ema_Rack", coll, parent=root, location=(ex, ey, ez), rot_z=rot)
    print(f"  ema rack at ({ex:.3f},{ey:.3f},{ez:.3f}) with {k} ema plaques")
    return {"obj": obj, "xy": (ex, ey), "z0": ez, "rot": rot, "ema_count": k}


# ---------------------------------------------------------------------------
# Cherry blossom tree: twisting trunk + branches, 28 faceted pink clusters
# ---------------------------------------------------------------------------
CANOPY_SHADES = ["Sakura_Deep", "Sakura_Rose", "Sakura_Pink", "Sakura_Blush", "Sakura_Pale"]


def build_sakura(coll, root):
    rng = random.Random(SEED + 41)
    tx, ty = TREE_XY
    zg = z_terrain(tx, ty)
    C = Vector((tx + 0.028, ty + 0.084, zg + 1.360))
    RX, RY, RZ = 0.445, 0.405, 0.262

    # ---- clusters: (local offset in ellipsoid units, size, subdiv, shade index)
    clusters = []
    # 3 core clusters
    for off, size, sub in [((-0.10, 0.06, 0.22), 0.215, 2), ((0.16, -0.08, 0.05), 0.200, 2),
                           ((0.02, 0.14, 0.34), 0.190, 2)]:
        clusters.append((off, size, sub, 2))
    # 10 shell clusters on a golden-angle spiral, upper & side shells
    for i in range(10):
        ang = i * 2.39996 + 0.7
        zf = 0.68 - 1.1 * (i / 9.0) * 0.62 + 0.16 * math.sin(i * 1.7)   # from top to below equator
        zf = max(-0.42, min(0.86, zf))
        rf = math.sqrt(max(0.0, 1.0 - zf * zf))
        rad_f = 0.74 + 0.07 * math.sin(i * 2.3 + 0.4)
        off = (rad_f * rf * math.cos(ang), rad_f * rf * math.sin(ang), rad_f * zf)
        size = 0.150 + 0.026 * math.sin(i * 1.9 + 1.1)
        shade = 4 if zf > 0.62 else (3 if zf > 0.20 else 2)
        clusters.append((off, size, 2, shade))
    # 15 outer/tip clusters, fluffier and smaller, drooping low on the right/front
    for i in range(15):
        ang = i * 2.39996 + 2.1
        zf = 0.55 - 1.35 * (i / 14.0) + 0.30 * math.sin(i * 1.3 + 0.5)
        zf = max(-0.62, min(0.80, zf))
        rf = math.sqrt(max(0.0, 1.0 - zf * zf))
        rad_f = 0.96 + 0.10 * math.sin(i * 1.7 + 2.2)
        off = (rad_f * rf * math.cos(ang), rad_f * rf * math.sin(ang), rad_f * zf)
        size = 0.095 + 0.028 * (0.5 + 0.5 * math.sin(i * 2.6 + 0.2))
        shade = 4 if zf > 0.66 else (3 if zf > 0.36 else (2 if zf > 0.0 else (1 if zf > -0.30 else 0)))
        clusters.append((off, size, 1, shade))
    # two deliberate low blossoms trailing over the right/front side
    clusters.append(((0.70, -0.62, -0.34), 0.112, 1, 1))
    clusters.append(((0.40, 0.76, -0.36), 0.105, 1, 0))
    # two extra pale crown puffs for a fuller silhouette
    clusters.append(((-0.30, -0.25, 0.72), 0.115, 1, 4))
    clusters.append(((0.18, 0.42, 0.66), 0.112, 1, 3))

    centers = []
    for off, size, sub, shade in clusters:
        centers.append(C + Vector((off[0] * RX, off[1] * RY, off[2] * RZ)))

    # ---- canopy mesh
    mb = MB()
    for ci, ((off, size, sub, shade), cen) in enumerate(zip(clusters, centers)):
        radii = (size * rng.uniform(0.95, 1.12), size * rng.uniform(0.88, 1.06), size * rng.uniform(0.72, 0.88))
        rot = Euler((rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), rng.uniform(0, TAU)), "XYZ")
        mb_blob(mb, cen, radii, CANOPY_SHADES[shade], subdiv=sub, rng=rng, jitter=0.13, rot=rot)
    canopy = mb.build("Sakura_Canopy", coll, parent=root)
    cluster_tri = sum((80 if c[2] == 2 else 20) for c in clusters)
    print(f"  canopy clusters {len(clusters)}, tris {mb.tri_count()} (expected {cluster_tri}), shades { {CANOPY_SHADES[s]: sum(1 for c in clusters if c[3] == s) for s in range(5)} }")

    # ---- trunk + limbs + twigs
    mt = MB()
    base = Vector((tx, ty, zg - 0.085))
    trunk_pts = [base,
                 base + Vector((0.010, 0.022, 0.13)),
                 base + Vector((0.022, 0.058, 0.36)),
                 base + Vector((-0.004, 0.072, 0.60)),
                 base + Vector((0.024, 0.082, 0.84)),
                 base + Vector((0.040, 0.078, 1.03)),
                 base + Vector((0.052, 0.074, 1.22))]
    trunk_r = [0.104, 0.074, 0.060, 0.052, 0.045, 0.038, 0.030]
    mb_tube(mt, trunk_pts, trunk_r, 6, ["Bark_Dark", "Bark_Mid", "Bark_Mid", "Bark_Dark", "Bark_Mid", "Bark_Mid"],
            phase=0.3)
    # root buttresses
    for ri, ang in enumerate((0.4, 1.95, 3.5, 5.0)):
        dx, dy = math.cos(ang), math.sin(ang)
        p0 = base + Vector((dx * 0.045, dy * 0.045, 0.13))
        p1 = base + Vector((dx * 0.135, dy * 0.135, 0.035))
        p2 = base + Vector((dx * 0.205, dy * 0.205, -0.035))
        mb_tube(mt, [p0, p1, p2], [0.050, 0.034, 0.012], 5, ["Bark_Dark", "Bark_Mid"])
    # main limbs to canopy anchors
    limb_targets = [0, 1, 2, 3, 4, 5, 6, 7]
    limb_origins = [3, 4, 4, 5, 4, 5, 5, 6]
    limb_radii = [(0.036, 0.011), (0.040, 0.012), (0.032, 0.010), (0.030, 0.009),
                  (0.028, 0.008), (0.026, 0.008), (0.026, 0.008), (0.024, 0.007)]
    for li, (ci, oi, (r0, r1)) in enumerate(zip(limb_targets, limb_origins, limb_radii)):
        p0 = trunk_pts[oi] + Vector((0.0, 0.0, 0.0))
        p3 = centers[ci] + Vector((0.0, 0.0, -0.02))
        mid = (p0 + p3) * 0.5 + Vector((rng.uniform(-0.07, 0.07), rng.uniform(-0.07, 0.07), 0.075 + 0.03 * rng.random()))
        p1 = p0.lerp(mid, 0.45)
        p2 = mid.lerp(p3, 0.55)
        mb_tube(mt, [p0, p1, p2, p3], [r0, r0 * 0.72, r1 * 1.45, r1], 5,
                ["Bark_Mid", "Bark_Dark", "Bark_Mid"], cap_start=False, cap_end=False)
    # twigs to outer clusters
    for ti in range(8, len(centers)):
        ci = ti % len(centers)
        # attach to the closest limb midpoint or the trunk top
        target = centers[ti]
        anchor = trunk_pts[6] if target.x > C.x - 0.25 else trunk_pts[5]
        mid = (anchor + target) * 0.5 + Vector((rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04), -0.03))
        mb_tube(mt, [anchor, mid, target], [0.020, 0.013, 0.005], 4, ["Bark_Mid", "Bark_Hi"],
                cap_start=False, cap_end=False)
    trunk = mt.build("Sakura_Trunk", coll, parent=root)
    print(f"  trunk base ({tx:.3f},{ty:.3f},{zg:.3f}), canopy centre {tuple(round(v, 3) for v in C)}")
    return {"trunk": trunk, "canopy": canopy, "clusters": len(clusters), "cluster_tris": cluster_tri,
            "shades": CANOPY_SHADES, "center": C, "ground_z": zg, "base": (tx, ty)}


# ---------------------------------------------------------------------------
# Garden dressing: boulders, azalea bushes, flowers, grass tufts, stepping stones
# ---------------------------------------------------------------------------
def build_garden(coll, root, torii_xy, lanterns, ema):
    rng = random.Random(SEED + 51)
    mb = MB()

    def gz(x, y):
        return z_terrain(x, y)

    # mossy boulders around the rim, slope and tree roots
    rock_spots = [(-0.735, -0.36, 0.115), (0.79, 0.34, 0.10), (-0.22, -0.63, 0.085),
                  (0.56, 0.62, 0.105), (-0.60, 0.60, 0.090), (0.06, -0.72, 0.070),
                  (-0.43, 0.335, 0.075), (0.86, -0.12, 0.075), (0.42, 0.50, 0.065),
                  (0.12, 0.66, 0.07)]
    for bi, (x, y, r) in enumerate(rock_spots):
        if abs(x - TREE_XY[0]) < 0.07 and abs(y - TREE_XY[1]) < 0.07:
            continue
        z = gz(x, y) + r * 0.28
        er = Euler((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, TAU)), "XYZ")
        base_mat = ["Stone_Rock_A", "Stone_Rock_B", "Stone_Rock_Warm"][bi % 3]

        def rock_mat(cen, nrm, _bm=base_mat, _z=z, _r=r):
            nz = nrm.normalized().z if nrm.length > 1e-9 else 0.0
            if cen.z > _z + _r * 0.15 and nz > 0.35 and rng.random() < 0.8:
                return "Grass_Moss" if rng.random() < 0.6 else "Grass_Deep"
            return _bm

        mb_blob(mb, (x, y, z), (r * rng.uniform(0.9, 1.25), r * rng.uniform(0.8, 1.1), r * rng.uniform(0.62, 0.85)),
                base_mat, subdiv=1, rng=rng, jitter=0.16, rot=er, mat_fn=rock_mat)

    # azalea bushes: three leafy blobs + small blossom puffs
    bush_spots = [(-0.38, 0.04, 0.135), (0.63, -0.50, 0.11), (0.30, 0.55, 0.12),
                  (-0.68, 0.22, 0.10), (0.02, -0.46, 0.085), (-0.10, 0.44, 0.095)]
    for bi, (x, y, r) in enumerate(bush_spots):
        z = gz(x, y)
        leaf_mats = ["Leaf_Mid", "Leaf_Deep", "Leaf_Light"]
        for k in range(3):
            ang = k * TAU / 3 + bi
            ox, oy = math.cos(ang) * r * 0.55, math.sin(ang) * r * 0.55
            rr = r * (0.78 if k else 0.95)
            ez = z + rr * 0.55 + (0.0 if k else rr * 0.15)
            mb_blob(mb, (x + ox, y + oy, ez), (rr, rr * 0.92, rr * 0.72), leaf_mats[(bi + k) % 3],
                    subdiv=1, rng=rng, jitter=0.14, rot=(0, 0, rng.uniform(0, TAU)))
        for k in range(4):
            ang = k * 2.1 + bi * 0.9
            ox, oy = math.cos(ang) * r * 0.85, math.sin(ang) * r * 0.85
            mb_blob(mb, (x + ox, y + oy, z + r * (0.72 + 0.16 * (k % 2))),
                    (r * 0.26, r * 0.26, r * 0.22), "Sakura_Pink" if (bi + k) % 3 else "Flower_Coral",
                    subdiv=1, rng=rng, jitter=0.10)
    # flat stepping stones leading from the front rim up to the torii
    fx, fy, ftx, fty = path_at(0.0)
    start = Vector((fx - 0.36 * ftx, fy - 0.36 * fty))
    for k in range(4):
        p = start - Vector((ftx, fty)) * (k * 0.115) + Vector((-fty, ftx)) * (0.03 * math.sin(k * 1.7 + 0.4))
        if math.hypot(*p) > 0.86:
            continue
        z = gz(p.x, p.y)
        r = 0.085 + 0.022 * math.sin(k * 2.1 + 0.3)
        n = 7
        top_ids, bot_ids = [], []
        for j in range(n):
            th = TAU * j / n + 0.2 * k
            rr = r * (0.86 + 0.20 * math.sin(j * 2.3 + k))
            top_ids.append(mb.add((p.x + rr * math.cos(th), p.y + rr * math.sin(th), z + 0.022)))
            bot_ids.append(mb.add((p.x + rr * 1.04 * math.cos(th), p.y + rr * 1.04 * math.sin(th), z - 0.02)))
        mb.face(tuple(top_ids), "Stone_Step_Top_A" if k % 2 == 0 else "Stone_Step_Top_B")
        for j in range(n):
            j2 = (j + 1) % n
            mb.face((top_ids[j], bot_ids[j], bot_ids[j2], top_ids[j2]), "Stone_Step_Side_B")
    # small wildflowers and grass tufts on the meadow, kept clear of stairs + court
    def clear_of_features(x, y, margin=0.10):
        if nearest_path(x, y)[1] < 0.30 + margin:
            return False
        for lx, ly in (torii_xy, lanterns[0]["xy"], lanterns[1]["xy"], ema["xy"]):
            if (x - lx) ** 2 + (y - ly) ** 2 < (0.20 + margin) ** 2:
                return False
        if rim_rho(x, y) > 0.90:
            return False
        if math.hypot(x - TREE_XY[0], y - TREE_XY[1]) < 0.16:
            return False
        # keep out of the shrine court
        rel = Vector((x - SHRINE_XY[0], y - SHRINE_XY[1]))
        cr, sr = math.cos(SHRINE_ROT), math.sin(SHRINE_ROT)
        lx = rel.x * cr + rel.y * sr
        ly = -rel.x * sr + rel.y * cr
        if -0.40 < lx < 0.42 and -0.36 < ly < 0.40:
            return False
        return True

    placed_fl = 0
    placed_tufts = 0
    for attempt in range(240):
        ang = rng.uniform(0, TAU)
        rad = rng.uniform(0.18, 0.86)
        x, y = rad * math.cos(ang), rad * math.sin(ang)
        if not clear_of_features(x, y, 0.06):
            continue
        z = gz(x, y)
        if placed_fl < 14:
            col = ["Flower_Yellow", "Flower_White", "Flower_Coral", "Flower_Violet", "Sakura_Pale"][placed_fl % 5]
            # tiny gem blossom: four petals around a golden centre
            for j in range(4):
                a = j * TAU / 4 + 0.4
                cx_, cy_ = x + 0.021 * math.cos(a), y + 0.021 * math.sin(a)
                mb_gem(mb, (cx_, cy_, z + 0.030), (0.014, 0.014, 0.007), col, rot_z=a)
            mb_gem(mb, (x, y, z + 0.036), (0.011, 0.011, 0.010), "Flower_Yellow")
            placed_fl += 1
        elif placed_tufts < 26:
            for b in range(4):
                a = rng.uniform(0, TAU)
                lean = rng.uniform(0.026, 0.055)
                h = rng.uniform(0.055, 0.10)
                bx, by = x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.03, 0.03)
                tipx, tipy = bx + lean * math.cos(a), by + lean * math.sin(a)
                w = 0.012
                pxa, pya = bx - w * math.sin(a), by + w * math.cos(a)
                pxb, pyb = bx + w * math.sin(a), by - w * math.cos(a)
                i0 = mb.add((pxa, pya, z - 0.01))
                i1 = mb.add((pxb, pyb, z - 0.01))
                i2 = mb.add((tipx, tipy, z + h))
                mb.face((i0, i1, i2), ["Grass_Light", "Grass_Mid", "Grass_Sun"][(b + placed_tufts) % 3])
            placed_tufts += 1
        else:
            break
    obj = mb.build("Garden_Decor", coll, parent=root)
    print(f"  garden decor: {len(rock_spots)} rocks, {len(bush_spots)} bushes, {placed_fl} flowers, {placed_tufts} tufts")
    return obj

# ===========================================================================
# PART 3: petals + Geometry Nodes, studio (lights, backdrop, cameras), main
# ===========================================================================
PETAL_DENSITY = 260.0
PETAL_COUNT = 150
PETAL_CLEARANCE = 0.085
PETAL_SEED = SEED


def petal_outline():
    """Small cupped cherry petal in the XY plane (notch toward +X), 6 tris."""
    outline = [(-0.027, 0.000, 0.002), (-0.011, 0.018, 0.007), (0.023, 0.014, 0.003),
               (0.013, 0.000, 0.000), (0.023, -0.014, 0.003), (-0.011, -0.018, 0.007)]
    center = (0.0, 0.0, 0.010)
    return outline, center


def build_petal_protos(protos_coll):
    outline, center = petal_outline()
    mats = ["Petal_Rose", "Petal_Pink", "Petal_Pale"]
    objs = []
    for m in mats:
        mb = MB()
        c = mb.add(center)
        ring = [mb.add(p) for p in outline]
        for j in range(len(ring)):
            mb.face((c, ring[j], ring[(j + 1) % len(ring)]), m)
        # closed underside: tiny thickness by capping the outline at z=0 (flat back)
        obj = mb.build("Petal_Proto_" + m.split("_")[1], protos_coll, location=(0, 0, 0), quiet=True)
        obj.hide_render = True
        # don't rely on collection hiding alone for the prototypes
        objs.append(obj)
    print(f"  petal prototypes: {len(objs)} x {objs[0].data.polygons.__len__()} tris")
    return objs, mats


def build_petal_scatter(coll, root, keepout_obj, protos_coll, rock_obj, top_faces, exclusions):
    # ---- scatter domain: gentle, exposed ground faces clear of the shrine court,
    # stair ribbon, torii, lanterns and ema rack (the GN then enforces exact stair clearance)
    rv = rock_obj.data.vertices
    verts_remap = {}
    domain_verts = []
    domain_faces = []

    def vid(i):
        if i not in verts_remap:
            p = rv[i].co
            verts_remap[i] = len(domain_verts)
            domain_verts.append((p.x, p.y, p.z))
        return verts_remap[i]

    cr, sr = math.cos(SHRINE_ROT), math.sin(SHRINE_ROT)
    stats = {"total": 0.0, "slope": 0.0, "rim": 0.0, "court": 0.0, "path": 0.0, "excl": 0.0, "kept": 0.0}
    for tri, _ in top_faces:
        p = [Vector(rv[i].co) for i in tri]
        nrm = (p[1] - p[0]).cross(p[2] - p[0])
        area2 = nrm.length
        if area2 < 1e-10:
            continue
        area = area2 * 0.5
        stats["total"] += area
        nrm /= area2
        cen = (p[0] + p[1] + p[2]) / 3.0
        if nrm.z < 0.74:
            stats["slope"] += area
            continue
        if rim_rho(cen.x, cen.y) > 0.94:
            stats["rim"] += area
            continue
        rel = Vector((cen.x - SHRINE_XY[0], cen.y - SHRINE_XY[1]))
        lx = rel.x * cr + rel.y * sr
        ly = -rel.x * sr + rel.y * cr
        if -0.37 < lx < 0.38 and -0.35 < ly < 0.35:
            stats["court"] += area
            continue
        if nearest_path(cen.x, cen.y)[1] < 0.215:
            stats["path"] += area
            continue
        skip = False
        for (ex, ey, er) in exclusions:
            if (cen.x - ex) ** 2 + (cen.y - ey) ** 2 < er * er:
                skip = True
                break
        if skip:
            stats["excl"] += area
            continue
        stats["kept"] += area
        domain_faces.append(tuple(vid(i) for i in tri))
    print("  petal domain area m2:", {k: round(v, 3) for k, v in stats.items()})
    mesh = bpy.data.meshes.new("Petal_Scatter")
    mesh.from_pydata(domain_verts, [], domain_faces)
    mesh.materials.append(MAT["Scatter_Guide"])
    mesh.update()
    area = 0.0
    for f in domain_faces:
        a, b, c = (Vector(domain_verts[i]) for i in f)
        area += (b - a).cross(c - a).length * 0.5
    obj = bpy.data.objects.new("Petal_Scatter", mesh)
    coll.objects.link(obj)
    obj.parent = root
    print(f"  petal scatter domain: {len(domain_faces)} tris, {len(domain_verts)} verts, area {area:.3f} m2")

    # ---- Geometry Nodes group
    g = bpy.data.node_groups.new("GN Petal Scatter", "GeometryNodeTree")
    itf = g.interface
    itf.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s_den = itf.new_socket("Density", in_out="INPUT", socket_type="NodeSocketFloat")
    s_den.default_value = PETAL_DENSITY
    s_den.min_value = 0.0
    s_den.description = "Target scatter density in points per square metre before stair clearance and capping"
    s_seed = itf.new_socket("Seed", in_out="INPUT", socket_type="NodeSocketInt")
    s_seed.default_value = PETAL_SEED
    s_seed.description = "Fixed random seed for the distribution, petal shade, spin, tilt and scale"
    s_cnt = itf.new_socket("Count", in_out="INPUT", socket_type="NodeSocketInt")
    s_cnt.default_value = PETAL_COUNT
    s_cnt.min_value = 0
    s_cnt.description = "Maximum number of petals instanced (exactly this many at default Density)"
    s_clr = itf.new_socket("Stair Clearance", in_out="INPUT", socket_type="NodeSocketFloat")
    s_clr.default_value = PETAL_CLEARANCE
    s_clr.min_value = 0.0
    s_clr.description = "Minimum distance from every petal origin to the staircase geometry (m)"
    itf.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    N = g.nodes
    L = g.links

    def sock(node, name, outputs=False):
        coll_ = node.outputs if outputs else node.inputs
        for s in coll_:
            if s.name == name and s.enabled:
                return s
        for s in coll_:
            if s.name == name:
                return s
        raise KeyError(f"{node.bl_idname} has no socket {name}: {[s.name for s in coll_]}")

    gi = N.new("NodeGroupInput"); gi.location = (-1900, 200)
    go = N.new("NodeGroupOutput"); go.location = (1900, 200)

    dist = N.new("GeometryNodeDistributePointsOnFaces"); dist.location = (-1500, 360)
    dist.label = "Scatter on Ground (Random)"
    dist.distribute_method = "RANDOM"
    L.new(gi.outputs["Geometry"], sock(dist, "Mesh"))
    L.new(gi.outputs["Density"], sock(dist, "Density"))
    L.new(gi.outputs["Seed"], sock(dist, "Seed"))

    keep_oi = N.new("GeometryNodeObjectInfo"); keep_oi.location = (-1500, 20)
    keep_oi.transform_space = "ORIGINAL"
    sock(keep_oi, "Object").default_value = keepout_obj
    prox = N.new("GeometryNodeProximity"); prox.location = (-1180, 20)
    prox.target_element = "FACES"
    prox.label = "Distance to Staircase"
    L.new(sock(keep_oi, "Geometry", outputs=True), sock(prox, "Geometry"))

    cmp_clear = N.new("FunctionNodeCompare"); cmp_clear.location = (-880, 20)
    cmp_clear.data_type = "FLOAT"
    cmp_clear.operation = "LESS_THAN"
    cmp_clear.label = "Inside Stair Clearance?"
    L.new(sock(prox, "Distance", outputs=True), sock(cmp_clear, "A"))
    L.new(gi.outputs["Stair Clearance"], sock(cmp_clear, "B"))

    dele = N.new("GeometryNodeDeleteGeometry"); dele.location = (-560, 320)
    dele.domain = "POINT"
    dele.mode = "ALL"
    dele.label = "Drop Points Near Stairs"
    L.new(sock(dist, "Points", outputs=True), sock(dele, "Geometry"))
    L.new(sock(cmp_clear, "Result", outputs=True), sock(dele, "Selection"))

    setp = N.new("GeometryNodeSetPosition"); setp.location = (-260, 320)
    sock(setp, "Offset").default_value = (0.0, 0.0, 0.005)
    L.new(sock(dele, "Geometry", outputs=True), sock(setp, "Geometry"))

    idx = N.new("GeometryNodeInputIndex"); idx.location = (-260, -80)
    seed = gi.outputs["Seed"]

    def int_add(k, loc):
        n = N.new("FunctionNodeIntegerMath"); n.operation = "ADD"; n.location = loc
        L.new(seed, n.inputs[0])
        n.inputs[1].default_value = int(k)
        return n.outputs[0]

    def rand(kind, lo, hi, seed_off, loc, label):
        r = N.new("FunctionNodeRandomValue"); r.data_type = kind; r.location = loc; r.label = label
        if kind == "INT":
            sock(r, "Min").default_value = int(lo)
            sock(r, "Max").default_value = int(hi)
        else:
            sock(r, "Min").default_value = float(lo)
            sock(r, "Max").default_value = float(hi)
        L.new(idx.outputs[0], sock(r, "ID"))
        L.new(int_add(seed_off, (loc[0] - 40, loc[1] - 140)), sock(r, "Seed"))
        return r

    r_idx = rand("INT", 0, 2, 17, (0, -420), "Petal Shade")
    r_spin = rand("FLOAT", 0.0, TAU, 31, (0, -180), "Spin Around Normal")
    r_tx = rand("FLOAT", -0.17, 0.17, 47, (0, 60), "Tilt X")
    r_ty = rand("FLOAT", -0.17, 0.17, 59, (0, 300), "Tilt Y")
    r_scl = rand("FLOAT", 0.88, 1.42, 71, (0, 540), "Petal Scale")
    assert r_idx.data_type == "INT"

    comb_e = N.new("ShaderNodeCombineXYZ"); comb_e.location = (380, 20)
    L.new(sock(r_tx, "Value", outputs=True), comb_e.inputs["X"])
    L.new(sock(r_ty, "Value", outputs=True), comb_e.inputs["Y"])
    L.new(sock(r_spin, "Value", outputs=True), comb_e.inputs["Z"])
    e2r = N.new("FunctionNodeEulerToRotation"); e2r.location = (600, 20)
    L.new(comb_e.outputs[0], sock(e2r, "Euler"))
    rot = N.new("FunctionNodeRotateRotation"); rot.location = (840, 40)
    rot.rotation_space = "LOCAL"
    rot.label = "Normal Align + Random Spin/Tilt"
    L.new(sock(dist, "Rotation", outputs=True), sock(rot, "Rotation"))
    L.new(sock(e2r, "Rotation", outputs=True), sock(rot, "Rotate By"))

    comb_s = N.new("ShaderNodeCombineXYZ"); comb_s.location = (380, 620)
    for ax in ("X", "Y", "Z"):
        L.new(sock(r_scl, "Value", outputs=True), comb_s.inputs[ax])

    cmp_cnt = N.new("FunctionNodeCompare"); cmp_cnt.location = (380, -360)
    cmp_cnt.data_type = "INT"
    cmp_cnt.operation = "LESS_THAN"
    cmp_cnt.label = "First Count Points Only"
    L.new(idx.outputs[0], sock(cmp_cnt, "A"))
    L.new(gi.outputs["Count"], sock(cmp_cnt, "B"))

    cinfo = N.new("GeometryNodeCollectionInfo"); cinfo.location = (840, 360)
    cinfo.transform_space = "ORIGINAL"
    sock(cinfo, "Collection").default_value = protos_coll
    sock(cinfo, "Separate Children").default_value = True
    sock(cinfo, "Reset Children").default_value = True

    inst = N.new("GeometryNodeInstanceOnPoints"); inst.location = (1200, 240)
    inst.label = "Instance Petals"
    sock(inst, "Pick Instance").default_value = True
    L.new(sock(setp, "Geometry", outputs=True), sock(inst, "Points"))
    L.new(sock(cmp_cnt, "Result", outputs=True), sock(inst, "Selection"))
    L.new(sock(cinfo, "Instances", outputs=True), sock(inst, "Instance"))
    L.new(sock(r_idx, "Value", outputs=True), sock(inst, "Instance Index"))
    L.new(sock(rot, "Rotation", outputs=True), sock(inst, "Rotation"))
    L.new(comb_s.outputs[0], sock(inst, "Scale"))
    L.new(sock(inst, "Instances", outputs=True), go.inputs["Geometry"])

    mod = obj.modifiers.new("Petal Scatter (GN)", "NODES")
    mod.node_group = g
    for key in ("Density", "Seed", "Count", "Stair Clearance"):
        try:
            print(f"  GN input {key} default = {itf.items_tree[key].default_value}")
        except Exception:
            pass
    return obj, g


def collect_diorama_points(objs, depsgraph):
    """World-space vertices of every diorama mesh, including realised GN instances."""
    pts = []
    mesh_objs = [o for o in objs if o.type == "MESH"]
    for o in mesh_objs:
        ev = o.evaluated_get(depsgraph)
        if o.name == "Petal_Scatter":
            continue
        try:
            me = ev.to_mesh()
        except RuntimeError:
            continue
        if me is None:
            continue
        mw = ev.matrix_world
        for v in me.vertices:
            pts.append(mw @ v.co)
        ev.to_mesh_clear()
    for inst in depsgraph.object_instances:
        if not inst.is_instance or inst.parent is None:
            continue
        if inst.parent.original.name != "Petal_Scatter":
            continue
        me = inst.object.data
        for v in me.vertices:
            pts.append(inst.matrix_world @ v.co)
    return pts


HERO_AZ_DEG = 45.0
HERO_EL_DEG = math.degrees(math.atan(1.0 / math.sqrt(2.0)))   # 35.26438968 deg
SUN_EL_DEG = 15.0
SUN_AZ_DEG = 22.0


def hero_direction(az_deg=HERO_AZ_DEG, el_deg=HERO_EL_DEG):
    az, el = RAD(az_deg), RAD(el_deg)
    return Vector((math.cos(el) * math.cos(az), -math.cos(el) * math.sin(az), math.sin(el)))


def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def fit_ortho_camera(cam_obj, direction, pts, aspect, margin):
    d = Vector(direction).normalized()
    cam_obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    rot = cam_obj.rotation_euler.to_matrix()
    right = rot @ Vector((1, 0, 0))
    up = rot @ Vector((0, 1, 0))
    fwd = rot @ Vector((0, 0, -1))
    sx = [p.dot(right) for p in pts]
    sy = [p.dot(up) for p in pts]
    minx, maxx, miny, maxy = min(sx), max(sx), min(sy), max(sy)
    cx, cy = (minx + maxx) * 0.5, (miny + maxy) * 0.5
    width, height = maxx - minx, maxy - miny
    center = right * cx + up * cy
    cam_obj.location = center - fwd * 30.0
    if aspect >= 1.0:
        cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    else:
        cam_obj.data.ortho_scale = max(height, width / aspect) * margin
    cam_obj.data.sensor_fit = "AUTO"
    print(f"  {cam_obj.name} ortho fit: content {width:.3f} x {height:.3f} m, aspect {aspect:.3f}, "
          f"ortho_scale {cam_obj.data.ortho_scale:.4f}, margin {margin:.3f}")
    cam_obj["fit_width"] = width
    cam_obj["fit_height"] = height
    cam_obj["fit_margin"] = margin
    return (minx, maxx, miny, maxy)


def build_backdrop_material():
    mat = bpy.data.materials.new("Studio_Twilight_Backdrop")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (900, 0)
    emit = N.new("ShaderNodeEmission"); emit.location = (660, 0)
    emit.inputs["Strength"].default_value = 1.0
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1500, 100)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-1320, 100)
    L.new(tc.outputs["Generated"], sep.inputs[0])
    # Remap the large backdrop plane so the central 8 m window (the hero frame)
    # carries the full twilight gradient; everything outside falls off to indigo.
    def remap(axis_socket, scale, loc):
        a = N.new("ShaderNodeMath"); a.operation = "SUBTRACT"; a.location = loc
        L.new(axis_socket, a.inputs[0]); a.inputs[1].default_value = 0.5
        b = N.new("ShaderNodeMath"); b.operation = "MULTIPLY"; b.location = (loc[0] + 180, loc[1])
        L.new(a.outputs[0], b.inputs[0]); b.inputs[1].default_value = scale
        c = N.new("ShaderNodeMath"); c.operation = "ADD"; c.location = (loc[0] + 360, loc[1])
        L.new(b.outputs[0], c.inputs[0]); c.inputs[1].default_value = 0.5
        return c.outputs[0]
    mux = remap(sep.outputs["X"], 3.75, (-1120, 160))
    mvy = remap(sep.outputs["Y"], 4.48, (-1120, -120))
    # vertical twilight ramp (bottom -> top)
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-640, 240)
    ramp.label = "Twilight Vertical Ramp"
    stops = [(0.00, "#090720"), (0.15, "#120C30"), (0.28, "#1E1040"), (0.38, "#2C1652"),
             (0.48, "#42205E"), (0.56, "#602E68"), (0.64, "#4A2562"), (0.74, "#2E1A54"),
             (0.85, "#190F40"), (1.00, "#09071F")]
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = lin(stops[0][1])
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = lin(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = lin(hx)
    L.new(mvy, ramp.inputs["Fac"])
    # radial warm dusk glow behind the island
    dx = N.new("ShaderNodeMath"); dx.operation = "MULTIPLY"; dx.location = (-640, -140)
    L.new(mux, dx.inputs[0]); dx.inputs[1].default_value = 2.2
    dx2 = N.new("ShaderNodeMath"); dx2.operation = "SUBTRACT"; dx2.location = (-820, -140)
    L.new(dx.outputs[0], dx2.inputs[0]); dx2.inputs[1].default_value = 1.10
    dy = N.new("ShaderNodeMath"); dy.operation = "MULTIPLY"; dy.location = (-640, -360)
    L.new(mvy, dy.inputs[0]); dy.inputs[1].default_value = 2.5
    dy2 = N.new("ShaderNodeMath"); dy2.operation = "SUBTRACT"; dy2.location = (-820, -360)
    L.new(dy.outputs[0], dy2.inputs[0]); dy2.inputs[1].default_value = 1.275
    dxsq = N.new("ShaderNodeMath"); dxsq.operation = "MULTIPLY"; dxsq.location = (-440, -140)
    L.new(dx2.outputs[0], dxsq.inputs[0]); L.new(dx2.outputs[0], dxsq.inputs[1])
    dysq = N.new("ShaderNodeMath"); dysq.operation = "MULTIPLY"; dysq.location = (-440, -360)
    L.new(dy2.outputs[0], dysq.inputs[0]); L.new(dy2.outputs[0], dysq.inputs[1])
    radd = N.new("ShaderNodeMath"); radd.operation = "ADD"; radd.location = (-260, -240)
    L.new(dxsq.outputs[0], radd.inputs[0]); L.new(dysq.outputs[0], radd.inputs[1])
    rsqrt = N.new("ShaderNodeMath"); rsqrt.operation = "SQRT"; rsqrt.location = (-80, -240)
    L.new(radd.outputs[0], rsqrt.inputs[0])
    glowramp = N.new("ShaderNodeValToRGB"); glowramp.location = (120, -240)
    glowramp.label = "Dusk Glow Falloff"
    glowramp.color_ramp.interpolation = "EASE"
    glowramp.color_ramp.elements[0].position = 0.04
    glowramp.color_ramp.elements[0].color = (0.50, 0.50, 0.50, 1.0)
    glowramp.color_ramp.elements[1].position = 0.42
    glowramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    L.new(rsqrt.outputs[0], glowramp.inputs["Fac"])
    mix = N.new("ShaderNodeMixRGB"); mix.blend_type = "MIX"; mix.location = (420, 120)
    mix.label = "Add Warm Dusk Glow"
    L.new(glowramp.outputs["Color"], mix.inputs["Fac"])
    L.new(ramp.outputs["Color"], mix.inputs["Color1"])
    mix.inputs["Color2"].default_value = (0.60, 0.22, 0.24, 1.0)
    L.new(mix.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def setup_studio(scene, studio, lanterns):
    # ---- World: cool indigo ambient fill (camera sees the backdrop mesh, not the world)
    world = bpy.data.worlds.new("Shrine_Twilight_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.045, 0.052, 0.175, 1.0)
    bg.inputs["Strength"].default_value = 0.50

    # ---- Twilight backdrop plane behind the diorama, square to the hero camera
    hd = hero_direction()                      # camera-to-target-reversed (target -> camera)
    cam_rot = hd.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = cam_rot @ Vector((1, 0, 0)), cam_rot @ Vector((0, 1, 0)), cam_rot @ Vector((0, 0, 1))
    W, H = 30.0, 37.5                           # 4:5, square to the hero camera; hero window = central 8 m
    me = bpy.data.meshes.new("Studio_Backdrop")
    me.from_pydata([(-W / 2, -H / 2, 0), (W / 2, -H / 2, 0), (W / 2, H / 2, 0), (-W / 2, H / 2, 0)],
                   [], [(0, 1, 2, 3)])
    me.materials.append(build_backdrop_material())
    me.update()
    bd = bpy.data.objects.new("Studio_Backdrop", me)
    studio.objects.link(bd)
    M = Matrix(((right.x, up.x, normal.x, 0.0),
                (right.y, up.y, normal.y, 0.0),
                (right.z, up.z, normal.z, 0.0),
                (0.0, 0.0, 0.0, 1.0)))
    center = Vector((0.0, 0.0, 0.42)) - hd * 18.0
    bd.matrix_world = Matrix.Translation(center) @ M

    # ---- Low golden sun at 15 deg elevation
    sun_data = bpy.data.lights.new("Light_Sun_Golden", "SUN")
    sun_data.energy = 5.8
    sun_data.angle = RAD(1.6)
    sun_data.color = lin("#FFCE86")[:3]
    sun = bpy.data.objects.new("Light_Sun_Golden", sun_data)
    studio.objects.link(sun)
    az, el = RAD(SUN_AZ_DEG), RAD(SUN_EL_DEG)
    to_sun = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    sun.rotation_euler = to_sun.to_track_quat("Z", "Y").to_euler()
    sun.location = to_sun * 9.0
    sun["role"] = "key_sun"
    sun["elevation_deg"] = SUN_EL_DEG
    sun["azimuth_deg"] = SUN_AZ_DEG

    def add_area(name, loc, target, energy, hexc, size, role):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.color = lin(hexc)[:3]
        data.shape = "DISK"
        data.size = size
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        obj.location = Vector(loc)
        look_at(obj, target)
        obj["role"] = role
        obj["color_hex"] = hexc
        return obj

    # cool sky fill from camera-left and a violet back rim so shadows stay readable
    add_area("Light_Fill_Cool", (-2.4, -1.8, 2.7), (0.0, 0.15, 0.35), 106.0, "#9A9CFF", 3.4, "cool_fill")
    add_area("Light_Rim_Violet", (-2.1, 2.7, 2.0), (-0.10, 0.15, 0.45), 150.0, "#B58CFF", 2.6, "cool_rim")
    add_area("Light_Warm_Bounce", (2.9, -2.9, 1.0), (0.05, -0.05, 0.20), 34.0, "#FFB070", 2.4, "warm_bounce")

    # ---- Warm point lights inside each lantern firebox
    for key, lan in zip(("A", "B"), lanterns):
        data = bpy.data.lights.new(f"Light_Lantern_{key}", "POINT")
        data.energy = 34.0
        data.color = lin("#FF9E48")[:3]
        data.shadow_soft_size = 0.045
        obj = bpy.data.objects.new(f"Light_Lantern_{key}", data)
        studio.objects.link(obj)
        obj.location = Vector(lan["core"]) + Vector((0.070, -0.070, 0.006))
        obj["firebox_centre"] = list(lan["core"])
        obj["role"] = "lantern_point"
        obj["color_hex"] = "#FFB45A"
        obj["lantern"] = lan["obj"].name
        lan["light"] = obj
        print(f"  lantern light {obj.name} at {tuple(round(v, 3) for v in obj.location)} energy {data.energy} W")
    return sun


def setup_cameras(scene, studio, diorama_coll, hero_exposure=0.30):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    pts = collect_diorama_points(list(diorama_coll.all_objects), depsgraph)

    # ---- Cam_Hero: orthographic isometric (elevation 35.264, azimuth 45 from +X toward -Y)
    hd = hero_direction()
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    fit_ortho_camera(cam, hd, pts, aspect=1200.0 / 1500.0, margin=1.09)
    cam["res_x"] = 1200
    cam["res_y"] = 1500
    cam["exposure"] = hero_exposure

    # ---- Cam_Detail: close-up of the torii, stair foot and right lantern
    cd = bpy.data.cameras.new("Cam_Detail")
    cdo = bpy.data.objects.new("Cam_Detail", cd)
    studio.objects.link(cdo)
    cd.lens = 58.0
    cd.sensor_width = 36.0
    cd.clip_start = 0.05
    cd.clip_end = 100.0
    tgt = Vector((0.46, -0.08, 0.33))
    d = Vector((0.52, -0.72, 0.42)).normalized()
    cdo.location = tgt + d * 2.75
    look_at(cdo, tgt)
    cdo["res_x"] = 1500
    cdo["res_y"] = 1000
    cdo["exposure"] = hero_exposure - 0.06

    # ---- Cam_Stairs: staircase winding up to the shrine roof
    cs = bpy.data.cameras.new("Cam_Stairs")
    cso = bpy.data.objects.new("Cam_Stairs", cs)
    studio.objects.link(cso)
    cs.lens = 48.0
    cs.sensor_width = 36.0
    cs.clip_start = 0.05
    cs.clip_end = 100.0
    tgt = Vector((0.09, 0.06, 0.655))
    d = Vector((0.60, -0.76, 0.40)).normalized()
    cso.location = tgt + d * 3.62
    look_at(cso, tgt)
    cso["res_x"] = 1400
    cso["res_y"] = 1000
    cso["exposure"] = hero_exposure - 0.06

    # ---- Cam_Petals: high orthographic plan for the scatter diagnostic
    cp = bpy.data.cameras.new("Cam_Petals")
    cpo = bpy.data.objects.new("Cam_Petals", cp)
    studio.objects.link(cpo)
    cp.type = "ORTHO"
    cp.ortho_scale = 2.15
    cp.clip_start = 0.1
    cp.clip_end = 100.0
    pd = hero_direction(az_deg=40.0, el_deg=58.0)
    cpo.rotation_euler = pd.to_track_quat("Z", "Y").to_euler()
    tgt = Vector((0.27, -0.06, 0.22))
    cpo.location = tgt + pd * 12.0
    cpo["res_x"] = 1400
    cpo["res_y"] = 1200
    cpo["exposure"] = 0.0

    # ---- Cam_Wide: optional landscape framing of the whole diorama
    cw = bpy.data.cameras.new("Cam_Wide")
    cwo = bpy.data.objects.new("Cam_Wide", cw)
    studio.objects.link(cwo)
    cw.type = "ORTHO"
    cw.clip_start = 0.1
    cw.clip_end = 200.0
    fit_ortho_camera(cwo, hd, pts, aspect=1600.0 / 1000.0, margin=1.05)
    cwo["res_x"] = 1600
    cwo["res_y"] = 1000
    cwo["exposure"] = hero_exposure

    scene.camera = cam
    return cam


def configure_render(scene):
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
    cy.max_bounces = 6
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 2
    cy.transparent_max_bounces = 4
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = 0.30
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1500
    scene.render.resolution_percentage = 100
    scene.frame_start = 1
    scene.frame_end = 1


def clear_scene():
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                  bpy.data.cameras, bpy.data.node_groups, bpy.data.worlds, bpy.data.images):
        for item in list(block):
            try:
                block.remove(item)
            except Exception:
                pass


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "MountainShrine"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    make_materials()

    diorama = bpy.data.collections.new("MountainShrine")
    scene.collection.children.link(diorama)
    guides = bpy.data.collections.new("Guides")
    scene.collection.children.link(guides)
    guides.hide_render = True
    protos = bpy.data.collections.new("Petal_Protos")
    guides.children.link(protos)
    protos.hide_render = True
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)

    root = bpy.data.objects.new("SakuraShrine", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.35
    diorama.objects.link(root)

    print("== island ==")
    rock, top_faces = build_island(diorama, root)
    print("== stairs ==")
    step_defs, keepout = build_stairs(diorama, root, guides)
    print("== torii ==")
    torii = build_torii(diorama, root)
    print("== lanterns ==")
    lantern_a = build_lantern("Lantern_A", diorama, root, uw_to_xy(0.500, -0.580), 12.0)
    lantern_b = build_lantern("Lantern_B", diorama, root, uw_to_xy(-0.060, -0.480), -18.0)
    print("== shrine ==")
    shrine = build_shrine(diorama, root)
    print("== ema rack ==")
    ema = build_ema_rack(diorama, root)
    print("== sakura ==")
    sakura = build_sakura(diorama, root)
    print("== garden ==")
    garden = build_garden(diorama, root, torii["xy"], [lantern_a, lantern_b], ema)
    print("== petals ==")
    proto_objs, proto_mats = build_petal_protos(protos)
    exclusions = [(torii["xy"][0], torii["xy"][1], 0.25),
                  (lantern_a["xy"][0], lantern_a["xy"][1], 0.14),
                  (lantern_b["xy"][0], lantern_b["xy"][1], 0.14),
                  (ema["xy"][0], ema["xy"][1], 0.21),
                  (TREE_XY[0], TREE_XY[1], 0.085)]
    scatter, g = build_petal_scatter(diorama, root, keepout, protos, rock, top_faces, exclusions)
    print("== studio ==")
    sun = setup_studio(scene, studio, [lantern_a, lantern_b])
    configure_render(scene)
    bpy.context.view_layer.update()
    cam = setup_cameras(scene, studio, diorama, hero_exposure=scene.view_settings.exposure)

    # quick evaluated-instance readback
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    n_inst = sum(1 for i in depsgraph.object_instances
                 if i.is_instance and i.parent is not None and i.parent.original.name == "Petal_Scatter")
    print(f"PETAL_INSTANCES_REALIZED {n_inst}")
    # store a few build-time facts for the audit's cross-checks
    scene["petal_seed"] = PETAL_SEED
    scene["petal_count"] = PETAL_COUNT
    scene["build_path_length"] = PATH_LEN
    out = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    print("SAVED", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
