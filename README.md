# 3D Blender projects

Thirteen procedurally built 3D scenes, each in its own top-level folder and each viewable in [Model Room](apps/viewer).

## Projects

| Project | Model room | Web export | Notes |
| --- | --- | --- | --- |
| [chess-pawn](chess-pawn) | `/models/chess-pawn` | `model.glb` · 2.7 MB | Glossy red pawn on a 4×4 marble board, studio render |
| [coffee-mug](coffee-mug) | `/models/coffee-mug` | `model.glb` · 62 KB | Low-poly mug on an oak coaster |
| [desk-lamp](desk-lamp) | `/models/desk-lamp` | `model.glb` · 1.5 MB | Minimalist hinged desk lamp, emissive bulb |
| [dragon-dungeon](dragon-dungeon) | `/models/dragon-dungeon` | `model.glb` · 1.7 MB | Low-poly dungeon diorama |
| [illuminated-santa](illuminated-santa) | `/models/illuminated-santa` | `model.glb` · 9.5 MB | Illuminated Santa hero prop |
| [malaysian-mahjong](malaysian-mahjong) | `/models/malaysian-mahjong` | `model.glb` · 828 KB | Photo-exact mahjong table: 80 tiles (62 face-up, 18 face-down, two-high wall), herringbone felt, chips and dice |
| [rubber-duck](rubber-duck) | `/models/rubber-duck` | `model.glb` · 1.0 MB | Classic yellow rubber duck floating in a shallow refractive pool |
| [animated-windmill](animated-windmill) | `/models/animated-windmill` | `model.glb` · 8.1 MB | Rustic stone windmill with four lattice sails, looping hub animation |
| [wooden-bookshelf](wooden-bookshelf) | `/models/wooden-bookshelf` | `model.glb` · 3.1 MB | Walnut bookshelf with 70 books and a potted succulent, studio render |
| [node-forest](node-forest) | `/models/node-forest` | `model.glb` · 8.7 MB | Geometry Nodes low-poly forest diorama: 262 trees on 20×20 m noise hills, 3 m winding dirt path, exposed Density and Seed inputs |
| [mechanical-keyboard](mechanical-keyboard) | `/models/mechanical-keyboard` | `model.glb` · 1.9 MB | Compact 60% mechanical keyboard: 61 sculpted cream and graphite keycaps, orange Esc, recessed plate and USB-C |
| [floating-island](floating-island) | `/models/floating-island` | `model.glb` · 707 KB | Stylized low-poly floating island: pastel cottage, three pines, winding path, fence, pond and waterfall, five satellite rocks |
| [vintage-camera](vintage-camera) | `/models/vintage-camera` | `model.glb` · 3.1 MB | Vintage 35mm rangefinder camera: brushed silver body, pebbled leather wrap, knurled lens rings and blue-coated glass, studio render |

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
