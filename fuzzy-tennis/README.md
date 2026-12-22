# Fluoro Fuzz

A 67 mm fluorescent yellow-green tennis ball whose fuzz is 32,000 real Blender hair curves grown from a 65.0 mm felt core. Every strand is 0.6–1.2 mm long, seeded and masked in code: a density field stored as a vertex group on the core keeps hair out of the 3.0 mm white seam band and softens the part around it, while strands lean, curl and drift from lime at the root to lemon at the tip. The seam is one continuous, closed 3.0 mm band of procedurally woven white cloth wrapped around an analytic tennis-ball curve on the sphere, and the whole thing sits on a deep court-blue studio sweep lit by four area lights. Every surface, strand, shader, light and camera is generated from code in Blender 5.3.

![Fluoro Fuzz](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres, ball centred on origin): 5.9 MB, 3 nodes / 3 meshes / 3 primitives, 88,384 triangles, 3 materials, vertex-coloured fuzz ribbons, 0 textures, no lights or cameras |
| `scene.blend` | Editable Blender source with the procedural set-up intact: `TennisBall` collection (core + density mask, seam band, 32,000 hair curves) and the render-only `Studio` collection |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still: ball left of centre on the court-blue sweep with the seam junction facing the lens |
| `renders/seam.png` | 98 mm close-up of the front seam junction, showing the clean white band, woven cloth relief and parted fuzz |
| `renders/fuzz.png` | 100 mm fuzz macro across the back-left limb: individual strands, tapered tips and the fuzzy silhouette |
| `renders/back.png` | Opposite three-quarter view of the other hemisphere and the far side of the seam |
| `renders/glb_preview.png` | QA only: `model.glb` re-imported into a fresh Blender scene and rendered, used to check the web ribbon fuzz before handing over |
| `assets/report.json` | Build provenance and measured figures written by `build_tennis_ball.py` (seed, PRNG, SHA-256, lengths, mask audit, colour) |
| `assets/audit.json` | Independent read-only audit written by `check_scene.py`: 54/54 checks, all re-measured values |
| `assets/glb_report.json` | Read-back of `model.glb`: nodes, primitives, attributes, bounds, material factors, colour statistics |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/build_tennis_ball.py` | Deterministic scene builder from factory startup |
| `scripts/check_scene.py` | Read-only audit of the `.blend` and the `.glb` |
| `scripts/render_views.py` | Headless Cycles renderer (Metal GPU, GPU denoise, CPU fallback) |
| `scripts/export_glb.py` | Headless GLB exporter for the web-ready ball, plus GLB read-back |
| `scripts/preview_glb.py` | QA preview of the exported GLB back in Blender |

## Report

Measured from the saved `scene.blend` and `model.glb` by `scripts/check_scene.py` (all 54 checks pass):

| Requested figure | Target | Measured |
| --- | --- | --- |
| Fixed random seed | reproducible | **20260621** (`numpy.random.default_rng`, PCG64); hair-data SHA-256 `8237f6da6dfbb410f1845ec4fe3c440265a43c2137f3ef0ce2be55867d80bce5` |
| Generated strand count | ≥ 20,000 | **32,000** individual hair curves (6 points each, 192,000 curve points) |
| Minimum strand length | 0.0006 m | **0.6000 mm** (0.000600 m) |
| Maximum strand length | 0.0012 m | **1.2000 mm** (0.001200 m) |
| Mean / median strand length | between the bounds | **0.9000 mm** / **0.9000 mm** (std 0.1732 mm, p05 0.63 mm, p95 1.17 mm) |
| Hair roots inside the seam mask | < 1 % | **0.0000 %** — 0 of 32,000 roots are inside the 3.0 mm seam |
| Roots in the zero-density band (seam + clearance) | 0 | **0**; closest root is 1.9005 mm from the seam centre line (seam edge 1.5000 mm + 0.4005 mm clearance) |
| Seam width | ≈ 0.003 m | **3.0000 mm** geodesic across the spherical surface (chord 2.999 mm); constant to sub-micron over all 640 rings |
| Ball diameter | 0.067 m | **66.9943 mm** overall envelope including fuzz (farthest strand tips, 2 × 33.4972 mm); **65.000 mm** felt core; fuzz adds 0.46–1.00 mm |

## The build

### Ball, felt core and density mask (`TennisBall_Core`)

- The core is a smooth 240 × 120 UV sphere of radius **32.5 mm** (Ø 65.000 mm, 28,562 vertices) with a procedural napped undercoat, `Core_FeltUndercoat` (roughness 0.94, noise colour ramp from `#82AE0A` to `#ABD412`, fine noise bump). Only tiny gaps between strands and the seam edge ever show it.
- Every core vertex stores its geodesic distance to the seam centre line (`seam_distance_m`) and the **density mask** derived from it, both as mesh attributes and as the vertex group **`seam_density_mask`**:
  - `0` for arc distance `< 1.85 mm` — the 1.50 mm seam half-width plus a 0.35 mm clearance strip;
  - smoothstep `0 → 1` from `1.85 mm` to `2.35 mm` (0.50 mm fade);
  - `1` beyond `2.35 mm`.
