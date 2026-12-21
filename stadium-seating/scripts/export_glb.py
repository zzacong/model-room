"""Headless GLB export for the Home End grandstand, translated for glTF.

Run:
    Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

glTF cannot carry Blender collection instances or object-level custom
properties, so this exporter translates IN MEMORY ONLY (scene.blend is never
saved):

  * the 480 Seat_Source collection instances are realised by hand into nine
    merged meshes, three per colour section (`Seats_A_1` ... `Seats_C_3`,
    four tiers each); every merged mesh carries the one constant-PBR
    material of its section (`Seat_Plastic_A/B/C`, base = section colour);
  * Concrete_Tiers, Apron_Pitch and Apron_Plinth are exported as-is in world
    space, with their procedural shaders swapped for constant-PBR twins;
  * Studio lights, cameras and the world are not exported.

The written GLB is read back from disk, validated and summarised into
assets/glb_report.json. The saved scene.blend still has ONE seat material
(Seat_Plastic), 480 collection instances and no realised seat copies.
"""
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
import stadium_common as C  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT_PATH = os.path.abspath(args[0]) if args else C.GLB_PATH

# constant-PBR twins (linear RGBA) for the export copy only
EXPORT_TWINS = {
    C.MAT_CONCRETE: ("Concrete_Formwork_GLB", (0.228, 0.216, 0.198, 1.0), 0.84, 0.0),
    C.MAT_TURF: ("Turf_Striped_GLB", (0.027, 0.082, 0.035, 1.0), 0.88, 0.0),
    C.MAT_TRACK: ("Track_Clay_GLB", (0.345, 0.178, 0.099, 1.0), 0.86, 0.0),
    C.MAT_PAINT: ("Paint_White_GLB", (0.80, 0.80, 0.76, 1.0), 0.62, 0.0),
    C.MAT_PLINTH: ("Plinth_Graphite_GLB", (0.016, 0.021, 0.032, 1.0), 0.95, 0.0),
}
SEAT_EXPORT_MATERIALS = {s["key"]: f"Seat_Plastic_{s['key']}" for s in C.SECTIONS}
CHUNKS = [(1, 4), (5, 8), (9, 12)]  # tier ranges, three chunks per section


def _pbr_material(name, rgba, roughness, metallic):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return mat


def _load_source():
    obj = bpy.data.objects.get(C.OBJ_SEAT)
    if obj is None or obj.type != "MESH":
        raise SystemExit("Seat_Source mesh object missing from scene.blend")
    if len(obj.data.materials) != 1:
        raise SystemExit("Seat_Source must have exactly one material slot")
    return obj.data


def _source_sharp_pairs(src):
    pairs = set()
    for edge in src.edges:
        if edge.use_edge_sharp:
            a, b = edge.vertices
            pairs.add((min(a, b), max(a, b)))
    return pairs


def _realise_chunk(name, src, sharp_pairs, matrices, material, collection):
    """Merge copies of the source mesh (quad/ngon polygons preserved) at world transforms."""
    nv = len(src.vertices)
    coords = [tuple(v.co) for v in src.vertices]
    polys = [tuple(p.vertices) for p in src.polygons]
    smooth = [bool(p.use_smooth) for p in src.polygons]
    verts = []
    faces = []
    face_smooth = []
    for matrix in matrices:
        base = len(verts)
        rot = matrix.to_3x3()
        trans = matrix.translation
        for co in coords:
            p = rot @ Vector(co) + trans
            verts.append((p.x, p.y, p.z))
        for poly in polys:
            faces.append(tuple(base + i for i in poly))
        face_smooth.extend(smooth)

    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for poly, flag in zip(me.polygons, face_smooth):
        poly.use_smooth = flag
    # carry the source mesh's sharp edges (smooth-shading splits) onto every copy
    if sharp_pairs:
        lookup = {}
        for edge in me.edges:
            a, b = edge.vertices
            lookup[(min(a, b), max(a, b))] = edge.index
        for k in range(len(matrices)):
            base = k * nv
            for a, b in sharp_pairs:
                me.edges[lookup[(base + a, base + b)]].use_edge_sharp = True
    me.materials.append(material)
    me.update()
    me.validate(verbose=False)
    me.update()
    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    return obj


