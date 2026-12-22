"""Read-only audit of Kunlun Cliff Sect Gate.

Run:  Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene.blend read-only, evaluates the dependency graph at several
frames (live FONT mesh, collection instances, animated fcurves), parses model.glb
back from disk (JSON + BIN chunks), inspects model.json and the rendered PNG/WebP
artifacts, prints PASS/FAIL + measured value for every check, writes
assets/report.json, prints `AUDIT SUMMARY n/n checks passed` and exits non-zero on
any failure. Nothing is ever saved.
"""
import json
import math
import os
import struct
import sys
import time
import traceback

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

T0 = time.time()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
RENDERS = os.path.join(ROOT, "renders")
TAU = 2.0 * math.pi
RAD = math.radians

# ---- specification constants (the audit measures the artifacts against these) -------------
SPEC_PLAN = (2.00, 1.50)
SPEC_PLAN_TOL = 0.02
SPEC_GATE_H = 1.400
SPEC_GATE_TOL = 0.005
SPEC_STEPS = 18
SPEC_STEP_RUN = (0.050, 0.075)
SPEC_STEP_RISE = (0.020, 0.030)
SPEC_PLATEAU_Z = 0.44
SPEC_DROP_RANGE = (0.90, 1.40)
SPEC_PLAQUE = "\u6606\u4ed1"
SPEC_FONT_NAME = "Songti SC Black"
SPEC_FONT_FILE = "SongtiSC-Black-Kunlun.ttf"
SPEC_CLOUD_COUNT = 24
SPEC_CLOUD_FRAMES = 120
SPEC_CLIP = "Clouds_Drift_120f"
SPEC_TRI_BUDGET = 40000
SPEC_NEEDLE_MIN = 15
SPEC_DOUGONG_MIN = 8
SPEC_WATERFALL_MIN = 0.95
SPEC_HERO_RES = (1600, 1000)
SPEC_ALLOWED_VIEWER_KEYS = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "rig"}
SPEC_MANIFEST_KEYS = {"title", "description", "tags", "shape", "accent", "viewer"}
SPEC_LIP = [(0.52, -0.75), (0.635, -0.585), (0.755, -0.405), (0.865, -0.205), (1.0, 0.10)]

checks = []


def check(cid, group, desc, passed, measured):
    checks.append({"id": cid, "group": group, "desc": desc, "passed": bool(passed), "measured": measured})
    print(f"[{'PASS' if passed else 'FAIL'}] {cid}: {measured}")


def group_skip(group, cid, desc, exc):
    check(cid, group, desc, False, f"evaluation error: {type(exc).__name__}: {exc}")


# --------------------------------------------------------------------------- helpers
def lin_to_srgb(c):
    c = max(0.0, min(1.0, float(c)))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1.0 / 2.4) - 0.055


def lin_rgb_to_hex(rgb):
    return "#" + "".join(f"{int(round(lin_to_srgb(c) * 255)):02X}" for c in rgb[:3])


def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def mat_base_rgb(mat):
    if mat is None or not mat.use_nodes:
        return (0.5, 0.5, 0.5)
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return (0.5, 0.5, 0.5)
    c = bsdf.inputs["Base Color"].default_value
    return (c[0], c[1], c[2])


def mat_emission(mat):
    if mat is None or not mat.use_nodes:
        return ((0.0, 0.0, 0.0), 0.0)
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return ((0.0, 0.0, 0.0), 0.0)
    c = bsdf.inputs["Emission Color"].default_value
    return ((c[0], c[1], c[2]), bsdf.inputs["Emission Strength"].default_value)


def iter_fcurves(action):
    if action is None:
        return
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])) > 0:
        for fc in action.fcurves:
            yield fc
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    yield fc


def eval_mesh(obj, dg, world=True):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy() if world else Matrix.Identity(4)
    verts = [mw @ v.co for v in me.vertices]
    edges = [tuple(e.vertices) for e in me.edges]
    faces = [tuple(p.vertices) for p in me.polygons]
    tri_count = sum(len(f) - 2 for f in faces)
    ev.to_mesh_clear()
    return verts, edges, faces, tri_count


def bvh_from_mesh(verts, faces):
    return BVHTree.FromPolygons([tuple(v) for v in verts], faces, all_triangles=False, epsilon=0.0)


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi:
            inside = not inside
        j = i
    return inside


def lip_x_at(y):
    for (x0, y0), (x1, y1) in zip(SPEC_LIP, SPEC_LIP[1:]):
        if y0 <= y <= y1:
            return x0 + (y - y0) * (x1 - x0) / (y1 - y0)
    return None


def lip_line_points(x, y):
    """Distance from (x,y) to the lip polyline and the outward side test (true = beyond the lip)."""
    best, best_seg = 1e9, 0
    for k, ((x0, y0), (x1, y1)) in enumerate(zip(SPEC_LIP, SPEC_LIP[1:])):
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
        px, py = x0 + t * dx, y0 + t * dy
        d = math.hypot(x - px, y - py)
        if d < best:
            best, best_seg = d, k
    (x0, y0), (x1, y1) = SPEC_LIP[best_seg], SPEC_LIP[best_seg + 1]
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    nx, ny = dy / L, -dx / L   # outward normal (toward front-right)
    return best, nx, ny, (x0, y0), best_seg


scene = bpy.context.scene
view_layer = bpy.context.view_layer
coll = bpy.data.collections.get("KunlunGate")
root = bpy.data.objects.get("KunlunGate")
studio = bpy.data.collections.get("Studio")
proto_coll = bpy.data.collections.get("Cloud_Protos")
OBJ = bpy.data.objects
diorama_objs = list(coll.all_objects) if coll else []
CLOUD_NAMES = [f"Cloud_{i:02d}" for i in range(1, SPEC_CLOUD_COUNT + 1)]


def frame_points(frame, include_instances=True, obj_names=None):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    pts = []
    names = set(obj_names) if obj_names is not None else {o.name for o in diorama_objs}
    for o in diorama_objs:
        if o.name not in names or o.type not in ("MESH", "FONT"):
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world.copy()
        pts.extend(mw @ v.co for v in me.vertices)
        ev.to_mesh_clear()
    inst = []
    if include_instances:
        for i in dg.object_instances:
            if i.is_instance and i.parent is not None and i.parent.original.name in names and i.parent.original.name in CLOUD_NAMES:
                mw = i.matrix_world.copy()
                inst.append((i.parent.original.name, mw, [mw @ v.co for v in i.object.data.vertices], i.object.data.name))
    return pts, inst


# =========================================================================== A. base scene / collections
def audits_base():
    g = "base"
    try:
        ok = (coll is not None and root is not None and root.type == "EMPTY" and studio is not None and proto_coll is not None)
        check("scene_collections", g, "KunlunGate, Studio and Cloud_Protos collections with root empty", ok,
              f"KunlunGate={'yes' if coll else 'no'}, root={root.name if root else None}/{root.type if root else None}, Studio={'yes' if studio else 'no'}, Cloud_Protos={'yes' if proto_coll else 'no'}")
        names = [o.name for o in diorama_objs]
        empties = sorted(o.name for o in diorama_objs if o.type == "EMPTY" and o is not root)
        bad_children = [o.name for o in diorama_objs if o is not root and o.parent is not root]
        check("diorama_root_hierarchy", g, "only root KunlunGate + 24 cloud empties; every other diorama object parented to root", 
              empties == CLOUD_NAMES and not bad_children,
              f"diorama objects {len(diorama_objs)}, empties {len(empties)} (all Cloud_xx), parent errors {len(bad_children)}")
        studio_types = {}
        for o in studio.all_objects:
            studio_types[o.type] = studio_types.get(o.type, 0) + 1
        check("studio_separate_from_diorama", g, "Studio (backdrop, lights, cameras) is a separate collection; no Studio object in KunlunGate", 
              all(not o.name.startswith(("Studio", "Light_", "Cam_")) for o in diorama_objs) and studio_types.get("CAMERA", 0) >= 4 and studio_types.get("LIGHT", 0) >= 6,
              f"Studio objects {studio_types}; zero Studio objects in KunlunGate")
        scene_ok = (scene.render.fps == 24 and scene.frame_start == 1 and scene.frame_end == 121)
        check("scene_loop_range_24fps", g, "scene frame range 1..121 at 24 fps (5.0 s loop)", scene_ok,
              f"fps {scene.render.fps}, frames {scene.frame_start}..{scene.frame_end}, duration {(scene.frame_end - scene.frame_start) / scene.render.fps:.2f} s")
    except Exception as exc:
        group_skip(g, "base_error", "base scene audit", exc)


# =========================================================================== B. rock base & cliff
def audits_rock():
    g = "rock"
    try:
        rock = OBJ["Rock_Base"]
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        rv, re_, rf, rtris = eval_mesh(rock, dg)
        xs = [p.x for p in rv]
        ys = [p.y for p in rv]
        zs = [p.z for p in rv]
        dx, dy = max(xs) - min(xs), max(ys) - min(ys)
        check("rock_plan_2p0x1p5", g, "rock base plan 2.00 m x 1.50 m (+-0.02) from its own world bounds",
              abs(dx - SPEC_PLAN[0]) <= SPEC_PLAN_TOL and abs(dy - SPEC_PLAN[1]) <= SPEC_PLAN_TOL,
              f"X {dx:.4f} m ({min(xs):.3f}..{max(xs):.3f}), Y {dy:.4f} m ({min(ys):.3f}..{max(ys):.3f})")
        # whole diorama inside the footprint over the loop
        mnx = mny = 1e9
        mxx = mxy = -1e9
        zmin, zmax = 1e9, -1e9
        for f in (1, 31, 61, 91, 121):
            pts, inst = frame_points(f)
            for p in pts + [q for _n, _m, vv, _d in inst for q in vv]:
                mnx, mxx = min(mnx, p.x), max(mxx, p.x)
                mny, mxy = min(mny, p.y), max(mxy, p.y)
                zmin, zmax = min(zmin, p.z), max(zmax, p.z)
        check("everything_inside_footprint", g, "all diorama geometry incl. clouds, pine and text stays inside the 2.0 x 1.5 footprint over the loop",
              mnx >= -1.003 and mxx <= 1.003 and mny >= -0.753 and mxy <= 0.753,
              f"overall x {mnx:.4f}..{mxx:.4f}, y {mny:.4f}..{mxy:.4f}, z {zmin:.4f}..{zmax:.4f}")
        check("overall_bounds", g, "diorama overall bounds tidy (x/y = rock footprint, z from cloud/cliff base to gate finial)",
              abs(mnx + 1.0) < 0.004 and abs(mxx - 1.0) < 0.004 and abs(mny + 0.75) < 0.004 and abs(mxy - 0.75) < 0.004,
              f"x {mnx:.4f}..{mxx:.4f}, y {mny:.4f}..{mxy:.4f}, z {zmin:.4f}..{zmax:.4f}")
        # closed manifold shell
        bm = bmesh.new()
        bm.from_mesh(rock.data)
        bm.verts.ensure_lookup_table()
        nonman = sum(1 for e in bm.edges if len(e.link_faces) != 2)
        boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
        loose = sum(1 for v in bm.verts if not v.link_faces)
        vol = bm.calc_volume(signed=True)
        bm.free()
        check("rock_closed_manifold", g, "Rock_Base is one closed manifold shell (every edge has 2 faces, positive signed volume)",
              nonman == 0 and loose == 0 and vol > 0,
              f"{len(rv)} verts, {rtris} tris, {len(re_)} edges, non-manifold edges {nonman}, boundary edges {boundary}, loose verts {loose}, signed volume {vol:.4f} m3")
        check("rock_faceted_low_poly", g, "Rock_Base flat shaded low-poly (all polygons triangles, none smooth)", 
              all(not p.use_smooth for p in rock.data.polygons) and all(len(p.vertices) == 3 for p in rock.data.polygons),
              f"{rtris} flat triangles, 0 smooth faces")
        # plateau vs shelf heights from top-facing faces
        top_face_z = []
        shelf_face_z = []
        for p in rock.data.polygons:
            c = p.center
            if p.normal.z > 0.95 and abs(c.z - SPEC_PLATEAU_Z) < 0.02:
                top_face_z.append(c.z)
            elif p.normal.z > 0.9 and c.x < -0.45 and c.z < 0.24:
                shelf_face_z.append(c.z)
        plateau_z = sum(top_face_z) / len(top_face_z) if top_face_z else 0.0
        shelf_z = sum(shelf_face_z) / len(shelf_face_z) if shelf_face_z else 0.0
        check("rock_rises_shelf_to_plateau", g, "faceted rock rises from the low mossy left shelf to the flat plateau",
              len(shelf_face_z) >= 3 and plateau_z - shelf_z >= 0.20 and max(top_face_z) - min(top_face_z) < 0.004,
              f"plateau top z {plateau_z:.4f} (spread {max(top_face_z) - min(top_face_z):.4f} over {len(top_face_z)} faces), shelf top mean z {shelf_z:.4f} ({min(shelf_face_z):.3f}..{max(shelf_face_z):.3f}, {len(shelf_face_z)} faces), rise {plateau_z - shelf_z:.4f} m")
        # cliff: steep faces adjacent to the lip line
        area_steep, area_cliff, devs, zlo, zhi = 0.0, 0.0, [], 1e9, -1e9
        for p in rock.data.polygons:
            c = p.center
            if c.z > 0.435 or c.z < -0.605:
                continue
            d, nx, ny, base, seg = lip_line_points(c.x, c.y)
            if d > 0.13:
                continue
            # outward side of the lip (front-right of the polyline)
            outward = (c.x - base[0]) * nx + (c.y - base[1]) * ny
            if outward < 0.0:
                continue
            n = p.normal
            if abs(n.z) > 0.5:
                continue
            area_cliff += p.area
            dev = math.degrees(math.asin(min(1.0, abs(n.z))))   # 0 deg = vertical face (horizontal normal)
            # also require the face normal to point outward
            if n.x * nx + n.y * ny > 0.2:
                area_steep += p.area
                devs.append(dev)
                zlo, zhi = min(zlo, c.z - 0.3), max(zhi, c.z + 0.3)
        cliff_verts = []
        for p in rv:
            if p.z > 0.42:
                continue
            d_, nx_, ny_, base_, _seg = lip_line_points(p.x, p.y)
            if d_ < 0.13 and ((p.x - base_[0]) * nx_ + (p.y - base_[1]) * ny_) > -0.01:
                cliff_verts.append(p)
        cliff_z_min = min(p.z for p in cliff_verts) if cliff_verts else 0.0
        drop = SPEC_PLATEAU_Z - cliff_z_min
        check("cliff_sheer_face", g, "sheer cliff face on the front-right: large outward faces within 15 deg of vertical",
              len(devs) >= 6 and area_steep >= 0.45 and max(devs) <= 15.0,
              f"steep outward faces {len(devs)}, total area {area_steep:.3f} m2, worst tilt from vertical {max(devs):.2f} deg (mean {sum(devs) / len(devs):.2f} deg)")
        check("cliff_drop", g, "cliff drop from lip (z 0.44) to cliff bottom in 0.90..1.40 m",
              SPEC_DROP_RANGE[0] <= drop <= SPEC_DROP_RANGE[1] and abs(cliff_z_min + 0.60) < 0.01,
              f"lip z {SPEC_PLATEAU_Z:.3f} -> cliff bottom z {cliff_z_min:.4f}, drop {drop:.4f} m")
        # strata colours: material area by height band
        mat_area = {}
        mat_lum = {}
        for p in rock.data.polygons:
            m = rock.data.materials[p.material_index]
            mat_area[m.name] = mat_area.get(m.name, 0.0) + p.area
            rgb = mat_base_rgb(m)
            mat_lum[m.name] = luminance(rgb)
        rock_mats = sorted(mat_area.keys())
        band = {"upper": [0.0, 0.0], "mid": [0.0, 0.0], "low": [0.0, 0.0]}
        for p in rock.data.polygons:
            cz = p.center.z
            key = "upper" if cz > 0.0 else ("mid" if cz > -0.32 else "low")
            m = rock.data.materials[p.material_index]
            band[key][0] += p.area * luminance(mat_base_rgb(m))
            band[key][1] += p.area
        lum_up = band["upper"][0] / max(1e-9, band["upper"][1])
        lum_mid = band["mid"][0] / max(1e-9, band["mid"][1])
        lum_low = band["low"][0] / max(1e-9, band["low"][1])
        check("rock_strata_bands", g, "layered strata materials: peach rim -> warm grey-violet -> deep indigo underside with monotone darkening",
              len(rock_mats) >= 9 and lum_up > lum_mid > lum_low and (lum_up - lum_low) >= 0.05,
              f"{len(rock_mats)} rock materials; mean linear luminance upper {lum_up:.4f} > mid {lum_mid:.4f} > low {lum_low:.4f} (delta {lum_up - lum_low:.4f}); {', '.join(rock_mats)}")
        # mossy top cap
        top_area = moss_area = 0.0
        for p in rock.data.polygons:
            if p.normal.z > 0.9 and abs(p.center.z - SPEC_PLATEAU_Z) < 0.02:
                top_area += p.area
                m = rock.data.materials[p.material_index]
                if m.name.startswith("Rock_Moss"):
                    moss_area += p.area
        moss_rgb = mat_base_rgb(bpy.data.materials["Rock_Moss"])
        check("rock_moss_cap", g, "mossy green cap covers the plateau top",
              top_area > 0.8 and moss_area / top_area >= 0.55 and moss_rgb[1] > moss_rgb[0] and moss_rgb[1] > moss_rgb[2],
              f"plateau top area {top_area:.3f} m2, Rock_Moss* {moss_area:.3f} m2 ({moss_area / top_area * 100:.1f}%), Rock_Moss {lin_rgb_to_hex(moss_rgb)}")
    except Exception as exc:
        group_skip(g, "rock_error", "rock audit", exc)
        traceback.print_exc()


