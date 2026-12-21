"""Build the game-ready wooden barrel: geometry, UV seams and unwrap, procedural
source materials, studio lights and cameras.

Run:  Blender -b --factory-startup --python scripts/build_barrel.py

The exported geometry lives in the `Barrel` collection (`GameBarrel`, one mesh
with three pre-bake material slots: Wood_Staves_Source, Wood_Lid_Source and
Metal_RustedIron_Source). The seamless sweep, lights and cameras live in
`Studio` and are never exported. `scripts/bake_textures.py` bakes the source
materials to a single 1024 x 1024 atlas and swaps in the final material.
"""
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from barrel_common import (  # noqa: E402
    ATLAS, BAND_CUTS, BAND_PROUD, BAND_RIVETS, BAND_TUCK, BANDS, BEVEL_DEG, BOTTOM_RECESS,
    CHIME_EXTRA, GROOVE_DEPTH, HEIGHT, LID_BOARDS, LID_DEPTH, LID_GROOVE, LID_R,
    MAT_METAL, MAT_WOOD_LID, MAT_WOOD_STAVE, R_BILGE, R_HEAD, R_IN_BOTTOM,
    R_IN_TOP, RIVET_HEIGHT, RIVET_RADIUS, ROOT, SEED, SECTOR, SHARP_ANGLE_DEG,
    SRC_METAL, SRC_WOOD_LID, SRC_WOOD_STAVE, STAVE_T, STAVES, UV_MARGIN,
    WALL_BOTTOM, WALL_TOP, boundary_angle, polar, radius_at, radius_at_z, srgb,
    stave_center_angle,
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


R = math.radians

# ----------------------------------------------------------------------------- scene reset
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
for coll in list(bpy.data.collections):
    bpy.data.collections.remove(coll)
for block in (
    bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras,
    bpy.data.worlds, bpy.data.images, bpy.data.node_groups,
):
    for item in list(block):
        block.remove(item)

scene = bpy.context.scene
scene.name = "GameBarrel"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"
scene.frame_start = 1
scene.frame_end = 1


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


C_ROOT = new_collection("Barrel", scene.collection)
C_STUDIO = new_collection("Studio", scene.collection)


# ============================================================================ shader graph helpers
class Graph:
    def __init__(self, mat):
        self.mat = mat
        self.mat.use_nodes = True
        self.nt = mat.node_tree
        self.nodes = self.nt.nodes
        self.links = self.nt.links
        self.nodes.clear()

    def new(self, kind, x=0, y=0):
        node = self.nodes.new(kind)
        node.location = (x, y)
        return node

    def link(self, out_socket, in_socket):
        self.links.new(out_socket, in_socket)

    def _feed(self, socket, value):
        if value is None:
            return
        if isinstance(value, (int, float)):
            socket.default_value = value
        elif isinstance(value, tuple):
            socket.default_value = value
        else:
            self.link(value, socket)

    def math(self, op, a, b=None, c=None, x=0, y=0, clamp=False):
        n = self.new("ShaderNodeMath", x, y)
        n.operation = op
        n.use_clamp = clamp
        for i, v in enumerate((a, b, c)):
            self._feed(n.inputs[i], v)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None, x=0, y=0):
        n = self.new("ShaderNodeVectorMath", x, y)
        n.operation = op
        self._feed(n.inputs[0], a)
        self._feed(n.inputs[1], b)
        self._feed(n.inputs[3], scale)
        return n.outputs[0]

    def combine(self, xv, yv, zv, x=0, y=0):
        n = self.new("ShaderNodeCombineXYZ", x, y)
        for i, v in enumerate((xv, yv, zv)):
            self._feed(n.inputs[i], v)
        return n.outputs[0]

    def separate(self, vec, x=0, y=0):
        n = self.new("ShaderNodeSeparateXYZ", x, y)
        self.link(vec, n.inputs[0])
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def map_range(self, value, fmin, fmax, tmin=0.0, tmax=1.0, clamp=True,
                  interpolation="LINEAR", x=0, y=0):
        n = self.new("ShaderNodeMapRange", x, y)
        n.clamp = clamp
        n.interpolation_type = interpolation
        for i, v in enumerate((value, fmin, fmax, tmin, tmax)):
            self._feed(n.inputs[i], v)
        return n.outputs[0]

    def noise(self, vector, detail=4.0, roughness=0.55, distortion=0.0, lacunarity=2.0,
              output="Factor", x=0, y=0):
        n = self.new("ShaderNodeTexNoise", x, y)
        n.noise_dimensions = "3D"
        n.noise_type = "FBM"
        n.inputs["Scale"].default_value = 1.0
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = roughness
        n.inputs["Lacunarity"].default_value = lacunarity
        n.inputs["Distortion"].default_value = distortion
        self.link(vector, n.inputs["Vector"])
        return n.outputs[output]

    def mix(self, fac, a, b, blend="MIX", x=0, y=0):
        n = self.new("ShaderNodeMix", x, y)
        n.data_type = "RGBA"
        n.blend_type = blend
        self._feed(n.inputs[0], fac)
        self._feed(n.inputs[6], a)
        self._feed(n.inputs[7], b)
        return n.outputs[2]

    def mix_float(self, fac, a, b, x=0, y=0):
        n = self.new("ShaderNodeMix", x, y)
        n.data_type = "FLOAT"
        self._feed(n.inputs[0], fac)
        self._feed(n.inputs[2], a)
        self._feed(n.inputs[3], b)
        return n.outputs[0]

    def multiply_color(self, color, rgb, x=0, y=0):
        n = self.new("ShaderNodeMix", x, y)
        n.data_type = "RGBA"
        n.blend_type = "MULTIPLY"
        n.inputs[0].default_value = 1.0
        self._feed(n.inputs[6], color)
        if any(not isinstance(c, (int, float)) for c in rgb):
            comb = self.new("ShaderNodeCombineColor", x - 180, y - 110)
            for i, c in enumerate(rgb):
                self._feed(comb.inputs[i], c)
            self.link(comb.outputs[0], n.inputs[7])
        else:
            n.inputs[7].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        return n.outputs[2]

    def ramp(self, fac, stops, interpolation="LINEAR", x=0, y=0):
        n = self.new("ShaderNodeValToRGB", x, y)
        cr = n.color_ramp
        cr.interpolation = interpolation
        while len(cr.elements) > 1:
            cr.elements.remove(cr.elements[-1])
        cr.elements[0].position = stops[0][0]
        cr.elements[0].color = stops[0][1]
        for pos, col in stops[1:]:
            el = cr.elements.new(pos)
            el.color = col
        self.link(fac, n.inputs[0])
        return n.outputs[0]

    def attribute(self, name, x=0, y=0):
        n = self.new("ShaderNodeAttribute", x, y)
        n.attribute_type = "GEOMETRY"
        n.attribute_name = name
        return n


