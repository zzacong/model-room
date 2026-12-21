"""Build the bouncing-ball scene, hand-authored animation, studio and report.

Run from anywhere:
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python scripts/build_bouncing_ball.py

Writes scene.blend next to the scripts/ folder and assets/animation_report.json.
All motion lives in six hand-written F-curves on `Ball`; there is no rigid-body
world, no simulation, no drivers and no constraints.  The ball, track, brass
inlays and height gauge are the export set; the sweep, lights and cameras live
in `Studio` and stay in the .blend.
"""
from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import animation_spec as spec  # noqa: E402
import report_builder  # noqa: E402

BLEND_PATH = os.path.join(ROOT, "scene.blend")
REPORT_PATH = os.path.join(ROOT, "assets", "animation_report.json")
CLIP_NAME = "BouncingBall_120f"
PI = math.pi
TAU = 2.0 * PI


# --------------------------------------------------------------------------- colour / materials
def srgb_to_linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def hex_linear(value: str) -> tuple[float, float, float, float]:
    value = value.lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), 1.0)


def set_input(node, names, value):
    if isinstance(names, str):
        names = [names]
    for name in names:
        socket = node.inputs.get(name)
        if socket is not None:
            socket.default_value = value
            return socket
    raise KeyError(f"none of {names} on {node.bl_idname}")


def principled_material(
    name: str,
    base_hex: str,
    roughness: float,
    metallic: float = 0.0,
    coat: float = 0.0,
    coat_roughness: float = 0.08,
    specular: float = 0.5,
    noise_bump: tuple[float, float, float] | None = None,
):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_input(bsdf, "Base Color", hex_linear(base_hex))
    set_input(bsdf, "Roughness", roughness)
    set_input(bsdf, "Metallic", metallic)
    set_input(bsdf, "Specular IOR Level", specular)
    set_input(bsdf, "Coat Weight", coat)
    set_input(bsdf, "Coat Roughness", coat_roughness)
    if noise_bump is not None:
        scale, strength, distance = noise_bump
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.name = "Micrograin"
        noise.inputs["Scale"].default_value = scale
        noise.inputs["Detail"].default_value = 2.2
        noise.inputs["Roughness"].default_value = 0.55
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = strength
        bump.inputs["Distance"].default_value = distance
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        # Lay the procedural texture out so the node tree stays legible.
        noise.location = (-560, -180)
        bump.location = (-300, -180)
    mat.diffuse_color = hex_linear(base_hex)
    return mat


def make_materials():
    mats = {}
    mats["vermilion"] = principled_material(
        "Ball_Vermilion", "#E63917", roughness=0.30, coat=0.30, coat_roughness=0.13,
        noise_bump=(440.0, 0.055, 0.0007),
    )
    mats["ivory"] = principled_material(
        "Ball_Ivory", "#F4E4C9", roughness=0.36, coat=0.30, coat_roughness=0.14,
        noise_bump=(320.0, 0.035, 0.0005),
    )
    mats["ball_brass"] = principled_material(
        "Ball_Brass", "#D8A153", roughness=0.26, metallic=0.92, coat=0.18, coat_roughness=0.10,
    )
    mats["lacquer"] = principled_material(
        "Stage_Lacquer", "#082430", roughness=0.23, coat=0.42, coat_roughness=0.10,
        noise_bump=(95.0, 0.035, 0.00035),
    )
    mats["stage_brass"] = principled_material(
        "Stage_Brass", "#C99B5B", roughness=0.30, metallic=1.0, coat=0.08, coat_roughness=0.12,
    )
    mats["graphite"] = principled_material(
        "Stage_Graphite", "#121A22", roughness=0.40, metallic=0.25, coat=0.10, coat_roughness=0.2,
    )
    mats["cove"] = principled_material(
        "Studio_Cove", "#07151F", roughness=0.52, specular=0.30,
    )
    return mats


