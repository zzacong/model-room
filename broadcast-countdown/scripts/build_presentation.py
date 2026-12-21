"""Add the 3D presentation (LUMEN TC-12 on-air confidence monitor) to scene.blend.

Run:  Blender -b scene.blend --python scripts/build_presentation.py

Opens the VSE scene, strips any earlier Presentation / Studio collections and
their actions, then procedurally builds:
  * the TC-12 confidence monitor (graphite unibody, titanium bezel with an
    orange inlay, rubber gasket, tally light bar, chin controls and badge,
    rear pack, vents and connectors, hinged stand on a weighted base),
  * 29 emissive screen layers that play the VSE-rendered countdown graphics
    (assets/screens/*.png): 12 one-second plates, 10 RGBA numerals + LAUNCH,
    and 6 fade-to-black frames,
  * one baked 366-key animation (frames 1-361) on those layers: every numeral
    pops 130% -> 100% on the same SINE ease-out curve as the VSE cue, the tally
    lamp flips amber -> gold for LAUNCH and the fade runs frame by frame,
  * the Studio collection: cyclorama, desk, lights and six cameras.
The VSE is left untouched; the file is saved back to scene.blend.
"""
import json
import math
import os
import sys

import bmesh
sys.dont_write_bytecode = True
import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import build_broadcast_countdown as seq  # noqa: E402

ASSETS = os.path.join(ROOT, "assets")
SCREENS = os.path.join(ASSETS, "screens")
FONTS = os.path.join(ASSETS, "fonts")
BLEND_PATH = os.path.join(ROOT, "scene.blend")

SCREEN_W, SCREEN_H = 0.960, 0.540
# Monitor-local depth stack (Blender local coordinates, metres; front = -Y, so glTF local z = -y).
# Every layer is separated by 3 mm from the next visible surface and sits >= 6 mm in front of the
# Body_Shell front face. WebGL depth buffers cannot resolve the sub-millimetre gaps the first export
# used, which showed up as z-fighting blocks; these gaps survive near = 0.003 / far = 1000.
BODY_SHELL_FRONT_Y = -0.0300   # glTF z = +0.0300 (Body_Shell slab front face)
LINER_FRONT_Y = -0.0330        # glTF z = +0.0330, 3.0 mm in front of the shell
LINER_DEPTH = 0.0015
PLATE_Y = -0.0360              # glTF z = +0.0360, 3.0 mm in front of the liner, 6.0 mm in front of the shell
NUMERAL_Y = -0.0390            # glTF z = +0.0390, 3.0 mm in front of the plates
FADE_Y = -0.0420               # glTF z = +0.0420, 3.0 mm in front of the numerals, 6.0 mm in front of the plates
GASKET_FRONT_Y = -0.0435       # glTF z = +0.0435, 1.5 mm in front of the fade plane
GASKET_DEPTH = 0.0235
BEZEL_FRONT_Y = -0.0460        # glTF z = +0.0460
BEZEL_DEPTH = 0.0160
PARK_Y = 0.0100                # glTF z = -0.0100: hidden layers are parked 40 mm inside the opaque body shell
HIDDEN_SCALE = 0.0001
TALLY_Y_FRONT = -0.0355
TALLY_Y_GOLD = -0.0362
TALLY_Z = 0.362
RIG_Z = 0.405
RIG_TILT_DEG = -5.0
CLIP_FRAMES = seq.TOTAL_FRAMES + 1  # 361 keys: frame 361 repeats frame 1 so the 12.0 s clip loops

# glTF-local z of every depth plane (positive = toward the viewer, out of the screen).
LAYER_STACK_Z = {
    "body_shell_front": round(-BODY_SHELL_FRONT_Y, 6),
    "liner_front": round(-LINER_FRONT_Y, 6),
    "plates": round(-PLATE_Y, 6),
    "numerals_title": round(-NUMERAL_Y, 6),
    "fades": round(-FADE_Y, 6),
    "gasket_front": round(-GASKET_FRONT_Y, 6),
    "bezel_front": round(-BEZEL_FRONT_Y, 6),
    "tally_amber_front": round(-TALLY_Y_FRONT, 6),
    "tally_gold_front": round(-TALLY_Y_GOLD, 6),
    "parked_hidden": round(-PARK_Y, 6),
}
LAYER_SEPARATIONS_MM = {
    "shell_to_liner": round((BODY_SHELL_FRONT_Y - LINER_FRONT_Y) * 1000.0, 3),
    "liner_to_plate": round((LINER_FRONT_Y - PLATE_Y) * 1000.0, 3),
    "plate_to_numeral": round((PLATE_Y - NUMERAL_Y) * 1000.0, 3),
    "numeral_to_fade": round((NUMERAL_Y - FADE_Y) * 1000.0, 3),
    "plate_to_fade": round((PLATE_Y - FADE_Y) * 1000.0, 3),
    "shell_to_plate": round((BODY_SHELL_FRONT_Y - PLATE_Y) * 1000.0, 3),
    "fade_to_gasket_front": round((FADE_Y - GASKET_FRONT_Y) * 1000.0, 3),
    "gasket_front_to_bezel_front": round((GASKET_FRONT_Y - BEZEL_FRONT_Y) * 1000.0, 3),
    "plate_to_parking": round((PARK_Y - PLATE_Y) * 1000.0, 3),
}

