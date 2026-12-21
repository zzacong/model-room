"""Plywood platform, dark night street set, practical lighting, camera, Cycles and compositor settings."""
from __future__ import annotations

import math
import os

import bpy
from mathutils import Euler, Vector

from santa_lib import (
    TAU, WireBuilder, Z0, ensure_collection, hexcol, lerp, make_box, make_curve_tube, make_ellipsoid,
    make_empty, make_loft, make_material, new_mesh, principled_of, _set,
)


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


# --------------------------------------------------------------------------- #
# platform
# --------------------------------------------------------------------------- #
def build_platform(mats: dict[str, bpy.types.Material], scene_coll: bpy.types.Collection) -> dict:
    coll = ensure_collection("Set_Platform", scene_coll)
    seam_mat = make_material("PLATFORM_SeamGrey", "#8e8c83", roughness=0.78)
    slab = make_box("Platform_Slab", (0.0, -0.005, Z0 * 0.5), (1.16, 0.82, Z0), mats["plywood"], coll, bevel=0.007)
    # A sheet seam and a dark wooden batten give the plywood its read from the camera.
    make_box("Platform_Seam_A", (-0.372, -0.005, Z0 + 0.0005), (0.0032, 0.808, 0.0012), seam_mat, coll)
    make_box("Platform_Seam_B", (0.388, -0.005, Z0 + 0.0005), (0.0032, 0.808, 0.0012), seam_mat, coll)
    make_box("Platform_Batten", (0.537, -0.005, Z0 + 0.0038), (0.022, 0.70, 0.008), mats["battens"], coll, bevel=0.002,
             rotation=(0, 0, math.radians(1.5)))
    # corner screws
    for sx in (-1, 1):
        for sy in (-0.355, 0.345):
            make_ellipsoid(f"Platform_Screw_{'L' if sx < 0 else 'R'}_{'F' if sy < 0 else 'B'}",
                           (sx * 0.545, sy, Z0 + 0.0008), (0.0075, 0.0075, 0.0022), mats["screw"], coll,
                           segments=16, rings=8)
    # a slightly recessed dark foot rail underneath makes the slab feel like a physical riser
    make_box("Platform_Underside", (0.0, -0.005, 0.004), (1.08, 0.74, 0.014), mats["battens"], coll, bevel=0.004)
    return {"collection": coll, "slab": slab}


# --------------------------------------------------------------------------- #
# street
# --------------------------------------------------------------------------- #
def _enhance_material(mats, name: str, rough_range=(0.4, 0.7), bump=0.3, color_scale=0.65):
    mat = mats[name]
    nt = mat.node_tree
    bsdf = principled_of(mat)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-720, 120)
    noise.inputs["Scale"].default_value = 9.0
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.62
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-500, 160)
    ramp.color_ramp.elements[0].position = 0.32
    ramp.color_ramp.elements[0].color = (rough_range[0], rough_range[0], rough_range[0], 1)
    ramp.color_ramp.elements[1].position = 0.70
    ramp.color_ramp.elements[1].color = (rough_range[1], rough_range[1], rough_range[1], 1)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (-280, 340)
    base = bsdf.inputs["Base Color"].default_value
    mix.inputs[0].default_value = 0.55
    mix.inputs[6].default_value = base
    ramp2 = nt.nodes.new("ShaderNodeValToRGB")
    ramp2.location = (-500, 380)
    ramp2.color_ramp.elements[0].position = 0.25
    ramp2.color_ramp.elements[0].color = (color_scale * 0.55, color_scale * 0.55, color_scale * 0.55, 1)
    ramp2.color_ramp.elements[1].position = 0.75
    ramp2.color_ramp.elements[1].color = (color_scale, color_scale, color_scale, 1)
    nt.links.new(noise.outputs["Fac"], ramp2.inputs["Fac"])
    nt.links.new(ramp2.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.location = (-280, -160)
    bmp.inputs["Strength"].default_value = bump
    bmp.inputs["Distance"].default_value = 0.04
    nt.links.new(noise.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])


