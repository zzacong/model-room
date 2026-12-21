"""Read-only audit of the Fuzzy Tennis scene and web export.

Run: Blender -b scene.blend --python scripts/check_scene.py

Independently re-measures everything from the saved datablocks: the 65.0 mm felt
core and its density-mask vertex group, the 3.0 mm seam band, all 32,000 hair
curves (count, polyline lengths, root distances to the analytic seam curve,
tilt, curl, colour variation, envelope) and the exported model.glb. Writes
assets/audit.json and exits non-zero if any check fails. scene.blend is never
modified.
"""
import hashlib
import json
import math
import os
import struct

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

# independent expected values (task specification + build parameters)
EXP_SEED = 20260621
MIN_STRANDS = 20000
HAIR_MIN, HAIR_MAX = 0.0006, 0.0012
R_SKIN = 0.0325
CORE_DIAMETER = 0.065
ENVELOPE_DIAMETER = 0.067
SEAM_WIDTH = 0.003
SEAM_HALF = 0.0015
SEAM_CROWN = 0.00016
MASK_ZERO = 0.00185
MASK_ONE = 0.00235
MAX_INSIDE_PCT = 1.0
N_SEAM_SAMPLES = 3600

failures = []
checks = []


def check(label, condition, detail=""):
    ok = bool(condition)
    checks.append({"label": label, "pass": ok, "detail": str(detail)})
    print(f"{'PASS' if ok else 'FAIL'} {label}: {detail}")
    if not ok:
        failures.append(label)
    return ok


def seam_unit(t):
    t = np.asarray(t, dtype=np.float64)
    return np.stack([(3.0 * np.cos(t) + np.cos(3.0 * t)) * 0.25,
                     (3.0 * np.sin(t) - np.sin(3.0 * t)) * 0.25,
                     (math.sqrt(3.0) * 0.5) * np.sin(2.0 * t)], axis=-1)


SEAM_T = np.arange(N_SEAM_SAMPLES) * (2.0 * math.pi / N_SEAM_SAMPLES)
SEAM_LINE = seam_unit(SEAM_T) * R_SKIN          # metres, local ball frame
SEAM_LINE_CHORD = np.linalg.norm(np.roll(SEAM_LINE, -1, axis=0) - SEAM_LINE, axis=1).sum()


def seam_arc_distance(points_m, chunk=1024):
    """Brute-force independent geodesic arc distance (m) from points to the seam curve."""
    pts = np.asarray(points_m, dtype=np.float64)
    out = np.empty(len(pts), dtype=np.float64)
    for i in range(0, len(pts), chunk):
        a = pts[i:i + chunk]
        d2 = ((a[:, None, :] - SEAM_LINE[None, :, :]) ** 2).sum(axis=-1)
        chord = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
        ang = 2.0 * np.arcsin(np.clip(chord / (2.0 * R_SKIN), 0.0, 1.0))
        out[i:i + chunk] = R_SKIN * ang
    return out


def srgb(lin):
    lin = np.clip(np.asarray(lin, dtype=np.float64), 0.0, None)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1.0 / 2.4) - 0.055)


def stats(a):
    a = np.asarray(a, dtype=np.float64)
    return {"min": float(a.min()), "max": float(a.max()), "mean": float(a.mean()),
            "median": float(np.median(a)), "std": float(a.std()),
            "p05": float(np.percentile(a, 5)), "p95": float(np.percentile(a, 95))}


scene = bpy.context.scene
measured = {}

# ----------------------------------------------------------------------------- layout & provenance
ball_col = bpy.data.collections.get("TennisBall")
studio_col = bpy.data.collections.get("Studio")
check("TennisBall collection holds core, seam and fuzz", ball_col is not None and
      {o.name for o in ball_col.objects} == {"TennisBall_Core", "Seam_Band", "TennisBall_Fuzz"},
      f"{sorted(o.name for o in ball_col.objects) if ball_col else None}")
check("Studio collection is separate", studio_col is not None and
      not ({o.name for o in ball_col.objects} & {o.name for o in studio_col.objects}),
      f"{len(studio_col.objects) if studio_col else 0} studio objects (backdrop, lights, cameras)")
core = bpy.data.objects["TennisBall_Core"]
seam = bpy.data.objects["Seam_Band"]
fuzz = bpy.data.objects["TennisBall_Fuzz"]
check("Fuzz is a real Hair Curves object", fuzz.type == "CURVES" and isinstance(fuzz.data, bpy.types.Curves),
      f"type={fuzz.type}, data={fuzz.data.bl_rna.identifier}")
seed = int(fuzz.get("seed", -1))
check("Fixed random seed 20260621", seed == EXP_SEED, f"TennisBall_Fuzz['seed']={seed}, scene seed={scene.get('fuzzy_tennis_seed')}")
ball_z = float(fuzz.location.z)
check("All ball parts share one frame", all(abs(o.location.x) < 1e-9 and abs(o.location.y) < 1e-9 and abs(o.location.z - ball_z) < 1e-9 for o in (core, seam, fuzz)),
      f"object origins at (0, 0, {ball_z * 1000:.3f} mm)")