# --------------------------------------------------------------------------- colours (sRGB hex → linear)
def lin(hex_colour, alpha=1.0):
    value = hex_colour.lstrip("#")
    channels = [int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    converted = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return (*converted, alpha)


def r4(values):
    return [round(float(v), 5) for v in values]


# --------------------------------------------------------------------------- mesh helpers
def rounded_rect_points(width, height, radius, corner_segs=6):
    """CCW list of (x, z) points around a rounded rectangle (seen from the front)."""
    radius = max(1e-5, min(radius, width / 2.0 - 1e-5, height / 2.0 - 1e-5))
    pts = []
    corners = [
        (width / 2.0 - radius, -height / 2.0 + radius, -90.0),
        (width / 2.0 - radius, height / 2.0 - radius, 0.0),
        (-width / 2.0 + radius, height / 2.0 - radius, 90.0),
        (-width / 2.0 + radius, -height / 2.0 + radius, 180.0),
    ]
    for cx, cz, start in corners:
        for step in range(corner_segs + 1):
            angle = math.radians(start + 90.0 * step / corner_segs)
            pts.append((cx + radius * math.cos(angle), cz + radius * math.sin(angle)))
    return pts


def link_object(name, mesh, collection, material=None, location=(0, 0, 0), rotation=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    if material is not None:
        mesh.materials.append(material)
    if parent is not None:
        obj.parent = parent
    return obj


def finish_mesh(mesh, sharp_angle_deg=38.0, smooth=True):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    for face in bm.faces:
        face.smooth = smooth
    if sharp_angle_deg is not None and smooth:
        limit = math.radians(sharp_angle_deg)
        for edge in bm.edges:
            if len(edge.link_faces) == 2 and edge.calc_face_angle(0.0) > limit:
                edge.smooth = False
    bm.to_mesh(mesh)
    bm.free()
    mesh.validate()
    mesh.update()


def make_slab_mesh(name, width, height, depth, radius, bevel=0.002, bevel_segs=3, corner_segs=6):
    """Rounded-rectangle slab in XZ, front face at y=0, extruded to y=+depth, with rounded rims."""
    bevel = min(bevel, depth / 2.0 - 1e-5, radius / 2.0 - 1e-5)
    rings = []
    for step in range(bevel_segs + 1):
        phi = math.radians(90.0 * step / bevel_segs)
        rings.append((bevel * (1.0 - math.cos(phi)), bevel * (1.0 - math.sin(phi))))
    for step in range(bevel_segs + 1):
        psi = math.radians(90.0 * step / bevel_segs)
        rings.append((depth - bevel + bevel * math.sin(psi), bevel * (1.0 - math.cos(psi))))
    verts, faces = [], []
    n = None
    for y, inset in rings:
        pts = rounded_rect_points(width - 2.0 * inset, height - 2.0 * inset, radius - inset, corner_segs)
        n = len(pts)
        verts.extend((x, y, z) for x, z in pts)
    ring_count = len(rings)
    faces.append(list(range(n)))  # front cap
    last = (ring_count - 1) * n
    faces.append([last + i for i in reversed(range(n))])  # back cap
    for r in range(ring_count - 1):
        a, b = r * n, (r + 1) * n
        for i in range(n):
            j = (i + 1) % n
            faces.append([a + i, b + i, b + j, a + j])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=42.0 if bevel_segs > 0 else None)
    return mesh


def make_frame_mesh(name, out_w, out_h, out_r, in_w, in_h, in_r, depth, bevel=0.002, bevel_segs=2, corner_segs=8):
    """Rounded-rectangle ring: front face at y=0, extruded to y=+depth, opening in the middle."""
    def boundary(w, h, r, y, segs=corner_segs):
        return [(x, y, z) for x, z in rounded_rect_points(w, h, r, segs)]

    b = bevel
    outer_rings = [
        boundary(out_w - 2 * b, out_h - 2 * b, out_r - b, 0.0),
        boundary(out_w, out_h, out_r, b),
        boundary(out_w, out_h, out_r, depth - b),
        boundary(out_w - 2 * b, out_h - 2 * b, out_r - b, depth),
    ]
    inner_rings = [
        boundary(in_w + 2 * b, in_h + 2 * b, in_r + b, 0.0),
        boundary(in_w, in_h, in_r, b),
        boundary(in_w, in_h, in_r, depth - b),
        boundary(in_w + 2 * b, in_h + 2 * b, in_r + b, depth),
    ]
    verts, faces = [], []
    n = len(outer_rings[0])
    for ring in outer_rings + inner_rings:
        verts.extend(ring)
    O = [k * n for k in range(4)]
    I = [(4 + k) * n for k in range(4)]
    for i in range(n):
        j = (i + 1) % n
        faces.append([I[0] + i, O[0] + i, O[0] + j, I[0] + j])              # front face
        for k in range(3):
            faces.append([O[k] + i, O[k] + j, O[k + 1] + j, O[k + 1] + i])  # outer wall
            faces.append([I[k] + j, I[k] + i, I[k + 1] + i, I[k + 1] + j])  # inner wall
        faces.append([O[3] + j, O[3] + i, I[3] + i, I[3] + j])              # back face
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=42.0)
    return mesh


def make_quad_mesh(name, width, height, facing="-Y"):
    """Textured screen quad in XZ with UVs laid out for top-down images."""
    verts = [(-width / 2, 0.0, -height / 2), (width / 2, 0.0, -height / 2), (width / 2, 0.0, height / 2), (-width / 2, 0.0, height / 2)]
    faces = [[0, 1, 2, 3]]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new(name="UVMap")
    coords = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for loop_index, coord in zip(range(4), coords):
        uv.data[loop_index].uv = coord
    mesh.update()
    return mesh


def make_cylinder_mesh(name, radius, depth, segments=32, axis="Y", cap_chamfer=0.0):
    """Cylinder whose base sits at 0 and extends along +axis or centred on X for axis='X'."""
    verts, faces = [], []
    rings = [(0.0, radius)]
    if cap_chamfer > 0:
        rings = [(0.0, radius - cap_chamfer), (cap_chamfer, radius), (depth - cap_chamfer, radius), (depth, radius - cap_chamfer)]
    else:
        rings = [(0.0, radius), (depth, radius)]
    for d, r in rings:
        for s in range(segments):
            a = 2.0 * math.pi * s / segments
            if axis == "Y":
                verts.append((r * math.cos(a), d, r * math.sin(a)))
            elif axis == "Z":
                verts.append((r * math.cos(a), r * math.sin(a), d))
            else:
                verts.append((d, r * math.cos(a), r * math.sin(a)))
    for k in range(len(rings) - 1):
        a0, b0 = k * segments, (k + 1) * segments
        for s in range(segments):
            t = (s + 1) % segments
            faces.append([a0 + s, a0 + t, b0 + t, b0 + s])
    faces.append(list(reversed(range(segments))))
    last = (len(rings) - 1) * segments
    faces.append([last + s for s in range(segments)])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=42.0)
    return mesh


def make_knob_mesh(name, radius=0.0145, depth=0.0135, teeth=44, segments_per_tooth=3):
    """Knurled rotary knob extruded along +Y (back at y=0, front cap at y=depth)."""
    total = teeth * segments_per_tooth
    profile = [
        (0.0, radius * 0.86, 0.0),
        (0.0, radius * 0.98, 0.0),
        (0.0015, radius, 0.0),
        (0.0035, radius, 0.0),
        (0.0042, radius * 0.985, 1.0),
        (depth - 0.0028, radius * 0.985, 1.0),
        (depth - 0.0016, radius * 0.93, 0.0),
        (depth, radius * 0.80, 0.0),
    ]
    verts, faces = [], []
    for y, r, knurl in profile:
        for s in range(total):
            a = 2.0 * math.pi * s / total
            tooth = 0.5 + 0.5 * math.cos(2.0 * math.pi * s / segments_per_tooth)
            rr = r * (1.0 - 0.055 * knurl * tooth)
            verts.append((rr * math.cos(a), y, rr * math.sin(a)))
    for k in range(len(profile) - 1):
        a0, b0 = k * total, (k + 1) * total
        for s in range(total):
            t = (s + 1) % total
            faces.append([a0 + s, a0 + t, b0 + t, b0 + s])
    faces.append(list(reversed(range(total))))
    last = (len(profile) - 1) * total
    faces.append([last + s for s in range(total)])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=50.0)
    return mesh


