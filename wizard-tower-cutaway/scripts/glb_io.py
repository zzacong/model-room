"""Minimal glTF 2.0 binary reader shared by export_glb.py and check_scene.py."""
from __future__ import annotations

import json
import math
import struct

COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def parse_glb(path: str) -> dict:
    with open(path, "rb") as fh:
        blob = fh.read()
    magic, version, declared = struct.unpack_from("<4sII", blob, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError("not a glTF 2.0 binary")
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    if json_type != 0x4E4F534A:
        raise ValueError("first chunk is not JSON")
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
    if bin_type != 0x004E4942:
        raise ValueError("second chunk is not BIN")
    bin_start = 20 + json_len + 8
    binary = blob[bin_start:bin_start + bin_len]

    def read_accessor(index: int):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        fmt, size = COMPONENTS[acc["componentType"]]
        ncomp = NCOMP[acc["type"]]
        count = acc["count"]
        stride = view.get("byteStride", size * ncomp)
        base = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = []
        if stride == size * ncomp:
            flat = struct.unpack_from("<" + fmt * (count * ncomp), binary, base)
            if ncomp == 1:
                return list(flat)
            return [tuple(float(v) for v in flat[i * ncomp:(i + 1) * ncomp]) for i in range(count)]
        for i in range(count):
            vals = struct.unpack_from("<" + fmt * ncomp, binary, base + i * stride)
            out.append(vals[0] if ncomp == 1 else tuple(float(v) for v in vals))
        return out

    return {"blob": blob, "bytes": len(blob), "declared": declared, "doc": doc, "binary": binary,
            "json_len": json_len, "bin_len": bin_len, "read_accessor": read_accessor}


def _trs_matrix(n: dict):
    if "matrix" in n:
        m = n["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = n.get("translation", [0.0, 0.0, 0.0])
    q = n.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = n.get("scale", [1.0, 1.0, 1.0])
    x, y, z, w = q
    r = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return [[r[0][0] * s[0], r[0][1] * s[1], r[0][2] * s[2], t[0]],
            [r[1][0] * s[0], r[1][1] * s[1], r[1][2] * s[2], t[1]],
            [r[2][0] * s[0], r[2][1] * s[1], r[2][2] * s[2], t[2]],
            [0.0, 0.0, 0.0, 1.0]]


def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def summarize(path: str, nodes_with_mesh: bool = True) -> dict:
    """Read back a GLB and summarise counts, triangles, bounds, materials, animation."""
    glb = parse_glb(path)
    doc = glb["doc"]
    read = glb["read_accessor"]
    nodes = doc.get("nodes", [])
    name_of = {i: n.get("name", f"node_{i}") for i, n in enumerate(nodes)}
    index_of = {v: k for k, v in name_of.items()}
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i

    meshes = doc.get("meshes", [])
    prims = [p for m in meshes for p in m.get("primitives", [])]
    mesh_tris = []
    mesh_verts = []
    for m in meshes:
        t = v = 0
        for p in m["primitives"]:
            if "indices" in p:
                t += doc["accessors"][p["indices"]]["count"] // 3
            else:
                t += doc["accessors"][p["attributes"]["POSITION"]]["count"] // 3
            v += doc["accessors"][p["attributes"]["POSITION"]]["count"]
        mesh_tris.append(t)
        mesh_verts.append(v)

    rendered_tris = 0
    node_rows = []
    for i, n in enumerate(nodes):
        row = {"name": name_of[i], "mesh": n.get("mesh"), "translation": n.get("translation"),
               "rotation": n.get("rotation"), "scale": n.get("scale")}
        if "mesh" in n:
            tris = mesh_tris[n["mesh"]]
            rendered_tris += tris
            row["tris"] = tris
        node_rows.append(row)

    def world_matrix(i):
        m = _trs_matrix(nodes[i])
        p = parent.get(i)
        while p is not None:
            m = mat_mul(_trs_matrix(nodes[p]), m)
            p = parent.get(p)
        return m

    bmin = [float("inf")] * 3
    bmax = [float("-inf")] * 3
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        wm = world_matrix(i)
        for prim in meshes[n["mesh"]]["primitives"]:
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            lo, hi = acc.get("min"), acc.get("max")
            if not lo or not hi:
                continue
            for cx in (lo[0], hi[0]):
                for cy in (lo[1], hi[1]):
                    for cz in (lo[2], hi[2]):
                        p = [wm[r][0] * cx + wm[r][1] * cy + wm[r][2] * cz + wm[r][3] for r in range(3)]
                        for r in range(3):
                            bmin[r] = min(bmin[r], p[r])
                            bmax[r] = max(bmax[r], p[r])

    animations = []
    for anim in doc.get("animations", []):
        ch_rows = []
        tmin, tmax = float("inf"), float("-inf")
        for ch in anim["channels"]:
            s = anim["samplers"][ch["sampler"]]
            times = read(s["input"])
            vals = read(s["output"])
            tgt = ch["target"]
            v0, v1 = vals[0], vals[-1]
            if not isinstance(v0, tuple):
                v0, v1 = (v0,), (v1,)
            delta = max(abs(a - b) for a, b in zip(v0, v1))
            ch_rows.append({
                "node": name_of[tgt["node"]], "path": tgt["path"], "keys": len(times),
                "interpolation": s.get("interpolation", "LINEAR"),
                "t0": times[0], "t1": times[-1],
                "first": list(v0), "last": list(v1), "first_last_delta": delta,
                "times": times, "values": [list(v) if isinstance(v, tuple) else [v] for v in vals],
            })
            tmin, tmax = min(tmin, times[0]), max(tmax, times[-1])
        animations.append({"name": anim.get("name"), "channels": ch_rows,
                           "t0": tmin, "t1": tmax, "duration": tmax - tmin})

    mats = []
    for mat in doc.get("materials", []):
        pbr = mat.get("pbrMetallicRoughness", {})
        ext = mat.get("extensions", {}) or {}
        es = (ext.get("KHR_materials_emissive_strength") or {}).get("emissiveStrength", 1.0)
        em = mat.get("emissiveFactor", [0.0, 0.0, 0.0])
        mats.append({
            "name": mat.get("name"), "base": pbr.get("baseColorFactor", [1, 1, 1, 1]),
            "metallic": pbr.get("metallicFactor", 1.0), "roughness": pbr.get("roughnessFactor", 1.0),
            "emissive": em, "emissive_strength": es, "emissive_total": max(em) * es if max(em) > 0 else 0.0,
            "alpha_mode": mat.get("alphaMode", "OPAQUE"), "double_sided": mat.get("doubleSided", False),
            "extensions": sorted(ext.keys()),
        })

    return {
        "bytes": glb["bytes"], "declared": glb["declared"], "generator": doc.get("asset", {}).get("generator"),
        "extensions_used": doc.get("extensionsUsed", []), "extensions_required": doc.get("extensionsRequired", []),
        "scene_roots": [name_of[i] for i in doc["scenes"][doc.get("scene", 0)]["nodes"]],
        "counts": {
            "nodes": len(nodes), "meshes": len(meshes), "primitives": len(prims),
            "materials": len(doc.get("materials", [])), "textures": len(doc.get("textures", [])),
            "images": len(doc.get("images", [])), "animations": len(doc.get("animations", [])),
            "skins": len(doc.get("skins", [])), "cameras": len(doc.get("cameras", [])),
        },
        "triangles": {"unique_mesh": sum(mesh_tris), "rendered": rendered_tris, "mesh_verts": sum(mesh_verts),
                      "per_mesh": mesh_tris},
        "attributes": sorted({k for p in prims for k in p.get("attributes", {})}),
        "bounds_min": bmin, "bounds_max": bmax,
        "nodes": node_rows, "node_names": [name_of[i] for i in range(len(nodes))],
        "animations": animations, "materials": mats,
        "lights_ext": doc.get("extensions", {}),
    }
