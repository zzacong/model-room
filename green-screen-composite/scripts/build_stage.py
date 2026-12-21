#!/usr/bin/env python3
"""Add the web-exhibit stage (`Scene_Exhibit`) to scene.blend and write assets/stage_report.json.

Run:  Blender -b scene.blend --python scripts/build_stage.py

Scene_Exhibit is a showroom diorama of the shot itself, built from real geometry:
  Exhibit collection   Stage_Deck / Plinth, pure-green emissive cove cyclorama, Suzanne (subdivided
                       real monkey mesh, 48-frame 360-degree yaw clip `GreenScreen_48f`), pedestal,
                       a 16:9 program monitor displaying the final composited frame 24 (embedded
                       JPEG emissive texture) and a studio softbox aimed at Suzanne.
  Studio collection    Stage_Cam_Hero, Stage_Cam_Wide, three area lights (not exported to model.glb).

The shot scenes (Scene_FG / Scene_BG / Scene_Comp) are left untouched; the file is saved with
Scene_Comp active so render_composite.py and a human opening scene.blend both land on the comp.
"""
import json
import math
import os
import shutil
import subprocess
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
RENDERS = os.path.join(ROOT, "renders")
W, H, FPS, F0, F1, NFRAMES = 1920, 1080, 24, 1, 48, 48
CLIP_NAME = "GreenScreen_48f"
DECK_TOP = 0.06
DEG = math.pi / 180.0
MAGICK = shutil.which("magick") or shutil.which("convert") or "/opt/homebrew/bin/magick"

SUZANNE_POS = Vector((-0.72, 0.05, 1.36))
SUZANNE_SCALE = 0.62
SUZANNE_YAW_START = -38.0 * DEG  # hero three-quarter view at frame 1
MONITOR_RIG_LOC = (1.36, -0.64, DECK_TOP)
MONITOR_YAW, MONITOR_TILT = -26.0 * DEG, -6.0 * DEG
SOFTBOX_RIG_LOC = (-2.34, -0.90, DECK_TOP)
HERO_CAM_POS = Vector((-0.55, -8.30, 3.55))
HERO_CAM_TARGET = Vector((0.08, 0.08, 1.02))


