# Key Stage

Two Cycles plates and one compositor, built and finished entirely inside Blender 5.3.1 at **1920 × 1080, 24 fps, 48 frames (2.000 s)**. **Scene_FG** renders coral-coloured Suzanne — the real Blender monkey head, smoothly subdivided — yawing through a full 360° in front of a pure emissive green backdrop (Emission RGB 0, 1, 0; Standard view transform, so the saved plate reads exactly `(0, 255, 0)`). **Scene_BG** renders a procedural desert sunset: a seeded dune field, eight flat-shaded sandstone buttes, a warm sky gradient with a low sun, and a slow push-in camera drift. **Scene_Comp** is the compositing scene: a 26-node `CompositorNodeTree` keys the green out with **Keying**, despills the raw plate with **Color Spill** (Blender 5.3.1 has no `CompositorNodeDespill`), uses the **object-index matte** (Suzanne, pass_index 7 → **ID Mask**) twice — as a core holdout so the keyer can never punch holes through clipped specular highlights, and as the driver of a subtle cyan outer halo + warm-gold inner rim glow — then grades the foreground with **Color Balance**, puts the held-out alpha on it with **Set Alpha**, lays it over the graded background with **Alpha Over**, adds the glow and applies a final **Color Balance** before the group output. The same blend also carries **Scene_Exhibit**: a showroom diorama of the shot (emissive cove cyclorama, the 48-frame turning Suzanne, a 16:9 program monitor playing the finished frame 24) exported as `model.glb` for Model Room.

![Key Stage](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): **0.55 MB** (576,504 bytes), 22 nodes, 20 meshes, **17,556 triangles**, 9,721 glTF vertices, 10 materials, 1 embedded JPEG image (159,122 bytes, 1280 × 720 program monitor texture), one clip `GreenScreen_48f` (translation + rotation + scale, 48 keys each, t = 0 … 1.958333 s). 39/39 export checks |
| `scene.blend` | Editable Blender source (3.45 MB): `Scene_FG`, `Scene_BG`, `Scene_Comp` (compositor node group `Comp_TwoLayer_Key`), `Scene_Exhibit` (`Exhibit` collection of 22 objects + `Studio` cameras/lights). Opens on `Scene_Comp` |
| `renders/hero.png` | 1600 × 1000 8-bit RGB gallery card: full-bleed 16:10 centre crop of the graded final frame 24 (1728 × 1080 → Lanczos). 1,095,870 bytes |
| `renders/composite_frame_24.png` | **1920 × 1080 final composited frame 24** — the measured artifact for the green-excess test. 1,557,932 bytes |
| `renders/matte_frame_24.png` | 1920 × 1080 8-bit greyscale **keyed foreground alpha matte** at frame 24, written by the compositor's File Output node `Matte_Output` from `Matte_Holdout`. 17,533 bytes |
| `renders/plate_fg_frame_24.png` · `renders/plate_bg_frame_24.png` | The two source renders at frame 24, no compositor: Suzanne against pure green (717,231 bytes) and the desert environment (955,025 bytes) |
| `renders/composite_48f.mp4` | All 48 composited frames: H.264 High, yuv420p, 1920 × 1080, 24 fps, 48 frames, 2.000 s, 11,306 kb/s, bt709 tags, faststart. 2,828,022 bytes |
| `renders/breakdown_frame_24.png` | 1600 × 1000 five-panel breakdown: FG plate · held-out keyed matte · final composite · BG plate · 1:1 despill/rim-glow crop + the 26-node table. 538,616 bytes |
| `renders/sequence_sheet.png` | 1600 × 1000 contact sheet of final frames 1, 13, 25 and 37 — one full turn, yaw −210.5° → +59.5°. 940,049 bytes |
| `model.json` · `thumbnail.webp` | Gallery manifest (`Key Stage`, 236-char description, `wide`, accent `#FF6B2C`, viewer overrides) and the 1600 × 1000 WebP card (cwebp q90 m6 from `renders/hero.png`, 93,776 bytes) |
| `assets/program_frame_24.jpg` | 1280 × 720 JPEG (q92, 159,122 bytes) embedded in `model.glb` as the program monitor's emissive texture; source = `renders/composite_frame_24.png` |
| `assets/report.json` | Full audit written by `scripts/check_scene.py`: headline figures, every check, measured node table, pixel measurements, MP4 and GLB readback |
| `assets/build_report.json` · `render_report.json` · `stage_report.json` · `glb_report.json` | Build-stage reports: scene parameters, node table + compositor parameters; per-frame render timings + ffprobe; exhibit census + hero direction; 39 GLB export checks |
| `scripts/build_green_screen_composite.py` | Deterministic builder from factory startup: `Scene_FG`, `Scene_BG`, `Scene_Comp` + compositor, saves `scene.blend` |
| `scripts/render_composite.py` | Local `use_cycles_gpu()` helper; renders frame-24 plates, the 48-frame composited pass and frame-24 matte, encodes the MP4, and assembles hero/breakdown/sheet with ImageMagick |
| `scripts/build_stage.py` | Adds `Scene_Exhibit` (Exhibit + Studio), embeds the program JPEG into `scene.blend`, writes `stage_report.json` |
| `scripts/export_glb.py` | Exports only the `Exhibit` collection to `model.glb`, reads the GLB back and verifies animation, materials, nodes and budget |
| `scripts/check_scene.py` | Read-only audit (never saves `scene.blend`): recomputes every requested figure from the saved scene and files, does not trust build-time numbers, exits 0 only when all checks pass |
| `scripts/image_io.py` | Dependency-free 8-bit PNG decoder (zlib + numpy) used by the audit for every pixel measurement |

## The shot

### Scene_FG — the green-screen plate

