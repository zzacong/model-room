"""Build Bath Time: a classic yellow rubber duck floating in a shallow pool.

Run:  Blender -b --factory-startup --python scripts/build_duck.py

Everything is modelled in metres at real scale. Geometry lives in the
`DuckSetup` collection (exported to model.glb); the studio sweep, lights and
cameras live in `Studio` and are never exported.

The duck is a low-resolution quad cage (lofted rings) smoothed by live
Catmull-Clark Subdivision Surface modifiers. No booleans are used anywhere.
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
CM = 0.01  # design values below are in centimetres, geometry is stored in metres

# ----------------------------------------------------------------------------- dimensions
DUCK_TARGET_LENGTH = 0.100  # 10 cm nose-to-tail
SUBMERGED_FRACTION = 0.30  # share of the duck's height below the waterline

WATER_RADIUS = 9.82  # cm
WATER_BOTTOM_Z = -3.09  # cm, 1 mm above the basin floor
WATER_SEGMENTS = 112
WATER_RINGS = 54
RIPPLE_CENTER_Y = 0.15  # cm

BASIN_SEGMENTS = 128
# Basin inner radius 9.84 cm, outer radius 11.00 cm, floor 3.10 cm below the surface.
BASIN_PROFILE = [
    (0.00, -3.60),
    (7.70, -3.60),
    (8.25, -3.52),
    (9.20, -3.20),
    (10.12, -2.60),
    (10.70, -1.60),
    (10.96, -0.45),
    (11.00, 0.28),
    (10.86, 0.66),
    (10.55, 0.80),
    (10.22, 0.80),
    (9.98, 0.70),
    (9.84, 0.46),
    (9.84, -2.68),
    (9.72, -2.98),
    (9.42, -3.10),
    (0.00, -3.10),
]
FLOOR_Z = BASIN_PROFILE[0][1] * CM

# Duck spine from raised tail tip to crown, in duck-local centimetres:
# (y, z, half_width_x, radius_along_spine_normal)
# The duck faces -Y. The ring normal points up over the back and back over the
# head, so the same loft flows body -> chest -> neck -> head without a seam.
DUCK_SPINE = [
    (4.62, 4.95, 0.02, 0.02),   # slightly raised, rounded tail tip (pole)
    (4.38, 4.58, 0.56, 0.48),
    (3.95, 4.06, 1.26, 0.92),
    (3.30, 3.55, 1.95, 1.42),
    (2.55, 3.05, 2.25, 1.85),   # full rounded rump
    (1.55, 2.68, 2.58, 2.20),
    (0.40, 2.40, 2.80, 2.38),   # plump body, belly touches z = 0
    (-0.80, 2.36, 2.70, 2.28),
    (-1.72, 2.56, 2.24, 2.02),  # fuller chest shoulder
    (-2.25, 3.04, 1.80, 1.66),  # short, thick neck base
    (-2.48, 3.68, 1.62, 1.54),  # neck waist
    (-2.52, 4.24, 1.78, 1.70),  # throat into head
    (-2.52, 4.86, 2.02, 1.96),
    (-2.52, 5.46, 2.10, 2.05),  # head centre
    (-2.52, 6.02, 2.02, 1.97),
    (-2.52, 6.54, 1.74, 1.68),
    (-2.52, 6.96, 1.22, 1.16),
    (-2.52, 7.22, 0.42, 0.38),
    (-2.52, 7.30, 0.02, 0.02),  # crown (pole)
]
DUCK_SPINE_SAMPLES = 3

# Molded wings: flattened teardrops laid onto the body flank by raycasting
# the evaluated body, so each sits half-buried with a soft raised profile.
WING_SECTIONS = [
    (-0.60, 2.62, 0.02, 0.02),  # leading tip (pole)
    (-0.38, 2.64, 0.20, 0.34),
    (0.08, 2.66, 0.34, 0.60),
    (0.62, 2.70, 0.42, 0.74),
    (1.22, 2.78, 0.40, 0.72),
    (1.78, 2.90, 0.32, 0.56),
    (2.20, 3.02, 0.20, 0.34),
    (2.42, 3.12, 0.02, 0.02),   # trailing tip (pole)
]
WING_EMBED = 0.21  # cm of the wing thickness buried in the body

# Flat spatula bill in two lobes that meet in a soft smile crease.
UPPER_BILL = [
    (-4.05, 5.60, 0.95, 0.36),  # buried in the head
    (-4.40, 5.60, 1.24, 0.33),
    (-4.80, 5.58, 1.42, 0.29),
    (-5.18, 5.55, 1.50, 0.25),
    (-5.46, 5.56, 1.44, 0.21),
    (-5.64, 5.59, 1.16, 0.17),
    (-5.75, 5.63, 0.72, 0.13),
    (-5.80, 5.66, 0.03, 0.03),  # tip (pole)
]
LOWER_BILL = [
    (-4.05, 5.20, 0.85, 0.26),
    (-4.40, 5.19, 1.10, 0.24),
    (-4.80, 5.18, 1.26, 0.22),
    (-5.15, 5.19, 1.32, 0.20),
    (-5.40, 5.22, 1.22, 0.17),
    (-5.56, 5.26, 0.88, 0.14),
    (-5.65, 5.30, 0.46, 0.10),
    (-5.69, 5.33, 0.03, 0.03),  # tip (pole)
]

# Eyes: direction from the head centre (cm) and oval radii (tangent, vertical, normal).
HEAD_CENTRE = Vector((0.0, -2.52, 5.58))
EYE_DIRECTION = Vector((0.80, -0.54, 0.18))
EYE_RADII = (0.34, 0.38, 0.26)
EYE_EMBED = 0.11


# ----------------------------------------------------------------------------- helpers
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def principled(name, base, roughness, specular=0.5, coat=0.0, coat_roughness=0.03,
               ior=1.45, transmission=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = ior
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    return mat


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def mesh_from_data(name, verts, faces, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = smooth
    return me


def add_subsurf(obj, levels=2):
    mod = obj.modifiers.new("Subdivision", "SUBSURF")
    mod.subdivision_type = "CATMULL_CLARK"
    mod.levels = levels
    mod.render_levels = levels
    return mod


def catmull_rom(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return tuple(
        0.5
        * (
            2.0 * p1[i]
            + (-p0[i] + p2[i]) * t
            + (2.0 * p0[i] - 5.0 * p1[i] + 4.0 * p2[i] - p3[i]) * t2
            + (-p0[i] + 3.0 * p1[i] - 3.0 * p2[i] + p3[i]) * t3
        )
        for i in range(len(p1))
    )


def sample_chain(points, per_segment):
    out = []
    n = len(points)
    for i in range(n - 1):
        p0 = points[max(i - 1, 0)]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[min(i + 2, n - 1)]
        for s in range(per_segment):
            out.append(catmull_rom(p0, p1, p2, p3, s / per_segment))
    out.append(points[-1])
    return out


def loft_from_loops(name, loops, start_pole=None, end_pole=None, cap_start=False, cap_end=False):
    """Quad strips between equal-length vertex loops, with pole or n-gon ends."""
    verts = []
    faces = []
    rings = []
    for loop in loops:
        idx = []
        for point in loop:
            idx.append(len(verts))
            verts.append(tuple(point))
        rings.append(idx)
    count = len(loops[0])
    if start_pole is not None:
        pole = len(verts)
        verts.append(tuple(start_pole))
        for k in range(count):
            faces.append((pole, rings[0][(k + 1) % count], rings[0][k]))
    elif cap_start:
        faces.append(tuple(reversed(rings[0])))
    for a, b in zip(rings, rings[1:]):
        for k in range(count):
            k2 = (k + 1) % count
            faces.append((a[k], a[k2], b[k2], b[k]))
    if end_pole is not None:
        pole = len(verts)
        verts.append(tuple(end_pole))
        for k in range(count):
            faces.append((pole, rings[-1][k], rings[-1][(k + 1) % count]))
    elif cap_end:
        faces.append(tuple(rings[-1]))
    return mesh_from_data(name, verts, faces)


def evaluated_bounds(objects):
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    mins = Vector((float("inf"),) * 3)
    maxs = Vector((float("-inf"),) * 3)
    for obj in objects:
        ev = obj.evaluated_get(deps)
        mesh = ev.to_mesh()
        for vert in mesh.vertices:
            p = ev.matrix_world @ vert.co
            mins = Vector(map(min, mins, p))
            maxs = Vector(map(max, maxs, p))
        ev.to_mesh_clear()
    return mins, maxs


def smoothstep(edge0, edge1, value):
    t = max(0.0, min(1.0, (value - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "BathTime"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_SETUP = new_collection("DuckSetup", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
MAT_YELLOW = principled(
    "RubberDuck_Yellow", srgb(255, 202, 0), roughness=0.26, coat=0.16, coat_roughness=0.10
)
MAT_ORANGE = principled(
    "RubberDuck_BeakOrange", srgb(255, 106, 0), roughness=0.30, coat=0.10, coat_roughness=0.15
)
MAT_EYE = principled(
    "RubberDuck_EyeBlack", srgb(8, 8, 10), roughness=0.035, coat=1.0, coat_roughness=0.02, ior=1.52
)
MAT_BASIN = principled(
    "Pool_Ceramic", srgb(136, 170, 167), roughness=0.50, coat=0.18, coat_roughness=0.18
)
MAT_WATER = principled(
    "Water_Clear", (0.80, 0.95, 0.98, 1.0), roughness=0.02, ior=1.333, transmission=1.0
)
# Pale aqua volume absorption gives the shallow water depth without tinting the duck.
vol = MAT_WATER.node_tree.nodes.new("ShaderNodeVolumeAbsorption")
vol.inputs["Color"].default_value = (0.40, 0.82, 0.90, 1.0)
vol.inputs["Density"].default_value = 10.0
out = next(n for n in MAT_WATER.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
MAT_WATER.node_tree.links.new(vol.outputs["Volume"], out.inputs["Volume"])

MAT_SWEEP = principled("Studio_TealSweep", srgb(84, 113, 117), roughness=0.88, specular=0.25)


# ----------------------------------------------------------------------------- duck body
def build_body():
    chain = sample_chain(DUCK_SPINE, DUCK_SPINE_SAMPLES)
    sections = []
    for y, z, rx, rn in chain:
        sections.append((y, z, max(rx, 0.02), max(rn, 0.02)))

    loops = []
    for i in range(1, len(sections) - 1):
        y, z, rx, rn = sections[i]
        y_prev, z_prev = sections[i - 1][0], sections[i - 1][1]
        y_next, z_next = sections[i + 1][0], sections[i + 1][1]
        ty, tz = y_next - y_prev, z_next - z_prev
        length = math.hypot(ty, tz)
        ty, tz = ty / length, tz / length
        ny, nz = tz, -ty  # in-plane normal, up over the back and back over the head
        loop = []
        for k in range(16):
            angle = 2.0 * math.pi * k / 16
            cx, sn = math.cos(angle), math.sin(angle)
            loop.append(
                (
                    rx * cx * CM,
                    (y + ny * rn * sn) * CM,
                    (z + nz * rn * sn) * CM,
                )
            )
        loops.append(loop)

    first, last = sections[0], sections[-1]
    mesh = loft_from_loops(
        "Duck_Body",
        loops,
        start_pole=(0.0, first[0] * CM, first[1] * CM),
        end_pole=(0.0, last[0] * CM, last[1] * CM),
    )
    mesh.materials.append(MAT_YELLOW)
    obj = bpy.data.objects.new("Duck_Body", mesh)
    C_SETUP.objects.link(obj)
    add_subsurf(obj, 2)
    return obj


def raycast_body(body, origin_cm, direction):
    """Raycast the evaluated body surface in duck-local centimetres."""
    deps = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(deps)
    origin = Vector(origin_cm) * CM
    direction = Vector(direction).normalized()
    hit, location, normal, _ = ev.ray_cast(origin, direction)
    if not hit:
        raise RuntimeError(f"body raycast missed from {origin_cm} along {direction}")
    return location / CM, normal.normalized()


def build_wing(body, side):
    suffix = "L" if side < 0 else "R"
    sections = []
    for y, zc, rx, rz in WING_SECTIONS:
        surface, _ = raycast_body(body, (0.4, y, zc), (side, 0.0, 0.0))
        xc = surface.x - side * WING_EMBED
        sections.append((xc, y, zc, max(rx, 0.02), max(rz, 0.02)))

    loops = []
    for xc, y, zc, rx, rz in sections[1:-1]:
        loop = []
        for k in range(16):
            angle = 2.0 * math.pi * k / 16
            loop.append(
                (
                    (xc + rx * math.cos(angle)) * CM,
                    y * CM,
                    (zc + rz * math.sin(angle)) * CM,
                )
            )
        loops.append(loop)
    first, last = sections[0], sections[-1]
    mesh = loft_from_loops(
        f"Duck_Wing_{suffix}",
        loops,
        start_pole=(first[0] * CM, first[1] * CM, first[2] * CM),
        end_pole=(last[0] * CM, last[1] * CM, last[2] * CM),
    )
    mesh.materials.append(MAT_YELLOW)
    obj = bpy.data.objects.new(f"Duck_Wing_{suffix}", mesh)
    C_SETUP.objects.link(obj)
    add_subsurf(obj, 2)
    return obj


def build_bill(name, sections):
    loops = []
    for y, zc, rx, rz in sections[1:-1]:
        loop = []
        for k in range(16):
            angle = 2.0 * math.pi * k / 16
            loop.append(
                (
                    rx * math.cos(angle) * CM,
                    y * CM,
                    (zc + rz * math.sin(angle)) * CM,
                )
            )
        loops.append(loop)
    first, last = sections[0], sections[-1]
    mesh = loft_from_loops(
        name,
        loops,
        start_pole=(0.0, first[0] * CM, first[1] * CM),
        end_pole=(0.0, last[0] * CM, last[1] * CM),
    )
    mesh.materials.append(MAT_ORANGE)
    obj = bpy.data.objects.new(name, mesh)
    C_SETUP.objects.link(obj)
    add_subsurf(obj, 2)
    return obj


def build_eye(body, side):
    suffix = "L" if side < 0 else "R"
    direction = Vector((EYE_DIRECTION.x * side, EYE_DIRECTION.y, EYE_DIRECTION.z))
    surface, normal = raycast_body(body, HEAD_CENTRE, direction)
    normal.normalize()
    centre = surface - normal * EYE_EMBED

    z_axis = normal
    x_axis = Vector((0.0, 0.0, 1.0)).cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    rt, rv, rn = EYE_RADII

    segments, rings = 24, 14
    verts = []
    faces = []
    verts.append(tuple((centre + z_axis * rn) * CM))
    for i in range(1, rings):
        phi = math.pi * i / rings
        for k in range(segments):
            theta = 2.0 * math.pi * k / segments
            p = (
                centre
                + x_axis * (rt * math.sin(phi) * math.cos(theta))
                + y_axis * (rv * math.sin(phi) * math.sin(theta))
                + z_axis * (rn * math.cos(phi))
            )
            verts.append(tuple(p * CM))
    bottom = len(verts)
    verts.append(tuple((centre - z_axis * rn) * CM))

    for k in range(segments):
        k2 = (k + 1) % segments
        faces.append((0, 1 + k, 1 + k2))
    for i in range(rings - 2):
        a = 1 + i * segments
        b = a + segments
        for k in range(segments):
            k2 = (k + 1) % segments
            faces.append((a + k, b + k, b + k2, a + k2))
    last = 1 + (rings - 2) * segments
    for k in range(segments):
        k2 = (k + 1) % segments
        faces.append((bottom, last + k2, last + k))

    mesh = mesh_from_data(f"Duck_Eye_{suffix}", verts, faces)
    mesh.materials.append(MAT_EYE)
    obj = bpy.data.objects.new(f"Duck_Eye_{suffix}", mesh)
    C_SETUP.objects.link(obj)
    return obj


body = build_body()
wing_r = build_wing(body, 1)
wing_l = build_wing(body, -1)
bill_upper = build_bill("Duck_Beak_Upper", UPPER_BILL)
bill_lower = build_bill("Duck_Beak_Lower", LOWER_BILL)
eye_r = build_eye(body, 1)
eye_l = build_eye(body, -1)

duck_parts = [body, wing_r, wing_l, bill_upper, bill_lower, eye_r, eye_l]

# ----------------------------------------------------------------------------- fit duck to 10 cm and waterline
mins, maxs = evaluated_bounds(duck_parts)
length = maxs.y - mins.y
scale = DUCK_TARGET_LENGTH / length
for obj in duck_parts:
    obj.data.transform(Matrix.Scale(scale, 4))

mins, maxs = evaluated_bounds(duck_parts)
height = maxs.z - mins.z
waterline_local = mins.z + SUBMERGED_FRACTION * height
y_centre = 0.5 * (mins.y + maxs.y)
for obj in duck_parts:
    obj.data.transform(Matrix.Translation((0.0, -y_centre, -waterline_local)))

mins, maxs = evaluated_bounds(duck_parts)
duck_height = maxs.z - mins.z
duck_length = maxs.y - mins.y
duck_width = maxs.x - mins.x
submerged = -mins.z / duck_height
print(
    "DUCK_DIMS_CM",
    "length", round(duck_length * 100, 2),
    "width", round(duck_width * 100, 2),
    "height", round(duck_height * 100, 2),
)
print(
    "DUCK_WATERLINE_CM",
    "bottom", round(mins.z * 100, 2),
    "top", round(maxs.z * 100, 2),
    "submerged_fraction", round(submerged, 4),
)


# ----------------------------------------------------------------------------- water + basin
def water_height_cm(x_cm, y_cm):
    r = math.hypot(x_cm, y_cm - RIPPLE_CENTER_Y)
    theta = math.atan2(y_cm - RIPPLE_CENTER_Y, x_cm)
    env = smoothstep(3.5, 4.9, r)
    decay = math.exp(-max(0.0, r - 4.6) / 5.8)
    h = 0.080 * env * decay * (1.0 + 0.18 * math.cos(3.0 * theta + 0.6)) * math.sin(
        2.0 * math.pi * (r - 4.6) / 2.55
    )
    h += 0.040 * env * decay * (1.0 + 0.20 * math.sin(2.0 * theta - 0.4)) * math.sin(
        2.0 * math.pi * (r - 4.6) / 1.55 + 0.8
    )
    # Capillary rise where the water meets the basin wall.
    h += 0.070 * smoothstep(WATER_RADIUS - 1.0, WATER_RADIUS, r)
    return h


def build_water():
    segs = WATER_SEGMENTS
    rings = WATER_RINGS
    verts = []
    faces = []

    centre = len(verts)
    verts.append((0.0, RIPPLE_CENTER_Y * CM, water_height_cm(0.0, RIPPLE_CENTER_Y) * CM))
    top_rings = []
    for j in range(1, rings + 1):
        radius = WATER_RADIUS * j / rings
        ring = []
        for k in range(segs):
            theta = 2.0 * math.pi * k / segs
            x = radius * math.cos(theta)
            y = RIPPLE_CENTER_Y + radius * math.sin(theta)
            ring.append(len(verts))
            verts.append((x * CM, y * CM, water_height_cm(x, y) * CM))
        top_rings.append(ring)

    for k in range(segs):
        k2 = (k + 1) % segs
        faces.append((centre, top_rings[0][k], top_rings[0][k2]))
    for a, b in zip(top_rings, top_rings[1:]):
        for k in range(segs):
            k2 = (k + 1) % segs
            faces.append((a[k], b[k], b[k2], a[k2]))

    bottom_ring = []
    for k in range(segs):
        theta = 2.0 * math.pi * k / segs
        x = WATER_RADIUS * math.cos(theta)
        y = RIPPLE_CENTER_Y + WATER_RADIUS * math.sin(theta)
        bottom_ring.append(len(verts))
        verts.append((x * CM, y * CM, WATER_BOTTOM_Z * CM))

    rim = top_rings[-1]
    for k in range(segs):
        k2 = (k + 1) % segs
        faces.append((rim[k], bottom_ring[k], bottom_ring[k2], rim[k2]))
    faces.append(tuple(reversed(bottom_ring)))

    mesh = mesh_from_data("Water_Surface", verts, faces)
    mesh.materials.append(MAT_WATER)
    obj = bpy.data.objects.new("Water_Surface", mesh)
    C_SETUP.objects.link(obj)
    return obj


def revolve_mesh(name, profile, segments):
    verts = []
    rings = []
    for r, z in profile:
        if r < 1e-9:
            rings.append(("pole", len(verts)))
            verts.append((0.0, 0.0, z * CM))
            continue
        indices = []
        for k in range(segments):
            angle = 2.0 * math.pi * k / segments
            indices.append(len(verts))
            verts.append((r * math.cos(angle) * CM, r * math.sin(angle) * CM, z * CM))
        rings.append(("ring", indices))
    faces = []
    for (kind_a, a), (kind_b, b) in zip(rings, rings[1:]):
        if kind_a == "pole" and kind_b == "ring":
            for k in range(segments):
                faces.append((a, b[k], b[(k + 1) % segments]))
        elif kind_a == "ring" and kind_b == "pole":
            for k in range(segments):
                faces.append((a[k], b, a[(k + 1) % segments]))
        else:
            for k in range(segments):
                k2 = (k + 1) % segments
                faces.append((a[k], b[k], b[k2], a[k2]))
    return mesh_from_data(name, verts, faces)


basin_mesh = revolve_mesh("Pool_Basin", BASIN_PROFILE, BASIN_SEGMENTS)
basin_mesh.materials.append(MAT_BASIN)
basin = bpy.data.objects.new("Pool_Basin", basin_mesh)
C_SETUP.objects.link(basin)

water = build_water()

# ----------------------------------------------------------------------------- studio sweep
def build_sweep_mesh(name, width, y_floor_end, bend_radius, wall_height):
    profile = [(-3.0, 0.0)]
    steps = 24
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
    return mesh_from_data(name, verts, faces)


sweep_mesh = build_sweep_mesh("Studio_Sweep", 4.0, 0.55, 0.45, 2.4)
sweep_mesh.materials.append(MAT_SWEEP)
sweep = bpy.data.objects.new("Studio_Sweep", sweep_mesh)
C_STUDIO.objects.link(sweep)
sweep.location = (0.0, 0.0, FLOOR_Z)

# ----------------------------------------------------------------------------- world + lights
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.34, 0.44, 0.48, 1.0)
bg.inputs[1].default_value = 0.18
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


add_area(
    "Light_Key_Softbox",
    (-0.32, -0.52, 0.55),
    (0.0, -0.01, 0.015),
    0.56,
    11.0,
    color=(1.0, 0.96, 0.90),
    size_y=0.42,
)
add_area(
    "Light_Fill_Cool",
    (0.52, -0.28, 0.30),
    (0.0, 0.0, 0.015),
    0.56,
    4.5,
    color=(0.88, 0.94, 1.0),
)
add_area(
    "Light_Rim_Strip",
    (-0.30, 0.46, 0.42),
    (0.0, 0.01, 0.03),
    0.14,
    12.0,
    color=(1.0, 0.95, 0.88),
    size_y=0.40,
)
add_area(
    "Light_Top_Softbox",
    (0.02, -0.04, 0.72),
    (0.0, 0.0, 0.0),
    0.52,
    5.0,
    color=(0.94, 0.97, 1.0),
    size_y=0.38,
)
add_area(
    "Light_Backdrop_Wash",
    (0.0, 0.42, 0.72),
    (0.0, 1.0, 0.35),
    0.7,
    7.0,
    color=(0.82, 0.95, 1.0),
    size_y=0.5,
)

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
    data.clip_start = 0.01
    data.clip_end = 80.0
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
    loc = target + Vector(
        (
            distance * math.cos(el) * math.sin(az),
            -distance * math.cos(el) * math.cos(az),
            distance * math.sin(el),
        )
    )
    return add_camera(name, loc, target, lens, res, exposure=exposure)


cam_hero = orbit_camera("Cam_Hero", (0.0, -0.006, 0.010), 35.0, 21.5, 0.435, 70.0, (1600, 1000))
scene.camera = cam_hero
orbit_camera("Cam_Detail", (0.0, -0.026, 0.015), 46.0, 11.0, 0.34, 88.0, (1600, 1000))
add_camera(
    "Cam_Profile",
    (-0.75, 0.0, 0.055),
    (0.0, 0.0, 0.004),
    70.0,
    (1600, 1000),
    ortho_scale=0.175,
)
add_camera(
    "Cam_Top",
    (0.0, 0.0, 0.80),
    (0.0, 0.0, 0.0),
    50.0,
    (1200, 1200),
    ortho_scale=0.255,
    euler=(0.0, 0.0, 0.0),
)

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
scene.cycles.max_bounces = 16
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 12
scene.cycles.transparent_max_bounces = 8
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = True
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
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- report + save
bpy.context.view_layer.update()
print("DuckSetup objects:", [(o.name, o.type, len(o.data.polygons)) for o in C_SETUP.objects])
print(
    "WATER_BOUNDS_CM",
    "radius", WATER_RADIUS,
    "surface_z", 0.0,
    "bottom_z", WATER_BOTTOM_Z,
)
print("FLOOR_Z_M", round(FLOOR_Z, 4))
print("Saved", os.path.join(ROOT, "scene.blend"))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BUILD DONE")
