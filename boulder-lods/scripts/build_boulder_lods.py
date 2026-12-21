"""Build the Boulder LOD scene from factory startup and save scene.blend.

Run: Blender -b --factory-startup --python scripts/build_boulder_lods.py

Everything is procedural and deterministic:
  * Boulder_LOD0 - 210x210-per-face cube-sphere (529,200 triangles) pushed through
    multi-scale displacement: macro lumps, 27 planar fracture cuts, domain-warped
    Voronoi crack/block networks, pits, grain, then normalised to 2.0 x 1.5 x 1.2 m.
  * Boulder_LOD1..3 - COLLAPSE decimations of LOD0 to 20,000 / 5,000 / 1,000
    triangles, each post-fitted per axis to LOD0's exact AABB (identical origin).
  * LOD2 carries a seam-based six-island UVMap and the empty 2048 x 2048 Non-Color
    image datablock `Boulder_LOD2_Normal`, wired through the bake material
    `Boulder_Granite_Baked`; scripts/bake_normals.py fills it from LOD0.
  * Studio: slate cyclorama, debris pebbles, six area lights, three cameras.

Writes scene.blend and assets/report.json. Nothing is baked or rendered here.
"""
import json
import math
import os
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boulder_common as C  # noqa: E402
import boulder_noise as N  # noqa: E402
import boulder_shape as S  # noqa: E402
import boulder_stage as ST  # noqa: E402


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


T0 = time.time()
FLOOR_Z = -C.TARGET_SIZE[2] / 2.0  # boulder bottom sits on the studio floor

# ============================================================================ scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "BoulderLODs"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"

coll_boulder = ST.ensure_collection(C.COLL_BOULDER)
coll_studio = ST.ensure_collection(C.COLL_STUDIO)

# ============================================================================ 1. high-poly boulder
print("building high-poly boulder ...", flush=True)
verts, tris, shape_info = S.build_highpoly(verbose=True)
mesh0 = ST.mesh_from_arrays(C.LOD_NAMES[0] + "_Mesh", verts.astype(np.float64), tris, smooth=True)
lod0 = bpy.data.objects.new(C.LOD_NAMES[0], mesh0)
coll_boulder.objects.link(lod0)
lod0.location = (0.0, 0.0, 0.0)
lod0.rotation_euler = (0.0, 0.0, 0.0)
lod0.scale = (1.0, 1.0, 1.0)
lod0["role"] = "high-poly reference, 529,200 triangles, multi-scale displaced cube-sphere"
lod0_min, lod0_max = ST.vertex_bounds(mesh0)
assert np.allclose(lod0_min, -np.asarray(C.TARGET_SIZE) / 2.0, atol=1e-6), lod0_min
assert np.allclose(lod0_max, np.asarray(C.TARGET_SIZE) / 2.0, atol=1e-6), lod0_max
topo0 = ST.bmesh_topology(mesh0)
print("LOD0", len(mesh0.vertices), "verts", topo0["triangles"], "tris, nonmanifold", topo0["non_manifold_edges"],
      "components", topo0["components"], f"({time.time() - T0:.1f}s)", flush=True)

# ============================================================================ 2. decimated LOD ladder
lod_objects = [lod0]
lod_report = []
lod_ratios = {1: C.LOD_TARGETS[1] / len(mesh0.polygons), 2: C.LOD_TARGETS[2] / len(mesh0.polygons), 3: C.LOD_TARGETS[3] / len(mesh0.polygons)}
for index in (1, 2, 3):
    name = C.LOD_NAMES[index]
    target = C.LOD_TARGETS[index]
    mesh = mesh0.copy()
    mesh.name = name + "_Mesh"
    obj = bpy.data.objects.new(name, mesh)
    coll_boulder.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    # COLLAPSE decimation; nudge the ratio if rounding drifts away from the target.
    ratio = lod_ratios[index]
    count = ST.apply_collapse_decimate(scene, obj, ratio)
    if abs(count - target) > max(2, int(0.002 * target)):
        ratio = ratio * target / max(count, 1)
        mesh = mesh0.copy()
        mesh.name = name + "_Mesh"
        obj.data = mesh
        count = ST.apply_collapse_decimate(scene, obj, ratio)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    mesh.update()
    fit = ST.fit_mesh_to_bounds(mesh, lod0_min, lod0_max)
    topo = ST.bmesh_topology(mesh)
    ok_validate = not mesh.copy().validate(verbose=False)
    obj["role"] = f"{name} decimation target {target} triangles"
    obj["decimate_ratio"] = float(ratio)
    obj["post_fit_scale"] = fit["scale"]
    print(f"{name}: {count} tris (target {target}), post-fit scale {np.round(fit['scale'], 5).tolist()}, "
          f"nonmanifold {topo['non_manifold_edges']}, components {topo['components']}", flush=True)
    assert abs(count - target) <= C.LOD_TOLERANCE * target, (name, count, target)
    assert topo["non_manifold_edges"] == 0 and topo["components"] == 1 and topo["boundary_edges"] == 0
    assert ok_validate
    for axis, s in zip("xyz", fit["scale"]):
        assert abs(s - 1.0) <= C.BBOX_FIT_TOLERANCE, (name, axis, s)
    lod_objects.append(obj)
    lod_report.append({"index": index, "name": name, "target_triangles": target, "triangles": count,
                       "decimate_ratio": float(ratio), "post_fit": fit, "topology": topo, "validate_clean": ok_validate})

