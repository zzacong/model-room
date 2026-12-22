# Sunday Gingham

A round honey-oak table laid with a red-and-white gingham tablecloth and a ceramic bowl of three apples, built procedurally in Blender 5.3. The table is 80 cm across and 75 cm tall, standing on four square legs that taper from 56 mm to 33 mm and splay outward. The 140 cm square cloth starts as a perfectly flat sheet floating 4 cm above the tabletop; a Blender Cloth simulation drops it onto the table, whose top, apron and four legs are Collision objects, and the settled frame is baked and applied to the mesh. The drape then provides the measured seat for the hand-thrown bowl, and three apples are nested inside the bowl against its inner wall. Every surface, texture, light and camera is generated from code; the cloth drape is the only geometry produced by simulation rather than construction.

![Sunday Gingham](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 2.39 MB, 16 meshes, 56,304 triangles, 9 materials, 4 embedded JPEG maps, no lights, cameras, animations or skins |
| `scene.blend` | Editable Blender source: `DrapedTablecloth` (`Table`, `Cloth`, `Decor`), `Simulation` (hidden flat starting sheet) and `Studio` (sweep, six area lights, five cameras) |
| `renders/hero.png` | 1600 × 1000 Cycles hero still |
| `renders/top.png` · `renders/detail.png` · `renders/low.png` · `renders/cloth.png` | Orthographic plan, bowl-and-apple close-up, low three-quarter showing the corner drape and legs, cloth close-up |
| `model.json` · `thumbnail.webp` | Gallery metadata (order 15) with viewer overrides and 1600 × 1000 card image |
| `assets/textures/*.jpg` | Generated maps: gingham, oak, red apple skin, blush apple skin |
| `assets/simulation_report.json` | Bake provenance: settings, colliders, per-frame trace, settled frame, applied-mesh hash, bowl and apple placement |
| `scripts/make_textures.py` | Seeded numpy texture generator for the four JPEG maps |
| `scripts/build_tablecloth.py` | Procedural builder: table, flat cloth, Cloth bake and settle detection, applied drape, bowl, apples, studio, cameras, report |
| `scripts/check_scene.py` | Read-only audit: 48 measured checks including an independent re-bake |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `DrapedTablecloth` tree |

## The build

### Table (`DrapedTablecloth/Table`)

- **`Table_Top`** — lathed in 96 segments with a bullnose rim: the top surface is at z = 0.750 m, the underside at 0.714 m, and the widest ring is 800.0 mm in diameter (400 mm at every one of 72 angular sectors). UVs are planar on the faces and periodic around the rim so the oak grain runs across the top and wraps the edge without a seam.
- **`Table_Apron`** — a closed 96-segment drum 640–714 mm above the floor, radius 310–335 mm, with a quarter-round outer bottom edge and a chamfered top lip.
- **`Table_Leg_A…D`** — four chamfered square legs in the four diagonal quadrants. Each is lofted over 11 rings from a 33.0 mm foot at z = 0 to a 56.0 mm head at z = 0.714 m, splaying from a 353.6 mm centre radius at the top to 413.0 mm at the floor so the feet stand just outside the tabletop silhouette.
- **Material** — all six parts share `Wood_Oak` (seed-generated `wood_oak.jpg`, 1024 × 1024, roughness 0.36, light clearcoat). The table top surface is 750.0 mm above the floor and the lowest leg vertices sit at 0.0 mm.

### Cloth as a simulation (`DrapedTablecloth/Cloth`, `Simulation`)

- **Flat start** — `Cloth_StartFlat` (in the hidden, never-exported `Simulation` collection) is the 100 × 100 quad sheet (10,201 vertices, 10,000 quads) before gravity: 1.400 m square, area 1.9600 m², all vertices at z = 0.790 m — 40.0 mm above the tabletop. It is yawed 4° and offset by (6, −5) mm so the drape is not four-fold symmetric. UVs span 0..1 across the sheet, mapping the generated gingham (28 checks of 5 cm) one-to-one.
- **Colliders** — `Table_Top`, `Table_Apron` and the four legs each carry an active Collision modifier (outer thickness 1.5 mm, cloth friction 14) and the `sim_collider` tag. After the bake these modifiers stay in `scene.blend` as provenance; the exporter ignores them.
- **Cloth settings** — `Cloth_Draped` starts from a copy of the flat mesh and a Blender Cloth modifier: quality 10, mass 0.35, air damping 10.0, time scale 0.6 (a slight slow-motion drop for solver stability; the static equilibrium is unchanged), tension/compression 30, shear 14, bending 0.5, tension/compression/shear damping 6, bending damping 1.5 (angular model), cloth thickness (`distance_min`) 2 mm, friction 8, collision quality 3, self-collision on with 4 mm self distance and friction 6.
- **Bake** — headless `bpy.ops.ptcache.bake_all(bake=True)` over frames 1–200 at 24 fps (200 frames in memory, about 46 s on this machine). Every frame is evaluated afterwards to record the per-frame vertex steps in `assets/simulation_report.json`.
- **Settled frame** — the earliest frame from which the whole remaining bake satisfies **max vertex step ≤ 1.0 mm/frame (24 mm/s)** and **whole-sheet RMS vertex step ≤ 0.06 mm/frame (1.44 mm/s)**, with at least 24 frames of tail. For this bake that is **frame 170**: the remaining 31 frames peak at 0.943 mm/frame and 0.0597 mm/frame RMS, and the drape drifts only 7.4 mm in total after settling. Motion has decayed from a peak of 13.2 mm/frame RMS during the fall to 0.04 mm/frame RMS at frame 200.
- **Apply** — at frame 170 the evaluated cloth mesh is converted with `meshes.new_from_object`, replaces `Cloth_Draped.data`, and the modifier stack is cleared. The applied mesh keeps 10,201 vertices / 10,000 quads / 20,000 triangles and its UV layer, and matches the frame-170 simulated vertices with 0.000 mm delta (SHA-256 recorded in the report and as custom properties on the object and scene).

### Bowl and apples (`DrapedTablecloth/Decor`)

- **`Bowl_Ceramic`** — a lathed stoneware bowl (72 segments, 12,960 triangles): 213.2 mm outer diameter, 85.0 mm tall, recessed underside with a 38.2–47.2 mm foot ring, outer wall in glossy petrol-teal glaze, rounded rim, and a spherical cream-glazed interior (100.75 mm curvature radius, apex 17 mm above the foot plane). The bowl is placed at (−38, +32) mm in plan. Its base height is set from the **measured** drape: the highest applied cloth vertex under the 112 mm footprint is at z = 0.75315 m, and the foot plane sits at z = 0.75355 m — a 0.40 mm contact gap, so the bowl rests on the cloth without clipping.
- **`Apple_1…3`** — lobed apples lathed from a spline profile and skinned with the generated `apple_red.jpg` and `apple_blush.jpg` maps: `Apple_1` and `Apple_3` are deep red with a golden blush, `Apple_2` is yellow-green with a red blush. Radii are 39.8 / 38.6 / 40.6 mm. Each apple was lowered onto the inner ceramic wall and then lifted until its closest vertex clears the glazed surface by 0.60 mm, so all three sit in tangent contact with the bowl while staying at least 1.54 mm apart from each other. `Apple_1` and `Apple_3` carry a folded leaf; all three have a curved stem.
- **Materials** — `Ceramic_Glaze_Teal`, `Ceramic_Glaze_Cream`, `Ceramic_Foot_Clay`, `Apple_Red`, `Apple_Blush`, `Apple_Stem` and `Apple_Leaf` (double-sided, like the cloth).

### Textures (`scripts/make_textures.py`)

Seeded numpy fields written as JPEG through Blender's image API: `cloth_gingham.jpg` (1024², gingham bands, plain-weave shading, cotton slub, folded hem and dashed lock-stitch), `wood_oak.jpg` (1024², seam-free oak grain along U with cathedral rings and pores), `apple_red.jpg` and `apple_blush.jpg` (512², cloudy skin, wrapped blush, cavities and lenticels). The same maps drive Cycles and the web GLB.

### Studio and cameras (`Studio`, never exported)

Warm greige cyclorama sweep, low warm world fill and six area lights (key softbox, cool fill, warm and cool rims, top softbox, backdrop wash), rendered with Cycles at 128 samples, 1600 × 1000, AgX Punchy. `Cam_Hero` (55 mm, 28° azimuth, 24° elevation), `Cam_Top` (orthographic plan), `Cam_Detail` (70 mm bowl close-up), `Cam_Low` (55 mm, −38° azimuth, 7° elevation) and `Cam_Cloth` (58 mm drape close-up).

### Web export (`scripts/export_glb.py`)

Exports only the 16 meshes in `DrapedTablecloth` with applied transforms and no studio or simulation objects. Model Room uses `heroDirection [0.43, 0.41, 0.81]`, exposure 1.0, environment intensity 0.9 and bloom 0. The GLB carries `KHR_materials_clearcoat` (glazes, apples, wood), `KHR_materials_specular` and `KHR_materials_ior`; the cloth and leaves are double-sided. The cloth deliberately omits `KHR_materials_sheen`: Blender writes a white sheen colour that washed the gingham out under the viewer's studio light, so the cloth uses plain matte metallic-roughness (roughness 0.92, specular level 0.30).

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes **48/48** checks. Highlights, all measured from the saved scene:

- **Table** — tabletop 800.00 mm diameter (72-sector silhouette 400.00–400.00 mm radius), top at 750.00 mm, 36.00 mm thick, assembled table z = 0.00–750.00 mm; four legs each 56.0 → 33.0 mm over 11 strictly widening rings, each standing at z = 0 in a distinct diagonal quadrant and splaying 353.6 → 413.0 mm centre radius; all six parts share `Wood_Oak`.
- **Flat start** — 140.00 cm square (diagonal 1.9799 m, area 1.9600 m²), z = 0.79000–0.79000 m, 40.00 mm above the tabletop, 100 × 100 quads, 20,000 triangles.
- **Simulation** — all six table meshes carry active Collision modifiers (1.5 mm outer thickness, friction 14) and are listed as the cloth's colliders; 200 baked frames at 24 fps; settled frame 170 matches the recorded stability rule; tail (frames 170–200) max step 0.943 mm/frame, RMS ≤ 0.0597 mm/frame, final RMS 0.0399 mm/frame; applied mesh hash matches the report.
- **Independent re-bake** — `check_scene.py` rebuilds a Cloth modifier on `Cloth_StartFlat` from the recorded settings, bakes frames 1–170 in memory against the table's Collision modifiers, and reproduces `Cloth_Draped` with a **maximum vertex difference of 0.0000 mm**.
- **Drape** — lowest hem 143.1 mm above the floor (647 mm drop from the flat start), 7,135 vertices hanging below the 714 mm underside, corner lows 157 / 143 / 156 / 163 mm versus side-midpoint lows 442 / 441 / 458 / 461 mm; cloth rests 3.13 mm (std 0.007 mm) above the tabletop; 30,201 cloth vertex and triangle-centroid samples tested against every table solid by ray parity: **0 inside**, nearest cloth-to-table clearance 3.11 mm.
- **Bowl on cloth** — foot plane z = 753.55 mm against measured cloth top z = 753.15 mm under the footprint: **0.40 mm gap, no clipping**; foot ring radius 38.2–47.2 mm; bowl reaches 156.3 mm from the table axis, well inside the 382 mm flat-top radius; diameter 213.2 mm, height 85.0 mm.
- **Three apples** — bowl-wall clearance 0.60 mm each; lowest apple points 45.7–54.0 mm above the foot plane against the 81.5 mm rim, so all sit down inside the bowl; apple-to-apple separations 4.60 / 1.54 / 4.56 mm; 3 stems and 2 leaves present; lowest apple vertex z = 799.2 mm, far above the cloth.

`scripts/export_glb.py` confirms the GLB: 16 nodes and meshes, 18 primitives, 56,304 triangles (Decor 28,896, Cloth 20,000, Table 7,408), 28,419 vertices, 9 materials, 4 embedded JPEG images (apple_red 43 KB, apple_blush 51 KB, cloth_gingham 244 KB, wood_oak 169 KB), 2,389,540 bytes, no animations, cameras or skins. The gallery card (14 cards, Sunday Gingham last at order 15), hero framing, Front / Side / Top presets, Spin and Reset were verified in Model Room with Ardia on preview port 4182: the card thumbnail loads at 1600 × 1000, the model page reaches `aria-busy="false"` with the loader dismissed, and the console shows no errors (only the viewer's existing `THREE.Clock` deprecation warning).

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the four texture maps into assets/textures/
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend: table, flat cloth, Cloth bake (200 frames), settled apply, bowl, apples, studio
"$BLENDER" -b --factory-startup --python scripts/build_tablecloth.py

# 3. Audit the scene, including an independent re-bake of the settled frame (about 40 s)
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 4. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Top,Cam_Detail,Cam_Low,Cam_Cloth 1.0 128

# 5. Export model.glb from the DrapedTablecloth tree and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

The bake is deterministic: rebuilding from the same textures reproduces the same settled frame (170), the same draped geometry hash and the same bowl and apple positions.

## Layout

```text
draped-tablecloth/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/
│   ├── simulation_report.json
│   └── textures/{cloth_gingham, wood_oak, apple_red, apple_blush}.jpg
├── renders/{hero, top, detail, low, cloth}.png
└── scripts/
    ├── make_textures.py
    ├── build_tablecloth.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#ada69e` at intensity `0.503`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