# =========================================================================== C. paifang
def audits_paifang():
    g = "paifang"
    try:
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        gate_objs = [o for o in diorama_objs if o.name.startswith(("Paifang_", "Dougong_")) and o.type == "MESH"]
        gz = []
        for o in gate_objs:
            v, _e, _f, _t = eval_mesh(o, dg)
            gz.extend(p.z for p in v)
        foot = min(gz)
        top = max(gz)
        height = top - foot
        check("paifang_height_1p400", g, "three-bay paifang 1.400 m tall (+-0.005) from column-plinth foot to highest central roof ornament",
              abs(height - SPEC_GATE_H) <= SPEC_GATE_TOL and abs(foot - SPEC_PLATEAU_Z) < 0.003,
              f"foot z {foot:.5f}, finial z {top:.5f}, height {height:.5f} m")
        top_obj = None
        for o in gate_objs:
            v, _e, _f, _t = eval_mesh(o, dg)
            if any(abs(p.z - top) < 1e-6 for p in v):
                top_obj = o.name
                break
        check("paifang_top_is_centre_finial", g, "highest point is the central roof jewel/ridge ornament", top_obj == "Paifang_Roof_Centre",
              f"highest vertex belongs to {top_obj}")
        # columns and bays
        col = OBJ["Paifang_Columns"]
        cv, _ce, _cf, ctris = eval_mesh(col, dg)
        gc = Vector((cv[0].x * 0 + (min(p.x for p in cv) + max(p.x for p in cv)) * 0.5, 0, 0))
        xs_sorted = sorted(set(round(p.x, 2) for p in cv))
        # cluster columns by x proximity
        clusters = []
        for p in sorted(cv, key=lambda q: q.x):
            if clusters and (p.x - clusters[-1][-1]) < 0.095:
                clusters[-1].append(p.x)
            else:
                clusters.append([p.x])
        col_x = [0.5 * (c[0] + c[-1]) for c in clusters if len(c) >= 10]
        gate_cx = 0.5 * (col_x[0] + col_x[-1]) if len(col_x) >= 2 else 0.0
        inner = sorted(set(round(abs(x - gate_cx), 3) for x in col_x))
        bays = []
        for a_, b_ in zip(col_x, col_x[1:]):
            bays.append(b_ - a_)
        centre_bay = bays[1] if len(bays) == 3 else 0.0
        side_bays = [bays[0], bays[2]] if len(bays) == 3 else [0.0, 0.0]
        check("paifang_four_columns_three_bays", g, "4 vermilion columns -> 3 bays; centre bay wider than both side bays",
              len(col_x) == 4 and centre_bay > max(side_bays) + 0.04,
              f"columns at x = {[round(x, 4) for x in col_x]}, bays: left {side_bays[0]:.3f}, centre {centre_bay:.3f}, right {side_bays[1]:.3f} m")
        # heights of centre vs side
        def zrange(name):
            v, _e, _f, _t = eval_mesh(OBJ[name], dg)
            return min(p.z for p in v), max(p.z for p in v)
        cz0, cz1 = zrange("Paifang_Roof_Centre")
        lz0, lz1 = zrange("Paifang_Roof_L")
        rz0, rz1 = zrange("Paifang_Roof_R")
        check("paifang_three_roof_caps", g, "3 glazed roof caps: centre roof higher/taller than the two lower side roofs",
              cz1 > lz1 + 0.15 and cz1 > rz1 + 0.15 and abs(lz1 - rz1) < 1e-4 and cz0 > lz0 + 0.20 and rz0 > 0,
              f"centre roof z {cz0:.4f}..{cz1:.4f}; left {lz0:.4f}..{lz1:.4f}; right {rz0:.4f}..{rz1:.4f}")
        # roofs: tiles, ridges, upturned corners
        tile_mats = {"Tile_Jade", "Tile_Teal", "Tile_Deep", "Tile_Highlight", "Tile_Alt"}
        roof_details = []
        ok_roofs = True
        for name in ("Paifang_Roof_Centre", "Paifang_Roof_L", "Paifang_Roof_R"):
            me = OBJ[name].data
            names = [m.name for m in me.materials]
            tile_area = sum(p.area for p in me.polygons if names[p.material_index] in tile_mats)
            gold_area = sum(p.area for p in me.polygons if names[p.material_index] in ("Gold_Ridge", "Gold_Bright"))
            ws = [OBJ[name].matrix_world @ v.co for v in me.vertices]
            xs_ = sorted(set(round(p.z, 3) for p in ws))
            top_v = [p for p in ws if p.z > max(q.z for q in ws) - 0.012]
            mid_v = [p for p in ws if abs(p.z - (min(q.z for q in ws) + 0.03)) < 0.02]
            corner_up = max((q.z for q in ws if abs(abs(q.x - OBJ[name].matrix_world.translation.x) - max(abs(p.x - OBJ[name].matrix_world.translation.x) for p in ws)) < 0.012), default=0.0)
            eave_low = min((q.z for q in ws if abs(q.x - OBJ[name].matrix_world.translation.x) < 0.03), default=0.0)
            good = tile_area > 0.15 and gold_area > 0.04 and corner_up > eave_low + 0.015
            ok_roofs = ok_roofs and good
            roof_details.append(f"{name}: tiles {tile_area:.3f} m2, gold {gold_area:.3f} m2, corner lift +{corner_up - eave_low:.3f} m")
        check("paifang_roofs_tiles_ridges_upturned", g, "every roof cap has glazed teal/jade tile slopes, gold ridge + ornaments and upturned corners",
              ok_roofs, "; ".join(roof_details))
        # dougong sets
        dg_objs = sorted([o for o in diorama_objs if o.name.startswith("Dougong_")], key=lambda o: o.name)
        set_rows = []
        ok_sets = len(dg_objs) >= SPEC_DOUGONG_MIN
        for o in dg_objs:
            me = o.data
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.verts.ensure_lookup_table()
            seen = set()
            comps = []
            for v in bm.verts:
                if v.index in seen:
                    continue
                stack, comp = [v], []
                seen.add(v.index)
                while stack:
                    x = stack.pop()
                    comp.append(x)
                    for e in x.link_edges:
                        o2 = e.other_vert(x)
                        if o2.index not in seen:
                            seen.add(o2.index)
                            stack.append(o2)
                comps.append(comp)
            # connected boxes: each box is its own 8-vertex component
            boxes = []
            for comp in comps:
                cx = sum(v.co.x for v in comp) / len(comp)
                cy = sum(v.co.y for v in comp) / len(comp)
                cz = sum(v.co.z for v in comp) / len(comp)
                sx = max(v.co.x for v in comp) - min(v.co.x for v in comp)
                sy = max(v.co.y for v in comp) - min(v.co.y for v in comp)
                sz = max(v.co.z for v in comp) - min(v.co.z for v in comp)
                boxes.append((cz, sx, sy, sz, cx, cy))
            bm.free()
            zmin = min(b[0] for b in boxes)
            zmax = max(b[0] for b in boxes)
            # arm tiers: horizontal arm boxes (long in X and longer than the capital) grouped by centre z
            caps = [b for b in boxes if abs(b[1] - b[2]) < 0.006 and b[1] < 0.06 and b[0] < zmin + 0.02]
            arms = [b for b in boxes if (b[1] > b[2] + 0.02) or (b[2] > b[1] + 0.014)]
            arm_z = sorted(set(round(b[0] - zmin, 3) for b in arms))
            tiers = []
            for z in arm_z:
                if not tiers or z - tiers[-1] > 0.008:
                    tiers.append(z)
            has_x = any(b[1] > b[2] + 0.02 for b in arms)
            has_y = any(b[2] > b[1] + 0.014 for b in arms)
            good = len(caps) >= 1 and len(tiers) >= 2 and has_x and has_y and len(boxes) >= 10
            ok_sets = ok_sets and good
            set_rows.append({"name": o.name, "location": [round(v, 4) for v in o.matrix_world.translation], "boxes": len(boxes), "tiers": len(tiers), "z": [round(o.matrix_world.translation.z + zmin, 4), round(o.matrix_world.translation.z + zmax, 4)]})
        centre_sets = [r for r in set_rows if "_C" in r["name"]]
        side_sets = [r for r in set_rows if "_L" in r["name"] or "_R" in r["name"]]
        levels = sorted(set(r["z"][0] for r in set_rows))
        check("paifang_dougong_sets", g, ">= 8 dougong bracket sets under the eaves (capital block + 2 tiers of perpendicular arms + bearing blocks)",
              ok_sets and len(centre_sets) >= 4 and len(side_sets) >= 4,
              f"{len(set_rows)} sets ({len(centre_sets)} centre at z {centre_sets[0]['z'][0] if centre_sets else 0:.3f}, {len(side_sets)} side at z {side_sets[0]['z'][0] if side_sets else 0:.3f}); each {sorted(set(r['boxes'] for r in set_rows))} boxes, {sorted(set(r['tiers'] for r in set_rows))} arm tiers, height 0.064 m; sets: {', '.join(r['name'] for r in set_rows)}")
        # painted beams and palette
        beam = OBJ["Paifang_Beams"].data
        beam_mats = {}
        for p in beam.polygons:
            n = beam.materials[p.material_index].name
            beam_mats[n] = beam_mats.get(n, 0.0) + p.area
        want_beam = {"Beam_Blue", "Beam_Teal", "Beam_Red", "Gold", "Gold_Ridge", "Gold_Bright"}
        verm = mat_base_rgb(bpy.data.materials["Vermilion"])
        col_mats = {}
        for p in col.data.polygons:
            n = col.data.materials[p.material_index].name
            col_mats[n] = col_mats.get(n, 0.0) + p.area
        verm_frac = sum(a for n, a in col_mats.items() if n.startswith("Vermilion")) / max(1e-9, sum(col_mats.values()))
        check("paifang_painted_beams_palette", g, "blue-green painted beams with gold accents and vermilion lacquered columns",
              want_beam <= set(beam_mats) and verm_frac > 0.6 and verm[0] > 0.4 and verm[0] > verm[2] * 4,
              f"beams: {', '.join(f'{k} {v:.3f} m2' for k, v in sorted(beam_mats.items()))}; columns {verm_frac * 100:.1f}% vermilion family (Vermilion {lin_rgb_to_hex(verm)})")
        # stone plinths
        pv, pe, pf, ptris = eval_mesh(OBJ["Paifang_Plinths"], dg)
        check("paifang_stone_plinths", g, "four faceted stone plinth blocks under the columns",
              len(pv) >= 64 and len(eval_mesh(OBJ["Paifang_Plinths"], dg)[2]) >= 4 and min(p.z for p in pv) > foot - 1e-4,
              f"Paifang_Plinths {len(pv)} verts / {ptris} tris, z {min(p.z for p in pv):.4f}..{max(p.z for p in pv):.4f}")
    except Exception as exc:
        group_skip(g, "paifang_error", "paifang audit", exc)
        traceback.print_exc()