# --------------------------------------------------------------------------- geometry helpers
def append_box(verts, faces, face_mats, center, size, mat_index):
    cx, cy, cz = center
    hx, hy, hz = (s / 2.0 for s in size)
    base = len(verts)
    for dz in (-hz, hz):
        for dy in (-hy, hy):
            for dx in (-hx, hx):
                verts.append((cx + dx, cy + dy, cz + dz))
    quads = [
        (0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4),
        (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5),
    ]
    for q in quads:
        faces.append(tuple(base + i for i in q))
        face_mats.append(mat_index)


def append_cylinder(verts, faces, face_mats, center, radius, z0, z1, segments, mat_index):
    cx, cy, _ = center
    base = len(verts)
    for z in (z0, z1):
        for j in range(segments):
            a = TAU * j / segments
            verts.append((cx + radius * math.cos(a), cy + radius * math.sin(a), z))
    for j in range(segments):
        j2 = (j + 1) % segments
        faces.append((base + j, base + j2, base + segments + j2, base + segments + j))
        face_mats.append(mat_index)
    top_c = len(verts)
    verts.append((cx, cy, z1))
    bot_c = len(verts)
    verts.append((cx, cy, z0))
    for j in range(segments):
        j2 = (j + 1) % segments
        faces.append((top_c, base + segments + j, base + segments + j2))
        faces.append((bot_c, base + j2, base + j))
        face_mats.extend([mat_index, mat_index])


def append_annulus(verts, faces, face_mats, cx, cy, r_in, r_out, z_top, z_bottom, segments, mat_index):
    base = len(verts)
    for r, z in ((r_in, z_bottom), (r_out, z_bottom), (r_out, z_top), (r_in, z_top)):
        for j in range(segments):
            a = TAU * j / segments
            verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    for j in range(segments):
        j2 = (j + 1) % segments
        # bottom ring, outer wall, top ring, inner wall -- each as its own quad
        b0, b1, b2, b3 = (base + k * segments for k in range(4))
        faces.append((b0 + j, b0 + j2, b1 + j2, b1 + j))
        faces.append((b1 + j, b1 + j2, b2 + j2, b2 + j))
        faces.append((b2 + j2, b2 + j, b3 + j, b3 + j2))
        faces.append((b3 + j2, b3 + j, b0 + j, b0 + j2))
        face_mats.extend([mat_index] * 4)


def append_disc(verts, faces, face_mats, cx, cy, radius, z_top, z_bottom, segments, mat_index):
    base = len(verts)
    for j in range(segments):
        a = TAU * j / segments
        x, y = cx + radius * math.cos(a), cy + radius * math.sin(a)
        verts.append((x, y, z_bottom))
    for j in range(segments):
        a = TAU * j / segments
        x, y = cx + radius * math.cos(a), cy + radius * math.sin(a)
        verts.append((x, y, z_top))
    top_c = len(verts)
    verts.append((cx, cy, z_top))
    bot_c = len(verts)
    verts.append((cx, cy, z_bottom))
    for j in range(segments):
        j2 = (j + 1) % segments
        faces.append((base + j, base + j2, base + segments + j2, base + segments + j))
        faces.append((top_c, base + segments + j, base + segments + j2))
        faces.append((bot_c, base + j2, base + j))
        face_mats.extend([mat_index, mat_index, mat_index])


def append_uv_sphere(verts, faces, face_mats, center, radius, segments, rings, mat_index):
    cx, cy, cz = center
    base = len(verts)
    top = base
    verts.append((cx, cy, cz + radius))
    ring_start = len(verts)
    for i in range(1, rings):
        phi = PI / 2.0 - PI * i / rings
        z = cz + radius * math.sin(phi)
        r = radius * math.cos(phi)
        for j in range(segments):
            theta = TAU * j / segments
            verts.append((cx + r * math.cos(theta), cy + r * math.sin(theta), z))
    bottom = len(verts)
    verts.append((cx, cy, cz - radius))
    for j in range(segments):
        j2 = (j + 1) % segments
        faces.append((top, ring_start + j, ring_start + j2))
        face_mats.append(mat_index)
    for i in range(rings - 2):
        r0 = ring_start + i * segments
        r1 = r0 + segments
        for j in range(segments):
            j2 = (j + 1) % segments
            faces.append((r0 + j, r1 + j, r1 + j2, r0 + j2))
            face_mats.append(mat_index)
    last = ring_start + (rings - 2) * segments
    for j in range(segments):
        j2 = (j + 1) % segments
        faces.append((bottom, last + j2, last + j))
        face_mats.append(mat_index)


