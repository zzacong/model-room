"""Build the Crimson Gambit chess pawn studio scene in Blender.

Run:  Blender --background --factory-startup --python scripts/build_pawn.py

Everything is modelled in metres at real scale. Geometry lives in the
`PawnSetup` collection (exported to the web); the seamless studio sweep,
three-point lighting rig and cameras live in `Studio` and are never exported.
The board keeps its procedural marble-checker shader in scene.blend; the web
export swaps in textures baked from that same node tree by bake_board.py.
"""
import math
import os

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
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
# 4 x 4 tournament-style board with 70 mm squares; pawn is 14.75 cm tall on a
# 60 mm flared foot. Real-world scale, oversized display proportions.
SQUARE = 0.070
BOARD_SQUARES = 4
BOARD_SIZE = SQUARE * BOARD_SQUARES  # 0.28 m
BOARD_THICKNESS = 0.018
BOARD_BEVEL = 0.0022
BOARD_BEVEL_SEGMENTS = 4

# Pawn sits on the inner-front-left square, centre (-0.5, -0.5) squares.
PAWN_SQUARE = (-1.5 * SQUARE, -0.5 * SQUARE)
PAWN_SEGMENTS = 96
PAWN_TOP_Z = 0.1475

# ----------------------------------------------------------------------------- helpers
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b, a=1.0):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), a)


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def link_object(name, mesh, coll):
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return obj


# ----------------------------------------------------------------------------- geometry
def bezier(p0, p1, p2, p3, steps):
    pts = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        z = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, z))
    return pts


def build_pawn_profile():
    """Closed (r, z) lathe profile from the underside centre to the crown.

    Hand-tuned cubic Beziers give the classic Staunton silhouette: rounded
    foot, concave flare into a swelled tapered body, a turned bead collar and
    a near-spherical head. Neighbouring controls share tangents where the eye
    would catch a kink.
    """
    p = [(0.0, 0.0), (0.0245, 0.0)]  # flat underside
    # Rounded outer foot edge up to the widest point of the base.
    p += bezier((0.0245, 0.0), (0.0278, 0.0), (0.0300, 0.0018), (0.0300, 0.0050), 10)
    # Base shoulder rolling inward.
    p += bezier((0.0300, 0.0050), (0.0300, 0.0084), (0.0284, 0.0100), (0.0262, 0.0112), 10)
    # Concave flare sweeping up into the stem.
    p += bezier((0.0262, 0.0112), (0.0228, 0.0134), (0.0178, 0.0190), (0.0160, 0.0300), 14)
    # Lower swell of the tapered body.
    p += bezier((0.0160, 0.0300), (0.0154, 0.0380), (0.0162, 0.0435), (0.0169, 0.0505), 8)
    # Convex body tapering toward the upper waist.
    p += bezier((0.0169, 0.0505), (0.0178, 0.0585), (0.0156, 0.0690), (0.0142, 0.0780), 10)
    # Shallow waist before the collar.
    p += bezier((0.0142, 0.0780), (0.0134, 0.0830), (0.0126, 0.0875), (0.0124, 0.0920), 8)
    # Turned collar: undercut, bead, and rounded top rolling into the neck.
    p += bezier((0.0124, 0.0920), (0.0124, 0.0940), (0.0150, 0.0958), (0.0188, 0.0968), 8)
    p += bezier((0.0188, 0.0968), (0.0208, 0.0978), (0.0208, 0.1006), (0.0178, 0.1014), 10)
    p += bezier((0.0178, 0.1014), (0.0158, 0.1019), (0.0128, 0.1023), (0.0116, 0.1036), 8)
    # Neck fillet rising into the head.
    p += bezier((0.0116, 0.1036), (0.0108, 0.1050), (0.0122, 0.1066), (0.01446, 0.10776), 8)

    # Spherical head from 140 degrees up to the crown pole.
    r_head, z_head = 0.0225, 0.1250
    theta0, theta1 = R(140.0), 0.0
    for i in range(1, 41):
        theta = theta0 + (theta1 - theta0) * i / 40.0
        r = r_head * math.sin(theta)
        z = z_head + r_head * math.cos(theta)
        p.append((0.0 if i == 40 else r, z))
    return p