def build_export_scene():
    """Return (export_objects, seat_mesh_records). Everything here is in-memory only."""
    scene = bpy.context.scene
    master = scene.collection

    # temporary export collection
    export_coll = bpy.data.collections.new("GLB_Export_Temp")
    master.children.link(export_coll)

    # twin materials
    twins = {}
    for source_name, (twin_name, rgba, rough, metal) in EXPORT_TWINS.items():
        twins[source_name] = _pbr_material(twin_name, rgba, rough, metal)
    seat_mats = {}
    for section in C.SECTIONS:
        seat_mats[section["key"]] = _pbr_material(
            SEAT_EXPORT_MATERIALS[section["key"]], (*section["linear"], 1.0), 0.36, 0.0)

    # ---- whichever port the flat caps and marking faces have, they are preserved by from_pydata
    src = _load_source()
    sharp_pairs = _source_sharp_pairs(src)

    export_objects = []
    seat_records = []
    for section in C.SECTIONS:
        key = section["key"]
        for chunk_index, (tier_lo, tier_hi) in enumerate(CHUNKS, start=1):
            names = [C.seat_name(t, s) for t in range(tier_lo, tier_hi + 1)
                     for s in range(1, C.SEATS_PER_TIER + 1)
                     if C.section_for_seat(s)["key"] == key]
            empties = [bpy.data.objects[n] for n in names]
            for empty in empties:
                if empty.instance_type != "COLLECTION" or empty.instance_collection is None \
                        or empty.instance_collection.name != C.COLL_SOURCE:
                    raise SystemExit(f"{empty.name} is not a Seat_Source collection instance")
            chunk_name = f"Seats_{key}_{chunk_index}"
            obj = _realise_chunk(chunk_name, src, sharp_pairs,
                                 [e.matrix_world.copy() for e in empties], seat_mats[key], export_coll)
            obj.data.calc_loop_triangles()
            export_objects.append(obj)
            seat_records.append({
                "node": chunk_name,
                "section": key,
                "tiers": [tier_lo, tier_hi],
                "instances": len(empties),
                "triangles": len(obj.data.loop_triangles),
                "vertices": len(obj.data.vertices),
                "base_color_linear": list(section["linear"]),
            })

    # ---- structure meshes: swap their materials to the constant-PBR twins
    for obj_name, slot_materials in (
        (C.OBJ_CONCRETE, [C.MAT_CONCRETE]),
        (C.OBJ_APRON, [C.MAT_TURF, C.MAT_TRACK, C.MAT_PAINT]),
        (C.OBJ_PLINTH, [C.MAT_PLINTH]),
    ):
        obj = bpy.data.objects.get(obj_name)
        if obj is None:
            raise SystemExit(f"missing structure object {obj_name}")
        if len(obj.data.materials) != len(slot_materials):
            raise SystemExit(f"{obj_name} has unexpected material slot count")
        for i, mat_name in enumerate(slot_materials):
            if obj.data.materials[i].name != mat_name:
                raise SystemExit(f"{obj_name} slot {i} is not {mat_name}")
            obj.data.materials[i] = twins[mat_name]
        export_objects.append(obj)

    return export_objects, seat_records, export_coll


# ============================================================================ read-back
def read_glb(path):
    with open(path, "rb") as handle:
        blob = handle.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    json_bytes = blob[20:20 + json_len]
    bin_header = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", blob, bin_header)
    bin_bytes = blob[bin_header + 8:bin_header + 8 + bin_len]
    return {
        "blob": blob, "magic": magic.decode("ascii"), "version": version, "declared_length": length,
        "json_chunk_length": json_len, "json_chunk_type": json_type,
        "bin_chunk_length": bin_len, "bin_chunk_type": bin_type, "bin": bin_bytes,
        "json": json.loads(json_bytes.decode("utf-8")),
    }


