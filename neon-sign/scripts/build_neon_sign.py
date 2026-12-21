"""Procedural builder for the OPEN neon-sign scene.

Run:  Blender -b --factory-startup --python scripts/build_neon_sign.py

Builds, from code:
  * a 2.40 x 1.50 x 0.12 m dark brick wall slab (procedural Cycles shader),
  * "OPEN" set in a cursive script font, converted to a curve, given a round
    bevel profile so every contour becomes a glass tube, and placed 40 mm off
    the wall with a strong pink emission shader,
  * black tube clamps ("brackets") at regular arc-length intervals along the
    tube, each with a stem and wall plate,
  * electrode boots, a thin HV cable, cable clips, and a wall-mounted power
    box with a brushed label, green pilot LED, vents and cable glands,
  * studio lights, four named cameras and a Bloom compositor graph.

Saves scene.blend next to the project root.  Nothing is exported here.
"""
import math
import os
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLEND_PATH = os.path.join(ROOT, "scene.blend")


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

# ------------------------------------------------------------------ dimensions (metres)
WALL_W, WALL_H, WALL_T = 2.40, 1.50, 0.12
SIGN_TEXT = "OPEN"
SIGN_WIDTH = 1.52
SIGN_CX, SIGN_CZ = -0.05, 0.135
TUBE_RADIUS = 0.012
TUBE_Y = -0.040
BEVEL_RESOLUTION = 4          # 4 -> 20-sided round profile
CURVE_RESOLUTION = 10
BRACKET_SPACING = 0.27

BOX_X, BOX_Z = 0.86, -0.415
BOX_W, BOX_H, BOX_D = 0.24, 0.33, 0.075
BOX_TOP = BOX_Z + BOX_H / 2
BOX_BOTTOM = BOX_Z - BOX_H / 2

FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/SignPainter.ttc",
    "/System/Library/Fonts/Supplemental/Brush Script.ttf",
    "/System/Library/Fonts/Supplemental/SnellRoundhand.ttc",
    "/System/Library/Fonts/Supplemental/Apple Chancery.ttf",
)

PINK_EMISSION = (1.0, 0.045, 0.38, 1.0)
PINK_STRENGTH_BLEND = 13.0

random.seed(20261221)
bpy.ops.wm.read_factory_settings(use_empty=True)

scene = bpy.context.scene
scene.name = "NeonSignScene"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0


# ------------------------------------------------------------------ small helpers
def new_collection(name, parent=None):
    coll = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(coll)
    return coll


def align_z(axis):
    axis = Vector(axis).normalized()
    return Vector((0.0, 0.0, 1.0)).rotation_difference(axis).to_matrix().to_4x4()


def bm_box(sx, sy, sz, bevel=0.0, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm, geom=bm.edges[:], offset=bevel, offset_type="OFFSET",
            segments=segments, profile=0.5, affect="EDGES", clamp_overlap=True,
        )
    bm.normal_update()
    return bm


def bm_cylinder(radius, depth, segments=24, radius2=None, bevel=0.0, bevel_segments=2, cap=True):
    bm = bmesh.new()
    r2 = radius if radius2 is None else radius2
    bmesh.ops.create_cone(
        bm, cap_ends=cap, cap_tris=False, segments=segments,
        radius1=radius, radius2=r2, depth=depth,
    )
    if bevel > 0.0:
        half = depth / 2.0
        rim = [
            e for e in bm.edges
            if abs(abs(e.verts[0].co.z) - half) < 1e-6 and abs(abs(e.verts[1].co.z) - half) < 1e-6
        ]
        bmesh.ops.bevel(
            bm, geom=rim, offset=bevel, offset_type="OFFSET",
            segments=bevel_segments, profile=0.5, affect="EDGES", clamp_overlap=True,
        )
    bm.normal_update()
    return bm


class MeshBuilder:
    """Accumulates bmesh primitives in world space into one object."""

    def __init__(self, name, materials):
        self.name = name
        self.materials = materials
        self.verts = []
        self.faces = []
        self.face_mat = []
        self.face_smooth = []

    def add(self, bm, matrix=None, mat=0, smooth=True):
        bm.verts.index_update()
        matrix = matrix if matrix is not None else Matrix.Identity(4)
        base = len(self.verts)
        for v in bm.verts:
            self.verts.append(tuple(matrix @ v.co))
        for f in bm.faces:
            self.faces.append(tuple(base + v.index for v in f.verts))
            self.face_mat.append(mat)
            self.face_smooth.append(smooth)
        bm.free()

    def build(self, collection, sharp_angle=38.0):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.update()
        for material in self.materials:
            mesh.materials.append(material)
        for poly, mat_index, smooth in zip(mesh.polygons, self.face_mat, self.face_smooth):
            poly.material_index = mat_index
            poly.use_smooth = smooth
        if hasattr(mesh, "set_sharp_from_angle"):
            mesh.set_sharp_from_angle(angle=math.radians(sharp_angle))
        obj = bpy.data.objects.new(self.name, mesh)
        collection.objects.link(obj)
        return obj


