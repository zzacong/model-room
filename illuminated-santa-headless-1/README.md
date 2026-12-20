# Tinsel Santa

A life-size illuminated street-corner Santa: a 1.94 m wire-frame figure wrapped in red, cool-white and gold LED tinsel, with a sculpted head-and-shoulders inside the hood, standing on a pale plywood platform. Built procedurally in Blender 5.3 and rendered with Cycles.

![Tinsel Santa](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres) used by Model Room |
| `scene.blend` | Blender 5.3 master scene |
| `renders/` | Six final Cycles stills and `render_meta.json` |
| `references/reference.jpg` | Original night-street reference photo |
| `model.json` · `thumbnail.webp` | Gallery metadata and card image |
| `scripts/` | Scene builder, render script and web export |

The gallery hides the arcade, street and distant lamps when viewing this model so the figure stays in frame. Those nodes are still present in `model.glb`.

## The build

- **Figure:** ~1.94 m to the top of the hat. Hidden wire armature, red tinsel coat with flared skirt, puffed sleeves, cool-white trim, placket, belt, hood rim, hat brim, pom-pom and trouser legs, plus gold boots on dark soles.
- **Tinsel & lights:** 83,800 individually modelled three-sided tinsel fibre prisms and 2,524 low-poly LED bulbs. Red LEDs sit around 640 nm, cool-white near 7000 K and gold near 2800 K.
- **Human:** voxel-fused sculpted head with dark swept hair, black-rimmed glasses, charcoal shirt and white sneakers visible beside the boots. This is an original stylised sculpt, not a scan of the person in the reference.
- **Stage:** painted plywood platform, asphalt foreground, raised sidewalk, stone arcade, streetlamp and sconces. Cycles setup: 50 mm full-frame, AgX, Fog Glow compositor and 128–176 samples depending on the shot.

## Rebuild

Run from this folder:

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Master scene (saves scene.blend)
"$BLENDER" -b --python scripts/build_santa.py

# 2. Cycles stills into renders/ (hero, threequarter, closeup, lowangle, detail, armature)
"$BLENDER" -b scene.blend --python scripts/render_scenes.py -- --shots all

# 3. Web-optimised model.glb (thinner tinsel, simplified LEDs, glTF-safe materials)
"$BLENDER" -b scene.blend --python scripts/export_web_model.py
```

`scripts/santa_lib.py` holds the shared geometry, tinsel, LED and material helpers. The export step only changes the in-memory copy and never overwrites `scene.blend`.

## Layout

```text
illuminated-santa-headless-1/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/            # six Cycles stills + render_meta.json
├── references/reference.jpg
└── scripts/            # build_santa.py, santa_lib.py, render_scenes.py, export_web_model.py
```
