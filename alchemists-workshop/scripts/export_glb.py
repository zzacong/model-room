"""Headless export of the AlchemistsWorkshop collection tree to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `AlchemistsWorkshop` tree is exported (root empty, Base_Plinth,
Wall_Left, Wall_Right and the 69 `Prop_*` meshes). Studio lights, cameras and
the world stay in Blender. Afterwards the written GLB is parsed back and
checked: node/mesh/triangle counts, bounds, emissive materials, extensions and
per-triangle flat shading. Results go to assets/glb_report.json.
"""
import json
import os
import struct
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer

coll = bpy.data.collections.get("AlchemistsWorkshop")
if coll is None:
    raise SystemExit("AlchemistsWorkshop collection is missing")
keep_objects = list(coll.all_objects)
mesh_objects = [o for o in keep_objects if o.type == "MESH"]
for required in ("Base_Plinth", "Wall_Left", "Wall_Right"):
    if bpy.data.objects.get(required) is None:
        raise SystemExit(f"expected mesh {required} is missing")
for obj in keep_objects:
    if obj.type not in ("MESH", "EMPTY"):
        raise SystemExit(f"unexpected non-diorama object in collection: {obj.name} ({obj.type})")

view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
blend_tris = 0
prop_rows = []
for obj in mesh_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    n = len(mesh.loop_triangles)
    blend_tris += n
    if obj.name.startswith("Prop_"):
        prop_rows.append((obj.name, n))
    evaluated.to_mesh_clear()

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Base_Plinth"]

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
)

# ---------------------------------------------------------------------------
# Read the GLB back
# ---------------------------------------------------------------------------
with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
if magic != b"glTF" or version != 2 or length != len(blob):
    raise SystemExit("not a valid glTF 2.0 binary")
chunk_len, chunk_type = struct.unpack_from("<II", blob, 12)
gltf = json.loads(blob[20:20 + chunk_len].decode("utf-8"))
bin_off = 20 + chunk_len
bin_len, bin_type = struct.unpack_from("<II", blob, bin_off)
BIN = blob[bin_off + 8:bin_off + 8 + bin_len]

COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(idx):
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride", size * n)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * n, BIN, start + i * stride)
        out.append(vals[0] if n == 1 else vals)
    return out


materials = gltf.get("materials", [])
nodes = gltf.get("nodes", [])
meshes = gltf.get("meshes", [])


def node_tri_count(node):
    mesh = meshes[node["mesh"]]
    total = 0
    for prim in mesh["primitives"]:
        if prim.get("mode", 4) != 4:
            raise SystemExit("non-triangle primitive in GLB")
        total += gltf["accessors"][prim["indices"]]["count"] // 3
    return total


from mathutils import Matrix, Quaternion


def node_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]),
                       (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sc = node.get("scale", [1.0, 1.0, 1.0])
    return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((sc[0], sc[1], sc[2], 1.0))


parent_of = {}
for i, node in enumerate(nodes):
    for c in node.get("children", []):
        parent_of[c] = i


def node_world_matrix(i):
    m = node_local_matrix(nodes[i])
    while i in parent_of:
        i = parent_of[i]
        m = node_local_matrix(nodes[i]) @ m
    return m


glb_tris = 0
flat_violations = 0
flat_triangles_checked = 0
bounds_min = [float("inf")] * 3
bounds_max = [float("-inf")] * 3
primitive_count = 0
primitive_modes = set()
attributes_used = set()
node_tris = {}
used_materials = set()
smooth_dot_min = 1.0
transformed_nodes = 0
for node_index, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    world = node_world_matrix(node_index)
    if node_local_matrix(node) != Matrix.Identity(4):
        transformed_nodes += 1
    ntris = 0
    for prim in mesh["primitives"]:
        primitive_count += 1
        primitive_modes.add(prim.get("mode", 4))
        attrs = prim["attributes"]
        attributes_used.update(attrs.keys())
        pos = read_accessor(attrs["POSITION"])
        nrm = read_accessor(attrs["NORMAL"])
        idx = read_accessor(prim["indices"])
        ntris += len(idx) // 3
        if "material" in prim:
            used_materials.add(prim["material"])
        for p in pos:
            wp = world @ Vector(p)
            for k in range(3):
                bounds_min[k] = min(bounds_min[k], wp[k])
                bounds_max[k] = max(bounds_max[k], wp[k])
        for t in range(0, len(idx), 3):
            ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
            a, b, c = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
            fn = (b - a).cross(c - a)
            if fn.length < 1e-12:
                continue
            fn.normalize()
            flat_triangles_checked += 1
            for ii in (ia, ib, ic):
                d = fn.dot(Vector(nrm[ii]))
                smooth_dot_min = min(smooth_dot_min, d)
                if d < 0.999:
                    flat_violations += 1
    glb_tris += ntris
    node_tris[node.get("name", "?")] = ntris

emissive_glb = []
for m in materials:
    ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
    if max(ef) > 0.0:
        ext = m.get("extensions", {}).get("KHR_materials_emissive_strength", {})
        emissive_glb.append({"name": m.get("name"), "emissiveFactor": [round(v, 4) for v in ef],
                             "strength": ext.get("emissiveStrength", 1.0),
                             "baseColor": [round(v, 4) for v in m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])]})
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
extensions_used = gltf.get("extensionsUsed", [])
extensions_required = gltf.get("extensionsRequired", [])
prop_glb = {k: v for k, v in node_tris.items() if k.startswith("Prop_")}
largest_prop = max(prop_glb.items(), key=lambda kv: kv[1]) if prop_glb else (None, 0)
props_total = sum(prop_glb.values())
scene_roots = [nodes[i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]]