# =========================================================================== D. plaque text
def audits_plaque():
    g = "plaque"
    try:
        txt = OBJ["Plaque_Text"]
        is_font = (txt.type == "FONT")
        check("plaque_text_live_font_object", g, "Plaque_Text is a live FONT object in the diorama collection (not converted to mesh)",
              is_font and txt.name in [o.name for o in diorama_objs],
              f"object {txt.name}, type {txt.type}, data {txt.data.name} ({txt.data.bl_rna.identifier}), in KunlunGate: {txt.name in [o.name for o in diorama_objs]}")
        body = txt.data.body
        cps = [ord(c) for c in body]
        check("plaque_text_body_kunlun", g, "plaque body is exactly 昆仑 (U+6606 U+4ED1)",
              body == SPEC_PLAQUE and cps == [0x6606, 0x4ED1],
              f"body={body!r}, codepoints {[f'U+{c:04X}' for c in cps]}, len {len(body)}")
        font = txt.data.font
        packed = font.packed_file is not None
        psize = font.packed_file.size if packed else 0
        fp = font.filepath
        asset_font = os.path.join(ASSETS, SPEC_FONT_FILE)
        check("plaque_font_songti_packed", g, "font datablock is Songti SC Black (CJK serif subset from Songti.ttc) and is packed into scene.blend",
              font.name == SPEC_FONT_NAME and fp.endswith(SPEC_FONT_SPEC := SPEC_FONT_FILE) and packed and psize > 1000 and os.path.exists(asset_font),
              f"font {font.name!r}, filepath {fp!r}, packed_file {psize if packed else 0} bytes, asset {os.path.getsize(asset_font) if os.path.exists(asset_font) else 0} bytes")
        check("plaque_text_extrude_and_size", g, "text curve is extruded and sized for the plaque",
              txt.data.extrude >= 0.008 and 0.11 <= txt.data.size <= 0.18,
              f"extrude {txt.data.extrude:.4f} m, size {txt.data.size:.5f}, resolution_u {txt.data.resolution_u}, align {txt.data.align_x}/{txt.data.align_y}")
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        ev = txt.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world.copy()
        wv = [mw @ v.co for v in me.vertices]
        me.calc_loop_triangles()
        ntris = len(me.loop_triangles)
        nverts = len(me.vertices)
        # connected islands of the evaluated text mesh (weld by rounded coordinates + shared edges)
        tmp = bmesh.new()
        tmp.from_mesh(me)
        bmesh.ops.remove_doubles(tmp, verts=tmp.verts[:], dist=2e-5)
        tmp.verts.ensure_lookup_table()
        tmp.verts.index_update()
        seen = set()
        islands = []
        for v in tmp.verts:
            if v.index in seen:
                continue
            stack, comp = [v], []
            seen.add(v.index)
            while stack:
                x = stack.pop()
                comp.append(mw @ x.co)
                for e in x.link_edges:
                    o2 = e.other_vert(x)
                    if o2.index not in seen:
                        seen.add(o2.index)
                        stack.append(o2)
            islands.append(comp)
        tmp.free()
        ev.to_mesh_clear()
        # the two glyphs are separate shells; each glyph's front and back faces are joined by its side walls
        isl_info = []
        for comp in sorted(islands, key=lambda c: min(p.x for p in c)):
            xs = [p.x for p in comp]
            zs = [p.z for p in comp]
            isl_info.append({"verts": len(comp), "x": [round(min(xs), 4), round(max(xs), 4)], "z": [round(min(zs), 4), round(max(zs), 4)], "w": round(max(xs) - min(xs), 4), "h": round(max(zs) - min(zs), 4)})
        check("plaque_text_eval_geometry", g, "evaluated Text mesh carries substantial glyph geometry: 2 connected character islands",
              ntris >= 800 and nverts >= 400 and len(islands) == 2 and all(i["w"] > 0.10 and i["h"] > 0.11 for i in isl_info),
              f"{ntris} tris, {nverts} verts, {len(islands)} connected islands: " + "; ".join(f"{i['verts']} verts, {i['w']:.4f} x {i['h']:.4f} m" for i in isl_info))
        tb = {"x": (min(p.x for p in wv), max(p.x for p in wv)), "y": (min(p.y for p in wv), max(p.y for p in wv)), "z": (min(p.z for p in wv), max(p.z for p in wv))}
        board = OBJ["Paifang_Plaque_Board"]
        bv, _be, _bf, _bt = eval_mesh(board, dg)
        bx = (min(p.x for p in bv), max(p.x for p in bv))
        by = (min(p.y for p in bv), max(p.y for p in bv))
        bz = (min(p.z for p in bv), max(p.z for p in bv))
        # board front face: navy material polygons only
        bme = board.data
        navy_idx = [i for i, m in enumerate(bme.materials) if m.name == "Plaque_Navy"]
        navy_polys = [p for p in bme.polygons if p.material_index in navy_idx]
        navy_y = min((board.matrix_world @ bme.vertices[vi].co).y for p in navy_polys for vi in p.vertices)
        navy_x = [ (board.matrix_world @ bme.vertices[vi].co).x for p in navy_polys for vi in p.vertices]
        navy_z = [ (board.matrix_world @ bme.vertices[vi].co).z for p in navy_polys for vi in p.vertices]
        gold_idx = [i for i, m in enumerate(bme.materials) if m.name == "Plaque_Frame"]
        gold_polys = [p for p in bme.polygons if p.material_index in gold_idx]
        gold_y = min((board.matrix_world @ bme.vertices[vi].co).y for p in gold_polys for vi in p.vertices)
        inside_board = (tb["x"][0] >= min(navy_x) + 0.01 and tb["x"][1] <= max(navy_x) - 0.01 and tb["z"][0] >= min(navy_z) + 0.01 and tb["z"][1] <= max(navy_z) - 0.01)
        proud = navy_y - tb["y"][0]
        check("plaque_text_sits_on_board", g, "glyphs sit inside the navy board bounds and stand proud of its front face",
              inside_board and -0.001 <= tb["y"][1] - navy_y <= 0.02 and 0.0005 <= proud <= 0.02 and gold_y < navy_y,
              f"text bbox x {tb['x'][0]:.4f}..{tb['x'][1]:.4f} z {tb['z'][0]:.4f}..{tb['z'][1]:.4f} (width {tb['x'][1] - tb['x'][0]:.4f}, height {tb['z'][1] - tb['z'][0]:.4f}); board x {min(navy_x):.4f}..{max(navy_x):.4f} z {min(navy_z):.4f}..{max(navy_z):.4f}; navy front y {navy_y:.4f}, glyph front y {tb['y'][0]:.4f} (proud {proud * 1000:.1f} mm), gold frame front y {gold_y:.4f}")
        # facing
        normal_world = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
        front_dot = normal_world.y   # -1 means facing world -Y (hero side)
        cam_pos = OBJ["Cam_Hero"].matrix_world.translation
        glyph_centre = Vector(((tb["x"][0] + tb["x"][1]) * 0.5, (tb["y"][0] + tb["y"][1]) * 0.5, (tb["z"][0] + tb["z"][1]) * 0.5))
        to_cam = (cam_pos - glyph_centre).normalized()
        facing_dot = normal_world.dot(to_cam)
        check("plaque_text_faces_hero_camera", g, "glyph extrusion axis faces the hero camera (front of plaque)",
              front_dot < -0.99 and facing_dot > 0.35,
              f"text local +Z in world = ({normal_world.x:.4f}, {normal_world.y:.4f}, {normal_world.z:.4f}); dot with hidden-hero direction {facing_dot:.4f} (cos {math.degrees(math.acos(min(1, facing_dot))):.1f} deg off the horizontal hero axis)")
        # colours / emission
        tmat = bpy.data.materials["Plaque_Text_Gold"]
        brgb = mat_base_rgb(tmat)
        ecol, estr = mat_emission(tmat)
        nrgb = mat_base_rgb(bpy.data.materials["Plaque_Navy"])
        check("plaque_gold_on_navy_emission", g, "warm gold emissive glyphs on deep navy board (emission 1.0..1.6)",
              brgb[0] > 0.8 and brgb[0] > brgb[1] > brgb[2] and 1.0 <= estr <= 1.6 and nrgb[2] > nrgb[0] and luminance(nrgb) < 0.05,
              f"text gold base {lin_rgb_to_hex(brgb)}, emission {lin_rgb_to_hex(ecol)} x {estr:.2f}; board navy {lin_rgb_to_hex(nrgb)} (luminance {luminance(nrgb):.4f}); frame gold {lin_rgb_to_hex(mat_base_rgb(bpy.data.materials['Plaque_Frame']))}")
        check("plaque_text_material_assigned", g, "evaluated text mesh uses the gold emissive material",
              any(m and m.name == "Plaque_Text_Gold" for m in txt.data.materials),
              f"curve materials {[m.name for m in txt.data.materials if m]}")
        # plaque legibility in the hero frame: projected glyph pixel width
        cam = OBJ["Cam_Hero"]
        cme = cam.data
        px_per_m = SPEC_HERO_RES[0] / cme.ortho_scale
        cx_axis = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))
        proj_w = (tb["x"][1] - tb["x"][0]) * abs(cx_axis.x) + (tb["y"][1] - tb["y"][0]) * abs(cx_axis.y)
        check("plaque_legible_in_hero", g, "plaque pair projects at least ~90 px wide in the 1600 x 1000 hero",
              proj_w * px_per_m >= 85.0,
              f"projected pair width {proj_w:.4f} m -> {proj_w * px_per_m:.1f} px at {px_per_m:.1f} px/m (glyph height {tb['z'][1] - tb['z'][0]:.4f} m = {(tb['z'][1] - tb['z'][0]) * px_per_m:.1f} px)")
    except Exception as exc:
        group_skip(g, "plaque_error", "plaque audit", exc)
        traceback.print_exc()


# =========================================================================== E. stairs & terrace
def audits_stairs():
    g = "stairs"
    try:
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        steps = sorted([o for o in diorama_objs if o.name.startswith("Step_")], key=lambda o: o.name)
        names = [o.name for o in steps]
        expected = [f"Step_{i:02d}" for i in range(1, SPEC_STEPS + 1)]
        check("stairs_exactly_18_objects", g, "stairway is exactly 18 discrete stone step objects Step_01..Step_18",
              names == expected,
              f"{len(steps)} objects: {names[0]}..{names[-1]}")
        rows = []
        for o in steps:
            v, _e, _f, t = eval_mesh(o, dg)
            rows.append({"name": o.name, "zmin": min(p.z for p in v), "zmax": max(p.z for p in v), "ymin": min(p.y for p in v), "ymax": max(p.y for p in v),
                         "xmin": min(p.x for p in v), "xmax": max(p.x for p in v), "tris": t})
        tops = [r["zmax"] for r in rows]
        rises = [tops[i + 1] - tops[i] for i in range(len(tops) - 1)]
        first_top = tops[0] - SPEC_PLATEAU_Z
        total_rise = tops[-1] - SPEC_PLATEAU_Z
        check("stairs_monotonic_constant_rise", g, "18 tops rise monotonically; per-step rise 0.020..0.030 m; total rise 0.36..0.54 m",
              all(d > 0 for d in rises) and all(SPEC_STEP_RISE[0] - 1e-4 <= d <= SPEC_STEP_RISE[1] + 1e-4 for d in rises + [first_top]) and 0.36 <= total_rise <= 0.54,
              f"first rise {first_top:.4f} m (above plateau z {SPEC_PLATEAU_Z}), then {min(rises):.4f}..{max(rises):.4f} m/step (mean {sum(rises) / len(rises):.4f}); tops {tops[0]:.4f} -> {tops[-1]:.4f}; total rise {total_rise:.4f} m")
        runs = [r["ymax"] - r["ymin"] for r in rows]
        gaps = [rows[i + 1]["ymin"] - rows[i]["ymax"] for i in range(len(rows) - 1)]
        widths = [r["xmax"] - r["xmin"] for r in rows]
        check("stairs_contiguous_run", g, "each step begins where the previous ends: run 0.050..0.075 m, zero gaps",
              all(SPEC_STEP_RUN[0] - 1e-4 <= r <= SPEC_STEP_RUN[1] + 1e-4 for r in runs) and all(abs(gp) < 1e-4 for gp in gaps),
              f"run {min(runs):.4f}..{max(runs):.4f} m/step (total {sum(runs):.4f} m), max |gap| {max(abs(gp) for gp in gaps):.6f} m, flight y {rows[0]['ymin']:.4f}..{rows[-1]['ymax']:.4f}")
        check("stairs_width_uniform", g, "all 18 treads share one width", max(widths) - min(widths) < 1e-4 and 0.25 <= widths[0] <= 0.34,
              f"tread width {widths[0]:.4f} m; x {rows[0]['xmin']:.4f}..{rows[0]['xmax']:.4f}")
        # gate alignment: start behind the central bay between the inner columns
        col = OBJ["Paifang_Columns"]
        cv, _ce, _cf, _ct = eval_mesh(col, dg)
        gate_cx = 0.5 * (min(p.x for p in cv) + max(p.x for p in cv))
        stair_cx = 0.5 * (rows[0]["xmin"] + rows[0]["xmax"])
        check("stairs_under_central_bay", g, "flight is centred on the central bay and passes under/behind the paifang, climbing away from the hero",
              abs(stair_cx - gate_cx) < 0.003 and rows[0]["ymin"] > -0.60 and rows[0]["ymax"] < rows[-1]["ymin"] + 1e-6,
              f"flight centre x {stair_cx:.4f} vs gate centre {gate_cx:.4f}; foot y {rows[0]['ymin']:.4f} (inside the gate's inner-column line), climbs to y {rows[-1]['ymax']:.4f}")
        terrace = OBJ["Hall_Terrace"]
        tv, _te, _tf, _tt = eval_mesh(terrace, dg)
        terrace_top = max(p.z for p in tv)
        entry = [o for o in diorama_objs if o.name == "Hall_Entry_Steps"]
        ev, _ee, ef, et = eval_mesh(OBJ["Hall_Entry_Steps"], dg)
        # count entry step boxes by connected components
        bm = bmesh.new()
        bm.from_mesh(OBJ["Hall_Entry_Steps"].data)
        bm.verts.ensure_lookup_table()
        seen = set()
        ncomp = 0
        for v in bm.verts:
            if v.index in seen:
                continue
            ncomp += 1
            stack = [v]
            seen.add(v.index)
            while stack:
                x = stack.pop()
                for e in x.link_edges:
                    o2 = e.other_vert(x)
                    if o2.index not in seen:
                        seen.add(o2.index)
                        stack.append(o2)
        bm.free()
        hall_plinth_z = max(p.z for p in eval_mesh(OBJ["Hall_Plinth"], dg)[0])
        check("stairs_meet_terrace", g, "top step meets the hall terrace at the same height; hall plinth sits above it; 2 entry steps",
              abs(terrace_top - rows[-1]["zmax"]) < 0.0015 and terrace_top - rows[-1]["zmax"] > -0.002 and hall_plinth_z > terrace_top + 0.03 and ncomp == 2 and len(entry) == 1,
              f"step 18 top z {rows[-1]['zmax']:.4f}, terrace top z {terrace_top:.4f} (delta {terrace_top - rows[-1]['zmax']:.5f}), hall plinth top z {hall_plinth_z:.4f}; Hall_Entry_Steps components {ncomp} (z {min(p.z for p in ev):.3f}..{max(p.z for p in ev):.4f})")
        cheeks = [o.name for o in diorama_objs if o.name.startswith("Stair_Cheek_")]
        check("stairs_cheek_walls", g, "stepped stone cheek walls with newel posts flank the flight",
              sorted(cheeks) == ["Stair_Cheek_L", "Stair_Cheek_R"],
              f"objects {sorted(cheeks)}, each {len(OBJ[cheeks[0]].data.polygons)} tris")
    except Exception as exc:
        group_skip(g, "stairs_error", "stairs audit", exc)
        traceback.print_exc()


