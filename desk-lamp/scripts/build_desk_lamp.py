"""Build the Afterglow desk lamp scene in Blender.

Run:  Blender --background --factory-startup --python scripts/build_desk_lamp.py

Everything is modelled in metres at real scale. The exportable meshes live in
the `DeskLampSetup` collection; backdrop, lights and cameras live in `Studio`.
Hard-surface parts keep live Bevel / Solidify / Subdivision / Weighted Normal
modifiers in scene.blend; the GLB exporter applies them at export time.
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
TEX_DIR = os.path.join(ROOT, "assets", "textures")
R = math.radians

# ----------------------------------------------------------------------------- dimensions
# The lamp is modelled in a local frame whose +X axis is the direction the
# shade reaches; the whole frame is then yawed about Z so the hero camera
# gets a three-quarter view.
REACH_YAW = R(0.0)  # local +X is the shade reach; 0 = pointing to world +X

# Base stack (world Z, metres)
FOOT_RADIUS, FOOT_Z0, FOOT_Z1 = 0.083, 0.0000, 0.0080
BASE_RADIUS, BASE_Z0, BASE_Z1 = 0.095, 0.0060, 0.0340
DECK_RADIUS, DECK_Z0, DECK_Z1 = 0.070, 0.0335, 0.0395
COLLAR_RADIUS, COLLAR_Z0, COLLAR_Z1 = 0.0230, 0.0385, 0.0660

# Stem: two slim tubes meeting at a hinge exactly halfway up the lamp.
STEM_RADIUS = 0.0080
LOWER_TILT = R(8.0)  # lean from vertical toward +X
LOWER_LENGTH = 0.205
UPPER_TILT = R(22.0)
UPPER_LENGTH = 0.224
STEM_ROOT = Vector((0.0, 0.0, 0.0600))
LOWER_DIR = Vector((math.sin(LOWER_TILT), 0.0, math.cos(LOWER_TILT)))
UPPER_DIR = Vector((math.sin(UPPER_TILT), 0.0, math.cos(UPPER_TILT)))
HINGE = STEM_ROOT + LOWER_DIR * LOWER_LENGTH
STEM_TOP = HINGE + UPPER_DIR * UPPER_LENGTH

# Hinge
HINGE_RADIUS, HINGE_DEPTH = 0.0175, 0.0260
PIN_RADIUS, PIN_DEPTH, PIN_OFFSET = 0.0098, 0.0040, 0.0148

# Shade: wide cone whose axis is pitched 35 degrees below horizontal.
SHADE_PITCH_DEG = 35.0
SHADE_PITCH = R(SHADE_PITCH_DEG)
SHADE_AXIS = Vector((math.cos(SHADE_PITCH), 0.0, -math.sin(SHADE_PITCH)))  # opening direction
SHADE_TILT_Y = -(math.pi / 2.0 - SHADE_PITCH)  # Ry rotation that maps local -Z onto SHADE_AXIS
SHADE_TOP = STEM_TOP + SHADE_AXIS * 0.0120  # apex centre of the cone
SHADE_TOP_RADIUS = 0.0300
SHADE_RIM_RADIUS = 0.1080
SHADE_HEIGHT = 0.1213
SHADE_WALL = 0.0024
SHADE_SLANT = math.hypot(SHADE_RIM_RADIUS - SHADE_TOP_RADIUS, SHADE_HEIGHT)
SHADE_HALF_ANGLE_DEG = math.degrees(
    math.atan2(SHADE_RIM_RADIUS - SHADE_TOP_RADIUS, SHADE_HEIGHT)
)

NECK_RADIUS, NECK_DEPTH = 0.0225, 0.0400
NECK_OFFSET = -0.0110  # along SHADE_AXIS from SHADE_TOP (negative = behind the apex)

BULB_RADIUS, BULB_STRETCH = 0.0280, 1.08
BULB_DISTANCE = 0.0740  # from SHADE_TOP along the axis
SOCKET_RADIUS, SOCKET_DEPTH = 0.0150, 0.0480
SOCKET_CENTER = 0.0270

# Brushed-metal UV tile size in metres (U along the brushing direction).
U_TILE, V_TILE = 0.32, 0.08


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


def local_point(x, y, z):
    """Map a point from the lamp's plane frame (X reach, Y hinge axis, Z up) to world."""
    c, s = math.cos(REACH_YAW), math.sin(REACH_YAW)
    return Vector((x * c - y * s, x * s + y * c, z))


