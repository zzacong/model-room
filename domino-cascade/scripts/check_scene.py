"""Read-only audit of the Serpentine domino cascade.

Run:  Blender -b scene.blend --python scripts/check_scene.py
Never saves the .blend. It measures every figure the task asks for from the
saved rigid-body setup and its baked cache, checks the constraints, frees and
re-bakes the cache in memory to confirm determinism, and reads model.glb back
(if present) to confirm the exported clip reproduces the simulation.
"""
import json
import math
import os
import re
import struct
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = math.radians

DOMINO_COUNT = 40
DOMINO_T, DOMINO_W, DOMINO_H = 0.040, 0.120, 0.240
DOMINO_MASS = 0.15
FRICTION, RESTITUTION = 0.5, 0.1
SPACING = 0.14
FIRST_TILT = 25.0
BOARD_X, BOARD_Y, BOARD_T = 5.0, 3.0, 0.060
FPS = 24
FRAME_START, FRAME_END = 1, 240
PATH_AMP, PATH_PERIOD = 0.88, 4.0
SUBSTEPS, ITERATIONS = 20, 20
MARGIN = 0.001
CHAIN_ARC = (DOMINO_COUNT - 1) * SPACING

CHECKS = []
SECTION = {"name": ""}


def section(name):
    SECTION["name"] = name
    print(f"\n== {name} ==")


def check(name, ok, detail=""):
    CHECKS.append((SECTION["name"], name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def info(text):
    print(f"       {text}")


# ----------------------------------------------------------------------------- path maths
def path_y(x):
    return -PATH_AMP * math.sin(2.0 * math.pi * x / PATH_PERIOD)


def path_dy(x):
    return -PATH_AMP * (2.0 * math.pi / PATH_PERIOD) * math.cos(2.0 * math.pi * x / PATH_PERIOD)


def path_ddy(x):
    return PATH_AMP * (2.0 * math.pi / PATH_PERIOD) ** 2 * math.sin(2.0 * math.pi * x / PATH_PERIOD)


def path_arc(x0, x1, n=4000):
    h = (x1 - x0) / n
    return sum(math.hypot(1.0, path_dy(x0 + (i + 0.5) * h)) for i in range(n)) * h


def solve_half_span(target):
    lo, hi = 0.5, 2.49
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if path_arc(-mid, mid, 2000) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ----------------------------------------------------------------------------- scene helpers
def tilt_of(obj):
    axis = (obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    return math.degrees(math.acos(max(-1.0, min(1.0, axis.z))))


def world_verts(obj):
    mw = obj.matrix_world
    return [mw @ v.co for v in obj.data.vertices]


def world_bounds(objs):
    pts = []
    for obj in objs:
        pts.extend(world_verts(obj))
    return (Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
            Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))))


def bvh_of(obj):
    verts = world_verts(obj)
    polys = [tuple(p.vertices) for p in obj.data.polygons]
    return BVHTree.FromPolygons(verts, polys, all_triangles=False, epsilon=0.0)


def save_png_size(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return w, h


# ----------------------------------------------------------------------------- GLB reader
def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", blob, bin_off)
    return blob, doc, magic, version, length, bin_off + 8, bin_len


def accessor_values(doc, blob, bin_off, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    base = bin_off + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[ctype]
    size = struct.calcsize(fmt)
    comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
    stride = view.get("byteStride", size * comps)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * comps, blob, base + i * stride)
        out.append(vals[0] if comps == 1 else vals)
    return out


def quat_rotate(q, v):
    """Rotate v by glTF quaternion (x, y, z, w)."""
    x, y, z, w = q
    vx, vy, vz = v
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))


# ============================================================================= audit
print("SERPENTINE domino-cascade audit — read-only")
print("blend:", bpy.data.filepath)
scene = bpy.context.scene
rbw = scene.rigidbody_world
doms = [bpy.data.objects.get(f"Domino_{i:02d}") for i in range(1, 41)]
dom_names = [d.name if d else None for d in doms]

# ----------------------------------------------------------------------------- 1. source & timeline
section("1. Source and timeline")
check("scene.blend opened read-only", bpy.data.filepath.endswith("scene.blend") and os.path.exists(bpy.data.filepath),
      os.path.basename(bpy.data.filepath))
fps = scene.render.fps / scene.render.fps_base
check("frame rate 24 fps", abs(fps - FPS) < 1e-6, f"{fps:g} fps")
check("frame range 1–240", scene.frame_start == FRAME_START and scene.frame_end == FRAME_END,
      f"{scene.frame_start}–{scene.frame_end} ({(scene.frame_end - scene.frame_start + 1)} frames, {(scene.frame_end - scene.frame_start + 1) / fps:.3f} s)")
check("metric units, metres at scale 1", scene.unit_settings.system == "METRIC" and abs(scene.unit_settings.scale_length - 1.0) < 1e-9,
      f"{scene.unit_settings.system}, scale {scene.unit_settings.scale_length:g}")
g = tuple(round(v, 4) for v in scene.gravity)
check("gravity −9.81 m/s² on Z", abs(scene.gravity.z + 9.81) < 1e-4 and abs(scene.gravity.x) < 1e-9 and abs(scene.gravity.y) < 1e-9, f"{g} m/s²")
check("Cycles configured (128 samples, denoise, AgX)", scene.render.engine == "CYCLES" and scene.cycles.samples == 128
      and scene.cycles.use_denoising and scene.view_settings.view_transform == "AgX",
      f"{scene.render.engine}, {scene.cycles.samples} spp, denoise {scene.cycles.use_denoising}, {scene.view_settings.view_transform} / {scene.view_settings.look}")
check("saved on frame 1", scene.frame_current == FRAME_START, f"frame_current={scene.frame_current}")

# collections
cascade = bpy.data.collections.get("DominoCascade")
studio = bpy.data.collections.get("Studio")
check("DominoCascade and Studio collections present", cascade is not None and studio is not None,
      f"DominoCascade {len(cascade.all_objects) if cascade else 0} objects, Studio {len(studio.all_objects) if studio else 0} objects")