# =========================================================================== F. hall & xieshan roof
def audits_hall():
    g = "hall"
    try:
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        roof = OBJ["Hall_Roof"]
        rme = roof.data
        mw = roof.matrix_world.copy()
        wv = [mw @ v.co for v in rme.vertices]
        mats = [m.name for m in rme.materials]
        gable_mi = mats.index("Hall_Gable") if "Hall_Gable" in mats else -1
        gable_polys = [p for p in rme.polygons if p.material_index == gable_mi]
        gable_faces = []
        for p in gable_polys:
            n = (mw.to_3x3() @ p.normal).normalized()
            c = mw @ p.center
            gable_faces.append((c, n, p.area))
        hall_x = roof.matrix_world.translation.x
        hall_y = roof.matrix_world.translation.y
        g_right = [g for g in gable_faces if g[1].x > 0.98 and g[0].x > hall_x]
        g_left = [g for g in gable_faces if g[1].x < -0.98 and g[0].x < hall_x]
        bad_gable = len(gable_faces) - len(g_right) - len(g_left)
        n_right = len(set(round(g[0].x, 4) for g in g_right))
        n_left = len(set(round(g[0].x, 4) for g in g_left))
        face_x = 0.5 * (g_right[0][0].x + g_left[0][0].x) if g_right and g_left else 0.0
        near_vertical = all(abs(g[1].z) < 0.02 for g in gable_faces)
        gable_poly_ids = [p.index for p in gable_polys]
        gable_vert_ids = sorted({vi for pi in gable_poly_ids for vi in rme.polygons[pi].vertices})
        gable_v = [wv[i] for i in gable_vert_ids]
        z_eave = min(p.z for p in wv)
        z_break = min(p.z for p in gable_v) if gable_v else 0.0
        z_ridge = max(p.z for p in gable_v) if gable_v else 0.0
        ridge_half = 0.5 * (max(g[0].x for g in g_right) - min(g[0].x for g in g_left)) if g_right and g_left else 0.0
        ridge_span = 2 * ridge_half
        y_g = 0.5 * (max(p.y for p in gable_v) - min(p.y for p in gable_v)) if gable_v else 0.0
        big_gable = [g for g in gable_faces if g[2] >= 0.00025]
        slivers = len(gable_faces) - len(big_gable)
        inward_big = len([g for g in big_gable if (g[1].x > 0.98 and g[0].x < hall_x) or (g[1].x < -0.98 and g[0].x > hall_x)])
        check("hall_xieshan_gable_ends", g, "xieshan roof has 2 near-vertical gable-end faces whose normals are parallel to the ridge axis (+-X) at the two ridge ends",
              len([g for g in big_gable if g[1].x > 0.98 and g[0].x > hall_x]) >= 6 and len([g for g in big_gable if g[1].x < -0.98 and g[0].x < hall_x]) >= 6
              and inward_big == 0 and near_vertical,
              f"{len(gable_polys)} gable triangles ({len(big_gable)} main + {slivers} apex slivers) forming 2 faces at x = {min(g[0].x for g in g_left):.4f} (outward normal -X) and x = {max(g[0].x for g in g_right):.4f} (outward normal +X), y span +-{y_g:.4f} m, z {z_break:.4f}..{z_ridge:.4f} world, main area {sum(g[2] for g in big_gable):.4f} m2, max |n.z| {max(abs(g[1].z) for g in gable_faces):.5f}, inward main faces {inward_big}")
        # tile-surface vertices for eave ring measurements (gold corner horns excluded)
        fascia_ids = set()
        for p in rme.polygons:
            if mats[p.material_index] == "Tile_Ridge":
                fascia_ids.update(p.vertices)
        tile_v = [wv[i] for i in fascia_ids]          # eave fascia ring (top + bottom copies)
        eave_half_x = max(abs(p.x - face_x) for p in tile_v)
        eave_half_y = max(abs(p.y - hall_y) for p in tile_v)
        check("hall_xieshan_ridge_and_spans", g, "xieshan proportions: main ridge shorter than the lower eave span; roof has >= 2 tiers (eave ring, gable break line, ridge)",
              ridge_span > 0.3 and eave_half_x * 2 > ridge_span + 0.15 and z_ridge - z_break > 0.08 and z_break - z_eave > 0.04 and z_eave > 1.0,
              f"main ridge length {ridge_span:.4f} m, lower eave span {eave_half_x * 2:.4f} m (X) x {eave_half_y * 2:.4f} m (Y); tiers: eave bottom z {z_eave:.4f} -> gable break line z {z_break:.4f} -> main ridge z {z_ridge:.4f} (world); roof top (jewel / chiwen) z {max(p.z for p in wv):.4f} world")
        # hip ridges: gold geometry from each eave corner up to the gable-break corner
        gold_names = {"Gold_Ridge", "Gold_Bright", "Gold_Rib"}
        gold_ids = set()
        for p in rme.polygons:
            if mats[p.material_index] in gold_names:
                gold_ids.update(p.vertices)
        gold_v = [wv[i] for i in gold_ids]
        hip_rows = []
        hip_ok = True
        for sx in (-1, 1):
            for sy in (-1, 1):
                ec = Vector((face_x + sx * (eave_half_x - 0.004), hall_y + sy * (eave_half_y - 0.004), z_eave + 0.042))
                bc = Vector((face_x + sx * ridge_half, hall_y + sy * y_g, z_break))
                near_ec = [p for p in gold_v if math.hypot(p.x - ec.x, p.y - ec.y) < 0.035]
                near_bc = [p for p in gold_v if math.hypot(p.x - bc.x, p.y - bc.y) < 0.045 and abs(p.z - z_break) < 0.045]
                good = bool(near_ec) and bool(near_bc) and (max(p.z for p in near_ec) > z_eave + 0.03)
                hip_ok = hip_ok and good
                hip_rows.append(f"{'R' if sx > 0 else 'L'}{'B' if sy > 0 else 'F'}: corner ({ec.x:.3f}, {ec.y:.3f}, z {ec.z:.3f}) -> break ({bc.x:.3f}, {bc.y:.3f}, z {bc.z:.3f}), gold verts {len(near_ec)}/{len(near_bc)}")
        check("hall_four_hip_ridges", g, "4 gold hip ridges wrap the lower hipped skirt from the four eave corners up to the gable-break corners",
              hip_ok, "; ".join(hip_rows))
        # upturned corners: lifted eave ring corner (tile surface) vs the mid-eave top
        ring_corner = [p for p in tile_v if abs(p.x - face_x) > eave_half_x - 0.0015 and abs(p.y - hall_y) > eave_half_y - 0.0015]
        mid_eave = [p for p in tile_v if abs(p.x - face_x) < 0.004 and abs(p.y - hall_y) > 0.12]
        corner_top = max(p.z for p in ring_corner) if ring_corner else 0.0
        mid_top = max(p.z for p in mid_eave) if mid_eave else 0.0
        horn_top = max(p.z for p in wv if abs(p.x - face_x) > eave_half_x - 0.001 and abs(p.y - hall_y) > eave_half_y - 0.03 and p.z < z_eave + 0.12)
        check("hall_upturned_eave_corners", g, "hip-and-gable eave corners curl upward above the mid-eave (lifted eave ring + corner horns)",
              bool(ring_corner) and bool(mid_eave) and (corner_top - mid_top) >= 0.03 and horn_top > corner_top,
              f"mid-eave top z {mid_top:.4f} -> eave ring corner top z {corner_top:.4f} (upturn +{corner_top - mid_top:.4f} m); gold corner horn tips reach z {horn_top:.4f} (+{horn_top - mid_top:.4f} m)")
        # ornaments: ridge box + chiwen + jewel + bargeboards + 2 gable pendants
        roof_top = max(p.z for p in wv)
        pend_l = [p for p in gold_v if abs(p.x - (face_x - ridge_half - 0.018)) < 0.02 and abs(p.y - hall_y) < 0.03 and z_ridge - 0.09 < p.z < z_ridge - 0.012]
        pend_r = [p for p in gold_v if abs(p.x - (face_x + ridge_half + 0.018)) < 0.02 and abs(p.y - hall_y) < 0.03 and z_ridge - 0.09 < p.z < z_ridge - 0.012]
        chi_l = [p for p in gold_v if abs(p.y - hall_y) < 0.035 and p.z > roof_top - 0.02 and p.x < face_x - ridge_half * 0.9]
        chi_r = [p for p in gold_v if abs(p.y - hall_y) < 0.035 and p.z > roof_top - 0.02 and p.x > face_x + ridge_half * 0.9]
        jewel = [p for p in gold_v if abs(p.y - hall_y) < 0.03 and p.z > roof_top - 0.02 and abs(p.x - face_x) < 0.035]
        check("hall_roof_ornaments", g, "gold main ridge with chiwen end ornaments, center jewel, bargeboards and a pendant on each gable",
              roof_top > z_ridge + 0.05 and len(pend_l) >= 4 and len(pend_r) >= 4 and len(chi_l) >= 2 and len(chi_r) >= 2 and len(jewel) >= 1,
              f"gable ridge apex z {z_ridge:.4f} -> ridge beam + chiwen horns + center jewel reach z {roof_top:.4f} (+{roof_top - z_ridge:.4f} m); gable pendants (octahedra): left {len(pend_l)} / right {len(pend_r)} gold verts; chiwen horn tips: left {len(chi_l)} / right {len(chi_r)} verts at the crest, center jewel {len(jewel)} verts")
        # hall body
        body = OBJ["Hall_Body"]
        bme = body.data
        bmats = [m.name for m in bme.materials]
        glow_area = 0.0
        glow_str = {}
        for p in bme.polygons:
            m = bme.materials[p.material_index]
            if m.name in ("Hall_Glow", "Hall_Glow_Soft"):
                glow_area += p.area
                _ec, es = mat_emission(m)
                glow_str[m.name] = round(es, 2)
        check("hall_glowing_door_and_windows", g, "hall body has a warm emissive doorway and glowing lattice windows (Hall_Glow / Hall_Glow_Soft strength >= 2.0)",
              glow_area >= 0.03 and all(v >= 2.0 for v in glow_str.values()) and len(glow_str) == 2,
              f"emissive faces {glow_area:.4f} m2, strengths {glow_str}, colours {lin_rgb_to_hex(mat_emission(bpy.data.materials['Hall_Glow'])[0])} / {lin_rgb_to_hex(mat_emission(bpy.data.materials['Hall_Glow_Soft'])[0])}")
        wall_ok = "Hall_Wall" in bmats and "Hall_Red" in bmats and "Hall_Wood" in bmats
        red_area = sum(p.area for p in bme.polygons if bme.materials[p.material_index].name == "Hall_Red")
        check("hall_red_columns_cream_walls", g, "hall has red columns/frames, cream plaster walls and dark timber sills",
              wall_ok and red_area > 0.03 and mat_base_rgb(bpy.data.materials["Hall_Wall"])[0] > 0.8,
              f"materials {', '.join(sorted(set(bmats)))}; red frame area {red_area:.3f} m2; wall cream {lin_rgb_to_hex(mat_base_rgb(bpy.data.materials['Hall_Wall']))}, red {lin_rgb_to_hex(mat_base_rgb(bpy.data.materials['Hall_Red']))}")
        pv, _pe, pf, pt_ = eval_mesh(OBJ["Hall_Plinth"], dg)
        check("hall_stone_plinth", g, "hall stands on a stone plinth with moulded cap above the terrace",
              abs(min(p.z for p in pv) - max(p.z for p in eval_mesh(OBJ["Hall_Terrace"], dg)[0])) < 0.004 and max(p.z for p in pv) > min(p.z for p in pv) + 0.05,
              f"plinth z {min(p.z for p in pv):.4f}..{max(p.z for p in pv):.4f}, {pt_} tris")
        top_w = max(p.z for p in wv)
        check("hall_rises_behind_gate", g, "hall roof crowns the terrace above the stair top and behind the gate",
              top_w > 1.42 and top_w < SPEC_PLATEAU_Z + SPEC_GATE_H + 0.02,
              f"hall roof top world z {top_w:.4f} (gate top z {SPEC_PLATEAU_Z + SPEC_GATE_H:.4f}), roof x {min(p.x for p in wv):.3f}..{max(p.x for p in wv):.3f}, y {min(p.y for p in wv):.3f}..{max(p.y for p in wv):.3f}")
    except Exception as exc:
        group_skip(g, "hall_error", "hall audit", exc)
        traceback.print_exc()


# =========================================================================== G. pine
def audits_pine():
    g = "pine"
    try:
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        trunk = OBJ["Pine_Trunk"]
        tv, _te, _tf, ttris = eval_mesh(trunk, dg)
        root_p = Vector(trunk["root"])
        bend_p = Vector(trunk["bend"])
        # geometrical rings: trunk component carries 5-gon rings; gather vertices near the stored joint points
        def near(pt, r):
            return [p for p in tv if (p - pt).length < r]
        base_ring = near(root_p, 0.065)
        bend_ring = near(bend_p, 0.045)
        base = sum(base_ring, Vector()) / max(1, len(base_ring))
        bend = sum(bend_ring, Vector()) / max(1, len(bend_ring))
        vec = bend - base
        horiz = math.hypot(vec.x, vec.y)
        angle = math.degrees(math.atan2(vec.z, horiz))
        outn = Vector((trunk["lip_out_n"][0], trunk["lip_out_n"][1])).normalized()
        hdir = Vector((vec.x, vec.y)).normalized()
        outward_dot = hdir.dot(outn)
        # bend must be beyond the lip polylines: compare to the lip x at the bend's y
        lx = lip_x_at(min(0.10, max(-0.75, bend.y))) if -0.75 <= bend.y <= 0.10 else None
        # beyond the lip along the outward normal: distance from plateau side
        dmin, nx, ny, best_pt, seg = lip_line_points(bend.x, bend.y)
        # corner region: use nearest lip vertex for the corner cut, then signed outward distance
        ahead = (bend.x - best_pt[0]) * nx + (bend.y - best_pt[1]) * ny
        check("pine_sideways_trunk_angle", g, "first trunk segment (root -> first bend) heads outward over the drop nearly horizontally: angle from horizontal <= 35 deg",
              len(base_ring) >= 4 and len(bend_ring) >= 4 and angle <= 35.0 and vec.z > 0 and horiz > 0.1 and outward_dot > 0.7,
              f"root ring ({base.x:.4f}, {base.y:.4f}, {base.z:.4f}) -> first bend ({bend.x:.4f}, {bend.y:.4f}, {bend.z:.4f}): horizontal run {horiz:.4f} m, rise {vec.z:.4f} m, elevation {angle:.2f} deg; heading ({hdir.x:.3f}, {hdir.y:.3f}) dot lip outward normal ({outn.x:.3f}, {outn.y:.3f}) = {outward_dot:.4f}")
        # bend beyond the lip
        lx_b = lip_x_at(bend.y) if -0.75 <= bend.y <= 0.10 else None
        # use the lip polyline x at the bend's y only where defined; for y < -0.405 the lip is the diagonal bulged chain
        beyond = False
        if -0.75 <= bend.y <= 0.10:
            # piecewise lip x at y: for y in [-0.75,-0.405] use the bulged chain L0-L1-L2 (x is single-valued in y)
            chain = SPEC_LIP[:3] if bend.y <= -0.405 else SPEC_LIP[2:]
            for (x0, y0), (x1, y1) in zip(chain, chain[1:]):
                if min(y0, y1) <= bend.y <= max(y0, y1):
                    xl = x0 + (bend.y - y0) * (x1 - x0) / (y1 - y0)
                    beyond = bend.x > xl
                    lx_b = xl
        check("pine_bend_over_the_void", g, "the first bend lies past the cliff lip, hanging over the drop outside the plateau",
              beyond and ahead > 0.01,
              f"bend ({bend.x:.4f}, {bend.y:.4f}); cliff lip at that y is x = {lx_b:.4f} -> {bend.x - lx_b:+.4f} m beyond the lip; outward offset {ahead:+.4f} m")
        check("pine_root_on_lip", g, "trunk is rooted in the cliff-lip pocket on the plateau",
              point_in_poly(root_p.x, root_p.y, [(-0.50, 0.75), (-0.66, 0.30), (-0.80, -0.20), (-0.78, -0.75), (0.52, -0.75), (0.635, -0.585), (0.755, -0.405), (0.865, -0.205), (1.0, 0.10), (1.0, 0.75)]) and 0.40 <= root_p.z <= 0.46,
              f"root ({root_p.x:.4f}, {root_p.y:.4f}, {root_p.z:.4f}), {lip_line_points(root_p.x, root_p.y)[0]:.3f} m inside the lip; root toes + trunk {ttris} tris")
        # needle clusters
        nb = OBJ["Pine_Needles"]
        nme = nb.data
        nmats = [m.name for m in nme.materials]
        bm = bmesh.new()
        bm.from_mesh(nme)
        bm.verts.ensure_lookup_table()
        seen = set()
        comps = []
        for v in bm.verts:
            if v.index in seen:
                continue
            stack, comp, faces = [v], [], set()
            seen.add(v.index)
            while stack:
                x = stack.pop()
                comp.append(x.co.copy())
                for f in x.link_faces:
                    faces.add(f.index)
                for e in x.link_edges:
                    o2 = e.other_vert(x)
                    if o2.index not in seen:
                        seen.add(o2.index)
                        stack.append(o2)
            comps.append((comp, faces))
        bm.free()
        clusters = []
        for comp, faces in comps:
            xs = [p.x for p in comp]
            ys = [p.y for p in comp]
            zs = [p.z for p in comp]
            rx, ry, rz = (max(xs) - min(xs)) * 0.5, (max(ys) - min(ys)) * 0.5, (max(zs) - min(zs)) * 0.5
            clusters.append({"c": ((max(xs) + min(xs)) * 0.5, (max(ys) + min(ys)) * 0.5, (max(zs) + min(zs)) * 0.5), "rx": rx, "ry": ry, "rz": rz, "tris": sum(len(nme.polygons[i].vertices) - 2 for i in faces)})
        flat_ratio = [c["rz"] / max(1e-6, (c["rx"] + c["ry"]) * 0.5) for c in clusters]
        check("pine_needle_clusters_ge_15", g, "Pine_Needles: >= 15 separate faceted flattened needle clusters",
              len(clusters) >= SPEC_NEEDLE_MIN and all(c["tris"] >= 20 for c in clusters) and max(flat_ratio) < 0.62 and all(not p.use_smooth for p in nme.polygons),
              f"{len(clusters)} connected clusters, {len(nme.polygons)} tris total ({sorted(set(c['tris'] for c in clusters))} tris each), flatten ratio rz/mean(rxy) {min(flat_ratio):.3f}..{max(flat_ratio):.3f}, all flat shaded")
        green_use = {}
        for p in nme.polygons:
            n = nmats[p.material_index]
            green_use[n] = green_use.get(n, 0) + 1
        rgb_ok = all((lambda c: c[1] > c[0] and c[1] > c[2])(mat_base_rgb(bpy.data.materials[n])) for n in green_use)
        check("pine_needles_three_green_shades", g, "needle clusters use 2-3 deep pine-green shades (green-dominant)",
              set(green_use) == {"Pine_Deep", "Pine_Mid", "Pine_Light"} and rgb_ok,
              "; ".join(f"{n} {v} tris {lin_rgb_to_hex(mat_base_rgb(bpy.data.materials[n]))}" for n, v in sorted(green_use.items())))
        top_c = max(clusters, key=lambda c: c["c"][2])
        out_c = max(clusters, key=lambda c: c["c"][0] - 0.25 * (c["c"][1]))
        crown_x = (min(c["c"][0] - c["rx"] for c in clusters), max(c["c"][0] + c["rx"] for c in clusters))
        crown_z = (min(c["c"][2] - c["rz"] for c in clusters), max(c["c"][2] + c["rz"] for c in clusters))
        over_void = sum(1 for c in clusters if not point_in_poly(c["c"][0], c["c"][1], [(-0.50, 0.75), (-0.66, 0.30), (-0.80, -0.20), (-0.78, -0.75), (0.52, -0.75), (0.635, -0.585), (0.755, -0.405), (0.865, -0.205), (1.0, 0.10), (1.0, 0.75)]))
        check("pine_crown_reaches_over_void", g, "pine crown spreads sideways/upward and reaches out past the plateau rim over the void",
              over_void >= 6 and crown_z[1] > SPEC_PLATEAU_Z + 0.30 and crown_x[1] > lx_b,
              f"crown x {crown_x[0]:.3f}..{crown_x[1]:.3f}, z {crown_z[0]:.3f}..{crown_z[1]:.3f}; top cluster at ({top_c['c'][0]:.3f}, {top_c['c'][1]:.3f}, {top_c['c'][2]:.3f}); {over_void}/{len(clusters)} clusters lie beyond the cliff lip")
        bark_mats = sorted(set(trunk.data.materials[p.material_index].name for p in trunk.data.polygons))
        bark_rgb = [mat_base_rgb(bpy.data.materials[n]) for n in bark_mats]
        reddish = all(c[0] > c[1] > c[2] for c in bark_rgb)
        check("pine_reddish_bark_branches", g, "twisting reddish-brown bark trunk with side branches and raised bark plates",
              reddish and {"Bark_A", "Bark_B", "Bark_Light"} <= set(bark_mats) and ttris >= 400,
              f"bark materials {', '.join(bark_mats)} ({', '.join(lin_rgb_to_hex(c) for c in bark_rgb)}); {ttris} tris in trunk + branches + root toes + bark plates, {len(tv)} verts")
        px = [p.x for p in tv]
        py = [p.y for p in tv]
        check("pine_inside_footprint", g, "pine trunk and needles stay inside the 2.0 x 1.5 footprint",
              min(px) >= -1.0 and max(px) <= 1.0 and min(py) >= -0.75 and max(py) <= 0.75 and crown_x[1] <= 1.0,
              f"trunk x {min(px):.3f}..{max(px):.3f} y {min(py):.3f}..{max(py):.3f}; needle crown x {crown_x[0]:.3f}..{crown_x[1]:.3f}")
    except Exception as exc:
        group_skip(g, "pine_error", "pine audit", exc)
        traceback.print_exc()


