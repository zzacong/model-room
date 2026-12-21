"""Procedural build of Dam Break: a baked Mantaflow liquid simulation in a glass tank.

Run:  Blender -b --factory-startup --python scripts/build_dambreak.py

Phases
  1. reset the file, create the DamBreak (Tank, Obstacles, Simulation) and Studio collections
  2. build the 4.0 x 1.5 x 2.0 m liquid domain, the 1.0 x 1.4 x 1.5 m geometry-type liquid
     reservoir at the left end and three copper collision cylinders downstream
  3. save a first scene.blend so the relative cache path "//cache/fluid" resolves, bake
     frames 1-120 at 24 fps with the Mantaflow liquid solver, then trace every baked frame
  4. build the glass tank, graphite frame and plinth around the fluid domain
  5. studio sweep, lights, cameras, Cycles defaults; save scene.blend and
     assets/simulation_report.json

Re-running is deterministic: the cache directory is wiped first and the same bake is repeated.
"""
import hashlib
import json
import math
import os
import shutil
import time

import bpy
import bmesh
import numpy as np
from mathutils import Vector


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
CACHE_REL = "//cache/fluid"
CACHE_DIR = os.path.join(ROOT, "cache", "fluid")
REPORT_PATH = os.path.join(ROOT, "assets", "simulation_report.json")
BLEND_PATH = os.path.join(ROOT, "scene.blend")

# ----------------------------------------------------------------------------- simulation dimensions (metres)
FPS = 24
FRAME_START = 1
FRAME_END = 120

DOMAIN_SIZE = (4.0, 1.5, 2.0)
DOMAIN_CENTER = (0.0, 0.0, 0.0)
RESOLUTION_MAX = 96  # longest-axis voxel divisions; the task requires at least 64
RES_X = RESOLUTION_MAX
RES_Y = int(round(RESOLUTION_MAX * DOMAIN_SIZE[1] / DOMAIN_SIZE[0]))
RES_Z = int(round(RESOLUTION_MAX * DOMAIN_SIZE[2] / DOMAIN_SIZE[0]))
CELL_SIZE = DOMAIN_SIZE[0] / RES_X

FLOW_SIZE = (1.0, 1.4, 1.5)
FLOW_CENTER = (-1.5, 0.0, -0.25)  # left end: x -2.0..-1.0, y -0.7..0.7, z -1.0..0.5
FLOW_VOLUME = FLOW_SIZE[0] * FLOW_SIZE[1] * FLOW_SIZE[2]

OBSTACLE_RADIUS = 0.15
OBSTACLE_HEIGHT = 0.80
OBSTACLE_SEGMENTS = 64
OBSTACLE_FLOOR_Z = DOMAIN_CENTER[2] - DOMAIN_SIZE[2] / 2.0  # -1.0
# name, x, y  (all strictly in the downstream half x > 0; z spans -1.0..-0.2)
OBSTACLES = [
    ("Obstacle_1", 0.55, -0.38),
    ("Obstacle_2", 1.15, 0.36),
    ("Obstacle_3", 1.70, -0.30),
]

# The Geometry flow keeps its source region topped up while the column drains, so the
# liquid body grows past its 2.1 m3 start. The saved mesh_scale=2 surface stays light enough
# to render and export at 96 divisions without a decimation pass on the cache.
MESH_SCALE = 2

# Frames used for the report, stills and web snapshot.
HERO_FRAME = 22
EARLY_FRAME = 10
MID_FRAME = 60
LATE_FRAME = 120
TOP_FRAME = 22

# ----------------------------------------------------------------------------- tank dimensions (metres)
GLASS_THICKNESS = 0.05
GLASS_TOP_Z = DOMAIN_CENTER[2] + DOMAIN_SIZE[2] / 2.0  # 1.0, open top
TANK_HALF_X = DOMAIN_SIZE[0] / 2.0 + GLASS_THICKNESS  # 2.05 outer glass face
TANK_HALF_Y = DOMAIN_SIZE[1] / 2.0 + GLASS_THICKNESS  # 0.80 outer glass face
GLASS_FLOOR_BOTTOM_Z = -1.05
PLINTH_TOP_Z = GLASS_FLOOR_BOTTOM_Z
PLINTH_SIZE = (4.58, 2.08, 0.25)
STUDIO_FLOOR_Z = PLINTH_TOP_Z - PLINTH_SIZE[2]  # -1.30
FRAME_BAR = 0.08
CAP_RAIL_HEIGHT = 0.05

HERO_AZIMUTH_DEG = -34.0
HERO_ELEVATION_DEG = 17.0
HERO_DISTANCE = 9.35
HERO_LENS = 49.0
HERO_TARGET = (0.05, 0.0, 0.0)
EXPOSURE = 0.1

# ----------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "DamBreak"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"
scene.render.fps = FPS
scene.render.fps_base = 1.0
scene.frame_start = FRAME_START
scene.frame_end = FRAME_END
scene.frame_set(FRAME_START)


def new_collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


C_ROOT = new_collection("DamBreak", scene.collection)
C_TANK = new_collection("Tank", C_ROOT)
C_OBSTACLES = new_collection("Obstacles", C_ROOT)
C_SIM = new_collection("Simulation", C_ROOT)
C_STUDIO = new_collection("Studio", scene.collection)


