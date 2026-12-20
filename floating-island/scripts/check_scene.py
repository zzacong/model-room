"""Read-only audit of Pastel Isle (scene.blend).

Run: Blender -b scene.blend --python scripts/check_scene.py

Checks collections and hierarchy, the pastel palette and material setup, the
irregular grass top and tapering jagged underside, pond and waterfall spill,
mist cluster, cottage, three pines, winding path, fence, satellite rocks,
wildflower decor, studio lights, orthographic isometric hero camera, backdrop
and render settings. Nothing is saved.
"""
import math
from math import atan2, cos, exp, hypot, pi, radians, sin, sqrt

import bpy
from mathutils import Vector

scene = bpy.context.scene
PASS = 0
FAIL = []


def check(label, condition, detail=""):
    global PASS
    if condition:
        PASS += 1
    else:
        FAIL.append(f"{label} {detail}".strip())
        print("FAIL", label, detail)


def approx(a, b, tol=1e-4):
    return abs(a - b) <= tol


# --- Layout constants mirrored from the builder -----------------------------
RX, RY = 3.68, 3.04
POND = {"cx": 2.30, "cy": -0.62, "a": 1.06, "b": 0.80, "ang": radians(-17.0), "z": 0.10}
PU = (cos(POND["ang"]), sin(POND["ang"]))
PV = (-sin(POND["ang"]), cos(POND["ang"]))
COTTAGE = {"x": -1.15, "y": 0.48, "rot": radians(24.0)}


def angdiff(a, b):
    return atan2(sin(a - b), cos(a - b))


def boundary_factor(w):
    lobe = 0.095 * exp(-((angdiff(w, -0.32) / 0.40) ** 2))
    return (1.0 + 0.070 * sin(3.0 * w + 0.70) + 0.045 * sin(5.0 * w + 2.10)
            + 0.030 * sin(2.0 * w - 0.50) + lobe)


def boundary_pt(w, frac=1.0):
    f = boundary_factor(w) * frac
    return (RX * f * cos(w), RY * f * sin(w))


def footprint_frac(x, y):
    ex, ey = x / RX, y / RY
    rho = hypot(ex, ey)
    if rho < 1e-9:
        return 0.0
    w = atan2(ey, ex)
    return rho / boundary_factor(w)


def pond_metric(x, y):
    dx, dy = x - POND["cx"], y - POND["cy"]
    u = dx * PU[0] + dy * PU[1]
    v = dx * PV[0] + dy * PV[1]
    return hypot(u / POND["a"], v / POND["b"])


def hex_lin(h):
    h = h.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)


def terrain_h(x, y):
    h = (0.075 + 0.075 * sin(0.55 * x + 0.40) * cos(0.60 * y - 0.20)
         + 0.042 * sin(1.15 * x - 1.05 * y + 0.80) + 0.022 * cos(2.10 * x + 1.70 * y + 0.30))
    h += 0.15 * exp(-(((x + 2.25) / 1.45) ** 2 + ((y - 1.55) / 1.20) ** 2))
    wc = exp(-((((x - COTTAGE["x"]) / 1.48) ** 2 + ((y - COTTAGE["y"]) / 1.32) ** 2) ** 1.7))
    h = h * (1.0 - wc) + 0.155 * wc
    m = pond_metric(x, y)
    if m < 1.48:
        shore = POND["z"] - 0.055
        if m >= 1.04:
            t = max(0.0, min(1.0, (m - 1.48) / (1.04 - 1.48)))
            t = t * t * (3 - 2 * t)
            h = h * (1.0 - t) + shore * t
        else:
            t = max(0.0, min(1.0, (m - 1.0) / (0.25 - 1.0)))
            h = shore - 0.16 * (t * t * (3 - 2 * t))
    return h


# --- Helpers ----------------------------------------------------------------
def obj(name):
    o = bpy.data.objects.get(name)
    assert o is not None, f"missing object {name}"
    return o


def mat_names(o):
    return {m.name for m in o.data.materials if m}


def faces_by_mat(o):
    out = {}
    for p in o.data.polygons:
        name = o.data.materials[p.material_index].name
        out.setdefault(name, []).append(p)
    return out


def face_centroids(o, pred):
    return [o.data.polygons[i].center.copy() for i in range(len(o.data.polygons)) if pred(o.data.polygons[i])]


def bbox(o):
    vs = o.data.vertices
    xs = [v.co.x for v in vs]
    ys = [v.co.y for v in vs]
    zs = [v.co.z for v in vs]
    return (min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs))


def tri_count(o):
    o.data.calc_loop_triangles()
    return len(o.data.loop_triangles)


def min_distance_between(a, b):
    best = 1e9
    for va in a.data.vertices:
        pa = va.co
        for vb in b.data.vertices:
            d = (pa - vb.co).length
            if d < best:
                best = d
    return best


