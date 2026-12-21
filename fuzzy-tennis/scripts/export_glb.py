"""Headless export of Fuzzy Tennis to the canonical web model.glb.

Run: Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

What goes into the GLB (Y-up, metres, ball centred on the origin):
  Ball_Core   light UV sphere matching the 65.0 mm felt core
  Ball_Seam   the same 3 mm x 640 x 12 seam band mesh stored in scene.blend (with UVs)
  Ball_Fuzz   one outward-facing tapered quad (2 triangles) per saved hair curve in
              TennisBall_Fuzz, carrying the hair's root/tip fuzz_color as COLOR_0
Blender hair curves do not survive glTF, so the fuzz is baked to these ribbon cards.
Studio, lights, cameras, the procedural felt / hair / cloth shaders and the
`seam_density_mask` vertex group stay in Blender.
"""
import json
import math
import os
import struct
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

R_SKIN = 0.0325
CORE_SEG, CORE_RING = 96, 48
RIBBON_ROOT_WIDTH_FACTOR = 1.30     # ribbon width = factor * 2 * hair radius at the root
RIBBON_TIP_WIDTH_FACTOR = 0.62
SEED = 20260621

scene = bpy.context.scene
seed = int(scene.get("fuzzy_tennis_seed", SEED))

# --------------------------------------------------------------------------- read the saved hair curves
fuzz_obj = bpy.data.objects.get("TennisBall_Fuzz")
seam_obj = bpy.data.objects.get("Seam_Band")
if fuzz_obj is None or seam_obj is None:
    raise SystemExit("TennisBall_Fuzz / Seam_Band missing; run build_tennis_ball.py first")
hc = fuzz_obj.data
n_curves = len(hc.curves)
n_pts = len(hc.points)
pos = np.empty(n_pts * 3, dtype=np.float32)
hc.attributes["position"].data.foreach_get("vector", pos)
pos = pos.reshape(-1, 3).astype(np.float64)
rad = np.empty(n_pts, dtype=np.float32)
hc.attributes["radius"].data.foreach_get("value", rad)
rad = rad.astype(np.float64)
col = np.empty(n_pts * 4, dtype=np.float32)
hc.attributes["fuzz_color"].data.foreach_get("color", col)
col = col.reshape(-1, 4).astype(np.float64)
offsets = np.empty(n_curves + 1, dtype=np.int32)
hc.curve_offset_data.foreach_get("value", offsets)
starts = offsets[:-1]
ends = offsets[1:]
counts = ends - starts
if not np.all(counts == counts[0]):
    raise SystemExit("expected uniform point count per hair curve")
P = int(counts[0])
pts = pos.reshape(n_curves, P, 3)
rds = rad.reshape(n_curves, P)
cls = col.reshape(n_curves, P, 4)
print(f"[export] read {n_curves} hair curves x {P} points from scene.blend")

# --------------------------------------------------------------------------- ribbons for the fuzz
t0 = time.time()
p_root = pts[:, 0, :]
p_tip = pts[:, -1, :]
chord = p_tip - p_root
tangent = chord / np.maximum(np.linalg.norm(chord, axis=1, keepdims=True), 1e-12)
n_root = p_root / np.maximum(np.linalg.norm(p_root, axis=1, keepdims=True), 1e-12)
w_dir = np.cross(tangent, n_root)
wlen = np.linalg.norm(w_dir, axis=1, keepdims=True)
fallback = np.cross(np.array([1.0, 0.0, 0.0]), tangent)
w_dir = np.where(wlen > 1e-8, w_dir / np.maximum(wlen, 1e-12), fallback)
w_root = 2.0 * rds[:, 0] * RIBBON_ROOT_WIDTH_FACTOR
w_tip = 2.0 * rds[:, 0] * RIBBON_TIP_WIDTH_FACTOR
half_r = 0.5 * w_root[:, None] * w_dir
half_t = 0.5 * w_tip[:, None] * w_dir

verts = np.empty((n_curves, 4, 3), dtype=np.float64)
verts[:, 0, :] = p_root - half_r          # root L
verts[:, 1, :] = p_root + half_r          # root R
verts[:, 2, :] = p_tip + half_t           # tip R
verts[:, 3, :] = p_tip - half_t           # tip L
verts_flat = verts.reshape(-1, 3)
vnorm = verts_flat / np.maximum(np.linalg.norm(verts_flat, axis=1, keepdims=True), 1e-12)

