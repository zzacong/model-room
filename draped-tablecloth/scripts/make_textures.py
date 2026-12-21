"""Generate the image maps used by both Cycles and the web GLB.

Run:  Blender -b --factory-startup --python scripts/make_textures.py
(Blender's bundled Python supplies numpy and the JPEG encoder.)

glTF cannot carry procedural shader graphs, so every textured surface in the
scene samples one of these maps, generated here from seeded noise:

  assets/textures/cloth_gingham.jpg  1024 x 1024  red-and-white gingham, 28 checks across the cloth, woven + hemmed
  assets/textures/wood_oak.jpg       1024 x 1024  seam-free honey-oak grain running along U
  assets/textures/apple_red.jpg       512 x  512  deep-red apple skin with a golden blush, lenticels
  assets/textures/apple_blush.jpg     512 x  512  yellow-green apple with a red streaked blush
"""
import os
import sys

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")

# Must match build_tablecloth.py.
CLOTH_SIZE = 1.40
CLOTH_CHECKS = 28  # 5 cm checks
WOOD_PLANE = 0.86  # metres spanned by one wood tile


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def tile_noise(rng, height, width, sigma_x, sigma_y):
    """Unit-variance periodic Gaussian-filtered noise (sigmas in pixels)."""
    noise = rng.standard_normal((height, width))
    spectrum = np.fft.rfft2(noise)
    fy = np.fft.fftfreq(height)[:, None]
    fx = np.fft.rfftfreq(width)[None, :]
    kernel = np.exp(-2.0 * (np.pi**2) * ((sigma_x * fx) ** 2 + (sigma_y * fy) ** 2))
    field = np.fft.irfft2(spectrum * kernel, s=(height, width))
    field -= field.mean()
    field /= field.std()
    return field


def mix_rgb(a, b, t):
    t = np.clip(t, 0.0, 1.0)[..., None]
    return np.asarray(a, dtype=np.float64) * (1.0 - t) + np.asarray(b, dtype=np.float64) * t


def save_jpeg(path, pixels, quality=90):
    """Write an H x W x 3 uint8 sRGB array (row 0 = bottom) as a JPEG."""
    height, width, _ = pixels.shape
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[..., :3] = pixels.astype(np.float32) / 255.0
    image = bpy.data.images.new("_texture_tmp", width=width, height=height, alpha=False, float_buffer=False)
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw = path
    image.file_format = "JPEG"
    image.save(filepath=path, quality=quality)
    bpy.data.images.remove(image)
    print("wrote", os.path.relpath(path, ROOT), pixels.shape, os.path.getsize(path), "bytes")


