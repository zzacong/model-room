"""Export the Eroded Canyon web model (model.glb) from the saved scene.

Run: Blender -b scene.blend --python scripts/export_glb.py

The .blend is opened read-only and never saved.  The scene's full 512 x 512
terrain stays intact; for the web export this script derives a faithful LOD
(288 x 288 grid, 164,738 triangles) by bilinearly resampling the saved height
field, then bakes the procedural slope/altitude material on that LOD with
Cycles (EMIT for the 2048 px sRGB albedo, TANGENT NORMAL for the 1024 px normal
map).  The water ribbon (1,600 tris) is baked to a 256 x 1024 sRGB strip; the
cut-face skirt is rebuilt on the LOD perimeter with its vertex-colour twin.

WEB_EXPORT_* environment overrides (optional): LOD_GRID, ALBEDO_RES, NORMAL_RES.
Exported nodes: Canyon_Terrain_LOD, Canyon_Skirt_LOD, River_Water (three meshes,
three materials, three embedded JPEG textures, no animations/cameras/lights).
"""
import json
import os
import struct
import subprocess
import sys
import time

import bpy
import numpy as np

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import canyon_common as C  # noqa: E402

LOD_GRID = int(os.environ.get("WEB_EXPORT_LOD_GRID", C.LOD_GRID))
ALBEDO_RES = int(os.environ.get("WEB_EXPORT_ALBEDO_RES", C.ALBEDO_RES))
NORMAL_RES = int(os.environ.get("WEB_EXPORT_NORMAL_RES", C.NORMAL_RES))
BAKE_DIR = os.path.join(C.SCRATCH_DIR, "bake")
os.makedirs(BAKE_DIR, exist_ok=True)
os.makedirs(C.SCRATCH_DIR, exist_ok=True)


