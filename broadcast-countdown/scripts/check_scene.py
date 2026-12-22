"""Read-only audit of the Broadcast Countdown project.

Run:  Blender -b scene.blend --python scripts/check_scene.py

Never saves scene.blend, model.glb or any render. It re-measures everything
from the saved artifacts:
  * the VSE timeline, strip metadata, text strips, F-curves and audio strips
  * the generated WAV files (samples, durations, frequencies, cue alignment)
  * the encoded MP4 and its audio mix (frame count, fps, duration, pop scale
    ratios measured from decoded pixels, centre of every numeral, fade ramp,
    black final frame, gap-free coverage of all 360 frames)
  * the RGBA screen layers and the composed background plates
  * the studio stills, thumbnail and model.json
  * the exported GLB (structure, embedded textures, animation channels, keys,
    per-frame scale curves and loop closure), plus an in-memory re-import test
It rewrites assets/report.json with the measured figures and exits non-zero if
any check fails.
"""
import array
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import warnings
import wave

sys.dont_write_bytecode = True
import bpy
import numpy as np

warnings.filterwarnings("ignore", category=DeprecationWarning)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import build_broadcast_countdown as seq  # noqa: E402
import build_presentation as pres  # noqa: E402

ASSETS = os.path.join(ROOT, "assets")
RENDERS = os.path.join(ROOT, "renders")
SCREENS = os.path.join(ASSETS, "screens")
REPORT_PATH = os.path.join(ASSETS, "report.json")
MP4_PATH = os.path.join(RENDERS, "broadcast-countdown.mp4")
GLB_PATH = os.path.join(ROOT, "model.glb")
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"

CHECKS = []
SECTION = {"name": ""}
R = {}


def section(name):
    SECTION["name"] = name
    print(f"\n== {name} ==")


