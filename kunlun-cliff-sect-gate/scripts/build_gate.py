"""Build Kunlun Cliff Sect Gate: a procedural low-poly dawn diorama.

Run:  Blender -b --factory-startup --python scripts/build_gate.py

World layout (metres, Z up, hero camera in front at -Y / +X):
  * Rock_Base: 2.00 x 1.50 m plan. A low mossy shelf on the left rises over a
    faceted ledge to the plateau (z = 0.44), which ends in a bulging sheer cliff
    (lip P0 -> P3) dropping 1.04 m to z = -0.60, closed by a faceted underside.
  * Paifang: three-bay archway, 1.400 m tall from its plinth feet on the plateau,
    centred at (-0.13, -0.635), facing -Y. 4 columns, painted beams, deep navy
    plaque with live FONT object `Plaque_Text` ("昆仑", Songti SC Black packed),
    11 dougong sets and three glazed roof caps.
  * Step_01..Step_18: 18 contiguous stone steps (run 0.05, rise 0.022) leaving
    the centre bay at y = -0.535 and climbing to the hall terrace at z = 0.836.
  * Hall: xieshan (hip-and-gable) roof over a glowing timber hall on a plinth
    with two entry steps, centred at (-0.13, 0.585).
  * Pine: rooted in the lip pocket at (0.785, -0.15), first trunk bend reaching
    outward over the void, 20 faceted needle clusters in three pine greens.
  * Clouds: 24 collection instances `Cloud_01..24` of `Cloud_Proto`, drifting on
    closed horizontal ellipses keyed every frame 1..121 (Clouds_Drift_120f).
  * Waterfall: stream from a basin on the plateau to the lip at (0.755, -0.405)
    and a faceted ribbon falling to z = -0.60 with a UV-scrolled streak texture.
  * Studio (not exported): dawn-gradient emission backdrop, sun + fill lights,
    Cam_Hero (ORTHO), Cam_Plaque, Cam_Cliff, Cam_Waterfall.
"""
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import gate_kit as gk  # noqa: E402
from gate_kit import (MB, TAU, RAD, add_dougong, add_hip_cap, add_xieshan_roof,  # noqa: E402
                      lin, mb_box, mb_ico, mb_octa, mb_prism, mb_tube)

ASSETS = os.path.join(ROOT, "assets")

# ---------------------------------------------------------------------------
# layout constants
# ---------------------------------------------------------------------------
Z_PLATEAU = 0.44
Z_CLIFF_BOTTOM = -0.60
GATE_X, GATE_Y = -0.13, -0.635          # paifang base centre on the plateau
HALL_X, HALL_Y = -0.13, 0.560           # hall centre on the terrace
STEP_COUNT = 18
STEP_RUN = 0.05
STEP_RISE = 0.022
STEP_FRONT_Y = GATE_Y + 0.10            # -0.535: Step_01 front edge
STEP_W = 0.30
TERRACE_Z = Z_PLATEAU + STEP_COUNT * STEP_RISE   # 0.836
STEP_END_Y = STEP_FRONT_Y + STEP_COUNT * STEP_RUN  # 0.365
TERRACE_Y0, TERRACE_Y1 = STEP_END_Y, 0.715
GATE_H = 1.400
GATE_TOP_Z = Z_PLATEAU + GATE_H

CLOUD_COUNT = 24
CLOUD_FRAMES = 120
FPS = 24
CLIP_NAME = "Clouds_Drift_120f"
WATER_SCROLL_PERIODS = 3.0              # Mapping location.y: 0 -> -3.0 over frames 1..121

HERO_AZ_DEG, HERO_EL_DEG = -58.0, 27.0
HERO_W, HERO_H = 1600, 1000
HERO_MARGIN = 1.115
HERO_EXPOSURE = -0.10

# rock plan landmarks
LIP = [(0.52, -0.75), (0.635, -0.585), (0.755, -0.405), (0.865, -0.205), (1.0, 0.10)]
PLAT_LOOP = ([(-0.78, -0.75), (-0.30, -0.75), (0.12, -0.75), (0.49, -0.75)] + LIP +
             [(1.0, 0.224), (1.0, 0.42), (1.0, 0.62), (1.0, 0.75), (0.50, 0.75), (0.0, 0.75), (-0.50, 0.75),
              (-0.66, 0.30), (-0.80, -0.20)])
SEAM = [(-0.50, 0.75), (-0.66, 0.30), (-0.80, -0.20), (-0.78, -0.75)]   # plateau top edge, CCW
SHELF_SEAM = [(-0.56, 0.75), (-0.74, 0.30), (-0.885, -0.20), (-0.86, -0.75)]  # matching shelf foot of the ledge
SHELF_LOOP = ([(-0.86, -0.75), (-0.885, -0.20), (-0.74, 0.30), (-0.56, 0.75), (-0.75, 0.75),
               (-1.0, 0.75), (-1.0, 0.50), (-1.0, 0.25), (-1.0, 0.0), (-1.0, -0.25), (-1.0, -0.50),
               (-1.0, -0.75)])
STREAM_HEAD = (0.60, 0.20)
STREAM_LEN = 0.605
WATERFALL_TOP = (0.755, -0.405)         # lip vertex L2, the stream notch
LIP_OUT_N = Vector((0.856, -0.517, 0.0)).normalized()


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
    except Exception as exc:  # pragma: no cover
        print("GPU setup warning, falling back to CPU:", exc)
    for device in prefs.devices:
        device.use = device.type == "CPU"
    scene.cycles.device = "CPU"
    scene.cycles.denoising_use_gpu = False
    scene.render.compositor_device = "CPU"
    print("Cycles device: CPU")


# ---------------------------------------------------------------------------
# materials
# ---------------------------------------------------------------------------
def make_materials():
    k = gk.mk
    # rock strata
    k("Rock_Moss", "#4F7F4A", 0.92)
    k("Rock_Moss_Light", "#79A65A", 0.9)
    k("Rock_Moss_Deep", "#386245", 0.92)
    k("Rock_Shelf", "#8A7C94", 0.9)
    k("Rock_Shelf_Moss", "#627F55", 0.9)
    k("Rock_Peach", "#D8957A", 0.86)
    k("Rock_Warm", "#9C7A92", 0.88)
    k("Rock_GreyViolet_A", "#74678F", 0.9)
    k("Rock_GreyViolet_B", "#584F7E", 0.9)
    k("Rock_GreyViolet_C", "#443D6C", 0.92)
    k("Rock_Deep", "#322D5C", 0.92)
    k("Rock_Indigo", "#25214C", 0.94)
    k("Rock_WetBank", "#5B6D78", 0.7)
    k("Rock_Pebble", "#A99CA0", 0.86)
    # stone
    k("Stone_A", "#BFB6A8", 0.82)
    k("Stone_B", "#9A938D", 0.84)
    k("Stone_Dark", "#6F6B78", 0.86)
    k("Stone_Mossy", "#7F8E78", 0.88)
    k("Stone_Step_Top", "#CDBFAA", 0.82)
    k("Stone_Step_Front", "#A99C8A", 0.86)
    k("Stone_Step_Side", "#8C8590", 0.86)
    k("Stone_Cheek", "#A89E92", 0.84)
    k("Stone_Cheek_Cap", "#C2B49E", 0.82)
    k("Hall_Plinth", "#ABA396", 0.82)
    # lacquer / gold
    k("Vermilion", "#D6402A", 0.45)
    k("Vermilion_Deep", "#A82B1E", 0.5)
    k("Vermilion_Dark", "#7A1E17", 0.55)
    k("Gold", "#F0BE4A", 0.32, 0.55)
    k("Gold_Bright", "#FFD877", 0.28, 0.5, "#FFC24D", 0.3)
    k("Gold_Ridge", "#F5C451", 0.3, 0.45, "#FFB84A", 0.18)
    k("Gold_Rib", "#E9B44A", 0.34, 0.45, "#FFB24A", 0.12)
    k("Plaque_Navy", "#111F47", 0.36)
    k("Plaque_Frame", "#E9B545", 0.3, 0.55, "#FFB94A", 0.15)
    k("Plaque_Text_Gold", "#FFD35E", 0.28, 0.35, "#FFC247", 1.35)
    # glazed tiles
    k("Tile_Jade", "#2FA98D", 0.26)
    k("Tile_Teal", "#1F887E", 0.28)
    k("Tile_Deep", "#17666B", 0.3)
    k("Tile_Alt", "#2B9C8C", 0.26)
    k("Tile_Highlight", "#5FCEAB", 0.24, 0.0, "#3FB89A", 0.1)
    k("Tile_Ridge", "#124750", 0.4)
    k("Roof_Soffit", "#3A2C3D", 0.7)
    # painted beams + dougong
    k("Beam_Blue", "#2C6C96", 0.45)
    k("Beam_Teal", "#2E8E94", 0.45)
    k("Beam_Green", "#2F7D66", 0.45)
    k("Beam_Red", "#B4331F", 0.5)
    k("Dg_Red", "#C23A25", 0.5)
    k("Dg_Teal", "#2B8C8A", 0.5)
    k("Dg_Gold", "#F2C14E", 0.32, 0.5)
    # hall
    k("Hall_Wall", "#F2E8D4", 0.86)
    k("Hall_Wall_Shade", "#DBCBB1", 0.86)
    k("Hall_Wood", "#4C2F2A", 0.6)
    k("Hall_Red", "#C53B28", 0.5)
    k("Hall_Gable", "#F0E3CA", 0.84)
    k("Hall_Glow", "#FFC66E", 0.4, 0.0, "#FFB65A", 3.2)
    k("Hall_Glow_Soft", "#FFD58A", 0.4, 0.0, "#FFC46B", 2.2)
    # pine
    k("Bark_A", "#6B3E2D", 0.88)
    k("Bark_B", "#88553A", 0.86)
    k("Bark_Light", "#A56A45", 0.84)
    k("Pine_Deep", "#1B4E46", 0.86)
    k("Pine_Mid", "#31806C", 0.84)
    k("Pine_Light", "#5CB08C", 0.82)
    # clouds
    k("Cloud_Light", "#FFF3F0", 0.92, 0.0, "#FFE6D8", 0.28)
    k("Cloud_Mid", "#F0DDEC", 0.92, 0.0, "#F3D3E4", 0.16)
    k("Cloud_Shadow", "#C3B2E2", 0.92, 0.0, "#9D8CD0", 0.06)
    # water
    k("Water_Stream", "#3FA6C0", 0.18, 0.0, "#3FA6C0", 0.12)
    k("Water_Basin", "#2E8EAC", 0.15, 0.0, "#2E8EAC", 0.12)
    k("Water_Bed", "#3A5E70", 0.8)
    k("Water_Mist", "#E4F4F9", 0.8, 0.0, "#C9ECFF", 0.30)
    gk.MAT = gk.MAT  # populated in place


# ---------------------------------------------------------------------------
# generated tileable waterfall streak texture
# ---------------------------------------------------------------------------
def make_waterfall_texture(w=64, h=256):
    """Tileable 64 x 256 vertical foam-streak texture, saved to assets/ and packed."""
    u = (np.arange(w) + 0.5) / w
    v = (np.arange(h) + 0.5) / h
    U, V = np.meshgrid(u, v)
    f = (0.52
         + 0.20 * np.sin(TAU * (4 * V + 0.30 * np.sin(TAU * U + 0.4) + 0.30 * U))
         + 0.12 * np.sin(TAU * (9 * V + 0.22 * np.sin(TAU * 2 * U + 1.3) + 0.55 * U) + 0.6)
         + 0.08 * np.sin(TAU * (16 * V + 0.14 * np.sin(TAU * 3 * U + 2.0) + 0.8 * U) + 1.9)
         + 0.05 * np.sin(TAU * (2 * U + 0.25 * np.sin(TAU * 2 * V) + 0.15)))
    f = np.clip(f, 0.0, 1.0)
    stops = np.array([0.0, 0.30, 0.62, 0.88, 1.0])
    cols = np.array([[0.16, 0.47, 0.66], [0.26, 0.64, 0.82], [0.55, 0.84, 0.92],
                     [0.80, 0.94, 0.97], [0.93, 0.98, 0.99]])
    rgb = np.stack([np.interp(f, stops, cols[:, c]) for c in range(3)], axis=-1)
    # the float buffer is scene-linear; Blender encodes to sRGB when saving the PNG
    lin_rgb = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = lin_rgb
    img = bpy.data.images.new("T_WaterfallStreaks", width=w, height=h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.reshape(-1))
    path = os.path.join(ASSETS, "waterfall_streaks.png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.pack()
    img.source = "FILE"
    return img


def make_waterfall_material(img):
    mat = bpy.data.materials.new("Water_Fall_Scroll")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (700, 0)
    bsdf = N.new("ShaderNodeBsdfPrincipled"); bsdf.location = (380, 0)
    bsdf.inputs["Roughness"].default_value = 0.62
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12
    bsdf.inputs["Emission Strength"].default_value = 0.32
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-760, 0)
    mp = N.new("ShaderNodeMapping"); mp.name = "Waterfall_Scroll"; mp.label = "Waterfall_Scroll"
    mp.location = (-540, 0)
    mp.vector_type = "POINT"
    mp.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    mp.inputs["Rotation"].default_value = (0.0, 0.0, 0.0)
    mp.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
    tex = N.new("ShaderNodeTexImage"); tex.location = (-180, 0)
    tex.name = "Streak_Texture"; tex.label = "Streaks (tileable 64x256)"
    tex.image = img
    tex.interpolation = "Linear"
    tex.extension = "REPEAT"
    L.new(tc.outputs["UV"], mp.inputs["Vector"])
    L.new(mp.outputs["Vector"], tex.inputs["Vector"])
    L.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    L.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    L.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat["hex"] = "#7FD0E6"
    # linear downward scroll: v = v_uv + loc_y; loc_y 0 -> -3.0 over 120 frames = 3 full periods
    for frame, val in ((1, 0.0), (CLOUD_FRAMES + 1, -WATER_SCROLL_PERIODS)):
        mp.inputs["Location"].default_value = (0.0, val, 0.0)
        nt.keyframe_insert(data_path='nodes["Waterfall_Scroll"].inputs[1].default_value', index=1, frame=frame)
    act = nt.animation_data.action
    act.name = "Waterfall_Scroll_120f"
    for fc in iter_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.extrapolation = "LINEAR"
    return mat