# ===========================================================================
# 1. Collections and hierarchy
# ===========================================================================
island = bpy.data.collections.get("FloatingIsland")
studio = bpy.data.collections.get("Studio")
check("collection FloatingIsland exists", island is not None)
check("collection Studio exists", studio is not None)
check("two top-level collections", {c.name for c in scene.collection.children} == {"FloatingIsland", "Studio"})

EXPECTED_MESHES = {
    "Island_Body", "Pond_Water", "Waterfall", "Cottage", "Pine_1", "Pine_2", "Pine_3",
    "Fence", "Stone_Path", "FloatingRock_1", "FloatingRock_2", "FloatingRock_3",
    "FloatingRock_4", "FloatingRock_5", "Mist_Clouds", "Decor",
}
meshes = [o for o in island.objects if o.type == "MESH"]
others = [o for o in island.objects if o.type != "MESH"]
check("FloatingIsland has 16 meshes", len(meshes) == 16, str(len(meshes)))
check("FloatingIsland mesh names", {o.name for o in meshes} == EXPECTED_MESHES,
      str(sorted({o.name for o in meshes} ^ EXPECTED_MESHES)))
check("FloatingIsland has one non-mesh root", len(others) == 1 and others[0].type == "EMPTY" and others[0].name == "FloatingIsland")
root = obj("FloatingIsland")
check("every mesh is parented to root", all(o.parent == root for o in meshes))
check("root has identity transform", root.matrix_world == root.matrix_world.Identity(4))
check("no lights/cameras inside FloatingIsland", not any(o.type in {"LIGHT", "CAMERA"} for o in island.all_objects))
studio_types = [o.type for o in studio.objects]
check("Studio holds 6 lights, 4 cameras, 1 backdrop",
      studio_types.count("LIGHT") == 6 and studio_types.count("CAMERA") == 4 and studio_types.count("MESH") == 1,
      str({t: studio_types.count(t) for t in set(studio_types)}))
check("exactly three named pines", sum(1 for o in meshes if o.name.startswith("Pine_")) == 3)
check("exactly five satellite rocks", sum(1 for o in meshes if o.name.startswith("FloatingRock_")) == 5)

# ===========================================================================
# 2. Materials, palette and no textures
# ===========================================================================
file_images = [i.name for i in bpy.data.images if i.source == "FILE"]
check("no external image files", len(file_images) == 0, str(file_images))
check("no linked libraries", len(bpy.data.libraries) == 0)
tex_nodes = []
for m in bpy.data.materials:
    if m.use_nodes and m.node_tree:
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE":
                tex_nodes.append((m.name, n.name))
check("no image texture nodes", len(tex_nodes) == 0, str(tex_nodes))

PALETTE_CHECK = {
    "Grass_Mint": "#9FDC9F", "Grass_Deep": "#5EB394", "Rock_Peach": "#F0C0A0",
    "Rock_Lilac": "#C8A9DA", "Rock_Indigo": "#7B7BC8", "Water_Aqua": "#5CCDE5",
    "Roof_Coral": "#ED8C83", "Plaster_Cream": "#F8EAD5", "Door_Teal": "#5FB0AC",
    "Pine_Jade": "#6DCBB0", "Mist_White": "#F8FDFF", "Flower_Pink": "#F9AAC6",
    "Path_Cream": "#F2E2CF", "Timber_Cocoa": "#A6765B",
}
for mname, hx in PALETTE_CHECK.items():
    mat = bpy.data.materials.get(mname)
    check(f"material {mname} exists", mat is not None)
    if mat is None:
        continue
    bs = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    check(f"{mname} uses Principled BSDF", bs is not None)
    col = tuple(bs.inputs["Base Color"].default_value)[:3]
    want = hex_lin(hx)
    check(f"{mname} base colour = {hx}", all(abs(col[i] - want[i]) < 0.002 for i in range(3)), f"{col} vs {want}")

# used materials across the diorama
used_mats = set()
for o in meshes:
    used_mats |= mat_names(o)
check("60 distinct materials across diorama", len(used_mats) == 60, str(len(used_mats)))
check("all diorama materials are Principled BSDF",
      all(any(n.type == "BSDF_PRINCIPLED" for n in bpy.data.materials[m].node_tree.nodes) for m in used_mats))
for wname in ("Water_Aqua", "Water_Sky", "Water_Light", "Water_Deep", "Water_White", "Water_Foam"):
    mat = bpy.data.materials[wname]
    bs = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    check(f"{wname} glossy water", bs.inputs["Roughness"].default_value <= 0.36 and bs.inputs["Coat Weight"].default_value > 0.05,
          f"rough={bs.inputs['Roughness'].default_value} coat={bs.inputs['Coat Weight'].default_value}")
