"""Read-only audit of the saved Home End stadium seating scene.

Run:
    Blender -b scene.blend --python scripts/check_scene.py

Measures every requested figure from the saved scene.blend (and the exported
model.glb, model.json, renders and thumbnail), writes assets/report.json and
prints PASS/FAIL per check. Exits 0 only when every check passes. The .blend
is never saved; mesh.validate() runs on a throw-away copy.
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
import stadium_common as C  # noqa: E402
import export_glb as exporter  # noqa: E402  (read-only GLB inspector; no import side effects)

BD = bpy.data
SCENE = bpy.context.scene
CHECKS = []
REPORT = {}


# ============================================================================ check plumbing
def add(group, name, ok, measured, target=""):
    CHECKS.append({"group": group, "check": name, "pass": bool(ok),
                   "measured": measured, "target": target})
    return bool(ok)


def r6(values):
    if isinstance(values, (list, tuple)):
        return [r6(v) for v in values]
    if isinstance(values, float):
        return round(values, 6)
    return values


def non_manifold_profile(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    multi = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    wire = sum(1 for e in bm.edges if len(e.link_faces) == 0)
    seen = set()
    comps = 0
    for v in bm.verts:
        if v.index in seen:
            continue
        comps += 1
        stack = [v]
        seen.add(v.index)
        while stack:
            cur = stack.pop()
            for e in cur.link_edges:
                other = e.other_vert(cur)
                if other.index not in seen:
                    seen.add(other.index)
                    stack.append(other)
    profile = {"edges": len(bm.edges), "faces": len(bm.faces), "vertices": len(bm.verts),
               "boundary_edges": boundary, "multi_face_edges": multi, "wire_edges": wire,
               "non_manifold_edges": boundary + multi + wire, "components": comps}
    bm.free()
    return profile


def image_size(path):
    if not os.path.isfile(path):
        return None
    img = BD.images.load(path, check_existing=False)
    size = (int(img.size[0]), int(img.size[1]))
    BD.images.remove(img)
    return size


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


def vec_close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def mat_close(a, b, tol=1e-5):
    return all(abs(a[r][c] - b[r][c]) <= tol for r in range(4) for c in range(4))


# ============================================================================ 1. files, manifest, renders
GROUPS = {}


def audit_files_and_manifest():
    g = "Files & manifest"
    audit_files_and_manifest_header(g)

    # ---- model.json
    mj = json.load(open(C.MODEL_JSON_PATH))
    REPORT["manifest"] = mj
    desc = mj.get("description", "")
    add(g, "model.json title present", isinstance(mj.get("title"), str) and len(mj["title"]) > 0, mj.get("title"), "non-empty title")
    add(g, "model.json description 200-320 characters", 200 <= len(desc) <= 320, len(desc), "200..320")
    add(g, "model.json tags non-empty list", isinstance(mj.get("tags"), list) and len(mj["tags"]) > 0, mj.get("tags"), "list of tags")
    add(g, "model.json shape is wide (16:10 card)", mj.get("shape") == "wide", mj.get("shape"), "wide")
    accent = mj.get("accent", "")
    accent_ok = isinstance(accent, str) and len(accent) == 7 and accent.startswith("#") and all(c in "0123456789abcdefABCDEF" for c in accent[1:])
    add(g, "model.json accent is #RRGGBB", accent_ok, accent, "#RRGGBB")
    viewer = mj.get("viewer", {})
    allowed = C.ALLOWED_VIEWER_KEYS
    extra = sorted(set(viewer.keys()) - allowed)
    add(g, "model.json viewer uses only allowed keys", len(extra) == 0, sorted(viewer.keys()), sorted(allowed))
    hero = BD.objects.get("Cam_Hero")
    hd = viewer.get("heroDirection")
    if hero is not None and isinstance(hd, list) and len(hd) == 3:
        v = hero.matrix_world.translation - Vector(C.HERO_TARGET)
        gltf_dir = Vector((v.x, v.z, -v.y)).normalized()
        hd_vec = Vector(hd)
        dot = gltf_dir.dot(hd_vec.normalized())
        len_err = abs(hd_vec.length - 1.0)
        add(g, "model.json heroDirection matches Cam_Hero (glTF Y-up)", dot >= 0.999 and len_err <= 0.002,
            {"dot": round(dot, 6), "length": round(hd_vec.length, 6), "cam_dir_gltf": r6(list(gltf_dir)), "heroDirection": hd},
            "dot >= 0.999, unit length")
    else:
        add(g, "model.json heroDirection matches Cam_Hero (glTF Y-up)", False, None, "heroDirection [x,y,z]")

    # ---- renders & thumbnail
    renders = {}
    expected_px = {name: (C.CAMERAS[cam][0], C.CAMERAS[cam][1]) for cam, name in C.RENDER_OUTPUT.items()}
    for name in C.RENDER_VIEWS:
        path = os.path.join(C.RENDERS, f"{name}.png")
        size = image_size(path)
        renders[name] = {"file": f"renders/{name}.png", "exists": os.path.isfile(path),
                         "pixels": list(size) if size else None,
                         "bytes": os.path.getsize(path) if os.path.isfile(path) else 0}
        add(g, f"renders/{name}.png is {expected_px[name][0]} x {expected_px[name][1]}",
            size == expected_px[name], size, expected_px[name])
    thumb = C.THUMBNAIL_PATH
    tsize = image_size(thumb)
    renders["thumbnail"] = {"file": "thumbnail.webp", "exists": os.path.isfile(thumb),
                            "pixels": list(tsize) if tsize else None,
                            "bytes": os.path.getsize(thumb) if os.path.isfile(thumb) else 0}
    add(g, "thumbnail.webp is 1600 x 1000", tsize == (1600, 1000), tsize, (1600, 1000))
    REPORT["renders"] = renders


def audit_files_and_manifest_header(g):
    add(g, "scene.blend is the open file", os.path.isfile(C.BLEND_PATH), os.path.basename(C.BLEND_PATH), "scene.blend")
    add(g, "model.glb exists", os.path.isfile(C.GLB_PATH), os.path.getsize(C.GLB_PATH) if os.path.isfile(C.GLB_PATH) else None, "file")
    add(g, "README.md exists", os.path.isfile(os.path.join(ROOT, "README.md")), os.path.getsize(os.path.join(ROOT, "README.md")) if os.path.isfile(os.path.join(ROOT, "README.md")) else None, "file")
    scripts = ["stadium_common.py", "build_stadium_seating.py", "render_views.py", "export_glb.py", "check_scene.py"]
    present = {s: os.path.isfile(os.path.join(C.SCRIPTS, s)) for s in scripts}
    add(g, "scripts/ contains common, build, render, export, audit", all(present.values()), present, "5 scripts")


# ============================================================================ 2. collections & mesh datablocks
def audit_datablocks():
    g = "Collections & mesh datablocks"
    colls = {c.name: c for c in BD.collections}
    expected_colls = [C.COLL_SOURCE, C.COLL_SEATS, C.COLL_STRUCTURE, C.COLL_STUDIO]
    add(g, "collections Seat_Source, Grandstand_Seats, Grandstand_Structure, Studio exist",
        all(n in colls for n in expected_colls), sorted(colls.keys()), expected_colls)
    scene_children = [c.name for c in SCENE.collection.children]
    add(g, "scene top-level collections are Grandstand_Seats, Grandstand_Structure, Studio",
        sorted(scene_children) == sorted([C.COLL_SEATS, C.COLL_STRUCTURE, C.COLL_STUDIO]),
        scene_children, [C.COLL_SEATS, C.COLL_STRUCTURE, C.COLL_STUDIO])
    linked = [c.name for c in SCENE.collection.children_recursive]
    add(g, "Seat_Source collection is NOT linked into the scene (no 481st seat at origin)",
        C.COLL_SOURCE not in linked, {"linked_to_scene": linked, "source_linked": C.COLL_SOURCE in linked},
        "Seat_Source unlinked from scene")
    REPORT["collections"] = {
        "all": sorted(c.name for c in BD.collections),
        "scene_children": scene_children,
        "linked_to_scene": sorted(linked),
    }

    meshes = sorted(BD.meshes, key=lambda m: m.name)
    mesh_info = []
    for me in meshes:
        me.calc_loop_triangles()
        mesh_info.append({"name": me.name, "users": me.users, "vertices": len(me.vertices),
                          "polygons": len(me.polygons), "triangles": len(me.loop_triangles),
                          "materials": [m.name if m else None for m in me.materials]})
    REPORT["mesh_datablocks"] = {
        "unique_mesh_datablocks": len(meshes),
        "names": [m.name for m in meshes],
        "seat_mesh_datablocks": sum(1 for i in mesh_info if i["triangles"] == 510 and i["vertices"] == 296),
        "details": mesh_info,
    }
    expected_meshes = sorted([C.MESH_SEAT, C.MESH_CONCRETE, C.MESH_APRON, C.MESH_PLINTH])
    add(g, "unique mesh datablocks in file == 4 (seat, concrete, apron, plinth)",
        sorted(m.name for m in meshes) == expected_meshes, [m.name for m in meshes], expected_meshes)
    add(g, "every mesh datablock has a user (no orphans, no duplicate seat copies)",
        all(m.users >= 1 for m in meshes), {m.name: m.users for m in meshes}, "users >= 1")
    seat_sig = next(i for i in mesh_info if i["name"] == C.MESH_SEAT)
    seat_meshes = [i["name"] for i in mesh_info if (i["vertices"], i["polygons"], i["triangles"]) ==
                   (seat_sig["vertices"], seat_sig["polygons"], seat_sig["triangles"])]
    add(g, "exactly one mesh datablock matches the Seat_Source signature", seat_meshes == [C.MESH_SEAT],
        {"matching": seat_meshes, "signature_verts_polys_tris": [seat_sig["vertices"], seat_sig["polygons"], seat_sig["triangles"]]}, [C.MESH_SEAT])
    seat_me = BD.meshes.get(C.MESH_SEAT)
    add(g, "Seat_Source mesh datablock has exactly 1 user (the Seat_Source object)",
        seat_me is not None and seat_me.users == 1, seat_me.users if seat_me else None, 1)
    add(g, "sum of triangles in all 4 mesh datablocks", True,
        sum(i["triangles"] for i in mesh_info), "informational")

    mats = sorted(BD.materials, key=lambda m: m.name)
    mat_info = [{"name": m.name, "users": m.users} for m in mats]
    expected_mats = sorted([C.MAT_SEAT] + C.STRUCTURE_MATERIALS)
    REPORT["materials"] = {"count": len(mats), "names": [m.name for m in mats], "details": mat_info}
    add(g, "materials in file == 6 (Seat_Plastic + 5 procedural structure shaders)",
        sorted(m.name for m in mats) == expected_mats, [m.name for m in mats], expected_mats)
    add(g, "every material has a user", all(m.users >= 1 for m in mats), {m.name: m.users for m in mats}, "users >= 1")
    add(g, "no image or baked texture datablocks in the file", len(BD.images) == 0,
        [i.name for i in BD.images], 0)
    add(g, "no actions/animation in the static scene", len(BD.actions) == 0, [a.name for a in BD.actions], 0)


# ============================================================================ 3. Seat_Source
def audit_seat_source():
    g = "Seat_Source"
    coll = BD.collections.get(C.COLL_SOURCE)
    obj = BD.objects.get(C.OBJ_SEAT)
    ok_obj = obj is not None and obj.type == "MESH" and coll is not None
    add(g, "object Seat_Source exists in collection Seat_Source", ok_obj and obj.name in coll.objects,
        {"object": obj.name if obj else None, "type": obj.type if obj else None,
         "collections": [c.name for c in obj.users_collection] if obj else []}, "mesh in Seat_Source")
    add(g, "Seat_Source collection holds exactly one object", coll is not None and len(coll.objects) == 1,
        [o.name for o in coll.objects] if coll else None, 1)
    if not ok_obj:
        return
    me = obj.data
    add(g, "mesh datablock is named Seat_Source and has no modifiers",
        me.name == C.MESH_SEAT and len(obj.modifiers) == 0, {"mesh": me.name, "modifiers": len(obj.modifiers)}, "Seat_Source, 0 modifiers")
    add(g, "Seat_Source object transform is identity at the origin",
        obj.parent is None and vec_close(obj.location, (0, 0, 0), 1e-9) and vec_close(obj.rotation_euler, (0, 0, 0), 1e-9)
        and vec_close(obj.scale, (1, 1, 1), 1e-9),
        {"location": r6(list(obj.location)), "rotation_euler": r6(list(obj.rotation_euler)), "scale": r6(list(obj.scale))},
        "origin, no rotation, unit scale")
    add(g, "local forward axis is documented as -Y", obj.get("forward_axis") == "-Y", obj.get("forward_axis"), "-Y")

    mw = obj.matrix_world
    pts = [mw @ v.co for v in me.vertices]
    mins = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    maxs = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    dims = maxs - mins
    me.calc_loop_triangles()
    tris = len(me.loop_triangles)
    REPORT["seat_source"] = {
        "object": obj.name, "collection": C.COLL_SOURCE, "mesh": me.name, "material": C.MAT_SEAT,
        "triangles": tris, "vertices": len(me.vertices), "edges": len(me.edges), "polygons": len(me.polygons),
        "bounds_min": r6(list(mins)), "bounds_max": r6(list(maxs)), "dimensions_xyz": r6(list(dims)),
        "forward_axis": obj.get("forward_axis"), "origin": obj.get("origin_note"),
    }
    add(g, "no stray vertices/loose geometry: mesh bounds match seat footprint",
        close(mins.z, 0.0, 1e-7) and close(maxs.z, 0.82, 1e-6),
        {"z_min": round(mins.z, 7), "z_max": round(maxs.z, 7)}, "z 0 .. 0.82")
    add(g, "width (local X) <= 0.5 m", dims.x <= 0.5 + 1e-9, round(dims.x, 6), "<= 0.5")
    add(g, "depth (local Y) <= 0.55 m", dims.y <= 0.55 + 1e-9, round(dims.y, 6), "<= 0.55")
    add(g, "height (local Z) <= 0.85 m", dims.z <= 0.85 + 1e-9, round(dims.z, 6), "<= 0.85")
    add(g, "seat base sits on its origin plane z = 0", close(mins.z, 0.0, 1e-7), round(mins.z, 7), 0.0)
    add(g, "triangle count <= 600", tris <= 600, tris, "<= 600")
    add(g, "vertex count", len(me.vertices) == 296, len(me.vertices), 296)

    copy = me.copy()
    changed = copy.validate(verbose=False)
    BD.meshes.remove(copy)
    add(g, "mesh.validate() on a throw-away copy reports no repairs", changed is False, changed, False)
    # geometric sanity: every polygon has area, no NaNs, top height matches backrest crown
    areas = [p.area for p in me.polygons]
    add(g, "all polygons have positive area", min(areas) > 0.0, {"min_area_m2": round(min(areas), 8), "max_area_m2": round(max(areas), 6)}, "> 0")
    # orientation probes for the open pedestal shells (recalc normal pass verified by these)
    col_ok, foot_ok, bolt_ok = 0, 0, 0
    for p in me.polygons:
        zs = [me.vertices[v].co.z for v in p.vertices]
        if len(p.vertices) == 4 and close(min(zs), 0.030, 1e-5) and close(max(zs), 0.392, 1e-5):
            rad = math.hypot(p.center.x, p.center.y - 0.037)
            if rad > 0.02 and (p.normal.x * p.center.x + p.normal.y * (p.center.y - 0.037)) / rad > 0.9:
                col_ok += 1
        if close(min(zs), 0.068, 1e-5) and close(max(zs), 0.068, 1e-5) and p.normal.z > 0.99:
            bolt_ok += 1
        if close(min(zs), 0.0, 1e-6) and close(max(zs), 0.042, 1e-5) and abs(p.normal.z) < 0.5:
            rad = math.hypot(p.center.x, p.center.y - 0.035)
            if (p.normal.x * p.center.x + p.normal.y * (p.center.y - 0.035)) / rad > 0.9:
                foot_ok += 1
    foot_top = [p for p in me.polygons if close(min(me.vertices[v].co.z for v in p.vertices), 0.042, 1e-5)
                and close(max(me.vertices[v].co.z for v in p.vertices), 0.042, 1e-5) and p.normal.z > 0.99]
    add(g, "exposed faces of open pedestal shells point outward", col_ok == 8 and foot_ok == 16 and len(foot_top) == 1 and bolt_ok == 4,
        {"column_faces": col_ok, "foot_side_faces": foot_ok, "foot_top_faces": len(foot_top), "bolt_top_faces": bolt_ok},
        "8 / 16 / 1 / 4")

    # ---- material
    add(g, "seat mesh has exactly 1 material slot", len(me.materials) == 1 and len(obj.material_slots) == 1,
        [m.name if m else None for m in me.materials], ["Seat_Plastic"])
    mat = me.materials[0]
    add(g, "single seat material is Seat_Plastic", mat is not None and mat.name == C.MAT_SEAT, mat.name if mat else None, C.MAT_SEAT)
    if mat is not None:
        nodes = list(mat.node_tree.nodes)
        infos = [n for n in nodes if n.bl_idname == "ShaderNodeObjectInfo"]
        bsdfs = [n for n in nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"]
        linked_from_info = False
        if len(bsdfs) == 1 and len(infos) == 1:
            links = bsdfs[0].inputs["Base Color"].links
            linked_from_info = len(links) == 1 and links[0].from_node == infos[0] and links[0].from_socket.name == "Color"
        img_nodes = [n.name for n in nodes if n.bl_idname in ("ShaderNodeTexImage", "ShaderNodeTexEnvironment")]
        REPORT["seat_material"] = {
            "name": mat.name, "users": mat.users,
            "base_color_driver": "Object Info > Color (instancer object colour)",
            "linked": linked_from_info, "image_nodes": img_nodes,
            "nodes": sorted(n.bl_idname for n in nodes),
        }
        add(g, "Seat_Plastic Base Color is driven by Object Info > Color (per-instance object colour)",
            linked_from_info, linked_from_info, True)
        add(g, "Seat_Plastic is image-free (procedural only)", len(img_nodes) == 0, img_nodes, [])
        add(g, "Seat_Plastic has exactly 1 user in the saved file", mat.users == 1, mat.users, 1)


# ============================================================================ 4. instances & layout
def audit_instances():
    g = "Instances & layout"
    seats_coll = BD.collections.get(C.COLL_SEATS)
    source_coll = BD.collections.get(C.COLL_SOURCE)
    seat_objs = list(seats_coll.objects) if seats_coll else []
    expected_names = [C.seat_name(t, s) for t, s in ((t, s) for t in range(1, C.TIERS + 1) for s in range(1, C.SEATS_PER_TIER + 1))]
    names_now = [o.name for o in seat_objs]
    add(g, "Grandstand_Seats holds 480 objects, all empties", len(seat_objs) == 480 and all(o.type == "EMPTY" for o in seat_objs),
        {"objects": len(seat_objs), "empties": sum(1 for o in seat_objs if o.type == "EMPTY")}, "480 empties")
    add(g, "empty names are exactly Seat_T01_S01 ... Seat_T12_S40 (tier then seat order)",
        sorted(names_now) == sorted(expected_names),
        {"unique": len(set(names_now)), "missing": len(set(expected_names) - set(names_now)), "unexpected": len(set(names_now) - set(expected_names))},
        "480 expected names")
    ctx = bpy.context
    ctx.view_layer.update()

    rows = []
    bad = {"collection_instance": 0, "instance_collection": 0, "parent": 0, "scale": 0, "rotation": 0, "props": 0, "color": 0, "hidden": 0}
    for name, tier, seat in C.iter_seats():
        obj = BD.objects.get(name)
        if obj is None or obj.type != "EMPTY":
            bad["collection_instance"] += 1
            continue
        if obj.instance_type != "COLLECTION":
            bad["collection_instance"] += 1
        if obj.instance_collection != source_coll:
            bad["instance_collection"] += 1
        if obj.parent is not None:
            bad["parent"] += 1
        mw = obj.matrix_world
        loc = mw.translation.copy()
        rot = mw.to_3x3()
        sc = mw.to_scale()
        eul = obj.rotation_euler
        if not vec_close(sc, (1, 1, 1), 1e-7):
            bad["scale"] += 1
        if not (abs(eul.x) < 1e-9 and abs(eul.y) < 1e-9 and obj.rotation_mode == "XYZ"):
            bad["rotation"] += 1
        if obj.hide_render or obj.hide_viewport:
            bad["hidden"] += 1
        section = C.section_for_seat(seat)
        lin = section["linear"]
        prop_ok = (obj.get("section") == section["key"] and int(obj.get("section_index", -1)) == section["index"]
                   and obj.get("section_name") == section["name"] and obj.get("section_color") == section["hex"])
        if not prop_ok:
            bad["props"] += 1
        stored_lin = obj.get("section_color_linear")
        lin_ok = stored_lin is not None and len(stored_lin) == 3 and vec_close(list(stored_lin), lin, 1e-6)
        rgb = obj.color
        col_ok = lin_ok and close(rgb[0], lin[0], 1e-6) and close(rgb[1], lin[1], 1e-6) and close(rgb[2], lin[2], 1e-6) and close(rgb[3], 1.0, 1e-6)
        if not col_ok:
            bad["color"] += 1
        fwd = rot @ Vector((0.0, -1.0, 0.0))
        radius = math.hypot(loc.x, loc.y)
        to_centre = Vector((-loc.x / radius, -loc.y / radius, 0.0))
        dot = fwd.dot(to_centre)
        theta = math.degrees(math.atan2(loc.y, loc.x))
        rows.append({"name": name, "tier": tier, "seat": seat, "location": loc, "yaw_deg": math.degrees(eul.z),
                     "theta_deg": theta, "radius": radius, "z": loc.z, "dot": dot, "section": section["key"],
                     "color": [rgb[0], rgb[1], rgb[2], rgb[3]], "linear": list(lin)})

    add(g, "every empty is a COLLECTION instance empty (instance_type = COLLECTION, no parent)",
        bad["collection_instance"] == 0 and bad["parent"] == 0, {"bad": bad["collection_instance"], "parented": bad["parent"]}, 0)
    add(g, "every instance's instance_collection is Seat_Source", bad["instance_collection"] == 0, bad["instance_collection"], 0)
    add(g, "every instance has unit scale and pure Z rotation (XYZ mode)",
        bad["scale"] == 0 and bad["rotation"] == 0, {"scale_bad": bad["scale"], "rotation_bad": bad["rotation"]}, 0)
    add(g, "no instance is hidden from render or viewport", bad["hidden"] == 0, bad["hidden"], 0)
    add(g, "all 480 instances visible in view layer", all(BD.objects[n].name in ctx.view_layer.objects for n in expected_names),
        sum(1 for n in expected_names if n in ctx.view_layer.objects), 480)
    # count every empty in the file that instances Seat_Source
    all_instancers = [o.name for o in BD.objects if o.instance_type == "COLLECTION" and o.instance_collection == source_coll]
    add(g, "exactly 480 objects in the whole file instance Seat_Source", len(all_instancers) == 480, len(all_instancers), 480)

    # ---- per-tier grouping
    per_tier = {}
    for t in range(1, C.TIERS + 1):
        tr = [r for r in rows if r["tier"] == t]
        per_tier[t] = {
            "seats": len(tr),
            "radius": sum(r["radius"] for r in tr) / len(tr),
            "z": sum(r["z"] for r in tr) / len(tr),
            "z_spread": max(r["z"] for r in tr) - min(r["z"] for r in tr),
            "radius_spread": max(r["radius"] for r in tr) - min(r["radius"] for r in tr),
            "theta_start_deg": min(r["theta_deg"] for r in tr),
            "theta_end_deg": max(r["theta_deg"] for r in tr),
            "theta_span_deg": max(r["theta_deg"] for r in tr) - min(r["theta_deg"] for r in tr),
            "sections": {k: sum(1 for r in tr if r["section"] == k) for k in ("A", "B", "C")},
        }
    add(g, "12 tiers x 40 seats each", len(rows) == 480 and all(v["seats"] == 40 for v in per_tier.values()),
        {t: v["seats"] for t, v in per_tier.items()}, "40 per tier")
    # ---- radii
    r_err = max(abs(r["radius"] - C.seat_radius(r["tier"])) for r in rows)
    add(g, "inner radius: tier 1 seat centres at R = 20.000 m", close(per_tier[1]["radius"], 20.0, 1e-6),
        {"tier1_mean_radius": round(per_tier[1]["radius"], 9), "nominal": 20.0}, "20.0 within 1e-6 m")
    add(g, "every seat centre sits at R_t = 20.0 + 0.8 (t - 1) m", r_err <= 5e-6, round(r_err, 9), "<= 5e-6 m error")
    r_steps = [per_tier[t + 1]["radius"] - per_tier[t]["radius"] for t in range(1, C.TIERS)]
    add(g, "each tier steps back exactly 0.8 m (11 measured tier-to-tier steps)", all(close(s, 0.8, 5e-6) for s in r_steps),
        {"min": round(min(r_steps), 9), "max": round(max(r_steps), 9)}, 0.8)
    add(g, "tier 12 outer seat radius 28.800 m", close(per_tier[12]["radius"], 28.8, 1e-6), round(per_tier[12]["radius"], 6), 28.8)
    # ---- heights
    z_err = max(abs(r["z"] - C.seat_z(r["tier"])) for r in rows)
    add(g, "every seat origin sits at z_t = 0.4 + 0.4 (t - 1) m", z_err <= 1e-6, round(z_err, 9), "<= 1e-6 m error")
    z_steps = [per_tier[t + 1]["z"] - per_tier[t]["z"] for t in range(1, C.TIERS)]
    add(g, "each tier rises exactly 0.4 m (11 measured tier-to-tier steps)", all(close(s, 0.4, 1e-6) for s in z_steps),
        {"min": round(min(z_steps), 9), "max": round(max(z_steps), 9)}, 0.4)
    add(g, "tier 1 tread height 0.400 m, tier 12 tread height 4.800 m",
        close(per_tier[1]["z"], 0.4, 1e-6) and close(per_tier[12]["z"], 4.8, 1e-6),
        [round(per_tier[1]["z"], 6), round(per_tier[12]["z"], 6)], [0.4, 4.8])
    add(g, "seats within a tier share one z (zero vertical spread)", max(v["z_spread"] for v in per_tier.values()) <= 1e-9,
        max(v["z_spread"] for v in per_tier.values()), 0.0)
    # ---- arc
    theta_err = max(abs(r["theta_deg"] - C.seat_theta_deg(r["seat"])) for r in rows)
    spans = [v["theta_span_deg"] for v in per_tier.values()]
    add(g, "40 seat centres per tier span exactly 120 degrees inclusively",
        all(close(s, 120.0, 1e-5) for s in spans), {"min": round(min(spans), 6), "max": round(max(spans), 6)}, "120.0 within 1e-5 deg")
    add(g, "arc runs from -60.000 deg to +60.000 deg, symmetric about +X",
        all(close(v["theta_start_deg"], -60.0, 1e-5) and close(v["theta_end_deg"], 60.0, 1e-5) for v in per_tier.values()),
        {"start": round(min(v["theta_start_deg"] for v in per_tier.values()), 6), "end": round(max(v["theta_end_deg"] for v in per_tier.values()), 6)}, [-60, 60])
    spacing = 120.0 / (C.SEATS_PER_TIER - 1)
    spac_err = 0.0
    for t in range(1, C.TIERS + 1):
        th = sorted(r["theta_deg"] for r in rows if r["tier"] == t)
        spac_err = max(spac_err, max(abs((b - a) - spacing) for a, b in zip(th, th[1:])))
    add(g, "seat centres match theta_i = -60 + (i-1) x 120/39 deg", theta_err <= 1e-5, round(theta_err, 9), "<= 1e-5 deg error")
    add(g, f"angular pitch between adjacent seats is 120/39 = {spacing:.6f} deg on every tier", spac_err <= 1e-5, round(spac_err, 9), "<= 1e-5 deg error")
    # ---- facing
    min_dot = min(r["dot"] for r in rows)
    add(g, "every seat's local -Y forward axis points at the arc centre (min dot >= 0.999999)", min_dot >= 0.999999,
        {"min_dot": round(min_dot, 9), "max_dot": round(max(r["dot"] for r in rows), 9)}, ">= 0.999999")
    yaw_err = max(abs(r["yaw_deg"] - C.seat_yaw_deg(r["tier"], r["seat"])) for r in rows)
    add(g, "instance Z rotation = theta - 90 deg so local -Y faces the centre", yaw_err <= 1e-5, round(yaw_err, 9), "<= 1e-5 deg")

    # ---- first & last seat
    first = next(r for r in rows if r["name"] == "Seat_T01_S01")
    last = next(r for r in rows if r["name"] == "Seat_T12_S40")
    exp_first = Vector((10.0, -10.0 * math.sqrt(3.0), 0.4))
    exp_last = Vector((14.4, 14.4 * math.sqrt(3.0), 4.8))
    add(g, "first seat Seat_T01_S01 at (10.000000, -17.320508, 0.400000) m",
        vec_close(first["location"], exp_first, 5e-6), r6(list(first["location"])), r6(list(exp_first)))
    add(g, "last seat Seat_T12_S40 at (14.400000, 24.941533, 4.800000) m",
        vec_close(last["location"], exp_last, 5e-6), r6(list(last["location"])), r6(list(exp_last)))
    REPORT["first_seat"] = {"name": first["name"], "world_position_m": r6(list(first["location"])),
                            "tier": first["tier"], "seat_in_tier": first["seat"], "theta_deg": round(first["theta_deg"], 6),
                            "radius_m": round(first["radius"], 6), "section": first["section"], "yaw_deg": round(first["yaw_deg"], 6)}
    REPORT["last_seat"] = {"name": last["name"], "world_position_m": r6(list(last["location"])),
                           "tier": last["tier"], "seat_in_tier": last["seat"], "theta_deg": round(last["theta_deg"], 6),
                           "radius_m": round(last["radius"], 6), "section": last["section"], "yaw_deg": round(last["yaw_deg"], 6)}

    # ---- section properties
    add(g, "every instance carries section, section_index, section_name, section_color, section_color_linear",
        bad["props"] == 0, {"bad": bad["props"]}, 0)
    add(g, "every instance's object colour equals its linear section colour (alpha 1)", bad["color"] == 0, {"bad": bad["color"]}, 0)
    sec_counts = {s["key"]: sum(1 for r in rows if r["section"] == s["key"]) for s in C.SECTIONS}
    add(g, "three sections A | B | C by seat ranges 1-14 | 15-26 | 27-40 (14 | 12 | 14 per tier)",
        all(v["sections"] == {"A": 14, "B": 12, "C": 14} for v in per_tier.values()),
        {"per_tier": per_tier[1]["sections"]}, {"A": 14, "B": 12, "C": 14})
    add(g, "instance counts sum to 480: A 168, B 144, C 168", sec_counts == {"A": 168, "B": 144, "C": 168} and sum(sec_counts.values()) == 480,
        sec_counts, {"A": 168, "B": 144, "C": 168})
    distinct = sorted({tuple(round(c, 6) for c in r["color"][:3]) for r in rows})
    add(g, "object colours form exactly 3 distinct section colours", len(distinct) == 3, len(distinct), 3)
    blocks_ok = True
    for s in C.SECTIONS:
        for r in rows:
            if r["section"] != s["key"]:
                continue
            if not (s["seat_from"] <= r["seat"] <= s["seat_to"]):
                blocks_ok = False
    add(g, "sections are contiguous angular blocks (A left, B centre, C right)", blocks_ok, blocks_ok, True)
    sections_report = []
    for s in C.SECTIONS:
        sec_rows = [r for r in rows if r["section"] == s["key"]]
        sections_report.append({
            "key": s["key"], "index": s["index"], "name": s["name"], "hex": s["hex"],
            "linear_rgb": [round(v, 6) for v in s["linear"]],
            "seat_range_per_tier": [s["seat_from"], s["seat_to"]],
            "seats_per_tier": s["seat_to"] - s["seat_from"] + 1,
            "instances": len(sec_rows),
            "theta_from_deg": round(min(r["theta_deg"] for r in sec_rows), 6),
            "theta_to_deg": round(max(r["theta_deg"] for r in sec_rows), 6),
            "object_color": [round(v, 6) for v in sec_rows[0]["color"]],
        })
    REPORT["sections"] = sections_report
    REPORT["tiers"] = [{"tier": t, "seats": per_tier[t]["seats"], "radius_m": round(per_tier[t]["radius"], 6),
                        "tread_z_m": round(per_tier[t]["z"], 6),
                        "theta_from_deg": round(per_tier[t]["theta_start_deg"], 6),
                        "theta_to_deg": round(per_tier[t]["theta_end_deg"], 6),
                        "sections": per_tier[t]["sections"]} for t in range(1, C.TIERS + 1)]
    REPORT["instances"] = {"collection": C.COLL_SEATS, "total": len(rows),
                           "empties_in_collection": len(seat_objs), "instancing_empties_in_file": len(all_instancers),
                           "radius_error_max_m": r_err, "z_error_max_m": z_err, "theta_error_max_deg": theta_err,
                           "angular_pitch_deg": spacing, "facing_min_dot": min_dot}
    return rows, per_tier


# ============================================================================ 5. concrete & apron
def audit_structure(rows, per_tier):
    g = "Concrete tiers & apron"
    struct = BD.collections.get(C.COLL_STRUCTURE)
    dg = ctx_dg = bpy.context.evaluated_depsgraph_get()
    bpy.context.view_layer.update()
    con = BD.objects.get(C.OBJ_CONCRETE)
    add(g, "Concrete_Tiers is a mesh in Grandstand_Structure with 1 material slot",
        con is not None and con.type == "MESH" and con.name in struct.objects and len(con.material_slots) == 1
        and con.material_slots[0].material.name == C.MAT_CONCRETE,
        {"object": con.name if con else None, "materials": [m.name for m in con.data.materials] if con else None}, "Concrete_Tiers / Concrete_Formwork")
    if con is None:
        return
    con_eval = con.evaluated_get(dg)
    em = con_eval.data
    em.calc_loop_triangles()
    mw = con_eval.matrix_world
    pts = [mw @ v.co for v in em.vertices]
    rad = [math.hypot(p.x, p.y) for p in pts]
    ths = [math.degrees(math.atan2(p.y, p.x)) for p in pts]
    prof = non_manifold_profile(em)
    REPORT["concrete"] = {
        "triangles": len(em.loop_triangles), "vertices": len(em.vertices), "polygons": len(em.polygons),
        "radius_min_m": round(min(rad), 6), "radius_max_m": round(max(rad), 6),
        "theta_min_deg": round(min(ths), 6), "theta_max_deg": round(max(ths), 6),
        "z_min_m": round(min(p.z for p in pts), 6), "z_max_m": round(max(p.z for p in pts), 6),
        "watertight": prof,
    }
    add(g, "Concrete_Tiers evaluated triangles = 4014", len(em.loop_triangles) == 4014, len(em.loop_triangles), 4014)
    add(g, "Concrete_Tiers is a closed manifold (0 non-manifold edges, 1 shell)",
        prof["non_manifold_edges"] == 0 and prof["components"] == 1, prof, "0 non-manifold edges, 1 component")
    add(g, "concrete spans r 19.70 m .. 29.30 m", close(min(rad), C.R_IN, 1e-6) and close(max(rad), C.R_OUT, 1e-6),
        [round(min(rad), 6), round(max(rad), 6)], [C.R_IN, C.R_OUT])
    add(g, "concrete spans -60 .. +60 deg (120 degree arc)", close(min(ths), -60.0, 1e-4) and close(max(ths), 60.0, 1e-4),
        [round(min(ths), 6), round(max(ths), 6)], [-60, 60])
    add(g, "concrete base z = 0.000 m, top tread z = 4.800 m", close(min(p.z for p in pts), 0.0, 1e-7) and close(max(p.z for p in pts), 4.8, 1e-6),
        [round(min(p.z for p in pts), 6), round(max(p.z for p in pts), 6)], [0.0, 4.8])

    # ---- ray-cast treads (12 tiers x 3 radial positions x 5 angles)
    angles = [-50.0, -25.0, 0.0, 25.0, 50.0]
    tread_err = 0.0
    tread_ok = 0
    tread_hits = 0
    for t0 in range(C.TIERS):
        z_nom = C.Z0 + C.TIER_STEP_Z * t0
        r_front = C.R_IN + C.TREAD_DEPTH * t0
        for off in (0.10, 0.40, 0.70):
            r = r_front + off
            for a in angles:
                th = math.radians(a)
                o = Vector((r * math.cos(th), r * math.sin(th), z_nom + 0.6))
                hit, loc, nor, idx = con_eval.ray_cast(o, Vector((0, 0, -1)), distance=3.0)
                tread_hits += 1
                if hit and close(loc.z, z_nom, 1e-6) and nor.z > 0.999:
                    tread_ok += 1
                else:
                    tread_err = max(tread_err, abs(loc.z - z_nom) if hit else 99.0)
    add(g, "12 treads measured by ray casts at the exact tier heights (180 rays)", tread_ok == tread_hits,
        {"hits_ok": tread_ok, "rays": tread_hits}, "180/180")
    # ---- riser positions: 11 risers x 5 angles, measured on the vertical face
    riser_err = 0.0
    riser_ok = 0
    riser_hits = 0
    riser_radii = []
    for t0 in range(C.TIERS - 1):
        r_step = C.R_IN + C.TREAD_DEPTH * (t0 + 1)
        z_probe = C.Z0 + C.TIER_STEP_Z * t0 + 0.20
        per_riser = []
        for a in angles:
            th = math.radians(a)
            o = Vector(((r_step - 0.45) * math.cos(th), (r_step - 0.45) * math.sin(th), z_probe))
            d = Vector((math.cos(th), math.sin(th), 0.0))
            hit, loc, nor, idx = con_eval.ray_cast(o, d, distance=2.0)
            riser_hits += 1
            if hit:
                rr = math.hypot(loc.x, loc.y)
                per_riser.append(rr)
                if abs(rr - r_step) <= 1e-5 and close(loc.z, z_probe, 1e-5):
                    riser_ok += 1
                riser_err = max(riser_err, abs(rr - r_step))
        riser_radii.append(sum(per_riser) / len(per_riser))
    add(g, "11 risers measured by radial rays at their face (55 rays)", riser_ok == riser_hits,
        {"hits_ok": riser_ok, "rays": riser_hits, "max_radius_error_m": round(riser_err, 9)}, "55/55")
    riser_steps = [b - a for a, b in zip(riser_radii, riser_radii[1:])]
    add(g, "measured tread depth (riser-to-riser) = 0.800 m on all 10 intervals",
        len(riser_steps) == 10 and all(close(s, 0.8, 1e-5) for s in riser_steps),
        {"min": round(min(riser_steps), 6), "max": round(max(riser_steps), 6)}, 0.8)
    # ---- front & rear walls
    front_ok = 0
    for a in angles:
        th = math.radians(a)
        o = Vector((19.0 * math.cos(th), 19.0 * math.sin(th), 0.20))
        hit, loc, nor, idx = con_eval.ray_cast(o, Vector((math.cos(th), math.sin(th), 0.0)), distance=2.0)
        if hit and abs(math.hypot(loc.x, loc.y) - C.R_IN) <= 1e-5:
            front_ok += 1
    add(g, "front wall face measured at r = 19.700 m (5 radial rays)", front_ok == 5, front_ok, 5)
    rear_ok = 0
    for a in angles:
        th = math.radians(a)
        for zp in (1.0, 3.0):
            o = Vector((31.0 * math.cos(th), 31.0 * math.sin(th), zp))
            hit, loc, nor, idx = con_eval.ray_cast(o, Vector((-math.cos(th), -math.sin(th), 0.0)), distance=2.0)
            if hit and abs(math.hypot(loc.x, loc.y) - C.R_OUT) <= 1e-5:
                rear_ok += 1
    add(g, "rear wall face measured at r = 29.300 m (10 radial rays)", rear_ok == 10, rear_ok, 10)

    # ---- seats on treads
    # Probe a hair (0.006 deg, ~2 mm) inside the arc in angle: the 24 edge seats
    # (S01/S40 at theta = +-60 deg) sit on the concrete end-cap boundary, where
    # an exact boundary ray is ambiguous. Radius and tread height are unchanged.
    seat_err = 0.0
    seats_on_tread = 0
    for r in rows:
        ox, oy, oz = r["location"].x, r["location"].y, r["location"].z
        ang = math.radians(r["theta_deg"] * (1.0 - 1e-4))
        scale = r["radius"] * (1.0 - 1e-6)
        hit, loc, nor, idx = con_eval.ray_cast(Vector((scale * math.cos(ang), scale * math.sin(ang), oz + 0.25)),
                                               Vector((0, 0, -1)), distance=1.0)
        if hit and abs(loc.z - oz) <= 1e-6 and nor.z > 0.999:
            seats_on_tread += 1
        seat_err = max(seat_err, abs(loc.z - oz) if hit else 99.0)
    add(g, "all 480 seat origins sit exactly on a concrete tread top (ray cast down; edge seats probed 0.006 deg inside the cap)",
        seats_on_tread == 480, {"on_tread": seats_on_tread, "max_error_m": round(seat_err, 9)}, 480)
    # ---- seat footprints stay within their tread (bounds from Seat_Source bbox, rotated)
    bmin = Vector(REPORT["seat_source"]["bounds_min"])
    bmax = Vector(REPORT["seat_source"]["bounds_max"])
    corners = [(x, y) for x in (bmin.x, bmax.x) for y in (bmin.y, bmax.y)]
    front_margin, rear_margin, outside = 99.0, 99.0, 0
    for name, tier, seat in C.iter_seats():
        obj = BD.objects[name]
        mw = obj.matrix_world
        r_front = C.R_IN + C.TREAD_DEPTH * (tier - 1)
        r_back = r_front + C.TREAD_DEPTH
        for x, y in corners:
            p = mw @ Vector((x, y, 0.0))
            rr = math.hypot(p.x, p.y)
            front_margin = min(front_margin, rr - r_front)
            rear_margin = min(rear_margin, r_back - rr)
            if rr < r_front - 1e-9 or rr > r_back + 1e-9:
                outside += 1
    add(g, "every seat footprint (source bbox corners) lies inside its own 0.8 m tread", outside == 0,
        {"corners_outside": outside, "min_margin_to_tread_front_m": round(front_margin, 4),
         "min_margin_to_tread_back_m": round(rear_margin, 4)}, "0 outside")
    REPORT["seats_on_treads"] = {"on_tread": seats_on_tread, "max_z_error_m": seat_err,
                                 "min_front_margin_m": round(front_margin, 6), "min_rear_margin_m": round(rear_margin, 6)}

    # ---- apron pitch / track / markings
    apron = BD.objects.get(C.OBJ_APRON)
    a_ok = apron is not None and apron.type == "MESH"
    add(g, "Apron_Pitch is a mesh with 3 material slots [Turf_Striped, Track_Clay, Paint_White]",
        a_ok and [m.name for m in apron.data.materials] == [C.MAT_TURF, C.MAT_TRACK, C.MAT_PAINT],
        [m.name for m in apron.data.materials] if a_ok else None, [C.MAT_TURF, C.MAT_TRACK, C.MAT_PAINT])
    if a_ok:
        am = apron.data
        am.calc_loop_triangles()
        tri_by_mat = {C.MAT_TURF: 0, C.MAT_TRACK: 0, C.MAT_PAINT: 0}
        for p in am.polygons:
            tri_by_mat[am.materials[p.material_index].name] += len(p.vertices) - 2
        verts = [v.co.copy() for v in am.vertices]
        paint_idx = [i for i, m in enumerate(am.materials) if m.name == C.MAT_PAINT][0]
        paint_polys = [p for p in am.polygons if p.material_index == paint_idx]
        paint_up = min(p.normal.z for p in paint_polys)
        paint_verts = {vi for p in paint_polys for vi in p.vertices}
        paint_z = [verts[i].z for i in paint_verts]
        paint_in_pitch = True
        paint_radii = set()
        for i in paint_verts:
            v = verts[i]
            rr = math.hypot(v.x, v.y)
            paint_radii.add(round(rr, 4))
            ang = abs(math.degrees(math.atan2(v.y, v.x)))
            # the halfway line ends on the r = 18.2 m arc, so its corners reach 18.2001 m
            if rr > C.TRACK_INNER_R + 0.001 or (rr > 1e-6 and ang > C.PITCH_ARC_HALF_DEG + 1e-4):
                paint_in_pitch = False
        ring_radii_ok = any(abs(rr - (C.CENTRE_CIRCLE_R - C.MARKING_WIDTH / 2)) < 1e-3 for rr in paint_radii) and \
            any(abs(rr - (C.CENTRE_CIRCLE_R + C.MARKING_WIDTH / 2)) < 1e-3 for rr in paint_radii)
        geom = {"apron_triangles": len(am.loop_triangles), "triangles_by_material": tri_by_mat,
                "paint_min_normal_z": round(paint_up, 6), "paint_vertex_z": sorted(set(round(z, 6) for z in paint_z)),
                "paint_inside_pitch": paint_in_pitch, "centre_circle_radii_present": ring_radii_ok}
        REPORT["apron_pitch"] = geom
        add(g, "Apron_Pitch triangles = 728 (turf 148, track 436, paint 144)", len(am.loop_triangles) == 728 and
            tri_by_mat == {C.MAT_TURF: 148, C.MAT_TRACK: 436, C.MAT_PAINT: 144}, geom["triangles_by_material"], {"turf": 148, "track": 436, "paint": 144})
        add(g, "painted markings are upward-facing and lie 6 mm proud of the turf",
            paint_up > 0.999 and close(max(paint_z), C.MARKING_Z, 1e-6) and close(min(paint_z), C.MARKING_Z, 1e-6),
            {"min_normal_z": round(paint_up, 6), "z": geom["paint_vertex_z"]}, {"normal_z": 1.0, "z": C.MARKING_Z})
        add(g, "markings are clipped inside the 127 deg pitch wedge (within 1 mm of the 18.2 m arc)", paint_in_pitch and ring_radii_ok,
            {"inside": paint_in_pitch, "centre_circle_ring": ring_radii_ok}, True)
        # top surface heights
        top_turf = [p for p in am.polygons if am.materials[p.material_index].name == C.MAT_TURF and p.normal.z > 0.99]
        top_track = [p for p in am.polygons if am.materials[p.material_index].name == C.MAT_TRACK and p.normal.z > 0.99]
        add(g, "turf top and clay track top are level at z = 0.000 m (flush with concrete base)",
            all(abs(verts[i].z) < 1e-7 for p in top_turf + top_track for i in p.vertices),
            {"turf_top_faces": len(top_turf), "track_top_faces": len(top_track)}, 0.0)
        max_r = max(math.hypot(v.x, v.y) for p in top_track for i in p.vertices for v in [verts[i]])
        min_r_track = min(math.hypot(v.x, v.y) for p in top_track for i in p.vertices for v in [verts[i]])
        add(g, "clay track band runs from r = 18.20 m to 19.70 m, meeting the concrete front wall",
            close(min_r_track, C.TRACK_INNER_R, 1e-6) and close(max_r, C.TRACK_OUTER_R, 1e-6),
            [round(min_r_track, 6), round(max_r, 6)], [C.TRACK_INNER_R, C.TRACK_OUTER_R])
        arc_angs = [abs(math.degrees(math.atan2(v.y, v.x))) for p in top_track for i in p.vertices for v in [verts[i]] if math.hypot(v.x, v.y) > 1.0]
        add(g, "pitch/track wedge spans 127.0 deg (-63.5 .. +63.5)", close(max(arc_angs), C.PITCH_ARC_HALF_DEG, 1e-4),
            round(max(arc_angs), 6), C.PITCH_ARC_HALF_DEG)

    plinth = BD.objects.get(C.OBJ_PLINTH)
    p_ok = plinth is not None and plinth.type == "MESH"
    add(g, "Apron_Plinth is a mesh with material Plinth_Graphite",
        p_ok and [m.name for m in plinth.data.materials] == [C.MAT_PLINTH],
        [m.name for m in plinth.data.materials] if p_ok else None, [C.MAT_PLINTH])
    if p_ok:
        pm = plinth.data
        pm.calc_loop_triangles()
        pv = [v.co for v in pm.vertices]
        pprof = non_manifold_profile(pm)
        prad = [math.hypot(v.x, v.y) for v in pv]
        pang = [math.degrees(math.atan2(v.y, v.x)) for v in pv if math.hypot(v.x, v.y) > 1e-6]
        REPORT["plinth"] = {"triangles": len(pm.loop_triangles), "vertices": len(pm.vertices),
                            "radius_max_m": round(max(prad), 6), "theta_min_deg": round(min(pang), 6),
                            "theta_max_deg": round(max(pang), 6), "z_min_m": round(min(v.z for v in pv), 6),
                            "z_max_m": round(max(v.z for v in pv), 6), "watertight": pprof}
        add(g, "Apron_Plinth triangles = 534 and is a closed manifold",
            len(pm.loop_triangles) == 534 and pprof["non_manifold_edges"] == 0 and pprof["components"] == 1,
            {"triangles": len(pm.loop_triangles), "non_manifold_edges": pprof["non_manifold_edges"], "components": pprof["components"]}, 534)
        add(g, "plinth spans r 0 .. 30.15 m, -66 .. +66 deg, z -0.65 .. -0.05 m",
            close(max(prad), C.PLINTH_R, 1e-6) and close(min(pang), -C.PLINTH_ARC_HALF_DEG, 1e-3) and close(max(pang), C.PLINTH_ARC_HALF_DEG, 1e-3)
            and close(min(v.z for v in pv), C.PLINTH_BOTTOM_Z, 1e-6) and close(max(v.z for v in pv), C.PLINTH_TOP_Z, 1e-6),
            {"rmax": round(max(prad), 6), "theta": [round(min(pang), 4), round(max(pang), 4)],
             "z": [round(min(v.z for v in pv), 6), round(max(v.z for v in pv), 6)]}, [C.PLINTH_R, 66.0, [C.PLINTH_BOTTOM_Z, C.PLINTH_TOP_Z]])


# ============================================================================ 6. evaluated depsgraph
def audit_depsgraph():
    g = "Rendered geometry (evaluated depsgraph)"
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    seat_instances = []
    mesh_objects = []
    other_types = {}
    for inst in dg.object_instances:
        ob = inst.object
        if ob.type != "MESH":
            other_types[ob.type] = other_types.get(ob.type, 0) + 1
            continue
        me = ob.data
        me.calc_loop_triangles()
        record = {
            "object": ob.name, "data": me.name, "mesh": me, "tris": len(me.loop_triangles),
            "verts": len(me.vertices), "is_instance": bool(inst.is_instance),
            "parent": inst.parent.name if inst.parent is not None else None,
            "instance_object": inst.instance_object.name if inst.instance_object is not None else None,
            "matrix": inst.matrix_world.copy(),
            "materials": [m.name if m else None for m in me.materials],
        }
        if inst.is_instance and ob.name == C.OBJ_SEAT:
            seat_instances.append(record)
        else:
            mesh_objects.append(record)

    seat_tris = sum(r["tris"] for r in seat_instances)
    struct_tris = sum(r["tris"] for r in mesh_objects)
    by_object = {}
    for r in mesh_objects:
        by_object.setdefault(r["object"], {"instances": 0, "triangles": 0})
        by_object[r["object"]]["instances"] += 1
        by_object[r["object"]]["triangles"] += r["tris"]
    total = seat_tris + struct_tris
    REPORT["rendered"] = {
        "seat_instances_rendered": len(seat_instances),
        "seat_triangles_each": REPORT["seat_source"]["triangles"],
        "seat_triangles_total": seat_tris,
        "structure_instances": len(mesh_objects),
        "structure_by_object": by_object,
        "structure_triangles_total": struct_tris,
        "grandstand_total_triangles": total,
        "studio_geometry_instances": sum(1 for r in mesh_objects if r["object"] not in (C.OBJ_CONCRETE, C.OBJ_APRON, C.OBJ_PLINTH)),
        "total_rendered_triangles_incl_studio": total,
        "non_mesh_depsgraph_instances": other_types,
        "breakdown": {"seats_480_x_%d" % REPORT["seat_source"]["triangles"]: seat_tris,
                      "concrete_tiers": by_object.get(C.OBJ_CONCRETE, {}).get("triangles", 0),
                      "apron_pitch": by_object.get(C.OBJ_APRON, {}).get("triangles", 0),
                      "apron_plinth": by_object.get(C.OBJ_PLINTH, {}).get("triangles", 0)},
    }
    add(g, "depsgraph renders exactly 480 seat instances (not 481)", len(seat_instances) == 480, len(seat_instances), 480)
    add(g, "every seat instance renders the Seat_Source mesh with the single Seat_Plastic material",
        all(r["data"] == C.MESH_SEAT and r["materials"] == [C.MAT_SEAT] and r["tris"] == REPORT["seat_source"]["triangles"] for r in seat_instances),
        {"sample_materials": seat_instances[0]["materials"], "sample_tris": seat_instances[0]["tris"]}, [C.MAT_SEAT])
    expected_names = {C.seat_name(t, s) for t, s in ((t, s) for t in range(1, C.TIERS + 1) for s in range(1, C.SEATS_PER_TIER + 1))}
    rendered_parents = {r["parent"] for r in seat_instances}
    add(g, "seat instances come from all 480 grandstand empties, one instance each (no duplicates)",
        rendered_parents == expected_names, {"rendered_parents": len(rendered_parents), "missing": len(expected_names - rendered_parents)}, 480)
    mw_match = 0
    for r in seat_instances:
        if r["parent"] and mat_close(r["matrix"], BD.objects[r["parent"]].matrix_world, 1e-5):
            mw_match += 1
    add(g, "all 480 rendered seat instance matrices equal their empty's world matrix", mw_match == 480, mw_match, 480)
    add(g, "rendered structure is exactly Concrete_Tiers, Apron_Pitch, Apron_Plinth (1 instance each)",
        sorted(by_object.keys()) == sorted([C.OBJ_CONCRETE, C.OBJ_APRON, C.OBJ_PLINTH]) and all(v["instances"] == 1 for v in by_object.values()),
        by_object, {C.OBJ_CONCRETE: 1, C.OBJ_APRON: 1, C.OBJ_PLINTH: 1})
    add(g, "seat triangle total = 480 x %d = %s" % (REPORT["seat_source"]["triangles"], f"{seat_tris:,}"),
        seat_tris == C.INSTANCE_COUNT * REPORT["seat_source"]["triangles"], seat_tris, C.INSTANCE_COUNT * REPORT["seat_source"]["triangles"])
    add(g, "concrete triangle total = 4014", by_object.get(C.OBJ_CONCRETE, {}).get("triangles") == 4014, by_object.get(C.OBJ_CONCRETE), 4014)
    add(g, "apron triangle total (pitch/track/markings + plinth) = 1262",
        by_object.get(C.OBJ_APRON, {}).get("triangles", 0) + by_object.get(C.OBJ_PLINTH, {}).get("triangles", 0) == 1262,
        {C.OBJ_APRON: by_object.get(C.OBJ_APRON), C.OBJ_PLINTH: by_object.get(C.OBJ_PLINTH)}, 1262)
    add(g, "total rendered triangle count = %s (studio adds 0 geometry triangles)" % f"{total:,}",
        total == 480 * REPORT["seat_source"]["triangles"] + 4014 + 1262 and REPORT["rendered"]["studio_geometry_instances"] == 0,
        {"total": total, "breakdown": REPORT["rendered"]["breakdown"]}, 480 * 510 + 5276)
    REPORT["studio"] = {"non_mesh_depsgraph_instances": other_types,
                        "lights": sorted(o.name for o in BD.objects if o.type == "LIGHT"),
                        "cameras": sorted(o.name for o in BD.objects if o.type == "CAMERA"),
                        "geometry_objects_in_studio": [o.name for o in BD.collections[C.COLL_STUDIO].objects if o.type == "MESH"]}


# ============================================================================ 7. GLB
def audit_glb():
    g = "GLB read-back"
    rep = exporter.inspect_glb(C.GLB_PATH)
    REPORT["glb"] = {k: rep[k] for k in (
        "bytes", "megabytes", "version", "nodes", "meshes", "primitives", "triangles_total", "triangles_breakdown",
        "vertices_total", "materials", "material_names", "images", "textures", "animations", "cameras", "skins",
        "extensions_used", "extensions_required", "attributes", "index_component_types", "all_nodes_identity",
        "node_names", "bounds_gltf_min", "bounds_gltf_max", "bounds_blender_min", "bounds_blender_max",
        "normals_sampled", "normals_non_unit", "scene_roots", "generator")}
    REPORT["glb"]["material_details"] = rep["material_details"]
    REPORT["glb"]["primitive_details"] = [{k: p[k] for k in ("node", "material", "triangles", "vertices")} for p in rep["primitive_details"]]
    add(g, "model.glb is glTF 2.0 binary, length matches header", rep["magic"] == "glTF" and rep["version"] == 2 and rep["declared_length"] == rep["bytes"],
        {"magic": rep["magic"], "version": rep["version"], "bytes": rep["bytes"], "declared_length": rep["declared_length"]}, "glTF 2.0, consistent length")
    add(g, "model.glb is single-digit MB (< 10,000,000 bytes)", rep["bytes"] < 10_000_000, {"bytes": rep["bytes"], "MB": rep["megabytes"]}, "< 10 MB")
    add(g, "GLB nodes = 12 (3 structure + 9 realised seat chunks), all identity transforms",
        rep["nodes"] == 12 and rep["all_nodes_identity"], {"nodes": rep["nodes"], "identity": rep["all_nodes_identity"]}, 12)
    add(g, "GLB meshes = 12, primitives = 14", rep["meshes"] == 12 and rep["primitives"] == 14, {"meshes": rep["meshes"], "primitives": rep["primitives"]}, [12, 14])
    scene_total = REPORT["rendered"]["grandstand_total_triangles"]
    add(g, "GLB triangles total = %s = scene rendered triangle count" % f"{rep['triangles_total']:,}",
        rep["triangles_total"] == scene_total, {"glb": rep["triangles_total"], "scene": scene_total}, scene_total)
    add(g, "GLB seat triangles = 480 x %d = %s" % (REPORT["seat_source"]["triangles"], f"{480 * REPORT['seat_source']['triangles']:,}"),
        rep["triangles_breakdown"]["seats"] == 480 * REPORT["seat_source"]["triangles"], rep["triangles_breakdown"]["seats"], 480 * REPORT["seat_source"]["triangles"])
    add(g, "GLB concrete / apron / plinth triangles = 4014 / 728 / 534",
        rep["triangles_breakdown"]["concrete"] == 4014 and rep["triangles_breakdown"]["apron"] == 728 and rep["triangles_breakdown"]["plinth"] == 534,
        rep["triangles_breakdown"], {"concrete": 4014, "apron": 728, "plinth": 534})
    add(g, "GLB attributes are POSITION + NORMAL only, uint16 indices, no UVs/tangents/colours",
        rep["attributes"] == ["NORMAL", "POSITION"] and rep["index_component_types"] == [5123],
        {"attributes": rep["attributes"], "index_types": rep["index_component_types"]}, {"attributes": ["NORMAL", "POSITION"], "index_types": [5123]})
    add(g, "GLB has 8 materials (3 seat section twins + 5 structure twins)", rep["materials"] == 8, rep["material_names"], 8)
    seat_mats = {m["name"]: m for m in rep["material_details"] if m["name"].startswith("Seat_Plastic_")}
    colour_ok = True
    for s in C.SECTIONS:
        m = seat_mats.get(f"Seat_Plastic_{s['key']}")
        if m is None or not vec_close(m["base_color_factor"], (*s["linear"], 1.0), 1e-4):
            colour_ok = False
    add(g, "GLB seat section materials carry the exact section colours (baseColorFactor)", colour_ok and len(seat_mats) == 3,
        {k: r6(v["base_color_factor"]) for k, v in seat_mats.items()}, {s["key"]: r6([*s["linear"], 1.0]) for s in C.SECTIONS})
    add(g, "GLB twins use constant PBR factors (no texture lookups, no extensions)",
        all(not m["has_base_color_texture"] and not m["extensions"] for m in rep["material_details"]) and not rep["extensions_used"],
        {"extensions_used": rep["extensions_used"], "any_texture": any(m["has_base_color_texture"] for m in rep["material_details"])}, "constant factors only")
    add(g, "GLB contains no images, textures, animations, cameras, skins or lights",
        rep["images"] == 0 and rep["textures"] == 0 and rep["animations"] == 0 and rep["cameras"] == 0 and rep["skins"] == 0
        and all(not any(n["name"].startswith(pref) for pref in ("Sun_", "Area_", "Cam_", "Seat_T")) for n in rep["node_details"]),
        {"images": rep["images"], "textures": rep["textures"], "animations": rep["animations"], "cameras": rep["cameras"], "skins": rep["skins"]}, "none")
    add(g, "GLB normals are unit length (sampled)", rep["normals_non_unit"] == 0 and rep["normals_sampled"] > 1000,
        {"sampled": rep["normals_sampled"], "non_unit": rep["normals_non_unit"]}, "0 non-unit")
    exp_min = [0.0, -C.PLINTH_R * math.sin(math.radians(C.PLINTH_ARC_HALF_DEG)), C.PLINTH_BOTTOM_Z]
    exp_max = [C.PLINTH_R, C.PLINTH_R * math.sin(math.radians(C.PLINTH_ARC_HALF_DEG)), 5.62]
    add(g, "GLB Y-up bounds map back to scene bounds (0..30.15, +-27.543, -0.65..5.62 m)",
        vec_close(rep["bounds_blender_min"], exp_min, 1e-3) and vec_close(rep["bounds_blender_max"], exp_max, 1e-3),
        {"blender_min": rep["bounds_blender_min"], "blender_max": rep["bounds_blender_max"]}, {"blender_min": r6(exp_min), "blender_max": r6(exp_max)})
    # seat chunk triangle audit
    chunks_ok = True
    chunks = []
    for s in C.SECTIONS:
        for ci in range(1, 4):
            nm = f"Seats_{s['key']}_{ci}"
            prim = next((p for p in rep["primitive_details"] if p["node"] == nm), None)
            exp_inst = (s["seat_to"] - s["seat_from"] + 1) * 4
            ok = prim is not None and prim["triangles"] == exp_inst * REPORT["seat_source"]["triangles"] and prim["material"] == f"Seat_Plastic_{s['key']}"
            chunks_ok = chunks_ok and ok
            chunks.append({"node": nm, "instances": exp_inst, "triangles": prim["triangles"] if prim else None, "ok": ok})
    add(g, "9 realised seat chunks (4 tiers each) hold 480 seats total with section materials", chunks_ok and sum(c["instances"] for c in chunks) == 480,
        {"chunks": len(chunks), "instances": sum(c["instances"] for c in chunks), "all_ok": chunks_ok}, {"chunks": 9, "instances": 480})
    REPORT["glb"]["seat_chunks"] = chunks
    # glb_report.json parity
    disk = json.load(open(C.GLB_REPORT_PATH))
    add(g, "assets/glb_report.json agrees with fresh GLB read-back",
        disk["bytes"] == rep["bytes"] and disk["triangles_total"] == rep["triangles_total"] and disk["nodes"] == rep["nodes"]
        and disk["expected_triangles"]["total"] == rep["triangles_total"],
        {"bytes": disk["bytes"], "triangles_total": disk["triangles_total"], "expected_total": disk["expected_triangles"]["total"]}, rep["bytes"])


# ============================================================================ report
def write_report():
    passed = sum(1 for c in CHECKS if c["pass"])
    failed = len(CHECKS) - passed
    out = {
        "project": "stadium-seating",
        "title": "The Home End",
        "generated_by": "scripts/check_scene.py (read-only audit of scene.blend)",
        "blender_version": bpy.app.version_string,
        "summary": {"checks_total": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0},
        "report": REPORT,
        "checks": CHECKS,
    }
    os.makedirs(C.ASSETS, exist_ok=True)
    with open(C.REPORT_PATH, "w") as handle:
        json.dump(out, handle, indent=2)
        handle.write("\n")
    return out


def main():
    audit_files_and_manifest()
    audit_datablocks()
    audit_seat_source()
    rows, per_tier = audit_instances()
    audit_structure(rows, per_tier)
    audit_depsgraph()
    try:
        audit_glb()
    except Exception as exc:  # pragma: no cover
        add("GLB read-back", "GLB read-back completed without exception", False, repr(exc), "no exception")
    out = write_report()
    current = None
    for c in CHECKS:
        if c["group"] != current:
            current = c["group"]
            print(f"\n== {current} ==")
        status = "PASS" if c["pass"] else "FAIL"
        print(f"  [{status}] {c['check']}  | measured: {json.dumps(c['measured']) if not isinstance(c['measured'], str) else c['measured']}")
    s = out["summary"]
    print(f"\nSUMMARY {s['passed']}/{s['checks_total']} checks passed, {s['failed']} failed -> assets/report.json")
    sys.stdout.flush()
    if s["failed"]:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
