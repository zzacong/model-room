"""Generate the tileable-in-place web textures for the brick wall.

Run:  Blender -b scene.blend --python scripts/make_textures.py

scene.blend keeps a fully procedural Cycles brick shader.  glTF cannot carry
node graphs, so this script bakes an equivalent look for Model Room into four
image maps under assets/textures/:

  brick_basecolor.jpg  dark running-bond brick albedo with the pink neon spill
                       pre-lit into the colour (sRGB)
  brick_emissive.jpg   the same pink spill as an emissive map, masked by the
                       brick faces and cut by the mortar joints (sRGB)
  brick_normal.jpg     tangent-space normal map from the height field
  brick_orm.jpg        R = ambient occlusion, G = roughness, B = metallic

The spill is computed from the actual Neon_OPEN tube centreline in scene.blend,
so the baked glow lines up with the tube geometry exported to glTF.
"""
import math
import os

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "textures")
os.makedirs(OUT_DIR, exist_ok=True)

TEX_W, TEX_H = 3072, 1920
WALL_W, WALL_H = 2.40, 1.50
ROW_H = 0.075
N_COURSES = int(round(WALL_H / ROW_H))
MORTAR_HALF = 0.006
SEED = 20261221
rng = np.random.default_rng(SEED)

px_x = WALL_W / TEX_W
px_z = WALL_H / TEX_H

x_axis = ((np.arange(TEX_W) + 0.5) / TEX_W - 0.5) * WALL_W
z_axis = (0.5 - (np.arange(TEX_H) + 0.5) / TEX_H) * WALL_H
X, Z = np.meshgrid(x_axis, z_axis)

SINK = np.zeros((TEX_H, TEX_W, 3), dtype=np.float32)


# ------------------------------------------------------------------ noise helpers
def vnoise(cells_x, cells_z, seed):
    r = np.random.default_rng(seed)
    gx = int(math.ceil(cells_x * WALL_W)) + 3
    gz = int(math.ceil(cells_z * WALL_H)) + 3
    grid = r.random((gz, gx), dtype=np.float32)
    u = (X + WALL_W / 2.0) * cells_x
    v = (Z + WALL_H / 2.0) * cells_z
    ix = np.floor(u).astype(np.int32)
    iz = np.floor(v).astype(np.int32)
    fx = (u - ix).astype(np.float32)
    fz = (v - iz).astype(np.float32)
    fx = fx * fx * (3.0 - 2.0 * fx)
    fz = fz * fz * (3.0 - 2.0 * fz)
    a = grid[iz, ix]
    b = grid[iz, ix + 1]
    c = grid[iz + 1, ix]
    d = grid[iz + 1, ix + 1]
    return (a * (1.0 - fx) + b * fx) * (1.0 - fz) + (c * (1.0 - fx) + d * fx) * fz