# --------------------------------------------------------------------------- cloth
def make_cloth_gingham():
    n = 1024
    rng = np.random.default_rng(7041)
    coords = (np.arange(n, dtype=np.float64) + 0.5) / n
    U, V = np.meshgrid(coords, coords)  # row = v (bottom to top), column = u

    # Gingham is warp and weft bands: red bands crossing red bands go deep,
    # a red band over a white band stays mid-red, white over white is cream.
    cu = U * CLOTH_CHECKS
    cv = V * CLOTH_CHECKS
    red_u = (np.floor(cu).astype(np.int64) % 2) == 0
    red_v = (np.floor(cv).astype(np.int64) % 2) == 0
    white = np.array([246.0, 241.0, 229.0])
    mid = np.array([202.0, 56.0, 62.0])
    deep = np.array([140.0, 18.0, 32.0])
    rgb = np.zeros((n, n, 3), dtype=np.float64)
    rgb[:] = white
    rgb[red_u ^ red_v] = mid
    rgb[red_u & red_v] = deep

    # Soften the dye boundary a hair so checks do not alias at grazing angles.
    soft = 0.014
    fu = cu - np.floor(cu)
    fv = cv - np.floor(cv)
    edge = np.minimum(np.minimum(fu, 1.0 - fu), np.minimum(fv, 1.0 - fv))
    rgb *= 0.955 + 0.045 * smoothstep(0.0, soft, edge)[..., None]

    # Plain weave: alternating over/under threads plus cotton slub.
    threads = 11.0  # per 5 cm check
    phase_u = np.pi * U * CLOTH_CHECKS * threads
    phase_v = np.pi * V * CLOTH_CHECKS * threads
    over_under = np.sin(phase_u) * np.sin(phase_v)
    warp = np.sin(phase_u + 0.6 * np.sin(phase_v))
    weft = np.sin(phase_v + 0.6 * np.sin(phase_u))
    weave = 0.5 * over_under + 0.25 * warp + 0.25 * weft
    slub = tile_noise(rng, n, n, 22.0, 2.2) * 0.5 + tile_noise(rng, n, n, 2.0, 26.0) * 0.5
    mottle = tile_noise(rng, n, n, 46.0, 46.0)
    fuzz = rng.standard_normal((n, n))
    shade = 1.0 + 0.030 * weave + 0.016 * slub + 0.020 * mottle + 0.012 * fuzz
    rgb *= shade[..., None]

    # Folded hem: 1.6 cm band with a dashed lock-stitch 1.1 cm from the edge.
    d_edge = np.minimum(np.minimum(U, 1.0 - U), np.minimum(V, 1.0 - V)) * CLOTH_SIZE
    along = np.where(
        np.minimum(U, 1.0 - U) < np.minimum(V, 1.0 - V),
        np.where(U < 0.5, V, 1.0 - V),
        np.where(V < 0.5, U, 1.0 - U),
    ) * CLOTH_SIZE
    hem = smoothstep(0.0170, 0.0150, d_edge)
    rgb *= (1.0 - 0.045 * hem)[..., None]
    stitch_line = np.exp(-((d_edge - 0.0115) / 0.00065) ** 2)
    dash = smoothstep(0.0011, 0.0015, np.abs(((along / 0.0075) % 1.0) - 0.5) * 0.0075)
    stitch = stitch_line * dash * smoothstep(0.0185, 0.0175, d_edge)
    rgb *= (1.0 - 0.30 * stitch)[..., None]

    save_jpeg(os.path.join(OUT_DIR, "cloth_gingham.jpg"), np.clip(rgb, 0, 255).round().astype(np.uint8), 91)


# --------------------------------------------------------------------------- wood
def make_wood_oak():
    n = 1024
    rng = np.random.default_rng(51207)
    coords = (np.arange(n, dtype=np.float64) + 0.5) / n
    U, V = np.meshgrid(coords, coords)

    flow = tile_noise(rng, n, n, 150.0, 42.0)
    flow_fine = tile_noise(rng, n, n, 95.0, 7.0)
    # Growth rings wrap around a cathedral centred below the board.
    drift = 0.030 * flow + 0.007 * flow_fine
    dy = V - 0.36 + drift
    dx = (U - 0.52) * 0.42
    radius = np.sqrt(dx * dx + dy * dy)
    stage = 2.0 * np.pi * (radius * 21.0 + 0.55 * flow)
    ring = 0.5 + 0.5 * np.cos(stage)
    ring = ring**1.6  # latewood lines stay narrow, earlywood broad

    # Long fibrous streaks along U, plus open-pore dashes.
    streak = tile_noise(rng, n, n, 85.0, 1.25)
    streak_fine = tile_noise(rng, n, n, 42.0, 0.65)
    pores = smoothstep(1.25, 2.15, tile_noise(rng, n, n, 30.0, 0.55))
    low = tile_noise(rng, n, n, 120.0, 90.0)

    tone = (
        0.50
        + 0.185 * (ring - 0.35)
        + 0.050 * streak
        + 0.032 * streak_fine
        + 0.050 * low
        - 0.12 * pores
    )
    tone = np.clip(tone, 0.0, 1.0)
    stops = np.array([0.0, 0.34, 0.62, 0.86, 1.0])
    palette = np.array(
        [
            [96.0, 58.0, 30.0],
            [128.0, 82.0, 44.0],
            [164.0, 112.0, 64.0],
            [193.0, 144.0, 92.0],
            [214.0, 170.0, 118.0],
        ]
    )
    rgb = np.stack([np.interp(tone, stops, palette[:, c]) for c in range(3)], axis=-1)
    # Warm/cool variation between earlywood bands.
    rgb[..., 0] *= 1.0 + 0.022 * (ring - 0.4)
    rgb[..., 2] *= 1.0 - 0.030 * (ring - 0.4)
    save_jpeg(os.path.join(OUT_DIR, "wood_oak.jpg"), np.clip(rgb, 0, 255).round().astype(np.uint8), 92)


