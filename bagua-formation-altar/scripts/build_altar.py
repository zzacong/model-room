"""Procedural builder for Bagua Formation Altar (Blender 5.3, headless).

Run:  Blender -b --factory-startup --python scripts/build_altar.py

Creates the whole scene from code and saves scene.blend beside scripts/:
  * BaguaAltar collection  -> three-tier faceted stone platform (48-gon tiers
    of radius 1.20 / 0.90 / 0.60 m, each 0.15 m tall), four cardinal stairways
    with balustrade rails, the 0.80 m two-tone emissive taiji inlay, a ring of
    eight King Wen trigrams (36 faceted bar pieces), three counter-rotating
    rune halos and nine orbiting, bobbing jian swords, plus spark motes.
  * Studio collection      -> xianxia night backdrop plane (node graph with
    gradient, teal/violet nebula glows, stars and a faint moon), moon key sun,
    soft key, warm low fill, cyan and violet rims, taiji spill point, and four
    cameras (ortho hero + three supporting views).
  * compositor node group  -> Render Layers -> Glare (Bloom, High) -> Glare
    (Fog Glow, High) -> Group Output, attached to the scene.

Every face is emitted as a triangle and flat shaded, so the .blend and the
GLB carry identical triangle counts.  Animation: rings have two LINEAR keys
(frames 1 and 121), swords have 121 LINEAR keys each; everything is parented
to the root empty `BaguaAltar`.
"""
from __future__ import annotations

import math
import os
import random
import sys

sys.dont_write_bytecode = True

import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import altar_spec as S  # noqa: E402


# ===========================================================================
# GPU / colour helpers
# ===========================================================================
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
    return S.lin(hex_color, alpha)


# ===========================================================================
# Low-poly mesh builder (triangles only, outward windings)
# ===========================================================================
class MB:
    def __init__(self):
        self.verts = []
        self.faces = []
        self.fmats = []
        self.mat_names = []

    def mat_index(self, name):
        if name not in S.MATERIALS:
            raise KeyError(f"unknown material {name}")
        if name not in self.mat_names:
            self.mat_names.append(name)
        return self.mat_names.index(name)

    def _add(self, co):
        self.verts.append((float(co[0]), float(co[1]), float(co[2])))
        return len(self.verts) - 1

    def tri(self, a, b, c, mat):
        i = self._add(a)
        j = self._add(b)
        k = self._add(c)
        self.faces.append((i, j, k))
        self.fmats.append(self.mat_index(mat))

    def quad(self, a, b, c, d, mat):
        """a,b,c,d counter-clockwise seen from outside."""
        self.tri(a, b, c, mat)
        self.tri(a, c, d, mat)

    def fan(self, pts, mat):
        for i in range(1, len(pts) - 1):
            self.tri(pts[0], pts[i], pts[i + 1], mat)

    def box_basis(self, center, e1, e2, e3, mat):
        """Box spanned by full edge vectors e1, e2, e3 (requires e1 x e2 along +e3)."""
        c = Vector(center)
        a = Vector(e1) * 0.5
        b = Vector(e2) * 0.5
        d = Vector(e3) * 0.5

        def P(i, j, k):
            return c + a * (2 * i - 1) + b * (2 * j - 1) + d * (2 * k - 1)

        mats = {k: mat for k in ("x-", "x+", "y-", "y+", "z-", "z+")}
        if isinstance(mat, dict):
            mats.update(mat)
        self.quad(P(0, 0, 0), P(0, 0, 1), P(0, 1, 1), P(0, 1, 0), mats["x-"])
        self.quad(P(1, 0, 0), P(1, 1, 0), P(1, 1, 1), P(1, 0, 1), mats["x+"])
        self.quad(P(0, 0, 0), P(1, 0, 0), P(1, 0, 1), P(0, 0, 1), mats["y-"])
        self.quad(P(0, 1, 0), P(0, 1, 1), P(1, 1, 1), P(1, 1, 0), mats["y+"])
        self.quad(P(0, 0, 0), P(0, 1, 0), P(1, 1, 0), P(1, 0, 0), mats["z-"])
        self.quad(P(0, 0, 1), P(1, 0, 1), P(1, 1, 1), P(0, 1, 1), mats["z+"])

    def box_xyz(self, center, size, mat):
        self.box_basis(center, (size[0], 0, 0), (0, size[1], 0), (0, 0, size[2]), mat)

    def octahedron(self, center, ex, ey, ez, mat):
        """Faceted diamond with vertices at center +/- ex, +/- ey, +/- ez (ex x ey along +ez)."""
        c = Vector(center)
        a, b, d = Vector(ex), Vector(ey), Vector(ez)
        px, py, pz = c + a, c + b, c + d
        nx, ny, nz = c - a, c - b, c - d
        for tri in ((px, py, pz), (py, nx, pz), (nx, ny, pz), (ny, px, pz),
                    (py, px, nz), (nx, py, nz), (ny, nx, nz), (px, ny, nz)):
            self.tri(*tri, mat)

    def finish(self, name, coll, parent=None, location=(0.0, 0.0, 0.0)):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.verts, [], self.faces)
        for mname in self.mat_names:
            me.materials.append(bpy.data.materials[mname])
        for poly, mi in zip(me.polygons, self.fmats):
            poly.material_index = mi
            poly.use_smooth = False
        me.validate(verbose=False)
        me.update()
        obj = bpy.data.objects.new(name, me)
        coll.objects.link(obj)
        if parent is not None:
            obj.parent = parent
        obj.location = Vector(location)
        return obj


def world_pt(alpha, r, t, z):
    """Local (radial, tangential, z) -> world around azimuth alpha (radians)."""
    ca, sa = math.cos(alpha), math.sin(alpha)
    return (r * ca - t * sa, r * sa + t * ca, z)


