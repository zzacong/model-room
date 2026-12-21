"""Build Eroded Canyon: a procedural 200 m x 200 m badlands canyon with a falling river.

Run: Blender -b --factory-startup --python scripts/build_eroded_canyon.py

Everything is generated from code and seeded by canyon_common.SEED:
  * Canyon_Terrain   - 512 x 512 vertex height field (522,242 tris), layered noise
                       uplands normalised to a 40.0 m peak, a stepped canyon and a
                       6.3-8.8 m wide river channel whose bed falls monotonically
                       from the north edge (y = +100) to the south edge (y = -100).
  * Canyon_Skirt     - cut-face walls and underside of the block down to z = 0.
  * River_Water      - flat-cross-section water ribbon following the channel.
  * River_Centerline - 201-station guide polyline (never rendered or exported).
  * Materials        - procedural slope/altitude blend of rock, grass and sediment,
                       procedural flowing water, cut-face strata, diagnostic slope
                       material, studio floor.
  * Studio           - sky world, warm raking key sun, cool fill, floor, four cameras.
"""
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import canyon_common as C  # noqa: E402

COS_28 = math.cos(math.radians(28.0))
COS_40 = math.cos(math.radians(40.0))
COS_35 = math.cos(math.radians(35.0))
COS_20 = math.cos(math.radians(20.0))

# Hero camera (portrait 4:5): elevated corner-on three-quarter view from the
# south-east, looking north-west across the block so the whole river course is
# visible.  Framed so the block fills 88% of the frame width (6% side margins,
# 19% top/bottom) with its centre on the frame centre.
HERO_PIVOT = Vector((0.0, 0.0, 8.0))
HERO_AIM = Vector((8.86, -8.00, 5.45))
HERO_AZIMUTH_DEG = 46.0   # measured from due south toward east
HERO_ELEVATION_DEG = 55.0
HERO_DISTANCE = 450.84
HERO_LENS = 38.0


def hero_location():
    a = math.radians(HERO_AZIMUTH_DEG)
    e = math.radians(HERO_ELEVATION_DEG)
    return HERO_PIVOT + HERO_DISTANCE * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


HERO_LOC = hero_location()
HERO_TARGET = HERO_AIM
# Detail camera: elevated three-quarter close-up across a sunlit river bend
# (camera above the west bank near station s=0.84, aimed at the channel at s=0.72).
DETAIL_LENS = 38.0


def _detail_station(s, lateral, up):
    x, y, _tx, _ty, nx, ny = C.river_frame(s)
    return Vector((float(x) + float(nx) * lateral, float(y) + float(ny) * lateral, float(C.river_water(s)) + up))


DETAIL_LOC = _detail_station(0.84, -20.0, 26.0)
DETAIL_TARGET = _detail_station(0.72, 2.0, 5.0)

GLB_WEB_BAKED_NOTE = "Canyon_Ground_Baked"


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


# ---------------------------------------------------------------------------
# Material node helpers
# ---------------------------------------------------------------------------
def _rgba(col):
    if isinstance(col, str):
        r, g, b = C.hex_lin(C.PALETTE.get(col, col))
        return (r, g, b, 1.0)
    if len(col) == 3:
        return (col[0], col[1], col[2], 1.0)
    return tuple(col)


def _node(nt, typ, name, loc, **props):
    n = nt.nodes.new(typ)
    n.name = name
    n.label = name
    n.location = loc
    for key, value in props.items():
        setattr(n, key, value)
    return n


def _set_ramp(node, stops, interp="LINEAR"):
    cr = node.color_ramp
    cr.interpolation = interp
    els = cr.elements
    while len(els) > 1:
        els.remove(els[-1])
    els[0].position = float(stops[0][0])
    els[0].color = _rgba(stops[0][1])
    for pos, col in stops[1:]:
        el = els.new(float(pos))
        el.color = _rgba(col)


def _math(nt, name, op, loc, a=None, b=None, c=None):
    n = _node(nt, "ShaderNodeMath", name, loc, operation=op)
    for idx, val in enumerate((a, b, c)):
        if val is None:
            continue
        if isinstance(val, (int, float)):
            n.inputs[idx].default_value = float(val)
        else:
            nt.links.new(val, n.inputs[idx])
    return n


def _maprange(nt, name, loc, value, fmin, fmax, tmin, tmax, clamp=True):
    n = _node(nt, "ShaderNodeMapRange", name, loc, clamp=clamp)
    n.inputs["From Min"].default_value = float(fmin)
    n.inputs["From Max"].default_value = float(fmax)
    n.inputs["To Min"].default_value = float(tmin)
    n.inputs["To Max"].default_value = float(tmax)
    nt.links.new(value, n.inputs["Value"])
    return n


def _noise(nt, name, loc, vector, scale, detail=3.0, roughness=0.5, distortion=0.0):
    n = _node(nt, "ShaderNodeTexNoise", name, loc)
    n.noise_dimensions = "3D"
    n.inputs["Scale"].default_value = float(scale)
    n.inputs["Detail"].default_value = float(detail)
    n.inputs["Roughness"].default_value = float(roughness)
    n.inputs["Distortion"].default_value = float(distortion)
    nt.links.new(vector, n.inputs["Vector"])
    return n


def _mix_color(nt, name, loc, fac, a, b, blend="MIX"):
    """ShaderNodeMix in RGBA mode: inputs Factor_Float(0), A_Color(6), B_Color(7); output Result_Color(2)."""
    n = _node(nt, "ShaderNodeMix", name, loc, data_type="RGBA", blend_type=blend, clamp_factor=True)
    for sock, val in ((n.inputs[0], fac), (n.inputs[6], a), (n.inputs[7], b)):
        if isinstance(val, (int, float)):
            sock.default_value = float(val)
        elif isinstance(val, (str, tuple, list)):
            sock.default_value = _rgba(val)
        else:
            nt.links.new(val, sock)
    return n


