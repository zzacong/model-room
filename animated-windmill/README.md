# Windrose Mill

A rustic stone windmill built block by block in Blender 5.3 and animated with four cream lattice sails. The tapered tower is 5.0 m of hand-laid limestone courses, 1.62 m in radius at the foot and 1.14 m below the eaves, each stone cut, bevelled and tinted in code. A six-tier cedar-shingle cone with a turned finial caps the tower; an arched oak plank door with wrought-iron strap hinges and ring pull opens onto two stone steps; two small arched windows at ±42° glow amber behind cream fanlight mullions. The rotor hangs from a stone bearing boss on the front: a hub empty carries four lattice blades (oak stock, iron ferrules, two cream rails and nine cross bars forming sixteen open cells each) and turns one full 360° revolution every 4 seconds in a seamless 10-second loop. Every stone, shingle, blade, texture, light and camera is generated from code.

![Windrose Mill](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 8.1 MB, 27 meshes/nodes, 24,388 triangles, 8 materials, 9 embedded PNG textures, 1 animation clip, no lights or cameras |
| `scene.blend` | Editable Blender source with packed textures, live Bevel and Weighted Normal modifiers, `Hub_Spin_Loop` action, `WindmillSetup` and `Studio` collections |
| `renders/hero.png` | Final 1600 × 1000 (16:10) Cycles hero still |
| `renders/detail.png` · `renders/roof.png` · `renders/back.png` · `renders/front.png` | Door, windows and masonry close-up; shingle roof, finial and hub close-up; rear three-quarter view; 1200 × 1500 front elevation |
| `assets/textures/stone_{basecolor,orm,normal}.png` | 1024 × 1024 tileable weathered limestone albedo, roughness and relief maps |
| `assets/textures/oak_{basecolor,orm,normal}.png` | 1024 × 1024 tileable weathered oak set for the roof, door, beams and stocks |
| `assets/textures/sail_{basecolor,orm,normal}.png` | 512 × 512 tileable aged cream paint with brush streaks, grime and chips |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/make_textures.py` | Generates all three tileable texture sets |
| `scripts/build_windmill.py` | Procedural scene builder (tower, roof, door, windows, hub and blades, plinth, studio, cameras, animation) |
| `scripts/check_scene.py` | Read-only audit: timeline, hub keyframes, blade hierarchy, tip reach, taper, materials |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `WindmillSetup` collection, plus animation and hierarchy readback |

## The build

Overall size is 6.19 × 6.17 × 8.22 m (plinth bottom at z = −0.48 m, spire tip at z = +7.74 m). The front faces −Y in Blender (+Z in glTF). Geometry and studio live in separate collections; `Studio` is never exported.

- **Stone tower (`Tower_Stones`, `Tower_Core`):** 17 courses of individual wedge blocks around a dark mortar core, tapering linearly from radius 1.62 m at z = 0 to 1.14 m at z = 5.0 m, with 0.34 m walls. Every course sets 15–21 blocks at a staggered half-block offset, with 22 mm mortar joints and per-block radius, height and tilt jitter; each block has a curved two-segment outer face, 12 mm random UV offset and one of seven warm/cool/mossy vertex tints over the shared limestone texture. A 16-slab corbel ring (outer radius 1.31 m) overhangs the wall below the roof. Live Bevel (22 mm, 2 segments) and Weighted Normal modifiers round every stone edge.
- **Conical wooden roof (`Roof_Shingles`, `Roof_Deck`, `Roof_Finial`, `Roof_Spire`):** a solid oak cone from 1.64 m radius at z = 5.10 m to 0.075 m at z = 6.98 m, clad in 90 individual tapered shingles across six overlapping tiers (23 at the eave, then 19, 15 and 11 on each upper tier). Each tier is staggered half a shingle from the one below and its lower edge is lifted 50–60 mm off the deck so it casts a shadow on the tier beneath; every shingle gets its own grain offset and one of seven weathered wood tints. A turned oak finial (z 6.90–7.44 m) and an iron spire with ring (to z = 7.74 m) finish the apex.
- **Arched door (`Door_Surround`, `Door_Planks`, `Door_Hardware`):** a 0.86 × 1.75 m doorway centred on the front. Two stone jambs, seven voussoirs and a taller keystone frame five arched oak planks; two wrought-iron strap hinges with spear tips and rivets, a ring pull on a round boss, and six studs complete the leaf. Two stone steps step down onto the cobbles.
- **Two small windows (`Window_L_*`, `Window_R_*`):** at ±42° azimuth and z = 3.05 m, each 0.42 × 0.55 m. Two stone jambs, five voussoirs and a keystone surround an oak casing with cream-painted mullions — centre stile, two transoms and two 45° fan bars — over an emissive amber arched pane (`Amber_Window_Glass`, emission strength 1.7, exported with `KHR_materials_emissive_strength`).
- **Hub and four lattice blades (`Hub`, `Blade_1`–`Blade_4`, `Axle`, `Bearing_Boss`):** the fixed oak axle runs through a round stone bearing boss on the wall at z = 4.05 m. The oak hub drum (radius 0.315 m, depth 0.49 m) carries two iron bands, an iron face plate and centre bolt; it is the only animated object. All four blades share one identical mesh (`Blade_1` data), each object parented to `Hub` with an identity parent inverse and rotated 0°/90°/180°/270° about local Y: a tapered oak stock reaching r = 2.95 m with iron ferrules, plus a cream lattice trailing the stock from r = 0.84 m to 2.86 m — two longitudinal rails and nine cross bars enclosing sixteen open cells. Outer lattice corners reach 3.00 m from the hub axis.
- **Cobbled plinth (`Base_*`):** three staggered rings of 78 bevelled cobbles (radii 1.60–2.67 m) sit on a dark earth disc of radius 3.03 m; the rim carries five mossy boulders, six moss cushions and a fringe of grass tufts (kept clear of the doorway approach).
- **Textures:** `make_textures.py` builds all three tileable sets from FFT-filtered noise. Stone combines mottling, sediment strata, pores, hairline cracks and restrained lichen/ochre stains; oak uses warped growth rings, long fibres and open pores; the cream paint adds brush streaks, faint grain, grime and paint chips. All nine maps are packed into both `scene.blend` and `model.glb`.
- **Animation (`Hub_Spin_Loop`):** scene range 1–240 at 24 fps (10.0 s). `Hub.rotation_euler[1]` is keyed LINEAR at frames 1, 97, 193 and 241 with 0°, 360°, 720° and 900° — 3.75° per frame, 90° per second, one 360° revolution every 4.0 s. Frame 241 closes the loop: 900° is ten quarter turns, so the four-fold rotor lands on the identical opening pose. `export_glb.py` samples the action (not clipped to the playback range) and slides it to start at t = 0, producing a single 10.0 s `Hub_Spin_Loop` clip on `Hub.rotation` with 241 LINEAR keys. Blender's importer would wrap the 900° at 180° equivalent; the pose matches because blades 1/3 and 2/4 are identical.
- **Studio (`Studio`, not exported):** warm taupe plaster cyclorama (96 m wide, sweeping into a 30 m wall), a low neutral world fill, four area lights (warm key, cool fill, top softbox, low door fill) and two rear spots for rim light and the rear camera. `AgX` with `Medium High Contrast`. For `Cam_Back`, `render_views.py` turns the cyclorama 180°, switches the front area lights off (they would sit behind the wall) and promotes the two rear spots to key and fill.
- **Cameras:** `Cam_Hero` (50 mm, 1600 × 1000, 25° azimuth, 6.5° elevation), `Cam_Detail` (50 mm, 1600 × 1000), `Cam_Roof` (55 mm, 1600 × 1000), `Cam_Back` (50 mm, 1600 × 1000) and `Cam_Front` (50 mm, 1200 × 1500). Stills use a diagonal rotor frame (e.g. frame 13 = 45°) so the sails read as a classic mill silhouette.
- **Model Room:** `model.json` uses exposure 1.08, environment intensity 0.95, bloom 0.26 at threshold 0.9 and a `[0.48, 0.09, 1]` hero direction. `ModelViewer.tsx` now plays glTF animation clips on loop as soon as a model loads, and `prefers-reduced-motion` holds the opening pose.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and audits the scene:

- 24 fps, frame range 1–240 (10.0 s);
- `Hub` carries `Hub_Spin_Loop` on `rotation_euler[1]` only, with LINEAR keys at frames 1/97/193/241 = 0°/360°/720°/900°, and evaluates to exactly 3.75° per frame at every sampled frame;
- 900° is an exact multiple of the 90° blade symmetry, so the loop closes on the opening pose;
- `Blade_1`–`Blade_4` are parented to `Hub` with identity parent inverses, share one identical mesh, sit at 0°/90°/180°/270°, and each spans 2.95–3.01 m from the hub axis;
- the tower tapers from a ~1.43 m mean stone radius near the base to ~1.00 m below the eaves;
- door, both windows, roof and plinth objects exist, window glass is emissive, and the 27 `WindmillSetup` objects contain no studio lights, cameras or backdrop.

`export_glb.py` reads the GLB back and confirms 24,388 triangles, 6.19 × 6.17 × 8.22 m bounds, 8 materials with 9 embedded textures, `COLOR_0` on all 39 primitives, `Hub` → `Blade_1..4` hierarchy, and one `Hub_Spin_Loop` rotation channel: 241 LINEAR keys from t = 0.0 to 10.0 s, sweeping 900.0° at 90.0°/s.

Model Room was verified with Ardia against a fresh production build: the gallery lists 9 scenes with the Windrose Mill card and thumbnail; `/models/animated-windmill` loads with no console errors, the sails turn continuously (screenshots 1 s apart differ across the rotor), `prefers-reduced-motion` freezes the opening pose, and `/models/rubber-duck` still renders unchanged.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the stone, oak and cream-paint texture sets (only if the recipe changes)
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend with geometry, materials, lights, cameras and the hub animation
"$BLENDER" -b --factory-startup --python scripts/build_windmill.py

# 3. Audit the timeline, hub keyframes, blade hierarchy and geometry
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 4. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Roof,Cam_Back,Cam_Front 1.0 160

# 5. Export model.glb from WindmillSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 6. Refresh the Model Room catalog and production build
cd ../apps/viewer && pnpm build
```

## Layout

```text
animated-windmill/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{stone, oak, sail}_{basecolor, orm, normal}.png
├── renders/{hero, detail, roof, back, front}.png
└── scripts/
    ├── make_textures.py
    ├── build_windmill.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.22` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#bfb6ad` at intensity `0.628`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
