# Badlands Descent

An eroded canyon built procedurally in Blender 5.3: a 200 m × 200 m block of layered-noise badlands, cut by one meandering river that enters at the north edge and leaves at the south edge. The terrain is a full 512 × 512 vertex grid (262,144 vertices, 522,242 triangles) displaced by seeded gradient-noise layers — domain-warped fBm, dendritic drainage, crests, runnels and a mid-scale hollow layer — equalised to a **40.0 m** peak. The river is a single continuous channel carved into a stepped canyon: a flat bed 6.3–8.8 m wide at the crests, walls cut by two strata cliffs and grass benches, and water that falls from **15.44 m** at the north edge to **6.73 m** at the south. A real procedural material blends grass, strata rock and river sediment from slope (surface normal) and altitude, including height above the local water level; the water is one flat-cross-section ribbon; the cut faces of the block are a vertex-coloured strata skirt. No displacement is hand-sculpted: every vertex, colour, light and camera comes from `scripts/canyon_common.py` and `scripts/build_eroded_canyon.py`, seeded by `SEED = 20261221`.

![Badlands Descent](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): **7.25 MB** (7,248,992 bytes), 3 nodes / 3 meshes / 3 materials, **185,852 triangles**, 3 embedded JPEG textures (2048² albedo, 1024² normal, 256 × 1024 water strip), no animations, cameras, lights, skins or extensions |
| `scene.blend` | Editable Blender source (8.1 MB): `Canyon` (terrain 512 × 512, skirt, water ribbon), `Guides` (201-station centreline), `Studio` (floor, three suns, four cameras, world) and every material |
| `renders/hero.png` | Final **1200 × 1500** portrait Cycles hero still (4:5, matches the `tall` card) |
| `renders/top.png` · `renders/detail.png` · `renders/slope.png` | 1400 × 1400 orthographic plan of the whole block; 1600 × 1000 close-up across a river bend and strata wall; 1400 × 1400 diagnostic slope-class map (orange > 35°, amber 20–35°, green < 20°) |
| `model.json` · `thumbnail.webp` | Gallery metadata (`tall`, accent `#C97A4B`, viewer overrides) and 1200 × 1500 WebP card (86.4 KB) |
| `assets/report.json` | Audit report written by `check_scene.py`: requested figures, river survey, material node inventory, studio, GLB read-back, files and all 60 checks |
| `scripts/canyon_common.py` | Shared design: seed, analytic river centreline and profiles, seeded gradient-noise layers, height-field builder, skirt builder, palette, paths |
| `scripts/build_eroded_canyon.py` | Deterministic scene builder from factory startup: terrain, skirt, water ribbon, guide, procedural materials, studio, cameras, render settings |
| `scripts/check_scene.py` | Read-only audit of the saved scene and deliverables; writes `assets/report.json`; exit code 0 only when all checks pass |
| `scripts/render_views.py` | Headless Cycles renderer for `Cam_Hero`, `Cam_Top`, `Cam_Detail` and the diagnostic `Cam_Slope` |
| `scripts/export_glb.py` | Headless exporter: 288-grid LOD resample, Cycles EMIT/NORMAL bakes, GLB write and read-back summary |

## The build

All coordinates are metres, +X east, +Y north, +Z up; the tile spans −100…+100 m in X and Y.

### Terrain (`Canyon_Terrain`)