def inspect_glb(path):
    g = read_glb(path)
    d = g["json"]
    accessors = d.get("accessors", [])
    buffer_views = d.get("bufferViews", [])
    nodes = d.get("nodes", [])
    meshes = d.get("meshes", [])
    materials = d.get("materials", [])

    def read_accessor(index):
        acc = accessors[index]
        bv = buffer_views[acc["bufferView"]]
        comp_fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[acc["componentType"]]
        comp_count = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        stride = bv.get("byteStride", struct.calcsize(comp_fmt) * comp_count)
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = []
        for i in range(acc["count"]):
            vals = struct.unpack_from("<" + comp_fmt * comp_count, g["bin"], start + i * stride)
            out.append(vals)
        return out

    # node world matrices (TRS or matrix); these nodes are identity but handle translation/scale
    def node_matrix(node):
        if "matrix" in node:
            m = node["matrix"]
            return [[m[0], m[4], m[8], m[12]], [m[1], m[5], m[9], m[13]],
                    [m[2], m[6], m[10], m[14]], [m[3], m[7], m[11], m[15]]]
        t = node.get("translation", [0, 0, 0])
        s = node.get("scale", [1, 1, 1])
        return [[s[0], 0, 0, t[0]], [0, s[1], 0, t[1]], [0, 0, s[2], t[2]], [0, 0, 0, 1]]

    def transform_point(m, p):
        return [m[r][0] * p[0] + m[r][1] * p[1] + m[r][2] * p[2] + m[r][3] for r in range(3)]

    node_reports = []
    bounds_min = [float("inf")] * 3
    bounds_max = [float("-inf")] * 3
    total_tris = 0
    total_verts = 0
    group_tris = {"seats": 0, "concrete": 0, "apron": 0, "plinth": 0}
    primitives = []
    index_component_types = set()
    attr_sets = set()
    normals_checked = 0
    normals_bad = 0
    for node in nodes:
        entry = {"name": node.get("name"), "mesh": node.get("mesh"),
                 "has_transform": any(k in node for k in ("translation", "rotation", "scale", "matrix")),
                 "children": node.get("children", [])}
        node_reports.append(entry)
        if "mesh" not in node:
            continue
        m = node_matrix(node)
        mesh_def = meshes[node["mesh"]]
        entry["mesh_name"] = mesh_def.get("name")
        for prim in mesh_def.get("primitives", []):
            attrs = prim.get("attributes", {})
            attr_sets.update(attrs.keys())
            pos_acc = accessors[attrs["POSITION"]]
            nrm_acc = accessors[attrs["NORMAL"]] if "NORMAL" in attrs else None
            idx_acc = accessors[prim["indices"]]
            tris = idx_acc["count"] // 3
            index_component_types.add(idx_acc["componentType"])
            mat_name = materials[prim["material"]]["name"] if "material" in prim else None
            group = "seats" if node["name"].startswith("Seats_") else (
                "concrete" if node["name"] == C.OBJ_CONCRETE else (
                    "apron" if node["name"] == C.OBJ_APRON else "plinth"))
            group_tris[group] += tris
            total_tris += tris
            total_verts += pos_acc["count"]
            # world bounds from the 8 corners of the POSITION accessor box
            for cx in (pos_acc["min"][0], pos_acc["max"][0]):
                for cy in (pos_acc["min"][1], pos_acc["max"][1]):
                    for cz in (pos_acc["min"][2], pos_acc["max"][2]):
                        p = transform_point(m, (cx, cy, cz))
                        for i in range(3):
                            bounds_min[i] = min(bounds_min[i], p[i])
                            bounds_max[i] = max(bounds_max[i], p[i])
            # validate indices and normals directly from the binary buffer
            idx = read_accessor(prim["indices"])
            max_index = max(v[0] for v in idx)
            if max_index >= pos_acc["count"]:
                raise SystemExit(f"index out of range in {node['name']}")
            if nrm_acc is not None:
                nrm = read_accessor(attrs["NORMAL"])
                step = max(1, len(nrm) // 400)
                for n in nrm[::step]:
                    normals_checked += 1
                    if abs(math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) - 1.0) > 1e-3:
                        normals_bad += 1
            primitives.append({
                "node": node["name"], "material": mat_name, "triangles": tris,
                "vertices": pos_acc["count"], "indices": idx_acc["count"],
                "index_component_type": idx_acc["componentType"],
                "attributes": sorted(attrs.keys()), "mode": prim.get("mode", 4),
                "position_min": pos_acc.get("min"), "position_max": pos_acc.get("max"),
            })
    material_reports = []
    for mat in materials:
        pbr = mat.get("pbrMetallicRoughness", {})
        material_reports.append({
            "name": mat.get("name"),
            "base_color_factor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
            "metallic_factor": pbr.get("metallicFactor", 1.0),
            "roughness_factor": pbr.get("roughnessFactor", 1.0),
            "double_sided": mat.get("doubleSided", False),
            "extensions": mat.get("extensions", {}),
            "has_base_color_texture": "baseColorTexture" in pbr,
        })
    scene_roots = [nodes[i].get("name") for i in d["scenes"][d.get("scene", 0)]["nodes"]]
    report = {
        "path": os.path.relpath(path, ROOT),
        "bytes": len(g["blob"]),
        "megabytes": round(len(g["blob"]) / 1_000_000.0, 3),
        "magic": g["magic"],
        "version": g["version"],
        "declared_length": g["declared_length"],
        "json_chunk_bytes": g["json_chunk_length"],
        "bin_chunk_bytes": g["bin_chunk_length"],
        "generator": d.get("asset", {}).get("generator"),
        "scene": d.get("scenes", [{}])[d.get("scene", 0)].get("name"),
        "scene_roots": scene_roots,
        "nodes": len(nodes),
        "node_names": [n.get("name") for n in nodes],
        "node_details": node_reports,
        "meshes": len(meshes),
        "mesh_names": [m.get("name") for m in meshes],
        "primitives": len(primitives),
        "primitive_details": primitives,
        "triangles_total": total_tris,
        "triangles_breakdown": group_tris,
        "vertices_total": total_verts,
        "attributes": sorted(attr_sets),
        "index_component_types": sorted(index_component_types),
        "materials": len(materials),
        "material_names": [m.get("name") for m in materials],
        "material_details": material_reports,
        "images": len(d.get("images", [])),
        "textures": len(d.get("textures", [])),
        "samplers": len(d.get("samplers", [])),
        "animations": len(d.get("animations", [])),
        "cameras": len(d.get("cameras", [])),
        "skins": len(d.get("skins", [])),
        "extensions_used": d.get("extensionsUsed", []),
        "extensions_required": d.get("extensionsRequired", []),
        "buffer_bytes": d["buffers"][0]["byteLength"] if d.get("buffers") else 0,
        "bounds_gltf_min": [round(v, 6) for v in bounds_min],
        "bounds_gltf_max": [round(v, 6) for v in bounds_max],
        "bounds_blender_min": [round(bounds_min[0], 6), round(-bounds_max[2], 6), round(bounds_min[1], 6)],
        "bounds_blender_max": [round(bounds_max[0], 6), round(-bounds_min[2], 6), round(bounds_max[1], 6)],
        "normals_sampled": normals_checked,
        "normals_non_unit": normals_bad,
        "all_nodes_identity": all(not n["has_transform"] for n in node_reports),
    }
    return report


