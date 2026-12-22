# Aurelia 35

A vintage 35mm rangefinder camera built procedurally in Blender 5.3 and lit as a studio product still. Brushed-silver top and bottom plates with rounded corners frame a wrap of black pebbled leather with raised front and back panels. A stepped lens barrel protrudes from the front — mount flange with slotted screws and a red index dot, a fine-knurled aperture ring, two deep concentric focus rings with evenly spaced ridges, brushed silver trim rings, a depth-of-field ring with cream scale ticks, and a convex blue-coated front element in front of dark baffles and a deep-blue inner element. The top deck carries a knurled silver advance dial, a knurled black shutter-speed dial, a cold accessory shoe, a concave chrome shutter button on a collar, and a framed counter window. The front fascia has a rectangular viewfinder window with two smaller rangefinder windows, a raised `AURELIA 35` badge, and the back has an eyepiece, film-door hinge and chrome latch. A swept chrome strap loop hangs from each side. Every surface, shader, light and camera is generated from code.

![Aurelia 35](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 3.1 MB, 84 meshes, 46,770 triangles, 11 materials, 5 packed PNG textures, no lights or cameras |
| `scene.blend` | Editable Blender source with the `VintageCamera` tree (`Body`, `Lens`, `TopDeck`, `Viewfinder`, `StrapLugs`), `Studio` and five named cameras |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/detail.png` · `renders/front.png` · `renders/top.png` · `renders/rear.png` | Lens-and-fascia close-up, orthographic front elevation, orthographic plan and rear three-quarter view |
| `assets/textures/` | Tileable web maps: `leather_{basecolor,normal,orm}.png` and `brushed_metal_{orm,normal}.png` |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/make_textures.py` | Generates the tileable leather and brushed-metal texture sets for the web export |
| `scripts/build_camera.py` | Procedural scene builder (body, lens, controls, viewfinders, strap loops, procedural materials, studio, cameras) |
| `scripts/check_scene.py` | Read-only geometry, shader and studio audit |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `VintageCamera` collection tree |

## The build

The camera body is 148.0 × 88.0 × 40.0 mm; with the lens, strap loops and raised dials the overall bounds are 158.8 × 81.7 × 99.0 mm. Geometry and studio live in separate collections; `Studio` is never exported.

- **Body (`Body`):** `Body_TopPlate` (z 68.0–88.0 mm) and `Body_BottomPlate` (z 0.0–11.0 mm) are lofted rounded-rectangle slabs with 10.5 mm corner radii and multi-ring rounded edges, finished in brushed silver. Between them `Leather_Band` wraps the core, with raised `Leather_FrontPanel` and `Leather_BackPanel` (121 × 49.6 mm, 4.5 mm corners) sitting 0.55 mm proud. A chrome tripod socket ring, dark socket well, thread step and two bottom screws sit flush under the base plate; the back leather edge carries a silver hinge tube with end shoes and a chrome latch with a black tab.
- **Procedural leather (`Leather_Black`):** a Voronoi F1 pebble-grain field (scale 29) feeds colour and roughness ramps, chained through two Bump nodes with a second fine Noise layer for pores. The base tones stay warm charcoal black (linear 0.003–0.027), roughness 0.46–0.82, with 0.13 sheen and a light coat. No image textures are used in `scene.blend`.
- **Procedural brushed silver (`Metal_BrushedSilver`):** anisotropic Noise stretched 25× along UV U via a Mapping node drives a roughness ramp (0.13–0.37) and a micro-groove Bump on a fully metallic warm-silver base (linear 0.615 / 0.607 / 0.578). Lathe UVs run U around the circumference and V along the profile, while box-projected UVs run U horizontally on plates and panels, so brushing wraps concentrically on trim rings and runs horizontally on the plates.
- **Lens (`Lens`):** mounted on the front face at x = −9.0 mm, z = 38.5 mm and protruding 39.3 mm. `Lens_MountFlange` (radius 27.4 mm, brushed silver) carries four slotted chrome screws and a red index dot. `Lens_ApertureRing` has 84 fine ridges (0.6 mm deep), `Lens_FocusRing_Main` 46 deep block ridges (1.3 mm deep), and concentric `Lens_FocusRing_Front` 56 ridges (1.0 mm deep), separated by brushed trim rings. `Lens_DOFRing` carries 30 cream ticks (one red index) on the front bezel; `Lens_FrontBarrel` is a closed annular shell around a 4.55 mm-thick biconvex front glass element (rim radius 19.2 mm, front curvature radius 78.0 mm, rear 119.7 mm, IOR 1.52, transmission 1.0, clear-coat with a subtle blue tint). Behind it sit a deep-blue coated inner element, two dark iris baffles, a dark baffle plate and the inner tube.
- **Top deck (`TopDeck`):** knurled silver advance dial (38 flutes, 12.2 mm ridge radius, dark groove ring and red index dot) on a brushed collar; knurled black shutter-speed dial (30 flutes, 8.6 mm ridge radius) with a brushed cap and cream index; chrome cold shoe with two overhanging rails and a front stop; concave chrome shutter button on a chrome collar over a dark gap ring, with a dark release socket in the dish; chrome counter bezel with a cream face and dark tick.
- **Viewfinder (`Viewfinder`):** front fascia carries the rectangular main window (22.7 × 10.3 mm dark glossy glass in a beveled chrome frame), a round rangefinder window and a smaller rectangular frame-line window, all with dark backing slabs. Raised dark enamel lettering reads `AURELIA` and `35`. The back carries a black beveled eyepiece frame with dark glass.
- **Strap loops (`StrapLugs`):** each side has a beveled chrome mount block and a closed swept elliptical chrome loop (2.35 mm × 6.3 mm centre-line radii, 1.42 mm tube), protruding to x = ±79.4 mm.
- **Studio (`Studio`, not exported):** a neutral warm-grey sweep, low grey world fill and eight area lights — warm key softbox, cool fill, overhead strip, narrow blue lens strip, low blue glass card for the convex highlights, warm and cool rim strips, and a backdrop wash — rendered through `AgX` with the `Punchy` look.
- **Cameras:** `Cam_Hero` (78 mm, 1600 × 1000, 24° azimuth, 16° elevation, 0.50 m) frames the front three-quarter view; `Cam_Detail` (85 mm) closes in on the lens and fascia; `Cam_Front` is an orthographic 1600 × 1000 front elevation (0.114 m frame); `Cam_Top` is an orthographic plan (0.128 m frame); `Cam_Rear` (78 mm) shows the back leather, eyepiece, hinge and latch.
- **Web export:** `export_glb.py` exports the 84 `VintageCamera` meshes only, with UVs and sharp-edge normals. glTF cannot carry procedural node graphs, so it swaps `Leather_Black` and `Metal_BrushedSilver` in memory for image-based twins wired to the maps from `make_textures.py` (base colour / normal / packed ORM). Because `KHR_materials_clearcoat` has no coat-tint channel, it also deepens the two lens glass base colours in memory for three.js. The saved `.blend` keeps the procedural graphs. Model Room uses exposure 1.0, environment intensity 0.9, no bloom and a `[0.45, 0.3, 1]` hero direction.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and audits the scene:

- `VintageCamera` splits into `Body` (16), `Lens` (26), `TopDeck` (24), `Viewfinder` (14) and `StrapLugs` (4); no modifiers remain and all 82 hard-surface meshes are closed solids (the two flat extruded text meshes are the only non-solid typography);
- overall bounds are 158.84 × 81.71 × 99.01 mm, with a 148.0 × 40.0 mm top plate ending at z = 88.0 mm and a bottom plate spanning z 0–11.0 mm;
- `Leather_Black` uses Voronoi, Noise and two Bump nodes with no image textures; `Metal_BrushedSilver` uses Mapping, Noise, Bump and a ColorRamp with no image textures and anisotropic scaling along U; both are assigned to the expected geometry;
- the lens protrudes 39.31 mm; the aperture and both focus rings are closed knurled solids with 84 / 46 / 56 ridges, and the 46 ridge corners of the main focus ring sit exactly on an even angular grid; the front glass is a closed transmissive solid (IOR 1.52, roughness 0.012, clear-coat), the inner element is a closed blue mirror, and the front bezel carries cream ticks plus a red index;
- all viewfinder parts, brand text, top-deck controls, shutter button, both strap loops and their mounts exist, with the loops centred on the body sides and closed;
- `Studio` holds eight area lights, the sweep and `Cam_Hero`, `Cam_Detail`, `Cam_Front`, `Cam_Top`, `Cam_Rear`, and all five web texture files are present.

`export_glb.py` confirms the GLB: 84 meshes and nodes, 46,770 triangles (lens 25,756, top deck 8,798, body 4,696, strap lugs 3,960, viewfinder 3,560), 158.84 × 81.71 × 99.01 mm bounds, 11 materials, 5 images and no animations or cameras; extensions used are `KHR_materials_clearcoat`, `KHR_materials_transmission`, `KHR_materials_specular` and `KHR_materials_ior`. The gallery card and model page were verified in Model Room with Ardia in Hero, Front, Side and Top views with no console errors.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Regenerate the web texture maps (only needed if the recipe changes)
"$BLENDER" -b --factory-startup --python scripts/make_textures.py

# 2. Rebuild scene.blend with geometry, procedural materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_camera.py

# 3. Audit collections, geometry, procedural shaders, optics and studio
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 4. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Front,Cam_Top,Cam_Rear 1.0 128

# 5. Export model.glb from the VintageCamera collections and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
vintage-camera/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{leather_basecolor, leather_normal, leather_orm, brushed_metal_orm, brushed_metal_normal}.png
├── renders/{hero, detail, front, top, rear}.png
└── scripts/
    ├── make_textures.py
    ├── build_camera.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#b5b6bc` at intensity `1.319`.
- Lights: 0 directional, 8 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
