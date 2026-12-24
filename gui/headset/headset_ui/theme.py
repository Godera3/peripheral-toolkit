"""Audio Console — design tokens for the Barracuda X Chroma control app.

Every widget paints from this module: colour, type, motion, geometry. Nothing
else hard-codes a hex value. Fonts resolve at runtime from installed families
(`install(app)` once after QApplication exists), so a machine without Barlow
or JetBrains Mono falls back instead of breaking layout.

Palette rule: near-black base, ONE interface accent (Razer green) used as glow
and edge light on live or selected things. The user's Chroma colour is a second,
separate light source: it lives on the hero headset and on the few edges that
should "wear" the headset's colour. Blue appears only for Bluetooth, amber and
red only where a value means caution or danger.
"""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

# ───────────────────────── colour ─────────────────────────
BG = "#070908"
BG_DEEP = "#040605"
SURFACE = "#0a0d0c"          # sidebar, rail, status strip
CARD = "#0f1312"
CARD_TOP = "#151a19"         # top-lit gradient start
CARD_HOVER = "#1a201e"
RAISED = "#212927"
INSET = "#060908"            # recessed tracks and wells
HAIR = "#1c2321"
HAIR_STRONG = "#303b37"
GRID = "#111715"

TEXT = "#eaf0ec"
TEXT_DIM = "#8b9792"
TEXT_FAINT = "#58635e"       # decorative only (ticks, placeholders)

ACCENT = "#44d62c"           # Razer green
ACCENT_HI = "#86ff66"
ACCENT_LO = "#2a931b"
ACCENT_INK = "#041706"       # text on a filled accent surface

BLUE = "#4aa3ff"             # Bluetooth only
AMBER = "#f5b63a"
RED = "#ff5252"

# ───────────────────────── geometry ─────────────────────────
CUT_S = 5.0                  # chamfer sizes: the signature diagonal cut
CUT_M = 9.0
CUT_L = 14.0
GAP = 12
SIDEBAR_W = 168
STATUS_H = 28

# ───────────────────────── motion ─────────────────────────
DUR_FAST = 150
DUR = 200
DUR_SLOW = 250
EASE = QEasingCurve.Type.OutCubic


def easing() -> QEasingCurve:
    return QEasingCurve(EASE)


# ───────────────────────── type ─────────────────────────
_DISPLAY_CANDIDATES = (
    "Barlow Semi Condensed", "Barlow Condensed", "Roboto Condensed",
    "Fira Sans Condensed", "Archivo Narrow", "Oswald", "Liberation Sans Narrow",
    "DejaVu Sans Condensed",
)
_BODY_CANDIDATES = ("Inter", "Cantarell", "Noto Sans", "Roboto", "DejaVu Sans")
_MONO_CANDIDATES = (
    "JetBrains Mono", "Fira Code", "Fira Mono", "Source Code Pro", "Roboto Mono",
    "IBM Plex Mono", "DejaVu Sans Mono", "Liberation Mono",
)

_resolved: dict = {}

W_REG = QFont.Weight.Normal
W_MED = QFont.Weight.Medium
W_SEMI = QFont.Weight.DemiBold
W_BOLD = QFont.Weight.Bold


def _pick(candidates, fallback):
    have = set(QFontDatabase.families())
    for name in candidates:
        if name in have:
            return name
    return fallback


def init_fonts() -> dict:
    """Resolve display / body / mono families from what is installed."""
    body = _pick(_BODY_CANDIDATES, QFont().defaultFamily())
    _resolved["body"] = body
    _resolved["display"] = _pick(_DISPLAY_CANDIDATES, body)
    _resolved["mono"] = _pick(_MONO_CANDIDATES, "monospace")
    return dict(_resolved)


def family(role: str) -> str:
    if not _resolved:
        init_fonts()
    return _resolved.get(role, _resolved["body"])


def font(role: str = "body", px: float = 13, weight=None, tracking: float = 0.0) -> QFont:
    """QFont for a role ('display' | 'body' | 'mono') at a pixel size."""
    f = QFont(family(role))
    f.setPixelSize(max(1, int(round(px))))
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    if weight is not None:
        f.setWeight(weight)
    if tracking:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return f


# ───────────────────────── helpers ─────────────────────────
def qc(color, alpha: int = 255) -> QColor:
    c = QColor(color)
    c.setAlpha(int(max(0, min(255, alpha))))
    return c


def mix(a, b, t: float) -> QColor:
    """Blend two colours (hex strings or QColor), t in 0..1."""
    ca, cb = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(ca.red() + (cb.red() - ca.red()) * t),
        int(ca.green() + (cb.green() - ca.green()) * t),
        int(ca.blue() + (cb.blue() - ca.blue()) * t),
        int(ca.alpha() + (cb.alpha() - ca.alpha()) * t),
    )


STATE_COLOR = {"ok": ACCENT, "warn": AMBER, "bad": RED, "idle": TEXT_FAINT,
               "neutral": TEXT_DIM, "accent": ACCENT, "info": BLUE}


def state_color(state: str) -> str:
    return STATE_COLOR.get(state, TEXT_DIM)


def install(app) -> dict:
    """Resolve fonts, set the application font + palette. Call once."""
    fams = init_fonts()
    app.setFont(font("body", 13))
    pal = QPalette()
    for role, col in (
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, INSET), (QPalette.ColorRole.AlternateBase, CARD),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, CARD),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.ToolTipBase, RAISED),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
        (QPalette.ColorRole.HighlightedText, ACCENT_INK),
        (QPalette.ColorRole.PlaceholderText, TEXT_FAINT),
    ):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    return fams
