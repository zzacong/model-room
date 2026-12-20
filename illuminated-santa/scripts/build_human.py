"""Ajay: stylised-realistic head and shoulders inside the hood, plus his white sneakers peeking out."""
from __future__ import annotations

import math
import random

import bpy
from mathutils import Euler, Vector

from santa_lib import (
    TAU, WireBuilder, Z0, clamp, ensure_collection, grid_faces, hexcol, lerp, make_curve_tube,
    make_ellipsoid, make_empty, make_loft, make_material, make_sweep_mesh, new_mesh, smoothstep,
    unit_sphere_data, SweepPath, fill_uv_object,
)

HEAD_C = Vector((0.0, 0.022, 1.596))
HEAD_S = Vector((0.090, 0.097, 0.114))


def _deform_head(p: Vector) -> Vector:
    x, y, z = p.x, p.y, p.z
    # Soft jaw: keep some width through the cheeks and chin instead of tapering to a point.
    taper = 1.0 - 0.13 * smoothstep(-0.10, -0.95, z)
    taper *= 1.0 + 0.018 * smoothstep(0.1, 0.9, z)
    x *= taper
    front = max(0.0, -y)
    # Chin projection.
    chin = math.exp(-((x / 0.48) ** 2) - (((z + 0.78) / 0.26) ** 2))
    y -= 0.075 * front * chin
    # Cheek fullness around the smile lines and lower jaw.
    cheek = math.exp(-(((abs(x) - 0.60) / 0.26) ** 2 + ((z + 0.15) / 0.32) ** 2)) * front
    x += math.copysign(0.058 * cheek, x)
    # Flatten the front of the ellipsoid into a believable face plane so glasses sit naturally.
    fm = smoothstep(0.15, 0.65, -y) * (1.0 - smoothstep(0.72, 0.98, abs(x))) * (1.0 - smoothstep(0.78, 0.99, abs(z)))
    y_flat = 0.18 * y - 0.70
    y = y * (1.0 - fm) + y_flat * fm
    return Vector((x, y, z))


def _face_y(x: float = 0.0, z: float = 1.606) -> float:
    """Rough front surface height of the deformed face (local coordinates)."""
    return -0.064 + 0.015 * (abs(x) / 0.07) ** 2


def _rounded_rect_loop(cx: float, zc: float, hw: float, hh: float, n: int = 40, expo: float = 4.6):
    pts = []
    for i in range(n):
        t = TAU * i / n
        c, s = math.cos(t), math.sin(t)
        x = hw * math.copysign(abs(c) ** (2.0 / expo), c)
        z = hh * math.copysign(abs(s) ** (2.0 / expo), s)
        pts.append((cx + x, zc + z))
    return pts


def _make_glasses(mats, coll, root):
    gy = -0.0872
    zc = 1.6058
    hw, hh = 0.0298, 0.0218
    for sx, side in ((-1, "L"), (1, "R")):
        cx = sx * 0.0342
        loop2d = _rounded_rect_loop(cx, zc, hw, hh, n=44, expo=4.6)
        loop3d = []
        for x, z in loop2d:
            y = gy + 0.0034 * ((x - cx) / hw) ** 2 + 0.0014 * ((z - zc) / hh) ** 2
            loop3d.append((x, y, z))
        make_curve_tube(f"AJAY_GlassesRim_{side}", loop3d, 0.0029, mats["glasses"], coll, parent=root,
                        sides=8, segments_per_span=4, smooth_closed=True)
        # Clear lenses only: a tinted glass mesh just clouded over his eyes under all the LED glow.
        temple_pts = [
            (sx * 0.0642 + sx * 0.0005, gy + 0.0032, zc + 0.0085),
            (sx * 0.0765, -0.058, zc + 0.0075),
            (sx * 0.0865, -0.012, zc + 0.0045),
            (sx * 0.0915, 0.019, zc + 0.0005),
        ]
        make_curve_tube(f"AJAY_GlassesTemple_{side}", temple_pts, [0.0028, 0.0028, 0.0026, 0.0020], mats["glasses"], coll,
                        parent=root, sides=7, segments_per_span=8)

    bridge_pts = [(-0.0052, gy + 0.0015, zc + 0.0060), (0.0, gy - 0.0035, zc + 0.0095), (0.0052, gy + 0.0015, zc + 0.0060)]
    make_curve_tube("AJAY_GlassesBridge", bridge_pts, 0.0031, mats["glasses"], coll, parent=root, sides=8, segments_per_span=8)
    for sx in (-1, 1):
        p = Vector((sx * 0.0088, gy + 0.0092, zc - 0.0060))
        make_ellipsoid(f"AJAY_GlassesPad_{'L' if sx < 0 else 'R'}", p, (0.0028, 0.0020, 0.0046), mats["skin"], coll,
                       parent=root, segments=12, rings=8)