# --------------------------------------------------------------------------- apples
def wrap_dx(a, b):
    d = np.abs(a - b)
    return np.minimum(d, 1.0 - d)


def add_lenticels(rgb, rng, count, color, alpha, size_range=(0.8, 1.6)):
    n = rgb.shape[0]
    for _ in range(count):
        cx = rng.uniform(0.0, n)
        cy = rng.uniform(0.06 * n, 0.90 * n)
        radius = rng.uniform(*size_range)
        half = int(np.ceil(radius * 3.0))
        xs = np.arange(int(cx) - half, int(cx) + half + 1)
        ys = np.arange(int(cy) - half, int(cy) + half + 1)
        ys = ys[(ys >= 0) & (ys < n)]
        gx = (xs + 0.5 - cx)[None, :]
        gy = (ys + 0.5 - cy)[:, None]
        blob = np.exp(-(gx * gx + gy * gy) / (2.0 * radius * radius)) * rng.uniform(0.55, 1.0)
        ix = xs % n
        iy = ys % n
        region = rgb[np.ix_(iy, ix)]
        rgb[np.ix_(iy, ix)] = region * (1.0 - alpha * blob[..., None]) + np.asarray(color) * (alpha * blob[..., None])


def make_apple(name, base_a, base_b, blush_color, blush_u, blush_width, seed):
    n = 512
    rng = np.random.default_rng(seed)
    coords = (np.arange(n, dtype=np.float64) + 0.5) / n
    U, V = np.meshgrid(coords, coords)  # U wraps around the apple, V runs bottom -> top

    # Broad cloudy variation with only a hint of vertical streaking, like real skin.
    streaks = tile_noise(rng, n, n, 3.2, 46.0)
    broad = tile_noise(rng, n, n, 30.0, 54.0)
    low = tile_noise(rng, n, n, 58.0, 86.0)
    fine = tile_noise(rng, n, n, 1.2, 1.2)

    rgb = mix_rgb(base_a, base_b, 0.5 + 0.24 * broad + 0.16 * streaks + 0.10 * low)
    # Blush patch that wraps around one shoulder of the fruit.
    du = wrap_dx(U, blush_u)
    wobble = 0.050 * broad + 0.030 * streaks + 0.02 * low
    mask = (1.0 - smoothstep(blush_width * 0.50, blush_width * 1.10, du + wobble)) * smoothstep(
        0.16, 0.44, V + 0.12 * low
    ) * smoothstep(1.0, 0.84, V)
    mask *= 0.80 + 0.20 * np.clip(0.5 + 0.35 * broad + 0.30 * streaks, 0.0, 1.0)
    rgb = mix_rgb(rgb, blush_color, 0.88 * mask)

    # Fine mottling in the skin.
    rgb *= (1.0 + 0.040 * streaks + 0.050 * broad + 0.030 * low + 0.030 * fine)[..., None]
    # Cavities at stem (top) and calyx (bottom) are darker and greener.
    cavity_top = smoothstep(0.92, 1.0, V + 0.02 * broad)
    cavity_bottom = smoothstep(0.06, 0.0, V + 0.010 * broad)
    rgb *= (1.0 - 0.30 * cavity_top)[..., None]
    rgb = mix_rgb(rgb, (112.0, 104.0, 54.0), 0.32 * cavity_bottom)

    add_lenticels(rgb, rng, 420, (244.0, 228.0, 178.0), 0.36, (0.6, 1.3))
    save_jpeg(os.path.join(OUT_DIR, name), np.clip(rgb, 0, 255).round().astype(np.uint8), 90)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    make_cloth_gingham()
    make_wood_oak()
    make_apple(
        "apple_red.jpg",
        base_a=(112.0, 12.0, 24.0),
        base_b=(178.0, 26.0, 32.0),
        blush_color=(214.0, 134.0, 50.0),
        blush_u=0.27,
        blush_width=0.19,
        seed=90311,
    )
    make_apple(
        "apple_blush.jpg",
        base_a=(182.0, 172.0, 82.0),
        base_b=(216.0, 200.0, 116.0),
        blush_color=(172.0, 34.0, 38.0),
        blush_u=0.70,
        blush_width=0.30,
        seed=44127,
    )
    print("TEXTURES DONE")


if __name__ == "__main__":
    sys.exit(main())
