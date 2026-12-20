"""One-shot scene builder. Run inside Blender through the Blender MCP add-on."""
from __future__ import annotations

import os
import sys
import time
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)

import importlib
import textures
import santa_lib
import build_prop
import build_human
import build_set

# Blender keeps sys.modules alive between MCP execute_code calls, so explicitly reload our
# modules to make iterative edits take effect.
importlib.reload(textures)
importlib.reload(santa_lib)
importlib.reload(build_prop)
importlib.reload(build_human)
importlib.reload(build_set)

t0 = time.time()
textures.make_all(os.path.join(ROOT, "assets", "textures"))
santa_lib.clear_scene()
scene = bpy.context.scene
scene.name = "Illuminated_Santa_NightStreet"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"
scene.frame_start = 1
scene.frame_end = 1

scene_coll = scene.collection
mats = santa_lib.build_materials()
print("materials:", len(mats), "t=%.1fs" % (time.time() - t0))
prop = build_prop.build_prop(mats, scene_coll)
print("prop done t=%.1fs" % (time.time() - t0))
human = build_human.build_human(mats, scene_coll)
print("human done t=%.1fs" % (time.time() - t0))
set_info = build_set.build_set(mats, scene_coll, scene)
print("set done t=%.1fs" % (time.time() - t0))

# saved packed master file
blend_path = os.path.join(ROOT, "scene.blend")
for img in bpy.data.images:
    if img.source == "FILE" and img.packed_file is None:
        try:
            img.pack()
        except Exception:
            print("pack warning for", img.name, traceback.format_exc())
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("SAVED", blend_path, "t=%.1fs" % (time.time() - t0))
print("PACKED_IMAGES", [(i.name, bool(i.packed_file)) for i in bpy.data.images if i.source == "FILE"])
print("LEDS", prop["led_counts"], "TOTAL", sum(prop["led_counts"].values()))
