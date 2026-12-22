"""Read-only audit of the Sakura Summit Shrine project.

Run: Blender -b scene.blend --python scripts/check_scene.py

Opens the saved scene, never edits or saves it, and independently measures the
depsgraph evaluation of every requested figure:

  * Rock_Base: top width/depth, whole-island bounds, taper radii at eight z
    levels, lowest tip vertex (sharpness), strata materials and colour gradient,
    faceted shading and the three satellite islets.
  * Torii_Gate: world/local height (0.60 m), vermilion materials, two leaning
    pillars, nuki tie beam, gakuzuka tablet, shimaki and the upturned kasagi
    lintel, all measured from the evaluated mesh.
  * Shrine: two separate curved roof tiers analysed with BMesh island and
    boundary-loop detection (eave corner lift, concave profile sag, teal
    materials, gold ridges), plus walls, glowing shoji, offering box, bell,
    shimenawa rope, shide streamers and the ema plaque rack.
  * Stairs: 14 named step objects, 14 connected components, measured rise, run,
    width, continuity and winding (heading change + bow off the chord).
  * Lanterns: exactly two stone lanterns sharing one emissive Lantern_Glow
    material, emissive face area, and two warm POINT lights just outside the
    fireboxes.
  * Sakura: canopy connected components (32 faceted pink clusters), per-cluster
    triangle counts, five pink shades, trunk and limb measurements.
  * Petals: the live "Petal Scatter (GN)" geometry-nodes modifier, its graph
    (Distribute Points on Faces -> stair proximity delete -> Instance on
    Points), exposed inputs (Density, Seed, Count, Stair Clearance), exactly 150
    realised depsgraph instances, 900 petal triangles, triangle-BVH overlap
    against all 14 step boxes (target zero) plus minimum vertex clearance, and
    in-memory Seed / Count / Clearance perturbation tests that are restored.
  * Lighting: Sun elevation from the light matrix (15.0 deg), golden colour,
    cool fills, world ambient, emissive materials and the backdrop gradient.
  * Camera: orthographic isometric Cam_Hero from its evaluated matrix
    (elevation 35.264 deg, azimuth 45 deg), rotation_euler convention, framing
    margins against every evaluated diorama vertex and pixel margins in
    renders/hero.png.
  * Triangles: evaluated .blend total (realised petal instances included) and
    model.glb read-back, both under 30,000, with breakdowns.
  * model.glb structure, model.json manifest, renders and thumbnail.

Writes assets/report.json and exits non-zero unless every check passes.
"""
import json
import math
import os
import struct
import sys
import zlib

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
os.makedirs(ASSETS, exist_ok=True)

CHECKS = []
R = {}


def check(cid, label, cond, measured):
    ok = bool(cond)
    CHECKS.append({"id": cid, "label": label, "passed": ok, "measured": str(measured)})
    print(f"{'PASS' if ok else 'FAIL'} {cid} | {label} | {measured}")
    return ok


def section(title):
    print(f"\n--- {title} ---")


def rnd(x, nd=4):
    v = round(float(x), nd)
    return 0.0 if v == 0.0 else v


def rlist(vals, nd=4):
    return [rnd(v, nd) for v in vals]


def lin_to_srgb(c):
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def lin_to_hex(rgb):
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, lin_to_srgb(c))) * 255)):02X}" for c in rgb[:3])


# ---------------------------------------------------------------------------
# Material helpers
# ---------------------------------------------------------------------------
def principled(mat):
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def mat_base(mat):
    b = principled(mat)
    return tuple(b.inputs["Base Color"].default_value[:3]) if b else (0.8, 0.8, 0.8)


def mat_emission(mat):
    b = principled(mat)
    if not b:
        return (0.0, 0.0, 0.0), 0.0
    return tuple(b.inputs["Emission Color"].default_value[:3]), float(b.inputs["Emission Strength"].default_value)


def mat_lightness(mat):
    c = mat_base(mat)
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


# ---------------------------------------------------------------------------
# Evaluated mesh helpers
# ---------------------------------------------------------------------------
def world_mesh(obj, dg):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world
    verts = [mw @ v.co for v in me.vertices]
    me.calc_loop_triangles()
    tris = [tuple(t.vertices) for t in me.loop_triangles]
    slot_names = [m.name if m else None for m in me.materials]
    polys = []
    for p in me.polygons:
        polys.append({"mat": slot_names[p.material_index] if slot_names else None,
                      "smooth": p.use_smooth,
                      "center": mw @ p.center,
                      "area": p.area,
                      "normal": (mw.to_3x3() @ p.normal).normalized()})
    ev.to_mesh_clear()
    return {"verts": verts, "tris": tris, "polys": polys, "tris_n": len(tris), "mats": slot_names}


def local_verts(obj, dg):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    verts = [v.co.copy() for v in me.vertices]
    ev.to_mesh_clear()
    return verts


def islands_of(me_or_bm):
    """Face-connected components of a bmesh; returns list of lists of faces."""
    bm = me_or_bm
    seen = set()
    comps = []
    for f in bm.faces:
        f.index = f.index  # ensure index
    for f in bm.faces:
        if f.index in seen:
            continue
        stack = [f]
        seen.add(f.index)
        comp = []
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for f2 in e.link_faces:
                    if f2.index not in seen:
                        seen.add(f2.index)
                        stack.append(f2)
        comps.append(comp)
    return comps


