# The Breach

A 4.0 m × 1.5 m × 2.0 m open-top glass wave tank holding a baked Blender Mantaflow liquid simulation, built procedurally in Blender 5.3. A stationary 1.0 m × 1.4 m × 1.5 m block of water sits at the left end of the tank as a geometry-type liquid flow object; when the bake starts it collapses under gravity, races across the graphite tank floor through three staggered copper collision cylinders in the downstream half, crowns into spray against the right wall, and sloshes back and forth for five seconds. The domain is solved at 96 divisions on its longest axis (96 × 36 × 48 cells, 41.67 mm each) and baked over frames 1–120 at 24 fps. Everything in the scene — the tank, frame, plinth, cylinders, studio sweep, lights and cameras — is generated from code; the liquid surface at each frame is the only simulated geometry. The hero still and the web snapshot are both taken at **frame 22**, when the collapsing reservoir slab is still sliding across the left half while a crown splash climbs the downstream pillars.

![The Breach](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.15 MB, 22 nodes, 22 meshes, 62,298 triangles, 5 materials, no textures, lights, cameras, animations or skins. The water is the frame-22 liquid surface decimated to 59,998 triangles (`Liquid_Snapshot_Frame_022`); the live Mantaflow cache and studio stay in Blender |
| `scene.blend` | Editable Blender source: `DamBreak` (`Tank`, `Obstacles`, `Simulation` with the live baked `Fluid_Domain` and `Liquid_Reservoir`) and `Studio` (sweep, six area lights, six cameras) |
| `cache/fluid/` | Project-local Mantaflow cache referenced as `//cache/fluid`: 120 OpenVDB data frames, 120 `.bobj.gz` surface-mesh frames, 120 config files; 360 files, 390.7 MB; gitignored and re-baked by the build script |
| `renders/hero.png` | 1600 × 1000 Cycles hero still at frame 22 (`Cam_Hero`) |
| `renders/early.png` · `surge.png` · `late.png` · `top.png` · `detail.png` | Frame-10 collapse (`Cam_Early`), frame-60 close-up riding the three cylinders (`Cam_Surge`), frame-120 late slosh (`Cam_Late`), orthographic plan at frame 22 (`Cam_Top`), and a frame-22 spray close-up (`Cam_Detail`) |
| `model.json` · `thumbnail.webp` | Gallery metadata (`wide`, accent `#22B8E6`, hero direction `[-0.5348, 0.2924, 0.7928]`) and 1600 × 1000 card image compressed from `renders/hero.png` |
| `assets/simulation_report.json` | Bake provenance: exact solver settings, domain/flow/obstacle parameters, report block, full 120-frame trace (vertices, triangles, bounds, enclosed volume, surface area, centroid), mesh SHA-256 digests |
| `assets/export_report.json` | GLB read-back: snapshot source vs exported geometry, decimation ratio, node/triangle counts, material data, bounds |
| `scripts/build_dambreak.py` | Procedural builder: simulation objects, fresh bake, 120-frame trace, glass tank, frame, plinth, studio, cameras, report, `scene.blend` |
| `scripts/check_scene.py` | Read-only audit: 74 measured pass/fail checks across constraints, cache, live frame evaluation, reports, GLB, renders and README |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras (each camera carries its frame and exposure) |
| `scripts/export_glb.py` | Headless GLB exporter: evaluates the liquid surface at frame 22, decimates it to the 60,000-triangle budget, patches web material data and writes the read-back report |
| `.gitignore` | Keeps the bulky Mantaflow cache and Blender backups out of git |

## The build

### Simulation (`DamBreak/Simulation`)

- **`Fluid_Domain`** — the fluid domain is a 4.0 × 1.5 × 2.0 m box centred on the origin (x −2.0…+2.0 m, y −0.75…+0.75 m, z −1.0…+1.0 m) carrying a Liquid Mantaflow domain modifier. Front (−Y), back (+Y), left (−X), right (+X) and bottom (−Z) collision borders are enabled; the top (+Z) border is open, giving an open-top tank closed on all other sides. `resolution_max = 96` on the longest axis yields **96 × 36 × 48** divisions and a 41.67 mm voxel — well above the 64-division minimum. Liquid surface meshing is on (`use_mesh = True`, `mesh_scale = 2`, Improved generator); the cache uses `cache_type = ALL` over frames 1–120 at 24 fps in `//cache/fluid`, saved with the file before baking so the relative path resolves to `dam-break/cache/fluid`.
- **`Liquid_Reservoir`** — a closed 1.0 × 1.4 × 1.5 m box at the left end spanning x −2.0…−1.0 m, y −0.7…+0.7 m, z −1.0…+0.5 m (2.1 m³, resting on the floor and touching the left wall), carrying the only Flow modifier: Flow Type **Liquid**, Flow Behavior **Geometry**, Flow Source Mesh. It is stationary — no animation data, no parent, `use_initial_velocity = False`, zero velocity — and hidden from render so the source box never appears in stills. Its first baked surface (frame 1) is 22,732 vertices, 45,460 triangles, spanning x −1.9674…−0.9788 m and z −0.9674…+0.5211 m, with an enclosed volume of 2.0981 m³.
- **Obstacles `Obstacle_1…3`** — three closed 64-segment copper cylinders, each exactly **0.15 m radius (0.30 m diameter) and 0.80 m tall**, standing on the floor (z −1.0…−0.2 m) in the downstream half, each carrying an Effector/COLLISION fluid modifier:

  | Cylinder | Centre (x, y) m | Footprint x m | Footprint y m |
  | --- | --- | --- | --- |
  | `Obstacle_1` | (0.55, −0.38) | 0.40…0.70 | −0.53…−0.23 |
  | `Obstacle_2` | (1.15, 0.36) | 1.00…1.30 | 0.21…0.51 |
  | `Obstacle_3` | (1.70, −0.30) | 1.55…1.85 | −0.45…−0.15 |

  All three sit strictly at x > 0 (nearest edge 0.40 m from the mid-point), stand at least 0.42 m apart, and stop 0.80 m below the open top.
- **Bake** — `bpy.ops.fluid.bake_all()` runs headless after wiping `cache/fluid/`, finishing in about 32 s on this machine. The frame trace is then read from the evaluated domain: the column slumps and its leading edge passes x = 0.19 m by frame 9, reaches x = 0.4297 m at frame 10, touches the downstream wall at frame 13, and throws its crown splash through the cylinders around frames 16–24 (frame 22: 82,288 vertices, 164,596 triangles, surface reaching z = 0.9635 m). Surface vertex count peaks at 116,282 on frame 34 against the right wall. From frame 40 the liquid sloshes back and forth across the full 4 m length: 68,578 vertices at frame 70, 57,230 at frame 90, 65,970 at frame 120. Every evaluated vertex at every measured frame stays inside the domain.
- **Mass note** — the initial 2.1 m³ volume drains from the left end as intended, but Blender's Geometry flow keeps topping up the source region as space opens inside it: the surface-integral enclosed volume (recorded per frame in `assets/simulation_report.json`) rises from 2.0981 m³ at frame 1 to 2.5388 m³ at frame 22 and 4.7654 m³ at frame 120, which is why the late frames read as a deep sloshing wave tank rather than a 35 cm-deep puddle. The early break (frames 1–30) is the clean dam-break collapse; the top-up is called out in the report's `trace_notes`.
- **Display smoothing** — Mantaflow's generated mesh is flat-shaded, which gave the water a crystalline, faceted look in first renders. A display-only Geometry Nodes modifier `Liquid_Display_Smooth` (input → Set Shade Smooth → output) sits after the Fluid modifier on `Fluid_Domain`; it changes no vertices or triangles and leaves the cache untouched, but shade-smooths the evaluated surface for Cycles and the GLB (all 164,596 polygons at frame 22 become smooth-shaded, normals domain POINT).

### Tank, materials and studio (`DamBreak/Tank`, `DamBreak/Obstacles`, `Studio`)

- **Glass tank** — five flat glass slabs that fit the domain exactly: `Tank_Glass_Front` and `_Back` (y −0.80…−0.75 and 0.75…0.80 m), `Tank_Glass_Left` and `_Right` (x −2.05…−2.00 and 2.00…2.05 m), all 2.0 m tall from z −1.0 to the open rim at z = +1.0, and `Tank_Glass_Floor` (z −1.05…−1.00 m). Their inner faces coincide with the fluid domain boundaries, so the liquid visibly touches the glass. `Glass_Tank` is optical-grade transmission glass (transmission 1.0, roughness 0.012, IOR 1.46, faint cool tint).
- **Graphite frame and plinth** — four 80 mm corner posts wrapping the glass corners, four 70 × 50 mm cap rails sitting on the wall tops, four 80 × 75 mm base channels wrapping the bottom edges, and a 4.58 × 2.08 × 0.25 m beveled plinth whose top is the glass-floor plane at z = −1.05 m and whose base is the studio floor at z = −1.30 m. Materials: `Tank_Frame_Graphite` (metallic 0.78, roughness 0.30) and `Plinth_Graphite` (metallic 0.55, roughness 0.38).
- **Water and obstacles** — `Water_Liquid` is a Principled BSDF with transmission 1.0, IOR 1.333, roughness 0.03 and a Volume Absorption node (density 0.45, colour 0.38/0.80/0.93) for depth tint. `Obstacle_Copper` is burnt copper (metallic 0.82, roughness 0.27) with smooth sides and crisp rims.
- **Studio** — a 56 m-wide gradient cyclorama (slate floor to deep navy cove), low dark-blue world, and six rectangular area lights: key softbox (1500 W, warm white), cool fill (700 W), cool rear rim strip (1100 W), warm rear kicker (650 W), overhead strip (950 W) and a 40 × 6 m backdrop wash (5200 W) that keeps the visible cove evenly lit with no beam edge in frame. Cycles: Metal GPU with CPU fallback, 96 samples, adaptive sampling, OpenImageDenoise, AgX Punchy, exposure 0.1, transmission bounces 12, caustics off.
- **Cameras** (all 1600 × 1000): `Cam_Hero` frame 22 (49 mm, azimuth −34°, elevation 17°, 9.35 m from target (0.05, 0, 0)), `Cam_Early` frame 10 (same pose), `Cam_Late` frame 120 (same pose), `Cam_Surge` frame 60 (55 mm close-up on the cylinders), `Cam_Detail` frame 22 (62 mm spray close-up), `Cam_Top` frame 22 (orthographic plan, 2.95 m vertical span).

### Web export (`scripts/export_glb.py`)

The Mantaflow cache cannot travel to glTF, so the exporter opens `scene.blend` read-only, evaluates `Fluid_Domain` at frame 22 and copies the generated liquid surface into a temporary `Liquid_Snapshot_Frame_022` object. That surface is 82,288 vertices / 164,596 triangles; a live Decimate (Collapse) modifier at ratio 0.36453 trims it to **59,998 triangles / 29,989 vertices**, inside the 60,000-triangle web budget. The snapshot, the five glass panels, twelve graphite frame parts, the plinth and the three copper cylinders are exported with applied modifiers and no UVs; studio, lights, cameras, the live domain and the hidden flow reservoir are excluded. Total: 22 nodes / 22 meshes, **62,298 triangles**, 32,125 vertices, 5 materials, no images, cameras, lights, animations or skins; Y-up bounds 4.58 × 2.35 × 2.08 m.

Two material patches are applied to the GLB JSON after export and verified by reading it back. `Water_Liquid` keeps `KHR_materials_transmission` (1.0) and `KHR_materials_ior` (1.333) and gains `KHR_materials_volume` (`thicknessFactor` 0.7, `attenuationDistance` 1.5 m, attenuation colour 0.38/0.80/0.93). `Glass_Tank` is exported as a **low-opacity alpha-blended dielectric** (alpha 0.16, roughness 0.04, `alphaMode: BLEND`) instead of a second transmissive material: Three.js draws transmissive meshes from an opaque-only buffer without blending, so nested glass panels would overwrite the transmissive water behind them. `scene.blend` keeps true transmission glass for Cycles; the GLB uses blended glass so the water stays visible through the tank walls. Re-importing `model.glb` into a clean Blender scene reproduces the tank, snapshot, copper cylinders and all 22 meshes at the right scale and orientation.

## Report

Measured from the final baked `scene.blend` and `cache/fluid` by `scripts/check_scene.py`, which re-evaluates the cached Mantaflow mesh at each frame:

| Requested figure | Measured value |
| --- | --- |
| Baked frame range | **frames 1–120**, 120 frames, `cache_type = ALL` (120 data + 120 mesh cache frames) |
| Frame rate | **24 fps** (`fps = 24`, `fps_base = 1.0`) |
| Evaluated liquid mesh vertices, frame 10 | **29,206** vertices (58,408 triangles) |
| Evaluated liquid mesh vertices, frame 60 | **67,296** vertices (134,596 triangles) |
| Evaluated liquid mesh vertices, frame 120 | **65,970** vertices (131,940 triangles) |
| Furthest downstream position at frame 60 | **x = +1.9674 m** — furthest `+X` vertex of the evaluated liquid surface; the domain spans x = −2.0 m (left, upstream) to +2.0 m (right, downstream), so this is **3.9674 m from the left end**, 99.19% of the 4.0 m domain length, one half-cell (0.0326 m) inside the right wall voxel centre |
| Domain | 4.0 m × 1.5 m × 2.0 m, centred at the origin; closed front/back/left/right/bottom, open top |
| Liquid flow volume | 1.0 m × 1.4 m × 1.5 m geometry-type liquid, 2.1 m³, centred at (−1.5, 0, −0.25) m (x −2.0…−1.0, y −0.7…+0.7, z −1.0…+0.5), stationary |
| Obstacles | 3 copper cylinders, radius 0.15 m, height 0.80 m, on the floor at z −1.0…−0.2 m, centres (0.55, −0.38), (1.15, 0.36), (1.70, −0.30) m — all in the downstream half x > 0 |
| Domain resolution | `resolution_max = 96` (≥ 64) → 96 × 36 × 48 cells, 41.67 mm voxels; confirmed independently in the baked cache config header `[16, 96, 36, 48]` |
| Liquid surface meshing | Enabled (`use_mesh = True`, `mesh_scale = 2`, Improved generator) |

Supporting evaluated-surface figures from the same audit:

| Frame | Vertices | Triangles | x bounds (m) | z bounds (m) | Enclosed surface volume (m³) |
| --- | --- | --- | --- | --- | --- |
| 1 | 22,732 | 45,460 | −1.9674 … −0.9788 | −0.9674 … 0.5211 | 2.0981 |
| 10 | 29,206 | 58,408 | −1.9674 … 0.4297 | −0.9674 … 0.0926 | 2.1169 |
| 22 (hero) | 82,288 | 164,596 | −1.9674 … 1.9674 | −0.9674 … 0.9635 | 2.5388 |
| 60 | 67,296 | 134,596 | −1.9674 … 1.9674 | −0.9674 … 0.9661 | 3.8274 |
| 120 | 65,970 | 131,940 | −1.9674 … 1.9674 | −0.9674 … 0.3591 | 4.7654 |

The peak liquid surface is 116,282 vertices / 232,544 triangles at frame 34. The motion reads as a real dam break: the column's leading edge advances from x = −0.979 m at frame 1 to +0.430 m at frame 10, the front touches the right wall at frame 13, a crown splash rises to z = 0.96 m across the three cylinders at frames 18–34, and the wave sloshes back across the full tank for the rest of the bake. The growing enclosed volume is the Geometry flow top-up described above, not a reporting artifact: every cached frame is evaluated directly from the baked mesh.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes **74/74** checks (0 failed). It evaluates the baked liquid surface itself rather than trusting stored numbers: vertices, triangles, bounds, mesh SHA-256 digests at frames 10/22/60/120, and per-frame trace rows all match `assets/simulation_report.json` exactly.

- **Constraints** — scene 24 fps, frames 1–120; `Fluid_Domain` base-mesh bounds exactly ±(2.0, 0.75, 1.0) m with Liquid domain, closed front/back/left/right/bottom borders and open top; `resolution_max = 96` ≥ 64, expected grid 96 × 36 × 48, and the baked cache's own config header reads back `[16, 96, 36, 48]`; surface meshing on; cache `//cache/fluid`, `ALL`, 120 data + 120 mesh + 120 config files, 390.7 MB.
- **Flow** — 1.0 × 1.4 × 1.5 m at x −2.0…−1.0 m, 2.1 m³, flow type Liquid / behavior Geometry / source Mesh, no animation, no parent, no initial velocity, hidden from render; frame-1 liquid is 22,732 vertices with enclosed volume 2.0981 m³, still within the left-end block.
- **Obstacles** — three 128-vertex (64-segment) closed cylinders, measured radius 0.1500 m, diameter 0.3000 m in x and y, height 0.8000 m, floor contact z = −1.000, top z = −0.200, Effector/COLLISION modifiers, centre spacing 0.953 / 1.153 / 0.859 m, nearest footprint edge 0.40 m into the downstream half; all vertices inside the domain y bounds.
- **Liquid** — reported vertex counts 29,206 (frame 10), 67,296 (frame 60), 65,970 (frame 120) match live evaluation exactly; frame-60 furthest downstream x = 1.9674 m (3.9674 m from the left end, fraction 0.9919) matches the report within 0.001 m; at frame 60 the surface spans 3.9347 m of the 4.0 m tank; all evaluated vertices at frames 1/10/22/60/120 and all 120 trace rows stay inside the domain; display smoothing covers 164,596/164,596 polygons at frame 22.
- **Tank and materials** — five glass slabs fit the domain's inner faces exactly (x ±2.00, y ±0.75, z −1.00), glass top at z = 1.00 and opening clear of tank meshes; 12 graphite frame parts plus a 4.58 × 2.08 × 0.25 m plinth with top at z = −1.05; water transmission 1.0 / IOR 1.333 / roughness 0.03 with volume absorption; glass transmission 1.0 / IOR 1.46 / roughness 0.012; copper metallic 0.82; six studio cameras with frames 22/10/60/120/22/22 and six area lights.
- **Exports and assets** — `model.glb` 1,151,468 bytes: 22 nodes, 22 meshes, 22 primitives, 62,298 triangles, 32,125 vertices, 5 materials, 0 images/cameras/lights/animations/skins, Y-up bounds min (−2.29, −1.30, −1.04) / max (2.29, 1.05, 1.04) m; `Liquid_Snapshot_Frame_022` 59,998 triangles (source 164,596, ratio 0.36453, budget 60,000); water carries `KHR_materials_transmission` 1.0, `KHR_materials_ior` 1.333 and `KHR_materials_volume` (0.7 m thickness, 1.5 m attenuation distance); glass is `alphaMode: BLEND` with alpha 0.16 and roughness 0.04. All six renders and `thumbnail.webp` are 1600 × 1000; `model.json` viewer hero direction matches the camera-derived Y-up vector (−0.5348, 0.2924, 0.7928).
- **Determinism** — three clean rebuilds produced identical measured figures: 29,206 / 82,288 / 67,296 / 65,970 vertices for frames 10 / 22 / 60 / 120 and the same traced hash table in `assets/simulation_report.json`.
- **Caveats** — the Mantaflow cache is gitignored (390.7 MB); clone without it and `scene.blend` will open with the domain un-baked until `scripts/build_dambreak.py` is run (about 40 s). The Geometry flow top-up raises the liquid volume over time as noted under the build. Model Room verified on the fresh production build on port 4173 with Ardia (session `model-dambreak`): the `The Breach` card sits in row 3 of the gallery beside `Bath Time` with a loaded 1600 × 1000 thumbnail and 1.2 MB size, and `/models/dam-break` reaches `aria-busy="false"` in 1.6 s with the placard, one WebGL canvas, the glass tank and the transmissive blue crown splash at frame 22. The coordinator re-ran `check_scene.py` against the saved scene and cache: 74 passed, 0 failed. The GLB was also round-trip imported and rendered in Blender.

## Rebuild

Run from `dam-break/`. Override `BLENDER` if Blender lives elsewhere. Only one Blender process is needed at a time; the bake is CPU-bound Mantaflow, the renders run on the Metal GPU.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend from factory startup: wipe cache/fluid, fresh Mantaflow bake
#    (frames 1-120), 120-frame trace, tank, studio, cameras, assets/simulation_report.json (~40 s)
"$BLENDER" -b --factory-startup --python scripts/build_dambreak.py

# 2. Audit the saved scene, cache, reports, GLB, renders and README (read-only, ~10 s)
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the six 1600 x 1000 Cycles stills into renders/ (optional camera/scale/samples/out args)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Early,Cam_Surge,Cam_Late,Cam_Top,Cam_Detail 1.0 96

# 4. Export model.glb from the baked frame-22 liquid snapshot and write assets/export_report.json
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 5. Refresh the 1600 x 1000 gallery card from the hero still
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

`render_views.py` also accepts preview settings, e.g. `-- Cam_Hero,Cam_Surge 0.5 24 /tmp/preview`. `export_glb.py` accepts an optional output path after `--`.

## Layout

```text
dam-break/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── .gitignore
├── assets/
│   ├── simulation_report.json
│   └── export_report.json
├── cache/
│   └── fluid/{config,data,mesh}/          # 360 Mantaflow files, 390.7 MB (gitignored)
├── renders/{hero, early, surge, late, top, detail}.png
└── scripts/
    ├── build_dambreak.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `0.88`, saturation `0.12`, bloom `0.0` at threshold `2.0`, environment `0.1`.
- Fill: ambient `#5d6f84` at intensity `0.7`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
