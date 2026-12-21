"""Headless export of the WizardTower diorama to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Every mesh object under the `WizardTower` collection is exported with its live
Boolean modifiers evaluated (export_apply=True); the hidden `Cutters` and the
`Studio` collection (lights, cameras, stage, halo) never leave Blender. The orb
bob + spin action is merged into ONE sampled LINEAR clip named `Orb_Bob_48f`
over frames 1..49 (48 intervals = 2.0 s at 24 fps; frame 49 repeats frame 1).

The written GLB is read back from disk: counts, triangles, bounds, materials
and every animation channel / key are verified against the evaluated Blender
mesh and tower_spec; results go to assets/glb_report.json. Exits non-zero when
any GLB check fails.
"""
from __future__ import annotations

import json
import math
import os
import sys

import bpy

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
sys.dont_write_bytecode = True
import tower_spec as spec  # noqa: E402
import glb_io  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")
report_path = os.path.join(ROOT, "assets", "glb_report.json")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
diorama = bpy.data.collections.get(spec.COLL_TOWER)
if diorama is None:
    raise SystemExit("WizardTower collection is missing")
export_objects = sorted((o for o in diorama.all_objects if o.type == "MESH"), key=lambda o: o.name)
required = ["Shell_Tower", "Floor_Library_Slab", "Floor_Observatory_Slab", "Floor_Study_Slab",
            "Roof_Tiles", "Roof_Core", "Stair_Treads", "Orb_Crystal", "Obs_Telescope", "Lib_Bookcase_1"]
for name in required:
    if bpy.data.objects.get(name) not in export_objects:
        raise SystemExit(f"{name} is missing from WizardTower")

# ----------------------------------------------------------------------------- evaluated triangles at frame 1
scene.frame_set(spec.FRAME_START)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
blender_tris = 0
per_object = {}
for obj in export_objects:
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    tris = len(me.loop_triangles)
    blender_tris += tris
    per_object[obj.name] = tris
    ev.to_mesh_clear()

# ----------------------------------------------------------------------------- export
for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
for obj in export_objects:
    obj.hide_viewport = False
    obj.hide_set(False)
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects[spec.OBJ_ANCHOR] if hasattr(spec, "OBJ_ANCHOR") else export_objects[0]
scene.frame_set(spec.FRAME_START)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_anim_scene_split_object=False,
    export_nla_strips_merged_animation_name=spec.CLIP_NAME,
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
    export_extras=False,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_vertex_color="NONE",
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path), "blender_tris", blender_tris)

# ----------------------------------------------------------------------------- read back and verify
summary = glb_io.summarize(out_path)
problems = []
EXPECT = {
    "nodes": len(export_objects), "meshes": len(export_objects), "animations": 1, "cameras": 0,
    "textures": 0, "images": 0, "skins": 0,
}
for k, v in EXPECT.items():
    if summary["counts"][k] != v:
        problems.append(f"{k} {summary['counts'][k]} != {v}")
if summary["triangles"]["rendered"] != blender_tris:
    problems.append(f"GLB rendered triangles {summary['triangles']['rendered']} != evaluated {blender_tris}")
if summary["triangles"]["rendered"] >= spec.BUDGET_TRIS:
    problems.append(f"triangles {summary['triangles']['rendered']} >= budget {spec.BUDGET_TRIS}")
if summary["bytes"] >= spec.MAX_GLB_BYTES:
    problems.append(f"GLB too large: {summary['bytes']} bytes")
if summary["counts"]["images"] or summary["counts"]["textures"]:
    problems.append("GLB unexpectedly contains images/textures")
missing_nodes = sorted(set(per_object) - set(summary["node_names"]))
if missing_nodes:
    problems.append(f"GLB is missing nodes: {missing_nodes}")

# materials
for m in summary["materials"]:
    if m["alpha_mode"] != "OPAQUE":
        problems.append(f"material {m['name']} alphaMode {m['alpha_mode']} != OPAQUE")
