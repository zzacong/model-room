"""Geometry and material helpers for The Cutaway Spire (bpy-dependent).

Everything is flat shaded low-poly: every face owns its vertices inside a
`MB` mesh builder, so normals stay crisp and the triangle count is explicit.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import tower_spec as spec


# =========================================================================== colour / materials
def hex_to_linear(hex_color: str):
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def hex_to_linear_rgba(hex_color: str):
    r, g, b = hex_to_linear(hex_color)
    return (r, g, b, 1.0)


_MATS: dict[str, bpy.types.Material] = {}


def get_mat(name: str) -> bpy.types.Material:
    if name in _MATS:
        return _MATS[name]
    if name not in spec.PALETTE:
        raise KeyError(f"palette entry missing: {name}")
    base_hex, metallic, roughness, emis = spec.PALETTE[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    base = hex_to_linear_rgba(base_hex)
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emis is not None:
        ehex, estr = emis
        bsdf.inputs["Emission Color"].default_value = hex_to_linear_rgba(ehex)
        bsdf.inputs["Emission Strength"].default_value = estr
    mat.diffuse_color = base
    mat.metallic = metallic
    mat.roughness = roughness
    mat.use_backface_culling = False
    _MATS[name] = mat
    return mat


# =========================================================================== transforms
def T(x=0.0, y=0.0, z=0.0) -> Matrix:
    return Matrix.Translation((x, y, z))


def RZ(deg: float) -> Matrix:
    return Matrix.Rotation(math.radians(deg), 4, "Z")


def RY(deg: float) -> Matrix:
    return Matrix.Rotation(math.radians(deg), 4, "Y")


def RX(deg: float) -> Matrix:
    return Matrix.Rotation(math.radians(deg), 4, "X")


def SC(x=1.0, y=None, z=None) -> Matrix:
    y = x if y is None else y
    z = x if z is None else z
    return Matrix.Diagonal((x, y, z, 1.0))


def frame(loc=(0, 0, 0), rz=0.0, rx=0.0, ry=0.0, s=1.0) -> Matrix:
    return T(*loc) @ RZ(rz) @ RY(ry) @ RX(rx) @ SC(s)


# =========================================================================== polyhedra tables
_PHI = (1.0 + math.sqrt(5.0)) / 2.0
_ICO_V = [(-1, _PHI, 0), (1, _PHI, 0), (-1, -_PHI, 0), (1, -_PHI, 0),
          (0, -1, _PHI), (0, 1, _PHI), (0, -1, -_PHI), (0, 1, -_PHI),
          (_PHI, 0, -1), (_PHI, 0, 1), (-_PHI, 0, -1), (-_PHI, 0, 1)]
_ICO_F = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
          (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
          (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
          (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]


def _unit(v):
    n = math.sqrt(sum(c * c for c in v))
    return (v[0] / n, v[1] / n, v[2] / n)


def _icosphere_geo(subdiv: int):
    verts = [_unit(v) for v in _ICO_V]
    faces = list(_ICO_F)
    for _ in range(max(0, subdiv - 1)):
        cache = {}
        new_faces = []

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                va, vb = verts[a], verts[b]
                verts.append(_unit(((va[0] + vb[0]) * 0.5, (va[1] + vb[1]) * 0.5, (va[2] + vb[2]) * 0.5)))
                cache[key] = len(verts) - 1
            return cache[key]

        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new_faces += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = new_faces
    return verts, faces


def icosphere_geo(subdiv: int):
    if subdiv not in _ICO_CACHE:
        _ICO_CACHE[subdiv] = _icosphere_geo(subdiv)
    return _ICO_CACHE[subdiv]


_ICO_CACHE: dict[int, tuple] = {}
_OCTA_V = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
_OCTA_F = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
           (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]


def _basis(w: Vector):
    ref = Vector((0.0, 0.0, 1.0)) if abs(w.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = w.cross(ref).normalized()
    v = w.cross(u)
    return u, v


# =========================================================================== mesh builder
class MB:
    """Flat-shaded mesh builder with a transform stack and per-face materials."""

    def __init__(self):
        self.v: list[tuple[float, float, float]] = []
        self.f: list[tuple[int, ...]] = []
        self.fm: list[int] = []
        self.mats: list[str] = []
        self.xf: Matrix | None = None
        self._stack: list[Matrix | None] = []

    # ----- transform stack
    def push(self, m: Matrix):
        self._stack.append(self.xf)
        self.xf = m if self.xf is None else self.xf @ m
        return self

    def pop(self):
        self.xf = self._stack.pop()
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.pop()

    # ----- low level
    def _mi(self, name: str) -> int:
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def _pt(self, p) -> tuple[float, float, float]:
        v = Vector(p)
        if self.xf is not None:
            v = self.xf @ v
        return (v.x, v.y, v.z)

    def poly(self, pts, mat: str):
        if len(pts) < 3:
            return
        base = len(self.v)
        for p in pts:
            self.v.append(self._pt(p))
        self.f.append(tuple(range(base, base + len(pts))))
        self.fm.append(self._mi(mat))

    def tri(self, a, b, c, mat: str):
        self.poly((a, b, c), mat)

    def quad(self, a, b, c, d, mat: str):
        self.poly((a, b, c, d), mat)

    # ----- primitives (local space of the current transform)
    def box(self, center, size, mat: str, rot=None, face_mats: dict | None = None):
        """Axis box (optionally rotated about its centre) with 6 outward quads."""
        cx, cy, cz = center
        sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        rm = rot.to_3x3() if rot is not None else None
        c = Vector((cx, cy, cz))

        def P(x, y, z):
            v = Vector((x, y, z))
            if rm is not None:
                v = rm @ v
            return c + v

        fm = face_mats or {}
        m_side = mat
        faces = {
            "+x": [P(sx, -sy, -sz), P(sx, sy, -sz), P(sx, sy, sz), P(sx, -sy, sz)],
            "-x": [P(-sx, sy, -sz), P(-sx, -sy, -sz), P(-sx, -sy, sz), P(-sx, sy, sz)],
            "+y": [P(sx, sy, -sz), P(-sx, sy, -sz), P(-sx, sy, sz), P(sx, sy, sz)],
            "-y": [P(-sx, -sy, -sz), P(sx, -sy, -sz), P(sx, -sy, sz), P(-sx, -sy, sz)],
            "+z": [P(-sx, -sy, sz), P(sx, -sy, sz), P(sx, sy, sz), P(-sx, sy, sz)],
            "-z": [P(-sx, sy, -sz), P(sx, sy, -sz), P(sx, -sy, -sz), P(-sx, -sy, -sz)],
        }
        for key, pts in faces.items():
            self.quad(*pts, fm.get(key, m_side))

    def box_mm(self, lo, hi, mat: str, face_mats: dict | None = None):
        """Axis box from min/max corners."""
        c = [(lo[i] + hi[i]) * 0.5 for i in range(3)]
        s = [hi[i] - lo[i] for i in range(3)]
        self.box(c, s, mat, face_mats=face_mats)

    def cyl(self, p0, p1, r0: float, r1: float, n: int, mat: str, cap0=None, cap1=None,
            phase: float = 0.0, face_mats_by_angle=None):
        """Capped frustum from p0 (radius r0) to p1 (radius r1). r=0 gives a cone tip."""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        if d.length < 1e-9:
            return
        w = d.normalized()
        u, v = _basis(w)
        ring0, ring1 = [], []
        for i in range(n):
            a = phase + 2.0 * math.pi * i / n
            off = u * (math.cos(a) * 1.0) + v * (math.sin(a) * 1.0)
            ring0.append(p0 + off * r0)
            ring1.append(p1 + off * r1)
        for i in range(n):
            j = (i + 1) % n
            m = mat
            if face_mats_by_angle is not None:
                m = face_mats_by_angle(i)
            if r0 <= 1e-9:
                self.tri(p0, ring1[j], ring1[i], m)
            elif r1 <= 1e-9:
                self.tri(ring0[i], ring0[j], p1, m)
            else:
                self.quad(ring0[i], ring0[j], ring1[j], ring1[i], m)
        if cap0 is not None and r0 > 1e-9:
            self.poly(list(reversed(ring0)), cap0)
        if cap1 is not None and r1 > 1e-9:
            self.poly(ring1, cap1)

    def icosphere(self, center, r, mat: str, subdiv: int = 1, scale=(1.0, 1.0, 1.0), rot=None):
        if subdiv not in _ICO_CACHE:
            _ICO_CACHE[subdiv] = _icosphere_geo(subdiv)
        verts, faces = _ICO_CACHE[subdiv]
        rm = rot.to_3x3() if rot is not None else None
        c = Vector(center)

        def P(v):
            q = Vector((v[0] * r * scale[0], v[1] * r * scale[1], v[2] * r * scale[2]))
            if rm is not None:
                q = rm @ q
            return c + q

        for a, b, cc in faces:
            self.tri(P(verts[a]), P(verts[b]), P(verts[cc]), mat)

    def octa(self, center, radii, mat: str, rot=None):
        """Octahedron (bipyramid) with half-extents radii (x, y, z)."""
        rm = rot.to_3x3() if rot is not None else None
        c = Vector(center)
        rx, ry, rz = radii

        def P(v):
            q = Vector((v[0] * rx, v[1] * ry, v[2] * rz))
            if rm is not None:
                q = rm @ q
            return c + q

        for a, b, cc in _OCTA_F:
            self.tri(P(_OCTA_V[a]), P(_OCTA_V[b]), P(_OCTA_V[cc]), mat)

    def torus(self, center, R: float, r: float, nmaj: int, nmin: int, mat: str, rot=None):
        rm = rot.to_3x3() if rot is not None else None
        c = Vector(center)
        grid = []
        for i in range(nmaj):
            th = 2.0 * math.pi * i / nmaj
            ring = []
            for j in range(nmin):
                ph = 2.0 * math.pi * j / nmin
                rr = R + r * math.cos(ph)
                q = Vector((rr * math.cos(th), rr * math.sin(th), r * math.sin(ph)))
                if rm is not None:
                    q = rm @ q
                ring.append(c + q)
            grid.append(ring)
        for i in range(nmaj):
            i2 = (i + 1) % nmaj
            for j in range(nmin):
                j2 = (j + 1) % nmin
                self.quad(grid[i][j], grid[i2][j], grid[i2][j2], grid[i][j2], mat)

    def disc(self, center, r: float, n: int, mat: str, up: bool = True, phase: float = 0.0,
             inner: float = 0.0):
        """Flat disc or annulus in the XY plane centred at `center`."""
        cx, cy, cz = center
        outer = [(cx + r * math.cos(phase + 2 * math.pi * i / n),
                  cy + r * math.sin(phase + 2 * math.pi * i / n), cz) for i in range(n)]
        if inner <= 0.0:
            pts = outer if up else list(reversed(outer))
            self.poly(pts, mat)
            return
        inn = [(cx + inner * math.cos(phase + 2 * math.pi * i / n),
                cy + inner * math.sin(phase + 2 * math.pi * i / n), cz) for i in range(n)]
        for i in range(n):
            j = (i + 1) % n
            if up:
                self.quad(inn[i], outer[i], outer[j], inn[j], mat)
            else:
                self.quad(outer[i], inn[i], inn[j], outer[j], mat)


# =========================================================================== bpy mesh helpers
def make_object(name: str, mb: MB, collection: bpy.types.Collection,
                matrix: Matrix | None = None) -> bpy.types.Object:
    """Create a flat-shaded mesh object from a MB and link it into `collection`."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(mb.v, [], mb.f)
    for m in mb.mats:
        mesh.materials.append(get_mat(m))
    for poly, mi in zip(mesh.polygons, mb.fm):
        poly.material_index = mi
        poly.use_smooth = False
    mesh.update()
    mesh.validate(verbose=False)
    obj = bpy.data.objects.new(name, mesh)
    if matrix is not None:
        obj.matrix_world = matrix
    collection.objects.link(obj)
    return obj


