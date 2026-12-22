# Kestrel K4

A four-axis industrial pick-and-place robot arm built procedurally in Blender 5.3, rigged with a four-bone armature and a single IK constraint, and animated over 120 frames. The robot is finished in glossy safety-orange enamel with graphite cast hubs, anodised flank armour and brushed-steel fasteners. It sits in a dark epoxy floor cell with painted safety markings: a rotating base turret bolted to a hazard-striped plinth, a shouldered upper link, a fork-jointed forearm and a two-finger parallel gripper with teal status LEDs. The cell also holds a teal 80 mm payload cube on a ringed pick pad and a 300 mm steel pedestal with a hazard band and teal locator ring. Over the clip, the gripper descends on the cube, closes its rubber pads, lifts it to 60 cm, slews the base 70 degrees across the cell, sets the cube on the pedestal, opens, retreats and returns home. Every surface, shader, key, light and camera is generated from code.

![Kestrel K4](renders/hero.png)

## Files

| Path | What it is |
| --- | --- |
| `model.glb` | Canonical web export (glTF 2.0 binary, Y-up, metres): 1.2 MB (1,224,492 bytes), 10 meshes, 16 nodes, 39,664 triangles, 14 materials, no images, no lights or cameras, one animation clip `PickAndPlace_120f` (17 channels × 120 keys, 4.958 s) |
| `scene.blend` | Editable Blender source: `PickPlaceCell` (exported work cell, `Robot_Rig` armature, `Target_Gripper` empty) and `Studio` (cyclorama sweep, 7 lights, 6 cameras) |
| `renders/hero.png` | Final 1600 × 1000 Cycles hero still, frame 36 (cube lifted off the floor pad) |
| `renders/pick.png` | Close-up of the closed gripper on the cube in the floor pad, frame 20 |
| `renders/detail.png` | Close-up of the opened gripper around the cube on the 30 cm pedestal, frame 78 |
| `renders/arm.png` | Three-quarter robot close-up mid-carry, frame 46 |
| `renders/front.png` · `renders/top.png` | Front elevation (frame 46) and orthographic plan of the cell (frame 38) |
| `model.json` · `thumbnail.webp` | Gallery metadata (`order` 14, `wide`, accent `#F26A1B`) and 1600 × 1000 card image from the hero render |
| `scripts/build_robot_arm.py` | Procedural scene builder (geometry, materials, rig, IK, 120-frame animation, studio, cameras) |
| `scripts/check_scene.py` | Read-only audit of the rig, limits, animation, work cell and exported GLB (108 checks) |
| `scripts/render_views.py` | Headless Cycles renderer for the six named studio cameras |
| `scripts/export_glb.py` | Headless GLB exporter and GLB structure printout for `PickPlaceCell` |

## The rig

`Robot_Rig` holds exactly four bones — one per joint — in a connected chain. `Base` runs up the vertical yaw axis from z = 0.08 m to the shoulder pivot at z = 0.36 m; `Shoulder` (0.44 m), `Elbow` (0.40 m) and `Wrist` (0.18 m) follow the arm. In the rest pose the shoulder is pitched 30° forward, the elbow bent 75° and the wrist pitched 75°, so the gripper hangs vertically with its pads either side of the tool centre point (TCP). The TCP is the `Wrist` bone tail, 0.18 m below the wrist pivot and 0.4575 m above the floor.

| Bone | Joint | Rotation axis | Limit (pose offset from rest) | Animated range | Bone-parented meshes |
| --- | --- | --- | --- | --- | --- |
| `Base` | J1 base yaw | local Y (= world vertical) | ±170° | −38.0° … +32.0° | `Robot_BaseTurret` |
| `Shoulder` | J2 shoulder pitch | local X (= world X at rest) | −65° … +60° | −12.2° … +30.3° | `Robot_LinkUpper` |
| `Elbow` | J3 elbow pitch | local X | −55° … +75° | −12.9° … +21.5° | `Robot_LinkForearm` |
| `Wrist` | J4 wrist pitch | local X | −120° … +90° | −48.6° … +29.6° | `Robot_GripperBody`, `Gripper_FingerL`, `Gripper_FingerR` |

