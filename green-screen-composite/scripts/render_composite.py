#!/usr/bin/env python3
"""Render the green-screen-composite shot and assemble every deliverable image.

Run:  Blender -b scene.blend --python scripts/render_composite.py -- [all|plates|pass|stills]

Stages
  plates  render Scene_FG and Scene_BG at frame 24 straight to renders/plate_*_frame_24.png
  pass    render frames 1-48 through Scene_Comp's compositor (two Cycles plates + node graph per
          frame) into .scratch/frames, unmuting Matte_Output on frame 24 only, then copy
          frame 24 + its matte to renders/, encode renders/composite_48f.mp4 and remove the frames
  stills  hero.png (1600x1000), breakdown_frame_24.png and sequence_sheet.png via ImageMagick
  all     plates -> pass -> stills
"""
import json
import os
import shutil
import subprocess
import sys
import time

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDERS = os.path.join(ROOT, "renders")
ASSETS = os.path.join(ROOT, "assets")
SCRATCH = os.path.join(ROOT, ".scratch")
FRAMES_DIR = os.path.join(SCRATCH, "frames_48")
MP4_NAME = "composite_48f.mp4"
FPS, F0, F1, MEASURED = 24, 1, 48, 24

FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
MAGICK = shutil.which("magick") or shutil.which("convert") or "/opt/homebrew/bin/magick"

FONT_TITLE = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
FONT_LABEL = "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf"
FONT_MONO = "/System/Library/Fonts/Menlo.ttc"
INK = "#F4EFE6"
MUTED = "#8FA3BF"
BG_INK = "#0A101C"


def log(*args):
    print("[gsc]", *args, flush=True)


