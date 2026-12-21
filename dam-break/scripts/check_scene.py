"""Read-only audit of Dam Break: constraints, baked cache, measured report figures and exports.

Run: Blender -b scene.blend --python scripts/check_scene.py

Nothing is saved. Every figure in assets/simulation_report.json is re-measured from the
saved scene and cache; the GLB, renders, thumbnail, model.json and export report are read
back from disk and checked independently.
"""
import gzip
import hashlib
import json
import os
import re
import struct
import sys

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
failures = []
passed = 0


def check(label, condition, detail):
    global passed
    status = "PASS" if condition else "FAIL"
    print(f"{status} {label}: {detail}")
    if condition:
        passed += 1
    else:
        failures.append(label)


def close(a, b, tol=1e-4):
    return abs(float(a) - float(b)) <= tol


def vec_close(a, b, tol=1e-4):
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def load_json(rel):
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ----------------------------------------------------------------------------- task constraints
TASK = {
    "domain_m": (4.0, 1.5, 2.0),
    "flow_m": (1.0, 1.4, 1.5),
    "flow_volume_m3": 2.1,
    "obstacle_count": 3,
    "obstacle_radius_m": 0.15,
    "obstacle_height_m": 0.80,
    "min_resolution": 64,
    "fps": 24,
    "frame_start": 1,
    "frame_end": 120,
    "measured_frames": (10, 60, 120),
}

scene = bpy.context.scene
D = bpy.data

# ----------------------------------------------------------------------------- scene + timeline
check("scene.project", scene.get("project") == "dam-break" and scene.name == "DamBreak",
      f"project={scene.get('project')!r}, scene={scene.name!r}")
check("scene.metric_metres", scene.unit_settings.system == "METRIC" and close(scene.unit_settings.scale_length, 1.0),
      f"system={scene.unit_settings.system}, scale={scene.unit_settings.scale_length}")
check("scene.fps_24", scene.render.fps == TASK["fps"] and close(scene.render.fps_base, 1.0),
      f"fps={scene.render.fps}, fps_base={scene.render.fps_base}")
check("scene.frame_range_1_120", (scene.frame_start, scene.frame_end) == (TASK["frame_start"], TASK["frame_end"]),
      f"frame_start={scene.frame_start}, frame_end={scene.frame_end}")
check("scene.baked_metadata", bool(scene.get("sim_baked")) and scene.get("sim_engine") == "Mantaflow liquid",
      f"sim_baked={scene.get('sim_baked')}, engine={scene.get('sim_engine')!r}")

# ----------------------------------------------------------------------------- domain
domain = D.objects.get("Fluid_Domain")
check("domain.exists", domain is not None and domain.type == "MESH", f"Fluid_Domain={domain.type if domain else None}")
fmod = domain.modifiers.get("Fluid")
ds = fmod.domain_settings if fmod else None
check("domain.fluid_modifier", fmod is not None and fmod.fluid_type == "DOMAIN", f"fluid_type={fmod.fluid_type if fmod else None}")
check("domain.type_liquid", ds is not None and ds.domain_type == "LIQUID", f"domain_type={ds.domain_type if ds else None}")
# Base-mesh bounds: the evaluated domain object is the generated liquid surface, not the 4 x 1.5 x 2 m box.
base_pts = [domain.matrix_world @ v.co for v in domain.data.vertices]
dmin = [min(p[i] for p in base_pts) for i in range(3)]
dmax = [max(p[i] for p in base_pts) for i in range(3)]
dims = tuple(round(dmax[i] - dmin[i], 5) for i in range(3))
check("domain.size_4x1.5x2", vec_close(dims, TASK["domain_m"], 1e-4),
      f"dimensions={dims} m, world bounds {tuple(round(v, 4) for v in dmin)} .. {tuple(round(v, 4) for v in dmax)}")
check("domain.bounds_centred", vec_close(dmin, (-2.0, -0.75, -1.0), 1e-4) and vec_close(dmax, (2.0, 0.75, 1.0), 1e-4),
      f"x[{dmin[0]:.4f}, {dmax[0]:.4f}] y[{dmin[1]:.4f}, {dmax[1]:.4f}] z[{dmin[2]:.4f}, {dmax[2]:.4f}]")
check("domain.closed_sides_bottom_open_top",
      ds.use_collision_border_front and ds.use_collision_border_back and ds.use_collision_border_left
      and ds.use_collision_border_right and ds.use_collision_border_bottom and not ds.use_collision_border_top,
      f"front={ds.use_collision_border_front} back={ds.use_collision_border_back} left={ds.use_collision_border_left} "
      f"right={ds.use_collision_border_right} bottom={ds.use_collision_border_bottom} top={ds.use_collision_border_top}")
res_x = int(ds.resolution_max)
res_y = int(round(res_x * TASK["domain_m"][1] / TASK["domain_m"][0]))
res_z = int(round(res_x * TASK["domain_m"][2] / TASK["domain_m"][0]))
check("domain.resolution_at_least_64", res_x >= TASK["min_resolution"],
      f"resolution_max={res_x} (>= {TASK['min_resolution']}), effective grid {res_x} x {res_y} x {res_z}, cell {TASK['domain_m'][0] / res_x:.5f} m")
check("domain.surface_mesh_enabled", bool(ds.use_mesh), f"use_mesh={ds.use_mesh}, mesh_scale={ds.mesh_scale}, generator={ds.mesh_generator}")
check("domain.gravity", vec_close(ds.gravity, (0.0, 0.0, -9.81), 1e-3), f"gravity={[round(v, 3) for v in ds.gravity]}")
check("domain.cache_settings", ds.cache_type == "ALL" and ds.cache_frame_start == 1 and ds.cache_frame_end == 120
      and ds.cache_directory == "//cache/fluid",
      f"type={ds.cache_type}, frames {ds.cache_frame_start}-{ds.cache_frame_end}, directory={ds.cache_directory!r}")
