"""Build the procedural broadcast countdown sequence in Blender's Video Sequence Editor.

Run:  Blender -b --factory-startup --python scripts/build_broadcast_countdown.py

Creates scene.blend from factory startup: a 1920x1080, 30 fps, 360-frame (12.0 s)
VSE timeline assembled only from generated colour strips, text strips, a black
fade strip with a keyed alpha curve and generated WAV sound strips. Every
countdown number 10..1 owns 30 frames and pops from 130% to 100% over its first
six frames on a SINE ease-out curve; LAUNCH owns frames 301-360. The last six
frames (355-360) fade to black.

Blender 5.x note: the legacy Transform effect strip no longer exists (it is not
in new_effect's type enum in 5.3); strip transforms are keyframed natively on
each strip instead, and the fade is a black COLOR effect strip whose blend_alpha
is keyed. Sound strips are real SOUND effect strips.
"""
import json
import os
import sys

sys.dont_write_bytecode = True
import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
ASSETS = os.path.join(ROOT, "assets")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import generate_audio  # noqa: E402

BLEND_PATH = os.path.join(ROOT, "scene.blend")
REPORT_PATH = os.path.join(ASSETS, "sequence_report.json")

# --------------------------------------------------------------------------- timeline
RES_X, RES_Y = 1920, 1080
FPS = 30
FRAME_START, FRAME_END = 1, 360
TOTAL_FRAMES = FRAME_END - FRAME_START + 1  # 360 -> 12.0 s

COUNTDOWN_FIRST = 10
NUMBER_FRAMES = 30
TITLE_TEXT = "LAUNCH"
TITLE_FRAMES = 60
TITLE_START = FRAME_START + COUNTDOWN_FIRST * NUMBER_FRAMES  # 301

POP_FRAMES = 6                # frames start..start+5 are the scaled window
POP_SCALE_FROM = 1.30
POP_SCALE_TO = 1.00
POP_INTERPOLATION = "SINE"
POP_EASING = "EASE_OUT"

FADE_FRAMES = 6
FADE_START = FRAME_END - FADE_FRAMES + 1  # 355
FADE_ALPHA_ZERO_KEY = FADE_START - 1      # 354: 0.0 -> frame 355 is 1/6 dark
FADE_ALPHA_ONE_KEY = FRAME_END            # 360: 1.0 fully black
FADE_END = FRAME_END

# --------------------------------------------------------------------------- palette (display sRGB)
INK = "#050D1A"
STAGE = "#081526"
RULE = "#18324E"
RAIL = "#1F3F60"
TRACK_OFF = "#17304C"
AMBER = "#FF6B1A"
CREAM = "#F5F0E6"
STEEL = "#819EBC"
BLACK = "#000000"

# --------------------------------------------------------------------------- fonts
FONT_DISPLAY = "BarlowCondensed-ExtraBold.ttf"
FONT_MONO_MEDIUM = "IBMPlexMono-Medium.ttf"
FONT_MONO_SEMIBOLD = "IBMPlexMono-SemiBold.ttf"

# --------------------------------------------------------------------------- channels
CH_BG = 1
CH_STAGE = 2
CH_RULE_TOP = 3
CH_RULE_BOTTOM = 4
CH_RAIL_L = 5
CH_RAIL_R = 6
CH_TALLY_HALO = 8
CH_TALLY_PIP = 9
CH_TRACK_BASE = list(range(11, 23))   # 12 dim segments, one channel each
CH_TRACK_LIT = list(range(23, 35))    # 12 lit overlays, one channel each
CH_STATUS = 41                        # ON AIR (1-300) then LIFTOFF (301-360)
CH_HEADER_CENTRE = 42
CH_HEADER_FEED = 43
CH_FOOT_START = 44
CH_FOOT_END = 45
CH_HERO = 50                          # NUM_10 .. NUM_01, TITLE_LAUNCH
CH_FADE = 60                          # black fade strip above every graphic
CH_AUDIO_BEEP = list(range(101, 111))
CH_AUDIO_TONE = 111