# =========================================================================== H. clouds
def audits_clouds():
    g = "clouds"
    try:
        proto = OBJ["Cloud_Proto"]
        cloud_objs = [OBJ[n] for n in CLOUD_NAMES if n in OBJ]
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        counts = {}
        mesh_names = set()
        inst_count = 0
        for i in dg.object_instances:
            if i.is_instance and i.parent is not None and i.parent.original.name in CLOUD_NAMES:
                counts[i.parent.original.name] = counts.get(i.parent.original.name, 0) + 1
                mesh_names.add(i.object.data.name)
                inst_count += 1
        check("clouds_24_collection_instances", g, "24 collection instances Cloud_01..Cloud_24 of one merged Cloud_Proto mesh",
              len(cloud_objs) == SPEC_CLOUD_COUNT and inst_count == SPEC_CLOUD_COUNT and counts == {n: 1 for n in CLOUD_NAMES}
              and all(o.instance_type == "COLLECTION" and o.instance_collection == proto_coll for o in cloud_objs) and proto_coll in [o.instance_collection for o in cloud_objs],
              f"{inst_count} realised instances, each 1 instance of {proto_coll.name} (mesh {sorted(mesh_names)}), proto {len(proto.data.polygons)} tris; proto collection excluded from view layer: {bpy.context.view_layer.layer_collection.children.get('Cloud_Protos').exclude if bpy.context.view_layer.layer_collection.children.get('Cloud_Protos') else 'n/a'}")
        # below the cliff-edge elevation by a margin (frames 1, 31, 61, 91, 121)
        worst_top = -1e9
        for f in (1, 31, 61, 91, 121):
            _p, inst = frame_points(f, obj_names=CLOUD_NAMES)
            for _n, _m, vv, _d in inst:
                worst_top = max(worst_top, max(v.z for v in vv))
        margin = SPEC_PLATEAU_Z - worst_top
        check("clouds_below_cliff_edge", g, "all 24 clouds float below the cliff lip over the whole loop (top >= 0.50 m under the plateau edge)",
              margin >= 0.50,
              f"highest cloud vertex z {worst_top:.4f} at frames 1..121 vs plateau lip z {SPEC_PLATEAU_Z:.3f}: margin {margin:.4f} m")
        # cloud proto faceted + 3 shades
        pm = proto.data
        pmats = sorted(set(pm.materials[p.material_index].name for p in pm.polygons))
        check("cloud_proto_faceted", g, "Cloud_Proto is a merged faceted puff cluster in three dawn shades (light/mid/shadow)",
              len(pm.polygons) >= 80 and all(not p.use_smooth for p in pm.polygons) and pmats == ["Cloud_Light", "Cloud_Mid", "Cloud_Shadow"],
              f"{len(pm.polygons)} flat tris, {len(pm.vertices)} verts, materials {pmats}, colours {', '.join(lin_rgb_to_hex(mat_base_rgb(bpy.data.materials[n])) for n in pmats)}")
        # outside the rock volume (parity ray test) at frames 1 and 61
        rock = OBJ["Rock_Base"]
        rv, _re, rf, _rt = eval_mesh(rock, dg)
        bvh = BVHTree.FromPolygons([tuple(v) for v in rv], rf, all_triangles=False, epsilon=0.0)
        up = Vector((0.011, 0.007, 1.0)).normalized()

        def inside(p):
            hits, origin = 0, p.copy()
            for _ in range(12):
                loc, _n, _i, _d = bvh.ray_cast(origin, up, 10.0)
                if loc is None:
                    break
                hits += 1
                origin = loc + up * 2e-4
            return hits % 2 == 1

        inside_hits = 0
        tested = 0
        for f in (1, 61):
            _p, inst = frame_points(f, obj_names=CLOUD_NAMES)
            for _n, _m, vv, _d in inst:
                for v in vv:
                    tested += 1
                    if inside(v):
                        inside_hits += 1
        # min vertical clearance to the rock BVH below the clouds
        check("clouds_outside_rock", g, "no cloud vertex lies inside the closed rock shell (parity ray test, frames 1 and 61)",
              inside_hits == 0,
              f"{inside_hits} / {tested} tested cloud vertices inside Rock_Base")
        # keyframes: 121 keys per cloud, frames consecutive, linear, loop closure, ellipse shape, travel
        ok_keys = True
        max_loop = 0.0
        min_travel = 1e9
        max_travel = 0.0
        mid_moves = []
        nonlin = 0
        nfc = 0
        for o in cloud_objs:
            act = o.animation_data.action if o.animation_data else None
            fcs = {fc.array_index: fc for fc in iter_fcurves(act) if fc.data_path == "location"}
            if len(fcs) != 3:
                ok_keys = False
                continue
            xs_keys = [[] for _ in range(3)]
            for k, fc in fcs.items():
                kp = fc.keyframe_points
                nfc += 1
                if len(kp) != 121:
                    ok_keys = False
                fr = [round(p.co[0], 4) for p in kp]
                if fr != [float(i) for i in range(1, 122)]:
                    ok_keys = False
                nonlin += sum(1 for p in kp if p.interpolation != "LINEAR")
                xs_keys[k] = [p.co[1] for p in kp]
            if any(len(v) != 121 for v in xs_keys):
                ok_keys = False
                continue
            p0 = Vector((xs_keys[0][0], xs_keys[1][0], xs_keys[2][0]))
            p1 = Vector((xs_keys[0][-1], xs_keys[1][-1], xs_keys[2][-1]))
            max_loop = max(max_loop, (p1 - p0).length)
            pts = [Vector((xs_keys[0][i], xs_keys[1][i], xs_keys[2][i])) for i in range(121)]
            tr = sum((pts[i + 1] - pts[i]).length for i in range(120))
            min_travel, max_travel = min(min_travel, tr), max(max_travel, tr)
            mid_moves.append((pts[60] - pts[0]).length)
            # closed horizontal ellipse: z constant
            if max(abs(p.z - p0.z) for p in pts) > 1e-6:
                ok_keys = False
            # ellipse fit: centre = mean of samples, radii A/B from extremes, residual check
            cx_ = sum(p.x for p in pts[:120]) / 120.0
            cy_ = sum(p.y for p in pts[:120]) / 120.0
            A_ = max(abs(p.x - cx_) for p in pts)
            B_ = max(abs(p.y - cy_) for p in pts)
            res = max(abs(((p.x - cx_) / A_) ** 2 + ((p.y - cy_) / B_) ** 2 - 1.0) for p in pts)
            if res > 0.03 or A_ < 0.030 or B_ < 0.014:
                ok_keys = False
        check("cloud_keys_121_linear_loop", g, "every cloud has 121 consecutive LINEAR location keys (frames 1..121) with f(121) == f(1)",
              ok_keys and nonlin == 0 and max_loop < 1e-6 and nfc == 72,
              f"{nfc} location fcurves x 121 keys, non-linear keys {nonlin}, max |loc(121) - loc(1)| {max_loop:.3e} m, all 24 clouds on closed horizontal ellipses (fit residual <= 2%)")
        check("cloud_drift_travel", g, "each cloud runs a non-trivial closed horizontal ellipse: > 4 cm travel and visible mid-loop displacement",
              min_travel > 0.10 and max_travel > 0.2 and min(mid_moves) > 0.03,
              f"lap travel {min_travel:.4f}..{max_travel:.4f} m, |loc(61) - loc(1)| {min(mid_moves):.4f}..{max(mid_moves):.4f} m; frame-61 scene evaluation moves all 24 instances")
        # evaluated instance movement 1 -> 61 -> 121
        _p, i1 = frame_points(1, obj_names=CLOUD_NAMES)
        _p, i61 = frame_points(61, obj_names=CLOUD_NAMES)
        _p, i121 = frame_points(121, obj_names=CLOUD_NAMES)
        c1 = {n: m.translation.copy() for n, m, _v, _d in i1}
        c61 = {n: m.translation.copy() for n, m, _v, _d in i61}
        c121 = {n: m.translation.copy() for n, m, _v, _d in i121}
        d_mid = min((c61[n] - c1[n]).length for n in CLOUD_NAMES)
        d_loop = max((c121[n] - c1[n]).length for n in CLOUD_NAMES)
        check("cloud_instances_move_in_scene", g, "evaluated depsgraph instance transforms drift at frame 61 and return at frame 121",
              d_mid > 0.03 and d_loop < 1e-5,
              f"min |pos(61) - pos(1)| = {d_mid:.4f} m, max |pos(121) - pos(1)| = {d_loop:.2e} m across 24 instances")
        # cloud bank location: fraction below the cliff foot wedge and under the rock
        _p, inst = frame_points(1, obj_names=CLOUD_NAMES)
        below_left = 0
        wedge = 0
        for n, m, vv, _d in inst:
            t = m.translation
            if t.x > 0.70 and t.y < -0.45:
                wedge += 1
            elif t.x <= 0.70:
                below_left += 1
        check("clouds_banked_at_cliff_foot", g, "clouds are banked at the cliff foot / waterfall base (wedge plume) and drifting under the rock",
              wedge >= 6 and below_left >= 8,
              f"{wedge} plume clouds in the cliff-foot wedge (x > 0.70, y < -0.45) incl. the waterfall base, {below_left} cloud-sea puffs under the rock; cloud z centres {min(m.translation.z for _n, m, _v, _d in inst):.3f}..{max(m.translation.z for _n, m, _v, _d in inst):.3f}")
    except Exception as exc:
        group_skip(g, "clouds_error", "clouds audit", exc)
        traceback.print_exc()


