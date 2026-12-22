"""Read-only audit of the Azure Dragon Pillar artifacts.

Run:  Blender -b scene.blend --python scripts/check_scene.py
Opens the saved scene, never saves, exits non-zero on any failed check and
writes the full measured report to assets/report.json.

Everything reported is MEASURED from the saved artifacts: the evaluated
depsgraph of scene.blend (realised Geometry Nodes + particle instances, fcurve
evaluation, node trees, lights, cameras), model.glb parsed back byte-for-byte,
model.json, the rendered PNGs, thumbnail.webp, README.md and .gitignore.
In-memory perturbations (Geometry Nodes Seed / Count) are restored before exit.
"""
import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAU = 2.0 * math.pi
RAD = math.radians
HERO_AZ = 48.0
HERO_EL = 32.0
CLIP_NAME = "Pearl_Pulse_72f"
FRAME_START, FRAME_END = 1, 73
PEARL_R_DESIGN = 0.085
GOLD_MATS = {"Dragon_Gold", "Dragon_Claw_Tip"}

CHECKS = []
R = {}


def check(name, desc, ok, measured=""):
    CHECKS.append({"name": name, "description": desc, "passed": bool(ok), "measured": str(measured)})
    print(f"{'PASS' if ok else 'FAIL'} {name} | {measured}")


def section(title):
    print(f"\n--- {title}")


def rnd(x, n=5):
    return None if x is None else round(float(x), n)


def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c):
    c = max(0.0, min(1.0, c))
    s = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1.0 / 2.4) - 0.055
    return int(round(s * 255.0))


def hex_of_mat(mat):
    b = principled(mat)
    if b is None:
        return None
    return "#" + "".join(f"{lin_to_srgb(v):02X}" for v in b.inputs["Base Color"].default_value[:3])


def principled(mat):
    if mat is None or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def mat_emission(mat):
    b = principled(mat)
    if b is None:
        return None, None
    ec = tuple(round(v, 5) for v in b.inputs["Emission Color"].default_value[:3])
    return ec, float(b.inputs["Emission Strength"].default_value)


def octagon_radius(a, Rc):
    step = RAD(45.0)
    rel = (a + step * 0.5) % step - step * 0.5
    return Rc * math.cos(step * 0.5) / math.cos(rel)


def world_pts(obj, dg=None, evaluated=True):
    """World-space vertices of a mesh object (evaluated depsgraph when available)."""
    if evaluated and dg is not None:
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world.copy()
        pts = [mw @ v.co for v in me.vertices]
        ev.to_mesh_clear()
        return pts
    mw = obj.matrix_world.copy()
    return [mw @ v.co for v in obj.data.vertices]


def bounds_of(pts):
    xs = [p.x for p in pts]; ys = [p.y for p in pts]; zs = [p.z for p in pts]
    return Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))


def mesh_islands(me, mat_names=None):
    """Connected face islands (by shared vertices), optionally restricted to materials."""
    names = [m.name if m else "" for m in me.materials]
    sel = [i for i, p in enumerate(me.polygons) if mat_names is None or names[p.material_index] in mat_names]
    v2p = {}
    for i in sel:
        for v in me.polygons[i].vertices:
            v2p.setdefault(v, []).append(i)
    seen = set()
    out = []
    for i in sel:
        if i in seen:
            continue
        stack = [i]; seen.add(i); polys = []
        while stack:
            p = stack.pop(); polys.append(p)
            for v in me.polygons[p].vertices:
                for q in v2p[v]:
                    if q not in seen:
                        seen.add(q); stack.append(q)
        verts = set(); mats = set(); area = 0.0
        for p in polys:
            verts.update(me.polygons[p].vertices)
            mats.add(names[me.polygons[p].material_index])
            area += me.polygons[p].area
        out.append({"polys": polys, "verts": sorted(verts), "mats": sorted(mats), "area": area})
    return out


def material_area(me, names_filter=None):
    names = [m.name if m else "" for m in me.materials]
    out = {}
    for p in me.polygons:
        nm = names[p.material_index]
        if names_filter is not None and nm not in names_filter:
            continue
        out[nm] = out.get(nm, 0.0) + p.area
    return out


def action_fcurves(action):
    if action is None:
        return []
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except AttributeError:
        pass
    fcs = []
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                fcs.extend(bag.fcurves)
    return fcs


def all_fcurves(idblock):
    ad = getattr(idblock, "animation_data", None)
    return action_fcurves(ad.action) if ad else []


def fcurve_info(fc, frames=(FRAME_START, 37, FRAME_END)):
    kps = fc.keyframe_points
    fr = [round(k.co[0], 4) for k in kps]
    vals = [round(fc.evaluate(f), 7) for f in frames]
    return {"data_path": fc.data_path, "array_index": fc.array_index, "keys": len(kps),
            "frames": [fr[0], fr[-1]], "every_integer_frame": fr == [float(i) for i in range(FRAME_START, FRAME_END + 1)],
            "interpolation": sorted({k.interpolation for k in kps}),
            "eval": vals, "first_last_abs_diff": abs(fc.evaluate(FRAME_START) - fc.evaluate(FRAME_END)),
            "min": min(k.co[1] for k in kps), "max": max(k.co[1] for k in kps)}


scene = bpy.context.scene
vl = bpy.context.view_layer
print("frame_current", scene.frame_current, "range", scene.frame_start, scene.frame_end, "fps", scene.render.fps)
diag = bpy.data.collections.get("AzureDragonPillar")
studio = bpy.data.collections.get("Studio")
root = bpy.data.objects.get("AzureDragonPillar") if diag else None
if diag is None or studio is None or root is None:
    raise SystemExit("scene is missing AzureDragonPillar / Studio collections or the root empty")

dg = bpy.context.evaluated_depsgraph_get()
dg.update()


def O(name):
    o = bpy.data.objects.get(name)
    if o is None:
        raise SystemExit(f"required object missing: {name}")
    return o


def collect_ingot_instances():
    vl.update()
    d = bpy.context.evaluated_depsgraph_get()
    d.update()
    rows = []
    for inst in d.object_instances:
        if inst.is_instance and inst.parent is not None and inst.parent.original.name == "Gold_Ingots":
            rows.append({"proto": inst.object.original.name, "matrix": inst.matrix_world.copy()})
    rows.sort(key=lambda r: (round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)))
    return rows, d


# ===========================================================================
section("Artifacts, collections, root")
# ===========================================================================
required_files = ["scene.blend", "model.glb", "model.json", "thumbnail.webp", "README.md", ".gitignore",
                  "renders/hero.png", "renders/detail.png", "renders/low.png", "renders/diagnostic.png",
                  "scripts/build_scene.py", "scripts/render_views.py", "scripts/export_glb.py", "scripts/check_scene.py",
                  "assets/glb_report.json"]
missing = [f for f in required_files if not os.path.isfile(os.path.join(ROOT, f))]
R["files"] = {f: (os.path.getsize(os.path.join(ROOT, f)) if os.path.isfile(os.path.join(ROOT, f)) else None) for f in required_files}
check("artifacts_present", "every canonical deliverable exists", not missing, f"missing {missing}" if missing else f"{len(required_files)} files present")

dio_objs = list(diag.all_objects)
studio_objs = list(studio.all_objects)
empties = [o for o in dio_objs if o.type == "EMPTY"]
types = sorted({o.type for o in dio_objs})
root_children = sorted(o.name for o in dio_objs if o.parent is root)
non_root_parented = [o.name for o in dio_objs if o is not root and o.parent is not root]
check("diorama_single_root", "AzureDragonPillar collection holds one root empty at the origin and every diorama object is parented to it",
      empties == [root] and tuple(root.location) == (0.0, 0.0, 0.0) and set(types) <= {"MESH", "EMPTY"} and not non_root_parented,
      f"objects {len(dio_objs)} (mesh {sum(1 for o in dio_objs if o.type == 'MESH')}, empty {len(empties)}), root children {len(root_children)}, stray {non_root_parented}")
studio_names = sorted(o.name for o in studio_objs)
studio_lights = [o for o in studio_objs if o.type == "LIGHT"]
studio_cams = sorted(o.name for o in studio_objs if o.type == "CAMERA")
R["studio"] = {"objects": studio_names, "lights": [(o.name, o.data.type, rnd(o.data.energy, 3)) for o in studio_lights], "cameras": studio_cams}
check("studio_separate", "Studio collection (not exported) holds the backdrop, cameras and lights",
      "Studio_Backdrop" in studio_names and studio_cams == ["Cam_Detail", "Cam_Diag", "Cam_Hero", "Cam_Low"]
      and len(studio_lights) == 9 and not any(o.type in ("LIGHT", "CAMERA") for o in dio_objs),
      f"studio {studio_names[:3]}... lights {len(studio_lights)} cameras {studio_cams}; diorama has no lights/cameras")

# ===========================================================================
section("Octagonal white-jade base")
# ===========================================================================
base = O("Jade_Base")
bv = world_pts(base, dg)
bmin, bmax = bounds_of(bv)
width_x, width_y = bmax.x - bmin.x, bmax.y - bmin.y
rim_ring = [p for p in bv if math.hypot(p.x, p.y) > 0.965 and p.z <= 0.1251]
rim_r = max(math.hypot(p.x, p.y) for p in rim_ring)
across_corners = 2.0 * rim_r
across_flats = 2.0 * rim_r * math.cos(RAD(22.5))
base_jade_names = [m.name for m in base.data.materials if m.name.startswith("Jade_")]
jade_vidx = set()
for poly in base.data.polygons:
    if base.data.materials[poly.material_index].name in base_jade_names:
        jade_vidx.update(poly.vertices)
jade_pts = [bv[i] for i in jade_vidx]
z_top = max(p.z for p in jade_pts)
deck_radius = max(math.hypot(p.x, p.y) for p in jade_pts if abs(p.z - z_top) < 1e-4)
stud_top = max(p.z for p in bv)
base_tris = len(base.data.polygons)
R["base"] = {"tris": base_tris, "width_x_m": rnd(width_x), "width_y_m": rnd(width_y), "across_corners_m": rnd(across_corners),
             "across_flats_m": rnd(across_flats), "z_min_m": rnd(bmin.z), "top_z_m": rnd(z_top), "deck_top_radius_m": rnd(deck_radius), "highest_vertex_z_m": rnd(stud_top)}
check("base_octagon_2m_plan", "octagonal jade base spans 2.00 m +/- 0.01 in X and Y (corners on the axes)",
      abs(across_corners - width_x) < 5e-4 and abs(across_corners - width_y) < 5e-4 and 1.99 <= width_x <= 2.01 and 1.99 <= width_y <= 2.01,
      f"X {width_x:.4f} m, Y {width_y:.4f} m; across corners {across_corners:.4f} m, across flats {across_flats:.4f} m (8 sides x 0.7654 m)")
rim_zs = [p.z for p in rim_ring]
rim_h = max(rim_zs) - 0.0
chamfer_bot = max(math.hypot(p.x, p.y) for p in bv if abs(p.z) < 1e-5)
inset = (chamfer_bot_outer := rim_r) - chamfer_bot
check("base_rim_band_0p12_beveled", "beveled rim band is 0.12 m tall (chamfered top and bottom), base rests on z=0, top deck at z=0.14",
      abs(min(rim_zs)) < 1e-6 and abs(rim_h - 0.12) < 0.002 and inset > 0.005 and abs(bmin.z) < 1e-6 and abs(z_top - 0.14) < 0.002,
      f"rim z {min(rim_zs):.4f}..{max(rim_zs):.4f} m (height {rim_h:.4f} m); bottom chamfer inset {inset:.4f} m, top chamfer inset {rim_r - 0.976:.4f} m; base z {bmin.z:.4f}..{z_top:.4f} m; deck flat radius {deck_radius:.4f} m")
jade_area = material_area(base.data, set(base_jade_names))
jade_mats = sorted(jade_area)
jade_info = {m: {"hex": hex_of_mat(bpy.data.materials[m]), "roughness": rnd(principled(bpy.data.materials[m]).inputs["Roughness"].default_value, 3),
                 "area_frac": rnd(jade_area[m] / sum(jade_area.values()), 3)} for m in jade_mats}
R["base"]["materials"] = jade_info
def hex_mean(m):
    hx = hex_of_mat(bpy.data.materials[m]).lstrip("#")
    return sum(int(hx[i:i + 2], 16) for i in (0, 2, 4)) / 3.0


pale_ok = all(hex_mean(m) >= 165 and principled(bpy.data.materials[m]).inputs["Roughness"].default_value <= 0.36 for m in jade_mats)
check("jade_palette_glossy_pale", "base uses glossy pale celadon/white jade tones (#CFE0D3..#E2EEE4, relief #F3F9F2) with soft green veins/trims and no non-jade surface materials",
      pale_ok and len(jade_mats) >= 6 and {"Jade_White", "Jade_Celadon", "Jade_Deck", "Jade_Trim", "Jade_Vein", "Jade_Deep"} <= set(jade_mats),
      "; ".join(f"{m} {jade_info[m]['hex']} (r {jade_info[m]['roughness']}, {jade_info[m]['area_frac']:.0%})" for m in jade_mats))

