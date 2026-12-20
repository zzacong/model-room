"""Read-only audit of Bath Time: scale, waterline, topology and water shader.

Run: Blender -b scene.blend --python scripts/check_scene.py
"""
import os
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
coll = bpy.data.collections.get("DuckSetup")
if coll is None:
    raise SystemExit("DuckSetup collection is missing")

failures = []


def check(label, condition, detail):
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if not condition:
        failures.append(label)


def evaluated_mesh(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    return ev, mesh


def bounds_of(objects):
    mins = Vector((float("inf"),) * 3)
    maxs = Vector((float("-inf"),) * 3)
    triangles = 0
    for obj in objects:
        ev, mesh = evaluated_mesh(obj)
        mesh.calc_loop_triangles()
        triangles += len(mesh.loop_triangles)
        for vert in mesh.vertices:
            p = ev.matrix_world @ vert.co
            mins = Vector(map(min, mins, p))
            maxs = Vector(map(max, maxs, p))
        ev.to_mesh_clear()
    return mins, maxs, triangles


def is_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    closed = all(len(edge.link_faces) == 2 for edge in bm.edges)
    bm.free()
    return closed


duck_parts = [o for o in coll.all_objects if o.type == "MESH" and o.name.startswith("Duck_")]
water = bpy.data.objects.get("Water_Surface")
basin = bpy.data.objects.get("Pool_Basin")
check("collections", water is not None and basin is not None and len(duck_parts) == 7,
      f"{len(duck_parts)} duck meshes, water={'yes' if water else 'no'}, basin={'yes' if basin else 'no'}")

boolean_mods = [m.name for o in bpy.data.objects for m in o.modifiers if m.type == "BOOLEAN"]
check("no booleans", not boolean_mods, f"boolean modifiers: {boolean_mods or 'none'}")

subsurf = [o.name for o in duck_parts if any(m.type == "SUBSURF" for m in o.modifiers)]
check("subdivided base meshes", len(subsurf) == 5,
      f"live Subdivision Surface on {', '.join(sorted(subsurf))}")

mins, maxs, duck_tris = bounds_of(duck_parts)
length = maxs.y - mins.y
width = maxs.x - mins.x
height = maxs.z - mins.z
submerged = -mins.z / height
check("duck length", abs(length - 0.100) < 0.001, f"{length * 100:.2f} cm")
check("duck width", 0.045 < width < 0.065, f"{width * 100:.2f} cm")
check("duck height", 0.060 < height < 0.080, f"{height * 100:.2f} cm")
check("waterline", abs(submerged - 0.30) < 0.01,
      f"{submerged * 100:.1f}% below z=0 (bottom {mins.z * 100:.2f} cm, top {maxs.z * 100:.2f} cm)")
print(f"     duck triangles (evaluated): {duck_tris}")

water_ev, water_mesh = evaluated_mesh(water)
water_z = [v.co.z for v in water_mesh.vertices]
water_z_min, water_z_max = min(water_z), max(water_z)
top_z = [z for z in water_z if z > -0.010]
water_mesh.calc_loop_triangles()
water_tris = len(water_mesh.loop_triangles)
water_ev.to_mesh_clear()
basin_ev, basin_mesh = evaluated_mesh(basin)
basin_floor = max(v.co.z for v in basin_mesh.vertices if v.co.length < 0.06)
basin_mesh.calc_loop_triangles()
basin_tris = len(basin_mesh.loop_triangles)
basin_ev.to_mesh_clear()

check("water surface at z=0", max(top_z) < 0.0015 and min(top_z) > -0.0015,
      f"surface z range {min(top_z) * 100:.3f}..{max(top_z) * 100:.3f} cm")
check("shallow water", 0.025 < -water_z_min < 0.040, f"depth {-water_z_min * 100:.2f} cm")
check("duck clears basin floor", mins.z > basin_floor + 0.005,
      f"duck bottom {mins.z * 100:.2f} cm, basin floor {basin_floor * 100:.2f} cm")
check("water and basin are closed solids", is_closed(water) and is_closed(basin),
      f"water closed={is_closed(water)}, basin closed={is_closed(basin)}")
print(f"     water triangles: {water_tris}, basin triangles: {basin_tris}")

mat = water.data.materials[0]
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
transmission = bsdf.inputs["Transmission Weight"].default_value
ior = bsdf.inputs["IOR"].default_value
roughness = bsdf.inputs["Roughness"].default_value
volume_nodes = [n for n in mat.node_tree.nodes if n.type == "VOLUME_ABSORPTION"]
output = next(n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
volume_linked = bool(output.inputs["Volume"].links)
check("refractive water shader", transmission > 0.999 and abs(ior - 1.333) < 0.002 and roughness <= 0.03,
      f"transmission={transmission:.2f}, IOR={ior:.3f}, roughness={roughness:.3f}")
check("volume absorption", bool(volume_nodes) and volume_linked,
      f"{len(volume_nodes)} Volume Absorption node linked to output")

_, _, total_tris = bounds_of([o for o in coll.all_objects if o.type == "MESH"])
print(f"     total triangles: {total_tris}")
print("CHECK", "FAILED: " + ", ".join(failures) if failures else "PASSED")
sys.exit(1 if failures else 0)
