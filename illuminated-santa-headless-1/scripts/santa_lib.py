"""Shared geometry, sampling and shading helpers for the tinsel Santa figure."""
import bpy
import bmesh
import math
import random
import bisect
from mathutils import Vector, Matrix, Euler, noise

TAU = math.tau


# ----------------------------------------------------------------------------
# Colour and material helpers
# ----------------------------------------------------------------------------

def hex_lin(value):
    h = value.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def f(u):
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4

    return tuple(f(v) for v in vals)


def rgba(rgb, a=1.0):
    return (rgb[0], rgb[1], rgb[2], a)


def set_input(node, name, value):
    sock = node.inputs.get(name)
    if sock is None:
        raise KeyError(f"{node.bl_idname} has no input {name!r}")
    if sock.type == "RGBA" and isinstance(value, (tuple, list)) and len(value) == 3:
        value = (value[0], value[1], value[2], 1.0)
    sock.default_value = value
    return sock


def fresh_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return mat, nt


def principled(name, base=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.5,
               emission=None, emission_strength=0.0, **kwargs):
    mat, nt = fresh_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.location = (0, 0)
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    set_input(p, "Base Color", base)
    set_input(p, "Metallic", metallic)
    set_input(p, "Roughness", roughness)
    if emission is not None:
        set_input(p, "Emission Color", emission)
        set_input(p, "Emission Strength", emission_strength)
    for k, v in kwargs.items():
        set_input(p, k, v)
    return mat


def add_noise_bump(nt, p, coord, scale=160.0, detail=3.0, strength=0.25,
                   distance=0.006, roughness=0.65, loc=(-520, -320)):
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.location = loc
    set_input(tex, "Scale", scale)
    set_input(tex, "Detail", detail)
    set_input(tex, "Roughness", roughness)
    nt.links.new(coord, tex.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-260, -300)
    set_input(bump, "Strength", strength)
    set_input(bump, "Distance", distance)
    nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return bump


# ----------------------------------------------------------------------------
# Tinsel / LED / skin / environment materials
# ----------------------------------------------------------------------------

TINSEL = {
    "Red": dict(
        ramp_a=hex_lin("#2c0302"), ramp_b=hex_lin("#c2120c"),
        core_em=hex_lin("#ff1206"), core_em_str=0.10,
        fiber_base=hex_lin("#98100a"), fiber_em=hex_lin("#ff1608"), fiber_em_str=0.26,
        sheen=hex_lin("#ff6a4a"),
    ),
    "White": dict(
        ramp_a=hex_lin("#5d7ba3"), ramp_b=hex_lin("#d2e3fa"),
        core_em=hex_lin("#8dbcff"), core_em_str=0.13,
        fiber_base=hex_lin("#88acd8"), fiber_em=hex_lin("#77a8ff"), fiber_em_str=0.22,
        sheen=hex_lin("#cfe3ff"),
    ),
    "Gold": dict(
        ramp_a=hex_lin("#653302"), ramp_b=hex_lin("#f7b21d"),
        core_em=hex_lin("#ffab12"), core_em_str=0.17,
        fiber_base=hex_lin("#cf920f"), fiber_em=hex_lin("#ffae16"), fiber_em_str=0.46,
        sheen=hex_lin("#ffd36b"),
    ),
}


def make_tinsel_core(kind):
    cfg = TINSEL[kind]
    mat, nt = fresh_mat(f"MAT_TinselCore_{kind}")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (360, 60)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.location = (40, 60)
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 80)

    ntex = nt.nodes.new("ShaderNodeTexNoise")
    ntex.location = (-660, 140)
    set_input(ntex, "Scale", 58.0)
    set_input(ntex, "Detail", 4.0)
    set_input(ntex, "Roughness", 0.68)
    set_input(ntex, "Distortion", 1.1)
    nt.links.new(tc.outputs["Object"], ntex.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-400, 150)
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = rgba(cfg["ramp_a"])
    ramp.color_ramp.elements[1].position = 0.68
    ramp.color_ramp.elements[1].color = rgba(cfg["ramp_b"])
    nt.links.new(ntex.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])

    set_input(p, "Metallic", 0.20)
    set_input(p, "Roughness", 0.46)
    set_input(p, "Specular IOR Level", 0.48)
    set_input(p, "Sheen Weight", 0.80)
    set_input(p, "Sheen Roughness", 0.34)
    set_input(p, "Sheen Tint", rgba(cfg["sheen"]))
    set_input(p, "Coat Weight", 0.22)
    set_input(p, "Coat Roughness", 0.25)
    set_input(p, "Emission Color", rgba(cfg["core_em"]))
    set_input(p, "Emission Strength", cfg["core_em_str"])
    add_noise_bump(nt, p, tc.outputs["Object"], scale=155.0, detail=3.0,
                   strength=0.42, distance=0.008)
    return mat


def make_tinsel_fiber(kind):
    cfg = TINSEL[kind]
    mat, nt = fresh_mat(f"MAT_TinselFiber_{kind}")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    set_input(p, "Base Color", cfg["fiber_base"])
    set_input(p, "Metallic", 0.30)
    set_input(p, "Roughness", 0.34)
    set_input(p, "Specular IOR Level", 0.52)
    set_input(p, "Sheen Weight", 0.65)
    set_input(p, "Sheen Roughness", 0.3)
    set_input(p, "Sheen Tint", rgba(cfg["sheen"]))
    set_input(p, "Coat Weight", 0.18)
    set_input(p, "Coat Roughness", 0.22)
    set_input(p, "Emission Color", rgba(cfg["fiber_em"]))
    set_input(p, "Emission Strength", cfg["fiber_em_str"])
    return mat


