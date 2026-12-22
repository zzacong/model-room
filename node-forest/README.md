# Hollowpine Trail

A procedural low-poly forest diorama built entirely by one Geometry Nodes modifier in Blender 5.3. A 20 × 20 m slab of gently rolling, noise-sculpted hills carries a 3 m wide winding dirt path from edge to edge, 262 instanced trees drawn from three prototypes — dark teal pines, round autumn deciduous trees (olive, gold, amber and burnt orange) and bare grey snags — a rocky knoll with a boulder clearing, and five layers of ground cover. The modifier exposes two inputs, **Density** and **Seed**, so the whole forest can be re-scattered without touching a single node. Every mesh, vertex colour, material, light and camera is generated from code.

![Hollowpine Trail](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 8.7 MB, 1 node / 1 mesh / 1 primitive, 81,076 triangles, 1 vertex-coloured material, 0 textures, no lights or cameras |
| `scene.blend` | Editable Blender source (206 KB): the `NodeForest` object with the live `Forest Generator` modifier, its 7 Geometry Nodes groups, the `Path_Centerline` guide, 8 prototypes and the render-only `Studio` |
| `renders/hero.png` | Final 1600 × 1000 (16:10) Cycles hero still |
| `renders/path.png` · `renders/knoll.png` · `renders/top.png` | Trail-level view through the trees; boulder-outcrop close-up; near-top view of the full tile and S-curved path |
| `model.json` · `thumbnail.webp` | Gallery metadata with viewer overrides and 1600 × 1000 card image |
| `scripts/build_node_forest.py` | Procedural builder: prototypes, guide curve, Geometry Nodes graph, material, studio, cameras, render settings |
| `scripts/check_scene.py` | Read-only audit: node graph, terrain, measured path width, tree scatter constraints, Density and Seed behaviour |
| `scripts/render_views.py` | Headless Cycles renderer for the named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter for `NodeForest`, plus mesh / attribute / colour readback |
| `README.md` | This file |

## The build

Everything visible in the export comes from the `Forest Generator` modifier on the `NodeForest` object. The node tree is split into seven named groups (495 nodes total): `NF Forest Generator` (public inputs, joins the three branches), `NF Terrain Surface`, `NF Terrain Slab`, `NF Path Field`, `NF Tree Scatter`, `NF Ground Cover` and `NF Realize Tint`. The base mesh is a single placeholder vertex; no geometry is baked or cached.

### Modifier inputs

- **Density** (Float, default `1.0`, range `0.0–2.0`): multiplies the Poisson density factor (`Density × 0.56`, clamped to 1). At `1.0` it scatters 262 trees; `0.5` gives 138; `0.0` removes every tree while leaving terrain and ground cover intact; `2.0` packs in 463 trees. It does not affect the terrain, path or ground cover.
- **Seed** (Int, default `11`, range `0–9999`): drives the Poisson distribution, and all per-point random values (variant, scale, Z rotation, tint) and the ground-cover layers. Changing it to `29` relocates the forest (276 trees) while every slope and path constraint still holds; restoring `11` reproduces the original 262-tree layout exactly.

### Terrain (`NF Terrain Surface`, `NF Terrain Slab`)

- A 73 × 73 vertex grid spans exactly 20 × 20 m, triangulated with fixed alternating diagonals (72 × 72 cells = 10,368 top triangles, 0.278 m facets).
- Height is two octaves of 3D Perlin noise — a broad scale-0.125 layer mapped to ±0.66 m and a detail scale-0.36 layer mapped to ±0.17 m — plus a smoothstep-bell rocky knoll centred at (−6.1, 0.6) with radius 2.6 m and height 1.9 m. The top surface ranges from z = −0.40 m to +2.30 m; the median slope is 9.9° with a 90th percentile of 19.4°. The knoll's flanks reach 50.5°, giving 19.67 m² of faces steeper than 30° (389 triangles).
- Boundary edges are extruded twice to form the cut sides: a 0.42 m topsoil band that follows the terrain edge and a bedrock band down to a flat underside at z = −1.35 m, closed by one 20 × 20 m face. Soil and bedrock cover 33.6 m² and 91.4 m².
- Face colours are evaluated on the face domain and written to a per-corner linear colour attribute `Col`, so each facet is flat-shaded: five-stop grass ramps blended from two noise octaves and white-noise jitter, a worn shoulder band that fades over 1.05 m beyond the dirt edge, a warm tan dirt ramp that darkens toward the path edge and lightens along the centre, a five-stop slate/granite ramp with mossy patches on rock faces, warm layered soil, and cool grey-brown bedrock. Every top face also stores `surf_type` (`0` grass, `1` dirt, `2` rock, `3` soil, `4` bedrock, `5` bottom) for the audit script.

### Winding dirt path (`Path_Centerline`, `NF Path Field`)

- `Path_Centerline` is a poly curve sampled at 0.30 m from a Catmull-Rom spline (85 points) running from the south edge at x ≈ −3.3 m, swinging east to x = 2.3 m, straight through the origin, west to x = −1.9 m and out the north edge at x ≈ 1.9 m. It is drawn as a viewport guide draped just above the terrain and excluded from render and export.
- `NF Path Field` flattens both the polyline and the sample point to z = 0 and measures plan-view distance with Geometry Proximity, so the corridor never pinches or widens on hills. A noise wobble of ±0.28 m breaks up the straight 1.5 m half-width (3.0 m total).
- Measured against the evaluated mesh at 36 stations along the path, the dirt band is 3.05 m wide on average (2.52–3.64 m across stations, the variation coming from the triangle discretisation and edge wobble), covers 76.0 m² and has dirt on the centreline at every station.

### Tree scatter (`NF Tree Scatter`)

- Trees sit on a Poisson-disk distribution (`Distance Min` 0.46 m, `Density Max` 6.0). Faces are pre-filtered with a Selection field that keeps only `normal.z > cos 30°` and faces inside a 0.45 m extra inset from the tile border.
- Points are then deleted when their path edge-distance is under 0.85 m (keeping trunks at least ~2.1 m from the centreline, well outside the 3 m path) or inside the 3.55 m knoll clearing. At defaults the closest trunk is 2.30 m from the centreline and the steepest face under any tree is 24.5°.
- Each surviving point picks a variant (46% pine, 34% deciduous, 20% dead), a uniform scale from 0.70–1.30, a Z rotation from 0–2π, and a foliage tint colour. `Instance on Points` draws from the three `TreePrototypes` via `Collection Info` (separate children, reset children); the instances are realized and the variant-specific tint multiplies the prototype colour on foliage-flagged faces, so deciduous crowns range from olive green through gold to burnt orange while trunks keep their bark colour.
- **Prototypes** (flat-shaded, one `Col` attribute and a `tintmask` per corner): `Tree_0_Pine` 4.50 m, 152 tris — root-flared trunk and four zig-zag skirt cone tiers in deep teal-green; `Tree_1_Deciduous` 3.58 m, 246 tris — forked trunk and four faceted canopy blobs (one 80-triangle main blob plus three 20-triangle side/top blobs) in pale gold ready for tinting; `Tree_2_Dead` 3.88 m, 248 tris — kinked six-sided trunk and eight bare forked branches with bleached tips.
- At the saved defaults the modifier places **262 trees**: 118 pines, 93 deciduous, 51 dead (53,462 triangles). Stored point attributes (`nf_tid`, `nf_origin`, `nf_variant`, `nf_scale`, `nf_rot`) ride through realization so `check_scene.py` can verify every instance; `nf_tint` and `tintmask` are consumed by `NF Realize Tint`.

### Ground cover (`NF Ground Cover`)

Five independent scatter layers share the same `Seed` input, each realized and tinted through `NF Realize Tint`:

1. **Steep boulders** — ~22 rocks (`Rock_0_Boulder` 80 tris, `Rock_1_Crag` 100 tris) scattered at 0.95 / m² on faces steeper than 30°, which puts them on the knoll; scales 0.55–1.17 and small tilts.
2. **Meadow rocks** — a handful of smaller grey boulders on gentle ground, kept 0.45 m beyond the path shoulder.
3. **Stepping stones** — ~6 flattened boulders set 0.32–1.12 m inside the dirt edge, compressed vertically and tinted warm.
4. **Shrubs** — ~12 low bushes at 0.085 / m²: `Bush_0_Shrub` (three angular green blobs) and `Bush_1_Bracken` (four golden low blobs tinted with the same autumn ramp as the deciduous trees).
5. **Grass tufts** — ~689 `Tuft_0_Grass` clumps (six three-triangle blades each, 18 tris) at 2.3 / m², leaving only a narrow clearing margin at the path edge.

### Material, export and studio

- **`Forest_Matte`** is the only material: a Principled BSDF (roughness 0.86, metallic 0) fed by a Color Attribute node reading `Col`, double-sided for the grass blades. No textures or images are used. The exported GLB carries `POSITION`, `NORMAL` and normalized `COLOR_0` only, with no extensions.
- **Export:** `export_glb.py` selects only `NodeForest`, evaluates the modifier and writes one mesh (81,076 triangles, 242,074 vertices after flat-shading splits, 27,340 unique colours). glTF bounds are 20.96 × 7.68 × 21.01 m — the terrain is exactly 20 × 20 m and the extra 0.5 m in X and Z is tree canopy overhanging the slab edge.
- **Studio** (render only, never exported): 440 m matte ground plane at z = −1.37 m, warm sun (4.6, 2.2° disc, colour 1.0/0.87/0.70) raking from the front-left, a 1500 W cool sky fill, a 620 W warm bounce light and a soft blue-grey world. `Cam_Hero` (1600 × 1000, 50 mm, 24° azimuth, 37° elevation, 53.5 m), `Cam_Path` (1600 × 1000, 34 mm at the trail entrance), `Cam_Knoll` (1600 × 1000, 38 mm looking into the boulder pile), `Cam_Top` (1400 × 1000, 42 mm, 72° elevation).
- **Model Room:** `model.json` uses order 12, a wide card, accent `#7FAF58`, exposure 0.95, bloom 0, environment intensity 0.85 and hero direction `[0.38, 0.72, 1]`.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 72 assertions:

- **Graph:** `NodeForest` has one `NODES` modifier named `Forest Generator` on `NF Forest Generator`; all six helper groups exist; `Density` (float, default 1.0, min 0) and `Seed` (int, default 11) are exposed interface inputs; the terrain group has multiple noise textures; tree scatter uses Poisson distribution, compares face normals against cos 30° and uses a random scale range of 0.7–1.3; the path field uses Geometry Proximity and subtracts a 1.5 m half-width.
- **Terrain and slab:** 20 × 20 m in plan, 400.00 m² plan area (412.96 m² on the slopes), flat underside at z = −1.35 m, top z −0.40 to +2.30 m, median slope 9.9° and p90 19.4°; the knoll contributes 19.67 m² of faces steeper than 30°; soil, bedrock, bottom faces and one used material (`Forest_Matte`, reading `Col`, roughness 0.86, no image textures) are all present.
- **Path:** centreline passes through the tile centre (0.000 m); all 36 stations have dirt on the centreline; measured width 3.05 m mean, 2.52–3.64 m range; every dirt face centre lies within 1.73 m of the centreline.
- **Trees:** 262 trees ≥ 200; pine 118 / deciduous 93 / dead 51; scales 0.700–1.296 (all in 0.70–1.30); 256 distinct Z rotations spread evenly over six 60° bins; closest trunk 2.30 m from the centreline; all origins inside the tile (max 9.25 m) and on terrain faces gentler than 30° (steepest under a tree 24.5°); per-tree height matches prototype height × scale to within 0.0000 m (uniform scale, upright Z-only rotation); median heights put pines tallest (4.54 m), then dead (3.62 m) and deciduous (3.52 m).
- **Cover:** all five layers present (1,800 steep-boulder tris, 460 meadow-rock tris, 520 path-stone tris, 910 shrub tris, 12,402 grass-tuft tris); boulders cluster within 2.83 m of the knoll centre; stepping stones stay within 1.30 m of the centreline; meadow rocks, shrubs and tufts stay clear of the path.
- **Inputs (in memory only, then restored):** Density 0.5 → 138 trees with ground cover unchanged; Density 0 → 0 trees with slab and cover intact; Density 2.0 → 463 trees with all three variants; Density 1.0 → 262 again. Seed 29 → 276 trees, relocating the forest while keeping path clearance (2.26 m), slope clearance (max 24.3°), scales and rotations valid; Seed 11 → identical origins to the original.

`scripts/export_glb.py` reads the GLB back and confirms one node (`NodeForest`), one mesh with one primitive, 81,076 triangles, 242,074 vertices, one double-sided material, no images/textures/animations/cameras and no glTF extensions; `COLOR_0` is normalized ushort VEC4 with 27,340 unique colours; bounds are 20.959 × 7.68 × 21.007 m.

Model Room was verified with Ardia against a fresh production build on `127.0.0.1:4173`: the gallery lists 10 scenes and the Hollowpine Trail card (8.7 MB, wide 1600 × 1000 thumbnail) loads and links to `/models/node-forest`; the model page loads with `aria-busy="false"`, a live WebGL canvas and no console errors or unhandled rejections; Hero, Front, Side, Top, Spin and Reset controls respond; the GLB download link returns HTTP 200 (8,720,500 bytes, `model/gltf-binary`); and `/models/animated-windmill` still loads unchanged. `pnpm format:check`, `pnpm lint`, `pnpm typecheck` and `pnpm build` all pass.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend (Geometry Nodes graph, prototypes, guide curve, studio, cameras)
"$BLENDER" -b --factory-startup --python scripts/build_node_forest.py

# 2. Audit the graph, terrain, path, trees and modifier inputs
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/ (optional: cameras, scale, samples, output dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Path,Cam_Knoll,Cam_Top 1.0 128

# 4. Export model.glb from NodeForest and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 5. Refresh the Model Room catalog and production build
cd ../apps/viewer && pnpm build
```

To explore the forest interactively, open `scene.blend` in Blender, select `NodeForest` and adjust **Density** or **Seed** in the `Forest Generator` modifier panel (Modifier properties → Geometry Nodes). The `Guides` collection holds the orange `Path_Centerline`; the `Prototypes` collection (hidden from render, parked below the floor) holds the three tree variants, two rocks, two bushes and the grass tuft.

## Layout

```text
node-forest/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, path, knoll, top}.png
└── scripts/
    ├── build_node_forest.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.2`, bloom `0.0` at threshold `2.0`, environment `0.15`.
- Fill: ambient `#bccbdd` at intensity `0.45`.
- Lights: 1 directional, 2 soft spot and 0 point lights; 3 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