vcol = np.ones((n_curves, 4, 4), dtype=np.float64)
vcol[:, 0:2, :] = cls[:, 0, None, :]      # root colour on both root vertices
vcol[:, 2:4, :] = cls[:, -1, None, :]     # tip colour on both tip vertices
vcol_flat = vcol.reshape(-1, 4)

me_f = bpy.data.meshes.new("FuzzRibbonsMesh")
nv = n_curves * 4
nf = n_curves * 2
quads = np.arange(nv, dtype=np.int32).reshape(n_curves, 4)   # rootL, rootR, tipR, tipL
me_f.from_pydata(verts_flat.tolist(), [], quads.tolist())
me_f.update(calc_edges=True)
me_f.polygons.foreach_set("use_smooth", np.ones(nf, dtype=bool))
cattr = me_f.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
cattr.data.foreach_set("color", vcol_flat.astype(np.float32).ravel())
me_f.color_attributes.active_color_index = 0
me_f.color_attributes.render_color_index = 0
try:
    me_f.normals_split_custom_set_from_vertices(vnorm.tolist())
except Exception as exc:  # pragma: no cover
    print("custom normals fallback:", exc)
print(f"[export] fuzz ribbons: {nv} verts, {nf} tris ({time.time() - t0:.1f}s)")

# --------------------------------------------------------------------------- web materials
def web_mat(name, base, rough, emission=None, emission_strength=0.0, use_vcol=False, double_sided=True):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = 0.0
    if use_vcol:
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        vc.location = (-360, 220)
        nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def hex_lin(h):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0
    return tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))


mat_fuzz = web_mat("Web_Fuzz_OpticYellow", (1.0, 1.0, 1.0), 0.78, emission=(0.80, 0.93, 0.10),
                   emission_strength=0.12, use_vcol=True, double_sided=True)
mat_seam = web_mat("Web_Seam_White", hex_lin("#ECE9DE"), 0.82, double_sided=False)
mat_core = web_mat("Web_Core_OpticFelt", hex_lin("#9DC90F"), 0.93, double_sided=False)

# --------------------------------------------------------------------------- temp export objects
exp_col = bpy.data.collections.new("WebExport")
scene.collection.children.link(exp_col)
for ob in scene.objects:
    ob.select_set(False)

# fuzz
ob_f = bpy.data.objects.new("Ball_Fuzz", me_f)
exp_col.objects.link(ob_f)
ob_f.location = (0.0, 0.0, 0.0)
me_f.materials.append(mat_fuzz)
ob_f["source"] = "TennisBall_Fuzz hair curves baked to outward-facing tapered ribbons (1 quad per strand)"
ob_f["strand_count"] = n_curves
ob_f["source_seed"] = seed
ob_f["ribbon_width_root_factor"] = RIBBON_ROOT_WIDTH_FACTOR
ob_f["ribbon_width_tip_factor"] = RIBBON_TIP_WIDTH_FACTOR

# seam
me_s = seam_obj.data.copy()
me_s.name = "SeamBandMesh"
me_s.materials.clear()
me_s.materials.append(mat_seam)
ob_s = bpy.data.objects.new("Ball_Seam", me_s)
exp_col.objects.link(ob_s)
ob_s.location = (0.0, 0.0, 0.0)
ob_s["source"] = "Seam_Band mesh copied from scene.blend"
ob_s["seam_width_m"] = float(seam_obj["seam_width_m"])