def make_led_mat(name, color, strength):
    return principled(name, base=color, metallic=0.0, roughness=0.14,
                      emission=color, emission_strength=strength,
                      **{"Coat Weight": 0.5, "Coat Roughness": 0.08})


def make_skin_material(name="MAT_Skin", base_a="#845437", base_b="#4c2b1c",
                       roughness=0.48):
    mat, nt = fresh_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (360, 0)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 60)
    ntex = nt.nodes.new("ShaderNodeTexNoise")
    ntex.location = (-650, 100)
    set_input(ntex, "Scale", 22.0)
    set_input(ntex, "Detail", 5.0)
    set_input(ntex, "Roughness", 0.62)
    set_input(ntex, "Distortion", 0.6)
    nt.links.new(tc.outputs["Object"], ntex.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-420, 110)
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = rgba(hex_lin(base_b))
    ramp.color_ramp.elements[1].position = 0.68
    ramp.color_ramp.elements[1].color = rgba(hex_lin(base_a))
    nt.links.new(ntex.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    set_input(p, "Roughness", roughness)
    set_input(p, "Specular IOR Level", 0.32)
    set_input(p, "Subsurface Weight", 0.06)
    set_input(p, "Subsurface Radius", (1.0, 0.36, 0.18))
    set_input(p, "Subsurface Scale", 0.018)
    set_input(p, "Coat Weight", 0.05)
    set_input(p, "Coat Roughness", 0.38)
    add_noise_bump(nt, p, tc.outputs["Object"], scale=340.0, detail=3.0,
                   strength=0.10, distance=0.0025)
    return mat


def make_lips_material():
    mat, nt = fresh_mat("MAT_Lips")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    set_input(p, "Base Color", hex_lin("#5f3229"))
    set_input(p, "Roughness", 0.42)
    set_input(p, "Specular IOR Level", 0.5)
    set_input(p, "Subsurface Weight", 0.10)
    set_input(p, "Subsurface Radius", (1.0, 0.3, 0.15))
    set_input(p, "Subsurface Scale", 0.012)
    return mat


def make_iris_material():
    mat, nt = fresh_mat("MAT_Iris")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.2
    ramp.color_ramp.elements[0].color = rgba(hex_lin("#1c0d06"))
    ramp.color_ramp.elements[1].position = 0.8
    ramp.color_ramp.elements[1].color = rgba(hex_lin("#5a3217"))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    ntex = nt.nodes.new("ShaderNodeTexNoise")
    set_input(ntex, "Scale", 320.0)
    set_input(ntex, "Detail", 2.0)
    nt.links.new(tc.outputs["Object"], ntex.inputs["Vector"])
    nt.links.new(ntex.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    set_input(p, "Roughness", 0.12)
    set_input(p, "Specular IOR Level", 0.6)
    set_input(p, "Coat Weight", 0.7)
    set_input(p, "Coat Roughness", 0.04)
    return mat


def make_glass_lens():
    mat, nt = fresh_mat("MAT_GlassesLens")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (0.93, 0.96, 1.0, 1.0)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Color"].default_value = (0.82, 0.9, 1.0, 1.0)
    gl.inputs["Roughness"].default_value = 0.025
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.055
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(gl.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def make_platform_material():
    mat, nt = fresh_mat("MAT_Platform_PaintedPlywood")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 80)
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.location = (600, 80)
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1250, 120)
    gen = tc.outputs["Generated"]
    obj = tc.outputs["Object"]

    def noise_node(scale, detail, rough, dist, loc, vector=None, stretch=None):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.location = loc
        set_input(n, "Scale", scale)
        set_input(n, "Detail", detail)
        set_input(n, "Roughness", rough)
        set_input(n, "Distortion", dist)
        if stretch is not None:
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.location = (loc[0] - 210, loc[1])
            mp.inputs["Scale"].default_value = stretch
            nt.links.new(vector or gen, mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        else:
            nt.links.new(vector or gen, n.inputs["Vector"])
        return n

    def ramp_node(loc, stops, colors):
        r = nt.nodes.new("ShaderNodeValToRGB")
        r.location = loc
        el = r.color_ramp.elements
        el[0].position = stops[0]
        el[0].color = rgba(colors[0])
        el[1].position = stops[1]
        el[1].color = rgba(colors[1])
        return r

    # --- worn paint mask -----------------------------------------------------
    n_wear = noise_node(4.8, 8.0, 0.62, 0.35, (-900, 380))
    wear_r = ramp_node((-620, 380), (0.40, 0.54), ((0, 0, 0), (1, 1, 1)))
    nt.links.new(n_wear.outputs["Fac"], wear_r.inputs["Fac"])

    n_scuff = noise_node(31.0, 5.0, 0.7, 0.15, (-900, 160))
    scuff_r = ramp_node((-620, 160), (0.34, 0.5), ((0.35, 0.35, 0.35), (1, 1, 1)))
    nt.links.new(n_scuff.outputs["Fac"], scuff_r.inputs["Fac"])
    mul_wear = nt.nodes.new("ShaderNodeMath")
    mul_wear.operation = "MULTIPLY"
    mul_wear.location = (-380, 320)
    nt.links.new(wear_r.outputs["Color"], mul_wear.inputs[0])
    nt.links.new(scuff_r.outputs["Color"], mul_wear.inputs[1])

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1030, 620)
    nt.links.new(gen, sep.inputs["Vector"])
    top = nt.nodes.new("ShaderNodeMath")
    top.operation = "GREATER_THAN"
    top.location = (-840, 620)
    top.inputs[1].default_value = 0.93
    nt.links.new(sep.outputs["Z"], top.inputs[0])

    m_side = nt.nodes.new("ShaderNodeMath")
    m_side.operation = "MULTIPLY"
    m_side.location = (-170, 360)
    m_side.inputs[1].default_value = 0.78
    nt.links.new(mul_wear.outputs[0], m_side.inputs[0])
    m_top = nt.nodes.new("ShaderNodeMath")
    m_top.operation = "MULTIPLY"
    m_top.location = (-170, 520)
    m_top.inputs[1].default_value = 0.30
    nt.links.new(top.outputs[0], m_top.inputs[0])
    add_cov = nt.nodes.new("ShaderNodeMath")
    add_cov.operation = "ADD"
    add_cov.location = (20, 420)
    nt.links.new(m_side.outputs[0], add_cov.inputs[0])
    nt.links.new(m_top.outputs[0], add_cov.inputs[1])
    coat_r = ramp_node((210, 420), (0.36, 0.58), ((0, 0, 0), (1, 1, 1)))
    nt.links.new(add_cov.outputs[0], coat_r.inputs["Fac"])

    # --- raw plywood colour --------------------------------------------------
    n_grain = noise_node(1.0, 6.0, 0.62, 0.3, (-900, -140), vector=obj,
                         stretch=(2.2, 46.0, 26.0))
    wood_r = ramp_node((-620, -120), (0.32, 0.7),
                       (hex_lin("#52361e"), hex_lin("#9a6e43")))
    nt.links.new(n_grain.outputs["Fac"], wood_r.inputs["Fac"])

    # lamination bands across the cut edges (z-dependent)
    zscale = nt.nodes.new("ShaderNodeMath")
    zscale.operation = "MULTIPLY"
    zscale.location = (-1080, -360)
    zscale.inputs[1].default_value = 92.0
    nt.links.new(sep.outputs["Z"], zscale.inputs[0])
    sine = nt.nodes.new("ShaderNodeMath")
    sine.operation = "SINE"
    sine.location = (-900, -360)
    nt.links.new(zscale.outputs[0], sine.inputs[0])
    ply_r = ramp_node((-700, -380), (-0.55, -0.05), ((0.45, 0.45, 0.45), (1, 1, 1)))
    nt.links.new(sine.outputs[0], ply_r.inputs["Fac"])
    wood_mul = nt.nodes.new("ShaderNodeMixRGB")
    wood_mul.blend_type = "MULTIPLY"
    wood_mul.location = (-360, -140)
    wood_mul.inputs["Fac"].default_value = 1.0
    nt.links.new(wood_r.outputs["Color"], wood_mul.inputs["Color1"])
    nt.links.new(ply_r.outputs["Color"], wood_mul.inputs["Color2"])

    # --- pale paint colour ---------------------------------------------------
    n_paint = noise_node(13.0, 5.0, 0.6, 0.2, (-900, -640))
    paint_r = ramp_node((-620, -640), (0.3, 0.72),
                        (hex_lin("#8f8a7d"), hex_lin("#cfc9b8")))
    nt.links.new(n_paint.outputs["Fac"], paint_r.inputs["Fac"])
    # subtle scuffs in the paint
    n_dirt = noise_node(46.0, 4.0, 0.7, 0.1, (-900, -860))
    dirt_r = ramp_node((-620, -860), (0.3, 0.48), ((0.52, 0.50, 0.45), (1, 1, 1)))
    nt.links.new(n_dirt.outputs["Fac"], dirt_r.inputs["Fac"])
    paint_mul = nt.nodes.new("ShaderNodeMixRGB")
    paint_mul.blend_type = "MULTIPLY"
    paint_mul.location = (-340, -640)
    paint_mul.inputs["Fac"].default_value = 1.0
    nt.links.new(paint_r.outputs["Color"], paint_mul.inputs["Color1"])
    nt.links.new(dirt_r.outputs["Color"], paint_mul.inputs["Color2"])

    # --- combine -------------------------------------------------------------
    col_mix = nt.nodes.new("ShaderNodeMixRGB")
    col_mix.blend_type = "MIX"
    col_mix.location = (420, 140)
    nt.links.new(coat_r.outputs["Color"], col_mix.inputs["Fac"])
    nt.links.new(wood_mul.outputs["Color"], col_mix.inputs["Color1"])
    nt.links.new(paint_mul.outputs["Color"], col_mix.inputs["Color2"])
    nt.links.new(col_mix.outputs["Color"], p.inputs["Base Color"])

    rough = nt.nodes.new("ShaderNodeMath")
    rough.operation = "MULTIPLY_ADD"
    rough.location = (400, -80)
    rough.inputs[1].default_value = -0.20
    rough.inputs[2].default_value = 0.74
    nt.links.new(coat_r.outputs["Color"], rough.inputs[0])
    nt.links.new(rough.outputs[0], p.inputs["Roughness"])
    set_input(p, "Specular IOR Level", 0.35)

    # bump: grain + paint orange peel
    bump_noise = noise_node(26.0, 5.0, 0.65, 0.15, (60, -400), vector=gen)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (360, -320)
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.006
    nt.links.new(bump_noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def make_asphalt_material():
    mat, nt = fresh_mat("MAT_Asphalt")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 60)
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.location = (-650, 140)
    set_input(n1, "Scale", 48.0)
    set_input(n1, "Detail", 8.0)
    set_input(n1, "Roughness", 0.72)
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.location = (-420, 140)
    r.color_ramp.elements[0].position = 0.35
    r.color_ramp.elements[0].color = rgba(hex_lin("#0b0d11"))
    r.color_ramp.elements[1].position = 0.7
    r.color_ramp.elements[1].color = rgba(hex_lin("#181b20"))
    nt.links.new(n1.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], p.inputs["Base Color"])
    set_input(p, "Roughness", 0.62)
    set_input(p, "Specular IOR Level", 0.35)
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.location = (-650, -180)
    set_input(n2, "Scale", 115.0)
    set_input(n2, "Detail", 4.0)
    set_input(n2, "Roughness", 0.75)
    nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-240, -200)
    bump.inputs["Strength"].default_value = 0.55
    bump.inputs["Distance"].default_value = 0.016
    nt.links.new(n2.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def make_noisy_stone(name, color_a, color_b, scale=5.0, roughness=0.82,
                     bump_strength=0.3, bump_dist=0.02, spec=0.25):
    mat, nt = fresh_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 60)
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.location = (-650, 140)
    set_input(n1, "Scale", scale)
    set_input(n1, "Detail", 7.0)
    set_input(n1, "Roughness", 0.68)
    set_input(n1, "Distortion", 0.3)
    nt.links.new(tc.outputs["Object"], n1.inputs["Vector"])
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.location = (-420, 140)
    r.color_ramp.elements[0].position = 0.34
    r.color_ramp.elements[0].color = rgba(color_a)
    r.color_ramp.elements[1].position = 0.7
    r.color_ramp.elements[1].color = rgba(color_b)
    nt.links.new(n1.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], p.inputs["Base Color"])
    set_input(p, "Roughness", roughness)
    set_input(p, "Specular IOR Level", spec)
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.location = (-650, -180)
    set_input(n2, "Scale", scale * 8.0)
    set_input(n2, "Detail", 5.0)
    nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-240, -200)
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = bump_dist
    nt.links.new(n2.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    return mat


def make_hair_material():
    mat, nt = fresh_mat("MAT_Hair")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    set_input(p, "Base Color", hex_lin("#060504"))
    set_input(p, "Roughness", 0.46)
    set_input(p, "Specular IOR Level", 0.26)
    set_input(p, "Anisotropic", 0.35)
    set_input(p, "Sheen Weight", 0.08)
    set_input(p, "Sheen Tint", hex_lin("#4a3222"))
    set_input(p, "Coat Weight", 0.03)
    set_input(p, "Coat Roughness", 0.36)
    return mat


# ----------------------------------------------------------------------------
# Mesh primitives
# ----------------------------------------------------------------------------

def add_mesh_obj(name, verts, faces, coll, mat=None, smooth=True):
    me = bpy.data.meshes.new(name + "_mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    if not smooth:
        for poly in me.polygons:
            poly.use_smooth = False
    else:
        for poly in me.polygons:
            poly.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


def fix_normals(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def orient_outward(obj, center):
    center = Vector(center)
    score = 0.0
    for p in obj.data.polygons:
        score += (p.center - center).dot(p.normal) * p.area
    if score < 0.0:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()


def catmull_chain(points, subdiv=4):
    pts = [tuple(float(c) for c in p) for p in points]
    dim = len(pts[0])
    n = len(pts)
    out = []
    for i in range(n - 1):
        p0 = pts[max(i - 1, 0)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(i + 2, n - 1)]
        for s in range(subdiv):
            t = s / subdiv
            t2 = t * t
            t3 = t2 * t
            q = []
            for d in range(dim):
                a = 2 * p1[d]
                b = -p0[d] + p2[d]
                c = 2 * p0[d] - 5 * p1[d] + 4 * p2[d] - p3[d]
                e = -p0[d] + 3 * p1[d] - 3 * p2[d] + p3[d]
                q.append(0.5 * (a + b * t + c * t2 + e * t3))
            out.append(tuple(q))
    out.append(pts[-1])
    return out


def smooth_noise(x, y, z, seed=0.0):
    return noise.noise(Vector((x + seed * 13.17, y + seed * 7.31, z + seed * 3.97)))


def make_loft(name, profile, coll, mat, segments=72, subdiv=4, seed=1.0,
              lump=0.035, cap_bottom=True, cap_top=True):
    """profile entries: (z, rx, ry, cy) or (z, rx, ry, cy, cx)."""
    controls = [(p[0], p[1], p[2], p[3], p[4] if len(p) > 4 else 0.0) for p in profile]
    rings = catmull_chain(controls, subdiv)
    verts = []
    nseg = segments
    for ri, (z, rx, ry, cy, cx) in enumerate(rings):
        rx = max(rx, 1e-4)
        ry = max(ry, 1e-4)
        for j in range(nseg):
            a = TAU * j / nseg
            ca, sa = math.cos(a), math.sin(a)
            nval = (0.65 * smooth_noise(ca * 2.6, sa * 2.6, z * 4.2, seed)
                    + 0.35 * smooth_noise(ca * 7.0, sa * 7.0, z * 10.0, seed + 2.4))
            m = 1.0 + lump * nval
            verts.append((cx + rx * ca * m, cy + ry * sa * m, z + 0.004 * lump / 0.035 * smooth_noise(ca * 4.0, sa * 4.0, z * 5.0, seed + 7.1)))
    faces = []
    nr = len(rings)
    for i in range(nr - 1):
        for j in range(nseg):
            a = i * nseg + j
            b = i * nseg + (j + 1) % nseg
            c = (i + 1) * nseg + j
            d = (i + 1) * nseg + (j + 1) % nseg
            faces.append((a, b, d, c))
    if cap_bottom:
        ci = len(verts)
        z, rx, ry, cy, cx = rings[0]
        verts.append((cx, cy, z - 0.004))
        for j in range(nseg):
            faces.append((ci, (j + 1) % nseg, j))
    if cap_top:
        ci = len(verts)
        z, rx, ry, cy, cx = rings[-1]
        verts.append((cx, cy, z + 0.004))
        base = (nr - 1) * nseg
        for j in range(nseg):
            faces.append((ci, base + j, base + (j + 1) % nseg))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    fix_normals(obj)
    return obj


def make_sweep(name, ctrl_points, radii, coll, mat, sides=24, subdiv=4,
               seed=2.0, lump=0.035, ref_normal=None, cap=True):
    """Sweep an (optionally elliptical) tube along control points.
    radii entries can be floats or (r_a, r_b) pairs."""
    rad_pairs = []
    for r in radii:
        if isinstance(r, (tuple, list)):
            rad_pairs.append((float(r[0]), float(r[1])))
        else:
            rad_pairs.append((float(r), float(r)))
    pts_ctrl = [(float(p[0]), float(p[1]), float(p[2])) for p in ctrl_points]
    pts = [Vector(p) for p in catmull_chain(pts_ctrl, subdiv)]
    rads = catmull_chain(rad_pairs, subdiv)
    n = len(pts)
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized())
    ref = Vector(ref_normal) if ref_normal is not None else Vector((0.0, 1.0, 0.0))
    if abs(ref.dot(tangents[0])) > 0.92:
        ref = Vector((1.0, 0.0, 0.0))
    nrm = (ref - tangents[0] * ref.dot(tangents[0])).normalized()
    frames = []
    prev_t = tangents[0]
    for i, t in enumerate(tangents):
        if i > 0:
            q = prev_t.rotation_difference(t)
            nrm = (q @ nrm)
            nrm = (nrm - t * nrm.dot(t)).normalized()
            prev_t = t
        b = t.cross(nrm).normalized()
        frames.append((nrm.copy(), b))
    verts = []
    for i in range(n):
        c = pts[i]
        na, nb = frames[i]
        r1 = max(rads[i][0], 1e-4)
        r2 = max(rads[i][1], 1e-4)
        t = tangents[i]
        for j in range(sides):
            a = TAU * j / sides
            ca, sa = math.cos(a), math.sin(a)
            nval = smooth_noise(ca * 2.2, sa * 2.2, i * 0.21, seed)
            m = 1.0 + lump * nval
            verts.append(c + (na * ca * r1 + nb * sa * r2) * m)
    faces = []
    for i in range(n - 1):
        for j in range(sides):
            a = i * sides + j
            b = i * sides + (j + 1) % sides
            c = (i + 1) * sides + j
            d = (i + 1) * sides + (j + 1) % sides
            faces.append((a, b, d, c))
    if cap:
        c0 = len(verts)
        verts.append(pts[0] - tangents[0] * 0.006)
        for j in range(sides):
            faces.append((c0, (j + 1) % sides, j))
        c1 = len(verts)
        verts.append(pts[-1] + tangents[-1] * 0.006)
        base = (n - 1) * sides
        for j in range(sides):
            faces.append((c1, base + j, base + (j + 1) % sides))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    fix_normals(obj)
    return obj


def make_elliptic_torus(name, center, ax, ay, tube_r, tube_v, coll, mat,
                        axis_x=(1, 0, 0), axis_y=(0, 1, 0), seg_major=96,
                        seg_minor=14, seed=3.0, lump=0.05):
    center = Vector(center)
    ex = Vector(axis_x).normalized()
    ey = Vector(axis_y).normalized()
    ez = ex.cross(ey).normalized()
    verts = []
    for i in range(seg_major):
        u = TAU * i / seg_major
        cu, su = math.cos(u), math.sin(u)
        base = center + ex * (ax * cu) + ey * (ay * su)
        radial = (ex * (cu / max(ax, 1e-4)) + ey * (su / max(ay, 1e-4))).normalized()
        for j in range(seg_minor):
            v = TAU * j / seg_minor
            cv, sv = math.cos(v), math.sin(v)
            lval = (0.6 * smooth_noise(cu * 3.1, su * 3.1, cv * 1.7 + sv * 1.1, seed)
                    + 0.4 * smooth_noise(cu * 8.0, su * 8.0, v * 2.0, seed + 4.3))
            m = 1.0 + lump * lval
            # elongate the tube slightly along the ring normal (thickness both sides)
            verts.append(base + radial * (tube_r * cv * m) + ez * (tube_v * sv * m))
    faces = []
    for i in range(seg_major):
        ni = (i + 1) % seg_major
        for j in range(seg_minor):
            nj = (j + 1) % seg_minor
            a = i * seg_minor + j
            b = ni * seg_minor + j
            c = ni * seg_minor + nj
            d = i * seg_minor + nj
            faces.append((a, b, c, d))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    fix_normals(obj)
    return obj


def make_circular_torus(name, center, major_r, minor_r, coll, mat,
                        rotation=None, seg_major=80, seg_minor=14, seed=4.0,
                        lump=0.05, minor_v=None):
    rot = rotation if rotation is not None else Matrix.Identity(3)
    if isinstance(rot, Euler):
        rot = rot.to_matrix()
    elif isinstance(rot, (tuple, list)):
        rot = Euler(rot).to_matrix()
    ex = rot @ Vector((1, 0, 0))
    ey = rot @ Vector((0, 1, 0))
    return make_elliptic_torus(name, center, major_r, major_r, minor_r,
                               minor_v if minor_v is not None else minor_r,
                               coll, mat, axis_x=ex, axis_y=ey,
                               seg_major=seg_major, seg_minor=seg_minor,
                               seed=seed, lump=lump)


def ellipsoid_mesh(name, center, scale, coll, mat, rot=None, rings=20, segs=32,
                   keep_fn=None, lump=0.0, seed=5.0, smooth=True):
    """UV ellipsoid with optional per-face keep filter on unit-sphere direction."""
    center = Vector(center)
    scale = Vector(scale)
    rot = rot if rot is not None else Matrix.Identity(3)
    if isinstance(rot, Euler):
        rot = rot.to_matrix()

    def place(u):
        v = Vector((u[0] * scale.x, u[1] * scale.y, u[2] * scale.z))
        v = rot @ v
        return center + v

    verts = [place((0, 0, 1))]
    for i in range(1, rings):
        theta = math.pi * i / rings
        st, ct = math.sin(theta), math.cos(theta)
        for j in range(segs):
            phi = TAU * j / segs
            verts.append(place((st * math.cos(phi), st * math.sin(phi), ct)))
    south = len(verts)
    verts.append(place((0, 0, -1)))

    def keep(direction):
        if keep_fn is None:
            return True
        return keep_fn(direction)

    faces = []
    # north cap
    for j in range(segs):
        nj = (j + 1) % segs
        d = Vector((0.5 * (0.0), 0.0, 1.0))
        # sample mid direction properly
        phi = TAU * (j + 0.5) / segs
        th = 0.5 * math.pi / rings
        d = Vector((math.sin(th) * math.cos(phi), math.sin(th) * math.sin(phi), math.cos(th)))
        if keep(d):
            faces.append((0, 1 + j, 1 + nj))
    for i in range(rings - 2):
        for j in range(segs):
            nj = (j + 1) % segs
            a = 1 + i * segs + j
            b = 1 + i * segs + nj
            c = 1 + (i + 1) * segs + nj
            d = 1 + (i + 1) * segs + j
            th = math.pi * (i + 1.5) / rings
            phi = TAU * (j + 0.5) / segs
            dm = Vector((math.sin(th) * math.cos(phi), math.sin(th) * math.sin(phi), math.cos(th)))
            if keep(dm):
                faces.append((a, d, c, b))
    for j in range(segs):
        nj = (j + 1) % segs
        phi = TAU * (j + 0.5) / segs
        th = math.pi - 0.5 * math.pi / rings
        d = Vector((math.sin(th) * math.cos(phi), math.sin(th) * math.sin(phi), math.cos(th)))
        if keep(d):
            faces.append((south, 1 + (rings - 2) * segs + nj, 1 + (rings - 2) * segs + j))
    me = bpy.data.meshes.new(name + "_mesh")
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    for poly in me.polygons:
        poly.use_smooth = smooth
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    if mat is not None:
        me.materials.append(mat)
    if lump > 0.0:
        apply_lump(obj, lump, seed)
    return obj


def apply_lump(obj, amp, seed=1.0, freq=9.0):
    me = obj.data
    for v in me.vertices:
        p = v.co
        n = v.normal
        d = smooth_noise(p.x * freq, p.y * freq, p.z * freq, seed)
        v.co = p + n * (amp * d)
    me.update()


def voxel_union(name, parts, voxel_size, smooth_iters, coll, mat, seed=1.0,
                lump=0.0, uv_segments=(24, 16)):
    """parts: list of (center, scale[, euler_rotation]).  Fuses primitives with voxel remesh."""
    bm = bmesh.new()
    for part in parts:
        center = Vector(part[0])
        scale = Vector(part[1])
        rot = part[2] if len(part) > 2 else None
        if rot is not None and not isinstance(rot, Matrix):
            rot = Euler(rot).to_matrix()
        elif rot is None:
            rot = Matrix.Identity(3)
        mat4 = Matrix.Translation(center) @ rot.to_4x4() @ Matrix.Diagonal((scale.x, scale.y, scale.z, 1.0))
        bmesh.ops.create_uvsphere(bm, u_segments=uv_segments[0], v_segments=uv_segments[1],
                                  radius=1.0, matrix=mat4)
    me = bpy.data.meshes.new(name + "_union")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    me.remesh_voxel_size = voxel_size
    me.use_remesh_preserve_volume = True
    me.remesh_voxel_adaptivity = 0.0
    bpy.ops.object.voxel_remesh()
    obj = bpy.context.view_layer.objects.active
    if smooth_iters > 0:
        mod = obj.modifiers.new("SculptSmooth", "SMOOTH")
        mod.factor = 0.62
        mod.iterations = smooth_iters
        bpy.ops.object.modifier_apply(modifier=mod.name)
    me = obj.data
    me.materials.clear()
    me.materials.append(mat)
    for poly in me.polygons:
        poly.use_smooth = True
    if lump > 0.0:
        apply_lump(obj, lump, seed, freq=14.0)
    return obj


def rounded_loop_points(cx, cy, cz, half_w, half_h, radius, axis="XZ", steps=10):
    """Rounded rectangle loop for glasses rims (closed loop)."""
    pts = []
    corners = [(half_w - radius, half_h - radius), (-(half_w - radius), half_h - radius),
               (-(half_w - radius), -(half_h - radius)), (half_w - radius, -(half_h - radius))]
    angle_ranges = [(0, 90), (90, 180), (180, 270), (270, 360)]
    for (sx, sz), (a0, a1) in zip(corners, angle_ranges):
        for s in range(steps):
            a = math.radians(a0 + (a1 - a0) * s / steps)
            x = cx + sx + radius * math.cos(a)
            z = cz + sz + radius * math.sin(a)
            if axis == "XZ":
                pts.append((x, cy, z))
            else:
                pts.append((x, y_plane, z) if False else (x, cy, z))
    return pts


def make_curve_tube(name, splines, bevel_depth, coll, mat, cyclic=False,
                    bevel_resolution=2, resolution_u=8):
    """splines: list of lists of 3D points; each becomes a poly/bezier spline."""
    cu = bpy.data.curves.new(name + "_curve", "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = resolution_u
    cu.bevel_depth = bevel_depth
    cu.bevel_resolution = bevel_resolution
    cu.use_fill_caps = True
    for pts in splines:
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(len(pts) - 1)
        for bp, co in zip(sp.bezier_points, pts):
            bp.co = co
            bp.handle_left_type = "AUTO"
            bp.handle_right_type = "AUTO"
        sp.use_cyclic_u = cyclic
        sp.resolution_u = resolution_u
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    cu.materials.append(mat)
    return ob


def simple_rod(name, p0, p1, radius, coll, mat, sides=12):
    return make_sweep(name, [p0, p1], [radius, radius], coll, mat, sides=sides,
                      subdiv=1, seed=1.0, lump=0.0, cap=True)


# ----------------------------------------------------------------------------
# Surface sampling, LED packing, and tinsel fibres
# ----------------------------------------------------------------------------

class SurfaceSampler:
    def __init__(self, obj, predicate=None):
        me = obj.data
        verts = me.vertices
        self.tris = []
        weights = []
        for poly in me.polygons:
            idx = list(poly.vertices)
            if len(idx) < 3:
                continue
            n = poly.normal.copy()
            if n.length < 1e-8:
                continue
            n.normalize()
            area = poly.area
            if area <= 1e-10:
                continue
            k = len(idx) - 2
            tri_ids = []
            for t in range(k):
                a, b, c = idx[0], idx[t + 1], idx[t + 2]
                if predicate is not None:
                    center = (verts[a].co + verts[b].co + verts[c].co) / 3.0
                    if not predicate(center, n):
                        continue
                tri_ids.append((verts[a].co.copy(), verts[b].co.copy(), verts[c].co.copy(), n))
            if not tri_ids:
                continue
            w = area / len(tri_ids)
            for tri in tri_ids:
                self.tris.append(tri)
                weights.append(w)
        total = 0.0
        self.cum = []
        for w in weights:
            total += w
            self.cum.append(total)
        self.total = total
        if total <= 0:
            raise ValueError(f"Sampler for {obj.name} found no eligible faces")

    def sample(self, rng):
        r = rng.random() * self.total
        i = bisect.bisect_left(self.cum, r)
        if i >= len(self.tris):
            i = len(self.tris) - 1
        v0, v1, v2, n = self.tris[i]
        a = math.sqrt(rng.random())
        b = rng.random()
        p = v0 * (1.0 - a) + v1 * (a * (1.0 - b)) + v2 * (a * b)
        return p, n


_ICO_CACHE = {}


def _ico_template():
    if 1 not in _ICO_CACHE:
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
        verts = [v.co.copy() for v in bm.verts]
        faces = []
        for f in bm.faces:
            faces.append(tuple(v.index for v in f.verts))
        bm.free()
        _ICO_CACHE[1] = (verts, faces)
    return _ICO_CACHE[1]


def add_leds(name, core_obj, count, mat, coll, radius=0.0066, offset=0.022,
             seed=11, size_jitter=0.16, predicate=None, clump=0.0,
             lateral_jitter=0.018):
    sampler = SurfaceSampler(core_obj, predicate)
    rng = random.Random(seed)
    tv, tf = _ico_template()
    verts = []
    faces = []
    for i in range(count):
        p, n = sampler.sample(rng)
        # tangent jitter to spread lights organically
        t1 = n.cross(Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))))
        if t1.length < 1e-5:
            t1 = n.orthogonal()
        t1.normalize()
        t2 = n.cross(t1)
        p = p + n * (offset * rng.uniform(0.84, 1.14)) + t1 * rng.uniform(-lateral_jitter, lateral_jitter) + t2 * rng.uniform(-lateral_jitter, lateral_jitter)
        r = radius * rng.uniform(1.0 - size_jitter, 1.0 + size_jitter * 0.55)
        base = len(verts)
        for v in tv:
            verts.append((p.x + v.x * r, p.y + v.y * r, p.z + v.z * r * 0.92))
        for f in tf:
            faces.append((base + f[0], base + f[1], base + f[2]))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    obj["led_count"] = count
    return obj