def _column(name, x, y, radius, z0, z1, mat, coll):
    cols = 40
    rings = []
    for z, r in ((z0, radius * 1.03), (z0 + 0.05, radius), (lerp(z0, z1, 0.5), radius * 0.97), (z1 - 0.04, radius * 0.93), (z1, radius * 1.02)):
        ring = []
        for j in range(cols):
            th = TAU * j / cols
            rr = r * (1.0 + 0.028 * math.cos(12 * th))
            ring.append(Vector((x + rr * math.cos(th), y + rr * math.sin(th), z)))
        rings.append(ring)
    return make_loft(name, rings, mat, coll, cap_start=True, cap_end=True, uv_scale=(2, 2))


def build_street(mats: dict[str, bpy.types.Material], scene_coll: bpy.types.Collection) -> dict:
    coll = ensure_collection("Set_Street", scene_coll)
    _enhance_material(mats, "asphalt", rough_range=(0.34, 0.68), bump=0.38, color_scale=0.9)
    _enhance_material(mats, "stone", rough_range=(0.7, 0.9), bump=0.3, color_scale=0.85)
    _enhance_material(mats, "stone_trim", rough_range=(0.62, 0.86), bump=0.25, color_scale=0.9)

    # wet-ish dark asphalt
    ground = new_mesh("Street_Ground", [(-22, -14, 0), (22, -14, 0), (22, 22, 0), (-22, 22, 0)],
                      [(0, 1, 2, 3)], mats["asphalt"], coll, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)], smooth=False)

    # dark masonry arcade across the street
    make_box("Street_BuildingWall", (0.5, 9.25, 3.4), (19.0, 0.5, 6.8), mats["stone"], coll)
    make_box("Street_Entablature", (0.5, 8.72, 4.72), (19.0, 0.95, 0.42), mats["stone_trim"], coll)
    make_box("Street_CorniceUpper", (0.5, 8.86, 5.20), (19.0, 0.55, 0.20), mats["stone_trim"], coll)
    make_box("Street_Plinth", (0.5, 8.50, 0.085), (19.0, 1.3, 0.17), mats["stone_trim"], coll)
    for i, x in enumerate((-4.35, -3.20, -2.05, -0.90, 0.25, 1.40, 2.55, 3.70, 4.85, 6.0)):
        _column(f"Street_Column_{i+1:02d}", x, 8.48, 0.205, 0.17, 4.52, mats["stone_trim"], coll)
        make_box(f"Street_ColumnBase_{i+1:02d}", (x, 8.48, 0.27), (0.62, 0.62, 0.22), mats["stone_trim"], coll, bevel=0.025)
        make_box(f"Street_ColumnCapital_{i+1:02d}", (x, 8.48, 4.48), (0.66, 0.66, 0.22), mats["stone_trim"], coll, bevel=0.025)
    # a second, farther facade peeking through the gap on the right
    make_box("Street_FarFacade", (7.0, 13.5, 3.0), (8.0, 0.5, 6.0), mats["stone"], coll)

    # wrought-iron fence between columns
    wb = WireBuilder()
    for z in (0.34, 1.34):
        wb.add_polyline([(-5.4, 8.16, z), (6.3, 8.16, z)], radius=0.028, sides=6)
    x = -5.35
    k = 0
    while x < 6.25:
        wb.add_polyline([(x, 8.16, 0.18), (x, 8.16, 1.50)], radius=0.014, sides=5)
        if k % 2 == 0:
            # little arrow finial
            wb.add_polyline([(x, 8.16, 1.50), (x, 8.16, 1.58), (x, 8.16, 1.50)], radius=0.022, sides=4)
        x += 0.155
        k += 1
    wb.build("Street_IronFence", mats["iron"], coll)

    # main warm lamp post, behind-left of the figure
    pole_pts = [(-1.86, 6.42, 0.0), (-1.86, 6.42, 1.3), (-1.86, 6.42, 2.45)]
    make_curve_tube("Street_LampPost", pole_pts, 0.047, mats["iron"], coll, sides=10, segments_per_span=4)
    make_ellipsoid("Street_LampPostBase", (-1.86, 6.42, 0.17), (0.12, 0.12, 0.17), mats["iron"], coll, segments=20, rings=10)
    arm_pts = [(-1.86, 6.42, 2.38), (-1.83, 6.42, 2.62), (-1.62, 6.42, 2.76), (-1.36, 6.42, 2.62), (-1.19, 6.42, 2.30), (-1.16, 6.42, 1.94)]
    make_curve_tube("Street_LampArm", arm_pts, [0.042, 0.04, 0.036, 0.033, 0.03, 0.032], mats["iron"], coll, sides=9, segments_per_span=8)
    # lamp shade / cap
    cap_rings = []
    for z, r in ((1.93, 0.13), (1.88, 0.17), (1.83, 0.115), (1.81, 0.09)):
        cap_rings.append([Vector((-1.16 + r * math.cos(TAU * j / 24), 6.42 + r * math.sin(TAU * j / 24), z)) for j in range(24)])
    make_loft("Street_LampCap", cap_rings, mats["iron"], coll, cap_start=True, cap_end=True, uv_scale=(1, 1))
    globe = make_ellipsoid("Street_LampGlobe", (-1.16, 6.42, 1.74), (0.092, 0.092, 0.105), mats["lamp_globe"], coll, segments=28, rings=16)

    # distant warm lamp bokeh and small windows
    make_ellipsoid("Street_FarLamp_A", (-2.75, 10.2, 2.42), (0.060, 0.060, 0.060), mats["lamp_far"], coll, segments=20, rings=12)
    make_curve_tube("Street_FarLampPole_A", [(-2.75, 10.2, 0.0), (-2.75, 10.2, 2.10), (-2.63, 10.2, 2.36)], 0.028, mats["iron"], coll, sides=8, segments_per_span=3)
    make_ellipsoid("Street_FarLamp_B", (2.82, 9.5, 1.62), (0.060, 0.060, 0.060), mats["lamp_far"], coll, segments=20, rings=12)
    make_ellipsoid("Street_FarLamp_C", (-3.85, 11.5, 0.78), (0.072, 0.072, 0.072), mats["lamp_far"], coll, segments=20, rings=12)

    # glowing shop windows on the left, subtle cool panes on the right
    make_box("Street_WindowWarm_01", (-3.33, 8.985, 1.30), (1.15, 0.035, 1.45), mats["window_warm"], coll)
    make_box("Street_WindowWarm_02", (2.45, 8.985, 2.72), (0.42, 0.035, 0.72), mats["window_warm"], coll)
    make_box("Street_WindowWarm_03", (3.05, 8.985, 2.72), (0.52, 0.035, 0.72), mats["window_warm"], coll)
    make_box("Street_WindowCool_02", (-0.35, 8.985, 3.38), (0.66, 0.035, 0.62), mats["window_cool"], coll)
    # window muntins (dark bars across the big warm window)
    for dz in (-0.36, 0.36):
        make_box(f"Street_WindowBar_H_{dz}", (-3.33, 8.955, 1.30 + dz), (1.16, 0.04, 0.045), mats["iron"], coll)
    for dx in (-0.2, 0.2):
        make_box(f"Street_WindowBar_V_{dx}", (-3.33 + dx, 8.955, 1.30), (0.045, 0.04, 1.46), mats["iron"], coll)

    # dark foliage silhouettes softening the right-hand columns
    for i, (x, y, z, sx, sy, sz) in enumerate(((2.65, 7.5, 3.05, 0.95, 0.55, 0.85), (3.25, 7.6, 3.72, 0.85, 0.55, 0.95),
                                               (2.15, 7.4, 3.75, 0.70, 0.55, 0.70), (-3.7, 7.8, 3.4, 0.9, 0.55, 0.85))):
        make_ellipsoid(f"Street_Foliage_{i+1}", (x, y, z), (sx, sy, sz), mats["foliage"], coll, segments=18, rings=12)

    return {"collection": coll, "globe": globe}


