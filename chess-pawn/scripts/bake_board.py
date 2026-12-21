"""Bake the procedural marble-checker board shader into web textures.

Run:  Blender -b scene.blend --python scripts/bake_board.py

glTF cannot carry procedural shader graphs, so the node tree on
`Board_MarbleChecker` is baked through an emission pass into:
  assets/textures/board_basecolor.png   (2048, sRGB albedo)
  assets/textures/board_orm.png         (1024, R=1, G=roughness, B=0)

Shared project assets are written in place; scene.blend is never saved.
"""
import os
import struct
import zlib

import bpy
import numpy as np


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


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "textures")
BASE_SIZE = 2048
ROUGH_SIZE = 1024


def write_png_rgb(path, pixels):
    """Write an H x W x 3 uint8 array as a PNG, top row first."""
    height, width, _ = pixels.shape
    raw = b"".join(b"\x00" + pixels[row].tobytes() for row in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        handle.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        handle.write(chunk(b"IEND", b""))


def linear_to_srgb(values):
    values = np.clip(values, 0.0, 1.0)
    return np.where(values <= 0.0031308, values * 12.92, 1.055 * np.power(values, 1.0 / 2.4) - 0.055)


def read_linear_pixels(image):
    width, height = image.size
    buf = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buf)
    return buf.reshape(height, width, 4)


def bake_socket_to_image(nt, bsdf, socket_name, out_node, image_name, size, emit):
    """Route one BSDF input through an emission shader and bake it flat."""
    image = bpy.data.images.new(image_name, size, size, alpha=False, float_buffer=True)
    image.colorspace_settings.name = "Non-Color"
    img_node = nt.nodes.new("ShaderNodeTexImage")
    img_node.image = image
    img_node.location = (520, -260)
    img_node.label = image_name
    for node in nt.nodes:
        node.select = False
    img_node.select = True
    nt.nodes.active = img_node

    source = bsdf.inputs[socket_name].links[0].from_socket
    original_surface = out_node.inputs["Surface"].links[0].from_socket
    nt.links.new(source, emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out_node.inputs["Surface"])
    bpy.ops.object.bake(type="EMIT", margin=12, margin_type="EXTEND", use_clear=True)
    nt.links.new(original_surface, out_node.inputs["Surface"])
    nt.nodes.remove(img_node)
    return image


def main():
    os.makedirs(TEX_DIR, exist_ok=True)
    scene = bpy.context.scene
    mat = bpy.data.materials.get("Board_MarbleChecker")
    if mat is None or not mat.use_nodes:
        raise SystemExit("Board_MarbleChecker procedural material is missing")
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    out_node = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")

    # A flat plane with exact 0..1 UVs covers the same domain as the board top.
    mesh = bpy.data.meshes.new("BakePlane")
    mesh.from_pydata([(0.0, 0.0, 0.0), (0.28, 0.0, 0.0), (0.28, 0.28, 0.0), (0.0, 0.28, 0.0)], [], [(0, 1, 2, 3)])
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for loop, uv in zip(mesh.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
        uv_layer.data[loop.index].uv = uv
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("BakePlane", mesh)
    scene.collection.objects.link(obj)

    for other in scene.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.bake.margin = 12
    scene.render.bake.use_clear = True

    emit = nt.nodes.new("ShaderNodeEmission")
    emit.label = "Temporary bake emitter"
    emit.inputs["Strength"].default_value = 1.0
    emit.location = (300, -360)

    albedo_img = bake_socket_to_image(nt, bsdf, "Base Color", out_node, "Board_AlbedoBake", BASE_SIZE, emit)
    albedo = read_linear_pixels(albedo_img)[:, :, :3]
    albedo_srgb = np.round(linear_to_srgb(albedo) * 255.0).astype(np.uint8)[::-1]
    base_path = os.path.join(TEX_DIR, "board_basecolor.png")
    write_png_rgb(base_path, albedo_srgb)
    print("BAKED basecolor", base_path, "range", round(float(albedo.min()), 3), round(float(albedo.max()), 3))

    rough_img = bake_socket_to_image(nt, bsdf, "Roughness", out_node, "Board_RoughBake", ROUGH_SIZE, emit)
    rough = np.clip(read_linear_pixels(rough_img)[:, :, 0], 0.0, 1.0)
    print("BAKED roughness range", round(float(rough.min()), 3), round(float(rough.max()), 3),
          "mean", round(float(rough.mean()), 3))
    orm = np.empty((ROUGH_SIZE, ROUGH_SIZE, 3), dtype=np.uint8)
    orm[:, :, 0] = 255
    orm[:, :, 1] = np.round(rough * 255.0).astype(np.uint8)
    orm[:, :, 2] = 0
    orm_path = os.path.join(TEX_DIR, "board_orm.png")
    write_png_rgb(orm_path, orm[::-1])
    print("BAKED orm", orm_path)

    nt.nodes.remove(emit)
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    for image in (albedo_img, rough_img):
        bpy.data.images.remove(image)
    print("BAKE DONE")


main()
