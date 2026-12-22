# Coffee Break

A stylized low-poly coffee mug on a circular oak coaster, built procedurally in Blender 5.3. A ten-centimetre faceted ceramic mug with a swept handle and hollow interior holds dark coffee at 80% height; it sits on a twelve-centimetre warm oak coaster. Everything is solid colour, flat shaded, and generated from code.

![Coffee Break](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 62 KB, three meshes, three solid-colour materials, no textures |
| `scene.blend` | Editable Blender source scene with `CoffeeSetup` and `Studio` collections |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still |
| `renders/top.png` · `renders/profile.png` | Orthographic plan and profile views documenting the fill level and proportions |
| `model.json` · `thumbnail.webp` | Gallery metadata and 1600 × 1000 card image |
| `scripts/build_mug.py` | Procedural scene builder (geometry, materials, studio, cameras) |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for the `CoffeeSetup` collection |

## The build

- **Mug (`Mug`):** 10.0 cm tall, 8.16 cm across the rim and 6.8 cm across the foot, a 16-sided lathe profile with chamfered foot and softly rounded lip. A 14-segment cubic Bézier handle sweeps an 8-sided oval tube from the lower to the upper wall; both end caps are buried inside the ceramic thickness, so the handle joins cleanly with no gap and never pokes into the cavity. All faces are flat shaded.
- **Coffee (`Coffee`):** 32-sided disc, 6.72 cm across, with its surface 8.0 cm above the mug base — exactly 80% of the mug's height and 2.0 cm below the rim. Its edge overlaps the tapered inner wall so no seam can show.
- **Coaster (`Coaster`):** 12.0 cm diameter and 1.0 cm thick, a 32-sided lathe with chamfered edges and one shallow concentric turned groove on top.
- **Materials:** simple solid colours, no textures — matte ceramic white (`#F4F0E8`, roughness 0.46), dark roast brown (`#341D11`, roughness 0.16) and warm oak (`#A67244`, roughness 0.60).
- **Studio:** sage tabletop, warm key softbox, cool fill, warm rim and a small glint light placed on the hero camera's mirror direction for the coffee sheen. The `Studio` collection is never exported; `model.glb` contains only `Mug`, `Coffee` and `Coaster`.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend with geometry, materials, lights and cameras
"$BLENDER" -b --factory-startup --python scripts/build_mug.py

# 2. Render the final stills into renders/ (optional: camera list, scale, samples)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Top,Cam_Profile 1.0 128

# 3. Export model.glb from CoffeeSetup and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
coffee-mug/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, top, profile}.png
└── scripts/
    ├── build_mug.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#a2aaa4` at intensity `0.471`.
- Lights: 0 directional, 5 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
