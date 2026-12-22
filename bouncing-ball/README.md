# Sixty Percent

A vermilion rubber ball drops 3 metres onto a lacquered midnight-teal runway and bounces five times along world X, every rebound apex reaching exactly 60% of the height before it. The whole performance is six hand-authored F-curves on one object — hand-built Bezier handles, no rigid bodies, no solver, no baked simulation. The 120-frame, 24 fps clip travels 4 metres at constant horizontal speed, squashes 20% on every ground contact, stretches 20% at every bounce apex, and keeps its volume.

The portrait hero is a single Cycles exposure of 28 frozen snapshots of the same ball, spaced through the release, the shrinking arcs, every contact and the final grounded settle. The live ball's six curves are the only motion source; the snapshots exist only inside the render process.

![Sixty Percent](renders/hero.png)

## Height convention

Everything in the builder, reports, audit and this README uses **bottom elevation above the ground plane z = 0**:

`height(f) = origin_z(f) − 0.15 × scale_z(f)`

- The ball's outer envelope is a 0.300 m diameter (radius 0.150 m) centred on its object origin.
- At the frame-1 release apex the ball is neutral (scale Z = 1.0), so its origin is at z = **3.150 m** and its bottom — the reported drop height — is **3.000 m**.
- At every ground contact the ball is squashed to scale Z = 0.80, so the origin sits at **0.120 m** (= 0.150 × 0.80) and the bottom sits exactly at **0.000 m**. Contact C6 keeps that same contact pose while the squash relaxes on the ground.
- Ground plane: the flat top of `Stage_Track` is world z = **0.000000 m**. The brass lane lines, contact rings and ticks sit outside the ball's footprint; only the track top carries the contact.
- X is the travel axis, Y stays 0, Z is up. X runs from **−2.000 m** at frame 1 to **+2.000 m** at frame 120: **4.000 m** total.

Five bounces means five rebound apexes A1–A5 after the release point A0. There are five rebound ground contacts C1–C5 (impact, squash, immediate relaunch into the next bounce) plus one final landing C6 after bounce 5 that starts the grounded settle. The complete contact list is C1–C6; the requested contact-frame volume products are checked on all six.

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 917,320 bytes (0.875 MiB), 4 nodes / 4 meshes / 7 primitives, 36,556 triangles, 28,542 exported vertices, 6 materials, no images/textures/cameras/lights/skinned meshes, one clip `BouncingBall_120f` (3 channels × 120 LINEAR keys, 4.958333 s) |
| `scene.blend` | Editable Blender 5.3 source: `BouncingBall` with `BouncingBall_Export` (`Ball`, `Stage_Track`, `Stage_Inlay`, `Stage_Gauge`) and `Studio` (cove, 7 lights, 4 cameras). One action `BouncingBall_120f` drives `Ball` through six F-curves; no rigid-body world or physics caches |
| `model.json` | Gallery manifest: title `Sixty Percent`, 250-character description, 4 tags, `shape: tall`, accent `#FF5A36`, viewer overrides `defaultView: hero`, `exposure: 1.0`, `bloom: 0`, `environmentIntensity: 0.9`, `heroDirection: [0.5876, 0.2164, 0.7797]` |
| `thumbnail.webp` | Portrait gallery card, 1200 × 1500 WebP q90 (67,278 bytes), converted from `renders/hero.png` |
| `renders/hero.png` | 1200 × 1500 portrait Cycles hero still (128 samples): 28-snapshot multi-exposure of the full drop, five shrinking arcs and settle |
| `renders/strobo.png` | 1600 × 1000 landscape stroboscopic still from a longer, more frontal camera: the same 28 snapshot frames over the whole runway |
| `renders/contact.png` | 1600 × 1000 low close-up at frame 47 (contact C2): 20% squashed ball on its brass contact ring |
| `renders/apex.png` | 1200 × 1500 single-frame portrait at frame 58 (apex A2): 20% stretched in mid-air above the runway |
| `assets/animation_report.json` | Build-time scene report: curves, keyed handles, apex/contact tables, motion legs, scale values, cameras |
| `assets/glb_report.json` | GLB census written by the exporter and read back: geometry, materials, clip channels, sampled apex/contact checks |
| `assets/check_report.json` | Full independent audit result (all checks and measured values), written by `check_scene.py` |
| `scripts/animation_spec.py` | Pure-Python timing, height schedule, Bezier handle construction and F-curve tables (no `bpy`) |
| `scripts/build_bouncing_ball.py` | Procedural builder: ball, runway, brass inlays, gauge, six F-curves, studio, lights, cameras; saves `scene.blend` and `assets/animation_report.json` |
| `scripts/report_builder.py` | Writes the animation report from the authored scene F-curves |
| `scripts/export_glb.py` | Samples the evaluated ball for frames 1–120, exports the GLB, reads it back and verifies it |
| `scripts/render_views.py` | Cycles GPU still renderer; creates temporary stroboscopic ghost copies for flagged cameras |
| `scripts/check_scene.py` | Read-only 124-check audit of the saved scene, curves, physics absence, GLB, manifest, renders and thumbnail |