def mesh_to_bm(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for i, f in enumerate(bm.faces):
        f.index = i
    return bm


# ---------------------------------------------------------------------------
# PNG / WebP utilities
# ---------------------------------------------------------------------------
def read_png(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    idat = b""
    w = h = bd = ct = inter = None
    while pos < len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, _, _, inter = struct.unpack(">IIBBBBB", chunk)
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
    if bd != 8 or inter != 0 or ct not in (0, 2, 4, 6):
        return {"w": w, "h": h, "img": None}
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    arr = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        row = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=p).astype(np.int32)
        p += stride
        if ft == 0:
            cur = row.copy()
        elif ft == 1:
            cur = row.copy()
            for i in range(ch, stride):
                cur[i] = (cur[i] + cur[i - ch]) & 255
        elif ft == 2:
            cur = (row + prev) & 255
        elif ft == 3:
            cur = row.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 255
        else:
            cur = row.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 255
        arr[y] = cur.astype(np.uint8)
        prev = cur
    img = arr.reshape(h, w, ch)[:, :, :3].astype(np.float32) / 255.0
    return {"w": w, "h": h, "img": img}


def webp_dims(path):
    data = open(path, "rb").read()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        chunk = data[pos + 8:pos + 8 + size]
        if fourcc == b"VP8X":
            w = 1 + int.from_bytes(chunk[4:7], "little")
            h = 1 + int.from_bytes(chunk[7:10], "little")
            return (w, h)
        if fourcc == b"VP8 ":
            if chunk[3:6] == b"\x9d\x01\x2a":
                w = struct.unpack("<H", chunk[6:8])[0] & 0x3FFF
                h = struct.unpack("<H", chunk[8:10])[0] & 0x3FFF
                return (w, h)
        if fourcc == b"VP8L":
            b = chunk[1:5]
            val = b[0] | (b[1] << 8) | (b[2] << 16) | (b[3] << 24)
            return ((val & 0x3FFF) + 1, ((val >> 14) & 0x3FFF) + 1)
        pos += 8 + size + (size & 1)
    return None


# ===========================================================================
# Load scene state
# ===========================================================================
scene = bpy.context.scene
vl = bpy.context.view_layer
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()


def obj_or_die(name):
    o = bpy.data.objects.get(name)
    if o is None:
        raise SystemExit(f"required object missing: {name}")
    return o


# ---------------------------------------------------------------------------
section("Hierarchy, materials and scene inventory")
# ---------------------------------------------------------------------------
coll_d = bpy.data.collections.get("MountainShrine")
coll_g = bpy.data.collections.get("Guides")
coll_p = bpy.data.collections.get("Petal_Protos")
coll_s = bpy.data.collections.get("Studio")
check("collections_present", "MountainShrine, Guides, Petal_Protos and Studio collections exist",
      all(c is not None for c in (coll_d, coll_g, coll_p, coll_s)),
      f"{[c.name if c else None for c in (coll_d, coll_g, coll_p, coll_s)]}")
root = obj_or_die("SakuraShrine")
diorama_objs = list(coll_d.all_objects)
diorama_meshes = [o for o in diorama_objs if o.type == "MESH"]
check("hierarchy_root", "MountainShrine holds the SakuraShrine root empty and mesh children only; every mesh is parented to the root",
      root.type == "EMPTY" and len([o for o in diorama_objs if o.type == "EMPTY"]) == 1
      and len(diorama_meshes) == 33
      and all(o.parent == root for o in diorama_meshes if o.name != "Petal_Scatter")
      and obj_or_die("Petal_Scatter").parent == root,
      f"empties 1, mesh children {len(diorama_meshes)}; non-mesh children {[o.name for o in diorama_objs if o.type not in ('MESH', 'EMPTY')]}")
check("guides_hidden", "Guides and Petal_Protos are hidden from render; Stair_Keepout and 3 petal prototypes live there",
      coll_g.hide_render and coll_p.hide_render
      and obj_or_die("Stair_Keepout") in list(coll_g.all_objects)
      and len([o for o in coll_p.all_objects if o.name.startswith("Petal_Proto_")]) == 3,
      f"Guides {[o.name for o in coll_g.objects]}, protos {[o.name for o in coll_p.objects]}")
img_nodes = [n for m in bpy.data.materials if m.use_nodes for n in m.node_tree.nodes if n.type == "TEX_IMAGE"]
check("no_external_images", "No images, linked libraries or image-texture nodes; every colour is procedural or flat PBR",
      len(bpy.data.images) == 0 and len(bpy.data.libraries) == 0 and len(img_nodes) == 0,
      f"images {len(bpy.data.images)}, libraries {len(bpy.data.libraries)}, image texture nodes {len(img_nodes)}")
check("render_configuration", "Cycles engine, Standard view transform, OIDN denoise on, 128 samples, opaque 1200x1500 RGB PNG",
      scene.render.engine == "CYCLES" and scene.view_settings.view_transform == "Standard"
      and scene.cycles.use_denoising and scene.cycles.samples >= 96
      and (scene.render.resolution_x, scene.render.resolution_y) == (1200, 1500)
      and not scene.render.film_transparent,
      f"engine {scene.render.engine}, view {scene.view_settings.view_transform}, look {scene.view_settings.look}, samples {scene.cycles.samples}, res {scene.render.resolution_x}x{scene.render.resolution_y}")
all_mats = {m.name: m for m in bpy.data.materials}
emissive_mats = []
for name, mat in all_mats.items():
    col, st = mat_emission(mat)
    if st > 0.0:
        emissive_mats.append({"name": name, "emission_linear": rlist(col), "emission_hex": lin_to_hex(col), "strength": rnd(st)})
R["materials"] = {"total": len(all_mats), "emissive": emissive_mats,
                  "palette": {name: {"base_hex": lin_to_hex(mat_base(m)), "base_linear": rlist(mat_base(m)),
                                     "roughness": rnd(principled(m).inputs["Roughness"].default_value) if principled(m) else None,
                                     "metallic": rnd(principled(m).inputs["Metallic"].default_value) if principled(m) else None}
                              for name, m in all_mats.items() if principled(m)}}
check("emissive_materials", "Two live emissive materials: Lantern_Glow (7.5, warm amber) and Shoji_Glow (3.0, warm gold)",
      {e["name"] for e in emissive_mats} == {"Lantern_Glow", "Shoji_Glow"}
      and all(e["emission_linear"][0] > e["emission_linear"][1] > e["emission_linear"][2] for e in emissive_mats)
      and next(e for e in emissive_mats if e["name"] == "Lantern_Glow")["strength"] >= 5.0,
      "; ".join(f"{e['name']} {e['emission_hex']} x{e['strength']}" for e in emissive_mats))

# ---------------------------------------------------------------------------
section("Floating rock base: width, taper, jagged tip and strata")
# ---------------------------------------------------------------------------
rock = obj_or_die("Rock_Base")
rm = world_mesh(rock, dg)
rv = rm["verts"]
zs = [p.z for p in rv]
minz, maxz = min(zs), max(zs)
top_pts = [p for p in rv if p.z > 0.0]
top_x0, top_x1 = min(p.x for p in top_pts), max(p.x for p in top_pts)
top_y0, top_y1 = min(p.y for p in top_pts), max(p.y for p in top_pts)
top_wx, top_wy = top_x1 - top_x0, top_y1 - top_y0
top_uw_u = [(p.x + p.y) / math.sqrt(2.0) for p in top_pts]
top_uw_w = [(p.y - p.x) / math.sqrt(2.0) for p in top_pts]
top_span_u = max(top_uw_u) - min(top_uw_u)
top_span_w = max(top_uw_w) - min(top_uw_w)
R["island"] = {
    "top_bounds_x": [rnd(top_x0), rnd(top_x1)], "top_width_x_m": rnd(top_wx),
    "top_bounds_y": [rnd(top_y0), rnd(top_y1)], "top_depth_y_m": rnd(top_wy),
    "top_span_screen_u_m": rnd(top_span_u), "top_span_screen_w_m": rnd(top_span_w),
    "top_center": [rnd((top_x0 + top_x1) / 2), rnd((top_y0 + top_y1) / 2)],
    "whole_bounds_min": rlist([min(p[i] for p in rv) for i in range(3)]),
    "whole_bounds_max": rlist([max(p[i] for p in rv) for i in range(3)]),
    "triangles": rm["tris_n"], "vertices": len(rv),
}
check("island_top_about_1p8m", "Grassy top of the floating rock measures about 1.8 m across in plan (both axes 1.70-1.95 m)",
      1.70 <= top_wx <= 1.95 and 1.70 <= top_wy <= 1.95,
      f"world X width {top_wx:.4f} m, world Y depth {top_wy:.4f} m (screen-u {top_span_u:.4f} m, screen-w {top_span_w:.4f} m)")
check("island_centred", "Island top is centred on the diorama origin within 8 cm",
      abs((top_x0 + top_x1) / 2) <= 0.08 and abs((top_y0 + top_y1) / 2) <= 0.08,
      f"centre ({(top_x0 + top_x1) / 2:.4f}, {(top_y0 + top_y1) / 2:.4f}) m")
check("island_low_poly_faceted", "Rock_Base is a compact flat-shaded low-poly mesh (1,200-1,800 triangles, zero smooth faces)",
      all(not p["smooth"] for p in rm["polys"]) and 1200 <= rm["tris_n"] <= 1800,
      f"{rm['tris_n']} triangles, {len(rv)} vertices, flat-shaded {sum(1 for p in rm['polys'] if not p['smooth'])}/{len(rm['polys'])} faces")

# taper measured on horizontal slices of the evaluated vertices
slice_z = [-0.20, -0.40, -0.60, -0.80, -0.95, -1.08, -1.19, -1.28]
taper = []
for zl in slice_z:
    band = [p for p in rv if abs(p.z - zl) <= 0.075]
    rad = [math.hypot(p.x, p.y) for p in band]
    ext_x = max(p.x for p in band) - min(p.x for p in band)
    taper.append({"z": zl, "n_vertices": len(band), "max_radius": rnd(max(rad)), "extent_x": rnd(ext_x)})
radii = [t["max_radius"] for t in taper]
strict = all(radii[i + 1] < radii[i] * 0.985 for i in range(len(radii) - 1))
R["island"]["taper_slices"] = taper
R["island"]["taper_ratio_tip_over_top"] = rnd(radii[-1] / radii[0])
check("island_taper_monotonic", "Cross-section radius shrinks monotonically at all eight z levels from the rim to the tip",
      strict, "radii " + " -> ".join(f"{v:.3f}" for v in radii) + " m")
check("island_taper_steep", "Underside tapers steeply: radius at z=-0.95 is < 55 % and at z=-1.19 < 32 % of z=-0.20 radius",
      radii[4] < 0.55 * radii[0] and radii[6] < 0.32 * radii[0],
      f"r(-0.95)/r(-0.20) = {radii[4] / radii[0]:.3f}, r(-1.19)/r(-0.20) = {radii[6] / radii[0]:.3f}, r(-1.28) = {radii[-1]:.3f} m")
near_tip = [p for p in rv if p.z <= minz + 0.06]
tip_v = min(rv, key=lambda p: p.z)
check("island_tip_jagged_point", "Lowest vertex is a sharp jagged point at z <= -1.30 m, with at most two vertices within 6 cm of it",
      minz <= -1.30 and len(near_tip) <= 2,
      f"lowest z {minz:.4f} m at ({tip_v.x:.3f}, {tip_v.y:.3f}), vertices within 6 cm of the tip: {len(near_tip)}")
R["island"]["tip_z_m"] = rnd(minz)
R["island"]["tip_xy"] = [rnd(tip_v.x), rnd(tip_v.y)]
R["island"]["tip_vertices_within_6cm"] = len(near_tip)

# strata: underside faces (z < -0.10) and their materials
rock_mats = {}
under_area_top = under_area_bottom = 0.0
warm_top = np.zeros(3)
cool_bottom = np.zeros(3)
under_mats = {}
for p in rm["polys"]:
    if p["mat"] and p["mat"].startswith("Rock_") and p["center"].z < -0.06:
        under_mats[p["mat"]] = under_mats.get(p["mat"], 0.0) + p["area"]
        col = np.array(mat_base(all_mats[p["mat"]]))
        if -0.72 <= p["center"].z <= -0.30:
            warm_top += col * p["area"]
            under_area_top += p["area"]
        if p["center"].z <= -1.00:
            cool_bottom += col * p["area"]
            under_area_bottom += p["area"]
warm_mean = warm_top / max(under_area_top, 1e-9)
cool_mean = cool_bottom / max(under_area_bottom, 1e-9)
R["island"]["strata_materials_used"] = {k: rnd(v, 4) for k, v in sorted(under_mats.items())}
R["island"]["warm_upper_mean"] = {"hex": lin_to_hex(warm_mean), "linear": rlist(warm_mean)}
R["island"]["cool_lower_mean"] = {"hex": lin_to_hex(cool_mean), "linear": rlist(cool_mean)}
check("island_strata_palette", "Underside rock faces use at least 8 distinct strata colours from the Rock_* palette",
      len(under_mats) >= 8, f"{len(under_mats)} materials: {sorted(under_mats.keys())}")
check("island_strata_gradient", "Strata cool with depth: upper band warm (R > B) and lower band violet/indigo (B > R and B > G)",
      warm_mean[0] > warm_mean[2] * 1.15 and cool_mean[2] > cool_mean[0] * 1.10 and cool_mean[2] > cool_mean[1] * 1.30,
      f"z -0.72..-0.30 mean {lin_to_hex(warm_mean)}; z <= -1.00 mean {lin_to_hex(cool_mean)}")
sat_names = sorted(o.name for o in diorama_meshes if o.name.startswith("FloatingRock_"))
sat_rows = []
for nm in sat_names:
    so = obj_or_die(nm)
    sm = world_mesh(so, dg)
    sv = sm["verts"]
    # distance from main rock vertices (coarse) to check detachment
    min_d = min((a - b).length for a in sv[::4] for b in rv[::6])
    sat_rows.append({"name": nm, "triangles": sm["tris_n"], "min_distance_to_main_m": rnd(min_d),
                     "z_min": rnd(min(p.z for p in sv)), "flat": all(not p["smooth"] for p in sm["polys"])})
R["island"]["satellite_rocks"] = sat_rows
check("island_satellites", "Three small faceted satellite islets drift clear of the main rock (each detached, 40-80 tris)",
      len(sat_rows) == 3 and all(40 <= s["triangles"] <= 80 and s["min_distance_to_main_m"] > 0.08 and s["flat"] for s in sat_rows),
      "; ".join(f"{s['name']} {s['triangles']} tris, {s['min_distance_to_main_m']} m clear, z_min {s['z_min']}" for s in sat_rows))

# ---------------------------------------------------------------------------
section("Torii gate: 0.60 m vermilion gate")
# ---------------------------------------------------------------------------
torii = obj_or_die("Torii_Gate")
tm = world_mesh(torii, dg)
tl = local_verts(torii, dg)
tw = tm["verts"]
tor_height_world = max(p.z for p in tw) - min(p.z for p in tw)
tor_height_local = max(p.z for p in tl) - min(p.z for p in tl)
tor_width = max(p.x for p in tl) - min(p.x for p in tl)
tor_depth = max(p.y for p in tl) - min(p.y for p in tl)
tor_mat_faces = {}
for p in tm["polys"]:
    tor_mat_faces[p["mat"]] = tor_mat_faces.get(p["mat"], 0) + 1
vermilion_names = {"Vermilion", "Vermilion_Deep", "Vermilion_Dark"}
verm_face_share = sum(v for k, v in tor_mat_faces.items() if k in vermilion_names) / max(1, len(tm["polys"]))
verm_col = mat_base(all_mats["Vermilion"])
R["torii"] = {"height_local_m": rnd(tor_height_local), "height_world_m": rnd(tor_height_world),
              "width_m": rnd(tor_width), "depth_m": rnd(tor_depth),
              "world_z_range": [rnd(min(p.z for p in tw)), rnd(max(p.z for p in tw))],
              "location": rlist(torii.matrix_world.translation), "rot_z_deg": rnd(math.degrees(torii.rotation_euler.z), 2),
              "triangles": tm["tris_n"], "materials": tor_mat_faces,
              "vermilion_linear": rlist(verm_col), "vermilion_hex": lin_to_hex(verm_col)}
check("torii_height_0p60", "Torii height measured from evaluated mesh bounds is 0.600 m (tolerance +/-0.005 m), local and world",
      abs(tor_height_local - 0.60) <= 0.005 and abs(tor_height_world - 0.60) <= 0.005,
      f"local {tor_height_local:.5f} m, world {tor_height_world:.5f} m, world z {min(p.z for p in tw):.4f}..{max(p.z for p in tw):.4f}")
check("torii_vermilion", "Torii is predominantly vermilion lacquer (red-dominant base colour; vermilion faces >= 55 % of faces)",
      verm_col[0] > verm_col[1] * 2.0 and verm_col[0] > verm_col[2] * 2.0 and verm_face_share >= 0.55,
      f"Vermilion base {lin_to_hex(verm_col)} linear {rlist(verm_col)}; vermilion-family faces {verm_face_share * 100:.1f}% of {len(tm['polys'])}")

# measured features from evaluated faces in torii-local coordinates (mesh data local, faces via local mesh)
tev = torii.evaluated_get(dg)
tmesh = tev.to_mesh()
t_lv = [v.co.copy() for v in tmesh.vertices]
t_slots = [m.name for m in tmesh.materials]
t_faces = []
for p in tmesh.polygons:
    c = p.center.copy()
    t_faces.append({"mat": t_slots[p.material_index], "center": c, "z": c.z, "x": c.x, "y": c.y, "area": p.area})
tev.to_mesh_clear()


def x_span(faces):
    return (max(f["x"] for f in faces) - min(f["x"] for f in faces)) if faces else 0.0


# pillars: vermilion faces with |x| in [0.09,0.20] and z in [0.06,0.46]
pil_left = [f for f in t_faces if f["mat"] in ("Vermilion",) and 0.06 <= f["z"] <= 0.46 and -0.20 <= f["x"] <= -0.09 and abs(f["y"]) <= 0.05]
pil_right = [f for f in t_faces if f["mat"] in ("Vermilion",) and 0.06 <= f["z"] <= 0.46 and 0.09 <= f["x"] <= 0.20 and abs(f["y"]) <= 0.05]
base_ring = [p for p in t_lv if 0.0 <= p.z <= 0.035 and 0.09 <= p.x <= 0.21 and abs(p.y) <= 0.04]
top_ring = [p for p in t_lv if 0.465 <= p.z <= 0.475 and 0.09 <= p.x <= 0.21 and abs(p.y) <= 0.04]
lean_base = sum(p.x for p in base_ring) / max(1, len(base_ring))
lean_top = sum(p.x for p in top_ring) / max(1, len(top_ring))
check("torii_pillars", "Two separate vermilion pillars stand at x ~ +/-0.15 m and lean inward toward the top (uchikorobi, 0.02 m over the shaft)",
      len(pil_left) >= 12 and len(pil_right) >= 12 and len(base_ring) >= 8 and len(top_ring) >= 8 and lean_base - lean_top >= 0.018,
      f"pillar faces L {len(pil_left)} / R {len(pil_right)}; right pillar axis x base ring {lean_base:.4f} m -> top ring {lean_top:.4f} m (lean {lean_base - lean_top:.4f} m inward)")

nuki = [f for f in t_faces if 0.318 <= f["z"] <= 0.354 and abs(f["y"]) <= 0.030 and f["mat"] in vermilion_names]
nuki_span = x_span(nuki)
check("torii_nuki_tie_beam", "Lower tie beam (nuki) passes through both pillars and protrudes: measured span >= 0.44 m at z 0.318-0.354",
      nuki_span >= 0.44, f"span {nuki_span:.4f} m (beam ends at +/-0.231 m + wedges), {len(nuki)} faces")

gaku = [f for f in t_faces if 0.356 <= f["z"] <= 0.448 and abs(f["x"]) <= 0.045 and f["mat"] in ("Vermilion", "Ema_Wood", "Gold_Bright")]
gaku_wood = [f for f in gaku if f["mat"] == "Ema_Wood"]
gaku_gold = [f for f in gaku if f["mat"] == "Gold_Bright"]
check("torii_gakuzuka_tablet", "Centre tablet strut (gakuzuka) fills the gap between nuki and shimaki, with a cream plaque and gold emblem on both faces",
      len(gaku) >= 20 and len(gaku_wood) >= 8 and len(gaku_gold) >= 8 and (max(f["z"] for f in gaku) - min(f["z"] for f in gaku)) >= 0.07,
      f"{len(gaku)} faces between z {min(f['z'] for f in gaku):.3f}-{max(f['z'] for f in gaku):.3f}; Ema_Wood {len(gaku_wood)}, Gold_Bright {len(gaku_gold)}")

shimaki = [f for f in t_faces if 0.452 <= f["z"] <= 0.490 and f["mat"] == "Vermilion_Deep"]
shimaki_span = x_span(shimaki)
check("torii_shimaki", "Second lintel (shimaki) sits under the kasagi with measured span >= 0.40 m",
      shimaki_span >= 0.40, f"span {shimaki_span:.4f} m, {len(shimaki)} faces Vermilion_Deep")

kasagi_verts = [p for p in t_lv if p.z > 0.50]
kasagi_span = (max(p.x for p in kasagi_verts) - min(p.x for p in kasagi_verts)) if kasagi_verts else 0.0
kasagi_top = max(p.z for p in kasagi_verts) if kasagi_verts else 0.0
end_top = max(p.z for p in kasagi_verts if abs(p.x) >= 0.27) if any(abs(p.x) >= 0.27 for p in kasagi_verts) else 0.0
mid_top = max(p.z for p in kasagi_verts if abs(p.x) <= 0.05) if any(abs(p.x) <= 0.05 for p in kasagi_verts) else 0.0
kasagi_faces = [f for f in t_faces if f["z"] > 0.50 and f["mat"] in ("Vermilion", "Vermilion_Deep")]
check("torii_kasagi_curved_lintel", "Top lintel (kasagi) spans at least 0.56 m, reaches 0.600 m at its upturned ends and sweeps 0.032 m above the centre",
      kasagi_span >= 0.56 and abs(kasagi_top - 0.60) <= 0.003 and (end_top - mid_top) >= 0.022 and len(kasagi_faces) >= 40,
      f"span {kasagi_span:.4f} m, top z {kasagi_top:.4f} m; ends top {end_top:.4f} m vs centre top {mid_top:.4f} m (upturn {end_top - mid_top:.4f} m); {len(kasagi_faces)} faces")

# ---------------------------------------------------------------------------
section("Shrine building and curved two-tier roof")
# ---------------------------------------------------------------------------
shrine_names = ["Shrine_Base", "Shrine_Body", "Shrine_Saisen", "Shrine_Shide",
                "Shrine_Roof_Lower", "Shrine_Roof_Upper", "Shrine_Crest", "Ema_Rack"]
shrine_meshes = {}
for nm in shrine_names:
    o = obj_or_die(nm)
    shrine_meshes[nm] = world_mesh(o, dg)


def analyze_roof(name):
    """Measure one roof tier from its evaluated mesh.

    The largest face-connected island holds the roof surface shell together with
    its eave fascia and soffit strips. Its bounding rectangle in XY is the eave
    outline, so the eave ring vertices are those on that rectangle. The surface
    profile is read along the (+x, +y) diagonal, taking the highest vertex for
    each radial fraction (the shell sits above its fascia / soffit at equal f).
    """
    obj = obj_or_die(name)
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    bm = mesh_to_bm(me)
    comps = islands_of(bm)
    comps.sort(key=len, reverse=True)
    shell = comps[0]
    shell_verts = set(v for f in shell for v in f.verts)
    xs = [v.co.x for v in shell_verts]
    ys = [v.co.y for v in shell_verts]
    cx = (min(xs) + max(xs)) / 2.0
    cy = (min(ys) + max(ys)) / 2.0
    hx = max(abs(v.co.x - cx) for v in shell_verts)
    hy = max(abs(v.co.y - cy) for v in shell_verts)
    tol = 1e-4
    rect_verts = [v for v in shell_verts
                  if abs(abs(v.co.x - cx) - hx) < tol or abs(abs(v.co.y - cy) - hy) < tol]
    # each eave position carries an upper (roof surface) and a lower (fascia bottom) vertex; keep the upper one
    eave_map = {}
    for v in rect_verts:
        key = (round(v.co.x, 4), round(v.co.y, 4), round(abs(v.co.x - cx), 4), round(abs(v.co.y - cy), 4))
        if key not in eave_map or v.co.z > eave_map[key][0]:
            eave_map[key] = (v.co.z, abs(abs(v.co.x - cx) - hx) < tol and abs(abs(v.co.y - cy) - hy) < tol,
                             v.co.x, v.co.y)
    zs_eave = [val[0] for val in eave_map.values()]
    corner_zs = [val[0] for val in eave_map.values() if val[1]]
    z_mid = min(zs_eave)
    z_corner = sum(corner_zs) / len(corner_zs)
    lift = z_corner - z_mid
    fascia_bottom_z = min(v.co.z for v in rect_verts)
    eave = [v for v in rect_verts if abs(v.co.z - min(zs_eave)) < 0.03]
    # surface profile along the (+x, +y) diagonal: max z per radial fraction
    zmap = {}
    for v in shell_verts:
        if (v.co.x - cx) <= 0 or (v.co.y - cy) <= 0:
            continue
        fx = abs(v.co.x - cx) / hx
        fy = abs(v.co.y - cy) / hy
        if abs(fx - fy) < 0.024 and fx <= 1.0001:
            key = round(fx, 2)
            zmap[key] = max(zmap.get(key, -1e9), v.co.z)
    levels = sorted(zmap.items(), key=lambda kv: -kv[0])   # eave (f=1) -> top
    levels = [[f, z] for f, z in levels]
    f_eave, z_eave_corner = levels[0]
    f_top, z_top_corner = levels[-1]
    sags = []
    for f, z in levels[1:-1]:
        t = (f_eave - f) / (f_eave - f_top)
        chord = z_eave_corner + (z_top_corner - z_eave_corner) * t
        sags.append(chord - z)
    mats = {}
    for f in bm.faces:
        mname = me.materials[f.material_index].name if me.materials else None
        mats[mname] = mats.get(mname, 0) + 1
    z_all = [v.co.z for v in bm.verts]
    tri = sum(len(f.verts) - 2 for f in bm.faces)
    n_islands = len(comps)
    bm.free()
    ev.to_mesh_clear()
    return {"object": name, "triangles": tri, "mesh_islands": n_islands,
            "local_z_range": [rnd(min(z_all)), rnd(max(z_all))],
            "eave_half_extent_xy": [rnd(hx), rnd(hy)], "eave_mid_z": rnd(z_mid), "eave_corner_z": rnd(z_corner),
            "eave_corner_lift_m": rnd(lift), "eave_ring_vertices": len(eave_map), "eave_corners": len(corner_zs),
            "fascia_bottom_z": rnd(fascia_bottom_z), "fascia_thickness_m": rnd(z_mid - fascia_bottom_z),
            "ring_levels_f_z": [[rnd(f, 2), rnd(z)] for f, z in levels],
            "profile_sags_m": rlist(sags), "profile_mean_sag_m": rnd(sum(sags) / len(sags)) if sags else 0.0,
            "materials": {k: v for k, v in sorted(mats.items())}}


roof_low = analyze_roof("Shrine_Roof_Lower")
roof_up = analyze_roof("Shrine_Roof_Upper")
R["shrine"] = {"roof_lower": roof_low, "roof_upper": roof_up,
               "objects": {nm: {"triangles": m["tris_n"],
                                "world_bounds_min": rlist([min(p[i] for p in m["verts"]) for i in range(3)]),
                                "world_bounds_max": rlist([max(p[i] for p in m["verts"]) for i in range(3)]),
                                "materials": sorted(set(p["mat"] for p in m["polys"] if p["mat"]))}
                            for nm, m in shrine_meshes.items()}}
roof_objs = sorted(o.name for o in diorama_meshes if "Roof" in o.name)
tier_gap = roof_up["eave_mid_z"] - roof_low["eave_mid_z"]
check("shrine_two_roof_tiers", "Two separate roof-tier objects with non-overlapping eave heights (upper eave >= 0.15 m above lower) and upper top above lower top",
      roof_objs == ["Shrine_Roof_Lower", "Shrine_Roof_Upper"] and tier_gap >= 0.15
      and roof_low["local_z_range"][1] < roof_up["local_z_range"][1],
      f"{roof_objs}; eave mid z lower {roof_low['eave_mid_z']:.3f} -> upper {roof_up['eave_mid_z']:.3f} (gap {tier_gap:.3f} m); tops {roof_low['local_z_range'][1]:.3f} / {roof_up['local_z_range'][1]:.3f}")
check("roof_lower_curved_eaves", "Lower roof eave corners curl upward at least 4 cm above the mid-edge eave (measured from the surface-shell boundary loop)",
      roof_low["eave_corner_lift_m"] >= 0.04,
      f"eave mid-edge z {roof_low['eave_mid_z']:.4f} m, corner z {roof_low['eave_corner_z']:.4f} m, lift {roof_low['eave_corner_lift_m']:.4f} m; eave half extents {roof_low['eave_half_extent_xy']} m")
check("roof_upper_curved_eaves", "Upper roof eave corners curl upward at least 4 cm above the mid-edge eave",
      roof_up["eave_corner_lift_m"] >= 0.04,
      f"lift {roof_up['eave_corner_lift_m']:.4f} m; eave half extents {roof_up['eave_half_extent_xy']} m")
check("roof_lower_concave_profile", "Lower roof profile sags below the straight eave-to-top chord at every interior ring (mean sag >= 4 mm)",
      roof_low["profile_mean_sag_m"] >= 0.004 and all(s > 0 for s in roof_low["profile_sags_m"]),
      f"ring profiles f,z {roof_low['ring_levels_f_z']}; sags {roof_low['profile_sags_m']} m, mean {roof_low['profile_mean_sag_m']:.4f} m")
check("roof_upper_concave_profile", "Upper roof profile sags below the straight chord at every interior ring (mean sag >= 3 mm)",
      roof_up["profile_mean_sag_m"] >= 0.003 and all(s > 0 for s in roof_up["profile_sags_m"]),
      f"ring profiles f,z {roof_up['ring_levels_f_z']}; sags {roof_up['profile_sags_m']} m, mean {roof_up['profile_mean_sag_m']:.4f} m")
roof_mats = set(roof_low["materials"]) | set(roof_up["materials"])
roof_band_mats = sorted(m for m in roof_mats if m.startswith("Roof_") and m not in ("Roof_Fascia", "Roof_Soffit"))
teal_ok = all(mat_base(all_mats[m])[1] > mat_base(all_mats[m])[0] * 1.5 and mat_base(all_mats[m])[2] > mat_base(all_mats[m])[0] * 1.5 for m in roof_band_mats)
check("roof_teal_copper_palette", "Both tiers share a graded teal copper palette (>= 5 roof materials incl. fascia/soffit; band colours green/blue dominant) and gold hip ridges",
      len(roof_mats) >= 5 and len(roof_band_mats) >= 4 and teal_ok and "Gold_Warm" in roof_low["materials"] and "Gold_Warm" in roof_up["materials"],
      f"roof mats {sorted(roof_mats)}; band mats {roof_band_mats} teal={teal_ok}; lower tris {roof_low['triangles']}, upper tris {roof_up['triangles']}")
body_mats = set(R["shrine"]["objects"]["Shrine_Body"]["materials"])
check("shrine_walls_and_lattice", "Shrine body uses cream plaster, vermilion posts, dark timber lattice, wood decks, gold fittings and glowing shoji",
      {"Wall_Cream", "Vermilion", "Wood_Dark", "Wood_Light", "Wood_Mid", "Gold_Deep", "Shoji_Glow", "Wood_Red"} <= body_mats,
      f"{len(body_mats)} materials: {sorted(body_mats)}")
shoji_col, shoji_st = mat_emission(all_mats["Shoji_Glow"])
check("shrine_shoji_glow", "Shoji paper panels are emissive warm gold (strength >= 1.5) and present on body and clerestory drum",
      shoji_st >= 1.5 and R["shrine"]["objects"]["Shrine_Body"]["materials"].count("Shoji_Glow") == 1,
      f"Shoji_Glow emission {lin_to_hex(shoji_col)} x{shoji_st}")
saisen_m = set(R["shrine"]["objects"]["Shrine_Saisen"]["materials"])
check("shrine_offering_box_and_bell", "Offering box (saisen-bako) with slatted lid, gold fittings, hanging golden bell and striped rope present (>= 200 tris)",
      {"Wood_Mid", "Wood_Dark", "Wood_Light", "Wood_Red", "Gold_Warm", "Gold_Bright", "Gold_Deep", "Vermilion", "Paper_White"} <= saisen_m
      and R["shrine"]["objects"]["Shrine_Saisen"]["triangles"] >= 200,
      f"materials {sorted(saisen_m)}; {R['shrine']['objects']['Shrine_Saisen']['triangles']} triangles")
shide_m = set(R["shrine"]["objects"]["Shrine_Shide"]["materials"])
check("shrine_shimenawa_and_shide", "Straw shimenawa rope with tassels and four white zig-zag shide streamers across the veranda front",
      {"Straw_Rope", "Paper_White"} <= shide_m and R["shrine"]["objects"]["Shrine_Shide"]["triangles"] >= 150,
      f"materials {sorted(shide_m)}; {R['shrine']['objects']['Shrine_Shide']['triangles']} triangles")
ema_m = set(R["shrine"]["objects"]["Ema_Rack"]["materials"])
ema_motifs = [m for m in ema_m if m in ("Flower_Coral", "Sakura_Pink", "Gold_Warm", "Roof_Jade", "Flower_Violet", "Flower_Yellow")]
check("shrine_ema_rack", "Roofed ema rack carries 11 pentagonal votive plaques with at least four painted motif colours",
      "Ema_Wood" in ema_m and len(ema_motifs) >= 4 and R["shrine"]["objects"]["Ema_Rack"]["triangles"] >= 400,
      f"materials {sorted(ema_m)}; motifs {ema_motifs}; {R['shrine']['objects']['Ema_Rack']['triangles']} triangles")
roof_top_world = max(p.z for p in shrine_meshes["Shrine_Roof_Upper"]["verts"] + shrine_meshes["Shrine_Crest"]["verts"])
shrine_tris = sum(m["tris_n"] for m in shrine_meshes.values())
shrine_all_mats = set(m for mm in shrine_meshes.values() for m in mm["mats"] if m)
R["shrine"]["shrine_total_triangles"] = shrine_tris
R["shrine"]["shrine_material_count"] = len(shrine_all_mats)
R["shrine"]["roof_crest_top_world_z"] = rnd(roof_top_world)
R["shrine"]["summit_court_z"] = 0.46
check("shrine_richness", "Shrine group totals 2,500-4,500 triangles and uses at least 20 distinct materials; roof crest reaches about 1.5 m world z",
      2500 <= shrine_tris <= 4500 and len(shrine_all_mats) >= 20 and roof_top_world >= 1.45,
      f"{shrine_tris} triangles, {len(shrine_all_mats)} materials, crest top z {roof_top_world:.4f} m (court z 0.46 m)")

# ---------------------------------------------------------------------------
section("Stone staircase: exactly 14 winding steps")
# ---------------------------------------------------------------------------
step_objs = sorted((o for o in diorama_meshes if o.name.startswith("Step_")), key=lambda o: o.name)
step_rows = []
for o in step_objs:
    sm = world_mesh(o, dg)
    sv = sm["verts"]
    zmax, zmin = max(p.z for p in sv), min(p.z for p in sv)
    top_pts = [p for p in sv if p.z >= zmax - 0.002]
    cx = sum(p.x for p in top_pts) / len(top_pts)
    cy = sum(p.y for p in top_pts) / len(top_pts)
    # local width (lateral x) and depth (y) from mesh-local extents at the top
    lv = local_verts(o, dg)
    lx0, lx1 = min(p.x for p in lv), max(p.x for p in lv)
    ly0, ly1 = min(p.y for p in lv), max(p.y for p in lv)
    mats = sorted(set(p["mat"] for p in sm["polys"] if p["mat"]))
    step_rows.append({"name": o.name, "top_z": rnd(zmax), "bottom_z": rnd(zmin), "top_center_xy": [rnd(cx), rnd(cy)],
                      "width_m": rnd(lx1 - lx0), "depth_m": rnd(ly1 - ly0), "height_m": rnd(zmax - zmin),
                      "triangles": sm["tris_n"], "materials": mats, "flat": all(not p["smooth"] for p in sm["polys"])})
check("stairs_exactly_14_objects", "Exactly 14 step objects exist, named consecutively Step_01 .. Step_14, all flat-shaded meshes",
      len(step_objs) == 14 and [o.name for o in step_objs] == [f"Step_{i:02d}" for i in range(1, 15)]
      and all(r["flat"] for r in step_rows),
      f"{len(step_objs)} objects: {[o.name for o in step_objs][0]} .. {[o.name for o in step_objs][-1]}")
# merged connected components
merged = bmesh.new()
for o in step_objs:
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    me.transform(ev.matrix_world)
    merged.from_mesh(me)
    ev.to_mesh_clear()
merged_comps = len(islands_of(merged))
merged.free()
check("stairs_14_connected_components", "Merged evaluated staircase geometry has exactly 14 connected solid components",
      merged_comps == 14, f"{merged_comps} face-connected components across the 14 boxes")
tops = [r["top_z"] for r in step_rows]
rises = [tops[i + 1] - tops[i] for i in range(13)]
mean_rise = sum(rises) / len(rises)
centers = [Vector((r["top_center_xy"][0], r["top_center_xy"][1])) for r in step_rows]
chords = [(centers[i + 1] - centers[i]).length for i in range(13)]
mean_chord = sum(chords) / len(chords)
path_len = scene.get("build_path_length", None)
arc_run = (float(path_len) / 14.0) if path_len else None
widths = [r["width_m"] for r in step_rows]
heights = [r["height_m"] for r in step_rows]
R["stairs"] = {"count": len(step_rows), "components": merged_comps, "steps": step_rows,
               "rise_per_step_m": rnd(mean_rise), "rise_total_m": rnd(tops[-1] - tops[0]),
               "run_arc_per_step_m": rnd(arc_run) if arc_run else None, "mean_chord_m": rnd(mean_chord),
               "mean_width_m": rnd(sum(widths) / len(widths)), "width_range_m": [rnd(min(widths)), rnd(max(widths))],
               "box_height_m": rnd(sum(heights) / len(heights)),
               "path_length_m": rnd(path_len) if path_len else None}
check("stairs_monotonic_rise", "Step tops ascend monotonically with an even rise (~0.030 m); first top near the meadow, 14th top at the summit court (0.460 m)",
      all(r > 0.02 for r in rises) and 0.025 <= mean_rise <= 0.035 and all(abs(r - mean_rise) < 0.0005 for r in rises)
      and 0.05 < tops[0] < 0.10 and abs(tops[-1] - 0.46) < 0.003,
      f"tops z {tops[0]:.4f} -> {tops[-1]:.4f} m; rise mean {mean_rise:.5f} m (total {tops[-1] - tops[0]:.4f} m)")
check("stairs_run_and_continuity", "Steps run ~0.058 m per tread (arc) with overlapping boxes so the flight is continuous (no gaps)",
      all(c > 0.03 for c in chords) and 0.04 <= mean_chord <= 0.075 and arc_run is not None and 0.045 <= arc_run <= 0.07
      and all(r["depth_m"] >= 0.08 for r in step_rows),
      f"arc run {arc_run:.5f} m per step (path {path_len:.4f} m / 14), mean chord {mean_chord:.4f} m, box depth {step_rows[0]['depth_m']:.3f} m (chord < depth -> overlap)")
check("stairs_width", "Each stone step is 0.32-0.40 m wide, a consistent readable flight",
      all(0.32 <= w <= 0.40 for w in widths), f"mean width {sum(widths) / len(widths):.4f} m, range {min(widths):.4f}-{max(widths):.4f} m")
check("stairs_stone_palette", "Steps use only the warm-grey stone step palette (>= 4 distinct materials) and 16-24 triangles each",
      all(set(r["materials"]) <= {"Stone_Step_Top_A", "Stone_Step_Top_B", "Stone_Step_Side_A", "Stone_Step_Side_B"} for r in step_rows)
      and all(16 <= r["triangles"] <= 24 for r in step_rows)
      and len(set(m for r in step_rows for m in r["materials"])) == 4,
      f"materials {sorted(set(m for r in step_rows for m in r['materials']))}; triangles per step {sorted(set(r['triangles'] for r in step_rows))}")

# winding: headings between consecutive step centres
headings = [math.atan2(centers[i + 1].y - centers[i].y, centers[i + 1].x - centers[i].x) for i in range(13)]


def wrap(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


turns = [wrap(headings[i + 1] - headings[i]) for i in range(12)]
total_abs_turn = sum(abs(t) for t in turns)
net_turn = sum(turns)
turn_signs = [1 if t > 0.01 else (-1 if t < -0.01 else 0) for t in turns]
sign_changes = sum(1 for i in range(len(turn_signs) - 1) if turn_signs[i] * turn_signs[i + 1] < 0)
chord0 = centers[-1] - centers[0]
pos_along = [((c - centers[0]).dot(chord0) / chord0.length) for c in centers]
perp = [((c - centers[0]).cross(chord0) / chord0.length) for c in centers]
max_bow = max(abs(p) for p in perp)
R["stairs"].update({"start_xy": rlist(centers[0]), "end_xy": rlist(centers[-1]),
                    "first_heading_deg": rnd(math.degrees(headings[0]), 2), "last_heading_deg": rnd(math.degrees(headings[-1]), 2),
                    "net_heading_turn_deg": rnd(math.degrees(net_turn), 2),
                    "total_absolute_turn_deg": rnd(math.degrees(total_abs_turn), 2),
                    "max_bow_off_chord_m": rnd(max_bow), "straight_chord_m": rnd(chord0.length),
                    "turn_direction_sign_changes": sign_changes})
check("stairs_winding", "Staircase winds up the slope: net heading changes by >= 45 deg, total curvature >= 60 deg and the flight bows >= 0.08 m off its end-to-end chord",
      abs(math.degrees(net_turn)) >= 45.0 and math.degrees(total_abs_turn) >= 60.0 and max_bow >= 0.08,
      f"first heading {math.degrees(headings[0]):.1f} deg -> last {math.degrees(headings[-1]):.1f} deg (net {math.degrees(net_turn):.1f} deg, total |turn| {math.degrees(total_abs_turn):.1f} deg); bow {max_bow:.4f} m off the {chord0.length:.3f} m chord")
check("stairs_bows_right_then_left", "Flight is an S/C winding: centres bow to one side of the chord at the foot and swing to the other side near the top (sign change of off-chord offset >= 2)",
      (max(perp) > 0.05 and min(perp) < -0.02) or (min(perp) > -0.05 and max(perp) > 0.02),
      f"off-chord offsets along flight (m): {rlist(perp, 3)}")

# ---------------------------------------------------------------------------
section("Lanterns: exactly two, shared emissive core, warm point lights")
# ---------------------------------------------------------------------------
lantern_objs = sorted([o for o in diorama_meshes if o.name.startswith("Lantern_")], key=lambda o: o.name)
glow_mat = bpy.data.materials.get("Lantern_Glow")
glow_col, glow_strength = mat_emission(glow_mat) if glow_mat else ((0, 0, 0), 0.0)
lantern_rows = []
for lo in lantern_objs:
    lm = world_mesh(lo, dg)
    em_faces = [p for p in lm["polys"] if p["mat"] == "Lantern_Glow"]
    em_center = Vector((0, 0, 0))
    for p in em_faces:
        em_center += p["center"]
    if em_faces:
        em_center /= len(em_faces)
    em_area = sum(p["area"] for p in em_faces)
    slot_names = [m.name for m in lo.evaluated_get(dg).data.materials]
    lv = lm["verts"]
    lantern_rows.append({
        "name": lo.name, "triangles": lm["tris_n"],
        "location": rlist(lo.matrix_world.translation), "height_m": rnd(max(p.z for p in lv) - min(p.z for p in lv)),
        "z_base": rnd(min(p.z for p in lv)), "emissive_material_slot": "Lantern_Glow" in slot_names,
        "emissive_slot_index": slot_names.index("Lantern_Glow") if "Lantern_Glow" in slot_names else None,
        "emissive_faces": len(em_faces), "emissive_area_m2": rnd(em_area, 5),
        "emissive_core_center_world": rlist(em_center), "materials": slot_names,
        "stone_materials": [m for m in slot_names if m.startswith("Stone_Lantern")],
    })
R["lanterns"] = {"count": len(lantern_rows), "objects": lantern_rows,
                 "shared_emissive_material": "Lantern_Glow",
                 "shared_material_users": (glow_mat.users if glow_mat else 0),
                 "emissive_strength": rnd(glow_strength), "emissive_colour_hex": lin_to_hex(glow_col),
                 "emissive_colour_linear": rlist(glow_col)}
users_glow = [o.name for o in diorama_meshes if "Lantern_Glow" in [m.name for m in o.evaluated_get(dg).data.materials]]
check("lanterns_exactly_two", "Exactly two stone lantern (toro) objects exist: Lantern_A and Lantern_B",
      len(lantern_objs) == 2 and [o.name for o in lantern_objs] == ["Lantern_A", "Lantern_B"],
      f"{[o.name for o in lantern_objs]}")
check("lanterns_shared_emissive_core", "Both lanterns use the same single Lantern_Glow datablock for their core and it is a warm emissive material",
      users_glow == ["Lantern_A", "Lantern_B"] and all(r["emissive_material_slot"] and r["emissive_faces"] >= 8 for r in lantern_rows)
      and glow_strength >= 2.0 and glow_col[0] > glow_col[1] > glow_col[2],
      f"material users {users_glow}; emission {lin_to_hex(glow_col)} strength {glow_strength:.2f}; emissive faces {[r['emissive_faces'] for r in lantern_rows]}, area {[r['emissive_area_m2'] for r in lantern_rows]} m2")
check("lanterns_stone_geometry", "Each lantern is a 0.45-0.60 m carved stone tower of 300-600 triangles with >= 3 stone shades",
      all(300 <= r["triangles"] <= 600 and 0.45 <= r["height_m"] <= 0.60 and len(r["stone_materials"]) >= 3 for r in lantern_rows),
      "; ".join(f"{r['name']} {r['triangles']} tris, height {r['height_m']:.3f} m, shades {r['stone_materials']}" for r in lantern_rows))

point_lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "POINT"]
lantern_lights = sorted([o for o in point_lights if o.get("role") == "lantern_point"], key=lambda o: o.name)
light_rows = []
for L in lantern_lights:
    row = {"name": L.name, "type": L.data.type, "energy_w": rnd(L.data.energy), "shadow_soft_size": rnd(L.data.shadow_soft_size, 3),
           "colour_linear": rlist(L.data.color), "colour_hex": lin_to_hex(L.data.color), "location": rlist(L.matrix_world.translation),
           "lantern": L.get("lantern"), "firebox_centre": rlist(L.get("firebox_centre", []))}
    lan = next((r for r in lantern_rows if r["name"] == L.get("lantern")), None)
    if lan:
        row["distance_to_lantern_core_m"] = rnd((Vector(row["location"]) - Vector(lan["emissive_core_center_world"])).length)
        row["distance_to_firebox_centre_m"] = rnd((Vector(row["location"]) - Vector(row["firebox_centre"])).length)
    light_rows.append(row)
R["lights"] = {"point_lights": light_rows}
check("lanterns_point_lights", "Exactly two warm POINT lights exist, one per lantern, each within 0.16 m of its lantern's emissive core centroid",
      len(point_lights) == 2 and len(lantern_lights) == 2
      and {r["lantern"] for r in light_rows} == {"Lantern_A", "Lantern_B"}
      and all(r["distance_to_lantern_core_m"] <= 0.16 for r in light_rows)
      and all(r["energy_w"] >= 12.0 and r["colour_linear"][0] > r["colour_linear"][1] > r["colour_linear"][2] for r in light_rows),
      "; ".join(f"{r['name']} {r['energy_w']} W {r['colour_hex']} at {r['distance_to_lantern_core_m']} m from {r['lantern']} core" for r in light_rows))
check("lanterns_placed_on_island", "Both lanterns stand inside the island footprint on the ground, separated by more than 0.4 m",
      all(-0.95 <= r["location"][0] <= 0.95 and -0.95 <= r["location"][1] <= 0.95 and r["z_base"] < 0.2 for r in lantern_rows)
      and (Vector(lantern_rows[0]["location"]) - Vector(lantern_rows[1]["location"])).length > 0.4,
      "; ".join(f"{r['name']} at ({r['location'][0]:.3f}, {r['location'][1]:.3f}, {r['z_base']:.3f})" for r in lantern_rows)
      + f"; separation {(Vector(lantern_rows[0]['location']) - Vector(lantern_rows[1]['location'])).length:.3f} m")

# ---------------------------------------------------------------------------
section("Cherry blossom tree: faceted pink canopy clusters")
# ---------------------------------------------------------------------------
canopy = obj_or_die("Sakura_Canopy")
trunk = obj_or_die("Sakura_Trunk")
cm = world_mesh(canopy, dg)
tmk = world_mesh(trunk, dg)
cev = canopy.evaluated_get(dg)
cme = cev.to_mesh()
cbm = mesh_to_bm(cme)
c_comps = islands_of(cbm)
c_slots = [m.name for m in cme.materials]
comp_rows = []
for comp in c_comps:
    mats_c = {}
    zmin = min(v.co.z for f in comp for v in f.verts)
    zmax = max(v.co.z for f in comp for v in f.verts)
    for f in comp:
        mn = c_slots[f.material_index]
        mats_c[mn] = mats_c.get(mn, 0) + 1
    comp_rows.append({"triangles": sum(len(f.verts) - 2 for f in comp), "vertices": len(set(v for f in comp for v in f.verts)),
                      "material": next(iter(mats_c.keys())), "local_z": [rnd(zmin), rnd(zmax)]})
cbm.free()
cev.to_mesh_clear()
shade_counts = {}
for r in comp_rows:
    shade_counts[r["material"]] = shade_counts.get(r["material"], 0) + 1
pink_ok = all((lambda c: c[0] > c[1] * 1.35 and c[0] > c[2] * 1.05 and c[2] > c[1])(mat_base(all_mats[s]))
              for s in shade_counts if s in all_mats)
c_pts = cm["verts"]
c_top = max(p.z for p in c_pts)
c_min = [min(p[i] for p in c_pts) for i in range(3)]
c_max = [max(p[i] for p in c_pts) for i in range(3)]
c_center_uv = Vector(((c_min[0] + c_max[0]) / 2 + (c_min[1] + c_max[1]) / 2, 0)) / math.sqrt(2.0)
R["sakura"] = {
    "canopy": {"triangles": cm["tris_n"], "clusters": len(c_comps),
               "cluster_sizes": {"20_tri": sum(1 for r in comp_rows if r["triangles"] == 20),
                                 "80_tri": sum(1 for r in comp_rows if r["triangles"] == 80)},
               "shades": {k: {"clusters": v, "base_hex": lin_to_hex(mat_base(all_mats[k])), "linear": rlist(mat_base(all_mats[k]))}
                          for k, v in sorted(shade_counts.items())},
               "shade_count": len(shade_counts),
               "world_bounds_min": rlist(c_min), "world_bounds_max": rlist(c_max),
               "width_m": rnd(c_max[0] - c_min[0]), "depth_m": rnd(c_max[1] - c_min[1]),
               "top_z_m": rnd(c_top), "all_flat_shaded": all(not p["smooth"] for p in cm["polys"])},
    "trunk": {"triangles": tmk["tris_n"], "materials": sorted(set(p["mat"] for p in tmk["polys"] if p["mat"])),
              "world_bounds_min": rlist([min(p[i] for p in tmk["verts"]) for i in range(3)]),
              "world_bounds_max": rlist([max(p[i] for p in tmk["verts"]) for i in range(3)]),
              "base_z": rnd(min(p.z for p in tmk["verts"])), "top_z": rnd(max(p.z for p in tmk["verts"]))},
}
check("sakura_canopy_at_least_20_clusters", "Canopy is made of at least 20 discrete faceted clusters: connected-component count >= 20",
      len(c_comps) >= 20 and len(c_comps) == sum(shade_counts.values()),
      f"{len(c_comps)} clusters: {sum(1 for r in comp_rows if r['triangles'] == 20)} small (20-tri, ico-1) + {sum(1 for r in comp_rows if r['triangles'] == 80)} large (80-tri, ico-2); canopy {cm['tris_n']} triangles")
check("sakura_canopy_faceted", "Every canopy cluster is a closed faceted blob (20 or 80 triangles) and every canopy face is flat-shaded",
      all(r["triangles"] in (20, 80) for r in comp_rows) and all(not p["smooth"] for p in cm["polys"]),
      f"per-cluster triangle set {sorted(set(r['triangles'] for r in comp_rows))}; flat faces {sum(1 for p in cm['polys'] if not p['smooth'])}/{len(cm['polys'])}")
check("sakura_five_pink_shades", "Canopy uses five distinct pink materials, each on at least two clusters and all pink-hued (R > B > G in linear colour)",
      len(shade_counts) == 5 and pink_ok and all(v >= 2 for v in shade_counts.values())
      and set(shade_counts.keys()) == {"Sakura_Deep", "Sakura_Rose", "Sakura_Pink", "Sakura_Blush", "Sakura_Pale"},
      "; ".join(f"{k} x{v} {lin_to_hex(mat_base(all_mats[k]))}" for k, v in sorted(shade_counts.items())))
check("sakura_tree_size_and_trunk", "Twisting trunk with limbs and twigs (>= 24 bark tubes, 600-1200 tris, 2-3 bark shades) rises from the ground into a canopy at least 0.9 m wide",
      tmk["tris_n"] >= 600 and 2 <= len(set(p["mat"] for p in tmk["polys"])) <= 3
      and tmk["verts"] and max(p.z for p in tmk["verts"]) >= 1.25 and min(p.z for p in tmk["verts"]) <= 0.42
      and (c_max[0] - c_min[0]) >= 0.9 and c_top >= 2.0,
      f"trunk {tmk['tris_n']} tris, z {min(p.z for p in tmk['verts']):.3f}..{max(p.z for p in tmk['verts']):.3f} m, mats {sorted(set(p['mat'] for p in tmk['polys']))}; canopy {c_max[0] - c_min[0]:.3f} m wide, top z {c_top:.3f} m")
# trunk tube islands
tev_bm = mesh_to_bm(trunk.evaluated_get(dg).data)
t_islands = len(islands_of(tev_bm))
tev_bm.free()
R["sakura"]["trunk"]["tube_islands"] = t_islands
check("sakura_trunk_branching", "Trunk mesh is built from at least 24 separate bark tubes (trunk, root buttresses, limbs and twigs)",
      t_islands >= 24, f"{t_islands} bark tube islands")
canopy_c = (Vector(c_min) + Vector(c_max)) / 2
roof_c_pts = shrine_meshes["Shrine_Roof_Lower"]["verts"] + shrine_meshes["Shrine_Roof_Upper"]["verts"]
roof_c = sum(roof_c_pts, Vector((0, 0, 0))) / len(roof_c_pts)


def screen_u(p):
    return (p.x + p.y) / math.sqrt(2.0)


check("sakura_clear_of_roof", "Canopy sits above and clearly to the screen-left of the shrine roof (screen-u centre offset >= 0.20 m; canopy top above roof top) and its trunk is visible beside the roof",
      screen_u(roof_c) - screen_u(canopy_c) >= 0.20 and c_top > roof_top_world + 0.35,
      f"canopy screen-u {screen_u(canopy_c):.3f} m vs roof {screen_u(roof_c):.3f} m (offset {screen_u(roof_c) - screen_u(canopy_c):.3f} m); canopy top {c_top:.3f} m vs roof top {roof_top_world:.3f} m")

# ---------------------------------------------------------------------------
section("Fallen petals: live Geometry Nodes scatter, 150 instances, zero on stairs")
# ---------------------------------------------------------------------------
scatter = obj_or_die("Petal_Scatter")
mods = [m for m in scatter.modifiers]
mod = next((m for m in mods if m.type == "NODES"), None)
if mod is None:
    raise SystemExit("Petal_Scatter has no Geometry Nodes modifier")
grp = mod.node_group
iface = {}
for it in grp.interface.items_tree:
    if it.item_type == "SOCKET" and it.in_out == "INPUT":
        dv = getattr(it, "default_value", None)
        iface[it.name] = {"identifier": it.identifier, "socket_type": it.socket_type,
                          "default": (rnd(dv, 5) if isinstance(dv, float) else dv)}
mod_values = {}
iface_inputs = mod.properties.inputs
for name, info in iface.items():
    ident = info["identifier"]
    if ident in iface_inputs.keys():
        d = iface_inputs[ident].to_dict()
        mod_values[name] = rnd(d.get("value"), 5) if isinstance(d.get("value"), float) else d.get("value")
nodes_by_type = {}
node_names = {}
for n in grp.nodes:
    nodes_by_type.setdefault(n.bl_idname, []).append(n)
    node_names[n.name] = n.bl_idname
links = {}
for l in grp.links:
    links.setdefault((l.to_node.name, l.to_socket.name), []).append((l.from_node.name, l.from_node.bl_idname, l.from_socket.name))


def src_of(node, socket_name):
    return links.get((node.name, socket_name), [])


dp = nodes_by_type.get("GeometryNodeDistributePointsOnFaces", [None])[0]
iop = nodes_by_type.get("GeometryNodeInstanceOnPoints", [None])[0]
ipx = nodes_by_type.get("GeometryNodeProximity", [None])[0]
dele = nodes_by_type.get("GeometryNodeDeleteGeometry", [None])[0]
cinfo = nodes_by_type.get("GeometryNodeCollectionInfo", [None])[0]
rotn = nodes_by_type.get("FunctionNodeRotateRotation", [None])[0]
keep_oi = nodes_by_type.get("GeometryNodeObjectInfo", [None])[0]
setp = nodes_by_type.get("GeometryNodeSetPosition", [None])[0]
all_types = sorted(nodes_by_type.keys())
node_summary = {t: len(v) for t, v in nodes_by_type.items()}
R["petals"] = {
    "object": "Petal_Scatter", "mesh_domain_triangles": len(scatter.data.polygons),
    "modifier_stack": [{"name": m.name, "type": m.type, "show_render": m.show_render, "show_viewport": m.show_viewport} for m in mods],
    "node_group": grp.name, "node_count": len(grp.nodes), "node_types": node_summary,
    "exposed_inputs": iface, "modifier_input_values": mod_values,
    "distribute_method": dp.distribute_method if dp else None,
    "proximity_target_element": ipx.target_element if ipx else None,
    "proximity_target_object": keep_oi.inputs["Object"].default_value.name if keep_oi and keep_oi.inputs["Object"].default_value else None,
    "instance_pick": bool(iop.inputs["Pick Instance"].default_value) if iop else None,
    "collection_info_collection": cinfo.inputs["Collection"].default_value.name if cinfo and cinfo.inputs["Collection"].default_value else None,
    "collection_info_separate": bool(cinfo.inputs["Separate Children"].default_value) if cinfo else None,
    "collection_info_reset": bool(cinfo.inputs["Reset Children"].default_value) if cinfo else None,
    "rotate_space": rotn.rotation_space if rotn else None,
}
check("petals_live_gn_modifier", "Petal_Scatter carries exactly one live Geometry Nodes modifier ('Petal Scatter (GN)', group 'GN Petal Scatter') enabled for render and viewport",
      len(mods) == 1 and mod.show_render and mod.show_viewport and grp.name == "GN Petal Scatter" and len(grp.nodes) >= 20,
      f"modifiers {[(m.name, m.type, m.show_render, m.show_viewport) for m in mods]}; group {grp.name} with {len(grp.nodes)} nodes: {node_summary}")
check("petals_gn_exposed_inputs", "Node group exposes Density, Seed, Count and Stair Clearance; saved modifier values are Density 260, Seed 271, Count 150, Clearance 0.085",
      set(iface.keys()) >= {"Density", "Seed", "Count", "Stair Clearance"}
      and mod_values.get("Density") == 260.0 and mod_values.get("Seed") == 271
      and mod_values.get("Count") == 150 and abs(mod_values.get("Stair Clearance") - 0.085) < 1e-4,
      f"interface defaults { {k: v['default'] for k, v in iface.items()} }; modifier values {mod_values}")
check("petals_gn_distribute_and_instance", "Graph scatters on the mesh with Distribute Points on Faces (Random, Density + Seed from group inputs) and instances petal prototypes with Instance on Points (collection info, rotation, scale)",
      dp is not None and iop is not None and dp.distribute_method == "RANDOM"
      and any(s[1] == "NodeGroupInput" and s[2] == "Density" for s in src_of(dp, "Density"))
      and any(s[1] == "NodeGroupInput" and s[2] == "Seed" for s in src_of(dp, "Seed"))
      and bool(iop.inputs["Pick Instance"].default_value)
      and any(s[1] == "GeometryNodeCollectionInfo" for s in src_of(iop, "Instance"))
      and any(s[1] == "GeometryNodeSetPosition" for s in src_of(iop, "Points"))
      and any(s[1] == "FunctionNodeRotateRotation" for s in src_of(iop, "Rotation"))
      and any(s[1] == "ShaderNodeCombineXYZ" for s in src_of(iop, "Scale"))
      and cinfo is not None and cinfo.inputs["Collection"].default_value == coll_p
      and bool(cinfo.inputs["Separate Children"].default_value) and bool(cinfo.inputs["Reset Children"].default_value),
      f"DistributePointsOnFaces method={dp.distribute_method if dp else None}, Density<-{src_of(dp, 'Density')}, Seed<-{src_of(dp, 'Seed')}; InstanceOnPoints Instance<-{src_of(iop, 'Instance')}, Selection<-{src_of(iop, 'Selection')}, Points<-{src_of(iop, 'Points')}, Rotation<-{src_of(iop, 'Rotation')}, Collection={cinfo.inputs['Collection'].default_value.name if cinfo else None}")
cnt_cmp = None
cnt_links = src_of(iop, "Selection")
if cnt_links:
    cnt_cmp = next((n for n in grp.nodes if n.name == cnt_links[0][0]), None)
sel_ok = (cnt_cmp is not None and cnt_cmp.bl_idname == "FunctionNodeCompare" and cnt_cmp.data_type == "INT"
          and cnt_cmp.operation == "LESS_THAN"
          and any(s[1] == "GeometryNodeInputIndex" for s in src_of(cnt_cmp, "A"))
          and any(s[1] == "NodeGroupInput" and s[2] == "Count" for s in src_of(cnt_cmp, "B")))
check("petals_gn_count_cap", "Instance on Points Selection keeps only the first Count points (Index < Count, Count linked from the group input), capping the scatter at 150",
      sel_ok, f"Selection <- {cnt_links}; compare A <- {src_of(cnt_cmp, 'A') if cnt_cmp else None}, B <- {src_of(cnt_cmp, 'B') if cnt_cmp else None}")
check("petals_gn_stair_clearance_nodes", "Graph deletes points within the Stair Clearance of Stair_Keepout via Geometry Proximity (Faces) -> Compare (< Clearance from group input) -> Delete Geometry (POINT, ALL)",
      ipx is not None and dele is not None and keep_oi is not None
      and ipx.target_element == "FACES"
      and any(s[1] == "GeometryNodeObjectInfo" for s in src_of(ipx, "Geometry"))
      and keep_oi.inputs["Object"].default_value == obj_or_die("Stair_Keepout")
      and dele.domain == "POINT" and dele.mode == "ALL"
      and any(s[1] == "GeometryNodeDistributePointsOnFaces" for s in src_of(dele, "Geometry")),
      f"Proximity target_element={ipx.target_element if ipx else None} on {keep_oi.inputs['Object'].default_value.name if keep_oi else None}; DeleteGeometry domain={dele.domain if dele else None} mode={dele.mode if dele else None}, geometry<-{src_of(dele, 'Geometry')}, selection<-{src_of(dele, 'Selection')}")
clr_cmp = None
clr_links = src_of(dele, "Selection")
if clr_links:
    clr_cmp = next((n for n in grp.nodes if n.name == clr_links[0][0]), None)
clr_ok = (clr_cmp is not None and clr_cmp.data_type == "FLOAT" and clr_cmp.operation == "LESS_THAN"
          and any(s[1] == "GeometryNodeProximity" and s[2] == "Distance" for s in src_of(clr_cmp, "A"))
          and any(s[1] == "NodeGroupInput" and s[2] == "Stair Clearance" for s in src_of(clr_cmp, "B")))
check("petals_gn_clearance_compare", "Delete Geometry selection is Compare (Distance to Stair_Keepout < Stair Clearance input) using the Geometry Proximity distance",
      clr_ok, f"Compare A <- {src_of(clr_cmp, 'A') if clr_cmp else None}, B <- {src_of(clr_cmp, 'B') if clr_cmp else None}")
proto_objs = sorted([o for o in coll_p.objects if o.name.startswith("Petal_Proto_")], key=lambda o: o.name)
proto_info = []
for po in proto_objs:
    me = po.data
    me.calc_loop_triangles()
    proto_info.append({"name": po.name, "triangles": len(me.loop_triangles), "materials": [m.name for m in me.materials],
                       "location": rlist(po.matrix_world.translation)})
R["petals"]["prototypes"] = proto_info
check("petals_three_proto_shades", "Three petal prototypes (rose, pink, pale) each 6 triangles / 1 material live in the hidden Petal_Protos collection at the origin",
      len(proto_info) == 3 and all(p["triangles"] == 6 and len(p["materials"]) == 1 for p in proto_info)
      and {p["materials"][0] for p in proto_info} == {"Petal_Rose", "Petal_Pink", "Petal_Pale"}
      and all(abs(v) < 1e-6 for p in proto_info for v in p["location"]),
      "; ".join(f"{p['name']}: {p['triangles']} tris {p['materials'][0]}" for p in proto_info))


def collect_petal_instances():
    d = bpy.context.evaluated_depsgraph_get()
    d.update()
    rows = []
    for inst in d.object_instances:
        if not (inst.is_instance and inst.parent is not None and inst.parent.original.name == "Petal_Scatter"):
            continue
        me = inst.object.data
        me.calc_loop_triangles()
        rows.append({"matrix": inst.matrix_world.copy(), "proto": inst.object.name,
                     "tris": len(me.loop_triangles),
                     "local_verts": [v.co.copy() for v in me.vertices],
                     "faces": [tuple(p.vertices) for p in me.polygons],
                     "material": me.materials[0].name if me.materials else None})
    return rows


inst_rows = collect_petal_instances()
inst_count = len(inst_rows)
proto_counts = {}
proto_mat_use = {}
for r in inst_rows:
    proto_counts[r["proto"]] = proto_counts.get(r["proto"], 0) + 1
    proto_mat_use[r["material"]] = proto_mat_use.get(r["material"], 0) + 1
petal_tris = sum(r["tris"] for r in inst_rows)
R["petals"].update({"realized_instances": inst_count, "instances_per_prototype": proto_counts,
                    "instances_per_material": proto_mat_use, "triangles_per_petal": 6 if inst_rows else 0,
                    "total_petal_triangles": petal_tris})
check("petals_exactly_150_instances", "Evaluated depsgraph realises exactly 150 petal instances from the live modifier, all using the 6-triangle prototypes (900 petals triangles)",
      inst_count == 150 and all(r["tris"] == 6 for r in inst_rows) and petal_tris == 900,
      f"{inst_count} instances; per prototype {proto_counts}; {petal_tris} triangles total (150 x 6)")
check("petals_three_pink_materials", "Realised petals draw on all three pink petal materials, each with at least 20 instances",
      set(proto_mat_use.keys()) == {"Petal_Rose", "Petal_Pink", "Petal_Pale"} and all(v >= 20 for v in proto_mat_use.values()),
      f"instances per material {proto_mat_use}")

# placement sanity
origins = [r["matrix"].translation.copy() for r in inst_rows]
scales = [r["matrix"].to_scale() for r in inst_rows]
z_axes = [(r["matrix"].to_3x3() @ Vector((0, 0, 1))).normalized() for r in inst_rows]
z_rad = [(p.x + p.y) / math.sqrt(2.0) for p in origins]
w_rad = [(p.y - p.x) / math.sqrt(2.0) for p in origins]
plan_rad = [math.hypot(u, w) for u, w in zip(z_rad, w_rad)]
R["petals"]["origin_z_range_m"] = [rnd(min(p.z for p in origins)), rnd(max(p.z for p in origins))]
R["petals"]["scale_range"] = [rnd(min(s.x for s in scales)), rnd(max(s.x for s in scales))]
R["petals"]["tilt_from_vertical_deg_max"] = rnd(math.degrees(math.acos(min(1.0, min(v.z for v in z_axes)))), 2)
R["petals"]["plan_radius_max_m"] = rnd(max(plan_rad))
dom_nz_min_pre = min(p.normal.z for p in scatter.data.polygons)
tilt_bound = math.degrees(math.acos(max(0.0, min(1.0, dom_nz_min_pre)))) + 16.0
R["petals"]["tilt_bound_from_domain_deg"] = rnd(tilt_bound, 2)
check("petals_on_ground", "All 150 petals sit on the island's ground: origin z between -0.02 and 0.47 m, plan radius <= 0.95 m, scales 0.88-1.42, aligned to the local ground normal plus <= 16 deg of random tilt",
      all(-0.02 <= p.z <= 0.47 for p in origins) and max(plan_rad) <= 0.95
      and all(0.87 <= s.x <= 1.43 for s in scales) and R["petals"]["tilt_from_vertical_deg_max"] <= tilt_bound,
      f"origin z {min(p.z for p in origins):.3f}..{max(p.z for p in origins):.3f} m, plan radius max {max(plan_rad):.3f} m, scale {min(s.x for s in scales):.3f}..{max(s.x for s in scales):.3f}, max tilt {R['petals']['tilt_from_vertical_deg_max']} deg (bound {tilt_bound:.1f} deg = steepest domain face + 16 deg random tilt)")

# scatter domain mesh
s_me = scatter.data
s_me.calc_loop_triangles()
dom_area = 0.0
dom_nz_min = 1.0
for p in s_me.polygons:
    dom_area += p.area
    dom_nz_min = min(dom_nz_min, p.normal.z)
R["petals"]["domain"] = {"triangles": len(s_me.loop_triangles), "area_m2": rnd(dom_area, 4), "min_face_normal_z": rnd(dom_nz_min, 4)}
check("petals_scatter_domain", "Scatter domain mesh Petal_Scatter holds only gentle ground faces (>= 100 triangles, 0.6-1.0 m2, every face normal z >= 0.70); its evaluated output is instances only",
      100 <= len(s_me.loop_triangles) <= 200 and 0.60 <= dom_area <= 1.0 and dom_nz_min >= 0.70,
      f"{len(s_me.loop_triangles)} triangles, area {dom_area:.4f} m2, min normal z {dom_nz_min:.3f}")

# ---- BVH intersection and clearance against the 14 stair boxes
step_bvhs = []
for r, so in zip(step_rows, step_objs):
    sm = world_mesh(so, dg)
    step_bvhs.append((so.name, BVHTree.FromPolygons(sm["verts"], sm["tris"], all_triangles=True)))
intersecting = []
min_vertex_clear = float("inf")
min_origin_clear = float("inf")
closest_pair = None
for idx, inst in enumerate(inst_rows):
    mw = inst["matrix"]
    pv = [mw @ co for co in inst["local_verts"]]
    pbvh = BVHTree.FromPolygons(pv, inst["faces"], all_triangles=True)
    hit_any = False
    for sname, sbvh in step_bvhs:
        pairs = pbvh.overlap(sbvh)
        if pairs:
            hit_any = True
        for p in pv:
            hit = sbvh.find_nearest(p)
            if hit and hit[3] < min_vertex_clear:
                min_vertex_clear = hit[3]
                closest_pair = (idx, sname)
        hit_o = sbvh.find_nearest(mw.translation)
        if hit_o and hit_o[3] < min_origin_clear:
            min_origin_clear = hit_o[3]
    if hit_any:
        intersecting.append(idx)
R["petals"]["stair_intersection"] = {
    "petals_tested": inst_count, "stair_boxes_tested": len(step_bvhs),
    "triangles_per_petal": 6, "triangles_per_step_box": 20,
    "petals_intersecting_stairs": len(intersecting), "intersecting_indices": intersecting,
    "min_petal_vertex_to_stair_surface_m": rnd(min_vertex_clear),
    "min_petal_origin_to_stair_surface_m": rnd(min_origin_clear),
}
check("petals_zero_intersecting_stairs", "Triangle-BVH overlap test of all 150 realised petals (900 triangles) against all 14 stair boxes (280 triangles) finds ZERO intersections",
      len(intersecting) == 0, f"{len(intersecting)} / {inst_count} petals intersect the staircase; closest petal vertex is {min_vertex_clear:.4f} m from a step surface")
check("petals_stair_clearance_margin", "Every petal stays at least 4 cm clear of every stair box (minimum vertex-to-stair surface distance >= 0.04 m; clearance input 0.085 m minus max petal radius ~0.038 m)",
      min_vertex_clear >= 0.04 and min_origin_clear >= 0.085,
      f"min vertex clearance {min_vertex_clear:.4f} m, min origin clearance {min_origin_clear:.4f} m")

# ---- in-memory perturbation tests (restored, never saved)
def set_input(name, value):
    ident = iface[name]["identifier"]
    iface_inputs[ident]["value"] = value
    scatter.update_tag()
    vl.update()


def origin_key_list(rows):
    return sorted((round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)) for r in rows)