# --------------------------------------------------------------------------- layout (pixels, top-left origin)
STAGE_TOP, STAGE_BOTTOM = 150, 930
RULE_H = 2
RAIL_X_LEFT, RAIL_X_RIGHT = 64, 1856
RAIL_W = 2
RAIL_TOP, RAIL_BOTTOM = 178, 902

HEADER_CY = 75
STATUS_PIP_CX, STATUS_PIP_CY = 106, HEADER_CY
STATUS_PIP_SIZE = 18
STATUS_HALO_SIZE = 34
STATUS_TEXT_X = 138

FOOTER_TRACK_N = 12
TRACK_SEG_W, TRACK_SEG_H, TRACK_GAP = 96, 10, 12
TRACK_TOTAL_W = FOOTER_TRACK_N * TRACK_SEG_W + (FOOTER_TRACK_N - 1) * TRACK_GAP  # 1284
TRACK_X0 = (RES_X - TRACK_TOTAL_W) // 2  # 318
TRACK_Y0 = 966
FOOT_CAPTION_CY = 1024

HERO_FONT_SIZE = 800
TITLE_FONT_SIZE = 580
# The VSE centres the text line box on `location`; lining figures and capitals
# sit slightly below that box, so the anchor is nudged by these measured offsets
# to put the visual ink bounds on the frame centre (header) and caption centres.
HERO_BASELINE_RAISE = 40.4
TITLE_BASELINE_RAISE = 28.5
HEADER_BASELINE_DROP = 0.7
FOOTER_BASELINE_DROP = 1.5

# Optical centring: Barlow Condensed's side bearings and round/pointed overshoots
# leave each numeral's ink bounds a few pixels off the frame centre, so each
# strip gets a measured sub-9 px nudge that puts its settled ink bbox on (960, 540).
HERO_INK_NUDGE = {
    "10": (6.5, 0.0), "9": (4.5, 1.0), "8": (-0.5, 3.0), "7": (0.5, 0.0), "6": (-1.5, 1.0),
    "5": (-1.5, -2.5), "4": (0.0, 0.5), "3": (2.5, -2.0), "2": (-2.0, 3.5), "1": (7.5, 0.5),
    TITLE_TEXT: (0.5, 0.5),
}

HEADER_CENTRE_TEXT = "L A U N C H   C O N T R O L"
HEADER_CENTRE_PLAIN = "LAUNCH CONTROL"
HEADER_FEED_TEXT = "FEED 01  //  30 FPS"
FOOT_START_TEXT = "00:00"
FOOT_END_TEXT = "00:12"
STATUS_ONAIR_TEXT = "ON AIR"
STATUS_LIFTOFF_TEXT = "LIFTOFF"


def rgb(hex_colour, alpha=1.0):
    value = hex_colour.lstrip("#")
    return (int(value[0:2], 16) / 255.0, int(value[2:4], 16) / 255.0, int(value[4:6], 16) / 255.0, alpha)


def number_start(index):
    """Frame on which the (index+1)-th countdown number appears (index 0 -> '10')."""
    return FRAME_START + index * NUMBER_FRAMES


def number_text(index):
    return str(COUNTDOWN_FIRST - index)


def plain(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "to_list"):
        return [plain(item) for item in value.to_list()]
    if hasattr(value, "__iter__"):
        return [plain(item) for item in value]
    return str(value)


def tag(strip, role, **extra):
    strip["role"] = role
    for key, value in extra.items():
        strip[key] = value


def colour_strip(editor, name, channel, start, end_inclusive, hex_colour, role, **extra):
    strip = editor.strips.new_effect(name=name, type="COLOR", channel=channel, frame_start=start, length=end_inclusive - start + 1)
    strip.color = rgb(hex_colour)[:3]
    strip.blend_type = "ALPHA_OVER"
    strip.blend_alpha = 1.0
    tag(strip, role, start_frame=start, end_frame=end_inclusive, colour=hex_colour.upper(), **extra)
    return strip


