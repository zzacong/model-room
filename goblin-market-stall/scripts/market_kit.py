"""Geometry, atlas and material toolkit for Twilight Bazaar.

Everything here is procedural and deterministic. `MeshBuilder` creates
flat-shaded, per-face-coloured meshes whose entire look comes from UVs into
one 256 x 256 gradient atlas: every face picks a named swatch and a tone band
(dark / mid / light) inside that swatch's 16 x 16 px cell, and its corners are
auto-fitted into that band from the face's bounding box in its dominant plane.
"""
from __future__ import annotations

import json
import math
import struct
import zlib

import bpy
from mathutils import Euler, Matrix, Vector

import market_spec as S


# ===========================================================================
# PNG writer + palette atlas
# ===========================================================================
def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path: str, width: int, height: int, rows) -> None:
    """Write 8-bit RGB PNG. rows = list of height rows (top to bottom) of (r, g, b) tuples."""
    raw = bytearray()
    for row in rows:
        raw.append(0)
        for r, g, b in row:
            raw.extend((int(r) & 255, int(g) & 255, int(b) & 255))
    data = b"\x89PNG\r\n\x1a\n"
    data += _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    data += _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    data += _png_chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(data)


def swatch_colour_at(index: int, t: float):
    """Gradient colour of swatch `index` at height t in [0, 1] (0 = bottom, 1 = top)."""
    base = S.hex_to_rgb(S.SWATCH_HEX[index])
    top = (255, 250, 240)
    bot = (12, 10, 20)
    if index >= len(S.SWATCHES):
        top, bot = (70, 72, 92), (24, 24, 34)
    hi = 0.10
    lo = 0.15
    return tuple(int(round(base[k] + (top[k] - base[k]) * hi * t + (bot[k] - base[k]) * lo * (1.0 - t))) for k in range(3))


def atlas_rows():
    """256 rows (top to bottom) of RGB tuples for the 16 x 16 gradient atlas."""
    rows = []
    n = S.ATLAS_SIZE
    cell = S.ATLAS_CELL_PX
    for img_row in range(n):
        v_from_bottom = n - 1 - img_row
        row_idx = v_from_bottom // cell
        py = v_from_bottom % cell
        t = py / (cell - 1)
        row = []
        for x in range(n):
            col = x // cell
            row.append(swatch_colour_at(row_idx * S.ATLAS_GRID + col, t))
        rows.append(row)
    return rows


def swatch_table():
    items = []
    for idx, name in enumerate(S.SWATCH_NAMES):
        u0, v0, u1, v1 = S.cell_rect(idx)
        col, row = idx % S.ATLAS_GRID, idx // S.ATLAS_GRID
        items.append({
            "index": idx, "name": name, "col": col, "row": row,
            "hex": S.SWATCH_HEX[idx], "base_rgb": list(S.hex_to_rgb(S.SWATCH_HEX[idx])),
            "emissive": name in S.EMISSIVE_SWATCHES,
            "uv_rect": [round(u0, 6), round(v0, 6), round(u1, 6), round(v1, 6)],
            "uv_inset_rect": [round(u0 + S.UV_INSET / S.ATLAS_GRID, 6), round(v0 + S.UV_INSET / S.ATLAS_GRID, 6),
                              round(u1 - S.UV_INSET / S.ATLAS_GRID, 6), round(v1 - S.UV_INSET / S.ATLAS_GRID, 6)],
        })
    return {
        "image": "palette_atlas.png", "size": S.ATLAS_SIZE, "grid": S.ATLAS_GRID,
        "cell_px": S.ATLAS_CELL_PX, "layout": "index = row * 16 + col; row 0 is the bottom row (v = 0)",
        "gradient": "vertical: bottom = base darkened 17% toward black, top = base lightened 16% toward warm white",
        "tone_bands_v_in_cell": {str(k): list(v) for k, v in S.TONE_BANDS.items()},
        "defined_swatches": len(S.SWATCHES), "spare_cells": S.SPARE_COUNT,
        "emissive_swatches": sorted(S.EMISSIVE_SWATCHES),
        "swatches": items,
    }


