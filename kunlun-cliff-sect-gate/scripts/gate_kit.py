"""Shared geometry + material helpers for the Kunlun Cliff Sect Gate builder.

Pure procedural low-poly kit: a face-material mesh builder (MB), boxes, prisms,
tubes, faceted icospheres, octahedra, plus the two Chinese roof generators
(hipped cap for the paifang bays and full hip-and-gable xieshan for the hall).
Every face is flat-shaded and triangulated with bmesh so scene.blend and
model.glb carry the same triangle census.
"""
import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

TAU = 2.0 * math.pi
RAD = math.radians

# name -> Blender material, filled by build_gate.py through mk()
MAT = {}


def lin(hx, alpha=1.0):
    h = hx.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], alpha)


def make_mat(name, hexc, rough=0.62, metal=0.0, emit=None, emit_strength=0.0, spec=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = lin(hexc)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit is not None and emit_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = lin(emit)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    if spec is not None and "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    mat.diffuse_color = lin(hexc)
    mat["hex"] = hexc
    return mat


def mk(name, hexc, rough=0.62, metal=0.0, emit=None, emit_strength=0.0, **kw):
    MAT[name] = make_mat(name, hexc, rough, metal, emit, emit_strength, **kw)
    return MAT[name]


class MB:
    """Vertex + (indices, material-name) face accumulator."""

    def __init__(self):
        self.v = []
        self.f = []
        self._cache = {}

    def add(self, p, key=None):
        if key is not None:
            hit = self._cache.get(key)
            if hit is not None:
                return hit
            idx = self.add(p)
            self._cache[key] = idx
            return idx
        self.v.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.v) - 1

    def face(self, idx, mat):
        self.f.append((tuple(idx), mat))

    def tri_count(self):
        return sum(len(f) - 2 for f, _ in self.f)

    def merge(self, other, M=None):
        base = len(self.v)
        if M is None:
            self.v.extend(other.v)
        else:
            for p in other.v:
                q = M @ Vector(p)
                self.v.append((q.x, q.y, q.z))
        for idx, mat in other.f:
            self.f.append((tuple(i + base for i in idx), mat))
        return self

    def build(self, name, coll, *, parent=None, location=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0),
              recalc=True, quiet=True):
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
        obj.rotation_euler = Euler(rot, "XYZ")
        if parent is not None:
            obj.parent = parent
        if not quiet:
            print(f"  built {name}: {len(mesh.vertices)} verts, {len(mesh.polygons)} tris, mats {mats}")
        return obj


# ---------------------------------------------------------------------------
# primitives
# ---------------------------------------------------------------------------
def mb_box(mb, center, size, mat, *, rot_z=0.0, M=None, top_mat=None, bottom_mat=None,
           front_mat=None, back_mat=None, left_mat=None, right_mat=None,
           skip_bottom=False, skip_top=False, skip_sides=False,
           top_scale=1.0, top_shift=(0.0, 0.0), skip=()):
    cx, cy, cz = center
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c, s = math.cos(rot_z), math.sin(rot_z)
    corners = []
    for dz_i, dz in enumerate((-sz, sz)):
        k = top_scale if dz_i == 1 else 1.0
        shx, shy = top_shift if dz_i == 1 else (0.0, 0.0)
        for dy in (-1, 1):
            for dx in (-1, 1):
                lx, ly = dx * sx * k + shx, dy * sy * k + shy
                px = cx + lx * c - ly * s
                py = cy + lx * s + ly * c
                p = Vector((px, py, cz + dz))
                if M is not None:
                    p = M @ p
                corners.append(mb.add(p))
    b = corners  # index = dx + 2*dy + 4*dz with dx,dy in {0(-),1(+)}
    top = top_mat or mat
    bot = bottom_mat or mat
    fr = front_mat or mat
    bk = back_mat or mat
    lf = left_mat or mat
    rt = right_mat or mat
    if not skip_bottom and "bottom" not in skip:
        mb.face((b[0], b[2], b[3], b[1]), bot)
    if not skip_top and "top" not in skip:
        mb.face((b[4], b[5], b[7], b[6]), top)
    if not skip_sides and not skip:
        if "front" not in skip:
            mb.face((b[0], b[1], b[5], b[4]), fr)   # -y
        if "back" not in skip:
            mb.face((b[2], b[6], b[7], b[3]), bk)   # +y
        if "left" not in skip:
            mb.face((b[0], b[4], b[6], b[2]), lf)   # -x
        if "right" not in skip:
            mb.face((b[1], b[3], b[7], b[5]), rt)   # +x
    return b