# --------------------------------------------------------------------------- #
# lights
# --------------------------------------------------------------------------- #
def _add_area(coll, name, loc, target, size, power, color, shape="DISK"):
    data = bpy.data.lights.new(name, type="AREA")
    data.shape = shape
    data.size = size
    data.energy = power
    data.color = color
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    direction = Vector(target) - Vector(loc)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    coll.objects.link(obj)
    return obj


def _add_point(coll, name, loc, power, color, radius=0.1):
    data = bpy.data.lights.new(name, type="POINT")
    data.energy = power
    data.color = color
    data.shadow_soft_size = radius
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    coll.objects.link(obj)
    return obj


def build_lighting(scene_coll: bpy.types.Collection) -> dict:
    coll = ensure_collection("Lighting", scene_coll)
    lights = {}
    # camera-side soft lights reveal the red and white tinsel
    lights["Key_Cool"] = _add_area(coll, "LIGHT_Key_Cool", (-1.55, -2.75, 2.55), (0.0, -0.05, 1.25), 2.2, 34.0, (0.78, 0.88, 1.0))
    lights["Fill_Warm"] = _add_area(coll, "LIGHT_Fill_Warm", (1.75, -2.55, 1.95), (0.0, 0.0, 1.15), 2.4, 20.0, (1.0, 0.76, 0.55))
    lights["Top_Soft"] = _add_area(coll, "LIGHT_Top_Soft", (0.15, -1.2, 3.25), (0.0, 0.0, 1.35), 1.6, 14.0, (0.86, 0.92, 1.0))
    # hood and face practicals (simulate the spill of the thousands of LEDs)
    lights["Hood_Warm"] = _add_area(coll, "LIGHT_Hood_Warm", (0.0, -0.38, 1.735), (0.0, -0.045, 1.655), 0.17, 9.0, (1.0, 0.70, 0.38))
    lights["Face_Soft"] = _add_area(coll, "LIGHT_Face_Soft", (-0.35, -1.65, 1.98), (0.0, -0.05, 1.66), 0.55, 13.0, (0.92, 0.94, 1.0))
    # boot glow pools gold onto the platform
    lights["Boot_L"] = _add_area(coll, "LIGHT_BootGlow_L", (-0.12, -0.40, 0.31), (-0.112, -0.05, 0.17), 0.26, 6.0, (1.0, 0.52, 0.17))
    lights["Boot_R"] = _add_area(coll, "LIGHT_BootGlow_R", (0.12, -0.40, 0.31), (0.112, -0.05, 0.17), 0.26, 6.0, (1.0, 0.52, 0.17))
    lights["Legs_Cool"] = _add_area(coll, "LIGHT_Legs_Cool", (-0.15, -0.75, 0.88), (0.0, 0.0, 0.66), 0.55, 9.0, (0.68, 0.82, 1.0))
    # street ambience
    lights["Street_Globe"] = _add_point(coll, "LIGHT_StreetGlobe", (-1.16, 6.42, 1.74), 115.0, (1.0, 0.56, 0.25), 0.16)
    lights["Street_ColumnsWarm"] = _add_area(coll, "LIGHT_StreetColumns_Warm", (-3.0, 4.4, 3.0), (-0.8, 8.5, 2.25), 1.6, 105.0, (1.0, 0.58, 0.32))
    lights["Street_ColumnsCool"] = _add_area(coll, "LIGHT_StreetColumns_Cool", (3.4, 4.8, 3.2), (1.6, 8.5, 2.0), 2.2, 22.0, (0.35, 0.52, 0.86))
    lights["Street_WarmWall"] = _add_area(coll, "LIGHT_StreetWarmWall", (-4.2, 5.0, 1.8), (0.5, 9.0, 1.2), 1.6, 32.0, (1.0, 0.52, 0.24))
    return lights