- **IK constraint (`IK_GripperFollow`)** on the `Wrist` bone: type IK, target the `Target_Gripper` empty, `chain_count = 4` (all four joints), `use_rotation = True`, `use_stretch = False`, 500 iterations. The empty's local +Y axis is the gripper's approach axis, so the empty's position and orientation fully define the pose of the four-axis arm. The two fingers are separate objects parented to the `Wrist` bone; only their location along the gripper's lateral axis is keyed to open and close.
- **Joint limits** are the native IK limits on each pose bone: `use_ik_limit_x` / `use_ik_limit_y` with `ik_min_*` / `ik_max_*` on the joint axis and `lock_ik_*` on the other two. Each bone also stores `joint`, `axis`, `limit_min_deg` and `limit_max_deg` custom properties for reference.
- **Bone parenting:** each segment mesh is parented with `parent_type = 'BONE'` to its joint bone and carries a parent-inverse matrix so the rest pose is preserved with an identity basis. Six robot segments are bone-parented; the floor, base mount, pedestal and cube are unparented.

## The animation

24 fps, frames 1–120 (120 keys, 119 intervals → 4.958 s clip, slid to start at t = 0 in the GLB). `Target_Gripper` (location + quaternion), `Gripper_FingerL/R` (location X) and `Work_Cube` (location) are keyed with LINEAR interpolation on every frame; the four bones are then baked from the IK-solved pose into Euler rotation keys on the same 120 frames so the FK motion survives glTF export. The saved `.blend` keeps the live IK constraint, so moving the target empty in the file still moves the whole arm.

| Frames | Phase | What happens |
| --- | --- | --- |
| 1–14 | Descend | Open gripper (112 mm pad gap) lowers from z = 0.30 m to the cube on the floor pad, TCP at z = 0.040 m |
| 14–22 | Grasp | Fingers close 112 → 81.6 mm, contacting the cube's 0.8 mm rubber strips at ±40.8 mm |
| 22–32 | Lift | Cube rises with the TCP from z = 0.040 to 0.50 m at azimuth −38° |
| 32–62 | Slew | Base yaws 70° from −38° to +32° while reach eases 0.56 → 0.54 m, the carry arc peaks at z = 0.60 m and the wrist trails by up to 12° |
| 62–74 | Place | Gripper lowers the cube onto the pedestal: TCP z = 0.340 m, cube bottom at z = 0.300 m |
| 74–82 | Release | Fingers open 81.6 → 112 mm around the cube |
| 82–94 | Retreat | Open gripper rises from z = 0.340 to 0.56 m |
| 94–114 | Return | Base swings +32° → −38° with a −10° wrist trail and lowers to the home hover at z = 0.30 m |
| 114–120 | Settle | Holds the opening pose; frame 120 matches frame 1 exactly so the loop is seamless |

`Work_Cube` is a 0.080 m bevelled teal cube. Frames 1–22 it rests at z = 0 on the floor pad at (−0.3448, −0.4413) m; frames 22–74 its centre is locked to the gripper TCP and it travels 631 mm horizontally; frames 74–120 it sits centred on the pedestal at (0.2862, −0.4579, 0.340) m with its bottom on the z = 0.300 m top. Frame 120 returns the arm, target and fingers to the opening pose while the cube stays on the pedestal; when Model Room loops the clip, the cube resets to the floor pad under the hovering gripper for the next cycle.

## The build

