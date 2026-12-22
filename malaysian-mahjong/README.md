# Malaysian Mahjong

A low-poly, studio-lit rebuild of a Malaysian three-player mahjong table, reconstructed tile-for-tile from one reference photograph ([`references/reference.jpg`](references/reference.jpg)). Eighty individually placed tiles — **62 face-up** and **18 face-down** — follow the photograph's exact arrangement: two face-up rows (13 + 11), two tipped columns on the left (10 + 5), nine scattered centre discards, a four-tile far cluster, an eight-tile hand row with a loose side tile on the right, a two-high purple-backed wall with a turned corner column, and the tiles cropped by the right edge. Four lavender chips, two dice and a herringbone felt mat with a blue woven rail complete the scene. The web export is **828 KB**.

![Malaysian Mahjong](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 827,728 bytes (828 KB), 88 nodes, 40 meshes, 7 materials, 5 embedded textures, no lights or cameras |
| `scene.blend` | Editable Blender 5.3 source (517 KB, five packed textures): `Mahjong` tree (`Table`, `Tiles_FaceUp`, `Tiles_FaceDown`, `Chips`, `Dice`) plus the render-only `Studio` |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/photo.png` | 1200 × 1600 player-seat view, framed to mirror `references/reference.jpg` |
| `renders/closeup.png` · `renders/chips.png` · `renders/top-down.png` | Face-up rows close-up; chips and front rows; orthographic plan of the whole layout |
| `model.json` · `thumbnail.webp` | Model Room metadata and the 1600 × 1000 gallery card |
| `assets/tex/faces_atlas.png` | 2304 × 2304 face atlas — 6 × 6 cells (35 designs + one blank ivory), 64-colour palette PNG (152 KB) |
| `assets/tex/felt_{color,normal}.jpg` | 512 px tileable herringbone-twill colour map and 84-quality normal map (one repeat = 96 mm) |
| `assets/tex/blue_{color,normal}.jpg` | 512 px tileable plain-weave colour map and 84-quality normal map (one repeat = 32 mm) |
| `references/reference.jpg` | Original reference photograph |
| `references/mahjong-tiles/` | CC0 Malaysian vector set ([samoheen/mahjong-tiles](https://github.com/samoheen/mahjong-tiles)) and its licence |
| `scripts/process_textures.py` | Rasterises 31 CC0 SVGs with resvg, recolours the inks, flips `circles_9`, traces the four photographed ink figures and packs the palette atlas |
| `scripts/gen_fabric.py` | Procedurally generates the felt and blue-rail colour and normal maps |
| `scripts/build_scene.py` | Single source of truth for geometry, layout, materials, studio lights and five cameras |
| `scripts/check_scene.py` | Read-only audit: 58 checks over collections, every tile's face and orientation, stacking, materials, textures and the GLB |
| `scripts/render_views.py` | Headless Cycles renderer for the named cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `Mahjong` collection tree, with readback stats |

## Size

| Part | Bytes |
| --- | --- |
| Face atlas | 152,027 (2304 px, 64-colour palette PNG; was 107,756 B for 15 faces) |
| Fabric maps (4 JPEGs) | 242,631 |
| Geometry + JSON (36 unique tile meshes instanced over 80 nodes, 2 table, chip, dice) | 343,422 |
| **`model.glb` total** | **827,728 bytes (828 KB)**, 6,460 unique triangles / 13,784 scene triangles |

## Tile faces (35 designs on one atlas)

Every face visible in the photograph is included. All artwork comes from the CC0 Malaysian vector set except four black-ink tokens that set does not contain (traced from the photograph itself).

| Group | Designs |
| --- | --- |
| Seasons and flowers | `spring` (1 春), `summer` (2 夏), `autumn` (3 秋), `winter` (4 冬), `plum1` (梅 1), `orchid2` (兰 2), `flower4` (竹 4) |
| Dragons and winds | `red_dragon` (中), `green_dragon` (發), `white_dragon` (白), `east_wind` (東), `south_wind` (南), `west_wind` (西), `north_wind` (北) |
| Characters | `characters_4` (四萬), `characters_5` (伍萬), `characters_6` (六萬), `characters_7` (七萬) |
| Characters (special) | `fei` (飛 flying joker), `gongzai` (clown joker), `cat`, `mouse` |
| Circles | `circles_1`, `circles_2`, `circles_3`, `circles_4`, `circles_5`, `circles_6`, `circles_7`, `circles_8`, `circles_9` |
| Traced ink tokens | `ink_a`, `ink_b`, `ink_c`, `ink_d` — small black ink figures on four left-column tiles that have no vector equivalent; silhouettes are traced from the photograph |

Atlas layout: 6 × 6 cells of 384 px; each cell holds a 270 × 384 px artwork rect (23:33 tile proportion) on ivory. `circles_9` is flipped vertically so it reads black / red / green top to bottom like the photo. The inks are tuned to the photo: vermilion `#C42522`, tile green `#2C623A`, soft black `#171A1B`, gold `#C98A26`.

## The layout

Table-centred millimetres (+X right, +Y away from the player); yaw is rotation about +Z from the upright pose where the top of the design points +Y (away from the camera). The mat spans x ±412, y ±528 mm; felt x ±356, y ±472 mm.

| Group | Tiles | Orientation | Faces and placement |
| --- | --- | --- | --- |
| Back row | 13 | face-up, upright (~0°) | `autumn, mouse, fei, flower4, green_dragon ×3, cat, summer, orchid2, fei, plum1, winter`; y = −215, x = −187.7 … +96.7, 23.7 mm pitch |
| Front row | 11 | face-up, upright (~0°) | `circles_2 ×2, gongzai, circles_5 ×3, circles_6 ×2, gongzai, circles_9 ×2`; y = −253, x = −164.0 … +73.0, 23.7 mm pitch, centred on the back row |
| Left long column | 10 | face-up, lying turned 90° clockwise (yaw ≈ −90°, design top points right) | near → far: `circles_8` (partly cut by the photo's left edge), `circles_6`, `circles_7`, `ink_a`, `ink_b`, `ink_c`, `ink_d`, `circles_3 ×3`; from (−237.1, 38.3) heading 2.2° right of +Y, 23.9 mm pitch |
| Left short column | 5 | face-up, turned 90° counter-clockwise (yaw ≈ +90°, design top points left); the spring tile is turned the opposite way (yaw ≈ −90°) | near → far: `circles_9`, `circles_8`, `circles_7`, `spring`, `summer`; from (−180.8, 26.2) heading 2° left of +Y, 23.9 mm pitch |
| Centre scatter | 9 | face-up, loose yaws as photographed: `north_wind` +48°, `circles_4` −6°, `circles_4` +4°, `red_dragon` +42°, `green_dragon` −65°, `red_dragon` −90°, `west_wind` 180° (upside-down), `circles_4` −82°, `circles_8` −4° | at (−99.2, 14.9), (−75.6, −38.1), (−66.4, −101.3), (−50.0, 33.2), (−31.8, −56.5), (−3.6, 27.2), (0.7, −27.3), (−3.0, −108.5), (34.0, −55.6) |
| Far cluster | 4 | face-up: `east_wind` (~−10°), `south_wind` (~−8°), `circles_3` (~−8°), `fei` rotated ~82° (lying sideways) | at (−36.0, 305.0), (−18.0, 311.0), (−29.3, 231.3), (−16.9, 166.0) |
| Hand row | 8 | face-up, aligned with the row (heading 16.4° left of +Y, yaw ≈ 106°, design top pointing left) | near → far from (131.8, 154.2), 23.9 mm pitch: `plum1` (梅 1), `circles_1 ×3`, `characters_4, characters_5, characters_6, characters_7` (the last four sit blurred under the player's hand in the photo) |
| Hand side tile | 1 | face-up, yaw ≈ 118° | `gongzai`, at (137.4, 244.0); mostly hidden under the fingers in the photo, face chosen as a valid design |
| Right-edge stack | 2 | face-down, purple back up, stacked two high, yaw ≈ 25° | 2-high stack at (160.0, 206.0); cropped by the photo's right edge so only purple backs are visible |
| Right-edge face-up tile | 1 | face-up, yaw ≈ 24° | at (155.0, 3.0); only a blank ivory corner shows in the photo, so it is given the valid `white_dragon` (白) face |
| Wall | 16 | face-down, purple back up, stacked two high; top tiles at z = 30.15 mm | 7 columns of 2 at 23.9 mm pitch from (118.5, 37.0) heading 15.5° left of +Y (tile yaw ≈ 105.5°), plus one perpendicular corner column of 2 at (66.5, 201.0) flush with the near edge of the wall (yaw ≈ 15.5°) |

Totals: **80 tiles (62 face-up, 18 face-down)**, 4 chips, 2 dice, 1 mat. The previous 84-tile count came from an earlier loose approximation of the photo; the rebuild places every tile that is actually visible.

- **Chips:** four 20-sided lavender discs, Ø 30.0 × 4.6 mm, 156 triangles each, with rounded rims and a light clearcoat, clustered front-left of the rows: (−12, −385), (−28, −410), (−45, −436) and one to the right at (26, −408).
- **Dice:** two 14 mm rounded cubes with 21 raised 8-sided dark-navy pips, 696 triangles; `Die_1` top shows 3, `Die_2` shows 5, at (−228, 374) and (−213.5, 376) near the far-left corner.
- **Tiles:** 23 × 33 × 15 mm, 140 triangles each. A 12-sided rounded-rectangle outline is lofted through six rings: a 3.8 mm magenta back layer, the ivory body with a two-step rounded shoulder and a flat 12-gon face. Face-up tiles stand upright on the felt; face-down tiles are rotated 180° about X so the purple back is on top (all 18), with stacked upper tiles at z = 30.15 mm.
- **Instancing:** the 18 face-down tiles share one `TileMesh_Down`; the 62 face-up tiles reuse 35 `TileMesh_<face>` datablocks. The GLB carries 40 meshes over 88 nodes.
- **Not included, as agreed:** the human hand, the glasses and the phone/case.
- **Mat:** 824 × 1056 × 30 mm padded tabletop mat with a 72 mm corner radius (24-sided outline), a 56 mm royal-blue plain-weave rail raised 2.4 mm above the recessed green felt (712.8 × 944.8 mm), 568 triangles.
- **Materials (7):** `Tile_Ivory` (`#F1EDE0`, roughness 0.24, clearcoat 0.32), `Tile_PurpleBack` (`#94236B`, roughness 0.22, clearcoat 0.34), `Tile_FaceAtlas` (atlas, roughness 0.50), `Chip_Lavender` (`#AA6AE0`, roughness 0.36, clearcoat 0.18), `Dice_Pip` (`#1A1E2C`), `Table_GreenFelt` (colour + normal, roughness 0.92), `Table_BlueBorder` (colour + normal, roughness 0.82). All meshes are closed solids, exported single-sided; no sheen layer is used on cloth because glTF exports `KHR_materials_sheen` with a white tint that washes cloth out in three.js. Extensions used: `KHR_materials_clearcoat`, `KHR_materials_specular`.
- **Studio (render only, never exported):** dark charcoal backdrop, dim blue-grey world, warm key softbox camera-left, cool low fill camera-right, narrow rim strip behind the wall; AgX with the `Punchy` look.
- **Cameras:** `Cam_Hero` (1600 × 1000, 57 mm, exposure +0.62); `Cam_Photo` (1200 × 1600, 67.7 mm, +0.55, at (32.8, −1416.0, 571.2) looking at (−40.1, −118.3, 0)) reproduces the reference photograph's seat and framing; `Cam_Closeup` (1600 × 1100, 36 mm, +0.50); `Cam_Chips` (1500 × 1000, 42 mm, +0.50); `Cam_TopDown` (1200 × 1500, orthographic, 1.17 m span, +0.50).
- **Model Room:** `model.json` uses order 12, a wide card, accent `#365DFF`, exposure 0.95, bloom 0, environment intensity 0.62 and hero direction `[0.4, 0.6, 1]`.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 58 checks, including:

- `Mahjong` holds `Table`, `Tiles_FaceUp`, `Tiles_FaceDown`, `Chips`, `Dice`; `Studio` holds the backdrop, 3 area lights and 5 cameras and nothing from it is exported;
- **80 tiles** (62 face-up + 18 face-down), 4 chips, 2 dice, 2 table meshes, 88 objects from 40 mesh datablocks; the 18 face-down tiles share one mesh, the 62 face-up tiles reuse 35 variant meshes;
- every tile variant measures 23.0 × 33.0 × 15.0 mm, sits on z = 0 and is 140 triangles with 12-gon caps; purple spans z 0–3.8 mm, ivory 3.8–15.0 mm;
- every face-up variant's top cap maps inside the 270 × 384 artwork rect of its own atlas cell;
- exact face lists and orders for the back row, front row, left long column, left short column, centre scatter, far cluster, hand row, hand side tile and right-edge tile;
- orientation checks: left long column yaw 268–272° (turned clockwise); left short column at ~90° counter-clockwise with the `spring` tile at ~272°; scatter yaws including `north_wind` +48°, `west_wind` 180°, `red_dragon` +42° and −90°, `green_dragon` −65°, one `circles_4` turned −82°; `fei` at ~81°; hand row at ~106°;
- the wall is 7 two-high columns along a straight line at 23.5–24.1 mm pitch with yaw ~105.5°, plus a corner column at yaw ~15.5°; 9 upper tiles sit at z = 30.15 mm; all 18 face-down tiles have an upward purple face;
- chips are Ø 30.0 × 4.6 mm, 20-sided, 156 triangles at the four photographed positions; the dice mesh is a 14 mm rounded cube with raised pips at 696 triangles, placed near the far-left corner;
- the mat is 824.0 × 1056.0 mm with slab bottom at −30 mm, felt top at 0.00 mm recessed 2.4 mm, 568 table triangles, felt and rail inset as specified;
- 7 materials, 5 packed textures (atlas 2304², fabric maps 512²), normal maps marked Non-Color; `Cam_Hero` is the active camera;
- `model.glb` on disk: 88 nodes, 40 meshes, 7 materials, 5 images, 80 tile nodes + 4 chips + 2 dice + 2 table nodes, no lights/cameras/animation, 827,728 bytes.

`scripts/export_glb.py` readback: 827,728 bytes; 88 objects; 40 instanced meshes, 6,460 unique triangles (13,784 drawn in scene); bounds 824.0 × 1056.0 × 60.15 mm; 5 embedded images (atlas PNG 152,027 B + 4 JPEGs 27,505 / 102,767 / 42,279 / 70,080 B = 394,658 B of textures, 343,422 B geometry + JSON); extensions used `KHR_materials_clearcoat`, `KHR_materials_specular`.

Model Room was verified with Ardia against a fresh production build on `127.0.0.1:4173` (see the closing run): the gallery card links to `/models/malaysian-mahjong`, the model page loads with no console errors, Hero/Front/Side/Top, Reset and Spin respond, and the GLB download serves the hashed asset with HTTP 200.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Face atlas → assets/tex/faces_atlas.png (needs resvg, Pillow, NumPy)
uv run --with pillow --with numpy python scripts/process_textures.py

# 2. Fabric maps → assets/tex/*.jpg (needs Pillow, NumPy; only if the weave changes)
uv run --with pillow --with numpy python scripts/gen_fabric.py

# 3. Rebuild scene.blend with geometry, layout, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_scene.py

# 4. Audit the scene read-only (58 checks)
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 5. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Photo,Cam_Closeup,Cam_Chips,Cam_TopDown 1.0 128

# 6. Export model.glb from the Mahjong collection and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 7. Republish in Model Room (run in apps/viewer)
pnpm sync && pnpm build
```

## Layout

```text
malaysian-mahjong/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/tex/{faces_atlas.png, felt_color.jpg, felt_normal.jpg, blue_color.jpg, blue_normal.jpg}
├── renders/{hero, photo, closeup, chips, top-down}.png
├── references/
│   ├── reference.jpg
│   └── mahjong-tiles/        # CC0 Malaysian SVGs + licence
└── scripts/
    ├── process_textures.py
    ├── gen_fabric.py
    ├── build_scene.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#6f798e` at intensity `0.676`.
- Lights: 0 directional, 3 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
