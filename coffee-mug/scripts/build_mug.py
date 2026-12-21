"""Build the Coffee Break low-poly mug, coffee and oak coaster in Blender.

Run:  Blender --background --factory-startup --python scripts/build_mug.py

Everything is modelled in metres at real scale so the web export needs no unit
conversion. Geometry lives in the `CoffeeSetup` collection; the lighting rig,
tabletop and cameras live in `Studio` and are never exported.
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
R = math.radians

# ----------------------------------------------------------------------------- dimensions
# Real-world sizes from the brief: 10 cm mug on a 12 cm x 1 cm coaster.
MUG_HEIGHT = 0.100
COASTER_RADIUS = 0.060
COASTER_THICKNESS = 0.010
COFFEE_LEVEL = 0.80 * MUG_HEIGHT  # liquid surface above the mug base
COFFEE_RADIUS = 0.0336  # overlaps the tapered inner wall so no seam can show
COFFEE_THICKNESS = 0.0008

MUG_SIDES = 16
COASTER_SIDES = 32
COFFEE_SIDES = 32
HANDLE_SIDES = 8
HANDLE_SEGMENTS = 14
HANDLE_HALF_DEPTH_Y = 0.0044  # hand-comfortable oval cross-section
HANDLE_HALF_DEPTH_N = 0.0040

# Profile (radius, z) revolved around Z, from bottom centre to inner floor
# centre. The last two inner-wall points set the coffee radius at 80% height.
MUG_PROFILE = [
    (0.0000, 0.0000),
    (0.0294, 0.0000),  # flat foot
    (0.0322, 0.0032),  # foot chamfer
    (0.0340, 0.0125),  # lower body
    (0.0386, 0.0770),  # upper body (slight taper)
    (0.0402, 0.0915),  # shoulder
    (0.0408, 0.0980),  # outer rim
    (0.0395, 0.1000),  # rim top, outer corner
    (0.0371, 0.1000),  # rim top, inner corner
    (0.0356, 0.0985),  # inner rim bevel
    (0.0349, 0.0925),  # inner wall upper
    (0.0330, 0.0770),  # inner wall mid
    (0.0286, 0.0140),  # inner wall lower
    (0.0272, 0.0120),  # inner floor fillet
    (0.0000, 0.0120),  # inner floor centre
]

# Coaster with soft chamfers and one shallow turned groove on top.
COASTER_PROFILE = [
    (0.0000, 0.0000),
    (0.0584, 0.0000),
    (0.0600, 0.0016),
    (0.0600, 0.0084),
    (0.0584, 0.0100),
    (0.0530, 0.0100),  # groove outer lip
    (0.0517, 0.0088),  # groove floor
    (0.0504, 0.0100),  # groove inner lip
    (0.0000, 0.0100),
]

# Cubic Bezier centreline of the handle in the mug's XZ plane, bottom attach
# to top attach. Both end caps sit inside the ceramic wall thickness, so the
# handle emerges from the body with no gap and never pokes into the cavity.
HANDLE_CURVE = (
    (0.0325, 0.0280),
    (0.0720, 0.0235),
    (0.0760, 0.0800),
    (0.0356, 0.0745),
)


# ----------------------------------------------------------------------------- helpers
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def principled(name, base, roughness, specular=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    return mat


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def mesh_from_pydata(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = False  # deliberate faceted low-poly shading
    return me


# ----------------------------------------------------------------------------- geometry
def revolve_mesh(name, profile, segments, phase=0.0):
    """Revolve a closed (r, z) profile around Z. r == 0 points become poles."""
    verts = []
    rings = []
    for r, z in profile:
        if r < 1e-9:
            rings.append(("pole", len(verts)))
            verts.append((0.0, 0.0, z))
            continue
        indices = []
        for k in range(segments):
            angle = phase + 2.0 * math.pi * k / segments
            indices.append(len(verts))
            verts.append((r * math.cos(angle), r * math.sin(angle), z))
        rings.append(("ring", indices))

    faces = []
    for (kind_a, a), (kind_b, b) in zip(rings, rings[1:]):
        if kind_a == "pole" and kind_b == "ring":
            for k in range(segments):
                faces.append((a, b[k], b[(k + 1) % segments]))
        elif kind_a == "ring" and kind_b == "pole":
            for k in range(segments):
                faces.append((a[k], b, a[(k + 1) % segments]))
        elif kind_a == "ring" and kind_b == "ring":
            for k in range(segments):
                faces.append((a[k], b[k], b[(k + 1) % segments], a[(k + 1) % segments]))
    return mesh_from_pydata(name, verts, faces)


def bezier_point(t, pts):
    (x0, z0), (x1, z1), (x2, z2), (x3, z3) = pts
    mt = 1.0 - t
    x = mt**3 * x0 + 3 * mt * mt * t * x1 + 3 * mt * t * t * x2 + t**3 * x3
    z = mt**3 * z0 + 3 * mt * mt * t * z1 + 3 * mt * t * t * z2 + t**3 * z3
    return x, z


def bezier_tangent(t, pts):
    (x0, z0), (x1, z1), (x2, z2), (x3, z3) = pts
    mt = 1.0 - t
    x = 3 * mt * mt * (x1 - x0) + 6 * mt * t * (x2 - x1) + 3 * t * t * (x3 - x2)
    z = 3 * mt * mt * (z1 - z0) + 6 * mt * t * (z2 - z1) + 3 * t * t * (z3 - z2)
    return x, z


def handle_mesh(name):
    """Sweep an 8-sided oval tube along the handle curve, with buried end caps."""
    verts = []
    for i in range(HANDLE_SEGMENTS + 1):
        t = i / HANDLE_SEGMENTS
        cx, cz = bezier_point(t, HANDLE_CURVE)
        tx, tz = bezier_tangent(t, HANDLE_CURVE)
        length = math.hypot(tx, tz)
        tx, tz = tx / length, tz / length
        nx, nz = tz, -tx  # in-plane normal
        for k in range(HANDLE_SIDES):
            phi = 2.0 * math.pi * k / HANDLE_SIDES + math.pi / HANDLE_SIDES
            y = HANDLE_HALF_DEPTH_Y * math.cos(phi)
            n = HANDLE_HALF_DEPTH_N * math.sin(phi)
            verts.append((cx + nx * n, y, cz + nz * n))

    faces = []
    for i in range(HANDLE_SEGMENTS):
        a = i * HANDLE_SIDES
        b = (i + 1) * HANDLE_SIDES
        for k in range(HANDLE_SIDES):
            k2 = (k + 1) % HANDLE_SIDES
            faces.append((a + k, a + k2, b + k2, b + k))
    faces.append(tuple(range(HANDLE_SIDES)))  # bottom cap (buried)
    last = HANDLE_SEGMENTS * HANDLE_SIDES
    faces.append(tuple(last + k for k in reversed(range(HANDLE_SIDES))))  # top cap (buried)
    return mesh_from_pydata(name, verts, faces)


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "CoffeeBreak"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_SETUP = new_collection("CoffeeSetup", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
MAT_CERAMIC = principled("Ceramic_MatteWhite", srgb(244, 240, 232), roughness=0.46)
MAT_COFFEE = principled("Coffee_DarkRoast", srgb(52, 29, 17), roughness=0.16)
MAT_OAK = principled("Oak_Warm", srgb(166, 114, 68), roughness=0.6)
MAT_TABLE = principled("Studio_SageTable", srgb(124, 142, 127), roughness=0.9, specular=0.3)

# ----------------------------------------------------------------------------- CoffeeSetup
mug_body = revolve_mesh("Mug", MUG_PROFILE, MUG_SIDES)
mug_body.materials.append(MAT_CERAMIC)
mug = bpy.data.objects.new("Mug", mug_body)
C_SETUP.objects.link(mug)

handle_data = handle_mesh("Mug_HandleBuild")
handle_data.materials.append(MAT_CERAMIC)
handle = bpy.data.objects.new("Mug_HandleBuild", handle_data)
C_SETUP.objects.link(handle)

# Fuse body and handle into one ceramic mesh object.
for obj in list(bpy.context.selected_objects):
    obj.select_set(False)
mug.select_set(True)
handle.select_set(True)
bpy.context.view_layer.objects.active = mug
bpy.ops.object.join()
mug.name = "Mug"
mug.data.name = "Mug"
mug.data.materials.clear()
mug.data.materials.append(MAT_CERAMIC)
mug.location = (0.0, 0.0, COASTER_THICKNESS)

coffee_profile = [
    (0.0000, -COFFEE_THICKNESS),
    (COFFEE_RADIUS, -COFFEE_THICKNESS),
    (COFFEE_RADIUS, 0.0000),
    (0.0000, 0.0000),
]
coffee_mesh = revolve_mesh("Coffee", coffee_profile, COFFEE_SIDES)
coffee_mesh.materials.append(MAT_COFFEE)
coffee = bpy.data.objects.new("Coffee", coffee_mesh)
C_SETUP.objects.link(coffee)
coffee.location = (0.0, 0.0, COASTER_THICKNESS + COFFEE_LEVEL)

coaster_mesh = revolve_mesh("Coaster", COASTER_PROFILE, COASTER_SIDES)
coaster_mesh.materials.append(MAT_OAK)
coaster = bpy.data.objects.new("Coaster", coaster_mesh)
C_SETUP.objects.link(coaster)
coaster.location = (0.0, 0.0, 0.0)

# ----------------------------------------------------------------------------- studio table
T = 15.0  # large enough that every camera ray hits the tabletop, never a horizon
table_mesh = bpy.data.meshes.new("Studio_Table")
table_mesh.from_pydata([(-T, -T, 0.0), (T, -T, 0.0), (T, T, 0.0), (-T, T, 0.0)], [], [(0, 1, 2, 3)])
table_mesh.materials.append(MAT_TABLE)
table = bpy.data.objects.new("Studio_Table", table_mesh)
C_STUDIO.objects.link(table)
table.location = (0.0, 0.0, -0.0004)

# ----------------------------------------------------------------------------- world
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.36, 0.40, 0.37, 1.0)
bg.inputs[1].default_value = 0.15
scene.world = world


# ----------------------------------------------------------------------------- lights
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
    return ob


add_area(
    "Light_Key_Softbox",
    (-0.36, -0.34, 0.50),
    (0.0, 0.0, 0.055),
    0.46,
    7.0,
    color=(1.0, 0.93, 0.84),
    size_y=0.34,
)
add_area(
    "Light_Fill_Cool",
    (0.46, -0.26, 0.22),
    (0.01, 0.0, 0.055),
    0.50,
    1.5,
    color=(0.82, 0.90, 1.0),
)
add_area(
    "Light_Rim_Warm",
    (0.20, 0.38, 0.36),
    (0.01, 0.0, 0.065),
    0.30,
    4.5,
    color=(1.0, 0.86, 0.72),
)
add_area(
    "Light_Top_Bounce",
    (-0.02, 0.0, 0.62),
    (0.0, 0.0, 0.055),
    0.45,
    0.5,
    color=(0.96, 0.98, 1.0),
    size_y=0.30,
)
# Placed on the hero camera's mirror direction so the coffee catches a soft sheen.
add_area(
    "Light_Coffee_Glint",
    (-0.278, 0.413, 0.323),
    (0.0, 0.0, 0.09),
    0.09,
    4.0,
    color=(1.0, 0.94, 0.86),
)

# ----------------------------------------------------------------------------- cameras
CAMERAS = {}


def add_camera(name, loc, target, lens, res, ortho_scale=None, exposure=0.0):
    data = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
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


# Hero: elevated three-quarter tabletop portrait, handle on the right, coffee visible.
add_camera(
    "Cam_Hero",
    (0.277, -0.411, 0.322),
    (0.010, 0.0, 0.050),
    70.0,
    (1600, 1000),
    exposure=0.0,
)
# Top: orthographic plan view that documents the hollow interior and coaster.
add_camera(
    "Cam_Top",
    (0.004, 0.0, 0.60),
    (0.004, 0.0, 0.05),
    50.0,
    (1200, 1200),
    ortho_scale=0.168,
    exposure=0.0,
)
# Profile: near-elevation orthographic view of the 10 cm mug + 1 cm coaster.
add_camera(
    "Cam_Profile",
    (0.004, -0.595, 0.126),
    (0.004, 0.0, 0.053),
    70.0,
    (1600, 1000),
    ortho_scale=0.144,
    exposure=0.0,
)
scene.camera = CAMERAS["Cam_Hero"]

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
scene.cycles.glossy_bounces = 4
scene.cycles.transmission_bounces = 2
scene.cycles.transparent_max_bounces = 4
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
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- save
bpy.context.view_layer.update()
print("CoffeeSetup objects:", [(o.name, o.type, len(o.data.polygons)) for o in C_SETUP.objects])

blend_path = os.path.join(ROOT, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)
print("BUILD DONE")