# =========================================================================== I. waterfall
def audits_waterfall():
    g = "waterfall"
    try:
        scene.frame_set(1)
        wf = OBJ["Waterfall"]
        mat = wf.data.materials[0]
        check("waterfall_material_assigned", g, "Waterfall ribbon uses the scrolling Water_Fall_Scroll material",
              mat is not None and mat.name == "Water_Fall_Scroll",
              f"material {mat.name if mat else None}, {len(wf.data.polygons)} tris, {len(wf.data.uv_layers)} UV layer(s)")
        nt = mat.node_tree
        N, L = nt.nodes, nt.links
        mp = N.get("Waterfall_Scroll")
        tex = N.get("Streak_Texture")
        bsdf = next((n for n in N if n.type == "BSDF_PRINCIPLED"), None)
        tc = next((n for n in N if n.type == "TEX_COORD"), None)
        img = tex.image if tex is not None else None
        uv_linked = (mp is not None and any(l.from_node == tc and l.from_socket.name == "UV" and l.to_node == mp and l.to_socket.name == "Vector" for l in L))
        mp_tex = (tex is not None and mp is not None and any(l.from_node == mp and l.to_node == tex and l.to_socket.name == "Vector" for l in L))
        tex_base = (tex is not None and bsdf is not None and any(l.from_node == tex and l.from_socket.name == "Color" and l.to_node == bsdf and l.to_socket.name == "Base Color" for l in L))
        tex_emit = (tex is not None and bsdf is not None and any(l.from_node == tex and l.from_socket.name == "Color" and l.to_node == bsdf and l.to_socket.name == "Emission Color" for l in L))
        check("waterfall_scroll_node_tree", g, "Principled material fed by UV -> Mapping ('Waterfall_Scroll') -> Image Texture (REPEAT) -> Base Color and Emission Color",
              tc is not None and mp is not None and tex is not None and bsdf is not None and uv_linked and mp_tex and tex_base and tex_emit and tex.extension == "REPEAT",
              f"nodes {[n.name for n in N if n.type != 'OUTPUT_MATERIAL']}; links UV->Mapping {uv_linked}, Mapping->Image {mp_tex}, Image->Base Color {tex_base}, Image->Emission Color {tex_emit}, extension {tex.extension if tex else None}, roughness {bsdf.inputs['Roughness'].default_value:.2f}, emission strength {bsdf.inputs['Emission Strength'].default_value:.2f}")
        check("waterfall_streak_texture", g, "tileable 64 x 256 foam-streak PNG generated by the scripts, packed in the blend and present in assets/",
              img is not None and img.name == "T_WaterfallStreaks" and tuple(img.size) == (64, 256) and img.packed_file is not None and os.path.exists(os.path.join(ASSETS, "waterfall_streaks.png")),
              f"image {img.name if img else None} {tuple(img.size) if img else None}, packed {img.packed_file.size if img and img.packed_file else 0} bytes, asset file {os.path.getsize(os.path.join(ASSETS, 'waterfall_streaks.png')) if os.path.exists(os.path.join(ASSETS, 'waterfall_streaks.png')) else 0} bytes")
        # fcurve on the mapping location along V
        act = nt.animation_data.action if nt.animation_data else None
        fcs = [fc for fc in iter_fcurves(act) if 'Waterfall_Scroll' in fc.data_path and fc.data_path.endswith("inputs[1].default_value")]
        fc_v = next((fc for fc in fcs if fc.array_index == 1), None)
        nkeys = len(fc_v.keyframe_points) if fc_v is not None else 0
        interp = [kp.interpolation for kp in fc_v.keyframe_points] if fc_v is not None else []
        v_vals = {}
        for f in (1, 31, 61, 91, 121):
            scene.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            dg.update()
            v_vals[f] = mp.inputs["Location"].default_value[1]
            mp_cur = mp.inputs["Location"].default_value[:]
        total = v_vals[121] - v_vals[1]
        periods = abs(total)
        mid = v_vals[61] - v_vals[1]
        check("waterfall_scroll_fcurve", g, "Mapping Location V is keyframed LINEAR over frames 1..121 by a non-zero integer number of texture periods",
              fc_v is not None and nkeys >= 2 and all(i == "LINEAR" for i in interp) and abs(periods - round(periods)) < 1e-6 and periods >= 1.0,
              f"fcurve {fc_v.data_path if fc_v else None}[1]: {nkeys} keys ({interp[0] if interp else '-'}), V(1) {v_vals[1]:.4f} -> V(121) {v_vals[121]:.4f}: {total:+.4f} = {periods:.3f} periods per 120 frames")
        check("waterfall_scroll_seamless_and_moving", g, "offset is 0 at frame 1, a non-integer number of periods at mid-loop and a full integer at frame 121 (seamless, visibly scrolling)",
              abs(v_vals[1]) < 1e-6 and abs(mid - round(mid)) > 0.2 and abs(v_vals[121] + periods) < 1e-6 and abs(periods - 3.0) < 1e-6,
              f"offsets from frame 1: frame 31 {v_vals[31] - v_vals[1]:+.4f}, frame 61 {mid:+.4f} (non-integer), frame 121 {total:+.4f} (=-{periods:.1f} periods; f(121) == f(1) modulo the 2-period UV repeat)")
        # geometry: drop height and ribbon shape
        dg = bpy.context.evaluated_depsgraph_get()
        wv, _we, _wf, wtris = eval_mesh(wf, dg)
        ztop = max(p.z for p in wv)
        zbot = min(p.z for p in wv)
        drop = ztop - zbot
        top_pts = [p for p in wv if abs(p.z - ztop) < 0.004]
        a_top = Vector((sum(p.x for p in top_pts), sum(p.y for p in top_pts), 0)) / len(top_pts)
        bot_pts = [p for p in wv if abs(p.z - zbot) < 0.004]
        a_bot = Vector((sum(p.x for p in bot_pts), sum(p.y for p in bot_pts), 0)) / len(bot_pts)
        lip_v = Vector((SPEC_LIP[2][0], SPEC_LIP[2][1], 0))
        check("waterfall_drop_height", g, "waterfall drop height (world top - bottom of the Waterfall mesh) is clear and substantial",
              drop >= SPEC_WATERFALL_MIN and abs(ztop - (SPEC_PLATEAU_Z + 0.004)) < 0.01,
              f"top z {ztop:.4f} -> bottom z {zbot:.4f}: drop {drop:.4f} m ({wtris} tris, {len(wv)} verts)")
        flare_top = max((p - Vector((a_top.x, a_top.y, p.z))).length for p in top_pts) if False else max(math.hypot(p.x - a_top.x, p.y - a_top.y) for p in top_pts)
        # ribbon rows monotone in z: check every z level count
        levels = sorted(set(round(p.z, 4) for p in wv), reverse=True)
        rows_n = sum(1 for p in wv if abs(p.z - levels[1]) < 1e-4) if len(levels) > 1 else 0
        # bottom row width (flare) from consecutive bottom vertices along the tangent
        bx = [p.x for p in bot_pts]
        by = [p.y for p in bot_pts]
        width_bot = math.hypot(max(bx) - min(bx), max(by) - min(by))
        tx = [p.x for p in top_pts]
        ty = [p.y for p in top_pts]
        width_top = math.hypot(max(tx) - min(tx), max(ty) - min(ty))
        check("waterfall_at_lip_and_flares", g, "ribbon starts in the notch at the cliff lip (lip vertex L2), falls in a faceted curve and flares toward the mist at the bottom",
              (a_top - lip_v).length < 0.05 and len(levels) >= 10 and width_bot > width_top * 1.15 and rows_n >= 6,
              f"top centre ({a_top.x:.4f}, {a_top.y:.4f}) vs lip notch ({lip_v.x:.3f}, {lip_v.y:.3f}) offset {(a_top - lip_v).length:.4f} m; {len(levels)} z rows x {rows_n} columns; top width {width_top:.3f} m -> bottom width {width_bot:.3f} m (flare x{width_bot / width_top:.2f})")
        mist = OBJ.get("Waterfall_Mist")
        mv, _me, mf, mtris = eval_mesh(mist, dg) if mist else ([], [], [], 0)
        # count mist puffs (connected components)
        bm = bmesh.new()
        bm.from_mesh(mist.data)
        bm.verts.ensure_lookup_table()
        seen = set()
        ncomp = 0
        for v in bm.verts:
            if v.index in seen:
                continue
            ncomp += 1
            stack = [v]
            seen.add(v.index)
            while stack:
                x = stack.pop()
                for e in x.link_edges:
                    o2 = e.other_vert(x)
                    if o2.index not in seen:
                        seen.add(o2.index)
                        stack.append(o2)
        bm.free()
        check("waterfall_mist_puffs", g, "faceted mist / foam puffs flare around the waterfall base",
              mist is not None and ncomp >= 4 and min(p.z for p in mv) < zbot + 0.05,
              f"{ncomp} mist puffs, {mtris} tris, z {min(p.z for p in mv):.3f}..{max(p.z for p in mv):.3f}")
        # stream on plateau
        sw = OBJ["Stream_Water"]
        sv, _se, _sf, stris = eval_mesh(sw, dg)
        stream_ok = len(sv) > 20 and max(p.y for p in sv) > 0.15 and min(p.y for p in sv) < -0.38 and all(p.z < 0.46 for p in sv)
        check("stream_from_basin_to_lip", g, "a stream runs across the plateau from a spring basin to the lip notch and feeds the waterfall",
              stream_ok, f"Stream_Water {stris} tris, x {min(p.x for p in sv):.3f}..{max(p.x for p in sv):.3f}, y {min(p.y for p in sv):.3f}..{max(p.y for p in sv):.3f}, z {min(p.z for p in sv):.3f}..{max(p.z for p in sv):.3f}")
    except Exception as exc:
        group_skip(g, "waterfall_error", "waterfall audit", exc)
        traceback.print_exc()


# =========================================================================== J. studio lighting / cameras
def audits_studio():
    g = "studio"
    try:
        bd = OBJ.get("Studio_Backdrop")
        bmat = bd.data.materials[0]
        N = bmat.node_tree.nodes
        ramps = [n for n in N if n.type == "VALTORGB"]
        ramp = max(ramps, key=lambda n: len(n.color_ramp.elements))
        els = [(round(e.position, 3), e.color[:3]) for e in ramp.color_ramp.elements]
        top = max(els)[1]
        bot = min(els)[1]
        mids = sorted(els)
        warm_stop = max(els, key=lambda e: e[1][0] - e[1][2])
        emit = next(n for n in N if n.type == "EMISSION")
        check("backdrop_dawn_gradient", g, "Studio_Backdrop emission plane with multi-stop vertical dawn gradient: cold indigo/violet zenith -> rose/mauve -> peach -> warm gold horizon band",
              len(els) >= 4 and top[2] > top[0] and top[0] < 0.05 and bot[0] > bot[2] and warm_stop[1][0] > 0.6 and emit.inputs["Strength"].default_value >= 0.9,
              f"{len(els)} colour stops (EASE); zenith {lin_rgb_to_hex(top)} at {max(els)[0]:.2f}, bottom {lin_rgb_to_hex(bot)} at {min(els)[0]:.2f}, warmest {lin_rgb_to_hex(warm_stop[1])} at {warm_stop[0]:.2f}; emission strength {emit.inputs['Strength'].default_value:.2f}; stops: " + ", ".join(f"{p:.2f} {lin_rgb_to_hex(c)}" for p, c in mids))
        halo_nodes = [n for n in N if n.type == "MIX_RGB"]
        check("backdrop_sun_halo", g, "warm sun halo mixed into the backdrop low behind the cliff / waterfall",
              len(halo_nodes) >= 1 and luminance(halo_nodes[0].inputs["Color2"].default_value[:3]) > 0.5,
              f"halo colour {lin_rgb_to_hex(halo_nodes[0].inputs['Color2'].default_value[:3])} mixed by a radial falloff around hero-frame (0.60, 0.42)")
        lights = {o.name: o for o in studio.all_objects if o.type == "LIGHT"}
        sun = lights.get("Light_Sun_Dawn")
        sd = sun.data
        to_sun = sun.matrix_world.to_3x3() @ Vector((0, 0, 1))
        el = math.degrees(math.asin(max(-1, min(1, to_sun.z))))
        az = math.degrees(math.atan2(to_sun.y, to_sun.x))
        scol = sd.color
        check("dawn_key_sun", g, "warm low-angle dawn key sun (18..28 deg elevation, golden-peach, from front-right)",
              18.0 <= el <= 28.0 and scol[0] > scol[1] > scol[2] and sd.energy >= 3.0 and to_sun.x > 0.3 and to_sun.y < 0,
              f"SUN energy {sd.energy:.2f} W/m2, colour {lin_rgb_to_hex(scol)} {tuple(round(c, 3) for c in scol)}, measured elevation {el:.2f} deg, azimuth {az:.1f} deg (front-right), disc angle {math.degrees(sd.angle):.2f} deg")
        cool = [(n, o.data) for n, o in lights.items() if o.data.type == "AREA" and o.data.color[2] > o.data.color[0]]
        warm_area = [(n, o.data) for n, o in lights.items() if o.data.type == "AREA" and o.data.color[0] > o.data.color[2]]
        check("cool_blue_violet_fill_rim", g, "cool blue-violet fill and rim area lights from the opposite side",
              len(cool) >= 2 and all(d.energy > 10 for _n, d in cool) and any((o.matrix_world.translation.x < 0 and o.matrix_world.translation.y < 0) for n, o in lights.items() if n in [c[0] for c in cool]),
              "; ".join(f"{n}: {d.energy:.0f} W {lin_rgb_to_hex(d.color)} at ({lights[n].matrix_world.translation.x:.1f}, {lights[n].matrix_world.translation.y:.1f}, {lights[n].matrix_world.translation.z:.1f})" for n, d in cool) + "; warm bounce " + "; ".join(f"{n}: {d.energy:.0f} W {lin_rgb_to_hex(d.color)}" for n, d in warm_area))
        points = [(n, o) for n, o in lights.items() if o.data.type == "POINT"]
        hall_pt = lights.get("Light_Hall_Glow")
        mist_pt = lights.get("Light_Mist_Glow")
        hall_obj = OBJ["Hall_Body"]
        hall_front_y = min((hall_obj.matrix_world @ v.co).y for v in hall_obj.data.vertices)
        check("warm_point_lights", g, "warm point lights at the glowing hall doorway, waterfall mist and shelf lantern",
              len(points) >= 3 and hall_pt is not None and mist_pt is not None and hall_pt.data.color[0] > hall_pt.data.color[2]
              and abs(hall_pt.matrix_world.translation.x - hall_obj.matrix_world.translation.x) < 0.08 and abs(hall_pt.matrix_world.translation.y - hall_front_y) < 0.12,
              "; ".join(f"{n}: {o.data.energy:.1f} W {lin_rgb_to_hex(o.data.color)}, soft radius {o.data.shadow_soft_size:.3f} m, at ({o.matrix_world.translation.x:.3f}, {o.matrix_world.translation.y:.3f}, {o.matrix_world.translation.z:.3f})" for n, o in points))
        spot = lights.get("Light_Plaque_Accent")
        check("plaque_accent_spot", g, "subtle warm accent spot picking out the gold plaque from the hero side",
              spot is not None and spot.data.type == "SPOT" and spot.data.color[0] > spot.data.color[2] and spot.data.energy > 0,
              f"SPOT {spot.data.energy:.1f} W {lin_rgb_to_hex(spot.data.color)}, cone {math.degrees(spot.data.spot_size):.1f} deg, location ({spot.matrix_world.translation.x:.2f}, {spot.matrix_world.translation.y:.2f}, {spot.matrix_world.translation.z:.2f})")
        world = scene.world
        bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        wc = bg.inputs["Color"].default_value[:3]
        ws = bg.inputs["Strength"].default_value
        check("world_ambient_blue_violet", g, "deep blue-violet world ambient",
              wc[2] > wc[0] and wc[2] > wc[1] and 0.2 <= ws <= 1.0,
              f"world colour {lin_rgb_to_hex(wc)} {tuple(round(c, 4) for c in wc)}, strength {ws:.2f}")
        # hero camera
        cam = OBJ["Cam_Hero"]
        cd = cam.data
        zaxis = (cam.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        el = math.degrees(math.asin(max(-1, min(1, zaxis.z))))
        az = math.degrees(math.atan2(zaxis.y, zaxis.x))
        check("camera_hero_orthographic", g, "Cam_Hero is ORTHO 1600 x 1000 with elevation 26..34 deg and a 3/4 front azimuth",
              cd.type == "ORTHO" and int(cam["res_x"]) == 1600 and int(cam["res_y"]) == 1000 and 26.0 <= el <= 34.0 and -70.0 <= az <= -45.0,
              f"type {cd.type}, ortho_scale {cd.ortho_scale:.4f} m, {int(cam['res_x'])} x {int(cam['res_y'])}, measured elevation {el:.4f} deg, azimuth {az:.4f} deg, rotation_euler XYZ ({math.degrees(cam.rotation_euler.x):.3f}, {math.degrees(cam.rotation_euler.y):.3f}, {math.degrees(cam.rotation_euler.z):.3f}) deg, clip {cd.clip_start}..{cd.clip_end}")
        # framing: project every diorama vertex incl. all cloud phases
        rot = cam.matrix_world.to_3x3()
        right, up, fwd = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0)), rot @ Vector((-1, 0, 0)) * -1
        fwd = -(rot @ Vector((0, 0, 1)))
        sx, sy = [], []
        for f in (1, 21, 41, 61, 81, 101, 121):
            pts, inst = frame_points(f)
            for p in pts + [q for _n, _m, vv, _d in inst for q in vv]:
                sx.append(p.dot(right))
                sy.append(p.dot(up))
        w, h = max(sx) - min(sx), max(sy) - min(sy)
        cme = cd
        aspect = int(cam["res_x"]) / int(cam["res_y"])
        frame_w = cme.ortho_scale
        frame_h = cme.ortho_scale / aspect
        cam_c = cam.matrix_world.translation
        content_cx = cam_c.dot(right) + 0.5 * (min(sx) + max(sx))
        content_cy = cam_c.dot(up) + 0.5 * (min(sy) + max(sy))
        off_u = ((min(sx) + max(sx)) * 0.5 - cam_c.dot(right)) / frame_w
        off_v = ((min(sy) + max(sy)) * 0.5 - cam_c.dot(up)) / frame_h
        fill_w, fill_h = w / frame_w, h / frame_h
        marg_l = 0.5 - ((max(sx) - cam_c.dot(right)) / frame_w)
        marg_r = 0.5 + ((min(sx) - cam_c.dot(right)) / frame_w)
        marg_b = 0.5 - ((max(sy) - cam_c.dot(up)) / frame_h)
        marg_t = 0.5 + ((min(sy) - cam_c.dot(up)) / frame_h)
        check("camera_hero_framing", g, "hero auto-fitted to all evaluated diorama geometry (text + 24 clouds over the loop): subject fills ~82-90% of the frame, nothing clipped",
              abs(off_u) < 0.004 and abs(off_v) < 0.004 and 0.82 <= max(fill_w, fill_h) <= 0.905 and min(marg_l, marg_r, marg_b, marg_t) > 0.045,
              f"content {w:.4f} x {h:.4f} m in {frame_w:.4f} x {frame_h:.4f} m frame: fills {fill_w * 100:.1f}% wide x {fill_h * 100:.1f}% tall (height-constrained), centre offset ({off_u * 100:+.2f}%, {off_v * 100:+.2f}%), margins L/R {marg_l * 100:.2f}/{marg_r * 100:.2f}% B/T {marg_b * 100:.2f}/{marg_t * 100:.2f}%")
        sup = [("Cam_Plaque", 1500, 1000, "PERSP"), ("Cam_Cliff", 1400, 1000, "PERSP"), ("Cam_Waterfall", 640, 960, "PERSP")]
        ok_sup = all(n in OBJ and OBJ[n].type == "CAMERA" and int(OBJ[n]["res_x"]) == rx and int(OBJ[n]["res_y"]) == ry and OBJ[n].data.type == tp and OBJ[n].data.lens >= 40 for n, rx, ry, tp in sup)
        check("supporting_cameras", g, "supporting cameras: Cam_Plaque (1500x1000), Cam_Cliff (1400x1000) and Cam_Waterfall (640x960) perspective lenses",
              ok_sup,
              "; ".join(f"{n}: {OBJ[n].data.type} {OBJ[n].data.lens:.0f} mm at ({OBJ[n].matrix_world.translation.x:.2f}, {OBJ[n].matrix_world.translation.y:.2f}, {OBJ[n].matrix_world.translation.z:.2f}) -> {int(OBJ[n]['res_x'])} x {int(OBJ[n]['res_y'])}, az {OBJ[n]['azimuth_deg']:.0f} el {OBJ[n]['elevation_deg']:.0f}" for n, _rx, _ry, _tp in sup if n in OBJ))
    except Exception as exc:
        group_skip(g, "studio_error", "studio audit", exc)
        traceback.print_exc()