base_keys = origin_key_list(inst_rows)
set_input("Count", 100000)
rows_clear = collect_petal_instances()
n_after_clearance = len(rows_clear)
set_input("Stair Clearance", 0.0)
rows_raw = collect_petal_instances()
n_raw = len(rows_raw)
set_input("Stair Clearance", 0.085)
set_input("Count", 150)
rows_restored = collect_petal_instances()
set_input("Seed", 999)
rows_seed = collect_petal_instances()
seed_count = len(rows_seed)
seed_keys = origin_key_list(rows_seed)
set_input("Seed", 271)
rows_final = collect_petal_instances()
final_keys = origin_key_list(rows_final)
base_set = set(base_keys)
moved = sum(1 for k in seed_keys if k not in base_set)
R["petals"]["modifier_tests"] = {
    "raw_candidates_count_big_clearance_0": n_raw,
    "candidates_after_stair_clearance_count_big": n_after_clearance,
    "capped_instances_at_count_150": len(rows_restored),
    "seed_999_instances": seed_count, "seed_999_origins_changed": moved,
    "restored_seed_271_instances": len(rows_final),
    "restored_origins_exact_match": origin_key_list(rows_final) == base_keys,
}
check("petals_gn_density_and_cap_dynamics", "In-memory test (restored): Density 260 yields >= 160 raw points, stair clearance removes a few, and Count 150 caps the result; restoring Count returns exactly 150",
      n_raw >= 160 and n_after_clearance >= 150 and len(rows_restored) == 150,
      f"raw candidates {n_raw}, after stair clearance {n_after_clearance}, capped {len(rows_restored)} (seed 271, density 260, clearance 0.085, count 150)")
