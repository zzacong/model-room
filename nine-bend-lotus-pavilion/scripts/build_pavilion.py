"""Build Nine-Bend Lotus Pavilion: a procedural low-poly Jiangnan garden diorama.

Run:  Blender -b --factory-startup --python scripts/build_pavilion.py

Everything is generated from code in a 2.50 m x 2.00 m stone tray:
  * faceted jade pond with ripples and pale glints, mossy flagstone banks,
    16 Taihu-style rockery stones, reeds, two glowing stone lanterns;
  * a dark zigzag stone bridge of exactly nine straight slabs turning
    +45 / -45 degrees alternately, landing on a hexagonal pavilion;
  * a six-column, double-eaved hexagonal pavilion with vermilion columns,
    teal curved roofs, upturned gold ridges and a gold finial;
  * a whitewashed wall with grey tile coping whose circular moon gate is cut
    by a live Exact Boolean modifier;
  * 40 lotus leaves and 12 lotus flowers scattered on the water by two live
    Geometry Nodes modifiers with exposed Seed / Count / Density / Clearance,
    a Geometry Proximity keep-out proxy and 3 + 2 prototype collections;
  * 8 koi sharing one 103-triangle mesh, each riding the closed Bezier curve
    `Koi_Path` with a Follow Path constraint whose offset fcurve is cyclic
    over 120 frames at 24 fps.

The render-only `Studio` collection holds the backdrop, lights, world and
cameras. Only the `LotusPavilion` collection (plus in-memory stand-ins for GN
instances and constraint-driven koi) is exported by export_glb.py.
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
TAU = 2.0 * math.pi
RAD = math.radians

# ---------------------------------------------------------------------------
# Palette: name -> (hex, roughness, metallic, emission hex or None, strength)
# ---------------------------------------------------------------------------
PALETTE = {
    # tray / base / stone
    "Base_Dark": ("#343945", 0.86, 0.0, None, 0.0),
    "Base_Stone": ("#4A5160", 0.86, 0.0, None, 0.0),
    "Kerb_Stone": ("#8E96A0", 0.82, 0.0, None, 0.0),
    "Kerb_Light": ("#B4BBC2", 0.80, 0.0, None, 0.0),
    "Kerb_Dark": ("#5E6672", 0.86, 0.0, None, 0.0),
    # garden bed
    "Flagstone_A": ("#B6B0A2", 0.86, 0.0, None, 0.0),
    "Flagstone_B": ("#97958E", 0.88, 0.0, None, 0.0),
    "Flagstone_C": ("#CFC7B4", 0.84, 0.0, None, 0.0),
    "Flagstone_Dark": ("#6E7278", 0.88, 0.0, None, 0.0),
    "Stone_Wet": ("#44525A", 0.55, 0.0, None, 0.0),
    "Moss_Deep": ("#35603F", 0.90, 0.0, None, 0.0),
    "Moss_Mid": ("#54864B", 0.88, 0.0, None, 0.0),
    "Moss_Light": ("#7FAE58", 0.86, 0.0, None, 0.0),
    "Moss_Sun": ("#A3C765", 0.84, 0.0, None, 0.0),
    "Soil_Warm": ("#7A604C", 0.92, 0.0, None, 0.0),
    # water
    "Water_Deep": ("#16616F", 0.16, 0.0, None, 0.0),
    "Water_Mid": ("#27898C", 0.14, 0.0, None, 0.0),
    "Water_Light": ("#58B7A6", 0.12, 0.0, None, 0.0),
    "Water_Glint": ("#D6F6EA", 0.22, 0.0, None, 0.0),
    # rockery
    "Rock_A": ("#8F929C", 0.88, 0.0, None, 0.0),
    "Rock_B": ("#717582", 0.90, 0.0, None, 0.0),
    "Rock_C": ("#A9AAB0", 0.86, 0.0, None, 0.0),
    "Rock_Dark": ("#474C5B", 0.92, 0.0, None, 0.0),
    "Rock_Warm": ("#9B8F86", 0.88, 0.0, None, 0.0),
    "Rock_Moss": ("#5F8C50", 0.88, 0.0, None, 0.0),
    "Rock_Moss_Light": ("#8AB45F", 0.86, 0.0, None, 0.0),
    # wall
    "Plaster_White": ("#F8F5EC", 0.92, 0.0, None, 0.0),
    "Plaster_Shade": ("#DDD8CB", 0.92, 0.0, None, 0.0),
    "Tile_Dark": ("#3C444E", 0.58, 0.0, None, 0.0),
    "Tile_Mid": ("#55606C", 0.56, 0.0, None, 0.0),
    "Tile_Light": ("#7A8692", 0.54, 0.0, None, 0.0),
    "Tile_Ridge": ("#2C333D", 0.52, 0.0, None, 0.0),
    "Gate_Trim_A": ("#8D959E", 0.82, 0.0, None, 0.0),
    "Gate_Trim_B": ("#6A727C", 0.84, 0.0, None, 0.0),
    "Gate_Trim_C": ("#B3B9BF", 0.80, 0.0, None, 0.0),
    # bridge
    "Bridge_Top_A": ("#C2BBAA", 0.80, 0.0, None, 0.0),
    "Bridge_Top_B": ("#A9A396", 0.82, 0.0, None, 0.0),
    "Bridge_Bevel": ("#8E8B84", 0.86, 0.0, None, 0.0),
    "Bridge_Side": ("#5F6570", 0.88, 0.0, None, 0.0),
    "Bridge_Side_Dark": ("#474C57", 0.90, 0.0, None, 0.0),
    "Bridge_Kerb": ("#7C818B", 0.82, 0.0, None, 0.0),
    "Bridge_Runner": ("#D8D0BC", 0.78, 0.0, None, 0.0),
    "Bridge_Pier": ("#575D69", 0.90, 0.0, None, 0.0),
    "Bridge_Pier_Moss": ("#4E6C55", 0.90, 0.0, None, 0.0),
    # pavilion
    "Vermilion": ("#D8422C", 0.52, 0.0, None, 0.0),
    "Vermilion_Deep": ("#AB2F1F", 0.56, 0.0, None, 0.0),
    "Vermilion_Dark": ("#7C2118", 0.62, 0.0, None, 0.0),
    "Roof_Eave": ("#1D5665", 0.46, 0.0, None, 0.0),
    "Roof_Mid": ("#2A7884", 0.44, 0.0, None, 0.0),
    "Roof_Jade": ("#3F9C9A", 0.42, 0.0, None, 0.0),
    "Roof_Light": ("#6EC2B3", 0.40, 0.0, None, 0.0),
    "Roof_Fascia": ("#123946", 0.56, 0.0, None, 0.0),
    "Roof_Soffit": ("#3A262D", 0.80, 0.0, None, 0.0),
    "Gold_Bright": ("#F8CE5C", 0.30, 0.80, None, 0.0),
    "Gold_Warm": ("#DFA742", 0.36, 0.78, None, 0.0),
    "Gold_Deep": ("#A9772D", 0.42, 0.72, None, 0.0),
    "Wood_Dark": ("#44292A", 0.78, 0.0, None, 0.0),
    "Wood_Mid": ("#6C4434", 0.78, 0.0, None, 0.0),
    "Wood_Red": ("#8A3528", 0.70, 0.0, None, 0.0),
    "Plinth_Dark": ("#64625F", 0.88, 0.0, None, 0.0),
    "Plinth_Mid": ("#8D8B84", 0.86, 0.0, None, 0.0),
    "Plinth_Light": ("#BDB8AC", 0.84, 0.0, None, 0.0),
    "Plinth_Top": ("#CFC9BA", 0.80, 0.0, None, 0.0),
    # lotus
    "Leaf_A": ("#237457", 0.62, 0.0, None, 0.0),
    "Leaf_B": ("#38946A", 0.60, 0.0, None, 0.0),
    "Leaf_C": ("#5DB276", 0.58, 0.0, None, 0.0),
    "Leaf_Vein_A": ("#45996F", 0.60, 0.0, None, 0.0),
    "Leaf_Vein_B": ("#5FB180", 0.58, 0.0, None, 0.0),
    "Leaf_Vein_C": ("#8ACB88", 0.56, 0.0, None, 0.0),
    "Lotus_Stem": ("#4F8E4C", 0.74, 0.0, None, 0.0),
    "Lotus_Calyx": ("#5C9A55", 0.72, 0.0, None, 0.0),
    "Petal_Rose": ("#F0608F", 0.52, 0.0, None, 0.0),
    "Petal_Pink": ("#FF93B6", 0.52, 0.0, None, 0.0),
    "Petal_Blush": ("#FFC4D6", 0.54, 0.0, None, 0.0),
    "Petal_White": ("#FFF1F2", 0.56, 0.0, None, 0.0),
    "Petal_Pale": ("#FFE2EA", 0.56, 0.0, None, 0.0),
    "Petal_Gold": ("#FFD24D", 0.50, 0.0, None, 0.0),
    # koi
    "Koi_White": ("#FFF3E2", 0.44, 0.0, None, 0.0),
    "Koi_Orange": ("#FF8A2C", 0.42, 0.0, None, 0.0),
    "Koi_Red": ("#E5452B", 0.42, 0.0, None, 0.0),
    "Koi_Fin": ("#FFB765", 0.46, 0.0, None, 0.0),
    "Koi_Eye": ("#2B303C", 0.34, 0.0, None, 0.0),
    # trees and reeds
    "Bark_Dark": ("#4D3A33", 0.88, 0.0, None, 0.0),
    "Bark_Mid": ("#6D5444", 0.86, 0.0, None, 0.0),
    "Willow_A": ("#4C9A64", 0.68, 0.0, None, 0.0),
    "Willow_B": ("#79BA6C", 0.66, 0.0, None, 0.0),
    "Willow_C": ("#A9D27D", 0.64, 0.0, None, 0.0),
    "Peach_Deep": ("#F0679A", 0.62, 0.0, None, 0.0),
    "Peach_Pink": ("#FF9FBE", 0.62, 0.0, None, 0.0),
    "Peach_Light": ("#FFC9DA", 0.64, 0.0, None, 0.0),
    "Bamboo_Stalk": ("#7FAE58", 0.62, 0.0, None, 0.0),
    "Bamboo_Leaf": ("#4E9A5E", 0.66, 0.0, None, 0.0),
    "Reed_Green": ("#6FA85A", 0.76, 0.0, None, 0.0),
    "Reed_Light": ("#9CC670", 0.74, 0.0, None, 0.0),
    "Reed_Dry": ("#C7B275", 0.80, 0.0, None, 0.0),
    # lights and guides
    "Lantern_Glow": ("#FFE9B5", 0.50, 0.0, "#FFB54D", 4.2),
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
        bm = bmesh.new()
        bm.from_mesh(mesh)
        if recalc:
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
           side_mat=None, skip_bottom=False, skip_top=False, skip_sides=False):
    cx, cy, cz = center
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c, s = math.cos(rot_z), math.sin(rot_z)
    corners = []
    for dz in (-sz, sz):
        for dy in (-sy, sy):
            for dx in (-sx, sx):
                px = cx + dx * c - dy * s
                py = cy + dx * s + dy * c
                pz = cz + dz
                p = Vector((px, py, pz))
                if M is not None:
                    p = M @ p
                corners.append(mb.add(p))
    b = corners
    top = top_mat or mat
    bot = bottom_mat or mat
    side = side_mat or mat
    if not skip_bottom:
        mb.face((b[0], b[1], b[3], b[2]), bot)
    if not skip_top:
        mb.face((b[4], b[6], b[7], b[5]), top)
    if not skip_sides:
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
            M=None, scale_xy=None, phase_end=None):
    """Low-poly tube through `pts` with per-ring radii; mats is a name or list per segment."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if isinstance(mats, str):
        mats = [mats] * (n - 1)
    rings = []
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
            u = (u - t * u.dot(t))
            if u.length < 1e-6:
                u, v = _basis(t)
            else:
                u.normalize()
            v = t.cross(u).normalized()
        ring = []
        ph = phase if (phase_end is None) else phase + (phase_end - phase) * i / max(1, n - 1)
        for k in range(sides):
            ang = ph + TAU * k / sides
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


def mb_blob(mb, center, radii, mat, *, subdiv=1, rng=None, jitter=0.0, rot=None, mat_fn=None):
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


def mb_gem(mb, center, radii, mat, *, rot_z=0.0, mat_top=None, mat_bot=None):
    """8-triangle octahedron gem (cheap buds, finials, studs)."""
    c = Vector(center)
    rx, ry, rz = radii
    cs, sn = math.cos(rot_z), math.sin(rot_z)

    def P(x, y, z):
        return (c.x + x * cs - y * sn, c.y + x * sn + y * cs, c.z + z)

    px = mb.add(P(rx, 0, 0)); nx = mb.add(P(-rx, 0, 0))
    py = mb.add(P(0, ry, 0)); ny = mb.add(P(0, -ry, 0))
    pz = mb.add(P(0, 0, rz)); nz = mb.add(P(0, 0, -rz))
    for a, b in ((px, py), (py, nx), (nx, ny), (ny, px)):
        mb.face((a, b, pz), mat_top or mat)
        mb.face((b, a, nz), mat_bot or mat)


def mb_ring_prism(mb, cx, cy, r0, r1, z0, z1, sides, mat_side, mat_top=None, *, phase=0.0,
                  cap_bottom=False, cap_top=True, mat_bottom=None):
    """sides-gon frustum prism; returns (lower_ids, upper_ids)."""
    lo = [mb.add((cx + r0 * math.cos(phase + TAU * k / sides), cy + r0 * math.sin(phase + TAU * k / sides), z0))
          for k in range(sides)]
    hi = [mb.add((cx + r1 * math.cos(phase + TAU * k / sides), cy + r1 * math.sin(phase + TAU * k / sides), z1))
          for k in range(sides)]
    for k in range(sides):
        k2 = (k + 1) % sides
        mb.face((lo[k], lo[k2], hi[k2], hi[k]), mat_side)
    if cap_top:
        c = mb.add((cx, cy, z1))
        for k in range(sides):
            mb.face((c, hi[k], hi[(k + 1) % sides]), mat_top or mat_side)
    if cap_bottom:
        c = mb.add((cx, cy, z0))
        for k in range(sides):
            mb.face((c, lo[(k + 1) % sides], lo[k]), mat_bottom or mat_side)
    return lo, hi


# ===========================================================================
# PART 1: layout constants and planning
# ===========================================================================
BASE_HX, BASE_HY = 1.25, 1.00
Z_WATER = 0.062
Z_DECK = 0.094
Z_PLINTH_TOP = 0.055
KERB_TOP = 0.108
KERB_IN = 0.048
POND_C = (-0.01, -0.15)
POND_A, POND_B = 1.03, 0.73
POND_N = 40

PAV_C = (0.68, 0.07)
PAV_R_PLINTH = 0.425
PAV_R_PLINTH_UP = 0.385
PAV_Z_PLINTH0 = 0.055
PAV_Z_PLINTH1 = 0.135
PAV_Z_FLOOR = 0.200
PAV_COL_R = 0.285

BRIDGE_START = (-1.07, -0.63)
BRIDGE_W = 0.105
BRIDGE_Z_TOP = 0.150
BRIDGE_Z_BOT = 0.105
BRIDGE_CHAMFER = 0.013
BRIDGE_INFLATE = 0.072

MOON_X = -0.24
MOON_Z = 0.607
MOON_R = 0.29
WALL_X0, WALL_X1 = -0.86, 0.66
WALL_Y0, WALL_Y1 = 0.70, 0.82
WALL_Z0, WALL_Z1 = 0.082, 1.132

KOI_Z = 0.071
KOI_C = (-0.045, -0.605)
KOI_RX, KOI_RY = 0.40, 0.16
KOI_FRAMES = 120

LOTUS_SEED = 2029
LOTUS_LIFT = 0.004


def pond_radius(theta):
    return 1.0 + 0.045 * math.sin(3 * theta + 0.7) + 0.035 * math.sin(5 * theta + 2.3) \
        + 0.02 * math.cos(2 * theta + 0.4)


