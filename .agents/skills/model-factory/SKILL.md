---
name: model-factory
description: Trigger this if the user says 'model factory'.
---

# Model factory

One model, one builder subagent, one commit. The coordinator plans card shapes, integrates finished folders, verifies, and commits — it doesn't build models itself.

## Delegate

- One background subagent per model, **at most two running**: three concurrent builders have exhausted the host's RAM.
- Make each brief self-contained: the task verbatim, the folder slug, the shape and hero size (wide 1600×1000, tall 1200×1500), stay-inside-the-folder rules (no git, pnpm, preview server or Ardia), and the deliverables — `scene.blend`, `scripts/` with a read-only `check_scene.py` that measures every requested figure with PASS/FAIL, `renders/hero.png` + stills, `thumbnail.webp`, `assets/` report, `model.json` (description 200–320 chars), `model.glb`, README with a Report table.
- Let the child own the approach. Add guidance only to pin down ambiguous definitions, hard targets, and what a target actually counts.
- Every reported figure must come from the saved scene, rendered files or GLB — not from build constants.

## Integrate each finished model

1. Re-run `check_scene.py` yourself (0 failures) and look at `renders/hero.png`. If the card reads weak, send the reframe back to the same child.
2. Re-curate `apps/viewer/gallery.json` and update root `README.md` (count line + table row).
3. In `apps/viewer`: `pnpm sync`, `format:check`, `lint`, `typecheck`, `build`.
4. Restart `vite preview` on `127.0.0.1:4173`. Verify with Ardia: card thumbnail loaded and in the right row, `/models/<slug>` reaches `main.viewer-page[aria-busy="false"]`, placard clear of the subject, animated screenshots differ.
5. Add a short "Model Room verified…" note to the project README, then commit `<slug>/` + `apps/viewer/gallery.json` + root `README.md` together and confirm projects = gallery entries = README rows in that tree.

## Watch out for

- **Grid parity**: 12 columns, wide = 6, tall = 4; rows are wide+wide or tall+tall+tall. `malaysian-mahjong` and `illuminated-santa` stay last; new showpieces go high, pairs by theme or contrast.
- **Placards**: descriptions over ~400 chars cover the model; trim to 200–320.
- **GLB is not the .blend**: glTF drops procedural nodes, Geometry Nodes, Booleans, collection instances, hair, lights, worlds and Bezier keys. Keep the real setup in `scene.blend`; export baked, realised, sampled or decimated stand-ins (single-digit MB, Y-up) and state the compromise honestly. Emissive layers need ≥ 2–3 mm separation; animated clips must loop.
- **`pnpm sync` scans every folder with `model.json`**, so an in-flight builder folder breaks it. Wait for that child, or list it temporarily in the working-tree gallery and commit the clean gallery via `git hash-object` + `git update-index --cacheinfo`.
- **Ardia**: lazy cards only load after scrolling; don't call `setViewportSize`; use `--session … --close -f script.js`.
- Never commit caches, `*.blend1` or scratch; restart the preview after every build; never push.
