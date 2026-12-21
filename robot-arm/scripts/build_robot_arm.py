"""Build Kestrel K4: a 4-axis industrial pick-and-place robot arm.

Run:  Blender -b --factory-startup --python scripts/build_robot_arm.py

Everything is modelled procedurally in metres at real scale. Geometry lives in
the `PickPlaceCell` collection (exported to model.glb); the cyclorama sweep,
lights and cameras live in `Studio` and are never exported.

Rig
---
`Robot_Rig` has exactly four bones, one per joint:
    Base     - yaw about the vertical (local Y) axis, limit +-170 deg
    Shoulder - pitch (local X), limit -65..+60 deg
    Elbow    - pitch (local X), limit -55..+75 deg
    Wrist    - pitch (local X), limit -120..+90 deg
Every robot segment is bone-parented to its bone. A single IK constraint on
the Wrist bone (`IK_GripperFollow`, chain_count=4, use_rotation, no stretch)
drives all four joints so the tool centre point (the Wrist bone tail, between
the finger pads) tracks and aligns with the `Target_Gripper` empty. Joint
limits are stored as the native IK limits on each pose bone.

Animation
---------
24 fps, frames 1-120 (the clip exported to glTF is 119 intervals = 4.958 s,
first key at t = 0). The Target_Gripper empty, the two gripper fingers and the
work cube are keyed every frame; the four bones are then baked from the
IK-solved pose so the FK motion survives in the GLB. The arm descends to the
cube on the floor, closes the fingers, lifts, slews the base from -38 to +32
degrees, sets the cube on the 0.300 m pedestal, opens, retreats and returns to
the opening pose, so the loop is seamless.
"""
import math
import os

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
R = math.radians

# ----------------------------------------------------------------------------- timing and layout
FPS = 24
FRAME_START = 1
FRAME_END = 120

# Kinematic dimensions (metres).
L1 = 0.44  # shoulder -> elbow
L2 = 0.40  # elbow -> wrist
L3 = 0.18  # wrist pivot -> tool centre point (between the finger pads)
BASE_HEAD_Z = 0.08
SHOULDER_Z = 0.36
A1_REST, A2_REST, A3_REST = R(30.0), R(75.0), R(75.0)  # rest pose (gripper points straight down)

# Joint limits relative to the rest pose, in degrees (local rotation offsets).
JOINT_LIMITS = {
    "Base": ("y", -170.0, 170.0, "J1 base yaw"),
    "Shoulder": ("x", -65.0, 60.0, "J2 shoulder pitch"),
    "Elbow": ("x", -55.0, 75.0, "J3 elbow pitch"),
    "Wrist": ("x", -120.0, 90.0, "J4 wrist pitch"),
}

# Work cell.
AZ_PICK = R(-38.0)
AZ_PLACE = R(32.0)
R_PICK = 0.56
R_PLACE = 0.54
CUBE_SIZE = 0.080
CUBE_HALF = CUBE_SIZE / 2.0
PEDESTAL_H = 0.300
GRIP_STRIP = 0.0008  # rubber grip strip proud of each cube side face
PAD_HALF = CUBE_HALF + GRIP_STRIP  # 0.0408 -> pad contact plane when closed
Z_GRASP = CUBE_HALF  # cube centre when it rests on the floor (z = 0)
Z_PLACE = PEDESTAL_H + CUBE_HALF  # cube centre when it rests on the pedestal (z = 0.300)
Z_HOME = 0.30
Z_TRANSIT = 0.50
Z_RETREAT = 0.56
GAP_OPEN = 0.112
GAP_CLOSED = 2.0 * PAD_HALF  # 0.0816
CARRY_TILT = R(12.0)
RETURN_TILT = R(-10.0)

PICK_XY = (R_PICK * math.sin(AZ_PICK), -R_PICK * math.cos(AZ_PICK))
PLACE_XY = (R_PLACE * math.sin(AZ_PLACE), -R_PLACE * math.cos(AZ_PLACE))

# Floor slab.
FLOOR_CY = -0.26
FLOOR_HX, FLOOR_HY = 0.92, 0.70
FLOOR_BOTTOM = -0.045


def u_pitch(a):
    """Unit vector at world azimuth 0 for a link tilted `a` forward from +Z."""
    return Vector((0.0, -math.sin(a), math.cos(a)))


SHOULDER = Vector((0.0, 0.0, SHOULDER_Z))
ELBOW = SHOULDER + L1 * u_pitch(A1_REST)
WRIST = ELBOW + L2 * u_pitch(A1_REST + A2_REST)
TCP = WRIST + L3 * u_pitch(A1_REST + A2_REST + A3_REST)

M_UPPER_REST = Matrix.Translation(SHOULDER) @ Matrix.Rotation(A1_REST, 4, "X")
M_FOREARM_REST = Matrix.Translation(ELBOW) @ Matrix.Rotation(A1_REST + A2_REST, 4, "X")

# ----------------------------------------------------------------------------- geometry helpers
def xf(vf, M):
    verts, faces = vf
    return [tuple(M @ Vector(v)) for v in verts], faces


def axis_matrix(pos, axis):
    T = Matrix.Translation(Vector(pos))
    if axis == "z":
        return T
    if axis == "x+":
        return T @ Matrix.Rotation(math.pi / 2, 4, "Y")
    if axis == "x-":
        return T @ Matrix.Rotation(-math.pi / 2, 4, "Y")
    if axis == "y+":
        return T @ Matrix.Rotation(-math.pi / 2, 4, "X")
    if axis == "y-":
        return T @ Matrix.Rotation(math.pi / 2, 4, "X")
    raise ValueError(axis)


def lathe(profile, segs=48, cap_start=True, cap_end=True):
    """Revolve (r, z) profile pairs around +Z. Zero radius makes a pole vertex."""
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


def cyl_x(x0, x1, y, z, r, segs=48, bevel=0.0, cap=True):
    if x0 > x1:
        x0, x1 = x1, x0
    h = x1 - x0
    prof = ([(r - bevel, 0.0), (r, bevel), (r, h - bevel), (r - bevel, h)] if bevel > 0
            else [(r, 0.0), (r, h)])
    M = Matrix.Translation((x0, y, z)) @ Matrix.Rotation(math.pi / 2, 4, "Y")
    return xf(lathe(prof, segs, cap_start=cap, cap_end=cap), M)


def cyl_y(y0, y1, x, z, r, segs=48, bevel=0.0, cap=True):
    if y0 > y1:
        y0, y1 = y1, y0
    h = y1 - y0
    prof = ([(r - bevel, 0.0), (r, bevel), (r, h - bevel), (r - bevel, h)] if bevel > 0
            else [(r, 0.0), (r, h)])
    M = Matrix.Translation((x, y0, z)) @ Matrix.Rotation(-math.pi / 2, 4, "X")
    return xf(lathe(prof, segs, cap_start=cap, cap_end=cap), M)


def disc(cx, cy, r, z0, z1, segs=48):
    return xf(lathe([(r, z0), (r, z1)], segs), Matrix.Translation((cx, cy, 0.0)))


def ring_solid(cx, cy, r_in, r_out, z0, z1, segs=48):
    verts, faces = [], []
    for z in (z0, z1):
        for r in (r_in, r_out):
            for j in range(segs):
                a = 2.0 * math.pi * j / segs
                verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    ib, ob, it, ot = 0, segs, 2 * segs, 3 * segs
    for j in range(segs):
        k = (j + 1) % segs
        faces.append((ot + j, ot + k, it + k, it + j))  # top
        faces.append((ob + j, ib + j, ib + k, ob + k))  # bottom
        faces.append((ob + j, ob + k, ot + k, ot + j))  # outer wall
        faces.append((ib + j, it + j, it + k, ib + k))  # inner wall
    return verts, faces