# ------------------------------------------------------------------ materials
def simple_material(name, base, rough, metallic, emission=None, emission_strength=0.0,
                    coat=0.0, coat_rough=0.05, specular=0.5, ior=1.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*base, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_micro_bump(mat, scale, strength, distance, detail=3.0, roughness=0.6):
    """Fine procedural bump on a Principled material (powder coat / rubber / plastic)."""
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-520, -260)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = roughness
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-240, -260)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def add_brushed_metal(mat, stretch=(26.0, 1.2, 1.2), rough_lo=0.22, rough_hi=0.38):
    """Anisotropic brushed streaks feeding roughness on the label plate."""
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    coord.location = (-900, -200)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-720, -200)
    mapping.inputs["Scale"].default_value = stretch
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-520, -200)
    noise.inputs["Scale"].default_value = 6.0
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.55
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-320, -200)
    ramp.color_ramp.elements[0].position = 0.32
    ramp.color_ramp.elements[0].color = (rough_lo, rough_lo, rough_lo, 1.0)
    ramp.color_ramp.elements[1].position = 0.70
    ramp.color_ramp.elements[1].color = (rough_hi, rough_hi, rough_hi, 1.0)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])


def make_brick_wall_material():
    """Fully procedural dark running-bond brick wall for Cycles."""
    mat = bpy.data.materials.new("Brick_Wall")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.location = (520, 120)
    out = nodes["Material Output"]
    out.location = (840, 120)

    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-1460, 80)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1260, 80)
    comb = nodes.new("ShaderNodeCombineXYZ")
    comb.location = (-1080, 80)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-900, 80)
    # Brick cell: 0.47 m x 0.30 m before Brick Texture splits it into 2 x 4 cells
    # -> 0.235 m long bricks and 0.075 m courses.
    mapping.inputs["Scale"].default_value = (1.0 / 0.47, 1.0 / 0.30, 1.0)

    brick = nodes.new("ShaderNodeTexBrick")
    brick.location = (-660, 180)
    brick.offset = 0.5
    brick.offset_frequency = 2
    brick.squash = 1.0
    brick.squash_frequency = 2
    brick.inputs["Color1"].default_value = (0.070, 0.056, 0.052, 1.0)
    brick.inputs["Color2"].default_value = (0.128, 0.104, 0.094, 1.0)
    brick.inputs["Mortar"].default_value = (0.052, 0.048, 0.046, 1.0)
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.030
    brick.inputs["Mortar Smooth"].default_value = 0.25
    brick.inputs["Bias"].default_value = 0.0
    brick.inputs["Brick Width"].default_value = 0.5
    brick.inputs["Row Height"].default_value = 0.25

    # Large soot / efflorescence mottling.
    grunge = nodes.new("ShaderNodeTexNoise")
    grunge.location = (-900, -220)
    grunge.inputs["Scale"].default_value = 3.2
    grunge.inputs["Detail"].default_value = 8.0
    grunge.inputs["Roughness"].default_value = 0.62
    grunge.inputs["Distortion"].default_value = 0.35
    grunge_ramp = nodes.new("ShaderNodeValToRGB")
    grunge_ramp.location = (-660, -220)
    grunge_ramp.color_ramp.elements[0].position = 0.34
    grunge_ramp.color_ramp.elements[0].color = (0.50, 0.50, 0.50, 1.0)
    grunge_ramp.color_ramp.elements[1].position = 0.72
    grunge_ramp.color_ramp.elements[1].color = (1.22, 1.20, 1.16, 1.0)
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.location = (-340, 140)
    mix.inputs["Fac"].default_value = 1.0

    # Fine speckle.
    fine = nodes.new("ShaderNodeTexNoise")
    fine.location = (-900, -480)
    fine.inputs["Scale"].default_value = 38.0
    fine.inputs["Detail"].default_value = 4.0
    fine.inputs["Roughness"].default_value = 0.7
    fine_ramp = nodes.new("ShaderNodeValToRGB")
    fine_ramp.location = (-660, -480)
    fine_ramp.color_ramp.elements[0].position = 0.30
    fine_ramp.color_ramp.elements[0].color = (0.74, 0.74, 0.74, 1.0)
    fine_ramp.color_ramp.elements[1].position = 0.74
    fine_ramp.color_ramp.elements[1].color = (1.16, 1.16, 1.16, 1.0)
    mix_fine = nodes.new("ShaderNodeMixRGB")
    mix_fine.blend_type = "MULTIPLY"
    mix_fine.location = (-120, 120)
    mix_fine.inputs["Fac"].default_value = 1.0

    # Roughness: bricks ~0.78-0.84, mortar ~0.95.
    rough_map = nodes.new("ShaderNodeMapRange")
    rough_map.location = (40, -160)
    rough_map.inputs["From Min"].default_value = 0.0
    rough_map.inputs["From Max"].default_value = 1.0
    rough_map.inputs["To Min"].default_value = 0.78
    rough_map.inputs["To Max"].default_value = 0.95

    # Bump: chunky recessed mortar joints + pitted brick faces.
    bump_joint = nodes.new("ShaderNodeBump")
    bump_joint.location = (-120, -420)
    bump_joint.invert = True
    bump_joint.inputs["Strength"].default_value = 0.85
    bump_joint.inputs["Distance"].default_value = 0.014
    bump_fine = nodes.new("ShaderNodeBump")
    bump_fine.location = (180, -420)
    bump_fine.inputs["Strength"].default_value = 0.35
    bump_fine.inputs["Distance"].default_value = 0.0035

    links.new(tex.outputs["Object"], sep.inputs["Vector"])
    links.new(sep.outputs["X"], comb.inputs["X"])
    links.new(sep.outputs["Z"], comb.inputs["Y"])
    links.new(comb.outputs["Vector"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
    links.new(tex.outputs["Object"], grunge.inputs["Vector"])
    links.new(tex.outputs["Object"], fine.inputs["Vector"])
    links.new(grunge.outputs["Fac"], grunge_ramp.inputs["Fac"])
    links.new(fine.outputs["Fac"], fine_ramp.inputs["Fac"])
    links.new(brick.outputs["Color"], mix.inputs["Color1"])
    links.new(grunge_ramp.outputs["Color"], mix.inputs["Color2"])
    links.new(mix.outputs["Color"], mix_fine.inputs["Color1"])
    links.new(fine_ramp.outputs["Color"], mix_fine.inputs["Color2"])
    links.new(mix_fine.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(brick.outputs["Fac"], rough_map.inputs["Value"])
    links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])
    links.new(brick.outputs["Fac"], bump_joint.inputs["Height"])
    links.new(bump_joint.outputs["Normal"], bump_fine.inputs["Normal"])
    links.new(fine.outputs["Fac"], bump_fine.inputs["Height"])
    links.new(bump_fine.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.4
    return mat


def make_brick_edge_material():
    """Dark cast-concrete tone for the cut sides of the wall slab."""
    mat = bpy.data.materials.new("Brick_Edge")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.92
    tex = nodes.new("ShaderNodeTexCoord")
    tex.location = (-760, 0)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-560, 0)
    noise.inputs["Scale"].default_value = 22.0
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.65
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-340, 60)
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (0.022, 0.020, 0.019, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.058, 0.050, 0.047, 1.0)
    bump = nodes.new("ShaderNodeBump")
    bump.location = (-120, -220)
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = 0.006
    links.new(tex.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


M = {}
M["neon"] = simple_material(
    "Neon_Pink", (0.96, 0.10, 0.46), 0.16, 0.0,
    emission=PINK_EMISSION[:3], emission_strength=PINK_STRENGTH_BLEND,
    coat=0.6, coat_rough=0.04, specular=0.6, ior=1.46,
)
M["powder"] = simple_material("Metal_BlackPowder", (0.010, 0.010, 0.012), 0.44, 0.60)
add_micro_bump(M["powder"], 420.0, 0.18, 0.0005)
M["steel"] = simple_material("Metal_Steel", (0.42, 0.43, 0.45), 0.30, 1.0)
M["enamel"] = simple_material("Metal_BoxEnamel", (0.040, 0.044, 0.052), 0.34, 0.35, coat=0.18)
add_micro_bump(M["enamel"], 300.0, 0.10, 0.0004)
M["rubber"] = simple_material("Rubber_Cable", (0.010, 0.010, 0.011), 0.62, 0.0)
add_micro_bump(M["rubber"], 240.0, 0.2, 0.0006)
M["boot"] = simple_material("Rubber_Boot", (0.008, 0.008, 0.010), 0.50, 0.0)
add_micro_bump(M["boot"], 240.0, 0.15, 0.0006)
M["gland"] = simple_material("Plastic_Gland", (0.013, 0.013, 0.015), 0.48, 0.0)
M["label"] = simple_material("Metal_Label", (0.60, 0.61, 0.63), 0.30, 1.0)
add_brushed_metal(M["label"])
M["ink"] = simple_material("Label_Ink", (0.006, 0.006, 0.007), 0.55, 0.0)
M["led"] = simple_material("LED_Green", (0.10, 0.90, 0.30), 0.30, 0.0,
                           emission=(0.16, 1.0, 0.32), emission_strength=7.0)
M["wall"] = make_brick_wall_material()
M["edge"] = make_brick_edge_material()

# ------------------------------------------------------------------ collections
sign_coll = new_collection("NeonSign")
grp_tube = new_collection("Sign", sign_coll)
grp_brackets = new_collection("Brackets", sign_coll)
grp_power = new_collection("Power", sign_coll)
grp_wall = new_collection("Wall", sign_coll)
studio_coll = new_collection("Studio")


# ------------------------------------------------------------------ wall slab
def build_wall():
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= WALL_W
        v.co.y = (v.co.y + 0.5) * WALL_T
        v.co.z *= WALL_H
    bm.normal_update()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        front = f.normal.y < -0.5
        f.material_index = 0 if front else 1
        for loop in f.loops:
            co = loop.vert.co
            if front:
                loop[uv_layer].uv = ((co.x + WALL_W / 2) / WALL_W, (co.z + WALL_H / 2) / WALL_H)
            else:
                loop[uv_layer].uv = (0.5 + co.x * 0.25, 0.5 + co.z * 0.25)
    mesh = bpy.data.meshes.new("Wall_Bricks")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(M["wall"])
    mesh.materials.append(M["edge"])
    obj = bpy.data.objects.new("Wall_Bricks", mesh)
    grp_wall.objects.link(obj)
    return obj


wall_obj = build_wall()


# ------------------------------------------------------------------ text -> curve -> round-bevel tube
def load_script_font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                font = bpy.data.fonts.load(path)
                print("FONT_LOADED", path, "->", font.name)
                return font
            except RuntimeError as exc:
                print("FONT_SKIP", path, exc)
    raise SystemExit("No cursive font found in FONT_CANDIDATES")


def curve_bbox(curve_obj):
    xs, ys, zs = [], [], []
    mw = curve_obj.matrix_world
    for sp in curve_obj.data.splines:
        for bp in sp.bezier_points:
            for co in (bp.co, bp.handle_left, bp.handle_right):
                p = mw @ co
                xs.append(p.x); ys.append(p.y); zs.append(p.z)
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def build_neon_curve():
    font = load_script_font()
    bpy.ops.object.text_add(location=(0.0, 0.0, 0.0))
    text_obj = bpy.context.active_object
    text_obj.name = "TextSource_OPEN"
    data = text_obj.data
    data.body = SIGN_TEXT
    data.font = font
    data.size = 1.0
    data.align_x = "CENTER"
    data.align_y = "CENTER"
    bpy.ops.object.convert(target="CURVE")
    neon = bpy.context.active_object
    neon.name = "Neon_OPEN"
    neon.data.name = "Neon_OPEN_Curve"
    # convert() leaves the new curve in the active (master) collection; move it
    # into the Sign collection so it lives in the exported NeonSign tree.
    for coll in list(neon.users_collection):
        coll.objects.unlink(neon)
    grp_tube.objects.link(neon)

    # Converted glyph fills arrive as 2D curves; switch to 3D so the text can
    # be stood up and given a round bevel tube.
    neon.data.dimensions = "3D"
    neon.data.fill_mode = "FULL"
    # Stand the text up on the wall: local XY -> world XZ, facing -Y.
    neon.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    x0, x1, _, _, _, _ = curve_bbox(neon)
    scale = SIGN_WIDTH / (x1 - x0)
    neon.scale = (scale, scale, scale)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    x0, x1, _, _, z0, z1 = curve_bbox(neon)
    dx = SIGN_CX - (x0 + x1) / 2.0
    dz = SIGN_CZ - (z0 + z1) / 2.0
    # Transform the curve data directly: moving bezier points one by one would
    # drag their attached handles twice.  Then reset per-point bevel radius,
    # which transform_apply(scale=True) had multiplied by the font scale, so
    # bevel_depth is the literal tube radius in metres.
    neon.data.transform(Matrix.Translation((dx, TUBE_Y, dz)))
    for sp in neon.data.splines:
        for bp in sp.bezier_points:
            bp.radius = 1.0

    curve = neon.data
    curve.dimensions = "3D"
    curve.fill_mode = "FULL"
    curve.bevel_mode = "ROUND"
    curve.bevel_depth = TUBE_RADIUS
    curve.bevel_resolution = BEVEL_RESOLUTION
    curve.resolution_u = CURVE_RESOLUTION
    curve.use_fill_caps = True
    curve.materials.append(M["neon"])
    neon["tube_radius_m"] = TUBE_RADIUS
    neon["tube_center_y_m"] = TUBE_Y
    neon["source_text"] = SIGN_TEXT
    neon["source_font"] = font.name
    neon["converted_from"] = "FONT text -> CURVE, ROUND bevel"
    return neon


neon_obj = build_neon_curve()


# ------------------------------------------------------------------ spline sampling (no numpy needed)
def sample_spline_3d(spline, per_segment=48):
    """Polyline samples (point, unit tangent, cumulative arc length) for one spline."""
    pts = spline.bezier_points
    n = len(pts)
    closed = spline.use_cyclic_u
    seg_count = n if closed else n - 1
    P, T = [], []
    for i in range(seg_count):
        a, b = pts[i], pts[(i + 1) % n]
        p0, p1, p2, p3 = a.co, a.handle_right, b.handle_left, b.co
        for k in range(per_segment):
            t = k / per_segment
            mt = 1.0 - t
            p = (p0 * (mt ** 3) + p1 * (3.0 * mt * mt * t)
                 + p2 * (3.0 * mt * t * t) + p3 * (t ** 3))
            d = (p1 - p0) * (3.0 * mt * mt) + (p2 - p1) * (6.0 * mt * t) + (p3 - p2) * (3.0 * t * t)
            if d.length < 1e-9:
                d = Vector((1.0, 0.0, 0.0))
            P.append((p.x, p.y, p.z))
            T.append((d.x, d.y, d.z))
        if not closed and i == seg_count - 1:
            P.append((p3.x, p3.y, p3.z))
            T.append(T[-1])
    # normalise tangents, cumulative lengths
    cums = [0.0]
    for i in range(1, len(P)):
        seg = math.dist(P[i], P[i - 1])
        cums.append(cums[-1] + seg)
    return {"points": P, "tangents": T, "cum": cums, "length": cums[-1], "closed": closed}


def sample_all(curve_obj, per_segment=48):
    mw = curve_obj.matrix_world
    out = []
    for sp in curve_obj.data.splines:
        pts = sp.bezier_points
        n = len(pts)
        closed = sp.use_cyclic_u
        seg_count = n if closed else n - 1
        P, T = [], []
        for i in range(seg_count):
            a, b = pts[i], pts[(i + 1) % n]
            p0, p1, p2, p3 = mw @ a.co, mw @ a.handle_right, mw @ b.handle_left, mw @ b.co
            for k in range(per_segment):
                t = k / per_segment
                mt = 1.0 - t
                p = (p0 * (mt ** 3) + p1 * (3.0 * mt * mt * t)
                     + p2 * (3.0 * mt * t * t) + p3 * (t ** 3))
                d = (p1 - p0) * (3.0 * mt * mt) + (p2 - p1) * (6.0 * mt * t) + (p3 - p2) * (3.0 * t * t)
                if d.length < 1e-9:
                    d = Vector((1.0, 0.0, 0.0))
                d.normalize()
                P.append((p.x, p.y, p.z))
                T.append((d.x, d.y, d.z))
            if not closed and i == seg_count - 1:
                P.append((p3.x, p3.y, p3.z))
                T.append(T[-1])
        cums = [0.0]
        for i in range(1, len(P)):
            cums.append(cums[-1] + math.dist(P[i], P[i - 1]))
        out.append({"points": P, "tangents": T, "cum": cums, "length": cums[-1], "closed": closed})
    return out


def point_at(sample, s):
    cum = sample["cum"]
    s = max(0.0, min(sample["length"] - 1e-9, s))
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= s:
            lo = mid
        else:
            hi = mid
    span = max(cum[hi] - cum[lo], 1e-12)
    f = (s - cum[lo]) / span
    p0, p1 = sample["points"][lo], sample["points"][hi]
    t0, t1 = sample["tangents"][lo], sample["tangents"][hi]
    p = tuple(p0[i] + (p1[i] - p0[i]) * f for i in range(3))
    t = Vector(tuple(t0[i] + (t1[i] - t0[i]) * f for i in range(3)))
    if t.length < 1e-9:
        t = Vector((0.0, 0.0, 1.0))
    t.normalize()
    return p, t


tube_samples = sample_all(neon_obj, per_segment=64)
for idx, smp in enumerate(tube_samples):
    print(f"TUBE_SPLINE {idx}: length={smp['length']:.3f} m closed={smp['closed']} samples={len(smp['points'])}")


# extremes of the tube (used for electrode boots)
all_samples = [(p, t, si) for si, smp in enumerate(tube_samples) for p, t in zip(smp["points"], smp["tangents"])]
left_point, left_tan, _ = min(all_samples, key=lambda item: item[0][0])
right_point, right_tan, _ = max(all_samples, key=lambda item: item[0][0])
print("TUBE_LEFT_EXTREME", [round(v, 4) for v in left_point])
print("TUBE_RIGHT_EXTREME", [round(v, 4) for v in right_point])

# ------------------------------------------------------------------ brackets
bracket_specs = []
phase = 0.0
for si, smp in enumerate(tube_samples):
    L = smp["length"]
    s = (BRACKET_SPACING - (phase % BRACKET_SPACING)) % BRACKET_SPACING
    while s < 0.10:
        s += BRACKET_SPACING
    while s < L - 0.10:
        p, t = point_at(smp, s)
        bracket_specs.append({"global_s": phase + s, "spline": si, "p": p, "t": t})
        s += BRACKET_SPACING
    phase += L

# dense points per spline for proximity filtering
other_points = [[Vector(p) for p in smp["points"]] for smp in tube_samples]
boot_points = [Vector(left_point), Vector(right_point)]


def nearest_other_spline_distance(si, point):
    best = 1e9
    for sj, pts in enumerate(other_points):
        if sj == si:
            continue
        for q in pts:
            dx, dy, dz = q.x - point.x, q.y - point.y, q.z - point.z
            d2 = dx * dx + dy * dy + dz * dz
            if d2 < best:
                best = d2
    return math.sqrt(best)


accepted = []
for cand in bracket_specs:
    p = Vector(cand["p"])
    if min((p - b).length for b in boot_points) < 0.10:
        continue
    if any((p - Vector(a["p"])).length < 0.105 for a in accepted):
        continue
    if nearest_other_spline_distance(cand["spline"], p) < 0.030:
        continue
    accepted.append(cand)

print(f"BRACKET_CANDIDATES {len(bracket_specs)} ACCEPTED {len(accepted)}")


def build_bracket(index, x, z, tangent):
    mb = MeshBuilder(f"Bracket_{index:02d}", [M["powder"], M["steel"]])
    t = Vector((tangent[0], 0.0, tangent[2])).normalized()
    # clamp band wrapped around the glass tube
    mb.add(
        bm_cylinder(TUBE_RADIUS + 0.0045, 0.018, 24, bevel=0.003, bevel_segments=2),
        Matrix.Translation((x, TUBE_Y, z)) @ align_z(t), mat=0,
    )
    # stem from tube centre back to the wall
    mb.add(
        bm_cylinder(0.008, 0.040, 16, bevel=0.0015, bevel_segments=1),
        Matrix.Translation((x, -0.022, z)) @ align_z((0.0, 1.0, 0.0)), mat=0,
    )
    # wall plate
    mb.add(
        bm_box(0.044, 0.006, 0.036, bevel=0.002, segments=2),
        Matrix.Translation((x, -0.003, z)), mat=0,
    )
    # screw head
    mb.add(
        bm_cylinder(0.0050, 0.0032, 12, bevel=0.0008, bevel_segments=1),
        Matrix.Translation((x, -0.0074, z)) @ align_z((0.0, 1.0, 0.0)), mat=1,
    )
    return mb.build(grp_brackets)


for bi, spec in enumerate(accepted, start=1):
    build_bracket(bi, spec["p"][0], spec["p"][2], spec["t"])


# ------------------------------------------------------------------ electrode boots
def build_boot(name, point, nozzle_axis, nozzle_length):
    mb = MeshBuilder(name, [M["boot"], M["powder"]])
    x, y, z = point
    # rounded electrode boot around the tube
    mb.add(
        bm_cylinder(TUBE_RADIUS + 0.010, 0.058, 24, bevel=0.005, bevel_segments=3),
        Matrix.Translation((x, TUBE_Y, z)), mat=0,
    )
    # rib rings
    for dz in (-0.016, 0.016):
        mb.add(
            bm_cylinder(TUBE_RADIUS + 0.0125, 0.005, 24, bevel=0.0018, bevel_segments=2),
            Matrix.Translation((x, TUBE_Y, z + dz)), mat=0,
        )
    # side nozzle for the HV lead
    if nozzle_length > 0.0:
        axis = Vector(nozzle_axis).normalized()
        start = Vector((x, TUBE_Y, z)) + axis * 0.020
        end = Vector((x, TUBE_Y, z)) + axis * (0.020 + nozzle_length)
        mb.add(
            bm_cylinder(0.0105, nozzle_length, 18, bevel=0.002, bevel_segments=2),
            Matrix.Translation((start + end) / 2.0) @ align_z(axis), mat=1,
        )
        mb.add(
            bm_cylinder(0.013, 0.006, 18, bevel=0.0015, bevel_segments=2),
            Matrix.Translation(Vector((x, TUBE_Y, z)) + axis * 0.023) @ align_z(axis), mat=1,
        )
    return mb.build(grp_tube)


build_boot("Neon_Boot_Left", left_point, (-1.0, 0.0, 0.0), 0.012)
build_boot("Neon_Boot_Right", right_point, (1.0, 0.0, 0.0), 0.030)
cable_start = Vector((right_point[0] + 0.051, TUBE_Y, right_point[2]))
print("CABLE_START", [round(v, 4) for v in cable_start])


# ------------------------------------------------------------------ curves for cables
def make_bevel_curve(name, points, handles, radius, material, collection, cyclic=False):
    cu = bpy.data.curves.new(name + "_Curve", "CURVE")
    cu.dimensions = "3D"
    cu.fill_mode = "FULL"
    cu.bevel_mode = "ROUND"
    cu.bevel_depth = radius
    cu.bevel_resolution = 3
    cu.resolution_u = 16
    cu.use_fill_caps = True
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    for bp, co, (hl, hr) in zip(sp.bezier_points, points, handles):
        bp.co = Vector(co)
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
        bp.handle_left = Vector(hl)
        bp.handle_right = Vector(hr)
    sp.use_cyclic_u = cyclic
    cu.materials.append(material)
    obj = bpy.data.objects.new(name, cu)
    collection.objects.link(obj)
    return obj


def auto_handles(points, tension=0.30):
    """Catmull-Rom style Bezier handles for a smooth routed cable."""
    n = len(points)
    out = []
    for i in range(n):
        p = Vector(points[i])
        prev = Vector(points[i - 1]) if i > 0 else p
        nxt = Vector(points[i + 1]) if i < n - 1 else p
        tangent = (nxt - prev) * tension
        out.append((tuple(p - tangent), tuple(p + tangent)))
    return out


def build_hv_cable():
    z0 = right_point[2]
    x0 = cable_start.x
    pts = [
        tuple(cable_start),
        (x0 + 0.072, -0.029, z0 + 0.026),
        (BOX_X + 0.022, -0.0115, z0 - 0.040),
        (BOX_X - 0.004, -0.010, z0 - 0.150),
        (BOX_X, -0.013, 0.020),
        (BOX_X, -0.027, BOX_TOP + 0.085),
        (BOX_X, TUBE_Y, BOX_TOP + 0.034),
    ]
    handles = auto_handles(pts)
    # Keep the first handle leaving the boot nozzle horizontally.
    handles[0] = ((pts[0][0] - 0.035, pts[0][1], pts[0][2]), (pts[0][0] + 0.035, pts[0][1], pts[0][2]))
    # Last handle entering the gland vertically.
    handles[-1] = ((pts[-1][0], pts[-1][1], pts[-1][2] + 0.028), (pts[-1][0], pts[-1][1], pts[-1][2] - 0.028))
    return make_bevel_curve("Cable_HV", pts, handles, 0.0055, M["rubber"], grp_power)


def build_mains_cable():
    z0 = BOX_BOTTOM - 0.033
    pts = [
        (BOX_X, TUBE_Y, z0),
        (BOX_X, -0.022, BOX_BOTTOM - 0.085),
        (BOX_X, -0.010, -0.700),
        (BOX_X, -0.010, -WALL_H / 2.0 - 0.012),
    ]
    handles = auto_handles(pts)
    handles[0] = ((pts[0][0], pts[0][1], pts[0][2] - 0.028), (pts[0][0], pts[0][1], pts[0][2] + 0.028))
    handles[-1] = ((pts[-1][0], pts[-1][1], pts[-1][2] - 0.028), (pts[-1][0], pts[-1][1], pts[-1][2] + 0.028))
    return make_bevel_curve("Cable_Mains", pts, handles, 0.0055, M["rubber"], grp_power)


def build_cable_clips(curve_obj, prefix, spacing, z_min=None, z_max=None):
    samples = sample_all(curve_obj, per_segment=40)
    smp = samples[0]
    clip_objs = []
    idx = 0
    s = 0.11
    while s < smp["length"] - 0.06:
        p, t = point_at(smp, s)
        ok = p[1] > -0.030  # only where the cable hugs the wall
        if z_min is not None and not (z_min <= p[2] <= z_max):
            ok = False
        if ok:
            idx += 1
            mb = MeshBuilder(f"{prefix}_{idx:02d}", [M["powder"], M["steel"]])
            # saddle ring around the cable, oriented along the cable tangent
            mb.add(
                bm_cylinder(0.0055 + 0.0030, 0.011, 16, bevel=0.0015, bevel_segments=1),
                Matrix.Translation(p) @ align_z(t), mat=0,
            )
            # wall plate and screw
            mb.add(
                bm_box(0.026, 0.004, 0.030, bevel=0.0015, segments=2),
                Matrix.Translation((p[0], -0.002, p[2])), mat=0,
            )
            mb.add(
                bm_cylinder(0.0034, 0.0026, 10, bevel=0.0006, bevel_segments=1),
                Matrix.Translation((p[0], -0.0050, p[2])) @ align_z((0.0, 1.0, 0.0)), mat=1,
            )
            clip_objs.append(mb.build(grp_power))
        s += spacing
    return clip_objs


hv_cable = build_hv_cable()
hv_clips = build_cable_clips(hv_cable, "Cable_Clip_HV", 0.125, z_min=BOX_TOP + 0.100, z_max=right_point[2] - 0.085)
mains_cable = build_mains_cable()
mains_clips = build_cable_clips(mains_cable, "Cable_Clip_Mains", 0.09, z_min=-WALL_H / 2.0 + 0.02, z_max=BOX_BOTTOM - 0.085)
print("HV_CLIPS", len(hv_clips), "MAINS_CLIPS", len(mains_clips))


# ------------------------------------------------------------------ power box
def build_power_box():
    # enclosure
    mb = MeshBuilder("PowerBox_Body", [M["enamel"]])
    mb.add(bm_box(BOX_W, BOX_D, BOX_H, bevel=0.007, segments=3), Matrix.Translation((BOX_X, -BOX_D / 2.0, BOX_Z)))
    mb.build(grp_power)

    # raised front cover
    cover_w, cover_h = BOX_W - 0.030, BOX_H - 0.034
    cover_front = -BOX_D - 0.006
    mb = MeshBuilder("PowerBox_Cover", [M["enamel"]])
    mb.add(
        bm_box(cover_w, 0.008, cover_h, bevel=0.003, segments=3),
        Matrix.Translation((BOX_X, -BOX_D - 0.002, BOX_Z)),
    )
    mb.build(grp_power)

    # four cover screws
    mb = MeshBuilder("PowerBox_Screws", [M["steel"]])
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            mb.add(
                bm_cylinder(0.0044, 0.0036, 6, bevel=0.0009, bevel_segments=1),
                Matrix.Translation((BOX_X + sx * (cover_w / 2.0 - 0.016), cover_front - 0.0016, BOX_Z + sz * (cover_h / 2.0 - 0.016)))
                @ align_z((0.0, 1.0, 0.0)),
            )
    mb.build(grp_power)

    # brushed rating plate
    plate_w, plate_h = 0.126, 0.054
    plate_x, plate_z = BOX_X - 0.024, BOX_Z + 0.080
    plate_front = cover_front - 0.0018
    mb = MeshBuilder("PowerBox_LabelPlate", [M["label"]])
    mb.add(bm_box(plate_w, 0.0036, plate_h, bevel=0.0012, segments=2),
           Matrix.Translation((plate_x, plate_front + 0.0018, plate_z)))
    mb.build(grp_power)

    # engraved label text (built-in font, converted to mesh)
    def add_label_text(text, size, z_pos, name):
        bpy.ops.object.text_add(location=(plate_x, plate_front - 0.0004, z_pos))
        ob = bpy.context.active_object
        ob.name = name
        d = ob.data
        d.body = text
        d.size = size
        d.align_x = "CENTER"
        d.align_y = "CENTER"
        d.extrude = 0.00025
        d.resolution_u = 3
        ob.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        bpy.ops.object.convert(target="MESH")
        ob = bpy.context.active_object
        ob.data.name = name
        ob["label_text"] = text
        ob.data.materials.append(M["ink"])
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        grp_power.objects.link(ob)
        return ob

    add_label_text("NEON PSU", 0.0162, plate_z + 0.0086, "PowerBox_LabelTitle")
    add_label_text("10 kV  ·  30 mA", 0.0088, plate_z - 0.0118, "PowerBox_LabelSpec")

    # green pilot LED + bezel
    led_x = BOX_X + 0.070
    led_z = plate_z
    mb = MeshBuilder("PowerBox_LED", [M["led"]])
    mb.add(
        bm_cylinder(0.0048, 0.005, 18, bevel=0.0014, bevel_segments=2),
        Matrix.Translation((led_x, cover_front - 0.0022, led_z)) @ align_z((0.0, 1.0, 0.0)),
    )
    mb.build(grp_power)
    mb = MeshBuilder("PowerBox_LEDBezel", [M["powder"]])
    mb.add(
        bm_cylinder(0.0078, 0.0030, 20, bevel=0.0010, bevel_segments=2),
        Matrix.Translation((led_x, cover_front - 0.0012, led_z)) @ align_z((0.0, 1.0, 0.0)),
    )
    mb.build(grp_power)

    # cooling slots
    mb = MeshBuilder("PowerBox_Vents", [M["ink"]])
    for i in range(4):
        z = BOX_Z - 0.018 - i * 0.018
        mb.add(bm_box(0.110, 0.0024, 0.0062, bevel=0.0015, segments=2),
               Matrix.Translation((BOX_X, cover_front - 0.0006, z)))
    mb.build(grp_power)

    # cable glands, top and bottom
    for name, direction in (("PowerBox_GlandTop", 1.0), ("PowerBox_GlandBottom", -1.0)):
        mb = MeshBuilder(name, [M["gland"]])
        base_z = BOX_TOP if direction > 0 else BOX_BOTTOM
        mb.add(
            bm_cylinder(0.021, 0.018, 24, bevel=0.003, bevel_segments=2),
            Matrix.Translation((BOX_X, -BOX_D / 2.0, base_z + direction * 0.009)),
        )
        mb.add(
            bm_cylinder(0.0125, 0.018, 20, bevel=0.002, bevel_segments=2),
            Matrix.Translation((BOX_X, -BOX_D / 2.0, base_z + direction * 0.024)),
        )
        mb.build(grp_power)


build_power_box()


# ------------------------------------------------------------------ studio: world, lights, camera helpers
world = bpy.data.worlds.new("NeonWorld")
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.006, 0.007, 0.014, 1.0)
bg.inputs["Strength"].default_value = 1.0
scene.world = world