emissive_glb = sorted(m["name"] for m in summary["materials"] if m["emissive_total"] > 0.0)
required_emissive = ["Emit_Orb_Core", "Emit_Orb_Violet", "Emit_Flame_Warm", "Emit_Flame_Blue",
                     "Emit_StarLantern", "Emit_Chart_Line", "Emit_Star_Gold", "Emit_Rune_Cyan",
                     "Emit_Crystal_Teal", "Emit_Lens_Cyan", "Emit_Grimoire_Rune", "Emit_Star_Tip", "Chart_Paper"]
missing_em = [n for n in required_emissive if n not in emissive_glb]
if missing_em:
    problems.append(f"emissive materials missing in GLB: {missing_em}")

# animation
anims = summary["animations"]
anim_rows = []
orb_translation_ok = False
orb_rotation_ok = False
if len(anims) != 1:
    problems.append(f"expected 1 animation, got {len(anims)}")
else:
    a = anims[0]
    if a["name"] != spec.CLIP_NAME:
        problems.append(f"clip name {a['name']} != {spec.CLIP_NAME}")
    if abs(a["duration"] - spec.LOOP_FRAMES / spec.FPS) > 1e-4:
        problems.append(f"clip duration {a['duration']} != {spec.LOOP_FRAMES / spec.FPS}")
    if abs(a["t0"]) > 1e-6:
        problems.append(f"clip starts at {a['t0']} s, not 0")
    targets = sorted({c["node"] for c in a["channels"]})
    if targets != [spec.ORB_NAME]:
        problems.append(f"animated targets {targets} != [{spec.ORB_NAME}]")
    for c in a["channels"]:
        row = {"node": c["node"], "path": c["path"], "keys": c["keys"], "interpolation": c["interpolation"],
               "t0": round(c["t0"], 6), "t1": round(c["t1"], 6), "first": [round(v, 6) for v in c["first"]],
               "last": [round(v, 6) for v in c["last"]], "first_last_delta": c["first_last_delta"]}
        if c["keys"] != spec.LOOP_FRAMES + 1:
            problems.append(f"{c['path']} keys {c['keys']} != {spec.LOOP_FRAMES + 1}")
        if c["interpolation"] != "LINEAR":
            problems.append(f"{c['path']} interpolation {c['interpolation']} != LINEAR")
        if abs(c["t0"]) > 1e-6 or abs(c["t1"] - spec.LOOP_FRAMES / spec.FPS) > 1e-5:
            problems.append(f"{c['path']} time range [{c['t0']}, {c['t1']}] wrong")
        if c["path"] == "translation":
            vals = c["values"]
            ys = [v[1] for v in vals]
            p2p = max(ys) - min(ys)
            row["y_min"] = round(min(ys), 6)
            row["y_max"] = round(max(ys), 6)
            row["y_peak_to_peak"] = round(p2p, 6)
            row["x_const"] = all(abs(v[0] - spec.ORB_X) < 1e-5 for v in vals)
            row["z_const"] = all(abs(v[2] - (-spec.ORB_Y)) < 1e-5 for v in vals)
            err = 0.0
            for k, v in enumerate(vals):
                ff = k % spec.LOOP_FRAMES
                exp_y = spec.ORB_Z0 + spec.ORB_BOB_AMPLITUDE * math.sin(2.0 * math.pi * ff / spec.LOOP_FRAMES)
                err = max(err, abs(v[1] - exp_y))
                err = max(err, abs(v[0] - spec.ORB_X), abs(v[2] + spec.ORB_Y))
            row["max_sine_error_m"] = err
            row["first_last_delta"] = max(abs(x - y) for x, y in zip(c["first"], c["last"]))
            if row["first_last_delta"] > 1e-6:
                problems.append(f"translation first/last delta {row['first_last_delta']} > 1e-6")
            if abs(p2p - spec.ORB_BOB_P2P) > 5e-4:
                problems.append(f"orb translation peak-to-peak {p2p} != {spec.ORB_BOB_P2P}")
            if not row["x_const"] or not row["z_const"]:
                problems.append("orb horizontal position drifts during bob")
            if err > 5e-4:
                problems.append(f"orb translation does not follow the 48-frame sine (err {err})")
            orb_translation_ok = (row["first_last_delta"] <= 1e-6 and abs(p2p - spec.ORB_BOB_P2P) <= 5e-4 and err <= 5e-4)
        if c["path"] == "rotation":
            # quaternion keys: first and last must be the same rotation (q or -q)
            dot = abs(sum(x * y for x, y in zip(c["first"], c["last"])))
            row["rotation_first_last_abs_dot"] = round(dot, 8)
            if dot < 1.0 - 1e-5:
                problems.append(f"rotation first/last not equal (|dot|={dot})")
            # every consecutive key should step 7.5 degrees about Z (smooth spin)
            ang = []
            for k in range(len(c["values"]) - 1):
                q0, q1 = c["values"][k], c["values"][k + 1]
                d = abs(sum(x * y for x, y in zip(q0, q1)))
                ang.append(math.degrees(2.0 * math.acos(max(-1.0, min(1.0, d)))))
            row["rotation_step_deg_min"] = round(min(ang), 4)
            row["rotation_step_deg_max"] = round(max(ang), 4)
            if max(abs(a_ - 360.0 / spec.LOOP_FRAMES) for a_ in ang) > 0.05:
                problems.append(f"rotation steps not uniform 7.5 deg: {row['rotation_step_deg_min']}..{row['rotation_step_deg_max']}")
            orb_rotation_ok = dot >= 1.0 - 1e-5 and max(abs(a_ - 360.0 / spec.LOOP_FRAMES) for a_ in ang) <= 0.05
        anim_rows.append(row)
    for path in ("translation", "rotation"):
        if not any(c["path"] == path for c in a["channels"]):
            problems.append(f"missing {path} channel on {spec.ORB_NAME}")