def hexlin(h):
    h = h.lstrip("#")

    def s2l(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return tuple(s2l(int(h[i:i + 2], 16) / 255.0) for i in (0, 2, 4))


def rgba(h, a=1.0):
    return (*hexlin(h), a)


# --------------------------------------------------------------------------- materials
def make_pbr(name, base_hex, metallic=0.0, roughness=0.5, coat=0.0, emission_hex=None, emission_strength=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    bsdf.inputs["Base Color"].default_value = rgba(base_hex)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.12
    if emission_hex:
        bsdf.inputs["Emission Color"].default_value = rgba(emission_hex)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    mat.use_backface_culling = True
    return mat


def make_emission(name, color, strength=1.0, double_sided=False):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (240, 0)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    mat.use_backface_culling = not double_sided
    mat["emission_color_rgb"] = list(color)
    mat["emission_strength"] = strength
    return mat


def make_screen_material(name, image):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (60, 0)
    bsdf.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.location = (-260, 0)
    tex.image = image
    tex.interpolation = "Linear"
    tex.extension = "EXTEND"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 1.0
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    mat.use_backface_culling = True
    return mat


# --------------------------------------------------------------------------- mesh helpers
def link_obj(name, mesh, collection, material=None, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = rot
    obj.scale = scale
    collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    if material is not None:
        if isinstance(material, (list, tuple)):
            for m in material:
                mesh.materials.append(m)
        else:
            mesh.materials.append(material)
    return obj


def rounded_box_mesh(name, size, bevel=0.0, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segments, profile=0.5,
                        affect="EDGES", clamp_overlap=True)
    me = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        n = p.normal
        p.use_smooth = max(abs(n.x), abs(n.y), abs(n.z)) < 0.999
    me.update()
    return me


def rounded_box(name, size, bevel, segments, collection, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    me = rounded_box_mesh(name, size, bevel, segments)
    return link_obj(name, me, collection, material, parent, loc, rot)


def cylinder_mesh(name, radius, depth, segments=28, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments, radius1=radius, radius2=radius, depth=depth)
    me = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = abs(p.normal.z) < 0.9
    me.update()
    return me


def cylinder(name, radius, depth, segments, collection, material, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    me = cylinder_mesh(name, radius, depth, segments)
    return link_obj(name, me, collection, material, parent, loc, rot)


def quad_mesh(name, corners, uvs=None):
    me = bpy.data.meshes.new(name + "_Mesh")
    me.from_pydata([tuple(c) for c in corners], [], [(0, 1, 2, 3)])
    if uvs is not None:
        uv = me.uv_layers.new(name="UVMap")
        for loop_idx, uv_co in zip(range(4), uvs):
            uv.data[loop_idx].uv = uv_co
    me.update()
    return me


def iter_fcurves(action):
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        for fc in action.fcurves:
            yield fc
        return
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                for fc in bag.fcurves:
                    yield fc


def aim(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


# --------------------------------------------------------------------------- exhibit geometry
def build_cyc(collection, mat, half_w=2.75, z_base=DECK_TOP + 0.006):
    """Infinite-cove cyclorama: flat green floor -> radius cove -> vertical wall."""
    prof = [(0.46, z_base), (0.62, z_base), (0.78, z_base)]
    r = 0.92
    cy, cz = 0.85 + 0.0, z_base + r
    for k in range(1, 15):
        th = (math.pi / 2) * k / 14.0
        prof.append((cy + r * math.sin(th), cz - r * math.cos(th)))
    wall_y = cy + r
    top_z = z_base + 2.62
    for z in (z_base + r + 0.35, z_base + r + 0.90, z_base + r + 1.45, top_z):
        prof.append((wall_y, z))
    xs = (-half_w, half_w)
    verts = []
    for (y, z) in prof:
        verts.append((xs[0], y, z))
        verts.append((xs[1], y, z))
    faces = []
    for i in range(len(prof) - 1):
        a0, a1 = 2 * i, 2 * i + 1
        b0, b1 = 2 * (i + 1), 2 * (i + 1) + 1
        faces.append((a0, a1, b1, b0))
    me = bpy.data.meshes.new("Ex_Cyclorama_Mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    obj = link_obj("Ex_Cyclorama", me, collection, mat)
    obj["role"] = "pure-green emissive cove cyclorama; Emission (0, 1, 0) x 1.0"
    return obj, {"half_width_m": half_w, "wall_y_m": wall_y, "top_z_m": top_z + 0.0, "profile_points": len(prof), "quads": len(faces)}


def build_exhibit(collection):
    mats = {
        "deck": make_pbr("Stage_Deck_Graphite", "#121A2A", metallic=0.35, roughness=0.36),
        "plinth": make_pbr("Stage_Plinth_Orange", "#FF6B2C", metallic=0.1, roughness=0.42, emission_hex="#FF6B2C", emission_strength=0.35),
        "graphite": make_pbr("Stage_Monitor_Graphite", "#1B2436", metallic=0.45, roughness=0.34),
        "silver": make_pbr("Stage_Satin_Alloy", "#C4CEDD", metallic=0.92, roughness=0.28),
        "pedestal": make_pbr("Stage_Pedestal_Navy", "#22304B", metallic=0.55, roughness=0.38),
        "coral": make_pbr("Ex_Suzanne_Coral_Satin", "#DD4527", metallic=0.0, roughness=0.40, coat=0.18),
        "green": make_emission("Ex_Cyclorama_Green", (0.0, 1.0, 0.0), 1.0, double_sided=True),
        "warm": make_emission("Stage_Softbox_Warm", hexlin("#FFE3C6"), 3.0),
        "amber": make_emission("Stage_Accent_Amber", hexlin("#FF7A2E"), 2.2),
    }
    # ---- deck + plinth
    rounded_box("Stage_Plinth", (6.56, 4.56, 0.09), 0.03, 3, collection, mats["plinth"], loc=(0, 0, -0.075))
    rounded_box("Stage_Deck", (6.38, 4.38, 0.14), 0.028, 3, collection, mats["deck"], loc=(0, 0, DECK_TOP - 0.07))
    # thin satin inlay strips running the long way on the deck front (studio floor marks)
    for i, x in enumerate((-2.42, 2.42)):
        rounded_box(f"Stage_Inlay_{i + 1}", (0.028, 2.9, 0.006), 0.002, 1, collection, mats["silver"],
                    loc=(x, -0.62, DECK_TOP + 0.003))
    # ---- cyclorama
    cyc, cyc_info = build_cyc(collection, mats["green"])
    # ---- pedestal + Suzanne
    px, py = SUZANNE_POS.x, SUZANNE_POS.y
    cylinder("Ex_Pedestal", 0.56, 0.27, 36, collection, mats["pedestal"], loc=(px, py, DECK_TOP + 0.135))
    cylinder("Ex_Pedestal_Ring", 0.60, 0.035, 36, collection, mats["silver"], loc=(px, py, DECK_TOP + 0.285))
    cylinder("Ex_Pedestal_Light", 0.50, 0.018, 36, collection, mats["green"], loc=(px, py, DECK_TOP + 0.312))
    return mats, cyc_info


def build_suzanne(collection, mat, scene):
    bpy.context.window.scene = scene
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.ops.mesh.primitive_monkey_add(size=2.0, enter_editmode=False, align="WORLD", location=(0, 0, 0), rotation=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = "Ex_Suzanne"
    obj.data.name = "Ex_Suzanne_Mesh"
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    collection.objects.link(obj)
    sub = obj.modifiers.new("Smooth_Subdiv", "SUBSURF")
    sub.subdivision_type = "CATMULL_CLARK"
    sub.levels = 2
    sub.render_levels = 2
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=sub.name)
    me = obj.data
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    obj.location = SUZANNE_POS
    obj.scale = (SUZANNE_SCALE,) * 3
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = (0.0, 0.0, SUZANNE_YAW_START)
    # 48 exported frames (1..48) sample the 360-degree turn; key 49 == key 1 so the motion is truly cyclic.
    for frame in (F0, F1 + 1):
        obj.rotation_euler[2] = SUZANNE_YAW_START + 2.0 * math.pi * (frame - F0) / NFRAMES
        obj.keyframe_insert("rotation_euler", index=2, frame=frame)
    act = obj.animation_data.action
    act.name = CLIP_NAME
    for fc in iter_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    obj.rotation_euler[2] = SUZANNE_YAW_START
    return obj, len(me.vertices), len(me.polygons)


def build_monitor(collection, mats, image):
    rig = bpy.data.objects.new("Ex_Monitor_Rig", None)
    rig.empty_display_size = 0.4
    rig.location = MONITOR_RIG_LOC
    rig.rotation_euler = (MONITOR_TILT, 0.0, MONITOR_YAW)
    collection.objects.link(rig)
    rounded_box("Ex_Mon_Base", (0.74, 0.38, 0.036), 0.014, 2, collection, mats["graphite"], rig, loc=(0, 0.02, 0.018))
    rounded_box("Ex_Mon_Neck", (0.17, 0.055, 0.80), 0.02, 2, collection, mats["silver"], rig, loc=(0, 0.025, 0.40))
    rounded_box("Ex_Mon_Body", (1.92, 0.07, 1.13), 0.028, 3, collection, mats["graphite"], rig, loc=(0, 0, 1.30))
    # rear electronics pod for silhouette interest on the back
    rounded_box("Ex_Mon_Pod", (0.86, 0.045, 0.46), 0.02, 2, collection, mats["graphite"], rig, loc=(0, 0.055, 1.28))
    screen_mat = make_screen_material("Ex_Screen_Program_Frame24", image)
    corners = [(-0.88, -0.040, 0.805), (0.88, -0.040, 0.805), (0.88, -0.040, 1.795), (-0.88, -0.040, 1.795)]
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    me = quad_mesh("Ex_Mon_Screen", corners, uvs)
    screen = link_obj("Ex_Mon_Screen", me, collection, screen_mat, parent=rig)
    screen["role"] = "16:9 emissive program monitor showing the embedded final composited frame 24 (1280x720 JPEG)"
    rounded_box("Ex_Mon_Accent", (0.46, 0.010, 0.016), 0.004, 1, collection, mats["amber"], rig, loc=(0, -0.036, 0.771))
    rounded_box("Ex_Mon_Tally", (0.10, 0.010, 0.016), 0.004, 1, collection, mats["amber"], rig, loc=(0.86, -0.036, 0.771))
    return rig


def build_softbox(collection, mats):
    rig = bpy.data.objects.new("Ex_Softbox_Rig", None)
    rig.empty_display_size = 0.3
    rig.location = SOFTBOX_RIG_LOC
    # yaw so the head's local -Y points at Suzanne
    to_s = (Vector((SUZANNE_POS.x, SUZANNE_POS.y, 0.0)) - Vector((SOFTBOX_RIG_LOC[0], SOFTBOX_RIG_LOC[1], 0.0)))
    rig.rotation_euler = (0.0, 0.0, math.atan2(to_s.x, -to_s.y))
    collection.objects.link(rig)
    cylinder("Ex_Softbox_Base", 0.21, 0.034, 28, collection, mats["graphite"], rig, loc=(0, 0.03, 0.017))
    cylinder("Ex_Softbox_Pole", 0.022, 1.24, 18, collection, mats["silver"], rig, loc=(0, 0.03, 0.65))
    rounded_box("Ex_Softbox_Head", (0.68, 0.15, 0.50), 0.035, 2, collection, mats["graphite"], rig, loc=(0, -0.02, 1.56))
    corners = [(-0.30, -0.0965, 1.35), (0.30, -0.0965, 1.35), (0.30, -0.0965, 1.77), (-0.30, -0.0965, 1.77)]
    me = quad_mesh("Ex_Softbox_Face", corners)
    face = link_obj("Ex_Softbox_Face", me, collection, mats["warm"], parent=rig)
    face["role"] = "emissive warm softbox diffuser aimed at Suzanne"
    return rig, math.degrees(rig.rotation_euler[2])


def build_studio(studio, exhibit_col):
    # lights
    def area(name, loc, target, power, hexcol, size, size_y):
        data = bpy.data.lights.new(name, type="AREA")
        data.energy = power
        data.color = hexlin(hexcol)
        data.shape = "RECTANGLE"
        data.size, data.size_y = size, size_y
        ob = bpy.data.objects.new(name, data)
        ob.location = loc
        aim(ob, target)
        studio.objects.link(ob)
        return ob

    area("Stage_Light_Key", (-4.0, -4.5, 4.6), (0, 0, 0.9), 900.0, "#FFE2C4", 3.5, 3.0)
    area("Stage_Light_Fill", (4.6, -3.2, 2.8), (0, 0, 1.0), 360.0, "#BFD8FF", 4.0, 3.0)
    area("Stage_Light_Rim", (1.5, 4.2, 3.8), (0, 0, 1.1), 700.0, "#9FE6FF", 3.0, 2.0)
    # backdrop sweep for optional studio stills (not exported)
    cam_data = bpy.data.cameras.new("Stage_Cam_Hero")
    cam_data.lens = 52.0
    cam_data.sensor_width = 36.0
    cam = bpy.data.objects.new("Stage_Cam_Hero", cam_data)
    cam.location = HERO_CAM_POS
    aim(cam, HERO_CAM_TARGET)
    studio.objects.link(cam)
    cam2_data = bpy.data.cameras.new("Stage_Cam_Wide")
    cam2_data.lens = 40.0
    cam2_data.sensor_width = 36.0
    cam2 = bpy.data.objects.new("Stage_Cam_Wide", cam2_data)
    cam2.location = Vector((2.6, -8.9, 4.9))
    aim(cam2, (0.25, 0.1, 0.95))
    studio.objects.link(cam2)
    return cam, cam2


def main():
    comp = bpy.data.scenes["Scene_Comp"]
    src = os.path.join(RENDERS, "composite_frame_24.png")
    if not os.path.exists(src):
        raise SystemExit("renders/composite_frame_24.png is missing; run scripts/render_composite.py first")
    os.makedirs(ASSETS, exist_ok=True)
    jpg = os.path.join(ASSETS, "program_frame_24.jpg")
    subprocess.run([MAGICK, src, "-filter", "Lanczos", "-resize", "1280x720!", "-quality", "92", "-strip", jpg], check=True)
    image = bpy.data.images.load(jpg, check_existing=False)
    image.name = "Program_Frame24_JPEG"
    image.pack()
    image.filepath = "//assets/program_frame_24.jpg"

    # idempotent rebuild: drop any previous exhibit scene / datablocks
    old = bpy.data.scenes.get("Scene_Exhibit")
    if old is not None:
        bpy.data.scenes.remove(old)
    for cname in ("Exhibit", "Studio"):
        c = bpy.data.collections.get(cname)
        if c is not None:
            for o in list(c.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(c)

    sc = bpy.data.scenes.new("Scene_Exhibit")
    sc.render.engine = "CYCLES"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1600, 1000, 100
    sc.render.fps, sc.render.fps_base = FPS, 1.0
    sc.frame_start, sc.frame_end = F0, F1
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    sc.display_settings.display_device = "sRGB"
    exhibit = bpy.data.collections.new("Exhibit")
    studio = bpy.data.collections.new("Studio")
    sc.collection.children.link(exhibit)
    sc.collection.children.link(studio)

    mats, cyc_info = build_exhibit(exhibit)
    suz, suz_verts, suz_faces = build_suzanne(exhibit, mats["coral"], sc)
    mon = build_monitor(exhibit, mats, image)
    soft, soft_yaw = build_softbox(exhibit, mats)
    cam, cam2 = build_studio(studio, exhibit)
    sc.camera = cam
    sc.frame_set(24)

    # measured census from the real exhibit objects
    bpy.context.window.scene = sc
    sc.frame_set(24)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    objects, total_tris, total_verts, bounds_min, bounds_max = [], 0, 0, Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in exhibit.all_objects:
        rec = {"name": o.name, "type": o.type, "parent": o.parent.name if o.parent else None}
        if o.type == "MESH":
            ev = o.evaluated_get(deps)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            tris = len(me.loop_triangles)
            rec.update({"tris": tris, "verts": len(me.vertices), "materials": [m.name for m in me.materials if m]})
            total_tris += tris
            total_verts += len(me.vertices)
            for v in me.vertices:
                w = ev.matrix_world @ v.co
                bounds_min = Vector(map(min, bounds_min, w))
                bounds_max = Vector(map(max, bounds_max, w))
            ev.to_mesh_clear()
        objects.append(rec)

    hero_dir_blender = (HERO_CAM_POS - HERO_CAM_TARGET).normalized()
    # Blender Z-up -> glTF Y-up: (x, y, z) -> (x, z, -y)
    hero_dir_gltf = Vector((hero_dir_blender.x, hero_dir_blender.z, -hero_dir_blender.y)).normalized()
    report = {
        "scene": "Scene_Exhibit", "collections": {"Exhibit": len(exhibit.all_objects), "Studio": len(studio.all_objects)},
        "clip_name": CLIP_NAME, "clip_export_frames": [F0, F1], "fps": FPS,
        "suzanne": {"base_mesh": "bpy.ops.mesh.primitive_monkey_add(size=2.0) + Catmull-Clark subsurf level 2 applied",
                    "object": "Ex_Suzanne", "verts": suz_verts, "faces": suz_faces, "scale": SUZANNE_SCALE,
                    "location_blender": [round(v, 4) for v in SUZANNE_POS],
                    "yaw_start_deg": round(SUZANNE_YAW_START / DEG, 3), "yaw_per_frame_deg": 360.0 / NFRAMES},
        "cyclorama": cyc_info, "softbox_rig_yaw_deg": round(soft_yaw, 3),
        "monitor_rig": {"location_blender": list(MONITOR_RIG_LOC), "yaw_deg": round(MONITOR_YAW / DEG, 2),
                        "tilt_deg": round(MONITOR_TILT / DEG, 2), "screen_size_m": [1.76, 0.99],
                        "texture": "assets/program_frame_24.jpg (1280x720 JPEG from renders/composite_frame_24.png)"},
        "objects": objects, "totals": {"objects": len(exhibit.all_objects), "mesh_triangles": total_tris, "mesh_vertices": total_verts},
        "bounds_blender_min": [round(v, 4) for v in bounds_min], "bounds_blender_max": [round(v, 4) for v in bounds_max],
        "hero_cam_blender": {"pos": [round(v, 4) for v in HERO_CAM_POS], "target": [round(v, 4) for v in HERO_CAM_TARGET], "lens_mm": 52.0},
        "hero_direction_gltf": [round(v, 4) for v in hero_dir_gltf],
        "materials": sorted({m for r in objects for m in r.get("materials", [])}),
    }
    with open(os.path.join(ASSETS, "stage_report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    bpy.context.window.scene = comp
    comp.frame_set(24)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
    print("STAGE built:", report["totals"], "bounds", report["bounds_blender_min"], report["bounds_blender_max"])
    print("HERO DIR glTF:", report["hero_direction_gltf"])
    print("CLIP:", CLIP_NAME, "suzanne verts/faces", suz_verts, suz_faces)


if __name__ == "__main__":
    main()