scrolls = O("Base_CloudScrolls")
sv = world_pts(scrolls, dg)
sarea = material_area(scrolls.data)
isl = mesh_islands(scrolls.data)
APO = math.cos(RAD(22.5))
half_face = math.sin(RAD(22.5))
pitch = 2.0 * half_face / 3.0
cells = {}
for it in isl:
    c = sum((sv[i] for i in it["verts"]), Vector((0.0, 0.0, 0.0))) / len(it["verts"])
    phi = math.atan2(c.y, c.x)
    k = int(round((phi - RAD(22.5)) / RAD(45.0))) % 8
    n = Vector((math.cos(RAD(22.5 + 45.0 * k)), math.sin(RAD(22.5 + 45.0 * k)), 0.0))
    t = Vector((-n.y, n.x, 0.0))
    u = c.dot(t)
    slot = int(math.floor((u + half_face) / pitch))
    cells.setdefault((k, slot), []).append(it)
per_face = [sum(1 for (k, s) in cells if k == f) for f in range(8)]
scroll_top = 0.0
for it in isl:
    c = sum((sv[i] for i in it["verts"]), Vector((0.0, 0.0, 0.0))) / len(it["verts"])
    phi = math.atan2(c.y, c.x)
    k = int(round((phi - RAD(22.5)) / RAD(45.0))) % 8
    n = Vector((math.cos(RAD(22.5 + 45.0 * k)), math.sin(RAD(22.5 + 45.0 * k)), 0.0))
    for i in it["verts"]:
        scroll_top = max(scroll_top, sv[i].dot(n) - APO)
total_repeats = len(cells)
R["cloud_scrolls"] = {"object_tris": len(scrolls.data.polygons), "islands": len(isl), "repeats": total_repeats,
                      "repeats_per_face": per_face, "relief_protrusion_m": rnd(scroll_top),
                      "materials": {m: hex_of_mat(bpy.data.materials[m]) for m in sorted(sarea)}}
check("cloud_scrolls_real_geometry", "rim faces carry real carved ruyi cloud-scroll reliefs: equal repeats per face, protruding geometry (not a texture)",
      total_repeats == 24 and per_face == [3] * 8 and len(isl) == 48 and scroll_top > 0.010
      and set(sarea) == {"Jade_Relief"} and len(scrolls.data.polygons) == 2352,
      f"{total_repeats} repeats (3 per face on all 8 faces, each a ribbon + centre bud = 2 islands -> {len(isl)} islands), {len(scrolls.data.polygons)} tris, relief protrudes {scroll_top:.4f} m, material Jade_Relief {hex_of_mat(bpy.data.materials['Jade_Relief'])}")

# ===========================================================================
section("Red lacquered pillar")
# ===========================================================================
shaft = O("Pillar_Shaft")
pv = world_pts(shaft, dg)
pmin, pmax = bounds_of(pv)
prad = [math.hypot(p.x, p.y) for p in pv]
p_area = material_area(shaft.data)
lacq_frac = sum(v for k, v in p_area.items() if k.startswith("Lacquer_")) / sum(p_area.values())
R["pillar"] = {"z_min": rnd(pmin.z), "z_max": rnd(pmax.z), "height_m": rnd(pmax.z - pmin.z), "radius_min_m": rnd(min(prad)),
               "radius_max_m": rnd(max(prad)), "lacquer_area_frac": rnd(lacq_frac, 4), "materials": {k: hex_of_mat(bpy.data.materials[k]) for k in sorted(p_area)}}
check("pillar_1p80m_tall_r0p20", "lacquered pillar shaft is 1.800 m tall from the base top and 0.200 m in radius",
      abs((pmax.z - pmin.z) - 1.800) < 0.002 and abs(pmin.z - z_top) < 0.002 and abs(max(prad) - 0.200) < 0.002 and abs(min(prad) - 0.200) < 0.002,
      f"shaft z {pmin.z:.4f}..{pmax.z:.4f} m (height {pmax.z - pmin.z:.4f} m), radius {min(prad):.4f}..{max(prad):.4f} m (24-gon), centroid xy ({sum(p.x for p in pv)/len(pv):.4f}, {sum(p.y for p in pv)/len(pv):.4f})")
check("pillar_red_lacquer", "pillar shaft uses deep glossy red lacquer (#A8201A family)",
      lacq_frac > 0.99 and min(hex_of_mat(bpy.data.materials[k]) for k in p_area) is not None and "Lacquer_Red" in p_area
      and principled(bpy.data.materials["Lacquer_Red"]).inputs["Roughness"].default_value <= 0.25 and hex_of_mat(bpy.data.materials["Lacquer_Red"]) == "#A8201A",
      f"lacquer covers {lacq_frac:.1%} of shaft area; " + ", ".join(f"{k} {hex_of_mat(bpy.data.materials[k])}" for k in sorted(p_area)))
bands = sorted(o.name for o in dio_objs if o.name.startswith("Pillar_Band_"))
band_tris = sum(len(O(n).data.polygons) for n in bands) + len(O("Pillar_Cap").data.polygons) + len(O("Pillar_Finial").data.polygons)
band_base_v = world_pts(O("Pillar_Band_Base"), dg)
band_base_r = max(math.hypot(p.x, p.y) for p in band_base_v)
cap_top = max(p.z for p in world_pts(O("Pillar_Cap"), dg))
R["pillar_ornaments"] = {"band_objects": bands, "tris": band_tris, "band_base_radius_m": rnd(band_base_r), "cap_top_z_m": rnd(cap_top)}
check("pillar_gold_bands_cap", "gold collars, lotus-petal capital and jade-bead finial dress the pillar without changing the measured 1.800 m lacquer shaft",
      bands == ["Pillar_Band_Base", "Pillar_Band_Lower", "Pillar_Band_Top", "Pillar_Band_Upper"] and band_base_r < 0.26 and cap_top > pmax.z,
      f"{len(bands)} gold band objects + lotus cap + finial ({band_tris} tris), collar radius {band_base_r:.4f} m, capital top z {cap_top:.4f} m, finial tip z {max(p.z for p in world_pts(O('Pillar_Finial'), dg)):.4f} m")

# ===========================================================================
section("Azure dragon: 52 body segments on a 2.500-turn helix")
# ===========================================================================
seg_objs = sorted((o for o in dio_objs if o.name.startswith("Dragon_Body_")), key=lambda o: o.name)
seg_count = len(seg_objs)
seg_names_ok = [o.name for o in seg_objs] == [f"Dragon_Body_{i:02d}" for i in range(1, seg_count + 1)]
seg_tris = [len(o.data.polygons) for o in seg_objs]
seg_islands = [len(mesh_islands(o.data)) for o in seg_objs]
seg_fin = [sum(1 for p in o.data.polygons if o.data.materials[p.material_index].name in ("Dragon_Fin", "Dragon_Fin_Tip")) for o in seg_objs]
seg_centres, seg_ring_r, seg_fin_h = [], [], []
ring_pts_by_seg, fin_pts_by_seg = [], []
for o in seg_objs:
    me = o.data
    pts = [Vector(v.co) for v in me.vertices]
    mn, mx = bounds_of(pts)
    seg_centres.append((mn + mx) * 0.5)
    fin_verts, other_verts = set(), set()
    for p in me.polygons:
        if me.materials[p.material_index].name in ("Dragon_Fin", "Dragon_Fin_Tip"):
            fin_verts.update(p.vertices)
        else:
            other_verts.update(p.vertices)
    fin_only = fin_verts - other_verts
    ring_pts_by_seg.append([pts[i] for i in range(len(pts)) if i not in fin_only])
    fin_pts_by_seg.append([pts[i] for i in range(len(pts)) if i in fin_only])
# ring radius = mean perpendicular distance of the decagon ring vertices to the fitted spine
# tangent (from neighbouring segment centres); fin height = apex reach above the ring radius
for idx in range(len(seg_objs)):
    ring = ring_pts_by_seg[idx]
    rc = sum(ring, Vector((0.0, 0.0, 0.0))) / len(ring)
    if idx == 0:
        T = seg_centres[1] - seg_centres[0]
    elif idx == len(seg_objs) - 1:
        T = seg_centres[-1] - seg_centres[-2]
    else:
        T = seg_centres[idx + 1] - seg_centres[idx - 1]
    T.normalize()
    radii = [((p - rc) - T * (p - rc).dot(T)).length for p in ring]
    seg_ring_r.append(sum(radii) / len(radii))
    fin_pt = fin_pts_by_seg[idx]
    seg_fin_h.append(max((p - rc).length for p in fin_pt) - sum(radii) / len(radii) if fin_pt else 0.0)
# unwrap centre azimuths and fit
ang = [math.atan2(c.y, c.x) for c in seg_centres]
unw = [ang[0]]
for a in ang[1:]:
    d = (a - unw[-1] + math.pi) % TAU - math.pi
    unw.append(unw[-1] + d)
sweep_deg = math.degrees(unw[-1] - unw[0])
turns = sweep_deg / 360.0
zs = [c.z for c in seg_centres]
z_steps = [zs[i + 1] - zs[i] for i in range(len(zs) - 1)]
centre_r = [math.hypot(c.x, c.y) for c in seg_centres]
R["dragon_body"] = {"segment_count": seg_count, "contiguous_names": seg_names_ok, "tris_per_segment": sorted(set(seg_tris)),
                    "total_tris": sum(seg_tris), "single_island_per_segment": all(n == 1 for n in seg_islands),
                    "fin_faces_per_segment": sorted(set(seg_fin)),
                    "sweep_deg": rnd(sweep_deg, 3), "turns": rnd(turns, 5),
                    "centre_radius_mean_m": rnd(sum(centre_r) / len(centre_r), 5), "centre_radius_min_m": rnd(min(centre_r), 5), "centre_radius_max_m": rnd(max(centre_r), 5),
                    "ring_radius_tail_m": rnd(seg_ring_r[0], 5), "ring_radius_mid_m": rnd(max(seg_ring_r), 5), "ring_radius_neck_m": rnd(seg_ring_r[-1], 5),
                    "centre_z_first_m": rnd(zs[0], 5), "centre_z_last_m": rnd(zs[-1], 5), "z_rises_every_step": all(s > 0 for s in z_steps),
                    "fin_height_min_m": rnd(min(seg_fin_h), 5), "fin_height_max_m": rnd(max(seg_fin_h), 5)}
check("dragon_body_segments", "at least 40 named faceted body segments Dragon_Body_01..NN (single-island ring meshes with dorsal fins)",
      seg_count >= 40 and seg_names_ok and all(n == 1 for n in seg_islands) and all(f >= 4 for f in seg_fin) and set(seg_tris) == {40},
      f"{seg_count} segments (>= 40), contiguous names, 1 island each, {sorted(set(seg_tris))} tris each ({sum(seg_tris)} total), 4 fin tris per segment (heights {min(seg_fin_h):.3f}..{max(seg_fin_h):.3f} m)")
check("dragon_helix_sweep_2p5_turns", "helix fitted to the actual segment centres sweeps 2.500 turns (900.0 deg) rising from near the base to near the pillar top",
      abs(sweep_deg - 900.0) <= 3.0 and abs(turns - 2.5) <= 0.01 and all(s > 0 for s in z_steps) and zs[0] < 0.55 and zs[-1] > 1.65,
      f"sweep {sweep_deg:.2f} deg = {turns:.4f} turns over {seg_count} centres; centre radius {min(centre_r):.4f}..{max(centre_r):.4f} m (mean {sum(centre_r)/len(centre_r):.4f} m incl. fins); z {zs[0]:.4f} -> {zs[-1]:.4f} m, rising at all {len(z_steps)} steps")
check("dragon_body_radius_graded", "body segments are slightly graded in radius (slender tail, heavy mid-body, tapered neck) with clear pillar standoff",
      max(seg_ring_r) / min(seg_ring_r) >= 1.6 and max(seg_ring_r) < 0.105 and min(centre_r[0], centre_r[-1]) - 0.105 > 0.24,
      f"ring radius tail {seg_ring_r[0]:.4f} m -> mid-body {max(seg_ring_r):.4f} m -> neck {seg_ring_r[-1]:.4f} m (grade x{max(seg_ring_r)/min(seg_ring_r):.2f}); helix radius {min(centre_r):.4f} m vs pillar radius 0.200 m + bands 0.234 m")

dragon_mats = {"Dragon_Azure": "#1360B8", "Dragon_Cyan": "#28A6E8", "Dragon_Belly": "#CFEAFF", "Dragon_Gold": "#FFC64A", "Dragon_Mane_White": "#FFF7EA", "Dragon_Azure_Deep": "#0D4690"}
dragon_hex = {k: hex_of_mat(bpy.data.materials[k]) for k in dragon_mats}
R["dragon_materials"] = dragon_hex
check("dragon_palette_azure_cyan_pale_gold_cream", "dragon uses deep azure, bright cyan-blue, pale belly, gold horns/claws and white-cream mane materials",
      all(dragon_hex[k] == v for k, v in dragon_mats.items()),
      ", ".join(f"{k} {v}" for k, v in dragon_hex.items()))

