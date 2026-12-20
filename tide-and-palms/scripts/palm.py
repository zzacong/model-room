"""Procedural coconut palms textured with Poly Haven palm bark."""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from common import ASSETS, make_uv_material, new_node, principled, ramp

_MATS = None


def _texture_maps(tex_id):
    manifest = __import__("json").loads((ASSETS / "manifest.json").read_text())
    for entry in manifest["textures"]:
        if entry["id"] == tex_id:
            return entry["maps"]
    raise KeyError(tex_id)


def _make_leaf_mat(name, col_a, col_b, translucent=0.22):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = new_node(nt, "ShaderNodeOutputMaterial", (700, 0))
    tc = new_node(nt, "ShaderNodeTexCoord", (-900, 100))
    noise = new_node(nt, "ShaderNodeTexNoise", (-650, 150))
    noise.inputs["Scale"].default_value = 2.4
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    r = ramp(nt, noise.outputs["Fac"], [(0.30, (*col_a, 1)), (0.70, (*col_b, 1))], (-420, 180))
    # subtle sun-yellow variegation along each blade
    geo = new_node(nt, "ShaderNodeNewGeometry", (-900, -220))
    sep = new_node(nt, "ShaderNodeSeparateXYZ", (-680, -220))
    nt.links.new(geo.outputs["Normal"], sep.inputs["Vector"])
    bsdf = new_node(nt, "ShaderNodeBsdfPrincipled", (-40, 220))
    nt.links.new(r.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.44
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    bsdf.inputs["Subsurface Weight"].default_value = 0.04
    bsdf.inputs["Coat Weight"].default_value = 0.12
    bsdf.inputs["Coat Roughness"].default_value = 0.25
    # soft backlighting through the blades
    trans = new_node(nt, "ShaderNodeBsdfTranslucent", (-40, -140))
    trans.inputs["Color"].default_value = (*[min(1.0, c * 2.2 + 0.01) for c in col_b], 1)
    mix = new_node(nt, "ShaderNodeMixShader", (330, 40))
    mix.inputs["Fac"].default_value = translucent
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def palm_materials():
    global _MATS
    if _MATS is not None:
        try:
            if _MATS["trunk"].name in bpy.data.materials:
                return _MATS
        except ReferenceError:
            pass
        _MATS = None
    mats = {}
    mats["leaf_deep"] = _make_leaf_mat("PH_PalmLeaf_DeepGreen", (0.010, 0.050, 0.010), (0.060, 0.160, 0.028), 0.20)
    mats["leaf_mid"] = _make_leaf_mat("PH_PalmLeaf_MidGreen", (0.016, 0.070, 0.012), (0.105, 0.220, 0.036), 0.24)
    mats["leaf_sun"] = _make_leaf_mat("PH_PalmLeaf_Sunlit", (0.040, 0.105, 0.016), (0.21, 0.31, 0.055), 0.26)
    mats["leaf_dry"] = _make_leaf_mat("PH_PalmLeaf_Dried", (0.14, 0.085, 0.025), (0.32, 0.21, 0.065), 0.12)
    maps = _texture_maps("palm_bark")
    trunk = make_uv_material("PH_PalmBark_Trunk", "palm_bark", maps, tile=(1.0, 1.0, 1.0),
                             bump_strength=1.0, rough_mult=1.0, value=0.90, saturation=1.10,
                             tint=(1.02, 0.83, 0.64))
    mats["trunk"] = trunk
    # lighter green-brown rachis material reuses the bark normal + colour, tinted warm green
    rach = bpy.data.materials.new("PH_Palm_Rachis")
    rach.use_nodes = True
    b = principled(rach.node_tree)
    b.inputs["Base Color"].default_value = (0.17, 0.21, 0.065, 1)
    b.inputs["Roughness"].default_value = 0.55
    mats["rachis"] = rach
    coco = bpy.data.materials.new("PH_Palm_Coconut")
    coco.use_nodes = True
    b = principled(coco.node_tree)
    b.inputs["Base Color"].default_value = (0.11, 0.075, 0.025, 1)
    b.inputs["Roughness"].default_value = 0.48
    b.inputs["Specular IOR Level"].default_value = 0.35
    mats["coconut"] = coco
    _MATS = mats
    return mats


def _trunk_center(t, height, lean, wobble):
    bend = t ** 1.55
    return Vector((
        lean[0] * bend + wobble * math.sin(math.pi * t) * math.sin(1.7 + t * 2.0),
        lean[1] * bend + wobble * 0.6 * math.sin(math.pi * t) * math.cos(0.6 + t * 2.3),
        height * t,
    ))


def _build_trunk(name, col, mats, root, height, lean, rng):
    segs = 26
    radial = 12
    wobble = rng.uniform(0.10, 0.22) * rng.choice((-1, 1))
    verts, uvs, faces = [], [], []
    for i in range(segs + 1):
        t = i / segs
        c = _trunk_center(t, height, lean, wobble)
        r = (0.255 * (1 - t) + 0.135 * t) * (1 + 0.034 * math.sin(t * height * 7.2 + 0.4))
        r += 0.11 * max(0.0, 1.0 - t / 0.075) ** 2   # root flare
        r += 0.0035 * (1 if i % 2 == 0 else -0.5)      # subtle bark ring steps
        for k in range(radial):
            a = math.tau * k / radial
            verts.append((c.x + math.cos(a) * r, c.y + math.sin(a) * r, c.z))
            uvs.append((k / radial * 2.0, t * height / 1.15))
    for i in range(segs):
        for k in range(radial):
            a = i * radial + k
            b = i * radial + (k + 1) % radial
            faces.append((a, b, b + radial, a + radial))
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            uv.data[li].uv = uvs[mesh.loops[li].vertex_index]
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["trunk"])
    for p in mesh.polygons:
        p.use_smooth = True
    obj.parent = root
    return obj, _trunk_center


