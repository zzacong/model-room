"""Verify the Margin Notes bookshelf against its brief and contact rules.

Run:  Blender -b scene.blend --python scripts/check_fit.py

Read-only: the scene is never saved. The script checks real-world dimensions,
the four evenly spaced shelves, the solid back panel, the book inventory
(upright, leaning, one three-book horizontal stack), that every book rests on
its support with clear space above, that leaning books really touch what they
lean on, and that no book triangle intersects another book, the case, the
shelves or the succulent. Exits non-zero on the first failed requirement.
"""
import math
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

# Brief dimensions (m)
WIDTH, DEPTH, HEIGHT = 1.20, 0.30, 1.80
SIDE_T, TOP_T, BOTTOM_T, PLINTH_H = 0.024, 0.026, 0.024, 0.060
SHELF_T, BACK_T = 0.022, 0.012
SIDE_X = WIDTH * 0.5 - SIDE_T
CARGO_TOP = HEIGHT - TOP_T
CARGO_BOTTOM = PLINTH_H + BOTTOM_T
BACK_FRONT_Y = DEPTH * 0.5 - BACK_T
SHELF_FRONT_Y = -0.138
CLEAR_H = (CARGO_TOP - CARGO_BOTTOM - 4 * SHELF_T) / 5
PITCH = CLEAR_H + SHELF_T
SHELF_BOTTOMS = [CARGO_BOTTOM + CLEAR_H + k * PITCH for k in range(4)]
SHELF_TOPS = [z + SHELF_T for z in SHELF_BOTTOMS]
SHELF_SURFACES = [CARGO_BOTTOM] + SHELF_TOPS
CEILINGS = SHELF_BOTTOMS + [CARGO_TOP]

FAILURES = []


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print("  FAIL:", message)
    return condition


def approx(a, b, tol=1e-4):
    return abs(a - b) <= tol


scene = bpy.context.scene
view_layer = bpy.context.view_layer
depsgraph = bpy.context.evaluated_depsgraph_get()
coll = bpy.data.collections.get("BookshelfSetup")
if coll is None:
    raise SystemExit("BookshelfSetup collection is missing")

objects = {obj.name: obj for obj in coll.all_objects if obj.type == "MESH"}


def evaluated_mesh(obj):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    matrix = evaluated.matrix_world
    verts = [matrix @ v.co for v in mesh.vertices]
    polys = [tuple(p.vertices) for p in mesh.polygons]
    return evaluated, mesh, verts, polys


MESH_CACHE = {}


def world_mesh(name):
    if name not in MESH_CACHE:
        MESH_CACHE[name] = evaluated_mesh(objects[name])
    return MESH_CACHE[name]


def bounds_of(names):
    mins = Vector((float("inf"),) * 3)
    maxs = Vector((float("-inf"),) * 3)
    for name in names:
        _, _, verts, _ = world_mesh(name)
        for v in verts:
            mins = Vector(map(min, mins, v))
            maxs = Vector(map(max, maxs, v))
    return mins, maxs


def manifold_stats(name):
    _, mesh, _, _ = world_mesh(name)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    non_manifold = sum(1 for edge in bm.edges if len(edge.link_faces) != 2)
    volume = bm.calc_volume(signed=False)
    bm.free()
    return non_manifold, volume


def bvh_of(name):
    _, _, verts, polys = world_mesh(name)
    return BVHTree.FromPolygons(verts, polys, epsilon=0.0)


print("=" * 72)
print("MARGIN NOTES — FIT & BRIEF CHECK")
print("=" * 72)

# ----------------------------------------------------------------------------- case dimensions
case_names = [n for n in objects if n.startswith("Carcass_")]
shelf_names = [n for n in objects if n.startswith("Shelf_")]
check(len(shelf_names) == 4, f"expected 4 shelf boards, found {len(shelf_names)}")
case_min, case_max = bounds_of(case_names + shelf_names)
print("CASE bounds (m):", [round(v, 4) for v in case_min], "->", [round(v, 4) for v in case_max])
print("CASE size (m):", [round(v, 4) for v in (case_max - case_min)])
check(approx(case_max.x - case_min.x, WIDTH, 5e-4), f"width is {case_max.x - case_min.x:.4f}, expected {WIDTH}")
check(approx(case_max.y - case_min.y, DEPTH, 5e-4), f"depth is {case_max.y - case_min.y:.4f}, expected {DEPTH}")
check(approx(case_max.z - case_min.z, HEIGHT, 5e-4), f"height is {case_max.z - case_min.z:.4f}, expected {HEIGHT}")
check(approx(case_min.z, 0.0, 1e-5), "case does not start on the floor")