check("Ball rests on studio floor z=0", abs(ball_z - 0.0335) < 1e-6, f"centre height {ball_z * 1000:.2f} mm")

# ----------------------------------------------------------------------------- core sphere & density mask
me = core.data
co = np.empty(len(me.vertices) * 3, dtype=np.float32)
me.vertices.foreach_get("co", co)
co = co.reshape(-1, 3).astype(np.float64)
rad = np.linalg.norm(co, axis=1)
core_diam = 2.0 * float(rad.mean())
measured["core"] = {"vertices": int(len(co)), "radius_mean_m": float(rad.mean()), "radius_min_m": float(rad.min()),
                    "radius_max_m": float(rad.max()), "diameter_m": core_diam}
check("Felt core sphere diameter 65.0 mm", abs(core_diam - CORE_DIAMETER) < 2e-6 and float(rad.max() - rad.min()) < 1e-5,
      f"mean diameter {core_diam * 1000:.4f} mm over {len(co)} vertices (spread {(rad.max() - rad.min()) * 1000:+.5f} mm)")

dirs = co / rad[:, None]
d_core = seam_arc_distance(co)
# vertex group weights
vg = core.vertex_groups.get("seam_density_mask")
check("Density-mask vertex group exists on the core", vg is not None, "vertex group 'seam_density_mask'")
w = np.zeros(len(co), dtype=np.float64)
gi = vg.index
for v in me.vertices:
    for g in v.groups:
        if g.group == gi:
            w[v.index] = g.weight
expect_w = np.clip((d_core - MASK_ZERO) / (MASK_ONE - MASK_ZERO), 0.0, 1.0)
expect_w = expect_w * expect_w * (3.0 - 2.0 * expect_w)
zero_mask = d_core < MASK_ZERO
w_err = float(np.abs(w - expect_w).max())
check("Core vertex weights follow the seam density-mask field", w_err < 6e-3, f"max |w - smoothstep(d)| = {w_err:.5f} over {len(co)} vertices")
check("Zero-weight vertices never reach into the seam + clearance band",
      bool((w[zero_mask] < 1e-4).all()) and float(w[d_core < MASK_ZERO - 5e-5].max(initial=0.0)) < 1e-4,
      f"{int(zero_mask.sum())} vertices within {MASK_ZERO * 1000:.2f} mm of the seam centre line, max weight {float(w[zero_mask].max()):.5f}")
check("Open-felt vertices carry full density", float(w[d_core > MASK_ONE + 5e-5].min(initial=1.0)) > 0.9995,
      f"min weight beyond {MASK_ONE * 1000:.2f} mm = {float(w[d_core > MASK_ONE + 5e-5].min(initial=1.0)):.6f}")
measured["core_mask"] = {"zero_weight_vertices": int((w < 1e-4).sum()), "full_weight_vertices": int((w > 0.999).sum()),
                         "max_weight_in_zero_band": float(w[zero_mask].max()), "max_weight_error": w_err}
rng = np.random.default_rng(EXP_SEED + 7)
samp = rng.normal(size=(60000, 3))
samp /= np.linalg.norm(samp, axis=1, keepdims=True)
d_samp = seam_arc_distance(samp * R_SKIN)
mask_samp = np.clip((d_samp - MASK_ZERO) / (MASK_ONE - MASK_ZERO), 0.0, 1.0)
mask_samp = mask_samp * mask_samp * (3.0 - 2.0 * mask_samp)
zero_area_pct = float((d_samp < MASK_ZERO).mean() * 100.0)
full_area_pct = float((d_samp >= MASK_ONE).mean() * 100.0)
measured["core_mask"].update({"zero_band_area_pct": zero_area_pct, "full_density_area_pct": full_area_pct,
                              "seam_band_area_pct": float((d_samp < SEAM_HALF).mean() * 100.0)})

# ----------------------------------------------------------------------------- seam band
sme = seam.data
sco = np.empty(len(sme.vertices) * 3, dtype=np.float32)
sme.vertices.foreach_get("co", sco)
sco = sco.reshape(-1, 3).astype(np.float64)
srad = np.linalg.norm(sco, axis=1)
CROSS = 13
T = len(sco) // CROSS
check("Seam band is a closed 640 x 12 quad loop", len(sme.vertices) == T * CROSS and all(len(p.vertices) == 4 for p in sme.polygons)
      and T == 640 and len(sme.polygons) == 640 * 12, f"{T} rings x {CROSS} vertices, {len(sme.polygons)} quads")
check("Seam band hugs the spherical surface (within 0.16 mm crown)", float(srad.min()) >= R_SKIN - 1e-6 and
      abs(float(srad.max()) - (R_SKIN + SEAM_CROWN)) < 3e-6, f"vertex radius {srad.min() * 1000:.4f} .. {srad.max() * 1000:.4f} mm")
