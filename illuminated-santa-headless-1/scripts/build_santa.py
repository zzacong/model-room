#!/usr/bin/env python3
"""Build the illuminated tinsel Santa photo-op figure (life-size, real-world scale).

Run headless:
    /Applications/Blender.app/Contents/MacOS/Blender -b --python scripts/build_santa.py
"""
import bpy
import bmesh
import math
import os
import sys
import random
import time
import addon_utils
from mathutils import Vector, Matrix, Euler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from santa_lib import (  # noqa: E402
    TAU, hex_lin, rgba, set_input, principled, fresh_mat,
    make_tinsel_core, make_tinsel_fiber, make_led_mat, make_skin_material,
    make_lips_material, make_iris_material, make_glass_lens, make_platform_material,
    make_asphalt_material, make_noisy_stone, make_hair_material,
    add_mesh_obj, fix_normals, orient_outward, catmull_chain, smooth_noise,
    make_loft, make_sweep, make_elliptic_torus, make_circular_torus, ellipsoid_mesh,
    apply_lump, voxel_union, rounded_loop_points, make_curve_tube, simple_rod,
    add_leds, add_ellipse_leds, add_fuzz, add_hair_tufts, join_smooth_tubes, bevel_box,
)

BLEND_PATH = os.path.join(ROOT, "scene.blend")

# --- palette (linear RGB) ---------------------------------------------------
RED_LED = (1.0, 0.014, 0.007)
COOL_LED = (0.60, 0.79, 1.0)       # ~7000 K cool white
GOLD_LED = (1.0, 0.60, 0.065)      # ~2800 K golden yellow

HEAD_Y = -0.060
HEAD_Z = 1.620
H = Vector((0.0, HEAD_Y, HEAD_Z))


def P(x, y, z):
    """Head-local coordinates to world."""
    return (H.x + x, H.y + y, H.z + z)


def make_col(name, parent):
    c = bpy.data.collections.new(name)
    parent.children.link(c)
    return c


def build_materials():
    m = {}
    for kind in ("Red", "White", "Gold"):
        m[f"Core_{kind}"] = make_tinsel_core(kind)
        m[f"Fiber_{kind}"] = make_tinsel_fiber(kind)
    m["LED_Red"] = make_led_mat("MAT_LED_Red_640nm", RED_LED, 82.0)
    m["LED_Cool"] = make_led_mat("MAT_LED_CoolWhite_7000K", COOL_LED, 100.0)
    m["LED_Gold"] = make_led_mat("MAT_LED_Gold_2800K", GOLD_LED, 88.0)

    m["Skin"] = make_skin_material("MAT_Skin_MediumBrown", "#7a4b30", "#452619", 0.50)
    m["Lips"] = make_lips_material()
    m["Iris"] = make_iris_material()
    m["Pupil"] = principled("MAT_Pupil", base=(0.002, 0.0015, 0.001), roughness=0.08,
                            **{"Coat Weight": 0.8, "Coat Roughness": 0.03})
    m["Sclera"] = principled("MAT_Sclera", base=(0.63, 0.58, 0.51), roughness=0.1,
                             **{"Specular IOR Level": 0.50, "Subsurface Weight": 0.035,
                                "Subsurface Radius": (1.0, 0.5, 0.3), "Subsurface Scale": 0.004})
    m["Catchlight"] = principled("MAT_EyeCatchlight", base=(1, 1, 1), roughness=0.2,
                                 emission=(1.0, 0.97, 0.92), emission_strength=1.8)
    m["MouthLine"] = principled("MAT_MouthLine", base=hex_lin("#2b1411"), roughness=0.55)
    m["Nostril"] = principled("MAT_Nostril", base=hex_lin("#1d0f0b"), roughness=0.65)
    m["Hair"] = make_hair_material()
    m["HairTuft"] = principled("MAT_HairTuft", base=hex_lin("#060504"), roughness=0.46,
                               **{"Specular IOR Level": 0.26, "Anisotropic": 0.38,
                                  "Coat Weight": 0.03, "Coat Roughness": 0.35})
    m["Brow"] = principled("MAT_Brow", base=hex_lin("#050403"), roughness=0.78,
                           **{"Specular IOR Level": 0.15})
    m["Frames"] = principled("MAT_Glasses_BlackAcetate", base=(0.0022, 0.0022, 0.0028),
                             roughness=0.40, **{"Coat Weight": 0.06, "Coat Roughness": 0.3,
                                               "Specular IOR Level": 0.16})
    m["Hinge"] = principled("MAT_Glasses_Hinge", base=(0.55, 0.55, 0.57), metallic=0.95, roughness=0.24)
    m["Lens"] = make_glass_lens()

    m["Shirt"] = principled("MAT_Shirt_CharcoalKnit", base=(0.010, 0.012, 0.017), roughness=0.88,
                            **{"Sheen Weight": 0.45, "Sheen Roughness": 0.5,
                               "Sheen Tint": (0.16, 0.19, 0.26)})
    m["SneakerUpper"] = principled("MAT_Sneaker_WhiteLeather", base=(0.70, 0.69, 0.65),
                                   roughness=0.4, **{"Specular IOR Level": 0.45,
                                                     "Coat Weight": 0.12, "Coat Roughness": 0.3})
    m["SneakerCollar"] = principled("MAT_Sneaker_PaddedCollar", base=(0.52, 0.52, 0.49),
                                    roughness=0.62)
    m["SneakerSole"] = principled("MAT_Sneaker_SoleRubber", base=(0.47, 0.46, 0.42), roughness=0.68)
    m["SneakerLace"] = principled("MAT_Sneaker_Laces", base=(0.68, 0.67, 0.62), roughness=0.75)
    m["SneakerStripe"] = principled("MAT_Sneaker_GreyStripes", base=(0.15, 0.16, 0.18),
                                    roughness=0.5, **{"Metallic": 0.15})

    m["BootSole"] = principled("MAT_Boots_RubberSole", base=(0.014, 0.013, 0.012), roughness=0.62)
    m["Steel"] = principled("MAT_Armature_GalvanisedWire", base=(0.17, 0.18, 0.19),
                            metallic=0.92, roughness=0.34)
    m["Platform"] = make_platform_material()
    m["Asphalt"] = make_asphalt_material()
    m["Concrete"] = make_noisy_stone("MAT_Sidewalk_Concrete", hex_lin("#1b1a19"), hex_lin("#302e2b"),
                                     scale=3.5, roughness=0.8, bump_strength=0.35, bump_dist=0.012)
    m["Facade"] = make_noisy_stone("MAT_Building_StoneDark", hex_lin("#0c0b0a"), hex_lin("#1d1815"),
                                   scale=2.6, roughness=0.85, bump_strength=0.35, bump_dist=0.02)
    m["Column"] = make_noisy_stone("MAT_Building_ColumnStone", hex_lin("#1a1512"), hex_lin("#3b3028"),
                                   scale=4.2, roughness=0.8, bump_strength=0.32, bump_dist=0.018)
    m["Door"] = make_noisy_stone("MAT_Building_DarkDoor", hex_lin("#05070a"), hex_lin("#11161c"),
                                 scale=4.0, roughness=0.45, bump_strength=0.15, bump_dist=0.008, spec=0.5)
    m["Iron"] = principled("MAT_Street_Iron", base=(0.018, 0.019, 0.021), metallic=0.8, roughness=0.38)
    m["LampGlass"] = principled("MAT_Lamp_WarmGlass", base=(1.0, 0.48, 0.18), roughness=0.2,
                                emission=(1.0, 0.46, 0.16), emission_strength=48.0)
    m["LampGlassFar"] = principled("MAT_Lamp_FarGlass", base=(1.0, 0.55, 0.25), roughness=0.2,
                                   emission=(1.0, 0.55, 0.25), emission_strength=30.0)
    m["SconceWarm"] = principled("MAT_FairyBulb_Warm", base=(1.0, 0.55, 0.25), roughness=0.2,
                                 emission=(1.0, 0.55, 0.25), emission_strength=22.0)
    m["SconceCool"] = principled("MAT_FairyBulb_Cool", base=(0.6, 0.78, 1.0), roughness=0.2,
                                 emission=(0.6, 0.78, 1.0), emission_strength=17.0)
    m["Screw"] = principled("MAT_Platform_Screws", base=(0.18, 0.14, 0.08), metallic=0.85, roughness=0.32)
    return m