def bevel_box(center, size, bevel=0.0, segs=2, rot_z=0.0, M=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.45),
                        offset_type="OFFSET", segments=segs, profile=0.5, affect="EDGES")
    bm.verts.index_update()
    verts = [tuple(v.co) for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    bm.free()
    T = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    if M is not None:
        T = M @ T
    return [tuple(T @ Vector(v)) for v in verts], faces


def rounded_rect_ring(cx, cy, hx, hy, r, n=5):
    r = max(1e-5, min(r, hx - 1e-5, hy - 1e-5))
    pts = []
    corners = [(cx + hx - r, cy - hy + r, -90.0), (cx + hx - r, cy + hy - r, 0.0),
               (cx - hx + r, cy + hy - r, 90.0), (cx - hx + r, cy - hy + r, 180.0)]
    for ox, oy, a0 in corners:
        for k in range(n + 1):
            a = R(a0 + 90.0 * k / n)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
    return pts


def loft_rings(rings, cap_start=True, cap_end=True):
    verts, faces, idx = [], [], []
    for ring in rings:
        idx.append(list(range(len(verts), len(verts) + len(ring))))
        verts.extend(tuple(p) for p in ring)
    m = len(rings[0])
    for a, b in zip(idx, idx[1:]):
        for j in range(m):
            faces.append((a[j], a[(j + 1) % m], b[(j + 1) % m], b[j]))
    if cap_start:
        faces.append(tuple(reversed(idx[0])))
    if cap_end:
        faces.append(tuple(idx[-1]))
    return verts, faces


def rounded_rect_loft(sections, n=5, cap_start=True, cap_end=True):
    """sections: [(z, cx, cy, hx, hy, r), ...]"""
    rings = []
    for z, cx, cy, hx, hy, r in sections:
        rings.append([(x, y, z) for x, y in rounded_rect_ring(cx, cy, hx, hy, r, n)])
    return loft_rings(rings, cap_start, cap_end)


def rounded_frame(cx, cy, hx, hy, r, width, z0, t, n=6):
    outer = rounded_rect_ring(cx, cy, hx, hy, r, n)
    inner = rounded_rect_ring(cx, cy, hx - width, hy - width, max(r - width, 1e-4), n)
    m = len(outer)
    verts = ([(x, y, z0) for x, y in outer] + [(x, y, z0) for x, y in inner]
             + [(x, y, z0 + t) for x, y in outer] + [(x, y, z0 + t) for x, y in inner])
    faces = []
    for j in range(m):
        k = (j + 1) % m
        faces.append((2 * m + j, 2 * m + k, 3 * m + k, 3 * m + j))  # top
        faces.append((j, m + j, m + k, k))  # bottom
        faces.append((j, k, 2 * m + k, 2 * m + j))  # outer wall
        faces.append((m + j, 3 * m + j, 3 * m + k, m + k))  # inner wall
    return verts, faces


def torus(center, major, minor, axis="z", segs_major=28, segs_minor=10):
    verts, faces = [], []
    for i in range(segs_major):
        a = 2.0 * math.pi * i / segs_major
        for j in range(segs_minor):
            b = 2.0 * math.pi * j / segs_minor
            rr = major + minor * math.cos(b)
            verts.append((rr * math.cos(a), rr * math.sin(a), minor * math.sin(b)))
    for i in range(segs_major):
        for j in range(segs_minor):
            faces.append((i * segs_minor + j, ((i + 1) % segs_major) * segs_minor + j,
                          ((i + 1) % segs_major) * segs_minor + (j + 1) % segs_minor,
                          i * segs_minor + (j + 1) % segs_minor))
    return xf((verts, faces), axis_matrix(center, axis))


def catmull(points, n=8):
    pts = [Vector(p) for p in points]
    ext = [pts[0] * 2.0 - pts[1]] + pts + [pts[-1] * 2.0 - pts[-2]]
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                              + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3))
    out.append(pts[-1])
    return out


def tube(points, radius, segs=12, n=8):
    P = catmull(points, n)
    rings, prev_normal = [], None
    for i, p in enumerate(P):
        if i == 0:
            tan = P[1] - P[0]
        elif i == len(P) - 1:
            tan = P[-1] - P[-2]
        else:
            tan = P[i + 1] - P[i - 1]
        tan.normalize()
        if prev_normal is None:
            ref = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            normal = tan.cross(ref).normalized()
        else:
            normal = (prev_normal - tan * prev_normal.dot(tan)).normalized()
        prev_normal = normal
        binormal = tan.cross(normal)
        rings.append([tuple(p + normal * (radius * math.cos(2.0 * math.pi * j / segs))
                            + binormal * (radius * math.sin(2.0 * math.pi * j / segs)))
                      for j in range(segs)])
    # Rings are perpendicular to the path, so loft them with the ring helper.
    return loft_rings(rings, True, True)


def add_bolt(part, pos, axis, r=0.011, h=0.010, washer_r=0.0, mat="Steel_Brushed"):
    if washer_r > 0.0:
        part.add(xf(lathe([(washer_r, -0.003), (washer_r, 0.0015), (washer_r - 0.0018, 0.003)], 24),
                    axis_matrix(pos, axis)), mat)
    prof = [(r * 0.86, 0.0), (r, h * 0.22), (r, h * 0.78), (r * 0.78, h)]
    part.add(xf(lathe(prof, 6), axis_matrix(pos, axis)), mat)


def add_ring_of_bolts(part, center, axis, radius, count, r, h, washer_r=0.0, mat="Steel_Brushed",
                      phase=0.0):
    """Bolts on a circle perpendicular to `axis` ('x+', 'x-', 'y+', 'y-', 'z')."""
    c = Vector(center)
    for i in range(count):
        a = phase + 2.0 * math.pi * i / count
        if axis in ("x+", "x-"):
            p = c + Vector((0.0, radius * math.cos(a), radius * math.sin(a)))
        elif axis in ("y+", "y-"):
            p = c + Vector((radius * math.cos(a), 0.0, radius * math.sin(a)))
        else:
            p = c + Vector((radius * math.cos(a), radius * math.sin(a), 0.0))
        add_bolt(part, p, axis, r, h, washer_r, mat)


class Part:
    def __init__(self, name):
        self.name = name
        self.verts = []
        self.faces = []
        self.fmats = []
        self.mat_names = []
        self._mi = {}

    def _index(self, material):
        if material not in self._mi:
            self._mi[material] = len(self.mat_names)
            self.mat_names.append(material)
        return self._mi[material]

    def add(self, vf, material):
        verts, faces = vf
        offset = len(self.verts)
        idx = self._index(material)
        self.verts.extend(verts)
        for f in faces:
            self.faces.append(tuple(i + offset for i in f))
            self.fmats.append(idx)
        return self

    def build(self, coll, smooth_angle=36.0):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.verts, [], self.faces)
        for name in self.mat_names:
            mesh.materials.append(MATS[name])
        if len(mesh.polygons) == len(self.fmats):
            mesh.polygons.foreach_set("material_index", self.fmats)
        mesh.update()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.set_sharp_from_angle(angle=R(smooth_angle))
        mesh.update()
        obj = bpy.data.objects.new(self.name, mesh)
        coll.objects.link(obj)
        return obj