## Report

Measured from the saved `scene.blend` and the read-back `model.glb`; the full precision tables are in `assets/animation_report.json` and `assets/check_report.json`.

### Requested figures at a glance

| Requested figure | Measured | Status |
| --- | --- | --- |
| Ball diameter | 0.300 m outer envelope (radius 0.150 m; mesh bounds −0.150 … +0.150 m on all three axes) | ✅ |
| Initial drop height | **3.000 m** bottom elevation at frame 1 (origin z = 3.150 m, neutral scale 1.0) | ✅ |
| Five bounces along X | 5 rebound apexes A1–A5 and 5 rebound contacts C1–C5, plus final landing C6 | ✅ |
| Apex decay | every apex is **60.0%** of the one before (0.600000; max deviation 0.1 ppm) | ✅ |
| Horizontal travel | **4.000 m** from x = −2.000 m at frame 1 to x = +2.000 m at frame 120; exactly LINEAR at 0.806723 m/s | ✅ |
| Duration | 120 frames at 24 fps; t = 0.000000 … 4.958333 s (119 frame intervals = 4.958333 s) | ✅ |
| Z-location interpolation | **BEZIER** on all 14 keys, every handle FREE (hand-built, not auto) | ✅ |
| Z-location shape | each flight is an exact parabola; apex tangents are horizontal; C1–C5 are sharp free-handle V's; C6 lands sharply then settles flat | ✅ |
| X / Y interpolation | X **LINEAR** (2 keys); Y **LINEAR** (2 keys, constant 0 m) | ✅ |
| Scale interpolation | X, Y, Z each **BEZIER** (36 keys; explicit FREE handles, volume-preserving key values) | ✅ |
| Contact squash | **20%** at every contact: scale Z = 0.80, scale X = scale Y = 1.118034 (= 1/√0.80) | ✅ |
| Apex stretch | **20%** at A1–A5: scale Z = 1.20, scale X = scale Y = 0.912871 (= 1/√1.20) | ✅ |
| Volume product at contact frames (target 1.0 ± 0.02) | **1.000000** at C1, C2, C3, C4, C5 and C6 (measured 1.00000004 before rounding) | ✅ |
| Volume product between keys | integer frames 0.989566 … 1.009365 (±1.04%); 1/8-frame samples 0.989294 … 1.009365 — still inside 1.0 ± 0.02 | ✅ |
| Ground clearance | no penetration on any integer or 1/8-frame sample; minimum bottom −1.6 × 10⁻⁸ m at frame 108 (round-off at 0); contacts equal 0 within 10⁻⁶ m | ✅ |
| Hand-authored only, no physics | 0 rigid bodies, no rigid-body world, 0 rigid-body constraints, 0 particles, 0 physics modifiers, 0 drivers, 0 F-curve modifiers, 0 NLA strips, 1 action, 6 F-curves | ✅ |
| Ball origin / ground | ball origin at its centre; track top z = 0.000000 m; contact origin z = 0.120000 m | ✅ |
| Hero / card | `renders/hero.png` 1200 × 1500; `thumbnail.webp` 1200 × 1500 | ✅ |

### Apexes (bottom elevation above z = 0)

| Apex | Kind | Frame | Time | X (m) | Height (m) | Ratio to previous | Origin z (m) | scale Z | scale X = Y | Height error (m) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | release apex | **1** | 0.000000 s | −2.000000 | **3.000000** | — | 3.150000 | 1.000 | 1.000000 | 0 |
| A1 | bounce 1 apex | **33** | 1.333333 s | −0.924370 | **1.800000** | 0.600000 | 1.980000 | 1.200 | 0.912871 | +1.2 × 10⁻⁸ |
| A2 | bounce 2 apex | **58** | 2.375000 s | −0.084034 | **1.080000** | 0.600000 | 1.260000 | 1.200 | 0.912871 | −1.7 × 10⁻⁸ |
| A3 | bounce 3 apex | **77** | 3.166667 s | +0.554622 | **0.648000** | 0.600000 | 0.828000 | 1.200 | 0.912871 | +1.9 × 10⁻⁹ |
| A4 | bounce 4 apex | **91** | 3.750000 s | +1.025210 | **0.388800** | 0.600000 | 0.568800 | 1.200 | 0.912871 | −3.5 × 10⁻⁸ |
| A5 | bounce 5 apex | **102** | 4.208333 s | +1.394958 | **0.233280** | 0.600000 | 0.413280 | 1.200 | 0.912871 | +3.1 × 10⁻⁹ |

