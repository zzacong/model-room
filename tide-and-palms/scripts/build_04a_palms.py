"""Stage 4a: procedural coconut palms (Poly Haven palm bark) for the hammock, palapa and headland."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import BLEND_PATH, ensure_collection, sand_height  # noqa: E402
import importlib
import palm  # noqa: E402
importlib.reload(palm)
from palm import make_palm  # noqa: E402

# name, x, y, height, lean (in world XY), seed, dz
PALMS = [
    ("Palm_01_HammockWest", -4.05, -10.40, 6.6, (-0.85, 0.36), 11, -0.06),
    ("Palm_02_HammockEast", 0.38, -8.70, 6.0, (0.95, 0.30), 29, -0.06),
    ("Palm_03_PalapaCrown", -10.35, 4.55, 6.8, (1.38, 0.25), 37, -0.10),
    ("Palm_04_HeadlandLeft", -11.5, 13.2, 7.0, (0.95, 0.32), 41, -0.15),
    ("Palm_05_HeadlandMid", -8.8, 15.8, 6.4, (-0.25, 0.85), 43, -0.15),
    ("Palm_06_HeadlandBack", -14.5, 19.5, 7.6, (-0.22, 0.86), 47, -0.15),
    ("Palm_07_HeadlandRight", -10.0, 18.0, 6.6, (0.48, 0.22), 53, -0.15),
    ("Palm_08_CliffFoot", -5.5, 9.4, 5.6, (0.88, 0.46), 59, -0.12),
    ("Palm_09_FarLeft", -13.6, 10.9, 6.8, (0.52, 0.22), 61, -0.12),
    ("Palm_10_HeadlandTop", -12.5, 20.4, 7.2, (-0.32, 0.72), 67, -0.15),
    ("Palm_11_HeadlandTip", -4.2, 10.3, 5.2, (0.88, 0.45), 71, -0.10),
]


def main():
    col = ensure_collection("04_Palms")
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    log = []
    for name, x, y, height, lean, seed, dz in PALMS:
        z = sand_height(x, y) + dz
        p = make_palm(name, (x, y, z), height, lean, 0.0, col, seed=seed)
        log.append({"name": name, "base": [x, y, round(z, 2)], "height": height, "lean": lean})
        print(f"PALM {name} base_z={z:.2f}")
    (ROOT / "references" / "palm_log.json").write_text(json.dumps(log, indent=2))
    bpy.context.scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE4A_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
