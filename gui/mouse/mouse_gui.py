"""
Logitech G Pro X Superlight 2 SE — PyQt6 control GUI (v2).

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
"""
import math
import sys
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from PyQt6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath,
                         QPalette, QPen, QRadialGradient)
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                             QSizePolicy, QSpinBox, QStyledItemDelegate, QTabWidget, QVBoxLayout, QWidget)

DBUS_NAME = "com.logitech.HIDppDaemon"
DBUS_PATH = "/com/logitech/HIDppDaemon"
DBUS_INTERFACE = "com.logitech.HIDppDaemon"

WINDOW_WIDTH, WINDOW_HEIGHT = 880, 670
SIDEBAR_WIDTH, STATUS_HEIGHT = 240, 34

ACCENT = "#00d4aa"
ACCENT_BRIGHT = "#35f0c8"
ACCENT_DEEP = "#00b894"
ON_ACCENT = "#03140f"
TEXT = "#eef2f7"
TEXT_SOFT = "#aab5c6"
TEXT_MUTED = "#7c889b"
TEXT_OFF = "#4d586b"
LINK_UP, LINK_DOWN, WARN = "#35e08a", "#ff5d6c", "#ffb547"

KEYBOARD_FOCUS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                  Qt.FocusReason.ShortcutFocusReason)