Each detected apex is the strict maximum of its flight; the five successive apex-to-previous ratios are 0.59999998, 0.59999999, 0.60000001, 0.59999994 and 0.60000006 (tolerance ±0.001). Target heights are `3.000 × 0.6ⁱ`.

### Ground contacts

| Contact | Kind | Frame | Time | X (m) | Bottom height (m) | Origin z (m) | scale X = Y | scale Z | Product X·Y·Z | Squash | Z slope in → out (m/frame) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | rebound contact (bounce 1) | **19** | 0.750000 s | −1.394958 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.336667 → +0.265714 (V) |
| C2 | rebound contact (bounce 2) | **47** | 1.916667 s | −0.453782 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.265714 → +0.207273 (V) |
| C3 | rebound contact (bounce 3) | **69** | 2.833333 s | +0.285714 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.207273 → +0.177000 (V) |
| C4 | rebound contact (bounce 4) | **85** | 3.500000 s | +0.823529 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.177000 → +0.149600 (V) |
| C5 | rebound contact (bounce 5) | **97** | 4.000000 s | +1.226891 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.149600 → +0.117312 (V) |
| C6 | final landing, then settle | **107** | 4.416667 s | +1.563025 | **0.000000** | 0.120000 | 1.118034 | 0.800 | **1.000000** | −20.0% | −0.117312 → 0.000000 (lands, no rebound) |

All six contact keys sit on the ground within 10⁻⁶ m (measured |bottom| ≈ 0), all have forced scale values 1.118034 × 1.118034 × 0.800000 = **1.000000044** (rounds to 1.000000; product error +4.4 × 10⁻⁸). The five rebound contacts C1–C5 invert the Z-location tangent sign at free handles; C6 keeps free handles with a negative incoming tangent and a zero outgoing tangent because it stays down.

### F-curves on `Ball` (all keys measured in `scene.blend`)

| F-curve | Data path | Interpolation | Keys | Key frames | Handle types | Values / notes |
| --- | --- | --- | --- | --- | --- | --- |
| location X | `location[0]` | **LINEAR** | 2 | 1, 120 | vector/linear endpoints | −2.000000 → +2.000000 m; constant 0.033613 m/frame; 4.000000 m total |
| location Y | `location[1]` | **LINEAR** | 2 | 1, 120 | vector/linear endpoints | 0.0 → 0.0 m; |Y| ≤ 0 (constant) |
| location Z | `location[2]` | **BEZIER** | 14 | 1, 19, 33, 47, 58, 69, 77, 85, 91, 97, 102, 107, 111, 120 | all left/right **FREE** | 3.150 → 0.120 → 1.980 → 0.120 → 1.260 → 0.120 → 0.828 → 0.120 → 0.5688 → 0.120 → 0.41328 → 0.120 → 0.150 → 0.150 m |
| scale X | `scale[0]` | **BEZIER** | 36 | 1, 10, 15, 19, 26, 32, 33, 34, 40, 47, 53, 57, 58, 59, 63, 69, 73, 76, 77, 78, 81, 85, 88, 90, 91, 92, 94, 97, 100, 101, 102, 103, 104, 107, 111, 120 | all left/right **FREE** | 1/√(scale Z) at every key: 1.000000 neutral, 0.912871 at stretch, 1.118034 at squash |
| scale Y | `scale[1]` | **BEZIER** | 36 | same 36 frames | all left/right **FREE** | identical values to scale X |
| scale Z | `scale[2]` | **BEZIER** | 36 | same 36 frames | all left/right **FREE** | 1.000 neutral, 1.200 stretch peaks, 0.800 squash at C1–C6 |

Each F-curve has no modifiers and constant extrapolation. The action has no NLA tracks and is the only action in the file. The ball's rotation channels are absent from the scene action (identity throughout).

### Z-location Bezier handles

Every segment's handles sit exactly one third of the segment duration from their keys (maximum X error 2.5 × 10⁻⁶ frame, from float32 storage). For a rise from contact c to apex a, the Z origin curve is `z(u) = z_c + (z_a − z_c)(2u − u²)`; for a fall from apex a to contact c, `z(u) = z_a − (z_a − z_c)u²`. Reconstructing each leg directly from the six saved handle pairs reproduces the analytic parabola to **< 1 × 10⁻⁶ m** (measured 7.5 × 10⁻⁷ m) over 40 samples per leg (the remaining tiny error is float32 key storage). Apex handles at A1–A5 are horizontal on both sides — e.g. A1 f33 left/right Y = 1.980000, A2 f58 = 1.260000, A3 f77 = 0.828000, A4 f91 = 0.568800, A5 f102 = 0.413280 — and A0's outgoing handle is horizontal at 3.150000. At every contact the incoming and outgoing handles are free and deliberately un-smoothed; the saved handle pairs are:

| Key | Origin z (m) | Left handle (x, z) | Right handle (x, z) |
| --- | --- | --- | --- |
| f1 (A0) | 3.150000 | (−5.000, 3.150000) | (7.000, 3.150000) |
| f19 (C1) | 0.120000 | (13.000, 2.140000) | (23.666667, 1.360000) |
| f33 (A1) | 1.980000 | (28.333334, 1.980000) | (37.666668, 1.980000) |
| f47 (C2) | 0.120000 | (42.333332, 1.360000) | (50.666668, 0.880000) |
| f58 (A2) | 1.260000 | (54.333332, 1.260000) | (61.666668, 1.260000) |
| f69 (C3) | 0.120000 | (65.333336, 0.880000) | (71.666664, 0.592000) |
| f77 (A3) | 0.828000 | (74.333336, 0.828000) | (79.666664, 0.828000) |
| f85 (C4) | 0.120000 | (82.333336, 0.592000) | (87.000000, 0.419200) |
| f91 (A4) | 0.568800 | (89.000000, 0.568800) | (93.000000, 0.568800) |
| f97 (C5) | 0.120000 | (95.000000, 0.419200) | (98.666664, 0.315520) |
| f102 (A5) | 0.413280 | (100.333336, 0.413280) | (103.666664, 0.413280) |
| f107 (C6) | 0.120000 | (105.333336, 0.315520) | (108.333336, 0.120000) |
| f111 | 0.150000 | (109.666664, 0.150000) | (114.000000, 0.150000) |
| f120 | 0.150000 | (117.000000, 0.150000) | (123.000000, 0.150000) |

From C6 (f107) to f111 the Z origin curve is the scale-Z relaxation scaled by 0.150, so the bottom stays pinned at 0 while the squash recovers from 0.80 to 1.00; from f111 to f120 Z is constant 0.150 with scale Z = 1.00 and the ball rests on the ground.

### Motion legs and the 120-frame schedule

| Leg | Frames | Duration | Origin z (m) | Bottom motion |
| --- | --- | --- | --- | --- |
| Release fall | 1 → 19 | 18 f = 0.750 s | 3.150 → 0.120 | apex A0 (3.000 m) → contact C1 (0) |
| Bounce 1 rise | 19 → 33 | 14 f = 0.583 s | 0.120 → 1.980 | contact C1 → apex A1 (1.800 m) |
| Bounce 1 fall | 33 → 47 | 14 f = 0.583 s | 1.980 → 0.120 | apex A1 → contact C2 |
| Bounce 2 rise | 47 → 58 | 11 f = 0.458 s | 0.120 → 1.260 | contact C2 → apex A2 (1.080 m) |
| Bounce 2 fall | 58 → 69 | 11 f = 0.458 s | 1.260 → 0.120 | apex A2 → contact C3 |
| Bounce 3 rise | 69 → 77 | 8 f = 0.333 s | 0.120 → 0.828 | contact C3 → apex A3 (0.648 m) |
| Bounce 3 fall | 77 → 85 | 8 f = 0.333 s | 0.828 → 0.120 | apex A3 → contact C4 |
| Bounce 4 rise | 85 → 91 | 6 f = 0.250 s | 0.120 → 0.5688 | contact C4 → apex A4 (0.3888 m) |
| Bounce 4 fall | 91 → 97 | 6 f = 0.250 s | 0.5688 → 0.120 | apex A4 → contact C5 |
| Bounce 5 rise | 97 → 102 | 5 f = 0.208 s | 0.120 → 0.41328 | contact C5 → apex A5 (0.23328 m) |
| Bounce 5 fall | 102 → 107 | 5 f = 0.208 s | 0.41328 → 0.120 | apex A5 → contact C6 (final landing) |
| Settle recovery | 107 → 111 | 4 f = 0.167 s | 0.120 → 0.150 | bottom stays 0; scale Z relaxes 0.80 → 1.00; scale X,Y 1.118034 → 1.000 |
| Grounded rest | 111 → 120 | 9 f = 0.375 s | 0.150 constant | bottom stays 0; ball is a neutral sphere; X keeps its linear run to +2.000 m |

