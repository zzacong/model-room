"""Shared procedural modelling helpers for the illuminated Santa build.

Everything here runs inside Blender (bpy, bmesh, mathutils, numpy).
"""
from __future__ import annotations

import math
import os
import random
from typing import Callable, Iterable, Sequence

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX = os.path.join(ROOT, "assets", "textures")
Z0 = 0.06  # platform top / sole plane in world space
TAU = math.tau


# --------------------------------------------------------------------------- #
# colour
# --------------------------------------------------------------------------- #
def _s2l(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hexcol(h: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (_s2l(r), _s2l(g), _s2l(b), alpha)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smoothstep(a: float, b: float, x: float) -> float:
    if a == b:
        return 0.0 if x < a else 1.0
    t = clamp((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def vlerp(a, b, t):
    return Vector(a).lerp(Vector(b), t)


# --------------------------------------------------------------------------- #
# scene / collections
# --------------------------------------------------------------------------- #
def clear_scene() -> None:
    # Never call read_factory_settings here: it disables the very Blender MCP add-on that is
    # running this script and drops the live connection. Remove our own datablocks instead.
    scene = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for child in list(scene.collection.children):
        scene.collection.children.unlink(child)
    for coll in list(bpy.data.collections):
        if coll.users == 0 or coll != scene.collection:
            try:
                bpy.data.collections.remove(coll)
            except Exception:
                pass
    for me in list(bpy.data.meshes):
        if me.users == 0:
            bpy.data.meshes.remove(me)
    scene.camera = None


def ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(coll)
    return coll


def make_empty(name: str, coll: bpy.types.Collection, location=(0, 0, 0), parent=None) -> bpy.types.Object:
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.empty_display_size = 0.2
    e.location = location
    coll.objects.link(e)
    if parent is not None:
        e.parent = parent
    return e


# --------------------------------------------------------------------------- #
# materials
# --------------------------------------------------------------------------- #
_IMAGES: dict[str, bpy.types.Image] = {}


def load_image(filename: str, non_color: bool = False) -> bpy.types.Image:
    key = f"{filename}:{non_color}"
    if key not in _IMAGES:
        img = bpy.data.images.load(os.path.join(TEX, filename), check_existing=True)
        if non_color:
            img.colorspace_settings.name = "Non-Color"
        _IMAGES[key] = img
    return _IMAGES[key]


def _set(node, name: str, value) -> None:
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def principled_of(mat: bpy.types.Material):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def make_material(
    name: str,
    color: str | tuple = "#cccccc",
    roughness: float = 0.5,
    metallic: float = 0.0,
    emission: str | tuple | None = None,
    emission_strength: float = 0.0,
    sheen: float = 0.0,
    sheen_roughness: float = 0.4,
    sheen_tint: tuple = (1, 1, 1, 1),
    coat: float = 0.0,
    coat_roughness: float = 0.1,
    normal_tex: str | None = None,
    normal_strength: float = 1.0,
    color_tex: str | None = None,
    rough_tex: str | None = None,
    subsurface: float = 0.0,
    subsurface_radius: tuple = (1.0, 0.3, 0.15),
    subsurface_scale: float = 0.01,
    alpha: float = 1.0,
    specular_ior_level: float = 0.5,
) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat is not None:
        bpy.data.materials.remove(mat)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = principled_of(mat)
    _set(bsdf, "Base Color", hexcol(color) if isinstance(color, str) else color)
    _set(bsdf, "Roughness", roughness)
    _set(bsdf, "Metallic", metallic)
    _set(bsdf, "Sheen Weight", sheen)
    _set(bsdf, "Sheen Roughness", sheen_roughness)
    _set(bsdf, "Sheen Tint", sheen_tint)
    _set(bsdf, "Coat Weight", coat)
    _set(bsdf, "Coat Roughness", coat_roughness)
    _set(bsdf, "Alpha", alpha)
    _set(bsdf, "Specular IOR Level", specular_ior_level)
    if subsurface > 0:
        _set(bsdf, "Subsurface Weight", subsurface)
        _set(bsdf, "Subsurface Radius", subsurface_radius)
        _set(bsdf, "Subsurface Scale", subsurface_scale)
    if emission is not None:
        _set(bsdf, "Emission Color", hexcol(emission) if isinstance(emission, str) else emission)
        _set(bsdf, "Emission Strength", emission_strength)

    if color_tex is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = load_image(color_tex, non_color=False)
        tex.location = (-520, 260)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if rough_tex is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = load_image(rough_tex, non_color=True)
        tex.location = (-520, -40)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])
    if normal_tex is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = load_image(normal_tex, non_color=True)
        tex.location = (-620, -320)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-320, -300)
        nm.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if alpha < 1.0:
        mat.surface_render_method = "DITHERED"
    mat.use_backface_culling = False
    return mat


def build_materials() -> dict[str, bpy.types.Material]:
    """Create the full material library. Returns name -> material."""
    m: dict[str, bpy.types.Material] = {}

    # Tinsel fabric -------------------------------------------------------- #
    m["red"] = make_material(
        "TINSEL_Red", "#b8061a", roughness=0.52, sheen=0.5, sheen_roughness=0.34,
        sheen_tint=hexcol("#ff5268"), normal_tex="tinsel_fuzz_normal.png", normal_strength=0.8,
        specular_ior_level=0.4,
    )
    m["red_fiber"] = make_material(
        "FIBER_RedTinsel", "#da1024", roughness=0.38, sheen=0.8, sheen_roughness=0.27,
        sheen_tint=hexcol("#ff8b9a"), specular_ior_level=0.48,
    )
    m["white"] = make_material(
        "TINSEL_White", "#dfe8f7", roughness=0.6, sheen=0.55, sheen_roughness=0.32,
        sheen_tint=hexcol("#ffffff"), normal_tex="tinsel_fuzz_normal.png", normal_strength=1.15,
        specular_ior_level=0.38,
    )
    m["white_fiber"] = make_material(
        "FIBER_WhiteTinsel", "#f4f7ff", roughness=0.36, sheen=0.8, sheen_roughness=0.25,
        sheen_tint=hexcol("#eaf1ff"), specular_ior_level=0.48,
    )
    m["gold"] = make_material(
        "TINSEL_Gold", "#b06d0d", roughness=0.30, metallic=0.68, sheen=0.35,
        sheen_roughness=0.32, sheen_tint=hexcol("#ffc766"),
        normal_tex="tinsel_fuzz_normal.png", normal_strength=1.25,
    )
    m["gold_fiber"] = make_material(
        "FIBER_GoldTinsel", "#e9a62e", roughness=0.26, metallic=0.75, sheen=0.6,
        sheen_roughness=0.25, sheen_tint=hexcol("#ffe8b8"),
    )
    m["boot_base"] = make_material(
        "BOOT_BronzeMesh", "#553a11", roughness=0.44, metallic=0.74,
        normal_tex="tinsel_fuzz_normal.png", normal_strength=0.9,
    )
    m["dark_cap"] = make_material("BOOT_InnerShadow", "#0b0806", roughness=0.9)

    # LEDs ----------------------------------------------------------------- #
    m["led_red"] = make_material(
        "LED_Red", "#3a0206", roughness=0.18, coat=0.6, coat_roughness=0.08,
        emission=(1.0, 0.005, 0.014, 1.0), emission_strength=46.0,
    )
    m["led_cool"] = make_material(
        "LED_CoolWhite_7000K", "#bfd4ff", roughness=0.16, coat=0.6, coat_roughness=0.08,
        emission=(0.44, 0.68, 1.0, 1.0), emission_strength=40.0,
    )
    m["led_gold"] = make_material(
        "LED_WarmGold_2800K", "#ffd28a", roughness=0.16, coat=0.6, coat_roughness=0.08,
        emission=(1.0, 0.34, 0.028, 1.0), emission_strength=48.0,
    )

    # Wiring and supports --------------------------------------------------- #
    m["wire"] = make_material("WIRE_LightCable", "#1d241b", roughness=0.38, metallic=0.35)
    m["frame"] = make_material("FRAME_DarkSteel", "#24262a", roughness=0.36, metallic=0.85)
    m["sole"] = make_material("BOOT_Sole", "#17130f", roughness=0.62)

    # Platform -------------------------------------------------------------- #
    m["plywood"] = make_material(
        "PLATFORM_PaintedPlywood", "#cfcabb", roughness=0.66,
        color_tex="plywood_color.png", rough_tex="plywood_rough.png",
        normal_tex="plywood_normal.png", normal_strength=0.8,
    )
    m["battens"] = make_material("PLATFORM_DarkBatten", "#191a1b", roughness=0.5, metallic=0.15)
    m["screw"] = make_material("PLATFORM_Screw", "#707277", roughness=0.32, metallic=0.9)

    # Ajay ------------------------------------------------------------------ #
    m["skin"] = make_material(
        "AJAY_Skin", "#9b674d", roughness=0.5, subsurface=0.085,
        subsurface_radius=(1.0, 0.34, 0.16), subsurface_scale=0.012,
        specular_ior_level=0.38,
    )
    m["skin_shadow"] = make_material("AJAY_SkinWarmShadow", "#7e503b", roughness=0.6)
    m["lip"] = make_material("AJAY_Lips", "#7d4a40", roughness=0.48, subsurface=0.05, subsurface_scale=0.004)
    m["mouth"] = make_material("AJAY_MouthCrease", "#321813", roughness=0.7)
    m["hair"] = make_material(
        "AJAY_Hair", "#0e0b0a", roughness=0.56, sheen=0.3, sheen_roughness=0.4,
        sheen_tint=hexcol("#4c372d"),
    )
    m["hair_hi"] = make_material("AJAY_HairHighlight", "#1c1413", roughness=0.48, sheen=0.38, sheen_roughness=0.35, sheen_tint=hexcol("#6a4a3b"))
    m["glasses"] = make_material("AJAY_GlassesFrame", "#070707", roughness=0.24, coat=0.5, coat_roughness=0.08)
    m["lens"] = make_material("AJAY_Lens", "#dbe9ff", roughness=0.03, metallic=0.0, alpha=0.10)
    m["eye_white"] = make_material("AJAY_EyeSclera", "#e3d7c9", roughness=0.28, coat=0.5, coat_roughness=0.05)
    m["iris"] = make_material("AJAY_Iris", "#2b1b12", roughness=0.2, coat=0.6, coat_roughness=0.04)
    m["pupil"] = make_material("AJAY_Pupil", "#030303", roughness=0.15, coat=0.7, coat_roughness=0.03)
    m["eye_glint"] = make_material("AJAY_EyeGlint", "#ffffff", emission="#ffffff", emission_strength=2.0, roughness=0.2)
    m["brow"] = make_material("AJAY_Brows", "#171211", roughness=0.6)
    m["lace"] = make_material("AJAY_LaceGrey", "#8f959e", roughness=0.72)
    m["shoe"] = make_material("AJAY_SneakerUpper", "#eef0f2", roughness=0.58)
    m["shoe_shadow"] = make_material("AJAY_SneakerPanels", "#bfc4cb", roughness=0.62)
    m["shoe_sole"] = make_material("AJAY_SneakerSole", "#c7c7c4", roughness=0.76)
    m["shoe_inner"] = make_material("AJAY_SneakerLining", "#70737a", roughness=0.8)
    m["shirt"] = make_material("AJAY_Shirt", "#4e535c", roughness=0.85)
    m["pants"] = make_material("AJAY_Trousers", "#171c25", roughness=0.86)

    # Street set (Blender scene only) --------------------------------------- #
    m["asphalt"] = make_material("STREET_Asphalt", "#101113", roughness=0.5)
    m["stone"] = make_material("STREET_BuildingStone", "#29231e", roughness=0.86)
    m["stone_trim"] = make_material("STREET_StoneTrim", "#3a3128", roughness=0.78)
    m["iron"] = make_material("STREET_WroughtIron", "#0d0e10", roughness=0.5, metallic=0.6)
    m["lamp_globe"] = make_material(
        "STREET_LampGlow", "#ffc070", emission=(1.0, 0.46, 0.11, 1.0), emission_strength=140.0, roughness=0.2,
    )
    m["lamp_far"] = make_material(
        "STREET_FarLampGlow", "#ffbb72", emission=(1.0, 0.52, 0.18, 1.0), emission_strength=45.0, roughness=0.2,
    )
    m["window_warm"] = make_material(
        "STREET_WindowWarm", "#ffc789", emission=(1.0, 0.58, 0.26, 1.0), emission_strength=2.3, roughness=0.4,
    )
    m["window_cool"] = make_material(
        "STREET_WindowCool", "#a8c5de", emission=(0.45, 0.62, 0.85, 1.0), emission_strength=0.45, roughness=0.4,
    )
    m["foliage"] = make_material("STREET_TreeSilhouette", "#070b0a", roughness=0.95)

    return m


# --------------------------------------------------------------------------- #
# mesh helpers
# --------------------------------------------------------------------------- #
def new_mesh(
    name: str,
    verts: Sequence[Sequence[float]],
    faces: Sequence[Sequence[int]],
    mat: bpy.types.Material | None,
    coll: bpy.types.Collection,
    parent=None,
    uvs: Sequence[tuple[float, float]] | None = None,
    smooth: bool = True,
    recalc: bool = False,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_mesh")
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.update()
    if uvs is not None:
        uvl = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            for li in poly.loop_indices:
                uvl.data[li].uv = uvs[mesh.loops[li].vertex_index]
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    if mat is not None:
        mesh.materials.append(mat)
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    return obj


def grid_faces(rows: int, cols: int, wrap: bool = True, offset: int = 0) -> list[tuple[int, int, int, int]]:
    faces = []
    cc = cols if wrap else cols - 1
    for r in range(rows - 1):
        for c in range(cc):
            a = offset + r * cols + c
            b = offset + r * cols + (c + 1) % cols
            d = offset + (r + 1) * cols + c
            e = offset + (r + 1) * cols + (c + 1) % cols
            faces.append((a, b, e, d))
    return faces


def make_loft(
    name: str,
    rings: Sequence[Sequence[Vector]],
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    cap_start: bool = True,
    cap_end: bool = True,
    uv_scale: tuple[float, float] = (6.0, 4.0),
    recalc: bool = True,
) -> bpy.types.Object:
    """Loft closed rings into a tube-like closed mesh, with UVs."""
    cols = len(rings[0])
    rows = len(rings)
    verts: list[Vector] = []
    uvs: list[tuple[float, float]] = []
    for r, ring in enumerate(rings):
        assert len(ring) == cols
        for c, p in enumerate(ring):
            verts.append(Vector(p))
            uvs.append((c / cols * uv_scale[0], r / (rows - 1) * uv_scale[1]))
    faces = grid_faces(rows, cols, True)
    if cap_start:
        cidx = len(verts)
        centre = sum((Vector(p) for p in rings[0]), Vector()) / cols
        verts.append(centre)
        uvs.append((0.5, 0.0))
        for c in range(cols):
            faces.append((cidx, (c + 1) % cols, c))
    if cap_end:
        cidx = len(verts)
        centre = sum((Vector(p) for p in rings[-1]), Vector()) / cols
        verts.append(centre)
        uvs.append((0.5, 1.0))
        base = (rows - 1) * cols
        for c in range(cols):
            faces.append((cidx, base + c, base + (c + 1) % cols))
    return new_mesh(name, verts, faces, mat, coll, parent=parent, uvs=uvs, smooth=True, recalc=recalc)


def unit_sphere_data(segments: int = 32, rings: int = 20):
    """Return unit-sphere verts, faces, UVs. Front of the sphere is -Y."""
    verts = [Vector((0, 0, 1))]
    uvs = [(0.5, 1.0)]
    for i in range(1, rings):
        theta = math.pi * i / rings
        z = math.cos(theta)
        r = math.sin(theta)
        for j in range(segments):
            phi = TAU * j / segments - math.pi / 2  # j=0 -> front (-Y)
            verts.append(Vector((r * math.cos(phi), r * math.sin(phi), z)))
            uvs.append((j / segments, 1.0 - i / rings))
    verts.append(Vector((0, 0, -1)))
    uvs.append((0.5, 0.0))
    faces = []
    # top cap
    for j in range(segments):
        faces.append((0, 1 + j, 1 + (j + 1) % segments))
    # bands
    for i in range(rings - 2):
        r0 = 1 + i * segments
        r1 = r0 + segments
        for j in range(segments):
            a, b = r0 + j, r0 + (j + 1) % segments
            c, d = r1 + j, r1 + (j + 1) % segments
            faces.append((a, c, d, b))
    # bottom cap
    bot = len(verts) - 1
    rlast = 1 + (rings - 2) * segments
    for j in range(segments):
        faces.append((bot, rlast + (j + 1) % segments, rlast + j))
    return verts, faces, uvs


def make_ellipsoid(
    name: str,
    center: Sequence[float],
    scale: Sequence[float],
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    segments: int = 32,
    rings: int = 20,
    rotation: Euler | tuple | None = None,
    deform: Callable[[Vector], Vector] | None = None,
    uv_scale: tuple[float, float] = (2.0, 2.0),
) -> bpy.types.Object:
    sv, sf, suv = unit_sphere_data(segments, rings)
    rot = Euler(rotation, "XYZ") if rotation is not None else None
    c = Vector(center)
    verts = []
    for p in sv:
        q = deform(p.copy()) if deform is not None else p.copy()
        q = Vector((q.x * scale[0], q.y * scale[1], q.z * scale[2]))
        if rot is not None:
            q.rotate(rot)
        verts.append(c + q)
    uvs = [(u * uv_scale[0], v * uv_scale[1]) for u, v in suv]
    return new_mesh(name, verts, sf, mat, coll, parent=parent, uvs=uvs, smooth=True, recalc=True)


def make_box(
    name: str,
    center: Sequence[float],
    size: Sequence[float],
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    bevel: float = 0.0,
    rotation: Sequence[float] | None = None,
) -> bpy.types.Object:
    rot = rotation or (0, 0, 0)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=3, affect="EDGES", clamp_overlap=True)
    mesh = bpy.data.meshes.new(name + "_mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = tuple(center)
    obj.rotation_euler = Euler(rot, "XYZ")
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    mesh.materials.append(mat)
    # Box-projected UVs so image textures export cleanly.
    uvl = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        n = poly.normal
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if abs(n.z) > 0.55:
                uv = (co.x / size[0] * 1.15 + 0.5, co.y / size[1] * 1.15 + 0.5)
            elif abs(n.x) > 0.55:
                uv = (co.y / size[1] * 1.1 + 0.5, co.z / size[2] * 3.0 + 0.15)
            else:
                uv = (co.x / size[0] * 1.1 + 0.5, co.z / size[2] * 3.0 + 0.15)
            uvl.data[li].uv = uv
    for p in mesh.polygons:
        p.use_smooth = False
    return obj


def make_curve_tube(
    name: str,
    points: Sequence[Sequence[float]],
    radii: Sequence[float] | float,
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    sides: int = 8,
    segments_per_span: int = 8,
    smooth_closed: bool = False,
) -> bpy.types.Object:
    """Smooth tube through control points (Catmull-Rom) using mesh geometry."""
    wb = WireBuilder()
    ctrl = [Vector(p) for p in points]
    if isinstance(radii, (int, float)):
        rads = [float(radii)] * len(ctrl)
    else:
        rads = list(radii)
    if smooth_closed:
        ctrl_loop = [ctrl[-1]] + ctrl + [ctrl[0], ctrl[1]]
    else:
        ctrl_loop = [ctrl[0]] + ctrl + [ctrl[-1]]
    n = len(ctrl) - 1
    total = n * segments_per_span
    path = []
    for i in range(total + 1):
        t = i / total
        f = t * n
        k = min(int(f), n - 1)
        u = f - k
        p0, p1, p2, p3 = ctrl_loop[k], ctrl_loop[k + 1], ctrl_loop[k + 2], ctrl_loop[k + 3]
        pt = 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u)
        rt = (1 - u) * rads[k] + u * rads[k + 1]
        path.append((pt, rt))
    wb.add_path_with_radii(path, sides=sides)
    return wb.build(name, mat, coll, parent=parent)


# --------------------------------------------------------------------------- #
# sweep paths (arms, hat, cuffs)
# --------------------------------------------------------------------------- #
def catmull(points: Sequence[Vector], t: float) -> Vector:
    n = len(points) - 1
    f = clamp(t, 0.0, 1.0) * n
    i = min(int(f), n - 1)
    u = f - i
    p0 = points[max(i - 1, 0)]
    p1 = points[i]
    p2 = points[i + 1]
    p3 = points[min(i + 2, n)]
    return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u)