# ----------------------------------------------------------------------------- materials
MATS = {}


def make_material(name, base, metallic=0.0, roughness=0.5, coat=0.0, coat_rough=0.06,
                  emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*base, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    MATS[name] = mat
    return mat


def build_materials():
    make_material("Enamel_Orange", (0.76, 0.080, 0.002), metallic=0.0, roughness=0.33, coat=0.22, coat_rough=0.08)
    make_material("Cast_Graphite", (0.030, 0.033, 0.039), metallic=0.55, roughness=0.52)
    make_material("Anodized_Graphite", (0.020, 0.022, 0.027), metallic=0.45, roughness=0.36, coat=0.15)
    make_material("Steel_Brushed", (0.60, 0.62, 0.65), metallic=1.0, roughness=0.28)
    make_material("Steel_Dark", (0.16, 0.17, 0.19), metallic=1.0, roughness=0.36)
    make_material("Rubber_Black", (0.010, 0.010, 0.011), metallic=0.0, roughness=0.80)
    make_material("Hazard_Yellow", (0.82, 0.52, 0.015), metallic=0.0, roughness=0.42, coat=0.2)
    make_material("Hazard_Black", (0.012, 0.012, 0.013), metallic=0.0, roughness=0.45)
    make_material("Teal_Cube", (0.010, 0.36, 0.42), metallic=0.25, roughness=0.30, coat=0.4, coat_rough=0.08)
    make_material("Teal_Paint", (0.012, 0.34, 0.38), metallic=0.0, roughness=0.40)
    make_material("LED_Teal", (0.02, 0.40, 0.42), metallic=0.0, roughness=0.3,
                  emission=(0.02, 0.82, 0.78), emission_strength=3.0)
    make_material("Floor_Epoxy", (0.040, 0.045, 0.056), metallic=0.30, roughness=0.40)
    make_material("Paint_White", (0.62, 0.63, 0.61), metallic=0.0, roughness=0.55)
    make_material("Paint_Yellow", (0.80, 0.50, 0.02), metallic=0.0, roughness=0.50)
    make_material("Studio_Backdrop", (0.020, 0.024, 0.034), metallic=0.0, roughness=0.82)


# ----------------------------------------------------------------------------- work cell
def build_floor(coll):
    p = Part("Cell_Floor")
    # Slab: 1.84 x 1.40 m, top exactly at z = 0.
    p.add(rounded_rect_loft([
        (FLOOR_BOTTOM, 0.0, FLOOR_CY, FLOOR_HX - 0.008, FLOOR_HY - 0.008, 0.112),
        (FLOOR_BOTTOM + 0.010, 0.0, FLOOR_CY, FLOOR_HX, FLOOR_HY, 0.12),
        (-0.004, 0.0, FLOOR_CY, FLOOR_HX, FLOOR_HY, 0.12),
        (0.0, 0.0, FLOOR_CY, FLOOR_HX - 0.004, FLOOR_HY - 0.004, 0.116),
    ], n=8), "Floor_Epoxy")
    # Painted perimeter line.
    p.add(rounded_frame(0.0, FLOOR_CY, 0.86, 0.64, 0.10, 0.028, 0.0, 0.0016, n=8), "Paint_Yellow")
    # Pick pad: teal target disc (hollowed where the cube sits so the cube
    # rests directly on the z = 0 slab), white ring, white target square.
    px, py = PICK_XY
    p.add(ring_solid(px, py, 0.064, 0.105, 0.0, 0.0016, 56), "Teal_Paint")
    p.add(ring_solid(px, py, 0.114, 0.132, 0.0, 0.0016, 56), "Paint_White")
    p.add(rounded_frame(px, py, 0.190, 0.190, 0.030, 0.016, 0.0, 0.0016, n=5), "Paint_White")
    # Place zone: yellow ring around the pedestal plus four white corner ticks.
    qx, qy = PLACE_XY
    p.add(ring_solid(qx, qy, 0.188, 0.206, 0.0, 0.0016, 64), "Paint_Yellow")
    for ang in (45.0, 135.0, 225.0, 315.0):
        a = R(ang)
        p.add(bevel_box((qx + 0.222 * math.cos(a), qy + 0.222 * math.sin(a), 0.0008),
                        (0.050, 0.016, 0.0016), rot_z=a), "Paint_White")
    # Three chevrons pointing from the pick pad toward the pedestal.
    L = 0.080
    for xc in (-0.12, 0.0, 0.12):
        for sgn in (1.0, -1.0):
            ang = -sgn * R(42.0)
            cxo = xc - 0.5 * L * math.cos(R(42.0))
            cyo = -0.70 + sgn * 0.5 * L * math.sin(R(42.0))
            p.add(bevel_box((cxo, cyo, 0.0008), (L, 0.017, 0.0016), rot_z=ang), "Paint_White")
    return p.build(coll)


def build_base_mount(coll):
    p = Part("Robot_BaseMount")
    # Static cast plinth under the rotating turret, bolted to the floor.
    p.add(lathe([(0.315, 0.0), (0.315, 0.048), (0.308, 0.056), (0.270, 0.056), (0.252, 0.064),
                 (0.252, 0.070)], 72), "Cast_Graphite")
    # Hazard band on the flange rim.
    n = 32
    for i in range(n):
        a0, a1 = 2.0 * math.pi * i / n, 2.0 * math.pi * (i + 1) / n
        r_in, r_out, z0, z1 = 0.306, 0.3195, 0.014, 0.036
        verts = [(r_in * math.cos(a0), r_in * math.sin(a0), z0), (r_out * math.cos(a0), r_out * math.sin(a0), z0),
                 (r_out * math.cos(a1), r_out * math.sin(a1), z0), (r_in * math.cos(a1), r_in * math.sin(a1), z0),
                 (r_in * math.cos(a0), r_in * math.sin(a0), z1), (r_out * math.cos(a0), r_out * math.sin(a0), z1),
                 (r_out * math.cos(a1), r_out * math.sin(a1), z1), (r_in * math.cos(a1), r_in * math.sin(a1), z1)]
        faces = [(0, 1, 2, 3), (4, 7, 6, 5), (1, 2, 6, 5), (0, 4, 7, 3), (0, 1, 5, 4), (3, 7, 6, 2)]
        p.add((verts, faces), "Hazard_Yellow" if i % 2 == 0 else "Hazard_Black")
    # Eight anchor bolts on the top ledge.
    for i in range(8):
        a = R(22.5 + 45.0 * i)
        add_bolt(p, (0.290 * math.cos(a), 0.290 * math.sin(a), 0.056), "z", r=0.013, h=0.011, washer_r=0.018)
    # Rear power conduit running off the back edge of the slab.
    p.add(tube([(0.075, 0.285, 0.050), (0.080, 0.315, 0.034), (0.105, 0.365, 0.016), (0.115, 0.435, 0.016)],
               0.016, 14, 7), "Rubber_Black")
    p.add(tube([(-0.040, 0.295, 0.050), (-0.045, 0.330, 0.030), (-0.030, 0.385, 0.016), (-0.020, 0.435, 0.016)],
               0.012, 12, 7), "Rubber_Black")
    p.add(bevel_box((0.078, 0.295, 0.050), (0.070, 0.040, 0.026), bevel=0.006, segs=2), "Cast_Graphite")
    return p.build(coll)


def build_pedestal(coll):
    p = Part("Work_Pedestal")
    M = Matrix.Translation((PLACE_XY[0], PLACE_XY[1], 0.0))
    # Top plate up to z = 0.2992, capped by a flush three-part skin whose top
    # face is the z = 0.300 datum: steel centre, teal locator ring, steel rim.
    p.add(xf(lathe([(0.132, 0.276), (0.156, 0.280), (0.156, 0.293), (0.148, 0.2992)], 64), M), "Steel_Brushed")
    p.add(xf(ring_solid(0.0, 0.0, 0.058, 0.070, 0.2992, PEDESTAL_H, 56), M), "Teal_Paint")
    p.add(xf(ring_solid(0.0, 0.0, 0.070, 0.148, 0.2992, PEDESTAL_H, 64), M), "Steel_Brushed")
    p.add(xf(disc(0.0, 0.0, 0.058, 0.2992, PEDESTAL_H, 56), M), "Steel_Brushed")
    # Orange collar and ribbed gunmetal column.
    p.add(xf(lathe([(0.128, 0.250), (0.141, 0.256), (0.141, 0.270), (0.133, 0.278)], 56), M), "Enamel_Orange")
    p.add(xf(lathe([(0.126, 0.026), (0.126, 0.252)], 56), M), "Steel_Dark")
    for ang in (45.0, 135.0, 225.0, 315.0):
        a = R(ang)
        p.add(bevel_box((PLACE_XY[0] + 0.131 * math.cos(a), PLACE_XY[1] + 0.131 * math.sin(a), 0.190),
                        (0.022, 0.022, 0.118), bevel=0.005, segs=2, rot_z=a), "Cast_Graphite")
    # Hazard band: alternating yellow/black facets 4.5 mm proud of the column.
    n = 24
    for i in range(n):
        a0, a1 = 2.0 * math.pi * i / n, 2.0 * math.pi * (i + 1) / n
        r_in, r_out, z0, z1 = 0.124, 0.1305, 0.076, 0.116
        v = [(r_in * math.cos(a0), r_in * math.sin(a0), z0), (r_out * math.cos(a0), r_out * math.sin(a0), z0),
             (r_out * math.cos(a1), r_out * math.sin(a1), z0), (r_in * math.cos(a1), r_in * math.sin(a1), z0),
             (r_in * math.cos(a0), r_in * math.sin(a0), z1), (r_out * math.cos(a0), r_out * math.sin(a0), z1),
             (r_out * math.cos(a1), r_out * math.sin(a1), z1), (r_in * math.cos(a1), r_in * math.sin(a1), z1)]
        f = [(0, 1, 2, 3), (4, 7, 6, 5), (1, 2, 6, 5), (0, 4, 7, 3), (0, 1, 5, 4), (3, 7, 6, 2)]
        p.add(xf((v, f), M), "Hazard_Yellow" if i % 2 == 0 else "Hazard_Black")
    # Cast base flange with six anchor bolts.
    p.add(xf(lathe([(0.168, 0.0), (0.168, 0.014), (0.158, 0.026), (0.130, 0.030)], 56), M), "Cast_Graphite")
    for i in range(6):
        a = R(30.0 + 60.0 * i)
        bolt_m = M @ Matrix.Translation((0.146 * math.cos(a), 0.146 * math.sin(a), 0.0))
        p.add(xf(lathe([(0.022, 0.0), (0.022, 0.006), (0.020, 0.008)], 24),
                 bolt_m @ Matrix.Translation((0.0, 0.0, 0.024))), "Steel_Brushed")
        p.add(xf(lathe([(0.011, 0.0), (0.011, 0.010), (0.009, 0.012)], 6),
                 bolt_m @ Matrix.Translation((0.0, 0.0, 0.032))), "Steel_Brushed")
    obj = p.build(coll)
    return obj


def build_cube(coll):
    p = Part("Work_Cube")
    p.add(bevel_box((0.0, 0.0, 0.0), (CUBE_SIZE, CUBE_SIZE, CUBE_SIZE), bevel=0.006, segs=3), "Teal_Cube")
    # Rubber grip strips on the two faces the pads touch.
    for s in (-1.0, 1.0):
        p.add(bevel_box((s * (CUBE_HALF + GRIP_STRIP * 0.5), 0.0, 0.0),
                        (GRIP_STRIP, 0.050, 0.054), bevel=0.0003, segs=1), "Rubber_Black")
    # Top locator label.
    p.add(bevel_box((0.0, 0.0, CUBE_HALF + 0.0006), (0.038, 0.038, 0.0012), bevel=0.0005, segs=1), "Hazard_Yellow")
    p.add(bevel_box((0.0, 0.0, CUBE_HALF + 0.0014), (0.016, 0.016, 0.0012), bevel=0.0004, segs=1), "Hazard_Black")
    obj = p.build(coll)
    obj.location = (PICK_XY[0], PICK_XY[1], Z_GRASP)
    return obj


# ----------------------------------------------------------------------------- robot segments
def build_base_turret(coll):
    p = Part("Robot_BaseTurret")
    # Skirt, LED groove and two-tone enamel drum.
    p.add(lathe([(0.270, 0.046), (0.272, 0.060), (0.272, 0.070), (0.256, 0.084)], 64), "Cast_Graphite")
    p.add(lathe([(0.246, 0.082), (0.252, 0.090), (0.252, 0.146), (0.244, 0.154)], 64), "Enamel_Orange")
    p.add(lathe([(0.236, 0.150), (0.236, 0.174)], 56), "Cast_Graphite")
    p.add(lathe([(0.240, 0.156), (0.240, 0.168)], 56), "LED_Teal")
    p.add(lathe([(0.242, 0.170), (0.246, 0.176), (0.246, 0.212), (0.234, 0.224)], 64), "Enamel_Orange")
    # Waist casting.
    p.add(rounded_rect_loft([
        (0.206, 0.0, 0.0, 0.178, 0.150, 0.050),
        (0.240, 0.0, 0.0, 0.178, 0.150, 0.050),
        (0.300, 0.0, 0.0, 0.170, 0.140, 0.048),
    ], n=6), "Enamel_Orange")
    # Twin yoke cheeks with bearing caps and bolt circles.
    for s in (-1.0, 1.0):
        p.add(cyl_x(s * 0.120, s * 0.170, 0.0, SHOULDER_Z, 0.118, 56, bevel=0.008), "Enamel_Orange")
        p.add(bevel_box((s * 0.145, 0.010, 0.288), (0.050, 0.232, 0.168), bevel=0.022, segs=3), "Enamel_Orange")
        p.add(cyl_x(s * 0.170, s * 0.182, 0.0, SHOULDER_Z, 0.062, 48, bevel=0.005), "Anodized_Graphite")
        p.add(cyl_x(s * 0.182, s * 0.190, 0.0, SHOULDER_Z, 0.024, 32, bevel=0.004), "Steel_Brushed")
        add_ring_of_bolts(p, (s * 0.182, 0.0, SHOULDER_Z), "x+" if s > 0 else "x-", 0.045, 6,
                          r=0.0075, h=0.006, mat="Steel_Brushed", phase=R(30.0))
    # Rear servo motor with cooling fins and terminal box.
    p.add(cyl_y(0.120, 0.300, 0.0, 0.262, 0.096, 56, bevel=0.008), "Enamel_Orange")
    for y in (0.172, 0.202, 0.232, 0.262, 0.292):
        p.add(cyl_y(y - 0.004, y + 0.004, 0.0, 0.262, 0.111, 56, bevel=0.002), "Cast_Graphite")
    p.add(cyl_y(0.300, 0.334, 0.0, 0.262, 0.088, 56, bevel=0.010), "Cast_Graphite")
    p.add(cyl_y(0.334, 0.346, 0.0, 0.262, 0.050, 40, bevel=0.005), "Anodized_Graphite")
    add_ring_of_bolts(p, (0.0, 0.334, 0.262), "y+", 0.068, 4, r=0.0075, h=0.006, mat="Steel_Brushed", phase=R(45.0))
    p.add(bevel_box((0.0, 0.236, 0.360), (0.078, 0.086, 0.036), bevel=0.008, segs=2), "Anodized_Graphite")
    p.add(bevel_box((0.0, 0.236, 0.380), (0.050, 0.060, 0.006), bevel=0.002, segs=1), "Enamel_Orange")
    # Two rubber conduits looping from the terminal box into the yoke cheeks.
    for s in (-1.0, 1.0):
        p.add(tube([(s * 0.020, 0.262, 0.372), (s * 0.030, 0.285, 0.425), (s * 0.072, 0.255, 0.452),
                    (s * 0.112, 0.185, 0.420), (s * 0.119, 0.112, 0.380)], 0.0125, 12, 8), "Rubber_Black")
        p.add(cyl_x(s * 0.116, s * 0.126, 0.112, 0.380, 0.021, 24, bevel=0.004), "Anodized_Graphite")
    # Safety label plate on the waist front and a small round badge.
    p.add(bevel_box((0.052, -0.149, 0.262), (0.110, 0.010, 0.052), bevel=0.003, segs=2), "Hazard_Yellow")
    p.add(bevel_box((0.052, -0.1545, 0.270), (0.080, 0.002, 0.008), bevel=0.0004, segs=1), "Hazard_Black")
    p.add(bevel_box((0.032, -0.1545, 0.256), (0.040, 0.002, 0.006), bevel=0.0004, segs=1), "Hazard_Black")
    p.add(cyl_y(-0.157, -0.146, -0.072, 0.262, 0.024, 32, bevel=0.004), "Steel_Brushed")
    p.add(cyl_y(-0.160, -0.155, -0.072, 0.262, 0.014, 24, bevel=0.002), "Teal_Cube")
    # Rim bolts around the upper drum.
    for x, y in ((0.207, -0.055), (0.207, 0.0), (0.207, 0.055), (-0.207, -0.055), (-0.207, 0.0), (-0.207, 0.055),
                 (0.0, -0.207), (0.055, -0.201), (-0.055, -0.201)):
        add_bolt(p, (x, y, 0.2235), "z", r=0.0105, h=0.008, washer_r=0.014)
    return p.build(coll)


def build_upper_arm(coll):
    p = Part("Robot_LinkUpper")
    # Shoulder hub between the base yoke cheeks.
    p.add(cyl_x(-0.113, 0.113, 0.0, 0.0, 0.094, 56, bevel=0.007), "Enamel_Orange")
    for s in (-1.0, 1.0):
        p.add(cyl_x(s * 0.113, s * 0.1185, 0.0, 0.0, 0.054, 40, bevel=0.003), "Anodized_Graphite")
        p.add(cyl_x(s * 0.1185, s * 0.1205, 0.0, 0.0, 0.017, 24, bevel=0.002), "Steel_Brushed")
    # Tapered box beam.
    p.add(rounded_rect_loft([
        (0.040, 0.0, 0.000, 0.080, 0.084, 0.030),
        (0.075, 0.0, 0.000, 0.076, 0.086, 0.030),
        (0.160, 0.0, 0.004, 0.070, 0.082, 0.028),
        (0.260, 0.0, 0.008, 0.064, 0.074, 0.026),
        (0.340, 0.0, 0.010, 0.060, 0.068, 0.024),
        (0.392, 0.0, 0.002, 0.060, 0.064, 0.024),
    ], n=5), "Enamel_Orange")
    # Raised graphite armor plates on both flanks with silver button screws.
    for s in (-1.0, 1.0):
        p.add(rounded_rect_loft([
            (0.108, s * 0.0755, 0.002, 0.006, 0.042, 0.004),
            (0.168, s * 0.0730, 0.004, 0.006, 0.045, 0.004),
            (0.262, s * 0.0670, 0.008, 0.006, 0.040, 0.004),
            (0.320, s * 0.0620, 0.010, 0.006, 0.033, 0.003),
        ], n=2), "Anodized_Graphite")
        for z, y in ((0.132, 0.002), (0.132, 0.034), (0.294, 0.010), (0.294, 0.040)):
            p.add(cyl_x(s * 0.072, s * 0.082, y, z, 0.0065, 16, bevel=0.002), "Steel_Brushed")
    # Rubber cable conduit on the back face with two clamps.
    p.add(tube([(0.0, 0.070, 0.030), (0.0, 0.094, 0.085), (0.0, 0.094, 0.170), (0.0, 0.084, 0.260),
                (0.0, 0.076, 0.340), (0.0, 0.066, 0.404)], 0.015, 14, 8), "Rubber_Black")
    for z, y in ((0.138, 0.0935), (0.282, 0.0795)):
        p.add(bevel_box((0.0, y, z), (0.054, 0.024, 0.028), bevel=0.005, segs=2), "Anodized_Graphite")
    # Elbow hub.
    p.add(cyl_x(-0.100, 0.100, 0.0, L1, 0.088, 56, bevel=0.006), "Enamel_Orange")
    return p.build(coll)


def build_forearm(coll):
    p = Part("Robot_LinkForearm")
    # Elbow fork cheeks, bearing caps and bolt circles.
    for s in (-1.0, 1.0):
        p.add(cyl_x(s * 0.102, s * 0.146, 0.0, 0.0, 0.100, 56, bevel=0.007), "Enamel_Orange")
        p.add(cyl_x(s * 0.146, s * 0.160, 0.0, 0.0, 0.056, 48, bevel=0.005), "Anodized_Graphite")
        p.add(cyl_x(s * 0.160, s * 0.166, 0.0, 0.0, 0.019, 24, bevel=0.003), "Steel_Brushed")
        add_ring_of_bolts(p, (s * 0.160, 0.0, 0.0), "x+" if s > 0 else "x-", 0.040, 6,
                          r=0.0068, h=0.006, mat="Steel_Brushed", phase=R(30.0))
    # Saddle bridging the fork above the elbow hub.
    p.add(bevel_box((0.0, 0.0, 0.118), (0.280, 0.140, 0.062), bevel=0.022, segs=3), "Enamel_Orange")
    # Tapered forearm beam.
    p.add(rounded_rect_loft([
        (0.095, 0.0, 0.000, 0.130, 0.072, 0.026),
        (0.150, 0.0, 0.000, 0.124, 0.074, 0.026),
        (0.235, 0.0, 0.002, 0.104, 0.066, 0.022),
        (0.310, 0.0, 0.004, 0.090, 0.058, 0.020),
        (0.352, 0.0, 0.002, 0.086, 0.060, 0.020),
    ], n=5), "Enamel_Orange")
    # Flank armor plates + screws.
    for s in (-1.0, 1.0):
        p.add(rounded_rect_loft([
            (0.162, s * 0.1245, 0.000, 0.005, 0.038, 0.003),
            (0.235, s * 0.1070, 0.002, 0.005, 0.036, 0.003),
            (0.304, s * 0.0940, 0.004, 0.005, 0.030, 0.003),
        ], n=2), "Anodized_Graphite")
        for z, y in ((0.186, 0.0), (0.286, 0.004)):
            x_in = 0.1185 if z < 0.23 else 0.099
            p.add(cyl_x(s * x_in, s * (x_in + 0.011), y, z, 0.006, 16, bevel=0.002), "Steel_Brushed")
    # Top cable conduit + clamps.
    p.add(tube([(0.0, 0.068, 0.080), (0.0, 0.083, 0.145), (0.0, 0.079, 0.230), (0.0, 0.068, 0.300),
                (0.0, 0.054, 0.344), (0.0, 0.038, 0.360)], 0.012, 14, 8), "Rubber_Black")
    for z, y in ((0.184, 0.0805), (0.286, 0.0705)):
        p.add(bevel_box((0.0, y, z), (0.040, 0.022, 0.026), bevel=0.005, segs=2), "Anodized_Graphite")
    # Wrist fork cheeks, caps and bolts.
    for s in (-1.0, 1.0):
        p.add(cyl_x(s * 0.048, s * 0.088, 0.0, L2, 0.070, 48, bevel=0.006), "Enamel_Orange")
        p.add(cyl_x(s * 0.088, s * 0.098, 0.0, L2, 0.034, 36, bevel=0.004), "Anodized_Graphite")
        p.add(cyl_x(s * 0.098, s * 0.103, 0.0, L2, 0.013, 24, bevel=0.002), "Steel_Brushed")
    return p.build(coll)


def build_gripper_body(coll):
    p = Part("Robot_GripperBody")
    yt, zt = TCP.y, TCP.z  # gripper hangs straight down in the rest pose

    def wz(up):
        return zt + up

    # Wrist hub between the fork cheeks plus end caps.
    p.add(cyl_x(-0.042, 0.042, yt, wz(L3), 0.046, 48, bevel=0.005), "Enamel_Orange")
    for s in (-1.0, 1.0):
        p.add(cyl_x(s * 0.042, s * 0.0465, yt, wz(L3), 0.028, 32, bevel=0.002), "Anodized_Graphite")
    # Neck and actuator body.
    p.add(bevel_box((0.0, yt, wz(0.156)), (0.066, 0.066, 0.056), bevel=0.012, segs=3), "Enamel_Orange")
    p.add(bevel_box((0.0, yt, wz(0.129)), (0.170, 0.080, 0.050), bevel=0.008, segs=3), "Anodized_Graphite")
    p.add(bevel_box((0.0, yt, wz(0.158)), (0.140, 0.064, 0.012), bevel=0.004, segs=2), "Enamel_Orange")
    # Orange end caps on both sides of the body.
    for s in (-1.0, 1.0):
        p.add(bevel_box((s * 0.083, yt, wz(0.129)), (0.014, 0.086, 0.050), bevel=0.004, segs=2), "Enamel_Orange")
    # Front face: status LED, air fittings and cover screws.
    p.add(bevel_box((0.0, yt - 0.0405, wz(0.131)), (0.050, 0.005, 0.008), bevel=0.0015, segs=1), "LED_Teal")
    for s in (-1.0, 1.0):
        p.add(cyl_y(yt - 0.054, yt - 0.036, s * 0.054, wz(0.126), 0.0085, 24, bevel=0.002), "Steel_Brushed")
        p.add(cyl_y(yt - 0.0555, yt - 0.0525, s * 0.054, wz(0.126), 0.0045, 16), "Rubber_Black")
        p.add(cyl_y(yt - 0.043, yt - 0.038, s * 0.076, wz(0.118), 0.005, 16, bevel=0.0015), "Steel_Brushed")
        p.add(cyl_y(yt - 0.043, yt - 0.038, s * 0.076, wz(0.142), 0.005, 16, bevel=0.0015), "Steel_Brushed")
    # Linear guide rail under the body.
    p.add(bevel_box((0.0, yt, wz(0.099)), (0.164, 0.032, 0.014), bevel=0.003, segs=2), "Steel_Brushed")
    p.add(bevel_box((0.0, yt, wz(0.0925)), (0.164, 0.018, 0.003), bevel=0.0008, segs=1), "Anodized_Graphite")
    return p.build(coll)


def build_finger(coll, name, side):
    """side = -1 for the left (-X) finger, +1 for the right (+X) finger.
    Mesh origin: pad contact plane centre, y = gripper centreline, z = TCP height.
    """
    p = Part(name)
    s = float(side)
    # Replaceable rubber pads, three bands with narrow grooves.
    for z0, z1 in ((-0.030, -0.008), (-0.006, 0.014), (0.016, 0.036)):
        p.add(bevel_box((s * 0.0025, 0.0, 0.5 * (z0 + z1)), (0.005, 0.052, z1 - z0), bevel=0.0012, segs=1),
              "Rubber_Black")
    # Steel finger jaw.
    p.add(bevel_box((s * 0.0125, 0.0, 0.014), (0.015, 0.054, 0.096), bevel=0.003, segs=2), "Steel_Dark")
    # Graphite slide block that rides in the guide rail.
    p.add(bevel_box((s * 0.0175, 0.0, 0.077), (0.027, 0.060, 0.034), bevel=0.004, segs=2), "Anodized_Graphite")
    # Orange wear cap on the outer face of the slide block.
    p.add(bevel_box((s * 0.0295, 0.0, 0.077), (0.005, 0.044, 0.022), bevel=0.002, segs=2), "Enamel_Orange")
    # Slider bolt on the front face.
    p.add(cyl_y(-0.034, -0.028, s * 0.0175, 0.077, 0.006, 16, bevel=0.0015), "Steel_Brushed")
    return p.build(coll)


# ----------------------------------------------------------------------------- rig
def make_armature(coll, target_obj):
    data = bpy.data.armatures.new("RobotArmature")
    arm = bpy.data.objects.new("Robot_Rig", data)
    coll.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = data.edit_bones

    def add_bone(name, head, tail, roll_z, parent=None, connect=False):
        b = eb.new(name)
        b.head = head
        b.tail = tail
        b.align_roll(roll_z)
        if parent is not None:
            b.parent = eb[parent]
            b.use_connect = connect
        return b

    def roll_for(total_pitch):
        return Matrix.Rotation(total_pitch, 3, "X") @ Vector((0.0, -1.0, 0.0))

    add_bone("Base", Vector((0.0, 0.0, BASE_HEAD_Z)), SHOULDER, Vector((0.0, -1.0, 0.0)))
    add_bone("Shoulder", SHOULDER, ELBOW, roll_for(A1_REST), "Base", True)
    add_bone("Elbow", ELBOW, WRIST, roll_for(A1_REST + A2_REST), "Shoulder", True)
    add_bone("Wrist", WRIST, TCP, roll_for(A1_REST + A2_REST + A3_REST), "Elbow", True)
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.show_in_front = True
    data.display_type = "OCTAHEDRAL"

    # IK limit properties + documentation custom properties per joint.
    for name, (axis, lo, hi, label) in JOINT_LIMITS.items():
        pb = arm.pose.bones[name]
        pb.rotation_mode = "XYZ"
        for a in "xyz":
            setattr(pb, f"lock_ik_{a}", a != axis)
            setattr(pb, f"use_ik_limit_{a}", a == axis)
        setattr(pb, f"ik_min_{axis}", R(lo))
        setattr(pb, f"ik_max_{axis}", R(hi))
        pb["joint"] = label
        pb["axis"] = f"local {axis.upper()}"
        pb["limit_min_deg"] = lo
        pb["limit_max_deg"] = hi

    # One IK constraint on the last bone drives the whole 4-joint chain.
    wrist_pb = arm.pose.bones["Wrist"]
    ik = wrist_pb.constraints.new("IK")
    ik.name = "IK_GripperFollow"
    ik.target = target_obj
    ik.chain_count = 4
    ik.use_rotation = True
    ik.use_stretch = False
    ik.iterations = 500
    return arm


def bind_to_bone(obj, arm, bone_name, basis=None):
    obj.parent = arm
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    bone = arm.data.bones[bone_name]
    parent_matrix = arm.matrix_world @ bone.matrix_local @ Matrix.Translation((0.0, bone.length, 0.0))
    obj.matrix_parent_inverse = parent_matrix.inverted()
    obj.matrix_basis = basis if basis is not None else Matrix.Identity(4)


# ----------------------------------------------------------------------------- animation
def smooth(u):
    u = max(0.0, min(1.0, u))
    return 0.5 - 0.5 * math.cos(math.pi * u)


def phase(f, f0, f1):
    return smooth((f - f0) / float(f1 - f0))


def state_at(f):
    """Target state (azimuth, forward reach, z, wrist tilt delta, finger gap) at frame f."""
    az, r, z, delta, gap = AZ_PICK, R_PICK, Z_HOME, 0.0, GAP_OPEN
    if f < 14:  # descend to the cube on the floor
        z = Z_HOME + (Z_GRASP - Z_HOME) * phase(f, 1, 14)
    elif f < 22:  # close the gripper
        z = Z_GRASP
        gap = GAP_OPEN + (GAP_CLOSED - GAP_OPEN) * phase(f, 14, 22)
    elif f < 32:  # lift
        z = Z_GRASP + (Z_TRANSIT - Z_GRASP) * phase(f, 22, 32)
        gap = GAP_CLOSED
    elif f < 62:  # slew the base and carry the cube along an arc
        t = (f - 32) / 30.0
        e = smooth(t)
        arc = 0.5 - 0.5 * math.cos(2.0 * math.pi * t)
        az = AZ_PICK + (AZ_PLACE - AZ_PICK) * e
        r = R_PICK + (R_PLACE - R_PICK) * e
        z = Z_TRANSIT + 0.10 * arc
        delta = CARRY_TILT * arc
        gap = GAP_CLOSED
    elif f < 74:  # lower onto the pedestal
        az, r, gap = AZ_PLACE, R_PLACE, GAP_CLOSED
        z = Z_TRANSIT + (Z_PLACE - Z_TRANSIT) * phase(f, 62, 74)
    elif f < 82:  # open the gripper
        az, r, z = AZ_PLACE, R_PLACE, Z_PLACE
        gap = GAP_CLOSED + (GAP_OPEN - GAP_CLOSED) * phase(f, 74, 82)
    elif f < 94:  # retreat upward
        az, r, gap = AZ_PLACE, R_PLACE, GAP_OPEN
        z = Z_PLACE + (Z_RETREAT - Z_PLACE) * phase(f, 82, 94)
    elif f < 114:  # swing back and settle to the home hover
        t = phase(f, 94, 114)
        arc = math.sin(math.pi * t) ** 2
        az = AZ_PLACE + (AZ_PICK - AZ_PLACE) * t
        r = R_PLACE + (R_PICK - R_PLACE) * t
        z = Z_RETREAT + (Z_HOME - Z_RETREAT) * t + 0.04 * arc
        delta = RETURN_TILT * arc
        gap = GAP_OPEN
    else:  # hold the home pose so the loop closes cleanly
        az, r, z, delta, gap = AZ_PICK, R_PICK, Z_HOME, 0.0, GAP_OPEN
    return az, r, z, delta, gap


def target_matrix(az, r, z, delta):
    """Target pose: TCP at (r sin az, -r cos az, z), gripper approach tilted delta from straight down."""
    rz = Matrix.Rotation(az, 3, "Z")
    x_axis = rz @ Vector((1.0, 0.0, 0.0))
    y_axis = rz @ u_pitch(math.pi + delta)
    z_axis = x_axis.cross(y_axis)
    m = Matrix((x_axis, y_axis, z_axis)).transposed().to_4x4()
    m.translation = Vector((r * math.sin(az), -r * math.cos(az), z))
    return m


def tcp_world(az, r, z):
    return Vector((r * math.sin(az), -r * math.cos(az), z))


def analytic_deltas(az, r, z, delta):
    """Closed-form elbow-up 2-link solution, used only to cross-check the IK solve."""
    sig = math.pi + delta
    wf = r - L3 * math.sin(sig)
    wz = z - L3 * math.cos(sig)
    vf, vz = wf, wz - SHOULDER.z
    d = max(abs(L1 - L2) + 1e-4, min(L1 + L2 - 1e-4, math.hypot(vf, vz)))
    phi = math.atan2(vf, vz)
    de = math.acos(max(-1.0, min(1.0, (d * d + L1 * L1 - L2 * L2) / (2.0 * d * L1))))
    dg = math.acos(max(-1.0, min(1.0, (d * d + L2 * L2 - L1 * L1) / (2.0 * d * L2))))
    a1 = phi - de
    gam = phi + dg
    return a1 - A1_REST, (gam - a1) - A2_REST, (sig - gam) - A3_REST


def local_delta_rotation(arm_eval, bone_name, parent_name):
    rest = arm_eval.data.bones[bone_name].matrix_local
    pose = arm_eval.pose.bones[bone_name].matrix
    if parent_name is None:
        return (rest.inverted() @ pose).to_quaternion()
    parent_rest = arm_eval.data.bones[parent_name].matrix_local
    parent_pose = arm_eval.pose.bones[parent_name].matrix
    return (rest.inverted() @ parent_rest @ parent_pose.inverted() @ pose).to_quaternion()


def animate(scene, arm, target, fingers, cube):
    pbs = arm.pose.bones
    target.rotation_mode = "QUATERNION"
    prev_q = None
    for f in range(FRAME_START, FRAME_END + 1):
        az, r, z, delta, gap = state_at(f)
        m = target_matrix(az, r, z, delta)
        q = m.to_quaternion()
        if prev_q is not None and q.dot(prev_q) < 0.0:
            q.negate()
        prev_q = q.copy()
        target.location = m.translation
        target.rotation_quaternion = q
        target.keyframe_insert("location", frame=f)
        target.keyframe_insert("rotation_quaternion", frame=f)
        for side, finger in fingers:
            finger.location.x = side * gap * 0.5
            finger.keyframe_insert("location", index=0, frame=f)
        if f <= 22:
            cube.location = (PICK_XY[0], PICK_XY[1], Z_GRASP)
        elif f >= 74:
            cube.location = (PLACE_XY[0], PLACE_XY[1], Z_PLACE)
        else:
            c = tcp_world(az, r, z)
            cube.location = (c.x, c.y, c.z)
        cube.keyframe_insert("location", frame=f)

    # Bake the IK-solved pose into FK rotation keys on the four bones so the
    # glTF exporter carries the bone motion (glTF has no IK constraints).
    chain = (("Base", None), ("Shoulder", "Base"), ("Elbow", "Shoulder"), ("Wrist", "Elbow"))
    prev_euler = {}
    for f in range(FRAME_START, FRAME_END + 1):
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        arm_eval = arm.evaluated_get(dg)
        for name, parent in chain:
            q = local_delta_rotation(arm_eval, name, parent)
            e = q.to_euler("XYZ", prev_euler[name]) if name in prev_euler else q.to_euler("XYZ")
            prev_euler[name] = e
            pbs[name].rotation_euler = e
            pbs[name].keyframe_insert("rotation_euler", frame=f)

    # Linear interpolation on every keyed channel.
    for obj in (target, fingers[0][1], fingers[1][1], cube, arm):
        ad = obj.animation_data
        if ad is None or ad.action is None:
            continue
        action = ad.action
        slot = ad.action_slot
        for fc in action.layers[0].strips[0].channelbag(slot).fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()
    scene.frame_set(FRAME_START)


# ----------------------------------------------------------------------------- studio
def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_studio(coll):
    # Dark cyclorama sweep: floor at z = -0.046, curving up into a back wall behind the robot.
    prof = [(-14.0, -0.046), (2.6, -0.046)]
    radius = 2.8
    for i in range(1, 17):
        t = (math.pi * 0.5) * i / 16.0
        prof.append((2.6 + radius * math.sin(t), -0.046 + radius * (1.0 - math.cos(t))))
    prof.append((5.4, 16.0))
    xs = [-18.0, -12.0, -6.0, 0.0, 6.0, 12.0, 18.0]
    verts, faces = [], []
    for y, z in prof:
        for x in xs:
            verts.append((x, y, z))
    for i in range(len(prof) - 1):
        for j in range(len(xs) - 1):
            a = i * len(xs) + j
            b = i * len(xs) + j + 1
            c = (i + 1) * len(xs) + j + 1
            d = (i + 1) * len(xs) + j
            faces.append((a, b, c, d))
    mesh = bpy.data.meshes.new("Studio_Backdrop")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.set_sharp_from_angle(angle=R(70.0))
    mesh.materials.append(MATS["Studio_Backdrop"])
    backdrop = bpy.data.objects.new("Studio_Backdrop", mesh)
    coll.objects.link(backdrop)

    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.022, 0.027, 0.040, 1.0)
    bg.inputs["Strength"].default_value = 0.22

    def add_area(name, loc, target, energy, color, size, size_y=None):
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

    def add_spot(name, loc, target, energy, color, size_deg, blend=0.9, radius=0.5):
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

    add_area("Light_Key", (-2.3, -2.9, 3.0), (0.0, -0.25, 0.45), 460.0, (1.0, 0.92, 0.82), 2.2)
    add_area("Light_Fill", (3.2, -2.6, 1.7), (0.0, -0.2, 0.45), 90.0, (0.72, 0.83, 1.0), 2.6)
    add_spot("Light_RimWarm", (-2.4, 2.6, 2.6), (0.0, -0.05, 0.60), 900.0, (1.0, 0.70, 0.42), 58.0, 0.8, 0.6)
    add_area("Light_RimCool", (2.3, 2.2, 2.1), (0.05, -0.2, 0.55), 420.0, (0.52, 0.70, 1.0), 1.4)
    add_area("Light_Top", (0.0, -0.4, 3.4), (0.0, -0.3, 0.3), 130.0, (1.0, 0.96, 0.90), 2.6)
    add_area("Light_Backdrop", (0.0, 3.6, 1.8), (0.0, 5.4, 2.2), 110.0, (0.42, 0.55, 0.95), 4.0)
    add_area("Light_Strip", (0.0, -3.4, 0.75), (0.0, -0.3, 0.45), 55.0, (1.0, 0.94, 0.88), 1.6, 0.35)

    def add_camera(name, az_deg, el_deg, dist, target, lens, res_x, res_y, exposure=0.0, frame=1):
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
        obj["res_x"] = res_x
        obj["res_y"] = res_y
        obj["exposure"] = exposure
        obj["frame"] = frame
        return obj

    add_camera("Cam_Hero", -8.0, 14.0, 3.20, (0.02, -0.27, 0.42), 59.0, 1600, 1000, 0.10, 36)
    add_camera("Cam_Detail", 20.0, 9.0, 1.05, (0.286, -0.458, 0.40), 62.0, 1600, 1000, 0.15, 78)
    add_camera("Cam_Pick", -34.0, 14.0, 1.05, (-0.345, -0.441, 0.115), 62.0, 1600, 1000, 0.1, 20)
    add_camera("Cam_Arm", -36.0, 10.0, 2.15, (0.0, -0.22, 0.55), 62.0, 1600, 1000, 0.10, 46)
    add_camera("Cam_Front", 0.0, 3.0, 3.9, (0.0, -0.26, 0.40), 55.0, 1600, 1000, 0.0, 46)

    top = bpy.data.cameras.new("Cam_Top")
    top.type = "ORTHO"
    top.ortho_scale = 2.35
    top.clip_start = 0.1
    top_obj = bpy.data.objects.new("Cam_Top", top)
    coll.objects.link(top_obj)
    top_obj.location = (0.0, FLOOR_CY, 6.0)
    top_obj.rotation_euler = (0.0, 0.0, 0.0)
    top_obj["res_x"] = 1600
    top_obj["res_y"] = 1000
    top_obj["exposure"] = 0.0
    top_obj["frame"] = 38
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
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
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
                       bpy.data.cameras, bpy.data.actions, bpy.data.worlds, bpy.data.armatures):
        for block in list(datablocks):
            datablocks.remove(block)