cache_dir = bpy.path.abspath(ds.cache_directory)
cache_in_project = os.path.normpath(cache_dir) == os.path.normpath(os.path.join(ROOT, "cache", "fluid"))
check("cache.project_local", cache_in_project, f"resolved {cache_dir}")
check("cache.baked_flags", bool(ds.has_cache_baked_data) and bool(ds.has_cache_baked_mesh),
      f"has_cache_baked_data={ds.has_cache_baked_data}, has_cache_baked_mesh={ds.has_cache_baked_mesh}")


def frame_files(subdir, prefix, suffix):
    directory = os.path.join(cache_dir, subdir)
    out = []
    for f in range(1, 121):
        path = os.path.join(directory, f"{prefix}{f:04d}{suffix}")
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            out.append(path)
    return out


data_files = frame_files("data", "fluid_data_", ".vdb")
mesh_files = frame_files("mesh", "fluid_mesh_", ".bobj.gz")
config_files = frame_files("config", "config_", ".uni")
cache_bytes = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _, fns in os.walk(cache_dir) for fn in fns) if os.path.isdir(cache_dir) else 0
check("cache.files_frames_1_120", len(data_files) == 120 and len(mesh_files) == 120 and len(config_files) == 120,
      f"data={len(data_files)} mesh={len(mesh_files)} config={len(config_files)} for frames 1-120, {cache_bytes / 1e6:.1f} MB on disk")

# The cache config written at bake time records the grid; decode its gzip header independently.
baked_res = None
try:
    with gzip.open(os.path.join(cache_dir, "config", "config_0001.uni"), "rb") as handle:
        header = handle.read(16)
    baked_res = list(struct.unpack("<4i", header))
except Exception as exc:  # pragma: no cover
    print("  cache config read error:", exc)
check("cache.baked_grid_resolution", baked_res is not None and baked_res[1:] == [res_x, res_y, res_z] and baked_res[1] >= 64,
      f"cache config header ints={baked_res} -> baked grid {baked_res[1:4] if baked_res else None} (>= 64)")

smooth_mod = domain.modifiers.get("Liquid_Display_Smooth")
check("domain.display_smooth_modifier", smooth_mod is not None and smooth_mod.type == "NODES" and smooth_mod.node_group is not None,
      f"Geometry Nodes modifier {smooth_mod.name if smooth_mod else None!r}: Set Shade Smooth (display only)")

# ----------------------------------------------------------------------------- flow reservoir
flow = D.objects.get("Liquid_Reservoir")
ffmod = flow.modifiers.get("Fluid") if flow else None
fs = ffmod.flow_settings if ffmod else None
check("flow.exists", flow is not None and flow.type == "MESH" and ffmod is not None and ffmod.fluid_type == "FLOW",
      f"Liquid_Reservoir fluid_type={ffmod.fluid_type if ffmod else None}")
check("flow.geometry_liquid_source",
      fs is not None and fs.flow_type == "LIQUID" and fs.flow_behavior == "GEOMETRY" and fs.flow_source == "MESH",
      f"flow_type={fs.flow_type}, flow_behavior={fs.flow_behavior}, flow_source={fs.flow_source}")
fdims = tuple(round(v, 5) for v in flow.dimensions)
fcorners = [flow.matrix_world @ Vector(c) for c in flow.bound_box]
fmin = [min(c[i] for c in fcorners) for i in range(3)]
fmax = [max(c[i] for c in fcorners) for i in range(3)]
fvol = fdims[0] * fdims[1] * fdims[2]
check("flow.size_1x1.4x1.5", vec_close(fdims, TASK["flow_m"], 1e-4) and close(fvol, TASK["flow_volume_m3"], 1e-3),
      f"dimensions={fdims} m, volume={fvol:.4f} m3")
check("flow.at_left_end", vec_close(fmin, (-2.0, -0.7, -1.0), 1e-4) and vec_close(fmax, (-1.0, 0.7, 0.5), 1e-4),
      f"x[{fmin[0]:.3f}, {fmax[0]:.3f}] y[{fmin[1]:.3f}, {fmax[1]:.3f}] z[{fmin[2]:.3f}, {fmax[2]:.3f}] (domain left end x=-2.0, floor z=-1.0)")
check("flow.stationary", not fs.use_initial_velocity and flow.animation_data is None and flow.parent is None
      and vec_close(fs.velocity_coord, (0.0, 0.0, 0.0), 1e-6),
      f"use_initial_velocity={fs.use_initial_velocity}, animation_data={flow.animation_data}, parent={flow.parent}, velocity_coord={tuple(fs.velocity_coord)}")
check("flow.hidden_from_render", bool(flow.hide_render), f"hide_render={flow.hide_render} (source volume is simulation-only)")

# ----------------------------------------------------------------------------- obstacles
obstacle_coll = D.collections.get("Obstacles")
obstacles = sorted(obstacle_coll.all_objects, key=lambda o: o.name) if obstacle_coll else []
check("obstacles.count_3", len(obstacles) == TASK["obstacle_count"] and [o.name for o in obstacles] == ["Obstacle_1", "Obstacle_2", "Obstacle_3"],
      f"objects={[o.name for o in obstacles]}")