def mesh_from_pydata(name: str, verts, faces, face_mats, mats, collection, matrix=None):
    """Shared-vertex mesh (used for closed solids that feed Booleans)."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for m in mats:
        mesh.materials.append(get_mat(m))
    idx = {m: i for i, m in enumerate(mats)}
    for poly, m in zip(mesh.polygons, face_mats):
        poly.material_index = idx[m]
        poly.use_smooth = False
    mesh.update()
    mesh.validate(verbose=False)
    obj = bpy.data.objects.new(name, mesh)
    if matrix is not None:
        obj.matrix_world = matrix
    collection.objects.link(obj)
    return obj


def recalc_normals_outward(mesh: bpy.types.Mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def edge_face_histogram(mesh: bpy.types.Mesh) -> dict[int, int]:
    """Count edges by number of adjacent faces (via polygons)."""
    counts: dict[tuple[int, int], int] = {}
    for poly in mesh.polygons:
        vs = list(poly.vertices)
        for k in range(len(vs)):
            a, b = vs[k], vs[(k + 1) % len(vs)]
            key = (a, b) if a < b else (b, a)
            counts[key] = counts.get(key, 0) + 1
    hist: dict[int, int] = {}
    for c in counts.values():
        hist[c] = hist.get(c, 0) + 1
    return hist


def aim_object(obj, target):
    """Point an object's -Z axis at a world location (camera/light convention)."""
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