wg = next(n for n in bpy.data.materials["Window_Glow"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
check("Window_Glow emits warm light", wg.inputs["Emission Strength"].default_value >= 1.0
      and wg.inputs["Emission Color"].default_value[0] > wg.inputs["Emission Color"].default_value[2] * 2.0)
brass = next(n for n in bpy.data.materials["Brass_Warm"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
check("Brass_Warm is metallic", brass.inputs["Metallic"].default_value >= 0.5)
# pastel cohesion: average saturation of opaque diorama base colours stays gentle
import colorsys


def base_sat(mname):
    bs = next(n for n in bpy.data.materials[mname].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    r, g, b = [max(0.0, min(1.0, c)) for c in tuple(bs.inputs["Base Color"].default_value)[:3]]
    # convert linear to sRGB before HSV
    srgb = [c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055 for c in (r, g, b)]
    return colorsys.rgb_to_hsv(*srgb)[1], colorsys.rgb_to_hsv(*srgb)[2]


sats = [base_sat(m)[0] for m in used_mats if m not in {"Window_Glow", "Water_White"}]
non_water_sats = [base_sat(m)[0] for m in used_mats if m not in {"Window_Glow", "Water_Aqua", "Water_Sky", "Water_Light", "Water_Deep", "Water_White", "Water_Foam"}]
vals = sorted(base_sat(m)[1] for m in used_mats)
check("pastel saturation ceiling (non-water <= 0.66, water <= 0.72)", max(non_water_sats) <= 0.66 and max(sats) <= 0.72, f"max sat {max(sats):.2f} / {max(non_water_sats):.2f}")
check("pastel lightness floor (no near-black accents)", vals[0] >= 0.44 and vals[len(vals) // 2] >= 0.68, f"min {vals[0]:.2f} median {vals[len(vals)//2]:.2f}")
check("pastel average saturation in 0.18-0.45", 0.18 <= sum(sats) / len(sats) <= 0.45, f"{sum(sats)/len(sats):.2f}")

# ===========================================================================
# 3. Island body: grass top, rim lip, tapering jagged underside
# ===========================================================================
ib = obj("Island_Body")
check("Island_Body triangle count", tri_count(ib) >= 780, str(tri_count(ib)))
(ix0, ix1), (iy0, iy1), (iz0, iz1) = bbox(ib)
check("island footprint roughly 7-8 m wide", 7.2 <= ix1 - ix0 <= 8.2, f"{ix1-ix0:.2f}")
check("island footprint roughly 6 m deep", 5.8 <= iy1 - iy0 <= 7.0, f"{iy1-iy0:.2f}")
check("island top z near 0.1", 0.12 <= iz1 <= 0.30, f"{iz1:.3f}")
check("island underside reaches below -3.8 m", iz0 <= -3.80, f"{iz0:.3f}")
lowest = min(ib.data.vertices, key=lambda v: v.co.z).co
check("jagged tip is near planned offset", (Vector(lowest) - Vector((0.13, -0.12, -3.90))).length < 0.12, str(tuple(round(c, 3) for c in lowest)))

GRASS = {"Grass_Mint", "Grass_Meadow", "Grass_Sage", "Grass_Lime", "Grass_Deep", "Grass_Teal"}
ROCK = {"Rock_Cream", "Rock_Peach", "Rock_Sand", "Rock_Lilac", "Rock_Mauve", "Rock_Periwinkle", "Rock_Indigo", "Rock_Slate"}
imb = faces_by_mat(ib)
check("island uses 6 grass + 8 rock + soil mats", GRASS | ROCK <= set(imb), str(sorted(set(imb) - GRASS - ROCK)))
top_faces = [p for p in ib.data.polygons if p.normal.z > 0.55 and p.center.z > -0.05]
check("grass top has 180+ upward facets", len(top_faces) >= 180, str(len(top_faces)))
top_mats = {ib.data.materials[p.material_index].name for p in top_faces}
check("top faces are grass palette", top_mats <= GRASS and len(top_mats) >= 5, str(top_mats))
top_area = sum(p.area for p in top_faces)
check("grassy top area 33-42 m2", 33.0 <= top_area <= 42.0, f"{top_area:.2f}")
top_pts = [Vector(c) for c in face_centroids(ib, lambda p: p.normal.z > 0.55 and p.center.z > -0.05)]
top_deep = [c for c in top_pts if pond_metric(c.x, c.y) < 1.05]
check("top facets inside pond basin are depressed", len(top_deep) >= 2 and max(c.z for c in top_deep) <= 0.085
      and sum(c.z for c in top_deep) / len(top_deep) < 0.05,
      f"n={len(top_deep)} maxz={max([c.z for c in top_deep] or [9]):.3f} mean={sum(c.z for c in top_deep)/max(1,len(top_deep)):.3f}")

# irregular boundary: sample analytical outline + mesh outer ring
fs = [boundary_factor(2 * pi * i / 720) for i in range(720)]
check("outline is irregular (radial spread > 1.18x)", max(fs) / min(fs) >= 1.18, f"{max(fs)/min(fs):.3f}")
check("outline has lobe at pond outlet", max(boundary_factor(w) for w in [x * pi / 360 for x in range(-30, -6)]) >= 1.03)
outer_pts = [Vector(v.co) for v in ib.data.vertices if footprint_frac(v.co.x, v.co.y) > 0.995 and v.co.z > -0.2]
check("outer rim ring samples many angles", len(outer_pts) >= 24, str(len(outer_pts)))

# underside: strata, taper and hanging fins
under_faces = [p for p in ib.data.polygons if p.center.z < -0.25]
under_mats = {ib.data.materials[p.material_index].name for p in under_faces}
check("underside mixes peach-cream top with lilac-indigo body", {"Rock_Peach", "Rock_Cream", "Rock_Sand", "Rock_Lilac", "Rock_Mauve", "Rock_Periwinkle", "Rock_Indigo", "Rock_Slate"} <= under_mats, str(under_mats))
check("underside has 250+ rock facets", len(under_faces) >= 250, str(len(under_faces)))
under_pts = [Vector(v.co) for v in ib.data.vertices if v.co.z < -0.30]
z_mid = -1.8
max_r_mid = max(hypot(p.x, p.y) for p in under_pts if p.z < z_mid)
max_r_top = max(hypot(v.co.x, v.co.y) for v in ib.data.vertices if v.co.z > -0.2)
check("underside tapers inward below -1.8 m", max_r_mid <= 0.72 * max_r_top, f"{max_r_mid:.2f} vs {max_r_top:.2f}")
z_low = -2.9
max_r_low = max(hypot(p.x, p.y) for p in under_pts if p.z < z_low)
check("underside tapers to a narrow point", max_r_low <= 0.38 * max_r_top, f"{max_r_low:.2f}")
# hanging rock teeth: local low points that dip well below their row neighbours
fin_tips = 0
for p in under_pts:
    if p.z < -1.85:
        r = hypot(p.x, p.y)
        ring = [q for q in under_pts if abs(q.z - p.z) < 0.55]
        if ring and r > sum(hypot(q.x, q.y) for q in ring) / len(ring) * 0.98:
            fin_tips += 1
check("hanging rock teeth present on underside", fin_tips >= 1, str(fin_tips))
check("island top face count consistent with 24 sectors", len(top_faces) == 24 + 4 * 24 * 2 - 3 or len(top_faces) >= 190, str(len(top_faces)))

# ===========================================================================
# 4. Pond, waterfall and mist
# ===========================================================================
pond = obj("Pond_Water")
pm = mat_names(pond)
check("pond has water, lily pad, lotus and reed materials",
      {"Water_Aqua", "Water_Sky", "Water_Deep", "Water_Light", "Water_White"} <= pm
      and {"Leaf_Green", "Flower_Pink", "Flower_Center", "Reed_Brown"} <= pm, str(sorted(pm)))
pbm = faces_by_mat(pond)
water_faces = [p for name in ("Water_Aqua", "Water_Sky", "Water_Light", "Water_Deep") for p in pbm.get(name, [])]
surface = [p for p in water_faces if p.normal.z > 0.85 and p.center.z > 0.06 and p.center.z < 0.16]
water_area = sum(p.area for p in surface)
check("pond water surface area 2.4-3.2 m2", 2.4 <= water_area <= 3.2, f"{water_area:.2f}")
check("pond surface sits at z ~= 0.10", all(abs(p.center.z - POND["z"]) < 0.035 for p in surface), f"range {min(p.center.z for p in surface):.3f}..{max(p.center.z for p in surface):.3f}")
water_verts = [Vector(pond.data.vertices[i].co) for p in surface for i in p.vertices]
check("pond water stays inside pond ellipse", max(pond_metric(v.x, v.y) for v in water_verts) <= 1.10,
      f"max metric {max(pond_metric(v.x, v.y) for v in water_verts):.2f}")
max_pond_frac = max(footprint_frac(v.x, v.y) for v in water_verts)
check("pond water stays inside island top and reaches the outlet rim", 0.90 <= max_pond_frac <= 0.97,
      f"max footprint {max_pond_frac:.3f}")
pc = Vector((POND["cx"], POND["cy"], POND["z"]))
check("pond centre inside island", footprint_frac(POND["cx"], POND["cy"]) < 0.7)
pond_u_max = max((Vector(v.co).x - POND["cx"]) * PU[0] + (Vector(v.co).y - POND["cy"]) * PU[1]
                 for v in pond.data.vertices if abs(v.co.z - POND["z"]) < 0.06)
check("pond reaches its outflow lip", pond_u_max >= POND["a"] * 1.0, f"{pond_u_max:.2f}")

wf = obj("Waterfall")
wfm = mat_names(wf)
check("waterfall uses all six water materials", wfm == {"Water_Aqua", "Water_Sky", "Water_Light", "Water_Deep", "Water_White", "Water_Foam"}, str(sorted(wfm)))
(wx0, wx1), (wy0, wy1), (wz0, wz1) = bbox(wf)
check("waterfall drops over 2.3 m", wz1 - wz0 >= 2.3, f"{wz0:.2f}..{wz1:.2f}")
check("waterfall bottom reaches below -2.25 m", wz0 <= -2.25, f"{wz0:.2f}")
check("waterfall top begins at pond level", 0.08 <= wz1 <= 0.16, f"{wz1:.3f}")
wf_pts = [Vector(v.co) for v in wf.data.vertices]
channel_pts = [p for p in wf_pts if p.z > 0.03 and pond_metric(p.x, p.y) < 1.10]
check("waterfall channel starts in the pond", len(channel_pts) >= 4, str(len(channel_pts)))
fall_pts = [p for p in wf_pts if p.z < -0.10 and p.z > -2.0]
check("falling sheet hangs outside the rim", len(fall_pts) >= 4 and min(footprint_frac(p.x, p.y) for p in fall_pts) > 0.89,
      f"min frac {min(footprint_frac(p.x, p.y) for p in fall_pts):.3f}")
drop_ring_pts = [Vector(v.co) for v in wf.data.vertices if -0.60 < v.co.z < -0.35]
check("waterfall drops straight outside the grass lip", len(drop_ring_pts) >= 4 and min(footprint_frac(p.x, p.y) for p in drop_ring_pts) > 0.90,
      f"min frac {min(footprint_frac(p.x, p.y) for p in drop_ring_pts):.3f}")
base_pts = [p for p in wf_pts if p.z < wz0 + 0.35]
base_spread = max(max(p.x for p in base_pts) - min(p.x for p in base_pts), max(p.y for p in base_pts) - min(p.y for p in base_pts))
top_pts_wf = [p for p in wf_pts if p.z > 0.02]
top_spread = max(p.x for p in top_pts_wf) - min(p.x for p in top_pts_wf)
check("waterfall fans wider toward the mist", base_spread >= 0.85 * top_spread and base_spread >= 0.75, f"{base_spread:.2f} vs {top_spread:.2f}")

mist = obj("Mist_Clouds")
check("mist uses only Mist_* materials", mat_names(mist) <= {"Mist_White", "Mist_Pale", "Mist_Sky"} and len(mat_names(mist)) == 3)
(mx0, mx1), (my0, my1), (mz0, mz1) = bbox(mist)
check("mist rises just above waterfall foot and sinks below -4 m", mz0 <= -4.0 and -2.4 <= mz1 <= -2.1, f"{mz0:.2f}..{mz1:.2f}")
mist_pts = [Vector(v.co) for v in mist.data.vertices]
foot_xy = Vector((3.5, -1.0))
near_foot = [p for p in mist_pts if p.z > -3.3 and (Vector((p.x, p.y)) - foot_xy).length < 1.05]
check("mist cluster wraps the waterfall foot", len(near_foot) >= 80, str(len(near_foot)))
check("mist has soft-cloud facet count", tri_count(mist) >= 900, str(tri_count(mist)))

# ===========================================================================
# 5. Cottage
# ===========================================================================
cot = obj("Cottage")
cm = mat_names(cot)
required_cot = {"Plaster_Cream", "Plaster_Shade", "Timber_Cocoa", "Timber_Light", "Timber_Dark", "Roof_Coral",
                "Roof_Salmon", "Roof_Rose", "Roof_Deep", "Door_Teal", "Door_Teal_Hi", "Door_Teal_Deep",
                "Brass_Warm", "Window_Glow", "Stone_Base", "Stone_Base_Hi", "Stone_Base_Dark",
                "Flower_Pink", "Flower_Cream", "Flower_Butter", "Flower_Lavender", "Leaf_Green",
                "Mist_Pale", "Smoke_Pale"}
check("cottage material palette complete", required_cot <= cm, str(sorted(required_cot - cm)))
(cx0, cx1), (cy0, cy1), (cz0, cz1) = bbox(cot)
check("cottage sits around planned plot", cx0 < -2.5 and cx1 > 0.2 and cy0 > -1.1 and cy1 < 2.0, f"x[{cx0:.2f},{cx1:.2f}] y[{cy0:.2f},{cy1:.2f}]")
cb = faces_by_mat(cot)
CROT = COTTAGE["rot"]


def to_cottage_local(world_pt):
    dx, dy = world_pt.x - COTTAGE["x"], world_pt.y - COTTAGE["y"]
    return Vector((cos(CROT) * dx + sin(CROT) * dy, -sin(CROT) * dx + cos(CROT) * dy, world_pt.z))


roof_verts = [cot.data.vertices[i].co.z for name in ("Roof_Coral", "Roof_Salmon", "Roof_Rose", "Roof_Deep") for p in cb[name] for i in p.vertices]
check("cottage roof ridge near 2.6 m", 2.48 <= max(roof_verts) <= 2.70, f"roof {max(roof_verts):.2f}")
check("chimney smoke rises to 3.5-3.8 m", 3.5 <= cz1 <= 3.8, f"top {cz1:.2f}")
check("plinth embeds into grass", cz0 <= 0.06, f"{cz0:.3f}")
check("cottage has detailed geometry", tri_count(cot) >= 1800, str(tri_count(cot)))
door_faces = cb["Door_Teal"]
door_l = [to_cottage_local(cot.data.vertices[i].co) for p in door_faces for i in p.vertices]
door_zs = [p.z for p in door_l]
door_lx = [p.x for p in door_l]
door_ly = [p.y for p in door_l]
check("arched teal door is tall 0.8-0.95 m", 0.80 <= max(door_zs) - min(door_zs) <= 0.95, f"{max(door_zs)-min(door_zs):.2f}")
check("door is narrow 0.45-0.56 m", 0.45 <= max(door_lx) - min(door_lx) <= 0.56, f"{max(door_lx)-min(door_lx):.2f}")
check("door faces local front (-Y) wall", -0.88 <= sum(door_ly) / len(door_ly) <= -0.74 and max(door_ly) - min(door_ly) < 0.20,
      f"ly {min(door_ly):.2f}..{max(door_ly):.2f}")
glow_faces = cb["Window_Glow"]
check("three lit windows + lantern glow", len(glow_faces) >= 3, str(len(glow_faces)))
glow_centers = [to_cottage_local(p.center) for p in glow_faces]
check("gable window glow above door", any(abs(c.x) < 0.1 and c.y < -0.7 and c.z > 1.75 for c in glow_centers),
      str([(round(c.x, 2), round(c.y, 2), round(c.z, 2)) for c in glow_centers]))
check("lantern glow beside door", any(-0.30 < c.x < -0.05 and c.y < -0.8 and 0.95 < c.z < 1.25 for c in glow_centers),
      str([(round(c.x, 2), round(c.y, 2), round(c.z, 2)) for c in glow_centers]))
check("side wall windows glow", sum(1 for c in glow_centers if abs(c.x) > 0.9 and 0.9 < c.z < 1.3) >= 2,
      str([(round(c.x, 2), round(c.y, 2), round(c.z, 2)) for c in glow_centers]))
check("roof has four coral-rose shades", {"Roof_Coral", "Roof_Salmon", "Roof_Rose", "Roof_Deep"} <= set(cb))
check("chimney smoke puffs use smoke/mist mats", len(cb.get("Smoke_Pale", [])) + len(cb.get("Mist_Pale", [])) >= 10)

# ===========================================================================
# 6. Three pine trees
# ===========================================================================
pine_tops = []
for k in (1, 2, 3):
    po = obj(f"Pine_{k}")
    pnm = mat_names(po)
    check(f"Pine_{k} has trunk and foliage mats", {"Trunk_Dark", "Trunk_Light", "Pine_Deep", "Pine_Jade", "Pine_Teal", "Pine_Mint"} <= pnm, str(sorted(pnm)))
    pbm = bbox(po)
    check(f"Pine_{k} is a low-poly cone stack", tri_count(po) == 84, str(tri_count(po)))
    check(f"Pine_{k} trunk embeds below grass", pbm[2][0] < 0.05, f"{pbm[2][0]:.3f}")
    pine_tops.append(pbm[2][1])
check("pines descend in height left to right", pine_tops[0] > pine_tops[1] > pine_tops[2], str([round(v, 2) for v in pine_tops]))
check("tallest pine ~3.1 m, smallest ~2.3 m", 2.9 <= pine_tops[0] <= 3.25 and 2.15 <= pine_tops[2] <= 2.45, str([round(v, 2) for v in pine_tops]))
pine_centres = []
for k in (1, 2, 3):
    (px0, px1), (py0, py1), _ = bbox(obj(f"Pine_{k}"))
    pine_centres.append(((px0 + px1) / 2, (py0 + py1) / 2))
check("pines stand clear of each other", min(hypot(pine_centres[i][0] - pine_centres[j][0], pine_centres[i][1] - pine_centres[j][1]) for i in range(3) for j in range(i)) >= 2.0)
check("all pines sit inside the top outline", all(footprint_frac(*c) < 0.93 for c in pine_centres))

# ===========================================================================
# 7. Winding stone path and wooden fence
# ===========================================================================
path = obj("Stone_Path")
check("path uses four pastel stone shades", mat_names(path) == {"Path_Cream", "Path_Lilac", "Path_Sand", "Path_Shadow"}, str(sorted(mat_names(path))))
(px0, px1), (py0, py1), (pz0, pz1) = bbox(path)
check("path runs from cottage steps toward front-left rim", py0 < -2.5 and py1 > -0.8 and px0 < -0.7 and px1 > 0.55, f"x[{px0:.2f},{px1:.2f}] y[{py0:.2f},{py1:.2f}]")
check("path stones are embedded low", pz0 < 0.05 and pz1 < 0.30, f"z[{pz0:.2f},{pz1:.2f}]")
check("path has 10+ stepped stones", tri_count(path) >= 270, str(tri_count(path)))
top_stones = [p for p in faces_by_mat(path).get("Path_Cream", []) if p.normal.z > 0.8]
check("stone tops catch light", len(top_stones) >= 4, str(len(top_stones)))
pv = [Vector(v.co) for v in path.data.vertices]
x_early = sum(p.x for p in pv if p.y > -1.25) / max(1, sum(1 for p in pv if p.y > -1.25))
x_mid = sum(p.x for p in pv if -2.05 < p.y < -1.4) / max(1, sum(1 for p in pv if -2.05 < p.y < -1.4))
x_late = sum(p.x for p in pv if p.y < -2.3) / max(1, sum(1 for p in pv if p.y < -2.3))
check("path winds right then back left", x_mid - x_early > 0.3 and x_mid - x_late > 0.4, f"x early {x_early:.2f} mid {x_mid:.2f} late {x_late:.2f}")
check("path stays left of the pond", all(pond_metric(p.x, p.y) > 1.35 for p in pv), f"min pond metric {min(pond_metric(p.x, p.y) for p in pv):.2f}")
first_step = Vector((COTTAGE["x"], COTTAGE["y"], 0.0)) + Vector((cos(COTTAGE["rot"]) * 0.30 + sin(COTTAGE["rot"]) * 1.10, sin(COTTAGE["rot"]) * 0.30 - cos(COTTAGE["rot"]) * 1.10, 0.0))
check("path begins at the cottage steps", min(hypot(p.x - first_step.x, p.y - first_step.y) for p in pv) <= 0.36,
      f"{min(hypot(p.x - first_step.x, p.y - first_step.y) for p in pv):.2f}")

fence = obj("Fence")
check("fence uses warm timber tones", mat_names(fence) == {"Timber_Cocoa", "Timber_Light"}, str(sorted(mat_names(fence))))
(fx0, fx1), (fy0, fy1), (fz0, fz1) = bbox(fence)
check("fence follows left/front-left rim", fx0 < -2.6 and fx1 > -1.2 and fy0 < -2.3 and fy1 > -0.6, f"x[{fx0:.2f},{fx1:.2f}] y[{fy0:.2f},{fy1:.2f}]")
check("fence posts rise ~0.7 m above grass", 0.70 <= fz1 - fz0 <= 1.0, f"{fz0:.2f}..{fz1:.2f}")
check("fence has 4 posts (caps + finials) and 6 rails", len(fence.data.vertices) == 144 and tri_count(fence) == 216,
      f"v={len(fence.data.vertices)} t={tri_count(fence)}")
check("fence stands clear of the stepping stones", min((Vector((v.co.x, v.co.y, 0)) - Vector((p.x, p.y, 0))).length for v in fence.data.vertices for p in pv) > 0.16,
      f"{min((Vector((v.co.x, v.co.y, 0)) - Vector((p.x, p.y, 0))).length for v in fence.data.vertices for p in pv):.2f}")
check("fence lies inside island rim", all(footprint_frac(v.co.x, v.co.y) < 0.93 for v in fence.data.vertices))

# ===========================================================================
# 8. Satellite floating rocks
# ===========================================================================
rock_names = [f"FloatingRock_{k}" for k in range(1, 6)]
rock_tops, rock_bots = [], []
for rn in rock_names:
    ro = obj(rn)
    rnm = mat_names(ro)
    check(f"{rn} has grass cap and rock tail", len(rnm & GRASS) >= 4 and len(rnm & ROCK) >= 5, str(sorted(rnm)))
    (rx0, rx1), (ry0, ry1), (rz0, rz1) = bbox(ro)
    rock_tops.append(rz1)
    rock_bots.append(rz0)
    check(f"{rn} tapers to a lower point", 0.85 <= rz1 - rz0 <= 1.45, f"{rz0:.2f}..{rz1:.2f}")
    d = min_distance_between(ro, ib)
    check(f"{rn} detached from island body (>0.2 m gap)", d > 0.20, f"{d:.3f}")
    print(f"  {rn}: top {rz1:.2f} bottom {rz0:.2f} gap-to-island {d:.2f} m")
check("rock 3 carries a tiny flower", "Flower_Pink" in mat_names(obj("FloatingRock_3")))
check("satellite rocks float at varied heights", len({round(v, 1) for v in rock_tops}) >= 4, str([round(v, 2) for v in rock_tops]))
check("satellite rocks all round the island", min(bbox(obj(rn))[0][0] for rn in rock_names) < -4.0
      and max(bbox(obj(rn))[0][1] for rn in rock_names) > 5.0
      and min(bbox(obj(rn))[1][0] for rn in rock_names) < -3.0)

# ===========================================================================
# 9. Decor (bushes, boulders, wildflowers, grass tufts)
# ===========================================================================
decor = obj("Decor")
dm = mat_names(decor)
check("decor covers bushes, boulders, flowers and tufts",
      {"Leaf_Green", "Grass_Lime", "Flower_Pink", "Flower_Cream", "Flower_Butter", "Flower_Lavender", "Flower_Center", "Path_Lilac"} <= dm,
      str(sorted(dm)))
check("decor has 1500+ tiny facets", tri_count(decor) >= 1500, str(tri_count(decor)))
dbm = faces_by_mat(decor)
petal_faces = [p for name in ("Flower_Pink", "Flower_Cream", "Flower_Butter", "Flower_Lavender") for p in dbm.get(name, [])]
check("20 wildflowers with 5 petals each", len(petal_faces) >= 20 * 10, str(len(petal_faces)))
check("flowers stand on the grass", all(-0.1 < p.center.z < 0.8 for p in petal_faces))
check("decor stays on the island top", all(footprint_frac(v.co.x, v.co.y) < 0.95 and v.co.z < 0.9 for v in decor.data.vertices))
check("decor avoids the pond water", all(pond_metric(p.center.x, p.center.y) > 1.35 for p in petal_faces))

# ===========================================================================
# 10. Studio, lights, hero camera and render settings
# ===========================================================================
hero = obj("Cam_Hero")
check("hero camera is orthographic", hero.data.type == "ORTHO")
check("hero ortho scale frames the diorama", 14.5 <= hero.data.ortho_scale <= 16.5, f"{hero.data.ortho_scale:.2f}")
check("hero renders 1600x1000", (hero.get("res_x"), hero.get("res_y")) == (1600, 1000))
hdir = Vector((1.0, -0.94, 0.80)).normalized()
cam_z = hero.rotation_euler.to_matrix() @ Vector((0, 0, 1))
check("hero camera direction is isometric-style 3/4", cam_z.dot(hdir) > 0.9999 and abs(cam_z.z - hdir.z) < 0.01, f"dot {cam_z.dot(hdir):.5f}")
cam_el = math.degrees(math.asin(cam_z.z))
cam_az = math.degrees(atan2(cam_z.x, -cam_z.y))
check("hero elevation 29-32 deg and azimuth 44-49 deg", 29.0 <= cam_el <= 32.0 and 44.0 <= cam_az <= 49.0, f"el {cam_el:.1f} az {cam_az:.1f}")
check("hero camera sits far back on its axis", hero.location.length > 25.0, f"{hero.location.length:.1f}")
for cname, rx, ry in (("Cam_Detail", 1600, 1000), ("Cam_Waterfall", 1200, 1200), ("Cam_Top", 1400, 1000)):
    c = obj(cname)
    check(f"{cname} exists as 3/4 still camera ({rx}x{ry})", c.type == "CAMERA" and c.data.type == "PERSP" and (c.get("res_x"), c.get("res_y")) == (rx, ry))
check("scene active camera is Cam_Hero", scene.camera == hero)

lights = {o.name: o for o in studio.objects if o.type == "LIGHT"}
check("studio light rig complete", set(lights) == {"Key_Sun", "Fill_Sky", "Rim_Cool", "Bounce_Warm", "Lantern_Glow", "Window_Glow_Light"}, str(sorted(lights)))
key = lights["Key_Sun"].data
check("key is a soft sun (disc angle ~10 deg)", key.type == "SUN" and 0.12 <= key.angle <= 0.22, f"{key.angle:.3f}")
check("soft fill/rim/bounce area lights", all(lights[n].data.type == "AREA" and lights[n].data.shape == "DISK" for n in ("Fill_Sky", "Rim_Cool", "Bounce_Warm")))
check("warm lantern and window point lights", all(lights[n].data.type == "POINT" for n in ("Lantern_Glow", "Window_Glow_Light")))
check("all studio lights positive energy", all(o.data.energy > 0 for o in lights.values()))

backdrop = obj("Studio_Backdrop")
check("backdrop is a light-blue gradient emitter visible only to camera",
      backdrop.visible_camera and not backdrop.visible_diffuse and not backdrop.visible_glossy and not backdrop.visible_shadow)
bmat = backdrop.data.materials[0]
emit = next(n for n in bmat.node_tree.nodes if n.type == "EMISSION")
ramp = next(n for n in bmat.node_tree.nodes if n.type == "VALTORGB")
cols = [tuple(e.color)[:3] for e in ramp.color_ramp.elements]
check("backdrop gradient is pale sky blue", len(cols) == 4 and all(c[2] > c[0] and c[1] > c[0] and sum(c) / 3 > 0.45 for c in cols)
      and cols[0][2] > cols[-1][2] - 1e-6)
check("backdrop centre is light blue (not white/grey)", cols[1][2] - cols[1][0] >= 0.15, f"center {tuple(round(c, 2) for c in cols[1])}")
world = scene.world
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
check("world ambient is soft blue fill", tuple(round(c, 3) for c in bg.inputs["Color"].default_value[:3]) == (0.716, 0.831, 1.0)
      and 0.35 <= bg.inputs["Strength"].default_value <= 0.6)

check("render engine Cycles", scene.render.engine == "CYCLES")
check("view transform Standard (true pastel palette)", scene.view_settings.view_transform == "Standard")
check("film is opaque (no alpha)", not scene.render.film_transparent)
check("hero render resolution 1600x1000", (scene.render.resolution_x, scene.render.resolution_y) == (1600, 1000))

print(f"PASSED {PASS} assertions")
if FAIL:
    print(f"FAILED {len(FAIL)} assertions")
    for f in FAIL:
        print("  -", f)
    raise SystemExit(1)
print("ALL CHECKS PASSED")
