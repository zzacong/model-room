# The Cutaway Spire

A low-poly cylindrical wizard tower built procedurally in Blender 5.3 and presented as a 4:5 portrait night diorama. The tower shell (R 1.000 m, 3.000 m tall, 0.140 m thick wall) is a closed watertight solid whose front 90° wedge (azimuth 225° → 315°, facing the hero camera) has been removed by a **live Exact Boolean Difference modifier** pointing at a closed wedge cutter kept in a hidden `Cutters` collection — the cut is never applied to the base mesh. The wedge slices through the wall and all three floor slabs so every floor opens to the camera: a ground-floor **library** (three curved bookcases at 0°/45°/90° packed with books, a reading table with open tome and candles, a teal armchair, floor stacks, a crimson rug and a six-candle chandelier), a middle-floor **observatory** (brass-and-blue telescope on a wooden tripod under a hanging cyan star lantern, a large parchment star chart with glowing constellations on the back wall, a second chart on a drafting table, a celestial globe, scrolls and a compass-star medallion), and a top-floor **study** (a faceted, emissive cyan-to-violet crystal orb with eight orbiting shards bobbing 0.050 m peak-to-peak on a seamless 48-frame loop above a brass magic ring, rune dais and 270° floor rune inlay, flanked by a crescent-moon banner, a bookcase of potions, a writing desk with a glowing grimoire and floor candles). A real 24-tread spiral staircase wraps 540° around a newel at (−0.451, 0.164), rising from the library floor through circular hatches in the observatory and study slabs to land on the top floor. The tower is capped by a conical tiled roof of **exactly 12 segments** (each gore: 5 rows of overlapping scalloped tiles, alternating amethyst/violet and plum/indigo, separated by 12 raised ridge ribs, 12 gold-studded eave, gold finial and a glowing star tip). The whole diorama sits on a faceted purple rock base with glowing teal crystals. Every face is flat shaded; the diorama is **18,191 triangles** (budget 45,000), the shell evaluates with **0 non-manifold edges**.