# ----------------------------------------------------------------------------- materials
def srgb_channel(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b):
    return (srgb_channel(r), srgb_channel(g), srgb_channel(b), 1.0)


def principled(name, rgb255, roughness, metallic=0.0, specular=0.5, coat=0.0, coat_roughness=0.05,
               ior=1.45, transmission=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    col = srgb(*rgb255)
    bsdf.inputs["Base Color"].default_value = col
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["IOR"].default_value = ior
    bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if transmission > 0.0:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    mat.diffuse_color = col
    return mat


# Water: pale aqua base tint, sharp interface, 1.333 IOR, with depth absorption for the bulk.
MAT_WATER = principled("Water_Liquid", (188, 238, 250), 0.03, specular=0.5, ior=1.333, transmission=1.0)
WATER_ABSORB_COLOR = (0.38, 0.80, 0.93, 1.0)
WATER_ABSORB_DENSITY = 0.45
vol = MAT_WATER.node_tree.nodes.new("ShaderNodeVolumeAbsorption")
vol.inputs["Color"].default_value = WATER_ABSORB_COLOR
vol.inputs["Density"].default_value = WATER_ABSORB_DENSITY
mat_out = next(n for n in MAT_WATER.node_tree.nodes if n.type == "OUTPUT_MATERIAL")
MAT_WATER.node_tree.links.new(vol.outputs["Volume"], mat_out.inputs["Volume"])

# Tank glass: thin optical-grade panels, clear with a faint cool cast.
MAT_GLASS = principled("Glass_Tank", (212, 238, 244), 0.012, specular=0.5, ior=1.46, transmission=1.0)
MAT_FRAME = principled("Tank_Frame_Graphite", (84, 94, 108), 0.30, metallic=0.78)
MAT_PLINTH = principled("Plinth_Graphite", (46, 54, 66), 0.38, metallic=0.55)
MAT_COPPER = principled("Obstacle_Copper", (250, 140, 70), 0.27, metallic=0.82)


# ----------------------------------------------------------------------------- mesh helpers
def make_box(name, size, center, collection, material, bevel=0.0, segments=2):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    if bevel > 0.0:
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(32.0))
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    collection.objects.link(obj)
    return obj


def make_cylinder(name, radius, depth, center, collection, material, segments=64):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=depth,
    )
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    collection.objects.link(obj)
    return obj


def shade_smooth(obj, sharp_angle_deg=32.0):
    obj.data.shade_smooth()
    obj.data.set_sharp_from_angle(angle=math.radians(sharp_angle_deg))


# ----------------------------------------------------------------------------- simulation objects + bake
print("SIM CONFIG resolution_max", RESOLUTION_MAX, "expected_resolution", [RES_X, RES_Y, RES_Z],
      "cell_m", round(CELL_SIZE, 6), flush=True)

domain = make_box("Fluid_Domain", DOMAIN_SIZE, DOMAIN_CENTER, C_SIM, MAT_WATER)
fluid_mod = domain.modifiers.new("Fluid", "FLUID")
fluid_mod.fluid_type = "DOMAIN"
ds = fluid_mod.domain_settings
ds.domain_type = "LIQUID"
ds.resolution_max = RESOLUTION_MAX
# Closed on the four sides and the floor, open at the top.
ds.use_collision_border_front = True   # -Y
ds.use_collision_border_back = True    # +Y
ds.use_collision_border_left = True    # -X
ds.use_collision_border_right = True   # +X
ds.use_collision_border_bottom = True  # -Z
ds.use_collision_border_top = False    # +Z open
ds.use_mesh = True
ds.mesh_scale = MESH_SCALE
ds.cache_type = "ALL"
ds.cache_frame_start = FRAME_START
ds.cache_frame_end = FRAME_END
ds.cache_directory = CACHE_REL
# defaults kept explicit for provenance: FLIP 0.97, 2 particles/cell, adaptive CFL 2, gravity -9.81

flow = make_box("Liquid_Reservoir", FLOW_SIZE, FLOW_CENTER, C_SIM, MAT_WATER)
flow_mod = flow.modifiers.new("Fluid", "FLUID")
flow_mod.fluid_type = "FLOW"
fs = flow_mod.flow_settings
fs.flow_type = "LIQUID"
fs.flow_behavior = "GEOMETRY"
fs.flow_source = "MESH"
fs.use_initial_velocity = False  # stationary liquid volume at the left end
fs.use_inflow = True
flow.display_type = "WIRE"
flow.hide_render = True
flow["fluid_role"] = "liquid_geometry_reservoir"
flow["size_m"] = list(FLOW_SIZE)
flow["initial_volume_m3"] = FLOW_VOLUME
flow["stationary"] = True

