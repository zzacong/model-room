# AGENTS.md

This workspace holds procedurally built Blender scenes and **Model Room**, the web viewer that shows them.

## Workspace map

- Every top-level folder with a `model.json` is one 3D project. Keep its layout and single canonical `model.glb` as described in [README.md](README.md).
- `apps/viewer` is Model Room. [apps/viewer/README.md](apps/viewer/README.md) covers commands, manifest fields, card shapes, viewer overrides and static rendering.
- Project scripts resolve paths relative to their own location so they run from any working directory.

## Model Room workflow

1. Edit the project source, its `model.json` or `apps/viewer/gallery.json`, then run `pnpm sync` in `apps/viewer`. It validates every project, content-hashes the selected assets into `public/models/` and regenerates `src/generated/catalog.ts`; both are gitignored. Never hand-edit generated output.
2. Keep one canonical `model.glb` and `thumbnail.webp` per project. Leave duplicate exports and standalone viewers out of the project folders.
3. After viewer, catalog or manifest changes, run `pnpm format:check`, `pnpm lint`, `pnpm typecheck` and `pnpm build` in `apps/viewer`.
4. Restart the preview server after every rebuild: `pnpm exec vite preview --host 127.0.0.1 --port 4173`. A running preview can keep serving an old `index.html` that points at deleted chunks, so verify the gallery and affected model pages from a fresh server.
5. Use Ardia (`ardia browse ...`) for browser verification and screenshots; keep Playwright out of the repo.
6. When models are added or removed, update the root README project table and any gallery copy that mentions the collection.
7. Re-curate the gallery order whenever the model set changes — never just append new models to the end. `apps/viewer/gallery.json` is the single source of truth for display order and must list every project with a `model.json` exactly once: put the nicest-looking scene first and keep `malaysian-mahjong` and `illuminated-santa` in the last two slots, in that order. Lay out cards so rows pack cleanly (wide spans 6 columns, tall spans 4), then run `pnpm sync`.

## Blender builds

Scene building, baking, rendering and export run in headless background Blender from the shell. Use the installed app at `/Applications/Blender.app/Contents/MacOS/Blender`, for example:

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scripts/build.py
/Applications/Blender.app/Contents/MacOS/Blender -b scene.blend --python scripts/render_views.py
```

Cycles render defaults, stills and texture bakes use the Metal GPU: every script that configures, renders or bakes Cycles (`build_*.py`, `render_views.py`, `bake_*.py`) calls a local `use_cycles_gpu()` helper that enables GPU rendering, denoising and the compositor, with an automatic CPU fallback. Background Blender does not persist GPU preferences, so each script must keep this setup. On the current 24 GB Apple Silicon machine, run at most 3 model builds concurrently (4 max) when GPU rendering — unified memory is the limit, while geometry, simulation, export and audits still run on CPU.

Keep each project's scripts procedural and self-contained, resolve paths relative to the script rather than the caller, and commit them alongside `scene.blend` and the generated outputs.
