"""Export the web-friendly hero beach bar from scene.blend to model.glb.

The Cycles master keeps every Poly Haven cliff, tree and scatter instance, which
is far too heavy for a browser. This exporter keeps the hero bar, nearby palms,
beach props, lagoon, foam, sand and horizon details, replaces the procedural
shaders that glTF cannot express with flat Principled materials, converts curve
props to meshes in memory, and leaves the 13M-polygon headland scatter, bar
planters and dune-grass cards behind. scene.blend is never saved.

Run from anywhere:
    /Applications/Blender.app/Contents/MacOS/Blender -b scene.blend \
        --python scripts/export_web.py -- [output.glb]
"""
from __future__ import annotations

import json
import os
import struct
import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
OUT = Path(args[0]).resolve() if args else ROOT / "model.glb"

KEEP = [
    "00a_Terrain",
    "00b_Ocean",
    "01_Beach_Props",
    "02_Palapa_Bar",
    "04_Palms",
    "05_Seascape_Details",
]
SKIP_OBJECTS = {"Ocean_Far"}

# Procedural Cycles materials that glTF cannot represent, with flat or glossy
# Principled fallbacks. Colours are linear RGB, matching the Blender scene.
FALLBACKS = {
    "PH_Water_Turquoise_Lagoon": dict(
        color=(0.008, 0.15, 0.21), roughness=0.18, emission=(0.003, 0.028, 0.040), emission_strength=0.65
    ),
    "PH_PalmLeaf_DeepGreen": dict(color=(0.018, 0.080, 0.016), roughness=0.58),
    "PH_PalmLeaf_MidGreen": dict(color=(0.040, 0.165, 0.033), roughness=0.54),
    "PH_PalmLeaf_Sunlit": dict(color=(0.105, 0.265, 0.050), roughness=0.52),
    "PH_PalmLeaf_Dried": dict(color=(0.215, 0.135, 0.040), roughness=0.72),
    "Hammock_WovenStripes": dict(color=(0.80, 0.64, 0.40), roughness=0.86),
    "Hammock_PillowFabric": dict(color=(0.72, 0.17, 0.085), roughness=0.86),
    "Starfish_Coral": dict(color=(0.48, 0.12, 0.040), roughness=0.64),
    "Surfboard_01_LagoonTeal_Resin": dict(color=(0.012, 0.285, 0.31), roughness=0.2, coat=0.7),
    "Surfboard_02_PapayaCoral_Resin": dict(color=(0.83, 0.20, 0.075), roughness=0.2, coat=0.7),
    "Surfboard_03_Sunshine_Resin": dict(color=(0.92, 0.56, 0.045), roughness=0.2, coat=0.7),
    "Towel_RetroStripes": dict(color=(0.82, 0.56, 0.12), roughness=0.86),
}

t0 = time.time()
scene = bpy.context.scene
view_layer = bpy.context.view_layer