| Setting | Value |
| --- | --- |
| Render | Cycles, Metal GPU (CPU fallback in `use_cycles_gpu()`), 1920 × 1080 @ 100%, 24 fps, frames 1–48, Standard / None / exposure 0 / gamma 1, dither 0, sRGB display, PNG RGB 8-bit |
| Sampling | **320 samples**, adaptive (threshold 0.02), light tree on, 4 max / 2 diffuse / 3 glossy bounces, indirect clamp 4.0, **denoiser off** (see caveats) |
| Camera `Cam_FG` | 50 mm lens on a 36 mm sensor at (0, −6.35, 0.26) m aimed at (0, 0, 0); perspective three-quarter hero framing |
| `Suzanne` | `bpy.ops.mesh.primitive_monkey_add(size=2.0)`: the real Blender Suzanne cage (507 verts, 500 faces) smooth-shaded and Catmull-Clark subdivided ×2 (Subdivision Surface modifier, levels 2); material `M_Suzanne_Coral_Satin` — base `#DD4527`, roughness 0.40, IOR 1.46, coat 0.18 / coat roughness 0.16 |
| Pass index | `Suzanne.pass_index = 7`; `ViewLayer.use_pass_object_index = True` → `Render Layers.Object Index` available in the comp |
| Yaw animation | Single F-curve on `rotation_euler[2]` (`Suzanne_Yaw_360`): LINEAR keys at frame 1 = **−210.5°** and frame 49 = **+149.5°**; 7.5° per frame. Evaluated through the RNA: frame 1 = −210.5°, frame 13 = −120.5°, **frame 24 = −38.0°** (three-quarter view turned toward the warm key), frame 25 = −30.5°, frame 48 = +142.0°, frame 49 = +149.5° ≡ −210.5° (mod 360°). Pitch/roll stay 0 |
| Backdrop `GS_Backdrop` | 60 × 60 m emissive plane at y = +9 m; material `M_GreenScreen_Emission` = pure Emission **(0, 1, 0) × 1.0** (nothing else in the shader) |
| World `W_FG_Green` | Background colour **(0, 1, 0) × 1.0**, so even a ray that missed the plane would land on pure green |

Studio rig (area lights, `visible_camera` off so nothing appears in the plate):

| Light | Location (m) | Power | Colour | Size |
| --- | --- | --- | --- | --- |
| `FG_Key` | (−4.2, −3.3, 3.5) | 540 W | `#FFD0A6` warm | 2.6 × 2.6 m |
| `FG_Fill` | (4.0, −3.8, 0.4) | 115 W | `#9CC8FF` cool | 3.4 × 3.4 m |
| `FG_Rim_Cyan` | (2.75, 2.6, 2.2) | 800 W | `#46D6FF` cyan | 1.3 × 1.8 m |
| `FG_Rim_Warm` | (−3.0, 2.2, 1.4) | 400 W | `#FFB25E` warm gold | 1.2 × 1.6 m |

Because the backdrop is pure Emission it ignores both lights and shadows, so it stays flat green while the same emissive wall also throws real green bounce light onto the back and undersides of the head — the spill that the Despill node removes (and the green-lit shadows that make a naive colour-only silhouette test unreliable).

### Scene_BG — the sunset desert environment

| Setting | Value |
| --- | --- |
| Render | Cycles, 1920 × 1080 @ 100%, 24 fps, frames 1–48, **40 samples** + adaptive sampling + OpenImageDenoise (accurate prefilter, GPU), Standard / None, 4 max / 2 diffuse / 2 glossy bounces |
| Camera `Cam_BG` | 40 mm lens; LINEAR keys at frame 1: location (−0.15, −48.0, 3.62) → target (−0.55, 120.0, 12.55), frame 48: location (0.95, −43.4, 3.30) → target (0.45, 116.0, 12.05). Measured travel **4.74 m**: a slow push-in with a slight pan and rise |
| Sky `W_BG_DesertSky` | Procedural world: normalised view direction Z → Map Range [−0.02, 0.72] → 7-stop ColorRamp `#FFD79C → #F6B99B → #8CCEDD → #3E97CF → #1E60A8 → #123C7E → #0B2358`; plus three sun terms along the sun direction (−0.5114, 0.8511, 0.1184) = azimuth −31°, elevation 6.8°: wide glow `dot^16 × 0.30`, tight glow `dot^220 × 1.5`, and a smooth-stepped sun disc (1.0° radius) × 9.0. No HDRI, no image textures |
| Sun `Sun_BG` | Sun lamp 5.2 W/m², colour `#FFB77A`, angle 1.6°, aligned with the sky's sun so the dunes are back-lit from frame-left |
| Ground `Dune_Field` | 337 × 301 grid = 101,437 vertices / 100,800 quads spanning x ∈ [−440, 440] m, y ∈ [−90, 860] m; deterministic numpy value-noise fBm (domain warp + ridged transverse dunes + swell + detail), height range −16.70 m … +3.15 m relative to the camera-corridor reference. Material `M_Dune_Sand`: noise drift ramp `#B8663F → #DE9B60 → #F3C68C`, crest highlight `#F8D3A2`, wave-ripple + grain bump |
| Buttes | 8 flat-shaded stratified mesas (`Mesa_West_A/B/C`, `Mesa_East_A/B/C`, `Mesa_Far_Centre`, `Mesa_Far_East`), 9–16 sides, radius 15–34 m, height 18–45 m, seeded angular deformation, generated-Z sandstone ramp (`#9C4A3C → #D27A4E → #ECC092`) with horizontal strata bump and a 24 % dusty emission haze (`#D98E7A × 0.62`) for aerial perspective |

The horizon sits a little below mid-frame, so Suzanne (composited centred) hangs in the blue sky with her chin and neck overlapping the dunes; the sky behind her runs from turquoise near the horizon to cobalt/indigo higher up. The palette is deliberately green-free (blue/cyan sky, warm sand, terracotta mesas, warm sun), which is why the final frame contains no green-excess pixels.

### Scene_Comp — the compositor (26 nodes)

