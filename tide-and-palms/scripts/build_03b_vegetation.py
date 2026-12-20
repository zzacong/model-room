"""Stage 3b: lush Poly Haven tropical groundcover and dune grass on the headland and beach."""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import common  # noqa: E402
from common import BLEND_PATH, ensure_collection, sand_height  # noqa: E402
from instancing import instance, proto_map  # noqa: E402

FERNS = ["fern_02_a", "fern_02_b", "fern_02_c", "fern_02_d"]
CALATHEA = ["calathea_orbifolia_01_a", "calathea_orbifolia_01_b", "calathea_orbifolia_01_c",
            "calathea_orbifolia_01_d", "calathea_orbifolia_01_e"]
ANTHURIUM = ["anthurium_botany_01_a", "anthurium_botany_01_b", "anthurium_botany_01_c",
             "anthurium_botany_04_d", "anthurium_botany_05_e", "anthurium_botany_06_f"]
SHRUB02 = ["shrub_02_a", "shrub_02_b", "shrub_02_c", "shrub_02_d"]
GRASS = ["grass_bermuda_01_medium_a", "grass_bermuda_01_medium_b", "grass_bermuda_01_medium_c",
         "grass_bermuda_01_medium_d", "grass_bermuda_01_medium_e", "grass_bermuda_01_medium_f",
         "grass_bermuda_01_seedling_a", "grass_bermuda_01_seedling_b", "grass_bermuda_01_seedling_c",
         "grass_bermuda_01_seedling_d"]

# cleared areas: palapa deck, hero palm+hammock zone, surfboards / loungers, and the open foreground
AVOID = [
    (-6.2, 2.4, 5.0),    # palapa deck and roof
    (-4.05, -10.4, 0.9), # hero palm left
    (0.38, -8.7, 0.9),   # hero palm right
    (-6.1, -7.3, 2.4),   # surfboards
    (-10.35, 4.55, 1.4), # palm behind palapa
    (-5.5, 9.4, 0.8),    # headland tip palms
    (-4.2, 10.3, 0.8),
]
HEADLAND_REGION = (-17.0, -3.0, 4.2, 22.5)
DUNE_REGION = (-24.0, -5.0, -19.0, 9.0)


def clear_collection(col):
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def is_clear(x, y, pad=0.0):
    for ax, ay, ar in AVOID:
        if (x - ax) ** 2 + (y - ay) ** 2 < (ar + pad) ** 2:
            return False
    return True


def scatter(protos, col, rng, count, protos_choices, scale_range, region, e_range, avoid_pad=0.0,
            z_sink=0.03, tilts=0.06, title="plant"):
    xmin, xmax, ymin, ymax = region
    placed = []
    attempts = 0
    while len(placed) < count and attempts < count * 40:
        attempts += 1
        x = rng.uniform(xmin, xmax)
        y = rng.uniform(ymin, ymax)
        e = common.shore_x(y) - x   # metres inland from the waterline
        if e < e_range[0] or e > e_range[1]:
            continue
        if not is_clear(x, y, avoid_pad):
            continue
        if title == "DuneGrass" and not (x < -8.0 or y > 4.5):
            continue
        z = sand_height(x, y) - z_sink
        name = rng.choice(protos_choices)
        s = rng.uniform(*scale_range)
        rot = rng.uniform(0, math.tau)
        tilt = (rng.uniform(-tilts, tilts), rng.uniform(-tilts, tilts))
        instance(name, (x, y, z), rot_z=rot, scale=s, col=col, name=f"PH_{title}_{len(placed):03d}",
                 tilt=tilt, proto=protos, scale_xyz=(s * rng.uniform(0.88, 1.12), s * rng.uniform(0.88, 1.12), s))
        placed.append({"proto": name, "x": round(x, 2), "y": round(y, 2), "scale": round(s, 2)})
    print(f"PLANTED {title}: {len(placed)} (attempts {attempts})")
    return placed


def main():
    scene = bpy.context.scene
    protos = proto_map()
    veg = ensure_collection("03_Vegetation_PolyHaven")
    col_jungle = ensure_collection("03c_Headland_Tropicals", veg)
    col_grass = ensure_collection("03d_Dune_Grass", veg)
    for c in (col_jungle, col_grass):
        clear_collection(c)

    rng = random.Random(20261219)
    log = {}

    # headland core: a dense layer of broad-leaf tropicals, ferns and low shrubs
    log["shrub02"] = scatter(protos, col_jungle, rng, 26, SHRUB02, (0.62, 0.98), HEADLAND_REGION, (0.30, 12.0), 0.1, 0.08, 0.05, "Shrub02")
    log["calathea"] = scatter(protos, col_jungle, rng, 66, CALATHEA, (2.0, 3.5), HEADLAND_REGION, (0.30, 12.0), 0.05, 0.05, 0.07, "Calathea")
    log["anthurium"] = scatter(protos, col_jungle, rng, 56, ANTHURIUM, (1.8, 3.2), HEADLAND_REGION, (0.30, 12.0), 0.0, 0.05, 0.07, "Anthurium")
    log["fern"] = scatter(protos, col_jungle, rng, 76, FERNS, (2.0, 3.8), HEADLAND_REGION, (0.28, 12.0), 0.0, 0.04, 0.09, "Fern")
    log["shrub04"] = scatter(protos, col_jungle, rng, 98, ["shrub_04"], (2.2, 4.2), HEADLAND_REGION, (0.28, 12.0), 0.0, 0.04, 0.08, "Shrub04")

    # dune grass tufts: along the planted side of the beach and sparsely around the headland
    log["dune_grass"] = scatter(protos, col_grass, rng, 140, GRASS, (5.0, 9.5), DUNE_REGION, (1.6, 30.0), 0.15, 0.03, 0.10, "DuneGrass")
    log["foreground_grass"] = scatter(protos, col_grass, rng, 46, GRASS, (8.5, 13.0), (-12.8, -8.6, -6.8, 0.4), (5.0, 30.0), 0.15, 0.03, 0.10, "ForegroundGrass")
    log["headland_grass"] = scatter(protos, col_grass, rng, 165, GRASS, (5.0, 9.5), HEADLAND_REGION, (0.30, 12.0), 0.0, 0.03, 0.10, "HeadlandGrass")

    counts = {}
    for k, v in log.items():
        counts[k] = len(v)
    (ROOT / "references" / "planting_log.json").write_text(json.dumps({"counts": counts, "placements": log}, indent=2))
    print("PLANT_COUNTS", counts)
    scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE3B_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
