"""Headless export of the MountainShrine diorama tree to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `MountainShrine` collection is selected: the root empty `SakuraShrine`
plus every diorama mesh, including `Petal_Scatter` whose Geometry Nodes modifier
is evaluated and applied by the exporter (export_apply=True) so the 150 petal
instances are realised into exported triangles. `Studio` (lights, cameras,
twilight backdrop, world) and `Guides` (keep-out proxy, scatter domain base,
petal prototypes) stay in Blender. The written GLB is parsed back and checked;
a summary goes to assets/glb_report.json and the script exits non-zero on any
failed check.
"""
import json
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
coll = bpy.data.collections.get("MountainShrine")
if coll is None:
    raise SystemExit("MountainShrine collection is missing")
keep_objects = list(coll.all_objects)
mesh_objects = [o for o in keep_objects if o.type == "MESH"]
expected_child_names = {o.name for o in mesh_objects}
empties = [o for o in keep_objects if o.type == "EMPTY"]
for required in ("SakuraShrine", "Rock_Base", "Torii_Gate", "Torii_Gate", "Lantern_A", "Lantern_B",
                 "Shrine_Roof_Lower", "Shrine_Roof_Upper", "Sakura_Canopy", "Sakura_Trunk",
                 "Petal_Scatter", "Step_01", "Step_14"):
    if bpy.data.objects.get(required) is None:
        raise SystemExit(f"expected object {required} is missing")
for obj in keep_objects:
    if obj.type not in ("MESH", "EMPTY"):
        raise SystemExit(f"unexpected non-diorama object in MountainShrine: {obj.name} ({obj.type})")
if len(empties) != 1 or empties[0].name != "SakuraShrine":
    raise SystemExit(f"expected only the SakuraShrine root empty, found {[e.name for e in empties]}")

# ---- evaluated triangle counts in the .blend (for the equality check)
view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
blend_tris = 0
blend_breakdown = {}
inst_tris = 0
inst_count = 0
for obj in mesh_objects:
    ev = obj.evaluated_get(dg)
    if obj.name == "Petal_Scatter":
        for inst in dg.object_instances:
            if inst.is_instance and inst.parent is not None and inst.parent.original.name == "Petal_Scatter":
                me = inst.object.data
                me.calc_loop_triangles()
                inst_tris += len(me.loop_triangles)
                inst_count += 1
        blend_breakdown[obj.name] = inst_tris
        blend_tris += inst_tris
        continue
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    blend_breakdown[obj.name] = n
    blend_tris += n
    ev.to_mesh_clear()

# ---- realise the Geometry Nodes petals into an export-only copy of Petal_Scatter
# (the live modifier stays in scene.blend; the exporter's evaluated mesh of an
# instances-only object would otherwise be empty). The temporary object takes the
# canonical node name and is parented to the root; nothing is saved back.
src = bpy.data.objects["Petal_Scatter"]
# DepsgraphObjectInstance handles are only valid during iteration, so copy what we need.
inst_rows = []
for inst in dg.object_instances:
    if not (inst.is_instance and inst.parent is not None and inst.parent.original.name == "Petal_Scatter"):
        continue
    me = inst.object.data
    mw = inst.matrix_world.copy()
    key = (inst.object.name, tuple(round(v, 5) for v in mw.translation))
    inst_rows.append((key, mw, [m.name for m in me.materials], [tuple(v.co) for v in me.vertices],
                      [(tuple(p.vertices), p.material_index) for p in me.polygons]))
inst_rows.sort(key=lambda row: row[0])
tmp_verts, tmp_faces, tmp_fmat, tmp_mats = [], [], [], []
for _key, mw, slot_names, local_verts, polys in inst_rows:
    base = len(tmp_verts)
    for co in local_verts:
        p = mw @ Vector(co)
        tmp_verts.append((p.x, p.y, p.z))
    for vids, mi in polys:
        mname = slot_names[mi]
        if mname not in tmp_mats:
            tmp_mats.append(mname)
        tmp_faces.append(tuple(base + vi for vi in vids))
        tmp_fmat.append(tmp_mats.index(mname))