def iter_fcurves(action):
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])) > 0:
        for fc in action.fcurves:
            yield fc
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    yield fc


# ---------------------------------------------------------------------------
# rock base
# ---------------------------------------------------------------------------
def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi:
            inside = not inside
        j = i
    return inside


def signed_area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))


def shelf_height(x, y):
    return 0.165 + 0.026 * math.sin(3.1 * x + 0.7) * math.cos(2.3 * y - 0.4) + 0.010 * math.sin(9.0 * x + 2.0 * y)


def plat_height(x, y):
    return Z_PLATEAU + 0.0025 * math.sin(6.3 * x + 1.1) * math.cos(4.7 * y - 0.3)


def triangulate_zone(poly, height_fn, spacing, rng, key_prefix, inset=0.055, jitter=0.42, extra=()):
    """Delaunay-triangulate a simple CCW polygon: boundary constraints + interior jittered grid.

    Returns (points list[(x,y,z)], triangles [(i,j,k) CCW], boundary_count)."""
    n = len(poly)
    pts = [(float(x), float(y)) for x, y in poly]
    edges = [(i, (i + 1) % n) for i in range(n)]
    # interior candidates: jittered grid
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def far_enough(px, py):
        for b in poly:
            if math.hypot(px - b[0], py - b[1]) < inset:
                return False
        for q in pts:
            if math.hypot(px - q[0], py - q[1]) < inset * 0.95:
                return False
        return True

    gy = y0 + spacing * 0.5
    while gy < y1:
        gx = x0 + spacing * 0.5
        while gx < x1:
            px = gx + rng.uniform(-jitter, jitter) * spacing
            py = gy + rng.uniform(-jitter, jitter) * spacing
            if point_in_poly(px, py, poly) and far_enough(px, py):
                # keep inside with a margin from every polygon edge
                if all(math.hypot(px - b[0], py - b[1]) > inset for b in poly) and point_in_poly(px, py, [(x, y) for x, y in poly]):
                    dmin = min(dist_point_seg(px, py, poly[i], poly[(i + 1) % n]) for i in range(n))
                    if dmin > inset:
                        pts.append((px, py))
            gx += spacing
        gy += spacing
    for (px, py) in extra:
        if far_enough(px, py):
            pts.append((float(px), float(py)))
    out = delaunay_2d_cdt([Vector(p) for p in pts], edges, [], 0, 1e-7, False)
    ov, of = out[0], out[2]
    tris = []
    for f in of:
        a, b, c = f
        pa, pb, pc = ov[a], ov[b], ov[c]
        area2 = (pb.x - pa.x) * (pc.y - pa.y) - (pb.y - pa.y) * (pc.x - pa.x)
        if abs(area2) < 1e-10:
            continue
        cx, cy = (pa.x + pb.x + pc.x) / 3.0, (pa.y + pb.y + pc.y) / 3.0
        if not point_in_poly(cx, cy, poly):
            continue
        if area2 < 0:
            tris.append((a, c, b))
        else:
            tris.append((a, b, c))
    return [(p.x, p.y, height_fn(p.x, p.y)) for p in ov], tris, n


