"""Writes the build-time animation_report.json for bouncing-ball.

Everything here is evaluated from the F-curves that were just authored on the
saved scene; check_scene.py later re-measures the saved .blend independently
and compares its findings with this report.
"""
from __future__ import annotations

import json
import math
import os

import bpy

import animation_spec as spec

FPS = spec.FPS
T0 = spec.FRAME_START


def round_list(values, digits=6):
    return [round(float(v), digits) for v in values]


def time_s(frame: float) -> float:
    return (frame - T0) / FPS


def fcurves_of(action, slot):
    return list(action.layers[0].strips[0].channelbag(slot).fcurves)


def snap_curve(curve, frames, digits=8):
    return [(f, round(spec.evaluate_curve(curve, f), digits)) for f in frames]


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def volume_product_at(frame: float) -> float:
    return (
        spec.evaluate_curve(spec.CURVES[("scale", 0)], frame)
        * spec.evaluate_curve(spec.CURVES[("scale", 1)], frame)
        * spec.evaluate_curve(spec.CURVES[("scale", 2)], frame)
    )


def bottom_at(frame: float) -> float:
    return spec.bottom_at(frame)


def build_animation_report(*, scene, ball, action, export_objects, cameras):
    z_curve = spec.CURVES[("location", 2)]
    sz_curve = spec.CURVES[("scale", 2)]
    sxy_curve = spec.CURVES[("scale", 0)]
    ad = ball.animation_data
    fcs = fcurves_of(action, ad.action_slot)
    fc_map = {(fc.data_path, fc.array_index): fc for fc in fcs}
    z_fc = fc_map[("location", 2)]

    # ---------------------------------------------------------------- F-curve census
    labels = {
        ("location", 0): "location X",
        ("location", 1): "location Y",
        ("location", 2): "location Z",
        ("scale", 0): "scale X",
        ("scale", 1): "scale Y",
        ("scale", 2): "scale Z",
    }
    fcurve_rows = []
    for key, curve in spec.CURVES.items():
        path, array_index = key
        fc = fc_map[key]
        interp = sorted({kp.interpolation for kp in fc.keyframe_points})
        row = {
            "data_path": path,
            "array_index": array_index,
            "label": labels[key],
            "interpolation": interp,
            "key_count": len(fc.keyframe_points),
            "key_frames": [int(round(kp.co[0])) for kp in fc.keyframe_points],
            "extrapolation": fc.extrapolation,
            "modifiers": len(fc.modifiers),
        }
        if curve["interpolation"] == "BEZIER":
            row["handle_types"] = sorted(
                {kp.handle_left_type for kp in fc.keyframe_points}
                | {kp.handle_right_type for kp in fc.keyframe_points}
            )
            if key == ("location", 2):
                row["keys"] = [
                    {
                        "frame": int(round(kp.co[0])),
                        "value_m": round(kp.co[1], 9),
                        "interpolation": kp.interpolation,
                        "handle_left_type": kp.handle_left_type,
                        "handle_right_type": kp.handle_right_type,
                        "handle_left": round_list(kp.handle_left, 9),
                        "handle_right": round_list(kp.handle_right, 9),
                    }
                    for kp in fc.keyframe_points
                ]
            else:
                row["keys"] = [
                    {"frame": int(round(kp.co[0])), "value": round(kp.co[1], 9)}
                    for kp in fc.keyframe_points
                ]
        else:
            row["keys"] = [
                {"frame": int(round(kp.co[0])), "value": round(kp.co[1], 9)}
                for kp in fc.keyframe_points
            ]
        fcurve_rows.append(row)

    # ---------------------------------------------------------------- apexes
    apex_rows = []
    prev_height = None
    for i, meta in enumerate(spec.APEXES):
        frame = meta["frame"]
        z = spec.evaluate_curve(z_curve, frame)
        sx = spec.evaluate_curve(spec.CURVES[("scale", 0)], frame)
        sy = spec.evaluate_curve(spec.CURVES[("scale", 1)], frame)
        sz = spec.evaluate_curve(sz_curve, frame)
        height = bottom_at(frame)
        target = spec.INITIAL_HEIGHT * spec.HEIGHT_RATIO ** i
        row = {
            "label": meta["label"],
            "kind": meta["kind"],
            "frame": int(frame),
            "time_s": round(time_s(frame), 6),
            "x_m": round(spec.x_at(frame), 6),
            "height_m": round(height, 8),
            "height_definition": "bottom elevation above z=0",
            "target_height_m": round(target, 8),
            "height_error_m": round(height - target, 10),
            "ratio_to_previous": None if prev_height is None else round(height / prev_height, 8),
            "target_ratio": None if prev_height is None else spec.HEIGHT_RATIO,
            "origin_z_m": round(z, 8),
            "scale_x": round(sx, 9),
            "scale_y": round(sy, 9),
            "scale_z": round(sz, 9),
            "volume_product": round(sx * sy * sz, 9),
            "stretch_percent": round((sz - 1.0) * 100.0, 4),
            "bounding_height_m": round(2.0 * spec.RADIUS * sz, 6),
            "launches_bounce": None if i == 0 else i,
        }
        apex_rows.append(row)
        prev_height = height

    # ---------------------------------------------------------------- contacts
    contact_rows = []
    for i, meta in enumerate(spec.CONTACTS):
        frame = meta["frame"]
        z = spec.evaluate_curve(z_curve, frame)
        sx = spec.evaluate_curve(spec.CURVES[("scale", 0)], frame)
        sy = spec.evaluate_curve(spec.CURVES[("scale", 1)], frame)
        sz = spec.evaluate_curve(sz_curve, frame)
        height = bottom_at(frame)
        kp = next(iter(k for k in z_fc.keyframe_points if abs(k.co[0] - frame) < 1e-6))
        slope_in = (float(kp.co[1]) - float(kp.handle_left[1])) / (float(kp.co[0]) - float(kp.handle_left[0]))
        slope_out = (float(kp.handle_right[1]) - float(kp.co[1])) / (float(kp.handle_right[0]) - float(kp.co[0]))
        is_rebound = meta["kind"] == "rebound_contact"
        contact_rows.append(
            {
                "label": meta["label"],
                "kind": meta["kind"],
                "frame": int(frame),
                "time_s": round(time_s(frame), 6),
                "x_m": round(spec.x_at(frame), 6),
                "height_m": round(height, 8),
                "height_definition": "bottom elevation above z=0",
                "target_height_m": 0.0,
                "height_error_m": round(height, 10),
                "origin_z_m": round(z, 8),
                "scale_x": round(sx, 9),
                "scale_y": round(sy, 9),
                "scale_z": round(sz, 9),
                "volume_product": round(sx * sy * sz, 9),
                "volume_target": 1.0,
                "volume_error": round(sx * sy * sz - 1.0, 10),
                "squash_percent": round((1.0 - sz) * 100.0, 4),
                "bounding_height_m": round(2.0 * spec.RADIUS * sz, 6),
                "horizontal_diameter_m": round(2.0 * spec.RADIUS * sx, 6),
                "z_slope_in_m_per_frame": round(slope_in, 8),
                "z_slope_out_m_per_frame": round(slope_out, 8),
                "z_handle_left": round_list(kp.handle_left, 9),
                "z_handle_right": round_list(kp.handle_right, 9),
                "z_handle_left_type": kp.handle_left_type,
                "z_handle_right_type": kp.handle_right_type,
                "sharp_rebound_v": bool(is_rebound and slope_in < 0.0 < slope_out),
                "settles_flat": bool((not is_rebound) and slope_in < 0.0 and abs(slope_out) < 1e-9),
                "rebound_bounce": i + 1 if is_rebound else None,
            }
        )

    # ---------------------------------------------------------------- volume / squash census
    integer_frames = list(range(spec.FRAME_START, spec.FRAME_END + 1))
    products_int = [(f, volume_product_at(f)) for f in integer_frames]
    lo_int = min(products_int, key=lambda t: t[1])
    hi_int = max(products_int, key=lambda t: t[1])
    sub_products = []
    steps = 8
    for f in range(spec.FRAME_START, spec.FRAME_END * steps):
        x = f / steps
        sub_products.append((x, volume_product_at(x)))
    lo_sub = min(sub_products, key=lambda t: t[1])
    hi_sub = max(sub_products, key=lambda t: t[1])
    bv = [(f, bottom_at(f)) for f in integer_frames]
    lo_bottom_int = min(bv, key=lambda t: t[1])
    sub_bottom = [(i / steps, bottom_at(i / steps)) for i in range(spec.FRAME_START * steps, spec.FRAME_END * steps + 1)]
    lo_bottom_sub = min(sub_bottom, key=lambda t: t[1])
    sz_keys = [
        {"frame": int(fr), "scale_z": round(v, 9), "scale_x": round(1.0 / math.sqrt(v), 9), "scale_y": round(1.0 / math.sqrt(v), 9)}
        for fr, v in spec.SZ_KEYS
    ]

    # ---------------------------------------------------------------- stage / mesh census
    mesh = ball.data
    mesh.calc_loop_triangles()
    local_min = [min(v.co[i] for v in mesh.vertices) for i in range(3)]
    local_max = [max(v.co[i] for v in mesh.vertices) for i in range(3)]

    export_rows = []
    for obj in export_objects:
        row = {"name": obj.name, "type": obj.type, "materials": [m.name for m in obj.data.materials]}
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
            row["triangles"] = len(obj.data.loop_triangles)
            row["vertices"] = len(obj.data.vertices)
            row["animated"] = bool(obj.animation_data and obj.animation_data.action)
        export_rows.append(row)

    camera_rows = []
    for name, cam in cameras.items():
        direction = cam.matrix_world.to_3x3() @ __import__("mathutils").Vector((0.0, 0.0, -1.0))
        camera_rows.append(
            {
                "name": name,
                "frame": int(cam["frame"]),
                "resolution": [int(cam["res_x"]), int(cam["res_y"])],
                "exposure": float(cam["exposure"]),
                "lens_mm": round(cam.data.lens, 3),
                "location_m": round_list(cam.location, 4),
                "look_target_m": round_list(cam["look_target"], 4),
                "forward_blender": round_list(direction, 5),
            }
        )

    track = bpy.data.objects.get("Stage_Track")
    track_top = max((track.matrix_world @ v.co).z for v in track.data.vertices) if track else None

    return {
        "project": "bouncing-ball",
        "title": "Sixty Percent",
        "generator": "scripts/build_bouncing_ball.py",
        "scene_file": "scene.blend",
        "conventions": {
            "ball_diameter_m": spec.DIAMETER,
            "ball_radius_m": spec.RADIUS,
            "ground_plane": "top of Stage_Track at world z = 0.0 m",
            "ground_plane_z_m": spec.GROUND_Z,
            "height_definition": "bottom elevation above the ground plane: height(f) = origin_z(f) - 0.15 * scale_z(f)",
            "origin_at_rest_contact_z_m": spec.CONTACT_ORIGIN_Z,
            "origin_at_release_z_m": round(spec.evaluate_curve(z_curve, 1), 6),
            "x_convention": "world X is the travel axis; Y = 0 throughout; Z is up; X runs from -2.000 m at frame 1 to +2.000 m at frame 120",
            "contact_count_note": "six ground touches: C1..C5 are the five impacts that rebound into bounces 1..5; C6 is the final landing after bounce 5 and starts the grounded settle",
            "bounce_count_note": "five bounces = five rebound apexes A1..A5 after the release point A0; every apex is 60% of the previous apex height",
        },
        "timeline": {
            "fps": FPS,
            "fps_base": spec.FPS_BASE,
            "frame_start": spec.FRAME_START,
            "frame_end": spec.FRAME_END,
            "frame_count": spec.FRAME_COUNT,
            "sampled_frames": spec.FRAME_COUNT,
            "duration_s": round(time_s(spec.FRAME_END), 6),
            "clip_samples": spec.FRAME_COUNT,
            "frames_at_24fps_note": "120 sampled frames, frame 1 at t=0 and frame 120 at t=119/24 s = 4.958333 s",
        },
        "fcurves": fcurve_rows,
        "interpolation_summary": {row["label"]: row["interpolation"] for row in fcurve_rows},
        "apexes": apex_rows,
        "contacts": contact_rows,
        "segments": [
            dict(seg, time_from_s=round(time_s(seg["from"]), 6), time_to_s=round(time_s(seg["to"]), 6), duration_s=round((seg["to"] - seg["from"]) / FPS, 6))
            for seg in spec.SEGMENTS
        ],
        "scale": {
            "neutral_scale": [1.0, 1.0, 1.0],
            "squash_scale_z_at_contacts": spec.SQUASH_SCALE_Z,
            "squash_percent_at_contacts": round((1.0 - spec.SQUASH_SCALE_Z) * 100.0, 4),
            "squash_scale_xy_at_contacts": round(spec.CONTACT_SCALE_XY, 9),
            "stretch_scale_z_at_apexes": spec.STRETCH_SCALE_Z,
            "stretch_percent_at_apexes": round((spec.STRETCH_SCALE_Z - 1.0) * 100.0, 4),
            "stretch_scale_xy_at_apexes": round(spec.STRETCH_SCALE_XY, 9),
            "volume_product_at_contacts": [row["volume_product"] for row in contact_rows],
            "volume_product_integer_frames_min": {"frame": lo_int[0], "value": round(lo_int[1], 9)},
            "volume_product_integer_frames_max": {"frame": hi_int[0], "value": round(hi_int[1], 9)},
            "volume_product_eighth_frames_min": {"frame": lo_sub[0], "value": round(lo_sub[1], 9)},
            "volume_product_eighth_frames_max": {"frame": hi_sub[0], "value": round(hi_sub[1], 9)},
            "volume_product_target": 1.0,
            "volume_product_tolerance": 0.02,
            "scale_z_keys": sz_keys,
            "scale_x_and_y_note": "scale X and scale Y each use 1/sqrt(scale_z) at every key and Bezier interpolation; the product at the six contacts is exactly 1.0 and stays within target tolerance between keys",
        },
        "motion": {
            "x": {
                "data_path": "location",
                "array_index": 0,
                "interpolation": ["LINEAR"],
                "keys": [[spec.FRAME_START, spec.X_START], [spec.FRAME_END, spec.X_END]],
                "start_m": spec.X_START,
                "end_m": spec.X_END,
                "total_travel_m": round(spec.X_END - spec.X_START, 9),
                "speed_m_per_frame": round(spec.X_TRAVEL / (spec.FRAME_END - spec.FRAME_START), 9),
                "speed_m_per_s": round(spec.X_TRAVEL / (time_s(spec.FRAME_END)), 9),
            },
            "y": {"constant_m": 0.0, "interpolation": ["LINEAR"]},
            "z_curve": {
                "interpolation": ["BEZIER"],
                "handle_types": sorted({row["z_handle_left_type"] for row in contact_rows} | {row["z_handle_right_type"] for row in contact_rows}),
                "rebound_contacts_sharp_v": [row["label"] for row in contact_rows if row["sharp_rebound_v"]],
                "final_landing": "C6 keeps free handles; incoming tangent is downward and outgoing tangent is zero while the squash relaxes on the ground",
            },
            "bottom_height_integer_frames_min": {"frame": lo_bottom_int[0], "value_m": round(lo_bottom_int[1], 10)},
            "bottom_height_eighth_frames_min": {"frame": lo_bottom_sub[0], "value_m": round(lo_bottom_sub[1], 10)},
        },
        "geometry": {
            "ball_local_bounds_min_m": round_list(local_min, 6),
            "ball_local_bounds_max_m": round_list(local_max, 6),
            "ball_triangles": len(mesh.loop_triangles),
            "ball_vertices": len(mesh.vertices),
            "ball_materials": [m.name for m in mesh.materials],
            "stage_top_z_m": round(float(track_top), 6) if track_top is not None else None,
            "export_objects": export_rows,
        },
        "cameras": camera_rows,
    }
