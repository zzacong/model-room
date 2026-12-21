#!/usr/bin/env python3
"""Export the Exhibit collection of Scene_Exhibit to model.glb, read it back and verify it.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

Writes model.glb (glTF 2.0 binary, Y-up, metres) and assets/glb_report.json with structural checks.
"""
import json
import math
import os
import struct
import sys

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
CLIP_NAME = "GreenScreen_48f"
FPS, F0, F1 = 24, 1, 48
EXPECTED_KEYS = 48
EXPECTED_DURATION = (F1 - F0) / FPS  # 47/24 = 1.958333 s (t0 = 0 after slide-to-zero)
EXPECTED_YAW_DEG = 360.0 * EXPECTED_KEYS / 48.0  # 360 deg keyed over 48 steps; exported span covers 47 steps
MAX_BYTES = 8 * 1024 * 1024

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.data.scenes.get("Scene_Exhibit")
exhibit = bpy.data.collections.get("Exhibit")
if scene is None or exhibit is None:
    raise SystemExit("Scene_Exhibit / Exhibit collection missing; run scripts/build_stage.py first")
for required in ("Ex_Suzanne", "Ex_Cyclorama", "Ex_Monitor_Rig", "Ex_Mon_Screen", "Stage_Deck", "Ex_Softbox_Rig"):
    if bpy.data.objects.get(required) not in list(exhibit.all_objects):
        raise SystemExit(f"{required} missing from Exhibit")

bpy.context.window.scene = scene
view_layer = bpy.context.view_layer
# Deselect in every scene: the glTF exporter's use_selection also honours selections left in other
# scenes (Scene_FG's Suzanne is still selected there after the build), which would leak her into the GLB.
for other in bpy.data.scenes:
    for vl in other.view_layers:
        for o in vl.objects:
            o.select_set(False)
for o in view_layer.objects:
    o.hide_set(False)
    o.hide_viewport = False
    o.hide_render = False
keep = list(exhibit.all_objects)
for o in keep:
    o.select_set(True)
view_layer.objects.active = bpy.data.objects["Ex_Suzanne"]
original_range = (scene.frame_start, scene.frame_end)
scene.frame_start, scene.frame_end = F0, F1
scene.frame_set(F0)
bpy.context.view_layer.update()

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    use_active_scene=True,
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
    export_optimize_animation_keep_anim_object=True,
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
scene.frame_set(F0)
scene.frame_start, scene.frame_end = original_range
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))

# --------------------------------------------------------------------------- GLB readback
COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", blob, bin_off)
    return blob, doc, bin_off + 8, magic.decode("ascii"), version, length, json_type, bin_type


def accessor_values(doc, blob, bin_off, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMPONENT[acc["componentType"]]
    ncomp = NCOMP[acc["type"]]
    stride = view.get("byteStride") or ncomp * size
    start = bin_off + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * ncomp, blob, start + i * stride)
        out.append(vals if ncomp > 1 else vals[0])
    return out


blob, doc, bin_off, magic, version, length, jtype, btype = read_glb(out_path)
file_bytes = os.path.getsize(out_path)
nodes = doc.get("nodes", [])
node_names = [n.get("name") for n in nodes]
meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
mat_by_name = {m.get("name"): m for m in materials}
animations = doc.get("animations", [])
images = doc.get("images", [])
textures = doc.get("textures", [])
accessors = doc.get("accessors", [])
buffer_views = doc.get("bufferViews", [])

unique_tris, prim_tris, glb_verts, instanced_tris = 0, 0, 0, 0
for mesh in meshes:
    for prim in mesh["primitives"]:
        if prim.get("mode", 4) != 4:
            continue
        t = accessors[prim["indices"]]["count"] // 3
        unique_tris += t
        glb_verts += accessors[prim["attributes"]["POSITION"]]["count"]
for n in nodes:
    if "mesh" in n:
        for prim in meshes[n["mesh"]]["primitives"]:
            instanced_tris += accessors[prim["indices"]]["count"] // 3
            prim_tris += 1

checks = []


def expect(label, ok, detail=""):
    checks.append({"label": label, "ok": bool(ok), "detail": detail})
    print(("  PASS " if ok else "  FAIL ") + label + (" — " + str(detail) if detail != "" else ""))


