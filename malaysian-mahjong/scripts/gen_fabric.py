"""Generate tileable fabric colour + normal maps for the mahjong mat.

Run: uv run --with pillow --with numpy python scripts/gen_fabric.py

Two 512 px tileable sets are written to assets/tex/:
  felt_{color,normal}.jpg  herringbone twill, one tile = 96 mm of cloth
  blue_{color,normal}.jpg  plain-weave padded rail, one tile = 32 mm of cloth

The maps are kept compact (512 px JPEG colour, 84-quality normals) so the web
export stays light.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "tex"
S = 512


def blur_noise(rng, sigma, shape=(S, S)):
    """Periodic, blurred unit noise (wraps seamlessly)."""
    raw = rng.normal(0.0, 1.0, shape).astype(np.float32)
    img = Image.fromarray(np.clip(raw * 0.25 + 0.5, 0, 1) * 255).convert("L")
    # wrap-pad so the blur stays tileable
    pad = 24
    padded = np.pad(np.asarray(img, dtype=np.float32) / 255.0, pad, mode="wrap")
    blurred = Image.fromarray((padded * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma))
    out = np.asarray(blurred, dtype=np.float32) / 255.0
    return (out[pad:-pad, pad:-pad] - 0.5) * 2.0


def normal_from_height(h, strength):
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5
    dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5
    nx, ny, nz = -dx * strength, dy * strength, np.ones_like(h)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    n = np.stack([nx / length, ny / length, nz / length], axis=-1)
    return Image.fromarray(((n * 0.5 + 0.5) * 255).clip(0, 255).astype(np.uint8), "RGB")


def save_jpeg(img, path, quality):
    img.save(path, quality=quality, optimize=True, progressive=True, subsampling=0 if quality >= 88 else 2)


def felt(rng):
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    cols = 8                       # herringbone columns per tile (12 mm each at 96 mm repeat)
    width = S / cols
    col = np.floor(x / width).astype(int)
    x0 = col * width
    direction = np.where(col % 2 == 0, 1.0, -1.0).astype(np.float32)
    # Twill ribs: 1.5 mm per rib at 96 mm repeat -> 8 px.
    period = 8.0
    phase = 2 * math.pi * (y + direction * (x - x0)) / period
    rib = 0.5 + 0.5 * np.sin(phase)
    rib = rib ** 0.85
    # Faint yarn segments across the ribs (weft floats) so it reads as woven, not corrugated.
    jitter = blur_noise(rng, 0.6)
    floats = 0.5 + 0.5 * np.sin(2 * math.pi * (direction * (x - x0) * 2.0 + y * 0.5) / period + 1.3)
    height = 0.62 * rib + 0.20 * floats + 0.18 * (jitter * 0.5 + 0.5)

    # Soft lighting baked into the colour keeps the weave readable without a normal map.
    light = 0.50 * rib + 0.24 * floats + 0.26 * (jitter * 0.5 + 0.5)
    # Broad tonal drift (mottled felt) built from a few periodic harmonics.
    mott = (
        np.sin(2 * math.pi * x / S * 2 + 0.4) * np.cos(2 * math.pi * y / S * 3 + 1.1)
        + 0.6 * np.sin(2 * math.pi * (x - y) / S * 4 + 0.7)
    ) * 0.28

    base = np.array([0.150, 0.460, 0.120], dtype=np.float32)       # sRGB cloth green
    shade = 1.0 + 0.21 * (light - 0.5) + 0.11 * mott
    rgb = base[None, None, :] * shade[..., None]
    rgb[..., 0] *= 1.0 + 0.10 * (light - 0.5)                      # warm crests
    rgb[..., 2] *= 1.0 - 0.06 * (light - 0.5)
    rgb = np.clip(rgb, 0, 1)
    save_jpeg(Image.fromarray((rgb * 255).astype(np.uint8), "RGB"), OUT / "felt_color.jpg", 86)
    save_jpeg(normal_from_height(height + 0.25 * jitter, 2.8), OUT / "felt_normal.jpg", 84)


def blue(rng):
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    period = 16.0                  # 1 mm threads at 32 mm repeat
    warp = 0.5 + 0.5 * np.sin(2 * math.pi * x / period)
    weft = 0.5 + 0.5 * np.sin(2 * math.pi * y / period)
    # Plain weave: alternating warp/weft floats create the checker of over-under threads.
    cell_x = np.floor(x / (period / 2)).astype(int)
    cell_y = np.floor(y / (period / 2)).astype(int)
    over = ((cell_x + cell_y) % 2) == 0
    bumps = np.where(over, warp, weft)
    fibre = blur_noise(rng, 0.7)
    height = 0.70 * bumps + 0.30 * (fibre * 0.5 + 0.5)
    mott = np.sin(2 * math.pi * x / S * 3 + 0.2) * np.cos(2 * math.pi * y / S * 2 + 0.6) * 0.25

    base = np.array([0.140, 0.295, 0.655], dtype=np.float32)       # sRGB royal blue
    shade = 1.0 + 0.34 * (bumps - 0.5) + 0.24 * fibre + 0.08 * mott
    rgb = np.clip(base[None, None, :] * shade[..., None], 0, 1)
    rgb[..., 0] *= 1.0 + 0.22 * (bumps - 0.5)                      # lighter threads read lilac-blue
    save_jpeg(Image.fromarray((rgb * 255).astype(np.uint8), "RGB"), OUT / "blue_color.jpg", 86)
    save_jpeg(normal_from_height(height, 2.6), OUT / "blue_normal.jpg", 84)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    felt(rng)
    blue(rng)
    print("wrote", sorted(p.name for p in OUT.glob("*.jpg")))