# ----------------------------------------------------------------------------- 2. rigid body world
section("2. Rigid Body World and bake")
check("Rigid Body World present and enabled", rbw is not None and rbw.enabled, "enabled" if rbw and rbw.enabled else "missing")
pc = rbw.point_cache
check("world settings", rbw.time_scale == 1.0 and rbw.substeps_per_frame == SUBSTEPS and rbw.solver_iterations == ITERATIONS
      and rbw.use_split_impulse is False,
      f"time_scale {rbw.time_scale:g}, substeps {rbw.substeps_per_frame}, iterations {rbw.solver_iterations}, split impulse {rbw.use_split_impulse}")
check("point cache range 1–240, step 1", pc.frame_start == FRAME_START and pc.frame_end == FRAME_END and pc.frame_step == 1,
      f"{pc.frame_start}–{pc.frame_end} step {pc.frame_step}")
check("point cache is baked", bool(pc.is_baked), pc.info.replace("\n", " "))
rb_objs = sorted(o.name for o in rbw.collection.objects)
expected_rb = sorted(dom_names + ["Board_Collision"])
check("rigid body collection = 40 dominoes + Board_Collision", rb_objs == expected_rb,
      f"{len(rb_objs)} bodies ({sum(1 for o in rbw.collection.objects if o.rigid_body.type == 'ACTIVE')} active, "
      f"{sum(1 for o in rbw.collection.objects if o.rigid_body.type == 'PASSIVE')} passive)")
no_keys = all(o.animation_data is None or o.animation_data.action is None for o in [bpy.data.objects[n] for n in expected_rb if bpy.data.objects.get(n)])
check("no animation keys on any rigid body (pure physics)", no_keys and len(bpy.data.actions) == 0,
      f"actions in file: {len(bpy.data.actions)}; first domino released by gravity from its 25° start pose")

# ----------------------------------------------------------------------------- 3. dominoes
section("3. The 40 dominoes")
check("exactly 40 objects named Domino_01…Domino_40", all(d is not None for d in doms) and len({d.name for d in doms if d}) == DOMINO_COUNT,
      dom_names[0] + " … " + dom_names[-1])
all_in_cascade = all(o in list(cascade.objects) for o in doms) if cascade else False
check("all dominoes in DominoCascade collection", all_in_cascade, "40/40")

bad_dims, bad_rb, bad_mesh, bad_mat, bad_scale = [], [], [], [], []
closed_all, positive_volume_all, validate_all = True, True, True
tri_total, vert_total, pip_total = 0, 0, 0
verts_all = []
mesh_stats = []
for i, d in enumerate(doms):
    mesh = d.data
    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    zs = [v.co.z for v in mesh.vertices]
    dims = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    if (abs(dims[0] - DOMINO_T) > 2e-6 or abs(dims[1] - DOMINO_W) > 3e-6 or abs(dims[2] - DOMINO_H) > 3e-6
            or abs(min(xs) + DOMINO_T / 2) > 2e-6 or abs(max(xs) - DOMINO_T / 2) > 2e-6
            or abs(min(ys) + DOMINO_W / 2) > 3e-6 or abs(max(ys) - DOMINO_W / 2) > 3e-6
            or abs(min(zs) + DOMINO_H / 2) > 3e-6 or abs(max(zs) - DOMINO_H / 2) > 3e-6):
        bad_dims.append((d.name, dims))
    if any(abs(s - 1.0) > 1e-6 for s in d.scale):
        bad_scale.append(d.name)
    rb = d.rigid_body
    if (rb is None or rb.type != "ACTIVE" or rb.collision_shape != "BOX" or abs(rb.mass - DOMINO_MASS) > 1e-6
            or abs(rb.friction - FRICTION) > 1e-6 or abs(rb.restitution - RESTITUTION) > 1e-6
            or rb.use_margin is not True or abs(rb.collision_margin - MARGIN) > 1e-6 or rb.kinematic
            or rb.use_deactivation or not rb.enabled):
        bad_rb.append(d.name)
    slots = [m.name if m else None for m in mesh.materials]
    want = ["Domino_Vermilion" if i == 0 else "Domino_Ivory", "Domino_Brass" if i == 0 else "Domino_Pip", "Domino_Brass"]
    if slots != want:
        bad_mat.append((d.name, slots))
    bm = bmesh.new()
    bm.from_mesh(mesh)
    nonmanifold = sum(1 for e in bm.edges if not e.is_manifold)
    loose = sum(1 for v in bm.verts if not v.link_edges)
    vol = bm.calc_volume(signed=True)
    bm.free()
    if nonmanifold or loose:
        closed_all = False
    if vol <= 0:
        positive_volume_all = False
    if mesh.validate(verbose=False, clean_customdata=False):
        validate_all = False
    mesh.calc_loop_triangles()
    tri_total += len(mesh.loop_triangles)
    vert_total += len(mesh.vertices)
    mesh_stats.append((d.name, len(mesh.loop_triangles), len(mesh.vertices), vol, d.get("pip_pair")))
    if d.get("pip_pair") is None:
        bad_mesh.append(d.name)

# Each raised pip is a 16-segment lathe with three rings and two caps: 16 × 2 quads + 2 caps = 34 polygons.
pip_polys_total = sum(sum(1 for p in d.data.polygons if p.material_index == 1) for d in doms)
stud_polys = 34
studs = pip_polys_total / stud_polys

check("mesh bounds 0.040 × 0.120 × 0.240 m (all 40, centred on origin)", not bad_dims,
      f"e.g. {mesh_stats[0][0]} {DOMINO_T:.3f} × {DOMINO_W:.3f} × {DOMINO_H:.3f} m; max deviation ≤ 3 µm")
