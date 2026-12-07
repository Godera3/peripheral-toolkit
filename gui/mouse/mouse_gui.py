"""
Logitech G Pro X Superlight 2 SE — PyQt6 control GUI (v2, visual upgrade).

Contract extracted from mouse/daemon/hidpp_daemon.py (session bus):

  DBUS_NAME      = "com.logitech.HIDppDaemon"
  DBUS_PATH      = "/com/logitech/HIDppDaemon"
  DBUS_INTERFACE = "com.logitech.HIDppDaemon"

  @dbus.service.method:
    GetBattery()                          -> a{sv}  {level, charging, connected}
    GetDPI()                              -> a{sv}  {sensor, dpi_x, dpi_y, default_x, default_y, lod}
    GetDPIPresets()                       -> ai
    SetDPI(dpi: int, lod: int)            -> b
    SetDPIPersistent(dpi: int, lod: int)  -> b
    GetMode()                             -> s      ("onboard" | "host" | "unknown")
    SetMode(mode: str)                    -> b
    GetProfiles()                         -> a{sv}  {active, mode}
    SetActiveProfile(profile: int)        -> b
    GetButtons()                          -> a{sv}  {count, map}
    SetButtonMap(button_map: list)        -> b
    GetDeviceInfo()                       -> a{sv}  {name, model_id, fw_version}

  @dbus.service.signal:
    BatteryChanged(a{sv}), DPIChanged(a{sv}), ModeChanged(s)

Layout: fixed-size window, left sidebar (identity, navigation, battery) + stacked pages
(Dashboard / DPI & Performance / Device). Every page is its own QWidget with a vertical
layout, so cards can never overlap or run past the content width.
"""
import math
import sys
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from PyQt6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QRadialGradient)
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect,
                             QGridLayout, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                             QSizePolicy, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

DBUS_NAME = "com.logitech.HIDppDaemon"
DBUS_PATH = "/com/logitech/HIDppDaemon"
DBUS_INTERFACE = "com.logitech.HIDppDaemon"

ACCENT = "#00d4aa"
ACCENT_HI = "#2df0cb"
ACCENT_LO = "#00a98a"
CYAN = "#38e1ff"
OK = "#22c55e"
BAD = "#ef4444"
AMBER = "#fbbf24"
TEXT = "#eef1f5"
DIM = "#9aa4b2"
MUTED = "#636a79"

WINDOW_SIZE = (880, 620)
SIDEBAR_W = 232
STRIP_H = 40