def add_area_light(name, location, target, color, energy, size, size_y=None, spread=180.0):
    light_data = bpy.data.lights.new(name, "AREA")
    light_data.color = color
    light_data.energy = energy
    if size_y is not None:
        light_data.shape = "RECTANGLE"
        light_data.size = size
        light_data.size_y = size_y
    else:
        light_data.shape = "SQUARE"
        light_data.size = size
    try:
        light_data.spread = math.radians(spread)
    except AttributeError:
        pass
    obj = bpy.data.objects.new(name, light_data)
    studio_coll.objects.link(obj)
    obj.location = Vector(location)
    direction = Vector(target) - Vector(location)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj


# Dim cool ambient fill so the dark bricks read away from the glow.
add_area_light("Light_CoolKey", (-1.15, -2.40, 1.10), (0.0, 0.0, 0.0), (0.42, 0.56, 1.0), 22.0, 1.6, 1.0)
add_area_light("Light_CoolFill", (1.30, -1.90, 0.35), (0.25, 0.0, -0.10), (0.48, 0.52, 0.95), 9.0, 1.2, 0.9)
# Soft pink washes between sign and wall: they broaden the spill onto the bricks.
add_area_light("Light_PinkWash_L", (-0.52, -0.20, 0.15), (-0.52, 0.0, 0.12), (1.0, 0.10, 0.42), 0.8, 0.46, 0.26)
add_area_light("Light_PinkWash_C", (-0.05, -0.20, 0.15), (-0.05, 0.0, 0.12), (1.0, 0.10, 0.42), 0.8, 0.46, 0.26)
add_area_light("Light_PinkWash_R", (0.43, -0.20, 0.15), (0.43, 0.0, 0.12), (1.0, 0.10, 0.42), 0.8, 0.46, 0.26)
# Cool kickers for the power box, label, cable and lower brickwork.
add_area_light("Light_BoxKick", (0.42, -1.05, -0.80), (0.86, -0.05, -0.42), (0.55, 0.62, 1.0), 9.0, 0.45)
add_area_light("Light_BoxKey", (1.55, -0.85, 0.15), (0.86, -0.06, -0.40), (0.60, 0.68, 1.0), 8.0, 0.40)