def place_rect(strip, x, y, width, height, rotation=0.0, alpha=1.0):
    """Position a full-frame colour strip as a pixel-exact rectangle (top-left origin)."""
    cx = x + width / 2.0
    cy = y + height / 2.0
    strip.transform.scale_x = width / RES_X
    strip.transform.scale_y = height / RES_Y
    strip.transform.offset_x = cx - RES_X / 2.0
    strip.transform.offset_y = RES_Y / 2.0 - cy
    strip.transform.origin = (0.5, 0.5)
    strip.transform.rotation = rotation
    strip.blend_alpha = alpha
    strip["rect_px"] = [int(x), int(y), int(width), int(height)]
    return strip


def bar_strip(editor, name, channel, start, end_inclusive, hex_colour, rect, role, alpha=1.0, rotation=0.0, **extra):
    strip = colour_strip(editor, name, channel, start, end_inclusive, hex_colour, role, **extra)
    place_rect(strip, rect[0], rect[1], rect[2], rect[3], rotation=rotation, alpha=alpha)
    return strip


def text_strip(editor, name, channel, start, end_inclusive, text, font, font_size, hex_colour, x_px, y_px,
               anchor_x="CENTER", role="label", alpha=1.0, **extra):
    strip = editor.strips.new_effect(name=name, type="TEXT", channel=channel, frame_start=start, length=end_inclusive - start + 1)
    strip.text = text
    strip.font = font
    strip.font_size = font_size
    strip.color = rgb(hex_colour, alpha)
    strip.anchor_x = anchor_x
    strip.anchor_y = "CENTER"
    strip.alignment_x = anchor_x
    strip.wrap_width = 1.0
    strip.location = (x_px / RES_X, 1.0 - y_px / RES_Y)
    strip.blend_type = "ALPHA_OVER"
    strip.blend_alpha = 1.0
    strip.use_shadow = False
    strip.use_outline = False
    strip.use_box = False
    tag(strip, role, start_frame=start, end_frame=end_inclusive, text=text, font_size=font_size,
        colour=hex_colour.upper(), anchor_x=anchor_x, anchor_px=[x_px, y_px], **extra)
    return strip


def key_strip_property(strip, prop, frame, value):
    owner, attr = strip, prop
    if "." in prop:
        owner_name, attr = prop.split(".", 1)
        owner = getattr(strip, owner_name)
    setattr(owner, attr, value)
    ok = owner.keyframe_insert(attr, frame=frame)
    if not ok:
        raise RuntimeError(f"could not key {strip.name}.{prop} at frame {frame}")


def scene_fcurves(scene):
    action = scene.animation_data.action if scene.animation_data else None
    if action is None:
        return []
    curves = []
    for layer in action.layers:
        for strip in layer.strips:
            for slot in action.slots:
                bag = strip.channelbag(slot)
                if bag is not None:
                    curves.extend(list(bag.fcurves))
    return curves


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "BroadcastCountdown"
    return scene


def configure_scene(scene):
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    render = scene.render
    render.resolution_x = RES_X
    render.resolution_y = RES_Y
    render.resolution_percentage = 100
    render.pixel_aspect_x = 1.0
    render.pixel_aspect_y = 1.0
    render.fps = FPS
    render.fps_base = 1.0
    render.use_sequencer = True
    render.use_compositing = False
    render.use_motion_blur = False
    render.film_transparent = False
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    render.image_settings.compression = 40
    render.use_file_extension = True
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.frame_step = 1
    scene.frame_current = FRAME_START
    scene.use_preview_range = False
    try:
        scene.sequencer_colorspace_settings.name = "sRGB"
    except Exception as exc:  # pragma: no cover - property set is best effort
        print("sequencer colours space:", exc)


def load_fonts():
    fonts = {}
    for key, filename in (("display", FONT_DISPLAY), ("mono_medium", FONT_MONO_MEDIUM), ("mono_semibold", FONT_MONO_SEMIBOLD)):
        path = os.path.join(ASSETS, "fonts", filename)
        if not os.path.exists(path):
            raise SystemExit(f"missing font {path}")
        font = bpy.data.fonts.load(path, check_existing=False)
        font.name = key
        try:
            font.pack()
            font.filepath = "//assets/fonts/" + filename
        except Exception as exc:  # pragma: no cover
            print("font pack note:", exc)
        fonts[key] = font
    return fonts


