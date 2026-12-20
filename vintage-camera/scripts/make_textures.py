"""Generate tileable leather and brushed-metal maps for the web export.

Run:  Blender --background --factory-startup --python scripts/make_textures.py
(any Python with numpy works; Blender's bundled interpreter has it).

scene.blend carries fully procedural Voronoi/noise shader graphs for Cycles.
glTF cannot carry shader graphs, so export_glb.py swaps in these image twins
built from the same recipes. Every map tiles seamlessly.

Outputs into assets/textures/:
  leather_basecolor.png     512 x 512   sRGB pebbled charcoal leather
  leather_normal.png        512 x 512   tangent-space pebble grain
  leather_orm.png           512 x 512   R=1, G=roughness, B=0 (non-metal)
  brushed_metal_orm.png     1024 x 512  R=1, G=roughness, B=1 (metal)
  brushed_metal_normal.png  1024 x 512  fine brushing streaks along U
"""
import os
import struct
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
SEED = 351204

LEATHER_SIZE = 512
LEATHER_CELLS = 29
METAL_W, METAL_H = 1024, 512


def write_png(path, pixels):
    """Write an H x W x 3 uint8 array as a plain RGB PNG, top row first."""
    height, width, _ = pixels.shape
    raw = b"".join(b"\x00" + pixels[row].tobytes() for row in range(height))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        handle.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        handle.write(chunk(b"IEND", b""))