def generate_atlas(save_json=True):
    S.ASSETS.mkdir(parents=True, exist_ok=True)
    rows = atlas_rows()
    write_png(str(S.ATLAS_PNG), S.ATLAS_SIZE, S.ATLAS_SIZE, rows)
    if save_json:
        table = swatch_table()
        S.SWATCH_JSON.write_text(json.dumps(table, indent=2))
        return table
    return None


# ===========================================================================
# Materials
# ===========================================================================
def create_materials(image, emission_strength=3.2):
    """Create the only two materials used by the diorama, both reading one atlas."""
    mats = {}
    mat = bpy.data.materials.new(S.MAT_PALETTE)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.name = "Palette_Atlas"
    tex.image = image
    tex.interpolation = "Linear"
    tex.extension = "CLIP"
    tex.location = (-360, 220)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.82
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.28
    mat.diffuse_color = (0.6, 0.55, 0.5, 1.0)
    mat["atlas_image"] = S.ATLAS_IMAGE_NAME
    mats[S.MAT_PALETTE] = mat

    emat = bpy.data.materials.new(S.MAT_EMISSIVE)
    emat.use_nodes = True
    ent = emat.node_tree
    ebsdf = ent.nodes["Principled BSDF"]
    etex = ent.nodes.new("ShaderNodeTexImage")
    etex.name = "Palette_Atlas"
    etex.image = image
    etex.interpolation = "Linear"
    etex.extension = "CLIP"
    etex.location = (-360, 220)
    ent.links.new(etex.outputs["Color"], ebsdf.inputs["Base Color"])
    ent.links.new(etex.outputs["Color"], ebsdf.inputs["Emission Color"])
    ebsdf.inputs["Emission Strength"].default_value = emission_strength
    ebsdf.inputs["Roughness"].default_value = 0.55
    ebsdf.inputs["Metallic"].default_value = 0.0
    ebsdf.inputs["Specular IOR Level"].default_value = 0.3
    emat.diffuse_color = (1.0, 0.7, 0.3, 1.0)
    emat["atlas_image"] = S.ATLAS_IMAGE_NAME
    mats[S.MAT_EMISSIVE] = emat
    return mats


# ===========================================================================
# Small math helpers
# ===========================================================================
def V(p):
    return Vector((float(p[0]), float(p[1]), float(p[2])))


def rot_z_pts(pts, center, deg):
    if abs(deg) < 1e-9:
        return [V(p) for p in pts]
    c = V(center)
    m = Matrix.Rotation(math.radians(deg), 3, "Z")
    return [m @ (V(p) - c) + c for p in pts]


def convex_hull_pts(pts, axis, sides=6, phase=0.0, up=(0.0, 0.0, 1.0)):
    """Return ring offsets (no translation) of a regular `sides` polygon around `axis`."""
    a = axis.normalized()
    u = V(up)
    if abs(a.dot(u)) > 0.98:
        u = V((1.0, 0.0, 0.0))
    n = a.cross(u).normalized()
    b = n.cross(a).normalized()
    out = []
    for k in range(sides):
        ang = phase + 2.0 * math.pi * k / sides
        out.append((n * math.cos(ang) + b * math.sin(ang)))
    return out


