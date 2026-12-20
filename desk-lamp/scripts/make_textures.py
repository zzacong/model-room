"""Generate the tileable brushed-metal texture set for the desk lamp.

Run:  Blender --background --factory-startup --python scripts/make_textures.py
(any Python with numpy works; Blender's bundled interpreter has it).

Outputs two 1024 x 512 PNGs into assets/textures/:
  brushed_metal_orm.png     R = 1.0 (occlusion unused), G = roughness, B = 1.0 (metallic)
  brushed_metal_normal.png  subtle tangent-space grooves running along U

The streaks are produced by Gaussian-filtering white noise in the frequency
domain, which keeps the pattern exactly tileable on both axes. Hairlines run
along U (the brushing direction) and vary across V.
"""
import os
import struct
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
WIDTH, HEIGHT = 1024, 512
SEED = 20261220


def write_png(path, pixels):
    """Write an H x W x 3 uint8 array as a plain RGB PNG."""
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


def streak_field(rng, sigma_u, sigma_v):
    """Unit-variance streaks: long correlation along U, short along V, tileable."""
    noise = rng.standard_normal((HEIGHT, WIDTH))
    spectrum = np.fft.rfft2(noise)
    fy = np.fft.fftfreq(HEIGHT)[:, None]
    fx = np.fft.rfftfreq(WIDTH)[None, :]
    kernel = np.exp(-2.0 * (np.pi**2) * ((sigma_u * fx) ** 2 + (sigma_v * fy) ** 2))
    field = np.fft.irfft2(spectrum * kernel, s=(HEIGHT, WIDTH))
    field -= field.mean()
    field /= field.std()
    return field


def build():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(SEED)

    # Three scales of brushing: long silk bands, mid hairlines, fine grain.
    roughness_field = (
        0.55 * streak_field(rng, 150.0, 0.55)
        + 0.30 * streak_field(rng, 70.0, 1.1)
        + 0.15 * streak_field(rng, 220.0, 3.2)
    )
    roughness_field /= roughness_field.std()
    roughness = np.clip(0.355 + 0.052 * roughness_field, 0.18, 0.55)

    height_field = (
        0.55 * streak_field(rng, 170.0, 0.45)
        + 0.30 * streak_field(rng, 80.0, 0.9)
        + 0.15 * streak_field(rng, 240.0, 2.8)
    )
    height_field /= height_field.std()
    dhdu = (np.roll(height_field, -1, axis=1) - np.roll(height_field, 1, axis=1)) * 0.5
    dhdv = (np.roll(height_field, -1, axis=0) - np.roll(height_field, 1, axis=0)) * 0.5
    slope = 0.085
    nx = -dhdu * slope
    ny = dhdv * slope  # image rows run downwards, normal maps assume +Y up
    nz = np.ones_like(nx)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / length, ny / length, nz / length

    orm = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    orm[..., 0] = 255
    orm[..., 1] = np.round(roughness * 255.0).astype(np.uint8)
    orm[..., 2] = 255
    write_png(os.path.join(OUT_DIR, "brushed_metal_orm.png"), orm)

    normal = np.stack((nx, ny, nz), axis=-1)
    normal_pixels = np.round((normal * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8)
    write_png(os.path.join(OUT_DIR, "brushed_metal_normal.png"), normal_pixels)

    print(
        "TEXTURES",
        os.path.relpath(OUT_DIR, ROOT),
        "roughness min/mean/max",
        round(float(roughness.min()), 3),
        round(float(roughness.mean()), 3),
        round(float(roughness.max()), 3),
    )


build()