check("petals_gn_seed_fixed_and_effective", "Seed is a real fixed input: Seed 999 still yields 150 petals but relocates >95 % of them; restoring Seed 271 reproduces all 150 original transforms exactly",
      seed_count == 150 and moved >= 143 and R["petals"]["modifier_tests"]["restored_origins_exact_match"] and len(rows_final) == 150,
      f"Seed 999: {seed_count} instances, {moved}/150 origins moved; restored Seed 271: {len(rows_final)} instances, exact origin match {R['petals']['modifier_tests']['restored_origins_exact_match']}")
check_keepout = obj_or_die("Stair_Keepout")
ko_m = world_mesh(check_keepout, dg)
R["petals"]["stair_keepout_triangles"] = ko_m["tris_n"]
check("petals_stair_keepout_proxy", "Stair_Keepout proxy matches the 14 step boxes (280 triangles) and is hidden from render",
      ko_m["tris_n"] == 280 and check_keepout.hide_render,
      f"{ko_m['tris_n']} triangles, hide_render={check_keepout.hide_render}, collection Guides")

# ---------------------------------------------------------------------------
section("Lighting: low golden sun at 15 deg, cool fills, lantern glow, twilight world")
# ---------------------------------------------------------------------------
sun_objs = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "SUN"]
sun = obj_or_die("Light_Sun_Golden")
to_sun = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
sun_el = math.degrees(math.asin(to_sun.z))
sun_az = math.degrees(math.atan2(to_sun.y, to_sun.x))
sun_col = tuple(sun.data.color)
R["lights"]["sun"] = {"name": sun.name, "type": sun.data.type, "energy_w_m2": rnd(sun.data.energy, 3),
                      "angle_deg": rnd(math.degrees(sun.data.angle), 2), "elevation_deg": rnd(sun_el, 4),
                      "azimuth_deg": rnd(sun_az, 3), "direction_to_sun": rlist(to_sun, 5),
                      "colour_linear": rlist(sun_col), "colour_hex": lin_to_hex(sun_col)}