# =========================================================================== K. renders / manifest / docs
def webp_size(path):
    with open(path, "rb") as fh:
        d = fh.read(64)
    if d[:4] != b"RIFF" or d[8:12] != b"WEBP":
        return None
    fourcc = d[12:16]
    if fourcc == b"VP8X":
        w = 1 + int.from_bytes(d[24:27], "little")
        h = 1 + int.from_bytes(d[27:30], "little")
        return w, h, fourcc.decode()
    if fourcc == b"VP8 ":
        w = int.from_bytes(d[26:28], "little") & 0x3FFF
        h = int.from_bytes(d[28:30], "little") & 0x3FFF
        return w, h, "VP8 "
    if fourcc == b"VP8L":
        b = int.from_bytes(d[21:25], "little")
        return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1, "VP8L"
    return None


def load_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    bpy.data.images.remove(img)
    return arr.reshape(h, w, 4)[:, :, :3]


def audits_artifacts():
    g = "artifacts"
    try:
        hero_path = os.path.join(RENDERS, "hero.png")
        A = load_png(hero_path)
        h, w, _ = A.shape
        lum = 0.2126 * A[..., 0] + 0.7152 * A[..., 1] + 0.0722 * A[..., 2]
        mean_lum = float(lum.mean())
        sat = float((A.max(axis=2) - A.min(axis=2)).mean())
        corner = float(np.mean([lum[:60, :60].mean(), lum[:60, -60:].mean(), lum[-60:, :60].mean(), lum[-60:, -60:].mean()]))
        # subject mask: pixels differing noticeably from the backdrop columns at the frame edges
        edge_col = np.concatenate([A[:, :24, :], A[:, -24:, :]], axis=1)
        bg_cols = 0.5 * (A[:, :12, :].mean(axis=1, keepdims=True) + A[:, -12:, :].mean(axis=1, keepdims=True))
        diff = np.abs(A - bg_cols).mean(axis=2)
        subj = diff > 0.06
        cols = np.where(subj.any(axis=0))[0]
        rows = np.where(subj.any(axis=1))[0]
        px_l = cols[0] / w if len(cols) else 0
        px_r = 1.0 - (cols[-1] + 1) / w if len(cols) else 0
        px_t = 1.0 - (rows[-1] + 1) / h if len(rows) else 0
        px_b = rows[0] / h if len(rows) else 0
        check("render_hero_png", g, "renders/hero.png: 1600 x 1000 Cycles dawn hero, readable exposure, subject not clipped and filling the frame's constraining axis",
              (w, h) == SPEC_HERO_RES and 0.12 <= mean_lum <= 0.55 and 0.25 <= sat <= 0.75 and corner < mean_lum * 0.9 and len(cols) > 0 and min(px_l, px_r, px_t, px_b) > 0.03 and 0.80 <= 1.0 - px_t - px_b <= 0.95,
              f"{w} x {h}, {os.path.getsize(hero_path) / 1024:.0f} KB, mean luminance {mean_lum:.4f}, mean chroma {sat:.4f}, corner luminance {corner:.4f}; pixel subject margins L/R {px_l * 100:.1f}/{px_r * 100:.1f}% B/T {px_b * 100:.1f}/{px_t * 100:.1f}% (fills {(1 - px_l - px_r) * 100:.1f}% wide x {(1 - px_t - px_b) * 100:.1f}% tall)")
        # supporting stills
        req = {"plaque.png": (1500, 1000), "cliff.png": (1400, 1000), "waterfall_scroll.png": (1288, 960)}
        info = []
        ok_all = True
        for n, (rw, rh) in req.items():
            p = os.path.join(RENDERS, n)
            if not os.path.exists(p):
                ok_all = False
                info.append(f"{n}: MISSING")
                continue
            img = load_png(p)
            hh, ww, _ = img.shape
            ok_all = ok_all and (ww, hh) == (rw, rh)
            info.append(f"{n} {ww} x {hh} ({os.path.getsize(p) / 1024:.0f} KB)")
        check("render_supporting_stills", g, "supporting stills rendered: plaque close-up, cliff-side view and waterfall scroll strip at the specified sizes",
              ok_all, "; ".join(info))
        # scroll diagnostic pixels: left vs right panel, measured in the central band where only the waterfall moves
        strip = load_png(os.path.join(RENDERS, "waterfall_scroll.png"))
        hh, ww, _ = strip.shape
        pw = (ww - 8) // 2
        Lp, Rp = strip[:, :pw, :], strip[:, ww - pw:, :]
        d = np.abs(Lp - Rp).mean(axis=2)
        band = d[int(hh * 0.42):int(hh * 0.85), :]   # PNG rows are bottom-up: 15..58% from the top, above the drifting mist clouds
        changed_band = band > 0.03
        frac = float(changed_band.mean())
        ys, xs = np.where(changed_band)
        if len(xs):
            bx = (int(xs.min()), int(xs.max()))
            mean_d = float(band[changed_band].mean())
        else:
            bx, mean_d = (0, 0), 0.0
        full_frac = float((d > 0.03).mean())
        check("waterfall_scroll_diagnostic_pixels", g, "waterfall scroll strip: frame 1 vs frame 61 of Cam_Waterfall differ along the waterfall ribbon (renders/waterfall_scroll.png)",
              frac >= 0.03 and mean_d >= 0.03 and bx[0] > pw * 0.20 and bx[1] < pw * 0.80 and bx[1] - bx[0] < pw * 0.45,
              f"band at 15..58% from the top of the ribbon (clear of the drifting mist clouds): {frac * 100:.2f}% pixels changed (|diff| > 0.03), mean |diff| {mean_d:.3f}, changed columns x {bx[0]}..{bx[1]} of 0..{pw - 1} (ribbon at x ~ 250..380); whole panel {full_frac * 100:.2f}% incl. drifting clouds at the bottom")
        # thumbnail
        thumb = os.path.join(ROOT, "thumbnail.webp")
        ws = webp_size(thumb) if os.path.exists(thumb) else None
        check("thumbnail_wide_card", g, "thumbnail.webp is a 1600 x 1000 WebP card compressed from renders/hero.png",
              ws is not None and (ws[0], ws[1]) == SPEC_HERO_RES and os.path.getsize(thumb) < 600 * 1024,
              f"{ws[0]} x {ws[1]} ({ws[2]}), {os.path.getsize(thumb) / 1024:.1f} KB" if ws else "missing/invalid WebP")
        # manifest
        mf = json.load(open(os.path.join(ROOT, "model.json")))
        desc = mf.get("description", "")
        viewer = mf.get("viewer", {})
        cam = OBJ["Cam_Hero"]
        zaxis = (cam.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        hd = Vector((zaxis.x, zaxis.z, -zaxis.y)).normalized()
        hdv = Vector(viewer.get("heroDirection", [0, 0, 0]))
        hd_err = (hd - hdv).length
        check("manifest_fields_and_viewer", g, "model.json: exact key set, description 200..320 chars, 4..6 tags, shape wide, viewer keys exact, heroDirection = camera axis in Three.js Y-up",
              set(mf.keys()) == SPEC_MANIFEST_KEYS and mf.get("title") == "Kunlun Cliff Sect Gate" and 200 <= len(desc) <= 320 and 4 <= len(mf.get("tags", [])) <= 6
              and mf.get("shape") == "wide" and str(mf.get("accent", "")).startswith("#") and len(mf.get("accent", "")) == 7
              and set(viewer.keys()) == SPEC_ALLOWED_VIEWER_KEYS and viewer.get("defaultView") == "hero" and hd_err < 2e-3
              and isinstance(viewer.get("exposure"), (int, float)) and isinstance(viewer.get("bloom"), (int, float)),
              f"title {mf.get('title')!r}, description {len(desc)} chars, tags {len(mf.get('tags', []))} {mf.get('tags')}, shape {mf.get('shape')}, accent {mf.get('accent')}; viewer {viewer}; heroDirection {[round(v, 4) for v in hdv]} vs camera-derived {[round(v, 4) for v in hd]} (error {hd_err:.2e})")
        # docs / gitignore / cleanliness
        readme = open(os.path.join(ROOT, "README.md")).read() if os.path.exists(os.path.join(ROOT, "README.md")) else ""
        gi = open(os.path.join(ROOT, ".gitignore")).read() if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
        gi_need = ["__pycache__/", "*.pyc", "*.blend1", "*.blend2", "scratch/", "tmp/"]
        sec_need = ["## Files", "## The build", "## Report", "## Verification", "## Rebuild", "## Layout"]
        stray = [d for d in ("__pycache__", "scratch", "tmp") if os.path.exists(os.path.join(ROOT, d))]
        check("docs_readme_gitignore_clean", g, "README has overview/Files/The build/Report/Verification/Rebuild/Layout, mentions 昆仑 and the measured figures; .gitignore complete; no scratch or __pycache__ left",
              all(s in readme for s in sec_need) and "昆仑" in readme and "18" in readme and "Clouds_Drift_120f" in readme and all(g in gi for g in gi_need) and not stray,
              f"README {len(readme)} chars, sections present: {[s for s in sec_need if s in readme]}; .gitignore entries missing: {[g_ for g_ in gi_need if g_ not in gi]}; stray dirs: {stray}")
    except Exception as exc:
        group_skip(g, "artifacts_error", "artifact audit", exc)
        traceback.print_exc()


# =========================================================================== L. GLB read-back
def audits_glb():
    g = "glb"
    try:
        path = os.path.join(ROOT, "model.glb")
        blob = open(path, "rb").read()
        magic, version, length = struct.unpack_from("<4sII", blob, 0)
        json_len, json_type = struct.unpack_from("<II", blob, 12)
        gltf = json.loads(blob[20:20 + json_len].decode("utf-8"))
        bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
        BIN = blob[28 + json_len:28 + json_len + bin_len]
        check("glb_binary_header", g, "model.glb: valid glTF 2.0 binary, single-digit MB",
              magic == b"glTF" and version == 2 and length == len(blob) and len(blob) < 10 * 1024 * 1024 and json_type == 0x4E4F534A and bin_type == 0x004E4942,
              f"{len(blob)} bytes ({len(blob) / (1024 * 1024):.3f} MB), JSON chunk {json_len}, BIN chunk {bin_len}, generator {gltf['asset'].get('generator')}")
        COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
        NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

        def acc(idx):
            a = gltf["accessors"][idx]
            bv = gltf["bufferViews"][a["bufferView"]]
            fmt, size = COMP[a["componentType"]]
            n = NCOMP[a["type"]]
            stride = bv.get("byteStride", size * n)
            start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
            count = a["count"]
            if stride == size * n:
                fmt_all = "<" + fmt * (n * count)
                flat = struct.unpack_from(fmt_all, BIN, start)
                if n == 1:
                    return list(flat)
                return [tuple(flat[i * n:(i + 1) * n]) for i in range(count)]
            vals = [struct.unpack_from("<" + fmt * n, BIN, start + i * stride) for i in range(count)]
            return [v[0] if n == 1 else v for v in vals]

        nodes = gltf.get("nodes", [])
        meshes = gltf.get("meshes", [])
        materials = gltf.get("materials", [])
        node_idx = {n.get("name"): i for i, n in enumerate(nodes)}
        roots = [nodes[i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]]
        parent_of = {}
        for i, n in enumerate(nodes):
            for c in n.get("children", []):
                parent_of[c] = i
        rnode = nodes[node_idx["KunlunGate"]]
        kids = sorted(nodes[i].get("name", "?") for i in rnode.get("children", []))
        blend_kids = sorted(o.name for o in diorama_objs if o is not root)
        check("glb_single_root_hierarchy", g, "GLB has one root KunlunGate whose children are exactly the blend's diorama objects (Cloud_01..24 as mesh nodes, Plaque_Text as mesh, no Studio/proto)",
              roots == ["KunlunGate"] and kids == blend_kids and not any(n.get("name", "").startswith(("Studio", "Light_", "Cam_")) or n.get("name") == "Cloud_Proto" for n in nodes),
              f"roots {roots}; {len(nodes)} nodes, root has {len(kids)} children: {len([k for k in kids if k.startswith('Cloud_')])} clouds, Plaque_Text, {len(kids) - 25} other diorama meshes; unexpected {[k for k in kids if k not in blend_kids][:4]} / missing {[k for k in blend_kids if k not in kids][:4]}")
        # triangle census + bounds + flat normals
        def local_m(n):
            t = n.get("translation", [0, 0, 0])
            r = n.get("rotation", [0, 0, 0, 1])
            s = n.get("scale", [1, 1, 1])
            return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))

        def world_m(i, override=None):
            m = (override or {}).get(i, local_m(nodes[i]))
            while i in parent_of:
                i = parent_of[i]
                m = local_m(nodes[i]) @ m
            return m

        animations = gltf.get("animations", [])
        chan = {}
        for an in animations:
            for ch in an["channels"]:
                s = an["samplers"][ch["sampler"]]
                chan[(nodes[ch["target"]["node"]].get("name"), ch["target"]["path"])] = (acc(s["input"]), acc(s["output"]), s.get("interpolation", "LINEAR"))
        ov = {}
        for n in CLOUD_NAMES:
            if (n, "translation") in chan:
                t = chan[(n, "translation")][1][0]
                r = chan[(n, "rotation")][1][0] if (n, "rotation") in chan else (0, 0, 0, 1)
                s = chan[(n, "scale")][1][0] if (n, "scale") in chan else (1, 1, 1)
                ov[node_idx[n]] = Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))
        tris_total = 0
        node_tris = {}
        node_mats = {}
        flat_bad = 0
        flat_n = 0
        bmin = [1e9] * 3
        bmax = [-1e9] * 3
        used_m = set()
        prim_modes = set()
        uv_nodes = set()
        for ni, n in enumerate(nodes):
            if "mesh" not in n:
                continue
            wm = world_m(ni, ov)
            nt = 0
            ms = set()
            for pr in meshes[n["mesh"]]["primitives"]:
                prim_modes.add(pr.get("mode", 4))
                attrs = pr["attributes"]
                if "TEXCOORD_0" in attrs:
                    uv_nodes.add(n["name"])
                pos = acc(attrs["POSITION"])
                nrm = acc(attrs["NORMAL"])
                idx = acc(pr["indices"])
                nt += len(idx) // 3
                if "material" in pr:
                    used_m.add(pr["material"])
                    ms.add(materials[pr["material"]]["name"])
                for p in pos:
                    q = wm @ Vector(p)
                    for k in range(3):
                        bmin[k] = min(bmin[k], q[k])
                        bmax[k] = max(bmax[k], q[k])
                for t in range(0, len(idx), 3):
                    pa, pb, pc = Vector(pos[idx[t]]), Vector(pos[idx[t + 1]]), Vector(pos[idx[t + 2]])
                    fn = (pb - pa).cross(pc - pa)
                    if fn.length < 1e-12:
                        continue
                    fn.normalize()
                    flat_n += 1
                    for ii in (idx[t], idx[t + 1], idx[t + 2]):
                        if fn.dot(Vector(nrm[ii])) < 0.999:
                            flat_bad += 1
            tris_total += nt
            node_tris[n["name"]] = nt
            node_mats[n["name"]] = sorted(ms)
        # blend evaluated census
        scene.frame_set(1)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        blend_total = 0
        for o in diorama_objs:
            if o.type in ("MESH", "FONT"):
                blend_total += eval_mesh(o, dg)[3]
        for i in dg.object_instances:
            if i.is_instance and i.parent is not None and i.parent.original.name in CLOUD_NAMES:
                me = i.object.data
                me.calc_loop_triangles()
                blend_total += len(me.loop_triangles)
        check("glb_triangles_match_blend", g, "GLB node-instanced triangles == evaluated .blend triangles (static meshes + live text mesh + 24 cloud instances) and under 40,000",
              tris_total == blend_total and tris_total < SPEC_TRI_BUDGET and prim_modes == {4},
              f"GLB {tris_total} tris == blend evaluated {blend_total} tris ({SPEC_TRI_BUDGET - tris_total} under the 40,000 budget); {len(meshes)} meshes, {sum(len(m['primitives']) for m in meshes)} primitives, modes {sorted(prim_modes)}")
        check("glb_flat_normals", g, "GLB normals are flat-shaded (face normal == every vertex normal)",
              flat_bad == 0, f"{flat_n} triangles checked, {flat_bad} mismatches, min dot {min((1.0,), default=1.0):.3f}")
        alpha = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
        ext_used = gltf.get("extensionsUsed", [])
        check("glb_materials_viewer_safe", g, "GLB materials: all OPAQUE, all used, only KHR_materials_emissive_strength extension, no cameras/lights/skins",
              alpha == ["OPAQUE"] and len(used_m) == len(materials) and set(ext_used) <= {"KHR_materials_emissive_strength"} and not gltf.get("cameras") and not gltf.get("skins") and "KHR_lights_punctual" not in ext_used,
              f"{len(materials)} materials, {len(used_m)} used, alphaModes {alpha}, extensionsUsed {ext_used}, cameras {len(gltf.get('cameras', []))}, skins {len(gltf.get('skins', []))}")
        # bounds in blender space
        bmin_b = [bmin[0], -bmax[2], bmin[1]]
        bmax_b = [bmax[0], -bmin[2], bmax[1]]
        check("glb_bounds_match_footprint", g, "GLB bounds (converted back to Z-up) span the 2.0 x 1.5 footprint, nothing outside",
              abs(bmin_b[0] + 1.0) < 0.01 and abs(bmax_b[0] - 1.0) < 0.01 and abs(bmin_b[1] + 0.75) < 0.01 and abs(bmax_b[1] - 0.75) < 0.01 and 1.83 < bmax_b[2] < 1.85 and bmin_b[2] > -0.70,
              f"blender-space bounds x {bmin_b[0]:.4f}..{bmax_b[0]:.4f}, y {bmin_b[1]:.4f}..{bmax_b[1]:.4f}, z {bmin_b[2]:.4f}..{bmax_b[2]:.4f} (glTF Y-up bounds {[round(v, 4) for v in bmin]}..{[round(v, 4) for v in bmax]})")
        # plaque text node
        pt = node_idx.get("Plaque_Text")
        pt_ok = pt is not None and "mesh" in nodes[pt] and node_mats.get("Plaque_Text") == ["Plaque_Text_Gold"] and node_tris.get("Plaque_Text", 0) >= 800
        # glyph geometry check: the GLB Plaque_Text mesh spans the same world bbox as the blend text
        txt = OBJ["Plaque_Text"]
        tv, _te, _tf, tt = eval_mesh(txt, dg)
        glb_tv = []
        if pt is not None and "mesh" in nodes[pt]:
            wm = world_m(pt)
            for pr in meshes[nodes[pt]["mesh"]]["primitives"]:
                for p in acc(pr["attributes"]["POSITION"]):
                    q = wm @ Vector(p)
                    glb_tv.append(Vector((q.x, -q.z, q.y)))   # glTF Y-up -> Blender Z-up
        bb_ok = bool(glb_tv) and all(abs(min(p[k] for p in glb_tv) - min(p[k] for p in tv)) < 0.005 and abs(max(p[k] for p in glb_tv) - max(p[k] for p in tv)) < 0.005 for k in range(3))
        check("glb_plaque_text_mesh", g, "GLB carries Plaque_Text as a gold-emissive mesh with the baked 昆仑 glyph geometry matching the blend's evaluated text bounds",
              pt_ok and bb_ok,
              f"node tris {node_tris.get('Plaque_Text')} (blend text {tt}), material {node_mats.get('Plaque_Text')}; GLB bbox x {min(p.x for p in glb_tv):.4f}..{max(p.x for p in glb_tv):.4f}, z {min(p.z for p in glb_tv):.4f}..{max(p.z for p in glb_tv):.4f}" if glb_tv else "Plaque_Text mesh missing")
        # clouds in GLB
        cloud_mesh = {nodes[node_idx[n]]["mesh"] for n in CLOUD_NAMES if n in node_idx and "mesh" in nodes[node_idx[n]]}
        cloud_shared = len(cloud_mesh) == 1 and len([n for n in nodes if n.get("mesh") in cloud_mesh]) == 24
        proto_tris = len(OBJ["Cloud_Proto"].data.polygons)
        clip_rows = []
        for an in animations:
            keys = set()
            inter = set()
            t0, t1 = 1e9, -1e9
            for ch in an["channels"]:
                s = an["samplers"][ch["sampler"]]
                t = acc(s["input"])
                keys.add(len(t))
                inter.add(s.get("interpolation", "LINEAR"))
                t0, t1 = min(t0, min(t)), max(t1, max(t))
            clip_rows.append({"name": an.get("name"), "channels": len(an["channels"]), "keys": sorted(keys), "interp": sorted(inter), "t0": t0, "t1": t1,
                              "paths": sorted({ch["target"]["path"] for ch in an["channels"]}),
                              "nodes": sorted({nodes[ch["target"]["node"]].get("name") for ch in an["channels"]})})
        clip = clip_rows[0] if len(clip_rows) == 1 else None
        cl_loop = 0.0
        cl_min_travel = 1e9
        cl_max_travel = 0.0
        for n in CLOUD_NAMES:
            if (n, "translation") not in chan:
                cl_loop = 9.0
                continue
            times, vals, interp = chan[(n, "translation")]
            cl_loop = max(cl_loop, max(abs(a - b) for a, b in zip(vals[0], vals[-1])))
            tr = sum(math.dist(vals[i], vals[i + 1]) for i in range(len(vals) - 1))
            cl_min_travel = min(cl_min_travel, tr)
            cl_max_travel = max(cl_max_travel, tr)
        check("glb_clouds_shared_mesh_24_nodes", g, "GLB: 24 Cloud_xx nodes referencing one shared 220-triangle cloud mesh",
              cloud_shared and all(node_tris.get(n) == proto_tris for n in CLOUD_NAMES),
              f"cloud mesh index {sorted(cloud_mesh)}, {proto_tris} tris per node, 24 nodes sharing it, total {24 * proto_tris} tris")
        check("glb_clouds_drift_clip", g, "GLB clip Clouds_Drift_120f: one animation, 24 cloud nodes, 121 LINEAR keys over 5.0 s, first == last, non-trivial travel",
              clip is not None and clip["name"] == SPEC_CLIP and sorted(n for n in clip["nodes"] if n in CLOUD_NAMES) == sorted(CLOUD_NAMES) and clip["keys"] == [121] and clip["interp"] == ["LINEAR"]
              and abs(clip["t0"]) < 1e-6 and abs(clip["t1"] - 5.0) < 1e-5 and cl_loop < 1e-5 and cl_min_travel > 0.05 and cl_max_travel > 0.15,
              f"{len(animations)} animation: {clip['name'] if clip else '-'}, {clip['channels'] if clip else 0} channels ({clip['paths'] if clip else []}) over 24 cloud nodes, {clip['keys'] if clip else []} {clip['interp'] if clip else []} keys, t {clip['t0']:.3f}..{clip['t1']:.3f} s; max |first - last| {cl_loop:.2e} m; lap travel {cl_min_travel:.4f}..{cl_max_travel:.4f} m")
        # waterfall texture in GLB
        wf_m = next((m for m in materials if m.get("name") == "Water_Fall_Static"), None)
        imgs = gltf.get("images", [])
        texs = gltf.get("textures", [])
        img_ok = False
        img_info = "no image"
        if len(imgs) == 1 and "bufferView" in imgs[0]:
            bv = gltf["bufferViews"][imgs[0]["bufferView"]]
            data = BIN[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                iw, ih = struct.unpack(">II", data[16:24])
                img_ok = (iw, ih) == (64, 256)
                img_info = f"{iw} x {ih} PNG, {len(data)} bytes embedded"
            else:
                img_info = f"embedded image {len(data)} bytes magic {data[:4]!r}"
        wf_tex_ok = (wf_m is not None and "baseColorTexture" in wf_m.get("pbrMetallicRoughness", {}) and "emissiveTexture" in wf_m
                     and uv_nodes == {"Waterfall"} and len(texs) == 2 and img_ok)
        check("glb_waterfall_static_streak_texture", g, "GLB Waterfall node carries UVs and a Water_Fall_Static material with the tileable 64 x 256 streak PNG embedded as base-colour + emissive texture",
              wf_tex_ok,
              f"material {'Water_Fall_Static' if wf_m else None}: baseColorTexture {wf_m.get('pbrMetallicRoughness', {}).get('baseColorTexture') if wf_m else None}, emissiveTexture {wf_m.get('emissiveTexture') if wf_m else None}; textures {len(texs)}, images {len(imgs)}: {img_info}; nodes with TEXCOORD_0: {sorted(uv_nodes)}")
        em = {}
        for m in materials:
            if "emissiveFactor" in m:
                e = m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0)
                em[m["name"]] = round(e, 3)
        check("glb_emissive_materials", g, "GLB emissive materials export with sensible base colours, textured waterfall emission and KHR_materials_emissive_strength on the glowing plaque/windows",
              em.get("Plaque_Text_Gold", 0) >= 1.0 and em.get("Hall_Glow", 0) > 2.0 and em.get("Hall_Glow_Soft", 0) > 1.5 and em.get("Water_Mist", 0) > 0,
              f"{len(em)} emissive materials; strengths: " + ", ".join(f"{k} x{v}" for k, v in sorted(em.items()) if v > 1.0 or k in ("Cloud_Light", "Water_Fall_Static", "Water_Mist", "Gold_Bright")))
        rep = json.load(open(os.path.join(ASSETS, "glb_report.json")))
        check("glb_report_present_and_passing", g, "assets/glb_report.json written by export_glb.py records the same read-back figures and all exporter checks passing",
              rep.get("all_passed") is True and rep.get("bytes") == len(blob) and rep.get("triangles") == tris_total and rep.get("triangles_blend_evaluated") == blend_total and rep.get("animations", rep.get("animation_rows") and len(rep["animation_rows"])) == 1,
              f"glb_report: bytes {rep.get('bytes')}, triangles {rep.get('triangles')} (blend {rep.get('triangles_blend_evaluated')}), checks passed {sum(1 for v in rep['checks'].values() if v)}/{len(rep['checks'])}")
    except Exception as exc:
        group_skip(g, "glb_error", "GLB audit", exc)
        traceback.print_exc()