# --------------------------------------------------------------------------- #
# camera
# --------------------------------------------------------------------------- #
def build_camera(scene_coll: bpy.types.Collection, scene: bpy.types.Scene) -> dict:
    coll = ensure_collection("Camera", scene_coll)
    focus = make_empty("Camera_Focus_Face", coll, (0.0, -0.07, 1.665))
    cam_data = bpy.data.cameras.new("Camera_Santa50mm")
    cam_data.lens = 50.0
    cam_data.sensor_width = 36.0
    cam_data.sensor_fit = "AUTO"
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = focus
    cam_data.dof.aperture_fstop = 1.8
    cam_data.dof.aperture_blades = 0
    cam_data.dof.aperture_ratio = 1.0
    cam_obj = bpy.data.objects.new("Camera_SantaPortrait", cam_data)
    cam_obj.location = (0.0, -3.02, 1.42)
    target = Vector((0.0, 0.0, 0.985))
    cam_obj.rotation_euler = (target - Vector(cam_obj.location)).to_track_quat("-Z", "Y").to_euler()
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    return {"camera": cam_obj, "focus": focus}


# --------------------------------------------------------------------------- #
# render + compositor
# --------------------------------------------------------------------------- #
def setup_render(scene: bpy.types.Scene, width: int = 1600, height: int = 2000, samples: int = 192) -> None:
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.volume_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_indirect = 4.0
    scene.cycles.sample_clamp_direct = 0.0
    scene.cycles.use_light_tree = True
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.fps = 24
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 25
    scene.render.filepath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "renders", "hero.png")

    # AgX, with a punchy look so the saturated LEDs survive the highlight roll-off.
    vs = scene.view_settings
    vs.view_transform = "AgX"
    for look in ("AgX - Punchy", "AgX - Medium High Contrast", "Medium High Contrast", "None"):
        try:
            vs.look = look
            break
        except Exception:
            continue
    vs.exposure = -0.15
    vs.gamma = 1.0

    # night-sky world
    world = bpy.data.worlds.get("World_NightStreet")
    if world is None:
        world = bpy.data.worlds.new("World_NightStreet")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.007, 0.010, 0.020, 1.0)
    bg.inputs["Strength"].default_value = 0.32
    scene.world = world


