"""Render Twilight Bazaar stills from the saved scene.

Usage:
  Blender -b scene.blend --python scripts/render_views.py -- [views] [scale] [samples] [out_dir]

views: comma-separated tokens from hero, detail, lanterns, palette, wire, all
(default all). scale: resolution multiplier (default 1.0, e.g. 0.5 for a quick
look). samples: Cycles samples override (default per-view). out_dir: output
folder (default renders/).

Nothing is saved back to scene.blend: the lantern elevation overlay, the
wireframe ghosts and their helper materials exist only in memory for the
duration of the render.
"""
from __future__ import annotations

import math
import os
import struct
import sys
import time
import zlib

import bpy
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import market_spec as S  # noqa: E402
import market_kit as K  # noqa: E402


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
    except Exception as exc:  # pragma: no cover - host dependent
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
tokens = [t for t in (argv[0].split(",") if argv else ["all"]) if t]
scale = float(argv[1]) if len(argv) > 1 else 1.0
sample_arg = int(argv[2]) if len(argv) > 2 else None
out_dir = argv[3] if len(argv) > 3 else os.path.join(ROOT, "renders")
out_dir = out_dir if os.path.isabs(out_dir) else os.path.join(ROOT, out_dir)
os.makedirs(out_dir, exist_ok=True)
if "all" in tokens:
    tokens = ["hero", "detail", "lanterns", "palette", "wire"]

DEFAULT_SAMPLES = {"hero": 144, "detail": 128, "lanterns": 96, "wire": 16}
scene = bpy.context.scene
scene.render.engine = "CYCLES"
cy = scene.cycles
use_cycles_gpu()
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.02
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 6
cy.diffuse_bounces = 3
cy.glossy_bounces = 3
cy.transmission_bounces = 2
cy.transparent_max_bounces = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.frame_set(S.FRAME_START)
BASE_EXPOSURE = scene.view_settings.exposure


def render_cam(cam, name, res_x, res_y, exposure, samples, compositing=True):
    scene.camera = cam
    scene.view_settings.exposure = BASE_EXPOSURE + float(exposure)
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError:
        pass
    scene.render.use_compositing = compositing
    cy.samples = samples
    scene.render.resolution_x = int(round(res_x * scale))
    scene.render.resolution_y = int(round(res_y * scale))
    scene.render.resolution_percentage = 100
    suffix = "" if scale == 1.0 else f"_s{scale:g}"
    scene.render.filepath = os.path.join(out_dir, f"{name}{suffix}.png")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED {name} -> {scene.render.filepath} in {time.time() - t0:.1f}s")