- **Grid:** 512 × 512 vertices at 0.39139 m spacing, 511² = 261,121 quads → 522,242 triangles, identity transform, no modifiers or shape keys. Height runs **5.2000 m … 40.0000 m** (mean 28.390 m); the maximum is normalised to exactly 40.0 m by shifting the upland layer, leaving the valley floor and river bed at their designed elevations. Recomputed from the seed, the saved mesh matches to 1.9e-06 m.
- **Upland (seeded noise):** domain-warped fBm (wavelength 190 m, 3 octaves) plus absolute-value drainage fields (105 m, 52 m, 30 m), crest ridges (82 m), a detail fBm (40 m, 12 m) and runnel ridges (26 m). The mixture is quantile-equalised through a normal CDF to 24.5–39.5 m, blurred once and finally shifted so the composite peaks at 40.0 m. This gives rolling grassy benches cut by sharp scarps, mesas and badlands gullies. Seed `20261221`; every octave uses its own seeded permutation and gradient table.
- **Canyon and floor:** river coordinates `(s, u)` are found by nearest-point projection onto the meandering centreline. The valley floor follows the falling river at `bed + carve depth` with ±0.34 m undulation that is held exactly at zero inside the channel footprint. The corridor half-width breathes between 22 and 35 m with a flat core of 28 % and a 72 % wall band; the wall profile is a five-step staircase (apron, lower cliff, bench, upper cliff, rim) so two steep strata cliffs alternate with walkable benches. Along-wall noise in (arc length, radial) coordinates wobbles the blend and adds ridged flutes, so the cliffs form buttresses and gullies.
- **River channel (`canyon_common.py`):** the centreline `x(s) = 25 sin(2πs + 0.5) + 0.6 sin(4πs + 1.2)` runs from `(12.54, +100)` at the north edge to `(12.54, −100)` at the south edge, X range −25.14…+24.91 m, minimum radius of curvature 39.4 m. Top half-width 3.16–4.54 m (6.32–9.08 m across at the bank crests), carve depth 3.57–4.53 m. The cross-section is flat for the inner 35 % of the half-width and rises as `1 − t^1.5` to a crisp crest at `|u| = half-width`, meeting the valley floor with a slope break. The bed `B(s) = 14 − 8.8 s − 0.9 s(1 − s)` falls monotonically; flow depth `d(s) = 1.25 + 0.30 sin(2π·2.2 s + 0.7)` gives the water surface `W(s) = B + d`.
- **Water (`River_Water`):** one planar-per-reach ribbon of 201 stations × 5 columns (1,005 vertices, 800 quads → 1,600 triangles), each row perpendicular to the flow at its station, spanning `1.07 ×` the analytic waterline half-width plus 0.06 m so both edges tuck under the banks (0.33–0.50 m above the water). Every cross-section is exactly horizontal; end rows are clamped flush with the tile edge. Smooth shading, UVs 0…1 across and along the run.
- **Cut faces (`Canyon_Skirt`):** the 2,044-vertex block perimeter extruded down to z = 0 in 9 altitude rows (18,396 vertices, 16,352 side quads + one underside n-gon), with a per-corner `Col` colour attribute of muted strata bands that darken toward the base.

### Materials

- **`Canyon_Ground_Procedural`** (terrain, **75 nodes / 99 links**, no images): `Geometry → Normal → Separate XYZ → Z` (perturbed by noise) → `Map Range` (gentle from cos 40° to cos 28°) gives a steepness factor; `Geometry → Position → Separate XYZ` gives altitude. **Rock** reads warped altitude through a 14-stop strata `ColorRamp`, overlays a sine lamination ramp and a soft-light mottle. **Grass** mixes altitude and patch noise into a five-stop green ramp with soft-light mottle and a soil-patch overlay. **Sediment** reconstructs the local river level from `Position.Y` with math nodes (`14 − 8.8 s − 0.9 s(1−s) + 1.25 + 0.3 sin(2π·2.2 s + 0.7)`), takes height above water, and on gentle low ground within 1.85 m of the waterline mixes a wet-gravel-to-pale-sand ramp. `Mix_Grass_Rock` blends by rock factor (steepness plus noisy outcrop patches), `Color_Blend` overlays sediment, two overlay grain layers give fine texture, and `Color_Final` feeds a `Principled BSDF` (roughness 0.88→0.76 by rock factor, 0.82 sediment) with noise bump.
- **`Canyon_Water_Procedural`**: UV flow mapping drives a noise colour ramp (deep teal → turquoise → pale cyan), a lighter shallow tint toward both banks, roughness 0.04–0.20, ripple bump, coat and a 0.07 emission term.
- **`Canyon_Strata_Cut`** (render cut faces, procedural noise + altitude bands) and **`Canyon_Strata_Web`** (image-free Principled fed by the `Col` attribute, used in the GLB).
- **`Diagnostic_Slope_35deg`**: unlit emission colour chosen by a constant `ColorRamp` on `Geometry.Normal.Z`: orange-red below cos 35°, amber between 20° and 35°, green above cos 20°; used only by `Cam_Slope`.
- **`Canyon_Ground_Baked` / `Canyon_Water_Baked`**: created in memory by `export_glb.py` for the GLB (image textures + normal map; no procedural nodes).

