"""Build Helix 540: a 24-step oak-and-dark-steel spiral staircase in Blender 5.3.

Run:  Blender -b --factory-startup --python scripts/build_spiral_staircase.py

Everything is modelled at real scale in metres from the design numbers below.
The exported geometry lives in the `SpiralStaircase` collection tree:

  Treads     24 identical oak wedge treads (one shared mesh, placed in a loop)
  Structure  central steel column, steel base plate, 24 steel cantilever brackets
  Handrail   one continuous oak helical handrail, 24 vertical steel balusters
  Studio     cyclorama, lights and cameras (never exported)

Stair geometry: 24 steps rise 0.125 m each from the floor (z = 0) to the top
tread at z = 3.000 m and advance 22.5 deg each, so the 24 wedge treads tile a
540 deg (one and a half turn) annulus exactly around the 0.200 m column.
"""
import math
import os

import bmesh
import bpy
from mathutils import Vector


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

# ----------------------------------------------------------------------------- design dimensions (m)
STEPS = 24
TOTAL_TURNS = 1.5
TOTAL_RISE = 3.0
TOTAL_ROTATION_DEG = 360.0 * TOTAL_TURNS          # 540 deg
STEP_RISE = TOTAL_RISE / STEPS                    # 0.125 m
STEP_ANGLE_DEG = TOTAL_ROTATION_DEG / STEPS       # 22.5 deg
STEP_ANGLE_RAD = R(STEP_ANGLE_DEG)

COLUMN_RADIUS = 0.10                              # 0.200 m diameter
COLUMN_SHAFT_TOP = 3.105
COLUMN_TOP = 3.12
COLUMN_CAP_RADIUS = 0.086

BASE_RADIUS = 1.085
BASE_BOTTOM = -0.04
BASE_TOP = 0.0

TREAD_OUTER_RADIUS = 1.05
TREAD_INNER_RADIUS = 0.095                        # 5 mm housed inside the column face
TREAD_THICKNESS = 0.042
TREAD_ROUND_RADIUS = 0.014                        # top round-over
TREAD_BOTTOM_CHAMFER = 0.004
TREAD_ROUND_STEPS = 3
TREAD_OUTER_SEGMENTS = 12
TREAD_INNER_SEGMENTS = 3
OAK_TILE = 1.0

BRACKET_ROOT_RADIUS = 0.098                       # 2 mm embedded in the column
BRACKET_TIP_RADIUS = 0.90
BRACKET_ROOT_DEPTH = 0.078
BRACKET_TIP_DEPTH = 0.030
BRACKET_ROOT_WIDTH = 0.060
BRACKET_TIP_WIDTH = 0.030
BRACKET_CHAMFER = 0.004
BRACKET_STATIONS = (0.0, 0.14, 0.32, 0.50, 0.68, 0.84, 0.955, 1.0)
BRACKET_TIP_SCALE = 0.76

RAIL_START_DEG = 0.0                              # leading edge of step 1
RAIL_CENTER_RADIUS = 0.98                         # helix radius; rail sits 48 mm inside the tread edge
RAIL_TUBE_RADIUS = 0.022                          # 44 mm oak handrail
RAIL_HEIGHT = 0.90                                # centreline above the tread top at each step centre
RAIL_SEGMENTS = 144                               # 3.75 deg per segment; every step centre is a station
RAIL_SIDES = 20
RAIL_CAP_RINGS = 4
RAIL_V_SCALE = 0.60

BALUSTER_RADIUS = 0.012
BALUSTER_FLANGE_RADIUS = 0.027
BALUSTER_FLANGE_HEIGHT = 0.0055
BALUSTER_SIDES = 20

# Colours (sRGB 0-255) for the studio and steel.
STEEL_DARK_SRGB = (64, 70, 81)
STEEL_SATIN_SRGB = (54, 60, 70)
BACKDROP_SRGB = (172, 163, 150)


def step_center_deg(index):
    """Centre angle of step `index` (1..24) in degrees, counter-clockwise from +X."""
    return RAIL_START_DEG + (index - 0.5) * STEP_ANGLE_DEG


def step_top_z(index):
    return index * STEP_RISE