def mb_prism(mb, poly, z0, z1, mat, *, top_mat=None, bottom_mat=None, side_mat=None, skip_bottom=False):
    """Extrude a CCW 2D polygon (list of (x, y)) from z0 to z1."""
    bot = [mb.add((x, y, z0)) for x, y in poly]
    top = [mb.add((x, y, z1)) for x, y in poly]
    n = len(poly)
    if not skip_bottom:
        mb.face(tuple(reversed(bot)), bottom_mat or mat)
    mb.face(tuple(top), top_mat or mat)
    sm = side_mat or mat
    for i in range(n):
        j = (i + 1) % n
        mb.face((bot[i], bot[j], top[j], top[i]), sm)
    return bot, top


def _basis(axis):
    a = Vector(axis).normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(a.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = a.cross(ref)
    if u.length < 1e-6:
        u = a.cross(Vector((0.0, 1.0, 0.0)))
    u.normalize()
    v = a.cross(u).normalized()
    return u, v


def mb_tube(mb, pts, radii, sides, mats, *, phase=0.0, cap_start=True, cap_end=True,
            squash=1.0, up_hint=None, M=None):
    """Faceted tube through pts. mats: one name or list (len = len(pts)-1)."""
    pts = [Vector(p) for p in pts]
    if isinstance(radii, (int, float)):
        radii = [radii] * len(pts)
    elif len(radii) == len(pts) - 1:
        radii = list(radii) + [radii[-1]]
    if isinstance(mats, str):
        mats = [mats] * (len(pts) - 1)
    rings = []
    n = len(pts)
    prev_u = None
    for i, p in enumerate(pts):
        if i == 0:
            axis = pts[1] - pts[0]
        elif i == n - 1:
            axis = pts[-1] - pts[-2]
        else:
            axis = (pts[i + 1] - pts[i - 1])
        if axis.length < 1e-9:
            axis = Vector((0, 0, 1))
        if up_hint is not None and prev_u is not None:
            u = prev_u - axis.normalized() * prev_u.dot(axis.normalized())
            if u.length < 1e-6:
                u, _ = _basis(axis)
            u.normalize()
            v = axis.normalized().cross(u).normalized()
        else:
            u, v = _basis(axis)
        prev_u = u
        ring = []
        for k in range(sides):
            a = phase + TAU * k / sides
            q = p + u * (math.cos(a) * radii[i]) + v * (math.sin(a) * radii[i] * squash)
            if M is not None:
                q = M @ q
            ring.append(mb.add(q))
        rings.append(ring)
    for i in range(n - 1):
        mi = mats[min(i, len(mats) - 1)]
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.face((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]), mi)
    if cap_start:
        mb.face(tuple(reversed(rings[0])), mats[0])
    if cap_end:
        mb.face(tuple(rings[-1]), mats[-1])
    return rings


_ICO_CACHE = {}