### Studio and cameras (render only, never exported)

- **World `Canyon_Sky`**: gradient by ray direction, dark slate below the horizon warming to a pale band above it. **Floor**: matte slate plane with a radial pool of light around the block. **Lights**: `Light_Key_Sun` (8.0, warm 1.0/0.89/0.77, 1.8° disc, raking from the west-south-west at ~29° elevation), `Light_Fill_Cool` (1.0, 0.64/0.78/1.0, no shadow), `Light_Rim_North` (0.7, warm, no shadow).
- **Cameras:** `Cam_Hero` 38 mm, 1200 × 1500, at (186.01, −179.63, 377.31) aimed at (8.86, −8.00, 5.45) — elevated corner-on three-quarter view, azimuth 46° east of south, 55° elevation, 450.84 m from the pivot; the block fills 88 % of the frame width and 61.7 % of its height (6 % side margins, 19 % top and bottom) with the whole river course in view; `Cam_Top` orthographic 236 m, 1400 × 1400, looking straight down; `Cam_Detail` 38 mm, 1600 × 1000, above the west bank near station s = 0.84 looking across the bend at s = 0.72; `Cam_Slope` shares the top view for the diagnostic material.
- **Render settings:** Cycles (Metal GPU with GPU denoise and GPU compositor, CPU fallback), 128 samples, adaptive 0.015, OpenImageDenoise, AgX Medium High Contrast, exposure 0.68, 1200 × 1500 output.

### Web export (`scripts/export_glb.py`)

- Reads the saved 512 grid, resamples a **288 × 288 LOD** (82,944 vertices, 164,738 triangles; heights within 1.6e-05 m of the saved surface, peak 39.9968 m because the 288 grid does not land on the 512-grid peak vertex). The `.blend` is never saved by this script.
- Bakes the procedural ground on the LOD with Cycles: `EMIT` from `Color_Final` to a 2048² sRGB albedo (JPEG, 1.54 MB) and `NORMAL` (tangent space) to a 1024² normal map (444 KB); the water ramp is baked to a 256 × 1024 strip (44 KB). JPEGs are packed and embedded.
- Rebuilds the skirt on the LOD perimeter with vertex colours (11,480 exported vertices after the bottom-row split, 19,514 triangles) and copies the 1,600-triangle water ribbon.
- **GLB read-back:** 7,248,992 bytes; nodes `Canyon_Skirt_LOD`, `Canyon_Terrain_LOD`, `River_Water`; materials `Canyon_Strata_Web` (vertex colour only), `Canyon_Ground_Baked` (albedo + normal textures, roughness 0.86), `Canyon_Water_Baked` (albedo texture, roughness 0.16, faint emissive); `extensionsUsed` empty; glTF Y-up bounds X −100…100, Y 0…39.9968, Z −100…100 m.

## Report

Figures measured by `scripts/check_scene.py` on the saved `scene.blend` meshes and on `model.glb` read back from disk; the same values are in `assets/report.json` under `report`.

