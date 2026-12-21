"""Headless export of the TC-12 presentation to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `Presentation` collection is exported (monitor, stand, 29 emissive
screen layers, Monitor_Rig empty). The Studio collection (cyclorama, lights,
cameras) stays in Blender.

Depth-safe screen stack: the emissive layers are separated in real geometry
(glTF local z, metres, +Z out of the screen toward the viewer):
  Body_Shell front +0.0300 < Screen_Liner +0.0330 < plates +0.0360 <
  numerals/title +0.0390 < fade planes +0.0420
with 3.0 mm between every neighbouring pair (plates are 6.0 mm in front of the
shell). Inactive layers are not left on any visible plane: each of the 31
animated layers is keyed on every frame 1-361 with a translation and a scale.
When visible it sits at its depth plane at normal scale; when hidden it is
parked at glTF z = -0.0100 (40 mm inside the opaque body shell) and collapsed
to 0.0001 scale. Keys are written as glTF STEP (Blender CONSTANT keys), so
cuts between frames are never interpolated and the clip replays the 30 fps
sequence frame-for-frame, looping seamlessly (key 361 repeats key 1).
"""
import json
import math
import os
import struct
import sys

sys.dont_write_bytecode = True
import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import build_broadcast_countdown as seq  # noqa: E402
import build_presentation as pres  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")
CLIP_NAME = "BroadcastCountdown_360f"
FPS = seq.FPS
CLIP_KEYS = seq.TOTAL_FRAMES + 1  # 361: frame 361 == frame 1 for a seamless 12.0 s loop
HIDDEN = pres.HIDDEN_SCALE
Z = pres.LAYER_STACK_Z
GAP_MM = pres.LAYER_SEPARATIONS_MM

scene = bpy.context.scene
view_layer = bpy.context.view_layer
presentation = bpy.data.collections.get("Presentation")
if presentation is None:
    raise SystemExit("Presentation collection is missing; run scripts/build_presentation.py first")
keep_objects = list(presentation.all_objects)
for required in ("Monitor_Rig", "Screen_Plate_00", "Screen_Title_Launch", "Screen_Fade_360", "Tally_Lens_Amber"):
    if bpy.data.objects.get(required) not in keep_objects:
        raise SystemExit(f"{required} is missing from Presentation")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Monitor_Rig"]

original_end = scene.frame_end
scene.frame_start = 1
scene.frame_end = CLIP_KEYS
scene.frame_set(1)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_anim_scene_split_object=False,
    export_nla_strips_merged_animation_name=CLIP_NAME,
    export_frame_range=True,
    export_frame_step=1,
    export_force_sampling=True,
    export_optimize_animation_size=False,
    export_anim_single_armature=True,
    export_anim_slide_to_zero=True,
    export_bake_animation=False,
    export_current_frame=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_skins=False,
    export_morph=False,
)

# --------------------------------------------------------------------------- Blender-side bounds / triangles
scene.frame_set(100)
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
mesh_count = 0
per_object = {}
for obj in keep_objects:
    if obj.type != "MESH":
        continue
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    mesh_count += 1
    per_object[obj.name] = tris
    world = evaluated.matrix_world.copy()
    for vertex in mesh.vertices:
        point = world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()
