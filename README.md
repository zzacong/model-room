# 3D Blender projects

Six procedurally built 3D scenes, each in its own top-level folder and each viewable in [Model Room](apps/viewer).

## Projects

| Project | Model room | Web export | Notes |
| --- | --- | --- | --- |
| [dragon-dungeon](dragon-dungeon) | `/models/dragon-dungeon` | `model.glb` · 1.7 MB | Low-poly dungeon diorama |
| [illuminated-santa-headless-1](illuminated-santa-headless-1) | `/models/illuminated-santa-headless-1` | `model.glb` · 10.3 MB | Tinsel Santa, Cycles renders |
| [illuminated-santa-headless-2](illuminated-santa-headless-2) | `/models/illuminated-santa-headless-2` | `model.glb` · 27.8 MB | Luminous Santa |
| [illuminated-santa-mcp](illuminated-santa-mcp) | `/models/illuminated-santa-mcp` | `model.glb` · 9.5 MB | Illuminated Santa hero prop |
| [malaysian-mahjong](malaysian-mahjong) | `/models/malaysian-mahjong` | `model.glb` · 10.9 MB | Tabletop still life + USDZ |
| [tide-and-palms](tide-and-palms) | `/models/tide-and-palms` | `model.glb` · 26.3 MB | Web-optimized hero beach bar |

## Shared project layout

```text
<project>/
├── model.json          # gallery metadata + optional viewer overrides
├── model.glb           # canonical web model
├── thumbnail.webp      # gallery card
├── scene.blend         # Blender source
├── README.md
├── scripts/            # build, export and render scripts
├── assets/             # build inputs (when needed)
├── references/         # source photo, reference material
├── renders/            # final stills (hero.png + extras)
└── exports/            # optional non-web deliverables (e.g. USDZ)
```

Only the folders a project needs are present. Every script resolves the project root relative to itself, so scripts can run from any working directory.

## Model Room

```sh
cd apps/viewer
pnpm install
pnpm dev
```

See [apps/viewer/README.md](apps/viewer/README.md) for routes, metadata options and how the catalog is generated.
