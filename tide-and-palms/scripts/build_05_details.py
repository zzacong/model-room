"""Stage 5: horizon sailboat and a small flock of gulls to give the seascape scale and life."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import BLEND_PATH, ensure_collection, new_node, principled, smooth_mesh, select_only  # noqa: E402


def move_col(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def flat_mat(name, color, rough=0.7, metallic=0.0, emission=0.0):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = principled(m.node_tree)
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if emission > 0:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emission
    return m


def sail_mat(name, color):
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = new_node(nt, "ShaderNodeOutputMaterial", (500, 0))
    b = new_node(nt, "ShaderNodeBsdfPrincipled", (0, 160))
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.78
    b.inputs["Sheen Weight"].default_value = 0.25
    b.inputs["Sheen Roughness"].default_value = 0.6
    b.inputs["Specular IOR Level"].default_value = 0.25
    tr = new_node(nt, "ShaderNodeBsdfTranslucent", (0, -160))
    tr.inputs["Color"].default_value = (*[min(1.0, c * 1.15) for c in color], 1)
    mix = new_node(nt, "ShaderNodeMixShader", (260, 20))
    mix.inputs["Fac"].default_value = 0.22
    nt.links.new(b.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


def mesh_obj(name, verts, faces, col, mats, smooth=True, mat_indices=None, parent=None, uv=True):
    me = bpy.data.meshes.new(name + "_Mesh")
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    if uv:
        layer = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                layer.data[li].uv = ((vi % 17) / 16.0, (vi // 17) / 8.0)
    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    if mat_indices is not None:
        for p, mi in zip(me.polygons, mat_indices):
            p.material_index = mi
    if parent is not None:
        obj.parent = parent
    return obj


def add_beam(name, p1, p2, width, mat, col, root, bevel=0.0):
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=width, depth=d.length)
    obj = bpy.context.object
    obj.name = name
    move_col(obj, col)
    obj.data.materials.append(mat)
    obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    obj.location = (p1 + p2) * 0.5
    obj.parent = root
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def build_sailboat(col, name, pos, yaw, scale=1.0, mainsail_color=(0.88, 0.84, 0.74), jib_color=(0.92, 0.88, 0.80)):
    root = bpy.data.objects.new(name + "_Root", None)
    root.empty_display_type = "PLAIN_AXES"
    col.objects.link(root)
    root.location = pos
    root.rotation_euler = (0, 0, yaw)
    root.scale = (scale, scale, scale)

    hull_mat = flat_mat("Sailboat_Hull_DeepNavy", (0.018, 0.065, 0.085), 0.35)
    stripe_mat = flat_mat("Sailboat_Bootstripe_Cream", (0.86, 0.80, 0.65), 0.45)
    deck_mat = flat_mat("Sailboat_Deck_Teak", (0.42, 0.25, 0.10), 0.6)
    mast_mat = flat_mat("Sailboat_Mast_Cream", (0.82, 0.78, 0.68), 0.45)
    stay_mat = flat_mat("Sailboat_Stay_Dark", (0.05, 0.05, 0.05), 0.5, 0.3)
    cabin_mat = flat_mat("Sailboat_Cabin_White", (0.86, 0.84, 0.78), 0.5)
    red_mat = flat_mat("Sailboat_Flag_Red", (0.72, 0.08, 0.05), 0.6)
    main_mat = sail_mat(name + "_Mainsail", mainsail_color)
    jib_mat = sail_mat(name + "_Jib", jib_color)

    L, B = 6.6, 2.05
    ns = 20
    bottom = -0.34
    verts, faces, mats_idx = [], [], []

    def w_at(s):
        if s < 0.35:
            return (B / 2) * (0.66 + 0.34 * math.sin((s / 0.35) * math.pi * 0.5))
        t = (s - 0.35) / 0.65
        return (B / 2) * max(0.02, math.cos(t * math.pi * 0.5) ** 0.72)

    def sheer(s):
        return 0.52 + 0.34 * (s ** 1.8)

    def yy(s):
        return (s - 0.5) * L

    # hull: 5 points per station
    for i in range(ns + 1):
        s = i / ns
        w = w_at(s)
        zt = sheer(s)
        y = yy(s)
        verts.extend([(-w, y, zt), (-w * 0.80, y, 0.10), (0.0, y, bottom), (w * 0.80, y, 0.10), (w, y, zt)])
    for i in range(ns):
        a = i * 5
        b = (i + 1) * 5
        for k in range(4):
            faces.append((a + k, b + k, b + k + 1, a + k + 1))
            mats_idx.append(0)
    # transom
    faces.append((0, 4, 3, 2, 1)); mats_idx.append(0)

    # teak deck strips
    d0 = len(verts)
    for i in range(ns + 1):
        s = i / ns
        w = w_at(s) * 0.985
        zt = sheer(s) + 0.015
        y = yy(s)
        camber = 0.035 * (1 if 0.03 < s < 0.98 else 0)
        verts.extend([(-w, y, zt), (0.0, y, zt + camber), (w, y, zt)])
    for i in range(ns):
        a = d0 + i * 3
        b = d0 + (i + 1) * 3
        faces.append((a, b, b + 1, a + 1)); mats_idx.append(1)
        faces.append((a + 1, b + 1, b + 2, a + 2)); mats_idx.append(1)

    # cream boot stripe: a narrow band of quads along each side just above the waterline
    st0 = len(verts)
    for i in range(ns + 1):
        s = i / ns
        w = w_at(s) * 0.91
        y = yy(s)
        verts.extend([(-w, y, 0.24), (-w * 1.03, y, 0.24), (-w * 1.03, y, 0.16), (-w, y, 0.16),
                      (w, y, 0.24), (w * 1.03, y, 0.24), (w * 1.03, y, 0.16), (w, y, 0.16)])
    for i in range(ns):
        a = st0 + i * 8
        b = a + 8
        faces.append((a, b, b + 1, a + 1)); mats_idx.append(2)
        faces.append((a + 2, b + 2, b + 3, a + 3)); mats_idx.append(2)
        faces.append((a + 4, a + 5, b + 5, b + 4)); mats_idx.append(2)
        faces.append((a + 6, a + 7, b + 7, b + 6)); mats_idx.append(2)

    hull = mesh_obj(name + "_Hull", verts, faces, col, [hull_mat, deck_mat, stripe_mat], smooth=False, mat_indices=mats_idx, parent=root)

    # cabin trunk
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    cab = bpy.context.object
    cab.name = name + "_Cabin"
    move_col(cab, col)
    cab.scale = (1.05, 1.75, 0.48)
    cab.location = (0, -0.75, 0.86)
    cab.rotation_euler = (0, 0, 0)
    cab.data.materials.append(cabin_mat)
    cab.parent = root
    mod = cab.modifiers.new("Round", "BEVEL"); mod.width = 0.10; mod.segments = 3
    select_only(cab)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    # mast, boom, stays
    mast_y = 0.55
    mast_top = 8.5
    add_beam(name + "_Mast", (0, mast_y, 0.50), (0, mast_y, mast_top), 0.075, mast_mat, col, root)
    add_beam(name + "_Boom", (0, mast_y, 2.12), (0, -2.62, 2.08), 0.060, mast_mat, col, root)
    add_beam(name + "_Forestay", (0, mast_y, mast_top - 0.25), (0, 3.02, 0.72), 0.018, stay_mat, col, root)
    add_beam(name + "_Backstay", (0, mast_y, mast_top - 0.25), (0, -3.0, 0.72), 0.018, stay_mat, col, root)
    add_beam(name + "_JibBoom", (0, 2.95, 0.78), (0, 0.15, 1.22), 0.035, mast_mat, col, root)

    def triangular_sail(name, A, B, C, belly, mat, nu=12, nv=16):
        A, B, C = Vector(A), Vector(B), Vector(C)
        vs, fs, uvs = [], [], []
        for iv in range(nv + 1):
            v = iv / nv
            for iu in range(nu + 1):
                u = iu / nu
                p = (1 - v) * ((1 - u) * A + u * B) + v * C
                p.x += belly * math.sin(math.pi * u) * math.sin(math.pi * v)
                # billow the leech slightly
                p.y += -0.10 * math.sin(math.pi * u) * v * (1 - v) * (1 if belly > 0 else -1)
                vs.append(p); uvs.append((u, v))
        for iv in range(nv):
            for iu in range(nu):
                a = iv * (nu + 1) + iu
                fs.append((a, a + 1, a + nu + 2, a + nu + 1))
        ob = mesh_obj(name, vs, fs, col, [mat], smooth=True, parent=root, uv=False)
        uvl = ob.data.uv_layers.new(name="UVMap")
        for p in ob.data.polygons:
            for li in p.loop_indices:
                uvl.data[li].uv = uvs[ob.data.loops[li].vertex_index]
        return ob

    # mainsail: luff on the mast, foot on the boom
    head = (0.0, mast_y, 8.30)
    tack = (0.0, mast_y, 2.16)
    clew = (0.0, -2.55, 2.14)
    triangular_sail(name + "_Mainsail", tack, clew, head, 0.42, main_mat)
    # jib: tack at the bow, head on the forestay, clew aft near the mast
    j_tack = (0.0, 2.82, 0.84)
    j_head = (0.0, 0.86, 7.25)
    j_clew = (0.0, 0.05, 1.32)
    triangular_sail(name + "_Jib", j_tack, j_clew, j_head, -0.40, jib_mat)

    # little red pennant at the masthead
    fv = [(0, mast_y, mast_top + 0.05), (0, mast_y - 0.62, mast_top - 0.06), (0, mast_y, mast_top - 0.20),
          (0.06, mast_y - 0.31, mast_top - 0.05)]
    ff = [(0, 2, 1), (0, 1, 3)]
    mesh_obj(name + "_Pennant", fv, ff, col, [red_mat], smooth=False, parent=root, uv=False)
    return root


def build_gull(col, name, pos, span, roll, yaw, phase=0.0):
    root = bpy.data.objects.new(name + "_Root", None)
    col.objects.link(root)
    root.location = pos
    root.rotation_euler = (roll, 0, yaw)
    white = flat_mat("Gull_White", (0.92, 0.92, 0.90), 0.62)
    grey = flat_mat("Gull_Wingtips", (0.12, 0.13, 0.15), 0.7)
    beak = flat_mat("Gull_Beak", (0.86, 0.55, 0.12), 0.55)
    verts, faces, midx = [], [], []
    # body
    b0 = len(verts)
    for i in range(7):
        t = i / 6.0
        y = -0.20 + 0.42 * t
        r = 0.060 * math.sin(math.pi * min(1.0, 0.08 + t * 0.92)) + 0.008
        z = 0.012 * math.sin(math.pi * t) + 0.02
        for k in range(8):
            a = math.tau * k / 8
            verts.append((math.cos(a) * r, y, math.sin(a) * r * 0.9 + z))
    for i in range(6):
        for k in range(8):
            a = b0 + i * 8 + k
            b = b0 + i * 8 + (k + 1) % 8
            faces.append((a, b, b + 8, a + 8)); midx.append(0)
    # beak
    tip = len(verts)
    verts.append((0, 0.27, 0.028))
    last = b0 + 6 * 8
    for k in range(8):
        faces.append((last + k, last + (k + 1) % 8, tip)); midx.append(2)

    # wings: swept strips in 3 sections, tips grey
    spans = (0.0, 0.18, 0.42, 0.68, 0.86, 1.0)
    ratios = (0.055, 0.085, 0.090, 0.072, 0.048, 0.015)
    for sign in (-1.0, 1.0):
        w0 = len(verts)
        for i, u in enumerate(spans):
            x = sign * span * 0.5 * u
            z = 0.06 + 0.14 * math.sin(u * math.pi * 0.85) - 0.10 * u * u + 0.015 * math.sin(phase + sign * u * 2.0)
            chord = span * ratios[i]
            y_le = 0.10 - span * 0.18 * (u ** 1.4)
            verts.append((x, y_le, z))
            verts.append((x, y_le - chord, z - 0.015 * u))
        for i in range(len(spans) - 1):
            a = w0 + i * 2
            faces.append((a, a + 2, a + 3, a + 1))
            midx.append(1 if i >= len(spans) - 2 else 0)
    mesh_obj(name + "_Mesh", verts, faces, col, [white, grey, beak], smooth=True, mat_indices=midx, parent=root, uv=False)
    return root


def main():
    scene = bpy.context.scene
    col = ensure_collection("05_Seascape_Details")
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    # sailboat placed on the open water to the right of the sun path; heading slightly toward the cove
    build_sailboat(col, "Horizon_Sloop", (23.5, 66.0, -0.02), math.radians(-70.0), scale=1.0)
    build_sailboat(col, "Horizon_FarSloop", (52.0, 128.0, -0.02), math.radians(-55.0), scale=1.25,
                   mainsail_color=(0.86, 0.81, 0.70), jib_color=(0.90, 0.84, 0.75))

    gulls = [
        ("Gull_01", (11.0, 5.0, 5.8), 1.05, math.radians(14.0), math.radians(-25.0), 0.2),
        ("Gull_02", (12.5, 5.8, 6.3), 0.95, math.radians(-12.0), math.radians(150.0), 1.2),
        ("Gull_03", (10.2, 3.5, 5.3), 0.92, math.radians(20.0), math.radians(-10.0), 2.1),
        ("Gull_04", (13.6, 7.2, 6.4), 1.10, math.radians(8.0), math.radians(30.0), 0.8),
        ("Gull_05", (14.6, 8.6, 6.7), 0.90, math.radians(-16.0), math.radians(110.0), 2.9),
        ("Gull_06", (9.4, 7.2, 5.9), 0.82, math.radians(10.0), math.radians(-60.0), 1.7),
    ]
    for nm, p, span, roll, yaw, ph in gulls:
        build_gull(col, nm, p, span, roll, yaw, ph)

    scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE5_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
