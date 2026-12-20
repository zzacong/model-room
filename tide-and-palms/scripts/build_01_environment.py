"""Stage 1: clean scene, HDRI world, sand terrain, ocean, foam, camera, render settings."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import (  # noqa: E402
    ASSETS, BLEND_PATH, ensure_collection, image_node, look_at, map_range, move_to_collection,
    new_node, principled, ramp, sand_height, sand_height_np, shore_x_np, smooth_mesh,
)

CAM_POS = Vector((-2.4, -20.5, 3.25))
CAM_TARGET = Vector((1.6, 5.0, 1.8))


def clean_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for store in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights,
                  bpy.data.cameras, bpy.data.images, bpy.data.node_groups, bpy.data.worlds):
        for block in list(store):
            try:
                store.remove(block)
            except Exception:
                pass


def build_world(col):
    scene = bpy.context.scene
    world = bpy.data.worlds.new("World_TropicalSky_HDRI")
    world.use_nodes = True
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()

    hdri_rel = "hdris/qwantani_afternoon_puresky_4k.hdr"
    img = bpy.data.images.load(str(ASSETS / hdri_rel), check_existing=True)
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    arr = arr.reshape(h, w, 4)
    lum = arr[..., :3] @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    bright = lum > np.percentile(lum, 99.95)
    ys, xs = np.nonzero(bright)
    weights = lum[ys, xs].astype(np.float64)
    col_c = float((xs * weights).sum() / weights.sum())
    row_c = float((ys * weights).sum() / weights.sum())
    u = (col_c + 0.5) / w
    v = (row_c + 0.5) / h
    sun_az = (u - 0.5) * 2.0 * math.pi
    sun_el = (v - 0.5) * math.pi
    print(f"WORLD: hdri {w}x{h}, bright pixel u={u:.3f} v={v:.3f} -> az={math.degrees(sun_az):.1f} el={math.degrees(sun_el):.1f}")

    fwd = (CAM_TARGET - CAM_POS)
    cam_az = math.atan2(fwd.y, fwd.x)
    target_az = cam_az - math.radians(11.0)   # sun sits over the sea, right of centre
    rot_z = target_az - sun_az
    print(f"WORLD: cam_az={math.degrees(cam_az):.1f}, target_sun_az={math.degrees(target_az):.1f}, world rot_z={math.degrees(rot_z):.1f}")

    tc = new_node(nt, "ShaderNodeTexCoord", (-900, 0))
    mp = new_node(nt, "ShaderNodeMapping", (-700, 0))
    mp.name = "HDRI_Rotation"
    mp.inputs["Rotation"].default_value = (0.0, 0.0, rot_z)
    env = new_node(nt, "ShaderNodeTexEnvironment", (-450, 0))
    env.image = img
    bg = new_node(nt, "ShaderNodeBackground", (-100, 0))
    bg.inputs["Strength"].default_value = 0.72
    out = new_node(nt, "ShaderNodeOutputWorld", (150, 0))
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # A crisp directional sun aligned with the HDRI sun for readable shadows on sand and vegetation.
    sun_data = bpy.data.lights.new("Sun_Key", "SUN")
    sun_data.energy = 2.9
    sun_data.color = (1.0, 0.90, 0.78)
    sun_data.angle = math.radians(1.6)
    sun = bpy.data.objects.new("Sun_Key", sun_data)
    col.objects.link(sun)
    d = Vector((math.cos(sun_el) * math.cos(target_az + rot_z),
                math.cos(sun_el) * math.sin(target_az + rot_z),
                math.sin(sun_el)))
    sun.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    sun.location = (20, 20, 30)
    return world, sun_data, rot_z


def build_sand_material():
    mat = bpy.data.materials.new("PH_Sand_01_Dry_to_Wet")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = new_node(nt, "ShaderNodeOutputMaterial", (900, 0))
    tc = new_node(nt, "ShaderNodeTexCoord", (-1600, 200))
    geo = new_node(nt, "ShaderNodeNewGeometry", (-1600, -700))

    # ---------------- dry sand ----------------
    mp = new_node(nt, "ShaderNodeMapping", (-1380, 320))
    mp.inputs["Scale"].default_value = (0.34, 0.34, 0.34)
    mp.inputs["Rotation"].default_value = (0, 0, 0.18)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    diff = image_node(nt, "textures/sand_01/sand_01_diff_4k.jpg", False, (-1120, 600), "Sand 01 Diffuse")
    nt.links.new(mp.outputs["Vector"], diff.inputs["Vector"])
    hsv = new_node(nt, "ShaderNodeHueSaturation", (-840, 600))
    hsv.inputs["Saturation"].default_value = 0.92
    hsv.inputs["Value"].default_value = 1.18
    nt.links.new(diff.outputs["Color"], hsv.inputs["Color"])

    # macro tone variation so the large beach never looks like a repeating tile
    macro = new_node(nt, "ShaderNodeTexNoise", (-1120, 940))
    macro.inputs["Scale"].default_value = 0.22
    macro.inputs["Detail"].default_value = 3.5
    macro.inputs["Roughness"].default_value = 0.58
    nt.links.new(tc.outputs["Object"], macro.inputs["Vector"])
    mr = ramp(nt, macro.outputs["Fac"], [(0.32, (0.86, 0.82, 0.76, 1)), (0.68, (1.02, 1.0, 0.97, 1))], (-840, 900))
    mul = new_node(nt, "ShaderNodeMixRGB", (-540, 650))
    mul.blend_type = "MULTIPLY"
    mul.inputs["Fac"].default_value = 1.0
    nt.links.new(hsv.outputs["Color"], mul.inputs["Color1"])
    nt.links.new(mr.outputs["Color"], mul.inputs["Color2"])

    arm = image_node(nt, "textures/sand_01/sand_01_arm_4k.jpg", True, (-1120, 300), "Sand 01 ARM")
    nt.links.new(mp.outputs["Vector"], arm.inputs["Vector"])
    arm_sep = new_node(nt, "ShaderNodeSeparateColor", (-840, 300))
    nt.links.new(arm.outputs["Color"], arm_sep.inputs["Color"])
    rough_mul = new_node(nt, "ShaderNodeMath", (-560, 300))
    rough_mul.operation = "MULTIPLY"
    rough_mul.inputs[1].default_value = 1.05
    nt.links.new(arm_sep.outputs["Green"], rough_mul.inputs[0])

    nor = image_node(nt, "textures/sand_01/sand_01_nor_gl_4k.jpg", True, (-1120, 20), "Sand 01 Normal")
    nt.links.new(mp.outputs["Vector"], nor.inputs["Vector"])
    nm = new_node(nt, "ShaderNodeNormalMap", (-540, 20))
    nm.inputs["Strength"].default_value = 0.8
    nt.links.new(nor.outputs["Color"], nm.inputs["Color"])

    disp = image_node(nt, "textures/sand_01/sand_01_disp_4k.jpg", True, (-1120, -250), "Sand 01 Height")
    nt.links.new(mp.outputs["Vector"], disp.inputs["Vector"])
    bump = new_node(nt, "ShaderNodeBump", (-280, -60))
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.035
    nt.links.new(disp.outputs["Color"], bump.inputs["Height"])
    nt.links.new(nm.outputs["Normal"], bump.inputs["Normal"])

    dry = new_node(nt, "ShaderNodeBsdfPrincipled", (0, 420))
    nt.links.new(mul.outputs["Color"], dry.inputs["Base Color"])
    nt.links.new(rough_mul.outputs["Value"], dry.inputs["Roughness"])
    nt.links.new(bump.outputs["Normal"], dry.inputs["Normal"])
    dry.inputs["Specular IOR Level"].default_value = 0.35

    # ---------------- wet tidal sand ----------------
    mw = new_node(nt, "ShaderNodeMapping", (-1380, -700))
    mw.inputs["Scale"].default_value = (0.30, 0.30, 0.30)
    mw.inputs["Rotation"].default_value = (0, 0, 0.45)
    nt.links.new(tc.outputs["Object"], mw.inputs["Vector"])
    wdiff = image_node(nt, "textures/damp_beach_sand_02/damp_beach_sand_02_diff_2k.jpg", False, (-1120, -580), "Damp Sand Diffuse")
    nt.links.new(mw.outputs["Vector"], wdiff.inputs["Vector"])
    whsv = new_node(nt, "ShaderNodeHueSaturation", (-860, -580))
    whsv.inputs["Saturation"].default_value = 1.05
    whsv.inputs["Value"].default_value = 1.42
    nt.links.new(wdiff.outputs["Color"], whsv.inputs["Color"])
    wtint = new_node(nt, "ShaderNodeMixRGB", (-600, -580))
    wtint.blend_type = "MULTIPLY"
    wtint.inputs["Fac"].default_value = 1.0
    wtint.inputs["Color2"].default_value = (1.0, 0.88, 0.72, 1.0)
    nt.links.new(whsv.outputs["Color"], wtint.inputs["Color1"])

    warm = image_node(nt, "textures/damp_beach_sand_02/damp_beach_sand_02_arm_2k.jpg", True, (-1120, -860), "Damp Sand ARM")
    nt.links.new(mw.outputs["Vector"], warm.inputs["Vector"])
    warm_sep = new_node(nt, "ShaderNodeSeparateColor", (-860, -860))
    nt.links.new(warm.outputs["Color"], warm_sep.inputs["Color"])
    wrough = map_range(nt, warm_sep.outputs["Green"], 0.0, 1.0, 0.22, 0.42, (-600, -860))
    wnor = image_node(nt, "textures/damp_beach_sand_02/damp_beach_sand_02_nor_gl_2k.jpg", True, (-1120, -1140), "Damp Sand Normal")
    nt.links.new(mw.outputs["Vector"], wnor.inputs["Vector"])
    wnm = new_node(nt, "ShaderNodeNormalMap", (-600, -1120))
    wnm.inputs["Strength"].default_value = 1.25
    nt.links.new(wnor.outputs["Color"], wnm.inputs["Color"])

    wet = new_node(nt, "ShaderNodeBsdfPrincipled", (0, -640))
    nt.links.new(wtint.outputs["Color"], wet.inputs["Base Color"])
    nt.links.new(wrough.outputs["Result"], wet.inputs["Roughness"])
    nt.links.new(wnm.outputs["Normal"], wet.inputs["Normal"])
    wet.inputs["Specular IOR Level"].default_value = 0.5

    # wet at and just above the waterline, drying out toward the berm
    pos = new_node(nt, "ShaderNodeSeparateXYZ", (-1350, -1180))
    nt.links.new(geo.outputs["Position"], pos.inputs["Vector"])
    wf = map_range(nt, pos.outputs["Z"], 0.035, 0.46, 0.0, 1.0, (-1080, -1250))
    wf.interpolation_type = "SMOOTHSTEP"

    mix = new_node(nt, "ShaderNodeMixShader", (600, 0))
    nt.links.new(wf.outputs["Result"], mix.inputs["Fac"])
    nt.links.new(wet.outputs["BSDF"], mix.inputs[1])
    nt.links.new(dry.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_terrain(col, mat):
    nx, ny = 260, 300
    xs = np.linspace(-34.0, 30.0, nx)
    ys = np.linspace(-33.0, 52.0, ny)
    X, Y = np.meshgrid(xs, ys, indexing="xy")
    Z = sand_height_np(X, Y)
    verts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()]).astype(np.float32)
    idx = np.arange(nx * ny).reshape(ny, nx)
    faces = np.stack([idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(),
                      idx[1:, 1:].ravel(), idx[1:, :-1].ravel()], axis=1)
    mesh = bpy.data.meshes.new("Sand_Terrain_Mesh")
    mesh.vertices.add(len(verts))
    mesh.vertices.foreach_set("co", verts.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel().astype(np.int32))
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("loop_total", np.full(len(faces), 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("Sand_Terrain", mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    for p in mesh.polygons:
        p.use_smooth = True
    return obj


def wave_height_np(x, y, sx):
    dist = np.maximum(x - sx, 0.0)
    near = np.clip(0.18 + dist / 10.0, 0.0, 1.0)
    far = np.clip((63.0 - y) / 12.0, 0.0, 1.0)
    h = (0.11 * np.sin(0.22 * x + 0.35 * y + 0.4)
         + 0.065 * np.sin(0.55 * y - 0.28 * x + 1.7)
         + 0.032 * np.sin(1.05 * x + 0.80 * y + 0.2))
    return (h * near * far) - 0.025


def build_ocean_material():
    mat = bpy.data.materials.new("PH_Water_Turquoise_Lagoon")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = new_node(nt, "ShaderNodeOutputMaterial", (1100, 0))
    geo = new_node(nt, "ShaderNodeNewGeometry", (-1700, 0))
    bsdf = new_node(nt, "ShaderNodeBsdfPrincipled", (650, 0))

    # shallow turquoise lagoon in the foreground fading to deep blue sea at the horizon
    sep = new_node(nt, "ShaderNodeSeparateXYZ", (-1450, 420))
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    depth = map_range(nt, sep.outputs["Y"], -28.0, 85.0, 0.0, 1.0, (-1200, 420))
    cr = ramp(nt, depth.outputs["Result"], [
        (0.00, (0.30, 0.82, 0.76, 1)),
        (0.10, (0.14, 0.68, 0.68, 1)),
        (0.24, (0.055, 0.50, 0.57, 1)),
        (0.42, (0.025, 0.31, 0.46, 1)),
        (0.68, (0.013, 0.18, 0.35, 1)),
        (1.00, (0.008, 0.105, 0.25, 1)),
    ], (-960, 420))

    # dark reef / seagrass patches seen through the near water
    mreef = new_node(nt, "ShaderNodeMapping", (-1450, 100))
    mreef.inputs["Scale"].default_value = (0.085, 0.16, 0.01)
    nt.links.new(geo.outputs["Position"], mreef.inputs["Vector"])
    reef = new_node(nt, "ShaderNodeTexNoise", (-1200, 100))
    reef.inputs["Scale"].default_value = 1.0
    reef.inputs["Detail"].default_value = 4.0
    reef.inputs["Roughness"].default_value = 0.6
    nt.links.new(mreef.outputs["Vector"], reef.inputs["Vector"])
    reef_r = ramp(nt, reef.outputs["Fac"], [(0.43, (0, 0, 0, 1)), (0.64, (1, 1, 1, 1))], (-960, 100))
    near_mask = map_range(nt, sep.outputs["Y"], 28.0, -8.0, 0.0, 0.65, (-1200, 120))
    reef_amount = new_node(nt, "ShaderNodeMath", (-700, 130))
    reef_amount.operation = "MULTIPLY"
    nt.links.new(reef_r.outputs["Color"], reef_amount.inputs[0])
    nt.links.new(near_mask.outputs["Result"], reef_amount.inputs[1])
    mixc = new_node(nt, "ShaderNodeMixRGB", (-460, 360))
    mixc.blend_type = "MIX"
    mixc.inputs["Color2"].default_value = (0.012, 0.17, 0.19, 1.0)
    nt.links.new(reef_amount.outputs["Value"], mixc.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], mixc.inputs["Color1"])
    nt.links.new(mixc.outputs["Color"], bsdf.inputs["Base Color"])

    # large swell ripples plus fine wind chop, both as procedural bump
    mrip = new_node(nt, "ShaderNodeMapping", (-1450, -250))
    mrip.inputs["Scale"].default_value = (0.72, 2.15, 1.0)
    mrip.inputs["Rotation"].default_value = (0, 0, 0.42)
    nt.links.new(geo.outputs["Position"], mrip.inputs["Vector"])
    rip = new_node(nt, "ShaderNodeTexNoise", (-1200, -250))
    rip.inputs["Scale"].default_value = 1.15
    rip.inputs["Detail"].default_value = 5.0
    rip.inputs["Roughness"].default_value = 0.58
    rip.inputs["Distortion"].default_value = 0.25
    nt.links.new(mrip.outputs["Vector"], rip.inputs["Vector"])
    b1 = new_node(nt, "ShaderNodeBump", (-870, -250))
    b1.inputs["Strength"].default_value = 0.42
    b1.inputs["Distance"].default_value = 0.16
    nt.links.new(rip.outputs["Fac"], b1.inputs["Height"])

    mfine = new_node(nt, "ShaderNodeMapping", (-1450, -560))
    mfine.inputs["Scale"].default_value = (3.2, 7.5, 1.0)
    mfine.inputs["Rotation"].default_value = (0, 0, -0.25)
    nt.links.new(geo.outputs["Position"], mfine.inputs["Vector"])
    fine = new_node(nt, "ShaderNodeTexNoise", (-1200, -560))
    fine.inputs["Scale"].default_value = 1.3
    fine.inputs["Detail"].default_value = 3.0
    fine.inputs["Roughness"].default_value = 0.52
    nt.links.new(mfine.outputs["Vector"], fine.inputs["Vector"])
    b2 = new_node(nt, "ShaderNodeBump", (-620, -430))
    b2.inputs["Strength"].default_value = 0.26
    b2.inputs["Distance"].default_value = 0.035
    nt.links.new(fine.outputs["Fac"], b2.inputs["Height"])
    nt.links.new(b1.outputs["Normal"], b2.inputs["Normal"])
    nt.links.new(b2.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.07
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Transmission Weight"].default_value = 0.18
    bsdf.inputs["Coat Weight"].default_value = 0.28
    bsdf.inputs["Coat Roughness"].default_value = 0.035
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_ocean(col, mat):
    # detailed near-water surface
    nx, ny = 150, 170
    xs = np.linspace(-26.0, 72.0, nx)
    ys = np.linspace(-34.0, 66.0, ny)
    X, Y = np.meshgrid(xs, ys, indexing="xy")
    Z = wave_height_np(X, Y, shore_x_np(Y))
    verts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()]).astype(np.float32)
    idx = np.arange(nx * ny).reshape(ny, nx)
    faces = np.stack([idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(),
                      idx[1:, 1:].ravel(), idx[1:, :-1].ravel()], axis=1)
    mesh = bpy.data.meshes.new("Ocean_Near_Mesh")
    mesh.vertices.add(len(verts))
    mesh.vertices.foreach_set("co", verts.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel().astype(np.int32))
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("loop_total", np.full(len(faces), 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    near = bpy.data.objects.new("Ocean_Near", mesh)
    col.objects.link(near)
    near.data.materials.append(mat)
    for p in mesh.polygons:
        p.use_smooth = True

    # flat far ocean reaching the horizon (same shader -> seamless colour gradient)
    verts = [(-600, 62, -0.03), (600, 62, -0.03), (600, 900, -0.03), (-600, 900, -0.03)]
    fm = bpy.data.meshes.new("Ocean_Far_Mesh")
    fm.from_pydata(verts, [], [(0, 1, 2, 3)])
    fm.update()
    far = bpy.data.objects.new("Ocean_Far", fm)
    col.objects.link(far)
    far.data.materials.append(mat)
    return near, far


def build_foam_material(name="PH_Foam_Shorebreak", strength=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = new_node(nt, "ShaderNodeOutputMaterial", (850, 0))
    tc = new_node(nt, "ShaderNodeTexCoord", (-1300, 100))

    # lacy bubble pattern from two scales of noise
    noise1 = new_node(nt, "ShaderNodeTexNoise", (-1050, 260))
    noise1.inputs["Scale"].default_value = 3.6
    noise1.inputs["Detail"].default_value = 6.0
    noise1.inputs["Roughness"].default_value = 0.68
    noise1.inputs["Distortion"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], noise1.inputs["Vector"])
    r1 = ramp(nt, noise1.outputs["Fac"], [(0.43, (0, 0, 0, 1)), (0.62, (1, 1, 1, 1))], (-790, 260))

    noise2 = new_node(nt, "ShaderNodeTexNoise", (-1050, -40))
    noise2.inputs["Scale"].default_value = 15.0
    noise2.inputs["Detail"].default_value = 3.0
    noise2.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], noise2.inputs["Vector"])
    r2 = ramp(nt, noise2.outputs["Fac"], [(0.40, (0, 0, 0, 1)), (0.60, (1, 1, 1, 1))], (-790, -40))

    mul = new_node(nt, "ShaderNodeMath", (-500, 130))
    mul.operation = "MULTIPLY"
    nt.links.new(r1.outputs["Color"], mul.inputs[0])
    nt.links.new(r2.outputs["Color"], mul.inputs[1])

    # fade across the ribbon width so bands have soft, irregular edges
    uv = new_node(nt, "ShaderNodeUVMap", (-1300, -340))
    uv.uv_map = "UVMap"
    sep_uv = new_node(nt, "ShaderNodeSeparateXYZ", (-1080, -340))
    nt.links.new(uv.outputs["UV"], sep_uv.inputs["Vector"])
    across = ramp(nt, sep_uv.outputs["Y"], [(0.0, (0, 0, 0, 1)), (0.2, (1, 1, 1, 1)), (0.8, (1, 1, 1, 1)), (1.0, (0, 0, 0, 1))], (-790, -340))
    # break the band edges up along its length
    noise3 = new_node(nt, "ShaderNodeTexNoise", (-1050, -640))
    noise3.inputs["Scale"].default_value = 1.6
    noise3.inputs["Detail"].default_value = 3.0
    nt.links.new(tc.outputs["Object"], noise3.inputs["Vector"])
    r3 = ramp(nt, noise3.outputs["Fac"], [(0.3, (0.35, 0.35, 0.35, 1)), (0.62, (1, 1, 1, 1))], (-790, -640))

    m1 = new_node(nt, "ShaderNodeMath", (-250, 80))
    m1.operation = "MULTIPLY"
    nt.links.new(mul.outputs["Value"], m1.inputs[0])
    nt.links.new(across.outputs["Color"], m1.inputs[1])
    m2 = new_node(nt, "ShaderNodeMath", (-30, 0))
    m2.operation = "MULTIPLY"
    nt.links.new(m1.outputs["Value"], m2.inputs[0])
    nt.links.new(r3.outputs["Color"], m2.inputs[1])
    if strength != 1.0:
        ms = new_node(nt, "ShaderNodeMath", (170, 0))
        ms.operation = "MULTIPLY"
        ms.inputs[1].default_value = strength
        nt.links.new(m2.outputs["Value"], ms.inputs[0])
        alpha_out = ms.outputs["Value"]
    else:
        alpha_out = m2.outputs["Value"]

    foam = new_node(nt, "ShaderNodeBsdfPrincipled", (200, 300))
    foam.inputs["Base Color"].default_value = (0.92, 0.97, 0.96, 1.0)
    foam.inputs["Roughness"].default_value = 0.38
    foam.inputs["Specular IOR Level"].default_value = 0.45
    foam.inputs["Emission Color"].default_value = (0.85, 0.95, 1.0, 1.0)
    foam.inputs["Emission Strength"].default_value = 0.06
    transp = new_node(nt, "ShaderNodeBsdfTransparent", (200, -160))
    mix = new_node(nt, "ShaderNodeMixShader", (560, 60))
    nt.links.new(alpha_out, mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(foam.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_foam_ribbon(col, mat, name, edges_fn, ymin=-30.0, ymax=42.0, samples=260, z=0.060, columns=7):
    ys = np.linspace(ymin, ymax, samples)
    sxs = shore_x_np(ys)
    verts = []
    uvs = []
    for j, y in enumerate(ys):
        d0, d1 = edges_fn(y)
        for k in range(columns):
            t = k / (columns - 1)
            u = t
            # soften & irregularize ends
            d = d0 + (d1 - d0) * u
            x = float(sxs[j]) + d
            verts.append((x, float(y), z + 0.008 * math.sin(y * 1.7 + t * 5.0)))
            uvs.append(((y - ymin) / (ymax - ymin), u))
    faces = []
    for j in range(samples - 1):
        for k in range(columns - 1):
            a = j * columns + k
            faces.append((a, a + columns, a + columns + 1, a + 1))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for loop_idx in poly.loop_indices:
            vi = mesh.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = uvs[vi]
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mat)
    for p in mesh.polygons:
        p.use_smooth = True
    return obj


def build_foam(col):
    mat = build_foam_material("PH_Foam_Shorebreak")
    mat_soft = build_foam_material("PH_Foam_Trailing", strength=0.72)

    def inner(y):
        w = 0.56 + 0.22 * math.sin(y * 0.61 + 0.4)
        return (-0.22 - 0.10 * math.sin(y * 0.8), w)

    def second(y):
        c = 1.62 + 0.30 * math.sin(y * 0.37 + 1.2)
        return (c, c + 0.40 + 0.16 * math.sin(y * 0.9 + 2.0))

    def third(y):
        c = 3.05 + 0.42 * math.sin(y * 0.29 + 3.1)
        return (c, c + 0.30 + 0.20 * math.sin(y * 0.55 + 0.7))

    def fourth(y):
        c = 4.85 + 0.55 * math.sin(y * 0.22 + 0.9)
        return (c, c + 0.20 + 0.18 * math.sin(y * 0.48 + 2.7))

    build_foam_ribbon(col, mat, "Foam_Swash", inner, -30, 42, 280, 0.062)
    build_foam_ribbon(col, mat_soft, "Foam_Line_01", second, -30, 42, 240, 0.07)
    build_foam_ribbon(col, mat_soft, "Foam_Line_02", third, -30, 42, 220, 0.07)
    build_foam_ribbon(col, mat_soft, "Foam_Line_03", fourth, -22, 40, 180, 0.07)


def build_camera(col):
    scene = bpy.context.scene
    cam_data = bpy.data.cameras.new("Camera_BeachHero")
    cam_data.lens = 31.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 1200.0
    cam = bpy.data.objects.new("Camera_BeachHero", cam_data)
    col.objects.link(cam)
    cam.location = CAM_POS
    look_at(cam, CAM_TARGET)
    scene.camera = cam
    # gentle photographic depth of field focused on the hammock / shoreline plane
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 12.5
    cam_data.dof.aperture_fstop = 6.3
    cam_data.dof.aperture_blades = 7
    return cam


def setup_render():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 20
    scene.render.use_file_extension = True
    scene.render.use_persistent_data = True
    scene.cycles.samples = 192
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.018
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 5
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 24
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == "METAL"
            print("CYCLES DEVICE", d.name, d.type, d.use)
        scene.cycles.device = "GPU"
    except Exception as exc:  # noqa: BLE001
        print("GPU setup skipped:", exc)
        scene.cycles.device = "CPU"

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.24
    scene.view_settings.gamma = 1.0
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def main():
    clean_scene()
    scene = bpy.context.scene
    scene.name = "TideAndPalms"
    env = ensure_collection("00_Environment")
    col_terrain = ensure_collection("00a_Terrain", env)
    col_ocean = ensure_collection("00b_Ocean", env)
    col_sky = ensure_collection("00c_Sky_Lighting", env)
    col_camera = ensure_collection("00d_Camera", env)

    setup_render()
    build_world(col_sky)
    build_camera(col_camera)

    build_foam(col_ocean)

    sand_mat = build_sand_material()
    sand = build_terrain(col_terrain, sand_mat)
    ocean_mat = build_ocean_material()
    build_ocean(col_ocean, ocean_mat)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE1_SAVED", BLEND_PATH, "objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