def pond_outline(scale=1.0, n=POND_N):
    pts = []
    for i in range(n):
        th = TAU * i / n
        r = pond_radius(th)
        pts.append((POND_C[0] + POND_A * r * scale * math.cos(th),
                    POND_C[1] + POND_B * r * scale * math.sin(th)))
    return pts


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def dist_point_seg(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    vx, vy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy)))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def dist_point_poly(x, y, poly):
    best = min(dist_point_seg((x, y), poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))
    return best if point_in_poly(x, y, poly) else -best


def bridge_plan():
    """Solve the 9-slab zigzag chain from the bank to the pavilion plinth."""
    bx = PAV_C[0] - BRIDGE_START[0]
    by = PAV_C[1] - BRIDGE_START[1]
    bearing_c = math.atan2(by, bx)
    ap = PAV_R_PLINTH * math.cos(RAD(30))
    landing = (PAV_C[0] + ap * math.cos(bearing_c + math.pi), PAV_C[1] + ap * math.sin(bearing_c + math.pi))
    dx = landing[0] - BRIDGE_START[0]
    dy = landing[1] - BRIDGE_START[1]
    dist = math.hypot(dx, dy)
    bearing = math.atan2(dy, dx)
    s45 = math.cos(RAD(45))
    tb = math.tan(bearing)
    a = 5 + 4 * s45
    b = 4 * s45
    # 5 segments at h, 4 at h+45: net direction must equal bearing
    h1 = math.atan2(-(b - tb * a), a + tb * b)
    h2 = h1 + RAD(45)
    nx = 5 * math.cos(h1) + 4 * math.cos(h2)
    ny = 5 * math.sin(h1) + 4 * math.sin(h2)
    seg_len = dist / math.hypot(nx, ny)
    pts = [BRIDGE_START]
    headings = []
    for k in range(9):
        hd = h1 if k % 2 == 0 else h2
        headings.append(hd)
        pts.append((pts[-1][0] + seg_len * math.cos(hd), pts[-1][1] + seg_len * math.sin(hd)))
    return {"points": pts, "headings": headings, "seg_len": seg_len, "landing": landing,
            "bearing": bearing, "approach_normal": bearing_c + math.pi}


BRIDGE = bridge_plan()
PAV_PHI0 = BRIDGE["approach_normal"] + RAD(30)


def koi_path_point(theta):
    rx = KOI_RX * (1.0 + 0.035 * math.sin(2 * theta + 0.5))
    ry = KOI_RY * (1.0 + 0.07 * math.sin(3 * theta + 1.0))
    return Vector((KOI_C[0] + rx * math.cos(theta), KOI_C[1] + ry * math.sin(theta), KOI_Z))


def koi_path_deriv(theta):
    e = 1e-4
    return (koi_path_point(theta + e) - koi_path_point(theta - e)) / (2 * e)


# rockery: (name, x, y, kind, height, radius, base_z, moss, seed)
ROCKS = [
    ("Rock_01", -0.745, 0.575, "taihu", 0.52, 0.090, 0.085, 1.00, 11),
    ("Rock_02", -0.900, 0.520, "boulder", 0.115, 0.075, 0.085, 0.85, 12),
    ("Rock_03", -0.615, 0.635, "taihu", 0.34, 0.065, 0.085, 0.90, 13),
    ("Rock_04", -0.955, 0.380, "boulder", 0.090, 0.062, 0.085, 0.80, 14),
    ("Rock_05", 0.330, 0.640, "taihu", 0.36, 0.072, 0.085, 0.95, 15),
    ("Rock_06", 0.455, 0.620, "boulder", 0.095, 0.070, 0.085, 1.00, 16),
    ("Rock_07", 0.565, 0.640, "boulder", 0.070, 0.050, 0.085, 0.75, 17),
    ("Rock_08", 0.860, -0.640, "boulder", 0.220, 0.125, 0.052, 0.90, 18),
    ("Rock_09", 1.020, -0.470, "boulder", 0.140, 0.084, 0.052, 0.80, 19),
    ("Rock_10", 0.730, -0.790, "boulder", 0.085, 0.062, 0.085, 0.90, 20),
    ("Rock_11", 1.075, -0.290, "boulder", 0.085, 0.058, 0.085, 0.85, 21),
    ("Rock_12", -0.955, -0.820, "boulder", 0.175, 0.105, 0.085, 0.85, 22),
    ("Rock_13", -0.800, -0.865, "boulder", 0.085, 0.064, 0.085, 0.95, 23),
    ("Rock_14", -1.085, -0.455, "boulder", 0.090, 0.058, 0.085, 0.80, 24),
    ("Rock_15", -1.035, 0.235, "taihu", 0.26, 0.056, 0.085, 0.90, 25),
    ("Rock_16", 0.560, -0.690, "boulder", 0.135, 0.092, 0.052, 1.00, 26),
    ("Rock_17", -0.305, 0.918, "taihu", 0.42, 0.070, 0.085, 0.95, 27),
]

LANTERNS = [("Lantern_A", 0.955, -0.885, 0.0), ("Lantern_B", 0.185, 0.625, 0.0)]

HANDLERS = {}


# ===========================================================================
# PART 2: builders — base, water, bank
# ===========================================================================
def build_base(coll, root):
    # lower dark tray and upper stone band, both exactly 2.50 x 2.00
    mb = MB()
    mb_box(mb, (0, 0, 0.0175), (2 * BASE_HX, 2 * BASE_HY, 0.035), "Base_Dark",
           top_mat="Base_Stone", skip_top=True)
    mb_box(mb, (0, 0, 0.045), (2 * BASE_HX, 2 * BASE_HY, 0.020), "Base_Stone",
           top_mat="Base_Dark", bottom_mat="Base_Dark", skip_bottom=True)
    base = mb.build("Base_Plinth", coll, parent=root)

    # low chamfered kerb frame around the garden bed (outer 2.50 x 2.00, top z = 0.108)
    mb = MB()
    hx, hy, k = BASE_HX, BASE_HY, KERB_IN
    bevel = 0.014
    rings = {
        "ob": [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)],
        "ot": [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)],
        "bt": [(-hx + bevel, -hy + bevel), (hx - bevel, -hy + bevel), (hx - bevel, hy - bevel), (-hx + bevel, hy - bevel)],
        "it": [(-hx + k, -hy + k), (hx - k, -hy + k), (hx - k, hy - k), (-hx + k, hy - k)],
        "ib": [(-hx + k, -hy + k), (hx - k, -hy + k), (hx - k, hy - k), (-hx + k, hy - k)],
    }
    zs = {"ob": Z_PLINTH_TOP, "ot": KERB_TOP - 0.010, "bt": KERB_TOP, "it": KERB_TOP, "ib": Z_PLINTH_TOP}
    ids = {}
    for key, pts in rings.items():
        ids[key] = [mb.add((x, y, zs[key])) for x, y in pts]
    bands = [("ot", "ob", "Kerb_Dark"), ("bt", "ot", "Kerb_Stone"), ("it", "bt", "Kerb_Light"), ("ib", "it", "Kerb_Dark")]
    for lo_k, hi_k, mat in bands:
        lo, hi = ids[lo_k], ids[hi_k]
        for j in range(4):
            j2 = (j + 1) % 4
            mb.face((lo[j], lo[j2], hi[j2], hi[j]), mat)
    kerb = mb.build("Base_Kerb", coll, parent=root, recalc=False)
    print(f"  Base_Kerb: {kerb.data.polygons.__len__()} tris")
    return base, kerb


def rect_hit(theta, hx=1.2015, hy=0.9515):
    c, s = math.cos(theta), math.sin(theta)
    ts = []
    if c > 1e-9:
        ts.append((hx - POND_C[0]) / c)
    if c < -1e-9:
        ts.append((-hx - POND_C[0]) / c)
    if s > 1e-9:
        ts.append((hy - POND_C[1]) / s)
    if s < -1e-9:
        ts.append((-hy - POND_C[1]) / s)
    t = min(t for t in ts if t > 0)
    return (POND_C[0] + c * t, POND_C[1] + s * t)


def build_garden_bed(coll, root):
    """Faceted mossy flagstone bank ring between the pond outline and the kerb."""
    rng = random.Random(7001)
    outline = pond_outline(1.0)
    n = POND_N
    mb = MB()
    skirt, lip, mid, outer = [], [], [], []
    for i in range(n):
        th = TAU * i / n
        px, py = outline[i]
        qx, qy = rect_hit(th)
        cx, cy = POND_C
        # skirt drops into the water slightly inside the bank outline
        s = 0.992
        skirt.append(mb.add((cx + (px - cx) * s, cy + (py - cy) * s, 0.052)))
        lip.append(mb.add((px, py, Z_DECK)))
        t = 0.46 + 0.05 * math.sin(i * 2.3 + 0.4)
        mx, my = px + (qx - px) * t, py + (qy - py) * t
        # pull the mid ring slightly sideways for irregular flagstone facets
        vx, vy = qx - px, qy - py
        ln = math.hypot(vx, vy)
        sh = 0.018 * math.sin(i * 1.7 + 0.9)
        mx += -vy / ln * sh
        my += vx / ln * sh
        mz = Z_DECK + 0.006 * math.sin(i * 1.9 + 1.1)
        mid.append(mb.add((mx, my, mz)))
        outer.append(mb.add((qx, qy, Z_DECK)))
    shore_mats = ["Flagstone_A", "Flagstone_B", "Flagstone_A", "Moss_Mid", "Flagstone_C", "Flagstone_B", "Flagstone_A", "Moss_Deep"]
    bank_mats = ["Moss_Mid", "Flagstone_B", "Moss_Light", "Flagstone_Dark", "Moss_Mid", "Flagstone_A", "Moss_Light", "Soil_Warm", "Moss_Deep"]
    for i in range(n):
        j = (i + 1) % n
        mb.face((skirt[i], lip[i], lip[j], skirt[j]), "Stone_Wet")
        mb.face((lip[i], mid[i], mid[j], lip[j]), shore_mats[(i * 3 + rng.randrange(2)) % len(shore_mats)])
        mb.face((mid[i], outer[i], outer[j], mid[j]), bank_mats[(i * 5 + rng.randrange(3)) % len(bank_mats)])
    bank = mb.build("Garden_Bed", coll, parent=root, recalc=False)
    return bank, outline


def water_polygon(scale=1.06):
    return pond_outline(scale, 96)


def ripple(x, y):
    return (0.0022 * math.sin(x * 23.0 + y * 9.0 + 0.6) + 0.0016 * math.sin(y * 34.0 - x * 11.0 + 1.9)
            + 0.0009 * math.sin((x + y) * 41.0 + 0.3))


def build_water(coll, root):
    rng = random.Random(7002)
    poly = water_polygon()
    step = 0.050
    x0, x1 = -1.10, 1.17
    y0, y1 = -0.95, 0.56
    nx = int(math.ceil((x1 - x0) / step))
    ny = int(math.ceil((y1 - y0) / step))
    vx, vy = (x1 - x0) / nx, (y1 - y0) / ny
    mb = MB()
    vmap = {}

    def vert(i, j):
        key = (i, j)
        if key not in vmap:
            x = x0 + i * vx
            y = y0 + j * vy
            if 0 < i < nx and 0 < j < ny:
                x += rng.uniform(-0.30, 0.30) * vx
                y += rng.uniform(-0.30, 0.30) * vy
            z = Z_WATER + ripple(x, y)
            vmap[key] = mb.add((x, y, z))
        return vmap[key]

    for i in range(nx):
        for j in range(ny):
            cxm, cym = x0 + (i + 0.5) * vx, y0 + (j + 0.5) * vy
            if not point_in_poly(cxm, cym, poly):
                continue
            a, b, c, d = vert(i, j), vert(i + 1, j), vert(i + 1, j + 1), vert(i, j + 1)
            # crest / trough facet materials from the analytic ripple at the cell centre
            r = ripple(cxm, cym) + rng.uniform(-0.0006, 0.0006)
            if r > 0.0013:
                mat = "Water_Light"
            elif r < -0.0013:
                mat = "Water_Deep"
            else:
                mat = "Water_Mid"
            mb.face((a, b, c), mat)
            mb.face((a, c, d), mat)
    water = mb.build("Water", coll, parent=root, recalc=False)
    print(f"  Water grid {nx}x{ny} cells, {water.data.polygons.__len__()} tris, z range "
          f"{min(v[2] for v in mb.v):.4f}..{max(v[2] for v in mb.v):.4f}")
    return water


def build_glints(coll, root):
    """Pale reflection streaks drifting on the water (flat faceted ribbons)."""
    streaks = [(-0.52, 0.335, 0.30, -14, 0.022), (-0.20, 0.405, 0.24, -9, 0.018), (-0.62, 0.255, 0.17, -18, 0.015),
               (0.18, 0.34, 0.20, -6, 0.016), (0.42, 0.225, 0.15, -10, 0.014), (-0.34, 0.185, 0.13, 6, 0.013),
               (0.66, 0.10, 0.14, -22, 0.014), (-0.80, -0.06, 0.12, 4, 0.012), (0.78, -0.14, 0.16, -28, 0.014)]
    mb = MB()
    for sx, sy, length, ang, width in streaks:
        if not point_in_poly(sx, sy, pond_outline(0.92)):
            continue
        a = RAD(ang)
        dx, dy = math.cos(a), math.sin(a)
        px, py = -dy, dx
        segs = 3
        prev = None
        for s in range(segs + 1):
            t = s / segs - 0.5
            cx = sx + dx * length * t
            cy = sy + dy * length * t
            w = width * (0.45 + 0.55 * math.sin(math.pi * (s / segs)) ** 0.7)
            zig = 0.008 * math.sin(s * 2.1 + sx * 9.0)
            l = mb.add((cx + px * (w + zig), cy + py * (w + zig), Z_WATER + 0.0042 + ripple(cx, cy)))
            r = mb.add((cx - px * (w - zig), cy - py * (w - zig), Z_WATER + 0.0042 + ripple(cx, cy)))
            if prev is not None:
                mb.face((prev[0], prev[1], r), "Water_Glint")
                mb.face((prev[0], r, l), "Water_Glint")
            prev = (l, r)
    glint = mb.build("Water_Glints", coll, parent=root, recalc=False)
    return glint


# ===========================================================================
# PART 2b: rockery, reeds, lanterns
# ===========================================================================
def rock_material_fn(base_z, top_z, mossy, seed):
    rng = random.Random(seed * 31 + 5)
    greys = ["Rock_A", "Rock_B", "Rock_C", "Rock_Warm", "Rock_A"]

    def fn(cen, nrm):
        n = nrm.normalized() if nrm.length > 1e-9 else Vector((0, 0, 1))
        h = (cen.z - base_z) / max(1e-6, top_z - base_z)
        if n.z > 0.30 and h > 0.36 and rng.random() < mossy * 0.85:
            return "Rock_Moss_Light" if rng.random() < 0.4 else "Rock_Moss"
        if n.z < -0.30:
            return "Rock_Dark"
        if h < 0.12 and rng.random() < 0.45:
            return "Rock_Dark"
        return greys[rng.randrange(len(greys))]
    return fn