def append_lathe_band(
    verts, faces, face_mats, lat_center_deg, lat_half_deg, r_out, r_in,
    segments, lat_steps, mat_index,
):
    lat0 = math.radians(lat_center_deg - lat_half_deg)
    lat1 = math.radians(lat_center_deg + lat_half_deg)
    outer = []
    for step in range(lat_steps + 1):
        lat = lat0 + (lat1 - lat0) * step / lat_steps
        outer.append((r_out * math.cos(lat), r_out * math.sin(lat)))
    z_bot, z_top = outer[0][1], outer[-1][1]
    profile = [(r_in, z_bot)] + outer + [(r_in, z_top)]
    p_count = len(profile)
    base = len(verts)
    for r, z in profile:
        for j in range(segments):
            a = TAU * j / segments
            verts.append((r * math.cos(a), r * math.sin(a), z))
    for i in range(p_count):
        i2 = (i + 1) % p_count
        for j in range(segments):
            j2 = (j + 1) % segments
            faces.append((
                base + i * segments + j,
                base + i2 * segments + j,
                base + i2 * segments + j2,
                base + i * segments + j2,
            ))
            face_mats.append(mat_index)


def append_meridian_torus(verts, faces, face_mats, r_major, r_minor, major_seg, minor_seg, phi, mat_index):
    base = len(verts)
    cp, sp = math.cos(phi), math.sin(phi)
    for i in range(major_seg):
        u = TAU * i / major_seg
        cu, su = math.cos(u), math.sin(u)
        for j in range(minor_seg):
            v = TAU * j / minor_seg
            rho = r_major + r_minor * math.cos(v)
            px, py, pz = rho * cu, rho * su, r_minor * math.sin(v)
            # Rotate the default equatorial torus into the XZ plane, then spin about Z.
            x, y, z = px, -pz, py
            verts.append((x * cp - y * sp, x * sp + y * cp, z))
    for i in range(major_seg):
        i2 = (i + 1) % major_seg
        for j in range(minor_seg):
            j2 = (j + 1) % minor_seg
            faces.append((
                base + i * minor_seg + j,
                base + i2 * minor_seg + j,
                base + i2 * minor_seg + j2,
                base + i * minor_seg + j2,
            ))
            face_mats.append(mat_index)