**How Blender 5.3.1 stores it (inspected via Python, not assumed):** there is no `scene.node_tree` compositor graph any more. The compositor lives in a `CompositorNodeTree` assigned to **`scene.compositing_node_group`**, with `scene.render.use_compositing = True`; it renders through `bpy.ops.render.render()` like any frame. Its output is a **`NodeGroupOutput`** node (the legacy `CompositorNodeComposite` does not exist). `CompositorNodeDespill`, `CompositorNodeMixRGB` and `CompositorNodeMath` do not exist in 5.3.1: the dedicated despill node is **`CompositorNodeColorSpill`** ("Color Spill"), colour mixes are **`ShaderNodeMix`** (`data_type='RGBA'`, blend `MULTIPLY` / `ADD`) and scalar maths is **`ShaderNodeMath`**. The Render Layers node's object-index pass is the output named **`Object Index`**. Multi-scene compositing works: two `CompositorNodeRLayers` nodes pointing at `Scene_FG` and `Scene_BG` render both plates at the current frame on every compositor render.

Node chain (names used in the saved tree):

```text
RL_FG_Plate.Image ──┬─▶ Key_Green ─(Matte)─┐
                    │                      ├─▶ Matte_Holdout (max) ──┬─▶ Set_Alpha_Keyed.Alpha ─▶ Alpha_Over_Comp.Foreground
RL_FG_Plate.Object Index ─▶ ID_Mask_Suzanne ─┘                      └─▶ Matte_Output (file)
                    │                       │ (Alpha)
                    └─▶ Despill ─▶ Grade_FG ─▶ Set_Alpha_Keyed.Image ─────────┘                  RL_BG_Plate.Image ─▶ Alpha_Over_Comp.Background
ID_Mask_Suzanne.Alpha ─┬─▶ Dilate_Outer ─▶ Band_Outer ─▶ Blur_Outer ─▶ Gain_Outer ─▶ Tint_Outer (× Rim_Color_Outer) ─┐
                        │       ▲ (− ID_Mask)                                                                         ├─▶ Glow_Sum ─▶ Add_RimGlow.B
                        └─▶ Erode_Inner  ─▶ Band_Inner ─▶ Blur_Inner ─▶ Gain_Inner ─▶ Tint_Inner (× Rim_Color_Inner) ─┘
Alpha_Over_Comp.Image ─▶ Add_RimGlow (ADD) ─▶ Grade_Comp ─▶ Composite_Out
```

Why the matte is built the way it is: Blender's Keying node (Balance 0.5, White Level 0.75, key colour pure green) keys the flat backdrop cleanly, but on a first pass it also punched holes through Suzanne's brightest specular highlights — wherever a highlight saturates G (a cyan-white crown highlight and a few warm slivers, 2,978 px at frame 24) the keyer's matte fell to 0, so the sky showed through the highlights. That is a classic reason to carry a **core / holdout matte**, and the project already has an exact one: the object-index pass. `Matte_Holdout = max(Keying.Matte, ID_Mask_Suzanne.Alpha)` keeps every pixel the keyer rejects on the backdrop at 0 while forcing Suzanne's interior (including clipped highlights) fully opaque with the anti-aliased silhouette edge. Keying's own `Image` output zeroes the pixels it keys out, so the RGB path deliberately starts from the raw FG plate: `Despill` (Color Spill) → `Grade_FG` → `Set_Alpha_Keyed` (Replace Alpha with `Matte_Holdout`, straight RGBA) → `Alpha_Over_Comp` with **Straight Alpha on**. The same anti-aliased ID mask then feeds both rim-glow branches.

| # | Node name | `bl_idname` | `type` | Role / key settings |
| --- | --- | --- | --- | --- |
| 1 | `RL_FG_Plate` | `CompositorNodeRLayers` | `R_LAYERS` | Render Layers — `Scene_FG` / `ViewLayer`; outputs Image, Alpha, Object Index, Noisy Image |
| 2 | `RL_BG_Plate` | `CompositorNodeRLayers` | `R_LAYERS` | Render Layers — `Scene_BG` / `ViewLayer` |
| 3 | `Key_Green` | `CompositorNodeKeying` | `KEYING` | Keying — Key Color (0, 1, 0); Balance 0.5; Black 0.0; **White Level 0.75**; Edge Search 2; Edge Tolerance 0.08; Garbage 0; Core 0; post blur/dilate/feather 0/0/0; Feather Falloff Smooth; built-in despill Strength 0.0 (its Image output is not routed). **Matte output** feeds `Matte_Holdout` |
| 4 | `Despill` | `CompositorNodeColorSpill` | `COLOR_SPILL` | Dedicated despill on the raw FG plate — Color Spill: Factor 1.0, Spill Channel G, Limit Method **Average** (clamps G toward the mean of R and B), Limit Strength 1.0 |
| 5 | `Grade_FG` | `CompositorNodeColorBalance` | `COLORBALANCE` | Lift/Gamma/Gain grade of the despilled foreground to match the sunlit scene: Lift (1.02, 1.00, 1.03), Gamma (1, 1, 1), Gain (1.06, 1.00, 0.94) — warm highlights, slightly cool shadows |
| 6 | `Set_Alpha_Keyed` | `CompositorNodeSetAlpha` | `SETALPHA` | Set Alpha, Type **Replace Alpha**: Image ← `Grade_FG`, Alpha ← `Matte_Holdout` → straight RGBA of the keyed foreground |
| 7 | `Alpha_Over_Comp` | `CompositorNodeAlphaOver` | `ALPHAOVER` | Alpha Over — Background ← `RL_BG_Plate`, Foreground ← `Set_Alpha_Keyed`; Factor 1.0, Type Over, **Straight Alpha on** |
| 8 | `ID_Mask_Suzanne` | `CompositorNodeIDMask` | `ID_MASK` | ID Mask — `Object Index` → ID value, **Index 7**, Anti-Alias on → anti-aliased Suzanne matte |
| 9 | `Matte_Holdout` | `ShaderNodeMath` | `MATH` | **MAXIMUM** (clamped): `Keying.Matte` ∪ `ID_Mask.Alpha` → the final keyed matte (no holes in highlights, 0 on backdrop) |
| 10 | `Dilate_Outer` | `CompositorNodeDilateErode` | `DILATEERODE` | Dilate/Erode — Steps mode, Size **+10 px**, grows the Suzanne matte for the outer halo |
| 11 | `Band_Outer` | `ShaderNodeMath` | `MATH` | Subtract (clamped): dilated matte − matte = outer ring only |
| 12 | `Blur_Outer` | `CompositorNodeBlur` | `BLUR` | Blur — Gaussian, 16 × 16 px, separable: softens the halo |
| 13 | `Gain_Outer` | `ShaderNodeMath` | `MATH` | Multiply × **0.13**: halo strength |
| 14 | `Rim_Color_Outer` | `CompositorNodeRGB` | `RGB` | Colour constant cyan `#3FD2FF` → linear (0.0509, 0.6445, 1.0) |
| 15 | `Tint_Outer` | `ShaderNodeMix` | `MIX` | RGBA MULTIPLY, Factor 1.0: halo band × cyan |
| 16 | `Erode_Inner` | `CompositorNodeDilateErode` | `DILATEERODE` | Dilate/Erode — Steps mode, Size **−6 px**, shrinks the matte for the inner rim |
| 17 | `Band_Inner` | `ShaderNodeMath` | `MATH` | Subtract (clamped): matte − eroded matte = inner edge band |
| 18 | `Blur_Inner` | `CompositorNodeBlur` | `BLUR` | Blur — Gaussian, 6 × 6 px, separable |
| 19 | `Gain_Inner` | `ShaderNodeMath` | `MATH` | Multiply × **0.15**: inner rim strength |
| 20 | `Rim_Color_Inner` | `CompositorNodeRGB` | `RGB` | Colour constant warm gold `#FFBE78` → linear (1.0, 0.512, 0.174) |
| 21 | `Tint_Inner` | `ShaderNodeMix` | `MIX` | RGBA MULTIPLY, Factor 1.0: rim band × warm gold |
| 22 | `Glow_Sum` | `ShaderNodeMix` | `MIX` | RGBA ADD, Factor 1.0: outer halo + inner rim |
| 23 | `Add_RimGlow` | `ShaderNodeMix` | `MIX` | RGBA ADD, Factor 1.0: composite + summed glow (linear additive) |
| 24 | `Grade_Comp` | `CompositorNodeColorBalance` | `COLORBALANCE` | Final Lift/Gamma/Gain grade of the whole comp: Lift (0.985, 0.995, 1.03), Gamma (1, 1, 1), Gain (1.03, 1.00, 0.975) — unifies the layers with a slightly cool shadow / warm highlight split |
| 25 | `Composite_Out` | `NodeGroupOutput` | `GROUP_OUTPUT` | Composite output — group interface output socket `Image` (NodeSocketColor) |
| 26 | `Matte_Output` | `CompositorNodeOutputFile` | `OUTPUT_FILE` | File Output — one FLOAT item `Matte` ← `Matte_Holdout`; PNG, BW, 8-bit, compression 60, `save_as_render = False` (raw matte × 255). Saved **muted** so ordinary renders never litter; `render_composite.py` unmutes it for the frame-24 pass only |