def build_rock(name, spec, coll, root):
    _, x, y, kind, height, rad, base_z, mossy, seed = spec
    rng = random.Random(seed * 97 + 3)
    mb = MB()
    top_z = base_z + height
    mat_fn = rock_material_fn(base_z, top_z, mossy, seed)
    rot = Euler((rng.uniform(-0.18, 0.18), rng.uniform(-0.18, 0.18), rng.uniform(0, TAU)), "XYZ")
    if kind == "boulder":
        sub = 3 if rad >= 0.095 else (2 if rad >= 0.06 else 1)
        cz = base_z + height * 0.46
        mb_blob(mb, (x, y, cz), (rad * 1.12, rad * 0.92, height * 0.60), "Rock_A", subdiv=sub,
                rng=rng, jitter=0.14, rot=rot, mat_fn=mat_fn)
    else:  # taihu: craggy stacked pillar
        s = height / 0.52
        r = rad
        # main lower mass
        mb_blob(mb, (x, y, base_z + 0.155 * s), (r * 0.92, r * 0.82, 0.20 * s), "Rock_A", subdiv=3,
                rng=rng, jitter=0.15, rot=rot, mat_fn=mat_fn)
        # leaning middle block
        mb_blob(mb, (x + r * 0.20, y + r * 0.06, base_z + 0.315 * s), (r * 0.66, r * 0.60, 0.155 * s), "Rock_A",
                subdiv=2, rng=rng, jitter=0.17, rot=Euler((0.25, 0.3, 1.0 + seed)), mat_fn=mat_fn)
        # crown block
        mb_blob(mb, (x - r * 0.14, y - r * 0.04, base_z + 0.445 * s), (r * 0.48, r * 0.44, 0.105 * s), "Rock_A",
                subdiv=2, rng=rng, jitter=0.18, rot=Euler((-0.2, -0.25, 2.0 + seed)), mat_fn=mat_fn)
        # side knob / foot
        mb_blob(mb, (x + r * 0.62, y - r * 0.28, base_z + 0.055 * s), (r * 0.46, r * 0.40, 0.085 * s), "Rock_A",
                subdiv=1, rng=rng, jitter=0.16, rot=rot, mat_fn=mat_fn)
        # shoulder knob
        mb_blob(mb, (x - r * 0.50, y + r * 0.22, base_z + 0.22 * s), (r * 0.34, r * 0.30, 0.085 * s), "Rock_A",
                subdiv=1, rng=rng, jitter=0.16, rot=rot, mat_fn=mat_fn)
    obj = mb.build(name, coll, parent=root)
    return obj


def build_stepping_stones(coll, root):
    """Flat faceted stepping stones leading from the bridge foot round the bank corners."""
    stones = [(-1.135, -0.800, 0.062, "Flagstone_C"), (-1.085, -0.895, 0.058, "Flagstone_A"),
              (-0.975, -0.905, 0.060, "Flagstone_B"), (-0.885, -0.925, 0.052, "Flagstone_C"),
              (-1.115, -0.330, 0.055, "Flagstone_A"), (-1.100, -0.235, 0.050, "Flagstone_C"),
              (0.635, 0.640, 0.050, "Flagstone_A"), (0.760, 0.590, 0.046, "Flagstone_C"),
              (0.580, -0.905, 0.050, "Flagstone_B"), (0.455, -0.915, 0.046, "Flagstone_C")]
    mb = MB()
    rng = random.Random(7004)
    for i, (x, y, r, mat) in enumerate(stones):
        # skip stones that would sit on the koi loop or inside the pond
        if point_in_poly(x, y, pond_outline(1.03, 96)):
            continue
        n = 6
        rot = rng.uniform(0, TAU)
        z0, z1 = Z_DECK - 0.006, Z_DECK + 0.004
        lo, hi = [], []
        for k in range(n):
            a = rot + TAU * k / n
            rr = r * (1.0 if k % 2 == 0 else 0.86)
            lo.append(mb.add((x + rr * math.cos(a), y + rr * 0.82 * math.sin(a), z0)))
            hi.append(mb.add((x + rr * 0.93 * math.cos(a), y + rr * 0.76 * math.sin(a), z1)))
        for k in range(n):
            k2 = (k + 1) % n
            mb.face((lo[k], lo[k2], hi[k2], hi[k]), "Flagstone_Dark")
        c = mb.add((x, y, z1 + 0.004))
        for k in range(n):
            mb.face((c, hi[k], hi[(k + 1) % n]), mat)
    obj = mb.build("Stepping_Stones", coll, parent=root, recalc=False)
    return obj


def build_reeds(coll, root):
    """Grass / reed tufts along the shore and around the rockery."""
    rng = random.Random(7003)
    mb = MB()
    outline = pond_outline(1.0)
    tufts = []
    # (fraction along pond outline index, radial offset)
    stations = [(1, 0.012), (3, 0.020), (6, 0.015), (9, 0.022), (12, 0.014), (15, 0.020), (18, 0.016), (21, 0.022),
                (24, 0.014), (27, 0.020), (30, 0.015), (33, 0.020), (36, 0.013), (38, 0.024),
                (5, 0.085), (13, 0.075), (20, 0.080), (29, 0.070), (35, 0.078), (0, 0.070), (8, 0.060), (17, 0.065)]
    for k, (si, off) in enumerate(stations):
        px, py = outline[si % POND_N]
        th = TAU * (si % POND_N) / POND_N
        nx, ny = math.cos(th), math.sin(th)
        bx, by = px + nx * off + rng.uniform(-0.012, 0.012), py + ny * off + rng.uniform(-0.012, 0.012)
        if not (-1.19 < bx < 1.19 and -0.94 < by < 0.94):
            continue
        bz = 0.080 if off < 0.03 else Z_DECK
        # keep reeds clear of the bridge chain, pavilion plinth and koi loop
        bad = False
        for a, b, _hd in zip(BRIDGE["points"][:-1], BRIDGE["points"][1:], BRIDGE["headings"]):
            if dist_point_seg((bx, by), a, b) < BRIDGE_W * 0.5 + 0.12:
                bad = True
                break
        if bad:
            continue
        tufts.append((bx, by, bz))
        blades = rng.randint(3, 5)
        for b in range(blades):
            ang = rng.uniform(0, TAU)
            ln = rng.uniform(0.075, 0.155)
            lean = rng.uniform(0.25, 0.62)
            wdt = rng.uniform(0.010, 0.016)
            dx, dy = math.cos(ang), math.sin(ang)
            px_, py_ = -dy, dx
            baseL = mb.add((bx - px_ * wdt * 0.5, by - py_ * wdt * 0.5, bz - 0.006))
            baseR = mb.add((bx + px_ * wdt * 0.5, by + py_ * wdt * 0.5, bz - 0.006))
            midL = mb.add((bx - px_ * wdt * 0.42 + dx * ln * 0.45 * lean, by - py_ * wdt * 0.42 + dy * ln * 0.45 * lean, bz + ln * 0.62))
            midR = mb.add((bx + px_ * wdt * 0.42 + dx * ln * 0.45 * lean, by + py_ * wdt * 0.42 + dy * ln * 0.45 * lean, bz + ln * 0.62))
            tip = mb.add((bx + dx * ln * lean, by + dy * ln * lean, bz + ln * 0.98))
            m = ["Reed_Green", "Reed_Light", "Reed_Green", "Reed_Dry"][rng.randrange(4)]
            mb.face((baseL, baseR, midR), m)
            mb.face((baseL, midR, midL), m)
            mb.face((midL, midR, tip), m)
    obj = mb.build("Reeds", coll, parent=root, recalc=False)
    print(f"  Reeds: {len(tufts)} tufts")
    return obj, tufts


def build_lantern(name, coll, root, x, y, base_z=0.086, rot_z=0.0):
    """Hexagonal stone lantern with an emissive firebox core (~0.40 m tall)."""
    mb = MB()
    mb_ring_prism(mb, x, y, 0.072, 0.060, base_z - 0.010, base_z + 0.040, 6, "Plinth_Mid", "Plinth_Light", phase=rot_z, cap_top=True)
    mb_ring_prism(mb, x, y, 0.036, 0.030, base_z + 0.040, base_z + 0.175, 6, "Plinth_Light", None, phase=rot_z, cap_top=False)
    mb_ring_prism(mb, x, y, 0.046, 0.046, base_z + 0.115, base_z + 0.132, 6, "Plinth_Mid", None, phase=rot_z, cap_top=False)
    mb_ring_prism(mb, x, y, 0.038, 0.082, base_z + 0.175, base_z + 0.205, 6, "Plinth_Light", "Plinth_Mid", phase=rot_z, cap_top=True)
    # firebox: emissive hex core with six stone corner posts
    z_fb0, z_fb1 = base_z + 0.205, base_z + 0.288
    mb_ring_prism(mb, x, y, 0.040, 0.040, z_fb0, z_fb1, 6, "Lantern_Glow", "Lantern_Glow", phase=rot_z, cap_top=True)
    for k in range(6):
        a = rot_z + TAU * k / 6
        px, py = x + 0.052 * math.cos(a), y + 0.052 * math.sin(a)
        mb_box(mb, (px, py, (z_fb0 + z_fb1) * 0.5 + 0.004), (0.016, 0.016, (z_fb1 - z_fb0) + 0.016), "Plinth_Mid", rot_z=a)
    # curved cap roof + finial
    mb_ring_prism(mb, x, y, 0.104, 0.062, z_fb1 + 0.006, z_fb1 + 0.036, 6, "Plinth_Dark", "Plinth_Mid", phase=rot_z, cap_top=True, cap_bottom=True, mat_bottom="Plinth_Dark")
    mb_ring_prism(mb, x, y, 0.062, 0.024, z_fb1 + 0.036, z_fb1 + 0.066, 6, "Plinth_Mid", "Plinth_Light", phase=rot_z, cap_top=True)
    mb_gem(mb, (x, y, z_fb1 + 0.080), (0.016, 0.016, 0.020), "Plinth_Light")
    obj = mb.build(name, coll, parent=root)
    return obj, (x, y, (z_fb0 + z_fb1) * 0.5 + 0.010), (z_fb0, z_fb1)