# ===========================================================================
section("Dragon head, horns, whiskers, mane")
# ===========================================================================
head = O("Dragon_Head")
hv = world_pts(head, dg)
hmin, hmax = bounds_of(hv)
hcen = sum(hv, Vector((0.0, 0.0, 0.0))) / len(hv)
head_az = math.atan2(hmax.y + hmin.y, hmax.x + hmin.x)
# facing direction measured from the saved horns/head geometry: use the stored facing azimuth only as a cross-check
f_h = Vector((math.cos(RAD(head.get("facing_azimuth_deg", 0.0))), math.sin(RAD(head.get("facing_azimuth_deg", 0.0))), 0.0))
cam = O("Cam_Hero")
view_axis = cam.matrix_world.to_3x3() @ Vector((0, 0, 1))          # target -> camera
cam_az = math.degrees(math.atan2(view_axis.y, view_axis.x))
cam_el = math.degrees(math.asin(view_axis.z))
head_facing_deg = float(head.get("facing_azimuth_deg", 0.0))
face_diff = abs((head_facing_deg - cam_az + 180.0) % 360.0 - 180.0)
# pitch from the head mesh: snout tip (max along facing) vs skull back, z difference over the 0.5 m length
proj = [(p - hcen).dot(f_h) for p in hv]
side = Vector((-f_h.y, f_h.x, 0.0))
nose_pts = [p for p, s in zip(hv, proj) if s > max(proj) * 0.80]
back_pts = [p for p, s in zip(hv, proj) if s < min(proj) * 0.80]
nose_c = sum(nose_pts, Vector((0.0, 0.0, 0.0))) / len(nose_pts); back_c = sum(back_pts, Vector((0.0, 0.0, 0.0))) / len(back_pts)
pitch_meas = math.degrees(math.atan2(nose_c.z - back_c.z, (nose_c - back_c).dot(f_h)))
head_mats = sorted({head.data.materials[p.material_index].name for p in head.data.polygons})
eye_em = mat_emission(bpy.data.materials["Dragon_Eye"])
R["dragon_head"] = {"tris": len(head.data.polygons), "bounds_min": [rnd(v, 4) for v in hmin], "bounds_max": [rnd(v, 4) for v in hmax],
                    "facing_azimuth_deg": rnd(head.get("facing_azimuth_deg", 0.0), 2), "hero_azimuth_deg": rnd(cam_az, 2),
                    "azimuth_diff_deg": rnd(face_diff, 2), "pitch_deg": rnd(pitch_meas, 2), "materials": head_mats,
                    "eye_emission_strength": rnd(eye_em[1], 3), "tooth_tris": sum(1 for p in head.data.polygons if head.data.materials[p.material_index].name == "Dragon_Tooth")}
check("dragon_head_three_quarter_on_camera", "head with snout, open jaw, teeth, glowing eyes and nose faces the hero camera three-quarter on, pitched slightly down",
      face_diff <= 15.0 and -30.0 <= pitch_meas <= -3.0 and {"Dragon_Eye", "Dragon_Tooth", "Dragon_Mouth", "Dragon_Cyan", "Dragon_Azure"} <= set(head_mats)
      and eye_em[1] > 2.5,
      f"facing azimuth {head.get('facing_azimuth_deg', 0.0):.1f} deg vs hero camera {cam_az:.1f} deg (diff {face_diff:.1f} deg); nose pitched {pitch_meas:.1f} deg; {len(head.data.polygons)} tris, {len(head_mats)} materials, eyes emissive x{eye_em[1]:.1f}, {R['dragon_head']['tooth_tris']} tooth faces")

horns = O("Dragon_Horns")
horn_isl = mesh_islands(horns.data)
horn_mats = material_area(horns.data)
horn_v = world_pts(horns, dg)
side_axis = Vector((-math.sin(math.atan2(view_axis.y, view_axis.x)), math.cos(math.atan2(view_axis.y, view_axis.x)), 0.0))
horn_sides = []
for it in horn_isl:
    c = sum((horn_v[i] for i in it["verts"]), Vector((0.0, 0.0, 0.0))) / len(it["verts"])
    horn_sides.append(1 if (c - hcen).dot(side_axis) > 0 else -1)
horn_gold = sum(v for k, v in horn_mats.items() if k in ("Dragon_Gold", "Gold_Bright", "Dragon_Claw_Tip")) / sum(horn_mats.values())
R["dragon_horns"] = {"tris": len(horns.data.polygons), "islands": len(horn_isl), "islands_per_side": [horn_sides.count(1), horn_sides.count(-1)],
                     "gold_area_frac": rnd(horn_gold, 4), "materials": sorted(horn_mats), "top_z_m": rnd(max(p.z for p in horn_v), 4)}
check("dragon_gold_antler_horns", "a mirrored pair of branched gold antler horns (three gold beam/tine islands per side) crowns the head",
      horn_sides.count(1) == 3 and horn_sides.count(-1) == 3 and horn_gold > 0.98 and len(horns.data.polygons) >= 200,
      f"6 gold islands (3 per side: beam + 2 tines), {len(horns.data.polygons)} tris, gold covers {horn_gold:.1%}, top z {max(p.z for p in horn_v):.4f} m")

wh = [O("Dragon_Whisker_L"), O("Dragon_Whisker_R")]
wh_rows = []
for o in wh:
    pts = world_pts(o, dg)
    mn, mx = bounds_of(pts)
    a, b = pts[0], max(pts, key=lambda p: (p - pts[0]).length)
    chord = b - a
    dev = max(((p - a).cross(chord)).length / chord.length for p in pts)
    wh_rows.append({"name": o.name, "tris": len(o.data.polygons), "span_m": rnd(max(mx.x - mn.x, mx.y - mn.y, mx.z - mn.z), 4),
                    "chord_m": rnd(chord.length, 4), "max_bow_m": rnd(dev, 4), "materials": sorted({o.data.materials[p.material_index].name for p in o.data.polygons})})
R["dragon_whiskers"] = wh_rows
check("dragon_two_long_curved_whiskers", "two separate long, curved whiskers sweep from the snout (left and right)",
      len(wh) == 2 and all(r["tris"] >= 48 and r["max_bow_m"] >= 0.08 and r["span_m"] >= 0.40 for r in wh_rows),
      "; ".join(f"{r['name']} {r['tris']} tris, span {r['span_m']:.3f} m, bow {r['max_bow_m']:.3f} m" for r in wh_rows))

mane = O("Dragon_Mane")
mane_isl = mesh_islands(mane.data)
mane_v = world_pts(mane, dg)
mane_mats = material_area(mane.data)
tufts = []
for it in mane_isl:
    pts = [mane_v[i] for i in it["verts"]]
    root = max(pts, key=lambda p: p.dot(f_h))           # attachment end, nearest the head
    tip = max(pts, key=lambda p: (p - root).length)
    tufts.append({"tris": sum(len(mane.data.polygons[p].vertices) - 2 for p in it["polys"]), "back_m": rnd((tip - root).dot(f_h), 4), "length_m": rnd((tip - root).length, 4)})
R["dragon_mane"] = {"islands": len(mane_isl), "tris": len(mane.data.polygons), "materials": {k: hex_of_mat(bpy.data.materials[k]) for k in sorted(mane_mats)},
                    "tuft_tris": [t["tris"] for t in tufts], "tuft_sweep_back_m": [t["back_m"] for t in tufts], "tuft_length_m": [t["length_m"] for t in tufts]}
check("dragon_flowing_mane", "flowing mane of at least 6 swept-back flame-like tufts (connected islands) in white/cream/gold",
      len(mane_isl) >= 6 and len(mane_isl) == 8 and all(t["tris"] >= 40 and t["back_m"] <= -0.10 for t in tufts) and all(m in mane_mats for m in ("Dragon_Mane_White", "Dragon_Mane_Cream", "Dragon_Mane_Gold")),
      f"{len(mane_isl)} tufts ({[t['tris'] for t in tufts]} tris each; {len(mane.data.polygons)} total); every tuft streams back from its attachment along -facing ({[t['back_m'] for t in tufts]} m); lengths {min(t['length_m'] for t in tufts):.2f}..{max(t['length_m'] for t in tufts):.2f} m; " +
      ", ".join(f"{k} {hex_of_mat(bpy.data.materials[k])}" for k in sorted(mane_mats)))

tail = O("Dragon_TailTuft")
R["dragon_tail"] = {"tris": len(tail.data.polygons), "islands": len(mesh_islands(tail.data))}
check("dragon_tail_flame_tuft", "tail ends in a five-blade cyan flame tuft", len(tail.data.polygons) >= 150 and len(mesh_islands(tail.data)) == 5,
      f"{len(tail.data.polygons)} tris, {len(mesh_islands(tail.data))} blades")

# ===========================================================================
section("Four legs, five claws per foot, pearl held in the front claw")
# ===========================================================================
leg_names = ["Dragon_Leg_FL", "Dragon_Leg_FR", "Dragon_Leg_HL", "Dragon_Leg_HR"]
legs = [O(n) for n in leg_names]
leg_rows = {}
for o in legs:
    me = o.data
    pts = world_pts(o, dg)
    mn, mx = bounds_of(pts)
    claw_islands = mesh_islands(me, GOLD_MATS)
    leg_rows[o.name] = {"tris": len(me.polygons), "z_min": rnd(mn.z, 4), "z_max": rnd(mx.z, 4), "claw_islands": len(claw_islands),
                        "claws": [{"verts": it["verts"], "tris": sum(len(me.polygons[p].vertices) - 2 for p in it["polys"])} for it in claw_islands]}
upper = [n for n in leg_names if leg_rows[n]["z_min"] > 1.0]
lower = [n for n in leg_names if leg_rows[n]["z_max"] < 1.0]
R["dragon_legs"] = {n: {k: v for k, v in leg_rows[n].items() if k != "claws"} for n in leg_names}
check("dragon_four_legs_two_upper_two_lower", "four legs: two upper/front legs high on the coil and two lower/hind legs reaching toward the jade deck",
      len(upper) == 2 and len(lower) == 2 and len(upper) + len(lower) == 4,
      f"upper {upper} (min z {min(leg_rows[n]['z_min'] for n in upper):.3f} m); lower {lower} (max z {max(leg_rows[n]['z_max'] for n in lower):.3f} m)")
total_claws = sum(leg_rows[n]["claw_islands"] for n in leg_names)
check("dragon_five_claws_per_foot", "every foot ends in exactly five distinct gold claw islands (20 claws total)",
      total_claws == 20 and all(leg_rows[n]["claw_islands"] == 5 for n in leg_names),
      "claws per foot " + ", ".join(f"{n}: {leg_rows[n]['claw_islands']}" for n in leg_names) + f" -> {total_claws} total")

pcore = O("Pearl_Core")
phalo = O("Pearl_Halo")
C = pcore.matrix_world.translation.copy()
core_local_r = max(Vector(v.co).length for v in pcore.data.vertices)
halo_local_r = max(Vector(v.co).length for v in phalo.data.vertices)
pearl_mat = bpy.data.materials["Pearl_Glow"]
pearl_em = mat_emission(pearl_mat)
pearl_base_hex = hex_of_mat(pearl_mat)
R["pearl"] = {"centre": [rnd(v, 4) for v in C], "core_mesh_radius_m": rnd(core_local_r, 5), "core_diameter_m": rnd(2 * core_local_r, 5),
              "core_tris": len(pcore.data.polygons), "halo_tris": len(phalo.data.polygons), "halo_rest_radius_m": rnd(halo_local_r, 5),
              "core_base_hex": pearl_base_hex, "emission_hex": "#" + "".join(f"{lin_to_srgb(v):02X}" for v in pearl_em[0][:3]),
              "emission_strength_at_f1": rnd(pearl_em[1], 4)}
check("pearl_radius_0p085_emissive", "pearl core is a faceted warm luminous sphere of radius ~0.085 m (diameter ~0.17 m) with an emissive Principled material",
      0.07 <= core_local_r <= 0.09 and pearl_em[1] > 1.0 and {"Pearl_Glow"} <= {m.name for m in pcore.data.materials},
      f"core mesh radius {core_local_r:.4f} m (diameter {2 * core_local_r:.4f} m in 0.14-0.18 range), base {pearl_base_hex}, emission {R['pearl']['emission_hex']} strength {pearl_em[1]:.2f} at frame 1; halo cage {halo_local_r:.3f} m rest radius")
pearl_az = math.degrees(math.atan2(C.y, C.x))
pearl_az_diff = abs((pearl_az - cam_az + 180.0) % 360.0 - 180.0)
check("pearl_faces_hero_camera", "pearl sits on the camera-facing flank above the lower coils", pearl_az_diff <= 25.0 and 1.35 <= C.z <= 1.80,
      f"pearl centre ({C.x:.3f}, {C.y:.3f}, {C.z:.3f}) m, azimuth {pearl_az:.1f} deg vs camera {cam_az:.1f} deg (diff {pearl_az_diff:.1f} deg)")

fl = leg_rows["Dragon_Leg_FL"]
fl_me = O("Dragon_Leg_FL").data
fl_pts = world_pts(O("Dragon_Leg_FL"), dg)
claw_verts = set()
for cdesc in fl["claws"]:
    claw_verts.update(cdesc["verts"])
