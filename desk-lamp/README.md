# Afterglow

A minimalist modern desk lamp built procedurally in Blender 5.3: a weighted brushed-graphite disc base, a slim two-piece stem joined by a small hinge halfway up, and a conical shade pitched 35° below horizontal with an emissive bulb glowing inside its satin-brass reflector. Real-world scale, 49.9 cm tall, generated from code.

![Afterglow](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.5 MB, 14 meshes, 31,424 triangles, 4 materials, 2 packed textures, no lights or cameras |
| `scene.blend` | Editable Blender source with packed textures, live modifiers, `DeskLampSetup` and `Studio` collections |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/profile.png` · `renders/detail.png` · `renders/glow.png` | Orthographic side elevation, hinge close-up and bulb close-up |
| `assets/textures/brushed_metal_orm.png` · `brushed_metal_normal.png` | Tileable 1024 × 512 brushed-metal roughness/metallic and normal maps |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/make_textures.py` | Generates the tileable brushed-metal texture set |
| `scripts/build_desk_lamp.py` | Procedural scene builder (geometry, modifier stacks, materials, studio, cameras) |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `DeskLampSetup` collection |

## The build

Overall size is 37.9 × 21.5 × 49.9 cm. Every hard-surface mesh keeps its modifiers live in `scene.blend`; the exporter evaluates them when building `model.glb`.

- **Weighted base:** a 19.0 cm brushed-gunmetal disc 2.8 cm thick (`Base_Main`, Bevel 4.2 mm × 4 + Weighted Normal) over a recessed 16.6 cm matte-graphite foot (`Base_Foot`, Bevel 1.2 mm × 2 + Weighted Normal). A 14.0 cm stepped deck (`Base_Deck`, Bevel 2.2 mm × 3) and a 4.6 cm × 2.75 cm stem collar (`Base_Collar`, Bevel 2.6 mm × 3) finish the stack.
- **Slim angled stem:** two 16 mm brushed-gunmetal tubes (`Stem_Lower`, `Stem_Upper`, each Bevel 1.4 mm × 2 + Weighted Normal). The lower tube leans 8° from vertical for 20.5 cm; the upper tube leans 22° for 22.4 cm, putting the hinge 0.263 m up — 49% of the stem rise above the collar, halfway up the lamp.
- **Hinge joint:** a 35 mm × 26 mm horizontal barrel (`Hinge_Barrel`, Bevel 2.6 mm × 3 + Weighted Normal) with a dark graphite seam ring (`Hinge_Seam`) and two beveled 19.6 mm end pins (`Hinge_Pin_Front`, `Hinge_Pin_Back`, Bevel 0.9 mm × 2). Both stem ends are buried inside the barrel, so the joint has no gaps.
- **Conical shade:** a 21.6 cm rim, 6.0 cm apex cone, 12.13 cm deep with a 32.7° half-angle, axis pitched exactly 35° below horizontal. The base mesh is an open single-sided frustum with a Solidify modifier (2.4 mm wall, inward) whose material offset assigns the inner shell the warm reflector; a Bevel (0.8 mm × 2, angle-limited) and Weighted Normal round the lip and keep the cone crisp. `Shade_Neck` (4.5 cm × 4.0 cm, Bevel 2.4 mm × 3) joins the shade apex to the upper stem.
- **Emissive bulb:** a 5.6 cm globe (`Bulb`, 1.08× stretched along the shade axis, Subdivision Surface level 2) suspended 7.4 cm down the cone in front of a matte-graphite socket (`Bulb_Socket`, Bevel 1.4 mm × 2), 1.7 cm recessed from the rim. `Bulb_Emissive` uses emission strength 70 in Cycles (6.5 in the web export) and lights the reflector and tabletop through its Principled BSDF.
- **Brushed-metal material (`Brushed_Gunmetal`):** metallic 1.0, dark-gray base colour (linear 0.150 / 0.158 / 0.174), roughness driven by the green channel of `brushed_metal_orm.png` (0.18–0.55, mean 0.355) and micro-grooves from `brushed_metal_normal.png`. The texture set is built from tileable FFT-filtered streak noise; lathe UVs run U along the brush direction and V across the profile arc, so the brushing wraps concentrically on the base, circumferentially around the stem and cone, and around the rim. The base top's UV pole is hidden under the deck.
- **Supporting materials:** `Reflector_SatinBrass` (satin brass, metallic 0.65, roughness 0.38, the same brushed normal map at 0.45), `Graphite_Matte` (rubber foot, socket and hinge seam) and `Bulb_Emissive`.
- **Studio (not exported):** a dusk-slate floor-to-wall cyclorama, key/fill/rim/top area lights plus a warm spill spot that reinforces the lamp's light pool in the Cycles renders. `model.glb` contains only the 14 `DeskLampSetup` meshes.
- **Web tuning:** `export_glb.py` sets browser-only emission values in memory before exporting: the bulb exports at strength 6.5 with a warmer colour and the reflector at 0.7, so both read as luminous in three.js, which has no global illumination. The saved `.blend` keeps the physical Cycles values. Viewers get `KHR_materials_emissive_strength`, tangent-space normal maps and the packed ORM texture.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the brushed-metal texture set (only needed if the recipe changes)
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend with geometry, modifiers, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_desk_lamp.py

# 3. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Profile,Cam_Detail,Cam_Glow 1.0 160

# 4. Export model.glb from DeskLampSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
desk-lamp/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{brushed_metal_orm, brushed_metal_normal}.png
├── renders/{hero, profile, detail, glow}.png
└── scripts/
    ├── make_textures.py
    ├── build_desk_lamp.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.47` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#424d5f` at intensity `0.565`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