def _finish(nt, bsdf, out_name="Material_Output", loc=(1500, 200)):
    out = _node(nt, "ShaderNodeOutputMaterial", out_name, loc)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return out


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
def make_terrain_material():
    """Procedural ground: grass on gentle slopes, strata rock on steep slopes and
    sediment on low gentle ground near the river.  Driven by Geometry Normal and
    Position (altitude and local height above the river water level)."""
    mat = bpy.data.materials.new(C.MAT_TERRAIN)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    P = C.PALETTE

    geo = _node(nt, "ShaderNodeNewGeometry", "Geometry", (-1500, 200))
    nrm = _node(nt, "ShaderNodeSeparateXYZ", "Normal_XYZ", (-1240, 420))
    nt.links.new(geo.outputs["Normal"], nrm.inputs["Vector"])
    pos = _node(nt, "ShaderNodeSeparateXYZ", "Position_XYZ", (-1240, 120))
    nt.links.new(geo.outputs["Position"], pos.inputs["Vector"])

    # ---- slope: gentle factor (1 flat, 0 steeper than 40 deg), noise-broken edge
    n_slope = _noise(nt, "Noise_SlopeBreak", (-1000, 620), geo.outputs["Position"], 0.45, 2.0, 0.5, 0.15)
    slope_break = _maprange(nt, "Slope_BreakRange", (-780, 620), n_slope.outputs[0], 0.0, 1.0, -0.055, 0.065)
    z_warp = _math(nt, "Slope_Z", "ADD", (-560, 540), nrm.outputs["Z"], slope_break.outputs[0])
    gentle = _maprange(nt, "Slope_Gentle", (-350, 540), z_warp.outputs[0], COS_40, COS_28, 0.0, 1.0)
    steep = _math(nt, "Steepness", "SUBTRACT", (-130, 540), 1.0, gentle.outputs[0])
    # bare-rock outcrops break through gentle ground in noisy patches
    n_out = _noise(nt, "Noise_RockOutcrop", (-780, 780), geo.outputs["Position"], 0.17, 5.0, 0.62, 0.3)
    outcrop = _maprange(nt, "Outcrop_Range", (-560, 780), n_out.outputs[0], 0.58, 0.76, 0.0, 0.80)
    rock_fac = _math(nt, "Rock_Factor", "MAXIMUM", (100, 660), steep.outputs[0], outcrop.outputs[0])

    # ---- rock: altitude strata (warped by noise) + rock mottling
    n_strata = _noise(nt, "Noise_StrataWarp", (-1100, 220), geo.outputs["Position"], 0.055, 3.0, 0.5, 0.25)
    warp = _maprange(nt, "Strata_WarpRange", (-880, 220), n_strata.outputs[0], 0.0, 1.0, -2.8, 2.8)
    z_s = _math(nt, "Strata_Z", "ADD", (-660, 220), pos.outputs["Z"], warp.outputs[0])
    c_s = _maprange(nt, "Strata_Coord", (-450, 220), z_s.outputs[0], 2.0, 42.0, 0.0, 1.0)
    ramp_s = _node(nt, "ShaderNodeValToRGB", "Strata_Ramp", (-240, 220))
    _set_ramp(ramp_s, [
        (0.00, P["Rock_Base"]), (0.11, P["Rock_Base"]), (0.15, P["Rock_Terracotta"]), (0.26, P["Rock_Terracotta"]),
        (0.30, P["Rock_Sienna"]), (0.39, P["Rock_Sienna"]), (0.44, P["Rock_Ochre"]), (0.55, P["Rock_Ochre"]),
        (0.60, P["Rock_Buff"]), (0.68, P["Rock_Buff"]), (0.72, P["Rock_Cap"]), (0.83, P["Rock_Cap"]),
        (0.88, P["Rock_PaleCap"]), (1.00, P["Rock_PaleCap"]),
    ])
    nt.links.new(c_s.outputs[0], ramp_s.inputs[0])
    # thin sediment laminations: sine bands in (warped) altitude, overlaid on the strata
    lam_ang = _math(nt, "Lamination_Phase", "MULTIPLY", (-450, 440), z_s.outputs[0], 5.6)
    lam_sin = _math(nt, "Lamination_Sine", "SINE", (-250, 440), lam_ang.outputs[0])
    lam_01 = _maprange(nt, "Lamination_Range", (-50, 440), lam_sin.outputs[0], -1.0, 1.0, 0.0, 1.0)
    ramp_lam = _node(nt, "ShaderNodeValToRGB", "Lamination_Ramp", (150, 440))
    _set_ramp(ramp_lam, [(0.0, "#6E5443"), (0.42, "#C7B094"), (0.58, "#DFCCB1"), (1.0, "#87684F")])
    nt.links.new(lam_01.outputs[0], ramp_lam.inputs[0])
    strata_lam = _mix_color(nt, "Strata_Laminated", (-110, 260), 0.24, ramp_s.outputs[0], ramp_lam.outputs[0], "OVERLAY")
    n_rock = _noise(nt, "Noise_RockMottle", (-880, 40), geo.outputs["Position"], 0.5, 5.0, 0.6, 0.2)
    ramp_rm = _node(nt, "ShaderNodeValToRGB", "Rock_MottleRamp", (-640, 40))
    _set_ramp(ramp_rm, [(0.0, "#5A4338"), (0.5, "#A28C77"), (1.0, "#EFE2CD")])
    nt.links.new(n_rock.outputs[0], ramp_rm.inputs[0])
    rock = _mix_color(nt, "Rock_Shaded", (80, 160), 0.55, strata_lam.outputs[2], ramp_rm.outputs[0], "SOFT_LIGHT")

    # ---- grass: altitude + patch noise select a four-stop green ramp, mottled
    n_gp = _noise(nt, "Noise_GrassPatch", (-1100, -300), geo.outputs["Position"], 0.05, 3.0, 0.5, 0.3)
    g_alt = _maprange(nt, "Grass_Altitude", (-880, -300), pos.outputs["Z"], 6.0, 40.0, 0.0, 1.0)
    g_a = _math(nt, "Grass_AltWeight", "MULTIPLY", (-660, -300), g_alt.outputs[0], 0.68)
    g_p = _math(nt, "Grass_PatchWeight", "MULTIPLY", (-660, -440), n_gp.outputs[0], 0.42)
    g_sum = _math(nt, "Grass_CoordSum", "ADD", (-450, -360), g_a.outputs[0], g_p.outputs[0])
    g_c = _maprange(nt, "Grass_Coord", (-240, -360), g_sum.outputs[0], 0.0, 1.0, 0.0, 1.0)
    ramp_g = _node(nt, "ShaderNodeValToRGB", "Grass_Ramp", (-30, -360))
    _set_ramp(ramp_g, [(0.0, P["Grass_Deep"]), (0.30, P["Grass_Meadow"]), (0.60, P["Grass_Olive"]),
                       (0.86, P["Grass_Dry"]), (1.0, P["Grass_Straw"])])
    nt.links.new(g_c.outputs[0], ramp_g.inputs[0])
    n_gm = _noise(nt, "Noise_GrassMottle", (-660, -640), geo.outputs["Position"], 1.25, 5.0, 0.6, 0.15)
    ramp_gm = _node(nt, "ShaderNodeValToRGB", "Grass_MottleRamp", (-450, -640))
    _set_ramp(ramp_gm, [(0.0, "#2F3B26"), (0.5, "#7E8A55"), (1.0, "#DDD29A")])
    nt.links.new(n_gm.outputs[0], ramp_gm.inputs[0])
    grass_m = _mix_color(nt, "Grass_Shaded", (260, -330), 0.5, ramp_g.outputs[0], ramp_gm.outputs[0], "SOFT_LIGHT")
    # sparse soil / bare earth shows through the sward in patches
    n_gb = _noise(nt, "Noise_GrassBare", (-660, -880), geo.outputs["Position"], 0.085, 4.0, 0.6, 0.4)
    bare = _maprange(nt, "Grass_BareRange", (-450, -880), n_gb.outputs[0], 0.44, 0.72, 0.0, 0.62)
    grass = _mix_color(nt, "Grass_SoilPatch", (480, -330), bare.outputs[0], grass_m.outputs[2], P["Grass_Soil"], "MIX")

    # ---- sediment: height above the local river water level (from Position.Y, Z)
    #      selects wet gravel -> pale sand on gentle ground, with patch noise
    s0 = _math(nt, "Water_S", "MULTIPLY_ADD", (-1100, -900), pos.outputs["Y"], -0.005, 0.5)
    s0c = _math(nt, "Water_OneMinusS", "SUBTRACT", (-900, -980), 1.0, s0.outputs[0])
    s0p = _math(nt, "Water_SParity", "MULTIPLY", (-700, -900), s0.outputs[0], s0c.outputs[0])
    b0 = _math(nt, "Water_BedLinear", "MULTIPLY_ADD", (-500, -840), s0.outputs[0], -8.8, 14.0)
    b1 = _math(nt, "Water_Bed", "MULTIPLY_ADD", (-300, -840), s0p.outputs[0], -0.9, b0.outputs[0])
    ang = _math(nt, "Water_Phase", "MULTIPLY_ADD", (-300, -980), s0.outputs[0], 13.8230076758, 0.7)  # 2*pi * 2.2, matches river_flow_depth
    sn = _math(nt, "Water_Sin", "SINE", (-100, -980), ang.outputs[0])
    dep = _math(nt, "Water_FlowDepth", "MULTIPLY_ADD", (80, -980), sn.outputs[0], 0.30, 1.25)
    lev = _math(nt, "Water_Level", "ADD", (260, -900), b1.outputs[0], dep.outputs[0])
    hab = _math(nt, "Height_Above_Water", "SUBTRACT", (450, -900), pos.outputs["Z"], lev.outputs[0])
    sed_alt = _maprange(nt, "Sed_AltitudeBand", (650, -820), hab.outputs[0], 0.20, 1.85, 1.0, 0.0)
    sed_gentle = _maprange(nt, "Sed_GentleBand", (650, -640), steep.outputs[0], 0.15, 0.65, 1.0, 0.0)
    n_sp = _noise(nt, "Noise_SedPatch", (450, -1100), geo.outputs["Position"], 0.28, 3.0, 0.5, 0.15)
    sed_patch = _maprange(nt, "Sed_PatchRange", (650, -1080), n_sp.outputs[0], 0.32, 0.68, 0.35, 1.0)
    sed_w1 = _math(nt, "Sed_Weight_AltGentle", "MULTIPLY", (880, -760), sed_alt.outputs[0], sed_gentle.outputs[0])
    sed_w = _math(nt, "Sed_Weight", "MULTIPLY", (1060, -760), sed_w1.outputs[0], sed_patch.outputs[0])
    sed_c0 = _maprange(nt, "Sed_HeightCoord", (880, -980), hab.outputs[0], -0.1, 2.2, 0.0, 1.0)
    n_sn = _noise(nt, "Noise_SedGrain", (650, -1320), geo.outputs["Position"], 1.1, 3.0, 0.5, 0.1)
    sed_nr = _maprange(nt, "Sed_GrainRange", (880, -1300), n_sn.outputs[0], 0.0, 1.0, -0.22, 0.22)
    sed_cs = _math(nt, "Sed_CoordSum", "ADD", (1080, -1080), sed_c0.outputs[0], sed_nr.outputs[0])
    sed_c = _maprange(nt, "Sed_Coord", (1280, -1080), sed_cs.outputs[0], 0.0, 1.0, 0.0, 1.0)
    ramp_sd = _node(nt, "ShaderNodeValToRGB", "Sediment_Ramp", (1480, -1080))
    _set_ramp(ramp_sd, [(0.0, P["Sed_Wet"]), (0.28, P["Sed_Gravel"]), (0.62, P["Sed_Sand"]), (1.0, P["Sed_PaleSand"])])
    nt.links.new(sed_c.outputs[0], ramp_sd.inputs[0])
    ramp_sm = _node(nt, "ShaderNodeValToRGB", "Sediment_MottleRamp", (1280, -1380))
    _set_ramp(ramp_sm, [(0.0, "#4E4338"), (0.5, "#9C8C78"), (1.0, "#EDE0C8")])
    nt.links.new(n_sn.outputs[0], ramp_sm.inputs[0])
    sed = _mix_color(nt, "Sediment_Shaded", (1700, -1130), 0.45, ramp_sd.outputs[0], ramp_sm.outputs[0], "SOFT_LIGHT")

    # ---- blends: grass -> rock by steepness, then sediment over low gentle ground
    mix_gr = _mix_color(nt, "Mix_Grass_Rock", (700, 180), rock_fac.outputs[0], grass.outputs[2], rock.outputs[2])
    blend = _mix_color(nt, "Color_Blend", (940, 180), sed_w.outputs[0], mix_gr.outputs[2], sed.outputs[2])
    # fine grain and a second coarser detail layer: overlays keep every layer
    # from reading as flat or plastic in close-ups
    n_grain = _noise(nt, "Noise_Grain", (700, -600), geo.outputs["Position"], 2.6, 5.0, 0.62, 0.25)
    ramp_gr = _node(nt, "ShaderNodeValToRGB", "Grain_Ramp", (940, -600))
    _set_ramp(ramp_gr, [(0.0, "#3E3A32"), (0.5, "#979181"), (1.0, "#F4EEDF")])
    nt.links.new(n_grain.outputs[0], ramp_gr.inputs[0])
    grain = _mix_color(nt, "Mix_Grain", (1220, 180), 0.72, blend.outputs[2], ramp_gr.outputs[0], "OVERLAY")
    n_detail = _noise(nt, "Noise_Detail", (940, -860), geo.outputs["Position"], 0.55, 6.0, 0.60, 0.3)
    ramp_dt = _node(nt, "ShaderNodeValToRGB", "Detail_Ramp", (1160, -860))
    _set_ramp(ramp_dt, [(0.0, "#5A5249"), (0.5, "#A69C8C"), (1.0, "#E9DFCB")])
    nt.links.new(n_detail.outputs[0], ramp_dt.inputs[0])
    final = _mix_color(nt, "Color_Final", (1480, 180), 0.48, grain.outputs[2], ramp_dt.outputs[0], "OVERLAY")

    rough_gr = _maprange(nt, "Rough_GrassRock", (560, -60), rock_fac.outputs[0], 0.0, 1.0, 0.88, 0.76)
    rough_n = _node(nt, "ShaderNodeMix", "Roughness_Final", (800, -60), data_type="FLOAT", clamp_factor=True)
    nt.links.new(sed_w.outputs[0], rough_n.inputs[0])
    nt.links.new(rough_gr.outputs[0], rough_n.inputs[2])
    rough_n.inputs[3].default_value = 0.82

    n_bump = _noise(nt, "Noise_Bump", (560, -320), geo.outputs["Position"], 2.8, 6.0, 0.64, 0.3)
    bump = _node(nt, "ShaderNodeBump", "Bump_MicroRelief", (800, -320))
    bump.inputs["Strength"].default_value = 0.5
    bump.inputs["Distance"].default_value = 0.11
    nt.links.new(n_bump.outputs[0], bump.inputs["Height"])

    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (1740, 180))
    bsdf.inputs["Specular IOR Level"].default_value = 0.4
    nt.links.new(final.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(rough_n.outputs[0], bsdf.inputs["Roughness"])
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    _finish(nt, bsdf, "Material_Output", (2020, 180))
    return mat


def make_water_material():
    mat = bpy.data.materials.new(C.MAT_WATER)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    P = C.PALETTE
    uv = _node(nt, "ShaderNodeTexCoord", "UV_Coordinates", (-1100, 120))
    mp = _node(nt, "ShaderNodeMapping", "Flow_Mapping", (-900, 120))
    mp.inputs["Scale"].default_value = (2.6, 16.0, 1.0)
    nt.links.new(uv.outputs["UV"], mp.inputs["Vector"])
    n_flow = _noise(nt, "Noise_FlowColor", (-680, 240), mp.outputs[0], 1.0, 3.0, 0.55, 0.35)
    f_c = _maprange(nt, "Flow_ColorRange", (-460, 240), n_flow.outputs[0], 0.30, 0.72, 0.0, 1.0)
    ramp = _node(nt, "ShaderNodeValToRGB", "Water_Ramp", (-250, 240))
    _set_ramp(ramp, [(0.0, P["Water_Deep"]), (0.38, P["Water_Mid"]), (0.74, P["Water_Light"]), (1.0, P["Water_Foam"])])
    nt.links.new(f_c.outputs[0], ramp.inputs[0])
    n_rip = _noise(nt, "Noise_Ripples", (-680, -100), mp.outputs[0], 2.6, 2.5, 0.5, 0.6)
    bump = _node(nt, "ShaderNodeBump", "Water_RippleBump", (-460, -100))
    bump.inputs["Strength"].default_value = 0.45
    bump.inputs["Distance"].default_value = 0.10
    nt.links.new(n_rip.outputs[0], bump.inputs["Height"])
    rough = _maprange(nt, "Water_Roughness", (-460, 20), n_flow.outputs[0], 0.30, 0.75, 0.04, 0.20)
    # shallower, lighter water toward the banks (UV.x is 0..1 across the ribbon)
    uv_split = _node(nt, "ShaderNodeSeparateXYZ", "UV_Split", (-1100, -360))
    nt.links.new(uv.outputs["UV"], uv_split.inputs["Vector"])
    edge_signed = _math(nt, "Edge_Signed", "MULTIPLY_ADD", (-900, -360), uv_split.outputs["X"], 2.0, -1.0)
    edge_abs = _math(nt, "Edge_Abs", "ABSOLUTE", (-700, -360), edge_signed.outputs[0])
    edge_shallow = _maprange(nt, "Edge_Shallow", (-500, -360), edge_abs.outputs[0], 0.52, 1.0, 0.0, 1.0)
    shallow_fac = _math(nt, "Shallow_Factor", "MULTIPLY", (-280, -360), edge_shallow.outputs[0], 0.62)
    water_col = _mix_color(nt, "Water_Color", (-40, 180), shallow_fac.outputs[0], ramp.outputs[0], "#8FCFC9", "MIX")
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Water_BSDF", (200, 180))
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.65
    bsdf.inputs["Coat Weight"].default_value = 0.35
    bsdf.inputs["Coat Roughness"].default_value = 0.03
    bsdf.inputs["Emission Strength"].default_value = 0.07
    nt.links.new(water_col.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(water_col.outputs[2], bsdf.inputs["Emission Color"])
    nt.links.new(rough.outputs[0], bsdf.inputs["Roughness"])
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    _finish(nt, bsdf, "Material_Output", (520, 180))
    return mat


SKIRT_RAMP_STOPS = [
    (0.000, "#47342C"), (0.090, "#47342C"), (0.130, "#74503E"), (0.210, "#74503E"),
    (0.250, "#634639"), (0.330, "#634639"), (0.370, "#8A6247"), (0.450, "#8A6247"),
    (0.490, "#9B8065"), (0.560, "#9B8065"), (0.600, "#47342C"), (0.680, "#47342C"),
    (0.720, "#74503E"), (0.800, "#74503E"), (0.840, "#695F56"), (0.920, "#695F56"),
    (0.950, "#8A6247"), (1.000, "#8A6247"),
]


def make_skirt_material():
    """Procedural strata for the cut faces of the block (renders)."""
    mat = bpy.data.materials.new(C.MAT_SKIRT)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = _node(nt, "ShaderNodeNewGeometry", "Geometry", (-1000, 100))
    pos = _node(nt, "ShaderNodeSeparateXYZ", "Position_XYZ", (-780, 180))
    nt.links.new(geo.outputs["Position"], pos.inputs["Vector"])
    n_w = _noise(nt, "Noise_StrataWarp", (-780, -60), geo.outputs["Position"], 0.05, 2.0, 0.5, 0.2)
    warp = _maprange(nt, "Strata_WarpRange", (-560, -60), n_w.outputs[0], 0.0, 1.0, -2.4, 2.4)
    zs = _math(nt, "Strata_Z", "ADD", (-360, 100), pos.outputs["Z"], warp.outputs[0])
    coord = _maprange(nt, "Strata_Coord", (-160, 100), zs.outputs[0], 0.0, 42.0, 0.0, 1.0)
    ramp = _node(nt, "ShaderNodeValToRGB", "Strata_Ramp", (40, 140))
    _set_ramp(ramp, SKIRT_RAMP_STOPS)
    nt.links.new(coord.outputs[0], ramp.inputs[0])
    n_m = _noise(nt, "Noise_Mottle", (-360, -220), geo.outputs["Position"], 0.6, 4.0, 0.55, 0.2)
    r_m = _node(nt, "ShaderNodeValToRGB", "Mottle_Ramp", (-160, -220))
    _set_ramp(r_m, [(0.0, "#3A2A23"), (0.5, "#9A8471"), (1.0, "#F1E5D0")])
    nt.links.new(n_m.outputs[0], r_m.inputs[0])
    shaded = _mix_color(nt, "Strata_Shaded", (280, 120), 0.5, ramp.outputs[0], r_m.outputs[0], "SOFT_LIGHT")
    dark = _maprange(nt, "Base_Darken", (280, -120), pos.outputs["Z"], 0.0, 16.0, 0.62, 1.0)
    final = _mix_color(nt, "Strata_Final", (520, 120), 1.0, shaded.outputs[2], dark.outputs[0], "MULTIPLY")
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (780, 120))
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    nt.links.new(final.outputs[2], bsdf.inputs["Base Color"])
    _finish(nt, bsdf, "Material_Output", (1060, 120))
    return mat


def make_skirt_web_material():
    """Image-free vertex-colour twin used for the GLB cut faces."""
    mat = bpy.data.materials.new(C.MAT_SKIRT_WEB)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    attr = _node(nt, "ShaderNodeVertexColor", "Vertex_Col", (-300, 100))
    attr.layer_name = "Col"
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (0, 100))
    bsdf.inputs["Roughness"].default_value = 0.86
    nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    _finish(nt, bsdf, "Material_Output", (320, 100))
    mat.use_backface_culling = True
    mat.use_fake_user = True
    return mat