def rail_center_z(theta_deg):
    """Helix centreline height: 0.90 m above the step line at every angle."""
    return RAIL_HEIGHT + STEP_RISE * ((theta_deg - RAIL_START_DEG) / STEP_ANGLE_DEG + 0.5)


# ----------------------------------------------------------------------------- helpers
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def load_image(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.name = os.path.splitext(filename)[0]
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    image.pack()
    return image


def principled(name, base, roughness, metallic=0.0, specular=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    return mat


def oak_material(name, tint, roughness_scale, normal_strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.5

    base_tex = nt.nodes.new("ShaderNodeTexImage")
    base_tex.image = load_image("oak_basecolor.png", non_color=False)
    base_tex.label = "Oak albedo"
    base_tex.location = (-700, 260)
    if tint != (1.0, 1.0, 1.0):
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*tint, 1.0)
        mix.location = (-380, 260)
        nt.links.new(base_tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        nt.links.new(base_tex.outputs["Color"], bsdf.inputs["Base Color"])

    orm_tex = nt.nodes.new("ShaderNodeTexImage")
    orm_tex.image = load_image("oak_orm.png", non_color=True)
    orm_tex.label = "Oak ORM (G roughness)"
    orm_tex.location = (-700, -40)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-380, -40)
    nt.links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
    if roughness_scale != 1.0:
        rough = nt.nodes.new("ShaderNodeMath")
        rough.operation = "MULTIPLY"
        rough.inputs[1].default_value = roughness_scale
        rough.location = (-160, -40)
        nt.links.new(sep.outputs["Green"], rough.inputs[0])
        nt.links.new(rough.outputs["Value"], bsdf.inputs["Roughness"])
    else:
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    normal_tex = nt.nodes.new("ShaderNodeTexImage")
    normal_tex.image = load_image("oak_normal.png", non_color=True)
    normal_tex.label = "Oak grain relief"
    normal_tex.location = (-700, -340)
    normal_map = nt.nodes.new("ShaderNodeNormalMap")
    normal_map.inputs["Strength"].default_value = normal_strength
    normal_map.location = (-380, -340)
    nt.links.new(normal_tex.outputs["Color"], normal_map.inputs["Color"])
    nt.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def recalc_normals(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()


def make_object(name, mesh, collection, materials, location=(0.0, 0.0, 0.0), rotation_z=0.0):
    mesh.materials.clear()
    for mat in materials:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, rotation_z)
    return obj


def lathe_mesh(name, profile, segments, smooth=True):
    """Closed solid of revolution about Z. profile = [(radius, z), ...] bottom to top."""
    verts, rings = [], []
    for radius, z in profile:
        if radius <= 1e-9:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            ring = []
            for j in range(segments):
                angle = 2.0 * math.pi * j / segments
                ring.append(len(verts))
                verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
            rings.append(ring)
    faces, smooths = [], []
    for lower, upper in zip(rings[:-1], rings[1:]):
        for j in range(segments):
            k = (j + 1) % segments
            if len(lower) == 1 and len(upper) == 1:
                continue
            if len(lower) == 1:
                faces.append((lower[0], upper[k], upper[j]))
            elif len(upper) == 1:
                faces.append((lower[j], lower[k], upper[0]))
            else:
                faces.append((lower[j], lower[k], upper[k], upper[j]))
            smooths.append(smooth)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", smooths)
    mesh.update()
    recalc_normals(mesh)
    return mesh


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "Helix540"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_STAIR = new_collection("SpiralStaircase", scene.collection)
C_TREADS = new_collection("Treads", C_STAIR)
C_STRUCTURE = new_collection("Structure", C_STAIR)
C_HANDRAIL = new_collection("Handrail", C_STAIR)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
MAT_STEEL = principled("Steel_Dark", srgb(*STEEL_DARK_SRGB), 0.38, metallic=0.90)
MAT_BALUSTER = principled("Steel_Satin", srgb(*STEEL_SATIN_SRGB), 0.32, metallic=0.92)
MAT_OAK_TREADS = oak_material("Oak_Treads", tint=(1.0, 1.0, 1.0), roughness_scale=1.0, normal_strength=0.55)
MAT_OAK_RAIL = oak_material("Oak_Handrail", tint=(0.84, 0.76, 0.68), roughness_scale=0.82, normal_strength=0.45)


# ----------------------------------------------------------------------------- oak treads
def sector_ring(half_angle, r_in, r_out, inset, n_outer, n_inner):
    """Inward parallel offset of an annular sector, as (x, y) points: outer arc, then inner arc."""
    outer_r = r_out - inset
    inner_r = r_in + inset
    phi_outer = half_angle - math.asin(inset / outer_r)
    phi_inner = half_angle - math.asin(inset / inner_r)
    points = []
    for i in range(n_outer + 1):
        phi = -phi_outer + 2.0 * phi_outer * i / n_outer
        points.append((outer_r * math.cos(phi), outer_r * math.sin(phi)))
    for j in range(n_inner + 1):
        phi = phi_inner - 2.0 * phi_inner * j / n_inner
        points.append((inner_r * math.cos(phi), inner_r * math.sin(phi)))
    return points


def build_tread_mesh():
    half = STEP_ANGLE_RAD * 0.5
    t = TREAD_THICKNESS
    r = TREAD_ROUND_RADIUS
    c = TREAD_BOTTOM_CHAMFER
    # Local z = 0 is the walking surface; each ring is (inward offset, local z):
    # bottom chamfer, vertical side, then a quarter-round nose up to the top face.
    rings = [(c, -t), (0.0, -t + c), (0.0, -r)]
    for k in range(1, TREAD_ROUND_STEPS + 1):
        a = (math.pi * 0.5) * k / TREAD_ROUND_STEPS
        rings.append((r * (1.0 - math.cos(a)), -r + r * math.sin(a)))

    n_outer, n_inner = TREAD_OUTER_SEGMENTS, TREAD_INNER_SEGMENTS
    n = n_outer + n_inner + 2
    verts = []
    for inset, z in rings:
        for x, y in sector_ring(half, TREAD_INNER_RADIUS, TREAD_OUTER_RADIUS, inset, n_outer, n_inner):
            verts.append((x, y, z))

    faces, kinds, smooths = [], [], []

    def segment_kind(s):
        if s < n_outer:
            return "outer"
        if s == n_outer:
            return "side_a"
        if s < n_outer + n_inner + 1:
            return "inner"
        return "side_b"

    for k in range(len(rings) - 1):
        smooth = k >= 2  # the top round-over flows; chamfer, vertical side and caps stay crisp
        for s in range(n):
            s1 = (s + 1) % n
            faces.append((k * n + s, k * n + s1, (k + 1) * n + s1, (k + 1) * n + s))
            kinds.append(segment_kind(s))
            smooths.append(smooth)
    # Caps are triangle fans (the wedge outline is convex) so every face is a tri or quad.
    top_start = (len(rings) - 1) * n
    for i in range(1, n - 1):
        faces.append((0, i + 1, i))
        kinds.append("cap_bottom")
        smooths.append(False)
        faces.append((top_start, top_start + i, top_start + i + 1))
        kinds.append("cap_top")
        smooths.append(False)

    mesh = bpy.data.meshes.new("Tread_Wedge")
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", smooths)
    mesh.update()
    recalc_normals(mesh)  # recalculating flips polygons without reordering faces

    uv_layer = mesh.uv_layers.new(name="UVMap")
    loop_verts = [0] * len(mesh.loops)
    mesh.loops.foreach_get("vertex_index", loop_verts)
    for poly, kind in zip(mesh.polygons, kinds):
        for li in poly.loop_indices:
            x, y, z = verts[loop_verts[li]]
            angle = math.atan2(y, x)
            if kind in ("cap_top", "cap_bottom"):
                u = x / OAK_TILE + 0.5
                v = y / OAK_TILE + 0.5
            elif kind == "outer":
                # Grain follows the rounded outer nosing; V climbs the profile.
                u = TREAD_OUTER_RADIUS * (angle + half) / OAK_TILE + 0.25
                v = z / OAK_TILE + 0.1
            elif kind == "inner":
                u = TREAD_OUTER_RADIUS * angle / OAK_TILE
                v = z / OAK_TILE
            else:
                # Radial cut edges read as edge grain: fibres run radially with rings through the thickness.
                u = x / OAK_TILE
                v = z / OAK_TILE + (0.42 if kind == "side_a" else 0.78)
            uv_layer.data[li].uv = (u, v)
    return mesh


TREAD_MESH = build_tread_mesh()
for i in range(1, STEPS + 1):
    make_object(
        f"Tread_{i:02d}",
        TREAD_MESH,
        C_TREADS,
        [MAT_OAK_TREADS],
        location=(0.0, 0.0, step_top_z(i)),
        rotation_z=R(step_center_deg(i)),
    )

# ----------------------------------------------------------------------------- steel structure
def build_bracket_mesh():
    """Tapered cantilever blade in the local +X radial direction; top face touches the tread underside."""
    top = -TREAD_THICKNESS
    verts, stations = [], []
    last = len(BRACKET_STATIONS) - 1
    for idx, t in enumerate(BRACKET_STATIONS):
        x = BRACKET_ROOT_RADIUS + (BRACKET_TIP_RADIUS - BRACKET_ROOT_RADIUS) * t
        taper = 1.0 - t
        depth = BRACKET_TIP_DEPTH + (BRACKET_ROOT_DEPTH - BRACKET_TIP_DEPTH) * (taper ** 1.7)
        width = BRACKET_TIP_WIDTH + (BRACKET_ROOT_WIDTH - BRACKET_TIP_WIDTH) * (taper ** 1.2)
        scale = BRACKET_TIP_SCALE if idx == last else 1.0
        w = width * scale
        d = depth * scale
        c = min(BRACKET_CHAMFER, 0.30 * w, 0.30 * d)
        w2 = w * 0.5
        section = [
            (-w2 + c, top),
            (w2 - c, top),
            (w2, top - c),
            (w2, top - d + c),
            (w2 - c, top - d),
            (-w2 + c, top - d),
            (-w2, top - d + c),
            (-w2, top - c),
        ]
        ring = []
        for y, z in section:
            ring.append(len(verts))
            verts.append((x, y, z))
        stations.append(ring)

    faces = []
    m = 8
    for a, b in zip(stations[:-1], stations[1:]):
        for s in range(m):
            s1 = (s + 1) % m
            faces.append((a[s], a[s1], b[s1], b[s]))
    faces.append(tuple(stations[0]))
    faces.append(tuple(reversed(stations[-1])))

    mesh = bpy.data.meshes.new("Bracket_Arm")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    recalc_normals(mesh)
    return mesh


BRACKET_MESH = build_bracket_mesh()
for i in range(1, STEPS + 1):
    make_object(
        f"Structure_Bracket_{i:02d}",
        BRACKET_MESH,
        C_STRUCTURE,
        [MAT_STEEL],
        location=(0.0, 0.0, step_top_z(i)),
        rotation_z=R(step_center_deg(i)),
    )

COLUMN_MESH = lathe_mesh(
    "Column_Shaft",
    [(0.0, 0.0), (COLUMN_RADIUS, 0.0), (COLUMN_RADIUS, COLUMN_SHAFT_TOP), (COLUMN_CAP_RADIUS, COLUMN_TOP), (0.0, COLUMN_TOP)],
    64,
)
make_object("Structure_Column", COLUMN_MESH, C_STRUCTURE, [MAT_STEEL])

BASE_MESH = lathe_mesh(
    "Base_Plinth",
    [
        (0.0, BASE_BOTTOM),
        (BASE_RADIUS - 0.006, BASE_BOTTOM),
        (BASE_RADIUS, BASE_BOTTOM + 0.006),
        (BASE_RADIUS, BASE_TOP - 0.010),
        (BASE_RADIUS - 0.010, BASE_TOP),
        (0.0, BASE_TOP),
    ],
    96,
)
make_object("Structure_BasePlate", BASE_MESH, C_STRUCTURE, [MAT_STEEL])

# ----------------------------------------------------------------------------- helical handrail
def build_rail_mesh():
    radius = RAIL_CENTER_RADIUS
    tube = RAIL_TUBE_RADIUS
    dz_dtheta = STEP_RISE / STEP_ANGLE_RAD  # constant helix slope, m/rad

    def frame(theta):
        centre = Vector((radius * math.cos(theta), radius * math.sin(theta), rail_center_z(math.degrees(theta))))
        tangent = Vector((-radius * math.sin(theta), radius * math.cos(theta), dz_dtheta)).normalized()
        n1 = Vector((math.cos(theta), math.sin(theta), 0.0))
        n2 = n1.cross(tangent)
        return centre, tangent, n1, n2

    stations = []
    dtheta = R(TOTAL_ROTATION_DEG) / RAIL_SEGMENTS
    for k in range(RAIL_SEGMENTS + 1):
        theta = R(RAIL_START_DEG) + k * dtheta
        stations.append((theta, frame(theta), 0.0, 1.0))

    # Rounded end caps: extra shrinking rings pushed along the tangent at each end.
    cap_angles = [(math.pi * 0.5) * m / (RAIL_CAP_RINGS + 1) for m in range(1, RAIL_CAP_RINGS + 1)]
    theta_start = R(RAIL_START_DEG)
    theta_end = R(RAIL_START_DEG + TOTAL_ROTATION_DEG)
    for angle in reversed(cap_angles):
        _, _, n1, n2 = frame(theta_start)
        stations.insert(0, (theta_start, frame(theta_start), -tube * math.sin(angle), math.cos(angle)))
    for angle in cap_angles:
        stations.append((theta_end, frame(theta_end), tube * math.sin(angle), math.cos(angle)))

    verts, rings = [], []
    for theta, (centre, tangent, n1, n2), push, shrink in stations:
        c = centre + tangent * push
        r = tube * shrink
        ring = []
        for j in range(RAIL_SIDES):
            phi = 2.0 * math.pi * j / RAIL_SIDES
            p = c + n1 * (r * math.cos(phi)) + n2 * (r * math.sin(phi))
            ring.append(len(verts))
            verts.append(tuple(p))
        rings.append(ring)

    # Arc length along the centreline, used for U.
    base_len = (R(TOTAL_ROTATION_DEG) / RAIL_SEGMENTS) * math.sqrt(radius * radius + dz_dtheta * dz_dtheta)
    us = []
    for theta, (centre, tangent, n1, n2), push, shrink in stations:
        us.append(base_len * (theta - theta_start) / dtheta + push)

    tip_start = len(verts)
    verts.append(tuple(stations[0][1][0] - stations[0][1][1] * tube))
    tip_end = len(verts)
    verts.append(tuple(stations[-1][1][0] + stations[-1][1][1] * tube))

    faces, face_uvs = [], []
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for j in range(RAIL_SIDES):
            j1 = (j + 1) % RAIL_SIDES
            faces.append((a[j], a[j1], b[j1], b[j]))
            v0 = (j / RAIL_SIDES) * RAIL_V_SCALE
            v1 = ((j + 1) / RAIL_SIDES) * RAIL_V_SCALE
            face_uvs.append(((us[k] / OAK_TILE, v0), (us[k] / OAK_TILE, v1), (us[k + 1] / OAK_TILE, v1), (us[k + 1] / OAK_TILE, v0)))
    for j in range(RAIL_SIDES):
        j1 = (j + 1) % RAIL_SIDES
        v0 = (j / RAIL_SIDES) * RAIL_V_SCALE
        v1 = ((j + 1) / RAIL_SIDES) * RAIL_V_SCALE
        faces.append((tip_start, rings[0][j1], rings[0][j]))
        face_uvs.append(((us[0] / OAK_TILE, 0.5 * (v0 + v1)), (us[0] / OAK_TILE, v1), (us[0] / OAK_TILE, v0)))
        faces.append((tip_end, rings[-1][j], rings[-1][j1]))
        face_uvs.append(((us[-1] / OAK_TILE, 0.5 * (v0 + v1)), (us[-1] / OAK_TILE, v0), (us[-1] / OAK_TILE, v1)))

    mesh = bpy.data.meshes.new("Handrail_Helix")
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly, uvs in zip(mesh.polygons, face_uvs):
        for li, uv in zip(poly.loop_indices, uvs):
            uv_layer.data[li].uv = uv
    recalc_normals(mesh)
    return mesh


RAIL_MESH = build_rail_mesh()
make_object("Handrail_Helix", RAIL_MESH, C_HANDRAIL, [MAT_OAK_RAIL])

# ----------------------------------------------------------------------------- balusters
def build_baluster_mesh():
    fr = BALUSTER_FLANGE_RADIUS
    fh = BALUSTER_FLANGE_HEIGHT
    top = RAIL_HEIGHT
    profile = [
        (0.0, 0.0),
        (fr, 0.0),
        (fr, fh - 0.0020),
        (fr - 0.0022, fh),
        (BALUSTER_RADIUS + 0.004, fh),
        (BALUSTER_RADIUS, fh + 0.0030),
        (BALUSTER_RADIUS, top - 0.022),
        (BALUSTER_RADIUS + 0.0024, top - 0.0196),
        (BALUSTER_RADIUS + 0.0036, top - 0.016),
        (BALUSTER_RADIUS + 0.0024, top - 0.0124),
        (BALUSTER_RADIUS, top - 0.010),
        (BALUSTER_RADIUS, top),
        (0.0, top),
    ]
    return lathe_mesh("Baluster_Rod", profile, BALUSTER_SIDES)


BALUSTER_MESH = build_baluster_mesh()
for i in range(1, STEPS + 1):
    theta = R(step_center_deg(i))
    make_object(
        f"Baluster_{i:02d}",
        BALUSTER_MESH,
        C_HANDRAIL,
        [MAT_BALUSTER],
        location=(RAIL_CENTER_RADIUS * math.cos(theta), RAIL_CENTER_RADIUS * math.sin(theta), step_top_z(i)),
    )

# ----------------------------------------------------------------------------- studio
MAT_BACKDROP = principled("Studio_WarmPlaster", srgb(*BACKDROP_SRGB), 0.9, specular=0.25)
_bd_nt = MAT_BACKDROP.node_tree
_bd_bsdf = next(n for n in _bd_nt.nodes if n.type == "BSDF_PRINCIPLED")
_bd_noise = _bd_nt.nodes.new("ShaderNodeTexNoise")
_bd_noise.inputs["Scale"].default_value = 0.9
_bd_noise.inputs["Detail"].default_value = 5.0
_bd_noise.inputs["Roughness"].default_value = 0.6
_bd_ramp = _bd_nt.nodes.new("ShaderNodeValToRGB")
_bd_ramp.color_ramp.elements[0].position = 0.36
_bd_ramp.color_ramp.elements[0].color = srgb(158, 149, 136)
_bd_ramp.color_ramp.elements[1].position = 0.68
_bd_ramp.color_ramp.elements[1].color = srgb(192, 183, 169)
_bd_coords = _bd_nt.nodes.new("ShaderNodeTexCoord")
_bd_nt.links.new(_bd_coords.outputs["Object"], _bd_noise.inputs["Vector"])
_bd_nt.links.new(_bd_noise.outputs["Fac"], _bd_ramp.inputs["Fac"])
_bd_nt.links.new(_bd_ramp.outputs["Color"], _bd_bsdf.inputs["Base Color"])

SWEEP_FRONT_Y = -24.0
SWEEP_FLOOR_Y = 1.6
SWEEP_RADIUS = 1.6
SWEEP_TOP_Z = 8.5
SWEEP_HALF_WIDTH = 24.0


def build_sweep():
    profile = [(SWEEP_FRONT_Y, BASE_BOTTOM), (SWEEP_FLOOR_Y, BASE_BOTTOM)]
    for i in range(1, 21):
        angle = -math.pi * 0.5 + (math.pi * 0.5) * i / 20.0
        profile.append((SWEEP_FLOOR_Y + SWEEP_RADIUS * math.cos(angle), BASE_BOTTOM + SWEEP_RADIUS + SWEEP_RADIUS * math.sin(angle)))
    profile.append((SWEEP_FLOOR_Y + SWEEP_RADIUS, SWEEP_TOP_Z))
    xs = [-SWEEP_HALF_WIDTH, -SWEEP_HALF_WIDTH * 0.5, 0.0, SWEEP_HALF_WIDTH * 0.5, SWEEP_HALF_WIDTH]
    verts, faces = [], []
    for x in xs:
        for y, z in profile:
            verts.append((x, y, z))
    n = len(profile)
    for i in range(len(xs) - 1):
        for j in range(n - 1):
            faces.append((i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j))
    mesh = bpy.data.meshes.new("Studio_Sweep")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(MAT_BACKDROP)
    for poly in mesh.polygons:
        poly.use_smooth = True
    return mesh


sweep = bpy.data.objects.new("Studio_Sweep", build_sweep())
C_STUDIO.objects.link(sweep)

world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.36, 0.33, 0.30, 1.0)
bg.inputs[1].default_value = 0.20
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    if size_y is not None:
        data.shape = "RECTANGLE"
        data.size = size
        data.size_y = size_y
    else:
        data.shape = "SQUARE"
        data.size = size
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


add_area("Light_Key_Window", (-4.4, -5.2, 5.0), (0.0, 0.0, 1.95), 3.0, 840.0,
         color=(1.0, 0.93, 0.84), size_y=2.8)
add_area("Light_Fill_Cool", (5.0, -4.4, 2.6), (0.0, 0.0, 1.70), 3.4, 270.0,
         color=(0.84, 0.91, 1.0))
add_area("Light_Top_Soft", (0.5, -1.9, 7.0), (0.0, 0.0, 2.0), 3.6, 360.0,
         color=(1.0, 0.965, 0.92), size_y=2.8)
add_area("Light_Rim_Warm", (4.0, 2.6, 4.8), (0.30, 0.0, 2.30), 1.1, 540.0,
         color=(1.0, 0.86, 0.70), size_y=2.6)
add_area("Light_Rim_Cool", (-4.2, 2.4, 3.4), (0.0, 0.0, 2.0), 1.1, 250.0,
         color=(0.82, 0.90, 1.0), size_y=2.4)
add_area("Light_Backdrop_Wash", (1.2, 1.4, 6.2), (0.4, 2.4, 2.4), 3.4, 260.0,
         color=(1.0, 0.92, 0.82))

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
    data.clip_start = 0.05
    data.clip_end = 120.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


def orbit_camera(name, target, azimuth_deg, elevation_deg, distance, lens, res, exposure=0.0):
    az = R(azimuth_deg)
    el = R(elevation_deg)
    target = Vector(target)
    loc = target + Vector((
        distance * math.cos(el) * math.sin(az),
        -distance * math.cos(el) * math.cos(az),
        distance * math.sin(el),
    ))
    return add_camera(name, loc, target, lens, res, exposure=exposure)


# Hero: 4:5 portrait three-quarter view, long lens so the spire reads without wide-angle drama.
cam_hero = orbit_camera("Cam_Hero", (0.0, 0.0, 1.86), 24.0, 15.0, 15.4, 78.0, (1200, 1500))
scene.camera = cam_hero
# Overhead: high three-quarter view that shows the 1.5-turn helix winding round the column.
orbit_camera("Cam_Overhead", (0.0, 0.0, 1.80), 26.0, 56.0, 12.8, 70.0, (1300, 1300))
# Detail: treads, bracket and baluster-to-rail join at mid height.
orbit_camera("Cam_Detail", (-0.05, -0.20, 1.62), 34.0, 24.0, 3.9, 85.0, (1600, 1000))
# Structure: low view of the cantilever brackets, base plinth and column foot.
orbit_camera("Cam_Structure", (0.05, 0.0, 0.95), 48.0, 2.0, 5.9, 46.0, (1600, 1000))

# ----------------------------------------------------------------------------- render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 2
scene.cycles.transparent_max_bounces = 4
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = 1200
scene.render.resolution_y = 1500
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- report + save
bpy.context.view_layer.update()
print("COLLECTIONS", [(c.name, len(c.objects)) for c in (C_TREADS, C_STRUCTURE, C_HANDRAIL, C_STUDIO)])
print("TREADS", len(C_TREADS.objects), "BRACKETS", len([o for o in C_STRUCTURE.objects if "Bracket" in o.name]),
      "BALUSTERS", len([o for o in C_HANDRAIL.objects if o.name.startswith("Baluster_")]))
print("STEP_RISE_M", STEP_RISE, "STEP_ANGLE_DEG", STEP_ANGLE_DEG, "TOP_TREAD_Z_M", step_top_z(STEPS))
print("RAIL_Z_RANGE_M", rail_center_z(RAIL_START_DEG), rail_center_z(RAIL_START_DEG + TOTAL_ROTATION_DEG))
print("Saved", os.path.join(ROOT, "scene.blend"))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BUILD DONE")
