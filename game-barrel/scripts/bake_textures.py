"""Bake the procedural wood and rusted-iron sources of GameBarrel into a single
1024 x 1024 atlas and swap in the final single PBR material.

Run:  Blender -b scene.blend --python scripts/bake_textures.py

Bakes (Cycles, Metal GPU with CPU fallback):
  base colour   EMIT (base colour socket)     -> assets/textures/barrel_basecolor.png
  normal        tangent-space NORMAL          -> assets/textures/barrel_normal.png
  roughness     ROUGHNESS                     \
  metallic      EMIT (metallic socket)         > packed -> assets/textures/barrel_orm.png
  occlusion     AO (crevice distance)         /
Base colour receives a gentle occlusion multiply before it is written. The ORM
map packs R = occlusion, G = roughness, B = metallic, the glTF layout.
"""
import os
import struct
import sys
import time
import zlib

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from barrel_common import (  # noqa: E402
    ATLAS, FINAL_MATERIAL, MAT_METAL, MAT_WOOD_LID, MAT_WOOD_STAVE, ROOT,
    SRC_METAL, SRC_WOOD_LID, SRC_WOOD_STAVE, TEX_BASECOLOR, TEX_NORMAL,
    TEX_ORM, TEX_DIR,
)


def use_cycles_gpu():
    """Render and bake on the Metal GPU when available, falling back to CPU."""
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
            return
    except Exception as exc:  # pragma: no cover - depends on host devices
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


BAKE_MARGIN = 16
AO_SAMPLES = 96
AO_DISTANCE = 0.11

os.makedirs(TEX_DIR, exist_ok=True)

scene = bpy.context.scene
view_layer = bpy.context.view_layer
barrel = bpy.data.objects.get("GameBarrel")
if barrel is None or barrel.type != "MESH":
    raise SystemExit("GameBarrel mesh is missing; run scripts/build_barrel.py first")
mesh = barrel.data

source_mats = [bpy.data.materials.get(n) for n in (SRC_WOOD_STAVE, SRC_WOOD_LID, SRC_METAL)]
if any(m is None for m in source_mats):
    raise SystemExit("Source materials are missing; run scripts/build_barrel.py first")

# ----------------------------------------------------------------------------- restore source slots
# The final scene stores one material slot plus a per-face `source_mat`
# attribute, so baking stays repeatable after the swap.
source_ids = np.empty(len(mesh.polygons), dtype=np.int32)
if "source_mat" in mesh.attributes:
    mesh.attributes["source_mat"].data.foreach_get("value", source_ids)
else:
    raise SystemExit("source_mat face attribute is missing")
mesh.materials.clear()
for mat in source_mats:
    mesh.materials.append(mat)
for poly, sid in zip(mesh.polygons, source_ids):
    poly.material_index = int(sid)

for obj in scene.objects:
    obj.select_set(False)
barrel.hide_set(False)
barrel.hide_viewport = False
barrel.hide_render = False
barrel.select_set(True)
view_layer.objects.active = barrel