class SweepPath:
    """Catmull-Rom centre line with linearly interpolated radius and stable frames."""

    def __init__(self, ctrl: Sequence[Sequence[float]], radii: Sequence[float], ref: Sequence[float] = (0, 1, 0)):
        self.ctrl = [Vector(p) for p in ctrl]
        self.radii = list(radii)
        self.ref = Vector(ref).normalized()

    def center(self, t: float) -> Vector:
        return catmull(self.ctrl, t)

    def radius(self, t: float) -> float:
        n = len(self.radii) - 1
        f = clamp(t, 0.0, 1.0) * n
        i = min(int(f), n - 1)
        return lerp(self.radii[i], self.radii[i + 1], f - i)

    def frame(self, t: float) -> tuple[Vector, Vector, Vector]:
        e = 0.002
        t0, t1 = clamp(t - e, 0, 1), clamp(t + e, 0, 1)
        tan = (self.center(t1) - self.center(t0)).normalized()
        ref = self.ref
        if abs(tan.dot(ref)) > 0.94:
            ref = Vector((0, 0, 1)) if abs(tan.z) < 0.9 else Vector((1, 0, 0))
        side = tan.cross(ref).normalized()
        other = tan.cross(side).normalized()
        return tan, side, other

    def point(self, t: float, phi: float, radial_offset: float = 0.0) -> Vector:
        c = self.center(t)
        tan, side, other = self.frame(t)
        r = self.radius(t) + radial_offset
        return c + (side * math.cos(phi) + other * math.sin(phi)) * r

    def normal(self, t: float, phi: float) -> Vector:
        tan, side, other = self.frame(t)
        return (side * math.cos(phi) + other * math.sin(phi)).normalized()