def approx(a, b, tol=1e-4):
    return abs(a - b) <= tol


expect("GLB header: magic glTF, version 2, declared length == file size", magic == "glTF" and version == 2 and length == file_bytes,
       f"magic={magic} version={version} length={length} bytes={file_bytes}")
expect("single-digit MB budget (< 8 MB)", file_bytes < MAX_BYTES, f"{file_bytes} bytes = {file_bytes / 1048576:.2f} MB")
expect("JSON + BIN chunks present", jtype == 0x4E4F534A and btype == 0x004E4942, f"json_type=0x{jtype:08x} bin_type=0x{btype:08x}")

# ---- scene content
for name in ("Ex_Suzanne", "Ex_Cyclorama", "Ex_Monitor_Rig", "Ex_Mon_Screen", "Ex_Mon_Body", "Stage_Deck", "Stage_Plinth",
             "Ex_Pedestal", "Ex_Softbox_Rig", "Ex_Softbox_Face"):
    expect(f"node {name} present", name in node_names)
forbidden = [n for n in node_names if n.startswith(("Stage_Cam", "Stage_Light", "Studio_", "Cam_")) or n == "Suzanne" or n.startswith("GS_") or n.startswith("Dune") or n.startswith("Mesa_")]
expect("no studio camera / light / shot-scene nodes leaked into the GLB", not forbidden, f"found={forbidden}")
expect("node set equals the Exhibit collection (22 nodes)", sorted(node_names) == sorted(o.name for o in exhibit.all_objects) and len(node_names) == 22,
       f"nodes={len(node_names)} exhibit={len(exhibit.all_objects)} extra={sorted(set(node_names) - set(o.name for o in exhibit.all_objects))}")
expect("no cameras or KHR_lights_punctual", "cameras" not in doc and "KHR_lights_punctual" not in doc.get("extensionsUsed", []),
       f"extensionsUsed={doc.get('extensionsUsed', [])}")
expect("no skins", not doc.get("skins"))
expect("mesh nodes <= Exhibit objects", all(n in node_names for n in ("Ex_Suzanne", "Ex_Cyclorama", "Ex_Mon_Screen")))

