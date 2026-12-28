"""fx: stateless, deterministic helpers for the headset control app.

Pure functions of position + time + parameters. Nothing here touches Qt, the
clock or the filesystem, so every function can be unit-tested headless and the
widgets that call them stay reproducible (same inputs -> same pixels).
"""

from __future__ import annotations

import colorsys
import math
import re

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


def pulse(t: float) -> float:
    """0 -> 1 -> 0 envelope over t in 0..1 (one-shot halos)."""
    t = clamp(t, 0.0, 1.0)
    return math.sin(t * math.pi) ** 1.4


def breath(t: float, period: float = 6.0) -> float:
    """Slow 0..1 breathing curve; lingers near both ends like an inhale/exhale."""
    x = 0.5 - 0.5 * math.cos(2.0 * math.pi * (t % period) / period)
    return x * x * (3.0 - 2.0 * x)


# ═════════════════════════════ colour ═════════════════════════════

_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def normalize_hex(s) -> str | None:
    """'#abc' / 'ABC' / '#AABBCC' -> '#aabbcc'; anything else -> None."""
    if not isinstance(s, str):
        return None
    m = _HEX.match(s.strip())
    if not m:
        return None
    h = m.group(1).lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h


def hex_rgb(h: str):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(r, g, b) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        int(clamp(round(r), 0, 255)), int(clamp(round(g), 0, 255)), int(clamp(round(b), 0, 255)))


def hex_hsv(h: str):
    """('#rrggbb') -> (hue 0..360, sat 0..1, val 0..1)."""
    r, g, b = hex_rgb(h)
    hh, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return hh * 360.0, s, v


def hsv_hex(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb((h % 360.0) / 360.0, clamp(s, 0.0, 1.0), clamp(v, 0.0, 1.0))
    return rgb_hex(r * 255, g * 255, b * 255)


def hue_lerp(a: float, b: float, t: float) -> float:
    """Interpolate hue degrees along the shortest arc."""
    d = ((b - a + 180.0) % 360.0) - 180.0
    return (a + d * t) % 360.0


def mix_hex(a: str, b: str, t: float) -> str:
    t = clamp(t, 0.0, 1.0)
    ra, ga, ba = hex_rgb(a)
    rb, gb, bb = hex_rgb(b)
    return rgb_hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t)


def luminance(h: str) -> float:
    r, g, b = (c / 255.0 for c in hex_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ui_tint(h: str, floor: float = 0.55) -> str:
    """The Chroma colour as a UI edge light: never darker than `floor` value, so a
    near-black lighting choice still leaves a visible (dim) edge."""
    hh, s, v = hex_hsv(h)
    return hsv_hex(hh, s, max(v, floor)) if s > 0.08 else mix_hex(h, "#9aa5a0", 0.45)


# ═════════════════════════════ battery ═════════════════════════════


def battery_state(pct, charging) -> str:
    """'unknown' | 'charging' | 'low' | 'warn' | 'ok' for ring colour and copy."""
    if pct is None:
        return "unknown"
    if charging:
        return "charging"
    if pct <= 15:
        return "low"
    if pct <= 30:
        return "warn"
    return "ok"


# ═════════════════════════════ ladder meter ═════════════════════════════


def ladder_fill(frac: float, n: int):
    """Per-segment lit amount (0..1) for an n-segment ladder at `frac` (0..1)."""
    x = clamp(frac, 0.0, 1.0) * n
    return [clamp(x - i, 0.0, 1.0) for i in range(n)]


# ═════════════════════════════ EQ glyphs ═════════════════════════════
# Illustrative shapes for the tile glyphs only. The headset applies its own tuning;
# these are NOT measured responses and are never labelled in dB.

# Tile order follows the earcup button's physical cycle (music → custom → game
# → movie → music), so the selection highlight walks the grid in visual order.
EQ_MODES = ("music", "custom", "game", "movie")
EQ_LABELS = {"game": "Game", "music": "Music", "movie": "Movie", "custom": "Custom"}
EQ_BLURB = {
    "game": "Clarity and presence",
    "music": "Full, even balance",
    "movie": "Weight and room",
    "custom": "Your own curve",
}
EQ_CURVES = {
    "game":   (0.34, 0.38, 0.46, 0.58, 0.74, 0.90, 0.82, 0.92, 0.70),
    "music":  (0.82, 0.70, 0.52, 0.40, 0.44, 0.56, 0.66, 0.80, 0.88),
    "movie":  (0.94, 0.90, 0.76, 0.56, 0.44, 0.48, 0.58, 0.52, 0.42),
    "custom": (0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.50, 0.50),
}


def eq_curve(mode: str):
    return EQ_CURVES.get(mode, EQ_CURVES["custom"])


# ═════════════════════════════ formatting ═════════════════════════════


def fmt_pct(v) -> str:
    return "—" if v is None else f"{int(round(v))}%"
