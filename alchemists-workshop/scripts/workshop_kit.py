"""Shared geometry, material and math helpers for The Verdant Crucible.

Imported by build_workshop.py. Everything here is deterministic: no global
random state, only hash-driven jitter, so rebuilding scene.blend reproduces the
same vertices, materials and bounds.
"""
import math
from math import atan2, cos, pi, radians, sin, sqrt

import bmesh
import bpy
from mathutils import Matrix, Vector

TWO_PI = 2.0 * pi
Z_AXIS = Vector((0.0, 0.0, 1.0))
I4 = Matrix.Identity(4)


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def hash01(*args):
    """Deterministic pseudo-random value in [0, 1)."""
    s = 0.0
    for i, a in enumerate(args):
        s += (i + 1) * 12.9898 * float(a) + (i + 1) * 4.1414
    v = sin(s) * 43758.5453
    return v - math.floor(v)


def hex_lin(h):
    """sRGB hex string -> linear RGB tuple."""
    h = h.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)


def frame_matrix(origin, xaxis, zaxis):
    """4x4 matrix whose local X is xaxis, local Z is zaxis and local Y = Z x X."""
    x = Vector(xaxis).normalized()
    z = Vector(zaxis).normalized()
    y = z.cross(x).normalized()
    o = Vector(origin)
    return Matrix(((x.x, y.x, z.x, o.x),
                   (x.y, y.y, z.y, o.y),
                   (x.z, y.z, z.z, o.z),
                   (0.0, 0.0, 0.0, 1.0)))


def trans(x, y, z):
    return Matrix.Translation(Vector((x, y, z)))


def rot_z(deg):
    return Matrix.Rotation(radians(deg), 4, "Z")


def rot_x(deg):
    return Matrix.Rotation(radians(deg), 4, "X")


def rot_y(deg):
    return Matrix.Rotation(radians(deg), 4, "Y")


# ---------------------------------------------------------------------------
# Palette: name -> (base_hex, roughness, metallic, coat, emission_hex, emission_strength)
# ---------------------------------------------------------------------------
def _p(base, rough, metallic=0.0, coat=0.0, emit=None, strength=0.0):
    return (base, rough, metallic, coat, emit, strength)


