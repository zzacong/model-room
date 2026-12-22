# The Home End

A 120° slice of a floodlit football ground, built procedurally in Blender 5.3. Twelve stepped concrete tiers curve around the centre circle at 0.8 m radial and 0.4 m vertical pitch, from an inner seat radius of 20.0 m out to 28.8 m, carrying **480 seats** — 12 tiers × 40 seats — all of them collection instances of **one** 510-triangle stadium seat stored in the unlinked `Seat_Source` collection. Every instance faces the arc centre and carries object-level section properties plus an object colour in cobalt, signal orange or teal; the seat has only **one** material, `Seat_Plastic`, whose Base Color is driven by `Object Info → Color` from the instancer, so no per-seat materials or copied meshes exist. The saved file holds **4 unique mesh datablocks** and **6 materials**, the evaluated grandstand renders **250,076 triangles** (studio lights and cameras add none), and `model.glb` is a single-digit **7.617 MB**.

![The Home End](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 7,617,324 bytes (7.617 MB), 12 nodes, 12 meshes, 14 primitives, 250,076 triangles, 266,662 vertices, 8 materials, no images, textures, animations, cameras or skins |
| `scene.blend` | Editable source: `Seat_Source` collection (unlinked instance source), `Grandstand_Seats` (480 collection-instance empties), `Grandstand_Structure` (`Concrete_Tiers`, `Apron_Pitch`, `Apron_Plinth`), `Studio` (world, 4 lights, 5 cameras) |
| `renders/hero.png` | 1600 × 1000 Cycles hero still — elevated three-quarter view of the bowl, three colour blocks, clay track, pitch markings and graphite plinth |
| `renders/top.png` | 1600 × 1000 orthographic plan, rotated so the 120° sweep runs across the frame: the three colour blocks, 12 tiers and clipped centre-circle arc |
| `renders/seat.png` | 1600 × 1000 in-situ close-up of instance `Seat_T01_S20` (orange, centre section) showing the bucket shell, pedestal, saddle, foot plate and four hex bolts |
| `renders/low.png` | 1600 × 1000 symmetric low view from the apex side showing the whole sweep in three colour blocks |
| `renders/rise.png` | 1600 × 1000 low wide angle from the turf: rows climb from left to right, shell and pedestal silhouettes against the pitch |
| `model.json` · `thumbnail.webp` | Gallery manifest (`The Home End`, `wide`, accent `#F26A1B`, description 289 chars, viewer overrides) and 1600 × 1000 WebP card (144,130 bytes) made from `renders/hero.png` |
| `assets/report.json` | Audit written by `check_scene.py`: every measured figure, per-tier and per-section tables, GLB read-back and all 128 checks |
| `assets/glb_report.json` | GLB census written by `export_glb.py`: chunk records, per-primitive triangles/vertices, materials and bounds |
| `scripts/stadium_common.py` | Shared layout maths, names, palette, camera settings and render map |
| `scripts/build_stadium_seating.py` | Deterministic builder from factory startup: seat mesh, materials, concrete, apron, plinth, 480 instances, studio, cameras; saves `scene.blend` |
| `scripts/render_views.py` | Headless Cycles renderer for the five studio cameras (Metal GPU via `use_cycles_gpu()`, CPU fallback) |
| `scripts/export_glb.py` | Headless in-memory GLB translation (realised seat chunks + PBR twins), read-back validator and `assets/glb_report.json` writer |
| `scripts/check_scene.py` | Read-only audit of the saved scene, GLB, manifest and renders; prints PASS/FAIL per figure, writes `assets/report.json`, exits non-zero on any failure |

## Report

All figures measured from the saved `scene.blend` (plus `model.glb`, `model.json` and the renders) by `scripts/check_scene.py`; the same values are in `assets/report.json` under `report`. Tolerances are float32 storage precision of Blender object transforms.

| Requested figure | Measured | Status |
| --- | --- | --- |
| Total instance count (target 480) | **480** collection-instance empties in `Grandstand_Seats`, one per seat; depsgraph renders exactly 480 `Seat_Source` instances, not 481 | PASS |
| Unique mesh datablocks in the file | **4** — `Seat_Source`, `Concrete_Tiers`, `Apron_Pitch`, `Apron_Plinth`; **1** of them is the seat mesh, used by exactly one object, with no duplicate or orphan copies | PASS |
| World position of first seat `Seat_T01_S01` | **(10.000000, −17.320509, 0.400000) m** measured (ideal (10, −10√3, 0.4) = (10.000000, −17.320508, 0.400000)); R = 20.000 m, θ = −60.000° | PASS |
| World position of last seat `Seat_T12_S40` | **(14.400000, 24.941532, 4.800000) m** measured (ideal (14.4, 14.4√3, 4.8) = (14.400000, 24.941533, 4.800000)); R = 28.800 m, θ = +60.000° | PASS |
| Total rendered triangle count (evaluated depsgraph, incl. all instances) | **250,076** = seats 480 × 510 = **244,800** + `Concrete_Tiers` 4,014 + `Apron_Pitch` 728 + `Apron_Plinth` 534; studio geometry 0 → grandstand total = total incl. studio = 250,076 | PASS |
| Seat size ≤ 0.5 × 0.55 × 0.85 m | **0.472 × 0.540 × 0.820 m** (X ±0.236, Y −0.250…+0.290, Z 0.000…0.820) | PASS |
| Seat triangle count ≤ 600 | **510** triangles (296 vertices, 245 polygons) | PASS |
| Single seat stored in collection `Seat_Source` | One mesh object `Seat_Source` (mesh datablock `Seat_Source`, one material slot `Seat_Plastic`) in unlinked collection `Seat_Source` | PASS |
| 12 tiers × 40 seats, 120° arc, inner radius 20 m | 12 tiers of 40; 40 seat centres per tier span **119.999998°…120.000003°** from −60.000001° to +60.000001°; tier 1 mean radius **20.000000 m** | PASS |
| Each tier steps back 0.8 m | Tier radii 20.000, 20.800, 21.600 … 28.800 m; 11 measured steps 0.799999794…0.800000226 m (max radial error 1.28 × 10⁻⁶ m) | PASS |
| Each tier rises 0.4 m | Tread heights 0.400, 0.800 … 4.800 m; 11 measured steps 0.399999857…0.400000095 m (max z error 1.9 × 10⁻⁷ m) | PASS |
| Every seat faces the arc centre | Local −Y forward vs direction to origin: **min dot product 0.999999911** (threshold 0.999999), yaw = θ − 90° within 6.7 × 10⁻⁶° | PASS |
| Seats sit on the concrete treads | All 480 seat origins on a concrete tread top (ray casts, max z error 3 × 10⁻⁸ m); every seat footprint inside its 0.8 m tread, ≥ 0.051 m from the front edge and ≥ 0.209 m from the rear edge | PASS |
| Three colour sections via object-level properties | A `Cobalt` #2B4FC4: 168 seats (14/tier); B `Signal` #F26A1B: 144 (12/tier); C `Teal` #0FA59B: 168 (14/tier); 480 total; 3 distinct object colours; all 480 instances carry `section`, `section_index`, `section_name`, `section_color`, `section_color_linear` and object colour | PASS |
| One seat material (not one per seat/section) | `Seat_Plastic` only: 1 material slot on the mesh, 1 user in the file, image-free; Base Color linked directly from `Object Info` **Color** | PASS |
| GLB single-digit MB, viewer-friendly | 7,617,324 bytes (7.617 MB); 12 nodes, 12 meshes, 14 primitives, 250,076 triangles, 8 materials, `POSITION` + `NORMAL` only, uint16 indices | PASS |
| Audit | **128 checks passed, 0 failed** (see Verification) | PASS |

### Tier layout (all 12 tiers, 0-based geometry described as tier 1…12)

Every tier carries 40 seats: 14 in section A (seats S01–S14), 12 in B (S15–S26), 14 in C (S27–S40). Seat centres at θᵢ = −60° + (i − 1) × 120/39°; tier 1 is innermost and lowest.

| Tier | Seat radius R (m) | Tread top z (m) | Seats | A / B / C | Seat-centre span | Row extents |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 20.0 | 0.4 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T01_S01` … `Seat_T01_S40` |
| 2 | 20.8 | 0.8 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T02_S01` … `Seat_T02_S40` |
| 3 | 21.6 | 1.2 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T03_S01` … `Seat_T03_S40` |
| 4 | 22.4 | 1.6 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T04_S01` … `Seat_T04_S40` |
| 5 | 23.2 | 2.0 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T05_S01` … `Seat_T05_S40` |
| 6 | 24.0 | 2.4 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T06_S01` … `Seat_T06_S40` |
| 7 | 24.8 | 2.8 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T07_S01` … `Seat_T07_S40` |
| 8 | 25.6 | 3.2 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T08_S01` … `Seat_T08_S40` |
| 9 | 26.4 | 3.6 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T09_S01` … `Seat_T09_S40` |
| 10 | 27.2 | 4.0 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T10_S01` … `Seat_T10_S40` |
| 11 | 28.0 | 4.4 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T11_S01` … `Seat_T11_S40` |
| 12 | 28.8 | 4.8 | 40 | 14 / 12 / 14 | −60.000° … +60.000° | `Seat_T12_S01` … `Seat_T12_S40` |

Angular pitch between adjacent seats is 120/39 = 3.076923°; the seat at θ = 0° does not exist (40 seats over 39 intervals with endpoints at ±60°). `Seat_T01_S20` (θ = −1.538462°, used for the close-up render) sits at (19.992791, −0.536960, 0.400000) m (exact).

### Colour sections

The three sections are contiguous seat ranges on every tier, so each row is split 14 | 12 | 14 into left / centre / right angular blocks.

| Section | Name | sRGB hex | Linear RGB (stores in `section_color_linear`, object `color` RGB, GLB `baseColorFactor`) | Seats per tier | Instances | Seat-centre angles |
| --- | --- | --- | --- | --- | --- | --- |
| A | Cobalt | `#2B4FC4` | 0.024158, 0.078187, 0.552011 | 14 (S01–S14) | 168 | −60.000° … −20.000° |
| B | Signal | `#F26A1B` | 0.887923, 0.144128, 0.010960 | 12 (S15–S26) | 144 | −16.923° … +16.923° |
| C | Teal | `#0FA59B` | 0.004777, 0.376262, 0.327778 | 14 (S27–S40) | 168 | +20.000° … +60.000° |
| | | | **Total** | **40** | **480** | |

In `scene.blend` each empty’s object colour is `(r, g, b, 1)` in linear RGB. In the GLB the same values appear as `baseColorFactor` on the three export-only seat materials `Seat_Plastic_A`, `Seat_Plastic_B`, `Seat_Plastic_C` (all alpha components are 1.0).

## The build

### Coordinate frame and layout conventions

Blender Z-up, 1 unit = 1 m, displayed metres. The arc centre is the world origin (the centre spot of the pitch wedge), the arc is symmetric about +X, +Y is the teal (C) side and −Y the cobalt (A) side. Pitch top is z = 0; tier 1 tread top is z = 0.4 m; tier 12 tread top is z = 4.8 m and its seat crown reaches z = 5.62 m. The bowl’s radial extent is r = 19.70 m (front wall) to 29.30 m (rear wall).

- **Tier formula (t = 1…12):** seat origin radius R_t = 20.0 + 0.8 (t − 1) m, tread top z_t = 0.4 + 0.4 (t − 1) m.
- **Seat i = 1…40 on tier t:** θᵢ = −60° + (i − 1) × 120/39°; world position (R_t cos θᵢ, R_t sin θᵢ, z_t); `rotation_euler = (0, 0, θᵢ − 90°)` (XYZ mode), unit scale. Tier t tread spans r ∈ [R_t − 0.30, R_t + 0.50] m, so the seat origin sits 0.30 m behind its tread’s front edge and 0.50 m in front of its rear edge.
- **Empty naming:** `Seat_T{tt}_S{ii}`, tier 1…12 then seat 1…40. Each empty has `instance_type = 'COLLECTION'`, `instance_collection = Seat_Source`, no parent, and is visible in render and viewport.
- **Object-level properties on every empty:** `section` (`"A"|"B"|"C"`), `section_index` (`0|1|2`), `section_name` (`"Cobalt"|"Signal"|"Teal"`), `section_color` (hex), `section_color_linear` (3 floats, linear RGB), plus placement metadata `tier`, `seat_in_tier`, `theta_deg`, `radius_m`, `tread_z_m`.

### `Seat_Source` — 510 triangles, one material

One mesh object `Seat_Source` (origin at the centre of the pedestal footprint on the tread, z = 0; **forward = local −Y**; +X is the sitter’s left). Bounding box: X ±0.236 m, Y −0.250…+0.290 m, Z 0…0.820 m → **0.472 × 0.540 × 0.820 m**.

| Part | Geometry | Triangles |
| --- | --- | --- |
| Backrest bucket shell | 9 × 6 closed grid shell: 0.385 m tall, reclined, centre pulled forward 20 mm at mid-height, sides wrapped forward up to 105 mm at the top, crowned shoulders lowered 34 mm, 40 mm thick | 212 |
| Seat pan bucket | 9 × 4 closed grid shell: 0.426 m long, dished centre, side bolsters rising 22–36 mm toward the front lip, rounded front corners, 34 mm thick at centre | 140 |
| Pedestal column | 8-sided tapered prism, z 0.030 → 0.392 m (open ends buried in foot and saddle) | 16 |
| Under-pan saddle | Tapered box bracket, z 0.376 → 0.442 m, top 0.39 × 0.27 m buried into the pan underside | 12 |
| Foot plate | 16-sided rounded plate 0.380 × 0.336 m, z 0 → 0.042 m, sits on z = 0 | 46 |
| Anchor bolts | 4 hex heads (Ø 0.032 m, flat-to-flat ≈ 27.7 mm), z 0.040 → 0.068 m, at (±0.135, −0.063) and (±0.135, +0.133) | 64 |
| Rear spine | Steel strap (0.064 × 0.022 m section) bent through three stations from the column rear up to the backrest rear shell, closed | 20 |
| **Total** | 296 vertices, 245 polygons | **510** |

Visible faces total 510 triangles; hidden faces that can never be seen (foot underside, column ends inside the saddle and foot, bolt undersides) are omitted, while the bucket shells, saddle, spine and bolt heads are closed. Shading is smooth with sharp edges from `mesh.set_sharp_from_angle(35°)`: the 8-sided column, hex bolts and bracket edges read crisp, the shells smooth. `mesh.validate()` on a throw-away copy reports no repairs; exposed faces of the open pedestal shells were checked to point outward. The mesh was reduced from an initial 588-triangle version to keep the GLB comfortably under 9 MB.

- **Material `Seat_Plastic` (the only material on the seat):** Principled BSDF, Base Color ⟵ `Object Info` → **Color**, roughness 0.36, coat weight 0.18, coat roughness 0.14, plus a fine noise bump (scale 95, strength 0.05, distance 1.5 mm). No image textures. The Principled viewport colour is orange as a preview only.
- **How the three colours reach the pixels in Cycles:** for a collection instance, `Object Info → Color` resolves to the instancer empty’s object colour (`Object.color`). Setting each empty’s `color` to its section’s linear RGB therefore paints the shared mesh with three colours while the source mesh keeps exactly one material slot and one material datablock. This is verified visually in `renders/hero.png`, `renders/top.png`, `renders/low.png` and `renders/rise.png`: 480 instances, three distinct colours, one material (`assets/report.json` records the link and the three object colours).

### Instances (`Grandstand_Seats`)

- 480 empties, one per seat, in `Grandstand_Seats` (only empties in that collection). All 480 have `instance_type = 'COLLECTION'` pointing at `bpy.data.collections['Seat_Source']`; 480 is also the count of every object in the file that instances `Seat_Source` (no other instancers).
- `Seat_Source` collection is **not linked** into the scene: the scene’s top-level children are only `Grandstand_Seats`, `Grandstand_Structure` and `Studio`. The source collection still lives in `bpy.data.collections` with its single object, reachable through the instances. Nothing renders a 481st seat at the origin: the evaluated depsgraph contains 480 seat instances whose parents are exactly the 480 named empties and whose matrices equal the empties’ world matrices.
- No copied seat meshes, no modifiers, no child objects.

### `Grandstand_Structure`

- **`Concrete_Tiers`** — one closed manifold mesh (2,009 vertices, 1,970 polygons, 3,977 edges, 0 non-manifold edges, 1 shell, **4,014 triangles**): a 41-vertex closed (r, z) profile swept through 48 angular steps (2.5° each) from −60° to +60° and capped at both ends. Profile: front wall at r = 19.70 m from z = 0 up to tier 1 with a 55 mm base chamfer and 24 mm nosing chamfer, 12 treads at z = 0.4…4.8 m, 11 risers with 24 mm × 24 mm nosings (tread fronts at r = 20.50, 21.30 … 28.50 m), rear wall at r = 29.30 m from z = 4.8 m down to a 55 mm base chamfer, closed bottom at z = 0. Material `Concrete_Formwork`: object-space noise cloud (scale 0.42 m) mapped to warm grey 0.105–0.305 linear, multiplied by a distorted damp-stain mask (scale 0.55 m), roughness 0.84, grain bump (scale 26, strength 0.22, distance 8 mm). Ray-cast audit: 180 tread rays, 55 riser rays, 5 front-wall and 10 rear-wall rays all land on the nominal faces.
- **`Apron_Pitch`** — one mesh with three material slots, **728 triangles** (446 vertices), spanning a 127° wedge (±63.5°): turf `Turf_Striped` (148 tris) r 0 → 18.20 m at z = 0, clay band `Track_Clay` (436 tris) r 18.20 → 19.70 m flush against the concrete front wall, plus the 5 cm slab skirt and base at z = −0.05 m sitting on the plinth. Turf shader: mown bands across Y (7.2 m period) between two deep greens × low-frequency wear noise, blade bump. Track shader: warm clay 0.265–0.430 linear with mottling and grain bump. Paint `Paint_White` (144 tris) lies at z = 0.006 m, all normals +Z and inside the wedge: centre-circle ring r 9.09–9.21 m clipped to ±63.5°, a 12-triangle centre-spot sector r = 0.15 m at the apex, and the halfway line along +X from the spot edge to r = 9.09 m and from r = 9.21 m to 18.20 m (0.12 m wide). The halfway-line end corners reach r = 18.2001 m, 0.1 mm onto the clay band edge.
- **`Apron_Plinth`** — one closed manifold mesh (269 vertices, 354 polygons, **534 triangles**), material `Plinth_Graphite`: a pie-slice base slab r 0 → 30.15 m, θ ±66°, z −0.65 → −0.05 m, with a 60 mm chamfered outer top edge and a fully matte dark blue-graphite finish (roughness 0.95, specular 0, no coat) so it reads as a clean stage base.

The pitch/track wedge (±63.5°) and plinth (±66°) are slightly wider than the concrete arc (±60°) so the bowl sits inside a clean bordered diorama wedge. All three structure objects are at identity transforms in world space.

### Studio (`Studio`, never exported; no geometry)

- World `World_StadiumDusk`: colour (0.016, 0.024, 0.050) × 0.55.
- Lights: `Sun_Key` (sun, 3.8 W/m², warm (1.0, 0.90, 0.78), beam (0.72, 0.12, −0.68), 2° angular diameter), `Sun_Rim` (sun, 1.5 W/m², cool (0.70, 0.82, 1.0), beam (−0.62, −0.20, −0.76)), `Area_Fill` (26 m square, 18,000 W, (0.70, 0.82, 1.0), at (−18, −42, 26) aimed at (16, 0, 2.5)), `Area_WarmKick` (18 m square, 7,500 W, (1.0, 0.72, 0.50), at (22, 34, 16) aimed at (18, 0, 2.4)).
- Cycles: 128 samples, adaptive threshold 0.02, OIDN denoise, AgX `Medium High Contrast`, max bounces 8; rendered on the Metal GPU with GPU denoise/compositor and CPU fallback via the local `use_cycles_gpu()` helper. The five 1600 × 1000 stills take about 13 s in total on the Apple M5 Pro.

| Camera | Output | Type / lens | Location → target (Blender, m) | Exposure | Notes |
| --- | --- | --- | --- | --- | --- |
| `Cam_Hero` | `hero.png` | 45 mm | (−31.0, −31.5, 35.0) → (16.5, −0.9, 2.5) | 0.00 | elevation 29.9°; glTF view direction (−0.728714, 0.498594, 0.469446) |
| `Cam_Top` | `top.png` | orthographic, 61.0 m | (15.075, 0, 80) looking −Z, rotated −90° about Z | +0.30 | 127° wedge runs across the 16:10 frame, apex at bottom, arc centre toward top |
| `Cam_Seat` | `seat.png` | 55 mm | 3.25 m in front of `Seat_T01_S20`, 0.78 m to one side, 0.86 m above its origin → seat centre at 0.43 m height | +0.10 | DOF focus on `Seat_T01_S20`, f/2.2 |
| `Cam_Low` | `low.png` | 20.5 mm | (−13.5, −2.5, 1.55) → (20.8, 0.5, 2.9) | 0.00 | symmetric low view of the full sweep |
| `Cam_Rise` | `rise.png` | 23 mm | (4.2, −8.2, 1.0) → (21.4, 8.8, 2.9) | 0.00 | low diagonal across the tiers from the turf |

### Web export (`scripts/export_glb.py`)

glTF cannot carry Blender collection instances or object-level custom properties, so the exporter translates **in memory only** (it never saves `scene.blend`):

1. Reads the 480 empties and realises copies of `Seat_Source` into **9 merged meshes**, three chunks per section (`Seats_A_1…3`, `Seats_B_1…3`, `Seats_C_1…3`; tiers 1–4, 5–8, 9–12): 56 instances per A/C chunk, 48 per B chunk. Each chunk carries one export-only material (`Seat_Plastic_A/B/C`, constant PBR base colour = section linear RGB, roughness 0.36), so the 480 seats stay 244,800 triangles. Merged meshes preserve the source polygons, smooth flags and sharp edges, and stay under 65,536 vertices per chunk so indices are uint16.
2. Exports `Concrete_Tiers`, `Apron_Pitch` and `Apron_Plinth` with constant-PBR twins (`Concrete_Formwork_GLB`, `Turf_Striped_GLB`, `Track_Clay_GLB`, `Paint_White_GLB`, `Plinth_Graphite_GLB`) because glTF cannot carry Blender’s procedural node graphs.
3. Does not export lights, cameras, world, empties or the `Studio` collection. Exports Y-up metres, `POSITION` + `NORMAL` only, no UVs, tangents, vertex colours, animations, skins or extensions.

The saved `scene.blend` is unchanged by this: it still has one seat material, 480 collection instances and no realised seat copies.

| GLB node | Material | Triangles | Vertices | Contents |
| --- | --- | --- | --- | --- |
| `Seats_A_1` / `_2` / `_3` | `Seat_Plastic_A` | 28,560 each | 30,464 each | 56 cobalt seats each (tiers 1–4, 5–8, 9–12) |
| `Seats_B_1` / `_2` / `_3` | `Seat_Plastic_B` | 24,480 each | 26,112 each | 48 signal-orange seats each |
| `Seats_C_1` / `_2` / `_3` | `Seat_Plastic_C` | 28,560 each | 30,464 each | 56 teal seats each |
| `Concrete_Tiers` | `Concrete_Formwork_GLB` | 4,014 | 4,100 | stepped bowl |
| `Apron_Pitch` | `Turf_Striped_GLB`, `Track_Clay_GLB`, `Paint_White_GLB` | 148 + 436 + 144 | 156 + 588 + 152 | turf, clay band, markings (3 primitives) |
| `Apron_Plinth` | `Plinth_Graphite_GLB` | 534 | 546 | base slab |
| **Total** | **8 materials** | **250,076** | **266,662** | 12 nodes, 12 meshes, 14 primitives |

GLB bounds (glTF Y-up): min (0.0, −0.65, −27.543396), max (30.15, 5.62, 27.543396) m; mapped back to Blender: (0, −27.543396, −0.65) … (30.15, 27.543396, 5.62) m.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only, evaluates the depsgraph, ray-casts the concrete, re-parses `model.glb` from disk, reads `model.json`, measures the renders and writes `assets/report.json`: **128 checks passed, 0 failed**, exit code 0. By group: Files & manifest 17, Collections & mesh datablocks 12, Seat_Source 20, Instances & layout 31, Concrete tiers & apron 23, Rendered geometry 9, GLB read-back 16.

- **Mesh datablocks:** `bpy.data.meshes` holds exactly `Apron_Pitch` (446 v, 728 tris), `Apron_Plinth` (269 v, 534 tris), `Concrete_Tiers` (2,009 v, 4,014 tris) and `Seat_Source` (296 v, 245 polys, 510 tris), each with 1 user; only one mesh matches the seat signature; 0 orphans. Total triangles stored in mesh datablocks = 5,786; the other 244,800 rendered triangles come from instancing.
- **Materials & data:** 6 materials, each 1 user; 0 images, 0 actions. `Seat_Plastic` has exactly one slot on `Seat_Source` and its Base Color link comes from the `Object Info` node.
- **Instance layout:** all 480 empties exist with the expected names, are `COLLECTION` instances of `Seat_Source`, have no parents, unit scale, pure Z rotation, `hide_render = False`, `hide_viewport = False`, and are all in the view layer. Per-tier seat counts are 40/40/40/40/40/40/40/40/40/40/40/40. Measured maxima: radial error 1.28 × 10⁻⁶ m, z error 1.9 × 10⁻⁷ m, θ error 2.3 × 10⁻⁶°, angular-pitch error 3.3 × 10⁻⁶°, yaw error 6.7 × 10⁻⁶°, facing min dot 0.999999911 (max 1.000000089). Tier-to-tier steps: radius 0.799999794…0.800000226 m, height 0.399999857…0.400000095 m.
- **Section properties:** all 480 empties pass the five custom-property and object-colour checks; counts A 168, B 144, C 168; per tier 14 / 12 / 14; three distinct colours; contiguous angular blocks.
- **Seat on tread:** 480 downward rays on the evaluated `Concrete_Tiers` all hit the tread top at the seat’s own z (max error 3 × 10⁻⁸ m). Edge seats S01/S40 at θ = ±60° lie on the end-cap boundary, so their probe is cast 0.006° inside the arc (same radius and tread height); 12 of them miss if cast exactly in the cap plane. Seat footprint corners (source bbox) stay inside the tread: minimum margins 0.051 m to the front edge and 0.209 m to the rear edge.
- **Concrete:** 12 tiers of tread rays (180/180), 11 risers (55/55), front wall 19.700 m (5/5), rear wall 29.300 m (10/10), riser-to-riser tread depth 0.800000–0.800001 m on 10 intervals, 0 non-manifold edges, 1 shell.
- **Apron:** `Apron_Pitch` 728 tris (turf 148, track 436, paint 144), all paint normals +Z with vertices at z = 0.006 m, paint contained in the wedge, ring radii 9.09/9.21 m present, top surfaces at z = 0, track band 18.200–19.700 m, wedge half-angle 63.5°; `Apron_Plinth` 534 tris, closed, r 0–30.15 m, ±66°, z −0.65…−0.05 m.
- **Depsgraph:** 480 seat instances (parented to the 480 distinct empties, matrices equal to the empties, material `Seat_Plastic`, 510 tris each) + 3 structure objects (4,014 + 728 + 534 tris). No geometry objects in `Studio` (4 lights, 5 cameras, 480 empties are the only non-mesh instances). Grandstand total = total rendered = **250,076**.
- **GLB read-back:** magic `glTF`, version 2, declared length 7,617,324 = file size; 12 nodes all without transforms; 12 meshes, 14 primitives, 250,076 triangles (seats 244,800, concrete 4,014, apron 728, plinth 534) matching the scene; 266,662 vertices; attributes `POSITION` + `NORMAL`, index component type 5123; 5,464 sampled normals all unit length; 8 materials with no textures/extensions; seat `baseColorFactor`s equal the section linear RGB values; 0 images/textures/animations/cameras/skins; bounds match the scene; `assets/glb_report.json` agrees with the fresh read-back.
- **Renders & manifest:** all five PNGs are 1600 × 1000; `thumbnail.webp` is 1600 × 1000 (144,130 bytes); `model.json` description is 289 characters; viewer keys are only `defaultView`, `exposure`, `bloom`, `environmentIntensity`, `heroDirection`; `heroDirection` (−0.7287, 0.4986, 0.4694) is unit length and matches `Cam_Hero`’s glTF direction with dot 1.000000.

Caveats, stated plainly:

- Object transforms are stored in float32, so measured radii, heights, angles and the first/last seat positions differ from the exact trigonometric values by at most 1.28 × 10⁻⁶ m / 2.3 × 10⁻⁶° (e.g. first seat y measured −17.320509 vs ideal −17.320508). The layout is exact in the builder; audit tolerances match this precision.
- `Seat_Source` is a render/export-ready shell, not a fully closed solid: hidden undersides of the foot plate, column ends and bolt heads are open (checked to be hidden and outward-facing elsewhere). Including them would cost 40+ more triangles and GLB bytes for no visible gain.
- The GLB is a translation of the saved scene, not a byte-for-byte copy: collection instances become 9 realised chunks and the procedural shaders become 8 constant-PBR materials. The teal, cobalt and orange seats in the GLB are three materials only because glTF has no per-instance object colour; in `scene.blend` the seat has exactly one material.
- Pitch markings are clipped to the 127° diorama wedge: the centre circle is an arc, the centre spot is a 127° fan at the apex, and the halfway line runs from the spot edge to the clay band (its corner reaches r = 18.2001 m). The plinth uses a matte finish to avoid grazing reflections of the seats on the strip behind the rear wall.
Model Room verified on the fresh production build on port 4173 with Ardia (session `batch5-stadium`): the `The Home End` wide card appears in row 4 beside `The Breach`, its 1600 × 1000 thumbnail loads (`complete`, `naturalWidth = 1600`), and `/models/stadium-seating` reaches `main.viewer-page[aria-busy="false"]` in about 0.54 s with the three colour sections, concrete tiers and pitch rendered cleanly, the placard clear of the diorama, and a working Top view. The coordinator re-ran `check_scene.py` against the saved scene: 128/128 checks passed, 0 failed.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives elsewhere. All scripts resolve paths relative to themselves and can be called from any working directory.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend from factory startup (seat, materials, concrete, apron, 480 instances, studio, cameras)
"$BLENDER" -b --factory-startup --python scripts/build_stadium_seating.py

# 2. Render the five 1600x1000 stills into renders/ (optional: views, scale, samples, out_dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- hero,top,seat,low,rise 1.0 128

# 3. Export model.glb (in-memory translation, read-back plus assets/glb_report.json), refresh the card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 4. Audit everything read-only (writes assets/report.json, exits 0 only if all 128 checks pass)
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

## Layout

```text
stadium-seating/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── assets/
│   ├── report.json
│   └── glb_report.json
├── renders/
│   ├── hero.png
│   ├── top.png
│   ├── seat.png
│   ├── low.png
│   └── rise.png
└── scripts/
    ├── stadium_common.py
    ├── build_stadium_seating.py
    ├── render_views.py
    ├── export_glb.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#222b3f` at intensity `1.728`.
- Lights: 2 directional, 2 soft spot and 0 point lights; 3 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
