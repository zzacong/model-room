"""Generate the tileable walnut and oak texture sets for the bookshelf.

Run:  Blender --background --factory-startup --python scripts/make_textures.py
(any Python with numpy works; Blender's bundled interpreter has it).

Each wood gets three 1024 x 1024 PNGs in assets/textures/:
  <wood>_basecolor.png  sRGB albedo, grain running along U
  <wood>_orm.png        R = 1.0 (occlusion unused), G = roughness, B = 0.0 (metallic)
  <wood>_normal.png     subtle tangent-space grain relief

Every noise layer is built by filtering white noise in the frequency domain,
so the textures tile seamlessly on both axes. Growth rings are warped by a
low-frequency field to bend them into flat-sawn cathedral figures; long
anisotropic streaks supply the open-pore fibre and mineral lines.
"""
import os
import struct
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
SIZE = 1024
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


def build_wood(name, rng, *, rings, ring_warp, ring_sharpness, palette, roughness,
               roughness_var, fibre_mix, pore_amount, relief, seed_shift=0.0,
               ring_dark=0.30, early_boost=0.11, patch_amount=0.135):
    u = np.arange(SIZE)[None, :] / SIZE
    v = np.arange(SIZE)[:, None] / SIZE

    # Low-frequency figure: cathedral arches come from warping the ring phase
    # with noise stretched along the grain.
    figure = periodic_field(rng, 300.0, 95.0)
    drift = periodic_field(rng, 420.0, 180.0)
    warp = ring_warp * figure + 0.30 * ring_warp * drift
    phase = 2.0 * np.pi * (rings * (v + seed_shift) + warp) + 0.55 * np.sin(2.0 * np.pi * u * 2.0 + drift)
    ring_wave = 0.5 + 0.5 * np.cos(phase)
    latewood = ring_wave**ring_sharpness
    earlywood = 0.5 + 0.5 * np.cos(phase + 0.85)

    # Fine fibres: long correlation along U, very short across V.
    fibre_a = periodic_field(rng, 190.0, 0.65)
    fibre_b = periodic_field(rng, 85.0, 1.35)
    fibre_c = periodic_field(rng, 320.0, 2.6)
    fibre = (0.55 * fibre_a + 0.30 * fibre_b + 0.15 * fibre_c) / fibre_mix

    # Open pores: sparse dark dashes that follow the fibres.
    pore_raw = periodic_field(rng, 26.0, 0.42)
    pores = np.clip((pore_raw - 1.05) * 1.1, 0.0, 1.0)

    # Broad tonal patches, like heartwood and sapwood colour drift.
    patches = periodic_field(rng, 340.0, 240.0)
    fine_grain = periodic_field(rng, 55.0, 7.0)

    tone = (
        0.50
        + patch_amount * patches
        + 0.115 * fibre
        + 0.045 * fine_grain
        - ring_dark * latewood
        + early_boost * (earlywood - 0.5)
        - pore_amount * pores
    )
    tone = np.clip(tone, 0.0, 1.0)
    rgb = blend_ramp(tone, palette)

    # A whisper of warm/cool variation across the board keeps the brown alive.
    tint = periodic_field(rng, 260.0, 200.0)
    rgb[..., 0] *= 1.0 + 0.018 * tint
    rgb[..., 1] *= 1.0 + 0.006 * tint
    rgb[..., 2] *= 1.0 - 0.020 * tint

    # Roughness rises a little in the fibrous streaks and drops on polished latewood.
    rough = (
        roughness
        + roughness_var * (0.55 * fibre + 0.25 * fine_grain + 0.20 * patches)
        - 0.035 * (latewood - 0.25)
        + 0.05 * pores
    )
    rough = np.clip(rough, 0.18, 0.92)

    # Tangent-space normal map from a height field: raised latewood bands and fibres.
    height = 0.42 * fibre + 0.22 * fine_grain - 0.55 * latewood - 0.35 * pores
    dhdu = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dhdv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    nx = -dhdu * relief
    ny = dhdv * relief  # image rows run downwards, normal maps assume +Y up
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

    write_png(os.path.join(OUT_DIR, f"{name}_basecolor.png"), albedo)
    write_png(os.path.join(OUT_DIR, f"{name}_orm.png"), orm)
    write_png(os.path.join(OUT_DIR, f"{name}_normal.png"), normal_pixels)
    print(
        f"WOOD {name}: albedo mean rgb",
        [int(round(float(albedo[..., c].mean()))) for c in range(3)],
        "roughness min/mean/max",
        round(float(rough.min()), 3),
        round(float(rough.mean()), 3),
        round(float(rough.max()), 3),
        "normal slope mean",
        round(float(np.sqrt(nx * nx + ny * ny).mean()), 4),
    )


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(SEED)

    # American black walnut: chocolate heartwood, honey earlywood, dark mineral streaks.
    walnut_palette = [
        (0.00, (0.150, 0.082, 0.050)),
        (0.32, (0.240, 0.144, 0.088)),
        (0.62, (0.335, 0.208, 0.126)),
        (0.86, (0.420, 0.268, 0.162)),
        (1.00, (0.492, 0.326, 0.200)),
    ]
    build_wood(
        "walnut",
        rng,
        rings=21.0,
        ring_warp=0.62,
        ring_sharpness=4.2,
        palette=walnut_palette,
        roughness=0.45,
        roughness_var=0.075,
        fibre_mix=1.0,
        pore_amount=0.24,
        relief=0.85,
    )

    # Quarter-sawn white oak for the back panel: lighter, straighter, calmer than the walnut.
    oak_palette = [
        (0.00, (0.292, 0.192, 0.112)),
        (0.34, (0.395, 0.275, 0.164)),
        (0.66, (0.498, 0.362, 0.224)),
        (0.88, (0.572, 0.436, 0.280)),
        (1.00, (0.632, 0.498, 0.330)),
    ]
    build_wood(
        "oak",
        rng,
        rings=15.0,
        ring_warp=0.55,
        ring_sharpness=2.2,
        palette=oak_palette,
        roughness=0.58,
        roughness_var=0.065,
        fibre_mix=0.95,
        pore_amount=0.20,
        relief=0.70,
        seed_shift=0.37,
        ring_dark=0.15,
        early_boost=0.055,
        patch_amount=0.17,
    )


main()
