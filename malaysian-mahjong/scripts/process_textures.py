"""Build the tile-face texture atlas from the CC0 Malaysian vector set.

Run: uv run --with pillow --with numpy python scripts/process_textures.py

All 15 tile designs in the reference hand live in a single 2048 x 2048 atlas
(4 x 4 cells of 512 px, the last cell is blank ivory). Every SVG is a public
domain vector drawing from references/mahjong-tiles (samoheen/mahjong-tiles),
which is a clean redraw of the same Malaysian set that sits on the table in
references/reference.jpg. Rasterising vectors keeps the inks crisp at any zoom
and compresses far better than fifteen rectified photo crops.

Output: assets/tex/faces_atlas.png
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SVG_DIR = ROOT / "references" / "mahjong-tiles" / "malaysia" / "svg"
OUT = ROOT / "assets" / "tex" / "faces_atlas.png"

# Atlas order, left to right, top to bottom. Keep in sync with FACE_CELLS in build_scene.py.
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
    ("blank", None),
]

ATLAS = 2048
GRID = 4
CELL = ATLAS // GRID          # 512 px
ART_W, ART_H = 360, 512       # 360 / 512 = 0.703, close to the 23 x 33 mm tile face
IVORY = (244, 240, 228)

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


def main() -> None:
    atlas = Image.new("RGB", (ATLAS, ATLAS), IVORY)
    with tempfile.TemporaryDirectory(prefix="mahjong-atlas-") as tmp:
        for index, (name, stem) in enumerate(CELLS):
            if stem is None:
                continue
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
            print(f"cell {index:2d} {name:13s} <- {stem}.svg")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    # Flat inks + ivory collapse to a small palette with no visible loss, which
    # cuts the 2048 px atlas from ~320 KB to ~105 KB.
    palette = atlas.quantize(colors=48, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    palette.save(OUT, optimize=True)


if __name__ == "__main__":
    main()