def make_fallback(base_name: str, spec: dict) -> None:
    for mat in list(bpy.data.materials):
        if mat.name != base_name and not mat.name.startswith(base_name + "."):
            continue
        mat.use_nodes = True
        mat.use_backface_culling = base_name != "PH_Water_Turquoise_Lagoon"
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (260, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (0, 0)
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        def put(name, value):
            if name in bsdf.inputs:
                bsdf.inputs[name].default_value = value

        r, g, b = spec["color"]
        put("Base Color", (r, g, b, 1.0))
        put("Roughness", spec.get("roughness", 0.6))
        put("Metallic", spec.get("metallic", 0.0))
        put("IOR", 1.45)
        put("Alpha", 1.0)
        put("Coat Weight", spec.get("coat", 0.0))
        put("Coat Roughness", 0.05)
        if "emission" in spec:
            er, eg, eb = spec["emission"]
            put("Emission Color", (er, eg, eb, 1.0))
            put("Emission Strength", spec.get("emission_strength", 1.0))
        mat.diffuse_color = (r, g, b, 1.0)
        print("fallback material", mat.name, flush=True)


def apply_sand_texture() -> None:
    """The Cycles sand uses object-space noise, so its mesh has no UVs and glTF
    samples its texture at a single point. Project world-space UVs and wire a
    simple PBR material so the beach reads as sand from every angle."""
    terrain = bpy.data.objects.get("Sand_Terrain")
    if terrain is None or terrain.type != "MESH":
        print("sand terrain not found; leaving its material untouched", flush=True)
        return
    mesh = terrain.data
    uv_layer = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
    matrix = terrain.matrix_world
    tile = 9.0
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            world = matrix @ mesh.vertices[mesh.loops[loop_index].vertex_index].co
            uv_layer.data[loop_index].uv = (world.x / tile, world.y / tile)

    texture_path = ROOT / "assets" / "textures" / "sand_01" / "sand_01_diff_4k.jpg"
    if not texture_path.exists():
        print("sand texture missing:", texture_path, flush=True)
        return
    image = bpy.data.images.load(str(texture_path), check_existing=True)
    for mat in list(bpy.data.materials):
        if mat.name != "PH_Sand_01_Dry_to_Wet" and not mat.name.startswith("PH_Sand_01_Dry_to_Wet."):
            continue
        mat.use_nodes = True
        mat.use_backface_culling = False
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (420, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (80, 0)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-260, 60)
        tex.image = image
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.84
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.35
        print("sand material wired to UVs:", mat.name, flush=True)


def prune_unresolved_texture_refs(glb_path: Path) -> None:
    """Drop material texture links whose image failed Blender's WebP encode."""
    data = glb_path.read_bytes()
    json_len, _ = struct.unpack_from("<II", data, 12)
    doc = json.loads(data[20 : 20 + json_len])
    images = doc.get("images", [])
    textures = doc.get("textures", [])

    def source_of(texture):
        if "source" in texture:
            return texture["source"]
        return (texture.get("extensions") or {}).get("EXT_texture_webp", {}).get("source")

    def valid(index):
        if not isinstance(index, int) or not 0 <= index < len(textures):
            return False
        source = source_of(textures[index])
        return isinstance(source, int) and 0 <= source < len(images)

    removed = []

    def prune(value, path):
        if isinstance(value, dict):
            if isinstance(value.get("index"), int) and not valid(value["index"]):
                removed.append((path, value["index"]))
                return True
            for key in list(value.keys()):
                if prune(value[key], f"{path}/{key}"):
                    del value[key]
        elif isinstance(value, list):
            for index, item in enumerate(value):
                prune(item, f"{path}[{index}]")
        return False

    for material in doc.get("materials", []):
        prune(material, material.get("name", "material"))

    if not removed:
        return
    new_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - len(new_json) % 4) % 4)
    rest = data[20 + json_len :]
    out = bytearray(data[:12] + struct.pack("<II", len(new_json), 0x4E4F534A) + new_json + rest)
    struct.pack_into("<I", out, 8, len(out))
    glb_path.write_bytes(out)
    print("pruned unresolved texture links:", removed, flush=True)


def collect_geometry():
    objs = []
    for cname in KEEP:
        coll = bpy.data.collections.get(cname)
        if coll is None:
            print("missing collection", cname, flush=True)
            continue
        for obj in coll.objects:
            if obj.name in SKIP_OBJECTS:
                continue
            if obj.type in {"MESH", "EMPTY"} and not obj.hide_render and not obj.hide_get():
                objs.append(obj)
    return objs


for base_name, spec in FALLBACKS.items():
    make_fallback(base_name, spec)
apply_sand_texture()

for obj in view_layer.objects:
    obj.select_set(False)

# Curve and surface props (hammock tassels, lighting cables, sign hangers) are
# converted in this session; scene.blend itself is never saved.
curves = []
for cname in KEEP:
    coll = bpy.data.collections.get(cname)
    if coll is not None:
        curves.extend(o for o in coll.objects if o.type in {"CURVE", "SURFACE", "FONT"})

print(f"converting {len(curves)} curve/surface objects to meshes", flush=True)
for obj in curves:
    try:
        view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)
    except Exception as exc:  # noqa: BLE001
        print("  skipped", obj.name, repr(exc), flush=True)

export_objs = collect_geometry()
for obj in view_layer.objects:
    obj.select_set(False)
for obj in export_objs:
    try:
        obj.hide_set(False)
    except Exception:  # noqa: BLE001
        pass
    obj.select_set(True)
view_layer.objects.active = next((o for o in export_objs if o.type == "MESH"), None)

nverts = sum(len(o.data.vertices) for o in export_objs if o.type == "MESH")
npolys = sum(len(o.data.polygons) for o in export_objs if o.type == "MESH")
print(f"exporting {len(export_objs)} objects, {nverts} verts, {npolys} polys -> {OUT}", flush=True)

bpy.ops.export_scene.gltf(
    filepath=str(OUT),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_image_format="WEBP",
    export_image_quality=78,
    export_cameras=False,
    export_lights=False,
    export_animations=False,
    export_skins=False,
    export_morph=False,
    export_extras=False,
    export_shared_accessors=True,
)
prune_unresolved_texture_refs(OUT)
print(f"EXPORTED {OUT} {os.path.getsize(OUT) / 1e6:.1f} MB in {time.time() - t0:.1f}s", flush=True)
