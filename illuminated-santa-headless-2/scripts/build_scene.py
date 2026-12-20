"""Build the Luminous Santa photo-op scene.

Run headless:
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scripts/build_scene.py

Everything is generated procedurally here: armature, tinsel cloth, fibre tufts,
LEDs, the person inside the hood, street set, lighting, compositor and camera.
"""

from __future__ import annotations

import math
import os
import random
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

# ---------------------------------------------------------------------------
# Paths, constants, small utilities
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
RENDER_DIR = PROJECT / "renders"
RENDER_DIR.mkdir(parents=True, exist_ok=True)

SEED = 4400
ZP = 0.075  # top of the plywood platform
TAU = math.tau
PI = math.pi


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def np_vec(v):
    return np.asarray(v, dtype=np.float64)


def catmull_point(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return 0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2 + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)


def sample_catmull(points, per_seg=12, closed=False):
    pts = [np_vec(p) for p in points]
    n = len(pts)
    out, tvals = [], []
    if closed:
        segs = n
        for i in range(segs):
            p0, p1, p2, p3 = pts[(i - 1) % n], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            for k in range(per_seg):
                t = k / per_seg
                out.append(catmull_point(p0, p1, p2, p3, t))
                tvals.append(i + t)
        out.append(out[0].copy())
        tvals.append(segs)
    else:
        for i in range(n - 1):
            p0 = pts[max(i - 1, 0)]
            p1 = pts[i]
            p2 = pts[i + 1]
            p3 = pts[min(i + 2, n - 1)]
            last = per_seg + (1 if i == n - 2 else 0)
            for k in range(last):
                t = k / per_seg
                out.append(catmull_point(p0, p1, p2, p3, t))
                tvals.append(i + t)
    return np.asarray(out, dtype=np.float64), np.asarray(tvals, dtype=np.float64)


def sample_catmull_scalar(values, per_seg=12, closed=False):
    vals = [float(v) for v in values]
    n = len(vals)
    out = []
    if closed:
        for i in range(n):
            p0, p1, p2, p3 = vals[(i - 1) % n], vals[i], vals[(i + 1) % n], vals[(i + 2) % n]
            for k in range(per_seg):
                out.append(float(catmull_point(p0, p1, p2, p3, k / per_seg)))
        out.append(out[0])
    else:
        for i in range(n - 1):
            p0 = vals[max(i - 1, 0)]
            p1 = vals[i]
            p2 = vals[i + 1]
            p3 = vals[min(i + 2, n - 1)]
            last = per_seg + (1 if i == n - 2 else 0)
            for k in range(last):
                out.append(float(catmull_point(p0, p1, p2, p3, k / per_seg)))
    return np.asarray(out, dtype=np.float64)


def normalize_rows(a):
    ln = np.linalg.norm(a, axis=-1, keepdims=True)
    return a / np.maximum(ln, 1e-12)


# ---------------------------------------------------------------------------
# Scene reset and collections
# ---------------------------------------------------------------------------

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "Luminous_Santa"
scene.unit_settings.system = "METRIC"
scene.unit_settings.length_unit = "METERS"

T0 = time.time()


