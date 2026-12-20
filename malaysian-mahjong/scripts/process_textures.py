"""Build the tile-face texture atlas from the CC0 Malaysian vector set.

Run: uv run --with pillow --with numpy python scripts/process_textures.py

Thirty-five tile designs share one palette atlas: every face that is visible in
references/reference.jpg. Most are public-domain vector drawings from
references/mahjong-tiles (samoheen/mahjong-tiles), rasterised for crisp inks.
Four tiles in the left column carry small black ink figures that the vector
set does not include; those are traced from the photograph itself.

Output: assets/tex/faces_atlas.png
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SVG_DIR = ROOT / "references" / "mahjong-tiles" / "malaysia" / "svg"
REFERENCE = ROOT / "references" / "reference.jpg"
OUT = ROOT / "assets" / "tex" / "faces_atlas.png"

# Atlas order, left to right, top to bottom. Keep in sync with FACE_ORDER in build_scene.py.
CELLS = [
    ("autumn", "37-autumn"),
    ("mouse", "48-mouse"),
    ("fei", "43-joker-flying"),
    ("flower4", "42-bamboo"),
    ("green_dragon", "02-green-dragon"),
    ("cat", "47-cat"),
    ("summer", "36-summer"),
    ("orchid2", "40-orchid"),
    ("plum1", "39-plum"),
    ("winter", "38-winter"),
    ("circles_2", "18-circles-2"),
    ("gongzai", "44-joker-clown"),
    ("circles_5", "21-circles-5"),
    ("circles_6", "22-circles-6"),
    ("circles_9", "25-circles-9"),
    ("circles_1", "17-circles-1"),
    ("circles_3", "19-circles-3"),
    ("circles_4", "20-circles-4"),
    ("circles_7", "23-circles-7"),
    ("circles_8", "24-circles-8"),
    ("east_wind", "04-east-wind"),
    ("south_wind", "05-south-wind"),
    ("west_wind", "06-west-wind"),
    ("north_wind", "07-north-wind"),
    ("red_dragon", "03-red-dragon"),
    ("white_dragon", "01-white-dragon"),
    ("spring", "35-spring"),
    ("characters_4", "11-characters-4"),
    ("characters_5", "12-characters-5"),
    ("characters_6", "13-characters-6"),
    ("characters_7", "14-characters-7"),
    ("ink_a", "trace:a"),
    ("ink_b", "trace:b"),
    ("ink_c", "trace:c"),
    ("ink_d", "trace:d"),
    ("blank", None),
]

ATLAS = 2304
GRID = 6
CELL = ATLAS // GRID          # 384 px
ART_W, ART_H = 270, 384       # 270 / 384 = 0.703, the 23 x 33 mm tile face
IVORY = (244, 240, 228)
INK = (23, 26, 27)

# The four traced ink tiles live on the left column in the reference photo.
# Crop the column, rotate it upright (the physical tiles are turned 90 deg
# clockwise on the table) and read each figure from its centre in that view.
TRACE_CENTRES = {"a": (233, 198), "b": (197, 176), "c": (164, 146), "d": (131, 125)}
TRACE_CROP_W, TRACE_CROP_H = 34, 64

# The photo's inks are softer than the raw vector palette: lift the green and
# red a touch so the heritage set reads on ivory like it does on the table.
INK_MAP = {
    (0xAE, 0x21, 0x20): (0xC4, 0x25, 0x22),   # vermilion
    (0x2D, 0x4A, 0x2A): (0x2C, 0x62, 0x3A),   # tile green
    (0x00, 0x00, 0x00): (0x17, 0x1A, 0x1B),   # soft black
    (0xC5, 0x8A, 0x28): (0xC9, 0x8A, 0x26),   # gold
}


def recolour(img: Image.Image) -> Image.Image:
    arr = np.asarray(img.convert("RGBA")).astype(np.float32)
    rgb = arr[..., :3].round().astype(int)
    for src, dst in INK_MAP.items():
        mask = (rgb[..., 0] == src[0]) & (rgb[..., 1] == src[1]) & (rgb[..., 2] == src[2])
        arr[mask, :3] = dst
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def render_svg(svg: Path, out: Path) -> None:
    subprocess.run(
        ["resvg", str(svg), str(out), "-w", str(ART_W), "-h", str(ART_H), "--shape-rendering", "geometricPrecision"],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def upright_column() -> Image.Image:
    """Left long column rotated upright and upscaled 4x for tracing."""
    photo = Image.open(REFERENCE).convert("RGB")
    col = photo.crop((0, 470, 300, 900)).rotate(90, expand=True)
    return col.resize((col.width * 4, col.height * 4), Image.LANCZOS)


def trace_figure(column: Image.Image, key: str) -> Image.Image:
    """Extract one black-ink figure as a smooth RGBA artwork at ART_W x ART_H."""
    u, v = TRACE_CENTRES[key]
    s = 4
    x0, y0 = (u - TRACE_CROP_W // 2) * s, (v - TRACE_CROP_H // 2) * s
    crop = column.crop((x0, y0, x0 + TRACE_CROP_W * s, y0 + TRACE_CROP_H * s))
    arr = np.asarray(crop).astype(np.float32)
    lum = arr.mean(axis=2)
    green = arr[..., 1] > arr[..., 0] + 18          # drop felt seen past the tile edge
    ink = (lum < 172) & (~green)
    mask = Image.fromarray((ink * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(7))
    m = np.asarray(mask).astype(np.float32) / 255.0
    ys, xs = np.nonzero(m > 0.5)
    if len(xs) == 0:
        raise RuntimeError(f"no ink found for traced figure {key}")
    fig = m[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    # Smooth the low-resolution photograph into a clean brush silhouette.
    src = Image.fromarray((fig * 255).astype(np.uint8))
    target_h = int(ART_H * 0.60)
    target_w = max(1, round(src.width * target_h / src.height))
    alpha = src.resize((target_w, target_h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.4))
    alpha = np.asarray(alpha).astype(np.float32)
    alpha = np.clip((alpha - 90.0) / 75.0, 0.0, 1.0)
    rgba = np.zeros((ART_H, ART_W, 4), dtype=np.uint8)
    oy, ox = (ART_H - target_h) // 2, (ART_W - target_w) // 2
    rgba[oy : oy + target_h, ox : ox + target_w, :3] = INK
    rgba[oy : oy + target_h, ox : ox + target_w, 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def main() -> None:
    atlas = Image.new("RGB", (ATLAS, ATLAS), IVORY)
    column = None
    with tempfile.TemporaryDirectory(prefix="mahjong-atlas-") as tmp:
        for index, (name, stem) in enumerate(CELLS):
            if stem is None:
                continue
            if stem.startswith("trace:"):
                if column is None:
                    column = upright_column()
                art = trace_figure(column, stem.split(":")[1])
            else:
                raw = Path(tmp) / f"{name}.png"
                render_svg(SVG_DIR / f"{stem}.svg", raw)
                art = recolour(Image.open(raw))
                if name == "circles_9":
                    # Photo reads black on top, red in the middle, green at the bottom.
                    art = art.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            col, row = index % GRID, index // GRID
            x = col * CELL + (CELL - ART_W) // 2
            y = row * CELL
            atlas.paste(art, (x, y), art)
            print(f"cell {index:2d} {name:13s} <- {stem}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    # Flat inks + ivory collapse to a small palette with no visible loss.
    palette = atlas.quantize(colors=64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    palette.save(OUT, optimize=True)


if __name__ == "__main__":
    main()