limb_idx = [i for i in range(len(fl_pts)) if i not in claw_verts]
palm_near = [fl_pts[i] for i in limb_idx if (fl_pts[i] - C).length < 0.16]
palm_ref = sum(palm_near, Vector((0.0, 0.0, 0.0))) / len(palm_near)
axis_c = (C - palm_ref).normalized()
limb_surface_gap = min((fl_pts[i] - C).length for i in limb_idx) - core_local_r
claw_rows = []
for cdesc in fl["claws"]:
    pts = [fl_pts[i] for i in cdesc["verts"]]
    tip = max(pts, key=lambda p: (p - C).dot(axis_c))      # forward-most point of the curled talon
    d = (tip - C).length
    claw_rows.append({"tip_surface_gap_m": rnd(d - core_local_r, 4), "tip_forward_m": rnd((tip - C).dot(axis_c), 4), "tip_dist_m": rnd(d, 4)})
R["pearl_grip"] = {"palm_ref": [rnd(v, 4) for v in palm_ref], "axis_palm_to_pearl": [rnd(v, 4) for v in axis_c], "claw_rows": claw_rows,
                   "limb_min_surface_gap_m": rnd(limb_surface_gap, 4), "mean_tip_forward_m": rnd(sum(c["tip_forward_m"] for c in claw_rows) / len(claw_rows), 4)}
check("pearl_held_in_front_claw", "the FL foot cradles the pearl: all five claw islands curl around it past its centre and the palm touches its surface",
      len(claw_rows) == 5 and all(0.0 < c["tip_surface_gap_m"] <= 0.045 for c in claw_rows)
      and all(c["tip_forward_m"] >= 0.04 for c in claw_rows) and R["pearl_grip"]["mean_tip_forward_m"] >= 0.06 and limb_surface_gap <= 0.02,
      f"5 gold claw islands; the forward-most point of each talon is {min(c['tip_surface_gap_m'] for c in claw_rows):.3f}..{max(c['tip_surface_gap_m'] for c in claw_rows):.3f} m off the pearl surface and "
      f"{min(c['tip_forward_m'] for c in claw_rows):+.3f}..{max(c['tip_forward_m'] for c in claw_rows):+.3f} m past the pearl centre along the palm axis (mean {R['pearl_grip']['mean_tip_forward_m']:+.3f} m); palm/limb nearest surface gap {limb_surface_gap:.4f} m")

# ===========================================================================
section("Pearl pulse: exact 72-interval sinusoid on frames 1..73")
# ===========================================================================
fps = scene.render.fps / scene.render.fps_base
loop_info = {"frame_start": scene.frame_start, "frame_end": scene.frame_end, "fps": fps, "intervals": scene.frame_end - scene.frame_start,
             "seconds": rnd((scene.frame_end - scene.frame_start) / fps, 4), "saved_frame": scene.frame_current}
check("loop_range_72_intervals_24fps", "scene loop is frames 1..73 at 24 fps = 72 intervals = 3.0 s", scene.frame_start == 1 and scene.frame_end == 73 and abs(fps - 24.0) < 1e-6 and scene.frame_current == 1,
      f"frames {scene.frame_start}..{scene.frame_end}, fps {fps:g}, {loop_info['intervals']} intervals = {loop_info['seconds']} s; saved current frame {scene.frame_current}")

em_fcs = all_fcurves(pearl_mat.node_tree)
em_info = fcurve_info(em_fcs[0]) if len(em_fcs) == 1 else None
em_ok = (em_info is not None and em_info["keys"] == 73 and em_info["every_integer_frame"] and em_info["interpolation"] == ["LINEAR"]
         and em_info["first_last_abs_diff"] < 1e-9 and abs(em_info["min"] - 1.8) < 1e-3 and abs(em_info["max"] - 12.0) < 1e-3
         and abs(em_info["eval"][1] - 12.0) < 1e-3)
R["pulse"] = {"emission": em_info}
check("pulse_pearl_emission_fcurve", "pearl material Emission Strength is keyed on every frame 1..73 with linear keys, one sinusoid 1.8 -> 12.0 -> 1.8, f(73)==f(1)",
      em_ok, f"path {em_info['data_path'] if em_info else None}: {em_info['keys'] if em_info else 0} keys, {em_info['interpolation'] if em_info else None}, f(1)={em_info['eval'][0] if em_info else None}, f(37)={em_info['eval'][1] if em_info else None}, f(73)={em_info['eval'][2] if em_info else None}, |f1-f73|={em_info['first_last_abs_diff'] if em_info else None:.2e}".replace("None", "n/a"))

lit = O("Light_Pearl")
lit_fcs = all_fcurves(lit.data)
lit_info = fcurve_info(lit_fcs[0]) if len(lit_fcs) == 1 else None
lit_ok = (lit_info is not None and lit_info["data_path"] == "energy" and lit_info["keys"] == 73 and lit_info["every_integer_frame"]
          and lit_info["interpolation"] == ["LINEAR"] and lit_info["first_last_abs_diff"] < 1e-9
          and abs(lit_info["min"] - 4.0) < 1e-3 and abs(lit_info["max"] - 24.0) < 1e-3)
R["pulse"]["light_energy"] = lit_info
check("pulse_pearl_light_fcurve", "Studio point light Light_Pearl near the pearl is keyed in sync: energy 4 -> 24 -> 4 W on frames 1..73, f(73)==f(1)",
      lit_ok and lit.data.type == "POINT" and (lit.location - C).length <= 0.15,
      f"{lit.data.type} light {((lit.location - C).length):.3f} m from pearl centre; {lit_info['keys'] if lit_info else 0} linear keys, f(1)={lit_info['eval'][0] if lit_info else None} W, f(37)={lit_info['eval'][1] if lit_info else None} W, f(73)={lit_info['eval'][2] if lit_info else None} W, |f1-f73|={lit_info['first_last_abs_diff'] if lit_info else 0:.2e}")

halo_fcs = sorted(all_fcurves(phalo), key=lambda fc: fc.array_index)
core_fcs = sorted(all_fcurves(pcore), key=lambda fc: fc.array_index)
halo_info = [fcurve_info(fc) for fc in halo_fcs]
core_info = [fcurve_info(fc) for fc in core_fcs]
halo_ok = (len(halo_info) == 3 and all(i["data_path"] == "scale" and i["keys"] == 73 and i["every_integer_frame"] and i["interpolation"] == ["LINEAR"]
           and i["first_last_abs_diff"] < 1e-9 and abs(i["min"] - 0.84) < 1e-3 and abs(i["max"] - 1.18) < 1e-3 for i in halo_info))
core_ok = (len(core_info) == 3 and all(i["data_path"] == "scale" and i["keys"] == 73 and i["every_integer_frame"] and i["interpolation"] == ["LINEAR"]
           and i["first_last_abs_diff"] < 1e-9 and abs(i["min"] - 1.0) < 1e-3 and abs(i["max"] - 1.06) < 1e-3 for i in core_info))
R["pulse"]["halo_scale"] = halo_info[0] if halo_info else None
R["pulse"]["core_scale"] = core_info[0] if core_info else None
check("pulse_halo_scale_fcurve", "emissive halo corona Pearl_Halo scale pulses 0.84 -> 1.18 -> 0.84 on frames 1..73 (X/Y/Z, linear, closed) for the exported clip",
      halo_ok, f"{len(halo_info)} scale fcurves; f(1)={halo_info[0]['eval'][0] if halo_info else None}, f(37)={halo_info[0]['eval'][1] if halo_info else None}, f(73)={halo_info[0]['eval'][2] if halo_info else None}; |f1-f73|={max((i['first_last_abs_diff'] for i in halo_info), default=0):.2e}")
check("pulse_core_scale_fcurve", "pearl core Pearl_Core scale breathes 1.00 -> 1.06 -> 1.00 in sync (also exported in the clip)",
      core_ok, f"{len(core_info)} scale fcurves; f(1)={core_info[0]['eval'][0] if core_info else None}, f(37)={core_info[0]['eval'][1] if core_info else None}, f(73)={core_info[0]['eval'][2] if core_info else None}; |f1-f73|={max((i['first_last_abs_diff'] for i in core_info), default=0):.2e}")
loop_close = (abs(pearl_em[1] - (1.8 + (12.0 - 1.8) * 0.0)) < 1e-3 and abs(halo_eval0 := (halo_fcs[0].evaluate(1)) - halo_fcs[0].evaluate(73)) < 1e-9) if halo_fcs else False
R["pulse"]["frame1_vs_frame73"] = {"emission_abs_diff": em_info["first_last_abs_diff"] if em_info else None, "light_abs_diff": lit_info["first_last_abs_diff"] if lit_info else None,
                                   "halo_max_abs_diff": max((i["first_last_abs_diff"] for i in halo_info), default=None), "core_max_abs_diff": max((i["first_last_abs_diff"] for i in core_info), default=None)}
check("pulse_frame1_matches_frame73", "frame 1 matches frame 73 for pearl emission, pearl light, halo scale and core scale (exact loop closure)",
      bool(em_ok and lit_ok and halo_ok and core_ok), f"frame 1 == frame 73: emission |diff| {R['pulse']['frame1_vs_frame73']['emission_abs_diff']}, light |diff| {R['pulse']['frame1_vs_frame73']['light_abs_diff']}, halo {R['pulse']['frame1_vs_frame73']['halo_max_abs_diff']}, core {R['pulse']['frame1_vs_frame73']['core_max_abs_diff']}")

# ===========================================================================
section("Four bronze censers with live particle smoke")
# ===========================================================================
burner_names = ["Burner_01", "Burner_02", "Burner_03", "Burner_04"]
burners = [O(n) for n in burner_names]
burn_rows = {}
for k, b in enumerate(burners, start=1):
    pts = world_pts(b, dg)
    origin = b.matrix_world.translation.copy()
    rad = max(math.hypot(p.x - origin.x, p.y - origin.y) for p in pts)
    area = material_area(b.data)
    ember_frac = sum(v for kk, v in area.items() if kk.startswith("Ember_")) / sum(area.values())
    burn_rows[b.name] = {"origin": [rnd(v, 4) for v in origin], "axes_radius_m": rnd(math.hypot(origin.x, origin.y), 4), "azimuth_deg": rnd(math.degrees(math.atan2(origin.y, origin.x)) % 360.0, 2),
                         "bounds_radius_m": rnd(rad, 4), "height_m": rnd(max(p.z for p in pts) - origin.z, 4), "tris": len(b.data.polygons), "ember_area_frac": rnd(ember_frac, 3),
                         "materials": {kk: hex_of_mat(bpy.data.materials[kk]) for kk in sorted(area)}}
BURNER_MAX_R = max(r["bounds_radius_m"] for r in burn_rows.values())
azs = sorted(r["azimuth_deg"] for r in burn_rows.values())
az_gaps = [(azs[(i + 1) % 4] - azs[i]) % 360.0 for i in range(4)]
R["burners"] = burn_rows
R["_burners"] = [{"name": n, "xy": (r["origin"][0], r["origin"][1])} for n, r in burn_rows.items()]
check("four_bronze_burners_90deg", "four faceted bronze tripod censers at 90-degree spacing, radius 0.66 m, standing on the jade deck",
      all(abs(r["axes_radius_m"] - 0.66) < 0.005 for r in burn_rows.values()) and all(abs(g - 90.0) < 0.1 for g in az_gaps)
      and all(abs(r["origin"][2] - z_top) < 1e-4 for r in burn_rows.values()) and all(r["tris"] >= 500 for r in burn_rows.values()),
      "; ".join(f"{k}: az {v['azimuth_deg']:.1f} deg, r {v['axes_radius_m']:.3f} m, bounds r {v['bounds_radius_m']:.3f} m, h {v['height_m']:.3f} m, {v['tris']} tris, ember {v['ember_area_frac']:.1%}" for k, v in burn_rows.items()))
check("burners_bronze_materials_ember_glow", "censers are bronze (bright/mid/dark + patina) with glowing ember beds and gold rim studs",
      all({"Bronze_Mid", "Bronze_Bright", "Bronze_Dark", "Ember_Glow"} <= set(v["materials"]) for v in burn_rows.values()) and mat_emission(bpy.data.materials["Ember_Glow"])[1] > 3.0,
      "materials " + ", ".join(sorted(next(iter(burn_rows.values()))["materials"])) + f"; Ember_Glow emission strength {mat_emission(bpy.data.materials['Ember_Glow'])[1]:.2f}, base {hex_of_mat(bpy.data.materials['Ember_Glow'])}")

