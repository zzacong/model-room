"""Headless export of the PawnSetup collection to a viewer-friendly GLB.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]

The source .blend is opened read-only and never saved. glTF has no procedural
shaders, so in memory this script swaps the board's procedural marble-checker
material for an image-based twin wired to the textures baked by
bake_board.py (albedo + packed ORM roughness). The saved scene keeps the
procedural node graph.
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

coll = bpy.data.collections.get("PawnSetup")
if coll is None:
    raise SystemExit("PawnSetup collection is missing")

keep_objects = [obj for obj in coll.all_objects if obj.type == "MESH"]
if not keep_objects:
    raise SystemExit("PawnSetup has no mesh objects")


def load_texture(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/bake_board.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def web_board_material():
    """Image-based stand-in for Board_MarbleChecker (Cycles graph stays intact)."""
    mat = bpy.data.materials.get("Board_MarbleChecker_Web")
    if mat is None:
        mat = bpy.data.materials.new("Board_MarbleChecker_Web")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    albedo = nt.nodes.new("ShaderNodeTexImage")
    albedo.label = "Baked marble albedo"
    albedo.location = (-560, 180)
    albedo.image = load_texture("board_basecolor.png", non_color=False)
    nt.links.new(albedo.outputs["Color"], bsdf.inputs["Base Color"])

    orm = nt.nodes.new("ShaderNodeTexImage")
    orm.label = "Baked ORM (G roughness, B metallic)"
    orm.location = (-560, -180)
    orm.image = load_texture("board_orm.png", non_color=True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-240, -180)
    nt.links.new(orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    bsdf.inputs["IOR"].default_value = 1.52
    return mat


board = bpy.data.objects.get("Board")
if board is None:
    raise SystemExit("Board object is missing")
board.data.materials[0] = web_board_material()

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

# World-space bounds of the exported set, to check real-world scale at a glance.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
for obj in keep_objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    total_triangles += len(mesh.loop_triangles)
    for vertex in mesh.vertices:
        point = evaluated.matrix_world @ vertex.co
        mins = Vector(map(min, mins, point))
        maxs = Vector(map(max, maxs, point))
    evaluated.to_mesh_clear()
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECTS", [(obj.name, len(obj.data.polygons)) for obj in keep_objects])
print("EXPORTED_TRIANGLES", total_triangles)
print("BOUNDS_MIN_XYZ_M", [round(v, 4) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 4) for v in maxs])
print("SIZE_XYZ_CM", [round(v * 100, 2) for v in (maxs - mins)])

with open(out_path, "rb") as handle:
    magic, version, length = struct.unpack("<4sII", handle.read(12))
    chunk_len, chunk_type = struct.unpack("<II", handle.read(8))
    data = json.loads(handle.read(chunk_len).decode("utf-8"))
print("GLB", magic.decode("ascii"), "v", version, "bytes", length)
print(
    "meshes",
    len(data.get("meshes", [])),
    "nodes",
    [node.get("name") for node in data.get("nodes", [])],
    "materials",
    [mat.get("name") for mat in data.get("materials", [])],
    "images",
    [(img.get("name"), img.get("mimeType")) for img in data.get("images", [])],
    "animations",
    len(data.get("animations", [])),
    "extensionsUsed",
    data.get("extensionsUsed", []),
)
print("scene_roots", [data["nodes"][i].get("name") for i in data["scenes"][0]["nodes"]])
for mat in data.get("materials", []):
    pbr = mat.get("pbrMetallicRoughness", {})
    print(
        "  material",
        mat.get("name"),
        "baseColor",
        [round(c, 4) for c in pbr.get("baseColorFactor", [1, 1, 1, 1])],
        "roughness",
        round(pbr.get("roughnessFactor", 1.0), 3),
        "metallic",
        pbr.get("metallicFactor", 1.0),
        "baseTex",
        "baseColorTexture" in pbr,
        "MRtex",
        "metallicRoughnessTexture" in pbr,
        "ext",
        mat.get("extensions"),
    )