# ============================================================================ source materials
def build_wood_material(name, grain_along):
    """Stylised oak: elongated grain along the board, pores, per-board tone and
    groove dirt. `grain_along` is the grain axis in the `grain_uv` attribute."""
    mat = bpy.data.materials.new(name)
    mat.use_fake_user = True
    g = Graph(mat)
    out = g.new("ShaderNodeOutputMaterial", 1500, 0)
    bsdf = g.new("ShaderNodeBsdfPrincipled", 1150, 0)
    g.link(bsdf.outputs[0], out.inputs["Surface"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.45

    a_grain = g.attribute("grain_uv", -1700, 260)
    a_tone = g.attribute("tone", -1700, 60)
    a_weather = g.attribute("weather", -1700, -100)
    gx, gy, _ = g.separate(a_grain.outputs["Vector"], -1480, 260)
    if grain_along == "V":
        across, along = gx, gy
    else:
        across, along = gy, gx
    tone = a_tone.outputs["Factor"]
    weather = a_weather.outputs["Factor"]

    # Low-frequency wander of the grain lines.
    warp_vec = g.combine(g.math("MULTIPLY", across, 2.6, x=-1300, y=420),
                         g.math("MULTIPLY", along, 1.4, x=-1300, y=320), 0.0, -1120, 380)
    warp_col = g.noise(warp_vec, detail=2.0, roughness=0.5, output="Color", x=-940, y=380)
    warp_sub = g.vmath("SUBTRACT", warp_col, (0.5, 0.5, 0.5), x=-740, y=380)
    warp = g.vmath("MULTIPLY", warp_sub, (1.55, 0.28, 0.0), x=-560, y=380)

    # Primary grain: elongated noise streaks along the grain axis.
    grain_base = g.combine(g.math("MULTIPLY", across, 34.0, x=-1300, y=140),
                           g.math("MULTIPLY", along, 1.65, x=-1300, y=40), 0.0, -1120, 100)
    grain_vec = g.vmath("ADD", grain_base, warp, x=-360, y=240)
    n_grain = g.noise(grain_vec, detail=5.0, roughness=0.62, distortion=0.32, x=-160, y=260)
    grain_f = g.map_range(n_grain, 0.34, 0.66, x=40, y=280)

    # Fine secondary streaks and dark pores.
    fine_vec = g.vmath("ADD", g.combine(g.math("MULTIPLY", across, 62.0, x=-1300, y=-120),
                                        g.math("MULTIPLY", along, 3.4, x=-1300, y=-210), 0.0,
                                        -1120, -160),
                       g.vmath("MULTIPLY", warp, (2.2, 3.0, 0.0), x=-560, y=-160), x=-360, y=-120)
    fine_raw = g.noise(fine_vec, detail=4.0, roughness=0.58, distortion=0.2, x=-160, y=-110)
    fine_f = g.map_range(fine_raw, 0.38, 0.68, x=40, y=-110)

    pore_vec = g.vmath("ADD", g.combine(g.math("MULTIPLY", across, 132.0, x=-1300, y=-380),
                                        g.math("MULTIPLY", along, 11.0, x=-1300, y=-470), 0.0,
                                        -1120, -400),
                       g.vmath("MULTIPLY", warp, (3.4, 5.0, 0.0), x=-560, y=-400), x=-360, y=-370)
    pore_raw = g.noise(pore_vec, detail=2.0, roughness=0.5, x=-160, y=-350)
    pore_f = g.map_range(pore_raw, 0.53, 0.70, x=40, y=-350)

    # Gentle undulation for the bump only.
    und_raw = g.noise(g.combine(g.math("MULTIPLY", across, 7.0, x=-1300, y=-620),
                                g.math("MULTIPLY", along, 2.1, x=-1300, y=-710), 0.0, -1120, -660),
                      detail=2.0, roughness=0.5, x=-920, y=-660)

    # Warm oak palette: deep grain -> mid oak -> light sapwood.
    wood = g.ramp(grain_f, [
        (0.00, srgb(40, 22, 12)),
        (0.38, srgb(108, 62, 31)),
        (0.74, srgb(150, 95, 49)),
        (1.00, srgb(184, 128, 70)),
    ], x=240, y=220)
    wood = g.mix(g.math("MULTIPLY", fine_f, 0.34, x=240, y=-60), wood, srgb(48, 28, 16), x=440, y=160)
    wood = g.mix(g.math("MULTIPLY", pore_f, 0.55, x=240, y=-220), wood, srgb(26, 15, 9), x=620, y=100)

    # Per-board tone: darker, redder staves on the low end, golden on the high end.
    r_mul = g.math("MULTIPLY_ADD", tone, 0.42, 0.76, x=240, y=-420)
    g_mul = g.math("MULTIPLY_ADD", tone, 0.46, 0.68, x=240, y=-520)
    b_mul = g.math("MULTIPLY_ADD", tone, 0.50, 0.58, x=240, y=-620)
    wood = g.multiply_color(wood, (r_mul, g_mul, b_mul), x=800, y=60)
    # A touch of sun-bleached grey on the lightest staves.
    bleached = g.mix(g.map_range(tone, 0.72, 1.0, x=440, y=-560), wood, g.multiply_color(wood, (1.06, 1.02, 0.92), x=440, y=-680), x=980, y=40)

    # Weathering: grooves, rims and the foot share a dark umber dirt.
    dirt = g.map_range(weather, 0.0, 1.0, 0.0, 0.74, x=620, y=-360)
    dirt_noise = g.noise(g.vmath("MULTIPLY", grain_vec, (0.28, 0.6, 0.0), x=-360, y=-840),
                         detail=3.0, roughness=0.6, x=-160, y=-840)
    dirt_fac = g.math("MULTIPLY", dirt, g.map_range(dirt_noise, 0.25, 0.75, 0.72, 1.0, x=40, y=-820), x=800, y=-360)
    base_color = g.mix(dirt_fac, bleached, srgb(24, 16, 11), x=1150, y=20)

    # Roughness: satin-matte oak, rougher in pores and dirt.
    rough_raw = g.math("ADD",
                       g.math("ADD", g.math("MULTIPLY", grain_f, 0.13, x=440, y=-820), 0.60, x=620, y=-820),
                       g.math("ADD", g.math("MULTIPLY", fine_f, 0.08, x=440, y=-920),
                              g.math("ADD", g.math("MULTIPLY", pore_f, 0.06, x=440, y=-1020),
                                     g.math("MULTIPLY", weather, 0.16, x=440, y=-1120), x=620, y=-1020),
                              x=800, y=-920),
                       x=980, y=-820)
    roughness = g.map_range(rough_raw, 0.42, 0.94, 0.42, 0.94, x=1160, y=-820)

    # Bump height: grain ridges + fine streaks - pores + slow undulation.
    h = g.math("ADD",
               g.math("ADD", g.math("MULTIPLY", grain_f, 0.54, x=440, y=-1320),
                      g.math("MULTIPLY", fine_f, 0.36, x=440, y=-1420), x=620, y=-1320),
               g.math("ADD", g.math("MULTIPLY", pore_f, -0.42, x=440, y=-1520),
                      g.math("MULTIPLY", g.map_range(und_raw, 0.3, 0.7, x=-360, y=-1560), 0.38, x=440, y=-1620),
                      x=620, y=-1520),
               x=820, y=-1320)
    bump = g.new("ShaderNodeBump", 900, -1300)
    bump.inputs["Strength"].default_value = 0.48
    bump.inputs["Distance"].default_value = 0.0030
    g.link(h, bump.inputs["Height"])
    g.link(bump.outputs[0], bsdf.inputs["Normal"])
    g.link(base_color, bsdf.inputs["Base Color"])
    g.link(roughness, bsdf.inputs["Roughness"])
    mat.diffuse_color = srgb(124, 78, 42)
    return mat


def build_metal_material(name):
    """Rusted wrought iron: dark iron with scratches, hammered dents, orange
    rust blooms concentrated on band edges and rivet bases."""
    mat = bpy.data.materials.new(name)
    mat.use_fake_user = True
    g = Graph(mat)
    out = g.new("ShaderNodeOutputMaterial", 1600, 0)
    bsdf = g.new("ShaderNodeBsdfPrincipled", 1250, 0)
    g.link(bsdf.outputs[0], out.inputs["Surface"])
    bsdf.inputs["IOR"].default_value = 1.5

    a_grain = g.attribute("grain_uv", -1800, 240)
    a_tone = g.attribute("tone", -1800, 40)
    a_weather = g.attribute("weather", -1800, -120)
    u, v, _ = g.separate(a_grain.outputs["Vector"], -1580, 240)
    uv = g.combine(u, v, 0.0, -1360, 240)
    tone = a_tone.outputs["Factor"]
    weather = a_weather.outputs["Factor"]

    def scaled(su, sv, x=-1160, y=0):
        return g.vmath("MULTIPLY", uv, (su, sv, 0.0), x=x, y=y)

    # Rust mask: broad blooms + medium break-up + edge weather + band tone.
    big = g.noise(scaled(5.6, 5.6, y=360), detail=4.5, roughness=0.62, distortion=0.5, x=-960, y=360)
    med = g.noise(scaled(18.0, 18.0, y=160), detail=3.5, roughness=0.64, distortion=0.15, x=-960, y=160)
    field = g.math("ADD",
                   g.math("ADD", g.math("MULTIPLY", big, 0.60, x=-720, y=360),
                          g.math("MULTIPLY", med, 0.40, x=-720, y=200), x=-520, y=300),
                   g.math("ADD", g.math("MULTIPLY_ADD", weather, 0.15, -0.0825, x=-720, y=40),
                          g.math("MULTIPLY_ADD", tone, 0.12, -0.06, x=-720, y=-100), x=-520, y=0),
                   x=-320, y=200)
    rust_mask = g.map_range(field, 0.497, 0.617, 0.0, 1.0, interpolation="SMOOTHSTEP", x=-120, y=240)
    stain_mask = g.math("MULTIPLY", g.map_range(field, 0.40, 0.60, 0.0, 1.0, interpolation="SMOOTHSTEP", x=-120, y=100), 0.60, x=60, y=100)

    # Wrought iron: mottled cool grey with bright brushing streaks along U.
    mot = g.noise(scaled(5.5, 8.0, y=-120), detail=3.0, roughness=0.55, x=-960, y=-120)
    iron = g.ramp(g.map_range(mot, 0.30, 0.70, x=-720, y=-120), [
        (0.0, srgb(44, 47, 52)),
        (0.5, srgb(84, 88, 94)),
        (1.0, srgb(122, 126, 132)),
    ], x=-500, y=-120)
    scr = g.noise(scaled(2.8, 54.0, y=-360), detail=2.0, roughness=0.5, x=-960, y=-360)
    scr_f = g.map_range(scr, 0.40, 0.68, x=-720, y=-360)
    iron = g.mix(g.math("MULTIPLY", scr_f, 0.30, x=-500, y=-360), iron, srgb(152, 156, 162), x=-240, y=-140)
    iron_stained = g.mix(stain_mask, iron, srgb(72, 45, 32), x=40, y=-140)

    # Rust: layered browns with warm speckle and dark pitting.
    rdetail = g.noise(scaled(24.0, 24.0, y=-620), detail=5.0, roughness=0.68, distortion=0.4, x=-960, y=-620)
    rust = g.ramp(g.map_range(rdetail, 0.30, 0.70, x=-720, y=-620), [
        (0.00, srgb(46, 25, 15)),
        (0.42, srgb(102, 52, 27)),
        (0.78, srgb(150, 84, 40)),
        (1.00, srgb(176, 104, 52)),
    ], x=-500, y=-620)
    speck = g.noise(scaled(68.0, 68.0, y=-860), detail=2.0, roughness=0.55, x=-960, y=-860)
    speck_f = g.map_range(speck, 0.57, 0.78, x=-720, y=-860)
    rust = g.mix(g.math("MULTIPLY", speck_f, 0.42, x=-500, y=-860), rust, srgb(198, 132, 70), x=-220, y=-620)
    base_color = g.mix(rust_mask, iron_stained, rust, x=420, y=-240)

    # Roughness: polished-iron streaks blend into chalky rust.
    rough_iron = g.math("ADD", g.math("ADD", g.math("MULTIPLY", scr_f, 0.22, x=-240, y=-1040), 0.40, x=-60, y=-1040),
                        g.math("MULTIPLY_ADD", mot, 0.20, -0.10, x=-240, y=-1140), x=-60, y=-1120)
    rough_rust = g.math("MULTIPLY_ADD", rdetail, 0.16, 0.78, x=-240, y=-1260)
    rough_raw = g.mix_float(rust_mask, rough_iron, rough_rust, x=160, y=-1100)
    roughness = g.map_range(rough_raw, 0.28, 0.96, 0.28, 0.96, x=420, y=-1100)
    metallic = g.math("SUBTRACT", 1.0, g.math("MULTIPLY", rust_mask, 0.94, x=160, y=-900), x=420, y=-900)

    # Bump: hammered dents, scratches, rust pitting.
    dents = g.noise(scaled(8.5, 8.5, y=-1420), detail=2.5, roughness=0.45, distortion=0.35, x=-960, y=-1420)
    pits = g.noise(scaled(34.0, 34.0, y=-1640), detail=1.5, roughness=0.5, x=-960, y=-1640)
    rust_h = g.math("ADD", g.math("MULTIPLY", pits, 0.50, x=-500, y=-1640),
                    g.math("MULTIPLY", rdetail, 0.30, x=-500, y=-1740), x=-320, y=-1680)
    h = g.math("ADD",
               g.math("ADD", g.math("MULTIPLY", dents, 0.58, x=-500, y=-1420),
                      g.math("MULTIPLY", scr_f, -0.24, x=-500, y=-1520), x=-320, y=-1460),
               g.math("MULTIPLY", rust_mask, rust_h, x=-120, y=-1500), x=160, y=-1420)
    bump = g.new("ShaderNodeBump", 520, -1380)
    bump.inputs["Strength"].default_value = 0.52
    bump.inputs["Distance"].default_value = 0.0028
    g.link(h, bump.inputs["Height"])
    g.link(bump.outputs[0], bsdf.inputs["Normal"])
    g.link(base_color, bsdf.inputs["Base Color"])
    g.link(roughness, bsdf.inputs["Roughness"])
    g.link(metallic, bsdf.inputs["Metallic"])
    mat.diffuse_color = srgb(96, 72, 56)
    return mat


MAT_STAVE = build_wood_material(SRC_WOOD_STAVE, "V")
MAT_LID = build_wood_material(SRC_WOOD_LID, "U")
MAT_METAL_SRC = build_metal_material(SRC_METAL)
SOURCE_MATERIALS = [MAT_STAVE, MAT_LID, MAT_METAL_SRC]


# ============================================================================ geometry builder
rng = random.Random(SEED)


class Builder:
    def __init__(self):
        self.verts = []
        self.faces = []   # dicts: v, mat, grain, tone, weather
        self.seams = set()

    def vert(self, co):
        self.verts.append((float(co[0]), float(co[1]), float(co[2])))
        return len(self.verts) - 1

    def face(self, v, mat, grain, tone, weather):
        n = len(v)
        if not isinstance(grain[0], (tuple, list)):
            grain = [grain] * n
        if not isinstance(tone, (tuple, list)):
            tone = [tone] * n
        if not isinstance(weather, (tuple, list)):
            weather = [weather] * n
        self.faces.append({
            "v": tuple(v), "mat": mat,
            "grain": [(float(g[0]), float(g[1]), 0.0) for g in grain],
            "tone": [float(t) for t in tone],
            "weather": [float(w) for w in weather],
        })

    def quad(self, a, b, c, d, mat, grain, tone, weather):
        self.face((a, b, c, d), mat, grain, tone, weather)

    def tri(self, a, b, c, mat, grain, tone, weather):
        self.face((a, b, c), mat, grain, tone, weather)

    def seam(self, a, b):
        if a != b:
            self.seams.add((min(a, b), max(a, b)))


B = Builder()
N = STAVES
H = HEIGHT
HALF = SECTOR / 2.0
BEV = R(BEVEL_DEG)

# Per-stave radial irregularity (hand-hewn staves), shared on each groove line.
stave_jitter = [rng.uniform(-0.0010, 0.0013) for _ in range(N)]
boundary_jitter = [min(stave_jitter[(k - 1) % N], stave_jitter[k]) for k in range(N)]
stave_tone = [rng.uniform(0.05, 0.96) for _ in range(N)]

# ----------------------------------------------------------------------------- staves
groove_v = [[None] * len(STAVE_T) for _ in range(N)]
shoulder_v = [[[None, None] for _ in STAVE_T] for _ in range(N)]
for r, t in enumerate(STAVE_T):
    z = t * H
    r_nom = radius_at(t)
    for k in range(N):
        groove_v[k][r] = B.vert(polar(r_nom - GROOVE_DEPTH + boundary_jitter[k], boundary_angle(k), z))
    for k in range(N):
        c1 = B.vert(polar(r_nom + stave_jitter[k], stave_center_angle(k) - HALF + BEV, z))
        c2 = B.vert(polar(r_nom + stave_jitter[k], stave_center_angle(k) + HALF - BEV, z))
        shoulder_v[k][r] = [c1, c2]


def row_weather(r):
    if r == 0:
        return 0.50
    if r == 1:
        return 0.20
    if r == len(STAVE_T) - 1:
        return 0.14
    return 0.0


for k in range(N):
    tone = stave_tone[k]
    for r in range(len(STAVE_T) - 1):
        z0, z1 = STAVE_T[r] * H, STAVE_T[r + 1] * H
        r0, r1 = radius_at(STAVE_T[r]), radius_at(STAVE_T[r + 1])
        gL, gR = groove_v[k][r], groove_v[(k + 1) % N][r]
        gL1, gR1 = groove_v[k][r + 1], groove_v[(k + 1) % N][r + 1]
        sL0, sR0 = shoulder_v[k][r]
        sL1, sR1 = shoulder_v[k][r + 1]
        a = [-HALF, -HALF + BEV, HALF - BEV, HALF]
        u0 = [a[0] * r0, a[1] * r0, a[2] * r0, a[3] * r0]
        u1 = [a[0] * r1, a[1] * r1, a[2] * r1, a[3] * r1]
        w0, w1 = row_weather(r), row_weather(r + 1)

        # Left bevel: groove bottom -> left shoulder.
        B.quad(gL, sL0, sL1, gL1, MAT_WOOD_STAVE,
               [(u0[0], z0), (u0[1], z0), (u1[1], z1), (u1[0], z1)], tone,
               [1.0, w0 + 0.16, w1 + 0.16, 1.0])
        # Outer face.
        B.quad(sL0, sR0, sR1, sL1, MAT_WOOD_STAVE,
               [(u0[1], z0), (u0[2], z0), (u1[2], z1), (u1[1], z1)], tone,
               [w0, w0, w1, w1])
        # Right bevel: right shoulder -> groove bottom.
        B.quad(sR0, gR, gR1, sR1, MAT_WOOD_STAVE,
               [(u0[2], z0), (u0[3], z0), (u1[3], z1), (u1[2], z1)], tone,
               [w0 + 0.16, 1.0, 1.0, w1 + 0.16])
    # Groove bottom seam lines (shared with the neighbouring stave).
    for r in range(len(STAVE_T) - 1):
        B.seam(groove_v[k][r], groove_v[k][r + 1])
    # Top and bottom rim seams.
    for c in range(3):
        a_top = [groove_v[k][7], shoulder_v[k][7][0], shoulder_v[k][7][1], groove_v[(k + 1) % N][7]][c]
        b_top = [groove_v[k][7], shoulder_v[k][7][0], shoulder_v[k][7][1], groove_v[(k + 1) % N][7]][c + 1]
        B.seam(a_top, b_top)
        a_bot = [groove_v[k][0], shoulder_v[k][0][0], shoulder_v[k][0][1], groove_v[(k + 1) % N][0]][c]
        b_bot = [groove_v[k][0], shoulder_v[k][0][0], shoulder_v[k][0][1], groove_v[(k + 1) % N][0]][c + 1]
        B.seam(a_bot, b_bot)


# ----------------------------------------------------------------------------- top rim, chime and lid
inner_top = [B.vert(polar(R_IN_TOP, boundary_angle(k), H)) for k in range(N)]
z_chime_bot = H - LID_DEPTH - LID_GROOVE - CHIME_EXTRA
chime_bot = [B.vert(polar(R_IN_TOP, boundary_angle(k), z_chime_bot)) for k in range(N)]


def rim_grain(angle_rel, radius):
    return (angle_rel * 0.30, radius - R_IN_TOP)


for k in range(N):
    tone = stave_tone[k]
    gL, gR = groove_v[k][7], groove_v[(k + 1) % N][7]
    sL, sR = shoulder_v[k][7]
    i0, i1 = inner_top[k], inner_top[(k + 1) % N]
    c = stave_center_angle(k)
    r_gL = math.hypot(B.verts[gL][0], B.verts[gL][1])
    r_gR = math.hypot(B.verts[gR][0], B.verts[gR][1])
    r_sh = radius_at(1.0) + stave_jitter[k]
    p_gL = (-HALF, r_gL)
    p_sL = (-HALF + BEV, r_sh)
    p_sR = (HALF - BEV, r_sh)
    p_gR = (HALF, r_gR)
    p_i0 = (-HALF, R_IN_TOP)
    p_i1 = (HALF, R_IN_TOP)
    gr = lambda p: rim_grain(p[0], p[1])
    w_g = 0.50
    w_s = 0.30
    w_i = 0.38
    B.tri(gL, sL, i0, MAT_WOOD_STAVE, [gr(p_gL), gr(p_sL), gr(p_i0)], tone, [w_g, w_s, w_i])
    B.tri(sL, sR, i0, MAT_WOOD_STAVE, [gr(p_sL), gr(p_sR), gr(p_i0)], tone, [w_s, w_s, w_i])
    B.tri(sR, i1, i0, MAT_WOOD_STAVE, [gr(p_sR), gr(p_i1), gr(p_i0)], tone, [w_s, w_i, w_i])
    B.tri(sR, gR, i1, MAT_WOOD_STAVE, [gr(p_sR), gr(p_gR), gr(p_i1)], tone, [w_s, w_g, w_i])

    # Inner chime wall facing the axis.
    j0, j1 = chime_bot[k], chime_bot[(k + 1) % N]
    B.quad(i0, i1, j1, j0, MAT_WOOD_STAVE,
           [(-HALF * R_IN_TOP, H), (HALF * R_IN_TOP, H),
            (HALF * R_IN_TOP, z_chime_bot), (-HALF * R_IN_TOP, z_chime_bot)], tone,
           [0.40, 0.40, 0.68, 0.68])

# Rim ring seams and cuts.
for k in range(N):
    B.seam(inner_top[k], inner_top[(k + 1) % N])
B.seam(groove_v[0][7], inner_top[0])          # radial cut in the top rim ring
B.seam(inner_top[0], chime_bot[0])            # vertical cut in the top chime wall

# Recessed lid: 5 horizontal boards across Y with V-grooves, clipped to a disc
# that tucks 4 mm past the inner wall so no gap can show at the rim.
lid_z = H - LID_DEPTH
lid_tone = [rng.uniform(0.04, 0.96) for _ in range(LID_BOARDS)]
lid_grain_off = [(rng.uniform(-0.45, 0.45), rng.uniform(-0.6, 0.6)) for _ in range(LID_BOARDS)]
seam_frac = [-0.58, -0.17, 0.21, 0.61]
row_specs = []  # (y, z, board_tone_index, weather)
row_specs.append((-LID_R, lid_z, 0, 0.0, True))
row_specs.append((-0.79 * LID_R, lid_z, 0, 0.0, False))
for b, sf in enumerate(seam_frac):
    row_specs.append((sf * LID_R, lid_z - LID_GROOVE, b, 1.0, False))
    if b < len(seam_frac) - 1:
        mid = 0.5 * (seam_frac[b] + seam_frac[b + 1]) * LID_R
        row_specs.append((mid, lid_z, b + 1, 0.0, False))
row_specs.append((0.79 * LID_R, lid_z, LID_BOARDS - 1, 0.0, False))
row_specs.append((LID_R, lid_z, LID_BOARDS - 1, 0.0, True))

FRACS = [-1.0, -0.5, 0.0, 0.5, 1.0]
lid_rows = []
for y, z, board, weather, apex in row_specs:
    if apex:
        v = B.vert((0.0, y, z))
        lid_rows.append(v)
    else:
        xmax = math.sqrt(max(LID_R * LID_R - y * y, 0.0))
        row = []
        for f in FRACS:
            x = f * xmax
            edge_w = weather
            if abs(f) > 0.99 and f != 0.0:
                edge_w = max(weather, 0.35)
            row.append((B.vert((x, y, z)), x, y, z, edge_w))
        lid_rows.append(row)


def lid_corner(item, board):
    ox, oy = lid_grain_off[board]
    if isinstance(item, int):
        co = B.verts[item]
        return item, (co[0] + ox, co[1] + oy), lid_tone[board], 0.0
    v, x, y, z, w = item
    return v, (x + ox, y + oy), lid_tone[board], w


for b_idx, (lo, hi) in enumerate(zip(lid_rows[:-1], lid_rows[1:])):
    # Rows are apex, centre, seam, centre, seam, ..., centre, seam, centre, apex,
    # so the band between rows b_idx and b_idx + 1 belongs to board b_idx // 2.
    board = b_idx // 2
    if isinstance(lo, list) and isinstance(hi, list):
        for i in range(len(FRACS) - 1):
            corners = [lid_corner(lo[i], board), lid_corner(lo[i + 1], board),
                       lid_corner(hi[i + 1], board), lid_corner(hi[i], board)]
            B.quad(*[c[0] for c in corners], MAT_WOOD_LID,
                   [c[1] for c in corners], [c[2] for c in corners], [c[3] for c in corners])
    elif isinstance(lo, int) and isinstance(hi, list):
        # Bottom apex row fan.
        apex = lo
        for i in range(len(FRACS) - 1):
            cs = [lid_corner(apex, board), lid_corner(hi[i + 1], board), lid_corner(hi[i], board)]
            B.tri(*[c[0] for c in cs], MAT_WOOD_LID,
                  [c[1] for c in cs], [c[2] for c in cs], [c[3] for c in cs])
    elif isinstance(lo, list) and isinstance(hi, int):
        apex = hi
        for i in range(len(FRACS) - 1):
            cs = [lid_corner(lo[i], board), lid_corner(lo[i + 1], board), lid_corner(apex, board)]
            B.tri(*[c[0] for c in cs], MAT_WOOD_LID,
                  [c[1] for c in cs], [c[2] for c in cs], [c[3] for c in cs])
    else:
        raise SystemExit("unexpected lid row layout")

# ----------------------------------------------------------------------------- bottom rim, chime and head
inner_bot = [B.vert(polar(R_IN_BOTTOM, boundary_angle(k), 0.0)) for k in range(N)]
z_bhead = BOTTOM_RECESS
z_bchime_deep = BOTTOM_RECESS + CHIME_EXTRA
bchime_deep = [B.vert(polar(R_IN_BOTTOM, boundary_angle(k), z_bchime_deep)) for k in range(N)]

for k in range(N):
    tone = stave_tone[k]
    gL, gR = groove_v[k][0], groove_v[(k + 1) % N][0]
    sL, sR = shoulder_v[k][0]
    i0, i1 = inner_bot[k], inner_bot[(k + 1) % N]
    r_gL = math.hypot(B.verts[gL][0], B.verts[gL][1])
    r_gR = math.hypot(B.verts[gR][0], B.verts[gR][1])
    r_sh = radius_at(0.0) + stave_jitter[k]
    p_gL = (-HALF, r_gL, 0.62)
    p_sL = (-HALF + BEV, r_sh, 0.48)
    p_sR = (HALF - BEV, r_sh, 0.48)
    p_gR = (HALF, r_gR, 0.62)
    p_i0 = (-HALF, R_IN_BOTTOM, 0.55)
    p_i1 = (HALF, R_IN_BOTTOM, 0.55)
    gr = lambda p: rim_grain(p[0], p[1])
    w = lambda p: p[2]
    B.tri(gL, i0, sL, MAT_WOOD_STAVE, [gr(p_gL), gr(p_i0), gr(p_sL)], tone, [w(p_gL), w(p_i0), w(p_sL)])
    B.tri(sL, i0, sR, MAT_WOOD_STAVE, [gr(p_sL), gr(p_i0), gr(p_sR)], tone, [w(p_sL), w(p_i0), w(p_sR)])
    B.tri(sR, i0, i1, MAT_WOOD_STAVE, [gr(p_sR), gr(p_i0), gr(p_i1)], tone, [w(p_sR), w(p_i0), w(p_i1)])
    B.tri(sR, i1, gR, MAT_WOOD_STAVE, [gr(p_sR), gr(p_i1), gr(p_gR)], tone, [w(p_sR), w(p_i1), w(p_gR)])

    d0, d1 = bchime_deep[k], bchime_deep[(k + 1) % N]
    B.quad(i0, d0, d1, i1, MAT_WOOD_STAVE,
           [(-HALF * R_IN_BOTTOM, 0.0), (-HALF * R_IN_BOTTOM, z_bchime_deep),
            (HALF * R_IN_BOTTOM, z_bchime_deep), (HALF * R_IN_BOTTOM, 0.0)], tone,
           [0.74, 0.84, 0.84, 0.74])

for k in range(N):
    B.seam(inner_bot[k], inner_bot[(k + 1) % N])
B.seam(groove_v[0][0], inner_bot[0])
B.seam(inner_bot[0], bchime_deep[0])

# Bottom head: 16-gon fan facing down, tucked 6 mm behind the chime wall.
r_bhead = R_IN_BOTTOM + 0.006
bhead_center = B.vert((0.0, 0.0, z_bhead))
bhead_ring = [B.vert(polar(r_bhead, boundary_angle(k), z_bhead)) for k in range(N)]
for k in range(N):
    a, b = bhead_ring[k], bhead_ring[(k + 1) % N]
    ca = (B.verts[a][0], B.verts[a][1])
    cb = (B.verts[b][0], B.verts[b][1])
    B.tri(bhead_center, b, a, MAT_WOOD_LID, [(0.0, 0.0), cb, ca], 0.42, [0.78, 0.86, 0.86])

# ----------------------------------------------------------------------------- three metal bands
bands_geo = []
for band_index, spec in enumerate(BANDS):
    zc, hb, ch = spec["z"], spec["height"], spec["chamfer"]
    z_rows = [zc - hb / 2.0, zc - hb / 2.0 + ch, zc + hb / 2.0 - ch, zc + hb / 2.0]
    r_rows = [radius_at_z(z) + off for z, off in zip(z_rows, (BAND_TUCK, BAND_PROUD, BAND_PROUD, BAND_TUCK))]
    w_rows = [1.0, 0.56, 0.52, 1.0]
    band_tone = rng.uniform(0.25, 0.80)
    r_mid = radius_at_z(zc) + 0.5 * BAND_PROUD
    ring = []
    for r_i, (z, rad) in enumerate(zip(z_rows, r_rows)):
        row = []
        for j in range(N):
            ang = stave_center_angle(j)
            row.append(B.vert(polar(rad, ang, z)))
        ring.append(row)
    for j in range(N):
        jn = (j + 1) % N
        u0 = (j / N) * 2.0 * math.pi * r_mid
        u1 = ((j + 1) / N) * 2.0 * math.pi * r_mid
        for r_i in range(3):
            z_a, z_b = z_rows[r_i], z_rows[r_i + 1]
            wa, wb = w_rows[r_i], w_rows[r_i + 1]
            B.quad(ring[r_i][j], ring[r_i][jn], ring[r_i + 1][jn], ring[r_i + 1][j], MAT_METAL,
                   [(u0, z_a), (u1, z_a), (u1, z_b), (u0, z_b)], band_tone,
                   [wa, wa, wb, wb])
    # Four vertical cuts open the band into 90-degree strips, so flattening
    # the curved band against the bilge only stretches it by a few percent.
    for j_cut in range(0, N, N // BAND_CUTS):
        for r_i in range(3):
            B.seam(ring[r_i][j_cut], ring[r_i + 1][j_cut])
    bands_geo.append({"ring": ring, "zc": zc, "tone": band_tone, "r_outer": radius_at_z(zc) + BAND_PROUD})

    # Rivets on alternate staves.
    parity = spec["parity"]
    for j in range(N):
        if j % 2 != parity:
            continue
        ang = stave_center_angle(j)
        er = Vector((math.cos(ang), math.sin(ang), 0.0))
        et = Vector((-math.sin(ang), 0.0 + math.cos(ang), 0.0))
        ez = Vector((0.0, 0.0, 1.0))
        base_r = radius_at_z(zc) + BAND_PROUD - 0.0012
        center = er * base_r + ez * zc
        base = []
        for m in range(6):
            psi = (m / 6.0) * 2.0 * math.pi
            p = center + (et * math.cos(psi) + ez * math.sin(psi)) * RIVET_RADIUS
            base.append(B.vert(tuple(p)))
        apex = B.vert(tuple(center + er * RIVET_HEIGHT))
        for m in range(6):
            mn = (m + 1) % 6
            u_m = ang * 0.33 + 0.14 * math.cos(m / 6.0 * 2.0 * math.pi)
            v_m = zc + 0.14 * math.sin(m / 6.0 * 2.0 * math.pi)
            u_n = ang * 0.33 + 0.14 * math.cos((m + 1) / 6.0 * 2.0 * math.pi)
            v_n = zc + 0.14 * math.sin((m + 1) / 6.0 * 2.0 * math.pi)
            B.tri(base[m], base[mn], apex, MAT_METAL,
                  [(u_m, v_m), (u_n, v_n), (ang * 0.33, zc)], band_tone, [0.72, 0.72, 0.22])
        B.seam(base[0], apex)   # opens the rivet cone so it unwraps without overlap

# ----------------------------------------------------------------------------- mesh datablock
mesh = bpy.data.meshes.new("GameBarrel")
mesh.from_pydata(B.verts, [], [f["v"] for f in B.faces])
mesh.update()
for i, f in enumerate(B.faces):
    mesh.polygons[i].material_index = f["mat"]
mesh.shade_smooth()

# Per-corner procedural driver attributes (metres for grain_uv).
grain_attr = mesh.attributes.new("grain_uv", "FLOAT_VECTOR", "CORNER")
tone_attr = mesh.attributes.new("tone", "FLOAT", "CORNER")
weather_attr = mesh.attributes.new("weather", "FLOAT", "CORNER")
grain_data, tone_data, weather_data = [], [], []
for poly in mesh.polygons:
    f = B.faces[poly.index]
    n = len(f["v"])
    for c in range(n):
        grain_data.extend(f["grain"][c])
        tone_data.append(f["tone"][c])
        weather_data.append(f["weather"][c])
grain_attr.data.foreach_set("vector", grain_data)
tone_attr.data.foreach_set("value", tone_data)
weather_attr.data.foreach_set("value", weather_data)
# Which source material each face belongs to, so baking can be re-run on the
# final single-material scene.
source_mat_attr = mesh.attributes.new("source_mat", "INT", "FACE")
source_mat_attr.data.foreach_set("value", [f["mat"] for f in B.faces])

# UV layer + seams.
uv_layer = mesh.uv_layers.new(name="UVMap")
seam_found = 0
for edge in mesh.edges:
    key = (min(edge.vertices[0], edge.vertices[1]), max(edge.vertices[0], edge.vertices[1]))
    if key in B.seams:
        edge.use_seam = True
        seam_found += 1
missing_seams = B.seams - {
    (min(e.vertices[0], e.vertices[1]), max(e.vertices[0], e.vertices[1])) for e in mesh.edges
}
if missing_seams:
    raise SystemExit(f"seam edges missing from mesh: {len(missing_seams)}")
if seam_found != len(B.seams):
    raise SystemExit(f"seam count mismatch: {seam_found} vs {len(B.seams)}")

barrel_obj = bpy.data.objects.new("GameBarrel", mesh)
C_ROOT.objects.link(barrel_obj)
for mat in SOURCE_MATERIALS:
    mesh.materials.append(mat)

for obj in scene.objects:
    obj.select_set(False)
barrel_obj.select_set(True)
bpy.context.view_layer.objects.active = barrel_obj

# ----------------------------------------------------------------------------- unwrap, triangulate, pack
bpy.context.scene.tool_settings.use_uv_select_sync = True
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.unwrap(method="ANGLE_BASED", fill_holes=True, correct_aspect=True,
                  margin_method="FRACTION", margin=0.0015)
bpy.ops.object.mode_set(mode="OBJECT")

bm = bmesh.new()
bm.from_mesh(mesh)
bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
bm.to_mesh(mesh)
bm.free()
mesh.update()
mesh.set_sharp_from_angle(angle=R(SHARP_ANGLE_DEG))
mesh.update()


def uv_islands(mesh_data):
    """Face-connected islands through edges whose UVs agree on both sides."""
    uv = mesh_data.uv_layers.active.data
    polys = mesh_data.polygons
    edge_loops = {}
    for poly in polys:
        loops = list(poly.loop_indices)
        verts = [mesh_data.loops[li].vertex_index for li in loops]
        n = len(loops)
        for i in range(n):
            a, b = verts[i], verts[(i + 1) % n]
            la, lb = loops[i], loops[(i + 1) % n]
            key = (min(a, b), max(a, b))
            edge_loops.setdefault(key, []).append((poly.index, a, la, b, lb))
    parent = list(range(len(polys)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for uses in edge_loops.values():
        if len(uses) != 2:
            continue
        (p0, a0, la0, b0, lb0), (p1, a1, la1, b1, lb1) = uses
        uva0, uvb0 = uv[la0].uv.copy(), uv[lb0].uv.copy()
        if a0 == a1:
            uva1, uvb1 = uv[la1].uv, uv[lb1].uv
        else:
            uva1, uvb1 = uv[lb1].uv, uv[la1].uv
        if (uva0 - uva1).length < 1e-6 and (uvb0 - uvb1).length < 1e-6:
            ra, rb = find(p0), find(p1)
            if ra != rb:
                parent[rb] = ra
    groups = {}
    for p in range(len(polys)):
        groups.setdefault(find(p), []).append(p)
    return list(groups.values())


# Equal texel density on every island, then pack with a 4 px clear margin.
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.average_islands_scale(scale_uv=False, shear=False)
bpy.ops.uv.pack_islands(udim_source="CLOSEST_UDIM", rotate=True, rotate_method="ANY",
                        scale=True, merge_overlap=False, margin_method="FRACTION",
                        margin=UV_MARGIN, shape_method="CONCAVE")
bpy.ops.object.mode_set(mode="OBJECT")
mesh.update()
island_total = len(uv_islands(mesh))

# Quick stats.
uv = mesh.uv_layers.active.data
us = [d.uv.x for d in uv]
vs = [d.uv.y for d in uv]
mesh.calc_loop_triangles()
print("BUILD verts", len(mesh.vertices), "faces", len(mesh.polygons), "tris", len(mesh.loop_triangles))
print("BUILD seams", seam_found, "islands", island_total)
print("BUILD uv bounds", round(min(us), 4), round(max(us), 4), round(min(vs), 4), round(max(vs), 4))
mesh_attrs = [a.name for a in mesh.attributes]
print("BUILD attributes", mesh_attrs)


# ============================================================================ studio
def build_backdrop_material():
    mat = bpy.data.materials.new("Studio_Backdrop")
    g = Graph(mat)
    out = g.new("ShaderNodeOutputMaterial", 400, 0)
    bsdf = g.new("ShaderNodeBsdfPrincipled", 100, 0)
    g.link(bsdf.outputs[0], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = srgb(21, 23, 30)
    bsdf.inputs["Roughness"].default_value = 0.48
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    mat.diffuse_color = srgb(21, 23, 30)
    return mat


MAT_BACKDROP = build_backdrop_material()


def build_sweep(name, width, y_front, y_curve, bend_radius, wall_height):
    profile = [(y_front, 0.0)]
    steps = 28
    for i in range(1, steps + 1):
        a = (math.pi / 2.0) * i / steps
        profile.append((y_curve + bend_radius * math.sin(a), bend_radius * (1.0 - math.cos(a))))
    profile.append((y_curve + bend_radius, wall_height))
    verts, faces = [], []
    for y_pos, z_pos in profile:
        verts.append((-width / 2.0, y_pos, z_pos))
        verts.append((width / 2.0, y_pos, z_pos))
    for i in range(len(profile) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    sweep_mesh = bpy.data.meshes.new(name)
    sweep_mesh.from_pydata(verts, [], faces)
    sweep_mesh.update()
    sweep_mesh.shade_smooth()
    sweep_mesh.materials.append(MAT_BACKDROP)
    ob = bpy.data.objects.new(name, sweep_mesh)
    C_STUDIO.objects.link(ob)
    return ob


build_sweep("Studio_Sweep", 7.0, -3.6, 1.02, 0.90, 3.6)

world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.040, 0.050, 0.078, 1.0)
bg.inputs[1].default_value = 0.50
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = "RECTANGLE" if size_y is not None else "SQUARE"
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


add_area("Light_Key_Warm", (-1.85, -1.95, 2.35), (0.0, 0.0, 0.55), 1.60, 430.0,
         color=(1.0, 0.92, 0.82), size_y=1.15)
add_area("Light_Fill_Cool", (2.25, -1.70, 1.20), (0.0, 0.0, 0.50), 1.80, 85.0,
         color=(0.72, 0.85, 1.0), size_y=1.40)
add_area("Light_Top_Strip", (0.15, -0.50, 3.00), (0.0, 0.0, 0.62), 1.30, 110.0,
         color=(1.0, 0.96, 0.90), size_y=0.60)
add_area("Light_Rim_Warm", (-1.70, 1.70, 2.10), (0.0, 0.0, 0.65), 0.80, 420.0,
         color=(1.0, 0.70, 0.42), size_y=0.85)
add_area("Light_Rim_Cool", (1.80, 1.45, 1.55), (0.0, 0.0, 0.55), 0.70, 320.0,
         color=(0.50, 0.72, 1.0), size_y=0.85)
add_area("Light_Backdrop_Wash", (0.25, 0.30, 2.20), (0.0, 1.92, 0.90), 1.7, 300.0,
         color=(0.40, 0.56, 0.95), size_y=1.2)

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
    data.clip_start = 0.02
    data.clip_end = 80.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    CAMERAS[name] = ob
    return ob


def orbit_camera(name, target, azimuth_deg, elevation_deg, distance, lens, res, exposure=0.0):
    az, el = R(azimuth_deg), R(elevation_deg)
    target_v = Vector(target)
    loc = target_v + Vector((
        distance * math.cos(el) * math.sin(az),
        -distance * math.cos(el) * math.cos(az),
        distance * math.sin(el),
    ))
    return add_camera(name, loc, target_v, lens, res, exposure=exposure)


cam_hero = orbit_camera("Cam_Hero", (0.0, 0.0, 0.495), 32.0, 19.0, 3.55, 72.0, (1200, 1500))
scene.camera = cam_hero
orbit_camera("Cam_Lid", (0.0, 0.0, 0.50), 20.0, 50.0, 3.55, 66.0, (1600, 1000))
orbit_camera("Cam_Detail", (0.03, -0.04, 0.855), 27.0, 19.0, 2.05, 85.0, (1600, 1000))
orbit_camera("Cam_Base", (0.0, 0.0, 0.155), -27.0, 9.0, 1.60, 85.0, (1600, 1000))
orbit_camera("Cam_Rear", (0.0, 0.0, 0.495), 31.0, 17.0, 3.62, 72.0, (1200, 1500))

# ----------------------------------------------------------------------------- render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
scene.cycles.max_bounces = 8
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 5
scene.cycles.transmission_bounces = 4
scene.cycles.transparent_max_bounces = 6
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = 1200
scene.render.resolution_y = 1500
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

bpy.context.view_layer.update()
print("COLLECTIONS", [(c.name, len(c.objects)) for c in (C_ROOT, C_STUDIO)])
print("CAMERAS", sorted(CAMERAS))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BUILD DONE", os.path.join(ROOT, "scene.blend"))
