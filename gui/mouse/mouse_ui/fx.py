"""fx: stateless, deterministic helpers for the mouse control app.

Pure functions of position + time + parameters. Nothing here touches Qt, the
clock or the filesystem, so every function can be unit-tested headless and the
widgets that call them stay trivially reproducible (same inputs -> same pixels).

Sections: scalar/easing · colour · gauge geometry · light/dash effects ·
          DPI scale · battery · wheel inertia · button-map safety · formatting
"""

from __future__ import annotations

import math

# ═════════════════════════════ scalar + easing ═════════════════════════════


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def remap(x, a0, a1, b0, b1, clip=True):
    if a1 == a0:
        return b0
    t = (x - a0) / (a1 - a0)
    if clip:
        t = clamp(t, 0.0, 1.0)
    return b0 + (b1 - b0) * t


def smoothstep(e0, e1, x):
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def out_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


def in_out_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2




# ═════════════════════════════ colour (hex strings) ═════════════════════════════


def hex_rgb(h: str):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(r, g, b) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        int(clamp(round(r), 0, 255)), int(clamp(round(g), 0, 255)), int(clamp(round(b), 0, 255)))


def mix_hex(a: str, b: str, t: float) -> str:
    t = clamp(t, 0.0, 1.0)
    ra, ga, ba = hex_rgb(a)
    rb, gb, bb = hex_rgb(b)
    return rgb_hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t)






def ramp_hex(t: float, stops) -> str:
    """Piecewise colour ramp. stops: [(pos 0..1, '#rrggbb'), ...] ascending."""
    t = clamp(t, 0.0, 1.0)
    if t <= stops[0][0]:
        return stops[0][1]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return mix_hex(c0, c1, (t - p0) / (p1 - p0) if p1 != p0 else 1.0)
    return stops[-1][1]


# ═════════════════════════════ gauge geometry ═════════════════════════════
# 270° gauge: starts lower-left (225°), sweeps clockwise to lower-right (-45°).
# Angles are "math" angles in degrees: 0° = 3 o'clock, counter-clockwise positive.

ARC_START_DEG = 225.0
ARC_SWEEP_DEG = 270.0


def arc_angle(frac: float) -> float:
    return ARC_START_DEG - ARC_SWEEP_DEG * clamp(frac, 0.0, 1.0)


def polar(cx, cy, r, deg):
    rad = math.radians(deg)
    return cx + r * math.cos(rad), cy - r * math.sin(rad)


def frac_from_xy(cx, cy, x, y) -> float:
    """Inverse of arc_angle for a point; points in the dead gap snap to the nearer end."""
    ang = math.degrees(math.atan2(cy - y, x - cx))
    d = (ARC_START_DEG - ang) % 360.0
    if d <= ARC_SWEEP_DEG:
        return d / ARC_SWEEP_DEG
    return 1.0 if d < ARC_SWEEP_DEG + (360.0 - ARC_SWEEP_DEG) / 2.0 else 0.0




def tick_specs(n_minor=20, major_every=5):
    """[(frac, is_major)] for n_minor+1 ticks."""
    return [(i / n_minor, i % major_every == 0) for i in range(n_minor + 1)]








# ═════════════════════════════ light + dash effects ═════════════════════════════


def ripple(x_norm: float, t: float, spread: float = 0.55) -> float:
    """Wave front 0->1 travelling in +x: x_norm=0 switches first. t in 0..1."""
    e0 = clamp(x_norm, 0.0, 1.0) * spread
    return smoothstep(e0, e0 + (1.0 - spread), t)


def sweep_dash(perimeter: float, pen_w: float, t: float, seg_frac: float = 0.24):
    """(pattern, offset) for a QPen so ONE bright segment travels once around a
    closed path of length `perimeter` as t goes 0 -> 1 (pattern/offset are in
    pen-width units, as Qt wants them)."""
    seg = perimeter * seg_frac
    start = clamp(t, 0.0, 1.0) * (perimeter + seg) - seg
    return [seg / pen_w, (perimeter * 2.0) / pen_w], -start / pen_w


def pulse(t: float) -> float:
    """One-shot glow envelope: 0 -> 1 -> 0 over t in 0..1 (peaks at 0.25)."""
    t = clamp(t, 0.0, 1.0)
    return smoothstep(0.0, 0.25, t) * (1.0 - smoothstep(0.25, 1.0, t))


