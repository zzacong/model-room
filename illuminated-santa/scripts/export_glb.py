"""Export the hero (Santa prop + Ajay + platform) as a self-contained web GLB."""
from __future__ import annotations

import json
import os
import struct
import time

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "model.glb")

# Deselect everything, then select only the hero collections.
for ob in bpy.context.view_layer.objects:
    ob.select_set(False)
selected = []
for cname in ("Hero_Prop", "Ajay_Human", "Set_Platform"):
    coll = bpy.data.collections[cname]
    for ob in coll.all_objects:
        ob.hide_set(False)
        ob.select_set(True)
        selected.append(ob)
bpy.context.view_layer.objects.active = bpy.data.objects["TINSEL_Coat"]

# Stats
prop_objs = [o for o in bpy.data.collections["Hero_Prop"].all_objects if o.type == "MESH"]
zs = []
for o in prop_objs:
    for c in o.bound_box:
        zs.append((o.matrix_world @ Vector(c)).z)
led_counts = {
    "red": sum(1 for _ in bpy.data.objects["LED_Red"].data.polygons) // 20,
    "cool_white": sum(1 for _ in bpy.data.objects["LED_CoolWhite"].data.polygons) // 20,
    "gold": sum(1 for _ in bpy.data.objects["LED_WarmGold"].data.polygons) // 20,
}
print("PROP_Z_RANGE", round(min(zs), 4), round(max(zs), 4), "figure height", round(max(zs) - 0.06, 4))
print("LED_COUNTS", led_counts, "selected", len(selected))

# Make sure any existing exporter operator args are compatible with Blender 5.3.
kwargs = dict(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_animations=False,
    export_skins=False,
    export_morph=False,
)
t = time.time()
bpy.ops.export_scene.gltf(**kwargs)
print("EXPORTED", OUT, os.path.getsize(OUT), "bytes in", round(time.time() - t, 1), "s")

# Read back the GLB JSON header to verify structure.
with open(OUT, "rb") as fh:
    magic, version, length = struct.unpack("<4sII", fh.read(12))
    clen, ctype = struct.unpack("<II", fh.read(8))
    data = json.loads(fh.read(clen).decode("utf-8"))
print("GLB", magic, version, length)
print("meshes", len(data.get("meshes", [])), "nodes", len(data.get("nodes", [])), "materials", len(data.get("materials", [])), "images", len(data.get("images", [])))
print("extensionsUsed", data.get("extensionsUsed"))
print("material_names", [m.get("name") for m in data.get("materials", [])])
print("image_mimes", [(i.get("name"), i.get("mimeType")) for i in data.get("images", [])])
print("scene_node_names", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
