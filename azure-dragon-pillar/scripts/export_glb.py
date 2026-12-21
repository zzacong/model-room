"""Export Azure Dragon Pillar to a viewer-friendly GLB and verify the written file.

Run:  Blender -b scene.blend --python scripts/export_glb.py -- [output.glb]
The source .blend is opened read-only and never saved.

What is exported
----------------
* the single root empty `AzureDragonPillar` with every static surface mesh in
  the `AzureDragonPillar` collection (jade base + cloud scrolls, pillar, 52
  dragon body segments, head, horns, whiskers, mane, tail, four legs, pearl
  core + halo, four censers);
* `Gold_Ingots`: the 50 live Geometry Nodes ingot instances realised in memory
  as one flat-shaded snapshot mesh (the live modifier stays in scene.blend);
* `Smoke_Wisp_01..04`: the live particle smoke puffs at frame 1, realised in
  memory as four low-poly, opaque, slightly emissive pale blue-grey wisp
  meshes standing in for the Cycles soft-particle smoke;
* ONE animation clip `Pearl_Pulse_72f` (24 fps, frames 1..73 sampled LINEAR,
  72 intervals = 3.0 s, first sample == last sample) carrying the scale pulse
  of `Pearl_Halo` and `Pearl_Core`. The pearl emission fcurve and keyed pearl
  point light stay in scene.blend (glTF cannot animate emission strength).

Studio lights, cameras, the world and prototype collections are not exported.
Triangle counts: blend total = static surface meshes + 50 ingot instances +
live smoke particle instances at frame 1; GLB total must be identical.
"""
import json
import math
import os
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIP_NAME = "Pearl_Pulse_72f"
F0, F1 = 1, 73
FPS = 24.0
SMOKE_REF_FRAME = 1
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = os.path.abspath(args[0]) if args else os.path.join(ROOT, "model.glb")

scene = bpy.context.scene
view_layer = bpy.context.view_layer
scene.frame_set(SMOKE_REF_FRAME)
view_layer.update()

coll = bpy.data.collections.get("AzureDragonPillar")
if coll is None:
    raise SystemExit("AzureDragonPillar collection missing")
root = bpy.data.objects.get("AzureDragonPillar")
if root is None or root.type != "EMPTY":
    raise SystemExit("AzureDragonPillar root empty missing")
keep_objects = list(coll.all_objects)
if any(o.type not in ("MESH", "EMPTY") for o in keep_objects):
    raise SystemExit(f"unexpected object types in diorama: {[(o.name, o.type) for o in keep_objects]}")
empties = [o for o in keep_objects if o.type == "EMPTY"]
if [o.name for o in empties] != ["AzureDragonPillar"] or len(empties) != 1:
    raise SystemExit(f"expected a single root empty, found {[o.name for o in empties]}")

emitters = sorted((o for o in keep_objects if o.name.startswith("Smoke_Emitter_")), key=lambda o: o.name)
if len(emitters) != 4:
    raise SystemExit(f"expected 4 Smoke_Emitter objects, found {len(emitters)}")
emitter_names = [e.name for e in emitters]
for o in keep_objects:
    if o.parent is not root and o is not root:
        raise SystemExit(f"{o.name} is not parented to the root empty")

dg = bpy.context.evaluated_depsgraph_get()
dg.update()