# ---------------------------------------------------------------------------
# Coat profile (z, rx, ry, cy) and front-surface helper
# ---------------------------------------------------------------------------

COAT_PROFILE = [
    (0.590, 0.330, 0.248, 0.010),
    (0.650, 0.342, 0.254, 0.010),
    (0.730, 0.326, 0.247, 0.010),
    (0.820, 0.302, 0.232, 0.010),
    (0.900, 0.277, 0.216, 0.010),
    (0.945, 0.264, 0.210, 0.008),
    (1.010, 0.276, 0.220, 0.009),
    (1.110, 0.294, 0.233, 0.010),
    (1.230, 0.314, 0.245, 0.011),
    (1.320, 0.326, 0.251, 0.012),
    (1.375, 0.310, 0.240, 0.012),
    (1.418, 0.252, 0.214, 0.012),
    (1.448, 0.158, 0.156, 0.012),
]
COAT_CONTROLS = [(p[0], p[1], p[2], p[3], 0.0) for p in COAT_PROFILE]
COAT_DENSE = catmull_chain(COAT_CONTROLS, 16)


def coat_front_y(z):
    prev = COAT_DENSE[0]
    for cur in COAT_DENSE[1:]:
        if cur[0] >= z:
            t = (z - prev[0]) / max(cur[0] - prev[0], 1e-9)
            t = min(max(t, 0.0), 1.0)
            ry = prev[2] * (1 - t) + cur[2] * t
            cy = prev[3] * (1 - t) + cur[3] * t
            return cy - ry
        prev = cur
    return COAT_DENSE[-1][3] - COAT_DENSE[-1][2]