def make_sweep_mesh(
    name: str,
    path: SweepPath,
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    steps: int = 40,
    cols: int = 24,
    cap_start: bool = True,
    cap_end: bool = True,
    uv_scale: tuple[float, float] = (3.0, 3.0),
    t0: float = 0.0,
    t1: float = 1.0,
) -> bpy.types.Object:
    rings = []
    for i in range(steps + 1):
        t = lerp(t0, t1, i / steps)
        c = path.center(t)
        tan, side, other = path.frame(t)
        r = path.radius(t)
        rings.append([c + (side * math.cos(TAU * j / cols) + other * math.sin(TAU * j / cols)) * r for j in range(cols)])
    return make_loft(name, rings, mat, coll, parent=parent, cap_start=cap_start, cap_end=cap_end, uv_scale=uv_scale)


# --------------------------------------------------------------------------- #
# wires, LED bulbs, tinsel fibres
# --------------------------------------------------------------------------- #
class WireBuilder:
    """Accumulates low-sided tubes for light cables, frames and small details."""

    def __init__(self):
        self.verts: list[Vector] = []
        self.faces: list[tuple[int, int, int, int]] = []

    def add_path_with_radii(self, path: Sequence[tuple[Vector, float]], sides: int = 4, cap: bool = False) -> None:
        pts = [Vector(p) for p, _ in path]
        if len(pts) < 2:
            return
        base = len(self.verts)
        n = len(pts)
        prev_side = None
        for i, (p, r) in enumerate(path):
            if i == 0:
                tan = (pts[1] - pts[0]).normalized()
            elif i == n - 1:
                tan = (pts[-1] - pts[-2]).normalized()
            else:
                tan = (pts[i + 1] - pts[i - 1]).normalized()
            ref = Vector((0, 0, 1)) if abs(tan.z) < 0.92 else Vector((0, 1, 0))
            side = tan.cross(ref).normalized()
            if prev_side is not None and side.dot(prev_side) < 0:
                side = -side
            prev_side = side
            other = tan.cross(side).normalized()
            for j in range(sides):
                a = TAU * j / sides
                self.verts.append(p + (side * math.cos(a) + other * math.sin(a)) * r)
        for i in range(n - 1):
            for j in range(sides):
                a = base + i * sides + j
                b = base + i * sides + (j + 1) % sides
                c = base + (i + 1) * sides + (j + 1) % sides
                d = base + (i + 1) * sides + j
                self.faces.append((a, b, c, d))
        if cap:
            # cheap flat end caps
            c0 = len(self.verts)
            self.verts.append(pts[0])
            for j in range(sides):
                self.faces.append((c0, base + (j + 1) % sides, base + j))
            c1 = len(self.verts)
            self.verts.append(pts[-1])
            last = base + (n - 1) * sides
            for j in range(sides):
                self.faces.append((c1, last + j, last + (j + 1) % sides))

    def add_polyline(self, points: Sequence[Sequence[float]], radius: float = 0.0016, sides: int = 4, cap: bool = False) -> None:
        self.add_path_with_radii([(Vector(p), radius) for p in points], sides=sides, cap=cap)

    def add_ellipse(self, center: Sequence[float], ax: float, ay: float, plane: str = "xy", radius: float = 0.006, n: int = 40, sides: int = 6) -> None:
        c = Vector(center)
        pts = []
        for i in range(n + 1):
            a = TAU * i / n
            if plane == "xy":
                pts.append(c + Vector((ax * math.cos(a), ay * math.sin(a), 0)))
            elif plane == "xz":
                pts.append(c + Vector((ax * math.cos(a), 0, ay * math.sin(a))))
            else:
                pts.append(c + Vector((0, ax * math.cos(a), ay * math.sin(a))))
        self.add_polyline(pts, radius=radius, sides=sides)

    def build(self, name: str, mat: bpy.types.Material, coll: bpy.types.Collection, parent=None) -> bpy.types.Object:
        return new_mesh(name, self.verts, self.faces, mat, coll, parent=parent, smooth=True, recalc=False)


