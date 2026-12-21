"""Export the viewer-friendly diorama model.glb from the saved scene, in memory only.

Run: Blender -b scene.blend --python scripts/export_glb.py

The saved scene.blend is opened read-only and never saved here. The GLB is a
presentation diorama, not a copy of the four scene.blend objects:

  * Boulder_LOD0_Web - a fresh COLLAPSE decimation of the 529,200-triangle
    Boulder_LOD0 down to 92,000 triangles (the web stand-in for LOD0), fitted
    per axis to LOD0's exact AABB, seam-unwrapped, with a 2048 px tangent-space
    normal map and a 1024 px base-colour map baked from the real LOD0.
  * Boulder_LOD1 - the saved 20,000-triangle LOD1, seam-unwrapped, baked from
    LOD0 (1024 px normal + 1024 px base colour).
  * Boulder_LOD2 - the saved 5,000-triangle LOD2 with its saved UVMap; its
    normal map is the JPEG encode of assets/boulder_lod2_normal_2048.png, plus
    a 1024 px base-colour bake from LOD0.
  * Boulder_LOD3 - the saved 1,000-triangle LOD3, seam-unwrapped, baked from
    LOD0 (512 px normal + 512 px base colour).

All four copies are laid out along X on chamfered slate plinths with brass
plaques over a graphite slab (nodes Plinth_LOD0..3, Plaque_LOD0..3,
Display_Slab). The baked JPEG masters are written to assets/web/ and embedded
byte-for-byte; assets/glb_report.json records a full read-back of the GLB.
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

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boulder_common as C  # noqa: E402
import boulder_stage as ST  # noqa: E402


def use_cycles_gpu():
    """Bake on the Metal GPU when available, falling back to CPU."""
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
            scene.render.compositor_device = "GPU"
            print("Cycles device: GPU (Metal)")
            return "GPU"
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")
    return "CPU"


# ----------------------------------------------------------------------------- image helpers
def jpeg_dimensions(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:2] != b"\xff\xd8":
        raise ValueError(f"{path} is not a JPEG")
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height, data
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + seg_len
    raise ValueError(f"no SOF marker in {path}")


def image_stats(img, channels=3):
    size = img.size[0] * img.size[1] * img.channels
    buf = np.empty(size, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape(img.size[1], img.size[0], img.channels)[:, :, :channels].astype(np.float64)
    return {
        "mean": [float(arr[:, :, c].mean()) for c in range(channels)],
        "std": [float(arr[:, :, c].std()) for c in range(channels)],
        "min": [float(arr[:, :, c].min()) for c in range(channels)],
        "max": [float(arr[:, :, c].max()) for c in range(channels)],
    }


def save_jpeg(img, path, quality):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    img.file_format = "JPEG"
    img.save(filepath=path, quality=int(quality))
    w, h, data = jpeg_dimensions(path)
    return {"path": path, "relpath": os.path.relpath(path, C.ROOT), "bytes": len(data), "width": w, "height": h, "quality": int(quality)}


T0 = time.time()
scene = bpy.context.scene
view_layer = bpy.context.view_layer
print("GPU:", use_cycles_gpu(), flush=True)
scene.render.engine = "CYCLES"
scene.cycles.samples = 4
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.bake.use_clear = False
scene.render.bake.target = "IMAGE_TEXTURES"
scene.render.bake.margin = 16
scene.render.bake.margin_type = "EXTEND"
scene.render.bake.normal_space = "TANGENT"
scene.render.bake.normal_r, scene.render.bake.normal_g, scene.render.bake.normal_b = "POS_X", "POS_Y", "POS_Z"

# Rename the four source objects in memory so the presentation copies can carry
# the exact node names Boulder_LOD1..3 (scene.blend is never saved from here).
for name in C.LOD_NAMES:
    src = bpy.data.objects[name]
    src.data.name = "SRC_" + src.data.name
    src.name = "SRC_" + name
lod0 = bpy.data.objects["SRC_" + C.LOD_NAMES[0]]
originals = [bpy.data.objects["SRC_" + name] for name in C.LOD_NAMES]
for obj in originals:
    obj.hide_render = False
    obj.hide_set(False)

lod0_min, lod0_max = ST.vertex_bounds(lod0.data)
export_coll = bpy.data.collections.new("Export_Web_Temp")
scene.collection.children.link(export_coll)
export_objects = []
copies = []

# ============================================================================ 1. presentation copies + UVs
print("building presentation copies ...", flush=True)
slot_report = []
for slot in range(4):
    name = C.WEB_NODE_NAMES[slot]
    mesh = originals[slot].data.copy()
    mesh.name = name + "_Mesh"
    obj = bpy.data.objects.new(name, mesh)
    export_coll.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    export_objects.append(obj)
    copies.append(obj)
    entry = {"slot": slot, "node": name, "mesh": mesh.name, "source": C.LOD_NAMES[slot]}
    if slot == 0:
        count = ST.apply_collapse_decimate(scene, obj, C.WEB_LOD0_TRIANGLES / len(lod0.data.polygons))
        if abs(count - C.WEB_LOD0_TRIANGLES) > 400:
            mesh2 = lod0.data.copy()
            mesh2.name = name + "_Mesh"
            obj.data = mesh2
            mesh = mesh2
            count = ST.apply_collapse_decimate(scene, obj, C.WEB_LOD0_TRIANGLES / len(lod0.data.polygons) * C.WEB_LOD0_TRIANGLES / max(count, 1))
        fit = ST.fit_mesh_to_bounds(mesh, lod0_min, lod0_max)
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
        mesh.update()
        entry["decimation"] = {"from": C.LOD_NAMES[0], "source_triangles": len(lod0.data.polygons), "target_triangles": C.WEB_LOD0_TRIANGLES,
                               "triangles": count, "post_fit": fit}
    else:
        entry["triangles"] = len(originals[slot].data.loop_triangles) if (originals[slot].data.calc_loop_triangles() or True) else None
    mesh.calc_loop_triangles()
    entry["triangles"] = len(mesh.loop_triangles)
    entry["vertices"] = len(mesh.vertices)
    if slot == C.LOD2_INDEX:
        entry["uv"] = {"layer": mesh.uv_layers.active.name, "source": "saved Boulder_LOD2 UVMap (seam-based six-island unwrap from build_boulder_lods.py)"}
    else:
        entry["uv"] = ST.unwrap_cube_islands(scene, obj, C.LOD2_UV_ISLAND_MARGIN)
    print(f"  slot {slot} {name}: {entry['triangles']} tris", flush=True)
    slot_report.append(entry)

# ============================================================================ 2. bake normal maps
print("baking normal maps ...", flush=True)


def make_normal_bake_material(tag, size):
    img = bpy.data.images.new(f"WebBake_Normal_{tag}", size, size, alpha=False, float_buffer=False, is_data=True)
    img.colorspace_settings.name = "Non-Color"
    px = np.empty(size * size * 4, dtype=np.float32)
    px[0::4], px[1::4], px[2::4], px[3::4] = 0.5, 0.5, 1.0, 1.0
    img.pixels.foreach_set(px)
    mat = bpy.data.materials.new(f"WebBake_NormalMat_{tag}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = img
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    nt.nodes.active = node
    return img, mat, node


for slot in (0, 1, 3):
    size = C.WEB_NORMAL_MAP_SIZES[slot]
    obj = copies[slot]
    img, mat, node = make_normal_bake_material(f"slot{slot}", size)
    old_mats = [m for m in obj.data.materials]
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    ST.select_only(scene, [lod0, obj], active=obj)
    extrusion, max_ray = C.WEB_BAKE_EXTRUSION[slot]
    started = time.time()
    bpy.ops.object.bake(type="NORMAL", use_selected_to_active=True, use_cage=False, cage_extrusion=extrusion, max_ray_distance=max_ray,
                        normal_space="TANGENT", margin=16, use_clear=False, target="IMAGE_TEXTURES")
    buf = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    rgb = buf.reshape(size, size, 4)[:, :, :3].astype(np.float64)
    neutral = (np.abs(rgb[:, :, 0] - 0.5) <= 0.5 / 255.0) & (np.abs(rgb[:, :, 1] - 0.5) <= 0.5 / 255.0) & (rgb[:, :, 2] >= 1.0 - 0.5 / 255.0)
    stats = {
        "mean_rgb": [float(rgb[:, :, c].mean()) for c in range(3)], "std_rgb": [float(rgb[:, :, c].std()) for c in range(3)],
        "min_rgb": [float(rgb[:, :, c].min()) for c in range(3)], "max_rgb": [float(rgb[:, :, c].max()) for c in range(3)],
        "neutral_prefill_texel_fraction": float(neutral.mean()),
        "blue_below_0_5_fraction": float((rgb[:, :, 2] < 0.5).mean()),
        "note": "neutral_prefill counts texels still at the (0.5, 0.5, 1.0) prefill after margin extension (gutters + any misses)",
    }
    # save JPEG master
    saved = save_jpeg(img, C.normal_map_file(slot), C.WEB_JPEG_QUALITY)
    slot_report[slot]["normal_bake"] = {"size": [size, size], "cage_extrusion_m": extrusion, "max_ray_distance_m": max_ray, "seconds": round(time.time() - started, 2),
                                        "buffer_stats": stats, "master": saved}
    obj.data.materials.clear()
    for m in old_mats:
        obj.data.materials.append(m)
    bpy.data.images.remove(img)
    bpy.data.materials.remove(mat)
    print(f"  normal slot {slot}: {saved['width']}x{saved['height']} {saved['bytes'] / 1024:.0f} KiB in {time.time() - started:.1f}s", flush=True)

# LOD2 normal: JPEG encode of the saved 2048 px master PNG (same bake, no second bake)
master_png = bpy.data.images.load(C.NORMAL_MAP_PATH, check_existing=False)
master_png.colorspace_settings.name = "Non-Color"
master_stats = image_stats(master_png)
master_px = np.empty(C.NORMAL_MAP_SIZE * C.NORMAL_MAP_SIZE * 4, dtype=np.float32)
master_png.pixels.foreach_get(master_px)
enc = bpy.data.images.new("LOD2_Normal_JPEG_Encode", C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE, alpha=False, float_buffer=False, is_data=True)
enc.colorspace_settings.name = "Non-Color"
enc.pixels.foreach_set(master_px)
enc.update()
saved = save_jpeg(enc, C.normal_map_file(C.LOD2_INDEX), C.WEB_JPEG_QUALITY)
bpy.data.images.remove(enc)
bpy.data.images.remove(master_png)
slot_report[C.LOD2_INDEX]["normal_bake"] = {"size": [C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE], "source": C.NORMAL_MAP_RELPATH, "source_stats": master_stats, "master": saved}
print(f"  normal slot 2: JPEG encode of {C.NORMAL_MAP_RELPATH} -> {saved['bytes'] / 1024:.0f} KiB", flush=True)

# ============================================================================ 3. bake base-colour maps (selected-to-active, DIFFUSE COLOR)
print("baking base-colour maps ...", flush=True)


def make_albedo_source_material():
    """Cleaner albedo graph for the web texture bake.

    It keeps the granite's base tone, iron stain, mineral mottling, feldspar and
    mica flecks, gentle cavity dirt and edge wear, but drops the Cycles-only AO
    node and heavy pointiness multiply of the render shader, which are tuned for
    direct studio lighting and would bake far too dark for a glTF albedo.
    """
    mat = bpy.data.materials.new("WebBake_AlbedoSource")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    texco = nt.nodes.new("ShaderNodeTexCoord")

    def noise(scale, detail, roughness, distortion=0.0):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "3D"
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = roughness
        n.inputs["Distortion"].default_value = distortion
        nt.links.new(texco.outputs["Object"], n.inputs["Vector"])
        return n

    def ramp(src, stops, name):
        r = nt.nodes.new("ShaderNodeValToRGB")
        r.name = r.label = name
        cr = r.color_ramp
        cr.elements[0].position, cr.elements[0].color = stops[0]
        cr.elements[1].position, cr.elements[1].color = stops[-1]
        for pos, col in stops[1:-1]:
            e = cr.elements.new(pos)
            e.color = col
        for e, (pos, col) in zip(cr.elements, sorted(stops, key=lambda s: s[0])):
            e.position, e.color = pos, col
        nt.links.new(src, r.inputs["Fac"])
        return r

    def mix(blend, a, b):
        m = nt.nodes.new("ShaderNodeMix")
        m.data_type = "RGBA"
        m.blend_type = blend
        m.inputs[0].default_value = 1.0
        for sock, val in ((m.inputs[6], a), (m.inputs[7], b)):
            if isinstance(val, bpy.types.NodeSocket):
                nt.links.new(val, sock)
            else:
                sock.default_value = val
        return m.outputs[2]

    def scale_colour(src, amount, name):
        n = nt.nodes.new("ShaderNodeMix")
        n.name = n.label = name
        n.data_type = "RGBA"
        n.blend_type = "MIX"
        n.inputs[0].default_value = float(amount)
        for sock, val in ((n.inputs[6], src), (n.inputs[7], (0.0, 0.0, 0.0, 1.0))):
            if isinstance(val, bpy.types.NodeSocket):
                nt.links.new(val, sock)
            else:
                sock.default_value = val
        return n.outputs[2]

    actions = []

    def rgb(r, g, b):
        return (ST.srgb_to_linear(r), ST.srgb_to_linear(g), ST.srgb_to_linear(b), 1.0)

    base = ramp(noise(2.35, 6.0, 0.56, 0.38).outputs["Fac"], [(0.30, rgb(54, 49, 45)), (0.50, rgb(116, 109, 101)), (0.72, rgb(174, 166, 153))], "Albedo_Base")
    stain_mask = ramp(noise(1.55, 4.0, 0.55, 0.9).outputs["Fac"], [(0.48, (0, 0, 0, 1)), (0.72, (1, 1, 1, 1))], "Albedo_StainMask")
    col = mix("MIX", base.outputs["Color"], rgb(134, 105, 79))
    nt.links.new(scale_colour(stain_mask.outputs["Color"], 0.36, "Albedo_StainAmount"), col.node.inputs[0])
    mottle = ramp(noise(9.5, 6.0, 0.64, 1.1).outputs["Fac"], [(0.28, (0.66, 0.64, 0.62, 1.0)), (0.72, (1, 1, 1, 1))], "Albedo_Mottle")
    col = mix("MULTIPLY", col, mottle.outputs["Color"])

    for tag, scale, col_stops, amount, clump, colour in (
        ("Feldspar", 84.0, [(0.055, (1, 1, 1, 1)), (0.125, (0, 0, 0, 1))], 0.34, True, rgb(218, 208, 190)),
        ("Mica", 118.0, [(0.050, (1, 1, 1, 1)), (0.115, (0, 0, 0, 1))], 0.40, False, rgb(36, 34, 32)),
    ):
        v = nt.nodes.new("ShaderNodeTexVoronoi")
        v.voronoi_dimensions = "3D"
        v.feature = "F1"
        v.inputs["Scale"].default_value = scale
        nt.links.new(texco.outputs["Object"], v.inputs["Vector"])
        fleck = ramp(v.outputs["Distance"], col_stops, "Albedo_" + tag + "Mask")
        fleck_socket = fleck.outputs["Color"]
        if clump:
            clump_ramp = ramp(noise(24.0, 2.0, 0.5).outputs["Fac"], [(0.36, (0, 0, 0, 1)), (0.62, (1, 1, 1, 1))], "Albedo_FeldsparClump")
            m = nt.nodes.new("ShaderNodeMath")
            m.operation = "MULTIPLY"
            nt.links.new(fleck_socket, m.inputs[0])
            nt.links.new(clump_ramp.outputs["Color"], m.inputs[1])
            fleck_socket = m.outputs[0]
        mixed = mix("MIX", col, colour)
        nt.links.new(scale_colour(fleck_socket, amount, "Albedo_" + tag + "Amount"), mixed.node.inputs[0])
        col = mixed

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    cav = ramp(geo.outputs["Pointiness"], [(0.40, (0.66, 0.64, 0.62, 1.0)), (0.50, (1, 1, 1, 1))], "Albedo_Cavity")
    col = mix("MULTIPLY", col, cav.outputs["Color"])
    edge = ramp(geo.outputs["Pointiness"], [(0.52, (0, 0, 0, 1)), (0.66, (1, 1, 1, 1))], "Albedo_EdgeMask")
    edge_mix = mix("MIX", col, rgb(204, 194, 178))
    nt.links.new(scale_colour(edge.outputs["Color"], 0.50, "Albedo_EdgeAmount"), edge_mix.node.inputs[0])
    nt.links.new(edge_mix, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Metallic"].default_value = 0.0
    return mat


def bake_basecolor(slot):
    size = C.WEB_BASECOLOR_SIZES[slot]
    obj = copies[slot]
    img = bpy.data.images.new(f"WebBake_BaseColor_slot{slot}", size, size, alpha=False, float_buffer=False, is_data=False)
    img.colorspace_settings.name = "sRGB"
    # NOTE: the bake operator takes its surface colour from the source object; the
    # caller dresses Boulder_LOD0 in this same graph while the bake runs.
    px = np.empty(size * size * 4, dtype=np.float32)
    px[0::4], px[1::4], px[2::4], px[3::4] = 1.0, 0.0, 1.0, 1.0  # magenta sentinel for texels outside islands/margin
    img.pixels.foreach_set(px)
    mat = make_albedo_source_material()
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    mat.node_tree.nodes.active = node
    # Selected-to-active shading comes from the SOURCE object, so the high-poly
    # temporarily wears the albedo source graph (with the x pixel as active image node).
    old_mats = [m for m in obj.data.materials]
    old_src_mats = [m for m in lod0.data.materials]
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    lod0.data.materials.clear()
    lod0.data.materials.append(mat)
    ST.select_only(scene, [lod0, obj], active=obj)
    extrusion, max_ray = C.WEB_BAKE_EXTRUSION[slot]
    started = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_selected_to_active=True, use_cage=False, cage_extrusion=extrusion,
                        max_ray_distance=max_ray, margin=16, use_clear=False, target="IMAGE_TEXTURES")
    arr = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    flat = arr.reshape(size, size, 4)
    rgbpix = flat[:, :, :3]
    magenta = (rgbpix[:, :, 0] > 0.85) & (rgbpix[:, :, 1] < 0.15) & (rgbpix[:, :, 2] > 0.85)
    valid = ~magenta
    stats = {"mean": [float(rgbpix[:, :, c][valid].mean()) for c in range(3)], "std": [float(rgbpix[:, :, c][valid].std()) for c in range(3)],
             "p99": [float(np.percentile(rgbpix[:, :, c][valid], 99)) for c in range(3)]}
    # Gutters outside the islands and their 16 px bake margin stay at the magenta
    # sentinel after baking. Replace them with a neutral stone tone so mipmaps
    # can never bleed magenta into the rock at small on-screen sizes.
    gutter = (0.40, 0.34, 0.30, 1.0)
    flat[magenta] = gutter
    img.pixels.foreach_set(arr)
    img.update()
    saved = save_jpeg(img, C.basecolor_file(slot), C.WEB_JPEG_QUALITY)
    result = {"size": [size, size], "cage_extrusion_m": extrusion, "max_ray_distance_m": max_ray, "seconds": round(time.time() - started, 2),
              "sentinel_gutter_texel_fraction_of_atlas": float(magenta.mean()), "gutter_fill_srgb": list(gutter[:3]), "master": saved,
              "island_buffer_stats_srgb": stats,
              "note": "unbaked texels were detected with a magenta sentinel, measured, then filled with the neutral stone gutter colour before JPEG encoding; misses inside islands are measured against the rasterised UV coverage in check_scene.py"}
    obj.data.materials.clear()
    for m in old_mats:
        obj.data.materials.append(m)
    lod0.data.materials.clear()
    for m in old_src_mats:
        lod0.data.materials.append(m)
    bpy.data.images.remove(img)
    bpy.data.materials.remove(mat)
    return result


for slot in range(4):
    slot_report[slot]["basecolor_bake"] = bake_basecolor(slot)
    print(f"  basecolor slot {slot}: {slot_report[slot]['basecolor_bake']['master']['width']}x{slot_report[slot]['basecolor_bake']['master']['height']} "
          f"{slot_report[slot]['basecolor_bake']['master']['bytes'] / 1024:.0f} KiB, gutter {slot_report[slot]['basecolor_bake']['sentinel_gutter_texel_fraction_of_atlas'] * 100:.2f}% filled with stone tone", flush=True)

# ============================================================================ 4. web materials
print("building web materials ...", flush=True)
web_materials = []
for slot in range(4):
    normal_img = bpy.data.images.load(C.normal_map_file(slot), check_existing=False)
    normal_img.name = f"LOD{slot}_Normal_JPEG"
    normal_img.colorspace_settings.name = "Non-Color"
    base_img = bpy.data.images.load(C.basecolor_file(slot), check_existing=False)
    base_img.name = f"LOD{slot}_BaseColor_JPEG"
    base_img.colorspace_settings.name = "sRGB"
    mat = bpy.data.materials.new(C.WEB_MAT_NAMES[slot])
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 60)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (160, 60)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tex_base = nt.nodes.new("ShaderNodeTexImage")
    tex_base.name = tex_base.label = "BaseColor"
    tex_base.image = base_img
    tex_base.location = (-420, 260)
    nt.links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.name = tex_n.label = "Normal"
    tex_n.image = normal_img
    tex_n.location = (-420, -80)
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.name = "Normal_Map"
    nmap.space = "TANGENT"
    nmap.uv_map = C.LOD_UV_NAME
    nmap.inputs["Strength"].default_value = 1.0
    nmap.location = (-120, -80)
    nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["IOR"].default_value = 1.5
    mat.use_backface_culling = True
    mat["glb_base"] = [1.0, 1.0, 1.0]
    web_materials.append(mat)
    obj = copies[slot]
    obj.data.materials.clear()
    obj.data.materials.append(mat)

# ============================================================================ 5. display plinth row
print("building display row ...", flush=True)
layout = ST.display_layout()


def display_material(name, color, roughness, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    mat.use_backface_culling = True
    return mat


mat_plinth = display_material(C.WEB_MAT_PLINTH, (0.016, 0.019, 0.027), 0.42)
mat_plaque = display_material(C.WEB_MAT_PLAQUE, (0.72, 0.50, 0.20), 0.34, metallic=1.0)
mat_slab = display_material(C.WEB_MAT_SLAB, (0.010, 0.012, 0.018), 0.50)
pw, pd, ph = layout["plinth_size"]
plinth_mesh = ST.make_chamfered_box_mesh("Display_Plinth_Mesh", (pw, pd, ph), 0.02)
plinth_mesh.materials.append(mat_plinth)
pqx, pqy, pqz = C.WEB_PLAQUE_SIZE
plaque_mesh = ST.make_chamfered_box_mesh("Display_Plaque_Mesh", (pqx, pqy, pqz), 0.004)
plaque_mesh.materials.append(mat_plaque)
slab_mesh = ST.make_chamfered_box_mesh(C.WEB_SLAB_NAME + "_Mesh", layout["slab_size"], 0.012)
slab_mesh.materials.append(mat_slab)
slab = bpy.data.objects.new(C.WEB_SLAB_NAME, slab_mesh)
slab.location = (0.0, 0.0, C.WEB_SLAB_THICKNESS / 2.0)
export_coll.objects.link(slab)
export_objects.append(slab)
for i, (x, boulder_obj) in enumerate(zip(layout["x_centres"], copies)):
    boulder_obj.location = (x, 0.0, layout["boulder_centre_z"])
    plinth = bpy.data.objects.new(C.WEB_ALTAR_NAMES[i], plinth_mesh)
    plinth.location = (x, 0.0, layout["plinth_base_z"] + ph / 2.0)
    export_coll.objects.link(plinth)
    export_objects.append(plinth)
    plaque = bpy.data.objects.new(C.WEB_PLAQUE_NAMES[i], plaque_mesh)
    plaque.location = (x, layout["plaque_front_y"], layout["plaque_centre_z"])
    export_coll.objects.link(plaque)
    export_objects.append(plaque)

# ============================================================================ 6. export GLB
print("exporting GLB ...", flush=True)
for obj in scene.objects:
    obj.select_set(False)
for obj in export_objects:
    obj.hide_set(False)
    obj.select_set(True)
view_layer.objects.active = copies[0]
view_layer.update()
if os.path.exists(C.MODEL_GLB_PATH):
    os.remove(C.MODEL_GLB_PATH)
bpy.ops.export_scene.gltf(
    filepath=C.MODEL_GLB_PATH,
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_animations=False,
    export_cameras=False,
    export_lights=False,
    export_extras=False,
    export_texcoords=True,
    export_normals=True,
    export_tangents=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_vertex_color="NONE",
    export_attributes=False,
)
print("exported", C.MODEL_GLB_PATH, os.path.getsize(C.MODEL_GLB_PATH), "bytes", flush=True)

# ============================================================================ 7. read the GLB back from disk
with open(C.MODEL_GLB_PATH, "rb") as fh:
    blob = fh.read()
magic, version, total_length = struct.unpack_from("<4sII", blob, 0)
offset = 12
chunks = []
while offset < total_length:
    chunk_len, chunk_type = struct.unpack_from("<II", blob, offset)
    chunks.append((chunk_type, blob[offset + 8:offset + 8 + chunk_len]))
    offset += 8 + chunk_len
gltf = json.loads(chunks[0][1].decode("utf-8"))
binary = chunks[1][1] if len(chunks) > 1 else b""


def accessor_info(index):
    acc = gltf["accessors"][index]
    bv = gltf["bufferViews"][acc["bufferView"]] if "bufferView" in acc else None
    return {"count": acc["count"], "type": acc["type"], "componentType": acc["componentType"], "min": acc.get("min"), "max": acc.get("max"),
            "byte_offset": bv.get("byteOffset", 0) if bv else 0, "byte_length": bv.get("byteLength") if bv else 0}


meshes_read = []
for mi, mesh_def in enumerate(gltf.get("meshes", [])):
    prims = []
    for prim in mesh_def.get("primitives", []):
        idx = prim.get("indices")
        pos = prim["attributes"]["POSITION"]
        tris = gltf["accessors"][idx]["count"] // 3 if idx is not None else gltf["accessors"][pos]["count"] // 3
        prims.append({"mode": prim.get("mode", 4), "material": prim.get("material"), "material_name": gltf["materials"][prim["material"]].get("name") if "material" in prim else None,
                      "triangles": tris, "vertices": gltf["accessors"][pos]["count"], "attributes": sorted(prim["attributes"].keys()),
                      "position_accessor": accessor_info(pos), "index_component_type": gltf["accessors"][idx]["componentType"] if idx is not None else None})
    meshes_read.append({"index": mi, "name": mesh_def.get("name"), "primitives": prims, "triangles": sum(p["triangles"] for p in prims), "vertices": sum(p["vertices"] for p in prims)})

nodes_read = []
for ni, node in enumerate(gltf.get("nodes", [])):
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    mesh_idx = node.get("mesh")
    world_min = world_max = None
    triangles = None
    if mesh_idx is not None:
        m = meshes_read[mesh_idx]
        triangles = m["triangles"]
        pmins = [p["position_accessor"]["min"] for p in m["primitives"]]
        pmaxs = [p["position_accessor"]["max"] for p in m["primitives"]]
        world_min = [round(mina + ta, 6) for mina, ta in zip([min(p[i] for p in pmins) for i in range(3)], t)]
        world_max = [round(maxa + ta, 6) for maxa, ta in zip([max(p[i] for p in pmaxs) for i in range(3)], t)]
    nodes_read.append({"index": ni, "name": node.get("name"), "mesh": mesh_idx, "mesh_name": meshes_read[mesh_idx]["name"] if mesh_idx is not None else None,
                       "translation": [round(v, 6) for v in t], "rotation": [round(v, 6) for v in r], "scale": [round(v, 6) for v in s],
                       "triangles": triangles, "has_children": bool(node.get("children")), "y_up_world_bounds_min": world_min, "y_up_world_bounds_max": world_max})

images_read = []
for ii, image in enumerate(gltf.get("images", [])):
    bv = gltf["bufferViews"][image["bufferView"]]
    raw = binary[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
    width = height = None
    kind = "unknown"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        kind = "png"
        width, height = struct.unpack(">II", raw[16:24])
    elif raw[:2] == b"\xff\xd8":
        kind = "jpeg"
        i = 2
        while i < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", raw[i + 5:i + 9])
                break
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack(">H", raw[i + 2:i + 4])[0]
    images_read.append({"index": ii, "name": image.get("name"), "mimeType": image.get("mimeType"), "kind": kind, "width": width, "height": height,
                        "bytes": len(raw), "bufferView": image["bufferView"]})

textures_read = [{"index": ti, "source": t.get("source"), "image_name": images_read[t["source"]]["name"] if "source" in t else None, "sampler": t.get("sampler")} for ti, t in enumerate(gltf.get("textures", []))]

def tex_ref(ref):
    if not ref:
        return None
    t = textures_read[ref["index"]]
    return {"texture": ref["index"], "image": t["image_name"], "texCoord": ref.get("texCoord", 0), "scale": ref.get("scale", 1.0)}


materials_read = []
for mi, mat in enumerate(gltf.get("materials", [])):
    pbr = mat.get("pbrMetallicRoughness", {})
    materials_read.append({"index": mi, "name": mat.get("name"), "baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                           "baseColorTexture": tex_ref(pbr.get("baseColorTexture")), "metallicFactor": pbr.get("metallicFactor", 1.0),
                           "roughnessFactor": pbr.get("roughnessFactor", 1.0), "metallicRoughnessTexture": tex_ref(pbr.get("metallicRoughnessTexture")),
                           "normalTexture": tex_ref(mat.get("normalTexture")), "occlusionTexture": tex_ref(mat.get("occlusionTexture")),
                           "emissiveTexture": tex_ref(mat.get("emissiveTexture")), "emissiveFactor": mat.get("emissiveFactor", [0, 0, 0]),
                           "alphaMode": mat.get("alphaMode", "OPAQUE"), "doubleSided": bool(mat.get("doubleSided", False)), "extensions": mat.get("extensions", {})})

total_triangles = sum(m["triangles"] for m in meshes_read)
total_vertices = sum(m["vertices"] for m in meshes_read)
boulder_nodes = [n for n in nodes_read if (n["name"] or "").startswith("Boulder_")]
display_nodes = [n for n in nodes_read if n not in boulder_nodes]
all_mins = [n["y_up_world_bounds_min"] for n in nodes_read if n["y_up_world_bounds_min"] is not None]
all_maxs = [n["y_up_world_bounds_max"] for n in nodes_read if n["y_up_world_bounds_max"] is not None]
glb_report = {
    "generator": "scripts/export_glb.py",
    "file": "model.glb",
    "bytes": len(blob),
    "megabytes_decimal": round(len(blob) / 1e6, 3),
    "megabytes_binary": round(len(blob) / (1024 * 1024), 3),
    "max_budget_bytes": C.WEB_MAX_BYTES,
    "header": {"magic": magic.decode("ascii"), "version": version, "declared_length": total_length, "length_matches_file": total_length == len(blob),
               "chunks": [{"type": ("JSON" if t == 0x4E4F534A else "BIN"), "length": len(d)} for t, d in chunks]},
    "asset": gltf.get("asset"), "extensionsUsed": gltf.get("extensionsUsed", []), "extensionsRequired": gltf.get("extensionsRequired", []),
    "scene_count": len(gltf.get("scenes", [])), "scene_roots": [gltf["nodes"][i].get("name") for i in gltf["scenes"][gltf.get("scene", 0)]["nodes"]],
    "counts": {"nodes": len(gltf.get("nodes", [])), "meshes": len(meshes_read), "triangles": total_triangles, "vertices": total_vertices,
               "materials": len(materials_read), "textures": len(textures_read), "images": len(images_read), "samplers": len(gltf.get("samplers", [])),
               "animations": len(gltf.get("animations", [])), "cameras": len(gltf.get("cameras", [])), "skins": len(gltf.get("skins", []))},
    "bounds_y_up_m": {"min": [round(min(v[i] for v in all_mins), 4) for i in range(3)], "max": [round(max(v[i] for v in all_maxs), 4) for i in range(3)]},
    "bounds_y_up_size_m": [round(max(v[i] for v in all_maxs) - min(v[i] for v in all_mins), 4) for i in range(3)],
    "nodes": nodes_read, "meshes": meshes_read, "materials": materials_read, "textures": textures_read, "images": images_read,
    "boulder_nodes_by_x": [{"name": n["name"], "x": n["translation"][0], "y_up_translation": n["translation"], "triangles": n["triangles"]} for n in sorted(boulder_nodes, key=lambda n: n["translation"][0])],
    "display_nodes": [n["name"] for n in display_nodes],
    "presentation_note": "The GLB is a viewer diorama: four presentation copies sit on plinths along +X. Boulder_LOD0_Web is a 92,000-triangle stand-in for the 529,200-triangle Boulder_LOD0 saved in scene.blend; the GLB boulders are offset from the shared scene origin on purpose.",
    "layout": {"plinth_pitch_m": layout["pitch"], "x_centres_m": layout["x_centres"], "slab_size_m": list(layout["slab_size"]), "plinth_size_m": list(layout["plinth_size"]),
               "boulder_centre_z_m": layout["boulder_centre_z"], "plinth_material": C.WEB_MAT_PLINTH, "plaque_material": C.WEB_MAT_PLAQUE, "slab_material": C.WEB_MAT_SLAB},
    "slots": slot_report,
}
for n in boulder_nodes:
    m = meshes_read[n["mesh"]]
    for p in m["primitives"]:
        if p["material"] is not None:
            mat = materials_read[p["material"]]
            n["normal_map"] = mat["normalTexture"]["image"] if mat["normalTexture"] else None
            n["base_color_map"] = mat["baseColorTexture"]["image"] if mat["baseColorTexture"] else None
with open(C.GLB_REPORT_PATH, "w", encoding="utf-8") as fh:
    json.dump(glb_report, fh, indent=2)
    fh.write("\n")

print("GLB_READBACK", magic.decode(), "v", version, len(blob), "bytes;", glb_report["counts"], flush=True)
for n in boulder_nodes:
    print("  node", n["name"], "translation", n["translation"], "tris", n["triangles"], "attrs", meshes_read[n["mesh"]]["primitives"][0]["attributes"],
          "normal", n.get("normal_map"), "basecolor", n.get("base_color_map"), flush=True)
print("  images", [(im["name"], im["mimeType"], f"{im['width']}x{im['height']}", im["bytes"]) for im in images_read], flush=True)
print("WROTE", C.GLB_REPORT_PATH, "in", round(time.time() - T0, 1), "s", flush=True)