PALETTE = {
    # Stone base, tiles and inlays
    "Stone_Base_Dark": _p("#343945", 0.86),
    "Stone_Base_Mid": _p("#4B5263", 0.84),
    "Stone_Base_Light": _p("#626A7D", 0.82),
    "Stone_Rim_Hi": _p("#7B8498", 0.80),
    "Stone_Grout": _p("#23262F", 0.92),
    "Stone_Tile_Slate": _p("#5F6779", 0.80),
    "Stone_Tile_Blue": _p("#6B7589", 0.78),
    "Stone_Tile_Mauve": _p("#74707F", 0.80),
    "Stone_Tile_Light": _p("#8891A3", 0.76),
    "Stone_Tile_Dark": _p("#4E5566", 0.84),
    "Stone_Pot": _p("#918A82", 0.80),
    "Stone_Pot_Dark": _p("#6E6A66", 0.84),
    "Rune_Inlay": _p("#262B36", 0.82),
    "Rune_Inlay_Mid": _p("#343B4B", 0.80),
    "Slate_Rock": _p("#555C6B", 0.86),
    "Slate_Rock_Dark": _p("#434957", 0.88),
    # Woods
    "Wood_Dark": _p("#44281A", 0.82),
    "Wood_Post": _p("#5C3A26", 0.82),
    "Wood_Post_Hi": _p("#6B4630", 0.80),
    "Wood_Plank_A": _p("#7E5236", 0.84),
    "Wood_Plank_B": _p("#8C5D3D", 0.84),
    "Wood_Plank_C": _p("#70472F", 0.86),
    "Wood_Plank_D": _p("#966846", 0.82),
    "Wood_Mid": _p("#9A6A45", 0.80),
    "Wood_Light": _p("#C08E5E", 0.78),
    "Wood_Light_B": _p("#B5834F", 0.80),
    "Wood_End": _p("#D6AC76", 0.82),
    "Bark": _p("#583B2B", 0.90),
    "Paint_Teal_Deep": _p("#1F4A52", 0.76),
    "Paint_Teal_Mid": _p("#285A62", 0.76),
    # Metals
    "Iron_Dark": _p("#2A2D36", 0.55, 0.65),
    "Iron_Mid": _p("#434956", 0.50, 0.70),
    "Iron_Hi": _p("#5E6675", 0.42, 0.75),
    "Brass": _p("#D8A345", 0.30, 0.88),
    "Copper": _p("#C46F3F", 0.34, 0.88),
    "Gold_Trim": _p("#F0BE55", 0.32, 0.85),
    # Glass, potions, candles, paper
    "Glass_Pale": _p("#CDEFE8", 0.08, 0.0, 1.0),
    "Glass_Alembic": _p("#A9E3DC", 0.06, 0.0, 1.0),
    "Potion_Green": _p("#36D96A", 0.10, 0.0, 0.8),
    "Potion_Magenta": _p("#EE3FB4", 0.10, 0.0, 0.8),
    "Potion_Amber": _p("#FF9F1C", 0.10, 0.0, 0.8),
    "Potion_Cyan": _p("#1FC9E8", 0.10, 0.0, 0.8),
    "Potion_Violet": _p("#9760FF", 0.10, 0.0, 0.8),
    "Cork": _p("#C99A62", 0.90),
    "Candle_Wax": _p("#EFE2C0", 0.60),
    "Candle_Red": _p("#A8323A", 0.55),
    "Paper": _p("#EBDCB8", 0.85),
    "Paper_Shade": _p("#CDB88C", 0.88),
    "Wax_Seal": _p("#9E2B2B", 0.50),
    # Emissive materials (the only materials with non-black emission)
    "Emit_Elixir": _p("#3BEA6B", 0.25, 0.0, 0.0, "#55F57E", 2.0),
    "Emit_Bubble": _p("#6FF59A", 0.20, 0.0, 0.0, "#9BFFBC", 2.0),
    "Emit_Steam": _p("#A9E8BC", 0.90, 0.0, 0.0, "#BFF5CE", 0.50),
    "Emit_Lantern_Glass": _p("#E8A545", 0.30, 0.0, 0.0, "#FFBB55", 3.0),
    "Emit_Flame_Lantern": _p("#FFD97A", 0.50, 0.0, 0.0, "#FFE08C", 7.0),
    "Emit_Candle": _p("#FFD27A", 0.50, 0.0, 0.0, "#FFD98A", 4.2),
    "Emit_Embers": _p("#9A3410", 0.60, 0.0, 0.0, "#FF6A22", 3.0),
    "Emit_Rune": _p("#3CCFCB", 0.40, 0.0, 0.0, "#5CEBE6", 1.5),
    "Emit_Crystal": _p("#7FE6FF", 0.15, 0.0, 0.0, "#8FEAFF", 1.25),
    "Emit_Crystal_Violet": _p("#A97BFF", 0.15, 0.0, 0.0, "#B58CFF", 1.15),
    "Emit_Orb": _p("#5FE8FF", 0.10, 0.0, 0.0, "#7FF0FF", 1.05),
    "Emit_Mushroom": _p("#57E8DA", 0.40, 0.0, 0.0, "#6FF5E6", 1.1),
    "Emit_Cobweb": _p("#93A7B5", 0.90, 0.0, 0.0, "#A6BAC7", 0.07),
    # Fabric, leather, food and herbs
    "Cloth_Red": _p("#8A2F3D", 0.86),
    "Cloth_Red_Deep": _p("#6E2431", 0.88),
    "Cloth_Teal": _p("#1C6B6A", 0.84),
    "Cloth_Cream": _p("#E3D2AC", 0.86),
    "Cloth_Plum": _p("#5E2C6B", 0.84),
    "Cloth_Plum_Deep": _p("#4A2257", 0.86),
    "Cloth_Gold": _p("#E2AF48", 0.70),
    "Cloth_Green": _p("#3BA55F", 0.78),
    "Burlap": _p("#A68A5E", 0.92),
    "Burlap_Dark": _p("#856C47", 0.92),
    "Rope": _p("#C2A470", 0.90),
    "Straw": _p("#C9A458", 0.88),
    "Straw_Dark": _p("#9C7C3E", 0.90),
    "Herb_Green": _p("#4E9E56", 0.82),
    "Herb_Light": _p("#86C46A", 0.82),
    "Herb_Dry": _p("#B89A4E", 0.86),
    "Herb_Lavender": _p("#8D6FC0", 0.82),
    "Herb_Deep": _p("#2F7448", 0.84),
    "Terracotta": _p("#B65D3B", 0.82),
    "Terracotta_Dark": _p("#8E4529", 0.86),
    "Soil": _p("#3A2A22", 0.92),
    "Mushroom_Red": _p("#E0503C", 0.62),
    "Mushroom_Spot": _p("#F7E7C4", 0.70),
    "Mushroom_Stem": _p("#E4D5B6", 0.80),
    "Bone": _p("#E2D6BC", 0.78),
    "Void": _p("#14151B", 0.90),
    # Books and jars
    "Book_Red": _p("#A8323E", 0.72),
    "Book_Teal": _p("#1E7A78", 0.72),
    "Book_Plum": _p("#6C3A7C", 0.72),
    "Book_Ochre": _p("#C99532", 0.72),
    "Book_Navy": _p("#2C467E", 0.72),
    "Book_Forest": _p("#3E723F", 0.72),
    "Book_Cream": _p("#D8C49A", 0.74),
    "Book_Rust": _p("#B65A2C", 0.72),
    "Book_Sky": _p("#4C8DB0", 0.72),
    "Pages": _p("#E9DDBE", 0.88),
    "Jar_Ochre": _p("#D9A038", 0.35, 0.0, 0.4),
    "Jar_Plum": _p("#7C3F8F", 0.35, 0.0, 0.4),
    "Jar_Olive": _p("#6E8F3A", 0.35, 0.0, 0.4),
    "Jar_Teal": _p("#2E8C8C", 0.35, 0.0, 0.4),
}

