"""Precision Instrument — design tokens for the Logitech mouse control app.

Every widget paints from this module: colour, type, motion, geometry. Nothing
else hard-codes a hex value. Fonts resolve at runtime from installed families
(`install(app)` once after QApplication exists), so a machine without Barlow
or JetBrains Mono falls back instead of breaking layout.

Palette rule: one accent. Cyan-teal marks live and selected things; green /
amber / red appear only where a value means OK / caution / danger.
"""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

# ───────────────────────── colour ─────────────────────────
# surfaces — graphite base, lifted cards, hairline borders
BG = "#090b0e"
BG_DEEP = "#060708"
SURFACE = "#0d1014"          # sidebar, status strip
CARD = "#12161b"
CARD_TOP = "#171c22"         # top-lit gradient start
CARD_HOVER = "#1b2128"
RAISED = "#222a33"
INSET = "#0a0d10"            # recessed tracks, wells
HAIR = "#212831"
HAIR_STRONG = "#36414d"
GRID = "#161b21"

# text
TEXT = "#eef2f5"
TEXT_DIM = "#8f9aa6"
TEXT_FAINT = "#58626d"       # decorative only (ticks, placeholders)

# the accent: evolved #00d4aa, pulled toward cyan
ACCENT = "#14d8c4"
ACCENT_HI = "#62f0e0"
ACCENT_LO = "#0a8f86"
ACCENT_INK = "#04211f"       # text on a filled accent surface

# semantic — sparing
GREEN = "#3ddc84"
AMBER = "#f2b13a"
RED = "#ff5b5b"

# mouse body (matte graphite shell, brighter rim light)
BODY_HI = "#2b333c"
BODY_MID = "#1a2027"
BODY_LO = "#0f1317"
BODY_RIM = "#3b4651"

# neutrals for data that is not a status
STEEL = "#dde5ec"
STEEL_DIM = "#788694"

# ───────────────────────── geometry ─────────────────────────
RADIUS_CARD = 12
RADIUS_CTRL = 8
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

_resolved = {}

W_REG = QFont.Weight.Normal
W_MED = QFont.Weight.Medium
W_SEMI = QFont.Weight.DemiBold
W_BOLD = QFont.Weight.Bold
W_XBOLD = QFont.Weight.ExtraBold


def _pick(candidates, fallback):
    have = set(QFontDatabase.families())
    for name in candidates:
        if name in have:
            return name
    return fallback


def init_fonts():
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


STATE_COLOR = {"ok": GREEN, "warn": AMBER, "bad": RED, "idle": TEXT_FAINT,
               "neutral": TEXT_DIM, "accent": ACCENT, "info": STEEL_DIM}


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
