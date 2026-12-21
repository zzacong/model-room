"""Hand-authored timing, heights and F-curve geometry for bouncing-ball.

Convention used everywhere in this project:
  height(f) = bottom elevation of the ball above the ground plane z = 0
            = origin_z(f) - 0.15 * scale_z(f)
The ball is an ellipsoid of revolution around object Z whose maximum radius is
0.150 m, so scale_z = 0.8 makes the half-height 0.120 m and puts the origin at
z = 0.120 m when the bottom touches the ground.  The track's top surface is the
plane z = 0.

Only arithmetic lives here: no bpy and no scene access.  The builder writes
these curves into the ball's action, the exporter samples the evaluated scene,
and the audit measures the saved F-curves without using the tables below as
measurements (they are used only as the requested targets).
"""
from __future__ import annotations

import math

FPS = 24
FPS_BASE = 1.0
FRAME_START = 1
FRAME_END = 120
FRAME_COUNT = FRAME_END - FRAME_START + 1

DIAMETER = 0.30
RADIUS = 0.15
GROUND_Z = 0.0

X_START = -2.0
X_END = 2.0
X_TRAVEL = X_END - X_START

HEIGHT_RATIO = 0.6
INITIAL_HEIGHT = 3.0

SQUASH_SCALE_Z = 0.80
STRETCH_SCALE_Z = 1.20
NEUTRAL_SCALE_Z = 1.00
CONTACT_SCALE_XY = 1.0 / math.sqrt(SQUASH_SCALE_Z)
STRETCH_SCALE_XY = 1.0 / math.sqrt(STRETCH_SCALE_Z)
CONTACT_ORIGIN_Z = RADIUS * SQUASH_SCALE_Z
STRETCH_ORIGIN_OFFSET = RADIUS * STRETCH_SCALE_Z

# Six apexes: the release point (A0) and the five rebound apexes.  Heights are
# bottom elevations and decay by exactly 0.6 per bounce.
APEX_FRAMES = [1, 33, 58, 77, 91, 102]
APEX_LABELS = ["A0", "A1", "A2", "A3", "A4", "A5"]
APEX_KINDS = ["release"] + ["bounce_apex"] * 5

# Six ground touches: the five rebound impacts C1..C5 and the final landing C6
# that starts the grounded settle.  C1..C5 are the contacts where the ball
# strikes and rebounds; C6 has no rebound.
CONTACT_FRAMES = [19, 47, 69, 85, 97, 107]
CONTACT_LABELS = ["C1", "C2", "C3", "C4", "C5", "C6"]
CONTACT_KINDS = ["rebound_contact"] * 5 + ["final_landing"]

SETTLE_END_FRAME = 111
REST_END_FRAME = 120


def x_at(frame: float) -> float:
    return X_START + X_TRAVEL * (frame - FRAME_START) / (FRAME_END - FRAME_START)


def build_apexes() -> list[dict]:
    rows = []
    previous = None
    for i, (label, kind, frame) in enumerate(zip(APEX_LABELS, APEX_KINDS, APEX_FRAMES)):
        height = INITIAL_HEIGHT * (HEIGHT_RATIO ** i)
        scale_z = 1.0 if i == 0 else STRETCH_SCALE_Z
        rows.append(
            {
                "label": label,
                "kind": kind,
                "frame": frame,
                "x_m": x_at(frame),
                "height_m": height,
                "origin_z_m": height + RADIUS * scale_z,
                "scale_z": scale_z,
                "ratio_to_previous": None if previous is None else height / previous,
            }
        )
        previous = height
    return rows


APEXES = build_apexes()


def build_contacts() -> list[dict]:
    rows = []
    for i, (label, kind, frame) in enumerate(zip(CONTACT_LABELS, CONTACT_KINDS, CONTACT_FRAMES)):
        rows.append(
            {
                "label": label,
                "kind": kind,
                "frame": frame,
                "x_m": x_at(frame),
                "bounce_index": i + 1,
                "launches_bounce": i + 1 if i < 5 else None,
                "origin_z_m": CONTACT_ORIGIN_Z,
                "scale_x": CONTACT_SCALE_XY,
                "scale_y": CONTACT_SCALE_XY,
                "scale_z": SQUASH_SCALE_Z,
                "volume_product": CONTACT_SCALE_XY * CONTACT_SCALE_XY * SQUASH_SCALE_Z,
            }
        )
    return rows