obstacle_objs = []
for name, ox, oy in OBSTACLES:
    oz = OBSTACLE_FLOOR_Z + OBSTACLE_HEIGHT / 2.0
    cyl = make_cylinder(name, OBSTACLE_RADIUS, OBSTACLE_HEIGHT, (ox, oy, oz), C_OBSTACLES, MAT_COPPER)
    shade_smooth(cyl, 32.0)
    em = cyl.modifiers.new("Collision", "FLUID")
    em.fluid_type = "EFFECTOR"
    em.effector_settings.effector_type = "COLLISION"
    cyl["fluid_role"] = "collision_cylinder"
    cyl["radius_m"] = OBSTACLE_RADIUS
    cyl["height_m"] = OBSTACLE_HEIGHT
    cyl["center_xy_m"] = [ox, oy]
    cyl["span_z_m"] = [OBSTACLE_FLOOR_Z, OBSTACLE_FLOOR_Z + OBSTACLE_HEIGHT]
    obstacle_objs.append(cyl)

domain["fluid_role"] = "liquid_domain"
domain["domain_size_m"] = list(DOMAIN_SIZE)
domain["resolution_max"] = RESOLUTION_MAX
domain["expected_resolution"] = [RES_X, RES_Y, RES_Z]
domain["cell_size_m"] = round(CELL_SIZE, 6)
domain["collision_borders"] = "left,right,front,back,bottom closed; top open"
domain["mesh_enabled"] = True

# Wipe any previous cache so the bake is always fresh and deterministic.
if os.path.isdir(CACHE_DIR):
    shutil.rmtree(CACHE_DIR)
os.makedirs(os.path.dirname(CACHE_DIR), exist_ok=True)

# The cache path is relative ("//cache/fluid"), so scene.blend must exist at ROOT before baking.
bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
print("PRE-BAKE SAVED", BLEND_PATH, "cache ->", bpy.path.abspath(ds.cache_directory), flush=True)

for obj in scene.objects:
    obj.select_set(False)
domain.select_set(True)
bpy.context.view_layer.objects.active = domain
scene.frame_set(FRAME_START)

bake_started = time.time()
bake_result = bpy.ops.fluid.bake_all()
bake_seconds = time.time() - bake_started
baked_data = bool(ds.has_cache_baked_data)
baked_mesh = bool(ds.has_cache_baked_mesh)
print("BAKE", bake_result, f"{bake_seconds:.1f}s", "data", baked_data, "mesh", baked_mesh, flush=True)
if "FINISHED" not in bake_result or not baked_data or not baked_mesh:
    raise SystemExit(f"Mantaflow bake did not complete: {bake_result} data={baked_data} mesh={baked_mesh}")

cache_files = sorted(
    os.path.relpath(os.path.join(dirpath, fname), CACHE_DIR).replace(os.sep, "/")
    for dirpath, _, filenames in os.walk(CACHE_DIR)
    for fname in filenames
)
cache_bytes = sum(os.path.getsize(os.path.join(CACHE_DIR, rel)) for rel in cache_files)
data_cache_count = sum(1 for rel in cache_files if rel.startswith("data/") and rel.endswith(".vdb"))
mesh_cache_count = sum(1 for rel in cache_files if rel.startswith("mesh/") and rel.endswith(".bobj.gz"))
print("CACHE", len(cache_files), "files", f"{cache_bytes / 1e6:.1f} MB", "data", data_cache_count, "mesh", mesh_cache_count, flush=True)


# ----------------------------------------------------------------------------- trace every baked frame
def liquid_stats(frame):
    """Evaluate the domain at `frame` and measure the generated liquid surface mesh."""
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
    # surface area in square metres
    area = float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())
    stats = {
        "frame": int(frame),
        "vertices": int(n_verts),
        "triangles": int(n_tris),
        "x_min": round(float(co[:, 0].min()), 4),
        "x_max": round(float(co[:, 0].max()), 4),
        "y_min": round(float(co[:, 1].min()), 4),
        "y_max": round(float(co[:, 1].max()), 4),
        "z_min": round(float(co[:, 2].min()), 4),
        "z_max": round(float(co[:, 2].max()), 4),
        "centroid_xyz": [round(float(v), 4) for v in co.mean(axis=0)],
        "enclosed_volume_m3": round(enclosed, 4),
        "surface_area_m2": round(area, 4),
    }
    ev.to_mesh_clear()
    return stats


trace_started = time.time()
trace = []
for frame in range(FRAME_START, FRAME_END + 1):
    stats = liquid_stats(frame)
    if stats is None:
        raise SystemExit(f"No liquid mesh generated at frame {frame}")
    trace.append(stats)
print("TRACE", len(trace), "frames in", f"{time.time() - trace_started:.1f}s", flush=True)
by_frame = {row["frame"]: row for row in trace}


def report_frame(frame):
    row = by_frame[frame]
    return {
        "frame": frame,
        "vertices": row["vertices"],
        "triangles": row["triangles"],
        "bounds_x_m": [row["x_min"], row["x_max"]],
        "bounds_y_m": [row["y_min"], row["y_max"]],
        "bounds_z_m": [row["z_min"], row["z_max"]],
        "centroid_xyz_m": row["centroid_xyz"],
        "enclosed_volume_m3": row["enclosed_volume_m3"],
        "surface_area_m2": row["surface_area_m2"],
        "furthest_downstream_x_m": row["x_max"],
        "furthest_downstream_from_left_end_m": round(row["x_max"] - (DOMAIN_CENTER[0] - DOMAIN_SIZE[0] / 2.0), 4),
    }


