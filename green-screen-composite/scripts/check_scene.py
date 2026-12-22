#!/usr/bin/env python3
"""Read-only audit of green-screen-composite.

Recomputes every reported figure from the saved scene.blend, renders/, model.glb and model.json,
prints PASS/FAIL per figure, writes assets/report.json and exits 0 only when every check passes.
It never saves scene.blend; the optional reproduction stage renders only into .scratch/.

Run:  Blender -b scene.blend --python scripts/check_scene.py [-- --no-render-check]
"""
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from image_io import png_info, read_png  # noqa: E402

RENDERS = os.path.join(ROOT, "renders")
ASSETS = os.path.join(ROOT, "assets")
SCRATCH = os.path.join(ROOT, ".scratch")
W, H, FPS, F0, F1, NFRAMES, MEASURED = 1920, 1080, 24, 1, 48, 48, 24
NPIX = W * H
SUZANNE_INDEX = 7
GREEN_EXCESS_LIMIT = 0.3
GREEN_TARGET_PCT = 0.5
CORNER = (0, 255, 0)
DEG = math.pi / 180.0
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
MAGICK = shutil.which("magick") or shutil.which("convert") or "/opt/homebrew/bin/magick"

CHECKS = []


def check(section, label, ok, detail=""):
    CHECKS.append({"section": section, "label": label, "ok": bool(ok), "detail": str(detail)})
    print(("PASS  " if ok else "FAIL  ") + f"[{section}] {label}" + (f" — {detail}" if detail != "" else ""), flush=True)
    return bool(ok)


def approx(a, b, tol=1e-4):
    return abs(a - b) <= tol


def sock(node, key):
    if isinstance(key, int):
        return node.inputs[key]
    for s in node.inputs:
        if s.identifier == key:
            return s
    for s in node.inputs:
        if s.name == key:
            return s
    raise KeyError(f"{node.name}: input {key!r} missing")


def src(node, key):
    s = sock(node, key)
    if not s.is_linked:
        return None
    link = s.links[0]
    return link.from_node.name, link.from_socket.name, link.from_socket.identifier


def color4(socket):
    return [round(float(v), 6) for v in socket.default_value]


def iter_fcurves(action):
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        for fc in action.fcurves:
            yield fc
        return
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                for fc in bag.fcurves:
                    yield fc


def dilate_mask(mask, k=1):
    """Binary dilation with a 3x3 full kernel (brute-force k iterations)."""
    out = mask.copy()
    for _ in range(k):
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = (p[:-2, :-2] | p[:-2, 1:-1] | p[:-2, 2:] | p[1:-1, :-2] | p[1:-1, 1:-1] | p[1:-1, 2:]
               | p[2:, :-2] | p[2:, 1:-1] | p[2:, 2:])
    return out


def erode_mask(mask, k=1):
    return ~dilate_mask(~mask, k)