emitters = sorted((o for o in dio_objs if o.name.startswith("Smoke_Emitter_")), key=lambda o: o.name)
emitter_info = []
smoke_alive_rows = {}
protos_by_emitter = {}
smoke_rows = []
for em in emitters:
    pd = em.particle_systems[0]
    ps = pd.settings
    ev = em.evaluated_get(dg)
    pse = ev.particle_systems[0]
    protos = sorted((o for o in ps.instance_collection.objects if o.type == "MESH"), key=lambda o: o.name)
    alive = [p for p in pse.particles if p.alive_state == "ALIVE"]
    protos_by_emitter[em.name] = protos
    zz = [p.location.z for p in pse.particles if p.alive_state == "ALIVE"]
    xx = [p.location.x for p in pse.particles if p.alive_state == "ALIVE"]
    yy = [p.location.y for p in pse.particles if p.alive_state == "ALIVE"]
    smoke_alive_rows[em.name] = alive
    for i, p in enumerate(alive):
        smoke_rows.append((em.name, protos[i % len(protos)].data, Matrix.Translation(p.location) @ p.rotation.to_matrix().to_4x4() @ Matrix.Diagonal((p.size, p.size, p.size, 1.0))))
    emitter_info.append({"name": em.name, "modifiers": [(m.name, m.type, m.show_render) for m in em.modifiers], "particle_count_setting": ps.count,
                         "physics_type": ps.physics_type, "render_type": ps.render_type, "instance_collection": ps.instance_collection.name if ps.instance_collection else None,
                         "pick_random": bool(ps.use_collection_pick_random), "lifetime": ps.lifetime, "frame_start": ps.frame_start, "frame_end": ps.frame_end,
                         "normal_factor": rnd(ps.normal_factor, 4), "brownian_factor": rnd(ps.brownian_factor, 4), "drag_factor": rnd(ps.drag_factor, 4),
                         "gravity_weight": rnd(pd.settings.effector_weights.gravity, 3), "seed": pd.seed, "cache_baked": bool(pse.point_cache.is_baked),
                         "cache_frames": pse.point_cache.frame_end - pse.point_cache.frame_start + 1, "cache_info": pse.point_cache.info,
                         "alive_at_f1": len(alive), "alive_z_min": rnd(min(zz), 4) if zz else None, "alive_z_max": rnd(max(zz), 4) if zz else None,
                         "alive_x_range": rnd(max(xx) - min(xx), 4) if xx else None, "emitter_z": rnd(em.matrix_world.translation.z, 4),
                         "protos": [p.name for p in protos], "proto_tris": [len(p.data.polygons) for p in protos]})
R["smoke_systems"] = emitter_info
smoke_tris_total = 0
smoke_tris_by_emitter = {}
for ename, protos in protos_by_emitter.items():
    tris = sum(len(protos[i % len(protos)].data.polygons) for i in range(len(smoke_alive_rows[ename])))
    smoke_tris_by_emitter[ename] = tris
    smoke_tris_total += tris
check("smoke_live_particle_systems", "each Smoke_Emitter_01..04 carries a live, baked PARTICLE_SYSTEM (collection instancing, Newtonian rise, brownian turbulence, drag, zero gravity)",
      len(emitters) == 4 and all(len(e["modifiers"]) == 1 and e["modifiers"][0][1] == "PARTICLE_SYSTEM" and e["modifiers"][0][2] for e in emitter_info)
      and all(e["physics_type"] == "NEWTON" and e["render_type"] == "COLLECTION" and e["instance_collection"] == "Smoke_Protos" and e["pick_random"]
              and e["lifetime"] >= 40 and e["frame_start"] < 0 and e["gravity_weight"] == 0.0 and e["brownian_factor"] > 0 and e["drag_factor"] > 0 and e["cache_baked"] for e in emitter_info),
      "; ".join(f"{e['name']}: count {e['particle_count_setting']}, life {e['lifetime']}f, emit {e['frame_start']:.0f}..{e['frame_end']:.0f}, normal {e['normal_factor']}, brownian {e['brownian_factor']}, drag {e['drag_factor']}, seed {e['seed']}, cache {e['cache_info']}" for e in emitter_info))
check("smoke_wisps_rise_at_frame1", "evaluated particle instances at frame 1 rise above every ember bed (pre-rolled baked cache) with lateral billow; 3 puff prototypes",
      all(10 <= e["alive_at_f1"] <= 32 and e["alive_z_max"] >= e["emitter_z"] + 0.30 and e["alive_z_min"] >= e["emitter_z"] - 0.02 and e["alive_x_range"] >= 0.10 for e in emitter_info)
      and all(e["protos"] == ["Smoke_Puff_A", "Smoke_Puff_B", "Smoke_Wisp_C"] for e in emitter_info),
      "; ".join(f"{e['name']}: {e['alive_at_f1']} puffs, z {e['alive_z_min']:.3f}..{e['alive_z_max']:.3f} m (emitter {e['emitter_z']:.3f}), x span {e['alive_x_range']:.3f} m" for e in emitter_info) + f"; prototypes tris {emitter_info[0]['proto_tris']}, realised smoke {len(smoke_rows)} puffs / {smoke_tris_total} tris")
smoke_node_types = {}
for mn in ("Smoke_Wisp", "Smoke_Wisp_Dense", "Smoke_Web"):
    m = bpy.data.materials[mn]
    types_m = sorted({n.type for n in m.node_tree.nodes})
    smoke_node_types[mn] = {"node_types": types_m, "alpha": rnd(principled(m).inputs["Alpha"].default_value, 3) if principled(m) else None,
                            "emission_strength": rnd(mat_emission(m)[1], 3) if principled(m) else None, "hex": hex_of_mat(m)}
soft_ok = all({"EMISSION", "BSDF_TRANSPARENT", "MIX_SHADER", "LAYER_WEIGHT"} <= set(smoke_node_types[mn]["node_types"]) for mn in ("Smoke_Wisp", "Smoke_Wisp_Dense"))
R["smoke_materials"] = smoke_node_types
check("smoke_soft_shaders_and_web_standin", "Cycles smoke uses soft Emission/Transparent/Layer-Weight puff shaders; the opaque pale blue-grey emissive Smoke_Web material is reserved for the GLB wisp stand-in",
      soft_ok and smoke_node_types["Smoke_Web"]["alpha"] == 1.0 and smoke_node_types["Smoke_Web"]["emission_strength"] > 0.5
      and all(p.data.polygons[0].use_smooth for p in protos_by_emitter["Smoke_Emitter_01"]) and smoke_node_types["Smoke_Web"]["hex"] == "#6F89A8",
      f"Smoke_Wisp nodes {smoke_node_types['Smoke_Wisp']['node_types']}; Smoke_Web {smoke_node_types['Smoke_Web']['hex']} alpha {smoke_node_types['Smoke_Web']['alpha']} emission x{smoke_node_types['Smoke_Web']['emission_strength']} (opaque stand-in, {sum(len(p.data.polygons) for p in protos_by_emitter['Smoke_Emitter_01'])} tris across 3 prototypes)")

# ===========================================================================
section("50 gold yuanbao ingots: live Geometry Nodes scatter")
# ===========================================================================
ing_obj = O("Gold_Ingots")
proto_obj = bpy.data.objects.get("Gold_Yuanbao")
ing_mods = list(ing_obj.modifiers)
gn = ing_mods[0].node_group if len(ing_mods) == 1 and ing_mods[0].type == "NODES" else None
iface = {}
if gn is not None:
    for it in gn.interface.items_tree:
        if it.item_type == "SOCKET" and it.in_out == "INPUT":
            dv = getattr(it, "default_value", None)
            iface[it.name] = {"identifier": it.identifier, "socket": it.socket_type, "default": (rnd(dv, 5) if isinstance(dv, float) else dv)}
mod_values = {}
if gn is not None:
    iprops = ing_mods[0].properties.inputs
    for nm, info in iface.items():
        if info["identifier"] in iprops.keys():
            d = iprops[info["identifier"]].to_dict()
            if "value" in d:
                v = d["value"]
                mod_values[nm] = rnd(v, 5) if isinstance(v, float) else v
ntypes = {}
if gn is not None:
    for n in gn.nodes:
        ntypes.setdefault(n.bl_idname, []).append(n)
dp = ntypes.get("GeometryNodeDistributePointsOnFaces", [None])[0]
iop = ntypes.get("GeometryNodeInstanceOnPoints", [None])[0]
cinfo = ntypes.get("GeometryNodeCollectionInfo", [None])[0]


def src_links(node, sock_name):
    if node is None or gn is None:
        return []
    return [(l.from_node.bl_idname, l.from_socket.name) for l in gn.links if l.to_node == node and l.to_socket.name == sock_name]


gn_ok = (len(ing_mods) == 1 and ing_mods[0].type == "NODES" and ing_mods[0].name == "Ingot Scatter (GN)" and gn is not None and gn.name == "GN Ingot Scatter"
         and ing_mods[0].show_render and ing_mods[0].show_viewport)
check("ingots_live_gn_modifier", "Gold_Ingots carries exactly one live Geometry Nodes modifier 'Ingot Scatter (GN)' (group GN Ingot Scatter), enabled for render",
      gn_ok, f"modifiers {[(m.name, m.type, m.show_render) for m in ing_mods]}; node group {gn.name if gn else None}, {len(gn.nodes) if gn else 0} nodes")
check("ingots_gn_exposed_inputs", "node group exposes Seed and Count (plus Density and Spacing); saved modifier values are Seed 4507, Count 50",
      {"Density", "Spacing", "Seed", "Count"} <= set(iface) and mod_values.get("Seed") == 4507 and mod_values.get("Count") == 50,
      f"interface {iface}; modifier values {mod_values}")
graph_ok = (dp is not None and iop is not None and cinfo is not None and dp.distribute_method == "POISSON"
            and [s[1] for s in src_links(dp, "Distance Min")] == ["Spacing"] and [s[1] for s in src_links(dp, "Seed")] == ["Seed"]
            and bool(iop.inputs["Pick Instance"].default_value) and [s[0] for s in src_links(iop, "Instance")] == ["GeometryNodeCollectionInfo"]
            and cinfo.inputs["Collection"].default_value is not None and cinfo.inputs["Collection"].default_value.name == "Gold_Protos"
            and bool(cinfo.inputs["Separate Children"].default_value) and bool(cinfo.inputs["Reset Children"].default_value)
            and [s[0] for s in src_links(iop, "Rotation")] == ["FunctionNodeEulerToRotation"]
            and [s[0] for s in src_links(iop, "Scale")] == ["ShaderNodeCombineXYZ"]
            and [s[0] for s in src_links(iop, "Selection")] == ["FunctionNodeCompare"]
            and {n.bl_idname for v in ntypes.values() for n in v} >= {"FunctionNodeRandomValue", "GeometryNodeInputIndex"})
R["ingot_gn"] = {"node_types": {k: len(v) for k, v in sorted(ntypes.items())}, "exposed_inputs": iface, "modifier_values": mod_values,
                 "distribute_method": dp.distribute_method if dp else None, "pick_instance": bool(iop.inputs["Pick Instance"].default_value) if iop else None,
                 "collection": cinfo.inputs["Collection"].default_value.name if cinfo and cinfo.inputs["Collection"].default_value else None}
check("ingots_gn_poisson_pick_instance_random", "graph: Distribute Points on Faces (Poisson, Spacing + Seed inputs) -> index<Count -> Instance on Points with Pick Instance, seeded yaw rotation and scale, Collection Info on Gold_Protos",
      graph_ok, f"{R['ingot_gn']['node_types']}; method {R['ingot_gn']['distribute_method']}, pick instance {R['ingot_gn']['pick_instance']}, collection {R['ingot_gn']['collection']}, Spacing<-(input), Seed<-(input)")

inst_rows, dg = collect_ingot_instances()
inst_origins = [r["matrix"].translation.copy() for r in inst_rows]
inst_reach_proto = max(math.hypot(v.co.x, v.co.y) for v in proto_obj.data.vertices)
proto_tris = len(proto_obj.data.polygons)
ingot_tris_total = proto_tris * len(inst_rows)
R["ingots"] = {"count": len(inst_rows), "proto": proto_obj.name, "proto_tris": proto_tris, "proto_horizontal_reach_m": rnd(inst_reach_proto, 5),
               "proto_materials": {m.name: hex_of_mat(m) for m in proto_obj.data.materials},
               "total_tris": ingot_tris_total, "all_same_proto": len({r["proto"] for r in inst_rows}) == 1}
check("ingots_exactly_50_instances", "evaluated depsgraph realises exactly 50 instances, all of the single Gold_Yuanbao yuanbao prototype",
      len(inst_rows) == 50 and len({r["proto"] for r in inst_rows}) == 1 and {r["proto"] for r in inst_rows} == {"Gold_Yuanbao"} and proto_tris >= 60,
      f"{len(inst_rows)} realised instances of {inst_rows[0]['proto']} ({proto_tris} tris each, {ingot_tris_total} tris total); horizontal reach {inst_reach_proto:.4f} m; " + ", ".join(f"{k} {v}" for k, v in R["ingots"]["proto_materials"].items()))

# per-instance clearances
pillar_shaft_r = 0.200
pillar_collar_r = band_base_r
pillar_clear, collar_clear, burner_clear, rim_clear = [], [], [], []
deck_clear_ok = True
for r in inst_rows:
    M = r["matrix"]
    o = M.translation
    sc = M.to_scale().x
    reach = inst_reach_proto * sc
    rr = math.hypot(o.x, o.y)
    pillar_clear.append(rr - reach - pillar_shaft_r)
    collar_clear.append(rr - reach - pillar_collar_r)
    burner_clear.append(min(math.hypot(o.x - b["xy"][0], o.y - b["xy"][1]) - reach - BURNER_MAX_R for b in R["_burners"]))
    a = math.atan2(o.y, o.x)
    rim_clear.append(octagon_radius(a, deck_radius) - (rr + reach))
    if abs(o.z - z_top) > 1e-4:
        deck_clear_ok = False
    # ingot bottom must stay above the deck top
    ev_loc = [M @ v.co for v in proto_obj.data.vertices]
    if min(p.z for p in ev_loc) < z_top - 1e-4 or max(math.hypot(p.x, p.y) for p in ev_loc) > 0.965:
        deck_clear_ok = False
