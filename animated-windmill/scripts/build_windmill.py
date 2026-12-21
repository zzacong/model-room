"""Build Windrose Mill: a rustic stone windmill with four lattice sails.

Run:  Blender -b --factory-startup --python scripts/build_windmill.py

Everything is modelled procedurally in metres at real scale. Geometry lives in
the `WindmillSetup` collection (exported to model.glb); the plaster cyclorama,
lights and cameras live in `Studio` and are never exported.

The tower faces -Y. The rotor sits on the front, the Hub empty carries the
keyframed rotation and the four blades are parented to it. Scene timing is
24 fps, frames 1-240: the hub turns 900 degrees in 240 frames, which is one
360-degree revolution every 4 seconds. The rotor has four identical blades, so
the closing key at frame 241 (900 degrees = ten quarter turns) lands on the
same pose as frame 1 and the loop is seamless.
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Matrix, Vector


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
TEX_DIR = os.path.join(ROOT, "assets", "textures")
R = math.radians
rng = random.Random(20261221)

# ----------------------------------------------------------------------------- dimensions
FPS = 24
FRAME_START = 1
FRAME_END = 240
SPIN_DEGREES = 900.0  # 360 deg / 4 s over a 10 s timeline; 4-fold rotor makes it loop

TOWER_H = 5.0
TOWER_R0 = 1.62
TOWER_R1 = 1.14
TOWER_THICK = 0.34
WALL_TILE = 1.15
COURSE_COUNT = 17

HUB_Z = 4.05
HUB_Y = -1.72
BLADE_TIP = 2.95

ROOF_EAVE_Z = 5.10
ROOF_APEX_Z = 6.98
ROOF_EAVE_R = 1.64
ROOF_APEX_R = 0.075
SHINGLE_TIERS = 6

COBBLE_RINGS = [(1.60, 1.96, 20), (1.96, 2.32, 26), (2.32, 2.67, 32)]


def tower_radius(z):
    return TOWER_R0 + (TOWER_R1 - TOWER_R0) * (z / TOWER_H)


# ----------------------------------------------------------------------------- bmesh helpers
class MeshBuilder:
    def __init__(self):
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.tint_layer = self.bm.loops.layers.float_color.new("Tint")

    def vert(self, co):
        if isinstance(co, Vector):
            return self.bm.verts.new(co)
        return self.bm.verts.new(co)

    def face(self, verts, uvs, tint=(1.0, 1.0, 1.0), mat=0, smooth=False):
        f = self.bm.faces.new(verts)
        f.material_index = mat
        f.smooth = smooth
        for loop, uv in zip(f.loops, uvs):
            loop[self.uv_layer].uv = uv
            loop[self.tint_layer] = (tint[0], tint[1], tint[2], 1.0)
        return f

    def quad(self, pts, uvs, tint=(1.0, 1.0, 1.0), mat=0, smooth=False):
        return self.face([self.vert(p) for p in pts], uvs, tint, mat, smooth)

    def tri(self, pts, uvs, tint=(1.0, 1.0, 1.0), mat=0, smooth=False):
        return self.face([self.vert(p) for p in pts], uvs, tint, mat, smooth)

    def to_object(self, name, materials, collection, *, bevel=None, weighted=False):
        mesh = bpy.data.meshes.new(name)
        self.bm.normal_update()
        self.bm.to_mesh(mesh)
        self.bm.free()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        for mat in materials:
            mesh.materials.append(mat)
        if bevel is not None:
            width, segments = bevel
            mod = obj.modifiers.new("Bevel", "BEVEL")
            mod.width = width
            mod.segments = segments
            mod.limit_method = "ANGLE"
            mod.angle_limit = R(32.0)
            mod.use_clamp_overlap = True
        if weighted:
            wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
            wn.keep_sharp = True
            wn.weight = 50
        return obj


def uv_box(p, axes, grain, tile, uv_off):
    a_axis, b_axis = axes
    if grain in axes:
        u_axis = grain
        v_axis = b_axis if a_axis == grain else a_axis
    else:
        u_axis, v_axis = a_axis, b_axis
    idx = {"x": 0, "y": 1, "z": 2}
    return (p[idx[u_axis]] / tile + uv_off[0], p[idx[v_axis]] / tile + uv_off[1])


def add_box(mb, lo, hi, tint=(1.0, 1.0, 1.0), mat=0, grain="z", tile=0.8, uv_off=(0.0, 0.0),
            smooth=True, matrix=None):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    xs, ys, zs = (x0, x1), (y0, y1), (z0, z1)

    def P(i, j, k):
        p = Vector((xs[i], ys[j], zs[k]))
        return matrix @ p if matrix is not None else p

    faces = [
        (((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), ("y", "z")),
        (((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), ("y", "z")),
        (((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ("x", "z")),
        (((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)), ("x", "z")),
        (((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), ("x", "y")),
        (((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), ("x", "y")),
    ]
    for keys, axes in faces:
        pts = [P(*k) for k in keys]
        uvs = [uv_box(Vector(k), axes, grain, tile, uv_off) for k in keys]
        mb.quad(pts, uvs, tint, mat, smooth)


def add_arc_block(mb, a0, a1, z0, z1, r0, r1, thickness, tint, mat=0, tile=WALL_TILE,
                  segs=2, uv_off=(0.0, 0.0), smooth=True):
    """Wedge block around Z: outer radius r0 at z0, r1 at z1, going `thickness` inward."""
    ac = 0.5 * (a0 + a1)
    cols = segs + 1
    outer_bot, outer_top, inner_bot, inner_top = [], [], [], []
    for i in range(cols):
        a = a0 + (a1 - a0) * i / segs
        ca, sa = math.cos(a), math.sin(a)
        outer_bot.append(Vector((r0 * ca, r0 * sa, z0)))
        outer_top.append(Vector((r1 * ca, r1 * sa, z1)))
        inner_bot.append(Vector(((r0 - thickness) * ca, (r0 - thickness) * sa, z0)))
        inner_top.append(Vector(((r1 - thickness) * ca, (r1 - thickness) * sa, z1)))

    def uv_outer(i, z, r):
        a = a0 + (a1 - a0) * i / segs
        return ((a - ac) * r / tile + uv_off[0], z / tile + uv_off[1])

    def uv_side(i, rr, z):
        return (rr / tile + uv_off[0], z / tile + uv_off[1])

    for i in range(segs):
        pts = [outer_bot[i], outer_bot[i + 1], outer_top[i + 1], outer_top[i]]
        uvs = [uv_outer(i, z0, r0), uv_outer(i + 1, z0, r0), uv_outer(i + 1, z1, r1), uv_outer(i, z1, r1)]
        mb.quad(pts, uvs, tint, mat, smooth)
        pts = [inner_bot[i + 1], inner_bot[i], inner_top[i], inner_top[i + 1]]
        uvs = [uv_outer(i + 1, z0, r0 - thickness), uv_outer(i, z0, r0 - thickness),
               uv_outer(i, z1, r1 - thickness), uv_outer(i + 1, z1, r1 - thickness)]
        mb.quad(pts, uvs, tint, mat, smooth)
        pts = [outer_top[i], outer_top[i + 1], inner_top[i + 1], inner_top[i]]
        uvs = [(i * (a1 - a0) / segs * r1 / tile + uv_off[0], r1 / tile + uv_off[1]),
               ((i + 1) * (a1 - a0) / segs * r1 / tile + uv_off[0], r1 / tile + uv_off[1]),
               ((i + 1) * (a1 - a0) / segs * r1 / tile + uv_off[0], (r1 - thickness) / tile + uv_off[1]),
               (i * (a1 - a0) / segs * r1 / tile + uv_off[0], (r1 - thickness) / tile + uv_off[1])]
        mb.quad(pts, uvs, tint, mat, smooth)
        pts = [outer_bot[i], inner_bot[i], inner_bot[i + 1], outer_bot[i + 1]]
        uvs = [(i * (a1 - a0) / segs * r0 / tile + uv_off[0], r0 / tile + uv_off[1]),
               (i * (a1 - a0) / segs * r0 / tile + uv_off[0], (r0 - thickness) / tile + uv_off[1]),
               ((i + 1) * (a1 - a0) / segs * r0 / tile + uv_off[0], (r0 - thickness) / tile + uv_off[1]),
               ((i + 1) * (a1 - a0) / segs * r0 / tile + uv_off[0], r0 / tile + uv_off[1])]
        mb.quad(pts, uvs, tint, mat, smooth)

    mb.quad([outer_bot[0], outer_top[0], inner_top[0], inner_bot[0]],
            [uv_side(0, r0, z0), uv_side(0, r1, z1), uv_side(0, r1 - thickness, z1), uv_side(0, r0 - thickness, z0)],
            tint, mat, smooth)
    mb.quad([outer_bot[segs], inner_bot[segs], inner_top[segs], outer_top[segs]],
            [uv_side(0, r0, z0), uv_side(0, r0 - thickness, z0), uv_side(0, r1 - thickness, z1), uv_side(0, r1, z1)],
            tint, mat, smooth)


def add_lathe(mb, profile, *, axis="z", origin=(0.0, 0.0, 0.0), segs=32, tint=(1.0, 1.0, 1.0), mat=0,
              tile=1.0, uv_off=(0.0, 0.0), smooth=True, cap_start=False, cap_end=False):
    ox, oy, oz = origin

    def point(r, th, h):
        if axis == "z":
            return Vector((ox + r * math.cos(th), oy + r * math.sin(th), oz + h))
        return Vector((ox + r * math.cos(th), oy + h, oz + r * math.sin(th)))

    lengths = [0.0]
    for i in range(1, len(profile)):
        r0, h0 = profile[i - 1]
        r1, h1 = profile[i]
        lengths.append(lengths[-1] + math.hypot(r1 - r0, h1 - h0))

    rings = []
    for r, h in profile:
        if r < 1e-5:
            v = mb.vert(point(0.0, 0.0, h))
            rings.append([v] * segs)
        else:
            rings.append([mb.vert(point(r, 2.0 * math.pi * j / segs, h)) for j in range(segs)])

    for i in range(len(profile) - 1):
        (r0, h0), (r1, h1) = profile[i], profile[i + 1]
        if r0 < 1e-5 and r1 < 1e-5:
            continue
        rmid = max(0.5 * (r0 + r1), 1e-4)
        for j in range(segs):
            j1 = (j + 1) % segs
            th0 = 2.0 * math.pi * j / segs
            th1 = 2.0 * math.pi * (j + 1) / segs
            v0 = th0 * rmid / tile + uv_off[1]
            v1 = th1 * rmid / tile + uv_off[1]
            u0 = lengths[i] / tile + uv_off[0]
            u1 = lengths[i + 1] / tile + uv_off[0]
            if axis == "z":
                quad = [(rings[i][j], (u0, v0)), (rings[i][j1], (u0, v1)),
                        (rings[i + 1][j1], (u1, v1)), (rings[i + 1][j], (u1, v0))]
            else:
                quad = [(rings[i][j], (u0, v0)), (rings[i + 1][j], (u1, v0)),
                        (rings[i + 1][j1], (u1, v1)), (rings[i][j1], (u0, v1))]
            pts, uvs = [], []
            for v, uv in quad:
                if not pts or pts[-1] is not v:
                    pts.append(v)
                    uvs.append(uv)
            if len(pts) > 1 and pts[0] is pts[-1]:
                pts.pop()
                uvs.pop()
            if len(pts) >= 3:
                mb.face(pts, uvs, tint, mat, smooth)

    for do_cap, idx, sign in ((cap_start, 0, -1), (cap_end, -1, 1)):
        if not do_cap:
            continue
        r, h = profile[idx]
        if r < 1e-5:
            continue
        c = mb.vert(point(0.0, 0.0, h))

        def uv_cap(pt):
            if axis == "z":
                return ((pt.x - ox) / tile + uv_off[0], (pt.y - oy) / tile + uv_off[1])
            return ((pt.x - ox) / tile + uv_off[0], (pt.z - oz) / tile + uv_off[1])

        for j in range(segs):
            j1 = (j + 1) % segs
            a, b = rings[idx][j], rings[idx][j1]
            if axis == "z":
                order = [c, b, a] if sign < 0 else [c, a, b]
            else:
                order = [c, a, b] if sign < 0 else [c, b, a]
            mb.face(order, [uv_cap(v.co) for v in order], tint, mat, smooth)


def add_torus(mb, center, major_r, minor_r, *, axis="y", segs_major=28, segs_minor=10,
              tint=(1.0, 1.0, 1.0), mat=0, tile=0.3):
    profile = []
    steps = segs_minor + 1
    for i in range(steps):
        phi = 2.0 * math.pi * i / segs_minor
        profile.append((major_r + minor_r * math.cos(phi), minor_r * math.sin(phi)))
    add_lathe(mb, profile, axis=axis, origin=center, segs=segs_major, tint=tint, mat=mat,
              tile=tile, smooth=True)


def add_arch_block(mb, cx, cz, ri, ro, a0, a1, y_front, y_back, tint, mat=0, tile=WALL_TILE,
                   segs=2, uv_off=(0.0, 0.0), smooth=True):
    """Voussoir in the local XZ plane; local -Y is outward."""
    cols = segs + 1
    f_in, f_out, b_in, b_out = [], [], [], []
    for i in range(cols):
        a = a0 + (a1 - a0) * i / segs
        ca, sa = math.cos(a), math.sin(a)
        f_in.append(Vector((cx + ri * ca, y_front, cz + ri * sa)))
        f_out.append(Vector((cx + ro * ca, y_front, cz + ro * sa)))
        b_in.append(Vector((cx + ri * ca, y_back, cz + ri * sa)))
        b_out.append(Vector((cx + ro * ca, y_back, cz + ro * sa)))

    def uv_front(i, rr):
        a = a0 + (a1 - a0) * i / segs
        return (rr / tile + uv_off[0], (a - a0) * ro / tile + uv_off[1])

    for i in range(segs):
        mb.quad([f_in[i], f_out[i], f_out[i + 1], f_in[i + 1]],
                [uv_front(i, ri), uv_front(i, ro), uv_front(i + 1, ro), uv_front(i + 1, ri)],
                tint, mat, smooth)
        mb.quad([b_in[i], b_in[i + 1], b_out[i + 1], b_out[i]],
                [uv_front(i, ri), uv_front(i + 1, ri), uv_front(i + 1, ro), uv_front(i, ro)],
                tint, mat, smooth)
        mb.quad([f_out[i], b_out[i], b_out[i + 1], f_out[i + 1]],
                [(i * (a1 - a0) / segs * ro / tile + uv_off[0], y_front / tile + uv_off[1]),
                 (i * (a1 - a0) / segs * ro / tile + uv_off[0], y_back / tile + uv_off[1]),
                 ((i + 1) * (a1 - a0) / segs * ro / tile + uv_off[0], y_back / tile + uv_off[1]),
                 ((i + 1) * (a1 - a0) / segs * ro / tile + uv_off[0], y_front / tile + uv_off[1])],
                tint, mat, smooth)
        mb.quad([f_in[i], f_in[i + 1], b_in[i + 1], b_in[i]],
                [(i * (a1 - a0) / segs * ri / tile + uv_off[0], y_front / tile + uv_off[1]),
                 ((i + 1) * (a1 - a0) / segs * ri / tile + uv_off[0], y_front / tile + uv_off[1]),
                 ((i + 1) * (a1 - a0) / segs * ri / tile + uv_off[0], y_back / tile + uv_off[1]),
                 (i * (a1 - a0) / segs * ri / tile + uv_off[0], y_back / tile + uv_off[1])],
                tint, mat, smooth)
    mb.quad([f_in[0], b_in[0], b_out[0], f_out[0]],
            [uv_front(0, ri), uv_front(0, ri), uv_front(0, ro), uv_front(0, ro)], tint, mat, smooth)
    mb.quad([f_in[segs], f_out[segs], b_out[segs], b_in[segs]],
            [uv_front(segs, ri), uv_front(segs, ro), uv_front(segs, ro), uv_front(segs, ri)],
            tint, mat, smooth)


def add_xz_prism(mb, poly, y_front, y_back, tint, mat=0, tile=0.8, grain="z", uv_off=(0.0, 0.0),
                 smooth=True):
    """Extrude a polygon in XZ (CCW seen from the front, -Y) along local Y."""
    n = len(poly)
    front_vs = [mb.vert(Vector((x, y_front, z))) for x, z in poly]
    back_vs = [mb.vert(Vector((x, y_back, z))) for x, z in poly]

    def uv(p):
        x, z = p
        if grain == "z":
            return (z / tile + uv_off[0], x / tile + uv_off[1])
        return (x / tile + uv_off[0], z / tile + uv_off[1])

    mb.face(front_vs, [uv(p) for p in poly], tint, mat, smooth)
    mb.face(list(reversed(back_vs)), [uv(p) for p in reversed(poly)], tint, mat, smooth)
    for i in range(n):
        j = (i + 1) % n
        pts = [front_vs[i], back_vs[i], back_vs[j], front_vs[j]]
        uvs = [uv(poly[i]), uv(poly[i]), uv(poly[j]), uv(poly[j])]
        mb.face(pts, uvs, tint, mat, smooth)


def add_rotated_bar_xz(mb, start, end, width, y0, y1, tint, mat=0, tile=0.6, grain="x"):
    """Flat bar between two points in the local XZ plane, thickness along Y."""
    sx, sz = start
    ex, ez = end
    dx, dz = ex - sx, ez - sz
    length = math.hypot(dx, dz)
    ux, uz = dx / length, dz / length
    px, pz = -uz * width * 0.5, ux * width * 0.5
    corners = [
        (sx - px, sz - pz), (ex - px, ez - pz),
        (ex + px, ez + pz), (sx + px, sz + pz),
    ]
    # keep CCW as seen from the front
    area = sum(corners[i][0] * corners[(i + 1) % 4][1] - corners[(i + 1) % 4][0] * corners[i][1]
               for i in range(4))
    if area < 0:
        corners.reverse()
    add_xz_prism(mb, corners, y0, y1, tint, mat, tile=tile, grain=grain, smooth=True)


def add_lofted_box(mb, sections, tint, mat=0, grain="z", tile=0.8, uv_off=(0.0, 0.0), smooth=True):
    """Loft a rectangular cross-section along Z. sections: [(z, x0, x1, y0, y1), ...]."""
    def corner(sec, i, j):
        z, x0, x1, y0, y1 = sec
        return Vector((x1 if i else x0, y1 if j else y0, z))

    def uv(p, axes):
        return uv_box(p, axes, grain, tile, uv_off)

    for k in range(len(sections) - 1):
        a, b = sections[k], sections[k + 1]
        # -X
        mb.quad([corner(a, 0, 0), corner(b, 0, 0), corner(b, 0, 1), corner(a, 0, 1)],
                [uv(p, ("y", "z")) for p in (corner(a, 0, 0), corner(b, 0, 0), corner(b, 0, 1), corner(a, 0, 1))],
                tint, mat, smooth)
        # +X
        mb.quad([corner(a, 1, 0), corner(a, 1, 1), corner(b, 1, 1), corner(b, 1, 0)],
                [uv(p, ("y", "z")) for p in (corner(a, 1, 0), corner(a, 1, 1), corner(b, 1, 1), corner(b, 1, 0))],
                tint, mat, smooth)
        # -Y
        mb.quad([corner(a, 0, 0), corner(a, 1, 0), corner(b, 1, 0), corner(b, 0, 0)],
                [uv(p, ("x", "z")) for p in (corner(a, 0, 0), corner(a, 1, 0), corner(b, 1, 0), corner(b, 0, 0))],
                tint, mat, smooth)
        # +Y
        mb.quad([corner(a, 0, 1), corner(b, 0, 1), corner(b, 1, 1), corner(a, 1, 1)],
                [uv(p, ("x", "z")) for p in (corner(a, 0, 1), corner(b, 0, 1), corner(b, 1, 1), corner(a, 1, 1))],
                tint, mat, smooth)
    first, last = sections[0], sections[-1]
    mb.quad([corner(first, 0, 0), corner(first, 0, 1), corner(first, 1, 1), corner(first, 1, 0)],
            [uv(p, ("x", "y")) for p in (corner(first, 0, 0), corner(first, 0, 1), corner(first, 1, 1), corner(first, 1, 0))],
            tint, mat, smooth)
    mb.quad([corner(last, 0, 0), corner(last, 1, 0), corner(last, 1, 1), corner(last, 0, 1)],
            [uv(p, ("x", "y")) for p in (corner(last, 0, 0), corner(last, 1, 0), corner(last, 1, 1), corner(last, 0, 1))],
            tint, mat, smooth)


# ----------------------------------------------------------------------------- materials
def load_image(filename):
    img = bpy.data.images.load(os.path.join(TEX_DIR, filename), check_existing=True)
    img.colorspace_settings.name = "sRGB" if "basecolor" in filename else "Non-Color"
    img.pack()
    return img


def make_textured_material(name, set_name, *, normal_strength=1.0, vertex_tint=True):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.location = (260, 0)

    base_tex = nodes.new("ShaderNodeTexImage")
    base_tex.image = load_image(f"{set_name}_basecolor.png")
    base_tex.location = (-680, 320)
    color_out = base_tex.outputs["Color"]
    if vertex_tint:
        attr = nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Tint"
        attr.location = (-680, 600)
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.location = (-340, 380)
        next(s for s in mix.inputs if s.identifier == "Factor_Float").default_value = 1.0
        links.new(base_tex.outputs["Color"], next(s for s in mix.inputs if s.identifier == "A_Color"))
        links.new(attr.outputs["Color"], next(s for s in mix.inputs if s.identifier == "B_Color"))
        color_out = next(s for s in mix.outputs if s.identifier == "Result_Color")
    links.new(color_out, bsdf.inputs["Base Color"])

    orm_tex = nodes.new("ShaderNodeTexImage")
    orm_tex.image = load_image(f"{set_name}_orm.png")
    orm_tex.location = (-680, 20)
    sep = nodes.new("ShaderNodeSeparateColor")
    sep.location = (-340, 40)
    links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
    links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    nrm_tex = nodes.new("ShaderNodeTexImage")
    nrm_tex.image = load_image(f"{set_name}_normal.png")
    nrm_tex.location = (-680, -280)
    nrm = nodes.new("ShaderNodeNormalMap")
    nrm.location = (-340, -280)
    nrm.inputs["Strength"].default_value = normal_strength
    links.new(nrm_tex.outputs["Color"], nrm.inputs["Color"])
    links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_plain_material(name, base_color, roughness, metallic=0.0, *, emission=None,
                        emission_strength=0.0, vertex_tint=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    if vertex_tint:
        attr = nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Tint"
        attr.location = (-420, 260)
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.location = (-140, 240)
        next(s for s in mix.inputs if s.identifier == "Factor_Float").default_value = 1.0
        next(s for s in mix.inputs if s.identifier == "A_Color").default_value = (*base_color, 1.0)
        links.new(attr.outputs["Color"], next(s for s in mix.inputs if s.identifier == "B_Color"))
        links.new(next(s for s in mix.outputs if s.identifier == "Result_Color"), bsdf.inputs["Base Color"])
    return mat


def build_materials():
    mats = {}
    mats["Stone"] = make_textured_material("Tower_Stone", "stone", normal_strength=1.0)
    mats["Mortar"] = make_textured_material("Tower_Mortar", "stone", normal_strength=0.6)
    mats["Oak"] = make_textured_material("Weathered_Oak", "oak", normal_strength=0.9)
    mats["SailPaint"] = make_textured_material("Sail_Cream_Paint", "sail", normal_strength=0.8)
    mats["Earth"] = make_textured_material("Base_Earth", "stone", normal_strength=0.8)
    mats["Iron"] = make_plain_material("Wrought_Iron", (0.038, 0.041, 0.046), 0.42, 1.0)
    mats["Grass"] = make_plain_material("Meadow_Grass", (0.105, 0.155, 0.045), 0.86, 0.0, vertex_tint=True)
    mats["WindowGlass"] = make_plain_material(
        "Amber_Window_Glass", (0.46, 0.24, 0.08), 0.20, 0.0,
        emission=(1.0, 0.56, 0.22), emission_strength=1.7,
    )
    mats["Plaster"] = make_plain_material("Studio_Plaster", (0.47, 0.395, 0.325), 0.92, 0.0)
    return mats


# ----------------------------------------------------------------------------- tower
STONE_TINTS = [
    ((1.04, 0.99, 0.91), 0.22),
    ((0.96, 0.94, 0.90), 0.20),
    ((0.88, 0.89, 0.92), 0.16),
    ((1.10, 1.03, 0.93), 0.12),
    ((0.80, 0.79, 0.77), 0.14),
    ((0.90, 0.94, 0.83), 0.10),
    ((1.02, 0.92, 0.80), 0.06),
]


def pick_tint(palette):
    roll = rng.random()
    acc = 0.0
    for tint, weight in palette:
        acc += weight
        if roll <= acc:
            j = rng.uniform(0.94, 1.06)
            return (tint[0] * j, tint[1] * j, tint[2] * j)
    tint = palette[-1][0]
    return tint


def build_tower(coll, mats):
    mb = MeshBuilder()
    course_h = TOWER_H / COURSE_COUNT
    for c in range(COURSE_COUNT):
        z0 = c * course_h + 0.012
        z1 = (c + 1) * course_h - 0.012
        z_mid = 0.5 * (z0 + z1)
        r_mid = tower_radius(z_mid)
        n = max(15, int(round(2.0 * math.pi * r_mid / 0.46)))
        step = 2.0 * math.pi / n
        offset = (step * 0.5) if (c % 2) else 0.0
        gap_ang = 0.022 / r_mid
        for k in range(n):
            a0 = offset + k * step + gap_ang * 0.5 + rng.uniform(-0.008, 0.008)
            a1 = offset + (k + 1) * step - gap_ang * 0.5 + rng.uniform(-0.008, 0.008)
            # Slight per-stone size and face jitter keeps the masonry hand-laid.
            zz0 = z0 + rng.uniform(-0.004, 0.004)
            zz1 = z1 + rng.uniform(-0.004, 0.004)
            jit = rng.uniform(-0.012, 0.014)
            add_arc_block(
                mb, a0, a1, zz0, zz1,
                tower_radius(zz0) + jit, tower_radius(zz1) + jit, TOWER_THICK,
                pick_tint(STONE_TINTS), mat=0, tile=WALL_TILE,
                uv_off=(rng.random(), rng.random()),
            )

    # Overhanging corbel slabs that carry the roof eaves.
    corbel_count = 16
    step = 2.0 * math.pi / corbel_count
    gap = 0.020 / 1.24
    for k in range(corbel_count):
        a0 = k * step + gap * 0.5
        a1 = (k + 1) * step - gap * 0.5
        add_arc_block(mb, a0, a1, 4.90, 5.10, 1.31 + rng.uniform(-0.008, 0.008), 1.31,
                      0.26, pick_tint(STONE_TINTS), mat=0, tile=WALL_TILE,
                      uv_off=(rng.random(), rng.random()))
    stones = mb.to_object("Tower_Stones", [mats["Stone"]], coll, bevel=(0.022, 2), weighted=True)

    # Dark mortar core behind the joints and a cap under the roof.
    core = MeshBuilder()
    add_lathe(core, [(0.001, 0.0), (TOWER_R0 - 0.045, 0.0), (TOWER_R1 - 0.045, 4.97), (0.001, 4.97)],
              segs=72, tint=(0.42, 0.39, 0.36), mat=0, tile=WALL_TILE, uv_off=(0.3, 0.1))
    core_obj = core.to_object("Tower_Core", [mats["Mortar"]], coll)
    return stones, core_obj


# ----------------------------------------------------------------------------- roof
def roof_point(s, theta, offset=0.0):
    r = ROOF_EAVE_R + (ROOF_APEX_R - ROOF_EAVE_R) * s
    z = ROOF_EAVE_Z + (ROOF_APEX_Z - ROOF_EAVE_Z) * s
    dr = ROOF_APEX_R - ROOF_EAVE_R
    dz = ROOF_APEX_Z - ROOF_EAVE_Z
    length = math.hypot(dr, dz)
    nr, nz = dz / length, -dr / length
    r2 = r + nr * offset
    z2 = z + nz * offset
    return Vector((r2 * math.cos(theta), r2 * math.sin(theta), z2))


SHINGLE_TINTS = [
    ((1.10, 1.02, 0.92), 0.22),
    ((0.98, 0.96, 0.94), 0.20),
    ((1.14, 0.96, 0.84), 0.14),
    ((0.88, 0.88, 0.92), 0.16),
    ((0.84, 0.92, 0.80), 0.10),
    ((0.74, 0.70, 0.66), 0.12),
    ((1.20, 1.12, 0.98), 0.06),
]


def build_roof(coll, mats):
    slope_len = math.hypot(ROOF_APEX_R - ROOF_EAVE_R, ROOF_APEX_Z - ROOF_EAVE_Z)
    mb = MeshBuilder()
    thickness = 0.042
    tile = 0.85
    for tier in range(SHINGLE_TIERS):
        s_bot = tier / SHINGLE_TIERS
        s_top = 1.0 if tier == SHINGLE_TIERS - 1 else (tier + 1) / SHINGLE_TIERS + 0.055
        r_mid = ROOF_EAVE_R + (ROOF_APEX_R - ROOF_EAVE_R) * 0.5 * (s_bot + s_top)
        count = max(11, int(round(2.0 * math.pi * r_mid / 0.40)))
        step = 2.0 * math.pi / count
        offset = (step * 0.5) if (tier % 2) else 0.0
        gap = 0.014 / max(r_mid, 0.15)
        lift_inner = 0.0 if tier == 0 else rng.uniform(0.050, 0.060)
        for k in range(count):
            a0 = offset + k * step + gap * 0.5 + rng.uniform(-0.010, 0.010)
            a1 = offset + (k + 1) * step - gap * 0.5 + rng.uniform(-0.010, 0.010)
            sb = min(max(s_bot + rng.uniform(-0.008, 0.012), 0.0), 0.98)
            st = min(s_top + rng.uniform(-0.004, 0.004), 1.0)
            if tier == SHINGLE_TIERS - 1:
                st = 1.0
            lo = lift_inner + (0.0 if tier == 0 else rng.uniform(-0.004, 0.006))
            tint = pick_tint(SHINGLE_TINTS)
            u_off = rng.random()
            v_off = rng.random()

            def uv(s, a, r):
                return (s * slope_len / tile + u_off, a * max(r, 0.2) / tile + v_off)

            r_sb = ROOF_EAVE_R + (ROOF_APEX_R - ROOF_EAVE_R) * sb
            r_st = ROOF_EAVE_R + (ROOF_APEX_R - ROOF_EAVE_R) * st
            b0 = roof_point(sb, a0, lo + thickness)
            b1 = roof_point(sb, a1, lo + thickness)
            t0 = roof_point(st, a0, thickness)
            t1 = roof_point(st, a1, thickness)
            ib0 = roof_point(sb, a0, lo)
            ib1 = roof_point(sb, a1, lo)
            it0 = roof_point(st, a0, 0.0)
            it1 = roof_point(st, a1, 0.0)
            mb.quad([b0, t0, t1, b1],
                    [uv(sb, a0, r_sb), uv(st, a0, r_st), uv(st, a1, r_st), uv(sb, a1, r_sb)],
                    tint, 0, True)
            mb.quad([ib0, ib1, it1, it0],
                    [uv(sb, a0, r_sb), uv(sb, a1, r_sb), uv(st, a1, r_st), uv(st, a0, r_st)],
                    tint, 0, True)
            mb.quad([b0, ib0, ib1, b1],
                    [uv(sb, a0, r_sb), uv(sb, a0, r_sb), uv(sb, a1, r_sb), uv(sb, a1, r_sb)],
                    tint, 0, True)
            mb.quad([t0, t1, it1, it0],
                    [uv(st, a0, r_st), uv(st, a1, r_st), uv(st, a1, r_st), uv(st, a0, r_st)],
                    tint, 0, True)
            mb.quad([b0, t0, it0, ib0],
                    [uv(sb, a0, r_sb), uv(st, a0, r_st), uv(st, a0, r_st), uv(sb, a0, r_sb)],
                    tint, 0, True)
            mb.quad([b1, ib1, it1, t1],
                    [uv(sb, a1, r_sb), uv(sb, a1, r_sb), uv(st, a1, r_st), uv(st, a1, r_st)],
                    tint, 0, True)
    shingles = mb.to_object("Roof_Shingles", [mats["Oak"]], coll, bevel=(0.008, 2), weighted=True)

    # Solid wooden cone under the shingles; its underside is the eave soffit.
    deck = MeshBuilder()
    add_lathe(deck, [
        (0.001, 5.035), (1.56, 5.035), (1.648, 5.068), (1.632, 5.105),
        (0.082, 6.975), (0.001, 6.992),
    ], segs=72, tint=(0.52, 0.48, 0.45), mat=0, tile=1.1, uv_off=(0.15, 0.0))
    deck_obj = deck.to_object("Roof_Deck", [mats["Oak"]], coll)

    finial = MeshBuilder()
    add_lathe(finial, [
        (0.001, 6.90), (0.150, 6.93), (0.175, 6.99), (0.145, 7.06), (0.070, 7.10),
        (0.052, 7.16), (0.105, 7.21), (0.122, 7.27), (0.098, 7.34), (0.048, 7.39),
        (0.030, 7.42), (0.001, 7.44),
    ], segs=28, tint=(0.92, 0.88, 0.84), mat=0, tile=0.55, smooth=True)
    finial_obj = finial.to_object("Roof_Finial", [mats["Oak"]], coll)

    spire = MeshBuilder()
    add_lathe(spire, [
        (0.040, 7.40), (0.034, 7.48), (0.022, 7.60), (0.012, 7.68), (0.001, 7.74),
    ], segs=18, tint=(1.0, 1.0, 1.0), mat=0, tile=0.4, smooth=True)
    add_torus(spire, (0.0, 0.0, 7.555), 0.052, 0.013, axis="z", segs_major=20, segs_minor=8,
              tint=(1.0, 1.0, 1.0), mat=0)
    spire_obj = spire.to_object("Roof_Spire", [mats["Iron"]], coll)
    return shingles, deck_obj, finial_obj, spire_obj


# ----------------------------------------------------------------------------- door
DOOR_Y = -1.56
DOOR_HALF = 0.43
DOOR_SPRING = 1.32
DOOR_BASE = 0.135


def build_door(coll, mats):
    # Stone surround: jambs, seven voussoirs and a keystone, plus two steps.
    sur = MeshBuilder()
    for sign in (-1, 1):
        x0, x1 = sorted((sign * 0.43, sign * 0.70))
        add_box(sur, (x0, -0.16, 0.10), (x1, 0.12, DOOR_SPRING), pick_tint(STONE_TINTS), mat=0,
                tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    count = 7
    gap = R(1.4)
    for k in range(count):
        a0 = k * math.pi / count + gap * 0.5
        a1 = (k + 1) * math.pi / count - gap * 0.5
        keystone = (k == count // 2)
        ro = 0.80 if keystone else 0.70
        yf = -0.19 if keystone else -0.16
        add_arch_block(sur, 0.0, DOOR_SPRING, DOOR_HALF, ro, a0, a1, yf, 0.12,
                       pick_tint(STONE_TINTS), mat=0, tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    add_box(sur, (-0.64, -0.74, 0.0), (0.64, 0.10, 0.135), pick_tint(STONE_TINTS), mat=0,
            tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    add_box(sur, (-0.84, -1.00, -0.04), (0.84, -0.60, 0.065), pick_tint(STONE_TINTS), mat=0,
            tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    surround = sur.to_object("Door_Surround", [mats["Stone"]], coll, bevel=(0.024, 2), weighted=True)
    surround.location = (0.0, DOOR_Y, 0.0)

    # Five arched oak planks.
    planks = MeshBuilder()
    plank_gap = 0.008
    plank_w = (2.0 * DOOR_HALF - 4.0 * plank_gap) / 5.0
    tints = [(1.02, 0.96, 0.90), (0.93, 0.95, 1.0), (1.08, 1.0, 0.92), (0.96, 0.94, 0.9), (1.04, 1.0, 0.94)]
    for k in range(5):
        x0 = -DOOR_HALF + k * (plank_w + plank_gap)
        x1 = x0 + plank_w
        xm = 0.5 * (x0 + x1)

        def top(x):
            return DOOR_SPRING + math.sqrt(max(DOOR_HALF * DOOR_HALF - x * x, 0.0))

        poly = [(x0, DOOR_BASE), (x1, DOOR_BASE), (x1, top(x1) - 0.002), (xm, top(xm)), (x0, top(x0) - 0.002)]
        add_xz_prism(planks, poly, -0.075, 0.015, tints[k], mat=0, tile=0.72, grain="z",
                     uv_off=(rng.random(), rng.random() * 0.5))
    plank_obj = planks.to_object("Door_Planks", [mats["Oak"]], coll, bevel=(0.010, 2), weighted=True)
    plank_obj.location = (0.0, DOOR_Y, 0.0)

    # Wrought-iron strap hinges, rivets and a ring pull.
    hw = MeshBuilder()
    for zc in (0.52, 1.10):
        poly = [(-0.44, zc - 0.036), (0.20, zc - 0.036), (0.315, zc), (0.20, zc + 0.036), (-0.44, zc + 0.036)]
        add_xz_prism(hw, poly, -0.106, -0.076, (1.0, 1.0, 1.0), mat=0, tile=0.5, grain="x")
        add_box(hw, (-0.475, -0.116, zc - 0.062), (-0.405, -0.06, zc + 0.062), mat=0, tile=0.5)
        for rx in (-0.34, -0.12, 0.10):
            add_lathe(hw, [(0.026, -0.076), (0.026, -0.098), (0.016, -0.114), (0.001, -0.120)],
                      axis="y", origin=(rx, 0.0, zc), segs=12, mat=0, tile=0.3)
    # Ring pull on the latch side.
    hx, hz = 0.235, 0.94
    add_lathe(hw, [(0.062, -0.076), (0.062, -0.096), (0.040, -0.106), (0.001, -0.110)],
              axis="y", origin=(hx, 0.0, hz), segs=18, mat=0, tile=0.3)
    add_lathe(hw, [(0.026, -0.105), (0.030, -0.125), (0.001, -0.142)],
              axis="y", origin=(hx, 0.0, hz - 0.030), segs=14, mat=0, tile=0.3)
    add_torus(hw, (hx, -0.145, hz - 0.115), 0.078, 0.015, axis="y", segs_major=26, segs_minor=9, mat=0)
    # Decorative studs on the right planks.
    for sx in (0.30, 0.37):
        for sz in (0.36, 0.70, 1.24):
            add_lathe(hw, [(0.016, -0.076), (0.016, -0.088), (0.009, -0.098), (0.001, -0.101)],
                      axis="y", origin=(sx, 0.0, sz), segs=10, mat=0, tile=0.3)
    hw_obj = hw.to_object("Door_Hardware", [mats["Iron"]], coll, bevel=(0.004, 1), weighted=True)
    hw_obj.location = (0.0, DOOR_Y, 0.0)
    return surround, plank_obj, hw_obj


# ----------------------------------------------------------------------------- windows
WIN_Z = 3.05
WIN_HALF = 0.21
WIN_BOTTOM = -0.32
WIN_SPRING = 0.02


def build_window(coll, mats, side, azimuth_deg):
    phi = R(azimuth_deg)
    r = tower_radius(WIN_Z)
    origin = (r * math.sin(phi), -r * math.cos(phi), WIN_Z)
    suffix = "L" if azimuth_deg < 0 else "R"

    sur = MeshBuilder()
    for sign in (-1, 1):
        x0, x1 = sorted((sign * WIN_HALF, sign * 0.39))
        add_box(sur, (x0, -0.15, -0.34), (x1, 0.07, WIN_SPRING), pick_tint(STONE_TINTS), mat=0,
                tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    count = 5
    gap = R(1.6)
    for k in range(count):
        a0 = k * math.pi / count + gap * 0.5
        a1 = (k + 1) * math.pi / count - gap * 0.5
        keystone = (k == count // 2)
        ro = 0.445 if keystone else 0.39
        yf = -0.172 if keystone else -0.15
        add_arch_block(sur, 0.0, WIN_SPRING, WIN_HALF, ro, a0, a1, yf, 0.07,
                       pick_tint(STONE_TINTS), mat=0, tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    add_box(sur, (-0.47, -0.21, -0.475), (0.47, 0.07, -0.33), pick_tint(STONE_TINTS), mat=0,
            tile=WALL_TILE, uv_off=(rng.random(), rng.random()))
    sur_obj = sur.to_object(f"Window_{suffix}_Surround", [mats["Stone"]], coll,
                            bevel=(0.018, 2), weighted=True)
    sur_obj.location = origin
    sur_obj.rotation_euler[2] = phi

    # Oak casing with cream-painted mullions and fan bars.
    frame = MeshBuilder()
    oak_tint = (0.95, 0.90, 0.86)
    cream = (1.0, 0.98, 0.94)
    for sign in (-1, 1):
        x0, x1 = sorted((sign * 0.205, sign * 0.248))
        add_box(frame, (x0, -0.078, -0.345), (x1, -0.015, WIN_SPRING), oak_tint, mat=0, tile=0.6,
                uv_off=(rng.random(), rng.random()))
    add_box(frame, (-0.248, -0.08, -0.345), (0.248, -0.015, -0.305), oak_tint, mat=0, tile=0.6)
    add_arch_block(frame, 0.0, WIN_SPRING, 0.205, 0.248, 0.0, math.pi, -0.078, -0.015, oak_tint,
                   mat=0, tile=0.6, segs=8)
    # Mullions: two transoms, a centre stile and two 45-degree fan bars.
    add_box(frame, (-0.018, -0.070, -0.322), (0.018, -0.030, 0.228), cream, mat=1, tile=0.5)
    for zc in (-0.140, WIN_SPRING):
        add_box(frame, (-0.208, -0.068, zc - 0.015), (0.208, -0.030, zc + 0.015), cream, mat=1, tile=0.5)
    for ang in (R(45.0), R(135.0)):
        end = (0.21 * math.cos(ang), WIN_SPRING + 0.21 * math.sin(ang))
        add_rotated_bar_xz(frame, (0.0, WIN_SPRING), end, 0.030, -0.066, -0.030, cream, mat=1, tile=0.5)
    frame_obj = frame.to_object(f"Window_{suffix}_Frame", [mats["Oak"], mats["SailPaint"]], coll,
                                bevel=(0.006, 1), weighted=True)
    frame_obj.location = origin
    frame_obj.rotation_euler[2] = phi

    # Warm arched glass pane.
    glass = MeshBuilder()
    poly = [(-WIN_HALF, WIN_BOTTOM), (WIN_HALF, WIN_BOTTOM), (WIN_HALF, WIN_SPRING)]
    arc_steps = 16
    for i in range(1, arc_steps):
        a = math.pi * i / arc_steps
        poly.append((WIN_HALF * math.cos(a), WIN_SPRING + WIN_HALF * math.sin(a)))
    poly.append((-WIN_HALF, WIN_SPRING))
    add_xz_prism(glass, poly, -0.046, -0.026, (1.0, 1.0, 1.0), mat=0, tile=0.5, grain="x", smooth=False)
    glass_obj = glass.to_object(f"Window_{suffix}_Glass", [mats["WindowGlass"]], coll)
    glass_obj.location = origin
    glass_obj.rotation_euler[2] = phi
    return sur_obj, frame_obj, glass_obj


# ----------------------------------------------------------------------------- hub and blades
def build_hub_and_blades(coll, mats):
    # Fixed bearing boss and axle on the tower wall.
    boss = MeshBuilder()
    add_lathe(boss, [
        (0.001, -1.36), (0.20, -1.35), (0.34, -1.325), (0.405, -1.26), (0.405, -1.10), (0.001, -1.10),
    ], axis="y", origin=(0.0, 0.0, HUB_Z), segs=36, tint=(0.94, 0.91, 0.86), mat=0, tile=WALL_TILE,
        uv_off=(0.2, 0.1))
    boss_obj = boss.to_object("Bearing_Boss", [mats["Stone"]], coll, bevel=(0.014, 2), weighted=True)

    axle = MeshBuilder()
    add_lathe(axle, [(0.001, -1.60), (0.082, -1.60), (0.082, -1.24), (0.001, -1.24)],
              axis="y", origin=(0.0, 0.0, HUB_Z), segs=20, tint=(0.62, 0.56, 0.52), mat=0, tile=0.5)
    add_lathe(axle, [(0.001, -1.45), (0.104, -1.45), (0.104, -1.385), (0.001, -1.385)],
              axis="y", origin=(0.0, 0.0, HUB_Z), segs=20, tint=(1.0, 1.0, 1.0), mat=1, tile=0.4)
    axle_obj = axle.to_object("Axle", [mats["Oak"], mats["Iron"]], coll)

    # Hub drum, built around its own origin so it can spin about local Y.
    hub = MeshBuilder()
    oak = (1.0, 0.94, 0.88)
    add_lathe(hub, [
        (0.001, -0.245), (0.235, -0.245), (0.292, -0.222), (0.315, -0.165), (0.315, 0.165),
        (0.292, 0.222), (0.235, 0.245), (0.001, 0.245),
    ], axis="y", segs=40, tint=oak, mat=0, tile=0.65, uv_off=(0.1, 0.0))
    for yc in (-0.122, 0.122):
        add_lathe(hub, [
            (0.001, yc - 0.036), (0.322, yc - 0.036), (0.332, yc - 0.026), (0.332, yc + 0.026),
            (0.322, yc + 0.036), (0.001, yc + 0.036),
        ], axis="y", segs=40, mat=1, tile=0.4)
    add_lathe(hub, [
        (0.001, -0.280), (0.120, -0.280), (0.138, -0.264), (0.138, -0.245), (0.001, -0.245),
    ], axis="y", segs=28, mat=1, tile=0.4)
    add_lathe(hub, [
        (0.001, -0.322), (0.030, -0.316), (0.046, -0.296), (0.046, -0.280), (0.001, -0.280),
    ], axis="y", segs=20, mat=1, tile=0.4)
    hub_obj = hub.to_object("Hub", [mats["Oak"], mats["Iron"]], coll, bevel=(0.008, 2), weighted=True)
    hub_obj.location = (0.0, HUB_Y, HUB_Z)
    hub_obj.rotation_mode = "XYZ"

    # One blade mesh shared by four objects: identical sails make the 900-degree
    # loop end map every blade exactly onto its neighbour's opening position.
    mb = MeshBuilder()
    sections = [
        (0.18, -0.090, 0.090, -0.074, 0.074),
        (0.55, -0.082, 0.082, -0.068, 0.068),
        (1.20, -0.073, 0.073, -0.060, 0.060),
        (2.00, -0.064, 0.064, -0.052, 0.052),
        (2.62, -0.056, 0.056, -0.046, 0.046),
        (2.95, -0.046, 0.046, -0.038, 0.038),
    ]
    add_lofted_box(mb, sections, (1.0, 0.94, 0.88), mat=0, grain="z", tile=0.8, uv_off=(rng.random(), 0.0))
    # Iron ferrules near the foot and the tip.
    for zc, hx, hy in ((0.60, 0.092, 0.078), (2.82, 0.066, 0.055)):
        add_box(mb, (-hx, -hy, zc - 0.032), (hx, hy, zc + 0.032), (1.0, 1.0, 1.0), mat=2, tile=0.4)

    # Open lattice frame trailing the stock (clockwise rotation seen from the front).
    lattice_z0, lattice_z1 = 0.84, 2.86
    cream = (1.0, 0.985, 0.95)
    # Two longitudinal rails.
    for x0, x1, hy in ((-0.808, -0.744, 0.021), (-0.428, -0.372, 0.019)):
        tint = (cream[0] * rng.uniform(0.94, 1.02), cream[1] * rng.uniform(0.94, 1.0),
                cream[2] * rng.uniform(0.9, 1.0))
        add_box(mb, (x0, -hy, lattice_z0), (x1, hy, lattice_z1), tint, mat=1, grain="z", tile=0.6,
                uv_off=(rng.random(), rng.random()))
    # Cross bars every 0.2525 m: nine bars close the grid into sixteen open cells.
    bars = 9
    for b in range(bars):
        zc = lattice_z0 + (lattice_z1 - lattice_z0) * b / (bars - 1)
        tint = (cream[0] * rng.uniform(0.93, 1.02), cream[1] * rng.uniform(0.93, 1.0),
                cream[2] * rng.uniform(0.9, 1.0))
        add_box(mb, (-0.812, -0.017, zc - 0.025), (-0.018, 0.017, zc + 0.025), tint, mat=1,
                grain="x", tile=0.6, uv_off=(rng.random(), rng.random()))
    blade_mesh = mb.to_object("Blade_1", [mats["Oak"], mats["SailPaint"], mats["Iron"]], coll,
                              bevel=(0.007, 2), weighted=True)

    blades = []
    for index in range(4):
        if index == 0:
            blade = blade_mesh
        else:
            blade = bpy.data.objects.new(f"Blade_{index + 1}", blade_mesh.data)
            coll.objects.link(blade)
            for mod in blade_mesh.modifiers:
                copy = blade.modifiers.new(mod.name, mod.type)
                if mod.type == "BEVEL":
                    copy.width = mod.width
                    copy.segments = mod.segments
                    copy.limit_method = mod.limit_method
                    copy.angle_limit = mod.angle_limit
                    copy.use_clamp_overlap = mod.use_clamp_overlap
                elif mod.type == "WEIGHTED_NORMAL":
                    copy.keep_sharp = mod.keep_sharp
                    copy.weight = mod.weight
        blade.parent = hub_obj
        blade.matrix_parent_inverse = Matrix.Identity(4)
        blade.location = (0.0, 0.0, 0.0)
        blade.rotation_mode = "XYZ"
        blade.rotation_euler = (0.0, index * math.pi * 0.5, 0.0)
        blades.append(blade)
    return hub_obj, blades, boss_obj, axle_obj


def animate_hub(hub_obj):
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.frame_current = FRAME_START

    total = R(SPIN_DEGREES)
    keys = [
        (FRAME_START, 0.0),
        (FRAME_START + 96, total / 2.5),          # 360 degrees at 4.0 s
        (FRAME_START + 192, total * 2.0 / 2.5),   # 720 degrees at 8.0 s
        (FRAME_START + 240, total),               # 900 degrees closes the 10 s loop
    ]
    hub_obj.rotation_euler = (0.0, 0.0, 0.0)
    for frame, angle in keys:
        hub_obj.rotation_euler[1] = angle
        hub_obj.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)
    action = hub_obj.animation_data.action
    action.name = "Hub_Spin_Loop"
    slot = hub_obj.animation_data.action_slot
    channelbag = action.layers[0].strips[0].channelbag(slot)
    for fcurve in channelbag.fcurves:
        for key in fcurve.keyframe_points:
            key.interpolation = "LINEAR"
        fcurve.extrapolation = "LINEAR"
    hub_obj.rotation_euler[1] = 0.0
    return action


# ----------------------------------------------------------------------------- base
def earth_profile():
    return [
        (0.001, -0.48), (2.86, -0.48), (2.98, -0.43), (3.03, -0.32), (2.99, -0.20),
        (2.90, -0.10), (2.72, -0.055), (0.001, -0.055),
    ]


def earth_height(r):
    segments = [(2.72, -0.055), (2.90, -0.10), (2.99, -0.20), (3.03, -0.32)]
    for i in range(len(segments) - 1):
        r0, z0 = segments[i]
        r1, z1 = segments[i + 1]
        if r0 <= r <= r1:
            t = (r - r0) / (r1 - r0)
            return z0 + (z1 - z0) * t
    return segments[-1][1] if r > segments[-1][0] else segments[0][1]


def add_blade(mb, base, direction, side, height, width, lean, tint, mat=0):
    bx, by, bz = base
    dx, dy = direction
    sx, sy = side
    p0 = Vector((bx - sx * width * 0.5, by - sy * width * 0.5, bz))
    p1 = Vector((bx + sx * width * 0.5, by + sy * width * 0.5, bz))
    mid_z = bz + height * 0.62
    mx, my = bx + dx * lean * height * 0.42, by + dy * lean * height * 0.42
    mw = width * 0.42
    m0 = Vector((mx - sx * mw, my - sy * mw, mid_z))
    m1 = Vector((mx + sx * mw, my + sy * mw, mid_z))
    tx, ty = bx + dx * lean * height, by + dy * lean * height
    tip = Vector((tx, ty, bz + height))
    mb.quad([p0, p1, m1, m0], [(0, 0), (1, 0), (0.8, 0.6), (0.2, 0.6)], tint, mat, False)
    mb.tri([m0, m1, tip], [(0.2, 0.6), (0.8, 0.6), (0.5, 1.0)], tint, mat, False)


def build_base(coll, mats):
    earth = MeshBuilder()
    add_lathe(earth, earth_profile(), segs=72, tint=(0.34, 0.28, 0.21), mat=0, tile=WALL_TILE,
              uv_off=(0.0, 0.0))
    earth_obj = earth.to_object("Base_Earth", [mats["Earth"]], coll)

    cobbles = MeshBuilder()
    cobble_tints = [
        ((1.00, 0.97, 0.92), 0.24),
        ((0.87, 0.89, 0.93), 0.18),
        ((1.07, 1.00, 0.90), 0.16),
        ((0.74, 0.73, 0.72), 0.16),
        ((0.86, 0.91, 0.80), 0.12),
        ((1.12, 1.07, 0.99), 0.08),
        ((0.95, 0.86, 0.74), 0.06),
    ]
    radial_gap = 0.022
    for ring_index, (r_in, r_out, count) in enumerate(COBBLE_RINGS):
        step = 2.0 * math.pi / count
        offset = (step * 0.5) if (ring_index % 2) else 0.0
        r_mid = 0.5 * (r_in + r_out)
        gap_ang = 0.022 / r_mid
        for k in range(count):
            a0 = offset + k * step + gap_ang * 0.5 + rng.uniform(-0.010, 0.010)
            a1 = offset + (k + 1) * step - gap_ang * 0.5 + rng.uniform(-0.010, 0.010)
            ri = r_in + radial_gap * 0.5 + rng.uniform(-0.008, 0.008)
            ro = r_out - radial_gap * 0.5 + rng.uniform(-0.008, 0.008)
            top = 0.032 + rng.uniform(-0.020, 0.020)
            add_arc_block(cobbles, a0, a1, -0.10, top, ro, ro + rng.uniform(-0.006, 0.006),
                          ro - ri, pick_tint(cobble_tints), mat=0, tile=WALL_TILE,
                          uv_off=(rng.random(), rng.random()))
    cobble_obj = cobbles.to_object("Base_Cobbles", [mats["Stone"]], coll, bevel=(0.030, 2), weighted=True)

    # A few mossy boulders on the grass rim.
    rocks = MeshBuilder()
    rock_specs = [
        (54.0, 2.84, 0.17, 0.12, 0.11, 0.5, (0.92, 0.94, 0.86)),
        (116.0, 2.88, 0.21, 0.15, 0.13, -0.4, (0.82, 0.86, 0.80)),
        (203.0, 2.82, 0.15, 0.13, 0.10, 0.9, (0.98, 0.95, 0.88)),
        (289.0, 2.86, 0.19, 0.14, 0.12, -0.7, (0.86, 0.88, 0.84)),
        (158.0, 2.78, 0.10, 0.085, 0.075, 0.3, (0.95, 0.93, 0.86)),
    ]
    for az_deg, rad, hx, hy, hz, yaw, tint in rock_specs:
        phi = R(az_deg)
        cx, cy = rad * math.sin(phi), -rad * math.cos(phi)
        cz = earth_height(rad) + hz * 0.55
        mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(yaw, 4, "Z")
        add_box(rocks, (-hx, -hy, -hz), (hx, hy, hz), tint, mat=0, tile=WALL_TILE,
                uv_off=(rng.random(), rng.random()), matrix=mat)
    rock_obj = rocks.to_object("Base_Rocks", [mats["Stone"]], coll, bevel=(0.045, 3), weighted=True)

    # Moss cushions and grass tufts soften the rim.
    moss = MeshBuilder()
    for az_deg, rad, rr, hh, tint in [
        (30.0, 2.92, 0.20, 0.070, (0.80, 0.86, 0.72)),
        (88.0, 2.96, 0.17, 0.060, (0.70, 0.78, 0.64)),
        (140.0, 2.92, 0.22, 0.075, (0.84, 0.88, 0.72)),
        (186.0, 2.95, 0.16, 0.055, (0.72, 0.80, 0.66)),
        (246.0, 2.93, 0.19, 0.065, (0.80, 0.86, 0.70)),
        (322.0, 2.93, 0.20, 0.070, (0.76, 0.83, 0.68)),
    ]:
        phi = R(az_deg)
        cx, cy = rad * math.sin(phi), -rad * math.cos(phi)
        base_z = earth_height(rad) - 0.015
        add_lathe(moss, [
            (rr, 0.0), (rr * 0.88, hh * 0.55), (rr * 0.5, hh * 0.92), (0.001, hh),
        ], origin=(cx, cy, base_z), segs=18, tint=tint, mat=0, tile=0.5, smooth=True)
    moss_obj = moss.to_object("Base_Moss", [mats["Grass"]], coll)

    grass = MeshBuilder()
    greens = [(0.78, 0.86, 0.66), (0.92, 0.95, 0.72), (0.68, 0.80, 0.58), (1.04, 1.0, 0.76), (0.84, 0.90, 0.60)]
    tuft_count = 58
    for i in range(tuft_count):
        az = 2.0 * math.pi * (i + rng.uniform(-0.32, 0.32)) / tuft_count
        # Keep the doorway approach clear of tall grass.
        wrapped = (az + math.pi) % (2.0 * math.pi) - math.pi
        if abs(wrapped) < 0.50:
            continue
        rad = rng.uniform(2.75, 2.98)
        cx, cy = rad * math.sin(az), -rad * math.cos(az)
        base_z = earth_height(rad) - 0.01
        blades = rng.randint(6, 9)
        for _ in range(blades):
            ang = rng.uniform(0.0, 2.0 * math.pi)
            dx, dy = math.cos(ang), math.sin(ang)
            sx, sy = -dy, dx
            off_r = rng.uniform(0.0, 0.055)
            base = (cx + dx * off_r, cy + dy * off_r, base_z + rng.uniform(-0.005, 0.01))
            height = rng.uniform(0.16, 0.32)
            width = rng.uniform(0.016, 0.024)
            lean = rng.uniform(0.25, 0.75)
            tint = pick_tint([(g, 1.0) for g in greens])
            add_blade(grass, base, (dx, dy), (sx, sy), height, width, lean, tint, mat=0)
    grass_obj = grass.to_object("Base_Grass", [mats["Grass"]], coll)
    return earth_obj, cobble_obj, rock_obj, moss_obj, grass_obj


# ----------------------------------------------------------------------------- studio
def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_studio(coll, mats):
    # Plaster cyclorama: flat floor sweeping up into a tall back wall.
    mb = MeshBuilder()
    prof = [(-28.0, -0.48), (3.2, -0.48)]
    radius = 3.2
    for i in range(1, 17):
        t = (math.pi * 0.5) * i / 16.0
        prof.append((3.2 + radius * math.sin(t), 2.74 - radius * math.cos(t)))
    prof.append((6.4, 30.0))
    xs = [-48.0, -32.0, -16.0, 0.0, 16.0, 32.0, 48.0]
    length = 0.0
    lengths = [0.0]
    for i in range(1, len(prof)):
        length += math.hypot(prof[i][0] - prof[i - 1][0], prof[i][1] - prof[i - 1][1])
        lengths.append(length)
    for i in range(len(prof) - 1):
        y0, z0 = prof[i]
        y1, z1 = prof[i + 1]
        for j in range(len(xs) - 1):
            x0, x1 = xs[j], xs[j + 1]
            mb.quad(
                [(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)],
                [(x0 / 2.5, lengths[i] / 2.5), (x1 / 2.5, lengths[i] / 2.5),
                 (x1 / 2.5, lengths[i + 1] / 2.5), (x0 / 2.5, lengths[i + 1] / 2.5)],
                (1.0, 1.0, 1.0), 0, True,
            )
    backdrop = mb.to_object("Studio_Backdrop", [mats["Plaster"]], coll)
    # Subtle plaster mottling for the Cycles stills only.
    nt = mats["Plaster"].node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.55
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.55
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.32
    ramp.color_ramp.elements[0].color = (0.205, 0.168, 0.135, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.385, 0.320, 0.258, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.52, 0.47, 0.42, 1.0)
    bg.inputs["Strength"].default_value = 0.20

    def add_area(name, loc, target, energy, color, size, shape="DISK", size_y=None):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.color = color
        data.shape = shape
        data.size = size
        if size_y is not None:
            data.size_y = size_y
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        obj.location = loc
        look_at(obj, target)
        return obj

    def add_spot(name, loc, target, energy, color, size_deg, blend=0.9, radius=0.7):
        # Spots instead of area lights for the rear pair: a disk area light's
        # horizon cuts a hard diagonal line across the cyclorama wall.
        data = bpy.data.lights.new(name, "SPOT")
        data.energy = energy
        data.color = color
        data.spot_size = R(size_deg)
        data.spot_blend = blend
        data.shadow_soft_size = radius
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        obj.location = loc
        look_at(obj, target)
        return obj

    add_area("Light_Key", (9.6, -8.0, 10.8), (0.0, -0.2, 3.7), 4300.0, (1.0, 0.88, 0.74), 5.0)
    add_area("Light_Fill", (-8.5, -7.0, 5.6), (0.0, 0.0, 3.2), 620.0, (0.74, 0.83, 1.0), 6.0)
    add_spot("Light_Rim", (-4.6, 4.6, 9.6), (0.0, 0.0, 4.0), 3400.0, (1.0, 0.78, 0.55), 68.0, 0.85)
    add_spot("Light_BackFill", (5.2, 4.6, 8.4), (0.0, 0.0, 3.3), 2300.0, (0.96, 0.90, 0.84), 68.0, 0.85)
    add_area("Light_Top", (0.0, -0.4, 12.6), (0.0, 0.0, 3.0), 480.0, (1.0, 0.95, 0.88), 7.0)
    add_area("Light_Door", (1.4, -7.8, 1.7), (0.0, -1.8, 1.25), 320.0, (1.0, 0.85, 0.70), 3.0)

    def add_camera(name, az_deg, el_deg, dist, target, lens, res_x, res_y, exposure=0.0):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.sensor_width = 36.0
        data.clip_start = 0.1
        data.clip_end = 200.0
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        az, el = R(az_deg), R(el_deg)
        tx, ty, tz = target
        obj.location = (
            tx + dist * math.cos(el) * math.sin(az),
            ty - dist * math.cos(el) * math.cos(az),
            tz + dist * math.sin(el),
        )
        look_at(obj, target)
        obj["res_x"] = res_x
        obj["res_y"] = res_y
        obj["exposure"] = exposure
        return obj

    add_camera("Cam_Hero", 25.0, 6.5, 21.0, (0.0, -0.15, 3.66), 50.0, 1600, 1000, 0.0)
    add_camera("Cam_Detail", 30.0, 2.5, 9.6, (0.12, -1.45, 1.72), 50.0, 1600, 1000, 0.1)
    add_camera("Cam_Roof", -32.0, 11.0, 13.6, (-0.05, -0.30, 5.35), 55.0, 1600, 1000, 0.0)
    add_camera("Cam_Back", 150.0, 8.0, 19.2, (0.0, 0.1, 3.6), 50.0, 1600, 1000, 0.35)
    add_camera("Cam_Front", 0.0, 4.0, 18.5, (0.0, -0.2, 3.65), 50.0, 1200, 1500, 0.0)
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
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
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


# ----------------------------------------------------------------------------- main
def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.lights,
                       bpy.data.cameras, bpy.data.actions, bpy.data.worlds):
        for block in list(datablocks):
            datablocks.remove(block)


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    setup = bpy.data.collections.new("WindmillSetup")
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(setup)
    scene.collection.children.link(studio)

    mats = build_materials()
    build_tower(setup, mats)
    build_roof(setup, mats)
    build_door(setup, mats)
    build_window(setup, mats, "L", -42.0)
    build_window(setup, mats, "R", 42.0)
    hub_obj, blades, _, _ = build_hub_and_blades(setup, mats)
    build_base(setup, mats)
    build_studio(studio, mats)
    configure_render()
    animate_hub(hub_obj)

    out_path = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_path)
    total_tris = 0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in setup.all_objects:
        if obj.type != "MESH":
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        mesh.calc_loop_triangles()
        total_tris += len(mesh.loop_triangles)
        evaluated.to_mesh_clear()
    print("SAVED", out_path)
    print("OBJECTS", len(setup.all_objects), "TRIS", total_tris)
    print("BLADES_PARENTED_TO", [b.parent.name for b in blades])
    print("TIMELINE", scene.frame_start, scene.frame_end, "fps", scene.render.fps)
    print("HUB_KEYS", [(int(k.co[0]), round(math.degrees(k.co[1]), 1)) for k in
                       hub_obj.animation_data.action.layers[0].strips[0].channelbag(
                           hub_obj.animation_data.action_slot).fcurves[0].keyframe_points])


main()