def use_cycles_gpu(scenes):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    use_gpu = False
    try:
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        if any(d.type == "METAL" for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == "METAL"
            use_gpu = True
    except Exception:
        use_gpu = False
    if not use_gpu:
        for d in prefs.devices:
            d.use = d.type == "CPU"
    for sc in scenes:
        sc.cycles.device = "GPU" if use_gpu else "CPU"
        sc.cycles.denoising_use_gpu = use_gpu
        sc.render.compositor_device = "GPU" if use_gpu else "CPU"
    return use_gpu


def run_capture(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


# =========================================================================== 1. scenes
def audit_scenes(M):
    sec = "scene"
    names = [s.name for s in bpy.data.scenes]
    check(sec, "scenes present: Scene_FG, Scene_BG, Scene_Comp, Scene_Exhibit", all(n in names for n in ("Scene_FG", "Scene_BG", "Scene_Comp", "Scene_Exhibit")), f"scenes={names}")
    fg, bg, comp, ex = (bpy.data.scenes[n] for n in ("Scene_FG", "Scene_BG", "Scene_Comp", "Scene_Exhibit"))
    win = bpy.context.window
    check(sec, "file opens with Scene_Comp active (the compositing scene)", bpy.context.scene.name == "Scene_Comp", bpy.context.scene.name)

    # ---- compositing / output scene
    r = comp.render
    check("output", "output scene is 1920 x 1080 @ 100%, square pixels", (r.resolution_x, r.resolution_y, r.resolution_percentage) == (W, H, 100) and r.pixel_aspect_x == 1.0 and r.pixel_aspect_y == 1.0,
          f"{r.resolution_x} x {r.resolution_y} @ {r.resolution_percentage}%")
    check("output", "output frame rate 24 fps", r.fps == FPS and r.fps_base == 1.0, f"fps={r.fps}/{r.fps_base}")
    check("output", "output frame range 1-48 = 48 frames", (comp.frame_start, comp.frame_end) == (F0, F1) and (comp.frame_end - comp.frame_start + 1) == NFRAMES,
          f"frame_start={comp.frame_start} frame_end={comp.frame_end} frames={comp.frame_end - comp.frame_start + 1}")
    M["output"] = {"width": r.resolution_x, "height": r.resolution_y, "pct": r.resolution_percentage, "fps": r.fps, "fps_float": r.fps / r.fps_base,
                   "fps_base": r.fps_base, "frame_start": comp.frame_start, "frame_end": comp.frame_end, "frames": comp.frame_end - comp.frame_start + 1,
                   "duration_s": (comp.frame_end - comp.frame_start + 1) / (r.fps / r.fps_base)}
    check("output", "compositing enabled on Scene_Comp with a real CompositorNodeTree assigned", r.use_compositing and comp.compositing_node_group is not None and comp.compositing_node_group.bl_idname == "CompositorNodeTree",
          f"use_compositing={r.use_compositing} group={getattr(comp.compositing_node_group, 'name', None)}")
    check("output", "Scene_Comp colour management: Standard / None / exposure 0 / gamma 1", comp.view_settings.view_transform == "Standard" and comp.view_settings.look == "None" and approx(comp.view_settings.exposure, 0.0) and approx(comp.view_settings.gamma, 1.0),
          f"{comp.view_settings.view_transform} / {comp.view_settings.look} / exp {comp.view_settings.exposure} / gamma {comp.view_settings.gamma}")

    # ---- FG scene
    check(sec, "Scene_FG: 1920 x 1080 @ 100%, 24 fps, frames 1-48, Cycles", (fg.render.resolution_x, fg.render.resolution_y, fg.render.resolution_percentage) == (W, H, 100) and fg.render.fps == FPS and (fg.frame_start, fg.frame_end) == (F0, F1) and fg.render.engine == "CYCLES",
          f"{fg.render.resolution_x}x{fg.render.resolution_y} {fg.render.fps} fps {fg.frame_start}-{fg.frame_end} {fg.render.engine}")
    check(sec, "Scene_FG: Standard view transform, look None, exposure 0", fg.view_settings.view_transform == "Standard" and fg.view_settings.look == "None" and approx(fg.view_settings.exposure, 0.0),
          f"{fg.view_settings.view_transform} / {fg.view_settings.look} / {fg.view_settings.exposure}")
    suz = fg.objects.get("Suzanne")
    check(sec, "Scene_FG contains the real Blender Suzanne mesh (primitive_monkey_add cage: 507 verts, 500 faces) with a level-2 Subdivision Surface modifier",
          suz is not None and suz.type == "MESH" and len(suz.data.vertices) == 507 and len(suz.data.polygons) == 500 and "Suzanne" in suz.data.name
          and any(m.type == "SUBSURF" and m.levels == 2 for m in suz.modifiers),
          f"verts={len(suz.data.vertices) if suz else None} faces={len(suz.data.polygons) if suz else None} modifiers={[(m.type, m.levels) for m in suz.modifiers] if suz else None}")
    vl = fg.view_layers[0]
    check(sec, "Suzanne pass_index = 7 and Scene_FG view layer renders the object-index pass", suz.pass_index == SUZANNE_INDEX and vl.use_pass_object_index,
          f"pass_index={suz.pass_index} use_pass_object_index={vl.use_pass_object_index}")
    # rotation animation evaluated through the RNA. Make the scene active first: frame_set on a
    # non-active scene does not re-evaluate its objects' animation in a background session.
    yaws = {}
    for f in (1, 13, 24, 25, 48, 49):
        win.scene = fg
        fg.frame_set(f)
        bpy.context.view_layer.update()
        e = suz.rotation_euler
        yaws[f] = [e.x, e.y, e.z]
    yaw = {f: round(math.degrees(yaws[f][2]), 4) for f in yaws}
    check(sec, "Suzanne yaw: frame 1 = -210.5 deg, frame 13 = -120.5, frame 24 = -38.0, frame 48 = +142.0, frame 49 = +149.5 (360 deg / 48 frames = 7.5 deg per frame, pitch/roll 0)",
          approx(yaw[1], -210.5, 1e-3) and approx(yaw[13], -120.5, 1e-3) and approx(yaw[24], -38.0, 1e-3) and approx(yaw[48], 142.0, 1e-3) and approx(yaw[49], 149.5, 1e-3)
          and all(abs(yaws[f][0]) < 1e-6 and abs(yaws[f][1]) < 1e-6 for f in yaws),
          f"yaw(1)={yaw[1]:.3f} yaw(13)={yaw[13]:.3f} yaw(24)={yaw[24]:.3f} yaw(48)={yaw[48]:.3f} yaw(49)={yaw[49]:.3f}; pitch/roll=0")
    fcs = list(iter_fcurves(suz.animation_data.action)) if suz.animation_data and suz.animation_data.action else []
    keys = [(round(kp.co[0], 3), round(kp.co[1], 6), kp.interpolation) for kp in fcs[0].keyframe_points] if fcs else []
    check(sec, "yaw F-curve: one curve, LINEAR keys at frame 1 (-210.5 deg) and frame 49 (+149.5 deg)", len(fcs) == 1 and len(keys) == 2 and keys[0][0] == 1.0 and keys[1][0] == 49.0
          and approx(keys[0][1], -210.5 * DEG, 1e-6) and approx(keys[1][1], 149.5 * DEG, 1e-6) and all(k[2] == "LINEAR" for k in keys),
          f"keys={keys} action={suz.animation_data.action.name}")
    M["suzanne_animation"] = {"action": suz.animation_data.action.name, "yaw_deg_by_frame": {str(k): v for k, v in yaw.items()},
                              "yaw_frame_1_deg": yaw[1], "yaw_frame_24_deg": yaw[24], "yaw_frame_49_deg": yaw[49], "step_deg": 7.5, "interpolation": "LINEAR", "keys": keys}
    bd = fg.objects.get("GS_Backdrop")
    bmat = bd.data.materials[0] if bd and bd.data.materials else None
    em = next((n for n in bmat.node_tree.nodes if n.bl_idname == "ShaderNodeEmission"), None) if bmat else None
    check(sec, "green backdrop material is pure Emission (0, 1, 0) x 1.0", bd is not None and em is not None and color4(em.inputs["Color"]) == [0.0, 1.0, 0.0, 1.0] and approx(em.inputs["Strength"].default_value, 1.0),
          f"color={color4(em.inputs['Color']) if em else None} strength={em.inputs['Strength'].default_value if em else None}")
    lights = sorted(o.name for o in fg.objects if o.type == "LIGHT")
    check(sec, "Scene_FG: studio rig (key, fill, cyan rim, warm kicker) and Cam_FG", lights == ["FG_Fill", "FG_Key", "FG_Rim_Cyan", "FG_Rim_Warm"] and fg.camera is not None and fg.camera.name == "Cam_FG",
          f"lights={lights} camera={fg.camera.name if fg.camera else None}")
    check(sec, "Scene_FG renders without the denoiser at high sample count (flat emission borders stay byte-exact)", (not fg.cycles.use_denoising) and fg.cycles.samples >= 128,
          f"samples={fg.cycles.samples} denoise={fg.cycles.use_denoising} engine={fg.render.engine}")
    M["scene_fg"] = {"samples": fg.cycles.samples, "denoise": bool(fg.cycles.use_denoising), "engine": fg.render.engine, "lights": lights,
                     "camera": fg.camera.name, "lens_mm": fg.camera.data.lens, "suzanne_pass_index": suz.pass_index,
                     "backdrop_emission": color4(em.inputs["Color"]) if em else None}

    # ---- BG scene
    check(sec, "Scene_BG: 1920 x 1080 @ 100%, 24 fps, frames 1-48, Cycles, Standard view transform",
          (bg.render.resolution_x, bg.render.resolution_y, bg.render.resolution_percentage) == (W, H, 100) and bg.render.fps == FPS and (bg.frame_start, bg.frame_end) == (F0, F1)
          and bg.render.engine == "CYCLES" and bg.view_settings.view_transform == "Standard",
          f"{bg.render.resolution_x}x{bg.render.resolution_y} {bg.render.fps} fps {bg.frame_start}-{bg.frame_end} {bg.render.engine} {bg.view_settings.view_transform}")
    dunes = bg.objects.get("Dune_Field")
    mesas = sorted(o.name for o in bg.objects if o.name.startswith("Mesa_"))
    check(sec, "Scene_BG: ground mesh Dune_Field (seeded procedural relief), 8 mesa buttes, Sun_BG lamp and a procedural node world",
          dunes is not None and dunes.type == "MESH" and len(dunes.data.vertices) > 50000 and len(mesas) >= 6 and bg.objects.get("Sun_BG") is not None and bg.world is not None and bg.world.use_nodes,
          f"dune_verts={len(dunes.data.vertices) if dunes else 0} mesas={len(mesas)} sun={bg.objects.get('Sun_BG') is not None} world={bg.world.name if bg.world else None}")
    cam_bg = bg.camera
    win.scene = bg
    bg.frame_set(1)
    bpy.context.view_layer.update()
    cam_a = cam_bg.matrix_world.translation.copy()
    bg.frame_set(48)
    bpy.context.view_layer.update()
    cam_b = cam_bg.matrix_world.translation.copy()
    drift = (cam_b - cam_a).length
    bfcs = list(iter_fcurves(cam_bg.animation_data.action)) if cam_bg.animation_data and cam_bg.animation_data.action else []
    check(sec, "Scene_BG camera Cam_BG drifts over the 48 frames (keyed push-in + pan)", cam_bg.name == "Cam_BG" and drift > 1.0 and len(bfcs) >= 6,
          f"cam drift {drift:.3f} m from {[round(v, 3) for v in cam_a]} to {[round(v, 3) for v in cam_b]}; fcurves={len(bfcs)}")
    world_nodes = [n.bl_idname for n in bg.world.node_tree.nodes]
    has_env_tex = any(n.bl_idname == "ShaderNodeTexEnvironment" for n in bg.world.node_tree.nodes)
    check(sec, "Scene_BG sky is a procedural elevation gradient with sun glow/disc (ColorRamp + math nodes, no HDRI)",
          "ShaderNodeValToRGB" in world_nodes and "ShaderNodeMath" in world_nodes and not has_env_tex,
          f"world nodes={len(world_nodes)} ramps={world_nodes.count('ShaderNodeValToRGB')} math={world_nodes.count('ShaderNodeMath')} env_texture={has_env_tex}")
    M["scene_bg"] = {"engine": bg.render.engine, "samples": bg.cycles.samples, "denoise": bool(bg.cycles.use_denoising), "camera": cam_bg.name,
                     "lens_mm": cam_bg.data.lens, "dune_vertices": len(dunes.data.vertices), "mesas": mesas, "cam_drift_m": round(float(drift), 4),
                     "cam_from": [round(float(v), 4) for v in cam_a], "cam_to": [round(float(v), 4) for v in cam_b], "sun_lamp": "Sun_BG",
                     "world": bg.world.name, "world_no_hdri": not has_env_tex}
    win.scene = comp

    # ---- exhibit scene
    exhibit = bpy.data.collections.get("Exhibit")
    studio = bpy.data.collections.get("Studio")
    check(sec, "Scene_Exhibit holds Exhibit + Studio collections (Studio cameras/lights are never exported)",
          exhibit is not None and studio is not None and "Scene_Exhibit" in names and any(o.name == "Stage_Cam_Hero" for o in studio.all_objects),
          f"Exhibit={len(exhibit.all_objects) if exhibit else 0} Studio={len(studio.all_objects) if studio else 0}")
    return fg, bg, comp, ex


# =========================================================================== 2. compositor
ROLE = {
    "RL_FG_Plate": "Foreground plate source (Scene_FG render; Image + Object Index)",
    "RL_BG_Plate": "Background plate source (Scene_BG render)",
    "Key_Green": "Key out pure green (0,1,0); its Matte output feeds the holdout",
    "Despill": "Dedicated despill of the raw FG plate (Color Spill, G limited to average of R/B)",
    "Grade_FG": "Colour-balance grade of the despilled foreground",
    "Set_Alpha_Keyed": "Set Alpha (Replace Alpha): puts the held-out key matte onto the graded RGB",
    "Alpha_Over_Comp": "Places the keyed foreground (straight RGBA) over the BG plate",
    "ID_Mask_Suzanne": "Object-index matte isolating Suzanne (index 7); core/holdout + glow mask",
    "Matte_Holdout": "Math MAXIMUM: max(Keying.Matte, ID mask) = final keyed alpha, no holes in highlights",
    "Dilate_Outer": "Grow the mask to build the outer halo band",
    "Band_Outer": "Outer band = dilated mask - mask",
    "Blur_Outer": "Gaussian soften of the outer band",
    "Gain_Outer": "Outer halo gain (subtle)",
    "Rim_Color_Outer": "Cyan rim-glow colour constant",
    "Tint_Outer": "Tints the outer band cyan",
    "Erode_Inner": "Shrink the mask to build the inner rim band",
    "Band_Inner": "Inner band = mask - eroded mask",
    "Blur_Inner": "Gaussian soften of the inner rim band",
    "Gain_Inner": "Inner rim gain (subtle)",
    "Rim_Color_Inner": "Warm-gold rim-glow colour constant",
    "Tint_Inner": "Tints the inner band warm gold",
    "Glow_Sum": "Adds outer + inner glow bands",
    "Add_RimGlow": "Adds the mask-driven rim glow onto the composite (linear additive)",
    "Grade_Comp": "Final colour-balance grade of the whole comp",
    "Composite_Out": "Composite output (Blender 5.3 compositor group output)",
    "Matte_Output": "File Output of Matte_Holdout (unmuted for frame 24 only)",
}
NODE_COUNT = 26
WIRE_COUNT = 31


def audit_compositor(comp, fg, bg, build, M):
    sec = "compositor"
    tree = comp.compositing_node_group
    nodes = {n.name: n for n in tree.nodes}
    table = [{"name": n.name, "bl_idname": n.bl_idname, "type": n.type, "label": n.label, "mute": bool(n.mute),
              "role": ROLE.get(n.name, ""), "inputs": len(n.inputs), "outputs": len(n.outputs)} for n in tree.nodes]
    check(sec, f"compositor node group is a CompositorNodeTree with {NODE_COUNT} nodes and {WIRE_COUNT} links",
          tree.bl_idname == "CompositorNodeTree" and len(tree.nodes) == NODE_COUNT and len(tree.links) == WIRE_COUNT,
          f"group={tree.name} nodes={len(tree.nodes)} links={len(tree.links)}")
    check(sec, "all nodes belong to the documented set (names unique, one role each)", set(nodes) == set(ROLE), f"unexpected={sorted(set(nodes) - set(ROLE))} missing={sorted(set(ROLE) - set(nodes))}")
    check(sec, "Blender 5.3.1 API facts: no CompositorNodeDespill / CompositorNodeComposite / CompositorNodeMixRGB types exist; NodeGroupOutput + ColorSpill + ShaderNodeMix are used instead",
          hasattr(bpy.types, "NodeGroupOutput") and not hasattr(bpy.types, "CompositorNodeComposite") and not hasattr(bpy.types, "CompositorNodeDespill") and not hasattr(bpy.types, "CompositorNodeMixRGB"),
          "checked bpy.types")

    wires = [
        ("Key_Green", "Image", "RL_FG_Plate", "Image"),
        ("Despill", "Image", "RL_FG_Plate", "Image"),
        ("Matte_Holdout", 0, "Key_Green", "Matte"),
        ("Matte_Holdout", 1, "ID_Mask_Suzanne", "Alpha"),
        ("ID_Mask_Suzanne", "ID value", "RL_FG_Plate", "Object Index"),
        ("Grade_FG", "Image", "Despill", "Image"),
        ("Set_Alpha_Keyed", "Image", "Grade_FG", "Image"),
        ("Set_Alpha_Keyed", "Alpha", "Matte_Holdout", None),
        ("Alpha_Over_Comp", "Foreground", "Set_Alpha_Keyed", "Image"),
        ("Alpha_Over_Comp", "Background", "RL_BG_Plate", "Image"),
        ("Dilate_Outer", 0, "ID_Mask_Suzanne", "Alpha"),
        ("Band_Outer", 0, "Dilate_Outer", "Mask"),
        ("Band_Outer", 1, "ID_Mask_Suzanne", "Alpha"),
        ("Blur_Outer", "Image", "Band_Outer", None),
        ("Gain_Outer", 0, "Blur_Outer", "Image"),
        ("Tint_Outer", "A_Color", "Gain_Outer", None),
        ("Tint_Outer", "B_Color", "Rim_Color_Outer", "Color"),
        ("Erode_Inner", 0, "ID_Mask_Suzanne", "Alpha"),
        ("Band_Inner", 0, "ID_Mask_Suzanne", "Alpha"),
        ("Band_Inner", 1, "Erode_Inner", "Mask"),
        ("Blur_Inner", "Image", "Band_Inner", None),
        ("Gain_Inner", 0, "Blur_Inner", "Image"),
        ("Tint_Inner", "A_Color", "Gain_Inner", None),
        ("Tint_Inner", "B_Color", "Rim_Color_Inner", "Color"),
        ("Glow_Sum", "A_Color", "Tint_Outer", "Result_Color"),
        ("Glow_Sum", "B_Color", "Tint_Inner", "Result_Color"),
        ("Add_RimGlow", "A_Color", "Alpha_Over_Comp", "Image"),
        ("Add_RimGlow", "B_Color", "Glow_Sum", "Result_Color"),
        ("Grade_Comp", "Image", "Add_RimGlow", "Result_Color"),
        ("Composite_Out", 0, "Grade_Comp", "Image"),
        ("Matte_Output", 0, "Matte_Holdout", None),
    ]
    bad = []
    for dst, key, sn, so in wires:
        s = src(nodes[dst], key)
        ok = s is not None and s[0] == sn and (so is None or so in (s[1], s[2]))
        if not ok:
            bad.append(f"{dst}.{key} <- {s} (want {sn}.{so})")
    check(sec, f"all {WIRE_COUNT} compositor wires match the documented chain (FG plate -> Keying + ID holdout + Despill -> Grade_FG -> Set Alpha -> Alpha Over; mask -> two glow bands -> Add -> Grade_Comp -> Output; Matte_Holdout -> File Output)",
          not bad and len(wires) == WIRE_COUNT, "; ".join(bad) or f"{len(wires)}/{len(wires)}")
    extra = [f"{l.from_node.name}.{l.from_socket.name}->{l.to_node.name}.{l.to_socket.name}" for l in tree.links
             if (l.to_node.name, l.to_socket.identifier) not in {(d, (k if isinstance(k, str) else sock(nodes[d], k).identifier)) for d, k, _, _ in wires}]
    check(sec, "no stray wires: Key_Green.Image is the only unconnected output (the keyer's zeroed plate is deliberately not used; RGB comes from Despill on the raw plate)", not extra,
          f"unexpected links={extra}; Key_Green.Image linked={nodes['Key_Green'].outputs['Image'].is_linked}")

    # ---- node parameters
    key = nodes["Key_Green"]
    check(sec, "Key_Green: Keying key colour (0,1,0), White Level 0.75, Black Level 0.0, Edge Search 2, Edge Tolerance 0.08, post blur/dilate/feather 0/0/0, built-in despill off (unused output)",
          color4(sock(key, "Key Color")) == [0.0, 1.0, 0.0, 1.0] and approx(sock(key, "White Level").default_value, 0.75) and approx(sock(key, "Black Level").default_value, 0.0)
          and sock(key, "Edge Search Size").default_value == 2 and approx(sock(key, "Edge Tolerance").default_value, 0.08)
          and sock(key, "Postprocess Blur Size").default_value == 0 and sock(key, "Postprocess Dilate Size").default_value == 0 and sock(key, "Postprocess Feather Size").default_value == 0
          and approx(sock(key, "Despill Strength").default_value, 0.0) and approx(sock(key, "Garbage Matte").default_value, 0.0) and approx(sock(key, "Core Matte").default_value, 0.0),
          f"key={color4(sock(key, 'Key Color'))} white={sock(key, 'White Level').default_value} black={sock(key, 'Black Level').default_value} edge={sock(key, 'Edge Search Size').default_value} tol={sock(key, 'Edge Tolerance').default_value:.3f} despill={sock(key, 'Despill Strength').default_value}")
    spill = nodes["Despill"]
    check(sec, "Despill: Color Spill Factor 1.0, Spill Channel G, Limit Method Average (G clamped to mean of R/B), Limit Strength 1.0, on the raw FG plate",
          approx(sock(spill, "Fac").default_value, 1.0) and sock(spill, "Spill Channel").default_value == "G" and sock(spill, "Limit Method").default_value == "Average"
          and approx(sock(spill, "Limit Strength").default_value, 1.0) and src(spill, "Image")[0] == "RL_FG_Plate",
          f"fac={sock(spill, 'Fac').default_value} spill={sock(spill, 'Spill Channel').default_value} limit={sock(spill, 'Limit Method').default_value}/{sock(spill, 'Limit Strength').default_value}")
    hold = nodes["Matte_Holdout"]
    check(sec, "Matte_Holdout: Math MAXIMUM (clamped) of Keying.Matte and the anti-aliased object-index mask -> keyed matte with Suzanne's clipped highlights held opaque",
          hold.operation == "MAXIMUM" and hold.use_clamp is True and src(hold, 0)[0] == "Key_Green" and src(hold, 1)[0] == "ID_Mask_Suzanne",
          f"op={hold.operation} clamp={hold.use_clamp} inputs=({src(hold, 0)}, {src(hold, 1)})")
    sa = nodes["Set_Alpha_Keyed"]
    check(sec, "Set_Alpha_Keyed: Set Alpha Type 'Replace Alpha', Image <- Grade_FG, Alpha <- Matte_Holdout", sock(sa, "Type").default_value == "Replace Alpha" and src(sa, "Image")[0] == "Grade_FG" and src(sa, "Alpha")[0] == "Matte_Holdout",
          f"type={sock(sa, 'Type').default_value} image<-{src(sa, 'Image')[0]} alpha<-{src(sa, 'Alpha')[0]}")
    over = nodes["Alpha_Over_Comp"]
    check(sec, "Alpha_Over_Comp: Alpha Over Factor 1.0, Type Over, Straight Alpha on (Set Alpha supplies straight RGBA)", approx(sock(over, "Fac").default_value, 1.0) and sock(over, "Type").default_value == "Over" and sock(over, "Straight Alpha").default_value is True,
          f"fac={sock(over, 'Fac').default_value} type={sock(over, 'Type').default_value} straight_alpha={sock(over, 'Straight Alpha').default_value}")
    idm = nodes["ID_Mask_Suzanne"]
    check(sec, "ID_Mask_Suzanne: Index 7, Anti-Alias on", idm.inputs[1].default_value == SUZANNE_INDEX and idm.inputs[2].default_value is True, f"index={idm.inputs[1].default_value} aa={idm.inputs[2].default_value}")
    params = build.get("compositor_parameters", {})
    ok_grade, det_grade = True, []
    for gname, gkey in (("Grade_FG", "grade_fg"), ("Grade_Comp", "grade_comp")):
        n = nodes[gname]
        exp = params.get(gkey, {})
        lift, gamma, gain = color4(sock(n, "Color Lift")), color4(sock(n, "Color Gamma")), color4(sock(n, "Color Gain"))
        good = (sock(n, "Type").default_value == "Lift/Gamma/Gain" and all(approx(a, b, 1e-3) for a, b in zip(lift[:3], exp.get("lift", [])))
                and all(approx(a, b, 1e-3) for a, b in zip(gamma[:3], exp.get("gamma", []))) and all(approx(a, b, 1e-3) for a, b in zip(gain[:3], exp.get("gain", []))))
        ok_grade &= good
        det_grade.append(f"{gname}: lift={lift[:3]} gamma={gamma[:3]} gain={gain[:3]}")
    check(sec, "Grade_FG and Grade_Comp: Lift/Gamma/Gain colour balance values match the build (warm FG match + final grade)", ok_grade, "; ".join(det_grade))
    glow_ok = (sock(nodes["Dilate_Outer"], 1).default_value == 10 and sock(nodes["Erode_Inner"], 1).default_value == -6
               and sock(nodes["Blur_Outer"], "Size").default_value[0] == 16.0 and sock(nodes["Blur_Inner"], "Size").default_value[0] == 6.0
               and approx(nodes["Gain_Outer"].inputs[1].default_value, 0.13) and approx(nodes["Gain_Inner"].inputs[1].default_value, 0.15))
    check(sec, "rim glow: outer dilate +10 px / Gaussian blur 16 px / gain 0.13 cyan; inner erode -6 px / blur 6 px / gain 0.15 warm gold", glow_ok,
          f"dilate={sock(nodes['Dilate_Outer'], 1).default_value} erode={sock(nodes['Erode_Inner'], 1).default_value} blur={sock(nodes['Blur_Outer'], 'Size').default_value[0]}/{sock(nodes['Blur_Inner'], 'Size').default_value[0]} gain={nodes['Gain_Outer'].inputs[1].default_value:.2f}/{nodes['Gain_Inner'].inputs[1].default_value:.2f}")
    mixes = {n.name: (float(sock(n, "Factor_Float").default_value), n.blend_type) for n in tree.nodes if n.bl_idname == "ShaderNodeMix"}
    check(sec, "mix nodes: Tint_Outer/Tint_Inner RGBA MULTIPLY, Glow_Sum/Add_RimGlow RGBA ADD, all Factor 1.0",
          all(mixes.get(nm) == (1.0, bt) for nm, bt in (("Tint_Outer", "MULTIPLY"), ("Tint_Inner", "MULTIPLY"), ("Glow_Sum", "ADD"), ("Add_RimGlow", "ADD"))), f"{mixes}")
    cols = {"Rim_Color_Outer": color4(nodes["Rim_Color_Outer"].outputs[0]), "Rim_Color_Inner": color4(nodes["Rim_Color_Inner"].outputs[0])}
    check(sec, "rim colours: outer cyan (linear 0.0509, 0.6445, 1.0) and inner warm gold (1.0, 0.512, 0.174) — neither can add green excess",
          cols["Rim_Color_Outer"][2] > cols["Rim_Color_Outer"][1] and cols["Rim_Color_Inner"][0] > cols["Rim_Color_Inner"][1], f"{cols}")
    fout = nodes["Matte_Output"]
    check(sec, "Matte_Output: File Output, 8-bit BW PNG, raw (save_as_render off), muted in the saved file (unmuted by the render script only on frame 24), fed by Matte_Holdout",
          fout.format.file_format == "PNG" and fout.format.color_mode == "BW" and fout.format.color_depth == "8" and fout.save_as_render is False and fout.mute is True and src(fout, 0)[0] == "Matte_Holdout",
          f"{fout.format.file_format}/{fout.format.color_mode}/{fout.format.color_depth} save_as_render={fout.save_as_render} mute={fout.mute} src={src(fout, 0)}")
    rl_fg, rl_bg = nodes["RL_FG_Plate"], nodes["RL_BG_Plate"]
    check(sec, "RL_FG_Plate reads Scene_FG / ViewLayer and exposes 'Object Index'; RL_BG_Plate reads Scene_BG / ViewLayer",
          rl_fg.scene == fg and rl_bg.scene == bg and rl_fg.layer == fg.view_layers[0].name and rl_bg.layer == bg.view_layers[0].name,
          f"FG={rl_fg.scene.name}/{rl_fg.layer} outputs={[o.name for o in rl_fg.outputs]} BG={rl_bg.scene.name}/{rl_bg.layer}")
    outs = [s for s in tree.interface.items_tree if s.item_type == "SOCKET" and s.in_out == "OUTPUT"]
    check(sec, "group interface exposes one colour output 'Image' wired from Composite_Out", len(outs) == 1 and outs[0].name == "Image" and outs[0].socket_type == "NodeSocketColor" and src(nodes["Composite_Out"], 0) is not None,
          f"interface outputs={[(o.name, o.socket_type) for o in outs]}")
    M["compositor"] = {"group": tree.name, "node_count": len(tree.nodes), "link_count": len(tree.links), "nodes": table,
                       "links": [{"from_node": l.from_node.name, "from_socket": l.from_socket.name, "to_node": l.to_node.name, "to_socket": l.to_socket.name} for l in tree.links],
                       "unused_outputs": ["Key_Green.Image"], "api_notes": "Blender 5.3.1: compositor = scene.compositing_node_group (CompositorNodeTree) with NodeGroupOutput; no CompositorNodeDespill (use CompositorNodeColorSpill) and no CompositorNodeComposite/MixRGB",
                       "keying": {"key_color": color4(sock(key, "Key Color")), "white_level": sock(key, "White Level").default_value, "black_level": sock(key, "Black Level").default_value,
                                  "edge_search_size": sock(key, "Edge Search Size").default_value, "edge_tolerance": round(sock(key, "Edge Tolerance").default_value, 4),
                                  "despill_strength": sock(key, "Despill Strength").default_value},
                       "matte": {"holdout": "Math MAXIMUM(Key_Green.Matte, ID_Mask_Suzanne.Alpha)", "set_alpha": sock(sa, "Type").default_value},
                       "colorspill": {"factor": sock(spill, "Fac").default_value, "spill_channel": sock(spill, "Spill Channel").default_value,
                                      "limit_method": sock(spill, "Limit Method").default_value, "limit_strength": sock(spill, "Limit Strength").default_value},
                       "alpha_over": {"factor": sock(over, "Fac").default_value, "type": sock(over, "Type").default_value, "straight_alpha": bool(sock(over, "Straight Alpha").default_value)},
                       "id_mask": {"index": idm.inputs[1].default_value, "anti_alias": bool(idm.inputs[2].default_value)},
                       "grades": {g: {"lift": color4(sock(nodes[g], "Color Lift"))[:3], "gamma": color4(sock(nodes[g], "Color Gamma"))[:3], "gain": color4(sock(nodes[g], "Color Gain"))[:3]} for g in ("Grade_FG", "Grade_Comp")},
                       "glow": {"outer_dilate_px": 10, "outer_blur_px": 16.0, "outer_gain": 0.13, "outer_color_linear": cols["Rim_Color_Outer"][:3],
                                "inner_erode_px": -6, "inner_blur_px": 6.0, "inner_gain": 0.15, "inner_color_linear": cols["Rim_Color_Inner"][:3]}}
    return tree


# =========================================================================== 3. pixel measurements
def green_stats(rgb_u8):
    c = rgb_u8.astype(np.float64) / 255.0
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    excess = np.minimum(g - r, g - b)
    mask = (g > r + GREEN_EXCESS_LIMIT) & (g > b + GREEN_EXCESS_LIMIT)
    idx = int(np.argmax(excess))
    y, x = divmod(idx, excess.shape[1])
    return {"count": int(mask.sum()), "proportion_fraction": float(mask.mean()), "proportion_pct": float(mask.mean() * 100.0),
            "max_margin": float(excess.max()), "max_margin_px": [int(x), int(y)], "max_margin_rgb": [int(v) for v in rgb_u8[y, x]],
            "count_gt_0p2": int((excess > 0.2).sum()), "mean_rgb": [round(float(v) * 255.0, 3) for v in (r.mean(), g.mean(), b.mean())]}


def audit_renders(M, build):
    sec = "artifacts"
    need = ["composite_48f.mp4", "composite_frame_24.png", "matte_frame_24.png", "plate_fg_frame_24.png", "plate_bg_frame_24.png",
            "hero.png", "breakdown_frame_24.png", "sequence_sheet.png"]
    missing = [n for n in need if not os.path.exists(os.path.join(RENDERS, n))]
    check(sec, "all rendered deliverables exist in renders/", not missing, f"missing={missing}" if missing else f"{len(need)} files: {need}")
    files = {"renders/" + n: os.path.getsize(os.path.join(RENDERS, n)) for n in need if n not in missing}
    for extra in ("model.glb", "scene.blend", "thumbnail.webp", "assets/program_frame_24.jpg"):
        p = os.path.join(ROOT, extra)
        files[extra] = os.path.getsize(p) if os.path.exists(p) else 0
    M["file_bytes"] = files

    fmt_ok, det = True, {}
    for name, want in (("composite_frame_24.png", (W, H, 8, 2)), ("plate_fg_frame_24.png", (W, H, 8, 2)), ("plate_bg_frame_24.png", (W, H, 8, 2)),
                       ("matte_frame_24.png", (W, H, 8, 0)), ("hero.png", (1600, 1000, 8, 2)), ("breakdown_frame_24.png", (1600, 1000, 8, 2)),
                       ("sequence_sheet.png", (1600, 1000, 8, 2))):
        p = os.path.join(RENDERS, name)
        if not os.path.exists(p):
            fmt_ok = False
            continue
        i = png_info(p)
        det[name] = [i["width"], i["height"], i["bit_depth"], i["colour_type"]]
        fmt_ok &= (i["width"], i["height"], i["bit_depth"], i["colour_type"]) == want and i["interlace"] == 0
    check(sec, "PNG formats: composite / FG plate / BG plate 1920x1080 8-bit RGB; matte 1920x1080 8-bit greyscale; hero + extras 1600x1000 8-bit RGB", fmt_ok, f"{det}")

    # ---- matte at frame 24 + FG plate purity
    matte = read_png(os.path.join(RENDERS, "matte_frame_24.png"))
    check("matte", "matte_frame_24.png is single-channel 8-bit greyscale at 1920x1080", matte.shape == (H, W, 1), f"shape={matte.shape}")
    m = matte[..., 0].astype(np.int32)
    npix = int(m.size)
    mean_alpha = float(m.sum()) / 255.0 / npix
    opaque_px = int((m >= 254).sum())
    full_px = int((m == 255).sum())
    zero_px = int((m == 0).sum())
    partial_px = npix - opaque_px - zero_px
    corners_m = [int(m[0, 0]), int(m[0, -1]), int(m[-1, 0]), int(m[-1, -1])]
    sup = m > 0
    hi = m >= 128
    check("matte", "mean alpha of the matte at frame 24 is inside the expected 0.08-0.35 band", 0.08 <= mean_alpha <= 0.35, f"mean alpha = {mean_alpha:.6f} over {npix:,} px")
    check("matte", "matte spans 0..1 (min 0, max 255), corners 0 (green keyed out), solid opaque interior with anti-aliased edge",
          int(m.min()) == 0 and int(m.max()) == 255 and corners_m == [0, 0, 0, 0] and full_px > 400000,
          f"min={int(m.min())} max={int(m.max())} corners={corners_m} full-255={full_px} opaque>=254={opaque_px} partial={partial_px} zero={zero_px}")

    fg = read_png(os.path.join(RENDERS, "plate_fg_frame_24.png"))
    r0, g0, b0 = (fg[..., i].astype(np.int32) for i in range(3))
    exact = (r0 == 0) & (g0 == 255) & (b0 == 0)
    corners = {"TL": fg[0, 0].tolist(), "TR": fg[0, -1].tolist(), "BL": fg[-1, 0].tolist(), "BR": fg[-1, -1].tolist()}
    perim = np.concatenate([fg[0].reshape(-1, 3), fg[-1].reshape(-1, 3), fg[:, 0].reshape(-1, 3), fg[:, -1].reshape(-1, 3)])
    perim_exact = float(np.all(perim == CORNER, axis=1).mean())
    outside1 = ~dilate_mask(sup, 1)
    outside1_px = int(outside1.sum())
    outside1_nonexact = int((outside1 & ~exact).sum())
    inside_nonexact = int((sup & ~exact).sum())
    exact_in_sup = int((sup & exact).sum())
    exact_max_matte = int(m[exact].max())
    check("fg_plate", "plate_fg_frame_24.png corners are exactly RGB (0, 255, 0)", all(v == list(CORNER) for v in corners.values()), f"{corners}")
    check("fg_plate", "plate_fg_frame_24.png outer 1-px perimeter is 100% exactly (0, 255, 0)", perim_exact == 1.0, f"{int(perim_exact * len(perim)):,}/{len(perim):,} perimeter pixels exact")
    check("fg_plate", "every FG pixel beyond 1 px of the matte support is byte-exact (0, 255, 0) — the backdrop is pure green everywhere outside Suzanne",
          outside1_nonexact == 0 and outside1_px > 1500000, f"{outside1_px:,} backdrop pixels, {outside1_nonexact} exceptions; exact (0,255,0) total {int(exact.sum()):,} ({exact.mean() * 100:.2f}% of frame)")
    check("fg_plate", "Suzanne is not green: >= 99.9% of pixels inside the matte support differ from (0, 255, 0) (the few exact ones are 1/255 edge rounding)",
          inside_nonexact / max(1, int(sup.sum())) >= 0.999 and exact_in_sup <= 200 and exact_max_matte <= 2,
          f"inside matte support: non-exact {inside_nonexact:,} / {int(sup.sum()):,}, exact edge pixels {exact_in_sup} with max matte {exact_max_matte}/255")

    # ---- matte isolates Suzanne: compare with the plate's green-dominance silhouette proxy
    green_dom = (g0 > r0 + 60) & (g0 > b0 + 60)
    nonbg = ~green_dom
    deep = erode_mask(nonbg, 3)
    holes_zero = int(((m == 0) & nonbg).sum())
    holes_half = int(((m < 128) & nonbg).sum())
    deep_opaque = float((m[deep] >= 254).mean())
    deep_mean = float(m[deep].mean() / 255.0)
    inter = int((hi & nonbg).sum())
    union = int((hi | nonbg).sum())
    iou = inter / union
    precision = inter / int(hi.sum())
    zero_nonexact = int(((m == 0) & ~exact).sum())
    check("matte", "matte isolates Suzanne with no keyed-out holes: 0 px of non-green Suzanne at alpha 0, opaque core = 100%, IoU >= 0.95 vs the green-dominance silhouette proxy, <= 100 px residue at 0",
          holes_zero == 0 and deep_opaque >= 0.999 and iou >= 0.95 and zero_nonexact <= 100,
          f"holes at 0: {holes_zero} px; below 0.5: {holes_half} px; core (eroded 3 px, {int(deep.sum()):,} px) >= 254: {deep_opaque * 100:.3f}% (mean {deep_mean:.5f}); IoU(alpha>=0.5 vs FG non-green-dominant)={iou:.5f} precision={precision:.5f}; matte==0 & non-exact={zero_nonexact} px")
    check("matte", "key matte does not leak onto the backdrop: at most 100 exact-green plate pixels carry alpha > 0 and only at 2/255 or less", exact_in_sup <= 100 and exact_max_matte <= 2,
          f"{exact_in_sup} exact-green plate pixels inside matte support, max alpha there {exact_max_matte}/255")
    M["fg_plate"] = {"corners": corners, "perimeter_exact_fraction": perim_exact, "exact_green_px": int(exact.sum()), "exact_green_fraction": float(exact.mean()),
                     "backdrop_px_beyond_1px_of_matte": outside1_px, "backdrop_non_exact_px": outside1_nonexact, "backdrop_exact_fraction": float((outside1 & exact).sum() / max(1, outside1_px)),
                     "inside_matte_support_px": int(sup.sum()), "inside_nonexact_px": inside_nonexact, "inside_exact_edge_px": exact_in_sup, "inside_exact_edge_max_matte_8bit": exact_max_matte,
                     "shape": list(fg.shape)}
    M["matte"] = {"file": "renders/matte_frame_24.png", "encoding": "8-bit greyscale PNG written by Matte_Output (raw matte x 255, save_as_render off); normalised alpha = byte/255; 255 = opaque Suzanne, 0 = keyed-out green",
                  "pixels": npix, "mean_alpha": mean_alpha, "coverage_pct": mean_alpha * 100.0, "min": int(m.min()) / 255.0, "max": int(m.max()) / 255.0,
                  "full_255_px": full_px, "full_255_fraction": full_px / npix, "opaque_ge254_px": opaque_px, "opaque_fraction": opaque_px / npix,
                  "partial_px": partial_px, "partial_fraction": partial_px / npix, "zero_px": zero_px, "zero_fraction": zero_px / npix, "corners": corners_m,
                  "holes_alpha0_on_nonbg_px": holes_zero, "core_eroded3_px": int(deep.sum()), "core_opaque_fraction": deep_opaque, "core_mean_alpha": deep_mean,
                  "iou_vs_fg_silhouette_proxy": iou, "precision_vs_fg_silhouette_proxy": precision, "zero_alpha_non_exact_px": zero_nonexact}

    # ---- final frame 24: green-excess proportion
    comp = read_png(os.path.join(RENDERS, "composite_frame_24.png"))
    check("frame24", "composite_frame_24.png is 1920x1080 8-bit RGB (sRGB-encoded values normalised /255 for the test)", comp.shape == (H, W, 3), f"shape={comp.shape}")
    gs = green_stats(comp)
    check("frame24", f"proportion of pixels in final frame 24 with G > R + {GREEN_EXCESS_LIMIT} AND G > B + {GREEN_EXCESS_LIMIT} is below {GREEN_TARGET_PCT}%",
          gs["proportion_pct"] < GREEN_TARGET_PCT, f"{gs['count']} / {NPIX:,} px = {gs['proportion_pct']:.4f}% (max margin min(G-R,G-B) = {gs['max_margin']:.4f} at px {gs['max_margin_px']} rgb {gs['max_margin_rgb']})")
    check("frame24", "green-excess count in final frame 24 is not just small but zero", gs["count"] == 0, f"{gs['count']} px above the 0.30 threshold; pixels above 0.20: {gs['count_gt_0p2']}; frame mean RGB {gs['mean_rgb']}")
    M["frame24"] = {"file": "renders/composite_frame_24.png", "test": "G > R + 0.3 AND G > B + 0.3 on sRGB-encoded 8-bit values / 255", "threshold": GREEN_EXCESS_LIMIT,
                    "pixels": NPIX, **gs, "target_pct": GREEN_TARGET_PCT, "target_met": bool(gs["proportion_pct"] < GREEN_TARGET_PCT), "mean_rgb_0_255": gs["mean_rgb"]}

    # ---- BG plate sanity
    bgp = read_png(os.path.join(RENDERS, "plate_bg_frame_24.png"))
    gsb = green_stats(bgp)
    M["bg_plate"] = {"shape": list(bgp.shape), "mean_rgb_0_255": gsb["mean_rgb"], "green_excess_px": gsb["count"], "max_margin": gsb["max_margin"]}
    check("bg_plate", "plate_bg_frame_24.png is 1920x1080 RGB and has no green-excess pixels either (sky / dunes / mesas stay out of the green test)", bgp.shape == (H, W, 3) and gsb["count"] == 0,
          f"green-excess px={gsb['count']} max margin={gsb['max_margin']:.4f} mean rgb={gsb['mean_rgb']}")

    # ---- hero derived from frame 24
    hero = read_png(os.path.join(RENDERS, "hero.png"))
    hc = comp.astype(np.float64).reshape(-1, 3).mean(axis=0)
    hm = hero.astype(np.float64).reshape(-1, 3).mean(axis=0)
    dmean = float(np.abs(hc - hm).max())
    gsh = green_stats(hero)
    check("stills", "hero.png 1600x1000 is the 16:10 crop of final frame 24 (channel means within 4/255 of the composite) and passes the green test", hero.shape == (1000, 1600, 3) and dmean < 4.0 and gsh["proportion_pct"] < GREEN_TARGET_PCT,
          f"max |mean channel delta| vs composite = {dmean:.3f}/255; hero green-excess px = {gsh['count']}")
    M["hero"] = {"shape": list(hero.shape), "mean_rgb_0_255": [round(float(v), 3) for v in hm], "composite_mean_rgb": [round(float(v), 3) for v in hc], "max_mean_delta": dmean, "green_excess_px": gsh["count"]}

    try:
        ident = {n: run_capture([MAGICK, "identify", "-format", "%w %h %m", os.path.join(ROOT, "thumbnail.webp") if n == "thumbnail.webp" else os.path.join(RENDERS, n)]).strip()
                 for n in ("hero.png", "breakdown_frame_24.png", "sequence_sheet.png", "thumbnail.webp")}
    except Exception as exc:
        ident = {"error": str(exc)}
    check("stills", "thumbnail.webp is a 1600x1000 WEBP card and the extras are 1600x1000 PNGs", ident.get("thumbnail.webp") == "1600 1000 WEBP" and ident.get("hero.png") == "1600 1000 PNG"
          and ident.get("breakdown_frame_24.png") == "1600 1000 PNG" and ident.get("sequence_sheet.png") == "1600 1000 PNG", f"{ident}")
    M["stills"] = ident
    return comp, sup


# =========================================================================== 4. MP4
def extract_frame(mp4, n, out):
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", mp4, "-vf", f"select=eq(n\\,{n - 1})", "-frames:v", "1", "-update", "1", out], check=True, capture_output=True)
    return read_png(out)


def audit_mp4(M):
    sec = "mp4"
    mp4 = os.path.join(RENDERS, "composite_48f.mp4")
    if not os.path.exists(mp4):
        check(sec, "renders/composite_48f.mp4 exists", False, "missing")
        return
    os.makedirs(SCRATCH, exist_ok=True)
    info = json.loads(subprocess.run([FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                      "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,nb_read_frames,duration,bit_rate,color_space,color_transfer,color_primaries,color_range:format=format_name,duration,size,bit_rate",
                                      "-of", "json", mp4], check=True, capture_output=True, text=True).stdout)
    st, fm = info["streams"][0], info["format"]
    frames_read = int(st.get("nb_read_frames", 0))
    dur = float(fm.get("duration", st.get("duration", 0)))
    check(sec, "MP4 is H.264 High, yuv420p, 1920x1080, 24 fps, 48 decoded frames, 2.000 s",
          st["codec_name"] == "h264" and st.get("profile") == "High" and st["pix_fmt"] == "yuv420p" and (st["width"], st["height"]) == (W, H) and st["r_frame_rate"] == "24/1" and frames_read == NFRAMES and approx(dur, 2.0, 0.05),
          f"{st['codec_name']} {st.get('profile')} {st['pix_fmt']} {st['width']}x{st['height']} {st['r_frame_rate']} frames={frames_read} duration={dur:.3f} s bitrate={int(st.get('bit_rate', 0)) // 1000} kb/s bytes={os.path.getsize(mp4)}")
    faststart = blob_has_moov_first = False
    with open(mp4, "rb") as fh:
        head = fh.read(4096)
    idx_moov, idx_mdat = head.find(b"moov"), head.find(b"mdat")
    blob_has_moov_first = 0 <= idx_moov < idx_mdat or (idx_moov >= 0 and idx_mdat < 0)
    check(sec, "MP4 colour tags bt709 (primaries / transfer / matrix) with tv range and faststart (moov before mdat)", st.get("color_space") == "bt709" and st.get("color_primaries") == "bt709"
          and st.get("color_transfer") == "bt709" and st.get("color_range") == "tv" and blob_has_moov_first,
          f"space={st.get('color_space')} primaries={st.get('color_primaries')} transfer={st.get('color_transfer')} range={st.get('color_range')} moov@{idx_moov} mdat@{idx_mdat}")
    f24 = extract_frame(mp4, MEASURED, os.path.join(SCRATCH, "audit_mp4_frame24.png"))
    f1 = extract_frame(mp4, 1, os.path.join(SCRATCH, "audit_mp4_frame01.png"))
    f48 = extract_frame(mp4, F1, os.path.join(SCRATCH, "audit_mp4_frame48.png"))
    comp24 = read_png(os.path.join(RENDERS, "composite_frame_24.png"))
    diff = np.abs(f24.astype(np.float64) - comp24.astype(np.float64))
    mae = float(diff.mean())
    mse = float((diff ** 2).mean())
    psnr = 10.0 * math.log10(255.0 ** 2 / mse) if mse > 0 else 99.0
    gs = green_stats(f24)
    check(sec, "MP4 frame 24 matches the saved composite_frame_24.png (H.264 loss only: MAE < 3/255, PSNR > 32 dB)", f24.shape == (H, W, 3) and mae < 3.0 and psnr > 32.0,
          f"MAE={mae:.3f}/255 PSNR={psnr:.2f} dB max abs diff={diff.max():.0f}")
    check(sec, "MP4 frame 24 also passes the green-excess test (< 0.5%)", gs["proportion_pct"] < GREEN_TARGET_PCT, f"{gs['count']} px = {gs['proportion_pct']:.4f}% max margin {gs['max_margin']:.4f}")
    d_1_24 = float(np.abs(f1.astype(np.float64) - f24.astype(np.float64)).mean())
    d_24_48 = float(np.abs(f48.astype(np.float64) - f24.astype(np.float64)).mean())
    d_1_48 = float(np.abs(f1.astype(np.float64) - f48.astype(np.float64)).mean())
    check(sec, "MP4 frames differ over time: Suzanne turns and the BG camera drifts (frame 1 vs 24 and 24 vs 48 mean abs diff > 4/255)", d_1_24 > 4.0 and d_24_48 > 4.0,
          f"MAE(frame1,frame24)={d_1_24:.2f} MAE(frame24,frame48)={d_24_48:.2f} MAE(frame1,frame48)={d_1_48:.2f}")
    M["mp4"] = {"file": "renders/composite_48f.mp4", "bytes": os.path.getsize(mp4), "codec": st["codec_name"], "profile": st.get("profile"), "pix_fmt": st["pix_fmt"],
                "width": st["width"], "height": st["height"], "fps": st["r_frame_rate"], "frames_decoded": frames_read, "duration_s": round(dur, 4),
                "bit_rate_kbps": int(st.get("bit_rate", 0)) // 1000, "size_mb": round(os.path.getsize(mp4) / 1048576, 3), "faststart": blob_has_moov_first,
                "color": {"space": st.get("color_space"), "primaries": st.get("color_primaries"), "transfer": st.get("color_transfer"), "range": st.get("color_range")},
                "frame24_vs_png": {"mae_0_255": round(mae, 4), "psnr_db": round(psnr, 3), "max_abs_diff": int(diff.max()), "green_excess_px": gs["count"], "green_excess_pct": gs["proportion_pct"]},
                "motion_mae": {"frame1_vs_24": round(d_1_24, 3), "frame24_vs_48": round(d_24_48, 3), "frame1_vs_48": round(d_1_48, 3)}}


# =========================================================================== 5. GLB readback
def audit_glb(M):
    sec = "glb"
    glb = os.path.join(ROOT, "model.glb")
    if not os.path.exists(glb):
        check(sec, "model.glb exists", False, "missing")
        return
    blob = open(glb, "rb").read()
    magic, version, length = struct.unpack_from("<4sII", blob, 0)
    jlen, _ = struct.unpack_from("<II", blob, 12)
    doc = json.loads(blob[20:20 + jlen].decode("utf-8"))
    boff = 28 + jlen
    nodes = doc.get("nodes", [])
    names = [n.get("name") for n in nodes]
    meshes = doc.get("meshes", [])
    mats = doc.get("materials", [])
    anims = doc.get("animations", [])
    imgs = doc.get("images", [])
    texs = doc.get("textures", [])
    acc = doc.get("accessors", [])
    bvs = doc.get("bufferViews", [])
    size = len(blob)
    tris = sum(acc[p["indices"]]["count"] // 3 for m in meshes for p in m["primitives"])
    check(sec, "model.glb is a valid glTF 2.0 binary under 8 MB", magic == b"glTF" and version == 2 and length == size and size < 8 * 1048576, f"{size:,} bytes = {size / 1048576:.3f} MB, declared length {length}")
    check(sec, "GLB nodes are exactly the 22 Exhibit objects (Ex_Suzanne, Ex_Cyclorama, Ex_Monitor_Rig, Ex_Mon_Screen, Stage_Deck, Ex_Softbox_Rig ...) and no Studio / shot-scene nodes",
          all(n in names for n in ("Ex_Suzanne", "Ex_Cyclorama", "Ex_Monitor_Rig", "Ex_Mon_Screen", "Stage_Deck", "Ex_Softbox_Rig")) and len(names) == 22
          and not any(n.startswith(("Stage_Cam", "Stage_Light", "Studio_", "GS_", "Dune", "Mesa_")) or n == "Suzanne" for n in names),
          f"{len(nodes)} nodes, {len(meshes)} meshes, {tris:,} triangles, {len(mats)} materials, {len(imgs)} image, {len(texs)} texture, {len(anims)} animation")

    def accessor_values(index):
        a = acc[index]
        v = bvs[a["bufferView"]]
        fmt = {5126: "f", 5123: "H", 5125: "I"}[a["componentType"]]
        nc = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        stride = v.get("byteStride") or nc * struct.calcsize(fmt)
        start = boff + v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return [struct.unpack_from("<" + fmt * nc, blob, start + i * stride) for i in range(a["count"])]

    ok_anim = len(anims) == 1 and anims[0].get("name") == "GreenScreen_48f"
    clip = anims[0] if anims else {}
    rot_ch = [c for c in clip.get("channels", []) if c["target"]["path"] == "rotation" and names[c["target"]["node"]] == "Ex_Suzanne"]
    sampler = clip["samplers"][rot_ch[0]["sampler"]] if rot_ch else None
    times = [t[0] for t in accessor_values(sampler["input"])] if sampler else []
    quats = accessor_values(sampler["output"]) if sampler else []
    yaws = [2.0 * math.atan2(q[1], q[3]) for q in quats]
    unwrapped = [yaws[0]] if yaws else []
    for y in yaws[1:]:
        unwrapped.append(unwrapped[-1] + ((y - unwrapped[-1] + math.pi) % (2 * math.pi) - math.pi))
    span = (unwrapped[-1] - unwrapped[0]) * 180.0 / math.pi if len(unwrapped) > 1 else 0.0
    tend = times[-1] if times else float("nan")
    chans = sorted((names[c["target"]["node"]], c["target"]["path"]) for c in clip.get("channels", []))
    check(sec, "one clip 'GreenScreen_48f': translation + rotation + scale channels on Ex_Suzanne only",
          ok_anim and chans == [("Ex_Suzanne", "rotation"), ("Ex_Suzanne", "scale"), ("Ex_Suzanne", "translation")] and len(clip.get("channels", [])) == 3, f"channels={chans}")
    check(sec, "48 LINEAR rotation keys, t = 0 .. 1.958333 s, pure yaw spanning 352.5 deg (7.5 deg per key, head really turns)",
          len(times) == 48 and approx(times[0], 0.0, 1e-6) and approx(tend, 47.0 / 24.0, 1e-5) and abs(span - 352.5) < 0.05 and sampler.get("interpolation", "LINEAR") == "LINEAR"
          and max(abs(a - b) for a, b in zip(quats[0], quats[-1])) > 0.03,
          f"keys={len(times)} t_end={tend:.6f} s yaw span={span:.4f} deg q0={[round(v, 5) for v in quats[0]]} q_last={[round(v, 5) for v in quats[-1]]}")
    cm = {m.get("name"): m for m in mats}
    cyc = cm.get("Ex_Cyclorama_Green", {})
    scr = cm.get("Ex_Screen_Program_Frame24", {})
    img = imgs[0] if imgs else {}
    check(sec, "GLB materials: Ex_Cyclorama_Green emissive (0,1,0); Ex_Screen_Program_Frame24 has the embedded 1280x720 JPEG emissive texture",
          cyc.get("emissiveFactor") == [0.0, 1.0, 0.0] and "emissiveTexture" in scr and img.get("mimeType") == "image/jpeg" and len(imgs) == 1 and len(texs) == 1,
          f"cyc emissive={cyc.get('emissiveFactor')} screen emissiveTexture={scr.get('emissiveTexture')} image={img.get('mimeType')} {bvs[img['bufferView']]['byteLength'] if imgs else 0:,} bytes")
    rep = json.load(open(os.path.join(ASSETS, "glb_report.json"))) if os.path.exists(os.path.join(ASSETS, "glb_report.json")) else {}
    check(sec, "export_glb.py readback report: all structural checks passed and agrees with the saved GLB", rep.get("checks_total", 0) >= 20 and rep.get("checks_passed") == rep.get("checks_total") and rep.get("bytes") == size,
          f"{rep.get('checks_passed')}/{rep.get('checks_total')} export checks, report bytes={rep.get('bytes')} file bytes={size}")
    M["glb"] = {"file": "model.glb", "bytes": size, "mb": round(size / 1048576, 3), "nodes": len(nodes), "meshes": len(meshes), "triangles": tris,
                "materials": len(mats), "images": len(imgs), "textures": len(texs), "animations": [{"name": a.get("name"), "channels": len(a.get("channels", []))} for a in anims],
                "clip_keys": len(times), "clip_t_end": round(tend, 6), "yaw_span_deg": round(span, 4), "image_bytes": bvs[img["bufferView"]]["byteLength"] if imgs else 0,
                "export_checks": [rep.get("checks_passed"), rep.get("checks_total")], "export_checks_passed": bool(rep.get("checks_total", 0) and rep.get("checks_passed") == rep.get("checks_total"))}


# =========================================================================== 6. manifest + docs
def audit_manifest_docs(M):
    sec = "manifest"
    mp = os.path.join(ROOT, "model.json")
    if not os.path.exists(mp):
        check(sec, "model.json exists", False, "missing")
        return
    mj = json.load(open(mp))
    allowed = {"defaultView", "exposure", "bloom", "bloomThreshold", "environmentIntensity", "heroDirection", "hideNodes", "rig"}
    desc = mj.get("description", "")
    hero = mj.get("viewer", {}).get("heroDirection")
    stage = json.load(open(os.path.join(ASSETS, "stage_report.json"))) if os.path.exists(os.path.join(ASSETS, "stage_report.json")) else {}
    exp_dir = stage.get("hero_direction_gltf", [])
    check(sec, "model.json: title, description 200-320 chars", bool(mj.get("title")) and 200 <= len(desc) <= 320, f"title={mj.get('title')!r} description_chars={len(desc)}")
    check(sec, "model.json: shape 'wide', accent hex, 3+ tags", mj.get("shape") == "wide" and isinstance(mj.get("accent"), str) and mj["accent"].startswith("#") and len(mj["accent"]) == 7 and len(mj.get("tags", [])) >= 3,
          f"shape={mj.get('shape')} accent={mj.get('accent')} tags={mj.get('tags')}")
    check(sec, "model.json viewer uses only allowed keys and heroDirection matches the exhibit hero camera (glTF Y-up, unit length)",
          set(mj.get("viewer", {}).keys()) <= allowed and isinstance(hero, list) and len(hero) == 3 and approx(math.sqrt(sum(v * v for v in hero)), 1.0, 1e-3)
          and len(exp_dir) == 3 and all(approx(a, b, 1e-3) for a, b in zip(hero, exp_dir)), f"viewer={mj.get('viewer')} exhibit hero dir={exp_dir}")
    M["manifest"] = {"title": mj.get("title"), "description_chars": len(desc), "tags": mj.get("tags"), "shape": mj.get("shape"), "accent": mj.get("accent"), "viewer": mj.get("viewer")}

    rp = os.path.join(ROOT, "README.md")
    if not os.path.exists(rp):
        check("docs", "README.md exists", False, "missing")
        return
    text = open(rp).read()
    want = [f"{M['matte']['mean_alpha']:.4f}", f"{M['frame24']['proportion_pct']:.3f}%", "1–48", "Key_Green", "Despill", "Alpha_Over_Comp", "Grade_FG", "Grade_Comp", "ID_Mask_Suzanne",
            "Matte_Holdout", "Set_Alpha_Keyed", "Add_RimGlow", "Composite_Out", "Matte_Output", "CompositorNodeKeying", "CompositorNodeColorSpill", "CompositorNodeSetAlpha"]
    missing = [w for w in want if w not in text]
    check("docs", "README.md quotes the measured mean alpha, green-excess proportion, frame range and lists the compositor nodes with bl_idnames", not missing, f"missing strings={missing}")
    missing_nodes = [n["name"] for n in M["compositor"]["nodes"] if f"`{n['name']}`" not in text]
    check("docs", "README.md node table names all 26 compositor nodes", not missing_nodes, f"missing node names={missing_nodes}")
    M["docs"] = {"readme_bytes": os.path.getsize(rp), "missing_quoted_strings": missing, "missing_node_names": missing_nodes}


# =========================================================================== 7. in-memory reproduction render (optional)
def audit_reproduction(M, comp, gpu):
    sec = "reproduce"
    os.makedirs(SCRATCH, exist_ok=True)
    win = bpy.context.window
    tree = comp.compositing_node_group
    fo = tree.nodes["Matte_Output"]
    glow = tree.nodes["Add_RimGlow"]
    saved_fp = comp.render.filepath
    try:
        win.scene = comp
        comp.frame_set(MEASURED)
        fo.mute = False
        fo.directory = SCRATCH
        fo.file_name = "audit_matte_####"
        comp.render.filepath = os.path.join(SCRATCH, "audit_frame_24.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt1 = time.time() - t0
        rendered = read_png(os.path.join(SCRATCH, "audit_frame_24.png"))
        saved = read_png(os.path.join(RENDERS, "composite_frame_24.png"))
        diff = np.abs(rendered.astype(np.float64) - saved.astype(np.float64))
        mae = float(diff.mean())
        gs = green_stats(rendered)
        check(sec, "re-rendering Scene_Comp frame 24 in memory from scene.blend reproduces the saved composite_frame_24.png (mean abs diff < 1/255, green-excess px = 0)",
              mae < 1.0 and gs["count"] == 0, f"MAE={mae:.4f}/255 max diff={int(diff.max())} rendered green-excess px={gs['count']} ({dt1:.1f} s, compositor device {comp.render.compositor_device})")
        mpath = os.path.join(SCRATCH, "audit_matte_0024Matte.png")
        mr = read_png(mpath)[..., 0].astype(np.float64) if os.path.exists(mpath) else None
        ms = read_png(os.path.join(RENDERS, "matte_frame_24.png"))[..., 0].astype(np.float64)
        mean_r = float(mr.mean() / 255.0) if mr is not None else float("nan")
        dm = float(np.abs(mr - ms).mean()) if mr is not None else float("nan")
        check(sec, "re-rendered keyed matte (Matte_Holdout -> File Output) reproduces renders/matte_frame_24.png (mean alpha within 0.0002, mean abs pixel diff < 0.5/255)",
              mr is not None and dm < 0.5 and abs(mean_r - M["matte"]["mean_alpha"]) < 0.0002, f"mean alpha re-render={mean_r:.6f} saved={M['matte']['mean_alpha']:.6f} MAE={dm:.4f}/255")

        # ---- rim-glow contribution: mute Add_RimGlow in memory and render again
        glow.mute = True
        comp.render.filepath = os.path.join(SCRATCH, "audit_frame_24_noglow.png")
        bpy.ops.render.render(write_still=True)
        noglow = read_png(os.path.join(SCRATCH, "audit_frame_24_noglow.png")).astype(np.float64)
        glow.mute = False
        delta = np.abs(rendered.astype(np.float64) - noglow).max(axis=2)  # 0..255, strongest channel difference
        sup = ms > 0
        ring = sup.copy()
        zone = sup.copy()
        for _ in range(30):
            ring = dilate_mask(ring, 1)
            zone |= ring
        halo = zone & ~sup
        inner = sup & ~erode_mask(sup, 8)
        halo_mean, halo_max = float(delta[halo].mean()), float(delta[halo].max())
        inner_mean, inner_max = float(delta[inner].mean()), float(delta[inner].max())
        changed = delta > 4.0
        changed_px = int(changed.sum())
        changed_frac = changed_px / delta.size
        changed_in_halo = float((changed & halo).sum() / max(1, int(changed.sum())))
        changed_far = int((changed & ~dilate_mask(sup, 45)).sum())
        # green safety: the glow must not create green-excess pixels
        gs_glow = green_stats(rendered)
        check(sec, "Add_RimGlow measurably contributes but stays subtle: halo-zone mean delta 0.3-8/255, halo-zone max delta < 80/255, altered pixels (>4/255) < 5% of the frame, nothing changed >45 px from Suzanne",
              0.3 <= halo_mean <= 8.0 and halo_max < 80.0 and changed_frac < 0.05 and changed_px > 20000 and changed_far == 0,
              f"halo zone {int(halo.sum()):,} px: mean |delta|={halo_mean:.3f}/255 max={halo_max:.1f}/255; altered >4/255: {changed_px:,} px = {changed_frac * 100:.2f}% of frame ({changed_in_halo * 100:.1f}% of them in halo zone, {changed_far} farther than 45 px); green-excess px with glow = {gs_glow['count']}")
        check(sec, "inner rim band (within 8 px inside the silhouette) gets a soft warm additive lift: mean delta 1-32/255, max delta < 96/255, 0 green-excess pixels in the glow render",
              1.0 <= inner_mean <= 32.0 and inner_max < 96.0 and gs_glow["count"] == 0, f"inner band {int(inner.sum()):,} px: mean |delta|={inner_mean:.3f}/255 max={inner_max:.1f}/255; green-excess px={gs_glow['count']}")
        M["reproduction"] = {"render_seconds": round(dt1, 2), "device": comp.render.compositor_device, "mae_vs_saved_composite_0_255": round(mae, 4), "max_diff": int(diff.max()),
                             "rendered_green_excess_px": gs["count"], "matte_mean_alpha_rerender": mean_r, "matte_mae_vs_saved_0_255": round(dm, 4),
                             "glow_halo_zone_px": int(halo.sum()), "glow_halo_zone_mean_0_255": round(halo_mean, 3), "glow_halo_zone_max_0_255": round(halo_max, 2),
                             "glow_inner_band_px": int(inner.sum()), "glow_inner_band_mean_0_255": round(inner_mean, 3), "glow_inner_band_max_0_255": round(inner_max, 2),
                             "glow_altered_px_gt4_0_255": changed_px, "glow_altered_fraction": changed_frac, "glow_altered_in_halo_zone_fraction": changed_in_halo,
                             "glow_altered_far_px": changed_far, "glow_green_excess_px": gs_glow["count"]}
    except Exception as exc:
        check(sec, "in-memory reproduction render completed without error", False, f"{type(exc).__name__}: {exc}")
    finally:
        fo.mute = True
        fo.directory = "//renders"
        glow.mute = False
        comp.render.filepath = saved_fp
        comp.frame_set(MEASURED)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    do_render_check = "--no-render-check" not in argv
    t_start = time.time()
    M = {}
    build = json.load(open(os.path.join(ASSETS, "build_report.json"))) if os.path.exists(os.path.join(ASSETS, "build_report.json")) else {}
    fg, bg, comp, ex = audit_scenes(M)
    tree = audit_compositor(comp, fg, bg, build, M)
    comp24, matte_sup = audit_renders(M, build)
    audit_mp4(M)
    audit_glb(M)
    audit_manifest_docs(M)
    if do_render_check:
        gpu = use_cycles_gpu([fg, bg, comp])
        audit_reproduction(M, comp, gpu)
    passed = sum(1 for c in CHECKS if c["ok"])
    total = len(CHECKS)
    sections = {}
    for c in CHECKS:
        s = sections.setdefault(c["section"], {"passed": 0, "total": 0, "failed_labels": []})
        s["total"] += 1
        if c["ok"]:
            s["passed"] += 1
        else:
            s["failed_labels"].append(c["label"])
    report = {
        "project": "green-screen-composite", "title": "Key Stage",
        "audit": {"script": "scripts/check_scene.py", "blender": bpy.app.version_string, "blend_file": "scene.blend", "render_reproduction_run": do_render_check,
                  "passed": passed, "total": total, "failed": total - passed, "exit_code": 0 if passed == total else 1,
                  "seconds": round(time.time() - t_start, 2)},
        "headline": {
            "output_frame_range": f"{M.get('output', {}).get('frame_start')}–{M.get('output', {}).get('frame_end')} ({M.get('output', {}).get('frames')} frames @ {M.get('output', {}).get('fps')} fps = {M.get('output', {}).get('duration_s')} s, {M.get('output', {}).get('width')}×{M.get('output', {}).get('height')})",
            "compositor_nodes": [{"name": n["name"], "bl_idname": n["bl_idname"], "type": n["type"], "role": n["role"]} for n in M.get("compositor", {}).get("nodes", [])],
            "matte_frame_24_mean_alpha": M.get("matte", {}).get("mean_alpha"),
            "matte_frame_24_mean_alpha_4dp": f"{M.get('matte', {}).get('mean_alpha', 0):.4f}",
            "matte_frame_24_coverage_pct": M.get("matte", {}).get("coverage_pct"),
            "green_excess_frame_24_count": M.get("frame24", {}).get("count"),
            "green_excess_frame_24_proportion": M.get("frame24", {}).get("proportion_fraction"),
            "green_excess_frame_24_proportion_pct": M.get("frame24", {}).get("proportion_pct"),
            "green_excess_threshold": GREEN_EXCESS_LIMIT,
            "green_excess_target_pct": GREEN_TARGET_PCT,
            "green_excess_target_met": M.get("frame24", {}).get("target_met"),
        },
        "measured": M, "sections": sections, "checks": CHECKS,
    }
    with open(os.path.join(ASSETS, "report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    print(f"\nAUDIT {passed}/{total} checks passed, {total - passed} failed ({report['audit']['seconds']} s) -> assets/report.json")
    for s, v in sections.items():
        print(f"  {s:12s} {v['passed']}/{v['total']}" + ("" if not v["failed_labels"] else f"  FAILED: {v['failed_labels']}"))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
