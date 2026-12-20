"""Headless export of the VintageCamera collection tree to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `VintageCamera` tree (Body, Lens, TopDeck, Viewfinder, StrapLugs) is
exported; the Studio sweep, lights and cameras stay in Blender.

glTF cannot carry procedural shader graphs, so in memory this script swaps the
procedural `Leather_Black` and `Metal_BrushedSilver` materials for image-based
twins wired to the tileable maps produced by scripts/make_textures.py. The
saved scene keeps the procedural node graphs.
"""
import json
import os
import struct
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer

camera_coll = bpy.data.collections.get("VintageCamera")
if camera_coll is None:
    raise SystemExit("VintageCamera collection is missing")

keep_objects = [obj for obj in camera_coll.all_objects if obj.type == "MESH"]
if not keep_objects:
    raise SystemExit("VintageCamera has no mesh objects")


def load_texture(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def textured_web_material(name, src_name, base_texture, orm_texture, normal_texture,
                          base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=1.0, ior=1.45,
                          roughness_factor=1.0, metallic_factor=1.0):
    src = bpy.data.materials.get(src_name)
    if src is not None:
        src.name = f"{src_name}_Proc"
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (60, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["IOR"].default_value = ior

    if base_texture is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.label = "Base colour"
        tex.location = (-560, 260)
        tex.image = load_texture(base_texture, non_color=False)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = base_color

    if orm_texture is not None:
        orm = nt.nodes.new("ShaderNodeTexImage")
        orm.label = "ORM (G roughness, B metallic)"
        orm.location = (-560, -60)
        orm.image = load_texture(orm_texture, non_color=True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.mode = "RGB"
        sep.location = (-240, -60)
        nt.links.new(orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Roughness"].default_value = roughness_factor
        bsdf.inputs["Metallic"].default_value = metallic_factor

    if normal_texture is not None:
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.label = "Normal map"
        ntex.location = (-560, -380)
        ntex.image = load_texture(normal_texture, non_color=True)
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-240, -380)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


web_leather = textured_web_material(
    "Leather_Black", "Leather_Black",
    "leather_basecolor.png", "leather_orm.png", "leather_normal.png",
    normal_strength=1.0, ior=1.45,
)
web_silver = textured_web_material(
    "Metal_BrushedSilver", "Metal_BrushedSilver",
    None, "brushed_metal_orm.png", "brushed_metal_normal.png",
    base_color=(0.615, 0.607, 0.578, 1.0), normal_strength=1.0, ior=1.45,
)

leather_proc = bpy.data.materials.get("Leather_Black_Proc")
silver_proc = bpy.data.materials.get("Metal_BrushedSilver_Proc")
swapped = {"leather": 0, "silver": 0}
for obj in keep_objects:
    for slot in obj.material_slots:
        if slot.material == leather_proc:
            slot.material = web_leather
            swapped["leather"] += 1
        elif slot.material == silver_proc:
            slot.material = web_silver
            swapped["silver"] += 1

# glTF's KHR_materials_clearcoat has no coat-tint channel, so the blue lens
# coating from Cycles is carried in memory by bluer base colours for three.js.
WEB_COLOR_TUNING = {
    "Glass_LensCoated": (0.48, 0.70, 0.97, 1.0),
    "Glass_BlueMirror": (0.010, 0.034, 0.082, 1.0),
}
for mat_name, rgba in WEB_COLOR_TUNING.items():
    mat = bpy.data.materials.get(mat_name)
    if mat is not None and mat.use_nodes:
        principled_of = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        principled_of.inputs["Base Color"].default_value = rgba

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = keep_objects[0]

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
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
)

# World-space bounds and triangle counts of the evaluated export meshes.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
by_collection = {}
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    tris = len(mesh.loop_triangles)
    total_triangles += tris
    coll_name = obj.users_collection[0].name
    by_collection[coll_name] = by_collection.get(coll_name, 0) + tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("SWAPPED_SLOTS", swapped)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("COLLECTION_COUNTS", {c.name: len([o for o in keep_objects if o.users_collection[0] == c])
                             for c in camera_coll.children})
print("EXPORTED_TRIANGLES", total_triangles, by_collection)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_MM", [round(v * 1000, 2) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "meshes", len(data.get("meshes", [])),
    "nodes", len(data.get("nodes", [])),
    "materials", [mat.get("name") for mat in data.get("materials", [])],
    "images", [(img.get("name"), img.get("mimeType")) for img in data.get("images", [])],
    "animations", len(data.get("animations", [])),
    "cameras", len(data.get("cameras", [])),
)
print("extensionsUsed", data.get("extensionsUsed", []))
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material",
        mat.get("name"),
        "baseColor", [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "metallic", round(pbr.get("metallicFactor", 1.0), 3),
        "roughness", round(pbr.get("roughnessFactor", 1.0), 3),
        "baseTex", "baseColorTexture" in pbr,
        "MRtex", "metallicRoughnessTexture" in pbr,
        "normalTex", "normalTexture" in mat,
        "ext", mat.get("extensions"),
    )