# ---------------------------------------------------------------------------
# pure-Python PNG reader for our own filter-0 RGB PNGs (palette preview)
# ---------------------------------------------------------------------------
def read_rgb_png(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos = 8
    w = h = None
    idat = b""
    while pos < len(blob):
        ln, tag = struct.unpack_from(">I4s", blob, pos)
        data = blob[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", data)
            if depth != 8 or ctype != 2 or inter != 0:
                raise ValueError("unsupported PNG format")
        elif tag == b"IDAT":
            idat += data
        elif tag == b"IEND":
            break
    raw = zlib.decompress(idat)
    rows = []
    stride = 1 + w * 3
    for y in range(h):
        line = raw[y * stride:(y + 1) * stride]
        if line[0] != 0:
            raise ValueError("only filter-0 rows are supported")
        rows.append([tuple(line[1 + x * 3:4 + x * 3]) for x in range(w)])
    return w, h, rows


def render_palette():
    w, h, rows = read_rgb_png(str(S.ATLAS_PNG))
    if (w, h) != (S.ATLAS_SIZE, S.ATLAS_SIZE):
        raise SystemExit(f"unexpected atlas size {w}x{h}")
    k = 2
    big = []
    for row in rows:
        r2 = []
        for px in row:
            r2.append(px)
            r2.append(px)
        big.append(r2)
        big.append(r2)
    # 2 px dark separators between cells make the 16 x 16 swatch grid legible
    cell = S.ATLAS_CELL_PX * k
    for y in range(len(big)):
        if (y % cell) < 2:
            big[y] = [(16, 16, 24)] * len(big[y])
    for y in range(len(big)):
        for c in range(0, len(big[y]), cell):
            for d in range(2):
                if c + d < len(big[y]):
                    big[y][c + d] = (16, 16, 24)
    path = os.path.join(out_dir, "palette.png")
    K.write_png(path, len(big[0]), len(big), big)
    print("WROTE palette preview", path, len(big[0]), "x", len(big))


# ---------------------------------------------------------------------------
# lantern elevation overlay (temporary emissive geometry + text, never saved)
# ---------------------------------------------------------------------------
def overlay_material(name, colour, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*colour, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_overlay_tube(name, pts, radius, mat, coll, sides=5):
    mb = K.MeshBuilder(name)
    mb.tube(pts, radius, sides=sides, swatch="mortar_dark", caps=True, up_hint=(0, 1, 0))
    # build a raw mesh: create_mesh_object would add palette materials, so build directly
    verts, polys = [], []
    for f in mb.faces:
        base = len(verts)
        verts.extend((p.x, p.y, p.z) for p in f["pts"])
        polys.append(tuple(range(base, base + len(f["pts"]))))
    me = bpy.data.meshes.new(name + "_mesh")
    me.from_pydata(verts, [], polys)
    me.update()
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    return obj


def make_overlay_text(name, body, loc, size, mat, coll, align="LEFT"):
    cu = bpy.data.curves.new(name + "_font", "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    cu.align_y = "BOTTOM_BASELINE"
    cu.space_character = 1.04
    cu.extrude = 0.0
    cu.materials.append(mat)
    obj = bpy.data.objects.new(name, cu)
    coll.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    return obj


def render_lanterns(samples):
    tmp = bpy.data.collections.new("Overlay_Tmp")
    scene.collection.children.link(tmp)
    cyan = overlay_material("Overlay_Cyan", (0.05, 1.0, 0.85), 2.2)
    white = overlay_material("Overlay_White", (1.0, 0.97, 0.90), 1.9)
    amber = overlay_material("Overlay_Amber", (1.0, 0.55, 0.10), 2.2)
    yy = -0.30  # in front of the market, behind the camera: invisible to lighting scale
    # catenary curve overlay
    curve = []
    for k in range(101):
        x = -S.POLE_X + 2.0 * S.POLE_X * k / 100.0
        curve.append((x, yy, S.catenary_z(x)))
    make_overlay_tube("Overlay_Catenary", curve, 0.0048, cyan, tmp)
    # pole attachment level line (dash-dot) and vertex level line
    def dashed(p0, p1, mat, dash=0.035, gap=0.022, radius=0.003):
        a, b = Vector(p0), Vector(p1)
        total = (b - a).length
        d = (b - a) / total
        s = 0.0
        k = 0
        while s < total:
            e = min(total, s + dash)
            make_overlay_tube(f"Overlay_Dash_{mat.name}_{k}", [a + d * s, a + d * (e - 0.0005)], radius, mat, tmp, sides=4)
            s += dash + gap
            k += 1
    dashed((-1.30, yy, S.Z_ATTACH), (1.30, yy, S.Z_ATTACH), white)
    dashed((-1.30, yy, S.Z_MIN_CURVE), (1.30, yy, S.Z_MIN_CURVE), white, dash=0.02, gap=0.018, radius=0.0026)
    # sag dimension line between z_min and z_attach at x = 0, with chevron arrowheads
    make_overlay_tube("Overlay_SagLine", [(0.0, yy - 0.01, S.Z_MIN_CURVE), (0.0, yy - 0.01, S.Z_ATTACH)], 0.0042, amber, tmp)
    for sgn, zz in ((1, S.Z_ATTACH), (-1, S.Z_MIN_CURVE)):
        for k, dx in enumerate((-0.026, 0.026)):
            make_overlay_tube(f"Overlay_SagHead_{sgn}_{k}", [(0.0, yy - 0.012, zz), (dx, yy - 0.012, zz - sgn * 0.058)], 0.0042, amber, tmp, sides=4)
    # centre rings around every lantern centre and markers at the supports
    for i, lx in enumerate(S.LANTERN_XS):
        z = S.catenary_z(lx)
        ring = [(lx + 0.078 * math.cos(2 * math.pi * k / 16), yy - 0.012, z + 0.078 * math.sin(2 * math.pi * k / 16)) for k in range(17)]
        make_overlay_tube(f"Overlay_Ring_{i + 1:02d}", ring, 0.0028, white, tmp, sides=4)
    for sx in (-1, 1):
        px = sx * S.POLE_X
        make_overlay_tube(f"Overlay_Attach_{sx}", [(px + 0.032 * math.cos(2 * math.pi * k / 12), yy - 0.02, S.Z_ATTACH + 0.032 * math.sin(2 * math.pi * k / 12)) for k in range(13)],
                          0.005, amber, tmp)
    make_overlay_tube("Overlay_Vertex", [(0.036 * math.cos(2 * math.pi * k / 12), yy - 0.02, S.Z_MIN_CURVE + 0.036 * math.sin(2 * math.pi * k / 12)) for k in range(13)],
                      0.005, amber, tmp)

    # dark backdrop plane behind the market so the elevation reads on a calm twilight field
    back_mat = overlay_material("Overlay_Backdrop", (0.018, 0.012, 0.045), 1.0)
    bm_b = K.MeshBuilder("Overlay_Backdrop")
    bm_b.quad((-4.0, 4.0, -3.0), (4.0, 4.0, -3.0), (4.0, 4.0, 4.0), (-4.0, 4.0, 4.0), "mortar_dark", tone=1)
    bm_b.faces[0]["pts"].reverse()
    verts_b = [p for f in bm_b.faces for p in f["pts"]]
    me_b = bpy.data.meshes.new("Overlay_Backdrop_mesh")
    me_b.from_pydata([tuple(p) for p in verts_b], [], [tuple(range(len(verts_b)))])
    me_b.update()
    me_b.materials.append(back_mat)
    back_obj = bpy.data.objects.new("Overlay_Backdrop", me_b)
    back_obj.visible_shadow = False
    tmp.objects.link(back_obj)
    # overlay annotations (ortho frame: x in [-1.47, 1.47], z in [-0.15, 1.95])
    make_overlay_text("Overlay_Title", "TWILIGHT BAZAAR  /  LANTERN STRING ELEVATION", (-1.42, yy, 1.865), 0.052, white, tmp)
    make_overlay_text("Overlay_Formula", "z(x) = a * cosh((x - x0) / a) + c", (-1.42, yy, 1.785), 0.044, cyan, tmp)
    make_overlay_text("Overlay_Params", f"a = {S.A_CAT:.3f} m    x0 = {S.X0_CAT:.3f} m    c = {S.C_CAT:.4f} m", (0.06, yy, 1.795), 0.038, white, tmp)
    make_overlay_text("Overlay_Params2", f"pole attachments:  x = +/-{S.POLE_X:.3f} m,  z = {S.Z_ATTACH:.3f} m", (0.06, yy, 1.735), 0.036, white, tmp)
    make_overlay_text("Overlay_SagLabel", f"sag depth = {S.LANTERN_SAG_DEPTH:.3f} m", (0.045, yy, 1.40), 0.036, amber, tmp)
    make_overlay_text("Overlay_SagLabel2", f"({S.Z_ATTACH:.3f} - {S.Z_MIN_CURVE:.3f})", (0.045, yy, 1.35), 0.03, amber, tmp)
    left_lines = [
        (f"{S.LANTERN_COUNT} emissive paper lanterns", 0.036),
        (f"spacing = {2 * S.POLE_X / (S.LANTERN_COUNT + 1):.4f} m", 0.03),
        (f"catenary vertex (x0 = 0):  z = {S.Z_MIN_CURVE:.4f} m", 0.03),
        (f"lowest lantern centre:  z = {S.LOWEST_LANTERN_Z:.4f} m", 0.03),
        (f"(lanterns 05 & 06 at x = +/-{abs(S.LOWEST_LANTERN_X):.4f} m)", 0.028),
        ("orthographic straight-on elevation", 0.028),
    ]
    zz = 1.20
    for k, (line, sz) in enumerate(left_lines):
        make_overlay_text(f"Overlay_Note_{k}", line, (-1.44, yy, zz), sz, white if k == 0 else cyan, tmp)
        zz -= 0.052 if k == 0 else 0.045
    try:
        render_cam(bpy.data.objects["Cam_Lanterns"], "lanterns", int(bpy.data.objects["Cam_Lanterns"]["res_x"]),
                   int(bpy.data.objects["Cam_Lanterns"]["res_y"]), float(bpy.data.objects["Cam_Lanterns"].get("exposure", 0.0)),
                   samples, compositing=False)
    finally:
        for obj in list(tmp.objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if isinstance(data, bpy.types.Curve):
                bpy.data.curves.remove(data)
            elif isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
        bpy.data.collections.remove(tmp)
        for m in (cyan, white, amber, back_mat):
            bpy.data.materials.remove(m)
        scene.camera = bpy.data.objects["Cam_Hero"]


# ---------------------------------------------------------------------------
# hidden-line wireframe pass (in-memory ghosts of every realized mesh)
# ---------------------------------------------------------------------------
def render_wire(samples):
    body = bpy.data.materials.new("Wire_Body")
    body.use_nodes = True
    bs = body.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.006, 0.008, 0.014, 1.0)
    bs.inputs["Roughness"].default_value = 1.0
    bs.inputs["Specular IOR Level"].default_value = 0.0
    wire = bpy.data.materials.new("Wire_Emissive")
    wire.use_nodes = True
    nt = wire.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.16, 1.0, 0.62, 1.0)
    em.inputs["Strength"].default_value = 1.6
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    tmp = bpy.data.collections.new("Wire_Tmp")
    scene.collection.children.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    ghosts = []
    originals = [o for o in bpy.data.objects if o.type == "MESH" and o.name != "Diorama"]
    # realized triangles of every rendered mesh instance (collection instances included)
    for di in dg.object_instances:
        obj = di.object
        if obj.type != "MESH":
            continue
        mw = di.matrix_world.copy()
        me_src = obj.data
        verts = [tuple(mw @ v.co) for v in me_src.vertices]
        polys = [tuple(p.vertices) for p in me_src.polygons]
        me = bpy.data.meshes.new("WireGhost_mesh")
        me.from_pydata(verts, [], polys)
        me.update()
        me.materials.append(body)
        me.materials.append(wire)
        for poly in me.polygons:
            poly.material_index = 0
        g = bpy.data.objects.new("WireGhost", me)
        tmp.objects.link(g)
        mod = g.modifiers.new("Wire", "WIREFRAME")
        mod.thickness = 0.0016 if scale >= 1.0 else 0.0022
        mod.use_replace = False
        mod.use_boundary = True
        mod.use_even_offset = False
        mod.offset = 0.0
        mod.material_offset = 1
        ghosts.append(g)
    # hide the real scene and its lights for the wire pass
    hidden = []
    ghost_set = set(ghosts)
    for o in bpy.data.objects:
        if o.type in ("MESH", "EMPTY", "LIGHT") and o not in ghost_set:
            hidden.append((o, o.hide_render))
            o.hide_render = True
    for g in ghosts:
        g.hide_render = False
    cam = bpy.data.objects["Cam_Hero"]
    try:
        render_cam(cam, "wireframe", 1600, 1000, -float(BASE_EXPOSURE) + 0.0, samples, compositing=False)
    finally:
        for g in ghosts:
            me = g.data
            bpy.data.objects.remove(g, do_unlink=True)
            bpy.data.meshes.remove(me)
        bpy.data.collections.remove(tmp)
        for o, flag in hidden:
            o.hide_render = flag
        bpy.data.materials.remove(body)
        bpy.data.materials.remove(wire)
        scene.camera = cam


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
for tok in tokens:
    if tok == "palette":
        render_palette()
    elif tok == "hero":
        cam = bpy.data.objects["Cam_Hero"]
        render_cam(cam, "hero", int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)),
                   sample_arg or DEFAULT_SAMPLES["hero"])
    elif tok == "detail":
        cam = bpy.data.objects["Cam_Detail"]
        render_cam(cam, "detail", int(cam["res_x"]), int(cam["res_y"]), float(cam.get("exposure", 0.0)),
                   sample_arg or DEFAULT_SAMPLES["detail"])
    elif tok == "lanterns":
        render_lanterns(sample_arg or DEFAULT_SAMPLES["lanterns"])
    elif tok == "wire":
        render_wire(sample_arg or DEFAULT_SAMPLES["wire"])
    else:
        print("unknown view token:", tok)

print("RENDERS DONE", tokens)
