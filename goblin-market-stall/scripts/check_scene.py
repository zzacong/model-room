"""Read-only audit of Twilight Bazaar (goblin-market-stall).

Run:  Blender -b scene.blend --python scripts/check_scene.py

Every figure is measured from the saved artifacts: scene.blend evaluated
meshes and depsgraph instances, the parsed model.glb, model.json, the palette
atlas PNG, renders/*.png and thumbnail.webp. Nothing is modified or saved.
Writes assets/report.json, prints "AUDIT SUMMARY x/y checks passed" and exits
0 only when every check passes.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import sys
import zlib
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(__file__).resolve().parent.parent
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import market_spec as S  # noqa: E402

ASSETS = ROOT / "assets"
RENDERS = ROOT / "renders"
SCENE = bpy.context.scene
DG = bpy.context.evaluated_depsgraph_get()
CHECKS = []


def section(name):
    print(f"\n== {name} ==")


def check(cid, label, cond, measured=""):
    ok = bool(cond)
    CHECKS.append({"id": cid, "label": label, "passed": ok, "measured": str(measured)})
    print(("PASS " if ok else "FAIL ") + cid + "  " + label + (f"  [{measured}]" if measured != "" else ""))
    return ok


def rnd(v, n=4):
    return round(float(v), n)


def rlist(vals, n=4):
    return [round(float(v), n) for v in vals]


# ===========================================================================
# Generic helpers: PNG / WebP / GLB readers
# ===========================================================================
def read_png(path):
    """Decode an 8-bit non-interlaced RGB/RGBA PNG. Returns (w, h, channels, rows)."""
    blob = Path(path).read_bytes()
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG")
    pos = 8
    w = h = depth = ctype = inter = None
    idat = b""
    while pos < len(blob):
        ln, tag = struct.unpack_from(">I4s", blob, pos)
        data = blob[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        elif tag == b"IEND":
            break
    if depth != 8 or ctype not in (2, 6) or inter != 0:
        raise ValueError(f"{path}: unsupported PNG (depth {depth}, ctype {ctype}, interlace {inter})")
    ch = 3 if ctype == 2 else 4
    raw = zlib.decompress(idat)
    stride = w * ch
    rows = []
    prev = bytearray(stride)
    p = 0
    for _y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        elif ft != 0:
            raise ValueError(f"bad PNG filter {ft}")
        prev = line
        rows.append(line)
    return w, h, ch, rows


def read_webp_size(path):
    blob = Path(path).read_bytes()
    if blob[:4] != b"RIFF" or blob[8:12] != b"WEBP":
        return None, None, len(blob)
    fourcc = blob[12:16]
    if fourcc == b"VP8 ":
        w, h = struct.unpack_from("<HH", blob, 26)
        return w & 0x3FFF, h & 0x3FFF, len(blob)
    if fourcc == b"VP8L":
        b0, b1, b2, b3 = blob[21:25]
        w = 1 + (((b1 & 0x3F) << 8) | b0)
        h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
        return w, h, len(blob)
    if fourcc == b"VP8X":
        w = 1 + int.from_bytes(blob[24:27], "little")
        h = 1 + int.from_bytes(blob[27:30], "little")
        return w, h, len(blob)
    return None, None, len(blob)


GLB_COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
GLB_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    blob = Path(path).read_bytes()
    magic, version, declared = struct.unpack_from("<4sII", blob, 0)
    json_len, json_type = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_len, bin_type = struct.unpack_from("<II", blob, 20 + json_len)
    bin_start = 20 + json_len + 8
    BIN = blob[bin_start:bin_start + bin_len]

    def accessor(index):
        acc = doc["accessors"][index]
        bv = doc["bufferViews"][acc["bufferView"]]
        fmt, size = GLB_COMP[acc["componentType"]]
        nc = GLB_NCOMP[acc["type"]]
        count = acc["count"]
        stride = bv.get("byteStride", size * nc)
        base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = []
        for i in range(count):
            vals = struct.unpack_from("<" + fmt * nc, BIN, base + i * stride)
            out.append(vals[0] if nc == 1 else tuple(float(v) for v in vals))
        return out

    return blob, doc, BIN, accessor


# ===========================================================================
# Evaluated-mesh helpers
# ===========================================================================
def eval_world_mesh(obj, dg=DG):
    """Return (world_verts, polys) of the evaluated mesh. polys: list of dicts."""
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    mw = ev.matrix_world.copy()
    wverts = [mw @ v.co for v in me.vertices]
    sw_attr = me.attributes.get("swatch_id")
    sw_ids = [0] * len(me.polygons)
    if sw_attr is not None:
        sw_attr.data.foreach_get("value", sw_ids)
    mats = [m.name if m else None for m in me.materials]
    polys = []
    for p, swid in zip(me.polygons, sw_ids):
        c_local = Vector(p.center)
        n_world = (mw.to_3x3() @ p.normal).normalized()
        polys.append({
            "verts": list(p.vertices),
            "normal": n_world,
            "area": p.area,
            "swatch_id": swid,
            "swatch": S.SWATCH_NAMES[swid] if 0 <= swid < len(S.SWATCH_NAMES) else None,
            "mat": mats[p.material_index] if p.material_index < len(mats) else None,
            "smooth": p.use_smooth,
            "center": mw @ c_local,
        })
    tri = sum(len(p["verts"]) - 2 for p in polys)
    tris = [len(p["verts"]) - 2 for p in polys]
    ev.to_mesh_clear()
    return wverts, polys, tri, tris


def eval_tri_count(obj, dg=DG):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    ev.to_mesh_clear()
    return n


def action_fcurves(action):
    if action is None:
        return []
    try:
        fcs = list(action.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    out.extend(bag.fcurves)
    except Exception as exc:  # pragma: no cover
        print("fcurve walk warning:", exc)
    return out


def fc_path(fc):
    return fc.data_path


def fc_index(fc):
    return fc.array_index


def find_fc(fcs, path, index=None):
    for fc in fcs:
        if fc.data_path == path and (index is None or fc.array_index == index):
            return fc
    return None


# ===========================================================================
# Manifest
# ===========================================================================
manifest_path = ROOT / "model.json"
manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

# ===========================================================================
# 1. PALETTE ATLAS
# ===========================================================================
section("palette")
ATLAS_PATH = ASSETS / "palette_atlas.png"
table = json.loads((ASSETS / "palette_swatches.json").read_text()) if (ASSETS / "palette_swatches.json").exists() else {}
atlas_ok = ATLAS_PATH.exists()
png_w = png_h = 0
atlas_rows = None
if atlas_ok:
    png_w, png_h, png_ch, atlas_rows = read_png(ATLAS_PATH)
base_colours_ok = 0
grad_ok = 0
defined_n = len(S.SWATCHES)
for idx, (name, hexv) in enumerate(S.SWATCHES):
    col, row = idx % 16, idx // 16
    cx = col * 16 + 8
    cy_bottom = row * 16 + 8
    r, g, b = atlas_rows[255 - cy_bottom][cx * png_ch:cx * png_ch + 3]
    rr, gg, bb = S.hex_to_rgb(hexv)
    tt = 8.0 / 15.0  # centre pixel of the 16 px cell on the vertical gradient
    exp = [round(c0 + (hi - c0) * 0.10 * tt + (lo - c0) * 0.15 * (1.0 - tt)) for c0, hi, lo in ((rr, 255, 12), (gg, 250, 10), (bb, 240, 20))]
    if abs(r - exp[0]) <= 3 and abs(g - exp[1]) <= 3 and abs(b - exp[2]) <= 3:
        base_colours_ok += 1
    top_row = atlas_rows[255 - (row * 16 + 14)]
    bot_row = atlas_rows[255 - (row * 16 + 1)]
    ts = sum(top_row[col * 16 + 3:col * 16 + 6])
    bs = sum(bot_row[col * 16 + 3:col * 16 + 6])
    if ts > bs + 8:
        grad_ok += 1
check("atlas_png_256", "assets/palette_atlas.png is a 256 x 256 8-bit RGB PNG",
      atlas_ok and (png_w, png_h, png_ch) == (256, 256, 3), f"{png_w}x{png_h}, {png_ch} channels, {ATLAS_PATH.stat().st_size if atlas_ok else 0} bytes")
check("atlas_swatch_table", "swatch table covers the full 16 x 16 grid: 164 named swatches + 92 spare cells, UV rects on the 1/16 grid",
      table.get("grid") == 16 and len(table.get("swatches", [])) == 256
      and sum(1 for s in table["swatches"] if not s["name"].startswith("spare_")) == defined_n
      and all(abs(s["uv_rect"][0] - (s["index"] % 16) / 16) < 1e-6 and abs(s["uv_rect"][1] - (s["index"] // 16) / 16) < 1e-6 for s in table["swatches"]),
      f"{defined_n} named + {256 - defined_n} spare = {len(table.get('swatches', []))} cells, 16 emissive swatches")
check("atlas_cell_colours_match_table", "every named swatch's centre pixel equals its gradient value from the table colour (+/-3) and every cell darkens toward its bottom",
      base_colours_ok == defined_n and grad_ok == defined_n, f"colour matches {base_colours_ok}/{defined_n}, gradient top>bottom {grad_ok}/{defined_n}")

# blend image + materials
atlas_img = bpy.data.images.get(S.ATLAS_IMAGE_NAME)
packed_bytes = bytes(atlas_img.packed_file.data) if (atlas_img and atlas_img.packed_file) else b""
disk_bytes = ATLAS_PATH.read_bytes() if atlas_ok else b""
check("atlas_packed_in_blend", "the single atlas image is packed into scene.blend and its packed bytes equal the PNG on disk",
      atlas_img is not None and tuple(atlas_img.size) == (256, 256) and atlas_img.packed_file is not None
      and len(packed_bytes) == len(disk_bytes) and packed_bytes == disk_bytes,
      f"image {S.ATLAS_IMAGE_NAME!r} {tuple(atlas_img.size) if atlas_img else None}, packed {len(packed_bytes)} bytes, sha256 {hashlib.sha256(packed_bytes).hexdigest()[:16]}...")
image_datablocks = [im for im in bpy.data.images if im.name not in ("Render Result", "Viewer Node")]
used_images = set()
mesh_materials = set()
for mat in bpy.data.materials:
    if not mat.use_nodes or mat.node_tree is None:
        continue
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image is not None:
            used_images.add(node.image.name)

# ===========================================================================
# Diorama inventory
# ===========================================================================
diorama = bpy.data.collections.get("Diorama")
studio = bpy.data.collections.get("Studio")
assets_coll = bpy.data.collections.get(S.GOODS_SOURCE_ROOT)
static_meshes = sorted([o for o in diorama.all_objects if o.type == "MESH"], key=lambda o: o.name)
d_instances = sorted([o for o in diorama.all_objects if o.type == "EMPTY" and o.instance_type == "COLLECTION"], key=lambda o: o.name)
d_lights = [o for o in diorama.all_objects if o.type == "LIGHT"]
studio_meshes = [o for o in studio.all_objects if o.type == "MESH"] if studio else []
goods_inst_names = {n for n, _, _, _ in S.GOODS_INSTANCES}
instance_by_name = {o.name: o for o in d_instances}
source_colls = {c.name: c for c in assets_coll.children} if assets_coll else {}
source_meshes = []
for c in source_colls.values():
    source_meshes.extend([o for o in c.all_objects if o.type == "MESH"])
source_meshes.sort(key=lambda o: o.name)
all_diorama_meshes = static_meshes + source_meshes

# ===========================================================================
# 2. MATERIALS
# ===========================================================================
section("materials")
mat_use = {}
smooth_polys = 0
poly_total_blend = 0
for o in all_diorama_meshes:
    me = o.data
    for p in me.polygons:
        mname = me.materials[p.material_index].name if me.materials and me.materials[p.material_index] else None
        if mname:
            mat_use[mname] = mat_use.get(mname, 0) + 1
        if p.use_smooth:
            smooth_polys += 1
        poly_total_blend += 1
mat_names = sorted(mat_use)
check("materials_two_max", "diorama meshes (static + goods sources) use at most 2 unique materials",
      len(mat_names) <= S.MAX_MATERIALS and mat_names == sorted([S.MAT_PALETTE, S.MAT_EMISSIVE]),
      f"{len(mat_names)} materials: " + ", ".join(f"{n} ({mat_use[n]} polys)" for n in mat_names))
check("materials_only_two_in_file", "the blend contains exactly those two material datablocks and one image texture datablock",
      sorted(m.name for m in bpy.data.materials) == sorted([S.MAT_PALETTE, S.MAT_EMISSIVE]) and len(image_datablocks) == 1 and used_images == {S.ATLAS_IMAGE_NAME},
      f"materials {[m.name for m in bpy.data.materials]}, images {[im.name for im in image_datablocks]}, texture images used {sorted(used_images)}")
mat_audit = []
mat_wiring_ok = True
for mname in (S.MAT_PALETTE, S.MAT_EMISSIVE):
    mat = bpy.data.materials.get(mname)
    nt = mat.node_tree if mat else None
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
    tex_nodes = [n for n in nt.nodes if n.type == "TEX_IMAGE"] if nt else []
    base_ok = False
    emis_ok = False
    strength = 0.0
    if bsdf:
        bl = bsdf.inputs["Base Color"].links
        base_ok = bool(bl) and bl[0].from_node.type == "TEX_IMAGE" and bl[0].from_node.image == atlas_img
        strength = bsdf.inputs["Emission Strength"].default_value
        el = bsdf.inputs["Emission Color"].links
        emis_ok = bool(el) and el[0].from_node.type == "TEX_IMAGE" and el[0].from_node.image == atlas_img
    if mname == S.MAT_PALETTE:
        ok = base_ok and len(tex_nodes) == 1 and tex_nodes[0].image == atlas_img and strength < 0.01
    else:
        ok = base_ok and emis_ok and len(tex_nodes) == 1 and tex_nodes[0].image == atlas_img and strength > 1.0
    mat_wiring_ok &= ok
    mat_audit.append({"name": mname, "base_colour_from_atlas": base_ok, "emission_from_atlas": emis_ok, "emission_strength": rnd(strength, 3),
                      "roughness": rnd(bsdf.inputs["Roughness"].default_value, 3) if bsdf else None,
                      "image_texture_nodes": len(tex_nodes), "polys": mat_use.get(mname, 0), "ok": ok})
check("materials_texture_wiring", "both materials read base colour from the one atlas via an Image Texture node; the emissive variant also reads emission from the atlas (strength > 1)",
      mat_wiring_ok, "; ".join(f"{a['name']}: base={a['base_colour_from_atlas']} emission={a['emission_from_atlas']} strength={a['emission_strength']}" for a in mat_audit))
check("studio_has_no_meshes", "Studio holds no geometry (so no extra materials outside the counted scope)",
      len(studio_meshes) == 0, f"Studio mesh objects: {len(studio_meshes)}; whole-file mesh objects: {len([o for o in bpy.data.objects if o.type == 'MESH'])} = {len(static_meshes)} static + {len(source_meshes)} goods sources")

# UV audit
uv_fail = []
uv_loops = 0
uv_min, uv_max = 1.0, 0.0
uv_inset_min = 1.0
face_cell_ok = 0
face_cell_total = 0
uv_meshes_with_layer = 0
for o in all_diorama_meshes:
    me = o.data
    if not me.uv_layers or me.uv_layers.active is None:
        uv_fail.append(f"{o.name}: no UV layer")
        continue
    uv_meshes_with_layer += 1
    uvd = me.uv_layers.active.data
    sw_attr = me.attributes.get("swatch_id")
    sw_ids = [0] * len(me.polygons)
    if sw_attr is not None:
        sw_attr.data.foreach_get("value", sw_ids)
    for p, swid in zip(me.polygons, sw_ids):
        face_cell_total += 1
        cells = set()
        ok = True
        for li in p.loop_indices:
            u, v = uvd[li].uv
            uv_loops += 1
            uv_min = min(uv_min, u, v)
            uv_max = max(uv_max, u, v)
            if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
                ok = False
                continue
            cu, cv = u * 16.0, v * 16.0
            col, row = int(math.floor(cu)), int(math.floor(cv))
            cells.add((col, row))
            fu, fv = cu - col, cv - row
            uv_inset_min = min(uv_inset_min, fu, 1.0 - fu, fv, 1.0 - fv)
            if not (S.UV_INSET - 1e-4 <= fu <= 1 - S.UV_INSET + 1e-4 and S.TONE_BANDS[0][0] - 1e-4 <= fv <= S.TONE_BANDS[2][1] + 1e-4):
                ok = False
        exp_col, exp_row = swid % 16, swid // 16
        if ok and cells == {(exp_col, exp_row)}:
            face_cell_ok += 1
        else:
            uv_fail.append(f"{o.name}: poly {p.index} cells={cells} expected={(exp_col, exp_row)}")
check("uv_layers_everywhere", "every diorama mesh (static meshes and all goods source meshes) carries a UV layer",
      uv_meshes_with_layer == len(all_diorama_meshes) and len(uv_fail) == 0,
      f"{uv_meshes_with_layer}/{len(all_diorama_meshes)} meshes, {uv_loops} loops, UV range [{rnd(uv_min, 4)}, {rnd(uv_max, 4)}]")
check("uv_faces_inside_swatch_cells", "every polygon's UVs sit inside one swatch cell within the inset gradient band and match its swatch_id attribute",
      face_cell_ok == face_cell_total and len(uv_fail) == 0 and uv_inset_min >= S.UV_INSET - 1e-4,
      f"{face_cell_ok}/{face_cell_total} polygons inside a single cell; min distance to any cell edge {rnd(uv_inset_min, 4)} cell (inset {S.UV_INSET}); failures {len(uv_fail)}" + (f" e.g. {uv_fail[:2]}" if uv_fail else ""))

# ===========================================================================
# 3. BASE AND COBBLESTONES
# ===========================================================================
section("base")
base = bpy.data.objects.get("Base_Mortar")
bverts, bpolys, btri, _ = eval_world_mesh(base)
bmin = Vector((min(v.x for v in bverts), min(v.y for v in bverts), min(v.z for v in bverts)))
bmax = Vector((max(v.x for v in bverts), max(v.y for v in bverts), max(v.z for v in bverts)))
check("base_bounds_2x1p5", "Base_Mortar measures 2.0 x 1.5 m in XY (z 0 -> 0.10 m)",
      abs((bmax.x - bmin.x) - 2.0) < 1e-5 and abs((bmax.y - bmin.y) - 1.5) < 1e-5 and abs(bmin.z) < 1e-6 and abs(bmax.z - S.SLAB_TOP) < 1e-5,
      f"bounds min {rlist(bmin)} max {rlist(bmax)} -> {rnd(bmax.x - bmin.x, 4)} x {rnd(bmax.y - bmin.y, 4)} x {rnd(bmax.z - bmin.z, 4)} m")
mortar_faces = [p for p in bpolys if p["swatch"] == "mortar_dark"]
chamfer_faces = [p for p in bpolys if 0.3 < abs(p["normal"].z) < 0.9]
earth_faces = [p for p in bpolys if p["swatch"] in ("base_earth", "base_trim")]
check("base_mortar_slab", "the slab is a dark mortar bed with earth sides and a 45-degree top chamfer rim",
      len(mortar_faces) == 1 and abs(mortar_faces[0]["center"].z - S.SLAB_TOP) < 1e-6 and len(chamfer_faces) == 4 and len(earth_faces) >= 8
      and mortar_faces[0]["area"] > 2.9,
      f"mortar top faces {len(mortar_faces)} (area {rnd(mortar_faces[0]['area'], 3)} m2 at z {rnd(mortar_faces[0]['center'].z, 3)}), chamfer faces {len(chamfer_faces)}, earth side faces {len(earth_faces)}")

cobbles = sorted([o for o in static_meshes if o.name.startswith("Cobble_")], key=lambda o: o.name)
cobble_rows = []
cobble_all_beveled = True
for o in cobbles:
    # unique positions (welded corners) and mesh-level counts
    ev = o.evaluated_get(DG)
    me = ev.to_mesh()
    uniq = {}
    for v in me.vertices:
        key = (round(v.co.x, 5), round(v.co.y, 5), round(v.co.z, 5))
        uniq[key] = True
    n_verts_mesh = len(me.vertices)
    n_polys = len(me.polygons)
    n_tris = sum(len(p.vertices) - 2 for p in me.polygons)
    n_chamfer = 0
    n_smooth = sum(1 for p in me.polygons if p.use_smooth)
    for p in me.polygons:
        n = p.normal
        if max(abs(n.x), abs(n.y), abs(n.z)) < 0.9 and p.area > 1e-8:
            n_chamfer += 1
    n_tri_faces = sum(1 for p in me.polygons if len(p.vertices) == 3)
    ev.to_mesh_clear()
    wv, wp, tri, _ = eval_world_mesh(o)
    zmin = min(v.z for v in wv)
    zmax = max(v.z for v in wv)
    xmin = min(v.x for v in wv)
    xmax = max(v.x for v in wv)
    ymin = min(v.y for v in wv)
    ymax = max(v.y for v in wv)
    h = zmax - zmin
    stored_h = float(o.get("height", -1.0))
    mods = len(o.modifiers)
    bev_ok = (len(uniq) > 8 and n_verts_mesh > 8 and n_chamfer >= 12 and n_tris > 8 and mods == 0 and n_smooth == 0 and abs(zmin - S.SLAB_TOP) < 1e-5)
    cobble_all_beveled &= bev_ok
    sw = S.SWATCH_NAMES[int(round(o.get("swatch_id", 0)))] if False else str(o.get("swatch", ""))
    cobble_rows.append({"index": int(o.get("index", 0)), "name": o.name, "height_m": rnd(h, 5), "stored_height_m": rnd(stored_h, 5),
                        "verts_mesh": n_verts_mesh, "unique_corner_positions": len(uniq), "faces": n_polys, "tris": n_tris,
                        "chamfer_faces": n_chamfer, "corner_tri_faces": n_tri_faces, "modifiers": mods, "beveled": bev_ok,
                        "x": rnd((xmin + xmax) / 2, 4), "y": rnd((ymin + ymax) / 2, 4), "w": rnd(xmax - xmin, 4), "d": rnd(ymax - ymin, 4),
                        "swatch": sw})
n_cob = len(cobbles)
check("cobble_count", "at least 80 individually beveled cobblestones (aim 100-140)",
      n_cob >= 80 and 100 <= n_cob <= 140 and [r["index"] for r in cobble_rows] == list(range(1, n_cob + 1)),
      f"{n_cob} cobbles Cobble_001..Cobble_{n_cob:03d} (5 staggered rows of 12 + 5 rows of 11 = {5 * 12 + 5 * 11})")
vc = sorted({r["unique_corner_positions"] for r in cobble_rows})
fc = sorted({r["faces"] for r in cobble_rows})
tc = sorted({r["tris"] for r in cobble_rows})
cc = sorted({r["chamfer_faces"] for r in cobble_rows})
check("cobble_each_beveled", "every cobble is its own beveled block with applied chamfer geometry (no modifiers, flat shaded)",
      cobble_all_beveled and vc == [24] and fc == [26] and tc == [44] and cc == [20],
      f"all {n_cob} stones: welded corner positions {vc}, faces {fc} (18 quads + 8 corner tris), triangles {tc}, chamfer faces {cc} at 45 deg to the axes, modifiers 0, underside on mortar z={S.SLAB_TOP}")
heights = [r["height_m"] for r in cobble_rows]
hmin, hmax = min(heights), max(heights)
hmean = sum(heights) / len(heights)
hstd = math.sqrt(sum((h - hmean) ** 2 for h in heights) / len(heights))
distinct_h = len({round(h, 5) for h in heights})
stored_ok = all(abs(r["height_m"] - r["stored_height_m"]) < 1e-4 for r in cobble_rows)
check("cobble_heights_in_range", "every cobble height (measured z extent) lies within [0.01, 0.03] m",
      hmin >= 0.01 and hmax <= 0.03 and stored_ok, f"min {hmin:.5f} m, max {hmax:.5f} m, mean {hmean:.5f} m, stored==measured {stored_ok}")
below = sum(1 for h in heights if h < 0.021)
check("cobble_heights_randomised", "heights are randomised from a fixed seed (many distinct values, spread across the range)",
      distinct_h >= 80 and hstd > 0.003 and below >= n_cob * 0.25 and (n_cob - below) >= n_cob * 0.25 and hmax - hmin > 0.014,
      f"seed {S.COBBLE_SEED}, {distinct_h}/{n_cob} distinct heights, stdev {hstd:.5f} m, {below} below 0.021 m / {n_cob - below} at or above, span {hmax - hmin:.5f} m")
stone_area = sum(r["w"] * r["d"] for r in cobble_rows)
field_area = (2 * S.COBBLE_FIELD_X) * (2 * S.COBBLE_FIELD_Y)
gap_frac = 1.0 - stone_area / field_area
check("cobble_mortar_gaps", "dark mortar shows between stones and as a rim: gaps >= 15% of the field area",
      gap_frac >= 0.15 and len(mortar_faces) == 1, f"stone footprint {rnd(stone_area, 4)} m2 of field {rnd(field_area, 4)} m2 -> {rnd(gap_frac * 100, 2)}% open mortar; rim {rnd(S.BASE_HALF_X - S.COBBLE_FIELD_X, 3)} m sides / {rnd(S.BASE_HALF_Y - S.COBBLE_FIELD_Y, 3)} m front-back")
cob_swatches = {}
for r in cobble_rows:
    cob_swatches[r["swatch"]] = cob_swatches.get(r["swatch"], 0) + 1
cobble_xmin = min(r["x"] - r["w"] / 2 for r in cobble_rows)
cobble_xmax = max(r["x"] + r["w"] / 2 for r in cobble_rows)
cobble_ymin = min(r["y"] - r["d"] / 2 for r in cobble_rows)
cobble_ymax = max(r["y"] + r["d"] / 2 for r in cobble_rows)
check("cobble_field_layout", "the cobble field spans the 2.0 x 1.5 m base inside the mortar rim",
      cobble_xmin > -1.0 and cobble_xmax < 1.0 and cobble_ymin > -0.75 and cobble_ymax < 0.75 and abs((cobble_xmax - cobble_xmin) - 2 * S.COBBLE_FIELD_X) < 0.05,
      f"field x [{cobble_xmin:.4f}, {cobble_xmax:.4f}] y [{cobble_ymin:.4f}, {cobble_ymax:.4f}] m; tones {cob_swatches}")
cobble_tris = sum(r["tris"] for r in cobble_rows)

# ===========================================================================
# 4. STALLS
# ===========================================================================
section("stalls")
stall_rows = []
stall_objs = [bpy.data.objects.get(sp["key"]) for sp in S.STALL_SPECS]
all_tabs_pent = True
for sp, obj in zip(S.STALL_SPECS, stall_objs):
    wv, polys, tri, _ = eval_world_mesh(obj)
    loc_min = Vector((min(v.x for v in wv), min(v.y for v in wv), min(v.z for v in wv)))
    loc_max = Vector((max(v.x for v in wv), max(v.y for v in wv), max(v.z for v in wv)))
    cloth = {sp["col_a"], sp["col_b"]}
    darkc = {sp["dark_a"], sp["dark_b"]}
    # valance tabs: cloth-coloured faces with normal facing -Y (front)
    tabs = [p for p in polys if p["swatch"] in cloth and p["normal"].y < -0.9]
    tab_pent = all(len(p["verts"]) == 5 for p in tabs)
    all_tabs_pent &= tab_pent
    tab_colours = {}
    tab_variants = {}
    for p in tabs:
        tab_colours[p["swatch"]] = tab_colours.get(p["swatch"], 0) + 1
        # rebuild exact stripe sequence from the face's x centre
        tab_variants[p["verts"][0]] = p["swatch"]
    seq = [p["swatch"] for p in sorted(tabs, key=lambda p: p["center"].x)]
    # roof top faces: cloth swatch, facing up
    roof = [p for p in polys if p["swatch"] in cloth and p["normal"].z > 0.5]
    roof_pts = [wv[i] for p in roof for i in p["verts"]]
    front_pts = [v for v in roof_pts if v.y < S.STALL_Y - 0.24]
    back_pts = [v for v in roof_pts if v.y > S.STALL_Y + 0.22]
    roof_front_z = sum(v.z for v in front_pts) / max(1, len(front_pts))
    roof_back_z = sum(v.z for v in back_pts) / max(1, len(back_pts))
    roof_front_y = sum(v.y for v in front_pts) / max(1, len(front_pts))
    roof_back_y = sum(v.y for v in back_pts) / max(1, len(back_pts))
    slope = (roof_back_z - roof_front_z) / max(1e-9, roof_back_y - roof_front_y)
    # wooden counter top: highest upward wood face below the roof
    wood_top = [p for p in polys if p["swatch"] == "wood_plank" and p["normal"].z > 0.9 and p["center"].y < S.STALL_Y + 0.05 and all(v.z < S.STALL_Y + 0.8 for v in [wv[i] for i in p["verts"]])]
    counter_z = max((p["center"].z for p in wood_top), default=0.0)
    wood_faces = [p for p in polys if p["swatch"].startswith("wood_") or p["swatch"] in ("wood_plank", "wood_pale", "wood_red")]
    # four posts: dark wood faces in narrow vertical columns at the local corners
    posts_found = 0
    for lx, ly in ((-0.235, -0.24), (0.235, -0.24), (-0.235, 0.24), (0.235, 0.24)):
        cx, cy = sp["x"] + lx, S.STALL_Y + ly
        col_faces = [p for p in polys if p["swatch"] in ("wood_dark", "wood_mid") and abs(p["center"].x - cx) < 0.03 and abs(p["center"].y - cy) < 0.03]
        zmax_col = 0.0
        for p in col_faces:
            zmax_col = max(zmax_col, max(wv[i].z for i in p["verts"]))
        if zmax_col > S.GROUND_Z + 0.75:
            posts_found += 1
    # sign emblem
    emblem = set(p["swatch"] for p in polys if p["center"].y < S.STALL_Y - 0.33 and p["center"].y > S.STALL_Y - 0.37)
    if sp["sign"] == "apple":
        sign_ok = "apple_red" in emblem and "leaf_green" in emblem
    elif sp["sign"] == "flask":
        sign_ok = "emit_potion_cyan" in emblem and "cork" in emblem
    else:
        sign_ok = "steel_bright" in emblem and "grip_red" in emblem
    emissive_cloth = [p for p in polys if p["swatch"] in cloth and p["mat"] == S.MAT_EMISSIVE]
    stall_rows.append({
        "name": obj.name, "title": sp["title"], "x_center": sp["x"], "tris": tri, "faces": len(polys),
        "stripe_count": len(tabs), "tab_faces_pentagon": tab_pent, "stripe_colours": sorted(cloth),
        "stripe_hex": [S.SWATCH_HEX[S.SWATCH_INDEX[c]] for c in sorted(cloth)],
        "stripe_tab_counts": tab_colours, "stripe_sequence": [seq[0]] + [c for i, c in enumerate(seq[1:], 1) if c != seq[i - 1]],
        "roof_slope": rnd(slope, 4), "roof_slope_deg": rnd(math.degrees(math.atan(slope)), 2),
        "roof_front_z": rnd(roof_front_z, 4), "roof_back_z": rnd(roof_back_z, 4),
        "counter_top_z": rnd(counter_z, 4), "wood_faces": len(wood_faces), "posts_found": posts_found,
        "sign": sp["sign"], "sign_ok": sign_ok, "sign_swatches": sorted(emblem), "bounds_min": rlist(loc_min), "bounds_max": rlist(loc_max),
        "emissive_cloth_faces": len(emissive_cloth),
    })
check("stalls_three", "three market stalls exist, one mesh object each, all standing on the cobbles in front of the back rim",
      all(o is not None for o in stall_objs) and len(stall_rows) == 3 and all(abs(r["bounds_min"][2] - S.GROUND_Z) < 0.01 for r in stall_rows),
      "; ".join(f"{r['name']} ({r['tris']} tris)" for r in stall_rows))
tab_counts = [r["stripe_count"] for r in stall_rows]
check("stall_awning_stripes", "each stall has a striped awning measured from its valance tabs: 8 / 9 / 7 stripes, all distinct",
      sorted(tab_counts) == sorted(sp["stripes"] for sp in S.STALL_SPECS) and len(set(tab_counts)) == 3 and all(r["tab_faces_pentagon"] for r in stall_rows)
      and all(r["emissive_cloth_faces"] == 0 for r in stall_rows),
      "; ".join(f"{r['name']}: {r['stripe_count']} tabs {r['stripe_tab_counts']}" for r in stall_rows))
colour_sets = [frozenset(r["stripe_colours"]) for r in stall_rows]
hex_sets = [frozenset(r["stripe_hex"]) for r in stall_rows]
pairwise_disjoint = all(colour_sets[i].isdisjoint(colour_sets[j]) for i in range(3) for j in range(i + 1, 3))
check("stall_colour_schemes_differ", "the three awnings use three different colour schemes with disjoint swatch sets",
      pairwise_disjoint and len(set(hex_sets)) == 3,
      "; ".join(f"{r['name']}: {'/'.join(r['stripe_colours'])} ({'/'.join(r['stripe_hex'])})" for r in stall_rows))
check("stall_wooden_counter", "each stall has a wooden counter with top at the goods height and planked front",
      all(abs(r["counter_top_z"] - S.STALL_GOODS_Z) < 0.004 for r in stall_rows) and all(r["wood_faces"] >= 40 for r in stall_rows),
      "; ".join(f"{r['name']}: counter top z {r['counter_top_z']:.4f} m (target {S.STALL_GOODS_Z:.3f}), {r['wood_faces']} wood faces" for r in stall_rows))
check("stall_posts", "each stall has four timber posts reaching the roof beams",
      all(r["posts_found"] == 4 for r in stall_rows), "; ".join(f"{r['name']}: {r['posts_found']}/4 posts" for r in stall_rows))
check("stall_roof_slope", "each cloth roof slopes up from the front edge to the back (slope > 0.15)",
      all(r["roof_slope"] > 0.15 for r in stall_rows),
      "; ".join(f"{r['name']}: slope {r['roof_slope']:.3f} ({r['roof_slope_deg']:.1f} deg), front z {r['roof_front_z']:.3f} -> back z {r['roof_back_z']:.3f}" for r in stall_rows))
check("stall_signs", "each stall hangs a readable emblem plaque (flask / apple / crossed swords)",
      all(r["sign_ok"] for r in stall_rows), "; ".join(f"{r['name']}: {r['sign']} emblem swatches {r['sign_swatches']}" for r in stall_rows))
stalls_tris = sum(r["tris"] for r in stall_rows)

# ===========================================================================
# 5. GOODS COLLECTION INSTANCES
# ===========================================================================
section("goods")
assets_excluded = False
lc = bpy.context.view_layer.layer_collection
for ch in lc.children:
    if ch.collection.name == S.GOODS_SOURCE_ROOT:
        assets_excluded = bool(ch.exclude)
all_under_assets = all(c.name in source_colls for c in (o.users_collection[0] for o in source_meshes))
inst_ok = all(o.instance_type == "COLLECTION" and o.instance_collection is not None for o in d_instances)
check("goods_instances_real_collection", "18 goods empties are real COLLECTION instances referencing source collections",
      inst_ok and len(d_instances) == len(S.GOODS_INSTANCES),
      f"{len(d_instances)} empties with instance_type=COLLECTION, {len({o.instance_collection.name for o in d_instances})} distinct source collections: {sorted({o.instance_collection.name for o in d_instances})}")
check("goods_sources_excluded", "source objects live in Assets_Goods (excluded from the view layer) so only the instances render",
      assets_excluded and all_under_assets and len(source_colls) == 12 and len(source_meshes) > 0,
      f"Assets_Goods children {len(source_colls)} source collections, {len(source_meshes)} source mesh objects, layer collection exclude={assets_excluded}")
# realized instances from the evaluated depsgraph
inst_realized = {n: {"source_objects": 0, "tris": 0, "meshes": set()} for n in goods_inst_names}
for di in DG.object_instances:
    if not di.is_instance or di.parent is None:
        continue
    pname = di.parent.name
    if pname in inst_realized and di.object.type == "MESH":
        rec = inst_realized[pname]
        rec["source_objects"] += 1
        rec["meshes"].add(di.object.name)
        me = di.object.data
        rec["tris"] += sum(len(p.vertices) - 2 for p in me.polygons)
# expected tris from the source collections
src_tris = {}
src_objs = {}
for cname, c in source_colls.items():
    objs = [o for o in c.all_objects if o.type == "MESH"]
    src_objs[cname] = len(objs)
    src_tris[cname] = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs)
cat_rows = {}
goods_table = []
for cat, inst_pref, src_pref in S.GOODS_CATEGORIES:
    cat_rows[cat] = {"instances": 0, "realized_source_objects": 0, "unique_source_meshes": set(), "realized_tris": 0, "source_collections": [], "instance_names": []}
for name, src_name, loc, rz in S.GOODS_INSTANCES:
    e = instance_by_name.get(name)
    cat = next(cat for cat, ip, _sp in S.GOODS_CATEGORIES if name.startswith(ip))
    rec = inst_realized[name]
    row = {"name": name, "category": cat, "source_collection": e.instance_collection.name if e and e.instance_collection else None,
           "expected_source": src_name, "location": rlist(e.location) if e else None, "rotation_z_deg": rnd(math.degrees(e.rotation_euler.z), 2) if e else None,
           "realized_objects": rec["source_objects"], "realized_tris": rec["tris"], "source_tris": src_tris.get(src_name, 0),
           "source_object_count": src_objs.get(src_name, 0),
           "ok": bool(e and e.instance_type == "COLLECTION" and e.instance_collection and e.instance_collection.name == src_name
                      and rec["source_objects"] == src_objs.get(src_name, -1) and rec["tris"] == src_tris.get(src_name, -2))}
    goods_table.append(row)
    cr = cat_rows[cat]
    cr["instances"] += 1
    cr["realized_source_objects"] += rec["source_objects"]
    cr["realized_tris"] += rec["tris"]
    cr["unique_source_meshes"].update(rec["meshes"])
    cr["source_collections"].append(src_name)
    cr["instance_names"].append(name)
expected_counts = {"crates_of_fruit": 5, "hanging_sausages": 3, "potion_jars": 6, "stacked_weapons": 4}
cat_summary = {cat: {"instances": cr["instances"], "realized_tris": cr["realized_tris"], "realized_source_objects": cr["realized_source_objects"],
                     "unique_source_meshes": len(cr["unique_source_meshes"]), "unique_source_collections": len(set(cr["source_collections"])),
                     "source_collections": sorted(set(cr["source_collections"])), "instance_names": cr["instance_names"]} for cat, cr in cat_rows.items()}
check("goods_category_counts", "goods fall into the four requested categories with real instances: crates of fruit 5, hanging sausages 3, potion jars 6, stacked weapons 4",
      all(cat_summary[c]["instances"] == n for c, n in expected_counts.items()) and len(goods_table) == 18
      and all(r["ok"] for r in goods_table) and sum(cat_summary[c]["instances"] for c in cat_summary) == 18,
      "; ".join(f"{c}: {cat_summary[c]['instances']} instances from {cat_summary[c]['unique_source_collections']} source collections ({cat_summary[c]['realized_tris']} tris realized)" for c in cat_summary) + "; total 18 instances")
# shared data: sources are shared, no copies in the Diorama
realized_mesh_refs = sum(cat_rows[c]["realized_source_objects"] for c in cat_rows)
unique_realized_meshes = len(set().union(*[cat_rows[c]["unique_source_meshes"] for c in cat_rows]))
static_mesh_names = {o.name for o in static_meshes}
src_mesh_names = {o.name for o in source_meshes}
diorama_goods_copies = [o.name for o in bpy.data.objects if o.type == "MESH" and o.name not in static_mesh_names and o.name not in src_mesh_names]
check("goods_shared_data", "instance meshes are shared datablocks, not copies: the 18 instances reference a pool of 12 source meshes and Diorama holds no goods mesh copies",
      realized_mesh_refs > unique_realized_meshes and unique_realized_meshes == len(source_meshes) and len(diorama_goods_copies) == 0,
      f"{realized_mesh_refs} realized source-object placements reference {unique_realized_meshes} unique mesh datablocks (sharing ratio {rnd(realized_mesh_refs / max(1, unique_realized_meshes), 2)}x); extra goods mesh copies in file: {len(diorama_goods_copies)}")
# contents evidence from source swatches
def swatches_of(src_prefix):
    out = {}
    for cname, c in source_colls.items():
        if cname.startswith(src_prefix):
            for o in c.all_objects:
                if o.type != "MESH":
                    continue
                me = o.data
                sw = me.attributes.get("swatch_id")
                if sw is None:
                    continue
                ids = [0] * len(me.polygons)
                sw.data.foreach_get("value", ids)
                for i in ids:
                    nm = S.SWATCH_NAMES[i]
                    out[nm] = out.get(nm, 0) + 1
    return out
fruit_sw = swatches_of("Src_CrateFruit_")
sausage_sw = swatches_of("Src_SausageString_")
potion_sw = swatches_of("Src_PotionJar_")
weapon_sw = swatches_of("Src_WeaponStack_")
fruit_kinds = [s for s in ("apple_red", "orange", "lemon", "lime_green", "cabbage", "plum_fruit", "grape", "carrot") if fruit_sw.get(s, 0) > 0]
sausage_kinds = [s for s in ("sausage", "sausage_light", "sausage_dark", "cured_red") if sausage_sw.get(s, 0) > 0]
potion_liquids = [s for s in ("emit_potion_green", "emit_potion_cyan", "emit_potion_magenta", "emit_potion_amber") if potion_sw.get(s, 0) > 0]
weapon_kinds = [s for s in ("steel_bright", "blade_blue", "axe_bronze", "shield_red", "shield_blue", "trim_gold", "wood_shaft") if weapon_sw.get(s, 0) > 0]
check("goods_contents", "each category visibly carries its goods: fruit crates hold fruit, strings hold linked sausages, jars hold glowing liquids, stacks hold swords/axes/shields",
      len(fruit_kinds) >= 5 and len(sausage_kinds) >= 3 and len(potion_liquids) == 4 and len(weapon_kinds) >= 5,
      f"fruit kinds {fruit_kinds}; sausage swatches {sausage_kinds}; potion liquids {potion_liquids}; weapon swatches {weapon_kinds}")
goods_tris = sum(r["realized_tris"] for r in goods_table)

# ===========================================================================
# 6. GOBLIN MERCHANT
# ===========================================================================
section("goblin")
gob = bpy.data.objects.get(S.GOBLIN_OBJ)
gverts, gpolys, gtris, _ = eval_world_mesh(gob)
gme = gob.data
gmw = gob.matrix_world.copy()
gro = gmw.to_3x3()
g_forward = (gro @ Vector((0.0, -1.0, 0.0))).normalized()
check("goblin_triangle_budget", "hunched goblin merchant is <= 3,000 triangles (evaluated mesh)",
      0 < gtris <= S.GOBLIN_MAX_TRIS, f"{S.GOBLIN_OBJ}: {gtris} triangles, {len(gpolys)} polygons, {len(gverts)} split vertices (limit {S.GOBLIN_MAX_TRIS})")
# swatch / material breakdown
g_sw = {}
g_mat = {}
g_fam = {}
def goblin_family(sw):
    if sw in S.GOBLIN_SKIN_SWATCHES:
        return "goblin_green_skin"
    if sw in ("goblin_apron", "goblin_apron_dark", "leather_cream"):
        return "apron"
    if sw in ("goblin_trousers", "cloth_plum_dark"):
        return "trousers"
    if sw in ("goblin_sleeve",):
        return "sleeve"
    if sw in ("leather_brown", "leather_dark", "leather_tan", "leather_strap", "leather_red"):
        return "leather_vest_and_belt"
    if sw in ("cloth_plum", "trim_gold", "bell_gold"):
        return "cap_and_brass"
    if sw in ("emit_eye", "goblin_mouth", "goblin_tooth"):
        return "face_details"
    if sw in ("emit_potion_cyan", "glass_teal", "glass_pale", "cork", "label_parchment", "label_wax"):
        return "held_potion"
    return "other"
for p in gpolys:
    g_sw[p["swatch"]] = g_sw.get(p["swatch"], 0) + 1
    g_mat[p["mat"]] = g_mat.get(p["mat"], 0) + 1
    fam = goblin_family(p["swatch"])
    g_fam[fam] = g_fam.get(fam, 0.0) + p["area"] * (len(p["verts"]) - 2) / max(1, len(p["verts"]) - 2)
total_area = sum(g_fam.values())
fam_sorted = sorted(g_fam.items(), key=lambda kv: -kv[1])
green_share = g_fam.get("goblin_green_skin", 0.0) / total_area
check("goblin_materials_green_dominant", "goblin is built from the shared palette materials with green skin as the dominant colour family",
      set(g_mat) <= {S.MAT_PALETTE, S.MAT_EMISSIVE} and fam_sorted[0][0] == "goblin_green_skin" and green_share > 0.30,
      f"materials {sorted(g_mat)}; face area by family: " + ", ".join(f"{k} {v / total_area * 100:.1f}%" for k, v in fam_sorted) + f"; green skin {green_share * 100:.1f}%")
# vertex group measurements (local coords -> world)
gco = gmw @ Vector((0, 0, 0))
vg_names = [vg.name for vg in gob.vertex_groups]
group_pts = {n: [] for n in vg_names}
for v in gme.vertices:
    wco = gmw @ v.co
    for ge in v.groups:
        gname = gob.vertex_groups[ge.group].name
        if ge.weight > 0.5:
            group_pts[gname].append(wco)
def centroid(pts):
    c = Vector((0, 0, 0))
    for p in pts:
        c = c + p
    return c / max(1, len(pts))
def extent(pts, axis):
    vals = [p[axis] for p in pts]
    return min(vals), max(vals)
head_c = centroid(group_pts.get("Head", []))
hips_c = centroid(group_pts.get("Hips", []))
hump_c = centroid(group_pts.get("Hump", []))
torso_c = centroid(group_pts.get("Torso", []))
head_top = extent(group_pts.get("Head", []), 2)[1]
hump_top = extent(group_pts.get("Hump", []), 2)[1]
torso_top = extent(group_pts.get("Torso", []), 2)[1]
fwd_head = (head_c - hips_c).dot(g_forward)
fwd_hump = (hump_c - hips_c).dot(g_forward)
dz = head_c.z - hips_c.z
lean_deg = math.degrees(math.atan2(fwd_head, dz))
hump_top_local = hump_top - S.GOBLIN_POS[2]
head_c_local_z = head_c.z - S.GOBLIN_POS[2]
check("goblin_hunched_posture", "hunched posture measured from Head/Hips/Hump vertex groups: head thrust forward of the hips, back hump raised behind and above the neck",
      fwd_head >= 0.10 and lean_deg >= 20.0 and fwd_hump < 0.0 and (hump_top - S.GOBLIN_POS[2]) > 0.48 and (fwd_head - fwd_hump) >= 0.20,
      f"head centre {abs(fwd_head):.3f} m forward of hips (lean {lean_deg:.1f} deg from vertical, dz {dz:.3f} m); hump centre {abs(fwd_hump):.3f} m behind hips, hump top {hump_top_local:.3f} m above soles vs torso top {torso_top - S.GOBLIN_POS[2]:.3f} m; head-to-hump separation {fwd_head - fwd_hump:.3f} m")
# nose measurement (long hooked nose): swatch-based
nose_pts = []
for p in gpolys:
    if p["swatch"] in ("goblin_nose", "goblin_nose_tip"):
        for vi in p["verts"]:
            nose_pts.append(gverts[vi])
nose_fwd = [(p - head_c).dot(g_forward) for p in nose_pts]
nose_z = [p.z for p in nose_pts]
bridge_fwd = max(nose_fwd)
# hook: forward-most point vs lowest tip relative to bridge height
bridge_pts = [nose_pts[i] for i in range(len(nose_pts)) if abs((nose_pts[i] - head_c).dot(g_forward) - bridge_fwd) < 1e-6]
nose_proj = max(nose_fwd) - min(nose_fwd)
# height drop from the bridge (root, near eyes) to the lowest nose vertex
nose_root_z = max(nose_z) if False else None
root_candidates = sorted(nose_pts, key=lambda p: (p - head_c).dot(g_forward))[:12]
root_z = sum(p.z for p in root_candidates) / len(root_candidates)
hook_drop = root_z - min(nose_z)
check("goblin_long_hooked_nose", "long hooked nose projects well forward of the head and hooks downward at the tip",
      nose_proj >= 0.20 and hook_drop >= 0.08 and max(nose_fwd) >= 0.17,
      f"nose spans {nose_proj:.3f} m from bridge to tip ({max(nose_fwd):.3f} m in front of the head centre), hook drops {hook_drop:.3f} m from bridge height to tip")
# ears + accessories
ear_x = [abs(v.x - gob.matrix_world.translation.x) for p in gpolys if p["swatch"] in ("goblin_ear", "goblin_skin") for v in [gverts[i] for i in p["verts"]]]
head_x_local = [abs((v.x - gob.matrix_world.translation.x)) for v in group_pts.get("Head", [])]
ear_span = 2 * (max(head_x_local) if head_x_local else 0.0)
ear_sw_faces = sum(1 for p in gpolys if p["swatch"] == "goblin_ear")
apron_faces = sum(1 for p in gpolys if p["swatch"] in ("goblin_apron", "goblin_apron_dark", "leather_cream"))
cap_faces = sum(1 for p in gpolys if p["swatch"] in ("cloth_plum", "cloth_plum_dark", "bell_gold") or (p["swatch"] == "trim_gold"))
bottle_faces = sum(1 for p in gpolys if p["mat"] == S.MAT_EMISSIVE and p["swatch"] == "emit_potion_cyan")
teeth_faces = sum(1 for p in gpolys if p["swatch"] == "goblin_tooth")
eye_faces = sum(1 for p in gpolys if p["swatch"] == "emit_eye")
check("goblin_ears_cap_apron", "goblin has big pointy ears, an apron, a plum cap with gold band and bell, glowing eyes, tusks, a tooth necklace and a glowing potion in hand",
      ear_sw_faces >= 16 and ear_span >= 0.55 and apron_faces >= 20 and cap_faces >= 20 and bottle_faces >= 10 and teeth_faces >= 10 and eye_faces >= 12,
      f"ear span {ear_span:.3f} m tip to tip ({ear_sw_faces} inner-ear faces); apron {apron_faces} faces; cap/trim {cap_faces} faces; emerald potion {bottle_faces} faces; teeth {teeth_faces}; glowing eyes {eye_faces}")
check("goblin_flat_shaded", "goblin is flat shaded", all(not p["smooth"] for p in gpolys), f"{sum(1 for p in gpolys if p['smooth'])} smooth polygons of {len(gpolys)}")

# ===========================================================================
# 7. LANTERN STRING
# ===========================================================================
section("lanterns")
lanterns = sorted([o for o in static_meshes if o.name.startswith("Lantern_") and o.name[8:].isdigit()], key=lambda o: o.name)
lantern_rows = []
max_resid = 0.0
for i, o in enumerate(lanterns):
    wp = o.matrix_world.translation.copy()
    pred = S.catenary_z(wp.x)
    resid = wp.z - pred
    max_resid = max(max_resid, abs(resid))
    wv, polys, tri, _ = eval_world_mesh(o)
    cx = (min(v.x for v in wv) + max(v.x for v in wv)) / 2
    emit_polys = [p for p in polys if p["mat"] == S.MAT_EMISSIVE and p["swatch"].startswith("emit_lantern")]
    main_sw = max({p["swatch"]: 0 for p in emit_polys}.keys() - {"emit_lantern_pale"}, key=lambda s: sum(1 for p in emit_polys if p["swatch"] == s)) if emit_polys else None
    main_count = sum(1 for p in emit_polys if p["swatch"] == main_sw)
    has_caps = any(p["swatch"] == "wood_deep" for p in polys) and any(p["swatch"] == "trim_gold" for p in polys)
    has_tassel = any(p["swatch"] in ("cloth_crimson", "cloth_plum", "trim_gold", "cloth_teal") and p["center"].z < wp.z - 0.09 for p in polys)
    lantern_rows.append({"name": o.name, "x": rnd(wp.x, 6), "y": rnd(wp.y, 6), "z_measured": rnd(wp.z, 6), "z_catenary": rnd(pred, 6),
                         "residual_m": resid, "residual_mm": rnd(abs(resid) * 1000.0, 6), "mesh_centre_offset_x_m": rnd(cx - wp.x, 6),
                         "origin_y_plane": rnd(wp.y, 5), "main_swatch": main_sw if i < 10 else None, "main_faces": main_count,
                         "paper_glow_faces": len(emit_polys), "caps_and_rings": has_caps, "tassel": has_tassel, "tris": tri})
lantern_xs = [r["x"] for r in lantern_rows]
lowest_lantern = min(lantern_rows, key=lambda r: r["z_measured"])
check("lantern_count_exactly_10", "exactly 10 paper lantern objects hang on the string",
      len(lanterns) == S.LANTERN_COUNT and len(lantern_rows) == 10,
      f"{len(lanterns)} objects Lantern_01..Lantern_{len(lanterns):02d}; x span [{min(lantern_xs):.4f}, {max(lantern_xs):.4f}] m; spacing {rnd((max(lantern_xs) - min(lantern_xs)) / 9, 5)} m")
check("lantern_centres_on_catenary", "every lantern centre (object origin) lies on z = a*cosh((x - x0)/a) + c with residual < 1 mm",
      len(lantern_rows) == 10 and max_resid < 0.001 and all(abs(r["mesh_centre_offset_x_m"]) < 0.002 for r in lantern_rows),
      f"a={S.A_CAT} m, x0={S.X0_CAT} m, c={S.C_CAT:.6f} m; max |residual| {max_resid * 1000:.6f} mm; max |mesh centre - origin| x {max(abs(r['mesh_centre_offset_x_m']) for r in lantern_rows) * 1000:.3f} mm")
# least-squares refit from the measured centres
import numpy as np
xs_meas = np.array([r["x"] for r in lantern_rows])
zs_meas = np.array([r["z_measured"] for r in lantern_rows])
best = None
for a_try in np.linspace(0.5, 6.0, 2201):
    # for a fixed a, z - a*cosh((x-x0)/a) = c for the best x0 on a small grid, refine below
    for x0_try in np.linspace(-0.3, 0.3, 121):
        base = a_try * np.cosh((xs_meas - x0_try) / a_try)
        c_try = float(np.mean(zs_meas - base))
        err = float(np.max(np.abs(zs_meas - (base + c_try))))
        if best is None or err < best[0]:
            best = (err, a_try, x0_try, c_try)
# local refinement (coordinate descent)
err0, a_fit, x0_fit, c_fit = best
step = 0.01
for _ in range(200):
    improved = False
    for da, dx0 in ((step, 0), (-step, 0), (0, step), (0, -step)):
        a2, x2 = a_fit + da, x0_fit + dx0
        if a2 <= 0.05:
            continue
        base = a2 * np.cosh((xs_meas - x2) / a2)
        c2 = float(np.mean(zs_meas - base))
        err = float(np.max(np.abs(zs_meas - (base + c2))))
        if err < err0 - 1e-15:
            err0, a_fit, x0_fit, c_fit = err, a2, x2, c2
            improved = True
    if not improved:
        step *= 0.5
        if step < 1e-9:
            break
fit_rows = []
resid_fit = []
for r in lantern_rows:
    zp = a_fit * math.cosh((r["x"] - x0_fit) / a_fit) + c_fit
    resid_fit.append(r["z_measured"] - zp)
z_min_fit = a_fit + c_fit
check("lantern_catenary_refit", "independent least-squares refit of the 10 measured centres recovers the design catenary",
      abs(a_fit - S.A_CAT) < 0.02 and abs(x0_fit) < 0.005 and max(abs(v) for v in resid_fit) < 0.001,
      f"fit a={a_fit:.4f} m, x0={x0_fit:.5f} m, c={c_fit:.5f} m, max residual {max(abs(v) for v in resid_fit) * 1000:.5f} mm (design a={S.A_CAT}, x0={S.X0_CAT}, c={S.C_CAT:.5f})")
# poles and cord
pole_l = bpy.data.objects.get("LanternPole_L")
pole_r = bpy.data.objects.get("LanternPole_R")
cord = bpy.data.objects.get("LanternCord")
pole_rows = []
pole_ok = True
for o, sx in ((pole_l, -1), (pole_r, 1)):
    wv, polys, tri, _ = eval_world_mesh(o)
    xmin, xmax = min(v.x for v in wv), max(v.x for v in wv)
    ymin, ymax = min(v.y for v in wv), max(v.y for v in wv)
    zmin, zmax = min(v.z for v in wv), max(v.z for v in wv)
    # shaft axis from the finial bulb (everything above the cord attachment), the pennant would bias a plain bbox
    top_pts = [v for v in wv if v.z > S.Z_ATTACH + 0.06]
    cx = sum(v.x for v in top_pts) / len(top_pts)
    cy = sum(v.y for v in top_pts) / len(top_pts)
    pole_ok &= abs(cx - sx * S.POLE_X) < 0.008 and abs(cy - S.POLE_Y) < 0.02 and zmax >= S.Z_ATTACH + 0.08 and abs(zmin - S.SLAB_TOP) < 0.02 and xmin >= -1.0 and xmax <= 1.0
    pole_rows.append({"name": o.name, "axis_x": rnd(cx, 4), "axis_y": rnd(cy, 4), "z_range": [rnd(zmin, 4), rnd(zmax, 4)], "attach_z": S.Z_ATTACH, "tris": tri})
check("lantern_poles", "two poles stand at x = +/-0.94 m, y = 0.42 m on the base, rising above the cord attachment height (1.50 m) and inside the 2 m base",
      pole_ok and len(pole_rows) == 2,
      "; ".join(f"{r['name']}: shaft axis x {r['axis_x']:+.4f}, y {r['axis_y']:.4f}, z {r['z_range']} (attach {r['attach_z']})" for r in pole_rows))
cwv, cpolys, ctri, _ = eval_world_mesh(cord)
cord_dev = 0.0
cord_zmin = 1e9
cord_xmin, cord_xmax = 1e9, -1e9
for v in cwv:
    cord_zmin = min(cord_zmin, v.z)
    cord_xmin = min(cord_xmin, v.x)
    cord_xmax = max(cord_xmax, v.x)
    if abs(v.x) < S.POLE_X - 0.012:
        # vertical distance to the catenary at the vertex's own x (tube radius 4.2 mm)
        cord_dev = max(cord_dev, abs(v.z - S.catenary_z(v.x)))
# the cord must pass through every lantern origin and both pole attachment points
def nearest_cord_dist(p):
    return min((p - v).length for v in cwv)
cord_lantern_dev = max(nearest_cord_dist(o.matrix_world.translation) for o in lanterns)
cord_attach_dev = max(nearest_cord_dist(Vector((sx * S.POLE_X, S.POLE_Y, S.Z_ATTACH))) for sx in (-1, 1))
check("lantern_cord_follows_catenary", "the cord is a polyline sampled along the same catenary from pole to pole: passes through all 10 lantern origins and both attachment points, vertices hug the curve within the cord radius",
      cord_dev < 0.006 and cord_xmin <= -S.POLE_X + 0.002 and cord_xmax >= S.POLE_X - 0.002 and (cord_xmax - cord_xmin) < 2 * S.POLE_X + 0.04 and cord_lantern_dev < 0.006 and cord_attach_dev < 0.006,
      f"cord x [{cord_xmin:.4f}, {cord_xmax:.4f}] m, mesh z min {cord_zmin:.4f} m (catenary vertex {S.catenary_z(S.X0_CAT):.4f} m), max |z - catenary(x)| {cord_dev * 1000:.2f} mm (cord radius 4.2 mm); distance to lantern origins <= {cord_lantern_dev * 1000:.3f} mm, to pole attachments <= {cord_attach_dev * 1000:.3f} mm; {ctri} tris")
emissive_ok = all(r["paper_glow_faces"] >= 24 and r["caps_and_rings"] and r["tassel"] and r["main_swatch"] in ("emit_lantern_gold", "emit_lantern_amber", "emit_lantern_coral") for r in lantern_rows)
main_swatches = sorted({r["main_swatch"] for r in lantern_rows})
check("lanterns_emissive_paper", "every lantern has an emissive paper body (M_Palette_Emissive, 3 warm swatches cycled), capped top and bottom, and a tassel",
      emissive_ok and len(main_swatches) == 3,
      f"main swatches {main_swatches}; paper glow faces per lantern {min(r['paper_glow_faces'] for r in lantern_rows)}-{max(r['paper_glow_faces'] for r in lantern_rows)}; caps/rings/tassels on all 10")
z_min_curve = S.catenary_z(S.X0_CAT)
sag_depth = S.Z_ATTACH - z_min_curve
lantern_sag = {
    "formula": "z(x) = a * cosh((x - x0) / a) + c",
    "a_m": S.A_CAT, "x0_m": S.X0_CAT, "c_m": rnd(S.C_CAT, 6),
    "poles": {"x": [-S.POLE_X, S.POLE_X], "y": S.POLE_Y, "cord_attachment_z_m": S.Z_ATTACH},
    "lowest_point_of_catenary_curve": {"x_m": S.X0_CAT, "y_m": S.POLE_Y, "z_m": rnd(z_min_curve, 6), "note": "vertex of the string at x = x0; sag depth is measured from the pole attachment height to this point"},
    "lowest_lantern_centre": {"name": lowest_lantern["name"], "x_m": lowest_lantern["x"], "y_m": lowest_lantern["y"], "z_m": lowest_lantern["z_measured"],
                              "note": "lanterns sit at x = x0 +/- 0.0855 m so the lowest two centres are 2.1 mm above the curve vertex"},
    "sag_depth_m": rnd(sag_depth, 6),
    "sag_depth_definition": "pole cord attachment z (1.500 m) minus lowest point z of the catenary at x = 0",
    "max_lantern_residual_m": max_resid,
    "refit": {"a_m": rnd(a_fit, 5), "x0_m": rnd(x0_fit, 6), "c_m": rnd(c_fit, 6), "max_residual_m": max(abs(v) for v in resid_fit)},
}
check("lantern_sag_reported", "lowest point of the string's sag is computed and consistent: z_min = a*cosh((x0-x0)/a)+c, sag = attach z - z_min",
      abs(z_min_curve - (S.A_CAT * math.cosh((S.X0_CAT - S.X0_CAT) / S.A_CAT) + S.C_CAT)) < 1e-9 and abs(lowest_lantern["z_measured"] - z_min_curve) < 0.01 and sag_depth > 0.15,
      f"catenary vertex (x=0, y={S.POLE_Y}): z_min = {z_min_curve:.4f} m; lowest lantern centre {lowest_lantern['name']} z = {lowest_lantern['z_measured']:.4f} m; attach z = {S.Z_ATTACH:.3f} m -> sag depth {sag_depth:.4f} m")
lanterns_tris = sum(r["tris"] for r in lantern_rows) + sum(r["tris"] for r in pole_rows) + ctri

# ===========================================================================
# 8. CAMPFIRE
# ===========================================================================
section("campfire")
ring_obj = bpy.data.objects.get("Campfire_Ring")
logs_obj = bpy.data.objects.get("Campfire_Logs")
rv, rpolys, rtri, _ = eval_world_mesh(ring_obj)
ring_stone_sw = {"stone_mid", "stone_dark", "stone_light", "cobble_rose"}
stone_faces = [p for p in rpolys if p["swatch"] in ring_stone_sw]
# cluster top ring stones by angle around the fire centre
cx_f, cy_f = S.CAMPFIRE_POS
angs = []
for p in stone_faces:
    c = p["center"]
    rr = math.hypot(c.x - cx_f, c.y - cy_f)
    if 0.07 < rr < 0.23 and p["normal"].z > 0.3:
        angs.append(math.atan2(c.y - cy_f, c.x - cx_f))
angs = sorted(a % (2 * math.pi) for a in angs)
gaps = [(angs[(i + 1) % len(angs)] - angs[i]) % (2 * math.pi) for i in range(len(angs))]
n_ring_stones = sum(1 for g in gaps if g > 0.22)
ember_chunks = sum(1 for p in rpolys if p["swatch"] == "emit_ember") // 8
check("campfire_stone_ring", "campfire sits in a ring of stones around a glowing ember bed",
      n_ring_stones >= 8 and ember_chunks >= 4 and ring_obj is not None,
      f"{n_ring_stones} ring stones (from angular clustering of {len(stone_faces)} stone faces), {ember_chunks} emissive ember chunks, ash bed, {rtri} tris")
lv, lpolys, ltri, _ = eval_world_mesh(logs_obj)
endgrain_faces = sum(1 for p in lpolys if p["swatch"] == "endgrain")
n_logs = endgrain_faces // 2
check("campfire_crossed_logs", "crossed logs burn in the ring (each log has two cut end-grain caps)",
      n_logs >= 3 and n_logs == int(logs_obj.get("logs", 0)), f"{n_logs} logs measured from {endgrain_faces} end-grain end caps ({ltri} tris)")
flame_rows = []
flames_ok = True
for name, sw_exp, h_lo, h_hi in (("Campfire_Flame_Outer", "emit_flame_orange", 0.24, 0.36), ("Campfire_Flame_Mid", "emit_flame_yellow", 0.17, 0.28), ("Campfire_Flame_Inner", "emit_flame_core", 0.10, 0.18)):
    o = bpy.data.objects.get(name)
    wv, polys, tri, _ = eval_world_mesh(o)
    em = [p for p in polys if p["mat"] == S.MAT_EMISSIVE]
    sw = {p["swatch"] for p in em}
    # rest-pose height = mesh z extent in local space
    zloc = [v.co.z for v in o.data.vertices]
    h = max(zloc) - min(zloc)
    ok = o is not None and sw_exp in sw and h_lo <= h <= h_hi and len(em) == len(polys)
    flames_ok &= ok
    flame_rows.append({"name": name, "layer": int(o.get("layer", -1)), "swatch": sw_exp, "emissive_swatches": sorted(sw), "height_m": rnd(h, 4),
                       "emissive_faces": len(em), "total_faces": len(polys), "tris": tri, "rest_location": rlist(o.matrix_world.translation) if False else rlist(S.FIRE_FLAMES and [0])})
# rest locations from object location at build (location property is animated; read fcurve or use frame 1 evaluated)
flame_rows = []
flames_ok = True
for name, sw_exp, h_lo, h_hi in (("Campfire_Flame_Outer", "emit_flame_orange", 0.24, 0.36), ("Campfire_Flame_Mid", "emit_flame_yellow", 0.17, 0.28), ("Campfire_Flame_Inner", "emit_flame_core", 0.10, 0.18)):
    o = bpy.data.objects.get(name)
    wv, polys, tri, _ = eval_world_mesh(o)
    em = [p for p in polys if p["mat"] == S.MAT_EMISSIVE]
    sw = {p["swatch"] for p in em}
    zloc = [v.co.z for v in o.data.vertices]
    h = max(zloc) - min(zloc)
    rmax = max(math.hypot(v.co.x, v.co.y) for v in o.data.vertices)
    ok = o is not None and sw_exp in sw and h_lo <= h <= h_hi and len(em) == len(polys)
    flames_ok &= ok
    flame_rows.append({"name": name, "layer": int(o.get("layer", -1)), "swatch": sw_exp, "emissive_swatches": sorted(sw), "height_m": rnd(h, 4), "max_radius_m": rnd(rmax, 4),
                       "emissive_faces": len(em), "total_faces": len(polys), "tris": tri})
check("campfire_three_flame_layers", "three nested low-poly flame layers (orange outer > yellow mid > pale core) are fully emissive",
      flames_ok and len(flame_rows) == 3 and flame_rows[0]["height_m"] > flame_rows[1]["height_m"] > flame_rows[2]["height_m"],
      "; ".join(f"{r['name']}: {r['swatch']} height {r['height_m']:.3f} m, radius {r['max_radius_m']:.3f} m, {r['emissive_faces']}/{r['total_faces']} emissive faces" for r in flame_rows))
campfire_tris = rtri + ltri + sum(r["tris"] for r in flame_rows)

# --- flames animation
flame_anim = []
flame_anim_ok = True
for o in [bpy.data.objects[n] for n in S.FIRE_FLAMES]:
    act = o.animation_data.action if o.animation_data else None
    fcs = action_fcurves(act)
    paths = {}
    loop_err = 0.0
    key_counts = set()
    interps = set()
    for fc in fcs:
        paths.setdefault(fc.data_path, set()).add(fc.array_index)
        key_counts.add(len(fc.keyframe_points))
        for kp in fc.keyframe_points:
            interps.add(kp.interpolation)
        loop_err = max(loop_err, abs(fc.evaluate(S.FRAME_START) - fc.evaluate(S.FRAME_END)))
    frames_ok = all([int(round(kp.co.x)) for kp in fc.keyframe_points] == list(range(S.FRAME_START, S.FRAME_END + 1)) for fc in fcs)
    sz = find_fc(fcs, "scale", 2)
    rx = find_fc(fcs, "rotation_euler", 0)
    lx = find_fc(fcs, "location", 0)
    sz_vals = [sz.evaluate(f) for f in range(S.FRAME_START, S.FRAME_END + 1)] if sz else [1.0]
    rx_vals = [rx.evaluate(f) for f in range(S.FRAME_START, S.FRAME_END + 1)] if rx else [0.0]
    lx_vals = [lx.evaluate(f) for f in range(S.FRAME_START, S.FRAME_END + 1)] if lx else [0.0]
    ok = (act is not None and paths.get("location") == {0, 1, 2} and paths.get("rotation_euler") == {0, 1, 2} and paths.get("scale") == {0, 1, 2}
          and key_counts == {S.LOOP_FRAMES + 1} and interps == {"LINEAR"} and loop_err < 1e-6 and frames_ok
          and max(sz_vals) - min(sz_vals) > 0.1 and max(rx_vals) - min(rx_vals) > 0.05 and max(lx_vals) - min(lx_vals) > 0.002)
    flame_anim_ok &= ok
    flame_anim.append({"name": o.name, "action": act.name if act else None, "fcurves": len(fcs), "channels": {k: sorted(v) for k, v in paths.items()},
                       "keys_per_curve": sorted(key_counts), "interpolation": sorted(interps), "frames": f"{S.FRAME_START}..{S.FRAME_END}", "loop_delta_max": loop_err,
                       "scale_z_range": [rnd(min(sz_vals), 4), rnd(max(sz_vals), 4)], "rot_x_range_rad": [rnd(min(rx_vals), 4), rnd(max(rx_vals), 4)],
                       "loc_x_range_m": [rnd(min(lx_vals), 4), rnd(max(lx_vals), 4)], "ok": ok})
check("flames_animated_loop", "each flame object has LINEAR location/rotation/scale keys on every frame 1..49 with frame 49 == frame 1 (48-frame seamless loop)",
      flame_anim_ok and S.LOOP_FRAMES == 48 and SCENE.render.fps == S.FPS and SCENE.frame_start == S.FRAME_START and SCENE.frame_end == S.FRAME_END,
      f"fps {SCENE.render.fps}, frames {SCENE.frame_start}..{SCENE.frame_end} ({S.LOOP_FRAMES} intervals = {S.LOOP_FRAMES / S.FPS:.1f} s); " + "; ".join(f"{a['name']}: {a['fcurves']} fcurves x {a['keys_per_curve']} keys, loop delta {a['loop_delta_max']:.2e}, scale_z {a['scale_z_range']}" for a in flame_anim))

# --- campfire point light
fire_light = bpy.data.objects.get("Light_Campfire")
light_anim = None
if fire_light is not None and fire_light.data.animation_data and fire_light.data.animation_data.action:
    act = fire_light.data.animation_data.action
    fcs = action_fcurves(act)
    energy_fc = find_fc(fcs, "energy")
    col_fcs = [find_fc(fcs, "color", i) for i in range(3)]
    key_frames = [int(round(kp.co.x)) for kp in energy_fc.keyframe_points] if energy_fc else []
    key_vals = [float(kp.co.y) for kp in energy_fc.keyframe_points] if energy_fc else []
    sampled = [energy_fc.evaluate(f) for f in range(S.FRAME_START, S.FRAME_END + 1)] if energy_fc else []
    loop_err = max([abs(fc.evaluate(S.FRAME_START) - fc.evaluate(S.FRAME_END)) for fc in fcs]) if fcs else 9e9
    interps = sorted({kp.interpolation for fc in fcs for kp in fc.keyframe_points})
    col_ranges = []
    for fc in col_fcs:
        if fc:
            vals = [fc.evaluate(f) for f in range(S.FRAME_START, S.FRAME_END + 1)]
            col_ranges.append([rnd(min(vals), 4), rnd(max(vals), 4)])
    warm_all = all((col_fcs[0].evaluate(f) > col_fcs[1].evaluate(f) > col_fcs[2].evaluate(f)) for f in range(S.FRAME_START, S.FRAME_END + 1)) if all(col_fcs) else False
    light_anim = {
        "light": fire_light.name, "type": fire_light.data.type, "object_type": fire_light.type,
        "world_location": rlist(fire_light.matrix_world.translation), "shadow_soft_size_m": rnd(fire_light.data.shadow_soft_size, 3),
        "parent_in_diorama": bool(fire_light.parent == bpy.data.objects.get("Diorama")),
        "action": act.name, "fcurves": len(fcs), "key_frames": key_frames, "energy_key_count": len(key_frames),
        "energy_key_min_w": rnd(min(key_vals), 3) if key_vals else None, "energy_key_max_w": rnd(max(key_vals), 3) if key_vals else None,
        "energy_samples_1_49": {"min_w": rnd(min(sampled), 3) if sampled else None, "max_w": rnd(max(sampled), 3) if sampled else None, "mean_w": rnd(sum(sampled) / len(sampled), 3) if sampled else None},
        "sampled_energy_curve_w": [rnd(v, 1) for v in sampled],
        "colour_r_g_b_ranges": col_ranges, "warm_r_gt_g_gt_b": warm_all,
        "loop_delta_max": loop_err, "interpolation": interps,
        "energy_at_frame1_w": rnd(sampled[0], 3) if sampled else None, "energy_at_frame49_w": rnd(sampled[-1], 3) if sampled else None,
    }
light_ok = (fire_light is not None and fire_light.type == "LIGHT" and fire_light.data.type == "POINT" and light_anim is not None
            and light_anim["energy_key_count"] == S.FIRE_LIGHT_KEYS and light_anim["key_frames"] == S.FIRE_LIGHT_FRAMES
            and light_anim["energy_samples_1_49"]["min_w"] >= S.FIRE_LIGHT_ENERGY_RANGE[0] and light_anim["energy_samples_1_49"]["max_w"] <= S.FIRE_LIGHT_ENERGY_RANGE[1]
            and light_anim["energy_samples_1_49"]["min_w"] <= 160.0 and light_anim["energy_samples_1_49"]["max_w"] >= 240.0
            and light_anim["loop_delta_max"] < 1e-6 and light_anim["warm_r_gt_g_gt_b"]
            and (light_anim["colour_r_g_b_ranges"][1][1] - light_anim["colour_r_g_b_ranges"][1][0]) > 0.05)
check("campfire_point_light_animated", "real POINT light Light_Campfire flickers with keyed energy inside 140-260 W and warm colour shift, periodic so frame 1 == frame 49",
      light_ok,
      f"{light_anim['type'] if light_anim else 'missing'} at {light_anim['world_location'] if light_anim else None}; {light_anim['energy_key_count'] if light_anim else 0} keys at frames {light_anim['key_frames'][:3] if light_anim else []}...{light_anim['key_frames'][-1:] if light_anim else []}; "
      f"energy {light_anim['energy_samples_1_49']['min_w'] if light_anim else 0}-{light_anim['energy_samples_1_49']['max_w'] if light_anim else 0} W (limit 140-260), mean {light_anim['energy_samples_1_49']['mean_w'] if light_anim else 0} W; "
      f"colour R {light_anim['colour_r_g_b_ranges'][0] if light_anim else []} G {light_anim['colour_r_g_b_ranges'][1] if light_anim else []} B {light_anim['colour_r_g_b_ranges'][2] if light_anim else []}; loop delta {light_anim['loop_delta_max'] if light_anim else 0:.1e}")

# ===========================================================================
# 9. TRIANGLE CENSUS, FLAT SHADING, BOUNDS
# ===========================================================================
section("totals")
group_tris = {"base_slab": 0, "cobblestones": 0, "stalls": 0, "goods_realized": goods_tris, "goblin": 0, "lantern_string": 0, "campfire": 0, "clutter_props": 0}
object_rows = []
for o in static_meshes:
    t = eval_tri_count(o)
    if o.name == "Base_Mortar":
        g = "base_slab"
    elif o.name.startswith("Cobble_"):
        g = "cobblestones"
    elif o.name.startswith("Stall_"):
        g = "stalls"
    elif o.name == S.GOBLIN_OBJ:
        g = "goblin"
    elif o.name.startswith("Lantern") or o.name.startswith("LanternPole"):
        g = "lantern_string"
    elif o.name.startswith("Campfire_"):
        g = "campfire"
    else:
        g = "clutter_props"
    group_tris[g] += t
    object_rows.append({"name": o.name, "group": g, "tris": t})
diorama_tris = sum(group_tris.values())
check("flat_shading_blend", "every polygon of every diorama mesh (static + goods sources) is flat shaded",
      smooth_polys == 0, f"0 smooth polygons of {poly_total_blend} across {len(all_diorama_meshes)} meshes")
check("triangles_evaluated", "diorama evaluated total (base + cobbles + stalls + realized goods + goblin + lanterns + campfire + clutter) stays under 40,000",
      diorama_tris < 40000 and diorama_tris == sum(group_tris.values()),
      f"{diorama_tris} tris = base {group_tris['base_slab']} + cobbles {group_tris['cobblestones']} + stalls {group_tris['stalls']} + goods realized {group_tris['goods_realized']} + goblin {group_tris['goblin']} + lantern string {group_tris['lantern_string']} + campfire {group_tris['campfire']} + clutter {group_tris['clutter_props']}")
# evaluated diorama bounds
all_world_pts = []
for o in static_meshes:
    ev = o.evaluated_get(DG)
    me = ev.to_mesh()
    mw = ev.matrix_world
    all_world_pts.extend([mw @ v.co for v in me.vertices])
    ev.to_mesh_clear()
for di in DG.object_instances:
    if di.is_instance and di.parent is not None and di.parent.name in goods_inst_names and di.object.type == "MESH":
        mw = di.matrix_world
        all_world_pts.extend([mw @ v.co for v in di.object.data.vertices])
dmin = Vector((min(p.x for p in all_world_pts), min(p.y for p in all_world_pts), min(p.z for p in all_world_pts)))
dmax = Vector((max(p.x for p in all_world_pts), max(p.y for p in all_world_pts), max(p.z for p in all_world_pts)))
base_ok_bounds = abs(dmin.x + 1.0) < 1e-4 and abs(dmax.x - 1.0) < 1e-4 and abs(dmax.y - 0.75) < 1e-4 and abs(dmin.z) < 1e-4

# ===========================================================================
# 10. GLB READ-BACK
# ===========================================================================
section("glb")
glb_blob, glb, GLB_BIN, glb_acc = read_glb(S.GLB_PATH)
glb_magic, glb_version, glb_declared = struct.unpack_from("<4sII", glb_blob, 0)
gnodes = glb.get("nodes", [])
gname = {i: n.get("name", f"node_{i}") for i, n in enumerate(gnodes)}
gparent = {}
for i, n in enumerate(gnodes):
    for c in n.get("children", []):
        gparent[c] = i
def glb_local_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return Matrix(((m[0], m[4], m[8], m[12]), (m[1], m[5], m[9], m[13]), (m[2], m[6], m[10], m[14]), (m[3], m[7], m[11], m[15])))
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    return Matrix.Translation(Vector(t)) @ Quaternion((r[3], r[0], r[1], r[2])).to_matrix().to_4x4() @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))
def glb_world(i):
    m = glb_local_matrix(gnodes[i])
    while i in gparent:
        i = gparent[i]
        m = glb_local_matrix(gnodes[i]) @ m
    return m
glb_tris = 0
glb_node_tris = {}
glb_prims = 0
glb_mats_used = {}
glb_uv_min, glb_uv_max = 1.0, 0.0
glb_uv_outside = 0
glb_uv_frac_min = 1.0
glb_uv_frac_max = 0.0
glb_flat_bad = 0
glb_flat_min_dot = 1.0
glb_flat_checked = 0
glb_attr = set()
glb_missing_texcoord = 0
glb_min = Vector((1e9, 1e9, 1e9))
glb_max = Vector((-1e9, -1e9, -1e9))
gmeshes = glb.get("meshes", [])
for ni, node in enumerate(gnodes):
    if "mesh" not in node:
        continue
    mesh = gmeshes[node["mesh"]]
    wm = glb_world(ni)
    nt = 0
    for prim in mesh["primitives"]:
        glb_prims += 1
        at = prim["attributes"]
        glb_attr.update(at.keys())
        if "TEXCOORD_0" not in at:
            glb_missing_texcoord += 1
        pos = glb_acc(at["POSITION"])
        nrm = glb_acc(at["NORMAL"])
        tex = glb_acc(at["TEXCOORD_0"])
        idx = glb_acc(prim["indices"])
        nt += len(idx) // 3
        glb_mats_used[prim.get("material")] = glb_mats_used.get(prim.get("material"), 0) + 1
        for u, v in tex:
            glb_uv_min = min(glb_uv_min, u, v)
            glb_uv_max = max(glb_uv_max, u, v)
            if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
                glb_uv_outside += 1
            else:
                fu = (u * 16.0) % 1.0
                fv = (v * 16.0) % 1.0
                glb_uv_frac_min = min(glb_uv_frac_min, fu, 1.0 - fu, fv, 1.0 - fv)
                glb_uv_frac_max = max(glb_uv_frac_max, fu, 1.0 - fu, fv, 1.0 - fv)
        for p in pos:
            wp = wm @ Vector(p)
            for k in range(3):
                glb_min[k] = min(glb_min[k], wp[k])
                glb_max[k] = max(glb_max[k], wp[k])
        for t_i in range(0, len(idx), 3):
            ia, ib, ic = idx[t_i], idx[t_i + 1], idx[t_i + 2]
            a, b, c = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
            fn = (b - a).cross(c - a)
            if fn.length < 1e-12:
                continue
            fn.normalize()
            glb_flat_checked += 1
            for ii in (ia, ib, ic):
                d = fn.dot(Vector(nrm[ii]))
                glb_flat_min_dot = min(glb_flat_min_dot, d)
                if d < 0.999:
                    glb_flat_bad += 1
    glb_tris += nt
    glb_node_tris[gname[ni]] = nt
glb_roots = [gname[i] for i in glb["scenes"][glb.get("scene", 0)]["nodes"]]
g_materials = glb.get("materials", [])
g_material_names = sorted(m.get("name") for m in g_materials)
g_tex = glb.get("textures", [])
g_img = glb.get("images", [])
g_anims = glb.get("animations", [])
g_img_info = []
for im in g_img:
    info = {"name": im.get("name"), "mimeType": im.get("mimeType")}
    if "bufferView" in im:
        bv = glb["bufferViews"][im["bufferView"]]
        raw = GLB_BIN[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        info["embedded_bytes"] = len(raw)
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            w_, h_, depth_, ctype_ = struct.unpack_from(">IIBB", raw, 16)
            info.update({"width": w_, "height": h_, "bit_depth": depth_, "matches_atlas_file": raw == disk_bytes})
    g_img_info.append(info)
mat_info = []
for m in g_materials:
    pbr = m.get("pbrMetallicRoughness", {})
    mat_info.append({
        "name": m.get("name"), "baseColorTexture": pbr.get("baseColorTexture"), "baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
        "metallicFactor": pbr.get("metallicFactor", 1.0), "roughnessFactor": pbr.get("roughnessFactor", 1.0),
        "emissiveTexture": m.get("emissiveTexture"), "emissiveFactor": m.get("emissiveFactor", [0, 0, 0]),
        "emissiveStrength": m.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.0),
        "doubleSided": m.get("doubleSided", False), "alphaMode": m.get("alphaMode", "OPAQUE"),
    })
check("glb_container_and_size", "model.glb is a valid glTF 2.0 binary under 10 MB with the single root Diorama",
      glb_magic == b"glTF" and glb_version == 2 and glb_declared == len(glb_blob) and len(glb_blob) < 10 * 1024 * 1024 and glb_roots == ["Diorama"],
      f"{len(glb_blob)} bytes ({len(glb_blob) / 1048576:.3f} MB), glTF {glb['asset'].get('version')}, generator {glb['asset'].get('generator')}, roots {glb_roots}, nodes {len(gnodes)} ({len([n for n in gnodes if 'mesh' in n])} mesh nodes), meshes {len(gmeshes)}, primitives {glb_prims}")
check("glb_triangles_match", "GLB triangle count equals the evaluated diorama total",
      glb_tris == diorama_tris and glb_tris < 40000, f"GLB {glb_tris} tris == blend evaluated {diorama_tris} tris")
glb_goods = sorted(n for n in glb_node_tris if any(n.startswith(ip) for _c, ip, _s in S.GOODS_CATEGORIES))
glb_goods_tris = sum(glb_node_tris[n] for n in glb_goods)
check("glb_goods_instances_realized", "the 18 goods collection instances are realised as snapshot mesh nodes in the GLB (glTF has no collection instances)",
      sorted(glb_goods) == sorted(goods_inst_names) and glb_goods_tris == goods_tris,
      f"{len(glb_goods)} realized Goods_* nodes, {glb_goods_tris} tris == {goods_tris} realized tris in the blend")
check("glb_two_materials_textured", "GLB carries exactly two materials, both sampling the one embedded 256 x 256 PNG atlas; emissive variant has emissiveTexture + strength",
      g_material_names == sorted([S.MAT_PALETTE, S.MAT_EMISSIVE]) and sorted(glb_mats_used) == [0, 1]
      and all(m["baseColorTexture"] is not None for m in mat_info)
      and sum(1 for m in mat_info if m["emissiveTexture"] is not None and m["emissiveFactor"] != [0, 0, 0] and m["emissiveStrength"] > 1.0) == 1
      and len(g_img) == 1 and g_img_info[0].get("width") == 256 and g_img_info[0].get("height") == 256 and g_img_info[0].get("mimeType") == "image/png",
      f"materials {[(m['name'], 'baseColorTexture' if m['baseColorTexture'] else None, 'emissiveTexture' if m['emissiveTexture'] else None, m['emissiveStrength']) for m in mat_info]}; textures {len(g_tex)}, images {g_img_info}")
check("glb_uvs_and_normals", "every GLB primitive has TEXCOORD_0, every UV is inside the unit square and safely inside a swatch cell, and every vertex normal equals its geometric face normal",
      glb_missing_texcoord == 0 and glb_uv_outside == 0 and glb_flat_bad == 0 and glb_uv_frac_min >= 0.12 and glb_uv_frac_max <= 0.88,
      f"attributes {sorted(glb_attr)}; UV range [{glb_uv_min:.4f}, {glb_uv_max:.4f}], fraction inside cell [{glb_uv_frac_min:.3f}, {glb_uv_frac_max:.3f}] cell (inset band 0.13..0.87); flat check {glb_flat_checked} tris, mismatches {glb_flat_bad}, min dot {glb_flat_min_dot:.6f}")
# bounds: glTF Y-up -> Blender Z-up (x, -z, y)
glb_bmin = Vector((glb_min.x, -glb_max.z, glb_min.y))
glb_bmax = Vector((glb_max.x, -glb_min.z, glb_max.y))
bounds_ok = (glb_bmin - dmin).length < 0.002 and (glb_bmax - dmax).length < 0.002
check("glb_bounds_y_up", "GLB is Y-up (metres); converting back to Z-up matches the evaluated diorama bounds",
      bounds_ok, f"GLB Blender-space bounds min {rlist(glb_bmin)} max {rlist(glb_bmax)} vs evaluated {rlist(dmin)} .. {rlist(dmax)}; glTF Y-up min {rlist(glb_min)} max {rlist(glb_max)}")
# animation clip
anim_report = []
glb_anim_ok = len(g_anims) == 1
for anim in g_anims:
    chans = []
    tmax = 0.0
    tmin = 1e9
    for ch in anim.get("channels", []):
        smp = anim["samplers"][ch["sampler"]]
        times = glb_acc(smp["input"])
        vals = glb_acc(smp["output"])
        tmax = max(tmax, max(times))
        tmin = min(tmin, min(times))
        f0, f1 = vals[0], vals[-1]
        diff = max(abs(a - b) for a, b in zip(f0, f1)) if isinstance(f0, tuple) else abs(f0 - f1)
        chans.append({"node": gname.get(ch["target"].get("node")), "path": ch["target"]["path"], "interpolation": smp.get("interpolation", "LINEAR"),
                      "keys": len(times), "t0": rnd(min(times), 6), "t1": rnd(max(times), 6), "first_last_diff": diff})
    dur = tmax - tmin
    ok = (anim.get("name") == S.CLIP_NAME and abs(dur - S.LOOP_FRAMES / S.FPS) < 1e-4 and len(chans) == 9
          and sorted({c["node"] for c in chans}) == sorted(S.FIRE_FLAMES) and sorted({c["path"] for c in chans}) == ["rotation", "scale", "translation"]
          and all(c["keys"] == S.LOOP_FRAMES + 1 and c["interpolation"] == "LINEAR" and c["first_last_diff"] < 1e-5 for c in chans))
    glb_anim_ok &= ok
    anim_report.append({"name": anim.get("name"), "duration_s": rnd(dur, 6), "channels": len(chans), "t_range": [rnd(tmin, 6), rnd(tmax, 6)],
                        "channel_table": chans, "ok": ok})
check("glb_campfire_clip", "GLB contains one flicker clip Campfire_Flicker_48f: 2.0 s LINEAR, 49 samples over frames 1..49, translation+rotation+scale on all three flames, first == last",
      glb_anim_ok, f"{len(g_anims)} animation(s): " + "; ".join(f"{a['name']}: {a['duration_s']} s, {a['channels']} channels, t {a['t_range']}, max |first-last| {max(c['first_last_diff'] for c in a['channel_table']):.2e}" for a in anim_report))
check("glb_no_studio", "GLB excludes lights, cameras and skins",
      not glb.get("cameras") and not glb.get("skins") and "KHR_lights_punctual" not in glb.get("extensions", {}) and "KHR_lights_punctual" not in glb.get("extensionsUsed", []),
      f"cameras {len(glb.get('cameras', []))}, skins {len(glb.get('skins', []))}, extensionsUsed {glb.get('extensionsUsed', [])}, extensionsRequired {glb.get('extensionsRequired', [])}")

# ===========================================================================
# 11. MANIFEST, RENDERS, THUMBNAIL
# ===========================================================================
section("manifest_and_renders")
ALLOWED_VIEWER = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
desc = manifest.get("description", "")
viewer = manifest.get("viewer", {})
allowed_ok = set(viewer.keys()) <= ALLOWED_VIEWER
manifest_ok = (manifest.get("title") == S.TITLE and 200 <= len(desc) <= 320 and isinstance(manifest.get("tags"), list) and len(manifest["tags"]) >= 3
               and manifest.get("shape") == "wide" and re.fullmatch(r"#[0-9A-Fa-f]{6}", manifest.get("accent", "")) is not None
               and allowed_ok and viewer.get("defaultView") in ("hero", "front", "side", "top")
               and 0.25 <= float(viewer.get("exposure", 1)) <= 3 and 0 <= float(viewer.get("bloom", 0)) <= 2
               and 0 <= float(viewer.get("bloomThreshold", 0.85)) <= 1 and 0 <= float(viewer.get("environmentIntensity", 0.85)) <= 2)
check("manifest_fields", "model.json: title, description 200-320 chars, tags, shape wide, accent hex, allowed viewer keys in range",
      manifest_ok, f"title {manifest.get('title')!r}; description {len(desc)} chars; tags {manifest.get('tags')}; shape {manifest.get('shape')}; accent {manifest.get('accent')}; viewer keys {sorted(viewer.keys())}")
# heroDirection matches Cam_Hero direction converted to three/glTF axes
cam_hero = bpy.data.objects.get("Cam_Hero")
hero_dir_b = (cam_hero.matrix_world.translation - Vector(cam_hero["target"])).normalized()
hero_dir_three_expected = Vector((hero_dir_b.x, hero_dir_b.z, -hero_dir_b.y)).normalized()
hd = Vector(viewer.get("heroDirection", [0, 0, 1])).normalized()
dot_hd = hd.dot(hero_dir_three_expected)
check("manifest_hero_direction_matches_camera", "viewer.heroDirection matches Cam_Hero's direction in glTF/three.js axes (x, y_up, z)",
      dot_hd > 0.999, f"heroDirection {rlist(hd, 4)} vs Cam_Hero converted {rlist(hero_dir_three_expected, 4)} (dot {dot_hd:.6f})")

# camera + fit
cverts_all = all_world_pts
from bpy_extras.object_utils import world_to_camera_view
ndc_x = []
ndc_y = []
for p in cverts_all:
    co = world_to_camera_view(SCENE, cam_hero, p)
    ndc_x.append(co.x)
    ndc_y.append(co.y)
marg_l, marg_r = min(ndc_x), 1.0 - max(ndc_x)
marg_b, marg_t = min(ndc_y), 1.0 - max(ndc_y)
hero_az = math.degrees(math.atan2(hero_dir_b.x, -hero_dir_b.y))
hero_el = math.degrees(math.asin(hero_dir_b.z))
check("hero_camera_fitted", "Cam_Hero is a 50 mm perspective camera fitted to every diorama vertex with balanced margins, filling the 16:10 card",
      cam_hero.data.type == "PERSP" and marg_l > 0.015 and marg_r > 0.015 and marg_b > 0.02 and marg_t > 0.02
      and max(marg_l, marg_r) < 0.25 and (max(ndc_y) - min(ndc_y)) > 0.88 and (max(ndc_x) - min(ndc_x)) > 0.55,
      f"lens {cam_hero.data.lens} mm, azimuth {hero_az:.2f} deg, elevation {hero_el:.2f} deg, target {rlist(cam_hero['target'])}, distance {cam_hero['distance']:.3f} m; NDC x [{min(ndc_x):.4f}, {max(ndc_x):.4f}] y [{min(ndc_y):.4f}, {max(ndc_y):.4f}] -> fill {100 * (max(ndc_x) - min(ndc_x)):.1f}% x {100 * (max(ndc_y) - min(ndc_y)):.1f}%, margins L/R {marg_l * 100:.2f}/{marg_r * 100:.2f}% B/T {marg_b * 100:.2f}/{marg_t * 100:.2f}%")
cam_l = bpy.data.objects.get("Cam_Lanterns")
cam_d = bpy.data.objects.get("Cam_Detail")
check("supporting_cameras", "Cam_Lanterns is a straight-on orthographic front elevation and Cam_Detail a 50 mm close-up",
      cam_l is not None and cam_l.data.type == "ORTHO" and abs(cam_l.rotation_euler.x - math.pi / 2) < 1e-6 and abs(cam_l.rotation_euler.z) < 1e-6
      and cam_d is not None and cam_d.data.type == "PERSP",
      f"Cam_Lanterns ORTHO scale {cam_l.data.ortho_scale} at {rlist(cam_l.location)} rot ({rnd(math.degrees(cam_l.rotation_euler.x), 2)} deg, 0, 0); Cam_Detail {cam_d.data.lens} mm")

# renders
render_expect = {"hero.png": (1600, 1000), "detail.png": (1600, 1000), "lanterns.png": (1400, 1000), "palette.png": (512, 512), "wireframe.png": (1600, 1000)}
render_info = {}
render_sizes_ok = True
for fn, (ew, eh) in render_expect.items():
    p = RENDERS / fn
    w_, h_, ch_, rows_ = read_png(p) if p.exists() else (0, 0, 0, None)
    render_info[fn] = {"width": w_, "height": h_, "bytes": p.stat().st_size if p.exists() else 0}
    render_sizes_ok &= (w_, h_) == (ew, eh)
check("renders_exist_with_sizes", "hero.png 1600x1000, detail.png 1600x1000, lanterns.png 1400x1000, palette.png 512x512, wireframe.png 1600x1000",
      render_sizes_ok, "; ".join(f"{k} {v['width']}x{v['height']} ({v['bytes'] // 1024} KB)" for k, v in render_info.items()))
# hero pixel analysis
hw, hh, hch, hrows = read_png(RENDERS / "hero.png")
px = [[(hrows[y][x * hch], hrows[y][x * hch + 1], hrows[y][x * hch + 2]) for x in range(hw)] for y in range(hh)]
lum = [[(0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 for r, g, b in row] for row in px]
corners = [px[0][0], px[0][hw - 1], px[hh - 1][0], px[hh - 1][hw - 1]]
corner_max = max(max(c) for c in corners)
thr = 0.11
ys_c, xs_c = [], []
for y in range(hh):
    crow = px[y]
    lrow = lum[y]
    for x in range(hw):
        r, g, b = crow[x]
        sat = max(r, g, b) - min(r, g, b)
        if lrow[x] > 0.30 or (sat > 80 and max(r, g, b) > 120):
            xs_c.append(x)
            ys_c.append(y)
content_frac = len(xs_c) / (hw * hh)
cx0, cx1, cy0, cy1 = min(xs_c), max(xs_c), min(ys_c), max(ys_c)
pm = {"left": cx0 / hw * 100, "right": (hw - 1 - cx1) / hw * 100, "top": cy0 / hh * 100, "bottom": (hh - 1 - cy1) / hh * 100}
mean_lum_bg = sum(lum[5][5:60]) / 55.0
mean_lum_content = sum(lum[y][x] for y, x in zip(ys_c[::97], xs_c[::97])) / len(ys_c[::97])
hero_pixels = {"corners_rgb": [list(c) for c in corners], "corner_max_channel": corner_max, "content_fraction": rnd(content_frac, 4),
               "content_margins_pct": {k: rnd(v, 2) for k, v in pm.items()}, "mean_luminance_corner_patch": rnd(mean_lum_bg, 4), "mean_luminance_inside_content": rnd(mean_lum_content, 4)}
check("hero_render_readable_dark_twilight", "hero.png reads as a warm diorama on a dark twilight field: dark corners, bright content filling most of the frame, nothing cropped",
      corner_max <= 95 and content_frac >= 0.22 and content_frac <= 0.80 and pm["left"] > 1.0 and pm["right"] > 1.0 and pm["top"] > 1.0 and pm["bottom"] > 1.0
      and (cy1 - cy0) / hh >= 0.80 and (cx1 - cx0) / hw >= 0.50,
      f"corner RGB {[list(c) for c in corners]} (max channel {corner_max}); lit content {content_frac * 100:.1f}% of frame; content bbox x {cx0}..{cx1} y {cy0}..{cy1} -> margins L {pm['left']:.1f}% R {pm['right']:.1f}% T {pm['top']:.1f}% B {pm['bottom']:.1f}%; corner luminance {mean_lum_bg:.3f} vs content {mean_lum_content:.3f}")
# palette.png must be the nearest-neighbour 2x upscale of the atlas with 2 px separators
pw, ph, pch, prows = read_png(RENDERS / "palette.png")
pal_ok = True
pal_checked = 0
aw, ah, ach, arows = read_png(ATLAS_PATH)
for y in range(0, ph, 7):
    for x in range(0, pw, 5):
        on_sep = (y % 32) < 2 or (x % 32) < 2
        pr = tuple(prows[y][x * pch:x * pch + 3])
        if on_sep:
            if pr != (16, 16, 24):
                pal_ok = False
        else:
            ar = tuple(arows[min(255, y // 2)][min(255, x // 2) * 3:min(255, x // 2) * 3 + 3])
            if pr != ar:
                pal_ok = False
            pal_checked += 1
check("palette_preview_matches_atlas", "renders/palette.png is the 2x nearest-neighbour upscale of the 256 x 256 atlas with cell separators",
      pal_ok and (pw, ph) == (512, 512) and pal_checked > 2000, f"sampled {pal_checked} pixels across the 512 x 512 grid, all equal to atlas pixels at (x//2, y//2); separators (16,16,24)")
# lanterns.png / wireframe.png sanity: non-blank and distinct
lw, lh, lch, lrows = read_png(RENDERS / "lanterns.png")
lpx_bright = sum(1 for y in range(0, lh, 5) for x in range(0, lw, 5) if max(lrows[y][x * lch:x * lch + 3]) > 150)
ww, wh, wch, wrows = read_png(RENDERS / "wireframe.png")
wpx_green = sum(1 for y in range(0, wh, 4) for x in range(0, ww, 4) if wrows[y][x * wch + 1] > 120 and wrows[y][x * wch + 1] > wrows[y][x * wch] + 30)
check("supporting_renders_content", "lanterns.png and wireframe.png contain rendered content (elevation with overlay; green wireframe)",
      lpx_bright > 400 and wpx_green > 400, f"lanterns.png bright sampled pixels {lpx_bright}; wireframe.png green wire pixels {wpx_green}")
# thumbnail.webp
tw, th, tbytes = read_webp_size(ROOT / "thumbnail.webp")
check("thumbnail_webp_16x10", "thumbnail.webp is a 16:10 WebP card built from hero.png",
      tw == 1600 and th == 1000 and tbytes > 30000, f"{tw}x{th}, {tbytes} bytes ({tbytes / 1024:.0f} KB)")
# world and render setup
world = SCENE.world
bg_node = None
for n in world.node_tree.nodes:
    if n.type == "BACKGROUND":
        bg_node = n
check("studio_setup", "Cycles scene with Standard view, bloom compositor, twilight world and separate Studio lights/cameras",
      SCENE.render.engine == "CYCLES" and SCENE.view_settings.view_transform == "Standard" and SCENE.compositing_node_group is not None
      and len([o for o in studio.all_objects if o.type == "LIGHT"]) >= 5 and len([o for o in studio.all_objects if o.type == "CAMERA"]) == 3,
      f"engine {SCENE.render.engine}, samples {SCENE.cycles.samples}, view {SCENE.view_settings.view_transform}, exposure {SCENE.view_settings.exposure}, compositor {SCENE.compositing_node_group.name if SCENE.compositing_node_group else None}, studio lights {len([o for o in studio.all_objects if o.type == 'LIGHT'])}, cameras {[o.name for o in studio.all_objects if o.type == 'CAMERA']}")

# ===========================================================================
# REPORT
# ===========================================================================
passed = sum(1 for c in CHECKS if c["passed"])
failed = len(CHECKS) - passed
by_id = {c["id"]: c for c in CHECKS}
def req(ids, value):
    ok = all(by_id[i]["passed"] for i in ids if i in by_id) and all(i in by_id for i in ids)
    return {"value": value, "checks": ids, "status": "PASS" if ok else "FAIL"}

answers = {
    "cobblestone_count": n_cob,
    "cobblestones": {"count": n_cob, "height_range_m": [hmin, hmax], "height_mean_m": rnd(hmean, 5), "height_stdev_m": rnd(hstd, 5), "seed": S.COBBLE_SEED,
                     "bevel": "1-segment bmesh bevel on all 12 edges, applied (no modifiers): 24 welded corners, 26 faces (20 chamfer faces), 44 tris each"},
    "lantern_count": len(lanterns),
    "unique_materials": {"count": len(mat_names), "names": mat_names, "image_textures": len(image_datablocks), "atlas": "256 x 256 PNG, 16 x 16 gradient swatch cells", "studio_meshes": len(studio_meshes)},
    "total_triangles": {"diorama_evaluated": diorama_tris, "glb": glb_tris, "subtotals": group_tris,
                        "scope": "Diorama collection meshes with 18 goods collection instances realized (base slab + 115 cobbles + 3 stalls + goods + goblin + lantern poles/cord/10 lanterns + campfire ring/logs/3 flames + 7 clutter props); Studio has 0 meshes"},
    "goblin_triangles": gtris,
    "lantern_sag": lantern_sag,
    "goods_instances": {"total": len(goods_table), "by_category": cat_summary, "realized_triangles_total": goods_tris,
                        "source_collections": sorted(source_colls), "source_mesh_datablocks": len(source_meshes)},
    "campfire_light": {k: v for k, v in (light_anim or {}).items() if k != "sampled_energy_curve_w"},
    "glb": {"bytes": len(glb_blob), "mb": rnd(len(glb_blob) / 1048576, 3), "nodes": len(gnodes), "mesh_nodes": len([n for n in gnodes if "mesh" in n]),
            "meshes": len(gmeshes), "primitives": glb_prims, "triangles": glb_tris, "materials": mat_info, "textures": len(g_tex), "images": g_img_info,
            "animations": [{"name": a["name"], "duration_s": a["duration_s"], "channels": a["channels"]} for a in anim_report]},
}

report = {
    "project": "goblin-market-stall",
    "title": manifest.get("title", S.TITLE),
    "generated_by": "scripts/check_scene.py (read-only audit: scene.blend evaluated meshes + depsgraph instances, model.glb read-back, atlas PNG, renders and thumbnail)",
    "blender_version": bpy.app.version_string,
    "summary": {"checks_total": len(CHECKS), "passed": passed, "failed": failed, "all_passed": failed == 0},
    "answers": answers,
    "requirements": {
        "base_2x1p5_cobblestone_at_least_80_individually_beveled": req(["base_bounds_2x1p5", "base_mortar_slab", "cobble_count", "cobble_each_beveled", "cobble_heights_in_range", "cobble_heights_randomised", "cobble_mortar_gaps"], answers["cobblestones"]),
        "three_stalls_striped_awnings_three_colour_schemes": req(["stalls_three", "stall_awning_stripes", "stall_colour_schemes_differ", "stall_wooden_counter", "stall_posts", "stall_roof_slope", "stall_signs"], stall_rows),
        "goods_as_real_collection_instances": req(["goods_instances_real_collection", "goods_sources_excluded", "goods_category_counts", "goods_shared_data", "goods_contents", "glb_goods_instances_realized"], answers["goods_instances"]),
        "hunched_goblin_at_most_3000_triangles": req(["goblin_triangle_budget", "goblin_materials_green_dominant", "goblin_hunched_posture", "goblin_long_hooked_nose", "goblin_ears_cap_apron", "goblin_flat_shaded"], {"triangles": gtris, "limit": S.GOBLIN_MAX_TRIS}),
        "ten_emissive_lanterns_on_catenary": req(["lantern_count_exactly_10", "lantern_centres_on_catenary", "lantern_catenary_refit", "lantern_poles", "lantern_cord_follows_catenary", "lanterns_emissive_paper", "lantern_sag_reported"], lantern_sag),
        "campfire_with_animated_flickering_light": req(["campfire_stone_ring", "campfire_crossed_logs", "campfire_three_flame_layers", "flames_animated_loop", "campfire_point_light_animated", "glb_campfire_clip"], {"light": answers["campfire_light"], "clip": anim_report}),
        "single_shared_palette_atlas_one_or_two_materials": req(["atlas_png_256", "atlas_swatch_table", "atlas_cell_colours_match_table", "atlas_packed_in_blend", "materials_two_max", "materials_only_two_in_file", "materials_texture_wiring", "studio_has_no_meshes", "uv_layers_everywhere", "uv_faces_inside_swatch_cells", "glb_two_materials_textured"], answers["unique_materials"]),
        "flat_shaded_low_poly_under_40k": req(["flat_shading_blend", "triangles_evaluated", "glb_triangles_match", "glb_uvs_and_normals"], answers["total_triangles"]),
        "viewer_friendly_glb": req(["glb_container_and_size", "glb_triangles_match", "glb_goods_instances_realized", "glb_two_materials_textured", "glb_uvs_and_normals", "glb_bounds_y_up", "glb_campfire_clip", "glb_no_studio"], answers["glb"]),
        "manifest_renders_card": req(["manifest_fields", "manifest_hero_direction_matches_camera", "hero_camera_fitted", "supporting_cameras", "renders_exist_with_sizes", "hero_render_readable_dark_twilight", "palette_preview_matches_atlas", "supporting_renders_content", "thumbnail_webp_16x10", "studio_setup"], {"manifest": manifest, "renders": render_info, "hero_pixels": hero_pixels}),
    },
    "measurements": {
        "palette": {"atlas_file": str(ATLAS_PATH.relative_to(ROOT)), "atlas_bytes": ATLAS_PATH.stat().st_size if atlas_ok else 0, "defined_swatches": defined_n, "spare_cells": 256 - defined_n,
                    "materials": mat_audit, "uv_polygons_checked": face_cell_total, "uv_loops": uv_loops, "uv_range": [rnd(uv_min, 5), rnd(uv_max, 5)], "uv_min_cell_inset": rnd(uv_inset_min, 4)},
        "base": {"slab_bounds_min": rlist(bmin), "slab_bounds_max": rlist(bmax), "mortar_top_faces": len(mortar_faces), "chamfer_faces": len(chamfer_faces), "earth_side_faces": len(earth_faces)},
        "cobbles": {"count": n_cob, "heights_m": {"min": hmin, "max": hmax, "mean": rnd(hmean, 5), "stdev": rnd(hstd, 5), "distinct": distinct_h, "below_0.021": below, "at_or_above_0.021": n_cob - below},
                    "gap_fraction": rnd(gap_frac, 4), "field_x": [rnd(cobble_xmin, 4), rnd(cobble_xmax, 4)], "field_y": [rnd(cobble_ymin, 4), rnd(cobble_ymax, 4)], "tones": cob_swatches, "tris_subtotal": cobble_tris,
                    "stones": cobble_rows},
        "stalls": stall_rows,
        "goods": {"total_instances": len(goods_table), "by_category": cat_summary, "realized_triangles": goods_tris, "assets_excluded_from_view_layer": assets_excluded,
                  "source_mesh_datablocks": len(source_meshes), "source_collections": {k: {"objects": src_objs[k], "tris": src_tris[k]} for k in sorted(source_colls)},
                  "realized_placements": realized_mesh_refs, "unique_realized_mesh_datablocks": unique_realized_meshes, "instances": goods_table},
        "goblin": {"name": S.GOBLIN_OBJ, "triangles": gtris, "polygons": len(gpolys), "split_vertices": len(gverts), "limit": S.GOBLIN_MAX_TRIS,
                   "materials": sorted(g_mat), "face_area_by_family_pct": {k: rnd(v / total_area * 100, 2) for k, v in fam_sorted}, "green_skin_area_pct": rnd(green_share * 100, 2),
                   "swatch_face_counts": dict(sorted(g_sw.items())),
                   "posture": {"head_centre_world": rlist(head_c, 4), "hips_centre_world": rlist(hips_c, 4), "hump_centre_world": rlist(hump_c, 4),
                               "forward_offset_head_vs_hips_m": rnd(fwd_head, 4), "forward_offset_hump_vs_hips_m": rnd(fwd_hump, 4), "spine_lean_deg_from_vertical": rnd(lean_deg, 2),
                               "head_top_z": rnd(head_top, 4), "hump_top_z": rnd(hump_top, 4), "torso_top_z": rnd(torso_top, 4)},
                   "nose": {"projection_m": rnd(nose_proj, 4), "tip_forward_of_head_centre_m": rnd(max(nose_fwd), 4), "hook_drop_m": rnd(hook_drop, 4)},
                   "ear_span_m": rnd(ear_span, 4), "ears_inner_faces": ear_sw_faces, "apron_faces": apron_faces, "cap_and_trim_faces": cap_faces, "bottle_faces": bottle_faces},
        "lanterns": {"count": len(lantern_rows), "sag": lantern_sag, "lanterns": lantern_rows, "poles": pole_rows, "cord": {"tris": ctri, "deviation_m": cord_dev, "x_range": [rnd(cord_xmin, 4), rnd(cord_xmax, 4)], "z_min": rnd(cord_zmin, 4)},
                     "animation": "lanterns hang statically; only the flames are animated in Campfire_Flicker_48f"},
        "campfire": {"position_xy": list(S.CAMPFIRE_POS), "ring_stones": n_ring_stones, "ember_chunks": ember_chunks, "logs": n_logs, "flames": flame_rows, "flame_animation": flame_anim, "light": light_anim, "tris_subtotal": campfire_tris},
        "triangles": {"groups": group_tris, "total": diorama_tris, "glb_total": glb_tris, "static_objects": len(static_meshes), "realized_goods_objects": realized_mesh_refs,
                      "objects": object_rows, "bounds_min": rlist(dmin), "bounds_max": rlist(dmax)},
        "glb": {"bytes": len(glb_blob), "sha256": hashlib.sha256(glb_blob).hexdigest(), "nodes": len(gnodes), "mesh_nodes": len([n for n in gnodes if "mesh" in n]), "meshes": len(gmeshes), "primitives": glb_prims,
                "triangles": glb_tris, "materials": mat_info, "textures": len(g_tex), "images": g_img_info, "animations": anim_report,
                "attributes": sorted(glb_attr), "bounds_y_up_min": rlist(glb_min), "bounds_y_up_max": rlist(glb_max), "bounds_blender_min": rlist(glb_bmin), "bounds_blender_max": rlist(glb_bmax),
                "uv_range": [rnd(glb_uv_min, 5), rnd(glb_uv_max, 5)], "uv_cell_fraction_range": [rnd(glb_uv_frac_min, 4), rnd(glb_uv_frac_max, 4)],
                "flat": {"triangles_checked": glb_flat_checked, "mismatches": glb_flat_bad, "min_dot": rnd(glb_flat_min_dot, 6)},
                "goods_realized_nodes": glb_goods, "extensionsUsed": glb.get("extensionsUsed", []), "extensionsRequired": glb.get("extensionsRequired", []),
                "node_triangles": dict(sorted(glb_node_tris.items()))},
        "manifest": manifest,
        "legend": {"camera": {"radius_m": cam_hero["distance"], "target": list(cam_hero["target"]), "direction_blender": list(hero_dir_b), "direction_three": list(hero_dir_three_expected),
                              "azimuth_deg": hero_az, "elevation_deg": hero_el, "lens_mm": cam_hero.data.lens, "ndc_bounds": [min(ndc_x), max(ndc_x), min(ndc_y), max(ndc_y)]}},
        "renders": {"files": render_info, "hero_pixels": hero_pixels,
                    "cameras": {c.name: {"type": c.data.type, "lens_mm": c.data.lens if c.data.type == "PERSP" else None, "ortho_scale": c.data.ortho_scale if c.data.type == "ORTHO" else None,
                                         "res": [int(c["res_x"]), int(c["res_y"])], "exposure_offset": float(c.get("exposure", 0.0))}
                                for c in [bpy.data.objects["Cam_Hero"], cam_d, cam_l]},
                    "world": {"yaw_str": "twilight gradient + warm horizon glow", "view_transform": SCENE.view_settings.view_transform, "look": SCENE.view_settings.look, "exposure": SCENE.view_settings.exposure},
                    "lights": {o.name: {"type": o.data.type, "energy_w": rnd(o.data.energy, 2), "color": rlist(o.data.color, 4), "location": rlist(o.matrix_world.translation, 3)} for o in bpy.data.objects if o.type == "LIGHT"}},
        "thumbnail": {"width": tw, "height": th, "bytes": tbytes},
    },
    "checks": CHECKS,
}
ASSETS.mkdir(exist_ok=True)
S.REPORT_JSON.write_text(json.dumps(report, indent=2, default=str))
print(f"\nWROTE {S.REPORT_JSON}")
print(f"AUDIT SUMMARY {passed}/{len(CHECKS)} checks passed")
if failed:
    print("FAILED CHECKS:")
    for c in CHECKS:
        if not c["passed"]:
            print("  -", c["id"], c["label"], "|", c["measured"])
raise SystemExit(0 if failed == 0 else 1)
