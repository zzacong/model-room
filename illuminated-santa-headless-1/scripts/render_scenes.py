#!/usr/bin/env python3
"""Render the camera presets of the tinsel Santa scene with Cycles.

Usage:
  /Applications/Blender.app/Contents/MacOS/Blender -b scene.blend \
      --python scripts/render_scenes.py -- --shots all
Options:
  --shots all | comma list: hero, threequarter, closeup, lowangle, detail, armature
  --scale 1.0       resolution multiplier (previews)
  --samples N       override Cycles samples
  --outdir DIR      output directory (default: <project>/renders)
  --prefix STR      filename prefix (default: none)
  --exposure X      override view exposure
  --skip-json       do not write render_meta.json
"""
import bpy
import os
import sys
import time
import json
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)

# Order matters for the final sequence: the hero leads, the build study closes.
MAIN_SHOTS = ["hero", "threequarter", "closeup", "lowangle", "detail", "armature"]

SHOTS = {
    "hero": dict(camera="CAM_HeroFront_Front50mm", res=(1280, 1600), samples=160,
                 exposure=0.10, look="AgX - Punchy", halation=True),
    "threequarter": dict(camera="CAM_ThreeQuarter_50mm", res=(1200, 1500), samples=144,
                         exposure=0.14, look="AgX - Punchy", halation=True),
    "closeup": dict(camera="CAM_HoodPortrait_50mm", res=(1200, 1500), samples=176,
                    exposure=0.08, look="AgX - Punchy", halation=True),
    "lowangle": dict(camera="CAM_LowAngle_50mm", res=(1200, 1500), samples=144,
                     exposure=0.12, look="AgX - Punchy", halation=True),
    "detail": dict(camera="CAM_TrimDetail_50mm", res=(1400, 1400), samples=144,
                   exposure=0.10, look="AgX - Punchy", halation=True),
    "armature": dict(camera="CAM_ArmatureStudy_50mm", res=(1200, 1500), samples=128,
                     exposure=0.20, look="AgX - Medium High Contrast", halation=False,
                     special="armature"),
}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="all")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--samples", type=int, default=0)
    ap.add_argument("--outdir", default=os.path.join(ROOT, "renders"))
    ap.add_argument("--prefix", default="")
    ap.add_argument("--exposure", type=float, default=None)
    ap.add_argument("--skip-json", action="store_true")
    return ap.parse_args(argv)


def configure_gpu(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for dev in prefs.devices:
            dev.use = dev.type == "METAL"
        scene.cycles.device = "GPU"
    except Exception as exc:
        print("[render] GPU setup failed, using CPU:", exc)
        scene.cycles.device = "CPU"


def make_area(name, loc, target, power, color, size):
    from mathutils import Vector
    ld = bpy.data.lights.new(name, type="AREA")
    ld.energy = power
    ld.color = color
    ld.shape = "DISK"
    ld.size = size
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


class ArmatureStudy:
    """Temporarily peels away the tinsel to show the wire support cage."""

    HIDE = ("01a_Tinsel_Cores", "01b_Tinsel_Fibres", "01c_LED_Bulbs")

    def __enter__(self):
        self.prev = {}
        for cname in self.HIDE:
            c = bpy.data.collections.get(cname)
            if c is not None:
                self.prev[cname] = c.hide_render
                c.hide_render = True
        self.lights = [
            make_area("TMP_Armature_Key", (-1.9, -2.6, 2.2), (0.0, 0.0, 1.12), 190.0,
                      (0.72, 0.84, 1.0), 1.7),
            make_area("TMP_Armature_Fill", (0.2, -2.3, 0.8), (0.0, 0.0, 0.8), 45.0,
                      (0.95, 0.86, 0.76), 1.2),
            make_area("TMP_Armature_WarmRim", (1.6, 1.3, 2.0), (0.0, 0.0, 1.3), 150.0,
                      (1.0, 0.52, 0.25), 1.0),
            make_area("TMP_Armature_CoolRim", (-1.4, 1.2, 1.9), (0.0, 0.0, 1.3), 85.0,
                      (0.45, 0.64, 1.0), 1.0),
        ]
        return self

    def __exit__(self, exc_type, exc, tb):
        for cname, was_hidden in self.prev.items():
            c = bpy.data.collections.get(cname)
            if c is not None:
                c.hide_render = was_hidden
        for ob in self.lights:
            ld = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            bpy.data.lights.remove(ld)
        return False


def main():
    args = parse_args()
    scene = bpy.context.scene
    if args.shots == "all":
        shots = list(MAIN_SHOTS)
    else:
        shots = [s.strip() for s in args.shots.split(",") if s.strip()]
    os.makedirs(args.outdir, exist_ok=True)
    configure_gpu(scene)

    comp = scene.compositing_node_group
    glare = comp.nodes.get("FOG_GLOW_Halation") if comp else None
    if glare is not None:
        glare.inputs["Type"].default_value = "Fog Glow"

    meta_path = os.path.join(args.outdir, f"{args.prefix}render_meta.json")
    meta = []
    if os.path.exists(meta_path) and not args.skip_json and args.scale == 1.0:
        try:
            meta = json.load(open(meta_path))
            meta = [m for m in meta if m.get("shot") not in shots]
        except Exception:
            meta = []

    for shot in shots:
        if shot not in SHOTS:
            print("[render] unknown shot:", shot)
            continue
        cfg = SHOTS[shot]
        cam = bpy.data.objects.get(cfg["camera"])
        if cam is None:
            print("[render] camera missing:", cfg["camera"])
            continue
        scene.camera = cam
        scene.render.resolution_x = int(round(cfg["res"][0] * args.scale))
        scene.render.resolution_y = int(round(cfg["res"][1] * args.scale))
        scene.render.resolution_percentage = 100
        scene.cycles.samples = args.samples if args.samples > 0 else cfg["samples"]
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = cfg["look"]
        scene.view_settings.exposure = args.exposure if args.exposure is not None else cfg["exposure"]
        scene.render.use_compositing = True
        if glare is not None:
            # Fog Glow at strength 0 passes the render through untouched.
            glare.inputs["Strength"].default_value = 0.82 if cfg["halation"] else 0.0
        outpath = os.path.join(args.outdir, f"{args.prefix}{shot}.png")
        scene.render.filepath = outpath
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.color_depth = "8"
        print(f"[render] START {shot}: {scene.render.resolution_x}x{scene.render.resolution_y} "
              f"@{scene.cycles.samples} spp, cam={cam.name}, halation={cfg['halation']}")
        t0 = time.time()
        special = cfg.get("special")
        if special == "armature":
            with ArmatureStudy():
                bpy.ops.render.render(write_still=True)
        else:
            bpy.ops.render.render(write_still=True)
        dt = time.time() - t0
        print(f"[render] DONE  {shot}: {dt:.1f}s -> {outpath}")
        meta.append(dict(shot=shot, file=os.path.relpath(outpath, args.outdir), camera=cam.name,
                         resolution=[scene.render.resolution_x, scene.render.resolution_y],
                         samples=scene.cycles.samples, exposure=scene.view_settings.exposure,
                         look=cfg["look"], halation=cfg["halation"], seconds=round(dt, 2)))
        if not args.skip_json:
            with open(meta_path, "w") as f:
                json.dump(meta, f, indent=2)


if __name__ == "__main__":
    main()