def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "PickAndPlace_120f"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    cell = bpy.data.collections.new("PickPlaceCell")
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(cell)
    scene.collection.children.link(studio)

    build_materials()
    build_floor(cell)
    build_base_mount(cell)
    build_pedestal(cell)
    cube = build_cube(cell)

    turret = build_base_turret(cell)
    upper = build_upper_arm(cell)
    upper.data.transform(M_UPPER_REST)
    upper.data.update()
    forearm = build_forearm(cell)
    forearm.data.transform(M_FOREARM_REST)
    forearm.data.update()
    gripper = build_gripper_body(cell)
    finger_l = build_finger(cell, "Gripper_FingerL", -1)
    finger_r = build_finger(cell, "Gripper_FingerR", +1)

    target = bpy.data.objects.new("Target_Gripper", None)
    cell.objects.link(target)
    target.empty_display_type = "ARROWS"
    target.empty_display_size = 0.085
    target.location = tcp_world(AZ_PICK, R_PICK, Z_HOME)

    arm = make_armature(cell, target)
    bind_to_bone(turret, arm, "Base")
    bind_to_bone(upper, arm, "Shoulder")
    bind_to_bone(forearm, arm, "Elbow")
    bind_to_bone(gripper, arm, "Wrist")
    bind_to_bone(finger_l, arm, "Wrist", Matrix.Translation((-GAP_OPEN * 0.5, TCP.y, TCP.z)))
    bind_to_bone(finger_r, arm, "Wrist", Matrix.Translation((GAP_OPEN * 0.5, TCP.y, TCP.z)))

    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    animate(scene, arm, target, [(-1.0, finger_l), (1.0, finger_r)], cube)

    build_studio(studio)
    configure_render()

    out_path = os.path.join(ROOT, "scene.blend")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=out_path)

    # Console summary.
    dg = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    for obj in cell.all_objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dg)
        mesh = ev.to_mesh()
        mesh.calc_loop_triangles()
        total_tris += len(mesh.loop_triangles)
        ev.to_mesh_clear()
    print("SAVED", out_path)
    print("CELL_OBJECTS", [(o.name, o.type) for o in cell.all_objects])
    print("TRIS", total_tris)
    print("TIMELINE", scene.frame_start, scene.frame_end, "fps", scene.render.fps)


if __name__ == "__main__":
    main()