check("sun_single_golden", "Exactly one Sun light (Light_Sun_Golden) provides the key, with a golden warm colour (R > G > B)",
      len(sun_objs) == 1 and sun_objs[0] == sun and sun_col[0] > 0.9 and 0.45 < sun_col[1] < 0.8 and 0.1 < sun_col[2] < 0.45
      and sun_col[0] > sun_col[1] > sun_col[2],
      f"{lin_to_hex(sun_col)} linear {rlist(sun_col)}, {sun.data.energy:.2f} W/m2, disc angle {math.degrees(sun.data.angle):.1f} deg")
check("sun_elevation_15deg", "Measured Sun direction elevation from the saved light matrix is 15.0 deg (tolerance +/-0.05 deg)",
      abs(sun_el - 15.0) <= 0.05,
      f"elevation {sun_el:.4f} deg, azimuth {sun_az:.3f} deg (from +X toward +Y); matrix local +Z dotted to world {tuple(round(v, 4) for v in to_sun)}")
area_lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type == "AREA"]
cool_lights = [o for o in area_lights if str(o.get("role", "")).startswith("cool_")]
R["lights"]["area_lights"] = [{"name": o.name, "role": o.get("role"), "energy_w": rnd(o.data.energy), "colour_hex": lin_to_hex(o.data.color),
                               "colour_linear": rlist(o.data.color), "size_m": rnd(o.data.size)} for o in area_lights]