# ===========================================================================
# PART 2c: moon gate wall
# ===========================================================================
def build_moon_gate(coll, root, guides):
    # ---- closed manifold wall blank (whitewashed plaster)
    mb = MB()
    mb_box(mb, ((WALL_X0 + WALL_X1) * 0.5, (WALL_Y0 + WALL_Y1) * 0.5, (WALL_Z0 + WALL_Z1) * 0.5),
           (WALL_X1 - WALL_X0, WALL_Y1 - WALL_Y0, WALL_Z1 - WALL_Z0), "Plaster_White")
    wall = mb.build("MoonGate_Wall", coll, parent=root)
    # White must be material slot 0: the Exact Boolean gives the cutter's faces the
    # wall's first slot, so the 64-gon hole barrel comes out whitewashed too.
    wall.data.materials.append(MAT["Plaster_Shade"])
    for poly in wall.data.polygons:
        if abs(poly.normal.z) > 0.9:      # hidden top (under coping) and bottom (under plinth)
            poly.material_index = 1

    # ---- cutter: 64-sided cylinder along Y, hidden in Guides
    mbc = MB()
    sides = 64
    y0, y1 = WALL_Y0 - 0.06, WALL_Y1 + 0.06
    lo = [mbc.add((MOON_X + MOON_R * math.cos(TAU * k / sides), y0, MOON_Z + MOON_R * math.sin(TAU * k / sides))) for k in range(sides)]
    hi = [mbc.add((MOON_X + MOON_R * math.cos(TAU * k / sides), y1, MOON_Z + MOON_R * math.sin(TAU * k / sides))) for k in range(sides)]
    for k in range(sides):
        k2 = (k + 1) % sides
        mbc.face((lo[k], lo[k2], hi[k2], hi[k]), "Scatter_Guide")
    c0 = mbc.add((MOON_X, y0, MOON_Z))
    c1 = mbc.add((MOON_X, y1, MOON_Z))
    for k in range(sides):
        k2 = (k + 1) % sides
        mbc.face((c0, lo[k2], lo[k]), "Scatter_Guide")
        mbc.face((c1, hi[k], hi[k2]), "Scatter_Guide")
    cutter = mbc.build("MoonGate_Cutter", guides, quiet=True)
    cutter["role"] = "boolean_cutter"
    print(f"  built MoonGate_Cutter: {len(mbc.v)} verts, {mbc.tri_count()} tris (hidden in Guides)")

    mod = wall.modifiers.new("Moon Gate Cut (Exact Boolean)", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.operand_type = "OBJECT"
    mod.object = cutter

    # ---- grey stone trim ring framing the opening (separate object, hole stays open)
    mb = MB()
    segs = 36
    r_in, r_out = MOON_R + 0.004, MOON_R + 0.048
    ya, yb = WALL_Y0 - 0.020, WALL_Y1 + 0.020
    ring_a, ring_b, ring_c, ring_d = [], [], [], []
    for k in range(segs):
        a = TAU * k / segs
        ca, sa = math.cos(a), math.sin(a)
        ring_a.append(mb.add((MOON_X + r_in * ca, ya, MOON_Z + r_in * sa)))
        ring_b.append(mb.add((MOON_X + r_out * ca, ya, MOON_Z + r_out * sa)))
        ring_c.append(mb.add((MOON_X + r_out * ca, yb, MOON_Z + r_out * sa)))
        ring_d.append(mb.add((MOON_X + r_in * ca, yb, MOON_Z + r_in * sa)))
    for k in range(segs):
        k2 = (k + 1) % segs
        mb.face((ring_a[k], ring_b[k], ring_b[k2], ring_a[k2]), "Gate_Trim_A")   # front face (-y)
        mb.face((ring_b[k], ring_c[k], ring_c[k2], ring_b[k2]), "Gate_Trim_B")   # outer rim
        mb.face((ring_c[k], ring_d[k], ring_d[k2], ring_c[k2]), "Gate_Trim_A")   # back face
        mb.face((ring_d[k], ring_a[k], ring_a[k2], ring_d[k2]), "Gate_Trim_C")   # inner rim
    # keystone accents at the four cardinal points
    for ang, lab in ((RAD(90), "top"), (RAD(0), "right"), (RAD(180), "left")):
        cx = MOON_X + (MOON_R + 0.055) * math.cos(ang)
        cz = MOON_Z + (MOON_R + 0.055) * math.sin(ang)
        mb_box(mb, (cx, (ya + yb) * 0.5, cz), (0.060, (yb - ya) + 0.022, 0.060), "Gate_Trim_C",
               rot_z=0.0, M=Matrix.Translation((cx, 0, cz)) @ Matrix.Rotation(ang, 4, "Y") @ Matrix.Translation((-cx, 0, -cz)))
    trim = mb.build("MoonGate_Trim", coll, parent=root, recalc=True)

    # ---- base plinth bar at the foot of the wall
    mb = MB()
    mb_box(mb, ((WALL_X0 + WALL_X1) * 0.5, (WALL_Y0 + WALL_Y1) * 0.5, 0.094), (WALL_X1 - WALL_X0 + 0.08, 0.176, 0.062),
           "Kerb_Dark", top_mat="Kerb_Stone", side_mat="Kerb_Dark", bottom_mat="Kerb_Dark")
    plinth = mb.build("Wall_Plinth", coll, parent=root)

    # ---- grey clay-tile coping: slab, two slopes, ridge with upturned ends, 2 x 26 barrel ribs
    mb = MB()
    cx = (WALL_X0 + WALL_X1) * 0.5
    L = (WALL_X1 - WALL_X0) + 0.08
    cy = (WALL_Y0 + WALL_Y1) * 0.5
    z_slab0, z_slab1 = WALL_Z1, WALL_Z1 + 0.028
    hw = 0.112           # half width of coping slab
    ridge_z = z_slab1 + 0.062
    eave_z = z_slab1 + 0.004
    # slab
    mb_box(mb, (cx, cy, (z_slab0 + z_slab1) * 0.5), (L, hw * 2, z_slab1 - z_slab0), "Tile_Dark",
           top_mat="Tile_Mid", bottom_mat="Tile_Dark", side_mat="Tile_Dark")
    # two sloped roof planes with thickness (prism cross-section)
    for sgn in (-1.0, 1.0):
        ye = cy + sgn * (hw + 0.014)
        e0 = mb.add((cx - L / 2, cy, ridge_z - 0.004)); e1 = mb.add((cx + L / 2, cy, ridge_z - 0.004))
        f0 = mb.add((cx - L / 2, ye, eave_z)); f1 = mb.add((cx + L / 2, ye, eave_z))
        g0 = mb.add((cx - L / 2, ye, eave_z - 0.014)); g1 = mb.add((cx + L / 2, ye, eave_z - 0.014))
        h0 = mb.add((cx - L / 2, cy, ridge_z - 0.020)); h1 = mb.add((cx + L / 2, cy, ridge_z - 0.020))
        if sgn < 0:
            mb.face((e0, e1, f1, f0), "Tile_Mid")
            mb.face((f0, f1, g1, g0), "Tile_Light")
            mb.face((g0, g1, h1, h0), "Tile_Dark")
        else:
            mb.face((e1, e0, f0, f1), "Tile_Mid")
            mb.face((f1, f0, g0, g1), "Tile_Light")
            mb.face((g1, g0, h0, h1), "Tile_Dark")
        for yy in (-L / 2, L / 2):
            pass
    # end caps of the roof slope prism
    for x_end, flip in ((cx - L / 2, False), (cx + L / 2, True)):
        for sgn in (-1.0, 1.0):
            ye = cy + sgn * (hw + 0.014)
            p1 = mb.add((x_end, cy, ridge_z - 0.004)); p2 = mb.add((x_end, ye, eave_z))
            p3 = mb.add((x_end, ye, eave_z - 0.014)); p4 = mb.add((x_end, cy, ridge_z - 0.020))
            mb.face((p1, p2, p3, p4) if flip else (p4, p3, p2, p1), "Tile_Dark")
    # barrel ribs down both slopes
    n_ribs = 26
    for sgn in (-1.0, 1.0):
        for r in range(n_ribs):
            xr = cx - L / 2 + 0.045 + (L - 0.09) * r / (n_ribs - 1)
            wr = 0.027
            # cross-section: 3 arc points across the rib, from ridge to eave
            pts = []
            for (yy0, zz0) in ((0.026, ridge_z - 0.014), (hw * 0.55, (ridge_z + eave_z) * 0.5 - 0.004), (hw + 0.016, eave_z + 0.010)):
                row = []
                for t in (-1.0, 0.0, 1.0):
                    xx = xr + t * wr * 0.5
                    zz = zz0 + (0.010 if t == 0.0 else 0.0) + (0.004 if t == 0.0 and yy0 > hw else 0.0)
                    row.append(mb.add((xx, cy + sgn * yy0, zz)))
                pts.append(row)
            for a, b in zip(pts[:-1], pts[1:]):
                mb.face((a[0], a[1], b[1]), "Tile_Mid" if r % 2 else "Tile_Dark")
                mb.face((a[1], a[2], b[2]), "Tile_Light" if r % 2 else "Tile_Mid")
                # back face of the half tube (seen from the end)
                mb.face((a[1], a[0], b[0]), "Tile_Dark")
                mb.face((a[2], a[1], b[1]), "Tile_Dark")
            for row, idx in ((pts[0], 0), (pts[-1], 1)):
                mb.face((row[0], row[1], row[2]), "Tile_Mid")
    # ridge bar with upturned ends (6-sided tube)
    xs = [-L / 2 - 0.035, -L / 2 + 0.020, -L / 4, 0.0, L / 4, L / 2 - 0.020, L / 2 + 0.035]
    zr = [ridge_z + 0.104, ridge_z + 0.068, ridge_z + 0.050, ridge_z + 0.048, ridge_z + 0.050, ridge_z + 0.068, ridge_z + 0.104]
    rr = [0.013, 0.028, 0.043, 0.046, 0.043, 0.028, 0.013]
    mb_tube(mb, [(cx + xx, cy, zz) for xx, zz in zip(xs, zr)], rr, 6, "Tile_Ridge", phase=RAD(30))
    coping = mb.build("MoonGate_Coping", coll, parent=root, recalc=True)
    return {"wall": wall, "cutter": cutter, "trim": trim, "coping": coping, "plinth": plinth, "boolean": mod}


# ===========================================================================
# PART 2d: zigzag bridge
# ===========================================================================
def seg_frame(k):
    a = BRIDGE["points"][k]
    b = BRIDGE["points"][k + 1]
    hd = BRIDGE["headings"][k]
    return a, b, hd


def build_bridge(coll, root):
    L = BRIDGE["seg_len"]
    W = BRIDGE_W
    C = BRIDGE_CHAMFER
    zt, zb = BRIDGE_Z_TOP, BRIDGE_Z_BOT
    segs = []
    for k in range(9):
        a, b, hd = seg_frame(k)
        ca, sa = math.cos(hd), math.sin(hd)

        def P(lx, ly, z):
            return (a[0] + lx * ca - ly * sa, a[1] + lx * sa + ly * ca, z)

        mb = MB()
        hw = W * 0.5

        def octagon(inset, z):
            # chamfered rectangle corners, CCW seen from above
            pts = [(inset + C, -hw + inset), (L - inset - C, -hw + inset), (L - inset, -hw + inset + C), (L - inset, hw - inset - C),
                   (L - inset - C, hw - inset), (inset + C, hw - inset), (inset, hw - inset - C), (inset, -hw + inset + C)]
            return [mb.add(P(x, y, z)) for x, y in pts]

        r_bot = octagon(0.0, zb)
        r_mid = octagon(0.0, zt - 0.009)
        r_top = octagon(0.007, zt)
        top_mat = "Bridge_Top_A" if k % 2 == 0 else "Bridge_Top_B"
        # bottom
        mb.face(tuple(reversed(r_bot)), "Bridge_Side_Dark")
        for ring_a, ring_b, mat in ((r_bot, r_mid, "Bridge_Side"), (r_mid, r_top, "Bridge_Bevel")):
            for j in range(8):
                j2 = (j + 1) % 8
                mb.face((ring_a[j], ring_a[j2], ring_b[j2], ring_b[j]), mat)
        mb.face(tuple(r_top), top_mat)
        # low kerbs along both long edges
        for sgn in (-1.0, 1.0):
            yk = sgn * (hw - 0.010)
            x0k, x1k = 0.026, L - 0.026
            ctr = P((x0k + x1k) * 0.5, yk, zt + 0.006)
            mb_box(mb, ctr, (x1k - x0k, 0.014, 0.014), "Bridge_Kerb", rot_z=hd, top_mat="Kerb_Light",
                   bottom_mat="Bridge_Bevel", skip_bottom=True)
        # pale paving runner down the middle
        ctr = P(L * 0.5, 0.0, zt + 0.0015)
        mb_box(mb, ctr, (L - 0.07, 0.030, 0.005), "Bridge_Runner", rot_z=hd, top_mat="Bridge_Runner",
               side_mat="Bridge_Bevel", skip_bottom=True)
        obj = mb.build(f"Bridge_Seg_{k + 1}", coll, parent=root, recalc=False)
        segs.append(obj)

    # joint pads on the eight turns (bisector orientation)
    joints = []
    for k in range(1, 9):
        px, py = BRIDGE["points"][k]
        bis = 0.5 * (BRIDGE["headings"][k - 1] + BRIDGE["headings"][k]) + (math.pi if k % 2 == 0 else 0.0)
        # bisector of the two outgoing directions: average of (hd_{k-1}, hd_k) for the miter
        bis = 0.5 * (BRIDGE["headings"][k - 1] + BRIDGE["headings"][k])
        cb, sb = math.cos(bis), math.sin(bis)
        mb = MB()
        half, ch = 0.054, 0.013
        z0, z1 = 0.112, 0.1452
        ring_lo = [(half, -half + ch), (half - ch, -half), (-half + ch, -half), (-half, -half + ch), (-half, half - ch),
                   (-half + ch, half), (half - ch, half), (half, half - ch)]
        lo = [mb.add((px + x * cb - y * sb, py + x * sb + y * cb, z0)) for x, y in ring_lo]
        hi = [mb.add((px + x * cb - y * sb, py + x * sb + y * cb, z1)) for x, y in ring_lo]
        for j in range(8):
            j2 = (j + 1) % 8
            mb.face((lo[j], lo[j2], hi[j2], hi[j]), "Bridge_Kerb")
        mb.face(tuple(hi), "Bridge_Top_B")
        mb.face(tuple(reversed(lo)), "Bridge_Side_Dark")
        joints.append(mb.build(f"Bridge_Joint_{k}", coll, parent=root, recalc=False))

    # piers under the eight joints plus the bank abutment
    piers = []
    for k in range(8):
        px, py = BRIDGE["points"][k + 1]
        bis = 0.5 * (BRIDGE["headings"][k] + BRIDGE["headings"][k + 1])
        mb = MB()
        rings = [(0.118, 0.050, "Bridge_Pier_Moss"), (0.090, 0.061, "Bridge_Pier"), (0.066, 0.112, "Bridge_Pier")]
        ids = []
        for r, z, _m in rings:
            ring = []
            for j in range(4):
                a = bis + RAD(45) + RAD(90) * j
                ring.append(mb.add((px + r * math.cos(a), py + r * math.sin(a), z)))
            ids.append(ring)
        for (r0, z0, m0), ring_a, ring_b in zip(rings[:-1], ids[:-1], ids[1:]):
            for j in range(4):
                j2 = (j + 1) % 4
                mb.face((ring_a[j], ring_a[j2], ring_b[j2], ring_b[j]), m0)
        mb.face(tuple(ids[-1]), "Bridge_Pier")
        mb.face(tuple(reversed(ids[0])), "Bridge_Pier_Moss")
        piers.append(mb.build(f"Bridge_Pier_{k + 1}", coll, parent=root, recalc=False))
    # abutment block at the bank start
    mb = MB()
    a0, _b0, hd0 = seg_frame(0)
    mb_box(mb, (a0[0] - 0.035 * math.cos(hd0), a0[1] - 0.035 * math.sin(hd0), 0.070), (0.150, 0.150, 0.070), "Bridge_Pier",
           rot_z=hd0, top_mat="Bridge_Kerb", side_mat="Bridge_Pier", bottom_mat="Bridge_Pier_Moss")
    abut = mb.build("Bridge_Abutment", coll, parent=root, recalc=False)
    return segs, joints, piers, abut


# ===========================================================================
# PART 2e: hexagonal double-eaved pavilion
# ===========================================================================
def pav_corner(k, radius):
    a = PAV_PHI0 + TAU * k / 6
    return (PAV_C[0] + radius * math.cos(a), PAV_C[1] + radius * math.sin(a), a)


def add_hex_roof(mb, R, z_eave, lift, rings, band_mats, *, segs=4, pow_corner=2.4, pow_lift=2.3,
                 fascia=0.026, soffit_in=0.58, soffit_drop=0.040, soffit_mat="Roof_Soffit",
                 fascia_mat="Roof_Fascia", cap_mat="Roof_Mid", ridge_mat="Gold_Bright",
                 ridge_r=(0.016, 0.014, 0.012, 0.010, 0.008), tip_out=1.06, tip_up=0.022):
    cx, cy = PAV_C
    corners = [Vector((cx + R * math.cos(PAV_PHI0 + TAU * j / 6), cy + R * math.sin(PAV_PHI0 + TAU * j / 6), 0.0)) for j in range(6)]
    P = 6 * segs

    def ring(f, dz, extra_lift_scale=1.0, lift_pow=pow_lift, z_off=0.0, scale_r=1.0):
        ids = []
        for side in range(6):
            v0, v1 = corners[side], corners[(side + 1) % 6]
            for t in range(segs):
                u = t / segs
                px = v0.x + (v1.x - v0.x) * u
                py = v0.y + (v1.y - v0.y) * u
                cf = abs(2.0 * u - 1.0) ** pow_corner
                pz = z_eave + dz + extra_lift_scale * lift * (f ** lift_pow) * cf + z_off
                ids.append(mb.add((cx + (px - cx) * f * scale_r, cy + (py - cy) * f * scale_r, pz)))
        return ids

    ring_ids = [ring(f, dz) for f, dz in rings]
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

    def dz_at(f):
        for k in range(len(rings) - 1):
            f0, d0 = rings[k]
            f1, d1 = rings[k + 1]
            if f1 <= f <= f0:
                t = (f0 - f) / (f0 - f1)
                return d0 + (d1 - d0) * t
        return rings[-1][1]

    # soffit underside, tucked up inside the shell, closed with a dark inner cap
    sof = ring(soffit_in, dz_at(soffit_in), extra_lift_scale=0.35, z_off=-soffit_drop)
    for j in range(P):
        j2 = (j + 1) % P
        mb.face((fas[j], fas[j2], sof[j2], sof[j]), soffit_mat)
    ctr = mb.add((cx, cy, z_eave + dz_at(soffit_in) - soffit_drop))
    for j in range(P):
        mb.face((ctr, sof[(j + 1) % P], sof[j]), soffit_mat)
    # top cap fan
    top = ring_ids[-1]
    dz_top = rings[-1][1]
    ctop = mb.add((cx, cy, z_eave + dz_top + lift * (rings[-1][0] ** pow_lift)))
    for j in range(P):
        mb.face((ctop, top[j], top[(j + 1) % P]), cap_mat)
    # gold hip ridges with upturned tips
    for j in range(6):
        a = PAV_PHI0 + TAU * j / 6
        ca, sa = math.cos(a), math.sin(a)
        pts, radii = [], []
        for ri, (f, dz) in enumerate(rings):
            out = tip_out if ri == 0 else 1.0
            up = tip_up if ri == 0 else 0.006
            pts.append((cx + R * f * out * ca, cy + R * f * out * sa, z_eave + dz + lift * (f ** pow_lift) + up))
            radii.append(ridge_r[min(ri, len(ridge_r) - 1)] * (1.10 if ri == 0 else 1.0))
        mb_tube(mb, pts, radii, 4, ridge_mat, cap_start=True, cap_end=True, phase=RAD(45))
    return ring_ids


def build_pavilion(coll, root):
    cx, cy = PAV_C
    # ---------------- base: two hexagonal plinth tiers, landing step, stone balustrade, table + censer
    mb = MB()
    mb_ring_prism(mb, cx, cy, PAV_R_PLINTH, PAV_R_PLINTH, PAV_Z_PLINTH0, PAV_Z_PLINTH1, 6, "Plinth_Dark", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, PAV_R_PLINTH, PAV_R_PLINTH, PAV_Z_PLINTH1, PAV_Z_PLINTH1, 6, "Plinth_Dark", None, phase=PAV_PHI0, cap_top=False)
    # lower tier top ring (annulus) + upper tier
    lo_top_in = [mb.add((cx + PAV_R_PLINTH_UP * math.cos(PAV_PHI0 + TAU * k / 6), cy + PAV_R_PLINTH_UP * math.sin(PAV_PHI0 + TAU * k / 6), PAV_Z_PLINTH1)) for k in range(6)]
    lo_top_out = [mb.add((cx + PAV_R_PLINTH * math.cos(PAV_PHI0 + TAU * k / 6), cy + PAV_R_PLINTH * math.sin(PAV_PHI0 + TAU * k / 6), PAV_Z_PLINTH1)) for k in range(6)]
    for k in range(6):
        k2 = (k + 1) % 6
        mb.face((lo_top_in[k], lo_top_out[k], lo_top_out[k2], lo_top_in[k2]), "Plinth_Mid")
    # upper tier sides
    up_lo = lo_top_in
    up_hi = [mb.add((cx + PAV_R_PLINTH_UP * math.cos(PAV_PHI0 + TAU * k / 6), cy + PAV_R_PLINTH_UP * math.sin(PAV_PHI0 + TAU * k / 6), PAV_Z_FLOOR)) for k in range(6)]
    for k in range(6):
        k2 = (k + 1) % 6
        mb.face((up_lo[k], up_lo[k2], up_hi[k2], up_hi[k]), "Plinth_Mid")
    # top surface with inset floor border
    r_fl = 0.335
    fl = [mb.add((cx + r_fl * math.cos(PAV_PHI0 + TAU * k / 6), cy + r_fl * math.sin(PAV_PHI0 + TAU * k / 6), PAV_Z_FLOOR)) for k in range(6)]
    cc = mb.add((cx, cy, PAV_Z_FLOOR))
    for k in range(6):
        k2 = (k + 1) % 6
        mb.face((up_hi[k], up_hi[k2], fl[k2], fl[k]), "Plinth_Top")
        mb.face((cc, fl[k], fl[k2]), "Plinth_Light")
    # landing step on the approach side, top flush with the bridge slabs
    an = BRIDGE["approach_normal"]
    ap = PAV_R_PLINTH * math.cos(RAD(30))
    sx, sy = cx + (ap + 0.036) * math.cos(an), cy + (ap + 0.036) * math.sin(an)
    mb_box(mb, (sx, sy, (0.100 + 0.150) * 0.5), (0.230, 0.090, 0.050), "Plinth_Dark", rot_z=an + RAD(90),
           top_mat="Plinth_Top", side_mat="Plinth_Mid", bottom_mat="Plinth_Dark")
    # stone balustrade on the five non-approach sides
    apothem_col = PAV_COL_R * math.cos(RAD(30))
    for k in range(6):
        psi = PAV_PHI0 + RAD(30) + TAU * k / 6
        if abs(((psi - an + math.pi) % TAU) - math.pi) < RAD(10):
            continue
        r_rail = apothem_col - 0.012
        rx_, ry_ = cx + r_rail * math.cos(psi), cy + r_rail * math.sin(psi)
        rot = psi + RAD(90)
        side_len = 2 * PAV_COL_R * math.sin(RAD(30)) - 0.056
        mb_box(mb, (rx_, ry_, PAV_Z_FLOOR + 0.128), (side_len, 0.030, 0.026), "Plinth_Light", rot_z=rot,
               top_mat="Plinth_Top", side_mat="Plinth_Mid", bottom_mat="Plinth_Mid")
        mb_box(mb, (rx_, ry_, PAV_Z_FLOOR + 0.022), (side_len, 0.034, 0.026), "Plinth_Mid", rot_z=rot,
               top_mat="Plinth_Mid", side_mat="Plinth_Dark", bottom_mat="Plinth_Dark")
        for t in (-0.34, 0.0, 0.34):
            bx_ = rx_ + t * side_len * math.cos(rot)
            by_ = ry_ + t * side_len * math.sin(rot)
            mb_box(mb, (bx_, by_, PAV_Z_FLOOR + 0.070), (0.030, 0.030, 0.104), "Plinth_Light", rot_z=rot,
                   top_mat="Plinth_Top", side_mat="Plinth_Mid", bottom_mat="Plinth_Mid")
    # interior stone table and gold censer
    mb_ring_prism(mb, cx, cy, 0.050, 0.036, PAV_Z_FLOOR, PAV_Z_FLOOR + 0.052, 6, "Plinth_Mid", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, 0.040, 0.088, PAV_Z_FLOOR + 0.052, PAV_Z_FLOOR + 0.070, 6, "Plinth_Light", "Plinth_Top", phase=PAV_PHI0, cap_top=True)
    mb_ring_prism(mb, cx, cy, 0.026, 0.040, PAV_Z_FLOOR + 0.072, PAV_Z_FLOOR + 0.104, 6, "Gold_Warm", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, 0.040, 0.026, PAV_Z_FLOOR + 0.104, PAV_Z_FLOOR + 0.118, 6, "Gold_Deep", "Gold_Bright", phase=PAV_PHI0, cap_top=True)
    mb_gem(mb, (cx, cy, PAV_Z_FLOOR + 0.134), (0.013, 0.013, 0.016), "Gold_Bright")
    base = mb.build("Pavilion_Base", coll, parent=root, recalc=True)

    # ---------------- six vermilion columns
    mb = MB()
    for k in range(6):
        px, py, a = pav_corner(k, PAV_COL_R)
        mb_ring_prism(mb, px, py, 0.038, 0.034, PAV_Z_FLOOR - 0.004, PAV_Z_FLOOR + 0.034, 8, "Plinth_Light", "Plinth_Top", phase=0.393, cap_top=True)
        mb_ring_prism(mb, px, py, 0.027, 0.024, PAV_Z_FLOOR + 0.032, 0.688, 8, "Vermilion", None, phase=0.393, cap_top=False)
        mb_ring_prism(mb, px, py, 0.030, 0.030, 0.660, 0.684, 8, "Gold_Warm", None, phase=0.393, cap_top=False)
        mb_box(mb, (px, py, 0.712), (0.082, 0.082, 0.050), "Vermilion_Deep", rot_z=a, top_mat="Wood_Dark", side_mat="Vermilion_Deep", bottom_mat="Vermilion_Dark")
    cols = mb.build("Pavilion_Columns", coll, parent=root, recalc=True)

    # ---------------- ring beams, tie beams, brackets, ceiling
    mb = MB()
    side_len = 2 * PAV_COL_R * math.sin(RAD(30))
    for k in range(6):
        psi = PAV_PHI0 + RAD(30) + TAU * k / 6
        apothem = PAV_COL_R * math.cos(RAD(30))
        bx_, by_ = cx + apothem * math.cos(psi), cy + apothem * math.sin(psi)
        rot = psi + RAD(90)
        mb_box(mb, (bx_, by_, 0.712), (side_len + 0.030, 0.030, 0.046), "Wood_Red", rot_z=rot,
               top_mat="Wood_Dark", side_mat="Wood_Red", bottom_mat="Vermilion_Dark")
        mb_box(mb, (bx_, by_, 0.700), (side_len + 0.012, 0.036, 0.010), "Gold_Warm", rot_z=rot,
               top_mat="Gold_Bright", side_mat="Gold_Warm", bottom_mat="Gold_Deep")
        mb_box(mb, (bx_, by_, 0.626), (side_len + 0.010, 0.024, 0.028), "Wood_Dark", rot_z=rot,
               top_mat="Wood_Mid", side_mat="Wood_Dark", bottom_mat="Wood_Dark")
        # hanging fretwork bracket at each end of every side
        for sgn in (-1.0, 1.0):
            ax_ = bx_ + sgn * (side_len * 0.5 - 0.030) * math.cos(rot)
            ay_ = by_ + sgn * (side_len * 0.5 - 0.030) * math.sin(rot)
            mb_box(mb, (ax_, ay_, 0.676 - 0.012), (0.060, 0.022, 0.030), "Gold_Deep", rot_z=rot,
                   top_mat="Gold_Warm", side_mat="Gold_Deep", bottom_mat="Gold_Deep")
            mb_box(mb, (ax_ + sgn * 0.022 * math.cos(rot), ay_ + sgn * 0.022 * math.sin(rot), 0.690), (0.026, 0.022, 0.060), "Gold_Warm", rot_z=rot,
                   top_mat="Gold_Bright", side_mat="Gold_Warm", bottom_mat="Gold_Deep")
        # mid-side bracket stack
        mb_box(mb, (bx_, by_, 0.745), (0.086, 0.036, 0.026), "Vermilion_Deep", rot_z=rot,
               top_mat="Gold_Warm", side_mat="Vermilion_Deep", bottom_mat="Vermilion_Dark")
        mb_box(mb, (bx_, by_, 0.766), (0.052, 0.056, 0.022), "Vermilion_Dark", rot_z=rot,
               top_mat="Gold_Deep", side_mat="Vermilion_Dark", bottom_mat="Vermilion_Dark")
    for k in range(6):
        px, py, a = pav_corner(k, PAV_COL_R)
        mb_box(mb, (px, py, 0.746), (0.118, 0.044, 0.028), "Vermilion_Deep", rot_z=a + RAD(90),
               top_mat="Gold_Warm", side_mat="Vermilion_Deep", bottom_mat="Vermilion_Dark")
        mb_box(mb, (px, py, 0.768), (0.060, 0.070, 0.024), "Vermilion_Dark", rot_z=a + RAD(90),
               top_mat="Gold_Deep", side_mat="Vermilion_Dark", bottom_mat="Vermilion_Dark")
    # dark ceiling plate closing the top of the interior
    ceil_ids = [mb.add((cx + 0.245 * math.cos(PAV_PHI0 + TAU * k / 6), cy + 0.245 * math.sin(PAV_PHI0 + TAU * k / 6), 0.738)) for k in range(6)]
    cc = mb.add((cx, cy, 0.742))
    for k in range(6):
        mb.face((cc, ceil_ids[(k + 1) % 6], ceil_ids[k]), "Wood_Dark")
    beams = mb.build("Pavilion_Beams", coll, parent=root, recalc=True)

    # ---------------- clerestory drum between the two roofs
    mb = MB()
    mb_ring_prism(mb, cx, cy, 0.146, 0.158, 0.905, 1.086, 6, "Vermilion_Dark", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, 0.172, 0.172, 0.958, 0.982, 6, "Wood_Dark", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, 0.166, 0.174, 0.904, 0.926, 6, "Gold_Warm", None, phase=PAV_PHI0, cap_top=False)
    mb_ring_prism(mb, cx, cy, 0.164, 0.174, 1.050, 1.080, 6, "Gold_Deep", None, phase=PAV_PHI0, cap_top=False)
    for k in range(6):
        px, py, a = pav_corner(k, 0.153)
        mb_box(mb, (px, py, 0.996), (0.026, 0.026, 0.180), "Wood_Dark", rot_z=a)
        mb_box(mb, (px, py, 0.994), (0.046, 0.046, 0.022), "Gold_Warm", rot_z=a)
    drum = mb.build("Pavilion_Drum", coll, parent=root, recalc=True)

    # ---------------- lower roof tier
    mb = MB()
    rings_lo = [(1.0, 0.0), (0.86, 0.050), (0.69, 0.090), (0.49, 0.118), (0.27, 0.134)]
    add_hex_roof(mb, 0.530, 0.800, 0.066, rings_lo,
                 ["Roof_Eave", "Roof_Mid", "Roof_Jade", "Roof_Light"], segs=4,
                 fascia=0.028, soffit_in=0.58, soffit_drop=0.044, cap_mat="Roof_Mid",
                 ridge_r=(0.015, 0.013, 0.011, 0.010, 0.008), tip_out=1.045, tip_up=0.024)
    roof_lo = mb.build("Pavilion_Roof_Lower", coll, parent=root, recalc=True)

    # ---------------- upper roof tier
    mb = MB()
    rings_up = [(1.0, 0.0), (0.85, 0.040), (0.66, 0.074), (0.44, 0.098), (0.20, 0.112)]
    add_hex_roof(mb, 0.335, 1.086, 0.052, rings_up,
                 ["Roof_Eave", "Roof_Mid", "Roof_Jade", "Roof_Light"], segs=4,
                 fascia=0.022, soffit_in=0.55, soffit_drop=0.034, cap_mat="Roof_Mid",
                 ridge_r=(0.013, 0.011, 0.009, 0.008, 0.007), tip_out=1.075, tip_up=0.022)
    roof_up = mb.build("Pavilion_Roof_Upper", coll, parent=root, recalc=True)

    # ---------------- gold finial
    mb = MB()
    mb_ring_prism(mb, cx, cy, 0.062, 0.046, 1.196, 1.214, 8, "Gold_Deep", "Gold_Warm", phase=0.3, cap_top=True)
    mb_ring_prism(mb, cx, cy, 0.046, 0.030, 1.214, 1.232, 8, "Gold_Warm", "Gold_Bright", phase=0.3, cap_top=True)
    mb_ring_prism(mb, cx, cy, 0.018, 0.018, 1.226, 1.246, 8, "Gold_Warm", None, phase=0.3, cap_top=False)
    mb_gem(mb, (cx, cy, 1.262), (0.034, 0.034, 0.034), "Gold_Bright", mat_top="Gold_Bright", mat_bot="Gold_Warm")
    mb_ring_prism(mb, cx, cy, 0.022, 0.012, 1.286, 1.304, 6, "Gold_Warm", "Gold_Bright", phase=0.0, cap_top=True)
    mb_ring_prism(mb, cx, cy, 0.012, 0.002, 1.304, 1.335, 6, "Gold_Bright", "Gold_Bright", phase=0.0, cap_top=True)
    finial = mb.build("Pavilion_Finial", coll, parent=root, recalc=True)
    return {"base": base, "columns": cols, "beams": beams, "drum": drum, "roof_lower": roof_lo,
            "roof_upper": roof_up, "finial": finial}


# ===========================================================================
# PART 2f: trees, bamboo
# ===========================================================================
def build_willow(coll, root):
    rng = random.Random(7101)
    mb = MB()
    base = Vector((-0.875, 0.875, 0.070))
    pts = [base, Vector((-0.865, 0.872, 0.42)), Vector((-0.83, 0.868, 0.78)), Vector((-0.78, 0.858, 1.04)), Vector((-0.72, 0.845, 1.20))]
    mb_tube(mb, pts, [0.060, 0.050, 0.040, 0.030, 0.018], 6, "Bark_Dark", phase=0.3)
    # two limbs arching over the wall
    limb1 = [Vector((-0.79, 0.86, 1.02)), Vector((-0.92, 0.82, 1.20)), Vector((-1.02, 0.79, 1.28)), Vector((-1.08, 0.77, 1.28))]
    limb2 = [Vector((-0.76, 0.86, 1.08)), Vector((-0.66, 0.83, 1.24)), Vector((-0.58, 0.80, 1.30)), Vector((-0.52, 0.78, 1.29))]
    limb3 = [Vector((-0.80, 0.86, 0.98)), Vector((-0.72, 0.84, 1.14)), Vector((-0.64, 0.80, 1.22))]
    mb_tube(mb, limb1, [0.024, 0.018, 0.012, 0.006], 5, "Bark_Mid", phase=0.1)
    mb_tube(mb, limb2, [0.024, 0.017, 0.011, 0.006], 5, "Bark_Mid", phase=0.5)
    mb_tube(mb, limb3, [0.018, 0.012, 0.006], 5, "Bark_Dark", phase=0.9)
    # faceted foliage clusters along the limbs
    clusters = [(-1.04, 0.78, 1.30, 0.15, 0.13, 0.10, "Willow_B"), (-0.94, 0.80, 1.25, 0.14, 0.13, 0.11, "Willow_A"),
                (-0.84, 0.82, 1.26, 0.15, 0.14, 0.12, "Willow_C"), (-0.72, 0.82, 1.29, 0.15, 0.13, 0.11, "Willow_B"),
                (-0.60, 0.80, 1.31, 0.14, 0.12, 0.10, "Willow_A"), (-0.52, 0.79, 1.26, 0.11, 0.10, 0.09, "Willow_B"),
                (-0.88, 0.79, 1.17, 0.12, 0.10, 0.10, "Willow_A"), (-0.65, 0.80, 1.20, 0.12, 0.10, 0.09, "Willow_C")]
    for (x, y, z, rx, ry, rz, m) in clusters:
        mb_blob(mb, (x, y, z), (rx, ry, rz), m, subdiv=1, rng=rng, jitter=0.16, rot=(rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, 3)))
    # draping leaf strands (4-quad ribbons) hanging from the canopy
    strands = [(-1.08, 0.785, 1.25, 0.86, 0.030, "Willow_A"), (-1.02, 0.735, 1.28, 0.90, 0.034, "Willow_B"),
               (-0.97, 0.790, 1.22, 0.80, 0.028, "Willow_C"), (-0.91, 0.725, 1.24, 0.92, 0.032, "Willow_B"),
               (-0.86, 0.765, 1.25, 0.82, 0.030, "Willow_A"), (-0.81, 0.720, 1.26, 0.93, 0.034, "Willow_C"),
               (-0.76, 0.755, 1.27, 0.84, 0.030, "Willow_B"), (-0.71, 0.735, 1.27, 0.90, 0.032, "Willow_A"),
               (-0.66, 0.760, 1.27, 0.83, 0.030, "Willow_B"), (-0.61, 0.735, 1.27, 0.88, 0.030, "Willow_C"),
               (-0.56, 0.755, 1.25, 0.80, 0.028, "Willow_A"), (-1.06, 0.745, 1.27, 0.74, 0.026, "Willow_B")]
    for (x, y, z, z_bot, w, m) in strands:
        prev = None
        for s in range(5):
            t = s / 4.0
            zz = z + (z_bot - z) * t
            sway = 0.030 * math.sin(t * 3.6 + x * 20.0)
            ww = w * 0.72 * (1.0 - 0.62 * t)
            l = mb.add((x - ww + sway * 0.6, y + 0.004 * s, zz))
            r = mb.add((x + ww + sway * 0.6, y + 0.012 + 0.004 * s, zz))
            if prev is not None:
                mm = m if s % 2 else ("Willow_B" if m == "Willow_A" else m)
                mb.face((prev[0], prev[1], r), mm)
                mb.face((prev[0], r, l), mm)
            prev = (l, r)
    obj = mb.build("Tree_Willow", coll, parent=root, recalc=False)
    return obj