# --------------------------------------------------------------------------- #
# hair
# --------------------------------------------------------------------------- #
HAIR_C = Vector((0.0, 0.028, 1.612))
HAIR_R = Vector((0.096, 0.108, 0.120))


def _hair_theta_max(a: float) -> float:
    """Boundary polar angle of the hair cap for azimuth a (0=front, pi=back)."""
    back = 0.5 * (1.0 - math.cos(a))
    return math.radians(59.0 + 26.0 * abs(math.sin(a)) ** 1.3 + 70.0 * smoothstep(0.32, 1.0, back))


def _hair_point(theta: float, a: float, lift: float = 0.0) -> Vector:
    # Extra volume over the front crown, like Ajay's brushed-up quiff.
    quiff = 0.045 * math.exp(-((a / 0.78) ** 2)) * (math.sin(theta) ** 2.2)
    wob = 0.012 * math.sin(5.0 * a + 2.5 * theta) + 0.008 * math.sin(9.0 * a - 3.0 * theta)
    k = 1.0 + quiff + wob + lift
    return HAIR_C + Vector((
        HAIR_R.x * k * math.sin(theta) * math.sin(a),
        -HAIR_R.y * k * math.sin(theta) * math.cos(a),
        HAIR_R.z * k * math.cos(theta),
    ))


def _make_hair(mats, coll, root):
    cols, rows = 72, 24
    verts = [HAIR_C + Vector((0, 0, HAIR_R.z))]
    uvs = [(0.5, 1.0)]
    for i in range(1, rows + 1):
        for j in range(cols):
            a = -math.pi + TAU * j / cols
            th = 0.05 + (_hair_theta_max(a) - 0.05) * (i / rows) ** 0.92
            verts.append(_hair_point(th, a))
            uvs.append((j / cols, 1.0 - i / rows))
    faces = []
    for j in range(cols):
        faces.append((0, 1 + j, 1 + (j + 1) % cols))
    for i in range(rows - 1):
        r0 = 1 + i * cols
        r1 = r0 + cols
        for j in range(cols):
            a0, b0 = r0 + j, r0 + (j + 1) % cols
            c0, d0 = r1 + j, r1 + (j + 1) % cols
            faces.append((a0, c0, d0, b0))
    new_mesh("AJAY_HairCap", verts, faces, mats["hair"], coll, parent=root, uvs=uvs, smooth=True, recalc=False)

    # Soft locks following the skull from the hairline back toward the crown.
    for li, (name, mat, seed, count, a_span, lift_lo, lift_hi, rads) in enumerate((
        ("AJAY_HairLocks_Quiff", mats["hair_hi"], 701, 26, 0.98, 0.005, 0.018, (0.0014, 0.0032, 0.0040, 0.0036, 0.0024)),
        ("AJAY_HairLocks_Crown", mats["hair"], 702, 58, 2.90, 0.003, 0.015, (0.0024, 0.0038, 0.0036, 0.0022)),
    )):
        rng = random.Random(seed)
        wb = WireBuilder()
        for idx in range(count):
            a0 = rng.uniform(-a_span, a_span)
            th0 = _hair_theta_max(a0) * rng.uniform(0.90, 0.99)
            th1 = rng.uniform(0.26, 0.50) if li == 0 else rng.uniform(0.38, 0.64)
            drift = rng.uniform(-0.04, 0.42) + 0.16 if li == 0 else rng.uniform(-0.25, 0.40)
            lift = rng.uniform(lift_lo, lift_hi)
            steps = len(rads)
            path = []
            for k in range(steps):
                u = k / (steps - 1)
                th = lerp(th0, th1, u ** 0.82)
                a = a0 + drift * u + 0.12 * math.sin(u * math.pi) * rng.uniform(-1, 1)
                lift_k = lift * math.sin(math.pi * clamp(0.10 + 0.86 * u)) + rng.uniform(-0.004, 0.004)
                path.append((_hair_point(th, a, lift_k), rads[k]))
            wb.add_path_with_radii(path, sides=6, cap=True)
        wb.build(name, mat, coll, parent=root)