# ===========================================================================
# Materials
# ===========================================================================
def make_materials():
    for name, spec in S.MATERIALS.items():
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        base = lin(spec["hex"])
        bsdf.inputs["Base Color"].default_value = base
        bsdf.inputs["Metallic"].default_value = spec.get("metallic", 0.0)
        bsdf.inputs["Roughness"].default_value = spec.get("roughness", 0.5)
        bsdf.inputs["IOR"].default_value = 1.45
        if "emission" in spec:
            bsdf.inputs["Emission Color"].default_value = lin(spec["emission"])
            bsdf.inputs["Emission Strength"].default_value = spec["strength"]
        else:
            bsdf.inputs["Emission Color"].default_value = (0.0, 0.0, 0.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 0.0
        mat.diffuse_color = base
        mat.metallic = spec.get("metallic", 0.0)
        mat.roughness = spec.get("roughness", 0.5)
        if "emission" in spec:
            mat["emission_hex"] = spec["emission"]
            mat["emission_strength"] = spec["strength"]
        mat["hex"] = spec["hex"]


# ===========================================================================
# Surface-of-revolution helpers
# ===========================================================================
def polar(n, k, r, z):
    a = 2.0 * math.pi * k / n
    return (r * math.cos(a), r * math.sin(a), z)


def wall_band(mb, n, r0, z0, r1, z1, mat_fn):
    """Outward-facing band between a lower ring (r0, z0) and an upper ring (r1, z1)."""
    for k in range(n):
        k2 = (k + 1) % n
        a0 = polar(n, k, r0, z0)
        b0 = polar(n, k2, r0, z0)
        b1 = polar(n, k2, r1, z1)
        a1 = polar(n, k, r1, z1)
        mb.quad(a0, b0, b1, a1, mat_fn(k) if callable(mat_fn) else mat_fn)


def cap_annulus(mb, n, r_in, r_out, z, mat_fn, up=True):
    """Horizontal annulus; up=True faces +Z."""
    for k in range(n):
        k2 = (k + 1) % n
        i0, i1 = polar(n, k, r_in, z), polar(n, k2, r_in, z)
        o0, o1 = polar(n, k, r_out, z), polar(n, k2, r_out, z)
        if up:
            mb.quad(i0, o0, o1, i1, mat_fn(k) if callable(mat_fn) else mat_fn)
        else:
            mb.quad(i0, i1, o1, o0, mat_fn(k) if callable(mat_fn) else mat_fn)


def cap_fan(mb, n, r, z, mat_fn, up=True):
    for k in range(n):
        k2 = (k + 1) % n
        p0, p1, c = polar(n, k, r, z), polar(n, k2, r, z), (0.0, 0.0, z)
        if up:
            mb.tri(p0, p1, c, mat_fn(k) if callable(mat_fn) else mat_fn)
        else:
            mb.tri(p0, c, p1, mat_fn(k) if callable(mat_fn) else mat_fn)


def add_torus(mb, R, tube_r, major, minor, mat, phase=0.0):
    rings = []
    for i in range(major):
        phi = 2.0 * math.pi * i / major
        ring = []
        for j in range(minor):
            psi = 2.0 * math.pi * j / minor + phase
            rr = R + tube_r * math.cos(psi)
            ring.append((rr * math.cos(phi), rr * math.sin(phi), tube_r * math.sin(psi)))
        rings.append(ring)
    for i in range(major):
        a = rings[i]
        b = rings[(i + 1) % major]
        for j in range(minor):
            j2 = (j + 1) % minor
            mb.quad(a[j], b[j], b[j2], a[j2], mat)


# ===========================================================================
# Tiers
# ===========================================================================
def build_tiers(coll, root, dg):
    objs = []
    n = S.TIER_SEGMENTS
    for ti, tier in enumerate(S.TIERS):
        R, z0, z1 = tier["radius"], tier["z0"], tier["z1"]
        Rb = R - S.TIER_BEVEL_BOTTOM
        R1 = R - S.TIER_BEVEL_TOP
        mb = MB()
        # underside
        cap_fan(mb, n, Rb, z0, "Altar_Stone_Dark", up=False)
        # dark-gold foot bevel, jade wall, gold belt, light top bevel
        wall_band(mb, n, Rb, z0, R, z0 + 0.030, "Altar_Gold_Dark")
        wall_band(mb, n, R, z0 + 0.030, R, z1 - 0.078,
                  lambda k: "Altar_Stone_A" if k % 2 == 0 else "Altar_Stone_B")
        wall_band(mb, n, R, z1 - 0.078, R, z1 - 0.056, "Altar_Gold")
        wall_band(mb, n, R, z1 - 0.056, R1, z1, "Altar_Stone_Light")
        # carved concentric top bands
        cap_annulus(mb, n, R1 - 0.038, R1, z1, "Altar_Gold", up=True)
        cap_annulus(mb, n, R1 - 0.060, R1 - 0.038, z1, "Altar_Stone_Light", up=True)
        cap_annulus(mb, n, R1 - 0.085, R1 - 0.060, z1, "Altar_Stone_C", up=True)
        cap_annulus(mb, n, R1 - 0.130, R1 - 0.085, z1,
                    lambda k: "Altar_Stone_A" if k % 2 == 0 else "Altar_Stone_B", up=True)
        if ti < 2:
            r_hide = 0.92 if ti == 0 else 0.62
            cap_annulus(mb, n, r_hide, R1 - 0.130, z1, "Altar_Stone_B", up=True)
            cap_fan(mb, n, r_hide, z1, "Altar_Stone_B", up=True)
        else:
            cap_fan(mb, n, R1 - 0.130, z1, "Altar_Stone_B", up=True)
        obj = mb.finish(tier["name"], coll, root)
        obj["tier_index"] = ti + 1
        obj["target_radius"] = R
        objs.append(obj)
    print("  tiers:", [o.name for o in objs])
    return objs


# ===========================================================================
# Taiji inlay
# ===========================================================================
def taiji_halves():
    """Gold half as (triangles, CCW outline); the azure half is the same rotated by pi.

    The gold region lies above the S-curve.  Both boundary chains are functions
    of x running from (-R, 0) to (+R, 0):
      upper chain = outer top arc of the 0.4 m circle;
      lower chain = upper semicircle of the small circle at (-R/2, 0) followed
                    by the lower semicircle of the small circle at (+R/2, 0).
    A two-pointer merge sweep triangulates the x-monotone polygon exactly.
    """
    R, r, c = S.TAIJI_R, S.TAIJI_ARC_R, S.TAIJI_ARC_C
    no, ns = S.TAIJI_OUTER_SEGS, S.TAIJI_ARC_SEGS
    upper = [(R * math.cos(math.pi * i / no), R * math.sin(math.pi * i / no)) for i in range(no, -1, -1)]
    lower = [(-R, 0.0)]
    for i in range(1, ns + 1):          # small circle at (-c, 0), upper semicircle: (-R, 0) -> (0, 0)
        psi = math.pi * (1.0 - i / ns)
        lower.append((-c + r * math.cos(psi), r * math.sin(psi)))
    for i in range(1, ns + 1):          # small circle at (+c, 0), lower semicircle: (0, 0) -> (+R, 0)
        psi = -math.pi * (1.0 - i / ns)
        lower.append((c + r * math.cos(psi), r * math.sin(psi)))
    tris = []
    i = j = 0
    while i < len(upper) - 1 or j < len(lower) - 1:
        if i == len(upper) - 1:
            adv_upper = False
        elif j == len(lower) - 1:
            adv_upper = True
        else:
            adv_upper = upper[i + 1][0] <= lower[j + 1][0]
        if adv_upper:
            tris.append((upper[i], lower[j], upper[i + 1]))
            i += 1
        else:
            tris.append((upper[i], lower[j], lower[j + 1]))
            j += 1
    outline = (upper + lower[-2:0:-1])[::-1]      # counter-clockwise boundary for outward skirt walls
    return tris, outline


def add_inlay_half(mb, tris, outline, z_bot, z_top, mat, mirror=False):
    """Raised emissive plate: upward-facing triangulated top + outward vertical skirt."""
    sgn = -1.0 if mirror else 1.0
    for a, b, c in tris:
        cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cr) < 1e-10:
            continue
        if cr < 0:
            b, c = c, b
        mb.tri((sgn * a[0], sgn * a[1], z_top), (sgn * b[0], sgn * b[1], z_top), (sgn * c[0], sgn * c[1], z_top), mat)
    n = len(outline)
    for i in range(n):
        p, q = outline[i], outline[(i + 1) % n]
        mb.quad((sgn * p[0], sgn * p[1], z_bot), (sgn * q[0], sgn * q[1], z_bot),
                (sgn * q[0], sgn * q[1], z_top), (sgn * p[0], sgn * p[1], z_top), mat)


