# The Sunken Hoard

A low-poly underwater diorama built procedurally in Blender 5.3: a 2.5 m hexagonal seabed slab in faceted warm sand, and on it a storm-broken wooden galleon lying heeled at exactly 20.0°, its bow half-swallowed by a sand dune, its stern severed and raised with bare ribs spanning the break. Beside the glowing stern gallery an open treasure chest spills golden light across a sandy dune — 72 instanced gold coins, cut gems and a tipped goblet. Ten coral clusters in reds, pinks, oranges and purples ring the rim, nine ribbon kelp strands sway at the back, and fifteen orange fish circle the wreck in a closed loop. Depth comes from a six-stop blue-green gradient world plus a real Principled Volume haze in the `.blend`; the whole diorama is lit by exactly ONE light, a caustic-style spot from above whose node tree projects two Noise Textures through a ColorRamp into Emission. Kelp sway and fish schooling loop seamlessly over 96 frames (4.0 s at 24 fps). Every mesh, material, world node, light node, camera, keyframe and render is generated from code.

![The Sunken Hoard](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 682,988 bytes (0.651 MB), 132 nodes / 45 meshes / 84 materials, 0 images / 0 textures, 14,250 rendered triangles (7,976 unique-mesh), one clip `OceanLoop_96f` (72 channels = 24 targets × TRS, 97 LINEAR keys, 0.000–4.000 s) |
| `scene.blend` | Editable Blender source (512 KB): `SunkenHoard` (seabed, wreck, treasure, coins, corals, kelp, fish, FX) and the render-only `Studio` collection (`Ocean_Volume` haze, single `Caustic_Light`, four cameras), world `Ocean_World` |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still, frame 1, `Cam_Hero` 80 mm |
| `renders/detail.png` | 1600 × 1000 close-up on the open chest, coin spill, broken stern and sails, `Cam_Detail` 58 mm |
| `renders/top.png` | 1600 × 1000 orthographic plan showing the hex slab and the fish loop, `Cam_Top` |
| `renders/frame48.png` | 1600 × 1000 mid-loop still (frame 48) from `Cam_Hero` — kelp and fish have moved a quarter turn |
| `renders/caustics.png` | 1600 × 1000 high three-quarter view (frame 12) showing the caustic light pools and the emissive caustic web |
| `model.json` · `thumbnail.webp` | Gallery manifest (301-character description, `wide`, accent `#F2C14E`, viewer overrides) and 1600 × 1000 WebP card from the hero |
| `assets/build_report.json` | Build census: triangle groups, camera positions, previews |
| `assets/glb_report.json` | GLB read-back: counts, instancing, clip timing, per-channel spans, materials |
| `assets/report.json` | Full independent audit (47 checks with measured values and PASS/FAIL status) |
| `scripts/scene_spec.py` | Pure-Python spec shared by builder and audit: palette, analytic sand surface, wreck pose, chest/coin layout, fish path, kelp sway |
| `scripts/build_sunken_shipwreck.py` | Procedural builder: all geometry, materials, world, haze, single light, cameras, keyframes; saves `scene.blend` |
| `scripts/render_views.py` | Headless Cycles GPU renderer for the named cameras (`@frame`, `:name` tokens) |
| `scripts/export_glb.py` | Exports `SunkenHoard` only, merges all actions into `OceanLoop_96f`, reads the GLB back and verifies it |
| `scripts/check_scene.py` | Read-only audit of `scene.blend` + `model.glb` + outputs; writes `assets/report.json`; exit 0 only if every check passes |

## The build

- **Seabed slab (`Seabed_Slab`, 468 tris; `Seabed_Decor` 152, `Wreck_Anchor` 152, `Wreck_Debris` 72):** regular hexagon with vertex radius exactly 1.25 m — circumscribed diameter 2.500 m across corners, 2.16506 m across flats (inradius 1.08253 m), six boundary corners at 0°/60°/…/300°. The faceted sand top is 216 triangles on a 6-ring hex lattice (91 interior vertices, jittered except scaled hex corners) sampled directly from `scene_spec.sand_height(x, y)`: gentle sine dunes, a bow mound peaking at z = 0.1393 m, a low coin dune (relief 0.025 m), a pressed chest seat, kelp-bed swell and faint diagonal ripples, faded to the rim. Five sand materials (`Sand_Cream`, `Sand_Gold`, `Sand_Warm`, `Sand_Shade`, `Sand_Wet`) are assigned per facet by height and hash. The rim is three faceted strata (z = 0 → −0.078 → −0.195 → −0.340 m, 216 tris) in wet-sand/terracotta/plum/slate/teal barnacle tones with a dark bottom cap (36 tris); slab thickness 0.340 m, top rim at z = 0.000 m. Around it: boulders, shells, two starfish, an iron anchor, and loose planks near the break.
- **Broken hull (`Wreck_Root` + 7 mesh parts, 2,652 tris):** one rigid empty `Wreck_Root` at (0.035, 0.035, 0.208) m with Euler XYZ (roll −16.119°, trim/pitch +12.000°, yaw 167.000°), so hull-local +Z (deck normal) makes **20.000°** with world +Z (cos 20° = cos 12°·cos 20°−…, i.e. `cos(tilt) = cos(trim)·cos(roll)`); all 7 child meshes inherit the same 20.000°. The model is authored in design units and scaled 1.22.
  - `Wreck_Hull`: planked skin in 5 strakes × 2 sides from bow (stem at +0.50) to a jagged main break at −0.30…−0.215, plus a separate severed stern piece shifted (−0.085, +0.03, −0.045) with its own jagged front edge: **0.1586 m break gap**; a five-cell hole is cut through the camera-facing strakes at midship; transom plate with gold top trim.
  - `Wreck_Ribs`: 9 U-shaped frames (4 main, 2 exposed across the break with proud broken tips, 3 in the stern) — **3 frames stand exposed at the break**.
  - `Wreck_Deck`: 10 strake planks (two broken over the hold opening), deck beams, dark hold floor and bulkhead, raised quarterdeck planks and poop step.
  - `Wreck_Rails`: gunwale cap beams, 4-post main railing, quarterdeck rails, transom gallery rail, hanging stern lantern (warm emissive core in an iron cage).
  - `Wreck_Portholes`: 8 brass-ringed octagonal portholes with dark glass + two gold-framed, warm-glowing stern gallery windows.
  - `Wreck_Masts`: bowsprit and stem post, raked two-section main mast (top at 0.64 design ≈ 1.02 m world) with splintered top, broken yard, a five-column tattered canvas sail, foremast stump, short mizzen with yard and rag, and five thin rigging lines.
  - `Wreck_Splinters`: chunky raw-wood spikes around the hull hole and break edges.
  - 23 wreck materials (12 wood tones incl. moss and barnacle patina, `Wood_Raw`, `Sail_Canvas/Shadow`, `Metal_Brass/Iron`, `Gold_Trim`, `Porthole_Glass`, `Window_Glow`, `Lantern_Warm`).
- **Bow burial:** the dune centred at (−0.52, 0.135) raises the sand to z = 0.1393 m (relief 0.0866 m above a 0.45 m ring). Of the 33 unique hull vertices in the bow zone (hull-local x ≥ 0.30 design = forward 0.244 m of the 1.41 m hull), **15 sit below the analytic sand surface = 45.5 % buried** (mean depth 0.0468 m, max 0.119 m); the remaining bow planks and the bowsprit emerge from the dune.
- **Treasure (`Chest_Root` + `Chest_Base` 336, `Chest_Lid` 278, `Chest_Trim` 132, `Chest_GoldHeap` 93 tris; scale 1.24):** chest at (0.60, −0.43) m yaw −112°, seated 8 mm into the sand. Plank walls with corner posts, feet, raised red belly band and dark plank strips, gold/iron corner brackets, side handles, studded front straps, a brass-gold lock plate with keyhole and dark hasp; the arched, thick-shelled lid is hinged at the rear top edge and held **108.0° open** with a gold centre band, two iron bands and a hanging hasp. A faceted gold heap brims inside.
- **Coins (72 linked duplicates sharing `Coin_SourceMesh`, 72 tris each = 5,184 realized tris):** a 12-sided 62 mm coin (radius 0.031 m, 6.8 mm thick) with raised inner face and bevelled rim in `Gold_Coin` / `Gold_Goblet`. `Coin_01..Coin_72` all reference the single mesh datablock. Deterministic layout: 12 coins heaped in the chest (3 teetering on the front lip), 26 tumbling down a Bézier stream from the lip to the dune, 34 scattered across the landing dune. Mean height drops from 0.2745 m (chest coins) to 0.0614 m (scatter) = **0.2131 m drop**; horizontal reach 0.5843 m from the chest centre; every coin inside the hexagon and at least 4.0 mm above the sand. Also `Treasure_Gems` (7 octahedral gems in ruby, emerald, sapphire, amethyst) and `Treasure_Goblet` (116-tri gold goblet tipped on the dune).
- **Corals (10 clusters, 2,306 tris):** `Coral_01..10` — three staghorn (red, rose, violet; 336 tris each), two ridged brain domes (salmon, amber; 100 each), three organ-pipe tube clusters with hollow rims (orange, magenta, purple; 240 each) and two planar sea fans (orchid, coral pink; 189 each), scaled 1.03–1.21 and seated on the analytic sand height around rim and wreck. 21 coral materials cover reds, pinks, oranges, purples and pale tips.
- **Kelp (9 strands, 562 tris):** `Kelp_01..09`, heights 0.59–0.86 m, each a creased 3-vertex-wide ribbon blade with 7 segments (8 rows) plus one or two shorter side blades (5–6 segments), twisted and tapered, three-tone gradient from deep teal-green through green to lime tips. Every strand has its own frame-sampled sway: Euler XYZ keys on every frame 1–97 with periodic sines (base X/Y amplitudes 3.8–6.3°, harmonics), peak evaluated rotation 8.36–13.54° from frame 1.
- **Fish school (15 instances sharing `Fish_SourceMesh`, 83 tris each = 1,245 realized tris):** `Fish_01..15` share one low-poly fish mesh (six-sided lofted body, tangerine back, cream belly, forked yellow tail, dorsal/anal/pectoral fins, dark eyes), with per-instance scale 0.98–1.39. `scene_spec.fish_pose` maps each fish to a closed, tilted, harmonic-wobbled 3D loop around and over the wreck (a ≈ 0.80 m, b ≈ 0.64 m, z ≈ 0.48–0.93 m) with its own phase, lane offset (±0.10 m), bob and scale. Each fish's location and quaternion heading are keyed on every frame 1–97; nose +X follows the path tangent (max heading error 8.14° across 15 × 95 frames). Loop path length 4.29–5.36 m, enclosed XY area 1.18–2.08 m²; closest approach to any wreck/chest/coral/kelp surface 0.092 m (`Fish_07` grazing `Kelp_01` at frame 9).
- **Depth & world (`Ocean_World`, `Ocean_Volume`):** the world node tree is Texture Coordinate → Separate XYZ → Map Range → ColorRamp with six blue-green stops `#020A14 → #041C2B → #083848 → #0E5E73 → #17879B → #38C2CC`, feeding two Background nodes mixed by Light Path “Is Camera Ray”: 0.50 for scene lighting, 1.35 for the visible teal water column. A render-only Studio box `Ocean_Volume` (13 × 13 × 7 m) carries `Ocean_Haze` = Principled Volume (colour `#A9E4EE`, density 0.0085, anisotropy 0.42) wired to Material Output Volume for real scatter haze and soft light-shaft glow. View transform Khronos PBR Neutral, exposure 0.02 (hero/detail), Cycles Metal GPU with CPU fallback, 128 samples, OpenImageDenoise.
- **Single caustic light (`Caustic_Light`, the only LIGHT object):** a Spot at (0.88, −1.05, 3.40) m aimed at (0.0, 0.03, 0.12), 64° cone, 0.42 blend, 2560 W, 0.03 m soft size. Its light-data node tree (Blender light nodes): Texture Coordinate “Normal” → Mapping (scale 1/1/0.62, rotated) → two Noise Textures (3D, scales 1.55 and 4.3, distortion 1.35/2.1) → Math multiply 0.58/0.42 → Add → ColorRamp `#2E7A92 → #8FD9E4 → #FFEFD2 → #FFF8E6` → Emission Color → Light Output. The noise gobo becomes dappled caustic-style light pools on sand, wreck and kelp. There are no fill lights, suns, point lights or emissive studio planes; ambient comes only from the world.
- **GLB depth/caustic approximation (no volumes, no textures, no lights):** `FX_CausticVeil` (324 tris) is an emissive caustic web of 14 wavy ribbons whose every vertex sits exactly **8.0 mm above the analytic sand** (no z-fighting), in `FX_CausticGlow` (emissive teal, alpha 0.37, `alphaMode: BLEND`); `FX_LightShaft_01..05` are five crossed translucent emissive ribbons (`FX_Shaft`, alpha 0.045, BLEND) rising behind the wreck; `FX_Bubbles` adds nine bubble octahedra. In the `.blend` these also render (shadows disabled); in the Model Room they reproduce the caustic shimmer and slanting god rays with 484 triangles.
- **Cameras:** `Cam_Hero` 80 mm at (2.826, −7.385, 3.569) m, 1600 × 1000, direction (0.38, −1.0, 0.44) with a 0.945 perspective-tightened fit; `Cam_Detail` 58 mm at (2.041, −3.613, 1.691) m; `Cam_Top` orthographic (ortho scale 3.72) looking straight down; `Cam_Caustics` 45 mm high three-quarter view (frame 12). `heroDirection` in `model.json` is `[0.33, 0.38, 0.865]` (cosine 0.999999 vs the glTF-mapped camera direction).

## Report

Every requested figure below is measured from the saved artifacts by `scripts/check_scene.py`; the complete 47-check ledger is in `assets/report.json`.

| Requested figure | Measured from saved artifacts | Status |
| --- | --- | --- |
| Hexagonal seabed slab, circumscribed diameter 2.5 m | 6 top-rim corners on radius **1.2500 m** at 0°/60°/…/300° (36 boundary vertices); across corners **2.500 m**; across flats **2.1651 m** (inradius 1.0825 m); thickness **0.340 m**, top rim z = 0.000 m, bottom z = −0.340 m; 216 top triangles match `sand_height` within 2.1e-8 m; 468 slab triangles, 5 sand materials; top dune peak z = 0.136 m | PASS |
| Broken hull at exactly 20.0° tilt | Angle between `Wreck_Root` hull-local +Z (deck normal) and world +Z = **20.0000°** (trim 12.000° bow-down, roll −16.119°, yaw 167.000°); all **7/7** wreck parts measure 20.000°; GLB `Wreck_Root` node matrix reads **20.0000°** | PASS |
| Hull visibly broken (planked, ribs, deck, masts, railing, portholes, hole) | Severed stern gap **0.1586 m**; **9 rib frames**, **3 exposed** across the break (−0.252, −0.300, −0.457 design x); 5-cell hull hole with splinters; 2 glowing stern windows, 8 brass portholes, 2 sails, bowsprit, main/fore/mizzen masts, railings, lantern; **23 materials**, 2,652 wreck tris | PASS |
| Bow half-buried in a sand mound | **15 / 33** unique bow-zone vertices below analytic sand = **45.5 % buried** (bow zone = forward 0.244 m of hull); mean depth 0.0468 m, max 0.119 m; mound peak sand z = **0.1393 m** at (−0.52, 0.135), relief 0.0866 m over a 0.45 m ring | PASS |
| Treasure chest spilling ≥ 60 REAL instanced gold coins | Open chest (`Chest_Lid` **108.0°** open; body, bands, lock plate, keyhole, hasp, gold heap, 839 chest tris); **72** coin instances `Coin_01..72` sharing **1** mesh datablock `Coin_SourceMesh` (users 72), 72 tris per 12-sided coin → **5,184 realized tris**; 12 in chest + 26 tumbling + 34 scattered; mean drop **0.2131 m**, reach **0.5843 m**, stream z-span 0.1705 m; landing dune relief 0.0251 m; all coins inside hex and ≥ 4.0 mm above sand | PASS |
| Treasure extras | 7 gems across 4 gem materials (ruby, emerald, sapphire, amethyst, 56 tris) + gold goblet (116 tris) on the dune | PASS |
| 8 to 12 coral clusters | **10** clusters: 3 staghorn (red/rose/violet), 2 brain (salmon/amber), 3 tube (orange/magenta/purple), 2 fan (orchid/pink); **2,306 tris**; 21 coral materials; all seated on sand, 100–336 tris each | PASS |
| ≥ 6 low-poly kelp strands, swaying over 96 frames | **9** strands, 0.59–0.86 m, 52–78 tris each, 562 tris total; every strand has a **7-segment** main blade (8 rows) plus 5–6-segment side blades; peak sway 8.36–13.54° from frame 1 (Euler keys every frame 1–97, periodic sines) | PASS |
| School of 15 instanced fish on a curved path | **15** instances `Fish_01..15` sharing **1** mesh datablock `Fish_SourceMesh` (users 15), **83 tris** each → **1,245 realized tris**; closed 3D loop: path length 4.29–5.36 m, enclosed XY area 1.18–2.08 m², height 0.484–0.925 m, loop closure error 0.0 m; heading follows tangent within **8.14°**; min clearance to scene geometry 0.0923 m | PASS |
| Depth via volumetric scatter or blue-green gradient world | **Both:** world 6-stop teal ramp `#020A14 → #041C2B → #083848 → #0E5E73 → #17879B → #38C2CC` (ambient 0.50, camera backdrop 1.35, Light Path mix) + real Studio `Ocean_Volume` Principled Volume (density **0.0085**, anisotropy 0.42, `#A9E4EE`, 13 × 13 × 7 m) | PASS |
| GLB depth approximation documented | `FX_CausticVeil` 324 tris with every vertex **8.0 mm** above the analytic sand (`FX_CausticGlow`: alpha 0.37, `alphaMode BLEND`, emissive [0.167, 0.932, 0.881]); 5 `FX_LightShaft_*` (`FX_Shaft` BLEND, emissive [0.192, 0.565, 0.7]) + `FX_Bubbles`; 484 FX tris, no textures, no volumes | PASS |
| EXACTLY ONE light, caustic-style with Noise Texture gobo | **1** LIGHT object in `bpy.data.objects`: `Caustic_Light` (SPOT, 2560 W, 64° cone, blend 0.42, at (0.88, −1.05, 3.40) m, aim down-cosine 0.9204); node tree contains **2 Noise Texture nodes** (scales 1.55, 4.3) → Mapping → Math mix → ColorRamp `#2E7A92, #8FD9E4, #FFEFD2, #FFF8E6` → Emission Color → Light Output; 0 other lights in Studio | PASS |
| Scene total triangles < 35,000 (evaluated .blend + GLB) | `.blend` evaluated `SunkenHoard` incl. all instances: **14,250** tris (130 mesh objects) = GLB rendered **14,250** tris (unique meshes 7,976); **40.7 %** of the 35,000 budget | PASS |
| Loop over 96 frames: frame 1 == frame 97 for every animated object | 24 fps, frames **1..97** = 96 intervals = **4.000 s**; **24** animated objects (9 kelp + 15 fish, no others); evaluated `matrix_world(1)` vs `matrix_world(97)`: max element delta **0.0** for **24/24** objects; **132 f-curves × 97 LINEAR keys** on frames 1–97, max |key(1) − key(97)| = **0.0**; real motion confirmed (kelp matrix delta 0.137–0.214; fish 1.75–2.74 m) | PASS |
| GLB clip, channels, duration, first/last keys | 1 animation `OceanLoop_96f`: **72 channels** (24 targets × translation/rotation/scale; moving: 24 rotation, 15 translation, 0 scale), **97 LINEAR keys**, t = 0.000–4.000 s, duration **4.000 s**, max first-vs-last key delta **0.0** | PASS |
| Web export size & hygiene | **682,988 bytes (0.651 MB)**; 132 nodes, 45 meshes, 84 materials, 0 textures/images, 0 cameras/skins/lights, `KHR_materials_emissive_strength`; 72 coin nodes → 1 glTF mesh (`Coin_SourceMesh`, 72 tris), 15 fish nodes → 1 glTF mesh (`Fish_SourceMesh`, 83 tris) | PASS |
| Gallery manifest & stills | `model.json` 301-char description, tags, `wide`, accent `#F2C14E`, heroDirection cosine 0.999999; `hero.png`, `detail.png`, `top.png`, `frame48.png`, `caustics.png` all 1600 × 1000; `thumbnail.webp` 127 KB valid WebP | PASS |

### Triangle budget detail

| Group | Triangles |
| --- | ---: |
| `Seabed_*` slab + decor | 806 |
| `Wreck_*` hull, ribs, deck, rails, portholes, masts, splinters, anchor, debris | 2,652 |
| `Chest_*` base, lid, trim, gold heap | 839 |
| `Coin_01..72` (72 × 72, one shared mesh) | 5,184 |
| `Treasure_*` gems + goblet | 172 |
| `Coral_01..10` | 2,306 |
| `Kelp_01..09` | 562 |
| `Fish_01..15` (15 × 83, one shared mesh) | 1,245 |
| `FX_*` caustic veil + shafts + bubbles | 484 |
| **Total (evaluated .blend = GLB rendered)** | **14,250** |

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only, re-reads `model.glb`, `model.json`, the renders and the thumbnail, and passes **47/47** checks (0 failed; exit 0):

- **Slab (6 checks):** mesh at origin; 36 rim vertices with exactly 6 corners at r = 1.2500 m, 60° apart; across-corners 2.500 m and across-flats 2.1651 m; thickness 0.340 m; 91 interior sand vertices match `scene_spec.sand_height(x, y)` within 2.1e-8 m; 216 top triangles in 5 sand materials with dune peak 0.1361 m.
- **Wreck (6 checks):** `Wreck_Root` tilt 20.00000°; all 7 parts 20.000°; break gap 0.1586 m, 9 rib frames with 3 exposed, 23 materials; bow 15/33 = 45.5 % buried with depth statistics; mound peak 0.1393 m, relief 0.0866 m; debris and anchor present.
- **Treasure (5 checks):** chest objects and 108.0° open lid; 8 chest materials with face counts; 72 coins / 1 mesh datablock / 72 tris each; spill distribution, 0.2131 m drop, 0.5843 m reach, inside hex, above sand, dune relief 0.0251 m; 7 gems in 4 materials and goblet.
- **Corals & kelp (5 checks):** 10 clusters of 4 kinds with 21 palette materials, all seated on sand; 9 strands with 7-segment main blades; evaluated sway 8.36–13.54°.
- **Fish (4 checks):** 15 instances / 1 datablock / 83 tris; closed loop lengths 4.29–5.36 m, areas 1.18–2.08 m², closure error 0; heading error ≤ 8.14°; BVH clearance ≥ 0.0923 m over frames sampled every 4.
- **Depth & light (6 checks):** 6-stop teal gradient world with camera-ray mix (strengths 0.50 / 1.35); Studio-only Principled Volume haze density 0.0085, anisotropy 0.42; caustic veil 324 tris floating exactly 8.0 mm above sand and inside the hex; GLB FX nodes/materials BLEND + emissive; exactly 1 LIGHT object (`Caustic_Light` SPOT, aim down-cosine 0.9204); 2 Noise Textures wired through Math → ColorRamp → Emission → Light Output.
- **Triangles & GLB (6 checks):** evaluated diorama 14,250 tris = GLB rendered 14,250; 72 coin and 15 fish nodes each map to one shared glTF mesh; GLB 682,988 bytes with zero textures/images/cameras/skins/lights; clip `OceanLoop_96f` 72 channels, 97 LINEAR keys, 4.000 s, first/last delta 0.0; GLB `Wreck_Root` tilt 20.0000°.
- **Loop & meta (9 checks):** 24 fps, frames 1..97; exactly 24 animated objects; frame 1 vs 97 max matrix delta 0.0; 132 f-curves × 97 LINEAR keys with zero endpoint delta; real motion; manifest 301-char description and heroDirection cosine 0.999999; all five 1600 × 1000 renders and the WebP thumbnail present; README sections intact.

`scripts/export_glb.py` independently verifies the GLB during export (`"status": "pass"`, 0 problems) and writes `assets/glb_report.json` (per-channel key spans, all materials, bounds −1.278…1.255 × −0.34…1.246 × −1.127…1.122 m in glTF Y-up).

Model Room verified on the fresh production build on port 4173 with Ardia (session `shipwreck-verify3`): the coordinator re-ran `check_scene.py` against the saved scene (**47 passed, 0 failed, exit 0**) and the 1600 × 1000 hero reads brightly at card size. **The Sunken Hoard** sits first in the gallery (row 1 left, beside *Pastel Isle*, wide card 722 × 522 px) with its thumbnail loaded (`naturalWidth` 1600 × 1000, 683 KB label). `/models/sunken-shipwreck` reaches `main.viewer-page[aria-busy="false"]` in **563 ms** with one live WebGL canvas, the full 301-character placard bottom-left clear of the model, and no error text. The default hero view shows the hex slab, tilted wreck, open chest with coin spill, corals, kelp and the 15 orange fish; three screenshots 1.5 s apart have different MD5s (`75d04ced…`, `af05377e…`, `acb6385d…`) and the fish visibly advance around their loop between frames. The GLB's `FX_CausticVeil`, light-shaft ribbons and emissive gold read clearly against the dark stage.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives elsewhere.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend (geometry, materials, world, haze, single light, cameras, keyframes)
"$BLENDER" -b --factory-startup --python scripts/build_sunken_shipwreck.py

# 2. Export SunkenHoard to model.glb and verify the read-back
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 3. Render the final stills (Cycles, Metal GPU or CPU fallback, 128 samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- "Cam_Hero,Cam_Detail,Cam_Top,Cam_Hero@48:frame48,Cam_Caustics" 1.0 128

# 4. Refresh the gallery card, then run the read-only audit (exit 0 only if 47/47 pass)
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

## Viewer notes

`model.json` uses hero view, `exposure 1.0`, `bloom 0.2` at threshold `0.9`, `environmentIntensity 0.85`, `heroDirection [0.33, 0.38, 0.865]`. The GLB opens with all 24 animated objects sharing one automatic clip (default pose = frame 1: the kelp mid-sway and the school spread along the loop). Because the Model Room environment supplies neutral studio light, the GLB has no lights or volume; water mood comes from the cool rim strata, emissive gold, the alpha-blended caustic web and light shafts. Avoid hiding `FX_` nodes if the caustic overlay and shafts should stay visible.

## Layout

```text
sunken-shipwreck/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, detail, top, frame48, caustics}.png
├── assets/{build_report, glb_report, report}.json
└── scripts/
    ├── scene_spec.py
    ├── build_sunken_shipwreck.py
    ├── render_views.py
    ├── export_glb.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `0.96`, saturation `0.22`, bloom `0.17` at threshold `2.0`, environment `0.15`.
- Fill: ambient `#002333` at intensity `0.5`.
- Lights: 0 directional, 1 soft spot and 0 point lights; 1 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges plus a radial glow.