def build_figure(c_fig, M):
    core = make_col("01a_Tinsel_Cores", c_fig)
    fuzz = make_col("01b_Tinsel_Fibres", c_fig)
    leds = make_col("01c_LED_Bulbs", c_fig)
    arm = make_col("01d_Wire_Armature", c_fig)

    # ---- wire-frame armature (hidden support inside the tinsel) -------------
    steel = M["Steel"]
    simple_rod("Armature_Spine", (0, 0.028, 0.57), (0, 0.028, 1.42), 0.012, arm, steel)
    simple_rod("Armature_Neck_Mount", (0, 0.022, 1.42), (0, 0.018, 1.59), 0.010, arm, steel)
    simple_rod("Armature_Shoulder_Bar", (-0.34, 0.020, 1.325), (0.34, 0.020, 1.325), 0.011, arm, steel)
    simple_rod("Armature_Hip_Bar", (-0.16, 0.022, 0.645), (0.16, 0.022, 0.645), 0.011, arm, steel)
    for sx in (-1, 1):
        simple_rod(f"Armature_Leg_{'L' if sx < 0 else 'R'}",
                   (sx * 0.128, 0.020, 0.655), (sx * 0.116, -0.030, 0.040), 0.010, arm, steel)
        make_sweep(f"Armature_Arm_{'L' if sx < 0 else 'R'}",
                   [(sx * 0.33, 0.018, 1.325), (sx * 0.405, 0.0, 1.115), (sx * 0.452, -0.038, 0.865)],
                   [0.011, 0.011, 0.010], arm, steel, sides=10, subdiv=2, lump=0.0, seed=1.0)
    for z, ax, ay in ((0.645, 0.240, 0.170), (0.935, 0.248, 0.190),
                      (1.225, 0.286, 0.214), (1.360, 0.304, 0.223)):
        make_elliptic_torus(f"Armature_Hoop_{int(z * 100)}", (0, 0.016, z), ax, ay,
                            0.008, 0.008, arm, steel, seg_major=48, seg_minor=8,
                            seed=z, lump=0.0)
    for k, (z0, z1) in enumerate(((0.645, 0.935), (0.935, 1.225), (1.225, 1.36))):
        for sx in (-1, 1):
            simple_rod(f"Armature_Brace_{k}_{sx}", (sx * 0.09, 0.022, z0), (sx * 0.16, 0.022, z1),
                       0.006, arm, steel, sides=8)

    # ---- red tinsel coat body ------------------------------------------------
    coat = make_loft("Coat_Core", COAT_PROFILE, core, M["Core_Red"], segments=76,
                     subdiv=4, seed=1.3, lump=0.030)
    add_fuzz("Fuzz_Coat", coat, 14500, M["Fiber_Red"], fuzz, length=(0.020, 0.041),
             width=(0.0025, 0.0042), seed=101, normal_bias=1.0, spread=0.56,
             droop=0.34, guard_frac=0.08, curl=0.18, lateral=0.0025)
    add_leds("LED_Coat_Red", coat, 560, M["LED_Red"], leds, radius=0.0066,
             offset=0.026, seed=111, predicate=lambda c, n: n.z > -0.75)

    # ---- sleeves and bright cool-white cuffs ---------------------------------
    sleeve_specs = []
    for sx in (-1, 1):
        tag = "L" if sx < 0 else "R"
        pts = [(sx * 0.292, 0.008, 1.325), (sx * 0.345, 0.002, 1.248),
               (sx * 0.396, -0.010, 1.128), (sx * 0.428, -0.026, 1.008),
               (sx * 0.446, -0.038, 0.905), (sx * 0.452, -0.042, 0.848)]
        radii = [0.092, 0.098, 0.090, 0.086, 0.084, 0.078]
        slv = make_sweep(f"Sleeve_{tag}_Core", pts, radii, core, M["Core_Red"],
                         sides=28, subdiv=4, seed=22 + sx, lump=0.032)
        add_fuzz(f"Fuzz_Sleeve_{tag}", slv, 4100, M["Fiber_Red"], fuzz,
                 length=(0.020, 0.040), width=(0.0025, 0.0041), seed=120 + sx,
                 normal_bias=1.0, spread=0.58, droop=0.38, guard_frac=0.07, lateral=0.0025)
        add_leds(f"LED_Sleeve_{tag}_Red", slv, 142, M["LED_Red"], leds,
                 radius=0.0065, offset=0.025, seed=130 + sx)

        axis = Vector((sx * 0.054, -0.018, -0.16)).normalized()
        rot = axis.to_track_quat("Z", "Y").to_matrix()
        cuff = make_circular_torus(f"Cuff_{tag}_Core", (sx * 0.449, -0.038, 0.886),
                                   0.067, 0.034, core, M["Core_White"], rotation=rot,
                                   seg_major=64, seg_minor=14, seed=31 + sx, lump=0.055)
        add_fuzz(f"Fuzz_Cuff_{tag}", cuff, 1850, M["Fiber_White"], fuzz,
                 length=(0.017, 0.033), width=(0.0028, 0.0045), seed=140 + sx,
                 normal_bias=1.0, spread=0.50, droop=0.28, guard_frac=0.06, curl=0.15, lateral=0.002)
        add_leds(f"LED_Cuff_{tag}_Cool", cuff, 54, M["LED_Cool"], leds,
                 radius=0.0065, offset=0.025, seed=150 + sx)
        sleeve_specs.append((tag, slv, cuff))

    # ---- white tinsel trim: hem, belt band, collar ---------------------------
    hem = make_elliptic_torus("HemBand_Core", (0, 0.010, 0.603), 0.338, 0.254,
                              0.038, 0.056, core, M["Core_White"], seg_major=112,
                              seg_minor=16, seed=4.2, lump=0.05)
    add_fuzz("Fuzz_Hem", hem, 5200, M["Fiber_White"], fuzz, length=(0.018, 0.036),
             width=(0.0028, 0.0046), seed=161, normal_bias=1.0, spread=0.52,
             droop=0.42, guard_frac=0.08, guard_len=1.25, curl=0.18, lateral=0.002)
    add_leds("LED_Hem_Cool", hem, 124, M["LED_Cool"], leds, radius=0.0067,
             offset=0.026, seed=171)

    belt = make_elliptic_torus("BeltBand_Core", (0, 0.008, 0.938), 0.284, 0.228,
                               0.034, 0.042, core, M["Core_White"], seg_major=100,
                               seg_minor=14, seed=5.7, lump=0.05)
    add_fuzz("Fuzz_Belt", belt, 2900, M["Fiber_White"], fuzz, length=(0.016, 0.032),
             width=(0.0028, 0.0045), seed=181, normal_bias=1.0, spread=0.50,
             droop=0.22, guard_frac=0.06, curl=0.15, lateral=0.002)
    add_leds("LED_Belt_Cool", belt, 86, M["LED_Cool"], leds, radius=0.0066,
             offset=0.024, seed=191)

    collar = make_elliptic_torus("Collar_Core", (0, 0.008, 1.448), 0.154, 0.145,
                                 0.040, 0.040, core, M["Core_White"], seg_major=84,
                                 seg_minor=14, seed=6.4, lump=0.055)
    add_fuzz("Fuzz_Collar", collar, 2600, M["Fiber_White"], fuzz, length=(0.017, 0.033),
             width=(0.0028, 0.0045), seed=201, normal_bias=1.0, spread=0.50,
             droop=0.30, guard_frac=0.06, curl=0.15, lateral=0.002)
    add_leds("LED_Collar_Cool", collar, 72, M["LED_Cool"], leds, radius=0.0066,
             offset=0.025, seed=211)

    # ---- white placket strip and fluffy pom-pom buttons ----------------------
    ctrl, rad = [], []
    zs = [0.628 + (1.428 - 0.628) * k / 28.0 for k in range(29)]
    for z in zs:
        ctrl.append((0.0, coat_front_y(z) - 0.008, z))
        rad.append((0.028, 0.043))
    placket = make_sweep("Placket_Core", ctrl, rad, core, M["Core_White"], sides=22,
                         subdiv=1, seed=7.3, lump=0.045, ref_normal=(0, 1, 0))
    add_fuzz("Fuzz_Placket", placket, 2600, M["Fiber_White"], fuzz,
             length=(0.015, 0.029), width=(0.0028, 0.0044), seed=221,
             normal_bias=1.0, spread=0.48, droop=0.28, guard_frac=0.05, curl=0.16, lateral=0.002)
    add_leds("LED_Placket_Cool", placket, 84, M["LED_Cool"], leds, radius=0.0062,
             offset=0.022, seed=231)

    for bi, (bz, sx, sy, sz) in enumerate(((1.275, 0.061, 0.038, 0.052),
                                           (1.172, 0.057, 0.036, 0.048))):
        bc = (0.0, coat_front_y(bz) - 0.034, bz)
        btn = ellipsoid_mesh(f"Button_{bi + 1}_Core", bc, (sx, sy, sz), core,
                             M["Core_White"], rings=20, segs=28, lump=0.055, seed=8.0 + bi)
        orient_outward(btn, bc)
        add_fuzz(f"Fuzz_Button_{bi + 1}", btn, 1400, M["Fiber_White"], fuzz,
                 length=(0.016, 0.030), width=(0.0027, 0.0043), seed=241 + bi,
                 normal_bias=1.0, spread=0.52, droop=0.25, guard_frac=0.05, curl=0.16, lateral=0.002)
        add_leds(f"LED_Button_{bi + 1}_Cool", btn, 18, M["LED_Cool"], leds,
                 radius=0.0062, offset=0.024, seed=251 + bi)

    # ---- red hood shell, white ruff, gold inner halo ring --------------------
    def hood_keep(d):
        opening = (d.y < 0.02) and ((d.x / 0.66) ** 2 + ((d.z + 0.095) / 0.84) ** 2 < 1.0)
        return not opening

    hood_center = (0.0, 0.012, 1.635)
    hood = ellipsoid_mesh("Hood_Shell_Core", hood_center, (0.190, 0.174, 0.185), core,
                          M["Core_Red"], rings=32, segs=60, keep_fn=hood_keep,
                          lump=0.018, seed=9.1)
    orient_outward(hood, hood_center)
    add_fuzz("Fuzz_Hood_Shell", hood, 7200, M["Fiber_Red"], fuzz,
             length=(0.020, 0.040), width=(0.0025, 0.0041), seed=261,
             normal_bias=1.0, spread=0.56, droop=0.34, guard_frac=0.07, lateral=0.0025, curl=0.18)
    add_leds("LED_Hood_Shell_Red", hood, 176, M["LED_Red"], leds, radius=0.0065,
             offset=0.025, seed=271)

    rim = make_elliptic_torus("HoodRim_Core", (0, -0.140, 1.615), 0.145, 0.168,
                              0.034, 0.038, core, M["Core_White"],
                              axis_x=(1, 0, 0), axis_y=(0, 0, 1), seg_major=96,
                              seg_minor=14, seed=10.2, lump=0.05)
    add_fuzz("Fuzz_Hood_Rim", rim, 5000, M["Fiber_White"], fuzz, length=(0.016, 0.032),
             width=(0.0028, 0.0046), seed=281, normal_bias=1.1, spread=0.48,
             droop=0.22, guard_frac=0.07, guard_len=1.22, curl=0.15, lateral=0.002)
    def ring_outer(c, n, ax, az, rmin=0.985):
        rr = math.sqrt((c.x / ax) ** 2 + ((c.z - 1.615) / az) ** 2)
        return rr > rmin

    add_leds("LED_Hood_Rim_Cool", rim, 168, M["LED_Cool"], leds, radius=0.0064,
             offset=0.025, seed=291, lateral_jitter=0.011,
             predicate=lambda c, n: ring_outer(c, n, 0.145, 0.168))

    gold_ring = make_elliptic_torus("HoodGoldLining_Core", (0, -0.168, 1.615),
                                    0.115, 0.139, 0.015, 0.015, core, M["Core_Gold"],
                                    axis_x=(1, 0, 0), axis_y=(0, 0, 1), seg_major=76,
                                    seg_minor=10, seed=11.6, lump=0.04)
    add_fuzz("Fuzz_Hood_GoldLining", gold_ring, 1400, M["Fiber_Gold"], fuzz,
             length=(0.015, 0.027), width=(0.0024, 0.0036), seed=301,
             normal_bias=0.95, spread=0.42, droop=0.18, guard_frac=0.0, curl=0.14, lateral=0.002)
    # a hand-spaced string of warm bulbs tracing the inner lip just outside the face
    add_ellipse_leds("LED_Hood_GoldHalo_2800K", (0.0, -0.1845, 1.615), 0.1005, 0.1245,
                     50, M["LED_Gold"], leds, radius=0.0058, seed=311,
                     radial_jitter=0.010, depth_jitter=0.006)

    # ---- floppy red Santa hat with white brim and pom-pom --------------------
    hat_path = [(0.000, 0.016, 1.774), (0.000, 0.016, 1.796), (0.018, 0.014, 1.809),
                (0.056, 0.011, 1.811), (0.104, 0.008, 1.799), (0.160, 0.004, 1.776),
                (0.218, 0.000, 1.742), (0.260, -0.004, 1.709)]
    hat_radii = [(0.126, 0.118), (0.118, 0.110), (0.105, 0.098), (0.091, 0.085),
                 (0.077, 0.072), (0.061, 0.057), (0.044, 0.041), (0.029, 0.027)]
    crown = make_sweep("Hat_Crown_Core", hat_path, hat_radii, core, M["Core_Red"],
                       sides=30, subdiv=5, seed=12.4, lump=0.032, ref_normal=(0, 1, 0))
    add_fuzz("Fuzz_Hat_Crown", crown, 4600, M["Fiber_Red"], fuzz,
             length=(0.020, 0.038), width=(0.0025, 0.0041), seed=321,
             normal_bias=1.0, spread=0.56, droop=0.32, guard_frac=0.07, curl=0.18, lateral=0.0025)
    add_leds("LED_Hat_Crown_Red", crown, 138, M["LED_Red"], leds, radius=0.0064,
             offset=0.024, seed=331)

    brim = make_elliptic_torus("HatBrim_Core", (0, 0.014, 1.794), 0.145, 0.138,
                               0.035, 0.036, core, M["Core_White"], seg_major=96,
                               seg_minor=14, seed=13.1, lump=0.05)
    add_fuzz("Fuzz_Hat_Brim", brim, 4800, M["Fiber_White"], fuzz,
             length=(0.016, 0.032), width=(0.0027, 0.0045), seed=341,
             normal_bias=1.05, spread=0.50, droop=0.28, guard_frac=0.07, guard_len=1.22,
             curl=0.17, lateral=0.002)
    add_leds("LED_Hat_Brim_Cool", brim, 98, M["LED_Cool"], leds, radius=0.0066,
             offset=0.026, seed=351)

    pom_center = (0.286, -0.008, 1.680)
    pom = ellipsoid_mesh("HatPom_Core", pom_center, (0.053, 0.052, 0.050), core,
                         M["Core_White"], rings=20, segs=28, lump=0.06, seed=13.9)
    orient_outward(pom, pom_center)
    add_fuzz("Fuzz_Hat_Pom", pom, 1900, M["Fiber_White"], fuzz,
             length=(0.018, 0.031), width=(0.0027, 0.0044), seed=361,
             normal_bias=1.0, spread=0.56, droop=0.2, guard_frac=0.04, curl=0.14, lateral=0.002)
    add_leds("LED_Hat_Pom_Cool", pom, 32, M["LED_Cool"], leds, radius=0.0064,
             offset=0.026, seed=371)

    # ---- straight cool-white tinsel legs (dense pins) ------------------------
    for sx in (-1, 1):
        tag = "L" if sx < 0 else "R"
        prof = [(0.232, 0.068, 0.073, 0.000, sx * 0.129),
                (0.320, 0.071, 0.076, 0.002, sx * 0.130),
                (0.450, 0.073, 0.077, 0.004, sx * 0.131),
                (0.580, 0.074, 0.077, 0.004, sx * 0.131),
                (0.675, 0.073, 0.076, 0.004, sx * 0.131)]
        leg = make_loft(f"Leg_{tag}_Core", prof, core, M["Core_White"], segments=36,
                        subdiv=4, seed=14.3 + sx, lump=0.028)
        add_fuzz(f"Fuzz_Leg_{tag}", leg, 3700, M["Fiber_White"], fuzz,
                 length=(0.017, 0.034), width=(0.0028, 0.0045), seed=381 + sx,
                 normal_bias=1.0, spread=0.50, droop=0.24, guard_frac=0.06, curl=0.15, lateral=0.002)
        add_leds(f"LED_Leg_{tag}_Cool", leg, 108, M["LED_Cool"], leds, radius=0.0065,
                 offset=0.024, seed=391 + sx)

    # ---- gold LED boots ------------------------------------------------------
    for sx in (-1, 1):
        tag = "L" if sx < 0 else "R"
        cx = sx * 0.114
        parts = [
            ((cx, -0.018, 0.155), (0.060, 0.067, 0.103)),   # shaft
            ((cx, -0.050, 0.086), (0.060, 0.078, 0.062)),   # instep
            ((cx, -0.110, 0.070), (0.061, 0.106, 0.054)),   # foot
            ((cx, -0.164, 0.072), (0.055, 0.072, 0.049)),   # rounded toe
            ((cx, 0.006, 0.095), (0.055, 0.058, 0.072)),    # heel
        ]
        boot = voxel_union(f"Boot_{tag}_Core", parts, 0.0065, 2, core, M["Core_Gold"],
                           seed=15.2 + sx, lump=0.010)
        # dark rubber outsole under the tinsel boot
        ellipsoid_mesh(f"Boot_{tag}_Sole", (cx, -0.088, 0.023), (0.069, 0.156, 0.021),
                       core, M["BootSole"], rings=14, segs=28)
        add_fuzz(f"Fuzz_Boot_{tag}", boot, 4500, M["Fiber_Gold"], fuzz,
                 length=(0.019, 0.037), width=(0.0026, 0.0043), seed=401 + sx,
                 normal_bias=1.0, spread=0.52, droop=0.28, guard_frac=0.06, curl=0.16, lateral=0.002)
        add_leds(f"LED_Boot_{tag}_Gold", boot, 146, M["LED_Gold"], leds, radius=0.0064,
                 offset=0.023, seed=411 + sx)


