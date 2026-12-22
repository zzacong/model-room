# Pastel Isle

A stylized low-poly floating island built procedurally in Blender 5.3 and lit as a soft pastel diorama. An irregular faceted meadow sits on a jagged rock underside that shades from warm peach and cream through lilac to indigo, tapering to a hanging point. On top: a storybook half-timbered cottage with a coral shingle roof and chimney smoke, three layered pine trees, a winding stepping-stone path, a wooden post-and-rail fence, wildflowers, lily pads and cattails, and a turquoise pond that funnels over the grass lip as a four-column waterfall into faceted mist below. Five smaller floating rocks drift around the island. The hero still is an orthographic isometric camera against a light-blue gradient sky. Every mesh, material, light, camera and sky backdrop is generated from code.

![Pastel Isle](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 707 KB, 17 nodes / 16 meshes, 8,278 triangles, 60 materials, 0 textures, no animations, cameras or lights |
| `scene.blend` | Editable Blender source (312 KB) with the `FloatingIsland` collection tree and the render-only `Studio` collection (lights, backdrop, four cameras) |
| `renders/hero.png` | Final 1600 × 1000 orthographic isometric Cycles hero still on a light-blue gradient |
| `renders/detail.png` · `renders/waterfall.png` · `renders/top.png` | 3/4 cottage close-up (1600 × 1000); square full-island waterfall view (1200 × 1200); high layout view (1400 × 1000) |
| `model.json` · `thumbnail.webp` | Gallery metadata with Model Room viewer overrides and 1600 × 1000 card image |
| `scripts/build_floating_island.py` | Procedural scene builder: palette, materials, geometry, studio, cameras, render settings |
| `scripts/check_scene.py` | Read-only audit: hierarchy, palette, island form, cottage, pines, path, fence, pond, waterfall, mist, satellite rocks, decor, studio, hero camera |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `FloatingIsland` tree plus bounds / hierarchy readback |

## The build

Overall size is 10.63 × 6.64 × 7.97 m (X × Y × Z in Blender): the main island's grassy crown peaks at z = 0.20 m, the jagged tip hangs to z = −3.90 m, and chimney smoke reaches z = 3.70 m. All 8,278 triangles are flat-shaded pastel facets. Geometry lives in `FloatingIsland` (one root empty + 16 meshes); `Studio` holds the six lights, four cameras and sky backdrop and is never exported.

- **Island body (`Island_Body`, 798 tris, 14 materials):** a 24-sector irregular outline with radius factor `1 + 0.070 sin(3w + 0.7) + 0.045 sin(5w + 2.1) + 0.030 sin(2w − 0.5) + 0.095 exp(−((w + 0.32)/0.4)²)` — the Gaussian lobe bulges the rim at the pond outlet (radial spread > 1.18×). The grass top is a centre fan plus five rings (216 upward facets) sampled from a two-octave sine/cosine terrain with a raised back-left knoll, a flattened cottage plateau at z = 0.155 m and a pond basin dipping to −0.115 m. Per-facet colours are picked from six grass greens (mint, meadow, sage, lime, deep, teal) by low-frequency patch noise. A three-ring rim lip overhangs the underside (grass → dark grass → rock/soil). The rock tail descends through eight twisted rows (radius factor 0.88 → 0.065, z −0.56 → −3.56 m) with per-sector radial and vertical jitter, five six-sided hanging rock teeth and an off-centre tip at (0.13, −0.12, −3.90). Strata shift from `Rock_Cream/Peach/Sand` at the top through `Rock_Lilac/Mauve` to `Rock_Periwinkle/Indigo/Slate` at the point.
- **Cottage (`Cottage`, 2,077 tris, 29 materials):** placed at (−1.15, 0.48) and rotated 24° toward the hero camera. A 2.08 × 1.74 m stone plinth with staggered masonry blocks, quoins and three stone steps carries 1.88 × 1.54 × 1.16 m cream plaster walls up to a gable at z = 2.34 m. Half-timber framing adds corner posts, sill beams, top plates, studs, rails, a diagonal brace and a front gable truss with collar beam. Three windows glow warm yellow (emission strength 1.05): a 12-sided round gable window with 16-segment timber ring and cross mullions, plus left and right wall windows with mullions, sills and flower boxes of small faceted plants. The arched teal door (0.50 m wide, 8-segment arch frame, plank grooves, brass knob and plate) sits under a coral awning with timber brackets beside a glowing wall lantern. The twin-pitch roof (44.7° slope) carries four stepped shingle courses per side in coral, salmon and rose, a deep-rose ridge cap and timber bargeboards. A stone chimney with dark flue puffs four pale smoke spheres up to z = 3.70 m.
- **Pine trees (`Pine_1`, `Pine_2`, `Pine_3`, 84 tris each):** root-flared six-sided trunks embedded below the grass carry four stacked, jagged 9-sided foliage tiers with dark bottom caps. Tops stand at 3.09, 2.69 and 2.30 m; foliage shifts from deep teal at the base to mint-lime at the top. They frame the cottage on the left, behind-right and on the right pond bank.
- **Winding stone path (`Stone_Path`, 355 tris):** an eight-point Catmull–Rom spline from the cottage steps (−0.36, −0.74) swings right to x ≈ 0.62, then back left to the front-left rim at (−0.93, −2.40). Eleven irregular 8–9-sided domed stepping stones (cream, lilac and sand tops over lilac-shadow sides) are placed every ~0.35 m with sideways jitter, joined by smaller pastel companion pebbles.
- **Wooden fence (`Fence`, 216 tris):** four capped and finialled posts follow the 0.80 boundary contour at 194°, 212°, 230° and 247° along the left/front-left rim, linked by two staggered rows of timber rails (six rails) in warm cocoa and light timber, with clearance from the path and pond.
- **Pond (`Pond_Water`, 380 tris, 12 materials):** an oval water sheet (a = 1.06 m, b = 0.80 m, rotated −17°, surface at z = 0.10 m) built from a 20-sector centre and three rings in four glossy aqua, sky, light and deep water materials, with an outer ring tucked below the bank. Four thin ripple arcs, three notched lily pads, a six-petal pink-and-cream lotus with a golden centre, and four cattails with brown heads on the back-left shore animate the water.
- **Waterfall (`Waterfall`, 408 tris):** an 11-row ribbon starts inside the pond along its major axis, runs across the lip channel formed by the rim edge at 0.945 radial fraction, tips over the grass overhang and drops to z = −2.30 m. Four columns across with a centre bulge fan from 0.26 m to 0.53 m half-width; `Water_Deep` side skirts give thickness and four small foam blobs sit where the sheet meets the mist. All six water materials are used, mixing aqua edges, pale sky centre strips and white lip/impact bands.
- **Mist and clouds (`Mist_Clouds`, 1,140 tris):** ten jittered flat-shaded icosphere puffs (one subdiv-1, nine subdiv-2) cluster around the waterfall foot between z = −2.66 and −3.34 m, with five wider cloud blobs tucked beneath and behind the island. Three pale-blue mist materials carry a faint emission so the vapour stays soft.
- **Satellite floating rocks (`FloatingRock_1`–`FloatingRock_5`, 180–202 tris):** five miniature islands (10-sector outline, two grass-cap rings, six-row rock taper and off-centre tip) float at varied heights on all sides — 180–202 triangles each, 0.25–0.88 m clear of the main island. Each has a mint/lime grass cap and a peach-to-indigo tail; `FloatingRock_3` carries a tiny pink flower.
- **Decor (`Decor`, 1,730 tris):** five faceted bushes, six pastel boulders, shoreline stones around the pond (skipping the spill lip and outer rim), 26 five-blade grass tufts and 20 five-petal wildflowers (pink, cream, butter and lavender petals around golden icosphere centres) scattered across the meadow clear of the path, pond, cottage and fence.
- **Studio (`Studio`, never exported):** a flat sky-blue world (`#DCEBFF`, strength 0.46) supplies ambient fill, while a 75 m inward-facing `Studio_Backdrop` icosphere displays a four-stop light-blue emission gradient (`#E9F6FE` → `#C4E7FA` → `#A6DBF7` → `#86C7EF`) visible only to camera rays — orthographic world rays are constant, so the mesh backdrop gives the hero a true vertical sky gradient. A warm soft sun (`Key_Sun`, 1.88, 10° disc angle) provides soft shadows; three disc area lights add cool fill (80 W), cool rim (130 W) and warm bounce (55 W); two small warm point lights (4 W lantern, 3 W window) add cosy spill. Cycles (Metal GPU, CPU fallback), 128 samples, adaptive 0.02, denoised, **Standard** view transform to keep the pastel palette true, opaque film.
- **Cameras:** `Cam_Hero` is orthographic (ortho_scale 15.32, 1600 × 1000) along direction (1, −0.94, 0.80) — 30.3° elevation, 46.8° azimuth — auto-fitted to the diorama bounds with 7.5% margin. `Cam_Detail` (58 mm, 1600 × 1000) frames the cottage and pines; `Cam_Waterfall` (50 mm, 1200 × 1200) shows the pull-out; `Cam_Top` (50 mm, 1400 × 1000) looks down on the whole layout.
- **Web export (`export_glb.py`):** only the `FloatingIsland` tree is selected. The GLB is 707,016 bytes: 17 nodes (root empty + 16 mesh children), 8,278 triangles, 60 Principled materials, no textures, images, animations, skins, cameras or lights. Bounds are 10.627 × 6.644 × 7.973 m. Extensions used: `KHR_materials_clearcoat` (water and glossy accents) and `KHR_materials_emissive_strength` (`Window_Glow`). Model Room settings: order 14, wide card, accent `#F0968D`, hero view, exposure 0.65, environmentIntensity 0.55, bloom 0, heroDirection `[1.0, 0.8, 0.94]`.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 198 assertions:

- **Layout and hierarchy:** two collections; `FloatingIsland` holds one root empty and exactly 16 named meshes, all parented to the root, with no lights or cameras; `Studio` holds six lights, four cameras and one backdrop mesh.
- **Palette and materials:** no external images, image texture nodes or linked libraries; 60 Principled materials in use, all flat pastel colours (non-water vertex-free saturation ≤ 0.66, average 0.33, no near-black values); 14 key palette swatches match their source hex exactly; water materials are glossy with clearcoat; `Window_Glow` emits warm light; brass is metallic.
- **Island body:** ≥ 780 triangles; irregular outline spread ≥ 1.18× with an outlet lobe; 190+ upward grass facets covering 33–42 m² in five or more grass greens; pond-basin facets depressed below the waterline; all eight rock shades on the underside; taper checks at z < −1.8 m and z < −2.9 m; hanging rock teeth and the off-centre tip at −3.90 m.
- **Pond, waterfall and mist:** pond water area 2.4–3.2 m² at z ≈ 0.10 inside the ellipse and island top, reaching the outlet; waterfall uses all six water materials, drops ≥ 2.3 m below −2.25 m, begins in the pond and hangs outside the rim with a wider base; mist uses only `Mist_*` materials, reaches below −4 m and wraps the waterfall foot.
- **Cottage, pines, path, fence:** all 24 cottage materials, roof ridge at 2.60 m, smoke to 3.70 m, embedded plinth, arched teal door on the local front wall, three lit windows plus lantern verified in cottage-local coordinates, four roof shades; exactly three pines of 84 tris each with decreasing heights 3.09 / 2.69 / 2.30 m and embedded trunks; path uses four pastel stone shades, winds right then left, starts at the steps and stays clear of the pond; four fence posts with six rails on the left rim, clear of the path.
- **Satellite rocks and decor:** five detached rocks, each ≥ 0.25 m from the main body (measured 0.25–0.88 m), with grass caps, full rock palettes and varied heights; the tiny flower on rock 3; 20 wildflowers, five bushes, six boulders and grass tufts on the meadow clear of the pond.
- **Studio and output:** orthographic `Cam_Hero` aimed at 30.3° / 46.8° with ortho scale 15.32 and 1600 × 1000 output; three secondary cameras; soft sun (10°), three disc area lights and two warm point lights; light-blue emission backdrop visible only to camera rays; `Standard` view transform; Cycles; opaque film.

`scripts/export_glb.py` reads the GLB back and confirms 17 nodes, 16 meshes, 60 materials, 8,278 triangles, zero images/textures/animations/cameras/skins, root `FloatingIsland` with 16 mesh children, bounds 10.627 × 6.644 × 7.973 m, and only the clearcoat + emissive-strength extensions.

Model Room was verified with Ardia against a fresh production build on `127.0.0.1:4173`: the gallery lists 12 scenes with the Pastel Isle card (707 KB, wide 1600 × 1000 thumbnail) linking to `/models/floating-island`; the model page loads with `aria-busy="false"`, one live WebGL canvas and zero console errors or uncaught rejections; Hero, Front, Side, Top, Spin and Reset controls respond and update `aria-pressed`; the GLB download link returns HTTP 200 with the full 707,016-byte binary; and `/models/node-forest` still loads unchanged. `pnpm format:check`, `pnpm lint`, `pnpm typecheck` and `pnpm build` all pass.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend (geometry, materials, lights, cameras, backdrop)
"$BLENDER" -b --factory-startup --python scripts/build_floating_island.py

# 2. Audit the hierarchy, island, cottage, pond, waterfall, rocks and studio
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Waterfall,Cam_Top 1.0 128

# 4. Export model.glb from FloatingIsland and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 5. Refresh the Model Room catalog and production build
cd ../apps/viewer && pnpm build
```

## Layout

```text
floating-island/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, detail, waterfall, top}.png
└── scripts/
    ├── build_floating_island.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "linear"`, exposure `1`, saturation `0.25`, bloom `0.0` at threshold `2.0`, environment `0.15`.
- Fill: ambient `#dcebff` at intensity `0.55`.
- Lights: 1 directional, 3 soft spot and 2 point lights; 3 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
