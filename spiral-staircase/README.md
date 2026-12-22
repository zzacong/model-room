# Helix 540

A compact spiral staircase in dark steel and golden oak, built procedurally in Blender 5.3 and lit as a warm studio still. Twenty-four identical wedge treads cantilever from tapered steel brackets around a 20 cm steel column, climbing exactly 3 m in one and a half turns; a continuous oak helical handrail rides 90 cm above every step on one slim steel baluster per tread. Every tread, bracket, baluster, rail section, shader, light and camera is generated from code.

![Helix 540](renders/hero.png)

## Requirement checklist

| Requirement | How the scene meets it | Measured in `scripts/check_scene.py` |
| --- | --- | --- |
| Rises 3 m | Base plate top is the floor at z = 0.000 m; 24 risers of 0.125 m put the `Tread_24` surface at 3.000 m | Floor 0.000000 → top tread 3.000000 m; all 24 risers 0.125000 m, spread 0.00e+00 |
| Exactly one and a half full rotations | Each step advances 22.5° and each wedge is 22.5° wide, so the 24 wedges tile one contiguous 540° annulus | Unwrapped tiling −0.0000° → 540.0000° = 540.000024° = 1.5000 turns; max neighbour gap 2.07e-05° |
| Central column 20 cm in diameter | 64-sided steel shaft centred on the stair axis | 0.200000 m (20.00 cm) diameter, radial spread 6.8e-09 m over z = 0…3.105 m |
| 24 identical wedge-shaped steps | One `Tread_Wedge` mesh instanced at 24 procedural positions | 24 treads, 22.50000° plan wedge, 42 mm thick, 0.095–1.050 m radius, 8.8830 L each (spreads < 1.2e-07 m / 3.5e-06°) |
| Even rise and rotation, generated procedurally | Closed-form `i × 0.125 m` and `(i − 0.5) × 22.5°` placement in a loop; no hand-placed geometry | 24 risers 0.125000 m; 23 centre-to-centre advances 22.499979–22.500011° |
| Continuous helical handrail at 90 cm above each step, on the outer edge | One closed swept tube, r = 0.980 m, 540° from the first step's leading edge to the last step's end | Rail centreline − tread top = 0.900000 m at all 24 step centres; outer surface r = 1.002 m, 48 mm inside the 1.050 m tread edge; 1 solid, 1 component |
| One vertical baluster per step | 24 straight balusters, each at its own tread's outer-edge centre | 24 balusters for 24 treads (bijection), each 0.900 m from tread top to rail centreline, lean < 6.1e-08 m |
| Dark steel structure, oak treads | `Steel_Dark` / `Steel_Satin` on column, base plate, brackets and balusters; `Oak_Treads` / `Oak_Handrail` on all walking and hand surfaces | Steel linear base ≤ 0.082, metallic 0.90–0.92, roughness 0.32–0.38; oak non-metallic PBR, roughness mean 0.420, 3 packed 1024² maps |

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.06 MB, 75 nodes / 6 meshes, 25,608 triangles, 4 materials, 3 embedded PNG textures, no animations, lights, cameras or extensions |
| `scene.blend` | Editable Blender source (1.03 MB) with the `SpiralStaircase` tree (`Treads`, `Structure`, `Handrail`), packed oak textures, and the render-only `Studio` collection (cyclorama, 6 area lights, 4 cameras) |
| `renders/hero.png` | Final 1200 × 1500 (4:5) Cycles hero still, also the gallery card source |
| `renders/overhead.png` · `renders/detail.png` · `renders/structure.png` | High three-quarter view of the 1.5-turn helix (1300 × 1300); treads, bracket and baluster-to-rail close-up (1600 × 1000); low view of the cantilever brackets and base plinth (1600 × 1000) |
| `assets/textures/oak_{basecolor,orm,normal}.png` | 1024 × 1024 tileable quarter-sawn oak albedo, roughness/metallic and grain-relief maps (375 KB + 148 KB + 282 KB) |
| `model.json` · `thumbnail.webp` | Gallery metadata (order 18, tall 4:5 card, accent `#C98A4B`) and 1200 × 1500 card image (79 KB) |
| `scripts/make_textures.py` | Generates the tileable oak texture set with numpy |
| `scripts/build_spiral_staircase.py` | Procedural scene builder: stairs, column, base, brackets, handrail, balusters, materials, studio, cameras |
| `scripts/check_scene.py` | Read-only geometry and material audit against the brief (41 assertions) |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `SpiralStaircase` tree with web oak material twins and readback |