def build_peach(coll, root):
    rng = random.Random(7102)
    mb = MB()
    base = Vector((-0.38, 0.875, 0.070))
    pts = [base, Vector((-0.375, 0.872, 0.42)), Vector((-0.36, 0.868, 0.78)), Vector((-0.345, 0.862, 1.02))]
    mb_tube(mb, pts, [0.046, 0.038, 0.028, 0.016], 6, "Bark_Dark", phase=0.5)
    limbs = [
        ([Vector((-0.35, 0.865, 0.98)), Vector((-0.48, 0.84, 1.20)), Vector((-0.56, 0.82, 1.30))], "Bark_Mid"),
        ([Vector((-0.34, 0.862, 1.00)), Vector((-0.24, 0.84, 1.22)), Vector((-0.18, 0.83, 1.32))], "Bark_Mid"),
        ([Vector((-0.36, 0.865, 0.86)), Vector((-0.28, 0.82, 1.00)), Vector((-0.24, 0.80, 1.08))], "Bark_Dark"),
        ([Vector((-0.36, 0.865, 0.64)), Vector((-0.50, 0.845, 0.70)), Vector((-0.60, 0.83, 0.76))], "Bark_Dark"),
    ]
    for p, m in limbs:
        mb_tube(mb, p, [0.020, 0.014, 0.007][:len(p)], 5, m, phase=0.2)
    clusters = [(-0.56, 0.82, 1.31, 0.135, 0.115, 0.105, "Peach_Deep"), (-0.44, 0.83, 1.30, 0.15, 0.13, 0.115, "Peach_Pink"),
                (-0.31, 0.83, 1.29, 0.15, 0.13, 0.115, "Peach_Light"), (-0.19, 0.82, 1.34, 0.125, 0.11, 0.10, "Peach_Pink"),
                (-0.41, 0.84, 1.17, 0.13, 0.12, 0.10, "Peach_Light"), (-0.26, 0.82, 1.16, 0.125, 0.105, 0.10, "Peach_Deep"),
                (-0.52, 0.82, 1.19, 0.105, 0.10, 0.09, "Peach_Pink"), (-0.59, 0.83, 1.23, 0.09, 0.085, 0.08, "Peach_Light"),
                (-0.34, 0.815, 0.97, 0.105, 0.085, 0.085, "Peach_Pink"), (-0.62, 0.83, 0.78, 0.105, 0.09, 0.085, "Peach_Pink"),
                (-0.52, 0.835, 0.74, 0.10, 0.09, 0.085, "Peach_Deep"), (-0.36, 0.86, 0.55, 0.085, 0.07, 0.08, "Peach_Light"),
                (-0.33, 0.905, 0.63, 0.085, 0.072, 0.075, "Peach_Pink"), (-0.42, 0.900, 0.52, 0.070, 0.062, 0.068, "Peach_Light"),
                (-0.25, 0.905, 0.50, 0.062, 0.058, 0.062, "Peach_Deep")]
    for (x, y, z, rx, ry, rz, m) in clusters:
        mb_blob(mb, (x, y, z), (rx, ry, rz), m, subdiv=1, rng=rng, jitter=0.18, rot=(rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, 3)))
    obj = mb.build("Tree_Peach", coll, parent=root, recalc=True)
    return obj


