"""Procedural texture generation for the illuminated Santa scene.

Runs inside Blender's bundled Python (numpy available, PIL is not).
Writes small tileable PNGs used by both Cycles materials and the glTF export.
"""
from __future__ import annotations

import os
import struct
import zlib

import numpy as np


def _save_png(path: str, rgb: np.ndarray) -> None:
    """Write an HxWx3 uint8 array as an RGB PNG using only the stdlib."""
    rgb = np.ascontiguousarray(rgb.astype(np.uint8))
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def _blur(a: np.ndarray, sigma_x: float, sigma_y: float | None = None) -> np.ndarray:
    """Periodic gaussian blur through FFT, so whatever we make tiles cleanly."""
    if sigma_y is None:
        sigma_y = sigma_x
    h, w = a.shape
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    g = np.exp(-2.0 * (np.pi ** 2) * ((fx * sigma_x) ** 2 + (fy * sigma_y) ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def _normal_from_height(hmap: np.ndarray, strength: float) -> np.ndarray:
    dx = (np.roll(hmap, -1, axis=1) - np.roll(hmap, 1, axis=1)) * 0.5
    dy = (np.roll(hmap, -1, axis=0) - np.roll(hmap, 1, axis=0)) * 0.5
    # Image rows run top to bottom; flip Y so +G points up in tangent space.
    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(hmap)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    n = np.stack([nx / ln, ny / ln, nz / ln], axis=-1)
    return np.clip((n * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)


def _fuzz_height(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h = np.zeros((n, n), dtype=np.float64)
    # Wandering metallic strands.
    for _ in range(2300):
        x = rng.uniform(0, n)
        y = rng.uniform(0, n)
        ang = rng.uniform(0, 2 * np.pi)
        length = rng.uniform(7, 26)
        bend = rng.normal(0, 0.11)
        amp = rng.uniform(0.35, 1.0)
        for s in range(int(length)):
            xi, yi = int(x) % n, int(y) % n
            h[yi, xi] += amp
            ang += bend
            x += np.cos(ang)
            y += np.sin(ang)
    strands = _blur(h, 0.55)
    strands /= max(strands.max(), 1e-6)
    # Soft mottled underlayer like crushed tinsel.
    base = _blur(rng.normal(0, 1, (n, n)), 2.2)
    base = (base - base.min()) / max(base.max() - base.min(), 1e-6)
    fine = _blur(rng.normal(0, 1, (n, n)), 0.7)
    fine = (fine - fine.min()) / max(fine.max() - fine.min(), 1e-6)
    return 0.58 * strands + 0.27 * base + 0.15 * fine


def make_tinsel_normal(out_dir: str) -> None:
    n = 512
    height = _fuzz_height(n, 44)
    normal = _normal_from_height(height, 7.5)
    _save_png(os.path.join(out_dir, "tinsel_fuzz_normal.png"), normal[np.ix_(range(n), range(n))])


def make_plywood(out_dir: str, n: int = 1024) -> None:
    rng = np.random.default_rng(118)
    # Long horizontal paint brush / ply grain streaks.
    g1 = _blur(rng.normal(0, 1, (n, n)), 38.0, 1.1)
    g2 = _blur(rng.normal(0, 1, (n, n)), 90.0, 5.0)
    g3 = _blur(rng.normal(0, 1, (n, n)), 3.0, 0.6)
    mottle = _blur(rng.normal(0, 1, (n, n)), 46.0)
    for arr in (g1, g2, g3, mottle):
        arr -= arr.mean()
        arr /= max(arr.std(), 1e-6)

    grain = 0.47 * g1 + 0.33 * g2 + 0.22 * g3
    # Base: slightly warm, chalky pale paint.
    base = np.array([0.80, 0.785, 0.72], dtype=np.float64)
    val = 1.0 + 0.036 * grain + 0.028 * mottle
    rgb = base[None, None, :] * val[..., None]

    # Scuffs and grime in cool grey and raw wood tan.
    scuff_mask = np.clip((mottle - 0.65) * 2.2, 0, 1)
    grime = np.array([0.57, 0.55, 0.49])
    rgb = rgb * (1 - 0.24 * scuff_mask[..., None]) + grime[None, None, :] * (0.24 * scuff_mask[..., None])

    # Sparse dark nicks and a couple of painted-over seams.
    for _ in range(220):
        cx, cy = rng.integers(0, n), rng.integers(0, n)
        rx, ry = rng.integers(1, 4), rng.integers(1, 3)
        rgb[max(0, cy - ry):cy + ry, max(0, cx - rx):cx + rx] *= rng.uniform(0.78, 0.93)

    # Faint pale wood-grain bands showing through the thin paint.
    tan = np.array([0.69, 0.62, 0.47])
    band = np.clip((g2 - 1.15) * 0.55, 0, 1) * 0.22
    rgb = rgb * (1 - band[..., None]) + tan[None, None, :] * band[..., None]

    # Scratches: short thin darker strokes.
    for _ in range(70):
        x, y = rng.uniform(0, n), rng.uniform(0, n)
        ang = rng.normal(0, 0.35)
        length = rng.uniform(12, 90)
        alpha = rng.uniform(0.05, 0.16)
        for s in range(int(length)):
            xi, yi = int(x + np.cos(ang) * s) % n, int(y + np.sin(ang) * s) % n
            rgb[yi, xi] *= 1 - alpha

    rgb = np.clip(rgb, 0, 1)
    _save_png(os.path.join(out_dir, "plywood_color.png"), (rgb * 255).astype(np.uint8))

    # Normal and roughness from the paint/grain height.
    hgt = 0.05 * mottle + 0.035 * g1 + 0.025 * g2 + 0.02 * g3
    _save_png(os.path.join(out_dir, "plywood_normal.png"), _normal_from_height(hgt, 11.0))
    rough = np.clip(0.62 + 0.06 * mottle + 0.04 * grain, 0.30, 0.92)
    _save_png(os.path.join(out_dir, "plywood_rough.png"), np.repeat((rough * 255).astype(np.uint8)[..., None], 3, axis=2))


def make_all(out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    make_tinsel_normal(out_dir)
    make_plywood(out_dir)
    print("textures written to", out_dir)
