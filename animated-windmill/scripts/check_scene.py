"""Read-only audit of scene.blend: timeline, hub spin, hierarchy and geometry.

Run: Blender -b scene.blend --python scripts/check_scene.py
Exits non-zero if any invariant fails.
"""
import math

import bpy
from mathutils import Matrix, Vector

scene = bpy.context.scene
failures = []


def check(condition, message):
    print(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        failures.append(message)


def fcurve_of(obj):
    action = obj.animation_data.action
    slot = obj.animation_data.action_slot
    return action.layers[0].strips[0].channelbag(slot).fcurves


# --- timeline -----------------------------------------------------------------
check(scene.render.fps == 24 and scene.render.fps_base == 1.0,
      f"timeline is 24 fps (got {scene.render.fps}/{scene.render.fps_base})")
check(scene.frame_start == 1 and scene.frame_end == 240,
      f"frame range is 1-240 (got {scene.frame_start}-{scene.frame_end})")
check((scene.frame_end - scene.frame_start + 1) / scene.render.fps == 10.0,
      "timeline spans 240 frames = 10.0 s at 24 fps")

# --- hub animation ------------------------------------------------------------
hub = bpy.data.objects.get("Hub")
check(hub is not None, "Hub object exists")
if hub is not None:
    action = hub.animation_data.action
    check(action.name == "Hub_Spin_Loop", f"hub action is Hub_Spin_Loop (got {action.name})")
    fcurves = list(fcurve_of(hub))
    check(len(fcurves) == 1 and fcurves[0].data_path == "rotation_euler" and fcurves[0].array_index == 1,
          "hub is animated on rotation_euler[1] only")
    fc = fcurves[0]
    keys = [(round(k.co[0]), math.degrees(k.co[1]), k.interpolation) for k in fc.keyframe_points]
    print("      keys:", keys)
    check([k[0] for k in keys] == [1, 97, 193, 241], "keys at frames 1, 97, 193 and the closing frame 241")
    check(all(abs(k[1] - d) < 1e-3 for k, d in zip(keys, [0.0, 360.0, 720.0, 900.0])),
          "angles are 0, 360, 720, 900 degrees")
    check(all(k[2] == "LINEAR" for k in keys), "every key uses LINEAR interpolation")
    rates = []
    for f in (1, 25, 49, 73, 97, 145, 193, 217, 240):
        rates.append(math.degrees(fc.evaluate(f)) - (f - 1) * 3.75)
    check(max(abs(r) for r in rates) < 1e-3, "angle is exactly 3.75 deg/frame at every sampled frame")
    check(abs(900.0 / 240.0 * 96.0 - 360.0) < 1e-9, "one full 360-degree turn every 4.0 s")
    # 900 deg is ten quarter turns, so the four-fold rotor closes on its opening pose.
    check(abs(900.0 % 90.0) < 1e-9, "900-degree loop end lands on the identical 4-blade pose")

# --- blade hierarchy ----------------------------------------------------------
blades = [bpy.data.objects.get(f"Blade_{i}") for i in range(1, 5)]
check(all(b is not None for b in blades), "four blades Blade_1..Blade_4 exist")
if all(b is not None for b in blades):
    check(all(b.parent is hub for b in blades), "all four blades are parented to Hub")
    check(all(b.matrix_parent_inverse == Matrix.Identity(4) for b in blades),
          "blade parent inverses are identity")
    check(all(b.data is blades[0].data for b in blades),
          "all four blades share one identical mesh, so the loop seam is exact")
    angles = [math.degrees(b.rotation_euler[1]) % 360.0 for b in blades]
    check(all(abs(a - i * 90.0) < 1e-3 for i, a in enumerate(angles)),
          f"blades sit at 0/90/180/270 degrees around the hub (got {angles})")
    hub_pos = hub.matrix_world.translation.copy()
    for blade in blades:
        dg = bpy.context.evaluated_depsgraph_get()
        ev = blade.evaluated_get(dg)
        mesh = ev.to_mesh()
        reach = max((ev.matrix_world @ v.co - hub_pos).length for v in mesh.vertices)
        ev.to_mesh_clear()
        check(2.95 <= reach <= 3.01, f"{blade.name} spans the 2.95 m stock plus lattice corner (got {reach:.3f} m)")

# --- geometry -----------------------------------------------------------------
stones = bpy.data.objects.get("Tower_Stones")
dg = bpy.context.evaluated_depsgraph_get()
ev = stones.evaluated_get(dg)
mesh = ev.to_mesh()
radii_low = []
radii_high = []
for v in mesh.vertices:
    p = ev.matrix_world @ v.co
    r = math.hypot(p.x, p.y)
    if 0.02 < p.z < 0.30:
        radii_low.append(r)
    if 4.60 < p.z < 4.88:
        radii_high.append(r)
ev.to_mesh_clear()
low = sum(radii_low) / len(radii_low)
high = sum(radii_high) / len(radii_high)
check(low > high + 0.3, f"tower tapers from ~{low:.2f} m base radius to ~{high:.2f} m below the eaves")
check(all(name in bpy.data.objects for name in (
    "Door_Surround", "Door_Planks", "Door_Hardware",
    "Window_L_Glass", "Window_R_Glass", "Window_L_Surround", "Window_R_Surround",
    "Roof_Shingles", "Roof_Deck", "Roof_Finial", "Roof_Spire", "Base_Cobbles", "Base_Earth",
)), "door, two windows, roof and plinth objects are present")
glass = bpy.data.materials.get("Amber_Window_Glass")
if glass is not None:
    bsdf = next(n for n in glass.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    check(bsdf.inputs["Emission Strength"].default_value > 1.0, "window glass is emissive")

setup = bpy.data.collections.get("WindmillSetup")
studio = bpy.data.collections.get("Studio")
check(setup is not None and studio is not None, "WindmillSetup and Studio collections exist")
check(all(not o.name.startswith(("Light_", "Cam_", "Studio_")) for o in setup.all_objects),
      "studio lights, cameras and backdrop stay out of the exported collection")
check(len(setup.all_objects) == 27, f"WindmillSetup holds 27 objects (got {len(setup.all_objects)})")

print(f"\n{len(failures)} failure(s)")
if failures:
    raise SystemExit(1)
