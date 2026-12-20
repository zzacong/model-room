#!/usr/bin/env python3
"""Create the lightweight GLB used by the central model viewer.

Opens the high-detail Cycles scene, then only in memory:
  * thins tinsel fibres to a web-friendly subset (kept evenly by random sampling)
  * replaces 42-vertex LED bulbs with 12-vertex icosahedra
  * converts bevelled curve objects (glasses, laces seams) to meshes
  * swaps procedural Cycles shaders for simple glTF-safe WEB_* materials
  * exports the Y-up binary glTF to model.glb

Run:
  /Applications/Blender.app/Contents/MacOS/Blender -b scene.blend \
      --python scripts/export_web_model.py
"""
import bpy
import bmesh
import os
import sys
import math
import random
import time
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
GLB_PATH = os.path.join(ROOT, "model.glb")

FUZZ_RATIO = 0.24
SEED = 20261219


# ---------------------------------------------------------------------------
# Geometry thinning
# ---------------------------------------------------------------------------

def reduce_fuzz(obj, ratio, rng):
    """Keep a random subset of complete 9-vertex / 6-quad fibre prisms."""
    me = obj.data
    n_strands = len(me.vertices) // 9
    if n_strands == 0 or n_strands * 9 != len(me.vertices) or len(me.polygons) != n_strands * 6:
        print(f"[fuzz] skip unexpected topology: {obj.name} v={len(me.vertices)} p={len(me.polygons)}")
        return 0, n_strands
    k = max(1, int(round(n_strands * ratio)))
    chosen = sorted(rng.sample(range(n_strands), k))
    old_mats = [m for m in me.materials if m is not None]
    old_co = [v.co.copy() for v in me.vertices]
    old_faces = [tuple(p.vertices) for p in me.polygons]
    verts = []
    faces = []
    for si in chosen:
        vo = si * 9
        fo = si * 6
        base = len(verts)
        verts.extend(tuple(old_co[vo + q]) for q in range(9))
        for f in old_faces[fo:fo + 6]:
            faces.append(tuple(base + (idx - vo) for idx in f))
    nm = bpy.data.meshes.new(obj.name + "_web")
    nm.from_pydata(verts, [], faces)
    nm.update()
    for m in old_mats:
        nm.materials.append(m)
    for poly in nm.polygons:
        poly.use_smooth = True
    obj.data = nm
    return k, n_strands


