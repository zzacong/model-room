# Keycap Sixty

A compact 60% mechanical keyboard built procedurally in Blender 5.3 and lit as a studio product still. A rounded anodised-aluminium chassis holds a recessed mounting plate with 61 switch cut-outs and sixty-one individually modelled keycaps in a standard ANSI layout — warm cream alphas, graphite modifiers and a single orange Escape key. Every keycap has a dished top, a rounded bevelled shoulder, tapered walls, a hollow skirt and centred raised legends. Four rubber feet sit underneath and a recessed USB-C socket is milled into the rear wall. Every surface, shader, light and camera is generated from code.

![Keycap Sixty](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.9 MB, 71 meshes, 88,986 triangles, 11 materials, no textures, lights or cameras |
| `scene.blend` | Editable Blender source with the `Keyboard` tree (`Keycaps`, `Chassis`, `Accessories`), `Studio` and five named cameras |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/detail.png` · `renders/top.png` · `renders/rear.png` · `renders/underside.png` | Esc-and-modifier close-up, orthographic plan, rear USB-C portrait and the flipped underside with its four feet |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/build_keyboard.py` | Procedural scene builder (layout, keycaps, legends, chassis, plate, switches, feet, USB-C, studio, cameras) |
| `scripts/check_scene.py` | Read-only geometry audit: collections, ANSI layout, concavity, taper, recess, feet, USB-C recess, closed solids |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `Keyboard` collection tree |

## The build

Overall size is 310.0 × 118.5 × 25.19 mm on a 19.05 mm key pitch. Geometry and studio live in separate collections; `Studio` is never exported.

- **ANSI 60% layout:** 61 keys on 15 × 5 units in five rows of 14, 14, 13, 12 and 8 keys — Esc, the number row and 2u Backspace; Tab, QWERTY, brackets and 1.5u Backslash; Caps Lock, home row and 2.25u Enter; 2.25u/2.75u Shifts; and the 1.25u bottom-row modifiers around a 6.25u Space. Every key is a separate mesh object named `Keycap_<name>` with its own geometry and legend inlay.
- **Colourway:** 44 cream alphas (spacebar included), 16 graphite modifiers and the single orange `Keycap_Esc`; legend ink is charcoal on cream and warm cream on graphite and orange.
- **Keycaps (`Keycaps`):** each cap is lofted from 36-point rounded-rectangle rings: a dished top (spherical radius 50 mm, cylindrical on keys wider than 1.25u) built from concentric rings, a rounded shoulder rolling into a tapered wall, a chamfered base and a hollow underside with 3.65 mm ceiling so the switch housing nests inside. Row sculpt gives centre heights of 8.75 / 8.0 / 7.65 / 8.0 / 8.7 mm and tilts of +4° / +1.8° / 0° / −1.8° / −4° applied as a shear so skirts stay level. Base gap is 1.25 mm; top inset is 2.35 mm along the row and 2.3 mm across it.
- **Legends:** extruded Bfont glyphs centred on the dished top, displaced along the dish and lifted 0.035 mm so they read as crisp raised inlays. Single glyphs are thickened more than words; all glyphs share the capital-H scale so commas, quotes, dashes and brackets keep their natural proportions. Shifted symbols stack above base symbols on the number and punctuation keys.
- **Chassis (`Chassis`):** `Chassis_Case` is a rounded rectangular aluminium slab (310.0 × 118.5 × 14.2 mm, 10 mm corner radius) lofted with rounded top and bottom edges and a 0.45 mm shadow groove around the waist. Exact booleans cut a 292.2 × 101.7 mm top pocket 5.2 mm deep and a 15.0 × 7.2 mm stadium slot in the rear wall, followed by a 0.22 mm edge chamfer. `Chassis_MountingPlate` is a 291.2 × 100.7 × 1.4 mm dark aluminium plate sitting on the pocket floor 3.77 mm below the rim, with 61 square 14.2 mm switch cut-outs built directly into its grid topology. `Chassis_Switches` holds 61 charcoal switch housings that rise from the plate into the hollow keycap skirts.
- **Accessories (`Accessories`):** four closed pill-shaped rubber feet (24 × 10 × 1.85 mm) under the corners at x = ±125 mm, y = ±42.25 mm. The rear USB-C assembly is a 1.9 mm-recessed 9.5 × 3.5 mm steel shell with a 0.5 mm wall, a 2.7 mm dark contact tongue and a dark back insert, all sitting inside the 6.35 mm-deep milled rear recess.
- **Studio (`Studio`, not exported):** a warm greige cyclorama with a low warm world fill and six area lights — warm key softbox, cool fill, warm and cool rim strips, top softbox and backdrop wash — rendered through `AgX` with the `Punchy` look.
- **Cameras:** `Cam_Hero` (72 mm, 1600 × 1000, −22° azimuth, 38° elevation) frames the full keyboard from the Esc side; `Cam_Detail` (82 mm, 1600 × 1000) closes in on Esc, Tab, Caps, Shift and the left alphas; `Cam_Top` is an orthographic 1600 × 1000 plan; `Cam_Rear` (82 mm, 1600 × 1000) looks along the rear edge at the USB-C port; `Cam_Underside` (68 mm, 1600 × 1000) shows the four feet and chassis bottom.
- **Web export:** `export_glb.py` exports only the 71 `Keyboard` meshes (no studio), with sharp-edge normals, clearcoat on the keycaps and standard metallic-roughness PBR for the aluminium, steel and rubber. Model Room uses exposure 1.0, environment intensity 0.8, no bloom and a `[-0.38, 0.66, 1]` hero direction.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and audits the scene:

- `Keyboard` splits into `Keycaps` (61 meshes), `Chassis` (3) and `Accessories` (7); no modifiers remain and every chassis, accessory and keycap body mesh is a closed solid;
- 61 keycaps in rows of 14 / 14 / 13 / 12 / 8, each row 15u wide, every footprint centred on its ANSI position at 17.8 mm cap depth; 44 cream, 16 graphite and 1 orange Escape key;
- every cap carries centred legend geometry contained within its top, is narrower at the shoulder than the skirt, and is concave: rays at ±4.5 mm around the centre sit at least 0.103 mm above the centre on the dished plastic;
- the chassis is 310.00 × 118.50 × 14.20 mm, closed and manifold, with a 5.20 mm top pocket and the plate top 3.77 mm below the rim; all 61 switch cut-outs are open and the 61 switch housings nest under the keycap skirts;
- four closed rubber feet sit in all four quadrants under the chassis corners;
- the rear wall carries a real 6.35 mm-deep milled slot with sound aluminium beside and above it, and the 9.5 × 3.5 mm steel shell lip plus 2.70 mm tongue sit 1.90 mm / 2.05 mm inside the rear face.

`export_glb.py` confirms the GLB: 71 meshes and nodes, 88,986 triangles (keycaps 64,268, chassis 22,870, accessories 1,848), 310.0 × 118.5 × 25.19 mm bounds, 11 materials, no images or animations, and `KHR_materials_clearcoat`, `KHR_materials_specular`, `KHR_materials_ior`. The gallery card and model page were verified in Model Room with Ardia in Hero, Front, Side and Top views.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_keyboard.py

# 2. Audit collections, ANSI layout, keycap form, chassis recess, feet and USB-C
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Top,Cam_Rear,Cam_Underside 1.0 128

# 4. Export model.glb from the Keyboard collections and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
mechanical-keyboard/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, detail, top, rear, underside}.png
└── scripts/
    ├── build_keyboard.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#b5afa8` at intensity `0.691`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