def use_cycles_gpu(scenes):
    """Render and composite on Metal when available, falling back to CPU. GPU prefs are per process."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    use_gpu = False
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        gpus = [d for d in prefs.devices if d.type == "METAL"]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == "METAL"
            use_gpu = True
            log("Cycles device: GPU (Metal)", [d.name for d in gpus])
    except Exception as exc:  # pragma: no cover - depends on host devices
        log("Metal setup failed, using CPU:", exc)
    if not use_gpu:
        for d in prefs.devices:
            d.use = d.type == "CPU"
    for sc in scenes:
        sc.cycles.device = "GPU" if use_gpu else "CPU"
        sc.cycles.denoising_use_gpu = use_gpu
        sc.render.compositor_device = "GPU" if use_gpu else "CPU"
    return use_gpu


def run(cmd, **kwargs):
    log("$", " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd)))
    return subprocess.run(cmd, check=True, **kwargs)


def probe(path):
    out = subprocess.run([FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v:0",
                          "-show_entries", "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,"
                                           "nb_frames,nb_read_frames,duration,bit_rate,color_space,color_transfer,"
                                           "color_primaries,color_range:format=format_name,duration,size",
                          "-of", "json", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


# --------------------------------------------------------------------------- plates
def render_plates(win, scenes, report):
    fg, bg = scenes["Scene_FG"], scenes["Scene_BG"]
    info = {}
    for name, scene in (("Scene_FG", fg), ("Scene_BG", bg)):
        out = os.path.join(RENDERS, "plate_fg_frame_24.png" if name == "Scene_FG" else "plate_bg_frame_24.png")
        win.scene = scene
        scene.frame_set(MEASURED)
        scene.render.filepath = out
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt = round(time.time() - t0, 3)
        info[name] = {"path": os.path.relpath(out, ROOT), "bytes": os.path.getsize(out), "seconds": dt,
                      "engine": scene.render.engine, "samples": scene.cycles.samples,
                      "denoise": bool(scene.cycles.use_denoising)}
        log("plate", name, "frame", MEASURED, dt, "s")
    report["plates"] = info


# --------------------------------------------------------------------------- 48-frame composited pass
def render_pass(win, scenes, report):
    fg, bg, comp = scenes["Scene_FG"], scenes["Scene_BG"], scenes["Scene_Comp"]
    tree = comp.compositing_node_group
    matte_node = tree.nodes["Matte_Output"]
    os.makedirs(FRAMES_DIR, exist_ok=True)
    os.makedirs(RENDERS, exist_ok=True)
    win.scene = comp
    frame_times = {}
    t_all = time.time()
    for frame in range(F0, F1 + 1):
        for sc in (fg, bg, comp):
            sc.frame_set(frame)
        comp.frame_set(frame)
        matte_node.mute = frame != MEASURED
        if frame == MEASURED:
            matte_node.directory = FRAMES_DIR
            matte_node.file_name = "matte_####"
            matte_node.format.media_type = "IMAGE"
            matte_node.format.file_format = "PNG"
            matte_node.format.color_mode = "BW"
            matte_node.format.color_depth = "8"
            matte_node.save_as_render = False
        comp.render.filepath = os.path.join(FRAMES_DIR, f"comp_{frame:04d}.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        frame_times[frame] = round(time.time() - t0, 3)
        if frame in (1, 12, 24, 36, 48) or frame == F1:
            log(f"frame {frame:02d}/{F1} {frame_times[frame]:.2f} s")
    total = round(time.time() - t_all, 2)
    matte_node.mute = True
    log(f"48-frame pass done in {total} s ({min(frame_times.values()):.2f}-{max(frame_times.values()):.2f} s/frame)")

    # measured artifacts
    frames = sorted(f for f in os.listdir(FRAMES_DIR) if f.startswith("comp_") and f.endswith(".png"))
    assert len(frames) == F1 - F0 + 1, f"expected 48 composited frames, found {len(frames)}"
    comp24 = os.path.join(RENDERS, "composite_frame_24.png")
    shutil.copyfile(os.path.join(FRAMES_DIR, f"comp_{MEASURED:04d}.png"), comp24)
    matte_src = os.path.join(FRAMES_DIR, f"matte_{MEASURED:04d}Matte.png")
    assert os.path.exists(matte_src), f"Matte_Output did not write {matte_src}"
    matte24 = os.path.join(RENDERS, "matte_frame_24.png")
    shutil.copyfile(matte_src, matte24)

    # H.264 MP4 (encoded from the H.264-friendly sRGB frames)
    mp4 = os.path.join(RENDERS, MP4_NAME)
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-framerate", str(FPS), "-start_number", str(F0),
         "-i", os.path.join(FRAMES_DIR, "comp_%04d.png"), "-frames:v", str(F1 - F0 + 1),
         "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709:flags=lanczos,format=yuv420p,"
                "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
         "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-profile:v", "high", "-level", "4.1",
         "-r", str(FPS), "-g", str(FPS), "-bf", "2", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart", "-an", mp4])

    report["pass"] = {
        "frames_rendered": len(frames), "frame_range": [F0, F1], "fps": FPS,
        "total_seconds": total, "frame_seconds": frame_times,
        "frame_24": {"path": os.path.relpath(comp24, ROOT), "bytes": os.path.getsize(comp24)},
        "matte_24": {"path": os.path.relpath(matte24, ROOT), "bytes": os.path.getsize(matte24),
                     "source": "CompositorNodeOutputFile 'Matte_Output' <- Key_Green.Matte, 8-bit BW PNG, raw (save_as_render=False)"},
        "mp4": {"path": os.path.relpath(mp4, ROOT), "bytes": os.path.getsize(mp4), "ffprobe": probe(mp4)},
    }
    # keep only the four lightweight contact frames for the stills stage; drop the rest of the sequence
    keep = {"comp_0001.png", "comp_0013.png", "comp_0025.png", "comp_0037.png", f"comp_{MEASURED:04d}.png"}
    for name in os.listdir(FRAMES_DIR):
        if name not in keep:
            os.remove(os.path.join(FRAMES_DIR, name))
    log("mp4", mp4, os.path.getsize(mp4), "bytes")


# --------------------------------------------------------------------------- stills (ImageMagick)
def _caption(panel, x, y, text, pointsize=21, fill=INK, font=FONT_LABEL, spacing=0):
    return ["(", panel, "-background", "none", "-fill", fill, "-font", font, "-pointsize", str(pointsize),
            "-kerning", str(spacing), "label:" + text, ")", "-geometry", f"+{x}+{y}", "-composite"]


def stage_breakdown(comp24, matte24, fg24, bg24):
    """1600x1000 five-panel breakdown card: FG plate, matte, comp, BG plate, rim-glow detail + node table."""
    W, H = 1600, 1000
    canvas = ["-size", f"{W}x{H}", f"xc:{BG_INK}", "-fill", "#111B2C", "-draw", "rectangle 0,0 1600,8"]
    canvas += ["-font", FONT_TITLE, "-fill", INK, "-pointsize", "52", "-kerning", "1", "-annotate", "+48+70",
               "GREEN-SCREEN COMPOSITE  /  FRAME 24 OF 48  /  LAYER BREAKDOWN"]
    canvas += ["-font", FONT_LABEL, "-fill", MUTED, "-pointsize", "22", "-kerning", "1", "-annotate", "+50+104",
               "SCENE_FG  >  KEYING + ID HOLDOUT  >  DESPILL (COLOR SPILL)  >  GRADE  >  SET ALPHA  >  ALPHA OVER SCENE_BG  >  RIM GLOW  >  FINAL GRADE"]

    pw, ph = 480, 270
    xs = [50, 560, 1070]
    top_y = 176
    caps_top = [("01  FG PLATE  /  PURE-GREEN EMISSION", INK),
                ("02  KEYED MATTE  /  HELD-OUT KEYING ALPHA", INK),
                ("03  FINAL COMPOSITE  /  FRAME 24, 1920 x 1080", "#FFD9A0")]
    for x, src, (cap, col) in zip(xs, (fg24, matte24, comp24), caps_top):
        canvas += ["-font", FONT_LABEL, "-fill", col, "-pointsize", "21", "-kerning", "0.5", "-annotate", f"+{x}+150", cap]
        canvas += ["(", src, "-filter", "Lanczos", "-resize", f"{pw}x{ph}!", ")", "-geometry", f"+{x}+{top_y}", "-composite"]
        canvas += ["-fill", "none", "-stroke", "#2A3A52", "-strokewidth", "2", "-draw",
                   f"rectangle {x - 1},{top_y - 1} {x + pw},{top_y + ph}"]

    # bottom row: BG plate + rim glow / despill 1:1 crop + node table
    by = 512
    canvas += ["-font", FONT_LABEL, "-fill", INK, "-pointsize", "21", "-kerning", "0.5", "-annotate", f"+{xs[0]}+{by}",
               "04  BG PLATE  /  DUNES, MESAS, LOW SUN"]
    canvas += ["(", bg24, "-filter", "Lanczos", "-resize", f"{pw}x{ph}!", ")", "-geometry", f"+{xs[0]}+{by + 24}", "-composite"]
    canvas += ["-fill", "none", "-stroke", "#2A3A52", "-strokewidth", "2", "-draw",
               f"rectangle {xs[0] - 1},{by + 23} {xs[0] + pw},{by + 24 + ph}"]

    canvas += ["-font", FONT_LABEL, "-fill", INK, "-pointsize", "21", "-kerning", "0.5", "-annotate", f"+{xs[1]}+{by}",
               "05  DESPILLED EDGE + RIM GLOW  /  1:1 CROP"]
    # 480x270 pixel-exact crop around the right ear / glow / mesa edge of the 1920x1080 final comp
    canvas += ["(", comp24, "-crop", f"{pw}x{ph}+1200+392", "+repage", ")", "-geometry", f"+{xs[1]}+{by + 24}", "-composite"]
    canvas += ["-fill", "none", "-stroke", "#2A3A52", "-strokewidth", "2", "-draw",
               f"rectangle {xs[1] - 1},{by + 23} {xs[1] + pw},{by + 24 + ph}"]

    canvas += ["-font", FONT_LABEL, "-fill", INK, "-pointsize", "21", "-kerning", "0.5", "-annotate", f"+{xs[2]}+{by}",
               "COMPOSITOR NODES  /  26 NODES  >  BL_IDNAME"]
    rows = [
        ("RL_FG_Plate, RL_BG_Plate", "CompositorNodeRLayers", False),
        ("Key_Green", "CompositorNodeKeying", True),
        ("ID_Mask_Suzanne", "CompositorNodeIDMask", True),
        ("Matte_Holdout", "ShaderNodeMath (MAXIMUM)", True),
        ("Despill", "CompositorNodeColorSpill", True),
        ("Grade_FG, Grade_Comp", "CompositorNodeColorBalance", False),
        ("Set_Alpha_Keyed", "CompositorNodeSetAlpha", True),
        ("Alpha_Over_Comp", "CompositorNodeAlphaOver", True),
        ("Dilate_Outer, Erode_Inner", "CompositorNodeDilateErode", False),
        ("Blur_Outer, Blur_Inner", "CompositorNodeBlur", False),
        ("Band_Outer, Band_Inner", "ShaderNodeMath (SUBTRACT)", False),
        ("Gain_Outer, Gain_Inner", "ShaderNodeMath (MULTIPLY)", False),
        ("Rim_Color_Outer/Inner", "CompositorNodeRGB", False),
        ("Tint_Outer, Tint_Inner", "ShaderNodeMix (MULTIPLY)", False),
        ("Glow_Sum, Add_RimGlow", "ShaderNodeMix (ADD)", False),
        ("Composite_Out", "NodeGroupOutput", True),
        ("Matte_Output", "CompositorNodeOutputFile", False),
    ]
    for i, (lhs, rhs, hot) in enumerate(rows):
        y = by + 44 + i * 23
        line = f"{lhs:<32} > {rhs}"
        canvas += ["-font", FONT_MONO, "-fill", "#FFE2B8" if hot else "#C9D6E8", "-pointsize", "12.5",
                   "-annotate", f"+{xs[2]}+{y}", line]
    canvas += ["-stroke", "none", "-fill", "#2A3A52", "-draw", f"rectangle 50,{H - 38} 1550,{H - 37}"]
    canvas += ["-font", FONT_LABEL, "-fill", MUTED, "-pointsize", "18", "-kerning", "0.8", "-annotate", f"+50+{H - 12}",
               "BLENDER 5.3.1  /  1920 x 1080  /  24 FPS  /  48 FRAMES  /  CYCLES METAL GPU + GPU COMPOSITOR"]
    return canvas


def stage_sheet(frames, labels):
    """1600x1000 contact sheet of four frames across the 360-degree Suzanne turn."""
    W, H = 1600, 1000
    canvas = ["-size", f"{W}x{H}", f"xc:{BG_INK}", "-fill", "#111B2C", "-draw", "rectangle 0,0 1600,8"]
    canvas += ["-font", FONT_TITLE, "-fill", INK, "-pointsize", "50", "-kerning", "1", "-annotate", "+48+68",
               "GREEN-SCREEN COMPOSITE  /  ONE FULL TURN IN 48 FRAMES"]
    canvas += ["-font", FONT_LABEL, "-fill", MUTED, "-pointsize", "22", "-kerning", "1", "-annotate", "+50+102",
               "SUZANNE LINEAR YAW 360 DEGREES  /  CYCLES PLATES + COMPOSITOR NODE GRAPH PER FRAME  /  24 FPS"]
    pw, ph = 740, 416
    pos = [(40, 128), (820, 128), (40, 572), (820, 572)]
    for (path, label), (x, y) in zip(zip(frames, labels), pos):
        canvas += ["(", path, "-filter", "Lanczos", "-resize", f"{pw}x{ph}!", ")", "-geometry", f"+{x}+{y}", "-composite"]
        canvas += ["-fill", "#050911CC", "-stroke", "none", "-draw", f"rectangle {x},{y} {x + 300},{y + 38}"]
        canvas += ["-font", FONT_LABEL, "-fill", INK, "-pointsize", "21", "-kerning", "0.8", "-annotate", f"+{x + 12}+{y + 27}", label]
        canvas += ["-fill", "none", "-stroke", "#2A3A52", "-strokewidth", "2", "-draw", f"rectangle {x - 1},{y - 1} {x + pw},{y + ph}"]
    return canvas


PNG_OUT = ["-alpha", "off", "-depth", "8", "-strip", "-define", "png:compression-level=9", "-define", "png:compression-filter=5"]


def run_magick(args, out):
    cmd = [MAGICK, "-respect-parentheses"] + args + PNG_OUT + [out]
    run(cmd, stdout=subprocess.DEVNULL)


def render_stills(report):
    comp24 = os.path.join(RENDERS, "composite_frame_24.png")
    fg24 = os.path.join(RENDERS, "plate_fg_frame_24.png")
    bg24 = os.path.join(RENDERS, "plate_bg_frame_24.png")
    matte24 = os.path.join(RENDERS, "matte_frame_24.png")
    for p in (comp24, fg24, bg24, matte24):
        assert os.path.exists(p), f"missing {p}; run the plates + pass stages first"

    hero = os.path.join(RENDERS, "hero.png")
    # 16:10 full-bleed crop of the graded 1920x1080 frame 24: centre 1728x1080 -> 1600x1000
    run_magick(["-size", "1600x1000", "xc:#0A101C", "(", comp24, "-gravity", "center", "-crop", "1728x1080+0+0",
                "+repage", "+repage", "-filter", "Lanczos", "-resize", "1600x1000!", ")", "-geometry", "+0+0", "-composite"], hero)

    breakdown = os.path.join(RENDERS, "breakdown_frame_24.png")
    run_magick(stage_breakdown(comp24, matte24, fg24, bg24), breakdown)

    # four frames across the turn for the contact sheet (kept in .scratch/frames_48 by the pass stage)
    frames, labels = [], []
    for frame in (1, 13, 25, 37):
        src = os.path.join(FRAMES_DIR, f"comp_{frame:04d}.png")
        assert os.path.exists(src), f"missing contact-sheet frame {src}; re-run the pass stage first"
        frames.append(src)
        yaw = -210.5 + (frame - 1) * 7.5
        labels.append(f"FRAME {frame:02d}/48  /  YAW {yaw:+.1f} DEG")
    sheet = os.path.join(RENDERS, "sequence_sheet.png")
    run_magick(stage_sheet(frames, labels), sheet)

    report["stills"] = {
        "hero.png": {"bytes": os.path.getsize(hero), "note": "1600x1000 8-bit RGB; centre 1728x1080 crop of composite_frame_24.png, Lanczos"},
        "breakdown_frame_24.png": {"bytes": os.path.getsize(breakdown), "note": "1600x1000 8-bit RGB five-panel breakdown + node table"},
        "sequence_sheet.png": {"bytes": os.path.getsize(sheet), "note": "1600x1000 8-bit RGB contact sheet, frames 1/13/25/37"},
    }
    log("stills written")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    stage = argv[0] if argv else "all"
    scenes = {name: bpy.data.scenes[name] for name in ("Scene_FG", "Scene_BG", "Scene_Comp")}
    report_path = os.path.join(ASSETS, "render_report.json")
    report = {}
    if os.path.exists(report_path):
        with open(report_path) as fh:
            report = json.load(fh)
    os.makedirs(RENDERS, exist_ok=True)
    os.makedirs(ASSETS, exist_ok=True)
    use_cycles_gpu([scenes["Scene_FG"], scenes["Scene_BG"]])
    win = bpy.context.window
    t0 = time.time()

    def save():
        report["wall_seconds"] = round(time.time() - t0, 2)
        report["stages"] = sorted(set(report.get("stages", [])) | {stage})
        with open(report_path, "w") as fh:
            json.dump(report, fh, indent=2)

    if stage in ("all", "plates"):
        render_plates(win, scenes, report)
        save()
    if stage in ("all", "pass"):
        use_cycles_gpu([scenes["Scene_FG"], scenes["Scene_BG"], scenes["Scene_Comp"]])
        render_pass(win, scenes, report)
        save()
    if stage in ("all", "stills"):
        render_stills(report)
        save()
    log("done", stage, report.get("wall_seconds"), "s")


if __name__ == "__main__":
    main()