# ----------------------------------------------------------------------------- bake targets
def new_bake_image(name):
    old = bpy.data.images.get(name)
    if old is not None:
        bpy.data.images.remove(old)
    img = bpy.data.images.new(name, ATLAS, ATLAS, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    return img


img_base = new_bake_image("bake_basecolor")
img_normal = new_bake_image("bake_normal")
img_rough = new_bake_image("bake_roughness")
img_metal = new_bake_image("bake_metallic")
img_ao = new_bake_image("bake_ao")

principled = {}
target_nodes = {}
for mat in source_mats:
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    principled[mat.name] = bsdf
    node = nt.nodes.get("BAKE_TARGET")
    if node is None:
        node = nt.nodes.new("ShaderNodeTexImage")
        node.name = "BAKE_TARGET"
        node.label = "Bake target"
        node.location = (-1700, -1700)
    node.image = img_base
    for other in nt.nodes:
        other.select = False
    node.select = True
    nt.nodes.active = node
    target_nodes[mat.name] = node

# ----------------------------------------------------------------------------- bake helpers
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.cycles.samples = 1
scene.render.bake.target = "IMAGE_TEXTURES"
scene.render.bake.use_selected_to_active = False
scene.render.bake.use_clear = True
scene.render.bake.margin = BAKE_MARGIN
scene.render.bake.margin_type = "EXTEND"
try:
    scene.world.light_settings.distance = AO_DISTANCE
except Exception as exc:  # pragma: no cover
    print("AO distance fallback:", exc)


def set_target(image):
    for node in target_nodes.values():
        node.image = image


def run_bake(label, image, **kwargs):
    set_target(image)
    started = time.time()
    bpy.ops.object.bake(margin=BAKE_MARGIN, margin_type="EXTEND", use_clear=True, **kwargs)
    print(f"BAKED {label} in {time.time() - started:.1f}s")


def bake_principled_socket(label, image, socket_name):
    """Bake a Principled input exactly by driving an Emission shader with it.

    DIFFUSE colour baking energy-conserves metallic surfaces toward black, so
    base colour and metallic both go through an EMIT override instead.
    """
    restores = []
    for mat in source_mats:
        nt = mat.node_tree
        bsdf = principled[mat.name]
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        sock = bsdf.inputs[socket_name]
        em = nt.nodes.new("ShaderNodeEmission")
        em.location = (bsdf.location.x + 320, bsdf.location.y - 520)
        if sock.is_linked:
            src = sock.links[0].from_socket
            nt.links.new(src, em.inputs["Color"])
        else:
            v = sock.default_value
            if isinstance(v, (tuple, list)):
                em.inputs["Color"].default_value = (v[0], v[1], v[2], 1.0)
            else:
                em.inputs["Color"].default_value = (v, v, v, 1.0)
        old_surface = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].is_linked else None
        nt.links.new(em.outputs[0], out.inputs["Surface"])
        restores.append((mat, nt, out, em, old_surface))
    try:
        run_bake(label, image, type="EMIT")
    finally:
        for mat, nt, out, em, old_surface in restores:
            if old_surface is not None:
                nt.links.new(old_surface, out.inputs["Surface"])
            nt.nodes.remove(em)


bake_principled_socket("basecolor", img_base, "Base Color")
run_bake("normal", img_normal, type="NORMAL", normal_space="TANGENT",
         normal_r="POS_X", normal_g="POS_Y", normal_b="POS_Z")
run_bake("roughness", img_rough, type="ROUGHNESS")
bake_principled_socket("metallic", img_metal, "Metallic")

scene.cycles.samples = AO_SAMPLES
scene.cycles.use_denoising = False
run_bake("occlusion", img_ao, type="AO")
scene.cycles.samples = 128
scene.cycles.use_adaptive_sampling = True
scene.cycles.use_denoising = True


# ----------------------------------------------------------------------------- read buffers + compose
def pixels(image):
    buf = np.empty(ATLAS * ATLAS * 4, dtype=np.float32)
    image.pixels.foreach_get(buf)
    return buf.reshape(ATLAS, ATLAS, 4)  # row 0 = bottom


p_base = pixels(img_base)[..., :3]
p_normal = pixels(img_normal)[..., :3]
p_rough = pixels(img_rough)[..., 0]
p_metal = pixels(img_metal)[..., 0]
p_ao = pixels(img_ao)[..., 0]


def box_blur_3(arr):
    padded = np.pad(arr, 1, mode="edge")
    acc = np.zeros_like(arr)
    for dy in range(3):
        for dx in range(3):
            acc += padded[dy:dy + arr.shape[0], dx:dx + arr.shape[1]]
    return acc / 9.0


# One light blur removes residual Monte-Carlo grain from AO without softening
# the lid recess or groove lines noticeably at 1024 px.
ao = np.clip(box_blur_3(p_ao), 0.0, 1.0)
rough = np.clip(p_rough, 0.0, 1.0)
metal = np.clip(p_metal, 0.0, 1.0)


def linear_to_srgb(x):
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


ao_mix = 0.56 + 0.44 * np.power(ao, 1.15)
base_out = linear_to_srgb(np.clip(p_base, 0.0, 1.0) * ao_mix[..., None])
normal_out = np.clip(p_normal, 0.0, 1.0)
orm_out = np.stack([ao, rough, metal], axis=-1)