CONTACTS = build_contacts()

# Ordered motion legs.  `kind` describes the Z motion in the leg; the apex of a
# rebound leg is an interior keyframe, so rise/fall are separate Z segments.
SEGMENTS = [
    {"name": "release_fall", "from": 1, "to": 19, "frames": 18, "z_leg": "release apex A0 to contact C1"},
    {"name": "bounce_1_rise", "from": 19, "to": 33, "frames": 14, "z_leg": "contact C1 to apex A1"},
    {"name": "bounce_1_fall", "from": 33, "to": 47, "frames": 14, "z_leg": "apex A1 to contact C2"},
    {"name": "bounce_2_rise", "from": 47, "to": 58, "frames": 11, "z_leg": "contact C2 to apex A2"},
    {"name": "bounce_2_fall", "from": 58, "to": 69, "frames": 11, "z_leg": "apex A2 to contact C3"},
    {"name": "bounce_3_rise", "from": 69, "to": 77, "frames": 8, "z_leg": "contact C3 to apex A3"},
    {"name": "bounce_3_fall", "from": 77, "to": 85, "frames": 8, "z_leg": "apex A3 to contact C4"},
    {"name": "bounce_4_rise", "from": 85, "to": 91, "frames": 6, "z_leg": "contact C4 to apex A4"},
    {"name": "bounce_4_fall", "from": 91, "to": 97, "frames": 6, "z_leg": "apex A4 to contact C5"},
    {"name": "bounce_5_rise", "from": 97, "to": 102, "frames": 5, "z_leg": "contact C5 to apex A5"},
    {"name": "bounce_5_fall", "from": 102, "to": 107, "frames": 5, "z_leg": "apex A5 to contact C6"},
    {"name": "settle_recovery", "from": 107, "to": 111, "frames": 4, "z_leg": "contact C6, squash relaxes to neutral on the ground"},
    {"name": "grounded_rest", "from": 111, "to": 120, "frames": 9, "z_leg": "rest on the ground at neutral scale while X keeps its linear track"},
]

# Scale-Z keys: 0.8 squash on every ground touch, 1.2 stretch on every bounce
# apex (held for three frames) and just after launch, 1.0 neutral at the pauses.
# f15 is a neutral pass-through during the initial fall; it also keeps the
# volume product within about one percent between keys.
SZ_KEYS = [
    (1, 1.0),
    (10, 1.2),
    (15, 1.0),
    (19, 0.8),
    (26, 1.0),
    (32, 1.2),
    (33, 1.2),
    (34, 1.2),
    (40, 1.0),
    (47, 0.8),
    (53, 1.0),
    (57, 1.2),
    (58, 1.2),
    (59, 1.2),
    (63, 1.0),
    (69, 0.8),
    (73, 1.0),
    (76, 1.2),
    (77, 1.2),
    (78, 1.2),
    (81, 1.0),
    (85, 0.8),
    (88, 1.0),
    (90, 1.2),
    (91, 1.2),
    (92, 1.2),
    (94, 1.0),
    (97, 0.8),
    (100, 1.0),
    (101, 1.2),
    (102, 1.2),
    (103, 1.2),
    (104, 1.0),
    (107, 0.8),
    (111, 1.0),
    (120, 1.0),
]


def monotone_handles(keys: list[tuple[float, float]]):
    """Fritsch-Carlson / auto-clamped style slopes and explicit Bezier handles.

    Returns (handles, slopes); handles[i] = ((left_x,left_y),(right_x,right_y)).
    End keys are flat, extrema are flat, and monotone runs use the weighted
    three-point derivative limited to 3x the smaller adjacent secant so the
    cubic never overshoots its keys.  Every handle X sits one third of the way
    across its segment.
    """
    n = len(keys)
    xs = [float(k[0]) for k in keys]
    ys = [float(k[1]) for k in keys]
    slopes = [0.0] * n
    for i in range(1, n - 1):
        h0 = xs[i] - xs[i - 1]
        h1 = xs[i + 1] - xs[i]
        d0 = (ys[i] - ys[i - 1]) / h0
        d1 = (ys[i + 1] - ys[i]) / h1
        if d0 * d1 <= 0.0:
            slopes[i] = 0.0
        else:
            s = (d0 * h1 + d1 * h0) / (h0 + h1)
            limit = 3.0 * min(abs(d0), abs(d1))
            slopes[i] = math.copysign(min(abs(s), limit), s)
    handles = []
    for i, (x, y) in enumerate(zip(xs, ys)):
        dxl = (xs[i] - xs[i - 1]) / 3.0 if i > 0 else 0.0
        dxr = (xs[i + 1] - xs[i]) / 3.0 if i < n - 1 else 0.0
        handles.append(
            ((x - dxl, y - slopes[i] * dxl), (x + dxr, y + slopes[i] * dxr))
        )
    return handles, slopes