def add_camera(name, location, target, lens=50.0, res=(1600, 1000), ortho_scale=None, exposure=0.0):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 50.0
    if ortho_scale is not None:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
    cam = bpy.data.objects.new(name, cam_data)
    studio_coll.objects.link(cam)
    cam.location = Vector(location)
    direction = Vector(target) - Vector(location)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    cam["res_x"] = int(res[0])
    cam["res_y"] = int(res[1])
    cam["exposure"] = float(exposure)
    return cam


add_camera("Cam_Hero", (0.52, -3.42, 0.29), (0.02, 0.0, 0.025), lens=51.0, exposure=0.15)
add_camera("Cam_Front", (0.0, -4.0, 0.0), (0.0, 0.0, 0.0), ortho_scale=2.52, exposure=0.15)
add_camera("Cam_Detail", (-0.05, -1.45, 0.28), (-0.40, -0.03, 0.16), lens=55.0, exposure=0.15)
add_camera("Cam_Power", (0.38, -1.42, 0.0), (0.80, -0.04, -0.29), lens=50.0, exposure=0.15)
scene.camera = bpy.data.objects["Cam_Hero"]


# ------------------------------------------------------------------ compositor: Bloom glare
def setup_compositor():
    ng = bpy.data.node_groups.new("NeonSign_Compositor", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.location = (-520, 40)
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.location = (-160, 40)
    glare.label = "Bloom"
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 1.25
    glare.inputs["Smoothness"].default_value = 0.35
    glare.inputs["Strength"].default_value = 0.30
    glare.inputs["Saturation"].default_value = 1.05
    glare.inputs["Size"].default_value = 0.55
    glare.inputs["Clamp"].default_value = True
    glare.inputs["Maximum"].default_value = 16.0
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (200, 40)
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    print("COMPOSITOR", ng.name, "nodes", [n.bl_idname for n in ng.nodes])
    return ng


setup_compositor()

# ------------------------------------------------------------------ render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser fallback:", exc)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 4
scene.cycles.transmission_bounces = 4
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.15
scene.view_settings.gamma = 1.0
scene.render.resolution_x = 1600
scene.render.resolution_y = 1000
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True

# ------------------------------------------------------------------ root empty
root = bpy.data.objects.new("NeonSign", None)
root.empty_display_type = "PLAIN_AXES"
root.empty_display_size = 0.2
sign_coll.objects.link(root)
for grp in (grp_tube, grp_brackets, grp_power, grp_wall):
    for ob in grp.objects:
        ob.parent = root

# ------------------------------------------------------------------ save
for obj in scene.objects:
    obj.select_set(False)
if os.path.exists(BLEND_PATH):
    os.remove(BLEND_PATH)
for backup in ("scene.blend1", "scene.blend2"):
    path = os.path.join(ROOT, backup)
    if os.path.exists(path):
        os.remove(path)
bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
print("SAVED", BLEND_PATH, os.path.getsize(BLEND_PATH), "bytes")
print("SUMMARY brackets", len(accepted), "hv_clips", len(hv_clips), "mains_clips", len(mains_clips))