def finish_mesh(name, verts, faces, materials, face_mats, *, smooth, recalc=False, sharp_angle=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for mat in materials:
        mesh.materials.append(mat)
    for poly, mat_index in zip(mesh.polygons, face_mats):
        poly.material_index = mat_index
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = smooth
    if sharp_angle is not None:
        try:
            mesh.set_sharp_from_angle(angle=math.radians(sharp_angle))
        except Exception as exc:  # Blender without that helper
            print("sharp-angle helper unavailable:", exc)
    mesh.update()
    return mesh


def link_object(name, mesh, collection, materials=None):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


# --------------------------------------------------------------------------- ball
def build_ball(export_collection, mats):
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    face_mats: list[int] = []

    # Body sphere sits 1 mm inside the nominal envelope; the ivory belt, brass
    # pinstripes and raised meridians bring the outer surface exactly to 0.150 m.
    append_uv_sphere(verts, faces, face_mats, (0.0, 0.0, 0.0), 0.1490, 128, 64, 0)
    # Broad ivory equator belt: 17 degrees wide, outer surface at r = 0.1500 m.
    append_lathe_band(verts, faces, face_mats, 0.0, 6.5, 0.1500, 0.1450, 128, 8, 1)
    # Two fine brass latitude pinstripes framing the belt.
    for lat in (-8.9, 8.9):
        append_lathe_band(verts, faces, face_mats, lat, 0.52, 0.1500, 0.1472, 128, 1, 2)
    # Three great-circle brass seams = six meridians; outer radius r = 0.1500 m.
    for k in range(3):
        append_meridian_torus(verts, faces, face_mats, 0.1488, 0.0012, 128, 10, math.radians(60.0 * k), 2)

    mesh = finish_mesh(
        "Ball", verts, faces, [mats["vermilion"], mats["ivory"], mats["ball_brass"]], face_mats,
        smooth=True, recalc=True, sharp_angle=48.0,
    )
    mesh["outer_radius_m"] = spec.RADIUS
    ball = link_object("Ball", mesh, export_collection)
    ball.rotation_mode = "XYZ"
    return ball


# --------------------------------------------------------------------------- stage
def stadium_points(length, width, inset, arc_segments):
    radius = width / 2.0 - inset
    cx = length / 2.0 - width / 2.0
    pts = []
    for i in range(arc_segments + 1):
        ang = -PI / 2.0 + PI * i / arc_segments
        pts.append((cx + radius * math.cos(ang), radius * math.sin(ang)))
    for i in range(arc_segments + 1):
        ang = PI / 2.0 + PI * i / arc_segments
        pts.append((-cx + radius * math.cos(ang), radius * math.sin(ang)))
    return pts


def build_track(export_collection, mats):
    length, width, thickness, bevel = 5.50, 1.14, 0.12, 0.016
    levels = [
        (bevel, 0.0),
        (bevel * 0.32, -bevel * 0.36),
        (0.0, -bevel),
        (0.0, -(thickness - bevel)),
        (bevel * 0.32, -(thickness - bevel * 0.36)),
        (bevel, -thickness),
    ]
    arc_segments = 44
    verts = []
    faces = []
    face_mats = []
    per_level = None
    for inset, z in levels:
        pts = stadium_points(length, width, inset, arc_segments)
        per_level = len(pts)
        verts.extend((x, y, z) for x, y in pts)
    for layer in range(len(levels) - 1):
        for i in range(per_level):
            i2 = (i + 1) % per_level
            a = layer * per_level + i
            b = layer * per_level + i2
            c = (layer + 1) * per_level + i2
            d = (layer + 1) * per_level + i
            faces.append((a, b, c, d))
            face_mats.append(0)
    top_c = len(verts)
    verts.append((0.0, 0.0, levels[0][1]))
    bot_c = len(verts)
    verts.append((0.0, 0.0, levels[-1][1]))
    for i in range(per_level):
        i2 = (i + 1) % per_level
        faces.append((top_c, i, i2))
        faces.append((bot_c, (len(levels) - 1) * per_level + i2, (len(levels) - 1) * per_level + i))
        face_mats.extend([0, 0])
    mesh = finish_mesh("Stage_Track", verts, faces, [mats["lacquer"]], face_mats, smooth=False, recalc=True)
    track = link_object("Stage_Track", mesh, export_collection)
    return track


def build_inlays(export_collection, mats):
    verts, faces, face_mats = [], [], []
    # Two fine inlaid lane lines running the length of the runway.
    for y in (-0.36, 0.36):
        append_box(verts, faces, face_mats, (0.0, y, -0.00015), (4.64, 0.010, 0.0013), 0)
    # A brass ring under every ground contact and a bar crossing both lane lines.
    for contact in spec.CONTACTS:
        xc = contact["x_m"]
        append_annulus(verts, faces, face_mats, xc, 0.0, 0.205, 0.218, 0.00065, -0.00065, 112, 0)
        for y in (-0.36, 0.36):
            append_box(verts, faces, face_mats, (xc, y, -0.00015), (0.018, 0.135, 0.0013), 0)
    # A small brass dot marks the ground projection of the release point.
    append_disc(verts, faces, face_mats, spec.X_START, 0.0, 0.028, 0.00065, -0.00065, 48, 0)

    mesh = finish_mesh("Stage_Inlay", verts, faces, [mats["stage_brass"]], face_mats, smooth=False, recalc=True)
    return link_object("Stage_Inlay", mesh, export_collection)


def build_gauge(export_collection, mats):
    gx, gy = -2.40, 0.43
    verts, faces, face_mats = [], [], []
    # Graphite foot.
    append_cylinder(verts, faces, face_mats, (gx, gy, 0.0), 0.050, 0.0, 0.026, 56, 1)
    # Brass post.
    append_box(verts, faces, face_mats, (gx, gy, 1.585), (0.022, 0.018, 3.118), 0)
    # Finial bead.
    append_uv_sphere(verts, faces, face_mats, (gx, gy, 3.152), 0.024, 24, 12, 0)
    # Graduations: six major ticks every 0.5 m and minor ticks every 0.25 m.
    for level in [0.25, 0.75, 1.25, 1.75, 2.25, 2.75]:
        length_tick = 0.052
        append_box(verts, faces, face_mats, (gx + 0.011 + length_tick / 2.0, gy, level), (length_tick, 0.006, 0.006), 0)
    for level in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]:
        length_tick = 0.160 if level == 3.0 else 0.105
        append_box(verts, faces, face_mats, (gx + 0.011 + length_tick / 2.0, gy, level), (length_tick, 0.008, 0.007), 0)
    # Thin collar where the post meets its foot.
    append_cylinder(verts, faces, face_mats, (gx, gy, 0.0), 0.017, 0.024, 0.040, 40, 0)

    mesh = finish_mesh(
        "Stage_Gauge", verts, faces, [mats["stage_brass"], mats["graphite"]], face_mats,
        smooth=False, recalc=True, sharp_angle=None,
    )
    return link_object("Stage_Gauge", mesh, export_collection)