- On the 65 mm core that zero band covers **9.3 %** of the surface area; 2,352 of the 28,562 vertices carry weight 0, and the remaining 26,210 follow the smoothstep to within 0.0022. Open felt at full density covers 88.3 % of the sphere.
- Arc distances are measured to 2,880 samples of the analytic seam curve via a coarse-to-fine nearest-sample search; angular distance converts to arc through `R_SKIN · 2 asin(chord / 2R)`.

### Hair curves (`TennisBall_Fuzz`)

- A real Blender **Hair Curves** object (`bpy.types.Curves`, 32,000 `POLY` curves, 6 points each) rooted exactly on the 32.5 mm core. Each curve carries a `radius` attribute (root 80–117 µm, tip 46.4–67.9 µm) and a linear-RGBA `fuzz_color` attribute per point; `fuzz_tint` stores the per-strand average.
- **Seeded root sampling:** 40,960 uniform candidates on the sphere were drawn from `default_rng(20260621)`; each was screened by the density mask with acceptance probability `mask(d)`, which accepted exactly 32,000 roots (78.125 % acceptance). The first accepted 32,000 of the final draw are used, in order, so the result is fully deterministic. Roots therefore avoid the seam completely and thin out smoothly across the fade band (1.32 % of roots land there, matching the mask-weighted expectation of 1.37 %).
- **Lengths:** stratified uniform over 0.600–1.200 mm (32,000 equal strata, shuffled), so the polyline arc length of each strand spans the full range evenly: 0.6000 mm minimum, 1.2000 mm maximum, mean and median 0.9000 mm. Because the strands are `POLY` curves, the audited polyline length is the rendered length.
- **Direction:** each strand leaves the surface normal by a nominal tilt `α₀ = 40° · U^1.15` at a random azimuth, then sweeps a symmetric curl of up to ±24° about its mid-point. Measured root-segment tilt averages 22.6° (median 21.5°, p95 46.6°), chord tilt averages 21.2°, and curl bends the strand by 9.5° on average (max 19.2°).
- **Envelope:** to keep the pile inside the 67.0 mm envelope without shortening any fibre, a strand whose tip would cross 33.496 mm has its tilt floored to the angle where the tip sits exactly on that radius. 6,345 strands were flattened this way; none were clipped. Fuzz height above the core measures 0.457 mm (min), 0.814 mm (mean), 0.997 mm (max), so the overall envelope is **66.9943 mm** — 5.7 µm under the 67.000 mm nominal, with a 4 µm construction margin so no strand crosses 33.500 mm.
- **Direction near the seam:** within 1.4 mm beyond the zero-density edge, the lean azimuth blends up to 88 % toward the tangent direction pointing away from the seam. Of the 84 roots within 0.25 mm of the zero-density edge, 86.9 % lean away (cos > 0.3), which parts the fringe along both seam edges like a combed pile.
- **Colour:** each strand blends continuously along a four-stop ramp from green-lime to lemon-yellow, with a root-to-tip lightening and ±9 % individual brightness jitter. Ramp stops (root → tip): `#8FCB06 → #C6F41C`, `#A6D80A → #DBFF24`, `#C2E20C → #F0FF3C`, `#D8EC14 → #FAFF5C`. Measured mean root sRGB (179, 220, 12), mean tip (224, 249, 51), mean strand tint **(206, 236, 39) = `#CEEC27`**; tint hue 62.4–74.1° (mean 68.2°, std 3.35°), 2,531 distinct 8-bit tints, luminance std 9.9/255.
- **Felt shader (`Fuzz_OpticYellow`):** Principled Hair BSDF (Chiang, direct-colour parametrization, roughness 0.48, radial roughness 0.60, coat 0.05, IOR 1.55, random roughness 0.25) reading `fuzz_color`, mixed with 22 % of a diffuse lobe for matte body and lifted with a 4 % emission of the same colour for the fluorescent glow. Rendered in Cycles as ribbon curves with 2 subdivisions.