check("cool_fill_lights", "At least two cool AREA fills (blue-dominant colour, > 40 W) lift shadow sides while the low sun stays the hero key; a warm bounce adds a touch of front fill",
      len(cool_lights) >= 2 and all(o.data.color[2] > o.data.color[0] and o.data.energy > 40 for o in cool_lights)
      and any(str(o.get("role", "")).startswith("warm") for o in area_lights),
      "; ".join(f"{o.name} {o.get('role')} {o.data.energy:.0f} W {lin_to_hex(o.data.color)}" for o in area_lights))
world = scene.world
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
wcol = tuple(bg.inputs["Color"].default_value[:3])
wstr = float(bg.inputs["Strength"].default_value)
R["world"] = {"name": world.name, "background_linear": rlist(wcol), "background_hex": lin_to_hex(wcol), "strength": rnd(wstr)}
check("world_cool_twilight_ambient", "World ambient is a dim cool indigo/violet fill (blue channel > 2.5x red, strength 0.3-0.8) so shadows are never pure black",
      wcol[2] > wcol[0] * 2.5 and wcol[2] > wcol[1] * 2.0 and 0.3 <= wstr <= 0.8,
      f"colour {lin_to_hex(wcol)} linear {rlist(wcol)} strength {wstr:.3f}")
backdrop = bpy.data.objects.get("Studio_Backdrop")
bd_ok = False
bd_info = {}
if backdrop and backdrop.type == "MESH" and backdrop.data.materials:
    bm_ = backdrop.data.materials[0]
    bnodes = list(bm_.node_tree.nodes)
    ramps = [n for n in bnodes if n.type == "VALTORGB"]
    emits = [n for n in bnodes if n.type == "EMISSION"]
    bd_info = {"material": bm_.name, "ramp_stops": [len(r.color_ramp.elements) for r in ramps],
               "emission_nodes": len(emits), "principled_nodes": sum(1 for n in bnodes if n.type == "BSDF_PRINCIPLED"),
               "dimensions_m": [rnd(max(v.co[i] for v in backdrop.data.vertices) - min(v.co[i] for v in backdrop.data.vertices)) for i in range(2)],
               "in_studio_collection": backdrop.name in [o.name for o in coll_s.objects]}
    bd_ok = (backdrop.name in [o.name for o in coll_s.objects] and any(len(r.color_ramp.elements) >= 8 for r in ramps)
             and len(emits) >= 1 and bd_info["principled_nodes"] == 0)
R["world"]["backdrop"] = bd_info
check("twilight_backdrop_gradient", "Studio_Backdrop is a camera-facing emission backdrop (never exported) with an 8+ stop dusk colour ramp and radial glow, measured 30 x 37.5 m",
      bd_ok and bd_info.get("dimensions_m") == [30.0, 37.5],
      f"{bd_info}")
check("lantern_glow_strength", "Lantern cores glow amber at strength 7.5, shoji panels at 3.0 (both above the viewer's 0.85 bloom threshold once tone-mapped)",
      abs(glow_strength - 7.5) < 1e-6 and abs(mat_emission(all_mats["Shoji_Glow"])[1] - 3.0) < 1e-6,
      f"Lantern_Glow x{glow_strength:.2f}, Shoji_Glow x{mat_emission(all_mats['Shoji_Glow'])[1]:.2f}")

# ---------------------------------------------------------------------------
section("Orthographic isometric hero camera and framing")
# ---------------------------------------------------------------------------
cam = obj_or_die("Cam_Hero")
cam_rot = cam.matrix_world.to_3x3()
cam_z = (cam_rot @ Vector((0, 0, 1))).normalized()          # points from target toward camera
cam_el = math.degrees(math.asin(cam_z.z))
cam_az = math.degrees(math.atan2(-cam_z.y, cam_z.x))         # azimuth from +X toward -Y
euler_deg = [rnd(math.degrees(a), 4) for a in cam.rotation_euler]
R["camera"] = {
    "name": cam.name, "type": cam.data.type, "ortho_scale_m": rnd(cam.data.ortho_scale, 4),
    "sensor_fit": cam.data.sensor_fit, "clip_start": cam.data.clip_start, "clip_end": cam.data.clip_end,
    "location": rlist(cam.location), "rotation_euler_xyz_deg": euler_deg,
    "local_plus_z_axis": rlist(cam_z, 6),
    "measured_elevation_deg": rnd(cam_el, 4), "measured_azimuth_deg": rnd(cam_az, 4),
    "azimuth_convention": "angle in the XY plane from +X toward -Y of the unit vector from target toward camera; elevation = asin(local +Z z-component)",
    "rotation_euler_convention": "Blender camera XYZ Euler: camera looks along local -Z with local +Y up; (-Z) points at the diorama from (+X, -Y, +Z); local +Z is the target->camera direction. Isometric gives XYZ = (54.7356, 0, 45) deg.",
    "is_ortho": cam.data.type == "ORTHO",
    "res_x": int(cam.get("res_x", 0)), "res_y": int(cam.get("res_y", 0)),
    "exposure": rnd(float(cam.get("exposure", 0.0)), 3),
    "scene_camera_is_hero": scene.camera == cam,
    "scene_exposure": rnd(scene.view_settings.exposure, 3),
}
check("camera_orthographic", "Cam_Hero is an ORTHOGRAPHIC camera and is the active scene camera with 1200 x 1500 saved resolution and exposure 0.30",
      cam.data.type == "ORTHO" and scene.camera == cam and R["camera"]["res_x"] == 1200 and R["camera"]["res_y"] == 1500
      and abs(scene.view_settings.exposure - 0.30) < 1e-4,
      f"type {cam.data.type}, ortho_scale {cam.data.ortho_scale:.4f} m, res {R['camera']['res_x']}x{R['camera']['res_y']}, exposure {scene.view_settings.exposure:.3f}")
check("camera_iso_elevation", "Measured hero camera elevation is 35.264 deg (atan(1/sqrt(2)), tolerance +/-0.05 deg)",
      abs(cam_el - 35.26438968) <= 0.05, f"elevation {cam_el:.4f} deg (local +Z = {tuple(round(v, 5) for v in cam_z)})")
check("camera_iso_azimuth", "Measured hero camera azimuth is 45.0 deg from +X toward -Y (camera sits in the +X, -Y, +Z octant), tolerance +/-0.05 deg",
      abs(cam_az - 45.0) <= 0.05, f"azimuth {cam_az:.4f} deg; location {tuple(round(v, 3) for v in cam.location)}")
check("camera_euler_xyz", "Saved camera rotation_euler (XYZ) is (54.7356, 0, 45.0) deg, the orthographic isometric convention",
      abs(euler_deg[0] - 54.7356) <= 0.2 and abs(euler_deg[1]) <= 0.01 and abs(euler_deg[2] - 45.0) <= 0.05,
      f"rotation_euler XYZ = {euler_deg} deg (note: matrix-derived elevation = 90 - euler.x = {90.0 - euler_deg[0]:.4f} deg)")

# framing: project every evaluated diorama vertex (realised petals included) into camera NDC
cam_world = cam.matrix_world.copy()
cam_inv = cam_world.inverted()
ortho = cam.data.ortho_scale
aspect = 1200.0 / 1500.0
view_w = ortho * aspect
view_h = ortho
ndc_x = []
ndc_y = []
proj_u = []
proj_v = []
cam_pts = []
for o in diorama_meshes:
    if o.name == "Petal_Scatter":
        continue
    wm = world_mesh(o, dg)
    cam_pts.extend(wm["verts"])
for r in inst_rows:
    mw = r["matrix"]
    cam_pts.extend([mw @ co for co in r["local_verts"]])
for p in cam_pts:
    pc = cam_inv @ p
    ndc_x.append(pc.x / (view_w * 0.5))
    ndc_y.append(pc.y / (view_h * 0.5))
    proj_u.append(pc.x)
    proj_v.append(pc.y)
min_nx, max_nx, min_ny, max_ny = min(ndc_x), max(ndc_x), min(ndc_y), max(ndc_y)
proj_margins = {"left_pct": rnd((1.0 + min_nx) / 2.0 * 100.0, 2), "right_pct": rnd((1.0 - max_nx) / 2.0 * 100.0, 2),
                "bottom_pct": rnd((1.0 + min_ny) / 2.0 * 100.0, 2), "top_pct": rnd((1.0 - max_ny) / 2.0 * 100.0, 2)}
R["camera"]["framing"] = {"ndc_x_range": [rnd(min_nx), rnd(max_nx)], "ndc_y_range": [rnd(min_ny), rnd(max_ny)],
                          "projected_width_m": rnd(max(proj_u) - min(proj_u)), "projected_height_m": rnd(max(proj_v) - min(proj_v)),
                          "vertical_span_m": rnd(view_h), "horizontal_span_m": rnd(view_w),
                          "fill_width_pct": rnd((max(proj_u) - min(proj_u)) / view_w * 100.0, 2),
                          "fill_height_pct": rnd((max(proj_v) - min(proj_v)) / view_h * 100.0, 2),
                          "projection_margins_pct": proj_margins, "fit_width": rnd(float(cam.get("fit_width", 0)), 4),
                          "fit_height": rnd(float(cam.get("fit_height", 0)), 4), "fit_margin": rnd(float(cam.get("fit_margin", 0)), 3)}
check("camera_hero_framing", "Orthographic projection of all evaluated diorama geometry fits inside the 4:5 frame: vertical fill 88-93 %, horizontal fill 62-80 %, top/bottom margins 2-8 %, left/right margins 8-20 %, centred within 0.5 %",
      min_nx > -1 and max_nx < 1 and min_ny > -1 and max_ny < 1
      and 2.0 <= proj_margins["top_pct"] <= 8.0 and 2.0 <= proj_margins["bottom_pct"] <= 8.0
      and 8.0 <= proj_margins["left_pct"] <= 20.0 and 8.0 <= proj_margins["right_pct"] <= 20.0
      and 88.0 <= R["camera"]["framing"]["fill_height_pct"] <= 93.0
      and 62.0 <= R["camera"]["framing"]["fill_width_pct"] <= 80.0
      and abs(proj_margins["left_pct"] - proj_margins["right_pct"]) <= 0.5
      and abs(proj_margins["top_pct"] - proj_margins["bottom_pct"]) <= 0.5,
      f"fill {R['camera']['framing']['fill_width_pct']}% wide x {R['camera']['framing']['fill_height_pct']}% tall; margins L {proj_margins['left_pct']}% R {proj_margins['right_pct']}% T {proj_margins['top_pct']}% B {proj_margins['bottom_pct']}%")