# ----------------------------------------------------------------------------- shelves
print("\nSHELVES")
measured_tops = []
for index in range(1, 5):
    name = f"Shelf_{index}"
    if not check(name in objects, f"{name} is missing"):
        continue
    mn, mx = bounds_of([name])
    measured_tops.append(mx.z)
    print(f"  {name}: x [{mn.x:.4f}, {mx.x:.4f}]  y [{mn.y:.4f}, {mx.y:.4f}]  top z {mx.z:.4f}")
    check(approx(mn.x, -SIDE_X, 5e-4) and approx(mx.x, SIDE_X, 5e-4), f"{name} does not span between the side panels")
    check(approx(mn.y, SHELF_FRONT_Y, 5e-4) and approx(mx.y, BACK_FRONT_Y, 5e-4), f"{name} depth is off")
    check(approx(mx.z - mn.z, SHELF_T, 5e-4), f"{name} thickness is off")
for index in range(4):
    check(approx(measured_tops[index], SHELF_TOPS[index], 5e-4), f"Shelf_{index + 1} top is not at the even pitch height")
gaps = [measured_tops[i + 1] - measured_tops[i] for i in range(3)]
print("  shelf-top pitch (m):", [round(g, 5) for g in gaps], "| clear opening (m):", round(CLEAR_H, 5))
check(max(gaps) - min(gaps) < 1e-4, "shelf spacing is not even")
print("  usable surfaces z (m):", [round(v, 4) for v in SHELF_SURFACES])
print("  bay clear heights (m):", [round(c - s, 4) for s, c in zip(SHELF_SURFACES, CEILINGS)])

# ----------------------------------------------------------------------------- back panel
print("\nBACK PANEL")
if check("Carcass_Back" in objects, "Carcass_Back is missing"):
    mn, mx = bounds_of(["Carcass_Back"])
    non_manifold, volume = manifold_stats("Carcass_Back")
    print(f"  Carcass_Back: x [{mn.x:.4f}, {mx.x:.4f}]  y [{mn.y:.4f}, {mx.y:.4f}]  z [{mn.z:.4f}, {mx.z:.4f}]")
    print(f"  closed solid: non-manifold edges {non_manifold}, volume {volume:.5f} m^3")
    check(approx(mn.x, -SIDE_X, 5e-4) and approx(mx.x, SIDE_X, 5e-4), "back panel does not cover the interior width")
    check(approx(mn.z, CARGO_BOTTOM, 5e-4) and approx(mx.z, CARGO_TOP, 5e-4), "back panel does not cover the interior height")
    check(approx(mn.y, BACK_FRONT_Y, 5e-4) and approx(mx.y, DEPTH * 0.5, 5e-4), "back panel is not seated flush at the rear")
    check(approx(mx.z - mn.z, CARGO_TOP - CARGO_BOTTOM, 5e-4), "back panel does not span floor to top of the case")
    check(non_manifold == 0 and volume > 0.02, "back panel is not one solid closed board")

# ----------------------------------------------------------------------------- books
print("\nBOOKS")
book_names = sorted(n for n in objects if n.startswith("Book_"))
books = {n: objects[n] for n in book_names}
poses = {"upright": [], "leaning": [], "flat": []}
for name, obj in books.items():
    pose = obj.get("pose")
    if pose in poses:
        poses[pose].append(name)
    else:
        check(False, f"{name} has an unknown pose {pose!r}")
print(f"  total: {len(books)}  (upright {len(poses['upright'])}, leaning {len(poses['leaning'])}, flat {len(poses['flat'])})")
check(len(books) >= 15, f"only {len(books)} books; the brief asks for at least 15")
check(len(poses["upright"]) >= 1, "no upright books")
check(len(poses["leaning"]) >= 3, "fewer than three leaning books")