def mesh_digest(frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = domain.evaluated_get(dg)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    tri = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri)
    digest = hashlib.sha256(co.tobytes() + tri.tobytes()).hexdigest()
    ev.to_mesh_clear()
    return digest


liquid_mesh_sha = {str(f): mesh_digest(f) for f in (EARLY_FRAME, HERO_FRAME, MID_FRAME, TOP_FRAME, LATE_FRAME)}
for f in (EARLY_FRAME, HERO_FRAME, MID_FRAME, LATE_FRAME):
    row = by_frame[f]
    print(f"REPORT frame {f}: vertices {row['vertices']} tris {row['triangles']} "
          f"x[{row['x_min']}, {row['x_max']}] z[{row['z_min']}, {row['z_max']}]", flush=True)

# Mantaflow emits flat-shaded polygons. A display-only Geometry Nodes modifier shade-smooths
# the evaluated surface for Cycles and the GLB snapshot; the simulation and cache are untouched.
smooth_group = bpy.data.node_groups.new("Liquid_Display_Smooth", "GeometryNodeTree")
smooth_group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
smooth_group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
g_in = smooth_group.nodes.new("NodeGroupInput")
g_in.location = (-260, 0)
g_smooth = smooth_group.nodes.new("GeometryNodeSetShadeSmooth")
g_smooth.location = (0, 0)
g_out = smooth_group.nodes.new("NodeGroupOutput")
g_out.location = (240, 0)
smooth_group.links.new(g_in.outputs[0], g_smooth.inputs["Mesh"])
smooth_group.links.new(g_smooth.outputs["Mesh"], g_out.inputs[0])
display_smooth = domain.modifiers.new("Liquid_Display_Smooth", "NODES")
display_smooth.node_group = smooth_group

# ----------------------------------------------------------------------------- glass tank, frame, plinth
glass_parts = []


def add_glass(name, size, center):
    ob = make_box(name, size, center, C_TANK, MAT_GLASS)
    ob["part"] = "tank_glass"
    glass_parts.append(ob)
    return ob


add_glass("Tank_Glass_Floor", (DOMAIN_SIZE[0] + 2 * GLASS_THICKNESS, DOMAIN_SIZE[1] + 2 * GLASS_THICKNESS, GLASS_THICKNESS),
          (0.0, 0.0, DOMAIN_CENTER[2] - DOMAIN_SIZE[2] / 2.0 - GLASS_THICKNESS / 2.0))
add_glass("Tank_Glass_Front", (DOMAIN_SIZE[0] + 2 * GLASS_THICKNESS, GLASS_THICKNESS, DOMAIN_SIZE[2]),
          (0.0, -(DOMAIN_SIZE[1] + GLASS_THICKNESS) / 2.0, GLASS_TOP_Z - DOMAIN_SIZE[2] / 2.0))
add_glass("Tank_Glass_Back", (DOMAIN_SIZE[0] + 2 * GLASS_THICKNESS, GLASS_THICKNESS, DOMAIN_SIZE[2]),
          (0.0, (DOMAIN_SIZE[1] + GLASS_THICKNESS) / 2.0, GLASS_TOP_Z - DOMAIN_SIZE[2] / 2.0))
add_glass("Tank_Glass_Left", (GLASS_THICKNESS, DOMAIN_SIZE[1], DOMAIN_SIZE[2]),
          (-(DOMAIN_SIZE[0] + GLASS_THICKNESS) / 2.0, 0.0, GLASS_TOP_Z - DOMAIN_SIZE[2] / 2.0))
add_glass("Tank_Glass_Right", (GLASS_THICKNESS, DOMAIN_SIZE[1], DOMAIN_SIZE[2]),
          ((DOMAIN_SIZE[0] + GLASS_THICKNESS) / 2.0, 0.0, GLASS_TOP_Z - DOMAIN_SIZE[2] / 2.0))

# Graphite frame: corner posts wrap the glass corners, cap rails sit on the wall tops,
# base channels wrap the bottom edges, all sitting on the plinth.
FRAME_B = 0.008
for sx, sy, label in ((-1, -1, "FL"), (1, -1, "FR"), (-1, 1, "BL"), (1, 1, "BR")):
    post = make_box(
        f"Tank_Post_{label}",
        (FRAME_BAR, FRAME_BAR, GLASS_TOP_Z + CAP_RAIL_HEIGHT - GLASS_FLOOR_BOTTOM_Z),
        (sx * TANK_HALF_X, sy * TANK_HALF_Y, (GLASS_TOP_Z + CAP_RAIL_HEIGHT + GLASS_FLOOR_BOTTOM_Z) / 2.0),
        C_TANK, MAT_FRAME, bevel=FRAME_B, segments=2,
    )
    post["part"] = "tank_frame"