def normal_from_height(height, strength):
    """Tangent-space normal map from a tileable [0, 1] height field."""
    dhdu = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dhdv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    nx = -dhdu * strength
    ny = dhdv * strength  # image rows run downwards, normal maps assume +Y up
    nz = np.ones_like(nx)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    normal = np.stack((nx / length, ny / length, nz / length), axis=-1)
    return np.round((normal * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8)


def streak_field(rng, height, width, sigma_u, sigma_v):
    """Unit-variance tileable streaks: long correlation along U, short along V."""
    noise = rng.standard_normal((height, width))
    spectrum = np.fft.rfft2(noise)
    fy = np.fft.fftfreq(height)[:, None]
    fx = np.fft.rfftfreq(width)[None, :]
    kernel = np.exp(-2.0 * (np.pi**2) * ((sigma_u * fx) ** 2 + (sigma_v * fy) ** 2))
    field = np.fft.irfft2(spectrum * kernel, s=(height, width))
    field -= field.mean()
    field /= field.std()
    return field


def smooth_noise(rng, size, sigma):
    """Unit-variance tileable noise blurred by a Gaussian of sigma pixels."""
    noise = rng.standard_normal((size, size))
    spectrum = np.fft.rfft2(noise)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    kernel = np.exp(-2.0 * (np.pi**2) * (sigma**2) * (fx * fx + fy * fy))
    field = np.fft.irfft2(spectrum * kernel, s=(size, size))
    field -= field.mean()
    field /= field.std()
    return field


def build_leather(rng):
    size, cells = LEATHER_SIZE, LEATHER_CELLS
    jitter = 0.86
    jx = (rng.random((cells, cells)) - 0.5) * jitter
    jy = (rng.random((cells, cells)) - 0.5) * jitter
    px = (np.arange(cells)[None, :] + 0.5 + jx) / cells
    py = (np.arange(cells)[:, None] + 0.5 + jy) / cells

    ys, xs = np.mgrid[0:size, 0:size]
    u = (xs + 0.5) / size
    v = (ys + 0.5) / size
    gx = np.floor(u * cells).astype(np.int32)
    gy = np.floor(v * cells).astype(np.int32)
    f1 = np.full((size, size), np.inf)
    f2 = np.full((size, size), np.inf)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            ix = gx + ox
            iy = gy + oy
            wx = ix % cells
            wy = iy % cells
            fx = px[wy, wx] + (ix - wx) / cells
            fy = py[wy, wx] + (iy - wy) / cells
            d = np.hypot(u - fx, v - fy) * cells
            closer = d < f1
            f2 = np.where(closer, f1, np.minimum(f2, d))
            f1 = np.where(closer, d, f1)

    # Rounded pebble domes with creased valleys where neighbouring cells meet.
    dome = np.clip(1.0 - f1 / 0.92, 0.0, 1.0) ** 1.45
    crease = np.clip((f2 - f1) / 0.45, 0.0, 1.0)
    crease = crease * crease * (3.0 - 2.0 * crease)
    pores = smooth_noise(rng, size, 1.1)
    wrinkle = smooth_noise(rng, size, 6.0)
    height = 0.68 * dome + 0.25 * crease + 0.05 * pores + 0.045 * wrinkle
    height -= height.min()
    height /= height.max()
    height = np.clip((height - 0.5) * 1.15 + 0.5, 0.0, 1.0)

    normal = normal_from_height(height, strength=size * 0.034)

    # Warm charcoal black: darker in the creases, subtly lighter on the pebbles.
    tone = np.clip(0.38 + 0.64 * height + 0.05 * wrinkle, 0.0, 1.0)
    base = np.empty((size, size, 3), dtype=np.float64)
    base[..., 0] = 15.0 + 31.0 * tone
    base[..., 1] = 13.0 + 28.0 * tone
    base[..., 2] = 11.5 + 25.0 * tone
    basecolor = np.round(base).clip(0, 255).astype(np.uint8)

    roughness = np.clip(0.82 - 0.37 * height + 0.024 * pores, 0.44, 0.9)
    orm = np.empty((size, size, 3), dtype=np.uint8)
    orm[..., 0] = 255
    orm[..., 1] = np.round(roughness * 255.0).astype(np.uint8)
    orm[..., 2] = 0

    write_png(os.path.join(OUT_DIR, "leather_basecolor.png"), basecolor)
    write_png(os.path.join(OUT_DIR, "leather_normal.png"), normal)
    write_png(os.path.join(OUT_DIR, "leather_orm.png"), orm)
    print(
        "LEATHER",
        "roughness min/mean/max",
        round(float(roughness.min()), 3),
        round(float(roughness.mean()), 3),
        round(float(roughness.max()), 3),
        "| basecolor mean",
        [round(float(base[..., c].mean()), 1) for c in range(3)],
    )


def build_metal(rng):
    width, height = METAL_W, METAL_H
    # Three scales of brushing: long silk bands, mid hairlines, fine grain.
    roughness_field = (
        0.55 * streak_field(rng, height, width, 150.0, 0.55)
        + 0.30 * streak_field(rng, height, width, 70.0, 1.1)
        + 0.15 * streak_field(rng, height, width, 220.0, 3.2)
    )
    roughness_field /= roughness_field.std()
    roughness = np.clip(0.235 + 0.05 * roughness_field, 0.10, 0.40)

    height_field = (
        0.55 * streak_field(rng, height, width, 170.0, 0.45)
        + 0.30 * streak_field(rng, height, width, 80.0, 0.9)
        + 0.15 * streak_field(rng, height, width, 240.0, 2.8)
    )
    height_field /= height_field.std()
    height_field = (height_field - height_field.min()) / (height_field.max() - height_field.min())
    normal = normal_from_height(height_field, strength=width * 0.00042)

    orm = np.empty((height, width, 3), dtype=np.uint8)
    orm[..., 0] = 255
    orm[..., 1] = np.round(roughness * 255.0).astype(np.uint8)
    orm[..., 2] = 255
    write_png(os.path.join(OUT_DIR, "brushed_metal_orm.png"), orm)
    write_png(os.path.join(OUT_DIR, "brushed_metal_normal.png"), normal)
    print(
        "METAL",
        "roughness min/mean/max",
        round(float(roughness.min()), 3),
        round(float(roughness.mean()), 3),
        round(float(roughness.max()), 3),
    )


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(SEED)
    build_leather(rng)
    build_metal(rng)
    print("TEXTURES", os.path.relpath(OUT_DIR, ROOT))


main()