def add_ellipse_leds(name, center, ax, az, count, mat, coll, radius=0.0062,
                     seed=7, radial_jitter=0.012, depth_jitter=0.006):
    """Hand-place bulbs around an XZ ellipse (used for the gold hood halo)."""
    rng = random.Random(seed)
    cv = Vector((center[0], center[1], center[2]))
    tv, tf = _ico_template()
    verts = []
    faces = []
    for i in range(count):
        a = TAU * (i + 0.5) / count + rng.uniform(-0.055, 0.055)
        rr = 1.0 + rng.uniform(-radial_jitter, radial_jitter)
        p = cv + Vector((ax * rr * math.cos(a),
                         depth_jitter * rng.uniform(-1.0, 1.0),
                         az * rr * math.sin(a)))
        r = radius * rng.uniform(0.88, 1.12)
        base = len(verts)
        for v in tv:
            verts.append((p.x + v.x * r, p.y + v.y * r, p.z + v.z * r * 0.94))
        for f in tf:
            faces.append((base + f[0], base + f[1], base + f[2]))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    obj["led_count"] = count
    return obj


def add_fuzz(name, core_obj, count, mat, coll, length=(0.024, 0.046),
             width=(0.0022, 0.0040), seed=21, normal_bias=0.9, spread=0.6,
             droop=0.35, inset=0.004, guard_frac=0.1, guard_len=1.3,
             curl=0.18, predicate=None, lateral=0.003, splay=0.0):
    """Grow tapered three-sided tinsel fibres off sampled core faces."""
    sampler = SurfaceSampler(core_obj, predicate)
    rng = random.Random(seed)
    verts = []
    faces = []
    Z = Vector((0.0, 0.0, 1.0))
    factors = (1.0, 0.66, 0.14)
    for _ in range(count):
        p, n = sampler.sample(rng)
        rv = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
        tang = rv - n * rv.dot(n)
        if tang.length < 1e-5:
            tang = n.orthogonal()
        tang.normalize()
        tang2 = n.cross(tang).normalized()
        L = rng.uniform(*length)
        w = rng.uniform(*width)
        if rng.random() < guard_frac:
            L *= guard_len
            w *= 0.82
        d = (n * normal_bias + tang * (rng.uniform(-1, 1) * spread)
             + Z * (droop * rng.uniform(-0.25, 1.0)) * 0.55)
        if d.length < 1e-4:
            d = n.copy()
        d.normalize()
        root = p - n * inset + tang * rng.uniform(-1, 1) * lateral + tang2 * rng.uniform(-1, 1) * lateral
        if splay > 0:
            root = root + n * rng.uniform(0.0, splay)
        cu = curl * L * rng.uniform(-1, 1)
        q1 = root + d * (L * 0.52) + tang2 * (cu * 0.45)
        q2 = root + d * L + Z * (-droop * L * 0.32) + tang2 * (cu * 1.2)
        centers = (root, q1, q2)
        # frame around d
        b1 = d.cross(tang2)
        if b1.length < 1e-5:
            b1 = d.orthogonal()
        b1.normalize()
        b2 = d.cross(b1).normalized()
        base = len(verts)
        phase = rng.uniform(0, TAU)
        for k, c in enumerate(centers):
            rr = w * factors[k]
            for m in range(3):
                a = phase + m * TAU / 3.0
                off = b1 * (math.cos(a) * rr) + b2 * (math.sin(a) * rr)
                verts.append((c.x + off.x, c.y + off.y, c.z + off.z))
        for k in range(2):
            for m in range(3):
                a = base + k * 3 + m
                b = base + k * 3 + (m + 1) % 3
                c = base + (k + 1) * 3 + (m + 1) % 3
                d2 = base + (k + 1) * 3 + m
                faces.append((a, b, c, d2))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    obj["fibre_count"] = count
    return obj


