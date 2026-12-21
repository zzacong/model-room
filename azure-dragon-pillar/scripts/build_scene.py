"""Build Azure Dragon Pillar: an opulent imperial treasure diorama, procedurally.

Run:  Blender -b --factory-startup --python scripts/build_scene.py

Everything is generated from code: an octagonal white-jade base 2.000 m across
the corners (1.8478 m across flats) with a 0.12 m carved rim band (24 ruyi
cloud-scroll reliefs, three per face), a 1.800 m red-lacquered pillar (r 0.200
m) with gold bands and a lotus cap, and an azure Chinese dragon whose 52 named
faceted body segments coil exactly 2.500 turns (900 deg) up a helix around the
pillar. The dragon has a horned head facing the hero camera, two long curved
whiskers, an eight-tuft flowing mane, four legs with five gold claws each, and
one front claw cradling a pulsing emissive pearl. Four bronze tripod censers on
the cardinal axes emit wispy smoke from real particle systems, and 50 gold
yuanbao ingots are scattered on the jade deck by a live Geometry Nodes modifier
(`Ingot Scatter (GN)`) with exposed Seed and Count inputs.

The pearl pulse is keyed on frames 1..73 (24 fps, 72 intervals = 3.0 s, an exact
sinusoid that closes frame 73 == frame 1): pearl emission strength, a pearl
point light, and the scale of the pearl core and its emissive halo corona. The
halo scale and core scale export as the single glTF clip `Pearl_Pulse_72f`.

The render-only `Studio` collection holds the night indigo/teal backdrop, key,
fill and rim lights, per-burner ember lights, the keyed pearl light and all
cameras. Only the `AzureDragonPillar` collection goes to model.glb.
"""
import math
import os
import random
import time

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
# Design constants (all metres / degrees)
# ---------------------------------------------------------------------------
BASE_R = 1.000            # octagon circumradius -> 2.000 m across corners, 1.8478 m across flats
BASE_TOP_Z = 0.140
RIM_TOP_Z = 0.120
RIM_CHAMFER = 0.018
CLOUD_PER_FACE = 3
PILLAR_R = 0.200
PILLAR_H = 1.800
PILLAR_TOP_Z = BASE_TOP_Z + PILLAR_H          # 1.940
HELIX_R = 0.370
HELIX_Z0 = 0.420
HELIX_Z1 = 1.780
HELIX_TURNS = 2.500
N_SEGMENTS = 52
SEG_SIDES = 10
HERO_AZ_DEG = 48.0
HERO_EL_DEG = 32.0
HEAD_TURN_OUT_DEG = 38.0       # head direction turns from helix tangent toward radial-outward
HEAD_PITCH_DEG = 13.0          # nose pitched down toward the pearl
PEARL_R = 0.085
THETA_END = RAD(HERO_AZ_DEG + HEAD_TURN_OUT_DEG - 90.0)   # -4.0 deg
THETA_START = THETA_END - RAD(360.0 * HELIX_TURNS)
FRAME_START, FRAME_END = 1, 73
FPS = 24
PULSE_KEYS = 73                # 72 intervals
INGOT_SEED = 4507
INGOT_COUNT = 50
BURNER_RING_R = 0.660
SMOKE_REF_FRAME = 1            # frame at which realised smoke puffs are counted / exported
CLIP_NAME = "Pearl_Pulse_72f"

