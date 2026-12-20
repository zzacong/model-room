"""Stage 2: import the Poly Haven glTF models once into a hidden prototype library."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from common import ASSETS, BLEND_PATH, ensure_collection, move_to_collection  # noqa: E402

MODELS = [
    "island_tree_01", "island_tree_02", "tree_small_02", "anthurium_botany_01",
    "calathea_orbifolia_01", "fern_02", "grass_bermuda_01", "shrub_02", "shrub_04", "coastal_cliff_02",
    "coast_rocks_03", "sand_rocks_small_01", "lambis_shell",
]


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def main():
    scene = bpy.context.scene
    lib = ensure_collection("10_PolyHaven_Library")
    # wipe any previous attempt
    for obj in list(lib.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    report = {}
    for asset_id in MODELS:
        t0 = time.time()
        path = ASSETS / "models" / asset_id / f"{asset_id}_2k.gltf"
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        new_objs = [o for o in bpy.data.objects if o not in before]
        entries = []
        for o in new_objs:
            move_to_collection(o, lib)
            if o.type == "MESH":
                mn, mx = world_bbox(o)
                verts = len(o.data.vertices)
                polys = len(o.data.polygons)
                mats = [m.name for m in o.data.materials if m]
                entries.append({
                    "name": o.name, "verts": verts, "polys": polys,
                    "bbox_min": [round(v, 3) for v in mn], "bbox_max": [round(v, 3) for v in mx],
                    "dims": [round(v, 3) for v in (mx - mn)], "materials": mats,
                })
                print(f"  {o.name}: {verts}v {polys}p dims={tuple(round(v,2) for v in (mx-mn))} loc={tuple(round(v,2) for v in mn)}")
            else:
                print(f"  (non-mesh) {o.name} {o.type}")
        report[asset_id] = entries
        print(f"IMPORTED {asset_id} in {time.time()-t0:.1f}s, {len(entries)} mesh objects", flush=True)

    lib.hide_render = True
    lib.hide_viewport = True
    (ROOT / "references" / "asset_scan.json").write_text(json.dumps(report, indent=2))
    bpy.context.scene.render.resolution_percentage = 50
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("STAGE2_SAVED", BLEND_PATH)


if __name__ == "__main__":
    main()