def mesh_tris(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def eval_tris(obj):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


# --------------------------------------------------------------------------- blend triangle census
static_objects = [o for o in keep_objects if o.type == "MESH"
                  and not o.name.startswith("Smoke_Emitter_") and o.name != "Gold_Ingots"]
static_tris = {o.name: eval_tris(o) for o in static_objects}

ingot_rows = []
for inst in dg.object_instances:
    if inst.is_instance and inst.parent is not None and inst.parent.original.name == "Gold_Ingots":
        ingot_rows.append((inst.object.data, inst.matrix_world.copy()))
ingot_rows.sort(key=lambda r: (round(r[1].translation.x, 5), round(r[1].translation.y, 5), round(r[1].translation.z, 5)))
if len(ingot_rows) != 50:
    raise SystemExit(f"expected 50 realised ingot instances, found {len(ingot_rows)}")
ingot_tris = sum(mesh_tris(me) for me, _ in ingot_rows)
if len({me.name for me, _ in ingot_rows}) != 1:
    raise SystemExit("ingot instances do not share one prototype mesh")

smoke_rows = []          # (emitter name, proto mesh, matrix)
smoke_tris_by_emitter = {}
for em in emitters:
    ev = em.evaluated_get(dg)
    psys = ev.particle_systems[0]
    protos = sorted((o for o in psys.settings.instance_collection.objects if o.type == "MESH"), key=lambda o: o.name)
    alive = [p for p in psys.particles if p.alive_state == "ALIVE"]
    tris = 0
    for i, p in enumerate(alive):
        proto = protos[i % len(protos)]
        M = (Matrix.Translation(p.location) @ p.rotation.to_matrix().to_4x4()
             @ Matrix.Diagonal((p.size, p.size, p.size, 1.0)))
        smoke_rows.append((em.name, proto.data, M))
        tris += mesh_tris(proto.data)
    smoke_tris_by_emitter[em.name] = tris
smoke_tris = sum(smoke_tris_by_emitter.values())
smoke_count = len(smoke_rows)

blend_total = sum(static_tris.values()) + ingot_tris + smoke_tris
blend_breakdown = dict(sorted(static_tris.items()))
blend_breakdown["Gold_Ingots (50 instances)"] = ingot_tris
for k, v in sorted(smoke_tris_by_emitter.items()):
    blend_breakdown[f"{k} (particles)"] = v
print(f"BLEND CENSUS static {sum(static_tris.values())} + ingots {ingot_tris} + smoke {smoke_tris} "
      f"({smoke_count} puffs) = {blend_total} tris")

# --------------------------------------------------------------------------- realise snapshots in memory
export_coll = bpy.data.collections.new("Export_Realized")
scene.collection.children.link(export_coll)


def realised_mesh(name, rows, mat_for_proto, smooth=False):
    """Merge (proto_mesh, world_matrix) rows into one world-space flat mesh."""
    verts, faces, face_mat, mats = [], [], [], []
    for proto_me, M in rows:
        base = len(verts)
        for v in proto_me.vertices:
            p = M @ v.co
            verts.append((p.x, p.y, p.z))
        for poly in proto_me.polygons:
            mname = mat_for_proto[proto_me.materials[poly.material_index].name]
            if mname not in mats:
                mats.append(mname)
            faces.append(tuple(base + i for i in poly.vertices))
            face_mat.append(mats.index(mname))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for mname in mats:
        me.materials.append(bpy.data.materials[mname])
    for poly, mi in zip(me.polygons, face_mat):
        poly.material_index = mi
        poly.use_smooth = smooth
    me.update()
    obj = bpy.data.objects.new(name, me)
    export_coll.objects.link(obj)
    obj.parent = root
    return obj


# ingots keep their two gold materials
gold_obj = realised_mesh("Gold_Ingots_Realized", ingot_rows, {"Gold_Ingot": "Gold_Ingot", "Gold_Ingot_Deep": "Gold_Ingot_Deep"})
# smoke puffs collapse onto the single opaque web material
smoke_obj_by_emitter = {}
for k, em in enumerate(emitters, start=1):
    rows = [(me, M) for (ename, me, M) in smoke_rows if ename == em.name]
    obj = realised_mesh(f"Smoke_Wisp_{k:02d}", rows, {m: "Smoke_Web" for m in
                                                      ("Smoke_Wisp", "Smoke_Wisp_Dense")})
    smoke_obj_by_emitter[em.name] = obj

# remove live scatter emitters + GN scatter object from memory so names are free for snapshots
for em in emitters:
    old = bpy.data.objects[em.name]
    bpy.data.objects.remove(old, do_unlink=True)
old_scatter = bpy.data.objects["Gold_Ingots"]
bpy.data.objects.remove(old_scatter, do_unlink=True)
gold_obj.name = "Gold_Ingots"
gold_obj.data.name = "Gold_Ingots"
view_layer.update()

# --------------------------------------------------------------------------- export
export_objects = [root] + static_objects + [gold_obj] + [smoke_obj_by_emitter[nm] for nm in emitter_names]
for obj in scene.objects:
    try:
        obj.select_set(False)
    except RuntimeError:
        pass
for obj in export_objects:
    obj.hide_set(False)
    obj.hide_viewport = False
    obj.select_set(True)
view_layer.objects.active = root
scene.frame_set(F0)

bpy.ops.export_scene.gltf(
    filepath=out_path,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=True,
    export_animation_mode="ACTIVE_ACTIONS",
    export_nla_strips_merged_animation_name=CLIP_NAME,
    export_frame_range=True,
    export_frame_step=1,
    export_force_sampling=True,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_object=True,
    export_anim_single_armature=True,
    export_anim_scene_split_object=False,
    export_anim_slide_to_zero=True,
    export_bake_animation=False,
    export_current_frame=False,
    export_extras=True,
    export_cameras=False,
    export_lights=False,
    export_texcoords=False,
    export_normals=True,
    export_tangents=False,
    export_materials="EXPORT",
    export_skins=False,
    export_morph=False,
)
print("EXPORTED", out_path, "bytes", os.path.getsize(out_path))

# --------------------------------------------------------------------------- GLB read-back
COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

with open(out_path, "rb") as fh:
    blob = fh.read()
magic, version, declared = struct.unpack_from("<4sII", blob, 0)
json_len, json_type = struct.unpack_from("<II", blob, 12)
if magic != b"glTF" or version != 2 or json_type != 0x4E4F534A:
    raise SystemExit("not a glTF 2.0 binary")
doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
if bin_type != 0x004E4942:
    raise SystemExit("missing BIN chunk")
BIN = blob[28 + json_len:28 + json_len + bin_len]


def read_accessor(index):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride", size * n)
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<" + fmt * n, BIN, start + i * stride)
        out.append(vals[0] if n == 1 else vals)
    return out


nodes = doc.get("nodes", [])
meshes = doc.get("meshes", [])
materials = doc.get("materials", [])
scene_roots = [nodes[i].get("name") for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
ext_used = doc.get("extensionsUsed", [])
ext_req = doc.get("extensionsRequired", [])


def node_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]),
                       (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sc = node.get("scale", [1.0, 1.0, 1.0])
    return (Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4()
            @ Matrix.Diagonal((sc[0], sc[1], sc[2], 1.0)))


parent_of = {}
for i, nd in enumerate(nodes):
    for c in nd.get("children", []):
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
used_materials = set()
primitive_count = 0
for node_index, nd in enumerate(nodes):
    if "mesh" not in nd:
        continue
    mesh = meshes[nd["mesh"]]
    world = node_world(node_index)
    ntris = 0
    here = set()
    for prim in mesh["primitives"]:
        primitive_count += 1
        prim_modes.add(prim.get("mode", 4))
        attrs = prim["attributes"]
        pos = read_accessor(attrs["POSITION"])
        nrm = read_accessor(attrs["NORMAL"])
        idx = read_accessor(prim["indices"])
        ntris += len(idx) // 3
        if "material" in prim:
            used_materials.add(prim["material"])
            here.add(materials[prim["material"]].get("name"))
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
    node_tris[nd.get("name", "?")] = ntris
    node_mats[nd.get("name", "?")] = sorted(here)

emissive = []
for m in materials:
    ef = m.get("emissiveFactor", [0.0, 0.0, 0.0])
    if max(ef) > 0.0:
        ext = m.get("extensions", {}).get("KHR_materials_emissive_strength", {})
        emissive.append({"name": m.get("name"), "emissiveFactor": [round(v, 4) for v in ef],
                         "strength": round(ext.get("emissiveStrength", 1.0), 4)})
alpha_modes = sorted({m.get("alphaMode", "OPAQUE") for m in materials})
node_names = [nd.get("name", "?") for nd in nodes]
root_idx = doc["scenes"][doc.get("scene", 0)]["nodes"][0] if scene_roots else None
root_node = nodes[root_idx] if root_idx is not None else None
root_children = [nodes[i].get("name", "?") for i in root_node.get("children", [])] if root_node else []
expected_children = sorted([o.name for o in static_objects] + ["Gold_Ingots"] + [f"Smoke_Wisp_{k:02d}" for k in range(1, 5)])

# --------------------------------------------------------------------------- animation read-back
animations = doc.get("animations", [])
anim_rows = []
for anim in animations:
    channels = []
    for ch in anim.get("channels", []):
        sampler = anim["samplers"][ch["sampler"]]
        tin = read_accessor(sampler["input"])
        tout = read_accessor(sampler["output"])
        target = ch["target"]
        tname = nodes[target["node"]].get("name", "?") if "node" in target else "?"
        path = target["path"]
        first = tout[0] if isinstance(tout[0], tuple) else (tout[0],)
        last = tout[-1] if isinstance(tout[-1], tuple) else (tout[-1],)
        seq = [v[0] if isinstance(v, tuple) else v for v in tout]
        channels.append({
            "node": tname, "path": path, "interpolation": sampler.get("interpolation", "LINEAR"),
            "keys": len(tin), "t_first": round(tin[0], 6), "t_last": round(tin[-1], 6),
            "first": [round(v, 6) for v in first], "last": [round(v, 6) for v in last],
            "first_last_max_abs_diff": max(abs(a - b) for a, b in zip(first, last)),
            "min_scalar": round(min(seq), 6), "max_scalar": round(max(seq), 6),
        })
    anim_rows.append({"name": anim.get("name"), "channels": channels,
                      "channel_count": len(channels), "channel_paths": sorted({c["path"] for c in channels})})

pulse_channels = anim_rows[0]["channels"] if anim_rows else []
TRS = ("translation", "rotation", "scale")
expected_channels = sorted((nm, pth) for nm in ("Pearl_Core", "Pearl_Halo") for pth in TRS)
measured_channels = sorted((c["node"], c["path"]) for c in pulse_channels)
channel_closure_ok = bool(pulse_channels) and all(
    c["keys"] == F1 - F0 + 1 and c["interpolation"] == "LINEAR"
    and c["first_last_max_abs_diff"] <= 1e-6
    and abs(c["t_first"]) <= 1e-5 and abs(c["t_last"] - (F1 - F0) / FPS) <= 1e-4 for c in pulse_channels)
# the exporter samples full TRS for animated objects: scale channels pulse (halo 0.84 -> 1.18, core 1.00 -> 1.06),
# translation/rotation channels stay constant and closed
pulse_shape_ok = True
for c in pulse_channels:
    if c["path"] == "scale":
        exp_lo, exp_hi = (0.84, 1.18) if c["node"] == "Pearl_Halo" else (1.00, 1.06)
        if not (abs(c["min_scalar"] - exp_lo) <= 1e-4 and abs(c["max_scalar"] - exp_hi) <= 1e-4):
            pulse_shape_ok = False
    else:
        if c["max_scalar"] - c["min_scalar"] > 1e-5 and c["path"] == "translation":
            pulse_shape_ok = False

checks = {
    "glb_magic_v2": magic == b"glTF" and version == 2 and declared == len(blob),
    "single_digit_mb": len(blob) < 10 * 1024 * 1024,
    "triangles_match_blend": glb_tris == blend_total,
    "under_45k": glb_tris < 45000,
    "single_root": scene_roots == ["AzureDragonPillar"],
    "root_children_complete": sorted(root_children) == expected_children and len(root_children) == len(expected_children),
    "dragon_52_body_nodes": all(f"Dragon_Body_{i:02d}" in node_tris for i in range(1, 53)),
    "ingot_node_50_instances": node_tris.get("Gold_Ingots") == ingot_tris,
    "smoke_nodes_4": all(node_tris.get(f"Smoke_Wisp_{k:02d}", -1) == smoke_tris_by_emitter[emitter_names[k - 1]]
                         for k in range(1, 5)),
    "no_studio_or_protos": not any(n.startswith(("Cam_", "Light_", "Studio_", "Smoke_Emitter", "Gold_Yuanbao",
                                                 "Smoke_Puff", "Smoke_Wisp_C")) for n in node_names),
    "no_textures_images": not doc.get("textures") and not doc.get("images"),
    "no_cameras_skins_lights": (not doc.get("cameras") and not doc.get("skins")
                                and "KHR_lights_punctual" not in ext_used),
    "opaque_materials_only": alpha_modes == ["OPAQUE"],
    "extensions_only_emissive_strength": set(ext_used) <= {"KHR_materials_emissive_strength"},
    "emissive_materials_present": {"Pearl_Glow", "Pearl_Halo", "Dragon_Eye", "Dragon_Fin", "Ember_Glow"} <= {e["name"] for e in emissive},
    "triangles_only": prim_modes == {4},
    "flat_shading_normals": flat_mismatches == 0 and min_dot > 0.999,
    "one_animation_clip": len(animations) == 1 and anim_rows[0]["name"] == CLIP_NAME,
    "clip_channels_halo_core_trs": measured_channels == expected_channels,
    "clip_keys_73_linear_closed": channel_closure_ok,
    "clip_pulse_amplitude_halo_core": pulse_shape_ok,
}

blend_bounds_min = [round(bounds_min[0], 5), round(-bounds_max[2], 5), round(bounds_min[1], 5)]
blend_bounds_max = [round(bounds_max[0], 5), round(-bounds_min[2], 5), round(bounds_max[1], 5)]

report = {
    "file": os.path.relpath(out_path, ROOT),
    "bytes": len(blob),
    "mb": round(len(blob) / (1024 * 1024), 3),
    "generator": doc.get("asset", {}).get("generator"),
    "gltf_version": doc.get("asset", {}).get("version"),
    "scene_roots": scene_roots,
    "root_children_count": len(root_children),
    "root_children": sorted(root_children),
    "nodes": len(nodes),
    "mesh_nodes": len([n for n in nodes if "mesh" in n]),
    "meshes": len(meshes),
    "primitives": primitive_count,
    "primitive_modes": sorted(prim_modes),
    "triangles": glb_tris,
    "triangles_blend_evaluated": blend_total,
    "triangles_breakdown": {"static_surface_meshes": sum(static_tris.values()),
                            "gn_ingot_instances_50": ingot_tris,
                            "live_smoke_particles": smoke_tris, "smoke_puff_count": smoke_count},
    "realised_smoke_by_emitter": smoke_tris_by_emitter,
    "materials": len(materials),
    "materials_used_by_primitives": len(used_materials),
    "material_names": sorted(m.get("name", "?") for m in materials),
    "emissive_materials": emissive,
    "alpha_modes": alpha_modes,
    "textures": len(doc.get("textures", [])),
    "images": len(doc.get("images", [])),
    "animations": anim_rows,
    "cameras": len(doc.get("cameras", [])),
    "skins": len(doc.get("skins", [])),
    "extensionsUsed": ext_used,
    "extensionsRequired": ext_req,
    "bounds_gltf_y_up_min": [round(v, 5) for v in bounds_min],
    "bounds_gltf_y_up_max": [round(v, 5) for v in bounds_max],
    "bounds_blender_z_up_min": blend_bounds_min,
    "bounds_blender_z_up_max": blend_bounds_max,
    "flat_shading": {"triangles_checked": flat_checked, "mismatches": flat_mismatches,
                     "min_normal_dot": round(min_dot, 6)},
    "node_triangles": dict(sorted(node_tris.items())),
    "blend_triangle_breakdown": blend_breakdown,
    "checks": checks,
    "all_passed": all(checks.values()),
}
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
with open(os.path.join(ROOT, "assets", "glb_report.json"), "w") as fh:
    json.dump(report, fh, indent=2)

print(f"EXPORTED {out_path} bytes {len(blob)} MB {report['mb']}")
print(f"GLB nodes {report['nodes']} meshes {report['meshes']} primitives {primitive_count} "
      f"materials {report['materials']} triangles {glb_tris} (blend {blend_total})")
print("GLB bounds (Blender Z-up, m):", blend_bounds_min, blend_bounds_max)
print("GLB animations:", [(a["name"], a["channel_count"], a["channel_paths"]) for a in anim_rows])
print("GLB emissive materials:", [(e["name"], e["strength"]) for e in emissive])
for k, v in checks.items():
    print(f"GLB_CHECK {'PASS' if v else 'FAIL'} {k}")
print("GLB_ALL_PASSED", report["all_passed"])
if not report["all_passed"]:
    raise SystemExit(1)