# --------------------------------------------------------------------------- animation
def build_animation(ball, scene):
    scene.frame_set(1)
    ball.location = (spec.X_START, 0.0, 3.15)
    ball.scale = (1.0, 1.0, 1.0)
    ball.rotation_euler = (0.0, 0.0, 0.0)
    ball.keyframe_insert(data_path="location", frame=spec.FRAME_START)
    ball.keyframe_insert(data_path="scale", frame=spec.FRAME_START)

    ad = ball.animation_data
    action = ad.action
    action.name = CLIP_NAME
    slot = ad.action_slot
    fcurves = action.layers[0].strips[0].channelbag(slot).fcurves
    by_path = {(fc.data_path, fc.array_index): fc for fc in fcurves}
    authored = spec.CURVES
    if set(by_path) != set(authored):
        raise RuntimeError(f"unexpected F-curves created: {sorted(by_path)}")

    for key, curve in authored.items():
        fc = by_path[key]
        # Start clean: one key per channel was inserted above; rebuild all keys explicitly.
        while len(fc.keyframe_points):
            fc.keyframe_points.remove(fc.keyframe_points[0], fast=True)
        for frame, value in curve["keys"]:
            kp = fc.keyframe_points.insert(float(frame), float(value), options={"FAST"})
            kp.interpolation = curve["interpolation"]
        for i, kp in enumerate(fc.keyframe_points):
            frame = curve["keys"][i][0]
            value = curve["keys"][i][1]
            kp.co = (float(frame), float(value))
            kp.interpolation = curve["interpolation"]
            if curve["interpolation"] == "BEZIER":
                hl, hr = curve["handles"][i]
                kp.handle_left_type = "FREE"
                kp.handle_right_type = "FREE"
                kp.handle_left = (float(hl[0]), float(hl[1]))
                kp.handle_right = (float(hr[0]), float(hr[1]))
            else:
                # Linear keys ignore handles; keep them on the line for a tidy graph editor.
                hl, hr = curve["handles"][i] if curve["handles"] else ((frame - 1.0, value), (frame + 1.0, value))
                kp.handle_left_type = "VECTOR"
                kp.handle_right_type = "VECTOR"
                kp.handle_left = (float(hl[0]), float(hl[1]))
                kp.handle_right = (float(hr[0]), float(hr[1]))
        fc.extrapolation = "CONSTANT"
        fc.update()

    action.use_frame_range = True
    action.frame_start = spec.FRAME_START
    action.frame_end = spec.FRAME_END
    action.use_cyclic = False
    action.use_fake_user = True

    # Keep the action slot / channelbag tidy and visibly hand-authored.
    slot.name_display = "Ball"
    return action


