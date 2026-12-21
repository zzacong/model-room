"""Read-only audit of Open All Hours (neon-sign).

Run: Blender -b scene.blend --python scripts/check_scene.py

Verifies every hard requirement of the brief with measurements:
  * "OPEN" is a text-converted curve with a round bevel profile (glass tube),
  * a strong pink emission shader is assigned to the tube,
  * small black mounting brackets sit on the tube at measured arc intervals,
  * a thin cable runs from the sign to a wall-mounted power box,
  * the wall carries a procedural brick material,
  * neon light visibly colours the bricks (measured in renders/hero.png and
    in the baked web maps),
  * the compositor has a Bloom glare node wired into the output.
"""
import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")

WALL_W, WALL_H, WALL_T = 2.40, 1.50, 0.12
TUBE_RADIUS = 0.012
TUBE_Y = -0.040
BRACKET_SPACING = 0.27
BOX_X, BOX_Z, BOX_W, BOX_H, BOX_D = 0.86, -0.415, 0.24, 0.33, 0.075
BOX_TOP = BOX_Z + BOX_H / 2.0
BOX_BOTTOM = BOX_Z - BOX_H / 2.0

failures = []


def check(label, condition, detail):
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if not condition:
        failures.append(label)


def world_verts(obj):
    mw = obj.matrix_world
    return [mw @ v.co for v in obj.data.vertices]


def bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def evaluated_mesh(obj):
    view_layer = bpy.context.view_layer
    view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    mw = ev.matrix_world
    verts = [mw @ v.co for v in mesh.vertices]
    tris = len(mesh.loop_triangles)
    ev.to_mesh_clear()
    return verts, tris


def bezier_polylines(curve_obj, per_segment=64):
    """World-space dense samples for every spline (x, y, z) + cumulative arc length."""
    mw = curve_obj.matrix_world
    out = []
    for sp in curve_obj.data.splines:
        pts = sp.bezier_points
        n = len(pts)
        closed = sp.use_cyclic_u
        seg_count = n if closed else n - 1
        P = []
        for i in range(seg_count):
            a, b = pts[i], pts[(i + 1) % n]
            p0, p1, p2, p3 = mw @ a.co, mw @ a.handle_right, mw @ b.handle_left, mw @ b.co
            for k in range(per_segment):
                t = k / per_segment
                mt = 1.0 - t
                p = (
                    p0 * (mt ** 3) + p1 * (3.0 * mt * mt * t)
                    + p2 * (3.0 * mt * t * t) + p3 * (t ** 3)
                )
                P.append((p.x, p.y, p.z))
            if not closed and i == seg_count - 1:
                P.append((p3.x, p3.y, p3.z))
        cum = [0.0]
        for i in range(1, len(P)):
            cum.append(cum[-1] + math.dist(P[i], P[i - 1]))
        out.append({"pts": P, "cum": cum, "length": cum[-1], "closed": closed})
    return out


def dist_to_polylines_xz(point_xz, lines):
    best_d2 = 1e18
    best = (0, 0.0)
    px, pz = point_xz
    for li, line in enumerate(lines):
        pts = line["pts"]
        cum = line["cum"]
        for i in range(len(pts) - 1):
            ax, az = pts[i][0], pts[i][2]
            bx, bz = pts[i + 1][0], pts[i + 1][2]
            vx, vz = bx - ax, bz - az
            l2 = vx * vx + vz * vz
            t = 0.0 if l2 < 1e-14 else max(0.0, min(1.0, ((px - ax) * vx + (pz - az) * vz) / l2))
            dx = px - (ax + vx * t)
            dz = pz - (az + vz * t)
            d2 = dx * dx + dz * dz
            if d2 < best_d2:
                best_d2 = d2
                best = (li, cum[i] + math.sqrt(l2) * t)
    return math.sqrt(best_d2), best


def dist_point_polyline_3d(point, pts):
    p = Vector(point)
    return min((p - Vector(q)).length for q in pts)