13 legs, 119 frame intervals = **4.958333 s**, 120 integer frames 1–120 at **24 fps**. X is linear across the whole clip including the grounded rest; the post-C6 “rest” is vertical rest only (the ball keeps rolling out linearly to x = +2.000).

### Squash and stretch / volume

- Scale-Z keys: 1.000 at f1, stretches to 1.200 for f10, neutral 1.000 at f15, squash 0.800 at f19, neutral 1.000 at f26, stretch plateau 1.200 at f32–34 around A1, neutral 1.000 at f40, squash 0.800 at f47, neutral 1.000 at f53, stretch plateau 1.200 at f57–59 around A2, neutral 1.000 at f63, squash 0.800 at f69, neutral 1.000 at f73, stretch plateau 1.200 at f76–78 around A3, neutral 1.000 at f81, squash 0.800 at f85, neutral 1.000 at f88, stretch plateau 1.200 at f90–92 around A4, neutral 1.000 at f94, squash 0.800 at f97, neutral 1.000 at f100, stretch plateau 1.200 at f101–103 around A5, neutral 1.000 at f104, squash 0.800 at f107, and neutral 1.000 at f111 and f120.
- Scale X and scale Y share those 36 key frames with value `1/√(scale Z)`: 1.000000 neutral, 0.912871 at stretch, 1.118034 at squash. Handles are monotone free Beziers. Because a cubic interpolant of `1/√s` is not exactly the inverse of a cubic interpolant of `s` between keys, the instantaneous product drifts slightly: **0.989566 … 1.009365** over the 120 integer frames (minimum at f99, maximum at f109) and **0.989294 … 1.009365** at 1/8-frame sub-samples (tied minima at f98.75 and f105.25, maximum at f109.0). The worst deviation is **1.07%**, inside the ±0.02 band everywhere, and at all six contacts the product is **1.000000044** (1.000000 to 6 dp).
- Ball bounding height at contact = 2 × 0.150 × 0.80 = 0.240000 m (20% shorter); horizontal diameter = 2 × 0.150 × 1.118034 = 0.335410 m (11.8% wider each axis). At apex stretch: height = 0.360000 m (20% taller), horizontal diameter = 0.273861 m.
- Bottom clearance sampled every 1/8 frame over all 120 frames: minimum **−1.64 × 10⁻⁸ m** at f108.000 (float32 storage round-off around zero); integer-frame minimum is the same at f108; no sample is below −10⁻⁵ m. At every 1/8-frame sample the bottom is non-negative within that numerical tolerance.

### The clip in `model.glb`

`export_glb.py` evaluates the scene on frames 1–120 at 24 fps and keys the sampled TRS into one glTF clip; glTF has no Bezier interpolation, so the clip uses **LINEAR** keys at every frame and the saved `scene.blend` retains the real Bezier curves and handles. The exporter's sampled-TRS mode emits three channels for `Ball`: translation, rotation (constant identity quaternion on every key — no un-authored rotation) and scale. All are LINEAR with 120 keys per channel.

| GLB measure | Value |
| --- | --- |
| File | glTF 2.0 binary, 917,320 bytes (0.875 MiB), single-digit MB, no external resources |
| Scene roots / nodes | 4: `Ball`, `Stage_Gauge`, `Stage_Inlay`, `Stage_Track` |
| Geometry | 4 meshes, 7 primitives, **36,556 triangles**, 28,542 exported vertices (material seams and split normals split vertices in glTF) |
| Materials | 6: `Ball_Vermilion`, `Ball_Ivory`, `Ball_Brass`, `Stage_Brass`, `Stage_Graphite`, `Stage_Lacquer`; 0 images, 0 textures; `KHR_materials_clearcoat` used |
| Non-model content | 0 cameras, 0 lights, 0 skins, 0 morph targets |
| Mesh-local bounds (glTF Y-up) | x −2.75 … +2.75 m, y (up) −0.15 … 3.176 m, z −0.57 … +0.57 m (ball local ±0.15; track ±2.75 × ±0.57; gauge finial top 3.176 m) |
| Clip | one animation `BouncingBall_120f`: 3 channels (1 translation, 1 rotation, 1 scale on `Ball`), 3 samplers, **120 LINEAR keys per channel** at 1/24 s spacing |
| Clip timing | t = 0.000000 … **4.958333 s**, duration **4.958333 s** (= 119/24 s), max time-step error 1.6 × 10⁻⁷ s |
| Sampled apex heights | A0 f1 **3.000000 m**; A1 f33 **1.800000 m**; A2 f58 **1.080000 m**; A3 f77 **0.648000 m**; A4 f91 **0.388800 m**; A5 f102 **0.233280 m** — all within 1.1 × 10⁻⁷ m of the scene and of the target heights |
| Sampled apex ratios | 0.59999998, 0.59999999, 0.60000001, 0.59999994, 0.60000006 |
| Sampled contacts | frames **19, 47, 69, 85, 97, 107**; bottom = −4.5 × 10⁻⁹ m (0 ± 0.1 mm); glTF scale (x, y-up, z) = (1.118034, 0.800000, 1.118034); volume product 1.000000 at all six |
| Sampled travel / start / end | x = −2.00000 → +2.00000 m (**4.00000 m**); first bottom 3.000000 m; final bottom +6 × 10⁻⁹ m; minimum sampled bottom −1.6 × 10⁻⁸ m |
| Scene-to-GLB agreement | all 120 keys match the Blender F-curve evaluation: max position Δ = 0.00e+00 m and max scale Δ = 0.00e+00 to 6 decimal places of the float32 values; all vertex data carries metres × 1.0, Y-up |