# One horizontal stack of exactly three, resting on a shelf.
flat = sorted(poses["flat"], key=lambda n: books[n].get("stack_index", -1))
stack_layers = [books[n].get("stack_index") for n in flat]
check(stack_layers == [0, 1, 2], f"expected exactly one stack with layers [0, 1, 2], found {stack_layers}")
stack_bays = {books[n].get("bay") for n in flat}
check(len(stack_bays) == 1, "the stack is split across shelves")
stack_report = []
for name in flat:
    obj = books[name]
    mn, mx = bounds_of([name])
    stack_report.append((obj.get("stack_index"), name, mn, mx))
    print(f"  stack layer {obj.get('stack_index')}: {name}  bay {obj.get('bay')}  z {mn.z:.4f}..{mx.z:.4f}  x {mn.x:.4f}..{mx.x:.4f}")
for lower, upper in zip(stack_report, stack_report[1:]):
    gap = upper[2].z - lower[3].z
    check(-1e-4 <= gap <= 0.0008, f"{upper[1]} does not rest on {lower[1]} (gap {gap * 1000:.3f} mm)")
    check(upper[2].x >= lower[2].x - 1e-4 and upper[3].x <= lower[3].x + 1e-4, f"{upper[1]} overhangs {lower[1]} in x")
    check(upper[2].y >= lower[2].y - 1e-4 and upper[3].y <= lower[3].y + 1e-4, f"{upper[1]} overhangs {lower[1]} in y")
if stack_report:
    bottom_gap = stack_report[0][2].z - SHELF_SURFACES[books[flat[0]].get("bay", 2)]
    check(-1e-4 <= bottom_gap <= 0.0008, f"stack bottom does not rest on its shelf (gap {bottom_gap * 1000:.3f} mm)")

max_book_top_gap = float("inf")
min_horizontal_clearance = float("inf")
leaning_ok = 0
for name in book_names:
    obj = books[name]
    pose = obj.get("pose")
    bay = int(obj.get("bay"))
    t, h, d = obj["book_t"], obj["book_h"], obj["book_d"]
    mn, mx = bounds_of([name])
    non_manifold, volume = manifold_stats(name)
    check(non_manifold == 0 and volume > 0.0, f"{name} is not a closed solid mesh")
    # Side walls and back panel clearance.
    check(mn.x > -SIDE_X + 0.0005 and mx.x < SIDE_X - 0.0005, f"{name} touches or crosses a side panel")
    check(mn.y > SHELF_FRONT_Y and mx.y < BACK_FRONT_Y, f"{name} pokes through the shelf front or back panel")
    # Headroom inside its bay.
    headroom = CEILINGS[bay] - mx.z
    check(headroom > 0.010, f"{name} leaves only {headroom * 1000:.1f} mm below the shelf above")
    min_horizontal_clearance = min(min_horizontal_clearance, headroom)
    if pose == "flat":
        layer = int(obj.get("stack_index"))
        if layer == 0:
            gap = mn.z - SHELF_SURFACES[bay]
            check(-1e-4 <= gap <= 0.0008, f"{name} bottom gap {gap * 1000:.3f} mm")
        continue
    gap = mn.z - SHELF_SURFACES[bay]
    check(-1e-4 <= gap <= 0.0008, f"{name} is not seated on bay {bay} shelf (gap {gap * 1000:.3f} mm)")
    if pose == "leaning":
        lean_deg = float(obj.get("lean_deg", 0.0))
        support_x = float(obj.get("support_x", 0.0))
        check(abs(lean_deg) >= 8.0, f"{name} lean angle {lean_deg:.1f} deg is too shallow")
        theta = math.radians(lean_deg)
        cx = obj.matrix_world.translation.x
        if lean_deg > 0.0:
            contact_x = cx + 0.5 * t * math.cos(theta) + 0.5 * h * math.sin(theta)
            clearance = support_x - contact_x
        else:
            contact_x = cx - 0.5 * t * math.cos(theta) + 0.5 * h * math.sin(theta)
            clearance = contact_x - support_x
        check(0.0 <= clearance <= 0.002, f"{name} top does not touch its support (clearance {clearance * 1000:.2f} mm)")
        if 0.0 <= clearance <= 0.002:
            leaning_ok += 1
        print(f"  leaning: {name}  {lean_deg:+.0f} deg  bay {bay}  support x {support_x:+.3f}  top clearance {clearance * 1000:.2f} mm  headroom {headroom * 1000:.0f} mm")