def make_loft_mesh(name, sections, corner_segs=4, cap=True):
    """Loft rounded-rectangle sections: each = (center Vector, u axis, v axis, width, thickness, radius)."""
    verts, faces = [], []
    n = None
    for center, u_axis, v_axis, width, thickness, radius in sections:
        pts = rounded_rect_points(width, thickness, radius, corner_segs)
        n = len(pts)
        for a, b in pts:
            verts.append(tuple(center + u_axis * a + v_axis * b))
    for k in range(len(sections) - 1):
        a0, b0 = k * n, (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            faces.append([a0 + i, a0 + j, b0 + j, b0 + i])
    if cap:
        faces.append(list(reversed(range(n))))
        last = (len(sections) - 1) * n
        faces.append([last + i for i in range(n)])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=50.0)
    return mesh


def make_text_mesh(name, body, font, size, extrude=0.0005, bevel=0.0001, align="LEFT", spacing=1.0):
    curve = bpy.data.curves.new(name + "_curve", type="FONT")
    curve.body = body
    curve.font = font
    curve.size = size
    curve.extrude = extrude
    curve.bevel_depth = bevel
    curve.bevel_resolution = 1
    curve.resolution_u = 6
    curve.align_x = align
    curve.space_character = spacing
    holder = bpy.data.objects.new(name + "_holder", curve)
    bpy.context.scene.collection.objects.link(holder)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(holder.evaluated_get(depsgraph))
    mesh.name = name
    bpy.data.objects.remove(holder)
    bpy.data.curves.remove(curve)
    return mesh


# --------------------------------------------------------------------------- materials
def principled(name, hex_colour, metallic=0.0, roughness=0.4, coat=0.0, coat_roughness=0.1,
               emission_hex=None, emission_strength=0.0, specular=0.5):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        mat.use_backface_culling = True
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True  # closed shells and front-facing quads: exports doubleSided=false
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = lin(hex_colour)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if emission_hex is not None:
        bsdf.inputs["Emission Color"].default_value = lin(emission_hex)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    mat.diffuse_color = lin(hex_colour)
    return mat


def screen_material(name, image, alpha=False, strength=1.0):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        bpy.data.materials.remove(mat)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True  # quad's front normal is -Y (glTF +Z); parked layers cannot show from behind
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.35
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Emission Strength"].default_value = strength
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Linear"
    tex.extension = "CLIP"
    tex.location = (-380, 180)
    links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    if alpha:
        links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        try:
            mat.blend_method = "BLEND"
        except Exception:
            pass
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    mat.diffuse_color = (0.02, 0.03, 0.05, 1.0)
    return mat