def build_human(c_human, M):
    body = make_col("02a_Torso_Neck", c_human)
    headc = make_col("02b_Head_Face", c_human)
    hair = make_col("02c_Hair_Glasses", c_human)
    shoes = make_col("02d_Sneakers", c_human)

    # ---- dark shirt shoulders & neck inside the prop ------------------------
    ellipsoid_mesh("Human_Shoulders_Shirt", (0.0, -0.005, 1.395), (0.245, 0.135, 0.085),
                   body, M["Shirt"], rings=18, segs=36)
    make_elliptic_torus("Human_Shirt_MockNeck", (0.0, -0.035, 1.474), 0.060, 0.060,
                        0.013, 0.022, body, M["Shirt"], seg_major=48, seg_minor=10,
                        seed=20.5, lump=0.03)
    make_loft("Human_Neck", [(1.445, 0.058, 0.060, -0.038), (1.490, 0.056, 0.058, -0.040),
                             (1.560, 0.054, 0.056, -0.045)], body, M["Skin"],
              segments=36, subdiv=4, seed=20.0, lump=0.012, cap_bottom=True, cap_top=True)

    # ---- head: voxel-fused sculpt of overlapping ellipsoids ------------------
    local_parts = [
        ((0.000, 0.012, 0.028), (0.083, 0.090, 0.100)),   # cranium
        ((0.000, 0.032, 0.004), (0.077, 0.074, 0.083)),   # back of skull
        ((0.000, -0.022, -0.018), (0.073, 0.075, 0.079)),  # face mass
        ((0.000, -0.040, -0.064), (0.060, 0.060, 0.043)),  # jaw
        ((0.000, -0.078, -0.086), (0.032, 0.026, 0.021)),  # chin
        ((0.050, -0.063, -0.030), (0.030, 0.025, 0.031)),  # cheek R
        ((-0.050, -0.063, -0.030), (0.030, 0.025, 0.031)),  # cheek L
        ((0.031, -0.079, 0.036), (0.036, 0.020, 0.014)),   # brow ridge R
        ((-0.031, -0.079, 0.036), (0.036, 0.020, 0.014)),  # brow ridge L
        ((0.066, -0.030, 0.012), (0.025, 0.040, 0.048)),   # temple R
        ((-0.066, -0.030, 0.012), (0.025, 0.040, 0.048)),  # temple L
        ((0.000, -0.095, 0.006), (0.012, 0.017, 0.035)),   # nose bridge
        ((0.000, -0.108, -0.010), (0.0155, 0.019, 0.026)),  # nose mid
        ((0.000, -0.114, -0.028), (0.019, 0.020, 0.016)),  # nose tip
        ((0.0165, -0.106, -0.034), (0.0115, 0.0135, 0.0095)),  # nose wing R
        ((-0.0165, -0.106, -0.034), (0.0115, 0.0135, 0.0095)),  # nose wing L
        ((0.085, 0.005, -0.010), (0.014, 0.022, 0.033)),   # ear R
        ((-0.085, 0.005, -0.010), (0.014, 0.022, 0.033)),  # ear L'
    ]
    world_parts = [(P(*c), s) for c, s in local_parts]
    head = voxel_union("Human_Head_Sculpt", world_parts, 0.0030, 5, headc, M["Skin"], seed=21.0)

    # ---- eyes ----------------------------------------------------------------
    for sx, tag in ((-1, "L"), (1, "R")):
        ex = sx * 0.031
        eye_c = P(ex, -0.082, 0.015)
        ellipsoid_mesh(f"Eye_{tag}_Sclera", eye_c, (0.0130, 0.0107, 0.0112),
                       headc, M["Sclera"], rings=20, segs=28)
        # converge slightly toward the camera
        ix = ex - sx * 0.0008
        ellipsoid_mesh(f"Eye_{tag}_Iris", P(ix, -0.0928, 0.0150), (0.0060, 0.0013, 0.0060),
                       headc, M["Iris"], rings=14, segs=24)
        ellipsoid_mesh(f"Eye_{tag}_Pupil", P(ix, -0.0939, 0.0150), (0.0028, 0.0012, 0.0028),
                       headc, M["Pupil"], rings=12, segs=20)
        ellipsoid_mesh(f"Eye_{tag}_Catchlight", P(ix - 0.0022, -0.0949, 0.0182),
                       (0.00135, 0.0008, 0.00135), headc, M["Catchlight"], rings=8, segs=12)
        # eyelid hoods, sculpted over the sclera
        ellipsoid_mesh(f"Eyelid_{tag}_Upper", P(ex, -0.0860, 0.0252), (0.0170, 0.0108, 0.0052),
                       headc, M["Skin"], rings=14, segs=24)
        ellipsoid_mesh(f"Eyelid_{tag}_Lower", P(ex, -0.0852, 0.0048), (0.0162, 0.0102, 0.0034),
                       headc, M["Skin"], rings=12, segs=24)
        ellipsoid_mesh(f"Eyelid_{tag}_InnerCorner", P(ex - sx * 0.0135, -0.0865, 0.0148),
                       (0.0040, 0.0075, 0.0062), headc, M["Skin"], rings=10, segs=16)
        ellipsoid_mesh(f"Eyelid_{tag}_OuterCorner", P(ex + sx * 0.0140, -0.0855, 0.0150),
                       (0.0042, 0.0075, 0.0065), headc, M["Skin"], rings=10, segs=16)

        # eyebrows: tapered tubes following the brow ridge
        brow_pts = [P(sx * 0.011, -0.0935, 0.0468), P(sx * 0.030, -0.0978, 0.0508),
                    P(sx * 0.054, -0.0928, 0.0462)]
        make_sweep(f"Eyebrow_{tag}", brow_pts, [(0.0030, 0.0026), (0.0042, 0.0036),
                                               (0.0026, 0.0022)],
                   headc, M["Brow"], sides=10, subdiv=4, lump=0.0, seed=30.0 + sx,
                   ref_normal=(0, 0, 1))

    # ---- lips, mouth line, nostrils -----------------------------------------
    for sx, tag in ((-1, "L"), (1, "R")):
        ellipsoid_mesh(f"Lip_{tag}_Upper", P(sx * 0.0112, -0.1008, -0.0586),
                       (0.0156, 0.0069, 0.0040), headc, M["Lips"], rings=12, segs=24)
        ellipsoid_mesh(f"Lip_{tag}_Corner", P(sx * 0.0235, -0.0958, -0.0648),
                       (0.0048, 0.0045, 0.0022), headc, M["MouthLine"], rings=8, segs=14)
        ellipsoid_mesh(f"Nostril_{tag}", P(sx * 0.0105, -0.1185, -0.0395),
                       (0.0046, 0.0046, 0.0025), headc, M["Nostril"], rings=8, segs=14)
    ellipsoid_mesh("Lip_CupidsBow", P(0.0, -0.1020, -0.0609), (0.0078, 0.0067, 0.0035),
                   headc, M["Lips"], rings=10, segs=20)
    ellipsoid_mesh("Lip_Lower", P(0.0, -0.1015, -0.0692), (0.0215, 0.0080, 0.0051),
                   headc, M["Lips"], rings=14, segs=28)
    ellipsoid_mesh("Mouth_Line", P(0.0, -0.1063, -0.0644), (0.0235, 0.0018, 0.0009),
                   headc, M["MouthLine"], rings=8, segs=24)

    # ---- dark hair cap, quiff tufts and sideburns ----------------------------
    def hair_keep(d):
        # keep the top and back/sides; open only the forehead and face below the hairline
        return d.z > 0.08 or d.y > -0.02

    cap = ellipsoid_mesh("Hair_Cap", P(0.0, 0.018, 0.050), (0.090, 0.099, 0.078),
                         hair, M["Hair"], rings=26, segs=44, keep_fn=hair_keep,
                         lump=0.010, seed=31.5)
    add_hair_tufts("Hair_Quiff_Tufts", cap, 860, M["HairTuft"], hair, seed=71,
                   length=(0.026, 0.048), width=(0.0044, 0.0070), head_y=HEAD_Y)
    for sx, tag in ((-1, "L"), (1, "R")):
        ellipsoid_mesh(f"Hair_Sideburn_{tag}", P(sx * 0.0800, -0.041, -0.013),
                       (0.0070, 0.0200, 0.0310), hair, M["Hair"], rings=14, segs=20,
                       lump=0.012, seed=32.0 + sx)
        ellipsoid_mesh(f"Hair_Temple_{tag}", P(sx * 0.0770, -0.025, 0.042),
                       (0.0130, 0.0360, 0.0340), hair, M["Hair"], rings=14, segs=22,
                       lump=0.012, seed=33.0 + sx)

    # ---- black-rimmed glasses ------------------------------------------------
    gy = -0.1180
    rim_splines = []
    for sx in (-1, 1):
        pts2d = rounded_loop_points(sx * 0.0330, gy, 0.0160, 0.0260, 0.0188, 0.0105,
                                    steps=9)
        rim_splines.append([P(*q) for q in pts2d])
    rims = make_curve_tube("Glasses_Frame_Rims", rim_splines, 0.0030, hair, M["Frames"],
                           cyclic=True, bevel_resolution=3, resolution_u=10)
    bridge_pts = [P(-0.0072, gy, 0.0220), P(-0.0040, gy - 0.0035, 0.0270),
                  P(0.0040, gy - 0.0035, 0.0270), P(0.0072, gy, 0.0220)]
    make_curve_tube("Glasses_Bridge", [bridge_pts], 0.0030, hair, M["Frames"],
                    cyclic=False, bevel_resolution=3, resolution_u=10)
    temple_splines = []
    for sx in (-1, 1):
        temple_splines.append([P(sx * 0.0590, gy + 0.002, 0.0210),
                               P(sx * 0.0710, gy + 0.013, 0.0215),
                               P(sx * 0.0860, -0.070, 0.0220),
                               P(sx * 0.0895, -0.022, 0.0180),
                               P(sx * 0.0880, 0.008, 0.0030),
                               P(sx * 0.0850, 0.018, -0.0080)])
    make_curve_tube("Glasses_Temples", temple_splines, 0.0027, hair, M["Frames"],
                    cyclic=False, bevel_resolution=2, resolution_u=9)
    # hinges (small bright pins on the outer front corners)
    for sx in (-1, 1):
        hc = P(sx * 0.0596, gy + 0.0008, 0.0228)
        ellipsoid_mesh(f"Glasses_Hinge_{'L' if sx < 0 else 'R'}", hc,
                       (0.0022, 0.0030, 0.0032), hair, M["Hinge"], rings=8, segs=12)

    # lenses: thin single-surface rounded rectangles, transparent/glossy mix
    for sx, tag in ((-1, "L"), (1, "R")):
        pts2d = rounded_loop_points(sx * 0.0330, gy + 0.0006, 0.0160, 0.0241, 0.0169, 0.0093,
                                    steps=8)
        verts = [P(*q) for q in pts2d]
        n = len(verts)
        lens = add_mesh_obj(f"Glasses_Lens_{tag}", verts, [tuple(range(n))], hair, M["Lens"])
        lens.data.polygons[0].use_smooth = False

    # ---- white sneakers peeking out under / beside the gold boots ------------
    for sx, tag in ((-1, "L"), (1, "R")):
        x = sx * 0.232
        cy = 0.038
        # chunky rubber sole (super-ellipse loft)
        sole_prof = [(0.004, 0.040, 0.091, cy, x), (0.010, 0.049, 0.101, cy, x),
                     (0.024, 0.053, 0.104, cy, x), (0.035, 0.050, 0.100, cy, x),
                     (0.040, 0.044, 0.094, cy, x)]
        sole = make_loft(f"Sneaker_{tag}_Sole", sole_prof, shoes, M["SneakerSole"],
                         segments=40, subdiv=3, seed=40.2 + sx, lump=0.012)
        # upper: fused rounded panels
        upper_parts = [
            ((x, 0.036, 0.074), (0.046, 0.088, 0.036)),   # main upper
            ((x, -0.030, 0.062), (0.044, 0.058, 0.030)),  # toe box
            ((x, 0.090, 0.083), (0.041, 0.046, 0.043)),   # heel counter
            ((x, 0.018, 0.105), (0.027, 0.046, 0.013)),   # tongue
            ((x, 0.040, 0.080), (0.047, 0.062, 0.038)),   # quarter panels
        ]
        voxel_union(f"Sneaker_{tag}_Upper", upper_parts, 0.0040, 2, shoes,
                    M["SneakerUpper"], seed=41.0 + sx, lump=0.005)
        # padded ankle collar
        make_elliptic_torus(f"Sneaker_{tag}_Collar", (x, 0.064, 0.109),
                            0.034, 0.044, 0.010, 0.010, shoes, M["SneakerCollar"],
                            seg_major=40, seg_minor=10, seed=42.0 + sx, lump=0.03)
        # laces across the tongue
        for li in range(4):
            ly = -0.006 + li * 0.0165
            lz = 0.1105 + li * 0.0038
            simple_rod(f"Sneaker_{tag}_Lace_{li + 1}", (x - 0.026, ly, lz - 0.002),
                       (x + 0.026, ly, lz - 0.002), 0.0030, shoes, M["SneakerLace"], sides=10)
        # three grey side stripes on the outer quarter
        xr = x + sx * 0.0475
        stripes = []
        for si in range(3):
            yy = -0.004 + si * 0.019
            stripes.append(([(xr, yy, 0.047), (xr + sx * 0.002, yy + 0.016, 0.064),
                             (xr + sx * 0.001, yy + 0.035, 0.100)], [0.0042, 0.0044, 0.0034]))
        join_smooth_tubes(f"Sneaker_{tag}_OuterStripes", stripes, shoes, M["SneakerStripe"],
                          sides=10, subdiv=4, seed=43.0 + sx)
        # toe-cap seam
        seam = []
        for k in range(7):
            t = k / 6.0
            ang = math.pi * t
            seam.append((x - math.cos(ang) * 0.039, -0.050, 0.070 + math.sin(ang) * 0.027))
        make_curve_tube(f"Sneaker_{tag}_ToeSeam", [seam], 0.0018, shoes, M["SneakerCollar"],
                        cyclic=False, bevel_resolution=1, resolution_u=6)
        # heel pull tab
        ellipsoid_mesh(f"Sneaker_{tag}_HeelTab", (x, 0.131, 0.111),
                       (0.012, 0.006, 0.018), shoes, M["SneakerStripe"], rings=10, segs=16)


