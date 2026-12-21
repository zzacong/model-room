"""Generate the tileable oak texture set for Helix 540.

Run:  Blender -b --factory-startup --python scripts/make_textures.py
(any Python with numpy works; Blender's bundled interpreter has it).

Three 1024 x 1024 PNGs land in assets/textures/:
  oak_basecolor.png  sRGB albedo, straight grain running along U
  oak_orm.png        R = 1.0 (occlusion unused), G = roughness, B = 0.0 (metallic)
  oak_normal.png     subtle tangent-space grain and pore relief

Every noise layer is filtered in the frequency domain so the maps tile on both
axes. The oak is quarter-sawn: calm, nearly straight growth lines along U,
long open-pore dashes, a little medullary-ray fleck and broad honey colour
drift between heart and sap.
"""
import os
import struct
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
SIZE = 1024
SEED = 20261221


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


def periodic_field(rng, sigma_u, sigma_v, size=SIZE):
    """Tileable noise with Gaussian correlation lengths (pixels) along U and V."""
    noise = rng.standard_normal((size, size))
    spectrum = np.fft.rfft2(noise)
    fu = np.fft.rfftfreq(size)[None, :]
    fv = np.fft.fftfreq(size)[:, None]
    kernel = np.exp(-2.0 * (np.pi**2) * ((sigma_u * fu) ** 2 + (sigma_v * fv) ** 2))
    field = np.fft.irfft2(spectrum * kernel, s=(size, size))
    field -= field.mean()
    field /= field.std()
    return field


def blend_ramp(t, stops):
    """Piecewise-linear colour ramp; stops = [(position, (r, g, b)), ...]."""
    out = np.empty(t.shape + (3,), dtype=np.float64)
    for channel in range(3):
        xs = [stop[0] for stop in stops]
        ys = [stop[1][channel] for stop in stops]
        out[..., channel] = np.interp(t, xs, ys)
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(SEED)
    u = np.arange(SIZE)[None, :] / SIZE
    v = np.arange(SIZE)[:, None] / SIZE

    # Growth rings: 20 calm bands across the tile, bent only gently along the grain.
    figure = periodic_field(rng, 340.0, 110.0)
    drift = periodic_field(rng, 460.0, 210.0)
    warp = 0.26 * figure + 0.10 * drift
    phase = 2.0 * np.pi * (20.0 * v + warp) + 0.22 * np.sin(2.0 * np.pi * (2.0 * u + 0.17) + drift)
    ring_wave = 0.5 + 0.5 * np.cos(phase)
    latewood = ring_wave**2.8
    earlywood = 0.5 + 0.5 * np.cos(phase + 0.9)

    # Fibres: long correlation along the board, very short across it.
    fibre_a = periodic_field(rng, 180.0, 0.65)
    fibre_b = periodic_field(rng, 80.0, 1.30)
    fibre_c = periodic_field(rng, 300.0, 2.40)
    fibre = 0.55 * fibre_a + 0.30 * fibre_b + 0.15 * fibre_c

    # Open pores: sparse dark dashes that trail the fibres.
    pore_raw = periodic_field(rng, 24.0, 0.45)
    pores = np.clip((pore_raw - 1.15) * 1.15, 0.0, 1.0)

    # Medullary ray flecks: short pale silky cross-dashes typical of quarter-sawn oak.
    ray_raw = periodic_field(rng, 7.0, 26.0)
    flecks = np.clip((ray_raw - 1.45) * 0.55, 0.0, 1.0)

    patches = periodic_field(rng, 360.0, 250.0)
    fine_grain = periodic_field(rng, 60.0, 6.0)

    tone = (
        0.50
        + 0.135 * patches
        + 0.105 * fibre
        + 0.040 * fine_grain
        - 0.155 * latewood
        + 0.060 * (earlywood - 0.5)
        - 0.200 * pores
        + 0.075 * flecks
    )
    tone = np.clip(tone, 0.0, 1.0)

    # Golden oiled oak: pale sapwood straw through honey to warm brown latewood.
    palette = [
        (0.00, (0.310, 0.200, 0.115)),
        (0.28, (0.445, 0.300, 0.175)),
        (0.56, (0.575, 0.405, 0.245)),
        (0.82, (0.685, 0.505, 0.320)),
        (1.00, (0.770, 0.595, 0.400)),
    ]
    rgb = blend_ramp(tone, palette)

    tint = periodic_field(rng, 280.0, 220.0)
    rgb[..., 0] *= 1.0 + 0.020 * tint
    rgb[..., 1] *= 1.0 + 0.008 * tint
    rgb[..., 2] *= 1.0 - 0.022 * tint

    # Satin-oiled oak: about 0.42 roughness, a touch glossier on silky rays and denser latewood.
    rough = (
        0.42
        + 0.060 * (0.55 * fibre + 0.25 * fine_grain + 0.20 * patches)
        - 0.030 * (latewood - 0.25)
        + 0.050 * pores
        - 0.070 * flecks
    )
    rough = np.clip(rough, 0.20, 0.90)

    height = 0.42 * fibre + 0.22 * fine_grain - 0.55 * latewood - 0.35 * pores + 0.18 * flecks
    relief = 0.70
    dhdu = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dhdv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    nx = -dhdu * relief
    ny = dhdv * relief
    nz = np.ones_like(nx)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / length, ny / length, nz / length

    albedo = np.round(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)
    orm = np.empty((SIZE, SIZE, 3), dtype=np.uint8)
    orm[..., 0] = 255
    orm[..., 1] = np.round(rough * 255.0).astype(np.uint8)
    orm[..., 2] = 0
    normal = np.stack((nx, ny, nz), axis=-1)
    normal_pixels = np.round((normal * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8)

    write_png(os.path.join(OUT_DIR, "oak_basecolor.png"), albedo)
    write_png(os.path.join(OUT_DIR, "oak_orm.png"), orm)
    write_png(os.path.join(OUT_DIR, "oak_normal.png"), normal_pixels)
    print(
        "OAK albedo mean rgb",
        [int(round(float(albedo[..., c].mean()))) for c in range(3)],
        "roughness min/mean/max",
        round(float(rough.min()), 3),
        round(float(rough.mean()), 3),
        round(float(rough.max()), 3),
        "normal slope mean",
        round(float(np.sqrt(nx * nx + ny * ny).mean()), 4),
    )


main()