def add_hair_tufts(name, cap_obj, count, mat, coll, seed=71, length=(0.032, 0.062),
                   width=(0.0032, 0.0052), head_y=-0.042):
    sampler = SurfaceSampler(cap_obj)
    rng = random.Random(seed)
    verts = []
    faces = []
    for _ in range(count):
        p, n = sampler.sample(rng)
        # hair wants to lift up and sweep back / sideways, even on the forehead edge
        # a slightly off-centre part: hair at the front sweeps across and up
        sweep = 1.15 if p.x > -0.01 else -0.15
        d = Vector((sweep * 0.42 + rng.uniform(-0.22, 0.22),
                    0.32 + rng.uniform(-0.15, 0.2),
                    0.92 + rng.uniform(-0.1, 0.18)))
        d.normalize()
        L = rng.uniform(*length)
        if p.y < head_y - 0.035:  # longer sculpted quiff at the front
            L *= 1.12
        w = rng.uniform(*width)
        root = p - n * 0.014
        q1 = root + d * (L * 0.42) + Vector((rng.uniform(-0.004, 0.004), 0.0, 0.002))
        q2 = q1 + d * (L * 0.44) + Vector((rng.uniform(-0.008, 0.008), L * 0.18, -L * 0.12))
        q3 = q2 + Vector((rng.uniform(-0.010, 0.010), L * 0.25, -L * 0.20))
        centers = (root, q1, q2, q3)
        factors = (1.0, 0.92, 0.62, 0.12)
        t = d
        b1 = t.cross(Vector((0.0, 1.0, 0.0)))
        if b1.length < 1e-4:
            b1 = t.orthogonal()
        b1.normalize()
        b2 = t.cross(b1).normalized()
        base = len(verts)
        phase = rng.uniform(0, TAU)
        for k, c in enumerate(centers):
            rr = w * factors[k]
            for m in range(3):
                a = phase + m * TAU / 3.0
                off = b1 * (math.cos(a) * rr) + b2 * (math.sin(a) * rr * 0.7)
                verts.append((c.x + off.x, c.y + off.y, c.z + off.z))
        for k in range(3):
            for m in range(3):
                a = base + k * 3 + m
                b = base + k * 3 + (m + 1) % 3
                c = base + (k + 1) * 3 + (m + 1) % 3
                d2 = base + (k + 1) * 3 + m
                faces.append((a, b, c, d2))
    obj = add_mesh_obj(name, verts, faces, coll, mat)
    obj["fibre_count"] = count
    return obj