lod2 = lod_objects[C.LOD2_INDEX]

# ============================================================================ 3. LOD2 UVs (seam-based, six cube-face islands)
uv_info = ST.unwrap_cube_islands(scene, lod2, C.LOD2_UV_ISLAND_MARGIN)
print("LOD2 UV layer:", uv_info["uv_layer"], "seam edges", uv_info["seam_edges_marked"], "patches", uv_info["patch_face_counts"], flush=True)

# ============================================================================ 4. materials
def rgb(r, g, b, a=1.0):
    return ST.srgb(r, g, b, a)


def _node(nt, kind, name, loc):
    n = nt.nodes.new(kind)
    n.name = name
    n.label = name
    n.location = loc
    return n


def _ramp(nt, name, loc, stops, interpolation="LINEAR"):
    n = _node(nt, "ShaderNodeValToRGB", name, loc)
    cr = n.color_ramp
    cr.interpolation = interpolation
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = stops[0][1]
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        e = cr.elements.new(pos)
        e.color = col
    # re-assign colours after sorting so every stop matches its final position
    for e, (pos, col) in zip(cr.elements, sorted(stops, key=lambda s: s[0])):
        e.position = pos
        e.color = col
    return n


def _mix(nt, name, loc, blend="MIX", factor=1.0):
    n = _node(nt, "ShaderNodeMix", name, loc)
    n.data_type = "RGBA"
    n.blend_type = blend
    n.clamp_result = False
    n.clamp_factor = True
    n.inputs[0].default_value = factor
    return n


def _mix_set(nt, n, a_socket=None, b_socket=None, factor_socket=None, a_value=None, b_value=None):
    if a_socket is not None:
        nt.links.new(a_socket, n.inputs[6])
    elif a_value is not None:
        n.inputs[6].default_value = a_value
    if b_socket is not None:
        nt.links.new(b_socket, n.inputs[7])
    elif b_value is not None:
        n.inputs[7].default_value = b_value
    if factor_socket is not None:
        nt.links.new(factor_socket, n.inputs[0])