def material_masks(mesh_data, ids):
    """Rasterise triangle coverage per source material on the 1024 grid."""
    uv = mesh_data.uv_layers.active.data
    arr = np.empty(len(uv) * 2, dtype=np.float32)
    uv.foreach_get("uv", arr)
    arr = arr.reshape(-1, 2) * (ATLAS - 1)
    masks = {0: np.zeros((ATLAS, ATLAS), dtype=bool),
             1: np.zeros((ATLAS, ATLAS), dtype=bool),
             2: np.zeros((ATLAS, ATLAS), dtype=bool)}
    for poly, sid in zip(mesh_data.polygons, ids):
        pts = arr[list(poly.loop_indices)]
        if len(pts) != 3:
            continue
        x0 = max(int(np.floor(pts[:, 0].min())), 0)
        x1 = min(int(np.ceil(pts[:, 0].max())), ATLAS - 1)
        y0 = max(int(np.floor(pts[:, 1].min())), 0)
        y1 = min(int(np.ceil(pts[:, 1].max())), ATLAS - 1)
        if x1 < x0 or y1 < y0:
            continue
        xs = np.arange(x0, x1 + 1)
        ys = np.arange(y0, y1 + 1)
        px, py = np.meshgrid(xs.astype(np.float64) + 0.5, ys.astype(np.float64) + 0.5)
        (ax, ay), (bx, by), (cx, cy) = pts
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-12:
            continue
        w0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / den
        w1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
        masks[int(sid)][y0:y1 + 1, x0:x1 + 1] |= inside
    return masks


masks = material_masks(mesh, source_ids)
for sid, label in ((0, "wood staves"), (1, "wood lid"), (2, "rusted metal")):
    m = masks[sid]
    print(f"Bake coverage {label}: {int(m.sum())} px ({m.mean() * 100:.1f}% of atlas)",
          "| base sRGB", [round(float(base_out[..., c][m].mean()) * 255, 1) for c in range(3)],
          "| ao mean", round(float(ao[m].mean()), 3),
          "| rough mean", round(float(rough[m].mean()), 3),
          "| metal mean", round(float(metal[m].mean()), 3),
          "| metal>0.9", f"{float((metal[m] > 0.9).mean()) * 100:.1f}%",
          "| metal>0.5", f"{float((metal[m] > 0.5).mean()) * 100:.1f}%")
print("Bake stats normal mean abs deviation from flat:",
      [round(float(np.abs(normal_out[..., c] - (0.5 if c < 2 else 1.0)).mean()), 4) for c in range(3)])


def write_png(path, rgb_float):
    pixels_u8 = np.round(np.clip(rgb_float, 0.0, 1.0) * 255.0).astype(np.uint8)[::-1]  # top row first
    height, width, channels = pixels_u8.shape
    assert channels == 3
    raw = b"".join(b"\x00" + pixels_u8[row].tobytes() for row in range(height))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        handle.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        handle.write(chunk(b"IEND", b""))


paths = {
    "basecolor": os.path.join(TEX_DIR, f"{TEX_BASECOLOR}.png"),
    "normal": os.path.join(TEX_DIR, f"{TEX_NORMAL}.png"),
    "orm": os.path.join(TEX_DIR, f"{TEX_ORM}.png"),
}
write_png(paths["basecolor"], base_out)
write_png(paths["normal"], normal_out)
write_png(paths["orm"], orm_out)

for key, path in paths.items():
    print(f"WROTE {key}: {path} ({os.path.getsize(path) / 1024:.1f} KiB)")
print("Bake stats basecolor mean sRGB",
      [round(float(base_out[..., c].mean()) * 255, 1) for c in range(3)])
print("Bake stats normal min/max", round(float(normal_out.min()), 3), round(float(normal_out.max()), 3),
      "mean XY deviation", [round(float(np.abs(normal_out[..., c] - 0.5).mean()), 4) for c in range(2)])
print("Bake stats ao min/mean/max", round(float(ao.min()), 3), round(float(ao.mean()), 3), round(float(ao.max()), 3))
print("Bake stats roughness mean", round(float(rough.mean()), 3), "min", round(float(rough.min()), 3), "max", round(float(rough.max()), 3))
print("Bake stats metallic mean", round(float(metal.mean()), 3), "high-metal fraction", round(float((metal > 0.5).mean()), 3))

