# The Rusted Cask

A game-ready wooden barrel built procedurally in Blender 5.3 and baked to a single 1024 × 1024 texture atlas. Sixteen individually grooved oak staves bulge from a 600 mm head to a 750 mm bilge and are cinched by three hammered, rust-streaked iron hoops with twenty-four faceted rivets. The top is open to a chime wall and a recessed, five-board plank lid with V-groove seams. The mesh is one object with one PBR material, **1,384 triangles**, hand-marked UV seams and no overlapping islands. Every surface, shader, bake, light and camera is generated from code.

![The Rusted Cask](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 3.99 MB, 1 mesh, 1 primitive, 1,384 triangles, 1 material, 3 embedded 1024 × 1024 PNG maps (base colour, ORM, normal), no lights or cameras |
| `scene.blend` | Editable Blender source: `Barrel` (`GameBarrel`) and `Studio` (sweep, six lights, five cameras), plus the three procedural source materials kept for repeatable baking |
| `assets/textures/` | Baked masters: `barrel_basecolor.png`, `barrel_normal.png`, `barrel_orm.png` (all 1024 × 1024, 8-bit RGB PNG) |
| `renders/hero.png` | Final 1200 × 1500 Cycles hero still (4:5, matches the gallery card) |
| `renders/lid.png` · `renders/detail.png` · `renders/base.png` · `renders/rear.png` | High-angle lid and recess, top rim / band / rivet close-up, bottom band close-up and a rear three-quarter view |
| `model.json` · `thumbnail.webp` | Gallery metadata (order 17, `tall`, accent `#C2703A`, viewer overrides) and 1200 × 1500 WebP card |
| `scripts/build_barrel.py` | Procedural geometry, seam marking, UV unwrap/pack, source materials, studio and cameras |
| `scripts/bake_textures.py` | Cycles bake to the 1024 atlas and swap to the final single material |
| `scripts/check_scene.py` | Read-only audit of geometry, seams, UVs, textures, material and the exported GLB |
| `scripts/render_views.py` | Headless Cycles renderer for the five named cameras |
| `scripts/export_glb.py` | Headless single-mesh GLB exporter with embedded maps and tangents |
| `scripts/barrel_common.py` | Shared dimensions, names and path constants |

## The build

Overall size is 0.7814 × 0.7814 × 1.000 m (bilge Ø 0.750 m, head Ø 0.600 m, base on z = 0). Geometry and studio live in separate collections; `Studio` is never exported.

- **Staves (672 tris):** 16 vertical staves on a 22.5° sector, 8 rings × 7 rows each, radius following `0.300 + 0.075 · sin(πt)^0.9`. Every stave carries a 14 mm-deep V-groove on both sides (1.25° bevel each) at a shared groove line, plus a ±1.3 mm hand-hewn radial jitter. The V-grooves are real geometry, so staves read as separate planks in silhouette, shading and baked occlusion.
- **Top rim, chimes and bottom (top rim + chime 96 tris, bottom rim + chime + head 112 tris):** the top rim is a flat ring closing the 27 mm stave wall around a 16-gon chime (r = 0.273 m) that drops 68 mm to the lid. The bottom mirrors it with a 24 mm wall, 16 mm recess and a closed 16-gon bottom head at z = 0.016 m.
- **Recessed lid (72 tris):** five horizontal boards across Y with four V-groove seams 9 mm deep, clipped to a disc 4 mm wider than the inner wall so the boundary tucks behind the chime; each board carries its own grain offset and tone. Lid top sits 68 mm below the top rim.
- **Three metal bands (288 tris) and rivets (144 tris):** top (z 0.817–0.893), middle (z 0.456–0.544, 88 mm wide) and bottom (z 0.107–0.183). Each band is a 16-segment loop of 3 rows (tucked edge, 16 mm-proud outer face, chamfer) hugging the barrel profile. Eight hexagonal pyramid rivets (Ø 17.6 mm, 6.2 mm tall) sit on alternate stave centres of each band, 24 in total, 6 tris each.
- **Seams and UVs:** 304 interior edges are marked as UV seams (stave grooves, rims, chimes, one radial cut per rim, four 90° cuts per band, one cut per rivet cone). Each stave, band strip, rivet and trim piece is its own island. `ANGLE_BASED` unwrap → triangulate → `average_islands_scale` (equal texel density) → `pack_islands` (concave, arbitrary rotation, 4 px fraction margin).
- **Source materials (procedural, Cycles):** `Wood_Staves_Source` and `Wood_Lid_Source` share one 74-node oak graph (warped elongated grain, fine streaks, pores, per-board tone, umber groove dirt, bump) driven by per-corner attributes `grain_uv` (metres), `tone` and `weather`; the lid variant runs grain along U instead of V. `Metal_RustedIron_Source` is a 64-node wrought-iron graph: mottled cool iron, brushing streaks, noise-masked rust blooms concentrated on band edges and rivet bases, roughness/metallic masks and hammered-dent/scratch/pit bump.
- **Bake (`bake_textures.py`):** Cycles (Metal GPU, CPU fallback) bakes base colour (EMIT from the base-colour socket, 1 sample), tangent-space normal (including bump), roughness, metallic (EMIT) and AO (96 samples, 0.11 m distance) at 1024 × 1024 with 16 px extended margin. Base colour gets a 0.56–1.0 occlusion multiply; the ORM map packs R = AO, G = roughness, B = metallic. The final material `Barrel_WoodRustedMetal` wires the three maps to Principled BSDF and a `glTF Material Output` occlusion hook (single-sided).
- **Studio (`Studio`, not exported):** dark slate sweep (21, 23, 30 sRGB), low blue world fill, warm key softbox, cool fill, top strip, warm and cool rim lights and a cool backdrop wash; rendered with AgX `Punchy`. `Cam_Hero` (1200 × 1500, 32° azimuth, 19° elevation), `Cam_Lid` (high three-quarter on the recessed lid), `Cam_Detail` (top rim, lid, top band and rivets), `Cam_Base` (bottom band close-up) and `Cam_Rear` (1200 × 1500; `render_views.py` turns the barrel 146° in memory instead of moving behind the sweep).
- **Web export:** `export_glb.py` exports only `GameBarrel` with Y-up, applied transforms, normals, UVs, tangents, the single baked material and embedded PNGs (AUTO, no recompression). Model Room uses the `tall` 4:5 card, hero direction `[0.5, 0.33, 0.8]`, exposure 1.05, environment intensity 0.95 and no bloom.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and measures the saved scene and `model.glb`; all checks pass.

- **Triangle budget:** 1,384 triangles (116 under the 1,500 limit), 1 mesh, 1 material slot, identity transform, no modifiers, 0 non-manifold edges, 0 loose vertices, 0 zero-area triangles; 606 oriented exterior faces verified outward, 0 mis-oriented. Parts: 672 staves + 128 rims + 64 chimes + 72 lid + 16 bottom head + 288 bands + 144 rivets.
- **Separate staves:** radial BVH scans at z = 0.30 m and z = 0.68 m find 16 grooves each, spaced 22.50° apart (max deviation 0.00°), 14.1–16.0 mm deep.
- **Three metal bands:** radial z-scan finds 3 raised rings centred at z = 0.145 / 0.500 / 0.855 m, standing 9.3 / 8.5 / 9.3 mm proud on the groove chord (16 mm vertex stand-off); connected metal parts = 3 × 96-tri bands (heights 76 / 88 / 76 mm) + 24 × 6-tri rivets.
- **Recessed lid:** rim top z = 1.0000 m, lid plane z = 0.9320 m → 68.0 mm recess; 5 boards of 117 / 114 / 105 / 111 / 108 mm separated by 4 seam grooves (measured 5.5–6.3 mm deep on a 0.5 mm scan); inner chime chord radius 0.2678 m.
- **Seams and UVs:** 304 interior seam edges exactly delimit 58 UV islands (16 staves, 12 band strips from 3 bands × 4 cuts, 24 rivets, 6 trim parts); seam-delimited parts == UV islands; UV bounds u 0.004–0.980, v 0.004–0.996; exact SAT test finds **0 overlapping triangle pairs**; dilation of the 1024 atlas shows islands still clear after 4 px (collide at step 5), 54.8 % atlas coverage; texel density 385.1 px/m uniform across all 58 islands.
- **Minimal stretching:** 3D-area-weighted area distortion mean **1.93 %**, p95 6.61 %, max 14.81 %; linear stretch s1 mean 1.012, max 1.124; anisotropy mean 1.025, max 1.215. (Wood is better still: staves mean 1.49 % / max 5.5 %; lid and bottom head planar at 0 %.)
- **Baked wood + rusted-metal maps:** three 1024 × 1024 PNGs (base colour 1371 KiB, normal 1103 KiB, ORM 1326 KiB). Wood texels are 100 % warm R > G > B (mean sRGB 90, 52, 24), metallic max 0.00; metal texels mean sRGB 95, 80, 76 with 53.2 % bare iron (roughness 0.49) and 11.0 % rust (roughness 0.84); normal map non-flat on 63.1 % of used texels (mean |R − 128| 9.14 wood, 2.94 metal); AO spans 0.00–1.00 on wood. Final material wires base colour (sRGB), ORM (Non-Color) and normal (Non-Color) with occlusion hooked to `glTF Material Output` and backface culling on. The three procedural source graphs remain in the file with fake users.
- **Exported GLB:** `model.glb` 3,988,572 bytes (3.99 MB), 1,384 triangles, 1 mesh / 1 primitive, 1 material `Barrel_WoodRustedMetal` (`doubleSided: false`, factors 1.0), attributes `POSITION`, `NORMAL`, `TANGENT`, `TEXCOORD_0`, 3 embedded 1024 × 1024 PNG images wired to base colour, metallic-roughness + occlusion (shared ORM) and normal, 0 animations, 0 cameras, bounds 0.7814 × 1.0 × 0.7814 m (Y-up).

The gallery card (`/`) and `/models/game-barrel` were verified in Model Room with Ardia on a fresh `vite preview` build (port 4184, Hero / Front / Side / Top views, no console errors).

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend: geometry, seams, UVs, procedural sources, studio, cameras
"$BLENDER" -b --factory-startup --python scripts/build_barrel.py

# 2. Bake the 1024 x 1024 maps into assets/textures/ and install the final material
"$BLENDER" -b scene.blend --python scripts/bake_textures.py

# 3. Render the five stills into renders/ (optional: cameras, scale, samples, out_dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Lid,Cam_Detail,Cam_Base,Cam_Rear 1.0 128

# 4. Export model.glb, refresh the gallery card, audit everything
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

## Layout

```text
game-barrel/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── assets/textures/{barrel_basecolor, barrel_normal, barrel_orm}.png
├── renders/{hero, lid, detail, base, rear}.png
└── scripts/
    ├── barrel_common.py
    ├── build_barrel.py
    ├── bake_textures.py
    ├── check_scene.py
    ├── render_views.py
    └── export_glb.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#383f4f` at intensity `1.571`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