- **Work cell (`PickPlaceCell`, exported):** floor slab 1.84 × 1.40 m, 45 mm thick with top at z = 0 and 1.6 mm painted markings — yellow perimeter line, teal pick target ring (hollowed where the cube sits so the cube touches the slab), white ring and square, yellow ring and four white ticks around the pedestal, three white chevrons pointing pick → place. `Robot_BaseMount`: round cast-graphite plinth (radius 0.315 m) with a 32-segment yellow/black hazard band, eight anchor bolts and two rear power conduits. `Work_Pedestal`: cast flange with six bolts, gunmetal column with four ribs, 24-segment hazard band, orange collar, brushed-steel top plate with a flush three-part skin (steel centre, teal locator ring, steel rim) whose top face is exactly z = 0.300 m; flange radius 0.168 m. `Work_Cube`: teal bevelled cube, rubber grip strips on ±X, yellow/black top marker.
- **Robot:** `Robot_BaseTurret` has a graphite skirt, orange drum split by a graphite groove with an emissive teal LED ring, lofted waist casting, twin yoke cheeks with bolt-circle bearing caps, finned rear servo motor, rubber conduits and a yellow/black safety label. `Robot_LinkUpper` has a shoulder hub inside the cheeks, a tapered lofted box beam, raised anodised flank plates with steel screws, a clamped cable conduit and the elbow hub. `Robot_LinkForearm` has forked elbow cheeks with caps and bolt circles, a saddle, tapered beam, flank plates, top conduit and the wrist fork. `Robot_GripperBody` carries the wrist hub, orange neck, anodised actuator body with orange end caps and top plate, teal LED strip, two pneumatic fittings, screws and a steel linear guide rail. `Gripper_FingerL/R` each have three rubber pad bands on a steel jaw, an anodised slide block with an orange cap and a front bolt.
- **Materials:** 14 Principled materials and no image textures: `Enamel_Orange`, `Cast_Graphite`, `Anodized_Graphite`, `Steel_Brushed`, `Steel_Dark`, `Rubber_Black`, `Hazard_Yellow`, `Hazard_Black`, `Teal_Cube`, `Teal_Paint`, `LED_Teal` (emissive), `Floor_Epoxy`, `Paint_White`, `Paint_Yellow`. The GLB uses `KHR_materials_clearcoat` (orange enamel, anodised parts, cube, hazard yellow) and `KHR_materials_emissive_strength` (LED ring and gripper strip).
- **Studio (`Studio`, not exported):** dark blue-grey cyclorama sweep at z = −0.046 m, dim world fill and seven lights — warm key, cool fill, warm rim spot, cool rim area, overhead, backdrop wash and a low strip — through AgX `Medium High Contrast`. Six cameras: `Cam_Hero` (frame 36), `Cam_Pick` (20), `Cam_Detail` (78), `Cam_Arm` (46), `Cam_Front` (46) and orthographic `Cam_Top` (38).
- **Web export:** `export_glb.py` selects the 12 `PickPlaceCell` objects and exports one merged clip with `export_animation_mode = 'ACTIVE_ACTIONS'` and `export_force_sampling`, 120 keys per channel, no size optimisation, sliding the clip to t = 0. Model Room uses hero direction `[-0.14, 0.25, 1]`, exposure 1.12, environment intensity 0.7, bloom 0.28 with threshold 0.88.

## Verification

`scripts/check_scene.py` opens `scene.blend` read-only and passes all 108 checks with 0 failures; `export_glb.py` and the GLB section of the audit confirm the export:

