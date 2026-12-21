"""Bake the 2048 x 2048 tangent-space normal map from Boulder_LOD0 onto Boulder_LOD2.

Run: Blender -b scene.blend --python scripts/bake_normals.py -- [cage_extrusion_m] [max_ray_distance_m]

Cycles selected-to-active NORMAL bake into the saved `Boulder_LOD2_Normal`
image datablock (already wired through `Boulder_Granite_Baked` and the
`UVMap` layer created by build_boulder_lods.py). The result is saved to
assets/boulder_lod2_normal_2048.png, packed into scene.blend and summarised in
assets/bake_report.json. Nothing else in the scene is modified.
"""
import json
import os
import struct
import sys
import time

import bpy
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boulder_common as C  # noqa: E402


def use_cycles_gpu():
    """Bake on the Metal GPU when available, falling back to CPU."""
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
            return "GPU"
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")
    return "CPU"


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
CAGE_EXTRUSION = float(argv[0]) if len(argv) > 0 else 0.075
MAX_RAY_DISTANCE = float(argv[1]) if len(argv) > 1 else 0.15
MARGIN_PX = 16
SIZE = C.NORMAL_MAP_SIZE

T0 = time.time()
scene = bpy.context.scene
view_layer = bpy.context.view_layer
lod0 = bpy.data.objects[C.LOD_NAMES[0]]
lod2 = bpy.data.objects[C.LOD_NAMES[C.LOD2_INDEX]]
mesh2 = lod2.data
image = bpy.data.images.get(C.NORMAL_MAP_NAME)
if image is None:
    raise SystemExit(f"image datablock {C.NORMAL_MAP_NAME} is missing")
if tuple(image.size) != (SIZE, SIZE):
    raise SystemExit(f"unexpected normal map size {tuple(image.size)}")
if C.LOD_UV_NAME not in mesh2.uv_layers:
    raise SystemExit(f"{C.LOD_NAMES[C.LOD2_INDEX]} has no {C.LOD_UV_NAME} layer")

# ---- render state for the bake (the scene's own render defaults are restored before saving)
scene.render.engine = "CYCLES"
saved_render_defaults = {
    "samples": scene.cycles.samples, "use_adaptive_sampling": scene.cycles.use_adaptive_sampling,
    "adaptive_threshold": scene.cycles.adaptive_threshold, "use_denoising": scene.cycles.use_denoising,
}
device = use_cycles_gpu()
scene.cycles.samples = 4
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.bake.use_selected_to_active = True
scene.render.bake.use_cage = False
scene.render.bake.cage_extrusion = CAGE_EXTRUSION
scene.render.bake.max_ray_distance = MAX_RAY_DISTANCE
scene.render.bake.normal_space = "TANGENT"
scene.render.bake.normal_r = "POS_X"
scene.render.bake.normal_g = "POS_Y"
scene.render.bake.normal_b = "POS_Z"
scene.render.bake.margin = MARGIN_PX
scene.render.bake.margin_type = "EXTEND"
scene.render.bake.use_clear = False
scene.render.bake.target = "IMAGE_TEXTURES"

# Neutral (0.5, 0.5, 1.0) prefill: texels that are never hit stay exactly neutral and are counted as misses.
image.colorspace_settings.name = "Non-Color"
px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
px[0::4], px[1::4], px[2::4], px[3::4] = 0.5, 0.5, 1.0, 1.0
image.pixels.foreach_set(px)
image.update()

mat2 = mesh2.materials[0]
img_node = mat2.node_tree.nodes.get("Image_Baked_LOD2")
if img_node is None or img_node.image is not image:
    raise SystemExit("Image_Baked_LOD2 node is not wired to the normal map datablock")
mat2.node_tree.nodes.active = img_node

saved_hide_render = {o.name: o.hide_render for o in (lod0, lod2)}
lod0.hide_render = False
lod2.hide_render = False
lod0.hide_set(False)
lod2.hide_set(False)
for obj in scene.objects:
    obj.select_set(False)