def ico_template(subdiv=1):
    if subdiv in _ICO_CACHE:
        return _ICO_CACHE[subdiv]
    t = (1.0 + 5.0 ** 0.5) / 2.0
    raw = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
           (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    verts = [Vector(v).normalized() for v in raw]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
             (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
             (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for _ in range(subdiv):
        cache = {}
        new_faces = []

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                cache[key] = len(verts)
                verts.append(((verts[a] + verts[b]) * 0.5).normalized())
            return cache[key]

        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new_faces += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = new_faces
    _ICO_CACHE[subdiv] = (verts, faces)
    return verts, faces


def mb_ico(mb, center, radii, subdiv=1, mat_fn=None, mat="X", rng=None, jitter=0.0, rot_z=0.0,
           clamp=None, M=None):
    verts, faces = ico_template(subdiv)
    rx, ry, rz = radii if isinstance(radii, (tuple, list)) else (radii, radii, radii)
    c, s = math.cos(rot_z), math.sin(rot_z)
    ctr = Vector(center)
    ids = []
    for k, v in enumerate(verts):
        j = 1.0 + (rng.uniform(-jitter, jitter) if (rng is not None and jitter > 0.0) else 0.0)
        x, y, z = v.x * rx * j, v.y * ry * j, v.z * rz * j
        px, py = ctr.x + x * c - y * s, ctr.y + x * s + y * c
        pz = ctr.z + z
        if clamp is not None:
            px, py, pz = clamp(px, py, pz)
        p = Vector((px, py, pz))
        if M is not None:
            p = M @ p
        ids.append(mb.add(p))
    for a, b, c2 in faces:
        fa, fb, fc = Vector(mb.v[ids[a]]), Vector(mb.v[ids[b]]), Vector(mb.v[ids[c2]])
        nrm = (fb - fa).cross(fc - fa)
        if nrm.length > 1e-12:
            nrm.normalize()
        cen = (fa + fb + fc) / 3.0
        m = mat_fn(cen, nrm) if mat_fn is not None else mat
        mb.face((ids[a], ids[b], ids[c2]), m)
    return ids


def mb_octa(mb, center, radii, mat, rot_z=0.0, mat_top=None):
    cx, cy, cz = center
    rx, ry, rz = radii
    c, s = math.cos(rot_z), math.sin(rot_z)

    def P(x, y, z):
        return (cx + x * c - y * s, cy + x * s + y * c, cz + z)

    top = mb.add(P(0, 0, rz))
    bot = mb.add(P(0, 0, -rz))
    ring = [mb.add(P(rx, 0, 0)), mb.add(P(0, ry, 0)), mb.add(P(-rx, 0, 0)), mb.add(P(0, -ry, 0))]
    for i in range(4):
        j = (i + 1) % 4
        mb.face((top, ring[i], ring[j]), mat_top or mat)
        mb.face((bot, ring[j], ring[i]), mat)
    return top, bot


def mb_quad(mb, a, b, c, d, mat):
    i = [mb.add(p) for p in (a, b, c, d)]
    mb.face(tuple(i), mat)
    return i


def mb_ribbon(mb, left_pts, right_pts, mat, close_sides=False):
    """Ribbon between two polylines of equal length (quads)."""
    L = [mb.add(p) for p in left_pts]
    R = [mb.add(p) for p in right_pts]
    for i in range(len(L) - 1):
        mb.face((L[i], R[i], R[i + 1], L[i + 1]), mat)
    return L, R


# ---------------------------------------------------------------------------
# Chinese roofs
# ---------------------------------------------------------------------------
def _lerp(a, b, t):
    return a + (b - a) * t


def _key(p):
    return (round(p[0], 4), round(p[1], 4), round(p[2], 4))


def _eave_edge(a, b, cx, cy, z_e, lift, side_y, s):
    """Point on the front (side_y=-1) or back (+1) eave edge, column s in [-1, 1]."""
    f = 1.0 + 0.055 * abs(s) ** 2.6
    return (cx + s * a * f, cy + side_y * b * f, z_e + lift * abs(s) ** 2.4)


def _eave_end(a, b, cx, cy, z_e, lift, side_x, s):
    """Point on the right (side_x=+1) or left (-1) eave end, column s (along Y) in [-1, 1]."""
    f = 1.0 + 0.055 * abs(s) ** 2.6
    return (cx + side_x * a * f, cy + s * b * f, z_e + lift * abs(s) ** 2.4)


def _eave_ring(mb, P_side, P_end, seg, PV):
    ss = [i / seg for i in range(-seg, seg + 1)]
    ring = []
    ring += [PV(P_side(-1, s, 0.0)) for s in ss]
    ring += [PV(P_end(1, s, 0.0)) for s in ss[1:]]
    ring += [PV(P_side(1, s, 0.0)) for s in reversed(ss[:-1])]
    ring += [PV(P_end(-1, s, 0.0)) for s in ss[-2:0:-1]]
    return ring


def _close_roof_bottom(mb, ring, cx, cy, z_e, mats, thick=0.022, ctr_dz=0.0):
    bot = [mb.add((mb.v[idx][0], mb.v[idx][1], mb.v[idx][2] - thick)) for idx in ring]
    ctr = mb.add((cx, cy, z_e - thick + ctr_dz))
    n = len(ring)
    for k in range(n):
        k2 = (k + 1) % n
        mb.face((ring[k], ring[k2], bot[k2], bot[k]), mats["fascia"])
        mb.face((bot[k], bot[k2], ctr), mats["soffit"])


def add_hip_cap(mb, cx, cy, z_e, a, b, height, ridge_half, lift, seg, n_rows, mats,
                ribs=5, corner_horns=True, chiwen=True, jewel_apex=None, ridge_overhang=0.012):
    """Hipped roof cap with its ridge along X, concave slopes and upturned corners.

    mats: eave, alt, mid, top, fascia, soffit, rib, ridge, hip, ornament, jewel.
    Returns (z_ridge, z_top).
    """
    z_r = z_e + height
    r = ridge_half
    dz = z_r - z_e

    def P(side_y, s, t):
        as_ = abs(s)
        f = 1.0 + 0.055 * as_ ** 2.6
        ex, ey = cx + s * a * f, cy + side_y * b * f
        ez = z_e + lift * as_ ** 2.4
        bx, by = cx + s * r, cy
        x = _lerp(ex, bx, t)
        y = _lerp(ey, by, t)
        z = z_e + lift * as_ ** 2.4 * (1.0 - t) ** 2.6 + dz * t ** 1.45
        return (x, y, z)

    def PV(p):
        return mb.add(p, key=_key(p))

    def P_end(side_x, s, t):
        as_ = abs(s)
        f = 1.0 + 0.055 * as_ ** 2.6
        ex, ey = cx + side_x * a * f, cy + s * b * f
        bx, by = cx + side_x * r, cy
        return (_lerp(ex, bx, t), _lerp(ey, by, t),
                z_e + lift * as_ ** 2.4 * (1.0 - t) ** 2.6 + dz * t ** 1.45)

    ts = [j / n_rows for j in range(n_rows + 1)]
    ss = [i / seg for i in range(-seg, seg + 1)]
    ncol = len(ss) - 1
    # front / back slopes
    for side_y in (-1, 1):
        grid = [[PV(P(side_y, s, t)) for s in ss] for t in ts]
        for j in range(n_rows):
            m = mats["eave"] if j == 0 else (mats["mid"] if j < n_rows - 1 else mats["top"])
            for i in range(ncol):
                m2 = m if (i + j) % 2 == 0 else mats.get("alt", m)
                mb.face((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]), m2)
    # hipped ends: rows from the eave up to the last ring, then fan to the ridge end
    for side_x in (-1, 1):
        R = PV((cx + side_x * r, cy, z_r))
        grid = [[PV(P_end(side_x, s, ts[j])) for s in ss] for j in range(n_rows)]
        for j in range(n_rows - 1):
            m = mats["eave"] if j == 0 else mats["mid"]
            for i in range(ncol):
                mb.face((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]), m)
        for i in range(ncol):
            mb.face((grid[-1][i], grid[-1][i + 1], R), mats["top"])
    ring = _eave_ring(mb, P, P_end, seg, PV)
    _close_roof_bottom(mb, ring, cx, cy, z_e, mats)
    # tile ribs
    if ribs > 0:
        for side_y in (-1, 1):
            for k in range(ribs):
                s = -0.84 + 1.68 * k / max(1, ribs - 1)
                pts = []
                for j in range(n_rows + 1):
                    t = 0.03 + 0.95 * j / n_rows
                    p = P(side_y, s, t)
                    pts.append((p[0], p[1] + side_y * 0.002, p[2] + 0.0075))
                mb_tube(mb, pts, 0.0075, 3, mats["rib"], phase=0.5)
    # four hip ridges with upturned corner horns
    f = 1.055
    for sx in (-1, 1):
        for sy in (-1, 1):
            c0 = Vector((cx + sx * a * f, cy + sy * b * f, z_e + lift))
            c1 = Vector((cx + sx * r, cy, z_r))
            out = Vector((sx, sy, 0.0)).normalized()
            pts = []
            for t in (0.0, 0.45, 0.8, 1.0):
                pts.append(c0.lerp(c1, t) + out * 0.007 + Vector((0, 0, 0.008)))
            mb_tube(mb, pts, [0.011, 0.010, 0.009, 0.008], 4, mats["hip"], phase=math.pi / 4)
            if corner_horns:
                tip = c0 + Vector((sx * 0.042, sy * 0.022, 0.040))
                mid = c0 + Vector((sx * 0.026, sy * 0.013, 0.010))
                mb_tube(mb, [c0 + Vector((sx * 0.006, sy * 0.006, 0.002)), mid, tip], [0.013, 0.010, 0.003], 4, mats["hip"], phase=math.pi / 4)
    # main ridge
    mb_box(mb, (cx, cy, z_r + 0.010), (2 * r + 2 * ridge_overhang, 0.036, 0.036), mats["ridge"], top_mat=mats["ornament"])
    top_z = z_r + 0.028
    if chiwen:
        for sx in (-1, 1):
            base = Vector((cx + sx * (r + ridge_overhang - 0.008), cy, z_r + 0.008))
            pts = [base, base + Vector((sx * 0.020, 0, 0.018)), base + Vector((sx * 0.018, 0, 0.040)),
                   base + Vector((-sx * 0.004, 0, 0.052))]
            mb_tube(mb, pts, [0.014, 0.012, 0.009, 0.005], 4, mats["ornament"], phase=math.pi / 4)
            top_z = max(top_z, base.z + 0.052)
    if jewel_apex is not None:
        rz = max(0.016, jewel_apex - (z_r + 0.022))
        mb_octa(mb, (cx, cy, z_r + 0.022), (0.024, 0.024, rz), mats["jewel"], mat_top=mats["ornament"])
        top_z = max(top_z, jewel_apex)
    return z_r, top_z


def add_xieshan_roof(mb, cx, cy, z_e, a, b, height, k, lift, seg, mats, ribs=7, n_up=2,
                     jewel_apex=None, chiwen=True, ridge_overhang=0.016):
    """Hip-and-gable (xieshan) roof: hipped skirt on all four sides, four hip
    ridges, two vertical gable triangles at the ridge ends and two upper gable
    slopes. Ridge runs along X. Returns a feature dict."""
    z_r = z_e + height
    r = a * k
    y_g = b * k
    z_g = z_e + (1.0 - k) * height

    def lift_z(s, t):
        return lift * abs(s) ** 2.4 * (1.0 - t) ** 2.6

    def P_side(side_y, s, t):
        as_ = abs(s)
        f = 1.0 + 0.055 * as_ ** 2.6
        ex, ey = cx + s * a * f, cy + side_y * b * f
        bx, by = cx + s * r, cy + side_y * y_g
        return (_lerp(ex, bx, t), _lerp(ey, by, t), z_e + lift_z(s, t) + (z_g - z_e) * t ** 1.4)

    def P_end(side_x, s, t):
        as_ = abs(s)
        f = 1.0 + 0.055 * as_ ** 2.6
        ex, ey = cx + side_x * a * f, cy + s * b * f
        bx, by = cx + side_x * r, cy + s * y_g
        return (_lerp(ex, bx, t), _lerp(ey, by, t), z_e + lift_z(s, t) + (z_g - z_e) * t ** 1.4)

    def P_up(side_y, s, t):
        return (cx + s * r, cy + side_y * y_g * (1.0 - t), z_g + (z_r - z_g) * t ** 1.12)

    def PV(p):
        return mb.add(p, key=_key(p))

    ss = [i / seg for i in range(-seg, seg + 1)]
    ncol = len(ss) - 1
    t_sk = [0.0, 0.5, 1.0]
    for side_y in (-1, 1):
        grid = [[PV(P_side(side_y, s, t)) for s in ss] for t in t_sk]
        for j in range(2):
            m = mats["eave"] if j == 0 else mats["skirt"]
            for i in range(ncol):
                mb.face((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]), m)
    for side_x in (-1, 1):
        grid = [[PV(P_end(side_x, s, t)) for s in ss] for t in t_sk]
        for j in range(2):
            m = mats["eave_end"] if j == 0 else mats["skirt"]
            for i in range(ncol):
                mb.face((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]), m)
    t_up = [j / n_up for j in range(n_up + 1)]
    for side_y in (-1, 1):
        grid = [[PV(P_up(side_y, s, t)) for s in ss] for t in t_up]
        for j in range(n_up):
            m = mats["upper"] if j < n_up - 1 else mats["upper_top"]
            for i in range(ncol):
                mb.face((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]), m)
    for side_x in (-1, 1):
        gt = PV(P_up(-1, side_x, 1.0))                    # apex, shared with both upper planes
        gb = [PV(P_end(side_x, s, 1.0)) for s in ss]      # break line shared with the skirt
        Lp = [PV(P_up(-1, side_x, t)) for t in t_up]
        Rp = [PV(P_up(1, side_x, t)) for t in t_up]
        def gable_face(a, b, c):
            pa, pb, pc = Vector(mb.v[a]), Vector(mb.v[b]), Vector(mb.v[c])
            n = (pb - pa).cross(pc - pa)
            mb.face((a, b, c) if n.x * side_x > 0 else (a, c, b), mats["gable"])
        for i in range(ncol):
            gable_face(gt, gb[i], gb[i + 1])
        # close the gable corners along the upper-plane edges so no T-junctions remain
        for j in range(n_up - 1):
            gable_face(gt, Rp[j], Rp[j + 1])
            gable_face(gt, Lp[j + 1], Lp[j])
    ring = _eave_ring(mb, P_side, P_end, seg, PV)
    _close_roof_bottom(mb, ring, cx, cy, z_e, mats, ctr_dz=0.0)
    # tile ribs
    if ribs > 0:
        for side_y in (-1, 1):
            for kk in range(ribs):
                s = -0.84 + 1.68 * kk / max(1, ribs - 1)
                pts = []
                for t in (0.03, 0.5, 0.97):
                    p = P_side(side_y, s, t)
                    pts.append((p[0], p[1] + side_y * 0.002, p[2] + 0.007))
                for t in (0.25, 0.6, 0.97):
                    p = P_up(side_y, s, t)
                    pts.append((p[0], p[1] + side_y * 0.002, p[2] + 0.0075))
                mb_tube(mb, pts, 0.0068, 3, mats["rib"], phase=0.5)
        for side_x in (-1, 1):
            for s in (-0.52, 0.0, 0.52):
                pts = []
                for t in (0.04, 0.35, 0.7, 0.975):
                    p = P_end(side_x, s, t)
                    pts.append((p[0] + side_x * 0.002, p[1], p[2] + 0.007))
                mb_tube(mb, pts, 0.0068, 3, mats["rib"], phase=0.5)
    # four hip ridges + upturned corner horns
    hip_paths = []
    f = 1.055
    for sx in (-1, 1):
        for sy in (-1, 1):
            c0 = Vector((cx + sx * a * f, cy + sy * b * f, z_e + lift))
            c1 = Vector((cx + sx * r, cy + sy * y_g, z_g))
            out = Vector((sx, sy, 0.0)).normalized()
            pts = [c0.lerp(c1, t) + out * 0.008 + Vector((0, 0, 0.009)) for t in (0.0, 0.35, 0.7, 1.0)]
            mb_tube(mb, pts, [0.012, 0.011, 0.010, 0.009], 4, mats["hip"], phase=math.pi / 4)
            hip_paths.append({"corner": [round(v, 5) for v in c0], "top": [round(v, 5) for v in pts[-1]],
                              "tip": [round(v, 5) for v in (c0 + Vector((sx * 0.046, sy * 0.046, 0.046)))]})
            tip = c0 + Vector((sx * 0.046, sy * 0.046, 0.046))
            mid = c0 + Vector((sx * 0.028, sy * 0.028, 0.012))
            mb_tube(mb, [c0 + Vector((sx * 0.006, sy * 0.006, 0.002)), mid, tip], [0.014, 0.011, 0.003], 4, mats["hip"], phase=math.pi / 4)
    # bargeboards + pendants on the gable ends
    for sx in (-1, 1):
        xb = cx + sx * (r + 0.006)
        for sy in (-1, 1):
            p0 = Vector((xb, cy + sy * y_g, z_g - 0.006))
            p1 = Vector((xb, cy + sy * y_g * 0.5, z_g + (z_r - z_g) * 0.5 ** 1.12))
            p2 = Vector((xb, cy, z_r - 0.006))
            mb_tube(mb, [p0, p1, p2], [0.0085, 0.0085, 0.0085], 4, mats["barge"], phase=math.pi / 4)
        mb_octa(mb, (cx + sx * (r + 0.018), cy, z_r - 0.048), (0.011, 0.017, 0.026), mats["ornament"])
    # main ridge + chiwen + jewel
    mb_box(mb, (cx, cy, z_r + 0.012), (2 * r + 2 * ridge_overhang, 0.040, 0.038), mats["ridge"], top_mat=mats["ornament"])
    top_z = z_r + 0.031
    if chiwen:
        for sx in (-1, 1):
            base = Vector((cx + sx * (r + ridge_overhang - 0.008), cy, z_r + 0.010))
            pts = [base, base + Vector((sx * 0.022, 0, 0.020)), base + Vector((sx * 0.018, 0, 0.044)),
                   base + Vector((-sx * 0.006, 0, 0.058))]
            mb_tube(mb, pts, [0.016, 0.014, 0.010, 0.005], 4, mats["ornament"], phase=math.pi / 4)
            top_z = max(top_z, base.z + 0.058)
    if jewel_apex is not None:
        rz = max(0.018, jewel_apex - (z_r + 0.026))
        mb_octa(mb, (cx, cy, z_r + 0.026), (0.028, 0.028, rz), mats["jewel"], mat_top=mats["ornament"])
        top_z = max(top_z, jewel_apex)
    return {"z_ridge": z_r, "z_break": z_g, "ridge_half": r, "y_g": y_g, "z_eave": z_e,
            "eave_corner_z": z_e + lift, "eave_half_x": a * 1.055, "eave_half_y": b * 1.055,
            "hips": hip_paths, "top": top_z}