def _add_strip(verts, faces, mat_ids, rows, mat_index):
    """rows: list of lists of Vector (same length per row)."""
    base = len(verts)
    ncol = len(rows[0])
    for row in rows:
        for p in row:
            verts.append(tuple(p))
    for r in range(len(rows) - 1):
        for c in range(ncol - 1):
            a = base + r * ncol + c
            faces.append((a, a + 1, a + ncol + 1, a + ncol))
            mat_ids.append(mat_index)


def _frond_points(top, angle, length, rise, droop, twist, side_sign_bias=0.0):
    radial = Vector((math.cos(angle), math.sin(angle), 0.0))
    side = Vector((-math.sin(angle), math.cos(angle), 0.0))

    def P(t):
        lateral = twist * math.sin(t * math.pi) + side_sign_bias * 0.25 * length * t * t
        return top + radial * (length * t) + side * lateral + Vector((0, 0, rise * math.sin(math.pi * t * 0.92) - droop * t * t))

    return P, radial, side


def _leaflet(verts, faces, mat_ids, base, T, side_vec, length, width, lean_z, droop, wave_phase, mat_index, bias_side):
    # direction spreads sideways from the rachis and sweeps toward the tip
    d0 = (T * math.cos(lean_z) + side_vec * (bias_side * math.sin(lean_z)) + Vector((0, 0, 0.10 - 0.22 * abs(lean_z)))).normalized()
    side_curve = side_vec * (bias_side * length * 0.05)
    wdir = d0.cross(Vector((0, 0, 1)))
    if wdir.length < 1e-5:
        wdir = Vector((1, 0, 0))
    wdir.normalize()
    rows = []
    across = (-1.0, -0.5, 0.0, 0.5, 1.0)
    for s in (0.0, 0.28, 0.56, 0.80, 1.0):
        shape = (math.sin(math.pi * min(1.0, 0.06 + s * 0.92)) ** 0.75) * (1.0 - 0.25 * s)
        if s == 1.0:
            shape = 0.022
        ws = max(0.003, width * shape)
        q = base + d0 * (length * s) + side_curve * (s * s) + Vector((
            0,
            0,
            droop * (s ** 2.15) + 0.05 * length * math.sin(math.pi * s) - 0.11 * length * s * s,
        ))
        row = []
        for a in across:
            lift = (1.0 - abs(a)) * 0.075 * ws - abs(a) * 0.02 * ws
            ripple = 0.028 * ws * math.sin(s * 5.2 + a * 2.1 + wave_phase)
            row.append(q + wdir * (a * 0.5 * ws) + Vector((0, 0, lift + ripple)))
        rows.append(row)
    _add_strip(verts, faces, mat_ids, rows, mat_index)


