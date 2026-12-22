# Serpentine

Forty dominoes run along a sweeping S-curve on a deep teal lacquered board, built procedurally in Blender 5.3. A single vermilion double-six starter and thirty-nine ivory tiles — raised black or brass pips, brass spinner bars, rounded 1.6 mm edges — stand on a passive 5 m × 3 m collision surface with a brass-inlaid path. The first tile is tilted 25 degrees toward the second about its own bottom edge, then released to a baked rigid-body simulation: gravity tips it, it strikes the second tile, and the solver carries the chain around the crest and trough of the S until every domino has fallen. Nothing is keyframed and no object is animated by hand — the baked Rigid Body World is the only source of motion. The 240-frame bake is also keyed into a looping web clip, so Model Room replays the whole cascade from the tilted starter.

![Serpentine](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.89 MB (1,979,260 bytes), 43 nodes, 43 meshes, 122 primitives, 74,676 triangles, 7 materials, no images, no lights or cameras, one animation clip `DominoCascade_240f` (80 channels × 240 keys, 9.958 s) |
| `scene.blend` | Editable Blender source: `DominoCascade` (40 rigid-body dominoes, passive `Board_Collision`, `Board_Plinth`, `Board_Inlay`), `RigidBodyWorld` (baked point cache, frames 1–240), `Studio` (cyclorama, 7 lights, 5 cameras) |
| `renders/hero.png` | 1600 × 1000 Cycles hero still, frame 50 — the toppling wave crossing the lower bend |
| `renders/final.png` | Same camera at frame 240 — all 40 dominoes at rest along the S |
| `renders/top.png` | Orthographic plan at frame 1 — the 0.14 m-spaced S layout, vermilion starter tilted at the left roundel |
| `renders/trigger.png` | Low close-up at frame 1 — the 25° starter leaning toward the upright ivory row |
| `renders/crest.png` | Close-up at frame 45 — the wave rounding the crest at x = −1 m |
| `model.json` · `thumbnail.webp` | Gallery manifest (`Serpentine`, `wide`, accent `#D6402E`, viewer overrides) and 1600 × 1000 card image from `renders/hero.png` (≈ 41 KB) |
| `assets/simulation_report.json` | Bake provenance: settings, path, trigger, per-domino data and final tilts, results (23.6 KB) |
| `assets/glb_report.json` | GLB census written by the exporter: bytes, nodes, meshes, triangles, clip channels, bounds (1.9 KB) |
| `scripts/build_domino_cascade.py` | Procedural builder: dominoes, board and inlay, rigid bodies, bake, report, studio, cameras |
| `scripts/check_scene.py` | Read-only audit: 96 checks, including an in-memory re-bake and a GLB readback |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras (Metal GPU via `use_cycles_gpu()`) |
| `scripts/export_glb.py` | Samples the baked cache, keys the 40 dominoes in memory, exports `model.glb` and reads it back |

## The simulation

### Rigid-body configuration (measured from `scene.blend`)

| Item | Value |
| --- | --- |
| Dominoes | 40 (`Domino_01` … `Domino_40`), ACTIVE rigid bodies, `BOX` collision, margin 1 mm enabled, kinematic off, deactivation off |
| Dimensions | **0.040 m × 0.120 m × 0.240 m** (thickness X × width Y × height Z), centred on each origin; mesh bounds deviate by ≤ 3 µm |
| Mass | **0.15 kg** each |
| Friction / restitution | **0.5 / 0.1** on every domino and on the board |
| Damping | linear 0.02, angular 0.05 (small numerical settling only) |
| Spacing | **0.140 m** centre-to-centre along the path (arc length), 39 intervals, total 5.460 m |
| Surface | `Board_Collision`, PASSIVE `BOX` body, **5.000 m × 3.000 m × 0.060 m**, world bounds x ±2.5000, y ±1.5000, z −0.0600 … 0.0000; top face flat at **z = 0.000000 m** |
| Rigid Body World | time scale 1.0, 20 substeps/frame, 20 solver iterations, split impulse off, gravity (0, 0, −9.81) m/s² |
| Bake | point cache frames **1–240**, step 1, 24 fps — 240 frames in memory (295 KiB), stored in the `.blend` |
| Keys in `scene.blend` | none: 0 actions, all 41 rigid bodies are solver-driven |

`Board_Collision` is a 10 mm-bevelled slab whose mesh is centred on its origin (Blender's `BOX` shape takes its half-extents from the AABB around the object origin, so the object sits at z = −0.030 m and its world top lands at z = 0). `Board_Inlay` (brass frame, centreline and roundels) is raised at most 0.25 mm above the lacquer and `Board_Plinth` sits below the slab; neither has a rigid body.

### The S-path

The centreline is one full sine period in plan, `y = −A sin(2πx / P)` with `A = 0.88 m`, `P = 4.0 m`, solved so the stretch between the first and last slot is exactly 5.46 m. The 40 slots are sampled at arc length 0, 0.14, …, 5.46 m; each domino is yawed so its thin axis is the path tangent and its long axis is vertical.

| Measure | Value |
| --- | --- |
| Slot range | x from −1.9869 m to +1.9869 m; |y| ≤ 0.8777 m; endpoints (−1.9869, +0.0181) and (+1.9869, −0.0181) m |
| Arc spacing / chords | 0.140000 m on the curve; straight chords 0.139475–0.140000 m |
| Tangent | +54.11° (start) → 0° at the crest (x = −1.0, y = +0.88) → −54.06° at the inflection (x = 0) → 0° at the trough (x = +1.0, y = −0.88) → +54.11° (end) |
| Curvature | one sign change (a true ogee S), tightest radius 0.461 m at crest and trough; adjacent domino yaw steps at most 17.1° |
| Fit | max |y(measured) − curve(x)| = 0.08 µm; every domino's thin axis matches its slot tangent to 0.0000° |

### Trigger and release — how the first domino starts

At frame 1 (`scene.frame_set(1)`), **only `Domino_01`** — the vermilion double-six — is tilted **25.000° from vertical towards `Domino_02`**, by a pure pitch about its own width axis. Its origin stays over slot 1 and is raised to z = 0.12 cos 25° + 0.02 sin 25° = **0.117209 m**, so the leading bottom edge of its rigid `BOX` body rests exactly on the board at z = 0 and spans the full 0.120 m width, instead of starting 49 mm inside the surface. Its lean direction is the slot tangent; because the path curves, that tangent is 0.112° off the straight chord to `Domino_02`'s centre. The other 39 dominoes stand upright at z = 0.120000 m (bottom on the board, top at 0.240000 m). At frame 1 the nearest surface of `Domino_01` is 54.7 mm from `Domino_02` — no domino touches another and nothing interpenetrates.

`Domino_01` is an ordinary 0.15 kg ACTIVE rigid body with no keyframes, constraints or impulses. Its centre of mass is 32.6 mm ahead of the contact edge, so gravity tips it forward from frame 1; it rotates 14.5° more and its leading top edge (still at the collision box corner) meets `Domino_02` during frame 5, at about 0.18 m height. From there every contact and every motion comes from Blender's Bullet rigid-body solver.

> Note on "keying" the starter: Blender treats any animated rigid body as kinematic (infinite mass, driven by F-curves, immune to collisions), so a rotation F-curve on `Domino_01` would have pushed the rest of the chain as a ghost rather than toppling under gravity. The starter's 25° pose is therefore set as the frame-1 start pose of a dynamic body and the baked Rigid Body World is the release; when a fresh re-bake is run from the saved scene the identical cascade results. The visible rounded mesh corner sits 0.786 mm above the board at frame 1 because the decorative bevel lies inside the exact 0.04 × 0.12 × 0.24 m collision box.

### Cascade timeline (24 fps)

| Frames | Time | What happens (measured) |
| --- | --- | --- |
| 1 | 0.00 s | Start pose: `Domino_01` at 25.000°, 39 upright; all adjacent surfaces clear by ≥ 54.7 mm |
| 2 | 0.04 s | `Domino_01` begins to tip under gravity (25.908°) |
| 5 | 0.17 s | `Domino_01` at 40.9° strikes `Domino_02`; `Domino_02` starts moving |
| 8 | 0.29 s | `Domino_01` passes 60° |
| 15 | 0.58 s | `Domino_02` passes 60° |
| 42–47 | 1.7–1.9 s | The wave rounds the crest: `Domino_10`, `11`, `12` pass 60° at frames 42, 44, 47 |
| 50 | 2.04 s | Hero frame: 22 of 40 dominoes are past 60°; the wave is crossing the centre of the board |
| 61–77 | 2.5–3.2 s | `Domino_29` to `Domino_40` fall down the trough and up the far bend |
| 77 | 3.17 s | **Cascade complete**: the last dominoes (`Domino_39`, `Domino_40`) pass 60°; all 40 are past 60° |
| 116 | 4.79 s | Last frame on which any domino origin moves more than 0.5 mm in a frame |
| 240 | 9.96 s | Final frame: 5 dominoes lie flat (90.0°), 35 rest on the next tile at 72.76–77.24°; residual creep ≤ 0.187 mm/frame |

## Report

Measured from the saved `scene.blend` cache and `model.glb`, final frame **240**:

| Requested figure | Measured | Status |
| --- | --- | --- |
| 40 dominoes along an S-shaped path | 40 objects on the ogee S, 5.46 m arc, 1 curvature sign change | ✅ |
| Domino size 0.04 m × 0.12 m × 0.24 m | 0.0400 × 0.1200 × 0.2400 m on all 40 (BOX collision + mesh AABB, ≤ 3 µm deviation) | ✅ |
| Mass 0.15 kg | 0.150000 kg on all 40 | ✅ |
| Spacing 0.14 m centre-to-centre along the path | 0.140000 m arc spacing on all 39 intervals | ✅ |
| Box collision shapes | `BOX` on all 40 dominoes and the board | ✅ |
| Friction 0.5 / restitution 0.1 | 0.5 / 0.1 on all 40 dominoes and the board | ✅ |
| Flat passive collision surface 5 m × 3 m | `Board_Collision` PASSIVE, 5.000 × 3.000 × 0.060 m, top z = 0.000000 m | ✅ |
| Only the first domino tilted 25° toward the second at the start | `Domino_01` 25.00000° toward `Domino_02`; the other 39 are 0.00° upright | ✅ |
| All later motion driven by physics | 0 animation keys in the scene; dynamic bodies only; fresh re-bake reproduces the result exactly | ✅ |
| Baked frames 1–240 at 24 fps | 240 frames, 24 fps, step 1, cache 1–240 baked | ✅ |
| **Dominoes tilted > 60° at the final frame (target ≥ 38)** | **40 of 40** — every domino; final tilts 72.76° … 90.00°; cascade complete at frame 77 (3.17 s) | ✅ target exceeded |

`Domino_01` moves first at frame 2, `Domino_02` is struck at frame 5, and the crossing of 60° steps forward in order from frame 8 to frame 77. At frame 240 five dominoes lie flat at 90.0° (`01`, `09`, `29`, `30`, `40`) and the other 35 lean on the tile ahead of them between 72.76° and 77.24°.

### Per-domino results at frame 240

| # | Pips | Crossed 60° at frame | Final tilt | # | Pips | Crossed 60° at frame | Final tilt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01 | 6-6 | 8 | 90.00° | 21 | 4-6 | 47 | 73.36° |
| 02 | 5-6 | 15 | 74.62° | 22 | 2-4 | 49 | 73.36° |
| 03 | 1-1 | 17 | 73.67° | 23 | 1-5 | 51 | 72.90° |
| 04 | 2-6 | 20 | 72.76° | 24 | 3-4 | 52 | 72.89° |
| 05 | 3-4 | 21 | 72.76° | 25 | 3-6 | 55 | 72.94° |
| 06 | 4-4 | 23 | 72.76° | 26 | 5-5 | 56 | 72.85° |
| 07 | 0-5 | 24 | 72.90° | 27 | 2-5 | 58 | 73.21° |
| 08 | 6-6 | 26 | 75.32° | 28 | 3-6 | 59 | 75.89° |
| 09 | 1-3 | 27 | 90.00° | 29 | 3-5 | 61 | 90.00° |
| 10 | 3-3 | 29 | 76.20° | 30 | 2-6 | 62 | 90.00° |
| 11 | 1-5 | 30 | 73.76° | 31 | 0-6 | 63 | 76.42° |
| 12 | 4-5 | 32 | 73.30° | 32 | 2-5 | 65 | 74.14° |
| 13 | 0-6 | 34 | 73.29° | 33 | 2-3 | 68 | 73.29° |
| 14 | 0-1 | 35 | 73.19° | 34 | 1-2 | 69 | 73.28° |
| 15 | 1-4 | 37 | 73.15° | 35 | 2-4 | 71 | 73.28° |
| 16 | 0-2 | 39 | 73.13° | 36 | 2-3 | 72 | 73.25° |
| 17 | 3-5 | 40 | 73.47° | 37 | 4-6 | 74 | 74.12° |
| 18 | 1-6 | 42 | 73.50° | 38 | 1-6 | 76 | 74.46° |
| 19 | 0-0 | 44 | 73.68° | 39 | 1-4 | 77 | 77.24° |
| 20 | 2-2 | 45 | 73.69° | 40 | 0-4 | 77 | 90.00° |

Full-precision tilts, origins and final axes for every domino are in `assets/simulation_report.json`.

## The build

### Dominoes (`DominoCascade/Domino_01…40`)

- **Body** — a beveled box 0.0388 × 0.120 × 0.240 m with a 1.6 mm, 3-segment bevel on every edge (smooth-shaded with a 38° sharp-edge threshold). The outer 0.6 mm on each broad face is reserved for raised relief, so the bounding box is exactly 0.040 × 0.120 × 0.240 m.
- **Pips** — 16-segment lathe studs (Ø 10.4 mm base, Ø 8.6 mm top, 0.6 mm high) on both broad faces in classic 0–6 layouts on a half-grid 0.0525 m from centre with 23.5 mm pitch. 522 studs across the set; `Domino_01` has brass pips, the ivory tiles have black pips. Pip pairs are the 28-tile double-six set plus 12 extra pairs, shuffled with seed 20261221 behind the vermilion double-six starter; `Domino_19` is the double-blank.
- **Brass spinner bar** — a 0.112 m × 3.6 mm × 0.4 mm beveled strip with a centre stud, dividing the two halves on each broad face.
- **Mesh** — one mesh per domino (40 meshes): 71,544 triangles and 37,216 vertices in total, per-domino 588–2,796 triangles depending on pip count. Every shell is closed and outward-facing (signed volumes 1,116.8–1,117.9 cm³) and passes `mesh.validate()`. The exact un-bevelled 0.04 × 0.12 × 0.24 m box is the `BOX` collision shape.
- **Materials** — `Domino_Ivory` (warm ivory, roughness 0.30, coat 0.22), `Domino_Vermilion` (starter body, roughness 0.27, coat 0.30), `Domino_Pip` (near-black, roughness 0.32) and `Domino_Brass` (metallic brass, roughness 0.27). The clear coats export as `KHR_materials_clearcoat`.

### Board, inlay and plinth

- **`Board_Collision`** — lacquered slab 5.000 × 3.000 × 0.060 m, 10 mm 3-segment bevel, deep teal `Board_Lacquer` (roughness 0.42, coat 0.18), mesh centred on its origin and object placed at z = −0.030 m so the world top is exactly z = 0 and the `BOX` collider's top face coincides with it.
- **`Board_Plinth`** — shadow-gap plinth 4.86 × 2.86 × 0.025 m in satin graphite, z −0.085 … −0.060 m.
- **`Board_Inlay`** — brass decoration, 0.25 mm proud of the lacquer: a 7 mm border frame inset 55 mm from the edges, a 4.4 mm ribbon following the S centreline 0.11 m past each end, and a pair of 66–75 mm roundels at the first and last slots. It is not a rigid body.
- **Studio (`Studio`, never exported)** — dark blue-charcoal cyclorama at z = −0.085 m with a faint world fill, seven lights (warm key, cool fill, warm rear spot, cool rear area, overhead, backdrop wash, low front strip), AgX Medium High Contrast, 128 samples, 1600 × 1000, Cycles on Metal GPU. Five cameras: `Cam_Hero` (frame 50, 50 mm, 32° elevation, 14° left of front), `Cam_Final` (same framing, frame 240), `Cam_Top` (orthographic plan, 5.55 m wide, frame 1), `Cam_Trigger` (low 50 mm close-up of the starter and the first tiles, frame 1) and `Cam_Crest` (60 mm close-up of the wave at the crest, frame 45).

### Web export (`scripts/export_glb.py`)

The exporter reads the baked cache on frames 1–240, records each domino's world location and quaternion (kept sign-continuous), removes the Rigid Body World in memory, keys location + rotation on every frame and exports only the 43 `DominoCascade` meshes. The saved `.blend` is untouched (still no keys, rigid bodies intact, cache baked).

- **Structure** — 1,979,260 bytes (1.89 MB), 43 root nodes / 43 meshes / 122 primitives (39 dominoes × 3 materials, `Domino_19` × 2 because it has no pips, board × 3), 74,676 triangles, 62,736 exported vertices (38,796 Blender vertices split at material seams), 7 materials, no images, textures, cameras, lights or skins, `KHR_materials_clearcoat` used on the lacquer, ivory and vermilion.
- **Bounds** — glTF AABB x ±2.5000 m, y (up) −0.0850 … 0.2400 m, z ±1.5000 m; matches Blender's frame-1 world bounds to 0.000 mm after Y-up conversion.
- **Clip** — one animation `DominoCascade_240f`: 80 channels (40 translation + 40 rotation, all on the 40 dominoes), 240 LINEAR keys per channel at 1/24 s spacing, t = 0.000000 … 9.958333 s (239 intervals). At t = 0 `Domino_01` is at 25.0000° and the rest are upright; by t = 9.958 s all 40 are past 60°. Sampled tilts and origins at frames 1, 50 and 240 match Blender to 1.1 × 10⁻⁴° and < 0.5 µm. Because the clip is a one-way physical collapse, Model Room's loop restarts cleanly from the leaning starter after 9.958 s.
- **Manifest** — `model.json` requests the hero camera direction `[-0.2, 0.55, 0.81]` (matching `Cam_Hero`), exposure 1.0, environment intensity 0.9, bloom 0. In Model Room the `Serpentine` card sits in the second row and `/models/domino-cascade` loads and plays the cascade clip. A fresh Blender import of `model.glb` confirms 43 meshes, one action `DominoCascade_240f` at 24 fps, correct materials and normals, and 40/40 dominoes past 60° at the final key.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes **96/96 checks** (0 failures), including a fresh in-memory re-bake and a full GLB readback. Highlights, all measured from the saved files:

- **Rigid bodies and bake** — 41 rigid bodies (40 ACTIVE + 1 PASSIVE), all `BOX`; every domino 0.150000 kg, friction 0.500, restitution 0.100, margin 1.0 mm, no deactivation, no kinematic flags. World: 20 substeps, 20 iterations, split impulse off, time scale 1. Cache frames 1–240 step 1, `is_baked = True`, 240 frames / 295 KiB in memory. 0 actions in the file.
- **Determinism** — freeing the cache and re-baking in memory reproduces the saved cache exactly on frames 1, 50 and 240: max tilt difference **0.00e+00°**, max origin difference **0.00e+00 m**; re-bake again gives 40/40 dominoes over 60° at frame 240.
- **Geometry** — 40 meshes with world-aligned local bounds [−0.02, 0.02] × [−0.06, 0.06] × [−0.12, 0.12] m (≤ 3 µm error), scale 1, 522 raised pips, closed manifold shells, positive signed volume (1,116.8–1,117.9 cm³), `validate()` clean. Board bounds x ±2.5000, y ±1.5000, z −0.0600 … 0.000000 m; plinth and inlay carry no rigid body and the inlay's top is 0.25 mm above the lacquer.
- **Start pose** — `Domino_01`: 25.00000° tilt, pure pitch about local Y, 0.112° from the chord to `Domino_02` (tangent-aligned), BOX corner minimum z = +0.0000 mm, contact edge 0.12000 m along the leading bottom edge, origin z = 0.117209 m; visible bevel clears the board by 0.786 mm. Other 39: max tilt 0.00e+00°, origins z = 0.120000 m, bottoms z = 0.0000 mm, tops z = 0.2400 m. Frame-1 clearance: `Domino_01` → `Domino_02` **54.7 mm**, minimum over all 39 adjacent pairs 54.7 mm.
- **Layout** — all 40 origins on the analytic S to 0.08 µm; arc spacing 0.140000–0.140000 m (chords 0.139475–0.140000 m), total arc 5.4600 m; x ∈ [−1.9869, +1.9869] m, |y| ≤ 0.8777 m; thin-axis/tangent error 0.0000°, adjacent yaw steps −17.1° … +17.1°; curvature sign changes once, tightest radius 0.461 m, tangent sweep +54.1° → −54.1° → +54.1°.
- **Dynamics** — `Domino_01` 25.000° (f1) → 25.908° (f2) → 40.89° (f5); first frames over 60°: `01` f8, `02` f15, `03` f17, `05` f21, `10` f29, `15` f37, `20` f45, `25` f55, `30` f62, `35` f71, `39`/`40` f77 — non-decreasing in order. All 40 over 60° from frame 77. Final frame 240: **40/40 over 60°**, min 72.757°, max 90.000°. Peak origin step 64.1 mm/frame; last frame with a step > 0.5 mm is 116; final-frame step 0.187 mm/frame; tilt drift over frames 216–240 ≤ 0.2549°. All mesh corners stay within |x| ≤ 2.231 m, |y| ≤ 1.136 m; deepest transient contact dip −2.07 mm, final-rest lowest vertex −0.0005 mm; `Domino_01` ends at 90.000° with origin z = 0.0200 m.
- **GLB** — header glTF 2.0, 1,979,260 bytes; 43 nodes/meshes, 122 primitives, 74,676 triangles, 62,736 vertices, 7 materials, no images/textures/cameras/skins/studio nodes; bounds match Blender to 0.000 mm. One clip `DominoCascade_240f`: 80 channels (40 translation + 40 rotation), 240 LINEAR keys each, t = 0.000000 … 9.958333 s (step 0.041667 s). Reconstructed tilts at frames 1, 50, 240: max Δ 1.09 × 10⁻⁴°, positions < 0.5 µm; first key `Domino_01` 25.0000°, rest 0.0000°; final key 40/40 over 60° (72.757° … 90.000°). `assets/glb_report.json` agrees.
- **Renders and metadata** — five 1600 × 1000 PNGs at 128 samples (1.36–1.43 MB each), `thumbnail.webp` 1600 × 1000 WebP ≈ 41 KB from `renders/hero.png`; `model.json` valid with title `Serpentine`, `wide`, accent `#D6402E`; `assets/simulation_report.json` per-domino tilts match the scene to 0.0000° and every headline matches. Model Room verified on the fresh production build on port 4173 with Ardia (session `model-domino`): the `Serpentine` card appears in row 2 of the gallery with its thumbnail and 2.0 MB size, `/models/domino-cascade` reaches `aria-busy="false"` with the placard and an animating canvas, and four screenshots 1.7–2.5 s apart all differ as the cascade plays from the tilted starter to the fallen board. The coordinator re-ran `check_scene.py` against the saved scene: 96/96 checks passed, 0 failed.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives elsewhere. Only one heavy Blender process is needed at a time; the bake takes under a second and each 1600 × 1000 still takes a few seconds on the Metal GPU.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend: geometry, materials, rigid bodies, 240-frame bake, report, studio, cameras
"$BLENDER" -b --factory-startup --python scripts/build_domino_cascade.py

# 2. Render the five 1600 × 1000 stills into renders/ (optional args: cameras, scale, samples, out dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Final,Cam_Top,Cam_Trigger,Cam_Crest 1.0 128

# 3. Export model.glb from the baked cache and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 4. Audit the scene, the in-memory re-bake and the GLB (read-only; exit code 0 = all checks pass)
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

The build is deterministic: the same dominoes, S-curve, rigid-body settings and seed always produce the same bake (cascade complete at frame 77, 40/40 over 60°), and rebuilding yields a byte-identical `model.glb` and identical simulation report. Cycles GPU stills reproduce the same image up to sub-pixel sampling noise.

## Layout

```text
domino-cascade/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/
│   ├── simulation_report.json
│   └── glb_report.json
├── renders/
│   ├── hero.png · final.png · top.png · trigger.png · crest.png
└── scripts/
    ├── build_domino_cascade.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#272e3b` at intensity `0.377`.
- Lights: 0 directional, 7 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