def setup_compositor(scene: bpy.types.Scene) -> bpy.types.NodeTree:
    ng = bpy.data.node_groups.get("COMP_SantaBloom")
    if ng is not None:
        bpy.data.node_groups.remove(ng)
    ng = bpy.data.node_groups.new("COMP_SantaBloom", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    rl.location = (-620, 120)
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.location = (-300, 120)
    glare.inputs["Type"].default_value = "Fog Glow"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 1.2
    glare.inputs["Smoothness"].default_value = 0.30
    glare.inputs["Strength"].default_value = 1.22
    glare.inputs["Saturation"].default_value = 1.25
    glare.inputs["Size"].default_value = 0.66
    try:
        glare.inputs["Clamp"].default_value = True
        glare.inputs["Maximum"].default_value = 30.0
    except Exception:
        pass
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (40, 120)
    ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
    ng.links.new(glare.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True
    return ng


def build_set(mats, scene_coll, scene) -> dict:
    platform = build_platform(mats, scene_coll)
    street = build_street(mats, scene_coll)
    lights = build_lighting(scene_coll)
    camera = build_camera(scene_coll, scene)
    setup_render(scene)
    setup_compositor(scene)
    print("SET BUILT")
    return {"platform": platform, "street": street, "lights": lights, "camera": camera}