def new_collection(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


COL_PROP = new_collection("01_Santa_Prop")
COL_PERSON = new_collection("02_Person_Inside")
COL_STAGE = new_collection("03_Platform")
COL_BG = new_collection("04_Night_Street")
COL_LIGHTS = new_collection("05_Lighting")
COL_CAM = new_collection("06_Camera")
COL_EXPORT = new_collection("99_GLB_Export")


def empty(name, loc, coll, parent=None, size=0.15, kind="PLAIN_AXES"):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = kind
    e.empty_display_size = size
    e.location = loc
    coll.objects.link(e)
    if parent is not None:
        e.parent = parent
    return e


prop_root = empty("LUMINOUS_SANTA_PROP", (0, 0, ZP), COL_PROP, size=0.35, kind="ARROWS")
person_root = empty("PERSON_INSIDE_PROP", (0, 0, ZP), COL_PERSON, size=0.25, kind="ARROWS")


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def srgb(hex_color):
    """sRGB hex to linear RGBA."""
    h = hex_color.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (*lin, 1.0)


def principled(name, base, rough=0.5, metal=0.0, emit=None, emit_strength=0.0,
               sheen=0.0, coat=0.0, coat_rough=0.08, alpha=1.0, transmission=0.0,
               ior=1.45, sss=0.0, sss_radius=(1.0, 0.35, 0.18), sss_scale=0.012,
               specular=0.5, double_sided=True):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tuple(base) if len(base) == 4 else (*base, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Alpha"].default_value = alpha
    bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Sheen Weight"].default_value = sheen
    bsdf.inputs["Sheen Roughness"].default_value = 0.45
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = coat_rough
    bsdf.inputs["Transmission Weight"].default_value = transmission
    bsdf.inputs["Subsurface Weight"].default_value = sss
    bsdf.inputs["Subsurface Radius"].default_value = sss_radius
    bsdf.inputs["Subsurface Scale"].default_value = sss_scale
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = tuple(emit) if len(emit) == 4 else (*emit, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    if alpha < 1.0:
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    mat.diffuse_color = (*[clamp(c) for c in base[:3]], alpha)
    mat["glb_base"] = [float(c) for c in base[:3]]
    return mat


def add_fuzz_nodes(mat, dark=None, light=None, scale=52.0, bump_strength=0.32, bump_dist=0.012,
                   noise_detail=4.0, stretch=(1.0, 1.0, 1.0), ramp_lo=0.36, ramp_hi=0.68, emission_boost=0.0):
    """Subtle fuzzy tinsel: sheen + noisy colour break-up + fine bump."""
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    base_now = tuple(bsdf.inputs["Base Color"].default_value)
    if dark is None:
        dark = tuple(c * 0.55 for c in base_now[:3]) + (1.0,)
    elif len(dark) == 3:
        dark = (*dark, 1.0)
    if light is None:
        light = tuple(min(1.0, c * 1.35 + 0.015) for c in base_now[:3]) + (1.0,)
    elif len(light) == 3:
        light = (*light, 1.0)
    tex = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (scale * stretch[0], scale * stretch[1], scale * stretch[2])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = noise_detail
    noise.inputs["Roughness"].default_value = 0.68
    noise.inputs["Distortion"].default_value = 0.55
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = ramp_lo
    ramp.color_ramp.elements[0].color = dark
    ramp.color_ramp.elements[1].position = ramp_hi
    ramp.color_ramp.elements[1].color = light
    nt.links.new(tex.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = bump_dist
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    if emission_boost:
        # Slight glowing variation along the fibre length.
        n2 = nt.nodes.new("ShaderNodeMath")
        n2.operation = "MULTIPLY_ADD"
        n2.inputs[1].default_value = emission_boost
        n2.inputs[2].default_value = bsdf.inputs["Emission Strength"].default_value
        nt.links.new(noise.outputs["Fac"], n2.inputs[0])
        nt.links.new(n2.outputs[0], bsdf.inputs["Emission Strength"])
    mat["glb_base"] = [float(c) for c in dark[:3]]
    mat.diffuse_color = tuple(dark)
    return mat


M = {}

# Tinsel cloth / fibres -------------------------------------------------------
M["RedCloth"] = principled("Red_Tinsel_Cloth", (0.085, 0.0012, 0.0028), rough=0.72, sheen=0.55,
                           emit=(1.0, 0.012, 0.016), emit_strength=0.05, coat=0.10)
add_fuzz_nodes(M["RedCloth"], dark=(0.032, 0.0005, 0.0012), light=(0.27, 0.0026, 0.006),
               scale=62.0, bump_strength=0.45, bump_dist=0.014, stretch=(1.0, 1.0, 2.4), emission_boost=0.16)

M["RedFuzzLight"] = principled("Red_Tinsel_Fibre_Light", (0.40, 0.0040, 0.008), rough=0.34, sheen=0.75,
                               coat=0.22, emit=(1.0, 0.012, 0.016), emit_strength=0.26)
M["RedFuzzDeep"] = principled("Red_Tinsel_Fibre_Deep", (0.095, 0.0012, 0.003), rough=0.42, sheen=0.65,
                              emit=(0.8, 0.006, 0.012), emit_strength=0.10)

M["WhiteCloth"] = principled("White_Tinsel_Cloth", (0.15, 0.25, 0.44), rough=0.62, sheen=0.85,
                             emit=(0.38, 0.62, 1.0), emit_strength=0.10, coat=0.10)
add_fuzz_nodes(M["WhiteCloth"], dark=(0.075, 0.14, 0.30), light=(0.42, 0.62, 0.95),
               scale=58.0, bump_strength=0.42, bump_dist=0.012, stretch=(1.0, 1.0, 2.1), emission_boost=0.16)

M["WhiteFuzzLight"] = principled("White_Tinsel_Fibre_Light", (0.54, 0.72, 1.0), rough=0.30, sheen=0.9,
                                 coat=0.2, emit=(0.38, 0.62, 1.0), emit_strength=0.50)
M["WhiteFuzzDeep"] = principled("White_Tinsel_Fibre_Deep", (0.14, 0.26, 0.54), rough=0.38, sheen=0.8,
                                emit=(0.28, 0.50, 1.0), emit_strength=0.16)

M["GoldCloth"] = principled("Gold_Tinsel_Cloth", (0.27, 0.065, 0.003), rough=0.62, sheen=0.75,
                            emit=(1.0, 0.25, 0.004), emit_strength=0.20, coat=0.15)
add_fuzz_nodes(M["GoldCloth"], dark=(0.075, 0.015, 0.001), light=(0.55, 0.17, 0.012),
               scale=60.0, bump_strength=0.42, bump_dist=0.011, stretch=(1.0, 1.0, 2.0), emission_boost=0.18)

M["GoldFuzzLight"] = principled("Gold_Tinsel_Fibre_Light", (0.95, 0.32, 0.020), rough=0.30, sheen=0.8,
                                coat=0.25, emit=(1.0, 0.25, 0.006), emit_strength=0.95)
M["GoldFuzzDeep"] = principled("Gold_Tinsel_Fibre_Deep", (0.26, 0.070, 0.006), rough=0.38, sheen=0.7,
                               emit=(1.0, 0.22, 0.005), emit_strength=0.32)

M["BootInner"] = principled("Boot_Amber_Inner_Lining", (0.012, 0.004, 0.001), rough=0.8, sheen=0.4,
                            emit=(0.5, 0.14, 0.012), emit_strength=0.03)
M["WireGold"] = principled("Gold_Armature_Wire", (1.0, 0.52, 0.08), rough=0.21, metal=0.9,
                           emit=(1.0, 0.35, 0.015), emit_strength=0.07)
M["DarkWire"] = principled("Armature_Dark_Steel", (0.035, 0.036, 0.04), rough=0.34, metal=0.85)

# LEDs ------------------------------------------------------------------------
M["LEDRed"] = principled("LED_Red_620nm", (0.9, 0.008, 0.014), rough=0.18,
                         emit=(1.0, 0.006, 0.012), emit_strength=13.0, coat=0.7)
M["LEDCool"] = principled("LED_CoolWhite_7000K", (0.55, 0.76, 1.0), rough=0.18,
                          emit=(0.28, 0.56, 1.0), emit_strength=19.0, coat=0.7)
M["LEDGold"] = principled("LED_WarmGold_2800K", (1.0, 0.46, 0.09), rough=0.18,
                          emit=(1.0, 0.24, 0.005), emit_strength=24.0, coat=0.7)

# Person ----------------------------------------------------------------------
M["Skin"] = principled("Skin_Warm_Brown", (0.19, 0.087, 0.046), rough=0.50, sheen=0.08,
                       sss=0.08, sss_radius=(1.0, 0.30, 0.15), sss_scale=0.014, specular=0.34)
M["SkinDark"] = principled("Skin_Lid_Shadow", (0.095, 0.040, 0.024), rough=0.58, specular=0.25)
M["Lips"] = principled("Lips_Muted_Rose", (0.13, 0.042, 0.034), rough=0.46, sheen=0.15, specular=0.42)
M["MouthLine"] = principled("Mouth_Crease", (0.045, 0.012, 0.010), rough=0.65)
M["Hair"] = principled("Hair_Black_Brown", (0.0045, 0.0030, 0.0024), rough=0.48, sheen=0.06, coat=0.02,
                       specular=0.18)
add_fuzz_nodes(M["Hair"], dark=(0.0018, 0.0013, 0.0011), light=(0.012, 0.0085, 0.0065), scale=35.0,
               bump_strength=0.45, bump_dist=0.006, stretch=(1.0, 1.0, 3.2))
M["HairGlint"] = principled("Hair_Lock_Highlight", (0.0065, 0.0043, 0.0034), rough=0.44, sheen=0.08, coat=0.03, specular=0.20)
M["EyeWhite"] = principled("Eye_Sclera", (0.62, 0.60, 0.55), rough=0.14, coat=0.9, coat_rough=0.03,
                           sss=0.03, emit=(0.7, 0.68, 0.62), emit_strength=0.025)
M["Iris"] = principled("Eye_Iris_DarkBrown", (0.030, 0.014, 0.006), rough=0.10, coat=1.0, coat_rough=0.02)
M["Pupil"] = principled("Eye_Pupil", (0.001, 0.001, 0.0015), rough=0.08, coat=1.0, coat_rough=0.02)
M["EyeGlint"] = principled("Eye_Catchlight", (1, 1, 1), rough=0.1, emit=(1.0, 0.96, 0.88), emit_strength=6.0)
M["GlassesBlack"] = principled("Glasses_Black_Acetate", (0.006, 0.006, 0.007), rough=0.16, coat=0.6, coat_rough=0.05)
M["GlassesHinge"] = principled("Glasses_Hinge_Metal", (0.55, 0.50, 0.40), rough=0.28, metal=0.9)
M["Lens"] = principled("Glasses_Lens_Glass", (0.64, 0.78, 0.90), rough=0.015, coat=1.0, coat_rough=0.01,
                       alpha=0.13, specular=0.8, ior=1.46, double_sided=True)
M["Shirt"] = principled("Person_Dark_Knit_Crewneck", (0.045, 0.05, 0.062), rough=0.88, sheen=0.55)
add_fuzz_nodes(M["Shirt"], dark=(0.025, 0.028, 0.038), light=(0.085, 0.09, 0.105), scale=95.0,
               bump_strength=0.5, bump_dist=0.004)

# Sneakers --------------------------------------------------------------------
M["SneakerLeather"] = principled("Sneaker_White_Leather", (0.78, 0.76, 0.69), rough=0.48, sheen=0.15,
                                 coat=0.18, coat_rough=0.25, specular=0.45)
add_fuzz_nodes(M["SneakerLeather"], dark=(0.62, 0.60, 0.54), light=(0.88, 0.86, 0.79), scale=80.0,
               bump_strength=0.22, bump_dist=0.004)
M["SneakerMesh"] = principled("Sneaker_White_Mesh", (0.68, 0.67, 0.62), rough=0.72, sheen=0.4,
                              emit=(0.7, 0.68, 0.6), emit_strength=0.04)
add_fuzz_nodes(M["SneakerMesh"], dark=(0.52, 0.51, 0.47), light=(0.82, 0.81, 0.75), scale=130.0,
               bump_strength=0.55, bump_dist=0.003)
M["SneakerSole"] = principled("Sneaker_Cream_Rubber_Sole", (0.74, 0.67, 0.52), rough=0.52, specular=0.4)
M["SneakerOutsole"] = principled("Sneaker_Outsole", (0.16, 0.14, 0.115), rough=0.7)
M["SneakerGrey"] = principled("Sneaker_Grey_Suede", (0.30, 0.31, 0.32), rough=0.68, sheen=0.25)
M["SneakerLace"] = principled("Sneaker_Laces", (0.86, 0.84, 0.78), rough=0.72, sheen=0.4)
M["SneakerLining"] = principled("Sneaker_Inner_Lining", (0.09, 0.085, 0.08), rough=0.85)

# Stage & street --------------------------------------------------------------
M["PlatformTop"] = principled("Platform_Painted_Plywood_Top", (0.31, 0.265, 0.20), rough=0.56, specular=0.4)
_nt = M["PlatformTop"].node_tree
_bs = _nt.nodes.get("Principled BSDF")
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_n1 = _nt.nodes.new("ShaderNodeTexNoise")
_n1.inputs["Scale"].default_value = 2.6
_n1.inputs["Detail"].default_value = 6.0
_n1.inputs["Roughness"].default_value = 0.72
_n1.inputs["Distortion"].default_value = 0.4
_n2 = _nt.nodes.new("ShaderNodeTexNoise")
_n2.inputs["Scale"].default_value = 38.0
_n2.inputs["Detail"].default_value = 5.0
_n2.inputs["Roughness"].default_value = 0.7
_ramp = _nt.nodes.new("ShaderNodeValToRGB")
_ramp.color_ramp.elements[0].position = 0.34
_ramp.color_ramp.elements[0].color = (0.085, 0.070, 0.052, 1)
_ramp.color_ramp.elements[1].position = 0.66
_ramp.color_ramp.elements[1].color = (0.285, 0.24, 0.175, 1)
_mix = _nt.nodes.new("ShaderNodeMixRGB")
_mix.blend_type = "MIX"
_mix.inputs["Fac"].default_value = 0.55
_mix.inputs["Color2"].default_value = (0.21, 0.175, 0.12, 1)
_nt.links.new(_tc.outputs["Object"], _n1.inputs["Vector"])
_nt.links.new(_tc.outputs["Object"], _n2.inputs["Vector"])
_nt.links.new(_n1.outputs["Fac"], _ramp.inputs["Fac"])
_nt.links.new(_ramp.outputs["Color"], _mix.inputs["Color1"])
# Scuffs, roller streaks and worn paint flecks layered over the cream base.
_n3 = _nt.nodes.new("ShaderNodeTexNoise")
_n3.inputs["Scale"].default_value = 11.0
_n3.inputs["Detail"].default_value = 9.0
_n3.inputs["Roughness"].default_value = 0.74
_n3.inputs["Distortion"].default_value = 1.7
_ramp_scuff = _nt.nodes.new("ShaderNodeValToRGB")
_ramp_scuff.color_ramp.elements[0].position = 0.50
_ramp_scuff.color_ramp.elements[0].color = (0, 0, 0, 1)
_ramp_scuff.color_ramp.elements[1].position = 0.72
_ramp_scuff.color_ramp.elements[1].color = (1, 1, 1, 1)
_scuff_mix = _nt.nodes.new("ShaderNodeMixRGB")
_scuff_mix.blend_type = "MIX"
_scuff_mix.inputs["Color2"].default_value = (0.105, 0.086, 0.062, 1)
_nt.links.new(_tc.outputs["Object"], _n3.inputs["Vector"])
_nt.links.new(_n3.outputs["Fac"], _ramp_scuff.inputs["Fac"])
_nt.links.new(_ramp_scuff.outputs["Color"], _scuff_mix.inputs["Fac"])
_nt.links.new(_mix.outputs["Color"], _scuff_mix.inputs["Color1"])
# sparse paint chips reveal the tan plywood
_n4 = _nt.nodes.new("ShaderNodeTexNoise")
_n4.inputs["Scale"].default_value = 26.0
_n4.inputs["Detail"].default_value = 8.0
_n4.inputs["Roughness"].default_value = 0.78
_n4.inputs["Distortion"].default_value = 2.4
_ramp_chip = _nt.nodes.new("ShaderNodeValToRGB")
_ramp_chip.color_ramp.elements[0].position = 0.655
_ramp_chip.color_ramp.elements[0].color = (0, 0, 0, 1)
_ramp_chip.color_ramp.elements[1].position = 0.695
_ramp_chip.color_ramp.elements[1].color = (1, 1, 1, 1)
_chip_mix = _nt.nodes.new("ShaderNodeMixRGB")
_chip_mix.blend_type = "MIX"
_chip_mix.inputs["Color2"].default_value = (0.19, 0.14, 0.085, 1)
_nt.links.new(_tc.outputs["Object"], _n4.inputs["Vector"])
_nt.links.new(_n4.outputs["Fac"], _ramp_chip.inputs["Fac"])
_nt.links.new(_ramp_chip.outputs["Color"], _chip_mix.inputs["Fac"])
_nt.links.new(_scuff_mix.outputs["Color"], _chip_mix.inputs["Color1"])
_nt.links.new(_chip_mix.outputs["Color"], _bs.inputs["Base Color"])
_bump = _nt.nodes.new("ShaderNodeBump")
_bump.inputs["Strength"].default_value = 0.22
_bump.inputs["Distance"].default_value = 0.006
_nt.links.new(_n2.outputs["Fac"], _bump.inputs["Height"])
_nt.links.new(_bump.outputs["Normal"], _bs.inputs["Normal"])
M["PlatformTop"]["glb_base"] = [0.58, 0.52, 0.40]

M["PlatformSide"] = principled("Platform_Plywood_Edge", (0.45, 0.32, 0.18), rough=0.66)
_nt = M["PlatformSide"].node_tree
_bs = _nt.nodes.get("Principled BSDF")
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_map = _nt.nodes.new("ShaderNodeMapping")
_map.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
_wave = _nt.nodes.new("ShaderNodeTexWave")
_wave.wave_type = "BANDS"
_wave.bands_direction = "Z"
_wave.wave_profile = "SIN"
_wave.inputs["Scale"].default_value = 6.0
_wave.inputs["Distortion"].default_value = 3.0
_wave.inputs["Detail"].default_value = 3.0
_wave.inputs["Detail Scale"].default_value = 1.8
_ramp = _nt.nodes.new("ShaderNodeValToRGB")
_ramp.color_ramp.elements[0].color = (0.20, 0.125, 0.06, 1)
_ramp.color_ramp.elements[1].color = (0.56, 0.40, 0.22, 1)
_ramp.color_ramp.elements[0].position = 0.22
_ramp.color_ramp.elements[1].position = 0.78
_nt.links.new(_tc.outputs["Generated"], _map.inputs["Vector"])
_nt.links.new(_map.outputs["Vector"], _wave.inputs["Vector"])
_nt.links.new(_wave.outputs["Fac"], _ramp.inputs["Fac"])
_nt.links.new(_ramp.outputs["Color"], _bs.inputs["Base Color"])
M["PlatformSide"]["glb_base"] = [0.45, 0.32, 0.18]

M["Plaque"] = principled("Platform_Brass_Plaque", (0.66, 0.42, 0.13), rough=0.32, metal=0.9)
M["PlaqueText"] = principled("Platform_Plaque_Engraving", (0.03, 0.026, 0.02), rough=0.5, metal=0.3)

M["Asphalt"] = principled("Street_Wet_Asphalt", (0.023, 0.026, 0.034), rough=0.38, specular=0.55)
_nt = M["Asphalt"].node_tree
_bs = _nt.nodes.get("Principled BSDF")
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_n = _nt.nodes.new("ShaderNodeTexNoise")
_n.inputs["Scale"].default_value = 3.2
_n.inputs["Detail"].default_value = 7.0
_n.inputs["Roughness"].default_value = 0.68
_n2 = _nt.nodes.new("ShaderNodeTexNoise")
_n2.inputs["Scale"].default_value = 62.0
_n2.inputs["Detail"].default_value = 5.0
_ramp = _nt.nodes.new("ShaderNodeValToRGB")
_ramp.color_ramp.elements[0].position = 0.36
_ramp.color_ramp.elements[0].color = (0.20, 0.20, 0.20, 1)
_ramp.color_ramp.elements[1].position = 0.68
_ramp.color_ramp.elements[1].color = (0.68, 0.68, 0.68, 1)
_nt.links.new(_tc.outputs["Object"], _n.inputs["Vector"])
_nt.links.new(_tc.outputs["Object"], _n2.inputs["Vector"])
_nt.links.new(_n.outputs["Fac"], _ramp.inputs["Fac"])
_nt.links.new(_ramp.outputs["Color"], _bs.inputs["Roughness"])
_bump = _nt.nodes.new("ShaderNodeBump")
_bump.inputs["Strength"].default_value = 0.38
_bump.inputs["Distance"].default_value = 0.018
_nt.links.new(_n2.outputs["Fac"], _bump.inputs["Height"])
_nt.links.new(_bump.outputs["Normal"], _bs.inputs["Normal"])
M["Asphalt"]["glb_base"] = [0.025, 0.028, 0.036]

M["StoneColumn"] = principled("Street_Column_Stone", (0.135, 0.11, 0.082), rough=0.84, specular=0.3)
add_fuzz_nodes(M["StoneColumn"], dark=(0.065, 0.052, 0.040), light=(0.215, 0.175, 0.13), scale=7.0,
               bump_strength=0.38, bump_dist=0.02, stretch=(1.0, 1.0, 2.5))
M["StoneCapital"] = principled("Street_Column_Capital_Trim", (0.18, 0.145, 0.105), rough=0.8, specular=0.3)
M["BackgroundWall"] = principled("Street_Facade_Dark", (0.026, 0.027, 0.034), rough=0.9, specular=0.2)
M["WindowDimWarm"] = principled("Street_Window_Dim_Warm", (0.08, 0.045, 0.02), rough=0.4,
                                emit=(1.0, 0.48, 0.16), emit_strength=1.4)
M["WindowDimCool"] = principled("Street_Window_Dim_Cool", (0.04, 0.055, 0.08), rough=0.4,
                                emit=(0.40, 0.58, 1.0), emit_strength=0.7)
M["BlackMetal"] = principled("Street_Black_Enamel_Metal", (0.012, 0.013, 0.016), rough=0.36, metal=0.75)
M["StreetLampGlow"] = principled("StreetLamp_Warm_Globe", (1.0, 0.58, 0.22), rough=0.25,
                                 emit=(1.0, 0.50, 0.13), emit_strength=210.0)
M["LampPole"] = principled("StreetLamp_Cast_Iron", (0.016, 0.018, 0.02), rough=0.42, metal=0.65)
M["BokehWarm"] = principled("Bokeh_Fairy_Warm", (1.0, 0.55, 0.18), rough=0.25,
                            emit=(1.0, 0.46, 0.10), emit_strength=130.0)
M["BokehAmber"] = principled("Bokeh_Fairy_Amber", (1.0, 0.38, 0.09), rough=0.25,
                             emit=(1.0, 0.33, 0.055), emit_strength=95.0)
M["BokehCool"] = principled("Bokeh_Fairy_Cool", (0.52, 0.72, 1.0), rough=0.25,
                            emit=(0.45, 0.68, 1.0), emit_strength=55.0)
M["Hill"] = principled("Distant_Night_Silhouette", (0.008, 0.01, 0.014), rough=0.95)


# ---------------------------------------------------------------------------
# Mesh primitives and samplers
# ---------------------------------------------------------------------------

def mesh_object(name, verts, faces, mats, coll=COL_PROP, parent=None, smooth=True, mat_idx=None,
                double_sided=None, register_export=True):
    mesh = bpy.data.meshes.new(name + "_mesh")
    mesh.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(f) for f in faces])
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    for m in mats:
        mesh.materials.append(m)
    if mat_idx is not None:
        for poly, mi in zip(mesh.polygons, mat_idx):
            poly.material_index = int(mi)
    if smooth:
        for poly in mesh.polygons:
            poly.use_smooth = True
    mesh.validate(verbose=False)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    coll.objects.link(ob)
    ob.parent = parent
    if register_export:
        ob["glb_export"] = 1
    return ob


def grid_faces(nv, nu, close_u=True, close_v=False):
    faces = []
    u_count = nu if close_u else nu - 1
    v_count = nv if close_v else nv - 1
    for i in range(v_count):
        i2 = (i + 1) % nv if close_v else i + 1
        for j in range(u_count):
            j2 = (j + 1) % nu if close_u else j + 1
            faces.append((i * nu + j, i * nu + j2, i2 * nu + j2, i2 * nu + j))
    return faces


def make_grid(name, P, mats, coll=COL_PROP, parent=None, close_u=True, close_v=False,
              cap_start=False, cap_end=False, mat_idx=None, smooth=True):
    P = np.asarray(P, dtype=np.float64)
    nv, nu, _ = P.shape
    verts = P.reshape(-1, 3).tolist()
    faces = grid_faces(nv, nu, close_u, close_v)
    if cap_start:
        c = P[0].mean(axis=0)
        ci = len(verts)
        verts.append(tuple(c))
        for j in range(nu if close_u else nu - 1):
            j2 = (j + 1) % nu
            faces.append((ci, j2, j))
    if cap_end:
        c = P[-1].mean(axis=0)
        ci = len(verts)
        verts.append(tuple(c))
        base = (nv - 1) * nu
        for j in range(nu if close_u else nu - 1):
            j2 = (j + 1) % nu
            faces.append((ci, base + j, base + j2))
    return mesh_object(name, verts, faces, mats, coll=coll, parent=parent, smooth=smooth, mat_idx=mat_idx)


def make_uniform_ellipsoid(name, center, radii, mat, coll=COL_PROP, parent=None, nu=48, nv=28):
    lat = np.linspace(-PI / 2, PI / 2, nv)
    lon = np.linspace(-PI, PI, nu, endpoint=False)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    cx, cy, cz = center
    rx, ry, rz = radii
    ring = np.stack([rx * np.cos(LA) * np.cos(LO), ry * np.cos(LA) * np.sin(LO), rz * np.sin(LA)], axis=-1)
    P = np.empty((nv + 1, nu, 3))
    P[:-1] = ring + np.array(center)
    P[-1] = np.array([cx, cy, cz + rz])
    return make_grid(name, P, mat, coll=coll, parent=parent, close_u=True)


def sampler_from_grid(P, centers=None, closed_v=False, flip_sign=1.0):
    P = np.asarray(P, dtype=np.float64)
    nv, nu, _ = P.shape
    C = None

    def eval_centers(v, tu, tv, v0, v1, u0_idx, u1_idx):
        if centers is None:
            return None
        Cc = np.asarray(centers, dtype=np.float64)
        if Cc.ndim == 2:
            return Cc[v0] * (1 - tv)[:, None] + Cc[v1] * tv[:, None]
        c00, c01 = Cc[v0, u0_idx], Cc[v0, u1_idx]
        c10, c11 = Cc[v1, u0_idx], Cc[v1, u1_idx]
        return (c00 * (1 - tu)[:, None] + c01 * tu[:, None]) * (1 - tv)[:, None] + \
               (c10 * (1 - tu)[:, None] + c11 * tu[:, None]) * tv[:, None]

    def sampler(n, rng):
        if n <= 0:
            return np.zeros((0, 3)), np.zeros((0, 3))
        v = (rng.random(n) * nv) if closed_v else (rng.random(n) * (nv - 1))
        u = rng.random(n) * nu
        v0 = np.floor(v).astype(int) % nv
        v1 = (v0 + 1) % nv if closed_v else np.minimum(v0 + 1, nv - 1)
        tv = (v - np.floor(v))
        u0 = np.floor(u).astype(int) % nu
        u1 = (u0 + 1) % nu
        tu = u - np.floor(u)
        p00, p01 = P[v0, u0], P[v0, u1]
        p10, p11 = P[v1, u0], P[v1, u1]
        val = (p00 * (1 - tu)[:, None] + p01 * tu[:, None]) * (1 - tv)[:, None] + \
              (p10 * (1 - tu)[:, None] + p11 * tu[:, None]) * tv[:, None]
        du = (p01 - p00) * (1 - tv)[:, None] + (p11 - p10) * tv[:, None]
        dv = (p10 - p00) * (1 - tu)[:, None] + (p11 - p01) * tu[:, None]
        nrm = np.cross(du, dv)
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        if centers is not None:
            cval = eval_centers(v, tu, tv, v0, v1, u0, u1)
            dots = np.einsum("ij,ij->i", nrm, val - cval)
            sign = np.where(dots >= 0, 1.0, -1.0)
            nrm = nrm * sign[:, None] * flip_sign
        else:
            nrm = nrm * flip_sign
        return val, nrm

    return sampler


def sampler_ellipsoid(center, radii, inner=1.0, phi_limit=None):
    cx, cy, cz = center
    rx, ry, rz = radii

    def sampler(n, rng):
        if n <= 0:
            return np.zeros((0, 3)), np.zeros((0, 3))
        d = normalize_rows(rng.normal(0.0, 1.0, (n, 3)))
        if phi_limit is not None:
            # keep only directions with z above a threshold; cheap rejection
            keep = d[:, 2] > phi_limit
            while not np.all(keep):
                bad = ~keep
                d[bad] = normalize_rows(rng.normal(0.0, 1.0, (int(bad.sum()), 3)))
                keep = d[:, 2] > phi_limit
        p = np.stack([cx + rx * inner * d[:, 0], cy + ry * inner * d[:, 1], cz + rz * inner * d[:, 2]], axis=1)
        n = normalize_rows(np.stack([d[:, 0] / rx, d[:, 1] / ry, d[:, 2] / rz], axis=1))
        return p, n

    return sampler


def frames_along(centers):
    centers = np.asarray(centers, dtype=np.float64)
    n = len(centers)
    T = np.empty_like(centers)
    T[0] = centers[1] - centers[0]
    T[-1] = centers[-1] - centers[-2]
    T[1:-1] = centers[2:] - centers[:-2]
    T = normalize_rows(T)
    R = np.empty_like(centers)
    U = np.empty_like(centers)
    ref = np.array([0.0, 1.0, 0.0])
    if abs(np.dot(ref, T[0])) > 0.92:
        ref = np.array([1.0, 0.0, 0.0])
    r0 = np.cross(ref, T[0])
    R[0] = r0 / np.linalg.norm(r0)
    U[0] = np.cross(T[0], R[0])
    for i in range(1, n):
        r = R[i - 1] - T[i] * np.dot(R[i - 1], T[i])
        r = r / np.linalg.norm(r)
        R[i] = r
        U[i] = np.cross(T[i], r)
    return R, U, T


def make_tube(name, path_pts, radii, mat, coll=COL_PROP, parent=None, sides=14, per_seg=10,
              lump=0.0, lump_fu=3.0, lump_fv=2.2, phase=0.0, caps=True, register_export=True):
    centers, tvals = sample_catmull(path_pts, per_seg=per_seg, closed=False)
    if np.isscalar(radii):
        rad = np.full(len(centers), float(radii))
    else:
        rad = np.interp(tvals, np.arange(len(radii)), np.asarray(radii, dtype=np.float64))
    n = len(centers)
    R, U, T = frames_along(centers)
    ang = np.linspace(0, TAU, sides, endpoint=False)
    P = np.empty((n, sides, 3))
    for i in range(n):
        rr = rad[i] * (1.0 + lump * np.sin(lump_fu * ang + phase + 0.8 * lump_fv * np.sin(TAU * i / max(n - 1, 1) * 0.25)))
        P[i] = centers[i] + np.outer(np.cos(ang) * rr, R[i]) + np.outer(np.sin(ang) * rr, U[i])
    ob = make_grid(name, P, mat, coll=coll, parent=parent, close_u=True, cap_start=caps, cap_end=caps)
    if not register_export:
        ob["glb_export"] = 0
    return ob, P, centers, rad


def make_loop_tube(name, path_fn, mean_center, radius, mat, coll=COL_PROP, parent=None,
                   path_samples=96, sides=12, lump=0.0, lump_fu=3.0, lump_fv=4.0, phase=0.0,
                   radius_fn=None, register_export=True):
    phi = np.linspace(0, TAU, path_samples, endpoint=False)
    centers = np.asarray([path_fn(float(a)) for a in phi], dtype=np.float64)
    mean_center = np.asarray(mean_center, dtype=np.float64)
    tang = np.roll(centers, -1, axis=0) - np.roll(centers, 1, axis=0)
    tang = normalize_rows(tang)
    radial = centers - mean_center[None, :]
    R = radial - tang * np.einsum("ij,ij->i", radial, tang)[:, None]
    R = normalize_rows(R)
    U = np.cross(tang, R)
    ang = np.linspace(0, TAU, sides, endpoint=False)
    P = np.empty((path_samples, sides, 3))
    rad_arr = np.empty(path_samples)
    for i, a in enumerate(phi):
        rr = float(radius_fn(a)) if radius_fn is not None else float(radius)
        if lump:
            rr *= 1.0 + lump * np.sin(lump_fu * ang + phase + 0.8 * lump_fv * np.sin(2.0 * a + 0.6)) \
                  + 0.4 * lump * np.sin((lump_fu + 2) * ang + 1.7 * a + phase)
        rad_arr[i] = float(np.mean(rr))
        P[i] = centers[i] + np.outer(np.cos(ang) * rr, R[i]) + np.outer(np.sin(ang) * rr, U[i])
    ob = make_grid(name, P, mat, coll=coll, parent=parent, close_u=True, close_v=True)
    if not register_export:
        ob["glb_export"] = 0
    P_closed = np.concatenate([P, P[:1]], axis=0)
    C_closed = np.concatenate([centers, centers[:1]], axis=0)
    return ob, P_closed, C_closed, np.append(rad_arr, rad_arr[0])


# ---------------------------------------------------------------------------
# Tinsel region registry + builders (fibres + LEDs)
# ---------------------------------------------------------------------------

FUZZ_DENSITY = 1.30
FUZZ_REGIONS = {"red": [], "white": [], "gold": []}
LED_POINTS = {"red": [], "cool": [], "gold": []}
REGION_LOG = []


def add_tinsel(region_name, sampler, group, n_fuzz, n_led, strand_len, led_radius=0.0065,
               led_offset=0.010, led_color=None, seed_mix=0):
    if n_fuzz > 0:
        FUZZ_REGIONS[group].append((region_name, sampler, int(round(n_fuzz * FUZZ_DENSITY)), float(strand_len)))
    if n_led > 0:
        led_key = led_color or {"white": "cool"}.get(group, group)
        LED_POINTS[led_key].append((region_name, sampler, int(n_led), float(led_radius), float(led_offset)))
    REGION_LOG.append({"name": region_name, "group": group, "fuzz": int(round(n_fuzz * FUZZ_DENSITY)), "leds": int(n_led)})


def build_fuzz_mesh(group, name, mats, parent, seed):
    rng = random.Random(seed)
    verts, faces, mids = [], [], []
    for ridx, (region, sampler, n, length) in enumerate(FUZZ_REGIONS[group]):
        rrng = random.Random(seed * 7919 + ridx * 104729 + len(region))
        prng = np.random.default_rng(seed * 7919 + ridx * 104729 + len(region))
        p, nrm = sampler(n, prng)
        for i in range(n):
            p0 = p[i]
            n0 = nrm[i]
            if not np.all(np.isfinite(p0)) or not np.all(np.isfinite(n0)):
                continue
            aux = np.array([rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)])
            t = np.cross(n0, aux)
            tl = np.linalg.norm(t)
            if tl < 1e-5:
                continue
            t = t / tl
            L = length * 0.66 * rng.uniform(0.58, 1.22)
            w = rng.uniform(0.00045, 0.00105) * (0.80 + 0.20 * L / max(length, 1e-4))
            lift = rng.uniform(0.36, 0.90)
            side = rng.uniform(-0.85, 0.85)
            d = n0 * lift + t * side + np.array([0.0, 0.0, rng.uniform(-0.22, 0.16)])
            dl = np.linalg.norm(d)
            if dl < 1e-5:
                continue
            d = d / dl
            bend = np.array([0.0, 0.0, -1.0]) * L * rng.uniform(0.28, 0.78) + t * rng.uniform(-0.42, 0.42) * L
            base = p0 + n0 * rng.uniform(0.0005, 0.003)
            a = base - t * w
            b = base + t * w
            mid = base + d * (L * 0.52) + bend * 0.24 + t * rng.uniform(-0.10, 0.10) * L
            m0 = mid - t * (w * 0.62)
            m1 = mid + t * (w * 0.62)
            tip = base + d * L + bend * 0.72
            o = len(verts)
            verts.extend([tuple(a), tuple(b), tuple(m0), tuple(m1), tuple(tip)])
            faces.extend([(o, o + 1, o + 3), (o, o + 3, o + 2), (o + 2, o + 3, o + 4)])
            light_roll = rng.random()
            mi = 0 if light_roll < 0.64 else 1
            mids.extend([mi, mi, mi])
    ob = mesh_object(name, verts, faces, mats, coll=COL_PROP, parent=parent, smooth=False, mat_idx=mids)
    ob["strand_count"] = len(faces) // 3
    return ob


def ico_verts_faces():
    """Unit icosahedron subdivided once (20 -> 80 tris), used for every LED."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    v = [(-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
         (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
         (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1)]
    v = [np.array(p, dtype=np.float64) / np.linalg.norm(p) for p in v]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
         (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
         (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
         (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    cache = {}
    out_f = []
    verts = [p for p in v]

    def mid(a, b):
        key = (min(a, b), max(a, b))
        if key not in cache:
            p = verts[a] + verts[b]
            verts.append(p / np.linalg.norm(p))
            cache[key] = len(verts) - 1
        return cache[key]

    for a, b, c in f:
        ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
        out_f += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
    return np.asarray(verts, dtype=np.float64), out_f


ICO_V, ICO_F = ico_verts_faces()


def build_leds_mesh(color, mat, name, parent, seed, extra_points=None, scale=1.0):
    rng = random.Random(seed)
    verts, faces = [], []
    total = 0
    for ridx, (region, sampler, n, radius, offset) in enumerate(LED_POINTS[color]):
        rrng = random.Random(seed * 6151 + ridx * 65537 + len(region))
        prng = np.random.default_rng(seed * 6151 + ridx * 65537 + len(region) + 17)
        p, nrm = sampler(n, prng)
        for i in range(n):
            rad = radius * rrng.uniform(0.82, 1.24) * scale * 0.86
            pos = p[i] + nrm[i] * rrng.uniform(offset * 0.55, offset * 1.25)
            R = rad * rrng.uniform(0.88, 1.12)
            o = len(verts)
            verts.extend((ICO_V * R + pos).tolist())
            faces.extend([(a + o, b + o, c + o) for a, b, c in ICO_F])
            total += 1
    if extra_points:
        for pts, base_radius in extra_points:
            for q in pts:
                rad = base_radius * rng.uniform(0.82, 1.25) * scale * 0.86
                o = len(verts)
                verts.extend((ICO_V * rad + np.asarray(q)).tolist())
                faces.extend([(a + o, b + o, c + o) for a, b, c in ICO_F])
                total += 1
    ob = mesh_object(name, verts, faces, mat, coll=COL_PROP, parent=parent, smooth=True)
    ob["led_count"] = total
    return ob, total


# ===========================================================================
# SANTA PROP — base garments and tinsel regions
# ===========================================================================
print("[build] garments…")

# --- Coat torso -------------------------------------------------------------
TORSO_PROFILE_Z = np.array([0.90, 0.98, 1.06, 1.14, 1.22, 1.30, 1.36, 1.405, 1.435])
TORSO_RX = np.array([0.228, 0.234, 0.240, 0.254, 0.269, 0.275, 0.258, 0.212, 0.132])
TORSO_RY = np.array([0.168, 0.172, 0.176, 0.181, 0.186, 0.188, 0.176, 0.152, 0.116])


def torso_r(z):
    return (float(np.interp(z, TORSO_PROFILE_Z, TORSO_RX)), float(np.interp(z, TORSO_PROFILE_Z, TORSO_RY)))


def build_torso():
    nu, nv = 84, 44
    th = np.linspace(0, TAU, nu, endpoint=False)
    zs = np.linspace(TORSO_PROFILE_Z[0], TORSO_PROFILE_Z[-1], nv)
    P = np.empty((nv, nu, 3))
    for i, z in enumerate(zs):
        rx, ry = torso_r(z)
        puff = 1.0 + 0.013 * np.sin(5 * th + 3.1 * z) + 0.007 * np.sin(9 * th - 5.5 * z + 0.7) \
               + 0.004 * np.sin(15 * th + 2.0 * z)
        P[i, :, 0] = rx * puff * np.cos(th)
        P[i, :, 1] = ry * puff * np.sin(th)
        P[i, :, 2] = z
    centers = np.zeros((nv, 3))
    centers[:, 2] = zs
    ob = make_grid("Coat_Torso", P, M["RedCloth"], parent=prop_root, close_u=True)
    add_tinsel("Coat_Torso", sampler_from_grid(P, centers), "red", 5600, 440, 0.042, led_radius=0.0064, led_offset=0.012)
    return P


build_torso()

# --- Flared skirt ------------------------------------------------------------
SKIRT_Z_HEM = 0.612
SKIRT_Z_BELT = 1.075
SKIRT_RX_TOP, SKIRT_RX_BOT = 0.238, 0.402
SKIRT_RY_TOP, SKIRT_RY_BOT = 0.176, 0.304


def skirt_point(theta, t):
    """t=0 hem, t=1 belt."""
    rx = lerp(SKIRT_RX_BOT, SKIRT_RX_TOP, t ** 0.92)
    ry = lerp(SKIRT_RY_BOT, SKIRT_RY_TOP, t ** 0.92)
    flare = 0.028 * math.sin(PI * t) * (1.0 - 0.35 * t)
    rx += flare
    ry += flare * 0.76
    fold = 1.0 + (0.040 * math.sin(6 * theta + 0.5) + 0.018 * math.sin(11 * theta + 2.0)) * (0.22 + 0.78 * (1 - t) ** 1.15)
    z = lerp(SKIRT_Z_HEM, SKIRT_Z_BELT, t) + 0.013 * (1 - t) ** 2 * math.sin(5 * theta + 1.2)
    return np.array([rx * fold * math.sin(theta + PI / 2) * -1 if False else rx * fold * math.cos(theta),
                     ry * fold * math.sin(theta), z])


def build_skirt():
    nu, nv = 108, 40
    th = np.linspace(0, TAU, nu, endpoint=False)
    ts = np.linspace(0, 1, nv)
    P = np.empty((nv, nu, 3))
    for i, t in enumerate(ts):
        for j, a in enumerate(th):
            P[i, j] = skirt_point(float(a), float(t))
    centers = np.zeros((nv, 3))
    centers[:, 2] = lerp(SKIRT_Z_HEM, SKIRT_Z_BELT, ts)
    ob = make_grid("Coat_Flared_Skirt", P, M["RedCloth"], parent=prop_root, close_u=True)
    add_tinsel("Coat_Skirt", sampler_from_grid(P, centers), "red", 7600, 580, 0.044, led_radius=0.0066, led_offset=0.012)
    # dark inner lining, just a simple inner shell facing the other way
    P_in = P * 0.94
    P_in[:, :, 2] = P[:, :, 2]
    lining = principled("Coat_Inner_Lining", (0.065, 0.004, 0.006), rough=0.85, sheen=0.3)
    ob_in = make_grid("Coat_Skirt_Lining", P_in[::-1], lining, parent=prop_root, close_u=True)
    ob_in["glb_export"] = 0
    return P


build_skirt()

# --- Sleeves, cuffs, hands ---------------------------------------------------
WRIST_INFO = {}
ARM_INFO = {}


def build_sleeves():
    for s, tag in [(-1, "R"), (1, "L")]:
        pts = [
            (s * 0.205, 0.006, 1.350),
            (s * 0.300, -0.010, 1.300),
            (s * 0.390, -0.034, 1.230),
            (s * 0.475, -0.064, 1.160),
            (s * 0.528, -0.088, 1.112),
        ]
        radii = [0.146, 0.138, 0.130, 0.122, 0.114]
        ob, P, C, rad = make_tube(f"Coat_Sleeve_{tag}", pts, radii, M["RedCloth"], parent=prop_root,
                                   sides=28, per_seg=16, lump=0.030, lump_fu=3.0, lump_fv=2.4,
                                   phase=0.8 if s > 0 else 2.1, caps=False)
        add_tinsel(f"Sleeve_{tag}", sampler_from_grid(P, C), "red", 2700, 190, 0.043, led_radius=0.0063, led_offset=0.012)
        # wrist frame along the sleeve axis
        A = np.asarray(C[-1] - C[-4], dtype=np.float64)
        A = A / np.linalg.norm(A)
        up = np.array([0.0, 0.0, 1.0])
        if abs(np.dot(A, up)) > 0.9:
            up = np.array([0.0, 1.0, 0.0])
        Uw = np.cross(A, up)
        Uw = Uw / np.linalg.norm(Uw)
        Vw = np.cross(Uw, A)  # R x U = A
        # ensure Uw x Vw = A
        if np.dot(np.cross(Uw, Vw), A) < 0:
            Vw = -Vw
        wc = np.asarray(C[-1], dtype=np.float64) + A * 0.012
        ARM_INFO[tag] = {"axis": A, "U": Uw, "V": Vw, "center": wc, "side": s}
        WRIST_INFO[tag] = wc

        # fuzzy cuff loop, slightly flared away from the arm
        rx_c, rz_c = 0.121, 0.124

        def cuff_path(a, wc=wc, Uw=Uw, Vw=Vw, rx_c=rx_c, rz_c=rz_c):
            return wc + Uw * (rx_c * math.cos(a)) + Vw * (rz_c * math.sin(a)) + A * (0.010 * math.cos(2 * a + 0.5))

        cuff, Pc, Cc, rc = make_loop_tube(f"Coat_Cuff_{tag}", cuff_path, wc, 0.048, M["WhiteCloth"],
                                          parent=prop_root, path_samples=64, sides=16, lump=0.075,
                                          lump_fu=3.0, lump_fv=3.0, phase=0.4 if s > 0 else 1.8)
        add_tinsel(f"Cuff_{tag}", sampler_from_grid(Pc, Cc), "white", 1050, 92, 0.049, led_radius=0.0064, led_offset=0.013)

        # mittened hand emerging from cuff
        hc = wc + A * 0.075 + np.array([s * 0.008, -0.006, -0.010])
        hr = (0.064, 0.059, 0.077)
        hand = make_uniform_ellipsoid(f"Coat_Tinsel_Mitten_{tag}", hc, hr, M["WhiteCloth"], parent=prop_root, nu=36, nv=20)
        add_tinsel(f"Mitten_{tag}", sampler_ellipsoid(hc, hr), "white", 680, 44, 0.043, led_radius=0.006, led_offset=0.010)
        # thumb
        tc = hc + np.array([-s * 0.040, -0.030, 0.026])
        tr = (0.032, 0.033, 0.043)
        thumb = make_uniform_ellipsoid(f"Coat_Tinsel_Thumb_{tag}", tc, tr, M["WhiteCloth"], parent=prop_root, nu=24, nv=14)
        add_tinsel(f"Thumb_{tag}", sampler_ellipsoid(tc, tr), "white", 170, 10, 0.037, led_radius=0.0055, led_offset=0.009)


build_sleeves()

# --- Placket, chest medallions, belt, hem, collar ----------------------------
def build_trims():
    # Vertical placket following the front silhouette
    plk_pts = [
        (0.000, -0.180, 1.365), (0.004, -0.190, 1.290), (-0.003, -0.189, 1.205),
        (0.003, -0.184, 1.120), (0.000, -0.192, 1.065), (0.002, -0.226, 0.985),
        (-0.003, -0.256, 0.900), (0.002, -0.286, 0.805), (-0.002, -0.311, 0.710),
        (0.000, -0.330, 0.615),
    ]
    plk, Pp, Cp, _ = make_tube("Coat_Placket_Vertical", plk_pts, 0.032, M["WhiteCloth"], parent=prop_root,
                                sides=16, per_seg=12, lump=0.075, lump_fu=3.0, lump_fv=4.0, phase=0.9, caps=True)
    add_tinsel("Placket", sampler_from_grid(Pp, Cp), "white", 950, 78, 0.048, led_radius=0.0062, led_offset=0.013)

    # Two large fuzzy chest medallions on the placket (plus a smaller third)
    for k, (zc, rr) in enumerate([(1.310, (0.068, 0.046, 0.054)), (1.196, (0.058, 0.042, 0.048))]):
        ty = torso_r(zc)[1]
        c = np.array([0.002, -ty - 0.018, zc])
        ob = make_uniform_ellipsoid(f"Coat_Chest_Medallion_{k + 1}", c, rr, M["WhiteCloth"], parent=prop_root, nu=36, nv=22)
        add_tinsel(f"Chest_Medallion_{k + 1}", sampler_ellipsoid(c, rr), "white",
                   700 if k == 0 else 560, 48 if k == 0 else 40, 0.046, led_radius=0.0060, led_offset=0.012)

    # Belt band
    belt_rx, belt_ry, belt_z = 0.251, 0.188, 1.082

    def belt_path(a):
        return (belt_rx * math.cos(a), belt_ry * math.sin(a), belt_z + 0.006 * math.sin(2 * a + 0.3))

    belt, Pb, Cb, _ = make_loop_tube("Coat_Belt_Band", belt_path, (0, 0, belt_z), 0.047, M["WhiteCloth"],
                                      parent=prop_root, path_samples=104, sides=16, lump=0.065, lump_fu=3.0,
                                      lump_fv=4.0, phase=1.1)
    add_tinsel("Belt_Band", sampler_from_grid(Pb, Cb), "white", 2400, 170, 0.050, led_radius=0.0066, led_offset=0.013)

    # Hem trim follows the wavy hem of the skirt
    def hem_path(a):
        rx = SKIRT_RX_BOT + 0.004
        ry = SKIRT_RY_BOT + 0.003
        fold = 1.0 + (0.040 * math.sin(6 * a + 0.5) + 0.018 * math.sin(11 * a + 2.0)) * 0.98
        z = SKIRT_Z_HEM + 0.013 * math.sin(5 * a + 1.2) - 0.004
        return (rx * fold * math.cos(a), ry * fold * math.sin(a), z)

    hem, Ph, Ch, _ = make_loop_tube("Coat_Hem_Trim", hem_path, (0, 0, SKIRT_Z_HEM), 0.057, M["WhiteCloth"],
                                     parent=prop_root, path_samples=132, sides=16, lump=0.072, lump_fu=3.0,
                                     lump_fv=4.0, phase=2.0)
    add_tinsel("Hem_Trim", sampler_from_grid(Ph, Ch), "white", 3900, 250, 0.054, led_radius=0.0068, led_offset=0.014)

    # Collar ring
    col_c = np.array([0.0, -0.012, 1.380])

    def collar_path(a):
        return (0.242 * math.cos(a), col_c[1] + 0.160 * math.sin(a), col_c[2] + 0.020 * math.sin(a - 0.4) - 0.010 * math.cos(2 * a))

    collar, Pcol, Ccol, _ = make_loop_tube("Coat_Collar", collar_path, col_c, 0.056, M["WhiteCloth"],
                                            parent=prop_root, path_samples=92, sides=18, lump=0.075, lump_fu=3.0,
                                            lump_fv=3.0, phase=0.3)
    add_tinsel("Collar", sampler_from_grid(Pcol, Ccol), "white", 2000, 140, 0.050, led_radius=0.0062, led_offset=0.014)


build_trims()

# --- Trousers ----------------------------------------------------------------
def build_trousers():
    for s, tag in [(-1, "R"), (1, "L")]:
        cx = s * 0.132
        pts = [
            (cx, 0.020, 0.245), (cx + s * 0.003, 0.012, 0.335), (cx - s * 0.002, 0.016, 0.450),
            (cx, 0.022, 0.570), (cx, 0.020, 0.700), (cx, 0.018, 0.770),
        ]
        radii = [0.095, 0.099, 0.096, 0.100, 0.098, 0.094]
        ob, P, C, _ = make_tube(f"Trousers_{tag}", pts, radii, M["WhiteCloth"], parent=prop_root,
                                sides=28, per_seg=14, lump=0.038, lump_fu=3.0, lump_fv=3.4,
                                phase=0.6 if s > 0 else 2.2, caps=True)
        add_tinsel(f"Trousers_{tag}", sampler_from_grid(P, C), "white", 1550, 122, 0.045, led_radius=0.0064, led_offset=0.012)
        # A soft rolled cuff at the ankle just above the boot
        def ankle_path(a, cx=cx):
            return (cx + 0.099 * math.cos(a), 0.020 + 0.098 * math.sin(a), 0.268 + 0.011 * math.sin(2 * a + 0.5))

        ank, Pa, Ca, _ = make_loop_tube(f"Trousers_Ankle_Cuff_{tag}", ankle_path, (cx, 0.02, 0.268), 0.022, M["WhiteCloth"],
                                         parent=prop_root, path_samples=56, sides=12, lump=0.09, lump_fu=3.0,
                                         lump_fv=3.0, phase=0.2)
        add_tinsel(f"Trousers_Ankle_{tag}", sampler_from_grid(Pa, Ca), "white", 260, 18, 0.040, led_radius=0.006, led_offset=0.009)


build_trousers()


# --- Gold wire-frame boots ---------------------------------------------------
WIRE_LED_SOURCES = {"gold": []}


def rounded_footprint(cx, cy, rx, ry, n=72, power=2.5, phase=0.0):
    pts = []
    for i in range(n):
        a = TAU * i / n
        c, s = math.cos(a), math.sin(a)
        x = cx + rx * math.copysign(abs(c) ** (2.0 / power), c)
        y = cy + ry * math.copysign(abs(s) ** (2.0 / power), s)
        pts.append((x, y))
    return pts


def build_boots():
    for s, tag in [(-1, "R"), (1, "L")]:
        cx = s * 0.130
        fy = -0.076
        # Dark amber inner boot last: shaft + foot forms
        shaft_c = np.array([cx, 0.012, 0.148])
        shaft_r = (0.057, 0.061, 0.118)
        make_uniform_ellipsoid(f"Boot_{tag}_Inner_Shaft", shaft_c, shaft_r, M["BootInner"], parent=prop_root, nu=32, nv=20)
        foot_c = np.array([cx, fy, 0.070])
        foot_r = (0.064, 0.138, 0.058)
        make_uniform_ellipsoid(f"Boot_{tag}_Inner_Foot", foot_c, foot_r, M["BootInner"], parent=prop_root, nu=40, nv=20)
        heel_c = np.array([cx, 0.050, 0.076])
        heel_r = (0.055, 0.055, 0.064)
        make_uniform_ellipsoid(f"Boot_{tag}_Inner_Heel", heel_c, heel_r, M["BootInner"], parent=prop_root, nu=28, nv=16)
        add_tinsel(f"Boot_Shaft_{tag}", sampler_ellipsoid(shaft_c, shaft_r), "gold", 300, 22, 0.036, led_radius=0.0062, led_offset=0.012)
        add_tinsel(f"Boot_Foot_{tag}", sampler_ellipsoid(foot_c, foot_r), "gold", 380, 26, 0.036, led_radius=0.0062, led_offset=0.011)
        add_tinsel(f"Boot_Heel_{tag}", sampler_ellipsoid(heel_c, heel_r), "gold", 160, 10, 0.036, led_radius=0.0060, led_offset=0.011)

        wire_pts = []
        wires = []  # (object, P, C, rad)

        def add_loop(nm, fn, mean, r, lum=0.0, seg=64, sides=8, fu=3.0, fv=3.0):
            ob, Pw, Cw, _ = make_loop_tube(nm, fn, mean, r, M["WireGold"], parent=prop_root,
                                           path_samples=seg, sides=sides, lump=lum, lump_fu=fu, lump_fv=fv)
            # collect LED points along the wire
            rrng = random.Random(SEED + sum(ord(ch) for ch in nm))
            n_pick = max(3, int(seg * 0.10))
            idx = rrng.sample(range(seg), min(n_pick, seg))
            for i in idx:
                wire_pts.append(Pw[i].mean(axis=0))
            wires.append((ob, Pw, Cw))

        # footprint / welt loops
        for k, (rx, ry, z, r) in enumerate([(0.070, 0.143, 0.026, 0.0085), (0.073, 0.147, 0.052, 0.0062), (0.068, 0.141, 0.084, 0.0055)]):
            def sole_fn(a, rx=rx, ry=ry, z=z):
                return (cx + rx * math.copysign(abs(math.cos(a)) ** (2 / 2.6), math.cos(a)),
                        fy + ry * math.copysign(abs(math.sin(a)) ** (2 / 2.6), math.sin(a)),
                        z + (0.004 * math.sin(3 * a) if k == 0 else 0.0))
            add_loop(f"Boot_{tag}_Sole_Wire_{k}", sole_fn, (cx, fy, z), r, seg=56, sides=8)

        # cross straps following the instep/toe
        strap_ys = [-0.203, -0.172, -0.132, -0.090, -0.048, -0.010]
        for k, yy in enumerate(strap_ys):
            yy_abs = abs(yy - fy)
            fac = math.sqrt(max(0.10, 1.0 - (yy_abs / 0.150) ** 2))
            rx_s = 0.052 + 0.022 * fac
            rz_s = 0.036 + 0.026 * fac
            zc = 0.070 + 0.014 * fac
            def strap_fn(a, yy=yy, rx_s=rx_s, rz_s=rz_s, zc=zc):
                return (cx + rx_s * math.cos(a), yy + 0.008 * math.sin(2 * a + 0.3), zc + rz_s * math.sin(a))
            add_loop(f"Boot_{tag}_Strap_Wire_{k}", strap_fn, (cx, yy, zc), 0.0058, seg=40, sides=7, lum=0.04)

        # shaft rings
        for k, (zz, rx_s, ry_s) in enumerate([(0.118, 0.060, 0.064), (0.158, 0.059, 0.063), (0.198, 0.060, 0.064), (0.238, 0.063, 0.067), (0.262, 0.065, 0.069)]):
            def ring_fn(a, zz=zz, rx_s=rx_s, ry_s=ry_s):
                return (cx + rx_s * math.cos(a), 0.012 + ry_s * math.sin(a), zz + 0.004 * math.sin(2 * a + k))
            add_loop(f"Boot_{tag}_Shaft_Ring_{k}", ring_fn, (cx, 0.012, zz), 0.0065 if k == 4 else 0.0057, seg=44, sides=8, lum=0.03)

        # vertical curved ribs on shaft
        nribs = 8
        for k in range(nribs):
            a0 = TAU * k / nribs + (0.2 if s > 0 else -0.1)
            pts = []
            for q in range(9):
                tt = q / 8
                zz = 0.095 + tt * 0.170
                rad_scale = 1.015 + 0.028 * math.sin(PI * tt) + 0.012 * math.sin(3.0 * a0 + 0.5)
                pts.append((cx + 0.060 * rad_scale * math.cos(a0 + 0.12 * math.sin(PI * tt)),
                            0.012 + 0.064 * rad_scale * math.sin(a0 + 0.12 * math.sin(PI * tt)),
                            zz))
            ob, Pw, Cw, _ = make_tube(f"Boot_{tag}_Rib_{k}", pts, 0.0053, M["WireGold"], parent=prop_root,
                                       sides=7, per_seg=4, caps=True)
            rrng = random.Random(SEED + 500 + k + (40 if s > 0 else 0))
            for i in rrng.sample(range(len(Cw)), 3):
                wire_pts.append(Pw[i, rrng.randrange(Pw.shape[1])])
            wires.append((ob, Pw, Cw))

        # crossing helical lattice on shaft
        for k, (a0, direction) in enumerate([(0.2, 1), (2.5, -1), (4.6, 1), (1.2, -1)]):
            pts = []
            for q in range(17):
                tt = q / 16
                a = a0 + direction * TAU * 0.85 * tt
                zz = 0.108 + tt * 0.150
                rr = 0.0605 + 0.004 * math.sin(PI * tt + k)
                pts.append((cx + (rr + 0.004) * math.cos(a), 0.012 + (rr + 0.006) * math.sin(a), zz))
            ob, Pw, Cw, _ = make_tube(f"Boot_{tag}_Lattice_{k}", pts, 0.0045, M["WireGold"], parent=prop_root,
                                       sides=7, per_seg=5, caps=True)
            rrng = random.Random(SEED + 900 + k + (70 if s > 0 else 0))
            for i in rrng.sample(range(len(Cw)), 5):
                wire_pts.append(Pw[i, rrng.randrange(Pw.shape[1])])
            wires.append((ob, Pw, Cw))

        # toe and instep curved braces
        for k, (aa, yy0, yy1, zz0, zz1) in enumerate([(0.8, -0.185, -0.035, 0.090, 0.108), (2.3, -0.185, -0.035, 0.090, 0.108)]):
            pts = []
            for q in range(10):
                tt = q / 9
                yy = lerp(yy0, yy1, tt)
                fac = math.sqrt(max(0.12, 1.0 - (abs(yy - fy) / 0.153) ** 2))
                pts.append((cx + s * (0.036 + 0.016 * fac) * math.cos(aa), yy, 0.060 + 0.050 * fac * math.sin(aa) + 0.012 * tt))
            ob, Pw, Cw, _ = make_tube(f"Boot_{tag}_Instep_Brace_{k}", pts, 0.0050, M["WireGold"], parent=prop_root,
                                       sides=7, per_seg=5, caps=True)
            rrng = random.Random(SEED + 1300 + k + (30 if s > 0 else 0))
            for i in rrng.sample(range(len(Cw)), 3):
                wire_pts.append(Pw[i, rrng.randrange(Pw.shape[1])])
            wires.append((ob, Pw, Cw))

        WIRE_LED_SOURCES["gold"].extend(wire_pts)
        # mid-sole warm LED strip like little fairy lights
        for q in range(12):
            a = TAU * q / 12 + 0.1
            wire_pts.append(np.array([cx + 0.074 * math.cos(a), fy + 0.148 * math.sin(a), 0.060 + 0.002 * math.sin(2 * a)]))
        WIRE_LED_SOURCES["gold"].extend(wire_pts[-12:])


build_boots()


# --- Hood, gold lining, hat --------------------------------------------------
HOOD_C = np.array([0.0, 0.018, 1.572])
HOOD_R = np.array([0.302, 0.292, 0.288])
OPEN_C = np.array([0.0, 0.0, 1.574])
OPEN_RX, OPEN_RZ = 0.169, 0.201


def hood_shell_keep(x, y, z):
    ex = (x - OPEN_C[0]) / (OPEN_RX + 0.004)
    ez = (z - OPEN_C[2]) / (OPEN_RZ + 0.004)
    return not (y < HOOD_C[1] - 0.035 and ex * ex + ez * ez < 1.0)


def build_hood():
    nu, nv = 132, 72
    lon = np.linspace(-PI, PI, nu, endpoint=False)
    lat = np.linspace(-PI / 2, PI / 2, nv)
    P = np.empty((nv, nu, 3))
    for i, la in enumerate(lat):
        for j, lo in enumerate(lon):
            # front is -Y at lon=-pi/2
            d = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
            p = HOOD_C + HOOD_R * d
            lump = 1.0 + 0.018 * math.sin(4 * lo + 2.5 * la) + 0.011 * math.sin(7 * la - 3 * lo)
            p = HOOD_C + (p - HOOD_C) * lump
            P[i, j] = p
    # mask out the face opening (set to NaN -> skip faces)
    for i in range(nv):
        for j in range(nu):
            x, y, z = P[i, j]
            if not hood_shell_keep(x, y, z):
                P[i, j] = np.nan
    # build custom face list skipping NaN faces
    verts = []
    idx_map = {}
    faces = []
    for i in range(nv - 1):
        for j in range(nu):
            j2 = (j + 1) % nu
            ids = [(i, j), (i, j2), (i + 1, j2), (i + 1, j)]
            if any(np.isnan(P[a, b, 0]) for a, b in ids):
                continue
            for key in ids:
                if key not in idx_map:
                    idx_map[key] = len(verts)
                    verts.append(tuple(P[key]))
            faces.append(tuple(idx_map[key] for key in ids))
    ob = mesh_object("Hood_Red_Shell", verts, faces, M["RedCloth"], parent=prop_root, smooth=True)
    # valid vertices only for sampling
    valid = P.reshape(-1, 3)
    valid = valid[np.all(np.isfinite(valid), axis=1)]
    # sample subset of the hood surface avoiding opening directly
    rrng = random.Random(SEED + 33)

    def hood_sampler(n, rng, offset_prob=0.0):
        out_p, out_n = [], []
        tries = 0
        while len(out_p) < n and tries < n * 30:
            tries += 1
            u = rng.uniform(0, nu - 1)
            v = rng.uniform(0, nv - 1)
            v0 = min(int(v), nv - 2)
            tv = v - v0
            j0 = int(u) % nu
            j1 = (j0 + 1) % nu
            tu = u - math.floor(u)
            quad = [P[v0, j0], P[v0, j1], P[v0 + 1, j1], P[v0 + 1, j0]]
            if any(np.isnan(q[0]) for q in quad):
                continue
            pa = quad[0] * (1 - tu) + quad[1] * tu
            pb = quad[3] * (1 - tu) + quad[2] * tu
            val = pa * (1 - tv) + pb * tv
            du = (quad[1] - quad[0]) * (1 - tv) + (quad[2] - quad[3]) * tv
            dv = (quad[3] - quad[0]) * (1 - tu) + (quad[2] - quad[1]) * tu
            nrm = np.cross(du, dv)
            ln = np.linalg.norm(nrm)
            if ln < 1e-9:
                continue
            nrm = nrm / ln
            if np.dot(nrm, val - HOOD_C) < 0:
                nrm = -nrm
            out_p.append(val)
            out_n.append(nrm)
        return np.asarray(out_p), np.asarray(out_n)

    add_tinsel("Hood_Shell", hood_sampler, "red", 5000, 360, 0.042, led_radius=0.0064, led_offset=0.012)

    # Inner dark lining so the hole reads with depth
    inner_P = P.copy()
    for i in range(nv):
        for j in range(nu):
            if not np.isnan(inner_P[i, j, 0]):
                inner_P[i, j] = HOOD_C + (inner_P[i, j] - HOOD_C) * 0.965
    iverts, ifaces = [], []
    idx_map = {}
    for i in range(nv - 1):
        for j in range(nu):
            j2 = (j + 1) % nu
            ids = [(i, j), (i, j2), (i + 1, j2), (i + 1, j)]
            if any(np.isnan(inner_P[a, b, 0]) for a, b in ids):
                continue
            for key in ids:
                if key not in idx_map:
                    idx_map[key] = len(iverts)
                    iverts.append(tuple(inner_P[key]))
            ifaces.append(tuple(idx_map[k] for k in reversed(ids)))
    ob_in = mesh_object("Hood_Inner_Lining", iverts, ifaces, principled("Hood_Inner_Deep_Red", (0.035, 0.002, 0.004), rough=0.9, sheen=0.25),
                        parent=prop_root, smooth=True)
    ob_in["glb_export"] = 0

    # White outer hood rim (cool-white trim)
    wc = np.array([0.0, -0.191, 1.576])

    def white_rim_path(a):
        return (0.224 * math.cos(a), wc[1] + 0.014 * math.sin(a) + 0.010 * math.cos(2 * a), 1.566 + 0.198 * math.sin(a))

    rim, Pm, Cm, _ = make_loop_tube("Hood_Rim_White_Tinsel", white_rim_path, wc, 0.032, M["WhiteCloth"], parent=prop_root,
                                     path_samples=110, sides=18, lump=0.07, lump_fu=3.0, lump_fv=3.0, phase=1.3)
    add_tinsel("Hood_Rim_White", sampler_from_grid(Pm, Cm), "white", 1400, 88, 0.045, led_radius=0.0062, led_offset=0.014)

    # Gold lining / inner ring right around the opening
    gc = np.array([0.0, -0.236, 1.574])

    def gold_rim_path(a):
        return (0.167 * math.cos(a), gc[1] + 0.010 * math.sin(2 * a + 0.4), 1.574 + 0.200 * math.sin(a))

    gold, Pg, Cg, _ = make_loop_tube("Hood_Rim_Gold_Lining", gold_rim_path, gc, 0.049, M["GoldCloth"], parent=prop_root,
                                      path_samples=104, sides=16, lump=0.07, lump_fu=3.0, lump_fv=3.0, phase=0.7)
    add_tinsel("Hood_Gold_Lining", sampler_from_grid(Pg, Cg), "gold", 2800, 165, 0.046, led_radius=0.0064, led_offset=0.018)


build_hood()

HAT_INFO = {}


def build_hat():
    pts = [
        (0.030, 0.045, 1.822),
        (0.074, 0.022, 1.836),
        (0.106, -0.004, 1.818),
        (0.064, -0.040, 1.826),
        (-0.030, -0.088, 1.802),
        (-0.150, -0.145, 1.752),
        (-0.270, -0.205, 1.700),
        (-0.355, -0.240, 1.640),
    ]
    radii = [0.032, 0.094, 0.134, 0.114, 0.102, 0.090, 0.068, 0.040]
    ob, P, C, R = make_tube("Hat_Floppy_Red_Crown", pts, radii, M["RedCloth"], parent=prop_root,
                             sides=34, per_seg=18, lump=0.044, lump_fu=3.0, lump_fv=2.8, phase=0.5, caps=True)
    add_tinsel("Hat_Crown", sampler_from_grid(P, C), "red", 3500, 225, 0.042, led_radius=0.0063, led_offset=0.013)
    HAT_INFO["end"] = C[-1].copy()

    # White fluffy hat brim arching over the hood opening (open arc, not a full oval)
    arc = np.linspace(-0.12, PI + 0.12, 20)
    brim_pts = [(0.226 * math.cos(a), -0.216 + 0.016 * math.sin(2 * a) - 0.018 * (math.sin(a) ** 2),
                 1.694 + 0.074 * math.sin(a) + 0.012 * math.cos(2 * a)) for a in arc]
    brim_radii = [0.040 + 0.017 * max(0.0, math.sin(a)) ** 1.2 for a in arc]
    brim, Pb, Cb, _ = make_tube("Hat_Brim_White_Tinsel", brim_pts, brim_radii, M["WhiteCloth"], parent=prop_root,
                                 sides=18, per_seg=5, lump=0.075, lump_fu=3.0, lump_fv=3.0, phase=0.8, caps=True)
    add_tinsel("Hat_Brim_White", sampler_from_grid(Pb, Cb), "white", 1600, 105, 0.047, led_radius=0.0064, led_offset=0.016)

    # White pom-pom at the fallen tip, hanging beside the hood on the left
    pom_c = np.array([-0.388, -0.250, 1.598])
    pom_r = (0.063, 0.062, 0.061)
    make_uniform_ellipsoid("Hat_Pom_Pom", pom_c, pom_r, M["WhiteCloth"], parent=prop_root, nu=32, nv=22)
    add_tinsel("Hat_Pom_Pom", sampler_ellipsoid(pom_c, pom_r), "white", 900, 50, 0.045, led_radius=0.0060, led_offset=0.012)




build_hat()


# --- Interior armature cage (hidden structure, also used for exploded wireframe in viewer) ---
def build_armature():
    # Structural skeleton: vertical spine + torso ring + skirt hoops + shoulder bar
    _, P, C, _ = make_tube("Armature_Spine", [(0, 0.02, 0.22), (0, 0.02, 0.75), (0, 0.02, 1.18), (0, 0.02, 1.56)], 0.016, M["DarkWire"],
                            parent=prop_root, sides=10, per_seg=8, caps=True)
    Objs = [P]
    rings = [
        ("Torso_Ring", (0, 0, 1.30), (1, 0, 0), (0, 1, 0), 0.24, 0.16),
        ("Waist_Ring", (0, 0, 1.08), (1, 0, 0), (0, 1, 0), 0.22, 0.16),
        ("Skirt_Hoop_Low", (0, 0, 0.68), (1, 0, 0), (0, 1, 0), 0.38, 0.28),
        ("Skirt_Hoop_Mid", (0, 0, 0.88), (1, 0, 0), (0, 1, 0), 0.30, 0.22),
        ("Hood_Hoop", (0, 0.02, 1.70), (1, 0, 0), (0, 1, 0), 0.25, 0.23),
    ]
    for nm, cc, px, py, rx, ry in rings:
        fn = lambda a, cc=cc, px=np_vec(px), py=np_vec(py), rx=rx, ry=ry: np_vec(cc) + px * rx * math.cos(a) + py * ry * math.sin(a)
        ob, Pw, Cw, _ = make_loop_tube("Armature_" + nm, fn, cc, 0.010, M["DarkWire"], parent=prop_root, path_samples=40, sides=8)
        Objs.append(Pw)
    # shoulder bar
    make_tube("Armature_Shoulder_Bar", [(-0.43, -0.03, 1.24), (-0.20, 0.01, 1.32), (0.0, 0.02, 1.34), (0.20, 0.01, 1.32), (0.43, -0.03, 1.24)],
              0.012, M["DarkWire"], parent=prop_root, sides=10, per_seg=6, caps=True)
    # arm ribs
    for s, tag in [(-1, "R"), (1, "L")]:
        pts = [(s * 0.22, 0.006, 1.34), (s * 0.37, -0.03, 1.23), (s * 0.52, -0.085, 1.12)]
        make_tube(f"Armature_Arm_{tag}", pts, 0.012, M["DarkWire"], parent=prop_root, sides=10, per_seg=6, caps=True)
        leg = [(s * 0.115, 0.02, 1.02), (s * 0.115, 0.02, 0.62), (s * 0.115, 0.02, 0.25), (s * 0.13, 0.0, 0.10)]
        make_tube(f"Armature_Leg_{tag}", leg, 0.013, M["DarkWire"], parent=prop_root, sides=10, per_seg=6, caps=True)


build_armature()
print(f"[build] prop base + regions complete in {time.time() - T0:.1f}s")


# ===========================================================================
# PERSON INSIDE THE HOOD
# ===========================================================================
print("[build] person inside the hood…")

HEAD_C = np.array([0.0, -0.035, 1.578])
HEAD_R = np.array([0.091, 0.103, 0.132])


def _g(X, Z, cx, cz, sx, sz):
    return np.exp(-0.5 * ((X - cx) / sx) ** 2 - 0.5 * ((Z - cz) / sz) ** 2)


def face_displacement(nx, nz):
    """Feature relief (metres, forward) for the unsculpted ellipsoid head."""
    ax = np.abs(nx)
    g = _g
    amp = np.zeros_like(nx, dtype=np.float64)
    # brow ridge + eye sockets
    amp += 0.0075 * g(ax, nz, 0.40, 0.25, 0.22, 0.065)
    amp += -0.0130 * g(ax, nz, 0.40, 0.105, 0.21, 0.080)
    amp += 0.0025 * g(ax, nz, 0.39, 0.01, 0.22, 0.08)
    # nose bridge, body, tip and wings
    amp += 0.0145 * g(nx, nz, 0.0, 0.035, 0.115, 0.36)
    amp += 0.0220 * g(nx, nz, 0.0, -0.150, 0.130, 0.155)
    amp += 0.0145 * g(nx, nz, 0.0, -0.185, 0.165, 0.105)
    amp += 0.0150 * g(ax, nz, 0.135, -0.165, 0.080, 0.060)
    # nose-side valleys and cheeks
    amp += -0.0042 * g(ax, nz, 0.115, -0.13, 0.045, 0.11)
    amp += 0.0070 * g(ax, nz, 0.53, -0.020, 0.24, 0.22)
    amp += 0.0032 * g(ax, nz, 0.36, -0.25, 0.22, 0.15)
    # nasolabial crease
    amp += -0.0026 * g(ax, nz, 0.21, -0.255, 0.055, 0.125)
    # muzzle, lips and mouth crease
    amp += 0.0080 * g(nx, nz, 0.0, -0.300, 0.30, 0.075)
    amp += 0.0100 * g(nx, nz, 0.0, -0.372, 0.27, 0.068)
    amp += -0.0085 * g(nx, nz, 0.0, -0.336, 0.33, 0.026)
    amp += -0.0040 * g(ax, nz, 0.32, -0.345, 0.070, 0.034)
    # chin
    amp += 0.0125 * g(nx, nz, 0.0, -0.71, 0.30, 0.15)
    amp += -0.0030 * g(nx, nz, 0.0, -0.84, 0.25, 0.06)
    return amp


def head_front_y(x, z):
    """Approximate front surface y at local head x,z (world local prop coords)."""
    nx = np.clip((x - HEAD_C[0]) / (HEAD_R[0] * (1.0 - 0.20 * max(0.0, -(z - HEAD_C[2]) / HEAD_R[2]) ** 1.6)), -0.985, 0.985)
    nz = np.clip((z - HEAD_C[2]) / HEAD_R[2], -0.985, 0.985)
    ny = -np.sqrt(max(1.0 - nx * nx - nz * nz, 0.02))
    y_base = HEAD_C[1] + HEAD_R[1] * ny * (1.0 - 0.06 * (-ny))
    fw = max(0.0, -ny) ** 1.6
    return float(y_base - face_displacement(np.array([nx]), np.array([nz]))[0] * fw)


def build_head():
    nu, nv = 116, 78
    lon = np.linspace(-PI, PI, nu, endpoint=False)
    lat = np.linspace(-PI / 2 + 0.015, PI / 2 - 0.015, nv)
    P = np.empty((nv, nu, 3))
    for i, la in enumerate(lat):
        for j, lo in enumerate(lon):
            nx = math.cos(la) * math.cos(lo)
            ny = math.cos(la) * math.sin(lo)
            nz = math.sin(la)
            taper = 1.0 - 0.20 * max(0.0, -nz) ** 1.6
            # slight jaw fullness at the back corners
            x = HEAD_R[0] * nx * taper
            y = HEAD_R[1] * ny * (1.0 - 0.06 * max(0.0, -ny))
            fw = max(0.0, -ny) ** 1.6
            amp = float(face_displacement(np.array([nx]), np.array([nz]))[0]) * fw
            y -= amp
            # bring the lower jaw and chin very slightly forward, flatten the back
            z = HEAD_R[2] * nz
            P[i, j] = HEAD_C + np.array([x, y, z])
    ob = make_grid("Person_Head_Sculpt", P, M["Skin"], coll=COL_PERSON, parent=person_root, close_u=True)
    # subtle corrective smooth so no pinched latitude steps show
    mod = ob.modifiers.new("Corrective_Smooth", "SMOOTH")
    mod.factor = 0.35
    mod.iterations = 2
    return ob


build_head()

# Neck and shoulders (dark knit crewneck)
_neck = make_tube("Person_Neck", [(0, -0.018, 1.405), (0, -0.015, 1.475), (0, -0.025, 1.535)],
                  [0.060, 0.056, 0.058], M["Skin"], coll=COL_PERSON, parent=person_root, sides=28, per_seg=8, caps=False)
# shoulders / upper torso
_shoulder_c = np.array([0.0, 0.025, 1.305])
_shoulder_r = (0.225, 0.125, 0.155)
make_uniform_ellipsoid("Person_Shoulders_Knit", _shoulder_c, _shoulder_r, M["Shirt"], coll=COL_PERSON, parent=person_root, nu=44, nv=24)
# collar of the knit shirt
_shirt_c = np.array([0.0, -0.008, 1.410])
_shirt_loop = lambda a: _shirt_c + np.array([0.080 * math.cos(a), 0.075 * math.sin(a), 0.008 * math.sin(2 * a)])
_shirt_ob, _, _, _ = make_loop_tube("Person_Shirt_Collar", _shirt_loop, _shirt_c, 0.019, M["Shirt"], coll=COL_PERSON,
                                    parent=person_root, path_samples=52, sides=10, lump=0.08, lump_fu=3.0)
_shirt_ob["glb_export"] = 0


def make_uv_section(name, center, radii, lat0, lat1, mat, nu=28, nv=8, parent=person_root):
    LA = np.linspace(lat0, lat1, nv)
    LO = np.linspace(-PI, PI, nu, endpoint=False)
    P = np.empty((nv, nu, 3))
    for i, la in enumerate(LA):
        for j, lo in enumerate(LO):
            P[i, j] = np.array(center) + np.array([radii[0] * math.cos(la) * math.cos(lo),
                                                    radii[1] * math.cos(la) * math.sin(lo),
                                                    radii[2] * math.sin(la)])
    return make_grid(name, P, mat, coll=COL_PERSON, parent=parent, close_u=True)


def make_ellipsoid_obj(name, center, radii, mat, coll=COL_PERSON, parent=person_root, nu=24, nv=14, loc_rot=None):
    ob = make_uniform_ellipsoid(name, center, radii, mat, coll=coll, parent=parent, nu=nu, nv=nv)
    if loc_rot is not None:
        ob.rotation_euler = loc_rot
    return ob


# Ears
for s, tag in [(-1, "R"), (1, "L")]:
    make_uniform_ellipsoid(f"Person_Ear_{tag}", (s * 0.093, -0.010, 1.574), (0.014, 0.022, 0.032), M["Skin"], coll=COL_PERSON, parent=person_root, nu=24, nv=16)
    make_uniform_ellipsoid(f"Person_Ear_Inner_{tag}", (s * 0.101, -0.018, 1.575), (0.006, 0.012, 0.020), M["SkinDark"], coll=COL_PERSON, parent=person_root, nu=18, nv=12)

# Eyes, lids, iris/pupil
EYE_X = 0.0355
EYE_Z = 1.5895
EYE_INFO = {}
for s, tag in [(-1, "R"), (1, "L")]:
    ex = s * EYE_X
    surf = head_front_y(ex, EYE_Z)
    ec = np.array([ex, surf + 0.0090, EYE_Z])
    EYE_INFO[tag] = ec
    sr = (0.0158, 0.0142, 0.0150)
    make_uniform_ellipsoid(f"Person_Eye_Sclera_{tag}", ec, sr, M["EyeWhite"], coll=COL_PERSON, parent=person_root, nu=36, nv=20)
    # iris + pupil as flattened ellipsoids sitting on the front of the eyeball
    iris_c = ec + np.array([0.0, -0.0130, 0.0])
    make_uniform_ellipsoid(f"Person_Eye_Iris_{tag}", iris_c, (0.0062, 0.0022, 0.0062), M["Iris"], coll=COL_PERSON, parent=person_root, nu=28, nv=12)
    pupil_c = ec + np.array([0.0, -0.0141, 0.0])
    make_uniform_ellipsoid(f"Person_Eye_Pupil_{tag}", pupil_c, (0.0030, 0.0016, 0.0032), M["Pupil"], coll=COL_PERSON, parent=person_root, nu=24, nv=10)
    glint_c = ec + np.array([-0.0018, -0.0152, 0.0026])
    make_uniform_ellipsoid(f"Person_Eye_Glint_{tag}", glint_c, (0.00095, 0.00075, 0.00095), M["EyeGlint"], coll=COL_PERSON, parent=person_root, nu=12, nv=8)
    # upper and lower lids are partial skin shells around the eye
    make_uv_section(f"Person_Upper_Lid_{tag}", ec, (0.0170, 0.0152, 0.0162), 0.33, 1.55, M["Skin"])
    make_uv_section(f"Person_Lower_Lid_{tag}", ec, (0.0166, 0.0150, 0.0159), -1.35, -0.70, M["Skin"])
    # lash line: a very thin dark upper arc
    lash_pts = []
    for q in range(9):
        a = lerp(-0.72, 0.72, q / 8)
        la = 0.33 + 0.06 * math.sin((q / 8) * PI)
        lash_pts.append(ec + np.array([0.0175 * math.cos(la) * math.sin(a) * 0.92,
                                       -0.0159 * math.cos(la) * math.cos(a),
                                       0.0166 * math.sin(la) + 0.0006]))
    make_tube(f"Person_Lash_Line_{tag}", lash_pts, [0.0005, 0.0011, 0.0012, 0.0011, 0.0008, 0.0011, 0.0012, 0.0011, 0.0005],
              M["Hair"], coll=COL_PERSON, parent=person_root, sides=6, per_seg=3, caps=True)

# Eyebrows
for s, tag in [(-1, "R"), (1, "L")]:
    pts, rad = [], []
    for q in range(7):
        tt = q / 6
        x = s * lerp(0.017, 0.063, tt)
        z = 1.6155 + 0.0065 * math.sin(PI * tt) - 0.0030 * tt
        y = head_front_y(x, z) - 0.0022
        pts.append((x, y, z))
        rad.append(0.0026 + 0.0022 * math.sin(PI * (0.12 + 0.78 * tt)))
    make_tube(f"Person_Eyebrow_{tag}", pts, rad, M["Hair"], coll=COL_PERSON, parent=person_root, sides=8, per_seg=5, caps=True)

# Nostrils tucked under the nose tip
for s, tag in [(-1, "R"), (1, "L")]:
    nx_, nz_ = s * 0.0088, 1.5438
    ny_ = head_front_y(nx_, nz_) - 0.0024
    ob = make_uniform_ellipsoid(f"Person_Nostril_{tag}", (nx_, ny_, nz_), (0.0029, 0.0020, 0.0018), M["SkinDark"], coll=COL_PERSON, parent=person_root, nu=18, nv=10)
    ob.rotation_euler[0] = math.radians(-28)

# Lips and mouth line
MOUTH_Z = 1.5332
for s, tag in [(-1, "R"), (1, "L")]:
    lx = s * 0.0082
    lz = MOUTH_Z + 0.0030
    ly = head_front_y(lx, lz) - 0.0004
    make_uniform_ellipsoid(f"Person_Upper_Lip_{tag}", (lx, ly, lz), (0.0092, 0.0032, 0.0027), M["Lips"], coll=COL_PERSON, parent=person_root, nu=24, nv=12)
low_y = head_front_y(0.0, MOUTH_Z - 0.0036) - 0.0002
make_uniform_ellipsoid("Person_Lower_Lip", (0.0, low_y, MOUTH_Z - 0.0034), (0.0145, 0.0036, 0.0034), M["Lips"], coll=COL_PERSON, parent=person_root, nu=28, nv=12)
line_pts, line_rad = [], []
for q in range(11):
    tt = q / 10
    x = lerp(-0.0245, 0.0245, tt)
    z = MOUTH_Z + 0.0012 * math.sin(PI * tt) - 0.0008 * (2 * tt - 1) ** 2
    y = head_front_y(x, z) - 0.0030
    line_pts.append((x, y, z))
    line_rad.append(0.00055 + 0.00045 * math.sin(PI * tt))
make_tube("Person_Mouth_Line", line_pts, line_rad, M["MouthLine"], coll=COL_PERSON, parent=person_root, sides=6, per_seg=3, caps=True)


# Hair cap + swept quiff locks
def build_hair_cap():
    nu, nv = 92, 22
    lon = np.linspace(-PI, PI, nu, endpoint=False)
    HC = np.array([0.0, -0.030, 1.590])
    HR = np.array([0.100, 0.108, 0.122])
    P = np.empty((nv, nu, 3))
    for j, lo in enumerate(lon):
        fl = max(0.0, -math.sin(lo))
        bk = max(0.0, math.sin(lo))
        lat_min = 0.025 + 0.615 * fl ** 1.12 - 0.735 * bk ** 0.95
        # little sideburn at the temples
        if abs(math.cos(lo)) > 0.65:
            lat_min -= 0.05 * abs(math.cos(lo))
        for i in range(nv):
            tt = i / (nv - 1)
            la = lerp(lat_min, PI / 2 - 0.025, tt)
            lump = 1.0 + 0.022 * math.sin(5 * lo + 2.5 * la) + 0.014 * math.sin(9 * la - 3 * lo)
            P[i, j] = HC + HR * lump * np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    ob = make_grid("Person_Hair_Cap", P, M["Hair"], coll=COL_PERSON, parent=person_root, close_u=True)
    return ob


build_hair_cap()

# Quiff: swept locks from the hairline across the top, kept off the forehead
lock_specs = []
for i in range(7):
    u = i / 6.0
    x0 = lerp(-0.064, 0.036, u)
    y0 = -0.109 + 0.020 * abs(u - 0.45)
    z0 = 1.676 + 0.010 * math.sin(PI * u)
    p0 = (x0, y0, z0)
    p1 = (x0 + 0.008 + 0.015 * u, y0 + 0.016, 1.711 + 0.006 * math.sin(PI * u))
    p2 = (x0 + 0.030 + 0.030 * u, -0.064, 1.739 - 0.004 * abs(u - 0.5))
    p3 = (x0 + 0.046 + 0.038 * u, -0.012, 1.735 - 0.006 * abs(u - 0.5))
    p4 = (x0 + 0.040 + 0.036 * u, 0.034, 1.705 - 0.006 * abs(u - 0.5))
    r = [0.0020, 0.0095 + 0.0025 * math.sin(PI * u), 0.0125 + 0.0035 * math.sin(PI * u),
         0.0105 + 0.0030 * math.sin(PI * u), 0.0018]
    lock_specs.append(([p0, p1, p2, p3, p4], r))
for i in range(3):
    u = i / 2.0
    x0 = lerp(-0.040, 0.024, u)
    p0 = (x0, -0.086, 1.704)
    p1 = (x0 + 0.020, -0.050, 1.730)
    p2 = (x0 + 0.036, -0.012, 1.738)
    p3 = (x0 + 0.036, 0.026, 1.716)
    r = [0.0025, 0.011, 0.012, 0.0025]
    lock_specs.append(([p0, p1, p2, p3], r))
for k, (pts, r) in enumerate(lock_specs):
    make_tube(f"Person_Hair_Quiff_{k}", pts, r, M["HairGlint"] if k % 3 == 1 else M["Hair"],
              coll=COL_PERSON, parent=person_root, sides=12, per_seg=8, lump=0.05, lump_fu=2.0, lump_fv=2.0, phase=0.7 * k)
# temple/sideburn wisps
for s, tag in [(-1, "R"), (1, "L")]:
    pts = [(s * 0.089, -0.070, 1.622), (s * 0.096, -0.055, 1.602), (s * 0.098, -0.040, 1.582), (s * 0.095, -0.038, 1.566)]
    make_tube(f"Person_Hair_Sideburn_{tag}", pts, [0.006, 0.010, 0.008, 0.0025], M["Hair"], coll=COL_PERSON, parent=person_root, sides=10, per_seg=6, caps=True)


# Glasses --------------------------------------------------------------------
LENS_Y = min(head_front_y(EYE_X, EYE_Z), head_front_y(-EYE_X, EYE_Z)) - 0.0225
GLASSES_INFO = {"lens_y": LENS_Y}


def rounded_rect_pts(cx, y, cz, hw, hh, r, seg=6):
    pts = []
    corners = [(hw - r, hh - r, 0.0), (-(hw - r), hh - r, PI / 2), (-(hw - r), -(hh - r), PI), (hw - r, -(hh - r), 3 * PI / 2)]
    # order counterclockwise when viewed from front (-Y): start top-right going CCW in XZ as seen from -Y
    corners = [(hw - r, hh - r, 0.0), (-(hw - r), hh - r, PI / 2), (-(hw - r), -(hh - r), PI), (hw - r, -(hh - r), 3 * PI / 2)]
    for ax, az, a0 in corners:
        for k in range(seg + 1):
            a = a0 + (PI / 2) * k / seg
            pts.append((cx + ax + r * math.cos(a), y, cz + az + r * math.sin(a)))
    return pts


def make_loop_from_points(name, pts, radius, mat, coll=COL_PERSON, parent=person_root, sides=8, smooth_path=False, per_seg=4):
    pts = [np.asarray(p, dtype=np.float64) for p in pts]
    if smooth_path:
        centers, _ = sample_catmull(pts, per_seg=per_seg, closed=True)
        centers = centers[:-1]
    else:
        centers = np.asarray(pts, dtype=np.float64)
    n = len(centers)
    tang = normalize_rows(np.roll(centers, -1, axis=0) - np.roll(centers, 1, axis=0))
    mean = centers.mean(axis=0)
    radial = centers - mean
    R = radial - tang * np.einsum("ij,ij->i", radial, tang)[:, None]
    R = normalize_rows(R)
    U = np.cross(tang, R)
    ang = np.linspace(0, TAU, sides, endpoint=False)
    rad = np.full(n, float(radius))
    P = centers[:, None, :] + np.cos(ang)[None, :, None] * R[:, None, :] * rad[:, None, None] \
        + np.sin(ang)[None, :, None] * U[:, None, :] * rad[:, None, None]
    ob = make_grid(name, P, mat, coll=coll, parent=parent, close_u=True, close_v=True)
    return ob


GL_HW, GL_HH, GL_R, GL_Z = 0.0295, 0.0235, 0.0110, EYE_Z + 0.0010
GL_CX = 0.0385
for s, tag in [(-1, "R"), (1, "L")]:
    cx = s * GL_CX
    rect = rounded_rect_pts(cx, LENS_Y, GL_Z, GL_HW, GL_HH, GL_R, seg=6)
    make_loop_from_points(f"Glasses_Frame_{tag}", rect, 0.0035, M["GlassesBlack"], sides=9, smooth_path=False)
    # lens as a thin convex fan, just behind the rim plane
    boundary = [np.array(p) for p in rect]
    center = np.array([cx, LENS_Y, GL_Z])
    verts = [tuple(center + np.array([0, 0.0010, 0]))] + [(p[0], p[1] + 0.0010, p[2]) for p in boundary]
    faces = []
    n = len(boundary)
    for i in range(n):
        faces.append((0, 1 + i, 1 + (i + 1) % n))
    mesh_object(f"Glasses_Lens_{tag}", verts, faces, M["Lens"], coll=COL_PERSON, parent=person_root, smooth=False)
    # hinge block
    hx = cx + s * (GL_HW + 0.0015)
    make_uniform_ellipsoid(f"Glasses_Hinge_{tag}", (hx, LENS_Y + 0.002, GL_Z + 0.007), (0.0040, 0.0040, 0.0040), M["GlassesHinge"], coll=COL_PERSON, parent=person_root, nu=14, nv=10)
    # temple arm sweeping back to the ear
    tpts = [(hx, LENS_Y + 0.002, GL_Z + 0.007), (s * 0.071, LENS_Y + 0.012, GL_Z + 0.007),
            (s * 0.091, -0.095, GL_Z + 0.004), (s * 0.100, -0.040, GL_Z + 0.002),
            (s * 0.101, 0.005, GL_Z - 0.004)]
    make_tube(f"Glasses_Temple_{tag}", tpts, [0.0036, 0.0034, 0.0033, 0.0032, 0.0028], M["GlassesBlack"], coll=COL_PERSON, parent=person_root, sides=8, per_seg=6, caps=True)

# bridge over the nose (arched, straight keyhole-style rather than curling)
_bx = GL_CX - GL_HW
_bz = GL_Z + 0.0075
bridge_pts = [(-_bx, LENS_Y, _bz), (-_bx * 0.55, LENS_Y - 0.0007, _bz + 0.0020),
              (0.0, LENS_Y - 0.0012, _bz + 0.0028), (_bx * 0.55, LENS_Y - 0.0007, _bz + 0.0020),
              (_bx, LENS_Y, _bz)]
make_tube("Glasses_Bridge", bridge_pts, 0.0031, M["GlassesBlack"], coll=COL_PERSON, parent=person_root, sides=9, per_seg=5, caps=True)


# ---------------------------------------------------------------------------
# White sneakers underneath the prop
# ---------------------------------------------------------------------------
def superellipse_xy(cx, cy, rx, ry, power=2.7, n=64):
    pts = []
    for i in range(n):
        a = TAU * i / n
        c, s = math.cos(a), math.sin(a)
        pts.append((cx + rx * math.copysign(abs(c) ** (2.0 / power), c),
                    cy + ry * math.copysign(abs(s) ** (2.0 / power), s)))
    return pts


def build_sneaker(s, tag):
    cx = s * 0.212
    cy = -0.064
    # Cream rubber sole, built from layered superellipse rings
    levels = [(0.004, 0.059, 0.146), (0.010, 0.066, 0.156), (0.026, 0.068, 0.160),
              (0.044, 0.065, 0.156), (0.051, 0.061, 0.150)]
    n = 64
    P = np.empty((len(levels), n, 3))
    for i, (z, rx, ry) in enumerate(levels):
        ring = superellipse_xy(cx, cy, rx, ry, 2.75, n)
        for j, (x, y) in enumerate(ring):
            P[i, j] = (x, y, z)
    sole = make_grid(f"Sneaker_{tag}_Sole", P, M["SneakerSole"], coll=COL_PERSON, parent=person_root, close_u=True, cap_start=True, cap_end=True)
    # dark outsole band
    P2 = P[0].copy()
    P2[:, 2] = 0.002
    P2b = P[0].copy()
    P2b[:, 2] = 0.012
    P2b[:, 0] = cx + (P2b[:, 0] - cx) * 1.01
    P2b[:, 1] = cy + (P2b[:, 1] - cy) * 1.01
    make_grid(f"Sneaker_{tag}_Outsole", np.stack([P2, P2b]), M["SneakerOutsole"], coll=COL_PERSON, parent=person_root, close_u=True, cap_start=True)
    # white foxing stripe around the sole
    loop_c = np.array([cx, cy, 0.043])
    loop_pts = [np.array([x, y, 0.046 + 0.002 * math.sin(3 * a)]) for a, (x, y) in zip(np.linspace(0, TAU, 64, endpoint=False), superellipse_xy(cx, cy, 0.0665, 0.157, 2.75, 64))]
    make_loop_from_points(f"Sneaker_{tag}_Foxing_Stripe", loop_pts, 0.0042, M["SneakerSole"], sides=8)

    # Upper: mesh toe box, leather quarter and heel, padded tongue
    make_uniform_ellipsoid(f"Sneaker_{tag}_ToeBox", (cx, cy - 0.082, 0.082), (0.0585, 0.075, 0.039), M["SneakerMesh"], coll=COL_PERSON, parent=person_root, nu=40, nv=22)
    make_uniform_ellipsoid(f"Sneaker_{tag}_Quarter", (cx, cy - 0.004, 0.100), (0.056, 0.094, 0.053), M["SneakerLeather"], coll=COL_PERSON, parent=person_root, nu=44, nv=24)
    make_uniform_ellipsoid(f"Sneaker_{tag}_Heel", (cx, cy + 0.100, 0.112), (0.0525, 0.058, 0.070), M["SneakerLeather"], coll=COL_PERSON, parent=person_root, nu=36, nv=22)
    # grey suede toe cap overlay and heel tab
    make_uniform_ellipsoid(f"Sneaker_{tag}_ToeCap", (cx, cy - 0.128, 0.077), (0.0585, 0.040, 0.032), M["SneakerLeather"], coll=COL_PERSON, parent=person_root, nu=32, nv=18)
    make_uniform_ellipsoid(f"Sneaker_{tag}_HeelTab", (cx, cy + 0.151, 0.136), (0.020, 0.008, 0.026), M["SneakerGrey"], coll=COL_PERSON, parent=person_root, nu=22, nv=14)
    # side panels / brand-like abstract stripes, on the outer side
    ox = cx + s * 0.052
    for k, (dy, dz, rr) in enumerate([(-0.045, 0.105, (0.0045, 0.031, 0.008)), (-0.015, 0.097, (0.0048, 0.033, 0.009)), (0.017, 0.090, (0.0045, 0.028, 0.008))]):
        ob = make_uniform_ellipsoid(f"Sneaker_{tag}_SideStripe_{k}", (ox, cy + dy, dz), rr, M["SneakerGrey"], coll=COL_PERSON, parent=person_root, nu=20, nv=12)
        ob.rotation_euler[0] = math.radians(24)
    # tongue
    tongue_pts = [(cx, cy - 0.078, 0.129), (cx, cy - 0.035, 0.148), (cx, cy + 0.022, 0.160), (cx, cy + 0.058, 0.168)]
    t_ob, t_P, t_C, _ = make_tube(f"Sneaker_{tag}_Tongue", tongue_pts, 0.036, M["SneakerLeather"], coll=COL_PERSON, parent=person_root, sides=18, per_seg=8, caps=True)
    # scale the tongue flatter: directly transform P before mesh instead? (already built; apply object scale in local z)
    # keep it as a rounded padded tongue; it reads well under the trousers.
    # Padded collar loop + dark opening
    collar_c = np.array([cx, cy + 0.100, 0.176])
    collar_path = lambda a: collar_c + np.array([0.043 * math.cos(a), 0.046 * math.sin(a), 0.006 * math.sin(2 * a + 0.4) - 0.004 * math.cos(a)])
    make_loop_tube(f"Sneaker_{tag}_Collar", collar_path, collar_c, 0.011, M["SneakerLeather"], coll=COL_PERSON, parent=person_root, path_samples=44, sides=10, lump=0.05, lump_fu=3.0)
    make_uniform_ellipsoid(f"Sneaker_{tag}_Opening", (cx, cy + 0.103, 0.178), (0.037, 0.040, 0.010), M["SneakerLining"], coll=COL_PERSON, parent=person_root, nu=28, nv=12)
    # Laces: crossing pairs down the tongue
    for k in range(6):
        yy = cy - 0.070 + k * 0.021
        zz = 0.149 + 0.0040 * k
        half = 0.030
        for d in (-1, 1):
            pts = [(cx - half, yy - 0.010, zz - 0.004), (cx - 0.008 * d, yy - 0.002, zz + 0.011),
                   (cx + 0.008 * d, yy + 0.002, zz + 0.011), (cx + half, yy + 0.010, zz - 0.002)]
            make_tube(f"Sneaker_{tag}_Lace_{k}_{'a' if d < 0 else 'b'}", pts, 0.0040, M["SneakerLace"], coll=COL_PERSON, parent=person_root, sides=7, per_seg=4, caps=True)


build_sneaker(-1, "R")
build_sneaker(1, "L")
print(f"[build] person complete in {time.time() - T0:.1f}s")


# ===========================================================================
# PLATFORM (world coordinates; top at Z = ZP)
# ===========================================================================
print("[build] platform, street, lights…")

PLAT_HALF_W = 0.96
PLAT_HALF_D = 0.74
PLAT_CY = -0.015


def make_box(name, center, half, mats, face_mats=None, bevel=0.0, coll=COL_STAGE, parent=None, segments=3):
    cx, cy, cz = center
    hx, hy, hz = half
    v = [(cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz), (cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz),
         (cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz), (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz)]
    # order: bottom, top, front(-Y), right(+X), back(+Y), left(-X)
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    fm = face_mats or [0] * 6
    ob = mesh_object(name, v, f, mats, coll=coll, parent=parent, smooth=False, mat_idx=fm)
    if bevel > 0:
        mod = ob.modifiers.new("Softened_Edges", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(40)
        # apply so glTF and render share the exact mesh
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        bpy.ops.object.modifier_apply(modifier=mod.name)
        ob.select_set(False)
    return ob


# lower plywood carcass + pale painted top skin/lip
plat_base = make_box("Platform_Plywood_Base", (0, PLAT_CY, 0.034), (PLAT_HALF_W, PLAT_HALF_D, 0.036),
                     [M["PlatformSide"]], [0, 0, 0, 0, 0, 0], bevel=0.007, segments=3)
plat_top = make_box("Platform_Painted_Top", (0, PLAT_CY, ZP - 0.0045), (PLAT_HALF_W - 0.008, PLAT_HALF_D - 0.008, 0.0045),
                    [M["PlatformTop"], M["PlatformSide"]], [0, 0, 1, 1, 1, 1], bevel=0.0035, segments=2)

# Brushed brass maker's plaque on the front edge
plaque_y = PLAT_CY - PLAT_HALF_D - 0.005
make_box("Platform_Brass_Plaque", (0.56, plaque_y + 0.003, 0.029), (0.118, 0.004, 0.023), [M["Plaque"]], bevel=0.003, coll=COL_STAGE, segments=2)
try:
    fnt = bpy.data.curves.new("Plaque_Lettering", "FONT")
    fnt.body = "LUMIERE  ·  No. 025"
    fnt.align_x = "CENTER"
    fnt.align_y = "CENTER"
    fnt.size = 0.019
    fnt.extrude = 0.0004
    fnt.bevel_depth = 0.00015
    tob = bpy.data.objects.new("Platform_Plaque_Text", fnt)
    COL_STAGE.objects.link(tob)
    tob.location = (0.56, plaque_y - 0.0015, 0.028)
    tob.rotation_euler = (math.radians(90), 0, 0)
    bpy.context.view_layer.objects.active = tob
    tob.select_set(True)
    bpy.ops.object.convert(target="MESH")
    tob = bpy.context.view_layer.objects.active
    tob.data.materials.append(M["PlaqueText"])
    tob["glb_export"] = 1
    tob.select_set(False)
except Exception as e:
    print("plaque lettering skipped:", e)

# A couple of subtle yellowed packing-tape seams on the painted top
for k, (xx, yy, ang, ln) in enumerate([(0.34, -0.35, 0.30, 0.22), (-0.52, 0.24, -0.55, 0.18)]):
    pass

# ===========================================================================
# NIGHT STREET SET (background, world coords)
# ===========================================================================
# Wet asphalt ground
gv = [(-18, -10, 0.0), (18, -10, 0.0), (18, 22, 0.0), (-18, 22, 0.0)]
gob = mesh_object("Street_Asphalt_Ground", gv, [(0, 1, 2, 3)], M["Asphalt"], coll=COL_BG, smooth=False)

# Sidewalk strip & curb in the soft background
make_box("Street_Sidewalk", (0, 8.85, 0.055), (9.0, 0.85, 0.055), [M["StoneColumn"]], bevel=0.02, coll=COL_BG, segments=2)
make_box("Street_Curb", (0, 7.98, 0.045), (9.0, 0.09, 0.06), [M["StoneCapital"]], bevel=0.018, coll=COL_BG, segments=2)

# Back facade wall + dim windows
wall = mesh_object("Street_Facade_Wall", [(-10, 10.15, 0), (10, 10.15, 0), (10, 10.15, 9), (-10, 10.15, 9)],
                   [(0, 1, 2, 3)], M["BackgroundWall"], coll=COL_BG, smooth=False)
# Tall dim windows (emissive panes) recessed in dark frames
for k, (wx, wz, ww, wh, mat) in enumerate([
    (-2.05, 1.72, 0.42, 1.75, M["WindowDimWarm"]),
    (-1.50, 2.05, 0.30, 1.35, M["WindowDimCool"]),
    (1.25, 1.92, 0.44, 1.85, M["WindowDimWarm"]),
    (1.90, 1.55, 0.32, 1.50, M["WindowDimCool"]),
]):
    y = 10.08
    gv = [(wx - ww / 2, y, wz - wh / 2), (wx + ww / 2, y, wz - wh / 2), (wx + ww / 2, y, wz + wh / 2), (wx - ww / 2, y, wz + wh / 2)]
    mesh_object(f"Street_Window_Pane_{k}", gv, [(0, 1, 2, 3)], mat, coll=COL_BG, smooth=False)
    # muntins
    make_box(f"Street_Window_Mullion_V_{k}", (wx, y - 0.015, wz), (0.022, 0.02, wh / 2 + 0.04), [M["BackgroundWall"]], coll=COL_BG, segments=1)
    make_box(f"Street_Window_Mullion_H_{k}", (wx, y - 0.016, wz), (ww / 2 + 0.03, 0.02, 0.022), [M["BackgroundWall"]], coll=COL_BG, segments=1)

# Classical portico columns, bases, capitals and entablature
COLUMN_X = [-1.62, 1.56]
COLUMN_Y = 8.35
for k, cx in enumerate(COLUMN_X):
    # plinth + torus-like base
    make_box(f"Column_{k}_Plinth", (cx, COLUMN_Y, 0.16), (0.36, 0.36, 0.16), [M["StoneColumn"]], bevel=0.025, coll=COL_BG, segments=2)
    make_loop_tube(f"Column_{k}_Base_Ring", lambda a, cx=cx: (cx + 0.31 * math.cos(a), COLUMN_Y + 0.31 * math.sin(a), 0.345), (cx, COLUMN_Y, 0.345), 0.045, M["StoneCapital"], coll=COL_BG, path_samples=40, sides=10)
    # fluted shaft (flutes as radial ripples)
    nv, nu = 34, 48
    th = np.linspace(0, TAU, nu, endpoint=False)
    zs = np.linspace(0.36, 4.25, nv)
    P = np.empty((nv, nu, 3))
    for i, zz in enumerate(zs):
        tt = (zz - 0.36) / (4.25 - 0.36)
        rr = 0.285 - 0.038 * tt ** 0.8 + 0.035 * (1 - tt) ** 3
        flute = 1.0 + 0.035 * np.cos(16 * th + 0.2)
        P[i, :, 0] = cx + rr * flute * np.cos(th)
        P[i, :, 1] = COLUMN_Y + rr * flute * np.sin(th)
        P[i, :, 2] = zz
    make_grid(f"Column_{k}_Fluted_Shaft", P, M["StoneColumn"], coll=COL_BG, close_u=True, cap_start=True, cap_end=True)
    # capital: echinus + abacus
    make_loop_tube(f"Column_{k}_Capital_Neck", lambda a, cx=cx: (cx + 0.285 * math.cos(a), COLUMN_Y + 0.285 * math.sin(a), 4.25), (cx, COLUMN_Y, 4.25), 0.055, M["StoneCapital"], coll=COL_BG, path_samples=40, sides=10)
    # flared bell
    nv, nu = 12, 44
    th = np.linspace(0, TAU, nu, endpoint=False)
    P = np.empty((nv, nu, 3))
    for i in range(nv):
        tt = i / (nv - 1)
        rr = 0.30 + 0.13 * tt ** 1.7
        for j, a in enumerate(th):
            P[i, j] = (cx + rr * math.cos(a), COLUMN_Y + rr * math.sin(a), 4.29 + 0.19 * tt)
    make_grid(f"Column_{k}_Capital_Bell", P, M["StoneCapital"], coll=COL_BG, close_u=True, cap_end=True)
    make_box(f"Column_{k}_Abacus", (cx, COLUMN_Y, 4.55), (0.45, 0.45, 0.075), [M["StoneCapital"]], bevel=0.02, coll=COL_BG, segments=2)
    if k == 0 or k == 1:
        pass

# Entablature overhead (mostly out of frame, catches some warm spill)
make_box("Portico_Entablature", (0, 7.45, 4.95), (4.8, 0.62, 0.32), [M["StoneColumn"]], bevel=0.04, coll=COL_BG, segments=2)
make_box("Portico_Lintel", (0, 7.45, 4.69), (4.6, 0.48, 0.07), [M["StoneCapital"]], bevel=0.025, coll=COL_BG, segments=2)

# Streetlamp: cast-iron pole, gooseneck arm and warm glowing globe
LAMP_GLOBE = np.array([-1.37, 5.46, 2.185])
LAMP_BASE = np.array([-1.62, 5.52, 0.0])
_, lampP, _, _ = make_tube("Streetlamp_Pole", [(LAMP_BASE[0], LAMP_BASE[1], 0.0), (-1.62, 5.52, 0.72), (-1.618, 5.515, 1.55), (-1.605, 5.505, 2.20)], [0.048, 0.040, 0.033, 0.030], M["LampPole"], coll=COL_BG, sides=12, per_seg=9, caps=True)
make_tube("Streetlamp_Base", [(LAMP_BASE[0], LAMP_BASE[1], 0.0), (LAMP_BASE[0], LAMP_BASE[1], 0.10), (LAMP_BASE[0], LAMP_BASE[1], 0.48), (LAMP_BASE[0], LAMP_BASE[1], 0.60)],
          [0.095, 0.095, 0.058, 0.045], M["LampPole"], coll=COL_BG, sides=16, per_seg=6, lump=0.08, lump_fu=3.0, lump_fv=3.0)
arm_pts = [(-1.605, 5.505, 2.19), (-1.605, 5.50, 2.33), (-1.56, 5.485, 2.44), (-1.475, 5.47, 2.47), (-1.405, 5.465, 2.41), (LAMP_GLOBE[0], LAMP_GLOBE[1], 2.33)]
make_tube("Streetlamp_Gooseneck", arm_pts, [0.031, 0.030, 0.028, 0.027, 0.025, 0.025], M["LampPole"], coll=COL_BG, sides=12, per_seg=9, caps=True)
# lantern cap + glowing globe
make_tube("Streetlamp_Lantern_Cap", [(LAMP_GLOBE[0], LAMP_GLOBE[1], 2.245), (LAMP_GLOBE[0], LAMP_GLOBE[1], 2.285), (LAMP_GLOBE[0], LAMP_GLOBE[1], 2.31)],
          [0.095, 0.105, 0.034], M["LampPole"], coll=COL_BG, sides=20, per_seg=4, caps=True)
make_uniform_ellipsoid("Streetlamp_Glowing_Globe", tuple(LAMP_GLOBE), (0.078, 0.078, 0.090), M["StreetLampGlow"], coll=COL_BG, nu=32, nv=20)

# Bokeh fairy bulbs / distant window lights. They are real little emissive spheres
# so depth of field and Fog Glow turn them into halos.
BOKEH_SPECS = [
    (-2.16, 8.58, 1.62, M["BokehWarm"], 0.042), (-2.42, 8.72, 1.96, M["BokehAmber"], 0.026),
    (-1.96, 8.66, 2.36, M["BokehAmber"], 0.024), (-1.80, 8.64, 2.80, M["BokehWarm"], 0.040),
    (-1.28, 8.72, 2.95, M["BokehAmber"], 0.028), (-2.50, 8.60, 1.28, M["BokehWarm"], 0.026),
    (-0.68, 8.82, 3.12, M["BokehCool"], 0.026), (0.30, 8.76, 3.18, M["BokehWarm"], 0.034),
    (1.16, 8.70, 2.72, M["BokehAmber"], 0.028), (1.64, 8.62, 2.84, M["BokehWarm"], 0.046),
    (2.12, 8.56, 2.36, M["BokehAmber"], 0.028), (2.30, 8.60, 1.42, M["BokehCool"], 0.035),
    (2.56, 8.60, 1.72, M["BokehWarm"], 0.030), (1.94, 8.80, 3.24, M["BokehWarm"], 0.026),
    (-0.18, 8.86, 3.28, M["BokehCool"], 0.022), (0.86, 8.82, 1.40, M["BokehCool"], 0.024),
]
for i, (bx, by, bz, bm, br) in enumerate(BOKEH_SPECS):
    make_uniform_ellipsoid(f"Street_Bokeh_Bulb_{i:02d}", (bx, by, bz), (br, br, br), bm, coll=COL_BG, nu=16, nv=10)

# A delicate sagging string of fairy lights above the portico, mostly defocused
garland_pts = []
for i in range(17):
    tt = i / 16.0
    gx = lerp(-2.9, 3.0, tt)
    gz = 3.08 - 0.26 * math.sin(PI * tt) + 0.06 * math.sin(7 * tt)
    gy = 8.85 + 0.25 * math.sin(2.2 * tt)
    garland_pts.append((gx, gy, gz))
make_tube("Street_Garland_Wire", garland_pts, 0.006, M["LampPole"], coll=COL_BG, sides=6, per_seg=6, caps=True)
for i in (1, 3, 5, 7, 9, 11, 13, 15):
    gx, gy, gz = garland_pts[i]
    bm = M["BokehWarm"] if i % 4 == 1 else M["BokehCool"]
    make_uniform_ellipsoid(f"Street_Garland_Bulb_{i:02d}", (gx, gy - 0.02, gz - 0.028), (0.022, 0.022, 0.028), bm, coll=COL_BG, nu=14, nv=8)

# Dark distant building masses (framing silhouettes)
for k, (bx, by, bw, bd, bh) in enumerate([(-7.5, 14.5, 5.0, 2.0, 9.0), (7.2, 14.2, 5.0, 2.0, 8.0), (0.0, 16.0, 6.0, 2.0, 11.5)]):
    make_box(f"Street_Distant_Block_{k}", (bx, by, bh / 2), (bw / 2, bd / 2, bh / 2), [M["Hill"]], coll=COL_BG, segments=1)


# ===========================================================================
# LIGHTING
# ===========================================================================
def add_area(name, loc, target, color, energy, size=1.0, size_y=None, shape="RECTANGLE"):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.color = color
    ld.shape = shape
    ld.size = size
    if shape == "RECTANGLE":
        ld.size_y = size_y or size
    ob = bpy.data.objects.new(name, ld)
    COL_LIGHTS.objects.link(ob)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    ob["glb_export"] = 0
    return ob


def add_point(name, loc, color, energy, radius=0.08):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy = energy
    ld.color = color
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    COL_LIGHTS.objects.link(ob)
    ob.location = loc
    ob["glb_export"] = 0
    return ob


# Soft warm key from the camera side so the face, tinsel and platform read clearly.
add_area("Key_Soft_Warm", (-1.05, -2.25, 2.55), (0.0, -0.08, 1.22), (1.0, 0.82, 0.67), 10.5, 1.5, 1.7)
add_area("Face_Fill_Soft", (0.55, -1.80, 1.92), (0.0, -0.03, 1.62), (1.0, 0.86, 0.75), 1.4, 0.65, 0.65)
# Colored light washes close to the prop. These are in addition to the real emissive LEDs.
add_area("Red_Bounce_Front", (-0.45, -0.85, 1.28), (0.0, 0.0, 1.12), (1.0, 0.03, 0.04), 4.2, 0.60, 0.80)
add_area("Red_Bounce_Right", (0.55, -0.55, 0.95), (0.05, 0.0, 0.85), (1.0, 0.02, 0.028), 2.0, 0.50, 0.65)
add_area("Cool_Bounce_Legs", (0.25, -0.72, 0.42), (0.0, -0.03, 0.45), (0.55, 0.77, 1.0), 4.2, 0.65, 0.45)
add_area("Gold_Bounce_Boots", (0.0, -0.62, 0.16), (0.0, -0.08, 0.15), (1.0, 0.50, 0.14), 1.5, 0.36, 0.24)
# Cool rim from behind-right, red kicker from behind-left: lifts the tinsel silhouette.
add_area("Back_Rim_Cool", (1.30, 1.55, 2.45), (0.05, 0.0, 1.42), (0.46, 0.67, 1.0), 8.0, 1.2, 1.5)
add_area("Back_Rim_Red", (-1.25, 0.95, 1.22), (-0.10, 0.0, 0.86), (1.0, 0.07, 0.045), 4.5, 0.8, 1.0)
add_area("Back_Rim_Gold", (-0.55, 0.75, 1.10), (-0.15, -0.05, 0.86), (1.0, 0.48, 0.12), 2.4, 0.55, 0.55)
# Background street/column light
add_area("Backdrop_Warm_Street_Wash", (-0.4, 4.4, 3.65), (0.0, 8.35, 2.15), (1.0, 0.60, 0.34), 26.0, 2.2, 2.2)
add_area("Backdrop_Cool_Edge", (3.4, 6.8, 4.0), (2.6, 9.9, 2.2), (0.48, 0.60, 1.0), 4.0, 1.2, 1.8)
lamp_pt = add_point("Streetlamp_Warm_Spill", tuple(LAMP_GLOBE + np.array([0, -0.12, -0.02])), (1.0, 0.49, 0.16), 22.0, radius=0.22)
# Colored light pools on the pale platform, as if the LEDs really spill onto the paint.
add_area("Platform_Pool_Gold", (0.0, -0.48, 0.24), (0.0, -0.10, ZP), (1.0, 0.40, 0.06), 8.0, 0.36, 0.28)
add_area("Platform_Pool_Cool", (0.0, -0.50, 0.34), (0.0, 0.16, ZP), (0.44, 0.66, 1.0), 6.0, 0.50, 0.34)
add_area("Platform_Pool_Red", (0.0, -0.68, 0.78), (0.0, 0.18, ZP), (1.0, 0.03, 0.04), 7.5, 0.9, 0.42)

# World: deep blue-black night ambient
world = bpy.data.worlds.new("Night_Street_World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs["Color"].default_value = (0.006, 0.011, 0.024, 1.0)
bg.inputs["Strength"].default_value = 0.12


# ===========================================================================
# CAMERA
# ===========================================================================
cam_data = bpy.data.cameras.new("Hero_Camera_50mm")
cam = bpy.data.objects.new("Camera_Hero_Front_50mm", cam_data)
COL_CAM.objects.link(cam)
cam.location = (0.0, -3.26, 1.46)
cam_target = Vector((0.0, 0.0, 1.055))
cam.rotation_euler = (cam_target - cam.location).to_track_quat("-Z", "Y").to_euler()
cam_data.lens = 50.0
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 36.0
cam_data.sensor_width = 36.0
cam_data.clip_start = 0.05
cam_data.clip_end = 80.0
scene.camera = cam

focus_empty = empty("Focus_On_Face", (0.0, -0.162, ZP + 1.584), COL_CAM, size=0.08, kind="SPHERE")
cam_data.dof.use_dof = True
cam_data.dof.focus_object = focus_empty
cam_data.dof.aperture_fstop = 1.6
cam_data.dof.aperture_blades = 9
cam_data.dof.aperture_rotation = math.radians(12)
cam_data.dof.aperture_ratio = 1.0
cam["glb_export"] = 0
focus_empty["glb_export"] = 0

# ===========================================================================
# BUILD FIBRE + LED GEOMETRY
# ===========================================================================
print("[build] tinsel fibres…")
fuzz_red = build_fuzz_mesh("red", "Fuzz_Red_Tinsel", [M["RedFuzzLight"], M["RedFuzzDeep"]], prop_root, SEED + 1)
fuzz_white = build_fuzz_mesh("white", "Fuzz_White_Tinsel", [M["WhiteFuzzLight"], M["WhiteFuzzDeep"]], prop_root, SEED + 2)
fuzz_gold = build_fuzz_mesh("gold", "Fuzz_Gold_Tinsel", [M["GoldFuzzLight"], M["GoldFuzzDeep"]], prop_root, SEED + 3)

print("[build] LEDs…")
led_red, n_led_red = build_leds_mesh("red", M["LEDRed"], "LED_Red_Strings", prop_root, SEED + 11)
led_cool, n_led_cool = build_leds_mesh("cool", M["LEDCool"], "LED_CoolWhite_7000K_Strings", prop_root, SEED + 12)
wire_gold_extra = [(WIRE_LED_SOURCES["gold"], 0.0058)]
led_gold, n_led_gold = build_leds_mesh("gold", M["LEDGold"], "LED_WarmGold_2800K_Strings", prop_root, SEED + 13, extra_points=wire_gold_extra)

# hide internal structural meshes from glTF export
for ob in bpy.data.objects:
    if ob.name.startswith("Armature_"):
        ob["glb_export"] = 0
    if ob.name.startswith("Person_Shoulders") or ob.name.startswith("Person_Shirt_Collar"):
        ob["glb_export"] = 0
    if ob.type == "MESH" and ob.name.startswith("Coat_Skirt_Lining"):
        ob["glb_export"] = 0

TOTAL_FUZZ = fuzz_red["strand_count"] + fuzz_white["strand_count"] + fuzz_gold["strand_count"]
TOTAL_LEDS = n_led_red + n_led_cool + n_led_gold
print(f"[build] fuzz strands: red={fuzz_red['strand_count']} white={fuzz_white['strand_count']} gold={fuzz_gold['strand_count']} total={TOTAL_FUZZ}")
print(f"[build] LEDs: red={n_led_red} cool={n_led_cool} gold={n_led_gold} total={TOTAL_LEDS}")

# Model metadata / stats. Measure the actual topmost tinsel fibre above the platform.
prop_height_local = 0.0
for ob in bpy.data.objects:
    if ob.type == "MESH" and ob.parent == prop_root:
        co = np.empty(len(ob.data.vertices) * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", co)
        if co.size:
            prop_height_local = max(prop_height_local, float(co[2::3].max()))
PROP_HEIGHT = round(prop_height_local, 2)
print(f"[build] measured prop height above platform: {PROP_HEIGHT:.2f} m")
prop_root["height_m"] = PROP_HEIGHT
prop_root["tinsel_strands"] = TOTAL_FUZZ
prop_root["led_count_red"] = n_led_red
prop_root["led_count_cool_7000K"] = n_led_cool
prop_root["led_count_gold_2800K"] = n_led_gold
scene["description"] = f"Life-size illuminated Santa photo-op figure, {PROP_HEIGHT:.2f} m above its platform, red/white/gold tinsel with 7000K cool-white and 2800K warm-gold LEDs, with a person inside."


# ===========================================================================
# RENDER SETTINGS + COMPOSITOR (Cycles, AgX, Glare -> Fog Glow)
# ===========================================================================
scene.render.engine = "CYCLES"
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for dev in prefs.devices:
        dev.use = dev.type == "METAL"
    scene.cycles.device = "GPU"
except Exception as e:
    print("[warn] Metal GPU setup failed, falling back to CPU:", e)
    scene.cycles.device = "CPU"

scene.cycles.samples = 160
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.018
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
except Exception as e:
    print("[warn] denoiser setting:", e)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 4
scene.cycles.transmission_bounces = 6
scene.cycles.transparent_max_bounces = 12
scene.cycles.volume_bounces = 0
scene.cycles.sample_clamp_indirect = 12.0
scene.cycles.sample_clamp_direct = 0.0
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
try:
    scene.cycles.use_light_tree = True
except Exception:
    pass

scene.render.resolution_x = 1500
scene.render.resolution_y = 2000
scene.render.resolution_percentage = 100
scene.render.pixel_aspect_x = 1.0
scene.render.pixel_aspect_y = 1.0
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.image_settings.compression = 25
scene.render.use_file_extension = True
scene.render.filepath = "//renders/hero.png"

scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.45
scene.view_settings.gamma = 1.0
scene.display_settings.display_device = "sRGB"

# Blender 5.x compositor lives in a node group referenced by the scene.
comp = bpy.data.node_groups.new("Luminous_Santa_Compositor_FogGlow", "CompositorNodeTree")
comp.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
rl = comp.nodes.new("CompositorNodeRLayers")
rl.scene = scene
rl.location = (-460, 80)

glare = comp.nodes.new("CompositorNodeGlare")
glare.name = "Fog_Glow_Halation"
glare.label = "Fog Glow · LED halation"
glare.location = (-140, 80)
glare.inputs["Type"].default_value = "Fog Glow"
glare.inputs["Quality"].default_value = "High"
glare.inputs["Threshold"].default_value = 0.72
glare.inputs["Smoothness"].default_value = 0.50
glare.inputs["Strength"].default_value = 0.86
glare.inputs["Saturation"].default_value = 1.10
glare.inputs["Tint"].default_value = (1.0, 1.0, 1.0, 1.0)
glare.inputs["Size"].default_value = 0.74

# A very light second fog pass widens the soft outer halation without blowing the core.
glare2 = comp.nodes.new("CompositorNodeGlare")
glare2.name = "Fog_Glow_Wide_Haze"
glare2.label = "Fog Glow · wide soft halo"
glare2.location = (160, 80)
glare2.inputs["Type"].default_value = "Fog Glow"
glare2.inputs["Quality"].default_value = "High"
glare2.inputs["Threshold"].default_value = 1.2
glare2.inputs["Smoothness"].default_value = 0.60
glare2.inputs["Strength"].default_value = 0.28
glare2.inputs["Saturation"].default_value = 1.05
glare2.inputs["Size"].default_value = 0.90

gout = comp.nodes.new("NodeGroupOutput")
gout.location = (460, 80)
comp.links.new(rl.outputs["Image"], glare.inputs["Image"])
comp.links.new(glare.outputs["Image"], glare2.inputs["Image"])
comp.links.new(glare2.outputs["Image"], gout.inputs[0])
scene.compositing_node_group = comp
scene.render.use_compositing = True
scene.render.use_sequencer = False

# Small compositor -> viewer bridge note (blend file self-documentation)
txt = bpy.data.texts.new("ABOUT_LUMINOUS_SANTA")
txt.write(
    "LUMINOUS SANTA — life-size holiday photo-op figure\n"
    "Generated headlessly with Blender 5.3 / Cycles.\n\n"
    f"Prop height: {PROP_HEIGHT:.2f} m (plus 0.075 m platform) | positions in metres, Z up\n"
    f"Tinsel fibres: {TOTAL_FUZZ:,} | LEDs: {TOTAL_LEDS:,} "
    f"(red {n_led_red}, 7000K cool-white {n_led_cool}, 2800K warm-gold {n_led_gold})\n"
    "View transform: AgX | Look: AgX - Medium High Contrast | Exposure: +0.20\n"
    "Compositor: Fog Glow halation (two passes) -> Group Output\n"
    "Camera: 50 mm, f/2.0, eye level, focused on the face inside the hood.\n\n"
    "Collections: 01 Santa prop, 02 Person inside, 03 Platform, 04 Night street, 05 Lighting, 06 Camera.\n"
    "The central model gallery reads model.glb from the project root.\n"
)

# ===========================================================================
# EXPORT GLB
# ===========================================================================
def export_glb(path):
    bpy.ops.object.select_all(action="DESELECT")
    n_sel = 0
    for ob in bpy.data.objects:
        if ob.type == "MESH" and int(ob.get("glb_export", 0)) == 1:
            # internal hidden structural pieces were flagged above
            if ob.name.startswith("Armature_") or ob.name.startswith("Coat_Skirt_Lining") or ob.name.startswith("Hood_Inner_Lining"):
                continue
            ob.hide_set(False)
            ob.select_set(True)
            n_sel += 1
    bpy.context.view_layer.objects.active = bpy.data.objects.get("LUMINOUS_SANTA_PROP")
    print(f"[export] selecting {n_sel} meshes for GLB…")
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
        export_animations=False, export_cameras=False, export_lights=False,
        export_extras=True, export_yup=True, export_materials="EXPORT",
        export_texcoords=False, export_normals=True, export_tangents=False,
        export_morph=False, export_skins=False,
    )
    bpy.ops.object.select_all(action="DESELECT")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--no-export", action="store_true")
    ap.add_argument("--samples", type=int, default=None)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--output", type=str, default=None)
    ap.add_argument("--exposure", type=float, default=None)
    ap.add_argument("--fstop", type=float, default=None)
    ap.add_argument("--glare-strength", type=float, default=None)
    return ap.parse_args(argv)


args = parse_args()
blend_path = PROJECT / "scene.blend"
glb_path = PROJECT / "model.glb"

# Save final scene configuration before any preview-only overrides.
bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
print(f"[save] {blend_path}")

if not args.no_export:
    try:
        export_glb(glb_path)
        print(f"[export] {glb_path} ({glb_path.stat().st_size / 1e6:.1f} MB)")
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("[warn] GLB export failed:", e)

if not args.no_render:
    # Preview overrides happen after saving the .blend so the saved file keeps hero settings.
    if args.preview:
        scene.render.resolution_x = args.width or 640
        scene.render.resolution_y = args.height or 854
        scene.cycles.samples = args.samples or 28
        out_path = Path(args.output) if args.output else RENDER_DIR / "preview.png"
    else:
        if args.width:
            scene.render.resolution_x = args.width
        if args.height:
            scene.render.resolution_y = args.height
        if args.samples:
            scene.cycles.samples = args.samples
        out_path = Path(args.output) if args.output else RENDER_DIR / "hero.png"
    if args.exposure is not None:
        scene.view_settings.exposure = args.exposure
    if args.fstop is not None:
        cam_data.dof.aperture_fstop = args.fstop
    if args.glare_strength is not None:
        glare.inputs["Strength"].default_value = args.glare_strength
        glare2.inputs["Strength"].default_value = args.glare_strength * 0.34
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_path)
    print(f"[render] {scene.render.resolution_x}x{scene.render.resolution_y}, {scene.cycles.samples} samples -> {out_path}")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"[render] done in {time.time() - t0:.1f}s")
print(f"[done] total {time.time() - T0:.1f}s")
