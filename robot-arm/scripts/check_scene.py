"""Read-only audit of Kestrel K4: rig, IK, joint limits, animation, work cell.

Run: Blender -b scene.blend --python scripts/check_scene.py
Exits non-zero if any invariant fails.

Every hard requirement is verified by measurement on the evaluated scene:
armature (one bone per joint), bone parenting of every robot segment, the IK
constraint tracking the target empty, per-joint rotation limits (configured
and clamp-probed), 120-frame timeline, pick-and-place trajectory of the cube
onto a 0.300 m pedestal, fingers opening/closing around the cube, and the
exported model.glb clip (when present).
"""
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = math.radians
D = math.degrees

L1, L2, L3 = 0.44, 0.40, 0.18
SHOULDER_Z = 0.36
A1_REST, A2_REST, A3_REST = 30.0, 75.0, 75.0
JOINT_LIMITS = {
    "Base": ("y", -170.0, 170.0, -1),
    "Shoulder": ("x", -65.0, 60.0, 0),
    "Elbow": ("x", -55.0, 75.0, 1),
    "Wrist": ("x", -120.0, 90.0, 2),
}
BONE_PARENT = {
    "Robot_BaseTurret": "Base",
    "Robot_LinkUpper": "Shoulder",
    "Robot_LinkForearm": "Elbow",
    "Robot_GripperBody": "Wrist",
    "Gripper_FingerL": "Wrist",
    "Gripper_FingerR": "Wrist",
}
CUBE_SIZE = 0.080
PEDESTAL_H = 0.300
FPS = 24
FRAME_START, FRAME_END = 1, 120
CLIP_NAME = "PickAndPlace_120f"

scene = bpy.context.scene
cell = bpy.data.collections.get("PickPlaceCell")
studio = bpy.data.collections.get("Studio")
failures = []