# core sphere: explicit outward-wound triangles so the exporter never triangulates quads or
# pole fans (Blender's triangulation order there varies between runs and breaks reproducibility)
def sphere_tris(seg, rings, radius):
    verts = [(0.0, 0.0, radius)]
    for i in range(1, rings):
        th = math.pi * i / rings
        for j in range(seg):
            ph = 2.0 * math.pi * j / seg
            verts.append((radius * math.sin(th) * math.cos(ph),
                          radius * math.sin(th) * math.sin(ph),
                          radius * math.cos(th)))
    verts.append((0.0, 0.0, -radius))
    bot = len(verts) - 1
    tris = []
    for j in range(seg):
        tris.append((0, 1 + j, 1 + (j + 1) % seg))
    for i in range(1, rings - 1):
        a0 = 1 + (i - 1) * seg
        b0 = 1 + i * seg
        for j in range(seg):
            j2 = (j + 1) % seg
            tris.append((a0 + j, b0 + j, b0 + j2))
            tris.append((a0 + j, b0 + j2, a0 + j2))
    l0 = 1 + (rings - 2) * seg
    for j in range(seg):
        tris.append((bot, l0 + (j + 1) % seg, l0 + j))
    va = np.array(verts, dtype=np.float64)
    oriented = []
    for (a, b, c) in tris:
        if float(np.cross(va[b] - va[a], va[c] - va[a]) @ ((va[a] + va[b] + va[c]) / 3.0)) < 0.0:
            b, c = c, b
        oriented.append((a, b, c))
    return verts, oriented


core_verts, core_tris = sphere_tris(CORE_SEG, CORE_RING, R_SKIN)
me_c = bpy.data.meshes.new("FeltCoreMesh")
me_c.from_pydata(core_verts, [], core_tris)
me_c.update(calc_edges=True)
me_c.polygons.foreach_set("use_smooth", np.ones(len(me_c.polygons), dtype=bool))
me_c.materials.append(mat_core)
ob_c = bpy.data.objects.new("Ball_Core", me_c)
exp_col.objects.link(ob_c)
ob_c.location = (0.0, 0.0, 0.0)

export_objs = [ob_c, ob_s, ob_f]
for ob in export_objs:
    ob.select_set(True)
bpy.context.view_layer.objects.active = ob_f

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=False,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=True,
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_vertex_color="MATERIAL",
    export_all_vertex_colors=False,
    export_active_vertex_color_when_no_material=False,
    export_skins=False,
    export_morph=False,
    export_image_format="AUTO",
)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))

# --------------------------------------------------------------------------- read the GLB back
with open(out_path, "rb") as fh:
    blob = fh.read()
magic, version, length = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
assert magic == b"glTF" and version == 2 and length == len(blob), "bad GLB header"
assert bin_type == 0x004E4942, "missing BIN chunk"

acc = doc["accessors"]
meshes = doc.get("meshes", [])
nodes = doc.get("nodes", [])
materials = doc.get("materials", [])
views = doc.get("bufferViews", [])
summary = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": len(blob),
    "header": {"magic": "glTF", "version": version, "declared_length": length},
    "asset": doc.get("asset", {}),
    "extensions_used": doc.get("extensionsUsed", []),
    "extensions_required": doc.get("extensionsRequired", []),
    "counts": {
        "nodes": len(nodes), "meshes": len(meshes), "materials": len(materials),
        "textures": len(doc.get("textures", [])), "images": len(doc.get("images", [])),
        "samplers": len(doc.get("samplers", [])), "animations": len(doc.get("animations", [])),
        "skins": len(doc.get("skins", [])), "cameras": len(doc.get("cameras", [])),
    },
    "nodes": [{"name": n.get("name"), "mesh": n.get("mesh"), "extras": n.get("extras", {})} for n in nodes],
    "materials": [],
    "meshes": [],
}
total_tris = 0
total_verts = 0
gmin = np.array([np.inf] * 3)
gmax = np.array([-np.inf] * 3)
prim_index = 0
prim_info = {}
for mesh in meshes:
    mrec = {"name": mesh.get("name"), "primitives": []}
    for prim in mesh["primitives"]:
        pos_acc = acc[prim["attributes"]["POSITION"]]
        idx_acc = acc[prim["indices"]]
        tris = idx_acc["count"] // 3
        total_tris += tris
        total_verts += pos_acc["count"]
        gmin = np.minimum(gmin, np.array(pos_acc["min"]))
        gmax = np.maximum(gmax, np.array(pos_acc["max"]))
        attrs = {}
        for k, v in prim["attributes"].items():
            a = acc[v]
            attrs[k] = {"accessor": v, "componentType": a["componentType"], "type": a["type"],
                        "normalized": a.get("normalized", False), "count": a["count"]}
        prec = {"name": mesh.get("name"), "triangles": tris, "index_count": idx_acc["count"],
                "vertices": pos_acc["count"], "material": prim.get("material"),
                "material_name": materials[prim["material"]]["name"] if "material" in prim else None,
                "mode": prim.get("mode", 4), "attributes": attrs,
                "position_min": pos_acc.get("min"), "position_max": pos_acc.get("max"),
                "index_component_type": idx_acc["componentType"]}
        mrec["primitives"].append(prec)
        prim_info[prim_index] = prec
        prim_index += 1
    summary["meshes"].append(mrec)