report = {
    "file": "model.glb", "bytes": summary["bytes"], "megabytes": round(summary["bytes"] / 1048576.0, 3),
    "blender_evaluated_triangles": blender_tris, "per_object_triangles": per_object,
    "counts": summary["counts"], "glb_triangles": summary["triangles"],
    "attributes": summary["attributes"], "bounds_gltf_yup_min": [round(v, 5) for v in summary["bounds_min"]],
    "bounds_gltf_yup_max": [round(v, 5) for v in summary["bounds_max"]],
    "gltf_extensions_used": summary["extensions_used"], "gltf_extensions_required": summary["extensions_required"],
    "scene_roots": summary["scene_roots"], "node_names": summary["node_names"],
    "materials_count": len(summary["materials"]), "emissive_materials": emissive_glb,
    "materials": [{k: (round(v, 5) if isinstance(v, float) else v) for k, v in m.items()} for m in summary["materials"]],
    "animation": {"name": anims[0]["name"] if anims else None, "channels": anim_rows,
                  "duration_s": round(anims[0]["duration"], 6) if anims else None,
                  "orb_translation_ok": orb_translation_ok, "orb_rotation_ok": orb_rotation_ok},
    "problems": problems, "all_passed": len(problems) == 0,
}
os.makedirs(os.path.dirname(report_path), exist_ok=True)
with open(report_path, "w") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")

print("GLB_COUNTS", summary["counts"])
print("GLB_TRIANGLES", summary["triangles"]["rendered"], "unique", summary["triangles"]["unique_mesh"],
      "budget", spec.BUDGET_TRIS)
print("GLB_BOUNDS_MIN", [round(v, 4) for v in summary["bounds_min"]], "MAX", [round(v, 4) for v in summary["bounds_max"]])
print("GLB_ANIMATION", [(r["node"], r["path"], r["keys"], r["interpolation"], r["first_last_delta"],
                         r.get("y_peak_to_peak")) for r in anim_rows])
print("GLB_EMISSIVE_MATERIALS", len(emissive_glb), emissive_glb)
for p in problems:
    print("  PROBLEM:", p)
print("GLB_ALL_PASSED", report["all_passed"])
if problems:
    raise SystemExit(1)