def _make_face(mats, coll, root):
    # Skull / face base
    make_ellipsoid("AJAY_Head", HEAD_C, HEAD_S, mats["skin"], coll, parent=root,
                   segments=56, rings=36, deform=_deform_head, uv_scale=(2.0, 2.0))

    # Nose: bridge, tip and alae as overlapping skin forms.
    make_ellipsoid("AJAY_NoseBridge", (0.0, -0.0600, 1.6025), (0.0138, 0.0145, 0.0450), mats["skin"], coll, parent=root,
                   segments=24, rings=16, rotation=(math.radians(-9), 0, 0))
    make_ellipsoid("AJAY_NoseTip", (0.0, -0.0765, 1.5690), (0.0176, 0.0175, 0.0155), mats["skin"], coll, parent=root,
                   segments=24, rings=16)
    for sx, side in ((-1, "L"), (1, "R")):
        make_ellipsoid(f"AJAY_NoseWing_{side}", (sx * 0.0148, -0.0705, 1.5638), (0.0112, 0.0120, 0.0096), mats["skin"], coll,
                       parent=root, segments=20, rings=12)
        make_ellipsoid(f"AJAY_Nostril_{side}", (sx * 0.0088, -0.0782, 1.5568), (0.0044, 0.0036, 0.0026), mats["skin_shadow"], coll,
                       parent=root, segments=12, rings=8)

    # Eyes
    for sx, side in ((-1, "L"), (1, "R")):
        cx = sx * 0.0330
        ez = 1.6065
        make_ellipsoid(f"AJAY_Sclera_{side}", (cx, -0.0575, ez), (0.0220, 0.0110, 0.0106), mats["eye_white"], coll, parent=root,
                       segments=24, rings=14)
        make_ellipsoid(f"AJAY_Iris_{side}", (cx, -0.0668, ez - 0.0004), (0.0094, 0.0026, 0.0094), mats["iris"], coll, parent=root,
                       segments=24, rings=14)
        make_ellipsoid(f"AJAY_Pupil_{side}", (cx, -0.0683, ez - 0.0004), (0.0046, 0.0018, 0.0046), mats["pupil"], coll, parent=root,
                       segments=18, rings=10)
        make_ellipsoid(f"AJAY_EyeGlint_{side}", (cx - 0.0025, -0.0697, ez + 0.0040), (0.0014, 0.0011, 0.0014), mats["eye_glint"], coll,
                       parent=root, segments=10, rings=6)
        make_ellipsoid(f"AJAY_UpperLid_{side}", (cx, -0.0625, 1.6172), (0.0255, 0.0100, 0.0062), mats["skin"], coll, parent=root,
                       segments=24, rings=12, rotation=(0, math.radians(sx * 2.0), 0))
        make_ellipsoid(f"AJAY_LowerLid_{side}", (cx, -0.0622, 1.5952), (0.0240, 0.0092, 0.0042), mats["skin"], coll, parent=root,
                       segments=24, rings=12)
        lash_pts = [(cx - sx * 0.0185, -0.0700, 1.6040), (cx - sx * 0.0070, -0.0720, 1.6112), (cx + sx * 0.0065, -0.0715, 1.6120),
                    (cx + sx * 0.0195, -0.0668, 1.6076)]
        make_curve_tube(f"AJAY_LashLine_{side}", lash_pts, [0.0009, 0.0013, 0.0012, 0.0007], mats["brow"], coll, parent=root,
                        sides=5, segments_per_span=5)
        # Brows sit low and fairly flat for a neutral, relaxed expression.
        brow_pts = [(sx * 0.012, -0.0655, 1.6268), (sx * 0.025, -0.0692, 1.6312), (sx * 0.041, -0.0666, 1.6316),
                    (sx * 0.0575, -0.0582, 1.6248)]
        make_curve_tube(f"AJAY_Brow_{side}", brow_pts, [0.0028, 0.0042, 0.0038, 0.0016], mats["brow"], coll, parent=root,
                        sides=7, segments_per_span=7)

    # Neutral closed mouth: thinner, less pouty lips
    upper = [(-0.0295, -0.0592, 1.5248), (-0.0125, -0.0630, 1.5278), (0.0, -0.0640, 1.5280),
             (0.0125, -0.0630, 1.5278), (0.0295, -0.0592, 1.5248)]
    make_curve_tube("AJAY_UpperLip", upper, [0.0018, 0.0030, 0.0034, 0.0030, 0.0018], mats["lip"], coll, parent=root,
                    sides=7, segments_per_span=6)
    lower = [(-0.0255, -0.0595, 1.5198), (-0.0110, -0.0632, 1.5186), (0.0, -0.0650, 1.5182),
             (0.0110, -0.0632, 1.5186), (0.0255, -0.0595, 1.5198)]
    make_curve_tube("AJAY_LowerLip", lower, [0.0018, 0.0038, 0.0044, 0.0038, 0.0018], mats["lip"], coll, parent=root,
                    sides=7, segments_per_span=6)
    crease = [(-0.0275, -0.0612, 1.5220), (-0.0100, -0.0658, 1.5226), (0.0, -0.0674, 1.5228),
              (0.0100, -0.0658, 1.5226), (0.0275, -0.0612, 1.5220)]
    make_curve_tube("AJAY_MouthCrease", crease, 0.0009, mats["mouth"], coll, parent=root, sides=5, segments_per_span=6)

    # Ears
    for sx, side in ((-1, "L"), (1, "R")):
        make_ellipsoid(f"AJAY_Ear_{side}", (sx * 0.0885, 0.017, 1.6000), (0.0105, 0.0185, 0.0250), mats["skin"], coll,
                       parent=root, segments=22, rings=16, rotation=(0, math.radians(sx * -8), 0))
        make_ellipsoid(f"AJAY_EarInner_{side}", (sx * 0.0930, 0.008, 1.6000), (0.0058, 0.0088, 0.0148), mats["skin_shadow"], coll,
                       parent=root, segments=16, rings=10, rotation=(0, math.radians(sx * -8), 0))

    _make_glasses(mats, coll, root)
    _make_hair(mats, coll, root)