### Seam band (`Seam_Band`)

- The seam follows the rational sextic tennis-ball curve `r(t) = (3 cos t + cos 3t, 3 sin t − sin 3t, 2√3 sin 2t) / 4` on the unit sphere, scaled to the 32.5 mm core: a smooth, simple, closed curve whose two complementary regions are exchanged by a half-turn, with the classic two-lobe silhouette.
- It is a closed mesh band of 640 rings × 12 cross quads (8,320 vertices, 7,680 quads / 15,360 triangles, `UVMap` with U along the seam and V across). Across the band the surface angle spans `2 × 1.5 mm / 32.5 mm`, i.e. **3.0000 mm of geodesic arc** at every ring (chord 2.999 mm).
- The cross-section is a flattened crown `(1 − |v|⁵)^0.85` rising 0.16 mm above the felt core at the centre line and meeting the core flush at both edges, so the band conforms to the sphere rather than sitting on it as a cord. The audited vertex radii run 32.500–32.660 mm and the centre line lies exactly on the analytic curve.
- **`Seam_WhiteCloth`:** Principled BSDF (roughness 0.82, sheen 0.45) with a soft ivory ramp `#C9C7BE → #F4F1E6` and a 0.35 mm bump driven by two distorted wave textures crossed with fine noise, so the seam reads as woven/felted cloth in the close-up.

### Studio, cameras and rendering (`Studio`, never exported to GLB)

- **Backdrop:** a seamless court-blue cyclorama (`Studio_CourtBlue`, base ramp `#0B2A4C → #18436F`, noise mottling, fine nap bump, roughness 0.86, cove radius 0.32 m) that catches a soft pool of light and a gentle contact shadow under the ball.
- **Lights:** four area lights — warm-neutral key (8.5 W, 0.36 × 0.46 m, camera-left front), cool fill (1.4 W, 0.50 m, camera-right), warm rim strips behind right (5.0 W, 0.07 × 0.40 m) and behind left (2.2 W, 0.06 × 0.34 m) to backlight the fuzz, over a low navy world (strength 0.22).
- **Cameras** (all 1600 × 1000): `Cam_Hero` (90 mm, 0.36 m, 12° azimuth, 13° elevation, ball on the left third with the front seam junction facing the lens, exposure 0.0); `Cam_Seam` (98 mm from 0.172 m on the upper-front lobe sweeping down to the front junction, exposure −0.12); `Cam_Fuzz` (100 mm from 0.166 m grazing the upper-left limb against the dark cove, exposure −0.80); `Cam_Back` (90 mm, opposite rear three-quarter at 20° elevation, exposure −0.05). `scene.camera` is `Cam_Hero`.
- **Render:** Cycles, 192 samples with adaptive sampling (threshold 0.008) and OpenImageDenoise, Khronos PBR Neutral view transform with look `None`, ribbon curves. `render_views.py` and `preview_glb.py` both use a local `use_cycles_gpu()` helper: Metal GPU with GPU denoising/compositing, automatic CPU fallback.

### Web export (`model.glb`) versus `scene.blend`

Blender hair curves and procedural shaders do not survive glTF, so `export_glb.py` opens `scene.blend` read-only and bakes the ball to three meshes, all centred on the origin (Y-up, metres):

