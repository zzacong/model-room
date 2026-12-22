# Crimson Gambit

A glossy crimson chess pawn standing on a 4×4 black-and-white marble board, built procedurally in Blender 5.3 and lit as a studio product still. The 14.75 cm lacquer-red pawn rises from a 60 mm flared foot over a 28 cm stone-inlaid slab; every surface, shader, light and camera is generated from code.

![Crimson Gambit](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 2.7 MB, 2 meshes, 26,028 triangles, 3 materials, 2 embedded textures, no lights or cameras |
| `scene.blend` | Editable Blender source with the procedural marble shader, `PawnSetup` and `Studio` collections |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still, framed on the rule of thirds |
| `renders/detail.png` · `renders/profile.png` · `renders/top.png` | Lacquer close-up, orthographic front elevation and orthographic plan of the 4×4 board |
| `assets/textures/board_basecolor.png` | 2048 × 2048 sRGB albedo baked from the procedural board shader |
| `assets/textures/board_orm.png` | 1024 × 1024 baked roughness map (R=1 occlusion, G=roughness, B=0 metallic) |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/build_pawn.py` | Procedural scene builder (lathe profile, board, shader nodes, studio, cameras) |
| `scripts/bake_board.py` | Bakes the procedural marble-checker node tree into the two web textures |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `PawnSetup` collection |

## The build

Overall size is 28.0 × 28.0 × 16.55 cm. Geometry and studio live in separate collections; `Studio` is never exported.

- **Pawn (`Pawn`):** one closed 96-sided lathe mesh revolved around Z from a 136-point `(r, z)` profile. Hand-tuned cubic Béziers trace a rounded 60 mm foot, a concave flare into a swelled tapered body, a waist, a turned bead collar and neck, and a 45 mm near-spherical head. Every face is smooth shaded, so the silhouette is clean from every angle. Exports as 25,728 triangles.
- **Board (`Board`):** a 28 × 28 × 1.8 cm slab with a 2.2 mm four-segment bevel and area-weighted normals. The flat top is the marble material with planar 0..1 UVs; the bevel lip, sides and underside use a satin ebony lacquer (`Board_Edge_Ebony`). It sits on Z=0 and the pawn's foot meets the top at Z=1.8 cm.
- **Glossy red lacquer (`Pawn_LacquerRed`):** Principled BSDF with a deep crimson base (sRGB 166 / 10 / 26), roughness 0.17 and a full clearcoat (weight 1.0, roughness 0.025), which exports as `KHR_materials_clearcoat`.
- **Procedural marble checker (`Board_MarbleChecker`):** pure shader nodes on the board's UVs. `UV × 4` is floored, split into cell indices, summed and taken modulo 2 to produce the 4×4 checker parity. Two independent stone layers each rotate and scale the UVs, bend them with a 2-D noise vector, then drive a triangular-wave band texture and two colour ramps:
  - *White Calacatta:* warm ivory with taupe-grey veins; roughness falls from 0.33 in the veins to 0.125 in the polished field.
  - *Black Marquina:* inky charcoal with fine pale calcite veins; roughness falls from 0.31 on the veins to 0.095.
  A RGBA Mix and a float Mix pick the stone and its roughness with the checker parity; the BSDF adds a light 0.28 polish coat. The saved `.blend` keeps this graph untouched.
- **Studio (`Studio`, not exported):** a seamless slate-grey cyclorama (floor, quarter-circle cove, back wall) and a classic three-point rig — a warm 17 W key softbox camera-left, a cool 5 W fill camera-right, and a 20 W narrow rim strip back-right — over a low blue-grey world fill. `AgX` with the `Punchy` look keeps the red saturated.
- **Cameras:** `Cam_Hero` (93.5 mm, 1600 × 1000, 26° azimuth, 11.5° elevation) is shifted with the lens so the pawn's crown lands at x = 0.335, y = 0.330 from the top — the left vertical third and upper horizontal third — while the full board stays inside the frame (x 0.177–0.872, y 0.648–0.932). `Cam_Detail` is an 85 mm close-up of the head and collar, `Cam_Profile` an orthographic front elevation, and `Cam_Top` an orthographic plan of the board.
- **Web export:** glTF has no procedural shaders, so `bake_board.py` bakes the live node graph through emission passes into albedo and roughness maps (the ORM's G channel feeds the glTF `metallicRoughnessTexture`). `export_glb.py` swaps the board's top material for an in-memory image-based twin wired to those textures, keeping the procedural material in `scene.blend`. Model Room uses a 0.9 exposure, 0.54 environment intensity and a `[0.52, 0.40, 0.76]` hero direction to keep the lacquer deep red.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_pawn.py

# 2. Bake the procedural board shader into assets/textures/ (only needed if the graph changes)
"$BLENDER" -b scene.blend --python scripts/bake_board.py

# 3. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Profile,Cam_Top,Cam_Detail 1.0 128

# 4. Export model.glb from PawnSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
chess-pawn/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{board_basecolor, board_orm}.png
├── renders/{hero, detail, profile, top}.png
└── scripts/
    ├── build_pawn.py
    ├── bake_board.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#959ead` at intensity `0.565`.
- Lights: 0 directional, 3 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