def _terminal_leaflet(verts, faces, mat_ids, base, T, length, width, droop, mat_index):
    wdir = T.cross(Vector((0, 0, 1)))
    if wdir.length < 1e-5:
        wdir = Vector((1, 0, 0))
    wdir.normalize()
    rows = []
    for s in (0.0, 0.3, 0.62, 1.0):
        shape = (math.sin(math.pi * min(1.0, 0.10 + s * 0.86)) ** 0.7) * (1.0 - 0.15 * s)
        if s in (0.0, 1.0):
            shape *= 0.35
        ws = max(0.005, width * shape)
        q = base + T * (length * s) + Vector((0, 0, droop * s * s + 0.035 * length * math.sin(math.pi * s)))
        row = []
        for a in (-1.0, -0.5, 0.0, 0.5, 1.0):
            row.append(q + wdir * (a * 0.5 * ws) + Vector((0, 0, (1 - abs(a)) * 0.06 * ws)))
        rows.append(row)
    _add_strip(verts, faces, mat_ids, rows, mat_index)


def _build_fronds(name, col, mats, root, top, height, rng, material_keys):
    verts, faces, mat_ids = [], [], []
    mat_order = ["leaf_deep", "leaf_mid", "leaf_sun", "leaf_dry", "rachis"]
    key_to_idx = {k: i for i, k in enumerate(mat_order)}

    n_fronds = rng.choice((15, 16, 17))
    base_len = 3.9 + 0.35 * (height / 6.5)
    angles = [math.tau * i / n_fronds + rng.uniform(-0.13, 0.13) for i in range(n_fronds)]
    rng.shuffle(angles)
    young_idx = set(rng.sample(range(0, n_fronds - 2), 3))
    old_idx = {n_fronds - 2, n_fronds - 1}
    for i, ang in enumerate(angles):
        if i in old_idx:
            length = base_len * rng.uniform(0.84, 0.98)
            rise = length * rng.uniform(-0.06, 0.02)
            droop = length * rng.uniform(0.62, 0.72)
            mkey = "leaf_dry" if i == n_fronds - 1 else rng.choice(("leaf_sun", "leaf_mid"))
        elif i in young_idx:
            length = base_len * rng.uniform(0.66, 0.80)
            rise = length * rng.uniform(0.42, 0.50)
            droop = length * rng.uniform(0.20, 0.30)
            mkey = rng.choice(("leaf_sun", "leaf_mid"))
        else:
            length = base_len * rng.uniform(0.92, 1.10)
            rise = length * rng.uniform(0.27, 0.35)
            droop = length * rng.uniform(0.46, 0.58)
            mkey = rng.choices(("leaf_deep", "leaf_mid", "leaf_sun"), weights=(0.34, 0.46, 0.20))[0]
        mat_idx = key_to_idx[mkey]
        twist = rng.uniform(-0.22, 0.22) * length
        P, radial, side = _frond_points(top, ang, length, rise, droop, twist, rng.uniform(-0.25, 0.25))
        # rachis: an 8-segment 4-sided tube
        rachis_rady = 0.035
        for k in range(9):
            t = k / 8.0
            p = P(t)
            t2 = min(1.0, t + 0.02)
            T = (P(t2) - p).normalized() if t2 > t else (P(1.0) - P(0.98)).normalized()
            lat = T.cross(Vector((0, 0, 1)))
            if lat.length < 1e-5:
                lat = side.copy()
            lat.normalize()
            up = lat.cross(T).normalized()
            r = rachis_rady * (1 - 0.72 * t) + 0.004
            ring = [p + lat * math.cos(a) * r + up * math.sin(a) * r for a in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5)]
            # a 4-vert ring, connected to the previous ring
            base_i = len(verts)
            for q in ring:
                verts.append(tuple(q))
            if k > 0:
                prev_i = base_i - 4
                for c in range(4):
                    faces.append((prev_i + c, prev_i + (c + 1) % 4, base_i + (c + 1) % 4, base_i + c))
                    mat_ids.append(key_to_idx["rachis"])

        # paired leaflets along the rachis - narrow and numerous for a feathery crown
        pairs = 30
        for k in range(pairs):
            t = 0.095 + 0.865 * k / (pairs - 1)
            p = P(t)
            T = (P(min(0.999, t + 0.012)) - P(max(0.0, t - 0.012))).normalized()
            l_len = length * 0.36 * (math.sin(math.pi * ((t - 0.055) / 0.945) ** 0.72) ** 0.82)
            l_len = max(0.24, l_len) * rng.uniform(0.92, 1.08)
            w = l_len * rng.uniform(0.082, 0.105) + 0.012
            lean_ang = math.radians(64.0 - 25.0 * t + rng.uniform(-5.0, 5.0))
            leaf_droop = -l_len * rng.uniform(0.20, 0.33) * (0.70 + 0.55 * t)
            for sign in (-1.0, 1.0):
                _leaflet(verts, faces, mat_ids, p, T, side, l_len, w, lean_ang, leaf_droop,
                         rng.uniform(0, 6.3) + k * 0.17, mat_idx, sign)
        # terminal blade continuing from the frond tip
        p_end = P(0.985)
        T_end = (P(1.0) - P(0.96)).normalized()
        _terminal_leaflet(verts, faces, mat_ids, p_end, T_end, length * 0.22, length * 0.045, -length * 0.16, mat_idx)

    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    for key in mat_order:
        obj.data.materials.append(mats[key])
    for poly, mi in zip(mesh.polygons, mat_ids):
        poly.material_index = mi
        poly.use_smooth = True
    obj.parent = root
    return obj


