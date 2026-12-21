"""Render the VSE sequence to PNG frames, the final MP4, stills and screen textures.

Run:  Blender -b scene.blend --python scripts/render_sequence.py

Outputs
  renders/broadcast-countdown.mp4   1920x1080, 30 fps, 12.0 s, H.264 + AAC
  renders/sequence_*.png            1920x1080 VSE frames (10 pop, 7, 3, LAUNCH, fade)
  assets/screens/*.png              1280x720 screen layers for the 3D monitor / GLB
                                      plate_00..11, num_10..01, title_launch, fade_355..360
  assets/screens_report.json        layer map + measured stats
  assets/render_report.json         ffprobe stats of the encoded MP4
The .blend is never saved. Intermediate full-resolution frames go to a
temporary directory and are removed afterwards.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib

sys.dont_write_bytecode = True
import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import build_broadcast_countdown as seq  # noqa: E402

ASSETS = os.path.join(ROOT, "assets")
RENDERS = os.path.join(ROOT, "renders")
SCREENS = os.path.join(ASSETS, "screens")
WORK = os.path.join(ROOT, "assets", "_work_frames")
MP4_PATH = os.path.join(RENDERS, "broadcast-countdown.mp4")
SCREEN_W, SCREEN_H = 1280, 720

FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"

VSE_STILLS = [
    (1, "sequence_10_pop.png", "10 at 130% on its first frame"),
    (100, "sequence_07.png", "7 settled, four seconds lit"),
    (220, "sequence_03.png", "3 settled, eight seconds lit"),
    (320, "sequence_launch.png", "LAUNCH title with LIFTOFF status"),
    (358, "sequence_fade.png", "fade to black, four of six frames in"),
]


def run(cmd, **kwargs):
    result = subprocess.run(cmd, capture_output=True, text=kwargs.pop("text", True), **kwargs)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}\n{result.stderr if isinstance(result.stderr, str) else result.stderr.decode()}")
    return result


def render_still(scene, frame, path, file_format="PNG", color_mode="RGB", transparent=False):
    scene.frame_set(frame)
    settings = scene.render.image_settings
    settings.file_format = file_format
    settings.color_mode = color_mode
    settings.color_depth = "8"
    scene.render.film_transparent = transparent
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def mute_all(scene, keep=()):
    keep = set(keep)
    for strip in scene.sequence_editor.strips_all:
        strip.mute = strip.name not in keep


def screen_settings(scene, width, height):
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100


def project_settings(scene):
    scene.render.resolution_x = seq.RES_X
    scene.render.resolution_y = seq.RES_Y
    scene.render.resolution_percentage = 100


def probe(path):
    result = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    return json.loads(result.stdout)


def main():
    scene = bpy.context.scene
    if scene.render.fps != seq.FPS or scene.frame_start != seq.FRAME_START or scene.frame_end != seq.FRAME_END:
        raise SystemExit("scene.blend timeline does not match the expected 30 fps / 1-360 broadcast sequence")
    if scene.render.resolution_x != seq.RES_X or scene.render.resolution_y != seq.RES_Y:
        raise SystemExit("scene.blend is not 1920x1080; re-run build_broadcast_countdown.py")
    for folder in (RENDERS, SCREENS):
        os.makedirs(folder, exist_ok=True)
    if os.path.isdir(WORK):
        shutil.rmtree(WORK)
    frames_dir = os.path.join(WORK, "frames")
    layers_dir = os.path.join(WORK, "layers")
    os.makedirs(frames_dir)
    os.makedirs(layers_dir)

    # ------------------------------------------------------------------ 1. every frame of the sequence
    started = time.time()
    project_settings(scene)
    scene.render.use_sequencer = True
    all_strips = list(scene.sequence_editor.strips_all)
    for strip in all_strips:
        strip.mute = False
    for frame in range(seq.FRAME_START, seq.FRAME_END + 1):
        render_still(scene, frame, os.path.join(frames_dir, f"frame_{frame:04d}.png"))
    frame_seconds = time.time() - started
    print(f"RENDERED {seq.TOTAL_FRAMES} VSE frames in {frame_seconds:.1f}s")

    # ------------------------------------------------------------------ 2. stills
    stills = []
    for frame, name, note in VSE_STILLS:
        target = os.path.join(RENDERS, name)
        shutil.copyfile(os.path.join(frames_dir, f"frame_{frame:04d}.png"), target)
        stills.append({"file": os.path.relpath(target, ROOT), "frame": frame, "resolution": [seq.RES_X, seq.RES_Y], "note": note})

    # ------------------------------------------------------------------ 3. MP4 (H.264 video + AAC soundtrack)
    audio_mix = os.path.join(ASSETS, "audio", "soundtrack.wav")
    run([
        FFMPEG, "-y", "-loglevel", "error",
        "-framerate", str(seq.FPS), "-start_number", str(seq.FRAME_START), "-i", os.path.join(frames_dir, "frame_%04d.png"),
        "-i", audio_mix,
        "-vf", "format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-profile:v", "high", "-level", "4.2",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-r", str(seq.FPS), "-frames:v", str(seq.TOTAL_FRAMES),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1",
        "-t", f"{seq.TOTAL_FRAMES / seq.FPS:.3f}",
        "-movflags", "+faststart", "-metadata", "title=Broadcast Countdown",
        MP4_PATH,
    ])
    info = probe(MP4_PATH)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    fps_parts = video["r_frame_rate"].split("/")
    render_report = {
        "mp4": {
            "file": os.path.relpath(MP4_PATH, ROOT),
            "bytes": os.path.getsize(MP4_PATH),
            "container": info["format"]["format_name"],
            "duration_s": float(info["format"]["duration"]),
            "size": [int(video["width"]), int(video["height"])],
            "fps": float(fps_parts[0]) / float(fps_parts[1]),
            "frame_rate_rational": video["r_frame_rate"],
            "frame_count": int(video["nb_frames"]),
            "video_codec": video["codec_name"],
            "pix_fmt": video["pix_fmt"],
            "video_duration_s": float(video["duration"]),
            "video_bit_rate": int(video.get("bit_rate", 0)),
            "audio_codec": audio["codec_name"],
            "audio_sample_rate_hz": int(audio["sample_rate"]),
            "audio_channels": int(audio["channels"]),
            "audio_duration_s": float(audio["duration"]),
            "audio_bit_rate": int(audio.get("bit_rate", 0)),
        },
        "sequence_frames": {
            "count": seq.TOTAL_FRAMES,
            "render_seconds": round(frame_seconds, 2),
            "seconds_per_frame": round(frame_seconds / seq.TOTAL_FRAMES, 3),
            "file_pattern": "frame_%04d.png",
        },
        "stills": stills,
        "encode": {"video": "libx264 crf 14 high profile yuv420p bt709", "audio": "aac 192k 48 kHz mono from assets/audio/soundtrack.wav"},
    }
    with open(os.path.join(ASSETS, "render_report.json"), "w") as handle:
        json.dump(render_report, handle, indent=2)
        handle.write("\n")
    print(f"ENCODED {MP4_PATH}: {render_report['mp4']['frame_count']} frames, {render_report['mp4']['duration_s']:.3f} s, "
          f"{render_report['mp4']['size'][0]}x{render_report['mp4']['size'][1]} @ {render_report['mp4']['fps']:.3f} fps, {render_report['mp4']['bytes'] / 1e6:.2f} MB")

    # ------------------------------------------------------------------ 4. screen layers for the 3D monitor
    hero_names = [f"NUM_{n:02d}" for n in range(1, 11)] + ["TITLE_LAUNCH"]
    layers = {"plates": [], "numbers": [], "title": None, "fades": []}

    # 4a. One steady background plate per second: every graphic except the hero type and the fade.
    project_settings(scene)
    scene.render.film_transparent = False
    keep_plate = [s.name for s in all_strips if s.name not in hero_names + ["FADE_BLACK"]]
    mute_all(scene, keep_plate)
    sample_frames = [seq.number_start(i) + 12 for i in range(seq.FOOTER_TRACK_N)]
    plate_native_dir = os.path.join(WORK, "plates_native")
    os.makedirs(plate_native_dir)
    for index, frame in enumerate(sample_frames):
        native = os.path.join(plate_native_dir, f"plate_{index:02d}.png")
        render_still(scene, frame, native)
        target = os.path.join(SCREENS, f"plate_{index:02d}.png")
        run([FFMPEG, "-y", "-loglevel", "error", "-i", native, "-vf", f"scale={SCREEN_W}:{SCREEN_H}:flags=lanczos", "-frames:v", "1", target])
        window_start = seq.number_start(index)
        window_end = window_start + seq.NUMBER_FRAMES - 1
        layers["plates"].append({
            "file": os.path.relpath(target, ROOT), "index": index, "sampled_frame": frame,
            "visible_frames": [window_start, window_end],
            "label": seq.number_text(index) if index < 10 else ("LAUNCH" if index == 10 else "LAUNCH (all segments lit)"),
            "lit_segments": min(index + 1, 12),
            "bytes": os.path.getsize(target),
        })

    # 4b. Transparent RGBA hero layers: VSE text does not rescale with render size,
    # so each layer is rendered at the native 1920x1080 and its coverage alpha is
    # box-filtered down to 1280x720 while RGB is held at the flat ink colour
    # (straight alpha, no dark edge fringing).
    project_settings(scene)
    hero_native_dir = os.path.join(WORK, "hero_native")
    os.makedirs(hero_native_dir)

    def downscale_alpha(alpha):
        result = alpha.astype(np.float32)
        for axis in (1, 0):
            n_in = result.shape[axis]
            n_out = (n_in // 3) * 2
            scale = n_in / n_out
            base = np.floor(np.arange(n_out) * scale).astype(int)
            frac = np.arange(n_out) * scale - base
            w0 = np.minimum(1.0 - frac, scale)
            w1 = scale - w0
            a0 = np.take(result, base, axis=axis)
            a1 = np.take(result, np.minimum(base + 1, n_in - 1), axis=axis)
            shape = [1, 1]
            shape[axis] = n_out
            result = (w0.reshape(shape) * a0 + w1.reshape(shape) * a1) / scale
        return np.clip(np.round(result), 0, 255).astype(np.uint8)

    def write_png_rgba(path, ink_rgb, alpha):
        height, width = alpha.shape
        rows = np.empty((height, 1 + width * 4), dtype=np.uint8)
        rows[:, 0] = 0
        pixels = rows[:, 1:].reshape(height, width, 4)
        pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2] = ink_rgb
        pixels[:, :, 3] = alpha
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(rows.tobytes(), 9))
        png += chunk(b"IEND", b"")
        with open(path, "wb") as handle:
            handle.write(png)

    def build_rgba_layer(strip_name, frame, target):
        native = os.path.join(hero_native_dir, strip_name + ".png")
        mute_all(scene, [strip_name])
        render_still(scene, frame, native, color_mode="RGBA", transparent=True)
        raw = run([FFMPEG, "-loglevel", "error", "-i", native, "-f", "rawvideo", "-pix_fmt", "rgba", "-"], text=False).stdout
        rgba = np.frombuffer(raw, np.uint8).reshape(seq.RES_Y, seq.RES_X, 4)
        alpha_native = rgba[:, :, 3]
        solid = rgba[alpha_native == 255][:, :3]
        if len(solid) == 0:
            raise RuntimeError(f"hero layer {strip_name} rendered empty")
        ink = [int(round(float(v))) for v in solid.mean(axis=0)]
        alpha = downscale_alpha(alpha_native)
        alpha[alpha < 2] = 0
        write_png_rgba(target, ink, alpha)
        return alpha, ink

    for index in range(seq.COUNTDOWN_FIRST):
        name = f"NUM_{int(seq.number_text(index)):02d}"
        frame = seq.number_start(index) + 12
        target = os.path.join(SCREENS, f"num_{seq.number_text(index)}.png")
        alpha, ink = build_rgba_layer(name, frame, target)
        ys, xs = np.where(alpha > 128)
        layers["numbers"].append({
            "file": os.path.relpath(target, ROOT), "text": seq.number_text(index), "sampled_frame": frame,
            "visible_frames": [seq.number_start(index), seq.number_start(index) + seq.NUMBER_FRAMES - 1],
            "bytes": os.path.getsize(target), "rgba": True, "ink_rgb": ink,
            "opaque_bbox_px": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
            "coverage": round(float((alpha > 128).mean()), 5),
        })
    target = os.path.join(SCREENS, "title_launch.png")
    alpha, ink = build_rgba_layer("TITLE_LAUNCH", 312, target)
    ys, xs = np.where(alpha > 128)
    layers["title"] = {"file": os.path.relpath(target, ROOT), "text": seq.TITLE_TEXT, "sampled_frame": 312,
                       "visible_frames": [seq.TITLE_START, seq.FADE_START - 1], "bytes": os.path.getsize(target),
                       "rgba": True, "ink_rgb": ink,
                       "opaque_bbox_px": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                       "coverage": round(float((alpha > 128).mean()), 5)}

    # 4c. Six full frames of the fade to black, straight from the VSE composite.
    project_settings(scene)
    scene.render.film_transparent = False
    mute_all(scene, [s.name for s in all_strips])
    fade_native_dir = os.path.join(WORK, "fade_native")
    os.makedirs(fade_native_dir)
    for k in range(seq.FADE_FRAMES):
        frame = seq.FADE_START + k
        native = os.path.join(fade_native_dir, f"fade_{frame}.png")
        render_still(scene, frame, native)
        target = os.path.join(SCREENS, f"fade_{frame}.png")
        run([FFMPEG, "-y", "-loglevel", "error", "-i", native, "-vf", f"scale={SCREEN_W}:{SCREEN_H}:flags=lanczos", "-frames:v", "1", target])
        layers["fades"].append({
            "file": os.path.relpath(target, ROOT), "frame": frame, "visible_frame": frame,
            "fade_step": k + 1, "fade_fraction": (k + 1) / seq.FADE_FRAMES, "bytes": os.path.getsize(target),
        })

    # 4d. Verify each layer against its source composite (mean absolute error after downscaling).
    def raw_rgb(path, size):
        raw = run([FFMPEG, "-loglevel", "error", "-i", path, "-vf", f"scale={size[0]}:{size[1]}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], text=False).stdout
        return np.frombuffer(raw, np.uint8).reshape(size[1], size[0], 3).astype(np.float32)

    def raw_rgba(path):
        raw = run([FFMPEG, "-loglevel", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgba", "-"], text=False).stdout
        return np.frombuffer(raw, np.uint8).reshape(SCREEN_H, SCREEN_W, 4).astype(np.float32)

    # Rebuild a steady-state composite of a number second from plate + RGBA layer and compare to the VSE frame.
    composite_checks = []
    for index in (0, 3, 8, 10):
        frame = sample_frames[index]
        ref = raw_rgb(os.path.join(frames_dir, f"frame_{frame:04d}.png"), (SCREEN_W, SCREEN_H))
        plate = raw_rgb(os.path.join(SCREENS, f"plate_{index:02d}.png"), (SCREEN_W, SCREEN_H))
        layer_rgb = plate.copy()
        if index < 10:
            rgba = raw_rgba(os.path.join(SCREENS, f"num_{seq.number_text(index)}.png"))
        else:
            rgba = raw_rgba(os.path.join(SCREENS, "title_launch.png"))
        a = rgba[:, :, 3:4] / 255.0
        layer_rgb = rgba[:, :, :3] * a + layer_rgb * (1.0 - a)
        mae = float(np.abs(layer_rgb - ref).mean())
        p99 = float(np.percentile(np.abs(layer_rgb - ref), 99.9))
        composite_checks.append({"frame": frame, "plate": index, "mean_abs_error_rgb": round(mae, 3), "p99_9_abs_error_rgb": round(p99, 2)})
    layers["composite_checks"] = composite_checks
    layers["screen_texture_size"] = [SCREEN_W, SCREEN_H]

    # Luminance of the fade layer frames for the report.
    fade_luma = []
    for item in layers["fades"]:
        a = raw_rgb(os.path.join(ROOT, item["file"]), (SCREEN_W, SCREEN_H))
        fade_luma.append({"frame": item["frame"], "mean_rgb": [round(float(v), 2) for v in a.reshape(-1, 3).mean(axis=0)], "max_rgb": int(a.max())})
    layers["fade_luminance"] = fade_luma
    with open(os.path.join(ASSETS, "screens_report.json"), "w") as handle:
        json.dump(layers, handle, indent=2)
        handle.write("\n")
    print(f"SCREEN LAYERS: {len(layers['plates'])} plates, {len(layers['numbers'])} number RGBA layers, 1 title layer, {len(layers['fades'])} fade plates -> {SCREENS}")
    for item in composite_checks:
        print(f"  composite check frame {item['frame']}: mean |Δ| {item['mean_abs_error_rgb']} / 255")

    shutil.rmtree(WORK, ignore_errors=True)
    print("DONE render_sequence")


if __name__ == "__main__":
    main()