rings = sco.reshape(T, CROSS, 3)
ring_dirs = rings / np.linalg.norm(rings, axis=2, keepdims=True)
edge_angle = np.arccos(np.clip((ring_dirs[:, 0, :] * ring_dirs[:, -1, :]).sum(axis=1), -1.0, 1.0))
widths = edge_angle * R_SKIN
chord_widths = np.linalg.norm(rings[:, 0, :] - rings[:, -1, :], axis=1)
# where the band centre sits relative to the analytic seam curve
centre_pts = rings[:, CROSS // 2, :]
# match each ring to its analytic seam t: ring k was generated at t_k = 2 pi k / T
seam_ref = seam_unit(np.arange(T) * (2.0 * math.pi / T)) * R_SKIN
centre_off_angle = np.arccos(np.clip((centre_pts / np.linalg.norm(centre_pts, axis=1, keepdims=True) * (seam_ref / R_SKIN)).sum(axis=1), -1, 1))
measured["seam"] = {"rings": T, "quads": len(sme.polygons), "vertices": len(sco),
                    "width_arc_mean_m": float(widths.mean()), "width_arc_min_m": float(widths.min()), "width_arc_max_m": float(widths.max()),
                    "width_chord_mean_m": float(chord_widths.mean()),
                    "centreline_length_m": float(SEAM_LINE_CHORD),
                    "crown_height_m": float(srad.max() - R_SKIN),
                    "centre_angular_offset_max_m": float((float(centre_off_angle.max()) * R_SKIN)),
                    "uv_layers": [u.name for u in sme.uv_layers]}
check("Seam width is 3.000 mm across the spherical surface", abs(float(widths.mean()) - SEAM_WIDTH) < 1e-5 and float(widths.max() - widths.min()) < 1e-6,
      f"geodesic width {widths.mean() * 1000:.4f} mm (min {widths.min() * 1000:.4f}, max {widths.max() * 1000:.4f}); chord {chord_widths.mean() * 1000:.4f} mm")
check("Seam follows the analytic tennis-ball curve on the sphere", float(centre_off_angle.max()) * R_SKIN < 2e-5,
      f"max centre offset {float(centre_off_angle.max()) * R_SKIN * 1e6:.2f} um over {T} rings")
# closed loop: every ring has 13 verts; boundary edges only on the two long edges -> 2*T boundary edges
edge_use = {}
for p in sme.polygons:
    vs = list(p.vertices)
    for i in range(4):
        e = (min(vs[i], vs[(i + 1) % 4]), max(vs[i], vs[(i + 1) % 4]))
        edge_use[e] = edge_use.get(e, 0) + 1
boundary = sum(1 for c in edge_use.values() if c == 1)
non_manifold = sum(1 for c in edge_use.values() if c > 2)
check("Seam is one continuous seamless loop (two boundary edges per ring, none non-manifold)", boundary == 2 * T and non_manifold == 0,
      f"{boundary} boundary edges = 2 x {T} rings, {non_manifold} non-manifold edges")
face_n = np.array([p.normal[:] for p in sme.polygons])
face_c = np.array([p.center[:] for p in sme.polygons])
check("Seam faces point outward", float((face_n * face_c).sum(axis=1).min()) > 0.0, f"min n.c = {(face_n * face_c).sum(axis=1).min():.2e}")
seam_len = float(SEAM_LINE_CHORD)
measured["seam"]["band_area_cm2"] = seam_len * SEAM_WIDTH * 1e4

# ----------------------------------------------------------------------------- hair curves
hc = fuzz.data
n_curves = len(hc.curves)
n_pts = len(hc.points)
pos = np.empty(n_pts * 3, dtype=np.float32)
hc.attributes["position"].data.foreach_get("vector", pos)
pts_all = pos.reshape(-1, 3).astype(np.float64)
offsets = np.empty(n_curves + 1, dtype=np.int32)
hc.curve_offset_data.foreach_get("value", offsets)
counts = np.diff(offsets)
P = int(counts[0])
uniform = bool((counts == P).all())
check("Hair curve count >= 20,000", n_curves >= MIN_STRANDS, f"{n_curves:,} individual hair curves")
check("Every hair curve has the same point count", uniform and n_curves * P == n_pts and P == 6, f"{P} points per strand, {n_pts:,} curve points")
ct = hc.attributes.get("curve_type")
curve_type_vals = sorted(set(int(d.value) for d in ct.data)) if ct else []
check("Hair curves are POLY splines (rendered geometry = audited polyline)", curve_type_vals == [1], f"curve_type attribute values {curve_type_vals} (POLY=1)")

pts = pts_all.reshape(n_curves, P, 3)
seg = np.diff(pts, axis=1)
seg_len = np.linalg.norm(seg, axis=-1)
lengths = seg_len.sum(axis=1)
L = stats(lengths)
measured["strands"] = {"count": int(n_curves), "points_per_strand": P, "length": L,
                       "length_min_mm": L["min"] * 1000, "length_max_mm": L["max"] * 1000, "length_mean_mm": L["mean"] * 1000,
                       "length_median_mm": L["median"] * 1000, "length_std_mm": L["std"] * 1000}
check("All strand lengths lie within 0.6-1.2 mm", L["min"] >= HAIR_MIN - 1e-6 and L["max"] <= HAIR_MAX + 1e-6,
      f"min {L['min'] * 1000:.4f} mm, max {L['max'] * 1000:.4f} mm")
check("Strand lengths span the full 0.6-1.2 mm range", L["min"] <= HAIR_MIN + 5e-6 and L["max"] >= HAIR_MAX - 5e-6 and 8.5e-4 < L["mean"] < 9.5e-4,
      f"min {L['min'] * 1000:.4f}, max {L['max'] * 1000:.4f}, mean {L['mean'] * 1000:.4f}, median {L['median'] * 1000:.4f}, std {L['std'] * 1000:.4f} mm")
hist, edges = np.histogram(lengths * 1000, bins=12, range=(0.6, 1.2))
measured["strands"]["length_histogram_mm_bins"] = {"edges": [round(float(e), 3) for e in edges], "counts": [int(c) for c in hist]}
check("Lengths are evenly spread (uniform stratified over 12 bins)", hist.min() > 0.6 * hist.mean(), f"bin counts {hist.min()}..{hist.max()} (mean {hist.mean():.0f})")
rad_attr = np.empty(n_pts, dtype=np.float32)
hc.attributes["radius"].data.foreach_get("value", rad_attr)
rads = rad_attr.reshape(n_curves, P).astype(np.float64)
measured["strands"]["radius_root_um"] = [float(rads[:, 0].min() * 1e6), float(rads[:, 0].max() * 1e6)]
measured["strands"]["radius_tip_um"] = [float(rads[:, -1].min() * 1e6), float(rads[:, -1].max() * 1e6)]
check("Hair radius attribute tapers from root to tip", bool((rads[:, 0] > rads[:, -1]).all()) and 70e-6 <= rads[:, 0].min() and rads[:, 0].max() <= 120e-6,
      f"root radius {rads[:, 0].min() * 1e6:.1f}-{rads[:, 0].max() * 1e6:.1f} um, tip {rads[:, -1].min() * 1e6:.1f}-{rads[:, -1].max() * 1e6:.1f} um")

# ----------------------------------------------------------------------------- seam mask audit of the actual roots
roots = pts[:, 0, :]
root_rad = np.linalg.norm(roots, axis=1)
check("Every hair root sits on the 65.0 mm felt core", float(np.abs(root_rad - R_SKIN).max()) < 2e-6, f"root radius {root_rad.min() * 1000:.4f}..{root_rad.max() * 1000:.4f} mm")
d_roots = seam_arc_distance(roots)
inside = d_roots < SEAM_HALF
in_zero = d_roots < MASK_ZERO
in_fade = (d_roots >= MASK_ZERO) & (d_roots < MASK_ONE)
n_inside = int(inside.sum())
pct_inside = n_inside / n_curves * 100.0
n_zero = int(in_zero.sum())
pct_zero = n_zero / n_curves * 100.0
measured["seam_mask_audit"] = {
    "roots_total": int(n_curves), "roots_inside_seam": n_inside, "pct_roots_inside_seam": pct_inside,
    "roots_in_zero_density_band": n_zero, "pct_roots_in_zero_density_band": pct_zero,
    "roots_in_fade_band": int(in_fade.sum()), "pct_roots_in_fade_band": float(in_fade.sum() / n_curves * 100.0),
    "min_root_arc_distance_m": float(d_roots.min()), "p05_root_arc_distance_m": float(np.percentile(d_roots, 5)),
    "median_root_arc_distance_m": float(np.median(d_roots)),
    "clearance_min_beyond_seam_edge_m": float(d_roots.min() - SEAM_HALF),
    "seam_half_width_m": SEAM_HALF, "mask_zero_half_width_m": MASK_ZERO, "mask_one_half_width_m": MASK_ONE,
}
check("Roots inside the seam mask < 1% of strands", pct_inside < MAX_INSIDE_PCT,
      f"{n_inside} of {n_curves:,} roots inside the 3 mm seam = {pct_inside:.4f}% (target < 1%)")
check("No root lies in the zero-density band (seam + 0.35 mm clearance)", n_zero == 0,
      f"min root arc distance to seam centre line {d_roots.min() * 1000:.4f} mm = seam edge 1.5000 mm + {measured['seam_mask_audit']['clearance_min_beyond_seam_edge_m'] * 1000:.4f} mm")
# root density vs mask: rejection sampling proportional to the mask, so the expected share of
# roots in any band is E[mask * 1_band] / E[mask] over the sphere
u_roots = roots / root_rad[:, None]
mask_mean = float(mask_samp.mean())
fade_sel = (d_samp >= MASK_ZERO) & (d_samp < MASK_ONE)
expect_fade_frac = float((mask_samp * fade_sel).mean() / mask_mean * 100.0)
observed_fade_frac = measured["seam_mask_audit"]["pct_roots_in_fade_band"]
check("Root placement follows the smooth mask density (fade band)", abs(observed_fade_frac - expect_fade_frac) < 0.12,
      f"fade-band roots {observed_fade_frac:.3f}% of strands vs mask-weighted expectation {expect_fade_frac:.3f}%")
# radial density check on the open felt: the two polar caps |z| > sin 60 deg
cap_sel = np.abs(samp[:, 2]) > math.sqrt(3.0) / 2.0
cap_frac = float((np.abs(u_roots[:, 2]) > math.sqrt(3.0) / 2.0).mean() * 100.0)
expect_cap = float((mask_samp * cap_sel).mean() / mask_mean * 100.0)
check("Roots are uniformly spread over the open felt (area-proportional caps)", abs(cap_frac - expect_cap) < 0.8,
      f"|z| > 0.866 caps hold {cap_frac:.2f}% of roots vs mask-weighted expectation {expect_cap:.2f}%")

# ----------------------------------------------------------------------------- envelope & fuzz thickness
allrad = np.linalg.norm(pts, axis=-1)
max_rad_all = float(allrad.max())
max_rad_tip = float(allrad[:, -1].max())
env_diam = 2.0 * max_rad_all
heights = allrad[:, -1] - allrad[:, 0]
# lowest/highest world z of any hair point
zmin = float(ball_z + pts[..., 2].min())
zmax = float(ball_z + pts[..., 2].max())
measured["envelope"] = {"max_radius_any_point_m": max_rad_all, "envelope_diameter_m": env_diam,
                        "envelope_diameter_from_tips_m": 2.0 * max_rad_tip,
                        "fuzz_height": stats(heights), "lowest_hair_z_world_m": zmin, "highest_hair_z_world_m": zmax}
check("Overall diameter including fuzz is 67.0 mm", abs(env_diam - ENVELOPE_DIAMETER) < 4e-5 and max_rad_tip > R_SKIN + 0.00095,
      f"2 x max strand-point radius = {env_diam * 1000:.4f} mm; 2 x max tip radius = {2 * max_rad_tip * 1000:.4f} mm")
check("Felt core is 65.0 mm and fuzz adds a sub-millimetre beard", abs(2 * R_SKIN - 0.065) < 1e-9 and 0.0002 <= heights.min() and heights.max() <= 0.001001,
      f"tip height above skin: min {heights.min() * 1000:.4f} mm, mean {heights.mean() * 1000:.4f} mm, max {heights.max() * 1000:.4f} mm")
check("Fuzz forms the ground contact on the studio floor", zmin >= -1e-5 and zmin < 0.0002,
      f"lowest fuzz point world z = {zmin * 1000:.4f} mm (floor z=0), felt core bottom at {(ball_z - R_SKIN) * 1000:.2f} mm")

# ----------------------------------------------------------------------------- direction & colour variation
tangent = seg / np.maximum(seg_len[..., None], 1e-12)
tilt0 = np.degrees(np.arccos(np.clip((tangent[:, 0, :] * u_roots).sum(axis=1), -1.0, 1.0)))
chord_dir = pts[:, -1, :] - pts[:, 0, :]
chord_dir /= np.linalg.norm(chord_dir, axis=1, keepdims=True)
tilt_chord = np.degrees(np.arccos(np.clip((chord_dir * u_roots).sum(axis=1), -1.0, 1.0)))
bend = np.degrees(np.arccos(np.clip((tangent[:, 0, :] * chord_dir).sum(axis=1), -1.0, 1.0)))
# lean azimuths should be spread around the normal
tan_vec = tangent[:, 0, :] - (tangent[:, 0, :] * u_roots).sum(axis=1, keepdims=True) * u_roots
tn = np.linalg.norm(tan_vec, axis=1)
# azimuth measured in a random per-root tangent frame so a uniform distribution maps to flat bins
rng_a = np.random.default_rng(EXP_SEED + 99)
rv = rng_a.normal(size=(n_curves, 3))
ref = np.cross(u_roots, rv)
ref /= np.linalg.norm(ref, axis=1, keepdims=True)
ref2 = np.cross(u_roots, ref)
azim = np.arctan2((tan_vec * ref2).sum(axis=1), (tan_vec * ref).sum(axis=1))
az_hist = np.histogram(azim, bins=12, range=(-math.pi, math.pi))[0]
measured["direction"] = {"tilt_at_root_deg": stats(tilt0), "tilt_of_chord_deg": stats(tilt_chord), "bend_deg": stats(bend),
                         "azimuth_hist_12bins": [int(c) for c in az_hist]}
check("Strands are not plain radial spikes: tilt and curl vary", tilt0.mean() > 12.0 and tilt0.std() > 5.0 and bend.mean() > 1.5,
      f"root tilt mean {tilt0.mean():.1f} deg (p95 {np.percentile(tilt0, 95):.1f}), chord tilt mean {tilt_chord.mean():.1f} deg, curl/bend mean {bend.mean():.1f} deg")
check("Lean directions are spread in azimuth", az_hist.min() > 0.85 * az_hist.mean(), f"12-bin azimuth counts {az_hist.min()}..{az_hist.max()}")
# fringe bias away from the seam: tangential lean should point away from the seam near the edge
near_roots = np.flatnonzero((d_roots < MASK_ZERO + 0.00025) & (tn > 0.4e-4))
if len(near_roots) > 20:
    nr = roots[near_roots]
    # away direction = nearest seam point minus root, projected on the tangent plane
    d2 = ((nr[:, None, :] - SEAM_LINE[None, :, :]) ** 2).sum(axis=-1)
    near_pt = SEAM_LINE[np.argmin(d2, axis=1)]
    away = nr - near_pt
    away -= (away * u_roots[near_roots]).sum(axis=1, keepdims=True) * u_roots[near_roots]
    away /= np.linalg.norm(away, axis=1, keepdims=True)
    cos_away = (tan_vec[near_roots] * away).sum(axis=1) / tn[near_roots]
    away_frac = float((cos_away > 0.3).mean())
else:
    away_frac = 0.0
measured["direction"]["near_seam_roots"] = int(len(near_roots))
measured["direction"]["near_seam_strands_leaning_away_frac"] = away_frac
check("Fringe near the seam parts away from the seam edge", away_frac > 0.80, f"{away_frac * 100:.1f}% of {len(near_roots)} near-edge strands lean away from the seam (cos > 0.3)")

col = np.empty(n_pts * 4, dtype=np.float32)
hc.attributes["fuzz_color"].data.foreach_get("color", col)
col = col.reshape(n_curves, P, 4).astype(np.float64)
root_srgb = srgb(col[:, 0, :3])
tip_srgb = srgb(col[:, -1, :3])
tint_srgb = srgb((col[:, 0, :3] * 0.45 + col[:, -1, :3] * 0.55))
tint_lum = tint_srgb @ np.array([0.2126, 0.7152, 0.0722])
# hue in degrees
r_, g_, b_ = tint_srgb[:, 0], tint_srgb[:, 1], tint_srgb[:, 2]
hue = np.degrees(np.arctan2(math.sqrt(3.0) * (g_ - b_), 2.0 * r_ - g_ - b_)) % 360.0
measured["colour"] = {
    "mean_root_srgb": [float(v * 255) for v in root_srgb.mean(axis=0)],
    "mean_tip_srgb": [float(v * 255) for v in tip_srgb.mean(axis=0)],
    "mean_tint_srgb": [float(v * 255) for v in tint_srgb.mean(axis=0)],
    "tint_hue_deg": stats(hue), "tint_luminance_std": float(tint_lum.std()),
    "tint_luminance_range": [float(tint_lum.min()), float(tint_lum.max())],
    "unique_tints_8bit": int(len(np.unique(np.round(tint_srgb * 255), axis=0))),
    "unique_root_8bit": int(len(np.unique(np.round(root_srgb * 255), axis=0))),
    "unique_tip_8bit": int(len(np.unique(np.round(tip_srgb * 255), axis=0))),
}
mr, mg, mb = measured["colour"]["mean_tint_srgb"]
tr, tg, tb = measured["colour"]["mean_tip_srgb"]
rr, rg, rb = measured["colour"]["mean_root_srgb"]
check("Felt colour is fluorescent yellow-green", mg > 215 and mr > 180 and mg >= mr and mb < 90 and tint_lum.std() > 0.02,
      f"mean tint sRGB ({mr:.0f}, {mg:.0f}, {mb:.0f}) = #{int(round(mr)):02X}{int(round(mg)):02X}{int(round(mb)):02X}; mean root ({rr:.0f}, {rg:.0f}, {rb:.0f}) -> tip ({tr:.0f}, {tg:.0f}, {tb:.0f})")
check("Per-strand colour varies subtly", 1500 < measured["colour"]["unique_tints_8bit"] and 3.0 < tint_lum.std() * 255 < 25.0 and float(hue.std()) > 1.5,
      f"{measured['colour']['unique_tints_8bit']:,} distinct 8-bit tints, hue std {hue.std():.1f} deg, luminance std {tint_lum.std() * 255:.1f}/255")
check("Strands brighten from root to tip", float((tip_srgb.mean(axis=0) - root_srgb.mean(axis=0)).sum()) > 0.3,
      f"mean sRGB sum root {root_srgb.mean() * 3 * 255:.0f} -> tip {tip_srgb.mean() * 3 * 255:.0f}")

# ----------------------------------------------------------------------------- materials, studio, render setup
def mat_nodes(name):
    m = bpy.data.materials.get(name)
    return (m, set(n.bl_idname for n in m.node_tree.nodes)) if m and m.node_tree else (m, set())


m_fuzz, n_fuzz = mat_nodes("Fuzz_OpticYellow")
m_seam, n_seam = mat_nodes("Seam_WhiteCloth")
m_core, n_core = mat_nodes("Core_FeltUndercoat")
check("Hair material uses Principled Hair BSDF + fuzz_color attribute", m_fuzz is not None and "ShaderNodeBsdfHairPrincipled" in n_fuzz and "ShaderNodeAttribute" in n_fuzz
      and fuzz.data.materials and fuzz.data.materials[0] == m_fuzz, "Fuzz_OpticYellow: Principled Hair (Chiang, COLOR) + diffuse + emission, tinted by fuzz_color")
hair_node = [n for n in m_fuzz.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfHairPrincipled"][0] if m_fuzz else None
check("Hair BSDF reads the colour attribute directly", hair_node is not None and hair_node.parametrization == "COLOR" and any(l.to_node == hair_node and l.to_socket.name == "Color" for l in m_fuzz.node_tree.links),
      f"model={hair_node.model}, parametrization={hair_node.parametrization}" if hair_node else "missing")
check("Seam and core materials assigned", seam.data.materials and seam.data.materials[0] == m_seam and core.data.materials and core.data.materials[0] == m_core,
      "Seam_WhiteCloth on Seam_Band, Core_FeltUndercoat on TennisBall_Core")
cams = sorted(o.name for o in bpy.data.objects if o.type == "CAMERA")
lights = sorted(o.name for o in bpy.data.objects if o.type == "LIGHT")
check("Studio cameras present", cams == ["Cam_Back", "Cam_Fuzz", "Cam_Hero", "Cam_Seam"], ", ".join(cams))
check("Four area lights", lights == ["Light_Fill", "Light_Key", "Light_RimLeft", "Light_RimRight"] and all(bpy.data.objects[n].data.type == "AREA" for n in lights), ", ".join(lights))
check("Hero render setup", scene.camera is not None and scene.camera.name == "Cam_Hero" and scene.render.engine == "CYCLES"
      and scene.render.resolution_x == 1600 and scene.render.resolution_y == 1000,
      f"camera {scene.camera.name if scene.camera else None}, engine {scene.render.engine}, {scene.render.resolution_x}x{scene.render.resolution_y}")

# ----------------------------------------------------------------------------- determinism hash and report.json
digest = hashlib.sha256(pts.astype("<f4").tobytes() + rads.astype("<f4").tobytes() + col.astype("<f4").tobytes()).hexdigest()
stored = str(fuzz.get("geometry_sha256", ""))
check("Stored geometry SHA-256 matches the saved hair data", digest == stored, f"{digest[:16]}... ({len(digest)} hex chars)")
report_path = os.path.join(ASSETS, "report.json")
report = {}
if os.path.exists(report_path):
    with open(report_path) as fh:
        report = json.load(fh)
rep_ok = (report.get("generator", {}).get("seed") == EXP_SEED and report.get("generator", {}).get("geometry_sha256") == digest
          and report.get("strands", {}).get("count") == n_curves
          and abs(report.get("strands", {}).get("length_min_m", 0) - L["min"]) < 1e-7
          and abs(report.get("strands", {}).get("length_max_m", 0) - L["max"]) < 1e-7
          and abs(report.get("seam_mask_audit", {}).get("pct_roots_inside_seam", 9) - pct_inside) < 1e-9)
check("assets/report.json agrees with the independently measured values", rep_ok,
      f"seed {report.get('generator', {}).get('seed')}, sha {str(report.get('generator', {}).get('geometry_sha256'))[:12]}..., count {report.get('strands', {}).get('count')}")
check("assets/report.json carries the target figures", report.get("ball", {}).get("target_overall_diameter_m") == 0.067
      and report.get("strands", {}).get("target_length_min_m") == 0.0006 and report.get("strands", {}).get("target_length_max_m") == 0.0012
      and report.get("seam", {}).get("width_m") == 0.003, "67 mm ball, 0.6-1.2 mm strands, 3 mm seam")

# ----------------------------------------------------------------------------- GLB on disk
glb_path = os.path.join(ROOT, "model.glb")
glb = {}
if os.path.exists(glb_path):
    with open(glb_path, "rb") as fh:
        blob = fh.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    jlen, jtype = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + jlen].decode("utf-8"))
    acc = doc["accessors"]
    tris_by_mesh, verts_by_mesh, attrs_by_mesh = {}, {}, {}
    gmin = np.array([np.inf] * 3)
    gmax = np.array([-np.inf] * 3)
    for mesh in doc["meshes"]:
        name = mesh.get("name", "?")
        tris_by_mesh[name] = sum(acc[p["indices"]]["count"] // 3 for p in mesh["primitives"])
        verts_by_mesh[name] = sum(acc[p["attributes"]["POSITION"]]["count"] for p in mesh["primitives"])
        attrs_by_mesh[name] = sorted(set(k for p in mesh["primitives"] for k in p["attributes"]))
        for p in mesh["primitives"]:
            pa = acc[p["attributes"]["POSITION"]]
            gmin = np.minimum(gmin, np.array(pa["min"]))
            gmax = np.maximum(gmax, np.array(pa["max"]))
    names = [n.get("name") for n in doc.get("nodes", [])]
    glb = {
        "bytes": len(blob), "magic": magic.decode("ascii"), "version": version, "declared_length": length,
        "nodes": names, "meshes": tris_by_mesh, "vertices": verts_by_mesh, "attributes": attrs_by_mesh,
        "materials": [m.get("name") for m in doc.get("materials", [])],
        "images": len(doc.get("images", [])), "textures": len(doc.get("textures", [])),
        "animations": len(doc.get("animations", [])), "cameras": len(doc.get("cameras", [])),
        "extensionsUsed": doc.get("extensionsUsed", []),
        "triangles_total": int(sum(tris_by_mesh.values())), "vertices_total": int(sum(verts_by_mesh.values())),
        "bounds_min_m": gmin.tolist(), "bounds_max_m": gmax.tolist(), "bounds_size_m": (gmax - gmin).tolist(),
        "json_chunk_bytes": jlen,
    }
    check("model.glb is a valid glTF 2.0 binary", magic == b"glTF" and version == 2 and length == len(blob) and jtype == 0x4E4F534A,
          f"{len(blob):,} bytes, JSON chunk {jlen:,} bytes")
    check("GLB holds core, seam and fuzz meshes only", sorted(names) == ["Ball_Core", "Ball_Fuzz", "Ball_Seam"]
          and sorted(doc["materials"][i]["name"] for i in range(len(doc.get("materials", [])))) == ["Web_Core_OpticFelt", "Web_Fuzz_OpticYellow", "Web_Seam_White"],
          f"nodes {names}; materials {glb['materials']}")
    check("GLB fuzz is one tapered ribbon (2 triangles) per saved hair strand", tris_by_mesh.get("FuzzRibbonsMesh") == 2 * n_curves and verts_by_mesh.get("FuzzRibbonsMesh") == 4 * n_curves
          and "COLOR_0" in attrs_by_mesh.get("FuzzRibbonsMesh", []), f"FuzzRibbonsMesh {tris_by_mesh.get('FuzzRibbonsMesh'):,} tris / {verts_by_mesh.get('FuzzRibbonsMesh'):,} verts, attributes {attrs_by_mesh.get('FuzzRibbonsMesh')}")
    check("GLB seam keeps its 3 mm band mesh with UVs", tris_by_mesh.get("SeamBandMesh") == 2 * 640 * 12 and "TEXCOORD_0" in attrs_by_mesh.get("SeamBandMesh", []),
          f"SeamBandMesh {tris_by_mesh.get('SeamBandMesh'):,} tris, attributes {attrs_by_mesh.get('SeamBandMesh')}")
    check("GLB fits the 67 mm ball envelope", float((gmax - gmin).max()) <= ENVELOPE_DIAMETER + 0.0002 and float((gmax - gmin).min()) >= ENVELOPE_DIAMETER - 0.0004,
          f"bounds size {[round(float(v) * 1000, 3) for v in (gmax - gmin)]} mm (Y-up, ball centred on origin)")
    check("GLB carries no lights, cameras, animations, textures or extensions", not doc.get("cameras") and not doc.get("animations") and not doc.get("images")
          and not doc.get("extensionsUsed") and not any("Light" in (n.get("name") or "") or "Cam" in (n.get("name") or "") for n in doc.get("nodes", [])),
          f"{glb['bytes'] / 1e6:.2f} MB, {glb['triangles_total']:,} triangles, {glb['vertices_total']:,} vertices")
    check("GLB size is web-friendly (< 8 MB)", len(blob) < 8_000_000, f"{len(blob) / 1024 / 1024:.2f} MiB")
else:
    check("model.glb exists", False, "run scripts/export_glb.py first")
measured["glb"] = glb

# ----------------------------------------------------------------------------- write audit.json
audit = {
    "project": "fuzzy-tennis",
    "audited_with": f"Blender {bpy.app.version_string}",
    "passed": len([c for c in checks if c["pass"]]),
    "failed": len(failures),
    "failures": failures,
    "measured": measured,
    "checks": checks,
}
out_audit = os.path.join(ASSETS, "audit.json")
with open(out_audit, "w") as fh:
    json.dump(audit, fh, indent=2)
print(f"\nAUDIT {audit['passed']}/{len(checks)} checks passed; wrote {out_audit}")
print(f"MEASURED strands={n_curves} len_mm=[{L['min'] * 1000:.4f}, {L['max'] * 1000:.4f}] mean={L['mean'] * 1000:.4f} "
      f"roots_inside_seam={n_inside} ({pct_inside:.4f}%) min_root_distance_mm={d_roots.min() * 1000:.4f} "
      f"seam_width_mm={widths.mean() * 1000:.4f} envelope_diameter_mm={env_diam * 1000:.4f}")
if failures:
    print("FAILED:", failures)
    raise SystemExit(1)
print("ALL CHECKS PASSED")
