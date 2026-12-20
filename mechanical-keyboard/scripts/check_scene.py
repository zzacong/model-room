"""Read-only audit of Keycap Sixty: collections, ANSI layout, keycap geometry,
chassis recess, rubber feet and the rear USB-C port.

Run: Blender -b scene.blend --python scripts/check_scene.py
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MM = 0.001
PITCH = 19.05
ROW_UNITS = [15.0] * 5
ROW_COUNTS = [14, 14, 13, 12, 8]

failures = []


def check(label, condition, detail):
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if not condition:
        failures.append(label)


def world_verts_mm(obj):
    return [tuple(c / MM for c in (obj.matrix_world @ v.co)) for v in obj.data.vertices]


def make_bvh(obj, material_index=None):
    verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
    faces = [
        tuple(p.vertices)
        for p in obj.data.polygons
        if material_index is None or p.material_index == material_index
    ]
    return BVHTree.FromPolygons(verts, faces)


def ray(bvh, origin_mm, direction):
    origin = Vector(origin_mm) * MM
    hit = bvh.ray_cast(origin, Vector(direction).normalized())
    if hit[0] is None:
        return None
    return tuple(c / MM for c in hit[0])


def ray_down(bvh, x, y, z=80.0):
    return ray(bvh, (x, y, z), (0, 0, -1))


def mesh_is_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    closed = all(len(edge.link_faces) == 2 for edge in bm.edges)
    bm.free()
    return closed


def island_count(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    seen = set()
    islands = 0
    for vert in bm.verts:
        if vert.index in seen:
            continue
        islands += 1
        stack = [vert]
        seen.add(vert.index)
        while stack:
            current = stack.pop()
            for edge in current.link_edges:
                other = edge.other_vert(current)
                if other.index not in seen:
                    seen.add(other.index)
                    stack.append(other)
    bm.free()
    return islands


def bbox_mm(obj, predicate=None):
    pts = world_verts_mm(obj)
    if predicate is not None:
        pts = [p for p in pts if predicate(p)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


# ----------------------------------------------------------------------------- collections
keyboard = bpy.data.collections.get("Keyboard")
check("Keyboard collection", keyboard is not None, "Keyboard root present" if keyboard else "missing")
sub = {c.name: c for c in (keyboard.children if keyboard else [])}
keycaps = [o for o in sub.get("Keycaps", []).objects if o.type == "MESH"] if "Keycaps" in sub else []
chassis = [o for o in sub.get("Chassis", []).objects if o.type == "MESH"] if "Chassis" in sub else []
accessories = [o for o in sub.get("Accessories", []).objects if o.type == "MESH"] if "Accessories" in sub else []
check(
    "separate collections",
    set(sub) == {"Keycaps", "Chassis", "Accessories"} and len(keycaps) == 61 and len(chassis) == 3 and len(accessories) == 7,
    f"Keycaps={len(keycaps)} Chassis={len(chassis)} Accessories={len(accessories)} plus Studio={bpy.data.collections.get('Studio') is not None}",
)
check(
    "chassis objects",
    {o.name for o in chassis} == {"Chassis_Case", "Chassis_MountingPlate", "Chassis_Switches"},
    sorted(o.name for o in chassis),
)
check(
    "accessory objects",
    {o.name for o in accessories}
    == {
        "Accessory_Foot_FrontLeft",
        "Accessory_Foot_FrontRight",
        "Accessory_Foot_RearLeft",
        "Accessory_Foot_RearRight",
        "Accessory_USBC_Back",
        "Accessory_USBC_Shell",
        "Accessory_USBC_Tongue",
    },
    sorted(o.name for o in accessories),
)

mods = [(o.name, m.name) for o in bpy.data.objects for m in o.modifiers]
check("modifiers applied", not mods, f"modifiers: {mods or 'none'}")

# ----------------------------------------------------------------------------- ANSI layout
colour_counts = {}
for obj in keycaps:
    colour = obj.get("cap_colour", "?")
    colour_counts[colour] = colour_counts.get(colour, 0) + 1
check(
    "colourway",
    colour_counts == {"cream": 44, "graphite": 16, "orange": 1}
    and bpy.data.objects["Keycap_Esc"].get("cap_colour") == "orange",
    f"counts {colour_counts}, orange key = {[o.name for o in keycaps if o.get('cap_colour') == 'orange']}",
)

rows = {r: [] for r in range(5)}
row_counts = [0] * 5
for obj in keycaps:
    r = int(obj["row"])
    rows[r].append(obj)
    row_counts[r] += 1
check("61 keycaps in 5 rows", row_counts == ROW_COUNTS, f"row counts {row_counts}")
row_sums = [round(sum(float(o["units"]) for o in rows[r]), 4) for r in range(5)]
check("ANSI row widths 15u", row_sums == ROW_UNITS, f"row widths {row_sums} u")

layout_ok = True
layout_detail = ""
expected_row_y = [(2 - r) * PITCH for r in range(5)]
for r in range(5):
    ordered = sorted(rows[r], key=lambda o: bbox_mm(o)[0] + bbox_mm(o)[1])
    cursor = -ROW_UNITS[r] * PITCH / 2
    for obj in ordered:
        x0, x1, y0, y1, z0, z1 = bbox_mm(obj)
        units = float(obj["units"])
        expected_w = units * PITCH - 1.25
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        expected_cx = cursor + units * PITCH / 2
        cursor += units * PITCH
        if (
            abs((x1 - x0) - expected_w) > 0.08
            or abs((y1 - y0) - (PITCH - 1.25)) > 0.08
            or abs(cx - expected_cx) > 0.08
            or abs(cy - expected_row_y[r]) > 0.08
        ):
            layout_ok = False
            layout_detail = f"{obj.name}: width {x1 - x0:.2f} (expect {expected_w:.2f}), centre ({cx:.2f},{cy:.2f}) expect ({expected_cx:.2f},{expected_row_y[r]:.2f})"
            break
    if not layout_ok:
        break
xs_all = [bbox_mm(o)[0] for o in keycaps] + [bbox_mm(o)[1] for o in keycaps]
ys_all = [bbox_mm(o)[2] for o in keycaps] + [bbox_mm(o)[3] for o in keycaps]
field_w = max(xs_all) - min(xs_all)
field_d = max(ys_all) - min(ys_all)
check(
    "pitch, key sizes and centring",
    layout_ok
    and abs(field_w - (15 * PITCH - 1.25)) < 0.2
    and abs(field_d - (5 * PITCH - 1.25)) < 0.2,
    layout_detail or f"key field {field_w:.2f} x {field_d:.2f} mm, every cap centred on the ANSI grid",
)

# ----------------------------------------------------------------------------- keycap form
def keycap_body_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index == 1], context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    closed = all(len(edge.link_faces) == 2 for edge in bm.edges)
    bm.free()
    return closed


all_closed = all(keycap_body_closed(o) for o in keycaps)
check(
    "keycap bodies are closed solids",
    all_closed,
    f"{sum(keycap_body_closed(o) for o in keycaps)}/61 closed shell meshes; legends are raised inlays",
)

two_slots = all(len(o.data.materials) == 2 for o in keycaps)
legend_polys = [sum(1 for p in o.data.polygons if p.material_index == 1) for o in keycaps]
check(
    "legend geometry on every key",
    two_slots and min(legend_polys) > 0,
    f"min legend faces {min(legend_polys)}, max {max(legend_polys)}, material slots 2 on all",
)

legend_centred = True
legend_offender = ""
concave_ok = True
concave_offender = ""
concave_min = 1e9
for obj in keycaps:
    cap_verts = world_verts_mm(obj)
    cx = (min(p[0] for p in cap_verts) + max(p[0] for p in cap_verts)) / 2
    cy = (min(p[1] for p in cap_verts) + max(p[1] for p in cap_verts)) / 2
    legend_ids = set()
    for poly in obj.data.polygons:
        if poly.material_index == 1:
            legend_ids.update(poly.vertices)
    legend_pts = [cap_verts[i] for i in legend_ids]
    lcx = (min(p[0] for p in legend_pts) + max(p[0] for p in legend_pts)) / 2
    lcy = (min(p[1] for p in legend_pts) + max(p[1] for p in legend_pts)) / 2
    cap_x0, cap_x1, cap_y0, cap_y1, _, _ = bbox_mm(obj)
    leg_w = max(p[0] for p in legend_pts) - min(p[0] for p in legend_pts)
    leg_d = max(p[1] for p in legend_pts) - min(p[1] for p in legend_pts)
    if (
        abs(lcx - cx) > 0.45
        or abs(lcy - cy) > 0.55
        or min(p[0] for p in legend_pts) < cap_x0 + 1.5
        or max(p[0] for p in legend_pts) > cap_x1 - 1.5
        or min(p[1] for p in legend_pts) < cap_y0 + 1.5
        or max(p[1] for p in legend_pts) > cap_y1 - 1.5
    ):
        legend_centred = False
        legend_offender = (
            f"{obj.name}: legend centre ({lcx - cx:+.2f}, {lcy - cy:+.2f}) mm off key centre, "
            f"size {leg_w:.1f} x {leg_d:.1f} mm"
        )
        break
    # The cap body only: rays must measure the dished plastic, not the raised legend.
    bvh = make_bvh(obj, material_index=0)
    centre = ray_down(bvh, cx, cy)
    samples = [ray_down(bvh, cx + dx, cy + dy) for dx, dy in ((4.5, 0), (-4.5, 0), (0, 4.5), (0, -4.5))]
    if centre is None or any(s is None for s in samples):
        concave_ok = False
        concave_offender = f"{obj.name}: ray missed the key top"
        break
    delta = sum(s[2] for s in samples) / 4.0 - centre[2]
    concave_min = min(concave_min, delta)
    if delta < 0.05:
        concave_ok = False
        concave_offender = f"{obj.name}: rim {delta:+.3f} mm vs centre"
        break
check("legends centred on every keycap", legend_centred, legend_offender or "all 61 legend blocks centred within 0.45 x 0.55 mm")
check(
    "concave key tops",
    concave_ok,
    concave_offender or f"mean rim rise at +/-4.5 mm is {concave_min:.3f} mm minimum across 61 keys",
)

taper_ok = True
taper_min = 1e9
for obj in keycaps:
    x0, x1, y0, y1, z0, z1 = bbox_mm(obj)
    band = bbox_mm(obj, lambda p: p[2] > z1 - 2.6)
    taper_x = (x1 - x0) - (band[1] - band[0])
    taper_y = (y1 - y0) - (band[3] - band[2])
    taper_min = min(taper_min, taper_x, taper_y)
    if taper_x < 1.9 or taper_y < 1.9:
        taper_ok = False
        break
check("tapered, bevelled keycap walls", taper_ok, f"top shoulder is at least {taper_min:.2f} mm narrower per side than the skirt")

key_z0 = min(bbox_mm(o)[4] for o in keycaps)
key_z1 = max(bbox_mm(o)[5] for o in keycaps)
check("keycap height", 24.0 < key_z1 < 26.5 and 15.0 < key_z0 < 16.0, f"skirts start at {key_z0:.2f} mm, tallest key top {key_z1:.2f} mm")

# ----------------------------------------------------------------------------- chassis + plate
case = bpy.data.objects["Chassis_Case"]
plate = bpy.data.objects["Chassis_MountingPlate"]
switches = bpy.data.objects["Chassis_Switches"]
cx0, cx1, cy0, cy1, cz0, cz1 = bbox_mm(case)
check(
    "aluminium chassis size",
    abs(cx1 - cx0 - 310.0) < 0.1 and abs(cy1 - cy0 - 118.5) < 0.1 and abs(cz0 - 1.8) < 0.05 and abs(cz1 - 16.0) < 0.05,
    f"{cx1 - cx0:.2f} x {cy1 - cy0:.2f} x {cz1 - cz0:.2f} mm (z {cz0:.2f}..{cz1:.2f})",
)
check("chassis is a closed solid", mesh_is_closed(case), "every edge has two faces")
case_bvh = make_bvh(case)
floor_hit = ray_down(case_bvh, 0.0, 48.5)
rim_hit = ray_down(case_bvh, 0.0, 55.5)
recess = (rim_hit[2] - floor_hit[2]) if (floor_hit and rim_hit) else -1.0
check("recessed mounting pocket", recess > 4.0, f"pocket floor {floor_hit[2]:.2f} mm below rim {rim_hit[2]:.2f} mm (depth {recess:.2f} mm)")

px0, px1, py0, py1, pz0, pz1 = bbox_mm(plate)
plate_bvh = make_bvh(plate)
plate_gap = ray_down(plate_bvh, -ROW_UNITS[0] * PITCH / 2 + PITCH / 2, (2 + 1.5) * PITCH / 2 + PITCH / 2)
# simpler fixed gap: between Esc and Tab holes at y midway between rows 0 and 1
plate_gap = ray_down(plate_bvh, -133.35, 28.575)
holes_miss = all(ray_down(plate_bvh, (bbox_mm(o)[0] + bbox_mm(o)[1]) / 2, (bbox_mm(o)[2] + bbox_mm(o)[3]) / 2) is None for o in keycaps)
check(
    "recessed mounting plate",
    mesh_is_closed(plate)
    and abs(px1 - px0 - 291.2) < 0.1
    and abs(py1 - py0 - 100.7) < 0.1
    and plate_gap is not None
    and abs(plate_gap[2] - 12.23) < 0.03
    and plate_gap[2] < rim_hit[2] - 3.0,
    f"{px1 - px0:.2f} x {py1 - py0:.2f} x {pz1 - pz0:.2f} mm, top at {plate_gap[2]:.2f} mm = {rim_hit[2] - plate_gap[2]:.2f} mm below the rim",
)
check("plate switch cut-outs", holes_miss, "61 square holes open at the key centres")
check("switch housings", island_count(switches) == 61 and mesh_is_closed(switches), f"{island_count(switches)} closed housings, top at {bbox_mm(switches)[5]:.2f} mm")
check(
    "keycaps seated over switches",
    key_z0 > plate_gap[2] + 2.5 and bbox_mm(switches)[5] > key_z0,
    f"skirt bottom {key_z0:.2f} mm sits {key_z0 - plate_gap[2]:.2f} mm above the plate, housing tops reach {bbox_mm(switches)[5]:.2f} mm into the hollow skirts",
)

# ----------------------------------------------------------------------------- rubber feet
feet = [o for o in accessories if o.name.startswith("Accessory_Foot_")]
feet_ok = len(feet) == 4 and all(mesh_is_closed(o) for o in feet)
quadrants = set()
foot_report = []
for obj in feet:
    x0, x1, y0, y1, z0, z1 = bbox_mm(obj)
    quadrants.add((1 if (x0 + x1) > 0 else -1, 1 if (y0 + y1) > 0 else -1))
    foot_report.append((round((x0 + x1) / 2, 1), round((y0 + y1) / 2, 1), round(z1, 2)))
    if abs((x1 - x0) - 24.0) > 0.05 or abs((y1 - y0) - 10.0) > 0.05 or abs(z0) > 0.02 or abs(z1 - 1.85) > 0.05:
        feet_ok = False
check(
    "four rubber feet underneath",
    feet_ok and len(quadrants) == 4 and all(abs(fx) < 155 and abs(fy) < 59.25 for fx, fy, _ in foot_report),
    f"{len(feet)} closed pill pads at (x,y) mm {sorted((fx, fy) for fx, fy, _ in foot_report)}, tops {foot_report[0][2]} mm meet chassis bottom {cz0:.2f} mm",
)

# ----------------------------------------------------------------------------- rear USB-C port
shell = bpy.data.objects["Accessory_USBC_Shell"]
tongue = bpy.data.objects["Accessory_USBC_Tongue"]
back = bpy.data.objects["Accessory_USBC_Back"]
rear_face_y = cy1
sx0, sx1, sy0, sy1, sz0, sz1 = bbox_mm(shell)
tx0, tx1, ty0, ty1, tz0, tz1 = bbox_mm(tongue)
check(
    "USB-C socket parts",
    all(mesh_is_closed(o) for o in (shell, tongue, back)) and abs(sx1 - sx0 - 9.5) < 0.05 and abs(sz1 - sz0 - 3.5) < 0.05 and abs(ty1 - ty0 - 2.7) < 0.05,
    f"shell {sx1 - sx0:.2f} x {sz1 - sz0:.2f} mm, y {sy0:.2f}..{sy1:.2f}; tongue {ty1 - ty0:.2f} mm long, front y {ty1:.2f}",
)
recess_back = ray(case_bvh, (6.5, 80.0, 7.6), (0, -1, 0))
rear_solid = [
    ray(case_bvh, (x, 80.0, 7.6), (0, -1, 0)) for x in (-22.0, 22.0)
]
above_recess = ray(case_bvh, (0.0, 80.0, 12.0), (0, -1, 0))
shell_front_hit = ray(make_bvh(shell), (4.5, 80.0, 7.6), (0, -1, 0))
tongue_front_hit = ray(make_bvh(tongue), (0.0, 80.0, 7.6), (0, -1, 0))
check(
    "milled rear USB-C recess",
    recess_back is not None
    and recess_back[1] < rear_face_y - 5.0
    and all(h is not None and abs(h[1] - rear_face_y) < 0.08 for h in rear_solid)
    and above_recess is not None
    and abs(above_recess[1] - rear_face_y) < 0.08,
    f"recess back wall at y={recess_back[1]:.2f} mm ({rear_face_y - recess_back[1]:.2f} mm deep from rear face y={rear_face_y:.2f}); wall solid beside and above the slot",
)
check(
    "USB-C port sits recessed inside",
    shell_front_hit is not None
    and tongue_front_hit is not None
    and shell_front_hit[1] < rear_face_y - 1.5
    and tongue_front_hit[1] < rear_face_y - 1.5,
    f"shell lip at y={shell_front_hit[1]:.2f} mm ({rear_face_y - shell_front_hit[1]:.2f} mm inside), tongue front {rear_face_y - tongue_front_hit[1]:.2f} mm inside the rear face",
)

# ----------------------------------------------------------------------------- totals
all_keyboard = keycaps + chassis + accessories
triangles = 0
for obj in all_keyboard:
    mesh = obj.data
    mesh.calc_loop_triangles()
    triangles += len(mesh.loop_triangles)
print(f"     keyboard objects: {len(all_keyboard)} (61 keycaps + 3 chassis + 7 accessories), {triangles} triangles")
print("CHECK", "FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
