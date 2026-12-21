"""Build the Machined Mounting Flange scene from factory startup.

Run: Blender -b --factory-startup --python scripts/build_flange.py

Produces scene.blend with:
  * Flange_Machined: a closed D200 x 16 mm blank carrying a live modifier stack
      - Cut_ThroughBore_D80       Boolean DIFFERENCE, EXACT
      - Cut_BoltHoles_8x_D12     Boolean DIFFERENCE, EXACT
      - Cut_Counterbores_8x_D20x5 Boolean DIFFERENCE, EXACT
      - Bevel_1mm_MachinedEdges   Bevel, 1 mm, angle limited
      - SmoothByAngle_30deg       normals-only Smooth by Angle helper
  * Cutters (hidden from viewport and render): the three live Boolean operands
  * Studio: graphite stage, area-light rig, world and four named cameras

Every dimension, profile, material, light and camera is generated from code.
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flange_common as C  # noqa: E402


# ============================================================================ Cycles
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


# ============================================================================ geometry helpers
def add_cylinder(bm, segments, radius, z0, z1, cx=0.0, cy=0.0):
    """Append a capped Z-axis cylinder shell z0..z1 to a bmesh."""
    matrix = Matrix.Translation((cx, cy, 0.5 * (z0 + z1)))
    result = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=z1 - z0,
        matrix=matrix,
        calc_uvs=False,
    )
    return result["verts"]


def finish_mesh(bm, name, recalc=True):
    if recalc:
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.validate(verbose=False)
    mesh.update()
    return mesh


def new_object(name, mesh, collection):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def r3(value):
    return round(value, 3)


def build_blank():
    """D200 x 16 mm solid cylinder; every feature is cut by a live modifier."""
    bm = bmesh.new()
    add_cylinder(bm, C.SEG_OUTER, C.OUTER_R_MM * C.MM, 0.0, C.THICKNESS_MM * C.MM)
    for face in bm.faces:
        face.smooth = True
    return finish_mesh(bm, C.BASE_SOLID_MESH)


def build_bore_cutter():
    bm = bmesh.new()
    over = C.CUTTER_OVER_MM * C.MM
    add_cylinder(bm, C.SEG_BORE, C.BORE_R_MM * C.MM, -over, C.THICKNESS_MM * C.MM + over)
    for face in bm.faces:
        face.smooth = True
    return finish_mesh(bm, C.CUT_BORE)


def build_hole_cutter():
    bm = bmesh.new()
    over = C.CUTTER_OVER_MM * C.MM
    top = C.THICKNESS_MM * C.MM + over
    for angle in C.HOLE_ANGLES_DEG:
        rad = math.radians(angle)
        add_cylinder(
            bm, C.SEG_HOLE, C.HOLE_R_MM * C.MM, -over, top,
            cx=C.PCD_R_MM * C.MM * math.cos(rad), cy=C.PCD_R_MM * C.MM * math.sin(rad),
        )
    for face in bm.faces:
        face.smooth = True
    return finish_mesh(bm, C.CUT_HOLES)


def build_counterbore_cutter():
    """Eight D20 cylinders whose bottom caps sit at z = 11 mm, the counterbore
    floor 5 mm below the top face. They overshoot the top face by 4 mm."""
    bm = bmesh.new()
    top = C.THICKNESS_MM * C.MM + C.CUTTER_OVER_MM * C.MM
    floor = C.CB_FLOOR_Z_MM * C.MM
    for angle in C.HOLE_ANGLES_DEG:
        rad = math.radians(angle)
        add_cylinder(
            bm, C.SEG_CB, C.CB_R_MM * C.MM, floor, top,
            cx=C.PCD_R_MM * C.MM * math.cos(rad), cy=C.PCD_R_MM * C.MM * math.sin(rad),
        )
    for face in bm.faces:
        face.smooth = True
    return finish_mesh(bm, C.CUT_CB)


def add_boolean_difference(obj, name, cutter):
    mod = obj.modifiers.new(name, "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.operand_type = "OBJECT"
    mod.object = cutter
    mod.solver = "EXACT"
    mod.use_self = False
    mod.use_hole_tolerant = False
    mod.material_mode = "INDEX"
    mod.show_viewport = True
    mod.show_render = True
    return mod


def add_bevel(obj):
    mod = obj.modifiers.new(C.MOD_BEVEL, "BEVEL")
    mod.affect = "EDGES"
    mod.offset_type = "OFFSET"
    mod.width = C.BEVEL_MM * C.MM
    mod.segments = C.BEVEL_SEGMENTS
    mod.profile = 0.5
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(C.BEVEL_ANGLE_DEG)
    # Clamp overlap is switched off on purpose: the Exact solver leaves a few
    # 0.1-0.2 mm arcs on the rim circles where it bridges a face loop, and
    # clamping shrinks every bevel on the part to that arc's width (0.27 mm).
    # Unclamped, the 1 mm chamfer folds cleanly around those arcs.
    mod.use_clamp_overlap = False
    mod.loop_slide = True
    mod.mark_sharp = False
    mod.harden_normals = False
    mod.miter_outer = "MITER_SHARP"
    mod.miter_inner = "MITER_SHARP"
    mod.show_viewport = True
    mod.show_render = True
    return mod


# ============================================================================ materials
def set_input(node, name, value):
    socket = node.inputs.get(name)
    if socket is None:
        raise KeyError(f"{node.bl_idname} has no input {name!r}")
    socket.default_value = value


def make_steel_material():
    """Lathe-turned steel: concentric micro-grooves from the radial coordinate
    drive roughness and bump, with a tangential anisotropic highlight."""
    mat = bpy.data.materials.new(C.MAT_STEEL)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.location = (520, 60)
    out = nodes["Material Output"]
    out.location = (860, 60)

    coord = nodes.new("ShaderNodeTexCoord")
    coord.location = (-1100, 120)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-900, 220)
    links.new(coord.outputs["Object"], sep.inputs["Vector"])
    planar = nodes.new("ShaderNodeCombineXYZ")
    planar.location = (-700, 260)
    links.new(sep.outputs["X"], planar.inputs["X"])
    links.new(sep.outputs["Y"], planar.inputs["Y"])
    radius = nodes.new("ShaderNodeVectorMath")
    radius.operation = "LENGTH"
    radius.location = (-500, 260)
    links.new(planar.outputs["Vector"], radius.inputs[0])

    # Concentric turning marks: two incommensurate rings over the radius.
    freq_a = nodes.new("ShaderNodeMath")
    freq_a.operation = "MULTIPLY"
    freq_a.label = "Ring pitch A (rad/m)"
    freq_a.location = (-320, 380)
    freq_a.inputs[1].default_value = 36000.0
    links.new(radius.outputs["Value"], freq_a.inputs[0])
    ring_a = nodes.new("ShaderNodeMath")
    ring_a.operation = "SINE"
    ring_a.location = (-140, 380)
    links.new(freq_a.outputs[0], ring_a.inputs[0])

    freq_b = nodes.new("ShaderNodeMath")
    freq_b.operation = "MULTIPLY"
    freq_b.label = "Ring pitch B (rad/m)"
    freq_b.location = (-320, 180)
    freq_b.inputs[1].default_value = 59000.0
    links.new(radius.outputs["Value"], freq_b.inputs[0])
    shift_b = nodes.new("ShaderNodeMath")
    shift_b.operation = "ADD"
    shift_b.location = (-140, 180)
    shift_b.inputs[1].default_value = 1.7
    links.new(freq_b.outputs[0], shift_b.inputs[0])
    ring_b = nodes.new("ShaderNodeMath")
    ring_b.operation = "SINE"
    ring_b.location = (40, 180)
    links.new(shift_b.outputs[0], ring_b.inputs[0])

    rings_mix = nodes.new("ShaderNodeMix")
    rings_mix.data_type = "FLOAT"
    rings_mix.location = (220, 280)
    rings_mix.inputs["Factor"].default_value = 0.42
    links.new(ring_a.outputs[0], rings_mix.inputs["A"])
    links.new(ring_b.outputs[0], rings_mix.inputs["B"])

    # A slow blotch noise keeps the satin finish from looking synthetic.
    blotch = nodes.new("ShaderNodeTexNoise")
    blotch.location = (-500, -120)
    blotch.inputs["Scale"].default_value = 18.0
    blotch.inputs["Detail"].default_value = 5.0
    blotch.inputs["Roughness"].default_value = 0.55
    links.new(coord.outputs["Object"], blotch.inputs["Vector"])

    rough_base = nodes.new("ShaderNodeMapRange")
    rough_base.label = "Satin roughness"
    rough_base.location = (-160, -80)
    rough_base.inputs["From Min"].default_value = 0.0
    rough_base.inputs["From Max"].default_value = 1.0
    rough_base.inputs["To Min"].default_value = 0.215
    rough_base.inputs["To Max"].default_value = 0.30
    links.new(blotch.outputs["Fac"], rough_base.inputs["Value"])

    rough_groove = nodes.new("ShaderNodeMapRange")
    rough_groove.label = "Turning mark roughness"
    rough_groove.location = (40, -220)
    rough_groove.inputs["From Min"].default_value = -1.0
    rough_groove.inputs["From Max"].default_value = 1.0
    rough_groove.inputs["To Min"].default_value = -0.016
    rough_groove.inputs["To Max"].default_value = 0.016
    links.new(rings_mix.outputs["Result"], rough_groove.inputs["Value"])

    rough_sum = nodes.new("ShaderNodeMath")
    rough_sum.operation = "ADD"
    rough_sum.use_clamp = True
    rough_sum.location = (240, -140)
    links.new(rough_base.outputs["Result"], rough_sum.inputs[0])
    links.new(rough_groove.outputs["Result"], rough_sum.inputs[1])
    links.new(rough_sum.outputs[0], bsdf.inputs["Roughness"])

    # Base tone: cool-neutral steel, very slightly lighter on raised rings.
    tone = nodes.new("ShaderNodeValToRGB")
    tone.label = "Steel tone"
    tone.location = (40, 40)
    tone.color_ramp.elements[0].position = 0.25
    tone.color_ramp.elements[0].color = (0.470, 0.490, 0.525, 1.0)
    tone.color_ramp.elements[1].position = 0.75
    tone.color_ramp.elements[1].color = (0.570, 0.590, 0.630, 1.0)
    links.new(rings_mix.outputs["Result"], tone.inputs["Fac"])
    links.new(tone.outputs["Color"], bsdf.inputs["Base Color"])

    bump = nodes.new("ShaderNodeBump")
    bump.location = (240, -360)
    bump.inputs["Strength"].default_value = 0.04
    bump.inputs["Distance"].default_value = 0.00003
    links.new(rings_mix.outputs["Result"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    tangent = nodes.new("ShaderNodeTangent")
    tangent.direction_type = "RADIAL"
    tangent.axis = "Z"
    tangent.location = (240, -540)
    links.new(tangent.outputs["Tangent"], bsdf.inputs["Tangent"])

    set_input(bsdf, "Metallic", 1.0)
    set_input(bsdf, "Anisotropic", 0.55)
    set_input(bsdf, "Anisotropic Rotation", 0.25)  # radial tangent turned 90 deg = circumferential grooves
    set_input(bsdf, "Coat Weight", 0.0)
    return mat


def make_web_material():
    """Image-free Principled twin for glTF export (linear colour factors)."""
    mat = bpy.data.materials.new(C.MAT_STEEL_WEB)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    set_input(bsdf, "Base Color", (0.62, 0.64, 0.68, 1.0))
    set_input(bsdf, "Metallic", 1.0)
    set_input(bsdf, "Roughness", 0.29)
    set_input(bsdf, "Coat Weight", 0.0)
    mat.diffuse_color = (0.62, 0.64, 0.68, 1.0)
    mat.metallic = 1.0
    mat.roughness = 0.29
    mat.use_backface_culling = True  # closed solid: glTF doubleSided = false
    mat.use_fake_user = True  # kept in the .blend for scripts/export_glb.py
    return mat


def make_section_material():
    mat = bpy.data.materials.new(C.MAT_SECTION)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    set_input(bsdf, "Base Color", (0.52, 0.070, 0.010, 1.0))
    set_input(bsdf, "Metallic", 0.0)
    set_input(bsdf, "Roughness", 0.52)
    set_input(bsdf, "Coat Weight", 0.0)
    mat.use_fake_user = True  # kept in the .blend for the Cam_Section cutaway
    return mat


def make_stage_material():
    mat = bpy.data.materials.new("Studio_GraphiteStage")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = nodes["Principled BSDF"]
    bsdf.location = (260, 40)
    set_input(bsdf, "Base Color", (0.014, 0.015, 0.019, 1.0))
    set_input(bsdf, "Metallic", 0.0)
    set_input(bsdf, "Roughness", 0.56)
    set_input(bsdf, "Coat Weight", 0.0)
    # Fine mineral speckle so the dark stage is not a flat CG fill at close range.
    coord = nodes.new("ShaderNodeTexCoord")
    coord.location = (-620, -140)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-420, -140)
    noise.inputs["Scale"].default_value = 420.0
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.6
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.location = (-140, -180)
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.0002
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


# ============================================================================ studio
def aim(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_area_light(name, coll, location, target, energy, color, size_x, size_y, shape="RECTANGLE"):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.color = color
    data.shape = shape
    data.size = size_x
    if shape in ("RECTANGLE", "ELLIPSE"):
        data.size_y = size_y
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    aim(obj, target)
    coll.objects.link(obj)
    return obj


def add_camera(name, coll, location, target, lens=80.0, ortho_scale=None, res=(1600, 1000), exposure=0.0):
    data = bpy.data.cameras.new(name)
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = 36.0
    data.clip_start = 0.01
    data.clip_end = 100.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    else:
        data.lens = lens
    cam = bpy.data.objects.new(name, data)
    cam.location = location
    if abs(location[0] - target[0]) < 1e-9 and abs(location[1] - target[1]) < 1e-9:
        cam.rotation_euler = (0.0, 0.0, 0.0)  # straight-down plan view, +Y up in frame
    else:
        aim(cam, target)
    cam["res_x"] = res[0]
    cam["res_y"] = res[1]
    cam["exposure"] = exposure
    coll.objects.link(cam)
    return cam


def orbit(target, distance, azimuth_deg, elevation_deg):
    az = math.radians(azimuth_deg)
    el = math.radians(elevation_deg)
    return (
        target[0] + distance * math.cos(el) * math.cos(az),
        target[1] + distance * math.cos(el) * math.sin(az),
        target[2] + distance * math.sin(el),
    )


def build_studio(coll, steel_mat):
    # --- endless graphite stage -------------------------------------------------
    bm = bmesh.new()
    bmesh.ops.create_circle(
        bm, cap_ends=True, cap_tris=False, segments=128, radius=9.0,
        matrix=Matrix.Translation((0.0, 0.0, -0.0001)), calc_uvs=False,
    )
    stage_mesh = finish_mesh(bm, "Studio_Stage")
    stage = new_object("Studio_Stage", stage_mesh, coll)
    stage.data.materials.append(make_stage_material())

    # --- world: faint cool ambient ---------------------------------------------
    world = bpy.data.worlds.new("Studio_World")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.020, 0.028, 0.048, 1.0)
    bg.inputs["Strength"].default_value = 0.18
    bpy.context.scene.world = world

    # --- light rig ----------------------------------------------------------------
    add_area_light("Light_Key_Softbox", coll, (-0.34, -0.24, 0.60), (0.0, 0.0, 0.0), 15.0,
                   (1.0, 0.955, 0.90), 0.92, 0.62)
    add_area_light("Light_Fill_Cool", coll, (0.52, -0.42, 0.34), (0.0, 0.0, 0.0), 2.5,
                   (0.74, 0.86, 1.0), 0.62, 0.42)
    add_area_light("Light_Rim_Warm", coll, (-0.56, 0.44, 0.15), (0.0, 0.0, 0.008), 16.0,
                   (1.0, 0.70, 0.42), 0.52, 0.11)
    add_area_light("Light_Rim_Cool", coll, (0.50, 0.50, 0.20), (0.0, 0.0, 0.008), 15.0,
                   (0.52, 0.74, 1.0), 0.48, 0.10)
    add_area_light("Light_Edge_Strip", coll, (0.10, -0.02, 0.50), (0.0, 0.0, 0.016), 3.0,
                   (0.92, 0.96, 1.0), 0.66, 0.055)
    add_area_light("Light_Backdrop_Wash", coll, (-0.18, 0.86, 1.02), (-0.06, 0.52, 0.0), 4.0,
                   (0.36, 0.52, 0.95), 0.85, 0.60)

    # --- cameras ------------------------------------------------------------------
    hero_target = (0.0, 0.002, 0.003)
    add_camera("Cam_Hero", coll, orbit(hero_target, 0.645, -58.0, 33.0), hero_target, lens=84.0, exposure=-0.05)
    add_camera("Cam_Top", coll, (0.0, 0.0, 1.2), (0.0, 0.0, 0.0), ortho_scale=0.250, res=(1400, 1400), exposure=-0.2)
    detail_target = (0.0755, 0.0, 0.012)
    add_camera("Cam_Detail", coll, orbit(detail_target, 0.185, -72.0, 35.0), detail_target, lens=95.0)
    section_target = (-0.003, 0.038, 0.008)
    add_camera("Cam_Section", coll, orbit(section_target, 0.53, -75.0, 19.0), section_target, lens=82.0)
    return stage


# ============================================================================ scene
def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "MachinedFlange"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.frame_start = 1
    scene.frame_end = 1
    scene.frame_set(1)

    root = scene.collection
    coll_flange = bpy.data.collections.new(C.COLL_FLANGE)
    coll_cutters = bpy.data.collections.new(C.COLL_CUTTERS)
    coll_studio = bpy.data.collections.new(C.COLL_STUDIO)
    for coll in (coll_flange, coll_cutters, coll_studio):
        root.children.link(coll)

    # --- flange blank + live Boolean cutters -------------------------------------
    blank_mesh = build_blank()
    flange = new_object(C.OBJ_FLANGE, blank_mesh, coll_flange)
    flange["nominal_mm"] = {
        "outer_dia": C.OUTER_DIA_MM, "thickness": C.THICKNESS_MM, "bore_dia": C.BORE_DIA_MM,
        "bolt_hole_dia": C.HOLE_DIA_MM, "bolt_hole_count": C.HOLE_COUNT, "pcd": C.PCD_MM,
        "counterbore_dia": C.CB_DIA_MM, "counterbore_depth": C.CB_DEPTH_MM, "bevel": C.BEVEL_MM,
    }

    bore_cutter = new_object(C.CUT_BORE, build_bore_cutter(), coll_cutters)
    hole_cutter = new_object(C.CUT_HOLES, build_hole_cutter(), coll_cutters)
    cb_cutter = new_object(C.CUT_CB, build_counterbore_cutter(), coll_cutters)
    cutters = (bore_cutter, hole_cutter, cb_cutter)

    add_boolean_difference(flange, C.MOD_BORE, bore_cutter)
    add_boolean_difference(flange, C.MOD_HOLES, hole_cutter)
    add_boolean_difference(flange, C.MOD_CB, cb_cutter)
    add_bevel(flange)

    # Cutters stay live operands but never show up in the viewport or renders.
    coll_cutters.hide_viewport = True
    coll_cutters.hide_render = True
    for cutter in cutters:
        cutter.hide_render = True
        cutter.display_type = "WIRE"
        cutter.color = (1.0, 0.35, 0.1, 1.0)

    # --- materials ----------------------------------------------------------------
    steel = make_steel_material()
    flange.data.materials.append(steel)
    make_web_material()
    make_section_material()

    # --- normals: smooth by angle after the bevel ---------------------------------
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    flange.select_set(True)
    bpy.context.view_layer.objects.active = flange
    bpy.ops.object.shade_auto_smooth(angle=math.radians(30.0))
    smooth_mod = flange.modifiers[-1]
    smooth_mod.name = "SmoothByAngle_30deg"

    # --- studio -------------------------------------------------------------------
    stage = build_studio(coll_studio, steel)
    stage.hide_select = True

    # --- render defaults saved into the file --------------------------------------
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 128
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover - depends on build flags
        print("denoiser:", exc)
    cy.max_bounces = 10
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 6
    cy.transmission_bounces = 4
    cy.transparent_max_bounces = 8
    cy.caustics_reflective = False
    cy.caustics_refractive = False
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
    scene.camera = bpy.data.objects["Cam_Hero"]

    bpy.context.view_layer.update()
    os.makedirs(C.ROOT, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=C.SCENE_PATH, compress=True)
    print("SAVED", C.SCENE_PATH)

    # --- quick evaluated-mesh summary ---------------------------------------------
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = flange.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    zs = [v.co.z for v in mesh.vertices]
    print("EVALUATED verts", len(mesh.vertices), "faces", len(mesh.polygons), "tris", len(mesh.loop_triangles),
          "bounds_mm", [round(v * 1000, 4) for v in (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))])
    evaluated.to_mesh_clear()
    print("MODIFIERS", [(m.name, m.type) for m in flange.modifiers])


if __name__ == "__main__":
    main()
