#!/usr/bin/env python3
"""Build the Green-Screen Composite shot from factory startup and save scene.blend.

Run:  Blender -b --factory-startup --python scripts/build_green_screen_composite.py [-- --preview]

Creates three scenes in one .blend:
  Scene_FG   Cycles plate: Suzanne (pass_index 7) yaw-rotating one full turn over 48 frames
             in front of a pure Emission (0, 1, 0) backdrop, Standard view transform.
  Scene_BG   Cycles plate: procedural desert sky/dunes/mesas with a slow push-in camera drift.
  Scene_Comp the compositing scene (26-node group): two Render Layers nodes -> Keying (key matte)
             + object-index ID Mask -> Math MAXIMUM holdout matte -> Set Alpha; raw FG plate ->
             Color Spill (Despill) -> Color Balance -> Alpha Over graded BG; ID Mask -> two-band
             rim glow -> Add -> final Color Balance -> group output; File Output of the matte.
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS, F0, F1, NFRAMES = 1920, 1080, 24, 1, 48, 48
SUZANNE_INDEX = 7
START_YAW_DEG = -38.0 - (24 - F0) * 360.0 / NFRAMES  # frame 24 lands on a -38 deg three-quarter view
DEG = math.pi / 180.0


# --------------------------------------------------------------------------- colour helpers
def s2l(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hexlin(h):
    h = h.lstrip("#")
    return tuple(s2l(int(h[i:i + 2], 16) / 255.0) for i in (0, 2, 4))


def rgba_hex(h, a=1.0):
    return (*hexlin(h), a)


def set_in(node, identifier, value):
    for s in node.inputs:
        if s.identifier == identifier:
            s.default_value = value
            return s
    raise KeyError(f"{node.bl_idname}: no input identifier {identifier!r} in "
                   f"{[(s.name, s.identifier) for s in node.inputs]}")


def out_sock(node, identifier):
    for s in node.outputs:
        if s.identifier == identifier or s.name == identifier:
            return s
    raise KeyError(f"{node.bl_idname}: no output {identifier!r} in {[(s.name, s.identifier) for s in node.outputs]}")


# --------------------------------------------------------------------------- shared scene settings
def new_world(name):
    w = bpy.data.worlds.new(name)
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    return w, nt


def base_render_settings(sc, samples, denoise=True):
    r = sc.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.fps, r.fps_base = FPS, 1.0
    sc.frame_start, sc.frame_end = F0, F1
    sc.frame_step = 1
    r.film_transparent = False
    r.use_motion_blur = False
    r.dither_intensity = 0.0
    r.use_sequencer = False
    r.use_compositing = False
    r.use_border = False
    r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 45
    r.use_file_extension = True
    r.use_overwrite = True
    r.use_placeholder = False
    r.threads_mode = "AUTO"
    # Standard / None / 0 exposure: display-referred values, no tone curve.
    sc.display_settings.display_device = "sRGB"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0
    sc.view_settings.use_curve_mapping = False
    sc.sequencer_colorspace_settings.name = "sRGB"
    cy = sc.cycles
    cy.device = "GPU"
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.02
    cy.adaptive_min_samples = 0
    cy.use_denoising = denoise
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover - build-flag dependent
        print("denoiser:", exc)
    cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    cy.denoising_prefilter = "ACCURATE"
    cy.max_bounces = 4
    cy.diffuse_bounces = 2
    cy.glossy_bounces = 2
    cy.transmission_bounces = 0
    cy.volume_bounces = 0
    cy.transparent_max_bounces = 2
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.sample_clamp_indirect = 4.0
    cy.sample_clamp_direct = 0.0
    cy.use_light_tree = True
    cy.blur_glossy = 0.5
    cy.seed = 7
    cy.use_animated_seed = False


def new_camera(name, collection, lens, loc, target, clip_start=0.1, clip_end=500.0, sensor=36.0):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_width = sensor
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.clip_start = clip_start
    cam_data.clip_end = clip_end
    cam = bpy.data.objects.new(name, cam_data)
    cam.location = loc
    aim(cam, target)
    collection.objects.link(cam)
    return cam


def aim(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def add_area_light(name, collection, loc, target, power, color_hex, size, shape="RECTANGLE", size_y=None):
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = power
    data.color = hexlin(color_hex)
    data.shape = shape
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    aim(obj, target)
    obj.visible_camera = False
    collection.objects.link(obj)
    return obj


def principled(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return mat, nt, bsdf


# --------------------------------------------------------------------------- Scene_FG
FG_CAM_LOC = (0.0, -6.35, 0.26)
FG_CAM_TARGET = (0.0, 0.0, 0.0)
FG_YAW_START = START_YAW_DEG * DEG
FG_LIGHTS = [
    # name, location, power W, colour hex, size x, size y
    ("FG_Key", (-4.2, -3.3, 3.5), 540.0, "#FFD0A6", 2.6, 2.6),
    ("FG_Fill", (4.0, -3.8, 0.4), 115.0, "#9CC8FF", 3.4, 3.4),
    ("FG_Rim_Cyan", (2.75, 2.6, 2.2), 800.0, "#46D6FF", 1.3, 1.8),
    ("FG_Rim_Warm", (-3.0, 2.2, 1.4), 400.0, "#FFB25E", 1.2, 1.6),
]


def build_fg_scene(sc, samples):
    sc.name = "Scene_FG"
    base_render_settings(sc, samples)
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 2
    sc.cycles.glossy_bounces = 3
    col = bpy.data.collections.new("FG_Plate")
    sc.collection.children.link(col)

    # Pure emission green backdrop (sits behind Suzanne and fills the whole 50 mm frame).
    bd_mesh = bpy.data.meshes.new("GS_Backdrop")
    half = 30.0
    bd_mesh.from_pydata([(-half, 0, -half), (half, 0, -half), (half, 0, half), (-half, 0, half)], [], [(0, 1, 2, 3)])
    bd_mesh.update()
    bd = bpy.data.objects.new("GS_Backdrop", bd_mesh)
    bd.location = (0.0, 9.0, 0.0)
    col.objects.link(bd)
    gs = bpy.data.materials.new("M_GreenScreen_Emission")
    gs.use_nodes = True
    gnt = gs.node_tree
    gnt.nodes.clear()
    em = gnt.nodes.new("ShaderNodeEmission")
    em.location = (-200, 0)
    em.inputs["Color"].default_value = (0.0, 1.0, 0.0, 1.0)
    em.inputs["Strength"].default_value = 1.0
    gout = gnt.nodes.new("ShaderNodeOutputMaterial")
    gout.location = (80, 0)
    gnt.links.new(em.outputs[0], gout.inputs["Surface"])
    bd_mesh.materials.append(gs)

    # World is the same pure green so no camera ray can ever miss the backdrop.
    w, wnt = new_world("W_FG_Green")
    bg = wnt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.0, 1.0, 0.0, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    wo = wnt.nodes.new("ShaderNodeOutputWorld")
    wnt.links.new(bg.outputs[0], wo.inputs["Surface"])
    sc.world = w

    # Suzanne — the real Blender monkey head, smooth shaded, coral satin.
    bpy.context.window.scene = sc
    bpy.ops.mesh.primitive_monkey_add(size=2.0, enter_editmode=False, align="WORLD",
                                      location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0))
    suz = bpy.context.active_object
    suz.name = "Suzanne"
    suz.data.name = "Suzanne_Mesh"
    for c in list(suz.users_collection):
        c.objects.unlink(suz)
    col.objects.link(suz)
    suz.data.polygons.foreach_set("use_smooth", [True] * len(suz.data.polygons))
    suz.data.update()
    # Classic smooth Suzanne: Catmull-Clark subdivide the real monkey cage (base 507 verts / 500 faces kept intact).
    sub = suz.modifiers.new("Subdivision_Smooth", "SUBSURF")
    sub.subdivision_type = "CATMULL_CLARK"
    sub.levels = 2
    sub.render_levels = 2
    sub.uv_smooth = "PRESERVE_BOUNDARIES"
    suz.pass_index = SUZANNE_INDEX
    suz["pass_index_role"] = "object-index matte for the rim glow (IndexOB pass -> ID Mask index 7)"
    mat, nt, bsdf = principled("M_Suzanne_Coral_Satin")
    bsdf.inputs["Base Color"].default_value = rgba_hex("#DD4527")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.40
    bsdf.inputs["IOR"].default_value = 1.46
    for ident, val in (("Coat Weight", 0.18), ("Coat Roughness", 0.16), ("Specular IOR Level", 0.5)):
        if ident in bsdf.inputs:
            bsdf.inputs[ident].default_value = val
    suz.data.materials.append(mat)

    # 360-degree linear yaw over the 48 frames; key 49 repeats key 1 so the shot loops.
    suz.rotation_mode = "XYZ"
    suz.rotation_euler = (0.0, 0.0, FG_YAW_START)
    for frame, yaw in ((F0, FG_YAW_START), (F1 + 1, FG_YAW_START + 2.0 * math.pi)):
        suz.rotation_euler[2] = yaw
        suz.keyframe_insert("rotation_euler", index=2, frame=frame)
    act = suz.animation_data.action
    act.name = "Suzanne_Yaw_360"
    for fc in iter_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.extrapolation = "LINEAR"

    # 3-point studio rig plus a warm kicker on the opposite edge.
    for name, loc, power, hexcol, sx, sy in FG_LIGHTS:
        add_area_light(name, col, loc, (0.0, 0.0, 0.0), power, hexcol, sx, "RECTANGLE", sy)

    cam = new_camera("Cam_FG", col, 50.0, FG_CAM_LOC, FG_CAM_TARGET, clip_start=0.1, clip_end=120.0)
    sc.camera = cam
    vl = sc.view_layers[0]
    vl.name = "ViewLayer"
    vl.use_pass_object_index = True
    vl.use_pass_z = False
    return sc


def iter_fcurves(action):
    """Yield F-curves of an action for both legacy and 5.x layered/slot actions."""
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        for fc in action.fcurves:
            yield fc
        return
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                for fc in bag.fcurves:
                    yield fc


# --------------------------------------------------------------------------- Scene_BG
SUN_AZIMUTH_DEG, SUN_ELEV_DEG = -31.0, 6.8
BG_CAM_A = {"frame": 1, "loc": (-0.15, -48.0, 3.62), "target": (-0.55, 120.0, 12.55)}
BG_CAM_B = {"frame": 48, "loc": (0.95, -43.4, 3.30), "target": (0.45, 116.0, 12.05)}
BG_CAM_LENS = 40.0
MESA_HAZE = 0.24


def sun_dir():
    az, el = SUN_AZIMUTH_DEG * DEG, SUN_ELEV_DEG * DEG
    return Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))


# ---- deterministic numpy value noise (no RNG state, identical on every run) ----
def _hash2(ix, iy, seed):
    n = (ix.astype(np.int64) * np.int64(374761393) + iy.astype(np.int64) * np.int64(668265263)
         + np.int64(seed) * np.int64(1442695041)) & np.int64(0xFFFFFFFF)
    n = ((n ^ (n >> np.int64(13))) * np.int64(1274126177)) & np.int64(0xFFFFFFFF)
    n = n ^ (n >> np.int64(16))
    return (n & np.int64(0xFFFFFF)).astype(np.float64) / float(0xFFFFFF)


def vnoise(x, y, seed=0):
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    ix, iy = ix.astype(np.int64), iy.astype(np.int64)
    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    uy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return (a * (1 - ux) + b * ux) * (1 - uy) + (c * (1 - ux) + d * ux) * uy


def fbm(x, y, seed=0, octaves=4, gain=0.5, lac=2.03):
    total = np.zeros_like(x, dtype=np.float64)
    amp, norm, fx, fy = 1.0, 0.0, x.copy(), y.copy()
    for o in range(octaves):
        total += amp * (vnoise(fx, fy, seed + o * 131) * 2.0 - 1.0)
        norm += amp
        amp *= gain
        fx = fx * lac + 13.7
        fy = fy * lac + 5.1
    return total / norm


def dune_height(x, y, h_ref):
    """Seeded transverse dune field, shifted so the camera corridors sit at z ~ 0."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    wx = x + 42.0 * fbm(x / 190.0, y / 190.0, seed=3, octaves=2)
    wy = y + 34.0 * fbm(x / 175.0 + 5.2, y / 175.0 + 1.3, seed=5, octaves=2)
    u = wx / 112.0 + 0.22 * fbm(wx / 300.0, wy / 300.0, seed=7, octaves=2)
    v = wy / 88.0
    ridge = 1.0 - np.abs(fbm(u, v, seed=11, octaves=3, gain=0.46))
    ridge = np.clip(ridge, 0.0, 1.0) ** 1.55
    # asymmetric dune profile: gentler windward (camera side), steeper slip face
    base = 15.5 * ridge
    swell = 4.2 * fbm(x / 58.0, y / 50.0, seed=19, octaves=3)
    detail = 0.55 * fbm(x / 11.5, y / 10.5, seed=23, octaves=3) + 0.14 * fbm(x / 3.4, y / 3.4, seed=29, octaves=2)
    return base + swell + detail - h_ref


