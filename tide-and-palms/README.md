# Tide & Palms

A hidden tropical beach bar built in Blender 5.3 with a Poly Haven HDRI, PBR textures, trees, tropical groundcover, rocks and shells. Everything lives inside this folder. The scene rebuilds from script and resolves its assets relative to the project folder.

![Tide & Palms — final 1920×1080 render](renders/hero.png)

## Open & render

- **Scene:** `scene.blend` (open with Blender 5.3 or newer)
- **Final still:** `renders/hero.png`
- **Camera:** `Camera_BeachHero` — 31 mm, 3.25 m above the sand, gently tilted down, f/6.3 depth of field
- **Render:** Cycles on Metal GPU, 1920×1080, 256 samples (adaptive), OpenImageDenoise, AgX with Medium High Contrast
- The 77 external image paths are relative (`//assets/...`), so keep `assets/` next to the `.blend`. There are no missing files.

## What's in the scene

**Environment**

- Poly Haven **Qwantani Afternoon (Pure Sky)** 4K HDRI drives the sky, fill light and lagoon reflections; the sun is rotated to sit over the water and a matching key sun lamp adds crisp shadows.
- Sculpted sand terrain with a dry-to-wet Poly Haven sand blend at the waterline, a turquoise lagoon shader, procedural swell geometry, shoreline foam ribbons and two Poly Haven coastal rock outcrops out in the water.

**Poly Haven vegetation & rocks — 700+ plant instances**

- **7 coastal trees** (`island_tree_01`, `island_tree_02`, `tree_small_02`) crown the headland with a layered canopy behind the palapa roof.
- **~700 groundcover and dune-grass instances** — calathea, anthurium, ferns, two shrub species and Bermuda grass — are scattered across the headland, around the deck and along the beach.
- **Headland cliff and rocks:** `coastal_cliff_02`, four scaled `coast_rocks_03` shelves/sea stacks and `sand_rocks_small_01` at the cliff path.
- **8 lambis shells** and two hand-modelled cushion starfish sit in the foreground sand.

**Hero build**

- **11 coconut palms** with curved, ringed trunks and feathery, drooping crowns, UV-mapped with Poly Haven `palm_bark`.
- **Thatched “TIDE & PALMS” palapa:** brown-plank deck and bar top, individual bamboo bar poles and posts, thatch roof with ragged eave fringe and rafters, bamboo back-bar with 11 coloured bottles, three stools, string lights, warm practical lights and a painted teal-and-gold hanging sign.
- **Striped woven hammock** tied around the two hero palm trunks, with a cushion and tassels.
- **Three glossy longboards** (Lagoon Teal, Papaya Coral, Sunshine) with centre stringers, rail bands and retro deck bands.
- **Striped beach towel** with fringe and a straw sun hat.
- **Horizon details:** two sailing sloops and six gulls for scale and life.

## Poly Haven assets used (all CC0)

