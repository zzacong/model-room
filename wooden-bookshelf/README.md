# Margin Notes

A small walnut bookshelf built board by board in Blender 5.3 and populated with a curated library of seventy books. The case stands exactly 1.20 m wide, 0.30 m deep and 1.80 m tall: a soft-beveled walnut carcass over a recessed plinth, a solid quarter-sawn oak back panel, and four evenly spaced shelf boards. Cloth-, leather- and paper-bound books stand upright, lean against their neighbours and gather in one three-book horizontal stack, while a terracotta pot of pink-tipped echeveria keeps watch from the top shelf. Every board, cover, leaf and light is generated from code.

![Margin Notes](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 3.1 MB, 85 meshes, 56,040 triangles, 39 materials, 6 embedded textures, no lights or cameras |
| `scene.blend` | Editable Blender source with packed textures, live board bevels, `BookshelfSetup` and `Studio` collections |
| `renders/hero.png` | Final 1200 × 1500 (4:5) Cycles hero still |
| `renders/detail.png` · `renders/elevation.png` · `renders/back.png` | Top-shelf succulent close-up, near-front orthographic elevation and three-quarter rear view of the solid back |
| `assets/textures/walnut_{basecolor,orm,normal}.png` | 1024 × 1024 tileable oiled-walnut albedo, roughness/metallic and grain-relief maps |
| `assets/textures/oak_{basecolor,orm,normal}.png` | 1024 × 1024 tileable quarter-sawn oak set for the back panel |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1200 × 1500 card image |
| `scripts/make_textures.py` | Generates both tileable wood texture sets |
| `scripts/build_bookshelf.py` | Procedural scene builder (case, shelves, 70 books, succulent, studio, cameras) |
| `scripts/check_fit.py` | Read-only geometry audit: dimensions, shelf spacing, back panel, book poses, contacts and triangle intersections |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `BookshelfSetup` collection |

## The build

Overall size is exactly 120.0 × 30.0 × 180.0 cm. Geometry and studio live in separate collections; `Studio` is never exported.

- **Walnut case (`Carcass_*`):** a 1.20 × 0.30 × 0.026 m top cap over two 24 mm side panels, a 24 mm bottom panel and a 60 mm plinth inset 20 mm from the front and sides for a shadow reveal. Every board is a box-projected UV mesh with a live Bevel (2–3 mm, 2–3 segments, arc mitres) and Weighted Normal modifier. Grain runs along the length of each board: horizontally on the top, bottom, plinth and shelves, vertically on the sides.
- **Solid back (`Carcass_Back`):** one closed 12 mm quarter-sawn oak board, 1.152 × 1.69 m, seated flush with the rear at y = 0.138–0.150 m between the sides, bottom and top. It carries the lighter oak material so the bays read bright and deep behind the books.
- **Four evenly spaced shelves (`Shelf_1`–`Shelf_4`):** 22 mm walnut boards spanning the full 1.152 m interior, 0.276 m deep with their front edges set back 12 mm behind the case front. Their top surfaces sit at 0.4264, 0.7688, 1.1112 and 1.4536 m — an exact 0.3424 m pitch with a 0.3204 m clear opening in all five bays (the bottom panel top at 0.084 m and the top cap underside at 1.774 m close the stack). The fourth board is the top shelf that holds the succulent.
- **Seventy books (`Book_01`–`Book_70`):** 54 upright, 13 leaning at 12°–15° and one horizontal stack of three on the third bay (saffron over teal over rose, bottom to top; 12.1 cm tall). Heights run 23.8–29.8 cm, thicknesses 2.6–5.2 cm and depths 17.5–22.0 cm across 26 cover colours: 17 woven cloths, 3 leathers and 6 paper wraps.
  - Each book is one closed mesh with a U-shaped cover extruded along its height, a rounded spine (6-segment quarter arcs) and a recessed page block in cream or aged paper.
  - Cloth hardcovers carry four foil rules near the head and tail. Leather bindings carry two to four raised bands that wrap onto the boards, each flanked by foil rules. Paperbacks have a thin flat spine.
  - Upright books are placed by their true footprint including raised-band width; each leaning book is rotated about Y and solved so its lowest edge rests on the shelf and its upper corner stops 0.8 mm from the neighbour it leans on. Stack layers are nested within the book below.
- **Potted succulent (`Succulent_*`):** a 48-sided lathe terracotta saucer and tapered pot with a rolled rim, a domed soil disc and nine low-poly limestone/slate pebbles. The echeveria is a 79-leaf rosette: 41 leaves in six golden-offset rings from open outer leaves to an upright core, plus a 38-leaf pup. Leaves are swept lens-section meshes with an upward bend and cupped edges, coloured deep sage outside, soft sage inside and blush at every tip. Total height 17.8 cm above the top shelf, footprint 19.1 × 18.6 cm.
- **Wood textures:** `make_textures.py` builds both 1024² sets from FFT-filtered tileable noise: warped growth rings for flat-sawn walnut figure, long anisotropic fibre streaks, sparse open pores and broad heartwood colour drift, with roughness and normal maps derived from the same fields. Walnut mean albedo is sRGB (68, 42, 25), oiled roughness ≈ 0.45; oak is sRGB (108, 77, 47) with calmer grain.
- **Studio (`Studio`, not exported):** a warm plaster cyclorama with subtle procedural mottling, a low warm world fill and six area lights — a large warm window key camera-left, a cool right fill, a top softbox for book tops, a warm rim kicker on the right flank, a backdrop wash and a rear softbox. `AgX` with the `Medium High Contrast` look keeps the walnut rich and the covers saturated.
- **Cameras:** `Cam_Hero` (62 mm, 1200 × 1500, 25° azimuth, 11° elevation) frames the full case at 82% height; `Cam_Detail` (80 mm, 1600 × 1000) closes in on the top shelf; `Cam_Elevation` is a near-front orthographic view (1000 × 1400, 2.04 m frame) documenting the even shelf spacing; `Cam_Back` (62 mm, 1200 × 1500) shows the solid oak back. For the rear view `render_views.py` turns the cyclorama 180° so the rear camera has its own seamless backdrop, and adds +0.45 EV.
- **Web tuning:** `model.json` uses a tall 4:5 card, exposure 0.72, environment intensity 0.62, no bloom and a `[0.44, 0.19, 1]` hero direction so the dark walnut and cloth colours hold up under Model Room's studio environment. The GLB carries the same packed wood albedo, ORM and normal maps plus `KHR_materials_sheen` for the cloth covers.

## Verification

`scripts/check_fit.py` opens `scene.blend` read-only and audits the evaluated geometry:

- case bounds are 1.20 × 0.30 × 1.80 m; shelf pitch is identical to within 0.1 mm and every bay has a 0.3204 m clear opening;
- the oak back panel is one closed solid covering the full 1.152 × 1.69 m rear opening;
- 70 books = 54 upright + 13 leaning + one stack of 3 layers; every book is a closed solid resting on its shelf or the layer below;
- all 13 leaning books touch a neighbour (0.80 mm top clearance) and leave at least 22.2 mm of headroom below the shelf above;
- triangle-BVH overlap is zero for book–book, book–case/shelf, book–succulent and succulent–wall pairs;
- the succulent saucer rests on the top shelf and the plant stays inside the bay.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the walnut and oak texture sets (only needed if the recipe changes)
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_bookshelf.py

# 3. Audit the fit: dimensions, shelf spacing, back panel, poses, contacts and intersections
"$BLENDER" -b scene.blend --python scripts/check_fit.py

# 4. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Elevation,Cam_Back 1.0 160

# 5. Export model.glb from BookshelfSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
wooden-bookshelf/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{walnut, oak}_{basecolor, orm, normal}.png
├── renders/{hero, detail, elevation, back}.png
└── scripts/
    ├── make_textures.py
    ├── build_bookshelf.py
    ├── check_fit.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#99938b` at intensity `0.628`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