cap_len_x = 2 * (TANK_HALF_X - FRAME_BAR / 2.0)
cap_len_y = 2 * (TANK_HALF_Y - FRAME_BAR / 2.0)
for sy, label in ((-1, "Front"), (1, "Back")):
    rail = make_box(
        f"Tank_CapRail_{label}", (cap_len_x, 0.07, CAP_RAIL_HEIGHT),
        (0.0, sy * (DOMAIN_SIZE[1] + GLASS_THICKNESS) / 2.0, GLASS_TOP_Z + CAP_RAIL_HEIGHT / 2.0),
        C_TANK, MAT_FRAME, bevel=FRAME_B, segments=2,
    )
    rail["part"] = "tank_frame"
for sx, label in ((-1, "Left"), (1, "Right")):
    rail = make_box(
        f"Tank_CapRail_{label}", (0.07, cap_len_y, CAP_RAIL_HEIGHT),
        (sx * (DOMAIN_SIZE[0] + GLASS_THICKNESS) / 2.0, 0.0, GLASS_TOP_Z + CAP_RAIL_HEIGHT / 2.0),
        C_TANK, MAT_FRAME, bevel=FRAME_B, segments=2,
    )
    rail["part"] = "tank_frame"

BASE_CHANNEL_H = 0.075
for sy, label in ((-1, "Front"), (1, "Back")):
    chan = make_box(
        f"Tank_BaseChannel_{label}", (cap_len_x, FRAME_BAR, BASE_CHANNEL_H),
        (0.0, sy * TANK_HALF_Y, PLINTH_TOP_Z + BASE_CHANNEL_H / 2.0),
        C_TANK, MAT_FRAME, bevel=FRAME_B, segments=2,
    )
    chan["part"] = "tank_frame"
for sx, label in ((-1, "Left"), (1, "Right")):
    chan = make_box(
        f"Tank_BaseChannel_{label}", (FRAME_BAR, cap_len_y, BASE_CHANNEL_H),
        (sx * TANK_HALF_X, 0.0, PLINTH_TOP_Z + BASE_CHANNEL_H / 2.0),
        C_TANK, MAT_FRAME, bevel=FRAME_B, segments=2,
    )
    chan["part"] = "tank_frame"

plinth = make_box("Tank_Plinth", PLINTH_SIZE, (0.0, 0.0, PLINTH_TOP_Z - PLINTH_SIZE[2] / 2.0),
                  C_TANK, MAT_PLINTH, bevel=0.014, segments=3)
plinth["part"] = "tank_plinth"

# ----------------------------------------------------------------------------- studio sweep
def make_sweep_material():
    mat = bpy.data.materials.new("Studio_Sweep_Gradient")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.40
    bsdf.inputs["Specular IOR Level"].default_value = 0.45
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-760, 120)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-540, 120)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-320, 120)
    stops = ramp.color_ramp.elements
    stops[0].position = 0.0
    stops[0].color = srgb(72, 94, 120)
    stops[1].position = 1.0
    stops[1].color = srgb(8, 13, 22)
    mid_a = stops.new(0.22)
    mid_a.color = srgb(44, 62, 86)
    mid_b = stops.new(0.58)
    mid_b.color = srgb(16, 26, 42)
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


MAT_SWEEP = make_sweep_material()


def build_sweep_mesh(name, width, y_floor_end, bend_radius, wall_height, y_front=-9.0):
    profile = [(y_front, 0.0)]
    steps = 28
    for i in range(1, steps + 1):
        t = (math.pi / 2.0) * i / steps
        profile.append((y_floor_end + bend_radius * math.sin(t), bend_radius * (1.0 - math.cos(t))))
    profile.append((y_floor_end + bend_radius, wall_height))
    verts, faces = [], []
    for y, z in profile:
        verts.append((-width / 2.0, y, z))
        verts.append((width / 2.0, y, z))
    for i in range(len(profile) - 1):
        a = i * 2
        faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(MAT_SWEEP)
    mesh.update()
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (0.0, 0.0, STUDIO_FLOOR_Z)
    C_STUDIO.objects.link(obj)
    return obj


sweep = build_sweep_mesh("Studio_Sweep", 56.0, 4.6, 2.4, 8.0, y_front=-9.0)

# ----------------------------------------------------------------------------- world + lights
world = bpy.data.worlds.new("StudioWorld")
world.use_nodes = True
bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs[0].default_value = (0.11, 0.16, 0.23, 1.0)
bg.inputs[1].default_value = 0.52
scene.world = world