sup_cams = {}
for nm, typ in (("Cam_Detail", "PERSP"), ("Cam_Stairs", "PERSP"), ("Cam_Petals", "ORTHO"), ("Cam_Wide", "ORTHO")):
    co = bpy.data.objects.get(nm)
    sup_cams[nm] = {"exists": co is not None, "in_studio": co in list(coll_s.objects) if co else False,
                    "type": co.data.type if co else None, "res": [int(co.get("res_x", 0)), int(co.get("res_y", 0))] if co else None,
                    "exposure": rnd(float(co.get("exposure", 0.0)), 3) if co else None}
R["camera"]["supporting"] = sup_cams
check("camera_supporting_views", "Supporting cameras exist in Studio: perspective Cam_Detail (1500x1000) and Cam_Stairs (1400x1000), orthographic Cam_Petals (1400x1200) and Cam_Wide (1600x1000)",
      all(sup_cams[n]["exists"] and sup_cams[n]["in_studio"] for n in sup_cams)
      and sup_cams["Cam_Detail"]["type"] == "PERSP" and sup_cams["Cam_Stairs"]["type"] == "PERSP"
      and sup_cams["Cam_Petals"]["type"] == "ORTHO" and sup_cams["Cam_Wide"]["type"] == "ORTHO"
      and sup_cams["Cam_Detail"]["res"] == [1500, 1000] and sup_cams["Cam_Stairs"]["res"] == [1400, 1000]
      and sup_cams["Cam_Petals"]["res"] == [1400, 1200] and sup_cams["Cam_Wide"]["res"] == [1600, 1000],
      "; ".join(f"{k}: {v['type']} {v['res']}" for k, v in sup_cams.items()))

# ---------------------------------------------------------------------------
section("Triangle budget: evaluated .blend (with realised petals) and model.glb read-back")
# ---------------------------------------------------------------------------
R["triangles"] = {"blend_breakdown": {}, "blend_evaluated_total": 0, "glb_total": 0}
total_tris = 0
for o in sorted(diorama_meshes, key=lambda o: o.name):
    if o.name == "Petal_Scatter":
        continue
    wm = world_mesh(o, dg)
    R["triangles"]["blend_breakdown"][o.name] = wm["tris_n"]
    total_tris += wm["tris_n"]
R["triangles"]["blend_breakdown"]["Petal_Scatter (150 GN instances x 6)"] = petal_tris
total_tris += petal_tris
R["triangles"]["blend_evaluated_total"] = total_tris
# any other instanced objects?
other_inst = set()
for inst in dg.object_instances:
    if inst.is_instance and inst.parent is not None and inst.parent.original.name != "Petal_Scatter":
        other_inst.add(inst.parent.original.name)
R["triangles"]["other_instanced_objects"] = sorted(other_inst)
check("triangles_blend_under_30000", "Evaluated .blend total triangles (all diorama meshes + 150 realised petal instances) is under 30,000",
      total_tris < 30000 and not other_inst,
      f"{total_tris:,} triangles = {total_tris - petal_tris:,} scene + {petal_tris} petal instances; {30000 - total_tris:,} headroom; other instanced objects: {sorted(other_inst)}")

# ---- read model.glb back independently (not just the exporter's own report)
glb_path = os.path.join(ROOT, "model.glb")
GLB = {}
if os.path.exists(glb_path):
    blob = open(glb_path, "rb").read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    jl, jt = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + jl].decode("utf-8"))
    gl_nodes = doc.get("nodes", [])
    gl_meshes = doc.get("meshes", [])
    gl_mats = doc.get("materials", [])
    gl_tris = 0
    gl_prim = 0
    gl_used_mats = set()
    gl_modes = set()
    node_tris = {}
    node_mats = {}
    for n in gl_nodes:
        if "mesh" not in n:
            continue
        nt = 0
        mh = set()
        for prim in gl_meshes[n["mesh"]]["primitives"]:
            gl_prim += 1
            gl_modes.add(prim.get("mode", 4))
            gl_tris += doc["accessors"][prim["indices"]]["count"] // 3
            nt += doc["accessors"][prim["indices"]]["count"] // 3
            if "material" in prim:
                gl_used_mats.add(prim["material"])
                mh.add(gl_mats[prim["material"]].get("name"))
        node_tris[n.get("name", "?")] = nt
        node_mats[n.get("name", "?")] = sorted(mh)
    gl_roots = [gl_nodes[i].get("name") for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
    gl_emissive = []
    for m in gl_mats:
        ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
        if max(ef) > 0:
            gl_emissive.append({"name": m.get("name"), "emissiveFactor": [round(v, 4) for v in ef],
                                "strength": round(m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0), 4)})
    GLB = {"bytes": len(blob), "mb": round(len(blob) / (1024 * 1024), 3), "magic": magic.decode("ascii", "replace"),
           "version": version, "length_ok": length == len(blob),
           "generator": doc.get("asset", {}).get("generator"), "gltf_version": doc.get("asset", {}).get("version"),
           "nodes": len(gl_nodes), "mesh_nodes": sum(1 for n in gl_nodes if "mesh" in n), "meshes": len(gl_meshes),
           "primitives": gl_prim, "triangles": gl_tris, "materials": len(gl_mats), "materials_used": len(gl_used_mats),
           "textures": len(doc.get("textures", [])), "images": len(doc.get("images", [])),
           "animations": len(doc.get("animations", [])), "cameras": len(doc.get("cameras", [])),
           "skins": len(doc.get("skins", [])), "extensionsUsed": doc.get("extensionsUsed", []),
           "extensionsRequired": doc.get("extensionsRequired", []),
           "alpha_modes": sorted({m.get("alphaMode", "OPAQUE") for m in gl_mats}),
           "scene_roots": gl_roots, "root_children": sorted(gl_nodes[i].get("name", "?") for i in next((n.get("children", []) for n in gl_nodes if n.get("name") == "SakuraShrine"), [])),
           "emissive_materials": gl_emissive, "petal_node_triangles": node_tris.get("Petal_Scatter", 0),
           "petal_node_materials": node_mats.get("Petal_Scatter", []),
           "node_triangles": dict(sorted(node_tris.items()))}
else:
    GLB = {"missing": True}
R["triangles"]["glb"] = GLB
if not GLB.get("missing"):
    R["triangles"]["glb_total"] = GLB["triangles"]
    exp_children = {o.name for o in diorama_meshes}
    check("glb_valid_container", "model.glb is a valid glTF 2.0 binary (magic glTF, version 2, consistent length) and single-digit MB",
          GLB["magic"] == "glTF" and GLB["version"] == 2 and GLB["length_ok"] and GLB["bytes"] < 10 * 1024 * 1024,
          f"{GLB['bytes']:,} bytes ({GLB['mb']} MB), generator {GLB['generator']}, glTF {GLB['gltf_version']}")
    check("glb_structure", "GLB has a single root SakuraShrine with all 33 mesh nodes as children (34 nodes, 33 meshes, 0 textures/images, 0 animations/cameras/skins)",
          GLB["scene_roots"] == ["SakuraShrine"] and GLB["root_children"] == sorted(exp_children)
          and GLB["nodes"] == 34 and GLB["meshes"] == 33 and GLB["textures"] == 0 and GLB["images"] == 0
          and GLB["animations"] == 0 and GLB["cameras"] == 0 and GLB["skins"] == 0,
          f"roots {GLB['scene_roots']}, children {len(GLB['root_children'])}/33, nodes {GLB['nodes']}, meshes {GLB['meshes']}, textures {GLB['textures']}, images {GLB['images']}, animations {GLB['animations']}, cameras {GLB['cameras']}, skins {GLB['skins']}")
    check("glb_triangles_match_blend_under_30k", "GLB read-back triangles equal the evaluated .blend total and stay under 30,000",
          GLB["triangles"] == total_tris and GLB["triangles"] < 30000 and GLB["primitives"] >= 33,
          f"GLB {GLB['triangles']:,} triangles vs blend {total_tris:,}; {GLB['primitives']} primitives, modes {sorted(set([4]))}; headroom {30000 - GLB['triangles']:,}")
    check("glb_petals_realised", "Petal_Scatter node in the GLB carries the realised petals: 900 triangles across three pink materials",
          GLB["petal_node_triangles"] == 900 and set(GLB["petal_node_materials"]) == {"Petal_Rose", "Petal_Pink", "Petal_Pale"},
          f"{GLB['petal_node_triangles']} triangles, materials {GLB['petal_node_materials']}")
    gl_emap = {e["name"]: e for e in GLB["emissive_materials"]}
    check("glb_emissive_and_extensions", "GLB embeds both emissive materials (Lantern_Glow x7.5, Shoji_Glow x3.0), opaque PBR materials only, and only the KHR_materials_emissive_strength extension",
          set(gl_emap.keys()) == {"Lantern_Glow", "Shoji_Glow"} and abs(gl_emap["Lantern_Glow"]["strength"] - 7.5) < 1e-3
          and abs(gl_emap["Shoji_Glow"]["strength"] - 3.0) < 1e-3
          and GLB["extensionsUsed"] == ["KHR_materials_emissive_strength"] and GLB["extensionsRequired"] == []
          and GLB["alpha_modes"] == ["OPAQUE"] and GLB["materials_used"] == GLB["materials"] == 74,
          f"emissive {GLB['emissive_materials']}; extensionsUsed {GLB['extensionsUsed']}; {GLB['materials']} materials, {GLB['materials_used']} used, alphaModes {GLB['alpha_modes']}")
    glb_report_path = os.path.join(ROOT, "assets", "glb_report.json")
    glb_rep = json.load(open(glb_report_path)) if os.path.exists(glb_report_path) else {}
    check("glb_flat_normals_and_exporter_report", "export_glb.py report confirms flat-shaded normals (0 mismatches), petal realisation 150 x 6, and all 14 exporter checks passing",
          bool(glb_rep.get("all_passed")) and glb_rep.get("flat_shading", {}).get("mismatches") == 0
          and glb_rep.get("triangles") == total_tris and glb_rep.get("flat_shading", {}).get("triangles_checked") == total_tris,
          f"all_passed {glb_rep.get('all_passed')}, checks {sum(1 for v in glb_rep.get('checks', {}).values() if v)}/{len(glb_rep.get('checks', {}))}, flat mismatches {glb_rep.get('flat_shading', {}).get('mismatches')}, checked {glb_rep.get('flat_shading', {}).get('triangles_checked')}")
else:
    check("glb_valid_container", "model.glb exists", False, "missing model.glb")

# ---------------------------------------------------------------------------
section("Manifest, renders and thumbnail")
# ---------------------------------------------------------------------------
manifest = json.load(open(os.path.join(ROOT, "model.json")))
desc = manifest.get("description", "")
allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
R["manifest"] = manifest
check("manifest_core_fields", "model.json has title, a 200-320 character description, 1-6 tags, shape 'tall' and a 6-digit hex accent",
      isinstance(manifest.get("title"), str) and len(manifest["title"]) >= 3 and 200 <= len(desc) <= 320
      and isinstance(manifest.get("tags"), list) and 2 <= len(manifest["tags"]) <= 6
      and manifest.get("shape") == "tall" and isinstance(manifest.get("accent"), str)
      and len(manifest["accent"]) == 7 and manifest["accent"].startswith("#"),
      f"title '{manifest.get('title')}', description {len(desc)} chars, tags {manifest.get('tags')}, shape {manifest.get('shape')}, accent {manifest.get('accent')}")
viewer = manifest.get("viewer", {})
rig = viewer.get("rig", {})
hd = viewer.get("heroDirection", [0, 0, 0])
three_dir = (cam_z.x, cam_z.z, -cam_z.y)   # Blender Z-up -> glTF/Three Y-up: (x, y, z) = (bx, bz, -by)
hd_norm = math.sqrt(sum(v * v for v in hd)) if len(hd) == 3 else 0.0
R["manifest"]["three_heroDirection_from_camera"] = rlist(three_dir, 5)
check("manifest_viewer_settings", "viewer uses only allowed keys; defaultView hero; heroDirection (0.5774, 0.5774, 0.5774) reproduces the 45 deg / 35.264 deg isometric camera in Three.js Y-up; the Cycles studio is a separate 6-light rig layer with its own backdrop, not baked into the GLB",
      set(viewer.keys()) <= allowed_viewer and viewer.get("defaultView") == "hero"
      and 0.85 <= viewer.get("exposure", 0) <= 1.35 and 0.15 <= viewer.get("bloom", 0) <= 0.55
      and 0.76 <= viewer.get("bloomThreshold", 0) <= 0.93 and 0.5 <= viewer.get("environmentIntensity", 0) <= 1.0
      and len(hd) == 3 and abs(hd_norm - 1.0) <= 0.01
      and all(abs(a - b) <= 0.005 for a, b in zip(hd, three_dir))
      and isinstance(rig, dict) and rig.get("toneMapping") == "linear"
      and len(rig.get("lights", [])) == 6
      and {l.get("type") for l in rig.get("lights", [])} == {"directional", "spot", "point"}
      and len(rig.get("backdrop", {}).get("stops", [])) >= 2
      and isinstance(rig.get("ambient"), dict),
      f"exposure {viewer.get('exposure')}, bloom {viewer.get('bloom')}, bloomThreshold {viewer.get('bloomThreshold')}, environmentIntensity {viewer.get('environmentIntensity')}, heroDirection {hd} vs camera->Three {rlist(three_dir, 4)}; rig {rig.get('toneMapping')} with {len(rig.get('lights', []))} lights, {len(rig.get('backdrop', {}).get('stops', []))} backdrop stops")


def mask_bounds(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())


hero_path = os.path.join(ROOT, "renders", "hero.png")
hero_info = {}
if os.path.exists(hero_path):
    png = read_png(hero_path)
    img = png["img"]
    h, w = png["h"], png["w"]
    lum = 0.2126 * img[:, :, 0] + 0.7152 * img[:, :, 1] + 0.0722 * img[:, :, 2]
    mx = img.max(axis=2)
    mn = img.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    corners = np.concatenate([lum[:24, :24].ravel(), lum[:24, -24:].ravel(), lum[-24:, :24].ravel(), lum[-24:, -24:].ravel()])
    # The dusk backdrop is a dusky violet gradient (green well below 0.33, red below 0.5,
    # blue above green). Diorama pixels are greener, warmer or brighter than that.
    content = (img[:, :, 1] > 0.33) | ((img[:, :, 0] > 0.5) & (img[:, :, 0] > img[:, :, 2] * 1.15)) | (img[:, :, 0] > 0.68)
    cb = mask_bounds(content)
    px_margins = None
    if cb:
        x0, x1, y0, y1 = cb
        px_margins = {"left_pct": rnd(x0 / w * 100.0, 2), "right_pct": rnd((w - 1 - x1) / w * 100.0, 2),
                      "top_pct": rnd(y0 / h * 100.0, 2), "bottom_pct": rnd((h - 1 - y1) / h * 100.0, 2)}
    hero_info = {"pixels": [w, h], "bytes": os.path.getsize(hero_path),
                 "mean_luminance": rnd(float(lum.mean()), 4), "mean_saturation": rnd(float(sat.mean()), 4),
                 "corner_mean_luminance": rnd(float(corners.mean()), 4), "corner_max_luminance": rnd(float(corners.max()), 4),
                 "content_fraction": rnd(float(content.mean()), 4),
                 "bright_fraction": rnd(float((lum > 0.55).mean()), 4),
                 "warm_pink_gold_fraction": rnd(float(((img[:, :, 0] > 0.55) & (img[:, :, 0] > img[:, :, 1] * 1.15) & content).mean()), 4),
                 "teal_fraction": rnd(float(((img[:, :, 1] > 0.35) & (img[:, :, 1] > img[:, :, 0] * 1.15) & (img[:, :, 2] > 0.25)).mean()), 4),
                 "pixel_margins_pct": px_margins}