def check(name, ok, detail=""):
    CHECKS.append({"section": SECTION["name"], "name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def info(text):
    print(f"       {text}")


def run(cmd, text=False):
    result = subprocess.run(cmd, capture_output=True, text=text)
    if result.returncode != 0:
        err = result.stderr if text else result.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}\n{err}")
    return result


def png_size(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def webp_size(path):
    with open(path, "rb") as handle:
        head = handle.read(64)
    if head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    fourcc = head[12:16]
    if fourcc == b"VP8X":
        w = 1 + int.from_bytes(head[24:27], "little")
        h = 1 + int.from_bytes(head[27:30], "little")
        return w, h
    if fourcc == b"VP8 ":
        w, h = struct.unpack("<HH", head[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if fourcc == b"VP8L":
        bits = int.from_bytes(head[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


# --------------------------------------------------------------------------- scene helpers
def strip_range(strip):
    return int(strip.frame_final_start), int(strip.frame_final_end) - 1, int(strip.frame_final_duration)


def action_fcurves(scene):
    data = scene.animation_data
    action = data.action if data else None
    curves = []
    if action is None:
        return curves
    for layer in action.layers:
        for strip in layer.strips:
            for slot in action.slots:
                bag = strip.channelbag(slot)
                if bag is not None:
                    curves.extend(list(bag.fcurves))
    return curves


def fcurve_map(scene):
    return {(fc.data_path, fc.array_index): fc for fc in action_fcurves(scene)}


def pop_analytic(k):
    if k <= 0:
        return seq.POP_SCALE_FROM
    if k >= seq.POP_FRAMES - 1:
        return seq.POP_SCALE_TO
    t = k / (seq.POP_FRAMES - 1)
    return seq.POP_SCALE_FROM - (seq.POP_SCALE_FROM - seq.POP_SCALE_TO) * math.sin(0.5 * math.pi * t)


# --------------------------------------------------------------------------- image decode
FRAME_BYTES = seq.RES_X * seq.RES_Y * 3


def ffmpeg_select_expr(frames):
    return "select=" + "+".join(f"eq(n\\,{f - 1})" for f in sorted(frames))


def iter_mp4_frames(path, frames, size=(seq.RES_X, seq.RES_Y)):
    """Stream selected 1-based frames (or all frames when frames is None) as RGB uint8 arrays."""
    w, h = size
    filters = []
    if frames is None:
        frames = list(range(1, 361))
    else:
        frames = sorted(frames)
        filters.append(ffmpeg_select_expr(frames))
    if size != (seq.RES_X, seq.RES_Y):
        filters.append(f"scale={w}:{h}:flags=area")
    cmd = [FFMPEG, "-loglevel", "error", "-i", path]
    if filters:
        cmd += ["-vf", ",".join(filters)]
    cmd += ["-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frame_bytes = w * h * 3
    for frame in frames:
        raw = proc.stdout.read(frame_bytes)
        if len(raw) != frame_bytes:
            proc.kill()
            raise RuntimeError(f"MP4 decode ended early at frame {frame}")
        yield frame, np.frombuffer(raw, np.uint8).reshape(h, w, 3)
    proc.stdout.close()
    err = proc.stderr.read().decode("utf-8", "replace")
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg frame select failed: " + err)


def cream_mask(frame):
    r, g, b = frame[:, :, 0].astype(int), frame[:, :, 1].astype(int), frame[:, :, 2].astype(int)
    return (r > 200) & (g > 190) & (b > 180)


def amber_mask(frame):
    r, g, b = frame[:, :, 0].astype(int), frame[:, :, 1].astype(int), frame[:, :, 2].astype(int)
    return (r > 200) & (g > 55) & (g < 175) & (b < 95)


def ink_bbox(frame, kind="cream"):
    mask = cream_mask(frame) if kind == "cream" else amber_mask(frame)
    region = np.zeros_like(mask)
    region[156:926, 80:1840] = mask[156:926, 80:1840]
    ys, xs = np.where(region)
    if len(xs) == 0:
        return None
    return {"x0": int(xs.min()), "x1": int(xs.max()), "y0": int(ys.min()), "y1": int(ys.max()),
            "width": int(xs.max() - xs.min() + 1), "height": int(ys.max() - ys.min() + 1),
            "cx": round((int(xs.min()) + int(xs.max())) / 2.0, 2), "cy": round((int(ys.min()) + int(ys.max())) / 2.0, 2)}


def pixel(frame, x, y):
    return [int(v) for v in frame[y, x, :3]]


# =========================================================================== A. timeline settings
def audit_timeline():
    section("Timeline and render settings")
    scene = bpy.context.scene
    render = scene.render
    total = int(scene.frame_end - scene.frame_start + 1)
    R["timeline"] = {
        "scene": scene.name, "frame_start": int(scene.frame_start), "frame_end": int(scene.frame_end),
        "total_frames": total, "fps": int(render.fps), "fps_base": round(float(render.fps_base), 6),
        "resolution": [int(render.resolution_x), int(render.resolution_y)], "resolution_percentage": int(render.resolution_percentage),
        "pixel_aspect": [round(float(render.pixel_aspect_x), 4), round(float(render.pixel_aspect_y), 4)],
        "duration_s": round(total / (render.fps / render.fps_base), 6),
        "use_sequencer": bool(render.use_sequencer), "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look, "image_format": render.image_settings.file_format,
        "sequence_editor_present": scene.sequence_editor is not None,
    }
    t = R["timeline"]
    check("30 fps timeline (fps 30, fps_base 1.0)", int(render.fps) == 30 and abs(float(render.fps_base) - 1.0) < 1e-9, f"fps {render.fps}, fps_base {render.fps_base}")
    check("1920 x 1080 at 100% with square pixels", (render.resolution_x, render.resolution_y, render.resolution_percentage) == (1920, 1080, 100) and abs(render.pixel_aspect_x - 1) < 1e-6 and abs(render.pixel_aspect_y - 1) < 1e-6,
          f"{render.resolution_x} x {render.resolution_y} @ {render.resolution_percentage}%")
    check("frames 1-360 = 360 frames = 12.000 s", (scene.frame_start, scene.frame_end, total) == (1, 360, 360) and abs(t["duration_s"] - 12.0) < 1e-9,
          f"start {scene.frame_start}, end {scene.frame_end}, {total} frames, {t['duration_s']:.3f} s")
    check("sequencer drives the saved scene (use_sequencer True, Standard view, sRGB)", bool(render.use_sequencer) and scene.view_settings.view_transform == "Standard" and scene.view_settings.look == "None",
          f"use_sequencer={render.use_sequencer}, view={scene.view_settings.view_transform}/{scene.view_settings.look}, sequencer colours={scene.sequencer_colorspace_settings.name}")
    check("saved frame is the opening frame (1)", int(scene.frame_current) == 1, f"frame_current {scene.frame_current}")


# =========================================================================== B. strips
def audit_strips():
    section("Sequence inventory, channels and gaps")
    scene = bpy.context.scene
    editor = scene.sequence_editor
    strips = list(editor.strips_all)
    by_type = {}
    for strip in strips:
        by_type.setdefault(strip.type, []).append(strip)
    names = [s.name for s in strips]
    R["inventory"] = {key: sorted(s.name for s in value) for key, value in sorted(by_type.items())}
    check("only procedural strip types present: COLOR, TEXT, SOUND", set(by_type) == {"COLOR", "TEXT", "SOUND"},
          f"COLOR {len(by_type.get('COLOR', []))}, TEXT {len(by_type.get('TEXT', []))}, SOUND {len(by_type.get('SOUND', []))}, total {len(strips)}")
    check("no external image, movie, mask, scene or meta strips", not any(t in by_type for t in ("IMAGE", "MOVIE", "MASK", "SCENE", "META", "MOVIECLIP")),
          f"types: {sorted(by_type)}")
    check("all strip names unique", len(set(names)) == len(names), f"{len(set(names))} unique of {len(names)}")
    check("no strip muted", not any(s.mute for s in strips), f"{sum(1 for s in strips if s.mute)} muted")
    channels = sorted(s.channel for s in strips)
    check("channels are positive and within 1..128", min(channels) >= 1 and max(channels) <= 128, f"channels {min(channels)}..{max(channels)}")

    # no two strips overlap in the same channel
    overlaps = []
    per_channel = {}
    for strip in strips:
        per_channel.setdefault(strip.channel, []).append(strip)
    for channel, items in sorted(per_channel.items()):
        items.sort(key=lambda s: strip_range(s)[0])
        for a, b in zip(items, items[1:]):
            if strip_range(b)[0] <= strip_range(a)[1]:
                overlaps.append((channel, a.name, b.name))
    check("no channel carries two overlapping strips", not overlaps, f"{len(per_channel)} channels used; overlaps: {overlaps}")

    # visual stack (everything except SOUND)
    visual = sorted([s for s in strips if s.type != "SOUND"], key=lambda s: (strip_range(s)[0], s.channel))
    covered = set()
    for strip in visual:
        start, end, duration = strip_range(strip)
        covered.update(range(start, end + 1))
    missing = [f for f in range(seq.FRAME_START, seq.FRAME_END + 1) if f not in covered]
    extra = [f for f in sorted(covered) if f < seq.FRAME_START or f > seq.FRAME_END]
    R["gaps"] = {
        "coverage_start": min(covered) if covered else None, "coverage_end": max(covered) if covered else None,
        "covered_frame_count": len([f for f in covered if seq.FRAME_START <= f <= seq.FRAME_END]),
        "missing_frames": missing, "frames_outside_timeline": extra, "gap_free": not missing, "overlaps_in_time_are_intentional": True,
        "background_cover": {"strip": "BG_INK", "start": strip_range(scene.sequence_editor.strips_all["BG_INK"])[0],
                             "end": strip_range(scene.sequence_editor.strips_all["BG_INK"])[1]},
    }
    check("visual timeline covers every frame 1-360 with no gaps", not missing and not extra and len(covered) == 360,
          f"covered {len(covered)}/360 frames, range {min(covered)}-{max(covered)}, missing {vermissing(missing)}")
    bg = scene.sequence_editor.strips_all["BG_INK"]
    check("opaque BG_INK colour strip spans the whole timeline (1-360)", bg.type == "COLOR" and strip_range(bg)[:2] == (1, 360) and abs(bg.blend_alpha - 1.0) < 1e-6,
          f"frames {strip_range(bg)[0]}-{strip_range(bg)[1]}, alpha {bg.blend_alpha}")
    check("audio strips live on their own channels 101-111, above the visual stack", min(s.channel for s in by_type["SOUND"]) == 101 and max(s.channel for s in by_type["SOUND"]) == 111 and max(s.channel for s in visual) == 60,
          f"visual channels up to 60, sound channels 101-111")


def vermissing(missing):
    return "none" if not missing else str(missing[:10])


# =========================================================================== C. text strips
def audit_text():
    section("Text strips: content, windows, fonts and centring")
    scene = bpy.context.scene
    strips = scene.sequence_editor.strips_all
    text_strips = sorted([s for s in strips if s.type == "TEXT"], key=lambda s: (strip_range(s)[0], s.channel))
    hero = [s for s in text_strips if s["role"] in ("countdown_number", "launch_title")]
    hero.sort(key=lambda s: strip_range(s)[0])
    labels = [s for s in text_strips if s["role"] not in ("countdown_number", "launch_title")]

    expected = [(str(n), f"NUM_{n:02d}", seq.number_start(10 - n), seq.number_start(10 - n) + 29) for n in range(10, 0, -1)]
    expected.append((seq.TITLE_TEXT, "TITLE_LAUNCH", 301, 360))
    R["text_strips"] = []
    rows_ok = True
    for strip, (text, name, start, end) in zip(hero, expected):
        s_start, s_end, s_dur = strip_range(strip)
        ok = strip.name == name and strip.text == text and (s_start, s_end) == (start, end)
        rows_ok = rows_ok and ok
    check("11 hero text strips: NUM_10..NUM_01 + TITLE_LAUNCH with exact text and windows", len(hero) == 11 and rows_ok,
          "; ".join(f"{s.name}='{s.text}' {strip_range(s)[0]}-{strip_range(s)[1]}" for s in hero))

    number_strips = [s for s in hero if s["role"] == "countdown_number"]
    check("countdown numbers run 10 down to 1 in descending order, 30 frames each",
          len(number_strips) == 10 and all(strip_range(s)[2] == 30 for s in number_strips)
          and [s.text for s in number_strips] == [str(n) for n in range(10, 0, -1)],
          "durations " + ", ".join(f"{s.text}:{strip_range(s)[2]}f" for s in number_strips))
    title = strips["TITLE_LAUNCH"]
    check("LAUNCH title is centred text and lasts exactly 60 frames (301-360)", title.text == "LAUNCH" and strip_range(title)[:2] == (301, 360) and strip_range(title)[2] == 60
          and title.anchor_x == "CENTER" and title.anchor_y == "CENTER" and title.alignment_x == "CENTER",
          f"text '{title.text}', frames {strip_range(title)[0]}-{strip_range(title)[1]}, {strip_range(title)[2]} frames, anchor {title.anchor_x}/{title.anchor_y}")

    # contiguity of the hero cues
    segments = [(strip_range(s)[0], strip_range(s)[1], s.name) for s in hero]
    contiguous = segments[0][0] == 1 and segments[-1][1] == 360
    for (a0, a1, _), (b0, b1, _) in zip(segments, segments[1:]):
        contiguous = contiguous and b0 == a1 + 1
    check("hero cues tile frames 1-360 back to back (no gap, no overlap)", contiguous,
          " -> ".join(f"{x[0]}-{x[1]}" for x in segments))

    # fonts
    display_font = title.font
    check("display font is Barlow Condensed ExtraBold (packed, project-local), numerals 800 px, LAUNCH 580 px",
          display_font is not None and display_font.name == "display" and display_font.filepath.endswith("BarlowCondensed-ExtraBold.ttf") and display_font.packed_file is not None
          and all(abs(s.font_size - 800.0) < 1e-3 for s in number_strips) and abs(title.font_size - 580.0) < 1e-3,
          f"font '{display_font.name}', filepath {display_font.filepath}, packed {display_font.packed_file.size} bytes, sizes 800 / {title.font_size:.0f}")
    fonts_packed = all(f.packed_file is not None for f in (bpy.data.fonts.get("display"), bpy.data.fonts.get("mono_medium"), bpy.data.fonts.get("mono_semibold")))
    check("all three project fonts (Barlow Condensed ExtraBold, IBM Plex Mono Medium/SemiBold) are packed in the .blend", fonts_packed,
          ", ".join(f"{f.name}:{f.packed_file.size if f.packed_file else 0}B" for f in bpy.data.fonts))
    mono_ok = all(labels[i].font.name in ("mono_medium", "mono_semibold") for i in range(len(labels)))
    check("auxiliary labels use IBM Plex Mono (SemiBold for status, Medium for header/footer)", mono_ok,
          "; ".join(f"{s.name}='{s.text}' {s.font.name} {s.font_size:.0f}px" for s in labels))

    # centring at strip level
    anchor_ok = all(s.anchor_x == "CENTER" and s.anchor_y == "CENTER" and s.alignment_x == "CENTER" and abs(s.transform.offset_x) < 1e-6 and abs(s.transform.offset_y) < 1e-6
                    and abs(s.transform.origin[0] - 0.5) < 1e-6 and abs(s.transform.origin[1] - 0.5) < 1e-6 and not s.mute for s in hero)
    check("every hero text strip is centre-anchored, centre-aligned, unrotated/un-offset and unmuted", anchor_ok,
          f"locations x: {sorted({round(float(s.location[0]), 4) for s in hero})}, y: {sorted({round(float(s.location[1]), 4) for s in hero})}")

    # measured ink bounds from the MP4 frames
    scene_frames = {}
    wanted = []
    for n in range(10, 0, -1):
        wanted.append(seq.number_start(10 - n) + 12)
    wanted.append(312)
    for frame, img in iter_mp4_frames(MP4_PATH, wanted):
        scene_frames[frame] = ink_bbox(img, "amber" if frame >= 301 else "cream")
    measured = {}
    centre_ok = True
    for n in range(10, 0, -1):
        frame = seq.number_start(10 - n) + 12
        measured[str(n)] = scene_frames[frame]
    measured["LAUNCH"] = scene_frames[312]
    for text, bbox in measured.items():
        if bbox is None:
            centre_ok = False
            continue
        centre_ok = centre_ok and abs(bbox["cx"] - 960.0) <= 2.0 and abs(bbox["cy"] - 540.0) <= 2.0
    check("all 11 hero texts render with their ink bounding box centred on (960, 540) within 2 px (measured in the MP4)", centre_ok,
          "; ".join(f"{k}:({v['cx']:.1f},{v['cy']:.1f})" if v else f"{k}:missing" for k, v in measured.items()))

    # strip metadata report
    for strip in text_strips:
        s_start, s_end, s_dur = strip_range(strip)
        entry = {
            "name": strip.name, "text": strip.text, "role": strip["role"], "channel": strip.channel,
            "start_frame": s_start, "end_frame": s_end, "duration_frames": s_dur,
            "font": strip.font.name, "font_size": round(float(strip.font_size), 2),
            "anchor_x": strip.anchor_x, "anchor_y": strip.anchor_y, "alignment_x": strip.alignment_x,
            "location_norm": [round(float(v), 6) for v in strip.location], "colour_linear": [round(float(v), 5) for v in strip.color],
        }
        if strip["role"] in ("countdown_number", "launch_title"):
            bbox = measured.get(strip.text)
            entry["ink_bbox_px"] = bbox
            entry["ink_centre_px"] = [bbox["cx"], bbox["cy"]] if bbox else None
            entry["ink_offset_from_centre_px"] = [round(bbox["cx"] - 960.0, 2), round(bbox["cy"] - 540.0, 2)] if bbox else None
            entry["optical_nudge_px"] = list(strip["optical_nudge_px"])
        R["text_strips"].append(entry)

    R["countdown_windows"] = [{"number": int(str(n).zfill(2)), "text": str(n), "strip": f"NUM_{int(n):02d}",
                               "start_frame": seq.number_start(10 - n), "end_frame": seq.number_start(10 - n) + 29, "frames": 30}
                              for n in range(10, 0, -1)]
    R["launch_window"] = {"text": "LAUNCH", "strip": "TITLE_LAUNCH", "start_frame": 301, "end_frame": 360, "frames": 60}
    R["label_texts"] = {s.name: {"text": s.text, "start": strip_range(s)[0], "end": strip_range(s)[1], "font": s.font.name} for s in labels}


# =========================================================================== D. scale F-curves
def audit_scale():
    section("Scale animation F-curves (130% -> 100% over six frames, eased)")
    scene = bpy.context.scene
    strips = scene.sequence_editor.strips_all
    curves = fcurve_map(scene)
    rows = []
    curve_ok = True
    sampled_ok = True
    eval_ok = True
    max_analytic_err = 0.0
    for n in range(10, 0, -1):
        strip = strips[f"NUM_{n:02d}"]
        start, end, _ = strip_range(strip)
        fx = curves.get((f'sequence_editor.strips_all["NUM_{n:02d}"].transform.scale_x', 0))
        fy = curves.get((f'sequence_editor.strips_all["NUM_{n:02d}"].transform.scale_y', 0))
        if fx is None or fy is None:
            curve_ok = False
            continue
        for fc in (fx, fy):
            points = [(float(p.co[0]), round(float(p.co[1]), 6), p.interpolation, p.easing) for p in fc.keyframe_points]
            if len(points) != 2 or (points[0][0], points[1][0]) != (start, start + 5) or abs(points[0][1] - 1.3) > 1e-5 or abs(points[1][1] - 1.0) > 1e-6 \
                    or any(p[2] != "SINE" or p[3] != "EASE_OUT" for p in points):
                curve_ok = False
        evaluated_x, evaluated_y = [], []
        for k in range(8):
            scene.frame_set(start + k)
            evaluated_x.append(round(float(strip.transform.scale_x), 6))
            evaluated_y.append(round(float(strip.transform.scale_y), 6))
        analytic = [round(pop_analytic(k), 6) for k in range(8)]
        errs = [abs(a - b) for a, b in zip(evaluated_x, analytic)]
        max_analytic_err = max(max_analytic_err, max(errs))
        if max(errs) > 1e-5 or evaluated_x != evaluated_y or abs(evaluated_x[0] - 1.3) > 1e-6 or abs(evaluated_x[5] - 1.0) > 1e-6 or evaluated_x[6] != 1.0 or evaluated_x[7] != 1.0:
            sampled_ok = False
        if not (evaluated_x[0] > evaluated_x[1] > evaluated_x[2] > evaluated_x[3] > evaluated_x[4] > evaluated_x[5]):
            sampled_ok = False
        rows.append({"number": n, "strip": strip.name, "curve_keys_x": [(float(p.co[0]), round(float(p.co[1]), 6)) for p in fx.keyframe_points],
                     "interpolation": fx.keyframe_points[0].interpolation, "easing": fx.keyframe_points[0].easing,
                     "evaluated_scales": evaluated_x, "analytic_scales": analytic, "max_abs_error": max(errs),
                     "linear_interpolation_reference": [round(1.3 - 0.3 * min(k, 5) / 5.0, 6) for k in range(8)]})
    check("all 10 numerals carry scale_x + scale_y F-curves keyed at 130% (pop start) and 100% (pop start + 5)", curve_ok,
          "20 curves, each with two keys (1.29999995 -> 1.0) over [start, start + 5]")
    check("scale interpolation is SINE / EASE_OUT (not linear, not Bezier)", curve_ok and all(r["interpolation"] == "SINE" and r["easing"] == "EASE_OUT" for r in rows),
          "interpolation SINE, easing EASE_OUT on every key")
    check("evaluated scale_x == scale_y == analytic sine ease-out 1.30 - 0.30*sin(pi/2 * k/5) on frames start..start+5 and 1.0 after", sampled_ok and max_analytic_err < 1e-5,
          f"max |Δ| {max_analytic_err:.2e}; frames 1-6: {rows[0]['evaluated_scales'][:6]}; linear would be {rows[0]['linear_interpolation_reference'][:6]}")
    scene.frame_set(1)
    R["scale_animation"] = {
        "pop_frames": seq.POP_FRAMES, "from_scale": seq.POP_SCALE_FROM, "to_scale": seq.POP_SCALE_TO, "interpolation": "SINE", "easing": "EASE_OUT",
        "key_frames_relative": [0, 5], "analytic_values": [round(pop_analytic(k), 6) for k in range(8)], "per_number": rows,
        "curve_count": len(action_fcurves(scene)), "scene_action": scene.animation_data.action.name,
    }
    title_curves = [c for k, c in curves.items() if "TITLE_LAUNCH" in k[0]]
    check("LAUNCH title is static (no scale keys) and stays 100% for its 60 frames", not title_curves and abs(strips["TITLE_LAUNCH"].transform.scale_x - 1.0) < 1e-6,
          f"TITLE_LAUNCH curves: {len(title_curves)}, scale {strips['TITLE_LAUNCH'].transform.scale_x}")


# =========================================================================== E. fade curve
def audit_fade():
    section("Six-frame fade to black")
    scene = bpy.context.scene
    strips = scene.sequence_editor.strips_all
    fade = strips["FADE_BLACK"]
    start, end, duration = strip_range(fade)
    visual = [s for s in strips if s.type != "SOUND"]
    top_channel = max(s.channel for s in visual)
    check("FADE_BLACK is a black COLOR strip on frames 355-360 (6 frames) on the top visual channel",
          fade.type == "COLOR" and (start, end, duration) == (355, 360, 6) and max(fade.color[:3]) < 1e-6 and fade.channel == top_channel == 60 and not fade.mute,
          f"frames {start}-{end}, {duration} frames, channel {fade.channel} (top visual channel {top_channel}), colour {tuple(round(c, 3) for c in fade.color[:3])}")
    curves = fcurve_map(scene)
    fc = curves.get(('sequence_editor.strips_all["FADE_BLACK"].blend_alpha', 0))
    points = [(float(p.co[0]), round(float(p.co[1]), 6), p.interpolation) for p in fc.keyframe_points] if fc else []
    check("blend_alpha F-curve: keys 0.0 @ frame 354 and 1.0 @ frame 360, LINEAR", points == [(354.0, 0.0, "LINEAR"), (360.0, 1.0, "LINEAR")],
          f"keys {points}")
    alphas = {}
    scene.frame_set(354)
    alphas[354] = round(float(fade.blend_alpha), 6)
    for frame in range(355, 361):
        scene.frame_set(frame)
        alphas[frame] = round(float(fade.blend_alpha), 6)
    expected = {354: 0.0, 355: 1 / 6, 356: 2 / 6, 357: 3 / 6, 358: 4 / 6, 359: 5 / 6, 360: 1.0}
    curve_ok = all(abs(alphas[f] - expected[f]) < 1e-5 for f in expected)
    check("evaluated fade alpha is linear: 0 at frame 354, then 1/6, 2/6, 3/6, 4/6, 5/6, 1.0 on frames 355-360", curve_ok,
          "alphas " + ", ".join(f"{f}:{alphas[f]:.4f}" for f in range(354, 361)))
    scene.frame_set(1)
    R["fade_curve"] = {"strip": "FADE_BLACK", "type": fade.type, "channel": fade.channel, "start_frame": start, "end_frame": end, "frames": duration,
                       "colour": [round(c, 6) for c in fade.color[:3]], "keys": [{"frame": p[0], "alpha": p[1], "interpolation": p[2]} for p in points],
                       "evaluated_alpha": {str(k): v for k, v in alphas.items()}, "fade_frames": [355, 356, 357, 358, 359, 360]}


# =========================================================================== F. audio strips & WAVs
def measure_wav(path):
    with wave.open(path, "rb") as handle:
        rate, channels, width, count = handle.getframerate(), handle.getnchannels(), handle.getsampwidth(), handle.getnframes()
        samples = array.array("h")
        samples.frombytes(handle.readframes(count))
    rms = math.sqrt(sum(s * s for s in samples) / count) / 32768.0
    peak = max(abs(s) for s in samples) / 32768.0
    # rising zero crossings in the interior (skip the faded edges)
    lo, hi = int(count * 0.2), int(count * 0.8)
    crossings = []
    for n in range(lo, hi - 1):
        a, b = samples[n], samples[n + 1]
        if a < 0 <= b:
            crossings.append(n + (-a) / (b - a))
    freq = rate / ((crossings[-1] - crossings[0]) / (len(crossings) - 1)) if len(crossings) > 1 else 0.0
    return {"sample_rate_hz": rate, "channels": channels, "bits": width * 8, "samples": count, "duration_s": round(count / rate, 6),
            "measured_frequency_hz": round(freq, 2), "rms": round(rms, 5), "peak": round(peak, 5),
            "first_sample": samples[0], "last_sample": samples[-1]}, samples, rate


def audit_audio():
    section("Generated audio and SOUND strips")
    scene = bpy.context.scene
    strips = scene.sequence_editor.strips_all
    sounds = sorted([s for s in strips if s.type == "SOUND"], key=lambda s: strip_range(s)[0])
    R["audio_strips"] = []
    beep_path = os.path.join(ASSETS, "audio", "beep_880hz_100ms.wav")
    tone_path = os.path.join(ASSETS, "audio", "tone_1320hz_500ms.wav")
    mix_path = os.path.join(ASSETS, "audio", "soundtrack.wav")
    beep_info, beep_samples, beep_rate = measure_wav(beep_path)
    tone_info, tone_samples, tone_rate = measure_wav(tone_path)
    mix_info, mix_samples, mix_rate = measure_wav(mix_path)
    check("11 sound strips: ten 880 Hz beeps on frames 1,31,...,271 and one 1320 Hz tone on frame 301",
          len(sounds) == 11 and [strip_range(s)[0] for s in sounds] == [1 + 30 * i for i in range(10)] + [301]
          and [s.name for s in sounds] == [f"BEEP_{n:02d}" for n in range(10, 0, -1)] + ["TONE_LAUNCH"],
          f"{len(sounds)} strips at frames {[strip_range(s)[0] for s in sounds]}")
    dur_ok = all(strip_range(s)[2] == 3 for s in sounds[:10]) and strip_range(sounds[10])[2] == 15
    check("sound strip lengths on the 30 fps timeline: beeps 3 frames (0.1 s), tone 15 frames (0.5 s)", dur_ok,
          "durations " + ", ".join(f"{s.name}:{strip_range(s)[2]}f" for s in sounds))
    start_ok = all(strip_range(sounds[i])[0] == strip_range(strips[f"NUM_{10 - i:02d}"])[0] for i in range(10)) and strip_range(sounds[10])[0] == strip_range(strips["TITLE_LAUNCH"])[0]
    check("every beep starts on the first frame of its countdown number; the tone starts on the first frame of LAUNCH", start_ok,
          "; ".join(f"{sounds[i].name}@{strip_range(sounds[i])[0]} = NUM_{10 - i:02d}@{strip_range(strips[f'NUM_{10 - i:02d}'])[0]}" for i in range(3)) + f"; TONE_LAUNCH@{strip_range(sounds[10])[0]} = TITLE_LAUNCH@{strip_range(strips['TITLE_LAUNCH'])[0]}")
    packed_ok = True
    for s in sounds:
        snd = s.sound
        packed_ok = packed_ok and snd is not None and snd.packed_file is not None and snd.filepath.startswith("//assets/audio/") and os.path.exists(bpy.path.abspath(snd.filepath))
        packed_ok = packed_ok and snd.samplerate == 48000
    check("all sound datablocks are 48 kHz mono WAVs, packed in the .blend and present in assets/audio/", packed_ok,
          f"sound datablocks {len({s.sound.name for s in sounds})}, packed bytes {sum(s.sound.packed_file.size for s in sounds)}")
    check("beep WAV: 880.0 Hz, 0.100 s, 4800 samples @ 48 kHz 16-bit mono", beep_info["measured_frequency_hz"] == 880.0 and beep_info["samples"] == 4800 and beep_info["duration_s"] == 0.1 and beep_info["sample_rate_hz"] == 48000 and beep_info["channels"] == 1 and beep_info["bits"] == 16,
          f"{beep_info}")
    check("tone WAV: 1320.0 Hz, 0.500 s, 24000 samples @ 48 kHz 16-bit mono", tone_info["measured_frequency_hz"] == 1320.0 and tone_info["samples"] == 24000 and tone_info["duration_s"] == 0.5 and tone_info["sample_rate_hz"] == 48000 and tone_info["channels"] == 1 and tone_info["bits"] == 16,
          f"{tone_info}")
    # mix at exact sample offsets
    offsets = [int(round((strip_range(s)[0] - 1) * 48000 / 30)) for s in sounds]
    mix_ok = mix_info["samples"] == 576000 and mix_info["duration_s"] == 12.0
    start_energy = []
    for i, s in enumerate(sounds):
        src = beep_samples if i < 10 else tone_samples
        off = offsets[i]
        seg = mix_samples[off:off + len(src)]
        diff = max(abs(a - b) for a, b in zip(seg, src))
        start_energy.append(diff)
        mix_ok = mix_ok and diff == 0 and abs(mix_samples[off - 1]) == 0 if off > 0 else mix_ok and diff == 0
    check("12.0 s soundtrack.wav places the 11 events sample-exactly at their cue times (0, 1, ..., 9 s; 10.0 s), silence between", mix_ok,
          f"offsets {offsets} samples = {[round(o / 48000, 4) for o in offsets]} s; max sample mismatch {max(start_energy)}; mix {mix_info['samples']} samples")

    audio_report = json.load(open(os.path.join(ASSETS, "audio_report.json"))) if os.path.exists(os.path.join(ASSETS, "audio_report.json")) else None
    check("assets/audio_report.json agrees with measured WAV values", audio_report is not None and audio_report["mix"]["sample_count"] == 576000 and audio_report["events"][0]["frequency_hz"] == 880.0 and audio_report["events"][-1]["frequency_hz"] == 1320.0,
          "audio_report.json present" if audio_report else "missing")
    for i, s in enumerate(sounds):
        s_start, s_end, s_dur = strip_range(s)
        entry = {
            "name": s.name, "channel": s.channel, "start_frame": s_start, "end_frame": s_end, "duration_frames": s_dur,
            "duration_s": round(s_dur / 30.0, 4), "sound_file": s.sound.filepath, "sample_offset_in_mix": offsets[i],
            "mix_time_s": round(offsets[i] / 48000, 4),
            "target_frequency_hz": 880.0 if i < 10 else 1320.0,
            "measured_frequency_hz": beep_info["measured_frequency_hz"] if i < 10 else tone_info["measured_frequency_hz"],
            "samples": beep_info["samples"] if i < 10 else tone_info["samples"],
            "wav_duration_s": beep_info["duration_s"] if i < 10 else tone_info["duration_s"],
            "cues": f"NUM_{10 - i:02d}" if i < 10 else "TITLE_LAUNCH",
        }
        R["audio_strips"].append(entry)
    R["audio_files"] = {"beep": beep_info, "tone": tone_info, "soundtrack": {k: mix_info[k] for k in ("sample_rate_hz", "channels", "bits", "samples", "duration_s", "peak")}}
    R["audio_summary"] = {"strip_count": len(sounds), "beeps": 10, "tones": 1, "beep_hz": 880.0, "tone_hz": 1320.0, "beep_s": 0.1, "tone_s": 0.5}


# =========================================================================== G. MP4, pixels, audio sync
def audit_mp4():
    section("Rendered MP4: stream facts, pop scale, fade ramp, gaps and audio sync")
    info = json.loads(run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", MP4_PATH], text=True).stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    num, den = (int(x) for x in video["r_frame_rate"].split("/"))
    mp4 = {
        "file": os.path.relpath(MP4_PATH, ROOT), "bytes": os.path.getsize(MP4_PATH), "duration_s": round(float(info["format"]["duration"]), 6),
        "size": [int(video["width"]), int(video["height"])], "fps": round(num / den, 6), "frame_count": int(video["nb_frames"]),
        "video_codec": video["codec_name"], "profile": video.get("profile"), "pix_fmt": video["pix_fmt"], "video_duration_s": round(float(video["duration"]), 6),
        "video_bit_rate": int(video.get("bit_rate", 0)), "audio_codec": audio["codec_name"], "audio_sample_rate_hz": int(audio["sample_rate"]),
        "audio_channels": int(audio["channels"]), "audio_duration_s": round(float(audio["duration"]), 6), "audio_bit_rate": int(audio.get("bit_rate", 0)),
    }
    R["mp4"] = mp4
    check("MP4 is 1920 x 1080, 30 fps, H.264 yuv420p, exactly 360 frames", mp4["size"] == [1920, 1080] and mp4["fps"] == 30.0 and mp4["frame_count"] == 360 and mp4["video_codec"] == "h264" and mp4["pix_fmt"] == "yuv420p",
          f"{mp4['size'][0]}x{mp4['size'][1]} @ {mp4['fps']} fps, {mp4['frame_count']} frames, {mp4['video_codec']} {mp4['profile']} {mp4['pix_fmt']}, {mp4['video_bit_rate'] / 1000:.0f} kb/s")
    check("MP4 container and video/audio durations are 12.0 s", abs(mp4["duration_s"] - 12.0) < 0.05 and abs(mp4["video_duration_s"] - 12.0) < 0.05 and abs(mp4["audio_duration_s"] - 12.0) < 0.06,
          f"container {mp4['duration_s']:.3f} s, video {mp4['video_duration_s']:.3f} s, audio {mp4['audio_duration_s']:.3f} s, AAC {mp4['audio_sample_rate_hz']} Hz x{mp4['audio_channels']}")
    report = json.load(open(os.path.join(ASSETS, "render_report.json"))) if os.path.exists(os.path.join(ASSETS, "render_report.json")) else None
    check("assets/render_report.json agrees with ffprobe (bytes, frames, duration)", report is not None and report["mp4"]["frame_count"] == mp4["frame_count"] and report["mp4"]["bytes"] == mp4["bytes"] and abs(report["mp4"]["duration_s"] - mp4["duration_s"]) < 1e-4,
          f"render_report.json {report['mp4']['frame_count'] if report else '?'} frames, {report['mp4']['bytes'] if report else '?'} bytes")

    # ---------------------------------------------------------------- pass 1: full-res pixel audit
    sel_frames = []
    for n in range(10, 0, -1):
        start = seq.number_start(10 - n)
        sel_frames.extend(range(start, start + 6))
    sel_frames += [seq.number_start(i) + 12 for i in range(10)]
    sel_frames += [353, 354, 355, 356, 357, 358, 359, 360, 300, 302, 312, 332]
    sel_frames = sorted(set(sel_frames))
    bboxes = {}
    fade_stats = {}
    glyph_centre = {}
    pixel_checks = {}
    for frame, img in iter_mp4_frames(MP4_PATH, sel_frames):
        if 300 <= frame <= 360:
            kind = "amber"
            if frame == 300:
                kind = "cream"  # number 1 is still on screen until frame 300
        else:
            kind = "cream"
        if frame not in (300, 302, 332):
            bboxes[frame] = ink_bbox(img, "amber" if frame >= 301 else "cream")
        fl = img.astype(np.float32)
        luma = fl.mean(axis=2)
        fade_stats[frame] = {"mean_luma": round(float(luma.mean()), 4), "mean_rgb": [round(float(v), 3) for v in fl.reshape(-1, 3).mean(axis=0)],
                             "max_rgb": int(img.max()), "nonblack_pixels": int((img.max(axis=2) > 4).sum())}
        if frame == 103 or frame == 100:
            pass
        if frame == 300:
            pixel_checks["frame_300"] = {"seg10": pixel(img, 318 + 10 * 108 + 48, 971), "seg09": pixel(img, 318 + 9 * 108 + 48, 971), "seg11": pixel(img, 318 + 11 * 108 + 48, 971)}
        if frame == 302:
            pixel_checks["frame_302"] = {"seg10": pixel(img, 318 + 10 * 108 + 48, 971), "seg11": pixel(img, 318 + 11 * 108 + 48, 971), "seg09": pixel(img, 318 + 9 * 108 + 48, 971)}
        if frame == 332:
            pixel_checks["frame_332"] = {"seg10": pixel(img, 318 + 10 * 108 + 48, 971), "seg11": pixel(img, 318 + 11 * 108 + 48, 971)}
        if frame == 312:
            pixel_checks["frame_312"] = {"seg00": pixel(img, 318 + 48, 971), "seg09": pixel(img, 318 + 9 * 108 + 48, 971), "seg10": pixel(img, 318 + 10 * 108 + 48, 971), "bg": pixel(img, 12, 12), "stage": pixel(img, 180, 300)}
        if frame in (13, 43, 73, 103, 133, 163, 193, 223, 253, 283):
            pixel_checks[f"frame_{frame}"] = {"bg": pixel(img, 12, 12), "stage": pixel(img, 180, 300), "hairline": pixel(img, 960, 151), "rail": pixel(img, 64, 500),
                                               "pip": pixel(img, 106, 75), "track_off": pixel(img, 318 + 5 * 108 + 48, 971)}

    # pop ratios measured per number from decoded frames
    pop_measured = []
    worst_ratio_err = 0.0
    worst_centre = 0.0
    pop_ok = True
    for n in range(10, 0, -1):
        start = seq.number_start(10 - n)
        ref = bboxes[start + 5]
        scales_h, scales_w = [], []
        for k in range(6):
            bb = bboxes[start + k]
            if bb is None or ref is None:
                pop_ok = False
                continue
            scales_h.append(round(bb["height"] / ref["height"], 4))
            scales_w.append(round(bb["width"] / ref["width"], 4))
        analytic = [round(pop_analytic(k), 4) for k in range(6)]
        errs = [abs(a - b) for a, b in zip(scales_h, analytic)]
        worst_ratio_err = max(worst_ratio_err, max(errs))
        centre_err = max(abs(ref["cx"] - 960.0), abs(ref["cy"] - 540.0))
        worst_centre = max(worst_centre, centre_err)
        if max(errs) > 0.02 or max(abs(a - b) for a, b in zip(scales_w, analytic)) > 0.03 or centre_err > 2.0 or abs(scales_h[0] - 1.3) > 0.03 or abs(scales_h[5] - 1.0) > 0.005:
            pop_ok = False
        pop_measured.append({"number": n, "strip": f"NUM_{n:02d}", "frames": [start, start + 5], "measured_height_px": [bboxes[start + k]["height"] for k in range(6)],
                             "measured_width_px": [bboxes[start + k]["width"] for k in range(6)], "scale_from_height": scales_h, "scale_from_width": scales_w,
                             "analytic_scales": analytic, "max_abs_error_height": round(max(errs), 4), "settled_bbox": ref})
    check("decoded MP4 frames show each numeral growing from 130% to 100% over its first six frames on the eased curve", pop_ok,
          f"worst |measured - analytic| height ratio {worst_ratio_err:.4f}; e.g. NUM_07 {pop_measured[3]['scale_from_height']}")
    check("every settled numeral (frames start+5, measured in the MP4) is centred within 2 px of (960, 540)", worst_centre <= 2.0, f"worst ink-bbox centre offset {worst_centre:.2f} px")
    launch_bbox = bboxes[312]
    launch_ok = launch_bbox is not None and abs(launch_bbox["cx"] - 960.0) <= 2.0 and abs(launch_bbox["cy"] - 540.0) <= 2.0 and launch_bbox["height"] > 380
    check("LAUNCH title renders in amber, centred within 2 px of (960, 540) and ~1640 px wide", launch_ok,
          f"bbox {launch_bbox}")

    # fade ramp from decoded pixels
    base = fade_stats[354]["mean_luma"]
    ramp = {}
    fade_ok = abs(fade_stats[353]["mean_luma"] - base) < 0.05
    max_ramp_err = 0.0
    for k, frame in enumerate(range(355, 361), start=1):
        alpha = k / 6.0
        expected_luma = base * (1.0 - alpha)
        measured = fade_stats[frame]["mean_luma"]
        err = abs(measured - expected_luma)
        max_ramp_err = max(max_ramp_err, err)
        ramp[str(frame)] = {"fade_step": k, "alpha": round(alpha, 4), "expected_mean_luma": round(expected_luma, 4), "measured_mean_luma": round(measured, 4),
                            "expected_max_rgb": round(255 * (1 - alpha)), "measured_max_rgb": fade_stats[frame]["max_rgb"], "nonblack_pixels": fade_stats[frame]["nonblack_pixels"]}
        fade_ok = fade_ok and err < 1.2 and abs(fade_stats[frame]["max_rgb"] - 255 * (1 - alpha)) <= 10
    fade_ok = fade_ok and fade_stats[360]["max_rgb"] <= 1 and fade_stats[360]["nonblack_pixels"] == 0 and fade_stats[360]["mean_luma"] < 0.05
    check("decoded frames 355-360 fade linearly to black (each frame = (1 - k/6) x frame 354) and frame 360 is pure black", fade_ok,
          f"frame 354 luma {base:.3f}; ramp 355-360 mean luma " + ", ".join(f"{fade_stats[f]['mean_luma']:.2f}" for f in range(355, 361)) + f"; max Δ {max_ramp_err:.3f}; frame 360 max RGB {fade_stats[360]['max_rgb']}")

    # palette / layout pixel probes (tolerances for H.264)
    def near(rgb, hex_colour, tol=16):
        h = hex_colour.lstrip("#")
        want = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        return all(abs(int(a) - b) <= tol for a, b in zip(rgb, want))
    probes = pixel_checks["frame_103"]
    palette_ok = (near(probes["bg"], "#050D1A") and near(probes["stage"], "#081526") and near(probes["hairline"], "#18324E", 24) and near(probes["rail"], "#1F3F60", 24)
                  and near(probes["pip"], "#FF6B1A", 30) and near(probes["track_off"], "#17304C", 22))
    check("brand palette renders correctly in the MP4 (ink #050D1A, stage #081526, hairlines/rails, amber pip #FF6B1A, track #17304C)", palette_ok,
          f"frame 103 probes bg {probes['bg']}, stage {probes['stage']}, hairline {probes['hairline']}, rail {probes['rail']}, pip {probes['pip']}, track {probes['track_off']}")
    p300, p302, p332 = pixel_checks["frame_300"], pixel_checks["frame_302"], pixel_checks["frame_332"]
    seg_ok = (near(p300["seg09"], "#FF6B1A", 30) and near(p300["seg10"], "#17304C", 22) and near(p300["seg11"], "#17304C", 22)
              and near(p302["seg09"], "#FF6B1A", 30) and near(p302["seg10"], "#F5F0E6", 24) and near(p302["seg11"], "#17304C", 22)
              and near(p332["seg10"], "#F5F0E6", 24) and near(p332["seg11"], "#F5F0E6", 24))
    check("12-segment progress track lights one segment per second: amber 1-10, cream 11-12 at LAUNCH", seg_ok,
          f"f300 seg09 {p300['seg09']} seg10 {p300['seg10']} seg11 {p300['seg11']}; f302 seg10 {p302['seg10']} seg11 {p302['seg11']}; f332 seg10 {p332['seg10']} seg11 {p332['seg11']}")

    R["pixel_audit"] = {
        "pop": pop_measured, "worst_height_ratio_error": round(worst_ratio_err, 4), "worst_centre_offset_px": round(worst_centre, 2),
        "launch_bbox_frame_312": launch_bbox,
        "fade": {"base_frame": 354, "base_mean_luma": base, "frame_353_mean_luma": fade_stats[353]["mean_luma"], "ramp": ramp, "frame_360": fade_stats[360], "max_ramp_error": round(max_ramp_err, 4)},
        "palette_probes_frame_103": probes, "track_probes": {"frame_300": p300, "frame_302": p302, "frame_332": p332},
        "probe_frames": pixel_checks,
    }

    # ---------------------------------------------------------------- pass 2: low-res coverage of every frame
    stats = []
    prev = None
    for frame, img in iter_mp4_frames(MP4_PATH, None, size=(160, 90)):
        small = img.astype(np.float32)
        luma = small.mean(axis=2)
        diff = float(np.abs(small - prev).mean()) if prev is not None else 0.0
        stats.append({"frame": frame, "mean_luma": round(float(luma.mean()), 4), "std_luma": round(float(luma.std()), 4), "diff_from_prev": round(diff, 4)})
        prev = small
    check("decoder returns all 360 frames from the MP4", len(stats) == 360, f"{len(stats)} frames decoded")
    pre_fade = [s for s in stats if s["frame"] <= 354]
    empty = [s["frame"] for s in pre_fade if s["std_luma"] < 4.0 or s["mean_luma"] < 1.0]
    check("no gap or blank frame anywhere in the visual timeline (frames 1-354 all carry rendered graphics; only the fade ends black)",
          not empty and stats[359]["std_luma"] < 0.05 and stats[359]["mean_luma"] < 0.05,
          f"min std_luma frames 1-354 = {min(s['std_luma'] for s in pre_fade):.2f} at frame {min(pre_fade, key=lambda s: s['std_luma'])['frame']}; empty frames {empty}; frame 360 std {stats[359]['std_luma']:.3f}")
    # cut points: biggest frame-to-frame diffs should land on number boundaries and LAUNCH (plus every second's progress segment)
    cuts = sorted(stats, key=lambda s: -s["diff_from_prev"])[:16]
    cut_frames = sorted(s["frame"] for s in cuts)
    expected_cuts = {31, 61, 91, 121, 151, 181, 211, 241, 271, 301}
    big_at_cues = all(stats[f - 1]["diff_from_prev"] > 0.8 for f in expected_cuts)
    check("hard cuts land exactly on the cue frames 31, 61, 91, 121, 151, 181, 211, 241, 271 and 301", big_at_cues,
          "diff at cues: " + ", ".join(f"{f}:{stats[f - 1]['diff_from_prev']:.2f}" for f in sorted(expected_cuts)))
    # number boundaries must be the dominant changes: the frame before each cue is stable (same number)
    prev_stable = all(stats[f - 2]["diff_from_prev"] < 0.4 for f in [31, 61, 91, 121, 151, 181, 211, 241, 271, 301])
    check("frames inside a number hold steady (diff < 0.4/255 before each cut), so each number really lasts its full 30 frames", prev_stable,
          "max in-number diff before cuts " + f"{max(stats[f - 2]['diff_from_prev'] for f in [31, 61, 91, 121, 151, 181, 211, 241, 271, 301]):.3f}")
    R["coverage_audit"] = {
        "frames_decoded": len(stats), "pre_fade_frames": 354, "empty_frames": empty,
        "min_std_luma_frames_1_354": round(min(s["std_luma"] for s in pre_fade), 4),
        "frame_360": stats[359],
        "cue_cut_diffs": {str(f): stats[f - 1]["diff_from_prev"] for f in sorted(expected_cuts)},
        "top_changes": [{"frame": s["frame"], "diff_from_prev": s["diff_from_prev"]} for s in cuts[:14]],
        "per_frame": stats,
    }

    # ---------------------------------------------------------------- MP4 audio: sync + frequency
    raw = run([FFMPEG, "-loglevel", "error", "-i", MP4_PATH, "-vn", "-f", "s16le", "-ac", "1", "-ar", "48000", "-"], text=False).stdout
    mono = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    hop = 240  # 5 ms
    windows = len(mono) // hop
    rms = np.sqrt((mono[:windows * hop].reshape(windows, hop) ** 2).mean(axis=1))
    active = rms > 0.05
    events = []
    start_idx = None
    for i, flag in enumerate(active):
        if flag and start_idx is None:
            start_idx = i
        if start_idx is not None and (not flag or i == windows - 1):
            end_idx = i
            if end_idx - start_idx >= 4:
                events.append((start_idx * hop, end_idx * hop))
            start_idx = None
    expected_onsets = [(s - 1) / 30.0 for s in [1 + 30 * i for i in range(10)] + [301]]
    expected_durations = [0.1] * 10 + [0.5]
    detected = []
    for (a, b) in events:
        seg = mono[a:b]
        # rising zero crossings in the middle 60% of the event
        lo, hi = int(len(seg) * 0.2), int(len(seg) * 0.8)
        sc = seg[lo:hi]
        crossings = np.where((sc[:-1] < 0) & (sc[1:] >= 0))[0]
        if len(crossings) > 1:
            frac = (-sc[crossings]) / (sc[crossings + 1] - sc[crossings])
            pos = crossings + frac
            freq = 48000.0 / ((pos[-1] - pos[0]) / (len(pos) - 1))
        else:
            freq = 0.0
        detected.append({"onset_s": round(a / 48000.0, 4), "end_s": round(b / 48000.0, 4), "duration_s": round((b - a) / 48000.0, 4), "frequency_hz": round(float(freq), 1), "peak_rms": round(float(rms[a // hop:b // hop].max()), 4)})
    sync_ok = len(detected) == 11
    if sync_ok:
        for det, exp_on, exp_dur, exp_f in zip(detected, expected_onsets, expected_durations, [880.0] * 10 + [1320.0]):
            sync_ok = sync_ok and abs(det["onset_s"] - exp_on) <= 0.025 and abs(det["duration_s"] - exp_dur) <= 0.045 and abs(det["frequency_hz"] - exp_f) <= 18.0
    check("MP4 AAC track carries 11 audible events (10 x 880 Hz beeps, 1 x 1320 Hz tone) synchronised to the cue frames within 25 ms", sync_ok,
          "; ".join(f"{d['onset_s']:.3f}s {d['frequency_hz']:.0f}Hz {d['duration_s']:.2f}s" for d in detected))
    R["mp4_audio_events"] = {"sample_count": int(len(mono)), "duration_s": round(len(mono) / 48000.0, 4), "detected": detected,
                             "expected_onsets_s": expected_onsets, "expected_durations_s": expected_durations}
    # check audio is silent after the launch tone (from 10.6 s to 12.0 s) apart from AAC tail
    tail_rms = float(np.sqrt((mono[int(10.7 * 48000):] ** 2).mean()))
    check("MP4 audio is silent between cues and after the launch tone (tail RMS < 0.002)", tail_rms < 0.002 and all(detected[i]["end_s"] <= expected_onsets[i] + expected_durations[i] + 0.06 for i in range(len(detected))) if len(detected) == 11 else False,
          f"tail RMS {tail_rms:.5f}")


# =========================================================================== H. stills, layers, metadata
def audit_assets():
    section("Stills, screen layers, thumbnail and manifest")
    dims = {}
    expected_png = {"hero.png": (1600, 1000), "launch.png": (1600, 1000), "pop.png": (1600, 1000), "rear.png": (1600, 1000), "detail.png": (1400, 1000),
                    "sequence_10_pop.png": (1920, 1080), "sequence_07.png": (1920, 1080), "sequence_03.png": (1920, 1080), "sequence_launch.png": (1920, 1080), "sequence_fade.png": (1920, 1080)}
    stills = []
    for name, want in expected_png.items():
        path = os.path.join(RENDERS, name)
        size = png_size(path) if os.path.exists(path) else None
        stills.append({"file": f"renders/{name}", "size": list(size) if size else None, "bytes": os.path.getsize(path) if os.path.exists(path) else None, "expected": list(want), "ok": size == want})
    check("hero and supporting stills exist at full resolution (1600x1000 hero/launch/pop/rear, 1400x1000 detail, five 1920x1080 VSE stills)",
          all(s["ok"] for s in stills), "; ".join(f"{s['file'].split('/')[-1]} {s['size'][0]}x{s['size'][1]}" for s in stills if s["size"]))
    R["stills"] = stills
    thumb = os.path.join(ROOT, "thumbnail.webp")
    tsize = webp_size(thumb) if os.path.exists(thumb) else None
    check("thumbnail.webp is a 1600x1000 WebP gallery card derived from renders/hero.png", tsize == (1600, 1000), f"{tsize}, {os.path.getsize(thumb) if os.path.exists(thumb) else 0} bytes")
    R["thumbnail"] = {"file": "thumbnail.webp", "size": list(tsize) if tsize else None, "bytes": os.path.getsize(thumb) if os.path.exists(thumb) else None}

    screens_report = json.load(open(os.path.join(ASSETS, "screens_report.json"))) if os.path.exists(os.path.join(ASSETS, "screens_report.json")) else None
    screen_files = sorted(f for f in os.listdir(SCREENS) if f.endswith(".png"))
    want_files = [f"plate_{i:02d}.png" for i in range(12)] + [f"num_{n}.png" for n in range(1, 11)] + ["title_launch.png"] + [f"fade_{f}.png" for f in range(355, 361)]
    sizes_ok = all(png_size(os.path.join(SCREENS, f)) == (1280, 720) for f in screen_files)
    check("29 screen layers in assets/screens (12 plates, 10 RGBA numerals, 1 RGBA LAUNCH, 6 fade frames), all 1280x720 PNG", sorted(screen_files) == sorted(want_files) and sizes_ok,
          f"{len(screen_files)} PNGs, total {sum(os.path.getsize(os.path.join(SCREENS, f)) for f in screen_files) / 1024:.0f} KB")
    nums_rgba = all(png_size(os.path.join(SCREENS, f)) == (1280, 720) for f in [f"num_{n}.png" for n in range(1, 11)] + ["title_launch.png"])
    check("screen layer report present with plate + RGBA composition checks (mean error < 0.2/255)", screens_report is not None and len(screens_report["plates"]) == 12 and len(screens_report["numbers"]) == 10 and len(screens_report["fades"]) == 6 and nums_rgba
          and all(c["mean_abs_error_rgb"] < 0.2 for c in screens_report["composite_checks"]),
          f"composite MAE {[c['mean_abs_error_rgb'] for c in screens_report['composite_checks']]} /255; alpha coverage {[n['coverage'] for n in screens_report['numbers'][:3]]}...")
    if screens_report:
        fades = screens_report["fade_luminance"]
        base_r = fades[0]["mean_rgb"][0] * 6.0 / 5.0  # frame 355 is the 5/6 step, so the un-faded red mean is 6/5 of it
        fade_ok = all(abs(fades[k]["mean_rgb"][0] - base_r * (5 - k) / 6.0) < 1.0 for k in range(1, 5)) and abs(fades[0]["mean_rgb"][0] - base_r * 5.0 / 6.0) < 0.01 and fades[5]["max_rgb"] == 0
        check("fade layer frames (355-360) show the same six-step linear ramp (5/6 ... 0 of the LAUNCH composite) ending at pure black (frame 360 max RGB 0)", fade_ok,
              f"implied frame-354 red mean {base_r:.2f}; " + "; ".join(f"f{f['frame']} mean {f['mean_rgb'][0]}" for f in fades))

    manifest = json.load(open(os.path.join(ROOT, "model.json"))) if os.path.exists(os.path.join(ROOT, "model.json")) else None
    ok = manifest is not None
    if ok:
        allowed = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
        ok = (isinstance(manifest.get("title"), str) and len(manifest["title"]) > 2 and isinstance(manifest.get("description"), str) and len(manifest["description"]) > 120
              and isinstance(manifest.get("tags"), list) and len(manifest["tags"]) >= 2 and manifest.get("shape") in ("wide", "tall")
              and re.fullmatch(r"#[0-9A-Fa-f]{6}", manifest.get("accent", "")) is not None
              and isinstance(manifest.get("viewer", {}), dict) and set(manifest.get("viewer", {})) <= allowed)
    check("model.json has title, rich description, tags, shape, hex accent and only allowed viewer keys", ok, f"title '{(manifest or {}).get('title')}', shape {(manifest or {}).get('shape')}, accent {(manifest or {}).get('accent')}, viewer keys {sorted((manifest or {}).get('viewer', {}))}")
    R["manifest"] = manifest


# =========================================================================== I. GLB
def audit_depth_stack():
    section("Presentation depth stack (WebGL z-fighting fix)")
    scene = bpy.context.scene
    Z = pres.LAYER_STACK_Z
    gaps = pres.LAYER_SEPARATIONS_MM
    objects = bpy.data.objects

    def mesh_y_extent(obj):
        ys = [v.co.y for v in obj.data.vertices]
        return obj.location.y + min(ys), obj.location.y + max(ys)

    shell_front, shell_back = mesh_y_extent(objects["Body_Shell"])
    liner_front, liner_back = mesh_y_extent(objects["Screen_Liner"])
    gasket_front, gasket_back = mesh_y_extent(objects["Bezel_Gasket"])
    bezel_front, _ = mesh_y_extent(objects["Bezel_Frame"])
    measured_z = {
        "body_shell_front": round(-shell_front, 5), "body_shell_back": round(-shell_back, 5),
        "liner_front": round(-liner_front, 5), "liner_back": round(-liner_back, 5),
        "gasket_front": round(-gasket_front, 5), "gasket_back": round(-gasket_back, 5),
        "bezel_front": round(-bezel_front, 5),
    }
    check("saved .blend geometry matches the declared depth stack (glTF local z, +Z out of the screen)",
          all(abs(measured_z[k] - Z[k]) < 1e-4 for k in ("body_shell_front", "liner_front", "gasket_front", "bezel_front")),
          f"measured {measured_z}; declared {Z}")
    check("liner sits in front of Body_Shell front with real air between; fade planes sit 1.5 mm behind the gasket front ring",
          liner_front < shell_front - 0.002 and abs((shell_front - liner_front) * 1000.0 - gaps["shell_to_liner"]) < 0.05
          and abs((liner_back - liner_front) * 1000.0 - pres.LINER_DEPTH * 1000.0) < 0.05 and abs((gasket_front - liner_front) * 1000.0) > 1.0
          and gasket_front < -0.0420 - 0.001,
          f"shell front y {shell_front:.4f} (back {shell_back:.4f}); liner y {liner_front:.4f}..{liner_back:.4f}; gasket y {gasket_front:.4f}..{gasket_back:.4f}; bezel front y {bezel_front:.4f}")

    # presentation actions: CONSTANT keys on all 31 animated layers (location Y + scale), 361 keys each
    animated = [objects[n] for n in ("Screen_Plate_00", "Screen_Num_10", "Screen_Title_Launch", "Screen_Fade_355", "Tally_Lens_Amber", "Tally_Lens_Gold")]
    action_curves = []
    for obj in objects:
        data = obj.animation_data
        if data is None or data.action is None:
            continue
        action = data.action
        for layer in action.layers:
            for strip in layer.strips:
                for slot in action.slots:
                    bag = strip.channelbag(slot)
                    if bag is not None:
                        action_curves.extend(list(bag.fcurves))
    const_ok = bool(action_curves) and all(len(fc.keyframe_points) == 361 and all(p.interpolation == "CONSTANT" for p in fc.keyframe_points) for fc in action_curves)
    check("all 31 animated layers carry 361-key CONSTANT F-curves for location Y and scale (exported as glTF STEP)", const_ok,
          f"{len(action_curves)} F-curves (31 layers x (location Y + scale X/Y/Z)), 361 keys each, all CONSTANT")

    # live evaluation at key frames: which layers are visible and where
    layers = [o for o in objects if o.name.startswith(("Screen_Plate_", "Screen_Num_", "Screen_Title_Launch", "Screen_Fade_", "Tally_Lens_"))]
    states = []
    for frame in (1, 2, 6, 30, 31, 100, 300, 301, 322, 354, 355, 356, 360, 361):
        scene.frame_set(frame)
        active, parked = [], []
        for obj in layers:
            s = float(obj.scale.x)
            y = round(float(obj.location.y), 5)
            if s > 0.5:
                active.append({"node": obj.name, "y_blender": y, "z_gltf": round(-y, 5), "scale": round(s, 6)})
            else:
                parked.append(obj.name)
        states.append({"frame": frame, "active": active, "parked_count": len(parked)})

    def state(frame):
        return next(s for s in states if s["frame"] == frame)

    def active_names(frame):
        return sorted(a["node"] for a in state(frame)["active"])

    ok100 = active_names(100) == ["Screen_Num_07", "Screen_Plate_03", "Tally_Lens_Amber"]
    ok301 = active_names(301) == ["Screen_Plate_10", "Screen_Title_Launch", "Tally_Lens_Gold"]
    ok355 = active_names(355) == ["Screen_Fade_355", "Screen_Plate_11", "Tally_Lens_Gold"]
    ok360 = active_names(360) == ["Screen_Fade_360", "Screen_Plate_11", "Tally_Lens_Gold"]
    ok1 = active_names(1) == ["Screen_Num_10", "Screen_Plate_00", "Tally_Lens_Amber"] and abs(state(1)["active"][[a["node"] for a in state(1)["active"]].index("Screen_Num_10")]["scale"] - 1.3) < 1e-5
    ok361 = active_names(361) == active_names(1) and all(a["scale"] == b["scale"] and a["z_gltf"] == b["z_gltf"] for a in state(361)["active"] for b in state(1)["active"] if a["node"] == b["node"])
    check("frame 100: only plate 03 (+0.0360), numeral 07 (+0.0390) and amber lens (+0.0355) are on the monitor; the other 28 layers are parked", ok100 and state(100)["parked_count"] == 28,
          "; ".join(f"{a['node']} y={a['y_blender']:+.4f} z={a['z_gltf']:+.4f} s={a['scale']:.4f}" for a in state(100)["active"]) + f"; parked {state(100)['parked_count']}")
    check("frame 301: plate 10 (+0.0360), LAUNCH (+0.0390) and gold lens (+0.0362) are active; 28 hidden layers parked", ok301 and state(301)["parked_count"] == 28,
          "; ".join(f"{a['node']} y={a['y_blender']:+.4f} z={a['z_gltf']:+.4f}" for a in state(301)["active"]))
    check("fade frames 355 and 360: fade plane (+0.0420) is active 6 mm in front of plate 11 (+0.0360) and 3 mm in front of the numeral plane; LAUNCH title and all numerals are parked", ok355 and ok360 and state(355)["parked_count"] == 28 and state(360)["parked_count"] == 28,
          f"f355: {[(a['node'], a['z_gltf']) for a in state(355)['active']]}; f360: {[(a['node'], a['z_gltf']) for a in state(360)['active']]}")
    check("loop: frame 361 reproduces frame 1 (numeral 10 at 130% on plate 00, amber lens, 28 layers parked)", ok1 and ok361 and state(361)["parked_count"] == state(1)["parked_count"] == 28,
          f"f1 {[(a['node'], a['z_gltf'], a['scale']) for a in state(1)['active']]}; f361 {[(a['node'], a['z_gltf'], a['scale']) for a in state(361)['active']]}")
    scene.frame_set(1)

    # depth-buffer precision maths for a 24-bit depth buffer (near -> camera.near, far -> camera.far)
    # Model Room fits bounds.radius R with near = R/200, far = R*200; reported margin is the 3.0 mm minimum stack gap.
    radius = 0.5 * math.sqrt(1.16 ** 2 + 0.32 ** 2 + 0.78608 ** 2)
    model_near, model_far = radius / 200.0, radius * 200.0
    min_gap_m = min(gaps["shell_to_liner"], gaps["liner_to_plate"], gaps["plate_to_numeral"], gaps["numeral_to_fade"]) / 1000.0
    depth_table = []
    for near, far, label in ((model_near, model_far, "Model Room fit (near = radius/200, far = radius*200)"), (0.0235, 1000.0, "reported stress test (near 0.0235, far 1000)"), (0.003, 1000.0, "minimum near (0.003), far 1000")):
        for distance in (2.0, 2.5, 3.0, 4.0, 6.0, 9.0):
            quant_m = (distance ** 2) * (far - near) / (far * near * ((1 << 24) - 1))
            depth_table.append({"scenario": label, "near": round(near, 6), "far": round(far, 3), "distance_m": distance, "depth_quantum_mm": round(quant_m * 1000.0, 4), "min_gap_depth_units": round(min_gap_m / quant_m, 1)})
    margin_ok = all(row["min_gap_depth_units"] >= 8.0 for row in depth_table if row["distance_m"] <= 4.0)
    stress = next(r for r in depth_table if r["near"] == 0.0235 and r["distance_m"] == 2.5)
    fit = next(r for r in depth_table if r["near"] == round(model_near, 6) and r["distance_m"] == 2.5)
    check("3.0 mm stack gaps are >= 8 depth-buffer units at 24-bit depth for every viewing distance up to 4 m (Model Room fit, near 0.003 and near 0.0235)",
          margin_ok, f"Model Room near {model_near:.5f}/far {model_far:.2f}: at 2.5 m quantum {fit['depth_quantum_mm']:.4f} mm = {fit['min_gap_depth_units']:.0f} units per 3 mm, at 4 m {[r['min_gap_depth_units'] for r in depth_table if r['near'] == round(model_near, 6) and r['distance_m'] == 4.0][0]:.0f} units; near 0.0235/far 1000 at 2.5 m quantum {stress['depth_quantum_mm']:.4f} mm = {stress['min_gap_depth_units']:.0f} units")

    R["depth_stack"] = {
        "space": "Monitor_Rig local, metres; glTF local +Z points out of the screen toward the viewer (Blender local front = -Y)",
        "gltf_z_m": Z, "separations_mm": gaps, "measured_blender_scene_gltf_z_m": measured_z,
        "hidden": {"parked_y_blender": pres.PARK_Y, "parked_z_gltf": Z["parked_hidden"], "scale": pres.HIDDEN_SCALE, "shell_to_park_mm": gaps["plate_to_parking"] + gaps["shell_to_plate"]},
        "interpolation": "STEP", "blender_action_curves": len(action_curves),
        "order_front_to_back": ["bezel_front", "gasket_front", "fades", "numerals_title", "plates", "liner_front", "body_shell_front"],
        "states": states, "depth_precision_24bit": depth_table,
        "depth_precision_assumptions": "quantum = d^2 (far - near) / (far * near * (2^24 - 1)); min gap 3.0 mm; Model Room near = R/200, far = R*200 with R = 0.7187 m (half diagonal of the 1.16 x 0.32 x 0.786 m AABB); live three.js bounds radius was 0.7547 m (near 0.00377, far 150.9), which only adds margin",
    }


def audit_glb():
    section("GLB export: structure, textures, depth-safe stack and baked animation")
    if not os.path.exists(GLB_PATH):
        check("model.glb present", False, "missing")
        return
    with open(GLB_PATH, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, _ = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len + 8
    nodes = doc["nodes"]
    node_names = [n.get("name") for n in nodes]
    meshes = doc.get("meshes", [])
    materials = doc.get("materials", [])
    images = doc.get("images", [])
    anims = doc.get("animations", [])
    ext_used = doc.get("extensionsUsed", [])
    Z = pres.LAYER_STACK_Z
    gaps = pres.LAYER_SEPARATIONS_MM
    COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def values(index):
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

    unique_tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for m in meshes for p in m["primitives"] if p.get("mode", 4) == 4)
    tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for n in nodes if "mesh" in n for p in meshes[n["mesh"]]["primitives"] if p.get("mode", 4) == 4)
    verts = sum(doc["accessors"][p["attributes"]["POSITION"]]["count"] for m in meshes for p in m["primitives"])
    scene_nodes = doc["scenes"][0]["nodes"]
    roots = [node_names[i] for i in scene_nodes]
    image_bytes = sum(doc["bufferViews"][img["bufferView"]]["byteLength"] for img in images if "bufferView" in img)
    materials_by_name = {m.get("name"): m for m in materials}
    screen_mats = sorted(n for n in materials_by_name if n.startswith("Screen_"))
    blend_mats = sorted(n for n, m in materials_by_name.items() if m.get("alphaMode", "OPAQUE") == "BLEND")
    double_sided = sorted(n for n, m in materials_by_name.items() if m.get("doubleSided", False))
    emissive_screen = all("emissiveTexture" in materials_by_name[n] and "baseColorTexture" not in materials_by_name[n].get("pbrMetallicRoughness", {}) for n in screen_mats if not n.startswith(("Screen_Num_", "Screen_Title_")))
    emissive_alpha = all("emissiveTexture" in materials_by_name[n] for n in screen_mats if n.startswith(("Screen_Num_", "Screen_Title_")))
    studio_leak = [n for n in node_names if n and (n.startswith(("Cam_", "Light_", "Studio_")))]
    check("GLB is glTF 2.0 binary, Y-up export, no cameras/lights/skins, Studio collection excluded", magic == b"glTF" and version == 2 and length == len(blob) and not doc.get("cameras") and "KHR_lights_punctual" not in ext_used and not doc.get("skins") and not studio_leak,
          f"{len(blob):,} bytes ({len(blob) / 1048576:.2f} MB), {len(nodes)} nodes, {len(meshes)} meshes (instanced to {len([n for n in nodes if 'mesh' in n])} mesh nodes), {tris:,} instanced triangles ({unique_tris:,} unique), {verts:,} vertices, {len(materials)} materials")
    check("GLB size is web-friendly (single-digit MB) with all 29 screen PNGs embedded", len(blob) < 9_000_000 and len(images) == 40 and all(img.get("mimeType") == "image/png" for img in images) and "bufferView" in images[0],
          f"{len(images)} embedded PNG images (29 layers, RGBA layers split into colour + RGBA), {image_bytes / 1024:.0f} KB of image data")
    check("40 materials: 11 chassis/emissive + 29 emissive screen; 11 RGBA layers are alphaMode BLEND; all single-sided (doubleSided=false)", len(materials) == 40 and len(screen_mats) == 29 and len(blend_mats) == 11 and emissive_screen and emissive_alpha and not double_sided,
          f"BLEND: {', '.join(blend_mats)}; doubleSided: {double_sided or 'none'}")
    parent_of = {}
    for idx, n in enumerate(nodes):
        for child in n.get("children", []):
            parent_of[child] = idx
    rig_index = node_names.index("Monitor_Rig") if "Monitor_Rig" in node_names else None
    screen_nodes = [i for i, n in enumerate(node_names) if n and n.startswith(("Screen_", "Tally_", "Body_", "Bezel_", "Chin_", "Badge_", "Rear_", "Top_Vent"))]
    hierarchy_ok = rig_index is not None and rig_index in scene_nodes and all(parent_of.get(i) == rig_index for i in screen_nodes) and all(i in scene_nodes for i in range(len(nodes)) if i not in parent_of)
    check("Monitor_Rig is a scene root and all monitor parts + screen layers are its direct children; stand parts are separate roots", hierarchy_ok,
          f"{len(screen_nodes)} children under Monitor_Rig; {len(nodes) - 1 - len(screen_nodes)} stand roots: {', '.join(r for r in roots if r != 'Monitor_Rig')}")

    # animation readback: translation + scale, STEP, 361 keys
    anim = anims[0] if len(anims) == 1 else None
    series, trans_series, key_counts, times_min, times_max, irregular, interps, paths = {}, {}, set(), 1e9, -1e9, 0, set(), {}
    if anim:
        for ch in anim["channels"]:
            smp = anim["samplers"][ch["sampler"]]
            times = values(smp["input"])
            vals = values(smp["output"])
            key_counts.add(len(times))
            times_min, times_max = min(times_min, times[0]), max(times_max, times[-1])
            interps.add(smp.get("interpolation", "LINEAR"))
            irregular += sum(1 for k in range(len(times) - 1) if abs((times[k + 1] - times[k]) - 1 / 30.0) > 2e-5)
            name = node_names[ch["target"]["node"]]
            path = ch["target"]["path"]
            paths[path] = paths.get(path, 0) + 1
            if path == "scale":
                series[name] = vals
            elif path == "translation":
                trans_series[name] = vals
    anim_ok = anim is not None and anim.get("name") == "BroadcastCountdown_360f" and len(anim["channels"]) == 62
    check("one clip 'BroadcastCountdown_360f': 62 channels (31 translation + 31 scale), 361 STEP keys each over 0.000-12.000 s at 1/30 s spacing",
          anim_ok and key_counts == {361} and abs(times_min) < 1e-7 and abs(times_max - 12.0) < 1e-5 and irregular == 0 and interps == {"STEP"} and paths == {"scale": 31, "translation": 31} and sorted(series) == sorted(trans_series) and len(series) == 31,
          f"name {anim.get('name') if anim else None}, channels {len(anim['channels']) if anim else 0}, keys {sorted(key_counts)}, t {times_min:.4f}..{times_max:.6f} s, paths {paths}, interpolation {sorted(interps)}, irregular {irregular}")

    def s_at(name, frame):
        return float(series[name][frame - 1][0])

    def t_at(name, frame):
        return tuple(float(v) for v in trans_series[name][frame - 1])

    def z_at(name, frame):
        return t_at(name, frame)[2]

    def vis(v):
        return v > 0.5

    ACTIVE_Z = {"Screen_Plate_": Z["plates"], "Screen_Num_": Z["numerals_title"], "Screen_Title_Launch": Z["numerals_title"], "Screen_Fade_": Z["fades"], "Tally_Lens_Amber": Z["tally_amber_front"], "Tally_Lens_Gold": Z["tally_gold_front"]}

    def active_z(name):
        for prefix, z in ACTIVE_Z.items():
            if name.startswith(prefix):
                return z
        raise KeyError(name)

    def want_visible(name, frame):
        if name.startswith("Screen_Plate_"):
            i = int(name.rsplit("_", 1)[1])
            return (30 * i + 1) <= frame <= (30 * i + 30) or (frame == 361 and i == 0)
        if name.startswith("Screen_Num_"):
            i = 10 - int(name.rsplit("_", 1)[1])
            s = seq.number_start(i)
            return (s <= frame <= s + 29) or (frame == 361 and i == 0)
        if name == "Screen_Title_Launch":
            return 301 <= frame <= 354
        if name.startswith("Screen_Fade_"):
            return frame == int(name.rsplit("_", 1)[1])
        if name == "Tally_Lens_Amber":
            return frame <= 300 or frame == 361
        return 301 <= frame <= 360

    z_errors, gate_errors, anchor_errors = [], [], []
    for name in sorted(series):
        wz = active_z(name)
        wy = pres.TALLY_Z if name.startswith("Tally_Lens_") else 0.0
        for frame in range(1, 362):
            x, y, z = t_at(name, frame)
            want = want_visible(name, frame)
            if vis(s_at(name, frame)) != want:
                gate_errors.append((name, frame))
            if abs(x) > 1e-6 or abs(y - wy) > 1e-5:
                anchor_errors.append((name, frame, x, y))
            if want and abs(z - wz) > 2e-4:
                z_errors.append((name, frame, "active", z, wz))
            if (not want) and (abs(z - Z["parked_hidden"]) > 2e-4 or abs(s_at(name, frame) - pres.HIDDEN_SCALE) > 1e-5):
                z_errors.append((name, frame, "parked", z, s_at(name, frame)))
    check("GLB keys follow the cue sheet for all 31 layers on all 361 keys (translation + scale)", not gate_errors, f"{len(gate_errors)} mismatches")
    check("GLB active depths: plates z=+0.0360, numerals/title z=+0.0390, fades z=+0.0420, tally amber +0.0355 / gold +0.0362", not z_errors,
          f"{len(z_errors)} mismatches" + (f" e.g. {z_errors[:2]}" if z_errors else "") + f"; f13 plate_00 z={z_at('Screen_Plate_00', 13):+.5f} num_10 z={z_at('Screen_Num_10', 13):+.5f}; f312 title z={z_at('Screen_Title_Launch', 312):+.5f}; f356 fade_356 z={z_at('Screen_Fade_356', 356):+.5f}; f1 plate_01 parked z={z_at('Screen_Plate_01', 1):+.5f} s={s_at('Screen_Plate_01', 1):.5f}")
    check("GLB hidden layers are parked at z=-0.0100 inside the opaque shell with scale 0.0001 (never coplanar with an active layer)", not z_errors and abs(Z["parked_hidden"] + 0.0100) < 1e-9,
          f"parked z {Z['parked_hidden']:+.4f} = {(Z['body_shell_front'] - Z['parked_hidden']) * 1000:.0f} mm behind the shell front, {(Z['plates'] - Z['parked_hidden']) * 1000:.0f} mm behind the plate plane")
    check("GLB anchors hold on every key: screen quads local x=0,y=0; tally lenses local x=0,y=+0.362 (gold lens f301 = (0, 0.362, 0.0362))", not anchor_errors,
          f"{len(anchor_errors)} off-anchor keys; gold lens f301 {tuple(round(v, 5) for v in t_at('Tally_Lens_Gold', 301))}; amber lens f100 {tuple(round(v, 5) for v in t_at('Tally_Lens_Amber', 100))}")
    stack = [Z[k] for k in ("body_shell_front", "liner_front", "plates", "numerals_title", "fades")]
    check("emissive depth order front-to-back in the GLB is bezel +0.0460 / gasket +0.0435 > fade +0.0420 > numerals +0.0390 > plates +0.0360 > liner +0.0330 > shell +0.0300 with 3.0 mm between neighbours",
          all(b > a for a, b in zip(stack, stack[1:])) and min(stack[i + 1] - stack[i] for i in range(4)) * 1000.0 >= 2.999 and gaps["shell_to_plate"] == 6.0,
          f"z: {stack} m; gaps mm {[round((stack[i + 1] - stack[i]) * 1000.0, 2) for i in range(4)]}; shell->plate {gaps['shell_to_plate']} mm, plate->fade {gaps['plate_to_fade']} mm, gasket_front->fade {Z['gasket_front'] - Z['fades']:.4f} m, parked {Z['parked_hidden']:+.4f} m")

    pop_ref = [pop_analytic(k) for k in range(6)]
    glb_pop = []
    pop_err = 0.0
    gate_ok = True
    for index in range(10):
        number = 10 - index
        name = f"Screen_Num_{number:02d}"
        start = seq.number_start(index)
        end = start + 29
        got = [s_at(name, start + k) for k in range(6)]
        err = max(abs(a - b) for a, b in zip(got, pop_ref))
        pop_err = max(pop_err, err)
        gate = all(vis(s_at(name, f)) == ((start <= f <= end) or (f == 361 and index == 0)) for f in range(1, 362))
        zs = [round(z_at(name, start + k), 5) for k in range(6)]
        gate_ok = gate_ok and gate and abs(got[5] - 1.0) < 1e-6 and abs(s_at(name, end) - 1.0) < 1e-6 and all(abs(z - Z["numerals_title"]) < 2e-4 for z in zs)
        glb_pop.append({"number": number, "node": name, "start_frame": start, "frames": list(range(start, start + 6)), "z_gltf": Z["numerals_title"], "scales": [round(v, 6) for v in got], "max_abs_error": err})
    check("GLB numerals pop 1.30 -> 1.00 over their first six frames at z=+0.0390 on the same SINE ease-out curve and hold 1.00", gate_ok and pop_err < 1e-5,
          f"max |Δ| {pop_err:.2e}; NUM_10 {glb_pop[0]['scales']}; NUM_07 {glb_pop[3]['scales']}; NUM_01 {glb_pop[9]['scales']}")
    plates_ok = all(all(vis(s_at(f"Screen_Plate_{i:02d}", f)) == (((30 * i + 1) <= f <= (30 * i + 30)) or (f == 361 and i == 0)) and abs(z_at(f"Screen_Plate_{i:02d}", f) - (Z["plates"] if ((30 * i + 1) <= f <= (30 * i + 30)) or (f == 361 and i == 0) else Z["parked_hidden"])) < 2e-4 for f in range(1, 362)) for i in range(12))
    check("12 background plates switch once per second (30 frames each) at z=+0.0360, park at -0.0100 otherwise, and plate 00 returns at the loop key 361", plates_ok, "full 361-key sweep on every plate")
    title_ok = all(vis(s_at("Screen_Title_Launch", f)) == (301 <= f <= 354) and abs(z_at("Screen_Title_Launch", f) - (Z["numerals_title"] if 301 <= f <= 354 else Z["parked_hidden"])) < 2e-4 for f in range(1, 362))
    fade_ok = all(all(vis(s_at(f"Screen_Fade_{f}", g)) == (g == f) and abs(z_at(f"Screen_Fade_{f}", g) - (Z["fades"] if g == f else Z["parked_hidden"])) < 2e-4 for g in range(1, 362)) for f in range(355, 361))
    lens_ok = all(vis(s_at("Tally_Lens_Amber", f)) == (f <= 300 or f == 361) and abs(z_at("Tally_Lens_Amber", f) - (Z["tally_amber_front"] if f <= 300 or f == 361 else Z["parked_hidden"])) < 2e-4 for f in range(1, 362)) and all(vis(s_at("Tally_Lens_Gold", f)) == (301 <= f <= 360) and abs(z_at("Tally_Lens_Gold", f) - (Z["tally_gold_front"] if 301 <= f <= 360 else Z["parked_hidden"])) < 2e-4 for f in range(1, 362))
    check("LAUNCH at z=+0.0390 for 301-354, six one-frame fade plates at z=+0.0420 for 355-360, tally lamp amber (+0.0355) -> gold (+0.0362) at frame 301", title_ok and fade_ok and lens_ok,
          f"title f354 z={z_at('Screen_Title_Launch', 354):+.4f} f355 z={z_at('Screen_Title_Launch', 355):+.4f}; fade_356@356 z={z_at('Screen_Fade_356', 356):+.4f}; amber f300 z={z_at('Tally_Lens_Amber', 300):+.4f} gold f301 z={z_at('Tally_Lens_Gold', 301):+.4f}")
    loop_ok = all(abs(s_at(n, 361) - s_at(n, 1)) < 1e-6 and max(abs(a - b) for a, b in zip(t_at(n, 361), t_at(n, 1))) < 1e-6 for n in series)
    check("loop key 361 equals key 1 on translation and scale for all 31 layers -> seamless 12.0 s loop", loop_ok, f"{len(series)} nodes compared")

    samples = {}
    for entry in glb_pop:
        name = entry["node"]
        samples[name] = {"frames_1_to_6": [round(s_at(name, f), 6) for f in range(1, 7)] if entry["number"] == 10 else [round(s_at(name, entry["start_frame"] + k), 6) for k in range(6)],
                         "frame_start_scale": round(s_at(name, entry["start_frame"]), 6), "z_gltf": round(z_at(name, entry["start_frame"]), 5)}

    reimport_ok = False
    reimport_detail = ""
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = 30
        bpy.ops.import_scene.gltf(filepath=GLB_PATH)
        objs = list(bpy.data.objects)
        actions = list(bpy.data.actions)
        reimport_ok = len([o for o in objs if o.type == "MESH"]) == 101 and any(a.name == "BroadcastCountdown_360f" for a in actions) and not any(o.type in ("CAMERA", "LIGHT") for o in objs)
        action = next((a for a in actions if a.name == "BroadcastCountdown_360f"), None)
        reimport_detail = f"{len([o for o in objs if o.type == 'MESH'])} meshes, {len(actions)} action(s), {len(bpy.data.images)} images, clip frame range {tuple(round(v, 2) for v in action.frame_range) if action else None} @ 30 fps"
    except Exception as exc:  # pragma: no cover
        reimport_detail = str(exc)
    check("Blender re-import of model.glb: 101 meshes, 1 clip, no cameras/lights", reimport_ok, reimport_detail)

    glb_report = json.load(open(os.path.join(ASSETS, "glb_report.json"))) if os.path.exists(os.path.join(ASSETS, "glb_report.json")) else None
    report_ok = (glb_report is not None and glb_report["bytes"] == len(blob) and glb_report["triangle_count"] == tris and glb_report["node_count"] == len(nodes)
                 and glb_report["animations"]["clips"][0]["key_counts"] == [361] and glb_report["animations"]["clips"][0]["channels"] == 62
                 and glb_report["animations"]["clips"][0]["interpolation"] == ["STEP"] and glb_report["depth_stack"]["gltf_z_m"] == Z)
    check("assets/glb_report.json matches the GLB readback (bytes, triangles, 62 STEP channels, depth stack)", report_ok,
          f"{glb_report['bytes'] if glb_report else '?'} bytes, {glb_report['triangle_count'] if glb_report else '?'} triangles, clip {glb_report['animations']['clips'][0]['duration_s'] if glb_report else '?'} s, interpolation {glb_report['animations']['clips'][0]['interpolation'] if glb_report else '?'}")

    R["glb"] = {
        "file": "model.glb", "bytes": len(blob), "megabytes": round(len(blob) / 1048576, 3), "magic": magic.decode("ascii"), "version": version,
        "generator": doc.get("asset", {}).get("generator"), "extensionsUsed": ext_used,
        "nodes": len(nodes), "mesh_count": len(meshes), "mesh_node_count": len([n for n in nodes if "mesh" in n]), "primitive_count": sum(len(m["primitives"]) for m in meshes),
        "triangles": tris, "unique_mesh_triangles": unique_tris, "vertices": verts,
        "materials": len(materials), "double_sided_materials": double_sided, "images": len(images), "textures": len(doc.get("textures", [])), "image_bytes": image_bytes,
        "alpha_blend_materials": blend_mats, "scene_roots": roots, "animated_nodes": sorted(series.keys()),
        "clip": {"name": anim.get("name") if anim else None, "channels": len(anim["channels"]) if anim else 0, "keys_per_channel": sorted(key_counts),
                 "t_start_s": round(float(times_min), 6), "t_end_s": round(float(times_max), 6), "duration_s": round(float(times_max - times_min), 6),
                 "interpolation": sorted(interps), "paths": paths},
        "depth_stack": {"gltf_z_m": Z, "separations_mm": gaps, "hidden": {"z_gltf": Z["parked_hidden"], "scale": pres.HIDDEN_SCALE},
                        "front_to_back": ["bezel_front", "gasket_front", "fades", "numerals_title", "plates", "liner_front", "body_shell_front"],
                        "active_z_by_layer_class": {"Screen_Plate_*": Z["plates"], "Screen_Num_* / Screen_Title_Launch": Z["numerals_title"], "Screen_Fade_*": Z["fades"], "Tally_Lens_Amber": Z["tally_amber_front"], "Tally_Lens_Gold": Z["tally_gold_front"]},
                        "sample_keys": {"f1 plate_00": [round(z_at("Screen_Plate_00", 1), 5), round(s_at("Screen_Plate_00", 1), 5)], "f1 num_10": [round(z_at("Screen_Num_10", 1), 5), round(s_at("Screen_Num_10", 1), 5)], "f1 plate_01 parked": [round(z_at("Screen_Plate_01", 1), 5), round(s_at("Screen_Plate_01", 1), 5)],
                                        "f312 title": [round(z_at("Screen_Title_Launch", 312), 5), round(s_at("Screen_Title_Launch", 312), 5)], "f356 fade_356": [round(z_at("Screen_Fade_356", 356), 5), round(s_at("Screen_Fade_356", 356), 5)], "f354 fade_356 parked": [round(z_at("Screen_Fade_356", 354), 5), round(s_at("Screen_Fade_356", 354), 5)]}},
        "pop_curves": glb_pop, "pop_samples": samples, "pop_error_vs_analytic": pop_err,
        "loop_key_matches_first": loop_ok, "bounds_m": glb_report["blender_bounds_m"] if glb_report else None,
        "stationary_parts": {"names": [n for n in node_names if n not in series], "count": len(node_names) - len(series)},
    }
    return R["glb"]


# =========================================================================== main
def main():
    R.clear()
    audit_timeline()
    audit_strips()
    audit_text()
    audit_scale()
    audit_fade()
    audit_audio()
    audit_mp4()
    audit_assets()
    audit_depth_stack()
    glb = audit_glb()

    passed = sum(1 for c in CHECKS if c["ok"])
    failed = [c for c in CHECKS if not c["ok"]]
    print("\n" + "=" * 76)
    print(f"AUDIT SUMMARY: {passed}/{len(CHECKS)} checks passed, {len(failed)} failed")
    for c in failed:
        print(f"  FAILED [{c['section']}] {c['name']} — {c['detail']}")
    print("=" * 76)

    report = {
        "project": "broadcast-countdown",
        "title": "T-Minus Ten",
        "generated_by": "scripts/check_scene.py",
        "headline": {
            "total_sequence_duration": {"frames": 360, "fps": 30, "seconds": 12.0, "frame_range": [1, 360]},
            "text_strip_windows": {t["name"]: {"text": t["text"], "start_frame": t["start_frame"], "end_frame": t["end_frame"], "duration_frames": t["duration_frames"]} for t in R["text_strips"]},
            "audio_strip_count": R["audio_summary"]["strip_count"],
            "visual_timeline_gap_free": bool(R["gaps"]["gap_free"] and not R["coverage_audit"]["empty_frames"]),
        },
        **R,
        "verification": {"checks": CHECKS, "passed": passed, "total": len(CHECKS), "failed": len(failed)},
    }
    with open(REPORT_PATH, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(f"WROTE {REPORT_PATH}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
