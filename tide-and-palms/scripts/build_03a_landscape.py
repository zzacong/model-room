"""Stage 3a: Poly Haven cliff, coastal rocks and island trees on the headland."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import BLEND_PATH, ensure_collection, sand_height  # noqa: E402
from instancing import instance, proto_map  # noqa: E402


def clear_collection(col):
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def main():
    scene = bpy.context.scene
    protos = proto_map()
    landscape = ensure_collection("03_Landscape_PolyHaven")
    col_rocks = ensure_collection("03a_Headland_Rocks", landscape)
    col_trees = ensure_collection("03b_Island_Trees", landscape)
    for c in (col_rocks, col_trees):
        clear_collection(c)

    # --- the rocky headland wall behind the beach ---
    instance("coastal_cliff_02_LOD0", (-8.9, 13.9, 0.35), rot_z=math.radians(127.0),
             scale_xyz=(0.48, 0.75, 0.62), col=col_rocks, name="PH_CoastalCliff_Headland", proto=protos)

    # --- rock shelves and outcrops where the headland meets the water ---
    rock_specs = [
        # proto, x, y, z, rot, scale, name
        ("coast_rocks_03", -4.8, 8.3, 0.22, 24, (0.31, 0.31, 0.56), "PH_CoastRocks_HeadlandFoot"),
        ("coast_rocks_03", -1.0, 15.2, 0.14, -28, (0.20, 0.24, 0.40), "PH_CoastRocks_SeaStack_A"),
        ("coast_rocks_03", 6.2, 24.5, 0.06, 65, (0.13, 0.16, 0.36), "PH_CoastRocks_SeaStack_B"),
        ("coast_rocks_03", -8.8, 5.6, 0.20, -55, (0.15, 0.18, 0.38), "PH_CoastRocks_BeachBoulder"),
    ]
    for proto, x, y, z, rot, sc, name in rock_specs:
        instance(proto, (x, y, z), rot_z=math.radians(rot), scale_xyz=sc, col=col_rocks, name=name, proto=protos)
    sx, sy = -3.3, 5.2
    instance("sand_rocks_small_01_LOD0", (sx, sy, sand_height(sx, sy) + 0.03), rot_z=math.radians(38),
             scale=0.8, col=col_rocks, name="PH_SandRocks_CliffPath", proto=protos)

    # --- lush coastal trees crowning the headland ---
    tree_specs = [
        ("island_tree_01_LOD0", -10.2, 14.6, -0.20, 28, 1.20, "PH_IslandTree_01_Hero"),
        ("island_tree_01_LOD0", -15.0, 20.5, -0.25, -62, 1.05, "PH_IslandTree_01_Back"),
        ("island_tree_02_LOD0", -8.1, 11.3, -0.14, 132, 1.08, "PH_IslandTree_02_Front"),
        ("island_tree_02_LOD0", -5.2, 8.6, -0.10, 36, 0.82, "PH_IslandTree_02_ShoreEdge"),
        ("island_tree_02_LOD0", -12.5, 18.2, -0.15, -42, 0.95, "PH_IslandTree_02_Back"),
        ("tree_small_02_LOD0", -11.2, 19.0, -0.12, 80, 1.02, "PH_TreeSmall_02_Crest"),
        ("tree_small_02_LOD0", -6.9, 11.8, -0.10, 192, 0.88, "PH_TreeSmall_02_Edge"),
    ]
    for proto, x, y, dz, rot, sc, name in tree_specs:
        z = sand_height(x, y) + dz
        instance(proto, (x, y, z), rot_z=math.radians(rot), scale=sc, col=col_trees, name=name, proto=protos)
        print(f"TREE {name} at z={z:.2f}")

    bpy.context.scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE3A_SAVED objects=", len(bpy.data.objects))


if __name__ == "__main__":
    main()