_QSS = """
QMainWindow, QDialog, QMessageBox { background-color: #07090d; }
QWidget { font-family: "Inter", "Ubuntu", "Noto Sans", "DejaVu Sans", sans-serif; }
QLabel { color: @text; font-size: 13px; font-weight: 400; background: transparent; }
QLabel#section { color: @muted; font-size: 11px; font-weight: 700; }
QLabel#device { color: @text; font-size: 13px; font-weight: 800; }
QLabel#value { color: @text; font-size: 22px; font-weight: 700; }
QLabel#value-accent { color: @accent_hi; font-size: 22px; font-weight: 800; }
QLabel#readout { color: @text; font-size: 17px; font-weight: 700; }
QLabel#secondary { color: @dim; }
QLabel#status { color: #f87171; font-size: 12px; font-weight: 600; }

QToolTip { background-color: #12151c; color: @text; border: 1px solid rgba(255,255,255,40); border-radius: 6px; padding: 6px 8px; }

QFrame#sidebar { background-color: rgba(255,255,255,7); border: none; border-right: 1px solid rgba(255,255,255,16); }
QFrame#logo { background-color: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,22); border-radius: 14px; }
QFrame#statusbar { background-color: rgba(0,0,0,70); border: none; border-top: 1px solid rgba(255,255,255,12); }
QFrame#card { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,15), stop:1 rgba(255,255,255,6)); border: 1px solid rgba(255,255,255,20); border-radius: 16px; }
QFrame#card:hover { border-color: rgba(0,212,170,70); }
QFrame#tile { background-color: rgba(0,0,0,60); border: 1px solid rgba(255,255,255,14); border-radius: 12px; }

QPushButton { background-color: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,24); border-radius: 10px; color: @text; font-size: 13px; font-weight: 600; padding: 9px 16px; }
QPushButton:hover { background-color: rgba(255,255,255,20); border-color: rgba(255,255,255,46); }
QPushButton:focus { border-color: @accent_hi; }
QPushButton:pressed { background-color: rgba(0,0,0,90); border-color: rgba(255,255,255,26); padding-top: 10px; padding-bottom: 8px; }
QPushButton:checked { background-color: rgba(0,212,170,46); border-color: @accent; color: @accent_hi; }
QPushButton:disabled { background-color: rgba(255,255,255,5); border-color: rgba(255,255,255,10); color: #454b5a; }

QPushButton#accent { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 @accent_hi, stop:1 @accent_lo); border: 1px solid @accent_hi; color: #03140f; font-weight: 800; }
QPushButton#accent:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6ff7de, stop:1 @accent); border-color: #6ff7de; }
QPushButton#accent:pressed { background-color: @accent_lo; border-color: @accent_lo; }
QPushButton#accent:disabled { background-color: rgba(255,255,255,8); border-color: rgba(255,255,255,10); color: #454b5a; }

QPushButton#icon { min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; border-radius: 19px; font-size: 16px; }

QPushButton#pill { border-radius: 19px; min-height: 20px; padding: 9px 12px; font-size: 14px; }
QPushButton#pill:checked { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 @accent_hi, stop:1 @accent_lo); border-color: @accent_hi; color: #03140f; font-weight: 800; }
QPushButton#pill:checked:hover { border-color: #ffffff; }

QPushButton#nav { background-color: transparent; border: 1px solid transparent; border-radius: 12px; color: @dim; text-align: left; padding: 11px 14px; font-size: 13px; font-weight: 600; }
QPushButton#nav:hover { background-color: rgba(255,255,255,12); color: @text; }
QPushButton#nav:focus { border-color: rgba(0,212,170,120); }
QPushButton#nav:checked { background-color: rgba(0,212,170,30); border-color: rgba(0,212,170,90); color: @accent_hi; }

QCheckBox { background: transparent; }
QSpinBox, QComboBox { background-color: rgba(0,0,0,70); border: 1px solid rgba(255,255,255,24); border-radius: 10px; color: @text; font-size: 14px; font-weight: 600; padding: 8px 36px 8px 14px; min-height: 24px; }
QSpinBox:hover, QComboBox:hover { background-color: rgba(0,0,0,40); border-color: rgba(255,255,255,50); }
QSpinBox:focus, QComboBox:focus { border-color: @accent_hi; }
QSpinBox:disabled, QComboBox:disabled { color: #454b5a; border-color: rgba(255,255,255,10); }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox::down-arrow { image: none; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid @dim; margin-right: 8px; }
QComboBox::down-arrow:hover { border-top-color: @accent_hi; }
QComboBox QAbstractItemView { background-color: #12151c; border: 1px solid rgba(255,255,255,30); border-radius: 10px; color: @text; selection-background-color: rgba(255,255,255,16); selection-color: @accent_hi; padding: 4px; outline: none; }
QComboBox QAbstractItemView::item { padding: 8px 12px; border-radius: 6px; margin: 1px; }
QComboBox QAbstractItemView::item:hover { background-color: rgba(255,255,255,16); }
QComboBox QAbstractItemView::item:selected { background-color: @accent; color: #03140f; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QLineEdit { background-color: rgba(0,0,0,70); border: 1px solid rgba(255,255,255,24); border-radius: 8px; color: @text; padding: 4px 8px; selection-background-color: @accent; }

QTabWidget::pane { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background-color: rgba(255,255,255,40); border-radius: 4px; min-height: 32px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""

# Stylesheet uses @tokens swapped out below. Editing the palette means changing the
# ACCENT constants at the top, not hunting through the QSS.
STYLESHEET = (_QSS.replace("@accent_hi", ACCENT_HI).replace("@accent_lo", ACCENT_LO).replace("@accent", ACCENT)
              .replace("@text", TEXT).replace("@dim", DIM).replace("@muted", MUTED))


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t), round(a.alpha() + (b.alpha() - a.alpha()) * t))


def make_pen(color, width):
    pen = QPen()
    pen.setBrush(color if isinstance(color, QBrush) else QBrush(QColor(color)))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def fill(painter, color):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color if isinstance(color, QBrush) else QBrush(QColor(color)))


def repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def spaced(label, px=1.2):
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, px)
    label.setFont(font)
    return label


def glow(widget, color=ACCENT, blur=28, alpha=120, dy=0):
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    tint = QColor(color)
    tint.setAlpha(alpha)
    effect.setColor(tint)
    widget.setGraphicsEffect(effect)


def dpi_fraction(dpi, low=100, high=25600):
    # Log scale: 400-3200 is where people actually live; linear would pin the
    # gauge needle at the start and make high DPIs indistinguishable.
    if dpi <= low:
        return 0.0
    return min(1.0, math.log(dpi / low) / math.log(high / low))


def glyph(kind, color, size=18):
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(ratio)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(make_pen(color, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "dash":
        for x, y in ((2, 2), (10, 2), (2, 10), (10, 10)):
            p.drawRoundedRect(QRectF(x, y, 6, 6), 1.8, 1.8)
    elif kind == "dpi":
        p.drawArc(QRectF(2.5, 3.5, 13, 13), -30 * 16, 240 * 16)
        p.drawLine(QPointF(9, 10), QPointF(12.5, 6.5))
    elif kind == "device":
        p.drawRoundedRect(QRectF(4.5, 2, 9, 14), 4.5, 4.5)
        p.drawLine(QPointF(9, 2.5), QPointF(9, 7))
    p.end()
    return pixmap


def nav_icon(kind):
    icon = QIcon()
    icon.addPixmap(glyph(kind, DIM), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(glyph(kind, ACCENT_HI), QIcon.Mode.Normal, QIcon.State.On)
    return icon


class Backdrop(QWidget):
    """Window background: deep gradient with two soft colour haze spots for depth.

    The radial hazes are purely decorative — they sit behind everything and give
    the flat dark surface a sense of dimension without competing with the cards.
    """

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0.0, QColor("#0a0d13"))
        base.setColorAt(1.0, QColor("#06080b"))
        p.fillRect(self.rect(), QBrush(base))
        haze = QRadialGradient(w * 0.86, -30, w * 0.7)
        haze.setColorAt(0.0, QColor(0, 212, 170, 40))
        haze.setColorAt(1.0, QColor(0, 212, 170, 0))
        p.fillRect(self.rect(), QBrush(haze))
        cool = QRadialGradient(w * 0.25, h + 40, w * 0.6)
        cool.setColorAt(0.0, QColor(56, 120, 255, 26))
        cool.setColorAt(1.0, QColor(56, 120, 255, 0))
        p.fillRect(self.rect(), QBrush(cool))


class StatusDot(QWidget):
    COLORS = {"ok": OK, "accent": ACCENT, "bad": BAD, "idle": MUTED}

    def __init__(self, diameter=10):
        super().__init__()
        self._d = diameter
        self._color = QColor(MUTED)
        self._pulse = False
        self._phase = 0.0
        self.setFixedSize(diameter + 14, diameter + 14)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1800)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, value):
        self._phase = float(value)
        self.update()

    def set_state(self, state, pulse=True):
        self._color = QColor(self.COLORS.get(state, MUTED))
        self._pulse = bool(pulse) and state in ("ok", "accent")
        if self._pulse:
            self._anim.start()
        else:
            self._anim.stop()
            self._phase = 0.0
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self._d / 2
        if self._pulse:
            ring = QColor(self._color)
            ring.setAlpha(int(110 * (1 - self._phase)))
            fill(p, ring)
            p.drawEllipse(c, r + 6 * self._phase, r + 6 * self._phase)
        halo = QColor(self._color)
        halo.setAlpha(70)
        fill(p, halo)
        p.drawEllipse(c, r + 2, r + 2)
        fill(p, self._color)
        p.drawEllipse(c, r, r)


class LevelBar(QWidget):
    def __init__(self, height=8):
        super().__init__()
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._shown = 0.0
        self._ticks = []
        self._lo, self._hi = QColor(ACCENT_LO), QColor(ACCENT_HI)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(380)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    def _step(self, value):
        self._shown = float(value)
        self.update()

    def set_fraction(self, fraction):
        self._anim.stop()
        self._anim.setStartValue(self._shown)
        self._anim.setEndValue(max(0.0, min(1.0, float(fraction))))
        self._anim.start()

    def set_tint(self, low, high):
        self._lo, self._hi = QColor(low), QColor(high)
        self.update()

    def set_ticks(self, fractions):
        self._ticks = [float(f) for f in fractions]
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        fill(p, QColor(255, 255, 255, 24 if self.isEnabled() else 12))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        if self._shown > 0.001:
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, self._lo)
            grad.setColorAt(1.0, self._hi)
            fill(p, QBrush(grad))
            p.drawRoundedRect(QRectF(0, 0, max(w * self._shown, h), h), h / 2, h / 2)
        p.setPen(make_pen(QColor(255, 255, 255, 80), 1.0))
        for fraction in self._ticks:
            x = w * fraction
            p.drawLine(QPointF(x, 1), QPointF(x, h - 1))


class DpiGauge(QWidget):
    SWEEP = 270

    def __init__(self):
        super().__init__()
        self.setFixedSize(232, 210)
        self._shown = 0.0
        self._marks = []
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(460)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    def _step(self, value):
        self._shown = float(value)
        self.update()

    def set_dpi(self, dpi):
        # Animated needle: values slide rather than snap, smoother when cycling presets.
        self._anim.stop()
        self._anim.setStartValue(self._shown)
        self._anim.setEndValue(float(dpi))
        self._anim.start()

    def set_marks(self, values):
        self._marks = [int(v) for v in values]
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 + 6
        r = min(w, h) / 2 - 20
        rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        frac = dpi_fraction(self._shown)

        p.setPen(make_pen(QColor(255, 255, 255, 24), 12))
        p.drawArc(rect, 225 * 16, -self.SWEEP * 16)

        for value in self._marks:
            angle = math.radians(225 - self.SWEEP * dpi_fraction(value))
            p.setPen(make_pen(QColor(255, 255, 255, 90), 2))
            p.drawLine(QPointF(cx + (r + 10) * math.cos(angle), cy - (r + 10) * math.sin(angle)),
                       QPointF(cx + (r + 15) * math.cos(angle), cy - (r + 15) * math.sin(angle)))

        if frac > 0.001:
            span = int(-self.SWEEP * frac * 16)
            p.setPen(make_pen(QColor(0, 212, 170, 48), 24))
            p.drawArc(rect, 225 * 16, span)
            grad = QLinearGradient(rect.left(), rect.bottom(), rect.right(), rect.top())
            grad.setColorAt(0.0, QColor(ACCENT_LO))
            grad.setColorAt(0.55, QColor(ACCENT_HI))
            grad.setColorAt(1.0, QColor(CYAN))
            p.setPen(make_pen(QBrush(grad), 12))
            p.drawArc(rect, 225 * 16, span)
            angle = math.radians(225 - self.SWEEP * frac)
            knob = QPointF(cx + r * math.cos(angle), cy - r * math.sin(angle))
            fill(p, QColor(255, 255, 255, 60))
            p.drawEllipse(knob, 9, 9)
            fill(p, QColor(TEXT))
            p.drawEllipse(knob, 4.5, 4.5)

        number = QFont(self.font())
        number.setPixelSize(46)
        number.setWeight(QFont.Weight.ExtraBold)
        p.setFont(number)
        p.setPen(QColor(TEXT) if self._shown >= 1 else QColor(MUTED))
        p.drawText(QRectF(0, cy - 36, w, 54), Qt.AlignmentFlag.AlignCenter,
                   str(int(round(self._shown))) if self._shown >= 1 else "—")
        caption = QFont(self.font())
        caption.setPixelSize(11)
        caption.setWeight(QFont.Weight.Bold)
        caption.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(caption)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(0, cy + 18, w, 16), Qt.AlignmentFlag.AlignCenter, "DPI")


class GlowButton(QPushButton):
    """Checkable button that casts a coloured glow while checked."""

    def __init__(self, text="", color=ACCENT):
        super().__init__(text)
        self._glow = QColor(color)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(self._sync_glow)

    def _sync_glow(self, on):
        if on:
            glow(self, self._glow, blur=26, alpha=140)
        else:
            self.setGraphicsEffect(None)


class Check(QCheckBox):
    def sizeHint(self):
        return QSize(30 + self.fontMetrics().horizontalAdvance(self.text()), 26)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(1, (self.height() - 18) / 2, 18, 18)
        on, hover, live = self.isChecked(), self.underMouse(), self.isEnabled()
        if on and live:
            grad = QLinearGradient(box.topLeft(), box.bottomRight())
            grad.setColorAt(0.0, QColor(ACCENT_HI))
            grad.setColorAt(1.0, QColor(ACCENT_LO))
            fill(p, QBrush(grad))
        else:
            fill(p, QColor(255, 255, 255, 34 if hover else 16))
        p.setPen(make_pen(QColor(255, 255, 255, 60) if not on else QColor(ACCENT_HI), 1.0))
        p.drawRoundedRect(box, 5, 5)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(make_pen(QColor(0, 212, 170, 150), 1.5))
            p.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 7, 7)
        if on:
            path = QPainterPath()
            path.moveTo(box.left() + 4.5, box.top() + 9.5)
            path.lineTo(box.left() + 7.7, box.top() + 12.6)
            path.lineTo(box.left() + 13.5, box.top() + 5.8)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(make_pen(QColor("#03140f") if live else QColor(MUTED), 2.0))
            p.drawPath(path)
        p.setPen(QColor(TEXT) if hover and live else QColor(DIM if live else "#454b5a"))
        p.drawText(QRectF(28, 0, self.width() - 28, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(16)
    label = QLabel(title.upper())
    label.setObjectName("section")
    spaced(label, 1.4)
    layout.addWidget(label)
    return frame, layout


def tile(caption, value_label):
    frame = QFrame()
    frame.setObjectName("tile")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(4)
    label = QLabel(caption.upper())
    label.setObjectName("section")
    spaced(label, 1.2)
    layout.addWidget(label)
    layout.addWidget(value_label)
    return frame


class MouseWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Logitech G Pro X Superlight 2 SE")
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "logitech.png")))
        self._lod = 2
        self._dpi_x = 0
        self._error_text = ""

        self.iface = QDBusInterface(DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, QDBusConnection.sessionBus(), self)
        if not self.iface.isValid():
            QMessageBox.critical(
                None, "Logitech HID++ Control",
                "D-Bus interface not available.\n\nIs the hidpp-daemon service running?",
            )
            sys.exit(1)

        root = Backdrop()
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self._sidebar())

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        self.tabs.addTab(self._dashboard_tab(), "Dashboard")
        self.tabs.addTab(self._dpi_tab(), "DPI & Performance")
        self.tabs.addTab(self._advanced_tab(), "Device")
        self.tabs.currentChanged.connect(self._sync_nav)
        column.addWidget(self.tabs, 1)
        column.addWidget(self._status_strip())
        shell.addWidget(content, 1)

        self._set_status()
        self._refresh_dpi()
        self._refresh_presets()
        self._refresh_profiles()
        self._refresh_device()
        self._refresh_mode()
        self._refresh_battery()
        battery_timer = QTimer(self)
        battery_timer.timeout.connect(self._refresh_battery)
        battery_timer.start(10000)

        self.setFixedSize(*WINDOW_SIZE)
        self._settle_pages()

    def _settle_pages(self):
        # Hidden tab pages keep default 640x480 geometry until first shown; lay them out now.
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            page.setGeometry(0, 0, WINDOW_SIZE[0] - SIDEBAR_W, WINDOW_SIZE[1] - STRIP_H)
            page.layout().activate()

    def _sidebar(self):
        bar = QFrame()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(SIDEBAR_W)
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(20, 24, 20, 20)
        layout.setSpacing(0)

        logo = QFrame()
        logo.setObjectName("logo")
        logo.setFixedSize(56, 56)
        logo_row = QVBoxLayout(logo)
        logo_row.setContentsMargins(0, 0, 0, 0)
        picture = QLabel()
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(Path(__file__).resolve().parent / "logitech.png"))
        if pixmap.isNull():
            picture.setText("G")
            picture.setObjectName("value-accent")
        else:
            picture.setPixmap(pixmap.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
        logo_row.addWidget(picture)
        layout.addWidget(logo)
        layout.addSpacing(14)

        device_name = QLabel("LOGITECH G PRO X SUPERLIGHT 2 SE")
        device_name.setObjectName("device")
        device_name.setWordWrap(True)
        spaced(device_name, 0.8)
        layout.addWidget(device_name)
        layout.addSpacing(10)

        link = QHBoxLayout()
        link.setSpacing(4)
        self.conn_dot = StatusDot(9)
        self.conn_dot.set_state("idle")
        self.conn_label = QLabel("Connecting…")
        self.conn_label.setObjectName("secondary")
        link.addWidget(self.conn_dot)
        link.addWidget(self.conn_label, 1)
        layout.addLayout(link)
        layout.addSpacing(26)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for index, (kind, label) in enumerate((("dash", "Dashboard"), ("dpi", "DPI && Performance"),
                                               ("device", "Device"))):
            button = QPushButton(label)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setIcon(nav_icon(kind))
            button.setIconSize(QSize(18, 18))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self.tabs.setCurrentIndex(i))
            self.nav.addButton(button, index)
            layout.addWidget(button)
            layout.addSpacing(4)
        self.nav.button(0).setChecked(True)
        layout.addStretch()

        chip = QFrame()
        chip.setObjectName("tile")
        chip_layout = QVBoxLayout(chip)
        chip_layout.setContentsMargins(14, 12, 14, 12)
        chip_layout.setSpacing(6)
        caption = QLabel("BATTERY")
        caption.setObjectName("section")
        spaced(caption, 1.2)
        self.header_battery = QLabel("—")
        self.header_battery.setObjectName("value-accent")
        self.header_state = QLabel("")
        self.header_state.setObjectName("secondary")
        self.battery_bar = LevelBar(8)
        chip_layout.addWidget(caption)
        chip_layout.addWidget(self.header_battery)
        chip_layout.addWidget(self.battery_bar)
        chip_layout.addWidget(self.header_state)
        layout.addWidget(chip)
        return bar

    def _sync_nav(self, index):
        button = self.nav.button(index)
        if button:
            button.setChecked(True)

    def _status_strip(self):
        strip = QFrame()
        strip.setObjectName("statusbar")
        strip.setMinimumHeight(STRIP_H)
        row = QHBoxLayout(strip)
        row.setContentsMargins(20, 6, 20, 6)
        row.setSpacing(6)
        self.status_dot = StatusDot(7)
        self.status = QLabel("")
        self.status.setObjectName("section")
        self.status.setWordWrap(True)
        row.addWidget(self.status_dot)
        row.addWidget(self.status, 1)
        return strip

    def _call(self, method, on_done, *args):
        # Async D-Bus call so the UI never blocks while waiting on the daemon.
        watcher = QDBusPendingCallWatcher(self.iface.asyncCall(method, *args), self)
        watcher.finished.connect(lambda w, cb=on_done: self._call_done(w, cb))

    def _call_done(self, watcher, on_done):
        message = QDBusPendingReply(watcher).reply()
        watcher.deleteLater()
        if message.type() == QDBusMessage.MessageType.ErrorMessage:
            self._error(message.errorMessage())
            return
        self._error_text = ""
        self._set_status()
        if on_done:
            on_done(message.arguments())

    def _vars(self, arguments):
        data = arguments[0]
        return {key: (value.value() if hasattr(value, "value") else value) for key, value in data.items()}

    def _set_status(self, message=""):
        self.status.setText(message or "HID++ 2.0 · D-BUS")
        self.status.setObjectName("status" if message else "section")
        repolish(self.status)
        self.status_dot.set_state("bad" if message else "accent", pulse=False)

    def _error(self, message):
        self._error_text = f"{self._error_text}\n{message}".strip()
        self._set_status(self._error_text)

    def _dashboard_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 0)
        layout.setSpacing(28)

        hero, card_layout = card("Current DPI")
        body = QHBoxLayout()
        body.setSpacing(28)
        self.gauge = DpiGauge()
        body.addWidget(self.gauge)

        side = QVBoxLayout()
        side.setSpacing(10)
        top = QHBoxLayout()
        hint = QLabel("SENSOR RESOLUTION")
        hint.setObjectName("section")
        spaced(hint, 1.2)
        refresh = QPushButton("⟳")
        refresh.setObjectName("icon")
        refresh.setToolTip("Refresh")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(self._refresh_dpi)
        top.addWidget(hint)
        top.addStretch()
        top.addWidget(refresh)
        self.dpi_value = QLabel("—")
        self.dpi_value.setObjectName("value-accent")
        self.dpi_bar = LevelBar(10)
        scale = QHBoxLayout()
        low, high = QLabel("100"), QLabel("25600")
        for label in (low, high):
            label.setObjectName("section")
        scale.addWidget(low)
        scale.addStretch()
        scale.addWidget(high)
        side.addStretch()
        side.addLayout(top)
        side.addWidget(self.dpi_value)
        side.addSpacing(6)
        side.addWidget(self.dpi_bar)
        side.addLayout(scale)
        side.addStretch()
        body.addLayout(side, 1)
        card_layout.addLayout(body)
        layout.addWidget(hero)

        overview, card_layout = card("Overview")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.mode_tile = QLabel("—")
        self.profile_tile = QLabel("—")
        self.lod_tile = QLabel("—")
        for caption, label in (("Control mode", self.mode_tile), ("Active profile", self.profile_tile),
                               ("Lift-off distance", self.lod_tile)):
            label.setObjectName("readout")
            row.addWidget(tile(caption, label), 1)
        card_layout.addLayout(row)
        layout.addWidget(overview)

        layout.addStretch()
        return page

    def _dpi_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 0)
        layout.setSpacing(28)

        presets_card, card_layout = card("Presets")
        self.preset_row = QHBoxLayout()
        self.preset_row.setSpacing(12)
        card_layout.addLayout(self.preset_row)
        self.presets = QButtonGroup(self)
        self.presets.setExclusive(True)
        layout.addWidget(presets_card)

        custom_card, card_layout = card("Custom")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        self.custom_dpi.setSuffix(" DPI")
        self.custom_dpi.setToolTip("Any value from 100 to 25600 in steps of 50")
        self.custom_dpi.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.custom_dpi.setMinimumHeight(44)
        self.lod_combo = QComboBox()
        for lod in (1, 2, 3):
            self.lod_combo.addItem(f"LOD {lod}", lod)
        self.lod_combo.setToolTip("Lift-off distance")
        self.lod_combo.setMinimumHeight(44)
        apply_button = QPushButton("Apply")
        apply_button.setObjectName("accent")
        apply_button.setMinimumHeight(44)
        apply_button.setMinimumWidth(96)
        apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        glow(apply_button, ACCENT, blur=26, alpha=90, dy=3)
        apply_button.clicked.connect(self._apply_custom)
        row.addWidget(self.custom_dpi, 1)
        row.addWidget(self.lod_combo)
        row.addWidget(apply_button)
        card_layout.addLayout(row)
        self.persist_check = Check("Persist DPI in host mode")
        self.persist_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.persist_check.setToolTip("Keep host mode so the value survives until the mouse is unplugged")
        # Persist only matters in host mode; sync state when the mode changes.
        self.persist_check.setChecked(True)
        self._sync_persist_checkbox("host")
        card_layout.addWidget(self.persist_check)
        layout.addWidget(custom_card)

        layout.addStretch()
        return page

    def _refresh_dpi(self):
        self._call("GetDPI", self._dpi_reply)

    def _dpi_reply(self, arguments):
        data = self._vars(arguments)
        self._dpi_x = data.get("dpi_x", 0)
        self._lod = data.get("lod") or 2
        self.dpi_value.setText(f"X {data.get('dpi_x', 0)} · Y {data.get('dpi_y', 0)} · LOD {data.get('lod', 0)}")
        self.gauge.set_dpi(int(self._dpi_x or 0))
        self.dpi_bar.set_fraction(dpi_fraction(int(self._dpi_x or 0)))
        self.lod_tile.setText(f"LOD {data.get('lod', 0)}")
        self.lod_combo.blockSignals(True)
        self.lod_combo.setCurrentIndex(max(0, self.lod_combo.findData(self._lod)))
        self.lod_combo.blockSignals(False)
        self._highlight_preset()

    def _refresh_presets(self):
        self._call("GetDPIPresets", self._presets_reply)

    def _presets_reply(self, arguments):
        values = [int(value) for value in arguments[0]] if arguments else []
        if not values:
            values = [400, 800, 1600, 3200]
        while self.preset_row.count():
            item = self.preset_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for value in values:
            button = GlowButton(str(value))
            button.setObjectName("pill")
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setToolTip(f"Set {value} DPI")
            button.clicked.connect(lambda _=False, dpi=value: self._write_dpi(dpi))
            self.presets.addButton(button, value)
            self.preset_row.addWidget(button)
        self.gauge.set_marks(values)
        self.dpi_bar.set_ticks([dpi_fraction(v) for v in values])
        self._highlight_preset()

    def _highlight_preset(self):
        for button in self.presets.buttons():
            button.setChecked(self.presets.id(button) == self._dpi_x)

    def _write_dpi(self, dpi):
        # Persist checkbox keeps host mode so the value survives unplug; otherwise
        # writes are volatile and revert when the mouse switches back to onboard.
        method = "SetDPIPersistent" if self.persist_check.isChecked() else "SetDPI"
        lod = int(self.lod_combo.currentData() or self._lod)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected {method}({dpi}, {lod})")
                return
            self._refresh_dpi()
        self._call(method, done, int(dpi), lod)

    def _apply_custom(self):
        self._write_dpi(self.custom_dpi.value())

    def _combo(self, tip):
        combo = QComboBox()
        # Width comes from the grid column, never the longest item, so the card cannot overflow.
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        combo.setMinimumHeight(44)
        combo.setToolTip(tip)
        return combo

    def _advanced_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 0)
        layout.setSpacing(28)

        mode_card, card_layout = card("Mode and Profile")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)
        grid.setContentsMargins(0, 0, 0, 0)

        mode_label = QLabel("CONTROL MODE")
        mode_label.setObjectName("section")
        spaced(mode_label, 1.2)
        profile_label = QLabel("ACTIVE PROFILE")
        profile_label.setObjectName("section")
        spaced(profile_label, 1.2)
        self.mode_combo = self._combo("Onboard keeps settings on the mouse; Host lets this app drive it")
        self.mode_combo.addItem("Onboard (stored on mouse)", "onboard")
        self.mode_combo.addItem("Host (controlled by PC)", "host")
        # Default to host mode so DPI writes are accepted; onboard mode returns
        # Busy for any DPI write and blocks control from this app.
        self.mode_combo.setCurrentIndex(self.mode_combo.findData("host"))
        self.mode_combo.currentIndexChanged.connect(self._mode_selected)
        self.profile_combo = self._combo("Onboard profile slot")
        for index in range(1, 6):
            self.profile_combo.addItem(f"Profile {index}", index - 1)
        self.profile_combo.currentIndexChanged.connect(self._profile_selected)

        grid.addWidget(mode_label, 0, 0)
        grid.addWidget(profile_label, 0, 1)
        grid.addWidget(self.mode_combo, 1, 0)
        grid.addWidget(self.profile_combo, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card_layout.addLayout(grid)
        layout.addWidget(mode_card)

        device_card, card_layout = card("Device")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.model_value = QLabel("—")
        self.firmware_value = QLabel("—")
        for caption, label in (("Model", self.model_value), ("Firmware", self.firmware_value)):
            label.setObjectName("readout")
            row.addWidget(tile(caption, label), 1)
        card_layout.addLayout(row)
        layout.addWidget(device_card)

        layout.addStretch()
        return page

    def _refresh_mode(self):
        self._call("GetMode", self._mode_reply)

    def _mode_reply(self, arguments):
        mode = arguments[0] if arguments else "unknown"
        index = self.mode_combo.findData(mode)
        self.mode_tile.setText({"onboard": "Onboard", "host": "Host"}.get(mode, "Unknown"))
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentIndex(index)
        self.mode_combo.blockSignals(False)
        # Host mode is required for DPI writes — onboard rejects them with Busy.
        # If the mouse is not already in host mode, switch it automatically so
        # the DPI tab works out of the box.
        if mode != "host":
            self._call("SetMode", lambda _: self._refresh_mode(), "host")
        self._sync_persist_checkbox(mode)

    def _mode_selected(self, index):
        if index < 0:
            return
        mode = self.mode_combo.itemData(index)
        self._sync_persist_checkbox(mode)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected SetMode({mode})")
                return
            self._refresh_mode()
        self._call("SetMode", done, mode)

    def _sync_persist_checkbox(self, mode):
        # Persist only makes sense in host mode. In onboard mode the mouse
        # rejects DPI writes outright, so the checkbox is disabled and cleared.
        is_host = mode == "host"
        self.persist_check.setEnabled(is_host)
        if not is_host:
            self.persist_check.setChecked(False)

    def _refresh_profiles(self):
        self._call("GetProfiles", self._profiles_reply)

    def _profiles_reply(self, arguments):
        data = self._vars(arguments)
        index = self.profile_combo.findData(int(data.get("active") or 0))
        self.profile_tile.setText(f"Profile {int(data.get('active') or 0) + 1}")
        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentIndex(max(0, index))
        self.profile_combo.blockSignals(False)

    def _profile_selected(self, index):
        if index < 0:
            return
        profile = self.profile_combo.itemData(index)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected SetActiveProfile({profile})")
                return
            self._refresh_profiles()
        self._call("SetActiveProfile", done, profile)

    def _refresh_device(self):
        self._call("GetDeviceInfo", self._device_reply)

    def _device_reply(self, arguments):
        data = self._vars(arguments)
        self.model_value.setText(f"0x{int(data.get('model_id', 0)):04X}")
        self.firmware_value.setText(str(data.get("fw_version", "unknown")))

    def _refresh_battery(self):
        self._call("GetBattery", self._battery_reply)

    def _battery_reply(self, arguments):
        # Bar tint shifts with level (red <20, amber <40, teal otherwise) so low
        # charge is readable at a glance without reading the percent.
        data = self._vars(arguments)
        level = data.get("level", -1)
        connected = bool(data.get("connected")) and 0 <= level <= 100
        if connected:
            charging = bool(data.get("charging"))
            self.header_battery.setText(f"{level}%")
            self.header_battery.setObjectName("value-accent")
            self.header_state.setText("⚡ Charging" if charging else "Discharging")
            if charging:
                self.battery_bar.set_tint(ACCENT, CYAN)
            elif level < 20:
                self.battery_bar.set_tint("#b91c1c", BAD)
            elif level < 40:
                self.battery_bar.set_tint("#b45309", AMBER)
            else:
                self.battery_bar.set_tint(ACCENT_LO, ACCENT_HI)
            self.battery_bar.set_fraction(level / 100)
            self.conn_dot.set_state("ok")
            self.conn_label.setText("Connected")
        else:
            self.header_battery.setText("—")
            self.header_battery.setObjectName("secondary")
            self.header_state.setText("Disconnected")
            self.battery_bar.set_fraction(0)
            self.conn_dot.set_state("bad")
            self.conn_label.setText("Disconnected")
        repolish(self.header_battery)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = MouseWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