def make_granite_material(name, normal_image=None):
    """Procedural grey-brown granite: mottled tone, feldspar/mica flecks, cavity dirt and edge wear."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", "Material_Output", (1560, 120))
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (1180, 160))
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    texco = _node(nt, "ShaderNodeTexCoord", "Texture_Coordinate_Object", (-1720, 180))

    # --- base tone
    n_base = _node(nt, "ShaderNodeTexNoise", "Noise_BaseTone", (-1400, 520))
    n_base.noise_dimensions = "3D"
    n_base.inputs["Scale"].default_value = 2.35
    n_base.inputs["Detail"].default_value = 6.0
    n_base.inputs["Roughness"].default_value = 0.56
    n_base.inputs["Distortion"].default_value = 0.38
    nt.links.new(texco.outputs["Object"], n_base.inputs["Vector"])
    r_base = _ramp(nt, "Ramp_BaseTone", (-1120, 520), [
        (0.30, rgb(40, 38, 37)), (0.50, rgb(96, 91, 85)), (0.72, rgb(152, 145, 135)),
    ])
    nt.links.new(n_base.outputs["Fac"], r_base.inputs["Fac"])

    # --- warm iron staining patches (mix)
    n_stain = _node(nt, "ShaderNodeTexNoise", "Noise_IronStain", (-1400, 840))
    n_stain.noise_dimensions = "3D"
    n_stain.inputs["Scale"].default_value = 1.55
    n_stain.inputs["Detail"].default_value = 4.0
    n_stain.inputs["Roughness"].default_value = 0.55
    n_stain.inputs["Distortion"].default_value = 0.9
    nt.links.new(texco.outputs["Object"], n_stain.inputs["Vector"])
    r_stain = _ramp(nt, "Ramp_IronStain", (-1120, 840), [(0.50, (0, 0, 0, 1)), (0.72, (1, 1, 1, 1))])
    nt.links.new(n_stain.outputs["Fac"], r_stain.inputs["Fac"])
    math_stain = _node(nt, "ShaderNodeMath", "Stain_Amount", (-820, 840))
    math_stain.operation = "MULTIPLY"
    math_stain.inputs[1].default_value = 0.42
    nt.links.new(r_stain.outputs["Color"], math_stain.inputs[0])
    mix_stain = _mix(nt, "Mix_IronStain", (-820, 620), blend="MIX", factor=0.0)
    _mix_set(nt, mix_stain, a_socket=r_base.outputs["Color"], b_value=rgb(116, 92, 70), factor_socket=math_stain.outputs[0])

    # --- mineral mottling (multiplied)
    n_mottle = _node(nt, "ShaderNodeTexNoise", "Noise_MineralMottle", (-1400, 200))
    n_mottle.noise_dimensions = "3D"
    n_mottle.inputs["Scale"].default_value = 9.5
    n_mottle.inputs["Detail"].default_value = 6.0
    n_mottle.inputs["Roughness"].default_value = 0.64
    n_mottle.inputs["Distortion"].default_value = 1.1
    nt.links.new(texco.outputs["Object"], n_mottle.inputs["Vector"])
    r_mottle = _ramp(nt, "Ramp_Mottle", (-1120, 200), [
        (0.28, (0.60, 0.57, 0.54, 1.0)), (0.72, (1.0, 1.0, 1.0, 1.0)),
    ])
    nt.links.new(n_mottle.outputs["Fac"], r_mottle.inputs["Fac"])
    mix_mottle = _mix(nt, "Mix_Mottle", (-820, 400), blend="MULTIPLY", factor=0.70)
    _mix_set(nt, mix_mottle, a_socket=mix_stain.outputs[2], b_socket=r_mottle.outputs["Color"])

    # --- feldspar flecks (pale)
    v_feld = _node(nt, "ShaderNodeTexVoronoi", "Voronoi_Feldspar", (-1400, -120))
    v_feld.voronoi_dimensions = "3D"
    v_feld.feature = "F1"
    v_feld.inputs["Scale"].default_value = 84.0
    v_feld.inputs["Randomness"].default_value = 1.0
    nt.links.new(texco.outputs["Object"], v_feld.inputs["Vector"])
    r_feld = _ramp(nt, "Ramp_Feldspar", (-1120, -120), [(0.055, (1, 1, 1, 1)), (0.125, (0, 0, 0, 1))])
    nt.links.new(v_feld.outputs["Distance"], r_feld.inputs["Fac"])
    n_clump = _node(nt, "ShaderNodeTexNoise", "Noise_GrainCluster", (-1400, -280))
    n_clump.noise_dimensions = "3D"
    n_clump.inputs["Scale"].default_value = 24.0
    n_clump.inputs["Detail"].default_value = 2.0
    nt.links.new(texco.outputs["Object"], n_clump.inputs["Vector"])
    r_clump = _ramp(nt, "Ramp_GrainCluster", (-1120, -280), [(0.38, (0, 0, 0, 1)), (0.62, (1, 1, 1, 1))])
    nt.links.new(n_clump.outputs["Fac"], r_clump.inputs["Fac"])
    feld_fac = _node(nt, "ShaderNodeMath", "Feldspar_Amount", (-820, -120))
    feld_fac.operation = "MULTIPLY"
    feld_fac.inputs[1].default_value = 0.34
    nt.links.new(r_feld.outputs["Color"], feld_fac.inputs[0])
    feld_fac2 = _node(nt, "ShaderNodeMath", "Feldspar_Mask", (-650, -120))
    feld_fac2.operation = "MULTIPLY"
    nt.links.new(feld_fac.outputs[0], feld_fac2.inputs[0])
    nt.links.new(r_clump.outputs["Color"], feld_fac2.inputs[1])
    mix_feld = _mix(nt, "Mix_Feldspar", (-560, 480), blend="MIX", factor=0.62)
    _mix_set(nt, mix_feld, a_socket=mix_mottle.outputs[2], b_value=rgb(206, 196, 178), factor_socket=feld_fac2.outputs[0])

    # --- mica flecks (dark)
    v_mica = _node(nt, "ShaderNodeTexVoronoi", "Voronoi_Mica", (-1400, -440))
    v_mica.voronoi_dimensions = "3D"
    v_mica.feature = "F1"
    v_mica.inputs["Scale"].default_value = 118.0
    v_mica.inputs["Randomness"].default_value = 1.0
    nt.links.new(texco.outputs["Object"], v_mica.inputs["Vector"])
    r_mica = _ramp(nt, "Ramp_Mica", (-1120, -440), [(0.050, (1, 1, 1, 1)), (0.115, (0, 0, 0, 1))])
    nt.links.new(v_mica.outputs["Distance"], r_mica.inputs["Fac"])
    mica_fac = _node(nt, "ShaderNodeMath", "Mica_Amount", (-820, -440))
    mica_fac.operation = "MULTIPLY"
    mica_fac.inputs[1].default_value = 0.44
    nt.links.new(r_mica.outputs["Color"], mica_fac.inputs[0])
    mix_mica = _mix(nt, "Mix_Mica", (-330, 480), blend="MIX", factor=0.70)
    _mix_set(nt, mix_mica, a_socket=mix_feld.outputs[2], b_value=rgb(26, 25, 24), factor_socket=mica_fac.outputs[0])

    # --- cavity dirt (pointiness darkens recesses)
    geo = _node(nt, "ShaderNodeNewGeometry", "Geometry_Pointiness", (-1400, -760))
    r_cav = _ramp(nt, "Ramp_Cavity", (-1120, -760), [
        (0.405, (0.34, 0.31, 0.29, 1.0)), (0.50, (1.0, 1.0, 1.0, 1.0)),
    ])
    nt.links.new(geo.outputs["Pointiness"], r_cav.inputs["Fac"])
    mix_cav = _mix(nt, "Mix_Cavity", (-100, 480), blend="MULTIPLY", factor=1.0)
    _mix_set(nt, mix_cav, a_socket=mix_mica.outputs[2], b_socket=r_cav.outputs["Color"])

    # --- ambient-occlusion dirt
    ao = _node(nt, "ShaderNodeAmbientOcclusion", "AmbientOcclusion", (-1400, -1080))
    ao.samples = 8
    ao.only_local = False
    ao.inputs["Distance"].default_value = 0.28
    r_ao = _ramp(nt, "Ramp_AO", (-1120, -1080), [(0.38, (0.40, 0.39, 0.38, 1.0)), (0.92, (1.0, 1.0, 1.0, 1.0))])
    nt.links.new(ao.outputs["AO"], r_ao.inputs["Fac"])
    mix_ao = _mix(nt, "Mix_AO", (130, 480), blend="MULTIPLY", factor=1.0)
    _mix_set(nt, mix_ao, a_socket=mix_cav.outputs[2], b_socket=r_ao.outputs["Color"])

    # --- edge wear (raised ridges go paler)
    r_edge = _ramp(nt, "Ramp_Edge", (-1120, -400), [(0.52, (0, 0, 0, 1)), (0.66, (1, 1, 1, 1))])
    nt.links.new(geo.outputs["Pointiness"], r_edge.inputs["Fac"])
    math_edge = _node(nt, "ShaderNodeMath", "Edge_Amount", (-820, -400))
    math_edge.operation = "MULTIPLY"
    math_edge.inputs[1].default_value = 0.55
    nt.links.new(r_edge.outputs["Color"], math_edge.inputs[0])
    mix_edge = _mix(nt, "Mix_EdgeWear", (360, 480), blend="MIX", factor=0.0)
    _mix_set(nt, mix_edge, a_socket=mix_ao.outputs[2], b_value=rgb(190, 178, 160), factor_socket=math_edge.outputs[0])
    nt.links.new(mix_edge.outputs[2], bsdf.inputs["Base Color"])

    # --- roughness
    map_rough = _node(nt, "ShaderNodeMapRange", "Map_Roughness", (130, 120))
    map_rough.inputs["From Min"].default_value = 0.28
    map_rough.inputs["From Max"].default_value = 0.72
    map_rough.inputs["To Min"].default_value = 0.90
    map_rough.inputs["To Max"].default_value = 0.72
    nt.links.new(n_mottle.outputs["Fac"], map_rough.inputs["Value"])
    nt.links.new(map_rough.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.48
    bsdf.inputs["Specular IOR Level"].default_value = 0.42

    # --- micro bump + optional baked tangent-space normal map
    n_fine = _node(nt, "ShaderNodeTexNoise", "Noise_MicroGrain", (-1400, -1400))
    n_fine.noise_dimensions = "3D"
    n_fine.inputs["Scale"].default_value = 165.0
    n_fine.inputs["Detail"].default_value = 2.0
    n_fine.inputs["Roughness"].default_value = 0.55
    nt.links.new(texco.outputs["Object"], n_fine.inputs["Vector"])
    bump = _node(nt, "ShaderNodeBump", "Bump_MicroGrain", (820, -220))
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.0035
    nt.links.new(n_fine.outputs["Fac"], bump.inputs["Height"])
    if normal_image is not None:
        img_node = _node(nt, "ShaderNodeTexImage", "Image_Baked_LOD2", (-200, -520))
        img_node.image = normal_image
        img_node.interpolation = "Cubic"
        img_node.extension = "REPEAT"
        img_node.label = C.NORMAL_MAP_NAME
        nmap = _node(nt, "ShaderNodeNormalMap", "Normal_Map_Baked", (560, -360))
        nmap.space = "TANGENT"
        nmap.uv_map = C.LOD_UV_NAME
        nmap.inputs["Strength"].default_value = 1.0
        nt.links.new(img_node.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bump.inputs["Normal"])
        nt.nodes.active = img_node
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mat.use_backface_culling = True
    return mat


# Normal-map image datablock (empty neutral until scripts/bake_normals.py fills it).
normal_image = bpy.data.images.new(C.NORMAL_MAP_NAME, C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE, alpha=False, float_buffer=False, is_data=True)
normal_image.colorspace_settings.name = "Non-Color"
normal_image.generated_color = (0.5, 0.5, 1.0, 1.0)
neutral = np.empty(C.NORMAL_MAP_SIZE * C.NORMAL_MAP_SIZE * 4, dtype=np.float32)
neutral[0::4], neutral[1::4], neutral[2::4], neutral[3::4] = 0.5, 0.5, 1.0, 1.0
normal_image.pixels.foreach_set(neutral)
normal_image.update()

mat_granite = make_granite_material(C.MAT_GRANITE)
mat_granite_baked = make_granite_material(C.MAT_GRANITE_BAKED, normal_image=normal_image)
for index, obj in enumerate(lod_objects):
    obj.data.materials.clear()
    obj.data.materials.append(mat_granite_baked if index == C.LOD2_INDEX else mat_granite)


def make_studio_material(name, c_dark, c_light, noise_scale, rough_lo, rough_hi, bump_strength=0.0, distortion=0.4):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = _node(nt, "ShaderNodeOutputMaterial", "Material_Output", (620, 80))
    bsdf = _node(nt, "ShaderNodeBsdfPrincipled", "Principled_BSDF", (260, 80))
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    texco = _node(nt, "ShaderNodeTexCoord", "Texture_Coordinate_Object", (-760, 80))
    noise = _node(nt, "ShaderNodeTexNoise", "Noise_Tone", (-480, 220))
    noise.noise_dimensions = "3D"
    noise.inputs["Scale"].default_value = noise_scale
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.55
    noise.inputs["Distortion"].default_value = distortion
    nt.links.new(texco.outputs["Object"], noise.inputs["Vector"])
    ramp = _ramp(nt, "Ramp_Tone", (-200, 220), [(0.32, c_dark), (0.70, c_light)])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    mr = _node(nt, "ShaderNodeMapRange", "Map_Roughness", (-200, -80))
    mr.inputs["From Min"].default_value = 0.3
    mr.inputs["From Max"].default_value = 0.7
    mr.inputs["To Min"].default_value = rough_hi
    mr.inputs["To Max"].default_value = rough_lo
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.5
    if bump_strength > 0.0:
        fine = _node(nt, "ShaderNodeTexNoise", "Noise_Grain", (-480, -320))
        fine.inputs["Scale"].default_value = 55.0
        fine.inputs["Detail"].default_value = 2.0
        nt.links.new(texco.outputs["Object"], fine.inputs["Vector"])
        bump = _node(nt, "ShaderNodeBump", "Bump_Grain", (-200, -320))
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.004
        nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


mat_slate = make_studio_material(C.MAT_BACKDROP, rgb(17, 20, 27), rgb(38, 43, 54), 0.32, 0.46, 0.62, bump_strength=0.06, distortion=0.2)

# ============================================================================ 5. studio set
# --- slate cyclorama sweep
profile = [(float(y), FLOOR_Z) for y in np.linspace(-15.0, 2.6, 15)]
cove_r = 2.9
for ang in np.linspace(-math.pi / 2.0, 0.0, 26)[1:]:
    profile.append((2.6 + cove_r * math.sin(ang), FLOOR_Z + cove_r * (1.0 - math.cos(ang))))
for z in np.linspace(FLOOR_Z + cove_r, 22.0, 7)[1:]:
    profile.append((2.6 + cove_r, float(z)))
xs = np.linspace(-24.0, 24.0, 5)
sweep_verts = [(float(x), y, z) for x in xs for (y, z) in profile]
sweep_tris = []
npf = len(profile)
for ix in range(len(xs) - 1):
    for ip in range(npf - 1):
        a = ix * npf + ip
        b = (ix + 1) * npf + ip
        c = (ix + 1) * npf + ip + 1
        d = ix * npf + ip + 1
        sweep_tris.append((a, b, c))
        sweep_tris.append((a, c, d))
sweep_mesh = ST.mesh_from_arrays("Studio_Cyclorama", sweep_verts, sweep_tris, smooth=True)
sweep = bpy.data.objects.new("Studio_Cyclorama", sweep_mesh)
sweep.data.materials.append(mat_slate)
sweep["floor_z"] = FLOOR_Z
coll_studio.objects.link(sweep)


def make_pebble(name, size_xyz, seed, n=14, location=(0, 0, 0), rot_z=0.0):
    cube, pc_tris = S.cube_sphere_topology(n)
    p0, n0, _ = S.superellipsoid(cube, (1.0, 0.80, 0.62), 2.55)
    off = np.array([0.31, -0.57, 0.83]) * seed
    disp = 0.36 * N.fbm(p0 * 1.55 + off, seed, 3) + 0.11 * N.ridged(p0 * 4.2 - off, seed + 31, 2) + 0.035 * N.fbm(p0 * 13.0 + off, seed + 67, 2)
    pts = p0 + n0 * disp[:, None]
    mn, mx = pts.min(axis=0), pts.max(axis=0)
    pts = (pts - 0.5 * (mn + mx)) / (mx - mn) * np.asarray(size_xyz, dtype=np.float64)
    mesh = ST.mesh_from_arrays(name + "_Mesh", pts, pc_tris, smooth=True)
    mesh.materials.append(mat_granite)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, rot_z)
    coll_studio.objects.link(obj)
    return obj


pebble_specs = [
    (-1.06, -0.72, (0.21, 0.16, 0.105), 0.35, 3),
    (-0.74, -0.90, (0.105, 0.088, 0.062), 1.20, 5),
    (0.56, -0.86, (0.165, 0.135, 0.088), -0.55, 8),
    (0.92, -0.68, (0.085, 0.070, 0.052), 0.10, 13),
    (1.30, -0.30, (0.130, 0.110, 0.074), 2.00, 21),
    (-1.31, -0.26, (0.115, 0.095, 0.066), -1.40, 34),
    (-0.26, -0.98, (0.058, 0.050, 0.036), 0.80, 55),
    (0.26, -1.04, (0.042, 0.036, 0.028), -2.20, 89),
    (1.02, -0.98, (0.050, 0.042, 0.032), 1.70, 144),
]
pebble_objs = []
for i, (px, py, size, rz, sd) in enumerate(pebble_specs):
    pebble_objs.append(make_pebble(f"Studio_Pebble_{i + 1:02d}", size, 9100 + sd, location=(px, py, FLOOR_Z + size[2] / 2.0 - 0.004), rot_z=rz))

# --- world
world = bpy.data.worlds.new("Studio_World")
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.012, 0.017, 0.030, 1.0)
bg.inputs["Strength"].default_value = 0.42
scene.world = world


# --- lights
def add_area_light(name, location, target, energy, size, color, size_y=None):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = float(energy)
    data.color = color
    if size_y is None:
        data.shape = "SQUARE"
        data.size = float(size)
    else:
        data.shape = "RECTANGLE"
        data.size = float(size)
        data.size_y = float(size_y)
    obj = bpy.data.objects.new(name, data)
    coll_studio.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    return obj


lights = [
    add_area_light("Light_Key_Warm", (-3.8, -3.3, 4.3), (0.05, -0.10, -0.05), 1250.0, 2.1, (1.0, 0.88, 0.75), size_y=1.6),
    add_area_light("Light_Fill_Cool", (4.2, -3.6, 1.3), (0.15, 0.0, -0.05), 240.0, 3.2, (0.58, 0.75, 1.0), size_y=2.4),
    add_area_light("Light_Rim_Warm", (2.7, 3.0, 2.6), (0.30, 0.22, 0.14), 1450.0, 1.4, (1.0, 0.74, 0.52), size_y=1.0),
    add_area_light("Light_Rim_Cool", (-3.0, 2.4, 2.2), (-0.35, 0.12, 0.14), 1050.0, 1.3, (0.54, 0.74, 1.0), size_y=1.1),
    add_area_light("Light_Top_Strip", (0.1, -0.2, 4.2), (0.0, 0.05, 0.1), 230.0, 3.2, (1.0, 0.94, 0.86), size_y=0.5),
    add_area_light("Light_Backdrop_Wash", (0.0, 1.3, 1.0), (0.0, 5.5, 2.6), 330.0, 4.6, (0.36, 0.52, 0.96), size_y=1.8),
]
for _light in lights:
    _light.visible_camera = False

# ============================================================================ 6. cameras
def make_camera(name, lens, res, exposure, location, target):
    data = bpy.data.cameras.new(name)
    data.lens = float(lens)
    data.sensor_width = 36.0
    data.sensor_fit = "AUTO"
    data.clip_start = 0.05
    data.clip_end = 200.0
    obj = bpy.data.objects.new(name, data)
    coll_studio.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    obj["res_x"] = int(res[0])
    obj["res_y"] = int(res[1])
    obj["exposure"] = float(exposure)
    return obj


def camera_direction(az_deg, el_deg):
    a, e = math.radians(az_deg), math.radians(el_deg)
    return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


def aim_camera(cam, target):
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()


def fit_camera(cam, target, az_deg, el_deg, points, res, fill_x=0.9, fill_y=0.9, distance=5.0, iterations=40):
    """Place cam along (az, el) from target and scale its distance until points fit the fill box."""
    scene.render.resolution_x, scene.render.resolution_y = int(res[0]), int(res[1])
    scene.render.resolution_percentage = 100
    target = Vector(target)
    direction = camera_direction(az_deg, el_deg)
    for _ in range(iterations):
        cam.location = target + direction * distance
        aim_camera(cam, target)
        bpy.context.view_layer.update()
        half = 0.0
        for p in points:
            ndc = world_to_camera_view(scene, cam, Vector(p))
            half = max(half, abs(ndc.x - 0.5) / fill_x, abs(ndc.y - 0.5) / fill_y)
        if abs(half - 0.5) < 1e-4:
            break
        distance *= max(half / 0.5, 0.6)
    cam.location = target + direction * distance
    aim_camera(cam, target)
    bpy.context.view_layer.update()
    return distance


bbox_corners = [(x, y, z) for x in (lod0_min[0], lod0_max[0]) for y in (lod0_min[1], lod0_max[1]) for z in (lod0_min[2], lod0_max[2])]

# Hero: portrait studio shot of the high-poly boulder.
HERO_TARGET = Vector((0.0, 0.0, 0.135))
cam_hero = make_camera(C.CAM_HERO, 72.0, C.HERO_RES, 0.0, (0, -5, 0), HERO_TARGET)
hero_dist = fit_camera(cam_hero, HERO_TARGET, -27.0, 10.0, bbox_corners, C.HERO_RES, fill_x=1.02, fill_y=0.93)

# Close-up: macro on the front-left face of the high-poly boulder.
CLOSE_TARGET = Vector((0.20, -0.60, 0.065))
close_dir = camera_direction(-20.0, 23.0)
cam_close = make_camera(C.CAM_CLOSE, 85.0, C.STILL_RES, 0.10, CLOSE_TARGET + close_dir * 1.78, CLOSE_TARGET)
cam_close.data.dof.use_dof = True
cam_close.data.dof.focus_distance = 1.78
cam_close.data.dof.aperture_fstop = 11.0

# Lineup: the camera for the plinth row staged in memory by render_views.py (same row as model.glb).
web_layout = ST.display_layout()
row_points = [(x, y, z) for x in (-web_layout["total_width"] / 2.0, web_layout["total_width"] / 2.0)
              for y in (-web_layout["total_depth"] / 2.0, web_layout["total_depth"] / 2.0)
              for z in (FLOOR_Z, FLOOR_Z + web_layout["total_height"])]
LINEUP_TARGET = Vector((0.0, 0.0, FLOOR_Z + 0.52))
LINEUP_TARGET = Vector((0.0, 0.0, FLOOR_Z + 0.50))
cam_lineup = make_camera(C.CAM_LINEUP, 80.0, C.STILL_RES, 0.0, (0, -14, 0), LINEUP_TARGET)
lineup_dist = fit_camera(cam_lineup, LINEUP_TARGET, -11.0, 12.5, row_points, C.STILL_RES, fill_x=0.975, fill_y=0.9)

# ============================================================================ 7. render defaults + saved visibility
scene.render.engine = "CYCLES"
gpu = use_cycles_gpu()
cy = scene.cycles
cy.samples = 128
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.012
cy.use_denoising = True
try:
    cy.denoiser = "OPENIMAGEDENOISE"
except Exception as exc:  # pragma: no cover
    print("denoiser:", exc)
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 3
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.view_settings.view_transform = "AgX"
try:
    scene.view_settings.look = "AgX - Medium High Contrast"
except TypeError as exc:  # pragma: no cover
    print("view look fallback:", exc)
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.film_transparent = False
scene.render.use_persistent_data = True
scene.camera = cam_hero
scene.render.resolution_x, scene.render.resolution_y = C.HERO_RES
scene.render.resolution_percentage = 100

# Saved scene renders the hero (LOD0) by default; LOD1-3 stay in the Boulder collection as wire.
for index, obj in enumerate(lod_objects):
    obj.hide_render = index != 0
    obj.hide_viewport = False
    obj.display_type = "TEXTURED" if index == 0 else "WIRE"

# ============================================================================ 8. report + save
def vlist(v):
    return [round(float(x), 6) for x in v]


layout_cfg = {
    "macro": C.MACRO, "macro_medium": C.MACRO_MEDIUM, "facet_planes": C.FACET_PLANES, "warp": C.WARP,
    "medium_rough": C.MEDIUM_ROUGH, "medium_ridged": C.MEDIUM_RIDGED, "major_cracks": C.MAJOR_CRACKS,
    "minor_cracks": C.MINOR_CRACKS, "pits": C.PITS, "micro_pits": C.MICRO_PITS, "fine_rough": C.FINE_ROUGH,
    "grain": C.GRAIN, "grain_fine": C.GRAIN_FINE,
}
lod0_topo = ST.bmesh_topology(mesh0)
lod0_topo["validate_clean"] = not mesh0.copy().validate(verbose=False)
report = {
    "project": "boulder-lods",
    "generator": "scripts/build_boulder_lods.py",
    "blender": bpy.app.version_string,
    "cycles_device": gpu,
    "seed": C.SEED,
    "requested": {
        "high_poly_min_triangles": C.HIGH_POLY_MIN_TRIANGLES,
        "lod_target_triangles": {"Boulder_LOD1": 20000, "Boulder_LOD2": 5000, "Boulder_LOD3": 1000},
        "lod_tolerance_fraction": C.LOD_TOLERANCE,
        "aabb_target_m_xyz": list(C.TARGET_SIZE),
        "aabb_fit_tolerance_fraction": C.BBOX_FIT_TOLERANCE,
        "normal_map": {"source": "Boulder_LOD0", "target": "Boulder_LOD2", "resolution": [C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE], "path": C.NORMAL_MAP_RELPATH, "space": "tangent", "colour_space": "Non-Color"},
    },
    "origin_policy": "All four Boulder_LOD objects use the AABB centre as origin: location (0,0,0), identity rotation and unit scale; the boulder spans [-1,1] x [-0.75,0.75] x [-0.6,0.6] m.",
    "shape": {k: shape_info[k] for k in shape_info if k not in ("layers_m",)},
    "noise_layers_m": shape_info["layers_m"],
    "displacement_config": layout_cfg,
    "lods": [{
        "index": 0, "name": C.LOD_NAMES[0], "mesh": mesh0.name, "role": "high-poly displaced reference",
        "triangles": lod0_topo["triangles"], "vertices": lod0_topo["vertices"], "edges": lod0_topo["edges"],
        "bounds_min_m": vlist(lod0_min), "bounds_max_m": vlist(lod0_max), "size_m": vlist(lod0_max - lod0_min),
        "material": mat_granite.name, "topology": lod0_topo,
    }] + [{
        "index": item["index"], "name": item["name"], "mesh": lod_objects[item["index"]].data.name,
        "role": f"COLLAPSE decimation of Boulder_LOD0 to {item['target_triangles']} triangles",
        "target_triangles": item["target_triangles"], "triangles": item["triangles"],
        "deviation_from_target_fraction": (item["triangles"] - item["target_triangles"]) / item["target_triangles"],
        "decimate_ratio": item["decimate_ratio"], "post_fit": item["post_fit"],
        "vertices": item["topology"]["vertices"], "edges": item["topology"]["edges"],
        "bounds_min_m": vlist(ST.vertex_bounds(lod_objects[item["index"]].data)[0]),
        "bounds_max_m": vlist(ST.vertex_bounds(lod_objects[item["index"]].data)[1]),
        "size_m": vlist(ST.vertex_bounds(lod_objects[item["index"]].data)[1] - ST.vertex_bounds(lod_objects[item["index"]].data)[0]),
        "material": lod_objects[item["index"]].data.materials[0].name, "topology": item["topology"],
        "validate_clean": item["validate_clean"],
    } for item in lod_report],
    "uv_lod2": uv_info,
    "normal_map": {"datablock": C.NORMAL_MAP_NAME, "resolution": [C.NORMAL_MAP_SIZE, C.NORMAL_MAP_SIZE], "colour_space": "Non-Color",
                   "initial_state": "neutral (0.5, 0.5, 1.0) pending scripts/bake_normals.py", "baked_file": C.NORMAL_MAP_RELPATH},
    "materials": {
        "granite": {"name": mat_granite.name, "nodes": len(mat_granite.node_tree.nodes), "image_textures": 0},
        "granite_baked": {"name": mat_granite_baked.name, "nodes": len(mat_granite_baked.node_tree.nodes), "image_texture": C.NORMAL_MAP_NAME,
                          "normal_map_node": "Normal_Map_Baked", "space": "TANGENT"},
        "studio_slate": {"name": mat_slate.name, "nodes": len(mat_slate.node_tree.nodes)},
    },
    "studio": {
        "collection": C.COLL_STUDIO, "cyclorama": "Studio_Cyclorama", "floor_z_m": FLOOR_Z, "pebbles": [o.name for o in pebble_objs],
        "lights": {o.name: {"watts": o.data.energy, "shape": o.data.shape, "size_m": [o.data.size, getattr(o.data, "size_y", o.data.size)], "colour": vlist(o.data.color)[:3]} for o in lights},
        "world": {"colour": [0.012, 0.017, 0.030], "strength": 0.42},
        "cameras": {
            C.CAM_HERO: {"lens_mm": cam_hero.data.lens, "resolution": list(C.HERO_RES), "azimuth_deg": -27.0, "elevation_deg": 10.0, "distance_m": hero_dist, "target_m": vlist(HERO_TARGET), "exposure": 0.0},
            C.CAM_CLOSE: {"lens_mm": cam_close.data.lens, "resolution": list(C.STILL_RES), "azimuth_deg": -20.0, "elevation_deg": 23.0, "distance_m": 1.78, "target_m": vlist(CLOSE_TARGET), "exposure": 0.10, "aperture_fstop": 11.0},
            C.CAM_LINEUP: {"lens_mm": cam_lineup.data.lens, "resolution": list(C.STILL_RES), "azimuth_deg": -11.0, "elevation_deg": 12.5, "distance_m": lineup_dist, "target_m": vlist(LINEUP_TARGET), "exposure": 0.0, "note": "boulders are staged on the plinth row by render_views.py in memory"},
        },
    },
    "timing_seconds": {"build": round(time.time() - T0, 2)},
}
os.makedirs(C.ASSETS_DIR, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=C.SCENE_PATH)
with open(C.REPORT_PATH, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")
print(f"SAVED {C.SCENE_PATH} ({os.path.getsize(C.SCENE_PATH) / 1e6:.2f} MB) and {C.REPORT_PATH} in {time.time() - T0:.1f}s", flush=True)
