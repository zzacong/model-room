"""Instance Poly Haven glTF prototypes from the hidden library collection."""
from __future__ import annotations

import bpy
from mathutils import Euler


def proto_map():
    lib = bpy.data.collections["10_PolyHaven_Library"]
    return {o.name: o for o in lib.objects if o.type == "MESH"}


def instance(proto_name, loc, rot_z=0.0, scale=1.0, col=None, name=None, tilt=(0.0, 0.0),
             proto=None, scale_xyz=None):
    p = (proto or proto_map())[proto_name]
    obj = bpy.data.objects.new(name or f"{proto_name}_inst", p.data)
    (col or bpy.context.scene.collection).objects.link(obj)
    obj.location = loc
    obj.rotation_euler = Euler((tilt[0], tilt[1], rot_z), "XYZ")
    obj.scale = scale_xyz if scale_xyz is not None else (scale, scale, scale)
    return obj