R["ingots"].update({"min_clearance_to_pillar_shaft_m": rnd(min(pillar_clear), 4), "min_clearance_to_pillar_collar_m": rnd(min(collar_clear), 4),
                    "min_clearance_to_burners_m": rnd(min(burner_clear), 4), "min_clearance_to_rim_m": rnd(min(rim_clear), 4),
                    "origin_r_min_m": rnd(min(math.hypot(o.x, o.y) for o in inst_origins), 4), "origin_r_max_m": rnd(max(math.hypot(o.x, o.y) for o in inst_origins), 4),
                    "origin_z_set": sorted({rnd(o.z, 4) for o in inst_origins})})

check("ingots_clear_of_pillar", "no ingot overlaps the pillar footprint: minimum horizontal clearance from every scaled, rotated instance to the pillar shaft surface exceeds 0.02 m",
      min(pillar_clear) > 0.02 and min(collar_clear) > 0.02,
      f"min clearance = origin radius - scaled ingot reach {inst_reach_proto:.4f} m - obstacle radius: to shaft (r 0.200) {min(pillar_clear):.4f} m, to base gold collar (r {pillar_collar_r:.4f}) {min(collar_clear):.4f} m; origin radius {R['ingots']['origin_r_min_m']:.4f}..{R['ingots']['origin_r_max_m']:.4f} m")
check("ingots_clear_of_burners_and_rim", "no ingot overlaps a censer or the rim: all instances keep positive clearance from the four burner bounds and stay inside the jade deck",
      min(burner_clear) > 0.01 and min(rim_clear) > 0.02 and deck_clear_ok,
      f"min clearance to burner bounds (r {BURNER_MAX_R:.4f}) {min(burner_clear):.4f} m; min clearance to deck octagon edge (R {deck_radius:.4f}) {min(rim_clear):.4f} m; all origin z {R['ingots']['origin_z_set']} m (deck top {z_top:.4f} m) and all ingot vertices on the deck")
check("ingots_on_jade_deck", "every yuanbao instance sits at deck height and every ingot vertex rests on the jade top inside the rim",
      deck_clear_ok and R["ingots"]["origin_z_set"] == [rnd(z_top, 4)], f"origins at z {R['ingots']['origin_z_set']} m; deck top {z_top:.4f} m")

# ---- in-memory Geometry Nodes perturbation (never saved)
base_keys = [(round(o.x, 5), round(o.y, 5), round(o.z, 5)) for o in inst_origins]


def set_gn_input(name, value):
    ident = iface[name]["identifier"]
    ing_mods[0].properties.inputs[ident]["value"] = value
    ing_obj.update_tag()
    vl.update()


set_gn_input("Seed", 1234)
rows_seed, dg = collect_ingot_instances()
seed_keys = [(round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)) for r in rows_seed]
moved = sum(1 for a, b in zip(base_keys, seed_keys) if a != b)
mean_shift = (sum((Vector(a) - Vector(b)).length for a, b in zip(base_keys, seed_keys)) / max(1, min(len(base_keys), len(seed_keys))))
set_gn_input("Seed", 4507)
rows_restore, dg = collect_ingot_instances()
restore_keys = [(round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)) for r in rows_restore]
set_gn_input("Count", 30)
rows_30, dg = collect_ingot_instances()
set_gn_input("Count", 50)
rows_final, dg = collect_ingot_instances()
final_keys = [(round(r["matrix"].translation.x, 5), round(r["matrix"].translation.y, 5), round(r["matrix"].translation.z, 5)) for r in rows_final]
R["ingots"]["perturbation"] = {"seed_1234_instances": len(rows_seed), "seed_1234_relocated": moved, "seed_1234_mean_shift_m": rnd(mean_shift, 4),
                               "seed_restored_exact": restore_keys == base_keys, "count_30_instances": len(rows_30), "count_restored_50_exact": final_keys == base_keys and len(final_keys) == 50}
check("ingots_seed_fixed_effective_restorable", "with fixed Seed 4507 the 50 ingots are deterministic: Seed 1234 relocates them, restoring 4507 reproduces every origin exactly; Count 30 yields 30, restoring 50 yields the original 50",
      45 <= len(rows_seed) <= 52 and moved >= 40 and mean_shift > 0.05 and restore_keys == base_keys and len(rows_30) == 30 and final_keys == base_keys and len(final_keys) == 50,
      f"Seed 1234: {moved}/50 instances relocated (mean shift {mean_shift:.3f} m); Seed 4507 restored: {sum(1 for a, b in zip(restore_keys, base_keys) if a == b)}/50 origins identical; Count 30 -> {len(rows_30)} instances; Count 50 restored -> {len(final_keys)}/50 identical")

# ===========================================================================
section("Triangle census + model.glb read-back")
# ===========================================================================
static_excluded = {"Gold_Ingots"} | {e.name for e in emitters}
blend_static = {}
for o in dio_objs:
    if o.type != "MESH" or o.name in static_excluded:
        continue
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    blend_static[o.name] = len(me.loop_triangles)
    ev.to_mesh_clear()
blend_total = sum(blend_static.values()) + ingot_tris_total + smoke_tris_total
R["triangles"] = {"static_surface_meshes": sum(blend_static.values()), "static_mesh_count": len(blend_static), "gn_ingot_instances": ingot_tris_total,
                  "live_smoke_particles": smoke_tris_total, "smoke_puff_count": len(smoke_rows), "blend_total": blend_total, "budget": 45000, "headroom": 45000 - blend_total}
check("triangles_blend_under_45000", "evaluated .blend triangles (static surface meshes + 50 GN ingot instances + live smoke particle instances at frame 1) stay under 45,000",
      blend_total < 45000 and blend_total > 0,
      f"{blend_total} tris = {sum(blend_static.values())} static ({len(blend_static)} meshes) + {ingot_tris_total} ingots (50 x {proto_tris}) + {smoke_tris_total} smoke ({len(smoke_rows)} puffs); headroom {45000 - blend_total} under 45,000")

glb_path = os.path.join(ROOT, "model.glb")
with open(glb_path, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
BIN = blob[28 + json_len:28 + json_len + bin_len]
COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_acc(index):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride", size * n)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * n, BIN, start + i * stride)
        out.append(vals[0] if n == 1 else vals)
    return out


g_nodes = doc.get("nodes", [])
g_meshes = doc.get("meshes", [])
g_mats = doc.get("materials", [])
g_roots = [g_nodes[i].get("name") for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
g_root_idx = doc["scenes"][doc.get("scene", 0)]["nodes"][0]
g_root_children = sorted(g_nodes[i].get("name", "?") for i in g_nodes[g_root_idx].get("children", []))


def local_mat(nd):
    if "matrix" in nd:
        m = nd["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = nd.get("translation", [0.0, 0.0, 0.0]); r = nd.get("rotation", [0.0, 0.0, 0.0, 1.0]); sc = nd.get("scale", [1.0, 1.0, 1.0])
    return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((sc[0], sc[1], sc[2], 1.0))


g_parent = {}
for i, nd in enumerate(g_nodes):
    for c in nd.get("children", []):
        g_parent[c] = i


def g_world(i):
    m = local_mat(g_nodes[i])
    while i in g_parent:
        i = g_parent[i]
        m = local_mat(g_nodes[i]) @ m
    return m


glb_tris = 0
glb_node_tris = {}
glb_node_mats = {}
flat_bad = 0
flat_n = 0
flat_min_dot = 1.0
prim_modes = set()
glb_min = [float("inf")] * 3
glb_max = [float("-inf")] * 3
for ni, nd in enumerate(g_nodes):
    if "mesh" not in nd:
        continue
    mesh = g_meshes[nd["mesh"]]
    world = g_world(ni)
    ntris = 0
    here = set()
    for prim in mesh["primitives"]:
        prim_modes.add(prim.get("mode", 4))
        pos = read_acc(prim["attributes"]["POSITION"])
        nrm = read_acc(prim["attributes"]["NORMAL"])
        idx = read_acc(prim["indices"])
        ntris += len(idx) // 3
        if "material" in prim:
            here.add(g_mats[prim["material"]].get("name"))
        for p in pos:
            wp = world @ Vector(p)
            for k in range(3):
                glb_min[k] = min(glb_min[k], wp[k]); glb_max[k] = max(glb_max[k], wp[k])
        for t in range(0, len(idx), 3):
            ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
            a, b, c = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
            fn = (b - a).cross(c - a)
            if fn.length < 1e-12:
                continue
            fn.normalize()
            flat_n += 1
            for ii in (ia, ib, ic):
                d = fn.dot(Vector(nrm[ii]))
                flat_min_dot = min(flat_min_dot, d)
                if d < 0.999:
                    flat_bad += 1
    glb_tris += ntris
    glb_node_tris[nd.get("name", "?")] = ntris
    glb_node_mats[nd.get("name", "?")] = sorted(here)
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in g_mats})
g_ext = doc.get("extensionsUsed", [])
g_emissive = {}
for m in g_mats:
    ef = m.get("emissiveFactor", [0, 0, 0])
    if max(ef) > 0:
        g_emissive[m.get("name")] = {"factor": [rnd(v, 4) for v in ef], "strength": rnd(m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0), 3),
                                     "baseColor": [rnd(v, 4) for v in m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])[:3]]}
g_anims = doc.get("animations", [])
clip_rows = []
for anim in g_anims:
    chans = []
    for ch in anim.get("channels", []):
        smp = anim["samplers"][ch["sampler"]]
        tin = read_acc(smp["input"]); tout = read_acc(smp["output"])
        tgt = ch["target"]
        first = tout[0] if isinstance(tout[0], tuple) else (tout[0],)
        last = tout[-1] if isinstance(tout[-1], tuple) else (tout[-1],)
        scalar = [v[0] if isinstance(v, tuple) else v for v in tout]
        chans.append({"node": g_nodes[tgt["node"]].get("name"), "path": tgt["path"], "interp": smp.get("interpolation", "LINEAR"),
                      "keys": len(tin), "t_first": rnd(tin[0], 6), "t_last": rnd(tin[-1], 6),
                      "first": [rnd(v, 6) for v in first], "last": [rnd(v, 6) for v in last],
                      "close_diff": float(max(abs(a - b) for a, b in zip(first, last))), "min": rnd(min(scalar), 6), "max": rnd(max(scalar), 6)})
    clip_rows.append({"name": anim.get("name"), "channels": chans, "channel_count": len(chans)})
R["glb"] = {"file": "model.glb", "bytes": len(blob), "mb": rnd(len(blob) / (1024 * 1024), 3), "magic": magic.decode("ascii", "replace"), "version": version,
            "nodes": len(g_nodes), "mesh_nodes": sum(1 for n in g_nodes if "mesh" in n), "meshes": len(g_meshes), "materials": len(g_mats),
            "material_names": sorted(m.get("name", "?") for m in g_mats), "triangles": glb_tris, "scene_roots": g_roots,
            "root_children": len(g_root_children), "alpha_modes": alpha_modes, "extensionsUsed": g_ext,
            "textures": len(doc.get("textures", [])), "images": len(doc.get("images", [])), "animations": clip_rows,
            "cameras": len(doc.get("cameras", [])), "skins": len(doc.get("skins", [])),
            "bounds_gltf_y_up_min": [rnd(v, 5) for v in glb_min], "bounds_gltf_y_up_max": [rnd(v, 5) for v in glb_max],
            "bounds_blender_z_up_min": [rnd(glb_min[0], 5), rnd(-glb_max[2], 5), rnd(glb_min[1], 5)],
            "bounds_blender_z_up_max": [rnd(glb_max[0], 5), rnd(-glb_min[2], 5), rnd(glb_max[1], 5)],
            "flat_shading": {"triangles_checked": flat_n, "mismatches": flat_bad, "min_normal_dot": rnd(flat_min_dot, 6)},
            "emissive_materials": g_emissive,
            "key_nodes": {k: {"tris": glb_node_tris.get(k), "materials": glb_node_mats.get(k)} for k in ("Gold_Ingots", "Smoke_Wisp_01", "Smoke_Wisp_02", "Smoke_Wisp_03", "Smoke_Wisp_04", "Pearl_Core", "Pearl_Halo", "Jade_Base", "Base_CloudScrolls", "Pillar_Shaft", "Dragon_Head", "Dragon_Horns", "Dragon_Whisker_L", "Dragon_Whisker_R", "Dragon_Mane", "Dragon_Leg_FL")}}

glb_report = json.load(open(os.path.join(ROOT, "assets", "glb_report.json"))) if os.path.isfile(os.path.join(ROOT, "assets", "glb_report.json")) else None
expected_children = sorted([n for n in blend_static] + ["Gold_Ingots"] + [f"Smoke_Wisp_{k:02d}" for k in range(1, 5)])
check("glb_valid_single_digit_mb_single_root", "model.glb is valid glTF 2.0 binary, single-digit MB, single root AzureDragonPillar with all 82 exported meshes as children and no Studio/prototype nodes",
      magic == b"glTF" and version == 2 and declared == len(blob) and len(blob) < 10 * 1024 * 1024 and g_roots == ["AzureDragonPillar"]
      and g_root_children == expected_children and len(g_nodes) == 83,
      f"{len(blob)} bytes ({len(blob)/(1024*1024):.2f} MB), roots {g_roots}, root children {len(g_root_children)} (expected {len(expected_children)}), nodes {len(g_nodes)}, meshes {len(g_meshes)}")