def fbm(cells_x, cells_z, seed, octaves=4, gain=0.5):
    total = np.zeros((TEX_H, TEX_W), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cz = float(cells_x), float(cells_z)
    for o in range(octaves):
        total += amp * vnoise(cx, cz, seed + o * 101)
        norm += amp
        amp *= gain
        cx *= 2.0
        cz *= 2.0
    return total / norm


def smoothstep(e0, e1, v):
    t = np.clip((v - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def srgb_encode(lin):
    lin = np.clip(lin, 0.0, None)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1.0 / 2.4) - 0.055)


# ------------------------------------------------------------------ brick layout
course = np.floor((WALL_H / 2.0 - Z) / ROW_H).astype(np.int32)
course = np.clip(course, 0, N_COURSES - 1)
brick_id = np.zeros((TEX_H, TEX_W), dtype=np.int32)
dxl = np.zeros((TEX_H, TEX_W), dtype=np.float32)
dxr = np.zeros((TEX_H, TEX_W), dtype=np.float32)
dzb = np.zeros((TEX_H, TEX_W), dtype=np.float32)
dzt = np.zeros((TEX_H, TEX_W), dtype=np.float32)

brick_count = 0
for k in range(N_COURSES):
    top = WALL_H / 2.0 - k * ROW_H
    bottom = top - ROW_H
    rows = course == k
    start = -WALL_W / 2.0 - rng.uniform(0.06, 0.30)
    if k % 2 == 1:
        start -= 0.105
    joints = [start]
    while joints[-1] < WALL_W / 2.0 + 0.34:
        joints.append(joints[-1] + rng.uniform(0.195, 0.305))
    joints = np.asarray(joints, dtype=np.float32)
    xs = X[rows]
    idx = np.searchsorted(joints, xs, side="right") - 1
    left = joints[idx]
    right = joints[idx + 1]
    brick_id[rows] = brick_count + idx.astype(np.int32)
    dxl[rows] = xs - left
    dxr[rows] = right - xs
    dzb[rows] = Z[rows] - bottom
    dzt[rows] = top - Z[rows]
    brick_count += len(joints) - 1

print("BRICK_COUNT", brick_count)

# ------------------------------------------------------------------ per-brick attributes
PALETTE = np.array(
    [
        [0.072, 0.066, 0.063],   # charcoal
        [0.050, 0.047, 0.046],   # soot black
        [0.090, 0.072, 0.062],   # warm umber
        [0.104, 0.064, 0.052],   # oxblood
        [0.060, 0.066, 0.076],   # blue slate
        [0.084, 0.056, 0.058],   # maroon
        [0.100, 0.082, 0.070],   # dusty tan
    ],
    dtype=np.float32,
)
PALETTE_WEIGHTS = np.array([0.26, 0.21, 0.19, 0.09, 0.12, 0.08, 0.05])
palette_idx = rng.choice(len(PALETTE), size=brick_count, p=PALETTE_WEIGHTS)
bright = rng.uniform(0.82, 1.10, size=brick_count).astype(np.float32)
rough_brick = rng.uniform(0.76, 0.90, size=brick_count).astype(np.float32)
tilt_x = rng.uniform(-1.0, 1.0, size=brick_count).astype(np.float32)
tilt_z = rng.uniform(-1.0, 1.0, size=brick_count).astype(np.float32)
speck = rng.uniform(0.94, 1.06, size=brick_count).astype(np.float32)

mottle = fbm(3.2, 3.2, SEED + 7, octaves=4)
grain = fbm(34.0, 34.0, SEED + 23, octaves=3)
streak = vnoise(15.0, 2.4, SEED + 41)
pits = vnoise(95.0, 95.0, SEED + 59)
fine_edge = fbm(60.0, 60.0, SEED + 71, octaves=2)

edge = np.minimum(np.minimum(dxl, dxr), np.minimum(dzb, dzt))
edge_w = edge + (fine_edge - 0.5) * 0.0024
bevel = smoothstep(MORTAR_HALF - 0.0005, MORTAR_HALF + 0.0060, edge_w)
face = smoothstep(MORTAR_HALF - 0.0010, MORTAR_HALF + 0.0048, edge_w)

albedo = PALETTE[palette_idx[brick_id]] * bright[brick_id][..., None]
mod = (
    1.0
    + 0.20 * (mottle - 0.5)
    + 0.10 * (grain - 0.5)
    + 0.045 * (pits - 0.5)
    - 0.10 * np.clip((streak - 0.52) * 2.6, 0.0, 1.0)
)
brick_col = albedo * mod[..., None] * speck[brick_id][..., None]
# Dirt and ambient occlusion hugging the mortar joints.
brick_col *= (0.74 + 0.26 * bevel)[..., None]

mortar_col = np.array([0.070, 0.065, 0.060], dtype=np.float32) * (
    0.80 + 0.40 * grain[..., None]
)
albedo_map = brick_col * face[..., None] + mortar_col * (1.0 - face)[..., None]

# ------------------------------------------------------------------ height -> normal
tilt_mix = tilt_x[brick_id] * ((dxl - dxr) / (dxl + dxr + 1e-6)) + tilt_z[brick_id] * (
    (dzt - dzb) / (dzt + dzb + 1e-6)
)
h_brick = face * (0.0050 + 0.00085 * tilt_mix + 0.0007 * (grain - 0.5))
h_mortar = (1.0 - face) * (0.0007 + 0.0011 * grain)
h_map = h_brick + h_mortar

dh_dx = np.gradient(h_map, axis=1) / px_x
dh_drow = np.gradient(h_map, axis=0) / px_z
NORMAL_STRENGTH = 0.80
nx = -dh_dx * NORMAL_STRENGTH
ny = dh_drow * NORMAL_STRENGTH
nz = np.ones_like(nx)
inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + 1.0)
nx *= inv_len
ny *= inv_len
nz = inv_len
normal_rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=-1)

