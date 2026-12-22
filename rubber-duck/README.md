# Bath Time

A classic yellow rubber duck bobbing in a shallow pool, built procedurally in Blender 5.3 and lit as a studio product still. The duck is exactly 10.0 cm nose-to-tail, lofted from a single quad cage and smoothed with live Catmull-Clark Subdivision Surface modifiers — no booleans anywhere. It floats with 30% of its height below the waterline in a celadon ceramic basin filled with transparent, refractive water. Every surface, shader, light and camera is generated from code.

![Bath Time](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.0 MB, 9 meshes, 58,110 triangles, 5 materials, no textures, no lights or cameras |
| `scene.blend` | Editable Blender source with live Subdivision Surface modifiers, the water volume shader, `DuckSetup` and `Studio` collections |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/detail.png` · `renders/profile.png` · `renders/top.png` | Head-and-waterline close-up, near-profile orthographic elevation and orthographic plan of the pool |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/build_duck.py` | Procedural scene builder (duck cage, wings, bill, eyes, water, basin, shader nodes, studio, cameras) |
| `scripts/check_scene.py` | Read-only geometry and shader audit: dimensions, waterline, topology, no booleans, water shader |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `DuckSetup` collection |

## The build

Overall pool size is 22.0 × 22.0 × 8.4 cm (basin base at z = −3.60 cm, crown at z = +4.80 cm; water surface at z = 0). The duck is 10.00 × 5.41 × 6.86 cm. Geometry and studio live in separate collections; `Studio` is never exported.

- **Duck body (`Duck_Body`):** one closed quad cage lofted from 18 hand-tuned spine stations through a Catmull-Rom spline (3 samples per segment, 16 vertices per ring, 816 base faces) with a Catmull-Clark Subdivision Surface modifier at level 2. The spine runs continuously from the slightly raised tail tip over a full rounded rump and plump belly, up a short thick neck, and vertically through the round head to the crown. Ring planes rotate with the spine, so chest, throat, neck and head share one seamless surface. No booleans or remeshing are used.
- **Molded wings (`Duck_Wing_L`, `Duck_Wing_R`):** two flattened teardrop lofts (8 stations, 16 vertices per ring, Subdivision level 2) laid onto the body flanks by raycasting the evaluated body surface; each wing sits 0.21 cm into the flank so only a soft raised wing shape emerges, with a rounded leading edge and a tip sweeping toward the tail.
- **Flat orange bill (`Duck_Beak_Upper`, `Duck_Beak_Lower`):** two wide, thin spatula lofts (8 stations, 16 vertices per ring, Subdivision level 2) buried in the face and extending 1.3 cm forward. The wider upper bill overhangs the smaller lower lobe; they overlap slightly along the sides to form a soft smile crease.
- **Glossy black eyes (`Duck_Eye_L`, `Duck_Eye_R`):** 0.68 × 0.76 × 0.52 cm ellipsoids placed on the head surface by raycasting from the head centre, each 0.11 cm embedded, 24 × 14 smooth spheres. Near-black base (sRGB 8 / 8 / 10), roughness 0.035, full clearcoat — the studio softboxes give crisp highlights.
- **Waterline:** the duck is uniformly scaled to exactly 10.0 cm and translated so the waterline at z = 0 cuts it at 30.0% of its height: bottom at −2.06 cm, crown at +4.80 cm. The basin floor sits 1.04 cm below the duck's belly.
- **Yellow and orange plastic:** `RubberDuck_Yellow` is Principled BSDF with sRGB 255 / 202 / 0, roughness 0.26, clearcoat 0.16 at roughness 0.10; `RubberDuck_BeakOrange` is sRGB 255 / 106 / 0, roughness 0.30, clearcoat 0.10.
- **Shallow water (`Water_Surface`):** a closed polar-grid volume, 9.82 cm radius and 3.09 cm deep, with a 112 × 54 top surface. Two damped radial wave trains (wavelengths 2.55 and 1.55 cm, angular modulation, decay over 5.8 cm) spread from the duck, and a 0.70 mm capillary meniscus rises at the basin wall. `Water_Clear` is Principled BSDF with transmission 1.0, IOR 1.333, roughness 0.02, pale aqua base, plus a Volume Absorption node (colour 0.40 / 0.82 / 0.90, density 10.0).
- **Celadon basin (`Pool_Basin`):** a 128-sided lathe of a 17-point stoneware profile — outer radius 11.00 cm, inner radius 9.84 cm, rim top at +0.80 cm, inner floor at −3.10 cm, flat foot at −3.60 cm. `Pool_Ceramic` is sRGB 136 / 170 / 167, roughness 0.50, clearcoat 0.18.
- **Studio (`Studio`, not exported):** a seamless dusty-teal sweep (sRGB 84 / 113 / 117) with a low blue-grey world fill and five area lights — a warm key softbox camera-left, a cool fill camera-right, a narrow back-left rim strip, a top softbox for water sheen and a backdrop wash. `AgX` with the `Punchy` look keeps the yellow saturated.
- **Cameras:** `Cam_Hero` (70 mm, 1600 × 1000, 35° azimuth, 21.5° elevation, 0.435 m) frames the full basin; `Cam_Detail` (88 mm, 1600 × 1000) closes in on the face and waterline; `Cam_Profile` is an orthographic 1600 × 1000 elevation (0.175 m frame) tilted 4° down so the waterline reads clearly; `Cam_Top` is an orthographic 1200 × 1200 plan (0.255 m frame).
- **Web export:** `export_glb.py` evaluates the live Subdivision Surface modifiers and exports clearcoat on the plastics, plus `KHR_materials_transmission`, `KHR_materials_ior` and (patched onto `Water_Clear` by the script, since Blender omits it for this node setup) `KHR_materials_volume` — 3.5 cm thickness, 0.10 m attenuation distance, aqua attenuation colour — so the browser gets real refraction and depth tint. Model Room uses exposure 0.92, environment intensity 0.58, no bloom and a `[0.62, 0.36, 1]` hero direction.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and audits the evaluated geometry and shader:

- 7 duck meshes, water and basin present; zero boolean modifiers anywhere; live Subdivision Surface on body, both wings and both bill lobes;
- duck is 10.00 × 5.41 × 6.86 cm, with 30.0% of its height below z = 0 (bottom −2.06 cm, top +4.80 cm);
- water surface stays within −0.06 to +0.10 cm of z = 0, 3.09 cm deep, and both water and basin are closed solids; the duck clears the basin floor by 1.04 cm;
- `Water_Clear` has transmission 1.00, IOR 1.333, roughness 0.020 and a linked Volume Absorption node.

`export_glb.py` confirms the GLB: 58,110 triangles across 9 meshes (duck 41,952, water 12,318, basin 3,840), 22.0 × 22.0 × 8.4 cm bounds, 5 materials, and `KHR_materials_clearcoat`, `KHR_materials_transmission`, `KHR_materials_ior`, `KHR_materials_volume`. The gallery card and model page were verified in Model Room with Ardia in Hero, Front, Side and Top views.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_duck.py

# 2. Audit dimensions, waterline, topology and water shader
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Profile,Cam_Top 1.0 128

# 4. Export model.glb from DuckSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
rubber-duck/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, detail, profile, top}.png
└── scripts/
    ├── build_duck.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `0.96`, saturation `0.12`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#9eb1b8` at intensity `0.565`.
- Lights: 0 directional, 5 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
