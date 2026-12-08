"""
Razer Barracuda X Chroma — PyQt6 control GUI (v2).

Contract extracted from headset/headset/core.py (imported as `from headset import core`,
the package context core.py requires via its own `from . import device, protocol`):

  EQ_MODES = {"game": 0x07, "music": 0x08, "movie": 0x09, "custom": 0xFF}

  Public functions (synchronous hidraw I/O):
    get_battery() -> int                              # percentage, -1 = disconnected
    get_battery_detailed() -> dict                    # {"level": int, "charging": bool, "connected": bool}
    get_eq() -> str                                   # key of EQ_MODES, or "unknown"
    set_eq(mode_str: str)                             # one of EQ_MODES keys
    get_lights_state() -> bool
    set_lights_on() / set_lights_off()
    set_sidetone(on: bool)
    get_sidetone_volume() -> int                      # percent 0-100, -1 = unknown
    set_sidetone_volume(percent: int)                 # percent 0-100, mapped to hardware 0-15 inside
    set_color(r: int, g: int, b: int)
    get_link_state() -> int                           # 1 = 2.4GHz dongle, 0 = Bluetooth
    get_firmware_version() -> str
    listen_events()                                   # blocking loop, not callable from a GUI

  TODO: missing sidetone on/off getter in core.py — mode is derived from the daemon state

Sibling module headset/headset/settings.py (same package):
    raw() -> dict     # whatever is on disk, without defaults
    load() -> dict    # stored settings merged over the defaults
    save(**changes)   # merge and write back to ~/.config/barracuda-gui.json
    Keys: sidetone_volume (0-100, absent until the user picks one),
          sidetone_mode ("auto"/"on"/"off"), lights_on, color_hex, eq_mode
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "headset"))

from headset import core, settings

from PyQt6.QtCore import (QEasingCurve, QObject, QPointF, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
                          QTimer, QVariantAnimation, pyqtSignal)
from PyQt6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath,
                         QPalette, QPen, QRadialGradient)
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QFrame, QHBoxLayout, QLabel,
                             QMainWindow, QPushButton, QSizePolicy, QSlider, QStyle, QStyleOptionSlider,
                             QVBoxLayout, QWidget)

SIDE_DAEMON = "razer-sidetone-daemon.service"

WINDOW_WIDTH, WINDOW_HEIGHT = 880, 670
SIDEBAR_WIDTH, STATUS_HEIGHT = 240, 34

ACCENT = "#00d4aa"
ACCENT_BRIGHT = "#35f0c8"
ACCENT_DEEP = "#00b894"
TEXT = "#eef2f7"
TEXT_SOFT = "#aab5c6"
TEXT_MUTED = "#7c889b"
TEXT_OFF = "#4d586b"
LINK_UP, LINK_DOWN, WARN = "#35e08a", "#ff5d6c", "#ffb547"
EQ_COLORS = {"music": "#a78bfa", "custom": ACCENT, "game": "#ff7a59", "movie": "#4cc2ff"}
SIDETONE_TIPS = {
    "auto": "Mic-aware: the sidetone daemon decides",
    "on": "Stops the daemon and turns sidetone on",
    "off": "Stops the daemon and turns sidetone off",
}

KEYBOARD_FOCUS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                  Qt.FocusReason.ShortcutFocusReason)

STYLESHEET = """
QWidget { font-family: "Inter", "Ubuntu", "Cantarell", "Noto Sans"; }
QMainWindow { background-color: #07090d; }
QLabel { color: #eef2f7; font-size: 13px; font-weight: 400; background: transparent; }
QLabel#section { color: #7c889b; font-size: 11px; font-weight: 700; }
QLabel#section[role="title"] { color: #cbd5e4; font-size: 12px; }
QLabel#section[tone="idle"] { color: #6fae9f; }
QLabel#section[tone="ok"] { color: #00d4aa; }
QLabel#section[tone="warn"] { color: #ffb547; }
QLabel#device { color: #eef2f7; font-size: 15px; font-weight: 800; }
QLabel#value { color: #eef2f7; font-size: 22px; font-weight: 700; }
QLabel#value-accent { color: #00d4aa; font-size: 22px; font-weight: 700; }
QLabel#value-accent[role="hero"] { font-size: 36px; font-weight: 800; }
QLabel#secondary[role="hero"] { color: #4d586b; font-size: 36px; font-weight: 800; }
QLabel#value-accent[role="state"] { font-size: 14px; font-weight: 800; }
QLabel#secondary[role="state"] { color: #7c889b; font-size: 14px; font-weight: 800; }
QLabel#secondary { color: #aab5c6; }
QLabel#value-accent[level="warn"] { color: #ffb547; }
QLabel#value-accent[level="low"] { color: #ff5d6c; }
QLabel#value-accent:disabled, QLabel#secondary:disabled { color: #4d586b; }
QLabel#secondary[role="info"] { color: #eef2f7; font-size: 18px; font-weight: 700; }
QLabel#status { color: #ff6b7a; font-size: 11px; font-weight: 700; }
QFrame#card { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #161e2b, stop:1 #0f141e);
              border: 1px solid #232c3c; border-radius: 14px; }
QFrame#card:hover { border-color: #314056; }
QFrame#segmented { background-color: #0a0e15; border: 1px solid #232c3c; border-radius: 12px; }
QFrame#statusbar { background-color: #06080c; border: none; border-top: 1px solid #1a2130; }
QSlider#sidetone { background: transparent; }
QSlider#sidetone::groove:horizontal { height: 6px; background: transparent; border: none; }
QSlider#sidetone::handle:horizontal { width: 20px; height: 20px; margin: -7px 0; background: transparent; border: none; }
QToolTip { background-color: #182030; color: #eef2f7; border: 1px solid #2c3a4e; padding: 6px 8px; font-size: 12px; }
QColorDialog { background-color: #10151f; }
QColorDialog QPushButton { background-color: #182030; color: #eef2f7; border: 1px solid #2c3a4e;
                           border-radius: 8px; padding: 6px 14px; }
QColorDialog QPushButton:hover { border-color: #00d4aa; }
"""


def tint(color, alpha):
    result = QColor(color)
    result.setAlpha(max(0, min(255, int(alpha))))
    return result


def antialiased(widget):
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return painter


def sized_font(widget, pixels, weight=QFont.Weight.DemiBold, spacing=0.0):
    font = QFont(widget.font())
    font.setPixelSize(pixels)
    font.setWeight(weight)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def bloom(painter, rect, radius, color, strength=1.0):
    # QSS has no box-shadow; stacked outlines give the glow without a QGraphicsEffect repaint cost
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for spread, alpha in ((1.0, 80), (2.0, 42), (3.2, 18)):
        painter.setPen(QPen(tint(color, alpha * strength), 1.3))
        painter.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), radius + spread, radius + spread)


class Tween:
    """Eased float that repaints its widget; snaps while hidden so first paint is already correct."""

    def __init__(self, widget, start=0.0, duration=150):
        self.value = start
        self.widget = widget
        self.animation = QVariantAnimation(widget)
        self.animation.setDuration(duration)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self._step)

    def _step(self, value):
        self.value = float(value)
        self.widget.update()

    def to(self, target):
        self.animation.stop()
        if not self.widget.isVisible():
            self._step(target)
            return
        start = float(self.value)
        self.animation.setStartValue(start)
        self.animation.setEndValue(float(target))
        self.animation.start()


class Button(QPushButton):
    """Painted push button. Kinds: ghost, segment."""

    def __init__(self, text="", kind="ghost"):
        super().__init__(text)
        self.kind = kind
        self.hover = Tween(self)
        self.keyboard_focus = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event):
        self.hover.to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover.to(0.0)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self.keyboard_focus = event.reason() in KEYBOARD_FOCUS
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.keyboard_focus = False
        super().focusOutEvent(event)

    def sizeHint(self):
        metrics = QFontMetrics(sized_font(self, 12, QFont.Weight.Bold, 0.8))
        return QSize(metrics.horizontalAdvance(self.text()) + 36, 40 if self.kind == "ghost" else 32)

    def minimumSizeHint(self):
        return self.sizeHint()

    def focus_ring(self, painter, rect, radius):
        if self.keyboard_focus:
            painter.setPen(QPen(QColor(TEXT), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-1.5, -1.5, 1.5, 1.5), radius + 1.5, radius + 1.5)

    def paintEvent(self, event):
        painter = antialiased(self)
        enabled, checked, down = self.isEnabled(), self.isChecked(), self.isDown()
        hover = self.hover.value if enabled else 0.0
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        radius = 9
        if self.kind == "segment":
            if checked:
                if enabled:
                    bloom(painter, rect, radius, ACCENT, 0.6)
                painter.setPen(QPen(tint(ACCENT, 220 if enabled else 80), 1))
                painter.setBrush(tint(ACCENT, 46 if enabled else 14))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tint("#ffffff", 20 * hover + (12 if down else 0)))
            ink = TEXT if checked or hover > 0.5 else TEXT_MUTED
        else:
            painter.setPen(QPen(tint(ACCENT, 200) if hover > 0.5 else tint("#ffffff", 40 if enabled else 16), 1))
            painter.setBrush(tint("#ffffff", 4 if down or not enabled else 12 + 12 * hover))
            ink = TEXT
        painter.drawRoundedRect(rect, radius, radius)
        self.focus_ring(painter, rect, radius)
        painter.setPen(QColor(ink if enabled else TEXT_OFF))
        painter.setFont(sized_font(self, 12, QFont.Weight.Bold, 0.8))
        painter.drawText(rect.translated(0, 1 if down else 0), Qt.AlignmentFlag.AlignCenter, self.text())


class EqTile(Button):
    def __init__(self, mode):
        super().__init__(mode.upper(), "tile")
        self.eq_mode = mode

    def sizeHint(self):
        return QSize(100, 108)

    def paintEvent(self, event):
        painter = antialiased(self)
        enabled, checked, down = self.isEnabled(), self.isChecked(), self.isDown()
        hover = self.hover.value if enabled else 0.0
        color = QColor(EQ_COLORS[self.eq_mode] if enabled else TEXT_OFF)
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        radius = 12

        if checked:
            if enabled:
                bloom(painter, rect, radius, color, 1.0 + 0.3 * hover)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, tint(color, 78))
            gradient.setColorAt(1, tint(color, 20))
            painter.setPen(QPen(color, 1.4))
            painter.setBrush(gradient)
        else:
            painter.setPen(QPen(tint(color, 150) if hover > 0.5 else tint("#ffffff", 26), 1))
            painter.setBrush(tint("#ffffff", 3 if down else 7 + 11 * hover))
        painter.drawRoundedRect(rect, radius, radius)
        self.focus_ring(painter, rect, radius)

        if checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(rect.right() - 11, rect.top() + 11), 3.5, 3.5)

        painter.save()
        painter.translate(rect.center().x() - 14, rect.top() + 21 - 2 * hover)
        painter.scale(28 / 24, 28 / 24)
        self._paint_icon(painter, tint(color, 255 if checked else 170 + 80 * hover))
        painter.restore()

        painter.setPen(QColor(TEXT_OFF if not enabled else TEXT if checked or hover > 0.5 else TEXT_SOFT))
        painter.setFont(sized_font(self, 11, QFont.Weight.Bold, 1.2))
        painter.drawText(rect.adjusted(0, 0, 0, -11), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                         self.text())

    def _paint_icon(self, painter, color):
        pen = QPen(color, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        def line(x1, y1, x2, y2):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        def dot(x, y, rx, ry):
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, y), rx, ry)
            painter.setBrush(Qt.BrushStyle.NoBrush)

        if self.eq_mode == "music":
            line(9, 18, 9, 5)
            line(20, 16, 20, 3)
            line(9, 5, 20, 3)
            dot(6.2, 18, 2.8, 2.4)
            dot(17.2, 16, 2.8, 2.4)
        elif self.eq_mode == "custom":
            for x, knob in ((4, 8), (12, 16), (20, 6)):
                line(x, 2, x, 22)
                dot(x, knob, 2.8, 2.8)
        elif self.eq_mode == "game":
            painter.drawRoundedRect(QRectF(1, 6, 22, 13), 6.5, 6.5)
            line(7, 9.8, 7, 15.2)
            line(4.3, 12.5, 9.7, 12.5)
            dot(15.5, 11, 1.1, 1.1)
            dot(18.5, 14, 1.1, 1.1)
        else:
            painter.drawRoundedRect(QRectF(2, 9, 20, 12), 2, 2)
            painter.drawRoundedRect(QRectF(2, 3, 20, 5), 1.5, 1.5)
            for x in (6, 11.5, 17):
                line(x, 7.5, x + 2.5, 3.5)


class ToggleSwitch(Button):
    def __init__(self, text):
        super().__init__(text, "switch")
        self.knob = Tween(self, duration=170)

    def checkStateSet(self):
        super().checkStateSet()
        self.knob.to(1.0 if self.isChecked() else 0.0)

    def nextCheckState(self):
        super().nextCheckState()
        self.knob.to(1.0 if self.isChecked() else 0.0)

    def sizeHint(self):
        metrics = QFontMetrics(sized_font(self, 12, QFont.Weight.Bold, 0.8))
        return QSize(80 + metrics.horizontalAdvance(self.text()), 40)

    def paintEvent(self, event):
        painter = antialiased(self)
        enabled, position = self.isEnabled(), self.knob.value
        track = QRectF(4, (self.height() - 30) / 2, 56, 30)
        if enabled and self.isChecked():
            bloom(painter, track, 15, ACCENT, 0.8 + 0.5 * self.hover.value)
        off, on = QColor("#222b3b"), QColor(ACCENT if enabled else "#1d5a4e")
        mix = QColor(int(off.red() + (on.red() - off.red()) * position),
                     int(off.green() + (on.green() - off.green()) * position),
                     int(off.blue() + (on.blue() - off.blue()) * position))
        painter.setPen(QPen(tint("#ffffff", 30 + 50 * self.hover.value), 1))
        painter.setBrush(mix)
        painter.drawRoundedRect(track, 15, 15)
        self.focus_ring(painter, track, 15)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(TEXT if enabled else TEXT_OFF))
        stretch = 3 if self.isDown() else 0
        x = track.left() + 4 + (26 - stretch) * position
        painter.drawRoundedRect(QRectF(x, track.top() + 4, 22 + stretch, 22), 11, 11)
        painter.setPen(QColor(TEXT if enabled else TEXT_OFF))
        painter.setFont(sized_font(self, 12, QFont.Weight.Bold, 0.8))
        painter.drawText(QRectF(72, 0, self.width() - 72, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())


class GlowSlider(QSlider):
    """Painted over Qt's own handle geometry, so drag, page-step, wheel and keys behave as stock."""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setObjectName("sidetone")
        self.keyboard_focus = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def focusInEvent(self, event):
        self.keyboard_focus = event.reason() in KEYBOARD_FOCUS
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.keyboard_focus = False
        super().focusOutEvent(event)

    def handle_center(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                             QStyle.SubControl.SC_SliderHandle, self)
        return QPointF(handle.x() + handle.width() / 2, handle.y() + handle.height() / 2)

    def paintEvent(self, event):
        painter = antialiased(self)
        enabled = self.isEnabled()
        center = self.handle_center()
        x, y = center.x(), center.y()
        track = QRectF(2, y - 3, self.width() - 4, 6)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#222b3b"))
        painter.drawRoundedRect(track, 3, 3)

        fill = QRectF(track.left(), track.top(), max(0.0, x - track.left()), track.height())
        if enabled:
            bloom(painter, fill, 3, ACCENT, 0.5)
            gradient = QLinearGradient(fill.topLeft(), fill.topRight())
            gradient.setColorAt(0, QColor(ACCENT_DEEP).darker(125))
            gradient.setColorAt(1, QColor(ACCENT_BRIGHT))
            painter.setBrush(gradient)
        else:
            painter.setBrush(QColor("#39445a"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(fill, 3, 3)

        active = enabled and (self.underMouse() or self.isSliderDown() or self.keyboard_focus)
        if active:
            painter.setBrush(tint(ACCENT, 55))
            painter.drawEllipse(center, 14, 14)
        painter.setPen(QPen(QColor(ACCENT), 3) if enabled else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(TEXT if enabled else TEXT_OFF))
        painter.drawEllipse(center, 8.5, 8.5)

        if active:
            width, height = 46.0, 20.0
            left = max(0.0, min(self.width() - width, x - width / 2))
            bubble = QRectF(left, y - 32, width, height)
            pointer = QPainterPath(QPointF(x - 5, bubble.bottom() - 0.5))
            pointer.lineTo(x, bubble.bottom() + 5)
            pointer.lineTo(x + 5, bubble.bottom() - 0.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ACCENT))
            painter.drawRoundedRect(bubble, 6, 6)
            painter.drawPath(pointer)
            painter.setPen(QColor("#03140f"))
            painter.setFont(sized_font(self, 11, QFont.Weight.ExtraBold))
            painter.drawText(bubble, Qt.AlignmentFlag.AlignCenter, f"{self.value()}%")

        painter.setPen(QColor(TEXT_OFF))
        painter.setFont(sized_font(self, 10, QFont.Weight.Bold))
        scale = QRectF(2, y + 13, self.width() - 4, 14)
        painter.drawText(scale, Qt.AlignmentFlag.AlignLeft, "0")
        painter.drawText(scale, Qt.AlignmentFlag.AlignRight, "100")


class BatteryBar(QWidget):
    def __init__(self):
        super().__init__()
        self.level = -1
        self.charging = False
        self.fill = Tween(self, duration=420)
        self.setFixedHeight(14)

    def set_state(self, level, charging):
        self.level, self.charging = level, charging
        self.fill.to(max(0, level) / 100)
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        painter.setPen(Qt.PenStyle.NoPen)
        cells, gap = 20, 3.0
        width = (self.width() - gap * (cells - 1)) / cells
        color = {"ok": ACCENT, "warn": WARN, "low": LINK_DOWN}[battery_tone(self.level, self.charging)]
        painter.setOpacity(1.0 if self.isEnabled() else 0.3)
        for index in range(cells):
            cell = QRectF(index * (width + gap), 0, width, self.height())
            painter.setBrush(QColor("#1d2635"))
            painter.drawRoundedRect(cell, 2.5, 2.5)
            share = max(0.0, min(1.0, self.fill.value * cells - index))
            if self.level >= 0 and share > 0:
                painter.setBrush(tint(color, 90 + 165 * (index + 1) / cells))
                painter.drawRoundedRect(QRectF(cell.left(), 0, width * share, self.height()), 2.5, 2.5)


class LinkIndicator(QWidget):
    COLORS = {"unknown": TEXT_MUTED, "on": LINK_UP, "off": LINK_DOWN}

    def __init__(self):
        super().__init__()
        self.state, self.text = "unknown", "Connecting…"
        self.setFixedHeight(20)

    def set_state(self, state, text):
        self.state, self.text = state, text
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        color = self.COLORS[self.state]
        center = QPointF(8, self.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint(color, 55))
        painter.drawEllipse(center, 8, 8)
        painter.setBrush(QColor(color))
        painter.drawEllipse(center, 4, 4)
        painter.setPen(QColor(TEXT_SOFT))
        painter.setFont(sized_font(self, 12))
        painter.drawText(QRect(24, 0, self.width() - 24, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text)


class HeadsetArt(QWidget):
    """Earcup rings follow the lighting switch; white until a colour is known, never a guessed one."""

    def __init__(self):
        super().__init__()
        self.live = False
        self.lit = False
        self.color = None
        self.setFixedHeight(190)

    def set_live(self, live):
        self.live = live
        self.update()

    def set_lights(self, lit):
        self.lit = lit
        self.update()

    def set_color(self, color):
        self.color = color
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        cx, top = self.width() / 2, 22.0
        glowing = self.live and self.lit
        light = QColor(self.color) if self.color else QColor("#dfe8ff")

        band = QPainterPath(QPointF(cx - 50, top + 84))
        band.cubicTo(cx - 60, top - 22, cx + 60, top - 22, cx + 50, top + 84)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#273145"), 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(band)
        painter.setPen(QPen(tint(ACCENT, 150) if self.live else tint("#ffffff", 35), 1.4))
        painter.drawPath(band)

        for side in (-1, 1):
            middle = QPointF(cx + side * 52, top + 100)
            if glowing:
                # taller than wide, and sized to fade out before the widget edge clips it
                halo = QRadialGradient(QPointF(0, 0), 45)
                halo.setColorAt(0, tint(light, 130))
                halo.setColorAt(1, tint(light, 0))
                painter.save()
                painter.translate(middle)
                painter.scale(1.0, 1.4)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(0, 0), 45, 45)
                painter.restore()
            cup = QRectF(middle.x() - 21, middle.y() - 36, 42, 72)
            shell = QLinearGradient(cup.topLeft(), cup.bottomRight())
            shell.setColorAt(0, QColor("#2a3449"))
            shell.setColorAt(1, QColor("#0d121b"))
            painter.setBrush(shell)
            painter.setPen(QPen(tint("#ffffff", 40), 1))
            painter.drawRoundedRect(cup, 19, 19)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(light if glowing else QColor("#39445a"), 2.6))
            painter.drawEllipse(middle, 10, 19)

        boom = QPainterPath(QPointF(cx - 50, top + 134))
        boom.quadTo(cx - 44, top + 160, cx - 14, top + 152)
        painter.setPen(QPen(QColor("#39445a"), 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(boom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#4a566e"))
        painter.drawRoundedRect(QRectF(cx - 18, top + 147, 15, 9), 4.5, 4.5)


class Swatch(QWidget):
    def __init__(self):
        super().__init__()
        self.color = None
        self.setFixedSize(40, 40)
        self.setToolTip("No colour picked yet")

    def set_color(self, color):
        self.color = QColor(color)
        self.setToolTip(f"Last picked colour: {self.color.name().upper()}")
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        painter.setOpacity(1.0 if self.isEnabled() else 0.3)
        rect = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        if self.color is None:
            painter.setPen(QPen(QColor(TEXT_OFF), 1.2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, 8, 8)
            painter.drawLine(rect.bottomLeft() + QPointF(5, -5), rect.topRight() + QPointF(-5, 5))
            return
        bloom(painter, rect, 8, self.color, 1.4)
        painter.setPen(QPen(tint("#ffffff", 90), 1))
        painter.setBrush(self.color)
        painter.drawRoundedRect(rect, 8, 8)


class Backdrop(QWidget):
    def paintEvent(self, event):
        painter = antialiased(self)
        base = QLinearGradient(0, 0, 0, self.height())
        base.setColorAt(0, QColor("#0b1019"))
        base.setColorAt(1, QColor("#06080c"))
        painter.fillRect(self.rect(), base)
        for x, y, radius, color, alpha in ((60, 90, 330, ACCENT, 34),
                                           (self.width(), self.height(), 430, "#3b5bff", 30)):
            glow = QRadialGradient(QPointF(x, y), radius)
            glow.setColorAt(0, tint(color, alpha))
            glow.setColorAt(1, tint(color, 0))
            painter.fillRect(self.rect(), glow)


class Sidebar(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), tint("#ffffff", 7))
        painter.fillRect(self.width() - 1, 0, 1, self.height(), tint("#ffffff", 18))


class Page(QWidget):
    def paintEvent(self, event):
        painter = antialiased(self)
        painter.setPen(Qt.PenStyle.NoPen)
        for frame in self.findChildren(QFrame, "card", Qt.FindChildOption.FindDirectChildrenOnly):
            base = QRectF(frame.geometry()).translated(0, 6)
            for spread, alpha in ((10, 16), (6, 26), (2, 40)):
                painter.setBrush(tint("#000000", alpha))
                painter.drawRoundedRect(base.adjusted(-spread, -spread, spread, spread), 14 + spread, 14 + spread)


class StatusLine(QLabel):
    """Single elided line: a long error must never resize the fixed window."""

    def sizeHint(self):
        return QSize(240, 18)

    def minimumSizeHint(self):
        return QSize(0, 18)

    def paintEvent(self, event):
        painter = antialiased(self)
        color = self.palette().color(QPalette.ColorRole.WindowText)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(4, self.height() / 2), 3, 3)
        painter.setPen(color)
        painter.setFont(self.font())
        room = self.width() - 16
        painter.drawText(QRect(16, 0, room, self.height()), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(" ".join(self.text().split()),
                                                          Qt.TextElideMode.ElideRight, room))


def battery_tone(level, charging):
    return "ok" if charging or level > 35 else "warn" if level > 15 else "low"


def restyle(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def spaced(label, spacing):
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    label.setFont(font)
    return label


def section_label(text):
    label = QLabel(text)
    label.setObjectName("section")
    return spaced(label, 1.4)


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, 14, 24, 16)
    layout.setSpacing(10)
    heading = section_label(title.upper())
    heading.setProperty("role", "title")
    frame.header = QHBoxLayout()
    frame.header.addWidget(heading)
    frame.header.addStretch()
    layout.addLayout(frame.header)
    return frame, layout


def check_matching(group, matches):
    # an exclusive group refuses to uncheck, so "unknown" would otherwise leave the old button lit
    group.setExclusive(False)
    for button in group.buttons():
        button.setChecked(matches(button))
    group.setExclusive(True)


def service_active():
    result = subprocess.run(["systemctl", "--user", "is-active", SIDE_DAEMON],
                            capture_output=True, text=True)
    return result.stdout.strip() == "active"


def service_set(action):
    subprocess.run(["systemctl", "--user", action, SIDE_DAEMON], capture_output=True, text=True)


class Emitter(QObject):
    done = pyqtSignal(object, object)
    failed = pyqtSignal(object, str)


EMITTER = Emitter()

POOL = QThreadPool()
POOL.setMaxThreadCount(1)


class Worker(QRunnable):
    def __init__(self, fn, on_done):
        super().__init__()
        self.fn, self.on_done = fn, on_done

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:
            EMITTER.failed.emit(self.on_done, str(exc))
        else:
            EMITTER.done.emit(self.on_done, result)


class HeadsetWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Razer Barracuda X Chroma")
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "razer.webp")))
        self._settings = settings.load()
        self._service_active = False
        EMITTER.done.connect(self._on_done)
        EMITTER.failed.connect(self._on_fail)

        root = Backdrop()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        column.addLayout(body, 1)
        body.addWidget(self._sidebar())

        content = Page()
        cards = QVBoxLayout(content)
        cards.setContentsMargins(24, 24, 24, 24)
        cards.setSpacing(28)
        for build in (self._battery_card, self._eq_card, self._sidetone_card, self._lights_card):
            cards.addWidget(build())
        cards.addStretch()
        body.addWidget(content, 1)

        status_bar = QFrame()
        status_bar.setObjectName("statusbar")
        status_bar.setFixedHeight(STATUS_HEIGHT)
        status_row = QHBoxLayout(status_bar)
        status_row.setContentsMargins(20, 0, 20, 0)
        self.status = StatusLine("")
        self.status.setObjectName("section")
        status_row.addWidget(self.status)
        column.addWidget(status_bar)

        saved_color = self._saved_color()
        if saved_color is not None:
            self._show_color(saved_color)

        self._set_status()
        self._battery_retries = 0
        root.layout().activate()
        hint = root.sizeHint()
        self.setFixedSize(max(WINDOW_WIDTH, hint.width()), max(WINDOW_HEIGHT, hint.height()))

        battery_timer = QTimer(self)
        battery_timer.timeout.connect(self._refresh_battery)
        battery_timer.start(15000)
        eq_timer = QTimer(self)
        eq_timer.timeout.connect(lambda: self.run(core.get_eq, self._eq_reply))
        eq_timer.start(2000)
        self.run(core.get_battery_detailed, self._battery_reply)
        self.run(core.get_eq, self._eq_reply)
        self.run(core.get_sidetone_volume, self._sidetone_reply)
        self.run(core.get_lights_state, self._lights_reply)
        self.run(core.get_link_state, self._link_reply)
        self.run(core.get_firmware_version, self._firmware_reply)
        self.run(service_active, self._service_reply)

    def _sidebar(self):
        panel = Sidebar()
        panel.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 24, 22, 22)
        layout.setSpacing(10)

        device_name = QLabel("RAZER BARRACUDA X CHROMA")
        device_name.setObjectName("device")
        device_name.setWordWrap(True)
        layout.addWidget(spaced(device_name, 0.6))
        self.art = HeadsetArt()
        layout.addWidget(self.art)
        self.link = LinkIndicator()
        layout.addWidget(self.link)
        layout.addStretch()

        layout.addWidget(section_label("LINK"))
        self.link_state = QLabel("")
        self.link_state.setObjectName("secondary")
        self.link_state.setProperty("role", "info")
        layout.addWidget(self.link_state)
        layout.addSpacing(8)
        self.firmware_label = QLabel("Firmware: —")
        self.firmware_label.setObjectName("section")
        self.firmware_label.setWordWrap(True)
        layout.addWidget(self.firmware_label)
        return panel

    def _battery_card(self):
        frame, layout = card("Battery")
        self.battery_state = QLabel("")
        self.battery_state.setObjectName("secondary")
        frame.header.addWidget(self.battery_state)
        row = QHBoxLayout()
        row.setSpacing(20)
        self.battery_value = QLabel("—")
        self.battery_value.setObjectName("value-accent")
        self.battery_value.setProperty("role", "hero")
        self.battery_value.setMinimumWidth(104)
        self.battery_bar = BatteryBar()
        row.addWidget(self.battery_value)
        row.addWidget(self.battery_bar, 1)
        layout.addLayout(row)
        return frame

    def _eq_card(self):
        frame, layout = card("Equalizer")
        self.eq_current = QLabel("Current: —")
        self.eq_current.setObjectName("secondary")
        frame.header.addWidget(self.eq_current)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.eq_buttons = QButtonGroup(self)
        self.eq_buttons.setExclusive(True)
        for mode in ("music", "custom", "game", "movie"):
            button = EqTile(mode)
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setToolTip(f"Use the {mode} EQ preset")
            button.clicked.connect(lambda _=False, value=mode: self._set_eq(value))
            self.eq_buttons.addButton(button)
            row.addWidget(button)
        layout.addLayout(row)
        return frame

    def _sidetone_card(self):
        frame, layout = card("Sidetone")
        layout.setSpacing(4)
        segmented = QFrame()
        segmented.setObjectName("segmented")
        row = QHBoxLayout(segmented)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(0)
        self.sidetone_modes = QButtonGroup(self)
        self.sidetone_modes.setExclusive(True)
        for mode in ("auto", "on", "off"):
            button = Button(mode.upper(), "segment")
            button.setCheckable(True)
            button.setFixedWidth(76)
            button.setToolTip(SIDETONE_TIPS[mode])
            button.clicked.connect(lambda _=False, value=mode: self._set_sidetone_mode(value))
            self.sidetone_modes.addButton(button)
            row.addWidget(button)
        frame.header.addWidget(segmented)

        row = QHBoxLayout()
        row.setSpacing(16)
        self.sidetone_slider = GlowSlider()
        self.sidetone_slider.setRange(0, 100)
        self.sidetone_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sidetone_slider.setFixedHeight(64)
        self.sidetone_slider.setToolTip("Sidetone volume")
        self.sidetone_value = QLabel("—")
        self.sidetone_value.setObjectName("secondary")
        self.sidetone_value.setFixedWidth(76)
        self.sidetone_value.setMinimumHeight(30)
        self.sidetone_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.sidetone_slider, 1)
        row.addWidget(self.sidetone_value)
        layout.addLayout(row)
        self.sidetone_slider.valueChanged.connect(self._sidetone_moved)
        self.sidetone_slider.sliderReleased.connect(self._sidetone_commit)
        return frame

    def _lights_card(self):
        frame, layout = card("Lighting")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.lights_button = ToggleSwitch("LIGHTS")
        self.lights_button.setCheckable(True)
        self.lights_button.setToolTip("Turn headset lighting on or off")
        self.lights_button.clicked.connect(self._lights_toggled)
        self.lights_state = QLabel("OFF")
        self.lights_state.setObjectName("secondary")
        self.lights_state.setProperty("role", "state")
        self.lights_state.setMinimumWidth(36)
        self.swatch = Swatch()
        self.color_label = QLabel("—")
        self.color_label.setObjectName("secondary")
        self.color_label.setMinimumWidth(68)
        self.pick_color = Button("PICK COLOR")
        self.pick_color.setToolTip("Choose a static RGB colour")
        self.pick_color.clicked.connect(self._pick_color)
        row.addWidget(self.lights_button)
        row.addWidget(self.lights_state)
        row.addStretch()
        row.addWidget(self.swatch)
        row.addWidget(self.color_label)
        row.addWidget(self.pick_color)
        layout.addLayout(row)
        return frame

    def run(self, fn, on_done=None):
        POOL.start(Worker(fn, on_done))

    def _on_done(self, on_done, result):
        if on_done:
            on_done(result)

    def _on_fail(self, on_done, message):
        self._error(message)
        if on_done == self._battery_reply:
            self.link.set_state("off", "No reply from headset")
            self.art.set_live(False)
            self._set_battery_fresh(False)

    def _paint_status(self, text, name, tone):
        self.status.setText(text)
        self.status.setToolTip(text if name == "status" else "")
        self.status.setObjectName(name)
        self.status.setProperty("tone", tone)
        restyle(self.status)

    def _set_status(self, message=""):
        self._paint_status(message or "RAZER HID PROTOCOL", "status" if message else "section",
                           "error" if message else "idle")

    def _error(self, message):
        self._set_status(message)

    def _style_value(self, label, accent):
        label.setObjectName("value-accent" if accent else "secondary")
        restyle(label)

    def _set_battery_fresh(self, fresh):
        # last-known charge stays readable but must not look live
        for readout in (self.battery_value, self.battery_state, self.battery_bar):
            readout.setEnabled(fresh)

    def _refresh_battery(self):
        self.run(core.get_battery_detailed, self._battery_reply)

    def _battery_reply(self, data):
        connected = bool(data.get("connected")) and data.get("level", -1) >= 0
        if not connected and self._battery_retries < 2:
            self._battery_retries += 1
            QTimer.singleShot(500, self._refresh_battery)
            return
        self._battery_retries = 0
        if connected:
            self.battery_value.setText(f"{data['level']}%")
            self.battery_value.setObjectName("value-accent")
            self.battery_value.setProperty("level", battery_tone(data["level"], bool(data.get("charging"))))
            self.battery_state.setText("Charging" if data.get("charging") else "Discharging")
            self.battery_bar.set_state(data["level"], bool(data.get("charging")))
            self.link.set_state("on", "Connected")
        else:
            self.battery_value.setText("—")
            self.battery_value.setObjectName("secondary")
            self.battery_state.setText("Disconnected")
            self.battery_bar.set_state(-1, False)
            self.link.set_state("off", "Disconnected")
        self.art.set_live(connected)
        self._set_battery_fresh(True)
        restyle(self.battery_value)
        for control in (self.sidetone_slider, self.lights_button, self.pick_color) + tuple(self.sidetone_modes.buttons()) + tuple(self.eq_buttons.buttons()):
            control.setEnabled(connected)
        # last-known values stay readable but must not look live
        for readout in (self.sidetone_value, self.lights_state, self.swatch, self.color_label):
            readout.setEnabled(connected)

    def _eq_reply(self, mode):
        self.eq_current.setText(f"Current: {mode}")
        check_matching(self.eq_buttons, lambda button: button.text().lower() == mode)

    def _set_eq(self, mode):
        def done(_):
            self.run(core.get_eq, self._eq_reply)
        self.run(lambda: core.set_eq(mode), done)

    def _service_reply(self, active):
        self._service_active = bool(active)
        mode = "auto" if active else self._settings.get("sidetone_mode", "off")
        self.sidetone_modes.blockSignals(True)
        check_matching(self.sidetone_modes, lambda button: button.text().lower() == mode)
        self.sidetone_modes.blockSignals(False)
        self._status_mode(mode)

    def _status_mode(self, mode):
        tone = "ok"
        if mode == "auto":
            text = ("SIDETONE AUTO · MIC-AWARE" if self._service_active
                    else "SIDETONE AUTO · DAEMON STOPPED")
            tone = "ok" if self._service_active else "warn"
        else:
            text = f"SIDETONE {mode.upper()}"
        self._paint_status(text, "section", tone)

    def _set_sidetone_mode(self, mode):
        def write():
            settings.save(sidetone_mode=mode)
            self._settings["sidetone_mode"] = mode
            if mode == "auto":
                service_set("start")
                self._service_active = True
            else:
                service_set("stop")
                self._service_active = False
                core.set_sidetone(mode == "on")
        def done(_):
            self._status_mode(mode)
        self.run(write, done)

    def _sidetone_reply(self, percent):
        saved = self._settings.get("sidetone_volume")
        if saved is None and 0 <= percent <= 100:
            saved = int(percent)
            self._settings["sidetone_volume"] = saved
            settings.save(sidetone_volume=saved)
        elif saved is not None and 0 <= percent <= 100 and percent != saved:
            self.run(lambda: core.set_sidetone_volume(saved))
            percent = saved
        self.sidetone_slider.blockSignals(True)
        if 0 <= percent <= 100:
            self.sidetone_slider.setValue(int(percent))
            self.sidetone_value.setText(f"{int(percent)}%")
            self._style_value(self.sidetone_value, True)
        else:
            self.sidetone_value.setText("—")
            self._style_value(self.sidetone_value, False)
        self.sidetone_slider.blockSignals(False)

    def _sidetone_moved(self, value):
        self.sidetone_value.setText(f"{value}%")
        self._style_value(self.sidetone_value, True)
        if not self.sidetone_slider.isSliderDown():
            self._sidetone_commit()

    def _sidetone_commit(self):
        value = int(self.sidetone_slider.value())
        self._settings["sidetone_volume"] = value
        settings.save(sidetone_volume=value)
        self.run(lambda: core.set_sidetone_volume(value))

    def _show_lights(self, on):
        self.lights_state.setText("ON" if on else "OFF")
        self._style_value(self.lights_state, on)
        self.art.set_lights(bool(on))

    def _lights_reply(self, on):
        self.lights_button.blockSignals(True)
        self.lights_button.setChecked(bool(on))
        self.lights_button.blockSignals(False)
        self._show_lights(on)

    def _lights_toggled(self, on):
        self._show_lights(on)
        self.run(lambda: core.set_lights_on() if on else core.set_lights_off())

    def _saved_color(self):
        # load() fills in a default colour the hardware may never have had, so only the file counts
        reader = getattr(settings, "raw", None)
        stored = reader() if reader else {}
        value = stored.get("color_hex") if isinstance(stored, dict) else None
        if not isinstance(value, str):
            return None
        color = QColor(value if value.startswith("#") else f"#{value}")
        return color if color.isValid() else None

    def _show_color(self, color):
        self.swatch.set_color(color)
        self.color_label.setText(color.name().upper())
        self.art.set_color(color)

    def _pick_color(self):
        color = QColorDialog.getColor(parent=self)
        if color.isValid():
            hex_str = color.name()
            self._settings["color_hex"] = hex_str
            settings.save(color_hex=hex_str)
            self.run(lambda: core.set_color(color.red(), color.green(), color.blue()),
                     lambda _: self._show_color(color))

    def _link_reply(self, state):
        self.link_state.setText("2.4 GHz" if state else "Bluetooth")

    def _firmware_reply(self, version):
        self.firmware_label.setText(f"Firmware: {version}")


def main():
    app = QApplication(sys.argv)
    # Cinnamon's platform theme otherwise leaks native metrics into the custom styling
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = HeadsetWindow()

    def shutdown():
        EMITTER.done.disconnect()
        EMITTER.failed.disconnect()
        POOL.clear()
        POOL.waitForDone(3000)

    app.aboutToQuit.connect(shutdown)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
