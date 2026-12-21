"""Render Kunlun Cliff Sect Gate stills from the saved scene.

Usage: Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

views: comma-separated names from hero, plaque, cliff, scroll (aliases: Cam_Hero, Cam_Plaque,
       Cam_Cliff, Cam_Waterfall). `scroll` renders Cam_Waterfall at frame 1 and frame 61 and
       composes a two-panel comparison strip renders/waterfall_scroll.png (left = frame 1,
       right = frame 61, half a loop later).
scale: output resolution multiplier (default 1.0); samples: Cycles samples (default 112).

The saved scene keeps Studio_Backdrop fitted to Cam_Hero. For the perspective supporting
cameras this script re-aims that emission backdrop at the active camera and rescales its
UV-to-gradient remap (in memory only, never saved) so the dawn gradient stays centred behind
each close-up.
"""
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def use_cycles_gpu():
    """Render and bake on the Metal GPU when available, falling back to CPU."""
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
    except Exception as exc:  # pragma: no cover
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = [v.strip() for v in (argv[0].split(",") if argv else ["hero"]) if v.strip()]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 112
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
os.makedirs(out_dir, exist_ok=True)

ALIASES = {"hero": "Cam_Hero", "plaque": "Cam_Plaque", "gate": "Cam_Plaque", "cliff": "Cam_Cliff",
           "scroll": "Cam_Waterfall", "waterfall": "Cam_Waterfall"}
OUTPUT_NAMES = {"Cam_Hero": "hero", "Cam_Plaque": "plaque", "Cam_Cliff": "cliff"}
SCROLL_FRAMES = (1, 61)
DIORAMA_CENTRE = Vector((-0.02, 0.0, 0.62))

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 6
cy.diffuse_bounces = 3
cy.glossy_bounces = 3
cy.transmission_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.render.use_motion_blur = False
scene.view_settings.view_transform = "Standard"
try:
    scene.view_settings.look = "None"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.render.resolution_percentage = 100

# ---------------------------------------------------------------------------
# backdrop retargeting for close-up cameras (render-time only)
# ---------------------------------------------------------------------------
BACKDROP = bpy.data.objects.get("Studio_Backdrop")
_BD_STATE = None


def backdrop_state():
    global _BD_STATE
    if _BD_STATE is None:
        mat = BACKDROP.data.materials[0]
        N = mat.node_tree.nodes
        _BD_STATE = {
            "matrix": BACKDROP.matrix_world.copy(),
            "usub": N["RemapU_Sub"].inputs[1].default_value,
            "umul": N["RemapU_Mul"].inputs[1].default_value,
            "vsub": N["RemapV_Sub"].inputs[1].default_value,
            "vmul": N["RemapV_Mul"].inputs[1].default_value,
        }
    return _BD_STATE


def restore_backdrop():
    if _BD_STATE is None:
        return
    BACKDROP.matrix_world = _BD_STATE["matrix"]
    mat = BACKDROP.data.materials[0]
    N = mat.node_tree.nodes
    N["RemapU_Sub"].inputs[1].default_value = _BD_STATE["usub"]
    N["RemapU_Mul"].inputs[1].default_value = _BD_STATE["umul"]
    N["RemapV_Sub"].inputs[1].default_value = _BD_STATE["vsub"]
    N["RemapV_Mul"].inputs[1].default_value = _BD_STATE["vmul"]