def _build_coconuts(name, col, mats, root, top, rng):
    bm = bmesh.new()
    n = rng.choice((4, 5, 6))
    for i in range(n):
        a = math.tau * i / n + rng.uniform(-0.3, 0.3)
        r = rng.uniform(0.21, 0.33)
        pos = top + Vector((math.cos(a) * r, math.sin(a) * r, -rng.uniform(0.16, 0.34)))
        rad = rng.uniform(0.105, 0.145)
        mat = Matrix.Translation(pos) @ Matrix.Diagonal((rad, rad, rad * rng.uniform(1.04, 1.22), 1.0))
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0, matrix=mat)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["coconut"])
    for p in mesh.polygons:
        p.use_smooth = True
    obj.parent = root
    return obj


def make_palm(name, loc, height, lean, rot_z, col, seed=1, detail=True):
    """Create a rooted, curved coconut palm. Returns its root empty and metadata."""
    mats = palm_materials()
    rng = random.Random(seed)
    root = bpy.data.objects.new(name, None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.5
    col.objects.link(root)
    root.location = loc
    root.rotation_euler = (0, 0, rot_z)

    trunk, center_fn = _build_trunk(name + "_Trunk", col, mats, root, height, lean, rng)
    top = center_fn(1.0, height, lean, 0.0)
    # recompute actual top matching trunk wobble by sampling geometry near top: use mean of last ring
    last_ring = [trunk.data.vertices[i].co.copy() for i in range(len(trunk.data.vertices) - 12, len(trunk.data.vertices))]
    top = sum(last_ring, Vector()) / len(last_ring)
    fronds = _build_fronds(name + "_Fronds", col, mats, root, top, height, rng, mats)
    coconuts = _build_coconuts(name + "_Coconuts", col, mats, root, top, rng)
    return {
        "name": name, "root": root, "trunk": trunk, "fronds": fronds, "coconuts": coconuts,
        "height": height, "lean": lean, "loc": Vector(loc), "top_local": top, "rot_z": rot_z,
    }


def trunk_point_local(palm, z):
    """Approximate trunk centre in palm-local coordinates at height z (metres above base)."""
    t = max(0.0, min(1.0, z / palm["height"]))
    # the exact wobble is embedded in the trunk mesh; interpolate from its rings instead
    mesh = palm["trunk"].data
    segs = 26
    radial = 12
    i = min(segs, int(round(t * segs)))
    pts = [mesh.vertices[i * radial + k].co for k in range(radial)]
    c = sum(pts, Vector()) / radial
    return c


def trunk_point_world(palm, z):
    bpy.context.view_layer.update()
    return palm["root"].matrix_world @ trunk_point_local(palm, z)