def add_disc_prism(mb, cx, cy, radius, segs, z_bot, z_top, mat):
    ring = [(cx + radius * math.cos(2 * math.pi * k / segs), cy + radius * math.sin(2 * math.pi * k / segs)) for k in range(segs)]
    for i in range(1, segs - 1):
        mb.tri((ring[0][0], ring[0][1], z_top), (ring[i][0], ring[i][1], z_top), (ring[i + 1][0], ring[i + 1][1], z_top), mat)
    for i in range(segs):
        p, q = ring[i], ring[(i + 1) % segs]
        mb.quad((p[0], p[1], z_bot), (q[0], q[1], z_bot), (q[0], q[1], z_top), (p[0], p[1], z_top), mat)


def build_taiji(coll, root):
    zt, zb = S.TAIJI_Z_TOP, S.TAIJI_Z_BOTTOM
    tris, outline = taiji_halves()
    mb = MB()
    add_inlay_half(mb, tris, outline, zb, zt, S.TAIJI_MAT_GOLD, mirror=False)
    add_inlay_half(mb, tris, outline, zb, zt, S.TAIJI_MAT_AZURE, mirror=True)
    # dots of the opposite tone on the S-curve centres (one per half)
    add_disc_prism(mb, -S.TAIJI_ARC_C, 0.0, S.TAIJI_DOT_R, S.TAIJI_DOT_SEGS, zb, zt, S.TAIJI_MAT_GOLD)
    add_disc_prism(mb, +S.TAIJI_ARC_C, 0.0, S.TAIJI_DOT_R, S.TAIJI_DOT_SEGS, zb, zt, S.TAIJI_MAT_AZURE)
    inlay = mb.finish("Taiji_Inlay", coll, root)

    # raised gold rim framing the disc
    rim = S.TAIJI_RIM
    n = rim["segments"]
    rb = MB()
    cap_annulus(rb, n, rim["r_inner"], rim["r_outer"], rim["z_top"], "Altar_Gold", up=True)
    cap_annulus(rb, n, rim["r_inner"], rim["r_outer"], rim["z_bottom"], "Altar_Gold_Dark", up=False)
    wall_band(rb, n, rim["r_outer"], rim["z_bottom"], rim["r_outer"], rim["z_top"], "Altar_Gold")
    for k in range(n):  # inner wall faces the disc (inward)
        k2 = (k + 1) % n
        a0 = polar(n, k, rim["r_inner"], rim["z_bottom"])
        b0 = polar(n, k2, rim["r_inner"], rim["z_bottom"])
        b1 = polar(n, k2, rim["r_inner"], rim["z_top"])
        a1 = polar(n, k, rim["r_inner"], rim["z_top"])
        rb.quad(a0, a1, b1, b0, "Altar_Gold_Dark")
    rim_obj = rb.finish(S.TAIJI_RIM["name"], coll, root)
    print("  taiji:", inlay.name, rim_obj.name)
    return inlay, rim_obj


# ===========================================================================
# Bagua trigrams (King Wen / Later Heaven)
# ===========================================================================
def build_trigrams(coll, root):
    mb = MB()
    zb, zt = S.TRIGRAM_Z_BOTTOM, S.TRIGRAM_Z_TOP
    zc, hz = 0.5 * (zb + zt), 0.5 * (zt - zb)
    hr = S.TRIGRAM_BAR_HALF_R
    pieces = 0
    for tri in S.TRIGRAMS:
        alpha = math.radians(tri["azimuth"])
        er = Vector((math.cos(alpha), math.sin(alpha), 0.0))
        et = Vector((-math.sin(alpha), math.cos(alpha), 0.0))
        ez = Vector((0.0, 0.0, 1.0))
        for row, rc in enumerate(S.TRIGRAM_ROWS):
            solid = tri["lines"][row] == 1
            if solid:
                spans = [(-0.5 * S.TRIGRAM_SOLID_LEN, 0.5 * S.TRIGRAM_SOLID_LEN)]
            else:
                off = 0.5 * S.TRIGRAM_BROKEN_GAP + 0.5 * S.TRIGRAM_BROKEN_HALF
                spans = [(-off - 0.5 * S.TRIGRAM_BROKEN_HALF, -off + 0.5 * S.TRIGRAM_BROKEN_HALF),
                         (off - 0.5 * S.TRIGRAM_BROKEN_HALF, off + 0.5 * S.TRIGRAM_BROKEN_HALF)]
            for t0, t1 in spans:
                c = er * rc + et * (0.5 * (t0 + t1)) + Vector((0, 0, zc))
                mb.box_basis(c, er * (2 * hr), et * (t1 - t0), ez * (2 * hz), S.TRIGRAM_MAT)
                pieces += 1
    obj = mb.finish(S.TRIGRAM_OBJ, coll, root)
    obj["bar_pieces"] = pieces
    print("  trigram bars:", pieces, "pieces in", obj.name)
    return obj


# ===========================================================================
# Stairways
# ===========================================================================
def step_base_z(r_out, r_in):
    if r_out > S.TIERS[0]["radius"] + 1e-9:
        return 0.0
    if r_out > S.TIERS[1]["radius"] + 1e-9:
        return S.TIERS[0]["z1"]
    return S.TIERS[1]["z1"]