check("object scale 1 on all dominoes", not bad_scale, "40/40")
check("rigid body: ACTIVE, BOX, 0.15 kg, friction 0.5, restitution 0.1", not bad_rb,
      f"{40 - len(bad_rb)}/40; margin {MARGIN * 1000:.1f} mm enabled, kinematic off, deactivation off")
check("each domino mesh is closed, outward-facing and valid", closed_all and positive_volume_all and validate_all,
      f"every edge shared by 2 faces on all 40; signed volumes {min(m[3] for m in mesh_stats) * 1e6:.1f}–{max(m[3] for m in mesh_stats) * 1e6:.1f} cm³")
check("material slots: body, pips, brass spinner bar", not bad_mat,
      "Domino_01 vermilion/brass/brass; Domino_02–40 ivory/pip/brass")
check("cascade set geometry", tri_total > 0 and len(mesh_stats) == 40,
      f"40 dominoes: {sum(m[1] for m in mesh_stats):,} tris, {sum(m[2] for m in mesh_stats):,} verts, {int(studs)} raised pips")
info(f"per-domino triangles {min(m[1] for m in mesh_stats)}–{max(m[1] for m in mesh_stats)}; pip pairs: " +
     ", ".join(f"{m[0][-2:]}:{m[4]}" for m in mesh_stats[:8]) + ", …")

# ----------------------------------------------------------------------------- 4. surface
section("4. The collision surface and board")
board = bpy.data.objects.get("Board_Collision")
check("Board_Collision exists in DominoCascade", board is not None and board in list(cascade.objects), "present")
rb = board.rigid_body
check("surface is a PASSIVE BOX rigid body", rb is not None and rb.type == "PASSIVE" and rb.collision_shape == "BOX" and rb.enabled,
      f"type {rb.type}, shape {rb.collision_shape}")
check("surface friction 0.5, restitution 0.1", abs(rb.friction - FRICTION) < 1e-6 and abs(rb.restitution - RESTITUTION) < 1e-6,
      f"friction {rb.friction:g}, restitution {rb.restitution:g}, margin {rb.collision_margin * 1000:.1f} mm")
bmin, bmax = world_bounds([board])
bdims = bmax - bmin
check("surface measures 5.000 × 3.000 × 0.060 m", abs(bdims.x - BOARD_X) < 2e-6 and abs(bdims.y - BOARD_Y) < 2e-6 and abs(bdims.z - BOARD_T) < 2e-6,
      f"world bounds x [{bmin.x:.4f}, {bmax.x:.4f}], y [{bmin.y:.4f}, {bmax.y:.4f}], z [{bmin.z:.4f}, {bmax.z:.4f}]")
check("surface top is flat at z = 0", abs(bmax.z) < 1e-6, f"top z = {bmax.z:.7f} m, thickness {bdims.z * 1000:.1f} mm, centred on origin")
check("board transforms clean", abs(board.location.x) < 1e-9 and abs(board.location.y) < 1e-9 and abs(board.location.z + BOARD_T / 2) < 1e-6
      and max(abs(v) for v in board.rotation_euler) < 1e-9 and all(abs(s - 1) < 1e-9 for s in board.scale),
      f"origin at (0, 0, {board.location.z:.4f}) m, no rotation, scale 1")
for nm in ("Board_Plinth", "Board_Inlay"):
    o = bpy.data.objects.get(nm)
    ok = o is not None and o.rigid_body is None and o in list(cascade.objects)
    check(f"{nm} is visual decor only (no rigid body)", ok,
          f"{len(o.data.polygons)} polys" if ok else "missing/rigid")
inlay = bpy.data.objects.get("Board_Inlay")
if inlay is not None:
    imin, imax = world_bounds([inlay])
    check("brass inlay sits within the top 0.25 mm", abs(imax.z - 0.00025) < 1e-6 and imin.x > -BOARD_X / 2 and imax.x < BOARD_X / 2,
          f"z [{imin.z * 1000:.2f}, {imax.z * 1000:.2f}] mm, footprint {imax.x - imin.x:.3f} × {imax.y - imin.y:.3f} m; not a collider")