# ═════════════════════════════ DPI scale ═════════════════════════════
# Sensitivity is perceived logarithmically: 800 -> 1600 feels like 6400 -> 12800.
# A log scale gives every common preset the same visual weight on the dial.

DPI_MIN = 100
DPI_MAX = 32000
DPI_STEP = 50
DPI_TICKS = (200, 400, 800, 1600, 3200, 6400, 12800, 25600)


def dpi_to_frac(dpi: float, lo: int = DPI_MIN, hi: int = DPI_MAX) -> float:
    dpi = clamp(float(dpi), lo, hi)
    return math.log(dpi / lo) / math.log(hi / lo)


def frac_to_dpi(frac: float, lo: int = DPI_MIN, hi: int = DPI_MAX) -> float:
    return lo * (hi / lo) ** clamp(frac, 0.0, 1.0)


def snap_dpi(v: float, step: int = DPI_STEP, lo: int = DPI_MIN, hi: int = DPI_MAX) -> int:
    return int(clamp(round(v / step) * step, lo, hi))


def step_dpi(dpi: int, direction: int, step: int = DPI_STEP, lo: int = DPI_MIN, hi: int = DPI_MAX) -> int:
    """One stepper click. Steps grow with the value so 25600 is reachable
    without 500 clicks: fine (50) below 3200, 100 below 12800, 200 above."""
    mag = step if dpi < 3200 else (2 * step if dpi < 12800 else 4 * step)
    if direction < 0 and dpi <= 3200 < dpi + mag:
        mag = step
    return snap_dpi(dpi + direction * mag, step, lo, hi)


def dpi_heat(dpi: float, lo: int = DPI_MIN, hi: int = DPI_MAX) -> float:
    """0..1 intensity used to scale glow on the mouse's DPI hotzone."""
    return smoothstep(0.0, 1.0, dpi_to_frac(dpi, lo, hi) * 0.85 + 0.15)


def nearest_preset(dpi: int, presets) -> int | None:
    """Index of the preset equal to `dpi`, else None (custom value)."""
    for i, v in enumerate(presets):
        if int(v) == int(dpi):
            return i
    return None


# ═════════════════════════════ battery ═════════════════════════════

BATT_WARN = 30
BATT_BAD = 15


def battery_state(pct: float, charging: bool) -> str:
    """'ok' | 'warn' | 'bad' | 'charging'. Colour means something only when low."""
    if charging:
        return "charging"
    if pct <= BATT_BAD:
        return "bad"
    if pct <= BATT_WARN:
        return "warn"
    return "ok"


# ═════════════════════════════ wheel inertia ═════════════════════════════


def wheel_step(angle: float, vel: float, dt: float, friction: float = 7.5):
    """Critically-damped-ish spin: angle (deg) advances by vel, vel decays
    exponentially. Returns (angle, vel); vel snaps to 0 below 1 deg/s."""
    vel *= math.exp(-friction * dt)
    if abs(vel) < 1.0:
        vel = 0.0
    return (angle + vel * dt) % 360.0, vel


# ═════════════════════════════ button-map safety ═════════════════════════════
# The GUI writes a button map only after an explicit confirmation, never an
# empty one, and never one that differs from the daemon's map in shape.


def map_is_writable(new_map) -> tuple[bool, str]:
    if new_map is None or len(new_map) == 0:
        return False, "Refusing to write an empty button map."
    if all(v in (None, "", 0) for v in _flat_values(new_map)):
        return False, "Refusing to write a map with every button unassigned."
    return True, ""


def _flat_values(m):
    if isinstance(m, dict):
        return list(m.values())
    return [x[-1] if isinstance(x, (list, tuple)) and x else x for x in m]


def diff_map(old: dict, new: dict):
    """[(key, old_value, new_value)] for keys whose value changed."""
    keys = list(old) + [k for k in new if k not in old]
    return [(k, old.get(k), new.get(k)) for k in keys if old.get(k) != new.get(k)]


# ═════════════════════════════ formatting ═════════════════════════════


def fmt_dpi(v) -> str:
    return f"{int(round(v))}"


def fmt_pct(v) -> str:
    return f"{int(round(v))}%"


def fmt_hours(minutes) -> str:
    if minutes is None:
        return "—"
    m = int(minutes)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"