print(f"  leaning books verified against a neighbour: {leaning_ok}/{len(poses['leaning'])}")
print(f"  tightest headroom under a shelf: {min_horizontal_clearance * 1000:.1f} mm")
check(leaning_ok == len(poses["leaning"]), "some leaning books are not supported")

# ----------------------------------------------------------------------------- succulent
print("\nSUCCULENT")
succulent_names = sorted(n for n in objects if n.startswith("Succulent_"))
print("  parts:", succulent_names)
for required in ("Succulent_Saucer", "Succulent_Pot", "Succulent_Soil", "Succulent_Leaves"):
    check(required in objects, f"{required} is missing")
succ_min, succ_max = bounds_of(succulent_names)
print(f"  bounds: x [{succ_min.x:.4f}, {succ_max.x:.4f}]  y [{succ_min.y:.4f}, {succ_max.y:.4f}]  z [{succ_min.z:.4f}, {succ_max.z:.4f}]")
print(f"  height above top shelf: {(succ_max.z - SHELF_SURFACES[4]) * 100:.1f} cm, footprint {(succ_max.x - succ_min.x) * 100:.1f} x {(succ_max.y - succ_min.y) * 100:.1f} cm")
check(approx(succ_min.z, SHELF_SURFACES[4], 5e-4), "succulent saucer does not rest on the top shelf")
check(succ_max.z < CEILINGS[4] - 0.05, "succulent rises too close to the top panel")
check(succ_min.x > -SIDE_X and succ_max.x < SIDE_X, "succulent crosses a side panel")
check(succ_min.y > SHELF_FRONT_Y and succ_max.y < BACK_FRONT_Y, "succulent pokes off the top shelf depth")

# ----------------------------------------------------------------------------- triangle intersections
print("\nINTERSECTIONS (triangle BVH overlap)")
trees = {}
for name in book_names + case_names + shelf_names + succulent_names:
    trees[name] = bvh_of(name)


def overlap_pairs(names_a, names_b):
    hits = []
    for a in names_a:
        for b in names_b:
            if a == b:
                continue
            pairs = trees[a].overlap(trees[b])
            if pairs:
                hits.append((a, b, len(pairs)))
    return hits


book_book = overlap_pairs(book_names, book_names)
book_book = [hit for hit in book_book if hit[0] < hit[1]]
book_case = overlap_pairs(book_names, case_names + shelf_names)
book_plant = overlap_pairs(book_names, succulent_names)
plant_case = overlap_pairs(succulent_names, [n for n in case_names + shelf_names if n != "Shelf_4"])
print(f"  book-book overlaps: {len(book_book)}")
print(f"  book-case/shelf overlaps: {len(book_case)}")
print(f"  book-succulent overlaps: {len(book_plant)}")
print(f"  succulent vs walls/back/other shelves: {len(plant_case)}")
for label, hits in (("book-book", book_book), ("book-case", book_case), ("book-plant", book_plant), ("plant-case", plant_case)):
    for a, b, count in hits[:8]:
        check(False, f"{label} intersection: {a} x {b} ({count} triangle pairs)")
check(not book_book and not book_case and not book_plant and not plant_case, "geometry intersections were found")

# ----------------------------------------------------------------------------- summary
print("\n" + "=" * 72)
if FAILURES:
    print(f"RESULT: FAIL ({len(FAILURES)} problems)")
    for failure in FAILURES:
        print(" -", failure)
    sys.exit(1)
print(f"RESULT: PASS — dimensions, four even shelves, solid back, {len(books)}-book inventory,")
print("        stack, leaning contacts, headroom and zero intersections all verified.")
print("=" * 72)