def make_studio_floor_material():
    """Matte slate studio floor with a soft radial pool of light around the block."""
    mat = bpy.data.materials.new("Studio_Floor_Matte")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tc = _node(nt, "ShaderNodeTexCoord", "Floor_Object", (-820, 40))
    length = _node(nt, "ShaderNodeVectorMath", "Floor_Radius", (-620, 40), operation="LENGTH")
    nt.links.new(tc.outputs["Object"], length.inputs[0])
    rad = _maprange(nt, "Floor_PoolRange", (-420, 40), length.outputs["Value"], 60.0, 620.0, 0.0, 1.0)
    ramp = _node(nt, "ShaderNodeValToRGB", "Floor_PoolRamp", (-200, 40))
    _set_ramp(ramp, [(0.0, "#2A3644"), (0.30, "#1F2A37"), (0.62, "#141C27"), (1.0, "#0A0F16")])
    nt.links.new(rad.outputs[0], ramp.inputs[0])
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (120, 40))
    bsdf.inputs["Roughness"].default_value = 0.68
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    nt.links.new(ramp.outputs[0], bsdf.inputs["Base Color"])
    _finish(nt, bsdf, "Material_Output", (420, 40))
    return mat


def make_slope_diagnostic_material():
    """Unlit slope-class map: orange > 35 deg, amber 20-35 deg, green < 20 deg."""
    mat = bpy.data.materials.new(C.MAT_SLOPE)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = _node(nt, "ShaderNodeNewGeometry", "Geometry", (-700, 60))
    nrm = _node(nt, "ShaderNodeSeparateXYZ", "Normal_XYZ", (-480, 60))
    nt.links.new(geo.outputs["Normal"], nrm.inputs["Vector"])
    ramp = _node(nt, "ShaderNodeValToRGB", "Slope_Class_Ramp", (-240, 60))
    # Constant interpolation: each stop's colour holds until the next stop's
    # normal.z, so slopes > 35 deg (normal.z < cos 35) read orange, 20-35 amber, < 20 green.
    _set_ramp(ramp, [
        (0.0, C.SLOPE_DIAGNOSTIC["Steep_gt35"]),
        (COS_35, C.SLOPE_DIAGNOSTIC["Moderate_20_35"]),
        (COS_20, C.SLOPE_DIAGNOSTIC["Gentle_lt20"]),
    ], interp="CONSTANT")
    nt.links.new(nrm.outputs["Z"], ramp.inputs[0])
    em = _node(nt, "ShaderNodeEmission", "Slope_Emission", (80, 60))
    nt.links.new(ramp.outputs[0], em.inputs["Color"])
    out = _node(nt, "ShaderNodeOutputMaterial", "Material_Output", (320, 60))
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    mat.use_fake_user = True
    return mat


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def _new_mesh_object(name, mesh, coll):
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return obj