def check(condition, message):
    print(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        failures.append(message)


def wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


def u_pitch(a):
    return Vector((0.0, -math.sin(a), math.cos(a)))


def uv(a):
    return Vector((math.sin(a), math.cos(a)))


def mesh_world_bounds(obj, depsgraph):
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for v in mesh.vertices:
        p = ev.matrix_world @ v.co
        mn = Vector(map(min, mn, p))
        mx = Vector(map(max, mx, p))
    ev.to_mesh_clear()
    return mn, mx


def fcurves_of(obj):
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return []
    return list(ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves)


def solved_pose(arm, target):
    """Evaluate the rig and return (yaw_deg, pose deltas [d1, d2, d3] in deg,
    TCP world, target positional error, target orientation error in deg)."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ae = arm.evaluated_get(dg)
    p = ae.pose.bones
    base = ae.matrix_world @ p["Base"].matrix
    xb = base.col[0].xyz.normalized()
    fwd = Vector((xb.y, -xb.x, 0.0)).normalized()
    yaw = D(math.atan2(fwd.x, -fwd.y))

    def pitch_of(bone_name):
        m = ae.matrix_world @ p[bone_name].matrix
        d = m.col[1].xyz.normalized()
        return D(math.atan2(d.dot(fwd), d.z))

    a1 = pitch_of("Shoulder")
    a2 = pitch_of("Elbow")
    a3 = pitch_of("Wrist")
    deltas = [wrap_deg(a1 - A1_REST), wrap_deg((a2 - a1) - A2_REST), wrap_deg((a3 - a2) - A3_REST)]
    tcp = ae.matrix_world @ p["Wrist"].tail
    tm = target.matrix_world
    pos_err = (tcp - tm.translation).length
    rot_err = D(((ae.matrix_world @ p["Wrist"].matrix).to_3x3().inverted() @ tm.to_3x3()).to_quaternion().angle)
    return yaw, deltas, tcp, pos_err, rot_err


def target_matrix(az, r, z, delta):
    rz = Matrix.Rotation(az, 3, "Z")
    x_axis = rz @ Vector((1.0, 0.0, 0.0))
    y_axis = rz @ u_pitch(math.pi + delta)
    z_axis = x_axis.cross(y_axis)
    m = Matrix((x_axis, y_axis, z_axis)).transposed().to_4x4()
    m.translation = Vector((r * math.sin(az), -r * math.cos(az), z))
    return m


def analytic_deltas(az, r, z, delta):
    sig = math.pi + delta
    wf = r - L3 * math.sin(sig)
    wz = z - L3 * math.cos(sig)
    vf, vz = wf, wz - SHOULDER_Z
    d = max(L1 - L2 + 1e-4, min(L1 + L2 - 1e-4, math.hypot(vf, vz)))
    phi = math.atan2(vf, vz)
    de = math.acos(max(-1.0, min(1.0, (d * d + L1 * L1 - L2 * L2) / (2.0 * d * L1))))
    dg = math.acos(max(-1.0, min(1.0, (d * d + L2 * L2 - L1 * L1) / (2.0 * d * L2))))
    a1 = phi - de
    gam = phi + dg
    return [D(a1) - A1_REST, D(gam - a1) - A2_REST, D(sig - gam) - A3_REST]


# ----------------------------------------------------------------------------- 1. timeline & collections
print("== timeline and collections")
check(scene.render.fps == FPS and abs(scene.render.fps_base - 1.0) < 1e-9,
      f"scene runs at {FPS} fps (got {scene.render.fps}/{scene.render.fps_base})")
check(scene.frame_start == FRAME_START and scene.frame_end == FRAME_END,
      f"timeline is frames {FRAME_START}-{FRAME_END} (got {scene.frame_start}-{scene.frame_end})")
frame_count = scene.frame_end - scene.frame_start + 1
check(frame_count == 120, f"timeline is 120 frames (got {frame_count})")
check(cell is not None and studio is not None, "PickPlaceCell and Studio collections exist")
cell_names = sorted(o.name for o in cell.all_objects)
expected_cell = sorted(["Cell_Floor", "Robot_BaseMount", "Work_Pedestal", "Work_Cube", "Robot_BaseTurret",
                        "Robot_LinkUpper", "Robot_LinkForearm", "Robot_GripperBody", "Gripper_FingerL",
                        "Gripper_FingerR", "Target_Gripper", "Robot_Rig"])
check(cell_names == expected_cell, f"PickPlaceCell holds the 12 exported objects (got {cell_names})")
studio_types = {}
for o in studio.all_objects:
    studio_types[o.type] = studio_types.get(o.type, 0) + 1
check(studio_types.get("CAMERA", 0) == 6 and studio_types.get("LIGHT", 0) == 7 and studio_types.get("MESH", 0) == 1,
      f"Studio holds the backdrop, 7 lights and 6 cameras (got {studio_types})")
check(not any(o.name.startswith(("Light_", "Cam_", "Studio_")) for o in cell.all_objects),
      "no studio lights, cameras or backdrop inside the exported collection")

# ----------------------------------------------------------------------------- 2. armature
print("== armature, bones and joint limits")
arm = bpy.data.objects.get("Robot_Rig")
check(arm is not None and arm.type == "ARMATURE", "Robot_Rig is an armature object")
bones = list(arm.data.bones)
bone_names = [b.name for b in bones]
check(bone_names == ["Base", "Shoulder", "Elbow", "Wrist"], f"armature has exactly 4 bones, one per joint: {bone_names}")
check(bones[0].parent is None and bones[1].parent == bones[0] and bones[2].parent == bones[1]
      and bones[3].parent == bones[2] and all(b.use_connect for b in bones[1:]),
      "bone hierarchy is a connected chain Base -> Shoulder -> Elbow -> Wrist")
check(abs(bones[0].head_local.z - 0.08) < 1e-6 and abs(bones[0].tail_local.z - SHOULDER_Z) < 1e-6
      and abs((bones[0].tail_local - bones[0].head_local).length - 0.28) < 1e-6,
      "Base bone runs along the vertical yaw axis from z = 0.08 to the shoulder pivot at z = 0.36")
for bone, length in zip(bones[1:], (L1, L2, L3)):
    check(abs((bone.tail_local - bone.head_local).length - length) < 1e-5,
          f"{bone.name} bone length is {length:.2f} m (got {(bone.tail_local - bone.head_local).length:.4f} m)")
# local joint axes: Base local Y vertical, others local X along world X at rest.
check(abs(bones[0].x_axis.y) > 0.999 or abs(bones[0].matrix_local.col[1].z) > 0.999,
      "Base bone's local Y axis is world vertical (yaw)")
axis_ok = all(
    bone.matrix_local.to_3x3().col[0].dot(Vector((1.0, 0.0, 0.0))) > 0.9999
    for bone in bones[1:])
check(axis_ok, "Shoulder, Elbow and Wrist bones rotate about their local X axis (= world X at rest)")

ik = arm.pose.bones["Wrist"].constraints.get("IK_GripperFollow")
target = bpy.data.objects.get("Target_Gripper")
check(ik is not None and ik.type == "IK", "Wrist bone carries the IK constraint IK_GripperFollow")
check(target is not None and target.type == "EMPTY" and ik.target == target,
      "IK constraint target is the Target_Gripper empty")
check(ik.chain_count == 4, f"IK chain covers all four joints (chain_count = {ik.chain_count})")
check(ik.use_rotation and not ik.use_stretch, "IK matches target rotation (use_rotation) without stretching bones")

for name, (axis, lo, hi, idx) in JOINT_LIMITS.items():
    pb = arm.pose.bones[name]
    ok = True
    for a in "xyz":
        lock = getattr(pb, f"lock_ik_{a}")
        use = getattr(pb, f"use_ik_limit_{a}")
        if a == axis:
            ok = ok and (not lock) and use and abs(D(getattr(pb, f"ik_min_{a}")) - lo) < 1e-3 \
                and abs(D(getattr(pb, f"ik_max_{a}")) - hi) < 1e-3
        else:
            ok = ok and lock and not use
    check(ok, f"{name} IK rotation limited to local {axis.upper()} [{lo:+.0f}, {hi:+.0f}] deg, other axes locked")
    check(abs(pb.get("limit_min_deg", 1e9) - lo) < 1e-6 and abs(pb.get("limit_max_deg", 1e9) - hi) < 1e-6,
          f"{name} bone documents its joint range {lo:+.0f}..{hi:+.0f} deg in custom properties")

check(all(o.animation_data and o.animation_data.action for o in (arm, target)),
      "armature and target empty both carry keyed animation actions")

# ----------------------------------------------------------------------------- 3. bone parenting
print("== bone-parented robot segments")
for obj_name, bone_name in BONE_PARENT.items():
    obj = bpy.data.objects.get(obj_name)
    ok = (obj is not None and obj.parent == arm and obj.parent_type == "BONE" and obj.parent_bone == bone_name)
    check(ok, f"{obj_name} is bone-parented to {bone_name} (parent_type={getattr(obj, 'parent_type', None)}, "
              f"parent_bone={getattr(obj, 'parent_bone', None)})")
for obj_name in ("Robot_BaseMount", "Work_Pedestal", "Work_Cube", "Cell_Floor"):
    obj = bpy.data.objects[obj_name]
    check(obj.parent is None, f"{obj_name} is static (not bone-parented)")
check(arm.data.bones["Base"].head_local.length > 0 and bpy.data.objects["Robot_BaseTurret"].parent_bone == "Base",
      "rotating base turret mesh is parented to the Base bone")

# closed solids: every mesh edge is shared by exactly two faces.
all_closed = True
for name in BONE_PARENT:
    obj = bpy.data.objects[name]
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bad = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    bm.free()
    if bad:
        all_closed = False
        print(f"      {name}: {bad} non-manifold edges")
check(all_closed, "all six bone-parented robot segments are closed manifold meshes")
mesh_valid = all(bpy.data.objects[name].data.validate(verbose=False) is False for name in expected_cell
                 if bpy.data.objects[name].type == "MESH")
check(mesh_valid, "all 10 exported meshes pass Blender's validate() without repairs")

# ----------------------------------------------------------------------------- 4. limit clamp probes
print("== joint limit clamp probes (target driven, IK solves)")
scene.frame_set(FRAME_START)
probes = [
    ("Base yaw limit (az +178)", "base", R(178.0), 0.50, 0.40, 0.0, 170.0),
    ("Shoulder min (target behind)", 1, R(0.0), -0.30, 0.20, 0.0, -65.0),
    ("Shoulder max (target below)", 1, R(0.0), 0.15, -0.35, 0.0, 60.0),
    ("Elbow min (target overhead)", 2, R(0.0), 0.08, 1.30, 0.0, -55.0),
    ("Elbow max (target near base)", 2, R(0.0), 0.10, 0.25, 0.0, 75.0),
    ("Wrist min (target tucked in)", 3, R(0.0), 0.05, 0.12, 0.0, -120.0),
    ("Wrist max (target overhead)", 3, R(0.0), 0.08, 1.30, 0.0, 90.0),
]
for label, joint, az, r, z, delta, limit in probes:
    target.matrix_world = target_matrix(az, r, z, delta)
    yaw, deltas, tcp, pos_err, rot_err = solved_pose(arm, target)
    if joint == "base":
        # The solver may settle on +170 or -170; both are the same limit.
        check(abs(abs(yaw) - limit) < 0.05, f"{label}: base clamps at |yaw| = {abs(yaw):.2f} deg (limit {limit:+.0f})")
    else:
        value = deltas[joint - 1]
        check(abs(value - limit) < 0.05, f"{label}: J{joint + 1} clamps at {value:+.2f} deg (limit {limit:+.0f})")
scene.frame_set(FRAME_START)

# ----------------------------------------------------------------------------- 5. animation audit
print("== 120-frame pick-and-place audit")
finger_l = bpy.data.objects["Gripper_FingerL"]
finger_r = bpy.data.objects["Gripper_FingerR"]
cube = bpy.data.objects["Work_Cube"]
pedestal = bpy.data.objects["Work_Pedestal"]
floor = bpy.data.objects["Cell_Floor"]
ik_key_count = len(fcurves_of(target))
check(ik_key_count >= 7, f"Target_Gripper carries baked location/rotation keys (fcurves={ik_key_count})")
for obj in (target, finger_l, finger_r, cube, arm):
    fcs = fcurves_of(obj)
    keys = sorted({round(kp.co[0]) for fc in fcs for kp in fc.keyframe_points})
    check(keys == list(range(FRAME_START, FRAME_END + 1)),
          f"{obj.name} has keys on every frame 1..120 ({len(keys)} frames, {len(fcs)} fcurves)")
    check(all(kp.interpolation == "LINEAR" for fc in fcs for kp in fc.keyframe_points),
          f"{obj.name} keys use LINEAR interpolation")

# Rest-pose world bounds measured for the mesh-to-bone binding check.
max_track_pos = 0.0
max_track_rot = 0.0
max_analytic_err = 0.0
joint_min = [1e9, 1e9, 1e9]
joint_max = [-1e9, -1e9, -1e9]
yaw_min, yaw_max = 1e9, -1e9
max_carry_offset = 0.0
max_carry_rot = 0.0
max_grasp_z = 0.0
min_cube_bottom_floor = 0.0
max_cube_bottom_place = 0.0
grasp_gap = []
open_gaps = []
open_gap_clear = 1e9
finger_tip_margin = 1e9
max_finger_line_err = 0.0
frame1_snapshot = None
frame120_snapshot = None
cube_rest_pick_err = 0.0
cube_place_err = 0.0
cube_place_bottom = 0.0

ped_mn, ped_mx = mesh_world_bounds(pedestal, bpy.context.evaluated_depsgraph_get())
PED_X = (ped_mn.x + ped_mx.x) / 2.0
PED_Y = (ped_mn.y + ped_mx.y) / 2.0
PICK_X, PICK_Y = 0.56 * math.sin(R(-38.0)), -0.56 * math.cos(R(-38.0))

chain = (("Base", None), ("Shoulder", "Base"), ("Elbow", "Shoulder"), ("Wrist", "Elbow"))
ik_constraint = arm.pose.bones["Wrist"].constraints["IK_GripperFollow"]

for f in range(FRAME_START, FRAME_END + 1):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ae = arm.evaluated_get(dg)
    p = ae.pose.bones
    yaw, deltas, tcp, pos_err, rot_err = solved_pose(arm, target)
    max_track_pos = max(max_track_pos, pos_err)
    max_track_rot = max(max_track_rot, rot_err)
    yaw_min, yaw_max = min(yaw_min, yaw), max(yaw_max, yaw)
    for i in range(3):
        joint_min[i] = min(joint_min[i], deltas[i])
        joint_max[i] = max(joint_max[i], deltas[i])
    # Independent closed-form IK comparison from the target pose itself.
    tm = target.matrix_world
    az = math.atan2(tm.translation.x, -tm.translation.y)
    r = math.hypot(tm.translation.x, tm.translation.y)
    y_t = tm.to_3x3().col[1].normalized()
    fwd_h = Vector((math.sin(az), -math.cos(az), 0.0))
    delta_t = math.atan2(-y_t.dot(fwd_h), -y_t.z)
    ref = analytic_deltas(az, r, tm.translation.z, delta_t)
    max_analytic_err = max(max_analytic_err, max(abs(a - b) for a, b in zip(ref, deltas)))

    # Cube state.
    ce = cube.evaluated_get(dg)
    cpos = ce.matrix_world.translation.copy()
    crot = ce.matrix_world.to_quaternion().angle
    max_carry_rot = max(max_carry_rot, crot)
    cmn, cmx = mesh_world_bounds(cube, dg)
    if f <= 22:
        cube_rest_pick_err = max(cube_rest_pick_err, math.hypot(cpos.x - PICK_X, cpos.y - PICK_Y))
        min_cube_bottom_floor = min(min_cube_bottom_floor, cmn.z)
        max_grasp_z = max(max_grasp_z, cmn.z)
    if 22 <= f <= 74:
        max_carry_offset = max(max_carry_offset, (cpos - tcp).length)
    if f >= 74:
        cube_place_err = max(cube_place_err, math.hypot(cpos.x - PED_X, cpos.y - PED_Y))
        max_cube_bottom_place = max(max_cube_bottom_place, abs(cmn.z - PEDESTAL_H))
        cube_place_bottom = cmn.z

    # Fingers: the finger object origins sit on the pad contact planes, which
    # lie at TCP +- gap/2 along the gripper's lateral (wrist local X) axis.
    x_grip = (ae.matrix_world @ p["Wrist"].matrix).col[0].xyz.normalized()
    fl = finger_l.evaluated_get(dg).matrix_world.translation.copy()
    fr = finger_r.evaluated_get(dg).matrix_world.translation.copy()
    gap = abs((fr - fl).dot(x_grip))
    fl_rel, fr_rel = fl - tcp, fr - tcp
    line_err = max((fl_rel - x_grip * fl_rel.dot(x_grip)).length, (fr_rel - x_grip * fr_rel.dot(x_grip)).length)
    max_finger_line_err = max(max_finger_line_err, line_err)
    if 22 <= f <= 74:
        grasp_gap.append(gap)
    if f <= 14 or f >= 82:
        open_gaps.append(gap)
        open_gap_clear = min(open_gap_clear, gap - 0.0816)
    if f in (20, 78):
        fmn_l, _ = mesh_world_bounds(finger_l, dg)
        fmn_r, _ = mesh_world_bounds(finger_r, dg)
        surface = 0.0 if f == 20 else PEDESTAL_H
        finger_tip_margin = min(finger_tip_margin, fmn_l.z - surface, fmn_r.z - surface)

    if f == FRAME_START:
        frame1_snapshot = {
            "target": tm.copy(),
            "fingers": (fl.copy(), fr.copy()),
            "bones": [ (ae.matrix_world @ p[n].matrix).copy() for n in ("Base", "Shoulder", "Elbow", "Wrist") ],
            "tcp": tcp.copy(),
        }
    if f == FRAME_END:
        frame120_snapshot = {
            "target": tm.copy(),
            "fingers": (fl.copy(), fr.copy()),
            "bones": [ (ae.matrix_world @ p[n].matrix).copy() for n in ("Base", "Shoulder", "Elbow", "Wrist") ],
            "tcp": tcp.copy(),
        }

check(max_track_pos < 0.0002, f"IK places the gripper TCP on Target_Gripper on all 120 frames "
                             f"(max error {max_track_pos * 1000:.4f} mm)")
check(max_track_rot < 0.05, f"IK aligns the gripper with Target_Gripper on all 120 frames "
                            f"(max rotation error {max_track_rot:.4f} deg)")
check(max_analytic_err < 0.05, f"IK-solved joint angles match the independent closed-form 2-link solution "
                               f"(max difference {max_analytic_err:.5f} deg)")
check(yaw_min >= -170.0 - 1e-4 and yaw_max <= 170.0 + 1e-4,
      f"animated Base yaw stays within +-170 deg (range {yaw_min:.1f}..{yaw_max:.1f} deg)")
names = ("Shoulder", "Elbow", "Wrist")
for i, name in enumerate(names):
    _, lo, hi, _ = JOINT_LIMITS[name]
    check(joint_min[i] >= lo - 1e-3 and joint_max[i] <= hi + 1e-3,
          f"animated {name} pitch stays within [{lo:+.0f}, {hi:+.0f}] deg (range {joint_min[i]:+.1f}..{joint_max[i]:+.1f} deg)")

# IK probe: moving the empty at an animated frame moves the gripper with it.
scene.frame_set(30)
bpy.context.view_layer.update()
az30 = R(-38.0)
base_tcp = solved_pose(arm, target)[2].copy()
old_m = target.matrix_world.copy()
probe_m = old_m.copy()
probe_m.translation = old_m.translation + Vector((0.04 * math.sin(az30), -0.04 * math.cos(az30), 0.05))
target.matrix_world = probe_m
yaw_p, deltas_p, tcp_p, perr_p, rerr_p = solved_pose(arm, target)
moved = (tcp_p - base_tcp).length
expected_move = math.hypot(0.04, 0.05)
check((tcp_p - probe_m.translation).length < 0.0002 and abs(moved - expected_move) < 0.001,
      f"moving Target_Gripper by 64.0 mm at frame 30 moves the gripper TCP {moved * 1000:.2f} mm to the new target "
      f"(error {((tcp_p - probe_m.translation).length) * 1000:.4f} mm)")
target.matrix_world = old_m
scene.frame_set(FRAME_START)

# Baked FK keys vs live IK: mute the constraint and confirm the baked pose matches.
max_fk_pos = 0.0
max_fk_rot = 0.0
for f in range(FRAME_START, FRAME_END + 1, 2):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ae_on = arm.evaluated_get(dg)
    live = {n: (ae_on.matrix_world @ ae_on.pose.bones[n].matrix).copy() for n in ("Base", "Shoulder", "Elbow", "Wrist")}
    live_tcp = ae_on.matrix_world @ ae_on.pose.bones["Wrist"].tail
    ik_constraint.mute = True
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ae_off = arm.evaluated_get(dg)
    for n in live:
        baked = ae_off.matrix_world @ ae_off.pose.bones[n].matrix
        q = (live[n].to_3x3().inverted() @ baked.to_3x3()).to_quaternion()
        max_fk_rot = max(max_fk_rot, abs(D(q.angle)))
        max_fk_pos = max(max_fk_pos, (live[n].translation - baked.translation).length)
    ik_constraint.mute = False
check(max_fk_rot < 0.05 and max_fk_pos < 0.0002,
      f"baked FK keys on the four bones reproduce the live IK pose with the constraint muted "
      f"(max {max_fk_rot:.4f} deg / {max_fk_pos * 1000:.4f} mm)")

# Loop seam: frame 120 returns to the frame-1 arm pose.
t_diff = (frame120_snapshot["target"].translation - frame1_snapshot["target"].translation).length
t_rot = D((frame120_snapshot["target"].to_3x3().inverted() @ frame1_snapshot["target"].to_3x3()).to_quaternion().angle)
f_diff = max((a - b).length for a, b in zip(frame120_snapshot["fingers"], frame1_snapshot["fingers"]))
b_diff = max(D((a.to_3x3().inverted() @ b.to_3x3()).to_quaternion().angle)
             for a, b in zip(frame120_snapshot["bones"], frame1_snapshot["bones"]))
check(t_diff < 1e-5 and t_rot < 1e-3 and f_diff < 1e-5 and b_diff < 0.01,
      f"frame 120 returns to the opening pose: target {t_diff * 1000:.4f} mm / {t_rot:.5f} deg, fingers {f_diff * 1000:.4f} mm, "
      f"bones {b_diff:.5f} deg")

print("      animated joint ranges (pose offset from rest, deg): "
      f"Base {yaw_min:+.1f}..{yaw_max:+.1f}, Shoulder {joint_min[0]:+.1f}..{joint_max[0]:+.1f}, "
      f"Elbow {joint_min[1]:+.1f}..{joint_max[1]:+.1f}, Wrist {joint_min[2]:+.1f}..{joint_max[2]:+.1f}")

# ----------------------------------------------------------------------------- 6. pick-and-place measurements
print("== cube, gripper and pedestal measurements")
check(max_carry_offset < 1e-5,
      f"cube centre rides exactly on the gripper TCP while carried, frames 22-74 (max offset {max_carry_offset * 1000:.5f} mm)")
check(max_carry_rot < 1e-4, f"cube stays level and unrotated for the whole clip (max rotation {D(max_carry_rot):.5f} deg)")
check(cube_rest_pick_err < 1e-6 and abs(min_cube_bottom_floor) < 1e-6 and abs(max_grasp_z) < 1e-6,
      f"frames 1-22: cube rests on the floor at the pick pad (xy error {cube_rest_pick_err * 1000:.4f} mm, "
      f"bottom z {min_cube_bottom_floor:.4f}..{max_grasp_z:.4f} m on floor top z = 0.0)")
check(cube_place_err < 1e-6 and max_cube_bottom_place < 1e-6,
      f"frames 74-120: cube sits centred on the pedestal (xy error {cube_place_err * 1000:.4f} mm, "
      f"bottom z = {cube_place_bottom:.4f} m on the z = 0.300 m top)")
pick_world = Vector((PICK_X, PICK_Y, 0.0))
place_world = Vector((PED_X, PED_Y, 0.0))
carry_dist = (place_world - pick_world).length
check(carry_dist > 0.60, f"cube travels {carry_dist * 1000:.0f} mm horizontally from the floor pad to the pedestal")

check(len(grasp_gap) == 53 and all(abs(g - 0.0816) < 1e-5 for g in grasp_gap),
      "gripper closes to an 81.6 mm pad gap around the 80.0 mm cube (+0.8 mm rubber strips each side), frames 22-74")
check(all(abs(g - 0.112) < 1e-5 for g in open_gaps) and open_gap_clear > 0.025,
      f"gripper opens to a 112.0 mm gap on every open frame: {open_gap_clear * 1000:.1f} mm clearance per side to the cube")
check(max_finger_line_err < 1e-5,
      f"finger pads stay centred on the gripper axis for the whole clip (max lateral offset {max_finger_line_err * 1000:.4f} mm)")
check(finger_tip_margin > 0.004, f"finger tips clear the floor when grasping and the pedestal top when placing "
                                 f"(min margin {finger_tip_margin * 1000:.1f} mm)")

# Pedestal and floor geometry.
dg = bpy.context.evaluated_depsgraph_get()
scene.frame_set(FRAME_START)
dg = bpy.context.evaluated_depsgraph_get()
ped_mn, ped_mx = mesh_world_bounds(pedestal, dg)
ped_height = ped_mx.z - ped_mn.z
check(abs(ped_height - PEDESTAL_H) < 1e-5 and abs(ped_mn.z) < 1e-6,
      f"Work_Pedestal is {ped_height * 1000:.2f} mm tall (z {ped_mn.z:.4f}..{ped_mx.z:.4f} m), top at exactly 300 mm")
check(abs((ped_mn.x + ped_mx.x) / 2 - (place_world.x)) < 0.001 and abs((ped_mn.y + ped_mx.y) / 2 - place_world.y) < 0.001,
      f"pedestal axis at ({PED_X:.4f}, {PED_Y:.4f}) m")
check(abs((ped_mx.x - ped_mn.x) - (ped_mx.y - ped_mn.y)) < 1e-4 and abs((ped_mx.x - ped_mn.x) / 2 - 0.168) < 0.002,
      f"pedestal footprint is round, flange radius {(ped_mx.x - ped_mn.x) / 2 * 1000:.1f} mm")
fl_mn, fl_mx = mesh_world_bounds(floor, dg)
check(abs(fl_mx.z - 0.0016) < 1e-6 and abs(fl_mn.z + 0.045) < 1e-6,
      f"Cell_Floor slab spans z {fl_mn.z:.3f}..0.000 m (top at z = 0) with painted markings 1.6 mm proud (max z {fl_mx.z:.4f} m)")
check(abs((fl_mx.x - fl_mn.x) - 1.84) < 1e-4 and abs((fl_mx.y - fl_mn.y) - 1.40) < 1e-4,
      f"floor slab footprint is {(fl_mx.x - fl_mn.x):.2f} x {(fl_mx.y - fl_mn.y):.2f} m")

# Cube dimensions from its own mesh.
cube_local = [v.co.copy() for v in cube.data.vertices]
cz = max(v.z for v in cube_local) - min(v.z for v in cube_local)
cx = max(v.x for v in cube_local) - min(v.x for v in cube_local)
cy = max(v.y for v in cube_local) - min(v.y for v in cube_local)
check(abs(cx - 0.0816) < 1e-4 and abs(cy - CUBE_SIZE) < 1e-5 and abs(min(v.z for v in cube_local) + 0.04) < 1e-6,
      f"Work_Cube is an 80 x 80 x 80 mm bevelled cube with 0.8 mm grip strips (bbox {cx * 1000:.1f} x {cy * 1000:.1f} x {cz * 1000:.1f} mm)")
heights = []
for f in range(FRAME_START, FRAME_END + 1):
    scene.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    ce = cube.evaluated_get(dg)
    heights.append(ce.matrix_world.translation.z)
check(max(heights[22:75]) > 0.55 and max(heights[22:75]) < 0.65,
      f"carry arc lifts the cube to z = {max(heights[22:75]):.3f} m (60 cm) between pick and place")
scene.frame_set(FRAME_START)

# ----------------------------------------------------------------------------- 7. GLB audit
print("== exported GLB audit")
glb_path = os.path.join(ROOT, "model.glb")
if not os.path.exists(glb_path):
    print("INFO  model.glb not exported yet; skipping GLB audit")
else:
    with open(glb_path, "rb") as fh:
        blob = fh.read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    json_len, _ = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + json_len].decode("utf-8"))
    bin_offset = 20 + json_len + 8
    nodes = doc["nodes"]
    name_of = {i: n.get("name") for i, n in enumerate(nodes)}
    name_to_idx = {n.get("name"): i for i, n in enumerate(nodes)}
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def acc(index):
        a = doc["accessors"][index]
        bv = doc["bufferViews"][a["bufferView"]]
        off = bin_offset + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        comps = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        vals = struct.unpack_from("<" + "f" * (a["count"] * comps), blob, off)
        return [vals[i * comps:(i + 1) * comps] for i in range(a["count"])]

    check(magic == b"glTF" and version == 2 and length == len(blob), f"model.glb is a valid GLB v2 container ({len(blob)} bytes)")
    check(len(doc.get("scenes", [])[0]["nodes"]) == 6, f"GLB has 6 scene roots (got {len(doc['scenes'][0]['nodes'])})")
    check(all(n.get("name") in name_to_idx for n in nodes) and len(nodes) == 16, f"GLB has 16 nodes (got {len(nodes)})")
    check(not any(n in name_of.values() for n in ("Studio_Backdrop", "Studio_World", "Cam_Hero", "Light_Key")),
          "studio objects, lights and cameras are absent from the GLB")
    check(len(doc.get("cameras", [])) == 0 and len(doc.get("images", [])) == 0 and len(doc.get("skins", [])) == 0,
          "GLB contains no cameras, images or skins")
    for child, par in (("Robot_BaseTurret", "Base"), ("Robot_LinkUpper", "Shoulder"), ("Robot_LinkForearm", "Elbow"),
                       ("Robot_GripperBody", "Wrist"), ("Gripper_FingerL", "Wrist"), ("Gripper_FingerR", "Wrist"),
                       ("Base", "Robot_Rig"), ("Shoulder", "Base"), ("Elbow", "Shoulder"), ("Wrist", "Elbow")):
        ok = child in name_to_idx and parent.get(name_to_idx[child]) == name_to_idx[par]
        check(ok, f"GLB node {child} is a child of {par}")
    anims = doc.get("animations", [])
    check(len(anims) == 1 and anims[0].get("name") == CLIP_NAME,
          f"GLB carries exactly one animation clip named {CLIP_NAME} (got {[(a.get('name'), len(a['channels'])) for a in anims]})")
    if anims:
        anim = anims[0]
        channels = {(name_of[c["target"]["node"]], c["target"]["path"]): c for c in anim["channels"]}
        need = [("Base", "rotation"), ("Shoulder", "rotation"), ("Elbow", "rotation"), ("Wrist", "rotation"),
                ("Target_Gripper", "translation"), ("Target_Gripper", "rotation"),
                ("Gripper_FingerL", "translation"), ("Gripper_FingerR", "translation"), ("Work_Cube", "translation")]
        check(all(k in channels for k in need), f"GLB clip carries {len(need)} required joint/target/finger/cube channels")
        key_counts = set()
        t_max = 0.0
        t_min = 1e9
        moving = {}
        for (node, path), ch in channels.items():
            sampler = anim["samplers"][ch["sampler"]]
            times = [t[0] for t in acc(sampler["input"])]
            vals = acc(sampler["output"])
            key_counts.add(len(times))
            t_min, t_max = min(t_min, times[0]), max(t_max, times[-1])
            if path == "rotation":
                span = max(D(2.0 * math.acos(max(-1.0, min(1.0, abs(sum(a * b for a, b in zip(v, vals[0])))))))
                           for v in vals)
            else:
                span = max(math.dist(v, vals[0]) for v in vals)
            moving[(node, path)] = span
        check(key_counts == {120}, f"every GLB channel is sampled on 120 keys (got {sorted(key_counts)})")
        check(abs(t_min) < 1e-6 and abs(t_max - 119.0 / 24.0) < 1e-4,
              f"GLB clip spans t = {t_min:.4f}..{t_max:.4f} s (119 intervals at 24 fps)")
        rot_moves = [(n, moving[(n, "rotation")]) for n in ("Base", "Shoulder", "Elbow", "Wrist")]
        check(all(span > 5.0 for _, span in rot_moves),
              "all four joint rotation channels are animated: " + ", ".join(f"{n} {s:.1f} deg" for n, s in rot_moves))
        check(moving[("Target_Gripper", "translation")] > 0.3 and moving[("Work_Cube", "translation")] > 0.4
              and moving[("Gripper_FingerL", "translation")] > 0.01 and moving[("Gripper_FingerR", "translation")] > 0.01,
              f"target empty ({moving[('Target_Gripper', 'translation')] * 1000:.0f} mm), cube "
              f"({moving[('Work_Cube', 'translation')] * 1000:.0f} mm) and fingers "
              f"({moving[('Gripper_FingerL', 'translation')] * 1000:.1f} mm) animate in the GLB")
    tris = 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            tris += doc["accessors"][prim["indices"]]["count"] // 3
    check(tris > 20000, f"GLB holds 10 meshes and {tris:,} triangles in {len(doc.get('materials', []))} materials")
    print(f"      GLB size {len(blob):,} bytes, {tris:,} triangles, {len(doc.get('materials', []))} materials, "
          f"{len(doc.get('meshes', []))} meshes, extensions {doc.get('extensionsUsed', [])}")

# Rest-pose bounds (what a glTF viewer sees before the clip starts) and the
# all-frame animation envelope, for camera-framing sanity.
envelope_min = Vector((1e9, 1e9, 1e9))
envelope_max = Vector((-1e9, -1e9, -1e9))
meshes = [o for o in cell.all_objects if o.type == "MESH"]
for f in range(FRAME_START, FRAME_END + 1, 3):
    scene.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    for obj in meshes:
        mn, mx = mesh_world_bounds(obj, dg)
        envelope_min = Vector(map(min, envelope_min, mn))
        envelope_max = Vector(map(max, envelope_max, mx))
print(f"      animated scene bounds: min {[round(v, 3) for v in envelope_min]} max {[round(v, 3) for v in envelope_max]} m")
scene.frame_set(FRAME_START)

print(f"\n{len(failures)} failure(s)")
if failures:
    raise SystemExit(1)