# ------------------------------------------------------------------ ORM
roughness = face * np.clip(rough_brick[brick_id] + 0.06 * (pits - 0.5), 0.62, 0.96) + (
    1.0 - face
) * 0.95
occlusion = 0.44 + 0.56 * np.clip(h_map / 0.0048, 0.0, 1.0) ** 0.75
orm_rgb = np.stack([occlusion, roughness, np.zeros_like(roughness)], axis=-1)


# ------------------------------------------------------------------ neon spill from the real tube curve
def tube_polyline_world(curve_obj, per_segment=64):
    mw = curve_obj.matrix_world
    lines = []
    for sp in curve_obj.data.splines:
        pts = sp.bezier_points
        n = len(pts)
        closed = sp.use_cyclic_u
        seg_count = n if closed else n - 1
        P = []
        subs = 10
        for i in range(seg_count):
            a, b = pts[i], pts[(i + 1) % n]
            p0, p1, p2, p3 = mw @ a.co, mw @ a.handle_right, mw @ b.handle_left, mw @ b.co
            for k in range(per_segment):
                t = k / per_segment
                mt = 1.0 - t
                p = (
                    p0 * (mt ** 3) + p1 * (3.0 * mt * mt * t)
                    + p2 * (3.0 * mt * t * t) + p3 * (t ** 3)
                )
                P.append((p.x, p.z))
                if i == seg_count - 1 and k == per_segment - 1 and not closed:
                    P.append((p3.x, p3.z))
        lines.append(np.asarray(P, dtype=np.float32))
    return lines


neon = bpy.data.objects.get("Neon_OPEN")
if neon is None:
    raise SystemExit("Neon_OPEN curve is missing from scene.blend")

mask = np.zeros((TEX_H, TEX_W), dtype=np.float32)
for pts in tube_polyline_world(neon):
    seg_a = pts[:-1]
    seg_b = pts[1:]
    mids = 0.5 * (seg_a + seg_b)
    starts = np.concatenate([seg_a, mids], axis=0)
    ends = np.concatenate([mids, seg_b], axis=0)
    lens = np.linalg.norm(ends - starts, axis=1)
    steps = max(1, int(math.ceil(float(lens.max()) / 0.0015))) if len(lens) else 1
    t = np.linspace(0.0, 1.0, steps + 1, dtype=np.float32)[:, None]
    samples = starts[:, None, :] + (ends - starts)[:, None, :] * t[None, :, :]
    samples = samples.reshape(-1, 2)
    cols = ((samples[:, 0] + WALL_W / 2.0) / WALL_W * TEX_W).astype(np.int32)
    rows = ((WALL_H / 2.0 - samples[:, 1]) / WALL_H * TEX_H).astype(np.int32)
    valid = (cols >= 0) & (cols < TEX_W) & (rows >= 0) & (rows < TEX_H)
    cols = cols[valid]
    rows = rows[valid]
    for oy in (-2, -1, 0, 1, 2):
        for ox in (-2, -1, 0, 1, 2):
            if ox * ox + oy * oy <= 5:
                mask[np.clip(rows + oy, 0, TEX_H - 1), np.clip(cols + ox, 0, TEX_W - 1)] = 1.0


def gauss_blur(img, sigma_px):
    fy = np.fft.fftfreq(img.shape[0])[:, None].astype(np.float32)
    fx = np.fft.rfftfreq(img.shape[1])[None, :].astype(np.float32)
    kernel = np.exp(-2.0 * (np.pi ** 2) * (sigma_px ** 2) * (fx * fx + fy * fy))
    return np.fft.irfft2(np.fft.rfft2(img) * kernel, s=img.shape).astype(np.float32)