# ===========================================================================
# Flat-shaded palette mesh builder
# ===========================================================================
class MeshBuilder:
    def __init__(self, name):
        self.name = name
        self.faces = []  # dicts: pts (list of Vector), swatch (str), tone (int|None), mat (0|1), group (str|None)

    # ---- core ------------------------------------------------------------
    def add(self, pts, swatch, tone=None, mat=None, group=None, outward_center=None):
        pts = [V(p) for p in pts]
        if len(pts) < 3:
            return
        # drop consecutive duplicates (apex collapse)
        clean = [pts[0]]
        for p in pts[1:]:
            if (p - clean[-1]).length > 1e-9:
                clean.append(p)
        if len(clean) > 1 and (clean[0] - clean[-1]).length <= 1e-9:
            clean.pop()
        if len(clean) < 3:
            return
        if outward_center is not None:
            n = (clean[1] - clean[0]).cross(clean[2] - clean[0])
            if n.length > 1e-12:
                fc = sum(clean, Vector()) / len(clean)
                if n.dot(fc - V(outward_center)) < 0.0:
                    clean.reverse()
        if mat is None:
            mat = 1 if swatch in S.EMISSIVE_SWATCHES else 0
        if swatch not in S.SWATCH_INDEX:
            raise KeyError(f"unknown swatch {swatch!r} on {self.name}")
        self.faces.append({"pts": clean, "swatch": swatch, "tone": tone, "mat": mat, "group": group})

    def quad(self, p0, p1, p2, p3, swatch, tone=None, mat=None, group=None, facing=None):
        if facing is not None:
            self.add([p0, p1, p2, p3], swatch, tone, mat, group, outward_center=None)
            n = (V(p1) - V(p0)).cross(V(p2) - V(p0))
            if n.dot(V(facing)) < 0:
                self.faces[-1]["pts"].reverse()
        else:
            self.add([p0, p1, p2, p3], swatch, tone, mat, group)

    def tri(self, p0, p1, p2, swatch, tone=None, mat=None, group=None, facing=None):
        self.add([p0, p1, p2], swatch, tone, mat, group)
        if facing is not None:
            n = (V(p1) - V(p0)).cross(V(p2) - V(p0))
            if n.dot(V(facing)) < 0:
                self.faces[-1]["pts"].reverse()

    # ---- primitives ------------------------------------------------------
    def box(self, center, size, swatch, tone=None, face_swatches=None, face_tones=None,
            rot_z=0.0, group=None, skip=()):
        """Axis-aligned (optionally Z-rotated) box. face keys: front(-Y) back(+Y) left(-X) right(+X) top bottom."""
        cx, cy, cz = center
        sx, sy, sz = size
        x0, x1 = cx - sx / 2, cx + sx / 2
        y0, y1 = cy - sy / 2, cy + sy / 2
        z0, z1 = cz - sz / 2, cz + sz / 2
        fs = face_swatches or {}
        ft = face_tones or {}
        defs = {
            "front": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            "back": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            "right": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            "left": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
            "top": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            "bottom": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
        }
        for key, pts in defs.items():
            if key in skip:
                continue
            if rot_z:
                pts = rot_z_pts(pts, center, rot_z)
            sw = fs.get(key, swatch)
            tn = ft.get(key, tone)
            self.add(pts, sw, tn, group=group)

    def beam(self, p0, p1, width, thick, swatch, up=(0.0, 0.0, 1.0), tone=None, group=None,
             end_swatch=None, face_swatches=None, face_tones=None):
        """Oriented box from p0 to p1. `width` is along axis x up, `thick` along the remaining side."""
        a = V(p0)
        b = V(p1)
        axis = b - a
        length = axis.length
        if length < 1e-9:
            return
        axis = axis / length
        u = V(up)
        if abs(axis.dot(u)) > 0.985:
            u = V((0.0, 1.0, 0.0))
            if abs(axis.dot(u)) > 0.985:
                u = V((1.0, 0.0, 0.0))
        side = axis.cross(u).normalized()
        up2 = side.cross(axis).normalized()
        hw, ht = width / 2.0, thick / 2.0
        def ring(p):
            return [p + side * sx * hw + up2 * st * ht for sx, st in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        ra = ring(a)
        rb = ring(b)
        mid = (a + b) / 2.0
        fs = face_swatches or {}
        ft = face_tones or {}
        # four sides
        for k, key in enumerate(("u_neg", "side_pos", "u_pos", "side_neg")):
            k2 = (k + 1) % 4
            sw = fs.get(key, swatch)
            self.add([ra[k], ra[k2], rb[k2], rb[k]], sw, ft.get(key, tone), group=group, outward_center=mid)
        # end caps
        self.add([ra[0], ra[1], ra[2], ra[3]], end_swatch or fs.get("start", swatch), ft.get("start", tone), group=group, outward_center=mid)
        self.add([rb[0], rb[1], rb[2], rb[3]], end_swatch or fs.get("end", swatch), ft.get("end", tone), group=group, outward_center=mid)

    def tube(self, points, radii, sides=6, swatch="wood_mid", tone=None, group=None, caps=True,
             seg_swatches=None, up_hint=(0.0, 0.0, 1.0), phase=0.0, cap_swatch=None, outward=False, seg_tones=None):
        """Polyline tube with per-point radii (0 -> apex). Great for limbs, cords, sausages, noses."""
        pts = [V(p) for p in points]
        n = len(pts)
        if isinstance(radii, (int, float)):
            radii = [float(radii)] * n
        rays = []
        for i in range(n):
            if i == 0:
                t = pts[1] - pts[0]
            elif i == n - 1:
                t = pts[-1] - pts[-2]
            else:
                t = (pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()
            if t.length < 1e-9:
                t = pts[1] - pts[0]
            t.normalize()
            u = V(up_hint)
            if abs(t.dot(u)) > 0.97:
                u = V((0.0, 1.0, 0.0))
                if abs(t.dot(u)) > 0.97:
                    u = V((1.0, 0.0, 0.0))
            nrm = t.cross(u).normalized()
            binrm = nrm.cross(t).normalized()
            rays.append((t, nrm, binrm))
        rings = []
        for i in range(n):
            r = radii[i]
            t, nrm, binrm = rays[i]
            if r <= 1e-6:
                rings.append([pts[i]])
            else:
                ring = []
                for k in range(sides):
                    ang = phase + 2.0 * math.pi * k / sides
                    ring.append(pts[i] + nrm * (math.cos(ang) * r) + binrm * (math.sin(ang) * r))
                rings.append(ring)
        for i in range(n - 1):
            ra, rb = rings[i], rings[i + 1]
            sw = seg_swatches[i] if seg_swatches else swatch
            tn = seg_tones[i] if seg_tones else tone
            mid = (pts[i] + pts[i + 1]) / 2.0
            if len(ra) == sides and len(rb) == sides:
                for k in range(sides):
                    k2 = (k + 1) % sides
                    self.add([ra[k], ra[k2], rb[k2], rb[k]], sw, tn, group=group, outward_center=mid)
            elif len(ra) == sides and len(rb) == 1:
                for k in range(sides):
                    k2 = (k + 1) % sides
                    self.add([ra[k], ra[k2], rb[0]], sw, tn, group=group, outward_center=mid)
            elif len(ra) == 1 and len(rb) == sides:
                for k in range(sides):
                    k2 = (k + 1) % sides
                    self.add([ra[0], rb[k2], rb[k]], sw, tn, group=group, outward_center=mid)
        if caps:
            csw = cap_swatch or (seg_swatches[0] if seg_swatches else swatch)
            if len(rings[0]) == sides:
                self.add(rings[0], csw, tone, group=group, outward_center=pts[0] + (pts[0] - pts[1]))
            csw2 = cap_swatch or (seg_swatches[-1] if seg_swatches else swatch)
            if len(rings[-1]) == sides:
                self.add(rings[-1], csw2, tone, group=group, outward_center=pts[-1] + (pts[-1] - pts[-2]))

    def ellipsoid(self, center, radii, segs=8, rings=4, swatch="goblin_skin", tone=None, group=None,
                  rot=None, mat=None, lat0=-90.0, lat1=90.0, phase=0.0, flip=False):
        """Low-poly UV ellipsoid. rings = number of latitude bands between lat0 and lat1."""
        c = V(center)
        rx, ry, rz = radii
        rm = Euler([math.radians(a) for a in rot], "XYZ").to_matrix() if rot else Matrix.Identity(3)
        cols = segs
        bands = []
        for i in range(rings + 1):
            lat = math.radians(lat0 + (lat1 - lat0) * i / rings)
            cl, sl = math.cos(lat), math.sin(lat)
            if abs(cl) < 1e-7:
                bands.append(None)  # pole
            else:
                ring = []
                for k in range(cols):
                    lon = phase + 2.0 * math.pi * k / cols
                    off = Vector((rx * cl * math.cos(lon), ry * cl * math.sin(lon), rz * sl))
                    ring.append(c + rm @ off)
                bands.append(ring)
        for i in range(rings):
            top, bot = bands[i], bands[i + 1]
            if top is None and bot is None:
                continue
            ref = c
            if top is None:
                apex = c + rm @ Vector((0, 0, rz * math.sin(math.radians(lat0 + (lat1 - lat0) * i / rings))))
                for k in range(cols):
                    k2 = (k + 1) % cols
                    self.add([apex, bot[k], bot[k2]] if not flip else [apex, bot[k2], bot[k]],
                             swatch, tone, mat, group, outward_center=ref)
            elif bot is None:
                apex = c + rm @ Vector((0, 0, rz * math.sin(math.radians(lat0 + (lat1 - lat0) * (i + 1) / rings))))
                for k in range(cols):
                    k2 = (k + 1) % cols
                    self.add([top[k], top[k2], apex] if not flip else [top[k2], top[k], apex],
                             swatch, tone, mat, group, outward_center=ref)
            else:
                for k in range(cols):
                    k2 = (k + 1) % cols
                    self.add([top[k], top[k2], bot[k2], bot[k]],
                             swatch, tone, mat, group, outward_center=ref)

    def extrude_poly(self, poly2d, z0, z1, swatch, swatch_top=None, swatch_bottom=None, tone=None,
                     group=None, mat=None, centre_xy=None, top_tone=None):
        """Extrude a simple 2D polygon (x, y) from z0 to z1, outward-facing."""
        pts_b = [Vector((x, y, z0)) for x, y in poly2d]
        pts_t = [Vector((x, y, z1)) for x, y in poly2d]
        cx = sum(p[0] for p in poly2d) / len(poly2d) if centre_xy is None else centre_xy[0]
        cy = sum(p[1] for p in poly2d) / len(poly2d) if centre_xy is None else centre_xy[1]
        ref = Vector((cx, cy, (z0 + z1) / 2.0))
        n = len(poly2d)
        for k in range(n):
            k2 = (k + 1) % n
            self.add([pts_b[k], pts_b[k2], pts_t[k2], pts_t[k]], swatch, tone, mat, group, outward_center=ref)
        self.add(pts_t, swatch_top or swatch, top_tone if top_tone is not None else tone, mat, group, outward_center=ref)
        if swatch_bottom is not None:
            self.add(pts_b, swatch_bottom, tone, mat, group, outward_center=ref)

    def cone(self, base, tip, radius, sides=5, swatch="wood_mid", tone=None, group=None, up_hint=(0, 0, 1), cap=False):
        self.tube([base, tip], [radius, 0.0], sides, swatch, tone, group, caps=cap, up_hint=up_hint)

    def octa(self, center, radii, swatch, tone=None, group=None, mat=None):
        self.ellipsoid(center, radii, segs=4, rings=2, swatch=swatch, tone=tone, group=group, mat=mat, phase=math.pi / 4)

    def diamond(self, base, top, radius, swatch="trim_gold", sides=4, group=None, tone=None, mat=None):
        """Bipyramid gem between base and top."""
        b, t = V(base), V(top)
        mid = (b + t) / 2.0
        axis = t - b
        ring = [mid + o * radius for o in convex_hull_pts([], axis, sides=sides, up=(0, 0, 1))]
        for k in range(sides):
            k2 = (k + 1) % sides
            self.add([b, ring[k], ring[k2]], swatch, tone, mat, group, outward_center=mid)
            self.add([t, ring[k2], ring[k]], swatch, tone, mat, group, outward_center=mid)

    # ---- mesh creation ---------------------------------------------------
    def finish(self, collection, materials, location=(0.0, 0.0, 0.0), rot_z=0.0, rot=None,
               parent=None, props=None, mesh_name=None):
        return create_mesh_object(self.name, self.faces, collection, materials, location=location,
                                  rot_z=rot_z, rot=rot, parent=parent, props=props, mesh_name=mesh_name)


def create_mesh_object(name, faces, collection, materials, location=(0.0, 0.0, 0.0), rot_z=0.0,
                       rot=None, parent=None, props=None, mesh_name=None, groups_override=None):
    """Build a flat-shaded palette mesh object from a list of face dicts (pts/swatch/tone/mat/group)."""
    verts = []
    polys = []
    face_meta = []
    groups = {}
    for f0 in faces:
        pts = f0["pts"]
        variants = [pts]
        if len(pts) == 4:
            # Twisted / non-planar quads would triangulate with flipped geometric normals in glTF,
            # so such quads are split here into two consistently wound triangles.
            p0, p1, p2, p3 = pts
            nx = (p1 - p0).cross(p2 - p0)
            ny = (p2 - p0).cross(p3 - p0)
            if nx.length > 1e-12 and ny.length > 1e-12 and nx.normalized().dot(ny.normalized()) < 0.9997:
                n_newell = Vector((0.0, 0.0, 0.0))
                for i in range(4):
                    a, b = pts[i], pts[(i + 1) % 4]
                    n_newell.x += (a.y - b.y) * (a.z + b.z)
                    n_newell.y += (a.z - b.z) * (a.x + b.x)
                    n_newell.z += (a.x - b.x) * (a.y + b.y)
                splits = None
                for tri_pair in (([p0, p1, p2], [p0, p2, p3]), ([p1, p2, p3], [p3, p0, p1])):
                    if all((t[1] - t[0]).cross(t[2] - t[0]).dot(n_newell) > 0.0 for t in tri_pair):
                        splits = tri_pair
                        break
                if splits is None:
                    splits = ([p0, p1, p2], [p0, p2, p3])
                    splits = tuple(t if (t[1] - t[0]).cross(t[2] - t[0]).dot(n_newell) >= 0.0 else [t[0], t[2], t[1]] for t in splits)
                variants = list(splits)
        for pts_v in variants:
            f = dict(f0)
            f["pts"] = list(pts_v)
            idx = []
            for p in f["pts"]:
                idx.append(len(verts))
                verts.append((p.x, p.y, p.z))
            polys.append(tuple(idx))
            face_meta.append(f)
            if f.get("group"):
                groups.setdefault(f["group"], []).extend(idx)
    if groups_override:
        for gname, idxs in groups_override.items():
            groups.setdefault(gname, []).extend(idxs)
    me = bpy.data.meshes.new(mesh_name or (name + "_mesh"))
    me.from_pydata(verts, [], polys)
    me.update()
    me.materials.append(materials[S.MAT_PALETTE])
    me.materials.append(materials[S.MAT_EMISSIVE])
    for poly in me.polygons:
        poly.use_smooth = False
    sw_attr = me.attributes.new("swatch_id", "INT", "FACE")
    sw_ids = []
    for poly, f in zip(me.polygons, face_meta):
        poly.material_index = f.get("mat", 0)
        sw_ids.append(S.swatch_index(f["swatch"]))
    sw_attr.data.foreach_set("value", sw_ids)
    uv = me.uv_layers.new(name="UVMap")
    me.update()
    nrm_all = [tuple(p.normal) for p in me.polygons]
    inv = 1.0 / S.ATLAS_GRID
    lo_u, hi_u = S.UV_INSET, 1.0 - S.UV_INSET
    for poly, f, nrm in zip(me.polygons, face_meta, nrm_all):
        nx, ny, nz = nrm
        ax = max(range(3), key=lambda k: abs((nx, ny, nz)[k]))
        u_ax, v_ax = [(1, 2), (2, 0), (0, 1)][ax]
        cos = [verts[vi] for vi in poly.vertices]
        us = [c[u_ax] for c in cos]
        vs = [c[v_ax] for c in cos]
        umin, umax = min(us), max(us)
        vmin, vmax = min(vs), max(vs)
        du = (umax - umin) or 1.0
        dv = (vmax - vmin) or 1.0
        idx = S.swatch_index(f["swatch"])
        col, row = idx % S.ATLAS_GRID, idx // S.ATLAS_GRID
        tone = f.get("tone")
        if tone is None:
            score = -0.30 * nx - 0.45 * ny + 0.84 * nz
            tone = 2 if score >= 0.38 else (0 if score <= -0.12 else 1)
        vlo, vhi = S.TONE_BANDS[tone]
        for li, vi in zip(poly.loop_indices, poly.vertices):
            c = verts[vi]
            su = (c[u_ax] - umin) / du
            sv = (c[v_ax] - vmin) / dv
            u = (col + lo_u + (hi_u - lo_u) * su) * inv
            v = (row + vlo + (vhi - vlo) * sv) * inv
            uv.data[li].uv = (u, v)
    me.update()
    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    obj.location = location
    if rot is not None:
        obj.rotation_euler = rot
    elif rot_z:
        obj.rotation_euler = (0.0, 0.0, math.radians(rot_z))
    if parent is not None:
        obj.parent = parent
    for gname, idxs in groups.items():
        vg = obj.vertex_groups.new(name=gname)
        vg.add(sorted(set(idxs)), 1.0, "REPLACE")
    if props:
        for k, v in props.items():
            obj[k] = v
    return obj


def tri_count(obj_or_mesh):
    """Triangle count of a plain mesh datablock (fan triangulation)."""
    me = obj_or_mesh.data if hasattr(obj_or_mesh, "data") else obj_or_mesh
    return sum(len(p.vertices) - 2 for p in me.polygons)