def build_sequence(scene, fonts, audio_report):
    editor = scene.sequence_editor_create()
    strips = editor.strips

    # ---------------------------------------------------------------- background stack
    bar_strip(editor, "BG_INK", CH_BG, FRAME_START, FRAME_END, INK, (0, 0, RES_X, RES_Y), "background")
    bar_strip(editor, "STAGE_BAND", CH_STAGE, FRAME_START, FRAME_END, STAGE,
              (0, STAGE_TOP, RES_X, STAGE_BOTTOM - STAGE_TOP), "stage_band")
    bar_strip(editor, "RULE_TOP", CH_RULE_TOP, FRAME_START, FRAME_END, RULE,
              (0, STAGE_TOP, RES_X, RULE_H), "hairline", edge="stage_top")
    bar_strip(editor, "RULE_BOTTOM", CH_RULE_BOTTOM, FRAME_START, FRAME_END, RULE,
              (0, STAGE_BOTTOM - RULE_H, RES_X, RULE_H), "hairline", edge="stage_bottom")
    bar_strip(editor, "RAIL_LEFT", CH_RAIL_L, FRAME_START, FRAME_END, RAIL,
              (RAIL_X_LEFT, RAIL_TOP, RAIL_W, RAIL_BOTTOM - RAIL_TOP), "stage_rail", edge="left")
    bar_strip(editor, "RAIL_RIGHT", CH_RAIL_R, FRAME_START, FRAME_END, RAIL,
              (RAIL_X_RIGHT - RAIL_W, RAIL_TOP, RAIL_W, RAIL_BOTTOM - RAIL_TOP), "stage_rail", edge="right")

    # ---------------------------------------------------------------- on-air tally pip (diamond) + halo
    halo = bar_strip(editor, "TALLY_HALO", CH_TALLY_HALO, FRAME_START, FRAME_END, AMBER,
                     (STATUS_PIP_CX - STATUS_HALO_SIZE // 2, STATUS_PIP_CY - STATUS_HALO_SIZE // 2, STATUS_HALO_SIZE, STATUS_HALO_SIZE),
                     "tally_halo", alpha=0.18, rotation=0.7853981633974483)
    pip = bar_strip(editor, "TALLY_PIP", CH_TALLY_PIP, FRAME_START, FRAME_END, AMBER,
                    (STATUS_PIP_CX - STATUS_PIP_SIZE // 2, STATUS_PIP_CY - STATUS_PIP_SIZE // 2, STATUS_PIP_SIZE, STATUS_PIP_SIZE),
                    "tally_pip", rotation=0.7853981633974483)
    del halo, pip

    # ---------------------------------------------------------------- header + footer typography
    mono_m, mono_s = fonts["mono_medium"], fonts["mono_semibold"]
    header_y = HEADER_CY + HEADER_BASELINE_DROP
    text_strip(editor, "STATUS_ONAIR", CH_STATUS, FRAME_START, TITLE_START - 1, STATUS_ONAIR_TEXT, mono_s, 28, CREAM,
               STATUS_TEXT_X, header_y, anchor_x="LEFT", role="status", plain_text=STATUS_ONAIR_TEXT)
    text_strip(editor, "STATUS_LIFTOFF", CH_STATUS, TITLE_START, FRAME_END, STATUS_LIFTOFF_TEXT, mono_s, 28, AMBER,
               STATUS_TEXT_X, header_y, anchor_x="LEFT", role="status", plain_text=STATUS_LIFTOFF_TEXT)
    text_strip(editor, "HEADER_CENTRE", CH_HEADER_CENTRE, FRAME_START, FRAME_END, HEADER_CENTRE_TEXT, mono_m, 24, STEEL,
               RES_X // 2, header_y, anchor_x="CENTER", role="header", plain_text=HEADER_CENTRE_PLAIN)
    text_strip(editor, "HEADER_FEED", CH_HEADER_FEED, FRAME_START, FRAME_END, HEADER_FEED_TEXT, mono_m, 24, STEEL,
               RES_X - 96, header_y, anchor_x="RIGHT", role="header", plain_text="FEED 01 // 30 FPS")

    foot_y = FOOT_CAPTION_CY + FOOTER_BASELINE_DROP
    text_strip(editor, "FOOT_START", CH_FOOT_START, FRAME_START, FRAME_END, FOOT_START_TEXT, mono_m, 22, STEEL,
               TRACK_X0, foot_y, anchor_x="LEFT", role="footer", plain_text="00:00")
    text_strip(editor, "FOOT_END", CH_FOOT_END, FRAME_START, FRAME_END, FOOT_END_TEXT, mono_m, 22, STEEL,
               TRACK_X0 + TRACK_TOTAL_W, foot_y, anchor_x="RIGHT", role="footer", plain_text="00:12")

    # ---------------------------------------------------------------- segmented 12-second progress track
    for i in range(FOOTER_TRACK_N):
        x = TRACK_X0 + i * (TRACK_SEG_W + TRACK_GAP)
        bar_strip(editor, f"TRACK_BASE_{i + 1:02d}", CH_TRACK_BASE[i], FRAME_START, FRAME_END, TRACK_OFF,
                  (x, TRACK_Y0, TRACK_SEG_W, TRACK_SEG_H), "progress_track", segment=i + 1, lit_at_frame=number_start(i))
        lit_colour = AMBER if i < COUNTDOWN_FIRST else CREAM
        bar_strip(editor, f"TRACK_LIT_{i + 1:02d}", CH_TRACK_LIT[i], number_start(i), FRAME_END, lit_colour,
                  (x, TRACK_Y0, TRACK_SEG_W, TRACK_SEG_H), "progress_lit", segment=i + 1, lit_at_frame=number_start(i))

    # ---------------------------------------------------------------- countdown numbers 10..1 + LAUNCH title
    display = fonts["display"]
    hero_y = RES_Y // 2 - HERO_BASELINE_RAISE
    text_strips = []
    for index in range(COUNTDOWN_FIRST):
        start = number_start(index)
        end = start + NUMBER_FRAMES - 1
        text = number_text(index)
        nudge_x, nudge_y = HERO_INK_NUDGE[text]
        strip = text_strip(editor, f"NUM_{int(text):02d}", CH_HERO, start, end, text, display, HERO_FONT_SIZE, CREAM,
                           RES_X // 2 + nudge_x, hero_y + nudge_y, anchor_x="CENTER", role="countdown_number", value=int(text),
                           plain_text=text, window_frames=NUMBER_FRAMES, pop_frames=POP_FRAMES,
                           optical_nudge_px=[nudge_x, nudge_y])
        text_strips.append(strip)

    nudge_x, nudge_y = HERO_INK_NUDGE[TITLE_TEXT]
    title = text_strip(editor, "TITLE_LAUNCH", CH_HERO, TITLE_START, FRAME_END, TITLE_TEXT, display, TITLE_FONT_SIZE, AMBER,
                       RES_X // 2 + nudge_x, RES_Y // 2 - TITLE_BASELINE_RAISE + nudge_y, anchor_x="CENTER", role="launch_title",
                       value=TITLE_TEXT, plain_text=TITLE_TEXT, window_frames=TITLE_FRAMES, optical_nudge_px=[nudge_x, nudge_y])
    text_strips.append(title)

    # ---------------------------------------------------------------- six-frame fade to black
    fade = bar_strip(editor, "FADE_BLACK", CH_FADE, FADE_START, FADE_END, BLACK, (0, 0, RES_X, RES_Y),
                     "fade_to_black", fade_frames=FADE_FRAMES, alpha_zero_key_frame=FADE_ALPHA_ZERO_KEY,
                     alpha_one_key_frame=FADE_ALPHA_ONE_KEY)
    fade.blend_alpha = 0.0

    # ---------------------------------------------------------------- audio strips (SOUND effect strips)
    events = audio_report["events"]
    for event in events:
        wav = os.path.join(ROOT, event["file"])
        channel = CH_AUDIO_TONE if event["kind"] == "tone" else CH_AUDIO_BEEP[events.index(event)]
        sound = strips.new_sound(name=event["name"], filepath=wav, channel=channel, frame_start=event["frame_start"])
        sound.volume = 1.0
        sound.pan = 0.0
        sound.show_waveform = True
        try:
            sound.sound.pack()
            sound.sound.filepath = "//" + event["file"]
        except Exception as exc:  # pragma: no cover
            print("sound pack note:", exc)
        tag(sound, "audio_beep" if event["kind"] == "beep" else "audio_tone", start_frame=event["frame_start"],
            end_frame=sound.frame_final_end - 1, audio_file=event["file"], frequency_hz=event["frequency_hz"],
            duration_s=event["duration_s"], sample_offset=event["sample_offset"], linked_strip=None)

    # ---------------------------------------------------------------- keyframes
    pop_curves = []
    for strip in text_strips:
        if strip["role"] != "countdown_number":
            continue
        start = strip.frame_final_start
        key_strip_property(strip, "transform.scale_x", start, POP_SCALE_FROM)
        key_strip_property(strip, "transform.scale_y", start, POP_SCALE_FROM)
        key_strip_property(strip, "transform.scale_x", start + POP_FRAMES - 1, POP_SCALE_TO)
        key_strip_property(strip, "transform.scale_y", start + POP_FRAMES - 1, POP_SCALE_TO)
        strip["pop_from"] = POP_SCALE_FROM
        strip["pop_to"] = POP_SCALE_TO
        strip["pop_key_start"] = start
        strip["pop_key_end"] = start + POP_FRAMES - 1

    key_strip_property(fade, "blend_alpha", FADE_ALPHA_ZERO_KEY, 0.0)
    key_strip_property(fade, "blend_alpha", FADE_ALPHA_ONE_KEY, 1.0)

    action = scene.animation_data.action
    action.name = "BroadcastCountdown_Cues"
    for curve in scene_fcurves(scene):
        path = curve.data_path
        if path.endswith("transform.scale_x") or path.endswith("transform.scale_y"):
            for point in curve.keyframe_points:
                point.interpolation = POP_INTERPOLATION
                point.easing = POP_EASING
            pop_curves.append(curve)
        elif path.endswith(".blend_alpha"):
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
                point.easing = "AUTO"
        curve.update()
    if len(pop_curves) != 2 * COUNTDOWN_FIRST:
        raise RuntimeError(f"expected 20 pop curves, found {len(pop_curves)}")

    # ---------------------------------------------------------------- metadata + editor niceties
    scene["sequence_title"] = "Broadcast Countdown"
    scene["sequence_frames"] = TOTAL_FRAMES
    scene["sequence_fps"] = FPS
    scene["sequence_resolution"] = [RES_X, RES_Y]
    scene["sequence_pop_frames"] = POP_FRAMES
    scene["sequence_pop_scale"] = [POP_SCALE_FROM, POP_SCALE_TO]
    scene["sequence_pop_interpolation"] = f"{POP_INTERPOLATION}/{POP_EASING}"
    scene["sequence_fade_frames"] = [FADE_START, FADE_END]
    scene["sequence_audio_strips"] = len(events)
    editor.use_cache_raw = False
    editor.use_prefetch = False
    return editor


def collect_report(scene, audio_report):
    editor = scene.sequence_editor
    measured = []
    for strip in sorted(editor.strips_all, key=lambda s: (s.channel, s.frame_final_start, s.name)):
        entry = {
            "name": strip.name,
            "type": strip.type,
            "channel": strip.channel,
            "frame_start": strip.frame_final_start,
            "frame_end": strip.frame_final_end - 1,
            "frame_end_exclusive": strip.frame_final_end,
            "duration_frames": strip.frame_final_duration,
            "muted": bool(strip.mute),
            "blend_type": strip.blend_type,
            "blend_alpha": round(float(strip.blend_alpha), 6),
        }
        if strip.type == "TEXT":
            entry.update({
                "text": strip.text,
                "font": strip.font.name if strip.font else None,
                "font_size": round(float(strip.font_size), 3),
                "colour_rgba": [round(float(c), 5) for c in strip.color],
                "location": [round(float(c), 6) for c in strip.location],
                "anchor_x": strip.anchor_x,
                "anchor_y": strip.anchor_y,
                "alignment_x": strip.alignment_x,
            })
        elif strip.type == "COLOR":
            entry["colour_rgb"] = [round(float(c), 5) for c in strip.color]
            entry["transform"] = {
                "scale_x": round(float(strip.transform.scale_x), 6),
                "scale_y": round(float(strip.transform.scale_y), 6),
                "offset_x": round(float(strip.transform.offset_x), 3),
                "offset_y": round(float(strip.transform.offset_y), 3),
                "rotation": round(float(strip.transform.rotation), 6),
                "origin": [round(float(c), 4) for c in strip.transform.origin],
            }
            entry["rect_px"] = plain(strip.get("rect_px", []))
        elif strip.type == "SOUND":
            entry.update({
                "sound": strip.sound.name if strip.sound else None,
                "sound_file": strip.sound.filepath if strip.sound else None,
                "volume": round(float(strip.volume), 4),
                "sample_rate": int(strip.sound.samplerate) if strip.sound else None,
                "samples": int(strip.sound.samplenum) if (strip.sound and hasattr(strip.sound, "samplenum")) else None,
            })
        entry["meta"] = {key: plain(strip[key]) for key in strip.keys() if key not in ("_RNA_UI",)}
        measured.append(entry)

    curves = []
    for curve in scene_fcurves(scene):
        curves.append({
            "data_path": curve.data_path,
            "array_index": curve.array_index,
            "keyframes": [
                {"frame": point.co[0], "value": point.co[1], "interpolation": point.interpolation, "easing": point.easing}
                for point in curve.keyframe_points
            ],
        })

    text_entries = [e for e in measured if e["type"] == "TEXT"]
    audio_entries = [e for e in measured if e["type"] == "SOUND"]
    return {
        "title": scene["sequence_title"],
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "total_frames": TOTAL_FRAMES,
        "fps": FPS,
        "resolution": [RES_X, RES_Y],
        "duration_s": TOTAL_FRAMES / FPS,
        "strip_count": len(measured),
        "visual_strip_count": len([e for e in measured if e["type"] != "SOUND"]),
        "audio_strip_count": len(audio_entries),
        "text_strip_count": len(text_entries),
        "number_windows": [
            {"text": number_text(i), "strip": f"NUM_{int(number_text(i)):02d}",
             "start_frame": number_start(i), "end_frame": number_start(i) + NUMBER_FRAMES - 1}
            for i in range(COUNTDOWN_FIRST)
        ],
        "title_window": {"text": TITLE_TEXT, "strip": "TITLE_LAUNCH", "start_frame": TITLE_START, "end_frame": FRAME_END},
        "pop": {"frames": POP_FRAMES, "from_scale": POP_SCALE_FROM, "to_scale": POP_SCALE_TO,
                "interpolation": POP_INTERPOLATION, "easing": POP_EASING},
        "fade": {"strip": "FADE_BLACK", "start_frame": FADE_START, "end_frame": FADE_END, "frames": FADE_FRAMES,
                 "alpha_zero_key_frame": FADE_ALPHA_ZERO_KEY, "alpha_one_key_frame": FADE_ALPHA_ONE_KEY},
        "strips": measured,
        "fcurves": curves,
        "audio_events": audio_report["events"],
    }


def main():
    audio_report = generate_audio.main()
    scene = reset_scene()
    configure_scene(scene)
    fonts = load_fonts()
    build_sequence(scene, fonts, audio_report)
    report = collect_report(scene, audio_report)
    scene.frame_set(FRAME_START)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    with open(REPORT_PATH, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(f"SAVED {BLEND_PATH}")
    print(f"STRIPS {report['strip_count']} ({report['visual_strip_count']} visual, {report['audio_strip_count']} audio, {report['text_strip_count']} text)")
    print(f"TIMELINE {report['total_frames']} frames @ {report['fps']} fps = {report['duration_s']:.3f} s, {report['resolution'][0]}x{report['resolution'][1]}")
    for window in report["number_windows"]:
        print(f"  {window['strip']}: frames {window['start_frame']}-{window['end_frame']}")
    print(f"  TITLE_LAUNCH: frames {report['title_window']['start_frame']}-{report['title_window']['end_frame']}")


if __name__ == "__main__":
    main()