def cubic_segment_y(p0, p1, p2, p3, u: float) -> float:
    """Value of a cubic Bezier segment at parameter u with handles at thirds."""
    mt = 1.0 - u
    return (
        mt * mt * mt * p0
        + 3.0 * mt * mt * u * p1
        + 3.0 * mt * u * u * p2
        + u * u * u * p3
    )


def eval_keys(keys, handles, x: float) -> float:
    if x <= keys[0][0]:
        return float(keys[0][1])
    if x >= keys[-1][0]:
        return float(keys[-1][1])
    for i in range(len(keys) - 1):
        x0, y0 = keys[i]
        x1, y1 = keys[i + 1]
        if x0 <= x <= x1:
            u = (x - x0) / (x1 - x0)
            return cubic_segment_y(y0, handles[i][1][1], handles[i + 1][0][1], y1, u)
    raise ValueError(x)


def build_z_curve() -> dict:
    """Origin-Z keys and hand-built quadratic Bezier handles.

    Contact -> apex (rise): z(u) = z_c + (z_a - z_c) * (2u - u^2)
      handles: outgoing from contact = (c + D/3, z_c + 2/3 dz), incoming to apex = (a - D/3, z_a).
    Apex -> contact (fall): z(u) = z_a - (z_a - z_c) * u^2
      handles: outgoing from apex = (a + D/3, z_a), incoming to contact = (c - D/3, z_c + 2/3 * (z_a - z_c)).
    Every handle X lands exactly one third of the segment duration from its key,
    reproducing the quadratic exactly.  At a contact the incoming tangent points
    down at -2*dx/D_in and the outgoing tangent points up at +2*dz/D_out: a
    free-handle V with no auto smoothing.  Contacts C1..C5 rebound; C6 lands and
    stays down, its outgoing settle segment is the scale-Z relaxation scaled by
    0.15 so the bottom remains exactly on the ground.
    """
    keys: list[tuple[float, float]] = [(1, INITIAL_HEIGHT + RADIUS * NEUTRAL_SCALE_Z)]
    for c, a in zip(CONTACTS, APEXES[1:]):
        keys.append((c["frame"], c["origin_z_m"]))
        keys.append((a["frame"], a["origin_z_m"]))
    keys.append((CONTACTS[-1]["frame"], CONTACTS[-1]["origin_z_m"]))
    keys.append((SETTLE_END_FRAME, RADIUS * NEUTRAL_SCALE_Z))
    keys.append((REST_END_FRAME, RADIUS * NEUTRAL_SCALE_Z))

    sz_handles, _ = monotone_handles(SZ_KEYS)
    sz_index = {frame: i for i, (frame, _) in enumerate(SZ_KEYS)}
    apex_set = set(APEX_FRAMES)
    handles: list[list[tuple[float, float]]] = [[None, None] for _ in keys]  # type: ignore

    for i in range(len(keys) - 1):
        f0, z0 = keys[i]
        f1, z1 = keys[i + 1]
        d = float(f1 - f0)
        dz = z1 - z0
        if f1 == SETTLE_END_FRAME:
            hr = sz_handles[sz_index[f0]][1]
            hl = sz_handles[sz_index[f1]][0]
            handles[i][1] = (hr[0], hr[1] * RADIUS)
            handles[i + 1][0] = (hl[0], hl[1] * RADIUS)
        elif f0 == SETTLE_END_FRAME:
            handles[i][1] = (f0 + d / 3.0, z0)
            handles[i + 1][0] = (f1 - d / 3.0, z1)
        elif f1 in apex_set:
            handles[i][1] = (f0 + d / 3.0, z0 + 2.0 * dz / 3.0)
            handles[i + 1][0] = (f1 - d / 3.0, z1)
        elif f0 in apex_set:
            # Fall: z(u) = z0 - (z0 - z1) * u^2, so the incoming P2 at the
            # contact end is z1 + 2/3 * (z0 - z1) = z1 - 2/3 * dz.
            handles[i][1] = (f0 + d / 3.0, z0)
            handles[i + 1][0] = (f1 - d / 3.0, z1 - 2.0 * dz / 3.0)
        else:  # pragma: no cover - schedule invariant
            raise ValueError(f"unexpected Z leg {f0} -> {f1}")

    # Irrelevant outer handles, kept horizontal so the curve extrapolates flat.
    handles[0][0] = (keys[0][0] - (keys[1][0] - keys[0][0]) / 3.0, keys[0][1])
    handles[-1][1] = (keys[-1][0] + (keys[-1][0] - keys[-2][0]) / 3.0, keys[-1][1])
    return {"keys": keys, "handles": [tuple(h) for h in handles]}