def build_stairs(coll, root):
    out = []
    hw = 0.5 * S.STAIR_WIDTH
    for stair in S.STAIRS:
        a = math.radians(stair["azimuth"])
        W = lambda r, t, z: world_pt(a, r, t, z)
        mb = MB()
        for i in range(1, S.STAIR_STEP_COUNT + 1):
            r_out = S.STAIR_OUTER_R - (i - 1) * S.STAIR_TREAD
            r_in = r_out - S.STAIR_TREAD
            z_top = i * S.STAIR_RISE
            z_bot = step_base_z(r_out, r_in) - 0.002
            r_nose = r_out - S.STAIR_NOSING
            mb.quad(W(r_out, -hw, z_bot), W(r_out, hw, z_bot), W(r_out, hw, z_top), W(r_out, -hw, z_top), "Altar_Stone_B")
            mb.quad(W(r_in, hw, z_bot), W(r_in, -hw, z_bot), W(r_in, -hw, z_top), W(r_in, hw, z_top), "Altar_Stone_B")
            mb.quad(W(r_out, hw, z_bot), W(r_in, hw, z_bot), W(r_in, hw, z_top), W(r_out, hw, z_top), "Altar_Stone_C")
            mb.quad(W(r_in, -hw, z_bot), W(r_out, -hw, z_bot), W(r_out, -hw, z_top), W(r_in, -hw, z_top), "Altar_Stone_C")
            mb.quad(W(r_in, -hw, z_bot), W(r_in, hw, z_bot), W(r_out, hw, z_bot), W(r_out, -hw, z_bot), "Altar_Stone_Dark")
            mb.quad(W(r_out, -hw, z_top), W(r_out, hw, z_top), W(r_nose, hw, z_top), W(r_nose, -hw, z_top), "Altar_Gold")
            mb.quad(W(r_nose, -hw, z_top), W(r_nose, hw, z_top), W(r_in, hw, z_top), W(r_in, -hw, z_top), "Altar_Stone_Light")
        obj = mb.finish(stair["name"], coll, root)
        obj["azimuth_deg"] = stair["azimuth"]
        obj["cardinal"] = stair["cardinal"]
        out.append(obj)

        # balustrade rails
        rb = MB()
        for side in (-1.0, 1.0):
            tc = side * S.RAIL_T_OFFSET
            h = S.RAIL_HALF_W
            A0, A1 = W(S.RAIL_R_OUT, tc - h, S.RAIL_Z_BOT_OUT), W(S.RAIL_R_OUT, tc + h, S.RAIL_Z_BOT_OUT)
            B0, B1 = W(S.RAIL_R_OUT, tc - h, S.RAIL_Z_TOP_OUT), W(S.RAIL_R_OUT, tc + h, S.RAIL_Z_TOP_OUT)
            C0, C1 = W(S.RAIL_R_IN, tc - h, S.RAIL_Z_TOP_IN), W(S.RAIL_R_IN, tc + h, S.RAIL_Z_TOP_IN)
            D0, D1 = W(S.RAIL_R_IN, tc - h, S.RAIL_Z_BOT_IN), W(S.RAIL_R_IN, tc + h, S.RAIL_Z_BOT_IN)
            # side faces
            rb.quad(A1, D1, C1, B1, "Altar_Stone_B")   # +t side
            rb.quad(A0, B0, C0, D0, "Altar_Stone_C")   # -t side
            rb.quad(B0, B1, C1, C0, "Altar_Gold")      # sloped top handrail
            rb.quad(A0, D0, D1, A1, "Altar_Stone_C")   # underside
            rb.quad(A0, A1, B1, B0, "Altar_Gold_Dark")  # outer end cap
            rb.quad(D1, D0, C0, C1, "Altar_Gold_Dark")  # inner end cap
            # faceted newel finials at the foot and head of each rail
            er = Vector((math.cos(a), math.sin(a), 0.0))
            et = Vector((-math.sin(a), math.cos(a), 0.0))
            ez = Vector((0.0, 0.0, 1.0))
            foot = Vector(W(S.RAIL_R_OUT, tc, S.RAIL_Z_TOP_OUT + S.RAIL_FINIAL_H * 0.85))
            head = Vector(W(S.RAIL_R_IN, tc, S.RAIL_Z_TOP_IN + S.RAIL_FINIAL_H * 0.85))
            for c in (foot, head):
                rb.octahedron(c, er * 0.021, et * 0.021, ez * S.RAIL_FINIAL_H, "Altar_Gold")
        rail = rb.finish(stair["name"] + "_Rail", coll, root)
        out.append(rail)
    print("  stairs:", [o.name for o in out])
    return out


# ===========================================================================
# Formation rings
# ===========================================================================
GLYPH_TEMPLATES = [
    # each stroke: (u0, v0, half_u, half_v, rotation_deg) in the ring's local tangent/radial frame
    [(0, 0.022, 0.026, 0.0055, 0), (0, 0.002, 0.021, 0.0055, 0), (0, -0.022, 0.026, 0.0055, 0), (0, 0, 0.006, 0.030, 0), (0.026, -0.026, 0.0065, 0.0065, 45)],
    [(0, -0.026, 0.030, 0.006, 0), (-0.020, 0.0, 0.006, 0.026, 0), (0, 0.003, 0.006, 0.030, 0), (0.020, 0.0, 0.006, 0.026, 0), (-0.027, 0.026, 0.0065, 0.0065, 45)],
    [(-0.016, 0.004, 0.006, 0.024, -32), (0.016, 0.004, 0.006, 0.024, 32), (0, -0.006, 0.006, 0.024, 0), (-0.022, 0.027, 0.012, 0.005, 0)],
    [(0, 0.004, 0.006, 0.030, 0), (-0.015, 0.022, 0.014, 0.005, 0), (-0.018, -0.008, 0.016, 0.005, 0), (0.016, 0.008, 0.014, 0.005, 0), (0.004, -0.027, 0.018, 0.005, 0)],
    [(0, 0.027, 0.026, 0.006, 0), (0, -0.027, 0.026, 0.006, 0), (-0.020, 0, 0.006, 0.028, 0), (0.020, 0, 0.006, 0.028, 0), (0, -0.002, 0.005, 0.018, 0)],
    [(0, 0.026, 0.026, 0.006, 0), (-0.020, -0.004, 0.006, 0.022, 0), (0.020, -0.004, 0.006, 0.022, 0), (0, -0.004, 0.020, 0.006, 0), (0, -0.027, 0.020, 0.006, 0)],
    [(0, 0.026, 0.026, 0.006, 0), (-0.012, 0.0, 0.006, 0.021, -28), (0.014, 0.0, 0.006, 0.021, 28), (0, -0.027, 0.028, 0.006, 0), (0.026, 0.023, 0.0065, 0.0065, 45)],
    [(0, -0.002, 0.006, 0.028, 0), (-0.019, 0.014, 0.006, 0.018, -24), (0.019, 0.014, 0.006, 0.018, 24), (0, -0.025, 0.026, 0.006, 0), (0.026, 0.024, 0.0065, 0.0065, 45)],
    [(0, 0.026, 0.026, 0.006, 0), (0, 0.011, 0.006, 0.019, 0), (0, -0.007, 0.020, 0.006, 0), (-0.018, -0.017, 0.006, 0.017, 0), (0.018, -0.017, 0.006, 0.017, 0)],
    [(0, 0.027, 0.019, 0.006, 0), (-0.016, 0.0, 0.006, 0.028, 0), (0.016, 0.0, 0.006, 0.028, 0), (0, 0.004, 0.015, 0.005, 0), (0, -0.027, 0.019, 0.006, 0), (-0.025, 0.017, 0.006, 0.006, 45)],
]