tmp_mesh = bpy.data.meshes.new("Petal_Scatter_Realized")
tmp_mesh.from_pydata(tmp_verts, [], tmp_faces)
for mname in tmp_mats:
    tmp_mesh.materials.append(bpy.data.materials[mname])
for poly, mi in zip(tmp_mesh.polygons, tmp_fmat):
    poly.material_index = mi
    poly.use_smooth = False
tmp_mesh.update()
root = bpy.data.objects["SakuraShrine"]
src.name = "Petal_Scatter_Source"
src.parent = None
src.hide_render = True
tmp_obj = bpy.data.objects.new("Petal_Scatter", tmp_mesh)
scene.collection.objects.link(tmp_obj)
tmp_obj.parent = root
realized_count = len(inst_rows)
print(f"REALISED petal export copy: {realized_count} instances, {len(tmp_mesh.polygons)} tris, materials {tmp_mats}")
if realized_count != 150:
    raise SystemExit(f"expected 150 petal instances, found {realized_count}")

# ---- export the diorama selection only
for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
for obj in keep_objects:
    if obj is src:
        continue
    obj.hide_viewport = False
    obj.hide_render = False
    obj.select_set(True)
tmp_obj.select_set(True)
view_layer.objects.active = root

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
    export_skins=False,
    export_morph=False,
)

# ---- read the GLB back
with open(out_path, "rb") as handle:
    blob = handle.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
if magic != b"glTF" or version != 2 or length != len(blob):
    raise SystemExit("not a valid glTF 2.0 binary")
json_len, json_type = struct.unpack_from("<II", blob, 12)
gltf = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_off = 20 + json_len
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


nodes = gltf.get("nodes", [])
meshes = gltf.get("meshes", [])
materials = gltf.get("materials", [])
scene_roots = [nodes[i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]]


def node_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]),
                       (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sc = node.get("scale", [1.0, 1.0, 1.0])
    return (Matrix.Translation(Vector(t))
            @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
            @ Matrix.Diagonal((sc[0], sc[1], sc[2], 1.0)))


parent_of = {}
for i, node in enumerate(nodes):
    for c in node.get("children", []):
        parent_of[c] = i


def node_world(i):
    m = node_local_matrix(nodes[i])
    while i in parent_of:
        i = parent_of[i]
        m = node_local_matrix(nodes[i]) @ m
    return m


glb_tris = 0
node_tris = {}
node_mats = {}
bounds_min = [float("inf")] * 3
bounds_max = [float("-inf")] * 3
flat_mismatches = 0
flat_checked = 0
min_dot = 1.0
prim_modes = set()
attrs_used = set()
used_materials = set()
primitive_count = 0
for node_index, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    world = node_world(node_index)
    ntris = 0
    mats_here = set()
    for prim in mesh["primitives"]:
        primitive_count += 1
        prim_modes.add(prim.get("mode", 4))
        attrs = prim["attributes"]
        attrs_used.update(attrs.keys())
        pos = read_accessor(attrs["POSITION"])
        nrm = read_accessor(attrs["NORMAL"])
        idx = read_accessor(prim["indices"])
        ntris += len(idx) // 3
        if "material" in prim:
            used_materials.add(prim["material"])
            mats_here.add(materials[prim["material"]].get("name"))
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
            flat_checked += 1
            for ii in (ia, ib, ic):
                d = fn.dot(Vector(nrm[ii]))
                min_dot = min(min_dot, d)
                if d < 0.999:
                    flat_mismatches += 1
    glb_tris += ntris
    node_tris[node.get("name", "?")] = ntris
    node_mats[node.get("name", "?")] = sorted(mats_here)

emissive = []
for m in materials:
    ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
    if max(ef) > 0.0:
        ext = m.get("extensions", {}).get("KHR_materials_emissive_strength", {})
        emissive.append({"name": m.get("name"), "emissiveFactor": [round(v, 4) for v in ef],
                         "strength": round(ext.get("emissiveStrength", 1.0), 4)})
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
ext_used = gltf.get("extensionsUsed", [])
ext_req = gltf.get("extensionsRequired", [])
node_names = sorted(n.get("name", "?") for n in nodes)
one_node = next((n for n in nodes if n.get("name") == "SakuraShrine"), None)
root_children = sorted(nodes[i].get("name", "?") for i in (one_node.get("children", []) if one_node else []))
blend_bounds_min = [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)]
blend_bounds_max = [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)]

