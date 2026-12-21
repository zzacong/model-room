"""Build Demon-Sealing Pagoda: a procedural low-poly night diorama.

Run:  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
          --python scripts/build_pagoda.py

Everything in `DemonSealingPagoda` is generated here from code: a 2 m cracked
stone base with 16 inset slabs over a dark recessed core, four capped posts,
four exact-catenary iron chains, a seven-storey octagonal pagoda whose eave
radii shrink by exactly 0.9 per storey, 56 flat-shaded bronze bells on a
60-frame sinusoidal sway loop, 36 paper talismans with raised emissive red
glyph strokes, and opaque violet energy seam strips + rising wisp shards.

`Energy_Volumes` holds eight live Principled Volume crack domains (rendered in
Cycles, never exported).  `Studio` holds the cold moonlight sun, warm talisman
lights, violet spill lights, starless night backdrop, and all cameras.
"""
from __future__ import annotations

import math
import os
import random
import sys
sys.dont_write_bytecode = True

import bmesh
import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import pagoda_spec as S  # noqa: E402
from pagoda_spec import RAD, TAU  # noqa: E402


# ---------------------------------------------------------------------------
# Cycles GPU helper (Saved scene + render scripts each carry their own)
# ---------------------------------------------------------------------------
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


def lin(hex_color, alpha=1.0):
    """sRGB hex -> linear RGBA."""
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], alpha)


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
MAT = {}


def make_materials():
    for name, (base_hex, rough, metal, emit_hex, strength) in S.PALETTE.items():
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = lin(base_hex)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if emit_hex:
            bsdf.inputs["Emission Color"].default_value = lin(emit_hex)
            bsdf.inputs["Emission Strength"].default_value = strength
        else:
            bsdf.inputs["Emission Strength"].default_value = 0.0
        mat.diffuse_color = lin(base_hex)
        mat.use_backface_culling = False
        mat["base_hex"] = base_hex
        mat["emission_hex"] = emit_hex or ""
        mat["emission_strength"] = float(strength)
        MAT[name] = mat
    # Live volumetric crack domains: Principled Volume with unique violet emission.
    for name, density, strength, emit_hex in S.VOLUME_MATS:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (320, 0)
        vol = nt.nodes.new("ShaderNodeVolumePrincipled")
        vol.location = (0, 0)
        vol.inputs["Color"].default_value = lin("#6A2DC8")
        vol.inputs["Density"].default_value = density
        vol.inputs["Anisotropy"].default_value = 0.25
        vol.inputs["Emission Strength"].default_value = strength
        vol.inputs["Emission Color"].default_value = lin(emit_hex)
        nt.links.new(vol.outputs[0], out.inputs["Volume"])
        mat.diffuse_color = lin(emit_hex)
        mat["volume_density"] = density
        mat["volume_emission_hex"] = emit_hex
        mat["volume_emission_strength"] = strength
        MAT[name] = mat


