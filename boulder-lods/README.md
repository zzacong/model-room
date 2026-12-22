# Fourfold Granite

One procedural granite boulder and its full level-of-detail ladder, built in Blender 5.3 from seeded numpy noise. A 210 × 210-per-face cube-sphere is pushed through multi-scale displacement — macro lumps, 27 planar fracture cuts, domain-warped Voronoi crack networks, pits and grain — and normalised to **2.000 × 1.500 × 1.200 m** at **529,200 triangles** (`Boulder_LOD0`). Three COLLAPSE decimations derive `Boulder_LOD1` (**20,000**), `Boulder_LOD2` (**5,000**) and `Boulder_LOD3` (**1,000**) triangles, all sharing the same AABB centre as origin. LOD2 carries a seam-based six-island `UVMap` and a **2048 × 2048 tangent-space normal map** baked from LOD0; a separate viewer diorama exports the four detail levels as 118,132 triangles on slate plinths. Every mesh, UV seam, bake, material, light and camera is generated and audited from code: **168 checks passed, 0 failed**.

![Fourfold Granite](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Viewer diorama (glTF 2.0 binary, Y-up, metres): **5,995,004 bytes** (5.995 MB), 1 scene, 13 nodes, 7 meshes, 118,132 triangles, 61,438 vertices, 7 materials, 8 textures / 8 embedded JPEG images, 0 animations, cameras, skins or extensions |
| `scene.blend` | Editable source: `Boulder` collection with `Boulder_LOD0..3` at one shared origin, `Studio` collection (slate cyclorama, nine pebbles, six area lights, three cameras, world), procedural granite materials and the packed `Boulder_LOD2_Normal` datablock |
| `assets/boulder_lod2_normal_2048.png` | Saved LOD2 tangent-space normal map: **2048 × 2048**, 8-bit RGB PNG, Non-Color, **5,108,491 bytes** (also packed into `scene.blend`) |
| `assets/web/*.jpg` | Eight JPEG q90 masters embedded byte-identically in `model.glb`: four normal maps (2048² / 1024² / 2048² / 1024²) and four base-colour maps (1024² / 1024² / 1024² / 512²) for the web stand-in, LOD1, LOD2 and LOD3 |
| `assets/report.json` | Build provenance: seed, displacement layers, plane statistics, AABB normalisation, decimation ratios, post-fit scales, topology, UV config, studio and cameras |
| `assets/bake_report.json` | LOD2 normal bake: source/target, tangent axes, cage extrusion, max ray distance, margin, PNG header and buffer statistics |
| `assets/glb_report.json` | Export read-back: file header, nodes, meshes, materials, images, bounds, layout and per-slot bake provenance |
| `assets/audit.json` | Independent read-only audit written by `scripts/check_scene.py`: all 168 checks and every measured figure |
| `renders/hero.png` | **1200 × 1500** portrait Cycles hero of `Boulder_LOD0` on the studio slate sweep |
| `renders/lineup.png` | **1600 × 1000** lineup of LOD0, LOD1, LOD2 (normal-mapped) and LOD3 on the plinth row (staged in memory, same layout as `model.glb`) |
| `renders/closeup.png` | **1600 × 1000** macro of the LOD0 front face: cracks, pits, grain and feldspar flecks |
| `renders/normal_map.png` | **1600 × 1000** preview sheet: full 2048² normal map, a relit relief preview computed from the tangent normals, and a 1:1 crop |
| `renders/glb_preview.png` | **1600 × 800** QA still: `model.glb` re-imported into an empty scene and rendered under a neutral studio rig |
| `model.json` · `thumbnail.webp` | Gallery metadata (`tall` 4:5 card, accent `#D6A461`, 307-character description, viewer overrides) and 1200 × 1500 WebP card (66,352 bytes) cropped from the hero |
| `scripts/boulder_common.py` | Shared constants, paths, LOD targets, UV and web-export settings |
| `scripts/boulder_noise.py` | Seeded numpy noise: gradient noise, fBm, ridged multifractal, vector noise, jittered Voronoi, smoothstep |
| `scripts/boulder_shape.py` | Pure-numpy high-poly generator (cube-sphere topology, superellipsoid, fracture planes, displacement layers, AABB normalisation) |
| `scripts/boulder_stage.py` | Blender helpers: mesh creation, bounds fit, COLLAPSE decimation, seam-based cube-island UV unwrap, bmesh topology audit, chamfered display boxes |
| `scripts/build_boulder_lods.py` | Step 1: builds the four LODs, LOD2 UVs, materials, studio, cameras and saves `scene.blend` + `assets/report.json` |
| `scripts/bake_normals.py` | Step 2: selected-to-active tangent-space normal bake LOD0 → LOD2, saves and packs the 2048² PNG |
| `scripts/export_glb.py` | Step 3: builds the diorama copies in memory, bakes the web maps, exports `model.glb`, writes `assets/glb_report.json` |
| `scripts/render_views.py` | Cycles stills for `Cam_Hero`, `Cam_Close` and the in-memory staged `Cam_Lineup` |
| `scripts/make_normal_preview.py` | Contact sheet for `renders/normal_map.png` |
| `scripts/preview_glb.py` | QA helper: re-imports `model.glb` into a fresh scene and renders `renders/glb_preview.png` |
| `scripts/check_scene.py` | Read-only audit of `scene.blend`, the baked PNG, `model.json`, renders, web masters and `model.glb`; writes `assets/audit.json`, exits non-zero on any failure |

## The build

Everything lives in metres; Blender is Z-up with the boulder's AABB centred on `(0, 0, 0)`, so it spans X −1.000…+1.000, Y −0.750…+0.750, Z −0.600…+0.600. The studio floor is at Z = −0.600.

### High-poly boulder (`Boulder_LOD0`, 529,200 triangles)

- **Base topology:** a cube surface gridded 210 × 210 per face (211² grid points per face, seams welded by integer lattice index), split into two triangles per quad: 264,602 vertices, 793,800 edges, 529,200 triangles, closed genus 0 (Euler 2). Each cube point is projected radially onto a superellipsoid with semi-axes (1.00, 0.76, 0.62) and exponent 3.0. The seed is **20261221**; noise is hashed from integer lattice coordinates, so the mesh is deterministic across runs.
- **Layer 1 — macro lumps:** 3-octave fBm gradient noise along the base normal, amplitude 0.118 × 2 (measured −0.1023…+0.0888 m), plus a 2-octave medium macro at 2.55 m⁻¹, amplitude 0.036 × 2.
- **Layer 2 — planar fracture cuts:** 26 Fibonacci-distributed planes rotated by seeded angles plus one near-horizontal base plane (27 total) clip the lumped solid by radial intersection. 84.5 % of vertices are clipped; the deepest cut removes 234 mm, the mean cut over clipped vertices is 84.6 mm. These produce the big flat facets and sharp arrises.
- **Layer 3 — post-clip relief**, applied along the radial direction of the clipped solid (all ranges measured before AABB normalisation):
  - medium roughness: 3-octave fBm at 8.2 m⁻¹, ±6.9 / +6.4 mm;
  - medium ridged creases: 3-octave ridged multifractal at 3.9 m⁻¹, −8.6…+12.9 mm;
  - major cracks: Voronoi F2 − F1 on coordinates warped by 0.20 × vector noise (1.35 m⁻¹), scale 1.72 m⁻¹, width 0.115, groove depth 0.026 m, faded in and out by a 1.5 m⁻¹ mask; measured −26.0…0 mm;
  - minor cracks and chips: scale 4.0 m⁻¹, width 0.088, groove depth 0.0085 m, per-cell block offsets ±0.0095 m, 0.075 warp; measured −9.48…+9.38 mm;
  - pits: Voronoi F1 pockets, scale 15 m⁻¹, radius 0.34 ± 0.045, depth 0.009 m, masked by 1.9 m⁻¹ noise; measured −9.0…0 mm;
  - micro-pits: scale 33 m⁻¹, radius 0.32 ± 0.04, depth 0.003 m; −3.0…0 mm;
  - fine roughness: 2-octave fBm at 29 m⁻¹, −2.9…+3.1 mm;
  - grain: 3-octave fBm at 21 m⁻¹, −3.8…+3.9 mm, plus gradient noise at 46 m⁻¹, amplitude 0.0014 × 1.8.
- **AABB normalisation:** the displaced solid measures 2.019378 × 1.520680 × 1.296912 m around (−0.02486, +0.02610, +0.05315) m. It is scaled per axis by (0.990404, 0.986401, 0.925275) and centred, giving an exact 2.000000 × 1.500000 × 1.200000 m AABB with bounds [−1, −0.75, −0.6] … [1, 0.75, 0.6]. Displacement is baked into the saved vertices; there are no modifiers. Signed volume 1.886932 m³.

### LOD ladder

All three lower levels are derived from `Boulder_LOD0`'s mesh with a **COLLAPSE Decimate** modifier (`use_collapse_triangulate=True`), then post-fitted by a per-axis affine transform about the LOD's AABB centre that maps its AABB exactly onto LOD0's bounds. No remesh, shrinkwrap or vertex re-projection is used, and every post-fit scale is below 1 %.

| Object | Target | Measured triangles | Δ vs target | Decimate ratio | Post-fit scale (X, Y, Z) | Post-fit translation (m) | Vertices | Size (m) | Δ vs LOD0 per axis |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `Boulder_LOD0` | ≥ 500,000 | **529,200** | +29,200 above floor | — | — | — | 264,602 | 2.000 × 1.500 × 1.200 | reference |
| `Boulder_LOD1` | 20,000 ± 5 % | **20,000** | 0 (0.000 %) | 0.0377929 | 0.999646, 1.000064, 0.999630 | −0.00037, −0.00091, −0.00009 | 10,002 | 2.000 × 1.500 × 1.200 | 0.000 mm / 0.000 % each |
| `Boulder_LOD2` | 5,000 ± 5 % | **5,000** | 0 (0.000 %) | 0.0094482 | 1.000656, 0.998505, 1.000033 | +0.00219, +0.00209, +0.00164 | 2,502 | 2.000 × 1.500 × 1.200 | 0.000 mm / 0.000 % each |
| `Boulder_LOD3` | 1,000 ± 5 % | **1,000** | 0 (0.000 %) | 0.0018896 | 1.004007, 1.002346, 1.007440 | +0.00085, +0.00334, +0.00230 | 502 | 2.000 × 1.500 × 1.200 | 0.000 mm / 0.000 % each |

- **Shared origin:** all four objects are located at `(0, 0, 0)`, rotation `(0, 0, 0)`, scale `(1, 1, 1)`, no parent, no modifiers; maximum deviation from identity across the four is `0.0`.
- **Measured post-fit shrink before fitting:** the decimation shrank the AABB by at most 0.036 % (LOD1), 0.150 % (LOD2) and 0.744 % (LOD3, Z axis); the affine post-fit restores the exact LOD0 bounds on every axis.
- **Topology (each LOD, audited on the raw and evaluated mesh):** 1 connected component; 0 non-manifold edges; 0 boundary, wire or >2-face edges; 0 edges with inconsistent orientation; 0 non-manifold vertices; 0 loose vertices or edges; 0 zero-area faces; 0 zero-length edges; `mesh.validate()` changes nothing; Euler characteristic 2 (genus 0). Edge counts are 793,800 / 30,000 / 7,500 / 1,500; all faces are triangles. Signed volumes are 1.886932 / 1.885537 / 1.884359 / 1.904663 m³, so normals point outward.

### LOD2 UVs (`UVMap`)

A **seam-based unwrap** rather than Smart UV Project: every face is assigned to one of six cube patches (±X, ±Y, ±Z) by the dominant axis of its centre, the 295 edges between patches are marked as seams, then `uv.unwrap(method='ANGLE_BASED')` → `uv.average_islands_scale()` → `uv.pack_islands(rotate=True, margin_method='FRACTION', margin=0.006, shape_method='CONCAVE')`.

- **Islands:** 6 (face counts 1,072 / 934 / 891 / 849 / 708 / 546); 0 zero-area UV triangles; all 5,000 triangles have positive signed UV area.
- **Bounds:** u 0.006287…0.992470, v 0.006015…0.983958; closest UV coordinate to the 0…1 border is 12.32 px at 2048.
- **Coverage and overlap:** exact integer fixed-point rasterisation with the top-left rule at 2048² texels — coverage 2,302,872 texels (54.90 %) and **0 overlap texels** at 1 × 1 samples per texel; 0 overlap at 2 × 2 sub-texel samples (4096 grid, 55.06 %) and 0 at 4 × 4 samples (8192 grid, 55.13 %).
- **Padding:** 4-neighbour BFS on island labels measures a minimum gap of **30 texels** between different islands at 2048.
- **Distortion:** 3D-area-weighted UV area ratio mean 1.0208 (median 1.0129, p05 0.676, p95 1.362, min 0.358, max 1.823); linear stretch mean 1.0056, p95 1.167, max 1.350; texel density at 2048 averages 524.35 px/m (1.91 mm per texel; p05 428.71, p95 608.53, min 311.83, max 703.99 px/m).

Smart UV Project was tried first and rejected: at 66° it produced 467 islands, 42.8 % coverage and 222 texels overlapping inside folded islands at 2048; smaller angle limits fragmented the layout further (793 islands, 34 % coverage at 45°).

### Normal map bake (LOD0 → LOD2)

- **Setup:** `Boulder_LOD2` wears `Boulder_Granite_Baked`, a 37-node copy of the procedural granite with image node `Image_Baked_LOD2` active and wired `Boulder_LOD2_Normal` → `Normal_Map_Baked` (space TANGENT, `UVMap`) → `Bump_MicroGrain.Normal` → `Principled_BSDF.Normal`. Cycles selected-to-active `NORMAL` bake, tangent space, POS_X / POS_Y / POS_Z axes, cage extrusion 0.075 m, max ray distance 0.15 m, 16 px EXTEND margin, 1 sample, Metal GPU (CPU fallback in code); 1.23 s.
- **Saved map:** `assets/boulder_lod2_normal_2048.png` — **2048 × 2048**, 8-bit RGB PNG (colour type 2), **5,108,491 bytes**. The datablock `Boulder_LOD2_Normal` is Non-Color, packed (same 5,108,491 bytes) and points at `//assets/boulder_lod2_normal_2048.png`; packed and on-disk pixels differ by at most 0.000 / 255.
- **Content statistics:** mean RGB (0.50135, 0.50020, 0.98625); standard deviation R 0.08014, G 0.08048, B 0.02405; mean |R − 0.5|, |G − 0.5| = 0.04954; decoded normal length mean 0.99984, p01 0.99093; blue channel minimum 0.549 (max 1.0). Across the whole atlas: 38.72 % gutters and near-flat normals, 0 black texels, 0 texels with B < 0.5, 0 extreme magenta/green texels.
- **Inside UV coverage (2,302,872 texels):** std R 0.10295, std G 0.10332; 99.51 % of covered texels tilt more than 2° from flat; decoded normal length p01 0.99576 and 0 texels below 0.7; 0 black, 0 extreme magenta/green, 0 with B < 0.5. 2,755 texels (0.1196 %) sit within one 8-bit step of the (0.5, 0.5, 1.0) prefill; they form 2,660 isolated 8-connected clusters (2,570 singletons, largest 3 texels) — near-flat tangent normals, not contiguous missed-ray holes. A looser ±0.012 threshold (1.091 %) merely picks up more valid flat regions.

### Materials, studio, cameras, rendering

- **`Boulder_Granite` (35 nodes, on LOD0, LOD1, LOD3 and the studio pebbles):** Principled BSDF whose base colour is a 3-stop tone ramp (warm-grey granite) with a 1.55 m⁻¹ iron-stain mix, 9.5 m⁻¹ mineral mottling multiply, clustered Voronoi feldspar flecks (scale 84) and mica flecks (scale 118), a pointiness cavity multiply, a 0.28 m Ambient Occlusion dirt multiply and a pointiness edge-wear mix toward pale grey. Roughness is mapped 0.72–0.90 from the mottle noise; a 165 m⁻¹ micro-grain noise feeds a Bump node (strength 0.32, distance 3.5 mm). `use_backface_culling = True`.
- **`Boulder_Granite_Baked` (37 nodes, on LOD2):** the same graph with the baked normal map inserted ahead of the micro-grain bump.
- **`Studio` collection:** `Studio_Cyclorama` (slate sweep, floor Z = −0.6, 2.9 m cove, procedural `Studio_Slate` material), nine `Studio_Pebble_01…09` granite debris stones (2,352 triangles each, 14 × 14 cube-spheres with fBm displacement, 4–21 cm), world (0.012, 0.017, 0.030) at strength 0.42 and six rectangular area lights: `Light_Key_Warm` 1250 W (2.1 × 1.6 m), `Light_Fill_Cool` 240 W (3.2 × 2.4 m), `Light_Rim_Warm` 1450 W (1.4 × 1.0 m), `Light_Rim_Cool` 1050 W (1.3 × 1.1 m), `Light_Top_Strip` 230 W (3.2 × 0.5 m) and `Light_Backdrop_Wash` 330 W (4.6 × 1.8 m).
- **Cameras:** `Cam_Hero` 72 mm, 1200 × 1500, azimuth −27°, elevation 10°, distance 6.3287 m, target (0, 0, 0.135) m, exposure 0.0; `Cam_Close` 85 mm, 1600 × 1000, azimuth −20°, elevation 23°, distance 1.78 m, target (0.20, −0.60, 0.065) m, exposure 0.10, f/11 depth of field; `Cam_Lineup` 80 mm, 1600 × 1000, azimuth −11°, elevation 12.5°, distance 25.491 m, target (0, 0, −0.10) m, exposure 0.0. `Cam_Hero` is the active camera.
- **Saved render defaults:** Cycles, 128 samples, adaptive sampling 0.012, OpenImageDenoise, AgX / Medium High Contrast; shipped stills rendered at 160 samples on the Metal GPU via the local `use_cycles_gpu()` helper in `render_views.py`, `preview_glb.py` and the bake scripts. Saved visibility: LOD0 renders by default; LOD1–LOD3 are `hide_render=True` with wire viewport display so F12 shows the hero, and `render_views.py` / `export_glb.py` toggle or copy them in memory.

### Web export (`model.glb`) versus `scene.blend`

Procedural node graphs do not survive glTF and the 529,200-triangle high-poly alone would exceed the budget, so `export_glb.py` opens `scene.blend` read-only and builds a **presentation diorama in memory**: four copies laid out along +X on plinths, then exported and read back.

| GLB node | Source | Triangles | Vertices | Material | Normal map (embedded JPEG) | Base colour (embedded JPEG) |
| --- | --- | --- | --- | --- | --- | --- |
| `Boulder_LOD0_Web` | fresh COLLAPSE decimation of `Boulder_LOD0` (ratio 0.173847, post-fit scale 1.000187, 0.999828, 0.999184) — **web stand-in, not the 529,200-triangle mesh** | 92,000 | 47,160 | `Boulder_Rock_LOD0Web` | 2048 × 2048, 726,714 bytes, baked from LOD0, cage 0.035 m / ray 0.07 m | 1024 × 1024, 121,527 bytes |
| `Boulder_LOD1` | saved `Boulder_LOD1` | 20,000 | 10,557 | `Boulder_Rock_LOD1` | 1024 × 1024, 232,273 bytes, baked from LOD0, cage 0.05 m / ray 0.10 m | 1024 × 1024, 120,591 bytes |
| `Boulder_LOD2` | saved `Boulder_LOD2` with its saved `UVMap` | 5,000 | 2,801 | `Boulder_Rock_LOD2` | 2048 × 2048, 743,806 bytes — JPEG q90 encode of `assets/boulder_lod2_normal_2048.png` | 1024 × 1024, 118,370 bytes |
| `Boulder_LOD3` | saved `Boulder_LOD3` | 1,000 | 632 | `Boulder_Rock_LOD3` | 1024 × 1024, 233,330 bytes, baked from LOD0, cage 0.11 m / ray 0.22 m | 512 × 512, 38,762 bytes |

- **Display set:** `Display_Slab` (10.80 × 2.30 × 0.07 m graphite chamfered box, 44 triangles), `Plinth_LOD0…3` (one shared 2.24 × 1.78 × 0.24 m slate chamfered box, 44 triangles each), `Plaque_LOD0…3` (one shared 0.36 × 0.012 × 0.085 m brass chamfered box, 44 triangles each) with materials `Display_Plinth_Slate`, `Display_Plaque_Brass` (metallic 1.0, roughness 0.34) and `Display_Slab_Graphite`. Display geometry totals 132 triangles.
- **Offset on purpose (export only):** boulder nodes sit at glTF translations X = −4.02, −1.34, +1.34, +4.02 m (2.68 m pitch), Y = 0.91 m (0.07 slab + 0.24 plinth + 0.60 half-height) and Z = 0; the diorama spans 10.8 × 1.51 × 2.3 m (X × Y-up × Z). In `scene.blend` all four objects remain on the shared origin.
- **Web UVs:** `Boulder_LOD0_Web`, `Boulder_LOD1` and `Boulder_LOD3` are seam-unwrapped with the same six-cube-patch method before baking (marked seams: 1,154 / 551 / 126 edges; patch face counts [17,350, 19,947, 16,641, 15,409, 12,666, 9,987] / [3,715, 4,275, 3,648, 3,397, 2,763, 2,202] / [190, 197, 174, 171, 154, 114]); LOD2 keeps the saved unwrap.
- **Web materials:** Principled BSDF, base colour = sRGB JPEG texture, normal = Non-Color JPEG through a tangent-space Normal Map node, roughness factor 0.86, metallic 0.0, baseColorFactor 1, `doubleSided: false`; each exported triangle primitive carries `POSITION`, `NORMAL`, `TANGENT`, `TEXCOORD_0`.
- **Base-colour bakes:** `DIFFUSE` / `COLOR` selected-to-active bakes from a dedicated `WebBake_AlbedoSource` graph temporarily worn by `Boulder_LOD0` (same granite tones, stain, mottling, flecks, gentle cavity dirt and edge wear; the Cycles-only AO node and heavy pointiness multiply are removed because they bake too dark for albedo). Unbaked atlas gutters were detected with a magenta sentinel — 29.55 % / 30.71 % / 33.27 % / 25.49 % of the four atlases — then filled with a neutral stone tone (sRGB 0.40, 0.34, 0.30) so mipmaps cannot bleed magenta. Island-only base-colour statistics are mean sRGB (0.417, 0.382, 0.344) with standard deviation (0.065, 0.062, 0.058), p99 (0.561, 0.525, 0.478).
- **GLB read-back from disk:** `glTF` version 2, declared length 5,995,004 bytes equals file size, chunks JSON 9,212 + BIN 5,985,764; asset generator `Khronos glTF Blender I/O v5.3.43`; 1 scene with 13 root nodes (`Boulder_LOD0_Web`, `Boulder_LOD1`, `Boulder_LOD2`, `Boulder_LOD3`, `Display_Slab`, `Plinth_LOD0…3`, `Plaque_LOD0…3`); 7 meshes, 7 materials, 8 textures, 8 images (all `image/jpeg` at 2048², 1024², 1024², 1024², 2048², 1024², 1024², 512²), 1 sampler, 0 animations, 0 cameras, 0 skins, no `extensionsUsed` or `extensionsRequired`. All eight embedded image blobs are byte-identical to `assets/web/*.jpg`. Each boulder mesh's accessor bounds are [2.0, 1.2, 1.5] m in glTF Y-up axes (X width 2.0, Y height 1.2, Z depth 1.5) and bounds shift exactly by the node translation, e.g. `Boulder_LOD0_Web` spans X −5.02…−3.02, Y 0.31…1.51.
- **Viewer overrides (`model.json`):** `defaultView: "hero"`, `exposure: 1.05`, `bloom: 0`, `environmentIntensity: 0.92`, `heroDirection: [-0.4472, 0.1736, 0.8775]`, which is `Cam_Hero`'s direction converted to glTF Y-up (measured angle between them 0.008°).

## Report

All figures below are measured by `scripts/check_scene.py` from the saved `scene.blend`, `assets/boulder_lod2_normal_2048.png`, `model.glb` and the render files; the identical values are in `assets/audit.json`.

| Requested figure | Target | Measured |
| --- | --- | --- |
| High-poly triangle count (`Boulder_LOD0`) | ≥ 500,000 | **529,200** triangles (264,602 vertices; 29,200 above the floor) |
| LOD1 triangle count (`Boulder_LOD1`) | 20,000 ± 5 % (19,000–21,000) | **20,000** (+0, 0.000 %) |
| LOD2 triangle count (`Boulder_LOD2`) | 5,000 ± 5 % (4,750–5,250) | **5,000** (+0, 0.000 %) |
| LOD3 triangle count (`Boulder_LOD3`) | 1,000 ± 5 % (950–1,050) | **1,000** (+0, 0.000 %) |
| Bounding box, `Boulder_LOD0` | 2.0 × 1.5 × 1.2 m | **2.000000 × 1.500000 × 1.200000 m** (X width, Y depth, Z height); bounds [−1, −0.75, −0.6] … [1, 0.75, 0.6], centre (0, 0, 0) |
| Bounding box, `Boulder_LOD1` | within 2 % of LOD0 per axis | **2.000000 × 1.500000 × 1.200000 m**; signed Δ X +0.000 mm (+0.000 %), Y +0.000 mm (+0.000 %), Z +0.000 mm (+0.000 %) |
| Bounding box, `Boulder_LOD2` | within 2 % of LOD0 per axis | **2.000000 × 1.500000 × 1.200000 m**; signed Δ X +0.000 mm (+0.000 %), Y +0.000 mm (+0.000 %), Z +0.000 mm (+0.000 %) |
| Bounding box, `Boulder_LOD3` | within 2 % of LOD0 per axis | **2.000000 × 1.500000 × 1.200000 m**; signed Δ X +0.000 mm (+0.000 %), Y +0.000 mm (+0.000 %), Z +0.000 mm (+0.000 %) |
| Non-manifold edges, `Boulder_LOD0` | 0 | **0** non-manifold edges (793,800 edges, all shared by exactly 2 faces) |
| Non-manifold edges, `Boulder_LOD1` | 0 | **0** non-manifold edges (30,000 edges) |
| Non-manifold edges, `Boulder_LOD2` | 0 | **0** non-manifold edges (7,500 edges) |
| Non-manifold edges, `Boulder_LOD3` | 0 | **0** non-manifold edges (1,500 edges) |
| Boundary / wire / multi-face / inconsistently oriented edges per LOD | 0 | **0 / 0 / 0 / 0** on all four LODs |
| Non-manifold vertices, loose vertices, loose edges, degenerate faces per LOD | 0 | **0** of each on all four LODs; each LOD is 1 connected component, genus 0, `mesh.validate()` clean, positive signed volume |
| Shared origin | identical | **all four at (0, 0, 0)**, identity rotation and unit scale; max deviation 0.0 |
| LOD2 UV layout | non-overlapping | **6 islands, 0 overlap texels** at 2048² texel centres and at 2 × 2 and 4 × 4 sub-texel grids (4096 / 8192); coverage 54.90 %; minimum island gap 30 texels; border clearance 12.32 px; 0 zero-area UV triangles |
| Tangent-space normal map | 2048 × 2048 PNG, baked LOD0 → LOD2 | **`assets/boulder_lod2_normal_2048.png`**, **2048 × 2048**, 8-bit RGB PNG, Non-Color, 5,108,491 bytes; std R 0.08014 / G 0.08048; 99.51 % of covered texels tilted > 2°; 0 missed-ray holes, 0 black or extreme colour texels inside coverage |
| Web export `model.glb` | single-digit MB, viewer-friendly | **5,995,004 bytes** (5.995 MB), 13 nodes, 7 meshes, 118,132 triangles, 61,438 vertices, 7 materials, 8 textures, 8 embedded JPEG images, 0 animations |
| Gallery card | tall 4:5 | `thumbnail.webp` 1200 × 1500 from `renders/hero.png` 1200 × 1500; `shape: "tall"`; description 307 characters |

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only (it never saves the file) and measures everything independently of the build constants. Final run: **168 checks passed, 0 failed**, exit code 0, results in `assets/audit.json`.

- **Object, transform and render state:** `Boulder` collection holds exactly `Boulder_LOD0..3`; each is a mesh at identity transform with no parent or modifiers; raw and depsgraph-evaluated triangle counts agree; `Boulder_LOD0` has 529,200 triangles and all faces are triangles; LOD1–3 are within ±5 % of their targets; default render visibility (LOD0 on, LOD1–3 muted) and saved Cycles defaults (128 samples, adaptive, denoise) are checked.
- **Topology:** per LOD — existence, identity transform, raw = evaluated counts, triangle targets, AABB checks, single component, non-manifold edges, boundary edges, wire / multi-face edges, orientation consistency, non-manifold vertices, loose elements, degenerate faces / zero-length edges, outward normals via signed volume, `mesh.validate()` on a copy — 18 checks on LOD0 and 17 on each of LOD1–3 (10 of each are topology checks), 69 in total.
- **UVs:** single `UVMap` layer, bounds inside 0…1, border clearance, zero-area triangles, consistent winding, 6 islands, 0 overlaps at 1 × 1, 2 × 2 and 4 × 4 sub-texel sampling, island margin ≥ 8 px, area-distortion checks.
- **Normal map and bake material:** datablock exists at 2048² in Non-Color, filepath resolves to `assets/boulder_lod2_normal_2048.png`, packed data present, packed = disk file, PNG header 2048 × 2048 RGB 8-bit, non-trivial variation, unit-length normals, no missed-ray holes, no black / magenta / green texels inside coverage, valid normals within coverage, detail covers the surface, material slot is `Boulder_Granite_Baked`, image node → Normal Map (TANGENT, `UVMap`) → Principled normal path is intact, image node is active, other LODs wear `Boulder_Granite`, and `assets/bake_report.json` matches the measured file.
- **Manifest:** title, description length 200–320 (307), tags, `shape: tall`, accent hex, allowed viewer keys only, valid `defaultView`, valid `heroDirection` within 1° of `Cam_Hero` (0.008°).
- **Studio, files, card:** three cameras with expected lenses and resolutions, `Cam_Hero` active and 1200 × 1500, at least four area lights, cyclorama present, Cycles saved; `renders/hero.png` 1200 × 1500, `renders/lineup.png`, `renders/closeup.png`, `renders/normal_map.png` 1600 × 1000, `thumbnail.webp` 1200 × 1500; eight web masters with expected dimensions.
- **GLB:** header, length, chunks, glTF 2.0 asset, node names, 7 meshes and total triangles, 7 materials, per-node triangle counts, attributes, stand-in range 80k–120k, LOD2 normal texture at 2048², each boulder mesh bounds [2.0, 1.2, 1.5] m, X ordering and plinth heights, eight JPEG images, embedded blobs byte-identical to `assets/web/*.jpg`, non-blank maps, no magenta gutters, size under budget, no animations / cameras / lights / skins / required extensions, and `assets/glb_report.json` agrees.
- **Agreement:** triangle counts in `assets/report.json`, `assets/glb_report.json` and this README match the audit.

`scripts/preview_glb.py` independently re-imports `model.glb` into an empty Blender scene: 13 meshes import, bounds read [−5.4, −1.15, 0.0] … [5.4, 1.15, 1.51] m in Blender Z-up, and the re-imported GLB renders as `renders/glb_preview.png`.

## Caveats

- **The GLB is a presentation diorama, not a copy of `scene.blend`.** Its `Boulder_LOD0_Web` node is a fresh 92,000-triangle stand-in for the 529,200-triangle `Boulder_LOD0`; the four boulders are offset along X onto plinths. The real 529,200-triangle high-poly, the four co-located originals and the LOD2 2048² PNG master live in `scene.blend` and `assets/`.
- **`model.glb` embeds JPEG q90 encodes, not the PNG master.** LOD2's embedded normal map is the q90 JPEG encode of `assets/boulder_lod2_normal_2048.png` (743,806 bytes); the other normal maps are baked directly for the web copies. JPEG compression introduces small deviations from the PNG master's statistics (embedded LOD2 JPEG normal std 0.0773 / 0.0781 vs PNG 0.0801 / 0.0805), the trade that keeps the GLB at 5.995 MB.
- **LOD post-fit is an affine per-axis fit.** COLLAPSE decimation shrank the LOD3 AABB by up to 0.744 % per axis before fitting; each LOD is then scaled/translated about its AABB centre so its bounds equal LOD0's exactly. No shrinkwrap, remesh or silhouette re-projection was used.
- **Smart UV Project was tried and rejected** for LOD2 because the bumpy decimated surface folded inside projected islands (222 overlapping texels at 66°). The final seam-based six-patch ANGLE_BASED unwrap has zero overlaps and a 30-texel island gap, at the cost of six visible UV seams and moderate distortion (area ratio p05 0.676, p95 1.362).
- **0.12 % of covered normal-map texels equal the neutral prefill within one 8-bit step.** They are isolated near-flat tangent normals (2,660 clusters, 2,570 singletons, largest 3 texels), not missed rays; no covered texel is black, magenta/green or has B < 0.5.
- **Web base-colour maps come from a dedicated albedo graph**, not the Cycles render shader: AO-node and heavy pointiness dirt were removed because they bake too dark for glTF environment lighting. Unbaked gutters (25–33 % of each atlas) are filled with a neutral stone tone for mip safety; the GLB's base-colour statistics therefore include that flat gutter and are not rock averages.
- **Saved render visibility:** LOD1–LOD3 are render-muted (`hide_render=True`, wire viewport display) in `scene.blend` so F12 renders the hero; they are intact, at the shared origin, and re-enabled in memory by `render_views.py` for the lineup.
- **Rebuild determinism:** two consecutive from-scratch builds produced identical vertices, faces, UVs, both GLB JSON chunks and all eight embedded JPEGs, and a bit-identical normal-map PNG (MD5 `fec8f7b48d2ebbf83245b5690c740a5a`). Only 3 of 188,640 and 6 of 42,228 MikkTSpace tangent components (Web0 and LOD1, respectively) moved by 1e-4 between runs; the rest of the GLB binary was byte-identical.
- **Model Room verified** on the fresh production build on port 4173 with Ardia (session `batch5-boulder`): the `Fourfold Granite` tall card completes row 3 beside `Badlands Descent` and `Sixty Percent`, its 1200 × 1500 thumbnail loads (`complete`, `naturalWidth = 1200`), and `/models/boulder-lods` reaches `main.viewer-page[aria-busy="false"]` in about 1.03 s showing all four LODs in a row on their plinths with the placard clear of the lineup. The coordinator re-ran `check_scene.py` against the saved scene: 168/168 checks passed, 0 failed.

## Rebuild

Run from `boulder-lods/`. Override `BLENDER` if Blender lives elsewhere. Only one heavy Blender process should run at a time.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Build scene.blend: high-poly, LOD1-3, LOD2 UVs, materials, studio, cameras, assets/report.json
"$BLENDER" -b --factory-startup --python scripts/build_boulder_lods.py

# 2. Bake the 2048 x 2048 LOD2 normal map LOD0 -> LOD2, save assets/boulder_lod2_normal_2048.png, pack, save scene.blend
"$BLENDER" -b scene.blend --python scripts/bake_normals.py

# 3. Export model.glb (diorama with baked web maps) and write assets/glb_report.json
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 4. Render the stills: hero.png 1200 x 1500, closeup.png and lineup.png 1600 x 1000
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Close,Cam_Lineup 1.0 160

# 5. Compose renders/normal_map.png and refresh the QA preview of model.glb
"$BLENDER" -b --factory-startup --python scripts/make_normal_preview.py
"$BLENDER" -b --factory-startup --python scripts/preview_glb.py

# 6. Gallery card from the hero, then the read-only audit (exits 0 only if all 168 checks pass)
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

## Layout

```text
boulder-lods/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/
│   ├── boulder_lod2_normal_2048.png
│   ├── report.json · bake_report.json · glb_report.json · audit.json
│   └── web/   (8 baked JPEG masters embedded in model.glb)
├── renders/{hero, closeup, lineup, normal_map, glb_preview}.png
└── scripts/
    ├── boulder_common.py · boulder_noise.py · boulder_shape.py · boulder_stage.py
    ├── build_boulder_lods.py · bake_normals.py · export_glb.py
    ├── render_views.py · make_normal_preview.py · preview_glb.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#1d2330` at intensity `1.319`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