px_m = 0.5 * (px_x + px_z)
spill_raw = (
    0.58 * gauss_blur(mask, 0.024 / px_m)
    + 0.30 * gauss_blur(mask, 0.078 / px_m)
    + 0.12 * gauss_blur(mask, 0.210 / px_m)
)
spill_norm = float(np.percentile(spill_raw, 99.7))
spill = np.clip(spill_raw / spill_norm, 0.0, 1.15)
# Mortar joints sit in shadow, so they catch less coloured light than brick faces.
spill_visible = spill * (0.26 + 0.74 * face)
print(
    "SPILL_STATS max_raw", round(float(spill_raw.max()), 4),
    "norm", round(spill_norm, 4),
    "wall_center", round(float(spill_visible[TEX_H // 2, TEX_W // 2]), 3),
)

# ------------------------------------------------------------------ composite maps
v_frac = (Z + WALL_H / 2.0) / WALL_H
grad = 0.86 + 0.30 * v_frac
ambient = np.array([0.40, 0.45, 0.64], dtype=np.float32) * 0.62
pink_light = np.array([1.0, 0.085, 0.42], dtype=np.float32) * 1.22
light_total = ambient[None, None, :] * grad[..., None] + pink_light[None, None, :] * spill_visible[..., None]
base_lin = albedo_map * light_total
base_srgb = np.clip(srgb_encode(base_lin), 0.0, 1.0)

albedo_lum = albedo_map @ np.array([0.30, 0.56, 0.14], dtype=np.float32)
emissive_gain = 0.62 * np.clip(albedo_lum / 0.066, 0.50, 1.65)
emissive_lin = np.array([1.0, 0.055, 0.40], dtype=np.float32) * (
    np.power(np.clip(spill_visible, 0.0, 1.15), 1.45) * emissive_gain
)[..., None]
emissive_srgb = np.clip(srgb_encode(emissive_lin), 0.0, 1.0)

print(
    "BASE_STATS mean_srgb", [round(float(base_srgb[..., c].mean()), 3) for c in range(3)],
    "max_srgb", [round(float(base_srgb[..., c].max()), 3) for c in range(3)],
)
print(
    "EMISSIVE_STATS mean_srgb", [round(float(emissive_srgb[..., c].mean()), 3) for c in range(3)],
    "max_srgb", [round(float(emissive_srgb[..., c].max()), 3) for c in range(3)],
)


def save_image(name, rgb, fmt, quality, colorspace):
    rgb = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    rgba = np.ones((TEX_H, TEX_W, 4), dtype=np.float32)
    rgba[..., :3] = rgb[::-1]  # Blender stores bottom row first
    img = bpy.data.images.new(name, TEX_W, TEX_H, alpha=False, float_buffer=False)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = fmt
    ext = ".jpg" if fmt == "JPEG" else ".png"
    path = os.path.join(OUT_DIR, name + ext)
    img.save(filepath=path, quality=quality)
    bpy.data.images.remove(img)
    print("SAVED", path, os.path.getsize(path), "bytes")


save_image("brick_basecolor", base_srgb, "JPEG", 90, "sRGB")
save_image("brick_emissive", emissive_srgb, "JPEG", 88, "sRGB")
save_image("brick_normal", normal_rgb, "JPEG", 94, "Non-Color")
save_image("brick_orm", orm_rgb, "JPEG", 90, "Non-Color")

# Optional inspection preview: base colour plus emissive, in a temp folder.
args = bpy.context.scene.get("dummy", None)
preview_dir = os.environ.get("NEON_TEXTURE_PREVIEW")
if preview_dir:
    os.makedirs(preview_dir, exist_ok=True)
    preview = np.clip(base_srgb + emissive_srgb * 0.9, 0.0, 1.0)
    rgba = np.ones((TEX_H, TEX_W, 4), dtype=np.float32)
    rgba[..., :3] = preview[::-1]
    img = bpy.data.images.new("preview", TEX_W, TEX_H, alpha=False, float_buffer=False)
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "JPEG"
    img.save(filepath=os.path.join(preview_dir, "wall_preview.jpg"), quality=90)
    bpy.data.images.remove(img)
    print("PREVIEW", os.path.join(preview_dir, "wall_preview.jpg"))
