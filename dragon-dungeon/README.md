# The Emerald Warden

A low-poly dungeon diorama: a jewel-green dragon guards a pot of gold inside a ruined stone chamber, lit by torchfire and a cold blue gate. Everything is generated procedurally in Blender 5.3.

![The Emerald Warden](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres) used by Model Room |
| `scene.blend` | Editable Blender source scene |
| `renders/hero.png` | Final still |
| `model.json` · `thumbnail.webp` | Gallery metadata and card image |
| `scripts/build_dungeon.py` | Procedural scene builder |
| `scripts/render_hero.py` | Headless hero renderer (GPU with CPU fallback) |
| `scripts/export_glb.py` | Headless GLB exporter for collections `01`–`06` |

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend (also sets the render output to renders/hero.png)
"$BLENDER" -b --python scripts/build_dungeon.py

# 2. Render the still on GPU (writes renders/hero.png)
"$BLENDER" -b scene.blend --python scripts/render_hero.py

# 3. Export model.glb from the six diorama collections
"$BLENDER" -b scene.blend --python scripts/export_glb.py -- model.glb
```

The export excludes lights, cameras and the backdrop plane. `ANCHOR_*` empties are included as named nodes for anyone who wants to attach labels or hotspots later.

## Layout

```text
dragon-dungeon/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/hero.png
└── scripts/{build_dungeon.py, render_hero.py, export_glb.py}
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1.04`, saturation `0.12`, bloom `0.3` at threshold `2.0`, environment `0.15`.
- Fill: ambient `#050b16` at intensity `1.404`.
- Lights: 0 directional, 5 soft spot and 5 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