def main():
    scene = bpy.context.scene
    src = _load_source()
    src.calc_loop_triangles()
    src_tris = len(src.loop_triangles)
    src_verts = len(src.vertices)

    export_objects, seat_records, export_coll = build_export_scene()
    bpy.ops.object.select_all(action="DESELECT")
    for obj in export_objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = export_objects[0]
    view_layer = bpy.context.view_layer
    view_layer.update()
    bpy.ops.export_scene.gltf(
        filepath=OUT_PATH,
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_animations=False,
        export_cameras=False,
        export_lights=False,
        export_extras=False,
        export_texcoords=False,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_vertex_color="NONE",
        export_attributes=False,
        export_skins=False,
        export_morph=False,
    )

    report = inspect_glb(OUT_PATH)
    report["seat_source"] = {"triangles": src_tris, "vertices": src_verts,
                             "sharp_edge_pairs": len(_source_sharp_pairs(src))}
    report["seat_chunks"] = seat_records
    con = bpy.data.objects[C.OBJ_CONCRETE].data
    con.calc_loop_triangles()
    structure_tris = sum(len(o.data.loop_triangles) for o in export_objects if not o.name.startswith("Seats_"))
    total_expected = C.INSTANCE_COUNT * src_tris + structure_tris
    report["expected_triangles"] = {
        "seats": C.INSTANCE_COUNT * src_tris,
        "structure": structure_tris,
        "concrete": len(con.loop_triangles),
        "total": total_expected,
    }

    os.makedirs(C.ASSETS, exist_ok=True)
    with open(C.GLB_REPORT_PATH, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")

    print("GLB_EXPORTED", OUT_PATH)
    print("GLB_BYTES", report["bytes"], f"({report['megabytes']} MB)")
    print("GLB_NODES", report["nodes"], report["node_names"])
    print("GLB_MESHES", report["meshes"], "PRIMITIVES", report["primitives"])
    print("GLB_TRIANGLES", report["triangles_total"], report["triangles_breakdown"], "EXPECTED", report["expected_triangles"])
    print("GLB_VERTICES", report["vertices_total"], "ATTRS", report["attributes"], "INDEX_TYPES", report["index_component_types"])
    print("GLB_MATERIALS", report["materials"], report["material_names"])
    print("GLB_MEDIA", "images", report["images"], "textures", report["textures"],
          "animations", report["animations"], "cameras", report["cameras"], "skins", report["skins"])
    print("GLB_BOUNDS_BLENDER", report["bounds_blender_min"], report["bounds_blender_max"])
    print("GLB_NORMALS", "sampled", report["normals_sampled"], "non_unit", report["normals_non_unit"])


if __name__ == "__main__":
    main()
