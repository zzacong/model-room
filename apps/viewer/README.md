# Model Room

The central web viewer for the 3D projects in this workspace. Built with TanStack Start, React Three Fiber and Three.js.

## Run

Requires Node 22.12+ and pnpm.

```sh
pnpm install
pnpm dev        # syncs the catalog, then serves http://localhost:3000
pnpm build      # syncs the catalog, builds, and prerenders / plus every model page
pnpm preview    # serves the production build on http://localhost:4173
pnpm typecheck
pnpm lint
```

Browser checks and screenshots are done with Ardia. The app has no Playwright dependency.

## Routes

| Route           | What it does                                                       |
| --------------- | ------------------------------------------------------------------ |
| `/`             | Gallery of every project with a valid web export                   |
| `/models/$slug` | One full-screen viewer per top-level project, `slug` = folder name |

The model route server-renders the page chrome, metadata and loading state. Three.js is split into a lazy `ModelViewer` chunk and only loads on a model page. `pnpm build` prerenders `/` and every `/models/$slug` listed in the generated catalog into `dist/client`; `crawlLinks` stays off because the crawler would otherwise rewrite binary `.glb` links as HTML.

For static hosting, deploy `dist/client`. `vite preview` and any SSR runtime return real 404s for unknown slugs; a plain static host needs its usual unknown-path fallback to `index.html`. Set `VITE_SITE_URL` at build time (for example `VITE_SITE_URL=https://models.example.com pnpm build`) to emit absolute canonical, `og:url` and `og:image` URLs.

### Share cards

`pnpm sync` also renders hashed 1200×630 JPEG share cards into `public/og/` using `sharp`. Titles are converted to SVG paths with `opentype.js` and the bundled font subsets in `scripts/fonts/`, so cards do not depend on system fonts. The gallery gets `home.<hash>.jpg`, each model gets `<slug>.<hash>.jpg`, and `shareMeta()` in `src/lib/site.ts` emits the `og:*` and `twitter:*` tags. The image and canonical URLs are only emitted when `VITE_SITE_URL` is set.

### Vercel

Production deploys mirror the static build. [`vercel.json`](vercel.json) sets the Vite preset, `pnpm build`, `dist/client`, immutable caching for hashed assets and `main` as the only Git branch that triggers deployments. In the Vercel project, set Root Directory to `apps/viewer` and set `VITE_SITE_URL=https://model-room.zzacong.com` for Production. The build needs the repository's top-level project folders so `pnpm sync` can regenerate the catalog and assets from them.

## Add or update a model

A top-level project is published when its root contains:

```text
<slug>/
├── model.json        # title, description, tags, shape, accent, viewer overrides
├── model.glb         # canonical binary glTF
└── thumbnail.webp    # card image (16:10 for "wide", 4:5 for "tall")
```

...and its slug is listed in [`gallery.json`](gallery.json), an ordered JSON array of published project slugs. That file is the single source of truth for gallery display order: reorder the array to reorder the gallery, and add a new model's slug where it should appear. `pnpm sync` fails if a project has a `model.json` but is not listed, if an entry has no matching project, or if a slug is listed twice.

Run `pnpm sync` (also runs before `dev` and `build`). It validates every manifest and file first, then stages both assets and swaps them into `public/models/` with content hashes before regenerating `src/generated/catalog.ts`. A validation error never leaves the previous published asset set half-deleted. Duplicate exports and old viewer builds inside a project are never scanned.

Minimal `model.json`:

```json
{
  "title": "The Emerald Warden",
  "description": "A short gallery description.",
  "tags": ["Low-poly diorama", "Fantasy"],
  "shape": "wide",
  "accent": "#8A7CFF",
  "viewer": {
    "defaultView": "hero",
    "exposure": 1,
    "bloom": 0.35,
    "bloomThreshold": 0.82,
    "environmentIntensity": 0.72,
    "heroDirection": [0.68, 0.34, 1],
    "hideNodes": ["Building_", "Arcade_"]
  }
}
```