def load_screen_image(filename):
    path = os.path.join(SCREENS, filename)
    if not os.path.exists(path):
        raise SystemExit(f"missing screen layer {path}; run scripts/render_sequence.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.name = "screen_" + os.path.splitext(filename)[0]
    image.colorspace_settings.name = "sRGB"
    image.alpha_mode = "STRAIGHT"
    image.filepath = "//assets/screens/" + filename
    try:
        image.pack()
    except Exception as exc:  # pragma: no cover
        print("image pack note:", exc)
    return image


# --------------------------------------------------------------------------- cleanup
def clear_previous():
    scene = bpy.context.scene
    for coll_name in ("Presentation", "Studio"):
        coll = bpy.data.collections.get(coll_name)
        if coll is not None:
            for obj in list(coll.all_objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(coll)
    for datablocks in (bpy.data.meshes, bpy.data.curves, bpy.data.cameras, bpy.data.lights):
        for block in list(datablocks):
            if block.users == 0:
                datablocks.remove(block)
    for action in list(bpy.data.actions):
        if action.name.startswith("Screen_") or action.name.startswith("Tally_"):
            bpy.data.actions.remove(action)
    for mat in list(bpy.data.materials):
        if mat.name.startswith(("Monitor_", "Chin_", "Tally_", "Screen_", "Stand_", "Studio_", "Accent_", "Rubber_", "Steel_", "Trim_")):
            if mat.users == 0:
                bpy.data.materials.remove(mat)


# --------------------------------------------------------------------------- monitor
def build_monitor(collection, fonts):
    m_graphite = principled("Monitor_Graphite", "#1B1F25", metallic=0.78, roughness=0.36)
    m_titanium = principled("Monitor_Titanium", "#343A43", metallic=0.82, roughness=0.30, coat=0.18, coat_roughness=0.22)
    m_accent = principled("Accent_Orange", "#FF6B1A", metallic=0.55, roughness=0.28, coat=0.25, coat_roughness=0.15)
    m_rubber = principled("Rubber_Black", "#07080A", metallic=0.0, roughness=0.82)
    m_trim = principled("Trim_Dark", "#111419", metallic=0.45, roughness=0.40)
    m_steel = principled("Steel_Brushed", "#B9BEC6", metallic=1.0, roughness=0.26)
    m_steel_dark = principled("Steel_Dark", "#545A64", metallic=1.0, roughness=0.34)
    m_amber = principled("Tally_Amber", "#FF5A10", metallic=0.0, roughness=0.22, emission_hex="#FF6A1A", emission_strength=1.0)
    m_gold = principled("Tally_Gold", "#FFC65A", metallic=0.0, roughness=0.22, emission_hex="#FFD27A", emission_strength=1.0)
    m_led = principled("Chin_Led", "#FF8A3D", metallic=0.0, roughness=0.25, emission_hex="#FF7A1F", emission_strength=1.0)
    m_badge = principled("Badge_Aluminium", "#D9DDE3", metallic=0.30, roughness=0.36)

    rig = bpy.data.objects.new("Monitor_Rig", None)
    rig.empty_display_type = "PLAIN_AXES"
    rig.empty_display_size = 0.12
    collection.objects.link(rig)
    rig.location = (0.0, 0.0, RIG_Z)
    rig.rotation_euler = (math.radians(RIG_TILT_DEG), 0.0, 0.0)
    rig["device"] = "LUMEN TC-12 on-air confidence monitor"

    def part(name, mesh, material, location, parent=rig, rotation=(0, 0, 0)):
        return link_object(name, mesh, collection, material, location=location, rotation=rotation, parent=parent)

    # ------------------------------------------------------------------ chassis slabs (local: screen centre at origin, front = -Y)
    part("Body_Shell", make_slab_mesh("Body_Shell", 1.124, 0.674, 0.058, 0.030, bevel=0.006, bevel_segs=4, corner_segs=8),
         m_graphite, (0.0, BODY_SHELL_FRONT_Y, 0.0))
    part("Body_RearPack", make_slab_mesh("Body_RearPack", 0.560, 0.360, 0.026, 0.032, bevel=0.006, bevel_segs=3, corner_segs=8),
         m_graphite, (0.0, 0.026, 0.040))
    part("Bezel_Frame", make_frame_mesh("Bezel_Frame", 1.160, 0.710, 0.030, 0.978, 0.558, 0.010, BEZEL_DEPTH, bevel=0.0028, bevel_segs=3, corner_segs=10),
         m_titanium, (0.0, BEZEL_FRONT_Y, 0.0))
    part("Bezel_Accent", make_frame_mesh("Bezel_Accent", 0.994, 0.574, 0.014, 0.984, 0.564, 0.011, 0.0012, bevel=0.0004, bevel_segs=2, corner_segs=10),
         m_accent, (0.0, BEZEL_FRONT_Y - 0.0006, 0.0))
    part("Bezel_Gasket", make_frame_mesh("Bezel_Gasket", 0.9772, 0.5572, 0.010, 0.962, 0.542, 0.006, GASKET_DEPTH, bevel=0.0012, bevel_segs=2, corner_segs=8),
         m_rubber, (0.0, GASKET_FRONT_Y, 0.0))
    part("Screen_Liner", make_slab_mesh("Screen_Liner", 0.992, 0.570, LINER_DEPTH, 0.008, bevel=0.0005, bevel_segs=2, corner_segs=6),
         m_rubber, (0.0, LINER_FRONT_Y, 0.0))

    # ------------------------------------------------------------------ tally light bar
    part("Tally_Foot", make_slab_mesh("Tally_Foot", 0.300, 0.014, 0.030, 0.006, bevel=0.002, bevel_segs=2, corner_segs=5),
         m_titanium, (0.0, -0.012, 0.344))
    part("Tally_Housing", make_slab_mesh("Tally_Housing", 0.520, 0.036, 0.046, 0.014, bevel=0.005, bevel_segs=4, corner_segs=8),
         m_graphite, (0.0, -0.034, TALLY_Z))
    part("Tally_Cap_L", make_slab_mesh("Tally_Cap_L", 0.018, 0.030, 0.042, 0.008, bevel=0.003, bevel_segs=3, corner_segs=6),
         m_accent, (-0.258, -0.0335, TALLY_Z))
    part("Tally_Cap_R", make_slab_mesh("Tally_Cap_R", 0.018, 0.030, 0.042, 0.008, bevel=0.003, bevel_segs=3, corner_segs=6),
         m_accent, (0.258, -0.0335, TALLY_Z))
    lens_mesh_a = make_slab_mesh("Tally_Lens_Amber", 0.470, 0.013, 0.006, 0.0055, bevel=0.0022, bevel_segs=3, corner_segs=5)
    lens_amber = part("Tally_Lens_Amber", lens_mesh_a, m_amber, (0.0, TALLY_Y_FRONT, TALLY_Z))
    lens_mesh_g = make_slab_mesh("Tally_Lens_Gold", 0.470, 0.013, 0.006, 0.0055, bevel=0.0022, bevel_segs=3, corner_segs=5)
    lens_gold = part("Tally_Lens_Gold", lens_mesh_g, m_gold, (0.0, TALLY_Y_GOLD, TALLY_Z))

    # ------------------------------------------------------------------ top vents behind the tally bar
    vent_mesh = make_slab_mesh("Top_Vent", 0.018, 0.0045, 0.0012, 0.002, bevel=0.0004, bevel_segs=1, corner_segs=4)
    for k in range(13):
        x = -0.216 + k * 0.036
        part(f"Top_Vent_{k + 1:02d}", vent_mesh, m_rubber, (x, 0.0225, 0.3365), rotation=(math.radians(90.0), 0.0, 0.0))

    # ------------------------------------------------------------------ chin: speaker slots, badge, buttons, knob, LED
    speaker_mesh = make_slab_mesh("Chin_Speaker", 0.0018, 0.015, 0.0010, 0.0008, bevel=0.0003, bevel_segs=1, corner_segs=3)
    CHIN_Z = -0.3165
    for k in range(5):
        part(f"Chin_Speaker_{k + 1:02d}", speaker_mesh, m_rubber, (-0.558 + k * 0.0038, -0.0460, CHIN_Z))

    badge = make_text_mesh("Badge_Brand", "LUMEN", fonts["display"], 0.0182, extrude=0.0006, bevel=0.00010, align="LEFT", spacing=1.09)
    part("Badge_Brand", badge, m_badge, (-0.512, -0.0460, CHIN_Z - 0.0050), rotation=(math.radians(90.0), 0.0, 0.0))
    badge_model = make_text_mesh("Badge_Model", "TC-12", fonts["mono_semibold"], 0.0102, extrude=0.0005, bevel=0.00008, align="LEFT", spacing=1.04)
    part("Badge_Model", badge_model, m_badge, (-0.435, -0.0460, CHIN_Z - 0.0037), rotation=(math.radians(90.0), 0.0, 0.0))
    part("Badge_Pip", make_slab_mesh("Badge_Pip", 0.0065, 0.0065, 0.0012, 0.0012, bevel=0.0004, bevel_segs=1, corner_segs=3),
         m_accent, (-0.5225, -0.0460, CHIN_Z + 0.0017))

    button_mesh = make_slab_mesh("Chin_Button", 0.026, 0.0105, 0.0048, 0.0042, bevel=0.0016, bevel_segs=3, corner_segs=5)
    part("Chin_Button_Power", button_mesh.copy(), m_accent, (0.336, -0.0460, CHIN_Z))
    for k, label in enumerate(("Input", "Menu", "Dim")):
        part(f"Chin_Button_{label}", button_mesh.copy(), m_trim, (0.372 + k * 0.034, -0.0460, CHIN_Z))

    part("Chin_Led", make_cylinder_mesh("Chin_Led", 0.0024, 0.0016, segments=20, axis="Y", cap_chamfer=0.0004),
         m_led, (0.296, -0.0460, CHIN_Z))
    part("Chin_Knob", make_knob_mesh("Chin_Knob", radius=0.0148, depth=0.0138, teeth=46, segments_per_tooth=3),
         m_steel_dark, (0.506, -0.0460, CHIN_Z))
    part("Chin_KnobInlay", make_slab_mesh("Chin_KnobInlay", 0.0016, 0.0105, 0.0008, 0.0006, bevel=0.0002, bevel_segs=1, corner_segs=3),
         m_accent, (0.506, -0.0598, CHIN_Z + 0.0052))

    # ------------------------------------------------------------------ rear: vents, VESA plate, screws, connector bay
    rear_vent_mesh = make_slab_mesh("Rear_Vent", 0.300, 0.0036, 0.0010, 0.0015, bevel=0.0003, bevel_segs=1, corner_segs=3)
    for k in range(8):
        part(f"Rear_Vent_{k + 1:02d}", rear_vent_mesh, m_rubber, (0.0, 0.0515, 0.142 + k * 0.0092))
    part("Rear_VesaPlate", make_slab_mesh("Rear_VesaPlate", 0.132, 0.132, 0.005, 0.014, bevel=0.0015, bevel_segs=2, corner_segs=6),
         m_steel_dark, (0.0, 0.0510, 0.040))
    screw_mesh = make_cylinder_mesh("Rear_Screw", 0.0052, 0.0032, segments=6, axis="Y", cap_chamfer=0.0007)
    for sx, sz in ((-0.045, -0.005), (0.045, -0.005), (0.045, 0.085), (-0.045, 0.085)):
        part(f"Rear_Screw_{len([o for o in collection.objects if o.name.startswith('Rear_Screw_')]) + 1:02d}", screw_mesh, m_steel, (sx, 0.0540, sz))
    part("Rear_LabelPlate", make_slab_mesh("Rear_LabelPlate", 0.150, 0.052, 0.0016, 0.006, bevel=0.0005, bevel_segs=1, corner_segs=5),
         m_trim, (-0.170, 0.0512, 0.140))
    rear_badge = make_text_mesh("Rear_Badge", "LUMEN  TC-12", fonts["mono_semibold"], 0.0105, extrude=0.0004, bevel=0.00006, align="CENTER", spacing=1.05)
    part("Rear_Badge", rear_badge, m_badge, (-0.170, 0.0528, 0.1385), rotation=(math.radians(90.0), 0.0, math.radians(180.0)))
    part("Rear_ConnectorPlate", make_slab_mesh("Rear_ConnectorPlate", 0.250, 0.062, 0.004, 0.010, bevel=0.001, bevel_segs=2, corner_segs=5),
         m_trim, (0.0, 0.0505, -0.100))
    part("Rear_PowerInlet", make_slab_mesh("Rear_PowerInlet", 0.050, 0.024, 0.003, 0.004, bevel=0.0006, bevel_segs=1, corner_segs=4),
         m_rubber, (-0.070, 0.0530, -0.100))
    for k in range(3):
        part(f"Rear_Coax_{k + 1:02d}", make_cylinder_mesh(f"Rear_Coax_{k + 1:02d}", 0.0080, 0.0075, segments=20, axis="Y", cap_chamfer=0.0010),
             m_steel, (0.015 + k * 0.030, 0.0525, -0.100))
    part("Rear_SDI_Plate", make_slab_mesh("Rear_SDI_Plate", 0.036, 0.020, 0.003, 0.004, bevel=0.0006, bevel_segs=1, corner_segs=4),
         m_rubber, (0.100, 0.0530, -0.100))

    # ------------------------------------------------------------------ emissive screen layers
    quad_plate = make_quad_mesh("Screen_Quad_Plate", SCREEN_W, SCREEN_H)
    quad_hero = make_quad_mesh("Screen_Quad_Hero", SCREEN_W, SCREEN_H)
    plate_objs, num_objs, fade_objs, title_obj = [], [], [], None

    for index in range(12):
        image = load_screen_image(f"plate_{index:02d}.png")
        mat = screen_material(f"Screen_Plate_{index:02d}", image, alpha=False, strength=1.0)
        obj = link_object(f"Screen_Plate_{index:02d}", quad_plate.copy(), collection, mat, location=(0.0, PLATE_Y, 0.0), parent=rig)
        obj["layer_kind"] = "plate"
        obj["layer_z_gltf"] = round(-PLATE_Y, 6)
        obj["visible_from"] = seq.number_start(index)
        obj["visible_to"] = seq.number_start(index) + seq.NUMBER_FRAMES - 1
        obj["texture"] = f"assets/screens/plate_{index:02d}.png"
        plate_objs.append(obj)

    for index in range(seq.COUNTDOWN_FIRST):
        text = seq.number_text(index)
        image = load_screen_image(f"num_{text}.png")
        mat = screen_material(f"Screen_Num_{int(text):02d}", image, alpha=True, strength=1.0)
        obj = link_object(f"Screen_Num_{int(text):02d}", quad_hero.copy(), collection, mat, location=(0.0, NUMERAL_Y, 0.0), parent=rig)
        obj["layer_kind"] = "number"
        obj["layer_z_gltf"] = round(-NUMERAL_Y, 6)
        obj["text"] = text
        obj["visible_from"] = seq.number_start(index)
        obj["visible_to"] = seq.number_start(index) + seq.NUMBER_FRAMES - 1
        obj["pop_key_start"] = seq.number_start(index)
        obj["pop_key_end"] = seq.number_start(index) + seq.POP_FRAMES - 1
        obj["texture"] = f"assets/screens/num_{text}.png"
        num_objs.append(obj)

    image = load_screen_image("title_launch.png")
    mat = screen_material("Screen_Title_Launch", image, alpha=True, strength=1.0)
    title_obj = link_object("Screen_Title_Launch", quad_hero.copy(), collection, mat, location=(0.0, NUMERAL_Y, 0.0), parent=rig)
    title_obj["layer_kind"] = "title"
    title_obj["layer_z_gltf"] = round(-NUMERAL_Y, 6)
    title_obj["text"] = seq.TITLE_TEXT
    title_obj["visible_from"] = seq.TITLE_START
    title_obj["visible_to"] = seq.FADE_START - 1
    title_obj["texture"] = "assets/screens/title_launch.png"

    for k in range(seq.FADE_FRAMES):
        frame = seq.FADE_START + k
        image = load_screen_image(f"fade_{frame}.png")
        mat = screen_material(f"Screen_Fade_{frame}", image, alpha=False, strength=1.0)
        obj = link_object(f"Screen_Fade_{frame}", quad_plate.copy(), collection, mat, location=(0.0, FADE_Y, 0.0), parent=rig)
        obj["layer_kind"] = "fade"
        obj["layer_z_gltf"] = round(-FADE_Y, 6)
        obj["visible_from"] = frame
        obj["visible_to"] = frame
        obj["texture"] = f"assets/screens/fade_{frame}.png"
        fade_objs.append(obj)

    return {
        "rig": rig, "plates": plate_objs, "numbers": num_objs, "title": title_obj, "fades": fade_objs,
        "lens_amber": lens_amber, "lens_gold": lens_gold, "materials": [m_graphite, m_titanium, m_accent, m_rubber, m_trim, m_steel, m_steel_dark, m_amber, m_gold, m_led],
    }


# --------------------------------------------------------------------------- stand (world coordinates)
def build_stand(collection):
    m_graphite = bpy.data.materials["Monitor_Graphite"]
    m_titanium = bpy.data.materials["Monitor_Titanium"]
    m_accent = bpy.data.materials["Accent_Orange"]
    m_rubber = bpy.data.materials["Rubber_Black"]
    m_steel = bpy.data.materials["Steel_Brushed"]
    m_steel_dark = bpy.data.materials["Steel_Dark"]
    m_trim = bpy.data.materials["Trim_Dark"]

    BASE_TOP = 0.018
    BASE_BOTTOM = 0.004
    BASE_CENTRE_Y = 0.060
    base_mesh = make_slab_mesh("Stand_Base", 0.560, 0.320, BASE_TOP - BASE_BOTTOM, 0.060, bevel=0.004, bevel_segs=4, corner_segs=10)
    link_object("Stand_Base", base_mesh, collection, m_graphite, location=(0.0, BASE_CENTRE_Y, BASE_BOTTOM), rotation=(math.radians(90.0), 0.0, 0.0))
    inlay_mesh = make_slab_mesh("Stand_BaseInlay", 0.120, 0.0026, 0.0009, 0.0012, bevel=0.0003, bevel_segs=1, corner_segs=3)
    link_object("Stand_BaseInlay", inlay_mesh, collection, m_accent, location=(0.0, BASE_CENTRE_Y - 0.160 + 0.020, BASE_TOP + 0.0001), rotation=(math.radians(90.0), 0.0, 0.0))
    foot_mesh = make_cylinder_mesh("Stand_Foot", 0.020, 0.004, segments=28, axis="Z", cap_chamfer=0.001)
    for fx, fy in ((-0.205, -0.045), (0.205, -0.045), (0.205, 0.165), (-0.205, 0.165)):
        link_object(f"Stand_Foot_{len([o for o in collection.objects if o.name.startswith('Stand_Foot_')]) + 1:02d}", foot_mesh, collection, m_rubber, location=(fx, fy, 0.0))

    # Neck: cubic Bezier in the YZ plane from the base to the hinge barrel.
    P0, P1, P2, P3 = Vector((0.105, BASE_TOP)), Vector((0.130, 0.150)), Vector((0.108, 0.300)), Vector((0.062, 0.436))
    sections = []
    steps = 16
    for k in range(steps + 1):
        t = k / steps
        p = (1 - t) ** 3 * P0 + 3 * (1 - t) ** 2 * t * P1 + 3 * (1 - t) * t * t * P2 + t ** 3 * P3
        tangent = (3 * (1 - t) ** 2 * (P1 - P0) + 6 * (1 - t) * t * (P2 - P1) + 3 * t * t * (P3 - P2)).normalized()
        u_axis = Vector((1.0, 0.0, 0.0))
        v_axis = Vector((0.0, -tangent[1], tangent[0])).normalized()
        width = 0.250 * (1 - t) + 0.132 * t + 0.018 * math.sin(math.pi * t)
        thickness = 0.040 * (1 - t) + 0.026 * t
        centre = Vector((0.0, p[0], p[1]))
        sections.append((centre, u_axis, v_axis, width, thickness, min(0.012, thickness / 2.0 - 0.001)))
    neck_mesh = make_loft_mesh("Stand_Neck", sections, corner_segs=4)
    link_object("Stand_Neck", neck_mesh, collection, m_graphite)

    # Hinge barrel along X centred on (0, 0.060, 0.440); the free cylinder is built along Z.
    barrel = make_knob_free_cylinder("Stand_Hinge", radius=0.034, length=0.170, segments=48)
    link_object("Stand_Hinge", barrel, collection, m_steel, location=(0.0, 0.060, 0.440), rotation=(0.0, math.radians(90.0), 0.0))
    cap = make_knob_free_cylinder("Stand_HingeCap", radius=0.0365, length=0.014, segments=48, chamfer=0.0025)
    link_object("Stand_HingeCap_L", cap, collection, m_trim, location=(-0.092, 0.060, 0.440), rotation=(0.0, math.radians(90.0), 0.0))
    link_object("Stand_HingeCap_R", cap, collection, m_trim, location=(0.092, 0.060, 0.440), rotation=(0.0, math.radians(90.0), 0.0))
    collar = make_slab_mesh("Stand_Collar", 0.190, 0.052, 0.012, 0.024, bevel=0.003, bevel_segs=3, corner_segs=8)
    link_object("Stand_Collar", collar, collection, m_titanium, location=(0.0, 0.130, BASE_TOP - 0.001), rotation=(math.radians(90.0), 0.0, 0.0))


def make_knob_free_cylinder(name, radius, length, segments=48, chamfer=0.002):
    """Cylinder centred on the origin along Z with chamfered end rims."""
    verts, faces = [], []
    half = length / 2.0
    rings = [(-half, radius - chamfer), (-half + chamfer, radius), (half - chamfer, radius), (half, radius - chamfer)]
    for z, r in rings:
        for s in range(segments):
            a = 2.0 * math.pi * s / segments
            verts.append((r * math.cos(a), r * math.sin(a), z))
    for k in range(len(rings) - 1):
        a0, b0 = k * segments, (k + 1) * segments
        for s in range(segments):
            t = (s + 1) % segments
            faces.append([a0 + s, a0 + t, b0 + t, b0 + s])
    faces.append(list(reversed(range(segments))))
    last = (len(rings) - 1) * segments
    faces.append([last + s for s in range(segments)])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=42.0)
    return mesh


# --------------------------------------------------------------------------- animation
def pop_scale(offset):
    """Matches Blender's SINE / EASE_OUT between 130% (offset 0) and 100% (offset 5)."""
    if offset <= 0:
        return seq.POP_SCALE_FROM
    if offset >= seq.POP_FRAMES - 1:
        return seq.POP_SCALE_TO
    t = offset / (seq.POP_FRAMES - 1)
    return seq.POP_SCALE_FROM - (seq.POP_SCALE_FROM - seq.POP_SCALE_TO) * math.sin(0.5 * math.pi * t)


def key_visibility(obj, visible, scale_fn=None, active_y=0.0):
    """Bake visibility per frame.

    A visible layer sits at its depth plane `active_y` with its normal scale. A hidden layer is
    both collapsed (HIDDEN_SCALE on X/Z) and parked at PARK_Y, 40 mm inside the opaque body shell
    behind the screen, so inactive layers never share a plane with visible ones. Keys are baked on
    every frame 1..361 and written as CONSTANT (exported as glTF STEP), so a layer is never
    interpolated through an in-between state between two 30 fps frames while the clip plays back
    on a 60 Hz or 120 Hz display.
    """
    base_x, _, base_z = obj.location  # tally lenses keep their height (0.362 m); screen quads are at z=0
    for frame in range(1, CLIP_FRAMES + 1):
        if visible(frame):
            s = scale_fn(frame) if scale_fn is not None else 1.0
            y = active_y
        else:
            s = HIDDEN_SCALE
            y = PARK_Y
        obj.location = (base_x, y, base_z)
        obj.scale = (s, 1.0, s)
        obj.keyframe_insert("location", index=1, frame=frame)
        obj.keyframe_insert("scale", frame=frame)
    obj.location = (base_x, PARK_Y, base_z)
    obj.scale = (HIDDEN_SCALE, 1.0, HIDDEN_SCALE)


def constantise_actions(objs):
    for obj in objs:
        action = obj.animation_data.action if obj.animation_data else None
        if action is None:
            continue
        for layer in action.layers:
            for strip in layer.strips:
                for slot in action.slots:
                    bag = strip.channelbag(slot)
                    if bag is None:
                        continue
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:
                            point.interpolation = "CONSTANT"
                            point.easing = "AUTO"
                        curve.update()


def build_animation(presentation):
    plates, numbers, title, fades = presentation["plates"], presentation["numbers"], presentation["title"], presentation["fades"]
    lens_amber, lens_gold = presentation["lens_amber"], presentation["lens_gold"]
    animated = []

    for index, obj in enumerate(plates):
        start = seq.number_start(index)
        end = start + seq.NUMBER_FRAMES - 1
        key_visibility(obj, lambda f, a=start, b=end: a <= f <= b or f == CLIP_FRAMES and a == seq.FRAME_START, active_y=PLATE_Y)
        animated.append(obj)

    for index in range(seq.COUNTDOWN_FIRST):
        obj = numbers[index]
        start = seq.number_start(index)
        end = start + seq.NUMBER_FRAMES - 1
        def visible(f, a=start, b=end, i=index):
            if a <= f <= b:
                return True
            return f == CLIP_FRAMES and i == 0
        key_visibility(obj, visible, scale_fn=lambda f, a=start: pop_scale(0 if f == CLIP_FRAMES else f - a), active_y=NUMERAL_Y)
        animated.append(obj)

    key_visibility(title, lambda f: seq.TITLE_START <= f <= seq.FADE_START - 1, active_y=NUMERAL_Y)
    animated.append(title)
    for obj in fades:
        frame = int(obj["visible_from"])
        key_visibility(obj, lambda f, k=frame: f == k, active_y=FADE_Y)
        animated.append(obj)

    key_visibility(lens_amber, lambda f: f <= seq.TITLE_START - 1 or f == CLIP_FRAMES, active_y=TALLY_Y_FRONT)
    key_visibility(lens_gold, lambda f: seq.TITLE_START <= f <= seq.TOTAL_FRAMES, active_y=TALLY_Y_GOLD)
    animated.extend([lens_amber, lens_gold])

    constantise_actions(animated)
    for obj in animated:
        if obj.animation_data and obj.animation_data.action:
            obj.animation_data.action.name = obj.name + "_Cue"
    return animated


# --------------------------------------------------------------------------- studio
def aim_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def build_studio(collection):
    scene = bpy.context.scene
    # Cyclorama: flat floor sweeping up into a seamless backdrop behind the monitor.
    width = 9.0
    profile = [(-4.5, 0.0), (-2.0, 0.0), (0.0, 0.0), (0.85, 0.0)]
    radius, centre_y, centre_z = 0.85, 0.85, 0.85
    for k in range(1, 15):
        a = math.radians(-90.0 + 90.0 * k / 14.0)
        profile.append((centre_y + radius * math.cos(a), centre_z + radius * math.sin(a)))
    profile.extend([(1.70, 2.0), (1.70, 4.5)])
    verts, faces = [], []
    for y, z in profile:
        verts.append((-width / 2, y, z))
        verts.append((width / 2, y, z))
    for k in range(len(profile) - 1):
        a = k * 2
        faces.append([a, a + 1, a + 3, a + 2])
    mesh = bpy.data.meshes.new("Studio_Cyclorama")
    mesh.from_pydata(verts, [], faces)
    finish_mesh(mesh, sharp_angle_deg=None)
    m_cyc = principled("Studio_Cyclorama", "#080C14", metallic=0.0, roughness=0.30, coat=0.14, coat_roughness=0.26)
    cyc = link_object("Studio_Cyclorama", mesh, collection, m_cyc)

    def area(name, loc, target, size, power, colour, shape="RECTANGLE", size_y=None, spread=None):  # spread in degrees
        light = bpy.data.lights.new(name, type="AREA")
        light.shape = shape
        light.size = size
        if size_y is not None:
            light.size_y = size_y
        light.energy = power
        light.color = colour
        if spread is not None:
            light.spread = math.radians(spread)
        obj = bpy.data.objects.new(name, light)
        collection.objects.link(obj)
        obj.location = loc
        aim_at(obj, target)
        return obj

    area("Light_Key", (-1.65, -2.05, 1.98), (0.0, 0.0, 0.42), 1.40, 52.0, (0.82, 0.89, 1.00), size_y=1.00, spread=70)
    area("Light_Fill", (1.85, -1.75, 0.88), (0.05, 0.0, 0.42), 1.8, 9.0, (0.55, 0.70, 1.00), spread=85)
    area("Light_Top", (0.0, 0.10, 2.20), (0.0, 0.05, 0.45), 1.2, 14.0, (0.84, 0.91, 1.00), size_y=0.45, spread=80)
    area("Light_Rim_Warm", (1.35, 0.72, 1.30), (0.10, 0.02, 0.47), 1.1, 46.0, (1.00, 0.50, 0.22), size_y=0.16, spread=60)
    area("Light_Rim_Cool", (-1.30, 0.62, 1.32), (-0.05, 0.02, 0.47), 1.0, 24.0, (0.40, 0.60, 1.00), size_y=0.16, spread=75)
    area("Light_BackWash", (0.0, 0.75, 2.30), (0.0, 1.70, 0.95), 1.3, 6.0, (0.26, 0.42, 0.95), spread=90)

    world = bpy.data.worlds.get("Studio_World") or bpy.data.worlds.new("Studio_World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.002, 0.003, 0.006, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.world = world

    def camera(name, loc, target, lens, frame, res=(1600, 1000), output="hero", exposure=0.0):
        cam_data = bpy.data.cameras.new(name)
        cam_data.lens = lens
        cam_data.sensor_width = 36.0
        cam_data.clip_start = 0.02
        cam_data.clip_end = 100.0
        obj = bpy.data.objects.new(name, cam_data)
        collection.objects.link(obj)
        obj.location = loc
        aim_at(obj, target)
        obj["frame"] = int(frame)
        obj["res_x"] = int(res[0])
        obj["res_y"] = int(res[1])
        obj["output_name"] = output
        obj["exposure"] = float(exposure)
        return obj

    EXPO = 0.0
    camera("Cam_Hero", (-0.95, -2.95, 0.99), (0.06, 0.02, 0.375), 58.0, 100, output="hero", exposure=EXPO)
    camera("Cam_Launch", (-0.76, -2.92, 0.96), (0.04, 0.02, 0.38), 58.0, 322, output="launch", exposure=EXPO)
    camera("Cam_Pop", (-0.68, -2.62, 0.85), (0.05, 0.0, 0.40), 62.0, 92, output="pop", exposure=EXPO)
    camera("Cam_Detail", (-0.61, -0.93, 0.245), (-0.405, -0.03, 0.118), 85.0, 100, res=(1400, 1000), output="detail", exposure=EXPO)
    camera("Cam_Rear", (1.52, 1.36, 1.12), (0.0, 0.05, 0.40), 46.0, 100, output="rear", exposure=EXPO)
    camera("Cam_Fallback", (-0.95, -2.95, 0.99), (0.06, 0.02, 0.375), 58.0, 100, exposure=EXPO)
    scene.camera = bpy.data.objects["Cam_Hero"]
    return cyc


# --------------------------------------------------------------------------- main
def main():
    scene = bpy.context.scene
    clear_previous()
    # Badge lettering reuses the two packed VSE fonts so the .blend keeps no stray font datablocks.
    fonts = {"display": bpy.data.fonts.get("display"), "mono_semibold": bpy.data.fonts.get("mono_semibold")}
    if fonts["display"] is None or fonts["mono_semibold"] is None:
        raise RuntimeError("run build_broadcast_countdown.py first: packed fonts are missing")
    presentation = bpy.data.collections.new("Presentation")
    scene.collection.children.link(presentation)
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)

    info = build_monitor(presentation, fonts)
    build_stand(presentation)
    animated = build_animation(info)
    build_studio(studio)

    # The saved scene keeps the VSE project settings (1920x1080, 30 fps, 1-360,
    # sequencer on); render_views.py sets per-camera still resolutions only in memory.
    if (scene.render.resolution_x, scene.render.resolution_y, scene.render.fps, scene.frame_start, scene.frame_end) != (seq.RES_X, seq.RES_Y, seq.FPS, seq.FRAME_START, seq.FRAME_END):
        raise RuntimeError("build_presentation.py must run on the untouched 1920x1080 / 30 fps / 1-360 VSE scene")
    scene.frame_set(seq.FRAME_START)
    scene["presentation_device"] = "LUMEN TC-12 on-air confidence monitor"
    scene["presentation_clip"] = "BroadcastCountdown_360f"
    scene["presentation_clip_frames"] = [1, CLIP_FRAMES]
    scene["presentation_animated_objects"] = len(animated)
    scene["presentation_interpolation"] = "STEP"

    report = {
        "device": "LUMEN TC-12 on-air confidence monitor",
        "rig": {"location": r4(info["rig"].location), "tilt_deg": RIG_TILT_DEG},
        "screen_active_m": [SCREEN_W, SCREEN_H],
        "depth_stack": {
            "space": "Monitor_Rig local (metres); glTF local +Z points out of the screen toward the viewer; Blender local front is -Y (glTF z = -y)",
            "gltf_z_m": LAYER_STACK_Z,
            "separations_mm": LAYER_SEPARATIONS_MM,
            "hidden": {"parked_y_blender": PARK_Y, "parked_z_gltf": LAYER_STACK_Z["parked_hidden"], "scale": HIDDEN_SCALE,
                       "note": "inactive layers are collapsed (0.0001 on X/Z) and parked 40 mm inside the opaque Body_Shell"},
            "interpolation": "STEP (per-frame CONSTANT keys, 1/30 s; cuts are never interpolated between frames)",
            "animated_channels_per_layer": ["translation", "scale"],
        },
        "screen_layers": {
            "plates": [o.name for o in info["plates"]],
            "numbers": [o.name for o in info["numbers"]],
            "title": info["title"].name,
            "fades": [o.name for o in info["fades"]],
            "tally_lenses": [info["lens_amber"].name, info["lens_gold"].name],
        },
        "animated_objects": [o.name for o in animated],
        "clip": {"name": "BroadcastCountdown_360f", "keys": CLIP_FRAMES, "frames": [1, CLIP_FRAMES],
                 "fps": seq.FPS, "duration_s": (CLIP_FRAMES - 1) / seq.FPS,
                 "pop_sample_frames": [1, 2, 3, 4, 5, 6],
                 "pop_scales": [round(pop_scale(k), 6) for k in range(seq.POP_FRAMES)]},
        "presentation_objects": sorted(o.name for o in presentation.all_objects),
        "studio_objects": sorted(o.name for o in studio.all_objects),
        "screens": [f for f in sorted(os.listdir(SCREENS)) if f.endswith(".png")],
    }
    with open(os.path.join(ASSETS, "presentation_report.json"), "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")

    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print(f"SAVED {BLEND_PATH}")
    print(f"PRESENTATION objects {len(presentation.all_objects)}, animated {len(animated)}, studio objects {len(studio.all_objects)}")


if __name__ == "__main__":
    main()