STYLESHEET = """
QWidget { font-family: "Inter", "Ubuntu", "Cantarell", "Noto Sans"; }
QMainWindow { background-color: #07090d; }
QLabel { color: #eef2f7; font-size: 13px; font-weight: 400; background: transparent; }
QLabel#section { color: #7c889b; font-size: 11px; font-weight: 700; }
QLabel#section[tone="idle"] { color: #6fae9f; }
QLabel#section[role="title"] { color: #cbd5e4; font-size: 12px; }
QLabel#device { color: #eef2f7; font-size: 15px; font-weight: 800; }
QLabel#value { color: #eef2f7; font-size: 22px; font-weight: 700; }
QLabel#value-accent { color: #00d4aa; font-size: 22px; font-weight: 700; }
QLabel#value-accent[role="hero"] { font-size: 36px; font-weight: 800; }
QLabel#secondary[role="hero"] { color: #4d586b; font-size: 36px; font-weight: 800; }
QLabel#value-accent[role="detail"] { color: #aab5c6; font-size: 13px; font-weight: 600; }
QLabel#secondary { color: #aab5c6; }
QLabel#value-accent[level="warn"] { color: #ffb547; }
QLabel#value-accent[level="low"] { color: #ff5d6c; }
QLabel#value-accent:disabled, QLabel#secondary:disabled { color: #4d586b; }
QLabel#status { color: #ff6b7a; font-size: 11px; font-weight: 700; }
QLabel#info { color: #eef2f7; font-size: 15px; font-weight: 600; }
QFrame#card { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #161e2b, stop:1 #0f141e);
              border: 1px solid #232c3c; border-radius: 14px; }
QFrame#card:hover { border-color: #314056; }
QFrame#divider { background-color: #232c3c; border: none; }
QFrame#statusbar { background-color: #06080c; border: none; border-top: 1px solid #1a2130; }
QSpinBox#dpi { background-color: #0a0e15; border: 1px solid #263042; border-radius: 10px; color: #eef2f7;
               font-size: 17px; font-weight: 700; padding: 0 8px; selection-background-color: #00d4aa;
               selection-color: #03140f; }
QSpinBox#dpi:hover { border-color: #3a4960; }
QSpinBox#dpi:focus { border-color: #00d4aa; }
QSpinBox#dpi:disabled { color: #4d586b; }
QSpinBox#dpi::up-button, QSpinBox#dpi::down-button { width: 0; border: none; }
QComboBox { background-color: #0a0e15; border: 1px solid #263042; border-radius: 10px; color: #eef2f7;
            font-size: 13px; font-weight: 600; padding: 0 2px 0 14px; }
QComboBox:hover { border-color: #3a4960; background-color: #0d121b; }
QComboBox:focus, QComboBox:on { border-color: #00d4aa; }
QComboBox:disabled { color: #4d586b; }
QComboBox::drop-down { border: none; width: 30px; }
QComboBox::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView { background-color: #121926; border: 1px solid #2c3a4e; color: #eef2f7;
                              padding: 4px; outline: none; selection-background-color: #12413a;
                              selection-color: #35f0c8; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; }
QTabWidget::pane { border: none; background: transparent; }
QToolTip { background-color: #182030; color: #eef2f7; border: 1px solid #2c3a4e; padding: 6px 8px; font-size: 12px; }
QMessageBox { background-color: #10151f; }
QMessageBox QPushButton { background-color: #182030; color: #eef2f7; border: 1px solid #2c3a4e;
                          border-radius: 8px; padding: 6px 18px; }
QMessageBox QPushButton:hover { border-color: #00d4aa; }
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
    """Painted push button. Kinds: pill, primary, step, icon, nav."""

    def __init__(self, text="", kind="step"):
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
        if self.kind == "icon":
            return QSize(34, 34)
        if self.kind == "step":
            return QSize(40, 40)
        metrics = QFontMetrics(sized_font(self, 13, QFont.Weight.Bold))
        return QSize(metrics.horizontalAdvance(self.text().replace("&&", "&")) + 40, 46)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = antialiased(self)
        enabled, checked, down = self.isEnabled(), self.isChecked(), self.isDown()
        hover = self.hover.value if enabled else 0.0
        if self.kind == "nav":
            self._paint_nav(painter, checked, hover)
            return
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if self.kind == "icon":
            rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        radius = rect.height() / 2 if self.kind == "pill" else 10
        filled = enabled and (checked or self.kind == "primary")

        if filled:
            bloom(painter, rect, radius, ACCENT, 0.8 + 0.5 * hover)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, QColor(ACCENT_DEEP if down else ACCENT_BRIGHT))
            gradient.setColorAt(1, QColor(ACCENT_DEEP if down else ACCENT).lighter(100 + int(8 * hover)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            ink = QColor(ON_ACCENT)
        else:
            fill = tint("#ffffff", 4 if down else 9 + 12 * hover) if enabled else tint("#ffffff", 4)
            edge = tint(ACCENT, 150 * hover) if hover > 0.5 else tint("#ffffff", 28 + 40 * hover)
            if checked:
                edge = tint(ACCENT, 90)
            painter.setPen(QPen(edge if enabled or checked else tint("#ffffff", 16), 1))
            painter.setBrush(fill)
            ink = QColor(TEXT if hover > 0.5 else TEXT_SOFT) if enabled else QColor(TEXT_OFF)
        painter.drawRoundedRect(rect, radius, radius)

        if self.keyboard_focus:
            painter.setPen(QPen(QColor(TEXT), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), radius + 2.5, radius + 2.5)

        if down:
            rect.translate(0, 1)
        if self.kind == "icon":
            self._paint_refresh(painter, rect.center(), ink)
        elif self.kind == "step":
            painter.setPen(QPen(ink, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            center = rect.center()
            painter.drawLine(QPointF(center.x() - 5, center.y()), QPointF(center.x() + 5, center.y()))
            if self.text() == "+":
                painter.drawLine(QPointF(center.x(), center.y() - 5), QPointF(center.x(), center.y() + 5))
        else:
            painter.setPen(ink)
            painter.setFont(sized_font(self, 14 if self.kind == "pill" else 13, QFont.Weight.Bold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())

    def _paint_refresh(self, painter, center, ink):
        painter.save()
        painter.translate(center)
        painter.rotate(120 * self.hover.value)
        painter.setPen(QPen(ink, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(-7, -7, 14, 14), 50 * 16, 280 * 16)
        head = QPainterPath(QPointF(7.4, -7.4))
        head.lineTo(6.6, -1.6)
        head.lineTo(1.4, -4.8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPath(head)
        painter.restore()

    def _paint_nav(self, painter, checked, hover):
        rect = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        painter.setPen(QPen(QColor(TEXT), 1.2) if self.keyboard_focus else Qt.PenStyle.NoPen)
        if checked:
            gradient = QLinearGradient(rect.topLeft(), rect.topRight())
            gradient.setColorAt(0, tint(ACCENT, 52))
            gradient.setColorAt(1, tint(ACCENT, 8))
            painter.setBrush(gradient)
        else:
            painter.setBrush(tint("#ffffff", 14 * hover))
        painter.drawRoundedRect(rect, 10, 10)
        if checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ACCENT))
            painter.drawRoundedRect(QRectF(rect.left(), rect.top() + 9, 3, rect.height() - 18), 1.5, 1.5)
        painter.setPen(QColor(TEXT if checked or hover > 0.5 else TEXT_MUTED))
        painter.setFont(sized_font(self, 13, QFont.Weight.Bold if checked else QFont.Weight.DemiBold))
        painter.drawText(rect.adjusted(16, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, self.text().replace("&&", "&"))


class Switch(QCheckBox):
    """QCheckBox drawn as a sliding switch; checked state and signals are Qt's own."""

    def __init__(self, text):
        super().__init__(text)
        self.knob = Tween(self)
        self.keyboard_focus = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def focusInEvent(self, event):
        self.keyboard_focus = event.reason() in KEYBOARD_FOCUS
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.keyboard_focus = False
        super().focusOutEvent(event)

    def checkStateSet(self):
        super().checkStateSet()
        self.knob.to(1.0 if self.isChecked() else 0.0)

    def nextCheckState(self):
        super().nextCheckState()
        self.knob.to(1.0 if self.isChecked() else 0.0)

    def hitButton(self, position):
        return self.rect().contains(position)

    def sizeHint(self):
        metrics = QFontMetrics(sized_font(self, 13))
        return QSize(58 + metrics.horizontalAdvance(self.text()), 30)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = antialiased(self)
        position = self.knob.value
        track = QRectF(3, (self.height() - 22) / 2, 40, 22)
        if self.isChecked():
            bloom(painter, track, 11, ACCENT, 0.6)
        off, on = QColor("#222b3b"), QColor(ACCENT)
        mix = QColor(int(off.red() + (on.red() - off.red()) * position),
                     int(off.green() + (on.green() - off.green()) * position),
                     int(off.blue() + (on.blue() - off.blue()) * position))
        painter.setPen(QPen(QColor(TEXT), 1.4) if self.keyboard_focus else Qt.PenStyle.NoPen)
        painter.setBrush(mix)
        painter.drawRoundedRect(track, 11, 11)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ON_ACCENT if position > 0.5 else TEXT_SOFT))
        painter.drawEllipse(QPointF(track.left() + 11 + 18 * position, track.center().y()), 8, 8)
        painter.setPen(QColor(TEXT if self.isChecked() or self.underMouse() else TEXT_SOFT))
        painter.setFont(sized_font(self, 13))
        painter.drawText(QRectF(54, 0, self.width() - 54, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())


class Combo(QComboBox):
    def __init__(self):
        super().__init__()
        # the default menu delegate ignores ::item rules
        self.setItemDelegate(QStyledItemDelegate(self))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = antialiased(self)
        color = ACCENT if self.hasFocus() or self.underMouse() else TEXT_SOFT
        painter.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 19, self.height() / 2 - 2
        painter.drawPolyline([QPointF(x - 4.5, y), QPointF(x, y + 4.5), QPointF(x + 4.5, y)])


class DpiGauge(QWidget):
    """Logarithmic dial: every doubling of DPI covers the same arc, so factory presets sit evenly."""

    LOW, HIGH = 100, 25600

    def __init__(self):
        super().__init__()
        self.value = 0
        self.presets = []
        self.sweep = Tween(self, duration=420)
        self.setMinimumSize(300, 188)

    @classmethod
    def fraction(cls, dpi):
        if dpi <= 0:
            return 0.0
        return max(0.0, min(1.0, math.log(dpi / cls.LOW) / math.log(cls.HIGH / cls.LOW)))

    def set_value(self, dpi):
        self.value = int(dpi)
        self.sweep.to(self.fraction(self.value))
        self.update()

    def set_presets(self, values):
        self.presets = list(values)
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        radius = 80.0
        center = QPointF(self.width() / 2, 30 + radius)
        arc = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)

        def point(fraction, distance):
            angle = math.radians(225 - 270 * fraction)
            return QPointF(center.x() + distance * math.cos(angle), center.y() - distance * math.sin(angle))

        def stroke(color, width, share):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(arc, 225 * 16, int(-270 * 16 * share))

        halo = QRadialGradient(center, radius)
        halo.setColorAt(0, tint(ACCENT, 34))
        halo.setColorAt(1, tint(ACCENT, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, radius, radius)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        stroke(QColor("#202a3a"), 9, 1.0)
        share = self.sweep.value
        if share > 0:
            stroke(tint(ACCENT, 28), 19, share)
            stroke(tint(ACCENT, 60), 14, share)
            gradient = QLinearGradient(arc.bottomLeft(), arc.topRight())
            gradient.setColorAt(0, QColor(ACCENT_DEEP))
            gradient.setColorAt(1, QColor("#5ff7e0"))
            painter.setPen(QPen(gradient, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(arc, 225 * 16, int(-270 * 16 * share))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(point(share, radius), 3.2, 3.2)

        def label(fraction, text, color, distance=radius + 22):
            spot = point(fraction, distance)
            painter.setPen(QColor(color))
            painter.drawText(QRectF(spot.x() - 24, spot.y() - 8, 48, 16), Qt.AlignmentFlag.AlignCenter, text)

        painter.setFont(sized_font(self, 10, QFont.Weight.Bold))
        for preset in self.presets:
            fraction = self.fraction(preset)
            active = preset == self.value
            painter.setPen(QPen(QColor(ACCENT if active else "#46546b"), 2))
            painter.drawLine(point(fraction, radius + 8), point(fraction, radius + 12))
            label(fraction, f"{preset / 1000:g}k" if preset >= 1000 else str(preset),
                  ACCENT_BRIGHT if active else TEXT_MUTED)
        label(0.0, str(self.LOW), TEXT_OFF, radius + 20)
        label(1.0, f"{self.HIGH / 1000:g}k", TEXT_OFF, radius + 20)

        painter.setPen(QColor(TEXT if self.value else TEXT_OFF))
        painter.setFont(sized_font(self, 46, QFont.Weight.ExtraBold, -1.0))
        painter.drawText(QRectF(center.x() - radius, center.y() - 34, radius * 2, 54),
                         Qt.AlignmentFlag.AlignCenter, str(self.value) if self.value else "—")
        painter.setPen(QColor(TEXT_MUTED))
        painter.setFont(sized_font(self, 11, QFont.Weight.Bold, 3.0))
        painter.drawText(QRectF(center.x() - radius, center.y() + 22, radius * 2, 18),
                         Qt.AlignmentFlag.AlignCenter, "DPI")


class BatteryBar(QWidget):
    def __init__(self):
        super().__init__()
        self.level = -1
        self.charging = False
        self.fill = Tween(self, duration=420)
        self.setFixedHeight(8)

    def set_state(self, level, charging):
        self.level, self.charging = level, charging
        self.fill.to(max(0, level) / 100)
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#1d2635"))
        painter.drawRoundedRect(QRectF(self.rect()), 4, 4)
        if self.level < 0:
            return
        color = {"ok": ACCENT, "warn": WARN, "low": LINK_DOWN}[battery_tone(self.level, self.charging)]
        painter.setOpacity(1.0 if self.isEnabled() else 0.3)
        width = max(8.0, self.width() * self.fill.value)
        gradient = QLinearGradient(0, 0, width, 0)
        gradient.setColorAt(0, QColor(color).darker(140))
        gradient.setColorAt(1, QColor(color).lighter(115))
        painter.setBrush(gradient)
        painter.drawRoundedRect(QRectF(0, 0, width, self.height()), 4, 4)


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


class MouseArt(QWidget):
    def __init__(self):
        super().__init__()
        self.live = False
        self.setFixedHeight(158)

    def set_live(self, live):
        self.live = live
        self.update()

    def paintEvent(self, event):
        painter = antialiased(self)
        cx, top = self.width() / 2, 10.0
        glow = QRadialGradient(QPointF(cx, top + 70), 76)
        glow.setColorAt(0, tint(ACCENT if self.live else TEXT_OFF, 70))
        glow.setColorAt(1, tint(ACCENT, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, top + 70), 76, 76)

        body = QPainterPath(QPointF(cx, top))
        body.cubicTo(cx + 30, top, cx + 40, top + 18, cx + 38, top + 48)
        body.cubicTo(cx + 36, top + 70, cx + 42, top + 88, cx + 40, top + 104)
        body.cubicTo(cx + 37, top + 128, cx + 22, top + 140, cx, top + 140)
        body.cubicTo(cx - 22, top + 140, cx - 37, top + 128, cx - 40, top + 104)
        body.cubicTo(cx - 42, top + 88, cx - 36, top + 70, cx - 38, top + 48)
        body.cubicTo(cx - 40, top + 18, cx - 30, top, cx, top)
        shell = QLinearGradient(cx - 40, top, cx + 40, top + 140)
        shell.setColorAt(0, QColor("#283246"))
        shell.setColorAt(1, QColor("#0d121b"))
        painter.setBrush(shell)
        painter.setPen(QPen(tint(ACCENT, 170) if self.live else tint("#ffffff", 45), 1.4))
        painter.drawPath(body)

        painter.setPen(QPen(tint("#ffffff", 45), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(cx, top + 2), QPointF(cx, top + 18))
        painter.drawLine(QPointF(cx, top + 44), QPointF(cx, top + 58))
        seam = QPainterPath(QPointF(cx - 38, top + 52))
        seam.quadTo(cx, top + 66, cx + 38, top + 52)
        painter.drawPath(seam)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT if self.live else TEXT_OFF))
        painter.drawRoundedRect(QRectF(cx - 3.5, top + 20, 7, 22), 3.5, 3.5)


class Pages(QTabWidget):
    """Page stack driven by the sidebar; stock size hints would still reserve the hidden tab bar."""

    def sizeHint(self):
        return self._largest(page.sizeHint() for page in map(self.widget, range(self.count())))

    def minimumSizeHint(self):
        return self._largest(page.minimumSizeHint() for page in map(self.widget, range(self.count())))

    def _largest(self, sizes):
        result = QSize(0, 0)
        for size in sizes:
            result = result.expandedTo(size)
        return result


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
    """Single elided line: a long or stacked error must never resize the fixed window."""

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
        lines = [line for line in self.text().splitlines() if line]
        shown = lines[-1] if lines else ""
        if len(lines) > 1:
            shown = f"{len(lines)} errors, latest: {shown}"
        painter.setPen(color)
        painter.setFont(self.font())
        room = self.width() - 16
        painter.drawText(QRect(16, 0, room, self.height()), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(shown, Qt.TextElideMode.ElideRight, room))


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


class MouseWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Logitech G Pro X Superlight 2 SE")
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "logitech.png")))
        self._lod = 2
        self._dpi_x = 0
        self._error_text = ""
        self._mode_init_done = False

        self.iface = QDBusInterface(DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, QDBusConnection.sessionBus(), self)
        if not self.iface.isValid():
            QMessageBox.critical(
                None, "Logitech HID++ Control",
                "D-Bus interface not available.\n\nIs the hidpp-daemon service running?",
            )
            sys.exit(1)

        root = Backdrop()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        column.addLayout(body, 1)
        body.addWidget(self._sidebar())

        self.tabs = Pages()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._dpi_tab(), "DPI")
        self.tabs.addTab(self._advanced_tab(), "Advanced")
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(lambda index: self.nav.button(index).setChecked(True))
        body.addWidget(self.tabs, 1)

        status_bar = QFrame()
        status_bar.setObjectName("statusbar")
        status_bar.setFixedHeight(STATUS_HEIGHT)
        status_row = QHBoxLayout(status_bar)
        status_row.setContentsMargins(20, 0, 20, 0)
        self.status = StatusLine("")
        self.status.setObjectName("section")
        status_row.addWidget(self.status)
        column.addWidget(status_bar)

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

        root.layout().activate()
        hint = root.sizeHint()
        self.setFixedSize(max(WINDOW_WIDTH, hint.width()), max(WINDOW_HEIGHT, hint.height()))
        self._lay_out_pages()

    def _lay_out_pages(self):
        # a tab page that was never shown keeps a 640x480 placeholder with its cards stacked at (0,0)
        size = QSize(self.width() - SIDEBAR_WIDTH, self.height() - STATUS_HEIGHT)
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            page.resize(size)
            page.layout().activate()

    def _sidebar(self):
        panel = Sidebar()
        panel.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 24, 22, 20)
        layout.setSpacing(10)

        device_name = QLabel("LOGITECH G PRO X SUPERLIGHT 2 SE")
        device_name.setObjectName("device")
        device_name.setWordWrap(True)
        layout.addWidget(spaced(device_name, 0.6))
        self.art = MouseArt()
        layout.addWidget(self.art)
        self.link = LinkIndicator()
        layout.addWidget(self.link)
        layout.addSpacing(6)

        layout.addWidget(section_label("BATTERY"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.header_battery = QLabel("—")
        self.header_battery.setObjectName("value-accent")
        self.header_battery.setProperty("role", "hero")
        self.header_state = QLabel("")
        self.header_state.setObjectName("secondary")
        row.addWidget(self.header_battery)
        self.header_state.setContentsMargins(0, 0, 0, 7)
        row.addWidget(self.header_state, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch()
        layout.addLayout(row)
        self.battery_bar = BatteryBar()
        layout.addWidget(self.battery_bar)
        layout.addStretch()

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for index, text in enumerate(("DPI && Performance", "Device && Profiles")):
            button = Button(text, "nav")
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, page=index: self.tabs.setCurrentIndex(page))
            self.nav.addButton(button, index)
            layout.addWidget(button)
        self.nav.button(0).setChecked(True)
        return panel

    def _call(self, method, on_done, *args):
        watcher = QDBusPendingCallWatcher(self.iface.asyncCall(method, *args), self)
        watcher.finished.connect(lambda w, cb=on_done: self._call_done(w, cb))

    def _call_done(self, watcher, on_done):
        message = QDBusPendingReply(watcher).reply()
        watcher.deleteLater()
        if message.type() == QDBusMessage.MessageType.ErrorMessage:
            self._error(message.errorMessage())
            if on_done == self._battery_reply:
                # Daemon gone — update battery UI to disconnected state
                self.header_battery.setText("—")
                self.header_battery.setObjectName("secondary")
                self.header_battery.setProperty("level", "")
                restyle(self.header_battery)
                self.header_state.setText("Disconnected")
                self.battery_bar.set_state(-1, False)
                self.link.set_state("off", "No reply from daemon")
                self.art.set_live(False)
                self._set_battery_fresh(False)
            self._highlight_preset()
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
        self.status.setToolTip(message)
        self.status.setObjectName("status" if message else "section")
        self.status.setProperty("tone", "error" if message else "idle")
        restyle(self.status)

    def _error(self, message):
        self._error_text = f"{self._error_text}\n{message}".strip()
        self._set_status(self._error_text)

    def _page(self):
        page = Page()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(28)
        return page, layout

    def _dpi_tab(self):
        page, layout = self._page()

        dpi_card, card_layout = card("Current DPI")
        card_layout.setSpacing(0)
        refresh = Button("⟳", "icon")
        refresh.setToolTip("Refresh")
        refresh.clicked.connect(self._refresh_dpi)
        dpi_card.header.addWidget(refresh)
        self.gauge = DpiGauge()
        card_layout.addWidget(self.gauge)
        self.dpi_value = QLabel("—")
        self.dpi_value.setObjectName("value-accent")
        self.dpi_value.setProperty("role", "detail")
        self.dpi_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.dpi_value)
        layout.addWidget(dpi_card)

        presets_card, card_layout = card("Presets")
        self.preset_row = QHBoxLayout()
        self.preset_row.setSpacing(4)
        self.preset_row.addStrut(46)
        card_layout.addLayout(self.preset_row)
        self.presets = QButtonGroup(self)
        self.presets.setExclusive(True)
        layout.addWidget(presets_card)

        custom_card, card_layout = card("Custom")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.custom_dpi = QSpinBox()
        self.custom_dpi.setObjectName("dpi")
        self.custom_dpi.setRange(100, 25600)
        self.custom_dpi.setSingleStep(50)
        self.custom_dpi.setValue(1600)
        self.custom_dpi.setSuffix(" DPI")
        self.custom_dpi.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.custom_dpi.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.custom_dpi.setFixedHeight(42)
        self.custom_dpi.setToolTip("100 to 25600. Press Apply to send it to the mouse.")
        minus, plus = Button("−", "step"), Button("+", "step")
        for button, steps in ((minus, -1), (plus, 1)):
            button.setAutoRepeat(True)
            button.setToolTip(f"{'Raise' if steps > 0 else 'Lower'} by 50")
            button.clicked.connect(lambda _=False, count=steps: self.custom_dpi.stepBy(count))
        self.lod_combo = Combo()
        for lod in (1, 2, 3):
            self.lod_combo.addItem(f"LOD {lod}", lod)
        self.lod_combo.setFixedSize(108, 42)
        self.lod_combo.setToolTip("Lift-off distance, sent with the next DPI change")
        apply_button = Button("Apply", "primary")
        apply_button.setObjectName("accent")
        apply_button.setMinimumWidth(104)
        apply_button.setFixedHeight(50)
        apply_button.clicked.connect(self._apply_custom)
        row.addWidget(minus)
        row.addWidget(self.custom_dpi, 1)
        row.addWidget(plus)
        row.addSpacing(8)
        row.addWidget(self.lod_combo)
        row.addWidget(apply_button)
        card_layout.addLayout(row)
        self.persist_check = Switch("Persist DPI in host mode")
        self.persist_check.setToolTip("Writes with SetDPIPersistent and keeps the mouse in host mode")
        # Default to checked since we default to Host mode
        self.persist_check.setChecked(True)
        card_layout.addWidget(self.persist_check, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(custom_card)

        layout.addStretch()
        return page

    def _refresh_dpi(self):
        self._call("GetDPI", self._dpi_reply)

    def _dpi_reply(self, arguments):
        data = self._vars(arguments)
        self._dpi_x = data.get("dpi_x", 0)
        self._lod = data.get("lod") or 2
        self.gauge.set_value(self._dpi_x)
        self.dpi_value.setText(f"X {data.get('dpi_x', 0)} · Y {data.get('dpi_y', 0)} · LOD {data.get('lod', 0)}")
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
                self.presets.removeButton(item.widget())
                item.widget().deleteLater()
        for value in values:
            button = Button(str(value), "pill")
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setToolTip(f"Set {value} DPI")
            button.clicked.connect(lambda _=False, dpi=value: self._write_dpi(dpi))
            self.presets.addButton(button, value)
            self.preset_row.addWidget(button)
        self.gauge.set_presets(values)
        self._highlight_preset()

    def _highlight_preset(self):
        # an exclusive group refuses to uncheck, which left a stale preset lit after a custom DPI
        self.presets.setExclusive(False)
        for button in self.presets.buttons():
            button.setChecked(self.presets.id(button) == self._dpi_x)
        self.presets.setExclusive(True)

    def _write_dpi(self, dpi):
        method = "SetDPIPersistent" if self.persist_check.isChecked() else "SetDPI"
        lod = int(self.lod_combo.currentData() or self._lod)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected {method}({dpi}, {lod})")
                self._highlight_preset()
                return
            self._refresh_dpi()
        self._call(method, done, int(dpi), lod)

    def _apply_custom(self):
        self._write_dpi(self.custom_dpi.value())

    def _advanced_tab(self):
        page, layout = self._page()

        mode_card, card_layout = card("Mode and Profile")
        card_layout.setSpacing(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        grid.setContentsMargins(0, 0, 0, 0)

        self.mode_combo = Combo()
        self.mode_combo.addItem("Onboard (stored on mouse)", "onboard")
        self.mode_combo.addItem("Host (controlled by PC)", "host")
        # Default to Host mode so DPI writes work; Onboard rejects DPI changes.
        self.mode_combo.setCurrentIndex(self.mode_combo.findData("host"))
        self.mode_combo.currentIndexChanged.connect(self._mode_selected)
        self.profile_combo = Combo()
        for index in range(1, 6):
            self.profile_combo.addItem(f"Profile {index}", index - 1)
        self.profile_combo.currentIndexChanged.connect(self._profile_selected)
        for combo in (self.mode_combo, self.profile_combo):
            combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            combo.setFixedHeight(42)
        self.mode_combo.setToolTip("Applies as soon as you pick it")
        self.profile_combo.setToolTip("Applies as soon as you pick it")

        grid.addWidget(section_label("CONTROL MODE"), 0, 0)
        grid.addWidget(section_label("ACTIVE PROFILE"), 0, 1)
        grid.addWidget(self.mode_combo, 1, 0)
        grid.addWidget(self.profile_combo, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        card_layout.addLayout(grid)
        note = QLabel("Direct DPI changes apply while the mouse is in host mode.")
        note.setObjectName("secondary")
        note.setWordWrap(True)
        card_layout.addWidget(note)
        layout.addWidget(mode_card)

        device_card, card_layout = card("Device")
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        grid.setContentsMargins(0, 6, 0, 2)
        self.model_value = QLabel("—")
        self.firmware_value = QLabel("—")
        for index, (key, value) in enumerate((("Model", self.model_value), ("Firmware", self.firmware_value))):
            value.setObjectName("info")
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if index:
                divider = QFrame()
                divider.setObjectName("divider")
                divider.setFixedHeight(1)
                grid.addWidget(divider, index * 2 - 1, 0, 1, 2)
            grid.addWidget(section_label(key.upper()), index * 2, 0)
            grid.addWidget(value, index * 2, 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(1, 1)
        card_layout.addLayout(grid)
        layout.addWidget(device_card)

        layout.addStretch()
        return page

    def _refresh_mode(self):
        self._call("GetMode", self._mode_reply)

    def _mode_reply(self, arguments):
        mode = arguments[0] if arguments else "host"
        # On first reply (startup), force Host mode so DPI controls work.
        # After that, respect the user's explicit choice.
        if not self._mode_init_done:
            self._mode_init_done = True
            target_mode = "host"
            index = self.mode_combo.findData(target_mode)
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(index)
            self.mode_combo.blockSignals(False)
            self._sync_persist_to_mode(target_mode)
            if mode != target_mode:
                self._call("SetMode", lambda _: self._refresh_mode(), target_mode)
        else:
            # After startup, respect whatever mode the daemon reports
            index = self.mode_combo.findData(mode)
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(index)
            self.mode_combo.blockSignals(False)
            self._sync_persist_to_mode(mode)

    def _mode_selected(self, index):
        if index < 0:
            return
        mode = self.mode_combo.itemData(index)
        self._sync_persist_to_mode(mode)

        def done(arguments):
            if not arguments or not arguments[0]:
                self._error(f"Device rejected SetMode({mode})")
                return
            self._refresh_mode()
        self._call("SetMode", done, mode)

    def _sync_persist_to_mode(self, mode):
        """Persist only makes sense in Host mode. Onboard rejects DPI writes."""
        is_host = mode == "host"
        self.persist_check.setEnabled(is_host)
        if not is_host:
            self.persist_check.setChecked(False)
        else:
            # In Host mode, default to checked (persist writes) but respect
            # user's explicit uncheck if they already changed it.
            # Only auto-check on startup/first-entry; use a flag to track.
            if not hasattr(self, '_persist_auto_checked'):
                self.persist_check.setChecked(True)
                self._persist_auto_checked = True

    def _refresh_profiles(self):
        self._call("GetProfiles", self._profiles_reply)

    def _profiles_reply(self, arguments):
        data = self._vars(arguments)
        index = self.profile_combo.findData(int(data.get("active") or 0))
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

    def _set_battery_fresh(self, fresh):
        # last-known charge stays readable but must not look live
        for readout in (self.header_battery, self.header_state, self.battery_bar):
            readout.setEnabled(fresh)

    def _battery_reply(self, arguments):
        data = self._vars(arguments)
        level = data.get("level", -1)
        connected = bool(data.get("connected")) and 0 <= level <= 100
        if connected:
            charging = bool(data.get("charging"))
            self.header_battery.setText(f"{level}%")
            self.header_battery.setObjectName("value-accent")
            self.header_battery.setProperty("level", battery_tone(level, charging))
            self.header_state.setText("⚡ Charging" if charging else "Discharging")
            self.battery_bar.set_state(level, charging)
            self.link.set_state("on", "Connected")
        else:
            self.header_battery.setText("—")
            self.header_battery.setObjectName("secondary")
            self.header_state.setText("Disconnected")
            self.battery_bar.set_state(-1, False)
            self.link.set_state("off", "Disconnected")
        self.art.set_live(connected)
        self._set_battery_fresh(True)
        restyle(self.header_battery)


def main():
    app = QApplication(sys.argv)
    # Cinnamon's platform theme otherwise leaks native metrics into the custom styling
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = MouseWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