The 26-node table above, the 31 wires and every parameter are re-read from the saved `scene.blend` and checked by the audit.

### Matte and measurement definitions

- **Matte (`renders/matte_frame_24.png`)** — 1920 × 1080, 8-bit greyscale PNG, written directly by `Matte_Output` during the frame-24 compositor render (raw matte value × 255, no view transform or dither). It is the keyed foreground alpha matte `Matte_Holdout`: byte 255 = fully opaque Suzanne (or held-out highlight), byte 0 = keyed-out green, intermediate bytes = anti-aliased edge. **Mean alpha** is the frame-wide mean of normalised alpha over all **2,073,600 pixels**: `sum(byte) / 255 / 2,073,600`; it is also Suzanne's screen coverage as a fraction (coverage % = mean × 100).
- **Green-excess proportion (final frame 24)** — read `renders/composite_frame_24.png` (1920 × 1080, 8-bit RGB), normalise each byte to 0–1 in its sRGB encoding, and count pixels where **G > R + 0.30 AND G > B + 0.30** (green exceeds both red and blue by more than 0.30 = 76.5/255). Report count and proportion of all 2,073,600 pixels; target < 0.5 %.

## Report

All figures below are measured by `scripts/check_scene.py` from the final saved `scene.blend`, the PNGs/MP4 in `renders/`, `model.glb` and `model.json` — **76/76 checks passed, 0 failed** (`assets/report.json`).