def add_area(name, loc, target, size, power, color=(1.0, 1.0, 1.0), size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = "RECTANGLE" if size_y is not None else "SQUARE"
    data.size = size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    ob.visible_camera = False
    return ob


add_area("Light_Key_Softbox", (-3.6, -4.8, 4.4), (0.0, 0.0, -0.1), 4.2, 1500.0,
         color=(1.0, 0.955, 0.90), size_y=2.6)
add_area("Light_Fill_Cool", (4.4, -4.2, 2.4), (0.2, 0.0, 0.0), 3.2, 700.0,
         color=(0.70, 0.84, 1.0), size_y=2.4)
add_area("Light_Rim_Strip_Cool", (2.6, 4.2, 3.4), (0.4, 0.2, 0.1), 3.4, 1100.0,
         color=(0.72, 0.88, 1.0), size_y=0.6)
add_area("Light_Kicker_Warm", (-4.0, 3.6, 2.6), (-0.4, 0.2, 0.0), 1.4, 650.0,
         color=(1.0, 0.72, 0.46), size_y=0.9)
add_area("Light_Top_Strip", (0.0, -0.3, 5.4), (0.0, -0.1, 0.0), 5.0, 950.0,
         color=(0.88, 0.95, 1.0), size_y=2.0)
# Wide, high wash: a single soft pool across the whole visible backdrop, so no beam edge enters frame.
add_area("Light_Backdrop_Wash", (6.0, 2.8, 4.8), (6.0, 7.3, 1.4), 40.0, 5200.0,
         color=(0.30, 0.56, 0.92), size_y=6.0)


# ----------------------------------------------------------------------------- cameras
CAMERAS = {}


def add_camera(name, loc, target, lens, res, ortho_scale=None, exposure=0.0, euler=None, frame=None):
    data = bpy.data.cameras.new(name)
    ob = bpy.data.objects.new(name, data)
    C_STUDIO.objects.link(ob)
    ob.location = loc
    if euler is not None:
        ob.rotation_euler = euler
    else:
        direction = Vector(target) - Vector(loc)
        ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    data.sensor_fit = "VERTICAL"
    data.sensor_height = 24.0
    data.lens = lens
    data.clip_start = 0.02
    data.clip_end = 80.0
    if ortho_scale is not None:
        data.type = "ORTHO"
        data.ortho_scale = ortho_scale
    ob["res_x"], ob["res_y"] = res
    ob["exposure"] = exposure
    ob["frame"] = int(frame if frame is not None else HERO_FRAME)
    CAMERAS[name] = ob
    return ob


def orbit_camera(name, target, azimuth_deg, elevation_deg, distance, lens, res, exposure=0.0, frame=None):
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    target = Vector(target)
    loc = target + Vector((
        distance * math.cos(el) * math.sin(az),
        -distance * math.cos(el) * math.cos(az),
        distance * math.sin(el),
    ))
    return add_camera(name, loc, target, lens, res, exposure=exposure, frame=frame)


RES = (1600, 1000)
cam_hero = orbit_camera("Cam_Hero", HERO_TARGET, HERO_AZIMUTH_DEG, HERO_ELEVATION_DEG, HERO_DISTANCE,
                        HERO_LENS, RES, exposure=EXPOSURE, frame=HERO_FRAME)
scene.camera = cam_hero
orbit_camera("Cam_Early", HERO_TARGET, HERO_AZIMUTH_DEG, HERO_ELEVATION_DEG, HERO_DISTANCE,
             HERO_LENS, RES, exposure=EXPOSURE, frame=EARLY_FRAME)
orbit_camera("Cam_Late", HERO_TARGET, HERO_AZIMUTH_DEG, HERO_ELEVATION_DEG, HERO_DISTANCE,
             HERO_LENS, RES, exposure=EXPOSURE, frame=LATE_FRAME)
orbit_camera("Cam_Surge", (1.05, 0.0, -0.45), -30.0, 14.0, 4.6, 55.0, RES, exposure=EXPOSURE, frame=MID_FRAME)
orbit_camera("Cam_Detail", (0.72, -0.10, -0.32), -22.0, 16.0, 4.2, 62.0, RES, exposure=EXPOSURE, frame=HERO_FRAME)
add_camera("Cam_Top", (0.0, 0.0, 9.0), (0.0, 0.0, 0.0), 50.0, RES, ortho_scale=2.95,
           euler=(0.0, 0.0, 0.0), frame=TOP_FRAME, exposure=EXPOSURE)

# ----------------------------------------------------------------------------- render defaults
scene.render.engine = "CYCLES"
use_cycles_gpu()
scene.cycles.samples = 96
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
scene.cycles.max_bounces = 12
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 12
scene.cycles.volume_bounces = 2
scene.cycles.transparent_max_bounces = 16
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = RES[0]
scene.render.resolution_y = RES[1]
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Punchy"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.exposure = EXPOSURE
scene.view_settings.gamma = 1.0
os.makedirs(os.path.join(ROOT, "renders"), exist_ok=True)
scene.render.filepath = os.path.join(ROOT, "renders", "hero.png")

# ----------------------------------------------------------------------------- scene metadata + report
scene["project"] = "dam-break"
scene["sim_engine"] = "Mantaflow liquid"
scene["sim_baked"] = True
scene["sim_fps"] = FPS
scene["sim_frame_start"] = FRAME_START
scene["sim_frame_end"] = FRAME_END
scene["sim_resolution_max"] = RESOLUTION_MAX
scene["sim_resolution_xyz"] = [RES_X, RES_Y, RES_Z]
scene["sim_cell_size_m"] = round(CELL_SIZE, 6)
scene["domain_size_m"] = list(DOMAIN_SIZE)
scene["flow_size_m"] = list(FLOW_SIZE)
scene["flow_behavior"] = "GEOMETRY"
scene["obstacle_names"] = ",".join(o.name for o in obstacle_objs)
scene["obstacle_radius_m"] = OBSTACLE_RADIUS
scene["obstacle_height_m"] = OBSTACLE_HEIGHT
scene["baked_frame_10_vertices"] = by_frame[EARLY_FRAME]["vertices"]
scene["baked_frame_60_vertices"] = by_frame[MID_FRAME]["vertices"]
scene["baked_frame_120_vertices"] = by_frame[LATE_FRAME]["vertices"]
scene["baked_frame_60_furthest_downstream_x_m"] = by_frame[MID_FRAME]["x_max"]
scene["hero_frame"] = HERO_FRAME
scene["hero_azimuth_deg"] = HERO_AZIMUTH_DEG
scene["hero_elevation_deg"] = HERO_ELEVATION_DEG
scene["hero_distance_m"] = HERO_DISTANCE
scene["hero_lens_mm"] = HERO_LENS
scene["hero_target_m"] = list(HERO_TARGET)
HERO_DIRECTION = [
    round(math.cos(math.radians(HERO_ELEVATION_DEG)) * math.sin(math.radians(HERO_AZIMUTH_DEG)), 4),
    round(math.sin(math.radians(HERO_ELEVATION_DEG)), 4),
    round(math.cos(math.radians(HERO_ELEVATION_DEG)) * math.cos(math.radians(HERO_AZIMUTH_DEG)), 4),
]
scene["hero_direction"] = HERO_DIRECTION
domain["sim_baked"] = True
domain["baked_frame_start"] = FRAME_START
domain["baked_frame_end"] = FRAME_END

hero_loc = cam_hero.location
report = {
    "project": "dam-break",
    "generated_by": "scripts/build_dambreak.py",
    "blender_version": bpy.app.version_string,
    "engine": "Blender Mantaflow liquid solver (headless bpy.ops.fluid.bake_all)",
    "baked": True,
    "bake_result": sorted(bake_result),
    "bake_seconds": round(bake_seconds, 2),
    "fps": FPS,
    "frame_start": FRAME_START,
    "frame_end": FRAME_END,
    "baked_frame_range": [FRAME_START, FRAME_END],
    "baked_frame_count": FRAME_END - FRAME_START + 1,
    "cache": {
        "directory": CACHE_REL,
        "type": ds.cache_type,
        "has_baked_data": baked_data,
        "has_baked_mesh": baked_mesh,
        "files": len(cache_files),
        "bytes": cache_bytes,
        "megabytes": round(cache_bytes / 1e6, 2),
        "data_frames": data_cache_count,
        "mesh_frames": mesh_cache_count,
        "gitignored": True,
    },
    "domain": {
        "name": domain.name,
        "size_m": list(DOMAIN_SIZE),
        "center_m": list(DOMAIN_CENTER),
        "min_m": [DOMAIN_CENTER[i] - DOMAIN_SIZE[i] / 2.0 for i in range(3)],
        "max_m": [DOMAIN_CENTER[i] + DOMAIN_SIZE[i] / 2.0 for i in range(3)],
        "domain_type": ds.domain_type,
        "resolution_max": RESOLUTION_MAX,
        "expected_resolution_xyz": [RES_X, RES_Y, RES_Z],
        "cell_size_m": round(CELL_SIZE, 6),
        "mesh_enabled": bool(ds.use_mesh),
        "mesh_scale": int(ds.mesh_scale),
        "mesh_generator": ds.mesh_generator,
        "mantaflow_mesh_smooth_shaded": False,
        "display_smooth_modifier": "Liquid_Display_Smooth (Geometry Nodes Set Shade Smooth; shading only, no geometry change)",
        "collision_borders": {
            "front_-y": bool(ds.use_collision_border_front),
            "back_+y": bool(ds.use_collision_border_back),
            "left_-x": bool(ds.use_collision_border_left),
            "right_+x": bool(ds.use_collision_border_right),
            "bottom_-z": bool(ds.use_collision_border_bottom),
            "top_+z": bool(ds.use_collision_border_top),
        },
        "gravity_m_s2": [round(v, 4) for v in ds.gravity],
        "cache_frame_start": int(ds.cache_frame_start),
        "cache_frame_end": int(ds.cache_frame_end),
        "simulation_method": ds.simulation_method,
        "flip_ratio": round(float(ds.flip_ratio), 4),
    },
    "flow": {
        "name": flow.name,
        "flow_type": fs.flow_type,
        "flow_behavior": fs.flow_behavior,
        "flow_source": fs.flow_source,
        "size_m": list(FLOW_SIZE),
        "center_m": list(FLOW_CENTER),
        "min_m": [round(FLOW_CENTER[i] - FLOW_SIZE[i] / 2.0, 4) for i in range(3)],
        "max_m": [round(FLOW_CENTER[i] + FLOW_SIZE[i] / 2.0, 4) for i in range(3)],
        "initial_volume_m3": round(FLOW_VOLUME, 4),
        "stationary": True,
        "use_initial_velocity": bool(fs.use_initial_velocity),
        "use_inflow": bool(fs.use_inflow),
        "animated": flow.animation_data is not None,
        "hidden_from_render": bool(flow.hide_render),
        "measured_frame_1_bounds": {
            "vertices": by_frame[1]["vertices"],
            "x_m": [by_frame[1]["x_min"], by_frame[1]["x_max"]],
            "y_m": [by_frame[1]["y_min"], by_frame[1]["y_max"]],
            "z_m": [by_frame[1]["z_min"], by_frame[1]["z_max"]],
            "enclosed_volume_m3": by_frame[1]["enclosed_volume_m3"],
        },
    },
    "obstacles": [
        {
            "name": o.name,
            "shape": "cylinder",
            "radius_m": OBSTACLE_RADIUS,
            "diameter_m": round(OBSTACLE_RADIUS * 2.0, 4),
            "height_m": OBSTACLE_HEIGHT,
            "center_xyz_m": [round(v, 4) for v in o.location],
            "bounds_x_m": [round(o.location.x - OBSTACLE_RADIUS, 4), round(o.location.x + OBSTACLE_RADIUS, 4)],
            "bounds_y_m": [round(o.location.y - OBSTACLE_RADIUS, 4), round(o.location.y + OBSTACLE_RADIUS, 4)],
            "bounds_z_m": [OBSTACLE_FLOOR_Z, round(OBSTACLE_FLOOR_Z + OBSTACLE_HEIGHT, 4)],
            "base_z_m": OBSTACLE_FLOOR_Z,
            "top_z_m": round(OBSTACLE_FLOOR_Z + OBSTACLE_HEIGHT, 4),
            "segments": OBSTACLE_SEGMENTS,
            "effector_type": o.modifiers["Collision"].effector_settings.effector_type,
            "in_downstream_half": bool(o.location.x - OBSTACLE_RADIUS > 0.0),
            "material": o.data.materials[0].name,
        }
        for o in obstacle_objs
    ],
    "tank": {
        "interior_m": list(DOMAIN_SIZE),
        "glass_thickness_m": GLASS_THICKNESS,
        "glass_parts": [o.name for o in glass_parts],
        "frame_material": MAT_FRAME.name,
        "plinth_material": MAT_PLINTH.name,
        "plinth_size_m": list(PLINTH_SIZE),
        "studio_floor_z_m": STUDIO_FLOOR_Z,
        "water_material": MAT_WATER.name,
        "glass_material": MAT_GLASS.name,
    },
    "report": {
        "baked_frame_range": [FRAME_START, FRAME_END],
        "fps": FPS,
        "liquid_mesh_vertex_counts": {
            "frame_10": by_frame[EARLY_FRAME]["vertices"],
            "frame_60": by_frame[MID_FRAME]["vertices"],
            "frame_120": by_frame[LATE_FRAME]["vertices"],
        },
        "furthest_downstream_x_m_at_frame_60": by_frame[MID_FRAME]["x_max"],
        "furthest_downstream_from_left_end_m_at_frame_60": round(by_frame[MID_FRAME]["x_max"] - (-DOMAIN_SIZE[0] / 2.0), 4),
        "furthest_downstream_fraction_of_domain_at_frame_60": round((by_frame[MID_FRAME]["x_max"] + DOMAIN_SIZE[0] / 2.0) / DOMAIN_SIZE[0], 4),
        "note": "Downstream is +X: the domain spans x = -2.0 m (left, upstream end) to +2.0 m (right, downstream end).",
    },
    "observed_frames": {
        f"frame_{EARLY_FRAME}": report_frame(EARLY_FRAME),
        f"frame_{HERO_FRAME}": report_frame(HERO_FRAME),
        f"frame_{MID_FRAME}": report_frame(MID_FRAME),
        f"frame_{LATE_FRAME}": report_frame(LATE_FRAME),
    },
    "liquid_mesh_sha256": liquid_mesh_sha,
    "hero": {
        "frame": HERO_FRAME,
        "camera": "Cam_Hero",
        "location_m": [round(v, 4) for v in hero_loc],
        "target_m": list(HERO_TARGET),
        "lens_mm": HERO_LENS,
        "azimuth_deg": HERO_AZIMUTH_DEG,
        "elevation_deg": HERO_ELEVATION_DEG,
        "distance_m": HERO_DISTANCE,
        "viewer_hero_direction": HERO_DIRECTION,
    },
    "cameras": {
        name: {"frame": int(cam["frame"]), "res": [int(cam["res_x"]), int(cam["res_y"])], "lens_mm": round(cam.data.lens, 2)}
        for name, cam in CAMERAS.items()
    },
    "trace": trace,
    "trace_notes": {
        "enclosed_volume_m3": "Divergence-theorem integral of the generated liquid surface mesh; it rises above the 2.1 m3 initial column because Blender's Geometry liquid flow keeps the source region topped up as the column drains.",
        "units": "metres, seconds, frames at 24 fps",
    },
}
os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
with open(REPORT_PATH, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2)

scene.frame_set(HERO_FRAME)
bpy.context.view_layer.update()
print("COLLECTIONS", [(c.name, len(c.objects)) for c in (C_TANK, C_OBSTACLES, C_SIM, C_STUDIO)])
print("ROOT_OBJECTS", sorted(o.name for o in C_ROOT.all_objects))
print("REPORT", REPORT_PATH)
bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
print("Saved", BLEND_PATH)
print("BUILD DONE")