| Requested figure | Measured value |
| --- | --- |
| Terrain minimum elevation | **5.2000 m** (river bed at the south outlet; the lowest terrain vertex) |
| Terrain maximum elevation | **40.0000 m** (exactly 40 m; reached on the north-west upland) |
| Elevation range | 34.800 m (mean 28.390 m) |
| River start (north edge) — bed / water surface | **14.0000 m** / **15.4433 m** |
| River end (south edge) — bed / water surface | **5.2000 m** / **6.7279 m** |
| Total fall — bed / water surface | **8.800 m** / **8.715 m** |
| Channel sample points | 201 stations (200 descent steps), 1.00–1.30 m apart |
| Downhill-flow violations | **0** water-surface steps and **0** bed steps (strictly falling at every step; bed steps −0.0395…−0.0484 m, water steps −0.0199…−0.0676 m) |
| Channel top width (bank crest to bank crest) | **6.36–8.96 m**, mean 7.87 m over 190 surveyed stations; 0 stations outside 6–10 m |
| Channel depth below surrounding terrain | **3.58–4.68 m**, mean 4.10 m (0 stations shallower than 3 m), measured 0.8 m outside each bank crest |
| Waterline width (terrain meets water) | 3.90–6.00 m, mean 5.02 m; centreline flow depth 0.95–1.55 m |
| Terrain area with slope > 35° | **35.89 %** — 17,787 m² of 49,561 m² triangulated surface area (plan area 40,000 m², area inflation ×1.239); 132,912 of 522,242 triangles; median slope 27.0° |

How the river figures are resolved: the water is **not** a single horizontal sheet, because the river falls 8.7 m along its 200 m run. It is one ribbon whose every cross-section is horizontal (row elevation spread 0.00e+00 m; ray probes across the flow deviate by at most 3.7e-05 m from the station level) and whose surface descends strictly station by station, parallel to the falling bed. The bed and water elevations above are measured on the saved meshes at the 201 guide stations (BVH ray casts cross-checked against bilinear grid sampling, agreement < 1e-3 m). The channel survey samples the saved terrain height field every 0.04 m along the perpendicular to the centreline; 190 stations are surveyed and 11 near the entry/exit bends are skipped because their perpendicular line would leave the 200 × 200 m tile. At every surveyed station the ribbon edge vertices inside the tile sit 0.33–0.50 m below the terrain surface (hidden under the banks), all interior ribbon vertices sit above the bed, and the two end rows are clamped flush with the north and south tile edges.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only, never saves it, and passes **60 checks, 0 failed** (exit code 0). Highlights:

- **Terrain:** `Canyon_Terrain` is a regular 512 × 512 grid (−100…+100 m, spacing 0.39139 m), 261,121 quads → 522,242 triangles, identity transform, no modifiers or shape keys; elevation 5.2000…40.0000 m; recomputing the seeded field reproduces all 262,144 saved heights to 1.9e-06 m.
- **Procedural material:** 75 nodes / 99 links, 0 image textures and 0 image datablocks in the `.blend`; the audit walks upstream from `Principled_BSDF.Base Color` and confirms the slope chain (`Geometry.Normal → Separate XYZ → Map Range → Steepness → Mix_Grass_Rock.Factor`), the altitude chain (`Geometry.Position → ramps`), the water-level chain (`Position.Y, Position.Z → Height_Above_Water → Sed_Weight → Color_Blend.Factor`), three ramps feeding the mixes, and `Noise → Bump → Principled Normal`.
- **River:** 201-station guide polyline with 200 edges from y = +100 to y = −100; bed and water strictly decreasing (0 violations each); water ribbon is one 201 × 5 quad strip, every row exactly horizontal, flat across the flow under ray probes; ribbon edges buried under the banks and interior vertices above the bed; channel top width, carve depth and waterline width measured at 190 stations as listed in the Report.
- **Slope statistic:** computed from Blender's own loop triangles of the saved mesh (areas and face normals in world metres), giving 35.89 % of surface area above 35°.
- **Skirt, studio, files:** skirt top row matches the terrain perimeter to < 1e-4 m, underside at z = 0, two material slots and the `Col` attribute; three suns, floor, sky world, four cameras with their resolutions, Cycles 128 samples + OIDN + AgX; renders 1200 × 1500 / 1400 × 1400 / 1600 × 1000 / 1400 × 1400, thumbnail 1200 × 1500 WebP; `model.json` description 282 characters, `tall`, allowed viewer keys only, `heroDirection` [0.397, 0.8333, 0.3846] matching `Cam_Hero`.
- **GLB read-back:** glTF 2.0 binary, 7,248,992 bytes, 1 scene, 3 mesh nodes, 3 meshes, 3 materials, 3 JPEG textures embedded in the binary buffer (albedo 2048², normal 1024², water 256 × 1024), 0 animations / cameras / skins / extensions; terrain LOD is a regular 288 × 288 grid, 164,738 triangles, heights within 2e-05 m of a bilinear resample of the saved 512 grid, unit normals, planar UVs matching positions; water ribbon heights match the saved ribbon exactly; skirt carries `COLOR_0`.