## The build

Overall size is 2.170 × 2.170 × 4.0245 m (X × Y × Z): a Ø 2.170 m dark steel base plate (40 mm thick, top at z = 0) carries a Ø 2.100 m tread spiral and the rail crown reaches z = 3.9845 m. Geometry and studio live in separate collections; `Studio` is never exported. All 75 exported meshes are closed, single-component, outward-facing solids with no modifiers.

- **Stair geometry:** 24 steps × 0.125 m rise = 3.000 m and 24 steps × 22.5° = 540° = 1.5 turns. Step `i` (1…24) is generated at centre angle `(i − 0.5) × 22.5°` counter-clockwise from +X and top height `i × 0.125 m`; each wedge spans one 22.5° bay, so the 24 wedges tile a contiguous 540° annulus exactly. The first riser runs from the floor to `Tread_01` at 0.125 m and the last tread stands at 3.000 m.
- **Central column and base (`Structure_Column`, `Structure_BasePlate`):** the column is a 64-sided steel shaft of constant 0.200 m diameter from z = 0 to 3.105 m, chamfered to Ø 0.172 m and capped at z = 3.120 m, 120 mm above the top tread. The base plate is a 96-sided steel plinth, Ø 2.170 m, from z = −0.040 m to a flat floor at z = 0 with a 10 mm top chamfer.
- **Oak treads (`Tread_01`–`Tread_24`):** one shared closed mesh, `Tread_Wedge`, 200 triangles each. Each wedge is a true annular sector: outer radius 1.050 m (top face reaches r = 1.036 m through a 14 mm round-over nose), inner radius 0.095 m so it is housed 5 mm into the 0.100 m column, thickness 42 mm, with a 4 mm bottom chamfer, vertical sides, flat top and bottom, and 3-segment round-over rings shaded smooth while the chamfer, sides and caps stay crisp. UVs run the grain radially along the board, around the rounded nosing and as edge grain on the radial cut ends. Consecutive treads clear each other by 0.083 m vertically.
- **Steel cantilever brackets (`Structure_Bracket_01`–`Structure_Bracket_24`):** one shared 8-station lofted blade mesh (124 triangles each), 0.060 m wide × 0.078 m deep at the root tapering to 0.030 × 0.030 m, with a tip chamfered to 76% section and 4 mm edge chamfers. Each root is embedded 2 mm into the column (r = 0.098 m), the blade reaches r = 0.900 m under the tread centreline and its top face meets the tread underside (top − 0.042 m). The lowest blade clears the floor by 5 mm at step 1 and every blade clears the tread below by 47 mm.
- **Helical handrail (`Handrail_Helix`):** a single continuous swept round tube, Ø 44 mm, radius 0.980 m, 6,120 triangles. Its closed-form centreline is `z(θ) = 0.900 + 0.125 × (θ / 22.5° + 0.5)` for θ = 0°…540°, so it sits exactly 0.900 m above the walking surface at every step's outer-edge centre, starts at the leading edge of step 1 (z = 0.9625 m) and ends at the trailing edge of step 24 (z = 3.9625 m), rising 3.000 m over 540° (pitch 2.000 m per turn). 144 stations at 3.75° (every step centre is a station) × 20 sides, with 4-ring rounded end caps; the outer surface r = 1.002 m stays 48 mm inside the tread edge.
- **Balusters (`Baluster_01`–`Baluster_24`):** one shared lathed mesh (440 triangles each), one per tread. A Ø 54 mm × 5.5 mm base flange with a 2 mm chamfer rests on the tread top (axis r = 0.980 m, flange reach 1.007 m, inside the 1.050 m tread edge), a straight Ø 24 mm rod rises to the rail centreline 0.900 m above, and a small turned collar and 10 mm tip finish it 22 mm inside the 44 mm rail.
- **Materials:** `Oak_Treads` and `Oak_Handrail` are non-metallic Principled materials driven by the packed oak albedo, ORM (G roughness mean 0.420, B metallic 0) and normal maps; the handrail multiplies the albedo by (0.84, 0.76, 0.68), scales roughness by 0.82 and uses normal strength 0.45 against the treads' 0.55 for a hand-rubbed finish. `Steel_Dark` (linear base 0.051, 0.061, 0.082; metallic 0.90; roughness 0.38) covers the column, base plate and brackets; `Steel_Satin` (0.037, 0.045, 0.061; 0.92; 0.32) covers the balusters.
- **Oak textures:** `make_textures.py` builds the 1024² set from FFT-filtered tileable noise — twenty calm, nearly straight growth rings across V (20 rings per 1 m tile), long fibre streaks, sparse open-pore dashes, quarter-sawn medullary-ray fleck and broad honey colour drift; mean albedo is sRGB (132, 92, 55). Treads and rail share a 1 m tile: radial along each board, wrapping the nosing, and edge-grain on the cut sides.
- **Studio (`Studio`, not exported):** a warm plaster cyclorama (48 m wide sweep with subtle procedural mottling), a low warm world fill and six camera-invisible area lights — a large warm key window from camera-left, cool right fill, overhead softbox, warm and cool rim strips and a backdrop wash — rendered in Cycles (Metal GPU, CPU fallback) with `AgX` / `Medium High Contrast`.
- **Cameras:** `Cam_Hero` (78 mm, 1200 × 1500, 24° azimuth, 15° elevation, 15.4 m) frames the full staircase in the 4:5 card; `Cam_Overhead` (70 mm, 1300 × 1300, 56° elevation) looks down on the 1.5-turn helix; `Cam_Detail` (85 mm, 1600 × 1000) closes in on mid-height treads, bracket and baluster–rail joins; `Cam_Structure` (46 mm, 1600 × 1000, 2° elevation) shows the cantilever brackets and base plinth from near floor level.
- **Web export (`export_glb.py`):** only the 75 `SpiralStaircase` meshes are selected (`export_apply=True`, Y-up, tangents on). In memory the two oak materials are rebuilt as glTF-friendly twins with explicit factors (`Oak_Handrail` baseColorFactor 0.84/0.76/0.68, roughnessFactor 0.82, normal scale 0.45; `Oak_Treads` untinted, normal scale 0.55) and the three oak PNGs are embedded once. The GLB is 1,060,872 bytes, 75 nodes, 6 meshes, 4 materials, 3 images / 6 textures, 25,608 triangles (treads 4,800, structure 4,128, handrail 16,680), zero animations/cameras/skins/lights and no extensions. Bounds 2.170 × 2.170 × 4.0245 m. Model Room uses order 18, tall card, accent `#C98A4B`, hero view, exposure 0.92, environmentIntensity 0.9, bloom 0 and heroDirection `[0.46, 0.3, 1]`.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 41 assertions (exit 0):