def bm_closed(obj):
    """Watertight check on the evaluated mesh (works for bevelled curves too)."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    closed = all(len(e.link_faces) == 2 for e in bm.edges)
    bm.free()
    ev.to_mesh_clear()
    return closed


def load_rgb(path):
    """Return HxWx3 float32 array in 0..1, top row first, values as stored."""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    arr = buf.reshape(h, w, 4)[::-1, :, :3].copy()
    return arr


def mean_rgb(arr):
    m = arr.reshape(-1, 3).mean(axis=0) * 255.0
    return tuple(float(c) for c in m)


def pinkness(rgb):
    return rgb[0] - 0.5 * (rgb[1] + rgb[2])


# ============================================================================ structure
print("=" * 78)
print("STRUCTURE")
sign_coll = bpy.data.collections.get("NeonSign")
check("NeonSign collection", sign_coll is not None, "root collection present" if sign_coll else "missing")
sub_names = {c.name for c in sign_coll.children} if sign_coll else set()
check(
    "NeonSign sub-collections",
    sub_names == {"Sign", "Brackets", "Power", "Wall"},
    f"children={sorted(sub_names)}",
)
for name in ("Sign", "Brackets", "Power", "Wall"):
    coll = bpy.data.collections.get(name)
    print(f"     {name}: {len([o for o in coll.objects if o.type != 'EMPTY'])} geometry objects")
check("Studio collection", bpy.data.collections.get("Studio") is not None,
      f"{len(bpy.data.collections['Studio'].objects)} objects (not exported)")
for name in ("model.json", "model.glb", "thumbnail.webp", "scene.blend"):
    check(f"file {name}", os.path.exists(os.path.join(ROOT, name)),
          f"{os.path.getsize(os.path.join(ROOT, name))} bytes" if os.path.exists(os.path.join(ROOT, name)) else "missing")


# ============================================================================ text -> curve -> tube
print("=" * 78)
print("NEON TEXT: TEXT -> CURVE, ROUND BEVEL, PINK EMISSION")
neon = bpy.data.objects.get("Neon_OPEN")
check("Neon_OPEN object", neon is not None and neon.type == "CURVE",
      f"type={getattr(neon, 'type', None)} data={neon.data.name if neon else None}")
cu = neon.data
splines = list(cu.splines)
n_pts = sum(len(sp.bezier_points) for sp in splines)
check("source text metadata", neon.get("source_text") == "OPEN",
      f"source_text={neon.get('source_text')!r} font={neon.get('source_font')!r} workflow={neon.get('converted_from')!r}")
check(
    "converted to bezier splines",
    len(splines) == 6 and all(sp.type == "BEZIER" and sp.use_cyclic_u for sp in splines) and n_pts == 58,
    f"{len(splines)} cyclic BEZIER splines, {n_pts} control points",
)
check(
    "round bevel profile",
    cu.dimensions == "3D" and cu.fill_mode == "FULL" and cu.bevel_mode == "ROUND"
    and abs(cu.bevel_depth - TUBE_RADIUS) < 1e-6 and cu.bevel_resolution == 4
    and abs(cu.offset) < 1e-6 and abs(cu.extrude) < 1e-6,
    f"dimensions={cu.dimensions} fill={cu.fill_mode} bevel_mode={cu.bevel_mode} "
    f"bevel_depth={cu.bevel_depth * 1000:.2f} mm (tube dia {2 * cu.bevel_depth * 1000:.1f} mm) "
    f"bevel_resolution={cu.bevel_resolution} -> {4 * (cu.bevel_resolution + 1)}-sided profile",
)
radii = [bp.radius for sp in splines for bp in sp.bezier_points]
check("per-point bevel radius uniform", max(abs(r - 1.0) for r in radii) < 1e-6,
      f"radius range [{min(radii):.6f}, {max(radii):.6f}]")

neon_verts, neon_tris = evaluated_mesh(neon)
nminx, nmaxx, nminy, nmaxy, nminz, nmaxz = bbox(neon_verts)
y_offsets = [abs(v.y - TUBE_Y) for v in neon_verts]
max_y_off = max(y_offsets)
check(
    "evaluated tube is round 24 mm glass",
    abs((nmaxy - nminy) - 2 * TUBE_RADIUS) < 0.0006 and max_y_off <= TUBE_RADIUS + 1e-4 and neon_tris == 13920,
    f"Y extent {1000 * (nmaxy - nminy):.2f} mm, max radial offset {1000 * max_y_off:.2f} mm, {neon_tris} triangles",
)
check("evaluated tube is closed", bm_closed(neon), f"{len(neon_verts)} vertices, watertight loop tubes")
check(
    "tube floats in front of wall",
    nminy < -TUBE_RADIUS and nminy <= nmaxy - 0.023,
    f"tube centre Y={TUBE_Y * 1000:.0f} mm, front {nminy * 1000:.1f} mm, back {nmaxy * 1000:.1f} mm -> "
    f"{1000 * (-nmaxy):.1f} mm air gap to the wall face at Y=0",
)
tube_w, tube_h = nmaxx - nminx, nmaxz - nminz
check(
    "sign placement and size",
    1.45 < tube_w < 1.60 and 0.50 < tube_h < 0.70 and abs((nminx + nmaxx) / 2 - (-0.05)) < 0.03
    and abs(nminz) < 0.75 and nmaxz < 0.75,
    f"X [{nminx:.3f}, {nmaxx:.3f}] ({tube_w:.3f} m wide, centre {(nminx + nmaxx) / 2:.3f}), "
    f"Z [{nminz:.3f}, {nmaxz:.3f}] ({tube_h:.3f} m tall)",
)

lines = bezier_polylines(neon, per_segment=64)
total_tube_len = sum(line["length"] for line in lines)
print("     tube spline lengths (m):", [round(line["length"], 3) for line in lines], "total", round(total_tube_len, 3))

pink = bpy.data.materials.get("Neon_Pink")
bsdf = next(n for n in pink.node_tree.nodes if n.type == "BSDF_PRINCIPLED") if pink else None
em_col = tuple(bsdf.inputs["Emission Color"].default_value)[:3] if bsdf else (0, 0, 0)
em_str = bsdf.inputs["Emission Strength"].default_value if bsdf else 0.0
assigned = [s.material.name for s in neon.material_slots] if neon else []
check(
    "strong pink emission shader on tube",
    bsdf is not None and em_str >= 10.0 and em_col[0] > 0.9 and em_col[1] < 0.1 and 0.3 < em_col[2] < 0.5
    and assigned == ["Neon_Pink"],
    f"Neon_Pink assigned={assigned} emission RGB=({em_col[0]:.3f}, {em_col[1]:.3f}, {em_col[2]:.3f}) "
    f"strength={em_str:.1f} base={tuple(round(c, 2) for c in bsdf.inputs['Base Color'].default_value[:3])} "
    f"coat={bsdf.inputs['Coat Weight'].default_value:.2f}",
)
# Emissive power of the tube in the Cycles scene: area * pi * radiance.
tube_area = 2.0 * math.pi * TUBE_RADIUS * total_tube_len
emitted_w = tube_area * math.pi * em_str * (0.2126 * em_col[0] + 0.7152 * em_col[1] + 0.0722 * em_col[2])
print(f"     emissive tube area {tube_area:.3f} m^2, estimated radiant-flux proxy {emitted_w:.1f} W (scene-linear)")


# ============================================================================ brackets
print("=" * 78)
print("MOUNTING BRACKETS")
bracket_coll = bpy.data.collections.get("Brackets")
brackets = sorted([o for o in bracket_coll.objects if o.type == "MESH"], key=lambda o: o.name)
check("bracket count", len(brackets) == 23 and all(o.name.startswith("Bracket_") for o in brackets),
      f"{len(brackets)} brackets: {brackets[0].name} .. {brackets[-1].name}")
powder = bpy.data.materials.get("Metal_BlackPowder")
p_bsdf = next(n for n in powder.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
p_base = tuple(p_bsdf.inputs["Base Color"].default_value)[:3]
check(
    "brackets are black",
    max(p_base) < 0.02 and all([s.material.name for s in o.material_slots] == ["Metal_BlackPowder", "Metal_Steel"] for o in brackets),
    f"Metal_BlackPowder linear RGB={tuple(round(c, 4) for c in p_base)} roughness={p_bsdf.inputs['Roughness'].default_value:.2f} "
    f"screw material=Metal_Steel",
)

left_pt = min((p for line in lines for p in line["pts"]), key=lambda p: p[0])
right_pt = max((p for line in lines for p in line["pts"]), key=lambda p: p[0])

positions = {}
max_curve_dist = 0.0
max_gap_bracket = 0.0
min_gap_bracket = 0.0
bracket_sizes = []
flush_ok = True
plate_ok = True
for ob in brackets:
    verts = world_verts(ob)
    bx0, bx1, by0, by1, bz0, bz1 = bbox(verts)
    cx, cz = (bx0 + bx1) / 2.0, (bz0 + bz1) / 2.0
    d, (li, s) = dist_to_polylines_xz((cx, cz), lines)
    max_curve_dist = max(max_curve_dist, d)
    positions.setdefault(li, []).append(s)
    bracket_sizes.append(max(bx1 - bx0, bz1 - bz0))
    if by1 > 0.0005 or by0 < TUBE_Y - (TUBE_RADIUS + 0.0045) - 0.002:
        flush_ok = False
    if by0 > TUBE_Y - (TUBE_RADIUS + 0.0045) + 0.001:
        plate_ok = False
    if min((Vector((cx, TUBE_Y, cz)) - Vector(b)).length for b in (left_pt, right_pt)) < 0.09:
        plate_ok = False
gap_list = []
for li, ss in positions.items():
    ss.sort()
    gap_list += [b - a for a, b in zip(ss, ss[1:])]
gap_list.sort()
median_gap = gap_list[len(gap_list) // 2]
print("     brackets per spline:", {k: len(v) for k, v in sorted(positions.items())})
print("     arc gaps between consecutive brackets (m):", [round(g, 3) for g in gap_list])
check("brackets clamp the tube", max_curve_dist < 0.002,
      f"max bracket-centre to tube-axis distance = {max_curve_dist * 1000:.3f} mm (n={len(brackets)})")
check("brackets are small", max(bracket_sizes) < 0.085, f"max footprint {1000 * max(bracket_sizes):.1f} mm; wall plate 44 x 36 x 6 mm, clamp dia 33 mm x 18 mm")
check("brackets sit flush on wall and clear the boots", flush_ok and plate_ok,
      f"Y span {1000 * (TUBE_Y - (TUBE_RADIUS + 0.0045)):.1f}..0.0 mm; boot clearance >= 90 mm")
check(
    "brackets at regular intervals",
    len(gap_list) >= 12 and min(gap_list) >= 0.10 and median_gap <= 0.36 and max(gap_list) <= 0.62,
    f"{len(gap_list)} same-spline gaps: min {min(gap_list):.3f} m, median {median_gap:.3f} m, max {max(gap_list):.3f} m "
    f"(nominal spacing {BRACKET_SPACING:.2f} m)",
)


# ============================================================================ boots, cable, power box
print("=" * 78)
print("ELECTRODE BOOTS, THIN CABLE AND WALL-MOUNTED POWER BOX")
for boot_name, extreme in (("Neon_Boot_Left", left_pt), ("Neon_Boot_Right", right_pt)):
    boot = bpy.data.objects.get(boot_name)
    ok = False
    detail = "missing"
    if boot is not None and boot.type == "MESH":
        bx0, bx1, by0, by1, bz0, bz1 = bbox(world_verts(boot))
        ok = (bx0 - 0.003 <= extreme[0] <= bx1 + 0.003 and bz0 - 0.003 <= extreme[2] <= bz1 + 0.003
              and by0 <= TUBE_Y - TUBE_RADIUS and by1 >= TUBE_Y + TUBE_RADIUS)
        detail = (f"X [{bx0:.3f}, {bx1:.3f}] Y [{by0:.3f}, {by1:.3f}] Z [{bz0:.3f}, {bz1:.3f}] "
                  f"around tube extreme ({extreme[0]:.3f}, {extreme[2]:.3f})")
    check(f"{boot_name} caps tube end", ok, detail)

cable_hv = bpy.data.objects.get("Cable_HV")
cable_mains = bpy.data.objects.get("Cable_Mains")
hv_samples = bezier_polylines(cable_hv, per_segment=48) if cable_hv else []
hv_pts = hv_samples[0]["pts"] if hv_samples else []
hv_len = hv_samples[0]["length"] if hv_samples else 0.0
cable_dia = 2.0 * cable_hv.data.bevel_depth if cable_hv else 0.0
check(
    "thin cable is a round-bevel curve",
    cable_hv is not None and cable_hv.type == "CURVE" and cable_hv.data.bevel_mode == "ROUND"
    and abs(cable_dia - 0.011) < 0.0005 and len(hv_samples[0]["pts"]) > 50 and not hv_samples[0]["closed"],
    f"diameter {cable_dia * 1000:.1f} mm ({100 * cable_dia / (2 * TUBE_RADIUS):.0f}% of tube dia), "
    f"routed length {hv_len:.3f} m, {len(cable_hv.data.splines[0].bezier_points)} bezier points",
)
start_err = dist_point_polyline_3d((right_pt[0] + 0.051, TUBE_Y, right_pt[2]), [hv_pts[0]])
end_target = (BOX_X, TUBE_Y, BOX_TOP + 0.034)
end_err = (Vector(hv_pts[-1]) - Vector(end_target)).length
hv_max_y = max(p[1] for p in hv_pts)
check(
    "HV cable runs from sign boot to power box gland",
    start_err < 0.002 and end_err < 0.002,
    f"start ({hv_pts[0][0]:.3f}, {hv_pts[0][1]:.3f}, {hv_pts[0][2]:.3f}) is {start_err * 1000:.2f} mm from the right boot nozzle; "
    f"end ({hv_pts[-1][0]:.3f}, {hv_pts[-1][1]:.3f}, {hv_pts[-1][2]:.3f}) is {end_err * 1000:.2f} mm from the top gland inlet",
)
check("HV cable hugs the wall without clipping", -0.020 < hv_max_y < -0.008,
      f"closest centreline Y to wall = {hv_max_y * 1000:.1f} mm -> {(-hv_max_y - cable_dia / 2) * 1000:.1f} mm surface clearance")

box_body = bpy.data.objects.get("PowerBox_Body")
bx0, bx1, by0, by1, bz0, bz1 = bbox(world_verts(box_body))
box_size = (bx1 - bx0, bz1 - bz0, by1 - by0)
check(
    "power box mounted on wall",
    all(abs(a - b) < 0.003 for a, b in zip(box_size, (BOX_W, BOX_H, BOX_D))) and abs(by1) < 0.0005
    and abs((bx0 + bx1) / 2 - BOX_X) < 0.002 and abs((bz0 + bz1) / 2 - BOX_Z) < 0.002,
    f"body {1000 * box_size[0]:.0f} x {1000 * box_size[2]:.0f} x {1000 * box_size[1]:.0f} mm at "
    f"X [{bx0:.3f}, {bx1:.3f}], Z [{bz0:.3f}, {bz1:.3f}], back face Y={by1 * 1000:.1f} mm (flush on wall)",
)

gland_top = bpy.data.objects.get("PowerBox_GlandTop")
gland_bot = bpy.data.objects.get("PowerBox_GlandBottom")
gt = bbox(world_verts(gland_top))
gb = bbox(world_verts(gland_bot))
check(
    "cable glands on box top and bottom",
    abs((gt[0] + gt[1]) / 2 - BOX_X) < 0.002 and abs(gt[4] - BOX_TOP) < 0.002 and gt[5] > BOX_TOP + 0.032
    and abs((gb[0] + gb[1]) / 2 - BOX_X) < 0.002 and abs(gb[5] - BOX_BOTTOM) < 0.002 and gb[4] < BOX_BOTTOM - 0.032,
    f"top gland reaches Z={gt[5]:.4f} (cable inlet {BOX_TOP + 0.034:.4f}), bottom gland reaches Z={gb[4]:.4f}",
)

mains_samples = bezier_polylines(cable_mains, per_segment=48) if cable_mains else []
mains_pts = mains_samples[0]["pts"] if mains_samples else []
mains_err = (Vector(mains_pts[0]) - Vector((BOX_X, TUBE_Y, BOX_BOTTOM - 0.033))).length if mains_pts else 9.9
check(
    "mains feed leaves the bottom gland and exits the wall base",
    mains_err < 0.002 and abs(mains_pts[-1][0] - BOX_X) < 0.002 and mains_pts[-1][2] < -WALL_H / 2.0,
    f"start is {mains_err * 1000:.2f} mm from bottom gland, ends at Z={mains_pts[-1][2]:.3f} (wall base -0.750), "
    f"length {mains_samples[0]['length']:.3f} m",
)

hv_clips = sorted([o for o in bpy.data.collections["Power"].objects if o.name.startswith("Cable_Clip_HV_")], key=lambda o: o.name)
mains_clips = sorted([o for o in bpy.data.collections["Power"].objects if o.name.startswith("Cable_Clip_Mains_")], key=lambda o: o.name)
clip_err = 0.0
clip_flush = True
clips_along = []
for ob in hv_clips:
    verts = world_verts(ob)
    cb = bbox(verts)
    cx, cz = (cb[0] + cb[1]) / 2.0, (cb[4] + cb[5]) / 2.0
    d = min(math.hypot(cx - p[0], cz - p[2]) for p in hv_pts)
    clip_err = max(clip_err, d)
    clip_flush = clip_flush and cb[3] <= 0.0005
    clips_along.append(cz)
check(
    "cable clips pin the HV lead to the wall",
    len(hv_clips) == 4 and len(mains_clips) == 1 and clip_err < 0.004 and clip_flush,
    f"{len(hv_clips)} HV clips at Z={[round(z, 3) for z in clips_along]} + {len(mains_clips)} mains clip; "
    f"max clip-to-cable offset {clip_err * 1000:.2f} mm, all flush (Y<=0)",
)

for name, expected in (("PowerBox_Cover", "Metal_BoxEnamel"), ("PowerBox_Screws", "Metal_Steel"),
                       ("PowerBox_LabelPlate", "Metal_Label"), ("PowerBox_LED", "LED_Green"),
                       ("PowerBox_LEDBezel", "Metal_BlackPowder"), ("PowerBox_Vents", "Label_Ink")):
    ob = bpy.data.objects.get(name)
    ok = ob is not None and ob.type == "MESH" and [s.material.name for s in ob.material_slots] == [expected]
    whole = bbox(world_verts(ob)) if ob is not None and ob.type == "MESH" else None
    check(f"power box part {name}", ok and whole is not None and whole[3] <= 0.0005 and whole[2] > -0.09,
          f"material={expected}" + (f", Y [{whole[2] * 1000:.1f}, {whole[3] * 1000:.1f}] mm" if whole else ""))

title = bpy.data.objects.get("PowerBox_LabelTitle")
spec = bpy.data.objects.get("PowerBox_LabelSpec")
check(
    "engraved rating plate text",
    title is not None and spec is not None and title.get("label_text") == "NEON PSU" and spec.get("label_text") == "10 kV  ·  30 mA",
    f"title={title.get('label_text')!r} ({len(title.data.polygons)} faces), spec={spec.get('label_text')!r} ({len(spec.data.polygons)} faces)",
)
led = bpy.data.materials.get("LED_Green")
led_bsdf = next(n for n in led.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
led_col = tuple(led_bsdf.inputs["Emission Color"].default_value)[:3]
led_str = led_bsdf.inputs["Emission Strength"].default_value
check("green pilot LED", led_col[1] > 3.0 * led_col[0] and led_str >= 3.0,
      f"emission RGB=({led_col[0]:.2f}, {led_col[1]:.2f}, {led_col[2]:.2f}) strength={led_str:.1f}")


# ============================================================================ brick wall
print("=" * 78)
print("DARK BRICK WALL: PROCEDURAL MATERIAL")
wall = bpy.data.objects.get("Wall_Bricks")
wx0, wx1, wy0, wy1, wz0, wz1 = bbox(world_verts(wall))
check(
    "wall slab dimensions",
    all(abs(a - b) < 1e-5 for a, b in zip((wx0, wx1, wy0, wy1, wz0, wz1), (-WALL_W / 2, WALL_W / 2, 0.0, WALL_T, -WALL_H / 2, WALL_H / 2))),
    f"{WALL_W:.2f} x {WALL_H:.2f} x {WALL_T:.2f} m, X [{wx0:.2f}, {wx1:.2f}], Y [{wy0:.2f}, {wy1:.2f}], Z [{wz0:.2f}, {wz1:.2f}]",
)
slot_names = [s.material.name for s in wall.material_slots]
check("wall materials", slot_names == ["Brick_Wall", "Brick_Edge"], f"slots={slot_names}")

# front-face UVs
me = wall.data
uv = me.uv_layers.active.data
front_face = next(p for p in me.polygons if p.material_index == 0)
uvs = [uv[li].uv for li in front_face.loop_indices]
u0, u1 = min(u.x for u in uvs), max(u.x for u in uvs)
v0, v1 = min(u.y for u in uvs), max(u.y for u in uvs)
check(
    "front face UV covers the wall 0..1",
    front_face.normal.y < -0.99 and abs(front_face.area - WALL_W * WALL_H) < 1e-4
    and abs(u0) < 1e-5 and abs(u1 - 1) < 1e-5 and abs(v0) < 1e-5 and abs(v1 - 1) < 1e-5,
    f"{WALL_W * WALL_H:.2f} m^2 front quad, normal (0, -1, 0), UV {uvs[0][:] if False else (round(u0, 2), round(u1, 2), round(v0, 2), round(v1, 2))}",
)

brick_mat = bpy.data.materials.get("Brick_Wall")
nodes = brick_mat.node_tree.nodes
links = brick_mat.node_tree.links
by_type = {}
for n in nodes:
    by_type.setdefault(n.type, []).append(n)
brick_node = by_type["TEX_BRICK"][0]
b_bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
mapping = next(n for n in nodes if n.type == "MAPPING")
map_scale = tuple(mapping.inputs["Scale"].default_value)
brick_len = brick_node.inputs["Brick Width"].default_value / map_scale[0]
course_h = brick_node.inputs["Row Height"].default_value / map_scale[1]

# what feeds Base Color / Roughness / Normal
def source_types(socket):
    seen, stack = set(), [l.from_node for l in socket.links]
    while stack:
        n = stack.pop()
        seen.add(n.type)
        for inp in n.inputs:
            stack.extend(l.from_node for l in inp.links)
    return seen

base_src = source_types(b_bsdf.inputs["Base Color"])
rough_src = source_types(b_bsdf.inputs["Roughness"])
normal_src = source_types(b_bsdf.inputs["Normal"])
check(
    "procedural brick shader (no image textures)",
    len(by_type.get("TEX_BRICK", [])) == 1 and len(by_type.get("TEX_NOISE", [])) >= 2
    and len(by_type.get("BUMP", [])) == 2 and "TEX_IMAGE" not in by_type and "MAP_RANGE" in by_type,
    f"nodes: TexBrick=1 Noise={len(by_type.get('TEX_NOISE', []))} Bump={len(by_type.get('BUMP', []))} "
    f"MapRange={len(by_type.get('MAP_RANGE', []))} ColorRamp={len(by_type.get('VALTORGB', []))} ImageTexture=0",
)
check(
    "brick pattern drives colour, roughness and bump",
    {"TEX_BRICK", "TEX_NOISE"} <= base_src and {"TEX_BRICK", "MAP_RANGE"} <= rough_src and "BUMP" in normal_src,
    f"base<-{sorted(base_src)}; roughness<-{sorted(rough_src)}; normal<-{sorted(normal_src)}",
)
check(
    "brick and course scale",
    abs(brick_len - 0.235) < 0.002 and abs(course_h - 0.075) < 0.002 and abs(brick_node.offset - 0.5) < 1e-6,
    f"mapping scale ({map_scale[0]:.3f}, {map_scale[1]:.3f}) 1/m -> brick {brick_len * 1000:.1f} x {course_h * 1000:.1f} mm, "
    f"running-bond offset {brick_node.offset}, mortar_size {brick_node.inputs['Mortar Size'].default_value:.3f} "
    f"({1000 * brick_node.inputs['Mortar Size'].default_value / map_scale[0]:.1f} mm horizontal)",
)
c1 = tuple(brick_node.inputs["Color1"].default_value)[:3]
c2 = tuple(brick_node.inputs["Color2"].default_value)[:3]
mortar = tuple(brick_node.inputs["Mortar"].default_value)[:3]
check(
    "dark brick palette",
    max(c1) < 0.09 and max(c2) < 0.16 and max(mortar) < 0.08,
    f"linear Color1={tuple(round(c, 3) for c in c1)} Color2={tuple(round(c, 3) for c in c2)} Mortar={tuple(round(c, 3) for c in mortar)}",
)


# ============================================================================ compositor bloom
print("=" * 78)
print("COMPOSITOR BLOOM GLARE")
ng = getattr(bpy.context.scene, "compositing_node_group", None)
glare = None
rl = None
gout = None
if ng is not None:
    for n in ng.nodes:
        if n.type == "GLARE":
            glare = n
        elif n.bl_idname == "CompositorNodeRLayers":
            rl = n
        elif n.bl_idname == "NodeGroupOutput":
            gout = n
bloom_ok = False
glare_detail = "no compositor node group"
if ng is not None and glare is not None and rl is not None and gout is not None:
    gtype = glare.inputs["Type"].default_value
    linked_in = any(l.from_node == rl and l.from_socket.name == "Image" and l.to_node == glare for l in ng.links)
    linked_out = any(l.from_node == glare and l.to_node == gout for l in ng.links)
    bloom_ok = (gtype == "Bloom" and linked_in and linked_out
                and glare.inputs["Strength"].default_value > 0.1 and bpy.context.scene.render.use_compositing)
    glare_detail = (f"group={ng.name}, Glare Type={gtype!r} Quality={glare.inputs['Quality'].default_value!r}, "
                    f"Threshold={glare.inputs['Threshold'].default_value:.2f}, Smoothness={glare.inputs['Smoothness'].default_value:.2f}, "
                    f"Strength={glare.inputs['Strength'].default_value:.2f}, Size={glare.inputs['Size'].default_value:.2f}, "
                    f"RenderLayers->Glare={linked_in}, Glare->Output={linked_out}, use_compositing={bpy.context.scene.render.use_compositing}")
check("compositor bloom glare wired into output", bloom_ok, glare_detail)

manifest_path = os.path.join(ROOT, "model.json")
manifest = json.load(open(manifest_path)) if os.path.exists(manifest_path) else {}
check(
    "Model Room manifest enables bloom",
    manifest.get("order") == 16 and manifest.get("shape") == "wide" and manifest.get("viewer", {}).get("bloom", 0) >= 0.3,
    f"order={manifest.get('order')} shape={manifest.get('shape')} accent={manifest.get('accent')} "
    f"viewer.bloom={manifest.get('viewer', {}).get('bloom')} threshold={manifest.get('viewer', {}).get('bloomThreshold')} "
    f"heroDirection={manifest.get('viewer', {}).get('heroDirection')}",
)


# ============================================================================ studio
print("=" * 78)
print("STUDIO: LIGHTS, CAMERAS, RENDER SETTINGS")
studio = bpy.data.collections.get("Studio")
lights = sorted([o for o in studio.objects if o.type == "LIGHT"], key=lambda o: o.name)
pink_lights = [o for o in lights if o.name.startswith("Light_PinkWash")]
check(
    "studio lights (cool fill + pink washes)",
    len(lights) == 7 and len(pink_lights) == 3
    and all(o.data.color[0] > 0.9 and o.data.color[1] < 0.2 for o in pink_lights),
    "; ".join(f"{o.name} {o.data.energy:.1f}W RGB({o.data.color[0]:.2f},{o.data.color[1]:.2f},{o.data.color[2]:.2f})" for o in lights),
)
cams = {name: bpy.data.objects.get(name) for name in ("Cam_Hero", "Cam_Front", "Cam_Detail", "Cam_Power")}
check(
    "four named cameras 1600x1000",
    all(c is not None and c.type == "CAMERA" and c.get("res_x") == 1600 and c.get("res_y") == 1000 for c in cams.values())
    and cams["Cam_Front"].data.type == "ORTHO" and abs(cams["Cam_Front"].data.ortho_scale - 2.52) < 1e-3,
    "; ".join(f"{n} loc=({c.location.x:.2f},{c.location.y:.2f},{c.location.z:.2f}) {'ORTHO '+format(c.data.ortho_scale,'.2f') if c.data.type=='ORTHO' else format(c.data.lens,'.0f')+'mm'}" for n, c in cams.items()),
)
check(
    "Cycles render defaults",
    bpy.context.scene.render.engine == "CYCLES" and bpy.context.scene.render.resolution_x == 1600
    and bpy.context.scene.render.resolution_y == 1000 and bpy.context.scene.view_settings.view_transform == "AgX",
    f"engine={bpy.context.scene.render.engine} {bpy.context.scene.render.resolution_x}x{bpy.context.scene.render.resolution_y} "
    f"view={bpy.context.scene.view_settings.view_transform}/{bpy.context.scene.view_settings.look} "
    f"samples={bpy.context.scene.cycles.samples} denoise={bpy.context.scene.cycles.use_denoising}",
)


# ============================================================================ coloured light on bricks
print("=" * 78)
print("NEON LIGHT VISIBLY CASTS COLOUR ONTO THE BRICKS")
hero_path = os.path.join(ROOT, "renders", "hero.png")
if os.path.exists(hero_path):
    hero = load_rgb(hero_path)
    hh, hw = hero.shape[:2]

    def patch(name, x, y, w, h):
        m = mean_rgb(hero[y:y + h, x:x + w])
        print(f"     hero.png {name:18s} mean sRGB=({m[0]:5.1f}, {m[1]:5.1f}, {m[2]:5.1f})  pinkness={pinkness(m):+5.1f}")
        return m

    near_a = patch("near (below P/E)", 420, 620, 480, 60)
    near_b = patch("near (below N)", 1000, 630, 320, 60)
    far_a = patch("far (upper right)", 1320, 100, 220, 100)
    far_b = patch("far (lower middle)", 1000, 900, 150, 80)
    near_p = max(pinkness(near_a), pinkness(near_b))
    far_p = max(pinkness(far_a), pinkness(far_b))
    check(
        "render: bricks glow pink near the tube, stay neutral far away",
        pinkness(near_a) > 15 and pinkness(near_b) > 10 and pinkness(far_a) < 8 and pinkness(far_b) < 8
        and near_p - far_p > 15 and (near_a[0] - near_a[1]) > 25,
        f"near pinkness {pinkness(near_a):+.1f} / {pinkness(near_b):+.1f} vs far {pinkness(far_a):+.1f} / {pinkness(far_b):+.1f} "
        f"(8-bit sRGB units; contrast {near_p - far_p:+.1f}); near R-G={near_a[0] - near_a[1]:+.1f}",
    )
    # Bloom halo: pixels just outside the tube on the dark bricks should carry glow.
    tube_hot = float((hero[..., 0] > 0.85).mean())
    print(f"     hero.png hot-pixel fraction (R>0.85): {tube_hot * 100:.2f}% of frame (tubes + bloom cores)")
else:
    check("renders/hero.png exists", False, "missing")

tex_files = ["brick_basecolor.jpg", "brick_emissive.jpg", "brick_normal.jpg", "brick_orm.jpg"]
tex_present = {f: os.path.getsize(os.path.join(TEX_DIR, f)) if os.path.exists(os.path.join(TEX_DIR, f)) else 0 for f in tex_files}
check("web wall textures present", all(tex_present.values()),
      ", ".join(f"{k} {v / 1024:.0f} KB" for k, v in tex_present.items()))
if all(tex_present.values()):
    base = load_rgb(os.path.join(TEX_DIR, "brick_basecolor.jpg"))
    emis = load_rgb(os.path.join(TEX_DIR, "brick_emissive.jpg"))
    norm = load_rgb(os.path.join(TEX_DIR, "brick_normal.jpg"))
    orm = load_rgb(os.path.join(TEX_DIR, "brick_orm.jpg"))
    th, tw = base.shape[:2]
    check("texture resolution 3072x1920", (tw, th) == (3072, 1920), f"{tw} x {th} ({tw / WALL_W:.0f} px/m across a {WALL_W:.1f} m wall)")
    # Regions: sign band (u 0.16..0.80, v 0.20..0.58) vs bottom-left corner (u 0.02..0.26, v 0.84..0.98)
    r0, r1 = int(0.20 * th), int(0.58 * th)
    c0, c1 = int(0.16 * tw), int(0.80 * tw)
    b_near = mean_rgb(base[r0:r1, c0:c1])
    e_near = mean_rgb(emis[r0:r1, c0:c1])
    r0f, r1f = int(0.84 * th), int(0.98 * th)
    c0f, c1f = int(0.02 * tw), int(0.26 * tw)
    b_far = mean_rgb(base[r0f:r1f, c0f:c1f])
    e_far = mean_rgb(emis[r0f:r1f, c0f:c1f])
    print(f"     brick_basecolor near band mean sRGB=({b_near[0]:.1f}, {b_near[1]:.1f}, {b_near[2]:.1f}) pinkness={pinkness(b_near):+.1f}")
    print(f"     brick_basecolor far corner mean sRGB=({b_far[0]:.1f}, {b_far[1]:.1f}, {b_far[2]:.1f}) pinkness={pinkness(b_far):+.1f}")
    print(f"     brick_emissive  near band mean sRGB=({e_near[0]:.1f}, {e_near[1]:.1f}, {e_near[2]:.1f}); far corner ({e_far[0]:.1f}, {e_far[1]:.1f}, {e_far[2]:.1f})")
    spill_frac = float((emis[..., 0] > 0.25).mean())
    check(
        "web maps: pink spill baked into brick colour and emissive map",
        pinkness(b_near) > 8 and pinkness(b_far) < 2 and pinkness(b_near) - pinkness(b_far) > 8
        and e_near[0] > 25 and e_near[0] > 2.5 * e_far[0] and spill_frac > 0.03,
        f"base pinkness near {pinkness(b_near):+.1f} vs far {pinkness(b_far):+.1f}; emissive R near {e_near[0]:.1f} vs far {e_far[0]:.1f}; "
        f"emissive spill covers {spill_frac * 100:.1f}% of wall pixels (R>0.25)",
    )
    nr = norm[..., 0] * 2.0 - 1.0
    ngreen = norm[..., 1] * 2.0 - 1.0
    check(
        "normal map carries brick relief",
        float(norm[..., 2].mean()) > 0.80 and float(nr.std()) > 0.04 and float(ngreen.std()) > 0.04,
        f"mean B={norm[..., 2].mean():.3f}, std(nx)={nr.std():.3f}, std(ny)={ngreen.std():.3f}",
    )
    check(
        "ORM: AO + high brick roughness, non-metal",
        orm[..., 0].min() < 0.60 and orm[..., 0].max() > 0.95 and 0.80 < float(orm[..., 1].mean()) < 0.94
        and float(orm[..., 2].max()) < 0.05,
        f"occlusion [{orm[..., 0].min():.2f}, {orm[..., 0].max():.2f}], roughness mean {orm[..., 1].mean():.3f} "
        f"[{orm[..., 1].min():.2f}, {orm[..., 1].max():.2f}], metallic max {orm[..., 2].max():.3f}",
    )


# ============================================================================ GLB audit
print("=" * 78)
print("WEB EXPORT (model.glb)")
glb_path = os.path.join(ROOT, "model.glb")
if os.path.exists(glb_path):
    import struct
    with open(glb_path, "rb") as fh:
        magic, version, length = struct.unpack("<4sII", fh.read(12))
        clen, ctype = struct.unpack("<II", fh.read(8))
        data = json.loads(fh.read(clen).decode("utf-8"))
    mats = {m["name"]: m for m in data.get("materials", [])}
    meshes = {m["name"]: m for m in data.get("meshes", [])}
    glb_tris = sum(data["accessors"][p["indices"]]["count"] // 3 for m in data["meshes"] for p in m["primitives"])
    neon_prim = meshes["Neon_OPEN_Curve"]["primitives"][0]
    neon_mat = data["materials"][neon_prim["material"]]
    brick_mat_glb = mats.get("Brick_Wall", {})
    brick_pbr = brick_mat_glb.get("pbrMetallicRoughness", {})
    node_names = {n.get("name") for n in data.get("nodes", [])}
    check(
        "GLB carries tube, wall, brackets, cable and power box",
        "Neon_OPEN_Curve" in meshes
        and {"Neon_OPEN", "Wall_Bricks", "Cable_HV", "Cable_Mains", "PowerBox_Body", "Bracket_01", "Bracket_23"} <= node_names,
        f"{len(meshes)} meshes, {len(data.get('nodes', []))} nodes, {len(data.get('materials', []))} materials, {glb_tris} triangles, "
        f"{os.path.getsize(glb_path) / 1e6:.2f} MB, roots={[data['nodes'][i].get('name') for i in data['scenes'][0]['nodes']]}",
    )
    neon_ext = neon_mat.get("extensions", {})
    check(
        "GLB neon material is emissive pink (KHR_materials_emissive_strength)",
        neon_mat.get("name") == "Neon_Pink" and neon_mat.get("emissiveFactor", [0, 0, 0])[0] > 0.9
        and neon_ext.get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 0) >= 5.0,
        f"Neon_Pink emissiveFactor={[round(c, 3) for c in neon_mat.get('emissiveFactor', [])]} "
        f"emissiveStrength={neon_ext.get('KHR_materials_emissive_strength', {}).get('emissiveStrength')} tris={data['accessors'][neon_prim['indices']]['count'] // 3}",
    )
    check(
        "GLB brick wall carries base colour, ORM, normal and emissive maps",
        all(k in brick_pbr for k in ("baseColorTexture", "metallicRoughnessTexture")) and "occlusionTexture" in brick_mat_glb
        and "normalTexture" in brick_mat_glb and "emissiveTexture" in brick_mat_glb
        and brick_mat_glb.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 0) > 0.5
        and len(data.get("images", [])) == 4 and all(i.get("mimeType") == "image/jpeg" for i in data.get("images", [])),
        f"baseColorTexture=yes, metallicRoughnessTexture=yes, occlusionTexture=yes, normalTexture=yes, emissiveTexture=yes, "
        f"emissiveStrength={brick_mat_glb.get('extensions', {}).get('KHR_materials_emissive_strength', {}).get('emissiveStrength')}, "
        f"images={[i.get('name') for i in data.get('images', [])]}",
    )
    check(
        "GLB has no cameras, lights or animations",
        not data.get("cameras") and not data.get("animations") and "KHR_lights_punctual" not in data.get("extensions", {}),
        f"cameras={len(data.get('cameras', []))} lights=0 animations={len(data.get('animations', []))} extensionsUsed={data.get('extensionsUsed', [])}",
    )
else:
    check("model.glb exists", False, "missing")


print("=" * 78)
if failures:
    print(f"AUDIT FAILED ({len(failures)}): {failures}")
    sys.exit(1)
print("AUDIT PASSED: all checks passed")
