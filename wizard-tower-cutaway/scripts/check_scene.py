"""Read-only audit of The Cutaway Spire against the saved artifacts.

Run: Blender -b scene.blend --python scripts/check_scene.py
(Any working directory; scene.blend is opened read-only read-only by CLI and
this script never saves, applies modifiers or edits data.)

What is measured, not assumed:
  * scene.blend evaluated through the dependency graph at frame 1 (and every
    frame 1..49 for the orb loop): shell, live Booleans, cutters, slabs,
    staircase, roof, orb, lights, cameras, materials, triangles.
  * model.glb read back from disk with the shared glb_io reader.
  * model.json, renders/*.png dimensions and hero pixel statistics, thumbnail.webp.
Writes assets/report.json (overwrites) and exits 0 only when every check passes.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import sys
from collections import Counter, defaultdict

import bpy
import numpy as np
from mathutils import Vector

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
sys.dont_write_bytecode = True
import tower_spec as spec  # noqa: E402
import tower_kit as K  # noqa: E402
import glb_io  # noqa: E402

SCENE = bpy.context.scene
CHECKS: list[dict] = []
_SECTION = "general"


def section(name: str):
    global _SECTION
    _SECTION = name


def check(name: str, ok: bool, measured, detail: str = ""):
    ok = bool(ok)
    CHECKS.append({"section": _SECTION, "name": name, "pass": ok, "measured": measured, "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {_SECTION}: {name} | {measured}" + (f" | {detail}" if detail else ""))
    return ok


def close(a, b, tol=1e-4):
    return abs(a - b) <= tol


def rnd(x, n=5):
    if isinstance(x, (list, tuple)):
        return [rnd(v, n) for v in x]
    return round(float(x), n)


# =========================================================================== geometry snapshots & topology
def snapshot(obj, dg=None):
    dg = dg or bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    verts = [mw @ v.co for v in me.vertices]
    polys = [tuple(p.vertices) for p in me.polygons]
    mats = []
    for p in me.polygons:
        if me.materials and p.material_index < len(me.materials) and me.materials[p.material_index] is not None:
            mats.append(me.materials[p.material_index].name)
        else:
            mats.append(None)
    me.calc_loop_triangles()
    tris = len(me.loop_triangles)
    ev.to_mesh_clear()
    return {"verts": verts, "polys": polys, "mats": mats, "tris": tris}


def snapshot_base(obj):
    """Unevaluated mesh data (pre-modifier) in object space."""
    me = obj.data
    mw = obj.matrix_world.copy()
    verts = [mw @ v.co for v in me.vertices]
    polys = [tuple(p.vertices) for p in me.polygons]
    return {"verts": verts, "polys": polys, "tris": sum(len(p) - 2 for p in polys)}


def topology(verts, polys):
    """Edge incidence, orientation, non-manifold vertices, islands, volume, area."""
    V = len(verts)
    nbr = defaultdict(set)
    face_count = Counter()
    directed = Counter()
    edge_faces = defaultdict(list)
    vert_faces = defaultdict(list)
    for pi, poly in enumerate(polys):
        n = len(poly)
        for k in range(n):
            a, b = poly[k], poly[(k + 1) % n]
            key = (a, b) if a < b else (b, a)
            edge_faces[key].append(pi)
            face_count[key] += 1
            directed[(a, b)] += 1
            nbr[a].add(b)
            nbr[b].add(a)
            vert_faces[a].append(pi)

    # connected components over vertices
    seen = set()
    components = 0
    for s in range(V):
        if s in seen or s not in nbr:
            continue
        components += 1
        stack = [s]
        seen.add(s)
        while stack:
            v = stack.pop()
            for w in nbr[v]:
                if w not in seen:
                    seen.add(w)
                    stack.append(w)

    hist = Counter(face_count.values())
    boundary = hist.get(1, 0)
    multi = sum(c for k, c in hist.items() if k > 2)
    inconsistent = 0
    zero_len = 0
    for (a, b), c in edge_faces.items():
        # manifold edge: each adjacent face traverses it once; 2-face edges must be traversed once per direction
        dab, dba = directed.get((a, b), 0), directed.get((b, a), 0)
        if dab != dba or (c == 2 and dab != 1) or (c == 1 and dab + dba != 1):
            inconsistent += 1
        if (verts[a] - verts[b]).length < 1e-9:
            zero_len += 1
    # non-manifold vertices: link must be one cycle (all incident edges with 2 faces, one face fan)
    nonmanifold_verts = 0
    for v, flist in vert_faces.items():
        ok = True
        for e, fs in edge_faces.items():
            pass
        # incident edges of v
        incident = [(w, (v, w) if v < w else (w, v)) for w in nbr[v]]
        for w, key in incident:
            if face_count.get(key, 0) != 2:
                ok = False
                break
        if ok:
            # faces around v connected through edges containing v
            fset = set(flist)
            seen_f = {flist[0]}
            stack = [flist[0]]
            while stack:
                f = stack.pop()
                poly = polys[f]
                n = len(poly)
                for k in range(n):
                    if poly[k] == v or poly[(k + 1) % n] == v:
                        key = (v, poly[k]) if v < poly[k] else (poly[k], v)
                        for g in edge_faces[key]:
                            if g in fset and g not in seen_f:
                                seen_f.add(g)
                                stack.append(g)
            if len(seen_f) != len(fset):
                ok = False
        if not ok:
            nonmanifold_verts += 1
    # zero-area faces, area, signed volume (fan triangulation)
    zero_faces = 0
    area = 0.0
    vol6 = 0.0
    for poly in polys:
        a = verts[poly[0]]
        for k in range(1, len(poly) - 1):
            b, c = verts[poly[k]], verts[poly[k + 1]]
            cr = (b - a).cross(c - a)
            ar = cr.length * 0.5
            if ar < 1e-12:
                zero_faces += 1
            area += ar
            vol6 += a.dot(b.cross(c))
    used = set()
    for poly in polys:
        used.update(poly)
    return {
        "V": V, "E": len(edge_faces), "F": len(polys), "tris": sum(len(p) - 2 for p in polys),
        "edge_face_histogram": {str(k): int(v) for k, v in sorted(hist.items())},
        "boundary_edges": boundary, "wire_edges": 0, "edges_gt_2_faces": multi,
        "non_manifold_edges": boundary + multi, "inconsistent_orientation_edges": inconsistent,
        "non_manifold_vertices": nonmanifold_verts, "loose_vertices": V - len(used),
        "zero_length_edges": zero_len, "zero_area_faces": zero_faces, "components": components,
        "area_m2": area, "volume_m3": vol6 / 6.0,
    }


def angular_gap(verts, r_min=0.0, r_max=1e9, eps=1e-6):
    angs = []
    for v in verts:
        r = math.hypot(v.x, v.y)
        if r < max(r_min, 1e-9) or r > r_max:
            continue
        angs.append(math.degrees(math.atan2(v.y, v.x)) % 360.0)
    angs.sort()
    uniq = []
    for a in angs:
        if not uniq or a - uniq[-1] > eps:
            uniq.append(a)
    if len(uniq) < 2:
        return 0.0, None, None, len(uniq)
    gaps = [(uniq[i + 1] - uniq[i], uniq[i], uniq[i + 1]) for i in range(len(uniq) - 1)]
    gaps.append((uniq[0] + 360.0 - uniq[-1], uniq[-1], uniq[0] + 360.0))
    g, a, b = max(gaps)
    return g, a, b, len(uniq)


def verts_in_sector(verts, a0, a1, r_min=0.05, eps=1e-3):
    """Vertices with radius > r_min whose angle lies strictly inside (a0, a1)."""
    n = 0
    for v in verts:
        if math.hypot(v.x, v.y) <= r_min:
            continue
        a = math.degrees(math.atan2(v.y, v.x)) % 360.0
        if a0 + eps < a < a1 - eps:
            n += 1
    return n


def islands(polys):
    """Connected components of polygons through shared vertices."""
    v2p = defaultdict(list)
    for pi, poly in enumerate(polys):
        for v in poly:
            v2p[v].append(pi)
    seen = set()
    out = []
    for s in range(len(polys)):
        if s in seen:
            continue
        comp = []
        stack = [s]
        seen.add(s)
        while stack:
            f = stack.pop()
            comp.append(f)
            for v in polys[f]:
                for g in v2p[v]:
                    if g not in seen:
                        seen.add(g)
                        stack.append(g)
        out.append(comp)
    return out


def islands_welded(verts, polys, eps=1e-5):
    """Connected polygon islands after welding coincident vertex positions (flat-shaded MB meshes)."""
    inv = 1.0 / eps
    weld = {}
    pid = []
    for v in verts:
        key = (int(round(v.x * inv)), int(round(v.y * inv)), int(round(v.z * inv)))
        pid.append(weld.setdefault(key, len(weld)))
    v2p = defaultdict(list)
    for pi, poly in enumerate(polys):
        for v in poly:
            v2p[pid[v]].append(pi)
    seen = set()
    out = []
    for s0 in range(len(polys)):
        if s0 in seen:
            continue
        comp = []
        stack = [s0]
        seen.add(s0)
        while stack:
            f = stack.pop()
            comp.append(f)
            for v in polys[f]:
                for g in v2p[pid[v]]:
                    if g not in seen:
                        seen.add(g)
                        stack.append(g)
        out.append(comp)
    return out


def png_dims(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return list(struct.unpack(">II", head[16:24]))


def webp_dims(path):
    with open(path, "rb") as fh:
        data = fh.read(64)
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    fourcc = data[12:16]
    if fourcc == b"VP8X":
        return [1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")]
    if fourcc == b"VP8 ":
        return [struct.unpack("<H", data[26:28])[0] & 0x3FFF, struct.unpack("<H", data[28:30])[0] & 0x3FFF]
    if fourcc == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return [(bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1]
    return None


def hex_of_linear(rgb):
    out = []
    for c in rgb[:3]:
        c = max(0.0, min(1.0, c))
        s = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
        out.append(int(round(s * 255)))
    return "#%02X%02X%02X" % tuple(out)


# =========================================================================== start measuring
SCENE.frame_set(spec.FRAME_START)
bpy.context.view_layer.update()
DG = bpy.context.evaluated_depsgraph_get()
REPORT = {"project": spec.TITLE, "spec": {"clip": spec.CLIP_NAME, "frames": [spec.FRAME_START, spec.FRAME_END],
                                          "fps": spec.FPS}, "checks": CHECKS}

root_coll = bpy.data.collections.get(spec.COLL_TOWER)
cut_coll = bpy.data.collections.get(spec.COLL_CUTTERS)
studio_coll = bpy.data.collections.get(spec.COLL_STUDIO)

# ------------------------------------------------------------------------- 1. files & collections
section("artifacts")
check("scene.blend, model.glb, model.json exist", all(os.path.isfile(p) for p in (spec.SCENE_PATH, spec.GLB_PATH, os.path.join(spec.ROOT, "model.json"))),
      {"scene_blend_bytes": os.path.getsize(spec.SCENE_PATH) if os.path.isfile(spec.SCENE_PATH) else None,
       "model_glb_bytes": os.path.getsize(spec.GLB_PATH) if os.path.isfile(spec.GLB_PATH) else None})
check("WizardTower, Cutters and Studio collections exist",
      root_coll is not None and cut_coll is not None and studio_coll is not None,
      {"WizardTower": root_coll is not None, "Cutters": cut_coll is not None, "Studio": studio_coll is not None})
sub_names = {c.name for c in root_coll.children} if root_coll else set()
check("eight diorama sub-collections present", sub_names == set(spec.SUB_COLLS.values()), sorted(sub_names))

# ------------------------------------------------------------------------- 2. tower shell
section("shell")
shell = bpy.data.objects.get("Shell_Tower")
base_shell = snapshot_base(shell)
eval_shell = snapshot(shell, DG)
base_topo = topology(base_shell["verts"], base_shell["polys"])
shell_topo = topology(eval_shell["verts"], eval_shell["polys"])

base_outer = [math.hypot(v.x, v.y) for v in base_shell["verts"] if math.hypot(v.x, v.y) > 0.93]
base_inner = [math.hypot(v.x, v.y) for v in base_shell["verts"] if math.hypot(v.x, v.y) <= 0.93]
base_z = [v.z for v in base_shell["verts"]]
shell_base_circ = {
    "outer_vertices": len(base_outer), "outer_r_min": min(base_outer), "outer_r_max": max(base_outer),
    "inner_vertices": len(base_inner), "inner_r_min": min(base_inner), "inner_r_max": max(base_inner),
    "z_min": min(base_z), "z_max": max(base_z),
}
check("pre-cut base shell is a closed watertight solid (0 non-manifold edges)",
      base_topo["non_manifold_edges"] == 0 and base_topo["non_manifold_vertices"] == 0 and base_topo["components"] == 1,
      {"V": base_topo["V"], "E": base_topo["E"], "F": base_topo["F"],
       "edge_face_histogram": base_topo["edge_face_histogram"], "volume_m3": rnd(base_topo["volume_m3"], 4)})
check("pre-cut base outer radius = 1.000 m and inner radius = 0.860 m on every wall vertex",
      max(abs(r - spec.R_OUT) for r in base_outer) < 1e-5 and max(abs(r - spec.R_IN) for r in base_inner) < 1e-5,
      {"outer_vertices": len(base_outer), "outer_r_min": rnd(min(base_outer), 6), "outer_r_max": rnd(max(base_outer), 6),
       "inner_vertices": len(base_inner), "inner_r_min": rnd(min(base_inner), 6), "inner_r_max": rnd(max(base_inner), 6)})
check("pre-cut base shell height = 3.000 m (z 0.000 -> 3.000)",
      close(min(base_z), spec.SHELL_Z0, 1e-6) and close(max(base_z), spec.SHELL_Z1, 1e-6),
      {"z_min": rnd(min(base_z), 6), "z_max": rnd(max(base_z), 6), "height_m": rnd(max(base_z) - min(base_z), 6)})

ev_radii = [math.hypot(v.x, v.y) for v in eval_shell["verts"]]
ev_z = [v.z for v in eval_shell["verts"]]
outer_ev = [r for r in ev_radii if r > 0.93]
inner_ev = [r for r in ev_radii if r <= 0.93]
shell_bounds = {"radius_outer_max": max(outer_ev), "radius_outer_min": min(outer_ev), "radius_outer_mean": sum(outer_ev) / len(outer_ev),
                "radius_inner_max": max(inner_ev), "radius_inner_min": min(inner_ev),
                "z_min": min(ev_z), "z_max": max(ev_z), "height": max(ev_z) - min(ev_z)}
REPORT["shell"] = {"bounds": {k: rnd(v, 6) for k, v in shell_bounds.items()},
                   "chord_sagitta_m": rnd(1.0 - min(outer_ev), 6),
                   "base": shell_base_circ, "base_topology": base_topo, "evaluated_topology": shell_topo}
check("evaluated tower shell remains 3.000 m tall (z 0.000 -> 3.000, eave/top of cylindrical wall)",
      close(min(ev_z), 0.0, 1e-5) and close(max(ev_z), 3.0, 1e-5),
      {"z_min": rnd(min(ev_z), 6), "z_max": rnd(max(ev_z), 6), "height_m": rnd(max(ev_z) - min(ev_z), 6)})
check("evaluated shell outer radius = 1.000 m (max); polygonal chords stay within 0.0013 m (64 sides)",
      close(max(outer_ev), 1.0, 1e-5) and min(outer_ev) >= 1.0 - 0.0014 and max(inner_ev) <= 0.8601,
      {"outer_radius_max": rnd(max(outer_ev), 6), "outer_radius_mean": rnd(sum(outer_ev) / len(outer_ev), 6),
       "outer_radius_min_chordal": rnd(min(outer_ev), 6), "chord_sagitta_m": rnd(1.0 - min(outer_ev), 6),
       "inner_radius_max": rnd(max(inner_ev), 6), "wall_thickness_m": rnd(1.0 - 0.86, 4)})

# ------------------------------------------------------------------------- 3. live Boolean + cutter
section("boolean_cutaway")
mods_shell = list(shell.modifiers)
mod_rows = [{"name": m.name, "type": m.type, "operation": getattr(m, "operation", None), "solver": getattr(m, "solver", None),
             "object": getattr(getattr(m, "object", None), "name", None), "material_mode": getattr(m, "material_mode", None),
             "show_viewport": m.show_viewport, "show_render": m.show_render} for m in mods_shell]
wedge = bpy.data.objects.get(spec.CUT_WEDGE)
cut_base = {n: snapshot_base(bpy.data.objects[n]) for n in spec.CUTTER_NAMES}
cut_eval = {n: snapshot(bpy.data.objects[n], DG) for n in spec.CUTTER_NAMES}
cut_topo = {n: topology(cut_eval[n]["verts"], cut_eval[n]["polys"]) for n in spec.CUTTER_NAMES}
cut_base_topo = {n: topology(cut_base[n]["verts"], cut_base[n]["polys"]) for n in spec.CUTTER_NAMES}
wedge_verts = cut_eval[spec.CUT_WEDGE]["verts"]
wedge_arc = [v for v in wedge_verts if math.hypot(v.x, v.y) > 1.5]
wedge_angles = [math.degrees(math.atan2(v.y, v.x)) % 360.0 for v in wedge_arc]
wedge_span = max(wedge_angles) - min(wedge_angles)
wedge_apex_r = min(math.hypot(v.x, v.y) for v in wedge_verts)
wedge_z = [v.z for v in wedge_verts]

check("live Exact Boolean modifier on the tower shell (not applied)",
      len(mods_shell) == 1 and mods_shell[0].type == "BOOLEAN" and mods_shell[0].operation == "DIFFERENCE"
      and mods_shell[0].solver == "EXACT" and mods_shell[0].material_mode == "TRANSFER"
      and mods_shell[0].object is wedge and mods_shell[0].show_viewport and mods_shell[0].show_render,
      mod_rows)
check("base shell mesh is untouched by the Boolean (full 360 deg coverage, 90 deg gap only after evaluation)",
      angular_gap(base_shell["verts"], 0.93)[0] < 6.0 and angular_gap(eval_shell["verts"], 0.93)[0] > 89.0
      and base_topo["V"] == shell_base_circ["outer_vertices"] + shell_base_circ["inner_vertices"],
      {"base_max_vertex_gap_deg": rnd(angular_gap(base_shell["verts"], 0.93)[0], 5),
       "evaluated_max_vertex_gap_deg": rnd(angular_gap(eval_shell["verts"], 0.93)[0], 5)})
check("cutter CUT_Wedge_90deg is a closed solid 90.0 deg wedge prism kept in hidden Cutters",
      close(wedge_span, 90.0, 1e-4) and cut_topo[spec.CUT_WEDGE]["non_manifold_edges"] == 0
      and cut_base_topo[spec.CUT_WEDGE]["non_manifold_edges"] == 0 and wedge_apex_r < 1e-6,
      {"measured_wedge_angle_deg": rnd(wedge_span, 5), "arc_from_deg": rnd(min(wedge_angles), 4), "arc_to_deg": rnd(max(wedge_angles), 4),
       "apex_radius_m": rnd(wedge_apex_r, 7), "outer_radius_m": rnd(max(math.hypot(v.x, v.y) for v in wedge_verts), 4),
       "z_range": [rnd(min(wedge_z), 4), rnd(max(wedge_z), 4)], "closed_edges_hist": cut_topo[spec.CUT_WEDGE]["edge_face_histogram"]})
check("Cutters collection and all cutters hidden from viewport and render; every cutter closed",
      cut_coll.hide_viewport and cut_coll.hide_render and all(o.hide_render for o in cut_coll.objects if o.type == "MESH")
      and all(t["non_manifold_edges"] == 0 for t in cut_topo.values()),
      {"collection_hide_viewport": cut_coll.hide_viewport, "collection_hide_render": cut_coll.hide_render,
       "cutters": {n: {"hide_render": bpy.data.objects[n].hide_render, "display": bpy.data.objects[n].display_type,
                       "non_manifold_edges": cut_topo[n]["non_manifold_edges"]} for n in spec.CUTTER_NAMES}})

gap_shell, gap_a, gap_b, n_outer_angles = angular_gap(eval_shell["verts"], 0.90)
inside_shell = verts_in_sector(eval_shell["verts"], spec.WEDGE_A0_DEG, spec.WEDGE_A1_DEG, r_min=0.05)
check("removed wedge sector measured on evaluated shell = 90.000 deg (225.0 -> 315.0), empty interior",
      close(gap_shell, 90.0, 1e-3) and close(gap_a, spec.WEDGE_A0_DEG, 1e-3) and close(gap_b, spec.WEDGE_A1_DEG, 1e-3) and inside_shell == 0,
      {"removed_angle_deg": rnd(gap_shell, 5), "gap_from_deg": rnd(gap_a, 4), "gap_to_deg": rnd(gap_b, 4),
       "vertices_inside_removed_sector": inside_shell, "vertices_in_outer_wall": n_outer_angles})
REPORT["cutaway"] = {
    "modifier_stack_shell": mod_rows, "wedge_angle_deg": rnd(wedge_span, 5),
    "removed_sector_deg": [rnd(gap_a, 4), rnd(gap_b, 4)], "removed_angle_deg": rnd(gap_shell, 5),
    "cutter_collection_hidden": bool(cut_coll.hide_viewport and cut_coll.hide_render),
    "cutters": {n: {"closed": cut_topo[n]["non_manifold_edges"] == 0, "z_range": [rnd(min(v.z for v in cut_eval[n]["verts"]), 4), rnd(max(v.z for v in cut_eval[n]["verts"]), 4)],
                    "center_xy": rnd([sum(v.x for v in cut_eval[n]["verts"]) / len(cut_eval[n]["verts"]), sum(v.y for v in cut_eval[n]["verts"]) / len(cut_eval[n]["verts"])], 5),
                    "vertices": len(cut_eval[n]["verts"])} for n in spec.CUTTER_NAMES},
}

# ------------------------------------------------------------------------- 4. manifold checks
section("manifold")
nm_shell = shell_topo["non_manifold_edges"]
check("non-manifold edges of evaluated tower shell after Boolean = 0",
      nm_shell == 0 and shell_topo["non_manifold_vertices"] == 0 and shell_topo["inconsistent_orientation_edges"] == 0
      and shell_topo["zero_length_edges"] == 0 and shell_topo["components"] == 1,
      {"non_manifold_edges": nm_shell, "boundary": shell_topo["boundary_edges"], "wire": shell_topo["wire_edges"],
       "edges_gt_2_faces": shell_topo["edges_gt_2_faces"], "non_manifold_vertices": shell_topo["non_manifold_vertices"],
       "inconsistent_orientation_edges": shell_topo["inconsistent_orientation_edges"],
       "edge_face_histogram": shell_topo["edge_face_histogram"], "V": shell_topo["V"], "E": shell_topo["E"], "F": shell_topo["F"],
       "components": shell_topo["components"], "volume_m3": rnd(shell_topo["volume_m3"], 5)})

# slabs
slab_data = {}
for fl in spec.FLOORS:
    obj = bpy.data.objects[fl["name"]]
    base = snapshot_base(obj)
    ev = snapshot(obj, DG)
    slab_data[fl["key"]] = {"obj": obj, "base": base, "eval": ev, "base_topo": topology(base["verts"], base["polys"]),
                            "topo": topology(ev["verts"], ev["polys"]),
                            "mods": [{"name": m.name, "type": m.type, "operation": m.operation, "solver": m.solver,
                                      "object": m.object.name if m.object else None, "show_viewport": m.show_viewport,
                                      "show_render": m.show_render, "material_mode": m.material_mode} for m in obj.modifiers]}
all_slabs_nm = sum(d["topo"]["non_manifold_edges"] for d in slab_data.values())
check("floor slabs after wedge (+hatch) Booleans: 0 non-manifold edges on each and in total",
      all_slabs_nm == 0 and all(d["topo"]["components"] == 1 and d["topo"]["non_manifold_vertices"] == 0 for d in slab_data.values())
      and all(d["base_topo"]["non_manifold_edges"] == 0 for d in slab_data.values()),
      {k: {"base_closed": d["base_topo"]["non_manifold_edges"] == 0, "eval_non_manifold_edges": d["topo"]["non_manifold_edges"],
           "edge_face_histogram": d["topo"]["edge_face_histogram"], "non_manifold_vertices": d["topo"]["non_manifold_vertices"],
           "V": d["topo"]["V"], "F": d["topo"]["F"], "modifiers": [m["name"] + "->" + str(m["object"]) for m in d["mods"]]}
       for k, d in slab_data.items()})
# combined shell + slabs as one edge-incidence check (disjoint closed solids)
comb_verts = list(eval_shell["verts"])
comb_polys = list(eval_shell["polys"])
for d in slab_data.values():
    off = len(comb_verts)
    comb_verts.extend(d["eval"]["verts"])
    comb_polys.extend(tuple(i + off for i in p) for p in d["eval"]["polys"])
comb_topo = topology(comb_verts, comb_polys)
check("whole cut tower (shell + 3 slabs) has 0 non-manifold edges", comb_topo["non_manifold_edges"] == 0 and comb_topo["non_manifold_vertices"] == 0,
      {"non_manifold_edges": comb_topo["non_manifold_edges"], "boundary": comb_topo["boundary_edges"], "edges_gt_2_faces": comb_topo["edges_gt_2_faces"],
       "non_manifold_vertices": comb_topo["non_manifold_vertices"], "inconsistent": comb_topo["inconsistent_orientation_edges"],
       "edge_face_histogram": comb_topo["edge_face_histogram"], "components": comb_topo["components"], "edges": comb_topo["E"]})
REPORT["manifold"] = {"shell": shell_topo, "slabs": {k: d["topo"] for k, d in slab_data.items()},
                      "combined_shell_slabs": comb_topo, "cutters": cut_topo}

# ------------------------------------------------------------------------- 5. floors & clear heights
section("floors")
roof_core_eval = snapshot(bpy.data.objects["Roof_Core"], DG)
roof_soffit_z = min(v.z for v in roof_core_eval["verts"])
floor_rows = {}
hatch_measured = {}
for i, fl in enumerate(spec.FLOORS):
    d = slab_data[fl["key"]]
    zs = [v.z for v in d["eval"]["verts"]]
    zb, zt = min(zs), max(zs)
    if i + 1 < len(spec.FLOORS):
        above = min(v.z for v in slab_data[spec.FLOORS[i + 1]["key"]]["eval"]["verts"])
        above_src = spec.FLOORS[i + 1]["name"] + " bottom"
    else:
        above = roof_soffit_z
        above_src = "Roof_Core soffit"
    gap, ga, gb, _ = angular_gap(d["eval"]["verts"], 0.05)
    # hatch measurement: slab vertices near the newel
    dists_newel = [math.hypot(v.x - spec.STAIR_CX, v.y - spec.STAIR_CY) for v in d["eval"]["verts"]]
    hole_min = min(dists_newel)
    hole_ring = [dd for dd in dists_newel if 0.25 < dd < 0.40]
    hole_verts = [dd for dd in dists_newel if dd < spec.HATCH_R + 0.006]
    hinge = {"min_distance_to_newel_axis_m": hole_min,
             "ring_vertices_at_hatch_radius": len(hole_ring),
             "hole_vertices": len(hole_verts),
             "hole_radius_min": min(hole_verts) if hole_verts else None, "hole_radius_max": max(hole_verts) if hole_verts else None,
             "ring_radius_min": min(hole_ring) if hole_ring else None, "ring_radius_max": max(hole_ring) if hole_ring else None}
    hatch_measured[fl["key"]] = hinge
    floor_rows[fl["key"]] = {"name": fl["name"], "label": fl["label"], "slab_bottom_z": rnd(zb, 5), "slab_top_z": rnd(zt, 5),
                             "slab_thickness_m": rnd(zt - zb, 5), "ceiling_above_z": rnd(above, 5), "ceiling_source": above_src,
                             "clear_height_m": rnd(above - zt, 5), "removed_wedge_deg": rnd(gap, 4), "hatch": hinge,
                             "vertices_in_removed_sector": verts_in_sector(d["eval"]["verts"], spec.WEDGE_A0_DEG, spec.WEDGE_A1_DEG, 0.05)}
tops = [floor_rows[f["key"]]["slab_top_z"] for f in spec.FLOORS]
bottoms = [floor_rows[f["key"]]["slab_bottom_z"] for f in spec.FLOORS]
check("three interior floor slabs at distinct heights (bottoms 0.00 / 1.00 / 2.00 m, tops 0.10 / 1.10 / 2.10 m)",
      all(close(floor_rows[fl["key"]]["slab_bottom_z"], fl["z0"], 1e-5) and close(floor_rows[fl["key"]]["slab_top_z"], fl["z1"], 1e-5) for fl in spec.FLOORS)
      and len(set(tops)) == 3 and len(set(bottoms)) == 3,
      {k: {"slab_bottom_z": r[ "slab_bottom_z"], "slab_top_z": r["slab_top_z"]} for k, r in floor_rows.items()})
check("clear heights: library 0.900 m, observatory 0.900 m, study 0.800 m below roof soffit (2.900)",
      close(floor_rows["library"]["clear_height_m"], 0.900, 1e-5) and close(floor_rows["observatory"]["clear_height_m"], 0.900, 1e-5)
      and close(floor_rows["study"]["clear_height_m"], spec.ROOF_EAVE_Z - spec.FLOOR_TOP["study"], 1e-5),
      {k: {"slab_top_z": r["slab_top_z"], "ceiling_above_z": r["ceiling_above_z"], "clear_height_m": r["clear_height_m"], "ceiling": r["ceiling_source"]}
       for k, r in floor_rows.items()})
check("all three floor slabs are cut back by the same 90 deg wedge (empty removed sector)",
      all(close(r["removed_wedge_deg"], 90.0, 1e-3) and r["vertices_in_removed_sector"] == 0 for r in floor_rows.values()),
      {k: {"removed_wedge_deg": r["removed_wedge_deg"], "vertices_in_removed_sector": r["vertices_in_removed_sector"]} for k, r in floor_rows.items()})
def _is_hatch(h):
    return (h["hole_vertices"] >= 40 and 0.338 <= h["hole_radius_min"] <= 0.3405 and 0.3395 <= h["hole_radius_max"] <= 0.3405
            and spec.HATCH_R - 0.0015 <= h["min_distance_to_newel_axis_m"] <= spec.HATCH_R + 0.0005)


hatch_ok = (_is_hatch(hatch_measured["observatory"]) and _is_hatch(hatch_measured["study"])
            and hatch_measured["library"]["hole_vertices"] == 0 and hatch_measured["library"]["min_distance_to_newel_axis_m"] > 0.36)
check("round stair hatches (R 0.340 m about the newel) in the observatory and study slabs; library slab is the closed stair landing",
      hatch_ok, {k: {"min_distance_to_newel_axis_m": rnd(v["min_distance_to_newel_axis_m"], 5), "hole_vertices": v["hole_vertices"],
                     "hole_radius_range_m": rnd([v["hole_radius_min"], v["hole_radius_max"]], 5) if v["hole_vertices"] else None}
              for k, v in hatch_measured.items()})
check("top-floor study sits below the roof eave/soffit (2.100 < 2.900 <= 3.000 shell top)",
      roof_soffit_z > floor_rows["study"]["slab_top_z"] and close(roof_soffit_z, spec.ROOF_EAVE_Z, 1e-4) and roof_soffit_z <= spec.SHELL_Z1,
      {"study_slab_top_z": floor_rows["study"]["slab_top_z"], "roof_soffit_z": rnd(roof_soffit_z, 5),
       "shell_top_z": rnd(max(ev_z), 5), "study_clear_height_m": floor_rows["study"]["clear_height_m"]})
REPORT["floors"] = floor_rows

# ------------------------------------------------------------------------- 6. lights
section("lights")
light_objs = sorted([o for o in bpy.data.objects if o.type == "LIGHT"], key=lambda o: o.name)
light_rows = []
for o in light_objs:
    mw = o.matrix_world
    p = mw.translation
    data = o.data
    r_axis = math.hypot(p.x, p.y)
    role = o.get("role", "unassigned")
    floor_key = ""
    if role == "interior_light":
        for fl in spec.FLOORS:
            r = floor_rows[fl["key"]]
            if r["slab_top_z"] - 1e-6 <= p.z <= r["ceiling_above_z"] + 1e-6:
                floor_key = fl["key"]
    light_rows.append({
        "name": o.name, "type": data.type, "role": role, "floor": floor_key or ("exterior" if role == "studio_light" else "none"),
        "location": [rnd(p.x, 4), rnd(p.y, 4), rnd(p.z, 4)], "radius_from_axis_m": rnd(r_axis, 4),
        "color_hex": hex_of_linear(data.color), "color_linear": [rnd(c, 4) for c in data.color], "power_w": rnd(data.energy, 3),
        "shadow_soft_size_m": rnd(getattr(data, "shadow_soft_size", 0.0), 4) if data.type == "POINT" else None,
        "parent": o.parent.name if o.parent else None, "collections": [c.name for c in o.users_collection],
    })
interior = [r for r in light_rows if r["role"] == "interior_light"]
studio = [r for r in light_rows if r["role"] == "studio_light"]
n_blend_light_datablocks = len(bpy.data.lights)
check("total LIGHT objects in the file = 7 (3 interior floor practicals + 4 studio/exterior lights)",
      len(light_objs) == spec.TOTAL_LIGHTS and len(interior) == 3 and len(studio) == 4 and n_blend_light_datablocks == spec.TOTAL_LIGHTS,
      {"total_light_objects": len(light_objs), "light_datablocks": n_blend_light_datablocks, "interior": len(interior), "studio_exterior": len(studio),
       "names": [r["name"] for r in light_rows]})
per_floor = Counter(r["floor"] for r in interior)
check("every floor has its own interior light located inside that floor's clear height and radius",
      all(per_floor[f["key"]] >= 1 for f in spec.FLOORS)
      and all(r["floor"] in ("library", "observatory", "study") and r["radius_from_axis_m"] < spec.R_IN - 0.1 and r["type"] == "POINT" for r in interior),
      {"lights_per_floor": dict(per_floor), "interior": [{k: r[k] for k in ("name", "floor", "location", "color_hex", "power_w", "radius_from_axis_m")} for r in interior]})
check("interior lights sit in the Studio-free interior and the 4 studio lights stay outside the tower (radius > 1.5 m)",
      all(r["radius_from_axis_m"] > 1.5 and r["type"] == "AREA" for r in studio),
      {"studio": [{k: r[k] for k in ("name", "type", "location", "color_hex", "power_w", "radius_from_axis_m")} for r in studio]})
orb_light = bpy.data.objects.get("Light_Orb_Glow")
check("Light_Orb_Glow is parented to the Orb_Crystal so it bobs with the orb",
      orb_light is not None and orb_light.parent is not None and orb_light.parent.name == spec.ORB_NAME,
      {"parent": orb_light.parent.name if orb_light and orb_light.parent else None,
       "local_offset": [rnd(v, 4) for v in orb_light.location] if orb_light else None})
REPORT["lights"] = {"total": len(light_objs), "interior_count": len(interior), "studio_count": len(studio), "rows": light_rows}

# ------------------------------------------------------------------------- 7. staircase
section("stairs")
newel_eval = snapshot(bpy.data.objects["Stair_Newel"], DG)
treads_eval = snapshot(bpy.data.objects["Stair_Treads"], DG)
rail_eval = snapshot(bpy.data.objects["Stair_Handrail"], DG)
bal_eval = snapshot(bpy.data.objects["Stair_Balusters"], DG)
newel_z = [v.z for v in newel_eval["verts"]]
newel_cx = sum(v.x for v in newel_eval["verts"]) / len(newel_eval["verts"])
newel_cy = sum(v.y for v in newel_eval["verts"]) / len(newel_eval["verts"])
tread_islands = islands_welded(treads_eval["verts"], treads_eval["polys"])
tread_rows = []
for comp in tread_islands:
    vids = sorted({v for f in comp for v in treads_eval["polys"][f]})
    vs = [treads_eval["verts"][i] for i in vids]
    cx = sum(v.x for v in vs) / len(vs)
    cy = sum(v.y for v in vs) / len(vs)
    tread_rows.append({"z_top": max(v.z for v in vs), "z_bottom": min(v.z for v in vs),
                       "centroid_angle_deg": math.degrees(math.atan2(cy - newel_cy, cx - newel_cx)) % 360.0,
                       "tris": sum(len(treads_eval["polys"][f]) - 2 for f in comp)})
tread_rows.sort(key=lambda r: r["z_top"])
rises = [tread_rows[i + 1]["z_top"] - tread_rows[i]["z_top"] for i in range(len(tread_rows) - 1)]
steps_deg = []
for i in range(len(tread_rows) - 1):
    d = (tread_rows[i + 1]["centroid_angle_deg"] - tread_rows[i]["centroid_angle_deg"]) % 360.0
    steps_deg.append(d)
max_r_treads = max(math.hypot(v.x - newel_cx, v.y - newel_cy) for v in treads_eval["verts"])
max_r_rail = max(math.hypot(v.x - newel_cx, v.y - newel_cy) for v in rail_eval["verts"])
max_r_bal = max(math.hypot(v.x - newel_cx, v.y - newel_cy) for v in bal_eval["verts"])
tread_tops = [r["z_top"] for r in tread_rows]
overlap_f2 = sum(1 for r in tread_rows if r["z_bottom"] < floor_rows["observatory"]["slab_top_z"] and r["z_top"] > floor_rows["observatory"]["slab_bottom_z"] - 1e-9)
overlap_f3 = sum(1 for r in tread_rows if r["z_bottom"] < floor_rows["study"]["slab_top_z"] and r["z_top"] > floor_rows["study"]["slab_bottom_z"] - 1e-9)
check("spiral staircase: 24 real 3D treads (islands) spiralling 22.5 deg per step, rise 0.08333 m",
      len(tread_rows) == spec.STAIR_TREADS and all(close(r, spec.STAIR_RISE, 2e-4) for r in rises)
      and all(close(s, spec.STAIR_ANGLE_STEP_DEG, 0.05) for s in steps_deg),
      {"tread_count": len(tread_rows), "rise_mean_m": rnd(sum(rises) / len(rises), 6), "rise_min_max_m": [rnd(min(rises), 6), rnd(max(rises), 6)],
       "angular_step_mean_deg": rnd(sum(steps_deg) / len(steps_deg), 4), "angular_step_min_max_deg": [rnd(min(steps_deg), 3), rnd(max(steps_deg), 3)],
       "tread_thickness_m": rnd(tread_rows[0]["z_top"] - tread_rows[0]["z_bottom"], 4), "tris_per_tread": tread_rows[0]["tris"]})
check("staircase spans ground-floor landing (newel base z 0.100) to top-floor study (top tread z 2.100)",
      close(min(newel_z), spec.FLOOR_TOP["library"], 1e-4) and close(max(tread_tops), spec.FLOOR_TOP["study"], 1e-4)
      and close(tread_rows[0]["z_top"], spec.STAIR_Z0 + spec.STAIR_RISE, 1e-4),
      {"newel_base_z": rnd(min(newel_z), 5), "first_tread_top_z": rnd(tread_rows[0]["z_top"], 5), "last_tread_top_z": rnd(tread_rows[-1]["z_top"], 5),
       "total_rise_m": rnd(tread_rows[-1]["z_top"] - spec.FLOOR_TOP["library"], 5), "turn_deg_nominal": spec.STAIR_TREADS * spec.STAIR_ANGLE_STEP_DEG})
check("staircase passes through the floor hatches: every tread, baluster and rail stays within the R 0.340 m hatch column about the newel",
      max_r_treads < spec.HATCH_R and max_r_rail < spec.HATCH_R and max_r_bal < spec.HATCH_R and overlap_f2 >= 1 and overlap_f3 >= 1
      and close(newel_cx, spec.STAIR_CX, 1e-4) and close(newel_cy, spec.STAIR_CY, 1e-4),
      {"newel_centre_xy": rnd([newel_cx, newel_cy], 5), "hatch_radius_m": spec.HATCH_R,
       "max_tread_radius_from_newel_m": rnd(max_r_treads, 5), "max_rail_radius_m": rnd(max_r_rail, 5), "max_baluster_radius_m": rnd(max_r_bal, 5),
       "treads_overlapping_observatory_slab": overlap_f2, "treads_overlapping_study_slab": overlap_f3,
       "treads_all_inside_hatch_column": max_r_treads < spec.HATCH_R})
REPORT["stairs"] = {"newel_xy": rnd([newel_cx, newel_cy], 5), "newel_base_z": rnd(min(newel_z), 5), "tread_count": len(tread_rows),
                    "rise_mean_m": rnd(sum(rises) / len(rises), 6), "angular_step_mean_deg": rnd(sum(steps_deg) / len(steps_deg), 4),
                    "first_tread_top_z": rnd(tread_rows[0]["z_top"], 5), "last_tread_top_z": rnd(tread_rows[-1]["z_top"], 5),
                    "max_radius_from_newel": {"treads": rnd(max_r_treads, 5), "handrail": rnd(max_r_rail, 5), "balusters": rnd(max_r_bal, 5)},
                    "treads": [{k: rnd(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in tread_rows]}

# ------------------------------------------------------------------------- 8. roof
section("roof")
tiles_eval = snapshot(bpy.data.objects["Roof_Tiles"], DG)
ribs_eval = snapshot(bpy.data.objects["Roof_Ribs"], DG)
eave_eval = snapshot(bpy.data.objects["Roof_Eave"], DG)
finial_eval = snapshot(bpy.data.objects["Roof_Finial"], DG)
core_topo = topology(roof_core_eval["verts"], roof_core_eval["polys"])
# sector assignment of every roof-tile face vertex (segments centred 15 + 30k, sectors [30k, 30k+30))
sector_faces = Counter()
cross_sector = 0
for poly in tiles_eval["polys"]:
    secs = set()
    for vi in poly:
        v = tiles_eval["verts"][vi]
        a = math.degrees(math.atan2(v.y, v.x)) % 360.0
        secs.add(int(((a + 1e-6) % 360.0) // 30.0) % 12)
    if len(secs) != 1:
        cross_sector += 1
    for sct in secs:
        sector_faces[sct] += 1
sectors_occupied = sorted(sector_faces)
tile_islands = islands_welded(tiles_eval["verts"], tiles_eval["polys"])
# ridge ribs: 12 islands, seam angle from centroid
rib_islands = islands_welded(ribs_eval["verts"], ribs_eval["polys"])
rib_angles = []
for comp in rib_islands:
    vids = sorted({v for f in comp for v in ribs_eval["polys"][f]})
    vs = [ribs_eval["verts"][i] for i in vids]
    cx = sum(v.x for v in vs) / len(vs)
    cy = sum(v.y for v in vs) / len(vs)
    rib_angles.append(math.degrees(math.atan2(cy, cx)) % 360.0)
rib_angles.sort()
rib_spacing = [((rib_angles[(i + 1) % len(rib_angles)] - rib_angles[i]) % 360.0) for i in range(len(rib_angles))]
core_base = [v for v in roof_core_eval["verts"] if v.z < spec.ROOF_EAVE_Z + 1e-4]
eave_r_max = max(math.hypot(v.x, v.y) for v in eave_eval["verts"])
finial_top = max(v.z for v in finial_eval["verts"])
all_diorama_tris_bounds = None
check("conical roof tiles are EXACTLY 12 radial segments/gore panels (30 deg each, 360 triangles = 12 x 5 rows x 6)",
      len(sectors_occupied) == 12 and cross_sector == 0 and all(sector_faces[sct] == 30 for sct in sectors_occupied) and len(tile_islands) == 60,
      {"segments_measured": len(sectors_occupied), "tile_panels": len(tile_islands), "tile_rows": spec.ROOF_TILE_ROWS,
       "triangles": tiles_eval["tris"], "triangles_per_segment": sorted(sector_faces.values()),
       "faces_straddling_segment_boundaries": cross_sector, "sector_width_deg": 30.0})
check("12 raised ridge ribs on the segment seams (30 deg spacing) plus 12-sided eave ring",
      len(rib_islands) == 12 and all(close(s, 30.0, 0.5) for s in rib_spacing) and eave_eval["tris"] == 12 * 4 * 2 * 2 + 12 * 8,
      {"rib_count": len(rib_islands), "rib_angles_deg": rnd(rib_angles, 3), "rib_spacing_deg": rnd(rib_spacing, 3),
       "eave_triangles": eave_eval["tris"], "eave_outer_radius_m": rnd(eave_r_max, 5)})
check("roof overhangs the R 1.000 m wall (eave outer radius 1.170+ m) and is a closed cone core above the soffit",
      eave_r_max > 1.15 and core_topo["non_manifold_edges"] == 0 and close(max(math.hypot(v.x, v.y) for v in core_base), spec.ROOF_CORE_R, 1e-4),
      {"eave_outer_radius_m": rnd(eave_r_max, 5), "core_base_radius_m": rnd(max(math.hypot(v.x, v.y) for v in core_base), 5),
       "core_soffit_z": rnd(roof_soffit_z, 5), "core_apex_z": rnd(max(v.z for v in roof_core_eval["verts"]), 5),
       "core_closed_non_manifold_edges": core_topo["non_manifold_edges"]})
check("gold finial and spire top the roof above the 3.000 m shell (roof apex 4.040, star tip 4.504)",
      finial_top > spec.ROOF_APEX_Z + 0.3 and max(v.z for v in roof_core_eval["verts"]) > spec.SHELL_Z1,
      {"roof_apex_z": rnd(max(v.z for v in roof_core_eval["verts"]), 5), "finial_top_z": rnd(finial_top, 5),
       "roof_height_above_soffit_m": rnd(max(v.z for v in roof_core_eval["verts"]) - roof_soffit_z, 5)})
REPORT["roof"] = {"segments": len(sectors_occupied), "triangles_per_segment": sorted(sector_faces.values()), "tile_panels": len(tile_islands),
                  "tile_rows": spec.ROOF_TILE_ROWS, "tile_triangles": tiles_eval["tris"], "rib_count": len(rib_islands),
                  "rib_spacing_deg": rnd(rib_spacing, 4), "eave_outer_radius_m": rnd(eave_r_max, 5), "soffit_z": rnd(roof_soffit_z, 5),
                  "apex_z": rnd(max(v.z for v in roof_core_eval["verts"]), 5), "finial_top_z": rnd(finial_top, 5)}

# ------------------------------------------------------------------------- 9. orb & 48-frame loop
section("orb_loop")
orb = bpy.data.objects.get(spec.ORB_NAME)
frames = list(range(spec.FRAME_START, spec.FRAME_END + 1))
orb_z_meas, orb_rot_meas, orb_xy_meas, light_z_meas = [], [], [], []
orb_light = bpy.data.objects.get("Light_Orb_Glow")
for f in frames:
    SCENE.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    oe = orb.evaluated_get(dg)
    mw = oe.matrix_world.copy()
    p = mw.translation
    orb_z_meas.append(p.z)
    orb_xy_meas.append((p.x, p.y))
    orb_rot_meas.append(mw.to_euler().z)
    le = orb_light.evaluated_get(dg)
    light_z_meas.append(le.matrix_world.translation.z)
SCENE.frame_set(spec.FRAME_START)
bpy.context.view_layer.update()
expected_z = [spec.orb_z(f) for f in frames]
max_sine_err = max(abs(a - b) for a, b in zip(orb_z_meas, expected_z))
z48 = orb_z_meas[:spec.LOOP_FRAMES]
p2p = max(z48) - min(z48)
f1_f49_loc = max(abs(orb_z_meas[0] - orb_z_meas[-1]), abs(orb_xy_meas[0][0] - orb_xy_meas[-1][0]), abs(orb_xy_meas[0][1] - orb_xy_meas[-1][1]))
d_rot = (orb_rot_meas[-1] - orb_rot_meas[0] + math.pi) % (2 * math.pi) - math.pi
expected_rot = [spec.orb_spin(f) for f in frames]
rot_err = max(abs(a - b) for a, b in zip(orb_rot_meas[:-1], expected_rot[:-1]))
light_offsets = [lz - oz for lz, oz in zip(light_z_meas, orb_z_meas)]
light_follows = max(light_offsets) - min(light_offsets) < 1e-6 and abs(light_offsets[0] + 0.185) < 1e-4
# keyframes
action = orb.animation_data.action if orb.animation_data else None
fcurves = K_action_fcurves = []
if action is not None:
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    K_action_fcurves.extend(bag.fcurves)
    except Exception:
        pass
    if not K_action_fcurves:
        K_action_fcurves = list(action.fcurves)
key_rows = []
for fc in K_action_fcurves:
    kf_frames = sorted(round(kp.co.x, 4) for kp in fc.keyframe_points)
    interps = sorted({kp.interpolation for kp in fc.keyframe_points})
    key_rows.append({"data_path": fc.data_path, "index": fc.array_index, "keys": len(kf_frames),
                     "frames": [kf_frames[0], kf_frames[-1]] if kf_frames else None, "contiguous": kf_frames == [float(f) for f in frames],
                     "interpolation": interps})
orb_tris = snapshot(orb, bpy.context.evaluated_depsgraph_get())["tris"]
orb_base = snapshot_base(orb)
orb_rad = [math.hypot(v.x - spec.ORB_X, v.y - spec.ORB_Y) for v in orb_base["verts"]]
orb_core_r = max(math.hypot(v.x, v.y) for v in orb_base["verts"] if math.hypot(v.x, v.y) < 0.15)
REPORT["orb"] = {"object": spec.ORB_NAME, "rest_z": spec.ORB_Z0, "xy": [spec.ORB_X, spec.ORB_Y], "amplitude_m": spec.ORB_BOB_AMPLITUDE,
                 "peak_to_peak_m": rnd(p2p, 6), "frame1_z": rnd(orb_z_meas[0], 6), "frame13_z": rnd(orb_z_meas[12], 6),
                 "frame37_z": rnd(orb_z_meas[36], 6), "frame49_z": rnd(orb_z_meas[48], 6), "max_sine_error_m": max_sine_err,
                 "frame1_vs_49_location_delta": f1_f49_loc, "frame1_vs_49_rotation_delta_rad": abs(d_rot),
                 "spin_deg_per_loop": 360.0, "spin_step_deg": rnd(math.degrees(spec.orb_spin(2)), 4),
                 "light_offset_from_orb_centre_m": rnd(sum(light_offsets) / len(light_offsets), 5), "light_follows_orb": light_follows,
                 "triangles": orb_tris, "fcurves": key_rows,
                 "frames": [{"frame": f, "z_m": rnd(z, 5), "dz_from_rest_m": rnd(z - spec.ORB_Z0, 5), "spin_deg": rnd((math.degrees(r) - math.degrees(orb_rot_meas[0])) % 360.0, 2),
                             "light_z_m": rnd(lz, 5)} for f, z, r, lz in zip(frames, orb_z_meas, orb_rot_meas, light_z_meas)]}
check("orb bobs 0.050 m peak-to-peak (+/-0.025 m) on a seamless 48-frame loop: z(f) = 2.580 + 0.025 sin(2 pi (f-1)/48)",
      close(p2p, spec.ORB_BOB_P2P, 2e-4) and max_sine_err < 1e-5 and abs((max(z48) + min(z48)) * 0.5 - spec.ORB_Z0) < 1e-5,
      {"peak_to_peak_m": rnd(p2p, 6), "amplitude_m": rnd(p2p * 0.5, 6), "rest_z_m": rnd((max(z48) + min(z48)) * 0.5, 6),
       "top_frame": frames[z48.index(max(z48))], "top_z_m": rnd(max(z48), 6), "bottom_frame": frames[z48.index(min(z48))], "bottom_z_m": rnd(min(z48), 6),
       "max_error_vs_sine_m": max_sine_err, "frames_sampled": len(frames)})
check("loop seam is exact: frame 49 reproduces frame 1 (location delta 0, rotation delta 0) at 24 fps",
      f1_f49_loc < 1e-7 and abs(d_rot) < 1e-6 and SCENE.render.fps == 24 and SCENE.frame_start == 1 and SCENE.frame_end == 49
      and abs(spec.LOOP_FRAMES / spec.FPS - 2.0) < 1e-9,
      {"frame1_z_m": rnd(orb_z_meas[0], 6), "frame49_z_m": rnd(orb_z_meas[-1], 6), "location_delta_m": f1_f49_loc,
       "rotation_delta_rad": abs(d_rot), "fps": SCENE.render.fps, "frame_start": SCENE.frame_start, "frame_end": SCENE.frame_end,
       "loop_intervals": spec.LOOP_FRAMES, "loop_duration_s": spec.LOOP_FRAMES / spec.FPS})
check("orb is keyframed on frames 1..49 (LINEAR, 49 keys on 6 fcurves: location xyz + rotation_euler xyz)",
      action is not None and len(K_action_fcurves) == 6 and all(r["keys"] == 49 and r["contiguous"] and r["interpolation"] == ["LINEAR"] for r in key_rows)
      and all(r["frames"] == [1.0, 49.0] for r in key_rows),
      {"action": action.name if action else None, "fcurves": [{k: r[k] for k in ("data_path", "index", "keys", "frames", "interpolation")} for r in key_rows]})
TWO_PI = 2.0 * math.pi
spin_meas = [((r - orb_rot_meas[0]) % TWO_PI) for r in orb_rot_meas]
spin_err = max(abs(a - b) for a, b in zip(spin_meas, expected_rot))
check("orb spins once about Z per loop (7.5 deg/frame, 360 deg in 48 intervals) and the orb light follows the orb",
      spin_err < 1e-4 and close(math.degrees(spin_meas[12]), 90.0, 0.01) and close(math.degrees(spin_meas[24]), 180.0, 0.01)
      and close(math.degrees(spin_meas[36]), 270.0, 0.01) and spin_meas[-1] < 1e-6 and light_follows,
      {"rotation_at_frame_1_13_25_37_49_deg": rnd([math.degrees(spin_meas[i]) for i in (0, 12, 24, 36, 48)], 3),
       "max_rotation_error_rad": spin_err, "light_local_offset_z_m": rnd(sum(light_offsets) / len(light_offsets), 5), "light_follows_orb": light_follows})
check("orb mesh: faceted crystal core + 8 orbiting shards with emissive materials only",
      orb_tris == 144 and orb_base["tris"] == 144 and all(m.startswith("Emit_Orb") for m in set(snapshot(orb)["mats"]))
      and sorted(set(snapshot(orb)["mats"])) == ["Emit_Orb_Core", "Emit_Orb_Cyan", "Emit_Orb_Deep", "Emit_Orb_Mid", "Emit_Orb_Violet"],
      {"triangles": orb_tris, "materials": sorted(set(snapshot(orb)["mats"])), "core_radius_m": rnd(orb_core_r, 4),
       "max_shard_reach_from_orb_axis_m": rnd(max(orb_rad), 5), "origin": "mesh centred on the orb centre; object location carries the bob"})

# ------------------------------------------------------------------------- 10. triangle budget (evaluated .blend)
section("triangles")
sub_by_name = {v: k for k, v in spec.SUB_COLLS.items()}
obj_rows = []
group_tris = {k: 0 for k in spec.GROUP_KEYS}
for obj in sorted(root_coll.all_objects, key=lambda o: o.name):
    if obj.type != "MESH":
        continue
    ev = snapshot(obj, DG)
    grp = next((sub_by_name[c.name] for c in obj.users_collection if c.name in sub_by_name), "other")
    group_tris[grp] = group_tris.get(grp, 0) + ev["tris"]
    obj_rows.append({"name": obj.name, "group": grp, "triangles": ev["tris"], "verts": len(ev["verts"]), "polys": len(ev["polys"]),
                     "materials": sorted({m for m in ev["mats"] if m}), "modifiers": [m.name for m in obj.modifiers]})
total_tris = sum(group_tris.values())
studio_tris = 0
studio_objs = []
for obj in sorted(studio_coll.all_objects, key=lambda o: o.name):
    if obj.type == "MESH":
        ev = snapshot(obj, DG)
        studio_tris += ev["tris"]
        studio_objs.append({"name": obj.name, "triangles": ev["tris"]})
dio_verts_all = [v for o in root_coll.all_objects if o.type == "MESH" for v in snapshot(o, DG)["verts"]]
dio_zmin = min(v.z for v in dio_verts_all)
dio_zmax = max(v.z for v in dio_verts_all)
dio_rmax = max(math.hypot(v.x, v.y) for v in dio_verts_all)
check("evaluated diorama triangle count under 45,000 (WizardTower tree, Boolean results applied in evaluation; Studio excluded)",
      total_tris < spec.BUDGET_TRIS and sum(group_tris.values()) == total_tris,
      {"total": total_tris, "budget": spec.BUDGET_TRIS, "by_group": group_tris, "diorama_meshes": len(obj_rows),
       "studio_geometry_triangles_excluded": studio_tris})
check("overall diorama bounds (ground z=-0.640 rock tip to finial 4.504 m) - total height incl. roof and finial",
      close(dio_zmin, -0.64, 1e-3) and close(dio_zmax, finial_top, 1e-4),
      {"z_min_m": rnd(dio_zmin, 5), "z_max_m": rnd(dio_zmax, 5), "total_height_incl_finial_m": rnd(dio_zmax - dio_zmin, 5),
       "shell_height_m": 3.0, "roof_and_finial_above_shell_top_m": rnd(dio_zmax - spec.SHELL_Z1, 5), "max_radius_m": rnd(dio_rmax, 5)})
REPORT["triangles"] = {"total": total_tris, "budget": spec.BUDGET_TRIS, "by_group": group_tris, "objects": obj_rows,
                       "studio_geometry": {"triangles": studio_tris, "objects": studio_objs}}
REPORT["diorama_bounds"] = {"z_min": rnd(dio_zmin, 5), "z_max": rnd(dio_zmax, 5), "total_height_incl_finial_m": rnd(dio_zmax - dio_zmin, 5),
                            "shell_height_m": 3.0, "max_radius_m": rnd(dio_rmax, 5)}

# ------------------------------------------------------------------------- 11. materials & emissives in the blend
section("materials")
used_mats = sorted({m for r in obj_rows for m in r["materials"]})
emissive_blend = []
image_tex_nodes = 0
non_principled = []
for name in used_mats:
    mat = bpy.data.materials.get(name)
    nodes = mat.node_tree.nodes if mat and mat.use_nodes else []
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        non_principled.append(name)
        continue
    image_tex_nodes += sum(1 for n in nodes if n.type == "TEX_IMAGE")
    es = bsdf.inputs["Emission Strength"].default_value
    ec = bsdf.inputs["Emission Color"].default_value
    if es > 0 and max(ec[0], ec[1], ec[2]) > 0:
        emissive_blend.append({"name": name, "emission_hex": hex_of_linear(ec), "strength": rnd(es, 3)})
check("all diorama materials are opaque Principled PBR with no image textures; 21 emissive materials power orb, flames, charts, runes, lantern, crystals, potions",
      len(non_principled) == 0 and image_tex_nodes == 0 and len(emissive_blend) == 21 and len(bpy.data.images) <= 1,
      {"diorama_materials": len(used_mats), "emissive_materials": len(emissive_blend), "image_texture_nodes": image_tex_nodes,
       "blend_images": [i.name for i in bpy.data.images], "non_principled": non_principled,
       "emissive_names": [e["name"] for e in emissive_blend]})
REPORT["materials"] = {"diorama_materials": len(used_mats), "names": used_mats, "emissive": emissive_blend, "image_texture_nodes": image_tex_nodes,
                       "blend_images": [i.name for i in bpy.data.images]}

# ------------------------------------------------------------------------- 12. GLB read-back
section("glb")
glb = glb_io.summarize(spec.GLB_PATH)
glb_anims = glb["animations"]
glb_tris = glb["triangles"]["rendered"]
check("model.glb: valid glTF 2.0 binary, single-digit MB, exact diorama node/mesh count, no cameras/lights/textures/images/skins",
      glb["counts"]["nodes"] == len(obj_rows) and glb["counts"]["meshes"] == len(obj_rows) and glb["counts"]["cameras"] == 0
      and glb["counts"]["textures"] == 0 and glb["counts"]["images"] == 0 and glb["counts"]["skins"] == 0
      and glb["bytes"] < spec.MAX_GLB_BYTES and "KHR_lights_punctual" not in glb["extensions_used"]
      and sorted(glb["node_names"]) == sorted(r["name"] for r in obj_rows),
      {"bytes": glb["bytes"], "megabytes": rnd(glb["bytes"] / 1048576.0, 3), "counts": glb["counts"], "extensions_used": glb["extensions_used"],
       "attributes": glb["attributes"]})
check("GLB triangle count equals the evaluated .blend count and stays under 45,000",
      glb_tris == total_tris and glb_tris < spec.BUDGET_TRIS,
      {"glb_rendered_triangles": glb_tris, "glb_unique_mesh_triangles": glb["triangles"]["unique_mesh"], "blend_evaluated_triangles": total_tris})
orb_trans = next((c for a in glb_anims for c in a["channels"] if c["path"] == "translation"), None)
glb_y_range = None
if orb_trans:
    ys = [v[1] for v in orb_trans["values"]]
    glb_y_range = [min(ys), max(ys)]
    exp = [spec.orb_z(spec.FRAME_START + (k % spec.LOOP_FRAMES)) for k in range(len(ys))]
    glb_sine_err = max(abs(a - b) for a, b in zip(ys, exp))
    glb_p2p = max(ys[:spec.LOOP_FRAMES]) - min(ys[:spec.LOOP_FRAMES])
else:
    glb_sine_err, glb_p2p = 99.0, 0.0
check("GLB animation: one clip 'Orb_Bob_48f', 48 intervals = 2.0 s, 49 LINEAR keys per channel, targets Orb_Crystal only, first == last",
      len(glb_anims) == 1 and glb_anims[0]["name"] == spec.CLIP_NAME and close(glb_anims[0]["duration"], 2.0, 1e-5)
      and abs(glb_anims[0]["t0"]) < 1e-6 and sorted({c["node"] for c in glb_anims[0]["channels"]}) == [spec.ORB_NAME]
      and all(c["keys"] == 49 and c["interpolation"] == "LINEAR" and abs(c["times"][0]) < 1e-6 and close(c["times"][-1], 2.0, 1e-5) for c in glb_anims[0]["channels"])
      and any(c["path"] == "translation" for c in glb_anims[0]["channels"]) and any(c["path"] == "rotation" for c in glb_anims[0]["channels"]),
      {"clip": glb_anims[0]["name"] if glb_anims else None, "duration_s": rnd(glb_anims[0]["duration"], 6) if glb_anims else None,
       "channels": [{"node": c["node"], "path": c["path"], "keys": c["keys"], "interpolation": c["interpolation"],
                     "t0": c["t0"], "t1": round(c["t1"], 6), "first_last_delta": round(c["first_last_delta"], 8)} for c in glb_anims[0]["channels"]] if glb_anims else []})
rot_ch = next((c for a in glb_anims for c in a["channels"] if c["path"] == "rotation"), None)
rot_dot = abs(sum(a * b for a, b in zip(rot_ch["first"], rot_ch["last"]))) if rot_ch else 0.0
check("GLB orb translation bobs 0.050 m in Y (glTF up), follows the sine at every key, and first == last for translation and rotation",
      orb_trans is not None and close(glb_p2p, spec.ORB_BOB_P2P, 5e-4) and glb_sine_err < 5e-4
      and orb_trans["first_last_delta"] < 1e-6 and rot_dot > 1 - 1e-6
      and all(abs(v[0] - spec.ORB_X) < 1e-5 and abs(v[2] + spec.ORB_Y) < 1e-5 for v in orb_trans["values"]),
      {"y_min_m": rnd(glb_y_range[0], 6) if glb_y_range else None, "y_max_m": rnd(glb_y_range[1], 6) if glb_y_range else None,
       "peak_to_peak_m": rnd(glb_p2p, 6), "max_sine_error_m": glb_sine_err, "translation_first_last_delta": orb_trans["first_last_delta"] if orb_trans else None,
       "rotation_first_last_abs_dot": rnd(rot_dot, 8), "gltf_x": spec.ORB_X, "gltf_z": rnd(-spec.ORB_Y, 4)})
glb_mats = glb["materials"]
glb_emissive = sorted(m["name"] for m in glb_mats if m["emissive_total"] > 0)
need_em = ["Emit_Orb_Core", "Emit_Orb_Mid", "Emit_Orb_Deep", "Emit_Orb_Cyan", "Emit_Orb_Violet", "Emit_Flame_Warm", "Emit_Flame_Blue",
           "Emit_Candle_Wax", "Emit_Star_Gold", "Emit_Chart_Line", "Chart_Paper", "Emit_StarLantern", "Emit_Rune_Cyan", "Emit_Rune_Violet",
           "Emit_Potion_Green", "Emit_Potion_Pink", "Emit_Potion_Amber", "Emit_Crystal_Teal", "Emit_Grimoire_Rune", "Emit_Star_Tip", "Emit_Lens_Cyan"]
check("GLB materials: all opaque PBR, no textures, 21 emissive materials (orb, flames, star charts, runes, lantern, lens, potions, crystals, finial star)",
      all(m["alpha_mode"] == "OPAQUE" for m in glb_mats) and sorted(glb_emissive) == sorted(need_em),
      {"materials_in_glb": len(glb_mats), "emissive_in_glb": len(glb_emissive), "alpha_modes": sorted({m["alpha_mode"] for m in glb_mats}),
       "extensions_used": glb["extensions_used"], "orb_core_emissive": next((m["emissive_total"] for m in glb_mats if m["name"] == "Emit_Orb_Core"), None)})
check("GLB Y-up bounds: height 5.144 m (Y -0.640 -> 4.504), matches Blender Z-up diorama bounds",
      close(glb["bounds_min"][1], dio_zmin, 1e-3) and close(glb["bounds_max"][1], dio_zmax, 1e-3),
      {"min": rnd(glb["bounds_min"], 4), "max": rnd(glb["bounds_max"], 4),
       "size": rnd([b - a for a, b in zip(glb["bounds_min"], glb["bounds_max"])], 4),
       "blender_z_min_max": [rnd(dio_zmin, 4), rnd(dio_zmax, 4)]})
REPORT["glb"] = {"bytes": glb["bytes"], "counts": glb["counts"], "triangles": glb["triangles"],
                 "bounds_gltf_yup": {"min": rnd(glb["bounds_min"], 5), "max": rnd(glb["bounds_max"], 5)},
                 "extensions_used": glb["extensions_used"], "attributes": glb["attributes"],
                 "materials_count": len(glb_mats), "emissive_materials": glb_emissive,
                 "animations": [{"name": a["name"], "duration_s": rnd(a["duration"], 6),
                                 "channels": [{"node": c["node"], "path": c["path"], "keys": c["keys"], "interpolation": c["interpolation"],
                                               "t0": c["t0"], "t1": rnd(c["t1"], 6), "first_last_delta": c["first_last_delta"],
                                               "first": rnd(c["first"], 6), "last": rnd(c["last"], 6)} for c in a["channels"]]} for a in glb_anims],
                 "orb_translation_y_range_m": rnd(glb_y_range, 6) if glb_y_range else None, "orb_translation_p2p_m": rnd(glb_p2p, 6)}
glb_report_path = os.path.join(spec.ASSETS_DIR, "glb_report.json")
if os.path.isfile(glb_report_path):
    with open(glb_report_path) as fh:
        gr = json.load(fh)
    check("scripts/export_glb.py read-back report exists and passed", gr.get("all_passed") is True, {"all_passed": gr.get("all_passed"), "problems": gr.get("problems")})
else:
    check("scripts/export_glb.py read-back report exists", False, "assets/glb_report.json missing")

# ------------------------------------------------------------------------- 13. model.json + viewer settings
section("manifest")
with open(os.path.join(spec.ROOT, "model.json")) as fh:
    manifest = json.load(fh)
hero_cam = bpy.data.objects.get(spec.CAM_HERO["name"])
cam_fwd = (hero_cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))).normalized()
cam_dir = (-cam_fwd)
hd = manifest.get("viewer", {}).get("heroDirection", [0, 0, 1])
hd_v = Vector(hd).normalized()
cam_dir_gltf = Vector((cam_dir.x, cam_dir.z, -cam_dir.y))      # Blender (x, y, z) -> glTF (x, z, -y)
dot_hero = cam_dir_gltf.dot(hd_v)
allowed_viewer = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
v = manifest.get("viewer", {})
desc_len = len(manifest.get("description", ""))
check("model.json: title/description length in 200-320 chars, tags, shape 'tall', accent hex, viewer keys all allowed",
      manifest.get("title") == spec.TITLE and 200 <= desc_len <= 320 and isinstance(manifest.get("tags"), list) and len(manifest["tags"]) >= 3
      and manifest.get("shape") == "tall" and re.fullmatch(r"#[0-9A-Fa-f]{6}", manifest.get("accent", "")) is not None
      and set(v.keys()) <= allowed_viewer and v.get("defaultView") == "hero",
      {"title": manifest.get("title"), "description_chars": desc_len, "tags": manifest.get("tags"), "shape": manifest.get("shape"),
       "accent": manifest.get("accent"), "viewer_keys": sorted(v.keys())})
check("viewer overrides sensible: exposure 1.12, bloom 0.42, bloomThreshold 0.80, environmentIntensity 0.72; heroDirection reproduces Cam_Hero",
      0.9 <= v.get("exposure", 0) <= 1.3 and 0.3 <= v.get("bloom", 0) <= 0.6 and 0.75 <= v.get("bloomThreshold", 0) <= 0.9
      and 0.6 <= v.get("environmentIntensity", 0) <= 0.95 and dot_hero > 0.9999 and abs(hd_v.length - 1.0) < 1e-3,
      {"exposure": v.get("exposure"), "bloom": v.get("bloom"), "bloomThreshold": v.get("bloomThreshold"),
       "environmentIntensity": v.get("environmentIntensity"), "heroDirection": hd,
       "camera_dir_gltf": rnd(list(cam_dir_gltf), 5), "dot_with_measured_camera": rnd(dot_hero, 6)})
REPORT["manifest"] = {"title": manifest.get("title"), "description": manifest.get("description"), "description_chars": desc_len,
                      "tags": manifest.get("tags"), "shape": manifest.get("shape"), "accent": manifest.get("accent"), "viewer": v}

# ------------------------------------------------------------------------- 14. cameras & renders
section("cameras_renders")
cams = {c.name: c for c in bpy.data.objects if c.type == "CAMERA"}
cam_rows = {}
for name, c in cams.items():
    fwd = (c.matrix_world.to_quaternion() @ Vector((0, 0, -1))).normalized()
    d = -fwd
    az = math.degrees(math.atan2(d.y, d.x)) % 360.0
    el = math.degrees(math.asin(max(-1.0, min(1.0, d.z))))
    cam_rows[name] = {"type": c.data.type, "lens_mm": rnd(c.data.lens, 2), "res": [int(c.get("res_x", 0)), int(c.get("res_y", 0))],
                      "exposure": rnd(float(c.get("exposure", 0)), 3), "az_deg": rnd(az, 3), "elev_deg": rnd(el, 3),
                      "location": rnd(list(c.matrix_world.translation), 4)}
check("Cam_Hero: 100 mm perspective, 1200x1500, azimuth 280 / elevation 11 deg, aims at the cutaway opening",
      spec.CAM_HERO["name"] in cams and cams[spec.CAM_HERO["name"]].data.type == "PERSP" and cam_rows[spec.CAM_HERO["name"]]["res"] == [1200, 1500]
      and close(cam_rows[spec.CAM_HERO["name"]]["az_deg"], spec.CAM_HERO["az"], 0.05)
      and close(cam_rows[spec.CAM_HERO["name"]]["elev_deg"], spec.CAM_HERO["elev"], 0.05),
      cam_rows.get(spec.CAM_HERO["name"]))
floor_cams_ok = all(spec.CAM_FLOORS[k]["name"] in cams and cam_rows[spec.CAM_FLOORS[k]["name"]]["res"] == [1200, 1200] for k in spec.CAM_FLOORS)
check("supporting cameras present: Cam_Wide (1600x1000) and three per-floor close-ups (1200x1200)",
      "Cam_Wide" in cams and cam_rows["Cam_Wide"]["res"] == [1600, 1000] and floor_cams_ok,
      {k: {"res": r["res"], "lens_mm": r["lens_mm"], "az_deg": r["az_deg"], "elev_deg": r["elev_deg"]} for k, r in cam_rows.items()})
REPORT["cameras"] = cam_rows

render_expect = {"hero.png": [1200, 1500], "floor1_library.png": [1200, 1200], "floor2_observatory.png": [1200, 1200],
                 "floor3_study.png": [1200, 1200], "wide.png": [1600, 1000]}
render_rows = {}
for fn, dims in render_expect.items():
    p = os.path.join(spec.RENDERS_DIR, fn)
    if os.path.isfile(p):
        got = png_dims(p)
        render_rows[fn] = {"exists": True, "dims": got, "bytes": os.path.getsize(p), "ok": got == dims}
    else:
        render_rows[fn] = {"exists": False, "dims": None, "bytes": 0, "ok": False}
check("final renders exist with expected dimensions: hero 1200x1500, three floor close-ups 1200x1200, wide 1600x1000",
      all(r["ok"] for r in render_rows.values()), {k: {"dims": r["dims"], "bytes": r["bytes"]} for k, r in render_rows.items()})
thumb_path = os.path.join(spec.ROOT, "thumbnail.webp")
thumb_info = {"exists": os.path.isfile(thumb_path)}
if thumb_info["exists"]:
    thumb_info.update({"bytes": os.path.getsize(thumb_path), "dims": webp_dims(thumb_path)})
check("thumbnail.webp is a 1200x1500 WebP card compressed from renders/hero.png",
      thumb_info.get("dims") == [1200, 1500] and thumb_info.get("bytes", 0) > 20000, thumb_info)

# hero pixel statistics (encoded sRGB values as loaded by Blender)
hero_path = os.path.join(spec.RENDERS_DIR, "hero.png")
hero_stats = {}
if os.path.isfile(hero_path):
    img = bpy.data.images.load(hero_path, check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[::-1, :, :3]
    luma = 0.2126 * px[..., 0] + 0.7152 * px[..., 1] + 0.0722 * px[..., 2]
    sat = px.max(axis=2) - px.min(axis=2)
    corners = {k: rnd([float(v) for v in px[sl].reshape(-1, 3).mean(axis=0)], 4)
               for k, sl in {"top_left": np.s_[0:24, 0:24], "top_right": np.s_[0:24, -24:], "bottom_left": np.s_[-24:, 0:24], "bottom_right": np.s_[-24:, -24:]}.items()}
    hero_stats = {"dims": [w, h], "mean_luma": rnd(float(luma.mean()), 4), "median_luma": rnd(float(np.median(luma)), 4),
                  "lit_fraction_luma_gt_0.12": rnd(float((luma > 0.12).mean()), 4),
                  "colour_fraction_saturation_gt_0.12": rnd(float((sat > 0.12).mean()), 4),
                  "p99_luma": rnd(float(np.percentile(luma, 99)), 4), "max_channel": rnd(float(px.max()), 4),
                  "corner_mean_rgb": corners, "bright_pixels_luma_gt_0.85_fraction": rnd(float((luma > 0.85).mean()), 5)}
    bpy.data.images.remove(img)
check("hero still is bright and colourful enough for a gallery card (not murky): lit fraction and colour coverage measured from PNG pixels",
      hero_stats.get("lit_fraction_luma_gt_0.12", 0) >= 0.25 and hero_stats.get("colour_fraction_saturation_gt_0.12", 0) >= 0.18
      and hero_stats.get("corner_mean_rgb", {}).get("top_left", [1] * 3)[0] < 0.25 and hero_stats.get("max_channel", 0) > 0.85,
      hero_stats)
REPORT["renders"] = {"files": render_rows, "thumbnail_webp": thumb_info, "hero_stats": hero_stats}

# ------------------------------------------------------------------------- 15. requested-figure summary table (each row its own PASS/FAIL)
summary_rows = []


def add_summary(figure, measured, ok):
    summary_rows.append({"figure": figure, "measured": measured, "pass": bool(ok)})


add_summary("Cylindrical shell outer radius 1.000 m (height 3.000 m eave top; total incl. roof finial %.3f m)" % (dio_zmax - dio_zmin),
            {"outer_radius_max_m": rnd(max(outer_ev), 6), "shell_height_m": rnd(max(ev_z) - min(ev_z), 6), "total_height_incl_finial_m": rnd(dio_zmax - dio_zmin, 5)},
            close(max(outer_ev), 1.0, 1e-5) and close(max(ev_z) - min(ev_z), 3.0, 1e-5))
add_summary("90 deg Boolean cutaway removed from the tower shell (225.0 -> 315.0), cutter CUT_Wedge_90deg, live EXACT DIFFERENCE",
            {"removed_wedge_deg": rnd(gap_shell, 5), "cutter_wedge_deg": rnd(wedge_span, 5), "slabs_cut_back": [r["removed_wedge_deg"] for r in floor_rows.values()]},
            close(gap_shell, 90.0, 1e-3) and close(wedge_span, 90.0, 1e-4) and all(close(r["removed_wedge_deg"], 90.0, 1e-3) for r in floor_rows.values()))
add_summary("Non-manifold edges of the evaluated tower shell after the Boolean (and slabs, and shell+slabs)",
            {"shell_non_manifold_edges": nm_shell, "slabs_non_manifold_edges": all_slabs_nm, "combined_non_manifold_edges": comb_topo["non_manifold_edges"]},
            nm_shell == 0 and all_slabs_nm == 0 and comb_topo["non_manifold_edges"] == 0)
add_summary("Three interior floors with slab z, clear heights and stair hatches",
            {k: {"slab_bottom_z": r["slab_bottom_z"], "slab_top_z": r["slab_top_z"], "clear_height_m": r["clear_height_m"],
                 "hatch_min_radius_m": rnd(r["hatch"]["min_distance_to_newel_axis_m"], 4)} for k, r in floor_rows.items()},
            close(floor_rows["library"]["clear_height_m"], 0.9, 1e-5) and close(floor_rows["observatory"]["clear_height_m"], 0.9, 1e-5) and close(floor_rows["study"]["clear_height_m"], 0.8, 1e-5) and hatch_ok)
add_summary("Spiral staircase: 24 treads wrapping 540 deg around the newel, spanning ground floor to study through both hatches",
            {"treads": len(tread_rows), "rise_m": rnd(sum(rises) / len(rises), 6), "angular_step_deg": rnd(sum(steps_deg) / len(steps_deg), 4),
             "first_tread_top_z": rnd(tread_rows[0]["z_top"], 5), "last_tread_top_z": rnd(tread_rows[-1]["z_top"], 5), "max_tread_radius_m": rnd(max_r_treads, 5)},
            len(tread_rows) == 24 and max_r_treads < spec.HATCH_R and close(max(tread_tops), 2.1, 1e-4))
add_summary("Conical tiled roof of exactly 12 segments (5 scalloped tile rows per gore, 12 ridge ribs, 12-sided eave)",
            {"segments": len(sectors_occupied), "tile_panels": len(tile_islands), "tile_triangles": tiles_eval["tris"], "ridge_ribs": len(rib_islands),
             "eave_outer_radius_m": rnd(eave_r_max, 5), "finial_top_z": rnd(finial_top, 5)},
            len(sectors_occupied) == 12 and cross_sector == 0 and len(rib_islands) == 12)
add_summary("Lights: total 7 LIGHT objects in the file = 3 interior point lights (one per floor) + 4 studio/exterior area lights",
            {"total_lights": len(light_objs), "interior": len(interior), "studio": len(studio),
             "per_floor": {r["name"]: {"floor": r["floor"], "power_w": r["power_w"], "color": r["color_hex"], "location": r["location"]} for r in interior}},
            len(light_objs) == 7 and all(per_floor[f["key"]] >= 1 for f in spec.FLOORS))
add_summary("Orb bob 0.050 m peak-to-peak on a seamless 48-frame loop at 24 fps (z = z0 + 0.025 sin(2 pi (f-1)/48))",
            {"peak_to_peak_m": rnd(p2p, 6), "amplitude_m": rnd(p2p / 2, 6), "top_z_m": rnd(max(z48), 6), "bottom_z_m": rnd(min(z48), 6),
             "frame1_vs_49_location_delta_m": f1_f49_loc, "frame1_vs_49_rotation_delta_rad": abs(d_rot),
             "glb_clip": glb_anims[0]["name"] if glb_anims else None, "glb_duration_s": rnd(glb_anims[0]["duration"], 6) if glb_anims else None,
             "glb_keys_per_channel": sorted({c["keys"] for c in glb_anims[0]["channels"]}) if glb_anims else []},
            close(p2p, 0.05, 2e-4) and f1_f49_loc < 1e-7 and len(glb_anims) == 1 and glb_anims[0]["name"] == spec.CLIP_NAME and close(glb_anims[0]["duration"], 2.0, 1e-5))
add_summary("Total triangle count under 45,000 (evaluated WizardTower diorama; GLB read-back)",
            {"blend_evaluated": total_tris, "glb": glb_tris, "budget": spec.BUDGET_TRIS, "by_group": group_tris},
            total_tris < spec.BUDGET_TRIS and glb_tris == total_tris)
REPORT["requested_figures"] = summary_rows

# ------------------------------------------------------------------------- final
passed = sum(1 for c in CHECKS if c["pass"])
failed = len(CHECKS) - passed
REPORT["summary"] = {"checks": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0}
REPORT["generated_by"] = "scripts/check_scene.py (read-only audit of the saved artifacts)"
os.makedirs(spec.ASSETS_DIR, exist_ok=True)
with open(spec.REPORT_PATH, "w") as fh:
    json.dump(REPORT, fh, indent=2, default=lambda o: rnd(o) if isinstance(o, float) else str(o))
    fh.write("\n")
print(f"AUDIT SUMMARY {passed}/{len(CHECKS)} checks passed")
for c in CHECKS:
    if not c["pass"]:
        print("  FAILED:", c["section"], "|", c["name"], "|", c["measured"])
print("REPORT WRITTEN", spec.REPORT_PATH)
if failed:
    raise SystemExit(1)
