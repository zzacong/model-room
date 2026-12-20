"""Shared helpers for the Tide & Palms Blender build scripts."""
from __future__ import annotations

import json
import math
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
BLEND_PATH = ROOT / "scene.blend"


# ----------------------------------------------------------------------------
# Scene / collection helpers
# ----------------------------------------------------------------------------
def ensure_collection(name: str, parent: bpy.types.Collection | None = None):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(col)
    return col


def move_to_collection(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def link_object(obj, col):
    col.objects.link(obj)
    return obj


def look_at(obj, target):
    from mathutils import Vector
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def select_only(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_modifier(obj, name):
    select_only(obj)
    bpy.ops.object.modifier_apply(modifier=name)


def smooth_mesh(obj, angle=None):
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if angle is not None:
        try:
            obj.data.set_sharp_from_angle(angle=angle)
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Node helpers
# ----------------------------------------------------------------------------
def new_node(nt, kind, loc=(0, 0), label=None):
    n = nt.nodes.new(kind)
    n.location = loc
    if label:
        n.label = label
    return n


def set_in(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value
        return True
    return False


def principled(nt, loc=(300, 0)):
    for n in nt.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = loc
    return bsdf


def image_node(nt, rel_path, non_color=False, loc=(-500, 0), label=None):
    img = bpy.data.images.load(str(ASSETS / rel_path), check_existing=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.location = loc
    n.interpolation = "Linear"
    if label:
        n.label = label
    return n


def ramp(nt, fac_socket, stops, loc=(0, 0), interpolation="LINEAR"):
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.location = loc
    r.color_ramp.interpolation = interpolation
    elems = r.color_ramp.elements
    while len(elems) > 1:
        elems.remove(elems[-1])
    elems[0].position = stops[0][0]
    elems[0].color = stops[0][1]
    for pos, color in stops[1:]:
        e = elems.new(pos)
        e.color = color
    if fac_socket is not None:
        nt.links.new(fac_socket, r.inputs["Fac"])
    return r


def map_range(nt, socket, from_min, from_max, to_min, to_max, loc=(0, 0), clamp=True):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.location = loc
    n.clamp = clamp
    n.inputs["From Min"].default_value = from_min
    n.inputs["From Max"].default_value = from_max
    n.inputs["To Min"].default_value = to_min
    n.inputs["To Max"].default_value = to_max
    if socket is not None:
        nt.links.new(socket, n.inputs["Value"])
    return n


def make_uv_material(name, tex_id, maps, tile=(1.0, 1.0, 1.0), uv_map=None, bump_strength=1.0,
                     rough_mult=1.0, value=1.0, saturation=1.0, rotation=0.0, tint=None):
    """PBR material from Poly Haven texture maps, using UV coordinates."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = principled(nt)
    tc = new_node(nt, "ShaderNodeTexCoord", (-1300, 100))
    mp = new_node(nt, "ShaderNodeMapping", (-1100, 100))
    mp.inputs["Scale"].default_value = tile
    mp.inputs["Rotation"].default_value = (0, 0, rotation)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    diff = image_node(nt, maps["Diffuse"], False, (-850, 420), "Diffuse")
    nt.links.new(mp.outputs["Vector"], diff.inputs["Vector"])
    color_out = diff.outputs["Color"]
    if value != 1.0 or saturation != 1.0 or tint is not None:
        hsv = new_node(nt, "ShaderNodeHueSaturation", (-520, 420))
        hsv.inputs["Saturation"].default_value = saturation
        hsv.inputs["Value"].default_value = value
        nt.links.new(color_out, hsv.inputs["Color"])
        color_out = hsv.outputs["Color"]
        if tint is not None:
            mix = new_node(nt, "ShaderNodeMixRGB", (-260, 420))
            mix.blend_type = "MULTIPLY"
            mix.inputs["Fac"].default_value = 1.0
            mix.inputs["Color2"].default_value = (*tint, 1.0)
            nt.links.new(color_out, mix.inputs["Color1"])
            color_out = mix.outputs["Color"]
    nt.links.new(color_out, bsdf.inputs["Base Color"])

    if "arm" in maps:
        arm = image_node(nt, maps["arm"], True, (-850, 60), "AO / Roughness / Metal")
        nt.links.new(mp.outputs["Vector"], arm.inputs["Vector"])
        sep = new_node(nt, "ShaderNodeSeparateColor", (-560, 60))
        nt.links.new(arm.outputs["Color"], sep.inputs["Color"])
        mul = new_node(nt, "ShaderNodeMath", (-260, 60))
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = rough_mult
        nt.links.new(sep.outputs["Green"], mul.inputs[0])
        nt.links.new(mul.outputs["Value"], bsdf.inputs["Roughness"])
    if "nor_gl" in maps:
        nor = image_node(nt, maps["nor_gl"], True, (-850, -280), "Normal GL")
        nt.links.new(mp.outputs["Vector"], nor.inputs["Vector"])
        nm = new_node(nt, "ShaderNodeNormalMap", (-280, -280))
        nm.inputs["Strength"].default_value = bump_strength
        nt.links.new(nor.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


# ----------------------------------------------------------------------------
# Beach geometry functions (world metres; X right, Y toward horizon, Z up)
# ----------------------------------------------------------------------------
def shore_x(y: float) -> float:
    return 4.7 - 0.10 * (y + 14.0) - 0.011 * (y + 14.0) ** 2 + 0.35 * math.sin(0.32 * y + 0.6)


def shore_x_np(y):
    import numpy as np
    return 4.7 - 0.10 * (y + 14.0) - 0.011 * (y + 14.0) ** 2 + 0.35 * np.sin(0.32 * y + 0.6)


def sand_height(x: float, y: float) -> float:
    """World-space sand-terrain height, including the vegetated headland."""
    import numpy as np
    return float(sand_height_np(np.array([x], dtype=float), np.array([y], dtype=float))[0])


def sand_height_np(x, y):
    import numpy as np
    sx = shore_x_np(y)
    d = x - sx
    e = np.maximum(-d, 0.0)
    # gentle beach face into the water, dry shelf up to the dune
    z = np.where(d >= 0, -0.085 * d - 0.004 * d * d, 0.085 * e + 0.003 * e * e)
    # low dune humps along the back of the beach
    z += 0.38 * np.exp(-(((x + 12.5) / 5.0) ** 2 + ((y + 12.0) / 13.0) ** 2))
    z += 0.24 * np.exp(-(((x + 0.5) / 4.5) ** 2 + ((y + 10.5) / 6.5) ** 2))
    # the headland (left mid-ground) - a planted rise reaching toward the water behind the palapa
    z += 2.70 * np.exp(-(((x + 9.6) / 4.5) ** 2 + ((y - 14.2) / 5.8) ** 2))
    z += 1.60 * np.exp(-(((x + 17.0) / 7.0) ** 2 + ((y - 22.0) / 9.0) ** 2))
    z += 1.00 * np.exp(-(((x + 7.2) / 3.8) ** 2 + ((y - 11.2) / 4.2) ** 2))
    # subtle dry-sand undulation, faded out at the waterline
    land = np.clip(e / 4.0, 0.0, 1.0)
    z += land * (0.035 * np.sin(0.65 * x + 0.9 * y) + 0.028 * np.sin(1.1 * y - 0.4 * x + 1.3))
    return z


def param_shore_object(y: float, x: float, z_offset: float = 0.0) -> float:
    return sand_height(x, y) + z_offset