# --------------------------------------------------------------------------- studio
def build_cove(studio, mats):
    profile = []
    for k in range(12):
        y = -16.0 + (2.7 + 16.0) * k / 11.0
        profile.append((y, -0.12))
    yc, rc = 2.7, 2.2
    for k in range(1, 25):
        ang = (PI / 2.0) * k / 24.0
        profile.append((yc + rc * math.sin(ang), -0.12 + rc * (1.0 - math.cos(ang))))
    wall_z0 = -0.12 + rc
    for k in range(1, 9):
        profile.append((yc + rc, wall_z0 + (9.5 - wall_z0) * k / 8.0))
    xs = [-13.0 + 26.0 * k / 8.0 for k in range(9)]

    verts = []
    for x in xs:
        for y, z in profile:
            verts.append((x, y, z))
    p_count = len(profile)
    faces = []
    face_mats = []
    for ix in range(len(xs) - 1):
        for ip in range(p_count - 1):
            a = ix * p_count + ip
            b = (ix + 1) * p_count + ip
            c = (ix + 1) * p_count + ip + 1
            d = ix * p_count + ip + 1
            faces.append((a, b, c, d))
            face_mats.append(0)
    mesh = finish_mesh("Studio_Cove", verts, faces, [mats["cove"]], face_mats, smooth=True, recalc=False)
    return link_object("Studio_Cove", mesh, studio)


