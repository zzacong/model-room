"""Build Serpentine: a 40-piece domino cascade on a lacquered 5 m x 3 m board.

Run:  Blender -b --factory-startup --python scripts/build_domino_cascade.py

Everything is modelled procedurally in metres at real scale. The exported set
lives in the `DominoCascade` collection (40 dominoes, the passive collision
board, its graphite plinth and brass inlay); the cyclorama sweep, lights and
cameras live in `Studio` and are never exported.

Rigid-body setup
----------------
- Dominoes: 40 dynamic rigid bodies, BOX collision, 0.15 kg, friction 0.5,
  restitution 0.1, margin 1 mm, deactivation off. Each measures exactly
  0.040 x 0.120 x 0.240 m (thickness x width x height) including raised pips.
- Surface: `Board_Collision`, a passive BOX body 5.000 x 3.000 x 0.060 m with
  its top face at z = 0, friction 0.5, restitution 0.1.
- Path: a smooth ogee S, y = -A sin(2*pi*x/P) with A = 0.88 m, P = 4.0 m.
  Its 40 slots sit at arc length 0, 0.14, ..., 5.46 m; each domino's thin axis
  is tangent to the path and its long axis is vertical.
- Trigger: at frame 1 only `Domino_01` is tilted 25 deg towards `Domino_02`
  about its own centre, lifted so its leading bottom edge rests on the board
  at z = 0. It is a normal dynamic body: no keys, no constraints. Gravity
  topples it and the solver carries the chain to the far end.
- World: substeps 20, solver iterations 20, time scale 1, baked frames 1-240
  at 24 fps and stored in the .blend.
"""
import json
import math
import os
import random
import time

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = math.radians

# ----------------------------------------------------------------------------- constants
TITLE = "Serpentine"
FPS = 24
FRAME_START = 1
FRAME_END = 240

DOMINO_COUNT = 40
DOMINO_T = 0.040          # thickness (local X)
DOMINO_W = 0.120          # width (local Y)
DOMINO_H = 0.240          # height (local Z)
DOMINO_MASS = 0.15        # kg
DOMINO_FRICTION = 0.5
DOMINO_RESTITUTION = 0.1
DOMINO_SPACING = 0.14     # m centre-to-centre along the path
FIRST_TILT_DEG = 25.0

# Raised pips and brass bars share the outer 0.6 mm of the thickness, so the
# body half-thickness is 19.4 mm and the overall bounding box stays 0.040 m.
BODY_HALF_T = 0.0194
RELIEF_H = DOMINO_T / 2.0 - BODY_HALF_T   # 0.0006 m
BODY_BEVEL = 0.0016
PIP_R_BASE, PIP_R_TOP = 0.0052, 0.0043
PIP_SEGS = 16
HALF_Z = 0.0525           # pip-grid centre of each half
PIP_S = 0.0235            # pip-grid pitch

BOARD_X, BOARD_Y, BOARD_T = 5.0, 3.0, 0.060
BOARD_BEVEL = 0.010
PLINTH_XY = (4.86, 2.86)
PLINTH_H = 0.025
FLOOR_Z = -(BOARD_T + PLINTH_H)   # -0.085

INLAY_Z0, INLAY_Z1 = -0.0002, 0.00025
INLAY_FRAME_INSET = 0.055
INLAY_FRAME_W = 0.007
INLAY_LINE_HW = 0.0022
INLAY_ROUNDEL_R = (0.066, 0.075)

# S-curve: y = -A sin(2*pi*x/P); endpoints solved so its arc length is 5.46 m.
PATH_AMP = 0.88
PATH_PERIOD = 4.0
CHAIN_ARC = (DOMINO_COUNT - 1) * DOMINO_SPACING

# Rigid body world.
SUBSTEPS = 20
ITERATIONS = 20
SOLVER_MARGIN = 0.001
LINEAR_DAMPING = 0.02
ANGULAR_DAMPING = 0.05

PIP_EXTRA = [(1, 4), (2, 5), (3, 6), (1, 5), (2, 6), (3, 4),
             (0, 6), (1, 6), (2, 4), (3, 5), (4, 6), (2, 3)]

MATS = {}
DOMINOES = []
SLOTS = []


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


# ----------------------------------------------------------------------------- S-curve
def path_y(x):
    return -PATH_AMP * math.sin(2.0 * math.pi * x / PATH_PERIOD)


def path_dy(x):
    return -PATH_AMP * (2.0 * math.pi / PATH_PERIOD) * math.cos(2.0 * math.pi * x / PATH_PERIOD)


def path_speed(x):
    return math.hypot(1.0, path_dy(x))


def path_arc(x0, x1, n=4000):
    h = (x1 - x0) / n
    return sum(path_speed(x0 + (i + 0.5) * h) for i in range(n)) * h


