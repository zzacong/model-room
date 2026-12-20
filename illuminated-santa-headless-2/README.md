# Luminous Santa

A life-size illuminated Santa photo-op figure, built from scratch after a night-street reference. Everything is authored procedurally in Blender 5.3 with Cycles, then exported as a single web model.

![Luminous Santa](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres) used by Model Room |
| `scene.blend` | Blender 5.3 source scene |
| `renders/hero.png` | Final 1500 × 2000 Cycles still |
| `references/reference.jpg` | Original reference photo |
| `scripts/build_scene.py` | One-file procedural builder, exporter and renderer |
| `model.json` · `thumbnail.webp` | Gallery metadata and card image |

The gallery hides the street, columns and portico when viewing this model so the figure and platform stay in frame. The export also stores browser-safe linear base colours under each material's `glb_base` extras; the shared viewer reads them to keep tinted tinsel from washing out.

## The build

- **Prop:** 1.97 m plus a 0.075 m platform. Red coat, flared skirt, puffed sleeves, tinsel mittens, medallions, placket, belt, hood, floppy hat, pom-pom, trousers and openwork gold boots over a dark armature cage.
- **Tinsel & light:** 69,433 tapered fibre strands (35,230 red, 28,379 cool-white, 5,824 gold) and 4,049 emissive LED bulbs (1,985 red, 1,541 near 7000 K, 523 near 2800 K).
- **Person inside:** sculpted head with glasses, dark hair, shirt and white sneakers peeking out beside the boots.
- **Set:** painted plywood platform with scuffs and a brass plaque, wet asphalt, fluted columns, portico, warm streetlamp, garland and bokeh bulbs.
- **Cycles setup:** 50 mm lens at eye level, f/1.6, 160 samples, AgX Medium High Contrast, two-pass Fog Glow compositor. A deterministic seed (`4400`) rebuilds the same scene, model and render.

## Rebuild

Run from this folder:

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# Full rebuild: scene.blend + model.glb + renders/hero.png
"$BLENDER" -b --factory-startup --python scripts/build_scene.py -- --samples 160

# Fast preview, no GLB export
"$BLENDER" -b --factory-startup --python scripts/build_scene.py -- \
  --preview --no-export --samples 32 --width 640 --height 854

# Skip the render or the export
"$BLENDER" -b --factory-startup --python scripts/build_scene.py -- --no-render --no-export
```

Other flags: `--output path`, `--exposure`, `--fstop`, `--glare-strength`.

## Layout

```text
illuminated-santa-headless-2/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/hero.png
├── references/reference.jpg
└── scripts/build_scene.py
```

## Notes

- This is a stylised interpretation of the reference, not photogrammetry; the person inside is a simple procedural likeness.
- The `.blend` carries more physical detail than glTF can: procedural noise tinsel shaders, volumetric-free Fog Glow, shadows and emissive light interaction. The web model approximates them in real time.