![The Cutaway Spire](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1,104,072 bytes (1.053 MiB / 1.10 MB), 37 nodes / 37 meshes / 242 primitives, **18,191 triangles**, 36,287 vertices, 79 materials (21 emissive), 0 textures/images, 1 animation clip `Orb_Bob_48f` (2.0 s, 49 LINEAR keys × 3 channels on `Orb_Crystal`), no cameras or punctual lights; `KHR_materials_emissive_strength` only |
| `scene.blend` | Editable source: `WizardTower` (8 sub-collections, 37 meshes, live Exact Boolean modifiers on shell + 3 slabs), hidden `Cutters` (`CUT_Wedge_90deg`, `CUT_Hatch_F2`, `CUT_Hatch_F3`), `Studio` (7 lights, 5 cameras, stage, halo card, night world) |
| `renders/hero.png` | Final 1200 × 1500 portrait Cycles hero (100 mm, azimuth 280°, elevation 11°, 128 spp) — the `tall` card framing |
| `renders/floor1_library.png` · `renders/floor2_observatory.png` · `renders/floor3_study.png` | 1200 × 1200 per-floor close-ups (78 mm, 4–5° elevation, 128 spp) |
| `renders/wide.png` | 1600 × 1000 landscape of the whole tower from azimuth 262°, elevation 14° (80 mm, 128 spp) |
| `thumbnail.webp` | 1200 × 1500 gallery card (88,112 bytes) compressed from `renders/hero.png` with `cwebp -quiet -q 90 -m 6` |
| `model.json` | Gallery manifest: title "The Cutaway Spire", 263-char description, tags, shape `tall`, accent `#9B7BFF`, viewer overrides |
| `assets/report.json` | Full read-only audit written by `scripts/check_scene.py`: 54 checks, requested-figure PASS/FAIL table, topology, lights, orb frames 1–49, triangles, GLB read-back, renders |
| `assets/glb_report.json` | GLB read-back record written by `scripts/export_glb.py` (per-object triangles, channels, key values, materials) |
| `assets/build_report.json` | Builder record: groups, per-object evaluated triangles, shell/slab edge histograms, cameras (auto-fit distance + NDC margins) |
| `scripts/tower_spec.py` | Pure-Python spec shared by build/export/audit: dimensions, names, Boolean/wedge, floors, stairs, roof, orb loop, lights, cameras, palette |
| `scripts/tower_kit.py` | Flat-shaded `MB` mesh builder, closed primitives, Principled material factory, transform helpers |
| `scripts/build_tower.py` | Deterministic factory-startup builder (geometry, live Booleans, clutter, animation, materials, studio, cameras, world) |
| `scripts/render_views.py` | Headless Cycles GPU renderer for `Cam_Hero`, `Cam_Wide` and the three floor cameras |
| `scripts/export_glb.py` | Headless GLB exporter (evaluated diorama + merged animation) with full read-back verification |
| `scripts/glb_io.py` | Shared minimal GLB parser used by the exporter and the audit |
| `scripts/check_scene.py` | Read-only audit of the saved artifacts; prints `AUDIT SUMMARY x/y checks passed`, exits 0 only when every check passes |

## The build

Modelling is in metres (1 Blender unit = 1 m). Axes: tower axis = +Z through the origin; the hero camera sits towards azimuth 280° (front = −Y, slightly to the right), the removed wedge spans azimuth 225° → 315° around −Y. Everything below is generated by `scripts/build_tower.py` from a factory-empty startup.

- **Tower shell (`Shell_Tower`).** Closed ring solid: 64-sided outer wall at R 1.000 m, inner wall at R 0.860 m (0.140 m wall), quad top and bottom rims at z = 3.000 and z = 0.000, built with shared vertices so the pre-cut mesh has every edge shared by exactly two faces (2,432 V / 7,296 E / 2,432 F, volume 2.4503 m³). Angular phase is offset half a facet (2.8125°) so both wedge planes cut mid-face instead of grazing vertical edges. The outer wall has 18 masonry courses (0.12 / 0.25 m bands) coloured in a running-bond pattern from four cool blue-violet stone tones (`Stone_Outer_A…D`), with dark string courses at z 0.875–1.125 and 1.875–2.125 and base/eave bands; the inner wall has 12 courses in two alternating plasters per floor (warm rose-sand library, periwinkle observatory, lavender study). A single live modifier `Cut_Wedge_90deg` (Boolean, `DIFFERENCE`, solver `EXACT`, operand `CUT_Wedge_90deg`, `material_mode = TRANSFER`) produces the evaluated shell: 1,900 V / 5,662 E / 1,864 F → 3,796 triangles, 1 component, 0 non-manifold edges, 0 non-manifold vertices, 0 inconsistent-orientation edges, volume 1.8377 m³. Cut faces and hatch walls take the warm sandstone `Section_Cut` material from the cutters via material transfer, giving the model-like cream cut edge.
- **Cutters (`Cutters` collection, hidden from viewport and render, wire display).** `CUT_Wedge_90deg`: closed pie-wedge prism, apex on the Z axis, 90.0° arc from 225° to 315° at R 2.20 m, z −0.60 → 3.60 (overshoots every surface: 0.60 m past the base, 0.20 m past the wall, 1.20 m past the outer wall radially). `CUT_Hatch_F2` / `CUT_Hatch_F3`: 40-sided closed cylinders R 0.340 m centred on the stair newel axis, z 0.94–1.16 and 1.94–2.16 (0.06 m overshoot past each slab face). All three are closed (0 non-manifold edges); every cutter is referenced live by the shell or a slab modifier.
- **Floor slabs (`Tower_Floors`).** Three closed 64-sided discs, R 0.865 m (tucked 5 mm into the inner wall), 0.100 m thick, shared-vertex base meshes: `Floor_Library_Slab` z 0.000–0.100 (modifier `Cut_Wedge_90deg`), `Floor_Observatory_Slab` z 1.000–1.100 and `Floor_Study_Slab` z 2.000–2.100 (modifiers `Cut_Wedge_90deg` → `Cut_Hatch_F2/F3`, both `DIFFERENCE` / `EXACT` / `TRANSFER`). Evaluated: library 102 V / 255 E / 53 F (200 tris, volume 0.1760 m³), observatory and study 184 V / 463 E / 95 F (368 tris, 0.1398 m³ each). Every evaluated slab edge is shared by exactly two faces (0 non-manifold); the combined shell + slabs cut tower has 0 non-manifold edges over 2,370 V / 6,843 E / 2,107 F (4 closed components).
- **Staircase (`Tower_Stairs`, 1,888 tris).** `Stair_Newel` (92 tris: turned walnut post R 0.036 from z 0.100 to 2.240, brass base collar, top collar and finial ball); `Stair_Treads` (672 tris: 24 closed wedge prisms, 0.028 m thick, inner radius 0.045 m, outer radius 0.325 m, 21.2° span, alternating oak/cherry tops over walnut sides, 22.5° per step → 540° over 24 treads, rise 0.083333 m, tops from z 0.18333 to 2.10000); `Stair_Balusters` (736 tris: one turned brass-and-oak baluster + tread-nose stud per tread at R 0.295, plus taller start/end posts with brass ball finials); `Stair_Handrail` (388 tris: a closed 4-sided cherry rail swept over 48 segments along the helix at R 0.295, z = tread top + 0.240). Every tread, baluster and rail vertex lies inside R 0.325 of the newel axis — strictly inside the R 0.340 hatches — and the column passes through both slab hatches with clearance (measured tread max 0.3250 m, handrail 0.3142 m, balusters 0.3252 m).
- **Roof (`Tower_Roof`, 960 tris).** `Roof_Core` (22 tris): closed 12-sided cone, base R 1.060 at z 2.900 (its flat underside is the top-floor soffit/ceiling, `Roof_Soffit`), apex z 4.040. `Roof_Tiles` (360 tris): 60 gore panels = **12 segments** × 5 overlapping rows, each panel 28.2° wide with two scalloped tile tips (6 tris per panel, 120 scallops), proud of the core by 0.050 m at the eave tapering to 0.018 m near the apex; even segments cycle amethyst/violet, odd segments plum/indigo. `Roof_Ribs` (192 tris): 12 raised triangular ridge ribs on the seams at 0°, 30°, … 330° (30.000° spacing measured). `Roof_Eave` (288 tris): 12-sided fascia ring R 1.170 (z 2.862–2.945), gold bead ring R 1.184 (z 2.840–2.864) and 12 gold octahedron studs at the seams; measured outer radius 1.196 m (overhang beyond R 1.000 wall). `Roof_Finial` (98 tris): gold collar, gold ball, brass neck, gold spire and an emissive 8-faced star tip; measured top z 4.504 m.
- **Rock base (`Base_Rock`, 283 tris).** A 16-sided faceted rock plinth, top ring z 0.000 (radius 1.02–1.30 m) carrying the tower foot, three irregular strata descending to a tip at z −0.640 m, four shoulder boulders and five faceted teal emissive crystals around the front.
- **Ground floor — library (`Floor1_Library`, 8 meshes, 4,381 tris).** `Lib_Bookcase_1/2/3` stand tangent to the inner wall at azimuth 0°, 45°, 90° (unit width 0.54, height 0.68, depth 0.17, four shelves; deterministic LCG clutter fills each shelf with upright books of ten palettes, occasional leaning books 10–17° and 2–3-book horizontal stacks, cream/gold spine labels; top clutter: teal orrery globe, potions, crystal cluster, books, candles). `Lib_Table` (0.44 × 0.28 m reading table, drawer + brass knob) carries an open violet tome with ink lines, two stacked books, a lit candle, an ink pot with quill, a scroll and a brass ring. `Lib_Armchair` (teal velvet with cream piping and pillow) faces the table. `Lib_Rug` is a four-ring red/gold round rug (R 0.305) under the table. `Lib_BookStacks` adds two floor stacks (five and three books) with a green potion and a third small pile. `Lib_Chandelier` hangs above the table from the observatory slab: iron chain, two hoops, six spoke arms, brass drip pans, six wax candles with warm flames (bottom z 0.822); `Light_Library_Warm` sits inside the ring at (0.20, 0.06, 0.905).
- **Middle floor — observatory (`Floor2_Observatory`, 7 meshes, 2,660 tris).** `Obs_FloorMedallion` (R 0.315 compass-star floor decal). `Obs_Telescope`: three mahogany tripod legs (brass shoes, brass spreader triangle), brass hub, yoke and pivot knobs, a 12-sided royal-blue barrel with three gold bands, flared objective bell with gold rim and recessed emissive cyan lens, dark focuser and brass eyepiece, and a small brass finder scope with two brackets; the tube points 29° above horizontal towards azimuth −65° (the cutaway). `Obs_Chart_Wall`: framed parchment (0.565 × 0.425 m, `Chart_Paper` softly emissive) with the seven-star Dipper constellation in emissive gold dots + cyan lines, crescent moon, dashed ecliptic ring, scattered stars and brass pins, with a scroll shelf below. `Obs_Chart_Table`: walnut/oak drafting table (rotated −15°) with a second parchment chart (gold compass rose ring, brass star points, cyan constellation, five stars), two scrolls, brass dividers and a blue-glass candle with blue flame. `Obs_Globe`: turned stand, teal 80-facet globe, gold equator, tilted brass meridian ring and six gold star markers. `Obs_StarLantern`: hanging 8-sided brass cap with ribs and a faceted emissive cyan-blue crystal (z 1.60–1.76) at (0.40, 0.02); `Light_Observatory_Blue` hangs just below it. `Obs_Clutter`: four-book floor stack, rolled scroll, scroll basket with three upright scrolls.
- **Top floor — study (`Floor3_Study`, 8 meshes incl. orb, 3,287 tris).** `Study_RuneInlay`: 270° concentric floor bands (r 0.150–0.426, clipped exactly at the wedge planes −45° → 225°) — navy field, violet ring, cyan ring, indigo field, violet rim and 28 alternating rune ticks. `Study_Dais`: two 12-sided drums (R 0.245 / 0.198) at (0.16, 0.06) with gold rim torus, glowing cyan ring, eight violet ticks. `Study_MagicRing`: horizontal gold torus R 0.175 at z 2.300, six alternating cyan/violet diamond studs, three brass arms with gold knuckles rising from the dais. `Study_Desk` at (0.44, 0.31): writing table with an open violet grimoire whose four lines per page glow cyan (`Emit_Grimoire_Rune`), ink pot + quill, two books, a lit warm candle. `Study_Bookcase` at azimuth 62° (three shelves of books, top potions in green/pink/amber, amber crystal cluster, candle). `Study_Banner` on the back-left wall (brass rod and gold finials, indigo swallowtail cloth with gold border, gold crescent moon carved by an offset indigo disc, five gold stars). `Study_Candles`: brass dish with three wax candles on the floor at (0.44, −0.05). **`Orb_Crystal` (144 tris, animated):** an 80-facet icosphere core (radius 0.132 m, z-scale 1.10) with facets cycling `Emit_Orb_Core` (cyan), `Emit_Orb_Mid` (azure) and `Emit_Orb_Deep` (blue-violet), plus 8 elongated octahedron shards on a tilted orbit (radius 0.185–0.205 m) alternating `Emit_Orb_Cyan` and `Emit_Orb_Violet`. Mesh origin is the orb centre; the object sits at (0.130, 0.060, 2.580) at frame 1. `Light_Orb_Glow` is parented to it at local (0, 0, −0.185) so it bobs with the orb.
- **Orb animation (frames 1–49, 24 fps).** `Orb_Crystal` (rotation mode XYZ) is keyed on every frame 1…49 for location and rotation_euler; all six fcurves are `LINEAR` with 49 keys. Height: z(f) = 2.580 + 0.025·sin(2π(f−1)/48) — amplitude 0.025 m, peak-to-peak **0.050 m**, top at frame 13 (2.605 m), bottom at frame 37 (2.555 m). Spin: one full turn about Z per loop, 7.5° per frame, keyed 0° → 352.5° → 0° at frame 49 so frame 49 reproduces frame 1 exactly for both location and rotation. Scene frame range 1–49 (48 intervals = 2.0 s). Action name `Orb_Bob_48f`.
- **Studio (`Studio`, never exported).** 7 lights total: 3 interior practicals + 4 exterior area lights (table below). Night world (`Night_World`): near-black indigo gradient (linear 0.0040–0.0050, 0.0030–0.0036, 0.013–0.016) at strength 0.55. `Studio_Stage`: dark navy 40 m-radius disc at z −0.66 (roughness 0.40, keeps soft warm/cool floor pools). `Studio_Halo_Backdrop`: camera-visible emission card 7.2 m behind the tower (30 m radius, radial gradient to the world colour at r 3.2 m, centred on (−1.15, 7.2, 1.95)) producing the soft violet night halo behind the roof; no shadows. Cycles: Metal GPU with CPU fallback, OpenImageDenoise GPU, adaptive 0.015, 128 samples, 9 max bounces, AgX view transform, look "AgX – Medium High Contrast", per-camera exposure (hero/wide 0.35, floor 0.40–0.45), opaque film.
- **Cameras.** `Cam_Hero` (PERSP 100 mm, 1200 × 1500, azimuth 280.0°, elevation 11.0°, auto-fit distance 15.217 m to 93 % fill, target (0, 0, 1.94)) — frames the whole tower from finial star (z 4.504) to rock tip (z −0.640) with the 90° opening centred; `Cam_Wide` (80 mm, 1600 × 1000, azimuth 262°, elevation 14°, distance ≈ 20.2 m); `Cam_Floor1_Library` / `Cam_Floor2_Observatory` / `Cam_Floor3_Study` (78 mm, 1200 × 1200, azimuths 279°/278°/281°, elevations 5°/4°/4°, auto-fit to each room's interior points at 88 % fill, distances 3.57 / 4.08 / 2.86 m).
- **Web export (`scripts/export_glb.py`).** Only the 37 `WizardTower` meshes are selected; live Boolean modifiers and the orb action are evaluated at export (`export_apply=True`, `ACTIVE_ACTIONS`, forced per-frame sampling, merged clip name `Orb_Bob_48f`, slide to zero). The exporter reads the GLB back from disk and verifies nodes, triangles, bounds, materials, clip timing, every channel and key (first == last, sine fit, 7.5°/key spin); `GLB_ALL_PASSED True`.

## Report

Every figure below was measured by `scripts/check_scene.py` from the saved artifacts — `scene.blend` evaluated through the dependency graph (frame 1, and frames 1–49 for the orb loop), `model.glb` read back from disk, `model.json`, `renders/*.png` pixels and `thumbnail.webp` headers. The full record is `assets/report.json`: **54 / 54 checks passed, 0 failed** (`AUDIT SUMMARY 54/54 checks passed`, exit code 0).

### Requested figures

| # | Requested figure | Measured in saved artifacts | Status |
| --- | --- | --- | --- |
| 1 | Low-poly cylindrical tower, outer radius 1.000 m, 3.000 m tall | Shell axis vertical (mesh identity transform). Pre-cut base: every outer-wall vertex at R **1.000000 m** (1,216 vertices), every inner-wall vertex at R **0.860000 m** (wall 0.140 m), z 0.000 → 3.000. Evaluated through the live Boolean: outer radius max **1.000000 m**, mean 0.999952, min 0.998796 (64-gon chord sagitta 0.001204 m = 0.12 %); z 0.000 → **3.000000 m** = **shell height 3.000 m to the eave / top of the wall**. Roof core sits on top: soffit 2.900 m (inside the wall top), cone apex 4.040 m, finial top **4.504 m**; rock base tip −0.640 m → **total height incl. roof + finial 5.144 m** (roof + finial above shell top 1.504 m) | **PASS** |
| 2 | Real Boolean cutaway removing a 90° wedge, live EXACT modifier, hidden cutter | `Shell_Tower` modifier stack = `[Cut_Wedge_90deg: BOOLEAN, DIFFERENCE, solver EXACT, operand CUT_Wedge_90deg, material_mode TRANSFER, viewport + render on]`. Base mesh data untouched (full 360°: max vertex gap 5.625°); evaluated shell has a **90.000° empty sector from 225.000° to 315.000°** (0 vertices inside). Cutter `CUT_Wedge_90deg` is a closed prism (24 V, 60 E, 14 F, volume 15.900 m³, apex at axis R 0.000, outer R 2.20, z −0.60 → 3.60) whose measured arc span = **90.000°**. All three slabs show the same 90.000° removed sector, 0 vertices inside. `Cutters` hidden from viewport and render, cutters wire display, all closed (wedge 0, hatches 0 non-manifold edges) | **PASS** |
| 3 | Non-manifold edge count of the tower shell after Boolean | Evaluated `Shell_Tower`: 1,900 V / 5,662 E / 1,864 F → 3,796 tris, 1 component; edge-face histogram `{2: 3762}` → **non-manifold edges = 0** (boundary 0, wire 0, >2 faces 0), non-manifold vertices 0, inconsistent-orientation edges 0, zero-length edges 0, volume 1.8377 m³. Pre-cut base shell closed: 0 non-manifold edges (2,432 V / 7,296 E / 2,432 F, volume 2.4503 m³). Slabs: 0 / 0 / 0 non-manifold edges; combined shell + slabs: **0 non-manifold edges** (6,843 E, 4 closed components) | **PASS** |
| 4 | Three interior floors, distinct heights, slabs cut back, clear heights | See floor table below: three 0.100 m slabs with bottoms at 0.000 / 1.000 / 2.000 and tops at **0.100 / 1.100 / 2.100 m**; clear heights **0.900 / 0.900 / 0.800 m** (the study's ceiling is the roof soffit at 2.900 m). Observatory & study slabs carry round Ø0.680 m hatches (measured hole radius 0.3392–0.3400 m about the newel); the library slab is the closed stair landing. Top-floor study band (2.100–2.900) sits below the roof eave/soffit (2.900 ≤ shell top 3.000) | **PASS** |
| 5 | Spiral ladder or stairs connecting the floors through slab openings | `Stair_Treads`: **24** closed tread islands, measured rise **0.083333 m** (min/max within 0.0002), angular step **22.5°** (mean, min/max within 0.05°), 540° wrap, treads from top z 0.18333 m to **2.10000 m**; newel base at z **0.100 m** (ground-floor top). Max radius from newel axis: treads 0.3250 m, handrail 0.3142 m, balusters 0.3252 m — all **inside the R 0.340 m hatch column**; 2 treads overlap the observatory slab band and 2 the study slab band in z; treads 672 tris, balusters 736, handrail 388, newel 92 (total 1,888) | **PASS** |
| 6 | Conical tiled roof of exactly 12 segments, eave trim, finial | `Roof_Tiles`: 360 triangles = 60 panels (6 tris each) = **12 occupied 30° sectors** × 5 rows × 2 scallops, zero faces straddling a sector boundary, exactly 30 triangles per sector; `Roof_Ribs`: **12** welded islands at 30.000° spacing; `Roof_Eave`: 288 tris (two 12-sided rings + 12 gold studs), outer radius **1.196 m** > shell R 1.000 (overhang); `Roof_Core`: closed 12-sided cone (0 non-manifold edges), base R 1.060 at z 2.900, apex **4.040 m**; `Roof_Finial` top **4.504 m** | **PASS** |
| 7 | Every floor has its own light source; report total number of lights | **Total LIGHT objects in the file = 7** = **3 interior point lights, one per floor** + **4 studio/exterior area lights**. All 7 lights live in `Studio` and are tagged `interior_light` / `studio_light` (plus `interior_floor`). Full table below. Interior lights sit inside their floor's clear-height band and inside R 0.41 m of the axis; studio lights sit 2.5–6.9 m from the axis | **PASS** |
| 8 | Orb bobs 0.05 m on a seamless 48-frame loop | Defined as **peak-to-peak 0.050 m** (amplitude ±0.025 m): z(f) = 2.580 + 0.025·sin(2π(f−1)/48) m. Sampled through the evaluated depsgraph on all 49 frames: max z **2.605 m** at frame 13, min z **2.555 m** at frame 37, **peak-to-peak 0.05000 m**, amplitude 0.02500 m, mean 2.580 m, max error vs the sine 1.1 × 10⁻⁷ m. Frame 49 vs frame 1: **location delta 0.0 m, rotation delta 0.0 rad** (XYZ + XY positions constant at 0.130, 0.060). Rotation: 360° per loop about Z, 7.5° per frame; both the depsgraph and the GLB keys confirm uniform 7.4999–7.5001°/step and first == last. 6 fcurves × 49 contiguous LINEAR keys on frames 1…49; 24 fps; 48 intervals = 2.0 s. GLB clip `Orb_Bob_48f`: 3 channels on `Orb_Crystal` (translation/rotation/scale), 49 LINEAR keys each, t 0 → 2.0 s, translation Y 2.555–2.605 m (first == last [0.13, 2.58, −0.06]), rotation first == last identity (|dot| = 1.0) | **PASS** |
| 9 | Total triangle count under 45,000 | Evaluated `WizardTower` tree at frame 1 (Booleans applied in evaluation, orb at rest pose): **18,191 triangles** (budget 45,000, 40.4 % used). Studio geometry is 292 triangles (stage 252, halo card 40) and excluded. **GLB read-back: 18,191 triangles** (unique = rendered; 36,287 split vertices), equal to the Blender count | **PASS** |

### Floors

| Floor | Slab object | Slab bottom z (m) | Slab top z (m) | Ceiling above | Clear height (m) | Wedge removed | Hatch about newel (−0.451, 0.164) | Furnishing summary |
| --- | --- | ---: | ---: | --- | ---: | ---: | --- | --- |
| Ground — library | `Floor_Library_Slab` | 0.000 | 0.100 | observatory slab bottom z 1.000 | **0.900** | 90.000° | none — closed stair landing (min distance to newel axis 0.385 m) | 3 bookcases with 12 shelf rows of books/stacks, reading table + open tome, teal armchair, rug, floor stacks, 6-candle chandelier |
| Middle — observatory | `Floor_Observatory_Slab` | 1.000 | 1.100 | study slab bottom z 2.000 | **0.900** | 90.000° | 82 boundary vertices, hole radius 0.3392–0.3400 m | tripod telescope, framed wall star chart, drafting table + chart, celestial globe, hanging star lantern, compass medallion, scrolls |
| Top — study | `Floor_Study_Slab` | 2.000 | 2.100 | roof soffit z 2.900 | **0.800** | 90.000° | 82 boundary vertices, hole radius 0.3392–0.3400 m | levitating faceted orb + 8 shards over magic ring and rune dais, 270° rune inlay, crescent banner, bookcase + potions, writing desk + glowing grimoire, candles |

Hatch radius is R 0.3400 m nominal; measured hole vertices span 0.3392–0.3400 m (chordal 40-gon), and the minimum distance from the newel axis to any slab vertex is 0.3392 m on both upper slabs.

### Lights (all 7 LIGHT objects in the file)

| # | Object | Type | Role | Floor assignment | Location (x, y, z) m at frame 1 | Colour | Power | Notes |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `Light_Library_Warm` | POINT | interior practical | ground — library (z 0.10–1.00) | (0.200, 0.060, 0.905) | `#FFAE52` warm | 40 W | inside the six-candle chandelier ring, 0.955 m off axis |
| 2 | `Light_Observatory_Blue` | POINT | interior practical | middle — observatory (z 1.10–2.00) | (0.400, 0.020, 1.545) | `#4FA8FF` cool blue | 15 W | just below the hanging star-lantern crystal |
| 3 | `Light_Orb_Glow` | POINT | interior practical | top — study (z 2.10–2.90) | (0.130, 0.060, 2.395) | `#7F80FF` blue-violet | 18 W | parented to `Orb_Crystal`, local offset (0, 0, −0.185) → follows every frame (measured 2.370–2.420 m) |
| 4 | `Light_Studio_Key` | AREA (disc 3.2 m) | studio exterior | exterior | (−4.500, −5.200, 5.600) → aim (0, 0, 1.9) | `#A9B8FF` cool blue-white | 155 W | moonlit modelling on roof/left wall |
| 5 | `Light_Studio_Fill` | AREA (disc 2.6 m) | studio exterior | exterior | (4.800, −4.600, 2.200) → aim (0, 0, 1.5) | `#C3A2FF` violet | 36 W | soft right-front fill |
| 6 | `Light_Studio_Rim` | AREA (disc 2.2 m) | studio exterior | exterior | (3.400, 4.200, 4.600) → aim (0, 0, 2.8) | `#FF9A6E` warm peach | 340 W | warm rim on roof/right wall + warm floor pool bottom-right |
| 7 | `Light_Studio_Top` | AREA (disc 2.2 m) | studio exterior | exterior | (0.600, −2.400, 6.600) → aim (0, 0, 3.2) | `#D6C8FF` pale lilac | 95 W | top-down roof sheen |

Interior glows also come from **21 emissive materials** (no extra LIGHT objects), all opaque Principled colours with emission strength as listed: `Chart_Paper` 0.32, `Emit_Candle_Wax` 0.5, `Emit_Chart_Line` 2.4, `Emit_Crystal_Teal` 3.0, `Emit_Flame_Blue` 10.0, `Emit_Flame_Warm` 9.0, `Emit_Grimoire_Rune` 3.0, `Emit_Lens_Cyan` 2.5, `Emit_Orb_Core` 2.7, `Emit_Orb_Cyan` 3.2, `Emit_Orb_Deep` 3.0, `Emit_Orb_Mid` 2.3, `Emit_Orb_Violet` 3.6, `Emit_Potion_Amber` 2.0, `Emit_Potion_Green` 2.2, `Emit_Potion_Pink` 2.2, `Emit_Rune_Cyan` 3.5, `Emit_Rune_Violet` 3.5, `Emit_StarLantern` 2.3, `Emit_Star_Gold` 4.0, `Emit_Star_Tip` 4.5.

### Orb loop samples (frames 1–49, 24 fps; full 49-frame table in `assets/report.json → orb.frames`)

| Frame | 1 | 7 | 13 (top) | 19 | 25 | 31 | 37 (bottom) | 43 | 49 (= 1) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Orb centre z (m) | 2.58000 | 2.59768 | **2.60500** | 2.59768 | 2.58000 | 2.56232 | **2.55500** | 2.56232 | 2.58000 |
| Δz from rest (m) | 0.00000 | +0.01768 | **+0.02500** | +0.01768 | 0.00000 | −0.01768 | **−0.02500** | −0.01768 | 0.00000 |
| Spin about Z (deg) | 0.0 | 45.0 | 90.0 | 135.0 | 180.0 | 225.0 | 270.0 | 315.0 | 0.0 (= 360°) |
| `Light_Orb_Glow` z (m) | 2.39500 | 2.41268 | 2.42000 | 2.41268 | 2.39500 | 2.37732 | 2.37000 | 2.37732 | 2.39500 |

### Triangles by group (evaluated `WizardTower`, frame 1)

| Group | Collection | Meshes | Triangles |
| --- | --- | ---: | ---: |
| Shell | `Tower_Shell` | 1 | 3,796 |
| Floors | `Tower_Floors` | 3 | 936 (200 + 368 + 368) |
| Stairs | `Tower_Stairs` | 4 | 1,888 (newel 92, treads 672, balusters 736, handrail 388) |
| Roof | `Tower_Roof` | 5 | 960 (core 22, tiles 360, ribs 192, eave 288, finial 98) |
| Rock base | `Base_Rock` | 1 | 283 |
| Library | `Floor1_Library` | 8 | 4,381 |
| Observatory | `Floor2_Observatory` | 7 | 2,660 |
| Study (incl. orb 144) | `Floor3_Study` | 8 | 3,287 |
| **Total** | `WizardTower` | **37** | **18,191** |

Excluded from the diorama budget: `Studio` geometry 292 tris (`Studio_Stage` 252, `Studio_Halo_Backdrop` 40).

### GLB read-back (`model.glb`, 1,104,072 bytes / 1.053 MiB)

- **Container:** glTF 2.0 binary, generator `Khronos glTF Blender I/O v5.3.43`, one embedded BIN buffer (952,680 bytes), no external URIs; extensions used `["KHR_materials_emissive_strength"]`, none required.
- **Structure:** 37 nodes (all mesh nodes, names match the 37 diorama meshes), 37 meshes, 242 primitives, 79 materials, 0 textures/images/skins/cameras/punctual lights; attributes `POSITION` + `NORMAL` only.
- **Triangles:** rendered 18,191 = unique mesh 18,191 = Blender evaluated 18,191 (< 45,000); 36,287 vertices after flat-shading splits.
- **Bounds (glTF Y-up, metres):** min (−1.2750, −0.6400, −1.2346), max (1.3398, 4.5040, 1.3532) → 2.615 × **5.144** × 2.588 m; glTF Y = Blender Z, so height above the rock tip matches the .blend exactly. Horizontal spread beyond the R 1.0 shell is the roof eave (1.196), base rock (≈1.5), rim-light-independent diorama parts (max radius 1.521 m on the rock shoulder/crystals).
- **Materials:** 79 (all `doubleSided: true`, `alphaMode OPAQUE` — none BLEND/MASK, no transmission, no textures); 21 emissive materials exported with `emissiveFactor` (+ `KHR_materials_emissive_strength` where strength ≠ 1): `Chart_Paper`, `Emit_Candle_Wax`, `Emit_Chart_Line`, `Emit_Crystal_Teal`, `Emit_Flame_Blue`, `Emit_Flame_Warm`, `Emit_Grimoire_Rune`, `Emit_Lens_Cyan`, `Emit_Orb_Core`, `Emit_Orb_Cyan`, `Emit_Orb_Deep`, `Emit_Orb_Mid`, `Emit_Orb_Violet`, `Emit_Potion_Amber`, `Emit_Potion_Green`, `Emit_Potion_Pink`, `Emit_Rune_Cyan`, `Emit_Rune_Violet`, `Emit_StarLantern`, `Emit_Star_Gold`, `Emit_Star_Tip`. Non-emissive architecture, wood, cloth, rock and books stay ordinary metallic-roughness PBR.
- **Animation:** 1 clip `Orb_Bob_48f`, duration 2.000 s starting at t = 0, 3 channels all targeting `Orb_Crystal`: `translation` (49 LINEAR keys; [0.13, 2.555–2.605, −0.06]; first == last [0.13, 2.58, −0.06], delta 0.0; max sine error 1.1 × 10⁻⁷ m), `rotation` (49 LINEAR keys; 7.5°/key about the vertical axis; first == last identity quaternion, |dot| = 1.0), `scale` (49 keys, constant [1, 1, 1]). Frame 49 duplicates frame 1, so looping the clip is seamless.
- **No real lights in the GLB** (glTF export skips Blender lights): interior readability in Model Room relies on the 21 emissive materials, self-lit glow geometry and the viewer bloom/exposure settings below.

### Manifest, card and renders

- `model.json`: title **"The Cutaway Spire"**, description **263 characters** (limit 200–320), tags `["Low-poly diorama", "Wizard tower", "Cutaway", "Animated", "Emissive"]`, shape `tall`, accent `#9B7BFF`, viewer `{defaultView: "hero", exposure: 1.12, bloom: 0.42, bloomThreshold: 0.8, environmentIntensity: 0.72, heroDirection: [0.1705, 0.1908, 0.9667]}`. Only allowed viewer keys are used; `heroDirection` equals the measured `Cam_Hero` direction mapped to glTF (dot = 1.000000).
- **Renders:** `renders/hero.png` 1200 × 1500 (1,801,183 bytes), `floor1_library.png` 1200 × 1200, `floor2_observatory.png` 1200 × 1200, `floor3_study.png` 1200 × 1200, `wide.png` 1600 × 1000; all Cycles GPU 128 spp. `thumbnail.webp` 1200 × 1500, 88,112 bytes (from `renders/hero.png`).
- **Hero pixel statistics (encoded sRGB, measured from the PNG):** mean luma 0.1084, median 0.0536, lit fraction (luma > 0.12) **0.2918**, colour fraction (saturation > 0.12) **0.4372**, p99 luma 0.7211, max channel 1.0; top corners dark indigo (≈ 0.005, 0.007, 0.046), bottom-right warm rim pool (0.242, 0.108, 0.076) — a bright, colourful tower on a dark violet night field, not murky.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only (via CLI, never saves) and measures every figure through the dependency graph; it also parses `model.glb` independently with `scripts/glb_io.py`. Result on the shipped artifacts: **54 / 54 checks passed, 0 failed** (`AUDIT SUMMARY 54/54 checks passed`, exit code 0). The pipeline was re-run from an unrelated working directory (`…/opencode/wiz/run`) to confirm every script resolves paths from its own location.

- **Shell & Boolean:** 12 checks (6 shell, 6 cutaway) — closed pre-cut solid, exact 1.000 / 0.860 / 3.000 dimensions, live Exact Difference modifier, untouched base data, closed 90.0° wedge cutter in a hidden collection, measured 90.000° removed sector on evaluated shell and all three slabs.
- **Manifold:** 3 checks — shell 0, slabs 0 each, combined 0 non-manifold edges (plus non-manifold vertices 0, orientation 0).
- **Floors & stairs:** 5 + 3 checks — slab z ranges, clear heights 0.900 / 0.900 / 0.800, hatches, 24 tread islands with 0.083333 m rise & 22.5° steps, span 0.100 → 2.100 m, containment inside the R 0.340 m hatch column.
- **Roof:** 4 checks — 12 occupied 30° sectors with exactly 30 triangles each, 60 panels, 12 ribs at 30° spacing, closed core, eave overhang, finial top 4.504 m.
- **Lights:** 4 checks — 7 LIGHT objects total (3 interior + 4 studio), one interior point light per floor inside its clear band, studio lights outside R 1.5 m, orb light parented to the orb.
- **Orb loop:** 5 checks — 49-frame depsgraph sampling against the sine, exact 0.0500 m peak-to-peak, exact frame-1/frame-49 seam, 6 fcurves × 49 LINEAR keys, uniform 7.5°/frame spin, light following.
- **Triangles & materials:** 2 + 1 checks — 18,191 < 45,000, bounds, 79 opaque texture-free Principled materials with 21 emissives.
- **GLB:** 6 checks — container/structure, triangle equality, clip name/keys/interpolation/duration/targets, orb Y-bob 0.0500 m + sine fit + first==last, materials, bounds; plus `assets/glb_report.json` all-passed.
- **Manifest, cameras, renders:** 2 + 2 + 4 checks — description length & viewer keys, heroDirection dot 1.0, camera presets, PNG/WebP dimensions, hero brightness/colour statistics.

Model Room verified on the fresh production build on port 4173 with Ardia (session `tower-verify`): the coordinator re-ran `check_scene.py` against the saved scene (**54 passed, 0 failed, exit 0**). **The Cutaway Spire** is fourth in the gallery, centre card of the packed row-2 fantasy tall trio (*Sakura Summit Shrine · The Cutaway Spire · The Verdant Crucible*): 469 × 676 px card at x = 830, thumbnail loaded (`1200 × 1500`, `1.1 MB` label). `/models/wizard-tower-cutaway` reaches `main.viewer-page[aria-busy="false"]` in **547 ms** with one live WebGL canvas, no error text, and the 290-character placard bottom-left clear of the tower. The default hero view shows the 90° cutaway facing the camera with all three floors readable on the dark stage — warm orange library bookcases at the bottom, the tripod telescope and glowing star chart on the middle floor, the cyan-violet orb over its brass ring and rune dais at the top — under the 12-segment violet tiled cone and gold star finial. Three screenshots 1.5 s apart differ (MD5 `b9d160c1…`, `22c1b99a…`, `2f577afa…`), confirming the orb-bob clip plays. As expected, Blender lights do not export; the stage render is cooler than the Cycles hero but all three floors read clearly at exposure 1.12 with bloom 0.42.

## Rebuild

Run from any folder (paths resolve from the scripts' own location). Override `BLENDER` if Blender lives elsewhere.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
P="/Users/zacong/Developer/sandbox/3d-blender/wizard-tower-cutaway"

# 1. Rebuild scene.blend + model.json + assets/build_report.json from factory startup
"$BLENDER" -b --factory-startup --python "$P/scripts/build_tower.py"

# 2. Render the hero, wide and three floor stills into renders/ (optional: cams, scale, samples, out_dir)
"$BLENDER" -b "$P/scene.blend" --python "$P/scripts/render_views.py" -- hero,wide,floor1,floor2,floor3 1.0 128

# 3. Export model.glb with read-back verification (writes assets/glb_report.json)
"$BLENDER" -b "$P/scene.blend" --python "$P/scripts/export_glb.py"

# 4. Refresh the gallery card from the hero render
cwebp -quiet -q 90 -m 6 "$P/renders/hero.png" -o "$P/thumbnail.webp"

# 5. Read-only audit of every requested figure (writes assets/report.json, exits 0 only if all pass)
"$BLENDER" -b "$P/scene.blend" --python "$P/scripts/check_scene.py"
```

`render_views.py` also accepts aliases `hero`, `wide`, `floor1`, `floor2`, `floor3` and an optional output folder as its fourth argument. Quick look-dev test: `… -- hero 0.5 24 /tmp/wiz`.

## Layout

```text
wizard-tower-cutaway/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── assets/{report.json, glb_report.json, build_report.json}
├── renders/{hero.png, floor1_library.png, floor2_observatory.png, floor3_study.png, wide.png}
└── scripts/
    ├── tower_spec.py
    ├── tower_kit.py
    ├── glb_io.py
    ├── build_tower.py
    ├── render_views.py
    ├── export_glb.py
    └── check_scene.py
```

## Suggested Model Room settings

- `shape`: `tall` (4:5 card); `defaultView`: `"hero"`; `exposure`: **1.12**; `bloom`: **0.42**; `bloomThreshold`: **0.80**; `environmentIntensity`: **0.72**; `heroDirection`: **[0.1705, 0.1908, 0.9667]** (unit direction from the look-at point towards the camera in glTF/Three axes: azimuth 280°, elevation 11°, reproducing `Cam_Hero`). Accent `#9B7BFF` (amethyst).
- The GLB's brightest materials are the emissives (flames, orb, star lantern, runes, star charts, crystals): with bloom 0.42 / threshold 0.8 they should glow softly while the architectural blues/violets and warm books stay exposed by the 1.12 exposure and 0.72 environment.
- Gallery placement suggestion: a **tall** card in the first three rows beside other portrait pieces (for example near `The Verdant Crucible` / `The Rusted Cask`), as a bright night-coloured feature with strong warm-vs-cool contrast on the light gallery page; keep the two protected slots (`malaysian-mahjong`, `illuminated-santa`) last.

## Caveats (stated plainly)

- **Outer radius 1.000 m is the circumscribed radius of a 64-sided polygon.** Every pre-cut outer-wall vertex is exactly at R 1.0000; flat chords sag inward by at most 0.001204 m, including the new vertices created where the wedge planes cross the wall faces (min outer radius 0.9988) — 0.12 % under nominal. The measured height is exactly 3.0000 m and the 3.000 m refers to the cylindrical wall / eave top; the roof cone and finial rise above it (apex 4.040, star tip 4.504), and the decorative rock base drops to −0.640, so the **total** diorama height is 5.144 m.
- **"Three floor slabs with openings" reading:** the observatory and study slabs have real Boolean-cut round hatches (R 0.340 m) through which the staircase rises; the library slab is a closed solid used as the stair's ground landing (no hole beneath it). All three slabs are wedge-cut back by the same 90° cutter.
- **The 3.000 m shell is intentionally hollow (R 0.86 inner wall)** so the rooms and slabs sit inside; only the shell, slabs, cutters and roof core are required to be closed manifolds, and all of them measure 0 non-manifold edges. Furniture, the staircase and the roof tiles are low-poly open/flat-shaded assemblies (double-sided in glTF and Cycles), not closed solids, and are not part of the manifold figure.
- **Top-floor clear height is 0.800 m** (not 0.900 m) because the study's ceiling is the flat underside of the roof core at z 2.900 m; the library and observatory clear heights are 0.900 m each. The whole tower is a stylised 1:1-scale miniature (furniture is about one-third real-world size).
- **Lights in the .blend only:** the GLB carries no punctual lights (glTF export omits Blender lights); the 3 interior point lights + 4 studio area lights exist in `scene.blend` and drive the Cycles renders. Model Room readability comes from the 21 emissive materials plus the suggested exposure/bloom/environment settings.
- **Studio extras are render-only and excluded from the tower budget:** `Studio_Stage` (252 tris), `Studio_Halo_Backdrop` emission card (40 tris), `Night_World`, 7 lights and 5 cameras are in the `Studio` collection and are never exported. The halo card is tuned for the hero and wide cameras; from very low or extreme side views its glow stays a flat night tone.
- **Per-floor close-ups are 1200 × 1200** and auto-framed on each room's interior; narrow slivers of the adjacent slabs/rooms appear at the top or bottom edges (the library still includes the observatory slab underside, the observatory still includes part of the study ring and library chandelier, the study still includes the eave underside). They are meant to document each floor's furnishings, while `hero.png` and `wide.png` show the full tower.
- **Floor 3 bookcase/desk placement** is tuned for the hero camera at azimuth 280°: from straight-on (azimuth 270°) the right-hand wall furnishings are more foreshortened but still visible through the 90° opening.
- **No textures anywhere:** all 79 materials are flat Principled colours (21 with emission); wood grain, book titles and constellation detail are geometry, not image maps. `model.glb` has 0 images/textures; the only glTF extension used is `KHR_materials_emissive_strength`.
- **Renders are 128 spp Cycles GPU with OpenImageDenoise** and AgX "Medium High Contrast"; thin emissive lines (star-chart constellations, rune ticks, spine labels) are intentionally crisp geometric strokes and can shimmer slightly at very small thumbnail sizes — `thumbnail.webp` is 1200 × 1500 and downscales cleanly to the 4-column tall card.

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `0.88`, saturation `0.08`, bloom `0.36` at threshold `2.0`, environment `0.15`.
- Fill: ambient `#01020c` at intensity `0.55`.
- Lights: 0 directional, 4 soft spot and 3 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges plus a radial glow.