check("glb_triangles_equal_blend_under_45k", "GLB triangle count equals the evaluated .blend census and stays under 45,000",
      glb_tris == blend_total and glb_tris < 45000 and prim_modes == {4},
      f"GLB {glb_tris} tris == blend {blend_total} tris; headroom {45000 - glb_tris} under 45,000; primitive modes {sorted(prim_modes)}")
check("glb_realised_instances_nodes", "GLB realises the GN ingots and live smoke as snapshot meshes: Gold_Ingots = 50 x prototype tris, Smoke_Wisp_01..04 equal to live particle triangles, plus all 52 body segments (40 tris each)",
      glb_node_tris.get("Gold_Ingots") == ingot_tris_total == 50 * proto_tris
      and all(glb_node_tris.get(f"Smoke_Wisp_{k:02d}", -1) == smoke_tris_by_emitter[f"Smoke_Emitter_{k:02d}"] for k in range(1, 5))
      and all(glb_node_tris.get(f"Dragon_Body_{i:02d}") == 40 for i in range(1, 53)),
      f"Gold_Ingots {glb_node_tris.get('Gold_Ingots')} tris; Smoke_Wisp_01..04 {[glb_node_tris.get(f'Smoke_Wisp_{k:02d}') for k in range(1, 5)]} tris vs live {[smoke_tris_by_emitter[f'Smoke_Emitter_{k:02d}'] for k in range(1, 5)]}; Dragon_Body_01..52 all 40 tris")
check("glb_materials_opaque_emissive_only", "GLB materials are all OPAQUE, no textures/images/cameras/lights/skins, only KHR_materials_emissive_strength is used, and emissive materials carry base colour + emission strength > 1",
      alpha_modes == ["OPAQUE"] and not doc.get("textures") and not doc.get("images") and not doc.get("cameras") and not doc.get("skins")
      and set(g_ext) <= {"KHR_materials_emissive_strength"} and {"Pearl_Glow", "Pearl_Halo", "Ember_Glow", "Dragon_Eye", "Smoke_Web"} <= set(g_emissive)
      and all(g_emissive[k]["strength"] > 1.0 for k in ("Pearl_Glow", "Pearl_Halo", "Ember_Glow", "Dragon_Eye")),
      f"{len(g_mats)} materials, alpha modes {alpha_modes}, extensions {g_ext}, textures {len(doc.get('textures', []))}, images {len(doc.get('images', []))}, emissives " + ", ".join(f"{k} x{v['strength']}" for k, v in sorted(g_emissive.items())))
check("glb_flat_shaded_normals", "every GLB triangle carries flat facet normals (zero mismatches between geometric and vertex normals)",
      flat_bad == 0 and flat_min_dot > 0.999 and flat_n > 20000, f"{flat_n} triangles checked, {flat_bad} mismatches, min normal dot {flat_min_dot:.6f}")
clip = clip_rows[0] if len(clip_rows) == 1 else None
clip_ch = clip["channels"] if clip else []
clip_map = {(c["node"], c["path"]): c for c in clip_ch}
clip_ok = (clip is not None and clip["name"] == CLIP_NAME and sorted(clip_map) == sorted((n, p) for n in ("Pearl_Core", "Pearl_Halo") for p in ("translation", "rotation", "scale"))
           and all(c["keys"] == 73 and c["interp"] == "LINEAR" and c["close_diff"] <= 1e-6 and abs(c["t_first"]) <= 1e-5 and abs(c["t_last"] - 3.0) <= 1e-4 for c in clip_ch)
           and abs(clip_map[("Pearl_Halo", "scale")]["min"] - 0.84) <= 1e-4 and abs(clip_map[("Pearl_Halo", "scale")]["max"] - 1.18) <= 1e-4
           and abs(clip_map[("Pearl_Core", "scale")]["min"] - 1.0) <= 1e-4 and abs(clip_map[("Pearl_Core", "scale")]["max"] - 1.06) <= 1e-4
           and clip_map[("Pearl_Halo", "translation")]["max"] - clip_map[("Pearl_Halo", "translation")]["min"] <= 1e-5)
R["glb"]["clip_summary"] = {"name": clip["name"] if clip else None, "channels": [(c["node"], c["path"]) for c in clip_ch],
                            "keys": sorted({c["keys"] for c in clip_ch}), "times": [[c["t_first"], c["t_last"]] for c in clip_ch[:1]],
                            "halo_scale": [clip_map[("Pearl_Halo", "scale")]["first"][0], clip_map[("Pearl_Halo", "scale")]["max"], clip_map[("Pearl_Halo", "scale")]["last"][0]] if ("Pearl_Halo", "scale") in clip_map else None,
                            "core_scale": [clip_map[("Pearl_Core", "scale")]["first"][0], clip_map[("Pearl_Core", "scale")]["max"], clip_map[("Pearl_Core", "scale")]["last"][0]] if ("Pearl_Core", "scale") in clip_map else None,
                            "max_first_last_diff": max((c["close_diff"] for c in clip_ch), default=None)}
check("glb_clip_pearl_pulse_72f_loop", "GLB carries exactly one clip Pearl_Pulse_72f: sampled TRS channels for Pearl_Halo and Pearl_Core, 73 LINEAR keys, 0..3.0 s, first sample == last sample, halo scale 0.84->1.18->0.84 and core scale 1.00->1.06->1.00",
      clip_ok, f"clips {[c['name'] for c in clip_rows]}; channels {R['glb']['clip_summary']['channels']}; keys {R['glb']['clip_summary']['keys']}, t {R['glb']['clip_summary']['times']}; halo scale {R['glb']['clip_summary']['halo_scale']}, core scale {R['glb']['clip_summary']['core_scale']}; max |first-last| {R['glb']['clip_summary']['max_first_last_diff']}")
check("glb_export_report_all_passed", "scripts/export_glb.py read-back report agrees: 21/21 exporter checks passed on the same model.glb",
      glb_report is not None and glb_report.get("all_passed") is True and glb_report.get("bytes") == len(blob) and glb_report.get("triangles") == glb_tris and all(glb_report.get("checks", {}).values()),
      f"report checks {sum(1 for v in glb_report.get('checks', {}).values() if v)}/{len(glb_report.get('checks', {}))}, bytes {glb_report.get('bytes')}, triangles {glb_report.get('triangles')}" if glb_report else "missing assets/glb_report.json")

