"""Small Blender helpers shared by the build, export and render scripts."""
import bmesh
import bpy
import numpy as np

import boulder_common as C


def srgb_to_linear(value):
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(r, g, b, a=1.0):
    """8-bit sRGB triple to a linear RGBA tuple for shader inputs."""
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a)


def ensure_collection(name, parent=None):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(coll)
    return coll


def select_only(scene, objects, active=None):
    for obj in scene.objects:
        obj.select_set(False)
    for obj in objects:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active or objects[-1]
    bpy.context.view_layer.update()


def mesh_from_arrays(name, verts, tris, smooth=True):
    """Create a validated mesh datablock from numpy vertex / triangle arrays."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(np.asarray(verts, dtype=np.float64).tolist(), [], np.asarray(tris, dtype=np.int64).tolist())
    mesh.validate(verbose=False)
    mesh.update(calc_edges=True)
    if smooth:
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    mesh.update()
    return mesh


def vertex_bounds(mesh):
    """Exact mesh-local AABB from the raw vertex coordinates."""
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    return co.min(axis=0), co.max(axis=0)


def fit_mesh_to_bounds(mesh, target_min, target_max):
    """Per-axis affine post-fit so the mesh AABB equals [target_min, target_max] exactly.

    Returns the per-axis scale factors and centre translation that were applied.
    """
    mins, maxs = vertex_bounds(mesh)
    scale = (np.asarray(target_max) - np.asarray(target_min)) / (maxs - mins)
    centre = 0.5 * (mins + maxs)
    target_centre = 0.5 * (np.asarray(target_min) + np.asarray(target_max))
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    co = (co - centre) * scale + target_centre
    mesh.vertices.foreach_set("co", co.ravel())
    mesh.update()
    return {"scale": [float(v) for v in scale], "translation_m": [float(v) for v in (target_centre - centre * scale)]}


def apply_collapse_decimate(scene, obj, ratio):
    """Apply a COLLAPSE Decimate modifier to obj in place and return its triangle count."""
    mod = obj.modifiers.new("Decimate_Collapse", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = float(ratio)
    mod.use_collapse_triangulate = True
    select_only(scene, [obj], active=obj)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    mesh = obj.data
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def cube_patch_ids(mesh):
    """Assign every face to the cube-map patch (+/-X, +/-Y, +/-Z) its centre direction falls in."""
    count = len(mesh.polygons)
    centres = np.empty(count * 3, dtype=np.float64)
    mesh.polygons.foreach_get("center", centres)
    centres = centres.reshape(-1, 3)
    axis = np.argmax(np.abs(centres), axis=1)
    positive = centres[np.arange(count), axis] > 0.0
    return (axis * 2 + positive.astype(np.int64)).astype(np.int32)


def unwrap_cube_islands(scene, obj, island_margin=None, uv_name=None):
    """Seam-based UV unwrap: six radial cube-face patches, ANGLE_BASED unwrap, packed with margins.

    Seams are marked on every edge whose two faces belong to different cube patches.
    Returns a small provenance dict (islands count is measured later by the audit).
    """
    island_margin = C.LOD2_UV_ISLAND_MARGIN if island_margin is None else float(island_margin)
    uv_name = uv_name or C.LOD_UV_NAME
    mesh = obj.data
    ids = cube_patch_ids(mesh)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    seam_edges = 0
    for edge in bm.edges:
        if len(edge.link_faces) == 2:
            a, b = edge.link_faces
            edge.seam = bool(ids[a.index] != ids[b.index])
            seam_edges += int(edge.seam)
        else:
            edge.seam = False
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    while mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[0])
    mesh.uv_layers.new(name=uv_name)
    select_only(scene, [obj], active=obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method=C.LOD2_UV_UNWRAP_METHOD, margin=0.001)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=island_margin, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh.update()
    counts = np.bincount(ids, minlength=6)
    return {
        "method": f"seam-based {C.LOD2_UV_UNWRAP_METHOD} unwrap, {C.LOD2_UV_PATCHES} cube-face islands, packed",
        "seams": "edges between faces assigned to different dominant-axis cube patches",
        "seam_edges_marked": seam_edges,
        "patch_face_counts": [int(c) for c in counts],
        "pack": {"margin_method": "FRACTION", "margin": island_margin, "rotate": True, "shape_method": "CONCAVE"},
        "uv_layer": mesh.uv_layers.active.name if mesh.uv_layers.active else None,
    }


def bmesh_topology(obj_or_mesh):
    """Closed-manifold audit of a single mesh object: incidence, components, orientation, volume."""
    mesh = obj_or_mesh.data if isinstance(obj_or_mesh, bpy.types.Object) else obj_or_mesh
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    nonmanifold_edges = 0
    boundary_edges = 0
    wire_edges = 0
    multi_face_edges = 0
    inconsistent_edges = 0
    for edge in bm.edges:
        count = len(edge.link_faces)
        if count != 2:
            nonmanifold_edges += 1
            if count == 0:
                wire_edges += 1
            elif count == 1:
                boundary_edges += 1
            else:
                multi_face_edges += 1
        elif not edge.is_contiguous:
            inconsistent_edges += 1
    nonmanifold_verts = sum(1 for v in bm.verts if not v.is_manifold)
    loose_verts = sum(1 for v in bm.verts if not v.link_edges)
    loose_edges = sum(1 for e in bm.edges if not e.link_faces)
    # connected components over vertices
    seen = bytearray(len(bm.verts))
    components = 0
    sizes = []
    for start in bm.verts:
        if seen[start.index]:
            continue
        components += 1
        stack = [start]
        seen[start.index] = 1
        count = 0
        while stack:
            v = stack.pop()
            count += 1
            for e in v.link_edges:
                other = e.other_vert(v)
                if not seen[other.index]:
                    seen[other.index] = 1
                    stack.append(other)
        sizes.append(count)
    triangle_count = sum(len(f.verts) - 2 for f in bm.faces)
    volume = bm.calc_volume(signed=True)
    degenerate = sum(1 for f in bm.faces if f.calc_area() < 1e-12)
    result = {
        "vertices": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces), "triangles": triangle_count,
        "components": components, "component_vertex_sizes": sorted(sizes, reverse=True),
        "non_manifold_edges": nonmanifold_edges, "boundary_edges": boundary_edges, "wire_edges": wire_edges,
        "multi_face_edges": multi_face_edges, "inconsistent_orientation_edges": inconsistent_edges,
        "non_manifold_vertices": nonmanifold_verts, "loose_vertices": loose_verts, "loose_edges": loose_edges,
        "degenerate_faces": degenerate, "signed_volume_m3": float(volume),
    }
    bm.free()
    return result


def make_chamfered_box_mesh(name, size, chamfer):
    """Flat-shaded box with every edge and corner chamfered once (26 faces, 44 triangles)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=tuple(float(v) for v in size), verts=bm.verts)
    bmesh.ops.bevel(
        bm, geom=list(bm.edges), offset=float(chamfer), offset_type="OFFSET", segments=1,
        profile=0.5, affect="EDGES", clamp_overlap=True,
    )
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.validate(verbose=False)
    mesh.update()
    mesh.polygons.foreach_set("use_smooth", np.zeros(len(mesh.polygons), dtype=bool))
    mesh.update()
    return mesh


def display_layout():
    """Plinth row geometry in the exported diorama (metres, Z up, slab bottom on z = 0)."""
    pw, pd, ph = C.WEB_PLINTH_SIZE
    pitch = pw + C.WEB_PLINTH_GAP
    xs = [(i - 1.5) * pitch for i in range(4)]
    row_width = 4 * pw + 3 * C.WEB_PLINTH_GAP
    slab_w = row_width + 2.0 * C.WEB_SLAB_MARGIN
    slab_d = pd + 2.0 * C.WEB_SLAB_MARGIN
    slab_t = C.WEB_SLAB_THICKNESS
    return {
        "x_centres": xs, "pitch": pitch, "plinth_size": (pw, pd, ph), "slab_size": (slab_w, slab_d, slab_t),
        "plinth_base_z": slab_t, "plinth_top_z": slab_t + ph,
        "boulder_centre_z": slab_t + ph + C.TARGET_SIZE[2] / 2.0,
        "plaque_centre_z": slab_t + 0.44 * ph, "plaque_front_y": -(pd / 2.0 + 0.004),
        "total_width": slab_w, "total_depth": slab_d, "total_height": slab_t + ph + C.TARGET_SIZE[2],
    }
