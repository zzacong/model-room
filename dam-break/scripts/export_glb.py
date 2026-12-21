"""Headless export of the DamBreak tank, obstacles and liquid snapshot to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Mantaflow caches are not glTF content. The liquid surface is evaluated from the baked
domain at the hero frame and copied into a temporary `Liquid_Snapshot_Frame_<NNN>` object;
that snapshot, the glass tank, graphite frame/plinth and three copper collision cylinders
are exported. The liquid snapshot is Decimate-collapsed to a web budget (default 60,000
triangles) before export. Studio objects, lights, cameras, the live domain and the flow
reservoir are excluded. Water gets KHR_materials_volume attenuation patched in after export.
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
REPORT_PATH = os.path.join(ROOT, "assets", "export_report.json")

with open(os.path.join(ROOT, "assets", "simulation_report.json"), encoding="utf-8") as handle:
    simulation_report = json.load(handle)

SNAPSHOT_FRAME = int(os.environ.get("DAMBREAK_SNAPSHOT_FRAME", simulation_report["hero"]["frame"]))
TARGET_TRIANGLES = 60000
WATER_VOLUME = {"thicknessFactor": 0.7, "attenuationDistance": 1.5, "attenuationColor": [0.38, 0.80, 0.93]}
# Three.js draws KHR_materials_transmission meshes from an opaque-only buffer and without
# blending, so nested transmissive glass panels would overwrite the transmissive water behind
# them. The GLB exports Glass_Tank as a low-opacity alpha-blended dielectric instead; the
# .blend scene keeps its physical transmission glass for Cycles.
WEB_GLASS_ALPHA = 0.16
WEB_GLASS_BASE = [0.78, 0.92, 0.97, WEB_GLASS_ALPHA]
WEB_GLASS_ROUGHNESS = 0.04

scene = bpy.context.scene
view_layer = bpy.context.view_layer

root = bpy.data.collections.get("DamBreak")
tank_coll = bpy.data.collections.get("Tank")
obstacle_coll = bpy.data.collections.get("Obstacles")
if root is None or tank_coll is None or obstacle_coll is None:
    raise SystemExit("DamBreak / Tank / Obstacles collections are missing")
domain = bpy.data.objects.get("Fluid_Domain")
if domain is None:
    raise SystemExit("Fluid_Domain is missing")
ds = domain.modifiers["Fluid"].domain_settings
if not (ds.has_cache_baked_data and ds.has_cache_baked_mesh):
    raise SystemExit("Fluid cache is not baked; run scripts/build_dambreak.py first")

tank_objects = sorted((o for o in tank_coll.all_objects if o.type == "MESH"), key=lambda o: o.name)
obstacle_objects = sorted((o for o in obstacle_coll.all_objects if o.type == "MESH"), key=lambda o: o.name)
if len(obstacle_objects) != 3:
    raise SystemExit(f"Expected 3 obstacle meshes, found {len(obstacle_objects)}")

# ----------------------------------------------------------------------------- liquid snapshot at the hero frame
scene.frame_set(SNAPSHOT_FRAME)
dg = bpy.context.evaluated_depsgraph_get()
domain_eval = domain.evaluated_get(dg)
liquid_mesh = bpy.data.meshes.new_from_object(domain_eval, depsgraph=dg)
liquid_mesh.name = f"Liquid_Snapshot_Frame_{SNAPSHOT_FRAME:03d}"
liquid_mesh.calc_loop_triangles()
source_vertices = len(liquid_mesh.vertices)
source_triangles = len(liquid_mesh.loop_triangles)
if source_triangles == 0:
    raise SystemExit(f"No liquid mesh at frame {SNAPSHOT_FRAME}")

water_mat = bpy.data.materials.get("Water_Liquid")
if water_mat is None:
    raise SystemExit("Water_Liquid material is missing")
liquid_mesh.materials.clear()
liquid_mesh.materials.append(water_mat)
liquid_mesh.shade_smooth()
liquid_mesh.update()

snapshot = bpy.data.objects.new(f"Liquid_Snapshot_Frame_{SNAPSHOT_FRAME:03d}", liquid_mesh)
scene.collection.objects.link(snapshot)
snapshot.matrix_world = domain_eval.matrix_world.copy()
snapshot["source"] = "Mantaflow Fluid_Domain evaluated liquid surface"
snapshot["snapshot_frame"] = SNAPSHOT_FRAME
snapshot["source_triangles"] = source_triangles

decimate_ratio = 1.0
if source_triangles > TARGET_TRIANGLES:
    decimate_ratio = TARGET_TRIANGLES / float(source_triangles)
    dec = snapshot.modifiers.new("WebDecimate", "DECIMATE")
    dec.decimate_type = "COLLAPSE"
    dec.ratio = decimate_ratio
    dec.use_collapse_triangulate = True
    snapshot["decimate_ratio"] = round(decimate_ratio, 5)
    print(f"SNAPSHOT decimating {source_triangles} -> ~{TARGET_TRIANGLES} triangles (ratio {decimate_ratio:.4f})")

view_layer.update()
snapshot_eval = snapshot.evaluated_get(bpy.context.evaluated_depsgraph_get())
snapshot_eval_mesh = snapshot_eval.to_mesh()
snapshot_eval_mesh.calc_loop_triangles()
export_triangles = len(snapshot_eval_mesh.loop_triangles)
export_vertices = len(snapshot_eval_mesh.vertices)
snapshot_eval.to_mesh_clear()

keep_objects = tank_objects + obstacle_objects + [snapshot]
keep_names = {o.name for o in keep_objects}
for obj in scene.objects:
    obj.select_set(False)
    try:
        obj.hide_set(False)
    except RuntimeError:
        pass
for obj in keep_objects:
    obj.hide_viewport = False
    obj.select_set(True)
view_layer.objects.active = snapshot

# World-space bounds and triangle counts of the exported meshes (Blender coordinates).
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
total_vertices = 0
by_collection = {}
by_object = {}
for obj in sorted(keep_objects, key=lambda o: o.name):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    total_vertices += len(mesh.vertices)
    by_object[obj.name] = {"triangles": tris, "vertices": len(mesh.vertices)}
    coll_name = obj.users_collection[0].name if obj.users_collection else "Scene"
    by_collection[coll_name] = by_collection.get(coll_name, 0) + tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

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
    export_image_format="AUTO",
)


# ----------------------------------------------------------------------------- GLB read-back + water volume patch
def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, total = struct.unpack_from("<4sII", blob, 0)
    if magic != b"glTF" or version != 2 or total != len(blob):
        raise SystemExit(f"Invalid GLB header: {magic} v{version} declared {total} actual {len(blob)}")
    offset = 12
    chunks = []
    while offset < total:
        chunk_len, chunk_type = struct.unpack_from("<II", blob, offset)
        offset += 8
        chunks.append([chunk_type, blob[offset:offset + chunk_len]])
        offset += chunk_len
    doc = None
    for chunk in chunks:
        if chunk[0] == 0x4E4F534A:
            doc = json.loads(chunk[1].decode("utf-8"))
            break
    if doc is None:
        raise SystemExit("GLB has no JSON chunk")
    return magic, version, chunks, doc


def write_glb(path, magic, version, chunks):
    total = 12 + sum(8 + len(payload) for _, payload in chunks)
    out = bytearray(struct.pack("<4sII", magic, version, total))
    for chunk_type, payload in chunks:
        out += struct.pack("<II", len(payload), chunk_type) + payload
    with open(path, "wb") as handle:
        handle.write(out)


def patch_glb_materials(path):
    magic, version, chunks, doc = read_glb(path)
    used = doc.setdefault("extensionsUsed", [])
    for name in ("KHR_materials_transmission", "KHR_materials_volume", "KHR_materials_ior"):
        if name not in used:
            used.append(name)
    patched_water = 0
    patched_glass = 0
    for material in doc.get("materials", []):
        name = material.get("name")
        if name == "Water_Liquid":
            extensions = material.setdefault("extensions", {})
            extensions["KHR_materials_volume"] = dict(WATER_VOLUME)
            extensions.setdefault("KHR_materials_transmission", {})["transmissionFactor"] = 1.0
            patched_water += 1
        elif name == "Glass_Tank":
            material.pop("extensions", None)
            pbr = material.setdefault("pbrMetallicRoughness", {})
            pbr["baseColorFactor"] = list(WEB_GLASS_BASE)
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = WEB_GLASS_ROUGHNESS
            material["alphaMode"] = "BLEND"
            material["doubleSided"] = False
            patched_glass += 1
    if patched_water != 1 or patched_glass != 1:
        raise SystemExit(f"Expected to patch 1 water and 1 glass material, got water={patched_water} glass={patched_glass}")
    # Only keep extensions that some material still uses.
    still_used = set()
    for material in doc.get("materials", []):
        still_used.update(material.get("extensions", {}).keys())
    doc["extensionsUsed"] = [name for name in doc.get("extensionsUsed", []) if name in still_used]
    encoded = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    encoded += b" " * ((4 - len(encoded) % 4) % 4)
    for chunk in chunks:
        if chunk[0] == 0x4E4F534A:
            chunk[1] = encoded
            break
    write_glb(path, magic, version, chunks)


patch_glb_materials(out_path)

# ----------------------------------------------------------------------------- verify by reading the GLB back
magic, version, chunks, doc = read_glb(out_path)
accessors = doc.get("accessors", [])
materials = doc.get("materials", [])
meshes = doc.get("meshes", [])
nodes = doc.get("nodes", [])


def mat4_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def node_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = node.get("translation", [0.0, 0.0, 0.0])
    q = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    x, y, z, w = q
    rot = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return [
        [rot[0][0] * s[0], rot[0][1] * s[1], rot[0][2] * s[2], t[0]],
        [rot[1][0] * s[0], rot[1][1] * s[1], rot[1][2] * s[2], t[1]],
        [rot[2][0] * s[0], rot[2][1] * s[1], rot[2][2] * s[2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


IDENTITY = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
node_parent = {}
for index, node in enumerate(nodes):
    for child in node.get("children", []):
        node_parent[child] = index


def world_matrix(index):
    local = node_local_matrix(nodes[index])
    if index in node_parent:
        return mat4_mul(world_matrix(node_parent[index]), local)
    return local


glb_mins = [float("inf")] * 3
glb_maxs = [float("-inf")] * 3
glb_triangles = 0
glb_vertices = 0
node_reports = []
for index, node in enumerate(nodes):
    if "mesh" not in node:
        continue
    mesh = meshes[node["mesh"]]
    matrix = world_matrix(index)
    node_tris = 0
    node_verts = 0
    for prim in mesh.get("primitives", []):
        pos_index = prim.get("attributes", {}).get("POSITION")
        if pos_index is None:
            continue
        acc = accessors[pos_index]
        node_verts += acc["count"]
        if "indices" in prim:
            node_tris += accessors[prim["indices"]]["count"] // 3
        else:
            node_tris += acc["count"] // 3
        lo, hi = acc["min"], acc["max"]
        for corner in (
            (lo[0], lo[1], lo[2]), (lo[0], lo[1], hi[2]), (lo[0], hi[1], lo[2]), (lo[0], hi[1], hi[2]),
            (hi[0], lo[1], lo[2]), (hi[0], lo[1], hi[2]), (hi[0], hi[1], lo[2]), (hi[0], hi[1], hi[2]),
        ):
            p = [sum(matrix[r][c] * corner[c] for c in range(3)) + matrix[r][3] for r in range(3)]
            for k in range(3):
                glb_mins[k] = min(glb_mins[k], p[k])
                glb_maxs[k] = max(glb_maxs[k], p[k])
    glb_triangles += node_tris
    glb_vertices += node_verts
    node_reports.append({"name": node.get("name"), "triangles": node_tris, "vertices": node_verts})

material_reports = []
for material in materials:
    pbr = material.get("pbrMetallicRoughness", {})
    material_reports.append({
        "name": material.get("name"),
        "baseColorFactor": [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallicFactor": round(pbr.get("metallicFactor", 1.0), 3),
        "roughnessFactor": round(pbr.get("roughnessFactor", 1.0), 3),
        "doubleSided": bool(material.get("doubleSided", False)),
        "alphaMode": material.get("alphaMode", "OPAQUE"),
        "extensions": material.get("extensions", {}),
        "has_baseColorTexture": "baseColorTexture" in pbr,
    })

size_bytes = os.path.getsize(out_path)
glb_report = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": size_bytes,
    "megabytes": round(size_bytes / 1e6, 2),
    "magic": magic.decode("ascii"),
    "version": version,
    "generator": doc.get("asset", {}).get("generator"),
    "scene_roots": [nodes[i].get("name") for i in doc.get("scenes", [{}])[0].get("nodes", [])],
    "node_count": len(nodes),
    "mesh_count": len(meshes),
    "primitive_count": sum(len(m.get("primitives", [])) for m in meshes),
    "triangles": glb_triangles,
    "vertices": glb_vertices,
    "material_count": len(materials),
    "materials": material_reports,
    "images": len(doc.get("images", [])),
    "textures": len(doc.get("textures", [])),
    "animations": len(doc.get("animations", [])),
    "cameras": len(doc.get("cameras", [])),
    "skins": len(doc.get("skins", [])),
    "extensionsUsed": doc.get("extensionsUsed", []),
    "extensionsRequired": doc.get("extensionsRequired", []),
    "bounds_yup_m": {"min": [round(v, 4) for v in glb_mins], "max": [round(v, 4) for v in glb_maxs],
                     "size": [round(glb_maxs[i] - glb_mins[i], 4) for i in range(3)]},
    "nodes": sorted(node_reports, key=lambda n: n["name"] or ""),
    "water_volume_patch": WATER_VOLUME,
    "web_glass_material": {
        "name": "Glass_Tank",
        "alphaMode": "BLEND",
        "baseColorFactor": WEB_GLASS_BASE,
        "roughnessFactor": WEB_GLASS_ROUGHNESS,
        "reason": "Three.js transmissive objects do not composite behind other transmissive meshes; alpha-blended glass keeps the refractive water visible through the tank walls.",
    },
}
export_report = {
    "project": "dam-break",
    "generated_by": "scripts/export_glb.py",
    "snapshot_frame": SNAPSHOT_FRAME,
    "snapshot": {
        "name": snapshot.name,
        "source_vertices": source_vertices,
        "source_triangles": source_triangles,
        "exported_vertices": export_vertices,
        "exported_triangles": export_triangles,
        "decimate_ratio": round(decimate_ratio, 5),
        "triangle_budget": TARGET_TRIANGLES,
    },
    "exported_objects": sorted(keep_names),
    "excluded": ["Fluid_Domain", "Liquid_Reservoir", "Studio sweep, lights and cameras"],
    "blender_space_bounds_m": {"min": [round(v, 4) for v in mins], "max": [round(v, 4) for v in maxs],
                               "size": [round(v, 4) for v in (maxs - mins)]},
    "object_triangles": by_object,
    "collection_triangles": by_collection,
    "glb": glb_report,
}
with open(REPORT_PATH, "w", encoding="utf-8") as handle:
    json.dump(export_report, handle, indent=2)

print("EXPORTED", out_path, "bytes", size_bytes, f"({size_bytes / 1e6:.2f} MB)")
print("SNAPSHOT frame", SNAPSHOT_FRAME, "source", source_vertices, "verts /", source_triangles, "tris ->",
      "export", export_vertices, "verts /", export_triangles, "tris, ratio", round(decimate_ratio, 4))
print("OBJECT_COUNT", len(keep_objects), "COLLECTION_TRIANGLES", by_collection)
print("BOUNDS_MIN_XYZ_M", [round(v, 4) for v in mins], "BOUNDS_MAX_XYZ_M", [round(v, 4) for v in maxs])
print("GLB", magic.decode("ascii"), "v", version, "bytes", size_bytes, "megabytes", round(size_bytes / 1e6, 2))
print("GLB_COUNTS nodes", len(nodes), "meshes", len(meshes), "primitives", glb_report["primitive_count"],
      "triangles", glb_triangles, "vertices", glb_vertices, "materials", [m.get("name") for m in materials])
print("GLB_EXTENSIONS_USED", doc.get("extensionsUsed", []), "extensionsRequired", doc.get("extensionsRequired", []))
print("GLB_NODE_NAMES", sorted(n.get("name") for n in nodes))
print("GLB_BOUNDS_YUP", glb_report["bounds_yup_m"])
for material in material_reports:
    print("  material", material["name"], "base", [round(c, 3) for c in material["baseColorFactor"]],
          "metallic", material["metallicFactor"], "roughness", material["roughnessFactor"],
          "ext", sorted(material["extensions"].keys()))
print("REPORT", REPORT_PATH)
