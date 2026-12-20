"""Render preview views from the saved scene.

Usage: Blender --background scene.blend --python scripts/render_views.py -- Cam_Photo,Cam_TopDown 1.0 96
Args after --: comma-separated camera names, resolution scale, samples
"""
import bpy
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
views = argv[0].split(",") if argv else ["Cam_Photo"]
scale = float(argv[1]) if len(argv) > 1 else 1.0
samples = int(argv[2]) if len(argv) > 2 else 64

scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
cy.device = "CPU"
cy.samples = samples
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as e:
    print("denoiser:", e)
cy.max_bounces = 8
cy.diffuse_bounces = 3
cy.glossy_bounces = 4
cy.transmission_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False

scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
EXPOSURES = {"Cam_TopDown": -1.25, "Cam_ThreeQuarter": -1.58}
scene.view_settings.exposure = -1.70
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True

OUTPUT_NAMES = {
    "Cam_ThreeQuarter": "hero",
    "Cam_Photo": "photo",
    "Cam_Closeup": "closeup",
    "Cam_Chips": "chips",
    "Cam_TopDown": "top-down",
}
os.makedirs(f"{ROOT}/renders", exist_ok=True)
for v in views:
    cam = bpy.data.objects.get(v)
    if cam is None:
        print("missing camera", v)
        continue
    scene.camera = cam
    scene.view_settings.exposure = EXPOSURES.get(v, -1.70)
    rx, ry = int(cam["res_x"]), int(cam["res_y"])
    scene.render.resolution_x = int(round(rx * scale))
    scene.render.resolution_y = int(round(ry * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = f"{ROOT}/renders/{OUTPUT_NAMES.get(v, v)}{suffix}.png"
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {v} -> {scene.render.filepath} in {time.time()-t0:.1f}s")