def point_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_area_light(studio, name, loc, target, size, power, color=(1.0, 1.0, 1.0), shape="RECTANGLE", size_y=None, spread=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = shape
    data.size = size
    if shape in {"RECTANGLE", "ELLIPSE"}:
        data.size_y = size_y if size_y is not None else size
    if spread is not None:
        data.spread = spread
    obj = bpy.data.objects.new(name, data)
    studio.objects.link(obj)
    obj.location = loc
    point_at(obj, target)
    return obj


def add_spot_light(studio, name, loc, target, power, color, size=0.6, blend=0.5, spot_size=math.radians(55), spot_blend=0.6):
    data = bpy.data.lights.new(name, "SPOT")
    data.energy = power
    data.color = color
    data.shadow_soft_size = size
    data.spot_size = spot_size
    data.spot_blend = spot_blend
    obj = bpy.data.objects.new(name, data)
    studio.objects.link(obj)
    obj.location = loc
    point_at(obj, target)
    return obj


def build_lighting(scene, studio):
    world = bpy.data.worlds.new("Studio_World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.006, 0.017, 0.032, 1.0)
    bg.inputs[1].default_value = 0.26
    scene.world = world

    # Warm key from camera left, high and broad.
    add_area_light(
        studio, "Key_Warm", (-3.1, -5.3, 6.1), (0.15, 0.0, 0.72),
        size=3.4, size_y=2.8, power=780.0, color=(1.0, 0.86, 0.74), spread=math.radians(105),
    )
    # Cool fill from camera right, large and soft.
    add_area_light(
        studio, "Fill_Cool", (5.0, -4.4, 3.4), (0.2, 0.0, 1.1),
        size=4.6, size_y=3.6, power=165.0, color=(0.42, 0.68, 1.0), spread=math.radians(130),
    )
    # Long overhead strip: draws a specular ribbon down the lacquer and a clean highlight on the ball.
    add_area_light(
        studio, "Top_Strip", (0.4, -1.25, 6.0), (0.25, 0.0, 0.0),
        size=4.4, size_y=0.36, power=155.0, color=(0.70, 0.90, 1.0), spread=math.radians(105),
    )
    # Warm amber kicker from behind right, adds rim light to the ball and stage edge.
    add_area_light(
        studio, "Rim_Amber", (3.1, 1.55, 3.35), (0.35, 0.0, 1.05),
        size=1.2, size_y=2.8, power=540.0, color=(1.0, 0.47, 0.25), spread=math.radians(90),
    )
    # Cool cyan kicker from behind left.
    add_area_light(
        studio, "Rim_Cyan", (-3.3, 1.85, 2.9), (-0.35, 0.0, 1.0),
        size=1.2, size_y=2.4, power=340.0, color=(0.26, 0.66, 1.0), spread=math.radians(90),
    )
    # Soft backdrop wash on the cove, kept low so the stage stays the brightest object.
    add_area_light(
        studio, "Backdrop_Wash_Teal", (-0.6, 2.35, 6.6), (-0.6, 4.9, 2.9),
        size=6.2, size_y=2.8, power=820.0, color=(0.11, 0.48, 0.72), spread=math.radians(125),
    )
    # Low ember glow on the right of the cyclorama: a warm counterpoint to the teal.
    add_area_light(
        studio, "Backdrop_Ember", (3.2, 2.0, 0.9), (2.6, 4.9, 1.35),
        size=2.6, size_y=1.2, power=330.0, color=(1.0, 0.40, 0.20), spread=math.radians(105),
    )


def make_camera(studio, name, loc, target, lens, res_x, res_y, frame, *, exposure=0.0,
                sensor_fit="VERTICAL", sensor=36.0, dof_distance=None, fstop=2.8, extra=None):
    data = bpy.data.cameras.new(name)
    data.lens = lens
    data.sensor_fit = sensor_fit
    if sensor_fit == "VERTICAL":
        data.sensor_height = sensor
    else:
        data.sensor_width = sensor
    data.clip_start = 0.08
    data.clip_end = 80.0
    if dof_distance is not None:
        data.dof.use_dof = True
        data.dof.focus_distance = dof_distance
        data.dof.aperture_fstop = fstop
    obj = bpy.data.objects.new(name, data)
    studio.objects.link(obj)
    obj.location = loc
    point_at(obj, target)
    obj["res_x"] = res_x
    obj["res_y"] = res_y
    obj["frame"] = frame
    obj["exposure"] = float(exposure)
    obj["look_target"] = [float(v) for v in target]
    if extra:
        for key, value in extra.items():
            obj[key] = value
    return obj


def spherical(target, az_deg, el_deg, distance):
    az, el = math.radians(az_deg), math.radians(el_deg)
    return (
        target[0] + distance * math.cos(el) * math.sin(az),
        target[1] - distance * math.cos(el) * math.cos(az),
        target[2] + distance * math.sin(el),
    )


def build_cameras(scene, studio):
    # Hero: portrait 4:5 multi-exposure (stroboscopic ghost trail).  A three-quarter
    # camera from front-right foreshortens the 4 m X run; the 3 m drop and the five
    # shrinking rebound arcs fill the portrait frame above the lacquered runway.
    hero_target = (0.17, 0.0, 1.37)
    hero_loc = spherical(hero_target, az_deg=37.0, el_deg=12.5, distance=9.1)
    hero_ghosts = [1, 8, 14, 19, 26, 31, 33, 38, 43, 47, 53, 58, 63, 69, 73, 77, 81, 85, 89, 91, 94, 97, 100, 102, 105, 107, 111, 120]
    cam_hero = make_camera(
        studio, "Cam_Hero", hero_loc, hero_target, lens=52.0, res_x=1200, res_y=1500,
        frame=1, exposure=-0.35, sensor_fit="VERTICAL", sensor=36.0,
        extra={"ghost_frames": hero_ghosts, "stroboscopic": 1},
    )

    # Landscape stroboscopic still: longer lens, more frontal, whole stage in frame.
    strobe_target = (0.04, 0.0, 1.46)
    strobe_loc = spherical(strobe_target, az_deg=24.0, el_deg=10.5, distance=10.4)
    ghost_frames = [1, 8, 14, 19, 26, 31, 33, 38, 43, 47, 53, 58, 63, 69, 73, 77, 81, 85, 89, 91, 94, 97, 100, 102, 105, 107, 111, 120]
    cam_strobe = make_camera(
        studio, "Cam_Strobo", strobe_loc, strobe_target, lens=58.0, res_x=1600, res_y=1000,
        frame=1, exposure=-0.35, sensor_fit="HORIZONTAL", sensor=36.0,
        extra={"ghost_frames": ghost_frames, "stroboscopic": 1},
    )

    # Single-frame portrait: bounce-2 apex A2 at frame 58, stretched 20% in mid-air.
    mid_target = (-0.20, 0.0, 1.05)
    mid_loc = spherical(mid_target, az_deg=52.0, el_deg=10.5, distance=4.4)
    cam_apex = make_camera(
        studio, "Cam_Apex", mid_loc, mid_target, lens=39.0, res_x=1200, res_y=1500,
        frame=spec.APEX_FRAMES[2], exposure=-0.35, sensor_fit="VERTICAL", sensor=36.0,
    )

    # Contact close-up: low and near ground on the second impact (frame 47).
    contact_x = spec.CONTACTS[1]["x_m"]
    contact_target = (contact_x, 0.0, 0.105)
    contact_loc = spherical(contact_target, az_deg=28.0, el_deg=5.5, distance=1.55)
    cam_contact = make_camera(
        studio, "Cam_Contact", contact_loc, contact_target, lens=62.0, res_x=1600, res_y=1000,
        frame=spec.CONTACT_FRAMES[1], exposure=-0.35, sensor_fit="HORIZONTAL", sensor=36.0,
        dof_distance=1.55, fstop=4.0,
    )

    scene.camera = cam_hero
    return {"Cam_Hero": cam_hero, "Cam_Strobo": cam_strobe, "Cam_Apex": cam_apex, "Cam_Contact": cam_contact}


# --------------------------------------------------------------------------- scene setup
def configure_scene(scene):
    scene.name = "BouncingBall"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "METERS"
    scene.render.fps = spec.FPS
    scene.render.fps_base = spec.FPS_BASE
    scene.frame_start = spec.FRAME_START
    scene.frame_end = spec.FRAME_END
    scene.frame_step = 1
    scene.frame_set(spec.FRAME_START)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 160
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 4
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1500
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError as exc:
        print("view look fallback:", exc)
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_scene(scene)

    export_collection = bpy.data.collections.new("BouncingBall_Export")
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(export_collection)
    scene.collection.children.link(studio)

    mats = make_materials()
    ball = build_ball(export_collection, mats)
    track = build_track(export_collection, mats)
    inlays = build_inlays(export_collection, mats)
    gauge = build_gauge(export_collection, mats)
    action = build_animation(ball, scene)
    build_cove(studio, mats)
    build_lighting(scene, studio)
    cameras = build_cameras(scene, studio)

    scene.frame_set(spec.FRAME_START)
    bpy.context.view_layer.update()

    # Save first so the report is written from the same objects that landed on disk.
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH, check_existing=False)
    print("SAVED", BLEND_PATH)

    report = report_builder.build_animation_report(
        scene=scene,
        ball=ball,
        action=action,
        export_objects=[ball, track, inlays, gauge],
        cameras=cameras,
    )
    report_builder.write_json(REPORT_PATH, report)
    print("REPORT", REPORT_PATH)


if __name__ == "__main__":
    main()