# ----------------------------------------------------------------------------- final material
old_final = bpy.data.materials.get(FINAL_MATERIAL)
if old_final is not None:
    bpy.data.materials.remove(old_final)
for img_name in (f"{TEX_BASECOLOR}.png", f"{TEX_NORMAL}.png", f"{TEX_ORM}.png"):
    old_img = bpy.data.images.get(img_name)
    if old_img is not None:
        bpy.data.images.remove(old_img)

final_mat = bpy.data.materials.new(FINAL_MATERIAL)
final_mat.use_nodes = True
nt = final_mat.node_tree
nt.nodes.clear()
out = nt.nodes.new("ShaderNodeOutputMaterial")
out.location = (620, 0)
bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
bsdf.location = (220, 0)
bsdf.inputs["IOR"].default_value = 1.5
nt.links.new(bsdf.outputs[0], out.inputs["Surface"])


def load_map(filename, non_color):
    path = os.path.join(TEX_DIR, filename)
    img = bpy.data.images.load(path, check_existing=False)
    img.name = filename
    img.filepath = bpy.path.relpath(path)  # //assets/textures/... so the folder stays portable
    img.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    img.alpha_mode = "NONE"
    return img


tex_base = nt.nodes.new("ShaderNodeTexImage")
tex_base.label = "Base colour"
tex_base.location = (-620, 260)
tex_base.image = load_map(f"{TEX_BASECOLOR}.png", non_color=False)
nt.links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])

tex_orm = nt.nodes.new("ShaderNodeTexImage")
tex_orm.label = "ORM (R occlusion, G roughness, B metallic)"
tex_orm.location = (-620, -60)
tex_orm.image = load_map(f"{TEX_ORM}.png", non_color=True)
sep = nt.nodes.new("ShaderNodeSeparateColor")
sep.location = (-280, -60)
nt.links.new(tex_orm.outputs["Color"], sep.inputs[0])
nt.links.new(sep.outputs[1], bsdf.inputs["Roughness"])
nt.links.new(sep.outputs[2], bsdf.inputs["Metallic"])

tex_nrm = nt.nodes.new("ShaderNodeTexImage")
tex_nrm.label = "Normal (tangent space)"
tex_nrm.location = (-620, -380)
tex_nrm.image = load_map(f"{TEX_NORMAL}.png", non_color=True)
nmap = nt.nodes.new("ShaderNodeNormalMap")
nmap.location = (-280, -380)
nmap.inputs["Strength"].default_value = 1.0
nt.links.new(tex_nrm.outputs["Color"], nmap.inputs["Color"])
nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

# glTF occlusion hook: the exporter looks for a group named "glTF Material Output".
gltf_group = bpy.data.node_groups.get("glTF Material Output")
if gltf_group is None:
    gltf_group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    gltf_group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
gltf_out = nt.nodes.new("ShaderNodeGroup")
gltf_out.node_tree = gltf_group
gltf_out.label = "glTF Material Output"
gltf_out.location = (220, -420)
nt.links.new(sep.outputs[0], gltf_out.inputs["Occlusion"])

final_mat.diffuse_color = (0.42, 0.24, 0.11, 1.0)
final_mat.use_backface_culling = True

# Swap the single game material onto the mesh; every face uses slot 0.
mesh.materials.clear()
mesh.materials.append(final_mat)
for poly in mesh.polygons:
    poly.material_index = 0
for mat in source_mats:
    mat.use_fake_user = True

for img in (img_base, img_normal, img_rough, img_metal, img_ao):
    bpy.data.images.remove(img)
for image in bpy.data.images:
    if image.users == 0:
        bpy.data.images.remove(image)
mesh.update()
view_layer.update()

print("FINAL material slots", [m.name for m in mesh.materials])
print("TEXTURES", [(img.name, img.size[:], img.colorspace_settings.name) for img in bpy.data.images])
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "scene.blend"))
print("BAKE DONE", os.path.join(ROOT, "scene.blend"))