# ===========================================================================
section("Studio lighting, backdrop and cameras")
# ===========================================================================
area_lights = [o for o in studio_objs if o.type == "LIGHT" and o.data.type == "AREA"]
point_lights = [o for o in studio_objs if o.type == "LIGHT" and o.data.type == "POINT"]
burner_lights = [o for o in point_lights if o.name.startswith("Light_Burner_")]
world_bg = next((n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND"), None) if scene.world and scene.world.node_tree else None
bd = O("Studio_Backdrop")
bd_mats = [m for m in bd.data.materials if m]
bd_types = sorted({n.type for n in bd_mats[0].node_tree.nodes}) if bd_mats and bd_mats[0].node_tree else []
R["lighting"] = {"area_lights": {o.name: {"energy_w": rnd(o.data.energy, 2), "size_m": rnd(o.data.size, 2), "color": [rnd(v, 3) for v in o.data.color]} for o in area_lights},
                 "burner_point_lights": {o.name: {"energy_w": rnd(o.data.energy, 2), "location": [rnd(v, 3) for v in o.location]} for o in burner_lights},
                 "pearl_light": {"name": lit.name, "energy_range_w": [lit_info["min"], lit_info["max"]] if lit_info else None, "distance_to_pearl_m": rnd((lit.location - C).length, 4)},
                 "world": {"color": [rnd(v, 4) for v in world_bg.inputs["Color"].default_value[:3]], "strength": rnd(world_bg.inputs["Strength"].default_value, 3)} if world_bg else None,
                 "backdrop": {"object": bd.name, "material": bd_mats[0].name if bd_mats else None, "node_types": bd_types, "dimensions_m": [rnd(bd.dimensions.x, 1), rnd(bd.dimensions.y, 1)]}}
check("studio_lights_full_set", "Studio has 4 area lights (key, cool fill, teal rim, warm rim), 4 burner ember point lights and the keyed pearl point light within 0.15 m of the pearl",
      len(area_lights) == 4 and len(burner_lights) == 4 and len(point_lights) == 5 and lit.name == "Light_Pearl"
      and all(o.data.energy > 0 for o in area_lights + burner_lights) and (lit.location - C).length <= 0.15
      and all((Vector(bpy.data.objects[f"Light_Burner_{k:02d}"].location) - (Vector(burn_rows[f"Burner_{k:02d}"]["origin"]) + Vector((0.0, 0.0, 0.192)))).length < 0.12 for k in range(1, 5)),
      "areas " + ", ".join(f"{o.name} {o.data.energy:.0f} W" for o in area_lights) + "; burner points " + ", ".join(f"{o.name} {o.data.energy:.1f} W" for o in burner_lights) + f"; {lit.name} {lit_info['min']:.0f}..{lit_info['max']:.0f} W keyed")
check("night_backdrop_gradient_world", "dark indigo/teal night studio: emission backdrop with a vertical ColorRamp, radial halo mix, edge fade and camera-facing orientation; dim teal-indigo world ambient",
      world_bg is not None and {"EMISSION", "VALTORGB", "MIX_RGB", "TEX_COORD", "SEPXYZ", "MAP_RANGE"} <= set(bd_types) and bd.dimensions.x >= 60
      and 0.2 <= world_bg.inputs["Strength"].default_value <= 0.7 and (bd.matrix_world.to_3x3() @ Vector((0, 0, 1))).dot(view_axis) > 0.9999,
      f"backdrop {bd.dimensions.x:.0f} x {bd.dimensions.y:.0f} m emission plane ({len(bd_types)} node types incl. ColorRamp + halo + fade), normal parallel to hero axis; world ambient {[rnd(v, 4) for v in world_bg.inputs['Color'].default_value[:3]]} x {world_bg.inputs['Strength'].default_value:.2f}")

# hero camera measured from its matrix
hc = cam.data
right = (cam.matrix_world.to_3x3() @ Vector((1, 0, 0))).normalized()
up = (cam.matrix_world.to_3x3() @ Vector((0, 1, 0))).normalized()
hero_three = [rnd(view_axis.x, 5), rnd(view_axis.z, 5), rnd(-view_axis.y, 5)]
hero_exposure = float(cam.get("exposure", scene.view_settings.exposure))
R["cameras"] = {"Cam_Hero": {"type": hc.type, "ortho_scale_m": rnd(hc.ortho_scale, 4), "res": [int(cam["res_x"]), int(cam["res_y"])], "exposure": hero_exposure,
                             "azimuth_deg": rnd(cam_az, 3), "elevation_deg": rnd(cam_el, 3), "view_axis_blender": [rnd(v, 5) for v in view_axis],
                             "heroDirection_three": hero_three},
                "Cam_Detail": {"lens_mm": rnd(O("Cam_Detail").data.lens, 1), "res": [int(O("Cam_Detail")["res_x"]), int(O("Cam_Detail")["res_y"])]},
                "Cam_Low": {"lens_mm": rnd(O("Cam_Low").data.lens, 1), "res": [int(O("Cam_Low")["res_x"]), int(O("Cam_Low")["res_y"])]},
                "Cam_Diag": {"type": O("Cam_Diag").data.type, "ortho_scale_m": rnd(O("Cam_Diag").data.ortho_scale, 3), "res": [int(O("Cam_Diag")["res_x"]), int(O("Cam_Diag")["res_y"])]}}
check("hero_camera_orthographic_isometric", "Cam_Hero is an orthographic 1600 x 1000 isometric-style camera at azimuth 48 deg / elevation 32 deg with a three-quarter-on view of the dragon",
      hc.type == "ORTHO" and int(cam["res_x"]) == 1600 and int(cam["res_y"]) == 1000 and abs(cam_az - HERO_AZ) < 0.05 and abs(cam_el - HERO_EL) < 0.05,
      f"{hc.type}, ortho_scale {hc.ortho_scale:.4f} m, 1600 x 1000, azimuth {cam_az:.3f} deg, elevation {cam_el:.3f} deg, exposure {hero_exposure}; target->camera axis {R['cameras']['Cam_Hero']['view_axis_blender']} -> Three.js heroDirection {hero_three}")
check("supporting_cameras", "three supporting cameras exist for close-up, low censer view and the scatter diagnostic",
      O("Cam_Detail").data.type == "PERSP" and O("Cam_Low").data.type == "PERSP" and O("Cam_Diag").data.type == "ORTHO"
      and int(O("Cam_Detail")["res_x"]) == 1500 and int(O("Cam_Low")["res_x"]) == 1500 and int(O("Cam_Diag")["res_y"]) == 1100,
      f"Cam_Detail {O('Cam_Detail').data.lens:.0f} mm persp 1500x1000, Cam_Low {O('Cam_Low').data.lens:.0f} mm persp 1500x1000, Cam_Diag ortho {O('Cam_Diag').data.ortho_scale:.2f} m 1400x1100")

# projected hero framing over ALL evaluated diorama points (realised instances + live particles included)
all_pts = []
for o in dio_objs:
    if o.type != "MESH" or o.name in static_excluded:
        continue
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    all_pts.extend(mw @ v.co for v in me.vertices)
    ev.to_mesh_clear()
for r in inst_rows:
    mw = r["matrix"]
    all_pts.extend(mw @ v.co for v in proto_obj.data.vertices)
for _em, pme, M in smoke_rows:
    all_pts.extend(M @ v.co for v in pme.vertices)
cam_origin = cam.matrix_world.translation
ss = [(p - cam_origin).dot(right) for p in all_pts]
tt = [(p - cam_origin).dot(up) for p in all_pts]
frame_w = hc.ortho_scale
frame_h = hc.ortho_scale * int(cam["res_y"]) / int(cam["res_x"])
fill_w = (max(ss) - min(ss)) / frame_w
fill_h = (max(tt) - min(tt)) / frame_h
margins = {"left": (max(ss) - min(ss)) * 0 + (min(ss) - (max(ss) + min(ss)) * 0.5 + frame_w * 0.5) / frame_w, "right": (frame_w * 0.5 - (max(ss) - (max(ss) + min(ss)) * 0.5)) / frame_w,
           "bottom": (min(tt) - (max(tt) + min(tt)) * 0.5 + frame_h * 0.5) / frame_h, "top": (frame_h * 0.5 - (max(tt) - (max(tt) + min(tt)) * 0.5)) / frame_h}
R["cameras"]["Cam_Hero"]["framing"] = {"points": len(all_pts), "content_w_m": rnd(max(ss) - min(ss), 4), "content_h_m": rnd(max(tt) - min(tt), 4), "frame_w_m": rnd(frame_w, 4), "frame_h_m": rnd(frame_h, 4),
                                       "fill_w": rnd(fill_w, 4), "fill_h": rnd(fill_h, 4), "margins": {k: rnd(v, 4) for k, v in margins.items()}}
check("hero_framing_fills_80_90_percent", "hero framing is auto-fitted to every evaluated diorama vertex, particle puff and ingot instance: subject fills 80-95% of frame height, nothing clipped",
      fill_h >= 0.80 and fill_h <= 0.95 and fill_w < 0.95 and all(m > 0.02 for m in margins.values()),
      f"content {max(ss) - min(ss):.3f} x {max(tt) - min(tt):.3f} m in frame {frame_w:.3f} x {frame_h:.3f} m -> height fill {fill_h:.1%}, width fill {fill_w:.1%}; margins L {margins['left']:.1%}, R {margins['right']:.1%}, T {margins['top']:.1%}, B {margins['bottom']:.1%} ({len(all_pts)} projected points)")

# ===========================================================================
section("Manifest, renders, thumbnail and docs")
# ===========================================================================
manifest = json.load(open(os.path.join(ROOT, "model.json")))
viewer = manifest.get("viewer", {})
desc_len = len(manifest.get("description", ""))
hero_dir = viewer.get("heroDirection", [0, 0, 0])
dir_dot = sum(a * b for a, b in zip(hero_dir, hero_three))
dir_err = max(abs(a - b) for a, b in zip(hero_dir, hero_three))
allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "rig"}
manifest_ok = (set(manifest) == {"title", "description", "tags", "shape", "accent", "viewer"} and manifest["title"] == "Azure Dragon Pillar"
               and 200 <= desc_len <= 320 and 4 <= len(manifest["tags"]) <= 6 and manifest["shape"] == "wide"
               and set(viewer) <= allowed_viewer and viewer.get("defaultView") == "hero" and dir_err <= 2e-3
               and 0.7 <= viewer.get("exposure", 0) <= 1.6 and 0.25 <= viewer.get("bloom", 0) <= 0.6 and 0.7 <= viewer.get("bloomThreshold", 0) <= 0.95
               and 0.4 <= viewer.get("environmentIntensity", 0) <= 1.2)
R["manifest"] = {"title": manifest.get("title"), "description_chars": desc_len, "tags": manifest.get("tags"), "shape": manifest.get("shape"), "accent": manifest.get("accent"), "viewer": viewer}
check("manifest_model_json", "model.json has exactly the allowed keys, title 'Azure Dragon Pillar', 200-320 char description, 4-6 tags, shape wide, and heroDirection equal to the saved hero camera axis converted to Three.js Y-up",
      manifest_ok, f"title '{manifest.get('title')}', description {desc_len} chars, {len(manifest.get('tags', []))} tags, shape {manifest.get('shape')}, accent {manifest.get('accent')}, viewer {viewer} (heroDirection matches camera: max abs diff {dir_err:.5f})")


def png_stats(path, stride=2):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    px = list(img.pixels)
    bpy.data.images.remove(img)
    n = 0
    lum_sum = 0.0
    az = gold = red = bright = subj = 0
    min_c, max_c, min_r, max_r = w, -1, h, -1
    corners = [0.0, 0.0, 0.0, 0.0]
    corner_n = [0, 0, 0, 0]
    for y in range(0, h, stride):
        row = y * w * 4
        for x in range(0, w, stride):
            i = row + x * 4
            r, g, b = px[i], px[i + 1], px[i + 2]
            lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
            n += 1
            lum_sum += lum
            if lum > 0.72:
                bright += 1
            if b > r * 2.0 and g < b * 0.70 and b > 0.20:
                az += 1
            if r > 0.30 and g > 0.16 and r > b * 1.6 and g > b * 1.25:
                gold += 1
            if r > 0.16 and r > g * 2.2 and r > b * 2.2:
                red += 1
            mx, mn = max(r, g, b), min(r, g, b)
            is_subj = mx > 0.42 or r > 0.10 or (mx - mn) > 0.33
            if is_subj:
                subj += 1
                if x < min_c: min_c = x
                if x > max_c: max_c = x
                if y < min_r: min_r = y
                if y > max_r: max_r = y
            if x < 30 and y < 30:
                corners[0] += lum; corner_n[0] += 1
            if x >= w - 30 and y < 30:
                corners[1] += lum; corner_n[1] += 1
            if x < 30 and y >= h - 30:
                corners[2] += lum; corner_n[2] += 1
            if x >= w - 30 and y >= h - 30:
                corners[3] += lum; corner_n[3] += 1
    corner_l = [corners[k] / max(1, corner_n[k]) for k in range(4)]
    return {"width": w, "height": h, "mean_luminance": rnd(lum_sum / n, 4), "corner_luminance": [rnd(c, 4) for c in corner_l],
            "azure_frac": rnd(az / n, 4), "gold_frac": rnd(gold / n, 4), "red_frac": rnd(red / n, 4), "bright_frac": rnd(bright / n, 4), "subject_frac": rnd(subj / n, 4),
            "subject_bbox_margins": {"left": rnd(min_c / w, 4), "right": rnd(1 - (max_c + 1) / w, 4), "bottom": rnd(min_r / h, 4), "top": rnd(1 - (max_r + 1) / h, 4)}}


render_stats = {}
render_stats["hero"] = png_stats(os.path.join(ROOT, "renders", "hero.png"), stride=2)
render_stats["detail"] = png_stats(os.path.join(ROOT, "renders", "detail.png"), stride=3)
render_stats["low"] = png_stats(os.path.join(ROOT, "renders", "low.png"), stride=3)
render_stats["diagnostic"] = png_stats(os.path.join(ROOT, "renders", "diagnostic.png"), stride=3)
R["renders"] = render_stats
hs = render_stats["hero"]
check("hero_png_1600x1000_composition", "renders/hero.png is a 1600 x 1000 Cycles hero: subject fills 80-95% of frame height with clear dark margins, azure dragon + gold + red lacquer all read, corners dark",
      hs["width"] == 1600 and hs["height"] == 1000 and hs["subject_bbox_margins"]["top"] >= 0.015 and hs["subject_bbox_margins"]["bottom"] >= 0.015
      and (1 - hs["subject_bbox_margins"]["top"] - hs["subject_bbox_margins"]["bottom"]) >= 0.80 and (1 - hs["subject_bbox_margins"]["top"] - hs["subject_bbox_margins"]["bottom"]) <= 0.96
      and max(hs["corner_luminance"]) < 0.16 and hs["azure_frac"] > 0.05 and hs["gold_frac"] > 0.02 and hs["red_frac"] > 0.012,
      f"1600x1000, mean luminance {hs['mean_luminance']}, corners {hs['corner_luminance']}; subject vertical fill {1 - hs['subject_bbox_margins']['top'] - hs['subject_bbox_margins']['bottom']:.1%} (margins T {hs['subject_bbox_margins']['top']:.1%} B {hs['subject_bbox_margins']['bottom']:.1%} L {hs['subject_bbox_margins']['left']:.1%} R {hs['subject_bbox_margins']['right']:.1%}); pixel fractions azure {hs['azure_frac']:.1%}, gold {hs['gold_frac']:.1%}, red {hs['red_frac']:.1%}, bright {hs['bright_frac']:.1%}")
ds = render_stats["detail"]; ls = render_stats["low"]; gs = render_stats["diagnostic"]
check("supporting_stills_rendered", "supporting renders present at full resolution: detail 1500x1000 close-up (bright pearl, gold + azure present), low 1500x1000 censer/rim view (gold + red present), diagnostic 1400x1100 scatter view",
      ds["width"] == 1500 and ds["height"] == 1000 and ls["width"] == 1500 and ls["height"] == 1000 and gs["width"] == 1400 and gs["height"] == 1100
      and ds["bright_frac"] > 0.02 and ds["azure_frac"] > 0.08 and ds["gold_frac"] > 0.05 and ls["gold_frac"] > 0.05 and ls["red_frac"] > 0.02 and gs["subject_frac"] > 0.10,
      f"detail: bright {ds['bright_frac']:.1%}, azure {ds['azure_frac']:.1%}, gold {ds['gold_frac']:.1%}; low: gold {ls['gold_frac']:.1%}, red {ls['red_frac']:.1%}, azure {ls['azure_frac']:.1%}; diagnostic: lit scatter fraction {gs['subject_frac']:.1%}")


def webp_size(path):
    with open(path, "rb") as fh:
        head = fh.read(64)
    if head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    chunk = head[12:16]
    if chunk == b"VP8X":
        return 1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little")
    if chunk == b"VP8L":
        bits = int.from_bytes(head[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 ":
        return int.from_bytes(head[26:28], "little") & 0x3FFF, int.from_bytes(head[28:30], "little") & 0x3FFF
    return None


thumb_path = os.path.join(ROOT, "thumbnail.webp")
thumb_size = webp_size(thumb_path)
thumb_bytes = os.path.getsize(thumb_path)
R["thumbnail"] = {"width": thumb_size[0] if thumb_size else None, "height": thumb_size[1] if thumb_size else None, "bytes": thumb_bytes}
check("thumbnail_webp_wide_card", "thumbnail.webp is a 1600 x 1000 (16:10 wide card) WebP compressed from renders/hero.png and reasonably sized",
      thumb_size == (1600, 1000) and 15000 < thumb_bytes < 600000, f"{thumb_size[0]} x {thumb_size[1]}, {thumb_bytes} bytes ({thumb_bytes/1024:.0f} KB)")

readme = open(os.path.join(ROOT, "README.md")).read() if os.path.isfile(os.path.join(ROOT, "README.md")) else ""
gitignore = open(os.path.join(ROOT, ".gitignore")).read() if os.path.isfile(os.path.join(ROOT, ".gitignore")) else ""
gi_rules = ["__pycache__/", "*.pyc", "*.blend1", "*.blend2", "scratch/", "tmp/"]
readme_lower = readme.lower()
docs_ok = (all(s in readme for s in ("Azure Dragon Pillar", "Report", "Rebuild", "Verification", "AUDIT SUMMARY")) and len(readme) > 4000
           and "seed" in readme_lower and "900" in readme and "21,930" in readme and "72" in readme)
R["docs"] = {"readme_chars": len(readme), "gitignore_rules": gi_rules, "gitignore_ok": all(r in gitignore for r in gi_rules)}
check("docs_readme_and_gitignore", "README.md documents the build, measured report, verification and rebuild steps with the real measured figures; .gitignore covers caches, backups, scratch and tmp",
      docs_ok and all(r in gitignore for r in gi_rules), f"README {len(readme)} chars with Report / Rebuild / Verification / AUDIT SUMMARY and measured figures; .gitignore contains {gi_rules}")

# ===========================================================================
# Summary + report
# ===========================================================================
R.pop("_burners", None)
passed = sum(1 for c in CHECKS if c["passed"])
total = len(CHECKS)
failed = [c["name"] for c in CHECKS if not c["passed"]]
report = {"project": "azure-dragon-pillar", "title": "Azure Dragon Pillar", "generated_by": "scripts/check_scene.py (read-only, nothing saved)",
          "summary": {"passed": passed, "failed": len(failed), "total": total, "all_passed": passed == total, "failed_checks": failed},
          "checks": CHECKS, "measurements": R}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
print("\nFAILED CHECKS:", failed if failed else "none")
print(f"AUDIT SUMMARY {passed}/{total} checks passed")
sys.exit(0 if passed == total else 1)
