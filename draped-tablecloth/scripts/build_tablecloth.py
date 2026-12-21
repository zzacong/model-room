"""Procedural build of the Draped Tablecloth scene.

Run:  Blender -b --factory-startup --python scripts/build_tablecloth.py

Phases
  1. reset the file, create the DrapedTablecloth / Studio / Simulation collections
  2. build the round oak table (80 cm top, 75 cm tall, four tapered splayed legs)
  3. build the flat 140 cm square gingham cloth 4 cm above the table, give the
     table Collision modifiers, bake the Cloth simulation and apply the mesh
     from the settled frame
  4. seat the ceramic bowl on the measured draped surface and nestle three
     apples inside it
  5. studio sweep, lights, cameras, render defaults; save scene.blend and
     assets/simulation_report.json

Textures are produced beforehand by scripts/make_textures.py.
"""
import json
import hashlib
import math
import os
import time

import bpy
import bmesh
import numpy as np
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
REPORT_PATH = os.path.join(ROOT, "assets", "simulation_report.json")

# ----------------------------------------------------------------------------- dimensions (metres)
TABLE_DIAMETER = 0.800
TABLE_TOP_Z = 0.750
TABLE_TOP_THICK = 0.036
TABLE_TOP_UNDER = TABLE_TOP_Z - TABLE_TOP_THICK  # 0.714
TOP_EDGE_RADIUS = 0.018  # bullnose: widest point 0.400 at mid thickness
TOP_FLAT_RADIUS = TABLE_DIAMETER / 2 - TOP_EDGE_RADIUS  # 0.382

APRON_R_OUT = 0.335
APRON_R_IN = 0.310
APRON_Z_BOT = 0.640

LEG_TOP_CENTER = 0.250
LEG_BOTTOM_CENTER = 0.292
LEG_TOP_HALF = 0.028
LEG_BOTTOM_HALF = 0.0165
LEG_CHAMFER = 0.0035

WOOD_PLANE = 0.86  # metres spanned by one wood tile

CLOTH_SIZE = 1.40
CLOTH_CHECKS = 28
CLOTH_START_Z = TABLE_TOP_Z + 0.040
CLOTH_GRID = 100
CLOTH_YAW_DEG = 4.0
CLOTH_OFFSET = (0.006, -0.005)

COLLIDER_THICKNESS_OUTER = 0.0015
COLLIDER_FRICTION = 14.0

FPS = 24
SIM_FRAME_START = 1
SIM_FRAME_END = 200
# Settled = from this frame to the end of the bake every vertex step stays under
# 1.0 mm/frame (24 mm/s) and the whole-sheet RMS step stays under 0.06 mm/frame.
SETTLE_MAX_STEP_TOL = 0.0010
SETTLE_RMS_STEP_TOL = 0.00006
MIN_TAIL_FRAMES = 24

# ----------------------------------------------------------------------------- bowl + apples
BOWL_CENTER_XY = (-0.038, 0.032)
BOWL_CLEARANCE = 0.0004  # 0.4 mm air gap between the foot ring and the cloth top
BOWL_HEIGHT = 0.085
BOWL_RIM_INNER = 0.094
BOWL_SPHERE_RC = 0.10075  # inner wall is a spherical bowl
BOWL_APEX_Z = 0.0170  # inner bottom height above the foot plane
BOWL_R_MAX = 0.1085

APPLE_RADIUS = 0.0395
APPLE_HEIGHT = 0.076
APPLE_GAP = 0.0006

# name, material key, radius, place radius around bowl axis, azimuth deg, yaw deg, tilt (deg), leaf, stem lean
APPLES = [
    ("Apple_1", "red", 0.0398, 0.0470, 298.0, 22.0, (3.0, -2.0), True, (-0.010, 0.004)),
    ("Apple_2", "blush", 0.0386, 0.0458, 60.0, 140.0, (-2.0, 2.5), False, (0.008, -0.006)),
    ("Apple_3", "red", 0.0406, 0.0478, 182.0, 250.0, (1.5, 3.0), True, (0.005, 0.009)),
]


def R(deg):
    return math.radians(deg)


# ----------------------------------------------------------------------------- scene reset
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for coll in list(bpy.data.collections):
    bpy.data.collections.remove(coll)
for block in (
    bpy.data.meshes,
    bpy.data.curves,
    bpy.data.materials,
    bpy.data.lights,
    bpy.data.cameras,
    bpy.data.worlds,
    bpy.data.images,
    bpy.data.textures,
):
    for item in list(block):
        block.remove(item)

scene = bpy.context.scene
scene.name = "DrapedTablecloth"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"
scene.render.fps = FPS
scene.render.fps_base = 1.0
scene.frame_start = SIM_FRAME_START
scene.frame_end = SIM_FRAME_END
scene.frame_set(SIM_FRAME_START)


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


C_ROOT = new_collection("DrapedTablecloth", scene.collection)
C_TABLE = new_collection("Table", C_ROOT)
C_CLOTH = new_collection("Cloth", C_ROOT)
C_DECOR = new_collection("Decor", C_ROOT)
C_STUDIO = new_collection("Studio", scene.collection)
C_SIM = new_collection("Simulation", scene.collection)