def terrain_corridor_ref():
    """Average terrain height along the camera corridor (y -52..-40, x -1..2)."""
    xs = np.linspace(-1.5, 2.0, 9)
    ys = np.linspace(-53.0, -39.0, 15)
    gx, gy = np.meshgrid(xs, ys)
    return float(np.mean(dune_height(gx.ravel(), gy.ravel(), 0.0)))


def build_dunes(collection, mat):
    h_ref = terrain_corridor_ref()
    nx, ny = 337, 301
    xs = np.linspace(-440.0, 440.0, nx)
    ys = np.linspace(-90.0, 860.0, ny)
    gx, gy = np.meshgrid(xs, ys)
    gz = dune_height(gx.ravel(), gy.ravel(), h_ref)
    verts = np.stack([gx.ravel(), gy.ravel(), gz], axis=1).astype(np.float32)
    n = nx * ny
    j, i = np.meshgrid(np.arange(ny - 1), np.arange(nx - 1), indexing="ij")
    v0 = (j * nx + i).ravel()
    quads = np.stack([v0, v0 + 1, v0 + nx + 1, v0 + nx], axis=1).astype(np.int32)
    nf = len(quads)
    me = bpy.data.meshes.new("Dune_Field_Mesh")
    me.vertices.add(n)
    me.vertices.foreach_set("co", verts.ravel())
    me.loops.add(nf * 4)
    me.loops.foreach_set("vertex_index", quads.ravel())
    me.polygons.add(nf)
    me.polygons.foreach_set("loop_start", np.arange(nf, dtype=np.int32) * 4)
    me.polygons.foreach_set("loop_total", np.full(nf, 4, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(nf, dtype=bool))
    me.update(calc_edges=True)
    me.validate()
    obj = bpy.data.objects.new("Dune_Field", me)
    collection.objects.link(obj)
    me.materials.append(mat)
    stats = {"h_ref_m": h_ref, "min_z_m": float(gz.min()), "max_z_m": float(gz.max()),
             "verts": int(n), "quads": int(nf), "x_range": [xs[0], xs[-1]], "y_range": [ys[0], ys[-1]]}
    return obj, stats


def sand_material():
    mat, nt, bsdf = principled("M_Dune_Sand")
    L = nt.links
    bsdf.inputs["Roughness"].default_value = 0.82
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.35
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-1500, 100)
    # large warm/cool sand value drift
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.location = (-1250, 260)
    n1.noise_dimensions = "3D"
    set_in(n1, "Scale", 0.021)
    set_in(n1, "Detail", 4.0)
    set_in(n1, "Roughness", 0.55)
    n1.inputs["Distortion"].default_value = 0.35
    L.new(geo.outputs["Position"], n1.inputs["Vector"])
    ramp1 = nt.nodes.new("ShaderNodeValToRGB")
    ramp1.location = (-1000, 300)
    ramp1.label = "Sand drift"
    e = ramp1.color_ramp.elements
    e[0].position, e[0].color = 0.30, rgba_hex("#B8663F")
    e[1].position, e[1].color = 0.70, rgba_hex("#F3C68C")
    mid = ramp1.color_ramp.elements.new(0.50)
    mid.color = rgba_hex("#DE9B60")
    L.new(n1.outputs["Fac"], ramp1.inputs["Fac"])
    # slope highlight: flat crests bleached by the low sun
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1250, -80)
    L.new(geo.outputs["Normal"], sep.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-1000, -80)
    mr.inputs["From Min"].default_value = 0.90
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    L.new(sep.outputs["Z"], mr.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    mix.location = (-650, 200)
    set_in(mix, "Factor_Float", 0.55)
    L.new(ramp1.outputs["Color"], set_in(mix, "A_Color", (0.5, 0.5, 0.5, 1)))
    set_in(mix, "B_Color", rgba_hex("#F8D3A2"))
    L.new(mr.outputs["Result"], set_in(mix, "Factor_Float", 0.55))
    L.new(out_sock(mix, "Result_Color"), bsdf.inputs["Base Color"])
    # wind ripples + grain as bump
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-1250, -420)
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    set_in(wave, "Scale", 0.11)
    set_in(wave, "Distortion", 7.0)
    set_in(wave, "Detail", 2.0)
    set_in(wave, "Detail Scale", 0.6)
    L.new(geo.outputs["Position"], wave.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-650, -420)
    set_in(bump, "Strength", 0.35)
    set_in(bump, "Distance", 0.16)
    L.new(wave.outputs["Fac"], set_in(bump, "Height", 0.5))
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.location = (-1250, -700)
    set_in(n2, "Scale", 0.9)
    set_in(n2, "Detail", 3.0)
    L.new(geo.outputs["Position"], n2.inputs["Vector"])
    bump2 = nt.nodes.new("ShaderNodeBump")
    bump2.location = (-420, -600)
    set_in(bump2, "Strength", 0.22)
    set_in(bump2, "Distance", 0.05)
    L.new(n2.outputs["Fac"], set_in(bump2, "Height", 0.5))
    L.new(bump.outputs["Normal"], bump2.inputs["Normal"])
    L.new(bump2.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def mesa_material():
    mat, nt, bsdf = principled("M_Mesa_Sandstone")
    L = nt.links
    bsdf.inputs["Roughness"].default_value = 0.9
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.25
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1000, 100)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-800, 100)
    L.new(tc.outputs["Generated"], sep.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-560, 100)
    ramp.label = "Sandstone strata"
    r = ramp.color_ramp.elements
    r[0].position, r[0].color = 0.0, rgba_hex("#9C4A3C")
    r[1].position, r[1].color = 1.0, rgba_hex("#ECC092")
    for pos, hexcol in ((0.14, "#B85A3E"), (0.40, "#D27A4E"), (0.58, "#BC6444"), (0.80, "#E09A66")):
        el = ramp.color_ramp.elements.new(pos)
        el.color = rgba_hex(hexcol)
    L.new(sep.outputs["Z"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    # horizontal strata noise
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-800, -260)
    wave.wave_type = "BANDS"
    wave.bands_direction = "Z"
    set_in(wave, "Scale", 7.0)
    set_in(wave, "Distortion", 3.5)
    set_in(wave, "Detail", 2.0)
    L.new(tc.outputs["Generated"], wave.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-300, -220)
    set_in(bump, "Strength", 0.45)
    set_in(bump, "Distance", 0.08)
    L.new(wave.outputs["Fac"], set_in(bump, "Height", 0.5))
    L.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    # faint dusty atmospheric in-scatter so the far buttes sit back in the haze
    haze = nt.nodes.new("ShaderNodeEmission")
    haze.location = (260, -260)
    haze.label = "Atmospheric haze"
    haze.inputs["Color"].default_value = rgba_hex("#D98E7A")
    haze.inputs["Strength"].default_value = 0.62
    mixs = nt.nodes.new("ShaderNodeMixShader")
    mixs.location = (420, -120)
    mixs.inputs[0].default_value = MESA_HAZE
    L.new(bsdf.outputs[0], mixs.inputs[1])
    L.new(haze.outputs[0], mixs.inputs[2])
    out = [n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"][0]
    nt.links.new(mixs.outputs[0], out.inputs["Surface"])
    return mat


def build_mesa(name, collection, mat, x, y, radius, height, seed, sides, base_z):
    rng = np.random.default_rng(seed)
    profile = [(0.00, 1.58), (0.05, 1.38), (0.12, 1.13), (0.18, 1.00), (0.50, 0.975), (0.78, 0.945),
               (0.92, 0.91), (0.975, 0.84), (1.00, 0.74)]
    ang = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False) + rng.uniform(-0.10, 0.10, sides)
    radial = 1.0 + rng.uniform(-0.12, 0.12, sides)
    radial *= 1.0 + 0.14 * np.sin(ang * 2.0 + rng.uniform(0.0, 6.28)) + 0.07 * np.sin(ang * 3.0 + rng.uniform(0.0, 6.28))
    lean_x, lean_y = rng.uniform(-0.09, 0.09), rng.uniform(-0.09, 0.09)
    verts, faces = [], []
    ring_idx = []
    for k, (t, rad) in enumerate(profile):
        idx = []
        jitter = rng.uniform(-0.045, 0.045, sides)
        for s in range(sides):
            rr = rad * (radial[s] + jitter[s])
            vx = rr * math.cos(ang[s]) + lean_x * t
            vy = rr * math.sin(ang[s]) + lean_y * t
            vz = t + (rng.uniform(-0.02, 0.02) if 0 < t < 0.99 else 0.0)
            idx.append(len(verts))
            verts.append((vx, vy, vz))
        ring_idx.append(idx)
    for a, b in zip(ring_idx[:-1], ring_idx[1:]):
        for s in range(sides):
            s2 = (s + 1) % sides
            faces.append((a[s], a[s2], b[s2], b[s]))
    top_idx = ring_idx[-1]
    # slightly domed cap: fan to a raised centre
    cap_h = 1.0 + rng.uniform(0.006, 0.018)
    centre = len(verts)
    verts.append((lean_x + rng.uniform(-0.1, 0.1), lean_y + rng.uniform(-0.1, 0.1), cap_h))
    for s in range(sides):
        faces.append((top_idx[s], top_idx[(s + 1) % sides], centre))
    me = bpy.data.meshes.new(name + "_Mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    me.validate()
    obj = bpy.data.objects.new(name, me)
    obj.location = (x, y, base_z)
    obj.scale = (radius, radius, height)
    me.materials.append(mat)
    collection.objects.link(obj)
    return obj


MESAS = [
    # name, x, y, radius, height, seed, sides
    ("Mesa_West_A", -168.0, 330.0, 27.0, 41.0, 101, 15),
    ("Mesa_West_B", -200.0, 360.0, 15.0, 28.0, 102, 11),
    ("Mesa_West_C", -252.0, 440.0, 25.0, 25.0, 103, 12),
    ("Mesa_East_A", 152.0, 402.0, 31.0, 45.0, 104, 16),
    ("Mesa_East_B", 199.0, 438.0, 20.0, 33.0, 105, 12),
    ("Mesa_East_C", 104.0, 560.0, 34.0, 37.0, 106, 14),
    ("Mesa_Far_Centre", -58.0, 620.0, 20.0, 18.0, 107, 10),
    ("Mesa_Far_East", 304.0, 312.0, 22.0, 25.0, 108, 12),
]


def build_bg_scene(sc, samples):
    sc.name = "Scene_BG"
    base_render_settings(sc, samples)
    col = bpy.data.collections.new("BG_Plate")
    sc.collection.children.link(col)
    sun = sun_dir()

    # ---- sky world: elevation gradient + low warm sun glow and disc
    w, nt = new_world("W_BG_DesertSky")
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    tc.location = (-1500, 100)
    nrm = N.new("ShaderNodeVectorMath")
    nrm.operation = "NORMALIZE"
    nrm.location = (-1300, 100)
    L.new(tc.outputs["Generated"], nrm.inputs[0])
    sep = N.new("ShaderNodeSeparateXYZ")
    sep.location = (-1100, 180)
    L.new(nrm.outputs["Vector"], sep.inputs["Vector"])
    mr = N.new("ShaderNodeMapRange")
    mr.location = (-900, 180)
    mr.clamp = True
    mr.inputs["From Min"].default_value = -0.02
    mr.inputs["From Max"].default_value = 0.72
    L.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.location = (-680, 180)
    ramp.label = "Sky by elevation"
    ramp.color_ramp.interpolation = "EASE"
    stops = [(0.0, "#FFD79C"), (0.045, "#F6B99B"), (0.115, "#8CCEDD"), (0.27, "#3E97CF"),
             (0.52, "#1E60A8"), (0.80, "#123C7E"), (1.0, "#0B2358")]
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = stops[0][0], rgba_hex(stops[0][1])
    e[1].position, e[1].color = stops[-1][0], rgba_hex(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = ramp.color_ramp.elements.new(pos)
        el.color = rgba_hex(hx)
    L.new(mr.outputs["Result"], ramp.inputs["Fac"])

    # sun terms: wide warm scattering halo, tight glow, hard disc
    dot = N.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.location = (-1100, -180)
    L.new(nrm.outputs["Vector"], dot.inputs[0])
    dot.inputs[1].default_value = (sun.x, sun.y, sun.z)
    clampd = N.new("ShaderNodeMath")
    clampd.operation = "MAXIMUM"
    clampd.use_clamp = True
    clampd.location = (-900, -180)
    clampd.inputs[1].default_value = 0.0
    L.new(dot.outputs["Value"], clampd.inputs[0])

    def power_scale(name, power, scale, loc):
        pw = N.new("ShaderNodeMath")
        pw.operation = "POWER"
        pw.location = loc
        pw.inputs[1].default_value = power
        L.new(clampd.outputs[0], pw.inputs[0])
        ml = N.new("ShaderNodeMath")
        ml.operation = "MULTIPLY"
        ml.location = (loc[0] + 170, loc[1])
        ml.inputs[1].default_value = scale
        L.new(pw.outputs[0], ml.inputs[0])
        return ml

    wide = power_scale("SunWide", 16.0, 0.30, (-700, -160))
    tight = power_scale("SunTight", 220.0, 1.5, (-700, -380))
    # disc: smooth band of the dot product around cos(angular radius)
    r_outer, r_inner = math.cos(1.0 * DEG), math.cos(0.76 * DEG)
    disc = N.new("ShaderNodeMapRange")
    disc.location = (-700, -620)
    disc.clamp = True
    disc.interpolation_type = "SMOOTHSTEP"
    disc.inputs["From Min"].default_value = r_outer
    disc.inputs["From Max"].default_value = r_inner
    disc.inputs["To Min"].default_value = 0.0
    disc.inputs["To Max"].default_value = 9.0
    L.new(dot.outputs["Value"], disc.inputs["Value"])

    def tinted(name, factor_socket, color, loc):
        vm = N.new("ShaderNodeVectorMath")
        vm.operation = "SCALE"
        vm.label = name
        vm.location = loc
        vm.inputs[0].default_value = color
        L.new(factor_socket, vm.inputs["Scale"])
        return vm

    g_wide = tinted("Glow_Wide", wide.outputs[0], (1.0, 0.47, 0.20), (-330, -160))
    g_tight = tinted("Glow_Tight", tight.outputs[0], (1.0, 0.72, 0.42), (-330, -380))
    g_disc = tinted("Sun_Disc", disc.outputs["Result"], (1.0, 0.90, 0.72), (-330, -620))

    def add_colors(name, a_socket, b_socket, loc, label):
        m = N.new("ShaderNodeMix")
        m.name = name
        m.data_type = "RGBA"
        m.blend_type = "ADD"
        m.label = label
        m.location = loc
        set_in(m, "Factor_Float", 1.0)
        L.new(a_socket, set_in(m, "A_Color", (0, 0, 0, 1)))
        L.new(b_socket, set_in(m, "B_Color", (0, 0, 0, 1)))
        return m

    add1 = add_colors("Sky_WideGlow", ramp.outputs["Color"], g_wide.outputs["Vector"], (-120, 120), "+ wide glow")
    add2 = add_colors("Sky_TightGlow", out_sock(add1, "Result_Color"), g_tight.outputs["Vector"], (60, 60), "+ tight glow")
    add3 = add_colors("Sky_SunDisc", out_sock(add2, "Result_Color"), g_disc.outputs["Vector"], (240, 60), "+ sun disc")
    wbg = N.new("ShaderNodeBackground")
    wbg.location = (440, 60)
    L.new(out_sock(add3, "Result_Color"), wbg.inputs["Color"])
    wbg.inputs["Strength"].default_value = 1.0
    wo = N.new("ShaderNodeOutputWorld")
    wo.location = (640, 60)
    L.new(wbg.outputs[0], wo.inputs["Surface"])
    sc.world = w

    # ---- sun lamp aligned with the sky's sun direction
    sdata = bpy.data.lights.new("Sun_BG", type="SUN")
    sdata.energy = 5.2
    sdata.color = hexlin("#FFB77A")
    sdata.angle = 1.6 * DEG
    sun_obj = bpy.data.objects.new("Sun_BG", sdata)
    sun_obj.location = (-120.0, 240.0, 70.0)
    sun_obj.rotation_euler = (-sun).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(sun_obj)

    # ---- dunes + mesas
    dunes_obj, dune_stats = build_dunes(col, sand_material())
    mm = mesa_material()
    mesas = []
    for name, x, y, radius, height, seed, sides in MESAS:
        base_z = float(dune_height(np.array([x]), np.array([y]), terrain_corridor_ref())[0]) - 2.5
        ob = build_mesa(name, col, mm, x, y, radius, height, seed, sides, base_z)
        mesas.append({"name": name, "x": x, "y": y, "radius_m": radius, "height_m": height, "base_z_m": round(base_z, 3)})

    # ---- camera with a slow linear push-in + pan across the 48 frames
    cam = new_camera("Cam_BG", col, BG_CAM_LENS, BG_CAM_A["loc"], BG_CAM_A["target"], clip_start=0.5, clip_end=2500.0)
    cam.rotation_mode = "XYZ"
    for key in (BG_CAM_A, BG_CAM_B):
        cam.location = key["loc"]
        aim(cam, key["target"])
        cam.keyframe_insert("location", frame=key["frame"])
        cam.keyframe_insert("rotation_euler", frame=key["frame"])
    act = cam.animation_data.action
    act.name = "Cam_BG_Drift"
    for fc in iter_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    cam.location = BG_CAM_A["loc"]
    aim(cam, BG_CAM_A["target"])
    sc.camera = cam
    sc.view_layers[0].name = "ViewLayer"
    sc["dune_stats"] = json.dumps(dune_stats)
    return sc, {"dunes": dune_stats, "mesas": mesas, "sun_dir": [round(v, 6) for v in sun]}
# Node tuning (pixel sizes are for the 1920 x 1080 composite; `px` only scales for preview builds).
KEY = dict(pre_blur=0, balance=0.5, black=0.0, white=0.75, edge_size=2, tolerance=0.08,
           garbage=0.0, core=0.0, post_blur=0, dilate=0, feather=0, falloff="Smooth",
           despill_strength=0.0, despill_balance=0.5)  # Keying's own despill is not used; see Despill (Color Spill)
SPILL = dict(factor=1.0, spill_channel="G", limit_method="Average", limit_strength=1.0)
FG_GRADE = dict(lift=(1.02, 1.00, 1.03), gamma=(1.00, 1.00, 1.00), gain=(1.06, 1.00, 0.94))
COMP_GRADE = dict(lift=(0.985, 0.995, 1.03), gamma=(1.0, 1.0, 1.0), gain=(1.03, 1.0, 0.975))
GLOW = dict(outer_dilate=10, outer_blur=16.0, outer_gain=0.13, outer_color="#3FD2FF",
            inner_erode=6, inner_blur=6.0, inner_gain=0.15, inner_color="#FFBE78")

def build_compositor(comp, fg, bg, px=1.0):
    """Compositor node group (26 nodes).

    Keying keys the pure-green backdrop and gives the key matte, but on its own it eats clipped
    specular highlights on Suzanne (both warm and cyan, where G saturates). The object-index mask
    therefore doubles as a core/holdout matte: Matte_Holdout = max(Keying.Matte, ID_Mask). The RGB
    path is the raw plate -> Despill (Color Spill) -> Grade_FG -> Set Alpha (Replace Alpha with
    Matte_Holdout) -> Alpha Over (straight alpha on). The same ID mask drives the rim glow.
    """
    tree = bpy.data.node_groups.new("Comp_TwoLayer_Key", "CompositorNodeTree")
    tree.description = "Two-layer green-screen comp: FG -> key + ID holdout -> despill -> grade -> over graded BG; object-index mask -> rim glow"
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    N, L = tree.nodes, tree.links

    def add(idname, name, label=None, loc=(0, 0)):
        n = N.new(idname)
        n.name = name
        n.label = label or name
        n.location = loc
        return n

    # ---- sources
    rl_fg = add("CompositorNodeRLayers", "RL_FG_Plate", "Render Layers — Scene_FG", (-1400, 260))
    rl_fg.scene = fg
    rl_fg.layer = fg.view_layers[0].name
    rl_bg = add("CompositorNodeRLayers", "RL_BG_Plate", "Render Layers — Scene_BG", (-1400, -340))
    rl_bg.scene = bg
    rl_bg.layer = bg.view_layers[0].name

    # ---- 1. key out pure green
    key = add("CompositorNodeKeying", "Key_Green", "Keying — pure green (0,1,0)", (-1080, 300))
    set_in(key, "Key Color", (0.0, 1.0, 0.0, 1.0))
    set_in(key, "Preprocess Blur Size", int(KEY["pre_blur"]))
    set_in(key, "Key Balance", KEY["balance"])
    set_in(key, "Black Level", KEY["black"])
    set_in(key, "White Level", KEY["white"])
    set_in(key, "Edge Search Size", int(KEY["edge_size"]))
    set_in(key, "Edge Tolerance", KEY["tolerance"])
    set_in(key, "Garbage Matte", KEY["garbage"])
    set_in(key, "Core Matte", KEY["core"])
    set_in(key, "Postprocess Blur Size", int(KEY["post_blur"]))
    set_in(key, "Postprocess Dilate Size", int(KEY["dilate"]))
    set_in(key, "Postprocess Feather Size", int(KEY["feather"]))
    set_in(key, "Feather Falloff", KEY["falloff"])
    set_in(key, "Despill Strength", KEY["despill_strength"])
    set_in(key, "Despill Balance", KEY["despill_balance"])
    L.new(out_sock(rl_fg, "Image"), set_in(key, "Image", (0, 0, 0, 1)))

    # ---- 2. object-index matte isolating Suzanne (drives both the holdout and the rim glow)
    idmask = add("CompositorNodeIDMask", "ID_Mask_Suzanne", "ID Mask — Suzanne (index 7)", (-1080, -120))
    L.new(out_sock(rl_fg, "Object Index"), idmask.inputs[0])
    idmask.inputs[1].default_value = SUZANNE_INDEX
    idmask.inputs[2].default_value = True

    # ---- 3. final keyed matte = keyer matte held open inside Suzanne by the object-index mask
    holdout = add("ShaderNodeMath", "Matte_Holdout", "Matte — max(Keying.Matte, ID mask) holdout", (-760, 120))
    holdout.operation = "MAXIMUM"
    holdout.use_clamp = True
    L.new(out_sock(key, "Matte"), holdout.inputs[0])
    L.new(idmask.outputs[0], holdout.inputs[1])

    # ---- 4. dedicated despill on the raw keyed-out plate (Blender 5.3 has no CompositorNodeDespill;
    #         CompositorNodeColorSpill is the despill node). Keeping the raw RGB means clipped
    #         highlights survive; Keying's own Image output zeroes the pixels it keys out.
    spill = add("CompositorNodeColorSpill", "Despill", "Despill — Color Spill (G -> avg(R,B))", (-1080, 600))
    set_in(spill, "Fac", SPILL["factor"])
    set_in(spill, "Spill Channel", SPILL["spill_channel"])
    set_in(spill, "Limit Method", SPILL["limit_method"])
    set_in(spill, "Limit Strength", SPILL["limit_strength"])
    L.new(out_sock(rl_fg, "Image"), set_in(spill, "Image", (0, 0, 0, 1)))

    # ---- 5. colour-balance grade on the despilled foreground
    grade_fg = add("CompositorNodeColorBalance", "Grade_FG", "Color Balance — keyed FG match", (-780, 600))
    set_in(grade_fg, "Type", "Lift/Gamma/Gain")
    set_in(grade_fg, "Color Lift", (*FG_GRADE["lift"], 1.0))
    set_in(grade_fg, "Color Gamma", (*FG_GRADE["gamma"], 1.0))
    set_in(grade_fg, "Color Gain", (*FG_GRADE["gain"], 1.0))
    L.new(out_sock(spill, "Image"), set_in(grade_fg, "Image", (0, 0, 0, 1)))

    # ---- 6. put the held-out key matte onto the graded RGB (straight RGBA)
    setalpha = add("CompositorNodeSetAlpha", "Set_Alpha_Keyed", "Set Alpha — keyed matte onto RGBA", (-480, 420))
    set_in(setalpha, "Type", "Replace Alpha")
    L.new(out_sock(grade_fg, "Image"), set_in(setalpha, "Image", (0, 0, 0, 1)))
    L.new(holdout.outputs[0], set_in(setalpha, "Alpha", 1.0))

    # ---- 7. keyed / graded FG over the BG render (Set Alpha supplies straight RGBA -> Straight Alpha on)
    over = add("CompositorNodeAlphaOver", "Alpha_Over_Comp", "Alpha Over — FG over BG", (-200, 120))
    set_in(over, "Fac", 1.0)
    set_in(over, "Type", "Over")
    set_in(over, "Straight Alpha", True)
    L.new(out_sock(rl_bg, "Image"), set_in(over, "Background", (0, 0, 0, 1)))
    L.new(out_sock(setalpha, "Image"), set_in(over, "Foreground", (0, 0, 0, 1)))

    def math(name, op, loc, clamp=False):
        n = add("ShaderNodeMath", name, name, loc)
        n.operation = op
        n.use_clamp = clamp
        return n

    def mix_color(name, blend, loc, fac=1.0):
        n = add("ShaderNodeMix", name, name, loc)
        n.data_type = "RGBA"
        n.blend_type = blend
        n.clamp_factor = True
        n.clamp_result = False
        set_in(n, "Factor_Float", fac)
        return n

    # ---- 8. mask-driven rim glow. Outer halo band: dilate(mask) - mask -> blur -> gain -> cyan
    dil = add("CompositorNodeDilateErode", "Dilate_Outer", "Dilate/Erode — grow mask", (-820, -220))
    L.new(idmask.outputs[0], dil.inputs[0])
    dil.inputs[1].default_value = int(round(GLOW["outer_dilate"] * px))
    dil.inputs[2].default_value = "Steps"
    band_o = math("Band_Outer", "SUBTRACT", (-600, -220), clamp=True)
    L.new(dil.outputs[0], band_o.inputs[0])
    L.new(idmask.outputs[0], band_o.inputs[1])
    blur_o = add("CompositorNodeBlur", "Blur_Outer", "Blur — soften outer band", (-400, -220))
    blur_o.inputs["Type"].default_value = "Gaussian"
    blur_o.inputs["Size"].default_value = (GLOW["outer_blur"] * px, GLOW["outer_blur"] * px)
    blur_o.inputs["Extend Bounds"].default_value = False
    blur_o.inputs["Separable"].default_value = True
    L.new(band_o.outputs[0], blur_o.inputs["Image"])
    gain_o = math("Gain_Outer", "MULTIPLY", (-180, -220))
    gain_o.inputs[1].default_value = GLOW["outer_gain"]
    L.new(blur_o.outputs["Image"], gain_o.inputs[0])
    col_o = add("CompositorNodeRGB", "Rim_Color_Outer", "Rim colour — cyan halo", (-180, -380))
    col_o.outputs[0].default_value = rgba_hex(GLOW["outer_color"])
    tint_o = mix_color("Tint_Outer", "MULTIPLY", (40, -240))
    L.new(gain_o.outputs[0], set_in(tint_o, "A_Color", (0, 0, 0, 1)))
    L.new(col_o.outputs[0], set_in(tint_o, "B_Color", (1, 1, 1, 1)))

    # Inner rim band: mask - erode(mask) -> blur -> gain -> warm gold
    ero = add("CompositorNodeDilateErode", "Erode_Inner", "Dilate/Erode — shrink mask", (-820, -500))
    L.new(idmask.outputs[0], ero.inputs[0])
    ero.inputs[1].default_value = -int(round(GLOW["inner_erode"] * px))
    ero.inputs[2].default_value = "Steps"
    band_i = math("Band_Inner", "SUBTRACT", (-600, -500), clamp=True)
    L.new(idmask.outputs[0], band_i.inputs[0])
    L.new(ero.outputs[0], band_i.inputs[1])
    blur_i = add("CompositorNodeBlur", "Blur_Inner", "Blur — soften inner rim", (-400, -500))
    blur_i.inputs["Type"].default_value = "Gaussian"
    blur_i.inputs["Size"].default_value = (GLOW["inner_blur"] * px, GLOW["inner_blur"] * px)
    blur_i.inputs["Extend Bounds"].default_value = False
    blur_i.inputs["Separable"].default_value = True
    L.new(band_i.outputs[0], blur_i.inputs["Image"])
    gain_i = math("Gain_Inner", "MULTIPLY", (-180, -500))
    gain_i.inputs[1].default_value = GLOW["inner_gain"]
    L.new(blur_i.outputs["Image"], gain_i.inputs[0])
    col_i = add("CompositorNodeRGB", "Rim_Color_Inner", "Rim colour — warm gold", (-180, -660))
    col_i.outputs[0].default_value = rgba_hex(GLOW["inner_color"])
    tint_i = mix_color("Tint_Inner", "MULTIPLY", (40, -520))
    L.new(gain_i.outputs[0], set_in(tint_i, "A_Color", (0, 0, 0, 1)))
    L.new(col_i.outputs[0], set_in(tint_i, "B_Color", (1, 1, 1, 1)))

    # sum the two glow bands, add onto the composite (linear additive)
    glow_sum = mix_color("Glow_Sum", "ADD", (240, -400), fac=1.0)
    L.new(out_sock(tint_o, "Result_Color"), set_in(glow_sum, "A_Color", (0, 0, 0, 1)))
    L.new(out_sock(tint_i, "Result_Color"), set_in(glow_sum, "B_Color", (0, 0, 0, 1)))
    add_glow = mix_color("Add_RimGlow", "ADD", (460, -40), fac=1.0)
    L.new(out_sock(over, "Image"), set_in(add_glow, "A_Color", (0, 0, 0, 1)))
    L.new(out_sock(glow_sum, "Result_Color"), set_in(add_glow, "B_Color", (0, 0, 0, 1)))

    # ---- 9. final colour-balance grade of the whole comp
    grade_comp = add("CompositorNodeColorBalance", "Grade_Comp", "Color Balance — final grade", (680, -40))
    set_in(grade_comp, "Type", "Lift/Gamma/Gain")
    set_in(grade_comp, "Color Lift", (*COMP_GRADE["lift"], 1.0))
    set_in(grade_comp, "Color Gamma", (*COMP_GRADE["gamma"], 1.0))
    set_in(grade_comp, "Color Gain", (*COMP_GRADE["gain"], 1.0))
    L.new(out_sock(add_glow, "Result_Color"), set_in(grade_comp, "Image", (0, 0, 0, 1)))

    # ---- 10. outputs: composite (group output) + frame-24 matte file
    gout = add("NodeGroupOutput", "Composite_Out", "Composite — group output", (960, -40))
    L.new(out_sock(grade_comp, "Image"), gout.inputs[0])

    fout = add("CompositorNodeOutputFile", "Matte_Output", "File Output — frame-24 matte", (960, -240))
    fout.file_output_items.new("FLOAT", "Matte")
    L.new(holdout.outputs[0], fout.inputs[0])
    fout.directory = "//renders"
    fout.file_name = "matte_####"
    fout.format.media_type = "IMAGE"
    fout.format.file_format = "PNG"
    fout.format.color_mode = "BW"
    fout.format.color_depth = "8"
    fout.format.compression = 60
    fout.save_as_render = False
    fout.mute = True  # render_composite.py unmutes this only on the frame-24 pass

    comp.compositing_node_group = tree
    comp.render.use_compositing = True
    return tree


def node_table(tree):
    rows = []
    for n in tree.nodes:
        rows.append({"name": n.name, "label": n.label, "bl_idname": n.bl_idname, "type": n.type, "mute": bool(n.mute)})
    return rows


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    preview = "--preview" in argv
    out_path = os.path.join(ROOT, "scene.blend")
    if "--out" in argv:
        out_path = os.path.abspath(argv[argv.index("--out") + 1])
    res_pct = 50 if preview else 100
    px = 0.5 if preview else 1.0
    fg_samples = 64 if preview else 320
    bg_samples = 16 if preview else 40

    bpy.ops.wm.read_factory_settings(use_empty=True)
    fg = bpy.context.scene
    bg = bpy.data.scenes.new("Scene_BG")
    comp = bpy.data.scenes.new("Scene_Comp")

    build_fg_scene(fg, fg_samples)
    # FG renders without the denoiser: OIDN's border padding darkens the outer 2 px of a flat
    # emissive field, which would break the pure (0, 1, 0) plate corners. 320 raw samples on the
    # Metal GPU take ~2 s/frame and keep the emission exact and the shaded side of the head clean.
    fg.cycles.use_denoising = False
    bg_info = {}
    build_bg_scene(bg, bg_samples)
    bg_info = {"sun_dir": [round(v, 6) for v in sun_dir()], "dunes": json.loads(bg["dune_stats"])}

    # ---- Scene_Comp: compositing scene driving the two plate scenes
    comp.frame_start, comp.frame_end = F0, F1
    comp.render.engine = "CYCLES"
    comp.render.resolution_x, comp.render.resolution_y, comp.render.resolution_percentage = W, H, 100
    comp.render.fps, comp.render.fps_base = FPS, 1.0
    comp.render.pixel_aspect_x = comp.render.pixel_aspect_y = 1.0
    comp.render.film_transparent = False
    comp.render.dither_intensity = 0.0
    comp.render.use_sequencer = False
    comp.render.use_compositing = True
    comp.render.compositor_device = "GPU"
    comp.render.image_settings.media_type = "IMAGE"
    comp.render.image_settings.file_format = "PNG"
    comp.render.image_settings.color_mode = "RGB"
    comp.render.image_settings.color_depth = "8"
    comp.render.image_settings.compression = 45
    comp.render.filepath = "//renders/composite_####"
    comp.display_settings.display_device = "sRGB"
    comp.view_settings.view_transform = "Standard"
    comp.view_settings.look = "None"
    comp.view_settings.exposure = 0.0
    comp.view_settings.gamma = 1.0
    comp.cycles.device = "GPU"
    comp.cycles.samples = 4
    comp.cycles.use_denoising = False
    comp.cycles.use_adaptive_sampling = False
    comp.collection.children.link(bpy.data.collections.new("Comp_Scene"))
    tree = build_compositor(comp, fg, bg, px=px)

    if preview:
        for sc in (fg, bg, comp):
            sc.render.resolution_percentage = res_pct
        fg.cycles.samples = fg_samples
        bg.cycles.samples = bg_samples
        fg.cycles.use_denoising = False

    bpy.context.window.scene = comp
    comp.frame_set(24)

    report = {
        "blender_version": ".".join(str(v) for v in bpy.app.version),
        "preview": preview,
        "shot": {"width": W, "height": H, "fps": FPS, "frame_start": F0, "frame_end": F1, "frames": NFRAMES,
                 "measured_frame": 24},
        "output": {"mp4": "renders/composite_48f.mp4", "frame_24": "renders/composite_frame_24.png",
                   "matte_24": "renders/matte_frame_24.png", "fg_plate_24": "renders/plate_fg_frame_24.png",
                   "bg_plate_24": "renders/plate_bg_frame_24.png"},
        "scenes": {
            "Scene_FG": {"resolution": [W, H], "samples": fg_samples, "denoise": False, "camera": "Cam_FG", "lens_mm": 50.0,
                         "view_transform": "Standard", "look": "None", "backdrop": "Emission (0,1,0) x 1.0",
                         "suzanne_pass_index": SUZANNE_INDEX, "yaw_start_frame_1_deg": round(FG_YAW_START / DEG, 4),
                         "yaw_frame_24_deg": round((FG_YAW_START + 23 * 2 * math.pi / NFRAMES) / DEG, 4),
                         "yaw_per_frame_deg": 360.0 / NFRAMES,
                         "lights": [{"name": n, "loc": list(l), "power_w": p, "color": c, "size": [sx, sy]}
                                    for n, l, p, c, sx, sy in FG_LIGHTS]},
            "Scene_BG": {"resolution": [W, H], "samples": bg_samples, "denoise": True, "camera": "Cam_BG", "lens_mm": BG_CAM_LENS,
                         "view_transform": "Standard", **bg_info,
                         "camera_keys": [BG_CAM_A, BG_CAM_B]},
            "Scene_Comp": {"resolution": [W, H], "frame_start": F0, "frame_end": F1, "fps": FPS,
                           "compositing_node_group": tree.name, "use_compositing": True,
                           "compositor_device": comp.render.compositor_device,
                           "view_transform": "Standard"},
        },
        "compositor_parameters": {"keying": KEY, "colorspill": SPILL, "grade_fg": FG_GRADE,
                                  "matte_holdout": {"op": "MAXIMUM", "inputs": ["Key_Green.Matte", "ID_Mask_Suzanne.Alpha"]},
                                  "set_alpha": {"type": "Replace Alpha"},
                                  "alpha_over": {"factor": 1.0, "type": "Over", "straight_alpha": True},
                                  "id_mask": {"index": SUZANNE_INDEX, "anti_alias": True},
                                  "rim_glow": GLOW, "grade_comp": COMP_GRADE},
        "compositor_nodes": node_table(tree),
        "compositor_links": [{"from": [l.from_node.name, l.from_socket.name, l.from_socket.identifier],
                              "to": [l.to_node.name, l.to_socket.name, l.to_socket.identifier]} for l in tree.links],
    }
    bpy.ops.wm.save_as_mainfile(filepath=out_path)
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    if not preview:
        with open(os.path.join(ROOT, "assets", "build_report.json"), "w") as fh:
            json.dump(report, fh, indent=2)
    print("SAVED", out_path)
    print("COMP NODES", [(n["name"], n["bl_idname"]) for n in report["compositor_nodes"]])
    print("BG DUNES", bg["dune_stats"])


if __name__ == "__main__":
    main()