| GLB node / mesh | Triangles | Vertices | Attributes | What it carries |
| --- | --- | --- | --- | --- |
| `Ball_Fuzz` → `FuzzRibbonsMesh` | 64,000 | 128,000 | `POSITION`, `NORMAL`, `COLOR_0` | One tapered outward-facing quad (2 triangles) per saved hair curve, rooted and tipped at the 6-point curve's real root and tip, oriented by the root normal × chord tangent. Root width 2.6× the strand radius (0.208–0.304 mm), tip width 1.24× (0.099–0.145 mm); radial normals; root/tip `fuzz_color` as float VEC3 `COLOR_0` (128,000 entries, 63,973 unique colours). |
| `Ball_Seam` → `SeamBandMesh` | 15,360 | 8,333 | `POSITION`, `NORMAL`, `TEXCOORD_0` | The 640 × 12 seam band copied from `scene.blend` (UV split adds 13 vertices). |
| `Ball_Core` → `FeltCoreMesh` | 9,024 | 4,514 | `POSITION`, `NORMAL` | Light 96 × 48 UV sphere matching the 65.0 mm felt core. |
| **Total** | **88,384** | **140,847** | | **5,901,144 bytes (5.63 MiB)**, 3 nodes, 3 meshes, 3 materials, 0 images/textures, 0 animations, 0 cameras, no extensions |

- Web materials: `Web_Fuzz_OpticYellow` (double-sided Principled, base colour = vertex colour `Col`, roughness 0.78, emissive factor 0.096 / 0.112 / 0.012 for a faint fluorescent lift), `Web_Seam_White` (base 0.839 / 0.815 / 0.730, roughness 0.82), `Web_Core_OpticFelt` (base 0.337 / 0.584 / 0.005, roughness 0.93).
- Stays in Blender only: the `Curves` datablock (hair shader, radius taper, 6-point curl, per-point colour gradient), the procedural felt / cloth / court shaders and UV weave detail, the `seam_density_mask` vertex group and its attributes, the cyclorama, four lights, world and four cameras. `export_extras=True` writes the strand count, source seed and ribbon width factors onto the `Ball_Fuzz` node.
- GLB bounds (read back from the file): 66.771 × 66.932 × 66.748 mm axis-aligned; the bounding sphere through the farthest strand tip is 66.994 mm.

## Verification

`scripts/check_scene.py` never saves the file; it re-measures everything from the datablocks and from `model.glb`, writes `assets/audit.json`, and passes **54 / 54** checks:

- **Layout / provenance:** `TennisBall` holds exactly `TennisBall_Core`, `Seam_Band`, `TennisBall_Fuzz`; `Studio` is a separate 9-object collection; seed 20260621 is stored on both the scene and the fuzz; all three objects share origin (0, 0, 33.5 mm); SHA-256 of the saved positions, radii and colours equals the stored hash and the hash in `assets/report.json`.
- **Core and mask:** 28,562 vertices, 65.0000 mm mean diameter (spread 0.00015 mm); vertex-group weights match the smoothstep mask (max error 0.00215); 2,352 vertices inside 1.85 mm all weigh 0; vertices beyond 2.35 mm all weigh 1.000000; Monte-Carlo area shares 9.3 % zero / 2.44 % fade / 88.3 % full.
- **Seam:** 640 × 12 closed quad loop, 8,320 vertices, outward-facing faces, 1,280 boundary edges = 2 × 640 rings with no non-manifold edges; radii 32.5000–32.6600 mm; geodesic width 3.0000 mm at every ring (chord 2.999 mm); centre-line length 330.423 mm; band area 9.913 cm² (7.47 % of the sphere); centre offset from the analytic curve 0.00 µm; UV layer present.
- **Hair curves:** 32,000 `CURVES` strands (uniform 6 points, POLY type); polyline lengths 0.6000–1.2000 mm, mean 0.9000 mm, std 0.1732 mm, evenly spread across 12 bins (2,666–2,668 per 0.05 mm bin); radii 80.0–117.0 µm at the root tapering to 46.4–67.9 µm at the tip; every root radius 32.5000 mm.
- **Seam-mask root audit (independent brute-force distance to 3,600 seam samples):** 0 roots inside the 3.0 mm seam = **0.0000 %** (target < 1 %); 0 roots in the zero-density band; minimum root arc distance 1.9008 mm (0.4008 mm beyond the seam edge); fade-band share 1.322 % vs mask-weighted expectation 1.373 %; polar-cap root share 14.51 % vs expectation 14.09 %.
- **Envelope:** farthest strand point 33.4972 mm → 66.9943 mm overall; fuzz height 0.457–0.997 mm (mean 0.814 mm); lowest fuzz point sits 0.040 mm above the studio floor while the core bottom is 1.00 mm up.
- **Direction and colour:** root tilt mean 22.6° (p95 46.6°), chord tilt mean 21.2°, curl bend mean 9.5°; 12-bin azimuth counts 2,602–2,731 (uniform); 86.9 % of near-edge strands lean away from the seam; mean tint (206, 236, 39), 2,531 distinct 8-bit tints, hue std 3.35°, luminance std 9.9/255; tips brighter than roots.
- **Materials / studio / GLB:** hair material uses Principled Hair BSDF in `COLOR` mode driven by the `fuzz_color` attribute; seam and core materials assigned; 4 cameras and 4 area lights present; hero camera 1600 × 1000 Cycles. GLB: valid glTF 2.0 binary, nodes `Ball_Core`, `Ball_Fuzz`, `Ball_Seam`; fuzz 64,000 triangles / 128,000 vertices with `COLOR_0`; seam 15,360 triangles with `TEXCOORD_0`; bounds within 67 mm; no images, cameras, animations or extensions; 5.63 MiB < 8 MB.