def use_cycles_gpu():
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(device.type == "METAL" for device in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == "METAL"
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True
            print("Cycles device: GPU (Metal)")
            return
    except Exception as exc:  # pragma: no cover
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    print("Cycles device: CPU")


def read_saved_height_field():
    """Height grid (row = y, column = x) of the saved Canyon_Terrain mesh."""
    terrain = bpy.data.objects[C.OBJ_TERRAIN]
    me = terrain.data
    n = C.GRID
    if len(me.vertices) != n * n:
        raise RuntimeError(f"expected {n * n} terrain vertices, found {len(me.vertices)}")
    co = np.empty(n * n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(n, n, 3).astype(np.float64)
    xs = co[0, :, 0].copy()
    ys = co[:, 0, 1].copy()
    Z = co[:, :, 2].copy()
    if not (np.allclose(co[:, :, 0], xs[None, :]) and np.allclose(co[:, :, 1], ys[:, None])):
        raise RuntimeError("Canyon_Terrain is not a regular row-major grid")
    return xs, ys, Z


def make_lod_terrain_mesh(xs_l, ys_l, Zl):
    n = xs_l.size
    ni = n - 1
    cells = ni * ni
    X, Y = np.meshgrid(xs_l, ys_l)
    me = bpy.data.meshes.new("Canyon_Terrain_LOD")
    me.vertices.add(n * n)
    co = np.empty(n * n * 3, dtype=np.float32)
    co[0::3] = X.ravel()
    co[1::3] = Y.ravel()
    co[2::3] = Zl.ravel()
    me.vertices.foreach_set("co", co)
    jj, ii = np.meshgrid(np.arange(ni), np.arange(ni), indexing="xy")
    v00 = (jj * n + ii).ravel()
    loops = np.empty(cells * 4, dtype=np.int32)
    loops[0::4] = v00
    loops[1::4] = v00 + 1
    loops[2::4] = v00 + n + 1
    loops[3::4] = v00 + n
    me.loops.add(cells * 4)
    me.loops.foreach_set("vertex_index", loops)
    me.polygons.add(cells)
    me.polygons.foreach_set("loop_start", np.arange(0, cells * 4, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(cells, dtype=bool))
    uv = me.uv_layers.new(name="UVMap")
    uv_xy = np.stack([(X.ravel() + C.HALF) / C.TILE_SIZE, (Y.ravel() + C.HALF) / C.TILE_SIZE], axis=1).astype(np.float32)
    uv.data.foreach_set("uv", uv_xy[loops].ravel())
    me.update()
    return me


def make_lod_skirt_mesh(xs_l, ys_l, Zl):
    data = C.build_skirt(xs_l, ys_l, Zl)
    verts, quads, rows = data["verts"], data["quads"], data["rows"]
    P = data["perimeter"].size
    n_q = quads.shape[0]
    me = bpy.data.meshes.new("Canyon_Skirt_LOD")
    me.vertices.add(verts.shape[0])
    me.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    loops = np.empty(n_q * 4 + P, dtype=np.int32)
    loops[: n_q * 4] = quads.ravel()
    loops[n_q * 4:] = data["bottom_loop"]
    me.loops.add(loops.size)
    me.loops.foreach_set("vertex_index", loops)
    starts = np.empty(n_q + 1, dtype=np.int32)
    starts[:n_q] = np.arange(0, n_q * 4, 4, dtype=np.int32)
    starts[n_q] = n_q * 4
    me.polygons.add(n_q + 1)
    me.polygons.foreach_set("loop_start", starts)
    me.update(calc_edges=True)
    smooth = np.zeros(n_q + 1, dtype=bool)
    smooth[:n_q] = True
    me.polygons.foreach_set("use_smooth", smooth)
    col = me.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
    cols = np.empty((loops.size, 4), dtype=np.float32)
    cols[: n_q * 4] = data["quad_cols"]
    cols[n_q * 4:] = data["bottom_col"]
    col.data.foreach_set("color", cols.ravel())
    me.update()
    return me, n_q


def make_bake_image(name, width, height, colorspace="sRGB", fill=(0.0, 0.0, 0.0, 1.0)):
    img = bpy.data.images.new(name, width=width, height=height, alpha=False, float_buffer=False)
    img.generated_color = fill
    img.colorspace_settings.name = colorspace
    return img


def _activate(ctx_obj, mat, image):
    nt = mat.node_tree
    tex = nt.nodes.get("BAKE_TARGET")
    if tex is None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.name = "BAKE_TARGET"
        tex.label = "BAKE_TARGET"
        tex.location = (2200, -200)
    tex.image = image
    for node in nt.nodes:
        node.select = False
    tex.select = True
    nt.nodes.active = tex
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    ctx_obj.select_set(True)
    bpy.context.view_layer.objects.active = ctx_obj
    bpy.context.view_layer.update()


def _reroute_to_emission(mat, color_socket):
    """Temporarily drive Material Output from an Emission fed by color_socket. Returns undo info."""
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    old_link = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].links else None
    em = nt.nodes.get("BAKE_EMISSION")
    if em is None:
        em = nt.nodes.new("ShaderNodeEmission")
        em.name = "BAKE_EMISSION"
        em.label = "BAKE_EMISSION"
        em.location = (2200, 60)
    nt.links.new(color_socket, em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return out, old_link


def _restore_output(mat, undo):
    out, old_link = undo
    nt = mat.node_tree
    if old_link is not None:
        nt.links.new(old_link, out.inputs["Surface"])


def save_image_as_jpeg(img, stem, quality=86):
    png = os.path.join(BAKE_DIR, stem + ".png")
    jpg = os.path.join(BAKE_DIR, stem + ".jpg")
    img.filepath_raw = png
    img.file_format = "PNG"
    img.save()
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(quality), png, "--out", jpg],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return jpg


def load_packed(path, colorspace):
    img = bpy.data.images.load(path, check_existing=False)
    img.name = os.path.splitext(os.path.basename(path))[0]
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def make_web_ground_material(albedo_img, normal_img):
    mat = bpy.data.materials.new(C.MAT_BAKED_TERRAIN)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 80)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (540, 80)
    tex_a = nt.nodes.new("ShaderNodeTexImage")
    tex_a.name = "Terrain_Albedo"
    tex_a.location = (-380, 220)
    tex_a.image = albedo_img
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.name = "Terrain_Normal"
    tex_n.location = (-380, -140)
    tex_n.image = normal_img
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.location = (-60, -140)
    nmap.inputs["Strength"].default_value = 1.0
    nt.links.new(tex_a.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    mat.use_backface_culling = True
    return mat


def make_web_water_material(water_img):
    mat = bpy.data.materials.new("Canyon_Water_Baked")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 80)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (540, 80)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = "Water_Albedo"
    tex.location = (-380, 160)
    tex.image = water_img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.16
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Emission Strength"].default_value = 0.07
    bsdf.inputs["Emission Color"].default_value = (0.02, 0.22, 0.24, 1.0)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    mat.use_backface_culling = True
    return mat


def read_glb(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    off = 12
    chunks = []
    while off < length:
        clen, ctype = struct.unpack_from("<II", blob, off)
        off += 8
        chunks.append((ctype, blob[off:off + clen]))
        off += clen
    js = json.loads(chunks[0][1].decode("utf-8"))
    bin_chunk = chunks[1][1] if len(chunks) > 1 else b""
    return js, bin_chunk, len(blob)


def summarize_glb(path):
    js, bin_chunk, size = read_glb(path)
    acc = js["accessors"]
    meshes = js.get("meshes", [])
    report = {"bytes": size, "nodes": [n.get("name") for n in js.get("nodes", [])], "meshes": []}
    gmin = [float("inf")] * 3
    gmax = [float("-inf")] * 3
    total_tris = 0
    for mesh_def in meshes:
        entry = {"name": mesh_def.get("name"), "primitives": []}
        for prim in mesh_def.get("primitives", []):
            pos_acc = acc[prim["attributes"]["POSITION"]]
            idx_acc = acc[prim["indices"]]
            tris = idx_acc["count"] // 3
            total_tris += tris
            for k in range(3):
                gmin[k] = min(gmin[k], pos_acc["min"][k])
                gmax[k] = max(gmax[k], pos_acc["max"][k])
            entry["primitives"].append({
                "attributes": sorted(prim["attributes"].keys()),
                "triangles": tris, "vertices": pos_acc["count"],
                "material": js["materials"][prim["material"]].get("name") if "material" in prim else None,
            })
        report["meshes"].append(entry)
    report["triangles"] = total_tris
    report["bounds_min"] = [round(v, 4) for v in gmin]
    report["bounds_max"] = [round(v, 4) for v in gmax]
    report["materials"] = [m.get("name") for m in js.get("materials", [])]
    report["textures"] = len(js.get("textures", []))
    report["images"] = [(im.get("name"), im.get("mimeType")) for im in js.get("images", [])]
    report["animations"] = len(js.get("animations", []))
    report["extensionsUsed"] = js.get("extensionsUsed", [])
    return report


def main():
    t0 = time.time()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.bake.margin = 8
    scene.render.bake.use_clear = True
    scene.render.bake.use_selected_to_active = False
    scene.render.bake.target = "IMAGE_TEXTURES"

    xs, ys, Z = read_saved_height_field()
    lod = LOD_GRID
    xs_l = np.linspace(-C.HALF, C.HALF, lod)
    ys_l = np.linspace(-C.HALF, C.HALF, lod)
    Xl, Yl = np.meshgrid(xs_l, ys_l)
    Zl = C.bilinear_height(xs, ys, Z, Xl, Yl)
    print("LOD grid %d x %d  z %.4f .. %.4f  (saved %d x %d)" % (lod, lod, Zl.min(), Zl.max(), xs.size, ys.size))

    export_coll = bpy.data.collections.new("WebExport")
    scene.collection.children.link(export_coll)

    # ---------------- terrain LOD + bakes
    terrain_lod_me = make_lod_terrain_mesh(xs_l, ys_l, Zl)
    terrain_lod = bpy.data.objects.new("Canyon_Terrain_LOD", terrain_lod_me)
    export_coll.objects.link(terrain_lod)
    mat_terrain = bpy.data.materials[C.MAT_TERRAIN]
    terrain_lod_me.materials.append(mat_terrain)
    n_tris_terrain = len(terrain_lod_me.polygons) * 2

    albedo_img = make_bake_image("canyon_albedo", ALBEDO_RES, ALBEDO_RES, "sRGB")
    normal_img = make_bake_image("canyon_normal", NORMAL_RES, NORMAL_RES, "Non-Color", fill=(0.5, 0.5, 1.0, 1.0))

    col_socket = mat_terrain.node_tree.nodes["Color_Final"].outputs[2]
    undo = _reroute_to_emission(mat_terrain, col_socket)
    _activate(terrain_lod, mat_terrain, albedo_img)
    t1 = time.time()
    bpy.ops.object.bake(type="EMIT")
    print("baked terrain albedo %d px in %.1fs" % (ALBEDO_RES, time.time() - t1))
    _restore_output(mat_terrain, undo)

    _activate(terrain_lod, mat_terrain, normal_img)
    scene.render.bake.normal_space = "TANGENT"
    scene.render.bake.normal_r = "POS_X"
    scene.render.bake.normal_g = "POS_Y"
    scene.render.bake.normal_b = "POS_Z"
    t1 = time.time()
    bpy.ops.object.bake(type="NORMAL")
    print("baked terrain normal %d px in %.1fs" % (NORMAL_RES, time.time() - t1))
    albedo_jpg = save_image_as_jpeg(albedo_img, "canyon_albedo", 86)
    normal_jpg = save_image_as_jpeg(normal_img, "canyon_normal", 88)
    print("JPEG sizes: albedo %d bytes, normal %d bytes" % (os.path.getsize(albedo_jpg), os.path.getsize(normal_jpg)))
    albedo_packed = load_packed(albedo_jpg, "sRGB")
    normal_packed = load_packed(normal_jpg, "Non-Color")
    mat_ground_web = make_web_ground_material(albedo_packed, normal_packed)
    terrain_lod_me.materials.clear()
    terrain_lod_me.materials.append(mat_ground_web)

    # ---------------- skirt LOD (vertex-colour twin)
    skirt_lod_me, n_q_skirt = make_lod_skirt_mesh(xs_l, ys_l, Zl)
    skirt_lod = bpy.data.objects.new("Canyon_Skirt_LOD", skirt_lod_me)
    export_coll.objects.link(skirt_lod)
    skirt_lod_me.materials.append(bpy.data.materials[C.MAT_SKIRT_WEB])
    skirt_tris = n_q_skirt * 2 + (len(skirt_lod_me.polygons) - 1 - 0) * 0
    bottom_verts = int(len(skirt_lod_me.polygons[-1].vertices))
    skirt_tris += bottom_verts - 2

    # ---------------- water ribbon (bake its colour strip, then swap material)
    water_src = bpy.data.objects[C.OBJ_WATER]
    water_src.name = "River_Water_Scene"
    water_src.data.name = "River_Water_Scene_Mesh"
    water_me = water_src.data.copy()
    water_me.name = "River_Water"
    water_lod = bpy.data.objects.new("River_Water", water_me)
    export_coll.objects.link(water_lod)
    mat_water = water_me.materials[0]
    water_img = make_bake_image("canyon_water", C.WATER_TEX_W, C.WATER_TEX_H, "sRGB")
    ramp_socket = mat_water.node_tree.nodes["Water_Ramp"].outputs[0]
    undo_w = _reroute_to_emission(mat_water, ramp_socket)
    _activate(water_lod, mat_water, water_img)
    t1 = time.time()
    bpy.ops.object.bake(type="EMIT")
    print("baked water strip %dx%d in %.1fs" % (C.WATER_TEX_W, C.WATER_TEX_H, time.time() - t1))
    _restore_output(mat_water, undo_w)
    water_jpg = save_image_as_jpeg(water_img, "canyon_water", 86)
    print("JPEG size: water %d bytes" % os.path.getsize(water_jpg))
    water_packed = load_packed(water_jpg, "sRGB")
    mat_water_web = make_web_water_material(water_packed)
    water_me.materials.clear()
    water_me.materials.append(mat_water_web)
    water_tris = len(water_me.polygons) * 2

    print("LOD triangles: terrain %d, skirt %d, water %d" % (n_tris_terrain, skirt_tris, water_tris))

    # ---------------- export selection only
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    for obj in (terrain_lod, skirt_lod, water_lod):
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = terrain_lod

    tmp_path = os.path.join(BAKE_DIR, "model_tmp.glb")
    bpy.ops.export_scene.gltf(
        filepath=tmp_path,
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_yup=True,
        export_animations=False,
        export_cameras=False,
        export_lights=False,
        export_extras=False,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=86,
        export_vertex_color="MATERIAL",
        export_attributes=False,
        export_skins=False,
        export_morph=False,
    )
    os.replace(tmp_path, C.GLB_PATH)

    rep = summarize_glb(C.GLB_PATH)
    print("EXPORTED", C.GLB_PATH, "bytes", rep["bytes"], "(%.2f MB)" % (rep["bytes"] / 1e6), "in %.1fs" % (time.time() - t0))
    print("GLB nodes", rep["nodes"])
    for m in rep["meshes"]:
        for pr in m["primitives"]:
            print("  mesh", m["name"], "| tris", pr["triangles"], "| verts", pr["vertices"], "| attrs", pr["attributes"], "| material", pr["material"])
    print("GLB triangles", rep["triangles"], "| materials", rep["materials"], "| textures", rep["textures"], "| images", rep["images"])
    print("GLB bounds min", rep["bounds_min"], "max", rep["bounds_max"], "| animations", rep["animations"], "| extensions", rep["extensionsUsed"])


if __name__ == "__main__":
    main()
