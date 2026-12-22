# The Verdant Crucible

A low-poly isometric diorama of an alchemist's workshop, built procedurally in Blender 5.3. A 2.0 × 2.0 × 0.15 m stone-tile plinth with chamfered edges carries an open corner room enclosed by two perpendicular 1.6 m plank walls. In the corner, an iron cauldron sits on a stone hearth over glowing embers and bubbles with emissive green elixir and mint steam. Around it: a cluttered oak workbench under a hanging lantern, a bookcase of 26 books (eight of them leaning 15°–23°), a wall shelf of jars, twelve glossy potion bottles in five colours, a glowing rune-engraved floor sigil, a crystal cluster, a crystal ball on a banded chest, ingredient sacks, stacked crates, an oak barrel, potted mushrooms, herbs, a cobweb, a banner, a ladder, a broom and more. The hero shot is an orthographic isometric camera (elevation 35.264°, azimuth 45°) on a pure black world, lit only by lamps: a warm lantern point light and practicals against a cool blue area-light fill. Every face is flat shaded; the whole diorama is 12,390 triangles.

![The Verdant Crucible](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 888,976 bytes (0.848 MB), 73 nodes / 72 meshes, 12,390 triangles, 102 materials, 0 textures, 0 animations, cameras or lights |
| `scene.blend` | Editable Blender source with the `AlchemistsWorkshop` collection tree (root empty, `Base_Plinth`, `Wall_Left`, `Wall_Right` and the child `Props` collection of 69 meshes) and the render-only `Studio` collection (8 lights, 3 cameras, black world) |
| `renders/hero.png` | Final 1200 × 1500 portrait hero still, orthographic isometric camera on black (96 samples, Cycles GPU) |
| `renders/detail.png` | 1600 × 1000 close-up of the cauldron, hearth, workbench clutter, bottles and tilted books |
| `renders/top.png` | 1200 × 1200 straight-down orthographic plan of the base and prop layout |
| `renders/wireframe.png` | 1600 × 1000 hidden-line wireframe pass of the `Cam_Detail` framing (emissive triangle wires over matte shells) |
| `model.json` · `thumbnail.webp` | Gallery manifest (tall 4:5 card, accent `#7CF2A0`, Model Room overrides) and 1200 × 1500 WebP card compressed from `renders/hero.png` |
| `assets/report.json` | Complete audit record written by `scripts/check_scene.py`: 61 checks, measured tables, prop/book/bottle/lamp lists, GLB read-back and render measurements |
| `assets/glb_report.json` | GLB read-back record written by `scripts/export_glb.py` |
| `scripts/build_workshop.py` | Procedural scene builder: base, walls, 69 props, placement, lamps, cameras, world, render settings |
| `scripts/workshop_kit.py` | Shared palette (102 Principled materials), deterministic hash jitter, matrix helpers and the flat-shaded `MeshBuilder` |
| `scripts/check_scene.py` | Read-only audit of `scene.blend`, `model.glb`, `model.json` and the renders; writes `assets/report.json`; exits 0 only when all checks pass |
| `scripts/render_views.py` | Headless Cycles renderer for `Cam_Hero`, `Cam_Detail`, `Cam_Top` and the `wire` pass (Metal GPU with CPU fallback) |
| `scripts/export_glb.py` | Headless GLB exporter for the `AlchemistsWorkshop` tree plus GLB read-back verification |

## The build

Everything is generated from code and deterministic (hash-driven jitter, no random state). Geometry lives in `AlchemistsWorkshop` → `Props`; `Studio` holds lamps, cameras and the world and is never exported. All 72 diorama meshes are flat shaded (6,869 polygons, 0 smooth polygons); the `MeshBuilder` writes every face with `use_smooth = False`, so neither the `.blend` nor the exported normals carry smooth shading.

- **Base (`Base_Plinth`, 684 tris):** a 2.0 × 2.0 × 0.15 m plinth (x,y ∈ [−1, 1], z ∈ [0, 0.15]). The bevelled bed is a 2.0 × 2.0 × 0.138 m box with 0.022 m chamfers on all twelve edges: eight 45° edge bands (four top, four bottom), four vertical corner chamfers and eight corner facets; the top face sits at z = 0.138 m with half-extent 0.978 m. On it sits an 8 × 8 field of 64 individual stone tiles with 12 mm grout gaps, five tile tones (slate, blue, mauve, light, dark) picked by hash, tops jittered between 0.145 and 0.150 m so the base tops out at exactly 0.150 m.
- **Walls (`Wall_Left`, `Wall_Right`, 156 tris each):** each 2.0 m long, 1.6 m tall (z 0.150 → 1.750), built in a wall frame whose local +x runs along the wall and local −y points into the room. Six vertical plank boards per wall (widths 0.281–0.351 m on the left, 0.291–0.351 m on the right, 9 mm gaps, four timber tones, proud relief 0–6 mm) sit over a dark backing board, clamped by a 0.11 m skirting board, a 0.07 m top cap flush with the plinth edge, a mid rail at 0.82 m and three posts. `Wall_Left` stands on the plinth's back-left edge (outer face x = −0.978, inner face x = −0.853) running along +Y; `Wall_Right` stands on the back-right edge (outer face y = +0.978, inner face y = 0.853) running along +X. Their directions meet at exactly 90.000° (and so do their inward normals); they overlap by 0.125 × 0.125 m in the back corner, leaving the front two edges open to the camera.
- **Hearth, cauldron and steam (`Prop_Hearth` 288 tris, `Prop_Cauldron` 640 tris, `Prop_Steam_Wisps` 320 tris):** an octagonal two-step stone hearth at (−0.30, 0.28) with an emissive ember bed, six radial logs with end-grain caps and 12 glowing ember/charcoal chunks. The 12-sided iron cauldron stands on three stubby legs with two lug-and-ring handles, a domed `Emit_Elixir` liquid surface (42 faces at mean world z 0.5386 m) and **12 bubble shells** (`Emit_Bubble`, 240 faces, centres 0.012–0.133 m above the liquid), plus two popping bubbles and three small elixir drips on the rim. Seven faceted `Emit_Steam` puffs rise to z = 1.180 m.
- **Workbench and clutter (`Prop_Workbench` 358 tris + 6 clutter props + 4 bottles):** at (−0.648, −0.34) against the left wall, rotated 90°: three 0.74 × 0.405 m top planks at z = 0.69 m, four legs, aprons, a drawer with a brass knob, a two-board lower shelf carrying a crate, two books and a clay jug. On its top stand `Prop_Alembic` (glass flask, copper swan neck, tripod and ember burner), `Prop_Candles` (three candles on a brass dish), `Prop_Brass_Scales` (balance with two pans and gold weights), `Prop_Mortar_Pestle`, `Prop_Tongs` and `Prop_Scrolls`, plus potion bottles 01–04.
- **Bookcase and tilted books (`Prop_Bookshelf` 288 tris + 26 `Prop_Book_*`):** a 0.64 m wide, 1.22 m tall timber bookcase against the right wall at x = −0.18 with a teal-painted three-plank back, four compartments and two small shelf jars. **26 books**: 18 upright (0°) and 8 leaning to the right at **15°, 17°, 18°, 19°, 20°, 21°, 22° and 23°**. Each book is a separate mesh (spine, two covers, page block, optional gold spine bands) positioned by a layout solver that guarantees clearance, a seat on the shelf board and physical support: four leaning books rest their top edge on the next upright book, four rest on the bookcase side panel. Tilt is measured twice in the audit (object matrix axis vs. world-space centroid axis of the top and bottom faces) and agrees with the stored design angle to < 0.01°.
- **Potion bottles (`Prop_PotionBottle_01` … `_12`):** exactly twelve, five bottle shapes (round flask, conical flask, tall vial, square apothecary, teardrop) in **five colours**: green ×3 (`Potion_Green` #36D96A), amber ×3 (`Potion_Amber` #FF9F1C), cyan ×2 (`Potion_Cyan` #1FC9E8), magenta ×2 (`Potion_Magenta` #EE3FB4) and violet ×2 (`Potion_Violet` #9760FF). Liquid materials use roughness 0.10, coat 0.8, alpha 1.0 and zero transmission; every bottle also carries opaque coat-gloss `Glass_Pale` (roughness 0.08, coat 1.0), a cork and (on most shapes) a paper label. No other prop uses a `Potion_*` material. Four bottles stand on the workbench, three on the top crate lid, two on the barrel lid, two on the wall shelf and one on the stool — each verified to sit on its support top within 1.5 mm.
- **Hanging lantern (`Prop_Hanging_Lantern`, 374 tris) and warm point light:** an iron wall plate, 0.36 m arm, diagonal brace, six-link chain, pagoda cap, four-post cage, opal glass panes (`Emit_Lantern_Glass`) and a faceted flame (`Emit_Flame_Lantern`) hang from the left wall at (−0.888, −0.30, 1.57), over the workbench. The real point light `Light_Lantern_Warm` (POINT, 26 W, #FFA24A, linear (1.0, 0.3613, 0.0685), radius 0.035 m) sits at (−0.553, −0.30, 1.24), 9 mm from the measured flame centroid and inside the lantern cage.
- **Lamps (`Studio`, 8 lights):** three warm practicals — `Light_Lantern_Warm` (26 W), `Light_Hearth_Embers` (6 W, #FF6A2A, R/B 43.19) and `Light_Candles_Warm` (2.2 W, #FFC46B) — plus two coloured cool practicals (`Light_Cauldron_Elixir` 8 W green; `Light_Orb_Glow` 1.4 W cyan) and a three-lamp **cool fill rig**: `Light_Fill_Cool` (AREA disc, 3.0 m, 155 W, #86AEFF, B/R 4.195), `Light_Rim_Cool` (AREA disc, 2.4 m, 72 W, #6F9BFF, B/R 6.291) and `Light_Top_Frost` (AREA disc, 1.8 m, 55 W, #C4D4FF, B/R 1.812). The lantern's warm R/B (14.60) is 3.48× the cool fill's B/R (4.195); summed cool fill power (282 W) is more than 8× the lantern's 26 W.
- **World, render and cameras (`Studio`):** world `Workshop_Black_World` with Background colour exactly (0, 0, 0), strength 0.0 and `world.color` (0, 0, 0); opaque film; Cycles (Metal GPU, CPU fallback), 96 samples, adaptive 0.02, OpenImageDenoise, 6 max bounces, `Standard` view transform, exposure 0.0. `Cam_Hero` is orthographic: direction (0.57735, −0.57735, 0.57735), i.e. **elevation 35.26439°** (atan 1/√2) and **azimuth 45.00000°** (measured from −Y toward +X); **rotation_euler (XYZ) = (54.73561°, −0.00001°, 45.00000°)** — nominal (54.7356°, 0°, 45°), where Rx = 90° − elevation and Rz = azimuth. With Blender's AUTO sensor fit on a portrait 1200 × 1500 frame, `ortho_scale = 3.70644` is the vertical frame size (frame 2.965 × 3.706 m), auto-fitted to all diorama vertices with 6% margin: NDC x ∈ [−0.9434, 0.9434], y ∈ [−0.8188, 0.8188] (margins 2.83% left/right, 9.06% top/bottom). `Cam_Detail` (PERSP 50 mm, 1600 × 1000) frames the cauldron and workbench; `Cam_Top` (ORTHO, scale 2.24, 1200 × 1200) looks straight down.
- **Scene dressing (all separate props):** wall shelf with four jars and brackets (494 tris), firewood stack (120), hanging herbs (286), corner cobweb (168), plum banner with gold border and elixir-flask crest (154), wall tool rack with copper ladle, iron skillet and brass keys (338), ladder (84), broom (150), banded chest (176), crystal ball on brass tripod (192), skull candle on the bookcase cornice (318), three burlap ingredient sacks (428), two stacked crates (456), oak barrel (314), potted mushrooms with two glowing sprouts (562), six-crystal aqua/violet cluster (260), three-legged stool (108), rune-engraved floor sigil with pentagram and eight glyphs (208) and a woven strip rug with fringe (60).
- **Web export (`export_glb.py`) and Model Room settings:** only the `AlchemistsWorkshop` tree is selected. The GLB is 888,976 bytes (0.848 MB): 73 nodes (root `AlchemistsWorkshop` + 72 mesh nodes, 71 with TRS transforms), 72 meshes, 305 primitives, 12,390 triangles (props subtotal 11,394; largest prop node `Prop_Cauldron` 640), 102 materials (all used, all opaque PBR, `doubleSided`), 0 textures, 0 images, 0 animations, skins, cameras or punctual lights. Extensions used: `KHR_materials_clearcoat` (potions, glass, some coated liquids) and `KHR_materials_emissive_strength` (11 of the 13 emissive materials — the two dim ones, `Emit_Cobweb` 0.07 and `Emit_Steam` 0.5, fold their strength into `emissiveFactor`); nothing is required. Attributes: `POSITION` + `NORMAL` only. Bounds in glTF Y-up: [−1, 0, −1] → [1, 1.75, 1]; converted back to Blender: [−1, −1, 0] → [1, 1, 1.75] m. `model.json`: title "The Verdant Crucible", 304-char description, tags Low-poly diorama / Alchemist / Isometric / Emissive / Procedural, shape `tall`, accent `#7CF2A0`; viewer `defaultView: hero`, `exposure: 1.08`, `bloom: 0.45`, `bloomThreshold: 0.8`, `environmentIntensity: 0.6`, `heroDirection: [0.5774, 0.5774, 0.5774]`. The glTF/Three.js conversion of the Blender camera direction is (x, y_up, z) = (x_blender, z_blender, −y_blender): (0.57735, −0.57735, 0.57735) → **[0.5774, 0.5774, 0.5774]**, the classic (1, 1, 1) isometric direction, so Model Room's Hero preset reproduces the 45° azimuth, 35.264° elevation view looking at the back corner.

## Report

All figures below were measured from the saved artifacts — `scene.blend` evaluated meshes, `model.glb` read back from disk, `model.json`, `renders/*.png` and `thumbnail.webp` — by `scripts/check_scene.py`; the full record is `assets/report.json` (61 / 61 checks PASS, exit code 0). Scope note: "diorama" means the `AlchemistsWorkshop` tree (Base_Plinth + Wall_Left + Wall_Right + the 69 `Prop_*` meshes in `Props`); the `Studio` collection (8 lamps, 3 cameras, world) contains no geometry (0 triangles) and is excluded from base, wall and prop figures.

| Requested figure | Measured | Status |
| --- | --- | --- |
| Base: 2.0 × 2.0 × 0.15 m with chamfered edges | `Base_Plinth` (diorama root, not studio) bounds min (−1.0000, −1.0000, 0.0000), max (1.0000, 1.0000, 0.1500) m → **2.000 × 2.000 × 0.150 m**. Chamfer geometry: **8 edge-bevel bands at 45.0°**, **4 vertical corner chamfers**, **8 corner facets**; chamfer size **0.0220 m** (outer half-extent 1.0000 → bed top half-extent 0.9780, bed top z 0.1380). Top: 64 stone tiles (8 × 8) in 5 tones, tops 0.145–0.150 m. 684 tris, 346 polygons | **PASS** |
| Two perpendicular plank walls, each 1.6 m tall | `Wall_Left`: z 0.150 → 1.750, **height 1.6000 m**, size 0.125 × 2.000 × 1.600 m, along-wall direction (0, 1, 0), inward normal (1, 0, 0), **6 plank boards** (widths 0.281–0.351 m, 4 tones); `Wall_Right`: z 0.150 → 1.750, **height 1.6000 m**, size 2.000 × 0.125 × 1.600 m, along-wall direction (1, 0, 0), inward normal (0, −1, 0), **6 plank boards** (0.291–0.351 m, 4 tones). Angle between walls **90.00000°**; angle between inward normals **90.00000°**; corner overlap 0.125 × 0.125 m; 156 tris each | **PASS** |
| ≥ 25 distinct props with per-prop table (name, triangles, material count) | **69 props** = distinct named `Prop_*` mesh objects in the `Props` collection: 7 core, 6 bench clutter, 26 books, 12 potion bottles, 18 decor (plus 3 non-prop diorama parts: base + 2 walls). Full table below | **PASS** |
| Every prop < 800 triangles | **PASS — 0 props over limit**; largest prop **`Prop_Cauldron` = 640 triangles** (5 materials); next: `Prop_Potted_Mushrooms` 562, `Prop_Wall_Shelf_Jars` 494, `Prop_Alembic` 458, `Prop_Crates` 456; smallest `Prop_Book_*` 48 | **PASS** |
| Cauldron with emissive green bubbling liquid | `Prop_Cauldron` 640 tris. `Emit_Elixir`: base #3BEA6B, emission #55F57E (linear 0.0908, 0.9131, 0.2086), strength 2.0, **42 liquid faces** at mean world z 0.5386 m; G/R = 10.05. **12 bubble shells** (`Emit_Bubble`, emission #9BFFBC, strength 2.0, 240 faces, centres +0.012 … +0.133 m above liquid). `Prop_Steam_Wisps`: 320 `Emit_Steam` faces, top z 1.1803 m (+0.64 m above liquid). Sits on `Prop_Hearth` (288 tris, ember bed + 12 glowing chunks) | **PASS** |
| Cluttered workbench (several tools/vessels) | `Prop_Workbench` 358 tris, top z 0.690 m, top rect x −0.851…−0.418, y −0.710…0.030 m. On it: **6 tool/vessel props** — `Prop_Alembic`, `Prop_Candles`, `Prop_Brass_Scales`, `Prop_Mortar_Pestle`, `Prop_Tongs`, `Prop_Scrolls` — plus **4 bottles** (01–04); all 10 verified to stand on the 0.690 m top inside its footprint | **PASS** |
| Exactly 12 glass potion bottles in ≥ 4 colours | **12** `Prop_PotionBottle_01`…`_12` (indices 1–12, no other `Potion_*` users), **5 distinct colours**: green ×3, amber ×3, cyan ×2, magenta ×2, violet ×2. Liquid roughness 0.10, coat 0.8, alpha 1.0, transmission 0.0; each pairs its colour with `Glass_Pale` (roughness 0.08, coat 1.0) and a cork. Supports: workbench ×4, crates ×3, barrel ×2, wall shelf ×2, stool ×1 (all seated within 1.5 mm) | **PASS** |
| Bookshelf of tilted books (measure tilt angles) | `Prop_Bookshelf` 288 tris holds **26 books** (`Prop_Book_01`…`_26`): 18 upright at 0.00° and **8 leaning at 15.00°, 17.00°, 18.00°, 19.00°, 20.00°, 21.00°, 22.00°, 23.00°** (matrix tilt = geometry tilt = design tilt within 0.01°). 4 lean on the next upright book, 4 on the side panel; no overlaps; all seated on shelf boards and inside clear widths/heights | **PASS** |
| Hanging lantern acting as a warm point light | `Prop_Hanging_Lantern` 374 tris (bracket on left wall, 6-link chain, cage, 12 `Emit_Flame_Lantern` faces at 7.0, 4 `Emit_Lantern_Glass` faces at 3.0); bounds z 1.131–1.686 m; flame centroid (−0.553, −0.300, 1.249). **`Light_Lantern_Warm`: POINT, 26.0 W, #FFA24A, linear (1.000, 0.361, 0.069), R/B 14.60, radius 0.035 m**, at (−0.553, −0.300, 1.240) — **9.0 mm** from the flame centroid, inside the lantern cage | **PASS** |
| Cool fill light contrasting with the warm lantern | **`Light_Fill_Cool`: AREA disc 3.0 m, 155 W, #86AEFF, linear (0.238, 0.423, 1.000), B/R 4.195**, located (3.0, −2.2, 3.2) aimed at (0, 0.1, 0.8). Two more cool fills: `Light_Rim_Cool` 72 W #6F9BFF (B/R 6.291), `Light_Top_Frost` 55 W #C4D4FF (B/R 1.812). Lantern warm R/B 14.60 vs fill cool B/R 4.195 → contrast ratio 3.48; cool fill 282 W vs lantern 26 W. Full lamp table below | **PASS** |
| Flat shading on every face (zero smooth polygons) | **0 smooth polygons** across all 72 diorama meshes (6,869 / 6,869 flat). GLB read-back: **12,388 non-degenerate triangles**, every vertex normal equals its geometric face normal (0 mismatches, min dot 1.000000; 2 zero-area triangles skipped) | **PASS** |
| Whole scene < 40,000 triangles | Diorama total **12,390** = base 684 + walls 312 + 69 props **11,394** (< 40,000; props subtotal 11,394 < 40,000; Studio geometry 0). GLB: **12,390 triangles** total, props subtotal 11,394, largest prop node 640 | **PASS** |
| Orthographic camera at 35.264° elevation, 45° azimuth, rotation values | `Cam_Hero`, type **ORTHO**, 1200 × 1500, location (17.027, −17.027, 17.908), 30.01 m from origin, **ortho_scale 3.70644** (sensor fit AUTO → vertical for this portrait frame; frame 2.965 × 3.706 m). Measured from the evaluated camera matrix: direction to camera **(0.577350, −0.577350, 0.577350)** → **elevation 35.26439°** (= atan 1/√2), **azimuth 45.00000°** (from −Y toward +X). **rotation_euler, mode XYZ, in degrees: X = 54.73561°, Y = −0.00001° (nominal 0°), Z = 45.00000°** — R = Rz(z)·Ry(y)·Rx(x); Rx = 90° − elevation = atan √2, Rz = azimuth; R·(0, 0, −1) = (−0.577350, 0.577350, −0.577350) matches the measured forward vector. Framing: NDC x ∈ [−0.9434, 0.9434], y ∈ [−0.8188, 0.8188] → margins **2.83% left/right, 9.06% top/bottom** (whole diorama in frame) | **PASS** |
| Black world background | `Workshop_Black_World`: Background colour **(0.0, 0.0, 0.0)**, strength **0.0**, `world.color` (0.0, 0.0, 0.0), opaque film, Cycles, Standard view. `renders/hero.png` read back: all four corner pixels = 0.0000, lit content fraction 56.6%, pixel margins 33 px left/right (2.75%) and 136 px top/bottom (9.07%) — symmetric and matching the projection | **PASS** |
| Number of emissive materials | **13** emissive materials in the blend (non-black emission, strength > 0), all used, no non-emissive material has emission: `Emit_Bubble`, `Emit_Candle`, `Emit_Cobweb`, `Emit_Crystal`, `Emit_Crystal_Violet`, `Emit_Elixir`, `Emit_Embers`, `Emit_Flame_Lantern`, `Emit_Lantern_Glass`, `Emit_Mushroom`, `Emit_Orb`, `Emit_Rune`, `Emit_Steam`. GLB read-back: the same **13** emissive materials (`emissiveFactor` + `KHR_materials_emissive_strength`) | **PASS** |
| GLB summary | **888,976 bytes (0.848 MB)**; valid glTF 2.0 binary; 73 nodes (root + 72 meshes), 72 meshes, 305 primitives, 102 materials (102 used), **12,390 triangles**, 0 textures/images/animations/skins/cameras/lights; extensions `KHR_materials_clearcoat`, `KHR_materials_emissive_strength`; attributes POSITION + NORMAL; bounds Y-up [−1, 0, −1] → [1, 1.75, 1] (= Blender [−1, −1, 0] → [1, 1, 1.75] m) | **PASS** |
| Manifest, card and renders | `model.json`: title "The Verdant Crucible", description 304 chars, 5 tags, shape `tall`, accent `#7CF2A0`, viewer keys all allowed, `heroDirection [0.5774, 0.5774, 0.5774]` → elevation 35.2645°, azimuth 45.0000°. `thumbnail.webp` 1200 × 1500, 112,904 bytes. Renders: `hero.png` 1200 × 1500, `detail.png` 1600 × 1000, `top.png` 1200 × 1200, `wireframe.png` 1600 × 1000 | **PASS** |
| Audit | **61 / 61 checks passed, 0 failed** (`AUDIT SUMMARY 61/61 checks passed`, exit code 0); `scripts/export_glb.py` read-back `GLB_ALL_PASSED True` | **PASS** |

### Lamps (all 8 are in `Studio`)

| Lamp | Type | Energy | Colour (sRGB hex) | Linear RGB | Role | Tone | R/B or B/R |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `Light_Candles_Warm` | POINT (r 0.03 m) | 2.2 W | #FFC46B | (1.000, 0.552, 0.147) | practical_candles | warm | R/B 6.80 |
| `Light_Cauldron_Elixir` | POINT (r 0.1 m) | 8.0 W | #58F07C | (0.098, 0.871, 0.202) | practical_elixir | cool | B/R 2.06 |
| `Light_Fill_Cool` | AREA (3.0 m) | 155.0 W | #86AEFF | (0.238, 0.423, 1.000) | cool_fill | cool | B/R 4.20 |
| `Light_Hearth_Embers` | POINT (r 0.055 m) | 6.0 W | #FF6A2A | (1.000, 0.144, 0.023) | practical_hearth | warm | R/B 43.19 |
| `Light_Lantern_Warm` | POINT (r 0.035 m) | 26.0 W | #FFA24A | (1.000, 0.361, 0.069) | practical_lantern | warm | R/B 14.60 |
| `Light_Orb_Glow` | POINT (r 0.05 m) | 1.4 W | #6FE9FF | (0.159, 0.815, 1.000) | practical_orb | cool | B/R 6.29 |
| `Light_Rim_Cool` | AREA (2.4 m) | 72.0 W | #6F9BFF | (0.159, 0.328, 1.000) | cool_fill | cool | B/R 6.29 |
| `Light_Top_Frost` | AREA (1.8 m) | 55.0 W | #C4D4FF | (0.552, 0.658, 1.000) | cool_fill | cool | B/R 1.81 |

`Light_Lantern_Warm` is the lantern point light (warm, R/B 14.60); `Light_Fill_Cool` is the cool blue fill (B/R 4.195). The two mid rows (`Light_Cauldron_Elixir`, `Light_Orb_Glow`) are small coloured practicals placed at the elixir surface and crystal ball.

### Emissive materials (13)

| Material | Base hex | Emission hex | Strength | Faces | Meshes |
| --- | --- | --- | ---: | ---: | --- |
| `Emit_Bubble` | #6FF59A | #9BFFBC | 2.0 | 240 | Prop_Cauldron |
| `Emit_Candle` | #FFD27A | #FFD98A | 4.2 | 40 | Prop_Alembic, Prop_Candles, Prop_Skull_Candle |
| `Emit_Cobweb` | #93A7B5 | #A6BAC7 | 0.07 | 84 | Prop_Cobweb |
| `Emit_Crystal` | #7FE6FF | #8FEAFF | 1.25 | 54 | Prop_Crystal_Cluster |
| `Emit_Crystal_Violet` | #A97BFF | #B58CFF | 1.15 | 54 | Prop_Crystal_Cluster |
| `Emit_Elixir` | #3BEA6B | #55F57E | 2.0 | 42 | Prop_Cauldron |
| `Emit_Embers` | #9A3410 | #FF6A22 | 3.0 | 76 | Prop_Alembic, Prop_Hearth |
| `Emit_Flame_Lantern` | #FFD97A | #FFE08C | 7.0 | 12 | Prop_Hanging_Lantern |
| `Emit_Lantern_Glass` | #E8A545 | #FFBB55 | 3.0 | 4 | Prop_Hanging_Lantern |
| `Emit_Mushroom` | #57E8DA | #6FF5E6 | 1.1 | 36 | Prop_Potted_Mushrooms |
| `Emit_Orb` | #5FE8FF | #7FF0FF | 1.05 | 80 | Prop_Crystal_Ball |
| `Emit_Rune` | #3CCFCB | #5CEBE6 | 1.5 | 51 | Prop_Rune_Sigil |
| `Emit_Steam` | #A9E8BC | #BFF5CE | 0.5 | 320 | Prop_Steam_Wisps |

### Props — full per-prop table (69 props, 11,394 triangles)

Prop definition: every mesh object in the `Props` child collection of `AlchemistsWorkshop` is one prop (named `Prop_*`, flagged `prop=True` with a `prop_group`); `Base_Plinth`, `Wall_Left` and `Wall_Right` are architecture and not counted as props. Books and potion bottles are individual props because they are individually placed, counted and measured. Materials = number of material slots actually used by faces.

| # | Prop | Group | Tris | Mats | Label / placement |
| ---: | --- | --- | ---: | ---: | --- |
| 1 | `Prop_Alembic` | bench clutter | 458 | 8 | Glass alembic still on tripod |
| 2 | `Prop_Barrel` | decor | 314 | 10 | Oak barrel with three iron hoops and corked bung |
| 3 | `Prop_Book_01` | book | 48 | 2 | Upright book, Navy cover, shelf 1 |
| 4 | `Prop_Book_02` | book | 72 | 3 | Upright book, Ochre cover, shelf 1 |
| 5 | `Prop_Book_03` | book | 48 | 2 | Upright book, Red cover, shelf 1 |
| 6 | `Prop_Book_04` | book | 72 | 3 | Leaning book, Plum cover, shelf 1, tilt 22.0 deg, rests on next upright book |
| 7 | `Prop_Book_05` | book | 48 | 2 | Upright book, Teal cover, shelf 1 |
| 8 | `Prop_Book_06` | book | 72 | 3 | Upright book, Ochre cover, shelf 1 |
| 9 | `Prop_Book_07` | book | 48 | 2 | Leaning book, Sky cover, shelf 1, tilt 15.0 deg, rests on bookcase side panel |
| 10 | `Prop_Book_08` | book | 48 | 2 | Upright book, Red cover, shelf 2 |
| 11 | `Prop_Book_09` | book | 48 | 2 | Upright book, Cream cover, shelf 2 |
| 12 | `Prop_Book_10` | book | 48 | 2 | Leaning book, Rust cover, shelf 2, tilt 19.0 deg, rests on next upright book |
| 13 | `Prop_Book_11` | book | 72 | 3 | Upright book, Navy cover, shelf 2 |
| 14 | `Prop_Book_12` | book | 72 | 3 | Upright book, Ochre cover, shelf 2 |
| 15 | `Prop_Book_13` | book | 48 | 2 | Upright book, Teal cover, shelf 2 |
| 16 | `Prop_Book_14` | book | 48 | 2 | Leaning book, Plum cover, shelf 2, tilt 17.0 deg, rests on bookcase side panel |
| 17 | `Prop_Book_15` | book | 72 | 3 | Upright book, Forest cover, shelf 3 |
| 18 | `Prop_Book_16` | book | 48 | 2 | Upright book, Plum cover, shelf 3 |
| 19 | `Prop_Book_17` | book | 48 | 2 | Upright book, Cream cover, shelf 3 |
| 20 | `Prop_Book_18` | book | 72 | 3 | Leaning book, Ochre cover, shelf 3, tilt 20.0 deg, rests on next upright book |
| 21 | `Prop_Book_19` | book | 48 | 2 | Upright book, Red cover, shelf 3 |
| 22 | `Prop_Book_20` | book | 48 | 2 | Leaning book, Teal cover, shelf 3, tilt 21.0 deg, rests on bookcase side panel |
| 23 | `Prop_Book_21` | book | 48 | 2 | Upright book, Teal cover, shelf 4 |
| 24 | `Prop_Book_22` | book | 72 | 3 | Upright book, Ochre cover, shelf 4 |
| 25 | `Prop_Book_23` | book | 48 | 2 | Upright book, Red cover, shelf 4 |
| 26 | `Prop_Book_24` | book | 48 | 2 | Leaning book, Cream cover, shelf 4, tilt 23.0 deg, rests on next upright book |
| 27 | `Prop_Book_25` | book | 48 | 2 | Upright book, Navy cover, shelf 4 |
| 28 | `Prop_Book_26` | book | 72 | 3 | Leaning book, Sky cover, shelf 4, tilt 18.0 deg, rests on bookcase side panel |
| 29 | `Prop_Bookshelf` | core | 288 | 9 | Timber bookcase with teal back boards and shelf ornaments |
| 30 | `Prop_Brass_Scales` | bench clutter | 232 | 5 | Brass balance scales with weights |
| 31 | `Prop_Broom` | decor | 150 | 5 | Straw broom leaning into the right corner |
| 32 | `Prop_Candles` | bench clutter | 272 | 6 | Three candles on a brass dish |
| 33 | `Prop_Cauldron` | core | 640 | 5 | Iron cauldron with emissive green elixir |
| 34 | `Prop_Cobweb` | decor | 168 | 1 | Corner cobweb spanning both plank walls |
| 35 | `Prop_Crates` | decor | 456 | 5 | Two stacked slatted wooden crates |
| 36 | `Prop_Crystal_Ball` | decor | 192 | 3 | Glowing crystal ball on a brass tripod |
| 37 | `Prop_Crystal_Cluster` | decor | 260 | 4 | Six glowing aqua and violet crystals on a slate base |
| 38 | `Prop_Firewood_Stack` | decor | 120 | 2 | Stack of five firewood logs |
| 39 | `Prop_Hanging_Herbs` | decor | 286 | 10 | Three dried-herb bundles hanging from a wall bar |
| 40 | `Prop_Hanging_Lantern` | core | 374 | 6 | Iron hanging lantern on a wall bracket and chain |
| 41 | `Prop_Hearth` | core | 288 | 7 | Hearth with firewood and embers |
| 42 | `Prop_Ingredient_Sacks` | decor | 428 | 5 | Three burlap ingredient sacks, one open with green herbs |
| 43 | `Prop_Ladder` | decor | 84 | 2 | Five-rung wooden ladder leaning on the right wall |
| 44 | `Prop_Mortar_Pestle` | bench clutter | 166 | 6 | Stone mortar and pestle with crushed herbs |
| 45 | `Prop_PotionBottle_01` | bottle | 144 | 4 | Round potion bottle, green elixir |
| 46 | `Prop_PotionBottle_02` | bottle | 116 | 3 | Conical potion bottle, cyan elixir |
| 47 | `Prop_PotionBottle_03` | bottle | 126 | 4 | Vial potion bottle, amber elixir |
| 48 | `Prop_PotionBottle_04` | bottle | 72 | 4 | Square potion bottle, magenta elixir |
| 49 | `Prop_PotionBottle_05` | bottle | 166 | 4 | Teardrop potion bottle, violet elixir |
| 50 | `Prop_PotionBottle_06` | bottle | 144 | 4 | Round potion bottle, amber elixir |
| 51 | `Prop_PotionBottle_07` | bottle | 126 | 4 | Vial potion bottle, green elixir |
| 52 | `Prop_PotionBottle_08` | bottle | 72 | 4 | Square potion bottle, cyan elixir |
| 53 | `Prop_PotionBottle_09` | bottle | 144 | 4 | Round potion bottle, magenta elixir |
| 54 | `Prop_PotionBottle_10` | bottle | 166 | 4 | Teardrop potion bottle, amber elixir |
| 55 | `Prop_PotionBottle_11` | bottle | 126 | 4 | Vial potion bottle, violet elixir |
| 56 | `Prop_PotionBottle_12` | bottle | 116 | 3 | Conical potion bottle, green elixir |
| 57 | `Prop_Potted_Mushrooms` | decor | 562 | 8 | Terracotta pot with three red-capped mushrooms and two glowing sprouts |
| 58 | `Prop_Rug` | decor | 60 | 5 | Woven strip rug with cream, teal and gold bands and fringe |
| 59 | `Prop_Rune_Sigil` | decor | 208 | 3 | Rune-engraved floor sigil with pentagram and glowing glyphs |
| 60 | `Prop_Scrolls` | bench clutter | 84 | 3 | Rolled parchment scrolls with wax seals |
| 61 | `Prop_Skull_Candle` | decor | 318 | 4 | Skull candle on the bookcase cornice |
| 62 | `Prop_Small_Chest` | decor | 176 | 7 | Small banded wooden chest with brass lock |
| 63 | `Prop_Steam_Wisps` | core | 320 | 1 | Elixir steam puffs |
| 64 | `Prop_Stool` | decor | 108 | 3 | Three-legged oak stool with stretchers |
| 65 | `Prop_Tongs` | bench clutter | 56 | 3 | Iron crucible tongs |
| 66 | `Prop_Wall_Banner` | decor | 154 | 8 | Plum wall banner with gold border and elixir-flask crest |
| 67 | `Prop_Wall_Shelf_Jars` | core | 494 | 11 | Wall shelf with four ingredient jars and brackets |
| 68 | `Prop_Wall_ToolRack` | decor | 338 | 7 | Wall tool rack with copper ladle, iron skillet and brass keys |
| 69 | `Prop_Workbench` | core | 358 | 10 | Workbench with drawer, lower shelf and stored clutter |

### Tilted books (26 books: 18 upright, 8 leaning)

| Book | Shelf | Cover | Measured tilt (matrix) | Tilt from geometry | Resting against | Tris |
| --- | ---: | --- | ---: | ---: | --- | ---: |
| `Prop_Book_01` (#01) | 1 | Book_Navy | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_02` (#02) | 1 | Book_Ochre | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_03` (#03) | 1 | Book_Red | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_04` (#04) | 1 | Book_Plum | 22.00° | 22.00° | next upright book | 72 |
| `Prop_Book_05` (#05) | 1 | Book_Teal | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_06` (#06) | 1 | Book_Ochre | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_07` (#07) | 1 | Book_Sky | 15.00° | 15.00° | bookcase side panel | 48 |
| `Prop_Book_08` (#08) | 2 | Book_Red | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_09` (#09) | 2 | Book_Cream | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_10` (#10) | 2 | Book_Rust | 19.00° | 19.00° | next upright book | 48 |
| `Prop_Book_11` (#11) | 2 | Book_Navy | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_12` (#12) | 2 | Book_Ochre | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_13` (#13) | 2 | Book_Teal | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_14` (#14) | 2 | Book_Plum | 17.00° | 17.00° | bookcase side panel | 48 |
| `Prop_Book_15` (#15) | 3 | Book_Forest | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_16` (#16) | 3 | Book_Plum | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_17` (#17) | 3 | Book_Cream | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_18` (#18) | 3 | Book_Ochre | 20.00° | 20.00° | next upright book | 72 |
| `Prop_Book_19` (#19) | 3 | Book_Red | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_20` (#20) | 3 | Book_Teal | 21.00° | 21.00° | bookcase side panel | 48 |
| `Prop_Book_21` (#21) | 4 | Book_Teal | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_22` (#22) | 4 | Book_Ochre | 0.00° | 0.00° | shelf (upright) | 72 |
| `Prop_Book_23` (#23) | 4 | Book_Red | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_24` (#24) | 4 | Book_Cream | 23.00° | 23.00° | next upright book | 48 |
| `Prop_Book_25` (#25) | 4 | Book_Navy | 0.00° | 0.00° | shelf (upright) | 48 |
| `Prop_Book_26` (#26) | 4 | Book_Sky | 18.00° | 18.00° | bookcase side panel | 72 |

### Potion bottles (12 bottles, 5 colours)

| # | Prop | Shape | Colour | Liquid material | Hex | Support (top z) | Tris | Mats |
| ---: | --- | --- | --- | --- | --- | --- | ---: | ---: |
| 01 | `Prop_PotionBottle_01` | round | Green | Potion_Green | #36D96A | Workbench (0.690 m) | 144 | 4 |
| 02 | `Prop_PotionBottle_02` | conical | Cyan | Potion_Cyan | #1FC9E8 | Workbench (0.690 m) | 116 | 3 |
| 03 | `Prop_PotionBottle_03` | vial | Amber | Potion_Amber | #FF9F1C | Workbench (0.690 m) | 126 | 4 |
| 04 | `Prop_PotionBottle_04` | square | Magenta | Potion_Magenta | #EE3FB4 | Workbench (0.690 m) | 72 | 4 |
| 05 | `Prop_PotionBottle_05` | teardrop | Violet | Potion_Violet | #9760FF | Crates (0.550 m) | 166 | 4 |
| 06 | `Prop_PotionBottle_06` | round | Amber | Potion_Amber | #FF9F1C | Crates (0.550 m) | 144 | 4 |
| 07 | `Prop_PotionBottle_07` | vial | Green | Potion_Green | #36D96A | Crates (0.550 m) | 126 | 4 |
| 08 | `Prop_PotionBottle_08` | square | Cyan | Potion_Cyan | #1FC9E8 | Barrel (0.568 m) | 72 | 4 |
| 09 | `Prop_PotionBottle_09` | round | Magenta | Potion_Magenta | #EE3FB4 | Barrel (0.568 m) | 144 | 4 |
| 10 | `Prop_PotionBottle_10` | teardrop | Amber | Potion_Amber | #FF9F1C | Wall Shelf Jars (1.170 m) | 166 | 4 |
| 11 | `Prop_PotionBottle_11` | vial | Violet | Potion_Violet | #9760FF | Wall Shelf Jars (1.170 m) | 126 | 4 |
| 12 | `Prop_PotionBottle_12` | conical | Green | Potion_Green | #36D96A | Stool (0.455 m) | 116 | 3 |

### Camera, world and framing

| Quantity | Value |
| --- | --- |
| Camera | `Cam_Hero`, ORTHO, clip 0.1–200 m, 1200 × 1500 px, 30.01 m from origin |
| Frame size | ortho_scale **3.70644** (vertical, sensor fit AUTO on portrait), horizontal 2.96515 m; auto-fit margin 1.06 |
| Direction target → camera | (0.577350, −0.577350, 0.577350) |
| Elevation | **35.26439°** (= atan(1/√2); target 35.26439°) — from the evaluated camera matrix |
| Azimuth | **45.00000°** (from −Y toward +X; camera at +X, −Y, +Z looking at the back corner x = −1, y = +1) |
| rotation_euler (mode XYZ, degrees) | **X = 54.73561°, Y = −0.00001°, Z = 45.00000°** (nominal 54.7356°, 0°, 45°) |
| Euler convention | Blender XYZ Euler: R = Rz(z)·Ry(y)·Rx(x); camera looks along local −Z, so elevation = 90° − X = 35.2644° and azimuth = Z = 45° |
| Projection framing (diorama vertices) | NDC x [−0.9434, 0.9434], y [−0.8188, 0.8188]; margins L/R 2.83%, T/B 9.06% |
| `renders/hero.png` measured pixels | margins 33 px L/R (2.75%), 136 px T/B (9.07%); content 56.6% of frame; corner pixels 0.0 |
| World | `Workshop_Black_World`, Background (0, 0, 0) strength 0.0, `world.color` (0, 0, 0) |
| Render | Cycles (Metal GPU), 96 samples, adaptive 0.02, OpenImageDenoise, max bounces 6, Standard view, exposure 0.0, opaque film |

### GLB read-back (`model.glb`)

| Field | Measured |
| --- | --- |
| File | 888,976 bytes (0.848 MB), glTF 2.0 binary, generator Khronos glTF Blender I/O v5.3.43 |
| Scene / root | 1 scene, root node `AlchemistsWorkshop` with 72 mesh children |
| Nodes / meshes / primitives | 73 / 72 / 305 (one primitive per material used per mesh; 71 nodes carry TRS transforms, root identity) |
| Triangles | **12,390** total = props 11,394 + base 684 + walls 312; largest prop node `Prop_Cauldron` 640; max prop node 640 < 800 |
| Materials | 102, all opaque PBR, all referenced by primitives, double-sided, no transmission extension |
| Lights / animation / textures | 0 textures, 0 images, 0 animations, 0 skins, 0 cameras, no KHR_lights_punctual |
| Emissive materials | 13 with `emissiveFactor`; 11 also carry `KHR_materials_emissive_strength` (exported strengths 1.004–7.0); the two dim emissives `Emit_Cobweb` (0.07) and `Emit_Steam` (0.5) are folded into `emissiveFactor`, which is how glTF encodes strength < 1 |
| Extensions | `extensionsUsed`: `KHR_materials_clearcoat`, `KHR_materials_emissive_strength`; `extensionsRequired`: none |
| Attributes | `POSITION`, `NORMAL` (float32), indices uint16/uint32, mode 4 (TRIANGLES) |
| Flat shading | 12,388 non-degenerate triangles checked: 0 vertex-normal mismatches, min dot 1.000000 |
| Bounds | glTF Y-up [−1, 0, −1] → [1, 1.75, 1] m; Blender Z-up [−1, −1, 0] → [1, 1, 1.75] m |

### Suggested Model Room settings (already in `model.json`)

| Key | Value |
| --- | --- |
| `defaultView` | `hero` |
| `exposure` | 1.08 |
| `bloom` | 0.45 |
| `bloomThreshold` | 0.8 |
| `environmentIntensity` | 0.6 |
| `heroDirection` | `[0.5774, 0.5774, 0.5774]` (Three.js/glTF Y-up; reproduces the Blender isometric view) |
| `hideNodes` | not set |
| Card | `shape: "tall"` (4:5), `thumbnail.webp` 1200 × 1500, accent `#7CF2A0` |

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all **61** checks, writing `assets/report.json` and exiting 0:

- **Artifacts and manifest (7 checks):** collections `AlchemistsWorkshop` → `Props` plus `Studio`; root empty parents Base_Plinth, both walls and all 69 props; no lights/cameras/extra objects in the export tree; no image files, linked libraries or texture nodes; `model.json` title / 304-char description / tags / `tall` / accent; only allowed viewer keys; `heroDirection` back-projected to 35.2645° elevation, 45.0000° azimuth.
- **Base (3):** 2.0 × 2.0 × 0.15 m bounds; 8 edge-bevel bands at 45.0°, 4 vertical corner chamfers, 8 corner facets, chamfer 0.0220 m; 64 stone tiles in 5 tones topping out at 0.1500 m.
- **Walls (4):** both 1.6000 m tall on the base top (z 0.150 → 1.750); wall directions and inward normals at 90.000°; outer faces on the back-left and back-right plinth edges with a 0.125 × 0.125 m corner overlap; 6 boards each with 4 tones and varied widths.
- **Props and requirements (23):** 69 declared props in 5 groups; every prop < 800 tris (largest `Prop_Cauldron` 640); every prop inside the room footprint; cauldron elixir emissive and green (42 faces, G/R 10.05), 12 bubble shells, 320 steam faces; workbench top 0.690 m carrying 6 clutter props + 4 bottles; exactly 12 bottles with indices 1–12 and no other `Potion_*` users; 5 colours; glossy opaque glass PBR; all 12 seated on their measured supports; 26 books with matrix/geometry/design tilts agreeing; 8 leaning 15–23° all leaning right; all seated on shelf boards; inside the 0.57 m clear width and shelf depth; 4 resting on a neighbouring book and 4 on the side panel; no overlapping bottoms; fitting compartment heights; lantern emissive warm flame and glass, hanging 1.13–1.69 m; real `Light_Lantern_Warm` POINT 26 W warm at 9.0 mm from the flame centroid inside the cage; cool `Light_Fill_Cool` AREA 155 W B/R 4.195 with 3.48× contrast; 8-lamp rig inventory.
- **Shading, triangles and emissives (3):** 0 smooth polygons out of 6,869; diorama total 12,390 = 684 + 312 + 11,394; 13 emissive materials all used and no non-emissive emission.
- **Camera, world and studio (6):** ORTHO 1200 × 1500; elevation 35.26439° and azimuth 45.00000° from the evaluated matrix; Euler XYZ (54.73561°, −0.00001°, 45.00000°) reproducing the forward vector; whole diorama in frame with 2.83% / 9.06% margins; black world (0, 0, 0) strength 0.0 with opaque film, Cycles, Standard; `Cam_Detail` and `Cam_Top` present in Studio.
- **GLB read-back (8):** valid single-digit-MB glTF 2.0 with one root and 73 nodes / 72 meshes; node names exactly the root, base, two walls and 69 props; 12,390 triangles matching the blend per prop; 102 opaque PBR materials, 0 textures, no transmission; 13 emissive materials matching the blend; 12,388 triangles flat-shaded with 0 mismatches; no animation/skins/cameras/lights and only the two expected extensions; world bounds [−1, −1, 0] → [1, 1, 1.75] m.
- **Renders and card (7):** `hero.png` 1200 × 1500, `detail.png` 1600 × 1000, `top.png` 1200 × 1200, `wireframe.png` 1600 × 1000; `thumbnail.webp` 1200 × 1500; hero corners pure black (0.0) with 56.6% lit content; pixel margins 2.75% L/R and 9.07% T/B matching the camera projection within 0.1%.

`scripts/export_glb.py` independently re-parses the written GLB and prints `GLB_ALL_PASSED True` (12 checks; full record in `assets/glb_report.json`). Nothing outside `alchemists-workshop/` was modified by the build.

Model Room verified on the fresh production build on port 4173 with Ardia (session `alchemist-verify`): the coordinator re-ran `check_scene.py` against the saved scene (**61 passed, 0 failed, exit 0**). **The Verdant Crucible** sits third in the gallery — first tall card, row 2 left beside *Open All Hours* — as a 469 × 676 px tall card with its 1200 × 1500 thumbnail loaded (`889 KB` label). `/models/alchemists-workshop` reaches `main.viewer-page[aria-busy="false"]` in **523 ms** with one live WebGL canvas, no error text and the 304-character placard bottom-left clear of the model; the default isometric hero view shows the whole black-backed workshop, the glowing green cauldron, lit lantern, potions, bookcase, banner and rune circle. The screenshot (`alchemists-workshop_hero1.png`) confirms the framing and that the emissive elixir, runes and lantern read at stage exposure 1.08 with bloom 0.45.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else. Only one heavy Blender process is used at a time.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend from factory startup (base, walls, 69 props, lamps, cameras, world)
"$BLENDER" -b --factory-startup --python scripts/build_workshop.py

# 2. Render the hero (1200x1500) and supporting stills (hero, detail, top, wireframe) into renders/
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Top,wire 1.0 96

# 3. Export model.glb from the AlchemistsWorkshop tree and verify the GLB read-back
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 4. Compress the gallery card from the hero still
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 5. Read-only audit: writes assets/report.json, prints AUDIT SUMMARY, exits 0 only if all checks pass
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

`render_views.py` accepts any comma-separated subset of `Cam_Hero,Cam_Detail,Cam_Top,wire`, a resolution scale and a sample count, e.g. `-- Cam_Hero 0.5 32 /tmp/preview` for a fast preview; the `wire` pass never saves the scene. `export_glb.py` takes an optional output path after `--` and also reads the GLB back and writes `assets/glb_report.json`. `check_scene.py` never saves the `.blend`.

## Layout

```text
alchemists-workshop/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── renders/{hero.png, detail.png, top.png, wireframe.png}
├── assets/{report.json, glb_report.json}
└── scripts/
    ├── build_workshop.py
    ├── workshop_kit.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "linear"`, exposure `0.86`, saturation `0.08`, bloom `0.38` at threshold `2.0`, environment `0.15`.
- Lights: 0 directional, 3 soft spot and 5 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