Reproducibility: consecutive builds from factory startup produced the same hair SHA-256 (`8237f6da…80bce5`), and two consecutive exports produced byte-identical 5,901,144-byte GLBs (SHA-256 `befadd56…f96bf12cd`; the export core sphere is pre-triangulated so the exporter never depends on Blender's variable polygon triangulation order). `scripts/render_views.py` rendered `hero.png`, `seam.png`, `fuzz.png` and `back.png` in about 33 s total on Metal; `thumbnail.webp` was cut from `hero.png` with `cwebp -q 90 -m 6`.

Model Room verified on the fresh production build on port 4173 with Ardia (session `model-domino-tennis`): the `Fluoro Fuzz` card appears in row 2 of the gallery with its thumbnail and 5.9 MB size, `/models/fuzzy-tennis` reaches `aria-busy="false"` in 1.4 s with the placard and a single WebGL canvas, and the ball reads as a fuzzy optic-yellow tennis ball with a clean white seam. The coordinator re-ran `check_scene.py` against the saved scene: 54/54 checks passed. `renders/glb_preview.png` is the Blender-side stand-in: `model.glb` re-imported into an empty Blender scene and rendered in Cycles, confirming the ribbon fuzz, seam and vertex colours read as a fuzzy yellow-green tennis ball before web shading.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend and assets/report.json from factory startup (~1 s)
"$BLENDER" -b --factory-startup --python scripts/build_tennis_ball.py

# 2. Audit the saved scene and web export (read-only; 54 checks)
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/ (optional: cameras, scale, samples, output dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Seam,Cam_Fuzz,Cam_Back 1.0 192

# 4. Export model.glb from the saved hair curves and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 5. Optional QA: re-import the GLB in Blender and render a quick preview
"$BLENDER" -b --factory-startup --python scripts/preview_glb.py -- renders/glb_preview.png
```

To inspect the set-up interactively, open `scene.blend`, select `TennisBall_Fuzz` and enter Curves Sculpt / Particle Edit mode to comb the real hair curves, or select `TennisBall_Core` and view the `seam_density_mask` vertex group in Weight Paint to see the zero-density channel along the seam. The hair layer is fully regenerated by `build_tennis_ball.py`; editing individual strands by hand will not survive a rebuild.

## Layout

```text
fuzzy-tennis/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/
│   ├── report.json
│   ├── audit.json
│   └── glb_report.json
├── renders/
│   ├── hero.png · seam.png · fuzz.png · back.png
│   └── glb_preview.png
└── scripts/
    ├── build_tennis_ball.py
    ├── check_scene.py
    ├── render_views.py
    ├── export_glb.py
    └── preview_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#182332` at intensity `0.691`.
- Lights: 0 directional, 4 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
