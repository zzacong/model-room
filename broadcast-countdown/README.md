# T-Minus Ten

A twelve-second broadcast countdown assembled entirely inside Blender 5.3's Video Sequence Editor — no imported footage, no image strips, no keyed movie clips. Every pixel comes from generated colour strips and Barlow Condensed text strips; every sound is a synthesised sine WAV; every motion comes from F-curves on the strips themselves. Numerals **10** through **1** hold the stage for thirty frames each and **LAUNCH** takes over for sixty frames, while a twelve-segment progress track fills amber one second at a time, the status tally switches from `ON AIR` to `LIFTOFF`, and the last six frames fade linearly to black. The sequence is also shown on the **LUMEN TC-12**, an on-air confidence monitor built procedurally in the same `.blend`: a graphite unibody with a titanium bezel and orange inlay, a glowing tally bar that flips amber to gold for liftoff, knurled chin controls and a hinged stand. Its emissive screen layers replay the VSE-rendered graphics as a real 12-second, 30 fps glTF animation, so Model Room plays the whole countdown with the same eased numeral pops and frame-by-frame fade.

![T-Minus Ten](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): **1.89 MB** (1,983,840 bytes), 102 nodes, 71 meshes instanced to 101 mesh nodes, **35,590 instanced triangles** (31,182 unique), 21,394 unique vertices, 40 single-sided materials, 40 embedded PNG images (857 KB), no cameras, lights or skins, one clip `BroadcastCountdown_360f` (62 channels = 31 translation + 31 scale, **361 STEP keys each**, **12.000 s** at 30 fps). Fixes the earlier WebGL z-fighting; the depth-safe screen stack is described under [The monitor and web export](#the-monitor-and-web-export) |
| `scene.blend` | Editable Blender source (1,029,953 bytes): the live VSE with 61 strips, the `Presentation` collection (TC-12 monitor, stand, 29 emissive screen layers, `Monitor_Rig`) and the `Studio` collection (cyclorama, 6 lights, 6 cameras). Fonts, WAVs and screen layers are packed |
| `model.json` · `thumbnail.webp` | Gallery manifest (`T-Minus Ten`, `wide`, accent `#FF6B1A`, viewer overrides) and 1600 × 1000 WebP card from `renders/hero.png` (40,132 bytes) |
| `renders/hero.png` | 1600 × 1000 Cycles hero still, frame 100 — "7" settled on the TC-12, four segments lit, amber tally bar |
| `renders/launch.png` | 1600 × 1000 hero camera at frame 322 — amber `LAUNCH`, `LIFTOFF`, gold tally bar, eleven segments lit |
| `renders/pop.png` | 1600 × 1000 closer camera at frame 92 — "7" mid-pop at 128.5% |
| `renders/detail.png` | 1400 × 1000 close-up at frame 100 — `LUMEN TC-12` badge, orange bezel corner, caption and first segments |
| `renders/rear.png` | 1600 × 1000 rear three-quarter at frame 100 — rear pack, vents, VESA plate, connector bay, hinge and stand |
| `renders/broadcast-countdown.mp4` | The rendered sequence: 1920 × 1080, 30 fps, 360 frames, **12.000 s**, H.264 High `yuv420p` plus AAC mono 48 kHz (334,967 bytes) |
| `renders/sequence_10_pop.png` | VSE frame 1 — "10" at 130% |
| `renders/sequence_07.png` · `sequence_03.png` | VSE frames 100 and 220 — "7" and "3" settled with 4 and 8 segments lit |
| `renders/sequence_launch.png` · `sequence_fade.png` | VSE frames 320 (LAUNCH) and 358 (four of six fade steps) |
| `assets/audio/` | `beep_880hz_100ms.wav` (4,800 samples), `tone_1320hz_500ms.wav` (24,000 samples) and `soundtrack.wav` (576,000 samples = 12.0 s) |
| `assets/screens/` | 29 PNG screen layers rendered straight from the VSE at 1280 × 720: 12 one-second plates, 10 RGBA numerals, 1 RGBA LAUNCH layer and 6 fade frames |
| `assets/fonts/` | Barlow Condensed ExtraBold and IBM Plex Mono Medium/SemiBold (Google Fonts, SIL OFL; licences alongside) |
| `assets/report.json` | Full measured audit: headline figures, every text strip, scale curves, fade, audio, pixel measurements from the MP4, coverage, presentation depth stack with 24-bit depth-precision margins, and GLB readback |
| `assets/sequence_report.json` · `audio_report.json` · `screens_report.json` · `presentation_report.json` · `render_report.json` · `glb_report.json` | Build-stage reports (strip dump, audio measurements, layer map and composition error, presentation census with the depth stack, ffprobe render stats, GLB census with per-key depth and parking checks) |
| `scripts/generate_audio.py` | Standard-library WAV synthesiser (sine + raised-cosine edges), soundtrack mix and `audio_report.json` |
| `scripts/build_broadcast_countdown.py` | Deterministic VSE builder from factory startup: 61 strips, F-curves, metadata, packed fonts/audio, saves `scene.blend` |
| `scripts/render_sequence.py` | Renders all 360 VSE frames in a temp folder, encodes the MP4 with ffmpeg, writes the VSE stills and the 29 screen layers |
| `scripts/build_presentation.py` | Adds the TC-12 monitor, stand, screen materials, depth-separated layer stack, 361-key STEP animation (translation + scale) and studio to `scene.blend` |
| `scripts/render_views.py` | Headless Cycles still renderer for the five studio cameras (`use_cycles_gpu()` Metal helper with CPU fallback) |
| `scripts/export_glb.py` | Exports only `Presentation` to `model.glb`, reads it back, verifies every cue, every layer's active/parked depth and the depth ordering, and writes `glb_report.json` (40 checks) |
| `scripts/check_scene.py` | Read-only audit of the saved sequence, WAVs, MP4 pixels and audio, stills, manifest, presentation depth stack and GLB; writes `assets/report.json` (83 checks) |

## The sequence

### Timeline and canvas

| Setting | Value |
| --- | --- |
| Canvas | 1920 × 1080, 100%, square pixels |
| Frame rate | 30 fps (`fps_base` 1.0) |
| Frame range | 1–360 → **360 frames = 12.000 s** |
| Colour management | display sRGB, view transform `Standard`, look `None`, sequencer space sRGB (strip colours are display-referred hex, so rendered PNG values match the palette exactly) |
| Render path | `scene.render.use_sequencer = True`; VSE renders 360 frames in ≈ 22 s |

### Strip stack (61 strips, 50 channels)

| Channels | Strips | Type | Role |
| --- | --- | --- | --- |
| 1 | `BG_INK` | COLOR | Ink background `#050D1A`, frames 1–360 |
| 2 | `STAGE_BAND` | COLOR | Slightly lifted stage field `#081526`, y 150–930 |
| 3–4 | `RULE_TOP`, `RULE_BOTTOM` | COLOR | 2 px hairlines `#18324E` at y 150 and 928 |
| 5–6 | `RAIL_LEFT`, `RAIL_RIGHT` | COLOR | 2 px side rails `#1F3F60`, x 64 and 1854, y 178–902 |
| 8–9 | `TALLY_HALO`, `TALLY_PIP` | COLOR | Amber diamond pip at (106, 75): 34 px halo at 18% alpha and 18 px pip, both rotated 45° |
| 11–22 | `TRACK_BASE_01` … `TRACK_BASE_12` | COLOR | Twelve 96 × 10 px dim segments `#17304C` at y 966–975, 12 px gaps |
| 23–34 | `TRACK_LIT_01` … `TRACK_LIT_12` | COLOR | One overlay per segment, switching on at frames 1, 31, 61 … 331; amber `#FF6B1A` for seconds 1–10, cream `#F5F0E6` for the two LAUNCH segments |
| 41 | `STATUS_ONAIR` / `STATUS_LIFTOFF` | TEXT | IBM Plex Mono SemiBold 28 px: `ON AIR` frames 1–300, `LIFTOFF` in amber frames 301–360 |
| 42–43 | `HEADER_CENTRE`, `HEADER_FEED` | TEXT | IBM Plex Mono Medium 24 px steel `#819EBC`: `L A U N C H   C O N T R O L` and `FEED 01  //  30 FPS`, frames 1–360 |
| 44–45 | `FOOT_START`, `FOOT_END` | TEXT | IBM Plex Mono Medium 22 px: `00:00` and `00:12` under the progress track ends, frames 1–360 |
| 50 | `NUM_10` … `NUM_01`, `TITLE_LAUNCH` | TEXT | Hero cues: Barlow Condensed ExtraBold 800 px cream numerals and 580 px amber `LAUNCH`, centre-anchored at (960, 540) |
| 60 | `FADE_BLACK` | COLOR | Black fade strip, frames 355–360, on the top visual channel, `ALPHA_OVER` with keyed `blend_alpha` |
| 101–111 | `BEEP_10` … `BEEP_01`, `TONE_LAUNCH` | SOUND | Ten 3-frame beeps and one 15-frame tone on their own channels |

There are **33 COLOR strips, 17 TEXT strips and 11 SOUND strips**. No image, movie, mask, scene or meta strips exist, and no channel carries two overlapping strips. Blender 5.3 no longer offers a Transform effect strip (it is absent from `new_effect`'s type enum), so the scale motion lives on each strip's own Transform F-curves, which is also how transforms are keyed in the 5.x editor; the fade is a black COLOR effect strip with a keyed alpha. Blender 5.x also calls the strip list `strips` / `strips_all` rather than `sequences` — both are handled in the scripts.

### Cues, text strips and centring

Every hero strip carries its cue as custom properties (`role`, `value`, `window_frames`, `pop_frames`, `optical_nudge_px` …). The VSE centres each text line box on `location`; lining figures sit slightly below that box, so each strip gets a measured sub-8 px optical nudge so that its settled ink bounding box lands on (960, 540).

| Text strip | Text | Start frame | End frame | Frames | Font / size | Measured ink centre in MP4 |
| --- | --- | --- | --- | --- | --- | --- |
| `NUM_10` | `10` | 1 | 30 | 30 | Barlow Condensed ExtraBold 800 px | (960.5, 540.0) |
| `NUM_09` | `9` | 31 | 60 | 30 | 〃 | (959.5, 540.0) |
| `NUM_08` | `8` | 61 | 90 | 30 | 〃 | (959.5, 540.0) |
| `NUM_07` | `7` | 91 | 120 | 30 | 〃 | (960.5, 540.0) |
| `NUM_06` | `6` | 121 | 150 | 30 | 〃 | (959.5, 540.0) |
| `NUM_05` | `5` | 151 | 180 | 30 | 〃 | (960.5, 539.5) |
| `NUM_04` | `4` | 181 | 210 | 30 | 〃 | (960.0, 539.5) |
| `NUM_03` | `3` | 211 | 240 | 30 | 〃 | (959.5, 540.0) |
| `NUM_02` | `2` | 241 | 270 | 30 | 〃 | (960.0, 539.5) |
| `NUM_01` | `1` | 271 | 300 | 30 | 〃 | (959.5, 539.5) |
| `TITLE_LAUNCH` | `LAUNCH` | 301 | 360 | 60 | Barlow Condensed ExtraBold 580 px, amber | (960.5, 540.5) |
| `STATUS_ONAIR` | `ON AIR` | 1 | 300 | 300 | IBM Plex Mono SemiBold 28 px | label, left at x 138 |
| `STATUS_LIFTOFF` | `LIFTOFF` | 301 | 360 | 60 | IBM Plex Mono SemiBold 28 px, amber | label, left at x 138 |
| `HEADER_CENTRE` | `L A U N C H   C O N T R O L` | 1 | 360 | 360 | IBM Plex Mono Medium 24 px | header, centred |
| `HEADER_FEED` | `FEED 01  //  30 FPS` | 1 | 360 | 360 | IBM Plex Mono Medium 24 px | header, right at x 1824 |
| `FOOT_START` | `00:00` | 1 | 360 | 360 | IBM Plex Mono Medium 22 px | footer, left at x 318 |
| `FOOT_END` | `00:12` | 1 | 360 | 360 | IBM Plex Mono Medium 22 px | footer, right at x 1602 |

Measured from the encoded MP4, all eleven hero ink bounding boxes sit within **0.5 px** of (960, 540). LAUNCH measures 1642 × 414 px (x 140–1781, y 334–747).

### Eased numeral pop

Each `NUM_xx` strip has four F-curve keys (scale X and scale Y) in `scene.animation_data.action` (`BroadcastCountdown_Cues`):

- key 1 at the number's start frame: **1.30**; key 2 at start + 5: **1.00**; interpolation **SINE**, easing **EASE_OUT** on every key;
- value on the six pop frames (offsets 0…5) is `1.30 − 0.30 · sin(π/2 · k/5)`, i.e. **1.300000, 1.207295, 1.123664, 1.057295, 1.014683, 1.000000**, then held at 1.000000 for the remaining 24 frames;
- for comparison, linear keys would give 1.30, 1.24, 1.18, 1.12, 1.06, 1.00 — the ease-out completes 58.8% of the travel in the first two intervals (linear would be 40%) and settles gently;
- the scale pivot is the strip origin (0.5, 0.5) = frame centre; at 130% the "10" ink spans y 164–916, still inside the stage band (150–930). `TITLE_LAUNCH` has no scale keys.

### Six-frame fade to black

`FADE_BLACK` is a full-frame black COLOR strip on frames **355–360** (six frames, channel 60, above every other visual strip) with `blend_type = ALPHA_OVER`. Its `blend_alpha` F-curve has two LINEAR keys: **0.0 at frame 354** and **1.0 at frame 360**. Evaluated alphas on the six fade frames are **1/6, 2/6, 3/6, 4/6, 5/6, 1.0**, so frame 355 is already 1/6 dark and frame 360 is fully black.

### Audio

`scripts/generate_audio.py` synthesises every sample with the standard library (`wave`, `array`, `math`): 48 kHz, 16-bit, mono PCM, amplitude 0.72, raised-cosine attack/release edges so the tones never click.

| WAV | Waveform | Measured | Samples | Bytes |
| --- | --- | --- | --- | --- |
| `beep_880hz_100ms.wav` | 880 Hz sine, 4 ms attack, 14 ms release | **880.0 Hz**, 0.100 s, RMS 0.47955, peak 0.71997 | 4,800 | 9,644 |
| `tone_1320hz_500ms.wav` | 1320 Hz sine, 6 ms attack, 60 ms release | **1320.0 Hz**, 0.500 s, RMS 0.48764, peak 0.71997 | 24,000 | 48,044 |
| `soundtrack.wav` | the 11 events placed at exact cue sample offsets | 12.0 s, peak 0.71997 | 576,000 | 1,152,044 |

At 30 fps the beep is exactly 3 frames and the tone exactly 15 frames. Each event is placed at `(start_frame − 1) × 1600` samples: 0, 48,000, 96,000 … 432,000 (0.0–9.0 s) for the ten beeps and 480,000 (10.0 s) for the LAUNCH tone. `render_sequence.py` muxes this mix into the MP4 as AAC at 48 kHz.

## Report

All figures below are measured from the final saved `scene.blend`, WAVs, `renders/broadcast-countdown.mp4` and `model.glb` by `scripts/check_scene.py` (**83/83 checks passed**, see `assets/report.json`).

| Requested figure | Measured | Status |
| --- | --- | --- |
| 12-second sequence | 360 frames at 30 fps, frames 1–360 = **12.000 s**; MP4 container, video and audio all 12.000 s | ✅ |
| 1920 × 1080 at 30 fps | Scene 1920 × 1080 @ 100%; MP4 H.264 1920 × 1080, 30/1 fps, 360 frames | ✅ |
| Numbers 10 through 1 in descending order, 30 frames each | 10 strips `NUM_10`…`NUM_01` at frames 1–30, 31–60, 61–90, 91–120, 121–150, 151–180, 181–210, 211–240, 241–270, 271–300; every cut lands on its cue frame in the MP4 | ✅ |
| Centred `LAUNCH` title lasting 60 frames | `TITLE_LAUNCH` text `LAUNCH`, frames **301–360** (60 frames), ink bbox 1642 × 414 px centred at (960.5, 540.5) | ✅ |
| Each number animates 130% → 100% over its first six frames, eased | 20 F-curves, keys 1.30 @ start and 1.00 @ start + 5, `SINE` / `EASE_OUT`; evaluated **1.300000, 1.207295, 1.123664, 1.057295, 1.014683, 1.000000** (max error vs analytic 0.0); MP4-measured height ratios (e.g. "7") **1.3005, 1.2075, 1.1252, 1.0572, 1.0143, 1.0000**, worst error 0.0036 across all ten numbers | ✅ |
| Six-frame fade to black at the end | `FADE_BLACK` frames **355–360**, alpha 0 @ 354 → 1 @ 360 LINEAR, evaluated alphas 0.1667, 0.3333, 0.5, 0.6667, 0.8333, 1.0; MP4 mean luma 36.60, 28.89, 22.10, 14.38, 6.84, 0.00 against a 44.41 base; frame 360 max RGB 0 | ✅ |
| 880 Hz beep lasting 0.1 s at the beginning of each number | 10 beep strips on frames **1, 31, 61, 91, 121, 151, 181, 211, 241, 271** (3 frames each); WAV measures **880.0 Hz**, 4,800 samples = 0.100 s; MP4 audio events detected at 0.0–9.0 s, 880 Hz, 0.10 s | ✅ |
| 1320 Hz tone lasting 0.5 s when the final title appears | 1 tone strip `TONE_LAUNCH` on frames **301–315** (15 frames, starts on the first LAUNCH frame); WAV measures **1320.0 Hz**, 24,000 samples = 0.500 s; MP4 audio event at 10.000 s, 1320 Hz, 0.49 s | ✅ |
| **Number of audio strips** | **11** (10 × 880 Hz beeps + 1 × 1320 Hz tone), channels 101–111 | ✅ |
| **Gaps in the visual timeline** | **None.** Visual strips cover frames 1–360 (360/360, range 1–360, missing none); `BG_INK` spans the whole timeline; all 354 pre-fade frames decoded from the MP4 carry rendered graphics (min luma std 41.87); only the fade ends black | ✅ |

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only, never saves it, and passes **83/83 checks** with 0 failures. It decodes selected full-resolution frames from the MP4 (all 60 pop frames, every settled numeral, LAUNCH, the fade frames and progress probes) plus all 360 frames at 160 × 90; nothing below is taken from build-time assumptions.

- **Timeline and strips** — scene `BroadcastCountdown`: 1920 × 1080 at 100%, square pixels, 30 fps, frames 1–360, 360 frames, 12.000 s, `use_sequencer = True`, Standard/None, sRGB, saved on frame 1. 61 strips: 33 COLOR, 17 TEXT, 11 SOUND; no image/movie/mask/scene/meta strips; unique names; nothing muted; channels 1–111; 50 channels used with zero same-channel overlaps. Visual strips cover 1–360 with no missing or out-of-range frames.
- **Text strips** — all 17 confirmed for text, typeface, size, frames and alignment; the 11 hero cues tile 1–360 back-to-back (30 frames each, LAUNCH 60); all three fonts are packed in the `.blend` and stored under `assets/fonts/`. Measured in the MP4 at each number's settled frame: all eleven ink bounding boxes are centred within **0.50 px** of (960, 540).
- **Scale curves** — evaluated through the RNA on frames start…start+7 for all ten numbers: max error against `1.30 − 0.30 sin(π/2·k/5)` is **0.0**, every key is `SINE` / `EASE_OUT`, scale_x equals scale_y, and values hold 1.0 from frame start + 5 through the end of the number. In the MP4, the height-ratio pop matches the analytic curve within **0.0036** and width ratios within 0.03 on every number; frames inside each number change by at most 0.001/255 before the cut, confirming full 30-frame holds.
- **Fade** — strip, channel, keys and evaluated alphas as above. Decoded MP4 luma ramp: frame 354 = 44.408; frames 355–359 = 36.602, 28.887, 22.101, 14.382, 6.837 (max deviation from the ideal linear ramp 0.718/255, H.264 noise); frame 360 = 0.000 with max RGB 0 and zero non-black pixels. Frames 353 and 354 are identical in brightness (steady LAUNCH).
- **Audio** — 11 SOUND strips at frames 1, 31 … 271 and 301, durations 3 and 15 frames, all matching the start frame of their text cue; 48 kHz mono 16-bit WAVs, packed in the `.blend` (144,484 packed bytes across 11 sound datablocks) and present in `assets/audio/`. WAV measurements: beep 880.0 Hz / 0.100 s / 4,800 samples; tone 1320.0 Hz / 0.500 s / 24,000 samples; `soundtrack.wav` 576,000 samples = 12.0 s with sample-exact event copies at offsets 0, 48,000 … 432,000 and 480,000. Decoded from the MP4's AAC track: 11 events at **0.000, 1.000, 2.000, 3.000, 4.000, 5.000, 6.000, 7.000, 8.000, 9.000 s (880 Hz, 0.10 s)** and **10.000 s (1320 Hz, 0.49 s)**, zero tail RMS after 10.7 s.
- **MP4 and pixels** — 1920 × 1080, 30 fps, H.264 High `yuv420p` (184 kb/s), AAC 48 kHz mono (29 kb/s), 360 frames, 334,967 bytes, 12.000 s. Palette probes on frame 103: ink (5, 13, 27), stage (9, 21, 39), hairline, rail, amber pip (254, 107, 27) and dim track all match the brand hex values within H.264 tolerance; progress probes at frames 300, 302 and 332 confirm amber segments 1–10 lighting at each second and cream segments 11–12 at frames 301 and 331.
- **Screen layers** — 29 PNGs at 1280 × 720 (571 KB total): 12 plates, 10 RGBA numerals, 1 RGBA LAUNCH layer, 6 fade frames. Re-composing plate + RGBA layer reproduces the VSE frame at 1280 × 720 with mean absolute error **0.069–0.080 / 255** (frames 13, 103, 253, 313).
- **Stills and manifest** — hero/launch/pop/rear 1600 × 1000, detail 1400 × 1000, five 1920 × 1080 VSE stills, `thumbnail.webp` 1600 × 1000 (40,132 bytes). `model.json` validates: title `T-Minus Ten`, description, four tags, shape `wide`, accent `#FF6B1A`, viewer keys `defaultView`, `exposure`, `bloom`, `environmentIntensity`, `heroDirection`.
- **GLB** — glTF 2.0 binary, **1,983,840 bytes (1.89 MB)**, 102 nodes, 71 meshes (101 mesh nodes), 35,590 instanced triangles (31,182 unique), 21,394 unique vertices, 40 materials (11 chassis/emissive + 29 screen; **all single-sided, `doubleSided: false`**), 40 embedded PNG images (29 source layers; the 11 RGBA layers are split by the exporter into an RGBA base-colour image and an RGB emissive image), 857 KB of image data, extensions `KHR_materials_clearcoat` and `KHR_materials_specular`; no cameras, lights or skins; no `Cam_`, `Light_` or `Studio_` nodes. `Monitor_Rig` is a scene root with 90 direct children (monitor parts, 29 screen layers, both tally lenses); the stand is 11 further roots. Bounds 1.16 × 0.32 × 0.786 m (x ±0.58, y −0.10…+0.22, z 0…0.786 before Y-up conversion).
- **GLB depth-safe stack and animation** — one clip `BroadcastCountdown_360f`: **62 channels (31 translation + 31 scale)**, **361 STEP keys each** at 1/30 s spacing, t = 0.000000…12.000000 s, zero irregular intervals. Reading the accessors back: every numeral's first six scale keys are **1.300000, 1.207295, 1.123664, 1.057295, 1.014683, 1.000000** (max |Δ| vs analytic 5.6 × 10⁻⁸); plates gate exactly to their 30-frame seconds; LAUNCH is visible 301–354; the six fade plates 355–360 are visible on one frame each; amber tally covers 1–300 and gold covers 301–360; key 361 equals key 1 on both translation and scale for all 31 layers, so the clip loops seamlessly every 12.0 s. STEP interpolation means a key is held until the next 1/30 s key, so cuts are never interpolated between frames on 60 Hz or 120 Hz displays. A Blender re-import in a throwaway in-memory scene finds 101 meshes, 1 action (frame range 0–360 @ 30 fps), 40 images and no cameras or lights.
- **WebGL depth safety (z-fighting fix)** — measured from the saved scene and the GLB readback in glTF monitor-local coordinates (+Z out of the screen toward the viewer): `Body_Shell` front **+0.0300**, `Screen_Liner` front **+0.0330**, active plate **+0.0360**, numeral/LAUNCH **+0.0390**, fade plane **+0.0420**, gasket front ring **+0.0435**, bezel front **+0.0460**; tally lenses **+0.0355** (amber) / **+0.0362** (gold). Every neighbouring pair in the screen stack is separated by **3.0 mm** (plates are 6.0 mm in front of the shell, fades 6.0 mm in front of plates); the 2.5 mm gaps before the gasket and bezel front sit outside the screen aperture. Inactive layers are never left on a screen plane: on every hidden key all 31 animated nodes sit at local z = **−0.0100** (40 mm inside the opaque shell, 46 mm behind the plate plane) with scale **0.0001**; no two layers share a z while visible, and all quads/closed shells are single-sided. With a 24-bit depth buffer the 3.0 mm gaps equal **28.9** depth-buffer units at 2.5 m and **11.3** units at 4 m for a Model Room-style fit (`near = radius/200`, `far = radius*200` with radius 0.719 from the AABB half-diagonal → near 0.003593, far 143.73; the live three.js bounds radius of 0.7547 gives near 0.00377 / far 150.9, slightly more margin), **24.2 / 9.4** units for near 0.003 / far 1000, and **189.3 / 73.9** units for the reported stress test near 0.0235 / far 1000. The `.blend` side was checked at frames 1, 2, 6, 30, 31, 100, 300, 301, 322, 354–356, 360 and 361 (e.g. frame 100: only `Screen_Plate_03` +0.0360, `Screen_Num_07` +0.0390 and `Tally_Lens_Amber` +0.0355 active, 28 layers parked; fade frames 355/360: fade plane +0.0420 in front of plate 11 +0.0360, LAUNCH and all numerals parked). `assets/glb_report.json` (40/40 export checks) and `assets/presentation_report.json` record the same layout.
- **Model Room** — verified live in Model Room on the fresh production build on port 4173 with Ardia (sessions `model-countdown3`, `model-countdown4`): the `T-Minus Ten` card sits in row 5 of the gallery beside `Kestrel K4` with its loaded 1600 × 1000 thumbnail and 2.0 MB size, and `/models/broadcast-countdown` reaches `aria-busy="false"` in about 1.2 s with the placard and one WebGL canvas. The live three.js screen is clean throughout the loop — "9", "7", "1", orange LAUNCH with the gold tally bar and the tally in LIFTOFF, then the loop restarting at "10" — with no grey blocks after the depth-stack fix. The coordinator re-ran `check_scene.py` against the saved scene: 83/83 checks passed. As a local sanity check, the exported GLB was rendered in headless Google Chrome with three.js `GLTFLoader` (WebGL2, ANGLE Metal, 24-bit depth, ACES) using the Model Room-style hero fit with both near 0.0036 / far 143.7 and the reported stress case near 0.0235 / far 1000 at t = 0.02, 0.10, 0.25, 3.30, 10.60, 11.85 and 11.98 s: the screen is clean in every frame (no grey blocks or lines), the "10" pop, settled numerals, orange LAUNCH with the gold tally bar at the top, the frame-by-frame fade and the black final frame all render as expected. This local render is not a substitute for the live Model Room screenshots.

## The monitor and web export

- **Monitor (`Presentation` collection, 102 objects).** `Monitor_Rig` sits at (0, 0, 0.405 m) with a −5° backward tilt. `Body_Shell` (1.124 × 0.674 × 0.058 m, graphite `Monitor_Graphite`, metallic 0.78, roughness 0.36) backs a `Body_RearPack` with eight vent slots, a 0.132 m VESA plate, four socket screws, a label plate and a connector bay (IEC inlet, three coax sockets, SDI plate). `Bezel_Frame` (1.160 × 0.710 m, titanium `Monitor_Titanium`, metallic 0.82, clearcoat) surrounds a 0.978 × 0.558 m opening, with a 0.977 × 0.557 m rubber `Bezel_Gasket`, an `Accent_Orange` 5 mm inlay ring (`Bezel_Accent`) and the recessed 0.960 × 0.540 m screen. The top tally bar (`Tally_Foot`, `Tally_Housing`, orange end caps, emissive amber/gold lenses) shows above the bezel from the hero camera. The chin carries speaker slots, an orange pip, raised `LUMEN` and `TC-12` badges, a power LED, four pill buttons and a 46-tooth knurled knob with an orange index line. `Stand_Base` (0.56 × 0.32 m weighted foot with rubber feet, orange inlay and titanium collar), a lofted `Stand_Neck` (17 rounded sections), a brushed-steel hinge barrel with dark caps, thirteen top vents and rear details complete the hardware. All bevels and fillets are procedural meshes (no modifiers, no booleans).
- **Materials.** Seven chassis materials plus `Tally_Amber`, `Tally_Gold`, `Chin_Led` and `Badge_Aluminium`; 29 screen materials emit their layer at strength 1.0 with black base colour. In the GLB the plates are `OPAQUE` emissive materials; the ten numerals and LAUNCH are `alphaMode: BLEND` emissive materials whose alpha comes from the RGBA PNG. Every material has backface culling enabled (`doubleSided: false`), so a front-facing screen quad parked inside the shell can never be drawn from behind.
- **Depth-safe screen stack (WebGL z-fighting fix).** The first export placed plates at glTF z = +0.0300, coplanar with the `Body_Shell` front face, numerals only 0.8 mm ahead and the backing 0.8 mm behind. That is invisible in Cycles but z-fights in WebGL at a 24-bit depth buffer and tight near plane (grey blocks over the lower screen). The stack is now separated in real geometry, expressed in monitor-local glTF z (+Z out of the screen, metres):

  | Surface | glTF local z | Gap to the surface behind it |
  | --- | --- | --- |
  | `Bezel_Frame` front / `Bezel_Gasket` front ring | +0.0460 / +0.0435 | 2.5 mm lip; ring is 1.5 mm in front of the fade plane and outside the 0.960 × 0.540 m aperture |
  | Fade planes `Screen_Fade_355…360` | **+0.0420** | 3.0 mm in front of numerals / 6.0 mm in front of plates |
  | Numerals `Screen_Num_10…01`, `Screen_Title_Launch` | **+0.0390** | 3.0 mm |
  | Plates `Screen_Plate_00…11` | **+0.0360** | 3.0 mm in front of the liner; **6.0 mm in front of the shell** |
  | `Screen_Liner` front (matte black backing, 1.5 mm thick) | **+0.0330** | 3.0 mm |
  | `Body_Shell` front | **+0.0300** | — |
  | `Tally_Lens_Amber` / `Tally_Lens_Gold` front | +0.0355 / +0.0362 | on the top tally bar (no overlap with the aperture) |
  | Parked hidden layers (all 31 animated nodes when inactive) | **−0.0100**, scale 0.0001 | 40 mm behind the shell front, 46 mm behind the plate plane, collapsed |

  The gasket front ring also moved forward (from y −0.036 to −0.0435 in Blender terms) and deepened to 0.0235 m so it still lines the whole recess; the liner is a 1.5 mm slab at +0.0330 (it used to sit inside the shell at +0.0292). The active 0.960 × 0.540 m aperture is unchanged and still fits inside the 0.962 × 0.542 m gasket opening with 1 mm clearance all round, so the framing in Cycles and WebGL looks the same or slightly crisper.
- **Screen layers and animation.** The VSE renders one steady plate per second with the hero type and fade muted (`plate_00`…`plate_11`), one transparent RGBA layer per numeral and for LAUNCH, and six full fade frames (355–360), all at native layout and captured at 1280 × 720. In `scene.blend` and `model.glb` the layers are stacked quads parented to `Monitor_Rig`. Every frame 1–361 is keyed on **translation Y and scale** (62 channels, CONSTANT keys in Blender → glTF STEP): plates take turns for 30 frames each at +0.0360; each numeral is visible for its 30 frames at +0.0390 and scaled about the screen centre with the same sine ease-out as its VSE F-curve; LAUNCH is visible 301–354 at +0.0390; the six fade frames sit at +0.0420 in front of plate 11 and replace the title on frames 355–360; the tally lens switches from amber to gold at frame 301 (both lenses keep their local y = +0.362 anchor and only change depth and scale). Hidden layers are parked at −0.0100 inside the shell at scale 0.0001. Because keys are STEP, every displayed state is exactly one 30 fps frame (no half-scaled transitions between keys on 60/120 Hz displays). Key 361 repeats key 1 on translation and scale, giving an exact 12.0 s loop (the black final frame is held for one frame, then the countdown restarts on "10" at 130%).
- **Studio (`Studio` collection, 13 objects, not exported).** A dark navy cyclorama (`#080C14`, roughness 0.30, clearcoat 0.14) sweeps from the desk into the backdrop, lit by six area lights: a narrow-spread cool key (52 W), a soft fill (9 W), a top light (14 W), a warm orange right rim (46 W), a cool blue left rim (24 W) and a low backdrop wash (6 W) over a near-black world. Cycles renders use 1600 × 1000 (detail 1400 × 1000), 256 samples with adaptive sampling and OpenImageDenoise on the Metal GPU via `use_cycles_gpu()`, `Standard` view transform with no look so the emissive screen keeps the VSE's cream `#F5F0E6` and amber `#FF6B1A`. Cameras: `Cam_Hero` (frame 100), `Cam_Launch` (322), `Cam_Pop` (92), `Cam_Detail` (100, badge/bezel/controls close-up) and `Cam_Rear` (100).
- **Gallery positioning.** A dark, cinematic product shot with the monitor slightly left of centre, a cool blue-grey falloff on the left and a warm orange floor wash on the right. Suggested viewer settings in `model.json`: `shape: "wide"`, `accent: "#FF6B1A"`, `defaultView: "hero"`, `exposure: 1.0`, `bloom: 0` (keeps screen colours and the orange inlay crisp), `environmentIntensity: 0.9`, `heroDirection: [-0.30, 0.19, 0.93]` matching `Cam_Hero`. On load Model Room loops `BroadcastCountdown_360f`, so the card and model page show "10" at 130% easing down, a new numeral each second, then orange LAUNCH with the tally turning gold and the screen fading to black before repeating. When re-curating the gallery, this project reads best in a wide slot beside other dark-background pieces such as `neon-sign` (colour contrast) rather than adjacent to light studio scenes; keep `malaysian-mahjong` and `illuminated-santa` in the final two slots.

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives elsewhere; `ffmpeg`, `ffprobe` and `cwebp` are expected on `PATH` (the scripts also look in `/opt/homebrew/bin`). One Blender process at a time is enough: the VSE build takes ~1 s, the 360-frame VSE render + MP4 + layers ~28 s, the five Cycles stills ~30 s on the Metal GPU, and the audit ~6 s.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. (optional) regenerate the WAVs and audio_report.json — also done by step 2
python3 scripts/generate_audio.py

# 2. Rebuild scene.blend from factory startup: VSE strips, F-curves, packed fonts + audio
"$BLENDER" -b --factory-startup --python scripts/build_broadcast_countdown.py

# 3. Render all 360 VSE frames, encode renders/broadcast-countdown.mp4, write VSE stills and 29 screen layers
"$BLENDER" -b scene.blend --python scripts/render_sequence.py

# 4. Add the TC-12 monitor, stand, screen materials, 361-key animation and studio to scene.blend
"$BLENDER" -b scene.blend --python scripts/build_presentation.py

# 5. Render the five Cycles stills into renders/ (optional args: cameras|all, scale, samples, out dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- all 1.0 256

# 6. Export Presentation to model.glb, read it back and check every cue
"$BLENDER" -b scene.blend --python scripts/export_glb.py

# 7. Refresh the gallery card from the hero still
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp

# 8. Audit everything read-only and refresh assets/report.json (exit 0 = all 70 checks pass)
"$BLENDER" -b scene.blend --python scripts/check_scene.py
```

The VSE build, audio synthesis, screen-layer render and GLB export are deterministic; Cycles stills reproduce the same image up to sub-pixel sampling noise. `scene.blend` after step 4 keeps the VSE project settings (1920 × 1080, 30 fps, frames 1–360, `use_sequencer = True`), so opening it and pressing render reproduces the sequence; `render_views.py` switches to the 3D studio and per-camera resolutions only in memory.

## Layout

```text
broadcast-countdown/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/
│   ├── hero.png · launch.png · pop.png · detail.png · rear.png
│   ├── sequence_10_pop.png · sequence_07.png · sequence_03.png · sequence_launch.png · sequence_fade.png
│   └── broadcast-countdown.mp4
├── assets/
│   ├── report.json · sequence_report.json · audio_report.json · screens_report.json
│   ├── presentation_report.json · render_report.json · glb_report.json
│   ├── audio/{beep_880hz_100ms,tone_1320hz_500ms,soundtrack}.wav
│   ├── fonts/{BarlowCondensed-ExtraBold,IBMPlexMono-Medium,IBMPlexMono-SemiBold}.ttf + OFL licences
│   └── screens/{plate_00…11,num_10…1,title_launch,fade_355…360}.png
└── scripts/
    ├── generate_audio.py
    ├── build_broadcast_countdown.py
    ├── render_sequence.py
    ├── build_presentation.py
    ├── render_views.py
    ├── export_glb.py
    └── check_scene.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "linear"`, exposure `1`, saturation `0.05`, bloom `0.0` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#070a12` at intensity `3.142`.
- Lights: 0 directional, 6 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