def build_stage_and_street(c_stage, c_env, M, c_lights):
    # ---- low pale-painted plywood platform ----------------------------------
    plat = bevel_box("Platform_PaintedPlywood", (0.0, 0.020, -0.055),
                     (1.40, 0.92, 0.110), c_stage, M["Platform"],
                     bevel_width=0.011, bevel_segments=3)
    # corner + mid screws on the top face
    for sx in (-1, 1):
        for yy in (-0.36, 0.40):
            simple_rod(f"Platform_Screw_{sx}_{yy:+.2f}",
                       (sx * 0.635, yy, -0.006), (sx * 0.635, yy, 0.003),
                       0.011, c_stage, M["Screw"], sides=16)
    # ---- asphalt street ------------------------------------------------------
    add_mesh_obj("Street_Asphalt",
                 [(-30, -30, -0.100), (30, -30, -0.100), (30, 30, -0.100), (-30, 30, -0.100)],
                 [(0, 1, 2, 3)], c_env, M["Asphalt"], smooth=True)

    # ---- raised sidewalk in front of the arcade ------------------------------
    bevel_box("Sidewalk_Slab", (0.0, 7.26, -0.060), (34.0, 8.10, 0.080),
              c_env, M["Concrete"], bevel_width=0.018, bevel_segments=2)
    bevel_box("Sidewalk_Curb", (0.0, 3.20, -0.064), (34.0, 0.13, 0.104),
              c_env, M["Column"], bevel_width=0.012, bevel_segments=2)

    # ---- arcade / building behind the figure ---------------------------------
    bevel_box("Building_Facade_Wall", (0.0, 11.36, 3.50), (26.0, 0.60, 7.04),
              c_env, M["Facade"], bevel_width=0.02, bevel_segments=2)
    col_xs = [-6.20, -4.80, -3.42, -2.04, 2.04, 3.42, 4.80, 6.20]
    for i, x in enumerate(col_xs):
        bevel_box(f"Building_Column_{i + 1:02d}_Shaft", (x, 10.68, 2.74),
                  (0.44, 0.64, 5.52), c_env, M["Column"], bevel_width=0.024, bevel_segments=2)
        bevel_box(f"Building_Column_{i + 1:02d}_Plinth", (x, 10.66, 0.22),
                  (0.58, 0.80, 0.48), c_env, M["Column"], bevel_width=0.020, bevel_segments=2)
        bevel_box(f"Building_Column_{i + 1:02d}_Capital", (x, 10.66, 5.58),
                  (0.60, 0.82, 0.28), c_env, M["Column"], bevel_width=0.022, bevel_segments=2)
    # entablature / lintel running above the colonnade
    bevel_box("Building_Entablature", (0.0, 10.58, 5.88), (26.0, 0.98, 0.38),
              c_env, M["Column"], bevel_width=0.03, bevel_segments=2)
    bevel_box("Building_UpperFrieze", (0.0, 10.70, 6.35), (26.0, 0.74, 0.60),
              c_env, M["Facade"], bevel_width=0.025, bevel_segments=2)

    # deep dark recess + tall doorway directly behind the figure
    bevel_box("Arcade_Recess_Backwall", (0.0, 10.98, 2.90), (3.05, 0.08, 5.84),
              c_env, M["Facade"], bevel_width=0.0, bevel_segments=1)
    bevel_box("Arcade_DoubleDoor", (0.0, 10.925, 1.73), (2.32, 0.08, 3.42),
              c_env, M["Door"], bevel_width=0.015, bevel_segments=2)
    # transom window above the door
    bevel_box("Arcade_Transom", (0.0, 10.92, 3.86), (2.32, 0.07, 0.82),
              c_env, M["Door"], bevel_width=0.012, bevel_segments=2)
    # dark iron grille bars over the door (very soft in bokeh)
    tubes = []
    for gx in [(-1.02 + 0.17 * k) for k in range(13)]:
        tubes.append(([(gx, 10.865, 0.08), (gx, 10.865, 3.42)], [0.020, 0.020]))
    for gz in (0.72, 1.55, 2.38, 3.18):
        tubes.append(([(-1.08, 10.85, gz), (1.08, 10.85, gz)], [0.022, 0.022]))
    join_smooth_tubes("Arcade_Iron_Grille", tubes, c_env, M["Iron"], sides=8, subdiv=1, seed=50.0)
    # transom glazing bars
    tubes = []
    for gx in (-0.58, 0.0, 0.58):
        tubes.append(([(gx, 10.87, 3.47), (gx, 10.87, 4.26)], [0.022, 0.022]))
    tubes.append(([(-1.14, 10.865, 3.865), (1.14, 10.865, 3.865)], [0.024, 0.024]))
    join_smooth_tubes("Arcade_Transom_Bars", tubes, c_env, M["Iron"], sides=8, subdiv=1, seed=51.0)

    # far side piers / distant buildings for depth on the edges
    bevel_box("Street_FarBlock_Left", (-9.4, 12.8, 2.9), (4.4, 2.2, 5.9),
              c_env, M["Facade"], bevel_width=0.05, bevel_segments=2)
    bevel_box("Street_FarBlock_Right", (9.6, 12.4, 3.2), (4.6, 2.2, 6.5),
              c_env, M["Facade"], bevel_width=0.05, bevel_segments=2)

    # ---- classic streetlamp at left with warm glowing globe ------------------
    lamp_x, lamp_y, lamp_glob_z = -2.34, 7.86, 2.33
    simple_rod("StreetLamp_Pole", (lamp_x - 0.26, lamp_y + 0.06, -0.05),
               (lamp_x - 0.26, lamp_y + 0.06, 2.53), 0.045, c_env, M["Iron"], sides=16)
    bevel_box("StreetLamp_BasePlinth", (lamp_x - 0.26, lamp_y + 0.06, 0.18),
              (0.30, 0.30, 0.42), c_env, M["Iron"], bevel_width=0.03, bevel_segments=2)
    make_sweep("StreetLamp_Arm",
               [(lamp_x - 0.26, lamp_y + 0.06, 2.48), (lamp_x - 0.19, lamp_y + 0.03, 2.55),
                (lamp_x - 0.04, lamp_y, 2.55), (lamp_x, lamp_y, 2.49)],
               [0.034, 0.032, 0.030, 0.028], c_env, M["Iron"], sides=12, subdiv=3,
               lump=0.0, seed=52.0, ref_normal=(0, 1, 0))
    # lamp head
    make_loft("StreetLamp_Canopy",
              [(2.435, 0.135, 0.135, lamp_y, lamp_x), (2.455, 0.125, 0.125, lamp_y, lamp_x),
               (2.49, 0.070, 0.070, lamp_y, lamp_x), (2.52, 0.030, 0.030, lamp_y, lamp_x),
               (2.56, 0.014, 0.014, lamp_y, lamp_x)],
              c_env, M["Iron"], segments=28, subdiv=2, seed=53.0, lump=0.0)
    ellipsoid_mesh("StreetLamp_Globe", (lamp_x, lamp_y, lamp_glob_z),
                   (0.090, 0.090, 0.106), c_env, M["LampGlass"], rings=20, segs=28)
    ellipsoid_mesh("StreetLamp_Finial", (lamp_x, lamp_y, 2.585), (0.026, 0.026, 0.030),
                   c_env, M["Iron"], rings=10, segs=16)

    # distant second warm lamp (deeper bokeh at far left)
    lx2, ly2, lz2 = -4.55, 13.4, 2.78
    simple_rod("FarLamp_Pole", (lx2, ly2, -0.02), (lx2, ly2, lz2 + 0.15), 0.045, c_env,
               M["Iron"], sides=12)
    ellipsoid_mesh("FarLamp_Globe", (lx2, ly2, lz2), (0.11, 0.11, 0.125),
                   c_env, M["LampGlassFar"], rings=16, segs=24)
    # arcade sconces / tiny coloured bulbs for soft bokeh sparks
    warm_x = [-4.25, -3.25, 2.45, 3.55, 4.85]
    for i, sx in enumerate(warm_x):
        ellipsoid_mesh(f"Arcade_Sconce_{i + 1}", (sx, 10.36, 2.32 + 0.06 * (i % 2)),
                       (0.030, 0.030, 0.038), c_env, M["SconceWarm"], rings=10, segs=14)
    ellipsoid_mesh("Arcade_Sconce_Cool", (5.55, 10.36, 2.74), (0.030, 0.030, 0.038),
                   c_env, M["SconceCool"], rings=10, segs=14)


