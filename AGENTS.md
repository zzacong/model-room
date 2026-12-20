# AGENTS.md

This workspace holds procedurally built Blender scenes and **Model Room**, the web viewer that shows them.

## Workspace map

- Every top-level folder with a `model.json` is one 3D project. Keep its layout and single canonical `model.glb` as described in [README.md](README.md).
- `apps/viewer` is Model Room. [apps/viewer/README.md](apps/viewer/README.md) covers commands, manifest fields, card shapes, viewer overrides and static rendering.
- Project scripts resolve paths relative to their own location so they run from any working directory.

## Model Room workflow

1. Edit the project source or its `model.json`, then run `pnpm sync` in `apps/viewer`. It validates every project, content-hashes the selected assets into `public/models/` and regenerates `src/generated/catalog.ts`; both are gitignored. Never hand-edit generated output.
2. Keep one canonical `model.glb` and `thumbnail.webp` per project. Leave duplicate exports and standalone viewers out of the project folders.
3. After viewer changes run `pnpm format:check`, `pnpm lint`, `pnpm typecheck` and `pnpm build`.
4. Restart the preview server after every rebuild: `pnpm exec vite preview --host 127.0.0.1 --port 4173`. A running preview can keep serving an old `index.html` that points at deleted chunks, so verify the gallery and affected model pages from a fresh server.
5. Use Ardia (`ardia browse ...`) for browser verification and screenshots; keep Playwright out of the repo.
6. When models are added or removed, update the root README project table and any gallery copy that mentions the collection.

## Blender MCP

The `blender` MCP server drives a live GUI Blender through its add-on on `127.0.0.1:9876`. Past runs wedged for several minutes to over an hour when calls were bundled, scripts ran long, or the add-on was unloaded. Use this loop:

1. **One call at a time.** Each step makes exactly one `tools.blender.*` call and awaits it directly. Keep Blender calls out of `Promise.all` / `Promise.allSettled` and out of batches with shell or file calls. Bundled `get_addon_status` + `get_scene_info` calls wedged both reference runs.
2. **Skip preflight checks.** Go straight to the operation you need. Call `get_addon_status` or `get_scene_info` only when diagnosing a specific problem.
3. **Keep each call short.** `execute_blender_code` should do a few seconds of work and finish well under a minute. Save the `.blend` at the end of each phase with `bpy.ops.wm.save_as_mainfile(...)` so a dropped response loses at most one phase. Run long jobs — full Cycles renders, GLB exports, bakes, bulk imports and full scene rebuilds — from the shell with headless Blender:
   `/Applications/Blender.app/Contents/MacOS/Blender -b scene.blend --python scripts/<script>.py`
   Use MCP for interactive edits, small inspections, `look` snapshots and low-sample preview renders.
4. **Keep the add-on loaded.** Inside the live MCP session, never call `bpy.ops.wm.read_factory_settings(...)` or `bpy.ops.wm.read_homefile(...)`: resetting the file unloads the MCP add-on and kills its listener mid-script. Clear the scene by deleting objects, collections and orphaned datablocks manually; `clear_scene()` in `illuminated-santa-mcp/scripts/santa_lib.py` is the pattern.
5. **Answer a dropped call before retrying.** A Blender MCP call that errors or loses its response may already have succeeded — a save or render can land before the transport drops. Check the file on disk (mtime, size, or a short read-only headless open) before re-running anything expensive or destructive.
6. **Stalled-call recovery.** On "Not connected to Blender", check `lsof -nP -iTCP:9876 -sTCP:LISTEN`. If nothing is listening, restart the GUI session from the last saved file with `open -na /Applications/Blender.app --args <saved.blend>`, then confirm with one tiny call. If a call hangs without returning, do not sit on it: recover the session or continue the work from the shell with headless Blender. Retry a dropped-connection call once or twice before changing approach.

## Git

- Use Conventional Commits and keep commits focused. Never push unless explicitly asked.
- Installed and generated files stay ignored: `apps/viewer/node_modules`, `dist`, `public/models` and `src/generated`. Commit source, manifests, scripts, renders and project docs.