| Requested figure | Measured | Status |
| --- | --- | --- |
| **Names and types of every compositor node used** | **26 nodes**: `RL_FG_Plate` `CompositorNodeRLayers`, `RL_BG_Plate` `CompositorNodeRLayers`, `Key_Green` `CompositorNodeKeying`, `Despill` `CompositorNodeColorSpill` (despill), `Grade_FG` `CompositorNodeColorBalance`, `Set_Alpha_Keyed` `CompositorNodeSetAlpha`, `Alpha_Over_Comp` `CompositorNodeAlphaOver`, `ID_Mask_Suzanne` `CompositorNodeIDMask`, `Matte_Holdout` `ShaderNodeMath`, `Dilate_Outer` `CompositorNodeDilateErode`, `Band_Outer` `ShaderNodeMath`, `Blur_Outer` `CompositorNodeBlur`, `Gain_Outer` `ShaderNodeMath`, `Rim_Color_Outer` `CompositorNodeRGB`, `Tint_Outer` `ShaderNodeMix`, `Erode_Inner` `CompositorNodeDilateErode`, `Band_Inner` `ShaderNodeMath`, `Blur_Inner` `CompositorNodeBlur`, `Gain_Inner` `ShaderNodeMath`, `Rim_Color_Inner` `CompositorNodeRGB`, `Tint_Inner` `ShaderNodeMix`, `Glow_Sum` `ShaderNodeMix`, `Add_RimGlow` `ShaderNodeMix`, `Grade_Comp` `CompositorNodeColorBalance`, `Composite_Out` `NodeGroupOutput`, `Matte_Output` `CompositorNodeOutputFile` (full table above) | ✅ |
| **Output frame range** | **1–48 = 48 frames at 24 fps = 2.000 s**, 1920 × 1080 @ 100%, compositing enabled on `Scene_Comp`; MP4 holds **48 decoded frames**, duration 2.000 s | ✅ |
| **Mean alpha of the matte at frame 24** | **0.220189** (≈ **0.2202**, coverage **22.02 %**) over 2,073,600 pixels; min 0.0, max 1.0; exactly 255: 454,441 px (21.92 %), ≥ 254: 454,501 px (21.92 %), partial 1–253: 5,174 px (0.25 %), zero: 1,613,925 px (77.83 %) | ✅ inside 0.08–0.35 |
| **Proportion of final-frame-24 pixels with green excess > 0.3** | **0 pixels = 0.000%** (target < 0.5 %); the largest `min(G−R, G−B)` anywhere in the frame is **0.0510** at pixel (1, 499) (RGB (229, 248, 235), a near-white highlight); pixels above 0.2: 0 | ✅ |
| Keyed green via Keying / Chroma Key, despill applied | `Key_Green` (Keying, key colour (0,1,0), White Level 0.75, edge search 2) gives the key matte; `Despill` (Color Spill, G limited to the average of R/B, Factor 1.0) removes green spill from the raw plate. FG plate corners and the whole backdrop beyond 1 px of the matte are byte-exact (0, 255, 0) | ✅ |
| Keyed foreground over background render via Alpha Over | `Alpha_Over_Comp`: Background ← `RL_BG_Plate`, Foreground ← `Set_Alpha_Keyed` (despilled, graded, held-out keyed alpha); Factor 1.0, Over, Straight Alpha on; 31/31 wires verified | ✅ |
| Colour-balance grade to match the layers | `Grade_FG` (Lift 1.02/1.00/1.03, Gamma 1/1/1, Gain 1.06/1.00/0.94) + `Grade_Comp` (Lift 0.985/0.995/1.03, Gamma 1/1/1, Gain 1.03/1.00/0.975) — both `CompositorNodeColorBalance`, values read back from the saved nodes | ✅ |
| Cryptomatte or object-index mask isolating Suzanne | Object index: `Suzanne.pass_index = 7` + `use_pass_object_index` → `Object Index` → `ID_Mask_Suzanne` (Index 7, Anti-Alias on). It is the holdout in `Matte_Holdout` and the driver of both rim-glow bands. Matte vs the plate's green-dominance silhouette proxy: IoU **0.96249**, precision **0.96261**; **0** holes at alpha 0 on Suzanne; the eroded 3-px core (422,454 px) is **100.000 %** ≥ 254 (mean alpha 1.00000); only 3 px with alpha 0 sit on non-green plate pixels | ✅ |
| Subtle rim glow driven by that mask | Outer halo: dilate +10 px − mask → Gaussian blur 16 px → gain 0.13 → cyan; inner rim: mask − erode 6 px → blur 6 px → gain 0.15 → warm gold; summed and added. Measured by re-rendering frame 24 with `Add_RimGlow` muted: across the 121,785 halo-zone pixels (out to 30 px outside the matte) the mean contribution is **7.783 / 255** with peak **62.00 / 255**; across the 32,043 inner-band pixels the mean is **31.096 / 255** (peak 89.00 / 255); 89,282 pixels (**4.31 %** of the frame) change by more than 4/255, 60.5 % of them inside the halo zone, 0 farther than 45 px from Suzanne, and the glow render has 0 green-excess pixels | ✅ subtle, measurable |
| FG backdrop pure green in the saved plate | Corners [0, 255, 0], [0, 255, 0], [0, 255, 0], [0, 255, 0]; 100 % of the outer 1-px perimeter exact; **1,609,838** pixels beyond 1 px of the matte support — the entire backdrop — with **0** exceptions, all byte-exact (0, 255, 0); 1,613,974 exact-green pixels = 77.83 % of the frame. Inside the matte support (459,675 px) 459,623 px are not exact green (Suzanne incl. her clipped highlights and green-lit shadows); the 52 exact-green pixels left there are anti-aliased edge pixels whose matte is only 1/255 | ✅ |
| 48-frame 1920 × 1080 24 fps output | `renders/composite_48f.mp4`: H.264 High, yuv420p, 1920 × 1080, 24/1 fps, **48 decoded frames**, 2.000 s, 11,306 kb/s, 2.70 MB, bt709 primaries/transfer/matrix, tv range, faststart. Decoded MP4 frame 24 vs `composite_frame_24.png`: MAE **1.246 / 255**, PSNR **40.50 dB**, max diff 133; green-excess in the decoded MP4 frame 24 = **0.000%** (0 px). Motion: MAE frame 1↔24 = 15.82, 24↔48 = 16.02, 1↔48 = 8.79 (/255) | ✅ |
| Note: green-excess is zero on the background plate too | `plate_bg_frame_24.png`: 0 green-excess pixels, max margin 0.0431 | ✅ |

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only, never saves it, prints PASS/FAIL per figure and writes `assets/report.json`: **76/76 checks passed** in 25.1 s.

