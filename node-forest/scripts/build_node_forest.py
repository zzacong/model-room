"""Build Node Forest: a procedural low-poly forest diorama driven by Geometry Nodes.

Run:  Blender -b --factory-startup --python scripts/build_node_forest.py

The whole model is produced by one Geometry Nodes modifier, "Forest Generator",
on the `NodeForest` object. Its two exposed inputs are `Density` and `Seed`.
The node tree builds:
  - a 20 x 20 m triangulated terrain with gentle noise-based hills and one
    rocky knoll whose faces exceed 30 degrees;
  - a 3 m wide winding dirt path (orange `Path_Centerline` guide) with worn
    shoulders, packed ruts and stepping stones;
  - 250+ instanced trees drawn from three prototypes (pine, round deciduous,
    dead/bare) with random scale 0.7-1.3 and random Z rotation, excluded from
    slopes steeper than 30 degrees and kept clear of the path;
  - ground cover (boulders, meadow rocks, path stones, shrubs and grass tufts),
    all seeded from the same `Seed` input.
Terrain, trees and cover use one matte vertex-colour material, so the exported
GLB is a single mesh with one material and no textures.

`scene.blend` also holds the render-only `Studio` (ground plane, sun, fill
light, cameras) and the hidden `Prototypes` collection, none of which are
exported.
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Euler, Vector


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


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ----------------------------------------------------------------------------- dimensions
HALF = 10.0                 # terrain is 20 x 20 m, centred on the origin
GRID_N = 73                 # 72 x 72 cells -> 0.278 m facets, 10,368 terrain triangles
SOIL_BAND = 0.42            # topsoil cut band on the slab sides
BOTTOM_Z = -1.35            # flat underside of the diorama slab
KNOLL_CENTER = (-6.1, 0.6)
KNOLL_RADIUS = 2.60
KNOLL_HEIGHT = 1.90
KNOLL_CLEAR = 3.55          # bare rock clearing kept free of trees around the knoll
PATH_HALF_WIDTH = 1.5       # 3 m wide dirt path
PATH_CLEARANCE = 0.85       # trees keep this far beyond the dirt edge (min 2.35 m - wobble)
SLOPE_LIMIT_DEG = 30.0
COS30 = math.cos(math.radians(SLOPE_LIMIT_DEG))
TREE_INSET = 0.55           # tree trunks stay this far inside the tile border
BOTTOM_TREE_SINK = 0.06
DEFAULT_DENSITY = 1.0
DEFAULT_SEED = 11
DENSITY_SCALE = 0.56        # Density=1.0 -> 56% of the Poisson packing; 2.0 saturates it
POISSON_DMIN = 0.46
POISSON_MAX = 6.0

# Path centreline control points (Catmull-Rom, extended past the tile edge).
PATH_CTRL = [
    (-4.0, -12.5), (-3.4, -10.2), (-1.8, -7.2), (1.2, -4.4), (2.3, -1.8),
    (0.0, 0.0), (-1.4, 2.6), (-2.0, 5.0), (-0.6, 7.6), (1.8, 10.2), (2.6, 12.5),
]

# ----------------------------------------------------------------------------- colour helpers
def lin(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    conv = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (conv[0], conv[1], conv[2], alpha)


def grey(v):
    return (v, v, v, 1.0)


def shade(col, factor):
    return (col[0] * factor, col[1] * factor, col[2] * factor, 1.0)


def mix_col(a, b, t):
    t = max(0.0, min(1.0, t))
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t, 1.0)


def ramp_lookup(t, stops):
    if t <= stops[0][0]:
        return stops[0][1]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return mix_col(c0, c1, (t - p0) / (p1 - p0))
    return stops[-1][1]


def norm3(v):
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / length, v[1] / length, v[2] / length)


def face_normal(pts):
    nx = ny = nz = 0.0
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        nx += (p[1] - q[1]) * (p[2] + q[2])
        ny += (p[2] - q[2]) * (p[0] + q[0])
        nz += (p[0] - q[0]) * (p[1] + q[1])
    return norm3((nx, ny, nz))


def face_center(pts):
    n = float(len(pts))
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


# ----------------------------------------------------------------------------- prototype palettes (linear)
PINE_STOPS = [(0.00, lin("#1D4538")), (0.34, lin("#275949")), (0.60, lin("#35715A")),
              (0.82, lin("#4A8969")), (1.00, lin("#63A17E"))]
PINE_BARK_STOPS = [(0.0, lin("#3A2920")), (0.45, lin("#523A2B")), (0.8, lin("#644835")),
                   (1.0, lin("#71533D"))]
DECID_STOPS = [(0.00, lin("#897338")), (0.34, lin("#B1954A")), (0.64, lin("#C9AC5B")),
               (0.88, lin("#DBBC6A")), (1.00, lin("#E4C576"))]
DECID_BARK_STOPS = [(0.0, lin("#493326")), (0.45, lin("#5E4331")), (0.8, lin("#73543D")),
                    (1.0, lin("#806045"))]
DEAD_STOPS = [(0.00, lin("#544940")), (0.30, lin("#6F6256")), (0.58, lin("#8A7B6C")),
              (0.82, lin("#A69784")), (1.00, lin("#C0B29D"))]
ROCK_STOPS = [(0.00, lin("#514F4C")), (0.30, lin("#6B6863")), (0.58, lin("#88837B")),
              (0.82, lin("#A49B8D")), (1.00, lin("#B9AF9D"))]
MOSS_COL = lin("#6C7B58")
SHRUB_STOPS = [(0.00, lin("#5F8F72")), (0.40, lin("#7FAE89")), (0.72, lin("#9CC49C")),
               (1.00, lin("#BBD7AE"))]
BRACKEN_STOPS = [(0.00, lin("#8F7A3B")), (0.36, lin("#B79E50")), (0.66, lin("#D2B463")),
                 (0.90, lin("#E6C977")), (1.00, lin("#F0D78D"))]
TUFT_STOPS = [(0.00, lin("#5A8740")), (0.42, lin("#739E48")), (0.74, lin("#8BB253")),
              (1.00, lin("#A9C167"))]

# Terrain colour ramps used inside Geometry Nodes (linear RGBA stops).
GRASS_STOPS = [(0.28, lin("#386235")), (0.43, lin("#4E7C3C")), (0.56, lin("#659144")),
               (0.68, lin("#7FA84B")), (0.80, lin("#9CA957"))]
SHOULDER_STOPS = [(0.22, lin("#6F7A45")), (0.55, lin("#8C8350")), (0.82, lin("#A4935F"))]
DIRT_STOPS = [(0.22, lin("#84603F")), (0.40, lin("#A2784F")), (0.56, lin("#B98E60")),
              (0.72, lin("#C99F70")), (0.88, lin("#D5B085"))]
ROCK_TERRAIN_STOPS = [(0.25, lin("#5B5956")), (0.43, lin("#77736C")), (0.60, lin("#918B80")),
                      (0.78, lin("#A9A091")), (0.92, lin("#BCB3A1"))]
SOIL_STOPS = [(0.25, lin("#46332A")), (0.45, lin("#5A4132")), (0.64, lin("#6C4E3A")),
              (0.82, lin("#7A5A43"))]
BEDROCK_STOPS = [(0.25, lin("#57514C")), (0.43, lin("#6A625B")), (0.60, lin("#7C7268")),
                 (0.78, lin("#8D8173")), (0.92, lin("#9C8F7F"))]
SHOULDER_LIN = lin("#8C7D52")
MOSS_TERRAIN_LIN = lin("#6E7E58")

# Per-instance tint ramps (linear multipliers applied to foliage / rock / grass).
TINT_PINE_A, TINT_PINE_B = (0.84, 0.93, 0.94, 1.0), (1.08, 1.06, 0.96, 1.0)
TINT_DECID_STOPS = [(0.00, (0.46, 0.86, 0.44, 1.0)), (0.28, (0.70, 0.94, 0.56, 1.0)),
                    (0.50, (0.98, 0.92, 0.64, 1.0)), (0.74, (1.06, 0.72, 0.38, 1.0)),
                    (1.00, (1.10, 0.50, 0.24, 1.0))]
TINT_DEAD_A, TINT_DEAD_B = (0.86, 0.86, 0.92, 1.0), (1.10, 1.02, 0.94, 1.0)
TINT_ROCK_A, TINT_ROCK_B = (0.84, 0.86, 0.90, 1.0), (1.06, 1.02, 0.95, 1.0)
TINT_SHRUB_A, TINT_SHRUB_B = (0.78, 0.92, 0.86, 1.0), (1.08, 1.04, 0.84, 1.0)
TINT_BRACKEN_STOPS = TINT_DECID_STOPS
TINT_TUFT_A, TINT_TUFT_B = (0.80, 0.95, 0.70, 1.0), (1.10, 1.04, 0.80, 1.0)
TINT_STONE_A, TINT_STONE_B = (0.90, 0.87, 0.80, 1.0), (1.08, 1.03, 0.94, 1.0)


# ----------------------------------------------------------------------------- prototype mesh builder
class MB:
    """Tiny flat-shaded mesh builder carrying per-face colours and tint masks."""

    def __init__(self):
        self.v = []
        self.f = []
        self.c = []
        self.tint = []

    def vert(self, p):
        self.v.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.v) - 1

    def face(self, idxs, color, tint=0.0):
        self.f.append(tuple(idxs))
        self.c.append(color)
        self.tint.append(float(tint))

    def to_object(self, name, mat, coll, location):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.v, [], self.f)
        mesh.update()
        attr = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
        tattr = mesh.attributes.new(name="tintmask", type="FLOAT", domain="CORNER")
        for poly, col, tm in zip(mesh.polygons, self.c, self.tint):
            for li in poly.loop_indices:
                attr.data[li].color = col
                tattr.data[li].value = tm
        mesh.color_attributes.active_color = attr
        try:
            mesh.color_attributes.render_color_index = list(mesh.color_attributes).index(attr)
        except Exception:
            pass
        for poly in mesh.polygons:
            poly.use_smooth = False
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        obj.location = location
        coll.objects.link(obj)
        return obj


def icosphere(subdiv):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    bm.verts.ensure_lookup_table()
    verts = [tuple(v.co) for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


ICO2 = icosphere(2)
ICO1 = icosphere(1)


def add_tube(mb, pts, radii, sides, stops, rng, *, tint=0.0, tip=True, base_cap=True,
             jitter=0.06, bright=1.0, ref=(0.0, 1.0, 0.0), grad=(0.10, 0.90), color_fn=None):
    """Tapered, faceted limb through `pts` with pointed tip and optional base cap."""
    rings = []
    n = len(pts)
    for i, (p, r) in enumerate(zip(pts, radii)):
        p0 = pts[max(i - 1, 0)]
        p1 = pts[min(i + 1, n - 1)]
        tang = norm3((p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]))
        refv = Vector(ref)
        if abs(tang[0] * refv.x + tang[1] * refv.y + tang[2] * refv.z) > 0.94:
            refv = Vector((1.0, 0.0, 0.0))
        tv = Vector(tang)
        right = refv.cross(tv).normalized()
        up = tv.cross(right).normalized()
        ring = []
        for k in range(sides):
            ang = 2.0 * math.pi * k / sides + 0.35 * i
            rr = r * (1.0 + rng.uniform(-0.05, 0.05))
            co = Vector(p) + right * (math.cos(ang) * rr) + up * (math.sin(ang) * rr)
            ring.append(mb.vert(co))
        rings.append(ring)

    def seg_color(t, nz, rng_):
        if color_fn is not None:
            return color_fn(t, nz, rng_)
        tt = grad[0] + (grad[1] - grad[0]) * t + 0.14 * nz + rng_.uniform(-jitter, jitter)
        return shade(ramp_lookup(max(0.0, min(1.0, tt)), stops), bright)

    for i in range(n - 1):
        for k in range(sides):
            k2 = (k + 1) % sides
            a, b, c, d = rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]
            t = (i + 0.5) / (n - 1)
            for tri in ((a, b, c), (a, c, d)):
                co = [mb.v[j] for j in tri]
                nrm = face_normal(co)
                mb.face(tri, seg_color(t, nrm[2], rng), tint)
    if tip:
        last = Vector(pts[-1])
        prev = Vector(pts[-2])
        tang = (last - prev).normalized()
        tip_co = last + tang * max(0.10, radii[-1] * 3.2)
        tip_i = mb.vert(tip_co)
        for k in range(sides):
            k2 = (k + 1) % sides
            tri = (rings[-1][k], rings[-1][k2], tip_i)
            nrm = face_normal([mb.v[j] for j in tri])
            mb.face(tri, seg_color(1.0, nrm[2], rng), tint)
    if base_cap:
        center = Vector(pts[0]) - Vector((0.0, 0.0, 0.015))
        ci = mb.vert(center)
        for k in range(sides):
            k2 = (k + 1) % sides
            tri = (rings[0][k2], rings[0][k], ci)
            mb.face(tri, shade(stops[0][1], 0.55 * bright), tint)


def add_cone_tier(mb, base, radius, height, sides, stops, rng, *, tint=1.0, tier_t=0.0, bright=1.0):
    bx, by, bz = base
    rot = rng.uniform(0.0, 2.0 * math.pi)
    skirt, shoulder = [], []
    for k in range(sides):
        ang = rot + 2.0 * math.pi * k / sides
        rr = radius * (1.0 if k % 2 == 0 else 0.77) * (1.0 + rng.uniform(-0.05, 0.05))
        zz = bz + (0.0 if k % 2 == 0 else 0.10) + rng.uniform(-0.025, 0.025)
        skirt.append(mb.vert((bx + rr * math.cos(ang), by + rr * math.sin(ang), zz)))
        rs = radius * 0.50 * (1.0 + rng.uniform(-0.06, 0.06))
        shoulder.append(mb.vert((bx + rs * math.cos(ang), by + rs * math.sin(ang),
                                 bz + height * 0.54 + rng.uniform(-0.03, 0.03))))
    apex = mb.vert((bx + rng.uniform(-0.05, 0.05), by + rng.uniform(-0.05, 0.05), bz + height))

    def col_for(tri):
        co = [mb.v[j] for j in tri]
        nrm = face_normal(co)
        c = face_center(co)
        hfrac = max(0.0, min(1.0, (c[2] - bz) / height))
        tt = (0.12 + 0.36 * hfrac + 0.30 * tier_t + 0.26 * nrm[2]
              + rng.uniform(-0.08, 0.08))
        return shade(ramp_lookup(max(0.0, min(1.0, tt)), stops), bright)

    for k in range(sides):
        k2 = (k + 1) % sides
        for tri in ((skirt[k], skirt[k2], shoulder[k2]), (skirt[k], shoulder[k2], shoulder[k]),
                    (shoulder[k], shoulder[k2], apex)):
            mb.face(tri, col_for(tri), tint)


def add_blob(mb, center, radii, stops, rng, *, ico=ICO2, tint=1.0, jitter=0.11, bright=1.0,
             stops_by_z=None):
    unit_v, unit_f = ico
    rz = rng.uniform(0.0, 2.0 * math.pi)
    tx, ty = rng.uniform(-0.22, 0.22), rng.uniform(-0.22, 0.22)
    rot = Euler((tx, ty, rz), "XYZ").to_matrix()
    idx = []
    for (x, y, z) in unit_v:
        s = 1.0 + rng.uniform(-jitter, jitter)
        co = rot @ Vector((x * s, y * s, z * s))
        idx.append(mb.vert((center[0] + co.x * radii[0], center[1] + co.y * radii[1],
                            center[2] + co.z * radii[2])))
    for f in unit_f:
        tri = tuple(idx[i] for i in f)
        co = [mb.v[j] for j in tri]
        nrm = face_normal(co)
        c = face_center(co)
        local_h = max(0.0, min(1.0, (c[2] - (center[2] - radii[2])) / (2.0 * radii[2])))
        tt = 0.26 + 0.34 * local_h + 0.30 * (nrm[2] * 0.5 + 0.5) + rng.uniform(-0.07, 0.07)
        col = shade(ramp_lookup(max(0.0, min(1.0, tt)), stops), bright * rng.uniform(0.95, 1.05))
        mb.face(tri, col, tint)


# ----------------------------------------------------------------------------- tree prototypes
def build_tree_pine(mb, rng):
    add_tube(mb, [(0, 0, 0), (0.01, 0.008, 0.16), (0.0, 0.0, 0.62), (0.012, -0.01, 1.28)],
             [0.29, 0.20, 0.155, 0.105], 7, PINE_BARK_STOPS, rng, tint=0.0, tip=True,
             base_cap=True, jitter=0.10, grad=(0.05, 0.75))
    tiers = [(0.84, 1.24, 1.64), (1.70, 1.03, 1.48), (2.54, 0.79, 1.34), (3.34, 0.52, 1.16)]
    for i, (bz, r, h) in enumerate(tiers):
        add_cone_tier(mb, (rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04), bz), r, h, 8,
                      PINE_STOPS, rng, tint=1.0, tier_t=i / (len(tiers) - 1), bright=1.0)


def build_tree_deciduous(mb, rng):
    add_tube(mb, [(0, 0, 0), (0.02, -0.01, 0.14), (0.03, 0.01, 0.78), (-0.03, 0.03, 1.38)],
             [0.31, 0.215, 0.17, 0.14], 7, DECID_BARK_STOPS, rng, tint=0.0, tip=True,
             base_cap=True, jitter=0.10, grad=(0.05, 0.78))
    add_tube(mb, [(-0.03, 0.03, 1.34), (-0.36, 0.16, 1.86), (-0.66, 0.24, 2.24)],
             [0.115, 0.085, 0.05], 5, DECID_BARK_STOPS, rng, tint=0.0, tip=True,
             base_cap=False, jitter=0.10, grad=(0.35, 0.85))
    add_tube(mb, [(0.01, 0.01, 1.30), (0.36, -0.15, 1.88), (0.64, -0.28, 2.20)],
             [0.11, 0.082, 0.048], 5, DECID_BARK_STOPS, rng, tint=0.0, tip=True,
             base_cap=False, jitter=0.10, grad=(0.35, 0.85))
    add_blob(mb, (0.02, 0.0, 2.56), (1.16, 1.12, 1.00), DECID_STOPS, rng, bright=0.95, jitter=0.09)
    add_blob(mb, (-0.60, 0.26, 2.10), (0.86, 0.84, 0.74), DECID_STOPS, rng, ico=ICO1, bright=0.89, jitter=0.14)
    add_blob(mb, (0.58, -0.30, 2.16), (0.88, 0.86, 0.76), DECID_STOPS, rng, ico=ICO1, bright=0.93, jitter=0.14)
    add_blob(mb, (0.12, 0.30, 3.06), (0.68, 0.66, 0.60), DECID_STOPS, rng, ico=ICO1, bright=1.06, jitter=0.14)


def build_tree_dead(mb, rng):
    trunk = [(0.0, 0.0, 0.0), (0.03, 0.015, 0.22), (0.07, 0.05, 0.86), (-0.04, 0.08, 1.42),
             (0.08, 0.0, 2.02), (0.03, 0.07, 2.55), (0.11, 0.10, 3.02)]
    radii = [0.25, 0.185, 0.15, 0.115, 0.085, 0.062, 0.042]
    add_tube(mb, trunk, radii, 6, DEAD_STOPS, rng, tint=1.0, tip=True, base_cap=True,
             jitter=0.09, grad=(0.04, 0.66))

    def branch(start, dirs, lengths, r0, sides=4, g0=0.35, g1=0.95):
        pts = [start]
        cur = Vector(start)
        for d, ln in zip(dirs, lengths):
            dv = Vector(norm3(d)) * ln
            cur = cur + dv
            pts.append((cur.x, cur.y, cur.z))
        radii_ = [r0 * (1.0 - 0.62 * i / (len(pts) - 1)) for i in range(len(pts))]
        radii_[-1] = max(0.028, radii_[-1] * 0.55)
        add_tube(mb, pts, radii_, sides, DEAD_STOPS, rng, tint=1.0, tip=True, base_cap=False,
                 jitter=0.09, grad=(g0, g1), ref=(0.0, 0.0, 1.0) if abs(dirs[0][2]) < 0.8 else (0.0, 1.0, 0.0))

    branch((0.055, 0.04, 1.05), [(0.82, 0.25, 0.52), (0.62, -0.38, 0.62)], [0.78, 0.62], 0.085)
    branch((0.055, 0.04, 1.10), [(0.35, 0.22, 0.90), (0.45, 0.25, 0.55)], [0.52, 0.42], 0.052)
    branch((-0.015, 0.07, 1.46), [(-0.86, -0.22, 0.52), (-0.42, 0.30, 0.62)], [0.80, 0.60], 0.074)
    branch((-0.015, 0.07, 1.52), [(-0.25, -0.30, 0.92)], [0.58], 0.048)
    branch((0.045, 0.03, 1.98), [(0.28, 0.86, 0.50), (0.42, 0.36, 0.62)], [0.62, 0.48], 0.062)
    branch((0.045, 0.03, 2.03), [(0.72, -0.42, 0.56)], [0.56], 0.045)
    branch((0.025, 0.065, 2.46), [(-0.58, -0.62, 0.52), (-0.25, -0.35, 0.66)], [0.62, 0.50], 0.052)
    branch((0.035, 0.08, 2.74), [(0.36, -0.30, 0.62), (0.30, 0.34, 0.42)], [0.46, 0.36], 0.042, g0=0.55)
    branch((0.06, 0.09, 2.86), [(-0.34, 0.44, 0.60), (-0.30, 0.20, 0.36)], [0.40, 0.30], 0.036, g0=0.6)
    # Lift the whole tree a little so bare crowns clear the round canopies.
    mb.v = [(x, y, z * 1.13) for (x, y, z) in mb.v]


# ----------------------------------------------------------------------------- ground-cover prototypes
def build_rock_boulder(mb, rng):
    verts, faces = ICO2
    rot = Euler((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, 6.28)), "XYZ").to_matrix()
    idx = []
    for (x, y, z) in verts:
        s = 1.0 + rng.uniform(-0.16, 0.16)
        co = rot @ Vector((x * s, y * s, z * s * 0.72 + 0.18))
        idx.append(mb.vert((co.x * 1.0, co.y * 0.86, max(-0.28, co.z))))
    for f in faces:
        tri = tuple(idx[i] for i in f)
        co = [mb.v[j] for j in tri]
        nrm = face_normal(co)
        c = face_center(co)
        tt = 0.40 + 0.30 * nrm[2] + 0.22 * (c[2] / 0.7) + rng.uniform(-0.10, 0.10)
        col = ramp_lookup(max(0.0, min(1.0, tt)), ROCK_STOPS)
        if nrm[2] > 0.25:
            moss_f = max(0.0, min(1.0, (nrm[2] - 0.25) / 0.6)) * rng.uniform(0.25, 0.8)
            col = mix_col(col, MOSS_COL, moss_f * 0.8)
        mb.face(tri, shade(col, rng.uniform(0.94, 1.05)), tint=1.0)


def build_rock_crag(mb, rng):
    # Two stacked angular lumps that read as a fractured outcrop.
    for si, (off, rr, hh) in enumerate([((-0.18, 0.05), (0.78, 0.70, 0.88), 0.42),
                                        ((0.34, -0.12), (0.62, 0.58, 0.66), 0.30)]):
        verts, faces = ICO1 if si == 1 else ICO2
        rot = Euler((rng.uniform(-0.35, 0.35), rng.uniform(-0.4, 0.4), rng.uniform(0, 6.28)), "XYZ").to_matrix()
        idx = []
        for (x, y, z) in verts:
            s = 1.0 + rng.uniform(-0.20, 0.20)
            co = rot @ Vector((x * s, y * s, z * s))
            px = off[0] + co.x * rr[0]
            py = off[1] + co.y * rr[1]
            pz = co.z * rr[2] + hh
            idx.append(mb.vert((px, py, max(-0.26, pz))))
        for f in faces:
            tri = tuple(idx[i] for i in f)
            co = [mb.v[j] for j in tri]
            nrm = face_normal(co)
            c = face_center(co)
            tt = 0.38 + 0.30 * nrm[2] + 0.20 * (c[2] / 0.95) + rng.uniform(-0.10, 0.10)
            col = ramp_lookup(max(0.0, min(1.0, tt)), ROCK_STOPS)
            if nrm[2] > 0.30:
                col = mix_col(col, MOSS_COL, rng.uniform(0.15, 0.55))
            mb.face(tri, shade(col, rng.uniform(0.94, 1.05)), tint=1.0)


def build_bush_shrub(mb, rng):
    add_tube(mb, [(0, 0, 0), (0.02, 0.01, 0.22)], [0.075, 0.055], 5, DECID_BARK_STOPS, rng,
             tint=0.0, tip=False, base_cap=False, jitter=0.1)
    add_blob(mb, (0.0, 0.02, 0.42), (0.50, 0.46, 0.36), SHRUB_STOPS, rng, ico=ICO1, jitter=0.16,
             bright=0.96)
    add_blob(mb, (0.34, -0.16, 0.32), (0.36, 0.34, 0.27), SHRUB_STOPS, rng, ico=ICO1, jitter=0.16,
             bright=0.90)
    add_blob(mb, (-0.32, 0.15, 0.30), (0.34, 0.32, 0.26), SHRUB_STOPS, rng, ico=ICO1, jitter=0.16,
             bright=1.04)


def build_bush_bracken(mb, rng):
    for center, radii, br in [((0.0, 0.0, 0.30), (0.44, 0.40, 0.27), 0.98),
                              ((0.36, 0.10, 0.24), (0.30, 0.30, 0.22), 0.90),
                              ((-0.34, -0.12, 0.24), (0.31, 0.29, 0.22), 1.05),
                              ((0.02, -0.36, 0.22), (0.28, 0.27, 0.20), 0.94)]:
        add_blob(mb, center, radii, BRACKEN_STOPS, rng, ico=ICO1, jitter=0.18, bright=br)


def build_tuft(mb, rng):
    blades = 6
    for i in range(blades):
        ang = i * (2.0 * math.pi / blades) + rng.uniform(-0.35, 0.35)
        dx, dy = math.cos(ang), math.sin(ang)
        sx, sy = -dy, dx
        base = Vector((rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), -0.02))
        ln = rng.uniform(0.30, 0.56)
        lean = rng.uniform(0.25, 0.75) * ln
        w = rng.uniform(0.035, 0.058)
        mid = base + Vector((dx * lean * 0.42, dy * lean * 0.42, ln * 0.58))
        tip = base + Vector((dx * lean, dy * lean, ln))
        side = Vector((sx, sy, 0.0))
        b0 = mb.vert(base - side * w)
        b1 = mb.vert(base + side * w)
        m0 = mb.vert(mid - side * (w * 0.62))
        m1 = mb.vert(mid + side * (w * 0.62))
        tp = mb.vert(tip)
        c_low = ramp_lookup(rng.uniform(0.05, 0.25), TUFT_STOPS)
        c_mid = ramp_lookup(rng.uniform(0.45, 0.65), TUFT_STOPS)
        c_top = ramp_lookup(rng.uniform(0.78, 1.0), TUFT_STOPS)
        # The Forest_Matte material is double-sided, so one face per blade is enough.
        for tri, col in (((b0, b1, m1), c_low), ((b0, m1, m0), c_low),
                         ((m0, m1, tp), c_mid)):
            mb.face(tri, shade(col, rng.uniform(0.96, 1.04)), tint=1.0)


# ----------------------------------------------------------------------------- path curve
def catmull_rom(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return tuple(0.5 * ((2.0 * p1[i]) + (-p0[i] + p2[i]) * t
                        + (2.0 * p0[i] - 5.0 * p1[i] + 4.0 * p2[i] - p3[i]) * t2
                        + (-p0[i] + 3.0 * p1[i] - 3.0 * p2[i] + p3[i]) * t3) for i in range(2))


def sample_path(ctrl=PATH_CTRL, step=0.30):
    pts = []
    for i in range(1, len(ctrl) - 2):
        p0, p1, p2, p3 = ctrl[i - 1], ctrl[i], ctrl[i + 1], ctrl[i + 2]
        seg = math.dist(p1, p2)
        n = max(2, int(round(seg / step)))
        for k in range(n):
            pts.append(catmull_rom(p0, p1, p2, p3, k / n))
    pts.append(ctrl[-2])
    return pts


def build_path_curve(coll):
    pts = sample_path()
    cu = bpy.data.curves.new("Path_Centerline", "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, (x, y) in zip(sp.points, pts):
        p.co = (x, y, 1.5, 1.0)
    cu.resolution_u = 1
    obj = bpy.data.objects.new("Path_Centerline", cu)
    obj.hide_render = True
    coll.objects.link(obj)
    return obj, pts


# ----------------------------------------------------------------------------- materials
def build_materials():
    mat = bpy.data.materials.new("Forest_Matte")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    vc.location = (-320, 220)
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Metallic"].default_value = 0.0
    mat.use_backface_culling = False
    mat.diffuse_color = (0.25, 0.42, 0.16, 1.0)
    return mat


# ----------------------------------------------------------------------------- geometry nodes helpers
def add_iface(group, name, socket_type, direction="INPUT", default=None, minv=None, maxv=None, desc=None):
    s = group.interface.new_socket(name=name, in_out=direction, socket_type=socket_type)
    if default is not None:
        s.default_value = default
    if minv is not None:
        s.min_value = minv
    if maxv is not None:
        s.max_value = maxv
    if desc is not None:
        s.description = desc
    return s


def new_group(name, inputs=(), outputs=()):
    g = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for spec in inputs:
        add_iface(g, direction="INPUT", **spec)
    for spec in outputs:
        add_iface(g, direction="OUTPUT", **spec)
    return g


def pick_in(node, key):
    if isinstance(key, int):
        return [s for s in node.inputs if s.enabled][key]
    for s in node.inputs:
        if s.enabled and s.identifier == key:
            return s
    for s in node.inputs:
        if s.enabled and s.name == key:
            return s
    for s in node.inputs:
        if s.identifier == key or s.name == key:
            return s
    raise KeyError(f"{node.bl_idname}: no input {key!r}; have {[(s.name, s.identifier, s.enabled) for s in node.inputs]}")


def pick_out(node, key=None, stype=None):
    if isinstance(key, int):
        return [s for s in node.outputs if s.enabled][key]
    for s in node.outputs:
        if not s.enabled:
            continue
        if stype is not None and s.type != stype:
            continue
        if key is None or s.name == key or s.identifier == key:
            return s
    raise KeyError(f"{node.bl_idname}: no output {key!r}/{stype}; have {[(s.name, s.identifier, s.enabled) for s in node.outputs]}")


def connect(g, val, sock):
    if isinstance(val, bpy.types.NodeSocket):
        g.links.new(val, sock)
    else:
        if sock.type == "RGBA" and isinstance(val, (tuple, list)) and len(val) == 3:
            val = (*val, 1.0)
        sock.default_value = val


def gnode(g, type_, loc=(0, 0), label=None, **props):
    n = g.nodes.new(type_)
    n.location = loc
    if label:
        n.label = label
    for k, v in props.items():
        setattr(n, k, v)
    return n


def math_node(g, op, a, b=None, c=None, clamp=False, loc=(0, 0), label=None):
    n = gnode(g, "ShaderNodeMath", loc, label=label, operation=op, use_clamp=clamp)
    for i, v in enumerate((a, b, c)):
        if v is not None:
            connect(g, v, n.inputs[i])
    return n.outputs[0]


def vmath(g, op, a, b=None, scale=None, loc=(0, 0)):
    n = gnode(g, "ShaderNodeVectorMath", loc, operation=op)
    connect(g, a, n.inputs[0])
    if b is not None:
        connect(g, b, n.inputs[1])
    if scale is not None:
        connect(g, scale, n.inputs[3])
    if op in ("LENGTH", "DISTANCE", "DOT_PRODUCT"):
        return pick_out(n, stype="VALUE")
    return pick_out(n, stype="VECTOR")


def xyz(g, x=0.0, y=0.0, z=0.0, loc=(0, 0)):
    n = gnode(g, "ShaderNodeCombineXYZ", loc)
    connect(g, x, n.inputs[0])
    connect(g, y, n.inputs[1])
    connect(g, z, n.inputs[2])
    return n.outputs[0]


def sep_xyz(g, vec, loc=(0, 0)):
    n = gnode(g, "ShaderNodeSeparateXYZ", loc)
    connect(g, vec, n.inputs[0])
    return n.outputs[0], n.outputs[1], n.outputs[2]


def map_range(g, val, fmin, fmax, tmin, tmax, interp="LINEAR", clamp=True, loc=(0, 0)):
    n = gnode(g, "ShaderNodeMapRange", loc, data_type="FLOAT", interpolation_type=interp, clamp=clamp)
    connect(g, val, n.inputs[0])
    connect(g, fmin, n.inputs[1])
    connect(g, fmax, n.inputs[2])
    connect(g, tmin, n.inputs[3])
    connect(g, tmax, n.inputs[4])
    return n.outputs[0]


def noise_tex(g, vec, scale, detail=2.0, rough=0.5, distortion=0.0, loc=(0, 0)):
    n = gnode(g, "ShaderNodeTexNoise", loc, noise_dimensions="3D")
    connect(g, vec, n.inputs["Vector"])
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    n.inputs["Distortion"].default_value = distortion
    return pick_out(n, stype="VALUE")


def white_noise(g, vec, loc=(0, 0)):
    n = gnode(g, "ShaderNodeTexWhiteNoise", loc, noise_dimensions="3D")
    connect(g, vec, n.inputs["Vector"])
    return pick_out(n, stype="VALUE")


def color_ramp(g, fac, stops, loc=(0, 0), interp="LINEAR"):
    n = gnode(g, "ShaderNodeValToRGB", loc)
    cr = n.color_ramp
    cr.interpolation = interp
    while len(cr.elements) > 1:
        cr.elements.remove(cr.elements[-1])
    e0 = cr.elements[0]
    e0.position = stops[0][0]
    e0.color = stops[0][1]
    for pos, col in stops[1:]:
        e = cr.elements.new(pos)
        e.color = col
    connect(g, fac, n.inputs[0])
    return pick_out(n, stype="RGBA")


def mix_color(g, fac, a, b, blend="MIX", loc=(0, 0)):
    n = gnode(g, "ShaderNodeMix", loc, data_type="RGBA", blend_type=blend)
    n.clamp_factor = True
    connect(g, fac, pick_in(n, "Factor_Float"))
    connect(g, a, pick_in(n, "A_Color"))
    connect(g, b, pick_in(n, "B_Color"))
    return pick_out(n, stype="RGBA")


def switch(g, input_type, cond, if_false, if_true, loc=(0, 0)):
    n = gnode(g, "GeometryNodeSwitch", loc, input_type=input_type)
    connect(g, cond, pick_in(n, "Switch"))
    connect(g, if_false, pick_in(n, "False"))
    connect(g, if_true, pick_in(n, "True"))
    return pick_out(n, stype=None)


def compare(g, op, a, b, data_type="FLOAT", loc=(0, 0)):
    n = gnode(g, "FunctionNodeCompare", loc, data_type=data_type, operation=op)
    ins = [s for s in n.inputs if s.enabled]
    connect(g, a, ins[0])
    connect(g, b, ins[1])
    return pick_out(n, stype="BOOLEAN")


def bool_op(g, op, a, b=None, c=None, loc=(0, 0)):
    n = gnode(g, "FunctionNodeBooleanMath", loc, operation=op)
    connect(g, a, n.inputs[0])
    if b is not None:
        connect(g, b, n.inputs[1])
    out = pick_out(n, stype="BOOLEAN")
    if c is not None:
        n2 = gnode(g, "FunctionNodeBooleanMath", (loc[0] + 60, loc[1] - 150), operation=op)
        connect(g, out, n2.inputs[0])
        connect(g, c, n2.inputs[1])
        return pick_out(n2, stype="BOOLEAN")
    return out


def named_attr(g, name, data_type="FLOAT", loc=(0, 0)):
    n = gnode(g, "GeometryNodeInputNamedAttribute", loc, data_type=data_type)
    n.inputs["Name"].default_value = name
    return pick_out(n, stype=None)


def store_attr(g, geo, name, value, data_type="FLOAT", domain="POINT", loc=(0, 0)):
    n = gnode(g, "GeometryNodeStoreNamedAttribute", loc, data_type=data_type, domain=domain)
    connect(g, geo, pick_in(n, "Geometry"))
    pick_in(n, "Name").default_value = name
    connect(g, value, pick_in(n, "Value"))
    return pick_out(n, stype="GEOMETRY")


def int_add(g, seed_socket, k, loc=(0, 0)):
    try:
        n = gnode(g, "FunctionNodeIntegerMath", loc, operation="ADD")
        connect(g, seed_socket, n.inputs[0])
        n.inputs[1].default_value = int(k)
        return n.outputs[0]
    except Exception:
        n = gnode(g, "ShaderNodeMath", loc, operation="ADD")
        connect(g, seed_socket, n.inputs[0])
        n.inputs[1].default_value = float(k)
        return n.outputs[0]


def rand_float(g, lo, hi, seed_socket, id_socket=None, loc=(0, 0)):
    n = gnode(g, "FunctionNodeRandomValue", loc, data_type="FLOAT")
    connect(g, lo, pick_in(n, "Min"))
    connect(g, hi, pick_in(n, "Max"))
    connect(g, seed_socket, pick_in(n, "Seed"))
    if id_socket is not None:
        connect(g, id_socket, pick_in(n, "ID"))
    return pick_out(n, stype="VALUE")


def group_node(g, tree, loc=(0, 0), label=None, **inputs):
    n = gnode(g, "GeometryNodeGroup", loc, label=label)
    n.node_tree = tree
    for k, v in inputs.items():
        connect(g, v, pick_in(n, k))
    return n


# ----------------------------------------------------------------------------- node group: path field
def build_path_field_group():
    g = new_group("NF Path Field",
                  inputs=[{"name": "Position", "socket_type": "NodeSocketVector"},
                          {"name": "Path", "socket_type": "NodeSocketGeometry"}],
                  outputs=[{"name": "Raw Distance", "socket_type": "NodeSocketFloat"},
                           {"name": "Edge Distance", "socket_type": "NodeSocketFloat"}])
    gi = gnode(g, "NodeGroupInput", (-900, 0))
    go = gnode(g, "NodeGroupOutput", (620, -60))
    ctm = gnode(g, "GeometryNodeCurveToMesh", (-620, 260))
    connect(g, gi.outputs["Path"], pick_in(ctm, "Curve"))
    # Flatten both the polyline and the sample position onto z = 0 so proximity is a
    # pure plan-view distance: the 3 m corridor must not pinch or widen on hills.
    cpos = gnode(g, "GeometryNodeInputPosition", (-620, 80)).outputs[0]
    _, _, cz = sep_xyz(g, cpos, (-400, 80))
    cflat = gnode(g, "GeometryNodeSetPosition", (-160, 260))
    connect(g, pick_out(ctm, stype="GEOMETRY"), pick_in(cflat, "Geometry"))
    connect(g, xyz(g, 0.0, 0.0, math_node(g, "MULTIPLY", cz, -1.0, loc=(-180, 80)), loc=(-180, -60)), pick_in(cflat, "Offset"))
    px, py, _ = sep_xyz(g, gi.outputs["Position"], (-620, -200))
    flat_pos = xyz(g, px, py, 0.0, loc=(-400, -200))
    prox = gnode(g, "GeometryNodeProximity", (-160, -80), target_element="EDGES")
    connect(g, pick_out(cflat, stype="GEOMETRY"), pick_in(prox, "Geometry"))
    connect(g, flat_pos, pick_in(prox, "Source Position"))
    dist = pick_out(prox, "Distance")
    nz = noise_tex(g, flat_pos, 0.72, detail=2.0, rough=0.5, distortion=0.25, loc=(-620, -400))
    wob = map_range(g, nz, 0.32, 0.68, -0.28, 0.28, loc=(-360, -400))
    edge = math_node(g, "SUBTRACT", math_node(g, "ADD", dist, wob, loc=(120, -120)), PATH_HALF_WIDTH, loc=(340, -60))
    connect(g, dist, pick_in(go, "Raw Distance"))
    connect(g, edge, pick_in(go, "Edge Distance"))
    return g


# ----------------------------------------------------------------------------- node group: terrain surface
def build_terrain_surface_group():
    g = new_group("NF Terrain Surface", outputs=[{"name": "Surface", "socket_type": "NodeSocketGeometry"}])
    go = gnode(g, "NodeGroupOutput", (1500, 0))
    grid = gnode(g, "GeometryNodeMeshGrid", (-1250, 100))
    grid.inputs["Size X"].default_value = 2.0 * HALF
    grid.inputs["Size Y"].default_value = 2.0 * HALF
    grid.inputs["Vertices X"].default_value = GRID_N
    grid.inputs["Vertices Y"].default_value = GRID_N
    tri = gnode(g, "GeometryNodeTriangulate", (-1000, 100))
    pick_in(tri, "Quad Method").default_value = "Fixed Alternate"
    connect(g, grid.outputs["Mesh"], pick_in(tri, "Mesh"))

    pos = gnode(g, "GeometryNodeInputPosition", (-1250, -260)).outputs[0]

    def noise_component(vector, scale, detail, rough, loc, label):
        n = gnode(g, "ShaderNodeTexNoise", loc, label=label, noise_dimensions="3D")
        connect(g, vector, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        return pick_out(n, stype="VALUE")

    # Gentle rolling hills from two octaves of Perlin noise (band-limited to the tile).
    v1 = vmath(g, "ADD", pos, (13.1, -7.4, 2.2), loc=(-1050, -420))
    n1 = noise_component(v1, 0.125, 2.0, 0.48, (-800, -420), "Hill noise (broad)")
    h1 = map_range(g, n1, 0.27, 0.73, -0.64, 0.68, loc=(-520, -420))
    v2 = vmath(g, "ADD", pos, (-4.0, 8.0, 1.0), loc=(-1050, -640))
    n2 = noise_component(v2, 0.36, 1.0, 0.5, (-800, -640), "Hill noise (detail)")
    h2 = map_range(g, n2, 0.30, 0.70, -0.17, 0.17, loc=(-520, -640))

    # Rocky knoll: smoothstep bell whose flanks rise past 30 degrees.
    rel = vmath(g, "SUBTRACT", pos, (KNOLL_CENTER[0], KNOLL_CENTER[1], 0.0), loc=(-1050, -860))
    rels = vmath(g, "MULTIPLY", rel, (1.0, 0.90, 0.0), loc=(-800, -860))
    rad = vmath(g, "LENGTH", rels, loc=(-540, -860))
    bell = map_range(g, rad, 0.0, KNOLL_RADIUS, 1.0, 0.0, interp="SMOOTHSTEP", loc=(-280, -860))
    h3 = math_node(g, "MULTIPLY", bell, KNOLL_HEIGHT, loc=(0, -860))

    h = math_node(g, "ADD", math_node(g, "ADD", h1, h2, loc=(40, -520)), h3, loc=(260, -640))
    setpos = gnode(g, "GeometryNodeSetPosition", (160, 100))
    connect(g, pick_out(tri, stype="GEOMETRY"), pick_in(setpos, "Geometry"))
    connect(g, xyz(g, 0.0, 0.0, h, loc=(0, 0)), pick_in(setpos, "Offset"))

    pos2 = gnode(g, "GeometryNodeInputPosition", (380, -200)).outputs[0]
    _, _, zpos = sep_xyz(g, pos2, (560, -200))
    stored = store_attr(g, pick_out(setpos, stype="GEOMETRY"), "surf_z", zpos,
                        data_type="FLOAT", domain="POINT", loc=(740, 100))
    flat = gnode(g, "GeometryNodeSetShadeSmooth", (1000, 100))
    connect(g, stored, pick_in(flat, "Geometry"))
    pick_in(flat, "Shade Smooth").default_value = False
    connect(g, pick_out(flat, stype="GEOMETRY"), pick_in(go, "Surface"))
    return g


# ----------------------------------------------------------------------------- node group: terrain slab
def build_terrain_slab_group(path_field, lowpoly):
    g = new_group("NF Terrain Slab",
                  inputs=[{"name": "Surface", "socket_type": "NodeSocketGeometry"},
                          {"name": "Path", "socket_type": "NodeSocketGeometry"}],
                  outputs=[{"name": "Slab", "socket_type": "NodeSocketGeometry"}])
    gi = gnode(g, "NodeGroupInput", (-1900, 200))
    go = gnode(g, "NodeGroupOutput", (2300, 0))

    # --- extrusion of the cut sides and flat underside
    edge_nb = gnode(g, "GeometryNodeInputMeshEdgeNeighbors", (-1650, -120))
    boundary = compare(g, "EQUAL", edge_nb.outputs[0], 1, data_type="INT", loc=(-1400, -120))
    ext1 = gnode(g, "GeometryNodeExtrudeMesh", (-1150, 160), mode="EDGES")
    pick_in(ext1, "Offset").default_value = (0.0, 0.0, 0.0)
    pick_in(ext1, "Offset Scale").default_value = 0.0
    connect(g, gi.outputs["Surface"], pick_in(ext1, "Mesh"))
    connect(g, boundary, pick_in(ext1, "Selection"))

    surf_z_p = named_attr(g, "surf_z", "FLOAT", loc=(-1150, -220))
    pos_p = gnode(g, "GeometryNodeInputPosition", (-1150, -400)).outputs[0]
    _, _, pz = sep_xyz(g, pos_p, (-900, -400))
    soil_off = math_node(g, "SUBTRACT", math_node(g, "SUBTRACT", surf_z_p, SOIL_BAND, loc=(-640, -300)), pz, loc=(-420, -300))
    sp1 = gnode(g, "GeometryNodeSetPosition", (-160, 160))
    connect(g, pick_out(ext1, "Mesh"), pick_in(sp1, "Geometry"))
    connect(g, pick_out(ext1, "Top"), pick_in(sp1, "Selection"))
    connect(g, xyz(g, 0.0, 0.0, soil_off, loc=(-180, -300)), pick_in(sp1, "Offset"))

    ext2 = gnode(g, "GeometryNodeExtrudeMesh", (80, 160), mode="EDGES")
    pick_in(ext2, "Offset").default_value = (0.0, 0.0, 0.0)
    pick_in(ext2, "Offset Scale").default_value = 0.0
    connect(g, pick_out(sp1, stype="GEOMETRY"), pick_in(ext2, "Mesh"))
    connect(g, pick_out(ext1, "Top"), pick_in(ext2, "Selection"))
    floor_off = math_node(g, "SUBTRACT", BOTTOM_Z, pz, loc=(80, -300))
    sp2 = gnode(g, "GeometryNodeSetPosition", (320, 160))
    connect(g, pick_out(ext2, "Mesh"), pick_in(sp2, "Geometry"))
    connect(g, pick_out(ext2, "Top"), pick_in(sp2, "Selection"))
    connect(g, xyz(g, 0.0, 0.0, floor_off, loc=(300, -300)), pick_in(sp2, "Offset"))

    bottom = gnode(g, "GeometryNodeMeshGrid", (320, -620))
    bottom.inputs["Size X"].default_value = 2.0 * HALF
    bottom.inputs["Size Y"].default_value = 2.0 * HALF
    bottom.inputs["Vertices X"].default_value = 2
    bottom.inputs["Vertices Y"].default_value = 2
    bottom_sp = gnode(g, "GeometryNodeSetPosition", (560, -620))
    connect(g, bottom.outputs["Mesh"], pick_in(bottom_sp, "Geometry"))
    pick_in(bottom_sp, "Offset").default_value = (0.0, 0.0, BOTTOM_Z)

    join = gnode(g, "GeometryNodeJoinGeometry", (800, 100))
    connect(g, pick_out(sp2, stype="GEOMETRY"), pick_in(join, "Geometry"))
    connect(g, pick_out(bottom_sp, stype="GEOMETRY"), pick_in(join, "Geometry"))

    # --- per-face classification (stored so the audit script can measure the path)
    geo = pick_out(join, stype="GEOMETRY")
    geo = store_attr(g, geo, "fc", gnode(g, "GeometryNodeInputPosition", (800, -260)).outputs[0],
                     "FLOAT_VECTOR", "FACE", loc=(1040, 140))
    geo = store_attr(g, geo, "fn", gnode(g, "GeometryNodeInputNormal", (800, -440)).outputs[0],
                     "FLOAT_VECTOR", "FACE", loc=(1040, -60))

    # Face-domain field (also works in corner context, where face attributes broadcast).
    fc = named_attr(g, "fc", "FLOAT_VECTOR", loc=(1300, -260))
    fn = named_attr(g, "fn", "FLOAT_VECTOR", loc=(1300, -440))
    fc_x, fc_y, fc_z = sep_xyz(g, fc, (1520, -260))
    _, _, fn_z = sep_xyz(g, fn, (1520, -440))
    sz = named_attr(g, "surf_z", "FLOAT", loc=(1300, -640))
    depth = math_node(g, "SUBTRACT", sz, fc_z, loc=(1740, -640))
    path_node = group_node(g, path_field, (1300, -860), Position=fc, Path=gi.outputs["Path"])
    d_edge = path_node.outputs["Edge Distance"]

    is_bottom = compare(g, "LESS_THAN", fc_z, BOTTOM_Z + 0.02, loc=(1740, -260))
    depth_pos = compare(g, "GREATER_THAN", depth, 0.03, loc=(1740, -800))
    is_skirt = bool_op(g, "AND", depth_pos, bool_op(g, "NOT", is_bottom, loc=(1960, -400)), loc=(2180, -740))
    is_soil = compare(g, "LESS_THAN", depth, SOIL_BAND, loc=(1960, -880))
    is_dirt = compare(g, "LESS_THAN", d_edge, 0.0, loc=(1740, -1040))
    is_rock = compare(g, "LESS_THAN", fn_z, COS30, loc=(1960, -1080))

    top_type = switch(g, "INT", is_dirt, switch(g, "INT", is_rock, 0, 2, loc=(2340, -1120)), 1, loc=(2560, -1060))
    skirt_type = switch(g, "INT", is_soil, 4, 3, loc=(2340, -920))
    nonbottom_type = switch(g, "INT", is_skirt, top_type, skirt_type, loc=(2780, -980))
    st = switch(g, "INT", is_bottom, nonbottom_type, 5, loc=(3000, -1000))
    geo = store_attr(g, geo, "surf_type", st, "INT", "FACE", loc=(1300, 300))

    # --- colours (linear vertex colour "Col", one flat colour per face)
    st_c = named_attr(g, "surf_type", "INT", loc=(3320, 300))
    fc_c = named_attr(g, "fc", "FLOAT_VECTOR", loc=(3320, 100))
    fn_c = named_attr(g, "fn", "FLOAT_VECTOR", loc=(3320, -80))
    _, _, fz_c = sep_xyz(g, fc_c, (3540, 80))
    _, _, fnz_c = sep_xyz(g, fn_c, (3540, -80))
    path_c = group_node(g, path_field, (3320, -300), Position=fc_c, Path=gi.outputs["Path"])
    de_c = path_c.outputs["Edge Distance"]

    # grass
    n_patch = noise_tex(g, fc_c, 0.23, 1.5, 0.5, loc=(3320, -560))
    n_fine = noise_tex(g, fc_c, 0.78, 2.0, 0.55, loc=(3320, -760))
    w_grass = white_noise(g, vmath(g, "SCALE", fc_c, scale=2.1, loc=(3320, -980)), loc=(3560, -960))
    gfac = math_node(g, "ADD",
                     math_node(g, "ADD", math_node(g, "MULTIPLY", n_patch, 0.48, loc=(3800, -560)),
                               math_node(g, "MULTIPLY", n_fine, 0.34, loc=(3800, -720)), loc=(4040, -620)),
                     math_node(g, "MULTIPLY", w_grass, 0.18, loc=(3800, -900)), loc=(4280, -700))
    grass_col = color_ramp(g, gfac, GRASS_STOPS, loc=(4520, -700))

    # worn shoulder band just outside the dirt
    sh_fac = map_range(g, de_c, 0.0, 1.05, 1.0, 0.0, interp="SMOOTHSTEP", loc=(3560, -1180))
    w_shoulder = white_noise(g, vmath(g, "SCALE", fc_c, scale=1.35, loc=(3560, -1380)), loc=(3800, -1380))
    sh_mix = math_node(g, "MULTIPLY", sh_fac,
                       math_node(g, "ADD", math_node(g, "MULTIPLY", w_shoulder, 0.36, loc=(4040, -1400)), 0.50, loc=(4260, -1400)),
                       loc=(4480, -1240), clamp=True)
    shoulder_col = mix_color(g, w_shoulder, lin("#94865A"), SHOULDER_LIN, loc=(4040, -1600))
    grass_worn = mix_color(g, sh_mix, grass_col, shoulder_col, loc=(4760, -960))

    # dirt path
    d_noise = noise_tex(g, fc_c, 0.85, 2.0, 0.55, distortion=0.3, loc=(3320, -1820))
    w_dirt = white_noise(g, vmath(g, "SCALE", fc_c, scale=2.6, loc=(3320, -2040)), loc=(3560, -2040))
    dfac = math_node(g, "ADD", math_node(g, "MULTIPLY", d_noise, 0.52, loc=(3820, -1800)),
                     math_node(g, "MULTIPLY", w_dirt, 0.48, loc=(3820, -1960)), loc=(4060, -1860))
    dirt_col = color_ramp(g, dfac, DIRT_STOPS, loc=(4300, -1860))
    edge_dark = map_range(g, de_c, -1.55, 0.0, 0.0, 1.0, loc=(4300, -2100))
    dark_mul = math_node(g, "SUBTRACT", 1.0, math_node(g, "MULTIPLY", edge_dark, 0.13, loc=(4540, -2100)), loc=(4760, -2100))
    dirt_col = mix_color(g, 1.0, dirt_col, xyz(g, dark_mul, dark_mul, dark_mul, loc=(4980, -2100)), blend="MULTIPLY", loc=(5220, -1900))
    center_light = map_range(g, de_c, -0.85, -0.25, 1.06, 1.0, loc=(4760, -2320))
    dirt_col = mix_color(g, 1.0, dirt_col, xyz(g, center_light, center_light, center_light, loc=(5000, -2320)), blend="MULTIPLY", loc=(5240, -2140))

    # exposed rock on faces steeper than 30 degrees
    r_noise = noise_tex(g, fc_c, 0.62, 2.0, 0.55, loc=(3320, -2620))
    w_rock = white_noise(g, vmath(g, "SCALE", fc_c, scale=2.2, loc=(3320, -2840)), loc=(3560, -2840))
    rfac = math_node(g, "ADD", math_node(g, "MULTIPLY", r_noise, 0.52, loc=(3820, -2600)),
                     math_node(g, "MULTIPLY", w_rock, 0.48, loc=(3820, -2760)), loc=(4060, -2660))
    rock_col = color_ramp(g, rfac, ROCK_TERRAIN_STOPS, loc=(4300, -2660))
    moss_n = noise_tex(g, fc_c, 0.85, 2.0, 0.5, loc=(3820, -3040))
    moss_fac = math_node(g, "MULTIPLY",
                         map_range(g, fnz_c, 0.45, 0.80, 0.0, 1.0, interp="SMOOTHSTEP", loc=(4080, -3000)),
                         map_range(g, moss_n, 0.42, 0.64, 0.0, 0.60, loc=(4080, -3200)), loc=(4560, -3080))
    rock_col = mix_color(g, moss_fac, rock_col, MOSS_TERRAIN_LIN, loc=(4840, -2760))

    # soil and bedrock cut bands on the slab sides
    s_vec = vmath(g, "MULTIPLY", fc_c, (1.0, 1.0, 2.4), loc=(3320, -3540))
    s_noise = noise_tex(g, s_vec, 0.62, 2.0, 0.5, distortion=0.35, loc=(3560, -3540))
    w_soil = white_noise(g, vmath(g, "SCALE", fc_c, scale=1.4, loc=(3560, -3800)), loc=(3800, -3800))
    sfac = math_node(g, "ADD", math_node(g, "MULTIPLY", s_noise, 0.54, loc=(4040, -3520)),
                     math_node(g, "MULTIPLY", w_soil, 0.46, loc=(4040, -3680)), loc=(4280, -3580))
    soil_col = color_ramp(g, sfac, SOIL_STOPS, loc=(4520, -3580))
    b_vec = vmath(g, "MULTIPLY", fc_c, (1.0, 1.0, 3.1), loc=(3320, -4040))
    b_noise = noise_tex(g, b_vec, 0.55, 2.0, 0.55, distortion=0.2, loc=(3560, -4040))
    w_bed = white_noise(g, vmath(g, "SCALE", fc_c, scale=1.25, loc=(3560, -4280)), loc=(3800, -4280))
    bfac = math_node(g, "ADD", math_node(g, "MULTIPLY", b_noise, 0.55, loc=(4040, -4020)),
                     math_node(g, "MULTIPLY", w_bed, 0.45, loc=(4040, -4180)), loc=(4280, -4080))
    bedrock_col = color_ramp(g, bfac, BEDROCK_STOPS, loc=(4520, -4080))

    # surf_type: 0 grass, 1 dirt, 2 rock, 3 soil, 4 bedrock, 5 bottom.
    s_dirt = compare(g, "EQUAL", st_c, 1, data_type="INT", loc=(5340, 20))
    s_rock = compare(g, "EQUAL", st_c, 2, data_type="INT", loc=(5340, -160))
    s_soil = compare(g, "EQUAL", st_c, 3, data_type="INT", loc=(5340, -340))
    s_bottom = compare(g, "EQUAL", st_c, 5, data_type="INT", loc=(5340, -520))
    is_top = compare(g, "LESS_THAN", st_c, 3, data_type="INT", loc=(5340, -700))

    top_col = switch(g, "RGBA", s_dirt, switch(g, "RGBA", s_rock, grass_worn, rock_col, loc=(5580, -40)),
                     dirt_col, loc=(5820, 180))
    side_col = switch(g, "RGBA", s_soil, bedrock_col, soil_col, loc=(5580, -280))
    nonbottom_col = switch(g, "RGBA", is_top, side_col, top_col, loc=(6060, 0))
    final_col = switch(g, "RGBA", s_bottom, nonbottom_col, lin("#3A322C"), loc=(6300, -160))

    geo = store_attr(g, geo, "Col", final_col, "FLOAT_COLOR", "CORNER", loc=(6780, 300))
    setmat = gnode(g, "GeometryNodeSetMaterial", (7020, 300))
    connect(g, geo, pick_in(setmat, "Geometry"))
    pick_in(setmat, "Material").default_value = lowpoly
    flat = gnode(g, "GeometryNodeSetShadeSmooth", (7260, 300))
    connect(g, pick_out(setmat, stype="GEOMETRY"), pick_in(flat, "Geometry"))
    pick_in(flat, "Shade Smooth").default_value = False
    connect(g, pick_out(flat, stype="GEOMETRY"), pick_in(go, "Slab"))
    return g


# ----------------------------------------------------------------------------- node group: realize + tint
def build_realize_tint_group(lowpoly):
    g = new_group("NF Realize Tint",
                  inputs=[{"name": "Instances", "socket_type": "NodeSocketGeometry"}],
                  outputs=[{"name": "Geometry", "socket_type": "NodeSocketGeometry"}])
    gi = gnode(g, "NodeGroupInput", (-700, 0))
    go = gnode(g, "NodeGroupOutput", (900, 0))
    real = gnode(g, "GeometryNodeRealizeInstances", (-440, 100))
    connect(g, gi.outputs["Instances"], pick_in(real, "Geometry"))
    col = named_attr(g, "Col", "FLOAT_COLOR", loc=(-200, -140))
    tint = named_attr(g, "nf_tint", "FLOAT_COLOR", loc=(-200, -300))
    mask = named_attr(g, "tintmask", "FLOAT", loc=(-200, -460))
    eff = mix_color(g, mask, grey(1.0), tint, loc=(80, -300))
    out = mix_color(g, 1.0, col, eff, blend="MULTIPLY", loc=(360, -160))
    geo = store_attr(g, pick_out(real, stype="GEOMETRY"), "Col", out, "FLOAT_COLOR", "CORNER", loc=(620, 100))
    setmat = gnode(g, "GeometryNodeSetMaterial", (620, -100))
    connect(g, geo, pick_in(setmat, "Geometry"))
    pick_in(setmat, "Material").default_value = lowpoly
    flat = gnode(g, "GeometryNodeSetShadeSmooth", (620, -300))
    connect(g, pick_out(setmat, stype="GEOMETRY"), pick_in(flat, "Geometry"))
    pick_in(flat, "Shade Smooth").default_value = False
    connect(g, pick_out(flat, stype="GEOMETRY"), pick_in(go, "Geometry"))
    return g


def euler_to_rot(g, vec, loc=(0, 0)):
    n = gnode(g, "FunctionNodeEulerToRotation", loc)
    connect(g, vec, n.inputs[0])
    return n.outputs[0]


def collection_info(g, coll, loc=(0, 0)):
    n = gnode(g, "GeometryNodeCollectionInfo", loc, transform_space="ORIGINAL")
    pick_in(n, "Collection").default_value = coll
    pick_in(n, "Separate Children").default_value = True
    pick_in(n, "Reset Children").default_value = True
    return n.outputs[0]


def instance_points(g, points, instances, index, scale, rot, loc=(0, 0)):
    n = gnode(g, "GeometryNodeInstanceOnPoints", loc)
    connect(g, points, pick_in(n, "Points"))
    connect(g, instances, pick_in(n, "Instance"))
    pick_in(n, "Pick Instance").default_value = True
    connect(g, index, pick_in(n, "Instance Index"))
    connect(g, rot, pick_in(n, "Rotation"))
    connect(g, scale, pick_in(n, "Scale"))
    return pick_out(n, stype="GEOMETRY")


# ----------------------------------------------------------------------------- node group: trees
def build_tree_scatter_group(path_field, realize_tint, tree_coll, path_obj):
    g = new_group("NF Tree Scatter",
                  inputs=[{"name": "Surface", "socket_type": "NodeSocketGeometry"},
                          {"name": "Density", "socket_type": "NodeSocketFloat"},
                          {"name": "Seed", "socket_type": "NodeSocketInt"}],
                  outputs=[{"name": "Trees", "socket_type": "NodeSocketGeometry"}])
    gi = gnode(g, "NodeGroupInput", (-1700, 200))
    go = gnode(g, "NodeGroupOutput", (3300, 100))
    path_oi = gnode(g, "GeometryNodeObjectInfo", (-1700, -160))
    pick_in(path_oi, "Object").default_value = path_obj
    path_geo = pick_out(path_oi, "Geometry")

    # --- Poisson disk distribution on faces that are gentle and inside the tile inset
    pos_f = gnode(g, "GeometryNodeInputPosition", (-1400, -320)).outputs[0]
    nrm_f = gnode(g, "GeometryNodeInputNormal", (-1400, -500)).outputs[0]
    px, py, _ = sep_xyz(g, pos_f, (-1160, -320))
    _, _, nz_f = sep_xyz(g, nrm_f, (-1160, -500))
    gentle = compare(g, "GREATER_THAN", nz_f, COS30, loc=(-900, -500))
    in_x = compare(g, "LESS_THAN", math_node(g, "ABSOLUTE", px, loc=(-900, -260)), HALF - TREE_INSET - 0.08, loc=(-680, -260))
    in_y = compare(g, "LESS_THAN", math_node(g, "ABSOLUTE", py, loc=(-900, -100)), HALF - TREE_INSET - 0.08, loc=(-680, -100))
    face_ok = bool_op(g, "AND", gentle, bool_op(g, "AND", in_x, in_y, loc=(-440, -180)), loc=(-200, -300))

    dist = gnode(g, "GeometryNodeDistributePointsOnFaces", (-1400, 180), distribute_method="POISSON")
    connect(g, gi.outputs["Surface"], pick_in(dist, "Mesh"))
    connect(g, face_ok, pick_in(dist, "Selection"))
    pick_in(dist, "Distance Min").default_value = POISSON_DMIN
    pick_in(dist, "Density Max").default_value = POISSON_MAX
    factor = math_node(g, "MULTIPLY", gi.outputs["Density"], DENSITY_SCALE, clamp=True, loc=(-1400, -40), label="Density factor")
    connect(g, factor, pick_in(dist, "Density Factor"))
    connect(g, gi.outputs["Seed"], pick_in(dist, "Seed"))

    # --- remove points inside the path clearance band and the exact tile inset
    p_pos = gnode(g, "GeometryNodeInputPosition", (-980, -820)).outputs[0]
    pf = group_node(g, path_field, (-720, -820), Position=p_pos, Path=path_geo)
    d_edge = pick_out(pf, "Edge Distance")
    too_close = compare(g, "LESS_THAN", d_edge, PATH_CLEARANCE, loc=(-440, -820))
    qx, qy, _ = sep_xyz(g, p_pos, (-980, -1040))
    limit = HALF - TREE_INSET
    out_x = compare(g, "GREATER_THAN", math_node(g, "ABSOLUTE", qx, loc=(-720, -1020)), limit, loc=(-480, -1020))
    out_y = compare(g, "GREATER_THAN", math_node(g, "ABSOLUTE", qy, loc=(-720, -1180)), limit, loc=(-480, -1180))
    # Keep the rocky knoll and its apron as an open clearing so the outcrop reads clearly.
    kdx = math_node(g, "SUBTRACT", qx, KNOLL_CENTER[0], loc=(-720, -1400))
    kdy = math_node(g, "SUBTRACT", qy, KNOLL_CENTER[1], loc=(-720, -1540))
    ks = math_node(g, "ADD", math_node(g, "MULTIPLY", kdx, kdx, loc=(-480, -1400)),
                   math_node(g, "MULTIPLY", kdy, kdy, loc=(-480, -1540)), loc=(-240, -1460))
    in_clearing = compare(g, "LESS_THAN", ks, KNOLL_CLEAR * KNOLL_CLEAR, loc=(0, -1460))
    drop = bool_op(g, "OR", bool_op(g, "OR", too_close, bool_op(g, "OR", out_x, out_y, loc=(-240, -1100)), loc=(0, -900)),
                   in_clearing, loc=(200, -1100))
    dele = gnode(g, "GeometryNodeDeleteGeometry", (-1400, 620), domain="POINT", mode="ALL")
    connect(g, pick_out(dist, "Points"), pick_in(dele, "Geometry"))
    connect(g, drop, pick_in(dele, "Selection"))
    pts = pick_out(dele, stype="GEOMETRY")

    # --- per-tree attributes
    idx_node = gnode(g, "GeometryNodeInputIndex", (200, 700))
    idx = idx_node.outputs[0]
    seed = gi.outputs["Seed"]
    pts = store_attr(g, pts, "nf_tid", idx, "INT", "POINT", loc=(440, 720))
    ppos2 = gnode(g, "GeometryNodeInputPosition", (200, 520)).outputs[0]
    pts = store_attr(g, pts, "nf_origin", ppos2, "FLOAT_VECTOR", "POINT", loc=(660, 720))

    r1 = rand_float(g, 0.0, 1.0, int_add(g, seed, 101, loc=(440, 500)), idx, loc=(660, 500))
    c_pine = compare(g, "LESS_THAN", r1, 0.46, loc=(900, 540))
    c_dec = compare(g, "LESS_THAN", r1, 0.80, loc=(900, 400))
    idx_a = switch(g, "INT", c_pine, 1, 0, loc=(1140, 520))
    variant = switch(g, "INT", c_dec, 2, idx_a, loc=(1360, 480))
    pts = store_attr(g, pts, "nf_variant", variant, "INT", "POINT", loc=(900, 740))

    r2 = rand_float(g, 0.70, 1.30, int_add(g, seed, 202, loc=(440, 300)), idx, loc=(660, 300))
    pts = store_attr(g, pts, "nf_scale", r2, "FLOAT", "POINT", loc=(1140, 740))

    r3 = rand_float(g, 0.0, 2.0 * math.pi, int_add(g, seed, 303, loc=(440, 100)), idx, loc=(660, 100))
    pts = store_attr(g, pts, "nf_rot", r3, "FLOAT", "POINT", loc=(1360, 740))

    # foliage tint chosen by variant, then multiplied onto the prototype colours after realizing
    r4 = rand_float(g, 0.0, 1.0, int_add(g, seed, 404, loc=(440, -100)), idx, loc=(660, -100))
    tint_pine = mix_color(g, r4, TINT_PINE_A, TINT_PINE_B, loc=(900, -40))
    tint_dec = color_ramp(g, r4, TINT_DECID_STOPS, loc=(900, -220))
    tint_dead = mix_color(g, r4, TINT_DEAD_A, TINT_DEAD_B, loc=(900, -440))
    is_pine = compare(g, "EQUAL", variant, 0, data_type="INT", loc=(900, -620))
    is_dead = compare(g, "EQUAL", variant, 2, data_type="INT", loc=(900, -760))
    tint_pd = switch(g, "RGBA", is_pine, tint_dec, tint_pine, loc=(1360, -160))
    tint = switch(g, "RGBA", is_dead, tint_pd, tint_dead, loc=(1600, -220))
    pts = store_attr(g, pts, "nf_tint", tint, "FLOAT_COLOR", "POINT", loc=(1600, 740))

    sink = gnode(g, "GeometryNodeSetPosition", (1860, 500))
    connect(g, pts, pick_in(sink, "Geometry"))
    pick_in(sink, "Offset").default_value = (0.0, 0.0, -BOTTOM_TREE_SINK)

    protos = collection_info(g, tree_coll, loc=(1860, 200))
    rot = euler_to_rot(g, xyz(g, 0.0, 0.0, r3, loc=(1860, -20)), loc=(2100, -20))
    inst = instance_points(g, pick_out(sink, stype="GEOMETRY"), protos, variant,
                           xyz(g, r2, r2, r2, loc=(1860, -220)), rot, loc=(2340, 300))
    realized = group_node(g, realize_tint, (2600, 300), Instances=inst)
    out = store_attr(g, pick_out(realized, stype="GEOMETRY"), "nf_kind", 1, "INT", "FACE", loc=(2880, 300))
    connect(g, out, pick_in(go, "Trees"))
    return g


# ----------------------------------------------------------------------------- node group: ground cover
def build_ground_cover_group(path_field, realize_tint, rock_coll, bush_coll, tuft_coll, path_obj):
    g = new_group("NF Ground Cover",
                  inputs=[{"name": "Surface", "socket_type": "NodeSocketGeometry"},
                          {"name": "Seed", "socket_type": "NodeSocketInt"}],
                  outputs=[{"name": "Cover", "socket_type": "NodeSocketGeometry"}])
    gi = gnode(g, "NodeGroupInput", (-2100, 0))
    go = gnode(g, "NodeGroupOutput", (4200, 0))
    path_oi = gnode(g, "GeometryNodeObjectInfo", (-2100, -320))
    pick_in(path_oi, "Object").default_value = path_obj
    path_geo = pick_out(path_oi, "Geometry")
    seed = gi.outputs["Seed"]
    surface = gi.outputs["Surface"]

    def scatter(name, seed_off, density, face_selection_fn, loc, method="RANDOM"):
        x, y = loc
        pos_f = gnode(g, "GeometryNodeInputPosition", (x - 620, y + 160)).outputs[0]
        nrm_f = gnode(g, "GeometryNodeInputNormal", (x - 620, y - 20)).outputs[0]
        sel = face_selection_fn(pos_f, nrm_f, x, y)
        d = gnode(g, "GeometryNodeDistributePointsOnFaces", (x - 300, y + 80), label=name, distribute_method=method)
        connect(g, surface, pick_in(d, "Mesh"))
        connect(g, sel, pick_in(d, "Selection"))
        pick_in(d, "Density").default_value = density
        connect(g, int_add(g, seed, seed_off, loc=(x - 620, y - 220)), pick_in(d, "Seed"))
        return pick_out(d, "Points")

    def keep_points(points, keep_fn, loc):
        """keep_fn(pos, qx, qy, d_edge, x, y) -> bool (True = keep)."""
        x, y = loc
        pos = gnode(g, "GeometryNodeInputPosition", (x, y + 120)).outputs[0]
        qx, qy, _ = sep_xyz(g, pos, (x + 220, y + 120))
        pf = group_node(g, path_field, (x, y - 120), Position=pos, Path=path_geo)
        de = pick_out(pf, "Edge Distance")
        keep = keep_fn(pos, qx, qy, de, x, y)
        dele = gnode(g, "GeometryNodeDeleteGeometry", (x + 720, y + 80), domain="POINT", mode="ALL")
        connect(g, points, pick_in(dele, "Geometry"))
        connect(g, bool_op(g, "NOT", keep, loc=(x + 500, y - 60)), pick_in(dele, "Selection"))
        return pick_out(dele, stype="GEOMETRY")

    def tile_limit(v, lim):
        return compare(g, "LESS_THAN", math_node(g, "ABSOLUTE", v, loc=(0, 0)), lim, loc=(0, 0))

    def pick_variant(seed_off, threshold, idx_x, idx_y):
        r = rand_float(g, 0.0, 1.0, int_add(g, seed, seed_off, loc=(idx_x - 240, idx_y)), None, loc=(idx_x, idx_y))
        return r, compare(g, "LESS_THAN", r, threshold, loc=(idx_x, idx_y - 140))

    def tail(points, proto_coll, index_sock, scale_vec, rot_vec, tint_col, sink_z,
             idx_x, idx_y, detail_val):
        """Store tint on points, instance prototypes, realize, tint and tag the layer."""
        x, y = idx_x, idx_y
        pts = store_attr(g, points, "nf_tint", tint_col, "FLOAT_COLOR", "POINT", loc=(x, y))
        sink = gnode(g, "GeometryNodeSetPosition", (x + 240, y + 20))
        connect(g, pts, pick_in(sink, "Geometry"))
        pick_in(sink, "Offset").default_value = (0.0, 0.0, -sink_z)
        protos = collection_info(g, proto_coll, loc=(x + 240, y - 180))
        rot_n = euler_to_rot(g, rot_vec, loc=(x + 240, y - 360))
        inst = instance_points(g, pick_out(sink, stype="GEOMETRY"), protos, index_sock, scale_vec, rot_n, loc=(x + 500, y))
        real = group_node(g, realize_tint, (x + 760, y), Instances=inst)
        out = store_attr(g, pick_out(real, stype="GEOMETRY"), "nf_kind", 2, "INT", "FACE", loc=(x + 1020, y))
        return store_attr(g, out, "nf_detail", detail_val, "INT", "FACE", loc=(x + 1020, y - 160))

    def sel_gentle_fn(inset):
        def fn(pos, nrm, x, y):
            px, py, _ = sep_xyz(g, pos, (x - 400, y + 180))
            _, _, nz = sep_xyz(g, nrm, (x - 400, y - 20))
            ok = bool_op(g, "AND", tile_limit(px, HALF - inset), tile_limit(py, HALF - inset), loc=(x - 160, y + 120))
            return bool_op(g, "AND", compare(g, "GREATER_THAN", nz, COS30, loc=(x - 160, y - 80)), ok, loc=(x + 80, y + 20))
        return fn

    # ---------- layer A: boulders perched on the steep rocky knoll (slope > 30 deg)
    def sel_steep(pos, nrm, x, y):
        px, py, _ = sep_xyz(g, pos, (x - 400, y + 180))
        _, _, nz = sep_xyz(g, nrm, (x - 400, y - 20))
        ok = bool_op(g, "AND", tile_limit(px, HALF - 0.9), tile_limit(py, HALF - 0.9), loc=(x - 160, y + 120))
        return bool_op(g, "AND", compare(g, "LESS_THAN", nz, COS30, loc=(x - 160, y - 80)), ok, loc=(x + 80, y + 20))

    a_pts = scatter("Steep boulders", 501, 0.95, sel_steep, (-1500, 1500))
    def steep_keep(pos, qx, qy, de, x, y):
        return bool_op(g, "AND", tile_limit(qx, HALF - 0.85), tile_limit(qy, HALF - 0.85), loc=(x + 260, y))
    a_pts = keep_points(a_pts, steep_keep, (-620, 1500))
    ax, ay = 500, 1500
    rA, cA = pick_variant(510, 0.56, ax, ay - 60)
    tintA = mix_color(g, rand_float(g, 0.0, 1.0, int_add(g, seed, 511, loc=(ax - 240, ay - 280)), None, loc=(ax, ay - 280)),
                      TINT_ROCK_A, TINT_ROCK_B, loc=(ax + 220, ay - 200))
    layerA = tail(a_pts, rock_coll, switch(g, "INT", cA, 1, 0, loc=(ax + 220, ay - 40)),
                  xyz(g, math_node(g, "ADD", 0.55, math_node(g, "MULTIPLY", rA, 0.62, loc=(ax, ay - 420)), loc=(ax + 220, ay - 420)),
                      math_node(g, "ADD", 0.55, math_node(g, "MULTIPLY", rA, 0.62, loc=(ax, ay - 560)), loc=(ax + 220, ay - 560)),
                      math_node(g, "ADD", 0.44, math_node(g, "MULTIPLY", rA, 0.52, loc=(ax, ay - 700)), loc=(ax + 220, ay - 700)), loc=(ax + 440, ay - 520)),
                  xyz(g, rand_float(g, -0.22, 0.22, int_add(g, seed, 512, loc=(ax - 240, ay - 880)), None, loc=(ax, ay - 880)),
                      rand_float(g, -0.20, 0.20, int_add(g, seed, 513, loc=(ax + 20, ay - 1020)), None, loc=(ax + 250, ay - 1020)),
                      rand_float(g, 0.0, 6.2832, int_add(g, seed, 514, loc=(ax + 20, ay - 1160)), None, loc=(ax + 250, ay - 1160)), loc=(ax + 480, ay - 1020)),
                  tintA, 0.05, 1900, ay, 0)

    # ---------- layer B: scattered meadow rocks (gentle ground, clear of the path)
    b_pts = scatter("Meadow rocks", 502, 0.038, sel_gentle_fn(1.05), (-1500, 700))
    def rock_keep(pos, qx, qy, de, x, y):
        return bool_op(g, "AND", tile_limit(qx, HALF - 1.0), tile_limit(qy, HALF - 1.0),
                       compare(g, "GREATER_THAN", de, 0.45, loc=(x + 200, y - 80)), loc=(x + 440, y - 20))
    b_pts = keep_points(b_pts, rock_keep, (-620, 700))
    bx, by = 500, 700
    rB = rand_float(g, 0.0, 1.0, int_add(g, seed, 520, loc=(bx - 240, by - 60)), None, loc=(bx, by - 60))
    cB = compare(g, "LESS_THAN", rB, 0.5, loc=(bx, by - 180))
    sB = math_node(g, "ADD", 0.30, math_node(g, "MULTIPLY", rand_float(g, 0.0, 1.0, int_add(g, seed, 525, loc=(bx - 240, by - 300)), None, loc=(bx, by - 300)), 0.40, loc=(bx + 220, by - 300)), loc=(bx + 440, by - 300))
    tintB = mix_color(g, rand_float(g, 0.0, 1.0, int_add(g, seed, 521, loc=(bx - 240, by - 420)), None, loc=(bx, by - 420)),
                      TINT_ROCK_A, TINT_ROCK_B, loc=(bx + 480, by - 400))
    layerB = tail(b_pts, rock_coll, switch(g, "INT", cB, 1, 0, loc=(bx + 220, by - 100)),
                  xyz(g, sB, sB, sB, loc=(bx + 660, by - 300)),
                  xyz(g, rand_float(g, -0.15, 0.15, int_add(g, seed, 522, loc=(bx - 240, by - 560)), None, loc=(bx, by - 560)),
                      rand_float(g, -0.15, 0.15, int_add(g, seed, 523, loc=(bx + 20, by - 700)), None, loc=(bx + 250, by - 700)),
                      rand_float(g, 0.0, 6.2832, int_add(g, seed, 524, loc=(bx + 20, by - 840)), None, loc=(bx + 250, by - 840)), loc=(bx + 480, by - 700)),
                  tintB, 0.04, 1900, by, 1)

    # ---------- layer C: flat stepping stones set into the dirt path
    def sel_all(pos, nrm, x, y):
        px, py, _ = sep_xyz(g, pos, (x - 400, y + 180))
        return bool_op(g, "AND", tile_limit(px, HALF - 1.2), tile_limit(py, HALF - 1.2), loc=(x - 100, y + 100))

    c_pts = scatter("Path stones", 503, 0.20, sel_all, (-1500, -100))
    def path_keep(pos, qx, qy, de, x, y):
        inside = compare(g, "GREATER_THAN", de, -1.12, loc=(x + 200, y - 60))
        off_edge = compare(g, "LESS_THAN", de, -0.32, loc=(x + 200, y - 200))
        return bool_op(g, "AND", inside, off_edge, loc=(x + 440, y - 120))
    c_pts = keep_points(c_pts, path_keep, (-620, -100))
    cx, cy = 500, -100
    rC = rand_float(g, 0.0, 1.0, int_add(g, seed, 530, loc=(cx - 240, cy - 60)), None, loc=(cx, cy - 60))
    sC = math_node(g, "ADD", 0.13, math_node(g, "MULTIPLY", rC, 0.14, loc=(cx, cy - 180)), loc=(cx + 220, cy - 180))
    tintC = mix_color(g, rand_float(g, 0.0, 1.0, int_add(g, seed, 531, loc=(cx - 240, cy - 300)), None, loc=(cx, cy - 300)),
                      TINT_STONE_A, TINT_STONE_B, loc=(cx + 220, cy - 240))
    layerC = tail(c_pts, rock_coll, 0,
                  xyz(g, sC, math_node(g, "MULTIPLY", sC, 0.82, loc=(cx, cy - 420)), math_node(g, "MULTIPLY", sC, 0.42, loc=(cx, cy - 540)), loc=(cx + 220, cy - 420)),
                  xyz(g, 0.0, 0.0, rand_float(g, 0.0, 6.2832, int_add(g, seed, 532, loc=(cx - 240, cy - 660)), None, loc=(cx, cy - 660)), loc=(cx + 220, cy - 660)),
                  tintC, 0.015, 1900, cy, 2)

    # ---------- layer D: shrubs and golden bracken
    d_pts = scatter("Shrubs", 504, 0.085, sel_gentle_fn(1.10), (-1500, -900))
    def shrub_keep(pos, qx, qy, de, x, y):
        return bool_op(g, "AND", tile_limit(qx, HALF - 1.1), tile_limit(qy, HALF - 1.1),
                       compare(g, "GREATER_THAN", de, 0.52, loc=(x + 200, y - 80)), loc=(x + 440, y - 40))
    d_pts = keep_points(d_pts, shrub_keep, (-620, -900))
    dx, dy = 500, -900
    rD = rand_float(g, 0.0, 1.0, int_add(g, seed, 540, loc=(dx - 240, dy - 60)), None, loc=(dx, dy - 60))
    cD = compare(g, "LESS_THAN", rD, 0.52, loc=(dx, dy - 180))
    tintShrub = mix_color(g, rand_float(g, 0.0, 1.0, int_add(g, seed, 541, loc=(dx - 240, dy - 300)), None, loc=(dx, dy - 300)),
                          TINT_SHRUB_A, TINT_SHRUB_B, loc=(dx + 220, dy - 240))
    tintBrack = color_ramp(g, rand_float(g, 0.0, 1.0, int_add(g, seed, 542, loc=(dx + 20, dy - 420)), None, loc=(dx + 250, dy - 420)),
                           TINT_BRACKEN_STOPS, loc=(dx + 500, dy - 340))
    tintD = switch(g, "RGBA", cD, tintBrack, tintShrub, loc=(dx + 760, dy - 220))
    sD = math_node(g, "ADD", 0.55, math_node(g, "MULTIPLY", rand_float(g, 0.0, 1.0, int_add(g, seed, 543, loc=(dx + 20, dy - 700)), None, loc=(dx + 250, dy - 700)), 0.50, loc=(dx + 480, dy - 700)), loc=(dx + 720, dy - 700))
    layerD = tail(d_pts, bush_coll, switch(g, "INT", cD, 1, 0, loc=(dx + 760, dy - 100)),
                  xyz(g, sD, sD, sD, loc=(dx + 960, dy - 560)),
                  xyz(g, 0.0, 0.0, rand_float(g, 0.0, 6.2832, int_add(g, seed, 544, loc=(dx + 480, dy - 860)), None, loc=(dx + 720, dy - 860)), loc=(dx + 960, dy - 820)),
                  tintD, 0.035, 2320, dy, 3)

    # ---------- layer E: grass tufts (the most numerous detail layer)
    e_pts = scatter("Grass tufts", 505, 2.3, sel_gentle_fn(0.25), (-1500, -1900))
    def tuft_keep(pos, qx, qy, de, x, y):
        return bool_op(g, "AND", tile_limit(qx, HALF - 0.25), tile_limit(qy, HALF - 0.25),
                       compare(g, "GREATER_THAN", de, 0.06, loc=(x + 200, y - 80)), loc=(x + 440, y - 40))
    e_pts = keep_points(e_pts, tuft_keep, (-620, -1900))
    ex, ey = 500, -1900
    rE = rand_float(g, 0.0, 1.0, int_add(g, seed, 550, loc=(ex - 240, ey - 60)), None, loc=(ex, ey - 60))
    sE = math_node(g, "ADD", 0.70, math_node(g, "MULTIPLY", rand_float(g, 0.0, 1.0, int_add(g, seed, 551, loc=(ex + 20, ey - 220)), None, loc=(ex + 250, ey - 220)), 0.70, loc=(ex + 480, ey - 220)), loc=(ex + 720, ey - 220))
    tintE = mix_color(g, rE, TINT_TUFT_A, TINT_TUFT_B, loc=(ex + 220, ey - 420))
    layerE = tail(e_pts, tuft_coll, 0,
                  xyz(g, sE, sE, sE, loc=(ex + 480, ey - 420)),
                  xyz(g, 0.0, 0.0, rand_float(g, 0.0, 6.2832, int_add(g, seed, 552, loc=(ex + 20, ey - 700)), None, loc=(ex + 250, ey - 700)), loc=(ex + 480, ey - 700)),
                  tintE, 0.02, 2320, ey, 4)

    join = gnode(g, "GeometryNodeJoinGeometry", (3400, 0))
    for layer in (layerA, layerB, layerC, layerD, layerE):
        connect(g, layer, pick_in(join, "Geometry"))
    connect(g, pick_out(join, stype="GEOMETRY"), pick_in(go, "Cover"))
    return g


# ----------------------------------------------------------------------------- main node group
def build_main_group(terrain_g, slab_g, tree_g, cover_g, lowpoly, path_obj):
    g = new_group("NF Forest Generator",
                  inputs=[{"name": "Geometry", "socket_type": "NodeSocketGeometry"},
                          {"name": "Density", "socket_type": "NodeSocketFloat", "default": DEFAULT_DENSITY,
                           "minv": 0.0, "maxv": 2.0,
                           "desc": "Tree scatter density multiplier. 1.0 scatters ~270 trees; 0 leaves the terrain bare."},
                          {"name": "Seed", "socket_type": "NodeSocketInt", "default": DEFAULT_SEED,
                           "minv": 0, "maxv": 9999,
                           "desc": "Random seed for tree placement, variant, scale, rotation, tint and ground cover."}],
                  outputs=[{"name": "Geometry", "socket_type": "NodeSocketGeometry"}])
    gi = gnode(g, "NodeGroupInput", (-1300, 0))
    go = gnode(g, "NodeGroupOutput", (1500, 0))

    terrain = group_node(g, terrain_g, (-900, 200))
    surface = terrain.outputs["Surface"]
    path_oi = gnode(g, "GeometryNodeObjectInfo", (-900, -160))
    pick_in(path_oi, "Object").default_value = path_obj
    path_geo = pick_out(path_oi, "Geometry")

    slab = group_node(g, slab_g, (-480, 340), Surface=surface, Path=path_geo)
    trees = group_node(g, tree_g, (-480, 80), Surface=surface,
                       Density=gi.outputs["Density"], Seed=gi.outputs["Seed"])
    cover = group_node(g, cover_g, (-480, -200), Surface=surface, Seed=gi.outputs["Seed"])

    # Keep a tidy frame around the public inputs so the modifier controls read clearly.
    frame = g.nodes.new("NodeFrame")
    frame.label = "Public inputs: Density + Seed"
    frame.location = (-1500, -520)
    frame.label_size = 26
    gi.parent = frame

    join = gnode(g, "GeometryNodeJoinGeometry", (240, 160))
    connect(g, pick_out(slab, stype="GEOMETRY"), pick_in(join, "Geometry"))
    connect(g, pick_out(trees, stype="GEOMETRY"), pick_in(join, "Geometry"))
    connect(g, pick_out(cover, stype="GEOMETRY"), pick_in(join, "Geometry"))
    setmat = gnode(g, "GeometryNodeSetMaterial", (520, 160))
    connect(g, pick_out(join, stype="GEOMETRY"), pick_in(setmat, "Geometry"))
    pick_in(setmat, "Material").default_value = lowpoly
    flat = gnode(g, "GeometryNodeSetShadeSmooth", (780, 160))
    connect(g, pick_out(setmat, stype="GEOMETRY"), pick_in(flat, "Geometry"))
    pick_in(flat, "Shade Smooth").default_value = False
    connect(g, pick_out(flat, stype="GEOMETRY"), pick_in(go, "Geometry"))
    return g


# ----------------------------------------------------------------------------- studio (render only)
def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_studio(coll):
    # Large matte ground plane under the floating slab for Cycles stills only.
    mesh = bpy.data.meshes.new("Studio_Ground")
    s = 220.0
    mesh.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    ground = bpy.data.objects.new("Studio_Ground", mesh)
    ground.location = (0.0, 0.0, BOTTOM_Z - 0.02)
    coll.objects.link(ground)
    gmat = bpy.data.materials.new("Studio_Ground_Mat")
    gmat.use_nodes = True
    nt = gmat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.95
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.045
    noise.inputs["Detail"].default_value = 3.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = lin("#A8A292")
    ramp.color_ramp.elements[1].position = 0.68
    ramp.color_ramp.elements[1].color = lin("#CCC5B2")
    nt.links.new(noise.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bsdf.inputs["Base Color"])
    mesh.materials.append(gmat)

    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.50, 0.60, 0.72, 1.0)
    bg.inputs["Strength"].default_value = 0.42

    sun_data = bpy.data.lights.new("Light_Sun", "SUN")
    sun_data.energy = 4.6
    sun_data.angle = math.radians(2.2)
    sun_data.color = (1.0, 0.87, 0.70)
    sun = bpy.data.objects.new("Light_Sun", sun_data)
    coll.objects.link(sun)
    sun.location = (-9.0, -10.0, 14.0)
    sun.rotation_euler = Vector((0.56, 0.62, -0.72)).to_track_quat("-Z", "Y").to_euler()

    def add_area(name, loc, target, energy, color, size):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.color = color
        data.shape = "DISK"
        data.size = size
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        obj.location = loc
        look_at(obj, target)
        return obj

    add_area("Light_SkyFill", (11.0, 9.0, 11.0), (0.0, 0.0, 1.2), 1500.0, (0.72, 0.83, 1.0), 9.0)
    add_area("Light_Bounce", (8.0, -12.0, 3.5), (0.0, 0.0, 1.0), 620.0, (1.0, 0.86, 0.70), 10.0)

    def add_cam_orb(name, az_deg, el_deg, dist, target, lens, res_x, res_y, exposure=0.0):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.sensor_width = 36.0
        data.clip_start = 0.1
        data.clip_end = 400.0
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        az, el = math.radians(az_deg), math.radians(el_deg)
        tx, ty, tz = target
        obj.location = (tx + dist * math.cos(el) * math.sin(az),
                        ty - dist * math.cos(el) * math.cos(az),
                        tz + dist * math.sin(el))
        look_at(obj, target)
        obj["res_x"] = res_x
        obj["res_y"] = res_y
        obj["exposure"] = exposure
        return obj

    def add_cam_look(name, loc, target, lens, res_x, res_y, exposure=0.0):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.sensor_width = 36.0
        data.clip_start = 0.05
        data.clip_end = 400.0
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        obj.location = loc
        look_at(obj, target)
        obj["res_x"] = res_x
        obj["res_y"] = res_y
        obj["exposure"] = exposure
        return obj

    add_cam_orb("Cam_Hero", 24.0, 37.0, 53.5, (0.1, 0.35, 1.1), 50.0, 1600, 1000, 0.0)
    add_cam_look("Cam_Path", (-4.7, -12.7, 2.7), (0.6, -1.5, 1.45), 34.0, 1600, 1000, 0.25)
    add_cam_look("Cam_Knoll", (-0.3, 4.1, 4.1), (-5.8, 0.9, 0.8), 38.0, 1600, 1000, 0.10)
    add_cam_orb("Cam_Top", 0.0, 72.0, 42.0, (0.0, 0.0, 0.4), 42.0, 1400, 1000, 0.05)
    bpy.context.scene.camera = bpy.data.objects["Cam_Hero"]


def configure_render():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:
        print("denoiser:", exc)
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError as exc:
        print("view look fallback:", exc)
    scene.view_settings.gamma = 1.0
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.filepath = "//renders/hero.png"


# ----------------------------------------------------------------------------- scene cleanup
def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.lights,
                       bpy.data.cameras, bpy.data.curves, bpy.data.node_groups, bpy.data.worlds,
                       bpy.data.actions):
        for block in list(datablocks):
            datablocks.remove(block)


# ----------------------------------------------------------------------------- main
def main():
    clear_scene()
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    main_coll = bpy.data.collections.new("NodeForest")
    guides_coll = bpy.data.collections.new("Guides")
    protos_root = bpy.data.collections.new("Prototypes")
    tree_coll = bpy.data.collections.new("TreePrototypes")
    rock_coll = bpy.data.collections.new("RockPrototypes")
    bush_coll = bpy.data.collections.new("BushPrototypes")
    tuft_coll = bpy.data.collections.new("TuftPrototypes")
    studio_coll = bpy.data.collections.new("Studio")
    for c in (main_coll, guides_coll, protos_root, studio_coll):
        scene.collection.children.link(c)
    for c in (tree_coll, rock_coll, bush_coll, tuft_coll):
        protos_root.children.link(c)
    protos_root.hide_render = True

    mat = build_materials()

    # ---- prototype meshes (parked far below the studio floor, never exported)
    def make_proto(name, builder, coll, idx, seed):
        mb = MB()
        builder(mb, random.Random(seed))
        obj = mb.to_object(name, mat, coll, (16.0 + idx * 3.2, 16.0, -30.0))
        return obj

    make_proto("Tree_0_Pine", lambda mb, r: build_tree_pine(mb, r), tree_coll, 0, 101)
    make_proto("Tree_1_Deciduous", lambda mb, r: build_tree_deciduous(mb, r), tree_coll, 1, 202)
    make_proto("Tree_2_Dead", lambda mb, r: build_tree_dead(mb, r), tree_coll, 2, 303)
    make_proto("Rock_0_Boulder", lambda mb, r: build_rock_boulder(mb, r), rock_coll, 3, 404)
    make_proto("Rock_1_Crag", lambda mb, r: build_rock_crag(mb, r), rock_coll, 4, 505)
    make_proto("Bush_0_Shrub", lambda mb, r: build_bush_shrub(mb, r), bush_coll, 5, 606)
    make_proto("Bush_1_Bracken", lambda mb, r: build_bush_bracken(mb, r), bush_coll, 6, 707)
    make_proto("Tuft_0_Grass", lambda mb, r: build_tuft(mb, r), tuft_coll, 7, 808)

    # ---- path guide curve
    path_obj, path_pts = build_path_curve(guides_coll)

    # ---- geometry nodes hierarchy
    path_field = build_path_field_group()
    terrain_g = build_terrain_surface_group()
    slab_g = build_terrain_slab_group(path_field, mat)
    realize_tint = build_realize_tint_group(mat)
    tree_g = build_tree_scatter_group(path_field, realize_tint, tree_coll, path_obj)
    cover_g = build_ground_cover_group(path_field, realize_tint, rock_coll, bush_coll, tuft_coll, path_obj)
    main_g = build_main_group(terrain_g, slab_g, tree_g, cover_g, mat, path_obj)

    # Base object: a single placeholder vertex; every polygon comes from the modifier.
    base_mesh = bpy.data.meshes.new("NodeForest_Base")
    base_mesh.from_pydata([(0.0, 0.0, 0.0)], [], [])
    base_mesh.update()
    base_mesh.materials.append(mat)
    forest = bpy.data.objects.new("NodeForest", base_mesh)
    main_coll.objects.link(forest)
    mod = forest.modifiers.new("Forest Generator", "NODES")
    mod.node_group = main_g
    bpy.context.view_layer.objects.active = forest
    forest.select_set(True)

    # ---- studio, render config
    build_studio(studio_coll)
    configure_render()

    # ---- let Geometry Nodes evaluate once, then drape the path guide just above the terrain
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = forest.evaluated_get(dg)
    em = ev.to_mesh()
    try:
        from mathutils.bvhtree import BVHTree
        verts = [v.co.copy() for v in em.vertices]
        polys = []
        kinds = em.attributes["nf_kind"].data
        types = em.attributes["surf_type"].data
        for poly in em.polygons:
            if kinds[poly.index].value == 0 and types[poly.index].value in (0, 1, 2):
                polys.append(tuple(poly.vertices))
        bvh = BVHTree.FromPolygons(verts, polys)
        sp = path_obj.data.splines[0]
        drape_pts = []
        for p in sp.points:
            hit = bvh.ray_cast(Vector((p.co.x, p.co.y, 50.0)), Vector((0.0, 0.0, -1.0)))
            drape_pts.append((hit[0].z + 0.07) if hit[0] is not None else p.co.z)
        for p, z in zip(sp.points, drape_pts):
            p.co.z = z
        print("PATH_GUIDE draped", len(drape_pts), "points, z", round(min(drape_pts), 2), "->", round(max(drape_pts), 2))
    except Exception as exc:
        print("path guide drape skipped:", exc)
    ev.to_mesh_clear()
    bpy.context.view_layer.update()

    out_path = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_path)

    # ---- report
    dg = bpy.context.evaluated_depsgraph_get()
    ev = forest.evaluated_get(dg)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    print("SAVED", out_path)
    print("EVALUATED verts", len(mesh.vertices), "polys", len(mesh.polygons), "tris", len(mesh.loop_triangles))
    print("ATTRIBUTES", [(a.name, a.domain, a.data_type) for a in mesh.attributes if not a.name.startswith(".")])
    ev.to_mesh_clear()
    print("GROUPS", [g.name for g in bpy.data.node_groups])
    print("OBJECTS", [(o.name, o.type) for o in scene.objects])
    for name in ("Tree_0_Pine", "Tree_1_Deciduous", "Tree_2_Dead", "Rock_0_Boulder", "Rock_1_Crag",
                 "Bush_0_Shrub", "Bush_1_Bracken", "Tuft_0_Grass"):
        o = bpy.data.objects[name]
        zs = [v.co.z for v in o.data.vertices]
        o.data.calc_loop_triangles()
        print("  PROTO", name, "tris", len(o.data.loop_triangles), "z", round(min(zs), 2), round(max(zs), 2))


main()
