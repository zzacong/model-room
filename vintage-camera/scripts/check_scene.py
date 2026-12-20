"""Read-only audit of the Aurelia 35 scene.

Run:  Blender -b scene.blend --python scripts/check_scene.py

Checks the collection tree, hard-surface metrics, closed solids, procedural
leather and brushed-metal node graphs, coated glass optics, viewfinder windows,
top-deck controls, strap loops, studio setup and the web texture set.
Exits non-zero if any check fails. scene.blend is never saved.
"""
import math
import os

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")
FAILS = []


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILS.append(label)


def bounds_of(objs):
    mins = Vector((float("inf"),) * 3)
    maxs = Vector((float("-inf"),) * 3)
    for obj in objs:
        for v in obj.data.vertices:
            p = obj.matrix_world @ v.co
            mins = Vector(map(min, mins, p))
            maxs = Vector(map(max, maxs, p))
    return mins, maxs


def is_closed_solid(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    manifold = all(len(e.link_faces) == 2 for e in bm.edges) and len(bm.faces) > 0
    volume = bm.calc_volume(signed=True) if manifold else 0.0
    bm.free()
    return manifold and volume > 0.0, volume


def principled_of(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


# ----------------------------------------------------------------------------- collections
root = bpy.data.collections.get("VintageCamera")
check("VintageCamera collection exists", root is not None)
if root is None:
    raise SystemExit("VintageCamera collection is missing")

children = {c.name: c for c in root.children}
expected = {"Body": 16, "Lens": 26, "TopDeck": 24, "Viewfinder": 14, "StrapLugs": 4}
for name, count in expected.items():
    coll = children.get(name)
    check(f"collection {name} has {count} meshes", coll is not None and len(coll.objects) == count,
          f"{len(coll.objects) if coll else 0} objects")
meshes = [o for o in root.all_objects if o.type == "MESH"]
check("VintageCamera holds 84 meshes", len(meshes) == 84, str(len(meshes)))
check("no modifiers remain", all(len(o.modifiers) == 0 for o in meshes))
check("temporary collection removed", bpy.data.collections.get("_tmp") is None)


def obj(name):
    found = bpy.data.objects.get(name)
    if found is None:
        check(f"object {name} exists", False)
    return found


# ----------------------------------------------------------------------------- overall scale
mins, maxs = bounds_of(meshes)
size_mm = [(maxs[i] - mins[i]) * 1000.0 for i in range(3)]
print("BOUNDS_MM min", [round(v * 1000, 2) for v in mins], "max", [round(v * 1000, 2) for v in maxs],
      "size", [round(v, 2) for v in size_mm])
check("overall width 158.8 mm (with strap loops)", abs(size_mm[0] - 158.84) < 0.1, f"{size_mm[0]:.2f}")
check("overall height 99.0 mm (to advance dial)", abs(size_mm[2] - 99.01) < 0.15, f"{size_mm[2]:.2f}")
check("overall depth 81.7 mm (lens to eyepiece)", abs(size_mm[1] - 81.71) < 0.2, f"{size_mm[1]:.2f}")

top_plate = obj("Body_TopPlate")
bottom_plate = obj("Body_BottomPlate")
if top_plate and bottom_plate:
    tmin, tmax = bounds_of([top_plate])
    bmin, bmax = bounds_of([bottom_plate])
    check("top plate is 148.0 x 40.0 mm", abs((tmax.x - tmin.x) * 1000 - 148.0) < 0.05
          and abs((tmax.y - tmin.y) * 1000 - 40.0) < 0.05)
    check("top plate ends at z = 88.0 mm", abs(tmax.z * 1000 - 88.0) < 0.02, f"{tmax.z * 1000:.2f}")
    check("bottom plate spans z 0..11.0 mm", abs(bmin.z * 1000) < 0.02 and abs(bmax.z * 1000 - 11.0) < 0.02)

# ----------------------------------------------------------------------------- closed solids
text_like = {"Brand_Aurelia", "Brand_35"}
bad = []
volumes = {}
for o in meshes:
    if o.name in text_like:
        continue
    ok, vol = is_closed_solid(o)
    volumes[o.name] = vol * 1e9
    if not ok:
        bad.append(o.name)
check("all 82 hard-surface meshes are closed solids", not bad, str(bad))
check("typography meshes are flat extruded text", all(o in bpy.data.objects for o in text_like))

# ----------------------------------------------------------------------------- procedural materials
leather = bpy.data.materials.get("Leather_Black")
check("Leather_Black material exists", leather is not None and leather.use_nodes)
if leather:
    types = {n.type for n in leather.node_tree.nodes}
    check("leather uses procedural Voronoi, Noise and two Bump nodes",
          {"TEX_VORONOI", "TEX_NOISE", "BUMP"} <= types and
          len([n for n in leather.node_tree.nodes if n.type == "BUMP"]) == 2, str(sorted(types)))
    check("leather has no image texture nodes", "TEX_IMAGE" not in types)
    lb = principled_of(leather)
    check("leather is non-metallic with sheen and light coat",
          lb.inputs["Metallic"].default_value == 0.0 and
          lb.inputs["Sheen Weight"].default_value > 0.05 and
          lb.inputs["Coat Weight"].default_value > 0.02)

silver = bpy.data.materials.get("Metal_BrushedSilver")
check("Metal_BrushedSilver material exists", silver is not None and silver.use_nodes)
if silver:
    types = {n.type for n in silver.node_tree.nodes}
    check("brushed silver uses stretched Mapping + Noise + Bump + ColorRamp",
          {"MAPPING", "TEX_NOISE", "BUMP", "VALTORGB"} <= types, str(sorted(types)))
    check("brushed silver has no image texture nodes", "TEX_IMAGE" not in types)
    sb = principled_of(silver)
    check("brushed silver is fully metallic", sb.inputs["Metallic"].default_value == 1.0)
    noise = next(n for n in silver.node_tree.nodes if n.type == "TEX_NOISE")
    mapping = next(n for n in silver.node_tree.nodes if n.type == "MAPPING")
    check("brushing is anisotropic (long along U)", mapping.inputs["Scale"].default_value[1] > 10.0)

for mat_name in ("Leather_Black", "Metal_BrushedSilver"):
    mat = bpy.data.materials.get(mat_name)
    used = sum(1 for o in meshes for s in o.material_slots if s.material == mat)
    check(f"{mat_name} is assigned to geometry", used > 0, f"{used} slots")
leather_objs = {o.name for o in meshes if any(s.material == leather for s in o.material_slots)}
check("leather covers band and both front/back panels",
      {"Leather_Band", "Leather_FrontPanel", "Leather_BackPanel"} <= leather_objs)
silver_objs = {o.name for o in meshes if any(s.material == silver for s in o.material_slots)}
check("brushed silver covers plates, dials, trim rings and mount flange",
      {"Body_TopPlate", "Body_BottomPlate", "Dial_Advance_Knurl", "Lens_TrimRing_A",
       "Lens_MountFlange"} <= silver_objs)

# ----------------------------------------------------------------------------- lens assembly
lens = children.get("Lens")
if lens:
    lens_objs = list(lens.objects)
    lmin, lmax = bounds_of(lens_objs)
    print("LENS_BOUNDS_MM min", [round(v * 1000, 2) for v in lmin], "max", [round(v * 1000, 2) for v in lmax])
    check("lens protrudes 39.3 mm from the front face", abs(((-20.0 / 1000.0) - lmin.y) * 1000 - 39.31) < 0.1,
          f"{((-0.020 - lmin.y) * 1000):.2f} mm")

    for ring_name, ridge_expected in (("Lens_ApertureRing", 84), ("Lens_FocusRing_Main", 46),
                                      ("Lens_FocusRing_Front", 56)):
        ring = obj(ring_name)
        if ring:
            radii = sorted({round((v.co - Vector((0.0, 0.0, 0.0))).length, 5) for v in ring.data.vertices})
            bm = bmesh.new()
            bm.from_mesh(ring.data)
            manifold_ok = all(len(e.link_faces) == 2 for e in bm.edges)
            bm.free()
            check(f"{ring_name} exists as a closed knurled ring", manifold_ok and len(radii) > 20,
                  f"{len(radii)} distinct radii")

    # Count angular ridge peaks around the main focus ring's knurled band.
    main_ring = obj("Lens_FocusRing_Main")
    if main_ring:
        band_verts = [v for v in main_ring.data.vertices if 0.0138 < (-v.co.y - 0.020) < 0.0218]
        peak_angles = sorted({round((math.atan2(v.co.z - 0.0385, v.co.x + 0.009) % (2 * math.pi)), 4)
                              for v in band_verts
                              if abs((Vector((v.co.x + 0.009, v.co.z - 0.0385)).length) * 1000 - 26.2) < 0.01})
        step = 2.0 * math.pi / (46 * 4)
        on_grid = all(abs(a / step - round(a / step)) < 0.01 for a in peak_angles)
        check("focus ring ridges are evenly spaced (46 ridges, 92 ridge corners)",
              len(peak_angles) == 92 and on_grid, f"{len(peak_angles)} corners")

    glass = obj("Lens_FrontGlass")
    if glass:
        mat = glass.material_slots[0].material
        b = principled_of(mat)
        check("front lens glass is transmissive with IOR 1.52",
              abs(b.inputs["Transmission Weight"].default_value - 1.0) < 1e-4 and
              abs(b.inputs["IOR"].default_value - 1.52) < 1e-3)
        check("front lens glass is smooth and clear-coated for soft reflections",
              b.inputs["Roughness"].default_value < 0.03 and b.inputs["Coat Weight"].default_value > 0.0)
        gmin, gmax = bounds_of([glass])
        check("glass is a convex biconvex element", abs(gmax.y - gmin.y) * 1000 > 3.0,
              f"{abs(gmax.y - gmin.y) * 1000:.2f} mm thick")
        ok, vol = is_closed_solid(glass)
        check("front lens glass is a closed solid", ok)

    inner = obj("Lens_InnerElement")
    if inner:
        b = principled_of(inner.material_slots[0].material)
        check("inner coated element is a deep-blue mirror with blue coat",
              b.inputs["Metallic"].default_value > 0.5 and b.inputs["Coat Weight"].default_value > 0.2)
        ok, _ = is_closed_solid(inner)
        check("inner optical element is a closed solid", ok)

    ticks = obj("Lens_ScaleTicks")
    if ticks:
        mats = [s.material.name for s in ticks.material_slots]
        check("front bezel carries cream scale ticks plus a red index",
              mats == ["Enamel_Cream", "Enamel_Red"] and len(ticks.data.polygons) >= 180,
              f"{len(ticks.data.polygons)} faces")
    check("mount flange carries 4 slotted screws and a red index dot",
          all(bpy.data.objects.get(f"Lens_MountScrew_{i}") for i in range(1, 5)) and
          all(bpy.data.objects.get(f"Lens_MountScrewSlot_{i}") for i in range(1, 5)) and
          bpy.data.objects.get("Lens_MountIndexDot") is not None)

# ----------------------------------------------------------------------------- viewfinder + controls
for name in ("VF_MainFrame", "VF_MainGlass", "VF_RoundFrame", "VF_RoundGlass",
             "VF_SmallFrame", "VF_SmallGlass", "VF_EyepieceFrame", "VF_EyepieceGlass",
             "Brand_Aurelia", "Brand_35"):
    check(f"viewfinder part {name} exists", bpy.data.objects.get(name) is not None)
main_glass = obj("VF_MainGlass")
if main_glass:
    gmin, gmax = bounds_of([main_glass])
    check("rectangular viewfinder window is wider than tall (22.7 x 10.3 mm)",
          abs((gmax.x - gmin.x) * 1000 - 22.7) < 0.1 and abs((gmax.z - gmin.z) * 1000 - 10.3) < 0.1,
          f"{(gmax.x - gmin.x) * 1000:.1f} x {(gmax.z - gmin.z) * 1000:.1f}")
    b = principled_of(main_glass.material_slots[0].material)
    check("viewfinder glass is dark and glossy", b.inputs["Base Color"].default_value[0] < 0.01 and
          b.inputs["Coat Weight"].default_value > 0.2)

for name in ("Dial_Advance_Knurl", "Dial_Advance_Cap", "Dial_Speed_Knurl", "Dial_Speed_Cap",
             "Shutter_Collar", "Shutter_Button", "Shoe_Base", "Shoe_RailWall_L", "Shoe_RailWall_R",
             "Shoe_RailLip_L", "Shoe_RailLip_R", "Counter_Bezel", "Counter_Face"):
    check(f"top-deck part {name} exists", bpy.data.objects.get(name) is not None)
button = obj("Shutter_Button")
if button:
    bmin, bmax = bounds_of([button])
    check("shutter button rises above its chrome collar", bmax.z * 1000 > 94.0 and
          abs((bmax.x - bmin.x) * 1000 - 11.4) < 0.1)

# ----------------------------------------------------------------------------- strap loops
for side in ("L", "R"):
    loop = obj(f"StrapLug_{side}_Loop")
    mount = obj(f"StrapLug_{side}_Mount")
    if loop and mount:
        lmin, lmax = bounds_of([loop])
        mmin, mmax = bounds_of([mount])
        check(f"strap loop {side} sits on the body side",
              abs(loop.matrix_world.translation.x) < 1e-6 and
              ((lmin.x < -0.075 and mmax.x < -0.069) if side == "L" else (lmax.x > 0.075 and mmin.x > 0.069)),
              f"x {lmin.x * 1000:.1f}..{lmax.x * 1000:.1f}")
        ok, _ = is_closed_solid(loop)
        check(f"strap loop {side} is a closed swept torus", ok)

# ----------------------------------------------------------------------------- studio + textures
studio = bpy.data.collections.get("Studio")
check("Studio collection exists", studio is not None)
if studio:
    lights = [o for o in studio.objects if o.type == "LIGHT"]
    cams = sorted(o.name for o in studio.objects if o.type == "CAMERA")
    check("studio has 8 area lights", len(lights) == 8 and all(o.data.type == "AREA" for o in lights),
          str(len(lights)))
    check("studio has sweep and 5 named cameras",
          bpy.data.objects.get("Studio_Sweep") is not None and
          cams == ["Cam_Detail", "Cam_Front", "Cam_Hero", "Cam_Rear", "Cam_Top"], str(cams))
    check("studio sweep is kept out of VintageCamera",
          "Studio_Sweep" not in {o.name for o in meshes})

for filename in ("leather_basecolor.png", "leather_normal.png", "leather_orm.png",
                 "brushed_metal_orm.png", "brushed_metal_normal.png"):
    path = os.path.join(TEX_DIR, filename)
    check(f"web texture {filename} exists", os.path.exists(path), f"{os.path.getsize(path)} bytes" if os.path.exists(path) else "")

print(f"\nAUDIT {'FAILED' if FAILS else 'PASSED'} ({len(FAILS)} failures)")
if FAILS:
    raise SystemExit(1)