obstacle_rows = []
for ob in obstacles:
    em = ob.modifiers.get("Collision")
    eff_ok = em is not None and em.fluid_type == "EFFECTOR" and em.effector_settings.effector_type == "COLLISION"
    mesh = ob.data
    n = len(mesh.vertices)
    radii = [float(np.hypot(v.co.x, v.co.y)) for v in mesh.vertices]
    zs = [v.co.z for v in mesh.vertices]
    r_measured = (min(radii) + max(radii)) / 2.0
    h_measured = max(zs) - min(zs)
    world = [ob.matrix_world @ v.co for v in mesh.vertices]
    zmin, zmax = min(p.z for p in world), max(p.z for p in world)
    xmin, xmax = min(p.x for p in world), max(p.x for p in world)
    ymin, ymax = min(p.y for p in world), max(p.y for p in world)
    diameter_x, diameter_y = xmax - xmin, ymax - ymin
    downstream = xmin > 0.0
    on_floor = close(zmin, -1.0, 1e-4)
    inside = xmin >= -2.0 and xmax <= 2.0 and ymin >= -0.75 and ymax <= 0.75 and zmax <= 1.0
    row = {
        "name": ob.name, "radius": r_measured, "height": h_measured, "count": n,
        "center": [round(v, 4) for v in ob.matrix_world.translation],
        "z": [round(zmin, 4), round(zmax, 4)], "x": [round(xmin, 4), round(xmax, 4)],
        "diam": [round(diameter_x, 4), round(diameter_y, 4)], "collision": bool(eff_ok), "downstream": downstream,
        "mat": ob.data.materials[0].name if ob.data.materials else None,
    }
    obstacle_rows.append(row)
    ok = (eff_ok and n == 128 and close(max(radii) - min(radii), 0.0, 1e-4) and close(r_measured, 0.15, 1e-4)
          and close(h_measured, 0.80, 1e-4) and close(diameter_x, 0.30, 1e-3) and close(diameter_y, 0.30, 1e-3)
          and downstream and on_floor and inside and row["mat"] == "Obstacle_Copper")
    check(f"obstacle.{ob.name}", ok,
          f"cylinder r={r_measured:.4f} m (diam {diameter_x:.4f} x {diameter_y:.4f} m), h={h_measured:.4f} m, {n} verts, "
          f"center xy=({row['center'][0]}, {row['center'][1]}), z[{zmin:.3f}, {zmax:.3f}], collision={eff_ok}, "
          f"downstream(x_min>0)={downstream}, material={row['mat']}")
pair_ok = True
pair_details = []
for i in range(len(obstacles)):
    for j in range(i + 1, len(obstacles)):
        a, b = obstacles[i].matrix_world.translation, obstacles[j].matrix_world.translation
        dist = float(np.hypot(a.x - b.x, a.y - b.y))
        pair_details.append(f"{obstacles[i].name}-{obstacles[j].name} {dist:.3f} m")
        if dist < 2.0 * 0.15 + 0.05:
            pair_ok = False
check("obstacles.separated", pair_ok, "; ".join(pair_details) + " (centre spacing > 2r + 5 cm)")
check("obstacles.all_in_downstream_half", all(r["x"][0] > 0.0 for r in obstacle_rows),
      "x_min " + ", ".join(f"{r['name']}={r['x'][0]:.2f} m" for r in obstacle_rows))