def build_bamboo(coll, root):
    rng = random.Random(7103)
    mb = MB()
    culms = [(0.935, 0.885, 3.5, 1.36, 0.016, 1.6, "Bamboo_Stalk"), (0.965, 0.900, 3.2, 1.30, 0.014, 1.9, "Bamboo_Stalk"),
             (0.905, 0.900, 3.8, 1.25, 0.013, 1.4, "Bamboo_Stalk"), (0.985, 0.878, 3.0, 1.18, 0.012, 2.2, "Bamboo_Stalk")]
    for (x, y, ang0, h, r, lean, m) in culms:
        pts, radii = [], []
        n = 5
        for s in range(n + 1):
            t = s / n
            lean_amt = 0.07 * t + 0.05 * t * t
            pts.append((x + lean_amt * math.cos(ang0 + 2.4 * t), y + lean_amt * 0.35 * t * math.sin(ang0 + 2.4 * t), 0.07 + h * t))
            radii.append(r * (1.0 - 0.55 * t))
        mb_tube(mb, pts, radii, 5, m, phase=0.3)
        # leaf sprays near the top
        for s in (3, 4, 5):
            t = s / n
            bx_, by_, bz_ = pts[s]
            for k in range(3):
                a = ang0 + 1.1 + k * 2.3 + s
                ln = rng.uniform(0.065, 0.105)
                dx, dy = math.cos(a), math.sin(a)
                px_, py_ = -dy, dx
                w = ln * 0.20
                p0 = mb.add((bx_, by_, bz_))
                p1 = mb.add((bx_ + dx * ln * 0.45 + px_ * w, by_ + dy * ln * 0.45 + py_ * w, bz_ - ln * 0.12))
                p2 = mb.add((bx_ + dx * ln, by_ + dy * ln, bz_ - ln * 0.42))
                p3 = mb.add((bx_ + dx * ln * 0.45 - px_ * w, by_ + dy * ln * 0.45 - py_ * w, bz_ - ln * 0.12))
                mm = "Bamboo_Leaf" if (k + s) % 2 else "Willow_A"
                mb.face((p0, p1, p2), mm)
                mb.face((p0, p2, p3), mm)
    obj = mb.build("Bamboo_Grove", coll, parent=root, recalc=False)
    return obj


# ===========================================================================
# PART 2g: lotus prototypes + Geometry Nodes scatters
# ===========================================================================
LEAF_R = 0.071
LEAF_COUNT = 40
FLOWER_COUNT = 12
LOTUS_LEAF_DENSITY = 210.0
LOTUS_FLOWER_DENSITY = 85.0
LOTUS_CLEARANCE = 0.070
LEAF_PROTO_MATS = [("A", "Leaf_A", "Leaf_Vein_A"), ("B", "Leaf_B", "Leaf_Vein_B"), ("C", "Leaf_C", "Leaf_Vein_C")]
FLOWER_PROTOS = [("A", "Petal_Rose", "Petal_Pink", "Petal_Blush"), ("B", "Petal_White", "Petal_Blush", "Petal_Pale")]


def add_lotus_leaf(mb, R, mat_band, mat_vein):
    """Notched floating leaf, flattened so its local +Z is up; 18 triangles.

    The radial band between the 6-vertex mid ring and the 12-vertex outer ring forms
    the raised vein facets; the outer rim alternates radius and height for a wavy edge
    and the vertex at +X is pulled in to form the lotus notch.
    """
    mid = []
    for k in range(6):
        a = TAU * k / 6
        mid.append(mb.add((0.52 * R * math.cos(a), 0.52 * R * math.sin(a), 0.0125)))
    c = mb.add((0.0, 0.0, 0.0165))
    outer = []
    for k in range(12):
        a = TAU * k / 12
        # the vertex at 0 deg is pulled in to 40 % radius: the characteristic lotus notch
        rad = R * (0.40 if k == 0 else (0.92 if k % 2 else 1.0))
        zz = 0.0035 if k == 0 else (0.0078 if k % 2 else 0.0046)
        outer.append(mb.add((rad * math.cos(a), rad * math.sin(a), zz)))
    for k in range(6):
        k2 = (k + 1) % 6
        mb.face((c, mid[k], mid[k2]), mat_vein)
    for k in range(6):
        a_out = outer[(2 * k) % 12]
        b_out = outer[(2 * k + 1) % 12]
        c_out = outer[(2 * k + 2) % 12]
        mb.face((mid[k], a_out, b_out), mat_band)
        mb.face((mid[k], b_out, c_out), mat_band)
        mb.face((mid[k], c_out, mid[(k + 1) % 6]), mat_band)


def add_lotus_flower(mb, outer_mat, inner_mat, tip_mat):
    """Faceted lotus bloom on a short green stem; 58 triangles. Origin = stem base."""
    # stem: curved 5-sided tube, base at origin to receptacle
    stem_pts = [(0.0, 0.0, 0.0), (0.004, -0.003, 0.036), (0.007, -0.005, 0.070)]
    mb_tube(mb, stem_pts, [0.0062, 0.0056, 0.0052], 5, "Lotus_Stem", cap_start=False, cap_end=False)
    # small floating pad at the base (8-gon fan = 6 tris)
    pad = []
    for k in range(8):
        a = TAU * k / 8 + 0.3
        rr = 0.034 * (1.0 if k % 2 else 0.86)
        pad.append(mb.add((rr * math.cos(a), rr * math.sin(a), 0.0045 + (0.002 if k % 2 else 0.0))))
    pc = mb.add((0.0, 0.0, 0.009))
    for k in range(8):
        mb.face((pc, pad[k], pad[(k + 1) % 8]), "Leaf_Vein_B" if outer_mat != "Petal_White" else "Leaf_B")
    # receptacle: flared 5-gon cup (5 quads + 5 underside tris = 15 tris without bottom → use 5 quads + top ring)
    rx, ry, rz = 0.007, -0.005, 0.070
    r_lo, r_hi = 0.0075, 0.0225
    lo = [mb.add((rx + r_lo * math.cos(TAU * k / 5), ry + r_lo * math.sin(TAU * k / 5), rz)) for k in range(5)]
    hi = [mb.add((rx + r_hi * math.cos(TAU * k / 5), ry + r_hi * math.sin(TAU * k / 5), rz + 0.016)) for k in range(5)]
    for k in range(5):
        k2 = (k + 1) % 5
        mb.face((lo[k], lo[k2], hi[k2], hi[k]), "Lotus_Calyx")
    # 12 petals in two layers (6 outer + 6 inner), 2 triangles each
    for layer, (n_petal, mat, phase, tilt_deg, length, width) in enumerate((
            (6, outer_mat, 0.0, 56.0, 0.066, 0.0185), (6, inner_mat, RAD(30), 32.0, 0.056, 0.0150))):
        tilt = RAD(tilt_deg)
        for k in range(n_petal):
            a = phase + TAU * k / n_petal
            ca, sa = math.cos(a), math.sin(a)
            tx, ty = -sa, ca        # tangent (petal width direction)
            b0 = Vector((rx + 0.015 * ca, ry + 0.015 * sa, rz + 0.017))
            # radial/tangent frame: petal opens outward and upward
            rad_dir = Vector((ca, sa, 0.0))
            up_dir = Vector((0.0, 0.0, 1.0))
            tang = Vector((tx, ty, 0.0))
            tip = b0 + rad_dir * (length * math.cos(tilt)) + up_dir * (length * math.sin(tilt))
            mid = b0 + rad_dir * (length * 0.52 * math.cos(tilt)) + up_dir * (length * 0.52 * math.sin(tilt))
            side_l = mid - tang * width + up_dir * 0.0045
            side_r = mid + tang * width + up_dir * 0.0045
            i0, i1, i2, i3 = mb.add(b0), mb.add(side_l), mb.add(tip), mb.add(side_r)
            m = mat if layer == 0 else inner_mat
            mb.face((i0, i2, i1), tip_mat)   # cupped half in the lighter accent shade (winding flipped: faces up/out)
            mb.face((i0, i3, i2), m)
    # yellow seed pod
    mb_gem(mb, (rx + 0.002, ry - 0.001, rz + 0.036), (0.0165, 0.0165, 0.0150), "Petal_Gold")
    mb_ring_prism(mb, rx + 0.002, ry - 0.001, 0.010, 0.007, rz + 0.046, rz + 0.054, 5, "Petal_Gold", "Gold_Warm", cap_top=True)


def build_lotus_protos(guides, leaf_coll, flower_coll):
    leaf_objs = []
    for tag, band, vein in LEAF_PROTO_MATS:
        mb = MB()
        add_lotus_leaf(mb, LEAF_R, band, vein)
        obj = mb.build("LotusLeaf_Proto_" + tag, leaf_coll, recalc=True, quiet=True)
        obj.hide_render = True
        leaf_objs.append(obj)
        print(f"  leaf proto {obj.name}: {len(mb.v)} verts, {mb.tri_count()} tris, mats {band}/{vein}")
    flower_objs = []
    for tag, outer, inner, tip in FLOWER_PROTOS:
        mb = MB()
        add_lotus_flower(mb, outer, inner, tip)
        obj = mb.build("LotusFlower_Proto_" + tag, flower_coll, recalc=True, quiet=True)
        obj.hide_render = True
        flower_objs.append(obj)
        print(f"  flower proto {obj.name}: {len(mb.v)} verts, {mb.tri_count()} tris, mats {outer}/{inner}/{tip}")
    return leaf_objs, flower_objs


def build_lotus_keepout(coll, root, rocks, lanterns):
    """Hidden proxy: inflated bridge slabs/joints, plinth, landing, rocks, lanterns and shore strip."""
    mb = MB()
    L = BRIDGE["seg_len"]
    W = BRIDGE_W

    def rot_box(px, py, bis, hx, hy, z0, z1):
        cb, sb = math.cos(bis), math.sin(bis)
        cs = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        lo = [mb.add((px + x * cb - y * sb, py + x * sb + y * cb, z0)) for x, y in cs]
        hi = [mb.add((px + x * cb - y * sb, py + x * sb + y * cb, z1)) for x, y in cs]
        for j in range(4):
            j2 = (j + 1) % 4
            mb.face((lo[j], lo[j2], hi[j2], hi[j]), "Scatter_Guide")
        mb.face(tuple(hi), "Scatter_Guide")
        mb.face(tuple(reversed(lo)), "Scatter_Guide")

    for k in range(9):
        ax, ay = BRIDGE["points"][k]
        hd = BRIDGE["headings"][k]
        cx_ = ax + 0.5 * L * math.cos(hd)
        cy_ = ay + 0.5 * L * math.sin(hd)
        rot_box(cx_, cy_, hd, L * 0.5 + BRIDGE_INFLATE, W * 0.5 + BRIDGE_INFLATE, 0.095, 0.165)
    for k in range(1, 9):
        px, py = BRIDGE["points"][k]
        bis = 0.5 * (BRIDGE["headings"][k - 1] + BRIDGE["headings"][k])
        rot_box(px, py, bis, 0.062 + BRIDGE_INFLATE, 0.062 + BRIDGE_INFLATE, 0.095, 0.165)
    # pavilion lower plinth (inflated hexagon)
    mb_ring_prism(mb, PAV_C[0], PAV_C[1], PAV_R_PLINTH + 0.085, PAV_R_PLINTH + 0.085, 0.060, 0.200, 6, "Scatter_Guide",
                  "Scatter_Guide", phase=PAV_PHI0, cap_top=True, cap_bottom=True)
    # landing step
    an = BRIDGE["approach_normal"]
    ap = PAV_R_PLINTH * math.cos(RAD(30))
    rot_box(PAV_C[0] + (ap + 0.04) * math.cos(an), PAV_C[1] + (ap + 0.04) * math.sin(an), an + RAD(90), 0.115 + 0.07, 0.045 + 0.07, 0.080, 0.180)
    # rockery ellipsoid proxies (inflated)
    for spec in ROCKS:
        _, x, y, kind, height, rad, base_z, _mossy, seed = spec
        if kind == "boulder":
            rx, ry, rz = rad * 1.12 + 0.055, rad * 0.92 + 0.055, height * 0.60 + 0.05
            mb_blob(mb, (x, y, base_z + height * 0.46), (rx, ry, rz), "Scatter_Guide", subdiv=1)
        else:
            rx, ry, rz = rad * 0.95 + 0.06, rad * 0.85 + 0.06, height * 0.58 + 0.05
            mb_blob(mb, (x + rad * 0.05, y, base_z + height * 0.50), (rx, ry, rz), "Scatter_Guide", subdiv=1)
    # stone lanterns
    for name, lx, ly, _rz in LANTERNS:
        mb_ring_prism(mb, lx, ly, 0.095, 0.095, 0.060, 0.170, 8, "Scatter_Guide", "Scatter_Guide", cap_top=True, cap_bottom=True)
    # koi lane: a flat ribbon along Koi_Path +/- 0.085 m so lotus keeps the fish a clear swim lane
    n_lane = 72
    lane_in, lane_out = [], []
    for i in range(n_lane):
        th = TAU * i / n_lane
        p = koi_path_point(th)
        t = koi_path_deriv(th)
        nh = Vector((-t.y, t.x, 0.0)).normalized()
        lane_in.append(mb.add((p.x - nh.x * 0.072, p.y - nh.y * 0.072, 0.059)))
        lane_out.append(mb.add((p.x + nh.x * 0.072, p.y + nh.y * 0.072, 0.059)))
    for i in range(n_lane):
        j = (i + 1) % n_lane
        mb.face((lane_in[i], lane_out[i], lane_out[j], lane_in[j]), "Scatter_Guide")
    # shore strip: bank faces reaching 0.14 m inland from the pond outline
    outline = pond_outline(1.0)
    inner_p = pond_outline(0.975)
    outer_p = pond_outline(1.19)
    for i in range(POND_N):
        j = (i + 1) % POND_N
        a0 = mb.add((inner_p[i][0], inner_p[i][1], 0.058))
        a1 = mb.add((inner_p[j][0], inner_p[j][1], 0.058))
        b0 = mb.add((outer_p[i][0], outer_p[i][1], 0.060))
        b1 = mb.add((outer_p[j][0], outer_p[j][1], 0.060))
        mb.face((a0, a1, b1, b0), "Scatter_Guide")
    keep = mb.build("Lotus_Keepout", coll, quiet=True)
    keep.hide_render = True
    print(f"  built Lotus_Keepout proxy: {len(mb.v)} verts, {mb.tri_count()} tris (hidden in Guides)")
    return keep