On loop, the clip restarts at frame 1 (release at 3.000 m at x = −2.000); there is no attempt to hide the reset — the brief accepts the restart. In Model Room the ball is a real animated node in a 0.875 MiB GLB; stage, brass inlays and gauge stay visible around it and never cover the ball's path (gauge at x = −2.40, y = +0.43; lane lines at y = ±0.36; contact rings inner radius 0.205 m, larger than the 0.168 m squashed horizontal radius).

## The build

### Ball (`Ball`)

- **Envelope / topology** — one mesh, three closed manifold shells sets: a UV body sphere of radius 0.1490 m (128 × 64), a raised ivory equator belt (lat −6.5° … +6.5°, outer radius 0.1500 m), two thin raised brass latitude pinstripes at lat ±8.9° (half-width 0.52°), and three great-circle brass meridian tori (major radius 0.1488 m, tube radius 0.0012 m) rotated 0°/60°/120° around Z, giving six meridians. The outer surface exactly reaches **0.1500 m** on ±X, ±Y and ±Z, so the overall diameter is **0.300 m** and the origin is the centre. 14,338 vertices, 28,672 triangles, closed watertight (`28,800` edges, all 2-face), max vertex radius 0.150000 m.
- **Materials** — `Ball_Vermilion` (base sRGB #E63917, roughness 0.30, clearcoat 0.30, micro-bump noise in Cycles only), `Ball_Ivory` (#F4E4C9, roughness 0.36, coat 0.30) and `Ball_Brass` (#D8A153, metallic 0.92, roughness 0.26, coat 0.18). The procedural bump nodes are disconnected in-memory by the exporter; GLB materials carry the PBR factors and clearcoat only.
- **Object** — located and pivoted on its own centre, rotation identity, no parent, no constraints, no modifiers, no shape keys. Its Z scale flattens the whole ellipsoid; belt, seams and meridians deform with it.

### Runway, inlays and gauge (`BouncingBall_Export`)

- `Stage_Track` — stadium-plan oval runway **5.50 × 1.14 × 0.12 m**, top at **z = 0.000000 m**, 16 mm beveled rim, deep petrol lacquer `Stage_Lacquer` (base #082430, roughness 0.23, clearcoat 0.42); 1,080 triangles.
- `Stage_Inlay` — one brass mesh with two 4.64 m lane lines at y = ±0.36, six contact rings (inner radius 0.205 m, outer 0.218 m) at the six contact x positions, twelve tick bars across the lane lines at those x positions, and a small brass dot at the release x = −2.0; no geometry touches the ball (lane inlays ±0.36, rings start at radius 0.205 > 0.168 m). Top of inlays ≤ 0.00065 m; 5,736 triangles.
- `Stage_Gauge` — brass height standard behind the lane at x = −2.40, y = +0.43: 3.118 m post, major 0.5 m ticks, minor 0.25 m ticks, finial bead top at 3.176 m, graphite cylindrical foot; 1,068 triangles. It is a fixed measuring prop, not an obstacle.

### Studio (`Studio`, kept in the .blend and never exported)

- Seamless dark cyclorama cove (`Studio_Cove`, base #07151F) with a 2.2 m-radius floor-to-wall sweep; floor at z = −0.12 m under the runway.
- Seven Area lights: warm key `Key_Warm` (780 W), cool fill `Fill_Cool` (165 W), overhead strip `Top_Strip` (155 W), amber kicker `Rim_Amber` (540 W), cyan kicker `Rim_Cyan` (340 W), teal cove wash `Backdrop_Wash_Teal` (820 W) and low ember wash `Backdrop_Ember` (330 W). Dark navy world, 0.26 strength. AgX Medium High Contrast, exposure −0.35 EV for all four stills.
- Four cameras:
  - `Cam_Hero` — 1200 × 1500 portrait, 52 mm, three-quarter from front-right (azimuth 37°, elevation 12.5°, 9.1 m), target (0.17, 0, 1.37); stroboscopic with 28 authored snapshot frames `[1, 8, 14, 19, 26, 31, 33, 38, 43, 47, 53, 58, 63, 69, 73, 77, 81, 85, 89, 91, 94, 97, 100, 102, 105, 107, 111, 120]`; frame 1.
  - `Cam_Strobo` — 1600 × 1000 landscape, 58 mm, more frontal (azimuth 24°, elevation 10.5°, 10.4 m), target (0.04, 0, 1.46); same 28-frame ghost list.
  - `Cam_Contact` — 1600 × 1000 low close-up at frame 47 (C2), 62 mm, 1.55 m from the squashed ball, f/4 depth of field.
  - `Cam_Apex` — 1200 × 1500 single-frame portrait at frame 58 (A2), 39 mm, three-quarter angle from front-right, no ghosts.
- `render_views.py` uses a local `use_cycles_gpu()` helper (Metal GPU, GPU denoise, GPU compositor where available, CPU fallback); final stills were rendered at 128 samples with OpenImageDenoise, adaptive sampling at 0.02, AgX Medium High Contrast. The stroboscopic cameras duplicate the ball at each listed frame only in the render process, with the live ball hidden; no ghost objects are saved in `scene.blend` and no physics or extra keyframes are involved.

### Manifest and viewer settings (`model.json`)

- `title`: **Sixty Percent**; `description`: 250 characters (inside the 200–320 target).
- `tags`: `["Hand-keyframed animation", "Squash and stretch", "Procedural", "Ball"]`.
- `shape`: **tall**; `accent`: `#FF5A36` (ball vermilion); thumbnail 1200 × 1500 WebP from `renders/hero.png`.
- `viewer` uses only allowed keys: `defaultView: "hero"`, `exposure: 1.0`, `bloom: 0`, `environmentIntensity: 0.9`, `heroDirection: [0.5876, 0.2164, 0.7797]` (normalized glTF-axis direction from the look target toward `Cam_Hero`; dot product with the saved camera direction = 1.000000).
- `bloom` is 0 so Model Room uses direct renderer tone mapping, matching the crisp studio look; `heroDirection` reproduces the hero camera's three-quarter portrait angle.

## Verification

`scripts/check_scene.py` opens the saved `scene.blend` read-only, evaluates the curves, reads `model.glb`, both report JSONs, the manifest and all still files, and writes `assets/check_report.json`. Final result: **124/124 checks passed, 0 failed**.

Highlights, all measured from the saved artifacts:

- **Timeline / scene** — frames 1–120, fps 24.0, 120 sampled frames, duration 4.958333 s; render engine CYCLES, saved camera `Cam_Hero`, 1200 × 1500; export set exactly `Ball`, `Stage_Gauge`, `Stage_Inlay`, `Stage_Track`; `Stage_Track` world top z = 0.000000000 m.
- **Ball** — bounds [−0.15000, −0.15000, −0.15000] … [0.15000, 0.15000, 0.15000] m; max vertex radius 0.150000 m; 14,338 vertices, 28,672 triangles; 28,800 edges all shared by two faces (closed manifold); materials `Ball_Vermilion`, `Ball_Ivory`, `Ball_Brass`.
- **F-curves** — one action `BouncingBall_120f`; exactly 6 curves. `location X`, `location Y` LINEAR with 2 keys each; `location Z` BEZIER with 14 keys; `scale X`, `scale Y`, `scale Z` BEZIER with 36 keys each. All Z and scale handles FREE. 0 modifiers, 0 drivers, 0 NLA tracks.
- **Curve evaluation** — F-curve evaluation vs. direct cubic reconstruction from saved handles: max Δ 4.9 × 10⁻⁷ over quarter-frame samples. Z parabolas/settle: max Δ to analytic 7.5 × 10⁻⁷ m across 12 legs sampled 40× each. Every Z handle X offset equals one third of the segment duration within 2.5 × 10⁻⁶ frame. Apex tangents horizontal; C1–C5 slopes strictly negative → positive; C6 settles at zero.
- **Trajectory** — sampled contacts detected at 19, 47, 69, 85, 97, 107 (5 rebound + 1 final landing). Apexes detected at 1, 33, 58, 77, 91, 102; each is the strict integer maximum of its flight. Heights 3.000000, 1.800000, 1.080000, 0.648000, 0.388800, 0.233280 m; target errors ≤ 3.5 × 10⁻⁸ m; apex ratios 0.600000 (within ±0.001).
- **Horizontal** — x(1) = −2.000000 m, x(120) = +2.000000 m, travel 4.000000 m; max linearity deviation over 1/8-frame samples = 1.2 × 10⁻⁷ m; max |Y| = 0.
- **Squash / stretch** — six contacts all scale (1.1180340, 1.1180340, 0.8000000), product 1.000000044; contact bottoms |h| ≤ 10⁻⁶ m. Scale Z sampled range 0.800000 … 1.200000. Volume product at integer frames 0.989566 … 1.009365 and at 1/8-frame samples 0.989294 … 1.009365 (inside 1.0 ± 0.02). Lowest sampled bottom −1.64 × 10⁻⁸ m at f108; no penetration beyond numerical tolerance.
- **No physics** — rigidbody world absent, 0 rigid bodies, 0 rigidbody constraints, 0 particles, 0 physics modifiers, 0 drivers across objects/materials/worlds/cameras/lights/meshes, 0 F-curve modifiers, 0 NLA tracks, 1 action, 0 actions on non-ball objects. Ball has no constraints/modifiers/parent/shape keys and zero delta transforms. Live depsgraph transforms equal the six F-curves at 15 integer/half samples (max location Δ 0.0, scale Δ 0.0, rotation identity Δ 0.0).
- **GLB** — glTF 2.0 binary, 917,320 bytes (0.875 MiB); 4 roots, 4 meshes, 7 primitives, 36,556 triangles, 28,542 exported vertices, 6 materials, 0 images, 0 textures, 0 cameras, 0 lights, 0 skins; one clip `BouncingBall_120f`, 3 channels × 120 LINEAR keys, duration 4.958333 s. Every GLB key matches the Blender F-curve evaluation; sampled apex/contact heights and products match the scene; loop-safe bounds within the stage; `assets/glb_report.json` agrees with readback.
- **Reports / manifest / files** — `animation_report.json` apex and contact rows, interpolations and travel/duration agree with the saved scene; `glb_report.json` agrees with the GLB readback; manifest title/250-char description/tags/tall shape/accent/viewer keys/bloom 0/heroDirection all pass; `renders/hero.png` 1200 × 1500, `thumbnail.webp` 1200 × 1500, `renders/strobo.png` and `renders/contact.png` 1600 × 1000, `renders/apex.png` 1200 × 1500; `Cam_Hero` is a stroboscopic 1200 × 1500 camera with 28 ghost frames.

Model Room verified on the fresh production build on port 4173 with Ardia (session `batch5-ball`): the `Sixty Percent` tall card sits in row 3 of the gallery alongside `The Rusted Cask` and `Helix 540`, its 1200 × 1500 thumbnail loads (`complete`, `naturalWidth = 1200`), and `/models/bouncing-ball` reaches `main.viewer-page[aria-busy="false"]` in about 0.53 s with the placard and an animating canvas. Three screenshots 1.4–1.6 s apart all differ as the GLB clip plays; the bottom-left placard does not cover the ball or runway. The coordinator re-ran `check_scene.py` against the saved scene: 124/124 checks passed, 0 failed.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives elsewhere. Only one heavy Blender process is needed at a time.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Build scene.blend and assets/animation_report.json
"$BLENDER" -b --factory-startup --python scripts/build_bouncing_ball.py

# 2. Render the four stills into renders/ (defaults: all listed cameras, scale 1.0, 128 samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Strobo,Cam_Contact,Cam_Apex 1.0 128

# 3. Refresh the gallery card from the portrait hero
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 4. Export model.glb, read it back, write assets/glb_report.json
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 5. Read-only audit of scene, curves, physics absence, GLB, manifest, stills and thumbnail
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

Step 1 is deterministic: the same curves, materials, lights and cameras are regenerated from `scripts/animation_spec.py`, `scripts/build_bouncing_ball.py` and `scripts/report_builder.py`; rebuilding produces identical measured numbers and a byte-stable `model.glb`. Step 5 exits 0 only when every check passes and writes `assets/check_report.json`.

## Layout

```text
bouncing-ball/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── assets/
│   ├── animation_report.json
│   ├── glb_report.json
│   └── check_report.json
├── renders/
│   ├── hero.png       (1200 × 1500 portrait stroboscopic hero)
│   ├── strobo.png     (1600 × 1000 landscape stroboscopic still)
│   ├── contact.png    (1600 × 1000 contact C2 close-up, frame 47)
│   └── apex.png       (1200 × 1500 apex A2 single frame, frame 58)
└── scripts/
    ├── animation_spec.py
    ├── build_bouncing_ball.py
    ├── report_builder.py
    ├── export_glb.py
    ├── render_views.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#122332` at intensity `0.641`.
- Lights: 0 directional, 7 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