- `shape`: `wide` (16:10, 6 columns) or `tall` (4:5, 4 columns).
- `viewer`: optional. `hideNodes` hides nodes whose names start with any listed prefix; `heroDirection` sets the default camera direction; `bloom: 0` uses direct renderer tone mapping.
- `viewer.rig`: optional studio layer that recreates a Blender render rig without baking lights or the backdrop into the GLB. When present, a **Studio** switch appears in the top bar (`L`) and toggles the whole layer against the neutral Model Room stage; `defaultOn` (default `true`) chooses the initial state.
  - Grade: `toneMapping` (`"linear"` matches Cycles Standard/direct clip, `"neutral"` default, `"aces"`, `"agx"`), `exposure`, `saturation` (`-1`..`1`), `bloom`, `bloomThreshold` and `environmentIntensity` override the top-level viewer values while the rig is active.
  - Fill: `ambient: { color, intensity }`.
  - Backdrop: screen-space gradient drawn inside WebGL; `stops` (`[{ at: 0..1, color: "#rrggbb" }]`, bottom to top, 2–12 entries), optional `glow` (`color`, `opacity`, `center: [x, y]` from bottom-left, `radius`) and `vignette`.
  - Lights: up to 16 entries — `directional` (`direction` travel vector, optional `castShadow`), `point` (`position`, optional `distance`, `decay`) or `spot` (`position`, `direction`, half-angle `angle` in degrees, optional `penumbra`, `distance`, `decay`, `castShadow`). Positions and directions are Three.js world space, i.e. glTF Y-up `(x, y, z) = (bx, bz, -by)` from Blender. Intensities use Three.js scene units: a Blender sun's W/m² maps directly, a point light's watts map to `W / (4π)`, and an area light is approximated by a soft spot at `W / π`; multiply by `2 ** scene_view_exposure` to fold in a Cycles view exposure.
- `glb_base` extras exported by Blender are read automatically as linear base colours, so tinted cloth is not washed out by glTF's omitted `baseColorFactor`.

## Layout

```text
apps/viewer/
├── gallery.json                 # ordered index of published project slugs
├── vercel.json                  # production-only static deploy config
├── scripts/sync-models.mjs      # workspace scanner → catalog + hashed public assets
├── scripts/render-og.mjs        # 1200×630 share cards
├── scripts/fonts/               # bundled OFL font subsets for share cards
├── public/favicon.svg
├── src/
│   ├── components/
│   │   ├── ModelViewer.tsx      # lazy client-only Three.js viewer
│   │   ├── ViewerStage.tsx      # SSR shell → lazy viewer boundary
│   │   ├── ViewerPlacard.tsx
│   │   ├── ViewerLoading.tsx
│   │   ├── NotFoundPage.tsx
│   │   └── ...
│   ├── generated/catalog.ts     # generated by sync, gitignored
│   ├── lib/{catalog.ts, format.ts, rig.ts}
│   ├── routes/{__root.tsx, index.tsx, models.$slug.tsx}
│   ├── router.tsx
│   └── styles.css
└── vite.config.ts
```

## Viewer behaviour

- Orbit, zoom and pan with mouse or touch. Models without a rig sit on the neutral studio environment; a model with `viewer.rig` renders its lights, backdrop and grade as separate layers and the **Studio** pill (`L`) switches them off to show the neutral stage.
- glTF animation clips play on loop as soon as a model loads; `prefers-reduced-motion` holds the opening pose.
- The stage gradient is drawn inside WebGL so the canvas is fully opaque. A transparent canvas clips mipmap bloom's outer falloff on macOS Chromium when the display profile isn't sRGB, which looks like a hard glow outline; `ViewerLoading` keeps the CSS `.viewer-stage-bg` fallback. Rig backdrops use the same full-screen shader layer with their own gradient stops and glow.
- Camera presets: Hero (`1`), Front (`2`), Side (`3`), Top (`4`). `R` resets, `F` toggles fullscreen, `L` toggles the studio rig when the model has one. Auto-rotate is off by default and disabled under `prefers-reduced-motion`.
- Loading progress comes from `useProgress` and exposes a labelled progress bar plus a stable live status. Frames are fitted from the visible meshes' corners so elongated models fill the stage; later browser-bar or pane resizes keep the user's orbit and target.
- Model geometry, materials and textures are disposed when leaving a model page. WebGL or asset failures hide the loader and render a download fallback with a link back to the gallery.
- Safe-area insets are respected on all four sides for notched phones and landscape use. The footer, viewer controls and error copy stay data-driven or current.
