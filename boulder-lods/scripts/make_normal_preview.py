"""Compose renders/normal_map.png (1600 x 1000) from the saved 2048 px LOD2 normal map.

Run: Blender -b --factory-startup --python scripts/make_normal_preview.py

Panels (left to right):
  * the full 2048 x 2048 tangent-space map downsampled to 920 x 920 on a dark slate sheet
  * top right: a relit lambert + highlight preview computed from the tangent normals,
    showing how the map's cracks, facets and pits read as surface relief
  * bottom right: a 460 x 460 native-pixel crop (1:1 at 2048) of the baked detail

Reads assets/boulder_lod2_normal_2048.png only; writes renders/normal_map.png.
"""
import os
import sys
import time

import bpy
import numpy as np

sys.dont_write_bytecode = True
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, SCRIPTS_DIR)
import boulder_common as C  # noqa: E402

OUT_PATH = os.path.join(C.ROOT, "renders", "normal_map.png")
SHEET_W, SHEET_H = 1600, 1000
T0 = time.time()


def s2l(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def l2s(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def bilinear(img, out_h, out_w):
    """Resize (h, w, c) float image to (out_h, out_w, c) with bilinear sampling."""
    h, w = img.shape[:2]
    ys = (np.arange(out_h) + 0.5) * h / out_h - 0.5
    xs = (np.arange(out_w) + 0.5) * w / out_w - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    fy = np.clip(ys - y0, 0.0, 1.0)[:, None, None]
    fx = np.clip(xs - x0, 0.0, 1.0)[None, :, None]
    top = img[y0][:, x0] * (1 - fx) + img[y0][:, x1] * fx
    bot = img[y1][:, x0] * (1 - fx) + img[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


# ---- load the saved normal map (raw Non-Color values) and orient it top-down
src = bpy.data.images.load(C.NORMAL_MAP_PATH, check_existing=False)
src.colorspace_settings.name = "Non-Color"
if tuple(src.size) != (C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE):
    raise SystemExit(f"expected a 2048 x 2048 normal map, found {tuple(src.size)}")
buf = np.empty(C.NORMAL_MAP_SIZE * C.NORMAL_MAP_SIZE * src.channels, dtype=np.float32)
src.pixels.foreach_get(buf)
rgb = buf.reshape(C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE, src.channels)[:, :, :3].astype(np.float64)
bpy.data.images.remove(src)
top_down = rgb[::-1]  # now row 0 is v = 1 (top of the map as viewed)

# ---- sheet background: slate vertical gradient with a soft glow behind the map panel
yy, xx = np.mgrid[0:SHEET_H, 0:SHEET_W].astype(np.float64)
t = (yy / (SHEET_H - 1))[..., None]
bg_top, bg_bot = np.array([0.070, 0.082, 0.112]), np.array([0.030, 0.036, 0.052])
sheet = bg_top * (1 - t) + bg_bot * t
glow = np.exp(-(((xx - 500.0) / 520.0) ** 2 + ((yy - 430.0) / 430.0) ** 2))[..., None]
sheet = sheet + glow * np.array([0.030, 0.040, 0.065])

PX, PY, PS = 48, 40, 920   # full-map panel (x, y from top, size)
sheet[PY - 8:PY + PS + 8, PX - 8:PX + PS + 8] = np.array([0.012, 0.015, 0.022])
frame = np.array([0.26, 0.31, 0.42])
sheet[PY - 2:PY + PS + 2, PX - 2:PX + PS + 2] = frame
sheet[PY:PY + PS, PX:PX + PS] = np.array([0.5, 0.5, 1.0])

# 2x box downsample 2048 -> 1024, then bilinear to 920
box = top_down.reshape(1024, 2, 1024, 2, 3).mean(axis=(1, 3))
panel = np.clip(bilinear(box, PS, PS), 0.0, 1.0)
sheet[PY:PY + PS, PX:PX + PS] = panel

# ---- relit preview from the tangent-space normals
n = 2.0 * top_down - 1.0
n_len = np.linalg.norm(n, axis=2, keepdims=True)
n = n / np.maximum(n_len, 1e-6)
L1 = np.array([-0.46, 0.56, 0.69])
L1 = L1 / np.linalg.norm(L1)
L2 = np.array([0.62, -0.22, 0.75])
L2 = L2 / np.linalg.norm(L2)
H = L1 + np.array([0.0, 0.0, 1.0])
H = H / np.linalg.norm(H)
ndl1 = np.clip(n @ L1, 0.0, 1.0)
ndl2 = np.clip(n @ L2, 0.0, 1.0)
ndh = np.clip(n @ H, 0.0, 1.0)
albedo_lin = s2l(np.array([0.66, 0.61, 0.55]))
diffuse = (0.16 + 0.98 * ndl1 + 0.16 * ndl2)[..., None] * albedo_lin
spec = (0.20 * ndh ** 28)[..., None] * np.array([1.0, 0.94, 0.84])
relit = l2s(diffuse + spec)
relit = np.clip(bilinear(relit, 460, 460), 0.0, 1.0)

# ---- native 1:1 crop of the baked detail
CROP_X, CROP_Y, CROP = 610, 560, 460
crop = top_down[CROP_Y:CROP_Y + CROP, CROP_X:CROP_X + CROP]
if crop.shape[:2] != (460, 460):
    raise SystemExit("crop out of bounds")

RX, RY_TOP, RY_BOT, RS = 1012, 30, 510, 460
for (x, y, img) in ((RX, RY_TOP, relit), (RX, RY_BOT, crop)):
    sheet[y - 8:y + RS + 8, x - 8:x + RS + 8] = np.array([0.012, 0.015, 0.022])
    sheet[y - 2:y + RS + 2, x - 2:x + RS + 2] = frame
    sheet[y:y + RS, x:x + RS] = img

# ---- write the 8-bit sRGB PNG (written as Non-Color bytes so nothing is re-encoded)
out = np.ones((SHEET_H, SHEET_W, 4), dtype=np.float32)
out[:, :, :3] = np.clip(sheet[::-1], 0.0, 1.0)  # back to bottom-up for Blender
img = bpy.data.images.new("NormalMapPreviewSheet", SHEET_W, SHEET_H, alpha=False, float_buffer=False, is_data=True)
img.colorspace_settings.name = "Non-Color"
img.pixels.foreach_set(out.ravel())
img.update()
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
if os.path.exists(OUT_PATH):
    os.remove(OUT_PATH)
img.file_format = "PNG"
img.save(filepath=OUT_PATH, quality=100)
print(f"WROTE {OUT_PATH} ({SHEET_W} x {SHEET_H}, {os.path.getsize(OUT_PATH):,} bytes) in {time.time() - T0:.1f}s")
print(f"source normal map stats: mean RGB {np.round(rgb.reshape(-1, 3).mean(axis=0), 5).tolist()}, std RGB {np.round(rgb.reshape(-1, 3).std(axis=0), 5).tolist()}")