- **Scene structure** — scenes `Scene_FG`, `Scene_BG`, `Scene_Comp`, `Scene_Exhibit`; file opens on `Scene_Comp`; `Scene_Comp` 1920 × 1080 @ 100%, 24 fps (`fps_base` 1.0), frames 1–48, `use_compositing = True`, `compositing_node_group = Comp_TwoLayer_Key` (`CompositorNodeTree`). `Scene_FG`: Cycles, 320 samples, denoiser off, Suzanne cage 507 verts / 500 faces with a level-2 Subdivision Surface modifier, pass_index 7, `use_pass_object_index = True`, yaw read through the RNA (−210.5° / −120.5° / −38.0° / +142.0° / +149.5° at frames 1 / 13 / 24 / 48 / 49), one LINEAR F-curve with keys at frames 1 and 49, backdrop Emission (0, 1, 0) × 1.0, four studio lights, `Cam_FG`. `Scene_BG`: Cycles, 40 samples + denoise, `Dune_Field` 101,437 vertices, 8 mesas, `Sun_BG`, procedural node world with ColorRamp and math (no environment texture), `Cam_BG` keyed drift 4.74 m.
- **Compositor** — 26 nodes, 31 wires: every link in `RL_FG_Plate → Key_Green → Matte_Holdout ← ID_Mask_Suzanne`, `RL_FG_Plate → Despill → Grade_FG → Set_Alpha_Keyed (alpha ← Matte_Holdout) → Alpha_Over_Comp.Foreground`, `RL_BG_Plate → Alpha_Over_Comp.Background`, `ID_Mask_Suzanne → {Dilate_Outer, Band_Outer, Erode_Inner, Band_Inner}`, the outer halo branch (`Dilate_Outer → Band_Outer → Blur_Outer → Gain_Outer → Tint_Outer ← Rim_Color_Outer`), the inner rim branch (`Erode_Inner → Band_Inner → Blur_Inner → Gain_Inner → Tint_Inner ← Rim_Color_Inner`), `Glow_Sum → Add_RimGlow → Grade_Comp → Composite_Out` and `Matte_Holdout → Matte_Output` is checked against the exact node and socket names; no stray wires exist. All parameters (key colour, levels, edge search, Color Spill mode, MAXIMUM holdout, Replace Alpha, Over + Straight Alpha, patch sizes, Gaussians, gains, grades, mix blend types, ID index, mask flags, File Output format and mute state) are read back and compared with the build report; the group interface exposes one colour socket `Image`.
- **Saved stills** — `matte_frame_24.png` mean alpha 0.220189, range 0–255, corners 0, opaques/partials/zeros as tabulated, 0 holes, 100 % opaque core, IoU 0.96249. `plate_fg_frame_24.png`: corners `(0, 255, 0)`, perimeter 100 % exact, all 1,609,838 backdrop pixels beyond 1 px of the matte byte-exact. `composite_frame_24.png` and `hero.png` (1600 × 1000; channel means within 1.754 / 255 of the composite, 0 green-excess pixels) both pass the green test; `thumbnail.webp` 1600 × 1000 WEBP; `breakdown_frame_24.png` and `sequence_sheet.png` 1600 × 1000 8-bit RGB.
- **MP4** — ffprobe `-count_frames`: 48 decoded frames, 24/1 fps, 2.000 s, H.264 High yuv420p 1920 × 1080, bt709 tags. Frame 24 decoded back to RGB matches the saved composite (MAE 1.246 / 255, PSNR 40.50 dB) and carries 0 green-excess pixels (0.000%); frames 1, 24 and 48 differ strongly, confirming both animations are in the encode.
- **In-memory reproduction** — the audit re-renders `Scene_Comp` frame 24 from the saved scene (3.5 s, compositor on GPU) and compares: MAE **0.0104 / 255** vs the saved composite (max diff 1) with 0 green-excess pixels, and the re-rendered `Matte_Holdout` reproduces `matte_frame_24.png` (mean alpha agreement < 0.0002, mean pixel difference < 0.5 / 255). Writing only to `.scratch/`.
- **Rim glow really comes from the mask and stays subtle** — in the same audit run, muting `Add_RimGlow` in memory and re-rendering gives the delta figures in the report table: halo-zone mean 7.783 / 255 (peak 62.00 / 255), inner-band mean 31.096 / 255 (peak 89.00 / 255), 89,282 pixels altered by more than 4/255 = 4.31 % of the frame, none farther than 45 px from Suzanne, zero green-excess pixels added by the glow.
- **Manifest** — `model.json`: title `Key Stage`, description 236 characters, 5 tags, `shape: "wide"`, accent `#FF6B2C`, viewer keys only `defaultView`, `exposure`, `bloom`, `environmentIntensity`, `heroDirection`; `heroDirection = [-0.0718, 0.2883, 0.9549]` equals the normalised glTF-space direction from the hero target to `Stage_Cam_Hero` in `Scene_Exhibit`.
- **GLB readback (`scripts/export_glb.py`, 39/39 checks; re-checked independently by the audit)** — glTF 2.0 binary, magic `glTF`, version 2, declared length = file size = 576,504 bytes (**0.55 MB**); 22 nodes = exactly the 22 `Exhibit` objects (no `Stage_Cam*`, `Stage_Light*`, `Studio_*`, `GS_Backdrop`, `Dune_Field`, `Mesa_*` or the shot scene's `Suzanne`), 20 meshes, **17,556 triangles**, 9,721 glTF vertices, 10 materials, 1 texture, 1 embedded JPEG image (159,122 bytes), extensions `KHR_materials_clearcoat`, `KHR_materials_emissive_strength`, `KHR_materials_specular`; no cameras, lights or skins. One animation clip **`GreenScreen_48f`**: 3 channels (translation, rotation, scale) all on `Ex_Suzanne`, **48 LINEAR keys** each, t = 0.000000 … **1.958333 s**, uniform 1/24 s spacing. Suzanne's rotation is pure yaw (|qx|, |qz| < 1e-4): `[0.0, -0.325568, -0.0, 0.945519]` → `[0.0, -0.386711, -0.0, 0.922201]`, unwrapped yaw span **352.50°** = 47 × 7.5°, steps 7.5000–7.5000° per key, so the head really turns. Materials: `Ex_Cyclorama_Green` emissiveFactor **(0, 1, 0)**, strength 1.0 (double-sided emissive cove); `Ex_Screen_Program_Frame24` has `TEXCOORD_0`, `emissiveTexture` (1 texture → 1 image) and emissiveFactor (1, 1, 1); warm softbox and amber accent emissives present. Geometry: 15,744 triangles for the level-2 subdivided Suzanne mesh, 17,556 triangles in total.
- **Exhibit scene (`Scene_Exhibit`, 22 objects in `Exhibit`, 5 in `Studio`)** — `Stage_Plinth` + `Stage_Deck` 6.56 × 4.56 m footprint, world bounds x ±3.28, y ±2.28, z −0.12 … +2.686 m; `Ex_Cyclorama` pure-green emissive infinity cove (2.75 m half-width, wall at y = 1.77 m up to z = 2.686 m, 20 quads); `Ex_Pedestal` + ring with the turning `Ex_Suzanne` (subdivided real monkey, 7,958 verts / 7,872 faces, scale 0.62, at (−0.72, 0.05, 1.36) m, starting yaw −38°); `Ex_Monitor_Rig` at (1.36, −0.64, 0.06) yaw −26° / tilt −6°: base, neck, rounded body 1.92 × 0.07 × 1.13 m, rear pod, 1.76 × 0.99 m emissive program screen 5 mm proud of the body, amber accent and tally strips; `Ex_Softbox_Rig` (base, pole, head, warm emissive diffuser) at (−2.34, −0.90, 0.06) yawed 120.4° at Suzanne. `Studio` holds `Stage_Cam_Hero` (52 mm at (−0.55, −8.30, 3.55)), `Stage_Cam_Wide` and three area lights — none exported.

## The exhibit and web export

The task is a two-layer compositing shot, so `model.glb` is an honest 3D companion rather than a product: a showroom diorama of the shot itself. The cyclorama is the same pure (0, 1, 0) emission as the FG backdrop; Suzanne is the same subdivided monkey mesh rotating one full turn over the 48-frame clip `GreenScreen_48f`; the program monitor beside her displays the actual finished frame 24 (1280 × 720 JPEG of `renders/composite_frame_24.png` embedded in the GLB as an emissive texture); a softbox light stands in for the studio rig, and the orange plinth stripe and amber monitor tally echo the warm accent `#FF6B2C`.

- **Suggested Model Room placement:** a **wide (16:10)** card; the 1600 × 1000 `thumbnail.webp` is a full-bleed crop of the final comp — coral Suzanne against a cobalt/cyan sky over warm dunes — so it holds its own between the studio-render projects and the darker product pieces. If curating by colour, put it next to the other saturated, warm/cool-contrast cards rather than all-dark or all-pastel rows; keep `malaysian-mahjong` and `illuminated-santa` in the final two slots as instructed. In the 3D viewer, the green cyclorama, the turning coral head and the glowing 16:9 monitor make a compact, readable stage from the hero direction.
- **Viewer overrides in `model.json`:** `defaultView: "hero"`, `exposure: 1.0`, `bloom: 0.0` (the green wall and the monitor already sit at full display values; no halo bloom is wanted), `environmentIntensity: 0.9`, `heroDirection: [-0.0718, 0.2883, 0.9549]` — the normalised glTF (Y-up) direction from the hero target to the Blender `Stage_Cam_Hero` position, elevation ≈ 16.8° and 4.3° to the left of straight-on. From there the monitor normal is within ~25° of the view direction, so the program image reads cleanly.

## Rebuild

Run from `green-screen-composite/`. `BLENDER` defaults to the macOS app path; `ffmpeg`, `ffprobe`, `magick` and `cwebp` are expected on `PATH` (or in `/opt/homebrew/bin`). Only one Blender process at a time; total rebuild ≈ 3.5 min on the M5 Pro (Metal GPU).

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Build Scene_FG, Scene_BG, Scene_Comp + compositor from factory startup -> scene.blend (~1 s)
"$BLENDER" -b --factory-startup --python scripts/build_green_screen_composite.py

# 2. Render frame-24 plates, the 48-frame composited pass + matte, encode the MP4, build the stills
#    (~151.6 s for the pass, 2.94–3.40 s/frame; stages: plates | pass | stills | all)
"$BLENDER" -b scene.blend --python scripts/render_composite.py -- all

# 3. Add the showroom diorama (Scene_Exhibit) and the embedded program JPEG to scene.blend (~1 s)
"$BLENDER" -b scene.blend --python scripts/build_stage.py

# 4. Export only the Exhibit collection -> model.glb and verify it (39 checks)
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 5. Refresh the gallery card (1600x1000 WebP from renders/hero.png)
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 6. Read-only audit; writes assets/report.json; exit code 0 only if every check passes (~30 s incl. re-render)
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

All scripts resolve paths relative to `__file__` and can be launched from any working directory. The build and exports are deterministic (seeded numpy noise, fixed Cycles seed 7, no wall-clock or RNG state); GPU Cycles stills and the H.264 encode can differ from the recorded bytes only in sub-LSB sampling noise / encoder build, which is why the audit measures tolerances (MP4 MAE / PSNR, re-render MAE) rather than hashes. Step 1 recreates `scene.blend` from scratch, so re-run steps 3–4 after it; steps 2–6 can be re-run individually in that order. Temporary frames live in `.scratch/` (gitignored); after copying frame 24 and its matte to `renders/` and encoding the MP4, the pass deletes the temporary sequence, keeping only frames 1/13/25/37 and frame 24 for the contact sheet.

## Layout

```text
green-screen-composite/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/
│   ├── hero.png                     1600x1000, 8-bit RGB, full-bleed crop of frame 24
│   ├── composite_frame_24.png       1920x1080 final composited frame 24 (measured artifact)
│   ├── matte_frame_24.png           1920x1080 8-bit greyscale keyed matte at frame 24 (Matte_Holdout)
│   ├── plate_fg_frame_24.png        1920x1080 FG plate (pure green backdrop)
│   ├── plate_bg_frame_24.png        1920x1080 BG plate (desert environment)
│   ├── composite_48f.mp4            48 frames, H.264 High, 1920x1080, 24 fps, 2.000 s, bt709
│   ├── breakdown_frame_24.png       1600x1000 five-panel breakdown + node table
│   └── sequence_sheet.png           1600x1000 contact sheet, frames 1/13/25/37
├── assets/
│   ├── report.json                  full audit (headline, checks, measured)
│   ├── build_report.json            scenes, node table, compositor parameters
│   ├── render_report.json           plates / pass timings, ffprobe, stills
│   ├── stage_report.json            exhibit census, bounds, hero direction
│   ├── glb_report.json              39 GLB export checks + counts
│   └── program_frame_24.jpg         1280x720 JPEG embedded in model.glb
└── scripts/
    ├── build_green_screen_composite.py
    ├── render_composite.py
    ├── build_stage.py
    ├── export_glb.py
    ├── check_scene.py
    └── image_io.py
```

## Caveats

- **Node names vs. Blender 5.3.1 API.** There is no `CompositorNodeDespill` in Blender 5.3.1; despill is done by the dedicated `Despill` node, which is a `CompositorNodeColorSpill` (Color Spill: Spill Channel G, Limit Method Average, Limit Strength 1.0). Likewise the old `CompositorNodeComposite` is replaced by `Composite_Out` (`NodeGroupOutput`), and `MixRGB` / `Math` are `ShaderNodeMix` / `ShaderNodeMath`. The Keying node's built-in despill is switched off because its `Image` output (which zeroes keyed pixels and would be the only consumer) is deliberately not routed. The README, `assets/report.json` and the audit all report the node names alongside the real `bl_idname`s.
- **Keying highlights and the object-index holdout.** Keying's matte alone punched holes through Suzanne's clipped specular highlights (2,978 px at frame 24; the sky showed through the cyan-white crown highlight and a few warm slivers). Rather than hide that, the compositor uses the object-index matte as a core/holdout: `Matte_Holdout = max(Keying.Matte, ID_Mask.Alpha)`, with RGB taken from the raw plate (not from Keying's zeroed `Image`). Keying still keys the entire backdrop and contributes the edge region where the mask is partial, and the holdout guarantees Suzanne is never keyed through. The measured matte is therefore the final keyed foreground alpha (the one that actually composites), not Keying's raw matte. Keying White Level is lowered from 1.0 to 0.75 so the keyer's own interior matte is opaque (at 1.0 most of Suzanne sat at 0.75–0.99); both facts are recorded in `assets/report.json` and checked by the audit.
- **Why Scene_FG is not denoised.** OpenImageDenoise darkened the outermost two pixel rows of the flat emissive backdrop at every prefilter/pass setting tried (corners came out e.g. (4, 221, 5) instead of (0, 255, 0)). Scene_FG therefore renders 320 raw samples with no denoiser (~2 s/frame): the backdrop is byte-exact (0, 255, 0) everywhere outside Suzanne's edge, and the shaded cheek carries a little fine grain that reads as texture. Scene_BG (40 samples) and exhibit renders do use denoise.
- **Green-dominance proxy vs the true silhouette.** A colour-only silhouette test on the FG plate (G > R + 60 and G > B + 60) is only a proxy: it misses anti-aliased boundary pixels and misclassifies green-lit shadows on Suzanne as backdrop. That is why the audit measures backdrop purity against the saved matte (all pixels beyond 1 px of the matte support are byte-exact (0, 255, 0)) and reports IoU against the proxy (0.96249, not 1.0) alongside the exact hole count (0) and opaque-core fraction (100 %).
- **Shot vs. loop.** The 48-frame shot is one continuous 360° turn: the MP4 starts at yaw −210.5° (Suzanne's back three-quarter) and ends at +142.0°; the 48th 7.5° step is the key at frame 49 (+149.5° ≡ −210.5°), which is what makes the motion periodic. The MP4 is a linear shot, not a seamless loop; the exhibit clip `GreenScreen_48f` starts at the hero −38° pose and has 48 keys spanning 352.5°, so a looping player wraps with exactly one 7.5° step (no visible hitch).
- **MP4 compression.** H.264 4:2:0 is lossy; the PNG `renders/composite_frame_24.png` (and `renders/hero.png` cropped from it) is the measured artifact. The decoded MP4 frame 24 differs by MAE 1.246 / 255, PSNR 40.50 dB, and also carries zero green-excess pixels. The encode now forces frame-level bt709 primaries / transfer / matrix via the filter chain (`setparams`), so ffprobe reports bt709 for all three.
- **Model Room verified** on the fresh production build on port 4173 with Ardia (session `batch5-green-final`): the `Key Stage` wide card sits in row 4 beside `The Home End`, its 1600 × 1000 thumbnail loads (`complete`, `naturalWidth = 1600`), and `/models/green-screen-composite` reaches `main.viewer-page[aria-busy="false"]` in about 0.52 s showing the green cyclorama, coral Suzanne and the 16:9 monitor playing the finished composite, with the placard clear of the stage. Three screenshots 1.5–1.8 s apart all differ as the 48-frame clip plays. The coordinator re-ran `check_scene.py` against the saved scene: 76/76 checks passed, 0 failed. Lighting/look in the web viewer differs slightly from the Cycles stills (emissive materials are unlit and the viewer has its own environment and tone mapping); `bloom: 0` avoids green bloom bleeding over the stage.
- **Stylised background.** Dunes are real displaced geometry, but the mesas are flat-shaded low-poly buttes and their distance haze is a 24 % emission mix, not volumetric scattering. The sun's glow is a procedural world shader term, not a physically simulated atmosphere. The horizon line in the BG rises slightly from frame 1 to 48 as the camera pushes in; Suzanne's silhouette overlap stays in the same range across the shot.
- **GLB size / textures.** The Suzanne in the GLB is the level-2 subdivided real monkey (15,744 triangles) and the only texture is the 1280 × 720 program JPEG; the stage uses plain PBR colours and emissive factors, so the GLB stays at 0.55 MB. `Ex_Cyclorama_Green` is exported double-sided (emissive) so it is visible from any orbit angle; the program screen is single-sided and faces the hero side.
- **Re-render tolerance.** The rim-glow and reproduction figures come from the audit's in-memory frame-24 re-render on the Metal GPU. Between runs the GPU Cycles/OIDN plates can differ by 1 LSB on a handful of pixels, so the derived glow deltas vary by about ±0.01/255 in the mean and ±2 pixels in the "altered" count; the saved composite, matte and the headline figures (mean alpha, green-excess count, MP4/GLB measurements) are unchanged run to run. All pass/fail thresholds have margin well beyond this noise.
- **README numbers.** Every figure quoted in this README was filled from the audit's `assets/report.json` and `assets/glb_report.json` after the final renders; `check_scene.py` re-checks that the README still contains the measured mean alpha, green-excess proportion, frame range and the names of all 26 compositor nodes.

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "linear"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Lights: 0 directional, 0 soft spot and 0 point lights; 0 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