lod0.select_set(True)
lod2.select_set(True)
view_layer.objects.active = lod2
view_layer.update()

print(f"baking NORMAL {SIZE}x{SIZE} selected-to-active: LOD0 -> LOD2, extrusion {CAGE_EXTRUSION} m, max ray {MAX_RAY_DISTANCE} m", flush=True)
bpy.ops.object.bake(
    type="NORMAL",
    use_selected_to_active=True,
    use_cage=False,
    cage_extrusion=CAGE_EXTRUSION,
    max_ray_distance=MAX_RAY_DISTANCE,
    normal_space="TANGENT",
    margin=MARGIN_PX,
    use_clear=False,
    target="IMAGE_TEXTURES",
)
bake_seconds = time.time() - T0
print(f"bake finished in {bake_seconds:.1f}s", flush=True)

# ---- read back the baked pixels and compute coverage statistics
image.pixels.foreach_get(px)
rgba = px.reshape(SIZE, SIZE, 4)
rgb = rgba[:, :, :3].astype(np.float64)
neutral_mask = (np.abs(rgb[:, :, 0] - 0.5) <= 0.5 / 255.0) & (np.abs(rgb[:, :, 1] - 0.5) <= 0.5 / 255.0) & (rgb[:, :, 2] >= 1.0 - 0.5 / 255.0)
black_mask = (rgb[:, :, 0] <= 1.0 / 255.0) & (rgb[:, :, 1] <= 1.0 / 255.0) & (rgb[:, :, 2] <= 1.0 / 255.0)
magenta_mask = (rgb[:, :, 0] > 0.9) & (rgb[:, :, 1] < 0.15) & (rgb[:, :, 2] > 0.9)
stats = {
    "mean_rgb": [float(rgb[:, :, c].mean()) for c in range(3)],
    "std_rgb": [float(rgb[:, :, c].std()) for c in range(3)],
    "min_rgb": [float(rgb[:, :, c].min()) for c in range(3)],
    "max_rgb": [float(rgb[:, :, c].max()) for c in range(3)],
    "mean_xy_deviation_from_flat": float(np.abs(rgb[:, :, :2] - 0.5).mean()),
    "std_xy_deviation_from_flat": float((rgb[:, :, :2] - 0.5).std()),
    "neutral_texel_fraction": float(neutral_mask.mean()),
    "black_texel_fraction": float(black_mask.mean()),
    "magenta_texel_fraction": float(magenta_mask.mean()),
    "blue_below_0_5_fraction": float((rgb[:, :, 2] < 0.5).mean()),
    "blue_mean": float(rgb[:, :, 2].mean()),
}
print("bake stats:", json.dumps(stats), flush=True)

# ---- save the PNG, re-point the datablock at the saved file, pack, restore render flags, save the scene
os.makedirs(C.ASSETS_DIR, exist_ok=True)
if os.path.exists(C.NORMAL_MAP_PATH):
    os.remove(C.NORMAL_MAP_PATH)
result = image.save(filepath=C.NORMAL_MAP_PATH)
print("image.save ->", result, flush=True)
with open(C.NORMAL_MAP_PATH, "rb") as fh:
    header = fh.read(33)
if header[:8] != b"\x89PNG\r\n\x1a\n":
    raise SystemExit("saved normal map is not a PNG")
png_w, png_h = struct.unpack(">II", header[16:24])
png_bit_depth, png_color_type = header[24], header[25]
if (png_w, png_h) != (SIZE, SIZE):
    raise SystemExit(f"saved PNG is {png_w}x{png_h}")

image.filepath = "//" + C.NORMAL_MAP_RELPATH
image.reload()
image.colorspace_settings.name = "Non-Color"
image.pack()
image.filepath = "//" + C.NORMAL_MAP_RELPATH