def solve_half_span(target_arc):
    lo, hi = 0.5, 2.49
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if path_arc(-mid, mid) < target_arc:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


PATH_HALF_X = solve_half_span(CHAIN_ARC)


def path_x_at_arc(s, x_lo=-PATH_HALF_X, x_hi=PATH_HALF_X):
    lo, hi = x_lo, x_hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if path_arc(x_lo, mid, 1200) < s:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def path_point_at_arc(s):
    """Plan point and yaw at arc length s; outside the chain, extend along the end tangent."""
    if s < 0.0:
        x = -PATH_HALF_X + s / path_speed(-PATH_HALF_X)
    elif s > CHAIN_ARC:
        x = PATH_HALF_X + (s - CHAIN_ARC) / path_speed(PATH_HALF_X)
    else:
        x = path_x_at_arc(s)
    y = path_y(x)
    yaw = math.atan2(path_dy(x), 1.0)
    return x, y, yaw


def build_slots():
    for i in range(DOMINO_COUNT):
        s = i * DOMINO_SPACING
        x, y, yaw = path_point_at_arc(s)
        SLOTS.append({"index": i + 1, "arc_m": s, "x": x, "y": y, "yaw": yaw})


def trigger_origin_z():
    th = R(FIRST_TILT_DEG)
    return (DOMINO_H / 2.0) * math.cos(th) + (DOMINO_T / 2.0) * math.sin(th)


# ----------------------------------------------------------------------------- materials
def make_material(name, base, metallic=0.0, roughness=0.5, coat=0.0, coat_rough=0.06):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*base, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    MATS[name] = mat
    return mat


def build_materials():
    make_material("Domino_Ivory", (0.84, 0.78, 0.635), metallic=0.0, roughness=0.30, coat=0.22, coat_rough=0.10)
    make_material("Domino_Vermilion", (0.56, 0.034, 0.017), metallic=0.0, roughness=0.27, coat=0.30, coat_rough=0.08)
    make_material("Domino_Pip", (0.014, 0.013, 0.012), metallic=0.0, roughness=0.32)
    make_material("Domino_Brass", (0.82, 0.57, 0.22), metallic=1.0, roughness=0.27)
    make_material("Board_Lacquer", (0.009, 0.036, 0.046), metallic=0.0, roughness=0.42, coat=0.18, coat_rough=0.16)
    make_material("Board_Inlay_Brass", (0.82, 0.58, 0.24), metallic=1.0, roughness=0.25)
    make_material("Board_Plinth_Graphite", (0.020, 0.022, 0.026), metallic=0.55, roughness=0.42)
    make_material("Studio_Backdrop", (0.018, 0.022, 0.032), metallic=0.0, roughness=0.86)