def add_area_light(name, loc, target, power, color, size, coll, shape="DISK", size_y=None):
    ld = bpy.data.lights.new(name, type="AREA")
    ld.energy = power
    ld.color = color[:3]
    ld.shape = shape
    ld.size = size
    if shape == "RECTANGLE" and size_y is not None:
        ld.size_y = size_y
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


def add_point_light(name, loc, power, color, radius, coll):
    ld = bpy.data.lights.new(name, type="POINT")
    ld.energy = power
    ld.color = color[:3]
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    coll.objects.link(ob)
    ob.location = loc
    return ob


def build_lights(c_lights, c_env):
    # Practical street lamps ----------------------------------------------------
    add_point_light("LIGHT_StreetLamp_Key", (-2.34, 7.86, 2.33), 300.0, (1.0, 0.50, 0.23),
                    0.15, c_lights)
    add_point_light("LIGHT_FarLamp_Fill", (-4.55, 13.4, 2.78), 105.0, (1.0, 0.55, 0.26),
                    0.18, c_lights)
    add_point_light("LIGHT_ArcadeWarm_Fill", (2.6, 9.6, 2.5), 20.0, (1.0, 0.52, 0.27),
                    0.35, c_lights)

    # Low warm / cold washes sculpt the soft arcade columns ----------------------
    add_area_light("LIGHT_BG_WarmWash", (0.0, 5.2, 3.6), (0.0, 10.7, 2.7), 125.0,
                   (1.0, 0.60, 0.38), 4.2, c_lights, shape="RECTANGLE", size_y=2.0)
    add_area_light("LIGHT_BG_CoolWash", (4.6, 5.0, 2.3), (1.2, 10.7, 2.6), 44.0,
                   (0.40, 0.54, 0.92), 3.2, c_lights, shape="DISK")
    # warm / cool grazes that make the two columns flanking the figure readable in bokeh
    add_area_light("LIGHT_BG_ColumnWarmL", (-3.05, 6.7, 2.75), (-2.0, 10.68, 2.45), 100.0,
                   (1.0, 0.56, 0.34), 1.25, c_lights, shape="DISK")
    add_area_light("LIGHT_BG_ColumnCoolR", (3.25, 6.5, 2.65), (2.65, 10.68, 2.45), 70.0,
                   (0.40, 0.57, 1.0), 1.25, c_lights, shape="DISK")

    # Figure key / fill / rims — these make the LEDs read as real practicals -----
    add_area_light("LIGHT_Figure_CoolKey", (-1.05, -1.90, 1.72), (0.0, -0.12, 1.28), 24.0,
                   (0.68, 0.82, 1.0), 1.15, c_lights, shape="DISK")
    add_area_light("LIGHT_Figure_WarmKey", (1.05, -1.62, 1.36), (0.0, -0.15, 1.22), 13.0,
                   (1.0, 0.66, 0.42), 0.90, c_lights, shape="DISK")
    add_area_light("LIGHT_Figure_RedWash", (0.35, -2.25, 1.00), (0.0, -0.05, 1.02), 4.5,
                   (1.0, 0.085, 0.045), 1.20, c_lights, shape="DISK")
    add_area_light("LIGHT_Figure_CoolRim", (-1.28, 1.25, 2.20), (0.0, 0.02, 1.56), 45.0,
                   (0.52, 0.70, 1.0), 0.82, c_lights, shape="DISK")
    add_area_light("LIGHT_Figure_WarmRim", (1.32, 1.02, 1.82), (0.0, 0.02, 1.32), 20.0,
                   (1.0, 0.48, 0.21), 0.72, c_lights, shape="DISK")

    # Intimate practicals for face, shoes and platform bounce -------------------
    add_area_light("LIGHT_Face_SoftKey", (-0.30, -1.04, 1.76), (0.0, -0.17, 1.63), 7.2,
                   (1.0, 0.86, 0.74), 0.38, c_lights, shape="DISK")
    add_point_light("LIGHT_Hood_GoldGlow", (0.0, -0.31, 1.49), 0.50, (1.0, 0.58, 0.25),
                    0.055, c_lights)
    add_point_light("LIGHT_Platform_CoolBounce", (0.22, -0.52, 0.34), 2.2,
                    (0.68, 0.82, 1.0), 0.18, c_lights)
    add_point_light("LIGHT_Platform_GoldBounce", (-0.30, -0.36, 0.14), 1.2,
                    (1.0, 0.56, 0.20), 0.12, c_lights)
    add_area_light("LIGHT_Platform_UpBounce", (0.0, -1.20, 0.035), (0.0, -0.05, 1.15), 3.5,
                   (0.64, 0.78, 1.0), 0.95, c_lights, shape="DISK")