ICO_PHI = (1.0 + math.sqrt(5.0)) / 2.0
ICO_VERTS_RAW = [
    (-1, ICO_PHI, 0), (1, ICO_PHI, 0), (-1, -ICO_PHI, 0), (1, -ICO_PHI, 0),
    (0, -1, ICO_PHI), (0, 1, ICO_PHI), (0, -1, -ICO_PHI), (0, 1, -ICO_PHI),
    (ICO_PHI, 0, -1), (ICO_PHI, 0, 1), (-ICO_PHI, 0, -1), (-ICO_PHI, 0, 1),
]
ICO_VERTS = [tuple(Vector(v).normalized()) for v in ICO_VERTS_RAW]
ICO_FACES = [
    (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
    (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
    (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
    (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
]


def simplify_leds(obj):
    """Swap 42-vertex ico bulbs for 12-vertex icosahedra, preserving positions/radii."""
    me = obj.data
    # bmesh's subdivisions=1 icosphere is already a 12-vertex / 20-face icosahedron
    if len(me.vertices) % 12 == 0 and len(me.polygons) == (len(me.vertices) // 12) * 20:
        return len(me.vertices) // 12
    n = len(me.vertices) // 42
    if n == 0 or n * 42 != len(me.vertices) or len(me.polygons) != n * 80:
        print(f"[leds] skip unexpected topology: {obj.name} v={len(me.vertices)} p={len(me.polygons)}")
        return 0
    old_co = [v.co.copy() for v in me.vertices]
    verts = []
    faces = []
    for i in range(n):
        chunk = old_co[i * 42:(i + 1) * 42]
        center = Vector((0, 0, 0))
        for c in chunk:
            center += c
        center /= 42.0
        rsum = 0.0
        for c in chunk:
            rsum += (c - center).length
        radius = (rsum / 42.0) / 0.965
        base = len(verts)
        for u in ICO_VERTS:
            verts.append((center.x + u[0] * radius, center.y + u[1] * radius, center.z + u[2] * radius))
        for f in ICO_FACES:
            faces.append((base + f[0], base + f[1], base + f[2]))
    nm = bpy.data.meshes.new(obj.name + "_web")
    nm.from_pydata(verts, [], faces)
    nm.update()
    for poly in nm.polygons:
        poly.use_smooth = True
    obj.data = nm
    return n


def convert_curves_to_mesh():
    curves = [o for o in bpy.data.objects if o.type == "CURVE"]
    for obj in curves:
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.convert(target="MESH")
    print(f"[curves] converted {len(curves)} curve objects")


# ---------------------------------------------------------------------------
# Simple glTF-safe materials (the viewer rebuilds richer Three.js materials by name)
# ---------------------------------------------------------------------------

def make_web_material(key, base, metallic=0.0, roughness=0.55, emissive=None, strength=0.0, alpha=1.0):
    mat = bpy.data.materials.new("WEB_" + key)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs["BSDF"], out.inputs["Surface"])
    p.inputs["Base Color"].default_value = (base[0], base[1], base[2], 1.0)
    p.inputs["Metallic"].default_value = metallic
    p.inputs["Roughness"].default_value = roughness
    if emissive is not None:
        p.inputs["Emission Color"].default_value = (emissive[0], emissive[1], emissive[2], 1.0)
        p.inputs["Emission Strength"].default_value = strength
    if alpha < 1.0:
        p.inputs["Alpha"].default_value = alpha
        try:
            mat.blend_method = "BLEND"
        except Exception:
            pass
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    mat.diffuse_color = (base[0], base[1], base[2], alpha)
    return mat


def build_web_materials():
    specs = {
        "core_red": dict(base=(0.42, 0.012, 0.008), metallic=0.10, roughness=0.62, emissive=(0.95, 0.012, 0.006), strength=0.30),
        "core_white": dict(base=(0.42, 0.55, 0.78), metallic=0.10, roughness=0.58, emissive=(0.42, 0.62, 1.0), strength=0.32),
        "core_gold": dict(base=(0.64, 0.38, 0.055), metallic=0.18, roughness=0.55, emissive=(1.0, 0.58, 0.10), strength=0.32),
        "fiber_red": dict(base=(0.62, 0.02, 0.01), metallic=0.15, roughness=0.46, emissive=(1.0, 0.025, 0.012), strength=0.42),
        "fiber_white": dict(base=(0.55, 0.68, 0.92), metallic=0.15, roughness=0.46, emissive=(0.55, 0.72, 1.0), strength=0.42),
        "fiber_gold": dict(base=(0.78, 0.50, 0.09), metallic=0.20, roughness=0.44, emissive=(1.0, 0.64, 0.15), strength=0.42),
        "led_red": dict(base=(0.30, 0.01, 0.005), roughness=0.25, emissive=(1.0, 0.04, 0.018), strength=14.0),
        "led_cool": dict(base=(0.20, 0.28, 0.45), roughness=0.25, emissive=(0.58, 0.80, 1.0), strength=12.0),
        "led_gold": dict(base=(0.40, 0.24, 0.06), roughness=0.25, emissive=(1.0, 0.64, 0.16), strength=12.0),
        "skin": dict(base=(0.255, 0.095, 0.048), roughness=0.52, metallic=0.0),
        "lips": dict(base=(0.125, 0.038, 0.028), roughness=0.45),
        "mouthline": dict(base=(0.026, 0.011, 0.009), roughness=0.6),
        "nostril": dict(base=(0.016, 0.007, 0.005), roughness=0.7),
        "iris": dict(base=(0.075, 0.036, 0.014), roughness=0.16, metallic=0.05),
        "pupil": dict(base=(0.004, 0.003, 0.003), roughness=0.10),
        "sclera": dict(base=(0.64, 0.59, 0.52), roughness=0.16),
        "catchlight": dict(base=(1.0, 0.96, 0.9), roughness=0.2, emissive=(1.0, 0.95, 0.86), strength=2.2),
        "hair": dict(base=(0.014, 0.010, 0.008), roughness=0.42, metallic=0.0),
        "hair_tuft": dict(base=(0.012, 0.009, 0.007), roughness=0.44, metallic=0.0),
        "brow": dict(base=(0.010, 0.008, 0.006), roughness=0.7),
        "frames": dict(base=(0.008, 0.008, 0.010), roughness=0.30, metallic=0.12),
        "hinge": dict(base=(0.55, 0.55, 0.57), roughness=0.25, metallic=0.9),
        "lens": dict(base=(0.78, 0.88, 1.0), roughness=0.05, metallic=0.0, alpha=0.16),
        "shirt": dict(base=(0.022, 0.026, 0.038), roughness=0.86),
        "sneaker_upper": dict(base=(0.72, 0.71, 0.67), roughness=0.46),
        "sneaker_collar": dict(base=(0.56, 0.56, 0.52), roughness=0.64),
        "sneaker_sole": dict(base=(0.48, 0.47, 0.43), roughness=0.7),
        "sneaker_lace": dict(base=(0.78, 0.77, 0.72), roughness=0.74),
        "sneaker_stripe": dict(base=(0.17, 0.18, 0.20), roughness=0.5, metallic=0.15),
        "boot_sole": dict(base=(0.018, 0.016, 0.014), roughness=0.65),
        "armature": dict(base=(0.50, 0.52, 0.55), roughness=0.34, metallic=0.9),
        "platform": dict(base=(0.52, 0.49, 0.42), roughness=0.62),
        "screw": dict(base=(0.20, 0.16, 0.10), roughness=0.35, metallic=0.85),
        "asphalt": dict(base=(0.020, 0.022, 0.028), roughness=0.82),
        "concrete": dict(base=(0.060, 0.058, 0.055), roughness=0.86),
        "facade": dict(base=(0.050, 0.044, 0.038), roughness=0.88),
        "column": dict(base=(0.15, 0.12, 0.095), roughness=0.82),
        "door": dict(base=(0.020, 0.026, 0.034), roughness=0.5, metallic=0.2),
        "iron": dict(base=(0.045, 0.048, 0.055), roughness=0.42, metallic=0.75),
        "lamp_globe": dict(base=(1.0, 0.55, 0.22), roughness=0.2, emissive=(1.0, 0.54, 0.20), strength=9.0),
        "far_lamp": dict(base=(1.0, 0.60, 0.28), roughness=0.2, emissive=(1.0, 0.58, 0.26), strength=7.0),
        "sconce_warm": dict(base=(1.0, 0.58, 0.26), roughness=0.2, emissive=(1.0, 0.56, 0.24), strength=6.0),
        "sconce_cool": dict(base=(0.6, 0.78, 1.0), roughness=0.2, emissive=(0.58, 0.78, 1.0), strength=5.0),
        "default": dict(base=(0.3, 0.3, 0.3), roughness=0.6),
    }
    return {k: make_web_material(k, **v) for k, v in specs.items()}


KEY_BY_OLD = {
    "MAT_TinselCore_Red": "core_red", "MAT_TinselCore_White": "core_white", "MAT_TinselCore_Gold": "core_gold",
    "MAT_TinselFiber_Red": "fiber_red", "MAT_TinselFiber_White": "fiber_white", "MAT_TinselFiber_Gold": "fiber_gold",
    "MAT_LED_Red_640nm": "led_red", "MAT_LED_CoolWhite_7000K": "led_cool", "MAT_LED_Gold_2800K": "led_gold",
    "MAT_Skin_MediumBrown": "skin", "MAT_Lips": "lips", "MAT_MouthLine": "mouthline", "MAT_Nostril": "nostril",
    "MAT_Iris": "iris", "MAT_Pupil": "pupil", "MAT_Sclera": "sclera", "MAT_EyeCatchlight": "catchlight",
    "MAT_Hair": "hair", "MAT_HairTuft": "hair_tuft", "MAT_Brow": "brow",
    "MAT_Glasses_BlackAcetate": "frames", "MAT_Glasses_Hinge": "hinge", "MAT_GlassesLens": "lens",
    "MAT_Shirt_CharcoalKnit": "shirt",
    "MAT_Sneaker_WhiteLeather": "sneaker_upper", "MAT_Sneaker_PaddedCollar": "sneaker_collar",
    "MAT_Sneaker_SoleRubber": "sneaker_sole", "MAT_Sneaker_Laces": "sneaker_lace", "MAT_Sneaker_GreyStripes": "sneaker_stripe",
    "MAT_Boots_RubberSole": "boot_sole", "MAT_Armature_GalvanisedWire": "armature",
    "MAT_Platform_PaintedPlywood": "platform", "MAT_Platform_Screws": "screw",
    "MAT_Asphalt": "asphalt", "MAT_Sidewalk_Concrete": "concrete",
    "MAT_Building_StoneDark": "facade", "MAT_Building_ColumnStone": "column", "MAT_Building_DarkDoor": "door",
    "MAT_Street_Iron": "iron",
    "MAT_Lamp_WarmGlass": "lamp_globe", "MAT_Lamp_FarGlass": "far_lamp",
    "MAT_FairyBulb_Warm": "sconce_warm", "MAT_FairyBulb_Cool": "sconce_cool",
}


def assign_web_materials(web_mats):
    missing = set()
    count = 0
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        me = obj.data
        old = [m.name for m in me.materials if m is not None]
        key = None
        if len(old) == 1:
            key = KEY_BY_OLD.get(old[0])
            if key is None and old[0].startswith("WEB_"):
                key = old[0][4:]
        if key is None:
            missing.add((obj.name, tuple(old)))
            key = "default"
        me.materials.clear()
        me.materials.append(web_mats[key])
        count += 1
    if missing:
        print("[materials] unmapped:", sorted(missing)[:20])
    print(f"[materials] reassigned {count} meshes")


def main():
    t0 = time.time()
    rng = random.Random(SEED)

    # Do not export helpers that the viewer replaces with its own versions.
    for name in ("Street_Asphalt",):
        ob = bpy.data.objects.get(name)
        if ob:
            bpy.data.objects.remove(ob, do_unlink=True)

    convert_curves_to_mesh()

    fuzz_objs = [o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("Fuzz_")]
    kept_total = 0
    orig_total = 0
    for obj in fuzz_objs:
        k, n = reduce_fuzz(obj, FUZZ_RATIO, rng)
        kept_total += k
        orig_total += n
    print(f"[fuzz] kept {kept_total} of {orig_total} strands ({kept_total / max(orig_total, 1):.1%})")

    led_objs = [o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("LED_")]
    led_total = 0
    for obj in led_objs:
        led_total += simplify_leds(obj)
    print(f"[leds] simplified {led_total} bulbs to 20-face icosahedra")

    web_mats = build_web_materials()
    assign_web_materials(web_mats)

    # Count what actually remains and export.
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    nverts = sum(len(o.data.vertices) for o in meshes)
    npolys = sum(len(o.data.polygons) for o in meshes)
    ntris = sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons)
    print(f"[web] {len(meshes)} meshes, {nverts} verts, {npolys} polys, {ntris} triangles")

    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.export_scene.gltf(
        filepath=GLB_PATH,
        export_format="GLB",
        use_selection=False,
        export_apply=True,
        export_yup=True,
        export_texcoords=False,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_cameras=False,
        export_lights=False,
        export_animations=False,
        export_skins=False,
        export_morph=False,
        export_extras=False,
        export_shared_accessors=True,
    )
    glb_size = os.path.getsize(GLB_PATH)
    print(
        f"[export] {glb_size / 1e6:.2f} MB, {len(meshes)} meshes, {ntris} triangles, "
        f"{kept_total}/{orig_total} strands, {led_total} LEDs"
    )
    print(f"[export] {GLB_PATH}")
    print(f"[export] done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
