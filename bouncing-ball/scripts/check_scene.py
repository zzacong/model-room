"""Read-only audit of bouncing-ball, measured from the saved scene and GLB.

Run:
  /Applications/Blender.app/Contents/MacOS/Blender -b scene.blend --python scripts/check_scene.py

The audit never saves scene.blend or model.glb.  It reads the six F-curves on
`Ball`, evaluates them independently (cubic Bezier from the saved handles and
the live depsgraph), detects contacts and apexes from the sampled bottom
trajectory, verifies the hand-built parabolic handles and sharp rebound V's,
checks that there is no physics or hidden motion, reads model.glb back and
compares its sampled animation to the scene, and checks the manifest, report
JSONs and gallery renders.  It writes assets/check_report.json and exits 0
only when every check passes.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import animation_spec as spec  # requested targets and authored schedule only

BLEND_PATH = os.path.join(ROOT, "scene.blend")
GLB_PATH = os.path.join(ROOT, "model.glb")
REPORT_PATH = os.path.join(ROOT, "assets", "animation_report.json")
GLB_REPORT_PATH = os.path.join(ROOT, "assets", "glb_report.json")
CHECK_REPORT_PATH = os.path.join(ROOT, "assets", "check_report.json")
MANIFEST_PATH = os.path.join(ROOT, "model.json")
README_PATH = os.path.join(ROOT, "README.md")

RADIUS = spec.RADIUS
DIAMETER = spec.DIAMETER
GROUND_Z = 0.0
X_START, X_END = spec.X_START, spec.X_END
FPS = spec.FPS
F0, F1 = spec.FRAME_START, spec.FRAME_END
NF = F1 - F0 + 1
TARGET_RATIO = spec.HEIGHT_RATIO
TARGET_HEIGHT0 = spec.INITIAL_HEIGHT
TARGET_APEX_FRAMES = list(spec.APEX_FRAMES)
TARGET_CONTACT_FRAMES = list(spec.CONTACT_FRAMES)
SQUASH_Z = spec.SQUASH_SCALE_Z
STRETCH_Z = spec.STRETCH_SCALE_Z
TOL_H = 1e-4          # metres for target heights
TOL_RATIO = 1e-3      # apex ratio target 0.600
TOL_VOL = 0.02        # requested product tolerance
TOL_CONTACT = 1e-6    # contact bottom should be ground within numerical noise
EXPECTED_INTERP = {
    ("location", 0): "LINEAR",
    ("location", 1): "LINEAR",
    ("location", 2): "BEZIER",
    ("scale", 0): "BEZIER",
    ("scale", 1): "BEZIER",
    ("scale", 2): "BEZIER",
}
LABELS = {
    ("location", 0): "location X",
    ("location", 1): "location Y",
    ("location", 2): "location Z",
    ("scale", 0): "scale X",
    ("scale", 1): "scale Y",
    ("scale", 2): "scale Z",
}
VIEWER_KEYS = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}

CHECKS = []
SECTION = {"name": "", "number": ""}


def section(name: str, number: str):
    SECTION["name"] = name
    SECTION["number"] = number
    print(f"\n== {number}. {name} ==")


def check(name: str, ok: bool, detail: str = ""):
    CHECKS.append({"section": SECTION["name"], "name": name, "pass": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return bool(ok)


def info(text: str):
    print(f"       {text}")


def r(v, n=6):
    return round(float(v), n)


# ----------------------------------------------------------------------------- curve maths
def bezier_value(p0, p1, p2, p3, u):
    mt = 1.0 - u
    return mt * mt * mt * p0 + 3 * mt * mt * u * p1 + 3 * mt * u * u * p2 + u * u * u * p3


def direct_fcurve_value(fc, x):
    """Evaluate directly from the saved keyframe co and handle coordinates."""
    pts = sorted(fc.keyframe_points, key=lambda kp: kp.co[0])
    if x <= pts[0].co[0]:
        return float(pts[0].co[1])
    if x >= pts[-1].co[0]:
        return float(pts[-1].co[1])
    for a, b in zip(pts, pts[1:]):
        x0, x1 = float(a.co[0]), float(b.co[0])
        if x0 <= x <= x1:
            u = (x - x0) / (x1 - x0)
            if a.interpolation == "LINEAR":
                return float(a.co[1]) + (float(b.co[1]) - float(a.co[1])) * u
            return bezier_value(float(a.co[1]), float(a.handle_right[1]), float(b.handle_left[1]), float(b.co[1]), u)
    return float(pts[-1].co[1])


# ----------------------------------------------------------------------------- file readers
def png_dims(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def webp_dims(path):
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        payload = data[pos + 8:pos + 8 + size]
        if fourcc == b"VP8X" and len(payload) >= 10:
            w = 1 + int.from_bytes(payload[4:7], "little")
            h = 1 + int.from_bytes(payload[7:10], "little")
            return w, h
        if fourcc == b"VP8L" and len(payload) >= 5 and payload[0] == 0x2F:
            bits = int.from_bytes(payload[1:5], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if fourcc == b"VP8 " and len(payload) >= 10:
            w = struct.unpack("<H", payload[6:8])[0] & 0x3FFF
            h = struct.unpack("<H", payload[8:10])[0] & 0x3FFF
            return w, h
        pos += 8 + size + (size & 1)
    return None


GLTF_COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
GLTF_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
    return {
        "blob": blob, "doc": doc, "magic": magic, "version": version, "length": length,
        "json_type": json_type, "bin_start": 20 + json_len + 8, "bin_len": bin_len, "bin_type": bin_type,
    }


def accessor_values(glb, index):
    doc = glb["doc"]
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    fmt, size = GLTF_COMPONENTS[acc["componentType"]]
    ncomp = GLTF_NCOMP[acc["type"]]
    stride = view.get("byteStride", size * ncomp)
    base = glb["bin_start"] + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * ncomp, glb["blob"], base + i * stride)
        out.append(vals[0] if ncomp == 1 else vals)
    return out


# =============================================================================
def main():
    if not bpy.data.filepath or os.path.abspath(bpy.data.filepath) != os.path.abspath(BLEND_PATH):
        bpy.ops.wm.open_mainfile(filepath=BLEND_PATH)
    scene = bpy.context.scene
    ball = bpy.data.objects.get("Ball")

    measured = {
        "scene": {},
        "fcurves": [],
        "interpolation": {},
        "apexes": [],
        "contacts": [],
        "segments": [],
        "scale": {},
        "motion": {},
        "geometry": {},
        "physics": {},
        "glb": {},
        "files": {},
        "report_consistency": {},
    }

    # ------------------------------------------------------------------ 1. scene basics
    section("Scene, timing and export set", "1")
    fps = scene.render.fps / scene.render.fps_base
    check("frames 1–120 at 24 fps", scene.frame_start == F0 and scene.frame_end == F1 and abs(fps - FPS) < 1e-9,
          f"frame_start={scene.frame_start}, frame_end={scene.frame_end}, fps={fps:g}, frame_count={scene.frame_end - scene.frame_start + 1}")
    check("120 frames", NF == 120 and (scene.frame_end - scene.frame_start + 1) == 120, f"{NF} sampled frames, last sample at {(NF - 1) / FPS:.6f} s")
    check("units are metres with unit scale", scene.unit_settings.system == "METRIC" and abs(scene.unit_settings.scale_length - 1.0) < 1e-9,
          f"system={scene.unit_settings.system}, scale_length={scene.unit_settings.scale_length}")
    check("Ball present as an editable mesh at the origin", ball is not None and ball.type == "MESH" and ball.parent is None,
          f"Ball type={getattr(ball, 'type', None)}")
    if ball is None:
        finish(measured)
        return

    export_collection = bpy.data.collections.get("BouncingBall_Export")
    export_names = sorted(o.name for o in export_collection.all_objects) if export_collection else []
    expected_export = ["Ball", "Stage_Gauge", "Stage_Inlay", "Stage_Track"]
    check("export collection holds Ball, track, inlays and gauge", export_names == expected_export, f"{export_names}")
    check("render engine CYCLES, default frame 1200x1500 saved still camera Cam_Hero",
          scene.render.engine == "CYCLES" and scene.render.resolution_x == 1200 and scene.render.resolution_y == 1500 and scene.camera and scene.camera.name == "Cam_Hero",
          f"engine={scene.render.engine}, res={scene.render.resolution_x}x{scene.render.resolution_y}, camera={getattr(scene.camera, 'name', None)}")
    measured["scene"] = {"fps": fps, "frame_start": scene.frame_start, "frame_end": scene.frame_end, "frame_count": NF, "duration_s": (NF - 1) / fps, "export_objects": export_names}

    track = bpy.data.objects.get("Stage_Track")
    track_top = None
    if track is not None:
        track_top = max((track.matrix_world @ v.co).z for v in track.data.vertices)
        track_min = min((track.matrix_world @ v.co).z for v in track.data.vertices)
        check("ground plane z = 0.0 is the flat top of Stage_Track", abs(track_top - GROUND_Z) < 1e-6, f"Stage_Track top z={track_top:.9f} m, bottom z={track_min:.6f} m")
    else:
        check("Stage_Track exists", False, "missing")

    # ------------------------------------------------------------------ 2. ball geometry
    section("Ball mesh: 0.30 m diameter, origin on centre, no simulation modifiers", "2")
    mesh = ball.data
    coords = [v.co.copy() for v in mesh.vertices]
    local_min = [min(c[i] for c in coords) for i in range(3)]
    local_max = [max(c[i] for c in coords) for i in range(3)]
    radial_max = max(c.length for c in coords)
    dims = [local_max[i] - local_min[i] for i in range(3)]
    mesh.calc_loop_triangles()
    measured["geometry"] = {
        "local_min_m": [r(v, 6) for v in local_min],
        "local_max_m": [r(v, 6) for v in local_max],
        "dimensions_m": [r(v, 6) for v in dims],
        "max_vertex_radius_m": r(radial_max, 6),
        "vertices": len(mesh.vertices),
        "triangles": len(mesh.loop_triangles),
        "materials": [m.name for m in mesh.materials],
        "object_origin_local": [r(v, 6) for v in ball.matrix_world.translation],  # overwritten with geometry-only info later
    }
    check("ball bounds are a 0.300 m cube about the origin", all(abs(dims[i] - DIAMETER) < 5e-4 for i in range(3)) and all(abs(local_min[i] + RADIUS) < 5e-4 and abs(local_max[i] - RADIUS) < 5e-4 for i in range(3)),
          f"local bounds [{local_min[0]:.5f}, {local_min[1]:.5f}, {local_min[2]:.5f}] … [{local_max[0]:.5f}, {local_max[1]:.5f}, {local_max[2]:.5f}] m")
    check("outer radius 0.150 m incl. belt and raised seams", abs(radial_max - RADIUS) < 5e-4, f"max vertex radius={radial_max:.6f} m; mean mesh materials={[m.name for m in mesh.materials]}")
    # Closed manifold shells: every edge used by exactly two faces.
    edge_use = {}
    for poly in mesh.polygons:
        vs = list(poly.vertices)
        for a, b in zip(vs, vs[1:] + vs[:1]):
            key = (a, b) if a < b else (b, a)
            edge_use[key] = edge_use.get(key, 0) + 1
    open_edges = sum(1 for c in edge_use.values() if c != 2)
    check("ball mesh is closed and manifold (all components watertight)", open_edges == 0, f"{len(edge_use)} edges, {open_edges} non-2-face edges, {len(mesh.loop_triangles)} triangles, {len(mesh.vertices)} vertices")
    check("three material slots on the ball (vermilion body, ivory belt, brass seams)", [m.name for m in mesh.materials] == ["Ball_Vermilion", "Ball_Ivory", "Ball_Brass"],
          f"{[m.name for m in mesh.materials]}")

    # ------------------------------------------------------------------ 3. F-curves
    section("Hand-authored F-curves and interpolation types", "3")
    ad = ball.animation_data
    action = ad.action if ad else None
    slot = ad.action_slot if ad else None
    fcurve_list = []
    if action is not None and slot is not None and len(action.layers) >= 1 and len(action.layers[0].strips) >= 1:
        cb = action.layers[0].strips[0].channelbag(slot)
        fcurve_list = list(cb.fcurves) if cb else []
    fc_map = {}
    interp_summary = {}
    fcurve_rows = []
    for fc in fcurve_list:
        key = (fc.data_path, fc.array_index)
        fc_map[key] = fc
        interps = sorted({kp.interpolation for kp in fc.keyframe_points})
        interp_summary[LABELS.get(key, f"{fc.data_path}[{fc.array_index}]")] = interps
        kp_infos = []
        for kp in fc.keyframe_points:
            kp_infos.append({
                "frame": r(kp.co[0], 6), "value": r(kp.co[1], 9), "interpolation": kp.interpolation,
                "handle_left_type": kp.handle_left_type, "handle_right_type": kp.handle_right_type,
                "handle_left": [r(kp.handle_left[0], 6), r(kp.handle_left[1], 9)],
                "handle_right": [r(kp.handle_right[0], 6), r(kp.handle_right[1], 9)],
            })
        fcurve_rows.append({
            "data_path": fc.data_path, "array_index": fc.array_index,
            "label": LABELS.get(key, f"{fc.data_path}[{fc.array_index}]"), "interpolation": interps,
            "key_count": len(fc.keyframe_points), "extrapolation": fc.extrapolation,
            "modifiers": len(fc.modifiers), "keys": kp_infos,
        })
    measured["fcurves"] = fcurve_rows
    measured["interpolation"] = interp_summary
    check("action is named BouncingBall_120f and drives Ball only", action is not None and action.name == "BouncingBall_120f" and len(bpy.data.actions) == 1,
          f"action={getattr(action, 'name', None)}, actions_in_file={len(bpy.data.actions)}")
    check("exactly six F-curves on Ball (location X/Y/Z, scale X/Y/Z) and no extras", len(fcurve_list) == 6 and set(fc_map) == set(EXPECTED_INTERP),
          f"{len(fcurve_list)} curves: {sorted(LABELS.get(k, str(k)) for k in fc_map)}")
    by_label = dict(interp_summary)
    check("location X interpolation is LINEAR", by_label.get("location X") == ["LINEAR"], f"{by_label.get('location X')} (2 keys)")
    check("location Y interpolation is LINEAR", by_label.get("location Y") == ["LINEAR"], f"{by_label.get('location Y')} (2 keys)")
    check("location Z interpolation is BEZIER", by_label.get("location Z") == ["BEZIER"], f"{by_label.get('location Z')} ({len(fc_map.get(('location', 2)).keyframe_points) if ('location', 2) in fc_map else 0} keys)")
    check("scale X interpolation is BEZIER", by_label.get("scale X") == ["BEZIER"], f"{by_label.get('scale X')} ({len(fc_map.get(('scale', 0)).keyframe_points) if ('scale', 0) in fc_map else 0} keys)")
    check("scale Y interpolation is BEZIER", by_label.get("scale Y") == ["BEZIER"], f"{by_label.get('scale Y')} ({len(fc_map.get(('scale', 1)).keyframe_points) if ('scale', 1) in fc_map else 0} keys)")
    check("scale Z interpolation is BEZIER", by_label.get("scale Z") == ["BEZIER"], f"{by_label.get('scale Z')} ({len(fc_map.get(('scale', 2)).keyframe_points) if ('scale', 2) in fc_map else 0} keys)")
    if len(fc_map) != 6:
        finish(measured)
        return

    z_fc = fc_map[("location", 2)]
    x_fc = fc_map[("location", 0)]
    y_fc = fc_map[("location", 1)]
    sx_fc = fc_map[("scale", 0)]
    sy_fc = fc_map[("scale", 1)]
    sz_fc = fc_map[("scale", 2)]
    for key, fc in fc_map.items():
        check(f"{LABELS[key]} has no F-curve modifiers", len(fc.modifiers) == 0, f"modifiers={len(fc.modifiers)}, extrapolation={fc.extrapolation}")

    # Direct cubic-from-handles evaluator and F-curve evaluator agreement.
    max_eval_diff, max_direct_diff = 0.0, 0.0
    for key, fc in fc_map.items():
        for i in range(F0 * 4, F1 * 4 + 1):
            x = i / 4.0
            a = float(fc.evaluate(x))
            b = direct_fcurve_value(fc, x)
            max_direct_diff = max(max_direct_diff, abs(a - b))
    check("saved F-curve evaluation agrees with direct cubic/handle reconstruction", max_direct_diff < 1e-5, f"max difference over quarter-frames = {max_direct_diff:.3e}")

    # ------------------------------------------------------------------ 4. evaluating the saved curves
    def fc_value(key, frame):
        return float(fc_map[key].evaluate(frame))

    def pose_at(frame):
        return {
            "x": fc_value(("location", 0), frame),
            "y": fc_value(("location", 1), frame),
            "z": fc_value(("location", 2), frame),
            "sx": fc_value(("scale", 0), frame),
            "sy": fc_value(("scale", 1), frame),
            "sz": fc_value(("scale", 2), frame),
        }

    def bottom_of(pose):
        return pose["z"] - RADIUS * pose["sz"]

    def product_of(pose):
        return pose["sx"] * pose["sy"] * pose["sz"]

    poses_int = {f: pose_at(f) for f in range(F0, F1 + 1)}
    bottoms_int = {f: bottom_of(poses_int[f]) for f in range(F0, F1 + 1)}

    section("Ground contacts and rebound apexes detected from the sampled bottom trajectory", "4")
    contacts = []
    for f in range(F0 + 1, F1 + 1):
        if bottoms_int[f] <= 1e-4 and bottoms_int[f - 1] > 1e-4:
            contacts.append(f)
    # A rebound contact is followed by a rising flight; the final landing is followed by the grounded settle.
    rebound_contacts = [f for f in contacts if f < F1 and bottoms_int[f + 1] > 1e-2]
    landing_contacts = [f for f in contacts if f not in rebound_contacts]
    info(f"contact frames detected: {contacts}; rebound contacts: {rebound_contacts}; final landing: {landing_contacts}")
    check("exactly five rebound ground contacts C1..C5", len(rebound_contacts) == 5, f"{rebound_contacts}")
    check("one final landing C6 starts the grounded settle", len(landing_contacts) == 1 and abs(bottoms_int.get(landing_contacts[0], 1.0)) < TOL_CONTACT,
          f"{landing_contacts}; bottom after landing stays at 0 for {sum(1 for f in range(landing_contacts[0] if landing_contacts else F1, F1 + 1) if abs(bottoms_int.get(f, 1.0)) < TOL_CONTACT)} sampled frames")
    check("all detected contact frames match the authored schedule", contacts == TARGET_CONTACT_FRAMES, f"measured {contacts}, authored {TARGET_CONTACT_FRAMES}")

    apexes = []
    a0 = {"label": "A0", "kind": "release", "frame": F0, "height": bottoms_int[F0], "x": poses_int[F0]["x"]}
    apexes.append(a0)
    for i in range(1, len(contacts)):
        a, b = contacts[i - 1], contacts[i]
        candidates = [(bottoms_int[f], f) for f in range(a, b + 1)]
        hbest, fbest = max(candidates, key=lambda t: t[0])
        unique = hbest > bottoms_int.get(fbest - 1, -1) and hbest > bottoms_int.get(fbest + 1, -1)
        apexes.append({"label": f"A{i}", "kind": "bounce_apex", "frame": fbest, "height": hbest, "x": poses_int[fbest]["x"], "unique_integer_max": unique, "flight": [a, b]})
    check("exactly five rebound apexes A1..A5 after release A0", len(apexes) == 6 and all(a["kind"] == "bounce_apex" for a in apexes[1:]),
          f"frames {[a['frame'] for a in apexes]}")
    check("every detected apex is the strict integer maximum of its flight", all(a.get("unique_integer_max", True) for a in apexes[1:]),
          "; ".join(f"{a['label']} f{a['frame']}" for a in apexes[1:]))

    apex_rows = []
    prev = None
    for i, a in enumerate(apexes):
        f = a["frame"]
        p = poses_at = poses_int[f]
        target = TARGET_HEIGHT0 * (TARGET_RATIO ** i)
        ratio = None if prev is None else a["height"] / prev
        row = {
            "label": a["label"], "kind": a["kind"], "frame": f, "time_s": r((f - F0) / FPS, 6),
            "x_m": r(p["x"], 6), "height_m": r(a["height"], 8), "target_height_m": r(target, 8),
            "height_error_m": r(a["height"] - target, 9), "ratio_to_previous": None if ratio is None else r(ratio, 8),
            "target_ratio": None if prev is None else TARGET_RATIO,
            "origin_z_m": r(p["z"], 8), "scale_x": r(p["sx"], 8), "scale_y": r(p["sy"], 8), "scale_z": r(p["sz"], 8),
            "volume_product": r(product_of(p), 8),
        }
        apex_rows.append(row)
        prev = a["height"]
    measured["apexes"] = apex_rows
    check("initial release height is 3.000 m above ground (bottom elevation)", abs(apexes[0]["height"] - TARGET_HEIGHT0) < TOL_H and abs(poses_int[F0]["z"] - (TARGET_HEIGHT0 + RADIUS)) < TOL_H,
          f"frame 1: bottom={apexes[0]['height']:.6f} m, origin z={poses_int[F0]['z']:.6f} m, scale_z={poses_int[F0]['sz']:.6f}")
    check("bounce apex frames match the authored schedule", [a["frame"] for a in apexes] == TARGET_APEX_FRAMES, f"measured {[a['frame'] for a in apexes]}, authored {TARGET_APEX_FRAMES}")
    for i in range(1, 6):
        err = apexes[i]["height"] - TARGET_HEIGHT0 * (TARGET_RATIO ** i)
        check(f"{apexes[i]['label']} at frame {apexes[i]['frame']} reaches {TARGET_HEIGHT0 * (TARGET_RATIO ** i):.5f} m", abs(err) < TOL_H,
              f"measured bottom={apexes[i]['height']:.8f} m, error={err:+.2e} m")
        check(f"{apexes[i]['label']}/{apexes[i-1]['label']} height ratio = 0.60", abs(apex_rows[i]["ratio_to_previous"] - TARGET_RATIO) < TOL_RATIO,
              f"measured ratio={apex_rows[i]['ratio_to_previous']:.8f} (target 0.600 ± {TOL_RATIO})")
    # Apex stretch and volume.
    check("apexes A1..A5 carry 20% stretch (scale_z = 1.20) with matching width reduction",
          all(abs(row["scale_z"] - STRETCH_Z) < 1e-3 and abs(row["scale_x"] - 1.0 / math.sqrt(STRETCH_Z)) < 1e-3 and abs(row["scale_y"] - 1.0 / math.sqrt(STRETCH_Z)) < 1e-3 for row in apex_rows[1:]),
          "; ".join(f"{row['label']} sZ={row['scale_z']:.3f} sX={row['scale_x']:.4f}" for row in apex_rows[1:]))

    contact_rows = []
    for idx, f in enumerate(contacts):
        p = poses_int[f]
        bottom = bottoms_int[f]
        product = product_of(p)
        is_rebound = f in rebound_contacts
        kp = None
        for cand in z_fc.keyframe_points:
            if abs(cand.co[0] - f) < 1e-6:
                kp = cand
                break
        if kp is not None:
            slope_in = (float(kp.co[1]) - float(kp.handle_left[1])) / (float(kp.co[0]) - float(kp.handle_left[0]))
            slope_out = (float(kp.handle_right[1]) - float(kp.co[1])) / (float(kp.handle_right[0]) - float(kp.co[0]))
            hl, hr = [r(kp.handle_left[0], 6), r(kp.handle_left[1], 8)], [r(kp.handle_right[0], 6), r(kp.handle_right[1], 8)]
            htypes = [kp.handle_left_type, kp.handle_right_type]
        else:
            slope_in = slope_out = float("nan")
            hl = hr = None
            htypes = [None, None]
        row = {
            "label": f"C{idx + 1}", "kind": "rebound_contact" if is_rebound else "final_landing", "frame": f,
            "time_s": r((f - F0) / FPS, 6), "x_m": r(p["x"], 6), "height_m": r(bottom, 8),
            "target_height_m": 0.0, "height_error_m": r(bottom, 9), "origin_z_m": r(p["z"], 8),
            "scale_x": r(p["sx"], 8), "scale_y": r(p["sy"], 8), "scale_z": r(p["sz"], 8),
            "volume_product": r(product, 8), "volume_error": r(product - 1.0, 9),
            "squash_percent": r((1.0 - p["sz"]) * 100.0, 4),
            "horizontal_diameter_m": r(2.0 * RADIUS * p["sx"], 6),
            "z_handle_left": hl, "z_handle_right": hr, "z_handle_types": htypes,
            "z_slope_in_m_per_frame": r(slope_in, 8) if not math.isnan(slope_in) else None,
            "z_slope_out_m_per_frame": r(slope_out, 8) if not math.isnan(slope_out) else None,
            "sharp_rebound_v": bool(is_rebound and slope_in < 0.0 and slope_out > 0.0),
            "settles_flat": bool((not is_rebound) and slope_in < 0.0 and abs(slope_out) < 1e-9),
        }
        contact_rows.append(row)
    measured["contacts"] = contact_rows

    info("APEX TABLE (bottom-elevation convention)")
    info("  label  frame   time_s      x_m      height_m   ratio_prev  origin_z  sZ")
    for row in apex_rows:
        info(f"  {row['label']:<5}  {row['frame']:>4}   {row['time_s']:>7.4f}  {row['x_m']:>8.4f}  {row['height_m']:>9.6f}   {str(row['ratio_to_previous']):>8}  {row['origin_z_m']:>7.4f}  {row['scale_z']:.3f}")
    info("CONTACT TABLE (bottom elevation = 0)")
    info("  label  frame   time_s      x_m      origin_z  sX       sY       sZ     product  slope_in  slope_out")
    for row in contact_rows:
        info(f"  {row['label']:<5}  {row['frame']:>4}   {row['time_s']:>7.4f}  {row['x_m']:>8.4f}  {row['origin_z_m']:>7.4f}  {row['scale_x']:.6f} {row['scale_y']:.6f} {row['scale_z']:.3f}  {row['volume_product']:.7f}  {row['z_slope_in_m_per_frame']:>8.4f}  {row['z_slope_out_m_per_frame']:>8.4f}")

    for row, idx in zip(contact_rows, range(len(contact_rows))):
        f = row["frame"]
        check(f"contact {row['label']} at frame {f} touches the ground", abs(row["height_m"]) < TOL_CONTACT, f"bottom={row['height_m']:+.3e} m, origin z={row['origin_z_m']:.6f} m, x={row['x_m']:+.4f} m")
        check(f"contact {row['label']} has 20% squash: scale_z=0.80, scale_x=scale_y=1/sqrt(0.8)", abs(row["scale_z"] - SQUASH_Z) < 1e-3 and abs(row["scale_x"] - 1.0 / math.sqrt(SQUASH_Z)) < 1e-3 and abs(row["scale_y"] - 1.0 / math.sqrt(SQUASH_Z)) < 1e-3,
              f"s=({row['scale_x']:.7f}, {row['scale_y']:.7f}, {row['scale_z']:.7f}); squash={row['squash_percent']:.3f}%")
        check(f"contact {row['label']} volume product = {product_of(poses_int[f]):.6f} within 1.0 ± 0.02", abs(product_of(poses_int[f]) - 1.0) <= TOL_VOL, f"product={product_of(poses_int[f]):.9f}, error={product_of(poses_int[f]) - 1.0:+.2e}")
    check("all six contact-frame volume products are 1.000 to within 0.001", all(abs(row["volume_product"] - 1.0) < 1e-3 for row in contact_rows),
          "; ".join(f"{row['label']}={row['volume_product']:.7f}" for row in contact_rows))
    check("all five rebound contacts are sharp free-handle V's (incoming slope < 0 < outgoing slope)",
          all(row["sharp_rebound_v"] for row in contact_rows if row["kind"] == "rebound_contact"),
          "; ".join(f"{row['label']}: {row['z_slope_in_m_per_frame']:+.4f} → {row['z_slope_out_m_per_frame']:+.4f} m/frame" for row in contact_rows))
    check("final landing C6 keeps a sharp incoming tangent and then settles at zero slope", contact_rows[-1]["settles_flat"],
          f"C6 incoming {contact_rows[-1]['z_slope_in_m_per_frame']:+.4f} m/frame → outgoing {contact_rows[-1]['z_slope_out_m_per_frame']:+.4f} m/frame")
    check("contact Z handles are FREE (not AUTO, AUTO_CLAMPED or VECTOR)",
          all(row["z_handle_types"] == ["FREE", "FREE"] for row in contact_rows), f"handle types at contacts: {[row['z_handle_types'] for row in contact_rows]}")

    # ------------------------------------------------------------------ 5. Z Bezier parabola and handles
    section("Z-location Bezier handles: exact parabolas, flat apex tangents, sharp contacts", "5")
    kps = sorted(z_fc.keyframe_points, key=lambda kp: kp.co[0])
    non_free_z = [(r(kp.co[0], 3), kp.handle_left_type, kp.handle_right_type) for kp in kps if kp.handle_left_type not in {"FREE", "ALIGNED"} or kp.handle_right_type not in {"FREE", "ALIGNED"}]
    check("every Z-location key uses free/aligned Bezier handles, never auto", len(non_free_z) == 0, f"{len(kps)} keys, all BEZIER; types={sorted({t for kp in kps for t in (kp.handle_left_type, kp.handle_right_type)})}")
    # Handle X at thirds for every segment.
    max_handle_x_err = 0.0
    for a, b in zip(kps, kps[1:]):
        d = float(b.co[0] - a.co[0])
        max_handle_x_err = max(max_handle_x_err, abs((float(a.handle_right[0]) - float(a.co[0])) - d / 3.0), abs((float(b.co[0]) - float(b.handle_left[0])) - d / 3.0))
    check("every Z Bezier handle sits at ±1/3 of its segment duration", max_handle_x_err < 1e-4, f"max handle-X error={max_handle_x_err:.2e} frame")
    # Segment-by-segment quadratic exactness over all keys.
    max_quad_err = 0.0
    quad_segments = 0
    for a, b in zip(kps, kps[1:]):
        f0, f1 = float(a.co[0]), float(b.co[0])
        z0, z1 = float(a.co[1]), float(b.co[1])
        d = f1 - f0
        if abs(f0 - 111.0) < 1e-6 and abs(f1 - 120.0) < 1e-6:
            continue  # flat rest hold
        if abs(f1 - 111.0) < 1e-6:
            # settle: z must equal 0.15 * scale_z on the same keys
            for j in range(21):
                x = f0 + (f1 - f0) * j / 20.0
                err = abs(float(z_fc.evaluate(x)) - RADIUS * float(sz_fc.evaluate(x)))
                max_quad_err = max(max_quad_err, err)
            quad_segments += 1
            continue
        # Which end is the vertex (flat tangent)?  Compare handle Y with key Y.
        flat_right = abs(float(a.handle_right[1]) - z0) < 1e-5
        flat_left = abs(float(b.handle_left[1]) - z1) < 1e-5
        for j in range(41):
            u = j / 40.0
            x = f0 + d * u
            if flat_right and not flat_left:      # falling from an apex
                expected = z0 - (z0 - z1) * u * u
            elif flat_left and not flat_right:    # rising to an apex
                expected = z0 + (z1 - z0) * (2 * u - u * u)
            else:
                break
            err = abs(float(z_fc.evaluate(x)) - expected)
            max_quad_err = max(max_quad_err, err)
        quad_segments += 1
    check("Z-location F-curve reproduces each parabolic leg and the zero-penetration settle exactly", max_quad_err < 5e-5 and quad_segments >= 11,
          f"{quad_segments} legs sampled 40× each; max |z − analytic|={max_quad_err:.2e} m")
    # Flat apex handles.
    apex_flat_ok = True
    apex_handle_details = []
    for a in apexes[1:]:
        kp = next((k for k in kps if abs(k.co[0] - a["frame"]) < 1e-6), None)
        if kp is None:
            apex_flat_ok = False
            apex_handle_details.append(f"{a['label']} missing")
            continue
        flat = abs(float(kp.handle_left[1]) - float(kp.co[1])) < 1e-5 and abs(float(kp.handle_right[1]) - float(kp.co[1])) < 1e-5
        apex_flat_ok &= flat
        apex_handle_details.append(f"{a['label']} f{int(kp.co[0])} handles=({kp.handle_left[1]:.5f}, {kp.co[1]:.5f}, {kp.handle_right[1]:.5f})")
    kp0 = next(k for k in kps if abs(k.co[0] - F0) < 1e-6)
    apex_flat_ok &= abs(float(kp0.handle_right[1]) - float(kp0.co[1])) < 1e-5
    check("release and every rebound apex have horizontal right/left handles (zero vertical velocity at the top)", apex_flat_ok, "; ".join(apex_handle_details))
    check("release apex A0 also has a flat outgoing tangent", abs(float(kp0.handle_right[1]) - float(kp0.co[1])) < 1e-5, f"A0 right handle=({float(kp0.handle_right[0]):.3f}, {float(kp0.handle_right[1]):.6f})")

    measured["segments"] = [dict(seg) for seg in spec.SEGMENTS]
    info("motion legs: " + "; ".join(f"{seg['name']} {seg['from']}→{seg['to']} ({seg['frames']}f)" for seg in spec.SEGMENTS))

    # ------------------------------------------------------------------ 6. X travel and constant Y
    section("Linear X travel of 4.000 m and constant Y", "6")
    x1, x120 = poses_int[F0]["x"], poses_int[F1]["x"]
    travel = x120 - x1
    max_x_lin_err, max_y = 0.0, 0.0
    for i in range(F0 * 8, F1 * 8 + 1):
        f = i / 8.0
        expected = X_START + (X_END - X_START) * (f - F0) / (F1 - F0)
        max_x_lin_err = max(max_x_lin_err, abs(fc_value(("location", 0), f) - expected))
        max_y = max(max_y, abs(fc_value(("location", 1), f)))
    check("X runs from -2.000 m at frame 1 to +2.000 m at frame 120", abs(x1 - X_START) < 1e-6 and abs(x120 - X_END) < 1e-6, f"x(1)={x1:.6f}, x(120)={x120:.6f}")
    check("total horizontal travel is 4.000 m", abs(travel - 4.0) < 1e-6, f"travel={travel:.6f} m")
    check("X motion is exactly linear at constant speed (LINEAR keys, no easing)", max_x_lin_err < 1e-5,
          f"max deviation over 1/8-frame samples={max_x_lin_err:.2e} m; speed={4.0 / (NF - 1) * FPS:.6f} m/s ({4.0 / (NF - 1):.6f} m/frame)")
    check("Y stays at 0 for the full 120 frames (constant-keyframer Y channel)", max_y < 1e-6, f"max |y|={max_y:.2e} m; interpolation={by_label.get('location Y')}")
    measured["motion"].update({
        "x": {"interpolation": by_label.get("location X"), "key_count": len(x_fc.keyframe_points), "start_m": r(x1, 6), "end_m": r(x120, 6), "total_travel_m": r(travel, 6), "max_linearity_error_m": r(max_x_lin_err, 12), "speed_m_per_s": r(abs(travel) / ((F1 - F0) / FPS), 6)},
        "y": {"interpolation": by_label.get("location Y"), "key_count": len(y_fc.keyframe_points), "max_abs_m": r(max_y, 12)},
    })

    # ------------------------------------------------------------------ 7. scale, volume and non-penetration
    section("Squash/stretch, volume preservation and ground clearance", "7")
    contact_products = [product_of(poses_int[f]) for f in contacts]
    products_int = [(f, product_of(poses_int[f])) for f in range(F0, F1 + 1)]
    lo_int = min(products_int, key=lambda t: t[1])
    hi_int = max(products_int, key=lambda t: t[1])
    steps = 8
    sub_positions = [(i / steps, product_of(pose_at(i / steps))) for i in range(F0 * steps, F1 * steps + 1)]
    lo_sub = min(sub_positions, key=lambda t: t[1])
    hi_sub = max(sub_positions, key=lambda t: t[1])
    bottom_samples = [(i / steps, bottom_of(pose_at(i / steps))) for i in range(F0 * steps, F1 * steps + 1)]
    lo_bottom = min(bottom_samples, key=lambda t: t[1])
    sz_samples = [(i / steps, pose_at(i / steps)["sz"]) for i in range(F0 * steps, F1 * steps + 1)]
    lo_sz = min(sz_samples, key=lambda t: t[1])
    hi_sz = max(sz_samples, key=lambda t: t[1])
    check("volume product at each of the six contacts = 1.000000 (1.0 ± 0.02 requested)", all(abs(p - 1.0) < 1e-3 for p in contact_products),
          "; ".join(f"C{i + 1}={p:.7f}" for i, p in enumerate(contact_products)))
    check("volume product stays within 1.0 ± 0.02 on every sampled integer frame", 0.98 <= lo_int[1] and hi_int[1] <= 1.02,
          f"min={lo_int[1]:.6f} at f{lo_int[0]}, max={hi_int[1]:.6f} at f{hi_int[0]} (deviation ≤ {max(abs(lo_int[1] - 1), abs(hi_int[1] - 1)) * 100:.2f}%)")
    check("volume product stays within 1.0 ± 0.02 on eighth-frame sub-samples", 0.98 <= lo_sub[1] and hi_sub[1] <= 1.02,
          f"min={lo_sub[1]:.6f} at f{lo_sub[0]:.3f}, max={hi_sub[1]:.6f} at f{hi_sub[0]:.3f}")
    check("squash peaks at 20% on contacts and stretch peaks at 20% on apexes", abs(lo_sz[1] - SQUASH_Z) < 1e-3 and abs(hi_sz[1] - STRETCH_Z) < 1e-3,
          f"scale_z range sampled 1/8-frame: {lo_sz[1]:.6f} at f{lo_sz[0]:.3f} … {hi_sz[1]:.6f} at f{hi_sz[0]:.3f}")
    check("bottom never penetrates the z = 0 ground on any sampled frame", lo_bottom[1] >= -1e-5,
          f"lowest sampled bottom={lo_bottom[1]:+.3e} m at f{lo_bottom[0]:.3f}; integer-frame minimum={min(bottoms_int.values()):+.3e} m")
    bottom_int_nonneg = all(bottoms_int[f] >= -1e-5 for f in range(F0, F1 + 1))
    check("bottom ≥ 0 on all 120 integer frames (rest frames sit exactly at 0)", bottom_int_nonneg,
          f"min integer bottom={min(bottoms_int.values()):+.3e} m; final frame bottom={bottoms_int[F1]:+.3e} m")
    check("ball rests on the ground after C6 until frame 120", abs(bottoms_int[F1]) < TOL_CONTACT and all(abs(bottoms_int[f]) < TOL_CONTACT for f in range(contacts[-1], F1 + 1)),
          f"bottom=0 for frames {contacts[-1]}–{F1}; scale_z rises from {poses_int[contacts[-1]]['sz']:.3f} at C6 to {poses_int[F1]['sz']:.3f} at frame 120")
    measured["scale"] = {
        "contact_products": {row["label"]: row["volume_product"] for row in contact_rows},
        "contact_product_target": 1.0, "contact_product_tolerance": TOL_VOL,
        "squash_scale_z_contacts": r(SQUASH_Z, 6), "squash_percent_contacts": r((1.0 - SQUASH_Z) * 100.0, 4),
        "stretch_scale_z_apexes": r(STRETCH_Z, 6), "stretch_percent_apexes": r((STRETCH_Z - 1.0) * 100.0, 4),
        "integer_frames_product_min": {"frame": lo_int[0], "value": r(lo_int[1], 8)}, "integer_frames_product_max": {"frame": hi_int[0], "value": r(hi_int[1], 8)},
        "eighth_frames_product_min": {"frame": r(lo_sub[0], 3), "value": r(lo_sub[1], 8)}, "eighth_frames_product_max": {"frame": r(hi_sub[0], 3), "value": r(hi_sub[1], 8)},
        "samples_per_frame_for_clearance": steps,
        "lowest_bottom_eighth_frames": {"frame": r(lo_bottom[0], 3), "value_m": r(lo_bottom[1], 10)},
        "lowest_bottom_integer_frames": {"frame": min(bottoms_int, key=bottoms_int.get), "value_m": r(min(bottoms_int.values()), 10)},
        "scale_z_min_sample": {"frame": r(lo_sz[0], 3), "value": r(lo_sz[1], 8)}, "scale_z_max_sample": {"frame": r(hi_sz[0], 3), "value": r(hi_sz[1], 8)},
        "interpolation": {"scale X": by_label.get("scale X"), "scale Y": by_label.get("scale Y"), "scale Z": by_label.get("scale Z")},
    }
    measured["motion"]["bottom_height_integer_min_m"] = r(min(bottoms_int.values()), 10)
    measured["motion"]["bottom_height_eighth_min_m"] = r(lo_bottom[1], 10)

    # ------------------------------------------------------------------ 8. no physics / no non-keyframe motion
    section("No physics, no drivers, no hidden motion (hand-authored keys only)", "8")
    rigid_objects = [o.name for o in bpy.data.objects if getattr(o, "rigid_body", None) is not None]
    rigid_constraints = [c.name for c in bpy.data.rigidbody_constraints] if hasattr(bpy.data, "rigidbody_constraints") else []
    particle_objs = [o.name for o in bpy.data.objects if o.particle_systems and len(o.particle_systems) > 0]
    physics_modifiers = []
    for o in bpy.data.objects:
        for mod in o.modifiers:
            if mod.type in {"CLOTH", "SOFT_BODY", "FLUID", "COLLISION", "DYNAMIC_PAINT", "PARTICLE_SYSTEM", "MESH_CACHE", "SURFACE", "EXPLODE", "WARP"}:
                physics_modifiers.append(f"{o.name}:{mod.name}:{mod.type}")
    drivers = []
    for coll in (bpy.data.objects, bpy.data.materials, bpy.data.worlds, bpy.data.cameras, bpy.data.lights, bpy.data.meshes):
        for id_block in coll:
            ad_ = getattr(id_block, "animation_data", None)
            if ad_ is not None and ad_.drivers:
                drivers.extend(f"{id_block.name}:{d.data_path}" for d in ad_.drivers)
    non_ball_anim = [o.name for o in bpy.data.objects if o is not ball and o.animation_data is not None and (o.animation_data.action is not None or o.animation_data.nla_tracks)]
    nla_tracks = list(ball.animation_data.nla_tracks) if ball.animation_data else []
    constraints = list(ball.constraints)
    shape_keys = ball.data.shape_keys
    physics_ok = (scene.rigidbody_world is None and len(rigid_objects) == 0 and len(rigid_constraints) == 0 and len(particle_objs) == 0 and len(physics_modifiers) == 0)
    check("no rigid-body world, rigid bodies or rigid-body constraints", scene.rigidbody_world is None and len(rigid_objects) == 0 and len(rigid_constraints) == 0,
          f"rigidbody_world={scene.rigidbody_world}, rigid bodies={len(rigid_objects)}, rigidbody constraints={len(rigid_constraints)}")
    check("no particles, cloth, soft-body, fluid, collision or cache modifiers", len(particle_objs) == 0 and len(physics_modifiers) == 0, f"particles={len(particle_objs)}, physics modifiers={len(physics_modifiers)}")
    check("no drivers anywhere; no F-curve modifiers; no NLA strips; single action", len(drivers) == 0 and all(len(fc.modifiers) == 0 for fc in fcurve_list) and len(nla_tracks) == 0 and len(bpy.data.actions) == 1,
          f"drivers={len(drivers)}, NLA tracks on Ball={len(nla_tracks)}, actions={len(bpy.data.actions)}")
    check("Ball has no constraints, modifiers, parent, shape keys or non-zero deltas", len(constraints) == 0 and len(ball.modifiers) == 0 and ball.parent is None and shape_keys is None
          and ball.delta_location.length < 1e-9 and abs(ball.delta_scale.x - 1) + abs(ball.delta_scale.y - 1) + abs(ball.delta_scale.z - 1) < 1e-9,
          f"constraints={len(constraints)}, modifiers={len(ball.modifiers)}, parent={ball.parent}, shape_keys={shape_keys is not None}")
    check("no other object carries an action or NLA animation", len(non_ball_anim) == 0, f"animated non-ball objects={non_ball_anim}")
    # Live depsgraph motion must equal the six F-curves at integer and half frames.
    compare_frames = [F0, 7.5, F0 + 18, 33, 46.5, 47, 58, 77, 91, 102, 107, 109.5, 111, F1 - 0.5, F1]
    max_loc_diff, max_scale_diff, max_rot_off = 0.0, 0.0, 0.0
    for t in compare_frames:
        whole = int(math.floor(t + 1e-9))
        scene.frame_set(whole, subframe=float(t - whole))
        bpy.context.view_layer.update()
        mw = ball.matrix_world.copy()
        loc, quat, scl = mw.decompose()
        v = Vector((loc.x, loc.y, loc.z))
        expected = Vector((fc_value(("location", 0), t), fc_value(("location", 1), t), fc_value(("location", 2), t)))
        max_loc_diff = max(max_loc_diff, (v - expected).length)
        max_scale_diff = max(max_scale_diff, abs(scl.x - fc_value(("scale", 0), t)), abs(scl.y - fc_value(("scale", 1), t)), abs(scl.z - fc_value(("scale", 2), t)))
        max_rot_off = max(max_rot_off, abs(quat.w - 1.0), abs(quat.x), abs(quat.y), abs(quat.z))
    scene.frame_set(F0)
    check("live depsgraph transforms equal the six F-curves at integer and half frames", max_loc_diff < 1e-5 and max_scale_diff < 1e-5 and max_rot_off < 1e-5,
          f"{len(compare_frames)} samples: max loc Δ={max_loc_diff:.2e} m, max scale Δ={max_scale_diff:.2e}, rotation stays identity (max Δ={max_rot_off:.2e})")
    measured["physics"] = {
        "rigidbody_world": scene.rigidbody_world is not None, "rigid_bodies": len(rigid_objects), "rigidbody_constraints": len(rigid_constraints),
        "particles": len(particle_objs), "physics_modifiers": len(physics_modifiers), "drivers": len(drivers), "actions": len(bpy.data.actions),
        "nla_tracks_on_ball": len(nla_tracks), "fcurve_modifiers": sum(len(fc.modifiers) for fc in fcurve_list),
        "depsgraph_vs_fcurves": {"samples": len(compare_frames), "max_location_diff_m": r(max_loc_diff, 12), "max_scale_diff": r(max_scale_diff, 12), "max_rotation_off_identity": r(max_rot_off, 12)},
    }

    # ------------------------------------------------------------------ 9. GLB readback
    section("model.glb readback: geometry, materials and sampled 120-frame clip", "9")
    glb_ok = os.path.isfile(GLB_PATH)
    check("model.glb exists", glb_ok, f"{os.path.getsize(GLB_PATH) if glb_ok else 0} bytes" if glb_ok else "missing")
    glb_summary = {}
    if glb_ok:
        glb = read_glb(GLB_PATH)
        doc = glb["doc"]
        blob = glb["blob"]
        check("binary glTF 2.0 header and BIN chunk are valid", glb["magic"] == b"glTF" and glb["version"] == 2 and glb["length"] == len(blob) and glb["json_type"] == 0x4E4F534A and glb["bin_type"] == 0x004E4942,
              f"{glb['magic'].decode()} v{glb['version']}, declared {glb['length']} bytes, actual {len(blob)} bytes, BIN {glb['bin_len']} bytes")
        size_mb = len(blob) / (1024 * 1024)
        check("GLB is single-digit MB", len(blob) < 9.95 * 1024 * 1024, f"{len(blob)} bytes = {size_mb:.3f} MiB")
        nodes = doc.get("nodes", [])
        node_names = [n.get("name") for n in nodes]
        roots = [node_names[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
        check("scene has the four export root nodes (Ball, Stage_Track, Stage_Inlay, Stage_Gauge)", sorted(roots) == sorted(expected_export), f"roots={roots}")
        mesh_rows = []
        triangles = vertices = primitives = 0
        for m in doc.get("meshes", []):
            mt = mv = 0
            mats = []
            for prim in m["primitives"]:
                primitives += 1
                mt += doc["accessors"][prim["indices"]]["count"] // 3
                mv += doc["accessors"][prim["attributes"]["POSITION"]]["count"]
                mats.append(doc["materials"][prim["material"]].get("name") if "material" in prim else None)
            triangles += mt
            vertices += mv
            mesh_rows.append({"name": m.get("name"), "primitives": len(m["primitives"]), "triangles": mt, "vertices": mv, "materials": mats})
        check("GLB contains the ball and stage geometry only (4 meshes, 7 primitives)", len(doc.get("meshes", [])) == 4 and primitives == 7,
              f"meshes={len(doc.get('meshes', []))}, primitives={primitives}, triangles={triangles}, vertices={vertices}")
        check("GLB carries six PBR materials and no images/textures (fully procedural colour)", len(doc.get("materials", [])) == 6 and len(doc.get("images", [])) == 0 and len(doc.get("textures", [])) == 0,
              f"materials={[m.get('name') for m in doc.get('materials', [])]}, images={len(doc.get('images', []))}, textures={len(doc.get('textures', []))}")
        check("no lights, cameras or skins in the GLB", len(doc.get("cameras", [])) == 0 and len(doc.get("skins", [])) == 0 and "KHR_lights_punctual" not in doc.get("extensions", {}),
              f"cameras={len(doc.get('cameras', []))}, skins={len(doc.get('skins', []))}, extensionsUsed={doc.get('extensionsUsed', [])}")
        anims = doc.get("animations", [])
        check("exactly one animation clip named BouncingBall_120f", len(anims) == 1 and anims[0].get("name") == "BouncingBall_120f", f"{[a.get('name') for a in anims]}")
        if len(anims) == 1:
            anim = anims[0]
            target_rows = []
            channel_paths = {}
            sampling_ok = True
            times_sets = []
            key_counts = []
            ball_t, ball_s = None, None
            rot_minmax = [1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0]  # xmin,xmax,... per component (fourth w expected ~1)
            rot_vals = None
            for ch in anim["channels"]:
                smp = anim["samplers"][ch["sampler"]]
                tgt = ch["target"]
                node_name = node_names[tgt["node"]]
                path = tgt["path"]
                channel_paths[path] = channel_paths.get(path, 0) + 1
                times = accessor_values(glb, smp["input"])
                vals = accessor_values(glb, smp["output"])
                times_sets.append(times)
                key_counts.append(len(times))
                target_rows.append({"node": node_name, "path": path, "keys": len(times), "interpolation": smp.get("interpolation", "LINEAR")})
                if node_name != "Ball" or smp.get("interpolation", "LINEAR") != "LINEAR" or len(times) != 120 or len(vals) != 120:
                    sampling_ok = False
                if node_name == "Ball" and path == "translation":
                    ball_t = vals
                if node_name == "Ball" and path == "scale":
                    ball_s = vals
                if node_name == "Ball" and path == "rotation":
                    rot_vals = vals
            check("one sampled clip on Ball: translation, rotation (constant identity) and scale, 120 LINEAR keys each",
                  channel_paths == {"translation": 1, "rotation": 1, "scale": 1} and key_counts == [120, 120, 120] and sampling_ok,
                  f"channels={channel_paths}, keys={key_counts}, interpolation={sorted({row['interpolation'] for row in target_rows})}")
            if rot_vals:
                rot_identity = all(max(abs(q[0]), abs(q[1]), abs(q[2]), abs(q[3] - 1.0)) < 1e-5 for q in rot_vals)
                check("GLB rotation channel is constant identity (no un-authored rotation)", rot_identity, f"{len(rot_vals)} identity quaternion keys")
            if times_sets:
                times = times_sets[0]
                t0, t1 = times[0], times[-1]
                duration = t1 - t0
                uniform = max(abs((times[i] - times[0]) - i / FPS) for i in range(len(times)))
                check("clip times: t=0 … 119/24 s, duration 4.958333 s at 24 fps", abs(t0) < 1e-6 and abs(t1 - (NF - 1) / FPS) < 1e-5 and uniform < 1e-5,
                      f"t0={t0:.6f} s, t1={t1:.6f} s, duration={duration:.6f} s, max step error={uniform:.2e} s")
            else:
                duration = 0.0
            check("GLB translation and scale channels are present for Ball", ball_t is not None and ball_s is not None, f"translation keys={len(ball_t) if ball_t else 0}, scale keys={len(ball_s) if ball_s else 0}")
            if ball_t is not None and ball_s is not None:
                # Compare every GLB key against the Blender F-curves.
                max_pos_diff, max_scale_diff_glb = 0.0, 0.0
                glb_frames = []
                for i in range(120):
                    frame = F0 + i
                    p = pose_at(frame)
                    tx, up, depth = ball_t[i]
                    sx_g, sy_g, sz_g = ball_s[i]
                    max_pos_diff = max(max_pos_diff, abs(tx - p["x"]), abs(up - p["z"]), abs(depth + p["y"]))
                    max_scale_diff_glb = max(max_scale_diff_glb, abs(sx_g - p["sx"]), abs(sy_g - p["sz"]), abs(sz_g - p["sy"]))
                    bottom = up - RADIUS * sy_g
                    glb_frames.append({"frame": frame, "x": tx, "up": up, "depth": depth, "sx": sx_g, "sy": sy_g, "sz": sz_g, "bottom": bottom, "product": sx_g * sy_g * sz_g})
                check("every GLB key matches the Blender F-curve evaluation (position and scale)", max_pos_diff < 2e-4 and max_scale_diff_glb < 2e-4,
                      f"max position Δ={max_pos_diff:.2e} m, max scale Δ={max_scale_diff_glb:.2e} (float32 glTF vs float64 curves)")
                g_contacts = []
                for i in range(1, 120):
                    if glb_frames[i]["bottom"] <= 1e-4 and glb_frames[i - 1]["bottom"] > 1e-3:
                        g_contacts.append(glb_frames[i])
                g_apexes = [{"label": "A0", "frame": F0, "height_m": glb_frames[0]["bottom"], "x_m": glb_frames[0]["x"]}]
                for ci in range(1, len(g_contacts)):
                    seg = glb_frames[g_contacts[ci - 1]["frame"] - F0:g_contacts[ci]["frame"] - F0 + 1]
                    best = max(seg, key=lambda rr: rr["bottom"])
                    g_apexes.append({"label": f"A{ci}", "frame": best["frame"], "height_m": best["bottom"], "x_m": best["x"], "ratio_to_previous": best["bottom"] / g_apexes[-1]["height_m"]})
                glb_apex_ok = len(g_apexes) == 6 and all(a["frame"] == row["frame"] and abs(a["height_m"] - row["height_m"]) < 5e-4 for a, row in zip(g_apexes, apex_rows))
                check("GLB sampled apex frames and bottom heights match the saved scene within 0.5 mm", glb_apex_ok,
                      "; ".join(f"{a['label']} f{a['frame']} {a['height_m']:.6f} m" for a in g_apexes))
                if len(g_apexes) == 6:
                    check("GLB apex ratios are 0.60 ± 0.001", all(abs(a["ratio_to_previous"] - TARGET_RATIO) < 1e-3 for a in g_apexes[1:]),
                          "; ".join(f"{a['label']}={a['ratio_to_previous']:.7f}" for a in g_apexes[1:]))
                glb_contact_ok = len(g_contacts) == 6 and all(c["frame"] == row["frame"] and abs(c["bottom"]) < 1e-4 for c, row in zip(g_contacts, contact_rows))
                check("GLB ground contacts land on frames 19, 47, 69, 85, 97, 107 with bottom = 0 ± 0.1 mm", glb_contact_ok,
                      "; ".join(f"f{c['frame']} bottom={c['bottom']:+.2e}" for c in g_contacts))
                if g_contacts:
                    check("GLB squash at contacts matches: scale up/vertical = 0.80, horizontal = 1.118034, volume product 1.000000",
                          all(abs(c["sy"] - SQUASH_Z) < 1e-4 and abs(c["sx"] - 1 / math.sqrt(SQUASH_Z)) < 1e-4 and abs(c["sz"] - 1 / math.sqrt(SQUASH_Z)) < 1e-4 and abs(c["product"] - 1.0) < 1e-4 for c in g_contacts),
                          "; ".join(f"f{c['frame']} sY={c['sy']:.5f} sX={c['sx']:.5f} product={c['product']:.6f}" for c in g_contacts))
                check("GLB X travel is exactly 4.000 m from -2.000 m to +2.000 m", abs(glb_frames[0]["x"] - X_START) < 1e-4 and abs(glb_frames[-1]["x"] - X_END) < 1e-4,
                      f"x_first={glb_frames[0]['x']:.5f} m, x_last={glb_frames[-1]['x']:.5f} m, travel={glb_frames[-1]['x'] - glb_frames[0]['x']:.5f} m")
                check("GLB starts at 3.000 m, ends resting on the ground, and preserves non-penetration",
                      abs(glb_frames[0]["bottom"] - 3.0) < 1e-4 and abs(glb_frames[-1]["bottom"]) < 1e-4 and min(fr["bottom"] for fr in glb_frames) >= -1e-4,
                      f"first bottom={glb_frames[0]['bottom']:.6f} m, last bottom={glb_frames[-1]['bottom']:+.2e} m, min={min(fr['bottom'] for fr in glb_frames):+.2e} m")
                glb_summary = {
                    "bytes": len(blob), "megabytes": r(size_mb, 3), "nodes": len(nodes), "node_names": node_names, "scene_roots": roots,
                    "meshes": len(doc.get("meshes", [])), "mesh_rows": mesh_rows, "primitives": primitives, "triangles": triangles, "vertices_exported": vertices,
                    "materials": [m.get("name") for m in doc.get("materials", [])], "images": len(doc.get("images", [])), "textures": len(doc.get("textures", [])),
                    "extensions_used": doc.get("extensionsUsed", []), "cameras": len(doc.get("cameras", [])), "skins": len(doc.get("skins", [])), "lights": 0,
                    "animation": {"name": anim.get("name"), "channels": len(anim["channels"]), "channel_paths": channel_paths, "keys_per_channel": sorted(set(key_counts)),
                                  "interpolation": sorted({row["interpolation"] for row in target_rows}), "targets": target_rows, "time_start_s": r(t0, 6), "time_end_s": r(t1, 6), "duration_s": r(duration, 6)},
                    "ball": {"channel_count": 3, "x_start_m": r(glb_frames[0]["x"], 6), "x_end_m": r(glb_frames[-1]["x"], 6), "x_travel_m": r(glb_frames[-1]["x"] - glb_frames[0]["x"], 6),
                             "first_height_m": r(glb_frames[0]["bottom"], 8), "final_height_m": r(glb_frames[-1]["bottom"], 8), "min_height_m": r(min(fr["bottom"] for fr in glb_frames), 10),
                             "max_vertex_match_error_m": r(max_pos_diff, 10), "max_key_scale_match_error": r(max_scale_diff_glb, 10)},
                    "sampled_apexes": [{"label": a["label"], "frame": a["frame"], "height_m": r(a["height_m"], 8), "x_m": r(a["x_m"], 6), "ratio_to_previous": None if a["label"] == "A0" else r(a["ratio_to_previous"], 8)} for a in g_apexes],
                    "sampled_contacts": [{"label": contact_rows[k]["label"], "frame": c["frame"], "height_m": r(c["bottom"], 8), "origin_up_m": r(c["up"], 8), "x_m": r(c["x"], 6), "scale": [r(c["sx"], 7), r(c["sy"], 7), r(c["sz"], 7)], "volume_product": r(c["product"], 8)} for k, c in enumerate(g_contacts)],
                }
    measured["glb"] = glb_summary

    # ------------------------------------------------------------------ 10. reports, manifest, renders
    section("Report JSON, manifest, renders and thumbnail consistency", "10")
    report = None
    if os.path.isfile(REPORT_PATH):
        with open(REPORT_PATH, "r", encoding="utf-8") as handle:
            report = json.load(handle)
    check("assets/animation_report.json exists and parses", report is not None, f"{REPORT_PATH}")
    report_ok = report is not None
    if report is not None:
        rep_apex = [(a["label"], a["frame"], a["height_m"]) for a in report["apexes"]]
        meas_apex = [(a["label"], a["frame"], a["height_m"]) for a in apex_rows]
        apex_match = len(rep_apex) == len(meas_apex) and all(a[0] == b[0] and a[1] == b[1] and abs(a[2] - b[2]) < 2e-5 for a, b in zip(rep_apex, meas_apex))
        rep_contacts = [(c["label"], c["frame"], c["height_m"], c["volume_product"]) for c in report["contacts"]]
        meas_contacts = [(c["label"], c["frame"], c["height_m"], c["volume_product"]) for c in contact_rows]
        contact_match = len(rep_contacts) == len(meas_contacts) and all(a[0] == b[0] and a[1] == b[1] and abs(a[2] - b[2]) < 2e-5 and abs(a[3] - b[3]) < 2e-5 for a, b in zip(rep_contacts, meas_contacts))
        rep_interp = report["interpolation_summary"]
        interp_match = all(rep_interp.get(row["label"]) == row["interpolation"] for row in fcurve_rows)
        rep_motion_match = abs(report["motion"]["x"]["total_travel_m"] - travel) < 1e-5 and abs(report["timeline"]["duration_s"] - (NF - 1) / FPS) < 1e-5
        check("animation_report.json apex rows agree with the saved scene", apex_match, f"{rep_apex}")
        check("animation_report.json contact rows and volume products agree with the saved scene", contact_match, f"{[(c[0], c[1], c[3]) for c in rep_contacts]}")
        check("animation_report.json interpolation summary agrees with the saved F-curves", interp_match, f"{rep_interp}")
        check("animation_report.json travel/duration figures agree with the saved scene", rep_motion_match, f"travel={report['motion']['x']['total_travel_m']}, duration={report['timeline']['duration_s']}")
        report_ok = apex_match and contact_match and interp_match and rep_motion_match
        measured["report_consistency"] = {"animation_report": {"exists": True, "apex_match": apex_match, "contact_match": contact_match, "interpolation_match": interp_match, "motion_match": rep_motion_match}}
    if os.path.isfile(GLB_REPORT_PATH):
        with open(GLB_REPORT_PATH, "r", encoding="utf-8") as handle:
            glb_rep = json.load(handle)
        glb_rep_ok = bool(glb_summary) and glb_rep.get("bytes") == glb_summary.get("bytes") and glb_rep["animations"][0]["name"] == glb_summary["animation"]["name"] and glb_rep["animations"][0]["channels"] == glb_summary["animation"]["channels"] and glb_rep["animations"][0]["keys_per_channel"] == glb_summary["animation"]["keys_per_channel"] and abs(glb_rep["animations"][0]["duration_s"] - glb_summary["animation"]["duration_s"]) < 1e-6 and glb_rep["triangles"] == glb_summary["triangles"] and glb_rep["vertices_exported"] == glb_summary["vertices_exported"] and glb_rep["material_names"] == glb_summary["materials"]
        check("assets/glb_report.json agrees with the readback GLB census", glb_rep_ok, f"bytes={glb_rep.get('bytes')}, clip={glb_rep.get('animations', [{}])[0].get('name')}, triangles={glb_rep.get('triangles')}")
        measured["report_consistency"]["glb_report"] = {"exists": True, "match": glb_rep_ok}
    else:
        check("assets/glb_report.json exists", False, "missing")

    manifest_ok = False
    if os.path.isfile(MANIFEST_PATH):
        with open(MANIFEST_PATH, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        desc = manifest.get("description", "")
        viewer = manifest.get("viewer", {})
        allowed_viewer = set(viewer) <= VIEWER_KEYS
        base_ok = isinstance(manifest.get("title"), str) and bool(manifest["title"].strip()) and 200 <= len(desc) <= 320 and isinstance(manifest.get("tags"), list) and len(manifest["tags"]) > 0 and manifest.get("shape") == "tall" and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", manifest.get("accent", "")))
        check("model.json: title, description 200–320 chars, tags, shape=tall, hex accent", base_ok, f"title={manifest.get('title')!r}, description={len(desc)} chars, shape={manifest.get('shape')}, accent={manifest.get('accent')}, tags={manifest.get('tags')}")
        check("model.json viewer overrides use only allowed keys; bloom=0; hero default", allowed_viewer and viewer.get("defaultView") == "hero" and viewer.get("bloom") == 0 and isinstance(viewer.get("exposure"), (int, float)) and isinstance(viewer.get("environmentIntensity"), (int, float)),
              f"viewer keys={sorted(viewer)}; defaultView={viewer.get('defaultView')}, exposure={viewer.get('exposure')}, environmentIntensity={viewer.get('environmentIntensity')}, bloom={viewer.get('bloom')}")
        cam_hero = bpy.data.objects.get("Cam_Hero")
        cam_dir = None
        if cam_hero is not None:
            fwd = cam_hero.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
            toward_gltf = Vector((-fwd.x, -fwd.z, fwd.y)).normalized()
            hd = viewer.get("heroDirection")
            if isinstance(hd, list) and len(hd) == 3 and any(abs(v) > 0 for v in hd):
                hv = Vector(hd).normalized()
                dot = toward_gltf.dot(hv)
                cam_dir = {"measured_toward_camera_gltf": [r(v, 5) for v in toward_gltf], "manifest_heroDirection": [r(v, 5) for v in hv], "dot": r(dot, 6)}
                check("model.json heroDirection matches the saved Cam_Hero direction (glTF axes)", dot > 0.999, f"dot={dot:.6f}, measured={cam_dir['measured_toward_camera_gltf']}, manifest={cam_dir['manifest_heroDirection']}")
        manifest_ok = base_ok and allowed_viewer and bool(cam_dir and cam_dir["dot"] > 0.999)
        measured["manifest"] = {"title": manifest.get("title"), "description": desc, "description_length": len(desc), "tags": manifest.get("tags"), "shape": manifest.get("shape"), "accent": manifest.get("accent"), "viewer": viewer, "hero_camera_direction": cam_dir}
    else:
        check("model.json exists", False, "missing")

    renders = {}
    expected_renders = {
        "hero.png": ("renders/hero.png", 1200, 1500), "thumbnail.webp": ("thumbnail.webp", 1200, 1500),
        "strobo.png": ("renders/strobo.png", 1600, 1000), "contact.png": ("renders/contact.png", 1600, 1000),
        "apex.png": ("renders/apex.png", 1200, 1500),
    }
    for key, (rel, ew, eh) in expected_renders.items():
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            check(f"{rel} exists ({ew}×{eh})", False, "missing")
            renders[key] = {"exists": False}
            continue
        dims = webp_dims(path) if path.endswith(".webp") else png_dims(path)
        size = os.path.getsize(path)
        ok = dims == (ew, eh) and size > 5000
        check(f"{rel} exists at {ew}×{eh}", ok, f"actual={dims}, {size} bytes")
        renders[key] = {"exists": True, "width": dims[0] if dims else None, "height": dims[1] if dims else None, "bytes": size}
    check("README.md exists and is non-empty", os.path.isfile(README_PATH) and os.path.getsize(README_PATH) > 1000, f"{os.path.getsize(README_PATH) if os.path.isfile(README_PATH) else 0} bytes")
    # Camera metadata census.
    cam_rows = []
    for cname in ("Cam_Hero", "Cam_Strobo", "Cam_Apex", "Cam_Contact"):
        cam = bpy.data.objects.get(cname)
        if cam is None:
            cam_rows.append({"name": cname, "missing": True})
            continue
        ghosts = [int(round(float(v))) for v in cam.get("ghost_frames", [])]
        cam_rows.append({"name": cname, "frame": int(cam.get("frame", 1)), "resolution": [int(cam["res_x"]), int(cam["res_y"])], "exposure": float(cam.get("exposure", 0.0)),
                         "lens_mm": r(cam.data.lens, 3), "stroboscopic": bool(cam.get("stroboscopic", 0)), "ghost_frames": ghosts})
    check("Cam_Hero is a portrait 1200×1500 stroboscopic exposure with the authored ghost frames",
          cam_rows[0].get("resolution") == [1200, 1500] and cam_rows[0].get("stroboscopic") and len(cam_rows[0].get("ghost_frames", [])) >= 6 and all(F0 <= g <= F1 for g in cam_rows[0].get("ghost_frames", [])),
          f"Cam_Hero frame={cam_rows[0].get('frame')}, ghost frames={cam_rows[0].get('ghost_frames')}")
    check("Cam_Strobo, Cam_Apex and Cam_Contact exist with expected resolutions and frames",
          cam_rows[1].get("resolution") == [1600, 1000] and cam_rows[1].get("stroboscopic") and cam_rows[2].get("resolution") == [1200, 1500] and cam_rows[2].get("frame") == 58 and not cam_rows[2].get("stroboscopic") and cam_rows[3].get("resolution") == [1600, 1000] and cam_rows[3].get("frame") == 47,
          f"Strobo {cam_rows[1].get('resolution')} f{cam_rows[1].get('frame')} ghosts={len(cam_rows[1].get('ghost_frames', []))}; Apex {cam_rows[2].get('resolution')} f{cam_rows[2].get('frame')}; Contact {cam_rows[3].get('resolution')} f{cam_rows[3].get('frame')}")
    measured["files"] = {"renders": renders, "cameras": cam_rows}

    # ------------------------------------------------------------------ save measured report
    measured["scene"]["apex_count"] = 6
    measured["scene"]["rebound_contact_count"] = 5
    measured["scene"]["final_landing_count"] = 1
    measured["scene"]["total_ground_touches"] = len(contacts)
    finish(measured)


def finish(measured):
    total = len(CHECKS)
    passed = sum(1 for c in CHECKS if c["pass"])
    failed = total - passed
    summary = {"total": total, "passed": passed, "failed": failed, "all_passed": failed == 0}
    print("\n" + "=" * 72)
    print(f"AUDIT SUMMARY: {passed}/{total} checks passed, {failed} failed")
    print("=" * 72)
    if failed:
        print("FAILED CHECKS:")
        for c in CHECKS:
            if not c["pass"]:
                print(f"  - [{c['section']}] {c['name']} — {c['detail']}")
    payload = {"project": "bouncing-ball", "audit_script": "scripts/check_scene.py", "summary": summary, "checks": CHECKS, "measured": measured}
    os.makedirs(os.path.dirname(CHECK_REPORT_PATH), exist_ok=True)
    with open(CHECK_REPORT_PATH, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    print("CHECK_REPORT", CHECK_REPORT_PATH)
    if failed:
        raise SystemExit(1)
    raise SystemExit(0)


if __name__ == "__main__":
    main()
