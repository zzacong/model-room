"""Generate the tileable stone, weathered oak and cream-paint texture sets.

Run:  Blender --background --factory-startup --python scripts/make_textures.py
(any Python with numpy works; Blender's bundled interpreter has it).

Each material gets three PNGs in assets/textures/:
  <name>_basecolor.png  sRGB albedo
  <name>_orm.png        R = 1.0 (occlusion unused), G = roughness, B = 0.0 (metallic)
  <name>_normal.png     tangent-space relief

Every noise layer is built by filtering white noise in the frequency domain,
so the textures tile seamlessly on both axes. Stone albedo is deliberately
neutral-warm: per-block vertex tints supply the colour variation between
stones. Wood grain runs along U, as does the brushing on the cream paint.
"""
import os
import struct
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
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


def periodic_field(rng, sigma_u, sigma_v, size):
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


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def normal_from_height(height, relief):
    dhdu = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dhdv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    nx = -dhdu * relief
    ny = dhdv * relief  # image rows run downwards, normal maps assume +Y up
    nz = np.ones_like(nx)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    return nx / length, ny / length, nz / length


def save_set(name, rgb, rough, normal):
    nx, ny, nz = normal
    albedo = np.round(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)
    orm = np.empty(rgb.shape[:2] + (3,), dtype=np.uint8)
    orm[..., 0] = 255
    orm[..., 1] = np.round(np.clip(rough, 0.05, 1.0) * 255.0).astype(np.uint8)
    orm[..., 2] = 0
    normal_pixels = (
        np.round((np.stack((nx, ny, nz), axis=-1) * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8)
    )
    write_png(os.path.join(OUT_DIR, f"{name}_basecolor.png"), albedo)
    write_png(os.path.join(OUT_DIR, f"{name}_orm.png"), orm)
    write_png(os.path.join(OUT_DIR, f"{name}_normal.png"), normal_pixels)
    print(
        f"TEXTURE {name}: albedo mean rgb",
        [int(round(float(albedo[..., c].mean()))) for c in range(3)],
        "roughness min/mean/max",
        round(float(rough.min()), 3),
        round(float(rough.mean()), 3),
        round(float(rough.max()), 3),
        "normal slope mean",
        round(float(np.sqrt(nx * nx + ny * ny).mean()), 4),
    )


def build_stone(rng, size=1024):
    """Weathered warm limestone: mottling, sediment strata, pits and hairline cracks."""
    big = periodic_field(rng, 170.0, 135.0, size)
    medium = periodic_field(rng, 55.0, 42.0, size)
    small = periodic_field(rng, 13.0, 11.0, size)
    grain = periodic_field(rng, 2.2, 2.2, size)

    # Sediment banding: long along U, thin across V, gently warped.
    strata = periodic_field(rng, 210.0, 3.4, size) + 0.45 * periodic_field(rng, 60.0, 5.5, size)
    strata /= 1.2

    # Pores and weathered pockmarks.
    pores = np.clip((periodic_field(rng, 1.7, 1.7, size) - 1.28) * 1.7, 0.0, 1.0)
    pits = np.clip((periodic_field(rng, 3.6, 3.4, size) - 1.85) * 1.9, 0.0, 1.0)

    # Hairline cracks: zero-crossings of a warped noise field, revealed in patches.
    crack_a = periodic_field(rng, 62.0, 48.0, size)
    crack_b = periodic_field(rng, 24.0, 19.0, size)
    mask_a = smoothstep(0.35, 1.05, periodic_field(rng, 130.0, 105.0, size))
    mask_b = smoothstep(0.75, 1.45, periodic_field(rng, 90.0, 78.0, size))
    cracks = np.clip(
        np.exp(-((crack_a / 0.040) ** 2)) * mask_a + 0.7 * np.exp(-((crack_b / 0.030) ** 2)) * mask_b,
        0.0,
        1.0,
    )

    tone = (
        0.56
        + 0.135 * big
        + 0.075 * medium
        + 0.042 * small
        + 0.048 * strata
        + 0.020 * grain
        - 0.24 * pores
        - 0.26 * pits
        - 0.17 * cracks
    )
    palette = [
        (0.00, (0.300, 0.272, 0.235)),
        (0.30, (0.470, 0.430, 0.372)),
        (0.58, (0.610, 0.562, 0.490)),
        (0.82, (0.712, 0.662, 0.580)),
        (1.00, (0.790, 0.742, 0.660)),
    ]
    rgb = blend_ramp(np.clip(tone, 0.0, 1.0), palette)

    # Warm/cool drift, then restrained lichen and iron-ochre stains.
    tint = periodic_field(rng, 240.0, 200.0, size)
    rgb[..., 0] *= 1.0 + 0.022 * tint
    rgb[..., 1] *= 1.0 + 0.006 * tint
    rgb[..., 2] *= 1.0 - 0.024 * tint

    lichen_mask = smoothstep(0.85, 1.75, periodic_field(rng, 46.0, 40.0, size))
    lichen_speck = 0.55 + 0.45 * np.clip(periodic_field(rng, 2.6, 2.6, size) * 0.7 + 0.5, 0.0, 1.0)
    lichen = (0.30 * lichen_mask * lichen_speck)[..., None]
    rgb = rgb * (1.0 - lichen) + np.array([0.565, 0.605, 0.470]) * lichen

    ochre_mask = smoothstep(1.0, 1.9, periodic_field(rng, 38.0, 34.0, size))
    ochre = (0.16 * ochre_mask)[..., None]
    rgb = rgb * (1.0 - ochre) + np.array([0.690, 0.555, 0.365]) * ochre

    rough = (
        0.855
        + 0.050 * big
        + 0.040 * medium
        + 0.030 * small
        + 0.060 * pores
        + 0.045 * pits
        + 0.030 * lichen_mask
        - 0.025 * strata
        - 0.05 * cracks
    )

    height = (
        0.44 * grain
        + 0.30 * small
        + 0.28 * medium
        + 0.20 * strata
        - 0.85 * pores
        - 0.75 * pits
        - 0.95 * cracks
    )
    save_set("stone", rgb, np.clip(rough, 0.60, 0.98), normal_from_height(height, 2.5))


def build_wood(name, rng, size, *, rings, ring_warp, ring_sharpness, palette, roughness,
               roughness_var, fibre_mix, pore_amount, relief, seed_shift=0.0,
               ring_dark=0.30, early_boost=0.11, patch_amount=0.135, tint_amount=0.018):
    u = np.arange(size)[None, :] / size
    v = np.arange(size)[:, None] / size
    scale = size / 1024.0

    figure = periodic_field(rng, 300.0 * scale, 95.0 * scale, size)
    drift = periodic_field(rng, 420.0 * scale, 180.0 * scale, size)
    warp = ring_warp * figure + 0.30 * ring_warp * drift
    phase = 2.0 * np.pi * (rings * (v + seed_shift) + warp) + 0.55 * np.sin(2.0 * np.pi * u * 2.0 + drift)
    ring_wave = 0.5 + 0.5 * np.cos(phase)
    latewood = ring_wave**ring_sharpness
    earlywood = 0.5 + 0.5 * np.cos(phase + 0.85)

    fibre_a = periodic_field(rng, 190.0 * scale, 0.65 * scale, size)
    fibre_b = periodic_field(rng, 85.0 * scale, 1.35 * scale, size)
    fibre_c = periodic_field(rng, 320.0 * scale, 2.6 * scale, size)
    fibre = (0.55 * fibre_a + 0.30 * fibre_b + 0.15 * fibre_c) / fibre_mix

    pore_raw = periodic_field(rng, 26.0 * scale, 0.42 * scale, size)
    pores = np.clip((pore_raw - 1.05) * 1.1, 0.0, 1.0)

    patches = periodic_field(rng, 340.0 * scale, 240.0 * scale, size)
    fine_grain = periodic_field(rng, 55.0 * scale, 7.0 * scale, size)

    tone = (
        0.50
        + patch_amount * patches
        + 0.115 * fibre
        + 0.045 * fine_grain
        - ring_dark * latewood
        + early_boost * (earlywood - 0.5)
        - pore_amount * pores
    )
    rgb = blend_ramp(np.clip(tone, 0.0, 1.0), palette)

    tint = periodic_field(rng, 260.0 * scale, 200.0 * scale, size)
    rgb[..., 0] *= 1.0 + tint_amount * tint
    rgb[..., 1] *= 1.0 + 0.33 * tint_amount * tint
    rgb[..., 2] *= 1.0 - 1.1 * tint_amount * tint

    rough = (
        roughness
        + roughness_var * (0.55 * fibre + 0.25 * fine_grain + 0.20 * patches)
        - 0.035 * (latewood - 0.25)
        + 0.05 * pores
    )
    height = 0.42 * fibre + 0.22 * fine_grain - 0.55 * latewood - 0.35 * pores
    save_set(name, rgb, np.clip(rough, 0.2, 0.94), normal_from_height(height, relief))


def build_paint(rng, size=512):
    """Aged cream paint over timber: brush streaks, faint grain, grime and chips."""
    streak = periodic_field(rng, 78.0, 1.2, size)
    brush = periodic_field(rng, 26.0, 0.9, size)
    grain = periodic_field(rng, 88.0, 3.0, size)
    grime = periodic_field(rng, 64.0, 54.0, size)
    chips_raw = periodic_field(rng, 5.5, 4.0, size)
    chips = np.clip((chips_raw - 1.85) * 2.2, 0.0, 1.0) * (0.45 + 0.55 * np.clip(grime + 0.5, 0.0, 1.0))

    tone = 0.62 + 0.10 * streak + 0.055 * brush + 0.060 * grain + 0.055 * grime - 0.12 * chips
    palette = [
        (0.00, (0.560, 0.475, 0.350)),
        (0.34, (0.740, 0.670, 0.545)),
        (0.68, (0.845, 0.795, 0.685)),
        (1.00, (0.935, 0.895, 0.805)),
    ]
    rgb = blend_ramp(np.clip(tone, 0.0, 1.0), palette)

    rough = 0.58 + 0.075 * streak + 0.045 * brush + 0.05 * grain + 0.05 * grime + 0.14 * chips
    height = 0.50 * brush + 0.36 * streak + 0.30 * grain - 0.95 * chips
    save_set("sail", rgb, np.clip(rough, 0.34, 0.92), normal_from_height(height, 0.9))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(SEED)

    build_stone(rng)

    # Weathered mid-brown oak: warm heartwood through sun-bleached tan.
    oak_palette = [
        (0.00, (0.130, 0.086, 0.056)),
        (0.32, (0.262, 0.178, 0.114)),
        (0.62, (0.392, 0.278, 0.184)),
        (0.86, (0.498, 0.370, 0.252)),
        (1.00, (0.580, 0.448, 0.318)),
    ]
    build_wood(
        "oak",
        rng,
        1024,
        rings=17.0,
        ring_warp=0.60,
        ring_sharpness=3.6,
        palette=oak_palette,
        roughness=0.62,
        roughness_var=0.070,
        fibre_mix=1.0,
        pore_amount=0.26,
        relief=0.85,
    )

    build_paint(rng)


main()
