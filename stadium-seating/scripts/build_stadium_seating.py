"""Procedural builder for the Home End stadium seating scene.

Run (from any working directory):
    Blender -b --factory-startup --python scripts/build_stadium_seating.py

Writes scene.blend next to the scripts/ folder. The saved file keeps:
  * Seat_Source collection (NOT linked to the scene) holding one 588-triangle
    seat mesh object `Seat_Source` with a single material `Seat_Plastic`;
  * Grandstand_Seats: 480 empty collection-instances of Seat_Source, 12 tiers
    x 40 seats over a 120 degree arc, each carrying object-level section
    properties and an object colour;
  * Grandstand_Structure: Concrete_Tiers (swept stepped bowl), Apron_Pitch
    (turf / clay track / painted markings) and Apron_Plinth (graphite base);
  * Studio: world, three sun/area lights and four cameras. No studio geometry.
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
import stadium_common as C  # noqa: E402

TAU = 2.0 * math.pi


# ============================================================================ mesh helpers
def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def mesh_from_pydata(name, verts, faces, materials, face_materials=None,
                     smooth=True, sharp_angle_deg=None, recalc=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
    for mat in materials:
        me.materials.append(mat)
    if face_materials is not None:
        for poly, index in zip(me.polygons, face_materials):
            poly.material_index = index
    for poly in me.polygons:
        poly.use_smooth = smooth
    if sharp_angle_deg is not None:
        me.set_sharp_from_angle(angle=math.radians(sharp_angle_deg))
    me.update()
    return me


# ============================================================================ materials
def _set(node, name, value):
    if name not in node.inputs:
        raise KeyError(f"{node.bl_idname} has no input {name}")
    node.inputs[name].default_value = value


def _principled(mat):
    nt = mat.node_tree
    return nt, nt.nodes["Principled BSDF"], nt.nodes["Material Output"]


def make_materials():
    mats = {}

    # ---- Seat_Plastic: ONE material for the whole seat. Its base colour is
    # read from the instancer's object colour (Object Info > Color), so the
    # same mesh datablock renders in three section colours without per-seat
    # materials.
    mat = bpy.data.materials.new(C.MAT_SEAT)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    info = nt.nodes.new("ShaderNodeObjectInfo")
    info.location = (-520, 260)
    info.label = "Instancer object colour"
    nt.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    _set(bsdf, "Roughness", 0.36)
    _set(bsdf, "Specular IOR Level", 0.5)
    _set(bsdf, "Coat Weight", 0.18)
    _set(bsdf, "Coat Roughness", 0.14)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, -160)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-660, -160)
    _set(noise, "Scale", 95.0)
    _set(noise, "Detail", 2.0)
    _set(noise, "Roughness", 0.5)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-360, -160)
    _set(bump, "Strength", 0.05)
    _set(bump, "Distance", 0.0015)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Factor"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mat.diffuse_color = (*C.SECTIONS[1]["linear"], 1.0)
    mat.roughness = 0.33
    mat.metallic = 0.0
    mats[C.MAT_SEAT] = mat

    # ---- Concrete_Formwork: warm cast concrete with cloudy pour variation,
    # damp staining and a fine aggregate bump. Object coordinates = metres.
    mat = bpy.data.materials.new(C.MAT_CONCRETE)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1180, 80)
    n_cloud = nt.nodes.new("ShaderNodeTexNoise")
    n_cloud.location = (-960, 260)
    _set(n_cloud, "Scale", 0.42)
    _set(n_cloud, "Detail", 5.0)
    _set(n_cloud, "Roughness", 0.58)
    nt.links.new(tc.outputs["Object"], n_cloud.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-740, 260)
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.105, 0.098, 0.090, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.305, 0.290, 0.264, 1.0)
    nt.links.new(n_cloud.outputs["Factor"], ramp.inputs["Factor"])
    c_stain = nt.nodes.new("ShaderNodeValToRGB")
    c_stain.location = (-740, -20)
    c_stain.color_ramp.elements[0].position = 0.52
    c_stain.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c_stain.color_ramp.elements[1].position = 0.74
    c_stain.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    n_stain = nt.nodes.new("ShaderNodeTexNoise")
    n_stain.location = (-960, -10)
    _set(n_stain, "Scale", 0.55)
    _set(n_stain, "Detail", 8.0)
    _set(n_stain, "Roughness", 0.64)
    _set(n_stain, "Distortion", 1.1)
    nt.links.new(tc.outputs["Object"], n_stain.inputs["Vector"])
    nt.links.new(n_stain.outputs["Factor"], c_stain.inputs["Factor"])
    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.location = (-440, 180)
    mix.blend_type = "MULTIPLY"
    mix.inputs["Color2"].default_value = (0.58, 0.575, 0.56, 1.0)
    nt.links.new(c_stain.outputs["Color"], mix.inputs["Factor"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["Color1"])
    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    n_grain = nt.nodes.new("ShaderNodeTexNoise")
    n_grain.location = (-960, -300)
    _set(n_grain, "Scale", 26.0)
    _set(n_grain, "Detail", 8.0)
    _set(n_grain, "Roughness", 0.7)
    nt.links.new(tc.outputs["Object"], n_grain.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-440, -320)
    _set(bump, "Strength", 0.22)
    _set(bump, "Distance", 0.008)
    nt.links.new(n_grain.outputs["Factor"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set(bsdf, "Roughness", 0.84)
    _set(bsdf, "Specular IOR Level", 0.32)
    mat.diffuse_color = (0.40, 0.385, 0.36, 1.0)
    mat.roughness = 0.84
    mats[C.MAT_CONCRETE] = mat

    # ---- Turf_Striped: mown bands running across Y, subtle wear and blade bump.
    mat = bpy.data.materials.new(C.MAT_TURF)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-1320, 60)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-1140, 120)
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.location = (-960, 120)
    mul.inputs[1].default_value = TAU / 7.2
    nt.links.new(sep.outputs["Y"], mul.inputs[0])
    sine = nt.nodes.new("ShaderNodeMath")
    sine.operation = "SINE"
    sine.location = (-800, 120)
    nt.links.new(mul.outputs[0], sine.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-630, 120)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.016, 0.058, 0.024, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.038, 0.108, 0.046, 1.0)
    nt.links.new(sine.outputs[0], ramp.inputs["Factor"])
    n_wear = nt.nodes.new("ShaderNodeTexNoise")
    n_wear.location = (-820, -180)
    _set(n_wear, "Scale", 0.22)
    _set(n_wear, "Detail", 4.0)
    nt.links.new(tc.outputs["Object"], n_wear.inputs["Vector"])
    wear = nt.nodes.new("ShaderNodeValToRGB")
    wear.location = (-630, -180)
    wear.color_ramp.elements[0].position = 0.32
    wear.color_ramp.elements[0].color = (0.72, 0.74, 0.72, 1.0)
    wear.color_ramp.elements[1].position = 0.72
    wear.color_ramp.elements[1].color = (1.08, 1.06, 1.04, 1.0)
    nt.links.new(n_wear.outputs["Factor"], wear.inputs["Factor"])
    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.location = (-380, 60)
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mix.inputs["Color1"])
    nt.links.new(wear.outputs["Color"], mix.inputs["Color2"])
    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    n_blade = nt.nodes.new("ShaderNodeTexNoise")
    n_blade.location = (-820, -440)
    _set(n_blade, "Scale", 42.0)
    _set(n_blade, "Detail", 6.0)
    _set(n_blade, "Roughness", 0.7)
    nt.links.new(tc.outputs["Object"], n_blade.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-380, -420)
    _set(bump, "Strength", 0.30)
    _set(bump, "Distance", 0.006)
    nt.links.new(n_blade.outputs["Factor"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set(bsdf, "Roughness", 0.88)
    _set(bsdf, "Specular IOR Level", 0.25)
    _set(bsdf, "Sheen Weight", 0.12)
    mat.diffuse_color = (0.032, 0.10, 0.045, 1.0)
    mat.roughness = 0.88
    mats[C.MAT_TURF] = mat

    # ---- Track_Clay: warm sandy clay band / kerb with mottling and grain.
    mat = bpy.data.materials.new(C.MAT_TRACK)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, 60)
    n_col = nt.nodes.new("ShaderNodeTexNoise")
    n_col.location = (-740, 160)
    _set(n_col, "Scale", 0.9)
    _set(n_col, "Detail", 6.0)
    _set(n_col, "Roughness", 0.6)
    nt.links.new(tc.outputs["Object"], n_col.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-520, 160)
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.265, 0.130, 0.072, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.430, 0.225, 0.125, 1.0)
    nt.links.new(n_col.outputs["Factor"], ramp.inputs["Factor"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    n_grain = nt.nodes.new("ShaderNodeTexNoise")
    n_grain.location = (-740, -160)
    _set(n_grain, "Scale", 34.0)
    _set(n_grain, "Detail", 7.0)
    _set(n_grain, "Roughness", 0.68)
    nt.links.new(tc.outputs["Object"], n_grain.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-420, -180)
    _set(bump, "Strength", 0.28)
    _set(bump, "Distance", 0.005)
    nt.links.new(n_grain.outputs["Factor"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    _set(bsdf, "Roughness", 0.86)
    _set(bsdf, "Specular IOR Level", 0.3)
    mat.diffuse_color = (0.35, 0.18, 0.10, 1.0)
    mat.roughness = 0.86
    mats[C.MAT_TRACK] = mat

    # ---- Paint_White: warm line paint laid 6 mm proud of the turf.
    mat = bpy.data.materials.new(C.MAT_PAINT)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    _set(bsdf, "Base Color", (0.80, 0.80, 0.76, 1.0))
    _set(bsdf, "Roughness", 0.62)
    _set(bsdf, "Specular IOR Level", 0.4)
    mat.diffuse_color = (0.80, 0.80, 0.76, 1.0)
    mat.roughness = 0.62
    mats[C.MAT_PAINT] = mat

    # ---- Plinth_Graphite: satin dark stage base under the pitch wedge.
    mat = bpy.data.materials.new(C.MAT_PLINTH)
    mat.use_nodes = True
    nt, bsdf, _out = _principled(mat)
    _set(bsdf, "Base Color", (0.016, 0.021, 0.032, 1.0))
    _set(bsdf, "Roughness", 0.95)
    _set(bsdf, "Specular IOR Level", 0.0)   # matte: no grazing reflections of the seats
    _set(bsdf, "Coat Weight", 0.0)
    mat.diffuse_color = (0.016, 0.021, 0.032, 1.0)
    mat.roughness = 0.95
    mats[C.MAT_PLINTH] = mat

    return mats


# ============================================================================ seat source
def _add_grid_shell(verts, faces, nu, nv, front_fn, back_fn):
    """Closed shell from two matching (nu x nv) vertex grids plus a rim."""
    front = {}
    back = {}
    for j in range(nv):
        for i in range(nu):
            front[(i, j)] = len(verts)
            verts.append(front_fn(i, j))
    for j in range(nv):
        for i in range(nu):
            back[(i, j)] = len(verts)
            verts.append(back_fn(i, j))
    for j in range(nv - 1):
        for i in range(nu - 1):
            faces.append((front[(i, j)], front[(i + 1, j)], front[(i + 1, j + 1)], front[(i, j + 1)]))
            faces.append((back[(i, j)], back[(i, j + 1)], back[(i + 1, j + 1)], back[(i + 1, j)]))
    # rim: walk the boundary of the grid
    boundary = []
    for i in range(nu - 1):
        boundary.append(((i, 0), (i + 1, 0)))
    for j in range(nv - 1):
        boundary.append(((nu - 1, j), (nu - 1, j + 1)))
    for i in range(nu - 1, 0, -1):
        boundary.append(((i, nv - 1), (i - 1, nv - 1)))
    for j in range(nv - 1, 0, -1):
        boundary.append(((0, j), (0, j - 1)))
    for a, b in boundary:
        faces.append((front[a], front[b], back[b], back[a]))


def _ring_points(cx, cy, rx, ry, count, z, phase=0.0):
    return [(cx + rx * math.cos(phase + TAU * k / count),
             cy + ry * math.sin(phase + TAU * k / count), z) for k in range(count)]


def _add_prism(verts, faces, bottom_ring, top_ring, caps=(True, True)):
    n = len(bottom_ring)
    b0 = len(verts)
    verts.extend(bottom_ring)
    t0 = len(verts)
    verts.extend(top_ring)
    for k in range(n):
        a, b = k, (k + 1) % n
        faces.append((b0 + a, b0 + b, t0 + b, t0 + a))
    if caps[0]:
        faces.append(tuple(b0 + k for k in reversed(range(n))))
    if caps[1]:
        faces.append(tuple(t0 + k for k in range(n)))


def build_seat_geometry():
    """Return (verts, faces) for the complete Seat_Source mesh.

    Local frame: origin at the centre of the pedestal footprint on the tread
    (z = 0), +Z up, forward = -Y (the sitter faces -Y), +X the sitter's left.
    510 triangles: backrest shell 212, pan shell 140, pedestal column 16,
    under-pan saddle 12, foot plate 46, four hex bolt heads 64, rear spine 20.
    Faces that can never be seen (foot underside, column ends inside the
    saddle and foot, bolt undersides) are left open to keep the web export
    light; the bucket shells, saddle and spine are closed.
    """
    verts = []
    faces = []

    # ---- backrest bucket shell: 9 x 6 grid, reclined 0.385 m over 0.10 m
    nu_b, nv_b = 9, 6
    v_rows = [0.0, 0.20, 0.42, 0.64, 0.84, 1.0]

    def back_pt(i, j, rear):
        u = -1.0 + 2.0 * i / (nu_b - 1)
        v = v_rows[j]
        shoulder = 1.0 - 0.085 * C.smoothstep(0.68, 1.0, v)
        lumbar = 1.0 - 0.045 * (1.0 - C.smoothstep(0.0, 0.18, v))
        x = u * 0.236 * shoulder * lumbar
        yc = 0.150 + 0.100 * v - 0.020 * math.sin(math.pi * v)
        wrap = (0.026 + 0.079 * v) * (u * u)
        y = yc - wrap
        z = 0.435 + 0.385 * v
        z -= 0.034 * (u * u) * C.smoothstep(0.55, 1.0, v)   # crowned shoulders
        if rear:
            y += 0.040
        return (x, y, z)

    _add_grid_shell(verts, faces, nu_b, nv_b,
                    lambda i, j: back_pt(i, j, False),
                    lambda i, j: back_pt(i, j, True))

    # ---- seat pan bucket: 9 x 4 grid, dished with raised side bolsters
    nu_p = 9
    w_rows = [0.0, 0.30, 0.68, 1.0]
    z_rows = [0.452, 0.434, 0.427, 0.408]

    def pan_pt(i, j, lower):
        u = -1.0 + 2.0 * i / (nu_p - 1)
        w = w_rows[j]
        hw = 0.228 - 0.012 * (1.0 - w) ** 2
        x = u * hw * (1.0 - 0.045 * (u * u) * C.smoothstep(0.70, 1.0, w))
        y = 0.176 + (-0.250 - 0.176) * w
        y += 0.030 * (u ** 4) * C.smoothstep(0.60, 1.0, w)   # rounded front corners
        z = z_rows[j]
        z += (0.022 + 0.014 * w) * (u * u) + 0.006 * (u ** 4)  # bucket bolsters
        z -= 0.008 * (1.0 - u * u) * math.sin(math.pi * w)     # centre dish
        if lower:
            z -= 0.034 * (1.0 - 0.18 * (u * u))
        return (x, y, z)

    _add_grid_shell(verts, faces, nu_p, len(w_rows),
                    lambda i, j: pan_pt(i, j, False),
                    lambda i, j: pan_pt(i, j, True))

    # ---- pedestal column: 8-sided tapered prism, flat face toward the front
    phase8 = TAU / 16.0
    col_bottom = _ring_points(0.0, 0.035, 0.130, 0.108, 8, 0.030, phase8)
    col_top = _ring_points(0.0, 0.040, 0.094, 0.076, 8, 0.392, phase8)
    _add_prism(verts, faces, col_bottom, col_top, caps=(False, False))

    # ---- under-pan saddle: tapered box buried into the pan underside
    sb = len(verts)
    for x, y, z in [(-0.072, -0.040, 0.376), (0.072, -0.040, 0.376), (0.072, 0.080, 0.376), (-0.072, 0.080, 0.376)]:
        verts.append((x, y, z))
    st = len(verts)
    for x, y, z in [(-0.195, -0.115, 0.442), (0.195, -0.115, 0.442), (0.195, 0.155, 0.442), (-0.195, 0.155, 0.442)]:
        verts.append((x, y, z))
    faces.append((sb + 0, sb + 1, sb + 2, sb + 3))
    faces.append((st + 3, st + 2, st + 1, st + 0))
    for k in range(4):
        faces.append((sb + k, sb + (k + 1) % 4, st + (k + 1) % 4, st + k))

    # ---- foot plate: 16-sided rounded plate that sits on the tread (z = 0)
    foot_bottom = _ring_points(0.0, 0.035, 0.190, 0.168, 16, 0.0, TAU / 32.0)
    foot_top = _ring_points(0.0, 0.035, 0.190, 0.168, 16, 0.042, TAU / 32.0)
    _add_prism(verts, faces, foot_bottom, foot_top, caps=(False, True))

    # ---- four hex anchor bolt heads standing on the foot plate
    for bx, by in [(-0.135, -0.063), (0.135, -0.063), (-0.135, 0.133), (0.135, 0.133)]:
        ring_b = _ring_points(bx, by, 0.016, 0.016, 6, 0.040, TAU / 12.0)
        ring_t = _ring_points(bx, by, 0.016, 0.016, 6, 0.068, TAU / 12.0)
        _add_prism(verts, faces, ring_b, ring_t, caps=(False, True))

    # ---- rear spine: steel strap from the column up to the backrest shell
    spine_centres = [Vector((0.0, 0.088, 0.225)), Vector((0.0, 0.172, 0.430)), Vector((0.0, 0.200, 0.570))]
    tangents = [
        (spine_centres[1] - spine_centres[0]).normalized(),
        (spine_centres[2] - spine_centres[0]).normalized(),
        (spine_centres[2] - spine_centres[1]).normalized(),
    ]
    half_w, half_t = 0.032, 0.011
    rings = []
    for centre, tangent in zip(spine_centres, tangents):
        perp = Vector((0.0, -tangent.z, tangent.y)).normalized()
        ring = []
        for sx, st in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
            p = centre + Vector((sx * half_w, 0.0, 0.0)) + perp * (st * half_t)
            ring.append(len(verts))
            verts.append(tuple(p))
        rings.append(ring)
    for ra, rb in zip(rings[:-1], rings[1:]):
        for k in range(4):
            faces.append((ra[k], ra[(k + 1) % 4], rb[(k + 1) % 4], rb[k]))
    faces.append(tuple(reversed(rings[0])))
    faces.append(tuple(rings[-1]))

    return verts, faces


def build_seat_source(mats, scene_coll):
    source_coll = bpy.data.collections.new(C.COLL_SOURCE)
    bpy.context.scene.collection.children.link(source_coll)  # temporarily; unlinked below
    verts, faces = build_seat_geometry()
    me = mesh_from_pydata(C.MESH_SEAT, verts, faces, [mats[C.MAT_SEAT]],
                          smooth=True, sharp_angle_deg=35.0, recalc=True)
    obj = bpy.data.objects.new(C.OBJ_SEAT, me)
    obj.location = (0.0, 0.0, 0.0)
    source_coll.objects.link(obj)
    obj["forward_axis"] = "-Y"
    obj["origin_note"] = "pedestal footprint centre on the tread (z = 0); sitter faces local -Y"
    me.calc_loop_triangles()
    obj["triangles"] = len(me.loop_triangles)

    # Seat_Source is an instance source only: keep the collection in the file
    # (and reachable from the 480 instances) but NOT linked into the scene, or
    # the grandstand would render a 481st seat at the world origin.
    scene_coll.children.unlink(source_coll)
    return source_coll, obj


# ============================================================================ concrete tiers
def concrete_profile():
    """Closed (r, z) profile of the stepped bowl, front-bottom -> rear-bottom."""
    nosing = 0.024
    pts = [
        (C.R_IN + 0.055, 0.0),
        (C.R_IN, 0.055),
        (C.R_IN, C.Z0 - nosing),
        (C.R_IN + nosing, C.Z0),
    ]
    for t in range(C.TIERS):
        r_next = C.R_IN + C.TREAD_DEPTH * (t + 1)
        z_t = C.Z0 + C.TIER_STEP_Z * t
        if t < C.TIERS - 1:
            z_next = C.Z0 + C.TIER_STEP_Z * (t + 1)
            pts.append((r_next, z_t))                  # tread meets riser
            pts.append((r_next, z_next - nosing))      # top of riser below nosing
            pts.append((r_next + nosing, z_next))      # next tread start behind nosing
        else:
            pts.append((C.R_OUT - 0.035, z_t))         # top tread to rear chamfer
            pts.append((C.R_OUT, z_t - 0.035))
            pts.append((C.R_OUT, 0.055))
            pts.append((C.R_OUT - 0.055, 0.0))
    return pts


def build_concrete(mats, structure_coll):
    profile = concrete_profile()
    seg = 48
    verts = []
    ring_index = []
    for k in range(seg + 1):
        theta = math.radians(C.THETA_START_DEG + (C.THETA_END_DEG - C.THETA_START_DEG) * k / seg)
        cs, sn = math.cos(theta), math.sin(theta)
        row = []
        for r, z in profile:
            row.append(len(verts))
            verts.append((r * cs, r * sn, z))
        ring_index.append(row)
    faces = []
    n = len(profile)
    for k in range(seg):
        a, b = ring_index[k], ring_index[k + 1]
        for j in range(n):
            j2 = (j + 1) % n
            faces.append((a[j], a[j2], b[j2], b[j]))
    faces.append(tuple(ring_index[0][j] for j in range(n)))       # start cap at -60 deg
    faces.append(tuple(ring_index[seg][j] for j in reversed(range(n))))  # end cap at +60 deg
    me = mesh_from_pydata(C.MESH_CONCRETE, verts, faces, [mats[C.MAT_CONCRETE]],
                          smooth=True, sharp_angle_deg=20.0, recalc=True)
    obj = bpy.data.objects.new(C.OBJ_CONCRETE, me)
    structure_coll.objects.link(obj)
    return obj


# ============================================================================ apron & plinth
def build_apron(mats, structure_coll):
    """Apron_Pitch: turf wedge + clay track band + painted markings in one mesh."""
    seg = 72
    half = math.radians(C.PITCH_ARC_HALF_DEG)
    thetas = [-half + 2.0 * half * k / seg for k in range(seg + 1)]
    r_mid, r_out, z_floor = C.TRACK_INNER_R, C.TRACK_OUTER_R, C.PLINTH_TOP_Z
    verts = []
    # ring vertex ids: apex top/bottom, inner ring top/bottom, outer ring top/bottom
    apex_t = len(verts); verts.append((0.0, 0.0, 0.0))
    apex_b = len(verts); verts.append((0.0, 0.0, z_floor))
    mid_t = []; mid_b = []; out_t = []; out_b = []
    for th in thetas:
        c, s = math.cos(th), math.sin(th)
        mid_t.append(len(verts)); verts.append((r_mid * c, r_mid * s, 0.0))
        mid_b.append(len(verts)); verts.append((r_mid * c, r_mid * s, z_floor))
        out_t.append(len(verts)); verts.append((r_out * c, r_out * s, 0.0))
        out_b.append(len(verts)); verts.append((r_out * c, r_out * s, z_floor))

    faces = []
    fmat = []
    # top: turf fan (0) and clay band (1)
    for k in range(seg):
        faces.append((apex_t, mid_t[k], mid_t[k + 1])); fmat.append(0)
        faces.append((mid_t[k], out_t[k], out_t[k + 1], mid_t[k + 1])); fmat.append(1)
        # bottom (hidden, sitting on the plinth top): reversed winding, downward
        faces.append((apex_b, mid_b[k + 1], mid_b[k])); fmat.append(0)
        faces.append((mid_b[k + 1], out_b[k + 1], out_b[k], mid_b[k])); fmat.append(1)
        # outer curved skirt of the clay band
        faces.append((out_t[k], out_b[k], out_b[k + 1], out_t[k + 1])); fmat.append(1)
    # straight side walls at +-half: apex->mid (turf) and mid->out (clay).
    # Winding is chosen so normals face away from the wedge (no recalc pass).
    for k, reverse in ((0, True), (seg, False)):
        q_turf = (apex_t, mid_t[k], mid_b[k], apex_b)
        q_clay = (mid_t[k], out_t[k], out_b[k], mid_b[k])
        faces.append(tuple(reversed(q_turf)) if reverse else q_turf); fmat.append(0)
        faces.append(tuple(reversed(q_clay)) if reverse else q_clay); fmat.append(1)

    # painted markings (z = MARKING_Z, normals +Z)
    z_m = C.MARKING_Z
    w2 = C.MARKING_WIDTH / 2.0
    # centre circle arc, clipped to the wedge edges at +-63.5 deg, 64 segments
    circle_seg = 64
    ring_in_t, ring_out_t = [], []
    for k in range(circle_seg + 1):
        a = -half + 2.0 * half * k / circle_seg
        c, s = math.cos(a), math.sin(a)
        ring_in_t.append(len(verts)); verts.append(((C.CENTRE_CIRCLE_R - w2) * c, (C.CENTRE_CIRCLE_R - w2) * s, z_m))
        ring_out_t.append(len(verts)); verts.append(((C.CENTRE_CIRCLE_R + w2) * c, (C.CENTRE_CIRCLE_R + w2) * s, z_m))
    for k in range(circle_seg):
        faces.append((ring_in_t[k], ring_out_t[k], ring_out_t[k + 1], ring_in_t[k + 1])); fmat.append(2)
    # centre spot: the spot disc clipped to the wedge, i.e. a 127-degree sector
    # of radius 0.15 m fanning from the apex over the same -63.5..+63.5 range
    spot_c = len(verts); verts.append((0.0, 0.0, z_m))
    spot_ring = []
    for k in range(12 + 1):
        a = -half + 2.0 * half * k / 12
        spot_ring.append(len(verts)); verts.append((C.CENTRE_SPOT_R * math.cos(a), C.CENTRE_SPOT_R * math.sin(a), z_m))
    for k in range(12):
        faces.append((spot_c, spot_ring[k], spot_ring[k + 1])); fmat.append(2)
    # halfway line along +X, split around the centre circle and centre spot
    line_spans = [(C.CENTRE_SPOT_R, C.CENTRE_CIRCLE_R - w2), (C.CENTRE_CIRCLE_R + w2, r_mid)]
    for r0, r1 in line_spans:
        a = len(verts)
        verts.extend([(r0, -w2, z_m), (r1, -w2, z_m), (r1, w2, z_m), (r0, w2, z_m)])
        faces.append((a, a + 1, a + 2, a + 3)); fmat.append(2)

    me = mesh_from_pydata(C.MESH_APRON, verts, faces,
                          [mats[C.MAT_TURF], mats[C.MAT_TRACK], mats[C.MAT_PAINT]],
                          face_materials=fmat, smooth=False, sharp_angle_deg=None, recalc=False)
    obj = bpy.data.objects.new(C.OBJ_APRON, me)
    structure_coll.objects.link(obj)
    return obj


def build_plinth(mats, structure_coll):
    """Apron_Plinth: dark annular-wedge base slab with a chamfered rim."""
    seg = 88
    half = math.radians(C.PLINTH_ARC_HALF_DEG)
    thetas = [-half + 2.0 * half * k / seg for k in range(seg + 1)]
    z_top, z_bot, r_out, chamfer = C.PLINTH_TOP_Z, C.PLINTH_BOTTOM_Z, C.PLINTH_R, 0.06
    r_cham = r_out - chamfer
    verts = []
    apex_t = len(verts); verts.append((0.0, 0.0, z_top))
    apex_b = len(verts); verts.append((0.0, 0.0, z_bot))
    ring_top, ring_cham, ring_bot = [], [], []
    for th in thetas:
        c, s = math.cos(th), math.sin(th)
        ring_top.append(len(verts)); verts.append((r_cham * c, r_cham * s, z_top))
        ring_cham.append(len(verts)); verts.append((r_out * c, r_out * s, z_top - chamfer))
        ring_bot.append(len(verts)); verts.append((r_out * c, r_out * s, z_bot))
    faces = []
    for k in range(seg):
        faces.append((apex_t, ring_top[k], ring_top[k + 1]))                    # top
        faces.append((ring_top[k], ring_cham[k], ring_cham[k + 1], ring_top[k + 1]))  # chamfer
        faces.append((ring_cham[k], ring_bot[k], ring_bot[k + 1], ring_cham[k + 1]))  # outer wall
        faces.append((apex_b, ring_bot[k + 1], ring_bot[k]))                    # bottom
    # straight radial side walls: apex -> top -> cham -> bottom (closed 5-gon with apex top/bottom)
    for k in (0, seg):
        faces.append((apex_t, apex_b, ring_bot[k], ring_cham[k], ring_top[k]))
    me = mesh_from_pydata(C.MESH_PLINTH, verts, faces, [mats[C.MAT_PLINTH]],
                          smooth=True, sharp_angle_deg=20.0, recalc=True)
    obj = bpy.data.objects.new(C.OBJ_PLINTH, me)
    structure_coll.objects.link(obj)
    return obj


# ============================================================================ instances
def build_instances(source_coll, seats_coll):
    count = 0
    for name, tier, seat in C.iter_seats():
        section = C.section_for_seat(seat)
        theta = C.seat_theta_deg(seat)
        radius = C.seat_radius(tier)
        z = C.seat_z(tier)
        th = math.radians(theta)
        empty = bpy.data.objects.new(name, None)
        empty.empty_display_type = "PLAIN_AXES"
        empty.empty_display_size = 0.22
        empty.location = (radius * math.cos(th), radius * math.sin(th), z)
        empty.rotation_mode = "XYZ"
        empty.rotation_euler = (0.0, 0.0, th - math.pi / 2.0)
        empty.scale = (1.0, 1.0, 1.0)
        empty.instance_type = "COLLECTION"
        empty.instance_collection = source_coll
        # ---- object-level section properties (the seat material reads color)
        empty["section"] = section["key"]
        empty["section_index"] = int(section["index"])
        empty["section_name"] = section["name"]
        empty["section_color"] = section["hex"]
        empty["section_color_linear"] = [float(v) for v in section["linear"]]
        empty["tier"] = int(tier)
        empty["seat_in_tier"] = int(seat)
        empty["theta_deg"] = float(theta)
        empty["radius_m"] = float(radius)
        empty["tread_z_m"] = float(z)
        empty.color = (section["linear"][0], section["linear"][1], section["linear"][2], 1.0)
        seats_coll.objects.link(empty)
        count += 1
    return count


# ============================================================================ studio
def _aim(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _sun(name, beam, energy, colour, angle_rad, studio_coll):
    data = bpy.data.lights.new(name, "SUN")
    data.energy = energy
    data.color = colour
    data.angle = angle_rad
    obj = bpy.data.objects.new(name, data)
    obj.location = (0, 0, 30)
    obj.rotation_euler = Vector(beam).normalized().to_track_quat("-Z", "Y").to_euler()
    studio_coll.objects.link(obj)
    return obj


def _area(name, location, target, size, energy, colour, studio_coll):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "SQUARE"
    data.size = size
    data.energy = energy
    data.color = colour
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    _aim(obj, target)
    studio_coll.objects.link(obj)
    return obj


def _camera(name, location, target, lens_mm, studio_coll, res_x, res_y, exposure, ortho_scale=None):
    data = bpy.data.cameras.new(name)
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    else:
        data.type = "PERSP"
        data.lens = lens_mm
        data.sensor_width = 36.0
    data.clip_start = 0.2
    data.clip_end = 400.0
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    _aim(obj, target)
    obj["res_x"] = int(res_x)
    obj["res_y"] = int(res_y)
    obj["exposure"] = float(exposure)
    if lens_mm and ortho_scale is None:
        obj["lens_mm"] = float(lens_mm)
    studio_coll.objects.link(obj)
    return obj


def build_studio(studio_coll, cameras):
    scene = bpy.context.scene
    world = bpy.data.worlds.new("World_StadiumDusk")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.016, 0.024, 0.050, 1.0)
    bg.inputs["Strength"].default_value = 0.55
    world.color = (0.014, 0.021, 0.042)
    scene.world = world

    lights = {}
    lights["Sun_Key"] = _sun("Sun_Key", (0.72, 0.12, -0.68), 3.8, (1.0, 0.90, 0.78), 0.035, studio_coll)
    lights["Sun_Rim"] = _sun("Sun_Rim", (-0.62, -0.20, -0.76), 1.5, (0.70, 0.82, 1.0), 0.03, studio_coll)
    lights["Area_Fill"] = _area("Area_Fill", (-18.0, -42.0, 26.0), (16.0, 0.0, 2.5), 26.0, 18000.0, (0.70, 0.82, 1.0), studio_coll)
    lights["Area_WarmKick"] = _area("Area_WarmKick", (22.0, 34.0, 16.0), (18.0, 0.0, 2.4), 18.0, 7500.0, (1.0, 0.72, 0.50), studio_coll)

    # ---- Cam_Hero (1600 x 1000): elevated three-quarter from the open side
    cameras["Cam_Hero"] = _camera("Cam_Hero", C.HERO_CAMERA_LOCATION, C.HERO_TARGET, C.HERO_LENS_MM,
                                  studio_coll, *C.CAMERAS["Cam_Hero"])

    # ---- Cam_Top (1600 x 1000): orthographic plan, rotated 90 degrees so the
    # 120-degree sweep runs across the landscape frame and the apex sits at bottom
    top = _camera("Cam_Top", (15.075, 0.0, 80.0), (15.075, 0.0, 0.0), None,
                  studio_coll, *C.CAMERAS["Cam_Top"], ortho_scale=61.0)
    top.rotation_euler = (0.0, 0.0, -math.pi / 2.0)
    cameras["Cam_Top"] = top

    # ---- Cam_Seat (1600 x 1000): close-up of instance Seat_T01_S20 (orange, centre section)
    hero_seat_tier, hero_seat_index = 1, 20
    seat_loc = Vector(C.seat_location(hero_seat_tier, hero_seat_index))
    theta = math.radians(C.seat_theta_deg(hero_seat_index))
    fwd = Vector((-math.cos(theta), -math.sin(theta), 0.0))           # toward arc centre
    side = Vector((-math.sin(theta), math.cos(theta), 0.0))           # tangent
    seat_target = seat_loc + fwd * 0.02 + Vector((0.0, 0.0, 0.43))
    seat_cam_loc = seat_loc + fwd * 3.25 + side * 0.78 + Vector((0.0, 0.0, 0.86))
    seat_cam = _camera("Cam_Seat", seat_cam_loc, seat_target, 55.0, studio_coll, *C.CAMERAS["Cam_Seat"])
    seat_cam.data.dof.use_dof = True
    seat_cam.data.dof.focus_object = bpy.data.objects[C.seat_name(hero_seat_tier, hero_seat_index)]
    seat_cam.data.dof.aperture_fstop = 2.2
    seat_cam.data.dof.aperture_blades = 7
    seat_cam["subject"] = C.seat_name(hero_seat_tier, hero_seat_index)
    cameras["Cam_Seat"] = seat_cam

    # ---- Cam_Low (1600 x 1000): symmetric low front view from outside the apex,
    # showing the whole 120-degree sweep in three colour blocks
    low = _camera("Cam_Low", (-13.5, -2.5, 1.55), (20.8, 0.5, 2.9), 20.5,
                  studio_coll, *C.CAMERAS["Cam_Low"])
    cameras["Cam_Low"] = low

    # ---- Cam_Rise (1600 x 1000): low wide angle skimming diagonally across the
    # tiers from the track, rows climbing from left to right
    rise = _camera("Cam_Rise", (4.2, -8.2, 1.0), (21.4, 8.8, 2.9), 23.0,
                   studio_coll, *C.CAMERAS["Cam_Rise"])
    cameras["Cam_Rise"] = rise

    scene.camera = cameras["Cam_Hero"]
    return lights, world


# ============================================================================ main
def configure_scene():
    scene = bpy.context.scene
    scene.name = C.SCENE_NAME
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as exc:  # pragma: no cover
        print("denoiser:", exc)
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 2
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = 0.0
    scene.render.resolution_x = C.CAMERAS["Cam_Hero"][0]
    scene.render.resolution_y = C.CAMERAS["Cam_Hero"][1]
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 1
    scene.frame_set(1)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    configure_scene()
    scene = bpy.context.scene
    master = scene.collection

    mats = make_materials()
    source_coll, seat_obj = build_seat_source(mats, master)

    seats_coll = new_collection(C.COLL_SEATS, master)
    structure_coll = new_collection(C.COLL_STRUCTURE, master)
    studio_coll = new_collection(C.COLL_STUDIO, master)

    concrete = build_concrete(mats, structure_coll)
    apron = build_apron(mats, structure_coll)
    plinth = build_plinth(mats, structure_coll)
    instance_count = build_instances(source_coll, seats_coll)
    cameras = {}
    build_studio(studio_coll, cameras)

    # ---- sanity before saving
    seat_obj.data.calc_loop_triangles()
    tris_seat = len(seat_obj.data.loop_triangles)
    assert instance_count == C.INSTANCE_COUNT, instance_count
    assert tris_seat <= 600, tris_seat
    assert source_coll.name not in {c.name for c in scene.collection.children_recursive}, "Seat_Source linked to scene"
    dims = seat_obj.dimensions
    print(f"SEAT_SOURCE tris={tris_seat} verts={len(seat_obj.data.vertices)} dims=({dims.x:.4f}, {dims.y:.4f}, {dims.z:.4f})")
    for obj in (concrete, apron, plinth):
        obj.data.calc_loop_triangles()
        print(f"STRUCTURE {obj.name} tris={len(obj.data.loop_triangles)} verts={len(obj.data.vertices)}")
    print("INSTANCES", instance_count, "SECTION_COUNTS", C.section_counts())
    print("MESH_DATABLOCKS", [m.name for m in bpy.data.meshes])

    os.makedirs(os.path.dirname(C.BLEND_PATH), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=C.BLEND_PATH, check_existing=False)
    print("SAVED", C.BLEND_PATH)


if __name__ == "__main__":
    main()