def dist_point_seg(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-15:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def stream_center_x(y):
    t = max(0.0, min(1.0, (STREAM_HEAD[1] - y) / STREAM_LEN))
    return STREAM_HEAD[0] + (WATERFALL_TOP[0] - STREAM_HEAD[0]) * t ** 2.2


def rock_top_plateau_mat(cen, nrm):
    x, y = cen.x, cen.y
    # damp wet gravel along the stream course and under the gate/stair corridor
    if -0.47 < y < 0.34 and x > 0.46 and abs(x - stream_center_x(y)) < 0.105:
        return "Rock_WetBank"
    v = math.sin(x * 5.1 + 1.0) * math.cos(y * 4.3 + 0.4) + 0.5 * math.sin(x * 11.0 - y * 7.0)
    if v > 0.55:
        return "Rock_Moss_Light"
    if v < -0.55:
        return "Rock_Moss_Deep"
    return "Rock_Moss"


def rock_top_shelf_mat(cen, nrm):
    v = math.sin(cen.x * 4.5 + 0.3) + math.cos(cen.y * 5.5 + 1.1) + 0.5 * math.sin(cen.x * 9 + cen.y * 8)
    if v > 0.65:
        return "Rock_Moss_Deep"
    if v > 0.15:
        return "Rock_Shelf_Moss"
    if v < -0.7:
        return "Rock_Warm"
    return "Rock_Shelf"


def _interp_chain(ch, x, y):
    """Piecewise-linear value along a 3D chain sorted in one coordinate (x or y, whichever varies)."""
    use_x = abs(ch[-1][0] - ch[0][0]) > abs(ch[-1][1] - ch[0][1])
    key = (lambda p: p[0]) if use_x else (lambda p: p[1])
    pts = sorted(ch, key=key)
    v = x if use_x else y
    if v <= key(pts[0]):
        return pts[0][2]
    for p0, p1 in zip(pts, pts[1:]):
        if key(p0) <= v <= key(p1):
            t = (v - key(p0)) / (key(p1) - key(p0) + 1e-12)
            return p0[2] + (p1[2] - p0[2]) * t
    return pts[-1][2]


BOTTOM_CHAINS = {
    "front_plat": [(-0.78, -0.75, -0.18), (-0.30, -0.75, -0.26), (0.12, -0.75, -0.34), (0.49, -0.75, -0.40)],
    "right": [(1.0, 0.224, -0.52), (1.0, 0.42, -0.46), (1.0, 0.62, -0.40), (1.0, 0.75, -0.34)],
    "back_plat": [(0.50, 0.75, -0.34), (0.0, 0.75, -0.31), (-0.50, 0.75, -0.28)],
    "shelf_back": [(-0.56, 0.75, -0.27), (-0.75, 0.75, -0.235), (-1.0, 0.75, -0.20)],
    "shelf_left": [(-1.0, 0.75, -0.20), (-1.0, 0.0, -0.14), (-1.0, -0.75, -0.08)],
    "shelf_front": [(-1.0, -0.75, -0.08), (-0.86, -0.75, -0.16)],
}
LIP_KEYS = {(round(lx, 5), round(ly, 5)) for lx, ly in LIP}
ROCK_CENTRE = Vector((0.06, -0.02))
TAPER_PLAT = 0.38
TAPER_SHELF = 0.42
APEX = Vector((0.10, -0.05, -0.40))


def outer_bottom_z(x, y):
    """Bottom ring elevation: the sheer cliff prow reaches z = -0.60 along the lip while the
    rest of the underside rises to -0.10..-0.40, leaving open sky for the cloud sea beneath."""
    if (round(x, 5), round(y, 5)) in LIP_KEYS:
        return Z_CLIFF_BOTTOM
    if abs(y + 0.75) < 0.005 and x > -0.86:
        return _interp_chain(BOTTOM_CHAINS["front_plat"], x, y)
    if abs(x - 1.0) < 0.005:
        return _interp_chain(BOTTOM_CHAINS["right"], x, y)
    if abs(y - 0.75) < 0.005 and x >= -0.50:
        return _interp_chain(BOTTOM_CHAINS["back_plat"], x, y)
    if abs(y - 0.75) < 0.005:
        return _interp_chain(BOTTOM_CHAINS["shelf_back"], x, y)
    if abs(x + 1.0) < 0.005:
        return _interp_chain(BOTTOM_CHAINS["shelf_left"], x, y)
    return _interp_chain(BOTTOM_CHAINS["shelf_front"], x, y)


def build_rock(coll, root):
    rng = random.Random(4201)
    mb = MB()
    # ---- plateau top (z = 0.44)
    p_poly = PLAT_LOOP
    assert signed_area(p_poly) > 0
    extra_p = [(0.2, -0.45), (0.6, -0.15), (0.3, 0.2), (-0.2, 0.25), (0.55, 0.55), (-0.2, -0.3), (0.35, -0.62)]
    p_pts, p_tris, n_p = triangulate_zone(p_poly, plat_height, 0.155, rng, "P", inset=0.045, jitter=0.38, extra=extra_p)
    p_idx = [mb.add((x, y, Z_PLATEAU), key=("P", round(x, 5), round(y, 5))) for (x, y, z) in p_pts]
    for a_, b_, c_ in p_tris:
        pa, pb, pc = Vector(p_pts[a_]), Vector(p_pts[b_]), Vector(p_pts[c_])
        nrm = (pb - pa).cross(pc - pa).normalized()
        cen = (pa + pb + pc) / 3.0
        mb.face((p_idx[a_], p_idx[b_], p_idx[c_]), rock_top_plateau_mat(cen, nrm))
    # ---- shelf top (low mossy terrace on the left)
    s_poly = SHELF_LOOP
    assert signed_area(s_poly) > 0
    s_pts, s_tris, n_s = triangulate_zone(s_poly, shelf_height, 0.14, rng, "S", inset=0.032, jitter=0.36)
    s_idx = [mb.add((x, y, z), key=("S", round(x, 5), round(y, 5))) for (x, y, z) in s_pts]
    for a_, b_, c_ in s_tris:
        pa, pb, pc = Vector(s_pts[a_]), Vector(s_pts[b_]), Vector(s_pts[c_])
        nrm = (pb - pa).cross(pc - pa).normalized()
        cen = (pa + pb + pc) / 3.0
        mb.face((s_idx[a_], s_idx[b_], s_idx[c_]), rock_top_shelf_mat(cen, nrm))
    # ---- sloped ledge band between plateau seam and shelf foot (one faceted quad per segment)
    seam_top = [mb.add((x, y, Z_PLATEAU), key=("P", round(x, 5), round(y, 5))) for x, y in SEAM]
    seam_bot = [mb.add((x, y, shelf_height(x, y)), key=("S", round(x, 5), round(y, 5))) for x, y in SHELF_SEAM]
    for i in range(len(SEAM) - 1):
        mb.face((seam_top[i], seam_top[i + 1], seam_bot[i + 1], seam_bot[i]),
                "Rock_Peach" if i % 2 == 0 else "Rock_Warm")

    # ---- outer boundary loop (CCW): plateau chain, lip, right, back, then shelf chain back to L0
    plat_chain = ([(-0.78, -0.75), (-0.30, -0.75), (0.12, -0.75), (0.49, -0.75)] + LIP +
                  [(1.0, 0.224), (1.0, 0.42), (1.0, 0.62), (1.0, 0.75), (0.50, 0.75), (0.0, 0.75), (-0.50, 0.75)])
    shelf_chain = [(-0.56, 0.75), (-0.75, 0.75), (-1.0, 0.75), (-1.0, 0.50), (-1.0, 0.25), (-1.0, 0.0),
                   (-1.0, -0.25), (-1.0, -0.50), (-1.0, -0.75), (-0.86, -0.75)]
    outer = plat_chain + shelf_chain
    kinds = ["plat"] * len(plat_chain) + ["shelf"] * len(shelf_chain)
    # mark the two boundary junction columns explicitly
    kinds[0] = "plat"
    kinds[len(plat_chain) - 1] = "plat"
    lip_keys = {(round(lx, 5), round(ly, 5)) for lx, ly in LIP}
    for i, (px, py) in enumerate(outer):
        if (round(px, 5), round(py, 5)) in lip_keys:
            kinds[i] = "lip"
    n = len(outer)
    edge_n = []
    for i in range(n):
        a_, b_ = outer[i], outer[(i + 1) % n]
        dx, dy = b_[0] - a_[0], b_[1] - a_[1]
        L = math.hypot(dx, dy)
        edge_n.append((-dy / L, dx / L))   # inward normal for a CCW loop
    rows = [None] * n
    for i, (px, py) in enumerate(outer):
        n_in = Vector((edge_n[i - 1][0] + edge_n[i][0], edge_n[i - 1][1] + edge_n[i][1]))
        n_in.normalize()
        tan = Vector((-n_in.y, n_in.x))
        kind = kinds[i]
        if kind in ("plat", "lip"):
            top = mb.add((px, py, Z_PLATEAU), key=("P", round(px, 5), round(py, 5)))
            ztop = Z_PLATEAU
        else:
            top = mb.add((px, py, shelf_height(px, py)), key=("S", round(px, 5), round(py, 5)))
            ztop = shelf_height(px, py)
        zb = outer_bottom_z(px, py)
        if kind == "lip":
            specs = [(0.085, 0.085, -0.004), (0.30, 0.29, 0.010), (0.62, 0.60, 0.028), (1.0, 1.0, 0.030)]
        elif kind == "plat":
            specs = [(0.09, 0.11, 0.38), (0.30, 0.29, 0.38), (0.62, 0.60, 0.38), (1.0, 1.0, 0.38)]
        else:
            specs = [(0.20, 0.22, 0.42), (0.48, 0.50, 0.42), (0.76, 0.78, 0.42), (1.0, 1.0, 0.42)]
        dp = Vector((ROCK_CENTRE.x - px, ROCK_CENTRE.y - py))
        inw_bot = 0.030
        row = [top]
        for fi, (fz, fxy, tpr) in enumerate(specs):
            z = ztop + (zb - ztop) * fz + (rng.uniform(-0.012, 0.012) if 0 < fi < 3 else 0.0)
            if kind == "lip":
                tj = rng.uniform(-0.010, 0.010) if fi < 3 else 0.0
                inw = max(0.0, tpr)
                qx = px - n_in.x * inw + tan.x * tj
                qy = py - n_in.y * inw + tan.y * tj
            else:
                tj = rng.uniform(-0.012, 0.012) if fi < 3 else 0.0
                qx = px + dp.x * (tpr * fxy) + tan.x * tj * (1.0 - 0.5 * fxy)
                qy = py + dp.y * (tpr * fxy) + tan.y * tj * (1.0 - 0.5 * fxy)
            qx = min(1.0, max(-1.0, qx))
            qy = min(0.75, max(-0.75, qy))
            row.append(mb.add((qx, qy, z)))
        rows[i] = row
    # wall bands: every neighbouring column pair shares five rows -> watertight strip
    for i in range(n):
        j = (i + 1) % n
        ra, rb = rows[i], rows[j]
        ia = {"lip": 0, "plat": 1, "shelf": 2}[kinds[i]]
        ib = {"lip": 0, "plat": 1, "shelf": 2}[kinds[j]]
        # four faceted strata bands; neighbouring columns alternate two close tones for a chiselled face
        rb_ = rng.random()
        if ia == 2 and ib == 2:
            mats = ["Rock_Shelf" if rb_ < 0.6 else "Rock_Warm", "Rock_GreyViolet_A" if rb_ < 0.6 else "Rock_GreyViolet_B",
                    "Rock_GreyViolet_B", "Rock_GreyViolet_C" if rb_ < 0.5 else "Rock_Deep"]
        else:
            mats = ["Rock_Peach" if rb_ < 0.72 else "Rock_Warm",
                    "Rock_GreyViolet_A" if rb_ < 0.55 else "Rock_GreyViolet_B",
                    "Rock_GreyViolet_B" if rb_ < 0.62 else "Rock_GreyViolet_C",
                    "Rock_GreyViolet_C" if rb_ < 0.35 else "Rock_Deep"]
        for k in range(4):
            mb.face((ra[k], ra[k + 1], rb[k + 1], rb[k]), mats[k])
    # ---- underside: bottom ring -> inner ring -> apex
    bot_ring = [rows[i][4] for i in range(n)]
    apex = APEX.copy()
    inner = []
    for i in range(n):
        p = Vector(mb.v[bot_ring[i]])
        q = Vector((p.x + (apex.x - p.x) * 0.52, p.y + (apex.y - p.y) * 0.52,
                    p.z + (apex.z - p.z) * 0.58 + rng.uniform(-0.012, 0.012)))
        inner.append(mb.add(q))
    ap = mb.add((apex.x, apex.y, apex.z))
    for i in range(n):
        j = (i + 1) % n
        mb.face((bot_ring[i], bot_ring[j], inner[j], inner[i]), "Rock_GreyViolet_C" if i % 3 else "Rock_Deep")
        mb.face((inner[i], inner[j], ap), "Rock_Deep" if i % 3 else "Rock_Indigo")
    obj = mb.build("Rock_Base", coll, parent=root)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bad = [e for e in bm.edges if len(e.link_faces) != 2]
    nonman = len(bad)
    for e in bad[:12]:
        print("   BAD EDGE", [tuple(round(c, 4) for c in v.co) for v in e.verts], "faces", len(e.link_faces))
    bm.free()
    print(f"  Rock_Base: {len(obj.data.vertices)} verts, {len(obj.data.polygons)} tris, non-manifold edges {nonman}")
    return obj, nonman


def build_stream_and_waterfall(coll, root, water_mat, img):
    """Plateau stream, basin, pebbles, the UV-scrolled waterfall ribbon and its mist puffs."""
    # ---- stream water ribbon following the curved channel centreline down to the lip notch
    ys = [0.20, 0.115, 0.03, -0.055, -0.14, -0.225, -0.31, -0.405]
    mb = MB()
    left, right = [], []
    for i, y in enumerate(ys):
        cx = stream_center_x(y)
        hw = 0.036 + 0.020 * (i / (len(ys) - 1)) ** 1.2
        z = 0.4475 if i < len(ys) - 1 else 0.4445
        left.append((cx - hw, y, z))
        right.append((cx + hw, y, z))
    mb.merge(_strip_mb(left, right, "Water_Stream"))
    bed = MB()
    bl, br = [], []
    for i, y in enumerate(ys[:-1]):
        cx = stream_center_x(y)
        hw = 0.056 + 0.022 * (i / (len(ys) - 1))
        bl.append((cx - hw, y, Z_PLATEAU + 0.0035))
        br.append((cx + hw, y, Z_PLATEAU + 0.0035))
    bed.merge(_strip_mb(bl, br, "Rock_WetBank"))
    # basin: shallow faceted pool at the spring head
    bx, by = STREAM_HEAD[0] - 0.012, STREAM_HEAD[1] + 0.085
    rim, pool = [], []
    for k in range(8):
        a = TAU * (k + 0.5) / 8
        rim.append((bx + 0.108 * math.cos(a), by + 0.088 * math.sin(a), Z_PLATEAU + 0.004))
        pool.append((bx + 0.082 * math.cos(a), by + 0.064 * math.sin(a), Z_PLATEAU + 0.0065))
    mb.merge(_fan_mb(pool, (bx, by, Z_PLATEAU + 0.007), "Water_Basin"))
    bed.merge(_fan_mb(rim, (bx, by, Z_PLATEAU + 0.003), "Rock_WetBank"))
    mb.build("Stream_Water", coll, parent=root, recalc=False)
    bed.build("Stream_Bed", coll, parent=root, recalc=False)
    # bank pebbles along the stream
    peb = MB()
    prng = random.Random(771)
    for k, y in enumerate((0.10, -0.02, -0.15, -0.27, -0.37)):
        for sgn in (-1, 1):
            if y < -0.30 and sgn == 1:
                continue
            px = stream_center_x(y) + sgn * (0.072 + 0.020 * (k / 4.0) + prng.uniform(0.0, 0.016))
            rr = prng.uniform(0.019, 0.030)
            mb_ico(peb, (px, y + prng.uniform(-0.018, 0.018), Z_PLATEAU + rr * 0.35), (rr, rr * 0.85, rr * 0.6), 1,
                   mat_fn=lambda c, n: "Rock_Pebble" if n.z > 0.2 else "Rock_GreyViolet_A", rng=prng, jitter=0.14)
    peb.build("Stream_Pebbles", coll, parent=root)

    # ---- waterfall ribbon with UVs
    rows_n, cols_n = 16, 6
    top = Vector((WATERFALL_TOP[0], WATERFALL_TOP[1], Z_PLATEAU + 0.004))
    tangent = Vector((-LIP_OUT_N.y, LIP_OUT_N.x, 0.0))   # along the lip, +x-ish
    drop = (Z_PLATEAU + 0.004) - Z_CLIFF_BOTTOM
    verts, uvs, faces = [], [], []
    wrng = random.Random(915)
    for r in range(rows_n):
        t = r / (rows_n - 1)
        z = (Z_PLATEAU + 0.004) - drop * t
        arc = 0.010 + 0.132 * t ** 1.65
        cx = top.x + LIP_OUT_N.x * arc + 0.012 * math.sin(3.3 * t + 0.4)
        cy = top.y + LIP_OUT_N.y * arc
        hw = 0.050 + 0.045 * t ** 1.30
        for c in range(cols_n):
            u = -1.0 + 2.0 * c / (cols_n - 1)
            wob = 1.0 + 0.07 * math.sin(5.0 * u + 3.1 * r + 0.7)
            bow = 0.011 * (1.0 - u * u) * math.sin(2.7 * r + 0.9) + wrng.uniform(-0.004, 0.004)
            px = cx + tangent.x * u * hw * wob + LIP_OUT_N.x * bow
            py = cy + tangent.y * u * hw * wob + LIP_OUT_N.y * bow
            # stay inside the footprint
            px = min(0.992, max(-0.992, px))
            py = min(0.742, max(-0.742, py))
            verts.append((px, py, z))
            uvs.append((0.5 + 0.44 * u, 2.0 * t))
    for r in range(rows_n - 1):
        for c in range(cols_n - 1):
            a = r * cols_n + c
            b = a + 1
            d = a + cols_n
            e = d + 1
            faces.append(((a, e, b), (a, d, e)))
    mesh = bpy.data.meshes.new("Waterfall")
    loop_uv = []
    loop_verts = []
    for quad in faces:
        for tri in quad:
            for a in tri:
                loop_verts.append(verts[a])
                loop_uv.append(uvs[a])
    mesh.from_pydata(loop_verts, [], [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(loop_verts) // 3)])
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for li, uv in enumerate(loop_uv):
        uv_layer.data[li].uv = uv
    mesh.materials.append(water_mat)
    for poly in mesh.polygons:
        poly.material_index = 0
        poly.use_smooth = False
    mesh.update()
    wf = bpy.data.objects.new("Waterfall", mesh)
    coll.objects.link(wf)
    wf.parent = root
    # ---- mist / foam puffs at the cloud-line foot
    mist = MB()
    mrng = random.Random(330)
    foot = top + LIP_OUT_N * 0.142
    puffs = [((0.0, 0.0, -0.585), (0.060, 0.045, 0.030)), ((-0.040, 0.012, -0.575), (0.045, 0.036, 0.026)),
             ((0.042, -0.008, -0.578), (0.048, 0.038, 0.026)), ((0.010, -0.030, -0.545), (0.036, 0.030, 0.028)),
             ((-0.012, 0.026, -0.540), (0.034, 0.028, 0.024)), ((0.0, 0.004, -0.610), (0.070, 0.050, 0.026))]
    for (dx, dy, dz), rad in puffs:
        mb_ico(mist, (foot.x + dx, foot.y + dy, dz), rad, 1,
               mat_fn=lambda c, n: "Water_Mist" if n.z > -0.2 else "Cloud_Light", rng=mrng, jitter=0.16)
    mist.build("Waterfall_Mist", coll, parent=root)
    print(f"  Waterfall built: drop {drop:.4f} m, top z {(Z_PLATEAU + 0.004):.4f}, bottom z {Z_CLIFF_BOTTOM:.4f}")
    return wf


def _strip_mb(left, right, mat):
    mb = MB()
    L = [mb.add(p) for p in left]
    R = [mb.add(p) for p in right]
    for i in range(len(L) - 1):
        mb.face((L[i], L[i + 1], R[i + 1], R[i]), mat)
    return mb


def _fan_mb(ring, centre, mat):
    mb = MB()
    c = mb.add(centre)
    idx = [mb.add(p) for p in ring]
    for i in range(len(idx)):
        mb.face((c, idx[i], idx[(i + 1) % len(idx)]), mat)
    return mb


# ---------------------------------------------------------------------------
# paifang archway (gate-local frame: foot at z=0, x right, y back)
# ---------------------------------------------------------------------------
DG_MATS = ("Dg_Red", "Dg_Teal", "Dg_Gold")
TILE_MATS = {
    "eave": "Tile_Deep", "alt": "Tile_Teal", "mid": "Tile_Teal", "top": "Tile_Jade",
    "skirt": "Tile_Jade", "eave_end": "Tile_Teal", "upper": "Tile_Jade", "upper_top": "Tile_Teal",
    "fascia": "Tile_Ridge", "soffit": "Roof_Soffit", "rib": "Tile_Highlight",
    "ridge": "Gold_Ridge", "hip": "Gold_Ridge", "ornament": "Gold_Bright", "jewel": "Gold_Bright",
    "gable": "Hall_Gable", "barge": "Gold_Ridge",
}
GATE_INFO = {}


def build_paifang(coll, root, plaque_font):
    G = (GATE_X, GATE_Y, Z_PLATEAU)
    # ---------------- plinths
    mb = MB()
    for x in (-0.50, -0.20, 0.20, 0.50):
        mb_box(mb, (x, 0.0, 0.032), (0.132, 0.126, 0.064), "Stone_B", top_mat="Stone_A",
               bottom_mat="Stone_Dark")
        mb_box(mb, (x, 0.0, 0.076), (0.108, 0.102, 0.026), "Stone_A", top_mat="Stone_Step_Top",
               top_scale=0.86)
    mb.build("Paifang_Plinths", coll, parent=root, location=G)
    # ---------------- columns
    mb = MB()
    for x, ztop in ((-0.50, 0.640), (0.50, 0.640), (-0.20, 0.990), (0.20, 0.990)):
        mb_box(mb, (x, 0.0, (0.089 + ztop) * 0.5), (0.062, 0.062, ztop - 0.089), "Vermilion",
               front_mat="Vermilion", left_mat="Vermilion_Deep", right_mat="Vermilion_Deep", back_mat="Vermilion_Deep")
        mb_box(mb, (x, 0.0, 0.100), (0.076, 0.076, 0.022), "Gold", top_mat="Gold_Ridge")
        mb_box(mb, (x, 0.0, ztop - 0.012), (0.074, 0.074, 0.024), "Gold", top_mat="Gold_Ridge")
    mb.build("Paifang_Columns", coll, parent=root, location=G)

    # ---------------- beams, purlins, medallions, spandrels
    mb = MB()
    # centre lower beam (under the plaque)
    mb_box(mb, (0.0, 0.0, 0.6325), (0.49, 0.086, 0.065), "Beam_Teal", top_mat="Beam_Green")
    for sx in (-1, 1):
        mb_box(mb, (sx * 0.228, 0.0, 0.6325), (0.026, 0.094, 0.073), "Gold", top_mat="Gold_Ridge")
    mb_octa(mb, (0.0, -0.050, 0.6325), (0.020, 0.012, 0.024), "Gold_Bright")
    mb_octa(mb, (0.0, 0.050, 0.6325), (0.020, 0.012, 0.024), "Gold_Bright")
    # centre upper beam (above the plaque)
    mb_box(mb, (0.0, 0.0, 0.955), (0.53, 0.096, 0.060), "Beam_Blue", top_mat="Beam_Teal")
    for sx in (-1, 1):
        mb_box(mb, (sx * 0.246, 0.0, 0.955), (0.028, 0.104, 0.068), "Gold", top_mat="Gold_Ridge")
        mb_box(mb, (sx * 0.12, -0.050, 0.955), (0.07, 0.008, 0.034), "Beam_Green")
        mb_box(mb, (sx * 0.12, 0.050, 0.955), (0.07, 0.008, 0.034), "Beam_Green")
    mb_octa(mb, (0.0, -0.052, 0.955), (0.024, 0.014, 0.026), "Gold_Bright")
    # side bays
    for sx in (-1, 1):
        # lower tie beam with gold caps and a medallion
        mb_box(mb, (sx * 0.355, 0.0, 0.5275), (0.365, 0.076, 0.055), "Beam_Red", top_mat="Vermilion_Deep")
        for ex in (0.188, 0.522):
            mb_box(mb, (sx * ex, 0.0, 0.5275), (0.030, 0.084, 0.063), "Gold", top_mat="Gold_Ridge")
        mb_box(mb, (sx * 0.355, 0.0, 0.5275), (0.11, 0.080, 0.030), "Beam_Blue")
        for fy in (-1, 1):
            mb_octa(mb, (sx * 0.355, fy * 0.044, 0.5275), (0.026, 0.014, 0.030), "Gold_Bright")
        # upper beam
        mb_box(mb, (sx * 0.36, 0.0, 0.610), (0.405, 0.086, 0.050), "Beam_Teal", top_mat="Beam_Blue")
        for ex in (0.172, 0.548):
            mb_box(mb, (sx * ex, 0.0, 0.610), (0.026, 0.094, 0.058), "Gold", top_mat="Gold_Ridge")
        mb_box(mb, (sx * 0.36, -0.045, 0.610), (0.12, 0.008, 0.024), "Beam_Green")
        # purlin over the dougong (runs from beside the plaque to the outer eave bracket)
        mb_box(mb, (sx * 0.412, 0.0, 0.7085), (0.385, 0.086, 0.021), "Vermilion_Deep", top_mat="Gold_Ridge")
        # spandrels (que ti) under the lower tie beam at both columns
        for px, dirx in ((0.20, 1), (0.50, -1)):
            xa, xb = sorted((sx * px, sx * (px + dirx * 0.085)))
            poly = [(xa, 0.556), (xb, 0.556), (sx * px, 0.478)]
            mb.merge(_y_prism(poly, -0.028, 0.028, "Gold_Ridge", "Dg_Gold"))
    # centre purlin over the dougong
    mb_box(mb, (0.0, 0.0, 1.0595), (0.60, 0.090, 0.021), "Vermilion_Deep", top_mat="Gold_Ridge")
    # centre spandrels (que ti) under the lower beam beside the inner columns
    for sx in (-1, 1):
        poly = [(sx * 0.20, 0.601), (sx * 0.285, 0.601), (sx * 0.20, 0.520)]
        mb.merge(_y_prism(poly, -0.030, 0.030, "Gold_Ridge", "Dg_Gold"))
    mb.build("Paifang_Beams", coll, parent=root, location=G)

    # ---------------- plaque board + gold frame
    mb = MB()
    mb_box(mb, (0.0, -0.040, 0.795), (0.40, 0.036, 0.24), "Plaque_Navy", top_mat="Plaque_Navy", bottom_mat="Plaque_Navy")
    # gold frame (proud of the board face at y = -0.058)
    mb_box(mb, (0.0, -0.042, 0.922), (0.436, 0.050, 0.016), "Plaque_Frame", top_mat="Gold_Bright")
    mb_box(mb, (0.0, -0.042, 0.668), (0.436, 0.050, 0.016), "Plaque_Frame", top_mat="Gold_Bright")
    mb_box(mb, (-0.210, -0.042, 0.795), (0.016, 0.050, 0.238), "Plaque_Frame", top_mat="Gold_Bright")
    mb_box(mb, (0.210, -0.042, 0.795), (0.016, 0.050, 0.238), "Plaque_Frame", top_mat="Gold_Bright")
    for cx in (-0.210, 0.210):
        for cz in (0.668, 0.922):
            mb_octa(mb, (cx, -0.070, cz), (0.013, 0.008, 0.013), "Gold_Bright")
    mb.build("Paifang_Plaque_Board", coll, parent=root, location=G)

    # ---------------- live FONT plaque text
    cu = bpy.data.curves.new("Plaque_Text", "FONT")
    cu.body = "昆仑"
    cu.font = plaque_font
    cu.size = 0.2
    cu.extrude = 0.010
    cu.resolution_u = 4
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.fill_mode = "BOTH"
    cu.space_character = 1.0
    txt = bpy.data.objects.new("Plaque_Text", cu)
    coll.objects.link(txt)
    txt.parent = root
    txt.rotation_euler = Euler((math.pi / 2, 0.0, 0.0), "XYZ")   # local XY -> world XZ, local +Z -> world -Y
    cu.materials.append(gk.MAT["Plaque_Text_Gold"])
    # fit the pair to 0.270 m wide, centred on the board (gate-local x=0, z=0.795).
    # Curve extrusion is symmetric (+-extrude/2 along local Z), and rot X=90 maps local +Z to world -Y,
    # so the slab spans world y in [origin_y - e/2, origin_y + e/2].
    e_half = cu.extrude * 0.5
    origin_y = GATE_Y - 0.058 - 0.002 + e_half        # 2 mm proud of the navy board face
    txt.location = (GATE_X, origin_y, Z_PLATEAU + 0.795)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = txt.evaluated_get(dg)
    me = ev.to_mesh()
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    ev.to_mesh_clear()
    target_w = 0.320
    cu.size = 0.2 * target_w / (max(xs) - min(xs))
    dg.update()
    ev = txt.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    wxs = [mw @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    # centre the evaluated glyph bbox on the plaque centre
    cx_w = 0.5 * (min(p.x for p in wxs) + max(p.x for p in wxs))
    cz_w = 0.5 * (min(p.z for p in wxs) + max(p.z for p in wxs))
    txt.location.x += GATE_X - cx_w
    txt.location.z += (Z_PLATEAU + 0.795) - cz_w
    dg.update()
    ev = txt.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    ntxt = len(me.loop_triangles)
    nv = len(me.vertices)
    mw = ev.matrix_world.copy()
    wxs = [mw @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    tb = {"x": (min(p.x for p in wxs), max(p.x for p in wxs)), "y": (min(p.y for p in wxs), max(p.y for p in wxs)),
          "z": (min(p.z for p in wxs), max(p.z for p in wxs)), "tris": ntxt, "verts": nv, "size": round(cu.size, 5)}
    print(f"  Plaque_Text: size {cu.size:.5f}, {ntxt} tris, world bbox x {tb['x'][0]:.4f}..{tb['x'][1]:.4f} "
          f"y {tb['y'][0]:.4f}..{tb['y'][1]:.4f} z {tb['z'][0]:.4f}..{tb['z'][1]:.4f}")
    GATE_INFO["text_bbox"] = tb

    # ---------------- dougong sets (11): 5 centre, 3 left, 3 right
    sets = []
    for i, x in enumerate((-0.20, -0.10, 0.0, 0.10, 0.20)):
        mb = MB()
        ztop = add_dougong(mb, 0.0, 0.0, 0.0, DG_MATS)
        ob = mb.build(f"Dougong_C{i + 1}", coll, parent=root, location=(GATE_X + x, GATE_Y, Z_PLATEAU + 0.985))
        sets.append(ob.name)
    for side, sgn in (("L", -1), ("R", 1)):
        for i, x in enumerate((0.262, 0.370, 0.478)):
            mb = MB()
            ztop = add_dougong(mb, 0.0, 0.0, 0.0, DG_MATS)
            ob = mb.build(f"Dougong_{side}{i + 1}", coll, parent=root, location=(GATE_X + sgn * x, GATE_Y, Z_PLATEAU + 0.635))
            sets.append(ob.name)
    GATE_INFO["dougong_sets"] = sets
    GATE_INFO["dougong_top"] = round(0.985 + ztop, 4)

    # ---------------- three glazed roof caps
    # centre roof: eave 1.068, ridge at 1.334 -> chiwen and jewel apex both land on 1.400
    mb = MB()
    zr, ztop = add_hip_cap(mb, 0.0, 0.0, 1.068, 0.325, 0.085, 0.266, 0.185, 0.036, 4, 3, TILE_MATS,
                           ribs=7, corner_horns=True, chiwen=True, jewel_apex=GATE_H - 0.0)
    roof_c = mb.build("Paifang_Roof_Centre", coll, parent=root, location=G)
    GATE_INFO["centre_roof"] = (zr, ztop)
    for side, sgn in (("L", -1), ("R", 1)):
        mb = MB()
        zr, ztop = add_hip_cap(mb, 0.0, 0.0, 0.718, 0.172, 0.084, 0.185, 0.100, 0.030, 4, 3, TILE_MATS,
                               ribs=5, corner_horns=True, chiwen=True, jewel_apex=None)
        mb.build(f"Paifang_Roof_{side}", coll, parent=root, location=(GATE_X + sgn * 0.415, GATE_Y, Z_PLATEAU))
    # measure actual gate top from the built objects
    zmax = -1e9
    for o in coll.objects:
        if o.name.startswith("Paifang_") or o.name.startswith("Dougong_"):
            for v in o.data.vertices:
                zmax = max(zmax, v.co.z + Z_PLATEAU)
    print(f"  Paifang highest vertex: z = {zmax:.5f} (target {GATE_TOP_Z:.5f}, height {zmax - Z_PLATEAU:.5f})")
    GATE_INFO["height"] = zmax - Z_PLATEAU
    GATE_INFO["top_z"] = zmax


def _y_prism(poly_xz, y0, y1, mat_front, mat_side):
    """Extrude a polygon given in the XZ plane along Y (front face at y0)."""
    mb = MB()
    front = [mb.add((x, y0, z)) for x, z in poly_xz]
    back = [mb.add((x, y1, z)) for x, z in poly_xz]
    mb.face(front, mat_front)
    mb.face(list(reversed(back)), mat_side)
    n = len(poly_xz)
    for i in range(n):
        j = (i + 1) % n
        mb.face((front[i], front[j], back[j], back[i]), mat_side)
    return mb


# ---------------------------------------------------------------------------
# stairs + cheek walls + hall terrace + entry steps
# ---------------------------------------------------------------------------
def build_stairs(coll, root):
    x0 = GATE_X - STEP_W * 0.5
    for i in range(STEP_COUNT):
        y0 = STEP_FRONT_Y + i * STEP_RUN
        top = Z_PLATEAU + (i + 1) * STEP_RISE
        mb = MB()
        cx, cy = x0 + STEP_W * 0.5, y0 + STEP_RUN * 0.5
        # body block down to the plateau (slightly buried)
        mb_box(mb, (cx, cy, (top - 0.012 + Z_PLATEAU - 0.02) * 0.5),
               (STEP_W, STEP_RUN, (top - 0.012) - (Z_PLATEAU - 0.02)), "Stone_Step_Front",
               top_mat="Stone_Step_Side", left_mat="Stone_Step_Side", right_mat="Stone_Step_Side",
               bottom_mat="Stone_Dark")
        # tread slab with a chamfered nose (top face slightly inset at the front)
        mb_box(mb, (cx, cy + 0.0035, top - 0.006), (STEP_W - 0.006, STEP_RUN - 0.007, 0.012), "Stone_Step_Top",
               top_mat="Stone_Step_Top" if i % 3 else "Stone_Cheek_Cap",
               front_mat="Stone_Step_Top", left_mat="Stone_Step_Side", right_mat="Stone_Step_Side",
               bottom_mat="Stone_Step_Front")
        mb.build(f"Step_{i + 1:02d}", coll, parent=root)
    # cheek walls: stepped stone blocks flanking the flight (one per step), with cap stones
    for side, sgn in (("L", -1), ("R", 1)):
        mb = MB()
        for i in range(STEP_COUNT):
            y0 = STEP_FRONT_Y + i * STEP_RUN
            top = Z_PLATEAU + (i + 1) * STEP_RISE
            cx = GATE_X + sgn * (STEP_W * 0.5 + 0.026)
            mb_box(mb, (cx, y0 + STEP_RUN * 0.5, top + 0.016), (0.048, STEP_RUN + 0.003, 0.086), "Stone_Cheek",
                   top_mat="Stone_Cheek_Cap", left_mat="Stone_Cheek", right_mat="Stone_Cheek")
        # bottom newel post with a lotus-bud cap
        cx = GATE_X + sgn * (STEP_W * 0.5 + 0.026)
        y_n = STEP_FRONT_Y - 0.030
        mb_box(mb, (cx, y_n, Z_PLATEAU + 0.058), (0.072, 0.072, 0.116), "Stone_Cheek", top_mat="Stone_Cheek_Cap")
        mb_box(mb, (cx, y_n, Z_PLATEAU + 0.126), (0.086, 0.086, 0.022), "Stone_Cheek_Cap")
        mb_octa(mb, (cx, y_n, Z_PLATEAU + 0.168), (0.030, 0.030, 0.036), "Gold_Ridge", mat_top="Gold_Bright")
        # top terminal post on the terrace corner
        y_t = STEP_END_Y + 0.022
        mb_box(mb, (cx, y_t, TERRACE_Z + 0.036), (0.072, 0.072, 0.072), "Stone_Cheek", top_mat="Stone_Cheek_Cap")
        mb_octa(mb, (cx, y_t, TERRACE_Z + 0.094), (0.028, 0.028, 0.032), "Gold_Ridge", mat_top="Gold_Bright")
        mb.build(f"Stair_Cheek_{side}", coll, parent=root)


def build_terrace(coll, root):
    mb = MB()
    cx = GATE_X
    y0, y1 = TERRACE_Y0, TERRACE_Y1
    z1 = TERRACE_Z
    mb_box(mb, (cx, (y0 + y1) * 0.5, z1 - 0.042), (0.67, y1 - y0, 0.084), "Stone_Step_Front", top_mat="Stone_Cheek",
           left_mat="Stone_Step_Side", right_mat="Stone_Step_Side", bottom_mat="Stone_Dark")
    mb_box(mb, (cx, (y0 + y1) * 0.5, z1 - 0.006), (0.685, y1 - y0 + 0.012, 0.012), "Stone_Cheek_Cap", top_mat="Stone_Step_Top",
           left_mat="Stone_Step_Side", right_mat="Stone_Step_Side")
    mb.build("Hall_Terrace", coll, parent=root)
    # low carved balustrade blocks along both terrace shoulders (separate object, keeps the deck height unambiguous)
    rail = MB()
    for sgn in (-1, 1):
        for yy in (y0 + 0.085, y0 + 0.225):
            mb_box(rail, (cx + sgn * 0.332, yy, z1 + 0.040), (0.026, 0.125, 0.080), "Stone_Cheek",
                   top_mat="Stone_Cheek_Cap")
            mb_box(rail, (cx + sgn * 0.332, yy, z1 + 0.088), (0.036, 0.141, 0.020), "Stone_Cheek_Cap")
    rail.build("Hall_Terrace_Rail", coll, parent=root)
    # two entry steps in front of the hall plinth
    mb = MB()
    for k, (ya, yb, dz) in enumerate(((0.374, 0.405, 0.019), (0.405, 0.437, 0.038))):
        mb_box(mb, (HALL_X, (ya + yb) * 0.5, z1 + dz * 0.5 - 0.005), (0.23 - 0.02 * k, yb - ya, dz + 0.006),
               "Stone_Step_Front", top_mat="Stone_Step_Top")
    mb.build("Hall_Entry_Steps", coll, parent=root)


# ---------------------------------------------------------------------------
# hall with xieshan roof (hall-local frame: origin at terrace top under hall centre)
# ---------------------------------------------------------------------------
HALL_INFO = {}


def build_hall(coll, root):
    H = (HALL_X, HALL_Y, TERRACE_Z)
    # ---------------- stone plinth
    mb = MB()
    mb_box(mb, (0.0, 0.0, 0.0285), (0.60, 0.250, 0.057), "Hall_Plinth", top_mat="Stone_Step_Front")
    mb_box(mb, (0.0, 0.0, 0.061), (0.62, 0.264, 0.012), "Stone_Step_Front", top_mat="Stone_Cheek_Cap")
    mb.build("Hall_Plinth", coll, parent=root, location=H)
    PZ = 0.067  # plinth top in hall-local z

    # ---------------- walls, columns, lattice, glowing door and windows
    mb = MB()
    wx, wy, wall_h = 0.27, 0.095, 0.33
    z0, z1 = PZ, PZ + wall_h
    mb_box(mb, (0.0, 0.0, (z0 + z1) * 0.5), (2 * wx, 2 * wy, wall_h), "Hall_Wall",
           top_mat="Hall_Wall_Shade", bottom_mat="Hall_Wood")
    # corner + intermediate red columns (proud of the wall)
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb_box(mb, (sx * (wx + 0.006), sy * (wy + 0.006), (z0 + z1) * 0.5), (0.034, 0.034, wall_h + 0.01),
                   "Hall_Red", top_mat="Vermilion_Deep")
        mb_box(mb, (sx * 0.095, -(wy + 0.004), (z0 + z1) * 0.5), (0.026, 0.026, wall_h), "Hall_Red")
    # sill and head beams (front, back, sides)
    for zz, sz, mt in ((z0 + 0.016, 0.032, "Hall_Wood"), (z1 - 0.020, 0.040, "Hall_Red")):
        mb_box(mb, (0.0, -(wy + 0.006), zz), (2 * wx + 0.05, 0.022, sz), mt)
        mb_box(mb, (0.0, (wy + 0.006), zz), (2 * wx + 0.05, 0.022, sz), mt)
        mb_box(mb, (-(wx + 0.006), 0.0, zz), (0.022, 2 * wy + 0.02, sz), mt)
        mb_box(mb, ((wx + 0.006), 0.0, zz), (0.022, 2 * wy + 0.02, sz), mt)
    # glowing doorway (centre of the front wall) with red lattice
    door_w, door_h = 0.118, 0.228
    dz0 = z0 + 0.030
    mb_box(mb, (0.0, -(wy + 0.003), dz0 + door_h * 0.5), (door_w, 0.010, door_h), "Hall_Glow",
           top_mat="Hall_Glow", bottom_mat="Hall_Glow_Soft")
    # door frame
    for sx in (-1, 1):
        mb_box(mb, (sx * (door_w * 0.5 + 0.008), -(wy + 0.012), dz0 + door_h * 0.5), (0.016, 0.022, door_h + 0.024), "Hall_Red")
    mb_box(mb, (0.0, -(wy + 0.012), dz0 + door_h + 0.010), (door_w + 0.03, 0.024, 0.020), "Gold_Ridge")
    for dx in (-door_w / 6, 0.0, door_w / 6):
        mb_box(mb, (dx, -(wy + 0.011), dz0 + door_h * 0.5), (0.007, 0.010, door_h - 0.01), "Hall_Red")
    for dz in (0.25, 0.5, 0.75):
        mb_box(mb, (0.0, -(wy + 0.011), dz0 + door_h * dz), (door_w - 0.006, 0.010, 0.007), "Hall_Red")
    # flanking glowing windows with lattice
    for sx in (-1, 1):
        cxn = sx * 0.165
        ww, wh = 0.082, 0.108
        wz = z0 + 0.148
        mb_box(mb, (cxn, -(wy + 0.003), wz), (ww, 0.010, wh), "Hall_Glow_Soft")
        for ex in (-1, 1):
            mb_box(mb, (cxn + ex * (ww * 0.5 + 0.006), -(wy + 0.010), wz), (0.012, 0.018, wh + 0.028), "Hall_Red")
        for ez in (-1, 1):
            mb_box(mb, (cxn, -(wy + 0.010), wz + ez * (wh * 0.5 + 0.006)), (ww + 0.022, 0.018, 0.012), "Hall_Red")
        mb_box(mb, (cxn, -(wy + 0.010), wz), (0.007, 0.010, wh), "Hall_Red")
        mb_box(mb, (cxn, -(wy + 0.010), wz), (ww, 0.010, 0.007), "Hall_Red")
        # side wall windows
        mb_box(mb, (sx * (wx + 0.003), 0.0, wz + 0.010), (0.010, 0.082, 0.100), "Hall_Glow_Soft")
        for ey in (-1, 1):
            mb_box(mb, (sx * (wx + 0.010), ey * 0.047, wz + 0.010), (0.018, 0.012, 0.126), "Hall_Red")
            mb_box(mb, (sx * (wx + 0.010), ey * 0.014, wz + 0.010), (0.014, 0.007, 0.100), "Hall_Red")
        for ez in (-1, 1):
            mb_box(mb, (sx * (wx + 0.010), 0.0, wz + 0.010 + ez * 0.054), (0.018, 0.106, 0.012), "Hall_Red")
    # back wall: plaster with a timber lattice panel (not glowing)
    mb_box(mb, (0.0, (wy + 0.004), z0 + 0.150), (0.15, 0.012, 0.13), "Hall_Wood")
    for dx in (-0.05, 0.0, 0.05):
        mb_box(mb, (dx, (wy + 0.012), z0 + 0.150), (0.008, 0.010, 0.13), "Hall_Red")
    # bracket hints under the front and back eaves (three small red/gold blocks each)
    for sy in (-1, 1):
        for dx in (-0.19, 0.0, 0.19):
            mb_box(mb, (dx, sy * (wy + 0.022), z1 + 0.012), (0.070, 0.062, 0.026), "Hall_Red", top_mat="Gold_Ridge")
            mb_box(mb, (dx, sy * (wy + 0.034), z1 + 0.034), (0.100, 0.046, 0.022), "Beam_Teal", top_mat="Dg_Gold")
            mb_box(mb, (dx, sy * (wy + 0.046), z1 + 0.050), (0.040, 0.030, 0.014), "Dg_Gold")
    mb.build("Hall_Body", coll, parent=root, location=H)

    # ---------------- xieshan roof
    mats = dict(TILE_MATS)
    mats["gable"] = "Hall_Gable"
    mats["eave"] = "Tile_Deep"
    mats["eave_end"] = "Tile_Teal"
    mats["skirt"] = "Tile_Jade"
    mats["upper"] = "Tile_Jade"
    mats["upper_top"] = "Tile_Teal"
    z_e = 0.389
    a, b, height, k, lift = 0.335, 0.130, 0.205, 0.60, 0.042
    z_top_target = z_e + height + 0.070
    mb = MB()
    info = add_xieshan_roof(mb, 0.0, 0.0, z_e, a, b, height, k, lift, 4, mats, ribs=7, n_up=2,
                            jewel_apex=z_top_target, chiwen=True)
    roof = mb.build("Hall_Roof", coll, parent=root, location=H)
    HALL_INFO.update(info)
    HALL_INFO["roof_z_eave"] = z_e
    HALL_INFO["roof_z_eave_world"] = TERRACE_Z + z_e
    HALL_INFO["roof_z_ridge_world"] = TERRACE_Z + info["z_ridge"]
    HALL_INFO["roof_top_world"] = TERRACE_Z + info["top"]
    print(f"  Hall xieshan roof: eave z {z_e:.3f}, break z {info['z_break']:.3f}, ridge z {info['z_ridge']:.3f} "
          f"(world {TERRACE_Z + info['z_ridge']:.4f}), ridge half-len {info['ridge_half']:.4f}, top world {TERRACE_Z + info['top']:.4f}")
    # gable ornaments: small red pendant plaques already via octa; add two tiny gold ridge-end curls measured by check


# ---------------------------------------------------------------------------
# sideways cliff pine
# ---------------------------------------------------------------------------
PINE_PADS = [
    # (x, y, z, rx, ry, rz, subdiv[2=80 tris, 1=20 tris], shade_bias)
    (0.895, -0.455, 0.475, 0.092, 0.074, 0.034, 2, 0),
    (0.855, -0.398, 0.482, 0.066, 0.054, 0.027, 1, 1),
    (0.908, -0.520, 0.560, 0.074, 0.060, 0.030, 2, 0),
    (0.886, -0.380, 0.585, 0.086, 0.068, 0.034, 2, 1),
    (0.892, -0.498, 0.655, 0.084, 0.066, 0.033, 2, 0),
    (0.848, -0.566, 0.705, 0.076, 0.060, 0.030, 1, 0),
    (0.795, -0.586, 0.762, 0.096, 0.070, 0.036, 2, 1),
    (0.748, -0.548, 0.792, 0.060, 0.050, 0.026, 1, 0),
    (0.868, -0.325, 0.672, 0.090, 0.072, 0.035, 2, 0),
    (0.924, -0.268, 0.606, 0.066, 0.058, 0.028, 1, 1),
    (0.842, -0.215, 0.622, 0.086, 0.080, 0.034, 2, 0),
    (0.778, -0.160, 0.642, 0.070, 0.064, 0.030, 1, 0),
    (0.858, -0.112, 0.585, 0.088, 0.080, 0.035, 2, 1),
    (0.925, -0.148, 0.535, 0.060, 0.054, 0.027, 1, 0),
    (0.905, -0.300, 0.722, 0.078, 0.064, 0.032, 2, 1),
    (0.822, -0.086, 0.528, 0.066, 0.064, 0.028, 1, 0),
    (0.838, -0.312, 0.782, 0.086, 0.068, 0.034, 2, 0),
    (0.886, -0.452, 0.800, 0.070, 0.058, 0.030, 1, 0),
    (0.922, -0.400, 0.690, 0.056, 0.050, 0.026, 1, 1),
    (0.758, -0.128, 0.464, 0.056, 0.050, 0.024, 1, 0),
]
PINE_TRUNK = [
    # (x, y, z, radius)
    (0.722, -0.105, 0.405, 0.044),
    (0.762, -0.142, 0.438, 0.036),
    (0.800, -0.182, 0.462, 0.033),
    (0.862, -0.245, 0.492, 0.029),
    (0.905, -0.318, 0.545, 0.025),
    (0.922, -0.400, 0.612, 0.021),
    (0.912, -0.482, 0.688, 0.017),
    (0.876, -0.548, 0.755, 0.013),
    (0.830, -0.588, 0.806, 0.010),
    (0.782, -0.604, 0.842, 0.006),
]

PINE_BRANCHES = [
    ([4, (0.898, -0.352, 0.520), (0.893, -0.410, 0.492), (0.893, -0.442, 0.480)], [0.016, 0.014, 0.011, 0.008]),
    ([3, (0.840, -0.300, 0.505), (0.848, -0.365, 0.490), (0.854, -0.392, 0.484)], [0.014, 0.012, 0.010, 0.007]),
    ([3, (0.885, -0.262, 0.545), (0.912, -0.266, 0.585), (0.922, -0.268, 0.602)], [0.014, 0.012, 0.009, 0.006]),
    ([5, (0.925, -0.370, 0.625), (0.928, -0.392, 0.672), (0.923, -0.400, 0.686)], [0.013, 0.011, 0.008, 0.006]),
    ([3, (0.845, -0.228, 0.560), (0.848, -0.200, 0.595), (0.846, -0.172, 0.612)], [0.016, 0.014, 0.011, 0.008]),
    ([1, (0.795, -0.115, 0.500), (0.832, -0.096, 0.555), (0.852, -0.100, 0.575)], [0.015, 0.013, 0.010, 0.008]),
    ([5, (0.900, -0.382, 0.640), (0.882, -0.345, 0.660), (0.870, -0.328, 0.670)], [0.013, 0.012, 0.010, 0.007]),
    ([6, (0.878, -0.450, 0.700), (0.850, -0.410, 0.750), (0.840, -0.350, 0.778)], [0.013, 0.011, 0.009, 0.007]),
    ([6, (0.898, -0.478, 0.690), (0.892, -0.465, 0.740), (0.886, -0.455, 0.790)], [0.012, 0.010, 0.008, 0.006]),
    ([6, (0.912, -0.465, 0.705), (0.910, -0.400, 0.735), (0.905, -0.330, 0.740)], [0.013, 0.011, 0.009, 0.006]),
    ([7, (0.860, -0.560, 0.775), (0.810, -0.570, 0.795), (0.775, -0.555, 0.800)], [0.012, 0.010, 0.008, 0.006]),
    ([7, (0.850, -0.545, 0.745), (0.800, -0.560, 0.770), (0.760, -0.548, 0.790)], [0.011, 0.009, 0.007, 0.006]),
    ([8, (0.812, -0.596, 0.822), (0.800, -0.600, 0.840)], [0.010, 0.007]),
    ([1, (0.752, -0.118, 0.450), (0.757, -0.126, 0.462)], [0.012, 0.008]),
    ([2, (0.790, -0.165, 0.505), (0.783, -0.162, 0.570), (0.780, -0.160, 0.620)], [0.013, 0.011, 0.009, 0.006]),
    ([2, (0.840, -0.150, 0.490), (0.880, -0.140, 0.520), (0.915, -0.146, 0.530)], [0.013, 0.011, 0.009, 0.006]),
]
PINE_ROOT = (0.722, -0.105, 0.405)
PINE_BEND = (0.862, -0.245, 0.492)


PINE_STRETCH = 1.34
PINE_PAD_SCALE = 1.12


def _pz(z):
    return 0.44 + (z - 0.44) * PINE_STRETCH


def build_pine(coll, root):
    rng = random.Random(552)
    # ---------------- trunk + branches + root toes + bark plates
    mb = MB()
    pts = [Vector((p[0], p[1], _pz(p[2]))) for p in PINE_TRUNK]
    radii = [p[3] for p in PINE_TRUNK]
    seg_mats = ["Bark_A", "Bark_B", "Bark_A", "Bark_Light", "Bark_B", "Bark_A", "Bark_B", "Bark_A", "Bark_B"]
    mb_tube(mb, pts, radii, 5, seg_mats, phase=0.3)
    # root toes gripping the lip pocket
    for tip, mid in (((0.655, -0.062, 0.437), (0.690, -0.070, 0.440)),
                     ((0.720, -0.036, 0.437), (0.722, -0.060, 0.442)),
                     ((0.735, -0.190, 0.437), (0.722, -0.160, 0.442)),
                     ((0.648, -0.132, 0.437), (0.680, -0.128, 0.441))):
        mb_tube(mb, [pts[0] + Vector((0, 0, 0.012)), Vector(mid), Vector(tip)], [0.022, 0.016, 0.006], 4,
                ["Bark_A", "Bark_B"], phase=0.2)
    for bp_all, br in PINE_BRANCHES:
        bp = [pts[bp_all[0]]] + [Vector((p[0], p[1], _pz(p[2]))) for p in bp_all[1:]]
        mb_tube(mb, bp, br, 4, ["Bark_B", "Bark_A", "Bark_Light"], phase=0.6)
    # bark plates on the trunk (thin raised shards)
    for t, ang, sz in ((0.08, 0.4, 0.055), (0.20, 2.6, 0.050), (0.32, 4.4, 0.046), (0.45, 1.1, 0.044),
                       (0.58, 3.3, 0.040), (0.70, 0.9, 0.036)):
        fi = t * (len(pts) - 1)
        i = min(len(pts) - 2, int(fi))
        c = pts[i].lerp(pts[i + 1], fi - i)
        ax = (pts[i + 1] - pts[i]).normalized()
        u, v = gk._basis(ax)
        radial = u * math.cos(ang) + v * math.sin(ang)
        pc = c + radial * (radii[i] * 0.92)
        mb_tube(mb, [pc - ax * sz * 0.6 - radial * 0.004, pc + radial * 0.009, pc + ax * sz * 0.6 - radial * 0.004],
                [0.011, 0.014, 0.009], 3, "Bark_Light", phase=0.4)
    trunk = mb.build("Pine_Trunk", coll, parent=root)
    trunk["root"] = list(PINE_ROOT)
    trunk["bend"] = list(PINE_BEND)
    trunk["lip_out_n"] = [0.856, -0.517]

    # ---------------- needle clusters: one mesh, 20 connected components
    nb = MB()
    for (px, py, pz, rx, ry, rz, sub, bias) in PINE_PADS:
        rot = rng.uniform(-0.35, 0.35)
        seed_phi = rng.uniform(0, 1)

        def mat_fn(cen, nrm, bias=bias, seed_phi=seed_phi):
            h = nrm.z + 0.25 * math.sin(cen.x * 37 + cen.y * 29 + seed_phi * 6.0)
            if bias == 1:
                h += 0.18
            if h > 0.38:
                return "Pine_Light" if (bias == 1 or seed_phi > 0.45) else "Pine_Mid"
            if h > -0.12:
                return "Pine_Mid"
            return "Pine_Deep"

        def clamp(px_, py_, pz_):
            # keep every pad vertex inside the 2.0 x 1.5 footprint with a hair of margin
            return (min(0.995, max(-0.995, px_)), min(0.744, max(-0.744, py_)), pz_)

        mb_ico(nb, (px, py, _pz(pz)), (rx * PINE_PAD_SCALE, ry * PINE_PAD_SCALE, rz * PINE_PAD_SCALE), sub - 1, mat_fn=mat_fn, rng=rng, jitter=0.13, rot_z=rot, clamp=clamp)
    nd = nb.build("Pine_Needles", coll, parent=root)
    print(f"  Pine_Needles: {len(nd.data.polygons)} tris in one mesh across {len(PINE_PADS)} pads")

    # ---------------- rock pocket around the root at the lip
    pk = MB()
    pocket = [((0.690, -0.060, 0.446), (0.072, 0.056, 0.038)), ((0.748, -0.043, 0.450), (0.058, 0.050, 0.034)),
              ((0.672, -0.118, 0.444), (0.050, 0.044, 0.030)), ((0.772, -0.150, 0.440), (0.048, 0.042, 0.028))]
    prng = random.Random(19)
    for c, rr in pocket:
        mb_ico(pk, c, rr, 1, mat_fn=lambda c, n: "Rock_GreyViolet_A" if n.z > 0.35 else ("Rock_Peach" if n.x > 0.2 else "Rock_GreyViolet_B"),
               rng=prng, jitter=0.16)
    pk.build("Pine_Rock_Pocket", coll, parent=root)
    return {"root": PINE_ROOT, "bend": PINE_BEND}


# ---------------------------------------------------------------------------
# shelf dressing (boulders + stone lantern) & lip dressing
# ---------------------------------------------------------------------------
SHELF_LANTERN = (-0.865, -0.47)


def build_shelf_dressing(coll, root):
    rng = random.Random(88)
    mb = MB()
    for (x, y, rr, sh) in ((-0.875, 0.06, 0.085, 0), (-0.90, 0.52, 0.070, 1), (-0.83, 0.34, 0.050, 2)):
        z = shelf_height(x, y)
        mb_ico(mb, (x, y, z + rr * 0.45), (rr, rr * 0.82, rr * 0.72), 1,
               mat_fn=lambda c, n, sh=sh: ("Rock_Moss_Deep" if n.z > 0.5 and sh != 1 else ("Rock_Peach" if n.z > 0.35 else ("Rock_GreyViolet_A" if sh != 2 else "Rock_Shelf"))),
               rng=rng, jitter=0.16)
    mb.build("Shelf_Boulders", coll, parent=root)
    # small stone lantern on the low shelf
    lx, ly = SHELF_LANTERN
    lz = shelf_height(lx, ly) - 0.01
    mb = MB()
    mb_box(mb, (lx, ly, lz + 0.018), (0.085, 0.085, 0.036), "Stone_B", top_mat="Stone_A", top_scale=0.82)
    mb_box(mb, (lx, ly, lz + 0.075), (0.034, 0.034, 0.078), "Stone_A", top_mat="Stone_Mossy")
    mb_box(mb, (lx, ly, lz + 0.125), (0.072, 0.072, 0.022), "Stone_B", top_mat="Stone_A", top_scale=0.86)
    # fire box: four corner posts around a glowing core
    mb_box(mb, (lx, ly, lz + 0.166), (0.040, 0.040, 0.060), "Hall_Glow_Soft", top_mat="Hall_Glow")
    for dx in (-1, 1):
        for dy in (-1, 1):
            mb_box(mb, (lx + dx * 0.028, ly + dy * 0.028, lz + 0.166), (0.012, 0.012, 0.064), "Stone_A")
    # cap roof with upturned corners and finial
    cap = [(lx - 0.066, ly - 0.066), (lx + 0.066, ly - 0.066), (lx + 0.066, ly + 0.066), (lx - 0.066, ly + 0.066)]
    mb_prism(mb, cap, lz + 0.198, lz + 0.214, "Stone_B", top_mat="Stone_Dark", bottom_mat="Stone_Dark")
    mb_prism(mb, [(lx - 0.040, ly - 0.040), (lx + 0.040, ly - 0.040), (lx + 0.040, ly + 0.040), (lx - 0.040, ly + 0.040)],
             lz + 0.214, lz + 0.242, "Stone_A", top_mat="Stone_Mossy")
    mb_octa(mb, (lx, ly, lz + 0.262), (0.018, 0.018, 0.024), "Stone_A", mat_top="Stone_Mossy")
    mb.build("Shelf_Lantern", coll, parent=root)
    return (lx, ly, lz + 0.166)


# ---------------------------------------------------------------------------
# clouds: proto mesh + 24 collection instances with looping drift
# ---------------------------------------------------------------------------
CLOUD_LAYOUT = [
    # (x, y, z, scale, rot_deg, A, B, phase_deg)
    # billowing plume in the cliff-foot wedge, right where the waterfall lands
    (0.845, -0.640, -0.560, 0.74, 8, 0.048, 0.022, 10),
    (0.815, -0.625, -0.530, 0.66, -14, 0.046, 0.021, 55),
    (0.864, -0.612, -0.500, 0.68, 22, 0.048, 0.022, 100),
    (0.822, -0.602, -0.472, 0.64, 40, 0.044, 0.020, 145),
    (0.850, -0.596, -0.443, 0.66, -26, 0.046, 0.021, 190),
    (0.812, -0.584, -0.414, 0.62, 15, 0.042, 0.020, 235),
    (0.840, -0.590, -0.386, 0.62, -8, 0.042, 0.020, 280),
    (0.826, -0.580, -0.357, 0.56, 30, 0.038, 0.018, 325),
    (0.806, -0.600, -0.330, 0.48, 5, 0.034, 0.016, 15),
    # rolling lower cloud sea drifting beneath the floating rock (front row, then mid, then back)
    (-0.700, -0.555, -0.505, 1.05, 10, 0.052, 0.024, 20),
    (-0.420, -0.560, -0.514, 1.20, -15, 0.056, 0.026, 52),
    (-0.120, -0.550, -0.518, 1.28, 25, 0.058, 0.028, 86),
    (0.180, -0.555, -0.520, 1.30, -6, 0.058, 0.028, 120),
    (0.460, -0.560, -0.514, 1.20, 18, 0.056, 0.026, 154),
    (0.690, -0.550, -0.505, 1.00, -22, 0.052, 0.024, 188),
    (-0.560, -0.360, -0.510, 1.00, 6, 0.052, 0.024, 222),
    (-0.280, -0.350, -0.514, 1.12, 34, 0.054, 0.026, 250),
    (0.020, -0.345, -0.516, 1.18, -10, 0.056, 0.026, 284),
    (0.320, -0.350, -0.514, 1.14, 20, 0.054, 0.026, 312),
    (0.600, -0.360, -0.510, 1.00, -30, 0.052, 0.024, 338),
    (-0.450, 0.020, -0.510, 0.98, 14, 0.050, 0.024, 10),
    (-0.100, 0.040, -0.510, 1.05, -12, 0.052, 0.024, 44),
    (0.280, 0.060, -0.512, 1.02, 28, 0.052, 0.024, 78),
    (0.620, 0.040, -0.505, 0.92, 8, 0.048, 0.022, 112),
]


def build_cloud_proto(proto_coll):
    rng = random.Random(2024)
    mb = MB()
    # merged faceted cloud: one big centre puff + three medium + one small
    puffs = [((0.000, 0.010, 0.004), (0.092, 0.060, 0.046), 1, 0.0),
             ((-0.070, -0.012, -0.008), (0.062, 0.052, 0.036), 1, 0.3),
             ((0.086, -0.006, -0.014), (0.050, 0.046, 0.030), 0, 1.0),
             ((0.030, 0.050, -0.016), (0.054, 0.042, 0.030), 0, 2.0),
             ((-0.030, -0.050, -0.020), (0.050, 0.042, 0.028), 0, 2.7)]

    def mat_fn(cen, nrm):
        if nrm.z > 0.30:
            return "Cloud_Light"
        if nrm.z > -0.22:
            return "Cloud_Mid"
        return "Cloud_Shadow"

    for c, rr, sub, rz in puffs:
        mb_ico(mb, c, rr, sub, mat_fn=mat_fn, rng=rng, jitter=0.10, rot_z=rz)
    proto = mb.build("Cloud_Proto", proto_coll, recalc=True)
    tris = len(proto.data.polygons)
    print(f"  Cloud_Proto: {tris} tris per instance")
    return proto, tris


def finalize_cloud_layout(proto, rock):
    """Clamp every cloud so that, at all 121 drift phases, its scaled/rotated proto stays
    inside the 2.0 x 1.5 footprint and its top stays >= 0.55 m below the plateau lip."""
    pv = [Vector(v.co) for v in proto.data.vertices]
    bm = bmesh.new()
    bm.from_mesh(rock.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bvh = BVHTree.FromBMesh(bm)
    bm.free()
    up = Vector((0, 0, 1))
    far = Vector((100.0, 100.0, 100.0))

    def inside_rock(p):
        hits, origin = 0, p.copy()
        while True:
            loc, _n, _i, _d = bvh.ray_cast(origin, up, 20.0)
            if loc is None:
                break
            hits += 1
            origin = loc + up * 1e-4
        return hits % 2 == 1

    out = []
    for i, row in enumerate(CLOUD_LAYOUT):
        cx, cy, cz, sc, rot_deg, A, B, ph_deg = row[:8]
        c, s_ = math.cos(RAD(rot_deg)), math.sin(RAD(rot_deg))
        local = [Vector((p.x * sc * c - p.y * sc * s_, p.x * sc * s_ + p.y * sc * c, p.z * sc)) for p in pv]
        minx, maxx = min(p.x for p in local), max(p.x for p in local)
        miny, maxy = min(p.y for p in local), max(p.y for p in local)
        minz, maxz = min(p.z for p in local), max(p.z for p in local)
        # minimal horizontal shift to respect the footprint over the whole drift
        lo_x, hi_x = -0.997 + 0.165 * 0.0, 0.997
        if cx + minx - A < -0.997:
            cx += (-0.997) - (cx + minx - A)
        if cx + maxx + A > 0.997:
            cx -= (cx + maxx + A) - 0.997
        if cy + miny - B < -0.747:
            cy += (-0.747) - (cy + miny - B)
        if cy + maxy + B > 0.747:
            cy -= (cy + maxy + B) - 0.747
        if cz + maxz > Z_PLATEAU - 0.55:
            cz = Z_PLATEAU - 0.55 - maxz
        if cz + minz < -0.75:
            cz = -0.75 - minz
        # inside/outside audit across eight drift phases; if the rock cuts a puff, settle it lower
        def count_hits(cz_try):
            hits = 0
            for ph in range(8):
                phf = ph / 8.0
                dx = A * math.cos(TAU * phf + RAD(ph_deg))
                dy = -B * math.sin(TAU * phf + RAD(ph_deg))
                for p in local:
                    if inside_rock(Vector((cx + p.x + dx, cy + p.y + dy, cz_try + p.z))):
                        hits += 1
            return hits

        hits_rock = count_hits(cz)
        tries = 0
        while hits_rock > 0 and cz > -0.70 and tries < 24:
            cz -= 0.008
            tries += 1
            hits_rock = count_hits(cz)
        if abs(cz - row[2]) > 1e-4 or abs(cx - row[0]) > 1e-4 or abs(cy - row[1]) > 1e-4:
            print(f"  cloud {i + 1:02d} settled ({row[0]:.3f},{row[1]:.3f},{row[2]:.3f}) -> ({cx:.3f},{cy:.3f},{cz:.3f}); verts inside rock: {hits_rock}")
        if hits_rock:
            print(f"  WARNING cloud {i + 1:02d} at ({cx:.3f},{cy:.3f},{cz:.3f}) still has {hits_rock} vertex-phases inside rock")
        row2 = (round(cx, 4), round(cy, 4), round(cz, 4)) + tuple(row[3:])
        out.append((row2, hits_rock))
    return out


def build_clouds(coll, root, proto_coll, proto):
    layer = bpy.context.view_layer
    # exclude the proto collection so only the instances render and get exported
    def exclude(lc):
        if lc.collection == proto_coll:
            lc.exclude = True
            return True
        for ch in lc.children:
            if exclude(ch):
                return True
        return False

    exclude(layer.layer_collection)
    clouds = []
    layout = [row for row, _hits in finalize_cloud_layout(proto, bpy.data.objects["Rock_Base"])]
    for i, (cx, cy, cz, sc, rot_deg, A, B, ph_deg, *_r) in enumerate(layout):
        name = f"Cloud_{i + 1:02d}"
        ob = bpy.data.objects.new(name, None)
        ob.empty_display_type = "PLAIN_AXES"
        ob.empty_display_size = 0.05
        coll.objects.link(ob)
        ob.parent = root
        ob.instance_type = "COLLECTION"
        ob.instance_collection = proto_coll
        ob.rotation_euler = Euler((0.0, 0.0, RAD(rot_deg)), "XYZ")
        ob.scale = (sc, sc, sc)
        phi = RAD(ph_deg)
        # one keyframe_insert creates the action/fcurves; the 121 linear keys are then filled in bulk
        ob.location = (cx + A * math.sin(phi), cy + B * math.cos(phi), cz)
        ob.keyframe_insert("location", frame=1)
        act = ob.animation_data.action
        act.name = f"{name}_Drift"
        nk = CLOUD_FRAMES + 1
        for fc in iter_fcurves(act):
            fc.keyframe_points.clear()
            fc.keyframe_points.add(nk)
            vals = []
            for k in range(nk):
                t = k / CLOUD_FRAMES
                if fc.array_index == 0:
                    v = cx + A * math.sin(TAU * t + phi)
                elif fc.array_index == 1:
                    v = cy + B * math.cos(TAU * t + phi)
                else:
                    v = cz
                vals += [1.0 + k, v]
            fc.keyframe_points.foreach_set("co", vals)
            fc.keyframe_points.foreach_set("interpolation", [1] * nk)   # LINEAR
            fc.update()
            fc.extrapolation = "CONSTANT"
        ob["drift_A"] = A
        ob["drift_B"] = B
        ob["phase_rad"] = phi
        ob["cloud_index"] = i + 1
        clouds.append(ob)
    bpy.context.scene.frame_set(1)
    return clouds


# ---------------------------------------------------------------------------
# studio: world, backdrop, lights, cameras, render settings
# ---------------------------------------------------------------------------
def hero_direction(az_deg=HERO_AZ_DEG, el_deg=HERO_EL_DEG):
    az, el = RAD(az_deg), RAD(el_deg)
    return Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))


def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def fit_ortho_camera(cam_obj, direction, pts, aspect, margin):
    d = Vector(direction).normalized()
    cam_obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    rot = cam_obj.rotation_euler.to_matrix()
    right = rot @ Vector((1, 0, 0))
    up = rot @ Vector((0, 1, 0))
    fwd = rot @ Vector((0, 0, -1))
    sx = [p.dot(right) for p in pts]
    sy = [p.dot(up) for p in pts]
    minx, maxx, miny, maxy = min(sx), max(sx), min(sy), max(sy)
    cx, cy = (minx + maxx) * 0.5, (miny + maxy) * 0.5
    width, height = maxx - minx, maxy - miny
    center = right * cx + up * cy
    cam_obj.location = center - fwd * 30.0
    if aspect >= 1.0:
        cam_obj.data.ortho_scale = max(width, height * aspect) * margin
    else:
        cam_obj.data.ortho_scale = max(height, width / aspect) * margin
    cam_obj.data.sensor_fit = "AUTO"
    print(f"  {cam_obj.name} ortho fit: content {width:.4f} x {height:.4f} m, ortho_scale {cam_obj.data.ortho_scale:.4f}, margin {margin:.3f}")
    cam_obj["fit_width"] = width
    cam_obj["fit_height"] = height
    cam_obj["fit_margin"] = margin
    return (minx, maxx, miny, maxy), center


def collect_points(coll, frames=(1, 31, 61, 91, 121)):
    scene = bpy.context.scene
    pts = []
    obj_names = {o.name for o in coll.all_objects}
    for f in frames:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        for o in coll.all_objects:
            if o.type == "MESH":
                ev = o.evaluated_get(dg)
                me = ev.to_mesh()
                mw = ev.matrix_world
                pts.extend(mw @ v.co for v in me.vertices)
                ev.to_mesh_clear()
            elif o.type == "FONT":
                ev = o.evaluated_get(dg)
                me = ev.to_mesh()
                mw = ev.matrix_world
                pts.extend(mw @ v.co for v in me.vertices)
                ev.to_mesh_clear()
        for inst in dg.object_instances:
            if inst.is_instance and inst.parent is not None and inst.parent.original.name in obj_names:
                me = inst.object.data
                pts.extend(inst.matrix_world @ v.co for v in me.vertices)
    scene.frame_set(1)
    return pts


BACKDROP_SCALE = 20.0


def build_backdrop_material(win_frac=1.0 / BACKDROP_SCALE):
    mat = bpy.data.materials.new("Studio_Dawn_Backdrop")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial"); out.location = (1300, 0)
    emit = N.new("ShaderNodeEmission"); emit.location = (1080, 0)
    emit.inputs["Strength"].default_value = 1.0
    tc = N.new("ShaderNodeTexCoord"); tc.location = (-1500, 100)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-1320, 100)
    L.new(tc.outputs["UV"], sep.inputs[0])

    def remap(sock, loc, tag):
        a = N.new("ShaderNodeMath"); a.operation = "SUBTRACT"; a.location = loc; a.name = f"Remap{tag}_Sub"
        L.new(sock, a.inputs[0]); a.inputs[1].default_value = 0.5 - win_frac * 0.5
        b = N.new("ShaderNodeMath"); b.operation = "MULTIPLY"; b.location = (loc[0] + 180, loc[1]); b.name = f"Remap{tag}_Mul"
        L.new(a.outputs[0], b.inputs[0]); b.inputs[1].default_value = 1.0 / win_frac
        return b.outputs[0]

    gx = remap(sep.outputs["X"], (-1100, 160), "U")
    gy = remap(sep.outputs["Y"], (-1100, -120), "V")
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-620, 240)
    ramp.label = "Dawn Gradient (bottom gold -> indigo zenith)"
    stops = [(0.00, "#6E2F5E"), (0.08, "#B2486A"), (0.16, "#E56E63"), (0.24, "#F08E5E"),
             (0.31, "#F9B86E"), (0.38, "#EC886C"), (0.48, "#B85A8C"), (0.60, "#7C459C"),
             (0.74, "#4A3088"), (0.88, "#271F62"), (1.00, "#11103F")]
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = lin(stops[0][1])
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = lin(stops[-1][1])
    for pos, hx in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = lin(hx)
    L.new(gy, ramp.inputs["Fac"])
    # radial sun halo low behind the cliff / waterfall (hero-frame coords 0.60, 0.42)
    dx = N.new("ShaderNodeMath"); dx.operation = "SUBTRACT"; dx.location = (-620, -160)
    L.new(gx, dx.inputs[0]); dx.inputs[1].default_value = 0.60
    dxs = N.new("ShaderNodeMath"); dxs.operation = "MULTIPLY"; dxs.location = (-440, -160)
    L.new(dx.outputs[0], dxs.inputs[0]); dxs.inputs[1].default_value = 2.9
    dy = N.new("ShaderNodeMath"); dy.operation = "SUBTRACT"; dy.location = (-620, -340)
    L.new(gy, dy.inputs[0]); dy.inputs[1].default_value = 0.42
    dys = N.new("ShaderNodeMath"); dys.operation = "MULTIPLY"; dys.location = (-440, -340)
    L.new(dy.outputs[0], dys.inputs[0]); dys.inputs[1].default_value = 3.6
    dx2 = N.new("ShaderNodeMath"); dx2.operation = "MULTIPLY"; dx2.location = (-260, -160)
    L.new(dxs.outputs[0], dx2.inputs[0]); L.new(dxs.outputs[0], dx2.inputs[1])
    dy2 = N.new("ShaderNodeMath"); dy2.operation = "MULTIPLY"; dy2.location = (-260, -340)
    L.new(dys.outputs[0], dy2.inputs[0]); L.new(dys.outputs[0], dy2.inputs[1])
    radd = N.new("ShaderNodeMath"); radd.operation = "ADD"; radd.location = (-80, -240)
    L.new(dx2.outputs[0], radd.inputs[0]); L.new(dy2.outputs[0], radd.inputs[1])
    rsqrt = N.new("ShaderNodeMath"); rsqrt.operation = "SQRT"; rsqrt.location = (100, -240)
    L.new(radd.outputs[0], rsqrt.inputs[0])
    glow = N.new("ShaderNodeValToRGB"); glow.location = (280, -240)
    glow.label = "Sun Halo Falloff"
    glow.color_ramp.interpolation = "EASE"
    glow.color_ramp.elements[0].position = 0.0
    glow.color_ramp.elements[0].color = (0.56, 0.56, 0.56, 1.0)
    glow.color_ramp.elements[1].position = 0.55
    glow.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    L.new(rsqrt.outputs[0], glow.inputs["Fac"])
    mix = N.new("ShaderNodeMixRGB"); mix.blend_type = "MIX"; mix.location = (620, 120)
    mix.label = "Mix Warm Sun Glow"
    L.new(glow.outputs["Color"], mix.inputs["Fac"])
    L.new(ramp.outputs["Color"], mix.inputs["Color1"])
    mix.inputs["Color2"].default_value = lin("#FFE2A2")
    L.new(mix.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def setup_studio(scene, studio, cam_pts_info, lantern_core):
    world = bpy.data.worlds.new("Kunlun_Dawn_World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = lin("#2A2458")
    bg.inputs["Strength"].default_value = 0.42

    cam = cam_pts_info["cam"]
    hd = hero_direction()
    frame_center = cam_pts_info["center"]
    cam_rot = cam.matrix_world.to_3x3()
    # backdrop plane 6x the hero frame, 13 m behind the diorama
    fw = cam.data.ortho_scale
    fh = fw * HERO_H / HERO_W
    SW, SH = fw * BACKDROP_SCALE, fh * BACKDROP_SCALE
    me = bpy.data.meshes.new("Studio_Backdrop")
    me.from_pydata([(-SW / 2, -SH / 2, 0), (SW / 2, -SH / 2, 0), (SW / 2, SH / 2, 0), (-SW / 2, SH / 2, 0)],
                   [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for li, co in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[li].uv = co
    me.materials.append(build_backdrop_material())
    me.update()
    bd = bpy.data.objects.new("Studio_Backdrop", me)
    studio.objects.link(bd)
    R = cam_rot @ Vector((1, 0, 0))
    U = cam_rot @ Vector((0, 1, 0))
    Nr = cam_rot @ Vector((0, 0, 1))
    M = Matrix(((R.x, U.x, Nr.x, 0.0), (R.y, U.y, Nr.y, 0.0), (R.z, U.z, Nr.z, 0.0), (0.0, 0.0, 0.0, 1.0)))
    bd.matrix_world = Matrix.Translation(frame_center - hd * 13.0) @ M
    bd["role"] = "dawn_gradient_backdrop"

    # warm low key sun from front-right
    sun_data = bpy.data.lights.new("Light_Sun_Dawn", "SUN")
    sun_data.energy = 5.4
    sun_data.angle = RAD(2.4)
    sun_data.color = lin("#FFC48A")[:3]
    sun = bpy.data.objects.new("Light_Sun_Dawn", sun_data)
    studio.objects.link(sun)
    sun_az, sun_el = RAD(-22.0), RAD(24.0)
    to_sun = Vector((math.cos(sun_el) * math.cos(sun_az), math.cos(sun_el) * math.sin(sun_az), math.sin(sun_el)))
    sun.rotation_euler = to_sun.to_track_quat("Z", "Y").to_euler()
    sun.location = to_sun * 9.0
    sun["role"] = "key_sun"
    sun["elevation_deg"] = 24.0
    sun["azimuth_deg"] = -22.0
    sun["color_hex"] = "#FFC48A"

    def add_area(name, loc, target, energy, hexc, size, role):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = energy
        data.color = lin(hexc)[:3]
        data.shape = "DISK"
        data.size = size
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        obj.location = Vector(loc)
        look_at(obj, target)
        obj["role"] = role
        obj["color_hex"] = hexc
        return obj

    add_area("Light_Fill_BlueViolet", (-3.4, -3.1, 2.4), (-0.10, 0.05, 0.80), 72.0, "#8FA8FF", 5.0, "cool_fill")
    add_area("Light_Rim_Violet", (2.8, 3.2, 2.9), (-0.10, 0.10, 0.95), 140.0, "#A79BFF", 3.2, "cool_rim")
    add_area("Light_Bounce_Warm", (0.4, -4.4, 1.2), (-0.10, 0.0, 0.55), 22.0, "#FFD3A2", 4.0, "warm_bounce")

    def add_point(name, loc, energy, hexc, radius, role):
        data = bpy.data.lights.new(name, "POINT")
        data.energy = energy
        data.color = lin(hexc)[:3]
        data.shadow_soft_size = radius
        obj = bpy.data.objects.new(name, data)
        studio.objects.link(obj)
        obj.location = Vector(loc)
        obj["role"] = role
        obj["color_hex"] = hexc
        return obj

    add_point("Light_Hall_Glow", (HALL_X, HALL_Y - 0.19, TERRACE_Z + 0.20), 4.5, "#FFB25C", 0.05, "hall_glow")
    add_point("Light_Mist_Glow", (0.80, -0.52, -0.46), 4.0, "#CFEAFF", 0.08, "mist_glow")
    add_point("Light_Lantern_Glow", (lantern_core[0], lantern_core[1] - 0.065, lantern_core[2]), 2.6, "#FFB25C", 0.03, "lantern_glow")
    # subtle warm spot picking out the plaque from the hero side
    spot_data = bpy.data.lights.new("Light_Plaque_Accent", "SPOT")
    spot_data.energy = 10.0
    spot_data.color = lin("#FFE6BC")[:3]
    spot_data.spot_size = RAD(15.0)
    spot_data.spot_blend = 0.6
    spot_data.shadow_soft_size = 0.06
    spot = bpy.data.objects.new("Light_Plaque_Accent", spot_data)
    studio.objects.link(spot)
    spot.location = Vector((GATE_X + 0.42, GATE_Y - 0.95, Z_PLATEAU + 1.10))
    look_at(spot, (GATE_X, GATE_Y - 0.06, Z_PLATEAU + 0.80))
    spot["role"] = "plaque_accent"
    spot["color_hex"] = "#FFE6BC"
    return sun


def setup_cameras(scene, studio, coll):
    pts = collect_points(coll)
    hd = hero_direction()
    cd = bpy.data.cameras.new("Cam_Hero")
    cam = bpy.data.objects.new("Cam_Hero", cd)
    studio.objects.link(cam)
    cd.type = "ORTHO"
    cd.clip_start = 0.1
    cd.clip_end = 200.0
    bounds, center = fit_ortho_camera(cam, hd, pts, aspect=HERO_W / HERO_H, margin=HERO_MARGIN)
    cam["res_x"] = HERO_W
    cam["res_y"] = HERO_H
    cam["exposure"] = HERO_EXPOSURE
    cam["azimuth_deg"] = HERO_AZ_DEG
    cam["elevation_deg"] = HERO_EL_DEG

    def add_persp(name, lens, target, az, el, dist, res_x, res_y, exposure):
        cdata = bpy.data.cameras.new(name)
        co = bpy.data.objects.new(name, cdata)
        studio.objects.link(co)
        cdata.lens = lens
        cdata.sensor_width = 36.0
        cdata.sensor_fit = "AUTO"
        cdata.clip_start = 0.05
        cdata.clip_end = 100.0
        tgt = Vector(target)
        co.location = tgt + hero_direction(az, el) * dist
        look_at(co, tgt)
        co["res_x"] = res_x
        co["res_y"] = res_y
        co["exposure"] = exposure
        co["azimuth_deg"] = az
        co["elevation_deg"] = el
        return co

    # plaque close-up: centre bay with both 昆仑 glyphs, dougong sets and the full central roof
    add_persp("Cam_Plaque", 62.0, (GATE_X, GATE_Y - 0.05, Z_PLATEAU + 0.985), -73.0, 5.0, 2.24, 1500, 1000, HERO_EXPOSURE)
    # cliff-side view: vertical drop, waterfall, pine, cloud bank
    add_persp("Cam_Cliff", 50.0, (0.74, -0.36, 0.02), -30.0, 8.0, 3.25, 1400, 1000, HERO_EXPOSURE)
    # waterfall scroll diagnostic (portrait)
    add_persp("Cam_Waterfall", 70.0, (0.800, -0.355, -0.080), -58.0, 5.0, 3.06, 640, 960, HERO_EXPOSURE)
    scene.camera = cam
    bpy.context.view_layer.update()
    return cam, center


def configure_render(scene):
    scene.render.engine = "CYCLES"
    use_cycles_gpu()
    cy = scene.cycles
    cy.samples = 112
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
    scene.render.use_motion_blur = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "None"
    except TypeError as exc:  # pragma: no cover
        print("view look fallback:", exc)
    scene.view_settings.exposure = HERO_EXPOSURE
    scene.view_settings.gamma = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = HERO_W
    scene.render.resolution_y = HERO_H
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = CLOUD_FRAMES + 1


def clear_scene():
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                  bpy.data.cameras, bpy.data.node_groups, bpy.data.worlds, bpy.data.images,
                  bpy.data.curves, bpy.data.actions, bpy.data.fonts):
        for item in list(block):
            try:
                block.remove(item)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    clear_scene()
    scene = bpy.context.scene
    scene.name = "KunlunCliffSectGate"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    os.makedirs(ASSETS, exist_ok=True)
    make_materials()

    diorama = bpy.data.collections.new("KunlunGate")
    scene.collection.children.link(diorama)
    studio = bpy.data.collections.new("Studio")
    scene.collection.children.link(studio)
    proto_coll = bpy.data.collections.new("Cloud_Protos")
    scene.collection.children.link(proto_coll)

    root = bpy.data.objects.new("KunlunGate", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.25
    diorama.objects.link(root)

    # font
    font_path = os.path.join(ASSETS, "SongtiSC-Black-Kunlun.ttf")
    if not os.path.exists(font_path):
        raise SystemExit("missing assets/SongtiSC-Black-Kunlun.ttf — run scripts/make_font_subset.py first")
    font = bpy.data.fonts.load(font_path)
    font.pack()
    print(f"Font loaded + packed: {font.name!r} ({font.filepath})")

    # waterfall texture + material
    img = make_waterfall_texture()
    water_mat = make_waterfall_material(img)

    # diorama
    rock, nonman = build_rock(diorama, root)
    assert nonman == 0, f"Rock_Base is not a closed manifold shell ({nonman} bad edges)"
    build_stream_and_waterfall(diorama, root, water_mat, img)
    build_paifang(diorama, root, font)
    build_stairs(diorama, root)
    build_terrace(diorama, root)
    build_hall(diorama, root)
    build_pine(diorama, root)
    lantern_core = build_shelf_dressing(diorama, root)
    proto, proto_tris = build_cloud_proto(proto_coll)
    build_clouds(diorama, root, proto_coll, proto)

    # studio
    scene.frame_set(1)
    bpy.context.view_layer.update()
    cam0 = bpy.data.objects.new("Cam_Hero", bpy.data.cameras.new("Cam_Hero"))
    studio.objects.link(cam0)
    cam0.data.type = "ORTHO"
    cd_info = {"cam": cam0}
    configure_render(scene)
    # fit then rebuild studio around the fitted camera
    pts = collect_points(diorama)
    hd = hero_direction()
    bounds, center = fit_ortho_camera(cam0, hd, pts, aspect=HERO_W / HERO_H, margin=HERO_MARGIN)
    # remove helper camera + recreate all cameras cleanly in setup_cameras
    bpy.data.objects.remove(cam0, do_unlink=True)
    cam, center = setup_cameras(scene, studio, diorama)
    setup_studio(scene, studio, {"cam": cam, "center": center}, lantern_core)
    configure_render(scene)

    # world-space bounds of the exported diorama for the build log
    scene.frame_set(1)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for p in collect_points(diorama, frames=(1, 61)):
        for k in range(3):
            mn[k] = min(mn[k], p[k])
            mx[k] = max(mx[k], p[k])
    print(f"Diorama bounds (frames 1 & 61): x {mn.x:.4f}..{mx.x:.4f}, y {mn.y:.4f}..{mx.y:.4f}, z {mn.z:.4f}..{mx.z:.4f}")
    scene["title"] = "Kunlun Cliff Sect Gate"
    scene["cloud_count"] = CLOUD_COUNT
    scene["loop_frames"] = CLOUD_FRAMES
    scene["clip_name"] = CLIP_NAME

    blend = os.path.join(ROOT, "scene.blend")
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print("SAVED", blend, os.path.getsize(blend), "bytes")


if __name__ == "__main__":
    main()