# ---------------------------------------------------------------------------
# Small flat-shaded mesh builder (triangles only, shared or duplicated verts)
# ---------------------------------------------------------------------------
class MB:
    def __init__(self):
        self.v = []
        self.f = []
        self.fm = []
        self.mats = []

    def ti(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def vert(self, p):
        self.v.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.v) - 1

    def face_idx(self, idx, mat):
        self.f.append(tuple(idx))
        self.fm.append(self.ti(mat))

    def tri(self, a, b, c, mat):
        self.face_idx((self.vert(a), self.vert(b), self.vert(c)), mat)

    def quad(self, a, b, c, d, mat):
        i0, i1, i2, i3 = self.vert(a), self.vert(b), self.vert(c), self.vert(d)
        mi = self.ti(mat)
        self.f.append((i0, i1, i2))
        self.f.append((i0, i2, i3))
        self.fm.extend((mi, mi))

    def box(self, center, size, mat):
        cx, cy, cz = center
        hx, hy, hz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
        p = [(cx + sx * hx, cy + sy * hy, cz + sz * hz)
             for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
        # index = sx_bit + 2*sy_bit + 4*sz_bit
        self.quad(p[0], p[2], p[3], p[1], mat)      # bottom
        self.quad(p[4], p[5], p[7], p[6], mat)      # top
        self.quad(p[0], p[1], p[5], p[4], mat)      # front y-
        self.quad(p[2], p[6], p[7], p[3], mat)      # back y+
        self.quad(p[0], p[4], p[6], p[2], mat)      # left x-
        self.quad(p[1], p[3], p[7], p[5], mat)      # right x+

    def box_basis(self, center, u, v, w, hu, hv, hw, mat):
        """Box in a right-handed frame (u, v, w) with half extents."""
        c = Vector(center)
        u, v, w = Vector(u), Vector(v), Vector(w)
        p = []
        for sw in (-1, 1):
            for sv in (-1, 1):
                for su in (-1, 1):
                    p.append(c + u * (su * hu) + v * (sv * hv) + w * (sw * hw))
        # same face order as box(), with local x=u, y=v, z=w
        self.quad(p[0], p[2], p[3], p[1], mat)
        self.quad(p[4], p[5], p[7], p[6], mat)
        self.quad(p[0], p[1], p[5], p[4], mat)
        self.quad(p[2], p[6], p[7], p[3], mat)
        self.quad(p[0], p[4], p[6], p[2], mat)
        self.quad(p[1], p[3], p[7], p[5], mat)

    def ring_prism(self, lower, upper, mat_side, mat_top=None, mat_bottom=None,
                   top=True, bottom=False):
        """Connect two CCW-from-above rings of equal length."""
        n = len(lower)
        for i in range(n):
            j = (i + 1) % n
            self.quad(lower[i], lower[j], upper[j], upper[i], mat_side)
        cx = sum(p[0] for p in upper) / n
        cy = sum(p[1] for p in upper) / n
        cz = sum(p[2] for p in upper) / n
        if top:
            mt = mat_top or mat_side
            c = self.vert((cx, cy, cz))
            ids = [self.vert(p) for p in upper]
            mi = self.ti(mt)
            for i in range(n):
                self.f.append((c, ids[i], ids[(i + 1) % n]))
                self.fm.append(mi)
        if bottom:
            mb = mat_bottom or mat_side
            cx = sum(p[0] for p in lower) / n
            cy = sum(p[1] for p in lower) / n
            cz = sum(p[2] for p in lower) / n
            c = self.vert((cx, cy, cz))
            ids = [self.vert(p) for p in lower]
            mi = self.ti(mb)
            for i in range(n):
                self.f.append((c, ids[(i + 1) % n], ids[i]))
                self.fm.append(mi)

    def tube(self, pts, radii, sides, mat, caps=False, up_hint=(0, 0, 1)):
        """Flat-shaded tapered tube along a polyline."""
        pts = [Vector(p) for p in pts]
        if isinstance(radii, (int, float)):
            radii = [float(radii)] * len(pts)
        rings = []
        for i, p in enumerate(pts):
            if i == 0:
                tan = (pts[1] - pts[0]).normalized()
            elif i == len(pts) - 1:
                tan = (pts[-1] - pts[-2]).normalized()
            else:
                tan = (pts[i + 1] - pts[i - 1]).normalized()
            side = Vector(up_hint).cross(tan)
            if side.length < 1e-6:
                side = Vector((1, 0, 0)).cross(tan)
            side.normalize()
            up2 = tan.cross(side).normalized()
            ring = []
            for k in range(sides):
                a = TAU * k / sides
                ring.append(p + radii[i] * (math.cos(a) * side + math.sin(a) * up2))
            rings.append(ring)
        for i in range(len(rings) - 1):
            a, b = rings[i], rings[i + 1]
            for k in range(sides):
                k2 = (k + 1) % sides
                self.quad(a[k], a[k2], b[k2], b[k], mat)
        if caps:
            c0 = sum(rings[0], Vector()) / sides
            c1 = sum(rings[-1], Vector()) / sides
            for k in range(sides):
                k2 = (k + 1) % sides
                self.tri(c0, rings[0][k2], rings[0][k], mat)
                self.tri(c1, rings[-1][k], rings[-1][k2], mat)

    def torus(self, center, u, v, w, rx, ry, tube_r, maj_seg, min_seg, mat):
        """Torus in the (u, v) plane; (u, v, w) is right-handed."""
        c = Vector(center)
        u, v, w = Vector(u), Vector(v), Vector(w)
        base = len(self.v)
        for i in range(maj_seg):
            th = TAU * i / maj_seg
            for k in range(min_seg):
                ph = TAU * k / min_seg
                rr = math.cos(ph) * tube_r
                p = c + (rx + rr) * math.cos(th) * u + (ry + rr) * math.sin(th) * v + tube_r * math.sin(ph) * w
                self.vert(p)
        mi = self.ti(mat)
        for i in range(maj_seg):
            i2 = (i + 1) % maj_seg
            for k in range(min_seg):
                k2 = (k + 1) % min_seg
                a = base + i * min_seg + k
                b = base + i2 * min_seg + k
                cc = base + i2 * min_seg + k2
                d = base + i * min_seg + k2
                self.f.append((a, b, cc))
                self.f.append((a, cc, d))
                self.fm.extend((mi, mi))

    def finish(self, name, coll, parent=None, location=(0, 0, 0), rotation=(0, 0, 0),
               props=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        me.update()
        for mat_name in self.mats:
            me.materials.append(MAT[mat_name])
        me.polygons.foreach_set("material_index", self.fm)
        me.polygons.foreach_set("use_smooth", [False] * len(me.polygons))
        me.update()
        obj = bpy.data.objects.new(name, me)
        coll.objects.link(obj)
        obj.parent = parent
        obj.location = location
        obj.rotation_euler = rotation
        if props:
            for key, val in props.items():
                obj[key] = val
        return obj


def oct_ring(apothem_or_r, z, circum=False, sides=8, phase_deg=-22.5):
    r = apothem_or_r if circum else apothem_or_r / S.OCT_APOTHEM
    return [(r * math.cos(RAD(phase_deg + 360.0 * i / sides)),
             r * math.sin(RAD(phase_deg + 360.0 * i / sides)), z) for i in range(sides)]


def tan_basis(alpha_deg):
    """Return (T, Z, N): screen-right tangent, up, outward normal for a wall face."""
    a = RAD(alpha_deg)
    T = Vector((-math.sin(a), math.cos(a), 0.0))
    Z = Vector((0.0, 0.0, 1.0))
    N = Vector((math.cos(a), math.sin(a), 0.0))
    return T, Z, N


# ===========================================================================
# Base: 16 inset cracked slabs over a dark recessed core
# ===========================================================================
SLAB_X = (0.0, 1.0, 2.0, 3.0, 4.0)
SLAB_Y = (0.0, 1.0, 2.0, 3.0, 4.0)
GRID = [
    [(-1.00, -1.00), (-0.61, -1.00), (-0.17, -1.00), (0.34, -1.00), (1.00, -1.00)],
    [(-1.00, -0.62), (-0.64, -0.59), (-0.11, -0.66), (0.38, -0.60), (1.00, -0.62)],
    [(-1.00, -0.16), (-0.65, -0.09), (-0.12, -0.21), (0.30, -0.11), (1.00, -0.15)],
    [(-1.00, 0.36), (-0.57, 0.42), (-0.21, 0.33), (0.39, 0.42), (1.00, 0.36)],
    [(-1.00, 1.00), (-0.60, 1.00), (-0.18, 1.00), (0.35, 1.00), (1.00, 1.00)],
]
SLAB_TOP_VAR = (0.0000, 0.0045, 0.0095, 0.0030,
                0.0065, 0.0115, 0.0020, 0.0080,
                0.0050, 0.0105, 0.0015, 0.0070,
                0.0035, 0.0090, 0.0050, 0.0000)


def _cell_corners(ci, cj):
    p00 = Vector((GRID[cj][ci][0], GRID[cj][ci][1], 0.0))
    p10 = Vector((GRID[cj][ci + 1][0], GRID[cj][ci + 1][1], 0.0))
    p11 = Vector((GRID[cj + 1][ci + 1][0], GRID[cj + 1][ci + 1][1], 0.0))
    p01 = Vector((GRID[cj + 1][ci][0], GRID[cj + 1][ci][1], 0.0))
    cen = (p00 + p10 + p11 + p01) / 4.0
    delta = 0.0215 + 0.0048 * math.sin(1.73 + ci * 2.1 + cj * 1.3)
    out = []
    for k, p in enumerate((p00, p10, p11, p01)):
        d = (cen - p)
        dk = delta + 0.0048 * math.sin(2.15 + k * 1.9 + ci * 2.7 + cj * 1.6)
        q = p + d * (dk / d.length)
        if abs(p.x) > 0.999:
            q.x = p.x
        if abs(p.y) > 0.999:
            q.y = p.y
        out.append(q)
    return out


def build_base(coll, root):
    # ---- recessed dark core
    mb = MB()
    mb.box((0, 0, S.BASE_CORE_TOP / 2.0), (S.BASE_CORE_HALF * 2, S.BASE_CORE_HALF * 2, S.BASE_CORE_TOP), "Stone_Core")
    mb.finish("Base_Core", coll, root, props={"part": "base_core"})

    # ---- sixteen inset top slabs
    slab_corners = {}
    slab_mats = ("Stone_Base_A", "Stone_Base_B", "Stone_Base_C", "Stone_Base_D")
    for cj in range(4):
        for ci in range(4):
            q = _cell_corners(ci, cj)
            slab_corners[(ci, cj)] = q
            idx = ci + 4 * cj
            top_z = S.BASE_HEIGHT - SLAB_TOP_VAR[idx]
            thick = 0.089 + 0.004 * math.sin(idx * 0.9 + 0.4)
            bot_z = top_z - thick
            mat = slab_mats[(ci * 3 + cj * 2 + (ci * cj) % 3) % 4]
            mb = MB()
            top = [(p.x, p.y, top_z) for p in q]
            bot = [(p.x, p.y, bot_z) for p in q]
            mb.quad(top[0], top[1], top[2], top[3], mat)
            mb.quad(bot[3], bot[2], bot[1], bot[0], "Stone_SlabSide")
            for k in range(4):
                k2 = (k + 1) % 4
                mb.quad(top[k], bot[k], bot[k2], top[k2], "Stone_SlabSide")
            name = f"Base_Slab_{idx + 1:02d}"
            mb.finish(name, coll, root, props={"part": "base_slab", "slab_index": idx + 1,
                                               "top_z": round(top_z, 5)})

    def vgap(i, j):
        """Centre of the top gap on interior vertical grid line i at row j."""
        if j == 0:
            a = slab_corners[(i - 1, 0)][1]
            b = slab_corners[(i, 0)][0]
        elif j == 4:
            a = slab_corners[(i - 1, 3)][2]
            b = slab_corners[(i, 3)][3]
        else:
            a = slab_corners[(i - 1, j - 1)][2]
            b = slab_corners[(i, j - 1)][3]
        return ((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)

    def hgap(i, j):
        """Centre of the top gap on interior horizontal grid line j at column i."""
        if i == 0:
            a = slab_corners[(0, j - 1)][3]
            b = slab_corners[(0, j)][0]
        elif i == 4:
            a = slab_corners[(3, j - 1)][2]
            b = slab_corners[(3, j)][1]
        else:
            a = slab_corners[(i - 1, j - 1)][2]
            b = slab_corners[(i - 1, j)][0]
        return ((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)

    def b_gap_x_bottom(i):
        a = slab_corners[(i - 1, 0)][1]
        b = slab_corners[(i, 0)][0]
        return (a.x + b.x) / 2.0

    def b_gap_x_top(i):
        a = slab_corners[(i - 1, 3)][2]
        b = slab_corners[(i, 3)][3]
        return (a.x + b.x) / 2.0

    def b_gap_y_left(j):
        a = slab_corners[(0, j - 1)][3]
        b = slab_corners[(0, j)][0]
        return (a.y + b.y) / 2.0

    def b_gap_y_right(j):
        a = slab_corners[(3, j - 1)][2]
        b = slab_corners[(3, j)][1]
        return (a.y + b.y) / 2.0

    def add_top_ribbon(mb, a, b, z, halfw, mat):
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            return
        px, py = -dy / ln * halfw, dx / ln * halfw
        p0 = (ax + px, ay + py, z)
        p1 = (ax - px, ay - py, z)
        p2 = (bx - px, by - py, z)
        p3 = (bx + px, by + py, z)
        mb.quad(p0, p1, p2, p3, mat)

    seam_mb = MB()
    z = S.CRACK_SEAM_Z
    for i, j in ((1, 0), (1, 1), (1, 2), (1, 3),
                 (3, 0), (3, 1), (3, 2)):
        add_top_ribbon(seam_mb, vgap(i, j), vgap(i, j + 1), z, 0.0031, "Crack_Seam_Violet")
    for i, j in ((0, 1), (1, 1), (2, 1),
                 (1, 2), (2, 2),
                 (2, 3), (3, 3)):
        add_top_ribbon(seam_mb, hgap(i, j), hgap(i + 1, j), z, 0.0031, "Crack_Seam_Violet")
    seam_top = seam_mb.finish("CrackSeams_Top", coll, root, props={"part": "crack_seams_top"})

    # ---- side seam strips inside the boundary notches, on the recessed core face
    def add_side_ribbon(mb, side, pos, zb, zt, halfw, mat, jag=0.004):
        # side: '-y','+y','-x','+x'; pos = tangent coordinate of the notch
        n = 3
        pts = []
        for k in range(n):
            t = k / (n - 1)
            zz = zb + (zt - zb) * t
            off = jag * math.sin(pos * 37.0 + k * 2.1)
            pts.append((pos + off, zz))
        if side == "-y":
            yy = -(S.BASE_CORE_HALF + 0.0012)
            for k in range(n - 1):
                (xa, za), (xb, zb2) = pts[k], pts[k + 1]
                mb.quad((xa - halfw, yy, za), (xa + halfw, yy, za),
                        (xb + halfw, yy, zb2), (xb - halfw, yy, zb2), mat)
        elif side == "+y":
            yy = S.BASE_CORE_HALF + 0.0012
            for k in range(n - 1):
                (xa, za), (xb, zb2) = pts[k], pts[k + 1]
                mb.quad((xa + halfw, yy, za), (xa - halfw, yy, za),
                        (xb - halfw, yy, zb2), (xb + halfw, yy, zb2), mat)
        elif side == "+x":
            xx = S.BASE_CORE_HALF + 0.0012
            for k in range(n - 1):
                (ya, za), (yb, zb2) = pts[k], pts[k + 1]
                mb.quad((xx, ya + halfw, za), (xx, ya - halfw, za),
                        (xx, yb - halfw, zb2), (xx, yb + halfw, zb2), mat)
        else:  # -x
            xx = -(S.BASE_CORE_HALF + 0.0012)
            for k in range(n - 1):
                (ya, za), (yb, zb2) = pts[k], pts[k + 1]
                mb.quad((xx, ya + halfw, za), (xx, ya - halfw, za),
                        (xx, yb - halfw, zb2), (xx, yb + halfw, zb2), mat)

    side_mb = MB()
    for i in (1, 2, 3):
        add_side_ribbon(side_mb, "-y", b_gap_x_bottom(i), 0.020, 0.150, 0.0040, "Crack_Seam_Violet")
    for j in (1, 2, 3):
        add_side_ribbon(side_mb, "+x", b_gap_y_right(j), 0.018, 0.154, 0.0040, "Crack_Seam_Violet")
    for i in (1, 2):
        add_side_ribbon(side_mb, "+y", b_gap_x_top(i), 0.026, 0.140, 0.0036, "Crack_Seam_Violet")
    for j in (1, 2, 3):
        add_side_ribbon(side_mb, "-x", b_gap_y_left(j), 0.022, 0.148, 0.0036, "Crack_Seam_Violet")
    seam_side = side_mb.finish("CrackSeams_Side", coll, root, props={"part": "crack_seams_side"})
    print(f"  base: 16 slabs, core top {S.BASE_CORE_TOP}, seam_z {z}, side seams built")
    return seam_top, seam_side


# ===========================================================================
# Four square-capped stone posts + iron anchor rings
# ===========================================================================
POST_LABELS = ("SW", "SE", "NE", "NW")


def build_posts(coll, root):
    for (px, py), label in zip(S.POST_XY, POST_LABELS):
        mb = MB()
        top = S.POST_APEX_Z - S.STOREY_BASE_Z
        shaft_top = S.POST_SHAFT_TOP - S.STOREY_BASE_Z
        cap_top = S.POST_CAP_TOP - S.STOREY_BASE_Z
        mb.box((0, 0, 0.010), (0.112, 0.112, 0.020), "Stone_Post_Dark")
        h = shaft_top - 0.020
        mb.box((0, 0, 0.020 + h / 2.0), (S.POST_HALF * 2, S.POST_HALF * 2, h), "Stone_Post")
        mb.box((0, 0, 0.020 + h * 0.55), (S.POST_HALF * 2 + 0.010, S.POST_HALF * 2 + 0.010, 0.014), "Stone_Post_Dark")
        mb.box((0, 0, shaft_top + 0.012), (S.POST_CAP_HALF * 2, S.POST_CAP_HALF * 2, 0.024), "Stone_Post_Cap")
        mb.box((0, 0, shaft_top + 0.024 + 0.009), (S.POST_CAP_HALF * 1.55, S.POST_CAP_HALF * 1.55, 0.018), "Stone_Post")
        hy = S.POST_CAP_HALF * 0.775
        zt = cap_top - S.STOREY_BASE_Z
        # square cap apex pyramid
        a = (hy, hy, zt)
        b = (-hy, hy, zt)
        c = (-hy, -hy, zt)
        d = (hy, -hy, zt)
        apex = (0, 0, top)
        mb.tri(a, d, apex, "Stone_Post_Cap")
        mb.tri(d, c, apex, "Stone_Post_Cap")
        mb.tri(c, b, apex, "Stone_Post_Cap")
        mb.tri(b, a, apex, "Stone_Post_Cap")
        mb.finish(f"Stone_Post_{label}", coll, root, location=(px, py, S.STOREY_BASE_Z),
                  props={"part": "stone_post", "post": label})

    # Anchor rings + plates at the pagoda wall and post inner faces
    mb = MB()
    for idx, ang_deg in enumerate(S.CHAIN_ANGLES_DEG):
        a = RAD(ang_deg)
        T, Zv, N = tan_basis(ang_deg)   # N = radial outward, T = tangential
        Rpost = 0.84 * math.sqrt(2.0)
        # inner anchor on lowest storey wall (face normal 45 deg, apothem A1)
        A1 = S.storey_apothem(1)
        c_in = N * (A1 + 0.003) + Zv * S.CHAIN_ANCHOR_Z
        mb.box_basis(c_in + N * 0.003, T, Zv, N, 0.032, 0.036, 0.003, "Iron_Dark")
        ring_in = N * (A1 + 0.010) + Zv * S.CHAIN_ANCHOR_Z
        mb.torus(ring_in, N, Zv, T, 0.017, 0.021, 0.0042, 8, 3, "Iron_Dark")
        # outer anchor on the corner of the post shaft facing the pagoda
        r_outer = Rpost - S.POST_HALF * math.sqrt(2.0) - 0.004
        c_out = N * r_outer + Zv * S.CHAIN_ANCHOR_Z
        ring_out = N * (r_outer - 0.010) + Zv * S.CHAIN_ANCHOR_Z
        mb.torus(ring_out, N, Zv, T, 0.016, 0.020, 0.0040, 8, 3, "Iron_Mid")
        print(f"  anchor {idx + 1} ang {ang_deg}: inner r {A1 + 0.010:.4f}, outer r {r_outer - 0.010:.4f}")
    mb.finish("ChainAnchors", coll, root, props={"part": "chain_anchors", "rings": 8})


# ===========================================================================
# Four exact-catenary iron chains
# ===========================================================================
def build_chains(coll, root):
    L = S.chain_link_centers()
    pitch = S.CHAIN_ARC_LENGTH / S.CHAIN_LINK_COUNT
    for idx, (gamma_deg, name) in enumerate(zip(S.CHAIN_ANGLES_DEG, S.CHAIN_NAMES)):
        gamma = RAD(gamma_deg)
        er = Vector((math.cos(gamma), math.sin(gamma), 0.0))
        eb = Vector((-math.sin(gamma), math.cos(gamma), 0.0))
        ez = Vector((0.0, 0.0, 1.0))
        mb = MB()
        for j, (s, r, z) in enumerate(L):
            slope = math.sinh((r - S.CHAIN_U_C) / S.CHAIN_A)
            t_r, t_z = 1.0 / math.sqrt(1.0 + slope * slope), slope / math.sqrt(1.0 + slope * slope)
            T = (er * t_r + ez * t_z).normalized()
            B = eb
            Nv = T.cross(B).normalized()
            center = er * r + ez * z
            rx, ry = S.CHAIN_LINK_MAJOR_T, S.CHAIN_LINK_MAJOR_B
            if j % 2 == 0:
                u, v, w = T, B, Nv
                rx, ry = S.CHAIN_LINK_MAJOR_T, S.CHAIN_LINK_MAJOR_B
            else:
                u, v, w = T, Nv, -B
                rx, ry = S.CHAIN_LINK_MAJOR_T, S.CHAIN_LINK_MAJOR_B
            mat = "Iron_Mid" if j % 3 == 0 else "Iron_Dark"
            mb.torus(center, u, v, w, rx, ry, S.CHAIN_LINK_TUBE_R,
                     S.CHAIN_MAJOR_SEGS, S.CHAIN_MINOR_SEGS, mat)
        obj = mb.finish(name, coll, root, props={
            "part": "chain", "chain_index": idx + 1, "angle_deg": gamma_deg,
            "link_count": S.CHAIN_LINK_COUNT, "catenary_a": S.CHAIN_A,
            "catenary_uc": S.CHAIN_U_C, "catenary_c": S.CHAIN_C,
            "anchor_z": S.CHAIN_ANCHOR_Z, "inner_r": S.CHAIN_INNER_R, "outer_r": S.CHAIN_OUTER_R,
            "link_pitch_m": round(pitch, 7), "arc_length_m": round(S.CHAIN_ARC_LENGTH, 7),
        })
        print(f"  chain {name}: 30 links, angle {gamma_deg}, a {S.CHAIN_A:.5f}, "
              f"centre sag {S.CHAIN_SAG_CENTER:.3f} m")


# ===========================================================================
# Crack energy: live volume domains, emissive seam strips, wisp shards
# ===========================================================================
def build_volume_domains(vol_coll, root):
    for idx, (name, center, half) in enumerate(S.VOLUME_DOMAINS):
        mb = MB()
        mat_name = S.VOLUME_MATS[S.VOLUME_MAT_BY_INDEX[idx]][0]
        mb.box((0, 0, 0), (half[0] * 2, half[1] * 2, half[2] * 2), mat_name)
        obj = mb.finish(name, vol_coll, root, location=center, props={
            "part": "crack_volume", "volume_index": idx + 1,
            "domain_size_m": f"{half[0] * 2:.3f} x {half[1] * 2:.3f} x {half[2] * 2:.3f}",
        })
        obj["volume_material"] = mat_name
    print(f"  crack volumes: {len(S.VOLUME_DOMAINS)} Principled Volume domains")


def build_wisps(coll, root):
    rng = random.Random(2718)
    anchors = [
        (-0.64, -0.52, 0.19), (-0.38, -0.62, 0.19), (-0.12, -0.60, 0.19), (0.12, -0.64, 0.19),
        (0.35, -0.45, 0.19), (-0.65, -0.22, 0.19), (-0.13, -0.25, 0.19), (0.35, -0.12, 0.19),
        (-0.58, 0.12, 0.19), (-0.25, 0.18, 0.19), (0.36, 0.18, 0.19), (0.0, 0.36, 0.19),
        (0.955, -0.60, 0.22), (0.96, -0.16, 0.22), (-0.60, -0.955, 0.22), (-0.15, -0.955, 0.21),
    ]
    mb = MB()
    for i in range(S.WISP_COUNT):
        ax, ay, az = anchors[i % len(anchors)]
        tier = i // len(anchors)
        ang = rng.uniform(0, TAU)
        rad = rng.uniform(0.0, 0.045)
        cx = ax + math.cos(ang) * rad
        cy = ay + math.sin(ang) * rad
        cz = az + tier * rng.uniform(0.055, 0.075) + rng.uniform(0.0, 0.025)
        # keep clear of the pagoda body footprint
        rr = math.hypot(cx, cy)
        if rr < 0.42:
            cx, cy = cx * 0.42 / max(rr, 1e-4), cy * 0.42 / max(rr, 1e-4)
        sx = rng.uniform(0.008, 0.018)
        sy = sx * rng.uniform(0.75, 1.15)
        hz = sx * rng.uniform(1.7, 2.7)
        rot = rng.uniform(0, TAU)
        cr, sr = math.cos(rot), math.sin(rot)
        c = Vector((cx, cy, cz))
        verts = [c + Vector((0, 0, hz)), c + Vector((0, 0, -hz))]
        for k in range(4):
            th = TAU * k / 4.0 + 0.35
            lx, ly = sx * math.cos(th), sy * math.sin(th)
            verts.append(c + Vector((cr * lx - sr * ly, sr * lx + cr * ly, 0.0)))
        vi = [mb.vert(p) for p in verts]
        mat = "Demon_Wisp_Violet"
        if i % 5 == 0:
            mat = "Crack_Seam_Violet"
        for k in range(4):
            a = vi[2 + k]
            b = vi[2 + (k + 1) % 4]
            mb.face_idx((vi[0], a, b), mat)
            mb.face_idx((vi[1], b, a), mat)
    mb.finish("Violet_Wisps", coll, root, props={"part": "violet_wisps", "wisps": S.WISP_COUNT})
    print(f"  violet wisps: {S.WISP_COUNT} octahedral shards")


# ===========================================================================
# Pagoda storeys: octagonal body, pillars, belts, windows and curved spired roof
# ===========================================================================
def build_storey(coll, root, s_idx):
    r_eave = S.storey_eave_radius(s_idx)
    A = S.storey_apothem(s_idx)
    z0 = S.storey_base_z(s_idx)
    has_talisman = set(S.TALISMAN_FACE_PLAN[s_idx].keys())
    mb = MB()
    T = {}
    for f in range(8):
        T[f] = tan_basis(S.FACE_NORMALS_DEG[f])

    # ---- octagonal wall prism
    Rb = A / S.OCT_APOTHEM
    b0 = oct_ring(Rb, 0.0, circum=True)
    b1 = oct_ring(Rb, S.BODY_HEIGHT, circum=True)
    for f in range(8):
        f2 = (f + 1) % 8
        mat = "Wall_Plaster" if f % 2 == 0 else "Wall_Plaster_Shade"
        mb.quad(b0[f], b0[f2], b1[f2], b1[f], mat)
    # bottom and top caps (both hidden inside roof / base in normal views)
    cbot, ctop_body = (0, 0, 0.0), (0, 0, S.BODY_HEIGHT)
    for f in range(8):
        f2 = (f + 1) % 8
        mb.tri(cbot, b0[f2], b0[f], "Roof_Under")
        mb.tri(ctop_body, b1[f], b1[f2], "Roof_Under")

    # ---- wrap-around wooden balcony ledge (proud 3 cm)
    A_ledge = A + 0.030
    Rl = A_ledge / S.OCT_APOTHEM
    l0 = oct_ring(Rl, -0.004, circum=True)
    l1 = oct_ring(Rl, 0.014, circum=True)
    mb.ring_prism(l0, l1, "Wood_Mid", mat_top="Wood_Mid", top=True)

    # ---- lower and upper timber belt courses
    for za, zb, mat_side, mat_top in ((0.012, 0.024, "Wood_Dark", "Wood_Mid"),
                                      (0.194, 0.212, "Vermilion_Dark", "Vermilion")):
        AB = A + 0.007
        RB = AB / S.OCT_APOTHEM
        c0 = oct_ring(RB, za, circum=True)
        c1 = oct_ring(RB, zb, circum=True)
        mb.ring_prism(c0, c1, mat_side, mat_top=mat_top, mat_bottom="Wood_Dark", top=True, bottom=True)

    # ---- eight vermilion corner pillars
    Rc = Rb + 0.004
    for c in range(8):
        ang = RAD(S.CORNER_ANGLES_DEG[c])
        n = Vector((math.cos(ang), math.sin(ang), 0.0))
        t = Vector((-math.sin(ang), math.cos(ang), 0.0))
        center = n * Rc
        half_s = 0.020
        p_lo = [center + n * (sx * half_s) + t * (sy * half_s) + Vector((0, 0, 0.012))
                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        # order above is CCW from above in (n, t) right-handed frame? n x t = z, so (sx, sy) CCW works.
        p_hi = [p + Vector((0, 0, S.BODY_HEIGHT - 0.012 - 0.012 + 0.004)) for p in p_lo]
        p_hi = [Vector((p.x, p.y, S.BODY_HEIGHT + 0.004)) for p in p_hi]
        mat = "Vermilion" if c % 2 == 0 else "Vermilion_Dark"
        mb.ring_prism(p_lo, p_hi, mat, mat_top="Vermilion_Hi", top=True)
        # small bronze collar at pillar foot
        col_c = center + Vector((0, 0, 0.020))
        mb.box_basis(col_c, t, n, Vector((0, 0, 1)), half_s + 0.003, half_s + 0.003, 0.006, "Bronze_Dark")

    # ---- glowing shoji windows on faces without talismans
    face_w = 2.0 * A * math.tan(RAD(22.5))
    ww = min(0.104, 0.25 * face_w)
    wh = min(0.094, 0.56 * face_w)
    zc_w = 0.110
    for f in range(8):
        if f in has_talisman:
            continue
        Tf, Zf, Nf = T[f]
        base_c = Nf * A
        # panel
        c = base_c + Nf * 0.0020 + Zf * zc_w
        bl = c - Tf * (ww / 2) - Zf * (wh / 2)
        br = c + Tf * (ww / 2) - Zf * (wh / 2)
        tr = c + Tf * (ww / 2) + Zf * (wh / 2)
        tl = c - Tf * (ww / 2) + Zf * (wh / 2)
        mb.quad(bl, br, tr, tl, "Shoji_Glow")
        # dark timber frame: four bars + one mullion, each proud 6 mm
        for off_t, off_z, hu, hv in ((0, wh / 2, ww / 2 + 0.011, 0.008),
                                     (0, -wh / 2, ww / 2 + 0.011, 0.008),
                                     (-ww / 2, 0, 0.008, wh / 2 + 0.008),
                                     (ww / 2, 0, 0.008, wh / 2 + 0.008),
                                     (0, 0, 0.0045, wh / 2)):
            cc = base_c + Nf * 0.0060 + Zf * zc_w + Tf * off_t + Zf * off_z
            mb.box_basis(cc, Tf, Zf, Nf, hu, hv, 0.0050, "Wood_Dark")

    # ---- curved octagonal roof
    rings = []
    for j, (frac, rise) in enumerate(S.ROOF_RINGS):
        ring = []
        for i in range(16):
            if i % 2 == 0:
                c = i // 2
                ang = RAD(S.CORNER_ANGLES_DEG[c])
                rr = r_eave * frac
                zz = S.EAVE_Z_OFFSET + rise + (S.CORNER_LIFT if j == 0 else 0.0)
            else:
                f = i // 2
                ang = RAD(S.FACE_NORMALS_DEG[f])
                rr = r_eave * frac * S.OCT_APOTHEM
                zz = S.EAVE_Z_OFFSET + rise
            ring.append((rr * math.cos(ang), rr * math.sin(ang), zz))
        rings.append(ring)
    band_mats = ("Roof_Teal", "Roof_Charcoal", "Roof_Highlight")
    for j in range(len(rings) - 1):
        outer, inner = rings[j], rings[j + 1]
        for i in range(16):
            i2 = (i + 1) % 16
            mb.quad(outer[i], outer[i2], inner[i2], inner[i], band_mats[j])
    # top cap wheel
    ctop = (0, 0, S.EAVE_Z_OFFSET + S.ROOF_RISE)
    top_ring = rings[-1]
    for i in range(16):
        mb.tri(ctop, top_ring[i], top_ring[(i + 1) % 16], "Roof_Highlight")
    # eave fascia lip (drop 12 mm at the eave edge)
    lip = [(p[0], p[1], p[2] - 0.012) for p in rings[0]]
    for i in range(16):
        i2 = (i + 1) % 16
        mb.quad(lip[i], lip[i2], rings[0][i2], rings[0][i], "Roof_Edge")
    # underside soffit closing the eave lip to the body
    inner_under = [(p[0] * 0.985, p[1] * 0.985, 0.0) for p in lip]
    # keep soffit annular: connect lip bottom to wall-top ring offset slightly inward/up
    body_under = oct_ring(Rb * 1.01, S.BODY_HEIGHT, circum=True)
    # 16 lip verts -> approximate with matching 8 corners and 8 mid-edge body points
    under_in = []
    for i in range(16):
        if i % 2 == 0:
            p = body_under[(i // 2) % 8]
            under_in.append((p[0], p[1], p[2]))
        else:
            f = (i // 2) % 8
            f2 = (f + 1) % 8
            under_in.append(((body_under[f][0] + body_under[f2][0]) * 0.5,
                             (body_under[f][1] + body_under[f2][1]) * 0.5, S.BODY_HEIGHT))
    for i in range(16):
        i2 = (i + 1) % 16
        # underside faces point down
        mb.quad(lip[i], under_in[i], under_in[i2], lip[i2], "Roof_Under")

    # ---- eight bronze hip ridges running up the roof corners (slightly inside eave tip)
    for c in range(8):
        ang = RAD(S.CORNER_ANGLES_DEG[c])
        pts = []
        rads = []
        for j, (frac, rise) in enumerate(S.ROOF_RINGS):
            rr = r_eave * frac
            zz = S.EAVE_Z_OFFSET + rise + (S.CORNER_LIFT if j == 0 else 0.0)
            if j == 0:
                rr -= 0.004
                zz += 0.004
            elif j == 1:
                zz += 0.004
            elif j == 2:
                zz += 0.004
            else:
                zz += 0.005
            pts.append((rr * math.cos(ang), rr * math.sin(ang), zz))
            rads.append(0.0062 - 0.0008 * j)
        mb.tube(pts, rads, 3, "Bronze_Gold", caps=False, up_hint=(0, 0, 1))

    mb.finish(f"Pagoda_Storey_{s_idx:02d}", coll, root, location=(0, 0, z0), props={
        "part": "pagoda_storey", "storey_index": s_idx,
        "eave_radius_m": r_eave, "body_apothem_m": A, "base_z_m": z0,
        "eave_z_m": z0 + S.EAVE_Z_OFFSET, "corner_lift_m": S.CORNER_LIFT,
        "windows": len([f for f in range(8) if f not in has_talisman]),
    })
    print(f"  storey {s_idx}: r_eave {r_eave:.6f}, apothem {A:.5f}, base z {z0:.3f}, "
          f"roof top {z0 + S.EAVE_Z_OFFSET + S.ROOF_RISE:.4f}")


# ===========================================================================
# Finial: bronze sorin with seven rings, jewel reaching exactly 2.400 m
# ===========================================================================
def build_finial(coll, root):
    mb = MB()
    zb = S.ROOF7_TOP_Z - 0.022
    # octagonal collar
    for za, zb2, rr, mat in ((zb, zb + 0.020, 0.106, "Bronze_Dark"),
                             (zb + 0.020, zb + 0.030, 0.094, "Bronze_Gold")):
        lo = oct_ring(rr, za, circum=True)
        hi = oct_ring(rr, zb2, circum=True)
        mb.ring_prism(lo, hi, mat, mat_top="Bronze_Gold", mat_bottom="Bronze_Dark", top=True, bottom=True)
    # lotus / dew basin bowl
    z0 = zb + 0.030
    prof = [(0.074, z0), (0.100, z0 + 0.012), (0.092, z0 + 0.027), (0.054, z0 + 0.040)]
    prev = None
    for k, (rr, zz) in enumerate(prof):
        ring = oct_ring(rr, zz, circum=True)
        if prev is not None:
            mb.ring_prism(prev, ring, "Bronze_Gold" if k % 2 else "Bronze_Dark",
                          mat_top="Bronze_Bright", top=False)
        prev = ring
    # bowl top collar
    lo = oct_ring(0.054, z0 + 0.040, circum=True)
    hi = oct_ring(0.028, z0 + 0.052, circum=True)
    mb.ring_prism(lo, hi, "Bronze_Gold", mat_top="Bronze_Bright", top=True)
    # central mast
    mast_lo = oct_ring(0.013, z0 + 0.045, circum=True, sides=6, phase_deg=0)
    mast_hi = oct_ring(0.011, 2.356, circum=True, sides=6, phase_deg=0)
    mb.ring_prism(mast_lo, mast_hi, "Bronze_Dark", mat_top="Bronze_Dark", mat_bottom="Bronze_Dark", top=True, bottom=True)
    # seven diminishing rings (flat octagonal lamps/rings)
    n_rings = 7
    for i in range(n_rings):
        zc = 2.118 + i * 0.0245
        Ro = 0.080 - i * 0.0058
        Ri = Ro - 0.012
        hz = 0.0048
        outer_lo = oct_ring(Ro, zc - hz, circum=True)
        outer_hi = oct_ring(Ro, zc + hz, circum=True)
        inner_lo = oct_ring(Ri, zc - hz, circum=True)
        inner_hi = oct_ring(Ri, zc + hz, circum=True)
        mat = "Bronze_Bright" if i % 2 == 0 else "Bronze_Gold"
        for k in range(8):
            k2 = (k + 1) % 8
            # outer face
            mb.quad(outer_lo[k], outer_lo[k2], outer_hi[k2], outer_hi[k], mat)
            # inner face (facing inward)
            mb.quad(inner_lo[k2], inner_lo[k], inner_hi[k], inner_hi[k2], "Bronze_Dark")
            # top annulus (normal up)
            mb.quad(outer_hi[k], outer_hi[k2], inner_hi[k2], inner_hi[k], mat)
            # bottom annulus (normal down)
            mb.quad(outer_lo[k2], outer_lo[k], inner_lo[k], inner_lo[k2], "Bronze_Dark")
    # water-flame / lotus ring at 2.300 (small faceted diamond)
    zf = 2.300
    eq = oct_ring(0.040, zf, circum=True)
    apex_lo = mb.vert((0, 0, zf - 0.024))
    apex_hi = mb.vert((0, 0, zf + 0.022))
    for k in range(8):
        k2 = (k + 1) % 8
        mb.face_idx((apex_lo, mb.vert(eq[k2]), mb.vert(eq[k])), "Bronze_Gold")
        mb.face_idx((apex_hi, mb.vert(eq[k]), mb.vert(eq[k2])), "Bronze_Bright")
    # crowning jewel: jewel-bud up to 2.374, needle cone tip exactly 2.400
    rings = [oct_ring(0.024, 2.318, circum=True), oct_ring(0.035, 2.334, circum=True),
             oct_ring(0.030, 2.354, circum=True), oct_ring(0.015, 2.372, circum=True)]
    for k in range(len(rings) - 1):
        mat = "Bronze_Bright" if k % 2 == 0 else "Bronze_Gold"
        for i in range(8):
            i2 = (i + 1) % 8
            mb.quad(rings[k][i], rings[k][i2], rings[k + 1][i2], rings[k + 1][i], mat)
    mb.ring_prism(rings[0], rings[0], "Bronze_Gold", mat_top=None, top=False, bottom=True)
    # closed base at 2.318
    for i in range(8):
        mb.tri((0, 0, 2.318), rings[0][(i + 1) % 8], rings[0][i], "Bronze_Dark")
    # needle tip
    tip = (0.0, 0.0, S.PAGODA_TOP_Z)
    for i in range(8):
        i2 = (i + 1) % 8
        mb.tri(rings[-1][i], rings[-1][i2], tip, "Bronze_Bright")
    obj = mb.finish("Pagoda_Finial", coll, root, props={
        "part": "finial", "top_z_m": S.PAGODA_TOP_Z, "rings": n_rings})
    print(f"  finial: 7 rings, top z {S.PAGODA_TOP_Z:.3f}")


# ===========================================================================
# 56 bronze bells with 60-frame sway loop
# ===========================================================================
def build_bell_mesh(name):
    """Local mesh with pivot at the top loop/hang point; hangs along -Z."""
    mb = MB()
    sides = 8
    # crown loop (vertical ring in the local XZ plane, axis along local Y)
    mb.torus((0, 0, -0.010), (1, 0, 0), (0, 0, 1), (0, -1, 0),
             0.0080, 0.0080, 0.0023, 6, 3, "Bell_Dark")
    # bell body rings (flared skirt)
    rings = [(-0.022, 0.0105, "Bell_Bronze"), (-0.050, 0.0165, "Bell_Bronze"),
             (-0.078, 0.0250, "Bell_Rim")]
    # top shoulder cap
    top_c = (0, 0, -0.0205)
    # body bands
    prev = None
    for z, r, mat in rings:
        ring = [(r * math.cos(TAU * i / sides), r * math.sin(TAU * i / sides), z) for i in range(sides)]
        if prev is None:
            for i in range(sides):
                mb.tri(top_c, ring[i], ring[(i + 1) % sides], mat)
            prev = ring
            prev_mat = mat
        else:
            for i in range(sides):
                i2 = (i + 1) % sides
                mb.quad(ring[i], ring[i2], prev[i2], prev[i], mat)
            prev = ring
            prev_mat = mat
    # inner lip (upward/inward) and dark mouth fan
    lip_ring = [(0.0210 * math.cos(TAU * i / sides), 0.0210 * math.sin(TAU * i / sides), -0.0725) for i in range(sides)]
    for i in range(sides):
        i2 = (i + 1) % sides
        mb.quad(prev[i], lip_ring[i], lip_ring[i2], prev[i2], "Bell_Dark")
    mouth_c = (0, 0, -0.069)
    for i in range(sides):
        mb.tri(mouth_c, lip_ring[i], lip_ring[(i + 1) % sides], "Bell_Dark")
    # clapper: elongated octahedron poking out of the mouth
    cz = -0.0855
    rc = 0.0062
    hz = 0.0105
    ridge = [(rc * math.cos(TAU * i / 4 + 0.3), rc * math.sin(TAU * i / 4 + 0.3), cz) for i in range(4)]
    topv = (0, 0, cz + hz)
    botv = (0, 0, cz - hz)
    for i in range(4):
        i2 = (i + 1) % 4
        mb.tri(topv, ridge[i], ridge[i2], "Iron_Dark")
        mb.tri(botv, ridge[i2], ridge[i], "Iron_Dark")
    return mb


def set_linear(action):
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
                    fc.update()
    try:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()
    except Exception:
        pass


def build_bells(coll, root):
    built = []
    for row in S.bell_rows():
        name, s, c = row["name"], row["storey"], row["corner"]
        mb = build_bell_mesh(name)
        obj = mb.finish(name, coll, root, location=row["pivot"], rotation=(0, 0, row["rot_z"]), props={
            "part": "bell", "storey": s, "corner": c + 1,
            "phase_rad": round(row["phase_rad"], 9), "amplitude_deg": row["amplitude_deg"],
            "sway_axis": "local_x", "loop_frames": S.LOOP_FRAMES,
        })
        rz = row["rot_z"]
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = (0.0, 0.0, rz)
        for frame in range(S.FRAME_START, S.FRAME_END + 1):
            theta = S.bell_sway_rad(s, c, frame)
            if frame == S.FRAME_END:
                theta = S.bell_sway_rad(s, c, S.FRAME_START)
            obj.rotation_euler = (theta, 0.0, rz)
            obj.keyframe_insert("rotation_euler", index=0, frame=frame)
        obj.animation_data.action.name = f"{name}_Sway"
        set_linear(obj.animation_data.action)
        built.append(obj)
    # template MB was never finished; nothing extra in the scene
    print(f"  bells: {len(built)} animated objects, frames {S.FRAME_START}..{S.FRAME_END}")


# ===========================================================================
# 36 paper talismans with seven raised emissive glyph strokes
# ===========================================================================
def ear_clip(poly):
    """Triangulate a simple CCW polygon (list of (x, z)). Returns index triples."""
    idx = list(range(len(poly)))
    tris = []
    guard = 0

    def area2(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside(p, a, b, c):
        return area2(a, b, p) >= -1e-12 and area2(b, c, p) >= -1e-12 and area2(c, a, p) >= -1e-12

    while len(idx) > 3 and guard < 200:
        guard += 1
        ear_found = False
        n = len(idx)
        for k in range(n):
            i0, i1, i2 = idx[(k - 1) % n], idx[k], idx[(k + 1) % n]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if area2(a, b, c) <= 1e-12:
                continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            ear_found = True
            break
        if not ear_found:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def build_talismans(coll, root):
    hw, hh = S.TALISMAN_W / 2.0, S.TALISMAN_H / 2.0
    stroker = S.glyph_stroke_polygons()
    for row in S.talisman_rows():
        name = row["name"]
        mb = MB()
        # ---- slightly bent paper strip: three columns, edge -> crease -> edge
        xs = (-hw, 0.0, hw)
        ys = (-S.PAPER_EDGE_PROUD, -S.PAPER_CREASE_PROUD, -S.PAPER_EDGE_PROUD)
        zs = (-hh, 0.0, hh)
        pid = {}
        for iz, zz in enumerate(zs):
            for ix, xx in enumerate(xs):
                pid[(ix, iz)] = mb.vert((xx, ys[ix], zz))
        mi_p = mb.ti("Talisman_Paper")
        for ix in range(2):
            for iz in range(2):
                a = pid[(ix, iz)]
                b = pid[(ix + 1, iz)]
                c = pid[(ix + 1, iz + 1)]
                d = pid[(ix, iz + 1)]
                mb.f.append((a, b, c))
                mb.f.append((a, c, d))
                mb.fm.extend((mi_p, mi_p))
        # ---- seven raised glyph stroke prisms
        for poly in stroker:
            n = len(poly)
            y_front, y_back = -S.GLYPH_Y1, -S.GLYPH_Y0
            fi = [mb.vert((x, y_front, z)) for x, z in poly]
            bi = [mb.vert((x, y_back, z)) for x, z in poly]
            mi_g = mb.ti("Talisman_Glyph")
            # front face (normal -Y): CCW polygon in (x,z)
            for a, b, c in ear_clip(poly):
                mb.f.append((fi[a], fi[b], fi[c]))
                mb.fm.append(mi_g)
            # back face (normal +Y): reversed
            for a, b, c in ear_clip(poly):
                mb.f.append((bi[c], bi[b], bi[a]))
                mb.fm.append(mi_g)
            # sides: front_i, back_i, back_i+1, front_i+1 -> outward
            for i in range(n):
                i2 = (i + 1) % n
                mb.f.append((fi[i], bi[i], bi[i2]))
                mb.fm.append(mi_g)
                mb.f.append((fi[i], bi[i2], fi[i2]))
                mb.fm.append(mi_g)
        obj = mb.finish(name, coll, root, location=row["loc"],
                        rotation=(0.0, 0.0, row["rot_z"]), props={
                            "part": "talisman", "index": row["index"], "storey": row["storey"],
                            "face": row["face"], "normal_deg": row["normal_deg"],
                            "glyph_strokes": S.GLYPH_STROKES,
                        })
        obj.scale = (row["scale"], 1.0, row["scale"])
        print(f"  talisman {name}: storey {row['storey']} face {row['face']} "
              f"({row['normal_deg']:.0f} deg) u {row['u']:+.3f}")


# ===========================================================================
# Studio: night backdrop, cold moon sun, warm talisman lights, violet spill
# ===========================================================================
def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def build_backdrop_material(frame_w, frame_h):
    mat = bpy.data.materials.new("Studio_Night_Backdrop")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (1300, 0)
    emit = N.new("ShaderNodeEmission"); emit.location = (1080, 0)
    emit.inputs["Strength"].default_value = 1.0
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1700, 0)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-1500, 0)
    L.new(tc.outputs["Generated"], sep.inputs[0])
    W, H = 30.0, 37.5

    def remap(sock, span, loc):
        sub = N.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.location = loc
        L.new(sock, sub.inputs[0]); sub.inputs[1].default_value = 0.5
        mul = N.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.location = (loc[0] + 170, loc[1])
        L.new(sub.outputs[0], mul.inputs[0]); mul.inputs[1].default_value = span
        add = N.new("ShaderNodeMath"); add.operation = "ADD"; add.location = (loc[0] + 340, loc[1])
        L.new(mul.outputs[0], add.inputs[0]); add.inputs[1].default_value = 0.5
        return add.outputs[0]

    u = remap(sep.outputs["X"], W / frame_w, (-1300, 220))
    v = remap(sep.outputs["Y"], H / frame_h, (-1300, -120))
    # vertical night gradient
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-520, 220)
    ramp.label = "Indigo Night Vertical Ramp"
    stops = [(0.00, "#04040D"), (0.20, "#090922"), (0.42, "#111033"),
             (0.60, "#191643"), (0.76, "#15133A"), (0.90, "#0C0C27"), (1.00, "#05050F")]
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = stops[0][0]; cr.elements[0].color = lin(stops[0][1])
    cr.elements[1].position = stops[-1][0]; cr.elements[1].color = lin(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = cr.elements.new(pos); el.color = lin(hx)
    L.new(v, ramp.inputs["Fac"])

    def radial(uc, vc, sx, sy, loc):
        du = N.new("ShaderNodeMath"); du.operation = "SUBTRACT"; du.location = loc
        L.new(u, du.inputs[0]); du.inputs[1].default_value = uc
        du2 = N.new("ShaderNodeMath"); du2.operation = "DIVIDE"; du2.location = (loc[0] + 170, loc[1])
        L.new(du.outputs[0], du2.inputs[0]); du2.inputs[1].default_value = sx
        dv = N.new("ShaderNodeMath"); dv.operation = "SUBTRACT"; dv.location = (loc[0], loc[1] - 170)
        L.new(v, dv.inputs[0]); dv.inputs[1].default_value = vc
        dv2 = N.new("ShaderNodeMath"); dv2.operation = "DIVIDE"; dv2.location = (loc[0] + 170, loc[1] - 170)
        L.new(dv.outputs[0], dv2.inputs[0]); dv2.inputs[1].default_value = sy
        a2 = N.new("ShaderNodeMath"); a2.operation = "MULTIPLY"; a2.location = (loc[0] + 340, loc[1])
        L.new(du2.outputs[0], a2.inputs[0]); L.new(du2.outputs[0], a2.inputs[1])
        b2 = N.new("ShaderNodeMath"); b2.operation = "MULTIPLY"; b2.location = (loc[0] + 340, loc[1] - 170)
        L.new(dv2.outputs[0], b2.inputs[0]); L.new(dv2.outputs[0], b2.inputs[1])
        sm = N.new("ShaderNodeMath"); sm.operation = "ADD"; sm.location = (loc[0] + 510, loc[1] - 80)
        L.new(a2.outputs[0], sm.inputs[0]); L.new(b2.outputs[0], sm.inputs[1])
        sq = N.new("ShaderNodeMath"); sq.operation = "SQRT"; sq.location = (loc[0] + 680, loc[1] - 80)
        L.new(sm.outputs[0], sq.inputs[0])
        return sq.outputs[0]

    # broad cold halo behind the upper pagoda
    d_halo = radial(0.52, 0.62, 0.34, 0.40, (-960, -40))
    halo_ramp = N.new("ShaderNodeValToRGB"); halo_ramp.location = (60, -40)
    halo_ramp.label = "Cold Moon Halo"
    halo_ramp.color_ramp.interpolation = "EASE"
    halo_ramp.color_ramp.elements[0].position = 0.0; halo_ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
    halo_ramp.color_ramp.elements[1].position = 1.0; halo_ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    L.new(d_halo, halo_ramp.inputs["Fac"])
    # round, soft-edged cold moon disc behind the seventh roof (sy = sx * aspect keeps it circular in 4:5)
    d_moon = radial(0.642, 0.710, 0.0345, 0.0345 * 0.8, (-960, -420))
    moon_ramp = N.new("ShaderNodeValToRGB"); moon_ramp.location = (60, -420)
    moon_ramp.label = "Faint Cold Moon Disc"
    moon_ramp.color_ramp.interpolation = "EASE"
    e0 = moon_ramp.color_ramp.elements[0]; e0.position = 0.0; e0.color = (1.0, 1.0, 1.0, 1.0)
    e1 = moon_ramp.color_ramp.elements[1]; e1.position = 1.0; e1.color = (0.0, 0.0, 0.0, 1.0)
    mid = moon_ramp.color_ramp.elements.new(0.48); mid.color = (0.92, 0.92, 0.92, 1.0)
    edge = moon_ramp.color_ramp.elements.new(0.78); edge.color = (0.22, 0.22, 0.22, 1.0)
    L.new(d_moon, moon_ramp.inputs["Fac"])

    mix1 = N.new("ShaderNodeMixRGB"); mix1.blend_type = "ADD"; mix1.location = (420, 180)
    mix1.label = "Add Cold Halo"
    mix1.inputs["Fac"].default_value = 0.42
    L.new(ramp.outputs["Color"], mix1.inputs["Color1"])
    mix1.inputs["Color2"].default_value = (0.075, 0.12, 0.40, 1.0)
    mul_halo = N.new("ShaderNodeMixRGB"); mul_halo.blend_type = "MULTIPLY"; mul_halo.location = (250, 0)
    mul_halo.inputs["Fac"].default_value = 1.0
    L.new(halo_ramp.outputs["Color"], mul_halo.inputs["Color1"])
    mul_halo.inputs["Color2"].default_value = (0.10, 0.16, 0.48, 1.0)
    L.new(mul_halo.outputs["Color"], mix1.inputs["Color2"])
    L.new(halo_ramp.outputs["Color"], mix1.inputs["Fac"])
    # scale: mix1.Fac times halo masking; then add moon disc
    mix2 = N.new("ShaderNodeMixRGB"); mix2.blend_type = "ADD"; mix2.location = (650, 140)
    mix2.label = "Add Moon Disc"
    L.new(mix1.outputs["Color"], mix2.inputs["Color1"])
    mix2.inputs["Color2"].default_value = (0.34, 0.44, 0.86, 1.0)
    L.new(moon_ramp.outputs["Color"], mix2.inputs["Fac"])
    # a small violet ground-glow behind the base
    d_low = radial(0.48, 0.20, 0.45, 0.26, (-960, -780))
    low_ramp = N.new("ShaderNodeValToRGB"); low_ramp.location = (60, -780)
    low_ramp.color_ramp.interpolation = "EASE"
    low_ramp.color_ramp.elements[0].position = 0.0; low_ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
    low_ramp.color_ramp.elements[1].position = 1.0; low_ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    L.new(d_low, low_ramp.inputs["Fac"])
    mix3 = N.new("ShaderNodeMixRGB"); mix3.blend_type = "ADD"; mix3.location = (850, 60)
    mix3.label = "Add Low Violet Glow"
    L.new(mix2.outputs["Color"], mix3.inputs["Color1"])
    mix3.inputs["Color2"].default_value = (0.16, 0.06, 0.32, 1.0)
    L.new(low_ramp.outputs["Color"], mix3.inputs["Fac"])
    L.new(mix3.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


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
    cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
    width, height = maxx - minx, maxy - miny
    center = right * cx + up * cy
    cam_obj.location = center - fwd * 18.0
    if aspect >= 1.0:
        cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    else:
        cam_obj.data.ortho_scale = max(height, width / aspect) * margin
    cam_obj.data.sensor_fit = "AUTO"
    print(f"  {cam_obj.name} ortho fit: content {width:.4f} x {height:.4f} m, aspect {aspect:.3f}, "
          f"ortho_scale {cam_obj.data.ortho_scale:.4f}, width fill {width / (cam_obj.data.ortho_scale * aspect) * 100:.2f}%, "
          f"height fill {height / cam_obj.data.ortho_scale * 100:.2f}%")
    cam_obj["fit_width"] = width
    cam_obj["fit_height"] = height
    cam_obj["fit_margin"] = margin
    cam_obj["frame_width"] = cam_obj.data.ortho_scale * aspect
    cam_obj["frame_height"] = cam_obj.data.ortho_scale
    return width, height


def collect_points(objs, dg):
    pts = []
    for obj in objs:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        mw = obj.matrix_world
        for v in me.vertices:
            pts.append(mw @ v.co)
        ev.to_mesh_clear()
    return pts


def setup_studio(scene, studio, diorama, frame_w=3.0, frame_h=3.7):
    world = bpy.data.worlds.new("Night_Indigo_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = lin(S.WORLD_COLOR_HEX)
    bg.inputs["Strength"].default_value = S.WORLD_STRENGTH

    # camera-facing backdrop plane
    hd = Vector(S.hero_direction())
    cam_rot = hd.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = cam_rot @ Vector((1, 0, 0)), cam_rot @ Vector((0, 1, 0)), cam_rot @ Vector((0, 0, 1))
    W, H = 30.0, 37.5
    me = bpy.data.meshes.new("Studio_Backdrop")
    me.from_pydata([(-W / 2, -H / 2, 0), (W / 2, -H / 2, 0), (W / 2, H / 2, 0), (-W / 2, H / 2, 0)],
                   [], [(0, 1, 2, 3)])
    me.materials.append(build_backdrop_material(frame_w, frame_h))
    me.update()
    bd = bpy.data.objects.new("Studio_Backdrop", me)
    studio.objects.link(bd)
    center = Vector((0.0, 0.0, 1.22)) - hd * 20.0
    bd.matrix_world = Matrix.Translation(center) @ Matrix((
        (right.x, up.x, normal.x, 0.0), (right.y, up.y, normal.y, 0.0),
        (right.z, up.z, normal.z, 0.0), (0.0, 0.0, 0.0, 1.0)))
    bd["role"] = "backdrop"
    bd.hide_select = True

    # cold moonlight sun
    sun_data = bpy.data.lights.new("Light_Moon_Sun", "SUN")
    sun_data.energy = S.SUN_ENERGY
    sun_data.angle = RAD(S.SUN_ANGLE_DEG)
    sun_data.color = lin(S.SUN_COLOR_HEX)[:3]
    sun = bpy.data.objects.new("Light_Moon_Sun", sun_data)
    studio.objects.link(sun)
    to_sun = Vector(S.SUN_TO_DIR).normalized()
    sun.rotation_euler = to_sun.to_track_quat("Z", "Y").to_euler()
    sun.location = to_sun * 10.0
    elev = math.degrees(math.asin(to_sun.z / to_sun.length))
    azim = math.degrees(math.atan2(to_sun.y, to_sun.x))
    sun["role"] = "moon_sun"
    sun["elevation_deg"] = round(elev, 4)
    sun["azimuth_deg"] = round(azim, 4)
    sun["color_hex"] = S.SUN_COLOR_HEX
    print(f"  moon sun: elevation {elev:.2f} deg, azimuth {azim:.2f} deg, energy {S.SUN_ENERGY} W/m2")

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

    def add_point(name, loc, energy, hexc, radius, role):
        data = bpy.data.lights.new(name, "POINT")
        data.energy = energy
        data.color = lin(hexc)[:3]
        data.shadow_soft_size = radius
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        obj.location = Vector(loc)
        obj["role"] = role
        obj["color_hex"] = hexc
        return obj

    add_area("Light_Fill_Cool", (2.4, -2.7, 2.3), (0.0, 0.0, 1.05), 65.0, "#7F90FF", 3.2, "cool_fill")
    add_area("Light_Rim_Cold", (-1.8, 2.2, 2.3), (0.0, 0.0, 1.15), 55.0, "#7A8CFF", 2.2, "cool_rim")
    add_point("Light_Warm_Talisman_Low", (0.98, -0.88, 0.76), 19.0, S.WARM_LIGHT_HEX, 0.16, "warm_talisman")
    add_point("Light_Warm_Talisman_Mid", (0.82, -0.76, 1.38), 14.0, S.WARM_LIGHT_HEX, 0.15, "warm_talisman")
    add_point("Light_Warm_Talisman_High", (0.58, -0.55, 1.96), 9.0, S.WARM_LIGHT_HEX, 0.13, "warm_talisman")
    add_point("Light_Violet_Crack_A", (0.86, -0.90, 0.33), 8.0, "#A64BFF", 0.13, "violet_crack")
    add_point("Light_Violet_Crack_B", (-0.48, -0.95, 0.30), 6.0, "#9A3CFF", 0.13, "violet_crack")
    return sun


def setup_cameras(scene, studio, diorama, hero_exposure):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = collect_points(list(diorama.all_objects), dg)

    hd = Vector(S.hero_direction())
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    aspect = S.HERO_RES[0] / S.HERO_RES[1]
    fit_ortho_camera(cam, hd, pts, aspect, S.HERO_MARGIN)
    cam["res_x"] = S.HERO_RES[0]
    cam["res_y"] = S.HERO_RES[1]
    cam["exposure"] = hero_exposure
    cam["hero_direction_blender"] = list(hd)
    cam["hero_direction_three"] = S.hero_direction_three()

    def persp(name, loc, target, lens, res, exposure):
        cd = bpy.data.cameras.new(name)
        co = bpy.data.objects.new(name, cd)
        studio.objects.link(co)
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        co.location = Vector(loc)
        look_at(co, target)
        co["res_x"] = res[0]
        co["res_y"] = res[1]
        co["exposure"] = exposure
        return co

    # close-up across storeys 2-4: eaves, bells and talismans
    persp("Cam_Detail", (1.26, -1.34, 1.12), (0.04, -0.02, 1.04), 64.0, (1400, 1000), hero_exposure - 0.05)
    # close-up of the cracked base, chains, posts and violet energy
    persp("Cam_Base", (1.40, -1.88, 1.02), (0.10, -0.06, 0.34), 56.0, (1400, 1000), hero_exposure - 0.02)
    # diagnostic framing of the crack energy system
    persp("Cam_Energy", (1.05, -1.30, 0.82), (0.12, -0.26, 0.22), 58.0, (1400, 1000), 0.25)
    print("  cameras: Cam_Hero, Cam_Detail, Cam_Base, Cam_Energy")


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
    cy.glossy_bounces = 4
    cy.transmission_bounces = 2
    cy.volume_bounces = 2
    cy.transparent_max_bounces = 4
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    scene.render.fps = S.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = S.FRAME_START
    scene.frame_end = S.FRAME_END
    scene.frame_set(S.FRAME_START)
    scene.render.resolution_x = S.HERO_RES[0]
    scene.render.resolution_y = S.HERO_RES[1]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = S.HERO_EXPOSURE
    scene.view_settings.gamma = 1.0
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    scene = bpy.context.scene
    scene.name = "DemonSealingPagodaScene"
    return scene


def tri_census():
    dg = bpy.context.evaluated_depsgraph_get()
    total = 0
    rows = {}
    for obj in bpy.data.collections[S.DIORAMA_COLL].all_objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
        ev.to_mesh_clear()
        rows[obj.name] = n
        total += n
    return total, rows


def main():
    scene = clear_scene()
    diorama = bpy.data.collections.new(S.DIORAMA_COLL)
    scene.collection.children.link(diorama)
    volumes = bpy.data.collections.new(S.VOLUME_COLL)
    scene.collection.children.link(volumes)
    studio = bpy.data.collections.new(S.STUDIO_COLL)
    scene.collection.children.link(studio)

    root = bpy.data.objects.new(S.ROOT_EMPTY, None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.25
    diorama.objects.link(root)
    root["project"] = S.PROJECT
    root["title"] = S.TITLE
    root["part"] = "diorama_root"

    make_materials()
    print("Building base...")
    build_base(diorama, root)
    print("Building posts + anchors...")
    build_posts(diorama, root)
    print("Building chains...")
    build_chains(diorama, root)
    print("Building crack energy...")
    build_volume_domains(volumes, root)
    build_wisps(diorama, root)
    print("Building pagoda...")
    for s_idx in range(1, S.STOREY_COUNT + 1):
        build_storey(diorama, root, s_idx)
    build_finial(diorama, root)
    print("Building bells...")
    build_bells(diorama, root)
    print("Building talismans...")
    build_talismans(diorama, root)

    # temporary ortho fit pass to size the backdrop gradient before building Studio
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts = collect_points(list(diorama.all_objects), dg)
    tmp = bpy.data.objects.new("tmp_cam", bpy.data.cameras.new("tmp_cam"))
    scene.collection.objects.link(tmp)
    tmp.data.type = "ORTHO"
    W, H = fit_ortho_camera(tmp, Vector(S.hero_direction()), pts, S.HERO_RES[0] / S.HERO_RES[1], S.HERO_MARGIN)
    frame_h = tmp.data.ortho_scale
    frame_w = frame_h * S.HERO_RES[0] / S.HERO_RES[1]
    bpy.data.objects.remove(tmp, do_unlink=True)
    print(f"Hero frame for backdrop: {frame_w:.4f} x {frame_h:.4f} m")

    print("Building studio...")
    scene.frame_set(S.FRAME_START)
    setup_studio(scene, studio, diorama, frame_w, frame_h)
    setup_cameras(scene, studio, diorama, S.HERO_EXPOSURE)
    configure_render(scene)
    scene.frame_set(S.FRAME_START)
    bpy.context.view_layer.update()

    scene.camera = bpy.data.objects["Cam_Hero"]
    # selection tidy for interactive opening
    for obj in bpy.data.objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = root

    total, rows = tri_census()
    print(f"DIORAMA triangles (evaluated, exportable): {total} across {len(rows)} meshes")
    group_totals = {}
    for name, n in rows.items():
        key = name.split("_")[0] + ("_Storey" if name.startswith("Pagoda_Storey") else "")
        group_totals[key] = group_totals.get(key, 0) + n
    print("  group totals:", dict(sorted(group_totals.items())))

    out_path = os.path.join(S.ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_path, check_existing=False)
    print("SAVED", out_path, os.path.getsize(out_path), "bytes")


if __name__ == "__main__":
    main()
