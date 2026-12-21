"""Build a stylized low-poly dungeon diorama with a dragon guarding a pot of gold."""
import bpy
import bmesh
import math
import random
from math import sin, cos, pi, sqrt, atan2
from mathutils import Vector, Matrix, Euler, Quaternion

from pathlib import Path


def use_cycles_gpu():
    """Render and bake on the Metal GPU when available, falling back to CPU."""
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(device.type == "METAL" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


ROOT = Path(__file__).resolve().parent.parent
SCENE_FILE = str(ROOT / "scene.blend")
RENDER_FILE = str(ROOT / "renders" / "hero.png")
rng = random.Random(261219)
Z = Vector((0, 0, 1))
X = Vector((1, 0, 0))
Y = Vector((0, 1, 0))


# ----------------------------------------------------------------------------
# Materials
# ----------------------------------------------------------------------------
def hex_lin(h):
    h = h.lstrip("#")
    vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)


def make_mat(name, hexcol, metallic=0.0, rough=0.65, emission=None, emit_strength=0.0,
             alpha=1.0, coat=0.0, transmission=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    col = hex_lin(hexcol)
    bs = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bs.inputs["Base Color"].default_value = (*col, 1.0)
    bs.inputs["Metallic"].default_value = metallic
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Coat Weight"].default_value = coat
    bs.inputs["Transmission Weight"].default_value = transmission
    bs.inputs["IOR"].default_value = ior
    if emission:
        bs.inputs["Emission Color"].default_value = (*hex_lin(emission), 1.0)
        bs.inputs["Emission Strength"].default_value = emit_strength
    m.diffuse_color = (*col, 1.0)
    return m


def make_emit_mat(name, hexcol, strength):
    """Pure emission shader, so an object's color is not washed out by nearby lights."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    col = hex_lin(hexcol)
    em.inputs["Color"].default_value = (*col, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    m.diffuse_color = (*col, 1.0)
    return m


def setup_materials():
    M = {}
    # Stone / architecture
    for key, col, rough in [
        ("basalt", "#1b232d", 0.82), ("basalt_hi", "#252f3c", 0.8),
        ("plinth", "#283340", 0.8), ("plinth_hi", "#334050", 0.78),
        ("floor_grout", "#1e2731", 0.85), ("wall_core", "#232d39", 0.88),
        ("tile_a", "#4f5f6f", 0.72), ("tile_b", "#465668", 0.74),
        ("tile_c", "#586776", 0.7), ("tile_d", "#3d4a59", 0.76),
        ("tile_e", "#56615f", 0.75), ("tile_warm", "#65686c", 0.72),
        ("wall_a", "#4a5969", 0.78), ("wall_b", "#536475", 0.76),
        ("wall_c", "#5d6e7e", 0.74), ("wall_d", "#41505f", 0.8),
        ("wall_e", "#64707b", 0.76), ("sidewall_a", "#3f4f60", 0.79),
        ("sidewall_b", "#485869", 0.76), ("sidewall_c", "#526273", 0.74),
        ("arch_a", "#7b8997", 0.68), ("arch_b", "#6c7b8b", 0.7),
        ("arch_c", "#8895a1", 0.66), ("arch_d", "#607080", 0.72),
        ("pillar_a", "#5f7081", 0.72), ("pillar_b", "#6b7b8b", 0.7),
        ("pillar_c", "#516273", 0.75),
        ("rubble_a", "#485666", 0.8), ("rubble_b", "#596673", 0.78),
        ("moss", "#3d563b", 0.85), ("moss_hi", "#4b6642", 0.84),
    ]:
        M[key] = make_mat(key, col, rough=rough)

    # Metals / wood / cloth
    M["iron"] = make_mat("iron", "#20262e", metallic=0.78, rough=0.42)
    M["iron_hi"] = make_mat("iron_hi", "#3a4350", metallic=0.8, rough=0.35)
    M["bronze"] = make_mat("bronze", "#9a6d2e", metallic=0.85, rough=0.34)
    M["steel"] = make_mat("steel", "#a8b9c8", metallic=0.9, rough=0.23)
    M["steel_hi"] = make_mat("steel_hi", "#d5e2ec", metallic=0.92, rough=0.18)
    M["steel_dark"] = make_mat("steel_dark", "#5b6d7c", metallic=0.85, rough=0.3)
    M["gold"] = make_mat("gold", "#ffc43a", metallic=0.9, rough=0.27)
    M["gold_hi"] = make_mat("gold_hi", "#ffdf72", metallic=0.88, rough=0.21)
    M["gold_mid"] = make_mat("gold_mid", "#e7a321", metallic=0.88, rough=0.3)
    M["gold_deep"] = make_mat("gold_deep", "#b37412", metallic=0.85, rough=0.35)
    M["gold_dark"] = make_mat("gold_dark", "#7c4c0d", metallic=0.8, rough=0.4)
    M["wood"] = make_mat("wood", "#5b3a22", rough=0.75)
    M["wood_light"] = make_mat("wood_light", "#7b5230", rough=0.7)
    M["wood_dark"] = make_mat("wood_dark", "#3a2718", rough=0.8)
    M["leather"] = make_mat("leather", "#4a201d", rough=0.72)
    M["leather_hi"] = make_mat("leather_hi", "#6d2f27", rough=0.68)
    M["cloth_crimson"] = make_mat("cloth_crimson", "#7c1f30", rough=0.82)
    M["cloth_dark"] = make_mat("cloth_dark", "#4d1220", rough=0.86)
    M["cloth_hi"] = make_mat("cloth_hi", "#9d2e3e", rough=0.8)

    # Fire / magic
    M["flame_outer"] = make_emit_mat("flame_outer", "#ff3a00", 0.68)
    M["flame_mid"] = make_emit_mat("flame_mid", "#ff7d0a", 1.1)
    M["flame_core"] = make_emit_mat("flame_core", "#ffdc66", 1.85)
    M["flame_outer_hi"] = make_emit_mat("flame_outer_hi", "#ff5a08", 0.9)
    M["ember"] = make_emit_mat("ember", "#ff5e0a", 1.0)
    M["portal"] = make_mat("portal", "#0b2635", rough=0.5, emission="#125979", emit_strength=0.75)
    M["portal_glow"] = make_mat("portal_glow", "#1a5770", rough=0.45, emission="#2b9bca", emit_strength=1.7)
    M["rune"] = make_mat("rune", "#e7a030", rough=0.45, emission="#ffb23f", emit_strength=2.8)
    M["keystone_rune"] = make_mat("keystone_rune", "#2c84a8", rough=0.35, emission="#36aee6", emit_strength=3.0)
    M["gem_ruby"] = make_mat("gem_ruby", "#c41f42", metallic=0.15, rough=0.12, emission="#ff234a", emit_strength=0.65)
    M["gem_sapphire"] = make_mat("gem_sapphire", "#1f5fd6", metallic=0.15, rough=0.12, emission="#2d79ff", emit_strength=0.65)
    M["gem_emerald"] = make_mat("gem_emerald", "#12b87a", metallic=0.15, rough=0.12, emission="#17e69a", emit_strength=0.6)
    M["gem_amethyst"] = make_mat("gem_amethyst", "#8447d9", metallic=0.15, rough=0.12, emission="#a568ff", emit_strength=0.6)

    # Dragon
    M["scale_mid"] = make_mat("scale_mid", "#17806a", rough=0.44, coat=0.15)
    M["scale_light"] = make_mat("scale_light", "#29a98b", rough=0.42, coat=0.15)
    M["scale_dark"] = make_mat("scale_dark", "#0f5652", rough=0.48, coat=0.1)
    M["scale_deep"] = make_mat("scale_deep", "#0b3a43", rough=0.5)
    M["scale_deepest"] = make_mat("scale_deepest", "#082b34", rough=0.52)
    M["belly"] = make_mat("belly", "#d39539", rough=0.46, coat=0.1)
    M["belly_light"] = make_mat("belly_light", "#edba57", rough=0.44, coat=0.1)
    M["belly_dark"] = make_mat("belly_dark", "#a66b28", rough=0.5)
    M["membrane_a"] = make_mat("membrane_a", "#551218", rough=0.64)
    M["membrane_b"] = make_mat("membrane_b", "#6d1a1b", rough=0.62)
    M["membrane_c"] = make_mat("membrane_c", "#84251c", rough=0.6)
    M["membrane_d"] = make_mat("membrane_d", "#3a0c13", rough=0.66)
    M["horn"] = make_mat("horn", "#e7cf9a", rough=0.42)
    M["horn_light"] = make_mat("horn_light", "#f7e8bf", rough=0.38)
    M["horn_dark"] = make_mat("horn_dark", "#b28e58", rough=0.48)
    M["spike"] = make_mat("spike", "#dfa84a", rough=0.4, coat=0.1)
    M["claw"] = make_mat("claw", "#f1ddaf", rough=0.36)
    M["eye"] = make_mat("eye", "#ffb100", rough=0.2, emission="#ffb000", emit_strength=7.0)
    M["pupil"] = make_mat("pupil", "#0b0b0b", rough=0.3)
    M["mouth"] = make_mat("mouth", "#5c1420", rough=0.6)
    M["teeth"] = make_mat("teeth", "#f6ead0", rough=0.34)

    # Ground
    M["ground"] = make_mat("ground", "#050b13", rough=0.92)
    return M


# ----------------------------------------------------------------------------
# Geometry helpers
# ----------------------------------------------------------------------------
def get_coll(name):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return c


def mesh_obj(name, verts, faces, mats, coll, face_mats=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.update(calc_edges=True)
    for m in mats:
        mesh.materials.append(m)
    if face_mats is not None:
        for p, idx in zip(mesh.polygons, face_mats):
            p.material_index = int(idx)
            p.use_smooth = False
    else:
        for p in mesh.polygons:
            p.use_smooth = False
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return obj


def tri_normal(pts):
    n = Vector((0, 0, 0))
    for i in range(1, len(pts) - 1):
        n += (pts[i] - pts[0]).cross(pts[i + 1] - pts[0])
    if n.length < 1e-9:
        return Vector((0, 0, 1))
    return n.normalized()


def choose_mat(mats, weights=None, r=None):
    if len(mats) == 1:
        return 0
    if weights is None:
        weights = [1.0] * len(mats)
    if len(weights) != len(mats):
        weights = ([float(w) for w in weights] + [1.0] * len(mats))[:len(mats)]
    return (r or rng).choices(range(len(mats)), weights=weights)[0]


def obb(name, center, size, mats, coll, rot=(0, 0, 0), R=None, jitter=0.0, r=None,
        weights=None, face_variation=False):
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    if R is None:
        R = Euler(rot, "XYZ").to_matrix()
    c = Vector(center)
    half = Vector(size) * 0.5
    local = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
             (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    verts = []
    for sx, sy, sz in local:
        p = Vector((sx * half.x, sy * half.y, sz * half.z))
        if jitter:
            p += Vector((r.uniform(-jitter, jitter), r.uniform(-jitter, jitter) * 0.6,
                         r.uniform(-jitter, jitter)))
        verts.append(c + R @ p)
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if face_variation and len(mats) > 1:
        fm = [choose_mat(mats, weights, r) for _ in faces]
    else:
        fm = [choose_mat(mats, weights, r)] * 6
    return mesh_obj(name, verts, faces, mats, coll, fm)


def ico(name, loc, scale, mats, coll, subdiv=2, basis=None, r=None, weights=None, jitter=0.0):
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    if isinstance(scale, (int, float)):
        scale = (scale, scale, scale)
    s = Vector(scale)
    if basis is None:
        s_axis, u_axis, f_axis = X, Y, Z
    else:
        s_axis, u_axis, f_axis = [Vector(a) for a in basis]
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    verts = []
    for v in bm.verts:
        p = v.co.copy()
        if jitter:
            p += Vector((r.uniform(-jitter, jitter), r.uniform(-jitter, jitter), r.uniform(-jitter, jitter)))
        world = Vector(loc) + s_axis * (p.x * s.x) + u_axis * (p.y * s.y) + f_axis * (p.z * s.z)
        verts.append(world)
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    fm = [choose_mat(mats, weights, r) for _ in faces]
    bm.free()
    return mesh_obj(name, verts, faces, mats, coll, fm)


def tube(name, pts, radii, mats, coll, sides=8, r=None, jitter=0.05, cap=True, mat_fn=None,
         twist=0.0, weights=None):
    """Low-poly tube along a polyline with parallel-transport frames. Triangle faceted."""
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if isinstance(radii, (int, float)):
        radii = [radii] * n
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized())
    ref = Z if abs(tangents[0].z) < 0.9 else Y
    nv = (ref - tangents[0] * ref.dot(tangents[0])).normalized()
    frames = []
    for i in range(n):
        if i > 0:
            q = tangents[i - 1].rotation_difference(tangents[i])
            nv = q @ nv
            nv = (nv - tangents[i] * nv.dot(tangents[i])).normalized()
        bv = tangents[i].cross(nv).normalized()
        frames.append((nv.copy(), bv.copy()))
    verts = []
    jit = []
    for i in range(n):
        nv_i, bv_i = frames[i]
        twist_i = twist * i
        for j in range(sides):
            a = 2 * pi * j / sides + twist_i
            rr = radii[i] * (1.0 + r.uniform(-jitter, jitter))
            verts.append(pts[i] + (nv_i * cos(a) + bv_i * sin(a)) * rr)
            jit.append((i, j))
    faces = []
    fm = []
    for i in range(n - 1):
        for j in range(sides):
            j2 = (j + 1) % sides
            a = i * sides + j
            b = i * sides + j2
            c = (i + 1) * sides + j2
            d = (i + 1) * sides + j
            if (i + j) % 2 == 0:
                tris = [(a, b, c), (a, c, d)]
            else:
                tris = [(a, b, d), (b, c, d)]
            for tri in tris:
                faces.append(tri)
                if mat_fn is not None:
                    p = [verts[k] for k in tri]
                    fm.append(mat_fn((p[0] + p[1] + p[2]) / 3.0, tri_normal(p), i))
                else:
                    fm.append(choose_mat(mats, weights, r))
    if cap:
        c0 = len(verts)
        verts.append(pts[0])
        for j in range(sides):
            faces.append((c0, (j + 1) % sides, j))
            fm.append(0)
        c1 = len(verts)
        verts.append(pts[-1])
        base = (n - 1) * sides
        for j in range(sides):
            faces.append((c1, base + j, base + (j + 1) % sides))
            fm.append(0)
    return mesh_obj(name, verts, faces, mats, coll, fm)


def spike(name, base, tip, radius, mats, coll, sides=4, r=None, weights=None):
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    base = Vector(base)
    tip = Vector(tip)
    d = tip - base
    if d.length < 1e-6:
        return None
    dn = d.normalized()
    ref = Z if abs(dn.z) < 0.9 else X
    nv = (ref - dn * ref.dot(dn)).normalized()
    bv = dn.cross(nv).normalized()
    verts = []
    for j in range(sides):
        a = 2 * pi * j / sides
        rr = radius * (1.0 + r.uniform(-0.07, 0.07))
        verts.append(base + (nv * cos(a) + bv * sin(a)) * rr)
    apex_i = len(verts)
    verts.append(tip)
    faces = [(j, (j + 1) % sides, apex_i) for j in range(sides)]
    faces.append(tuple(range(sides - 1, -1, -1)))
    fm = [choose_mat(mats, weights, r) for _ in range(sides)] + [0]
    return mesh_obj(name, verts, faces, mats, coll, fm)


def lathe(name, center, profile, sides, mats, coll, r=None, jitter=0.0, mat_fn=None, weights=None,
          angle_offset=0.0):
    """Revolve profile [(z, radius), ...] around Z at center=(x,y,z)."""
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    center = Vector(center)
    verts = []
    for (z, rad) in profile:
        for j in range(sides):
            a = 2 * pi * j / sides + angle_offset
            rr = rad * (1.0 + r.uniform(-jitter, jitter)) if rad > 0 else 0.0
            verts.append(center + Vector((cos(a) * rr, sin(a) * rr, z)))
    faces = []
    fm = []
    R = len(profile)
    for i in range(R - 1):
        for j in range(sides):
            j2 = (j + 1) % sides
            a = i * sides + j
            b = i * sides + j2
            c = (i + 1) * sides + j2
            d = (i + 1) * sides + j
            if (i + j) % 2 == 0:
                tris = [(a, b, c), (a, c, d)]
            else:
                tris = [(a, b, d), (b, c, d)]
            for tri in tris:
                faces.append(tri)
                if mat_fn is not None:
                    p = [verts[k] for k in tri]
                    fm.append(mat_fn(i, (p[0] + p[1] + p[2]) / 3.0, tri_normal(p)))
                else:
                    fm.append(choose_mat(mats, weights, r))
    # bottom cap
    faces.append(tuple(range(sides - 1, -1, -1)))
    fm.append(0)
    # top cap
    base = (R - 1) * sides
    faces.append(tuple(base + j for j in range(sides)))
    fm.append(0)
    return mesh_obj(name, verts, faces, mats, coll, fm)


def xz_prism(name, poly, y_front, y_back, mats, coll, r=None, weights=None, mat_front=0, mat_side=None):
    r = r or rng
    if not isinstance(mats, (list, tuple)):
        mats = [mats]
    pts = [Vector((x, z, 0)) for x, z in poly]
    area = 0.0
    for i in range(len(poly)):
        area += poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
    if area < 0:
        poly = list(reversed(poly))
    n = len(poly)
    verts = [Vector((x, y_front, z)) for x, z in poly] + [Vector((x, y_back, z)) for x, z in poly]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    fm = [mat_front, mat_front]
    for i in range(n):
        i2 = (i + 1) % n
        faces.append((i2, i, n + i, n + i2))
        fm.append(mat_side if mat_side is not None else 0)
    return mesh_obj(name, verts, faces, mats, coll, fm)


def cyl_coin(name, loc, radius, thick, rot, mats, coll, sides=8):
    """mats = [cap_mat, side_mat]"""
    R = Euler(rot, "XYZ").to_matrix()
    c = Vector(loc)
    verts = []
    for zz in (-thick * 0.5, thick * 0.5):
        for j in range(sides):
            a = 2 * pi * j / sides
            verts.append(c + R @ Vector((radius * cos(a), radius * sin(a), zz)))
    faces = []
    fm = []
    for j in range(sides):
        j2 = (j + 1) % sides
        faces.append((j, j2, sides + j2, sides + j))
        fm.append(1)
    faces.append(tuple(range(sides - 1, -1, -1)))
    fm.append(0)
    faces.append(tuple(sides + j for j in range(sides)))
    fm.append(0)
    return mesh_obj(name, verts, faces, mats, coll, fm)


def add_light(name, kind, loc, energy, color, coll, size=1.0, radius=0.25, rot=(0, 0, 0), spot_size=None):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = color
    if kind == "AREA":
        data.size = size
    if kind in ("POINT", "SPOT"):
        data.shadow_soft_size = radius
    if kind == "SPOT" and spot_size is not None:
        data.spot_size = spot_size
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    obj.rotation_euler = rot
    coll.objects.link(obj)
    return obj


# ----------------------------------------------------------------------------
# Scene reset + build
# ----------------------------------------------------------------------------
def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.node_groups):
        for item in list(block):
            block.remove(item)


def build_platform(M):
    col = get_coll("01 • Diorama Base")
    out = [(-4.55, -3.12), (-3.72, -3.52), (3.74, -3.52), (4.66, -2.76),
           (4.82, 2.48), (3.78, 3.38), (-3.78, 3.38), (-4.78, 2.48)]

    def scaled(pts, s, dx=0.0, dy=0.0):
        return [(x * s + dx, y * s + dy) for x, y in pts]

    def extrude_outline(name, pts, z0, z1, mats, weights, jitter=0.0):
        n = len(pts)
        sr = random.Random(hash(name) & 0xffff)
        bottom = [Vector((x + sr.uniform(-jitter, jitter), y + sr.uniform(-jitter, jitter), z0)) for x, y in pts]
        top = [Vector((x + sr.uniform(-jitter, jitter), y + sr.uniform(-jitter, jitter), z1)) for x, y in pts]
        verts = bottom + top
        faces = []
        fm = []
        for i in range(n):
            i2 = (i + 1) % n
            # split side into two triangles for low-poly facets
            faces.append((i2, i, n + i))
            fm.append(choose_mat(mats, weights, sr))
            faces.append((i2, n + i, n + i2))
            fm.append(choose_mat(mats, weights, sr))
        faces.append(tuple(range(n - 1, -1, -1)))
        fm.append(0)
        faces.append(tuple(n + i for i in range(n)))
        fm.append(1 if len(mats) > 1 else 0)
        return mesh_obj(name, verts, faces, mats, col, fm)

    extrude_outline("Base_Bottom_Plinth", scaled(out, 1.025, 0, 0), -0.76, -0.44,
                    [M["basalt"], M["basalt_hi"], M["basalt"]], [6, 3, 2], jitter=0.025)
    extrude_outline("Base_Main_Slab", scaled(out, 1.0, 0, 0), -0.46, -0.13,
                    [M["plinth"], M["plinth_hi"], M["basalt_hi"]], [4, 4, 2], jitter=0.018)
    extrude_outline("Floor_Foundation", scaled(out, 0.985, 0, 0), -0.15, 0.006,
                    [M["wall_d"], M["floor_grout"], M["tile_d"]], [4, 2, 1], jitter=0.012)

    # Tile grid
    tiles = get_coll("02 • Flagstones & Runes")
    xb = [-4.48, -3.2, -1.92, -0.64, 0.64, 1.92, 3.2, 4.48]
    yb = [-3.1, -1.9, -0.7, 0.5, 1.68, 2.85]
    tile_mats = [M["tile_a"], M["tile_b"], M["tile_c"], M["tile_d"], M["tile_e"], M["tile_warm"]]
    weights = [3.2, 2.7, 2.2, 1.4, 1.0, 0.9]
    r = random.Random(551)
    inside_pts = scaled(out, 0.97, 0, 0)

    def inside_poly(x, y, poly):
        c = False
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1):
                c = not c
        return c

    gap = 0.028
    tile_top_map = {}
    for ix in range(len(xb) - 1):
        for iy in range(len(yb) - 1):
            x0, x1 = xb[ix] + gap, xb[ix + 1] - gap
            y0, y1 = yb[iy] + gap, yb[iy + 1] - gap
            corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            if not all(inside_poly(px, py, inside_pts) for px, py in corners):
                # at clipped corners, allow if center clearly inside and shrink tile quad irregularly
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                if not inside_poly(cx, cy, scaled(out, 0.9, 0, 0)):
                    continue
                corners = [(cx + (px - cx) * 0.8, cy + (py - cy) * 0.8) for px, py in corners]
            topz = 0.058 + r.uniform(-0.011, 0.017)
            tile_top_map[(ix, iy)] = topz
            cxy = [(px + r.uniform(-0.016, 0.016), py + r.uniform(-0.016, 0.016)) for px, py in corners]
            verts = [Vector((px, py, 0.008)) for px, py in cxy] + [Vector((px, py, topz + r.uniform(-0.006, 0.006))) for px, py in cxy]
            faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
            mat = tile_mats[r.choices(range(len(tile_mats)), weights=weights)[0]]
            mat2 = tile_mats[r.choices(range(len(tile_mats)), weights=weights)[0]]
            fm = [0, 0, 1, 1, 1, 1]
            mesh_obj("Flagstone_%d_%d" % (ix + 1, iy + 1), verts, faces, [mat, mat2], tiles, fm)

    # Cracks on floor (thin dark strips)
    cracks = [
        [(0.95, -2.62), (1.25, -2.15), (1.05, -1.62), (1.38, -1.1)],
        [(2.55, -0.95), (2.95, -0.55), (2.82, 0.02), (3.25, 0.42)],
        [(-3.5, -1.55), (-3.05, -1.2), (-3.18, -0.68), (-2.78, -0.34)],
        [(-2.4, -2.55), (-2.02, -2.25), (-2.12, -1.9)],
        [(0.55, 1.52), (0.95, 1.72), (1.15, 2.28)],
        [(-2.55, 0.12), (-2.15, 0.38), (-2.05, 0.86), (-2.32, 1.25)],
        [(1.82, 0.58), (2.15, 0.78), (2.55, 0.65)],
        [(-1.15, 1.62), (-0.82, 1.95), (-0.9, 2.38)],
    ]
    for ci, path in enumerate(cracks):
        pts = [Vector((p[0], p[1])) for p in path]
        sv, sf = [], []
        for i, p in enumerate(pts):
            if i == 0:
                d = pts[1] - pts[0]
            elif i == len(pts) - 1:
                d = pts[-1] - pts[-2]
            else:
                d = pts[i + 1] - pts[i - 1]
            d.normalize()
            nrm = Vector((-d.y, d.x))
            w = 0.021 * (1.0 - 0.3 * i / max(1, len(pts) - 1))
            sv += [Vector((p.x + nrm.x * w, p.y + nrm.y * w, 0.083)), Vector((p.x - nrm.x * w, p.y - nrm.y * w, 0.083))]
        for i in range(len(pts) - 1):
            a = 2 * i
            sf.append((a, a + 2, a + 3, a + 1))
        mesh_obj("Floor_Crack_%02d" % (ci + 1), sv, sf, [M["floor_grout"]], tiles)

    return out, tile_top_map


def build_rune_circle(M, center, radius):
    coll = get_coll("02 • Flagstones & Runes")
    cx, cy = center
    n = 22
    z = 0.088
    seg = 2 * pi / n
    for i in range(n):
        if i in (0, 7, 8, 15):
            continue
        a0 = i * seg + 0.035
        a1 = (i + 1) * seg - 0.035
        w = 0.036
        r0, r1 = radius - w, radius + w
        verts = [Vector((cx + cos(a0) * r0, cy + sin(a0) * r0, z)),
                 Vector((cx + cos(a0) * r1, cy + sin(a0) * r1, z)),
                 Vector((cx + cos(a1) * r1, cy + sin(a1) * r1, z)),
                 Vector((cx + cos(a1) * r0, cy + sin(a1) * r0, z))]
        mesh_obj("Rune_Ring_%02d" % (i + 1), verts, [(0, 1, 2, 3)], [M["rune"]], coll)
    # diamond runes around the outer ring
    for i in range(8):
        a = i * pi / 4 + pi / 8
        rr = radius + 0.12
        c = Vector((cx + cos(a) * rr, cy + sin(a) * rr, z))
        tang = Vector((-sin(a), cos(a), 0))
        rad = Vector((cos(a), sin(a), 0))
        pts = [c + tang * 0.075, c + rad * 0.04, c - tang * 0.075, c - rad * 0.04]
        mesh_obj("Rune_Diamond_%02d" % (i + 1), pts, [(0, 1, 2, 3)], [M["rune"]], coll)


def build_walls(M):
    col = get_coll("03 • Dungeon Walls")
    r = random.Random(812)

    # back wall core slab (behind blocks; portal sits in front of it)
    obb("Wall_Back_Core", (0, 3.55, 1.95), (9.2, 0.42, 3.9), [M["wall_core"]], col)
    obb("Wall_Left_Core", (-4.86, 1.31, 1.35), (0.28, 3.62, 2.7), [M["wall_core"]], col)

    wall_palette = [M["wall_a"], M["wall_b"], M["wall_c"], M["wall_d"], M["wall_e"]]
    weights = [3.0, 3.0, 2.2, 1.6, 0.9]
    row_bounds = [0.0, 0.5, 0.99, 1.47, 1.95, 2.43, 2.90, 3.37, 3.84, 4.19]

    def wall_block(name, x0, x1, z0, z1, front_target=2.92, palette=wall_palette, wts=weights, skip_inside=None):
        w = x1 - x0
        if skip_inside and skip_inside < w:
            return
        front = front_target + r.uniform(-0.035, 0.04)
        depth = r.uniform(0.42, 0.5)
        h = z1 - z0
        c = ((x0 + x1) / 2, front + depth / 2, (z0 + z1) / 2)
        obb(name, c, (w - 0.028, depth, h - 0.028), palette, col, jitter=0.022, r=r, weights=wts)

    # piers on both sides of the gate
    for side, (xa, xb) in (("L", (-4.55, -1.22)), ("R", (1.22, 4.55))):
        for ri in range(len(row_bounds) - 1):
            z0, z1 = row_bounds[ri], row_bounds[ri + 1]
            if ri == len(row_bounds) - 2:
                z1 += r.uniform(-0.12, 0.10)
            width_total = xb - xa
            # random widths per row, 4 blocks
            cuts = [0.0]
            for k in range(1, 4):
                cuts.append(k * width_total / 4 + r.uniform(-0.11, 0.11))
            cuts += [width_total]
            cuts.sort()
            for k in range(4):
                bx0, bx1 = xa + cuts[k], xa + cuts[k + 1]
                # ragged top: skip some blocks on top rows
                if ri == 8 and r.random() < 0.22:
                    continue
                if ri == 7 and side == "L" and k == 0 and r.random() < 0.5:
                    continue
                wall_block("Wall_%s_%d_%d" % (side, ri + 1, k + 1), bx0, bx1, z0, z1)

    # blocks over the gate crown
    for k, (x0, x1, z0, z1) in enumerate([(-1.22, -0.04, 3.6, 4.03), (-0.02, 1.22, 3.6, 4.08),
                                         (0.22, 0.98, 4.07, 4.24)]):
        wall_block("Wall_Crown_%d" % (k + 1), x0, x1, z0, z1, front_target=2.9)

    # left side-return wall with a ruined stepped profile
    sy0, sy1 = -0.32, 2.96
    ncol = 4
    side_palette = [M["sidewall_a"], M["sidewall_b"], M["sidewall_c"], M["wall_d"]]
    for ri in range(len(row_bounds) - 1):
        z0, z1 = row_bounds[ri], row_bounds[ri + 1]
        cuts = [0.0]
        for k in range(1, ncol):
            cuts.append(k * (sy1 - sy0) / ncol + r.uniform(-0.08, 0.08))
        cuts += [sy1 - sy0]
        cuts.sort()
        for k in range(ncol):
            ya, yb = sy0 + cuts[k], sy0 + cuts[k + 1]
            yc = (ya + yb) / 2
            top_limit = 1.93 + 0.42 * (yc + 0.32) + r.uniform(-0.09, 0.08)
            bz0, bz1 = z0, min(z1, top_limit)
            if bz1 - bz0 < 0.2:
                continue
            xfront = -4.34 + r.uniform(-0.035, 0.035)
            obb("Wall_LeftReturn_%d_%d" % (ri + 1, k + 1), (xfront - 0.21, yc, (bz0 + bz1) / 2),
                (0.42, (yb - ya) - 0.028, (bz1 - bz0) - 0.028), side_palette, col,
                jitter=0.02, r=r, weights=[3, 3, 2, 1])
    # capstones / rubble on top of the left return wall
    for i, (yy, zz) in enumerate([(0.45, 2.34), (1.35, 2.72), (2.35, 3.1)]):
        obb("Wall_LeftReturn_Cap_%d" % (i + 1), (-4.5 + r.uniform(-0.04, 0.04), yy, zz),
            (0.55, r.uniform(0.55, 0.72), 0.15), [M["arch_b"], M["arch_a"]], col,
            jitter=0.025, r=r, weights=[2, 1])

    # ---------------- Gothic gate ----------------
    W, ZS, H = 0.95, 2.15, 1.1
    C = (H * H - W * W) / (2 * W)
    R = W + C
    AMAX = atan2(H, C)
    T = 0.25
    ROut = R + T

    def arc_inner(a, sign=1):
        return (sign * (-C + R * cos(a)), ZS + R * sin(a))

    def arc_outer(a, sign=1):
        return (sign * (-C + ROut * cos(a)), ZS + ROut * sin(a))

    # spandrel fillers just outside the arch ring
    for sign in (-1, 1):
        pts = []
        for k in range(13):
            pts.append(arc_outer(AMAX * k / 12, sign))
        pts += [(sign * 1.24, 3.66), (sign * 1.22, ZS - 0.02)]
        xz_prism("Gate_Spandrel_%s" % ("L" if sign < 0 else "R"), pts, 2.975, 3.4,
                 [M["wall_b"], M["wall_d"]], col, weights=[1, 1])

    # portal panel (pointed arch) + misty inner glow
    portal_poly = [(-W, 0.06), (W, 0.06)]
    for k in range(20):
        portal_poly.append(arc_inner(AMAX * k / 19, 1))
    for k in range(20):
        portal_poly.append(arc_inner(AMAX * (19 - k) / 19, -1))
    xz_prism("Gate_Portal", portal_poly, 3.31, 3.34, [M["portal"]], col)
    ico("Gate_Mist_Glow", (0, 3.285, 1.72), (0.58, 0.02, 0.93), [M["portal_glow"]], col,
        subdiv=2, r=r, weights=[1])

    # arch voussoirs
    arch_palette = [M["arch_a"], M["arch_b"], M["arch_c"], M["arch_d"]]
    nv = 7
    for sign in (-1, 1):
        for k in range(nv):
            a0 = AMAX * k / nv + 0.012
            a1 = AMAX * (k + 1) / nv - 0.012
            if k == nv - 1:
                a1 = AMAX - 0.018
            quad = [arc_inner(a0, sign), arc_inner(a1, sign), arc_outer(a1, sign), arc_outer(a0, sign)]
            yf = 2.72 + r.uniform(-0.02, 0.025) - (0.03 if k in (2, 3, 4) else 0.0)
            mat = r.choices(arch_palette, weights=[3, 3, 2, 1])[0]
            xz_prism("Gate_Arch_%s_%d" % ("L" if sign < 0 else "R", k + 1), quad, yf, 3.38,
                     [mat, M["arch_d"]], col, mat_front=0, mat_side=1)

    # imposts at springline
    for sign in (-1, 1):
        obb("Gate_Impost_%s" % ("L" if sign < 0 else "R"), (sign * (W + 0.13), 2.86, ZS - 0.02),
            (0.58, 0.64, 0.16), [M["arch_b"], M["arch_c"]], col, jitter=0.025, r=r, weights=[1, 1])

    # glowing keystone sigil
    obb("Gate_Keystone", (0, 2.87, 3.38), (0.33, 0.28, 0.42), [M["arch_c"], M["arch_b"]], col, jitter=0.02, r=r)
    ico("Gate_Keystone_Sigil", (0, 2.72, 3.382), (0.105, 0.045, 0.175), [M["keystone_rune"]], col,
        subdiv=1, r=r)
    for sgn in (-1, 1):
        ico("Gate_Sigil_Wing_%s" % ("L" if sgn < 0 else "R"), (sgn * 0.17, 2.73, 3.36),
            (0.065, 0.035, 0.115), [M["keystone_rune"]], col, subdiv=1, r=r,
            basis=(Vector((sgn * 0.66, 0, 0.75)).normalized(), Vector((-sgn * 0.75, 0, 0.66)).normalized(), Y))

    # iron portcullis bars
    def arch_x(z):
        dz = z - ZS
        return sqrt(max(0.0, R * R - dz * dz)) - C

    bar_xs = [-0.82, -0.56, -0.29, 0.0, 0.29, 0.56, 0.82]
    for i, bx in enumerate(bar_xs):
        top = ZS + R * sin(math.acos(min(1.0, max(-1.0, (abs(bx) + C) / R)))) - 0.06
        bottom = 0.3
        pts = [(bx, 3.26, top), (bx, 3.26, bottom + 0.14), (bx, 3.26, bottom)]
        radii = [0.045, 0.045, 0.012]
        tube("Gate_Bar_%d" % (i + 1), pts, radii, [M["iron"], M["iron_hi"]], col, sides=6, r=r,
             jitter=0.03, weights=[3, 1])
    for zi, name in ((1.02, "Low"), (2.02, "High")):
        obb("Gate_Band_%s" % name, (0, 3.21, zi), (1.82, 0.085, 0.11), [M["iron"], M["iron_hi"]], col, r=r,
            face_variation=True, weights=[3, 1])

    # ---------------- corner buttress pillars ----------------
    pillar_palette = [M["pillar_a"], M["pillar_b"], M["pillar_c"]]
    for sign in (-1, 1):
        px, py = sign * 4.18, 2.63
        tag = "L" if sign < 0 else "R"
        obb("Pillar_%s_Base" % tag, (px, py, 0.16), (0.7, 0.7, 0.32), [M["arch_b"], M["pillar_c"]], col,
            jitter=0.025, r=r, weights=[1, 1])
        zc = 0.74
        for k in range(4):
            obb("Pillar_%s_Drum_%d" % (tag, k + 1), (px, py, zc), (0.5, 0.5, 0.8), pillar_palette, col,
                jitter=0.028, r=r, weights=[2, 2, 1])
            zc += 0.82
        obb("Pillar_%s_Capital" % tag, (px, py, 4.0), (0.72, 0.7, 0.24), [M["arch_a"], M["arch_b"]], col,
            jitter=0.025, r=r, weights=[1, 2])
        obb("Pillar_%s_Top" % tag, (px + r.uniform(-0.04, 0.04), py, 4.2 + r.uniform(-0.05, 0.05)),
            (0.6, 0.58, 0.22), [M["wall_b"], M["wall_c"]], col, jitter=0.025, r=r, weights=[1, 1])

    return W, ZS, H, C, R, AMAX


def build_banner(M, cx, top_z, y, coll, seed=1, body_h=1.46, tail_h=0.3, emblem_t=0.68):
    rr = random.Random(seed)
    # rod
    rod_y = y + 0.09
    tube("Banner_Rod_%d" % seed, [(cx - 0.46, rod_y, top_z + 0.04), (cx + 0.46, rod_y, top_z + 0.04)],
         0.038, [M["wood_dark"], M["wood"]], coll, sides=6, r=rr, jitter=0.02)
    for sgn in (-1, 1):
        ico("Banner_Finial_%d_%s" % (seed, "L" if sgn < 0 else "R"),
            (cx + sgn * 0.48, rod_y, top_z + 0.04), (0.065, 0.065, 0.065), [M["gold_mid"], M["gold"]], coll,
            subdiv=1, r=rr)
    # cloth mesh
    cols = 5
    rows = 7
    width = 0.68
    verts = []
    for iz in range(rows + 1):
        t = iz / rows
        for ix in range(cols):
            u = ix / (cols - 1)
            x = cx + (u - 0.5) * width
            z = top_z - t * body_h
            # weaken/slightly taper width and fold in y
            x = cx + (x - cx) * (1.0 - 0.06 * t)
            wave = 0.035 * sin(t * 8.5 + u * 3.0 + seed) + 0.025 * sin(u * 6.0 + 0.5)
            verts.append(Vector((x, y - 0.01 - abs(u - 0.5) * 0.02 + wave, z)))
    # swallow-tail points at the bottom
    extra_idx = len(verts)
    for ix in range(cols):
        u = ix / (cols - 1)
        x = cx + (u - 0.5) * width * 0.94
        notch = abs(u - 0.5) * 2.0
        z = top_z - body_h - tail_h * notch
        wave = 0.03 * sin(9.5 + u * 3.0 + seed)
        verts.append(Vector((x, y - 0.015 + wave, z)))
    faces = []
    fm = []
    cloth = [M["cloth_crimson"], M["cloth_dark"], M["cloth_hi"]]
    for iz in range(rows):
        for ix in range(cols - 1):
            a = iz * cols + ix
            b = a + 1
            c = (iz + 1) * cols + ix + 1
            d = (iz + 1) * cols + ix
            if (ix + iz) % 2 == 0:
                tris = [(a, b, c), (a, c, d)]
            else:
                tris = [(a, b, d), (b, c, d)]
            for tri in tris:
                faces.append(tri)
                fm.append(rr.choices([0, 1, 2], weights=[4, 2.5, 1.6])[0])
    for ix in range(cols - 1):
        a = rows * cols + ix
        b = a + 1
        c = extra_idx + ix + 1
        d = extra_idx + ix
        faces.append((a, b, c))
        fm.append(rr.choice([0, 1, 1, 2]))
        faces.append((a, c, d))
        fm.append(rr.choice([0, 1, 1, 2]))
    mesh_obj("Banner_Cloth_%d" % seed, verts, faces, cloth, coll, fm)

    # gold top & bottom trim, emblem in front of cloth
    def front_y(x, z):
        # approximate front wave offset for decals
        return y - 0.062

    # top band
    sv = []
    sf = []
    for ix in range(cols):
        u = ix / (cols - 1)
        x = cx + (u - 0.5) * width * 0.98
        for zz in (top_z - 0.055, top_z - 0.125):
            wave = 0.035 * sin((0.04) * 8.5 + u * 3.0 + seed) + 0.025 * sin(u * 6.0 + 0.5)
            sv.append(Vector((x, y - 0.042 + wave, zz)))
    for ix in range(cols - 1):
        a = ix * 2
        sf.append((a, a + 2, a + 3, a + 1))
    mesh_obj("Banner_Trim_%d" % seed, sv, sf, [M["gold_mid"], M["gold"]], coll)

    # lower band (angled)
    sv = []
    sf = []
    t_b = body_h / rows
    for ix in range(cols):
        u = ix / (cols - 1)
        x = cx + (u - 0.5) * width * 0.91
        zline = top_z - body_h + 0.055 * 0
        for dz in (0.07, 0.0):
            wave = 0.035 * sin(t_b * 5.5 * 8.5 + u * 3.0 + seed) + 0.025 * sin(u * 6.0 + 0.5)
            sv.append(Vector((x, y - 0.042 + wave, zline - dz)))
    for ix in range(cols - 1):
        a = ix * 2
        sf.append((a, a + 2, a + 3, a + 1))
    mesh_obj("Banner_TrimLow_%d" % seed, sv, sf, [M["gold_mid"], M["gold"]], coll)

    # emblem: elongated diamond surrounded by two wing-like chevrons
    cz = top_z - emblem_t
    em_y = front_y(cx, cz) - 0.01
    pts_d = [Vector((cx, em_y, cz + 0.3)), Vector((cx + 0.14, em_y, cz)), Vector((cx, em_y, cz - 0.3)),
             Vector((cx - 0.14, em_y, cz))]
    mesh_obj("Banner_Emblem_%d" % seed, pts_d, [(0, 1, 2, 3)], [M["gold"]], coll)
    for sgn in (-1, 1):
        pts_w = [Vector((cx + sgn * 0.09, em_y - 0.004, cz + 0.07)),
                 Vector((cx + sgn * 0.31, em_y - 0.004, cz + 0.2)),
                 Vector((cx + sgn * 0.25, em_y - 0.004, cz - 0.02)),
                 Vector((cx + sgn * 0.09, em_y - 0.004, cz - 0.11))]
        mesh_obj("Banner_Wing_%d_%s" % (seed, "L" if sgn < 0 else "R"), pts_w, [(0, 1, 2, 3)], [M["gold_mid"]], coll)
    ico("Banner_Gem_%d" % seed, (cx, em_y - 0.018, cz), (0.05, 0.03, 0.08), [M["gem_ruby"]], coll, subdiv=1, r=rr)


def build_side_banner(M, x_wall, cy, top_z, coll, seed=31):
    """Crimson banner hung on the left return wall, facing +X toward the viewer."""
    rr = random.Random(seed)
    rod_x = x_wall - 0.015
    tube("Banner_Side_Rod", [(rod_x, cy - 0.47, top_z + 0.04), (rod_x, cy + 0.47, top_z + 0.04)],
         0.034, [M["wood_dark"], M["wood"]], coll, sides=6, r=rr, jitter=0.02)
    for sgn in (-1, 1):
        ico("Banner_Side_Finial_%s" % ("N" if sgn < 0 else "F"), (rod_x, cy + sgn * 0.49, top_z + 0.04),
            (0.06, 0.06, 0.06), [M["gold_mid"], M["gold"]], coll, subdiv=1, r=rr)
    cols, rows = 5, 7
    width, body_h, tail_h = 0.62, 0.98, 0.22

    def wave(t, u):
        return 0.028 * sin(t * 8.2 + u * 3.0 + seed) + 0.018 * sin(u * 6.2 + 0.4)

    def cloth_pt(t, u):
        y = cy + (u - 0.5) * width * (1.0 - 0.055 * t)
        z = top_z - t * body_h
        return Vector((x_wall + wave(t, u), y, z))

    verts = []
    for iz in range(rows + 1):
        t = iz / rows
        for ix in range(cols):
            verts.append(cloth_pt(t, ix / (cols - 1)))
    extra = len(verts)
    for ix in range(cols):
        u = ix / (cols - 1)
        y = cy + (u - 0.5) * width * 0.94
        z = top_z - body_h - tail_h * abs(u - 0.5) * 2.0
        verts.append(Vector((x_wall + wave(1.0, u), y, z)))
    faces, fm = [], []
    cloth = [M["cloth_crimson"], M["cloth_dark"], M["cloth_hi"]]
    for iz in range(rows):
        for ix in range(cols - 1):
            a = iz * cols + ix
            b = a + 1
            c = (iz + 1) * cols + ix + 1
            d = (iz + 1) * cols + ix
            tris = [(a, c, b), (a, d, c)] if (ix + iz) % 2 == 0 else [(a, d, b), (b, d, c)]
            for tri in tris:
                faces.append(tri)
                fm.append(rr.choices([0, 1, 2], weights=[4, 2.5, 1.6])[0])
    for ix in range(cols - 1):
        a = rows * cols + ix
        b = a + 1
        c = extra + ix + 1
        d = extra + ix
        faces += [(a, c, b), (a, d, c)]
        fm += [rr.choice([0, 1, 1, 2]), rr.choice([0, 1, 1, 2])]
    mesh_obj("Banner_Side_Cloth", verts, faces, cloth, coll, fm)

    # gold bands
    for bi, (t, name) in enumerate([(0.035, "Top"), (0.955, "Low")]):
        sv, sf = [], []
        for ix in range(cols):
            u = ix / (cols - 1)
            for dt in (-0.034, 0.034):
                tt = t + dt
                yy = cy + (u - 0.5) * width * (1.0 - 0.06 * tt) * 0.97
                zz = top_z - tt * body_h
                sv.append(Vector((x_wall + wave(tt, u) + 0.014, yy, zz)))
        for ix in range(cols - 1):
            a = ix * 2
            sf.append((a, a + 1, a + 3, a + 2))
        mesh_obj("Banner_Side_Band_%s" % name, sv, sf, [M["gold_mid"], M["gold"]], coll)

    # diamond emblem with wing chevrons
    t0, u0 = 0.45, 0.5
    ec = cloth_pt(t0, u0) + Vector((0.022, 0, 0))
    def em(pts2):
        return [Vector((ec.x + 0.006, ec.y + yy, ec.z + zz)) for yy, zz in pts2]
    mesh_obj("Banner_Side_Emblem", em([(0, 0.25), (0.105, 0), (0, -0.25), (-0.105, 0)]),
             [(3, 2, 1, 0)], [M["gold"]], coll)
    for sgn in (-1, 1):
        pts = em([(sgn * 0.06, 0.05), (sgn * 0.27, 0.16), (sgn * 0.22, -0.03), (sgn * 0.06, -0.1)])
        mesh_obj("Banner_Side_Wing_%s" % ("L" if sgn < 0 else "R"), pts, [(0, 1, 2, 3)], [M["gold_mid"]], coll)
    ico("Banner_Side_Gem", ec + Vector((0.02, 0, 0)), (0.022, 0.048, 0.07), [M["gem_ruby"]], coll, subdiv=1, r=rr)


def build_torch(M, base, tag, coll, wall="back", seed=1):
    rr = random.Random(seed)
    base = Vector(base)
    if wall == "back":
        arm = [base, base + Vector((0.0, -0.2, 0.04)), base + Vector((0.0, -0.31, 0.28))]
        plate_size = (0.24, 0.07, 0.46)
        plate_c = base + Vector((0, 0.07, -0.04))
        cup_center = base + Vector((0.0, -0.32, 0.30))
        flame_center = cup_center + Vector((0.0, 0.0, 0.22))
    else:  # left wall, extends along +X
        arm = [base, base + Vector((0.2, 0.0, 0.04)), base + Vector((0.31, 0.0, 0.28))]
        plate_size = (0.07, 0.24, 0.46)
        plate_c = base + Vector((-0.07, 0, -0.04))
        cup_center = base + Vector((0.32, 0.0, 0.30))
        flame_center = cup_center + Vector((0.0, 0.0, 0.22))

    obb("Torch_%s_Plate" % tag, plate_c, plate_size, [M["iron"], M["iron_hi"]], coll, r=rr,
        face_variation=True, weights=[3, 1])
    tube("Torch_%s_Bracket" % tag, arm, [0.06, 0.05, 0.065], [M["iron"], M["iron_hi"]], coll, sides=6, r=rr,
         jitter=0.03)
    # wooden handle and iron cup
    tube("Torch_%s_Handle" % tag, [cup_center + Vector((0, 0, -0.38)), cup_center + Vector((0, 0, -0.02))],
         [0.07, 0.082], [M["wood"], M["wood_dark"]], coll, sides=6, r=rr, jitter=0.04, weights=[2, 1])
    lathe("Torch_%s_Cup" % tag, cup_center, [(-0.08, 0.075), (-0.02, 0.115), (0.05, 0.15), (0.09, 0.14)],
          8, [M["iron"], M["iron_hi"]], coll, r=rr, jitter=0.03, weights=[3, 1])
    # flames - three nested faceted teardrops
    fx, fy = flame_center.x, flame_center.y
    fz = flame_center.z
    prof_outer = [(0.0, 0.03), (0.07, 0.10), (0.2, 0.16), (0.38, 0.125), (0.58, 0.06), (0.78, 0.012)]
    lathe("Torch_%s_FlameOuter" % tag, (fx, fy, fz - 0.06), prof_outer, 6, [M["flame_outer"], M["flame_outer_hi"]], coll,
          r=rr, jitter=0.1, mat_fn=lambda i, c, n: 1 if rr.random() < 0.38 else 0)
    prof_mid = [(0.0, 0.025), (0.06, 0.075), (0.17, 0.115), (0.32, 0.085), (0.5, 0.04), (0.61, 0.01)]
    lathe("Torch_%s_FlameMid" % tag, (fx + (0.03 if wall == "back" else 0), fy - (0 if wall == "back" else -0.02), fz - 0.045),
          prof_mid, 6, [M["flame_mid"]], coll, r=rr, jitter=0.1, angle_offset=0.3)
    prof_core = [(0.0, 0.02), (0.05, 0.055), (0.14, 0.075), (0.25, 0.05), (0.38, 0.01)]
    lathe("Torch_%s_FlameCore" % tag, (fx, fy, fz - 0.03), prof_core, 5, [M["flame_core"]], coll, r=rr, jitter=0.08)
    # embers
    for k in range(3):
        off = Vector((rr.uniform(-0.14, 0.14), rr.uniform(-0.1, 0.1), 0.72 + rr.uniform(0.0, 0.34)))
        ico("Torch_%s_Ember_%d" % (tag, k + 1), flame_center + off, (0.032, 0.032, 0.045), [M["ember"]], coll,
            subdiv=1, r=rr)
    # point light
    if wall == "back":
        light_pos = (fx + 0.24, fy - 0.3, fz + 0.22)
    else:
        light_pos = (fx + 0.32, fy + 0.04, fz + 0.22)
    add_light("Light_Torch_%s" % tag, "POINT", light_pos, 82.0, (1.0, 0.43, 0.15), coll, radius=0.28)
    return flame_center


def build_barrel(M, loc, coll, seed=3):
    rr = random.Random(seed)
    x, y, z = loc
    prof = [(0.0, 0.36), (0.08, 0.43), (0.3, 0.49), (0.58, 0.5), (0.82, 0.46), (0.98, 0.38), (1.02, 0.36)]
    mats = [M["wood"], M["wood_light"], M["wood_dark"]]

    def mf(i, c, n):
        if i in (0, 4):
            return 2 if rr.random() < 0.6 else 0
        return rr.choices([0, 1, 2], weights=[4, 3, 1.6])[0]

    lathe("Barrel_Body", (x, y, z), prof, 10, mats, coll, r=rr, jitter=0.025, mat_fn=mf)
    for k, (zz, rad) in enumerate([(0.16, 0.47), (0.79, 0.465)]):
        lathe("Barrel_Hoop_%d" % (k + 1), (x, y, z), [(zz, rad), (zz + 0.065, rad + 0.012)],
              10, [M["iron"], M["iron_hi"]], coll, r=rr, jitter=0.01, weights=[3, 1], mat_fn=lambda i, c, n: 0)
    # lid
    lathe("Barrel_Lid", (x, y, z), [(0.995, 0.36), (1.04, 0.35)], 10, [M["wood_dark"], M["wood"]], coll, r=rr,
          jitter=0.015, mat_fn=lambda i, c, n: 1 if rr.random() < 0.4 else 0)


def build_crate(M, base, rotz, size, coll, seed=5):
    rr = random.Random(seed)
    Rz = Matrix.Rotation(rotz, 3, "Z")
    b = Vector(base)

    def L(p):
        return b + Rz @ Vector(p)

    s = size
    h = s * 0.92
    zc = s * 0.02 + h / 2
    obb("Crate_Body", L((0, 0, zc)), (s * 0.93, s * 0.93, h * 0.93), [M["wood"], M["wood_dark"]], coll,
        R=Rz, jitter=0.02, r=rr, weights=[4, 1.5])
    # corner beams
    for sx in (-1, 1):
        for sy in (-1, 1):
            obb("Crate_Post_%s%s" % ("L" if sx < 0 else "R", "F" if sy < 0 else "B"),
                L((sx * s * 0.46, sy * s * 0.46, zc)), (s * 0.12, s * 0.12, h), [M["wood_light"], M["wood"]], coll,
                R=Rz, jitter=0.012, r=rr, weights=[2, 1.4])
    # top/bottom rails
    for zz in (s * 0.02 + 0.06, s * 0.02 + h - 0.06):
        for sy in (-1, 1):
            obb("Crate_Rail_X_%d_%s" % (int(zz * 100), "F" if sy < 0 else "B"),
                L((0, sy * s * 0.45, zz)), (s * 0.98, s * 0.1, 0.105), [M["wood_light"], M["wood"]], coll,
                R=Rz, jitter=0.01, r=rr, weights=[2, 1])
        for sx in (-1, 1):
            obb("Crate_Rail_Y_%d_%s" % (int(zz * 100), "L" if sx < 0 else "R"),
                L((sx * s * 0.45, 0, zz)), (s * 0.1, s * 0.98, 0.105), [M["wood_light"], M["wood"]], coll,
                R=Rz, jitter=0.01, r=rr, weights=[2, 1])
    # slats on front (-y) and top
    for k in range(3):
        xx = (k - 1) * s * 0.265
        obb("Crate_Slat_Front_%d" % (k + 1), L((xx, -s * 0.455, zc)), (s * 0.235, s * 0.055, h * 0.78),
            [M["wood"], M["wood_light"]], coll, R=Rz, jitter=0.01, r=rr, weights=[2, 1.5])
        obb("Crate_Slat_Top_%d" % (k + 1), L((xx, 0, s * 0.02 + h - 0.01)), (s * 0.235, s * 0.86, s * 0.055),
            [M["wood"], M["wood_light"]], coll, R=Rz, jitter=0.01, r=rr, weights=[2, 1.5])
    # diagonal braces on the front
    for sgn in (-1, 1):
        Rb = Rz @ Matrix.Rotation(sgn * 0.72, 3, "Y") @ Matrix.Rotation(sgn * 0.02, 3, "X")
        obb("Crate_Brace_%d" % sgn, L((0, -s * 0.485, zc)), (s * 0.11, s * 0.045, s * 1.06),
            [M["wood_light"], M["wood_dark"]], coll, R=Rb, jitter=0.01, r=rr, weights=[2, 1])
    # iron corner plates on front
    for sx in (-1, 1):
        obb("Crate_CornerPlate_%d" % sx, L((sx * (s * 0.5), -s * 0.43, zc)), (s * 0.06, s * 0.055, s * 0.22),
            [M["iron"], M["iron_hi"]], coll, R=Rz, jitter=0.006, r=rr, weights=[3, 1])


def build_sword(M, base, rot, coll):
    rr = random.Random(44)
    loc = Vector(base)
    R = Euler(rot, "XYZ").to_matrix()

    def L(p):
        return loc + R @ Vector(p)

    # blade: faceted diamond cross-section, point embedded
    zs = [0.0, 0.17, 0.55, 0.98, 1.24, 1.32]
    ws = [0.022, 0.115, 0.155, 0.175, 0.17, 0.085]
    ts = [0.012, 0.032, 0.045, 0.05, 0.048, 0.036]
    verts = []
    for zz, w, t in zip(zs, ws, ts):
        for px, py in ((w / 2, 0), (0, t / 2), (-w / 2, 0), (0, -t / 2)):
            verts.append(L((px, py, zz)))
    faces = []
    fm = []
    side_mats = [M["steel"], M["steel_hi"], M["steel_dark"], M["steel"]]
    for i in range(len(zs) - 1):
        for j in range(4):
            j2 = (j + 1) % 4
            a = i * 4 + j
            b = i * 4 + j2
            c = (i + 1) * 4 + j2
            d = (i + 1) * 4 + j
            faces += [(a, b, c), (a, c, d)]
            fm += [j, j]
    faces.append((3, 2, 1, 0))
    fm.append(2)
    faces.append(tuple((len(zs) - 1) * 4 + j for j in range(4)))
    fm.append(0)
    mesh_obj("Hero_Sword_Blade", verts, faces, side_mats, coll, fm)

    # fuller highlight strip on both broad faces
    # (a thin raised ridge makes the sword catch the light)
    # crossguard
    obb("Hero_Sword_Guard", L((0, 0, 1.345)), (0.52, 0.135, 0.085), [M["gold"], M["gold_mid"]], coll,
        R=R, jitter=0.014, r=rr, weights=[1.3, 1])
    for sx in (-1, 1):
        ico("Hero_Sword_GuardTip_%d" % sx, L((sx * 0.28, 0, 1.345)), (0.085, 0.075, 0.075),
            [M["gold"], M["gold_hi"]], coll, subdiv=1, r=rr, basis=(R @ X, R @ Y, R @ Z), weights=[1, 1])
        ico("Hero_Sword_GuardGem_%d" % sx, L((sx * 0.14, -0.07, 1.345)), (0.032, 0.022, 0.032),
            [M["gem_ruby"]], coll, subdiv=1, r=rr, basis=(R @ X, R @ Y, R @ Z))
    # grip
    tube("Hero_Sword_Grip", [L((0, 0, 1.38)), L((0, 0, 1.55)), L((0, 0, 1.72))], [0.055, 0.052, 0.055],
         [M["leather"], M["leather_hi"]], coll, sides=8, r=rr, jitter=0.025, weights=[2, 1])
    for k, zz in enumerate((1.43, 1.55, 1.67)):
        obb("Hero_Sword_GripWrap_%d" % k, L((0, 0, zz)), (0.118, 0.118, 0.035), [M["gold_mid"], M["gold_deep"]],
            coll, R=R @ Matrix.Rotation(0.35, 3, "Z"), jitter=0.004, r=rr, weights=[1, 1])
    # pommel and gem
    ico("Hero_Sword_Pommel", L((0, 0, 1.81)), (0.105, 0.105, 0.105), [M["gold"], M["gold_mid"], M["gold_hi"]],
        coll, subdiv=1, r=rr, basis=(R @ X, R @ Y, R @ Z), weights=[2, 1, 1])
    ico("Hero_Sword_PommelGem", L((0, -0.095, 1.81)), (0.05, 0.035, 0.06), [M["gem_sapphire"]], coll,
        subdiv=1, r=rr, basis=(R @ X, R @ Y, R @ Z))


def build_rubble(M, coll):
    rr = random.Random(303)
    locations = [
        (-4.05, -2.75, 0.17, 0.34, 0.26, 0.2), (-3.6, -3.05, 0.11, 0.22, 0.2, 0.16),
        (4.1, -2.55, 0.16, 0.3, 0.26, 0.24), (4.35, -2.1, 0.1, 0.2, 0.17, 0.14),
        (-4.12, 0.85, 0.14, 0.28, 0.24, 0.19), (-4.08, 2.35, 0.12, 0.24, 0.2, 0.18),
        (3.95, 2.95, 0.15, 0.3, 0.25, 0.2), (-3.85, 3.0, 0.12, 0.24, 0.2, 0.18),
        (0.55, 3.05, 0.09, 0.2, 0.16, 0.14), (-0.3, 3.08, 0.08, 0.16, 0.14, 0.13),
        (1.72, -3.02, 0.11, 0.22, 0.18, 0.15), (-1.4, -3.05, 0.1, 0.2, 0.18, 0.14),
        (4.35, 0.25, 0.11, 0.22, 0.18, 0.16),
    ]
    mats = [M["rubble_a"], M["rubble_b"], M["tile_d"], M["tile_b"]]
    for i, (x, y, z, sx, sy, sz) in enumerate(locations):
        ang = rr.uniform(0, 2 * pi)
        basis = (Vector((cos(ang), sin(ang), 0)), Vector((-sin(ang), cos(ang), 0)), Vector((0.15, 0.2, 1)).normalized())
        ico("Rubble_%02d" % (i + 1), (x, y, z), (sx, sy, sz), mats, coll, subdiv=1, basis=basis, r=rr,
            weights=[3, 2, 1.2, 1.2], jitter=0.06)
    # moss tufts
    for i, (x, y, sx, sy) in enumerate([(-4.0, 1.55, 0.42, 0.27), (-3.45, 2.78, 0.34, 0.24),
                                        (4.28, 1.05, 0.36, 0.22), (3.65, 3.02, 0.3, 0.22),
                                        (-2.9, 2.9, 0.3, 0.2), (2.42, -3.08, 0.3, 0.16)]):
        ico("Moss_%d" % (i + 1), (x, y, 0.092), (sx, sy, 0.032), [M["moss"], M["moss_hi"]], coll, subdiv=1,
            r=rr, weights=[2, 1], jitter=0.08)


# ----------------------------------------------------------------------------
# Treasure
# ----------------------------------------------------------------------------
POT_XY = (-1.02, -1.42)


def build_treasure(M, tile_top):
    coll = get_coll("05 • Treasure")
    rr = random.Random(909)
    px, py = POT_XY
    base_z = 0.075

    # --- cauldron lathe profile ---
    prof = [
        (0.00, 0.33), (0.06, 0.38), (0.14, 0.47), (0.30, 0.60), (0.48, 0.695),
        (0.68, 0.705), (0.84, 0.66), (0.95, 0.60), (0.99, 0.655), (1.06, 0.655),
        (1.085, 0.565), (1.03, 0.51), (0.90, 0.49),
    ]
    pot_mats = [M["iron"], M["iron_hi"], M["bronze"], M["iron"]]

    def pot_fn(i, c, n):
        if i in (8, 9, 10):
            return 2 if rr.random() < 0.45 else 1
        if i in (4, 5):
            return 0 if rr.random() < 0.7 else 1
        return rr.choices([0, 1, 2, 3], weights=[5, 2, 1.6, 1])[0]

    lathe("Cauldron_Body", (px, py, base_z), prof, 12, pot_mats, coll, r=rr, jitter=0.018, mat_fn=pot_fn,
          angle_offset=pi / 12)

    # decorative bands around the belly (thin slightly raised rings)
    for k, (zz, zz2, rad) in enumerate([(0.34, 0.40, 0.626), (0.71, 0.77, 0.697), (0.11, 0.155, 0.468)]):
        lathe("Cauldron_Band_%d" % (k + 1), (px, py, base_z), [(zz, rad), (zz2, rad + 0.008)], 12,
              [M["bronze"], M["gold_deep"]], coll, r=rr, jitter=0.008, weights=[2, 1],
              mat_fn=lambda i, c, n: rr.choice([0, 0, 1]), angle_offset=pi / 12)
    # studs on belly band
    for i in range(8):
        a = 2 * pi * i / 8 + 0.2
        ico("Cauldron_Rivet_%d" % (i + 1), (px + cos(a) * 0.697, py + sin(a) * 0.697, base_z + 0.56),
            (0.045, 0.045, 0.045), [M["bronze"], M["gold_deep"]], coll, subdiv=1, r=rr, weights=[1, 1])

    # ring handles on left and right
    for sgn, tag in ((-1, "L"), (1, "R")):
        # lugs
        for zoff in (0.00, 0.11):
            ico("Cauldron_%s_Lug_%d" % (tag, int(zoff * 100)), (px + sgn * 0.69, py, base_z + 0.84 + zoff),
                (0.095, 0.075, 0.075), [M["bronze"], M["gold_deep"]], coll, subdiv=1, r=rr, weights=[3, 1])
        # drooping handle loop
        pts = []
        R_h = 0.185
        for k in range(7):
            a = pi * k / 6
            pts.append(Vector((px + sgn * (0.735 + 0.065 * sin(a)), py, base_z + 0.895 - sin(a) * R_h)))
            pts[-1].y += 0.02 * cos(a)
        tube("Cauldron_Handle_%s" % tag, pts, [0.05] * 7, [M["bronze"], M["gold_deep"], M["iron_hi"]], coll, sides=6,
             r=rr, jitter=0.025, weights=[3.2, 2.0, 0.8])

    # --- gold mound inside pot ---
    mound_c = (px, py, base_z + 1.06)
    ico("Gold_Mound", (px, py, base_z + 1.11), (0.56, 0.55, 0.34), [M["gold_deep"], M["gold_mid"], M["gold_dark"]],
        coll, subdiv=2, r=rr, weights=[3, 3, 1.5], jitter=0.04)

    cap_palette = [M["gold"], M["gold_hi"], M["gold_mid"], M["gold_mid"], M["gold_deep"]]
    side_palette = [M["gold_deep"], M["gold_mid"], M["gold_dark"]]
    coin_count = 0

    def coin(name, x, y, z, rad, tilt, thick=0.038, sides=8):
        nonlocal coin_count
        cm = rr.choices(cap_palette, weights=[3, 2.2, 3, 2, 0.9])[0]
        sm = rr.choice(side_palette)
        cyl_coin(name, (x, y, z), rad, thick, tilt, [cm, sm], coll, sides=sides)
        coin_count += 1

    # coins heaped on top and around the rim
    for i in range(64):
        ang = rr.uniform(0, 2 * pi)
        rr0 = 0.52 * sqrt(rr.random())
        x = px + cos(ang) * rr0
        y = py + sin(ang) * rr0
        surf = base_z + 1.11 + 0.32 * sqrt(max(0.0, 1.0 - (rr0 / 0.58) ** 2))
        z = surf + rr.uniform(0.02, 0.075)
        rad = rr.uniform(0.095, 0.145)
        if i < 24:
            tilt = (rr.uniform(-0.9, 0.9), rr.uniform(-0.9, 0.9), rr.uniform(0, 2 * pi))
        elif i < 42:
            # leaning coins showing faces
            tilt = (rr.uniform(0.65, 1.15) * rr.choice([-1, 1]), rr.uniform(-0.35, 0.35), rr.uniform(0, 2 * pi))
        else:
            tilt = (rr.uniform(-0.7, 0.7), rr.uniform(-0.7, 0.7), rr.uniform(0, 2 * pi))
        coin("Gold_Coin_Pile_%02d" % (i + 1), x, y, z, rad, tilt)

    # overflowing coins on the rim / lip (front arc only)
    for i in range(10):
        ang = rr.uniform(-2.0, -1.08)
        rr0 = rr.uniform(0.46, 0.58)
        x = px + cos(ang) * rr0
        y = py + sin(ang) * rr0
        z = base_z + 1.09 + rr.uniform(-0.01, 0.05)
        tilt = (rr.uniform(-0.9, 0.9), rr.uniform(-0.9, 0.9), rr.uniform(0, 2 * pi))
        coin("Gold_Coin_Rim_%02d" % (i + 1), x, y, z, rr.uniform(0.095, 0.14), tilt)

    # hero coins: large, camera-facing discs resting on the front of the heap and lip
    hero_top = [(-0.34, -0.44, 1.285, 0.155, -0.18), (-0.05, -0.52, 1.265, 0.15, 0.2),
                (-0.17, -0.54, 1.36, 0.14, 0.42), (0.22, -0.41, 1.3, 0.15, -0.3),
                (-0.43, -0.24, 1.33, 0.14, 0.12), (0.05, -0.25, 1.43, 0.15, -0.1),
                (-0.15, -0.1, 1.475, 0.145, 0.25), (0.33, -0.15, 1.37, 0.14, -0.38)]
    for i, (dx, dy, zl, rad, rz) in enumerate(hero_top):
        coin("Gold_Coin_HeroTop_%02d" % (i + 1), px + dx, py + dy, base_z + zl, rad,
             (1.02 + rr.uniform(-0.1, 0.1), 0.27 + rr.uniform(-0.08, 0.08), rz), thick=0.046, sides=10)
    hero_lip = [(-0.36, -0.56, 1.095, 0.15, -0.2), (-0.12, -0.63, 1.06, 0.145, 0.15),
                (0.12, -0.6, 1.075, 0.14, -0.1), (0.31, -0.5, 1.11, 0.135, 0.35)]
    for i, (dx, dy, zl, rad, rz) in enumerate(hero_lip):
        coin("Gold_Coin_HeroLip_%02d" % (i + 1), px + dx, py + dy, base_z + zl, rad,
             (1.18 + rr.uniform(-0.08, 0.08), 0.12 + rr.uniform(-0.06, 0.06), rz), thick=0.046, sides=10)

    # cascading coins clinging to the front-facing outer wall
    outer_prof = prof[:10]  # bottom through lip

    def pot_radius(zz):
        for i in range(len(outer_prof) - 1):
            z0, r0 = outer_prof[i]
            z1, r1 = outer_prof[i + 1]
            if z0 <= zz <= z1:
                t = (zz - z0) / (z1 - z0 + 1e-9)
                return r0 + (r1 - r0) * t
        return outer_prof[-1][1]

    for i in range(11):
        zz = 0.97 - i * 0.072 + rr.uniform(-0.03, 0.03)
        ang = -0.98 + rr.uniform(-0.35, 0.35)
        rad_at = pot_radius(zz)
        x = px + cos(ang) * (rad_at + 0.035)
        y = py + sin(ang) * (rad_at + 0.035)
        # tilt face against pot wall: random-ish angled coin
        tilt = (rr.uniform(0.9, 1.35), rr.uniform(-0.45, 0.3), ang + rr.uniform(-0.6, 0.6))
        coin("Gold_Coin_Cascade_%02d" % (i + 1), x, y, base_z + zz, rr.uniform(0.09, 0.13), tilt)

    # floor scatter around pot and beyond
    floor_spots = [
        (0.05, -1.95), (0.22, -2.3), (-0.12, -2.58), (-0.55, -2.25), (-0.95, -2.52),
        (-1.38, -2.45), (-1.82, -2.62), (-2.12, -2.12), (-1.95, -1.72), (-2.28, -1.15),
        (-1.7, -0.55), (-1.15, -0.35), (-0.75, -0.62), (0.12, -0.82), (0.45, -1.55),
        (0.78, -1.82), (0.42, -2.74), (-0.35, -2.86), (-1.15, -2.9), (-2.42, -1.72),
        (1.15, -2.55), (1.58, -2.42), (2.2, -2.7), (1.45, -1.18), (0.62, -0.35),
        (-2.35, -0.78), (-0.55, 0.18), (0.95, 0.02), (-2.6, -0.25),
    ]
    for i, (x, y) in enumerate(floor_spots):
        x += rr.uniform(-0.07, 0.07)
        y += rr.uniform(-0.07, 0.07)
        top = tile_top.get((int((x + 4.48) // 1.28), int((y + 3.1) // 1.2)), 0.06) if False else 0.075
        z = top + 0.026 + rr.uniform(0.0, 0.015)
        rad = rr.uniform(0.095, 0.15)
        tilt = (rr.uniform(-0.25, 0.25), rr.uniform(-0.25, 0.25), rr.uniform(0, 2 * pi))
        # some coins leaning on each other
        if i % 6 == 2:
            tilt = (rr.uniform(0.9, 1.25), rr.uniform(-0.3, 0.3), rr.uniform(0, 2 * pi))
            z += 0.05
        coin("Gold_Coin_Floor_%02d" % (i + 1), x, y, z, rad, tilt)
        if i % 7 == 3:
            coin("Gold_Coin_FloorStack_%02d" % (i + 1), x + rr.uniform(-0.03, 0.03), y + rr.uniform(-0.03, 0.03),
                 z + 0.04, rad * 0.92, (rr.uniform(-0.08, 0.08), rr.uniform(-0.08, 0.08), rr.uniform(0, 6.28)))

    # a few loose coins near the sword and tail
    for i, (x, y) in enumerate([(1.92, -2.28), (2.42, -1.9), (2.58, -2.42), (1.72, -2.72)]):
        coin("Gold_Coin_Hero_%02d" % (i + 1), x, y, 0.075 + 0.028, rr.uniform(0.09, 0.13),
             (rr.uniform(-0.2, 0.2), rr.uniform(-0.2, 0.2), rr.uniform(0, 6.28)))

    # gems on heap and floor
    gem_mats = [M["gem_ruby"], M["gem_sapphire"], M["gem_emerald"], M["gem_amethyst"]]
    gem_specs = [
        ("Ruby", px + 0.12, py - 0.16, base_z + 1.43, 0.085, 0.095, 0.16, 0),
        ("Sapphire", px - 0.22, py + 0.02, base_z + 1.43, 0.08, 0.085, 0.15, 1),
        ("Emerald", px + 0.28, py + 0.12, base_z + 1.39, 0.08, 0.09, 0.14, 2),
        ("Amethyst", px - 0.08, py + 0.26, base_z + 1.38, 0.075, 0.08, 0.14, 3),
        ("Ruby2", px + 0.62, py - 0.78, 0.075 + 0.09, 0.085, 0.10, 0.13, 0),
        ("Sapphire2", px + 0.24, py - 0.98, 0.075 + 0.065, 0.075, 0.085, 0.1, 1),
        ("Emerald2", px - 0.86, py - 0.65, 0.075 + 0.08, 0.08, 0.09, 0.13, 2),
    ]
    for gi, (nm, x, y, z, sx, sy, sz, mi) in enumerate(gem_specs):
        ax = rr.uniform(-0.2, 0.2)
        basis = (Vector((cos(ax), 0, sin(ax))), Vector((0, cos(ax), -sin(ax) * 0.5)).normalized(), Z)
        ico("Treasure_Gem_%s" % nm, (x, y, z), (sx, sy, sz), [gem_mats[mi]], coll, subdiv=1, r=rr, basis=basis)
        # tiny glint facet cap
        ico("Treasure_Gem_%s_Top" % nm, (x, y, z + sz * 0.48), (sx * 0.62, sy * 0.62, sz * 0.35), [gem_mats[mi]], coll,
            subdiv=1, r=rr, basis=basis)

    # gold goblet on the floor, front-right of the pot
    gx, gy, gz = 0.56, -2.38, 0.075
    gprof = [(0.0, 0.135), (0.025, 0.15), (0.055, 0.055), (0.12, 0.038), (0.21, 0.04), (0.25, 0.085),
             (0.3, 0.165), (0.39, 0.215), (0.47, 0.205), (0.50, 0.175), (0.47, 0.15), (0.36, 0.13), (0.27, 0.075)]
    lathe("Gold_Goblet", (gx, gy, gz), gprof, 9, [M["gold_mid"], M["gold"], M["gold_hi"], M["gold_deep"]], coll, r=rr,
          jitter=0.025, weights=[3, 3, 1.5, 1])
    ico("Gold_Goblet_Gem", (gx + 0.15, gy - 0.14, gz + 0.06), (0.07, 0.075, 0.1), [M["gem_ruby"]], coll, subdiv=1, r=rr)

    # golden key and small stack of coins beside goblet
    for i in range(3):
        coin("Gold_Goblet_Stack_%d" % (i + 1), gx - 0.28 + rr.uniform(-0.015, 0.015), gy + 0.18, gz + 0.03 + i * 0.04,
             0.115, (rr.uniform(-0.12, 0.12), rr.uniform(-0.12, 0.12), 0.3 + i * 0.4))
    print("Coins created:", coin_count)

    # soft magical light from the hoard
    add_light("Light_Gold_Glow", "POINT", (px + 0.05, py - 0.15, 1.86), 18.0, (1.0, 0.59, 0.22), coll, radius=0.5)
    return (px, py)


# ----------------------------------------------------------------------------
# Dragon
# ----------------------------------------------------------------------------
def build_dragon(M, tile_top):
    coll = get_coll("06 • Emerald Dragon")
    rr = random.Random(1776)
    S_MID, S_LIGHT, S_DARK, S_DEEP, S_DEEPEST = M["scale_mid"], M["scale_light"], M["scale_dark"], M["scale_deep"], M["scale_deepest"]
    B_LIGHT, B_MID, B_DARK = M["belly_light"], M["belly"], M["belly_dark"]
    scale_palette = [S_MID, S_LIGHT, S_DARK, S_DEEP]
    scale_weights = [4.0, 2.2, 2.8, 0.8]
    bone_palette = [S_DARK, S_DEEP, S_MID, S_DEEPEST]
    bone_weights = [3.0, 3.0, 0.9, 2.0]
    membrane_palette = [M["membrane_a"], M["membrane_b"], M["membrane_c"], M["membrane_d"]]

    def scale_fn(mats, weights):
        def fn(i, c, n):
            return choose_mat(mats, weights, rr)
        return fn

    # ---- torso ----
    body_c = Vector((0.62, 0.6, 1.58))
    ico("Dragon_Torso", body_c, (1.12, 0.88, 0.95), scale_palette, coll, subdiv=2, r=rr, weights=scale_weights,
        basis=(Vector((0.985, -0.17, 0.0)), Vector((0.17, 0.985, 0.06)), Vector((-0.005, -0.055, 0.998))))
    ico("Dragon_Haunch_R", (1.34, 0.66, 1.16), (0.56, 0.58, 0.68), scale_palette, coll, subdiv=2, r=rr,
        weights=[3.4, 1.4, 3.2, 1.2])
    ico("Dragon_Haunch_L", (-0.08, 0.78, 1.02), (0.45, 0.5, 0.6), scale_palette, coll, subdiv=2, r=rr,
        weights=[3, 1.2, 3.4, 1.4])
    # chest and golden belly patch
    ico("Dragon_Chest", (0.38, 0.02, 1.43), (0.62, 0.48, 0.68), scale_palette, coll, subdiv=2, r=rr,
        weights=[3.6, 2.0, 2.8, 1.0])
    ico("Dragon_Belly_Chest", (0.34, -0.24, 1.23), (0.5, 0.28, 0.5), [B_LIGHT, B_MID, B_DARK, B_MID], coll, subdiv=2,
        r=rr, weights=[2.2, 3.2, 1.2, 1.0], basis=(Vector((0.96, -0.28, 0)), Vector((0, 0.45, 0.9)).normalized(), Vector((0, 0, 1))))
    for i, zz in enumerate((0.98, 1.14, 1.30, 1.46)):
        w = 0.46 - i * 0.035
        ico("Dragon_Belly_Plate_%d" % (i + 1), (0.36 - i * 0.018, -0.33 + i * 0.025, zz),
            (w, 0.19, 0.075), [B_LIGHT, B_MID, B_DARK], coll, subdiv=1, r=rr, weights=[2.3, 2.2, 0.8],
            basis=(Vector((0.97, -0.24, 0)), Vector((0.24, 0.97, 0)), Vector((0, -0.2, 0.98)).normalized()))

    # ---- neck ----
    neck_pts = [Vector(p) for p in [(0.3, 0.36, 1.9), (0.08, 0.1, 2.44), (-0.12, -0.14, 2.9),
                                    (-0.38, -0.38, 3.04), (-0.62, -0.56, 2.9), (-0.79, -0.68, 2.68)]]
    neck_rad = [0.64, 0.53, 0.43, 0.36, 0.33, 0.35]

    def neck_fn(c, n, i):
        if n.z < -0.3:
            return 2 if i % 2 == 0 else 3
        if n.z < -0.08 and (n.x < 0.25):
            return 2
        return 1 if rr.random() < 0.32 else 0

    tube("Dragon_Neck", neck_pts, neck_rad, [S_MID, S_DARK, B_MID, B_LIGHT], coll, sides=9, r=rr, jitter=0.065,
         mat_fn=neck_fn, twist=0.06)
    # shoulder transition
    ico("Dragon_NeckBase", (0.3, 0.3, 2.06), (0.68, 0.63, 0.6), [S_MID, S_DARK, S_LIGHT], coll, subdiv=2, r=rr,
        weights=[3.5, 2.6, 1.2])

    # ---- tail ----
    tail_pts = [Vector(p) for p in [
        (1.15, 1.12, 1.44), (1.62, 1.4, 1.06), (2.24, 1.5, 0.64), (2.92, 1.28, 0.36),
        (3.38, 0.74, 0.28), (3.47, 0.12, 0.24), (3.2, -0.4, 0.22), (2.7, -0.64, 0.22),
        (2.28, -0.44, 0.24), (2.1, -0.1, 0.34), (2.16, 0.12, 0.5)]]
    tail_rad = [0.45, 0.39, 0.32, 0.26, 0.21, 0.175, 0.145, 0.115, 0.092, 0.075, 0.055]

    def tail_fn(c, n, i):
        if n.z < -0.25:
            return 2 if i % 2 == 0 else 3
        if n.z > 0.42:
            return 1 if rr.random() < 0.5 else 0
        return 1 if rr.random() < 0.35 else 0

    tube("Dragon_Tail", tail_pts, tail_rad, [S_MID, S_DARK, B_MID, B_LIGHT], coll, sides=8, r=rr, jitter=0.07,
         mat_fn=tail_fn, twist=-0.07)
    # tail spade (double cone flattened, like a leaf blade)
    t_end = tail_pts[-1]
    t_dir = (tail_pts[-1] - tail_pts[-2]).normalized()
    side_v = Vector((0.55, 0.75, 0.35)).normalized()
    side_v = (side_v - t_dir * side_v.dot(t_dir)).normalized()
    up_v = t_dir.cross(side_v).normalized()
    spade_basis = (side_v, up_v, t_dir)
    ico("Dragon_Tail_Spade_Main", t_end + t_dir * 0.2, (0.24, 0.085, 0.3), [M["membrane_b"], M["membrane_c"], M["membrane_a"]],
        coll, subdiv=1, r=rr, basis=spade_basis, weights=[3, 2, 1])
    ico("Dragon_Tail_Spade_Tip", t_end + t_dir * 0.48, (0.11, 0.055, 0.17), [S_DARK, S_DEEP], coll, subdiv=1, r=rr,
        basis=spade_basis, weights=[1, 2])
    spike("Dragon_Tail_Spade_Point", t_end + t_dir * 0.52, t_end + t_dir * 0.78, 0.075, [M["horn"], M["spike"]], coll,
          sides=4, r=rr, weights=[2, 1])

    # ---- dorsal spikes (body, neck, tail) ----
    def add_spike(name, base, dirv, length, rad, mats=None, sides=4):
        d = Vector(dirv).normalized()
        spike(name, Vector(base), Vector(base) + d * length, rad, mats or [M["spike"], M["horn"], M["horn_dark"]],
              coll, sides=sides, r=rr, weights=[3, 2, 1])

    for i, (bp, ln, rd) in enumerate([((1.42, 0.66, 2.2), 0.34, 0.125), ((1.12, 0.62, 2.42), 0.42, 0.135),
                                      ((0.8, 0.59, 2.5), 0.45, 0.14), ((0.48, 0.55, 2.44), 0.4, 0.13),
                                      ((0.22, 0.48, 2.28), 0.34, 0.115)]):
        add_spike("Dragon_Spike_Back_%d" % (i + 1), bp, (-0.33, 0.1, 1.0), ln, rd)
    # neck spikes - positioned along the upper/back ridge
    nsp = [((-0.015, 0.24, 2.7), (0.12, 0.36, 1.0), 0.42, 0.115),
           ((-0.18, -0.02, 3.08), (0.08, 0.36, 1.0), 0.4, 0.11),
           ((-0.4, -0.26, 3.25), (0.02, 0.32, 1.0), 0.34, 0.1),
           ((-0.62, -0.46, 3.12), (0.0, 0.32, 1.0), 0.3, 0.09),
           ((-0.76, -0.6, 2.92), (0.0, 0.3, 1.0), 0.26, 0.08),
           ((-0.84, -0.7, 2.76), (0.03, 0.28, 1.0), 0.21, 0.07)]
    for i, (bp, dv, ln, rd) in enumerate(nsp):
        add_spike("Dragon_Spike_Neck_%d" % (i + 1), bp, dv, ln, rd)
    # tail spikes along the upper side
    for i in range(1, len(tail_pts) - 1):
        bp = tail_pts[i] + Vector((0, 0.03, tail_rad[i] * 0.82))
        dv = Vector((0.28, 0.3, 1.0))
        add_spike("Dragon_Spike_Tail_%d" % (i + 1), bp, dv, 0.4 - 0.034 * i, 0.115 - 0.009 * i)

    # ---- legs ----
    def build_leg(tag, shoulder, elbow, wrist, foot, toe_offsets, scl_foot=(0.29, 0.36, 0.2)):
        pts = [Vector(shoulder), Vector(elbow), Vector(wrist)]
        rads = [0.4, 0.33, 0.245]

        def leg_fn(c, n, i):
            if n.z < -0.25:
                return 1 if rr.random() < 0.5 else 2
            return 0 if rr.random() < 0.55 else 1

        tube("Dragon_Foreleg_%s" % tag, pts, rads, [S_MID, S_DARK, S_LIGHT], coll, sides=8, r=rr, jitter=0.065,
             mat_fn=leg_fn, twist=0.08)
        # elbow scale/spike
        add_spike("Dragon_Elbow_%s" % tag, Vector(elbow) + Vector((0, 0.15, 0.05)),
                  Vector((0.15, 0.9, 0.55)), 0.28, 0.085, [M["spike"], M["horn_dark"]])
        foot = Vector(foot)
        ico("Dragon_Foot_%s" % tag, foot + Vector((0, -0.05, 0.0)), scl_foot,
            [S_MID, S_DARK, S_LIGHT, S_DEEP], coll, subdiv=2, r=rr, weights=[3.5, 2.8, 1.2, 1.0])
        # toes
        for k, (ox, oy) in enumerate(toe_offsets):
            base = foot + Vector((ox * 0.22, -0.16, -0.01))
            mid = foot + Vector((ox * 0.65, oy * 0.68, -0.035))
            end = foot + Vector((ox, oy, -0.065))
            tube("Dragon_Toe_%s_%d" % (tag, k + 1), [base, mid, end], [0.115, 0.105, 0.082],
                 [S_MID, S_DARK, S_LIGHT], coll, sides=6, r=rr, jitter=0.05, mat_fn=lambda c, n, i: 0 if rr.random() < 0.55 else 1)
            # claw
            dvec = Vector((ox, oy, 0)).normalized()
            ctip = end + dvec * 0.24 + Vector((0, 0, -0.045))
            spike("Dragon_Claw_%s_%d" % (tag, k + 1), end + Vector((0, 0, 0.012)), ctip, 0.068,
                  [M["claw"], M["horn"], M["horn_dark"]], coll, sides=5, r=rr, weights=[3, 2, 1])
        # heel spur
        spike("Dragon_HeelClaw_%s" % tag, foot + Vector((0, 0.15, 0.04)), foot + Vector((0, 0.43, -0.04)), 0.06,
              [M["claw"], M["horn_dark"]], coll, sides=4, r=rr, weights=[2, 1])

    # front legs: framing the pot on left and right
    build_leg("Front_R", (0.82, -0.02, 1.5), (1.02, -0.52, 0.98), (0.36, -0.94, 0.43), (-0.02, -1.22, 0.22),
              [(-0.28, -0.4), (-0.06, -0.46), (0.16, -0.36)], scl_foot=(0.29, 0.37, 0.2))
    build_leg("Front_L", (0.02, -0.04, 1.5), (-0.82, -0.5, 0.93), (-1.62, -0.84, 0.42), (-1.9, -1.06, 0.22),
              [(-0.26, -0.38), (0.0, -0.47), (0.25, -0.34)], scl_foot=(0.28, 0.36, 0.2))
    # shoulder caps
    ico("Dragon_Shoulder_R", (0.86, 0.02, 1.55), (0.43, 0.42, 0.52), [S_MID, S_DARK, S_LIGHT], coll, subdiv=2, r=rr,
        weights=[3.5, 2.6, 1.2])
    ico("Dragon_Shoulder_L", (0.03, 0.0, 1.52), (0.42, 0.4, 0.5), [S_MID, S_DARK, S_LIGHT], coll, subdiv=2, r=rr,
        weights=[3.5, 2.6, 1.2])

    # hind legs
    def build_hind(tag, thigh, knee, ankle, foot, toe_offsets, thigh_scale):
        ico("Dragon_Thigh_%s" % tag, thigh, thigh_scale, [S_MID, S_DARK, S_LIGHT, S_DEEP], coll, subdiv=2, r=rr,
            weights=[3.6, 3.0, 1.1, 1.0], basis=(Vector((0.94, -0.33, 0.05)), Vector((0.33, 0.94, 0.05)), Vector((-0.02, -0.03, 1.0))))
        pts = [Vector(thigh) + Vector((0.02, -0.08, -0.15)), Vector(knee), Vector(ankle)]
        tube("Dragon_HindShin_%s" % tag, pts, [0.37, 0.29, 0.21], [S_MID, S_DARK, S_LIGHT], coll, sides=8, r=rr,
             jitter=0.065, mat_fn=lambda c, n, i: 0 if rr.random() < 0.6 else 1, twist=0.08)
        f = Vector(foot)
        ico("Dragon_HindFoot_%s" % tag, f + Vector((0, -0.06, 0.0)), (0.3, 0.37, 0.2), [S_MID, S_DARK, S_LIGHT], coll,
            subdiv=2, r=rr, weights=[3.5, 2.8, 1.2])
        for k, (ox, oy) in enumerate(toe_offsets):
            base = f + Vector((ox * 0.22, -0.16, -0.01))
            mid = f + Vector((ox * 0.65, oy * 0.68, -0.035))
            end = f + Vector((ox, oy, -0.065))
            tube("Dragon_HindToe_%s_%d" % (tag, k + 1), [base, mid, end], [0.115, 0.105, 0.08],
                 [S_MID, S_DARK, S_LIGHT], coll, sides=6, r=rr, jitter=0.05, mat_fn=lambda c, n, i: 0 if rr.random() < 0.55 else 1)
            dvec = Vector((ox, oy, 0)).normalized()
            spike("Dragon_HindClaw_%s_%d" % (tag, k + 1), end + Vector((0, 0, 0.012)),
                  end + dvec * 0.23 + Vector((0, 0, -0.045)), 0.066, [M["claw"], M["horn"], M["horn_dark"]], coll,
                  sides=5, r=rr, weights=[3, 2, 1])

    build_hind("R", (1.34, 0.66, 1.12), (1.78, 0.38, 0.64), (1.62, 0.18, 0.33), (1.45, -0.04, 0.22),
               [(-0.27, -0.37), (0.0, -0.45), (0.26, -0.35)], (0.55, 0.58, 0.69))
    build_hind("L", (-0.08, 0.78, 1.02), (-0.47, 0.56, 0.58), (-0.44, 0.12, 0.3), (-0.56, -0.12, 0.22),
               [(-0.25, -0.35), (0.0, -0.42), (0.24, -0.32)], (0.43, 0.48, 0.58))

    # ---- head ----
    Hc = Vector((-0.9, -0.75, 2.5))
    f = Vector((-0.52, -0.7, -0.4)).normalized()
    s = Z.cross(f).normalized()
    u = f.cross(s).normalized()
    HB = (s, u, f)

    def HL(x, y, z):
        return Hc + s * x + u * y + f * z

    ico("Dragon_Head_Skull", HL(0, 0.02, 0.0), (0.41, 0.34, 0.46), [S_MID, S_DARK, S_LIGHT, S_DEEP], coll,
        subdiv=2, basis=HB, r=rr, weights=[3.5, 2.8, 1.3, 0.8])
    ico("Dragon_Head_Snout", HL(0, -0.02, 0.48), (0.285, 0.215, 0.38), [S_MID, S_LIGHT, S_DARK], coll,
        subdiv=2, basis=HB, r=rr, weights=[3.3, 1.6, 2.5])
    ico("Dragon_Head_Nose", HL(0, 0.035, 0.8), (0.215, 0.15, 0.175), [S_MID, S_DARK, S_LIGHT], coll,
        subdiv=2, basis=HB, r=rr, weights=[3.2, 2.6, 1.2])
    # nostrils
    for sg in (-1, 1):
        ico("Dragon_Nostril_%s" % ("L" if sg < 0 else "R"), HL(sg * 0.085, 0.135, 0.855),
            (0.04, 0.03, 0.046), [M["pupil"]], coll, subdiv=1, basis=HB, r=rr)
    # open dark mouth gap
    ico("Dragon_Mouth_Inside", HL(0, -0.14, 0.52), (0.22, 0.085, 0.31), [M["mouth"]], coll,
        subdiv=2, basis=HB, r=rr)
    # lower jaw (tilted down slightly)
    jaw_q = Quaternion(s, -0.17)
    jb = (jaw_q @ s, jaw_q @ u, jaw_q @ f)

    def JL(x, y, z):
        return Hc + jb[0] * x + jb[1] * y + jb[2] * z

    ico("Dragon_Head_Jaw", JL(0, -0.235, 0.42), (0.215, 0.095, 0.365), [B_MID, B_DARK, B_LIGHT, S_DARK], coll,
        subdiv=2, basis=jb, r=rr, weights=[2.6, 1.2, 1.4, 1.8])
    ico("Dragon_Head_JawTip", JL(0, -0.235, 0.76), (0.16, 0.075, 0.12), [B_MID, B_DARK, B_LIGHT], coll,
        subdiv=2, basis=jb, r=rr, weights=[2.2, 1.2, 1.6])
    # upper teeth along both sides
    for sg in (-1, 1):
        tag = "L" if sg < 0 else "R"
        for k, (zz, yy, ln, rd) in enumerate([(0.38, -0.155, 0.115, 0.036), (0.51, -0.16, 0.13, 0.04),
                                               (0.64, -0.145, 0.13, 0.04), (0.76, -0.115, 0.175, 0.046),
                                               (0.86, -0.065, 0.15, 0.04)]):
            bx = sg * (0.235 - (zz - 0.4) * 0.19)
            base = HL(bx, yy, zz)
            tip = base + (jb[1] * -1.0 + jb[2] * 0.12 + jb[0] * sg * 0.12) * ln
            spike("Dragon_UpperFang_%s_%d" % (tag, k + 1), base, tip, rd, [M["teeth"], M["horn"]], coll, sides=4, r=rr,
                  weights=[3, 1])
        # lower teeth
        for k, (zz, ln) in enumerate([(0.53, 0.095), (0.68, 0.12), (0.8, 0.135)]):
            bx = sg * (0.175 - (zz - 0.5) * 0.1)
            base = JL(bx, -0.155, zz)
            tip = base + (jb[1] * 1.0 + jb[2] * 0.1) * ln
            spike("Dragon_LowerFang_%s_%d" % (tag, k + 1), base, tip, 0.033, [M["teeth"], M["horn"]], coll, sides=4,
                  r=rr, weights=[3, 1])

    # eyes with slit pupils and heavy brows
    for sg in (-1, 1):
        tag = "L" if sg < 0 else "R"
        eye_c = HL(sg * 0.305, 0.135, 0.265)
        ico("Dragon_Eye_%s" % tag, eye_c, (0.062, 0.108, 0.122), [M["eye"]], coll, subdiv=2, basis=HB, r=rr)
        # slit pupil pushed just outward
        ico("Dragon_Pupil_%s" % tag, eye_c + s * (sg * 0.045), (0.03, 0.032, 0.092), [M["pupil"]], coll,
            subdiv=1, basis=HB, r=rr)
        # brow ridge
        ico("Dragon_Brow_%s" % tag, HL(sg * 0.285, 0.255, 0.25), (0.145, 0.09, 0.3), [S_DARK, S_MID, S_DEEP], coll,
            subdiv=2, basis=HB, r=rr, weights=[3.4, 2.2, 1.0])
        # brow spike
        add_spike("Dragon_BrowSpike_%s" % tag, HL(sg * 0.35, 0.28, 0.13), s * sg * 0.5 + u * 0.55 - f * 0.35,
                  0.24, 0.065, [M["spike"], M["horn_dark"], M["horn"]])
        # cheek spikes
        for k, (zz, ln, rd) in enumerate([(0.06, 0.28, 0.075), (-0.1, 0.24, 0.065), (-0.22, 0.18, 0.055)]):
            base = HL(sg * 0.355, -0.015, zz)
            dirv = s * sg * 0.8 + u * (0.05 + k * 0.05) - f * 0.5
            add_spike("Dragon_CheekSpike_%s_%d" % (tag, k + 1), base, dirv, ln, rd, [M["spike"], M["horn_dark"], M["horn"]])
        # small ear / frill membrane between horns and cheek
        p0 = HL(sg * 0.3, 0.2, 0.02)
        p1 = HL(sg * 0.52, 0.33, -0.12)
        p2 = HL(sg * 0.56, 0.12, -0.3)
        p3 = HL(sg * 0.38, -0.02, -0.08)
        mesh_obj("Dragon_EarFrill_%s" % tag, [p0, p1, p2, p3], [(0, 1, 2), (0, 2, 3)],
                 [M["membrane_b"], M["membrane_a"], M["membrane_c"]], coll, [2, 1])
        # main horn: base at top/back of skull sweeping back, up and out
        hp = [HL(sg * 0.205, 0.235, -0.08), HL(sg * 0.265, 0.43, -0.26), HL(sg * 0.335, 0.6, -0.5),
              HL(sg * 0.41, 0.69, -0.76), HL(sg * 0.48, 0.68, -0.98), HL(sg * 0.53, 0.62, -1.12)]
        tube("Dragon_Horn_Main_%s" % tag, hp, [0.125, 0.115, 0.098, 0.075, 0.05, 0.018],
             [M["horn"], M["horn_dark"], M["horn_light"], M["spike"]], coll, sides=6, r=rr, jitter=0.035,
             weights=[4, 1.5, 1.8, 1.0])
        # secondary horn (outer, shorter)
        hp2 = [HL(sg * 0.3, 0.16, -0.03), HL(sg * 0.42, 0.3, -0.16), HL(sg * 0.5, 0.38, -0.35), HL(sg * 0.57, 0.38, -0.55)]
        tube("Dragon_Horn_Second_%s" % tag, hp2, [0.085, 0.075, 0.052, 0.018],
             [M["horn"], M["horn_dark"], M["horn_light"]], coll, sides=5, r=rr, jitter=0.035, weights=[3, 1.5, 1.5])

    # crest spikes along top midline of skull
    for k, (zz, yy, ln, rd) in enumerate([(0.34, 0.335, 0.23, 0.055), (0.16, 0.37, 0.3, 0.062),
                                           (-0.04, 0.38, 0.32, 0.065), (-0.24, 0.34, 0.28, 0.06)]):
        base = HL(0, yy, zz)
        add_spike("Dragon_Crest_%d" % (k + 1), base, u * 0.92 - f * 0.36, ln, rd, [M["spike"], M["horn_dark"], M["horn_light"]])
    # nose ridge horn
    add_spike("Dragon_NoseHorn", HL(0, 0.195, 0.64), u * 0.92 - f * 0.3, 0.17, 0.055, [M["spike"], M["horn"]])

    # ---- wings ----
    def build_wing(sign):
        tag = "R" if sign > 0 else "L"
        bx = 0.68
        S = Vector((bx + 0.35 * sign, 1.12, 2.2))
        E = Vector((bx + 0.92 * sign, 1.34, 3.12))
        W = Vector((bx + 1.42 * sign, 1.23, 3.42))
        F1 = Vector((bx + 1.68 * sign, 1.43, 4.56))
        F2 = Vector((bx + 3.02 * sign, 1.47, 4.36))
        F3 = Vector((bx + 3.55 * sign, 1.31, 3.34))
        F4 = Vector((bx + 3.15 * sign, 1.1, 2.52))
        A = Vector((bx + 1.15 * sign, 1.02, 1.62))

        # arm bones
        tube("Dragon_WingArm_%s" % tag, [S, E, W], [0.2, 0.16, 0.115],
             [S_DARK, S_DEEP, S_MID, S_DEEPEST], coll, sides=7, r=rr, jitter=0.055,
             weights=bone_weights, twist=0.08 * sign)
        ico("Dragon_WingShoulder_%s" % tag, S, (0.26, 0.25, 0.25), [S_DARK, S_DEEP, S_MID], coll, subdiv=2, r=rr,
            weights=[3, 2.5, 1.2])
        # finger bones (leading F1 is the wing tip)
        for k, (tip, r0, r1) in enumerate([(F1, 0.125, 0.04), (F2, 0.11, 0.034), (F3, 0.105, 0.032),
                                           (F4, 0.10, 0.03), (A, 0.12, 0.055)]):
            midp = W.lerp(tip, 0.55) + Vector((0, 0.03, 0.07))
            tube("Dragon_WingFinger_%s_%d" % (tag, k + 1), [W, midp, tip], [r0, (r0 + r1) * 0.55, r1],
                 [S_DARK, S_DEEP, S_MID, S_DEEPEST], coll, sides=6, r=rr, jitter=0.04, weights=bone_weights)

        # wrist spur
        dsp = Vector((sign * 0.22, -0.08, 0.4)).normalized()
        add_spike("Dragon_WingWristSpur_%s" % tag, W, dsp, 0.36, 0.075, [M["spike"], M["horn"], M["horn_dark"]])

        # membrane panels: scalloped trailing edge
        tips = [F1, F2, F3, F4, A]
        mem_mats = [M["membrane_a"], M["membrane_b"], M["membrane_c"], M["membrane_d"]]
        outer_choices = [1, 2, 1, 0]  # outer scallop mats
        for k in range(4):
            fa, fb = tips[k], tips[k + 1]
            mid = (fa + fb) * 0.5
            V = W.lerp(mid, 0.7 if k < 3 else 0.64) + Vector((0, 0.02, -0.115))
            verts = [W, fa, V, fb]
            # inner triangles vs fold
            faces = [(0, 1, 2), (0, 2, 3)]
            inner_choice = [3, 1, 1, 0][k]
            fm = [inner_choice, outer_choices[k]]
            mesh_obj("Dragon_WingMembrane_%s_%d" % (tag, k + 1), verts, faces, mem_mats, coll, fm)
            # small extra fold triangle to catch light near the leading tip
            if k < 3:
                Mpt = fa.lerp(fb, 0.45)
                V2 = W.lerp((fa + fb) * 0.5, 0.56) + Vector((0, 0.025, -0.045))
                verts2 = [W.lerp(fa, 0.55), fa, Mpt, V2]
                mesh_obj("Dragon_WingMembraneFold_%s_%d" % (tag, k + 1), verts2, [(0, 1, 2), (0, 2, 3)],
                         mem_mats, coll, [2 if k == 1 else 1, 1])
        # trailing membrane strip attaching to the flank
        tri_a = [A, W, Vector((bx + 0.95 * sign, 1.0, 1.96))]
        mesh_obj("Dragon_WingMembraneRoot_%s" % tag, tri_a, [(0, 1, 2)], mem_mats, coll, [0])
        # talon tips on fingers
        for k, tip in enumerate(tips[:4]):
            d = (tip - W).normalized()
            spike("Dragon_WingTalon_%s_%d" % (tag, k + 1), tip - d * 0.06, tip + d * 0.18, 0.055,
                  [M["claw"], M["horn"], M["horn_dark"]], coll, sides=4, r=rr, weights=[3, 2, 1])

    build_wing(1)
    build_wing(-1)

    # print overall extents for sanity
    print("Dragon built. Torso at", tuple(body_c), "Head at", tuple(Hc))


def build_scene():
    scene = bpy.context.scene
    reset_scene()
    M = setup_materials()
    c_base = get_coll("01 • Diorama Base")
    out = build_platform(M)
    build_rune_circle(M, POT_XY, 1.23)
    W, ZS, H, C, R, AMAX = build_walls(M)

    # banners: a large one on the back wall and a smaller one on the left return wall
    bcol = get_coll("03 • Dungeon Walls")
    build_banner(M, 2.68, 3.2, 2.85, bcol, seed=17, body_h=1.3, tail_h=0.26, emblem_t=0.92)
    build_side_banner(M, -4.315, 0.92, 2.25, bcol, seed=31)

    # torches
    light_col = get_coll("07 • Lights & Atmosphere")
    f1 = build_torch(M, (-3.45, 2.86, 2.3), "Back_L", bcol, wall="back", seed=21)
    f2 = build_torch(M, (3.45, 2.86, 2.3), "Back_R", bcol, wall="back", seed=22)
    f3 = build_torch(M, (-4.3, 1.55, 2.25), "Left", bcol, wall="left", seed=23)

    # props
    prop_col = get_coll("04 • Props & Debris")
    build_barrel(M, (-3.55, 2.1, 0.075), prop_col, seed=31)
    build_crate(M, (3.52, 2.08, 0.075), -0.17, 0.95, prop_col, seed=33)
    # a small crate / box sitting on top of the big crate
    build_crate(M, (3.46, 2.1, 0.98), 0.25, 0.55, prop_col, seed=34)
    build_sword(M, (2.08, -2.0, 0.055), (0.12, -0.23, 0.32), prop_col)
    build_rubble(M, prop_col)

    # treasure and dragon
    build_treasure(M, {})
    build_dragon(M, {})

    # ---------------- ground / backdrop ----------------
    ground_col = get_coll("07 • Lights & Atmosphere")
    obb("Backdrop_Ground", (0, 0, -0.775), (90, 90, 0.08), [M["ground"]], ground_col)

    # ---------------- camera ----------------
    cam_data = bpy.data.cameras.new("Diorama_Camera")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 13.0
    cam_data.lens = 50
    cam = bpy.data.objects.new("Diorama_Camera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    target = Vector((-0.08, 0.12, 1.72))
    cam.location = Vector((9.0, -15.6, 8.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200

    # ---------------- lights ----------------
    # soft warm key from front-left, cool fill/rim from back-left and back-top
    key = add_light("Light_Key_Warm", "AREA", (-6.5, -6.5, 8.2), 1280.0, (1.0, 0.66, 0.43), light_col, size=5.5)
    key.rotation_euler = (Vector((0, 0, 1.4)) - Vector(key.location)).to_track_quat("-Z", "Y").to_euler()
    fill = add_light("Light_Fill_Cool", "AREA", (6.5, -7.5, 5.2), 310.0, (0.38, 0.56, 0.95), light_col, size=5.0)
    fill.rotation_euler = (Vector((0.2, 0.0, 1.5)) - Vector(fill.location)).to_track_quat("-Z", "Y").to_euler()
    rim = add_light("Light_Rim_Moon", "AREA", (-3.0, 5.0, 7.5), 950.0, (0.36, 0.58, 1.0), light_col, size=4.0)
    rim.rotation_euler = (Vector((0.2, 0.6, 2.1)) - Vector(rim.location)).to_track_quat("-Z", "Y").to_euler()
    top = add_light("Light_Top_Warm", "AREA", (2.0, -1.0, 9.0), 390.0, (1.0, 0.78, 0.55), light_col, size=4.0)
    top.rotation_euler = (Vector((0.0, 0.5, 1.4)) - Vector(top.location)).to_track_quat("-Z", "Y").to_euler()
    # cool magical glow from the gate
    gate_glow = add_light("Light_Gate_Glow", "POINT", (0.0, 2.9, 1.75), 55.0, (0.22, 0.58, 1.0), light_col, radius=0.5)
    # green under/rim from gold? tiny warm kicker near front-right
    kicker = add_light("Light_Front_Rim", "AREA", (5.5, -3.5, 2.0), 190.0, (1.0, 0.55, 0.3), light_col, size=3.0)
    kicker.rotation_euler = (Vector((0.4, 0.2, 1.6)) - Vector(kicker.location)).to_track_quat("-Z", "Y").to_euler()

    # ---------------- world ----------------
    world = bpy.data.worlds.get("Dungeon_World") or bpy.data.worlds.new("Dungeon_World")
    scene.world = world
    world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        bg = world.node_tree.nodes.new("ShaderNodeBackground")
        outn = next((n for n in world.node_tree.nodes if n.type == "OUTPUT_WORLD"), None)
        if outn is None:
            outn = world.node_tree.nodes.new("ShaderNodeOutputWorld")
        world.node_tree.links.new(bg.outputs[0], outn.inputs[0])
    bg.inputs[0].default_value = (*hex_lin("#050b16"), 1.0)
    bg.inputs[1].default_value = 0.32

    # ---------------- render settings ----------------
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 96
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as e:
        print("denoiser:", e)
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.sample_clamp_indirect = 8.0
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1200
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = RENDER_FILE
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.16
    scene.view_settings.gamma = 1.0

    # ---------------- compositor: subtle bloom ----------------
    try:
        ng = bpy.data.node_groups.new("Dungeon_Compositor", "CompositorNodeTree")
        ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        gl.inputs["Type"].default_value = "Bloom"
        gl.inputs["Quality"].default_value = "High"
        gl.inputs["Threshold"].default_value = 0.62
        gl.inputs["Smoothness"].default_value = 0.25
        gl.inputs["Strength"].default_value = 0.55
        gl.inputs["Saturation"].default_value = 1.0
        gl.inputs["Size"].default_value = 0.58
        outn = ng.nodes.new("NodeGroupOutput")
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs["Image"], outn.inputs[0])
        scene.compositing_node_group = ng
    except Exception as e:
        print("Compositor setup failed:", e)

    # view layer settings
    try:
        scene.render.use_compositing = True
        scene.render.use_sequencer = False
    except Exception as e:
        print("render flags:", e)

    bpy.context.view_layer.update()

    # keep the generator script inside the .blend for easy tweaking
    try:
        txt = bpy.data.texts.get("build_dungeon.py") or bpy.data.texts.new("build_dungeon.py")
        txt.clear()
        txt.write(open(Path(__file__).resolve(), "r", encoding="utf-8").read())
    except Exception as e:
        print("Could not embed generator script:", e)

    # save
    bpy.ops.wm.save_as_mainfile(filepath=SCENE_FILE)
    print("Saved:", SCENE_FILE)
    return scene


if __name__ == "__main__":
    build_scene()
