# Malaysian Mahjong

A low-poly, studio-lit rebuild of a Malaysian three-player mahjong hand, reconstructed from one reference photograph ([`references/reference.jpg`](references/reference.jpg)). Eighty-four individually placed tiles — two face-up rows of 24 and 60 purple backs-up tiles — sit on a herringbone-felt mat with a blue woven rail, four lavender chips and two dice. Every tile is a 140-triangle faceted solid; every tile face is crisp vector ink drawn from one shared 2048 px atlas. The web export is **579 KB**, down from 10.9 MB in the previous build.

![Malaysian Mahjong](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 579 KB (578,512 bytes), 92 nodes, 20 meshes, 7 materials, 5 embedded textures, no lights or cameras |
| `scene.blend` | Editable Blender 5.3 source (466 KB, packed textures): `Mahjong` tree (`Table`, `Tiles_FaceUp`, `Tiles_FaceDown`, `Chips`, `Dice`) plus the render-only `Studio` |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/photo.png` · `renders/closeup.png` · `renders/chips.png` · `renders/top-down.png` | Player-seat view mirroring the reference photo; front-row close-up; chips and front rows; orthographic plan |
| `model.json` · `thumbnail.webp` | Model Room metadata and the 1600 × 1000 gallery card |
| `assets/tex/faces_atlas.png` | 2048 × 2048 face atlas — 4 × 4 cells (15 designs + one blank ivory), 48-colour palette PNG (108 KB) |
| `assets/tex/felt_{color,normal}.jpg` | 512 px tileable herringbone-twill colour map and 84-quality normal map (one repeat = 96 mm) |
| `assets/tex/blue_{color,normal}.jpg` | 512 px tileable plain-weave colour map and 84-quality normal map (one repeat = 32 mm) |
| `references/reference.jpg` | Original reference photograph |
| `references/mahjong-tiles/` | CC0 Malaysian vector set ([samoheen/mahjong-tiles](https://github.com/samoheen/mahjong-tiles)) and its licence |
| `scripts/process_textures.py` | Rasterises the 15 CC0 SVGs with resvg, tints the inks, flips `circles_9`, and packs the palette atlas |
| `scripts/gen_fabric.py` | Procedurally generates the felt and blue-rail colour and normal maps |
| `scripts/build_scene.py` | Single source of truth for geometry, layout, materials, studio lights and five cameras |
| `scripts/check_scene.py` | Read-only audit: 42 checks over collections, geometry, layout, materials, textures and the GLB |
| `scripts/render_views.py` | Headless Cycles renderer for the named cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `Mahjong` collection tree, with readback stats |

## Size: 10.9 MB → 579 KB

| Part | Previous build | This build |
| --- | --- | --- |
| Tile faces | 15 separate PNGs, 4.2 MB | One 2048 px palette atlas, 108 KB |
| Fabric maps | 4 PNGs, 4.4 MB, unbounded weave noise | 4 JPEGs (two colour, two normal), 243 KB |
| Geometry | 88 unique meshes, ~1.7 MB buffers | 20 unique meshes instanced across 92 nodes, 174 KB buffers + JSON |
| Total `model.glb` | 10,898,844 bytes | 578,512 bytes (−94.7 %) |

## The build

**Low-poly shapes, realistic materials.** Every silhouette is faceted; the finish comes from glossy clearcoat tiles, satin-printed faces, woven cloth normal maps and a three-light studio rig.

- **Tiles:** 23 × 33 × 15 mm, 140 triangles each. A 12-sided rounded-rectangle outline (two segments per corner) is lofted through six rings: a 3.8 mm magenta back layer, the ivory body with a two-step rounded shoulder, and a flat 12-gon face. The back is glossy purple plastic; the body is warm ivory with clearcoat. Face-up tiles stand upright on the felt; face-down tiles are rotated 180° about X so the purple back is on top, with stacked wall tiles lifted 15.15 mm per level.
- **Instancing:** the 60 face-down tiles share one `TileMesh_Down` datablock; the 24 face-up tiles reuse 15 `TileMesh_<face>` datablocks (one per design, with its UVs pointing at its own atlas cell). Blender's glTF exporter emits 16 tile meshes referenced by 84 nodes, so the GLB carries only 3,660 unique triangles (14,344 drawn).
- **Face atlas:** 4 × 4 grid of 512 px cells in a single `Tile_FaceAtlas` material. Each cell holds a 360 × 512 px artwork rect (the 23:33 tile proportion) on ivory, mapped 1:1 onto the tile's flat top. The atlas is a 48-colour palette PNG — flat inks and ivory quantise without visible loss and shrink the file from 320 KB to 108 KB.
- **Artwork:** all 15 designs come from the CC0 Malaysian vector set, which is a clean redraw of the same set photographed in `references/reference.jpg`. The SVGs are rasterised at 360 × 512 with resvg, and the four inks are tuned to the photo (vermilion `#C42522`, tile green `#2C623A`, soft black `#171A1B`, gold `#C98A26`). `circles_9` is flipped vertically so its rows read black / red / green like the photo.
- **Mat:** 824 × 1056 × 30 mm padded tabletop mat with a 72 mm corner radius (24-sided outline), a 56 mm royal-blue plain-weave rail raised 2.4 mm above the green felt, and a recessed felt pad (712 × 944 mm) that tucks under the rail lip. Felt is a tileable herringbone twill (8 columns per 96 mm repeat, baked weave shading plus a normal map); the blue border is a 1 mm plain weave (32 mm repeat). Together they are 568 triangles.
- **Chips:** four 20-sided lavender discs, Ø 30 × 4.6 mm, 156 triangles each, with chamfered rims and a clearcoat finish — a cluster of three plus one to the right, front-left of the face-up rows.
- **Dice:** two 14 mm rounded cubes (two-segment bevel) with 21 raised 8-sided dark-navy pips, 696 triangles; Die_1 shows a 3 on top, Die_2 shows a 5, opposite faces sum to seven.
- **Layout:** tile positions follow the photograph on a 824 × 1056 mm mat (felt spans x ±356, y ±472 mm):

| Group | Count | Placement (table-centred mm) |
| --- | --- | --- |
| Face-up back row | 13 | `autumn, mouse, fei, flower4, green_dragon ×3, cat, summer, orchid2, fei, plum1, winter` at y = −215, x = −187.7 … +96.7, 23.7 mm pitch |
| Face-up front row | 11 | `circles_2 ×2, gongzai, circles_5 ×3, circles_6 ×2, gongzai, circles_9 ×2` at y = −253, x = −160 … +77 |
| Left long column | 10 | From (−221.5, −55) heading 6.4° right of +Y, 33.7 mm pitch |
| Left short column | 5 | From (−157.5, −75) heading 3° right of +Y |
| Centre scatter | 9 | Loosely scattered around (−20, −50) with ±1° yaw jitter |
| Far cluster | 4 | Near the top centre, y = 184 … 337 |
| Right wall | 16 | 8 two-high stacks heading 12.4° left of +Y from (146.5, 35), plus one rotated corner stack |
| Top-right hand row | 12 | 11 in line from (176.5, 100) leaning left + 1 side tile |
| Frame-edge tiles | 2 | (221.5, 412) and (191.5, 20), matching the two tiles clipped at the photo's right edge |
| Chips | 4 | (−17.5, −376), (−35.5, −403), (−53.5, −430), (24.5, −404) |
| Dice | 2 | (−195, 362) and (−180.5, 360.5) |

- **Not included, as agreed:** the hand, the glasses and the phone/case beneath them.
- **Materials (7):** `Tile_Ivory` (`#F1EDE0`, roughness 0.24, clearcoat 0.32), `Tile_PurpleBack` (`#94236B`, roughness 0.22, clearcoat 0.34), `Tile_FaceAtlas` (atlas, roughness 0.50), `Chip_Lavender` (`#B077DE`, roughness 0.34, clearcoat 0.22), `Dice_Pip` (`#1A1E2C`), `Table_GreenFelt` (colour + normal, roughness 0.92), `Table_BlueBorder` (colour + normal, roughness 0.82). All meshes are closed solids, exported single-sided.
- **Web notes:** the fabric materials deliberately carry no sheen layer — glTF exports `KHR_materials_sheen` with a white tint that washes the cloth out in three.js. The exporter emits `KHR_materials_clearcoat` (plastics) and `KHR_materials_specular` only.
- **Studio (render only, never exported):** dark charcoal backdrop, a dim blue-grey world, a warm key softbox camera-left, a cool low fill camera-right and a narrow rim strip behind the wall. AgX with the `Punchy` look.
- **Cameras:** `Cam_Hero` (1600 × 1000, 57 mm, exposure +0.62) frames the whole mat on a 50° azimuth; `Cam_Photo` (1200 × 1600, 62 mm, +0.55) sits at the player's seat like the reference; `Cam_Closeup` (1600 × 1100, 36 mm, +0.50) closes on the two face-up rows; `Cam_Chips` (1500 × 1000, 42 mm, +0.50); `Cam_TopDown` (1200 × 1500 orthographic, 1.17 m vertical span, +0.50).
- **Model Room:** `model.json` uses order 2, a wide card, accent `#365DFF`, exposure 0.95, bloom 0, environment intensity 0.62 and hero direction `[0.40, 0.60, 1]`.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 42 checks, including:

- `Mahjong` holds `Table`, `Tiles_FaceUp`, `Tiles_FaceDown`, `Chips`, `Dice`; `Studio` holds the backdrop, 3 area lights and 5 cameras and nothing from it is exported;
- 24 face-up + 60 face-down = 84 tiles, 4 chips, 2 dice, 2 table meshes (92 objects from 20 mesh datablocks; the 60 face-down tiles share one mesh, the face-up tiles use 15);
- every tile variant measures 23.0 × 33.0 × 15.0 mm, sits on z = 0 and is 140 triangles with a 12-gon cap; purple spans z 0–3.8 mm and ivory 3.8–15.0 mm;
- every face-up mesh maps its single top cap inside the 360 × 512 artwork rectangle of its own atlas cell; back-row and front-row orders match the reference photo; rows are 38 mm apart on a 23.7 mm pitch;
- all face-up tiles are upright and all face-down tiles are flipped with an upward-facing purple face (60/60); tiles rest at z = 0 / 15.0 mm with 9 upper stack tiles at 30.15 mm; every tile lies inside the felt;
- chips are Ø 30.0 × 4.6 mm, 20-sided, 156 triangles at the four reference positions; the dice mesh is a 14 mm rounded cube with raised pips at 696 triangles;
- the mat is 824.0 × 1056.0 mm with slab bottom at −30 mm, felt top at 0.00 mm recessed 2.4 mm below the rail, 568 table triangles; felt and rail are inset as specified;
- 7 materials, 5 packed textures (atlas 2048², fabric maps 512²), normal maps marked Non-Color; `Cam_Hero` is the active camera;
- `model.glb` on disk: 92 nodes, 20 meshes, 7 materials, 5 images, 84 tile nodes + 4 chips + 2 dice + 2 table nodes, no lights/cameras/animation, under 1 MB.

`scripts/export_glb.py` readback: 578,512 bytes; 92 objects, 20 instanced meshes, 3,660 unique triangles across the 20 meshes (14,344 scene triangles); bounds 824.0 × 1056.0 × 60.15 mm; 5 embedded images (atlas PNG 107,756 B; JPEGs 27,505 / 102,767 / 42,279 / 70,080 B) = 350,387 B of textures and 174,461 B of geometry + JSON; extensions used `KHR_materials_clearcoat`, `KHR_materials_specular`.

Model Room was verified with Ardia against a fresh production build on `127.0.0.1:4173`:

- the gallery lists 12 scenes and the Malaysian Mahjong card links to `/models/malaysian-mahjong` with the 579 KB label;
- the model page reaches `aria-busy="false"` with a live WebGL canvas and no console errors (the only console message is three.js's own `THREE.Clock` deprecation warning);
- Hero, Front, Side and Top buttons/keys switch views and Reset returns to Hero; Spin toggles auto-rotate on and off;
- the GLB download link serves the hashed asset with HTTP 200 (`model/gltf-binary`, 578,512 bytes).

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Face atlas → assets/tex/faces_atlas.png (needs resvg, Pillow, NumPy)
uv run --with pillow --with numpy python scripts/process_textures.py

# 2. Fabric maps → assets/tex/*.jpg (needs Pillow, NumPy)
uv run --with pillow --with numpy python scripts/gen_fabric.py

# 3. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_scene.py

# 4. Audit the scene read-only (42 checks)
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