def _gn_socket(node, name, outputs=False):
    coll_ = node.outputs if outputs else node.inputs
    for s in coll_:
        if s.name == name and s.enabled:
            return s
    for s in coll_:
        if s.name == name:
            return s
    raise KeyError(f"{node.bl_idname} has no socket {name}: {[s.name for s in coll_]}")


def build_lotus_gn_object(name, group_name, domain_mesh, coll, root, keepout_obj, proto_coll,
                          density, seed, count, clearance, index_max, tilt, scale_lo, scale_hi, label):
    obj = bpy.data.objects.new(name, domain_mesh)
    coll.objects.link(obj)
    obj.parent = root

    g = bpy.data.node_groups.new(group_name, "GeometryNodeTree")
    itf = g.interface
    itf.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s_den = itf.new_socket("Density", in_out="INPUT", socket_type="NodeSocketFloat")
    s_den.default_value = density
    s_den.min_value = 0.0
    s_den.description = "Raw scatter points per square metre of water before keep-out and capping"
    s_seed = itf.new_socket("Seed", in_out="INPUT", socket_type="NodeSocketInt")
    s_seed.default_value = seed
    s_seed.description = "Fixed seed for distribution and per-instance proto, spin, tilt and scale"
    s_cnt = itf.new_socket("Count", in_out="INPUT", socket_type="NodeSocketInt")
    s_cnt.default_value = count
    s_cnt.min_value = 0
    s_cnt.description = "Number of surviving points that receive an instance (Index < Count)"
    s_clr = itf.new_socket("Clearance", in_out="INPUT", socket_type="NodeSocketFloat")
    s_clr.default_value = clearance
    s_clr.min_value = 0.0
    s_clr.description = "Minimum distance from a scatter point to the inflated Lotus_Keepout proxy (m)"
    itf.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    N, L = g.nodes, g.links
    sock = _gn_socket
    gi = N.new("NodeGroupInput"); gi.location = (-1900, 200)
    go = N.new("NodeGroupOutput"); go.location = (1900, 200)

    dist = N.new("GeometryNodeDistributePointsOnFaces"); dist.location = (-1500, 360)
    dist.label = f"Scatter on Water ({label})"
    dist.distribute_method = "RANDOM"
    L.new(gi.outputs["Geometry"], sock(dist, "Mesh"))
    L.new(gi.outputs["Density"], sock(dist, "Density"))
    L.new(gi.outputs["Seed"], sock(dist, "Seed"))

    keep_oi = N.new("GeometryNodeObjectInfo"); keep_oi.location = (-1500, 20)
    keep_oi.transform_space = "ORIGINAL"
    sock(keep_oi, "Object").default_value = keepout_obj
    prox = N.new("GeometryNodeProximity"); prox.location = (-1180, 20)
    prox.target_element = "FACES"
    prox.label = "Distance to Lotus_Keepout"
    L.new(sock(keep_oi, "Geometry", outputs=True), sock(prox, "Geometry"))

    cmp_clear = N.new("FunctionNodeCompare"); cmp_clear.location = (-880, 20)
    cmp_clear.data_type = "FLOAT"
    cmp_clear.operation = "LESS_THAN"
    cmp_clear.label = "Inside Keep-out Clearance?"
    L.new(sock(prox, "Distance", outputs=True), sock(cmp_clear, "A"))
    L.new(gi.outputs["Clearance"], sock(cmp_clear, "B"))

    dele = N.new("GeometryNodeDeleteGeometry"); dele.location = (-560, 320)
    dele.domain = "POINT"
    dele.mode = "ALL"
    dele.label = "Drop Points In Keep-out"
    L.new(sock(dist, "Points", outputs=True), sock(dele, "Geometry"))
    L.new(sock(cmp_clear, "Result", outputs=True), sock(dele, "Selection"))

    idx = N.new("GeometryNodeInputIndex"); idx.location = (-560, -80)
    seed_out = gi.outputs["Seed"]

    def int_add(k, loc):
        n = N.new("FunctionNodeIntegerMath"); n.operation = "ADD"; n.location = loc
        L.new(seed_out, n.inputs[0])
        n.inputs[1].default_value = int(k)
        return n.outputs[0]

    # Distribute Points on Faces emits points in face order, so the first Count
    # survivors would all sit in one corner of the pond. A seeded random-weight
    # Sort Elements shuffles them before the Index < Count cap, which keeps the
    # cap deterministic for a fixed seed while spreading the instances.
    r_perm = N.new("FunctionNodeRandomValue"); r_perm.data_type = "FLOAT"; r_perm.location = (-560, -200)
    r_perm.label = "Seeded Shuffle Weight"
    sock(r_perm, "Min").default_value = 0.0
    sock(r_perm, "Max").default_value = 1.0
    L.new(idx.outputs[0], sock(r_perm, "ID"))
    L.new(int_add(97, (-640, -340)), sock(r_perm, "Seed"))
    sorter = N.new("GeometryNodeSortElements"); sorter.location = (-340, 360)
    sorter.domain = "POINT"
    sorter.label = "Shuffle Surviving Points (seeded)"
    L.new(sock(dele, "Geometry", outputs=True), sock(sorter, "Geometry"))
    L.new(sock(r_perm, "Value", outputs=True), sock(sorter, "Sort Weight"))

    setp = N.new("GeometryNodeSetPosition"); setp.location = (-80, 360)
    setp.label = "Float Just Above Water"
    sock(setp, "Offset").default_value = (0.0, 0.0, LOTUS_LIFT)
    L.new(sock(sorter, "Geometry", outputs=True), sock(setp, "Geometry"))

    def rand(kind, lo, hi, seed_off, loc, lbl):
        r = N.new("FunctionNodeRandomValue"); r.data_type = kind; r.location = loc; r.label = lbl
        if kind == "INT":
            sock(r, "Min").default_value = int(lo)
            sock(r, "Max").default_value = int(hi)
        else:
            sock(r, "Min").default_value = float(lo)
            sock(r, "Max").default_value = float(hi)
        L.new(idx.outputs[0], sock(r, "ID"))
        L.new(int_add(seed_off, (loc[0] - 40, loc[1] - 140)), sock(r, "Seed"))
        return r

    r_idx = rand("INT", 0, index_max, 17, (0, -420), f"{label} Proto Variant")
    r_spin = rand("FLOAT", 0.0, TAU, 31, (0, -180), "Spin About Z")
    r_tx = rand("FLOAT", -tilt, tilt, 47, (0, 60), "Tilt X")
    r_ty = rand("FLOAT", -tilt, tilt, 59, (0, 300), "Tilt Y")
    r_scl = rand("FLOAT", scale_lo, scale_hi, 71, (0, 540), f"{label} Scale")

    comb_e = N.new("ShaderNodeCombineXYZ"); comb_e.location = (380, 20)
    L.new(sock(r_tx, "Value", outputs=True), comb_e.inputs["X"])
    L.new(sock(r_ty, "Value", outputs=True), comb_e.inputs["Y"])
    L.new(sock(r_spin, "Value", outputs=True), comb_e.inputs["Z"])
    e2r = N.new("FunctionNodeEulerToRotation"); e2r.location = (600, 20)
    L.new(comb_e.outputs[0], sock(e2r, "Euler"))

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
    sock(cinfo, "Collection").default_value = proto_coll
    sock(cinfo, "Separate Children").default_value = True
    sock(cinfo, "Reset Children").default_value = True

    inst = N.new("GeometryNodeInstanceOnPoints"); inst.location = (1200, 240)
    inst.label = f"Instance {label}"
    sock(inst, "Pick Instance").default_value = True
    L.new(sock(setp, "Geometry", outputs=True), sock(inst, "Points"))
    L.new(sock(cmp_cnt, "Result", outputs=True), sock(inst, "Selection"))
    L.new(sock(cinfo, "Instances", outputs=True), sock(inst, "Instance"))
    L.new(sock(r_idx, "Value", outputs=True), sock(inst, "Instance Index"))
    L.new(sock(e2r, "Rotation", outputs=True), sock(inst, "Rotation"))
    L.new(comb_s.outputs[0], sock(inst, "Scale"))
    L.new(sock(inst, "Instances", outputs=True), go.inputs["Geometry"])

    mod = obj.modifiers.new(f"Lotus {label} (GN)", "NODES")
    mod.node_group = g
    return obj, g, mod


# ===========================================================================
# PART 2h: koi mesh, path curve, koi objects with Follow Path
# ===========================================================================
def build_koi_mesh():
    """One 103-triangle koi, +Y forward, origin at the waterline centre of the body."""
    mb = MB()
    zc = 0.006
    # (y, rx, rz)
    rings = [(0.074, 0.0035, 0.0030), (0.066, 0.0115, 0.0090), (0.050, 0.0175, 0.0135), (0.030, 0.0225, 0.0175),
             (0.006, 0.0235, 0.0185), (-0.020, 0.0185, 0.0150), (-0.042, 0.0105, 0.0090), (-0.054, 0.0048, 0.0046)]
    sides = 6
    ring_ids = []
    for (y, rx, rz) in rings:
        ids = []
        for k in range(sides):
            a = TAU * k / sides + RAD(30)      # flat top and bottom, ridges at left/right
            ids.append(mb.add((rx * math.cos(a), y, zc + rz * math.sin(a))))
        ring_ids.append(ids)
    nr = len(rings)
    for r in range(nr - 1):
        a, b = ring_ids[r], ring_ids[r + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            kk = (k + 1) % sides
            # k=0: upper-right (30..90), k=1: top-right (90..150), k=2: top-left (150..210),
            # k=3: lower-left (210..270), k=4: bottom (270..330), k=5: lower-right (330..30)
            mat = "Koi_White"
            if r in (2, 3) and k in (0, 1):
                mat = "Koi_Orange"
            if r == 3 and k == 2:
                mat = "Koi_Orange"
            if r == 4 and k in (1, 5):
                mat = "Koi_Red"
            if r == 1 and k in (4, 5):
                mat = "Koi_White"
            if k == 4 and r in (2, 3):
                mat = "Koi_White"
            if r == 5 and k in (0, 3):
                mat = "Koi_Orange"
            mb.face((a[k], a[k2], b[k2], b[k]), mat)
    # nose and tail caps
    for ids, y, flip in ((ring_ids[0], rings[0][0], False), (ring_ids[-1], rings[-1][0], True)):
        c = mb.add((0.0, y, zc))
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.face((c, ids[k2], ids[k]) if not flip else (c, ids[k], ids[k2]), "Koi_White")
    # forked tail fin (6 triangles), horizontal fan with lifted outer lobes
    r0 = mb.add((0.0, -0.050, zc))
    tl = [mb.add((-0.014, -0.086, zc + 0.004)), mb.add((-0.036, -0.104, zc + 0.010)), mb.add((-0.040, -0.122, zc + 0.016)),
          mb.add((-0.020, -0.108, zc + 0.010)), mb.add((0.0, -0.090, zc + 0.006)), mb.add((0.020, -0.108, zc + 0.010)),
          mb.add((0.040, -0.122, zc + 0.016)), mb.add((0.036, -0.104, zc + 0.010)), mb.add((0.014, -0.086, zc + 0.004))]
    for a, b in zip(tl[:-1], tl[1:]):
        mb.face((r0, b, a), "Koi_Fin")
    # pectoral fins (2 x 2 triangles, swept back and slightly down)
    for sgn in (-1.0, 1.0):
        root_f = mb.add((sgn * 0.020, 0.034, zc - 0.006))
        tip_a = mb.add((sgn * 0.052, 0.022, zc - 0.010))
        tip_b = mb.add((sgn * 0.046, 0.006, zc - 0.009))
        inner = mb.add((sgn * 0.025, 0.016, zc - 0.006))
        mb.face((root_f, tip_a, inner) if sgn < 0 else (root_f, inner, tip_a), "Koi_Fin")
        mb.face((inner, tip_a, tip_b) if sgn < 0 else (inner, tip_b, tip_a), "Koi_Fin")
    # dorsal fin (3 triangles)
    d0 = mb.add((0.0, 0.030, zc + 0.018))
    d1 = mb.add((0.0, 0.004, zc + 0.036))
    d2 = mb.add((0.0, -0.008, zc + 0.020))
    d3 = mb.add((0.0, -0.030, zc + 0.016))
    mb.face((d0, d1, d2), "Koi_Orange")
    mb.face((d0, d2, d3), "Koi_Fin")
    # eyes: two dark 2-triangle diamonds on the head
    for sgn in (-1.0, 1.0):
        ex = sgn * 0.0138
        e0 = mb.add((ex, 0.058, zc + 0.0055))
        e1 = mb.add((ex, 0.054, zc + 0.0025))
        e2 = mb.add((ex, 0.058, zc + 0.0002))
        e3 = mb.add((ex, 0.062, zc + 0.0028))
        mb.face((e0, e1, e2), "Koi_Eye")
        mb.face((e0, e2, e3), "Koi_Eye")
    return mb


def build_koi(coll, root, guides):
    # ---- closed cyclic Bezier curve weaving through the front pond
    cu = bpy.data.curves.new("Koi_Path", "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 12
    cu.use_path = True
    cu.path_duration = KOI_FRAMES
    sp = cu.splines.new("BEZIER")
    NP = 8
    sp.bezier_points.add(NP - 1)
    for i in range(NP):
        th = TAU * i / NP
        p = koi_path_point(th)
        t = koi_path_deriv(th) * ((TAU / NP) / 3.0) / 1.0
        bp = sp.bezier_points[i]
        bp.co = p
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
        bp.handle_left = p - t
        bp.handle_right = p + t
    sp.use_cyclic_u = True
    path = bpy.data.objects.new("Koi_Path", cu)
    guides.objects.link(path)
    path.hide_render = True

    # ---- shared 103-triangle koi mesh
    mbk = build_koi_mesh()
    proto = mbk.build("Koi_Mesh_Proto", guides, quiet=True)
    koi_mesh = proto.data
    koi_mesh.name = "Koi_Mesh"
    proto_mats = [m for m in koi_mesh.materials]
    bpy.data.objects.remove(proto, do_unlink=True)
    koi_mesh.use_fake_user = True
    print(f"  built Koi_Mesh: {len(mbk.v)} verts, {len(mbk.f)} faces, {mbk.tri_count()} tris, mats {[m.name for m in proto_mats]}")

    # ---- 8 koi objects sharing the mesh, each with a cyclic 120-frame Follow Path phase
    kois = []
    for k in range(8):
        obj = bpy.data.objects.new(f"Koi_{k + 1}", koi_mesh)
        coll.objects.link(obj)
        obj.parent = root
        con = obj.constraints.new("FOLLOW_PATH")
        con.name = "Follow Koi_Path"
        con.target = path
        con.use_curve_follow = True
        con.forward_axis = "FORWARD_Y"
        con.up_axis = "UP_Z"
        con.use_fixed_location = True
        phase = k / 8.0
        con.offset_factor = phase
        obj.keyframe_insert('constraints["Follow Koi_Path"].offset_factor', frame=1)
        con.offset_factor = phase + 1.0
        obj.keyframe_insert('constraints["Follow Koi_Path"].offset_factor', frame=KOI_FRAMES + 1)
        con.offset_factor = phase
        act = obj.animation_data.action
        act.name = f"Koi_{k + 1}_Swim_Phase"
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
                        fc.modifiers.new("CYCLES")
        kois.append(obj)
    return path, koi_mesh, kois


# ===========================================================================
# PART 3: studio (backdrop, lights, world), cameras, render settings, main
# ===========================================================================
HERO_AZ_DEG = -62.0
HERO_EL_DEG = 36.0
SUN_AZ_DEG = -138.0
SUN_EL_DEG = 33.0
HERO_W, HERO_H = 1600, 1000
HERO_MARGIN = 1.14
HERO_EXPOSURE = 0.16


def hero_direction(az_deg=HERO_AZ_DEG, el_deg=HERO_EL_DEG):
    az, el = RAD(az_deg), RAD(el_deg)
    return Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))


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