def retarget_backdrop(cam, res_x, res_y):
    """Aim the emission backdrop square-on behind `cam` and map the full gradient over its frame."""
    state = backdrop_state()
    if cam.data.type == "ORTHO":
        BACKDROP.matrix_world = state["matrix"]
        mat = BACKDROP.data.materials[0]
        N = mat.node_tree.nodes
        N["RemapU_Sub"].inputs[1].default_value = state["usub"]
        N["RemapU_Mul"].inputs[1].default_value = state["umul"]
        N["RemapV_Sub"].inputs[1].default_value = state["vsub"]
        N["RemapV_Mul"].inputs[1].default_value = state["vmul"]
        return
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    mw = cam.matrix_world
    R = (mw.to_3x3() @ Vector((1, 0, 0))).normalized()
    U = (mw.to_3x3() @ Vector((0, 1, 0))).normalized()
    B = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()   # toward the camera
    fwd = -B
    loc = mw.translation.copy()
    t = (DIORAMA_CENTRE - loc).dot(fwd)
    D = 9.0
    lens = cam.data.lens
    sensor = cam.data.sensor_width
    if res_x >= res_y:
        half_w = t * (sensor * 0.5) / lens
        half_h = half_w * res_y / res_x
    else:
        half_h = t * (sensor * 0.5) / lens
        half_w = half_h * res_x / res_y
    k = (t + D) / t
    hw, hh = half_w * k, half_h * k
    margin = 1.32
    SW, SH = 2 * hw * margin, 2 * hh * margin
    centre = loc + fwd * (t + D)
    # rebuild the plane's local frame: u -> R, v -> U, normal -> B
    M = Matrix(((R.x, U.x, B.x, 0.0), (R.y, U.y, B.y, 0.0), (R.z, U.z, B.z, 0.0), (0.0, 0.0, 0.0, 1.0)))
    xs = [v.co.x for v in BACKDROP.data.vertices]
    ys = [v.co.y for v in BACKDROP.data.vertices]
    auth_w, auth_h = max(xs) - min(xs), max(ys) - min(ys)
    BACKDROP.matrix_world = Matrix.Translation(centre) @ M @ Matrix.Diagonal((SW / auth_w, SH / auth_h, 1.0, 1.0))
    win = 1.0 / margin
    mat = BACKDROP.data.materials[0]
    N = mat.node_tree.nodes
    N["RemapU_Sub"].inputs[1].default_value = 0.5 - win * 0.5
    N["RemapU_Mul"].inputs[1].default_value = 1.0 / win
    N["RemapV_Sub"].inputs[1].default_value = 0.5 - win * 0.5
    N["RemapV_Mul"].inputs[1].default_value = 1.0 / win


def render_still(name, cam, res_x, res_y, exposure, n_samples, frame=1, suffix=""):
    scene.camera = cam
    scene.frame_set(frame)
    scene.view_settings.exposure = float(exposure)
    cy.samples = n_samples
    scene.render.resolution_x = int(round(res_x * scale))
    scene.render.resolution_y = int(round(res_y * scale))
    retarget_backdrop(cam, scene.render.resolution_x, scene.render.resolution_y)
    scene.render.filepath = os.path.join(out_dir, f"{OUTPUT_NAMES.get(name, name)}{suffix}.png")
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} frame {frame} -> {scene.render.filepath} in {time.time() - started:.1f}s")
    return scene.render.filepath


def load_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    bpy.data.images.remove(img)
    return arr.reshape(h, w, 4)


def render_scroll(cam):
    """Two frames half a loop apart from Cam_Waterfall, composed side by side."""
    a = render_still("scroll_a", cam, int(cam["res_x"]), int(cam["res_y"]), float(cam["exposure"]), min(samples, 48), frame=SCROLL_FRAMES[0])
    b = render_still("scroll_b", cam, int(cam["res_x"]), int(cam["res_y"]), float(cam["exposure"]), min(samples, 48), frame=SCROLL_FRAMES[1])
    A, B = load_png(a), load_png(b)
    h, w, _ = A.shape
    gap = 8
    strip = np.zeros((h, w * 2 + gap, 4), dtype=np.float32)
    strip[..., 3] = 1.0
    strip[:, :w, :3] = A[:, :, :3]
    strip[:, w:w + gap, :3] = (0.05, 0.04, 0.10)
    strip[:, w + gap:, :3] = B[:, :, :3]
    out = bpy.data.images.new("waterfall_scroll", width=w * 2 + gap, height=h, alpha=False)
    out.colorspace_settings.name = "sRGB"
    out.pixels.foreach_set(strip.reshape(-1))
    out.filepath_raw = os.path.join(out_dir, "waterfall_scroll.png")
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)
    for p in (a, b):
        try:
            os.remove(p)
        except OSError:
            pass
    diff = np.abs(A[:, :, :3] - B[:, :, :3]).mean(axis=2)
    changed = float((diff > 0.02).mean())
    print(f"SCROLL strip written: {w * 2 + gap}x{h}; frame {SCROLL_FRAMES[0]} vs {SCROLL_FRAMES[1]} changed pixels {changed * 100:.2f}%")
    scene.frame_set(1)


try:
    for view in views:
        cam_name = ALIASES.get(view, view)
        cam = bpy.data.objects.get(cam_name)
        if cam is None:
            print("missing camera", cam_name)
            continue
        if view == "scroll":
            render_scroll(cam)
            continue
        n = samples if cam_name in ("Cam_Hero", "Cam_Plaque") else min(samples, 80)
        render_still(cam_name, cam, int(cam["res_x"]), int(cam["res_y"]), float(cam["exposure"]), n, frame=1)
finally:
    restore_backdrop()
