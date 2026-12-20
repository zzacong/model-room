"""Rebuild 'Tide & Palms' from scratch in a fresh Blender process.

Usage:
    blender --background --python scripts/rebuild_scene.py -- [--render]

Run scripts/fetch_assets.py first so assets/ is populated. The optional --render
flag renders the final 1920x1080 PNG after saving the .blend.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import bpy

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import common  # noqa: E402
importlib.reload(common)

ORDER = [
    "build_01_environment.py",
    "build_02_import_library.py",
    "build_03a_landscape.py",
    "build_03b_vegetation.py",
    "build_04a_palms.py",
    "build_04b_palapa.py",
    "build_04c_hammock_surf.py",
    "build_05_details.py",
    "finalize_scene.py",
]


def run(path: Path):
    ns = {"__file__": str(path), "__name__": "__main__"}
    exec(compile(path.read_text(), str(path), "exec"), ns)


def main():
    for name in ORDER:
        print(f"=== {name} ===", flush=True)
        run(SCRIPTS / name)
    if "--render" in sys.argv:
        scene = bpy.context.scene
        bpy.ops.render.render(write_still=True)
        print("RENDERED", bpy.path.abspath(scene.render.filepath), flush=True)


if __name__ == "__main__":
    main()