def look_at_quat(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def add_camera(name, loc, target, fstop, focus_point, coll, lens=50.0):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 36.0
    cd.sensor_width = 36.0
    cd.clip_start = 0.05
    cd.clip_end = 120.0
    cd.dof.use_dof = True
    cd.dof.aperture_fstop = fstop
    cd.dof.aperture_blades = 9
    cd.dof.aperture_rotation = 0.15
    ob = bpy.data.objects.new(name, cd)
    coll.objects.link(ob)
    ob.location = loc
    look_at_quat(ob, target)
    fwd = (Vector(target) - Vector(loc)).normalized()
    fp = Vector(focus_point) if focus_point is not None else Vector(target)
    cd.dof.focus_distance = max((fp - Vector(loc)).dot(fwd), 0.2)
    return ob


def build_cameras(c_cams):
    cams = {}
    cams["hero"] = add_camera("CAM_HeroFront_Front50mm",
                              (0.0, -3.95, 1.22), (0.0, 0.0, 0.97), 1.05,
                              (0.0, -0.22, 1.24), c_cams)
    cams["threequarter"] = add_camera("CAM_ThreeQuarter_50mm",
                                      (2.32, -3.46, 1.27), (-0.02, 0.0, 0.97), 1.15,
                                      (0.0, -0.14, 1.22), c_cams)
    cams["closeup"] = add_camera("CAM_HoodPortrait_50mm",
                                 (0.16, -1.40, 1.68), (0.055, -0.08, 1.68), 2.4,
                                 (0.0, -0.165, 1.635), c_cams)
    cams["lowangle"] = add_camera("CAM_LowAngle_50mm",
                                  (-1.35, -3.72, 0.74), (0.0, 0.0, 1.00), 1.25,
                                  (0.0, -0.12, 0.92), c_cams)
    cams["detail"] = add_camera("CAM_TrimDetail_50mm",
                                (0.46, -1.95, 0.78), (0.0, -0.03, 0.62), 3.2,
                                (0.08, -0.14, 0.44), c_cams)
    cams["armature"] = add_camera("CAM_ArmatureStudy_50mm",
                                  (2.26, -3.52, 1.26), (-0.02, 0.0, 0.97), 2.8,
                                  (0.0, -0.06, 1.10), c_cams)
    return cams


def make_fog_glow_compositor(scene):
    tree = bpy.data.node_groups.new("Comp_NightStreet_FogGlow", "CompositorNodeTree")
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = tree.nodes.new("CompositorNodeRLayers")
    rl.location = (-460, 0)
    gl = tree.nodes.new("CompositorNodeGlare")
    gl.name = "FOG_GLOW_Halation"
    gl.label = "Fog Glow · LED halation"
    gl.location = (-100, 0)
    gl.inputs["Type"].default_value = "Fog Glow"
    gl.inputs["Quality"].default_value = "High"
    gl.inputs["Threshold"].default_value = 0.95
    gl.inputs["Smoothness"].default_value = 0.30
    gl.inputs["Clamp"].default_value = False
    gl.inputs["Strength"].default_value = 0.82
    gl.inputs["Saturation"].default_value = 1.28
    gl.inputs["Size"].default_value = 0.82
    out = tree.nodes.new("NodeGroupOutput")
    out.location = (260, 0)
    tree.links.new(rl.outputs["Image"], gl.inputs["Image"])
    tree.links.new(gl.outputs["Image"], out.inputs[0])
    scene.compositing_node_group = tree
    scene.render.use_compositing = True
    # the group output is the composite; viewer is connected for optional live viewing
    try:
        viewer = tree.nodes.new("CompositorNodeViewer")
        viewer.location = (260, -160)
        tree.links.new(gl.outputs["Image"], viewer.inputs["Image"])
    except Exception:
        pass
    return tree


def setup_render(scene):
    addon_utils.enable("cycles", default_set=True)
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for dev in prefs.devices:
            dev.use = (dev.type == "METAL")
        scene.cycles.device = "GPU"
    except Exception as exc:  # pragma: no cover - CPU fallback for other hosts
        print("[render setup] GPU device setup failed, using CPU:", exc)
        scene.cycles.device = "CPU"

    cy = scene.cycles
    cy.samples = 128
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.018
    cy.adaptive_min_samples = 20
    cy.use_denoising = True
    cy.denoiser = "OPENIMAGEDENOISE"
    cy.use_light_tree = False
    cy.max_bounces = 8
    cy.diffuse_bounces = 4
    cy.glossy_bounces = 4
    cy.transmission_bounces = 6
    cy.transparent_max_bounces = 8
    cy.volume_bounces = 0
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.sample_clamp_indirect = 6.0
    cy.sample_clamp_direct = 0.0
    cy.blur_glossy = 0.5
    cy.film_transparent_glass = False

    r = scene.render
    r.resolution_x = 1280
    r.resolution_y = 1600
    r.resolution_percentage = 100
    r.film_transparent = False
    r.use_persistent_data = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 20
    r.filepath = "//renders/hero.png"
    try:
        r.compositor_device = "GPU"
    except Exception:
        pass

    vs = scene.view_settings
    vs.view_transform = "AgX"
    vs.look = "AgX - Punchy"
    vs.exposure = 0.10
    vs.gamma = 1.0
    scene.display_settings.display_device = "sRGB"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def world_setup(scene):
    world = bpy.data.worlds.new("WORLD_NightSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.0035, 0.0055, 0.012, 1.0)
    bg.inputs["Strength"].default_value = 0.14
    scene.world = world


def compute_figure_stats(c_fig):
    """Measure tinsel-figure height and LED counts from the generated data."""
    zmax = -1e9
    led_count = 0
    fibre_count = 0
    for ob in c_fig.all_objects:
        if ob.type not in {"MESH", "CURVE"}:
            continue
        if ob.name.startswith(("Armature_",)):
            continue
        led_count += int(ob.get("led_count", 0))
        fibre_count += int(ob.get("fibre_count", 0))
        # bounding boxes in world space (all figure objects are at identity)
        for corner in ob.bound_box:
            zmax = max(zmax, corner[2])
    return zmax, led_count, fibre_count


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Santa_Tinsel_PhotoOp"
    addon_utils.enable("cycles", default_set=True)
    setup_render(scene)
    world_setup(scene)

    c_fig = make_col("01_Santa_Tinsel_Figure", scene.collection)
    c_human = make_col("02_Human_Inside", scene.collection)
    c_stage = make_col("03_Platform_Stage", scene.collection)
    c_env = make_col("04_Night_Street_Environment", scene.collection)
    c_lights = make_col("05_Lighting_Rig", scene.collection)
    c_cams = make_col("06_Cameras", scene.collection)

    M = build_materials()
    build_figure(c_fig, M)
    build_human(c_human, M)
    build_stage_and_street(c_stage, c_env, M, c_lights)
    build_lights(c_lights, c_env)
    cams = build_cameras(c_cams)
    make_fog_glow_compositor(scene)
    scene.camera = cams["hero"]

    zmax, led_count, fibre_count = compute_figure_stats(c_fig)
    scene["figure_top_z_m"] = round(float(zmax), 3)
    scene["led_bulb_count"] = led_count
    scene["tinsel_fibre_count"] = fibre_count
    scene["description"] = ("Life-size illuminated tinsel Santa photo-op figure, wire armature wrapped in "
                            "red/white/gold tinsel with 7000 K cool-white, 2800 K gold and red LEDs; "
                            "a human head and shoulders inside the hood; low painted plywood platform on "
                            "a dark night street with an arcade and a warm streetlamp bokeh behind.")

    # helpful default: open scene in Cycles rendered view when inspected in Blender
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == "VIEW_3D":
            area.spaces[0].shading.type = "RENDERED"

    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH, compress=True)
    print("=" * 72)
    print(f"SAVED  {BLEND_PATH}")
    print(f"Figure top Z (incl. tinsel): {zmax:.3f} m  |  LEDs: {led_count}  |  fibres: {fibre_count}")
    print(f"Objects: {len(bpy.data.objects)}  Meshes: {len(bpy.data.meshes)}  Materials: {len(bpy.data.materials)}")
    print(f"Build time: {time.time() - t0:.1f}s")
    print("=" * 72)


if __name__ == "__main__":
    main()