# ----------------------------------------------------------------------------- geometry helpers
def bm_geo(bm):
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    verts = [tuple(v.co) for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    return verts, faces


def beveled_box_geo(sx, sy, sz, bevel=0.0, segs=2, center=(0.0, 0.0, 0.0)):
    """Axis-aligned box of full size (sx, sy, sz) with rounded edges."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * sx + center[0], v.co.y * sy + center[1], v.co.z * sz + center[2]))
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, offset_type="OFFSET",
                        segments=segs, profile=0.5, affect="EDGES", clamp_overlap=True)
    geo = bm_geo(bm)
    bm.free()
    return geo


def lathe_geo(profile, segs=24, cap_start=True, cap_end=True):
    """Revolve (radius, height) pairs around +Z; outward winding."""
    verts, faces, rings = [], [], []
    for r, z in profile:
        if r < 1e-9:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            ring = []
            for j in range(segs):
                a = 2.0 * math.pi * j / segs
                ring.append(len(verts))
                verts.append((r * math.cos(a), r * math.sin(a), z))
            rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) > 1:
            for j in range(segs):
                faces.append((a[0], b[j], b[(j + 1) % segs]))
        elif len(a) > 1 and len(b) == 1:
            for j in range(segs):
                faces.append((a[j], a[(j + 1) % segs], b[0]))
        elif len(a) > 1 and len(b) > 1:
            for j in range(segs):
                faces.append((a[j], a[(j + 1) % segs], b[(j + 1) % segs], b[j]))
    if cap_start and len(rings[0]) > 1:
        faces.append(tuple(reversed(rings[0])))
    if cap_end and len(rings[-1]) > 1:
        faces.append(tuple(rings[-1]))
    return verts, faces


def transform_geo(geo, M):
    verts, faces = geo
    return [tuple(M @ Vector(v)) for v in verts], faces


def annulus_prism_geo(cx, cy, r_in, r_out, z0, z1, segs=48):
    """Closed flat ring (roundel) in plan."""
    verts, idx = [], {}
    for name, r, z in (("ob", r_out, z0), ("ot", r_out, z1), ("it", r_in, z1), ("ib", r_in, z0)):
        idx[name] = []
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            idx[name].append(len(verts))
            verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    faces = []
    for j in range(segs):
        k = (j + 1) % segs
        faces.append((idx["ob"][j], idx["ob"][k], idx["ot"][k], idx["ot"][j]))   # outer wall
        faces.append((idx["ot"][j], idx["ot"][k], idx["it"][k], idx["it"][j]))   # top
        faces.append((idx["it"][j], idx["it"][k], idx["ib"][k], idx["ib"][j]))   # inner wall
        faces.append((idx["ib"][j], idx["ib"][k], idx["ob"][k], idx["ob"][j]))   # underside
    return verts, faces


def ribbon_prism_geo(points, half_width, z0, z1):
    """Closed strip following plan points (x, y).

    The +normal side is left of travel (t = (tx, ty), n = (-ty, tx)).
    """
    n = len(points)
    verts = []
    for i, (x, y) in enumerate(points):
        if i == 0:
            tx, ty = points[1][0] - x, points[1][1] - y
        elif i == n - 1:
            tx, ty = x - points[i - 1][0], y - points[i - 1][1]
        else:
            tx, ty = points[i + 1][0] - points[i - 1][0], points[i + 1][1] - points[i - 1][1]
        length = math.hypot(tx, ty)
        nx, ny = -ty / length, tx / length
        lx, ly = x + nx * half_width, y + ny * half_width
        rx, ry = x - nx * half_width, y - ny * half_width
        verts.extend([(lx, ly, z1), (rx, ry, z1), (rx, ry, z0), (lx, ly, z0)])
    faces = []
    for i in range(n - 1):
        a, b = i * 4, (i + 1) * 4
        faces.append((a + 0, a + 1, b + 1, b + 0))   # top
        faces.append((a + 3, a + 0, b + 0, b + 3))   # left (+n) wall
        faces.append((a + 1, a + 2, b + 2, b + 1))   # right (-n) wall
        faces.append((a + 2, a + 3, b + 3, b + 2))   # underside
    faces.append((0, 3, 2, 1))                       # start cap
    e = (n - 1) * 4
    faces.append((e + 0, e + 1, e + 2, e + 3))       # end cap
    return verts, faces


class MeshBuilder:
    def __init__(self):
        self.verts, self.faces, self.mats = [], [], []

    def add(self, geo, mat_index):
        verts, faces = geo
        off = len(self.verts)
        self.verts.extend(verts)
        for f in faces:
            self.faces.append(tuple(off + i for i in f))
            self.mats.append(mat_index)

    def build(self, name, materials, recalc=True):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.update()
        for mat in materials:
            mesh.materials.append(MATS[mat])
        for poly, mi in zip(mesh.polygons, self.mats):
            poly.material_index = mi
            poly.use_smooth = True
        if recalc:
            bm = bmesh.new()
            bm.from_mesh(mesh)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(mesh)
            bm.free()
            mesh.update()
        mesh.set_sharp_from_angle(angle=R(38.0))
        mesh.validate(verbose=False)
        mesh.update()
        return mesh


# ----------------------------------------------------------------------------- dominoes
def pip_layout(value):
    """Classic pip positions (dy, dz) within one half, dz measured from the half centre."""
    s = PIP_S
    if value == 0:
        return []
    if value == 1:
        return [(0.0, 0.0)]
    if value == 2:
        return [(-s, s), (s, -s)]
    if value == 3:
        return [(-s, s), (0.0, 0.0), (s, -s)]
    if value == 4:
        return [(-s, s), (s, s), (-s, -s), (s, -s)]
    if value == 5:
        return [(-s, s), (s, s), (0.0, 0.0), (-s, -s), (s, -s)]
    if value == 6:
        return [(-s, s), (s, s), (-s, 0.0), (s, 0.0), (-s, -s), (s, -s)]
    raise ValueError(value)


def pip_pairs():
    """Double-six set plus 12 extra pairs, shuffled; Domino_01 is double-six."""
    pairs = [(a, b) for a in range(7) for b in range(a, 7)] + PIP_EXTRA
    rng = random.Random(20261221)
    rng.shuffle(pairs)
    return [(6, 6)] + pairs


def pip_geo_z(dy, dz):
    """Pip stud on a broad face; returned in local domino coordinates for +X."""
    profile = [(PIP_R_BASE, 0.0), (PIP_R_BASE, 0.00032), (PIP_R_TOP, RELIEF_H)]
    geo = lathe_geo(profile, segs=PIP_SEGS, cap_start=True, cap_end=True)
    M = Matrix.Translation((BODY_HALF_T, dy, dz)) @ Matrix.Rotation(R(90.0), 4, "Y")
    return transform_geo(geo, M)


def domino_geo(pair):
    """Single closed-shell mesh: beveled body + raised pips + brass spinner bar."""
    mb = MeshBuilder()
    mb.add(beveled_box_geo(2.0 * BODY_HALF_T, DOMINO_W, DOMINO_H, bevel=BODY_BEVEL, segs=3), 0)

    a, b = pair
    pips = []
    for value, sign in ((a, 1.0), (b, -1.0)):
        for dy, dz in pip_layout(value):
            if sign > 0:
                pips.append((dy, HALF_Z + dz))
            else:
                pips.append((-dy, -(HALF_Z + dz)))
    for side in (1.0, -1.0):
        M_side = Matrix.Identity(4) if side > 0 else Matrix.Rotation(R(180.0), 4, "Z")
        for dy, dz in pips:
            geo = pip_geo_z(dy, dz)
            if side < 0:
                geo = transform_geo(geo, M_side)
            mb.add(geo, 1)

        # Brass spinner bar across the waist.
        bar = beveled_box_geo(0.0004, 0.112, 0.0036, bevel=0.00016, segs=2,
                              center=(BODY_HALF_T + 0.0002, 0.0, 0.0))
        stud_g = lathe_geo([(0.0042, 0.0), (0.0042, 0.00032), (0.0034, RELIEF_H)], segs=PIP_SEGS)
        stud = transform_geo(stud_g, Matrix.Translation((BODY_HALF_T, 0.0, 0.0)) @ Matrix.Rotation(R(90.0), 4, "Y"))
        if side < 0:
            bar = transform_geo(bar, M_side)
            stud = transform_geo(stud, M_side)
        mb.add(bar, 2)
        mb.add(stud, 2)

    return mb.build("DominoMesh", ["Domino_Ivory", "Domino_Pip", "Domino_Brass"])


def build_dominoes(coll):
    pairs = pip_pairs()
    for i, slot in enumerate(SLOTS):
        name = f"Domino_{i + 1:02d}"
        mesh = domino_geo(pairs[i])
        if i == 0:
            mesh.materials[0] = MATS["Domino_Vermilion"]
            mesh.materials[1] = MATS["Domino_Brass"]
        obj = bpy.data.objects.new(name, mesh)
        coll.objects.link(obj)
        if i == 0:
            obj.location = (slot["x"], slot["y"], trigger_origin_z())
            obj.rotation_euler = (0.0, R(FIRST_TILT_DEG), slot["yaw"])
        else:
            obj.location = (slot["x"], slot["y"], DOMINO_H / 2.0)
            obj.rotation_euler = (0.0, 0.0, slot["yaw"])
        obj.rotation_mode = "XYZ"
        obj["domino_index"] = i + 1
        obj["pip_pair"] = f"{pairs[i][0]}-{pairs[i][1]}"
        obj["slot_arc_m"] = slot["arc_m"]
        obj["nominal_size_m"] = [DOMINO_T, DOMINO_W, DOMINO_H]
        if i == 0:
            obj["start_tilt_deg"] = FIRST_TILT_DEG
            obj["start_tilt_towards"] = "Domino_02"
            obj["release"] = "Rigid Body World bake, frames 1-240; no keys"
        DOMINOES.append(obj)


# ----------------------------------------------------------------------------- board
def build_board(coll):
    # Passive collision slab: 5.000 x 3.000 x 0.060 m, top exactly at z = 0.
    # The mesh is centred on its origin because Blender's BOX shape takes its
    # half-extents from max(|bbox|) around the object origin; the object sits
    # at z = -0.030 so its world top lands on z = 0.000.
    mb = MeshBuilder()
    mb.add(beveled_box_geo(BOARD_X, BOARD_Y, BOARD_T, bevel=BOARD_BEVEL, segs=3), 0)
    mesh = mb.build("Board_CollisionMesh", ["Board_Lacquer"])
    board = bpy.data.objects.new("Board_Collision", mesh)
    coll.objects.link(board)
    board.location = (0.0, 0.0, -BOARD_T / 2.0)
    board["surface_size_m"] = [BOARD_X, BOARD_Y]
    board["top_z_m"] = 0.0

    # Graphite plinth under the slab.
    mb = MeshBuilder()
    mb.add(beveled_box_geo(PLINTH_XY[0], PLINTH_XY[1], PLINTH_H, bevel=0.006, segs=2,
                           center=(0.0, 0.0, -BOARD_T - PLINTH_H / 2.0)), 0)
    plinth = bpy.data.objects.new("Board_Plinth", mb.build("Board_PlinthMesh", ["Board_Plinth_Graphite"]))
    coll.objects.link(plinth)

    # Brass inlay: border frame, S centreline, start and end roundels.
    mb = MeshBuilder()
    ax = BOARD_X / 2.0 - INLAY_FRAME_INSET
    ay = BOARD_Y / 2.0 - INLAY_FRAME_INSET
    w = INLAY_FRAME_W
    zc, zh = 0.5 * (INLAY_Z0 + INLAY_Z1), INLAY_Z1 - INLAY_Z0
    for sx in (-1.0, 1.0):
        mb.add(beveled_box_geo(w, 2.0 * ay + w, zh, bevel=0.00012, segs=1,
                               center=(sx * ax, 0.0, zc)), 0)
    for sy in (-1.0, 1.0):
        mb.add(beveled_box_geo(2.0 * ax - w, w, zh, bevel=0.00012, segs=1,
                               center=(0.0, sy * ay, zc)), 0)
    line_pts = []
    s0, s1 = -0.11, CHAIN_ARC + 0.11
    steps = 220
    for i in range(steps + 1):
        s = s0 + (s1 - s0) * i / steps
        x, y, _ = path_point_at_arc(s)
        line_pts.append((x, y))
    mb.add(ribbon_prism_geo(line_pts, INLAY_LINE_HW, INLAY_Z0, INLAY_Z1), 0)
    for s in (0.0, CHAIN_ARC):
        x, y, _ = path_point_at_arc(s)
        mb.add(annulus_prism_geo(x, y, INLAY_ROUNDEL_R[0], INLAY_ROUNDEL_R[1], INLAY_Z0, INLAY_Z1, segs=56), 0)
    inlay = bpy.data.objects.new("Board_Inlay", mb.build("Board_InlayMesh", ["Board_Inlay_Brass"]))
    coll.objects.link(inlay)
    return board, plinth, inlay


# ----------------------------------------------------------------------------- physics
def add_rigid_body(obj, body_type):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.rigidbody.object_add(type=body_type)
    return obj.rigid_body


def build_physics(scene, board):
    bpy.ops.rigidbody.world_add()
    rbw = scene.rigidbody_world
    rbw.enabled = True
    rbw.time_scale = 1.0
    rbw.substeps_per_frame = SUBSTEPS
    rbw.solver_iterations = ITERATIONS
    rbw.use_split_impulse = False
    rbw.point_cache.frame_start = FRAME_START
    rbw.point_cache.frame_end = FRAME_END
    rbw.point_cache.frame_step = 1

    rb = add_rigid_body(board, "PASSIVE")
    rb.collision_shape = "BOX"
    rb.friction = DOMINO_FRICTION
    rb.restitution = DOMINO_RESTITUTION
    rb.use_margin = True
    rb.collision_margin = SOLVER_MARGIN
    rb.use_deactivation = False

    for i, obj in enumerate(DOMINOES):
        rb = add_rigid_body(obj, "ACTIVE")
        rb.collision_shape = "BOX"
        rb.mass = DOMINO_MASS
        rb.friction = DOMINO_FRICTION
        rb.restitution = DOMINO_RESTITUTION
        rb.use_margin = True
        rb.collision_margin = SOLVER_MARGIN
        rb.kinematic = False
        rb.use_deactivation = False
        rb.linear_damping = LINEAR_DAMPING
        rb.angular_damping = ANGULAR_DAMPING
        obj["rigid_body_mass_kg"] = DOMINO_MASS
        obj["rigid_body_friction"] = DOMINO_FRICTION
        obj["rigid_body_restitution"] = DOMINO_RESTITUTION
    return rbw


def bake_simulation(scene, rbw):
    scene.frame_set(FRAME_START)
    bpy.context.view_layer.update()
    started = time.time()
    result = bpy.ops.ptcache.bake_all(bake=True)
    elapsed = time.time() - started
    print(f"BAKE {result} in {elapsed:.2f}s, baked={rbw.point_cache.is_baked}")
    if not rbw.point_cache.is_baked:
        raise RuntimeError("rigid body bake did not complete")
    return elapsed


def tilt_deg(obj):
    axis = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))
    return math.degrees(math.acos(max(-1.0, min(1.0, axis.normalized().z))))


def measure(scene):
    """Step every frame of the baked cache and record per-domino motion."""
    frames = list(range(FRAME_START, FRAME_END + 1))
    n = len(DOMINOES)
    tilts = {f: [] for f in frames}
    positions = {f: [] for f in frames}
    first60 = [None] * n
    ever60 = [False] * n
    for f in frames:
        scene.frame_set(f)
        for i, obj in enumerate(DOMINOES):
            t = tilt_deg(obj)
            tilts[f].append(t)
            positions[f].append(tuple(obj.matrix_world.translation))
            if first60[i] is None and t > 60.0:
                first60[i] = f
            if t > 60.0:
                ever60[i] = True

    # Per-frame motion: last frame with any origin step above 0.5 mm, and the step at the final frame.
    settled_macro = FRAME_START
    max_step_by_frame = {}
    for f in frames[1:]:
        step = max((Vector(positions[f][i]) - Vector(positions[f - 1][i])).length for i in range(n))
        max_step_by_frame[f] = step
        if step > 5e-4:
            settled_macro = f
    # Whole-run checks.
    min_z = float("inf")
    max_abs_x = max_abs_y = 0.0
    for f in frames:
        scene.frame_set(f)
        for obj in DOMINOES:
            mw = obj.matrix_world
            for corner in obj.bound_box:
                p = mw @ Vector(corner)
                min_z = min(min_z, p.z)
                max_abs_x = max(max_abs_x, abs(p.x))
                max_abs_y = max(max_abs_y, abs(p.y))

    scene.frame_set(FRAME_END)
    final = []
    for i, obj in enumerate(DOMINOES):
        mw = obj.matrix_world
        axis = (mw.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
        final.append({
            "tilt_deg": tilts[FRAME_END][i],
            "max_tilt_deg": max(tilts[f][i] for f in frames),
            "first_frame_over_60": first60[i],
            "origin_m": [round(v, 6) for v in mw.translation],
            "axis_world": [round(v, 5) for v in axis],
        })
    return {
        "tilts": tilts, "positions": positions, "first60": first60, "ever60": ever60,
        "settled_macro_frame": settled_macro, "max_step_by_frame": max_step_by_frame,
        "final_max_step": max_step_by_frame[FRAME_END],
        "min_world_z_all_frames": min_z, "max_abs_x_all_frames": max_abs_x,
        "max_abs_y_all_frames": max_abs_y, "final": final,
    }


def write_report(scene, rbw, board, measure_result):
    m = measure_result
    frames = list(range(FRAME_START, FRAME_END + 1))
    pairs = pip_pairs()
    toppled = sum(1 for d in m["final"] if d["tilt_deg"] > 60.0)
    per = []
    for i, slot in enumerate(SLOTS):
        obj = DOMINOES[i]
        fin = m["final"][i]
        per.append({
            "index": i + 1,
            "name": obj.name,
            "pip_pair": list(pairs[i]),
            "slot_arc_m": round(slot["arc_m"], 6),
            "slot_xy_m": [round(slot["x"], 6), round(slot["y"], 6)],
            "yaw_deg": round(math.degrees(slot["yaw"]), 4),
            "start_tilt_deg": FIRST_TILT_DEG if i == 0 else 0.0,
            "final_tilt_deg": round(fin["tilt_deg"], 4),
            "max_tilt_deg": round(fin["max_tilt_deg"], 4),
            "first_frame_over_60": fin["first_frame_over_60"],
            "final_origin_m": fin["origin_m"],
            "final_axis_world": fin["axis_world"],
        })
    tilts_final = [d["tilt_deg"] for d in m["final"] if True]
    report = {
        "project": "domino-cascade",
        "title": TITLE,
        "generator": "scripts/build_domino_cascade.py",
        "blender_version": bpy.app.version_string,
        "timeline": {
            "fps": FPS, "frame_start": FRAME_START, "frame_end": FRAME_END,
            "frames": len(frames), "duration_s": len(frames) / FPS,
            "glb_clip_duration_s": (len(frames) - 1) / FPS,
        },
        "dominoes": {
            "count": DOMINO_COUNT,
            "dimensions_m": {"thickness": DOMINO_T, "width": DOMINO_W, "height": DOMINO_H},
            "mass_kg": DOMINO_MASS,
            "friction": DOMINO_FRICTION,
            "restitution": DOMINO_RESTITUTION,
            "collision_shape": "BOX",
            "collision_margin_m": SOLVER_MARGIN,
            "spacing_m": DOMINO_SPACING,
            "linear_damping": LINEAR_DAMPING,
            "angular_damping": ANGULAR_DAMPING,
            "deactivation": False,
        },
        "surface": {
            "name": "Board_Collision",
            "size_m": [BOARD_X, BOARD_Y],
            "thickness_m": BOARD_T,
            "top_z_m": 0.0,
            "rigid_body_type": "PASSIVE",
            "collision_shape": "BOX",
            "friction": DOMINO_FRICTION,
            "restitution": DOMINO_RESTITUTION,
        },
        "rigid_body_world": {
            "substeps_per_frame": SUBSTEPS,
            "solver_iterations": ITERATIONS,
            "time_scale": 1.0,
            "use_split_impulse": False,
            "gravity_m_s2": [round(v, 6) for v in scene.gravity],
            "point_cache": {"frame_start": FRAME_START, "frame_end": FRAME_END, "frame_step": 1,
                            "is_baked": bool(rbw.point_cache.is_baked)},
        },
        "path": {
            "kind": "ogee S-curve (one full sine period in plan)",
            "formula": "y = -A * sin(2*pi*x / P)",
            "amplitude_m": PATH_AMP,
            "period_m": PATH_PERIOD,
            "x_start_m": round(-PATH_HALF_X, 6),
            "x_end_m": round(PATH_HALF_X, 6),
            "arc_length_m": CHAIN_ARC,
            "centre_spacing_m": DOMINO_SPACING,
            "endpoints_xy_m": [[round(SLOTS[0]["x"], 6), round(SLOTS[0]["y"], 6)],
                               [round(SLOTS[-1]["x"], 6), round(SLOTS[-1]["y"], 6)]],
        },
        "trigger": {
            "domino": "Domino_01",
            "tilt_deg": FIRST_TILT_DEG,
            "towards": "Domino_02",
            "pivot": "bottom-front edge resting on the board (origin lifted 12.0 mm to 117.209 mm)",
            "origin_z_m": round(trigger_origin_z(), 6),
            "release": "dynamic rigid body released under gravity at frame 1; no keyframes or constraints",
        },
        "results": {
            "final_frame": FRAME_END,
            "tilt_threshold_deg": 60.0,
            "toppled_over_60_at_final": toppled,
            "target_min_toppled": 38,
            "target_met": toppled >= 38,
            "all_40_over_60": toppled == DOMINO_COUNT,
            "cascade_complete_frame": max(m["first60"]) if all(m["first60"]) else None,
            "min_final_tilt_deg": round(min(tilts_final), 4),
            "max_final_tilt_deg": round(max(tilts_final), 4),
            "last_frame_step_gt_0.5mm": m["settled_macro_frame"],
            "final_frame_max_origin_step_mm": round(m["final_max_step"] * 1000.0, 4),
            "min_corner_z_all_frames_m": round(m["min_world_z_all_frames"], 6),
            "max_abs_x_all_frames_m": round(m["max_abs_x_all_frames"], 6),
            "max_abs_y_all_frames_m": round(m["max_abs_y_all_frames"], 6),
        },
        "per_domino": per,
    }
    path = os.path.join(ROOT, "assets", "simulation_report.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print("REPORT", path, "toppled>60:", toppled, "cascade_complete_frame:", report["results"]["cascade_complete_frame"])
    return report


# ----------------------------------------------------------------------------- studio
def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_area(coll, name, loc, target, energy, color, size, size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.color = color
    data.shape = "RECTANGLE" if size_y is not None else "DISK"
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    obj.location = loc
    look_at(obj, target)
    return obj


def add_spot(coll, name, loc, target, energy, color, size_deg, blend=0.9, radius=0.5):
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


def build_studio(coll):
    # Cyclorama sweep: floor at FLOOR_Z, curving up into a back wall behind +Y.
    prof = [(-16.0, FLOOR_Z), (3.4, FLOOR_Z)]
    radius = 3.6
    for i in range(1, 21):
        t = (math.pi * 0.5) * i / 20.0
        prof.append((3.4 + radius * math.sin(t), FLOOR_Z + radius * (1.0 - math.cos(t))))
    prof.append((7.0, 18.0))
    xs = [-20.0, -14.0, -8.0, -4.0, 0.0, 4.0, 8.0, 14.0, 20.0]
    verts, faces = [], []
    for y, z in prof:
        for x in xs:
            verts.append((x, y, z))
    for i in range(len(prof) - 1):
        for j in range(len(xs) - 1):
            a = i * len(xs) + j
            faces.append((a, a + 1, a + len(xs) + 1, a + len(xs)))
    mesh = bpy.data.meshes.new("Studio_BackdropMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.set_sharp_from_angle(angle=R(70.0))
    mesh.materials.append(MATS["Studio_Backdrop"])
    backdrop = bpy.data.objects.new("Studio_Backdrop", mesh)
    coll.objects.link(backdrop)

    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.020, 0.027, 0.044, 1.0)
    bg.inputs["Strength"].default_value = 0.12

    add_area(coll, "Light_Key", (-3.4, -4.6, 4.6), (-0.2, 0.0, 0.0), 480.0, (1.0, 0.90, 0.80), 4.2)
    add_area(coll, "Light_Fill", (4.4, -4.2, 2.6), (0.2, 0.0, 0.0), 105.0, (0.72, 0.84, 1.0), 4.4)
    add_spot(coll, "Light_RimWarm", (-4.0, 4.4, 4.4), (0.0, 0.0, 0.05), 950.0, (1.0, 0.70, 0.42), 62.0, 0.85, 0.8)
    add_area(coll, "Light_RimCool", (4.2, 4.0, 3.4), (0.2, 0.0, 0.05), 200.0, (0.52, 0.70, 1.0), 2.6)
    add_area(coll, "Light_Top", (0.0, -0.5, 5.6), (0.0, 0.0, 0.0), 70.0, (1.0, 0.96, 0.90), 4.6)
    add_area(coll, "Light_Backdrop", (0.0, 6.0, 2.6), (0.0, 7.0, 3.4), 300.0, (0.36, 0.52, 0.95), 6.0)
    add_area(coll, "Light_Strip", (0.0, -5.8, 1.0), (0.0, -0.6, 0.0), 26.0, (1.0, 0.94, 0.86), 4.2, 0.5)

    def orbit_cam(name, az_deg, el_deg, dist, target, lens, exposure=0.0, frame=1, res=(1600, 1000)):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.sensor_width = 36.0
        data.clip_start = 0.05
        data.clip_end = 200.0
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        az, el = R(az_deg), R(el_deg)
        tx, ty, tz = target
        obj.location = (tx + dist * math.cos(el) * math.sin(az), ty - dist * math.cos(el) * math.cos(az),
                        tz + dist * math.sin(el))
        look_at(obj, target)
        obj["res_x"], obj["res_y"] = res
        obj["exposure"] = exposure
        obj["frame"] = frame
        return obj

    def at_cam(name, loc, target, lens, exposure=0.0, frame=1, res=(1600, 1000)):
        data = bpy.data.cameras.new(name)
        data.lens = lens
        data.sensor_width = 36.0
        data.clip_start = 0.05
        data.clip_end = 200.0
        obj = bpy.data.objects.new(name, data)
        coll.objects.link(obj)
        obj.location = loc
        look_at(obj, target)
        obj["res_x"], obj["res_y"] = res
        obj["exposure"] = exposure
        obj["frame"] = frame
        return obj

    orbit_cam("Cam_Hero", -14.0, 32.0, 8.95, (0.0, -0.02, 0.06), 50.0, 0.0, 50)
    orbit_cam("Cam_Final", -14.0, 32.0, 8.95, (0.0, -0.02, 0.06), 50.0, 0.0, 240)
    at_cam("Cam_Trigger", (-2.74, -0.70, 0.53), (-1.62, 0.34, 0.085), 50.0, 0.0, 1)
    at_cam("Cam_Crest", (-1.22, 2.20, 0.62), (-0.82, 0.80, 0.06), 60.0, 0.0, 45)

    top = bpy.data.cameras.new("Cam_Top")
    top.type = "ORTHO"
    top.ortho_scale = 5.55
    top.clip_start = 0.1
    top_obj = bpy.data.objects.new("Cam_Top", top)
    coll.objects.link(top_obj)
    top_obj.location = (0.0, 0.0, 8.0)
    top_obj.rotation_euler = (0.0, 0.0, 0.0)
    top_obj["res_x"], top_obj["res_y"] = 1600, 1000
    top_obj["exposure"] = 0.3
    top_obj["frame"] = 1
    bpy.context.scene.camera = bpy.data.objects["Cam_Hero"]


def configure_render():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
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
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    use_cycles_gpu()


# ----------------------------------------------------------------------------- main
def clear_scene():
    if bpy.context.scene.rigidbody_world is not None:
        try:
            bpy.ops.rigidbody.world_remove()
        except RuntimeError:
            pass
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for datablocks in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
                       bpy.data.actions, bpy.data.worlds):
        for block in list(datablocks):
            datablocks.remove(block)


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "Serpentine_Cascade_240f"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.gravity = (0.0, 0.0, -9.81)
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.render.fps = FPS
    scene.render.fps_base = 1.0

    cascade = bpy.data.collections.new("DominoCascade")
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(cascade)
    scene.collection.children.link(studio)

    build_materials()
    build_slots()
    print("PATH half_x", round(PATH_HALF_X, 6), "arc", round(path_arc(-PATH_HALF_X, PATH_HALF_X), 6))
    build_board(cascade)
    board = bpy.data.objects["Board_Collision"]
    build_dominoes(cascade)
    rbw = build_physics(scene, board)
    bake_seconds = bake_simulation(scene, rbw)
    measured = measure(scene)
    report = write_report(scene, rbw, board, measured)

    build_studio(studio)
    configure_render()
    scene.frame_set(FRAME_START)
    scene["simulation_report"] = "assets/simulation_report.json"
    scene["toppled_over_60_at_frame_240"] = report["results"]["toppled_over_60_at_final"]

    out_path = os.path.join(ROOT, "scene.blend")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=out_path)

    tris = 0
    for obj in cascade.all_objects:
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
            tris += len(obj.data.loop_triangles)
    print("SAVED", out_path)
    print("CASCADE_OBJECTS", len(cascade.all_objects), "TRIS", tris)
    print("TIMELINE", scene.frame_start, scene.frame_end, "fps", scene.render.fps)
    print("RESULT toppled>60:", report["results"]["toppled_over_60_at_final"],
          "complete_frame:", report["results"]["cascade_complete_frame"],
          "min_final_tilt:", report["results"]["min_final_tilt_deg"],
          "macro_settled_frame:", report["results"]["last_frame_step_gt_0.5mm"])


if __name__ == "__main__":
    main()