# ----------------------------------------------------------------------------- materials
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def principled(name, rgb255, roughness, metallic=0.0, specular=0.5, coat=0.0, coat_roughness=0.2,
               ior=1.45, sheen=0.0, sheen_roughness=0.5, double_sided=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    col = srgb(*rgb255)
    bsdf.inputs["Base Color"].default_value = col
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if sheen > 0.0:
        bsdf.inputs["Sheen Weight"].default_value = sheen
        bsdf.inputs["Sheen Roughness"].default_value = sheen_roughness
    mat.diffuse_color = col
    mat.use_backface_culling = not double_sided
    return mat


def load_image(filename, non_color=False):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def textured_material(name, filename, roughness, specular=0.5, coat=0.0, coat_roughness=0.2,
                      sheen=0.0, sheen_roughness=0.5, ior=1.45, tint=None, double_sided=False):
    mat = principled(name, tint or (255, 255, 255), roughness, 0.0, specular, coat, coat_roughness,
                     ior, sheen, sheen_roughness)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.label = f"Image {filename}"
    tex.location = (-420, 180)
    tex.image = load_image(filename)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    mat.use_backface_culling = not double_sided
    return mat


MAT_WOOD = textured_material("Wood_Oak", "wood_oak.jpg", 0.36, specular=0.5, coat=0.14, coat_roughness=0.22)
# No sheen: glTF writes a white sheenColorFactor that washes the gingham out under the viewer's studio light.
MAT_CLOTH = textured_material("Cloth_Gingham", "cloth_gingham.jpg", 0.92, specular=0.30, double_sided=True)
MAT_CERAMIC_TEAL = principled("Ceramic_Glaze_Teal", (16, 74, 90), 0.17, specular=0.5, coat=0.6, coat_roughness=0.04)
MAT_CERAMIC_CREAM = principled("Ceramic_Glaze_Cream", (226, 214, 192), 0.19, specular=0.5, coat=0.45, coat_roughness=0.05)
MAT_CERAMIC_CLAY = principled("Ceramic_Foot_Clay", (190, 168, 140), 0.72, specular=0.35)
MAT_APPLE_RED = textured_material("Apple_Red", "apple_red.jpg", 0.36, specular=0.45, coat=0.15, coat_roughness=0.14)
MAT_APPLE_BLUSH = textured_material("Apple_Blush", "apple_blush.jpg", 0.37, specular=0.45, coat=0.14, coat_roughness=0.14)
MAT_APPLE_STEM = principled("Apple_Stem", (82, 55, 34), 0.82, specular=0.35)
MAT_APPLE_LEAF = principled("Apple_Leaf", (68, 108, 42), 0.52, specular=0.45, double_sided=True)
MAT_SWEEP = principled("Studio_Sweep", (186, 174, 160), 0.9, specular=0.25)

# ----------------------------------------------------------------------------- mesh helpers
def build_mesh(name, verts, faces, collection, materials, face_uvs=None, face_mats=None,
               smooth=True, sharp_angle=38.0, recalc=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for mat in materials:
        mesh.materials.append(mat)
    if face_mats is not None:
        for poly, mat_index in zip(mesh.polygons, face_mats):
            poly.material_index = mat_index
    if face_uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        for poly, uvs in zip(mesh.polygons, face_uvs):
            for loop_index, uv in zip(poly.loop_indices, uvs):
                layer.data[loop_index].uv = uv
    mesh.update()
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
    if smooth:
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=R(sharp_angle))
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def revolve(name, profile, segments, collection, materials, ring_material=None, uv_fn=None,
            smooth=True, sharp_angle=40.0, closed_profile=True, angle_offset=0.0):
    """Lathe a (r, z) profile around Z. Axis points (r=0) become single poles.

    uv_fn(r, z, angle, ring_index, ring_pair) receives the un-modulo angle so
    the seam column can run continuously from u at 2*pi instead of wrapping.
    """
    verts = []
    rings = []
    for (r, z) in profile:
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            idx = []
            for s in range(segments):
                a = 2.0 * math.pi * s / segments + angle_offset
                idx.append(len(verts))
                verts.append((r * math.cos(a), r * math.sin(a), z))
            rings.append(idx)
    faces, face_uvs, face_mats = [], [], []
    n = len(profile)
    pairs = [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed_profile else [])
    for (i0, i1) in pairs:
        A, B = rings[i0], rings[i1]
        (r0, z0), (r1, z1) = profile[i0], profile[i1]
        mat_i = ring_material[i0] if ring_material is not None else 0
        for s in range(segments):
            s2 = (s + 1) % segments
            a0 = 2.0 * math.pi * s / segments + angle_offset
            a1 = 2.0 * math.pi * (s + 1) / segments + angle_offset
            am = (a0 + a1) * 0.5
            if len(A) == 1 and len(B) == 1:
                continue
            if len(A) == 1:
                face = (A[0], B[s2], B[s])
                corners = [(r0, z0, am, i0), (r1, z1, a1, i1), (r1, z1, a0, i1)]
            elif len(B) == 1:
                face = (A[s], A[s2], B[0])
                corners = [(r0, z0, a0, i0), (r0, z0, a1, i0), (r1, z1, am, i1)]
            else:
                face = (A[s], A[s2], B[s2], B[s])
                corners = [(r0, z0, a0, i0), (r0, z0, a1, i0), (r1, z1, a1, i1), (r1, z1, a0, i1)]
            faces.append(face)
            face_mats.append(mat_i)
            if uv_fn is not None:
                face_uvs.append([uv_fn(r, z, ang, ri, (i0, i1)) for (r, z, ang, ri) in corners])
    return build_mesh(name, verts, faces, collection, materials, face_uvs=face_uvs, face_mats=face_mats,
                      smooth=smooth, sharp_angle=sharp_angle)


def catmull_rom(points, samples_per_segment):
    pts = [np.asarray(p, dtype=np.float64) for p in points]
    out = []
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[i - 1] if i > 0 else 2.0 * pts[0] - pts[1]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < n else 2.0 * pts[-1] - pts[-2]
        for k in range(samples_per_segment):
            t = k / samples_per_segment
            t2, t3 = t * t, t * t * t
            out.append(
                0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                       + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
            )
    out.append(pts[-1])
    return out


# ----------------------------------------------------------------------------- table
def build_table_top():
    profile = [(0.0, TABLE_TOP_UNDER), (0.10, TABLE_TOP_UNDER), (0.20, TABLE_TOP_UNDER),
               (0.30, TABLE_TOP_UNDER), (TOP_FLAT_RADIUS, TABLE_TOP_UNDER)]
    arc_steps = 16
    for k in range(1, arc_steps + 1):
        a = -math.pi / 2 + math.pi * k / arc_steps
        profile.append((TOP_FLAT_RADIUS + TOP_EDGE_RADIUS * math.cos(a),
                        (TABLE_TOP_UNDER + TABLE_TOP_Z) * 0.5 + TOP_EDGE_RADIUS * math.sin(a)))
    last_arc_ring = len(profile) - 1
    profile += [(0.30, TABLE_TOP_Z), (0.20, TABLE_TOP_Z), (0.10, TABLE_TOP_Z), (0.0, TABLE_TOP_Z)]

    def uv(r, z, ang, ring_i, pair):
        # Bottom flat (rings 0-4), bullnose rim (4-20), top flat (20-24).
        if pair[0] < 4 or pair[0] >= last_arc_ring:
            return (0.5 + r * math.cos(ang) / WOOD_PLANE, 0.5 + r * math.sin(ang) / WOOD_PLANE)
        # Rim: three whole grain tiles around the bullnose so the seam is periodic.
        return (0.5 + (ang + math.pi) / (2.0 * math.pi) * 3.0, 0.30 + z / WOOD_PLANE)

    return revolve("Table_Top", profile, 96, C_TABLE, [MAT_WOOD], uv_fn=uv, sharp_angle=60.0)


def build_apron():
    profile = [(APRON_R_IN, APRON_Z_BOT), (0.324, APRON_Z_BOT)]
    for k in range(1, 6):  # quarter-round outer bottom edge
        a = -math.pi / 2 + (math.pi / 2) * k / 5
        profile.append((0.326 + 0.009 * math.cos(a), APRON_Z_BOT + 0.009 + 0.009 * math.sin(a)))
    profile += [(APRON_R_OUT, 0.680), (APRON_R_OUT, 0.700), (0.334, 0.708), (0.332, 0.714), (APRON_R_IN, 0.714)]

    def uv(r, z, ang, ring_i, pair):
        return (0.30 + (ang + math.pi) / (2.0 * math.pi), 0.56 + z / WOOD_PLANE)

    return revolve("Table_Apron", profile, 96, C_TABLE, [MAT_WOOD], uv_fn=uv, sharp_angle=50.0)


def build_legs():
    diagonals = [
        ("Table_Leg_A", 1.0, 1.0, 0.00),
        ("Table_Leg_B", -1.0, 1.0, 0.21),
        ("Table_Leg_C", -1.0, -1.0, 0.43),
        ("Table_Leg_D", 1.0, -1.0, 0.64),
    ]
    z_levels = [0.0, 0.045, 0.11, 0.19, 0.28, 0.38, 0.48, 0.57, 0.64, 0.69, TABLE_TOP_UNDER]
    legs = []
    for name, sx, sy, u_off in diagonals:
        h = LEG_TOP_HALF
        c = min(LEG_CHAMFER, h * 0.5)
        outline = [(-h + c, -h), (h - c, -h), (h, -h + c), (h, h - c),
                   (h - c, h), (-h + c, h), (-h, h - c), (-h, -h + c)]
        ring_len = len(outline)
        verts, per_ring_uv = [], []
        for z in z_levels:
            t = z / TABLE_TOP_UNDER
            half = LEG_BOTTOM_HALF + (LEG_TOP_HALF - LEG_BOTTOM_HALF) * (t ** 0.86)
            chamfer = min(LEG_CHAMFER * (half / LEG_TOP_HALF), half * 0.5)
            cx = sx * (LEG_BOTTOM_CENTER + (LEG_TOP_CENTER - LEG_BOTTOM_CENTER) * t)
            cy = sy * (LEG_BOTTOM_CENTER + (LEG_TOP_CENTER - LEG_BOTTOM_CENTER) * t)
            pts = [(-half + chamfer, -half), (half - chamfer, -half), (half, -half + chamfer),
                   (half, half - chamfer), (half - chamfer, half), (-half + chamfer, half),
                   (-half, half - chamfer), (-half, -half + chamfer)]
            # cumulative perimeter for u
            acc = [0.0]
            for k in range(ring_len):
                x0, y0 = pts[k]
                x1, y1 = pts[(k + 1) % ring_len]
                acc.append(acc[-1] + math.hypot(x1 - x0, y1 - y0))
            for (px, py) in pts:
                verts.append((cx + px, cy + py, z))
            per_ring_uv.append(acc)
        faces, face_uvs = [], []
        nr = len(z_levels)
        for r in range(nr - 1):
            z0, z1 = z_levels[r], z_levels[r + 1]
            for k in range(ring_len):
                k2 = (k + 1) % ring_len
                a, b = r * ring_len + k, r * ring_len + k2
                c2, d = (r + 1) * ring_len + k2, (r + 1) * ring_len + k
                faces.append((a, b, c2, d))
                ua = u_off + per_ring_uv[r][k] / WOOD_PLANE * 0.5
                ub = u_off + per_ring_uv[r][k + 1] / WOOD_PLANE * 0.5
                va = 0.05 + z0 / WOOD_PLANE
                vb = 0.05 + z1 / WOOD_PLANE
                face_uvs.append([(ua, va), (ub, va), (ub, vb), (ua, vb)])
        # caps (bottom, top)
        bot = list(range(ring_len))
        top = list(range((nr - 1) * ring_len, nr * ring_len))
        cx0, cy0 = sx * LEG_BOTTOM_CENTER, sy * LEG_BOTTOM_CENTER
        cx1, cy1 = sx * LEG_TOP_CENTER, sy * LEG_TOP_CENTER
        cxcap = cx0 + (cx1 - cx0) * 0.0
        cycap = cy0 + (cy1 - cy0) * 0.0
        cap_uv = lambda x, y, cx, cy: (0.5 + (x - cx) / WOOD_PLANE, 0.5 + (y - cy) / WOOD_PLANE)
        faces.append(tuple(reversed(bot)))
        face_uvs.append([cap_uv(verts[i][0], verts[i][1], cx0, cy0) for i in reversed(bot)])
        faces.append(tuple(top))
        face_uvs.append([cap_uv(verts[i][0], verts[i][1], cx1, cy1) for i in top])
        legs.append(build_mesh(name, verts, faces, C_TABLE, [MAT_WOOD], face_uvs=face_uvs, sharp_angle=30.0))
    return legs


table_parts = []
table_parts.append(build_table_top())
table_parts.append(build_apron())
table_parts.extend(build_legs())

# Every table part is a collision object for the cloth simulation.
for obj in table_parts:
    cm = obj.modifiers.new("Collision", "COLLISION")
    obj.collision.thickness_outer = COLLIDER_THICKNESS_OUTER
    obj.collision.thickness_inner = 0.01
    obj.collision.cloth_friction = COLLIDER_FRICTION
    obj.collision.friction_factor = 0.0
    obj.collision.damping_factor = 0.0
    obj.collision.damping = 0.2
    obj["sim_collider"] = True
    obj["thickness_outer_m"] = COLLIDER_THICKNESS_OUTER

# ----------------------------------------------------------------------------- cloth (flat start)
def cloth_grid_vertices(n, size, z, yaw, offset):
    ca, sa = math.cos(yaw), math.sin(yaw)
    out = []
    for j in range(n + 1):
        for i in range(n + 1):
            lx = (i / n - 0.5) * size
            ly = (j / n - 0.5) * size
            out.append((lx * ca - ly * sa + offset[0], lx * sa + ly * ca + offset[1], z))
    return out


def build_cloth_mesh(name, n, size, z, yaw, offset):
    verts = cloth_grid_vertices(n, size, z, yaw, offset)
    faces, uvs_per_face = [], []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            faces.append((a, a + 1, a + n + 2, a + n + 1))
            uvs_per_face.append([(i / n, j / n), ((i + 1) / n, j / n),
                                 ((i + 1) / n, (j + 1) / n), (i / n, (j + 1) / n)])
    obj = build_mesh(name, verts, faces, C_SIM, [MAT_CLOTH], face_uvs=uvs_per_face, smooth=True, sharp_angle=180.0,
                     recalc=False)
    obj["cloth_size_m"] = size
    obj["cloth_checks"] = CLOTH_CHECKS
    obj["uv_span_m"] = size
    return obj


cloth_flat = build_cloth_mesh("Cloth_StartFlat", CLOTH_GRID, CLOTH_SIZE, CLOTH_START_Z, R(CLOTH_YAW_DEG), CLOTH_OFFSET)

draped_mesh = cloth_flat.data.copy()
draped_mesh.name = "Cloth_Draped"
cloth_obj = bpy.data.objects.new("Cloth_Draped", draped_mesh)
C_CLOTH.objects.link(cloth_obj)
cloth_obj["cloth_size_m"] = CLOTH_SIZE
cloth_obj["cloth_checks"] = CLOTH_CHECKS
cloth_obj["uv_span_m"] = CLOTH_SIZE

cloth_mod = cloth_obj.modifiers.new("Cloth", "CLOTH")
cs = cloth_mod.settings
cs.quality = 10
cs.mass = 0.35
cs.air_damping = 10.0
cs.time_scale = 0.6
cs.tension_stiffness = 30.0
cs.compression_stiffness = 30.0
cs.shear_stiffness = 14.0
cs.bending_stiffness = 0.5
cs.tension_damping = 6.0
cs.compression_damping = 6.0
cs.shear_damping = 6.0
cs.bending_damping = 1.5
cs.bending_model = "ANGULAR"
cc = cloth_mod.collision_settings
cc.use_collision = True
cc.distance_min = 0.002
cc.friction = 8.0
cc.damping = 0.2
cc.collision_quality = 3
cc.use_self_collision = True
cc.self_distance_min = 0.004
cc.self_friction = 6.0
cc.self_impulse_clamp = 0.0
cloth_mod.point_cache.frame_start = SIM_FRAME_START
cloth_mod.point_cache.frame_end = SIM_FRAME_END
cloth_mod.point_cache.frame_step = 1
cloth_settings_snapshot = {
    "quality": cs.quality, "mass": cs.mass, "air_damping": cs.air_damping, "time_scale": cs.time_scale,
    "tension_stiffness": cs.tension_stiffness, "compression_stiffness": cs.compression_stiffness,
    "shear_stiffness": cs.shear_stiffness, "bending_stiffness": cs.bending_stiffness,
    "tension_damping": cs.tension_damping, "compression_damping": cs.compression_damping,
    "shear_damping": cs.shear_damping, "bending_damping": cs.bending_damping, "bending_model": cs.bending_model,
    "collision_distance_min": cc.distance_min, "collision_friction": cc.friction,
    "collision_damping": cc.damping, "collision_quality": cc.collision_quality,
    "use_self_collision": cc.use_self_collision, "self_distance_min": cc.self_distance_min,
    "self_friction": cc.self_friction, "self_impulse_clamp": cc.self_impulse_clamp,
}


def eval_cloth_coords(frame):
    scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = cloth_obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", coords)
    evaluated.to_mesh_clear()
    return coords.reshape(-1, 3)


# ----------------------------------------------------------------------------- bake the cloth simulation
scene.frame_set(SIM_FRAME_START)
bpy.context.view_layer.update()
for obj in scene.objects:
    obj.select_set(False)
cloth_obj.select_set(True)
bpy.context.view_layer.objects.active = cloth_obj

bake_started = time.time()
bake_result = bpy.ops.ptcache.bake_all(bake=True)
bake_seconds = time.time() - bake_started
baked_ok = bool(cloth_mod.point_cache.is_baked)
bake_info = str(cloth_mod.point_cache.info)
print("BAKE", bake_result, f"{bake_seconds:.1f}s", "is_baked", baked_ok, "info", bake_info)
if not baked_ok:
    raise SystemExit("Cloth bake did not complete")

# Trace every frame of the bake: displacement per frame, height, radius.
trace = []
previous = None
coords_by_frame = {}
for frame in range(SIM_FRAME_START, SIM_FRAME_END + 1):
    coords = eval_cloth_coords(frame)
    coords_by_frame[frame] = coords
    if previous is None:
        step = np.zeros(len(coords))
    else:
        step = np.linalg.norm(coords - previous, axis=1)
    radius = np.hypot(coords[:, 0], coords[:, 1])
    trace.append({
        "frame": frame,
        "max_step_mm": round(float(step.max()) * 1000.0, 4),
        "rms_step_mm": round(float(np.sqrt((step ** 2).mean())) * 1000.0, 4),
        "mean_z_m": round(float(coords[:, 2].mean()), 5),
        "min_z_m": round(float(coords[:, 2].min()), 5),
        "max_radius_m": round(float(radius.max()), 5),
    })
    previous = coords

# Settled frame: earliest frame from which the whole remaining bake holds
# max vertex step <= 1.6 mm/frame and RMS vertex step <= 0.10 mm/frame.
settled_frame = None
for entry in trace[:-MIN_TAIL_FRAMES]:
    f = entry["frame"]
    rest = [t for t in trace if t["frame"] >= f]
    if all(t["max_step_mm"] <= SETTLE_MAX_STEP_TOL * 1000.0 and t["rms_step_mm"] <= SETTLE_RMS_STEP_TOL * 1000.0
           for t in rest):
        settled_frame = f
        break
if settled_frame is None:
    for t in trace[::8]:
        print("TRACE", t)
    raise SystemExit(f"Cloth did not settle within {SIM_FRAME_END} frames; extend the bake")
tail = [t for t in trace if t["frame"] >= settled_frame]
tail_drift = float(np.linalg.norm(coords_by_frame[SIM_FRAME_END] - coords_by_frame[settled_frame], axis=1).max())
tail_mean_z_drift = float(abs(coords_by_frame[SIM_FRAME_END][:, 2].mean() - coords_by_frame[settled_frame][:, 2].mean()))
print("SETTLED_FRAME", settled_frame, "tail_frames", len(tail),
      "tail_max_step_mm", max(t["max_step_mm"] for t in tail),
      "tail_max_rms_step_mm", max(t["rms_step_mm"] for t in tail),
      "tail_drift_mm", round(tail_drift * 1000.0, 3), "min_z_m", tail[-1]["min_z_m"],
      "max_radius_m", tail[-1]["max_radius_m"])

# Apply the settled frame: replace the object's mesh with the evaluated mesh at settled_frame.
scene.frame_set(settled_frame)
depsgraph = bpy.context.evaluated_depsgraph_get()
evaluated = cloth_obj.evaluated_get(depsgraph)
applied_mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
applied_mesh.name = "Cloth_Draped"
old_mesh = cloth_obj.data
cloth_obj.data = applied_mesh
cloth_obj.modifiers.clear()
bpy.data.meshes.remove(old_mesh)
applied_mesh.shade_smooth()
applied_mesh.update()
applied_mesh.calc_loop_triangles()
print("APPLIED Cloth at frame", settled_frame, "verts", len(applied_mesh.vertices),
      "tris", len(applied_mesh.loop_triangles), "uv_layers", [u.name for u in applied_mesh.uv_layers])

applied_coords = np.empty(len(applied_mesh.vertices) * 3, dtype=np.float64)
applied_mesh.vertices.foreach_get("co", applied_coords)
applied_coords = applied_coords.reshape(-1, 3)
frame_coords = coords_by_frame[settled_frame]
apply_delta = float(np.abs(applied_coords - frame_coords).max())
if apply_delta > 1e-5:
    raise SystemExit(f"Applied cloth differs from settled simulation frame by {apply_delta:.6f} m")
applied_sha = hashlib.sha256(np.round(applied_coords, 6).astype(np.float64).tobytes()).hexdigest()

cloth_obj["sim_engine"] = "Blender Cloth solver (headless bake)"
cloth_obj["sim_baked"] = True
cloth_obj["sim_bake_frame_start"] = SIM_FRAME_START
cloth_obj["sim_bake_frame_end"] = SIM_FRAME_END
cloth_obj["sim_settled_frame"] = int(settled_frame)
cloth_obj["sim_start_z_m"] = CLOTH_START_Z
cloth_obj["sim_start_gap_above_table_m"] = CLOTH_START_Z - TABLE_TOP_Z
cloth_obj["sim_grid"] = f"{CLOTH_GRID}x{CLOTH_GRID}"
cloth_obj["sim_colliders"] = ",".join(o.name for o in table_parts)
cloth_obj["sim_tail_max_step_mm"] = round(max(t["max_step_mm"] for t in tail), 4)
cloth_obj["sim_tail_max_rms_step_mm"] = round(max(t["rms_step_mm"] for t in tail), 4)
cloth_obj["sim_tail_drift_mm"] = round(tail_drift * 1000.0, 4)
cloth_obj["sim_fps"] = FPS
cloth_obj["sim_applied_sha256"] = applied_sha

# The flat starting sheet stays in the .blend as hidden provenance; it is never exported.
cloth_flat.hide_render = True
cloth_flat.hide_viewport = False
# ----------------------------------------------------------------------------- bowl
def bowl_inner_z(r):
    r = np.clip(r, 0.0, BOWL_SPHERE_RC - 1e-9)
    return BOWL_APEX_Z + BOWL_SPHERE_RC - np.sqrt(BOWL_SPHERE_RC ** 2 - r ** 2)


def build_bowl_profile():
    TEAL, CREAM, CLAY = 0, 1, 2
    profile, mats = [], []

    def add(r, z, mat):
        profile.append((float(r), float(z)))
        mats.append(mat)

    # underside recess and foot ring sitting on z = 0
    add(0.000, 0.0050, CLAY)
    add(0.020, 0.0050, CLAY)
    add(0.031, 0.0049, CLAY)
    add(0.0358, 0.0030, CLAY)
    add(0.0375, 0.0009, CLAY)
    add(0.0382, 0.0000, CLAY)
    add(0.0425, 0.0000, CLAY)
    add(0.0472, 0.0000, CLAY)
    add(0.0488, 0.0004, TEAL)
    add(0.0500, 0.0018, TEAL)
    # outer wall
    ctrl = [(0.0500, 0.0018), (0.0525, 0.0050), (0.0585, 0.0100), (0.0690, 0.0185),
            (0.0820, 0.0300), (0.0930, 0.0428), (0.1002, 0.0550), (0.1045, 0.0655),
            (0.1065, 0.0730), (0.1060, 0.0778), (0.1040, 0.0802), (0.1010, 0.0815)]
    outer = catmull_rom(ctrl, 4)
    for (r, z) in outer[1:-1]:
        add(r, z, TEAL)
    # rim lip (semicircle, radius 0.0035 centred at r=0.0975, z=0.0815)
    lip_steps = 8
    for k in range(lip_steps + 1):
        a = math.pi * k / lip_steps
        add(0.0975 + 0.0035 * math.cos(a), 0.0815 + 0.0035 * math.sin(a), TEAL if k < lip_steps else CREAM)
    # inner spherical wall from rim to axis
    inner_steps = 30
    for k in range(1, inner_steps + 1):
        r = BOWL_RIM_INNER * (1.0 - k / inner_steps)
        add(r, float(bowl_inner_z(r)), CREAM)
    return profile, mats


def build_bowl():
    profile, mats = build_bowl_profile()
    # Catmull-Rom gave dense outer points; keep the lip + inner part, tag ring materials by radius/z.
    obj = revolve("Bowl_Ceramic", profile, 72, C_DECOR, [MAT_CERAMIC_TEAL, MAT_CERAMIC_CREAM, MAT_CERAMIC_CLAY],
                  ring_material=mats, smooth=True, sharp_angle=50.0, closed_profile=False)
    obj["outer_diameter_m"] = round(2.0 * BOWL_R_MAX, 4)
    obj["height_m"] = BOWL_HEIGHT
    obj["foot_contact_z_m"] = 0.0
    return obj


bowl = build_bowl()

# Seat the bowl on the draped cloth: highest cloth point under the bowl footprint.
bx, by = BOWL_CENTER_XY
cloth_xy_r = np.hypot(applied_coords[:, 0] - bx, applied_coords[:, 1] - by)
footprint = cloth_xy_r <= 0.112
cloth_top_under_bowl = float(applied_coords[footprint, 2].max())
bowl_base_z = cloth_top_under_bowl + BOWL_CLEARANCE
bowl.location = (bx, by, bowl_base_z)
bowl["cloth_top_z_m"] = round(cloth_top_under_bowl, 5)
bowl["contact_gap_m"] = round(bowl_base_z - cloth_top_under_bowl, 5)
bowl["center_xy_m"] = [bx, by]
bpy.context.view_layer.update()
print("BOWL base_z", round(bowl_base_z, 5), "cloth_top_under_bowl", round(cloth_top_under_bowl, 5),
      "gap_mm", round((bowl_base_z - cloth_top_under_bowl) * 1000.0, 3))

# ----------------------------------------------------------------------------- apples
def build_apple_profile(radius, height):
    ctrl = [
        (0.000, 0.085), (0.105, 0.060), (0.245, 0.012), (0.425, 0.000), (0.620, 0.020),
        (0.820, 0.085), (0.950, 0.185), (1.000, 0.300), (0.986, 0.420), (0.932, 0.540),
        (0.836, 0.652), (0.700, 0.748), (0.530, 0.826), (0.368, 0.880), (0.240, 0.902),
        (0.178, 0.886), (0.118, 0.836), (0.060, 0.792), (0.000, 0.776),
    ]
    pts = catmull_rom([(r * radius, z * height) for (r, z) in ctrl], 3)
    pts[0] = (0.0, ctrl[0][1] * height)
    pts[-1] = (0.0, ctrl[-1][1] * height)
    return pts


def build_apple_mesh(name, radius, height, yaw_phase):
    profile = build_apple_profile(radius, height)
    # v coordinate = normalised chord length along the profile
    seg = [0.0]
    for i in range(1, len(profile)):
        seg.append(seg[-1] + math.hypot(profile[i][0] - profile[i - 1][0], profile[i][1] - profile[i - 1][1]))
    total = seg[-1]
    v_at = [s / total for s in seg]

    def uv(r, z, ang, ring_i, pair):
        return (ang / (2.0 * math.pi), v_at[ring_i])

    segments = 48
    obj = revolve(name, profile, segments, C_DECOR, [MAT_APPLE_RED], uv_fn=uv, smooth=True, sharp_angle=60.0,
                  closed_profile=False)
    # Gentle five-lobed asymmetry that fades out at the stem and calyx poles.
    mesh = obj.data
    z_top = profile[-1][1]
    max_z = max(z for (_, z) in profile)
    for v in mesh.vertices:
        r = math.hypot(v.co.x, v.co.y)
        if r < 1e-7:
            continue
        t = min(max(v.co.z / max_z, 0.0), 1.0)
        amp = 0.016 * math.sin(math.pi * t) ** 1.2
        f = 1.0 + amp * math.cos(5.0 * math.atan2(v.co.y, v.co.x) + yaw_phase)
        v.co.x *= f
        v.co.y *= f
    mesh.update()
    return obj


def bowl_top_height(r):
    """Height of the highest ceramic surface at radius r (bowl-local z)."""
    r = np.asarray(r, dtype=np.float64)
    z = np.full_like(r, -1.0)
    inner = r <= BOWL_RIM_INNER
    z[inner] = bowl_inner_z(r[inner])
    lip = (r > BOWL_RIM_INNER) & (r <= 0.1010)
    rr = np.clip(r[lip], 0.0975, 0.1010)
    z[lip] = 0.0815 + np.sqrt(np.clip(0.0035 ** 2 - (rr - 0.0975) ** 2, 0.0, None))
    outer = (r > 0.1010) & (r <= BOWL_R_MAX + 0.002)
    z[outer] = 0.0790  # generous lip-side height for the sliver just outside the rim
    return z


def apple_world_verts(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mw = evaluated.matrix_world
    coords = np.array([tuple(mw @ v.co) for v in mesh.vertices], dtype=np.float64)
    evaluated.to_mesh_clear()
    return coords


def build_stem(apple_obj, name, lean):
    """Curved tapered stem in world coordinates, rising from the apple's stem cavity."""
    top_z = APPLE_HEIGHT * 0.776
    base = Vector((0.0, 0.0, top_z - 0.0035))
    path_local = [
        base,
        base + Vector((0.0, 0.0, 0.0048)),
        base + Vector((lean[0] * 0.30, lean[1] * 0.30, 0.0100)),
        base + Vector((lean[0] * 0.66, lean[1] * 0.66, 0.0148)),
        base + Vector((lean[0], lean[1], 0.0188)),
    ]
    radii = [0.0020, 0.0017, 0.0015, 0.00135, 0.0016]
    seg = 10
    mw = apple_obj.matrix_world
    pts = [mw @ p for p in path_local]
    scale_r = apple_obj.get("shape_scale", 1.0)
    rings, verts = [], []
    for i, p in enumerate(pts):
        if i == 0:
            tangent = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            tangent = (pts[-1] - pts[-2]).normalized()
        else:
            tangent = (pts[i + 1] - pts[i - 1]).normalized()
        side = tangent.cross(Vector((0.3, 0.9, 0.1))).normalized()
        up = side.cross(tangent).normalized()
        ring = []
        for s in range(seg):
            a = 2.0 * math.pi * s / seg
            pnt = p + (side * math.cos(a) + up * math.sin(a)) * radii[i] * scale_r
            ring.append(len(verts))
            verts.append(tuple(pnt))
        rings.append(ring)
    faces = []
    for i in range(len(rings) - 1):
        for s in range(seg):
            s2 = (s + 1) % seg
            faces.append((rings[i][s], rings[i][s2], rings[i + 1][s2], rings[i + 1][s]))
    faces.append(tuple(reversed(rings[0])))
    faces.append(tuple(rings[-1]))
    return build_mesh(name, verts, faces, C_DECOR, [MAT_APPLE_STEM], smooth=True, sharp_angle=60.0)


def build_leaf(apple_obj, name, azimuth_deg, lift_deg, length=0.034, half_width=0.0062):
    """Curved, folded leaf attached near the stem, built in world coordinates."""
    mw = apple_obj.matrix_world
    scale = apple_obj.get("shape_scale", 1.0)
    rows, cols = 12, 4  # cols across each half
    verts, faces = [], []

    def leaf_point(t, s):
        # t in [0,1] along the midrib, s in [-1,1] across
        w = half_width * scale * (math.sin(math.pi * t) ** 0.72) * (1.0 + 0.10 * math.sin(math.pi * t * 2.0))
        x = t * length * scale
        y = s * w
        z = 0.16 * x + 0.42 * x * x / max(length * scale, 1e-6) + 0.0020 * scale * abs(s) * math.sin(math.pi * t) ** 0.6
        if s > 0:
            z += 0.0012 * scale * math.sin(math.pi * s) * math.sin(math.pi * t)
        return Vector((x, y, z))

    grid = []
    for r in range(rows + 1):
        t = r / rows
        row = []
        for c in range(cols * 2 + 1):
            s = (c - cols) / cols
            local = leaf_point(t, s)
            # orient: leaf local +x points along azimuth, tilted up by lift
            az, lift = R(azimuth_deg), R(lift_deg)
            dirv = Vector((math.cos(az) * math.cos(lift), math.sin(az) * math.cos(lift), math.sin(lift)))
            sidev = Vector((-math.sin(az), math.cos(az), 0.0))
            upv = dirv.cross(sidev) * -1.0
            local_w = dirv * local.x + sidev * local.y + Vector((0.0, 0.0, 1.0)) * local.z
            # attach near the stem base in apple-local coordinates
            anchor_local = Vector((0.0, 0.0, APPLE_HEIGHT * 0.80)) + dirv * 0.0012
            p = mw @ (anchor_local + local_w)
            row.append(len(verts))
            verts.append(tuple(p))
        grid.append(row)
    for r in range(rows):
        for c in range(cols * 2):
            a, b = grid[r][c], grid[r][c + 1]
            d, e = grid[r + 1][c], grid[r + 1][c + 1]
            faces.append((a, d, e, b))
    leaf = build_mesh(name, verts, faces, C_DECOR, [MAT_APPLE_LEAF], smooth=True, sharp_angle=70.0, recalc=False)
    leaf["double_sided"] = True
    return leaf


apple_objs = []
apple_report = []
for idx, (name, mat_key, radius, place_r, az_deg, yaw_deg, tilt, with_leaf, lean) in enumerate(APPLES):
    scale = radius / APPLE_RADIUS
    apple = build_apple_mesh(name, APPLE_RADIUS, APPLE_HEIGHT, yaw_phase=idx * 1.9 + 0.4)
    apple.data.materials.clear()
    apple.data.materials.append(MAT_APPLE_RED if mat_key == "red" else MAT_APPLE_BLUSH)
    for poly in apple.data.polygons:
        poly.material_index = 0
    apple["shape_scale"] = scale
    apple["apple_radius_m"] = radius
    az = R(az_deg)
    ax, ay = place_r * math.cos(az), place_r * math.sin(az)
    # First guess: the apple's equator centre sits on the inner bowl sphere
    # offset by its radius; the measured clearance pass below makes it exact.
    equator_z = BOWL_APEX_Z + BOWL_SPHERE_RC - math.sqrt(max((BOWL_SPHERE_RC - radius) ** 2 - place_r ** 2, 0.0))
    est_z = bowl_base_z + equator_z - 0.48 * APPLE_HEIGHT * scale
    apple.location = (bx + ax, by + ay, est_z)
    apple.rotation_euler = (R(tilt[0]), R(tilt[1]), R(yaw_deg))
    apple.scale = (scale, scale, scale)
    bpy.context.view_layer.update()
    # Measure real clearance against the ceramic and lift until it just rests.
    verts = apple_world_verts(apple)
    local_z = verts[:, 2] - bowl_base_z
    local_r = np.hypot(verts[:, 0] - bx, verts[:, 1] - by)
    top = bowl_top_height(local_r)
    clearance = local_z - top
    valid = top > 0
    min_clear = float(clearance[valid].min())
    shift = APPLE_GAP - min_clear
    apple.location.z += shift
    bpy.context.view_layer.update()
    verts = apple_world_verts(apple)
    local_z = verts[:, 2] - bowl_base_z
    local_r = np.hypot(verts[:, 0] - bx, verts[:, 1] - by)
    clearance = (local_z - bowl_top_height(local_r))[valid]
    apple["bowl_clearance_min_m"] = round(float(clearance.min()), 5)
    apple["tilt_deg"] = [tilt[0], tilt[1]]
    print(f"APPLE {name} radius {radius} centre {tuple(round(c, 4) for c in apple.location)} "
          f"min_bowl_clearance_mm {clearance.min() * 1000:.2f}")
    apple_objs.append(apple)

    stem = build_stem(apple, f"{name}_Stem", lean)
    apple["has_stem"] = True
    if with_leaf:
        leaf_az = (-38.0 if idx == 0 else 48.0) + az_deg
        build_leaf(apple, f"{name}_Leaf", leaf_az, 38.0 if idx == 0 else 30.0)
        apple["has_leaf"] = True
    apple_report.append({
        "name": name,
        "material": "Apple_Red" if mat_key == "red" else "Apple_Blush",
        "radius_m": radius,
        "place_radius_m": place_r,
        "azimuth_deg": az_deg,
        "center_world_m": [round(float(c), 5) for c in apple.location],
        "bowl_clearance_min_mm": round(float(clearance.min()) * 1000.0, 3),
        "has_stem": True,
        "has_leaf": bool(with_leaf),
        "leaf_name": f"{name}_Leaf" if with_leaf else None,
    })

bpy.context.view_layer.update()

# ----------------------------------------------------------------------------- studio sweep
def build_sweep_mesh(name, width, y_floor_end, bend_radius, wall_height, y_front=-4.0):
    profile = [(y_front, 0.0)]
    steps = 28
    for i in range(1, steps + 1):
        t = (math.pi / 2.0) * i / steps
        profile.append((y_floor_end + bend_radius * math.sin(t), bend_radius * (1.0 - math.cos(t))))
    profile.append((y_floor_end + bend_radius, wall_height))
    verts, faces = [], []
    for y, z in profile:
        verts.append((-width / 2.0, y, z))
        verts.append((width / 2.0, y, z))
    for i in range(len(profile) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(MAT_SWEEP)
    mesh.update()
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    C_STUDIO.objects.link(obj)
    return obj


sweep = build_sweep_mesh("Studio_Sweep", 22.0, 1.6, 1.3, 5.0, y_front=-7.0)

# ----------------------------------------------------------------------------- world + lights
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.42, 0.38, 0.34, 1.0)
bg.inputs[1].default_value = 0.16
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = "RECTANGLE" if size_y is not None else "SQUARE"
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


add_area("Light_Key_Softbox", (-1.55, -2.05, 2.35), (0.0, 0.0, 0.62), 1.7, 235.0,
         color=(1.0, 0.955, 0.90), size_y=1.4)
add_area("Light_Fill_Cool", (2.15, -1.65, 1.55), (0.0, 0.0, 0.50), 2.1, 60.0,
         color=(0.88, 0.94, 1.0), size_y=1.7)
add_area("Light_Rim_Warm", (-1.35, 1.75, 2.15), (0.0, 0.0, 0.70), 1.2, 205.0,
         color=(1.0, 0.92, 0.83), size_y=0.75)
add_area("Light_Rim_Cool", (1.55, 1.55, 2.05), (0.0, 0.0, 0.70), 1.0, 90.0,
         color=(0.86, 0.93, 1.0), size_y=0.65)
add_area("Light_Top_Softbox", (0.25, -0.25, 3.2), (0.0, 0.0, 0.70), 2.4, 95.0,
         color=(0.98, 0.97, 0.95), size_y=1.9)
add_area("Light_Backdrop_Wash", (0.1, 5.4, 3.6), (0.1, 3.0, 1.2), 4.0, 150.0,
         color=(0.95, 0.92, 0.88), size_y=2.2)


# ----------------------------------------------------------------------------- cameras
CAMERAS = {}


def add_camera(name, loc, target, lens, res, ortho_scale=None, exposure=0.0, euler=None):
    data = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    if euler is not None:
        ob.rotation_euler = euler
    else:
        direction = Vector(target) - Vector(loc)
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    data.sensor_fit = "VERTICAL"
    data.sensor_height = 24.0
    data.lens = lens
    data.clip_start = 0.02
    data.clip_end = 60.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


def orbit_camera(name, target, azimuth_deg, elevation_deg, distance, lens, res, exposure=0.0):
    az, el = R(azimuth_deg), R(elevation_deg)
    target = Vector(target)
    loc = target + Vector((distance * math.cos(el) * math.sin(az),
                           -distance * math.cos(el) * math.cos(az),
                           distance * math.sin(el)))
    return add_camera(name, loc, target, lens, res, exposure=exposure)


HERO_AZIMUTH = 28.0
HERO_ELEVATION = 24.0
cam_hero = orbit_camera("Cam_Hero", (0.0, 0.0, 0.49), HERO_AZIMUTH, HERO_ELEVATION, 3.0, 55.0, (1600, 1000))
scene.camera = cam_hero
add_camera("Cam_Top", (0.0, 0.0, 2.6), (0.0, 0.0, 0.70), 50.0, (1600, 1000), ortho_scale=1.06, euler=(0.0, 0.0, 0.0))
orbit_camera("Cam_Detail", (bx + 0.01, by - 0.01, 0.865), 32.0, 27.0, 0.88, 70.0, (1600, 1000))
orbit_camera("Cam_Low", (0.0, 0.0, 0.48), -38.0, 7.0, 3.35, 55.0, (1600, 1000))
orbit_camera("Cam_Cloth", (0.0, -0.36, 0.52), 18.0, 14.0, 1.45, 58.0, (1600, 1000))

# ----------------------------------------------------------------------------- render defaults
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
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 4
scene.cycles.transparent_max_bounces = 8
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = 1600
scene.render.resolution_y = 1000
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- scene metadata + report
scene["project"] = "draped-tablecloth"
scene["table_diameter_m"] = TABLE_DIAMETER
scene["table_top_z_m"] = TABLE_TOP_Z
scene["cloth_size_m"] = CLOTH_SIZE
scene["cloth_checks"] = CLOTH_CHECKS
scene["cloth_start_z_m"] = CLOTH_START_Z
scene["cloth_grid"] = f"{CLOTH_GRID}x{CLOTH_GRID}"
scene["sim_baked"] = True
scene["sim_fps"] = FPS
scene["sim_frame_start"] = SIM_FRAME_START
scene["sim_frame_end"] = SIM_FRAME_END
scene["sim_settled_frame"] = int(settled_frame)
scene["sim_colliders"] = ",".join(o.name for o in table_parts)
scene["bowl_center_xy_m"] = [bx, by]
scene["bowl_base_z_m"] = round(bowl_base_z, 6)
scene["hero_azimuth_deg"] = HERO_AZIMUTH
scene["hero_elevation_deg"] = HERO_ELEVATION

scene.frame_set(settled_frame)

report = {
    "engine": "Blender Cloth solver, headless bake via bpy.ops.ptcache.bake_all",
    "fps": FPS,
    "frame_start": SIM_FRAME_START,
    "frame_end": SIM_FRAME_END,
    "baked": baked_ok,
    "bake_info": bake_info,
    "bake_seconds": round(bake_seconds, 2),
    "grid": f"{CLOTH_GRID} x {CLOTH_GRID} quads",
    "cloth_size_m": CLOTH_SIZE,
    "cloth_checks": CLOTH_CHECKS,
    "cloth_yaw_deg": CLOTH_YAW_DEG,
    "cloth_offset_xy_m": list(CLOTH_OFFSET),
    "start_z_m": CLOTH_START_Z,
    "start_gap_above_table_m": round(CLOTH_START_Z - TABLE_TOP_Z, 5),
    "colliders": [
        {"name": o.name, "thickness_outer_m": COLLIDER_THICKNESS_OUTER, "cloth_friction": COLLIDER_FRICTION}
        for o in table_parts
    ],
    "cloth_settings": cloth_settings_snapshot,
    "settled_frame": int(settled_frame),
    "settle_max_step_tolerance_mm_per_frame": SETTLE_MAX_STEP_TOL * 1000.0,
    "settle_rms_step_tolerance_mm_per_frame": SETTLE_RMS_STEP_TOL * 1000.0,
    "tail_frames": len(tail),
    "tail_max_step_mm_per_frame": max(t["max_step_mm"] for t in tail),
    "tail_max_speed_mm_per_s": round(max(t["max_step_mm"] for t in tail) * FPS, 3),
    "tail_max_rms_step_mm_per_frame": max(t["rms_step_mm"] for t in tail),
    "tail_rms_speed_mm_per_s": round(max(t["rms_step_mm"] for t in tail) * FPS, 3),
    "tail_drift_mm": round(tail_drift * 1000.0, 4),
    "tail_mean_z_drift_mm": round(tail_mean_z_drift * 1000.0, 4),
    "time_scale": cloth_settings_snapshot["time_scale"],
    "applied_frame": int(settled_frame),
    "applied_vertex_count": len(applied_mesh.vertices),
    "applied_triangle_count": len(applied_mesh.loop_triangles),
    "applied_sha256": applied_sha,
    "applied_vs_settled_frame_max_delta_m": apply_delta,
    "drape_bounds_min_xyz_m": [round(float(v), 5) for v in applied_coords.min(axis=0)],
    "drape_bounds_max_xyz_m": [round(float(v), 5) for v in applied_coords.max(axis=0)],
    "bowl": {
        "name": "Bowl_Ceramic",
        "center_xy_m": [bx, by],
        "base_z_m": round(bowl_base_z, 6),
        "cloth_top_under_bowl_z_m": round(cloth_top_under_bowl, 6),
        "contact_gap_mm": round((bowl_base_z - cloth_top_under_bowl) * 1000.0, 3),
        "clearance_set_m": BOWL_CLEARANCE,
        "height_m": BOWL_HEIGHT,
        "rim_inner_radius_m": BOWL_RIM_INNER,
        "inner_sphere_rc_m": BOWL_SPHERE_RC,
        "inner_apex_z_m": BOWL_APEX_Z,
        "rim_z_m": 0.0815,
        "footprint_radius_m": 0.112,
    },
    "apples": apple_report,
    "trace": trace,
}
os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
with open(REPORT_PATH, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2)

bpy.context.view_layer.update()
print("COLLECTIONS", [(c.name, len(c.objects)) for c in (C_TABLE, C_CLOTH, C_DECOR, C_SIM, C_STUDIO)])
print("Saved", os.path.join(ROOT, "scene.blend"))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BUILD DONE")
