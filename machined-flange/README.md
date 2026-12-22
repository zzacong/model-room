# The Indexing Flange

A CAD-style circular mounting flange built procedurally in Blender 5.3 and finished like a product still. The part is a Ø200 mm × 16 mm steel disc with a concentric Ø80 mm through-bore and eight Ø12 mm bolt holes equally spaced on a 160 mm pitch circle; each bolt hole opens into a Ø20 mm counterbore cut 5 mm down from the top face, and every exposed machined edge carries a 1 mm × 45° bevel. None of those features are baked into the mesh: the base is an untouched blank and the cuts are three live Boolean Difference modifiers on the Exact solver, each driven by a cutter preserved in a separate hidden collection. The evaluated solid is watertight with **0 non-manifold edges**, **10,088 triangles**, genus 9 and a lathe-turned satin steel material. Every dimension, material, light and camera is generated from code.

![The Indexing Flange](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 0.303 MB (303,072 bytes), 1 scene, 1 node (`Flange_Machined`), 1 mesh, 1 primitive, 10,088 triangles, 10,060 vertices, 1 material (`Steel_Machined_Satin`), `POSITION` + `NORMAL`, no textures, lights or cameras |
| `scene.blend` | Editable source: `Flange_Machined` (live stack on the untouched `Flange_Blank_D200x16` blank), `Cutters` (hidden live Boolean operands) and `Studio` (graphite stage, six area lights, world, four cameras, procedural steel plus web and section materials) |
| `renders/hero.png` | 1600 × 1000 Cycles hero still (matches the `wide` card) |
| `renders/top.png` | 1400 × 1400 orthographic plan on a dark field showing the outer diameter, bore, pitch circle and all eight counterbored bolt holes |
| `renders/detail.png` | 1600 × 1000 three-quarter close-up of one counterbore: chamfered opening, Ø20 mm wall, 5 mm step floor, Ø12 mm through-bore and the lathe-turned finish |
| `renders/section.png` | 1600 × 1000 cutaway at y = 0 (built in memory while rendering, orange cut faces) showing the 16 mm thickness, 5 mm counterbore steps, 12 mm through-holes and the 80 mm bore |
| `assets/report.json` | Audit report written by `check_scene.py`: requested figures, every feature fit, bevel rims, modifier stack, cutter shells, studio, GLB read-back and all 35 checks |
| `model.json` · `thumbnail.webp` | Gallery metadata (`wide`, accent `#F0843E`, viewer overrides) and 1600 × 1000 WebP card (39.5 KB) |
| `scripts/flange_common.py` | Shared drawing dimensions, names, camera map and paths |
| `scripts/build_flange.py` | Deterministic scene builder from factory startup: blank, cutters, live modifier stack, materials, studio, cameras |
| `scripts/render_views.py` | Headless Cycles renderer for `Cam_Hero`, `Cam_Top`, `Cam_Detail` and the in-memory `Cam_Section` cutaway |
| `scripts/export_glb.py` | Headless single-object GLB exporter with read-back summary |
| `scripts/check_scene.py` | Read-only audit of the evaluated mesh, stack, cutters, materials, studio, files and GLB; writes `assets/report.json` |

## The build

Modelling is in metres (1 Blender unit = 1 m, displayed in millimetres) so the GLB exports at true scale. The flange axis is Blender +Z, the bottom face sits on z = 0 and the top face on z = 16 mm; hole angles are measured counter-clockwise from +X.

- **Blank (`Flange_Blank_D200x16`):** one capped 192-sided cylinder, R 100 mm, z 0–16 mm: 384 vertices, 194 faces, every vertex on the Ø200 mm circle. `Flange_Machined` uses this mesh directly and carries identity transforms; no cut exists in the base data.
- **Live modifier stack (in order):**
  1. `Cut_ThroughBore_D80` — Boolean, `DIFFERENCE`, solver `EXACT`, operand `CUT_ThroughBore_D80`
  2. `Cut_BoltHoles_8x_D12` — Boolean, `DIFFERENCE`, solver `EXACT`, operand `CUT_BoltHoles_8x_D12`
  3. `Cut_Counterbores_8x_D20x5` — Boolean, `DIFFERENCE`, solver `EXACT`, operand `CUT_Counterbores_8x_D20x5`
  4. `Bevel_1mm_MachinedEdges` — Bevel, `EDGES`, offset, width 1.0 mm, 1 segment, profile 0.5, angle limit 30°, clamp overlap off
  5. `SmoothByAngle_30deg` — Geometry Nodes `Smooth by Angle` at 30°, normals only (marks the 45° chamfer boundaries sharp so the flat faces stay flat)
- **Cutters (`Cutters` collection, `hide_viewport` and `hide_render` both on, layer `is_visible = False`, objects in wire display and `hide_render = True`):** `CUT_ThroughBore_D80` is one closed R40 mm cylinder, z −4…20 mm. `CUT_BoltHoles_8x_D12` holds eight closed R6 mm cylinders at (80·cos 45k, 80·sin 45k) mm, z −4…20 mm. `CUT_Counterbores_8x_D20x5` holds eight closed R10 mm cylinders on the same axes, z 11…20 mm, so their bottom caps form the counterbores' 5 mm floor 5 mm below the top face. Every cutter overshoots the top and bottom faces by 4 mm so no cutter cap is coplanar with a flange face. All three are closed shells with 0 non-manifold edges and stay referenced by the live modifiers.
- **Bevel notes:** with 60 sides per counterbore (chord sagitta 0.014 mm; outer and bore 192 sides, bolt holes 48 sides) the Exact solver leaves every pre-bevel edge at least 0.11 mm long. Clamp overlap is disabled deliberately: the solver bridges face loops with a few 0.1–0.2 mm arcs on the rim circles, and clamping shrinks the whole chamfer to the shortest arc (0.27 mm). Unclamped, the 1 mm chamfer folds cleanly around them.
- **Procedural steel (`Steel_Machined`, 19 nodes, no image textures):** two incommensurate concentric ring fields in the object-space radius (pitch A 36,000 rad/m ≈ 0.175 mm, pitch B 59,000 rad/m ≈ 0.107 mm) drive roughness (0.215–0.30 ± 0.016) and a subtle bump (strength 0.04, distance 0.03 mm); a slow noise adds satin blotches; colour runs between linear (0.470, 0.490, 0.525) and (0.570, 0.590, 0.630); metallic 1.0, anisotropic 0.55 along a radial tangent turned 90° (circumferential grooves). Two extra materials are kept with fake users: `Steel_Machined_Satin` (the image-free Principled twin used for the GLB: linear base 0.62/0.64/0.68, metallic 1.0, roughness 0.29, backface culling) and `Section_CutFace` (orange, linear 0.52/0.07/0.01).
- **Studio (`Studio`, not exported):** a matte-satin graphite stage (radius 9 m, base 0.014/0.015/0.019, roughness 0.56, fine grain bump), a cool world fill (0.020, 0.028, 0.048 at 0.18) and six area lights: `Light_Key_Softbox` (15 W, 0.92 × 0.62 m, warm), `Light_Fill_Cool` (2.5 W), `Light_Rim_Warm` (16 W), `Light_Rim_Cool` (15 W), `Light_Edge_Strip` (3 W) and `Light_Backdrop_Wash` (4 W, cool blue). Cycles runs on the Metal GPU with GPU denoising and the GPU compositor (CPU fallback), 128 samples saved as the scene default (the shipped stills were rendered with 160), adaptive threshold 0.015, OpenImageDenoise, AgX `Medium High Contrast`.
- **Cameras:** `Cam_Hero` (84 mm, 1600 × 1000, 0.645 m, −58° azimuth, 33° elevation, exposure −0.05) frames the full disc on the warm-to-cool stage; `Cam_Top` (orthographic, 0.250 m frame, 1400 × 1400, exposure −0.2) drops the stage in `render_views.py` and raises the world fill so the plan reads as a clean technical view on dark navy; `Cam_Detail` (95 mm, 1600 × 1000, at 35° elevation close on the 0° counterbore); `Cam_Section` (82 mm, 1600 × 1000) looks at the in-memory y = 0 cutaway. `render_views.py` builds that section only for `Cam_Section`: it copies the evaluated flange, subtracts a box covering y < 0 with an Exact Boolean, assigns the orange material to the planar cut faces and adds a dedicated 7 W fill light; nothing is saved back to `scene.blend`.
- **Web export:** `export_glb.py` selects only `Flange_Machined`, swaps its material in memory to `Steel_Machined_Satin`, evaluates the whole stack (`export_apply=True`) and writes Y-up glTF. Cutters, stage, lights and cameras are never exported. Model Room uses the `wide` card, default `hero` view, exposure 1.05, environment intensity 0.95, no bloom and hero direction `[0.445, 0.545, 0.71]` (the same −58° / 33° camera direction as `Cam_Hero`).

## Report

Figures measured by `scripts/check_scene.py` on the evaluated mesh of the saved `scene.blend`; the same values are in `assets/report.json` under `report`.

- **Overall dimensions:** **200.000 × 200.000 × 16.000 mm** (bounds −100.000…+100.000 mm in X and Y, 0.000…16.000 mm in Z; 0.200 × 0.200 × 0.016 m). Thickness **16.000 mm**.
- **Non-manifold edges:** **0** (8,835 edges, every one shared by exactly two faces; 0 boundary edges, 0 wire edges, 0 edges with more than two faces, 0 non-manifold vertices, 0 loose vertices, 0 inconsistent-orientation edges).
- **Through-bore:** Ø**80.000 mm**, R 40.000 mm, centre (0.0000, 0.0000) mm, 384 wall vertices fitted with 0.00000 mm residual.
- **Pitch circle diameter:** **160.000 mm** (R 80.000 mm); per-hole PCD 160.00000–159.99992 mm.
- **Bolt holes:** 8 × Ø**12.000 mm** through, fitted diameters 12.0000 / 12.0000 / 11.9996 / 12.0000 mm.
- **Counterbores:** 8 × Ø**20.000 mm** (fitted 19.9996–19.9997 mm), **5.000 mm** deep from the top face (floor plane z = 11.000 mm, flat floor annulus R 7.000–9.000 mm, cylindrical wall z 12.0–15.0 mm, chamfered top opening Ø 22.002 mm at z = 16 mm).
- **Angular spacing:** **45.000°** (measured 45.0000°, 44.9999°, 45.0001°, 45.0000°, 45.0000°, 45.0000°, 45.0000°, 45.0000°; maximum deviation 0.00012°).
- **Bevel:** **1.000 mm** × 45° (Bevel modifier width 1.000 mm; 36 measured rim legs mean 1.0016 mm, min 1.0001, max 1.0021; axial legs 1.0000 mm; 2,514 chamfer faces, median angle 45.0000°).

Bolt-hole centres measured on the evaluated mesh (X, Y in the flange plane, Z up; axis position, 4 decimal places as printed by the audit, `assets/report.json` keeps 5):

| Hole | Angle | Centre X (mm) | Centre Y (mm) | Ø bolt hole (mm) | Ø counterbore (mm) | Depth (mm) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 0° | 80.0000 | 0.0000 | 12.0000 | 19.9996 | 5.0000 |
| 2 | 45° | 56.5685 | 56.5685 | 12.0000 | 19.9997 | 5.0000 |
| 3 | 90° | 0.0002 | 80.0000 | 11.9996 | 19.9997 | 5.0000 |
| 4 | 135° | −56.5685 | 56.5685 | 12.0000 | 19.9997 | 5.0000 |
| 5 | 180° | −80.0000 | 0.0000 | 12.0000 | 19.9997 | 5.0000 |
| 6 | 225° | −56.5685 | −56.5685 | 12.0000 | 19.9996 | 5.0000 |
| 7 | 270° | 0.0000 | −80.0000 | 12.0000 | 19.9997 | 5.0000 |
| 8 | 315° | 56.5685 | −56.5685 | 12.0000 | 19.9997 | 5.0000 |

Nominal centres are (80 cos 45k, 80 sin 45k) mm with 160/√2 = 56.568542 mm; the largest measured centre error is 0.00017 mm (hole 3). Z reference planes: bottom face z = 0.000 mm, mid-plane z = 8.000 mm, counterbore floor z = 11.000 mm, top face z = 16.000 mm.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only (it never saves the `.blend`), evaluates `Flange_Machined` through the depsgraph and audits the result: **35 checks passed, 0 failed**.

- **Live stack and hidden cutters:** the five modifiers are present in order, each Boolean is `DIFFERENCE` / `EXACT` / object operand pointing at its cutter in `Cutters`, the Bevel is 1.0 mm, 1 segment, 45°, angle-limited 30° with clamp overlap off, and `SmoothByAngle_30deg` is `Smooth by Angle` at 30°. The base mesh is still the uncut blank (384 vertices all on R 100 mm, 194 faces, no bore or holes). `Cutters` is hidden from viewport and render (`is_visible = False`), while the modifiers still reference all three cutters. Cutter shells: bore 1 × R 40 mm (z −4…20), bolt holes 8 × R 6 mm (z −4…20), counterbores 8 × R 10 mm (z 11…20), all centred on the drawing coordinates, all closed with 0 non-manifold edges.
- **Topology:** 5,028 vertices, 8,835 edges, 3,791 faces → 10,088 triangles; 1 connected component; Euler characteristic V − E + F = −16 → genus 9 (1 through-bore + 8 bolt holes); 0 zero-length edges, 0 zero-area faces, smallest face 0.105 mm². Enclosed volume 398,472.42 mm³ against 398,496.37 mm³ for the ideal 1 mm chamfered solid (−0.006%; the unchamfered nominal solid is 399,711.12 mm³).
- **Feature fits (least-squares circles on evaluated wall vertices):** bore wall rings at z = 1.0 and 15.0 mm give centre (0.00000, 0.00000) mm and Ø 80.0000 mm (384 points, residual < 0.00001 mm). Bolt-hole wall rings at z = 1.0 and 10.0 mm give centres as tabled and Ø 12.0000 mm (holes 1, 2, 4–8: residual < 0.00001 mm; hole 3: Ø 11.9996 mm, residual 0.0104 mm from one bridge vertex nudged by the bevel). Counterbore wall rings at z = 12.0 and 15.0 mm give Ø 19.9996–19.9997 mm (residual 0.0081–0.0134 mm) with concentricity to the bolt hole ≤ 0.00035 mm. Counterbore floors are flat at z = 11.0000 mm with 108 vertices each.
- **Independent ray probes (`BVHTree`):** at mid-plane z = 8 mm, 24 rays per circle aimed at wall vertices return Ø 200.000 out, Ø 80.000 bore, Ø 12.000 for all eight bolt holes, Ø 20.000 for all eight counterbores at z = 13.5 mm, and vertical rays at r_h = 8 mm give a 5.000 mm depth to every counterbore floor.
- **Bevel:** the flat top plane ends at R 99.000 mm (outer), R 41.000 mm (bore) and r_h 11.0014 mm around each counterbore; the bottom plane ends at R 99.000 mm, R 41.000 mm and r_h 7.0021 mm at each hole exit; each counterbore floor ends at r_h 7.0021 mm (inner) and r_h 8.9986 mm (outer). All 36 radial rim legs lie in 1.0001–1.0021 mm. Evaluated vertices sit on z levels 0, 1, 10, 11, 12, 15 and 16 mm only, so every axial chamfer leg is 1.0000 mm. Planar land areas: top 22,468.59 mm² (ideal 22,468.67), bottom 24,276.08 mm² (ideal 24,278.23), counterbore floors 802.67 mm² (ideal 804.25). Top-face corner normals are all (0, 0, 1) across 910 corners and chamfer corner normals keep |z| in 0.7048–0.7157, so the flat faces and the 45° chamfers shade separately.
- **Renders and card:** `hero.png` 1600 × 1000, `top.png` 1400 × 1400, `detail.png` 1600 × 1000, `section.png` 1600 × 1000, `thumbnail.webp` 1600 × 1000 (39,720 bytes).
- **Exported GLB (read back from disk):** glTF 2.0 binary, 303,072 bytes; 1 scene, 1 node `Flange_Machined` with no transform, 1 mesh / 1 primitive, 10,088 triangles (matching the evaluated mesh), 10,060 vertices, attributes `POSITION` and `NORMAL` (unit length), uint16 indices, no textures, images, animations, cameras, skins or extensions. Material `Steel_Machined_Satin`: baseColorFactor [0.62, 0.64, 0.68, 1], metallic 1.0, roughness 0.29, `doubleSided: false`. glTF Y-up bounds: min [−0.1, 0.0, −0.1], max [0.1, 0.016, 0.1] m → 0.200 × 0.016 × 0.200 m (X, Y, Z). The axis mapping is glTF (x, y, z) = Blender (x, z, −y): the flange axis (Blender +Z) is glTF +Y, so the 16 mm thickness lies along Y. Welding coincident glTF vertices at 0.001 mm recovers 5,028 vertices with 0 non-manifold edges and 0 orientation mismatches, so the exported triangle mesh is watertight as well.

Caveats, stated plainly: the counterbore and bolt-hole fits carry sub-0.014 mm residuals because the Bevel rounds a handful of Exact-solver bridge vertices on the rim circles by a fraction of its width (circumferences stay within 0.002 mm of nominal, one hole-3 wall fit reads Ø 11.9996 mm); `use_clamp_overlap` is off on the Bevel for the reason given above; `section.png` is an in-memory render-time cutaway and is not saved into `scene.blend`; the GLB uses a constant PBR twin of the procedural steel and carries no texture maps.

Model Room verified on the fresh production build on port 4173 with Ardia (session `model-flange`): the `The Indexing Flange` card sits in row 4 of the gallery beside `Aurelia 35` with a loaded 1600 × 1000 thumbnail and 303 KB size, and `/models/machined-flange` reaches `aria-busy="false"` in 1.2 s with the placard, a single WebGL canvas, and the flange reading cleanly in Hero and Top views. The coordinator re-ran `check_scene.py` against the saved scene: 35 passed, 0 failed.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend from factory startup (blank, cutters, live stack, steel, studio, cameras)
"$BLENDER" -b --factory-startup --python scripts/build_flange.py

# 2. Render the four stills into renders/ (optional: cameras, resolution scale, samples, out_dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Top,Cam_Detail,Cam_Section 1.0 160

# 3. Export model.glb (evaluated flange only), refresh the gallery card, audit everything
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

## Layout

```text
machined-flange/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/report.json
├── renders/{hero, top, detail, section}.png
└── scripts/
    ├── flange_common.py
    ├── build_flange.py
    ├── render_views.py
    ├── export_glb.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#272f3e` at intensity `0.546`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