scene.cycles.samples = saved_render_defaults["samples"]
scene.cycles.use_adaptive_sampling = saved_render_defaults["use_adaptive_sampling"]
scene.cycles.adaptive_threshold = saved_render_defaults["adaptive_threshold"]
scene.cycles.use_denoising = saved_render_defaults["use_denoising"]
for name, flag in saved_hide_render.items():
    bpy.data.objects[name].hide_render = flag
for obj in scene.objects:
    obj.select_set(False)
view_layer.objects.active = lod2
bpy.ops.wm.save_mainfile()
print("saved", C.SCENE_PATH, os.path.getsize(C.SCENE_PATH), "bytes", flush=True)

# ---- re-read the saved PNG from disk and compare against the datablock
disk = bpy.data.images.load(C.NORMAL_MAP_PATH, check_existing=False)
disk.colorspace_settings.name = "Non-Color"
dpx = np.empty(SIZE * SIZE * 4, dtype=np.float32)
disk.pixels.foreach_get(dpx)
drgb = dpx.reshape(SIZE, SIZE, 4)[:, :, :3].astype(np.float64)
disk_stats = {
    "mean_rgb": [float(drgb[:, :, c].mean()) for c in range(3)],
    "std_rgb": [float(drgb[:, :, c].std()) for c in range(3)],
    "neutral_texel_fraction": float(((np.abs(drgb[:, :, 0] - 0.5) <= 0.5 / 255.0) & (np.abs(drgb[:, :, 1] - 0.5) <= 0.5 / 255.0) & (drgb[:, :, 2] >= 1.0 - 0.5 / 255.0)).mean()),
}
bpy.data.images.remove(disk)
bake_report = {
    "generator": "scripts/bake_normals.py",
    "blender": bpy.app.version_string,
    "cycles_device": device,
    "source": C.LOD_NAMES[0],
    "target": C.LOD_NAMES[C.LOD2_INDEX],
    "target_material": mat2.name,
    "target_image_node": img_node.name,
    "uv_layer": C.LOD_UV_NAME,
    "bake_type": "NORMAL",
    "normal_space": "TANGENT",
    "axes": {"R": "POS_X", "G": "POS_Y", "B": "POS_Z"},
    "cage_extrusion_m": CAGE_EXTRUSION,
    "max_ray_distance_m": MAX_RAY_DISTANCE,
    "margin_px": MARGIN_PX,
    "margin_type": "EXTEND",
    "bake_seconds": round(bake_seconds, 2),
    "datablock": {"name": image.name, "size": [int(v) for v in image.size], "channels": image.channels, "alpha": bool(image.alpha_mode != "NONE"),
                  "colorspace": image.colorspace_settings.name, "source": image.source, "filepath": image.filepath,
                  "packed": image.packed_file is not None, "packed_bytes": int(image.packed_file.size) if image.packed_file else 0},
    "saved_file": {"path": C.NORMAL_MAP_RELPATH, "bytes": os.path.getsize(C.NORMAL_MAP_PATH), "png_width": png_w, "png_height": png_h,
                   "bit_depth": png_bit_depth, "png_color_type": png_color_type},
    "stats_baked_buffer": stats,
    "stats_saved_file": disk_stats,
    "miss_estimate": {
        "neutral_texels": int(neutral_mask.sum()), "neutral_fraction_of_all_texels": float(neutral_mask.mean()),
        "note": "texels left at the neutral prefill; includes gutters outside UV islands and any missed rays inside islands (coverage-aware miss rate is measured in check_scene.py)",
    },
}
with open(C.BAKE_REPORT_PATH, "w", encoding="utf-8") as fh:
    json.dump(bake_report, fh, indent=2)
    fh.write("\n")
print("WROTE", C.BAKE_REPORT_PATH)
print("PNG", png_w, "x", png_h, "bit depth", png_bit_depth, "colour type", png_color_type, os.path.getsize(C.NORMAL_MAP_PATH), "bytes")