def lathe_mesh(name, profile, segments):
    """Revolve a closed (r, z) profile around Z; r == 0 becomes a pole."""
    verts, rings = [], []
    for r, z in profile:
        if r < 1e-9:
            rings.append(("pole", len(verts)))
            verts.append((0.0, 0.0, z))
            continue
        indices = []
        for k in range(segments):
            angle = 2.0 * math.pi * k / segments
            indices.append(len(verts))
            verts.append((r * math.cos(angle), r * math.sin(angle), z))
        rings.append(("ring", indices))

    faces = []
    for (kind_a, a), (kind_b, b) in zip(rings, rings[1:]):
        if kind_a == "pole" and kind_b == "ring":
            for k in range(segments):
                faces.append((a, b[(k + 1) % segments], b[k]))
        elif kind_a == "ring" and kind_b == "pole":
            for k in range(segments):
                faces.append((a[k], a[(k + 1) % segments], b))
        elif kind_a == "ring" and kind_b == "ring":
            for k in range(segments):
                faces.append((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k]))

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    return mesh


def board_top_uv(co, half=BOARD_SIZE / 2.0):
    return ((co.x + half) / BOARD_SIZE, (co.y + half) / BOARD_SIZE)


def board_mesh(name):
    """Bevelled 4 x 4 board slab with per-face materials and planar top UVs."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    half = BOARD_SIZE / 2.0
    for v in bm.verts:
        v.co.x *= BOARD_SIZE
        v.co.y *= BOARD_SIZE
        v.co.z = (v.co.z + 0.5) * BOARD_THICKNESS
    bmesh.ops.bevel(
        bm,
        geom=list(bm.edges),
        offset=BOARD_BEVEL,
        segments=BOARD_BEVEL_SEGMENTS,
        profile=0.5,
        affect="EDGES",
        clamp_overlap=True,
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        # The flat top is the only marble face; the rounded lip is lacquer.
        f.material_index = 0 if f.normal.z > 0.999 else 1
        for loop in f.loops:
            u, v = board_top_uv(loop.vert.co)
            loop[uv_layer].uv = (min(max(u, 0.0), 1.0), min(max(v, 0.0), 1.0))

    # Keep the flat faces crisp without hard edges: area-weighted normals let
    # the four-segment bevel roll smoothly into the top and sides.
    for e in bm.edges:
        if len(e.link_faces) == 2 and e.calc_face_angle() > R(50.0):
            e.smooth = False

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


# ----------------------------------------------------------------------------- shader helpers
def new_material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for node in list(nt.nodes):
        if node.type not in {"BSDF_PRINCIPLED", "OUTPUT_MATERIAL"}:
            nt.nodes.remove(node)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    return mat, nt, bsdf, out


def add_ramp(nt, fac_socket, stops, label, location):
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.label = label
    ramp.location = location
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = stops[0]
    els[1].position, els[1].color = stops[1]
    for pos, color in stops[2:]:
        el = els.new(pos)
        el.color = color
    nt.links.new(fac_socket, ramp.inputs["Fac"])
    return ramp


def marble_layer(
    nt,
    uv,
    *,
    name,
    scale,
    aspect,
    rotation,
    warp_scale,
    warp_detail,
    warp_turbulence,
    warp_amount,
    wave_scale,
    wave_distortion,
    wave_detail,
    phase,
    color_stops,
    rough_stops,
    origin,
    wave_profile="TRI",
):
    """One stone: UV -> rotated/scaled coords -> noise-warped wave bands.

    The wave band field is bent by 2-D noise before it reaches the wave
    texture, then two ramps turn its phase into mineral veins (colour) and a
    matching roughness profile. Returns (color_socket, roughness_socket).
    """
    nx, ny = origin
    map_node = nt.nodes.new("ShaderNodeMapping")
    map_node.label = f"{name} coords"
    map_node.location = (nx, ny)
    map_node.inputs["Rotation"].default_value = (0.0, 0.0, rotation)
    map_node.inputs["Scale"].default_value = (scale, scale * aspect, 1.0)
    nt.links.new(uv, map_node.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.label = f"{name} flow noise"
    noise.location = (nx + 190, ny - 150)
    noise.noise_dimensions = "2D"
    noise.inputs["Scale"].default_value = warp_scale
    noise.inputs["Detail"].default_value = warp_detail
    noise.inputs["Roughness"].default_value = 0.58
    noise.inputs["Distortion"].default_value = warp_turbulence
    nt.links.new(map_node.outputs["Vector"], noise.inputs["Vector"])

    centre = nt.nodes.new("ShaderNodeVectorMath")
    centre.operation = "SUBTRACT"
    centre.label = "Centre noise"
    centre.location = (nx + 400, ny - 150)
    centre.inputs[1].default_value = (0.5, 0.5, 0.5)
    nt.links.new(noise.outputs["Color"], centre.inputs[0])

    amount = nt.nodes.new("ShaderNodeVectorMath")
    amount.operation = "SCALE"
    amount.label = "Warp amount"
    amount.location = (nx + 560, ny - 150)
    amount.inputs["Scale"].default_value = warp_amount
    nt.links.new(centre.outputs["Vector"], amount.inputs[0])

    warped = nt.nodes.new("ShaderNodeVectorMath")
    warped.operation = "ADD"
    warped.label = "Warped coords"
    warped.location = (nx + 720, ny)
    nt.links.new(map_node.outputs["Vector"], warped.inputs[0])
    nt.links.new(amount.outputs["Vector"], warped.inputs[1])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.label = f"{name} veins"
    wave.location = (nx + 900, ny)
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.wave_profile = wave_profile
    wave.inputs["Scale"].default_value = wave_scale
    wave.inputs["Distortion"].default_value = wave_distortion
    wave.inputs["Detail"].default_value = wave_detail
    wave.inputs["Detail Scale"].default_value = 0.85
    wave.inputs["Detail Roughness"].default_value = 0.55
    wave.inputs["Phase Offset"].default_value = phase
    nt.links.new(warped.outputs["Vector"], wave.inputs["Vector"])

    color = add_ramp(nt, wave.outputs["Fac"], color_stops, f"{name} colour", (nx + 1120, ny + 130))
    rough = add_ramp(nt, wave.outputs["Fac"], rough_stops, f"{name} roughness", (nx + 1120, ny - 190))
    return color.outputs["Color"], rough.outputs["Color"]


def glossy_red_material():
    mat, nt, bsdf, _ = new_material("Pawn_LacquerRed")
    bsdf.location = (0, 0)
    bsdf.inputs["Base Color"].default_value = srgb(166, 10, 26)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.17
    bsdf.inputs["IOR"].default_value = 1.5
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    bsdf.inputs["Coat Weight"].default_value = 1.0
    bsdf.inputs["Coat Roughness"].default_value = 0.025
    bsdf.inputs["Coat IOR"].default_value = 1.5
    mat.diffuse_color = srgb(166, 10, 26)
    return mat


def marble_checker_material():
    """Black-and-white marble checker built entirely from shader nodes."""
    mat, nt, bsdf, _ = new_material("Board_MarbleChecker")
    bsdf.location = (260, 40)

    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    texcoord.label = "Board UV"
    texcoord.location = (-1960, 180)
    uv = texcoord.outputs["UV"]

    # 4 x 4 checker mask: parity of the integer cell of UV * 4.
    cells = nt.nodes.new("ShaderNodeVectorMath")
    cells.operation = "MULTIPLY"
    cells.label = "4 x 4 cells"
    cells.location = (-1740, 440)
    cells.inputs[1].default_value = (float(BOARD_SQUARES), float(BOARD_SQUARES), 0.0)
    nt.links.new(uv, cells.inputs[0])

    floor = nt.nodes.new("ShaderNodeVectorMath")
    floor.operation = "FLOOR"
    floor.label = "Cell index"
    floor.location = (-1550, 440)
    nt.links.new(cells.outputs["Vector"], floor.inputs[0])

    split = nt.nodes.new("ShaderNodeSeparateXYZ")
    split.location = (-1360, 440)
    nt.links.new(floor.outputs["Vector"], split.inputs["Vector"])

    cell_sum = nt.nodes.new("ShaderNodeMath")
    cell_sum.operation = "ADD"
    cell_sum.location = (-1180, 500)
    nt.links.new(split.outputs["X"], cell_sum.inputs[0])
    nt.links.new(split.outputs["Y"], cell_sum.inputs[1])

    parity = nt.nodes.new("ShaderNodeMath")
    parity.operation = "FLOORED_MODULO"
    parity.label = "Checker parity"
    parity.location = (-1010, 500)
    parity.inputs[1].default_value = 2.0
    nt.links.new(cell_sum.outputs["Value"], parity.inputs[0])

    # Calacatta-style white marble: warm ivory with soft grey-taupe veins.
    white_color, white_rough = marble_layer(
        nt,
        uv,
        name="White Calacatta",
        scale=1.35,
        aspect=1.0,
        rotation=R(-24.0),
        warp_scale=1.25,
        warp_detail=7.0,
        warp_turbulence=0.45,
        warp_amount=0.58,
        wave_scale=0.92,
        wave_distortion=2.1,
        wave_detail=2.5,
        phase=0.35,
        color_stops=[
            (0.00, srgb(112, 103, 92)),
            (0.022, srgb(156, 147, 134)),
            (0.065, srgb(212, 205, 194)),
            (0.16, srgb(236, 231, 222)),
            (0.55, srgb(243, 239, 232)),
            (1.00, srgb(232, 225, 215)),
        ],
        rough_stops=[
            (0.00, (0.33, 0.33, 0.33, 1.0)),
            (0.04, (0.25, 0.25, 0.25, 1.0)),
            (0.18, (0.155, 0.155, 0.155, 1.0)),
            (1.00, (0.125, 0.125, 0.125, 1.0)),
        ],
        origin=(-1360, 150),
    )

    # Nero Marquina-style black marble: inky charcoal with sharp pale veins.
    black_color, black_rough = marble_layer(
        nt,
        uv,
        name="Black Marquina",
        scale=1.25,
        aspect=1.0,
        rotation=R(62.0),
        warp_scale=1.45,
        warp_detail=8.0,
        warp_turbulence=0.5,
        warp_amount=0.46,
        wave_scale=1.12,
        wave_distortion=2.3,
        wave_detail=3.0,
        phase=0.62,
        color_stops=[
            (0.00, srgb(222, 218, 209)),
            (0.016, srgb(172, 170, 166)),
            (0.048, srgb(78, 80, 86)),
            (0.105, srgb(28, 29, 34)),
            (0.22, srgb(15, 16, 20)),
            (0.80, srgb(11, 12, 16)),
            (1.00, srgb(22, 23, 29)),
        ],
        rough_stops=[
            (0.00, (0.31, 0.31, 0.31, 1.0)),
            (0.045, (0.22, 0.22, 0.22, 1.0)),
            (0.17, (0.115, 0.115, 0.115, 1.0)),
            (1.00, (0.095, 0.095, 0.095, 1.0)),
        ],
        origin=(-1360, -560),
    )

    mix_color = nt.nodes.new("ShaderNodeMix")
    mix_color.data_type = "RGBA"
    mix_color.blend_type = "MIX"
    mix_color.label = "Checker: white / black marble"
    mix_color.location = (-120, 260)
    nt.links.new(parity.outputs["Value"], mix_color.inputs[0])
    nt.links.new(white_color, mix_color.inputs[6])
    nt.links.new(black_color, mix_color.inputs[7])
    nt.links.new(mix_color.outputs[2], bsdf.inputs["Base Color"])

    mix_rough = nt.nodes.new("ShaderNodeMix")
    mix_rough.data_type = "FLOAT"
    mix_rough.label = "Marble roughness"
    mix_rough.location = (-120, -40)
    nt.links.new(parity.outputs["Value"], mix_rough.inputs[0])
    nt.links.new(white_rough, mix_rough.inputs[2])
    nt.links.new(black_rough, mix_rough.inputs[3])
    nt.links.new(mix_rough.outputs[0], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.52
    bsdf.inputs["Coat Weight"].default_value = 0.28
    bsdf.inputs["Coat Roughness"].default_value = 0.04
    mat.diffuse_color = srgb(40, 40, 44)
    return mat


def lacquer_edge_material():
    mat, nt, bsdf, _ = new_material("Board_Edge_Ebony")
    bsdf.inputs["Base Color"].default_value = srgb(36, 30, 30)
    bsdf.inputs["Roughness"].default_value = 0.26
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Coat Weight"].default_value = 0.45
    bsdf.inputs["Coat Roughness"].default_value = 0.12
    mat.diffuse_color = srgb(36, 30, 30)
    return mat


def studio_sweep_material():
    mat, nt, bsdf, _ = new_material("Studio_SlateSweep")
    bsdf.inputs["Base Color"].default_value = srgb(82, 86, 95)
    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Specular IOR Level"].default_value = 0.32
    mat.diffuse_color = srgb(82, 86, 95)
    return mat


# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "CrimsonGambit"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

C_SETUP = new_collection("PawnSetup", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)

# ----------------------------------------------------------------------------- materials
MAT_PAWN = glossy_red_material()
MAT_BOARD = marble_checker_material()
MAT_EDGE = lacquer_edge_material()
MAT_SWEEP = studio_sweep_material()

# ----------------------------------------------------------------------------- PawnSetup
pawn_mesh = lathe_mesh("Pawn", build_pawn_profile(), PAWN_SEGMENTS)
pawn_mesh.materials.append(MAT_PAWN)
pawn = link_object("Pawn", pawn_mesh, C_SETUP)
pawn.location = (PAWN_SQUARE[0], PAWN_SQUARE[1], BOARD_THICKNESS)

board_data = board_mesh("Board")
board_data.materials.append(MAT_BOARD)
board_data.materials.append(MAT_EDGE)
board = link_object("Board", board_data, C_SETUP)
board.location = (0.0, 0.0, 0.0)
weighted = board.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
weighted.weight = 60
weighted.keep_sharp = True

# ----------------------------------------------------------------------------- studio sweep
def build_sweep_mesh(name, width, y_floor_end, bend_radius, wall_height):
    """Seamless cyclorama: flat floor, quarter-circle cove, vertical wall."""
    profile = [(-3.0, 0.0)]
    steps = 20
    for i in range(1, steps + 1):
        t = (math.pi / 2.0) * i / steps
        y = y_floor_end + bend_radius * math.sin(t)
        z = bend_radius * (1.0 - math.cos(t))
        profile.append((y, z))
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
    mesh.update()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    return mesh


sweep_mesh = build_sweep_mesh("Studio_Sweep", 5.0, 0.62, 0.50, 2.8)
sweep_mesh.materials.append(MAT_SWEEP)
link_object("Studio_Sweep", sweep_mesh, C_STUDIO)

# ----------------------------------------------------------------------------- world
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.30, 0.34, 0.42, 1.0)
bg.inputs[1].default_value = 0.18
scene.world = world


# ----------------------------------------------------------------------------- lights
def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None, shape=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = shape or ("RECTANGLE" if size_y is not None else "SQUARE")
    data.size = size
    if data.shape in {"RECTANGLE", "ELLIPSE"} and size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


# Three-point studio rig: warm key softbox camera-left, cool low fill
# camera-right, and a narrow back-right rim strip for a crisp lacquer edge.
add_area(
    "Light_Key_Softbox",
    (-0.56, -0.62, 0.62),
    (-0.03, -0.03, 0.075),
    0.44,
    17.0,
    color=(1.0, 0.945, 0.875),
    size_y=0.32,
)
add_area(
    "Light_Fill_Cool",
    (0.66, -0.38, 0.32),
    (0.0, 0.0, 0.065),
    0.55,
    5.0,
    color=(0.80, 0.89, 1.0),
)
add_area(
    "Light_Rim_Strip",
    (0.24, 0.58, 0.50),
    (-0.015, -0.02, 0.112),
    0.12,
    20.0,
    color=(1.0, 0.95, 0.88),
    size_y=0.42,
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


def frame_point_at(cam, point, target_x, target_y):
    """Use lens shift so `point` lands at normalised screen (x, y from bottom)."""
    for node in (cam,):
        node.data.shift_x = 0.0
        node.data.shift_y = 0.0
    bpy.context.view_layer.update()
    p0 = world_to_camera_view(scene, cam, Vector(point))
    cam.data.shift_x = 0.05
    bpy.context.view_layer.update()
    px = world_to_camera_view(scene, cam, Vector(point))
    cam.data.shift_x = 0.0
    cam.data.shift_y = 0.05
    bpy.context.view_layer.update()
    py = world_to_camera_view(scene, cam, Vector(point))
    j11 = (px.x - p0.x) / 0.05
    j21 = (px.y - p0.y) / 0.05
    j12 = (py.x - p0.x) / 0.05
    j22 = (py.y - p0.y) / 0.05
    det = j11 * j22 - j12 * j21
    dx = target_x - p0.x
    dy = target_y - p0.y
    cam.data.shift_x = (dx * j22 - j12 * dy) / det
    cam.data.shift_y = (j11 * dy - j21 * dx) / det
    bpy.context.view_layer.update()
    return world_to_camera_view(scene, cam, Vector(point))


HERO_AZIMUTH = R(26.0)
HERO_ELEVATION = R(11.5)
HERO_DISTANCE = 1.30
HERO_ANCHOR = Vector((0.0, 0.0, 0.088))
HERO_LENS = 93.5

hero_pos = HERO_ANCHOR + Vector((
    HERO_DISTANCE * math.cos(HERO_ELEVATION) * math.sin(HERO_AZIMUTH),
    -HERO_DISTANCE * math.cos(HERO_ELEVATION) * math.cos(HERO_AZIMUTH),
    HERO_DISTANCE * math.sin(HERO_ELEVATION),
))
cam_hero = add_camera("Cam_Hero", hero_pos, HERO_ANCHOR, HERO_LENS, (1600, 1000), exposure=0.0)
scene.camera = cam_hero
# world_to_camera_view resolves lens shift against the scene's current aspect.
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000

# Rule of thirds: the pawn's axis rides the left vertical third and its crown
# touches the upper horizontal third, leaving the open board to the right.
THIRDS_X = 1.0 / 3.0
THIRDS_Y_FROM_TOP = 0.33
CROWN_X = THIRDS_X + 0.002  # crown sits a hair right so the whole axis averages the third
crown = Vector((PAWN_SQUARE[0], PAWN_SQUARE[1], BOARD_THICKNESS + PAWN_TOP_Z))
proj_crown = frame_point_at(cam_hero, crown, CROWN_X, 1.0 - THIRDS_Y_FROM_TOP)

# Profile: orthographic front elevation documenting the lathe silhouette.
cam_profile = add_camera(
    "Cam_Profile",
    (PAWN_SQUARE[0], -1.50, 0.088),
    (PAWN_SQUARE[0], 0.0, 0.088),
    70.0,
    (1200, 1200),
    ortho_scale=0.26,
)
# Top: orthographic plan of the 4 x 4 marble board and pawn placement.
cam_top = add_camera(
    "Cam_Top",
    (0.0, 0.0, 1.20),
    (0.0, 0.0, 0.0),
    50.0,
    (1200, 1200),
    ortho_scale=0.375,
    euler=(0.0, 0.0, 0.0),
)
# Detail: close portrait of the turned collar and glossy head.
DETAIL_AZ = R(33.0)
DETAIL_EL = R(11.5)
detail_target = Vector((PAWN_SQUARE[0], PAWN_SQUARE[1], BOARD_THICKNESS + 0.121))
detail_pos = detail_target + Vector((
    0.41 * math.cos(DETAIL_EL) * math.sin(DETAIL_AZ),
    -0.41 * math.cos(DETAIL_EL) * math.cos(DETAIL_AZ),
    0.41 * math.sin(DETAIL_EL),
))
cam_detail = add_camera(
    "Cam_Detail",
    detail_pos,
    detail_target,
    85.0,
    (1600, 1000),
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
print("PAWN PROFILE POINTS", len(build_pawn_profile()))
print("PawnSetup objects:", [(o.name, o.type, len(o.data.polygons)) for o in C_SETUP.objects])
print("HERO CAMERA", [round(v, 4) for v in cam_hero.location], "shift",
      round(cam_hero.data.shift_x, 4), round(cam_hero.data.shift_y, 4))
print("CROWN PROJECTION", [round(v, 4) for v in proj_crown])
for label, pt in [
    ("pawn_base", (PAWN_SQUARE[0], PAWN_SQUARE[1], BOARD_THICKNESS)),
    ("crown", tuple(crown)),
    ("board_front_left", (-BOARD_SIZE / 2, -BOARD_SIZE / 2, BOARD_THICKNESS)),
    ("board_front_right", (BOARD_SIZE / 2, -BOARD_SIZE / 2, BOARD_THICKNESS)),
    ("board_back_left", (-BOARD_SIZE / 2, BOARD_SIZE / 2, BOARD_THICKNESS)),
    ("board_back_right", (BOARD_SIZE / 2, BOARD_SIZE / 2, BOARD_THICKNESS)),
]:
    p = world_to_camera_view(scene, cam_hero, Vector(pt))
    print(f"  PROJ {label:18s} x={p.x:.3f} y_from_bottom={p.y:.3f} y_from_top={1.0 - p.y:.3f}")

blend_path = os.path.join(ROOT, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved", blend_path)
print("BUILD DONE")