def build_terrain(fields, coll, material):
    xs, ys, Z = fields["xs"], fields["ys"], fields["Z"]
    n = xs.size
    ni = n - 1
    cells = ni * ni
    X, Y = np.meshgrid(xs, ys)
    me = bpy.data.meshes.new(C.OBJ_TERRAIN)
    me.vertices.add(n * n)
    co = np.empty(n * n * 3, dtype=np.float32)
    co[0::3] = X.ravel()
    co[1::3] = Y.ravel()
    co[2::3] = Z.ravel()
    me.vertices.foreach_set("co", co)
    jj, ii = np.meshgrid(np.arange(ni), np.arange(ni), indexing="xy")
    v00 = (jj * n + ii).ravel()
    loops = np.empty(cells * 4, dtype=np.int32)
    loops[0::4] = v00
    loops[1::4] = v00 + 1
    loops[2::4] = v00 + n + 1
    loops[3::4] = v00 + n
    me.loops.add(cells * 4)
    me.loops.foreach_set("vertex_index", loops)
    me.polygons.add(cells)
    me.polygons.foreach_set("loop_start", np.arange(0, cells * 4, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(cells, dtype=bool))
    uv = me.uv_layers.new(name="UVMap")
    uv_xy = np.stack([(X.ravel() + C.HALF) / C.TILE_SIZE, (Y.ravel() + C.HALF) / C.TILE_SIZE], axis=1).astype(np.float32)
    uv.data.foreach_set("uv", uv_xy[loops].ravel())
    me.update()
    me.materials.append(material)
    obj = _new_mesh_object(C.OBJ_TERRAIN, me, coll)
    obj["seed"] = C.SEED
    obj["grid"] = C.GRID
    obj["tile_size_m"] = C.TILE_SIZE
    obj["target_max_elevation_m"] = C.TARGET_MAX
    obj["river_stations"] = C.STATIONS
    return obj


def build_skirt(fields, coll, mat_cut, mat_web):
    data = C.build_skirt(fields["xs"], fields["ys"], fields["Z"])
    verts = data["verts"]
    quads = data["quads"]
    rows = data["rows"]
    P = data["perimeter"].size
    n_v = verts.shape[0]
    n_q = quads.shape[0]
    me = bpy.data.meshes.new(C.OBJ_SKIRT)
    me.vertices.add(n_v)
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    loops = np.empty(n_q * 4 + P, dtype=np.int32)
    loops[: n_q * 4] = quads.ravel()
    loops[n_q * 4:] = data["bottom_loop"]
    me.loops.add(loops.size)
    me.loops.foreach_set("vertex_index", loops)
    starts = np.empty(n_q + 1, dtype=np.int32)
    starts[:n_q] = np.arange(0, n_q * 4, 4, dtype=np.int32)
    starts[n_q] = n_q * 4
    me.polygons.add(n_q + 1)
    me.polygons.foreach_set("loop_start", starts)
    me.update(calc_edges=True)
    smooth = np.zeros(n_q + 1, dtype=bool)
    smooth[:n_q] = True
    me.polygons.foreach_set("use_smooth", smooth)
    col = me.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
    cols = np.empty((loops.size, 4), dtype=np.float32)
    cols[: n_q * 4] = data["quad_cols"]
    cols[n_q * 4:] = data["bottom_col"]
    col.data.foreach_set("color", cols.ravel())
    me.update()
    me.materials.append(mat_cut)
    me.materials.append(mat_web)
    me.polygons.foreach_set("material_index", np.zeros(n_q + 1, dtype=np.int32))
    obj = _new_mesh_object(C.OBJ_SKIRT, me, coll)
    obj["skirt_rows"] = rows
    return obj


def build_water(coll, material):
    n = C.STATIONS
    cols = C.WATER_COLUMNS
    s = np.linspace(0.0, 1.0, n)
    cx, cy, tx, ty, nx, ny = C.river_frame(s)
    wl = C.river_water(s)
    rh = C.ribbon_half_width(s)
    arc = C.river_arc_length(s)
    frac = np.linspace(-1.0, 1.0, cols)
    px = cx[:, None] + frac[None, :] * rh[:, None] * nx[:, None]
    py = cy[:, None] + frac[None, :] * rh[:, None] * ny[:, None]
    # The perpendicular end rows lean past the tile edge; clamp them flush with
    # it so the ribbon neither overhangs the block nor floats beyond the mesh.
    px = np.clip(px, -C.HALF, C.HALF)
    py = np.clip(py, -C.HALF, C.HALF)
    pz = np.repeat(wl[:, None], cols, axis=1)
    verts = np.stack([px, py, pz], axis=-1).reshape(-1, 3)
    k = np.arange(n - 1)
    c = np.arange(cols - 1)
    kk, cc = np.meshgrid(k, c, indexing="ij")
    v0 = (kk * cols + cc).ravel()
    quads = np.stack([v0, v0 + cols, v0 + cols + 1, v0 + 1], axis=-1).astype(np.int32)
    me = bpy.data.meshes.new(C.OBJ_WATER)
    me.vertices.add(verts.shape[0])
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    me.loops.add(quads.size)
    me.loops.foreach_set("vertex_index", quads.ravel())
    me.polygons.add(quads.shape[0])
    me.polygons.foreach_set("loop_start", np.arange(0, quads.size, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(quads.shape[0], dtype=bool))
    uv = me.uv_layers.new(name="UVMap")
    uv_v = np.empty((n, cols, 2), dtype=np.float32)
    uv_v[:, :, 0] = np.linspace(0.0, 1.0, cols)[None, :]
    uv_v[:, :, 1] = (arc / arc[-1])[:, None]
    uv.data.foreach_set("uv", uv_v.reshape(-1, 2)[quads.ravel()].ravel())
    me.update()
    me.materials.append(material)
    obj = _new_mesh_object(C.OBJ_WATER, me, coll)
    obj["stations"] = n
    obj["columns"] = cols
    obj["water_start_m"] = float(wl[0])
    obj["water_end_m"] = float(wl[-1])
    return obj


def build_guide(coll):
    s = np.linspace(0.0, 1.0, C.STATIONS)
    px, py = C.river_x(s), C.river_y(s)
    pz = C.river_water(s)
    verts = np.stack([px, py, pz], axis=-1)
    edges = np.stack([np.arange(C.STATIONS - 1), np.arange(1, C.STATIONS)], axis=-1)
    me = bpy.data.meshes.new(C.OBJ_GUIDE)
    me.from_pydata([tuple(v) for v in verts], [tuple(e) for e in edges], [])
    me.update()
    obj = _new_mesh_object(C.OBJ_GUIDE, me, coll)
    obj.hide_render = True
    obj.display_type = "WIRE"
    obj["stations"] = C.STATIONS
    obj["note"] = "201 river stations; x,y of the centreline, z at the water surface. Guide only."
    mat = bpy.data.materials.new("Guide_Line_Mat")
    mat.diffuse_color = (0.95, 0.55, 0.12, 1.0)
    me.materials.append(mat)
    return obj


# ---------------------------------------------------------------------------
# Studio
# ---------------------------------------------------------------------------
def make_world():
    world = bpy.data.worlds.new("Canyon_Sky")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    tc = _node(nt, "ShaderNodeTexCoord", "Sky_Direction", (-800, 0))
    sep = _node(nt, "ShaderNodeSeparateXYZ", "Direction_XYZ", (-600, 0))
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    rng = _maprange(nt, "Sky_HorizonRange", (-400, 0), sep.outputs["Z"], -0.35, 0.55, 0.0, 1.0)
    ramp = _node(nt, "ShaderNodeValToRGB", "Sky_Ramp", (-180, 0))
    _set_ramp(ramp, [(0.00, "#0B0F16"), (0.20, "#121A26"), (0.32, "#263750"), (0.385, "#55627C"),
                     (0.425, "#B0806B"), (0.48, "#3B4D6A"), (0.64, "#1A2B44"), (1.00, "#0B1524")])
    nt.links.new(rng.outputs[0], ramp.inputs[0])
    bg = _node(nt, "ShaderNodeBackground", "Sky_Background", (80, 0))
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(ramp.outputs[0], bg.inputs["Color"])
    out = _node(nt, "ShaderNodeOutputWorld", "World_Output", (320, 0))
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    return world


def add_sun(coll, name, to_sun, energy, color, angle_deg, cast_shadow=True):
    data = bpy.data.lights.new(name, "SUN")
    data.energy = energy
    data.color = color
    data.angle = math.radians(angle_deg)
    data.use_shadow = cast_shadow
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    direction = -Vector(to_sun).normalized()
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    obj.location = Vector(to_sun).normalized() * 140.0 + Vector((0.0, 0.0, 12.0))
    return obj


def add_camera(coll, name, loc, target, lens, res_x, res_y, ortho_scale=None, exposure=0.0):
    cam = bpy.data.cameras.new(name)
    cam.sensor_fit = "AUTO"
    cam.sensor_width = 36.0
    if ortho_scale is not None:
        cam.type = "ORTHO"
        cam.ortho_scale = ortho_scale
    else:
        cam.lens = lens
    cam.clip_start = 0.5
    cam.clip_end = 4000.0
    obj = bpy.data.objects.new(name, cam)
    coll.objects.link(obj)
    obj.location = Vector(loc)
    if target is not None:
        obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    obj["res_x"] = res_x
    obj["res_y"] = res_y
    obj["exposure"] = float(exposure)
    return obj


def build_studio(scene):
    studio = bpy.data.collections.new(C.COLL_STUDIO)
    scene.collection.children.link(studio)
    # floor
    me = bpy.data.meshes.new("Studio_Floor")
    S = 7000.0
    me.from_pydata([(-S, -S, -0.04), (S, -S, -0.04), (S, S, -0.04), (-S, S, -0.04)], [], [(0, 1, 2, 3)])
    me.update()
    me.materials.append(make_studio_floor_material())
    _new_mesh_object("Studio_Floor", me, studio)

    # lights: warm raking key from the west-south-west, cool fill from the east, soft top
    add_sun(studio, "Light_Key_Sun", (-0.80, -0.32, 0.47), 8.0, (1.0, 0.89, 0.77), 1.8, True)
    add_sun(studio, "Light_Fill_Cool", (0.80, 0.18, 0.42), 1.0, (0.64, 0.78, 1.0), 25.0, False)
    add_sun(studio, "Light_Rim_North", (0.30, 0.86, 0.30), 0.7, (1.0, 0.84, 0.70), 12.0, False)

    scene.world = make_world()

    cam_hero = add_camera(studio, "Cam_Hero", HERO_LOC, HERO_TARGET, HERO_LENS, C.CAMERAS["Cam_Hero"]["res_x"], C.CAMERAS["Cam_Hero"]["res_y"], exposure=0.68)
    cam_top = add_camera(studio, "Cam_Top", (0.0, 0.0, 320.0), None, 50.0, C.CAMERAS["Cam_Top"]["res_x"], C.CAMERAS["Cam_Top"]["res_y"], ortho_scale=236.0, exposure=0.46)
    cam_top.rotation_euler = (0.0, 0.0, 0.0)
    add_camera(studio, "Cam_Detail", DETAIL_LOC, DETAIL_TARGET, DETAIL_LENS, C.CAMERAS["Cam_Detail"]["res_x"], C.CAMERAS["Cam_Detail"]["res_y"], exposure=0.46)
    cam_slope = add_camera(studio, "Cam_Slope", (0.0, 0.0, 320.0), None, 50.0, C.CAMERAS["Cam_Slope"]["res_x"], C.CAMERAS["Cam_Slope"]["res_y"], ortho_scale=236.0, exposure=0.0)
    cam_slope.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cam_hero
    return studio


def configure_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 128
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    cy.max_bounces = 6
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 2
    cy.transparent_max_bounces = 4
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = 0.68
    scene.view_settings.gamma = 1.0
    scene.render.resolution_x = C.CAMERAS["Cam_Hero"]["res_x"]
    scene.render.resolution_y = C.CAMERAS["Cam_Hero"]["res_y"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.filepath = "//renders/hero.png"


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "ErodedCanyon"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    canyon = bpy.data.collections.new(C.COLL_CANYON)
    scene.collection.children.link(canyon)
    guides = bpy.data.collections.new(C.COLL_GUIDES)
    scene.collection.children.link(guides)

    print("Sampling procedural terrain ...")
    fields = C.build_terrain_fields()
    print("  height %.4f .. %.4f m in %.1fs" % (float(fields["Z"].min()), float(fields["Z"].max()), time.time() - t0))

    mat_terrain = make_terrain_material()
    mat_water = make_water_material()
    mat_skirt = make_skirt_material()
    mat_skirt_web = make_skirt_web_material()
    make_slope_diagnostic_material()

    terrain = build_terrain(fields, canyon, mat_terrain)
    skirt = build_skirt(fields, canyon, mat_skirt, mat_skirt_web)
    water = build_water(canyon, mat_water)
    guide = build_guide(guides)
    build_studio(scene)
    configure_render(scene)

    for obj in bpy.data.objects:
        obj.select_set(False)
    terrain.select_set(True)
    bpy.context.view_layer.objects.active = terrain

    print("  terrain verts %d polys %d | skirt verts %d polys %d | water verts %d polys %d" % (
        len(terrain.data.vertices), len(terrain.data.polygons), len(skirt.data.vertices), len(skirt.data.polygons),
        len(water.data.vertices), len(water.data.polygons)))
    scene["seed"] = C.SEED
    scene["river_stations"] = C.STATIONS
    bpy.ops.wm.save_as_mainfile(filepath=C.SCENE_PATH, compress=True)
    print("SAVED", C.SCENE_PATH, "in %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
