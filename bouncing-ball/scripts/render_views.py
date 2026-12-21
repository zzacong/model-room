"""Render bouncing-ball stills from the saved scene with Cycles GPU.

Usage:
  Blender -b scene.blend --python scripts/render_views.py -- [cams] [scale] [samples] [out_dir]
  cams: comma-separated camera names (default Cam_Hero).
        Cam_Hero -> hero.png (1200x1500, stroboscopic portrait),
        Cam_Strobo -> strobo.png (1600x1000, stroboscopic landscape),
        Cam_Apex -> apex.png (1200x1500), Cam_Contact -> contact.png (1600x1000).
  scale: resolution multiplier (default 1.0)
  samples: Cycles samples (default 128)
  out_dir: optional output folder (default renders/)

Cameras flagged `stroboscopic` (Cam_Hero and Cam_Strobo) are multi-exposures:
the script duplicates the ball at each frame listed on the camera's
`ghost_frames` property, hides the live ball from render, and renders all ghosts
in one Cycles frame.  Those ghost objects exist only in this render process;
scene.blend is never saved here.
"""
import os
import sys
import time

import bpy


def use_cycles_gpu():
    """Render on the Metal GPU when available, falling back to CPU."""
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(device.type == "METAL" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Hero"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 128
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
out_dir = out_dir if os.path.isabs(out_dir) else os.path.abspath(out_dir)
os.makedirs(out_dir, exist_ok=True)

OUTPUT_NAMES = {
    "Cam_Hero": "hero",
    "Cam_Strobo": "strobo",
    "Cam_Contact": "contact",
    "Cam_Apex": "apex",
}

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover - depends on build flags
    print("denoiser:", exc)
cy.max_bounces = 10
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.render.use_motion_blur = False


def clear_ghosts():
    for obj in list(bpy.data.objects):
        if obj.name.startswith("StrobeGhost_"):
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.name.startswith("StrobeGhostMesh_") and mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def make_ghosts(cam, ball):
    """Snapshot the evaluated ball at each ghost frame into a unique mesh datablock."""
    frames = [int(round(float(f))) for f in cam.get("ghost_frames", [])]
    ghosts = []
    for frame in frames:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        matrix = ball.matrix_world.copy()
        # A unique mesh datablock per ghost keeps depsgraph evaluation independent.
        mesh = ball.data.copy()
        mesh.name = f"StrobeGhostMesh_{frame:03d}"
        ghost = bpy.data.objects.new(f"StrobeGhost_{frame:03d}", mesh)
        scene.collection.objects.link(ghost)
        ghost.matrix_world = matrix
        ghosts.append(ghost)
    return ghosts


ball = bpy.data.objects.get("Ball")
if ball is None:
    raise SystemExit("Ball object missing from scene")

for view in views:
    cam = bpy.data.objects.get(view)
    if cam is None:
        print("missing camera", view)
        continue
    clear_ghosts()
    ball.hide_render = False
    ghosts = []
    scene.camera = cam
    scene.frame_set(int(cam.get("frame", 1)))
    if cam.get("stroboscopic"):
        ghosts = make_ghosts(cam, ball)
        ball.hide_render = True
        scene.frame_set(int(cam.get("frame", 1)))
    bpy.context.view_layer.update()
    scene.view_settings.exposure = float(cam.get("exposure", 0.0))
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(view, view)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {view} frame {int(cam.get('frame', 1))} -> {scene.render.filepath} in {time.time() - started:.1f}s ({len(ghosts)} ghosts)")
    for ghost in ghosts:
        mesh = ghost.data
        bpy.data.objects.remove(ghost, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    ball.hide_render = False