def add_ring_glyphs(mb, R, mat):
    count = S.RING_GLYPH_COUNT
    z_half = S.RING_GLYPH_Z_HALF
    for g in range(count):
        beta = 2.0 * math.pi * g / count + math.radians(S.RING_GLYPH_PHASE_DEG)
        er = Vector((math.cos(beta), math.sin(beta), 0.0))
        et = Vector((-math.sin(beta), math.cos(beta), 0.0))
        ez = Vector((0.0, 0.0, 1.0))
        Rg = R + S.RING_GLYPH_R_OFFSET
        strokes = GLYPH_TEMPLATES[g % len(GLYPH_TEMPLATES)]
        for (u0, v0, hu, hv, deg) in strokes:
            ang = math.radians(deg)
            a_u = et * math.cos(ang) + er * math.sin(ang)    # across the stroke
            a_v = -et * math.sin(ang) + er * math.cos(ang)   # along the stroke
            centre = er * (Rg + v0) + et * u0
            # (a_v, a_u, ez) is right-handed: a_v x a_u = +ez
            mb.box_basis(centre, a_v * (2 * hv), a_u * (2 * hu), ez * (2 * z_half), mat)
        # small diamond in the lane between glyphs
        bd = 2.0 * math.pi * (g + 0.5) / count + math.radians(S.RING_GLYPH_PHASE_DEG)
        erd = Vector((math.cos(bd), math.sin(bd), 0.0))
        etd = Vector((-math.sin(bd), math.cos(bd), 0.0))
        cd = erd * (R + S.RING_DIAMOND_R_OFFSET)
        mb.octahedron(cd, erd * S.RING_DIAMOND_R, etd * S.RING_DIAMOND_R, Vector((0, 0, 1)) * (z_half * 1.5), mat)


def build_rings(coll, root):
    objs = []
    for ring in S.RINGS:
        R, mat = ring["radius"], ring["mat"]
        mb = MB()
        add_torus(mb, R, S.RING_TUBE_R, S.RING_MAJOR_SEG, S.RING_TUBE_SIDES, mat, phase=0.0)
        add_torus(mb, R - S.RING_INNER_OFFSET, S.RING_INNER_TUBE_R, S.RING_MAJOR_SEG, S.RING_INNER_TUBE_SIDES, mat, phase=0.0)
        add_ring_glyphs(mb, R, mat)
        obj = mb.finish(ring["name"], coll, root, location=(0.0, 0.0, ring["z"]))
        obj.rotation_mode = "XYZ"
        obj["band_radius"] = R
        obj["turns_per_loop"] = ring["turns"]
        obj["z_height"] = ring["z"]
        objs.append(obj)
    print("  rings:", [(o.name, o["band_radius"], o["turns_per_loop"]) for o in objs])
    return objs


# ===========================================================================
# Flying swords
# ===========================================================================
def add_ring_stack(mb, rings, sides, mat, phase=0.0, tip=None, cap_start=False):
    """rings: [(y, radius)] ascending in y; outward normals; optional tip beyond last ring."""
    pts = []
    for (y, r) in rings:
        pts.append([(r * math.cos(2 * math.pi * k / sides + phase), y, r * math.sin(2 * math.pi * k / sides + phase)) for k in range(sides)])
    for a, b in zip(pts[:-1], pts[1:]):
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.quad(a[k], b[k], b[k2], a[k2], mat)
    if cap_start:
        c = (0.0, rings[0][0], 0.0)
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.tri(c, pts[0][k], pts[0][k2], mat)
    if tip is not None:
        ty, tz = tip
        t = (0.0, ty, tz)
        b = pts[-1]
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.tri(t, b[k], b[k2], mat)


def build_sword_mb():
    mb = MB()
    # ---- blade: diamond cross-section, stations ascending in +Y
    stations = [(-0.085, 0.058, 0.017), (0.075, 0.050, 0.014), (0.200, 0.036, 0.010)]

    def ring(y, w, t):
        return {"L": (-w / 2, y, 0.0), "T": (0.0, y, t / 2), "R": (w / 2, y, 0.0), "B": (0.0, y, -t / 2)}

    rs = [ring(*s) for s in stations]
    tip = (0.0, S.SWORD_TIP_Y, 0.0)
    facet_order = [("L", "T", "Sword_Blade"), ("T", "R", "Sword_Blade_Light"), ("R", "B", "Sword_Blade"), ("B", "L", "Sword_Blade_Light")]
    for a, b in zip(rs[:-1], rs[1:]):
        for p, q, mat in facet_order:
            mb.quad(a[p], a[q], b[q], b[p], mat)
    for p, q, mat in facet_order:
        mb.tri(rs[-1][p], rs[-1][q], tip, mat)
    mb.quad(rs[0]["L"], rs[0]["B"], rs[0]["R"], rs[0]["T"], "Sword_Blade")  # base cap (hidden in guard)

    # ---- glowing fuller / rune line riding the ridge, proud of both faces
    fr = [(0.0, -0.060, 0.0042, 0.0100), (0.0, 0.205, 0.0026, 0.0072)]

    def fring(y, hw, ht):
        return {"L": (-hw, y, 0.0), "T": (0.0, y, ht), "R": (hw, y, 0.0), "B": (0.0, y, -ht)}

    fa, fb = fring(fr[0][1], fr[0][2], fr[0][3]), fring(fr[1][1], fr[1][2], fr[1][3])
    for p, q in (("L", "T"), ("T", "R"), ("R", "B"), ("B", "L")):
        mb.quad(fa[p], fa[q], fb[q], fb[p], "Sword_Rune")
    mb.quad(fa["L"], fa["B"], fa["R"], fa["T"], "Sword_Rune")
    mb.quad(fb["L"], fb["T"], fb["R"], fb["B"], "Sword_Rune")

    # ---- gold guard: centre block, two wings, faceted wing gems
    mb.box_xyz((0.0, -0.0985, 0.0), (0.046, 0.027, 0.040), "Sword_Gold")
    for side in (-1.0, 1.0):
        mb.box_xyz((side * 0.045, -0.096, 0.005), (0.052, 0.019, 0.025), "Sword_Gold")
        mb.octahedron((side * 0.077, -0.096, 0.007), (0.013, 0, 0), (0, 0.011, 0), (0, 0, 0.012), "Altar_Gold_Dark")

    # ---- wrapped teal grip (octagonal, gently swollen)
    add_ring_stack(mb, [(-0.215, 0.0155), (-0.165, 0.0200), (-0.113, 0.0170)], 8, "Sword_Grip")

    # ---- gold ferrule at the top of the grip
    add_ring_stack(mb, [(-0.130, 0.0215), (-0.112, 0.0215)], 8, "Sword_Gold", cap_start=True)

    # ---- faceted gold pommel ending in a point
    add_ring_stack(mb, [(-0.232, 0.0260), (-0.250, 0.0190), (-0.264, 0.0080)], 6, "Sword_Gold", tip=(-0.270, 0.0), cap_start=True)
    add_ring_stack(mb, [(-0.216, 0.0170), (-0.232, 0.0260)], 6, "Sword_Gold")

    # ---- red tassel: short cord + faceted bead
    mb.box_xyz((0.0, -0.284, 0.0), (0.005, 0.022, 0.005), "Sword_Tassel")
    mb.octahedron((0.0, -0.294, 0.0), (0.008, 0, 0), (0, 0.006, 0), (0, 0, 0.008), "Sword_Tassel")
    return mb