# ---------------------------------------------------------------------------
# Palette: name -> (hex, roughness, metallic, emission hex, emission strength, alpha)
# ---------------------------------------------------------------------------
PALETTE = {
    # white jade
    "Jade_White": ("#E3EFE5", 0.24, 0.0, None, 0.0, 1.0),
    "Jade_Deck": ("#D6E6DA", 0.28, 0.0, None, 0.0, 1.0),
    "Jade_Celadon": ("#CFE0D3", 0.28, 0.0, None, 0.0, 1.0),
    "Jade_Trim": ("#B2D2C0", 0.26, 0.0, None, 0.0, 1.0),
    "Jade_Vein": ("#A4CCB8", 0.32, 0.0, None, 0.0, 1.0),
    "Jade_Deep": ("#92C1AD", 0.34, 0.0, None, 0.0, 1.0),
    "Jade_Relief": ("#F3F9F2", 0.18, 0.0, None, 0.0, 1.0),
    # red lacquer
    "Lacquer_Red": ("#A8201A", 0.16, 0.0, None, 0.0, 1.0),
    "Lacquer_Bright": ("#B3261E", 0.20, 0.0, None, 0.0, 1.0),
    "Lacquer_Deep": ("#7E1512", 0.22, 0.0, None, 0.0, 1.0),
    # golds
    "Gold_Bright": ("#FFCF5A", 0.28, 0.90, None, 0.0, 1.0),
    "Gold_Warm": ("#EDAE3E", 0.32, 0.88, None, 0.0, 1.0),
    "Gold_Deep": ("#C98A2B", 0.36, 0.86, None, 0.0, 1.0),
    "Gold_Ingot": ("#FFD05C", 0.25, 0.92, None, 0.0, 1.0),
    "Gold_Ingot_Deep": ("#DFA033", 0.30, 0.90, None, 0.0, 1.0),
    # azure dragon
    "Dragon_Azure": ("#1360B8", 0.36, 0.08, None, 0.0, 1.0),
    "Dragon_Azure_Deep": ("#0D4690", 0.40, 0.08, None, 0.0, 1.0),
    "Dragon_Azure_Light": ("#1C78D2", 0.34, 0.08, None, 0.0, 1.0),
    "Dragon_Cyan": ("#28A6E8", 0.32, 0.08, None, 0.0, 1.0),
    "Dragon_Fin": ("#2AA9EE", 0.30, 0.05, "#1B8FE0", 0.45, 1.0),
    "Dragon_Fin_Tip": ("#7ED8FF", 0.28, 0.05, "#58C8FF", 0.85, 1.0),
    "Dragon_Belly": ("#CFEAFF", 0.42, 0.0, None, 0.0, 1.0),
    "Dragon_Belly_Deep": ("#A9D4F2", 0.46, 0.0, None, 0.0, 1.0),
    "Dragon_Gold": ("#FFC64A", 0.26, 0.88, None, 0.0, 1.0),
    "Dragon_Claw_Tip": ("#FFE19A", 0.22, 0.86, None, 0.0, 1.0),
    "Dragon_Mane_White": ("#FFF7EA", 0.50, 0.0, None, 0.0, 1.0),
    "Dragon_Mane_Cream": ("#FFE6BC", 0.48, 0.0, None, 0.0, 1.0),
    "Dragon_Mane_Gold": ("#F6C97A", 0.44, 0.0, None, 0.0, 1.0),
    "Dragon_Mane_Shadow": ("#D9B27C", 0.52, 0.0, None, 0.0, 1.0),
    "Dragon_Eye": ("#FFD45A", 0.20, 0.0, "#FFC23A", 4.5, 1.0),
    "Dragon_Pupil": ("#12161F", 0.30, 0.0, None, 0.0, 1.0),
    "Dragon_Mouth": ("#8C1D2E", 0.44, 0.0, None, 0.0, 1.0),
    "Dragon_Tooth": ("#FFF6E2", 0.34, 0.0, None, 0.0, 1.0),
    # pearl
    "Pearl_Glow": ("#FFF0D2", 0.12, 0.0, "#FFC56B", 6.9, 1.0),
    "Pearl_Halo": ("#FFD68C", 0.25, 0.0, "#FFAD52", 2.3, 1.0),
    # bronze censers
    "Bronze_Bright": ("#D09252", 0.30, 0.90, None, 0.0, 1.0),
    "Bronze_Mid": ("#A0653A", 0.40, 0.86, None, 0.0, 1.0),
    "Bronze_Dark": ("#5A3A26", 0.50, 0.78, None, 0.0, 1.0),
    "Bronze_Patina": ("#4F8C7C", 0.56, 0.45, None, 0.0, 1.0),
    "Ember_Glow": ("#FF8A3A", 0.50, 0.0, "#FF6A22", 5.5, 1.0),
    "Ember_Deep": ("#C2431C", 0.60, 0.0, "#E04A18", 2.2, 1.0),
    "Coal_Dark": ("#2A1D19", 0.80, 0.0, None, 0.0, 1.0),
    # smoke
    "Smoke_Wisp": ("#A9C2DC", 0.92, 0.0, "#7FA6D6", 0.38, 0.10),
    "Smoke_Wisp_Dense": ("#B9CFE4", 0.92, 0.0, "#89ADDA", 0.38, 0.14),
    "Smoke_Web": ("#6F89A8", 0.90, 0.0, "#5A7CA8", 0.85, 1.0),
    "Scatter_Guide": ("#6F7C8C", 0.90, 0.0, None, 0.0, 1.0),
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


def principled(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def make_materials():
    for name, (hexc, rough, metal, emit, strength, alpha) in PALETTE.items():
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = principled(mat)
        bsdf.inputs["Base Color"].default_value = lin(hexc)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        bsdf.inputs["Alpha"].default_value = alpha
        if emit:
            bsdf.inputs["Emission Color"].default_value = lin(emit)
            bsdf.inputs["Emission Strength"].default_value = strength
        else:
            bsdf.inputs["Emission Color"].default_value = (0.0, 0.0, 0.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 0.0
        mat.diffuse_color = lin(hexc, alpha)
        mat.use_backface_culling = False
        if name == "Smoke_Web":
            mat.use_fake_user = True        # reserved for the realised GLB wisp stand-in
        MAT[name] = mat
        MAT_INFO[name] = {"hex": hexc, "roughness": rough, "metallic": metal,
                          "emission": emit, "emission_strength": strength, "alpha": alpha}
    make_soft_smoke_material("Smoke_Wisp", "#9DB2CE", "#DCE7F3", 0.22, 0.92)
    make_soft_smoke_material("Smoke_Wisp_Dense", "#A9BDD6", "#E7F0F8", 0.28, 0.96)


def make_soft_smoke_material(name, base_hex, bright_hex, alpha, strength):
    """Cycles-only wispy puff shader: soft-edged emission fading to transparent at the silhouette."""
    mat = MAT[name]
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (700, 0)
    mix = N.new("ShaderNodeMixShader"); mix.location = (480, 0)
    transp = N.new("ShaderNodeBsdfTransparent"); transp.location = (220, 90)
    emit = N.new("ShaderNodeEmission"); emit.location = (220, -90)
    lw = N.new("ShaderNodeLayerWeight"); lw.location = (-760, 60)
    lw.inputs["Blend"].default_value = 0.42
    inv = N.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.location = (-560, 60)
    inv.inputs[0].default_value = 1.0
    L.new(lw.outputs["Facing"], inv.inputs[1])
    pw = N.new("ShaderNodeMath"); pw.operation = "POWER"; pw.location = (-380, 60)
    L.new(inv.outputs[0], pw.inputs[0]); pw.inputs[1].default_value = 1.55
    op = N.new("ShaderNodeMath"); op.operation = "MULTIPLY"; op.location = (-200, 60)
    op.use_clamp = True
    L.new(pw.outputs[0], op.inputs[0]); op.inputs[1].default_value = alpha
    L.new(op.outputs[0], mix.inputs[0])
    L.new(transp.outputs[0], mix.inputs[1])
    L.new(emit.outputs[0], mix.inputs[2])
    pw2 = N.new("ShaderNodeMath"); pw2.operation = "POWER"; pw2.location = (-380, -200)
    L.new(inv.outputs[0], pw2.inputs[0]); pw2.inputs[1].default_value = 2.0
    cmix = N.new("ShaderNodeMixRGB"); cmix.blend_type = "MIX"; cmix.location = (-140, -220)
    cmix.inputs["Color1"].default_value = lin(base_hex)
    cmix.inputs["Color2"].default_value = lin(bright_hex)
    L.new(pw2.outputs[0], cmix.inputs["Fac"])
    L.new(cmix.outputs["Color"], emit.inputs["Color"])
    emit.inputs["Strength"].default_value = strength
    L.new(mix.outputs[0], out.inputs["Surface"])


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def smoothstep(e0, e1, x):
    if e0 == e1:
        return 0.0 if x < e0 else 1.0
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


_ICO = {}


def ico_template(subdiv):
    if subdiv in _ICO:
        return _ICO[subdiv]
    t = (1.0 + math.sqrt(5.0)) / 2.0
    v = [Vector(p).normalized() for p in [
        (-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
        (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, 1), (-t, 0, -1)]]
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

    def apply(self, M):
        self.v = [tuple(M @ Vector(p)) for p in self.v]
        return self

    def append(self, other, M=None):
        base = len(self.v)
        if M is None:
            self.v.extend(other.v)
        else:
            self.v.extend(tuple(M @ Vector(p)) for p in other.v)
        self.f.extend((tuple(base + i for i in idx), mat) for idx, mat in other.f)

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
            print(f"  built {name}: {len(mesh.vertices)} verts, {len(mesh.polygons)} tris")
        return obj


def basis_perp(axis):
    a = Vector(axis).normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(a.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = a.cross(ref)
    if u.length < 1e-6:
        u = Vector((1.0, 0.0, 0.0))
    u.normalize()
    v = a.cross(u).normalized()
    return u, v


def add_tube(mb, pts, radii, sides, mats, *, cap_start=True, cap_end=True, phase=0.0,
             M=None, scale_xy=None, tip_start=False, tip_end=False, mat_fn=None):
    """Low-poly tube through `pts` with per-station radii (parallel-transport frames)."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if isinstance(mats, str):
        mats = [mats] * (n - 1)
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized())
    rings = []
    u, v = basis_perp(tangents[0])
    for i in range(n):
        t = tangents[i]
        if i > 0:
            u = u - t * u.dot(t)
            if u.length < 1e-6:
                u, v = basis_perp(t)
            else:
                u.normalize()
            v = t.cross(u).normalized()
        ring = []
        sx, sy = (scale_xy[i] if scale_xy else (1.0, 1.0))
        for k in range(sides):
            ang = phase + TAU * k / sides
            r = radii[i]
            p = pts[i] + u * (math.cos(ang) * r * sx) + v * (math.sin(ang) * r * sy)
            if M is not None:
                p = M @ p
            ring.append(mb.add(p))
        rings.append(ring)
    for i in range(n - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            m = mats[i]
            if mat_fn is not None:
                c = (Vector(mb.v[a[k]]) + Vector(mb.v[a[k2]]) + Vector(mb.v[b[k2]]) + Vector(mb.v[b[k]])) / 4.0
                m = mat_fn(m, i, k, c)
            mb.face((a[k], a[k2], b[k2], b[k]), m)
    c0 = Vector(pts[0]) if M is None else M @ Vector(pts[0])
    c1 = Vector(pts[-1]) if M is None else M @ Vector(pts[-1])
    if cap_start and not tip_start:
        c = mb.add(c0)
        for k in range(sides):
            mb.face((c, rings[0][(k + 1) % sides], rings[0][k]), mats[0])
    elif tip_start:
        c = mb.add(c0)
        for k in range(sides):
            mb.face((c, rings[0][(k + 1) % sides], rings[0][k]), mats[0])
    if cap_end and not tip_end:
        c = mb.add(c1)
        for k in range(sides):
            mb.face((c, rings[-1][k], rings[-1][(k + 1) % sides]), mats[-1])
    elif tip_end:
        c = mb.add(c1)
        for k in range(sides):
            mb.face((c, rings[-1][k], rings[-1][(k + 1) % sides]), mats[-1])
    return rings


def add_blob(mb, center, radii, mat, *, subdiv=1, rng=None, jitter=0.0, rot=None, mat_fn=None):
    """Faceted ellipsoid from a subdivided icosahedron (20 tris at subdiv 1, 80 at 2)."""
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


def add_box(mb, center, size, mat, *, M=None, top_mat=None, bottom_mat=None, side_mat=None,
            skip_bottom=False, skip_top=False):
    cx, cy, cz = center
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    corners = []
    for dz in (-sz, sz):
        for dy in (-sy, sy):
            for dx in (-sx, sx):
                p = Vector((cx + dx, cy + dy, cz + dz))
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
    mb.face((b[0], b[4], b[5], b[1]), side)
    mb.face((b[2], b[3], b[7], b[6]), side)
    mb.face((b[0], b[2], b[6], b[4]), side)
    mb.face((b[1], b[5], b[7], b[3]), side)
    return b


def add_gem(mb, center, radii, mat, *, rot_z=0.0, M=None):
    """8-triangle octahedron stud/gem."""
    c = Vector(center)
    rx, ry, rz = radii
    cs, sn = math.cos(rot_z), math.sin(rot_z)

    def P(x, y, z):
        p = Vector((c.x + x * cs - y * sn, c.y + x * sn + y * cs, c.z + z))
        if M is not None:
            p = M @ p
        return mb.add(p)

    px = P(rx, 0, 0); nx = P(-rx, 0, 0)
    py = P(0, ry, 0); ny = P(0, -ry, 0)
    pz = P(0, 0, rz); nz = P(0, 0, -rz)
    for a, b in ((px, py), (py, nx), (nx, ny), (ny, px)):
        mb.face((a, b, pz), mat)
        mb.face((b, a, nz), mat)


def add_lathe(mb, profile, sides, mats, *, phase=0.0, cx=0.0, cy=0.0, cap_bot=True, cap_top=True,
              cap_mats=None, sx=1.0, sy=1.0):
    """Revolve a (radius, z) profile around a vertical axis."""
    rings = []
    for (r, z) in profile:
        ring = []
        for k in range(sides):
            a = phase + TAU * k / sides
            ring.append(mb.add((cx + r * sx * math.cos(a), cy + r * sy * math.sin(a), z)))
        rings.append(ring)
    multi = isinstance(mats, (list, tuple))
    for i in range(len(rings) - 1):
        m = mats[i] if multi else mats
        a, b = rings[i], rings[i + 1]
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.face((a[k], a[k2], b[k2], b[k]), m)
    cm = cap_mats or ((mats[0], mats[-1]) if multi else (mats, mats))
    if cap_bot:
        mb.face(tuple(reversed(rings[0])), cm[0])
    if cap_top:
        mb.face(tuple(rings[-1]), cm[1])
    return rings


def connect_rings(mb, ra, rb, mat_fn, closes=True):
    """Connect two vertex-index rings with quads; mat_fn(edge_index, center) -> material name."""
    n = len(ra)
    for k in range(n if closes else n - 1):
        k2 = (k + 1) % n
        c = (Vector(mb.v[ra[k]]) + Vector(mb.v[ra[k2]]) + Vector(mb.v[rb[k2]]) + Vector(mb.v[rb[k]])) / 4.0
        mb.face((ra[k], ra[k2], rb[k2], rb[k]), mat_fn(k, c))


def oct_ring(mb, x, hw, zb, zt, *, taper_bot=0.62, taper_top=0.84, tilt_top=0.0):
    """Octagonal cross-section ring in the local YZ plane at station x (for the dragon head)."""
    h = zt - zb
    pts = [(-hw * taper_bot, zb), (hw * taper_bot, zb),
           (hw, zb + 0.26 * h), (hw * 0.94, zt - 0.24 * h),
           (hw * taper_top, zt + tilt_top), (-hw * taper_top, zt + tilt_top),
           (-hw * 0.94, zt - 0.24 * h), (-hw, zb + 0.26 * h)]
    return [mb.add((x, y, z)) for (y, z) in pts]


def oct_face_mat(top="Dragon_Cyan", side="Dragon_Azure", chamfer="Dragon_Azure_Deep",
                 bottom="Dragon_Belly"):
    table = {0: bottom, 1: chamfer, 2: side, 3: chamfer, 4: top, 5: chamfer, 6: side, 7: chamfer}
    return lambda k, c: table[k]


# ===========================================================================
# 1. Octagonal white-jade base with carved ruyi cloud-scroll rim
# ===========================================================================
APOTHEM = BASE_R * math.cos(RAD(22.5))        # 0.92388 m across-flats half


def face_frame(k):
    """Outward normal, tangent and apothem for rim face k (normals at 22.5 + 45k deg)."""
    phi = RAD(22.5 + 45.0 * k)
    n = Vector((math.cos(phi), math.sin(phi), 0.0))
    t = Vector((-math.sin(phi), math.cos(phi), 0.0))
    return n, t, APOTHEM


def scroll_polyline():
    """Ruyi cloud-scroll centreline in face (u, v) coordinates: two mirrored inward curls."""
    half = [(0.000, 0.006), (0.015, 0.026), (0.042, 0.038), (0.070, 0.034), (0.091, 0.016),
            (0.096, -0.008), (0.085, -0.025), (0.065, -0.031), (0.049, -0.020),
            (0.048, -0.002), (0.059, 0.008), (0.070, 0.003)]
    left = [(-x, y) for x, y in reversed(half[1:])]
    return left + half


def build_cloud_scrolls(coll, root):
    mb = MB()
    pts2 = scroll_polyline()
    n_st = len(pts2)
    half_face = BASE_R * math.sin(RAD(22.5))            # 0.3827 m
    pitch = 2.0 * half_face / CLOUD_PER_FACE
    zc = 0.060
    for k in range(8):
        n, t, ap = face_frame(k)
        for slot in range(CLOUD_PER_FACE):
            uc = -half_face + pitch * (slot + 0.5)
            pl = pts2
            for _ in range(0):
                q = []
                for i in range(len(pl) - 1):
                    ax, ay = pl[i]; bx, by = pl[i + 1]
                    q.append((0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by))
                    q.append((0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by))
                pl = [pl[0]] + q + [pl[-1]]
            m = len(pl)
            secs = []
            for i, (u, v) in enumerate(pl):
                ax, ay = pl[max(0, i - 1)]
                bx, by = pl[min(m - 1, i + 1)]
                tx, ty = bx - ax, by - ay
                tl = math.hypot(tx, ty) or 1.0
                px, py = -ty / tl, tx / tl
                s = i / (m - 1)
                w0 = 0.0040 + 0.0050 * math.sin(math.pi * s) ** 0.6
                hgt = 0.0125 + 0.0055 * math.sin(math.pi * s) ** 0.6
                base = n * (ap - 0.0015) + t * (uc + u) + Vector((0, 0, zc + v))
                p_left = t * (u - px * w0) + Vector((0, 0, zc + v - py * w0))
                p_right = t * (u + px * w0) + Vector((0, 0, zc + v + py * w0))
                o = mb.add(n * (ap - 0.0015) + p_left)
                r = mb.add(n * (ap + hgt) + t * (uc + u) + Vector((0, 0, zc + v)))
                q = mb.add(n * (ap - 0.0015) + p_right)
                secs.append((o, r, q))
            for i in range(m - 1):
                o0, r0, q0 = secs[i]
                o1, r1, q1 = secs[i + 1]
                mb.face((o0, o1, r1, r0), "Jade_Relief")
                mb.face((r0, r1, q1, q0), "Jade_Relief")
            mb.face((secs[0][0], secs[0][1], secs[0][2]), "Jade_Relief")
            mb.face((secs[-1][0], secs[-1][2], secs[-1][1]), "Jade_Relief")
            # centre ruyi head bud (raised diamond) on the face plane
            cbud = n * (ap + 0.0030) + t * uc + Vector((0, 0, zc + 0.020))
            add_gem(mb, cbud, (0.020, 0.019, 0.016), "Jade_Relief", rot_z=RAD(22.5 + 45.0 * k + 90.0))
    obj = mb.build("Base_CloudScrolls", coll, parent=root)
    obj["repeats_per_face"] = CLOUD_PER_FACE
    return obj


def build_base(coll, root):
    mb = MB()
    oct_phase = 0.0
    rings = []

    def ring(r, z):
        rr = []
        for k in range(8):
            a = oct_phase + TAU * k / 8.0
            rr.append(mb.add((r * math.cos(a), r * math.sin(a), z)))
        rings.append(rr)
        return rr

    prof = [(0.985, 0.000), (1.000, RIM_CHAMFER), (1.000, 0.102), (0.976, RIM_TOP_Z),
            (0.955, 0.131), (0.932, BASE_TOP_Z)]
    rr = [ring(r, z) for r, z in prof]
    band_mats = ["Jade_Vein", "Jade_Celadon", "Jade_Celadon", "Jade_Trim", "Jade_White"]
    for i in range(len(rr) - 1):
        for k in range(8):
            k2 = (k + 1) % 8
            mb.face((rr[i][k], rr[i][k2], rr[i + 1][k2], rr[i + 1][k]), band_mats[i])
    mb.face(tuple(reversed(rr[0])), "Jade_Deep")
    # flat deck rings at BASE_TOP_Z with alternating jade inlays
    deck = [(0.932, "Jade_White"), (0.900, "Jade_Trim"), (0.862, "Jade_White"),
            (0.840, "Jade_Deck"), (0.420, "Jade_Trim"), (0.300, "Jade_Celadon")]
    dr = [ring(r, BASE_TOP_Z) for r, _ in deck]
    for i in range(len(dr) - 1):
        m = deck[i + 1][1]
        for k in range(8):
            k2 = (k + 1) % 8
            mb.face((dr[i][k], dr[i][k2], dr[i + 1][k2], dr[i + 1][k]), m)
    mb.face(tuple(dr[-1]), "Jade_Celadon")
    # raised jade corner bosses on the eight top corners beside the pillar? keep deck clean;
    # add small gold studs on the top chamfer at each octagon corner
    for k in range(8):
        a = TAU * k / 8.0
        add_gem(mb, (0.948 * math.cos(a), 0.948 * math.sin(a), 0.1255), (0.017, 0.017, 0.0135),
                "Gold_Bright", rot_z=a)
    base = mb.build("Jade_Base", coll, parent=root)
    base["across_corners_m"] = 2.0 * BASE_R
    base["rim_top_z"] = RIM_TOP_Z
    base["top_z"] = BASE_TOP_Z
    scrolls = build_cloud_scrolls(coll, root)
    return base, scrolls


# ===========================================================================
# 2. Red lacquered pillar with gold bands and lotus cap
# ===========================================================================
def build_pillar(coll, root):
    mb = MB()
    z0, z1 = BASE_TOP_Z, PILLAR_TOP_Z
    add_lathe(mb, [(PILLAR_R, z0), (PILLAR_R, 0.250), (PILLAR_R, 1.760), (PILLAR_R, 0.0 + z1)],
              24, ["Lacquer_Deep", "Lacquer_Red", "Lacquer_Bright"],
              cap_mats=("Lacquer_Deep", "Lacquer_Bright"))
    shaft = mb.build("Pillar_Shaft", coll, parent=root)
    shaft["height_m"] = PILLAR_H
    shaft["radius_m"] = PILLAR_R
    shaft["base_z"] = z0
    shaft["top_z"] = z1

    # gold bands as lathe collars around the shaft
    def collar(mb, za, zb, r_mid, r_in=0.196, bevel=0.010, sides=16, mats=None):
        mats = mats or ["Gold_Deep", "Gold_Bright", "Gold_Bright", "Gold_Bright", "Gold_Deep"]
        prof = [(r_in, za), (r_mid - 0.007, za), (r_mid, za + bevel), (r_mid, zb - bevel),
                (r_mid - 0.007, zb), (r_in, zb)]
        add_lathe(mb, prof, sides, mats, cap_mats=("Gold_Deep", "Gold_Deep"))

    mb = MB()
    collar(mb, 0.140, 0.212, 0.234)
    collar(mb, 0.212, 0.228, 0.216, bevel=0.005)
    bands = mb.build("Pillar_Band_Base", coll, parent=root)
    mb = MB()
    collar(mb, 0.470, 0.535, 0.226)
    collar(mb, 0.560, 0.585, 0.216, bevel=0.007)
    collar(mb, 0.610, 0.635, 0.216, bevel=0.007)
    mb.build("Pillar_Band_Lower", coll, parent=root)
    mb = MB()
    collar(mb, 1.530, 1.556, 0.216, bevel=0.007)
    collar(mb, 1.582, 1.607, 0.216, bevel=0.007)
    collar(mb, 1.640, 1.705, 0.226)
    mb.build("Pillar_Band_Upper", coll, parent=root)
    mb = MB()
    collar(mb, 1.820, 1.842, 0.222)
    collar(mb, 1.868, 1.930, 0.232, bevel=0.012)
    # stepped lotus capital drum and petal dome
    add_lathe(mb, [(0.232, 1.930), (0.240, 1.948), (0.222, 1.972), (0.205, 1.984)],
              16, ["Gold_Bright", "Gold_Warm", "Gold_Deep"], cap_mats=("Gold_Deep", "Gold_Deep"))
    mb.build("Pillar_Band_Top", coll, parent=root)

    mb = MB()
    # sixteen lotus petals flaring up around the capital
    for k in range(12):
        a = TAU * k / 12.0
        d = Vector((math.cos(a), math.sin(a), 0.0))
        tan = Vector((-math.sin(a), math.cos(a), 0.0))
        base = d * 0.208 + Vector((0, 0, 1.978))
        pts = [base + Vector((0, 0, 0.008)), base + d * 0.036 + Vector((0, 0, 0.030)),
               base + d * 0.040 + Vector((0, 0, 0.070)), base + d * 0.012 + Vector((0, 0, 0.100))]
        add_tube(mb, pts, [0.034, 0.040, 0.030, 0.004], 4,
                 ["Gold_Bright", "Gold_Bright", "Gold_Warm"], scale_xy=[(1.0, 0.36), (1.0, 0.34), (1.0, 0.30), (1.0, 0.3)])
    cap = mb.build("Pillar_Cap", coll, parent=root)
    # jade bead finial
    mb = MB()
    add_blob(mb, (0.0, 0.0, 2.108), (0.048, 0.048, 0.052), "Jade_Relief", subdiv=1, mat_fn=lambda c, n: "Jade_White" if n.z > 0.25 else "Jade_Trim")
    add_gem(mb, (0.0, 0.0, 2.170), (0.016, 0.016, 0.030), "Gold_Bright")
    mb.build("Pillar_Finial", coll, parent=root)
    return shaft, cap


# ===========================================================================
# 3. Azure dragon: helical body, head, horns, whiskers, mane, legs, pearl
# ===========================================================================
def helix_point(t):
    th = THETA_START + (THETA_END - THETA_START) * t
    return Vector((HELIX_R * math.cos(th), HELIX_R * math.sin(th),
                   HELIX_Z0 + (HELIX_Z1 - HELIX_Z0) * t)), th


def helix_tangent(t):
    th = THETA_START + (THETA_END - THETA_START) * t
    dth = THETA_END - THETA_START
    dz = HELIX_Z1 - HELIX_Z0
    v = Vector((-HELIX_R * math.sin(th) * dth, HELIX_R * math.cos(th) * dth, dz))
    return v.normalized(), th


def body_radius(t):
    grow = 0.050 * smoothstep(0.0, 0.30, t)
    taper = 1.0 - 0.24 * smoothstep(0.55, 1.0, t)
    return (0.048 + grow) * taper


def fin_height(t):
    return 0.026 + 0.062 * smoothstep(0.04, 0.28, t) * (1.0 - 0.52 * smoothstep(0.62, 1.0, t))


def build_dragon_body(coll, root):
    n = N_SEGMENTS
    sides = SEG_SIDES
    segs = []
    # Segment CENTRES sit on the helix at t_c = (i-1)/(n-1) so the measured centreline
    # sweeps exactly 2.500 turns (900 deg) from segment 1 to segment n. Each faceted ring
    # spans half a centre spacing either side of its centre.
    step = 1.0 / (n - 1)
    for i in range(1, n + 1):
        tc = (i - 1) * step
        t0, t1 = tc - 0.5 * step, tc + 0.5 * step
        P0, th0 = helix_point(t0)
        P1, th1 = helix_point(t1)
        tm = tc
        Pc, _ = helix_point(tc)
        Tm, thm = helix_tangent(tm)
        mid = Pc
        r0, r1 = body_radius(t0), body_radius(t1)
        r_m = body_radius(tc)
        Rout = Vector((math.cos(thm), math.sin(thm), 0.0))
        D = Rout + Vector((0.0, 0.0, 0.46))
        D = (D - Tm * D.dot(Tm)).normalized()
        S = Tm.cross(D).normalized()
        mb = MB()
        ring0, ring1 = [], []
        for k in range(sides):
            a = TAU * k / sides
            off = D * math.cos(a) + S * math.sin(a)
            ring0.append(mb.add(P0 + off * r0))
            ring1.append(mb.add(P1 + off * r1))
        even_m = ["Dragon_Azure_Light", "Dragon_Azure", "Dragon_Azure_Deep", "Dragon_Belly_Deep", "Dragon_Belly",
                  "Dragon_Belly", "Dragon_Belly_Deep", "Dragon_Azure_Deep", "Dragon_Azure", "Dragon_Azure_Light"]
        odd_m = ["Dragon_Azure", "Dragon_Azure_Deep", "Dragon_Azure", "Dragon_Belly", "Dragon_Belly_Deep",
                 "Dragon_Belly_Deep", "Dragon_Belly", "Dragon_Azure", "Dragon_Azure_Deep", "Dragon_Azure"]
        table = even_m if i % 2 else odd_m
        for k in range(sides):
            k2 = (k + 1) % sides
            mb.face((ring0[k], ring0[k2], ring1[k2], ring1[k]), table[k])
        mb.face(tuple(reversed(ring0)), "Dragon_Azure_Deep")
        mb.face(tuple(ring1), "Dragon_Azure")
        # dorsal spine: thin swept fin tetrahedron rooted on the two dorsal ring vertices
        A0 = ring0[0]
        A1 = ring1[0]
        hfin = fin_height(tm) * (0.92 + 0.16 * (0.5 - abs(((i * 7) % 10) / 10.0 - 0.5)))
        apex = mid + D * (r_m + hfin) - Tm * (0.012 + 0.05 * hfin)
        C1 = mb.add(apex + S * 0.0055)
        C2 = mb.add(apex - S * 0.0055)
        mb.face((A0, A1, C1), "Dragon_Fin")
        mb.face((A0, C2, A1), "Dragon_Fin")
        mb.face((A0, C1, C2), "Dragon_Fin_Tip")
        mb.face((A1, C2, C1), "Dragon_Fin_Tip")
        obj = mb.build(f"Dragon_Body_{i:02d}", coll, parent=root, recalc=True, quiet=True)
        segs.append(obj)
    print(f"  built Dragon_Body_01..{n:02d}: {sum(len(o.data.polygons) for o in segs)} tris total")
    return segs


def build_tail_tuft(coll, root):
    P, th = helix_point(0.0)
    T, _ = helix_tangent(0.0)
    Rout = Vector((math.cos(th), math.sin(th), 0.0))
    up = Vector((0, 0, 1))
    mb = MB()
    for j, (ang, length, w) in enumerate([(0.0, 0.30, 1.0), (38.0, 0.25, 0.85), (-38.0, 0.25, 0.85),
                                           (72.0, 0.18, 0.72), (-72.0, 0.18, 0.72)]):
        d = (Rout * math.cos(RAD(ang)) + up * (0.35 + 0.9 * math.sin(RAD(abs(ang)) * 0.4))).normalized()
        d = (d + up * (0.27 if ang == 0 else 0.12)).normalized()
        p0 = P - T * 0.03
        pts = [p0,
               p0 - T * 0.26 * length + d * 0.30 * length + up * 0.04 * length,
               p0 - T * 0.55 * length + d * 0.48 * length + up * 0.10 * length,
               p0 - T * 0.80 * length + d * 0.55 * length + up * 0.20 * length,
               p0 - T * 1.00 * length + d * 0.50 * length + up * 0.34 * length]
        add_tube(mb, pts, [0.036 * w, 0.050 * w, 0.042 * w, 0.028 * w, 0.004],
                 5, ["Dragon_Cyan", "Dragon_Fin", "Dragon_Fin", "Dragon_Fin_Tip"])
    return mb.build("Dragon_TailTuft", coll, parent=root)


# pearl focal position (held forward of the upper coil, facing the hero camera)
PEARL_C = Vector((0.552 * math.cos(RAD(44.0)), 0.552 * math.sin(RAD(44.0)), 1.600))


def head_matrix():
    P1, _ = helix_point(1.0)
    T, th = helix_tangent(1.0)
    Rout = Vector((math.cos(th), math.sin(th), 0.0))
    Th = (T - Vector((0, 0, T.z))).normalized()
    fh = (Th * math.cos(RAD(HEAD_TURN_OUT_DEG)) + Rout * math.sin(RAD(HEAD_TURN_OUT_DEG))).normalized()
    H = P1 + fh * 0.085 + Vector((0.0, 0.0, 0.055))
    X = (fh * math.cos(RAD(HEAD_PITCH_DEG)) + Vector((0, 0, -math.sin(RAD(HEAD_PITCH_DEG))))).normalized()
    Zh = Vector((0, 0, 1))
    Zh = (Zh - X * Zh.dot(X)).normalized()
    Y = Zh.cross(X).normalized()
    M = Matrix(((X.x, Y.x, Zh.x, H.x), (X.y, Y.y, Zh.y, H.y), (X.z, Y.z, Zh.z, H.z), (0, 0, 0, 1)))
    return M, X, fh, H


def build_head(coll, root):
    M_head, Xh, fh, H = head_matrix()
    mb = MB()

    # ---- skull loft
    def loft(stations, mats_fn, cap_a, cap_b):
        prev = None
        first = None
        for st in stations:
            cur = oct_ring(mb, *st)
            if prev is None:
                first = cur
            else:
                connect_rings(mb, prev, cur, mats_fn)
            prev = cur
        mb.face(tuple(reversed(first)), cap_a)
        mb.face(tuple(prev), cap_b)

    skull_st = [(-0.170, 0.070, -0.050, 0.070), (-0.080, 0.106, -0.080, 0.110),
                (0.015, 0.110, -0.078, 0.120), (0.075, 0.094, -0.060, 0.094)]
    loft(skull_st, oct_face_mat(), "Dragon_Azure_Deep", "Dragon_Azure")
    snout_st = [(0.045, 0.086, -0.024, 0.082), (0.130, 0.081, -0.022, 0.072),
                (0.215, 0.075, -0.014, 0.060), (0.285, 0.070, -0.004, 0.052),
                (0.332, 0.058, 0.020, 0.064)]
    loft(snout_st, oct_face_mat(), "Dragon_Azure", "Dragon_Cyan")

    def jaw_mat(k, c):
        table = {0: "Dragon_Belly", 1: "Dragon_Azure_Deep", 2: "Dragon_Azure", 3: "Dragon_Azure_Light",
                 4: "Dragon_Mouth", 5: "Dragon_Azure_Light", 6: "Dragon_Azure", 7: "Dragon_Azure_Deep"}
        return table[k]

    jaw_st = [(0.020, 0.070, -0.088, -0.050), (0.110, 0.068, -0.102, -0.066),
              (0.200, 0.058, -0.104, -0.072), (0.280, 0.048, -0.094, -0.070),
              (0.322, 0.034, -0.082, -0.064)]
    loft(jaw_st, jaw_mat, "Dragon_Azure_Deep", "Dragon_Azure")

    # ---- nose pad, nostril bumps, ruyi nose curl
    for s in (1, -1):
        add_blob(mb, (0.330, s * 0.034, 0.072), (0.026, 0.023, 0.021), "Dragon_Cyan", subdiv=1)
    add_tube(mb, [(0.292, 0.0, 0.062), (0.336, 0.020, 0.080), (0.356, 0.0, 0.092),
                  (0.336, -0.020, 0.080)], [0.013, 0.012, 0.012, 0.011], 4, "Dragon_Cyan")
    add_gem(mb, (0.352, 0.0, 0.094), (0.017, 0.020, 0.015), "Dragon_Fin_Tip")

    # ---- eyes: glowing amber orbs with dark slit pupils, heavy cyan brows
    for s in (1, -1):
        add_blob(mb, (0.092, s * 0.097, 0.072), (0.041, 0.040, 0.042), "Dragon_Eye", subdiv=1)
        M_loc = Matrix.Translation((0.094, s * 0.1300, 0.072)) @ Matrix.Rotation(RAD(18.0), 4, "Z") @ Matrix.Rotation(RAD(-s * 12.0), 4, "Y")
        add_box(mb, (0, 0, 0), (0.016, 0.016, 0.050), "Dragon_Pupil", M=M_loc)
        M_b = (Matrix.Translation((0.068, s * 0.090, 0.124)) @ Matrix.Rotation(RAD(20.0), 4, "X")
               @ Matrix.Rotation(RAD(s * 16.0), 4, "Z"))
        add_box(mb, (0, 0, 0), (0.156, 0.050, 0.034), "Dragon_Cyan", M=M_b)
        add_box(mb, (0.058, s * 0.012, 0.020), (0.044, 0.050, 0.020), "Dragon_Fin_Tip", M=M_b)
        # cheek fin sweeping back
        add_tube(mb, [(-0.010, s * 0.096, 0.020), (-0.085, s * 0.140, 0.050), (-0.165, s * 0.160, 0.086)],
                 [0.030, 0.040, 0.004], 5, ["Dragon_Cyan", "Dragon_Fin"], scale_xy=[(1, 0.4), (1, 0.35), (1, 0.3)])
        # ear fin above the eye
        add_tube(mb, [(-0.025, s * 0.085, 0.088), (-0.105, s * 0.125, 0.130), (-0.185, s * 0.135, 0.156)],
                 [0.028, 0.036, 0.004], 5, ["Dragon_Cyan", "Dragon_Fin"], scale_xy=[(1, 0.4), (1, 0.35), (1, 0.3)])

    # ---- teeth
    for x, hw, zb in [(0.135, 0.080, -0.018), (0.200, 0.076, -0.012), (0.255, 0.072, -0.007), (0.300, 0.068, 0.002)]:
        ln = 0.034 if x in (0.200, 0.255) else 0.024
        for s in (1, -1):
            y = s * (hw - 0.011)
            add_tube(mb, [(x, y, zb + 0.014), (x + 0.004, y, zb - ln)], [0.011, 0.0015], 4, "Dragon_Tooth", tip_end=True)
    for x, hw, zt in [(0.118, 0.066, -0.070), (0.190, 0.060, -0.075), (0.262, 0.052, -0.073)]:
        ln = 0.030 if x == 0.190 else 0.022
        for s in (1, -1):
            y = s * (hw - 0.010)
            add_tube(mb, [(x, y, zt - 0.012), (x + 0.003, y, zt + ln)], [0.010, 0.0015], 4, "Dragon_Tooth", tip_end=True)
    # tongue
    add_tube(mb, [(0.080, 0.0, -0.048), (0.150, 0.012, -0.060), (0.220, -0.010, -0.066), (0.275, 0.0, -0.066)],
             [0.022, 0.024, 0.020, 0.007], 4, "Dragon_Mouth", scale_xy=[(1, 0.5), (1, 0.45), (1, 0.4), (1, 0.4)])
    # ---- chin beard (three small flame locks)
    for j, (x, ln, w) in enumerate([(0.165, 0.150, 0.9), (0.215, 0.170, 1.0), (0.262, 0.130, 0.8)]):
        add_tube(mb, [(x, 0.0, -0.098), (x - 0.035, 0.010, -0.135), (x - 0.085, 0.004, -0.185 - 0.02 * j),
                      (x - 0.135, 0.0, -0.215)],
                 [0.024 * w, 0.034 * w, 0.026 * w, 0.004], 5,
                 ["Dragon_Mane_White", "Dragon_Mane_Cream", "Dragon_Mane_Gold"])

    mb.apply(M_head)
    head = mb.build("Dragon_Head", coll, parent=root)
    head["facing_azimuth_deg"] = math.degrees(math.atan2(fh.y, fh.x))

    # ---- antler horns (two mirrored branched beams)
    mh = MB()
    for s in (1, -1):
        beam = [(0.005, s * 0.055, 0.098), (-0.055, s * 0.090, 0.168), (-0.135, s * 0.112, 0.248),
                (-0.215, s * 0.108, 0.328), (-0.268, s * 0.086, 0.405), (-0.252, s * 0.070, 0.472)]
        add_tube(mh, beam, [0.036, 0.035, 0.030, 0.024, 0.016, 0.003], 5,
                 ["Dragon_Gold", "Dragon_Gold", "Dragon_Gold", "Gold_Bright", "Gold_Bright"])
        add_tube(mh, [(-0.085, s * 0.100, 0.198), (-0.112, s * 0.156, 0.268), (-0.080, s * 0.186, 0.340)],
                 [0.021, 0.016, 0.003], 5, ["Dragon_Gold", "Gold_Bright"])
        add_tube(mh, [(-0.190, s * 0.110, 0.298), (-0.252, s * 0.146, 0.352), (-0.288, s * 0.160, 0.412)],
                 [0.016, 0.012, 0.002], 5, ["Dragon_Gold", "Gold_Bright"])
    mh.apply(M_head)
    horns = mh.build("Dragon_Horns", coll, parent=root)

    # ---- long curved whiskers (one object each)
    whiskers = []
    for s, tag in ((1, "L"), (-1, "R")):
        mw = MB()
        pts = [(0.286, s * 0.056, 0.040), (0.372, s * 0.118, 0.030), (0.462, s * 0.200, 0.052),
               (0.492, s * 0.296, 0.118), (0.436, s * 0.382, 0.212), (0.322, s * 0.436, 0.310),
               (0.180, s * 0.438, 0.388)]
        add_tube(mw, pts, [0.018, 0.018, 0.016, 0.014, 0.012, 0.009, 0.003], 4,
                 ["Dragon_Mane_Cream", "Dragon_Mane_Cream", "Dragon_Mane_White", "Dragon_Mane_White",
                  "Gold_Bright", "Gold_Bright"])
        mw.apply(M_head)
        wo = mw.build(f"Dragon_Whisker_{tag}", coll, parent=root)
        whiskers.append(wo)

    # ---- flowing mane: eight swept-back flame locks
    mm = MB()
    tufts = [
        ((-0.100, 0.000, 0.108), (-0.25, 0.0, 1.0), 0.460, 1.25, 1.00, 0.050),
        ((-0.110, 0.052, 0.098), (-0.20, 0.55, 1.0), 0.420, 1.05, 0.92, 0.047),
        ((-0.110, -0.052, 0.098), (-0.20, -0.55, 1.0), 0.420, 1.05, 0.92, 0.047),
        ((-0.120, 0.096, 0.060), (-0.15, 1.0, 0.45), 0.400, 0.92, 0.88, 0.044),
        ((-0.120, -0.096, 0.060), (-0.15, -1.0, 0.45), 0.400, 0.92, 0.88, 0.044),
        ((-0.125, 0.092, 0.004), (-0.15, 1.0, 0.02), 0.360, 0.82, 0.82, 0.041),
        ((-0.125, -0.092, 0.004), (-0.15, -1.0, 0.02), 0.360, 0.82, 0.82, 0.041),
        ((-0.130, 0.000, -0.048), (-0.15, 0.0, -0.75), 0.330, 0.72, 0.80, 0.040),
    ]
    for p0, od, L, curl, w, r0 in tufts:
        p0 = Vector(p0); od = Vector(od).normalized()
        back = Vector((-1.0, 0.0, 0.0)); up = Vector((0.0, 0.0, 1.0))
        pts = [p0 - od * 0.02,
               p0 + od * 0.15 * L + back * 0.20 * L,
               p0 + od * 0.23 * L * curl + back * 0.46 * L + up * 0.03 * L,
               p0 + od * 0.21 * L * curl + back * 0.74 * L + up * 0.02 * L,
               p0 + od * (0.30 * L * curl + 0.06 * L) + back * 0.96 * L + up * 0.16 * L * curl]
        rad = [r0 * 0.72, r0 * 1.12, r0 * 1.04, r0 * 0.72, 0.004]
        add_tube(mm, pts, rad, 5, ["Dragon_Mane_White", "Dragon_Mane_Cream", "Dragon_Mane_Cream", "Dragon_Mane_Gold"])
    mm.apply(M_head)
    mane = mm.build("Dragon_Mane", coll, parent=root)
    mane["tuft_count"] = len(tufts)
    return head, horns, whiskers, mane, M_head


def polar(az_deg, r, z):
    return Vector((r * math.cos(RAD(az_deg)), r * math.sin(RAD(az_deg)), z))


def smooth_path(ctrl, n):
    """Catmull-Rom resample of control points to n stations."""
    pts = [Vector(p) for p in ctrl]
    segs = len(pts) - 1
    out = []
    for i in range(n):
        u = i / (n - 1) * segs
        k = min(int(u), segs - 1)
        t = u - k
        p0, p1, p2, p3 = pts[max(0, k - 1)], pts[k], pts[k + 1], pts[min(segs, k + 2)]
        out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * (t * t)
                          + (-p0 + 3 * p1 - 3 * p2 + p3) * (t * t * t)))
    return out


def interp_list(vals, n):
    segs = len(vals) - 1
    out = []
    for i in range(n):
        u = i / (n - 1) * segs
        k = min(int(u), segs - 1)
        t = u - k
        out.append(vals[k] * (1 - t) + vals[k + 1] * t)
    return out


def build_pearl(coll, root):
    r = PEARL_R
    mb = MB()
    add_blob(mb, (0, 0, 0), (r, r, r), "Pearl_Glow", subdiv=2)
    core = mb.build("Pearl_Core", coll, parent=root, location=PEARL_C)
    core["radius_m"] = r

    mh = MB()

    def ring_tube(axis, R, rad, segs, sides, mat, phase=0.0):
        axis = Vector(axis).normalized()
        u, v = basis_perp(axis)
        centres = [u * (R * math.cos(phase + TAU * i / segs)) + v * (R * math.sin(phase + TAU * i / segs))
                   for i in range(segs)]
        secs = []
        for i, c in enumerate(centres):
            t = (centres[(i + 1) % segs] - centres[(i - 1) % segs]).normalized()
            radial = c.normalized()
            sec = []
            for k in range(sides):
                b = TAU * k / sides
                sec.append(mh.add(c + radial * (rad * math.cos(b)) + axis * (rad * math.sin(b))))
            secs.append(sec)
        for i in range(segs):
            a, b = secs[i], secs[(i + 1) % segs]
            for k in range(sides):
                k2 = (k + 1) % sides
                mh.face((a[k], a[k2], b[k2], b[k]), mat)

    hdir = Vector((math.cos(RAD(HERO_AZ_DEG)), math.sin(RAD(HERO_AZ_DEG)), 0.0))
    hperp = Vector((-hdir.y, hdir.x, 0.0))
    ring_tube(hdir, 0.132, 0.008, 12, 3, "Pearl_Halo")
    ring_tube(hperp, 0.132, 0.008, 12, 3, "Pearl_Halo", phase=0.26)
    for d in (Vector((1, 0, 0)), Vector((-1, 0, 0)), Vector((0, 1, 0)), Vector((0, -1, 0)),
              Vector((0, 0, 1)), Vector((0, 0, -1)), Vector((0.707, 0.707, 0)), Vector((-0.707, -0.707, 0))):
        add_tube(mh, [d * 0.128, d * 0.158, d * 0.180], [0.004, 0.011, 0.002], 4,
                 ["Pearl_Halo", "Pearl_Halo"], tip_end=True)
    halo = mh.build("Pearl_Halo", coll, parent=root, location=PEARL_C)
    halo["pulse_role"] = "halo_scale"
    return core, halo


def add_claws_fan(mb, paw, forward, lengths=(0.86, 0.95, 1.06, 0.95, 0.86)):
    up = Vector((0, 0, 1))
    f = Vector((forward.x, forward.y, 0.0)).normalized()
    rside = f.cross(up).normalized()
    for ang, L in zip((-64.0, -33.0, 0.0, 33.0, 64.0), lengths):
        a = RAD(ang)
        d = (f * math.cos(a) + rside * math.sin(a)).normalized()
        pts = [paw + d * 0.018 + up * 0.014,
               paw + d * (0.070 * L) + up * 0.006,
               paw + d * (0.112 * L) - up * 0.034,
               paw + d * (0.130 * L) - up * 0.082,
               paw + d * (0.122 * L) - up * 0.116]
        add_tube(mb, pts, [0.027, 0.024, 0.019, 0.013, 0.002], 5,
                 ["Dragon_Gold", "Dragon_Gold", "Dragon_Claw_Tip", "Dragon_Claw_Tip"], tip_end=True)


def build_legs(coll, root):
    legs = []
    # ---- upper front leg that cradles the pearl
    attach = helix_point(0.972)[0]
    C = PEARL_C
    W0 = Vector((0.420, 0.200, 1.650))
    a = (C - W0).normalized()
    palm = C - a * 0.105
    wrist = C - a * 0.185
    elbow = Vector((0.495, 0.030, 1.648))
    ctrl = [attach, Vector((0.425, -0.070, 1.690)), elbow, wrist, palm - a * 0.018]
    mb = MB()
    pts = smooth_path(ctrl, 9)
    rs = interp_list([0.060, 0.058, 0.054, 0.047, 0.041], 9)
    mats = ["Dragon_Azure_Light"] + ["Dragon_Azure"] * 7
    add_tube(mb, pts, rs, 6, mats)
    add_blob(mb, attach, (0.070, 0.070, 0.070), "Dragon_Cyan", subdiv=1)
    add_blob(mb, elbow, (0.056, 0.056, 0.056), "Dragon_Cyan", subdiv=1)
    add_blob(mb, wrist, (0.047, 0.047, 0.047), "Dragon_Azure", subdiv=1)
    # cupped palm pad cradling the back of the pearl
    add_tube(mb, [palm - a * 0.066, palm - a * 0.028, palm + a * 0.012], [0.050, 0.086, 0.112], 8,
             ["Dragon_Azure", "Dragon_Cyan"])
    u = a.cross(Vector((0, 0, 1))).normalized()
    v = a.cross(u).normalized()
    pr = PEARL_R
    for i in range(5):
        psi = RAD(90.0 + 72.0 * i) + 0.22
        e = u * math.cos(psi) + v * math.sin(psi)
        cpts = [C + e * (pr + 0.012) - a * (pr * 0.80),
                C + e * (pr + 0.030) - a * (pr * 0.30),
                C + e * (pr + 0.030) + a * (pr * 0.24),
                C + e * (pr + 0.028) + a * (pr * 0.74),
                C + e * (pr * 0.82) + a * (pr * 0.95)]
        add_tube(mb, cpts, [0.026, 0.023, 0.019, 0.014, 0.002], 5,
                 ["Dragon_Gold", "Dragon_Gold", "Dragon_Claw_Tip", "Dragon_Claw_Tip"], tip_end=True)
    fl = mb.build("Dragon_Leg_FL", coll, parent=root)
    fl["claw_count"] = 5
    fl["grip"] = True
    legs.append(fl)

    # ---- remaining three legs: upper (FR) and two lower (HL, HR)
    specs = [
        ("Dragon_Leg_FR", 0.790, [polar(128.0, 0.500, 1.475), polar(120.0, 0.545, 1.385), polar(118.0, 0.560, 1.310)], polar(118.0, 0.560, 1.310)),
        ("Dragon_Leg_HL", 0.190, [polar(-24.0, 0.485, 0.570), polar(-16.0, 0.520, 0.455), polar(-16.0, 0.520, 0.380)], polar(-16.0, 0.520, 0.380)),
        ("Dragon_Leg_HR", 0.335, [polar(100.0, 0.500, 0.760), polar(88.0, 0.540, 0.505), polar(88.0, 0.535, 0.380)], polar(88.0, 0.535, 0.380)),
    ]
    for name, t_att, mid, paw in specs:
        A = helix_point(t_att)[0]
        outward = Vector((paw.x - A.x, paw.y - A.y, 0.0)).normalized()
        ctrl = [A, A + outward * 0.07 + Vector((0, 0, 0.022))] + mid
        mb = MB()
        pts = smooth_path(ctrl, 8)
        rs = interp_list([0.058, 0.056, 0.050, 0.044, 0.040], 8)
        add_tube(mb, pts, rs, 6, ["Dragon_Azure_Light"] + ["Dragon_Azure"] * 6)
        add_blob(mb, A, (0.068, 0.068, 0.068), "Dragon_Cyan", subdiv=1)
        add_blob(mb, Vector(mid[0]), (0.054, 0.054, 0.054), "Dragon_Azure", subdiv=1)
        add_blob(mb, Vector(mid[1]), (0.045, 0.045, 0.045), "Dragon_Azure", subdiv=1)
        add_blob(mb, paw, (0.054, 0.054, 0.046), "Dragon_Cyan", subdiv=1)
        add_claws_fan(mb, paw, Vector((paw.x, paw.y, 0.0)))
        leg = mb.build(name, coll, parent=root)
        leg["claw_count"] = 5
        leg["grip"] = False
        legs.append(leg)
    print("  legs:", [(o.name, len(o.data.polygons)) for o in legs])
    return legs


# ===========================================================================
# 4. Four bronze incense burners with ember beds (and particle smoke emitters)
# ===========================================================================
BURNER_ANGLES = [0.0, 90.0, 180.0, 270.0]
BURNER_BOWL = [(0.050, 0.095), (0.100, 0.118), (0.136, 0.158), (0.152, 0.196),
               (0.146, 0.212), (0.130, 0.218), (0.120, 0.204), (0.112, 0.192)]
BURNER_BED_Z = 0.192
SMOKE_PROTO_R = 0.46


def build_burners(coll, root):
    burners = []
    rng = random.Random(770)
    for k, phi in enumerate(BURNER_ANGLES):
        mb = MB()
        # tripod legs
        for la in (90.0, 210.0, 330.0):
            d = Vector((math.cos(RAD(la)), math.sin(RAD(la)), 0.0))
            pts = [d * 0.104 + Vector((0, 0, 0.150)), d * 0.150 + Vector((0, 0, 0.106)),
                   d * 0.170 + Vector((0, 0, 0.048)), d * 0.150 + Vector((0, 0, 0.014))]
            add_tube(mb, pts, [0.030, 0.027, 0.021, 0.024], 5,
                     ["Bronze_Dark", "Bronze_Mid", "Bronze_Mid"])
            add_blob(mb, d * 0.150 + Vector((0, 0, 0.018)), (0.030, 0.030, 0.022), "Bronze_Bright", subdiv=1)
        # bowl lathe with hollow ember bed
        add_lathe(mb, BURNER_BOWL, 12,
                  ["Bronze_Dark", "Bronze_Mid", "Bronze_Mid", "Bronze_Bright", "Bronze_Patina",
                   "Bronze_Bright", "Bronze_Dark"],
                  cap_mats=("Bronze_Dark", "Ember_Glow"))
        # rim studs
        for j in range(8):
            a = TAU * (j + 0.5) / 8.0
            add_gem(mb, (0.147 * math.cos(a), 0.147 * math.sin(a), 0.212), (0.016, 0.016, 0.018),
                    "Gold_Bright", rot_z=a)
        # two upright loop handles on the tangent axis
        for s in (1, -1):
            pts = [(0.0, s * 0.105, 0.190), (0.0, s * 0.150, 0.212), (0.0, s * 0.172, 0.256),
                   (0.0, s * 0.162, 0.312), (0.0, s * 0.118, 0.330), (0.0, s * 0.074, 0.300)]
            add_tube(mb, pts, [0.021, 0.020, 0.021, 0.022, 0.024, 0.026], 5,
                     ["Bronze_Mid", "Bronze_Bright", "Bronze_Bright", "Bronze_Bright", "Bronze_Mid"])
        # glowing ember lumps and dark coals on the bed
        for j in range(9):
            if j == 0:
                pos, rad = (0.0, 0.0, 0.196), (0.050, 0.046, 0.024)
            else:
                a = TAU * j / 8.0 + rng.uniform(-0.25, 0.25)
                rr = rng.uniform(0.040, 0.078)
                pos = (rr * math.cos(a), rr * math.sin(a), 0.196)
                rad = (rng.uniform(0.018, 0.032), rng.uniform(0.018, 0.030), rng.uniform(0.014, 0.026))
            add_gem(mb, pos, rad, "Ember_Glow" if j % 2 == 0 else ("Ember_Deep" if j % 4 == 1 else "Coal_Dark"),
                    rot_z=rng.uniform(0, TAU))
        xy = polar(phi, BURNER_RING_R, BASE_TOP_Z)
        obj = mb.build(f"Burner_{k + 1:02d}", coll, parent=root, location=xy, rot_z=RAD(phi))
        obj["ember_bed_local_z"] = BURNER_BED_Z
        burners.append({"obj": obj, "xy": (xy.x, xy.y), "phi": phi,
                        "bed_world": Vector((xy.x, xy.y, BASE_TOP_Z + BURNER_BED_Z))})
    print("  burners at", [tuple(round(v, 3) for v in b["bed_world"]) for b in burners])
    return burners


# ===========================================================================
# 5. 50 gold yuanbao ingots scattered by a live Geometry Nodes modifier
# ===========================================================================
INGOT_OUTER_R = 0.830          # octagon circumradius of the scatter domain
INGOT_INNER_R = 0.325          # pillar keep-out disc radius
INGOT_BURNER_HOLE = 0.300      # burner keep-out disc radius around each censer axis
INGOT_SPACING = 0.097


def build_yuanbao(proto_coll):
    mb = MB()
    xs = [-0.062, -0.040, 0.0, 0.040, 0.062]
    hw = [0.011, 0.028, 0.034, 0.028, 0.011]
    zb = [0.040, 0.017, 0.007, 0.017, 0.040]
    zt = [0.060, 0.043, 0.036, 0.043, 0.060]
    stations = []
    for x, w, a, b in zip(xs, hw, zb, zt):
        h = b - a
        prof = [(-0.55 * w, a), (0.55 * w, a), (w, a + 0.30 * h), (w * 0.62, b),
                (-w * 0.62, b), (-w, a + 0.30 * h)]
        stations.append([mb.add((x, y, z)) for (y, z) in prof])

    def hull_mat(k, c):
        return "Gold_Ingot" if k in (2, 3, 4) else "Gold_Ingot_Deep"

    for i in range(len(xs) - 1):
        connect_rings(mb, stations[i], stations[i + 1], hull_mat)
    mb.face(tuple(reversed(stations[0])), "Gold_Ingot_Deep")
    mb.face(tuple(stations[-1]), "Gold_Ingot")
    add_lathe(mb, [(0.044, 0.024), (0.040, 0.042), (0.028, 0.055), (0.013, 0.062)], 6,
              ["Gold_Ingot", "Gold_Ingot", "Gold_Ingot"], cap_mats=("Gold_Ingot_Deep", "Gold_Ingot"),
              sx=1.0, sy=0.78)
    obj = mb.build("Gold_Yuanbao", proto_coll, recalc=True, quiet=True)
    return obj


def octagon_radius(a, R):
    """Boundary radius of an octagon (vertices on the axes) at polar angle a."""
    step = RAD(45.0)
    rel = (a + step * 0.5) % step - step * 0.5
    return R * math.cos(step * 0.5) / math.cos(rel)


def build_ingot_scatter(coll, root, proto_coll, burners):
    nseg = 56
    z = BASE_TOP_Z
    verts, faces = [], []
    for j in range(nseg):
        a = TAU * j / nseg
        verts.append((INGOT_INNER_R * math.cos(a), INGOT_INNER_R * math.sin(a), z))
        ro = octagon_radius(a, INGOT_OUTER_R)
        verts.append((ro * math.cos(a), ro * math.sin(a), z))
    cent = [(b["xy"][0], b["xy"][1]) for b in burners]
    for j in range(nseg):
        j2 = (j + 1) % nseg
        quad = [(2 * j, 2 * j2, 2 * j2 + 1), (2 * j, 2 * j2 + 1, 2 * j + 1)]
        for tri in quad:
            cx = sum(verts[i][0] for i in tri) / 3.0
            cy = sum(verts[i][1] for i in tri) / 3.0
            if min((cx - bx) ** 2 + (cy - by) ** 2 for bx, by in cent) < INGOT_BURNER_HOLE ** 2:
                continue
            if math.hypot(cx, cy) < INGOT_INNER_R - 1e-6:
                continue
            faces.append(tri)
    me = bpy.data.meshes.new("Gold_Ingots")
    me.from_pydata(verts, [], faces)
    me.materials.append(MAT["Scatter_Guide"])
    me.update()
    obj = bpy.data.objects.new("Gold_Ingots", me)
    coll.objects.link(obj)
    obj.parent = root
    area = 0.0
    for f in faces:
        a, b, c = (Vector(verts[i]) for i in f)
        area += (b - a).cross(c - a).length * 0.5
    print(f"  ingot domain: {len(faces)} tris, {len(verts)} verts, area {area:.3f} m2")

    g = bpy.data.node_groups.new("GN Ingot Scatter", "GeometryNodeTree")
    itf = g.interface
    itf.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s_den = itf.new_socket("Density", in_out="INPUT", socket_type="NodeSocketFloat")
    s_den.default_value = 1.0
    s_den.min_value = 0.0
    s_den.description = "Poisson density factor (1.0 fills the deck at the chosen spacing before capping at Count)"
    s_sp = itf.new_socket("Spacing", in_out="INPUT", socket_type="NodeSocketFloat")
    s_sp.default_value = INGOT_SPACING
    s_sp.min_value = 0.02
    s_sp.description = "Minimum distance between ingot origins in metres (Poisson disc spacing)"
    s_seed = itf.new_socket("Seed", in_out="INPUT", socket_type="NodeSocketInt")
    s_seed.default_value = INGOT_SEED
    s_seed.description = "Fixed random seed for the point set, ingot yaw and ingot scale"
    s_cnt = itf.new_socket("Count", in_out="INPUT", socket_type="NodeSocketInt")
    s_cnt.default_value = INGOT_COUNT
    s_cnt.min_value = 0
    s_cnt.description = "Number of ingots instanced (first Count points of the seeded Poisson set)"
    itf.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    N, L = g.nodes, g.links
    gi = N.new("NodeGroupInput"); gi.location = (-1500, 200)
    go = N.new("NodeGroupOutput"); go.location = (1400, 200)

    dp = N.new("GeometryNodeDistributePointsOnFaces"); dp.location = (-1150, 320)
    dp.label = "Poisson Scatter on Jade Deck"
    dp.distribute_method = "POISSON"
    L.new(gi.outputs["Geometry"], dp.inputs["Mesh"])
    L.new(gi.outputs["Spacing"], dp.inputs["Distance Min"])
    dp.inputs["Density Max"].default_value = 400.0
    L.new(gi.outputs["Density"], dp.inputs["Density Factor"])
    L.new(gi.outputs["Seed"], dp.inputs["Seed"])

    idx = N.new("GeometryNodeInputIndex"); idx.location = (-1150, -80)

    def math_node(op, a_sock, b_sock, loc, label=None):
        n = N.new("ShaderNodeMath"); n.operation = op; n.location = loc
        if label:
            n.label = label
        L.new(a_sock, n.inputs[0]); L.new(b_sock, n.inputs[1])
        return n.outputs[0]

    def int_add(k, loc):
        n = N.new("FunctionNodeIntegerMath"); n.operation = "ADD"; n.location = loc
        L.new(gi.outputs["Seed"], n.inputs[0]); n.inputs[1].default_value = k
        return n.outputs[0]

    def rnd(lo, hi, seed_off, loc, label):
        r = N.new("FunctionNodeRandomValue"); r.data_type = "FLOAT"; r.location = loc; r.label = label
        r.inputs["Min"].default_value = lo
        r.inputs["Max"].default_value = hi
        L.new(idx.outputs[0], r.inputs["ID"])
        L.new(int_add(seed_off, (loc[0] - 60, loc[1] - 160)), r.inputs["Seed"])
        return r

    r_yaw = rnd(0.0, TAU, 13, (-820, -80), "Ingot Yaw")
    r_scl = rnd(0.94, 1.14, 29, (-820, -340), "Ingot Scale")

    comb_r = N.new("ShaderNodeCombineXYZ"); comb_r.location = (-520, 40)
    comb_r.inputs["X"].default_value = 0.0
    comb_r.inputs["Y"].default_value = 0.0
    L.new(r_yaw.outputs["Value"], comb_r.inputs["Z"])
    e2r = N.new("FunctionNodeEulerToRotation"); e2r.location = (-300, 40)
    L.new(comb_r.outputs[0], e2r.inputs["Euler"])

    comb_s = N.new("ShaderNodeCombineXYZ"); comb_s.location = (-520, -320)
    for ax in ("X", "Y", "Z"):
        L.new(r_scl.outputs["Value"], comb_s.inputs[ax])

    cmp_cnt = N.new("FunctionNodeCompare"); cmp_cnt.location = (-520, -600)
    cmp_cnt.data_type = "INT"; cmp_cnt.operation = "LESS_THAN"; cmp_cnt.label = "First Count Points"
    L.new(idx.outputs[0], cmp_cnt.inputs["A"])
    L.new(gi.outputs["Count"], cmp_cnt.inputs["B"])

    cinfo = N.new("GeometryNodeCollectionInfo"); cinfo.location = (-300, 360)
    cinfo.transform_space = "ORIGINAL"
    cinfo.inputs["Collection"].default_value = proto_coll
    cinfo.inputs["Separate Children"].default_value = True
    cinfo.inputs["Reset Children"].default_value = True

    inst = N.new("GeometryNodeInstanceOnPoints"); inst.location = (120, 220)
    inst.label = "Instance Yuanbao"
    inst.inputs["Pick Instance"].default_value = True
    L.new(dp.outputs["Points"], inst.inputs["Points"])
    L.new(cmp_cnt.outputs["Result"], inst.inputs["Selection"])
    L.new(cinfo.outputs["Instances"], inst.inputs["Instance"])
    L.new(e2r.outputs["Rotation"], inst.inputs["Rotation"])
    L.new(comb_s.outputs[0], inst.inputs["Scale"])
    L.new(inst.outputs["Instances"], go.inputs["Geometry"])

    mod = obj.modifiers.new("Ingot Scatter (GN)", "NODES")
    mod.node_group = g
    for key in ("Density", "Spacing", "Seed", "Count"):
        ident = itf.items_tree[key].identifier
        print(f"  GN ingot input {key} = {mod.properties.inputs[ident]['value']}")
    return obj, g


# ===========================================================================
# 6. Wispy incense smoke: particle systems instancing soft low-poly puffs
# ===========================================================================
SMOKE_PS = dict(count=80, frame_start=-84.0, frame_end=136.0, lifetime=64.0, lifetime_random=0.28,
                normal_factor=0.13, factor_random=0.04, align=(0.032, 0.0, 0.115),
                brownian=0.07, drag=0.2, particle_size=0.17, size_random=0.5)


def build_smoke_protos():
    """Puff prototypes in an unlinked collection (particle instances only)."""
    coll = bpy.data.collections.new("Smoke_Protos")
    rng = random.Random(9001)
    specs = [("Smoke_Puff_A", (0.46, 0.42, 0.38), "Smoke_Wisp", 0.16, 1),
             ("Smoke_Puff_B", (0.34, 0.38, 0.62), "Smoke_Wisp_Dense", 0.18, 1),
             ("Smoke_Wisp_C", (0.27, 0.30, 0.74), "Smoke_Wisp", 0.13, 2)]
    proto_tris = {}
    for name, radii, mat, jit, sub in specs:
        mb = MB()
        add_blob(mb, (0, 0, 0), radii, mat, subdiv=sub, rng=rng, jitter=jit)
        obj = mb.build(name, coll, recalc=True, quiet=True)
        for poly in obj.data.polygons:
            poly.use_smooth = True          # smooth normals let the soft shader fade across facets
        proto_tris[name] = len(obj.data.polygons)
    print("  smoke prototypes:", proto_tris)
    return coll, proto_tris


def build_smoke(coll, root, burners):
    proto_coll, proto_tris = build_smoke_protos()
    emitters = []
    for k, b in enumerate(burners):
        mb = MB()
        r = 0.040
        ring = [mb.add((r * math.cos(TAU * j / 8.0), r * math.sin(TAU * j / 8.0), 0.0)) for j in range(8)]
        mb.face(tuple(ring), "Scatter_Guide")      # counter-clockwise -> +Z emit normal
        em = mb.build(f"Smoke_Emitter_{k + 1:02d}", coll, parent=root,
                      location=(b["xy"][0], b["xy"][1], BASE_TOP_Z + 0.206), recalc=False, quiet=True)
        ps = bpy.data.particles.new(f"Smoke_PS_{k + 1:02d}")
        ps.type = "EMITTER"
        ps.count = SMOKE_PS["count"]
        ps.frame_start = SMOKE_PS["frame_start"]
        ps.frame_end = SMOKE_PS["frame_end"]
        ps.lifetime = SMOKE_PS["lifetime"]
        ps.lifetime_random = SMOKE_PS["lifetime_random"]
        ps.emit_from = "FACE"
        ps.distribution = "RAND"
        ps.use_emit_random = True
        ps.physics_type = "NEWTON"
        ps.normal_factor = SMOKE_PS["normal_factor"]
        ps.factor_random = SMOKE_PS["factor_random"]
        ps.object_align_factor = SMOKE_PS["align"]
        ps.brownian_factor = SMOKE_PS["brownian"]
        ps.drag_factor = SMOKE_PS["drag"]
        ps.effector_weights.gravity = 0.0
        ps.render_type = "COLLECTION"
        ps.instance_collection = proto_coll
        ps.use_collection_pick_random = True
        ps.particle_size = SMOKE_PS["particle_size"]
        ps.size_random = SMOKE_PS["size_random"]
        ps.use_rotations = True
        ps.rotation_mode = "GLOB_Z"
        ps.phase_factor = 0.0
        ps.phase_factor_random = 2.0
        ps.rotation_factor_random = 0.6
        pmod = em.modifiers.new("Smoke", "PARTICLE_SYSTEM")
        pss = em.particle_systems[0]
        pss.settings = ps
        pss.seed = 11 + k * 7
        # Point cache must start at the pre-roll frame (ps.frame_start) before the
        # first bake; the modifier stays disabled until the bake so no evaluation
        # collapses the cache range to frame 1.
        pss.point_cache.frame_start = int(SMOKE_PS["frame_start"])
        pss.point_cache.frame_end = int(SMOKE_PS["frame_end"])
        pmod.show_viewport = False
        pmod.show_render = False
        em.show_instancer_for_render = False
        em.show_instancer_for_viewport = False
        em["smoke_role"] = "emitter"
        emitters.append(em)
    return emitters, proto_coll, proto_tris


def collect_smoke_instances(dg, emitters):
    """Realised particle instances at the current frame: (emitter, prototype mesh, world matrix)."""
    rows = []
    for em in emitters:
        ev = em.evaluated_get(dg)
        psys = ev.particle_systems[0]
        coll = psys.settings.instance_collection
        protos = sorted((o for o in coll.objects if o.type == "MESH"), key=lambda o: o.name)
        alive = [p for p in psys.particles if p.alive_state == "ALIVE"]
        for i, p in enumerate(alive):
            if not protos:
                continue
            proto = protos[i % len(protos)]
            M = (Matrix.Translation(p.location) @ p.rotation.to_matrix().to_4x4()
                 @ Matrix.Diagonal((p.size, p.size, p.size, 1.0)))
            rows.append((em.name, proto.data, M))
    return rows


def alive_smoke_counts(dg, emitters):
    out = {}
    for em in emitters:
        ev = em.evaluated_get(dg)
        out[em.name] = sum(1 for p in ev.particle_systems[0].particles if p.alive_state == "ALIVE")
    return out


# ===========================================================================
# 7. Studio: night indigo/teal backdrop, lights, cameras
# ===========================================================================
def hero_vector(az_deg=HERO_AZ_DEG, el_deg=HERO_EL_DEG):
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
    cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    cam_obj.data.sensor_fit = "AUTO"
    cam_obj["fit_width"] = width
    cam_obj["fit_height"] = height
    cam_obj["fit_margin"] = margin
    print(f"  {cam_obj.name} ortho fit: content {width:.3f} x {height:.3f} m, ortho_scale "
          f"{cam_obj.data.ortho_scale:.4f}, margin {margin}")
    return (minx, maxx, miny, maxy)


def build_backdrop_material():
    mat = bpy.data.materials.new("Studio_Night_Backdrop")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (1100, 0)
    emit = N.new("ShaderNodeEmission"); emit.location = (860, 0)
    emit.inputs["Strength"].default_value = 1.0
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1650, 100)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-1450, 100)
    L.new(tc.outputs["Generated"], sep.inputs[0])

    def math(op, a, b, loc, label=None, clamp=False):
        n = N.new("ShaderNodeMath"); n.operation = op; n.location = loc
        if label:
            n.label = label
        n.use_clamp = clamp
        for idx, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[idx].default_value = float(v)
            else:
                L.new(v, n.inputs[idx])
        return n.outputs[0]

    W, H = 64.0, 40.0
    um = math("MULTIPLY", math("SUBTRACT", sep.outputs["X"], 0.5, (-1260, 240)), W, (-1080, 240))
    vm = math("MULTIPLY", math("SUBTRACT", sep.outputs["Y"], 0.5, (-1260, 40)), H, (-1080, 40))
    # vertical night ramp over the central 4.9 m window
    vnorm = math("ADD", math("MULTIPLY", vm, 1.0 / 4.9, (-900, 40)), 0.5, (-740, 40), clamp=True)
    vramp = N.new("ShaderNodeValToRGB"); vramp.location = (-520, 200)
    vramp.label = "Night Indigo to Teal Ramp"
    vramp.color_ramp.interpolation = "EASE"
    stops = [(0.00, "#01040A"), (0.14, "#030A16"), (0.30, "#06172A"), (0.44, "#0A2A3F"),
             (0.55, "#0D3A4E"), (0.64, "#0E3B50"), (0.76, "#0B2742"), (0.88, "#07162E"),
             (1.00, "#02060F")]
    cr = vramp.color_ramp
    cr.elements[0].position = stops[0][0]; cr.elements[0].color = lin(stops[0][1])
    cr.elements[1].position = stops[-1][0]; cr.elements[1].color = lin(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = cr.elements.new(pos); el.color = lin(hx)
    L.new(vnorm, vramp.inputs["Fac"])
    # radial teal halo behind the dragon
    dx = math("MULTIPLY", um, 0.86, (-900, -260))
    dy = math("ADD", vm, 0.16, (-900, -440))
    r = math("SQRT", math("ADD", math("MULTIPLY", dx, dx, (-720, -260)), math("MULTIPLY", dy, dy, (-720, -440)), (-540, -340)), None, (-380, -340))
    gramp = N.new("ShaderNodeValToRGB"); gramp.location = (-200, -340)
    gramp.label = "Teal Halo Falloff"
    gramp.color_ramp.interpolation = "EASE"
    gramp.color_ramp.elements[0].position = 0.10
    gramp.color_ramp.elements[0].color = (1, 1, 1, 1)
    gramp.color_ramp.elements[1].position = 0.52
    gramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    L.new(math("MULTIPLY", r, 1.0 / 2.9, (-290, -340)), gramp.inputs["Fac"])
    gfac = math("MULTIPLY", gramp.outputs["Color"], 0.62, (40, -340), clamp=True)
    mix = N.new("ShaderNodeMixRGB"); mix.blend_type = "MIX"; mix.location = (300, 60)
    mix.label = "Mix Teal Halo into Night Ramp"
    L.new(gfac, mix.inputs["Fac"])
    L.new(vramp.outputs["Color"], mix.inputs["Color1"])
    mix.inputs["Color2"].default_value = (0.030, 0.235, 0.300, 1.0)
    # fade everything outside the central 8.5 m window to deep navy so the plane edges dissolve
    ax = math("ABSOLUTE", um, None, (-740, -640))
    ay = math("ABSOLUTE", vm, None, (-740, -800))
    mx = math("MULTIPLY", ax, 1.0 / 4.6, (-540, -640))
    my = math("MULTIPLY", ay, 1.0 / 4.6, (-540, -800))
    mxx = math("MULTIPLY", mx, mx, (-360, -640)); myy = math("MULTIPLY", my, my, (-360, -800))
    fade = N.new("ShaderNodeMapRange"); fade.location = (-160, -720); fade.interpolation_type = "SMOOTHSTEP"
    fade.inputs["From Min"].default_value = 0.62; fade.inputs["From Max"].default_value = 1.15
    fade.inputs["To Min"].default_value = 0.0; fade.inputs["To Max"].default_value = 1.0
    L.new(math("ADD", mxx, myy, (-180, -720)), fade.inputs["Value"])
    fade_mix = N.new("ShaderNodeMixRGB"); fade_mix.blend_type = "MIX"; fade_mix.location = (560, 40)
    fade_mix.label = "Edge Fade to Deep Navy"
    L.new(fade.outputs["Result"], fade_mix.inputs["Fac"])
    L.new(mix.outputs["Color"], fade_mix.inputs["Color1"])
    fade_mix.inputs["Color2"].default_value = (0.003, 0.008, 0.022, 1.0)
    L.new(fade_mix.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def setup_studio(scene, studio, burners, pearl_c, core, halo):
    world = bpy.data.worlds.new("AzureDragonPillar_NightWorld")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.012, 0.030, 0.060, 1.0)
    bg.inputs["Strength"].default_value = 0.42

    hd = hero_vector()
    h = Vector((math.cos(RAD(HERO_AZ_DEG)), math.sin(RAD(HERO_AZ_DEG)), 0.0))
    s = Vector((h.y, -h.x, 0.0))
    cam_rot = hd.to_track_quat("Z", "Y").to_matrix()
    right, up, normal = cam_rot @ Vector((1, 0, 0)), cam_rot @ Vector((0, 1, 0)), cam_rot @ Vector((0, 0, 1))
    W, H = 64.0, 40.0
    me = bpy.data.meshes.new("Studio_Backdrop")
    me.from_pydata([(-W / 2, -H / 2, 0), (W / 2, -H / 2, 0), (W / 2, H / 2, 0), (-W / 2, H / 2, 0)],
                   [], [(0, 1, 2, 3)])
    me.materials.append(build_backdrop_material())
    me.update()
    bd = bpy.data.objects.new("Studio_Backdrop", me)
    studio.objects.link(bd)
    M = Matrix(((right.x, up.x, normal.x, 0.0), (right.y, up.y, normal.y, 0.0),
                (right.z, up.z, normal.z, 0.0), (0.0, 0.0, 0.0, 1.0)))
    center = Vector((0.0, 0.0, 1.02)) - hd * 18.0
    bd.matrix_world = Matrix.Translation(center) @ M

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
        return obj

    add_area("Light_Key", h * 3.4 + s * 2.1 + Vector((0, 0, 3.5)), (0.0, 0.0, 1.05), 430.0, "#FFF1DE", 3.2, "key")
    add_area("Light_Fill", h * 2.7 - s * 2.9 + Vector((0, 0, 1.9)), (0.0, 0.0, 0.95), 115.0, "#8FB9FF", 4.0, "cool_fill")
    add_area("Light_Rim_Teal", -h * 2.5 + s * 1.9 + Vector((0, 0, 3.1)), (0.05, 0.0, 1.25), 500.0, "#4FD0EC", 2.2, "teal_rim")
    add_area("Light_Rim_Warm", -h * 2.3 - s * 2.1 + Vector((0, 0, 1.7)), (0.0, 0.0, 0.9), 125.0, "#FFB36A", 2.0, "warm_rim")

    for k, b in enumerate(burners):
        data = bpy.data.lights.new(f"Light_Burner_{k + 1:02d}", "POINT")
        data.energy = 5.0
        data.color = lin("#FF8C3C")[:3]
        data.shadow_soft_size = 0.035
        obj = bpy.data.objects.new(f"Light_Burner_{k + 1:02d}", data)
        studio.objects.link(obj)
        obj.location = b["bed_world"] + Vector((0, 0, 0.075))
        obj["role"] = "ember_point"

    pdata = bpy.data.lights.new("Light_Pearl", "POINT")
    pdata.energy = 21.0
    pdata.color = lin("#FFC46A")[:3]
    pdata.shadow_soft_size = 0.06
    pl = bpy.data.objects.new("Light_Pearl", pdata)
    studio.objects.link(pl)
    pl.location = pearl_c + h * 0.085 + Vector((0, 0, 0.02))
    pl["role"] = "pearl_keyed_point"
    pl["pulse_role"] = "pearl_light_energy"
    return pl


def collect_diorama_points(scene, diorama, emitters, proto_coll):
    """Evaluated diorama points for camera fitting (particle modifiers are off here)."""
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    pts = []
    for obj in diorama.all_objects:
        if obj.name.startswith("Smoke_Emitter_"):
            # stand-in plume bounds: particle instances are not evaluated before the bake
            base = obj.matrix_world.translation
            for dx in (-0.20, 0.34):
                for dy in (-0.20, 0.20):
                    for dz in (-0.02, 0.66):
                        pts.append(base + Vector((dx, dy, dz)))
            continue
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        if obj.name == "Gold_Ingots":
            for inst in dg.object_instances:
                if inst.is_instance and inst.parent is not None and inst.parent.original.name == "Gold_Ingots":
                    for v in inst.object.data.vertices:
                        pts.append(inst.matrix_world @ v.co)
            continue
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            pts.append(mw @ v.co)
        ev.to_mesh_clear()
    return pts


def setup_cameras(scene, studio, diorama, emitters, proto_coll):
    pts = collect_diorama_points(scene, diorama, emitters, proto_coll)
    hd = hero_vector()
    cam_data = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cam_data)
    studio.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    fit_ortho_camera(cam, hd, pts, aspect=1600.0 / 1000.0, margin=1.10)
    cam["res_x"] = 1600
    cam["res_y"] = 1000
    cam["exposure"] = -0.10

    def persp(name, lens, target, dirv, dist, res_x, res_y, exposure, label):
        cd = bpy.data.cameras.new(name)
        co = bpy.data.objects.new(name, cd)
        studio.objects.link(co)
        cd.lens = lens
        cd.sensor_width = 36.0
        cd.clip_start = 0.05
        cd.clip_end = 100.0
        d = Vector(dirv).normalized()
        co.location = Vector(target) + d * dist
        look_at(co, target)
        co["res_x"] = res_x
        co["res_y"] = res_y
        co["exposure"] = exposure
        co["label"] = label
        return co

    persp("Cam_Detail", 56.0, (0.50, 0.27, 1.885), (math.cos(RAD(20.0)) * math.cos(RAD(58.0)),
          math.cos(RAD(20.0)) * math.sin(RAD(58.0)), math.sin(RAD(20.0))), 2.68, 1500, 1000, -0.02, "dragon head, pearl and gripping claw")
    persp("Cam_Low", 44.0, (0.33, 0.30, 0.43), (math.cos(RAD(13.0)) * math.cos(RAD(26.0)),
          math.cos(RAD(13.0)) * math.sin(RAD(26.0)), math.sin(RAD(13.0))), 2.74, 1500, 1000, -0.14, "front-right censer, smoke, yuanbao and carved rim")

    cdi = bpy.data.cameras.new("Cam_Diag")
    cdo = bpy.data.objects.new("Cam_Diag", cdi)
    studio.objects.link(cdo)
    cdi.type = "ORTHO"
    cdi.ortho_scale = 2.62
    cdi.clip_start = 0.1
    cdi.clip_end = 100.0
    dd = hero_vector(az_deg=HERO_AZ_DEG, el_deg=64.0)
    cdo.rotation_euler = dd.to_track_quat("Z", "Y").to_euler()
    cdo.location = Vector((0.0, 0.0, 0.10)) + dd * 14.0
    cdo["res_x"] = 1400
    cdo["res_y"] = 1100
    cdo["exposure"] = 0.0
    cdo["label"] = "ingot scatter and smoke diagnostic (emission-only)"
    scene.camera = cam
    return cam


# ===========================================================================
# 8. Pearl pulse: exact 72-interval sinusoid on frames 1..73, linear keys
# ===========================================================================
def action_fcurves(action):
    fcs = []
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except AttributeError:
        pass
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                fcs.extend(bag.fcurves)
    return fcs


def force_linear(action):
    for fc in action_fcurves(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def pulse_phase(frame):
    """Exact raised cosine, 0 at frame 1, 1 at frame 37, 0 at frame 73 (same float)."""
    n = FRAME_END - FRAME_START
    x = TAU * (frame - FRAME_START) / n
    if frame == FRAME_END:
        x = TAU
    return 0.5 - 0.5 * math.cos(x)


PEARL_EMIT_MIN, PEARL_EMIT_MAX = 1.8, 12.0
PEARL_LIGHT_MIN, PEARL_LIGHT_MAX = 4.0, 24.0
CORE_SCALE_MIN, CORE_SCALE_MAX = 1.00, 1.06
HALO_SCALE_MIN, HALO_SCALE_MAX = 0.84, 1.18


def keyframe_pulse(scene, pearl_mat, pearl_light_obj, core, halo):
    nt = pearl_mat.node_tree
    bsdf = principled(pearl_mat)
    path = f'nodes["{bsdf.name}"].inputs["Emission Strength"].default_value'
    for f in range(FRAME_START, FRAME_END + 1):
        k = pulse_phase(f)
        bsdf.inputs["Emission Strength"].default_value = PEARL_EMIT_MIN + (PEARL_EMIT_MAX - PEARL_EMIT_MIN) * k
        nt.keyframe_insert(data_path=path, frame=f)
        ld = pearl_light_obj.data
        ld.energy = PEARL_LIGHT_MIN + (PEARL_LIGHT_MAX - PEARL_LIGHT_MIN) * k
        ld.keyframe_insert("energy", frame=f)
        ce = CORE_SCALE_MIN + (CORE_SCALE_MAX - CORE_SCALE_MIN) * k
        core.scale = (ce, ce, ce)
        core.keyframe_insert("scale", frame=f)
        he = HALO_SCALE_MIN + (HALO_SCALE_MAX - HALO_SCALE_MIN) * k
        halo.scale = (he, he, he)
        halo.keyframe_insert("scale", frame=f)
    nt.animation_data.action.name = "Pearl_Emission_Pulse"
    pearl_light_obj.data.animation_data.action.name = "Pearl_Light_Pulse"
    core.animation_data.action.name = "Pearl_Core_Pulse"
    halo.animation_data.action.name = "Pearl_Halo_Pulse"
    for act in (nt.animation_data.action, pearl_light_obj.data.animation_data.action,
                core.animation_data.action, halo.animation_data.action):
        force_linear(act)
    # leave the saved scene at the loop start (dim end of the pulse)
    scene.frame_set(FRAME_START)
    bsdf.inputs["Emission Strength"].default_value = PEARL_EMIT_MIN
    pearl_light_obj.data.energy = PEARL_LIGHT_MIN
    core.scale = (CORE_SCALE_MIN,) * 3
    halo.scale = (HALO_SCALE_MIN,) * 3
    print(f"  keyed pulse 1..{FRAME_END}: emission {PEARL_EMIT_MIN}->{PEARL_EMIT_MAX}, light "
          f"{PEARL_LIGHT_MIN}->{PEARL_LIGHT_MAX} W, core {CORE_SCALE_MIN}->{CORE_SCALE_MAX}, halo {HALO_SCALE_MIN}->{HALO_SCALE_MAX}")


def configure_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 96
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
    cy.transparent_max_bounces = 16
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = -0.10
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.render.fps = FPS
    scene.render.fps_base = 1.0


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
                  bpy.data.node_groups, bpy.data.particles, bpy.data.actions):
        for item in list(block):
            block.remove(item)


def main():
    t0 = time.time()
    clear_scene()
    scene = bpy.context.scene
    scene.name = "AzureDragonPillar"
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    make_materials()

    diorama = bpy.data.collections.new("AzureDragonPillar")
    scene.collection.children.link(diorama)
    root = bpy.data.objects.new("AzureDragonPillar", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.25
    diorama.objects.link(root)

    print("[1] base + pillar")
    base, scrolls = build_base(diorama, root)
    shaft, cap = build_pillar(diorama, root)

    print("[2] dragon")
    body = build_dragon_body(diorama, root)
    tail = build_tail_tuft(diorama, root)
    head, horns, whiskers, mane, M_head = build_head(diorama, root)
    legs = build_legs(diorama, root)
    core, halo = build_pearl(diorama, root)

    print("[3] censers")
    burners = build_burners(diorama, root)

    print("[4] yuanbao scatter")
    gold_protos = bpy.data.collections.new("Gold_Protos")
    scene.collection.children.link(gold_protos)
    proto = build_yuanbao(gold_protos)
    proto.hide_render = True
    gold_protos.hide_render = True
    ingots, gn = build_ingot_scatter(diorama, root, gold_protos, burners)

    print("[5] smoke")
    emitters, smoke_protos, smoke_proto_tris = build_smoke(diorama, root, burners)

    print("[6] studio")
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)

    pearl_light = setup_studio(scene, studio, burners, PEARL_C, core, halo)
    cam = setup_cameras(scene, studio, diorama, emitters, gold_protos)
    keyframe_pulse(scene, MAT["Pearl_Glow"], pearl_light, core, halo)
    configure_render(scene)
    scene.frame_set(SMOKE_REF_FRAME)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    n_ing = 0
    for inst in dg.object_instances:
        if inst.is_instance and inst.parent is not None and inst.parent.original.name == "Gold_Ingots":
            n_ing += 1
    print("  realised ingot instances:", n_ing)
    # enable the particle modifiers now that everything else is ready; the bake
    # below pre-rolls each system from its negative frame_start to frame 1.
    for em in emitters:
        for m in em.modifiers:
            m.show_viewport = True
            m.show_render = True
        pc = em.particle_systems[0].point_cache
        pc.frame_start = int(SMOKE_PS["frame_start"])
        pc.frame_end = int(SMOKE_PS["frame_end"])

    blend_path = os.path.join(ROOT, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    # bake the particle cache (pre-rolled from frame_start) into the file so frame 1 opens with smoke
    with bpy.context.temp_override(scene=scene):
        res = bpy.ops.ptcache.bake_all(bake=True)
    print("  particle cache bake:", res)
    scene.frame_set(SMOKE_REF_FRAME)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    print("  alive smoke particles @frame 1:", alive_smoke_counts(dg, emitters))
    for em in emitters:
        ev = em.evaluated_get(dg)
        zz = [p.location.z for p in ev.particle_systems[0].particles if p.alive_state == "ALIVE"]
        print("   ", em.name, "z", round(min(zz), 3), round(max(zz), 3))
    bpy.ops.wm.save_mainfile()
    print(f"BUILD DONE in {time.time() - t0:.1f}s -> {blend_path}")


if __name__ == "__main__":
    main()
