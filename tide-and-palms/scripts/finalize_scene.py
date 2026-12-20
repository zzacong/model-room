"""Finalize: unsupported prototypes, orphan purge, relative asset paths, final render settings and save."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
BLEND_PATH = ROOT / "scene.blend"
FINAL_PNG = ROOT / "renders" / "hero.png"


def main():
    scene = bpy.context.scene
    (ROOT / "renders").mkdir(exist_ok=True)

    # drop any prototype that is not part of the final asset manifest
    lib = bpy.data.collections.get("10_PolyHaven_Library")
    if lib:
        for obj in list(lib.objects):
            if obj.name.startswith("coast_rocks_02"):
                bpy.data.objects.remove(obj, do_unlink=True)
        lib.hide_render = True
        lib.hide_viewport = True

    # ---------- final render / colour settings ----------
    scene.name = "TideAndPalms"
    scene.frame_set(1)
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 25
    scene.cycles.samples = 256
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.008
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 12
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 6
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 32
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == "METAL"
        scene.cycles.device = "GPU"
    except Exception:
        scene.cycles.device = "CPU"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.24
    scene.view_settings.gamma = 1.0
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.filepath = "//renders/hero.png"
    scene["title"] = "Tide & Palms"
    scene["description"] = ("A hidden tropical beach bar at Qwantani: thatched palapa, striped hammock between two "
                            "coconut palms, Poly Haven island trees and tropical groundcover on the headland, and "
                            "still turquoise lagoon under a Poly Haven HDRI.")
    scene["asset_source"] = "Poly Haven (polyhaven.com) - CC0; custom procedural props and layout built in Blender 5.3"
    scene["camera_note"] = "Camera_BeachHero, 31 mm, AgX Medium High Contrast, 1920x1080"

    # save once so relative paths can be computed against the final blend location
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    # recursive orphan purge (old build passes leave unused meshes/materials behind in the live session)
    try:
        for _ in range(5):
            removed = bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
            if not removed:
                break
    except Exception as exc:  # noqa: BLE001
        print("orphans_purge fallback:", exc)
        for store in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.images,
                      bpy.data.node_groups, bpy.data.lights, bpy.data.cameras, bpy.data.fonts):
            for block in list(store):
                if block.users == 0:
                    try:
                        store.remove(block)
                    except Exception:
                        pass

    # make every external image path relative to the .blend so the folder is self-contained
    for im in bpy.data.images:
        if im.source == "FILE" and im.filepath and not im.packed_file:
            abs_path = bpy.path.abspath(im.filepath)
            if os.path.exists(abs_path):
                im.filepath = bpy.path.relpath(abs_path)

    # record a compact scene summary next to the blend
    counts = {
        "objects": len(bpy.data.objects),
        "meshes": len(bpy.data.meshes),
        "materials": len(bpy.data.materials),
        "images": len(bpy.data.images),
        "collections": len(bpy.data.collections),
    }
    missing = [im.name for im in bpy.data.images if im.source == "FILE" and not im.packed_file
               and im.filepath and not os.path.exists(bpy.path.abspath(im.filepath))]
    print("FINAL_COUNTS", counts, "missing_images", missing)
    print("FINAL_RENDER", scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
          scene.render.resolution_percentage, "samples", scene.cycles.samples, "look", scene.view_settings.look)
    print("FINAL_CAMERA", scene.camera.name, "lens", scene.camera.data.lens, "world", scene.world.name)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print("FINAL_SAVED", BLEND_PATH)


if __name__ == "__main__":
    main()