def join_smooth_tubes(name, tubes, coll, mat, sides=10, subdiv=2, seed=1.0):
    """Build one mesh from many sweep tube definitions: [(points, radii), ...]."""
    verts = []
    faces = []
    for ci, (ctrl, radii) in enumerate(tubes):
        tmp = make_sweep(f"_tmp_{name}_{ci}", ctrl, radii, coll, mat, sides=sides,
                         subdiv=subdiv, seed=seed + ci, lump=0.0, cap=True)
        base = len(verts)
        verts.extend([tuple(v.co) for v in tmp.data.vertices])
        faces.extend([tuple(base + i for i in poly.vertices) for poly in tmp.data.polygons])
        me = tmp.data
        bpy.data.objects.remove(tmp, do_unlink=True)
        bpy.data.meshes.remove(me)
    return add_mesh_obj(name, verts, faces, coll, mat)


def bevel_box(name, location, size, coll, mat, bevel_width=0.015, bevel_segments=2):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    ob = bpy.context.object
    ob.name = name
    ob.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel_width > 0:
        mod = ob.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel_width
        mod.segments = bevel_segments
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(40)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    for poly in ob.data.polygons:
        poly.use_smooth = False
    # move to target collection
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    coll.objects.link(ob)
    if mat is not None:
        ob.data.materials.append(mat)
    return ob