# ----------------------------------------------------------------------------- evaluate liquid surface
def liquid_stats(frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = domain.evaluated_get(dg)
    mesh = ev.to_mesh()
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        ev.to_mesh_clear()
        return None
    mesh.calc_loop_triangles()
    n_tris = len(mesh.loop_triangles)
    co = np.empty(n_verts * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(n_verts, 3)
    tri = np.empty(n_tris * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(n_tris, 3)
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    enclosed = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    smooth_polys = sum(1 for p in mesh.polygons if p.use_smooth)
    digest = hashlib.sha256(co.astype(np.float32).tobytes() + tri.astype(np.int32).tobytes()).hexdigest()
    stats = {
        "frame": frame, "vertices": n_verts, "triangles": n_tris,
        "x_min": float(co[:, 0].min()), "x_max": float(co[:, 0].max()),
        "y_min": float(co[:, 1].min()), "y_max": float(co[:, 1].max()),
        "z_min": float(co[:, 2].min()), "z_max": float(co[:, 2].max()),
        "enclosed_volume_m3": enclosed, "sha256": digest,
        "smooth_polys": smooth_polys, "poly_count": len(mesh.polygons), "normals_domain": mesh.normals_domain,
    }
    ev.to_mesh_clear()
    return stats


measured = {f: liquid_stats(f) for f in (1, 10, 22, 60, 120)}
first = measured[1]
check("liquid.initial_volume_frame_1",
      close(first["enclosed_volume_m3"], TASK["flow_volume_m3"], 0.03) and first["x_max"] < -0.95
      and abs((first["y_max"] - first["y_min"]) - 1.4) < 0.06 and abs((first["z_max"] - first["z_min"]) - 1.5) < 0.06
      and abs((first["x_max"] - first["x_min"]) - 1.0) < 0.06,
      f"frame 1: {first['vertices']} verts, bounds x[{first['x_min']:.3f}, {first['x_max']:.3f}] "
      f"y[{first['y_min']:.3f}, {first['y_max']:.3f}] z[{first['z_min']:.3f}, {first['z_max']:.3f}], "
      f"enclosed volume={first['enclosed_volume_m3']:.3f} m3 (nominal 2.100), still at the left end")
check("liquid.display_smooth_shading", measured[22]["smooth_polys"] == measured[22]["poly_count"] and measured[22]["poly_count"] > 0,
      f"frame 22 evaluated polygons smooth-shaded: {measured[22]['smooth_polys']}/{measured[22]['poly_count']}, normals domain={measured[22]['normals_domain']}")
for f in TASK["measured_frames"]:
    m = measured[f]
    check(f"liquid.frame_{f}.generated", m["vertices"] > 0,
          f"frame {f}: {m['vertices']} vertices, {m['triangles']} triangles, bounds x[{m['x_min']:.4f}, {m['x_max']:.4f}] "
          f"z[{m['z_min']:.4f}, {m['z_max']:.4f}], furthest downstream x={m['x_max']:.4f} m")

f10, f60, f120 = measured[10], measured[60], measured[120]
check("liquid.break_progresses", -1.0 < f10["x_max"] < 1.0 and f60["x_max"] > 1.9 and f60["x_max"] > f10["x_max"] + 1.0
      and f10["z_max"] < 0.25 and f60["z_max"] > 0.9,
      f"leading edge x_max: frame 1 {first['x_max']:.3f} -> frame 10 {f10['x_max']:.4f} -> frame 60 {f60['x_max']:.4f} m; "
      f"surface peaks z_max: frame 1 {first['z_max']:.3f}, frame 10 {f10['z_max']:.3f}, frame 60 {f60['z_max']:.3f}")
check("liquid.frame_60_spans_domain", f60["x_min"] <= -1.96 and f60["x_max"] >= 1.96,
      f"frame 60 x span [{f60['x_min']:.4f}, {f60['x_max']:.4f}] m = {f60['x_max'] - f60['x_min']:.4f} m of the 4.0 m tank")
check("liquid.frame_120_active", f120["vertices"] > 30000 and f120["x_max"] >= 1.96 and f120["x_min"] <= -1.96 and f120["z_max"] > -0.5,
      f"frame 120: {f120['vertices']} vertices, x[{f120['x_min']:.4f}, {f120['x_max']:.4f}], z[{f120['z_min']:.4f}, {f120['z_max']:.4f}]")
contained = all(m["x_min"] >= -2.001 and m["x_max"] <= 2.001 and m["y_min"] >= -0.751 and m["y_max"] <= 0.751
                and m["z_min"] >= -1.001 and m["z_max"] <= 1.001 for m in measured.values())
check("liquid.confined_to_domain", contained, "all evaluated liquid vertices at frames 1, 10, 22, 60, 120 lie inside the 4.0 x 1.5 x 2.0 m domain")

# ----------------------------------------------------------------------------- reports vs measurements
sim_report = load_json("assets/simulation_report.json")
check("report.simulation_present", isinstance(sim_report, dict), "assets/simulation_report.json")
if isinstance(sim_report, dict):
    rep = sim_report.get("report", {})
    check("report.baked_frame_range", sim_report.get("baked_frame_range") == [1, 120] and rep.get("baked_frame_range") == [1, 120]
          and sim_report.get("fps") == 24 and rep.get("fps") == 24,
          f"baked_frame_range={rep.get('baked_frame_range')}, fps={rep.get('fps')}, baked_frame_count={sim_report.get('baked_frame_count')}")
    counts = rep.get("liquid_mesh_vertex_counts", {})
    check("report.vertex_counts_match_measured",
          counts.get("frame_10") == f10["vertices"] and counts.get("frame_60") == f60["vertices"] and counts.get("frame_120") == f120["vertices"],
          f"report {counts} vs measured 10:{f10['vertices']} 60:{f60['vertices']} 120:{f120['vertices']}")
    check("report.downstream_frame_60_matches_measured",
          close(rep.get("furthest_downstream_x_m_at_frame_60"), f60["x_max"], 1e-3)
          and close(rep.get("furthest_downstream_from_left_end_m_at_frame_60"), f60["x_max"] + 2.0, 1e-3)
          and close(rep.get("furthest_downstream_fraction_of_domain_at_frame_60"), (f60["x_max"] + 2.0) / 4.0, 1e-3),
          f"x={rep.get('furthest_downstream_x_m_at_frame_60')} m, from left end={rep.get('furthest_downstream_from_left_end_m_at_frame_60')} m, "
          f"fraction={rep.get('furthest_downstream_fraction_of_domain_at_frame_60')} (measured {f60['x_max']:.4f} m)")
    observed = sim_report.get("observed_frames", {})
    obs_ok = all(close(observed.get(f"frame_{f}", {}).get("vertices"), measured[f]["vertices"], 0)
                 and close(observed.get(f"frame_{f}", {}).get("triangles"), measured[f]["triangles"], 0)
                 and close(observed.get(f"frame_{f}", {}).get("furthest_downstream_x_m"), measured[f]["x_max"], 1e-3)
                 for f in (10, 22, 60, 120))
    check("report.observed_frames_match", obs_ok,
          "frames 10/22/60/120 vertex, triangle and x_max values match live evaluation")
    hashes = sim_report.get("liquid_mesh_sha256", {})
    check("report.mesh_hashes_match", all(hashes.get(str(f)) == measured[f]["sha256"] for f in (10, 22, 60, 120)),
          "recomputed SHA-256 of liquid vertices+triangles at frames 10, 22, 60, 120 matches the report")
    trace = sim_report.get("trace", [])
    trace_ok = (len(trace) == 120 and [r["frame"] for r in trace] == list(range(1, 121))
                and all(r["vertices"] > 0 for r in trace)
                and all(r["x_min"] >= -2.0001 and r["x_max"] <= 2.0001 and r["y_min"] >= -0.7501 and r["y_max"] <= 0.7501
                        and r["z_min"] >= -1.0001 and r["z_max"] <= 1.0001 for r in trace))
    peak = max(trace, key=lambda r: r["vertices"]) if trace else {}
    check("report.trace_120_frames_confined", trace_ok,
          f"{len(trace)} rows, peak {peak.get('vertices')} vertices at frame {peak.get('frame')} (frame 1: {trace[0]['vertices'] if trace else None})")
    trace_match = all(close(trace[f - 1]["vertices"], measured[f]["vertices"], 0) and close(trace[f - 1]["x_max"], measured[f]["x_max"], 1e-3)
                      for f in (1, 10, 22, 60, 120)) if len(trace) == 120 else False
    check("report.trace_rows_match", trace_match, "trace rows 1/10/22/60/120 match live vertex counts and x_max")
    dom_rep = sim_report.get("domain", {})
    flow_rep = sim_report.get("flow", {})
    obs_rep = sim_report.get("obstacles", [])
    check("report.params_match_scene",
          vec_close(dom_rep.get("size_m", []), dims, 1e-4) and dom_rep.get("resolution_max") == res_x
          and dom_rep.get("expected_resolution_xyz") == [res_x, res_y, res_z] and dom_rep.get("mesh_enabled") is True
          and vec_close(flow_rep.get("size_m", []), fdims, 1e-4) and flow_rep.get("flow_behavior") == "GEOMETRY"
          and flow_rep.get("flow_type") == "LIQUID" and close(flow_rep.get("initial_volume_m3"), 2.1, 1e-4)
          and len(obs_rep) == 3 and all(close(o.get("radius_m"), 0.15, 1e-6) and close(o.get("height_m"), 0.80, 1e-6)
                                        and o.get("in_downstream_half") is True and o.get("effector_type") == "COLLISION" for o in obs_rep),
          f"domain {dom_rep.get('size_m')} m res {dom_rep.get('resolution_max')} -> {dom_rep.get('expected_resolution_xyz')}; "
          f"flow {flow_rep.get('size_m')} m {flow_rep.get('flow_behavior')}; {len(obs_rep)} cylinders r=0.15 h=0.80 downstream")
    cache_rep = sim_report.get("cache", {})
    check("report.cache_figures", cache_rep.get("has_baked_data") is True and cache_rep.get("has_baked_mesh") is True
          and cache_rep.get("data_frames") == 120 and cache_rep.get("mesh_frames") == 120
          and close(cache_rep.get("megabytes"), cache_bytes / 1e6, 0.2) and cache_rep.get("directory") == "//cache/fluid",
          f"data_frames={cache_rep.get('data_frames')}, mesh_frames={cache_rep.get('mesh_frames')}, "
          f"report {cache_rep.get('megabytes')} MB vs disk {cache_bytes / 1e6:.2f} MB")
    check("report.volume_caveat_documented",
          "Geometry" in sim_report.get("trace_notes", {}).get("enclosed_volume_m3", "")
          and trace[-1]["enclosed_volume_m3"] > trace[0]["enclosed_volume_m3"],
          f"enclosed surface volume {trace[0]['enclosed_volume_m3']} m3 (frame 1) -> {trace[-1]['enclosed_volume_m3']} m3 (frame 120); "
          "Geometry flow top-up noted in trace_notes")

# ----------------------------------------------------------------------------- tank, materials, studio
C = D.collections
tank = [o for o in C["Tank"].all_objects if o.type == "MESH"]
glass = [o for o in tank if o.data.materials and o.data.materials[0].name == "Glass_Tank"]
check("tank.glass_panels_5", len(glass) == 5, f"glass meshes={sorted(o.name for o in glass)}")


def world_bounds(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])


gb = {o.name: world_bounds(o) for o in glass}
glass_ok = (
    vec_close(gb["Tank_Glass_Left"][0], (-2.05, -0.75, -1.0), 1e-4) and vec_close(gb["Tank_Glass_Left"][1], (-2.0, 0.75, 1.0), 1e-4)
    and vec_close(gb["Tank_Glass_Right"][0], (2.0, -0.75, -1.0), 1e-4) and vec_close(gb["Tank_Glass_Right"][1], (2.05, 0.75, 1.0), 1e-4)
    and vec_close(gb["Tank_Glass_Front"][0], (-2.05, -0.80, -1.0), 1e-4) and vec_close(gb["Tank_Glass_Front"][1], (2.05, -0.75, 1.0), 1e-4)
    and vec_close(gb["Tank_Glass_Back"][0], (-2.05, 0.75, -1.0), 1e-4) and vec_close(gb["Tank_Glass_Back"][1], (2.05, 0.80, 1.0), 1e-4)
    and vec_close(gb["Tank_Glass_Floor"][0], (-2.05, -0.80, -1.05), 1e-4) and vec_close(gb["Tank_Glass_Floor"][1], (2.05, 0.80, -1.0), 1e-4)
)
check("tank.glass_matches_domain", glass_ok,
      "inner faces x=+-2.00, y=+-0.75, z=-1.00 exactly on the domain; glass top z=1.00; 5 cm walls/floor; outer x=+-2.05, y=+-0.80, floor bottom z=-1.05")
open_top = all(not (lo[0] < 0.0 < hi[0] and lo[1] < 0.0 < hi[1]) or hi[2] <= 1.0 + 1e-6 for lo, hi in (world_bounds(o) for o in tank))
check("tank.open_top", open_top, "no tank mesh covers the z=1.0 opening (cap rails stay on the rim, opening 4.0 x 1.5 m clear)")
plinth = D.objects.get("Tank_Plinth")
pmin, pmax = world_bounds(plinth)
frame_objs = [o for o in tank if o.data.materials and o.data.materials[0].name == "Tank_Frame_Graphite"]
check("tank.plinth_and_frame",
      len(frame_objs) == 12 and close(pmax[2], -1.05, 1e-4) and close(pmin[2], -1.30, 1e-4)
      and close(pmax[0] - pmin[0], 4.58, 1e-4) and close(pmax[1] - pmin[1], 2.08, 1e-4),
      f"{len(frame_objs)} graphite frame parts (4 posts, 4 cap rails, 4 base channels); plinth {pmax[0] - pmin[0]:.2f} x {pmax[1] - pmin[1]:.2f} x {pmax[2] - pmin[2]:.2f} m, top z={pmax[2]:.2f}")


def principled(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


water = D.materials.get("Water_Liquid")
glass_mat = D.materials.get("Glass_Tank")
copper = D.materials.get("Obstacle_Copper")
wb = principled(water)
gb_ = principled(glass_mat)
vol_node = next((n for n in water.node_tree.nodes if n.type == "VOLUME_ABSORPTION"), None)
mat_out = next(n for n in water.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
check("materials.water", close(wb.inputs["Transmission Weight"].default_value, 1.0, 1e-5) and close(wb.inputs["IOR"].default_value, 1.333, 1e-3)
      and wb.inputs["Roughness"].default_value <= 0.04 and vol_node is not None and bool(mat_out.inputs["Volume"].links),
      f"Water_Liquid transmission={wb.inputs['Transmission Weight'].default_value:.2f}, IOR={wb.inputs['IOR'].default_value:.3f}, "
      f"roughness={wb.inputs['Roughness'].default_value:.3f}, volume absorption density={vol_node.inputs['Density'].default_value if vol_node else None}")
check("materials.glass_and_metals",
      close(gb_.inputs["Transmission Weight"].default_value, 1.0, 1e-5) and close(gb_.inputs["IOR"].default_value, 1.46, 1e-3)
      and gb_.inputs["Roughness"].default_value <= 0.03 and principled(copper).inputs["Metallic"].default_value >= 0.7
      and principled(D.materials["Tank_Frame_Graphite"]).inputs["Metallic"].default_value >= 0.6
      and domain.data.materials[0].name == "Water_Liquid",
      f"Glass_Tank transmission={gb_.inputs['Transmission Weight'].default_value:.2f} IOR={gb_.inputs['IOR'].default_value:.2f} roughness={gb_.inputs['Roughness'].default_value:.3f}; "
      f"copper metallic={principled(copper).inputs['Metallic'].default_value:.2f}; domain material={domain.data.materials[0].name}")

studio = C["Studio"]
lights = sorted(o.name for o in studio.objects if o.type == "LIGHT")
cams = {o.name: o for o in studio.objects if o.type == "CAMERA"}
expected_cams = {"Cam_Hero": 22, "Cam_Early": 10, "Cam_Surge": 60, "Cam_Late": 120, "Cam_Detail": 22, "Cam_Top": 22}
cam_ok = set(cams) == set(expected_cams) and all(
    cams[n]["frame"] == fr and (cams[n]["res_x"], cams[n]["res_y"]) == (1600, 1000) for n, fr in expected_cams.items())
check("studio.cameras", cam_ok and scene.camera.name == "Cam_Hero" and len(lights) == 6,
      f"cameras={ {n: (cams[n]['frame'], int(cams[n]['res_x']), int(cams[n]['res_y'])) for n in sorted(cams)} }; {len(lights)} area lights; scene camera={scene.camera.name}")
hero = cams["Cam_Hero"]
hero_dir = Vector((hero.location.x - 0.05, hero.location.z - 0.0, -(hero.location.y - 0.0))).normalized()
rep_hero_dir = sim_report.get("hero", {}).get("viewer_hero_direction", [])
check("studio.hero_view_direction", vec_close(hero_dir, rep_hero_dir, 0.002),
      f"camera-derived Y-up direction=({hero_dir.x:.4f}, {hero_dir.y:.4f}, {hero_dir.z:.4f}), report={rep_hero_dir}")

# ----------------------------------------------------------------------------- model.json
model = load_json("model.json")
check("model.json.valid", isinstance(model, dict) and all(k in model for k in ("title", "description", "tags", "shape", "accent")),
      f"title={model.get('title') if model else None!r}, shape={model.get('shape') if model else None}, accent={model.get('accent') if model else None}")
if isinstance(model, dict):
    vd = model.get("viewer", {}).get("heroDirection", [])
    vn = Vector(vd).normalized() if len(vd) == 3 else Vector((0, 0, 0))
    check("model.json.viewer_matches_hero",
          model.get("shape") == "wide" and bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", model.get("accent", "")))
          and len(vd) == 3 and (vn - hero_dir).length < 0.002 and len(model.get("tags", [])) >= 3 and len(model.get("description", "")) > 120,
          f"shape={model.get('shape')}, heroDirection={vd}, |delta|={((vn - hero_dir).length if len(vd) == 3 else None)}, tags={model.get('tags')}")

# ----------------------------------------------------------------------------- renders + thumbnail
def png_size(path):
    with open(path, "rb") as handle:
        head = handle.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def webp_size(path):
    with open(path, "rb") as handle:
        head = handle.read(32)
    if head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    tag = head[12:16]
    if tag == b"VP8 " and head[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", head[26:30])
        return (w & 0x3FFF, h & 0x3FFF)
    if tag == b"VP8X":
        w = int.from_bytes(head[24:27], "little") + 1
        h = int.from_bytes(head[27:30], "little") + 1
        return (w, h)
    if tag == b"VP8L" and head[20] == 0x2F:
        bits = int.from_bytes(head[21:25], "little")
        return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    return None


render_names = ["hero", "early", "surge", "late", "top", "detail"]
render_ok = True
render_detail = []
for name in render_names:
    p = os.path.join(ROOT, "renders", f"{name}.png")
    size = png_size(p) if os.path.isfile(p) else None
    render_detail.append(f"{name}.png {size}")
    if size != (1600, 1000):
        render_ok = False
check("renders.six_stills_1600x1000", render_ok, "; ".join(render_detail))
thumb_path = os.path.join(ROOT, "thumbnail.webp")
thumb_size = webp_size(thumb_path) if os.path.isfile(thumb_path) else None
check("thumbnail.webp_1600x1000", thumb_size == (1600, 1000) and os.path.getsize(thumb_path) > 30000,
      f"size={thumb_size}, bytes={os.path.getsize(thumb_path) if os.path.isfile(thumb_path) else None}")

# ----------------------------------------------------------------------------- model.glb read-back
export_report = load_json("assets/export_report.json")
glb_path = os.path.join(ROOT, "model.glb")
glb = None
if os.path.isfile(glb_path):
    with open(glb_path, "rb") as handle:
        blob = handle.read()
    magic, version, total = struct.unpack_from("<4sII", blob, 0)
    if magic == b"glTF" and version == 2 and total == len(blob):
        offset = 12
        while offset < total:
            clen, ctype = struct.unpack_from("<II", blob, offset)
            offset += 8
            if ctype == 0x4E4F534A:
                glb = json.loads(blob[offset:offset + clen].decode("utf-8"))
                break
            offset += clen
check("glb.header", glb is not None, f"model.glb bytes={os.path.getsize(glb_path) if os.path.isfile(glb_path) else None}")
if glb is not None:
    nodes = glb.get("nodes", [])
    meshes = glb.get("meshes", [])
    accessors = glb.get("accessors", [])
    materials = {m.get("name"): m for m in glb.get("materials", [])}
    names = sorted(n.get("name", "?") for n in nodes)
    tris = 0
    verts = 0
    mesh_tris = {}
    for node in nodes:
        if "mesh" not in node:
            continue
        nt = 0
        for prim in meshes[node["mesh"]].get("primitives", []):
            pos = prim["attributes"]["POSITION"]
            verts += accessors[pos]["count"]
            nt += accessors[prim["indices"]]["count"] // 3 if "indices" in prim else accessors[pos]["count"] // 3
        tris += nt
        mesh_tris[node.get("name")] = nt
    excluded = [n for n in names if n in ("Fluid_Domain", "Liquid_Reservoir") or n.startswith("Studio") or n.startswith("Light_") or n.startswith("Cam_")]
    check("glb.scene_shape", len(nodes) == 22 and len(meshes) == 22 and not excluded and len(glb.get("cameras", [])) == 0
          and len(glb.get("animations", [])) == 0 and len(glb.get("skins", [])) == 0 and len(glb.get("images", [])) == 0
          and sum(len(m.get("primitives", [])) for m in meshes) == 22,
          f"{len(nodes)} nodes, {len(meshes)} meshes, 22 primitives, cameras={len(glb.get('cameras', []))}, animations={len(glb.get('animations', []))}, "
          f"skins={len(glb.get('skins', []))}, images={len(glb.get('images', []))}, excluded-sim/studio nodes={excluded}")
    snapshot_name = f"Liquid_Snapshot_Frame_{sim_report['hero']['frame']:03d}"
    check("glb.snapshot_and_obstacles",
          snapshot_name in mesh_tris and 40000 <= mesh_tris[snapshot_name] <= 60000
          and [n for n in names if n.startswith("Obstacle_")] == ["Obstacle_1", "Obstacle_2", "Obstacle_3"]
          and all(mesh_tris[n] == 252 for n in ("Obstacle_1", "Obstacle_2", "Obstacle_3"))
          and "Tank_Plinth" in mesh_tris and "Tank_Glass_Front" in mesh_tris,
          f"{snapshot_name} triangles={mesh_tris.get(snapshot_name)} (frame {sim_report['hero']['frame']}, <= 60,000 budget); "
          f"obstacles={ {n: mesh_tris.get(n) for n in ('Obstacle_1', 'Obstacle_2', 'Obstacle_3')} }; total triangles={tris}, vertices={verts}")
    mat_ok = set(materials) == {"Water_Liquid", "Glass_Tank", "Obstacle_Copper", "Tank_Frame_Graphite", "Plinth_Graphite"}
    water_ext = materials.get("Water_Liquid", {}).get("extensions", {})
    glass_ext = materials.get("Glass_Tank", {}).get("extensions", {})
    vol = water_ext.get("KHR_materials_volume", {})
    check("glb.materials_refractive",
          mat_ok and close(water_ext.get("KHR_materials_transmission", {}).get("transmissionFactor"), 1.0, 1e-4)
          and close(water_ext.get("KHR_materials_ior", {}).get("ior"), 1.333, 1e-3)
          and close(vol.get("attenuationDistance"), 1.5, 1e-4) and close(vol.get("thicknessFactor"), 0.7, 1e-4)
          and materials.get("Glass_Tank", {}).get("alphaMode") == "BLEND"
          and close(materials.get("Glass_Tank", {}).get("pbrMetallicRoughness", {}).get("baseColorFactor", [0, 0, 0, 1])[3], 0.16, 1e-3)
          and close(materials.get("Glass_Tank", {}).get("pbrMetallicRoughness", {}).get("roughnessFactor"), 0.04, 1e-3)
          and "KHR_materials_transmission" not in glass_ext,
          f"materials={sorted(materials)}; water trans={water_ext.get('KHR_materials_transmission', {}).get('transmissionFactor')}, "
          f"IOR={water_ext.get('KHR_materials_ior', {}).get('ior')}, volume={ {k: vol.get(k) for k in ('thicknessFactor', 'attenuationDistance')} }; "
          f"Glass_Tank web alphaMode={materials.get('Glass_Tank', {}).get('alphaMode')}, "
          f"alpha={materials.get('Glass_Tank', {}).get('pbrMetallicRoughness', {}).get('baseColorFactor', [0, 0, 0, 0])[3]}, "
          f"roughness={materials.get('Glass_Tank', {}).get('pbrMetallicRoughness', {}).get('roughnessFactor')} (alpha-blended for Three.js; scene keeps transmission glass)")
    check("glb.extensions", {"KHR_materials_transmission", "KHR_materials_ior", "KHR_materials_volume"} <= set(glb.get("extensionsUsed", [])),
          f"extensionsUsed={glb.get('extensionsUsed', [])}, extensionsRequired={glb.get('extensionsRequired', [])}")
    # Bounds in glTF Y-up space, composing node transforms.
    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]

    def local(n):
        if "matrix" in n:
            m = n["matrix"]
            return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
        t = n.get("translation", [0, 0, 0]); q = n.get("rotation", [0, 0, 0, 1]); s = n.get("scale", [1, 1, 1])
        x, y, z, w = q
        rot = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
               [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
               [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        return [[rot[r][0] * s[0], rot[r][1] * s[1], rot[r][2] * s[2], t[r]] for r in range(3)] + [[0, 0, 0, 1]]

    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i

    def world(i):
        m = local(nodes[i])
        return mul(world(parent[i]), m) if i in parent else m

    lo = [1e9] * 3
    hi = [-1e9] * 3
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        m = world(i)
        for prim in meshes[n["mesh"]].get("primitives", []):
            acc = accessors[prim["attributes"]["POSITION"]]
            a_lo, a_hi = acc["min"], acc["max"]
            for cx in (a_lo[0], a_hi[0]):
                for cy in (a_lo[1], a_hi[1]):
                    for cz in (a_lo[2], a_hi[2]):
                        for r in range(3):
                            v = m[r][0] * cx + m[r][1] * cy + m[r][2] * cz + m[r][3]
                            lo[r] = min(lo[r], v)
                            hi[r] = max(hi[r], v)
    size = [hi[k] - lo[k] for k in range(3)]
    check("glb.bounds", vec_close(lo, (-2.29, -1.30, -1.04), 0.002) and vec_close(size, (4.58, 2.35, 2.08), 0.002),
          f"Y-up bounds min={[round(v, 3) for v in lo]} max={[round(v, 3) for v in hi]} size={[round(v, 3) for v in size]} m")
    if isinstance(export_report, dict):
        ge = export_report.get("glb", {})
        check("export_report.matches_glb",
              export_report.get("snapshot_frame") == 22 and close(export_report.get("snapshot", {}).get("source_triangles", 0),
                                                                 measured[22]["triangles"], 0)
              and ge.get("triangles") == tris and ge.get("vertices") == verts and ge.get("bytes") == os.path.getsize(glb_path)
              and ge.get("node_count") == 22 and ge.get("mesh_count") == 22 and ge.get("material_count") == 5
              and vec_close(ge.get("bounds_yup_m", {}).get("size", []), size, 0.002),
              f"snapshot frame={export_report.get('snapshot_frame')}, source tris={export_report.get('snapshot', {}).get('source_triangles')} "
              f"(measured frame 22: {measured[22]['triangles']}), exported tris={export_report.get('snapshot', {}).get('exported_triangles')}, "
              f"GLB {os.path.getsize(glb_path)} bytes, {export_report.get('glb', {}).get('megabytes')} MB")
        check("export_report.tri_budget", export_report.get("snapshot", {}).get("exported_triangles", 10 ** 9) <= export_report.get("snapshot", {}).get("triangle_budget", 0),
              f"snapshot triangles {export_report.get('snapshot', {}).get('exported_triangles')} <= budget {export_report.get('snapshot', {}).get('triangle_budget')} "
              f"(source {export_report.get('snapshot', {}).get('source_triangles')} triangles)")

# ----------------------------------------------------------------------------- files + README
expected_files = [
    "scene.blend", "model.glb", "thumbnail.webp", "model.json", "README.md", ".gitignore",
    "assets/simulation_report.json", "assets/export_report.json",
    "scripts/build_dambreak.py", "scripts/check_scene.py", "scripts/render_views.py", "scripts/export_glb.py",
    "renders/hero.png", "renders/early.png", "renders/surge.png", "renders/late.png", "renders/top.png", "renders/detail.png",
]
missing = [f for f in expected_files if not os.path.isfile(os.path.join(ROOT, f))]
check("files.house_layout", not missing, f"missing={missing or 'none'}")
readme_path = os.path.join(ROOT, "README.md")
readme_text = open(readme_path, encoding="utf-8").read() if os.path.isfile(readme_path) else ""
readme_ok = ("## Report" in readme_text and "## Verification" in readme_text and "## Rebuild" in readme_text and "## Layout" in readme_text
             and f"{f10['vertices']:,}" in readme_text and f"{f60['vertices']:,}" in readme_text and f"{f120['vertices']:,}" in readme_text
             and f"{f60['x_max']:.4f}" in readme_text)
check("readme.has_report_verification_rebuild_layout", readme_ok,
      "README sections and measured figures (29,206 / 67,296 / 65,970 vertices, 1.9674 m) present" if readme_ok else "README missing sections or measured figures")

print()
print(f"AUDIT SUMMARY: {passed} passed, {len(failures)} failed")
if failures:
    print("CHECK FAILED:", "; ".join(failures))
    sys.exit(1)
print("CHECK PASSED")