def _icosahedron():
    phi = (1 + 5 ** 0.5) / 2
    v = [(-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0), (0, -1, phi), (0, 1, phi),
         (0, -1, -phi), (0, 1, -phi), (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1)]
    v = [Vector(p).normalized() for p in v]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
         (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
         (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
         (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    # Make sure every triangle winds outward.
    fixed = []
    for a, b, c in f:
        n = (v[b] - v[a]).cross(v[c] - v[a])
        if n.dot(v[a] + v[b] + v[c]) < 0:
            fixed.append((a, c, b))
        else:
            fixed.append((a, b, c))
    return v, fixed


ICO_V, ICO_F = _icosahedron()


class BulbBuilder:
    """Builds one mesh containing hundreds of tiny emissive LED bulbs."""

    def __init__(self, jitter_radius: float = 0.0004):
        self.verts: list[Vector] = []
        self.faces: list[tuple[int, int, int]] = []
        self.jitter_radius = jitter_radius
        self.count = 0

    def add(self, p: Sequence[float], radius: float, rng: random.Random | None = None, squash: float = 1.0) -> None:
        c = Vector(p)
        base = len(self.verts)
        rot = None
        if rng is not None:
            r = radius + rng.uniform(-self.jitter_radius, self.jitter_radius)
            rot = Euler((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, TAU))).to_matrix()
        else:
            r = radius
        for v in ICO_V:
            q = v * r
            if squash != 1.0:
                q.z *= squash
            if rot is not None:
                q = rot @ q
            self.verts.append(c + q)
        for a, b, c_i in ICO_F:
            self.faces.append((base + a, base + b, base + c_i))
        self.count += 1

    def build(self, name: str, mat: bpy.types.Material, coll: bpy.types.Collection, parent=None) -> bpy.types.Object:
        return new_mesh(name, self.verts, self.faces, mat, coll, parent=parent, smooth=True, recalc=False)


def _mesh_triangle_samples(objects: Sequence[bpy.types.Object]):
    tri_pts = []
    tri_nrm = []
    tri_area = []
    for obj in objects:
        me = obj.data
        me.calc_loop_triangles()
        mw = obj.matrix_world
        vs = me.vertices
        for tri in me.loop_triangles:
            a, b, c = (vs[tri.vertices[i]].co.copy() for i in range(3))
            n = (b - a).cross(c - a)
            area = n.length * 0.5
            if area < 1e-10:
                continue
            tri_pts.append((a, b, c))
            tri_nrm.append(n.normalized())
            tri_area.append(area)
    return tri_pts, tri_nrm, np.array(tri_area, dtype=np.float64)


def make_tinsel_fibres(
    name: str,
    objects: Sequence[bpy.types.Object],
    count: int,
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    parent=None,
    seed: int = 1,
    length: tuple[float, float] = (0.018, 0.042),
    width: tuple[float, float] = (0.0020, 0.0042),
    droop: float = 0.24,
    normal_weight: float = 0.82,
    outward_bias: Sequence[float] = (0, -0.08, 0),
) -> bpy.types.Object | None:
    """Scatter tapered metallic tinsel strands over base meshes (local coords)."""
    tri_pts, tri_nrm, tri_area = _mesh_triangle_samples(objects)
    if len(tri_area) == 0 or count <= 0:
        return None
    probs = tri_area / tri_area.sum()
    rng = np.random.default_rng(seed)
    picks = rng.choice(len(probs), size=count, p=probs)
    verts: list[Vector] = []
    faces: list[tuple[int, int, int]] = []
    bias = Vector(outward_bias)
    for ti in picks:
        a, b, c = tri_pts[ti]
        u, v = rng.random(), rng.random()
        if u + v > 1.0:
            u, v = 1.0 - u, 1.0 - v
        w = 1.0 - u - v
        p0 = a * w + b * u + c * v
        n = tri_nrm[ti]
        rv = Vector(rng.normal(size=3))
        L = rng.uniform(*length)
        d = (n * normal_weight + rv * 0.62 + bias + Vector((0, 0, -droop))).normalized()
        # Tangent perpendicular to growth direction gives the ribbon its face.
        tangent = rv - d * rv.dot(d)
        if tangent.length < 1e-4:
            tangent = d.cross(Vector((0, 0, 1)))
            if tangent.length < 1e-4:
                tangent = d.cross(Vector((0, 1, 0)))
        tangent.normalize()
        wdir = d.cross(tangent).normalized()
        wd = rng.uniform(*width)
        p1 = p0 + d * (L * 0.55) + Vector(rng.normal(0, 0.0025, 3))
        p2 = p0 + d * L + Vector((rng.normal(0, 0.002), rng.normal(0, 0.002), -0.004 - 0.06 * L))
        base = len(verts)
        verts.extend([
            p0 - wdir * wd * 0.55,
            p0 + wdir * wd * 0.55,
            p1 - wdir * wd,
            p1 + wdir * wd,
            p2,
        ])
        faces.append((base, base + 1, base + 3, base + 2))
        faces.append((base + 2, base + 3, base + 4))
    return new_mesh(name, verts, faces, mat, coll, parent=parent, smooth=True, recalc=False)


def fill_uv_object(obj: bpy.types.Object) -> None:
    """Cube-project UVs for primitive boxes/spheres that lack one."""
    me = obj.data
    if me.uv_layers:
        return
    uvl = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        n = poly.normal
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            if abs(n.z) > 0.5:
                uv = (co.x, co.y)
            elif abs(n.x) > 0.5:
                uv = (co.y, co.z)
            else:
                uv = (co.x, co.z)
            uvl.data[li].uv = uv


def point_ellipse_angle(a: float, b: float, t: float) -> tuple[float, float, Vector]:
    """Point, outward normal and tangent on ellipse (in a 2D plane) at parameter t."""
    x, y = a * math.cos(t), b * math.sin(t)
    nx, ny = math.cos(t) / a, math.sin(t) / b
    ln = math.hypot(nx, ny)
    return x, y, Vector((nx / ln, ny / ln, 0.0))


def ellipse_perimeter(a: float, b: float, n: int = 72) -> float:
    s = 0.0
    prev = Vector((a, 0.0))
    for i in range(1, n + 1):
        t = TAU * i / n
        p = Vector((a * math.cos(t), b * math.sin(t)))
        s += (p - prev).length
        prev = p
    return s