- **Armature and IK:** exactly four bones `Base → Shoulder → Elbow → Wrist` (lengths 0.28, 0.44, 0.40, 0.18 m); `IK_GripperFollow` on `Wrist` targets the `Target_Gripper` empty with `chain_count = 4`, rotation matching and no stretch. On all 120 frames the TCP lands on the empty with a maximum error of **0.0004 mm** and orientation error **0.0000°**; the IK-solved joint angles match an independent closed-form two-link solution within **0.00005°**. Moving the empty 64.0 mm off-trajectory at frame 30 moves the TCP 64.03 mm onto the new target (error 0.0002 mm), and muting the IK constraint reproduces the live pose from the baked bone keys within 0.0003 mm / 0.0000°.
- **Joint limits:** configured as IK limits per bone and clamp-probed by pushing the target past each end: |Base yaw| = 170.00°, Shoulder −65.00° and +60.00°, Elbow −55.00° and +75.00°, Wrist −120.00° and +90.00°. Animated ranges (Base −38.0…+32.0°, Shoulder −12.2…+30.3°, Elbow −12.9…+21.5°, Wrist −48.6…+29.6°) stay inside the limits.
- **Bone parenting:** all six robot segments report `parent_type = BONE` with the expected bone, are closed manifold meshes, and all 10 exported meshes pass `validate()`.
- **Pick and place:** 120 frames at 24 fps with keys on every frame for target, fingers, cube and arm. Cube centre offset from the TCP over frames 22–74 is at most **0.00033 mm**; cube rotation stays 0.00000°; frames 1–22 cube bottom is z = 0.0000 m on the floor pad at (−0.3448, −0.4413) m; frames 74–120 the cube is centred on the pedestal (xy error 0.0000 mm) with bottom z = 0.3000 m; carry arc peaks at z = 0.600 m; horizontal travel 631 mm.
- **Gripper and pedestal:** closed pad gap 81.6 mm on frames 22–74 around the 81.6 mm bbox cube (80.0 mm body + 0.8 mm strips), open gap 112.0 mm (30.4 mm clearance per side), pads stay centred on the gripper axis within 0.0002 mm, finger tips clear the floor and pedestal top by at least 6.0 mm. `Work_Pedestal` measures **300.00 mm** tall (z 0.0000–0.3000 m), axis (0.2862, −0.4579) m, flange radius 168.0 mm. Floor slab top z = 0 with markings 1.6 mm proud.
- **GLB:** 1,224,492 bytes, glTF 2.0, 16 nodes, 10 meshes, 14 materials, no cameras / images / skins, 39,664 triangles (BaseTurret 13,180; LinkForearm 6,672; LinkUpper 4,716; Pedestal 4,548; BaseMount 3,960; GripperBody 2,772; Floor 2,292; Cube 364; fingers 580 each). Node hierarchy keeps each mesh under its bone. One clip `PickAndPlace_120f` with 17 channels, every channel 120 keys over t = 0.0000–4.9583 s; all four joint rotation channels move (largest rotation from the opening key: Base 70.0°, Shoulder 26.5°, Elbow 32.1°, Wrist 52.5°), plus target, cube (683 mm / 781 mm spans from the first key) and both finger channels (15.2 mm per finger).
- **Model Room:** verified on a fresh production build on port 4181 with Ardia (session `model-robot-arm`): the gallery card at `/` shows the hero thumbnail, title, tags and 1.2 MB size; `/models/robot-arm` loads to `aria-busy="false"` with the full placard, plays the looping pick-and-place clip, frames well in Hero, Front, Side and Top views at 1440 × 900 and at 820 × 900, and reports no console errors (the only console output is three.js's existing `THREE.Clock` deprecation warning).

## Rebuild

Run from this folder. Override `BLENDER` if Blender lives somewhere else.

```sh
BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"

# 1. Rebuild scene.blend with geometry, materials, rig, animation and studio
"$BLENDER" -b --factory-startup --python scripts/build_robot_arm.py

# 2. Audit the rig, limits, animation, work cell and GLB (run after export for the GLB section)
"$BLENDER" -b scene.blend --python scripts/check_scene.py

# 3. Render the final stills into renders/ (optional: camera list, scale, samples, out dir)
"$BLENDER" -b scene.blend --python scripts/render_views.py -- Cam_Hero,Cam_Detail,Cam_Pick,Cam_Arm,Cam_Front,Cam_Top 1.0 128

# 4. Export model.glb and refresh the gallery card
"$BLENDER" -b scene.blend --python scripts/export_glb.py
cwebp -quiet -q 90 -m 6 renders/hero.png -o thumbnail.webp
```

## Layout

```text
robot-arm/
├── model.json · model.glb · thumbnail.webp
├── scene.blend
├── README.md
├── renders/{hero, pick, detail, arm, front, top}.png
└── scripts/
    ├── build_robot_arm.py
    ├── check_scene.py
    ├── export_glb.py
    └── render_views.py
```

## Model Room studio layer

`model.json` carries a separate `viewer.rig` layer that recreates the Cycles studio in Model Room without baking lights or the backdrop into `model.glb`. The **Studio** pill in the viewer (`L`) switches the layer on and off; off falls back to the neutral stage configured by the top-level `viewer` values. The rig is generated from the Blender `Studio` lights (Blender sun W/m² maps directly to directional intensity, point watts to `W / (4π)`, area lights to soft spots at `W / π`, with the hero view exposure folded in as `2 ** EV`) and world colour (or a sampled backdrop tone where the Cycles world is a multi-node shader), with Three.js Y-up coordinates `(bx, bz, -by)`:

- Grade: `toneMapping: "neutral"`, exposure `1`, saturation `0.05`, bloom `0.24` at threshold `2.0`, environment `0.18`.
- Fill: ambient `#292e38` at intensity `0.741`.
- Lights: 0 directional, 7 soft spot and 0 point lights; 2 cast shadows.
- Backdrop: 7 gradient stops sampled from the hero frame's edges.
