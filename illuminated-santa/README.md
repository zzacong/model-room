# Illuminated Santa

A procedural, real-world-scale Blender build of a life-size illuminated Santa photo-op figure, with a night-street set, Cycles hero render and a clean web export of the hero prop.

![Illuminated Santa](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export: Santa prop, person and platform (glTF 2.0 binary) |
| `scene.blend` | Blender 5.3 master scene with packed textures, lights, street, camera and compositor |
| `renders/hero.png` | Final 1600 × 2000 Cycles still |
| `references/reference.jpg` | Original reference photo |
| `assets/textures/` | Source normal and plywood maps used by the builder |
| `scripts/` | Procedural builders, texture generator and GLB exporter |
| `model.json` · `thumbnail.webp` | Gallery metadata and card image |

## The build

- **Figure:** 1.95 m on a 6 cm plywood riser. Red tinsel coat with flared skirt, placket, pom buttons, belt, hem trim, cool-white trousers, rounded cuffs, shoulder puffs, hood, floppy hat, gold lattice boots and a visible dark-steel armature.
- **Lights & tinsel:** 3,614 LED bulbs (1,376 red, 1,373 cool white, 865 warm gold) as real emissive geometry, plus tinsel fibres, cables and a wire cage.
- **Person inside:** stylised head with dark hair and black-rimmed glasses, charcoal shirt and white sneakers beside the boots.
- **Cycles setup:** 1600 × 2000, 192 samples, AgX Punchy, Fog Glow compositor. The `.blend` also contains the night street and lighting rig; `model.glb` deliberately exports only `Hero_Prop`, `Ajay_Human` and `Set_Platform` so it loads cleanly in the browser.

## Rebuild

Run from this folder. The builders use paths relative to their own location.

Inside Blender 5.3 (with the file-execution environment you normally use for this project):

```python
exec(compile(open('scripts/build_all.py').read(), 'build_all.py', 'exec'))
# then, after saving/rendering the scene:
exec(compile(open('scripts/export_glb.py').read(), 'export_glb.py', 'exec'))
```

Or from the command line:

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
"$BLENDER" -b --python scripts/build_all.py
"$BLENDER" -b scene.blend --python scripts/export_glb.py
```

`build_all.py` writes `scene.blend`, regenerates `assets/textures/` and points the render output at `renders/hero.png`. `export_glb.py` writes `model.glb`.

## Layout

```text
illuminated-santa/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/
├── references/reference.jpg
├── renders/hero.png
└── scripts/
    ├── build_all.py
    ├── build_prop.py
    ├── build_human.py
    ├── build_set.py
    ├── santa_lib.py
    ├── textures.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.34` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#141927` at intensity `0.906`.
- Lights: 0 directional, 11 soft spot and 1 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