checks = {
    "glb_magic_v2": magic == b"glTF" and version == 2 and length == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "triangles_match_blend": glb_tris == blend_tris,
    "under_30k": glb_tris < 30000,
    "petal_instances_realised_900": node_tris.get("Petal_Scatter") == 900 and inst_count == 150,
    "single_root_sakura_shrine": scene_roots == ["SakuraShrine"],
    "root_children_complete": len(root_children) == len(expected_child_names)
                              and set(root_children) == expected_child_names,
    "no_textures_images": not gltf.get("textures") and not gltf.get("images"),
    "no_animations_cameras_skins_lights": (not gltf.get("animations") and not gltf.get("cameras")
                                           and not gltf.get("skins")
                                           and "KHR_lights_punctual" not in ext_used),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"},
    "emissive_materials_present": {"Lantern_Glow", "Shoji_Glow"} <= {e["name"] for e in emissive},
    "triangles_only": prim_modes == {4},
    "flat_shading_normals": flat_mismatches == 0 and min_dot > 0.999,
}

report = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": gltf.get("asset", {}).get("generator"),
    "gltf_version": gltf.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "root_children": root_children,
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitive_count,
    "primitive_modes": sorted(prim_modes),
    "attributes": sorted(attrs_used),
    "triangles": glb_tris,
    "triangles_blend_evaluated": blend_tris,
    "petal_instances": inst_count,
    "petal_triangles": inst_tris,
    "materials": len(materials),
    "materials_used_by_primitives": len(used_materials),
    "material_names": sorted(m.get("name", "?") for m in materials),
    "emissive_materials": emissive,
    "textures": len(gltf.get("textures", [])),
    "images": len(gltf.get("images", [])),
    "animations": len(gltf.get("animations", [])),
    "cameras": len(gltf.get("cameras", [])),
    "skins": len(gltf.get("skins", [])),
    "extensionsUsed": ext_used,
    "extensionsRequired": ext_req,
    "alpha_modes": alpha_modes,
    "bounds_gltf_y_up_min": [round(v, 5) for v in bounds_min],
    "bounds_gltf_y_up_max": [round(v, 5) for v in bounds_max],
    "bounds_blender_z_up_min": blend_bounds_min,
    "bounds_blender_z_up_max": blend_bounds_max,
    "flat_shading": {"triangles_checked": flat_checked, "mismatches": flat_mismatches,
                     "min_normal_dot": round(min_dot, 6)},
    "node_triangles": dict(sorted(node_tris.items())),
    "node_materials": node_mats,
    "blend_triangle_breakdown": dict(sorted(blend_breakdown.items())),
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print("EXPORTED", out_path, "bytes", len(blob), "MB", report["mb"])
print("GLB nodes", report["nodes"], "meshes", report["meshes"], "materials", report["materials"],
      "triangles", glb_tris, "blend tris", blend_tris, "textures", report["textures"],
      "images", report["images"], "animations", report["animations"], "cameras", report["cameras"])
print("GLB bounds (Blender Z-up, m)", blend_bounds_min, blend_bounds_max)
print("GLB emissive", emissive)
print("GLB extensionsUsed", ext_used)
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