- **Hierarchy and solids:** `SpiralStaircase` splits into `Treads` (24), `Structure` (26: column, base plate, 24 brackets) and `Handrail` (25: rail + 24 balusters), with `Studio` apart; no non-mesh objects, no modifiers, and all 75 meshes are closed, single-component solids with positive signed volume.
- **Steps against the brief:** 24 treads share one mesh and agree on radius, thickness, wedge angle and volume; every tread is an exact 22.5° wedge, 42 mm thick, 0.095–1.050 m radius; all 24 risers measure 0.125000 m and total rise is 3.000000 m from floor to `Tread_24`; all 23 centre-to-centre advances measure 22.499979–22.500011°, and the 24 wedge intervals tile −0.0000° → 540.0000° = 1.5000 turns with 2.07e-05° maximum gap; consecutive treads are separated by 0.083 m vertically.
- **Column and base:** the column shaft measures 0.200000 m across at 9 heights along all 64 sides on the stair axis (centre within 2e-19 m), capped at 3.120 m; the base plate floor plane is z = 0 and its underside z = −0.040 m.
- **Structure:** 24 brackets each touch their tread's underside at 42 mm below the top, root at r = 0.098 m, tip at r = 0.900 m, aligned with the tread centres; lowest blade underside z = 0.005 m; 47 mm clearance above the tread below.
- **Handrail and balusters:** the rail is one closed solid whose 24 step-centre sections are 20-vertex circles of radius 0.022000 m at r = 0.980000 m, each 0.900000 m above its tread top; nine 45° sections confirm constant helix pitch of 2.0000 m per turn; rounded tip positions confirm an exact 540° span rising 3.0000 m; 24 balusters stand one per tread at r = 0.9800 m, 0.900 m tall, 24 mm rods with zero lean, tops on the rail centreline, flange reach 1.007 m inside the tread edge.
- **Materials and studio:** treads use only `Oak_Treads`, the rail only `Oak_Handrail`, all structure `Steel_Dark`, all balusters `Steel_Satin`; oak materials are non-metallic with three packed 1024² maps (albedo sRGB, ORM and normal non-color, ORM blue 0, green mean 0.420); steel materials are dark (max linear channel ≤ 0.082), metallic 0.90–0.92 and roughness 0.32–0.38; Studio holds the sweep, 6 camera-invisible area lights and the 4 named cameras with Cycles/AgX defaults.