def build_swords(coll, root):
    objs = []
    for k, name in enumerate(S.SWORD_NAMES):
        mb = build_sword_mb()
        x, y, z, theta = S.sword_state(k, S.FRAME_START)
        obj = mb.finish(name, coll, root, location=(x, y, z))
        obj.rotation_mode = "XYZ"
        obj["sword_index"] = k + 1
        obj["orbit_radius"] = S.SWORD_ORBIT_R
        obj["phase_rad"] = 2.0 * math.pi * k / 9.0
        objs.append(obj)
    print("  swords:", [o.name for o in objs])
    return objs


# ===========================================================================
# Spark motes
# ===========================================================================
def build_motes(coll, root):
    rng = random.Random(S.MOTE_SEED)
    mb = MB()
    for _ in range(S.MOTE_COUNT):
        r = 0.55 + 0.86 * rng.random()
        th = 2.0 * math.pi * rng.random()
        z = 0.55 + 1.05 * (rng.random() ** 1.1)
        s = 0.007 + 0.012 * rng.random()
        er = Vector((math.cos(th), math.sin(th), 0.0))
        et = Vector((-math.sin(th), math.cos(th), 0.0))
        ez = Vector((0.0, 0.0, 1.0))
        mb.octahedron(er * r + Vector((0, 0, z)), er * s, et * s, ez * (s * 1.35), "Mote_Glow")
    obj = mb.finish(S.MOTE_OBJ, coll, root)
    print("  motes:", S.MOTE_COUNT, "in", obj.name)
    return obj


# ===========================================================================
# Animation
# ===========================================================================
def action_fcurves(obj):
    ad = obj.animation_data
    act = ad.action
    slot = ad.action_slot
    return act.layers[0].strips[0].channelbag(slot).fcurves