def collect_diorama_points(objs, depsgraph):
    pts = []
    for o in objs:
        if o.type != "MESH":
            continue
        if o.name in ("Lotus_Leaves", "Lotus_Flowers"):
            continue
        ev = o.evaluated_get(depsgraph)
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
        if inst.parent.original.name not in ("Lotus_Leaves", "Lotus_Flowers"):
            continue
        me = inst.object.data
        for v in me.vertices:
            pts.append(inst.matrix_world @ v.co)
    return pts


def build_backdrop_material():
    """Dark misty ink-teal stage gradient with a soft late-afternoon halo behind the diorama."""
    mat = bpy.data.materials.new("Studio_Mist_Backdrop")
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

    def remap(axis_socket, scale, loc):
        a = N.new("ShaderNodeMath"); a.operation = "SUBTRACT"; a.location = loc
        L.new(axis_socket, a.inputs[0]); a.inputs[1].default_value = 0.5
        b = N.new("ShaderNodeMath"); b.operation = "MULTIPLY"; b.location = (loc[0] + 180, loc[1])
        L.new(a.outputs[0], b.inputs[0]); b.inputs[1].default_value = scale
        c = N.new("ShaderNodeMath"); c.operation = "ADD"; c.location = (loc[0] + 360, loc[1])
        L.new(b.outputs[0], c.inputs[0]); c.inputs[1].default_value = 0.5
        return c.outputs[0]

    # the 30 x 18.75 m plane is mapped so the central 4.2 x 2.625 m hero window carries the full ramp
    mux = remap(sep.outputs["X"], 30.0 / 4.2, (-1120, 160))
    mvy = remap(sep.outputs["Y"], 18.75 / (4.2 * 10.0 / 16.0), (-1120, -120))
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-640, 240)
    ramp.label = "Misty Ink-Teal Vertical Ramp"
    stops = [(0.00, "#02060B"), (0.14, "#05101A"), (0.30, "#0A2130"), (0.44, "#103444"),
             (0.56, "#164657"), (0.66, "#113848"), (0.78, "#0A2535"), (0.90, "#06141F"), (1.00, "#030A11")]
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
    # radial warm halo centred slightly above the middim of the hero window
    dx = N.new("ShaderNodeMath"); dx.operation = "MULTIPLY"; dx.location = (-640, -140)
    L.new(mux, dx.inputs[0]); dx.inputs[1].default_value = 1.55
    dx2 = N.new("ShaderNodeMath"); dx2.operation = "SUBTRACT"; dx2.location = (-820, -140)
    L.new(dx.outputs[0], dx2.inputs[0]); dx2.inputs[1].default_value = 0.775
    dy = N.new("ShaderNodeMath"); dy.operation = "MULTIPLY"; dy.location = (-640, -360)
    L.new(mvy, dy.inputs[0]); dy.inputs[1].default_value = 1.55
    dy2 = N.new("ShaderNodeMath"); dy2.operation = "SUBTRACT"; dy2.location = (-820, -360)
    L.new(dy.outputs[0], dy2.inputs[0]); dy2.inputs[1].default_value = 0.78
    dxsq = N.new("ShaderNodeMath"); dxsq.operation = "MULTIPLY"; dxsq.location = (-440, -140)
    L.new(dx2.outputs[0], dxsq.inputs[0]); L.new(dx2.outputs[0], dxsq.inputs[1])
    dysq = N.new("ShaderNodeMath"); dysq.operation = "MULTIPLY"; dysq.location = (-440, -360)
    L.new(dy2.outputs[0], dysq.inputs[0]); L.new(dy2.outputs[0], dysq.inputs[1])
    radd = N.new("ShaderNodeMath"); radd.operation = "ADD"; radd.location = (-260, -240)
    L.new(dxsq.outputs[0], radd.inputs[0]); L.new(dysq.outputs[0], radd.inputs[1])
    rsqrt = N.new("ShaderNodeMath"); rsqrt.operation = "SQRT"; rsqrt.location = (-80, -240)
    L.new(radd.outputs[0], rsqrt.inputs[0])
    glowramp = N.new("ShaderNodeValToRGB"); glowramp.location = (120, -240)
    glowramp.label = "Golden Mist Halo Falloff"
    glowramp.color_ramp.interpolation = "EASE"
    glowramp.color_ramp.elements[0].position = 0.0
    glowramp.color_ramp.elements[0].color = (0.62, 0.62, 0.62, 1.0)
    glowramp.color_ramp.elements[1].position = 0.46
    glowramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    L.new(rsqrt.outputs[0], glowramp.inputs["Fac"])
    mix = N.new("ShaderNodeMixRGB"); mix.blend_type = "MIX"; mix.location = (420, 120)
    mix.label = "Add Warm Dusk Halo"
    L.new(glowramp.outputs["Color"], mix.inputs["Fac"])
    L.new(ramp.outputs["Color"], mix.inputs["Color1"])
    mix.inputs["Color2"].default_value = (0.36, 0.30, 0.20, 1.0)
    L.new(mix.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def setup_studio(scene, studio, lantern_info):
    world = bpy.data.worlds.new("Pavilion_Dusk_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.030, 0.060, 0.078, 1.0)
    bg.inputs["Strength"].default_value = 0.38

    hd = hero_direction()
    cam_rot = hd.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = cam_rot @ Vector((1, 0, 0)), cam_rot @ Vector((0, 1, 0)), cam_rot @ Vector((0, 0, 1))
    W, H = 30.0, 18.75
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
    center = Vector((0.0, 0.0, 0.52)) - hd * 20.0
    bd.matrix_world = Matrix.Translation(center) @ M

    # warm late-afternoon key sun from camera-left-front
    sun_data = bpy.data.lights.new("Light_Sun_Golden", "SUN")
    sun_data.energy = 4.7
    sun_data.angle = RAD(2.2)
    sun_data.color = lin("#FFD49A")[:3]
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

    add_area("Light_Sky_Fill", (3.3, -3.6, 3.6), (0.0, 0.0, 0.35), 112.0, "#9FD6E8", 5.0, "cool_fill")
    add_area("Light_Warm_Rim", (-3.2, 2.8, 2.6), (-0.05, 0.10, 0.50), 205.0, "#FFC27E", 3.2, "warm_rim")
    add_area("Light_Soft_Bounce", (0.4, -4.3, 1.5), (0.0, 0.0, 0.35), 38.0, "#FFE7C8", 3.4, "warm_bounce")

    for key, info in lantern_info.items():
        core = Vector(info["core"])
        data = bpy.data.lights.new(f"Light_Lantern_{key}", "POINT")
        data.energy = 6.5
        data.color = lin("#FFB45A")[:3]
        data.shadow_soft_size = 0.028
        obj = bpy.data.objects.new(f"Light_Lantern_{key}", data)
        studio.objects.link(obj)
        obj.location = core + Vector((0.035, -0.055, 0.010))
        obj["role"] = "lantern_point"
        obj["color_hex"] = "#FFB45A"
        obj["lantern"] = info["obj"].name
        print(f"  lantern light {obj.name} at {tuple(round(v, 3) for v in obj.location)}")
    return sun


def setup_cameras(scene, studio, diorama_coll):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    pts = collect_diorama_points(list(diorama_coll.all_objects), depsgraph)
    hd = hero_direction()
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    fit_ortho_camera(cam, hd, pts, aspect=HERO_W / HERO_H, margin=HERO_MARGIN)
    cam["res_x"] = HERO_W
    cam["res_y"] = HERO_H
    cam["exposure"] = HERO_EXPOSURE
    cam["azimuth_deg"] = HERO_AZ_DEG
    cam["elevation_deg"] = HERO_EL_DEG

    def add_persp(name, lens, target, direction, dist, res_x, res_y, exposure):
        cd = bpy.data.cameras.new(name)
        co = bpy.data.objects.new(name, cd)
        studio.objects.link(co)
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        tgt = Vector(target)
        co.location = tgt + Vector(direction).normalized() * dist
        look_at(co, tgt)
        co["res_x"] = res_x
        co["res_y"] = res_y
        co["exposure"] = exposure
        return co

    # moon gate close-up: nearly square-on so the circular opening reads as a circle
    add_persp("Cam_Gate", 46.0, (-0.20, 0.70, 0.635), hero_direction(az_deg=-97.0, el_deg=9.0), 3.35, 1400, 1000, HERO_EXPOSURE - 0.02)
    # pavilion close-up from the pond side
    add_persp("Cam_Pavilion", 52.0, (0.60, 0.06, 0.62), hero_direction(az_deg=-50.0, el_deg=19.0), 3.15, 1400, 1000, HERO_EXPOSURE - 0.02)
    # bridge + koi + lotus close-up
    add_persp("Cam_Bridge", 58.0, (-0.16, -0.42, 0.10), hero_direction(az_deg=-74.0, el_deg=29.0), 2.35, 1400, 1000, HERO_EXPOSURE - 0.02)

    # high orthographic plan camera for the lotus keep-out diagnostic
    cp = bpy.data.cameras.new("Cam_Lotus")
    cpo = bpy.data.objects.new("Cam_Lotus", cp)
    studio.objects.link(cpo)
    cp.type = "ORTHO"
    cp.ortho_scale = 2.42
    cp.clip_start = 0.1
    cp.clip_end = 100.0
    pd = hero_direction(az_deg=-90.0, el_deg=82.0)
    cpo.rotation_euler = pd.to_track_quat("Z", "Y").to_euler()
    tgt = Vector((0.015, -0.09, 0.06))
    cpo.location = tgt + pd * 12.0
    cpo["res_x"] = 1500
    cpo["res_y"] = 1000
    cpo["exposure"] = 0.0
    scene.camera = cam
    return cam


def configure_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 112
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
    scene.view_settings.exposure = HERO_EXPOSURE
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = HERO_W
    scene.render.resolution_y = HERO_H
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = KOI_FRAMES + 1


def clear_scene():
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                  bpy.data.cameras, bpy.data.node_groups, bpy.data.worlds, bpy.data.images,
                  bpy.data.curves, bpy.data.actions):
        for item in list(block):
            try:
                block.remove(item)
            except Exception:
                pass


def verify_planning():
    print("== planning ==")
    print(f"  bridge L={BRIDGE['seg_len']:.5f} m, headings(deg)={[round(math.degrees(h), 3) for h in BRIDGE['headings']]}")
    print(f"  landing=({BRIDGE['landing'][0]:.4f}, {BRIDGE['landing'][1]:.4f}), chain end="
          f"({BRIDGE['points'][-1][0]:.4f}, {BRIDGE['points'][-1][1]:.4f})")
    pond = pond_outline(1.0)
    # koi loop clearances
    kpts = [koi_path_point(TAU * i / 240) for i in range(240)]
    bridge_d = min(min(dist_point_seg((p.x, p.y), BRIDGE["points"][k], BRIDGE["points"][k + 1]) for k in range(9)) for p in kpts) - BRIDGE_W / 2
    pond_d = min(dist_point_poly(p.x, p.y, pond) for p in kpts)
    print(f"  koi loop: min clearance to bridge slabs {bridge_d:.4f} m, to pond shore {pond_d:.4f} m")
    xs = [p.x for p in kpts]
    ys = [p.y for p in kpts]
    print(f"  koi loop extent x {min(xs):.3f}..{max(xs):.3f}, y {min(ys):.3f}..{max(ys):.3f}")
    for spec in ROCKS:
        d = dist_point_poly(spec[1], spec[2], pond)
        if d > 0.0:
            print(f"  rock {spec[0]} sits in the pond (shore dist {d:.3f})")
    # pavilion extents
    for ang, nm in ((0, "+x"), (90, "+y"), (180, "-x"), (270, "-y")):
        pass
    print(f"  pavilion centre {PAV_C}, roof lower R 0.53 -> x up to {PAV_C[0] + 0.53:.3f}, y up to {PAV_C[1] + 0.53:.3f}")


def main():
    verify_planning()
    clear_scene()
    scene = bpy.context.scene
    scene.name = "NineBendLotusPavilion"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = KOI_FRAMES + 1
    make_materials()

    diorama = bpy.data.collections.new("LotusPavilion")
    scene.collection.children.link(diorama)
    guides = bpy.data.collections.new("Guides")
    scene.collection.children.link(guides)
    guides.hide_render = True
    leaf_protos = bpy.data.collections.new("LotusLeaf_Protos")
    guides.children.link(leaf_protos)
    flower_protos = bpy.data.collections.new("LotusFlower_Protos")
    guides.children.link(flower_protos)
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)

    root = bpy.data.objects.new("LotusPavilion", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.3
    diorama.objects.link(root)

    print("== base, garden bed, water ==")
    build_base(diorama, root)
    bank, outline = build_garden_bed(diorama, root)
    water = build_water(diorama, root)
    build_glints(diorama, root)

    print("== rockery, reeds, lanterns ==")
    for spec in ROCKS:
        build_rock(spec[0], spec, diorama, root)
    build_stepping_stones(diorama, root)
    reeds, _tufts = build_reeds(diorama, root)
    lantern_info = {}
    for name, lx, ly, rz in LANTERNS:
        obj, core, (fb0, fb1) = build_lantern(name, diorama, root, lx, ly, rot_z=rz)
        lantern_info[name.split("_")[1]] = {"obj": obj, "core": core, "z0": fb0, "z1": fb1}

    print("== moon gate wall ==")
    gate = build_moon_gate(diorama, root, guides)

    print("== zigzag bridge ==")
    segs, joints, piers, abut = build_bridge(diorama, root)

    print("== hexagonal pavilion ==")
    pav = build_pavilion(diorama, root)

    print("== trees ==")
    build_willow(diorama, root)
    build_peach(diorama, root)
    build_bamboo(diorama, root)

    print("== lotus protos + keep-out proxy + live GN scatters ==")
    leaf_objs, flower_objs = build_lotus_protos(guides, leaf_protos, flower_protos)
    keepout = build_lotus_keepout(guides, root, ROCKS, LANTERNS)
    leaf_domain = water.data.copy()
    leaf_domain.name = "Lotus_Domain_Leaves"
    flower_domain = water.data.copy()
    flower_domain.name = "Lotus_Domain_Flowers"
    for dm in (leaf_domain, flower_domain):
        dm.materials.clear()
        dm.materials.append(MAT["Scatter_Guide"])
    lotus_leaves, gn_leaves, _ = build_lotus_gn_object(
        "Lotus_Leaves", "GN_Lotus_Leaves", leaf_domain, diorama, root, keepout, leaf_protos,
        LOTUS_LEAF_DENSITY, LOTUS_SEED, LEAF_COUNT, LOTUS_CLEARANCE, 2, 0.07, 0.86, 1.12, "Leaves")
    lotus_flowers, gn_flowers, _ = build_lotus_gn_object(
        "Lotus_Flowers", "GN_Lotus_Flowers", flower_domain, diorama, root, keepout, flower_protos,
        LOTUS_FLOWER_DENSITY, LOTUS_SEED + 7, FLOWER_COUNT, LOTUS_CLEARANCE, 1, 0.12, 0.92, 1.22, "Flowers")

    print("== koi path + 8 koi ==")
    koi_path, koi_mesh, kois = build_koi(diorama, root, guides)
    # flowers use their own fixed seed, tied to the leaf seed by +7 -> expose identity default below
    scene.frame_set(1)
    bpy.context.view_layer.update()

    print("== studio, cameras, render ==")
    setup_studio(scene, studio, lantern_info)
    setup_cameras(scene, studio, diorama)
    configure_render(scene)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    out = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    print("SAVED", out)


if __name__ == "__main__":
    main()