MAT = {}


def build_materials():
    MAT.clear()
    for name, spec in PALETTE.items():
        base_hex, rough, metallic, coat, emit, strength = spec
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        col = hex_lin(base_hex)
        bsdf.inputs["Base Color"].default_value = (*col, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Specular IOR Level"].default_value = 0.5
        if coat > 0.0:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = 0.08
        if emit:
            bsdf.inputs["Emission Color"].default_value = (*hex_lin(emit), 1.0)
            bsdf.inputs["Emission Strength"].default_value = strength
        material.diffuse_color = (*col, 1.0)
        material.use_backface_culling = False
        MAT[name] = material
    return MAT


# ---------------------------------------------------------------------------
# Geometry accumulator
# ---------------------------------------------------------------------------
_ICO_CACHE = {}


def _ico_data(subdiv):
    if subdiv not in _ICO_CACHE:
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
        bm.verts.index_update()
        verts = [v.co.copy() for v in bm.verts]
        faces = [tuple(v.index for v in f.verts) for f in bm.faces]
        bm.free()
        _ICO_CACHE[subdiv] = (verts, faces)
    return _ICO_CACHE[subdiv]


BOX_FACES = (
    ("bottom", ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
    ("top", ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
    ("front", ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),   # -Y
    ("right", ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),   # +X
    ("back", ((1, 1, 0), (0, 1, 0), (0, 1, 1), (1, 1, 1))),    # +Y
    ("left", ((0, 1, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1))),    # -X
)


class MeshBuilder:
    """Accumulates flat-shaded polygons with a material name per face."""

    def __init__(self, name="part"):
        self.name = name
        self.verts = []
        self.faces = []
        self.fmats = []

    # -- low level ---------------------------------------------------------
    def add(self, pts, faces, mat):
        off = len(self.verts)
        self.verts.extend(Vector(p) for p in pts)
        for f in faces:
            self.faces.append(tuple(i + off for i in f))
            self.fmats.append(mat)

    def add_multi(self, pts, faces_mats):
        off = len(self.verts)
        self.verts.extend(Vector(p) for p in pts)
        for f, m in faces_mats:
            self.faces.append(tuple(i + off for i in f))
            self.fmats.append(m)

    def quad(self, a, b, c, d, mat):
        self.add([a, b, c, d], [(0, 1, 2, 3)], mat)

    def tri(self, a, b, c, mat):
        self.add([a, b, c], [(0, 1, 2)], mat)

    def _pick(self, mat, key):
        if isinstance(mat, str):
            return mat
        return mat.get(key, mat.get("all"))

    # -- boxes and beams ---------------------------------------------------
    def box(self, M, center, size, mat, skip=()):
        cx, cy, cz = center
        sx, sy, sz = size
        xs = (cx - sx * 0.5, cx + sx * 0.5)
        ys = (cy - sy * 0.5, cy + sy * 0.5)
        zs = (cz - sz * 0.5, cz + sz * 0.5)
        pts = []
        index = {}
        k = 0
        for ix in (0, 1):
            for iy in (0, 1):
                for iz in (0, 1):
                    index[(ix, iy, iz)] = k
                    k += 1
                    pts.append(M @ Vector((xs[ix], ys[iy], zs[iz])))
        for key, corners in BOX_FACES:
            if key in skip:
                continue
            self.add(pts, [tuple(index[c] for c in corners)], self._pick(mat, key))

    def beam(self, M, p1, p2, w, t, mat, up=(0.0, 0.0, 1.0)):
        a = Vector(p1)
        b = Vector(p2)
        axis = b - a
        length = axis.length
        if length < 1e-9:
            return
        upv = Vector(up)
        if abs(axis.normalized().dot(upv.normalized())) > 0.985:
            upv = Vector((0.0, 1.0, 0.0))
        F = M @ frame_matrix(a, axis, upv)
        self.box(F, (length * 0.5, 0.0, 0.0), (length, w, t), mat)

    # -- cylinders and lathes ---------------------------------------------
    def cyl(self, M, p1, p2, r1, r2, sides, mat, mat_top=None, mat_bottom=None, phase=0.0, up=None):
        a = Vector(p1)
        b = Vector(p2)
        axis = b - a
        length = axis.length
        if up is None:
            upv = Vector((0.0, 0.0, 1.0)) if abs(axis.normalized().z) < 0.985 else Vector((1.0, 0.0, 0.0))
        else:
            upv = Vector(up)
        F = M @ frame_matrix(a, upv, axis)
        rings = []
        for r, z in ((r1, 0.0), (r2, length)):
            if r < 1e-7:
                rings.append([F @ Vector((0.0, 0.0, z))])
            else:
                rings.append([F @ Vector((r * cos(phase + TWO_PI * i / sides), r * sin(phase + TWO_PI * i / sides), z))
                              for i in range(sides)])
        self._loft_rings(rings[0], rings[1], lambda i, j: mat)
        if mat_top:
            top = rings[1]
            if len(top) > 1:
                self.add(top, [tuple(range(len(top)))], mat_top)
            else:
                self.add(top, [tuple(range(len(rings[0])))], mat_top)
        if mat_bottom:
            bot = rings[0]
            if len(bot) > 1:
                self.add(bot, [tuple(range(len(bot) - 1, -1, -1))], mat_bottom)

    def _loft_rings(self, ring_a, ring_b, mat_fn):
        """Connect two rings (same vertex count, or one is an apex)."""
        na, nb = len(ring_a), len(ring_b)
        n = max(na, nb)
        pts = list(ring_a) + list(ring_b)
        if na == nb:
            for i in range(n):
                j = (i + 1) % n
                self.add_multi(pts, [((i, j, n + j, n + i), mat_fn(i, 0))])
        elif nb == 1:
            for i in range(n):
                j = (i + 1) % n
                self.add_multi(pts, [((i, j, na), mat_fn(i, 0))])
        elif na == 1:
            for i in range(n):
                j = (i + 1) % n
                self.add_multi(pts, [((0, 1 + j, 1 + i), mat_fn(i, 0))])
        else:
            raise ValueError("ring mismatch")

    def lathe(self, M, origin, profile, sides, mat_fn, phase=0.0, cap_bottom=None, cap_top=None, up=(0.0, 0.0, 1.0)):
        """profile: [(r, z), ...] bottom to top, CCW ring in local XY."""
        F = M @ frame_matrix(origin, up, Z_AXIS) if tuple(up) != (0.0, 0.0, 1.0) else M @ Matrix.Translation(Vector(origin))
        rings = []
        for r, z in profile:
            if r < 1e-7:
                rings.append([F @ Vector((0.0, 0.0, z))])
            else:
                rings.append([F @ Vector((r * cos(phase + TWO_PI * i / sides), r * sin(phase + TWO_PI * i / sides), z))
                              for i in range(sides)])
        for bi in range(len(rings) - 1):
            self._loft_rings(rings[bi], rings[bi + 1], lambda i, j, b=bi: mat_fn(b, i))
        if cap_bottom and len(rings[0]) > 1:
            self.add(rings[0], [tuple(range(len(rings[0]) - 1, -1, -1))], cap_bottom)
        if cap_top and len(rings[-1]) > 1:
            self.add(rings[-1], [tuple(range(len(rings[-1])))], cap_top)
        return rings

    def prism(self, M, poly, z0, z1, mat_side, mat_top=None, mat_bottom=None, side_mats=None):
        """Extrude a CCW XY polygon from z0 to z1."""
        n = len(poly)
        pts = [M @ Vector((x, y, z0)) for x, y in poly] + [M @ Vector((x, y, z1)) for x, y in poly]
        for i in range(n):
            j = (i + 1) % n
            side = mat_side if side_mats is None else side_mats[i % len(side_mats)]
            self.add(pts, [(i, j, n + j, n + i)], side)
        if mat_top:
            self.add(pts, [tuple(range(n, 2 * n))], mat_top)
        if mat_bottom:
            self.add(pts, [tuple(range(n - 1, -1, -1))], mat_bottom)

    # -- faceted blobs -----------------------------------------------------
    def ico(self, M, center, radii, subdiv, mat, jitter=0.0, seed=0.0, mat_fn=None, rot=None):
        unit_v, unit_f = _ico_data(subdiv)
        c = Vector(center)
        rx, ry, rz = radii
        pts = []
        for i, v in enumerate(unit_v):
            k = 1.0 + jitter * (2.0 * hash01(seed, i * 1.37) - 1.0)
            p = Vector((v.x * rx * k, v.y * ry * k, v.z * rz * k))
            if rot is not None:
                p = rot @ p
            pts.append(M @ (c + p))
        off = len(self.verts)
        self.verts.extend(pts)
        for fi, f in enumerate(unit_f):
            if mat_fn is not None:
                ctr = (pts[f[0]] + pts[f[1]] + pts[f[2]]) / 3.0
                m = mat_fn(fi, ctr, f)
            else:
                m = mat
            self.faces.append(tuple(off + i for i in f))
            self.fmats.append(m)

    # -- flat ribbons ------------------------------------------------------
    def ribbon(self, points, width, normal, mat, double=False):
        """Flat strip along a polyline, facing `normal`; segments are not mitred."""
        nrm = Vector(normal).normalized()
        pts = [Vector(p) for p in points]
        hw = width * 0.5
        for a, b in zip(pts[:-1], pts[1:]):
            d = b - a
            if d.length < 1e-9:
                continue
            side = d.normalized().cross(nrm).normalized() * hw
            self.add([a + side, a - side, b - side, b + side], [(0, 1, 2, 3)], mat)
            if double:
                self.add([a + side, a - side, b - side, b + side], [(3, 2, 1, 0)], mat)

    def bar(self, p, q, width, mat, z=None, double=False):
        a = Vector((p[0], p[1], p[2] if len(p) > 2 else z))
        b = Vector((q[0], q[1], q[2] if len(q) > 2 else z))
        self.ribbon([a, b], width, Z_AXIS, mat, double=double)

    def annulus(self, M, r_in, r_out, z, sides, mat, phase=0.0, mat_fn=None, inner_side=None, outer_side=None, z0=None):
        """Flat (or extruded) polygonal ring facing +Z."""
        cx = 0.0
        pts = []
        for i in range(sides):
            a = phase + TWO_PI * i / sides
            pts.append((r_out * cos(a), r_out * sin(a)))
        for i in range(sides):
            a = phase + TWO_PI * i / sides
            pts.append((r_in * cos(a), r_in * sin(a)))
        P = [M @ Vector((x, y, z)) for x, y in pts]
        for i in range(sides):
            j = (i + 1) % sides
            m = mat if mat_fn is None else mat_fn(i)
            self.add(P, [(sides + i, i, j, sides + j)], m)
        if z0 is not None:
            for i in range(sides):
                j = (i + 1) % sides
                a0 = phase + TWO_PI * i / sides
                a1 = phase + TWO_PI * j / sides
                ob0 = M @ Vector((r_out * cos(a0), r_out * sin(a0), z0))
                ob1 = M @ Vector((r_out * cos(a1), r_out * sin(a1), z0))
                ot0 = P[i]
                ot1 = P[j]
                if outer_side:
                    self.add([ob0, ob1, ot1, ot0], [(0, 1, 2, 3)], outer_side)
                ib0 = M @ Vector((r_in * cos(a0), r_in * sin(a0), z0))
                ib1 = M @ Vector((r_in * cos(a1), r_in * sin(a1), z0))
                it0 = P[sides + i]
                it1 = P[sides + j]
                if inner_side:
                    self.add([ib0, ib1, it1, it0], [(0, 1, 2, 3)], inner_side)

    # -- finalise ----------------------------------------------------------
    def build(self, name, collection, parent=None, matrix=None, props=None):
        mesh = bpy.data.meshes.new(name + "_mesh")
        mesh.from_pydata([tuple(v) for v in self.verts], [], [list(f) for f in self.faces])
        mesh.update(calc_edges=True)
        used = []
        for m in self.fmats:
            if m not in used:
                used.append(m)
        for m in used:
            mesh.materials.append(MAT[m])
        midx = {m: i for i, m in enumerate(used)}
        for poly, m in zip(mesh.polygons, self.fmats):
            poly.material_index = midx[m]
            poly.use_smooth = False
        mesh.validate(verbose=False)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        if parent is not None:
            obj.parent = parent
            obj.matrix_parent_inverse = Matrix.Identity(4)
        if matrix is not None:
            obj.matrix_basis = matrix
        if props:
            for key, value in props.items():
                obj[key] = value
        return obj


def tri_count(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)