def local_rotation(tilt_y=0.0, tilt_x=0.0):
    """World rotation for an object modelled along local Z in the lamp plane."""
    return (
        Matrix.Rotation(REACH_YAW, 4, "Z")
        @ Matrix.Rotation(tilt_y, 4, "Y")
        @ Matrix.Rotation(tilt_x, 4, "X")
    )


def load_image(filename, non_color=True):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path)
    if non_color:
        image.colorspace_settings.name = "Non-Color"
    image.pack()
    return image


def principled_material(name, base, roughness, metallic=0.0, specular=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    return mat, bsdf


def add_brushed_normal(mat, bsdf, strength=0.75):
    nt = mat.node_tree
    normal_tex = nt.nodes.new("ShaderNodeTexImage")
    normal_tex.image = IMG_NORMAL
    normal_tex.label = "Brushed micro-grooves"
    normal_tex.location = (-620, -180)
    normal_map = nt.nodes.new("ShaderNodeNormalMap")
    normal_map.inputs["Strength"].default_value = strength
    normal_map.location = (-300, -180)
    nt.links.new(normal_tex.outputs["Color"], normal_map.inputs["Color"])
    nt.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])


def brushed_metal_material(name):
    mat, bsdf = principled_material(name, (0.150, 0.158, 0.174, 1.0), 0.35, metallic=1.0)
    nt = mat.node_tree
    orm = nt.nodes.new("ShaderNodeTexImage")
    orm.image = IMG_ORM
    orm.label = "Brushed ORM (G roughness, B metallic)"
    orm.location = (-620, 160)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-300, 160)
    nt.links.new(orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    add_brushed_normal(mat, bsdf, strength=0.75)
    return mat


def emissive_material(name, base, roughness, emission, strength, metallic=0.0):
    mat, bsdf = principled_material(name, base, roughness, metallic=metallic)
    bsdf.inputs["Emission Color"].default_value = emission
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat, bsdf


# ----------------------------------------------------------------------------- mesh builders
def lathe_mesh(name, profile, segments, materials, uv_offset=(0.0, 0.0), smooth=True):
    """Revolve an (r, z) profile around local Z with brushed-metal UVs.

    A counter-clockwise profile in the (r, z) plane produces outward normals.
    Poles (r == 0) become single vertices; U runs along angle and V along the
    profile arc length so the brushed texture wraps as spun/circular brushing.
    """
    area = 0.0
    for (r0, z0), (r1, z1) in zip(profile, profile[1:]):
        area += r0 * z1 - r1 * z0
    if area < 0.0:
        profile = list(reversed(profile))

    lengths = [0.0]
    for (r0, z0), (r1, z1) in zip(profile, profile[1:]):
        lengths.append(lengths[-1] + math.hypot(r1 - r0, z1 - z0))
    radii = [r for r, _ in profile if r > 1e-9]
    r_mean = sum(radii) / len(radii)
    u_repeats = max(0.06, 2.0 * math.pi * r_mean / U_TILE)
    u0, v0 = uv_offset

    verts, rings = [], []
    for (r, z), length in zip(profile, lengths):
        v = v0 + length / V_TILE
        if r < 1e-9:
            rings.append(("pole", len(verts), v))
            verts.append((0.0, 0.0, z))
        else:
            indices = []
            for k in range(segments):
                angle = 2.0 * math.pi * k / segments
                indices.append(len(verts))
                verts.append((r * math.cos(angle), r * math.sin(angle), z))
            rings.append(("ring", indices, v))

    def u_at(k):
        return u0 + u_repeats * k / segments

    faces, face_uvs = [], []
    for (kind_a, a, va), (kind_b, b, vb) in zip(rings, rings[1:]):
        if kind_a == "pole" and kind_b == "ring":
            for k in range(segments):
                k2 = (k + 1) % segments
                faces.append((a, b[k2], b[k]))
                face_uvs.append([(u_at(k + 0.5), va), (u_at(k + 1), vb), (u_at(k), vb)])
        elif kind_a == "ring" and kind_b == "pole":
            for k in range(segments):
                k2 = (k + 1) % segments
                faces.append((a[k], a[k2], b))
                face_uvs.append([(u_at(k), va), (u_at(k + 1), va), (u_at(k + 0.5), vb)])
        else:
            for k in range(segments):
                k2 = (k + 1) % segments
                faces.append((a[k], a[k2], b[k2], b[k]))
                face_uvs.append(
                    [(u_at(k), va), (u_at(k + 1), va), (u_at(k + 1), vb), (u_at(k), vb)]
                )

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly, face, uvs in zip(mesh.polygons, faces, face_uvs):
        lookup = dict(zip(face, uvs))
        for loop_index in poly.loop_indices:
            uv_layer.data[loop_index].uv = lookup[mesh.loops[loop_index].vertex_index]
    for mat in materials:
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = smooth
    mesh.validate()
    mesh.update()
    return mesh


def torus_mesh(name, major_radius, minor_radius, major_segments, minor_segments, material):
    verts, faces, face_uvs = [], [], []
    u_repeats = 2.0 * math.pi * major_radius / U_TILE
    v_repeats = 2.0 * math.pi * minor_radius / V_TILE
    for i in range(major_segments):
        theta = 2.0 * math.pi * i / major_segments
        for j in range(minor_segments):
            psi = 2.0 * math.pi * j / minor_segments
            ring = major_radius + minor_radius * math.cos(psi)
            verts.append((ring * math.cos(theta), ring * math.sin(theta), minor_radius * math.sin(psi)))
    for i in range(major_segments):
        i2 = (i + 1) % major_segments
        for j in range(minor_segments):
            j2 = (j + 1) % minor_segments
            faces.append(
                (i * minor_segments + j, i2 * minor_segments + j, i2 * minor_segments + j2, i * minor_segments + j2)
            )
            face_uvs.append(
                [
                    (u_repeats * i / major_segments, v_repeats * j / minor_segments),
                    (u_repeats * (i + 1) / major_segments, v_repeats * j / minor_segments),
                    (u_repeats * (i + 1) / major_segments, v_repeats * (j + 1) / minor_segments),
                    (u_repeats * i / major_segments, v_repeats * (j + 1) / minor_segments),
                ]
            )
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly, face, uvs in zip(mesh.polygons, faces, face_uvs):
        lookup = dict(zip(face, uvs))
        for loop_index in poly.loop_indices:
            uv_layer.data[loop_index].uv = lookup[mesh.loops[loop_index].vertex_index]
    mesh.materials.append(material)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    return mesh


def new_object(name, mesh, collection, matrix=None):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if matrix is not None:
        obj.matrix_world = matrix
    return obj


def add_bevel(obj, width, segments=2, angle=30.0, harden=True):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = R(angle)
    mod.use_clamp_overlap = True
    mod.harden_normals = harden
    return mod


def add_weighted_normal(obj):
    mod = obj.modifiers.new("Weighted Normal", "WEIGHTED_NORMAL")
    mod.mode = "FACE_AREA"
    mod.weight = 50
    mod.keep_sharp = True
    return mod


def cylinder_profile(radius, depth):
    half = depth * 0.5
    return [(0.0, -half), (radius, -half), (radius, half), (0.0, half)]


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "Afterglow"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_SETUP = new_collection("DeskLampSetup", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)

IMG_ORM = load_image("brushed_metal_orm.png")
IMG_NORMAL = load_image("brushed_metal_normal.png")

# ----------------------------------------------------------------------------- materials
MAT_METAL = brushed_metal_material("Brushed_Gunmetal")
MAT_MATTE, MAT_MATTE_BSDF = principled_material(
    "Graphite_Matte", (0.013, 0.013, 0.015, 1.0), 0.62, specular=0.35
)
MAT_REFLECTOR, MAT_REFLECTOR_BSDF = emissive_material(
    "Reflector_SatinBrass",
    srgb(208, 164, 98),
    0.38,
    (1.0, 0.48, 0.18, 1.0),
    0.0,
    metallic=0.65,
)
add_brushed_normal(MAT_REFLECTOR, MAT_REFLECTOR_BSDF, strength=0.45)
MAT_BULB, MAT_BULB_BSDF = emissive_material(
    "Bulb_Emissive",
    srgb(255, 226, 184),
    0.25,
    (1.0, 0.52, 0.20, 1.0),
    70.0,
)
# Web-only overrides read by export_glb.py: three.js has no GI, so the
# reflector gets a little emission to read as lit by the bulb.
MAT_BULB["web_emission_color"] = [1.0, 0.68, 0.36]
MAT_BULB["web_emission_strength"] = 6.5
MAT_REFLECTOR["web_emission_color"] = [1.0, 0.50, 0.20]
MAT_REFLECTOR["web_emission_strength"] = 0.70

MAT_BACKDROP, _ = principled_material("Studio_DuskSlate", srgb(108, 118, 133), 0.86, specular=0.28)

# ----------------------------------------------------------------------------- base
def add_base_part(name, radius, z0, z1, bevel_width, bevel_segments, material, segments=96,
                  uv_offset=(0.0, 0.0)):
    depth = z1 - z0
    profile = cylinder_profile(radius, depth)
    mesh = lathe_mesh(name, profile, segments, [material], uv_offset=uv_offset)
    obj = new_object(name, mesh, C_SETUP)
    obj.location = (0.0, 0.0, (z0 + z1) * 0.5)
    add_bevel(obj, bevel_width, bevel_segments)
    add_weighted_normal(obj)
    return obj


add_base_part("Base_Foot", FOOT_RADIUS, FOOT_Z0, FOOT_Z1, 0.0012, 2, MAT_MATTE, uv_offset=(0.11, 0.37))
add_base_part("Base_Main", BASE_RADIUS, BASE_Z0, BASE_Z1, 0.0042, 4, MAT_METAL, uv_offset=(0.03, 0.12))
add_base_part("Base_Deck", DECK_RADIUS, DECK_Z0, DECK_Z1, 0.0022, 3, MAT_METAL, uv_offset=(0.41, 0.58))
add_base_part("Base_Collar", COLLAR_RADIUS, COLLAR_Z0, COLLAR_Z1, 0.0026, 3, MAT_METAL, segments=64, uv_offset=(0.27, 0.83))


# ----------------------------------------------------------------------------- stems
def add_stem(name, start, direction, length, uv_offset):
    center = start + direction * (length * 0.5)
    tilt = math.atan2(direction.x, direction.z)
    mesh = lathe_mesh(name, cylinder_profile(STEM_RADIUS, length), 48, [MAT_METAL], uv_offset=uv_offset)
    obj = new_object(name, mesh, C_SETUP, Matrix.Translation(local_point(*center)) @ local_rotation(tilt_y=tilt))
    add_bevel(obj, 0.0014, 2)
    add_weighted_normal(obj)
    return obj


add_stem(
    "Stem_Lower",
    STEM_ROOT - LOWER_DIR * 0.018,
    LOWER_DIR,
    LOWER_LENGTH + 0.018,
    (0.07, 0.21),
)
add_stem(
    "Stem_Upper",
    HINGE,
    UPPER_DIR,
    UPPER_LENGTH,
    (0.52, 0.64),
)

# ----------------------------------------------------------------------------- hinge
hinge_axis_rotation = local_rotation(tilt_x=math.pi / 2.0)  # local Z -> local -Y

barrel = new_object(
    "Hinge_Barrel",
    lathe_mesh("Hinge_Barrel", cylinder_profile(HINGE_RADIUS, HINGE_DEPTH), 64, [MAT_METAL], uv_offset=(0.18, 0.44)),
    C_SETUP,
    Matrix.Translation(local_point(*HINGE)) @ hinge_axis_rotation,
)
add_bevel(barrel, 0.0026, 3)
add_weighted_normal(barrel)

seam = new_object(
    "Hinge_Seam",
    torus_mesh("Hinge_Seam", HINGE_RADIUS + 0.0002, 0.00075, 96, 10, MAT_MATTE),
    C_SETUP,
    Matrix.Translation(local_point(*HINGE)) @ hinge_axis_rotation,
)

for suffix, sign in (("Front", -1.0), ("Back", 1.0)):
    pin_mesh = lathe_mesh(
        f"Hinge_Pin_{suffix}", cylinder_profile(PIN_RADIUS, PIN_DEPTH), 48, [MAT_METAL], uv_offset=(0.6 + 0.1 * sign, 0.31)
    )
    pin = new_object(
        f"Hinge_Pin_{suffix}",
        pin_mesh,
        C_SETUP,
        Matrix.Translation(local_point(HINGE.x, HINGE.y + sign * PIN_OFFSET, HINGE.z)) @ hinge_axis_rotation,
    )
    add_bevel(pin, 0.0009, 2)
    add_weighted_normal(pin)

# ----------------------------------------------------------------------------- shade
shade_axis_rotation = local_rotation(tilt_y=SHADE_TILT_Y)  # local -Z -> SHADE_AXIS

shade_profile = [
    (SHADE_RIM_RADIUS, -SHADE_HEIGHT),
    (SHADE_TOP_RADIUS, 0.0),
    (0.0, 0.0),
]
shade = new_object(
    "Shade_Cone",
    lathe_mesh("Shade_Cone", shade_profile, 128, [MAT_METAL, MAT_REFLECTOR], uv_offset=(0.33, 0.05)),
    C_SETUP,
    Matrix.Translation(local_point(*SHADE_TOP)) @ shade_axis_rotation,
)
solidify = shade.modifiers.new("Solidify", "SOLIDIFY")
solidify.thickness = SHADE_WALL
solidify.offset = -1.0  # grow inward, keeping the outer cone at nominal size
solidify.use_even_offset = True
solidify.use_rim = True
solidify.use_rim_only = False
solidify.material_offset = 1  # inner shell gets the warm reflector
solidify.material_offset_rim = 0  # beveled lip stays brushed metal
add_bevel(shade, 0.0008, 2)
add_weighted_normal(shade)

neck_center = SHADE_TOP + SHADE_AXIS * NECK_OFFSET
neck = new_object(
    "Shade_Neck",
    lathe_mesh("Shade_Neck", cylinder_profile(NECK_RADIUS, NECK_DEPTH), 64, [MAT_METAL], uv_offset=(0.71, 0.27)),
    C_SETUP,
    Matrix.Translation(local_point(*neck_center)) @ shade_axis_rotation,
)
add_bevel(neck, 0.0024, 3)
add_weighted_normal(neck)

# ----------------------------------------------------------------------------- bulb + socket
socket_center = SHADE_TOP + SHADE_AXIS * SOCKET_CENTER
socket = new_object(
    "Bulb_Socket",
    lathe_mesh("Bulb_Socket", cylinder_profile(SOCKET_RADIUS, SOCKET_DEPTH), 48, [MAT_MATTE], uv_offset=(0.2, 0.5)),
    C_SETUP,
    Matrix.Translation(local_point(*socket_center)) @ shade_axis_rotation,
)
add_bevel(socket, 0.0014, 2)
add_weighted_normal(socket)

sphere_rings = 16
bulb_profile = [(0.0, -BULB_RADIUS * BULB_STRETCH)]
for i in range(1, sphere_rings):
    phi = -math.pi / 2.0 + math.pi * i / sphere_rings
    bulb_profile.append(
        (BULB_RADIUS * math.cos(phi), BULB_RADIUS * BULB_STRETCH * math.sin(phi))
    )
bulb_profile.append((0.0, BULB_RADIUS * BULB_STRETCH))
bulb_center = SHADE_TOP + SHADE_AXIS * BULB_DISTANCE
bulb = new_object(
    "Bulb",
    lathe_mesh("Bulb", bulb_profile, 32, [MAT_BULB], uv_offset=(0.0, 0.0)),
    C_SETUP,
    Matrix.Translation(local_point(*bulb_center)) @ shade_axis_rotation,
)
subsurf = bulb.modifiers.new("Subdivision", "SUBSURF")
subsurf.levels = 2
subsurf.render_levels = 2

# ----------------------------------------------------------------------------- studio sweep
# Seamless floor-to-wall cyclorama so the hero camera never sees a horizon.
SWEEP_HALF_WIDTH = 2.6
SWEEP_FRONT_Y = -2.4
SWEEP_FLOOR_Y = 0.52
SWEEP_RADIUS = 0.56
SWEEP_TOP_Z = 2.4


def build_sweep():
    profile = [(SWEEP_FRONT_Y, 0.0), (SWEEP_FLOOR_Y, 0.0)]
    for i in range(1, 19):
        angle = -math.pi / 2.0 + (math.pi / 2.0) * i / 18.0
        profile.append(
            (
                SWEEP_FLOOR_Y + SWEEP_RADIUS * math.cos(angle),
                SWEEP_RADIUS + SWEEP_RADIUS * math.sin(angle),
            )
        )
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


new_object("Studio_Sweep", build_sweep(), C_STUDIO)

# ----------------------------------------------------------------------------- world
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.055, 0.075, 0.115, 1.0)
bg.inputs[1].default_value = 0.18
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
    (-0.62, -1.10, 0.98),
    (0.10, -0.10, 0.22),
    0.78,
    17.0,
    color=(1.0, 0.94, 0.86),
    size_y=0.58,
)
add_area(
    "Light_Fill_Cool",
    (1.32, -0.62, 0.40),
    (0.13, -0.13, 0.24),
    0.90,
    5.0,
    color=(0.80, 0.89, 1.0),
)
add_area(
    "Light_Rim_Strip",
    (0.20, 0.70, 0.88),
    (0.10, -0.08, 0.32),
    0.16,
    22.0,
    color=(0.85, 0.92, 1.0),
    size_y=0.56,
)
add_area(
    "Light_Top_Kicker",
    (0.08, -0.22, 1.30),
    (0.10, -0.08, 0.26),
    0.60,
    5.0,
    color=(0.98, 0.97, 0.95),
)
add_area(
    "Light_Backdrop_Wash",
    (0.55, 0.05, 0.95),
    (0.15, 1.08, 0.50),
    1.10,
    8.0,
    color=(0.72, 0.82, 1.0),
)
# Studio spill that reinforces the warm pool under the shade's beam in the
# Cycles render; the web export carries no lights, so nothing ships with it.
spill_data = bpy.data.lights.new("Light_Warm_Spill", "SPOT")
spill_data.energy = 30.0
spill_data.color = (1.0, 0.45, 0.18)
spill_data.spot_size = R(72.0)
spill_data.spot_blend = 0.95
spill_data.shadow_soft_size = 0.10
spill = bpy.data.objects.new("Light_Warm_Spill", spill_data)
C_STUDIO.objects.link(spill)
spill.location = local_point(0.36, 0.0, 0.33)
_spill_dir = Vector(local_point(0.70, -0.01, 0.0)) - spill.location
spill.rotation_euler = _spill_dir.to_track_quat("-Z", "Y").to_euler()
spill.visible_camera = False
for ob in C_STUDIO.objects:
    if ob.type == "LIGHT":
        ob.visible_camera = False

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