`scripts/export_glb.py` reads the GLB back and confirms 1,060,872 bytes, 75 nodes, 6 meshes, 25,608 triangles, 4 materials (`Steel_Satin`, `Steel_Dark`, `Oak_Treads`, `Oak_Handrail`), 3 PNG images, 0 animations/cameras/skins, no extensions, bounds 2.17 × 2.17 × 4.0245 m, and the expected node prefixes (`Tread_` 24, `Structure_Bracket_` 24, `Baluster_` 24, `Handrail_` 1, column 1, base plate 1).

Model Room was verified with Ardia against a fresh production build on `127.0.0.1:4185` in an isolated session: the gallery lists 14 scenes with the Helix 540 tall 4:5 card (1.1 MB, 1200 × 1500 thumbnail loaded, accent `#C98A4B`) linking to `/models/spiral-staircase`; the model page reaches `aria-busy="false"` with one live WebGL canvas and zero console errors or uncaught rejections (only the app's pre-existing `THREE.Clock` deprecation warning); Hero, Front, Side, Top, Spin and Reset respond and update `aria-pressed`, with Spin visibly rotating the model; the GLB download link returns HTTP 200 with the full 1,060,872-byte binary. `pnpm format:check`, `pnpm lint`, `pnpm typecheck` and `pnpm build` all pass.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the oak texture set (only needed if the recipe changes)
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend (geometry, materials, lights, cameras, backdrop)
"$BLENDER" -b --factory-startup --python scripts/build_spiral_staircase.py

# 3. Audit every requirement against the saved geometry and materials
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 4. Render the final stills into renders/ (optional: cameras, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Overhead,Cam_Detail,Cam_Structure 1.0 128

# 5. Export model.glb from SpiralStaircase and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 6. Refresh the Model Room catalog and production build
cd ../apps/viewer && pnpm build
```

## Layout

```text
spiral-staircase/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/oak_{basecolor,orm,normal}.png
├── renders/{hero, overhead, detail, structure}.png
└── scripts/
    ├── make_textures.py
    ├── build_spiral_staircase.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#a29b95` at intensity `0.628`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
