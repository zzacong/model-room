"""Stage 4c: striped hammock, surfboards, beach towel and hat in the foreground."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import (  # noqa: E402
    BLEND_PATH, ensure_collection, new_node, principled, sand_height, select_only, apply_modifier,
    smooth_mesh,
)
from palm import trunk_point_world  # noqa: E402
from instancing import instance, proto_map  # noqa: E402

CREAM = (0.86, 0.76, 0.56)
CORAL = (0.72, 0.17, 0.085)
TEAL = (0.02, 0.31, 0.30)
MUSTARD = (0.82, 0.56, 0.12)


def mesh_from_grid(name, verts, faces, uvs, col, mats, smooth=True, solidify=None, subsurf=None):
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for poly_idx, poly in enumerate(mesh.polygons):
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            uv.data[li].uv = uvs[vi]
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    if solidify:
        mod = obj.modifiers.new("Thickness", "SOLIDIFY")
        mod.thickness = solidify
        mod.offset = 0.0
        apply_modifier(obj, mod.name)
    if subsurf:
        mod = obj.modifiers.new("Smooth", "SUBSURF")
        mod.levels = subsurf
        mod.render_levels = subsurf
        apply_modifier(obj, mod.name)
    return obj


def make_striped_fabric(name, stops, stripes=9.0, sheen=0.28, rough=0.86):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = principled(nt)
    uv = new_node(nt, "ShaderNodeUVMap", (-1000, 150))
    uv.uv_map = "UVMap"
    sep = new_node(nt, "ShaderNodeSeparateXYZ", (-800, 150))
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    mul = new_node(nt, "ShaderNodeMath", (-610, 150))
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = stripes
    nt.links.new(sep.outputs["X"], mul.inputs[0])
    fr = new_node(nt, "ShaderNodeMath", (-430, 150))
    fr.operation = "FRACT"
    nt.links.new(mul.outputs["Value"], fr.inputs[0])
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.location = (-230, 170)
    r.color_ramp.interpolation = "CONSTANT"
    el = r.color_ramp.elements
    while len(el) > 1:
        el.remove(el[-1])
    el[0].position = stops[0][0]
    el[0].color = (*stops[0][1], 1.0)
    for pos, colr in stops[1:]:
        e = el.new(pos)
        e.color = (*colr, 1.0)
    nt.links.new(fr.outputs["Value"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Sheen Weight"].default_value = sheen
    bsdf.inputs["Sheen Roughness"].default_value = 0.55
    bsdf.inputs["Specular IOR Level"].default_value = 0.28

    # woven thread bump on the UV grid
    mp = new_node(nt, "ShaderNodeMapping", (-820, -230))
    mp.inputs["Scale"].default_value = (150.0, 34.0, 1.0)
    nt.links.new(uv.outputs["UV"], mp.inputs["Vector"])
    noise = new_node(nt, "ShaderNodeTexNoise", (-600, -230))
    noise.inputs["Scale"].default_value = 1.6
    noise.inputs["Detail"].default_value = 1.5
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    bump = new_node(nt, "ShaderNodeBump", (-330, -230))
    bump.inputs["Strength"].default_value = 0.28
    bump.inputs["Distance"].default_value = 0.006
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_surf_material(name, resin, stringer, rail, band_col=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = principled(nt)
    uv = new_node(nt, "ShaderNodeUVMap", (-1200, 150))
    uv.uv_map = "UVMap"
    sep = new_node(nt, "ShaderNodeSeparateXYZ", (-1000, 150))
    nt.links.new(uv.outputs["UV"], sep.inputs["Vector"])
    # across-board coordinate -> centre stringer, resin field, cream rail band
    sub = new_node(nt, "ShaderNodeMath", (-810, 250))
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["X"], sub.inputs[0])
    ab = new_node(nt, "ShaderNodeMath", (-640, 250))
    ab.operation = "ABSOLUTE"
    nt.links.new(sub.outputs["Value"], ab.inputs[0])
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.location = (-440, 250)
    r.color_ramp.interpolation = "CONSTANT"
    el = r.color_ramp.elements
    el[0].position = 0.0; el[0].color = (*stringer, 1)
    el[1].position = 0.030; el[1].color = (*resin, 1)
    e2 = el.new(0.432); e2.color = (*rail, 1)
    nt.links.new(ab.outputs["Value"], r.inputs["Fac"])
    color_out = r.outputs["Color"]

    if band_col is not None:
        # two retro bands across the deck near the middle
        def between(lo, hi, y):
            g1 = new_node(nt, "ShaderNodeMath", (-800, y)); g1.operation = "GREATER_THAN"; g1.inputs[1].default_value = lo
            g2 = new_node(nt, "ShaderNodeMath", (-800, y - 110)); g2.operation = "LESS_THAN"; g2.inputs[1].default_value = hi
            nt.links.new(sep.outputs["Y"], g1.inputs[0]); nt.links.new(sep.outputs["Y"], g2.inputs[0])
            mm = new_node(nt, "ShaderNodeMath", (-620, y - 40)); mm.operation = "MULTIPLY"
            nt.links.new(g1.outputs["Value"], mm.inputs[0]); nt.links.new(g2.outputs["Value"], mm.inputs[1])
            return mm
        b1 = between(0.505, 0.545, -100)
        b2 = between(0.565, 0.580, -350)
        add1 = new_node(nt, "ShaderNodeMath", (-440, -140)); add1.operation = "MAXIMUM"
        nt.links.new(b1.outputs["Value"], add1.inputs[0]); nt.links.new(b2.outputs["Value"], add1.inputs[1])
        # keep the centre stringer on top of the bands
        str_mask = new_node(nt, "ShaderNodeMath", (-440, 60)); str_mask.operation = "LESS_THAN"; str_mask.inputs[1].default_value = 0.028
        nt.links.new(ab.outputs["Value"], str_mask.inputs[0])
        inv_str = new_node(nt, "ShaderNodeMath", (-250, 60)); inv_str.operation = "SUBTRACT"; inv_str.inputs[0].default_value = 1.0
        nt.links.new(str_mask.outputs["Value"], inv_str.inputs[1])
        final_mask = new_node(nt, "ShaderNodeMath", (-70, -40)); final_mask.operation = "MULTIPLY"
        nt.links.new(add1.outputs["Value"], final_mask.inputs[0]); nt.links.new(inv_str.outputs["Value"], final_mask.inputs[1])
        mix = new_node(nt, "ShaderNodeMixRGB", (110, 200))
        mix.blend_type = "MIX"
        mix.inputs["Color2"].default_value = (*band_col, 1)
        nt.links.new(final_mask.outputs["Value"], mix.inputs["Fac"])
        nt.links.new(color_out, mix.inputs["Color1"])
        color_out = mix.outputs["Color"]

    nt.links.new(color_out, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.15
    bsdf.inputs["IOR"].default_value = 1.48
    bsdf.inputs["Coat Weight"].default_value = 0.85
    bsdf.inputs["Coat Roughness"].default_value = 0.035
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    return mat


def palm_info(name, height):
    root = bpy.data.objects[name]
    trunk = next(c for c in root.children if c.name.endswith("_Trunk"))
    return {"root": root, "trunk": trunk, "height": height}


def build_hammock(col):
    west = palm_info("Palm_01_HammockWest", 6.6)
    east = palm_info("Palm_02_HammockEast", 6.0)
    A_raw = trunk_point_world(west, 1.95)
    B_raw = trunk_point_world(east, 2.12)
    span = B_raw - A_raw
    span_h = Vector((span.x, span.y, 0.0))
    horiz = span_h.length
    hdir = span_h.normalized()
    across = Vector((-hdir.y, hdir.x, 0.0))
    A = A_raw + hdir * 0.20
    B = B_raw - hdir * 0.20
    print("HAMMOCK span", round(horiz, 2), "A", tuple(round(v, 2) for v in A), "B", tuple(round(v, 2) for v in B))

    # striped woven fabric
    h_stops = [
        (0.000, CREAM), (0.330, CREAM), (0.334, CORAL), (0.520, CORAL), (0.524, TEAL),
        (0.640, TEAL), (0.644, MUSTARD), (0.740, MUSTARD), (0.744, CREAM), (0.995, CREAM),
    ]
    mat = make_striped_fabric("Hammock_WovenStripes", h_stops, stripes=7.5)
    mat_pillow = make_striped_fabric("Hammock_PillowFabric", [
        (0.0, CREAM), (0.70, CREAM), (0.704, CORAL), (0.82, CORAL), (0.824, CREAM), (0.995, CREAM),
    ], stripes=4.0, sheen=0.4, rough=0.82)

    nu, nv = 44, 15
    sag = 0.98
    width_max = 0.98
    verts, uvs, faces = [], [], []
    for i in range(nu + 1):
        u = i / nu
        env = math.sin(math.pi * u) ** 0.58
        w = 0.055 + width_max * env
        base = A.lerp(B, u)
        zc = -sag * 4.0 * u * (1.0 - u) * (0.88 + 0.12 * (1.0 - u))
        for j in range(nv + 1):
            v = -1.0 + 2.0 * j / nv
            cradle = 0.155 * (abs(v) ** 1.85) * (0.35 + 0.65 * env)
            wrinkle = 0.020 * math.sin(u * 31.0 + v * 2.6) * env + 0.012 * math.sin(u * 62.0 - v * 5.1) * env
            p = base + across * (v * w * 0.5) + Vector((0, 0, zc + cradle + wrinkle))
            verts.append(p)
            uvs.append((u, j / nv))
    for i in range(nu):
        for j in range(nv):
            a = i * (nv + 1) + j
            faces.append((a, a + nv + 1, a + nv + 2, a + 1))
    hamm = mesh_from_grid("Hammock_Fabric", verts, faces, uvs, col, [mat], smooth=True, solidify=0.012)

    # rope wraps on both palm trunks and short knotted tails to the fabric ends
    rope = bpy.data.materials.new("Hammock_Rope")
    rope.use_nodes = True
    rb = principled(rope.node_tree)
    rb.inputs["Base Color"].default_value = (0.46, 0.34, 0.18, 1)
    rb.inputs["Roughness"].default_value = 0.88
    for label, palm, p_world, end in (("West", west, A_raw, A), ("East", east, B_raw, B)):
        parent = palm["root"]
        local_p = parent.matrix_world.inverted() @ p_world
        # torus around the trunk at the tie-in height
        bpy.ops.mesh.primitive_torus_add(major_radius=0.225, minor_radius=0.028, major_segments=28, minor_segments=8)
        wrap = bpy.context.object
        wrap.name = f"Hammock_TrunkWrap_{label}"
        for c in list(wrap.users_collection):
            c.objects.unlink(wrap)
        col.objects.link(wrap)
        wrap.data.materials.append(rope)
        wrap.parent = parent
        wrap.location = (local_p.x, local_p.y, local_p.z)
        wrap.rotation_euler = (0, 0, 0)
        # a loop of rope between the wrap and the gathered fabric
        mid = (p_world + end) * 0.5
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.022, depth=(end - p_world).length)
        tail = bpy.context.object
        tail.name = f"Hammock_TieRope_{label}"
        for c in list(tail.users_collection):
            c.objects.unlink(tail)
        col.objects.link(tail)
        tail.data.materials.append(rope)
        tail.matrix_world = Matrix.Translation(mid) @ (end - p_world).to_track_quat("Z", "Y").to_matrix().to_4x4()
        smooth_mesh(tail)

    # fringed tassels at both gathered ends
    rng = random.Random(5)
    for end_i, (base, u_side) in enumerate(((A, 0.07), (B, 0.93))):
        for k in range(10):
            v = -0.95 + 1.9 * k / 9.0
            env = math.sin(math.pi * u_side) ** 0.58
            w = 0.055 + width_max * env
            p = base.lerp(B if end_i == 0 else A, abs(u_side - (0.0 if end_i == 0 else 1.0)))
            # position along the fabric, then dangle a tassel
            anchor = A.lerp(B, u_side) + across * (v * w * 0.5) + Vector((0, 0, -0.02))
            kd = bpy.data.curves.new(f"Hammock_Tassel_{end_i}_{k}_Curve", "CURVE")
            kd.dimensions = "3D"; kd.bevel_depth = 0.007; kd.bevel_resolution = 1
            sp = kd.splines.new("POLY"); sp.points.add(1)
            sp.points[0].co = (anchor.x, anchor.y, anchor.z, 1)
            sp.points[1].co = (anchor.x + across.x * rng.uniform(-0.025, 0.025), anchor.y + across.y * rng.uniform(-0.025, 0.025), anchor.z - rng.uniform(0.11, 0.19), 1)
            ob = bpy.data.objects.new(f"Hammock_Tassel_{end_i}_{k}", kd)
            col.objects.link(ob)
            kd.materials.append(mat)

    # a soft striped cushion resting in the hammock
    u_p, v_p = 0.26, 0.08
    base_p = A.lerp(B, u_p)
    env = math.sin(math.pi * u_p) ** 0.58
    zc = -sag * 4.0 * u_p * (1.0 - u_p) * (0.88 + 0.12 * (1.0 - u_p))
    w = 0.055 + width_max * env
    p_center = base_p + across * (v_p * w * 0.5) + Vector((0, 0, zc + 0.155 * abs(v_p) ** 1.85 * (0.35 + 0.65 * env) + 0.085))
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1.0)
    pil = bpy.context.object
    pil.name = "Hammock_Pillow"
    for c in list(pil.users_collection):
        c.objects.unlink(pil)
    col.objects.link(pil)
    pil.data.materials.append(mat_pillow)
    pil.location = p_center
    ang = math.atan2(hdir.y, hdir.x)
    pil.rotation_euler = (math.radians(8.0), math.radians(-4.0), ang)
    pil.scale = (0.26, 0.17, 0.085)
    smooth_mesh(pil)


def make_surfboard(name, length, resin, stringer, rail, band, pos, yaw, lean_x, lean_y, col):
    mat = make_surf_material(name + "_Resin", resin, stringer, rail, band)
    ns, nc = 40, 11
    verts_top, verts_bot, uvs, faces = [], [], [], []

    def hw(s):
        if s < 0.34:
            return 0.135 + 0.125 * math.sin((s / 0.34) * math.pi * 0.5)
        if s < 0.68:
            return 0.26
        t = (s - 0.68) / 0.32
        return max(0.018, 0.26 * (math.cos(t * math.pi * 0.5) ** 0.82))

    def thick(s):
        return 0.034 * (math.sin(math.pi * min(1.0, s * 0.93 + 0.035)) ** 0.32) + 0.006

    def rocker(s):
        return -0.095 * (s ** 2.1) + 0.020 * ((1.0 - s) ** 2)

    for surf_side, (store, sign) in enumerate(((verts_top, -1.0), (verts_bot, 1.0))):
        starts = []
        for i in range(ns + 1):
            s = i / ns
            w = hw(s)
            th = thick(s)
            yc = rocker(s)
            starts.append(len(verts_top) + len(verts_bot))
            for j in range(nc + 1):
                v = -1.0 + 2.0 * j / nc
                x = w * v
                dome = (max(0.0, 1.0 - v * v) ** 0.56)
                y = yc + sign * (th * dome + 0.0035)
                z = s * length
                store.append(Vector((x, y, z)))
                uvs.append((0.5 + 0.5 * v, s))
    # indices: top at offset 0, bottom at offset len(top)
    off_b = len(verts_top)
    for surf_side, offset in ((0, 0), (1, off_b)):
        for i in range(ns):
            for j in range(nc):
                a = offset + i * (nc + 1) + j
                faces.append((a, a + nc + 1, a + nc + 2, a + 1))
    # connect the rails (long edges)
    for i in range(ns):
        for j in (0, nc):
            a_top = i * (nc + 1) + j
            b_top = (i + 1) * (nc + 1) + j
            a_bot = off_b + a_top
            b_bot = off_b + b_top
            faces.append((a_top, b_top, b_bot, a_bot) if j == 0 else (a_top, a_bot, b_bot, b_top))
    # tail and nose caps
    for i in (0, ns):
        for j in range(nc):
            a_top = i * (nc + 1) + j
            b_top = a_top + 1
            faces.append((a_top, b_top, off_b + b_top, off_b + a_top))
    verts = verts_top + verts_bot
    obj = mesh_from_grid(name, verts, faces, uvs, col, [mat], smooth=True, subsurf=None)
    # smooth normals across surfaces; nudge the object origin to the tail and place it in the sand
    obj.data.transform(Matrix.Translation((0, 0, 0)))
    root = obj
    root.name = name
    root.location = pos
    root.rotation_euler = (lean_x, lean_y, yaw)
    return obj


def build_surfboards(col):
    specs = [
        ("Surfboard_01_LagoonTeal", (0.012, 0.285, 0.31), (0.55, 0.32, 0.12), (0.87, 0.78, 0.59), (0.92, 0.86, 0.70),
         (-6.25, -7.22), math.radians(-10.0), math.radians(6.5), math.radians(-3.0), 2.18),
        ("Surfboard_02_PapayaCoral", (0.83, 0.20, 0.075), (0.88, 0.79, 0.62), (0.03, 0.24, 0.27), (0.92, 0.83, 0.62),
         (-5.68, -7.52), math.radians(8.0), math.radians(8.5), math.radians(4.0), 2.10),
        ("Surfboard_03_Sunshine", (0.92, 0.56, 0.045), (0.04, 0.22, 0.25), (0.88, 0.80, 0.62), (0.86, 0.33, 0.12),
         (-6.78, -6.86), math.radians(-22.0), math.radians(5.0), math.radians(-5.0), 2.05),
    ]
    for name, resin, stringer, rail, band, (x, y), yaw, lean_x, lean_y, length in specs:
        z = sand_height(x, y) - 0.08
        make_surfboard(name, length, resin, stringer, rail, band, (x, y, z), yaw, lean_x, lean_y, col)
        print(f"SURFBOARD {name} at ({x},{y},{z:.2f})")


def build_towel(col):
    mat = make_striped_fabric("Towel_RetroStripes", [
        (0.0, CREAM), (0.16, CREAM), (0.164, TEAL), (0.26, TEAL), (0.264, CREAM), (0.48, CREAM),
        (0.484, MUSTARD), (0.56, MUSTARD), (0.564, CREAM), (0.80, CREAM), (0.804, CORAL), (0.93, CORAL),
        (0.934, CREAM), (0.995, CREAM),
    ], stripes=1.0, sheen=0.38, rough=0.88)
    cx, cy = 1.55, -12.35
    ang = math.radians(-14.0)
    length, width = 1.82, 0.92
    n_u, n_v = 26, 14
    verts, uvs, faces = [], [], []
    ca, sa = math.cos(ang), math.sin(ang)
    for i in range(n_u + 1):
        u = i / n_u
        for j in range(n_v + 1):
            v = j / n_v
            lx = (v - 0.5) * width
            ly = (u - 0.5) * length
            wx = cx + lx * ca - ly * sa
            wy = cy + lx * sa + ly * ca
            ripple = 0.013 * math.sin(u * 27.0 + v * 4.5) + 0.008 * math.sin(u * 61.0 - v * 7.0)
            ripple *= (0.35 + 0.65 * math.sin(math.pi * u) * math.sin(math.pi * v))
            wz = sand_height(wx, wy) + 0.024 + ripple
            verts.append(Vector((wx, wy, wz)))
            uvs.append((v, u))
    for i in range(n_u):
        for j in range(n_v):
            a = i * (n_v + 1) + j
            faces.append((a, a + 1, a + n_v + 2, a + n_v + 1))
    obj = mesh_from_grid("Towel_BeachStripes", verts, faces, uvs, col, [mat], smooth=True, solidify=0.007)
    # small fringe at both short ends
    fringe_mat = bpy.data.materials.get("Hammock_Rope")
    rng = random.Random(11)
    for end, u in (("Head", 1.0), ("Foot", 0.0)):
        for k in range(18):
            v = (k + 0.5) / 18.0
            lx = (v - 0.5) * width
            ly = (u - 0.5) * length
            wx = cx + lx * ca - ly * sa
            wy = cy + lx * sa + ly * ca
            wz = sand_height(wx, wy) + 0.03
            sgn = 1.0 if u == 1.0 else -1.0
            ex = wx - sgn * sa * 0.085 + rng.uniform(-0.01, 0.01)
            ey = wy + sgn * ca * 0.085 + rng.uniform(-0.01, 0.01)
            ez = sand_height(ex, ey) + 0.022
            cu = bpy.data.curves.new(f"Towel_Fringe_{end}_{k}_Curve", "CURVE")
            cu.dimensions = "3D"; cu.bevel_depth = 0.006; cu.bevel_resolution = 1
            sp = cu.splines.new("POLY"); sp.points.add(1)
            sp.points[0].co = (wx, wy, wz, 1); sp.points[1].co = (ex, ey, ez, 1)
            ob = bpy.data.objects.new(f"Towel_Fringe_{end}_{k}", cu)
            col.objects.link(ob)
            cu.materials.append(fringe_mat)

    # a straw sun hat resting on the towel corner
    straw = bpy.data.materials.get("Hat_Straw")
    if straw is None:
        straw = bpy.data.materials.new("Hat_Straw")
        straw.use_nodes = True
        sb = principled(straw.node_tree)
        sb.inputs["Base Color"].default_value = (0.62, 0.43, 0.19, 1)
        sb.inputs["Roughness"].default_value = 0.78
        sb.inputs["Specular IOR Level"].default_value = 0.3
    # place hat at local (v=0.78, u=0.28)
    hx = cx + ((0.80 - 0.5) * width) * ca - ((0.26 - 0.5) * length) * sa
    hy = cy + ((0.80 - 0.5) * width) * sa + ((0.26 - 0.5) * length) * ca
    hz = sand_height(hx, hy) + 0.095
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=12, radius=1.0)
    brim = bpy.context.object
    brim.name = "Hat_Brim"
    for c in list(brim.users_collection):
        c.objects.unlink(brim)
    col.objects.link(brim)
    brim.data.materials.append(straw)
    brim.location = (hx, hy, hz)
    brim.scale = (0.30, 0.30, 0.028)
    brim.rotation_euler = (math.radians(7.0), math.radians(-5.0), math.radians(20.0))
    smooth_mesh(brim)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=12, radius=1.0)
    crown = bpy.context.object
    crown.name = "Hat_Crown"
    for c in list(crown.users_collection):
        c.objects.unlink(crown)
    col.objects.link(crown)
    crown.data.materials.append(straw)
    crown.location = (hx + 0.012, hy - 0.015, hz + 0.055)
    crown.scale = (0.155, 0.155, 0.105)
    crown.rotation_euler = brim.rotation_euler
    smooth_mesh(crown)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.156, minor_radius=0.015, major_segments=28, minor_segments=8)
    band = bpy.context.object
    band.name = "Hat_CoralBand"
    for c in list(band.users_collection):
        c.objects.unlink(band)
    col.objects.link(band)
    bmat = bpy.data.materials.get("Hat_CoralRibbon")
    if bmat is None:
        bmat = bpy.data.materials.new("Hat_CoralRibbon")
        bmat.use_nodes = True
        bb = principled(bmat.node_tree)
        bb.inputs["Base Color"].default_value = (*CORAL, 1)
        bb.inputs["Roughness"].default_value = 0.7
    band.data.materials.append(bmat)
    band.location = (hx + 0.016, hy - 0.020, hz + 0.075)
    band.scale = (0.157, 0.157, 1.3)
    band.rotation_euler = (math.radians(7.0), math.radians(-5.0), math.radians(20.0))
    smooth_mesh(band)


def build_foreground_grass(props_col):
    col = ensure_collection("01b_Dune_SeaOats", props_col)
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    protos = proto_map()
    rng = random.Random(404)
    clumps = [
        (-8.0, -1.5, 12.0), (-7.55, -2.1, 13.0), (-8.1, -2.8, 14.0), (-7.65, -3.4, 12.5),
        (-8.15, -4.2, 13.5), (-7.25, -4.2, 12.0), (-7.7, -5.0, 13.0), (-8.15, -5.7, 14.0),
        (-6.95, -1.65, 12.5), (-6.9, -2.6, 11.5), (-7.05, -5.8, 12.5), (-6.65, -3.5, 11.0),
        (-6.45, -1.95, 10.5), (-8.8, -3.5, 14.0), (-8.75, -4.8, 13.0), (-8.4, -2.0, 12.5),
        (-6.3, -2.8, 10.5), (-8.7, -6.2, 12.0),
    ]
    choices = ["grass_bermuda_01_seedling_d", "grass_bermuda_01_seedling_d", "grass_bermuda_01_medium_f",
               "grass_bermuda_01_seedling_b", "grass_bermuda_01_medium_e"]
    for i, (x, y, s) in enumerate(clumps):
        z = sand_height(x, y) - 0.04
        instance(rng.choice(choices), (x, y, z), rot_z=rng.uniform(0, math.tau), scale=s, col=col,
                 name=f"PH_SeaOats_{i:02d}", tilt=(rng.uniform(-0.07, 0.07), rng.uniform(-0.07, 0.07)),
                 proto=protos, scale_xyz=(s * rng.uniform(0.95, 1.25), s, s))


def build_shells_and_starfish(col):
    protos = proto_map()
    shells = [
        (-0.15, -14.25, 2.0, 20), (2.95, -11.55, 1.8, 250), (0.75, -13.25, 1.6, 110),
        (3.55, -13.95, 2.0, 330), (-1.85, -14.6, 1.8, 180), (-4.55, -5.25, 1.9, 70),
        (4.65, -16.2, 2.2, 20), (0.9, -10.75, 1.6, 200),
    ]
    for i, (x, y, s, deg) in enumerate(shells):
        instance("lambis_shell", (x, y, sand_height(x, y) + 0.012), rot_z=math.radians(deg), scale=s, col=col,
                 name=f"PH_LambisShell_{i:02d}", proto=protos, scale_xyz=(s, s, s * 0.92))

    # coral-orange cushion starfish, modelled procedurally
    old_starfish_mat = bpy.data.materials.get("Starfish_Coral")
    if old_starfish_mat is not None:
        bpy.data.materials.remove(old_starfish_mat)
    mat = bpy.data.materials.new("Starfish_Coral")
    mat.use_nodes = True
    nt = mat.node_tree
    b = principled(nt)
    noise = new_node(nt, "ShaderNodeTexNoise", (-700, 120))
    noise.inputs["Scale"].default_value = 38.0
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.65
    r = nt.nodes.new("ShaderNodeValToRGB"); r.location = (-460, 160)
    r.color_ramp.elements[0].position = 0.35; r.color_ramp.elements[0].color = (0.30, 0.075, 0.035, 1)
    r.color_ramp.elements[1].position = 0.70; r.color_ramp.elements[1].color = (0.62, 0.215, 0.075, 1)
    nt.links.new(noise.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.62
    bump = new_node(nt, "ShaderNodeBump", (-460, -80))
    bump.inputs["Strength"].default_value = 0.35; bump.inputs["Distance"].default_value = 0.03
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    for si, (x, y, R, deg) in enumerate(((0.85, -11.7, 0.21, 35), (-2.8, -12.15, 0.16, 140))):
        nt_, nr_ = 64, 6
        verts, uvs = [(0.0, 0.0, 0.052)], [(0.5, 0.5)]
        for k in range(1, nr_ + 1):
            rho = k / nr_
            for j in range(nt_):
                th = math.tau * j / nt_
                rad = R * rho * (0.39 + 0.61 * (abs(math.cos(2.5 * th)) ** 0.68))
                z = 0.052 * (1.0 - rho ** 1.9) + 0.020 * rho * (abs(math.sin(2.5 * th)) ** 1.2) * (1 - rho * 0.4)
                # little knobbly star texture
                z += 0.007 * math.sin(th * 25.0) * rho * (1 - rho) * 4.0
                verts.append((rad * math.cos(th), rad * math.sin(th), z))
                uvs.append((0.5 + 0.5 * rho * math.cos(th), 0.5 + 0.5 * rho * math.sin(th)))
        faces = []
        for j in range(nt_):
            faces.append((0, 1 + j, 1 + (j + 1) % nt_))
        for k in range(nr_ - 1):
            for j in range(nt_):
                a = 1 + k * nt_ + j
                b = 1 + k * nt_ + (j + 1) % nt_
                faces.append((a, a + nt_, b + nt_, b))
        obj = mesh_from_grid(f"Starfish_{'A' if si == 0 else 'B'}", verts, faces, uvs, col, [mat], smooth=True, solidify=0.018)
        obj.location = (x, y, sand_height(x, y) + 0.010)
        obj.rotation_euler = (math.radians(4.0), math.radians(-3.0), math.radians(deg))


def main():
    scene = bpy.context.scene
    col = ensure_collection("01_Beach_Props")
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    # also clear nested props from a previous run
    for cname in ("01b_Dune_SeaOats",):
        c = bpy.data.collections.get(cname)
        if c:
            for obj in list(c.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
    build_hammock(col)
    build_surfboards(col)
    build_towel(col)
    build_shells_and_starfish(col)
    build_foreground_grass(col)
    scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE4C_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