# Hero: low three-quarter editorial shot: lamp on the left, warm pool on the right.
add_camera(
    "Cam_Hero",
    local_point(1.10, -1.42, 0.91),
    local_point(0.235, 0.0, 0.155),
    49.0,
    (1600, 1000),
    exposure=0.0,
)
# Profile: orthographic side elevation that documents the stem bends and 35 degree shade pitch.
add_camera(
    "Cam_Profile",
    local_point(0.105, -2.25, 0.42),
    local_point(0.105, 0.0, 0.245),
    70.0,
    (1600, 1000),
    ortho_scale=0.67,
    exposure=0.0,
)
# Detail: close-up of the hinge joint and upper stem with the glowing shade behind.
add_camera(
    "Cam_Detail",
    local_point(0.62, -0.52, 0.40),
    local_point(0.075, 0.0, 0.315),
    80.0,
    (1600, 1000),
    exposure=0.0,
)
# Glow: low close-up looking into the shade at the emissive bulb.
add_camera(
    "Cam_Glow",
    local_point(0.82, -0.18, 0.30),
    local_point(0.165, 0.0, 0.445),
    78.0,
    (1200, 1200),
    exposure=-1.5,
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
scene.cycles.glossy_bounces = 6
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
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- report + save
bpy.context.view_layer.update()
print("LAMP GEOMETRY")
print("  hinge centre (local):", [round(v, 4) for v in HINGE])
print("  stem top (local):", [round(v, 4) for v in STEM_TOP])
print("  shade apex (local):", [round(v, 4) for v in SHADE_TOP])
print("  bulb centre (local):", [round(v, 4) for v in bulb_center])
print("  shade half angle (deg):", round(SHADE_HALF_ANGLE_DEG, 2), "slant (m):", round(SHADE_SLANT, 4))
print("  hinge height share of stem rise:", round(HINGE.z / STEM_TOP.z, 3))
print("DeskLampSetup objects:")
for obj in C_SETUP.objects:
    mods = [(m.name, m.type) for m in obj.modifiers]
    print("  ", obj.name, len(obj.data.polygons), "faces", mods)

blend_path = os.path.join(ROOT, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)
print("BUILD DONE")