def build_sneaker(sx: int, mats: dict, coll, root) -> list[bpy.types.Object]:
    side = "L" if sx < 0 else "R"
    yaw = math.radians(sx * 22.0)
    foot_x = sx * 0.236
    foot_y = -0.020 if sx < 0 else 0.032

    def xf(p):
        x, y, z = p
        c, s = math.cos(yaw), math.sin(yaw)
        return Vector((foot_x + c * x - s * y, foot_y + s * x + c * y, z))

    def xc(p):
        return xf(p)

    made = []
    # thick sculpted sole (bottom sits on z=0, the platform top after the root offset)
    made.append(make_ellipsoid(f"AJAY_SneakerSole_{side}", xc((0, -0.055, 0.029)), (0.061, 0.153, 0.029), mats["shoe_sole"], coll,
                               parent=root, segments=32, rings=16, rotation=(0, 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerMidsole_{side}", xc((0, -0.055, 0.050)), (0.057, 0.146, 0.018), mats["shoe"], coll,
                               parent=root, segments=32, rings=14, rotation=(0, 0, yaw)))
    # upper + panels
    made.append(make_ellipsoid(f"AJAY_SneakerUpper_{side}", xc((0, -0.052, 0.074)), (0.054, 0.136, 0.052), mats["shoe"], coll,
                               parent=root, segments=36, rings=20, rotation=(0, 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerToePanel_{side}", xc((0, -0.143, 0.067)), (0.050, 0.064, 0.039), mats["shoe_shadow"], coll,
                               parent=root, segments=28, rings=16, rotation=(0, 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerHeelCounter_{side}", xc((0, 0.038, 0.091)), (0.049, 0.054, 0.067), mats["shoe_shadow"], coll,
                               parent=root, segments=28, rings=16, rotation=(0, 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerTongue_{side}", xc((0, -0.010, 0.121)), (0.029, 0.054, 0.015), mats["shoe"], coll,
                               parent=root, segments=24, rings=12, rotation=(math.radians(-10), 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerCollar_{side}", xc((0, 0.018, 0.137)), (0.043, 0.047, 0.024), mats["shoe"], coll,
                               parent=root, segments=24, rings=12, rotation=(0, 0, yaw)))
    made.append(make_ellipsoid(f"AJAY_SneakerLining_{side}", xc((0, 0.018, 0.153)), (0.030, 0.034, 0.008), mats["shoe_inner"], coll,
                               parent=root, segments=20, rings=10, rotation=(0, 0, yaw)))

    # Laces: four crossed pairs that follow the curve of the upper.
    wb = WireBuilder()
    for row, ly in enumerate((-0.082, -0.052, -0.022, 0.008)):
        width = 0.025
        for direction in (-1, 1):
            pts = []
            for k in range(5):
                u = k / 4
                x = lerp(-width, width, u) if direction == 1 else lerp(width, -width, u)
                y = ly + direction * (u - 0.5) * 0.020
                z = 0.074 + 0.052 * math.sqrt(max(0.05, 1.0 - (y + 0.052) ** 2 / 0.136 ** 2 - (x / 0.054) ** 2)) + 0.0235
                pts.append(xf((x, y, z)))
            wb.add_polyline(pts, radius=0.0030, sides=6, cap=True)
    made.append(wb.build(f"AJAY_SneakerLaces_{side}", mats["lace"], coll, parent=root))

    # subtle side stripes on the outer quarter for sneaker character
    for k, ly in enumerate((-0.080, -0.055, -0.030)):
        pts = []
        for j in range(5):
            u = j / 4
            y = lerp(ly, ly + 0.055, u)
            q = max(0.06, 1.0 - (y + 0.052) ** 2 / 0.136 ** 2 - 0.03)
            x = sx * 0.0545 * math.sqrt(q)
            z = 0.074 + 0.030 * math.sin(math.pi * u) + 0.004
            pts.append(xf((x, y, z)))
        made.append(make_curve_tube(f"AJAY_SneakerStripe_{side}_{k+1}", pts, 0.0022, mats["shoe_shadow"], coll, parent=root,
                                    sides=6, segments_per_span=5))
    return made


def build_human(mats: dict[str, bpy.types.Material], scene_coll: bpy.types.Collection) -> dict:
    hum_coll = ensure_collection("Ajay_Human", scene_coll)
    root = make_empty("Ajay_Root", hum_coll, (0, 0, Z0))

    _make_face(mats, hum_coll, root)

    # Neck
    nrings = []
    for z, rx, ry in ((1.360, 0.071, 0.071), (1.405, 0.059, 0.061), (1.45, 0.052, 0.055), (1.505, 0.054, 0.058), (1.540, 0.060, 0.062)):
        nrings.append([Vector((rx * math.cos(TAU * j / 28), 0.032 + ry * math.sin(TAU * j / 28), z)) for j in range(28)])
    make_loft("AJAY_Neck", nrings, mats["skin"], hum_coll, parent=root, cap_start=True, cap_end=True, uv_scale=(2, 2))

    # Shirt torso / shoulders
    trings = []
    for z, rx, ry, cy in ((0.915, 0.155, 0.098, 0.040), (0.98, 0.162, 0.102, 0.040), (1.10, 0.168, 0.108, 0.038),
                          (1.24, 0.190, 0.116, 0.036), (1.33, 0.214, 0.120, 0.035), (1.385, 0.208, 0.110, 0.038),
                          (1.42, 0.145, 0.090, 0.038), (1.445, 0.080, 0.070, 0.036)):
        trings.append([Vector((rx * math.cos(TAU * j / 36), cy + ry * math.sin(TAU * j / 36), z)) for j in range(36)])
    make_loft("AJAY_ShouldersShirt", trings, mats["shirt"], hum_coll, parent=root, cap_start=True, cap_end=True, uv_scale=(3, 3))

    # Trousers tucked directly behind the prop legs so they don't ghost out past the tinsel.
    for sx in (-1, 1):
        path = SweepPath([(sx * 0.075, 0.050, 0.95), (sx * 0.100, 0.058, 0.78), (sx * 0.108, 0.055, 0.52),
                          (sx * 0.145, 0.052, 0.31), (sx * 0.188, 0.058, 0.14)],
                         [0.080, 0.070, 0.060, 0.050, 0.044], ref=(0, 1, 0))
        make_sweep_mesh(f"AJAY_TrouserLeg_{'L' if sx < 0 else 'R'}", path, mats["pants"], hum_coll, parent=root, steps=20, cols=18,
                        uv_scale=(1.5, 2.5))

    build_sneaker(-1, mats, hum_coll, root)
    build_sneaker(1, mats, hum_coll, root)

    for ob in hum_coll.objects:
        if ob.type == "MESH" and ob.data.uv_layers is None:
            uvl = ob.data.uv_layers.new(name="UVMap")
            for li in range(len(ob.data.loops)):
                uvl.data[li].uv = (0.0, 0.0)
    print("HUMAN BUILT:", len(hum_coll.objects), "objects")
    return {"collection": hum_coll, "root": root}