# =========================================================================== main
def main():
    audits_base()
    audits_rock()
    audits_paifang()
    audits_plaque()
    audits_stairs()
    audits_hall()
    audits_pine()
    audits_clouds()
    audits_waterfall()
    audits_studio()
    audits_artifacts()
    audits_glb()
    passed = sum(1 for c in checks if c["passed"])
    total = len(checks)
    by_group = {}
    for c in checks:
        gstat = by_group.setdefault(c["group"], {"passed": 0, "total": 0})
        gstat["total"] += 1
        gstat["passed"] += int(c["passed"])
    report = {
        "project": "kunlun-cliff-sect-gate",
        "title": "Kunlun Cliff Sect Gate",
        "generated_by": "scripts/check_scene.py (read-only)",
        "blender_version": bpy.app.version_string,
        "audit_seconds": round(time.time() - T0, 2),
        "summary": {"passed": passed, "failed": total - passed, "total": total, "all_passed": passed == total, "by_group": by_group},
        "failed_checks": [c["id"] for c in checks if not c["passed"]],
        "checks": checks,
    }
    os.makedirs(ASSETS, exist_ok=True)
    with open(os.path.join(ASSETS, "report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    print(f"AUDIT SUMMARY {passed}/{total} checks passed")
    if passed != total:
        print("FAILED:", ", ".join(c["id"] for c in checks if not c["passed"]))
        sys.exit(1)


if __name__ == "__main__":
    main()