checks = {
    "glb_magic_v2": magic == b"glTF" and version == 2 and length == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "triangles_match_blend": glb_tris == blend_tris,
    "under_40k": glb_tris < 40000,
    "every_prop_under_800": bool(prop_glb) and max(prop_glb.values()) < 800,
    "flat_shaded_all_triangles": flat_violations == 0,
    "no_textures_images": not gltf.get("textures") and not gltf.get("images"),
    "no_animations_cameras_skins_lights": not gltf.get("animations") and not gltf.get("cameras") and not gltf.get("skins") and not gltf.get("extensions", {}).get("KHR_lights_punctual"),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "no_transmission_extension": "KHR_materials_transmission" not in extensions_used,
    "single_root": scene_roots == ["AlchemistsWorkshop"],
    "root_holds_all_meshes": len([n for n in nodes if "mesh" in n]) == len(mesh_objects),
}
report = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": gltf.get("asset", {}).get("generator"),
    "gltf_version": gltf.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitive_count,
    "primitive_modes": sorted(primitive_modes),
    "attributes": sorted(attributes_used),
    "triangles": glb_tris,
    "triangles_blend": blend_tris,
    "props_subtotal_triangles": props_total,
    "non_prop_triangles": glb_tris - props_total,
    "largest_prop": {"name": largest_prop[0], "triangles": largest_prop[1]},
    "prop_count": len(prop_glb),
    "max_prop_triangles": max(prop_glb.values()),
    "materials": len(materials),
    "materials_used_by_primitives": len(used_materials),
    "emissive_materials": emissive_glb,
    "emissive_material_count": len(emissive_glb),
    "alpha_modes": alpha_modes,
    "textures": len(gltf.get("textures", [])),
    "images": len(gltf.get("images", [])),
    "animations": len(gltf.get("animations", [])),
    "cameras": len(gltf.get("cameras", [])),
    "skins": len(gltf.get("skins", [])),
    "extensionsUsed": extensions_used,
    "extensionsRequired": extensions_required,
    "bounds_gltf_y_up_min": [round(v, 5) for v in bounds_min],
    "bounds_gltf_y_up_max": [round(v, 5) for v in bounds_max],
    "bounds_blender_z_up_min": [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)],
    "bounds_blender_z_up_max": [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)],
    "flat_shading": {
        "triangles_checked": flat_triangles_checked,
        "normal_vertex_mismatches": flat_violations,
        "min_normal_dot": round(smooth_dot_min, 6),
    },
    "nodes_with_transform": transformed_nodes,
    "root_children": len(nodes[gltf["scenes"][0]["nodes"][0]].get("children", [])),
    "node_triangles": dict(sorted(node_tris.items())),
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", out_path, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "materials", report["materials"],
      "triangles", glb_tris, "textures", report["textures"], "animations", report["animations"])
print("GLB bounds (Blender Z-up, m)", report["bounds_blender_z_up_min"], report["bounds_blender_z_up_max"])
print("GLB emissive materials", report["emissive_material_count"], [e["name"] for e in emissive_glb])
print("GLB flat-shading min dot", report["flat_shading"])
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
