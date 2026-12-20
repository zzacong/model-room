# 3D Blender projects

Nine procedurally built 3D scenes, each in its own top-level folder and each viewable in [Model Room](apps/viewer).

## Projects

| Project | Model room | Web export | Notes |
| --- | --- | --- | --- |
| [chess-pawn](chess-pawn) | `/models/chess-pawn` | `model.glb` · 2.7 MB | Glossy red pawn on a 4×4 marble board, studio render |
| [coffee-mug](coffee-mug) | `/models/coffee-mug` | `model.glb` · 62 KB | Low-poly mug on an oak coaster |
| [desk-lamp](desk-lamp) | `/models/desk-lamp` | `model.glb` · 1.5 MB | Minimalist hinged desk lamp, emissive bulb |
| [dragon-dungeon](dragon-dungeon) | `/models/dragon-dungeon` | `model.glb` · 1.7 MB | Low-poly dungeon diorama |
| [illuminated-santa-headless-1](illuminated-santa-headless-1) | `/models/illuminated-santa-headless-1` | `model.glb` · 10.3 MB | Tinsel Santa, Cycles renders |
| [illuminated-santa-headless-2](illuminated-santa-headless-2) | `/models/illuminated-santa-headless-2` | `model.glb` · 27.8 MB | Luminous Santa |
| [illuminated-santa-mcp](illuminated-santa-mcp) | `/models/illuminated-santa-mcp` | `model.glb` · 9.5 MB | Illuminated Santa hero prop |
| [malaysian-mahjong](malaysian-mahjong) | `/models/malaysian-mahjong` | `model.glb` · 10.9 MB | Tabletop still life + USDZ |
| [wooden-bookshelf](wooden-bookshelf) | `/models/wooden-bookshelf` | `model.glb` · 3.1 MB | Walnut bookshelf with 70 books and a potted succulent, studio render |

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