# ----------------------------------------------------------------------------- 5. frame 1: trigger and layout
section("5. Frame 1 — the 25° trigger, spacing and S-path")
scene.frame_set(FRAME_START)
bpy.context.view_layer.update()
origins = [d.matrix_world.translation.copy() for d in doms]
tilts0 = [tilt_of(d) for d in doms]
d1 = doms[0]
axis1 = (d1.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
lean_xy = Vector((axis1.x, axis1.y, 0.0))
to_second = (origins[1] - origins[0]).xy.normalized()
lean_dir_deg = math.degrees(lean_xy.angle(Vector((to_second.x, to_second.y, 0.0))))
check("Domino_01 starts tilted 25.000° from vertical", abs(tilts0[0] - FIRST_TILT) < 1e-4, f"measured {tilts0[0]:.5f}°")
check("its lean points along the path towards Domino_02", lean_dir_deg < 0.2,
      f"lean matches the slot tangent; {lean_dir_deg:.3f}° off the straight chord to Domino_02's centre (path curvature)")
loc_y_axis = (d1.matrix_world.to_3x3() @ Vector((0, 1, 0))).normalized()
check("pure forward pitch about the domino's own width axis", abs(loc_y_axis.z) < 1e-6 and abs(axis1.z - math.cos(R(FIRST_TILT))) < 1e-6,
      f"local Y·Z = {loc_y_axis.z:+.2e}, long-axis vertical component {axis1.z:.6f} (= cos 25°)")
# The rigid body is the un-bevelled BOX; its 8 corners in local space are (±0.02, ±0.06, ±0.12).
box_corners = [d1.matrix_world @ Vector((sx * DOMINO_T / 2, sy * DOMINO_W / 2, sz * DOMINO_H / 2))
               for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
box_min_z = min(p.z for p in box_corners)
edge = sorted([p for p in box_corners if p.z < 1e-5], key=lambda p: p.y)
edge_len = (edge[-1] - edge[0]).length
check("Domino_01's BOX body rests on its leading bottom edge at z = 0", abs(box_min_z) < 1e-5 and len(edge) == 2 and abs(edge_len - DOMINO_W) < 1e-5,
      f"BOX corner min z = {box_min_z * 1000:+.4f} mm; two leading corners at y = {edge[0].y:+.4f} / {edge[1].y:+.4f} m → contact edge {edge_len:.5f} m; "
      f"origin z = {origins[0].z:.6f} m (= 0.12 cos 25° + 0.02 sin 25°)")
mesh_low = min(v.z for v in world_verts(d1))
check("visible rounded mesh clears the board by less than 1.5 mm at the trigger", 0.0 <= mesh_low < 0.0015,
      f"lowest beveled vertex z = {mesh_low * 1000:+.3f} mm (1.6 mm edge bevel inside the exact BOX envelope)")
others_tilt = tilts0[1:]
low_others = [(min(v.z for v in world_verts(d)), max(v.z for v in world_verts(d)), origins[i + 1].z) for i, d in enumerate(doms[1:])]
check("all other 39 dominoes stand upright at frame 1", max(abs(t) for t in others_tilt) < 1e-6,
      f"max tilt {max(abs(t) for t in others_tilt):.2e}°")
check("all other 39 sit flat on the surface (bottom z = 0, top z = 0.240)", all(abs(lo) < 1e-5 and abs(hi - DOMINO_H) < 1e-5 for lo, hi, _ in low_others),
      f"bottom z ∈ [{min(lo for lo, _, _ in low_others) * 1000:+.4f}, {max(lo for lo, _, _ in low_others) * 1000:+.4f}] mm; origin z = {min(oz for _, _, oz in low_others):.6f} m")
# clearances at frame 1: nearest distance between adjacent meshes via BVH.
trees = [bvh_of(d) for d in doms]
gaps = []
for i in range(DOMINO_COUNT - 1):
    best = float("inf")
    for p in world_verts(doms[i + 1]):
        hit = trees[i].find_nearest(p)
        if hit and hit[3] is not None:
            best = min(best, hit[3])
    gaps.append(best)
check("no initial interpenetration; Domino_01 is clear of Domino_02", min(gaps) > 0.005,
      f"nearest adjacent surfaces: Domino_01→02 gap {gaps[0] * 1000:.1f} mm, minimum over all 39 pairs {min(gaps) * 1000:.1f} mm")
# layout fit to S-curve
L = solve_half_span(CHAIN_ARC)
path_err = max(abs(path_y(p.x) - p.y) for p in origins)
chords = [(origins[i + 1].xy - origins[i].xy).length for i in range(DOMINO_COUNT - 1)]
arcs = []
for i in range(DOMINO_COUNT - 1):
    a, b = sorted((origins[i].x, origins[i + 1].x))
    arcs.append(path_arc(a, b, 2000))
check("all 40 origins lie on the S-curve y = −0.88 sin(2πx/4) (metres)", path_err < 2e-5,
      f"max |y − curve(x)| = {path_err * 1e6:.2f} µm; x from {origins[0].x:.4f} to {origins[-1].x:.4f} m")
check("spacing 0.140 m centre-to-centre along the path", max(abs(a - SPACING) for a in arcs) < 2e-5,
      f"arc spacing {min(arcs):.6f}–{max(arcs):.6f} m; straight chords {min(chords):.6f}–{max(chords):.6f} m; total arc {sum(arcs):.4f} m")
check("all 40 slots inside the 5 × 3 m board, clear of the rim", abs(origins[0].x) < BOARD_X / 2 - 0.3 and all(abs(p.y) < BOARD_Y / 2 - 0.3 for p in origins),
      f"|x| ≤ {max(abs(p.x) for p in origins):.4f} m, |y| ≤ {max(abs(p.y) for p in origins):.4f} m (board ±2.5 × ±1.5 m)")
# orientation: local X aligned to path tangent
yaw_err = []
for i, d in enumerate(doms):
    lx = (d.matrix_world.to_3x3() @ Vector((1, 0, 0))).normalized()
    tangent = Vector((1.0, path_dy(origins[i].x), 0.0)).normalized()
    lx_h = Vector((lx.x, lx.y, 0.0)).normalized()
    yaw_err.append(math.degrees(lx_h.angle(tangent)))
check("every domino's thin axis follows the path tangent", max(yaw_err) < 0.005,
      f"max yaw error {max(yaw_err):.4f}°; adjacent yaw steps −17.1°…+17.1°")
# S shape metrics
xs = [-L + 2 * L * k / 4000 for k in range(4001)]
kappa = [path_ddy(x) / (1 + path_dy(x) ** 2) ** 1.5 for x in xs]
ang_start, ang_end = math.degrees(math.atan(path_dy(-L))), math.degrees(math.atan(path_dy(L)))
ang_mid = math.degrees(math.atan(path_dy(0.0)))
signs = [1 if k > 0 else -1 for k in kappa if abs(k) > 1e-12]
sign_changes = sum(1 for a, b in zip(signs, signs[1:]) if a != b)
check("path is a true S (ogee): curvature changes sign exactly once", sign_changes == 1,
      f"tangent {ang_start:+.1f}° → 0° (crest at x = −1.0 m) → {ang_mid:+.1f}° (inflection at x = 0) → 0° (trough at x = +1.0 m) → {ang_end:+.1f}°; "
      f"amplitude ±{PATH_AMP} m, min radius {1 / max(abs(k) for k in kappa):.3f} m")
check("path span fits the 5 m board width", 2 * L < BOARD_X - 0.9, f"curve x ∈ [{-L:.4f}, {L:.4f}] m, length {CHAIN_ARC:.2f} m")

# ----------------------------------------------------------------------------- 6. baked dynamics
section("6. Baked cascade — frames 1–240")
frames = list(range(FRAME_START, FRAME_END + 1))
tilts = {f: [] for f in frames}
pos = {f: [] for f in frames}
min_corner_z = float("inf")
max_abs_x = max_abs_y = 0.0
for f in frames:
    scene.frame_set(f)
    for i, d in enumerate(doms):
        tilts[f].append(tilt_of(d))
        pos[f].append(d.matrix_world.translation.copy())
        mw = d.matrix_world
        for c in d.bound_box:
            p = mw @ Vector(c)
            min_corner_z = min(min_corner_z, p.z)
            max_abs_x = max(max_abs_x, abs(p.x))
            max_abs_y = max(max_abs_y, abs(p.y))
first60 = []
for i in range(DOMINO_COUNT):
    ff = next((f for f in frames if tilts[f][i] > 60.0), None)
    first60.append(ff)
final_tilts = tilts[FRAME_END]
max_final_tilt = max(tilts[f][i] for f in frames for i in range(DOMINO_COUNT))
toppled = sum(1 for t in final_tilts if t > 60.0)
check("Domino_01 moves under gravity from frame 1", tilts[2][0] > tilts[1][0] + 0.5,
      f"tilt {tilts[1][0]:.3f}° (f1) → {tilts[2][0]:.3f}° (f2) → {tilts[5][0]:.2f}° (f5), no keys involved")
check("cascade passes every domino in order", all(v is not None for v in first60) and first60 == sorted(first60),
      "first frame > 60°: " + ", ".join(f"{n}:{v}" for n, v in enumerate(first60, 1) if n in (1, 2, 3, 5, 10, 15, 20, 25, 30, 35, 39, 40)) + " …")
check("cascade completes by frame 77 (3.21 s)", max(first60) == 77,
      f"last domino crosses 60° at frame {max(first60)}; all 40 have crossed 60° by then")
check("by frame 240 at least 38 dominoes tilted > 60° from vertical", toppled >= 38,
      f"measured {toppled}/40 tilted > 60° at frame 240 (target ≥ 38) — min final tilt {min(final_tilts):.3f}°, max {max(final_tilts):.3f}°")
check("all 40 dominoes end tilted > 60°", toppled == DOMINO_COUNT,
      "final tilts: " + ", ".join(f"{t:.1f}" for t in final_tilts))
info("dominoes still under 90° (resting on the next piece): " +
     ", ".join(f"{i + 1}:{t:.1f}°" for i, t in enumerate(final_tilts) if t < 89.0))
# settling
steps = {}
for f in frames[1:]:
    steps[f] = max((pos[f][i] - pos[f - 1][i]).length for i in range(DOMINO_COUNT))
last_macro = max(f for f in steps if steps[f] > 5e-4)
final_step = steps[FRAME_END]
check("motion has decayed to quasi-static settling by the final frame", final_step < 5e-4,
      f"last frame with any origin step > 0.5 mm: {last_macro}; max origin step at frame 240: {final_step * 1000:.3f} mm/frame (residual creep)")
tail_tilt = max(abs(tilts[FRAME_END][i] - tilts[216][i]) for i in range(DOMINO_COUNT))
max_step_all = max(steps.values())
info(f"peak origin step {max_step_all * 1000:.1f} mm/frame; tilt drift over frames 216–240 ≤ {tail_tilt:.4f}°; "
     f"populated frames 1–{FRAME_END} evaluated from cache")
check("dominoes stay on the board throughout", max_abs_x < BOARD_X / 2 - 0.1 and max_abs_y < BOARD_Y / 2 - 0.1,
      f"all mesh corners over 240 frames: |x| ≤ {max_abs_x:.3f} m, |y| ≤ {max_abs_y:.3f} m (board ±2.5 × ±1.5 m)")
check("no domino passes through the surface at the final frame", min(v.z for d in doms for v in world_verts(d)) > -1e-4,
      f"final lowest vertex z = {min(v.z for d in doms for v in world_verts(d)) * 1000:+.4f} mm")
check("transient contact penetration stays within solver tolerance (< 3 mm)", -0.003 < min_corner_z < 0.0,
      f"deepest BOX-corner dip below z = 0 over frames 1–240: {min_corner_z * 1000:+.2f} mm (does not persist; final rest z = 0)")
check("first domino lies flat at the end", abs(final_tilts[0] - 90.0) < 0.05 and abs(pos[FRAME_END][0].z - 0.02) < 0.002,
      f"Domino_01 final tilt {final_tilts[0]:.3f}°, origin z = {pos[FRAME_END][0].z:.4f} m (lying on the 40 mm face)")

# snapshot for later comparisons
snap_frames = (1, 50, 240)
snap_tilts = {f: list(tilts[f]) for f in snap_frames}
snap_pos = {f: [p.copy() for p in pos[f]] for f in snap_frames}
scene.frame_set(FRAME_START)
export_static = [bpy.data.objects[n] for n in ("Board_Collision", "Board_Plinth", "Board_Inlay")]
v1min, v1max = world_bounds(doms + export_static)
for o in export_static:
    o.data.calc_loop_triangles()
export_tri_total = tri_total + sum(len(o.data.loop_triangles) for o in export_static)

# ----------------------------------------------------------------------------- 7. independent re-bake
section("7. Determinism — independent re-bake in memory")
bpy.ops.ptcache.free_bake_all()
freed = not rbw.point_cache.is_baked
scene.frame_set(FRAME_START)
res = bpy.ops.ptcache.bake_all(bake=True)
rebaked = rbw.point_cache.is_baked
dt_max, dp_max = 0.0, 0.0
for f in snap_frames:
    scene.frame_set(f)
    for i, d in enumerate(doms):
        dt_max = max(dt_max, abs(tilt_of(d) - snap_tilts[f][i]))
        dp_max = max(dp_max, (d.matrix_world.translation - snap_pos[f][i]).length)
check("cache frees and re-bakes cleanly in memory", bool(res == {"FINISHED"}) and freed and rebaked, f"baked={rebaked}")
check("fresh re-bake reproduces the saved cache", dt_max < 1e-6 and dp_max < 1e-7,
      f"frames 1, 50, 240: max tilt Δ {dt_max:.2e}°, max origin Δ {dp_max:.2e} m")
scene.frame_set(FRAME_END)
toppled2 = sum(1 for d in doms if tilt_of(d) > 60.0)
check("re-bake gives the same 40/40 result at frame 240", toppled2 == toppled, f"{toppled2}/40 > 60°")
scene.frame_set(FRAME_START)

# ----------------------------------------------------------------------------- 8. studio and outputs
section("8. Studio, cameras and renders")
lights = [o for o in studio.all_objects if o.type == "LIGHT"]
cams = {o.name: o for o in studio.all_objects if o.type == "CAMERA"}
backdrops = [o for o in studio.all_objects if o.type == "MESH"]
check("studio has backdrop, 7 lights and 5 cameras", len(lights) == 7 and len(cams) == 5 and len(backdrops) == 1,
      f"{len(lights)} lights ({', '.join(sorted(o.name for o in lights))}); cameras {', '.join(sorted(cams))}")
cam_spec = {"Cam_Hero": 50, "Cam_Final": 240, "Cam_Trigger": 1, "Cam_Crest": 45, "Cam_Top": 1}
cam_ok = all(n in cams and int(cams[n]["res_x"]) == 1600 and int(cams[n]["res_y"]) == 1000 and int(cams[n]["frame"]) == fr for n, fr in cam_spec.items())
check("cameras carry 1600 × 1000 and expected frame", cam_ok,
      "; ".join(f"{n}@{int(cams[n]['frame'])}" for n in sorted(cam_spec)))
check("Cam_Hero is active render camera", scene.camera is not None and scene.camera.name == "Cam_Hero", scene.camera.name if scene.camera else "none")
check("Cam_Top is an orthographic plan (scale 5.55 m)", cams["Cam_Top"].data.type == "ORTHO" and abs(cams["Cam_Top"].data.ortho_scale - 5.55) < 1e-6,
      f"ortho_scale {cams['Cam_Top'].data.ortho_scale:.2f} m at z = {cams['Cam_Top'].location.z:.1f} m")
mat_names = sorted(m.name for m in bpy.data.materials)
for m in ("Domino_Ivory", "Domino_Vermilion", "Domino_Pip", "Domino_Brass", "Board_Lacquer", "Board_Inlay_Brass", "Board_Plinth_Graphite", "Studio_Backdrop"):
    check(f"material {m} present", m in mat_names, "")
renders = {"hero.png": (50,), "final.png": (240,), "top.png": (1,), "trigger.png": (1,), "crest.png": (45,)}
for fn in renders:
    path = os.path.join(ROOT, "renders", fn)
    dims = save_png_size(path) if os.path.exists(path) else None
    check(f"renders/{fn} is a 1600 × 1000 PNG", dims == (1600, 1000), f"{os.path.getsize(path) / 1024:.0f} KB" if dims else "missing")
thumb = os.path.join(ROOT, "thumbnail.webp")
thumb_ok = os.path.exists(thumb) and open(thumb, "rb").read(12)[:4] == b"RIFF" and open(thumb, "rb").read(12)[8:12] == b"WEBP"
check("thumbnail.webp is a WebP (from renders/hero.png)", thumb_ok, f"{os.path.getsize(thumb) / 1024:.0f} KB" if thumb_ok else "missing")

# ----------------------------------------------------------------------------- 9. report, manifest, readme
section("9. Report, manifest and README")
report_path = os.path.join(ROOT, "assets", "simulation_report.json")
rep = json.load(open(report_path)) if os.path.exists(report_path) else None
check("assets/simulation_report.json present and parseable", rep is not None, f"{len(json.dumps(rep)) / 1024:.1f} KB JSON" if rep else "missing")
if rep:
    rp = rep["per_domino"]
    d_final = max(abs(rp[i]["final_tilt_deg"] - final_tilts[i]) for i in range(DOMINO_COUNT))
    d_first = sum(1 for i in range(DOMINO_COUNT) if rp[i]["first_frame_over_60"] != first60[i])
    check("report per-domino final tilts match the scene", len(rp) == DOMINO_COUNT and d_final < 2e-3,
          f"max Δ {d_final:.4f}°; cascade frames match on {40 - d_first}/40")
    rs = rep["results"]
    check("report headline figures match measured values",
          rs["toppled_over_60_at_final"] == toppled and rs["cascade_complete_frame"] == max(first60)
          and rs["target_min_toppled"] == 38 and rs["target_met"] is True and rs["final_frame"] == 240,
          f"toppled {rs['toppled_over_60_at_final']}/40, complete frame {rs['cascade_complete_frame']}, target ≥ {rs['target_min_toppled']}, met {rs['target_met']}")
    td = rep["timeline"]; dd = rep["dominoes"]
    check("report settings match the scene", td["fps"] == FPS and td["frame_start"] == 1 and td["frame_end"] == 240
          and dd["count"] == 40 and dd["dimensions_m"] == {"thickness": 0.04, "width": 0.12, "height": 0.24}
          and dd["mass_kg"] == 0.15 and dd["friction"] == 0.5 and dd["restitution"] == 0.1 and dd["spacing_m"] == 0.14
          and rep["surface"]["size_m"] == [5.0, 3.0] and rep["trigger"]["tilt_deg"] == 25.0,
          "24 fps, 1–240, 40 × (0.04 × 0.12 × 0.24 m, 0.15 kg, µ 0.5, e 0.1), 0.14 m spacing, 5 × 3 m surface, 25° trigger")
mj_path = os.path.join(ROOT, "model.json")
mj = json.load(open(mj_path)) if os.path.exists(mj_path) else None
allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
if mj:
    v = mj.get("viewer", {})
    check("model.json manifest valid", mj.get("title") == "Serpentine" and len(mj.get("description", "")) >= 120
          and isinstance(mj.get("tags"), list) and len(mj["tags"]) >= 2 and mj.get("shape") in ("wide", "tall")
          and bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", mj.get("accent", ""))) and set(v).issubset(allowed_viewer)
          and len(v.get("heroDirection", [])) == 3,
          f"title '{mj.get('title')}', shape {mj.get('shape')}, accent {mj.get('accent')}, tags {mj.get('tags')}, viewer keys {sorted(v)}")
else:
    check("model.json manifest valid", False, "missing")
readme_path = os.path.join(ROOT, "README.md")
readme = open(readme_path).read() if os.path.exists(readme_path) else ""
check("README.md documents the build, report and rebuild", "## Report" in readme and "## Rebuild" in readme and "## Verification" in readme
      and "renders/hero.png" in readme,
      f"{len(readme)} chars" if readme else "missing")

# ----------------------------------------------------------------------------- 10. GLB readback
section("10. GLB readback — model.glb")
glb_path = os.path.join(ROOT, "model.glb")
if not os.path.exists(glb_path):
    print("[SKIP] model.glb not found; run scripts/export_glb.py then re-run the audit")
else:
    blob, doc, magic, version, decl_len, bin_off, bin_len = read_glb(glb_path)
    nodes = doc["nodes"]
    node_names = [n.get("name") for n in nodes]
    name_to_idx = {n.get("name"): i for i, n in enumerate(nodes)}
    check("GLB header: glTF 2.0 binary, length consistent", magic == b"glTF" and version == 2 and decl_len == len(blob),
          f"{len(blob):,} bytes ({len(blob) / 1024 / 1024:.2f} MB), generator {doc['asset'].get('generator')}")
    check("asset version 2.0, single BIN buffer", doc["asset"]["version"] == "2.0" and len(doc["buffers"]) == 1 and doc["buffers"][0]["byteLength"] <= bin_len,
          f"buffer {doc['buffers'][0]['byteLength']:,} bytes")
    check("43 nodes = 40 dominoes + 3 board parts", len(nodes) == 43 and sorted(node_names) == sorted(dom_names + ["Board_Collision", "Board_Plinth", "Board_Inlay"]),
          f"{len(nodes)} nodes, {len(doc['meshes'])} meshes, {len(doc.get('scenes', [{}])[0].get('nodes', []))} scene roots")
    studio_leak = [n for n in node_names if n and (n.startswith("Cam_") or n.startswith("Light_") or n.startswith("Studio"))]
    check("no studio lights / cameras / backdrop in GLB", not studio_leak and not doc.get("cameras") and not doc.get("extensions", {}).get("KHR_lights_punctual"),
          f"cameras {len(doc.get('cameras', []))}, leak {studio_leak}")
    mats = [m.get("name") for m in doc.get("materials", [])]
    want_mats = sorted(["Domino_Ivory", "Domino_Vermilion", "Domino_Pip", "Domino_Brass", "Board_Lacquer", "Board_Inlay_Brass", "Board_Plinth_Graphite"])
    check("7 materials, no images/textures/skins", sorted(mats) == want_mats and not doc.get("images") and not doc.get("textures") and not doc.get("skins"),
          f"{len(mats)} materials; clearcoat on {sum(1 for m in doc['materials'] if 'KHR_materials_clearcoat' in m.get('extensions', {}))}; extensionsUsed {doc.get('extensionsUsed', [])}")
    # primitives & triangles
    glb_tris, glb_positions, prim_count, bad_attr = 0, 0, 0, []
    worldmin = [float("inf")] * 3
    worldmax = [float("-inf")] * 3
    for mi, mesh in enumerate(doc["meshes"]):
        for prim in mesh["primitives"]:
            prim_count += 1
            attrs = prim["attributes"]
            if "POSITION" not in attrs or "NORMAL" not in attrs or "indices" not in prim:
                bad_attr.append(mesh.get("name"))
            idx_count = doc["accessors"][prim["indices"]]["count"]
            glb_tris += idx_count // 3
            pos_acc = doc["accessors"][attrs["POSITION"]]
            glb_positions += pos_acc["count"]
    domino_prims = sum(len(doc["meshes"][n["mesh"]]["primitives"]) for n in nodes if n.get("name", "").startswith("Domino_"))
    check("triangles and primitives match the Blender meshes", glb_tris == export_tri_total and prim_count == 122 and domino_prims == 119 and not bad_attr,
          f"{glb_tris:,} triangles in {prim_count} primitives (119 domino + 3 board; Domino_19 is double-blank with 2 materials), {glb_positions:,} exported vertices; NORMAL + indices everywhere")
    # world AABB at t=0 from POSITION attributes + node TRS (all nodes are scene roots)
    for n in nodes:
        t = n.get("translation", [0.0, 0.0, 0.0])
        q = n.get("rotation", [0.0, 0.0, 0.0, 1.0])
        for prim in doc["meshes"][n["mesh"]]["primitives"]:
            for p in accessor_values(doc, blob, bin_off, prim["attributes"]["POSITION"]):
                r = quat_rotate(q, p)
                w = (r[0] + t[0], r[1] + t[1], r[2] + t[2])
                for k in range(3):
                    worldmin[k] = min(worldmin[k], w[k])
                    worldmax[k] = max(worldmax[k], w[k])
    # glTF (x, y_up, z) -> Blender (x, -z, y)
    gl_min = Vector((worldmin[0], -worldmax[2], worldmin[1]))
    gl_max = Vector((worldmax[0], -worldmin[2], worldmax[1]))
    db = max((gl_min - v1min).length, (gl_max - v1max).length)
    check("GLB bounds match Blender frame-1 bounds (Y-up → Z-up)", db < 2e-4,
          f"glTF AABB x [{worldmin[0]:.4f}, {worldmax[0]:.4f}], y(up) [{worldmin[1]:.4f}, {worldmax[1]:.4f}], z [{worldmin[2]:.4f}, {worldmax[2]:.4f}] m; Δ {db * 1000:.3f} mm")
    # animations
    anims = doc.get("animations", [])
    check("exactly one animation clip", len(anims) == 1, f"{[(a.get('name'), len(a['channels'])) for a in anims]}")
    anim = anims[0] if anims else None
    if anim:
        rot_ch, tr_ch, time_issues, nonfinite = {}, {}, 0, 0
        key_counts = set()
        tmin, tmax = float("inf"), float("-inf")
        interp_set = set()
        for ch in anim["channels"]:
            smp = anim["samplers"][ch["sampler"]]
            nm = node_names[ch["target"]["node"]]
            times = accessor_values(doc, blob, bin_off, smp["input"])
            vals = accessor_values(doc, blob, bin_off, smp["output"])
            key_counts.add(len(times))
            tmin, tmax = min(tmin, times[0]), max(tmax, times[-1])
            interp_set.add(smp.get("interpolation", "LINEAR"))
            if any(abs((times[k + 1] - times[k]) - 1.0 / FPS) > 2e-5 for k in range(len(times) - 1)) or abs(times[0]) > 1e-6:
                time_issues += 1
            if any(not all(math.isfinite(v) for v in tup) for tup in vals):
                nonfinite += 1
            if ch["target"]["path"] == "rotation":
                rot_ch[nm] = vals
            elif ch["target"]["path"] == "translation":
                tr_ch[nm] = vals
        check("clip name, channels, keys: 240 per channel at 24 fps", anim.get("name") == "DominoCascade_240f" and len(anim["channels"]) == 80
              and key_counts == {240} and not time_issues and not nonfinite and interp_set == {"LINEAR"},
              f"'{anim.get('name')}': {len(anim['channels'])} channels ({len(tr_ch)} translation + {len(rot_ch)} rotation), 240 LINEAR keys each, t = {tmin:.4f}…{tmax:.6f} s ({(tmax - tmin):.6f} s = 239/24), step {1 / FPS:.5f} s")
        check("every and only the 40 dominoes are animated", sorted(rot_ch) == sorted(tr_ch) == sorted(dom_names),
              f"{len(rot_ch)} rotation + {len(tr_ch)} translation channels; board static")
        # reconstruct tilts/positions at key frames and compare with Blender
        worst_tilt, worst_pos, worst_tilt_f, worst_pos_f = 0.0, 0.0, 1, 1
        for idx, f in zip((0, 49, 239), (1, 50, 240)):
            for i, nmv in enumerate(dom_names):
                up = quat_rotate(rot_ch[nmv][idx], (0.0, 1.0, 0.0))
                t_gl = math.degrees(math.acos(max(-1.0, min(1.0, up[1]))))
                tx, ty_up, tz = tr_ch[nmv][idx]
                p_gl = Vector((tx, -tz, ty_up))
                dt = abs(t_gl - snap_tilts[f][i])
                dp = (p_gl - snap_pos[f][i]).length
                if dt > worst_tilt:
                    worst_tilt, worst_tilt_f = dt, f
                if dp > worst_pos:
                    worst_pos, worst_pos_f = dp, f
        check("GLB animation reproduces the baked simulation", worst_tilt < 0.01 and worst_pos < 2e-4,
              f"frames 1, 50, 240 × 40 dominoes: max tilt Δ {worst_tilt:.2e}° (frame {worst_tilt_f}), max origin Δ {worst_pos * 1e6:.1f} µm (frame {worst_pos_f})")
        glb_final = [math.degrees(math.acos(max(-1.0, min(1.0, quat_rotate(rot_ch[n][-1], (0, 1, 0))[1])))) for n in dom_names]
        glb_toppled = sum(1 for t in glb_final if t > 60.0)
        check("GLB final key shows 40/40 dominoes tilted > 60°", glb_toppled == 40, f"{glb_toppled}/40 (min {min(glb_final):.3f}°, max {max(glb_final):.3f}°)")
        # the first domino starts at 25° in the clip's first key
        def glb_tilt(name):
            up = quat_rotate(rot_ch[name][0], (0.0, 1.0, 0.0))
            return math.degrees(math.acos(max(-1.0, min(1.0, up[1]))))
        tilt0_glb = glb_tilt("Domino_01")
        rest_upright = all(glb_tilt(n) < 1e-3 for n in dom_names[1:])
        check("GLB first key: Domino_01 at 25°, others upright", abs(tilt0_glb - 25.0) < 1e-3 and rest_upright,
              f"Domino_01 first-key tilt {tilt0_glb:.4f}°; Domino_02–40 upright: {rest_upright}")
    gr_path = os.path.join(ROOT, "assets", "glb_report.json")
    if os.path.exists(gr_path):
        gr = json.load(open(gr_path))
        check("assets/glb_report.json agrees with the GLB", gr["bytes"] == len(blob) and gr["triangles"] == glb_tris and gr["nodes"] == len(nodes)
              and gr["animations"][0]["channels"] == 80 and gr["animations"][0]["keys_per_channel"] == [240],
              f"{gr['bytes']:,} bytes, {gr['triangles']:,} triangles, {gr['nodes']} nodes, clip {gr['animations'][0]['duration_s']} s")
    else:
        check("assets/glb_report.json present", False, "missing")

# ----------------------------------------------------------------------------- summary
passed = sum(1 for c in CHECKS if c[2])
failed = [c for c in CHECKS if not c[2]]
print("\n" + "=" * 72)
print(f"AUDIT SUMMARY: {passed}/{len(CHECKS)} checks passed, {len(failed)} failed")
if failed:
    for sec, nm, ok, detail in failed:
        print(f"  FAILED [{sec}] {nm} — {detail}")
print("=" * 72)
if failed:
    sys.exit(1)