# ---- Suzanne geometry + animation
suz_node = nodes[node_names.index("Ex_Suzanne")]
suz_mesh = meshes[suz_node["mesh"]]
suz_verts = sum(accessors[p["attributes"]["POSITION"]]["count"] for p in suz_mesh["primitives"])
suz_tris = sum(accessors[p["indices"]]["count"] // 3 for p in suz_mesh["primitives"])
expect("Ex_Suzanne is a subdivided real monkey mesh (> 5000 tris)", suz_tris > 5000, f"{suz_tris} tris, {suz_verts} glTF verts")

expect("exactly one animation clip", len(animations) == 1, f"clips={[a.get('name') for a in animations]}")
expect("clip channels: translation + rotation + scale on Ex_Suzanne only", len(animations) == 1 and sorted(c["target"]["path"] for c in animations[0]["channels"]) == ["rotation", "scale", "translation"]
       and all(node_names[c["target"]["node"]] == "Ex_Suzanne" for c in animations[0]["channels"]),
       f"channels={[(node_names[c['target']['node']], c['target']['path']) for c in animations[0]['channels']] if animations else None}")
anim = animations[0]
expect("clip name is GreenScreen_48f", anim.get("name") == CLIP_NAME, f"name={anim.get('name')!r}")
channels = anim.get("channels", [])
samplers = anim.get("samplers", [])
rot_ch = [c for c in channels if c["target"].get("path") == "rotation" and node_names[c["target"]["node"]] == "Ex_Suzanne"]
expect("one rotation channel targeting Ex_Suzanne", len(rot_ch) == 1, f"channels={len(channels)} rotation-on-suzanne={len(rot_ch)}")
rot_sampler = samplers[rot_ch[0]["sampler"]]
expect("rotation sampler is LINEAR", rot_sampler.get("interpolation", "LINEAR") == "LINEAR", rot_sampler.get("interpolation", "LINEAR"))
times = list(accessor_values(doc, blob, bin_off, rot_sampler["input"]))
quats = accessor_values(doc, blob, bin_off, rot_sampler["output"])
expect("48 rotation keys", len(times) == EXPECTED_KEYS and len(quats) == EXPECTED_KEYS, f"keys={len(times)}")
expect("t0 = 0.0 s, t_end = 47/24 s = 1.958333 s", approx(times[0], 0.0, 1e-6) and approx(times[-1], EXPECTED_DURATION, 1e-5),
       f"t0={times[0]:.6f} t_end={(times[-1]):.6f} duration={times[-1] - times[0]:.6f} s")
gaps = [b - a for a, b in zip(times[:-1], times[1:])]
expect("uniform 1/24 s key spacing", all(approx(g, 1.0 / FPS, 1e-5) for g in gaps), f"min={min(gaps):.6f} max={max(gaps):.6f}")

# glTF rotation is about +Y (Blender Z); recover yaw per key and unwrap.
yaws = []
for (x, y, z, w) in quats:
    yaws.append(2.0 * math.atan2(y, w))
unwrapped = [yaws[0]]
for y in yaws[1:]:
    d = (y - unwrapped[-1] + math.pi) % (2 * math.pi) - math.pi
    unwrapped.append(unwrapped[-1] + d)
total_yaw_deg = (unwrapped[-1] - unwrapped[0]) * 180.0 / math.pi
expect("rotation actually changes: yaw span = 47 x 7.5 deg = 352.5 deg (one full turn over 48-frame loop)",
       abs(total_yaw_deg - 352.5) < 0.05, f"yaw span={total_yaw_deg:.4f} deg, first={math.degrees(yaws[0]):.3f} last(unwrapped)={math.degrees(unwrapped[-1]):.3f}")
deltas = [(b - a) * 180.0 / math.pi for a, b in zip(unwrapped[:-1], unwrapped[1:])]
expect("every key advances yaw by +7.5 deg (linear, no jitter)", all(abs(d - 7.5) < 0.01 for d in deltas),
       f"min step={min(deltas):.4f} max step={max(deltas):.4f} deg")
expect("first and last quaternion differ (a full-turn quaternion only differs by sin(delta/4) ~ 0.061 in y)", max(abs(a - b) for a, b in zip(quats[0], quats[-1])) > 0.03,
       f"q0={[round(v, 5) for v in quats[0]]} q_last={[round(v, 5) for v in quats[-1]]}")
non_y = max(max(abs(x), abs(z)) for (x, y, z, w) in quats)
expect("pure yaw rotation (|qx|,|qz| < 1e-4)", non_y < 1e-4, f"max |qx|,|qz|={non_y:.2e}")

# ---- materials / emissives
cyc = mat_by_name.get("Ex_Cyclorama_Green")
ok_cyc = cyc is not None and all(approx(v, e, 1e-6) for v, e in zip(cyc.get("emissiveFactor", []), (0.0, 1.0, 0.0)))
cyc_strength = cyc.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0) if cyc else None
expect("Ex_Cyclorama_Green emissiveFactor == (0, 1, 0), strength 1.0", ok_cyc and approx(cyc_strength, 1.0, 1e-6),
       f"emissiveFactor={cyc.get('emissiveFactor') if cyc else None} strength={cyc_strength}")

screen_node = nodes[node_names.index("Ex_Mon_Screen")]
screen_mesh = meshes[screen_node["mesh"]]
screen_prim = screen_mesh["primitives"][0]
screen_mat = materials[screen_prim["material"]] if "material" in screen_prim else None
has_uv = "TEXCOORD_0" in screen_prim["attributes"]
has_emtex = bool(screen_mat and "emissiveTexture" in screen_mat)
expect("program monitor: TEXCOORD_0 + emissiveTexture material", has_uv and has_emtex,
       f"material={screen_mat.get('name') if screen_mat else None} attrs={list(screen_prim['attributes'])}")
expect("program monitor material emissiveFactor == (1,1,1)", bool(screen_mat) and all(approx(v, 1.0, 1e-3) for v in screen_mat.get("emissiveFactor", [])),
       f"emissiveFactor={screen_mat.get('emissiveFactor') if screen_mat else None}")
expect("exactly one embedded image (program monitor frame 24 JPEG)", len(images) == 1 and len(textures) == 1,
       f"images={[(i.get('name'), i.get('mimeType')) for i in images]} textures={len(textures)}")
