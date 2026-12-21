"""Headless export of the SpiralStaircase collection tree to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `SpiralStaircase` tree (Treads, Structure, Handrail) is exported; the
studio sweep, lights and cameras stay in Blender. In memory, the two oak
materials are rebuilt as plain glTF-friendly twins with explicit factors
(`Oak_Treads`: untinted; `Oak_Handrail`: hand-rubbed darker tint, glossier
roughness) so the packed oak albedo / ORM / normal maps and the handrail tint
survive export as standard metallic-roughness PBR.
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

stair = bpy.data.collections.get("SpiralStaircase")
if stair is None:
    raise SystemExit("SpiralStaircase collection is missing")

keep_objects = [obj for obj in stair.all_objects if obj.type == "MESH"]
if len(keep_objects) != 75:
    raise SystemExit(f"expected 75 staircase meshes (24 treads + 24 brackets + 2 structure + rail + 24 balusters), found {len(keep_objects)}")


def load_texture(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.name = os.path.splitext(filename)[0]
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def oak_web_material(name, src_name, base_tint, roughness_factor, normal_strength):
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
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.5

    base_tex = nt.nodes.new("ShaderNodeTexImage")
    base_tex.label = "Oak albedo"
    base_tex.location = (-620, 260)
    base_tex.image = load_texture("oak_basecolor.png", non_color=False)
    if tuple(base_tint) != (1.0, 1.0, 1.0, 1.0):
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*base_tint, 1.0)
        mix.location = (-320, 260)
        nt.links.new(base_tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        nt.links.new(base_tex.outputs["Color"], bsdf.inputs["Base Color"])

    orm_tex = nt.nodes.new("ShaderNodeTexImage")
    orm_tex.label = "Oak ORM (G roughness, B metallic)"
    orm_tex.location = (-620, -40)
    orm_tex.image = load_texture("oak_orm.png", non_color=True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-320, -40)
    nt.links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
    if roughness_factor != 1.0:
        rough = nt.nodes.new("ShaderNodeMath")
        rough.operation = "MULTIPLY"
        rough.inputs[1].default_value = roughness_factor
        rough.location = (-110, -40)
        nt.links.new(sep.outputs["Green"], rough.inputs[0])
        nt.links.new(rough.outputs["Value"], bsdf.inputs["Roughness"])
    else:
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    normal_tex = nt.nodes.new("ShaderNodeTexImage")
    normal_tex.label = "Oak grain relief"
    normal_tex.location = (-620, -340)
    normal_tex.image = load_texture("oak_normal.png", non_color=True)
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.location = (-320, -340)
    nmap.inputs["Strength"].default_value = normal_strength
    nt.links.new(normal_tex.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


web_treads = oak_web_material("Oak_Treads", "Oak_Treads", (1.0, 1.0, 1.0), 1.0, 0.55)
web_rail = oak_web_material("Oak_Handrail", "Oak_Handrail", (0.84, 0.76, 0.68), 0.82, 0.45)
treads_proc = bpy.data.materials.get("Oak_Treads_Proc")
rail_proc = bpy.data.materials.get("Oak_Handrail_Proc")
swapped = {"treads": 0, "rail": 0}
for obj in keep_objects:
    for slot in obj.material_slots:
        if slot.material == treads_proc:
            slot.material = web_treads
            swapped["treads"] += 1
        elif slot.material == rail_proc:
            slot.material = web_rail
            swapped["rail"] += 1

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Tread_01"]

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
    export_tangents=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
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
    by_collection[obj.users_collection[0].name] = by_collection.get(obj.users_collection[0].name, 0) + tris
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()

print("SWAPPED_SLOTS", swapped)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects))
print("COLLECTION_COUNTS", {c.name: len([o for o in keep_objects if o.users_collection[0] == c]) for c in stair.children})
print("EXPORTED_TRIANGLES", total_triangles, by_collection)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 4) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "nodes", len(data.get("nodes", [])),
    "meshes", len(data.get("meshes", [])),
    "materials", [mat.get("name") for mat in data.get("materials", [])],
    "images", [(img.get("name"), img.get("mimeType")) for img in data.get("images", [])],
    "textures", len(data.get("textures", [])),
    "animations", len(data.get("animations", [])),
    "cameras", len(data.get("cameras", [])),
    "skins", len(data.get("skins", [])),
)
print("extensionsUsed", data.get("extensionsUsed", []), "extensionsRequired", data.get("extensionsRequired", []))
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]][:6], "...")
node_names = sorted(n.get("name", "?") for n in data.get("nodes", []))
print("node_prefix_counts", {p: len([n for n in node_names if n.startswith(p)]) for p in ("Tread_", "Structure_Bracket_", "Baluster_", "Handrail_", "Structure_Column", "Structure_BasePlate")})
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
        "normalScale", round(mat.get("normalTexture", {}).get("scale", 1.0), 3),
        "ext", mat.get("extensions"),
    )