for mat in materials:
    pbr = mat.get("pbrMetallicRoughness", {})
    summary["materials"].append({
        "name": mat.get("name"),
        "doubleSided": mat.get("doubleSided", False),
        "baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
        "metallicFactor": pbr.get("metallicFactor", 1.0),
        "roughnessFactor": pbr.get("roughnessFactor", 1.0),
        "emissiveFactor": mat.get("emissiveFactor", [0, 0, 0]),
        "has_baseColorTexture": "baseColorTexture" in pbr,
        "has_normalTexture": "normalTexture" in mat,
        "has_emissiveTexture": "emissiveTexture" in mat,
        "alphaMode": mat.get("alphaMode", "OPAQUE"),
        "extensions": list(mat.get("extensions", {}).keys()),
    })

# COLOR_0 sanity check for the fuzz mesh
fuzz_col_stats = {}
for mrec in summary["meshes"]:
    if mrec["name"] in ("FuzzRibbonsMesh", "Ball_Fuzz"):
        for prec in mrec["primitives"]:
            if "COLOR_0" in prec["attributes"]:
                ai = prec["attributes"]["COLOR_0"]["accessor"]
                a = acc[ai]
                bv = views[a["bufferView"]]
                start = 20 + json_len + 8 + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
                comps = {"VEC3": 3, "VEC4": 4}[a["type"]]
                if a["componentType"] == 5123:
                    arr = np.frombuffer(blob, dtype="<u2", count=a["count"] * comps, offset=start).astype(np.float64) / 65535.0
                elif a["componentType"] == 5126:
                    arr = np.frombuffer(blob, dtype="<f4", count=a["count"] * comps, offset=start).astype(np.float64)
                else:
                    arr = np.zeros((a["count"], comps))
                arr = arr.reshape(-1, comps)
                rgb = arr[:, :3]
                fuzz_col_stats = {
                    "accessor_type": a["type"], "componentType": a["componentType"],
                    "normalized": a.get("normalized", False), "count": a["count"],
                    "mean_linear_rgb": [round(float(v), 4) for v in rgb.mean(axis=0)],
                    "min_linear_rgb": [round(float(v), 4) for v in rgb.min(axis=0)],
                    "max_linear_rgb": [round(float(v), 4) for v in rgb.max(axis=0)],
                    "unique_colors_rounded_5dp": int(len(np.unique(np.round(rgb, 5), axis=0))),
                }

summary["totals"] = {"triangles": total_tris, "vertices": total_verts, "primitives": prim_index}
summary["bounds_yup_m"] = {"min": [round(float(v), 6) for v in gmin], "max": [round(float(v), 6) for v in gmax],
                           "size": [round(float(v), 6) for v in (gmax - gmin)]}
summary["fuzz_color_attribute"] = fuzz_col_stats
summary["bin_chunk_bytes"] = bin_len
summary["json_chunk_bytes"] = json_len

with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(summary, fh, indent=2)

print("GLB", "v", version, "bytes", len(blob), "json", json_len, "bin", bin_len)
print("GLB nodes", [n["name"] for n in summary["nodes"]])
print("GLB meshes", [(m["name"], sum(p["triangles"] for p in m["primitives"]), m["primitives"][0]["attributes"].keys()) for m in summary["meshes"]])
print("GLB materials", [(m["name"], m["doubleSided"], [round(v, 3) for v in m["baseColorFactor"]], [round(v, 3) for v in m["emissiveFactor"]]) for m in summary["materials"]])
print("GLB totals", summary["totals"])
print("GLB bounds y-up m", summary["bounds_yup_m"])
print("GLB fuzz COLOR_0", fuzz_col_stats)
print("GLB extensions", summary["extensions_used"], "images", len(doc.get("images", [])), "animations", len(doc.get("animations", [])), "cameras", len(doc.get("cameras", [])))
print("NOTE scene.blend was not modified or saved")