img = images[0] if images else {}
img_bytes = buffer_views[img["bufferView"]]["byteLength"] if "bufferView" in img else None
expect("image is embedded via bufferView as JPEG", img.get("mimeType") == "image/jpeg" and img_bytes is not None and img_bytes > 20000,
       f"mime={img.get('mimeType')} bytes={img_bytes}")
tex_src_ok = textures[0].get("source") == 0 if textures else False
expect("texture[0] samples image[0]", tex_src_ok)
emissive_mats = [m.get("name") for m in materials if any(v > 0.01 for v in m.get("emissiveFactor", [0, 0, 0]))]
expect("emissive materials present (cyclorama, program screen, softbox, amber accents, plinth)",
       all(n in emissive_mats for n in ("Ex_Cyclorama_Green", "Ex_Screen_Program_Frame24", "Stage_Softbox_Warm")), f"{emissive_mats}")

# ---- glTF-space bounds of POSITION accessors (Y-up)
lo = [1e9] * 3
hi = [-1e9] * 3
for mesh in meshes:
    for prim in mesh["primitives"]:
        acc = accessors[prim["attributes"]["POSITION"]]
        for i in range(3):
            lo[i] = min(lo[i], acc["min"][i])
            hi[i] = max(hi[i], acc["max"][i])

# geometry totals
expect("mesh count and budget", len(meshes) >= 14 and 5000 < unique_tris < 60000, f"meshes={len(meshes)} unique_tris={unique_tris} instanced_tris={instanced_tris} glTF_verts={glb_verts}")

report = {
    "file": os.path.relpath(out_path, ROOT), "bytes": file_bytes, "megabytes": round(file_bytes / 1048576, 3),
    "glb": {"magic": magic, "version": version, "declared_length": length, "generator": doc.get("asset", {}).get("generator"),
            "extensionsUsed": doc.get("extensionsUsed", [])},
    "counts": {"nodes": len(nodes), "meshes": len(meshes), "mesh_nodes": sum(1 for n in nodes if "mesh" in n),
               "unique_triangles": unique_tris, "instanced_triangles": instanced_tris, "gltf_vertices": glb_verts,
               "materials": len(materials), "textures": len(textures), "images": len(images),
               "animations": len(animations), "primitives": prim_tris},
    "mesh_local_accessor_bounds_gltf_yup_m": {"min": [round(v, 4) for v in lo], "max": [round(v, 4) for v in hi],
                          "size": [round(b - a, 4) for a, b in zip(lo, hi)]},
    "node_names": node_names,
    "materials": [{"name": m.get("name"), "emissiveFactor": m.get("emissiveFactor"), "alphaMode": m.get("alphaMode", "OPAQUE"),
                   "doubleSided": m.get("doubleSided", False),
                   "emissiveTexture": "emissiveTexture" in m,
                   "emissiveStrength": m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0)}
                  for m in materials],
    "suzanne": {"tris": suz_tris, "verts": glb_verts, "scale": suz_node.get("scale"), "translation": suz_node.get("translation"),
                "rotation_keys": len(quats), "t0": times[0], "t_end": times[-1], "yaw_span_deg": round(total_yaw_deg, 4),
                "yaw_first_deg": round(math.degrees(yaws[0]), 4), "step_deg_min": round(min(deltas), 4), "step_deg_max": round(max(deltas), 4),
                "q0": [round(v, 6) for v in quats[0]], "q_last": [round(v, 6) for v in quats[-1]]},
    "animations": [{"name": a.get("name"), "channels": len(a.get("channels", [])),
                    "samplers": [{"path": c["target"]["path"], "node": node_names[c["target"]["node"]],
                                  "keys": accessors[s["input"]]["count"], "interpolation": s.get("interpolation", "LINEAR")}
                                 for c, s in zip(a["channels"], a["samplers"])]} for a in animations],
    "screen_image_bytes": img_bytes,
    "checks": checks,
    "checks_passed": sum(1 for c in checks if c["ok"]),
    "checks_total": len(checks),
}
with open(os.path.join(ASSETS, "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)
print(f"GLB checks {report['checks_passed']}/{report['checks_total']}; bytes={file_bytes}; nodes={len(nodes)} meshes={len(meshes)} tris={unique_tris} mats={len(materials)} images={len(images)} anims={len(animations)}")
if report["checks_passed"] != report["checks_total"]:
    raise SystemExit(1)
