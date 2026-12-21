"""Headless export of the NeonSign collection tree to a viewer-friendly GLB.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

Only the `NeonSign` tree (Sign, Brackets, Power, Wall) is exported; studio
lights, world and cameras stay in Blender.

glTF cannot carry procedural shader graphs, so in memory this script swaps the
procedural `Brick_Wall` / `Brick_Edge` materials for image-based twins wired to
the maps produced by scripts/make_textures.py, and dials the emissive
strengths down to HDR levels that suit the web bloom pass.  The saved .blend
keeps the procedural graphs.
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

# Emissive tuning for Model Room (scene.blend keeps stronger Cycles values).
WEB_NEON_EMISSION_STRENGTH = 7.5
WEB_LED_EMISSION_STRENGTH = 4.0
WEB_WALL_EMISSION_STRENGTH = 1.05

scene = bpy.context.scene
view_layer = bpy.context.view_layer

sign_coll = bpy.data.collections.get("NeonSign")
if sign_coll is None:
    raise SystemExit("NeonSign collection is missing")

keep_objects = list(sign_coll.all_objects)
for name in ("Wall_Bricks", "Neon_OPEN", "PowerBox_Body", "PowerBox_LabelPlate", "Cable_HV", "PowerBox_GlandTop"):
    if bpy.data.objects.get(name) is None:
        raise SystemExit(f"expected object {name} is missing")
if not any(o.name.startswith("Bracket_") for o in keep_objects):
    raise SystemExit("no bracket objects found")


def load_texture(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    if not os.path.exists(path):
        raise SystemExit(f"Missing texture {path}; run scripts/make_textures.py first")
    image = bpy.data.images.load(path, check_existing=True)
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def emission_strength(mat_name, strength):
    mat = bpy.data.materials.get(mat_name)
    if mat is None or not mat.use_nodes:
        raise SystemExit(f"material {mat_name} is missing")
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Emission Strength"].default_value = strength
    return bsdf


emission_strength("Neon_Pink", WEB_NEON_EMISSION_STRENGTH)
emission_strength("LED_Green", WEB_LED_EMISSION_STRENGTH)


def flatten_label_for_web(mat_name, value):
    """Brushed label: drop the procedural roughness streak for glTF and keep it
    from mirroring the room environment so the engraved ink stays readable."""
    mat = bpy.data.materials.get(mat_name)
    if mat is None or not mat.use_nodes:
        return
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for link in list(mat.node_tree.links):
        if link.to_socket == bsdf.inputs["Roughness"]:
            mat.node_tree.links.remove(link)
    bsdf.inputs["Roughness"].default_value = value
    bsdf.inputs["Base Color"].default_value = (0.46, 0.47, 0.50, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.85


flatten_label_for_web("Metal_Label", 0.33)


def gltf_output_group():
    """Group node the Blender glTF exporter recognises as the occlusion output."""
    name = "glTF Material Output"
    ng = bpy.data.node_groups.get(name)
    if ng is None:
        ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
        ng.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    return ng


def web_brick_material():
    mat = bpy.data.materials.new("Brick_Wall")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 40)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (140, 40)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["IOR"].default_value = 1.45
    bsdf.inputs["Metallic"].default_value = 0.0

    base = nt.nodes.new("ShaderNodeTexImage")
    base.label = "Base colour (spill pre-lit)"
    base.location = (-620, 300)
    base.image = load_texture("brick_basecolor.jpg", non_color=False)
    nt.links.new(base.outputs["Color"], bsdf.inputs["Base Color"])

    emissive = nt.nodes.new("ShaderNodeTexImage")
    emissive.label = "Emissive neon spill"
    emissive.location = (-620, 40)
    emissive.image = load_texture("brick_emissive.jpg", non_color=False)
    nt.links.new(emissive.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = WEB_WALL_EMISSION_STRENGTH

    orm = nt.nodes.new("ShaderNodeTexImage")
    orm.label = "ORM (R occlusion, G roughness, B metallic)"
    orm.location = (-620, -220)
    orm.image = load_texture("brick_orm.jpg", non_color=True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.mode = "RGB"
    sep.location = (-300, -220)
    nt.links.new(orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    occ = nt.nodes.new("ShaderNodeGroup")
    occ.node_tree = gltf_output_group()
    occ.location = (140, -260)
    nt.links.new(sep.outputs["Red"], occ.inputs["Occlusion"])

    normal_tex = nt.nodes.new("ShaderNodeTexImage")
    normal_tex.label = "Normal map"
    normal_tex.location = (-620, -520)
    normal_tex.image = load_texture("brick_normal.jpg", non_color=True)
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.location = (-300, -520)
    nmap.inputs["Strength"].default_value = 1.0
    nt.links.new(normal_tex.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def web_edge_material():
    mat = bpy.data.materials.new("Brick_Edge")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (20, 0)
    bsdf.inputs["Base Color"].default_value = (0.008, 0.007, 0.007, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.1
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# Swap procedural wall materials for web twins, in memory only.
wall_obj = bpy.data.objects["Wall_Bricks"]
old_wall = bpy.data.materials.get("Brick_Wall")
old_edge = bpy.data.materials.get("Brick_Edge")
if old_wall is None or old_edge is None:
    raise SystemExit("procedural brick materials are missing from scene.blend")
if old_wall.name == "Brick_Wall_Proc":
    raise SystemExit("export_glb.py is meant to run on the saved procedural scene.blend")
old_wall.name = "Brick_Wall_Proc"
old_edge.name = "Brick_Edge_Proc"
web_wall = web_brick_material()
web_edge = web_edge_material()
swapped = 0
for slot in wall_obj.material_slots:
    if slot.material == old_wall:
        slot.material = web_wall
        swapped += 1
    elif slot.material == old_edge:
        slot.material = web_edge
        swapped += 1
if swapped != 2:
    raise SystemExit(f"expected 2 wall material slots, swapped {swapped}")

for obj in scene.objects:
    obj.select_set(False)
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.hide_render = False
for obj in keep_objects:
    obj.select_set(True)
view_layer.objects.active = bpy.data.objects["Wall_Bricks"]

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
    export_image_format="AUTO",
)

# World-space bounds and triangle counts of the evaluated export objects.
view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
mins = Vector((float("inf"),) * 3)
maxs = Vector((float("-inf"),) * 3)
total_triangles = 0
by_collection = {}
geom_objects = [o for o in keep_objects if o.type in {"MESH", "CURVE"}]
for obj in geom_objects:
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

print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))
print("OBJECT_COUNT", len(keep_objects), "BY_TYPE", {t: len([o for o in keep_objects if o.type == t]) for t in sorted({o.type for o in keep_objects})})
print("COLLECTION_COUNTS", {c.name: len([o for o in keep_objects if o.users_collection[0] == c and o.type != "EMPTY"]) for c in sign_coll.children})
print("EXPORTED_TRIANGLES", total_triangles, by_collection)
print("BOUNDS_MIN_XYZ_M", [round(v, 5) for v in mins])
print("BOUNDS_MAX_XYZ_M", [round(v, 5) for v in maxs])
print("SIZE_XYZ_M", [round(v, 3) for v in (maxs - mins)])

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
    "textures", len(data.get("textures", [])),
    "animations", len(data.get("animations", [])),
    "cameras", len(data.get("cameras", [])),
    "skins", len(data.get("skins", [])),
    "lights", len(data.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])),
)
print("extensionsUsed", data.get("extensionsUsed", []))
print("extensionsRequired", data.get("extensionsRequired", []))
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
        "occTex", "occlusionTexture" in mat,
        "normalTex", "normalTexture" in mat,
        "emissiveTex", "emissiveTexture" in mat,
        "emissive", [round(c, 4) for c in mat.get("emissiveFactor", [0, 0, 0])],
        "ext", mat.get("extensions"),
    )

mats_by_name = {m.get("name"): m for m in data.get("materials", [])}
neon_mesh = next((m for m in data["meshes"] if m["name"] == "Neon_OPEN_Curve"), None)
if neon_mesh is not None:
    prim = neon_mesh["primitives"][0]
    emat = data["materials"][prim["material"]]
    print(
        "NEON_PRIMITIVE", "material", emat["name"],
        "emissive", [round(c, 4) for c in emat.get("emissiveFactor", [0, 0, 0])],
        "ext", emat.get("extensions"),
        "tris", data["accessors"][prim["indices"]]["count"] // 3,
    )
else:
    print("NEON_PRIMITIVE MISSING")