def make_linear(obj):
    for fc in action_fcurves(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.extrapolation = "LINEAR"


def animate_rings(rings):
    for ring, spec in zip(rings, S.RINGS):
        turns = spec["turns"]
        ring.rotation_euler = (0.0, 0.0, 0.0)
        ring.keyframe_insert("rotation_euler", index=2, frame=S.FRAME_START)
        ring.rotation_euler = (0.0, 0.0, turns * 2.0 * math.pi)
        ring.keyframe_insert("rotation_euler", index=2, frame=S.FRAME_END)
        make_linear(ring)
        ring.animation_data.action.name = f"{ring.name}_Spin"


def animate_swords(swords):
    for k, obj in enumerate(swords):
        for f in range(S.FRAME_START, S.FRAME_END + 1):
            x, y, z, theta = S.sword_state(k, f)
            obj.location = (x, y, z)
            obj.rotation_euler = (0.0, 0.0, theta)
            obj.keyframe_insert("location", frame=f)
            obj.keyframe_insert("rotation_euler", frame=f)
        make_linear(obj)
        obj.animation_data.action.name = f"{obj.name}_Orbit"


# ===========================================================================
# Studio: backdrop, lights, cameras, compositor, render config
# ===========================================================================
def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def build_backdrop_material(frame_w, frame_h):
    """Emission backdrop whose gradient, nebula, moon and stars are laid out in
    frame coordinates (0..1 across the hero camera frame), not plane coordinates."""
    mat = bpy.data.materials.new("Backdrop_Xianxia_Night")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links

    def node(kind, loc, label=None, **props):
        nd = N.new(kind)
        nd.location = loc
        if label:
            nd.label = label
        for key, val in props.items():
            setattr(nd, key, val)
        return nd

    def mathn(op, loc, a=None, b=None, c=None, label=None):
        nd = node("ShaderNodeMath", loc, label, operation=op)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                nd.inputs[i].default_value = v
            else:
                L.new(v, nd.inputs[i])
        return nd.outputs[0]

    out = node("ShaderNodeOutputMaterial", (3000, 0))
    emit = node("ShaderNodeEmission", (2760, 0), "Backdrop Emission")
    emit.inputs["Strength"].default_value = 1.0
    # The 30 x 37.5 m plane carries a 0..1 UV map.  The hero frame is only a
    # frame_w x frame_h window at its centre, so remap UV -> frame coords.
    tc = node("ShaderNodeTexCoord", (-2700, 0))
    sep = node("ShaderNodeSeparateXYZ", (-2500, 0))
    L.new(tc.outputs["UV"], sep.inputs[0])
    su, sv = 30.0 / frame_w, 37.5 / frame_h
    u = mathn("MULTIPLY_ADD", (-2300, 180), sep.outputs["X"], su, 0.5 - 0.5 * su, label="u in frame 0..1")
    v = mathn("MULTIPLY_ADD", (-2300, -180), sep.outputs["Y"], sv, 0.5 - 0.5 * sv, label="v in frame 0..1")

    # vertical deep-indigo -> midnight-teal gradient
    ramp = node("ShaderNodeValToRGB", (-2000, 360), "Indigo to Midnight Teal")
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    stops = [(0.00, "#010309"), (0.14, "#03101F"), (0.30, "#051A2C"), (0.48, "#071B36"),
             (0.64, "#081633"), (0.80, "#060C24"), (1.00, "#02030B")]
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = lin(stops[0][1])
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = lin(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = lin(hx)
    L.new(v, ramp.inputs["Fac"])
    cur = ramp.outputs["Color"]

    def radial_glow(label, uc, vc, su, sv, radius, hx, strength, loc):
        nonlocal cur
        du = mathn("SUBTRACT", loc, u, uc)
        du2 = mathn("DIVIDE", (loc[0] + 170, loc[1]), du, su)
        dv = mathn("SUBTRACT", (loc[0], loc[1] - 170), v, vc)
        dv2 = mathn("DIVIDE", (loc[0] + 170, loc[1] - 170), dv, sv)
        a2 = mathn("MULTIPLY", (loc[0] + 340, loc[1]), du2, du2)
        b2 = mathn("MULTIPLY", (loc[0] + 340, loc[1] - 170), dv2, dv2)
        sm = mathn("ADD", (loc[0] + 510, loc[1] - 80), a2, b2)
        dist = mathn("SQRT", (loc[0] + 680, loc[1] - 80), sm)
        mr = node("ShaderNodeMapRange", (loc[0] + 860, loc[1] - 80), label, interpolation_type="SMOOTHSTEP", clamp=True)
        L.new(dist, mr.inputs["Value"])
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = radius
        mr.inputs["To Min"].default_value = 1.0
        mr.inputs["To Max"].default_value = 0.0
        r_, g_, b_ = lin(hx)[:3]
        mul = node("ShaderNodeMixRGB", (loc[0] + 860, loc[1] + 130), label + " Glow")
        mul.blend_type = "MULTIPLY"
        mul.inputs["Fac"].default_value = 1.0
        mul.inputs["Color1"].default_value = (r_ * strength, g_ * strength, b_ * strength, 1.0)
        L.new(mr.outputs["Result"], mul.inputs["Color2"])
        add = node("ShaderNodeMixRGB", (loc[0] + 1100, loc[1] + 60), "Add " + label)
        add.blend_type = "ADD"
        add.inputs["Fac"].default_value = 1.0
        L.new(cur, add.inputs["Color1"])
        L.new(mul.outputs["Color"], add.inputs["Color2"])
        cur = add.outputs["Color"]
        return cur

    x0 = -2000
    radial_glow("Teal Nebula", 0.50, 0.645, 0.34, 0.17, 1.7, "#0F7A8C", 0.30, (x0, 120))
    radial_glow("Violet Nebula", 0.74, 0.76, 0.24, 0.18, 1.7, "#4030B0", 0.30, (x0, -160))
    radial_glow("Cyan Cloud", 0.20, 0.64, 0.20, 0.20, 1.7, "#1784AA", 0.22, (x0, -440))
    radial_glow("Indigo Cloud", 0.82, 0.50, 0.20, 0.15, 1.7, "#3A2494", 0.22, (x0, -720))
    radial_glow("Warm Horizon", 0.50, 0.50, 0.32, 0.07, 1.7, "#8A5E28", 0.20, (x0, -1000))
    radial_glow("Moon Halo", 0.175, 0.855, 0.10, 0.125, 1.6, "#2D4C9E", 0.36, (x0, -1280))
    radial_glow("Moon Disc", 0.175, 0.855, 0.021, 0.026, 1.18, "#CFE0FF", 0.80, (x0, -1560))

    # stars: voronoi points masked by low-frequency noise
    comb = node("ShaderNodeCombineXYZ", (200, -900), "Star Lattice")
    L.new(u, comb.inputs["X"])
    L.new(mathn("MULTIPLY", (20, -980), v, 1.25), comb.inputs["Y"])
    vor = node("ShaderNodeTexVoronoi", (380, -900), "Star Cells", voronoi_dimensions="2D", feature="F1", distance="EUCLIDEAN")
    L.new(comb.outputs["Vector"], vor.inputs["Vector"])
    vor.inputs["Scale"].default_value = 16.0
    if "Randomness" in vor.inputs:
        vor.inputs["Randomness"].default_value = 1.0
    core = node("ShaderNodeMapRange", (600, -900), "Star Core", interpolation_type="SMOOTHSTEP", clamp=True)
    L.new(vor.outputs["Distance"], core.inputs["Value"])
    core.inputs["From Min"].default_value = 0.0
    core.inputs["From Max"].default_value = 0.058
    core.inputs["To Min"].default_value = 1.0
    core.inputs["To Max"].default_value = 0.0
    sq = mathn("POWER", (800, -900), core.outputs["Result"], 2.6)
    sepc = node("ShaderNodeSeparateColor", (600, -1120))
    L.new(vor.outputs["Color"], sepc.inputs["Color"])
    bright = mathn("MULTIPLY_ADD", (820, -1120), sepc.outputs[0], 1.25, 0.18)
    noise = node("ShaderNodeTexNoise", (380, -1350), "Star Zone Mask")
    L.new(comb.outputs["Vector"], noise.inputs["Vector"])
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 2.0
    nmask = node("ShaderNodeMapRange", (620, -1350), interpolation_type="SMOOTHSTEP", clamp=True)
    L.new(noise.outputs["Fac"], nmask.inputs["Value"])
    nmask.inputs["From Min"].default_value = 0.46
    nmask.inputs["From Max"].default_value = 0.60
    nmask.inputs["To Min"].default_value = 0.05
    nmask.inputs["To Max"].default_value = 1.0
    s1 = mathn("MULTIPLY", (1040, -960), sq, bright)
    s2 = mathn("MULTIPLY", (1220, -1040), s1, nmask.outputs["Result"])
    s3 = mathn("MULTIPLY", (1400, -1040), s2, 0.80)
    starc = node("ShaderNodeMixRGB", (1600, -1040), "Star Colour")
    starc.blend_type = "MULTIPLY"
    starc.inputs["Fac"].default_value = 1.0
    starc.inputs["Color1"].default_value = (0.78, 0.88, 1.0, 1.0)
    L.new(s3, starc.inputs["Color2"])
    add = node("ShaderNodeMixRGB", (1900, -820), "Add Stars")
    add.blend_type = "ADD"
    add.inputs["Fac"].default_value = 1.0
    L.new(cur, add.inputs["Color1"])
    L.new(starc.outputs["Color"], add.inputs["Color2"])
    cur = add.outputs["Color"]

    L.new(cur, emit.inputs["Color"])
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
        mw = ev.matrix_world
        for vtx in me.vertices:
            pts.append(mw @ vtx.co)
        ev.to_mesh_clear()
    return pts


def setup_studio(scene):
    world = bpy.data.worlds.new("Night_Indigo_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = lin(S.WORLD_HEX)
    bg.inputs["Strength"].default_value = S.WORLD_STRENGTH
    return world


def create_backdrop(studio, frame_w, frame_h, center, cam_dir):
    rot = cam_dir.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0)), rot @ Vector((0, 0, 1))
    W, H = 30.0, 37.5
    me = bpy.data.meshes.new("Studio_Backdrop")
    me.from_pydata([(-W / 2, -H / 2, 0), (W / 2, -H / 2, 0), (W / 2, H / 2, 0), (-W / 2, H / 2, 0)],
                   [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for li, (cu, cv) in zip(range(4), ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))):
        uv.data[li].uv = (cu, cv)
    me.materials.append(build_backdrop_material(frame_w, frame_h))
    me.update()
    bd = bpy.data.objects.new("Studio_Backdrop", me)
    studio.objects.link(bd)
    bd["role"] = "backdrop"
    place_backdrop(bd, center, cam_dir)
    return bd


def place_backdrop(bd, center, cam_dir):
    rot = cam_dir.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0)), rot @ Vector((0, 0, 1))
    pos = Vector(center) - Vector(cam_dir) * 22.0
    bd.matrix_world = Matrix.Translation(pos) @ Matrix((
        (right.x, up.x, normal.x, 0.0), (right.y, up.y, normal.y, 0.0),
        (right.z, up.z, normal.z, 0.0), (0.0, 0.0, 0.0, 1.0)))
    bd.hide_select = True