# ---------------------------------------------------------------------------
# dougong bracket set: capital block + two tiers of perpendicular arms
# ---------------------------------------------------------------------------
def add_dougong(mb, cx, cy, z0, mats=("Dg_Red", "Dg_Teal", "Dg_Gold"), scale=1.0):
    """Dougong set: lu-dou capital, tier-1 X/Y arms, four san-dou bearing blocks,
    tier-2 longer X/Y arms and three top bearing blocks. Returns its top z."""
    s = scale
    red, teal, gold = mats
    mb_box(mb, (cx, cy, z0 + 0.008 * s), (0.054 * s, 0.054 * s, 0.016 * s), teal, top_mat=red)
    z1 = z0 + 0.023 * s
    mb_box(mb, (cx, cy, z1), (0.080 * s, 0.026 * s, 0.014 * s), red, top_mat=gold)
    mb_box(mb, (cx, cy, z1), (0.026 * s, 0.072 * s, 0.014 * s), teal, top_mat=gold)
    z2 = z0 + 0.035 * s
    for dx, dy in ((-0.032, 0), (0.032, 0), (0, -0.027), (0, 0.027)):
        mb_box(mb, (cx + dx * s, cy + dy * s, z2), (0.018 * s, 0.018 * s, 0.010 * s), gold, top_mat=teal)
    z3 = z0 + 0.047 * s
    mb_box(mb, (cx, cy, z3), (0.104 * s, 0.026 * s, 0.014 * s), teal, top_mat=gold)
    mb_box(mb, (cx, cy, z3), (0.026 * s, 0.090 * s, 0.014 * s), red, top_mat=gold)
    z4 = z0 + 0.059 * s
    for dx, dy in ((-0.044, 0), (0.044, 0), (0, -0.036)):
        mb_box(mb, (cx + dx * s, cy + dy * s, z4), (0.018 * s, 0.018 * s, 0.010 * s), gold, top_mat=red)
    return z0 + 0.064 * s