Caveats, stated plainly: (1) the water is one horizontal-per-reach ribbon following the falling channel, not a single global horizontal plane — a single level cannot both follow an 8.7 m fall and stay inside a channel that is everywhere below bank crest; (2) 11 of the 201 stations lie too close to the entry/exit bends for a full ±9 m perpendicular survey inside the tile, so width and depth are reported over 190 stations; (3) measured bank-crest widths include the 0.391 m grid discretisation and read 0.1–0.35 m wider than the analytic design (6.32–8.74 m), all still inside 6–10 m; (4) the 35.89 % steep share reflects a canyon whose walls and cliff steps are genuinely steeper than 35° over about a third of the surface area — rock therefore dominates by area, grass holds the gentle benches and uplands, and sediment hugs the low ground within 1.85 m of the water; (5) the GLB ships a 288-grid LOD (185,852 triangles including skirt and water) with baked 2048²/1024²/256 × 1024 JPEG textures instead of the procedural shader, and its terrain peak reads 39.9968 m against 40.0000 m in the scene because the 288 grid misses the 512-grid peak vertex; (6) `slope.png` uses an in-memory diagnostic material swap during rendering and is not stored in `scene.blend`; (7) GPU device selection (Metal, with CPU fallback) happens when the build, render and export scripts run and is not a saved state the audit can re-check.

Model Room verified on the fresh production build on port 4173 with Ardia (session `batch5-canyon`): the `Badlands Descent` tall card sits in row 3 beside `Sixty Percent` (the third tall slot is reserved for `boulder-lods`), its 1200 × 1500 thumbnail loads (`complete`, `naturalWidth = 1200`), and `/models/eroded-canyon` reaches `main.viewer-page[aria-busy="false"]` in about 0.93 s with the terrain, skirt and turquoise river rendered cleanly, the placard clear of the block, and a working Top view. The first hero framing was tighter-refit after gallery review (38 mm corner-on camera, key sun 8.0, exposure 0.68) and re-verified. The coordinator re-ran `check_scene.py` against the saved scene: 60/60 checks passed, 0 failed.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend from factory startup (terrain, skirt, water, materials, studio, cameras)
"$BLENDER" -b --factory-startup --python scripts/build_eroded_canyon.py

# 2. Render the final stills into renders/ (optional args: cameras, scale, samples, out_dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Top,Cam_Detail,Cam_Slope 1.0 128

# 3. Export model.glb (288-grid LOD + Cycles bakes) and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 4. Audit the saved scene, the GLB and the deliverables (read-only; exit 0 = all 60 checks pass)
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

To explore the scene, open `scene.blend` in Blender: the `Canyon` collection holds the full-resolution terrain, the water ribbon and the cut-face skirt; `Guides` holds the orange `River_Centerline` wire (201 stations, never rendered); `Studio` holds the floor, three suns, world and four cameras. Render the slope map by passing `Cam_Slope` to `render_views.py`. Export settings can be overridden with `WEB_EXPORT_LOD_GRID`, `WEB_EXPORT_ALBEDO_RES` and `WEB_EXPORT_NORMAL_RES` environment variables; scratch bakes are written under the git-ignored `.scratch/` folder.

## Layout

```text
eroded-canyon/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── assets/report.json
├── renders/{hero, top, detail, slope}.png
└── scripts/
    ├── canyon_common.py
    ├── build_eroded_canyon.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#393e44` at intensity `0.9`.
- Lights: 3 directional, 0 soft spot and 0 point lights; 1 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