def build_lights(studio):
    def add_sun(name, to_sun, energy, hexc, angle_deg, role):
        data = bpy.data.lights.new(name, "SUN")
        data.energy = energy
        data.angle = math.radians(angle_deg)
        data.color = lin(hexc)[:3]
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        d = Vector(to_sun).normalized()
        obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        obj.location = d * 10.0
        obj["role"] = role
        obj["color_hex"] = hexc
        obj["elevation_deg"] = round(math.degrees(math.asin(d.z)), 4)
        obj["azimuth_deg"] = round(math.degrees(math.atan2(d.y, d.x)), 4)
        return obj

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

    lights = []
    # cool moon key from upper front-left of the hero camera
    lights.append(add_sun("Light_Moon_Sun", (-0.30, -0.80, 0.98), 1.6, "#A9C6FF", 5.0, "moon_key"))
    lights.append(add_area("Light_Key_Soft", (1.9, -2.5, 3.3), (0.0, 0.0, 0.55), 10.0, "#CFE0FF", 3.0, "cool_key"))
    lights.append(add_area("Light_Fill_Warm", (1.2, -2.5, 1.0), (0.0, 0.0, 0.35), 13.0, "#FFC98A", 2.4, "warm_fill"))
    lights.append(add_area("Light_Rim_Cyan", (-2.0, 1.7, 2.1), (0.0, 0.0, 1.0), 46.0, "#35D8FF", 1.6, "cyan_rim"))
    lights.append(add_area("Light_Rim_Violet", (1.9, 1.8, 1.8), (0.0, 0.0, 1.1), 38.0, "#9B5CFF", 1.6, "violet_rim"))
    lights.append(add_point("Light_Taiji_Spill", (0.0, 0.0, 0.70), 0.5, "#FFD48A", 0.25, "taiji_spill"))
    for lo in lights:
        print(f"  light {lo.name}: {lo.data.type} energy {lo.data.energy} {lo.get('color_hex')}")
    return lights


def setup_cameras(scene, studio, root):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for f in range(S.FRAME_START, S.FRAME_END + 1, 10):
        scene.frame_set(f)
        dg.update()
        pts.extend(collect_points(list(bpy.data.collections[S.DIORAMA_COLL].all_objects), dg))
    scene.frame_set(S.FRAME_START)
    dg.update()

    cam_dir = Vector(S.hero_direction()).normalized()
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    aspect = S.HERO_RES[0] / S.HERO_RES[1]
    fit_ortho_camera(cam, cam_dir, pts, aspect, S.HERO_MARGIN)
    cam["res_x"] = S.HERO_RES[0]
    cam["res_y"] = S.HERO_RES[1]
    cam["exposure"] = S.HERO_EXPOSURE
    cam["hero_direction_blender"] = list(cam_dir)
    cam["hero_direction_three"] = list(S.hero_direction_three())
    cam["is_hero"] = True
    center = cam.location - cam_dir * 18.0
    backdrop = create_backdrop(studio, cam["frame_width"], cam["frame_height"], center, cam_dir)

    def persp(name, loc, target, lens, res, exposure, is_hero=False):
        cd = bpy.data.cameras.new(name)
        co = bpy.data.objects.new(name, cd)
        studio.objects.link(co)
        cd.type = "PERSP"
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        co.location = Vector(loc)
        look_at(co, target)
        co["res_x"] = res[0]
        co["res_y"] = res[1]
        co["exposure"] = exposure
        co["is_hero"] = is_hero
        return co

    # close-up of the top tier: taiji, rim and the eight trigrams
    persp("Cam_Taiji", (0.45, -1.05, 1.72), (0.0, 0.0, 0.45), 40.0, S.DETAIL_RES, S.HERO_EXPOSURE - 0.05)
    # close-up of the formation rings and circling swords
    persp("Cam_Rings", (1.25, -3.05, 1.95), (0.05, 0.0, 1.10), 54.0, S.DETAIL_RES, S.HERO_EXPOSURE)
    print("  cameras: Cam_Hero (ORTHO), Cam_Taiji (PERSP), Cam_Rings (PERSP)")
    return cam, backdrop


def setup_compositor(scene):
    ng = bpy.data.node_groups.new(S.COMP_GROUP, "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.location = (-620, 60)
    rl.label = "Render Layers"

    def config_glare(nd, params, loc, label):
        nd.location = loc
        nd.label = label
        nd.inputs["Type"].default_value = params["type"]
        nd.inputs["Quality"].default_value = params["quality"]
        nd.inputs["Threshold"].default_value = params["threshold"]
        nd.inputs["Smoothness"].default_value = params["smoothness"]
        nd.inputs["Strength"].default_value = params["strength"]
        nd.inputs["Saturation"].default_value = params["saturation"]
        nd.inputs["Size"].default_value = params["size"]
        nd.inputs["Clamp"].default_value = params["clamp"]
        nd.inputs["Maximum"].default_value = params["maximum"]

    bloom = ng.nodes.new("CompositorNodeGlare")
    config_glare(bloom, S.BLOOM, (-260, 150), "Qi Bloom")
    halo = ng.nodes.new("CompositorNodeGlare")
    config_glare(halo, S.HALO, (60, 150), "Qi Fog Halo")
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (380, 150)
    out.label = "Composite"
    ng.links.new(rl.outputs["Image"], bloom.inputs["Image"])
    ng.links.new(bloom.outputs["Image"], halo.inputs["Image"])
    ng.links.new(halo.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    print("  compositor:", ng.name, [n.bl_idname for n in ng.nodes])
    return ng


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
    cy.max_bounces = 5
    cy.diffuse_bounces = 2
    cy.glossy_bounces = 3
    cy.transmission_bounces = 2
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


def tri_census():
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    rows = {}
    for obj in bpy.data.collections[S.DIORAMA_COLL].all_objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        rows[obj.name] = len(me.loop_triangles)
        ev.to_mesh_clear()
    return sum(rows.values()), rows


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    scene = bpy.context.scene
    scene.name = S.SCENE_NAME

    diorama = bpy.data.collections.new(S.DIORAMA_COLL)
    studio = bpy.data.collections.new(S.STUDIO_COLL)
    scene.collection.children.link(diorama)
    scene.collection.children.link(studio)

    root = bpy.data.objects.new(S.ROOT_EMPTY, None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.4
    diorama.objects.link(root)

    make_materials()
    dg = bpy.context.evaluated_depsgraph_get()
    build_tiers(diorama, root, dg)
    build_taiji(diorama, root)
    build_trigrams(diorama, root)
    build_stairs(diorama, root)
    rings = build_rings(diorama, root)
    swords = build_swords(diorama, root)
    build_motes(diorama, root)

    animate_rings(rings)
    animate_swords(swords)
    scene.frame_set(S.FRAME_START)
    bpy.context.view_layer.update()

    setup_studio(scene)
    build_lights(studio)
    hero_cam, _bd = setup_cameras(scene, studio, root)
    scene.camera = hero_cam
    setup_compositor(scene)
    configure_render(scene)
    scene.frame_set(S.FRAME_START)
    bpy.context.view_layer.update()

    total, rows = tri_census()
    print(f"DIORAMA objects: {len([o for o in diorama.all_objects])} (root + {len(rows)} meshes)")
    for name in sorted(rows):
        print(f"  TRIS {name}: {rows[name]}")
    print(f"TOTAL evaluated triangles: {total}")
    names = sorted(o.name for o in diorama.all_objects if o is not root)
    expected = sorted(S.ROOT_CHILDREN)
    if names != expected:
        raise SystemExit(f"diorama children mismatch:\n extra {set(names) - set(expected)}\n missing {set(expected) - set(names)}")
    bpy.ops.wm.save_as_mainfile(filepath=S.BLEND_PATH)
    print("SAVED", S.BLEND_PATH)


if __name__ == "__main__":
    main()