scene.frame_end = original_end

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects), "MESH_OBJECTS", mesh_count)
print("EXPORTED_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 5) for v in (maxs - mins)])

# --------------------------------------------------------------------------- GLB readback
COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, _ = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len + 8
    return blob, doc, bin_off, magic.decode("ascii"), version, length


def accessor_values(doc, blob, bin_off, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMPONENT[acc["componentType"]]
    ncomp = NCOMP[acc["type"]]
    stride = view.get("byteStride") or ncomp * size
    start = bin_off + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        values = struct.unpack_from("<" + fmt * ncomp, blob, start + i * stride)
        out.append(values if ncomp > 1 else values[0])
    return out


blob, doc, bin_off, magic, version, length = read_glb(out_path)
nodes = doc["nodes"]
node_names = [n.get("name") for n in nodes]
meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
animations = doc.get("animations", [])
images = doc.get("images", [])
textures = doc.get("textures", [])
glb_unique_tris = 0
glb_tris = 0
glb_verts = 0
for mesh in meshes:
    for prim in mesh["primitives"]:
        if prim.get("mode", 4) != 4:
            continue
        glb_unique_tris += doc["accessors"][prim["indices"]]["count"] // 3
        glb_verts += doc["accessors"][prim["attributes"]["POSITION"]]["count"]
for node in nodes:
    if "mesh" in node:
        for prim in meshes[node["mesh"]]["primitives"]:
            if prim.get("mode", 4) == 4:
                glb_tris += doc["accessors"][prim["indices"]]["count"] // 3
print("GLB", magic, "v", version, "bytes", length)
print("meshes", len(meshes), "nodes", len(nodes), "materials", len(materials), "images", len(images), "textures", len(textures),
      "animations", [(a.get("name"), len(a["channels"])) for a in animations], "cameras", len(doc.get("cameras", [])))
print("glb triangles (instanced)", glb_tris, "unique mesh triangles", glb_unique_tris, "vertices", glb_verts)
print("extensionsUsed", doc.get("extensionsUsed", []))

material_report = []
for mat in materials:
    pbr = mat.get("pbrMetallicRoughness", {})
    material_report.append({
        "name": mat.get("name"),
        "alphaMode": mat.get("alphaMode", "OPAQUE"),
        "doubleSided": bool(mat.get("doubleSided", False)),
        "hasBaseColorTexture": "baseColorTexture" in pbr,
        "hasEmissiveTexture": "emissiveTexture" in mat,
        "emissiveFactor": mat.get("emissiveFactor"),
        "metallicFactor": pbr.get("metallicFactor"),
        "roughnessFactor": pbr.get("roughnessFactor"),
        "extensions": sorted(mat.get("extensions", {}).keys()),
    })
print("alpha BLEND materials:", [m["name"] for m in material_report if m["alphaMode"] == "BLEND"])
print("doubleSided materials:", [m["name"] for m in material_report if m["doubleSided"]])

# --------------------------------------------------------------------------- animation readback
anim_report = {"clips": [], "key_counts_by_channel": {}, "paths": {}}
scale_series, translation_series = {}, {}
if animations:
    for anim in animations:
        channels = anim["channels"]
        key_counts = set()
        t_min, t_max, bad_dt, interp = float("inf"), float("-inf"), 0, set()
        path_counts = {}
        for ch in channels:
            sampler = anim["samplers"][ch["sampler"]]
            times = accessor_values(doc, blob, bin_off, sampler["input"])
            vals = accessor_values(doc, blob, bin_off, sampler["output"])
            key_counts.add(len(times))
            t_min, t_max = min(t_min, times[0]), max(t_max, times[-1])
            interp.add(sampler.get("interpolation", "LINEAR"))
            for k in range(len(times) - 1):
                if abs((times[k + 1] - times[k]) - 1.0 / FPS) > 2e-5:
                    bad_dt += 1
            if abs(times[0]) > 1e-7:
                bad_dt += 1
            name = node_names[ch["target"]["node"]]
            path = ch["target"]["path"]
            path_counts[path] = path_counts.get(path, 0) + 1
            if path == "scale":
                scale_series[name] = vals
            elif path == "translation":
                translation_series[name] = vals
        anim_report["paths"] = path_counts
        anim_report["clips"].append({
            "name": anim.get("name"), "channels": len(channels), "key_counts": sorted(key_counts),
            "t_start_s": round(t_min, 6), "t_end_s": round(t_max, 6), "duration_s": round(t_max - t_min, 6),
            "interpolation": sorted(interp), "irregular_intervals": bad_dt, "paths": path_counts,
        })
        anim_report["key_counts_by_channel"] = {k: len(v) for k, v in sorted(scale_series.items())}

print("clip", anim_report["clips"][0] if anim_report["clips"] else None)

# --------------------------------------------------------------------------- depth-safe layer checks
def scale_at(name, frame):
    series = scale_series.get(name)
    return None if series is None else float(series[frame - 1][0])


def trans_at(name, frame):
    series = translation_series.get(name)
    return None if series is None else tuple(float(v) for v in series[frame - 1])


def z_at(name, frame):
    t = trans_at(name, frame)
    return None if t is None else t[2]


def visible(scale):
    return scale is not None and scale > 0.5


ACTIVE_Z = {
    "plates": Z["plates"], "numerals_title": Z["numerals_title"], "fades": Z["fades"],
    "tally_amber_front": Z["tally_amber_front"], "tally_gold_front": Z["tally_gold_front"],
}
PARK_Z = Z["parked_hidden"]

checks = []
def expect(label, ok, detail=""):
    checks.append({"label": label, "ok": bool(ok), "detail": detail})


def layer_kind(name):
    if name.startswith("Screen_Plate_"):
        return "plates"
    if name.startswith("Screen_Num_") or name == "Screen_Title_Launch":
        return "numerals_title"
    if name.startswith("Screen_Fade_"):
        return "fades"
    if name == "Tally_Lens_Amber":
        return "tally_amber_front"
    if name == "Tally_Lens_Gold":
        return "tally_gold_front"
    raise KeyError(name)


def cue_visible(name, frame):
    """Ground truth visibility on the 30 fps cue sheet (frame 1..361)."""
    if name.startswith("Screen_Plate_"):
        index = int(name.rsplit("_", 1)[1])
        return (30 * index + 1) <= frame <= (30 * index + 30) or (frame == 361 and index == 0)
    if name.startswith("Screen_Num_"):
        number = int(name.rsplit("_", 1)[1])
        index = 10 - number
        start = seq.number_start(index)
        return (start <= frame <= start + 29) or (frame == 361 and index == 0)
    if name == "Screen_Title_Launch":
        return seq.TITLE_START <= frame <= seq.FADE_START - 1
    if name.startswith("Screen_Fade_"):
        return frame == int(name.rsplit("_", 1)[1])
    if name == "Tally_Lens_Amber":
        return frame <= seq.TITLE_START - 1 or frame == 361
    if name == "Tally_Lens_Gold":
        return seq.TITLE_START <= frame <= seq.TOTAL_FRAMES
    return False


# every animated node has both channels
expect("clip carries translation + scale for all 31 animated layers (62 channels, 361 keys each)",
       sorted(scale_series) == sorted(translation_series) and len(scale_series) == 31 and anim_report["paths"] == {"translation": 31, "scale": 31}
       and anim_report["clips"][0]["channels"] == 62 and anim_report["clips"][0]["key_counts"] == [361],
       f"channels {anim_report['paths']}, keys {anim_report['clips'][0]['key_counts']}")

# the stack itself: ordered front-to-back with generous separations
stack_order = ["body_shell_front", "liner_front", "plates", "numerals_title", "fades"]
stack_z = [Z[k] for k in stack_order]
consecutive_gaps = [round((stack_z[i + 1] - stack_z[i]) * 1000.0, 3) for i in range(len(stack_z) - 1)]
expect("depth stack is strictly ordered toward the viewer: shell < liner < plates < numerals < fades",
       all(b > a for a, b in zip(stack_z, stack_z[1:])),
       " < ".join(f"{k} {Z[k]:+.4f}" for k in stack_order) + " m")
expect("every neighbouring gap in the screen stack is 3.0 mm (well above the 2 mm depth guard)",
       min(consecutive_gaps) >= 2.999 and GAP_MM["shell_to_plate"] >= 1.5,
       f"gaps mm {consecutive_gaps}; shell->plate {GAP_MM['shell_to_plate']} mm; plate->fade {GAP_MM['plate_to_fade']} mm; parked {Z['parked_hidden']:+.4f} m ({GAP_MM['plate_to_parking']} mm behind plates)")

# per-layer gates, depths and parking across every key
gate_failures = []
park_failures = []
active_z_mismatch = 0
for name in sorted(scale_series):
    kind = layer_kind(name)
    target_z = ACTIVE_Z[kind]
    for frame in range(1, 362):
        want = cue_visible(name, frame)
        got_visible = visible(scale_at(name, frame))
        t = trans_at(name, frame)
        z = t[2]
        if got_visible != want:
            gate_failures.append((name, frame, want, scale_at(name, frame)))
            continue
        if want:
            if abs(z - target_z) > 2e-4 or abs(scale_at(name, frame) - 1.0) > 1e-6 and not name.startswith("Screen_Num_"):
                active_z_mismatch += 1
        else:
            if abs(z - PARK_Z) > 2e-4 or abs(scale_at(name, frame) - HIDDEN) > 2e-5:
                park_failures.append((name, frame, z, scale_at(name, frame)))
expect("all 31 layers follow the cue sheet on every frame 1-361 (translation + scale agree)", not gate_failures,
       f"{len(gate_failures)} mismatches" + (f" e.g. {gate_failures[:3]}" if gate_failures else ""))
expect("inactive layers are never left on a screen plane: every hidden key is parked at z=-0.0100 inside the shell with scale 0.0001", not park_failures,
       f"{len(park_failures)} failures" + (f" e.g. {park_failures[:3]}" if park_failures else ""))
expect("every active plate sits at z=+0.0360, numeral/title at +0.0390, fade at +0.0420, tally lenses at +0.0355/+0.0362", active_z_mismatch == 0,
       f"plate f13 z={z_at('Screen_Plate_00', 13):+.5f}, numeral f13 z={z_at('Screen_Num_10', 13):+.5f}, title f312 z={z_at('Screen_Title_Launch', 312):+.5f}, fade f356 z={z_at('Screen_Fade_356', 356):+.5f}, parked f1 plate01 z={z_at('Screen_Plate_01', 1):+.5f}")

# vertical / horizontal anchor of every animated node must stay put: screen layers at y=0, tally lenses at y=+0.362
monitor_rig_local_y_errors = []
for name in sorted(scale_series):
    want_y = pres.TALLY_Z if name.startswith("Tally_Lens_") else 0.0
    for frame in range(1, 362):
        t = trans_at(name, frame)
        if abs(t[0]) > 1e-6 or abs(t[1] - want_y) > 1e-5:
            monitor_rig_local_y_errors.append((name, frame, t[0], t[1]))
expect("animated layers stay anchored: screen quads at local x=0, y=0 and tally lenses at local x=0, y=+0.362 on every key", not monitor_rig_local_y_errors,
       f"{len(monitor_rig_local_y_errors)} off-anchor keys" + (f" e.g. {monitor_rig_local_y_errors[:2]}" if monitor_rig_local_y_errors else "") + f"; gold lens f301 local translation {tuple(round(v, 5) for v in trans_at('Tally_Lens_Gold', 301))}")

for index in range(12):
    name = f"Screen_Plate_{index:02d}"
    start = seq.FRAME_START + index * seq.NUMBER_FRAMES
    end = start + seq.NUMBER_FRAMES - 1
    ok = True
    for frame in range(1, 362):
        want = (start <= frame <= end) or (frame == 361 and index == 0)
        ok = ok and (visible(scale_at(name, frame)) == want) and (abs(z_at(name, frame) - (Z["plates"] if want else PARK_Z)) < 2e-4)
    expect(f"{name} visible at z=+{Z['plates']:.4f} for frames {start}-{end} (+loop key 361), parked otherwise", ok,
           f"f{start}: z={z_at(name, start):+.4f} s={scale_at(name, start):.4f}; f{min(361, end + 1)}: z={z_at(name, min(361, end + 1)):+.4f} s={scale_at(name, min(361, end + 1)):.4f}")

pop_reference = [seq.POP_SCALE_FROM - (seq.POP_SCALE_FROM - seq.POP_SCALE_TO) * math.sin(0.5 * math.pi * k / (seq.POP_FRAMES - 1)) for k in range(seq.POP_FRAMES)]
pop_report = []
for index in range(seq.COUNTDOWN_FIRST):
    text = seq.number_text(index)
    name = f"Screen_Num_{int(text):02d}"
    start = seq.number_start(index)
    end = start + seq.NUMBER_FRAMES - 1
    values = [scale_at(name, start + k) for k in range(seq.POP_FRAMES)]
    err = max(abs(a - b) for a, b in zip(values, pop_reference))
    gate_ok = (visible(scale_at(name, start)) and visible(scale_at(name, end))
               and (start == 1 or not visible(scale_at(name, start - 1)))
               and (end == 360 or not visible(scale_at(name, end + 1)))
               and abs(z_at(name, start) - Z["numerals_title"]) < 2e-4 and abs(z_at(name, end) - Z["numerals_title"]) < 2e-4
               and (start == 1 or abs(z_at(name, start - 1) - PARK_Z) < 2e-4))
    loop_ok = (visible(scale_at(name, 361)) and abs(scale_at(name, 361) - values[0]) < 1e-6 and abs(z_at(name, 361) - Z["numerals_title"]) < 2e-4) if index == 0 else (not visible(scale_at(name, 361)) and abs(z_at(name, 361) - PARK_Z) < 2e-4)
    pop_report.append({"text": text, "node": name, "start_frame": start, "z_gltf": Z["numerals_title"], "scales": [round(v, 6) for v in values], "error_vs_sine_ease_out": err})
    expect(f"{name} pops 1.30 -> 1.00 over frames {start}-{start + 5} at z=+{Z['numerals_title']:.4f} and holds 1.00 to frame {end}",
           err < 1e-5 and gate_ok and loop_ok and abs(scale_at(name, end) - 1.0) < 1e-6,
           f"scales {[round(v, 4) for v in values]}, max |Δ| vs analytic {err:.2e}, z {z_at(name, start):+.4f}")

title_gate = all((visible(scale_at("Screen_Title_Launch", f)) and abs(z_at("Screen_Title_Launch", f) - Z["numerals_title"]) < 2e-4) == (seq.TITLE_START <= f <= seq.FADE_START - 1)
                 and (seq.TITLE_START <= f <= seq.FADE_START - 1 or abs(z_at("Screen_Title_Launch", f) - PARK_Z) < 2e-4) for f in range(1, 362))
expect("Screen_Title_Launch visible at z=+0.0390 for frames 301-354, parked inside the shell for fade 355-360 and at the loop key",
       title_gate,
       f"f301 z={z_at('Screen_Title_Launch', 301):+.4f} s={scale_at('Screen_Title_Launch', 301):.3f}; f354 z={z_at('Screen_Title_Launch', 354):+.4f}; f355 z={z_at('Screen_Title_Launch', 355):+.4f} s={scale_at('Screen_Title_Launch', 355):.5f}; f360 z={z_at('Screen_Title_Launch', 360):+.4f}; f361 z={z_at('Screen_Title_Launch', 361):+.4f}")
for k in range(seq.FADE_FRAMES):
    frame = seq.FADE_START + k
    name = f"Screen_Fade_{frame}"
    gate = all(visible(scale_at(name, f)) == (f == frame) and abs(z_at(name, f) - (Z["fades"] if f == frame else PARK_Z)) < 2e-4 for f in range(1, 362))
    expect(f"{name} visible only on frame {frame} at z=+{Z['fades']:.4f} (in front of plates +{Z['plates']:.4f} and numerals +{Z['numerals_title']:.4f})", gate,
           f"f{frame}: z={z_at(name, frame):+.4f} s={scale_at(name, frame):.4f}; f{frame - 1}: z={z_at(name, frame - 1):+.4f} s={scale_at(name, frame - 1):.5f}")
amber_gate = all(visible(scale_at("Tally_Lens_Amber", f)) == (f <= seq.TITLE_START - 1 or f == 361) and abs(z_at("Tally_Lens_Amber", f) - (Z["tally_amber_front"] if f <= seq.TITLE_START - 1 or f == 361 else PARK_Z)) < 2e-4 for f in range(1, 362))
gold_gate = all(visible(scale_at("Tally_Lens_Gold", f)) == (seq.TITLE_START <= f <= seq.TOTAL_FRAMES) and abs(z_at("Tally_Lens_Gold", f) - (Z["tally_gold_front"] if seq.TITLE_START <= f <= seq.TOTAL_FRAMES else PARK_Z)) < 2e-4 for f in range(1, 362))
expect("Tally lamp amber at z=+0.0355 for frames 1-300, gold at z=+0.0362 for LAUNCH 301-360, amber again at loop key 361", amber_gate and gold_gate,
       f"amber f300 z={z_at('Tally_Lens_Amber', 300):+.4f} f301 z={z_at('Tally_Lens_Amber', 301):+.4f} f361 z={z_at('Tally_Lens_Amber', 361):+.4f}; gold f301 z={z_at('Tally_Lens_Gold', 301):+.4f} f360 z={z_at('Tally_Lens_Gold', 360):+.4f}")
loop_equal = all(abs(scale_at(name, 361) - scale_at(name, 1)) < 1e-6 and max(abs(a - b) for a, b in zip(trans_at(name, 361), trans_at(name, 1))) < 1e-6 for name in scale_series)
expect("loop key 361 reproduces key 1 on translation and scale for every animated layer (seamless 12.0 s clip)", loop_equal, f"{len(scale_series)} animated nodes compared")
interp_ok = anim_report["clips"][0]["interpolation"] == ["STEP"] and anim_report["clips"][0]["irregular_intervals"] == 0
expect("animation samplers use STEP interpolation at exact 1/30 s keys (cuts are never interpolated between frames)", interp_ok,
       f"interpolation {anim_report['clips'][0]['interpolation']}, t {anim_report['clips'][0]['t_start_s']:.4f}..{anim_report['clips'][0]['t_end_s']:.4f} s, irregular intervals {anim_report['clips'][0]['irregular_intervals']}")
single_sided = [m["name"] for m in material_report if m["doubleSided"]]
expect("all 40 materials are single-sided (doubleSided=false); parked layers cannot show from behind", not single_sided, f"doubleSided materials: {single_sided}")

for item in checks:
    print(("PASS " if item["ok"] else "FAIL ") + item["label"] + " — " + item["detail"])

# images embedded
image_report = []
for img in images:
    view = doc["bufferViews"][img["bufferView"]] if "bufferView" in img else None
    image_report.append({"name": img.get("name"), "mimeType": img.get("mimeType"), "bytes": view["byteLength"] if view else None})
texture_bytes = sum(i["bytes"] for i in image_report if i["bytes"])
print("images", len(image_report), "embedded texture bytes", texture_bytes, "types", sorted({i["mimeType"] for i in image_report}))

# sample table for the report (frame -> visible layers and their z)
sample_frames = [1, 8, 13, 30, 31, 100, 300, 301, 322, 354, 355, 356, 360, 361]
sample_states = {}
for frame in sample_frames:
    on = []
    for name in sorted(scale_series):
        if visible(scale_at(name, frame)):
            on.append({"node": name, "z_gltf": round(z_at(name, frame), 5), "scale": round(scale_at(name, frame), 6)})
    sample_states[str(frame)] = {"visible": on, "hidden_parked_count": 31 - len(on)}

report = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": os.path.getsize(out_path),
    "magic": magic, "version": version,
    "generator": doc.get("asset", {}).get("generator"),
    "node_count": len(nodes),
    "mesh_count": len(meshes),
    "mesh_node_count": len([n for n in nodes if "mesh" in n]),
    "primitive_count": sum(len(m["primitives"]) for m in meshes),
    "triangle_count": glb_tris,
    "unique_mesh_triangles": glb_unique_tris,
    "vertex_count": glb_verts,
    "blender_triangle_count": total_triangles,
    "material_count": len(materials),
    "double_sided_materials": [m["name"] for m in material_report if m["doubleSided"]],
    "image_count": len(images),
    "texture_count": len(textures),
    "texture_bytes": texture_bytes,
    "image_types": sorted({i["mimeType"] for i in image_report}),
    "images": image_report,
    "materials": material_report,
    "extensionsUsed": doc.get("extensionsUsed", []),
    "cameras": len(doc.get("cameras", [])),
    "skins": len(doc.get("skins", [])),
    "lights": "KHR_lights_punctual" in doc.get("extensionsUsed", []),
    "scene_roots": [node_names[i] for i in doc["scenes"][0]["nodes"]],
    "nodes": node_names,
    "animated_nodes": sorted(scale_series.keys()),
    "animations": anim_report,
    "depth_stack": {
        "space": "Monitor_Rig local, metres; glTF +Z points out of the screen toward the viewer (Blender front = -Y)",
        "gltf_z_m": Z,
        "separations_mm": GAP_MM,
        "hidden_parking": {"z_gltf": PARK_Z, "scale": HIDDEN, "depth_behind_shell_front_mm": round((Z["body_shell_front"] - PARK_Z) * 1000.0, 3),
                           "depth_behind_plate_plane_mm": round((Z["plates"] - PARK_Z) * 1000.0, 3)},
        "interpolation": "STEP",
        "active_z_by_kind": ACTIVE_Z,
        "min_neighbour_gap_mm": min(consecutive_gaps),
    },
    "sample_states": sample_states,
    "pop_curves": pop_report,
    "pop_reference": [round(v, 6) for v in pop_reference],
    "export_checks": checks,
    "export_checks_passed": sum(1 for c in checks if c["ok"]),
    "export_checks_total": len(checks),
    "blender_bounds_m": {"min": [round(v, 5) for v in mins], "max": [round(v, 5) for v in maxs], "size": [round(v, 5) for v in (maxs - mins)]},
}
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as handle:
    json.dump(report, handle, indent=2)
    handle.write("\n")
print(f"export checks {report['export_checks_passed']}/{report['export_checks_total']}")
if report["export_checks_passed"] != report["export_checks_total"]:
    sys.exit(1)