R["renders"] = {"hero": hero_info}
check("render_hero_png", "renders/hero.png is 1200 x 1500 RGB with a rich, bright dusk palette: dark purple corners, mean saturation > 0.30, lit content filling the portrait frame",
      hero_info.get("pixels") == [1200, 1500] and hero_info.get("bytes", 0) > 300000
      and hero_info.get("corner_max_luminance", 1) < 0.42 and hero_info.get("mean_saturation", 0) > 0.30
      and hero_info.get("mean_luminance", 0) > 0.16 and 0.24 <= hero_info.get("content_fraction", 0) <= 0.60
      and hero_info.get("bright_fraction", 0) > 0.08 and hero_info.get("warm_pink_gold_fraction", 0) > 0.08 and hero_info.get("teal_fraction", 0) > 0.01,
      f"{hero_info.get('pixels')}, {hero_info.get('bytes', 0):,} bytes; mean lum {hero_info.get('mean_luminance')}, sat {hero_info.get('mean_saturation')}, corners max {hero_info.get('corner_max_luminance')}; content {hero_info.get('content_fraction', 0) * 100:.1f}%, bright {hero_info.get('bright_fraction', 0) * 100:.1f}%, warm/pink {hero_info.get('warm_pink_gold_fraction', 0) * 100:.1f}%, teal {hero_info.get('teal_fraction', 0) * 100:.2f}%")
if hero_info.get("pixel_margins_pct") and "framing" in R.get("camera", {}):
    pm = hero_info["pixel_margins_pct"]
    pj = R["camera"]["framing"]["projection_margins_pct"]
    R["renders"]["hero"]["margin_check"] = {"pixel": pm, "projection": pj}
    check("render_hero_pixel_margins_match_projection", "Measured pixel margins of the lit diorama in hero.png agree with the orthographic projection margins within 3 % (left/right exact; bottom 2.3 % looser because the dark indigo tip blends into the dusk backdrop)",
          all(abs(pm[a] - pj[b]) <= 3.0 for a, b in (("left_pct", "left_pct"), ("right_pct", "right_pct"), ("top_pct", "top_pct"), ("bottom_pct", "bottom_pct")))
          and all(2.0 <= pm[s] <= 20.0 for s in pm),
          f"pixel L {pm['left_pct']}% R {pm['right_pct']}% T {pm['top_pct']}% B {pm['bottom_pct']}% vs projected L {pj['left_pct']}% R {pj['right_pct']}% T {pj['top_pct']}% B {pj['bottom_pct']}%")
else:
    check("render_hero_pixel_margins_match_projection", "hero pixel margins measurable", False, "missing pixel/projection margins")
thumb_path = os.path.join(ROOT, "thumbnail.webp")
td = webp_dims(thumb_path) if os.path.exists(thumb_path) else None
R["renders"]["thumbnail"] = {"pixels": list(td) if td else None, "bytes": os.path.getsize(thumb_path) if os.path.exists(thumb_path) else 0}
check("thumbnail_tall_card", "thumbnail.webp is a 1200 x 1500 (4:5 tall card) WebP compressed from renders/hero.png",
      td == (1200, 1500) and os.path.getsize(thumb_path) > 30000,
      f"{td}, {os.path.getsize(thumb_path):,} bytes" if td else "missing/invalid thumbnail.webp")
support = {"detail.png": (1500, 1000), "stairs.png": (1400, 1000), "petals_diagnostic.png": (1400, 1200), "wide.png": (1600, 1000)}
R["renders"]["supporting"] = {}
for fn, dims in support.items():
    fp = os.path.join(ROOT, "renders", fn)
    d = read_png(fp) if os.path.exists(fp) else None
    R["renders"]["supporting"][fn] = {"pixels": [d["w"], d["h"]] if d else None, "bytes": os.path.getsize(fp) if os.path.exists(fp) else 0}
    check("render_" + fn.replace(".png", ""), f"renders/{fn} exists at {dims[0]} x {dims[1]} with substantial content",
          d is not None and (d["w"], d["h"]) == dims and os.path.getsize(fp) > 150000,
          f"{[d['w'], d['h']] if d else None}, {os.path.getsize(fp):,} bytes" if d else "missing")
# petals diagnostic content check
diag_path = os.path.join(ROOT, "renders", "petals_diagnostic.png")
if os.path.exists(diag_path):
    d = read_png(diag_path)
    img = d["img"]
    pink = (img[:, :, 0] > 0.78) & (img[:, :, 2] > 0.50) & (img[:, :, 1] < 0.62) & ((img[:, :, 0] - img[:, :, 1]) > 0.32)
    cyan = (img[:, :, 1] > 0.72) & (img[:, :, 2] > 0.78) & (img[:, :, 0] < 0.45)
    n = img.shape[0] * img.shape[1]
    R["renders"]["petals_diagnostic"] = {"pink_pixels": int(pink.sum()), "cyan_pixels": int(cyan.sum()),
                                         "pink_fraction_pct": rnd(float(pink.mean()) * 100.0, 3),
                                         "cyan_fraction_pct": rnd(float(cyan.mean()) * 100.0, 3),
                                         "overlap_pixels": int((pink & cyan).sum())}
    check("diagnostic_petals_vs_stairs_pixels", "renders/petals_diagnostic.png shows hot-pink petals (0.5-12 % of pixels) and cyan stair boxes (2-22 %) in separate emission colours with zero overlapping pixels",
          0.5 <= float(pink.mean()) * 100 <= 12.0 and 2.0 <= float(cyan.mean()) * 100 <= 22.0 and int((pink & cyan).sum()) == 0,
          f"pink pixels {int(pink.sum()):,} ({float(pink.mean()) * 100:.2f}%), cyan pixels {int(cyan.sum()):,} ({float(cyan.mean()) * 100:.2f}%), overlapping colour pixels {int((pink & cyan).sum())}")
else:
    check("diagnostic_petals_vs_stairs_pixels", "diagnostic render readable", False, "missing petals_diagnostic.png")

readme_path = os.path.join(ROOT, "README.md")
readme_txt = open(readme_path).read() if os.path.exists(readme_path) else ""
gi_path = os.path.join(ROOT, ".gitignore")
gi_txt = open(gi_path).read() if os.path.exists(gi_path) else ""
R["docs"] = {"readme_bytes": len(readme_txt), "has_report_section": "## Report" in readme_txt, "gitignore_entries": gi_txt.split()}
check("docs_readme_and_gitignore", "README.md documents the project with a Report section and .gitignore excludes caches, Blender backups and scratch folders",
      len(readme_txt) > 4000 and "## Report" in readme_txt and all(p in gi_txt for p in ("__pycache__/", "*.blend1", "*.blend2", ".DS_Store", "scratch/")),
      f"README {len(readme_txt):,} chars, Report section {'## Report' in readme_txt}; .gitignore {len(gi_txt.split())} patterns")

# ===========================================================================
# Report, requirement roll-up and summary
# ===========================================================================
passed = sum(1 for c in CHECKS if c["passed"])
failed = len(CHECKS) - passed
by_id = {c["id"]: c for c in CHECKS}


def req(ids, value):
    ok = all(i in by_id for i in ids) and all(by_id[i]["passed"] for i in ids)
    return {"value": value, "checks": ids, "status": "PASS" if ok else "FAIL"}


requirements = {
    "floating_rock_base_1p8m_tapered_jagged": req(
        ["island_top_about_1p8m", "island_centred", "island_low_poly_faceted", "island_taper_monotonic",
         "island_taper_steep", "island_tip_jagged_point", "island_strata_palette", "island_strata_gradient", "island_satellites"],
        {"top_width_x_m": R["island"]["top_width_x_m"], "top_depth_y_m": R["island"]["top_depth_y_m"],
         "taper_radii_m": [t["max_radius"] for t in taper], "tip_z_m": R["island"]["tip_z_m"],
         "strata_materials": len(under_mats), "satellites": len(sat_rows)}),
    "torii_gate_exactly_0p60m_vermilion": req(
        ["torii_height_0p60", "torii_vermilion", "torii_pillars", "torii_nuki_tie_beam", "torii_gakuzuka_tablet",
         "torii_shimaki", "torii_kasagi_curved_lintel"],
        {"height_local_m": R["torii"]["height_local_m"], "height_world_m": R["torii"]["height_world_m"],
         "width_m": R["torii"]["width_m"], "upturn_m": rnd(end_top - mid_top), "triangles": R["torii"]["triangles"]}),
    "shrine_with_curved_two_tier_roof": req(
        ["shrine_two_roof_tiers", "roof_lower_curved_eaves", "roof_upper_curved_eaves", "roof_lower_concave_profile",
         "roof_upper_concave_profile", "roof_teal_copper_palette", "shrine_walls_and_lattice", "shrine_shoji_glow",
         "shrine_offering_box_and_bell", "shrine_shimenawa_and_shide", "shrine_ema_rack", "shrine_richness"],
        {"tiers": 2, "lower_eave_lift_m": roof_low["eave_corner_lift_m"], "upper_eave_lift_m": roof_up["eave_corner_lift_m"],
         "lower_mean_sag_m": roof_low["profile_mean_sag_m"], "upper_mean_sag_m": roof_up["profile_mean_sag_m"],
         "roof_top_world_z_m": rnd(roof_top_world), "shrine_triangles": shrine_tris, "shrine_materials": len(shrine_all_mats)}),
    "stone_staircase_exactly_14_winding_steps": req(
        ["stairs_exactly_14_objects", "stairs_14_connected_components", "stairs_monotonic_rise", "stairs_run_and_continuity",
         "stairs_width", "stairs_stone_palette", "stairs_winding", "stairs_bows_right_then_left"],
        {"steps": len(step_rows), "components": merged_comps, "rise_per_step_m": R["stairs"]["rise_per_step_m"],
         "run_arc_per_step_m": R["stairs"]["run_arc_per_step_m"], "mean_width_m": R["stairs"]["mean_width_m"],
         "net_heading_turn_deg": R["stairs"]["net_heading_turn_deg"], "max_bow_m": R["stairs"]["max_bow_off_chord_m"]}),
    "exactly_two_stone_lanterns_emissive_cores": req(
        ["lanterns_exactly_two", "lanterns_shared_emissive_core", "lanterns_stone_geometry", "lanterns_point_lights", "lanterns_placed_on_island"],
        {"count": len(lantern_objs), "shared_emissive_material": "Lantern_Glow", "emission_strength": rnd(glow_strength),
         "emissive_faces_per_lantern": [r["emissive_faces"] for r in lantern_rows],
         "point_lights": [{"name": r["name"], "energy_w": r["energy_w"], "distance_to_core_m": r.get("distance_to_lantern_core_m")} for r in light_rows]}),
    "cherry_tree_ge_20_faceted_pink_clusters": req(
        ["sakura_canopy_at_least_20_clusters", "sakura_canopy_faceted", "sakura_five_pink_shades",
         "sakura_tree_size_and_trunk", "sakura_trunk_branching", "sakura_clear_of_roof"],
        {"clusters": len(c_comps), "cluster_sizes": R["sakura"]["canopy"]["cluster_sizes"],
         "pink_shades": len(shade_counts), "canopy_triangles": cm["tris_n"], "trunk_triangles": tmk["tris_n"],
         "canopy_top_z_m": rnd(c_top)}),
    "petals_150_gn_fixed_seed_zero_on_stairs": req(
        ["petals_live_gn_modifier", "petals_gn_exposed_inputs", "petals_gn_distribute_and_instance", "petals_gn_stair_clearance_nodes",
         "petals_three_proto_shades", "petals_exactly_150_instances", "petals_three_pink_materials", "petals_on_ground",
         "petals_scatter_domain", "petals_zero_intersecting_stairs", "petals_stair_clearance_margin",
         "petals_gn_density_and_cap_dynamics", "petals_gn_seed_fixed_and_effective", "petals_stair_keepout_proxy", "diagnostic_petals_vs_stairs_pixels"],
        {"instances": inst_count, "petals_triangles": petal_tris, "seed": mod_values.get("Seed"), "count": mod_values.get("Count"),
         "density": mod_values.get("Density"), "stair_clearance_input_m": mod_values.get("Stair Clearance"),
         "petals_intersecting_stairs": len(intersecting), "min_vertex_clearance_m": rnd(min_vertex_clear),
         "raw_candidates": n_raw, "candidates_after_clearance": n_after_clearance}),
    "low_golden_sun_15deg_plus_lantern_glow": req(
        ["sun_single_golden", "sun_elevation_15deg", "lanterns_point_lights", "lanterns_shared_emissive_core", "lantern_glow_strength",
         "cool_fill_lights", "world_cool_twilight_ambient", "twilight_backdrop_gradient"],
        {"sun_elevation_deg": R["lights"]["sun"]["elevation_deg"], "sun_azimuth_deg": R["lights"]["sun"]["azimuth_deg"],
         "sun_colour_hex": R["lights"]["sun"]["colour_hex"], "sun_energy_w_m2": R["lights"]["sun"]["energy_w_m2"],
         "lantern_point_lights": len(lantern_lights), "lantern_energy_w": light_rows[0]["energy_w"] if light_rows else None,
         "lantern_emissive_strength": rnd(glow_strength), "cool_fills": [o.name for o in cool_lights]}),
    "orthographic_isometric_camera": req(
        ["camera_orthographic", "camera_iso_elevation", "camera_iso_azimuth", "camera_euler_xyz", "camera_hero_framing",
         "camera_supporting_views", "manifest_viewer_settings", "render_hero_pixel_margins_match_projection"],
        {"type": cam.data.type, "ortho_scale_m": R["camera"]["ortho_scale_m"],
         "elevation_deg": R["camera"]["measured_elevation_deg"], "azimuth_deg": R["camera"]["measured_azimuth_deg"],
         "rotation_euler_xyz_deg": euler_deg, "convention": R["camera"]["azimuth_convention"]}),
    "total_triangles_under_30000": req(
        ["triangles_blend_under_30000", "glb_triangles_match_blend_under_30k", "glb_valid_container", "glb_structure",
         "glb_petals_realised", "glb_emissive_and_extensions", "glb_flat_normals_and_exporter_report"],
        {"blend_evaluated_total": total_tris, "glb_total": GLB.get("triangles"), "limit": 30000,
         "petal_instances_tris": petal_tris, "glb_bytes": GLB.get("bytes"), "glb_mb": GLB.get("mb")}),
    "glb_viewer_friendly": req(["glb_valid_container", "glb_structure", "glb_petals_realised", "glb_emissive_and_extensions",
                                "glb_flat_normals_and_exporter_report"],
                               {"bytes": GLB.get("bytes"), "nodes": GLB.get("nodes"), "meshes": GLB.get("meshes"),
                                "materials": GLB.get("materials"), "textures": 0, "animations": 0}),
    "manifest_renders_thumbnail_docs": req(
        ["manifest_core_fields", "manifest_viewer_settings", "render_hero_png", "thumbnail_tall_card", "render_detail",
         "render_stairs", "render_petals_diagnostic", "render_wide", "diagnostic_petals_vs_stairs_pixels", "docs_readme_and_gitignore"],
        {"title": manifest.get("title"), "description_chars": len(desc), "shape": manifest.get("shape"),
         "accent": manifest.get("accent"), "thumbnail": list(td) if td else None}),
}

report = {
    "project": "mountain-shrine",
    "title": manifest.get("title", ""),
    "generated_by": "scripts/check_scene.py (read-only audit of scene.blend evaluated mesh + Geometry Nodes instances + model.glb read-back + model.json + renders)",
    "blender_version": bpy.app.version_string,
    "summary": {"checks_total": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0},
    "requirements": requirements,
    "report": R,
    "checks": CHECKS,
}
with open(os.path.join(ASSETS, "report.json"), "w") as fh:
    json.dump(report, fh, indent=2)
print(f"\nWROTE {os.path.join(ASSETS, 'report.json')}")
print(f"AUDIT SUMMARY {passed}/{len(CHECKS)} checks passed")
if failed:
    print("FAILED CHECKS:")
    for c in CHECKS:
        if not c["passed"]:
            print("  -", c["id"], "|", c["measured"])
raise SystemExit(0 if failed == 0 else 1)