def build_scale_curves() -> dict:
    sz_keys = [(float(f), float(v)) for f, v in SZ_KEYS]
    sz_handles, sz_slopes = monotone_handles(sz_keys)
    xy_keys = [(f, 1.0 / math.sqrt(v)) for f, v in sz_keys]
    xy_handles, xy_slopes = monotone_handles(xy_keys)
    return {
        "scale_z": {"keys": sz_keys, "handles": sz_handles, "slopes": sz_slopes},
        "scale_xy": {"keys": xy_keys, "handles": xy_handles, "slopes": xy_slopes},
    }


Z_CURVE = build_z_curve()
SCALE_CURVES = build_scale_curves()
XY_CURVE = SCALE_CURVES["scale_xy"]
SZ_CURVE = SCALE_CURVES["scale_z"]


def build_all_curves() -> dict:
    """Return the six hand-authored F-curves in a Blender-independent form."""
    y_keys = [(FRAME_START, 0.0), (FRAME_END, 0.0)]
    x_keys = [(FRAME_START, X_START), (FRAME_END, X_END)]
    return {
        ("location", 0): {"keys": x_keys, "interpolation": "LINEAR", "handles": None},
        ("location", 1): {"keys": y_keys, "interpolation": "LINEAR", "handles": None},
        ("location", 2): {"keys": Z_CURVE["keys"], "interpolation": "BEZIER", "handles": Z_CURVE["handles"]},
        ("scale", 0): {"keys": XY_CURVE["keys"], "interpolation": "BEZIER", "handles": XY_CURVE["handles"]},
        ("scale", 1): {"keys": XY_CURVE["keys"], "interpolation": "BEZIER", "handles": XY_CURVE["handles"]},
        ("scale", 2): {"keys": SZ_CURVE["keys"], "interpolation": "BEZIER", "handles": SZ_CURVE["handles"]},
    }


def evaluate_curve(curve: dict, x: float) -> float:
    keys = curve["keys"]
    if curve["interpolation"] == "LINEAR":
        if x <= keys[0][0]:
            return float(keys[0][1])
        if x >= keys[-1][0]:
            return float(keys[-1][1])
        for i in range(len(keys) - 1):
            x0, y0 = keys[i]
            x1, y1 = keys[i + 1]
            if x0 <= x <= x1:
                u = (x - x0) / (x1 - x0)
                return y0 + (y1 - y0) * u
        raise ValueError(x)
    return eval_keys(keys, curve["handles"], x)


def bottom_at(frame: float) -> float:
    return evaluate_curve(CURVES[("location", 2)], frame) - RADIUS * evaluate_curve(
        CURVES[("scale", 2)], frame
    )


CURVES = build_all_curves()

if __name__ == "__main__":
    for row in APEXES:
        print("APEX", row)
    for row in CONTACTS:
        print("CONTACT", row)
    print("Z keys", Z_CURVE["keys"])
    for (path, idx), curve in CURVES.items():
        print(path, idx, curve["interpolation"], len(curve["keys"]), "keys")
    for f in [1, 19, 33, 58, 77, 91, 102, 107, 111, 120]:
        print(f, "bottom", round(bottom_at(f), 8), "z", evaluate_curve(CURVES[("location", 2)], f))
