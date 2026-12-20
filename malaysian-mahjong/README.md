# Malaysian Mahjong

A tabletop 3D reconstruction of a Malaysian three-player mahjong scene: 84 tiles on a green felt and blue border table, with two rows face-up, four lavender chips and two dice. Built procedurally in Blender 5.3 from one reference photograph.

![Malaysian Mahjong](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres) used by Model Room |
| `scene.blend` | Blender 5.3 source scene with packed textures, collections, lights and cameras |
| `exports/malaysian-mahjong.usdz` | USDZ package for macOS Quick Look and iOS AR |
| `renders/` | Final Cycles views: `hero.png`, `photo.png`, `closeup.png`, `chips.png`, `top-down.png` |
| `references/reference.jpg` | Original reference photo |
| `assets/faces/` · `assets/tex/` | Final tile face and fabric textures |
| `references/mahjong-tiles/` | Minimal CC0 vector source: Malaysian SVG set and licence |
| `scripts/` | Texture, scene, render and export scripts |
| `model.json` · `thumbnail.webp` | Gallery metadata and card image |

## Scene contents

- **Table:** rounded padded mat (1120 × 1120 × 36 mm) with a blue woven border and inset green herringbone felt. Felt top at Z = 1.2 mm.
- **84 tiles:** 24 face-up in the two front rows, 60 face-down (purple backs up) including wall stacks, scatter and hand rows. Every tile is a separate named object; standard size 23 × 33 × 15 mm.
- **Props:** four bevelled lavender chips (Ø 30 × 4.6 mm) and two 14 mm rounded dice with raised dark pips.
- **Studio:** backdrop, four area lights and five cameras; the studio is excluded from the GLB export.

Not included, as agreed: the hand, glasses and phone/case below them.

## Artwork sources

- **10 illustrated faces** (`autumn`, `mouse`, `fei`, `flower4`, `cat`, `summer`, `orchid2`, `plum1`, `winter`, `gongzai`): rectified from the reference photo, cleaned, and saved as 560 × 800 `assets/faces/face_*.png`. `fei` and `gongzai` are each reused for two tiles.
- **5 vector faces** (`green_dragon`, `circles_2`, `circles_5`, `circles_6`, `circles_9`): redrawn from the CC0 Malaysian set at [samoheen/mahjong-tiles](https://github.com/samoheen/mahjong-tiles), tinted to ivory paper. `circles_9` is flipped vertically so its rows read black / red / green like the photo.
- **Fabrics:** generated procedurally by `scripts/gen_fabric.py`.
- **Tile back / felt / border colours:** sampled from the reference (`#882262`, `#47803B`, `#335AB8` working values).

## Rebuild

Run from this folder:

```sh
# 1. Fabric textures → assets/tex/
uv run --with pillow --with numpy python scripts/gen_fabric.py

# 2. Face textures → assets/faces/ (needs ImageMagick, resvg, Pillow and NumPy)
uv run --with pillow --with numpy python scripts/process_textures.py

# 3. Scene + exports: scene.blend, model.glb, exports/malaysian-mahjong.usdz
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
"$BLENDER" --background --factory-startup --python scripts/build_scene.py

# 4. Final views → renders/ (camera names, resolution scale, Cycles samples)
"$BLENDER" --background scene.blend --python scripts/render_views.py -- \
  Cam_Photo,Cam_ThreeQuarter,Cam_TopDown,Cam_Closeup,Cam_Chips 1.0 128
```

`process_textures.py` reads the local `references/reference.jpg`, writes intermediates to a temporary folder and removes them when done. `scripts/build_scene.py` is the single source of truth for layout, geometry, materials, lights and cameras. Render settings: Cycles CPU, 128 samples, adaptive sampling + OpenImageDenoise, Standard view transform.

## Layout

```text
malaysian-mahjong/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/{faces, tex}
├── exports/malaysian-mahjong.usdz
├── renders/{hero, photo, closeup, chips, top-down}.png
├── references/
│   ├── reference.jpg
│   └── mahjong-tiles/        # CC0 Malaysian SVGs + licence
└── scripts/
    ├── gen_fabric.py
    ├── process_textures.py
    ├── build_scene.py
    └── render_views.py
```