Source: [polyhaven.com](https://polyhaven.com). The MCP add-on's Poly Haven library switch was off in this Blender session, so `scripts/fetch_assets.py` pulls the same CC0 assets from Poly Haven's public API and the build scripts import them directly into Blender. All downloads and reuse are unrestricted under CC0.

| Type | Poly Haven asset | Resolution | Used for |
| --- | --- | --- | --- |
| HDRI | `qwantani_afternoon_puresky` | 4K HDR | Sky, fill light, lagoon reflections |
| Model | `island_tree_01` | 2K | Hero headland canopy |
| Model | `island_tree_02` | 2K | Headland canopy ×3 |
| Model | `tree_small_02` | 2K | Tall headland trees ×2 |
| Model | `anthurium_botany_01` | 2K | Tropical groundcover |
| Model | `calathea_orbifolia_01` | 2K | Tropical groundcover |
| Model | `fern_02` | 2K | Headland ferns and deck accents |
| Model | `grass_bermuda_01` | 2K | Dune oats, foreground grass, headland grass |
| Model | `shrub_02` / `shrub_04` | 2K | Shrubs and low cover |
| Model | `coastal_cliff_02` | 2K | Headland rock face |
| Model | `coast_rocks_03` | 2K | Rock shelf, sea stacks, beach boulder |
| Model | `sand_rocks_small_01` | 2K | Rocky sand patch at the cliff path |
| Model | `lambis_shell` | 2K | Scattered spider conch shells |
| Texture | `sand_01` | 4K | Dry sand (diffuse, normal, ARM, height) |
| Texture | `damp_beach_sand_02` | 2K | Wet tidal sand blend |
| Texture | `reed_roof_04` | 2K | Thatch roof and eave fringe |
| Texture | `bamboo_wall` | 2K | Bamboo posts, bar poles, back wall |
| Texture | `brown_planks_09` | 2K | Deck, counter, shelves, frame |
| Texture | `palm_bark` | 2K | Trunks of the 11 coconut palms |

`assets/manifest.json` lists every downloaded file; `assets/metadata/` has the Poly Haven info records.

## Folder layout

```
tide-and-palms/
├── scene.blend              # final scene (self-contained with assets/)
├── renders/
│   └── hero.png                      # final 1920×1080 Cycles still
├── assets/
│   ├── hdris/                        # Poly Haven HDRI
│   ├── models/                       # Poly Haven glTF models + textures
│   ├── textures/                     # Poly Haven PBR maps
│   ├── metadata/                     # Poly Haven asset info
│   └── manifest.json
├── scripts/
│   ├── fetch_assets.py               # download the CC0 Poly Haven assets
│   ├── export_web.py                 # web-optimized hero beach bar → model.glb
│   ├── rebuild_scene.py              # rebuild everything in a fresh Blender
│   ├── finalize_scene.py             # purge, relative paths, final render settings
│   ├── build_01_environment.py       # terrain, ocean, foam, HDRI, camera
│   ├── build_02_import_library.py    # import Poly Haven glTF prototypes
│   ├── build_03a_landscape.py        # cliff, rocks, island trees
│   ├── build_03b_vegetation.py       # scatter groundcover and grass
│   ├── build_04a_palms.py            # 11 coconut palms
│   ├── build_04b_palapa.py           # thatched bar and accents
│   ├── build_04c_hammock_surf.py     # hammock, boards, towel, shells, starfish
│   ├── build_05_details.py           # sailboats and gulls
│   ├── palm.py, common.py, instancing.py
└── references/                       # planting log, palm log, asset scan
```

## Model Room

`model.glb` is the web-friendly version of the hero beach bar used by Model Room. It keeps the palapa, nearby palms, hammock, longboards, beach props, sand terrain, lagoon, foam and horizon details. The multi-million-polygon headland scatter, bar planters and dune-grass cards stay in `scene.blend` only. `scripts/export_web.py` replaces the procedural shaders glTF cannot express with flat PBR colours, projects sand UVs and embeds WebP textures.

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b scene.blend --python scripts/export_web.py
```

The gallery frames the bar and nearby palms using `frameNodes` in `model.json`; the full lagoon and distant sailboats remain visible outside that focus box.

## Rebuild

```bash
python3 scripts/fetch_assets.py
blender --background --python scripts/rebuild_scene.py -- --render
```

`rebuild_scene.py` runs stages 01–05 and `finalize_scene.py`, then optionally renders the final PNG. The downloads are already in `assets/`, so `fetch_assets.py` skips existing files.

## Notes

- **Blender version:** 5.3.1, Cycles, Metal GPU.
- **Scene collections:** `00_Environment`, `01_Beach_Props`, `02_Palapa_Bar`, `02b_Palapa_Plants`, `03_Landscape_PolyHaven`, `03_Vegetation_PolyHaven`, `04_Palms`, `05_Seascape_Details`, plus the hidden `10_PolyHaven_Library` holding shared prototype meshes.
- **Poly Haven vs custom:** trees, groundcover, grass, cliff, rocks, shells, HDRI and textures are Poly Haven CC0. Coconut palms, palapa, hammock, surfboards, towel, hat, starfish, sailboats and gulls are original procedural models built from Poly Haven materials.
- **Viewport performance:** the Poly Haven trees and rock scans are very high-poly in their 2K glTF form. Instances share mesh data, so the `.blend` stays around 384 MB and renders in about 21 seconds on the Metal GPU.
